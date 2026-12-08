"""5.6.118 (lot P1) : outil commun « Convertir » — Word, ODT, Markdown, HTML, RTF et PDF.

Le modèle d'IA ne choisit QUE le format voulu, dans une liste fermée (``FORMATS`` ; ``valider_choix`` refuse tout le reste) ; dans
l'assistant et les missions, le format est lu dans la demande par le code (``detecter``). Le CODE choisit l'outil (``outil``) :
- Word ↔ ODT ↔ Markdown ↔ HTML ↔ RTF : Pandoc (``pandoc56118.lancer`` : sans filtre ni script Lua, ``--sandbox``, délai et tailles bornés) ;
- Word, ODT ou RTF → PDF : LibreOffice (existant : ``pieces510.docx_to_pdf``, ``explorateur56117._libreoffice``) ; Markdown ou HTML → PDF :
  Pandoc vers Word, puis LibreOffice ;
- PDF → Word, ODT, Markdown, HTML ou RTF : TEXTE ET STRUCTURE SEULEMENT (pages et paragraphes lus par les lecteurs existants, un PDF scanné
  passant d'abord par la reconnaissance de caractères), puis Pandoc ; l'avertissement « la mise en page n'est pas reprise » accompagne
  toujours le résultat, qui porte « (à relire) » dans son nom. Sans Pandoc, PDF → Word reste possible (document Word simple du logiciel).
Le résultat est un NOUVEAU fichier (création exclusive, nom libre ; l'original n'est jamais remplacé), ROUVERT et son texte comparé à celui
de l'original (``verifier``) : « vérifié » si au moins 90 % des mots de l'original s'y retrouvent, « à relire » sinon (mots manquants
cités) ; un fichier illisible ou vide n'est jamais rendu.

Accès : explorateur de fichiers (menu « Convertir », ``explorateur56117.convertir``), Produire (formats d'export de ``livrables_apercu5689``
et ``livrables_export5689``), missions et assistant (intention « convertir » : ``depuis_assistant`` ; document coché dans le dossier ;
résultat inscrit au registre des documents comme pièce « À relire » à valider). Journal : ``conversions56118`` (empreintes, outil, contrôle).
"""
from datetime import datetime, timezone
from html import escape as e
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import uuid
import zipfile

from .common import Stop, fold
from . import pandoc56118 as P

SERVICE = 'conversion56118'
FORMATS = {'docx': 'Word (.docx)', 'odt': 'OpenDocument (.odt)', 'md': 'Markdown (.md)', 'html': 'Page web (.html)', 'rtf': 'Texte enrichi (.rtf)',
           'pdf': 'PDF'}
EXTENSIONS = {'.docx': 'docx', '.odt': 'odt', '.md': 'md', '.markdown': 'md', '.html': 'html', '.htm': 'html', '.rtf': 'rtf', '.pdf': 'pdf'}
SUFFIXE = {'docx': '.docx', 'odt': '.odt', 'md': '.md', 'html': '.html', 'rtf': '.rtf', 'pdf': '.pdf'}
PANDOC = {'docx': 'docx', 'odt': 'odt', 'md': 'markdown', 'html': 'html', 'rtf': 'rtf'}
MIME = {'docx': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'odt': 'application/vnd.oasis.opendocument.text',
        'md': 'text/markdown', 'html': 'text/html', 'rtf': 'application/rtf', 'pdf': 'application/pdf'}
CIBLES_EXPLORATEUR = ('odt', 'md', 'html', 'rtf')    # formats ajoutés au menu « Convertir » de l'explorateur (PDF et Word y étaient déjà)
SEUIL = 0.90                                          # part des mots de l'original retrouvés dans le résultat pour dire « vérifié »
TAILLE_MAX = 30_000_000
AVERTISSEMENT_PDF = 'La mise en page du PDF n’est pas reprise : texte et structure seulement, à relire.'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS conversions56118(id TEXT PRIMARY KEY, acteur TEXT NOT NULL, cle TEXT NOT NULL, origine TEXT NOT NULL,
  dossier TEXT NOT NULL DEFAULT '', source TEXT NOT NULL DEFAULT '', source_sha256 TEXT NOT NULL DEFAULT '', cible TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '', resultat_sha256 TEXT NOT NULL DEFAULT '', outil TEXT NOT NULL DEFAULT '', controle TEXT NOT NULL DEFAULT '{}',
  etat TEXT NOT NULL DEFAULT '', message TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, UNIQUE(acteur, cle));
CREATE INDEX IF NOT EXISTS conversions56118_d ON conversions56118(dossier, cree_le);
'''
EXPORT = (('documents', 'conversions_de_formats', 'conversions56118', 'desk.sqlite3', 'dossier'),)
MESSAGES = {'conversion_format': 'Cette conversion n’est pas proposée pour ce type de fichier.',
            'conversion_inutile': 'Le fichier est déjà dans ce format.',
            'pandoc_absent': 'Pandoc n’est pas installé : l’administrateur peut l’installer dans Paramètres › Documents et procédure › Conversions.',
            'conversion_indisponible': 'LibreOffice n’est pas installé sur ce serveur ou ce poste : la conversion en PDF n’est pas disponible.',
            'conversion_echec': 'La conversion a échoué (document protégé, abîmé ou trop complexe). L’original n’a pas été touché.',
            'conversion_delai_depasse': 'La conversion a pris trop de temps : arrêtée, l’original n’a pas été touché.',
            'conversion_non_verifiee': 'Le fichier produit, rouvert, ne contient pas de texte lisible : rien n’a été enregistré.',
            'ocr_indisponible': 'PDF scanné : la reconnaissance de caractères n’est pas installée, son texte ne peut pas être lu.',
            'pdf_sans_texte': 'Ce PDF ne contient aucun texte lisible.',
            'piece_trop_volumineuse': 'Fichier trop volumineux pour être converti (30 Mo au plus).',
            'format_conversion_inconnu': 'Format demandé inconnu : Word, ODT, Markdown, HTML, RTF ou PDF seulement.'}
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:   # 5.6.119 (R2) : une clé par connexion ouverte (id) : ensemble borné, préparation rejouable refaite une fois
        _PRET.clear()
    _PRET.add(cle)


def message(code):
    return MESSAGES.get(str(code).split(':')[0], 'La conversion n’a pas pu être faite. L’original n’a pas été touché.')


# ------------------------------------------------------------------------------------------------ choix du format et de l'outil
def valider_choix(sortie):
    """Choix du modèle : ``{"format": "<une clé de FORMATS>"}`` exactement ; tout autre champ, valeur ou JSON invalide est refusé."""
    try:
        d = json.loads(sortie) if isinstance(sortie, (str, bytes)) else sortie
    except ValueError:
        raise Stop('format_conversion_inconnu') from None
    if not isinstance(d, dict) or set(d) != {'format'} or d['format'] not in FORMATS:
        raise Stop('format_conversion_inconnu')
    return d['format']


MOTS_FORMATS = (('pdf', r'pdf'), ('docx', r'word|docx|\.docx'), ('odt', r'odt|opendocument|libreoffice'), ('md', r'markdown|\.md'),
                ('html', r'html|page web'), ('rtf', r'rtf|texte enrichi'))
VERBES = re.compile(r'\b(convert\w*|transform\w*)\b', re.I)   # verbe de conversion exprès : « au format PDF » seul ne suffit pas (rédaction)


def detecter(texte):
    """Format demandé dans une demande de conversion (« convertis ce document en Markdown »), ou None. Liste fermée."""
    t = fold(str(texte or ''))
    if not VERBES.search(t):
        return None
    m = re.search(r'\b(?:en|vers|au format|format)\s+(?:un |une |document |fichier |format )?(' + '|'.join(p for _, p in MOTS_FORMATS) + r')\b', t)
    if not m:
        return None
    mot = m.group(1)
    for cle, motif in MOTS_FORMATS:
        if re.fullmatch(motif, mot):
            return cle
    return None


def format_de(nom):
    return EXTENSIONS.get(PurePosixPath(str(nom or '')).suffix.lower())


def outil(source, cible):
    """Outil choisi par le code pour (source, cible) ; ``Stop`` si la conversion n'est pas proposée."""
    if cible not in FORMATS or source not in FORMATS:
        raise Stop('conversion_format')
    if source == cible:
        raise Stop('conversion_inutile')
    if cible == 'pdf':
        return 'libreoffice' if source in ('docx', 'odt', 'rtf') else 'pandoc+libreoffice'
    if source == 'pdf':
        return 'lecture_pdf+pandoc'
    return 'pandoc'


def _libreoffice_present():
    from .portable import which
    return bool(which('libreoffice') or which('soffice'))


def capacites(desk=None):
    """Ce qui est possible maintenant sur cette installation (lu à chaque appel ; rien n'est lancé)."""
    pandoc, office = P.disponible(desk) if desk is not None else bool(P.executable(None)), _libreoffice_present()
    cibles = {}
    for source in FORMATS:
        possibles = []
        for cible in FORMATS:
            try:
                o = outil(source, cible)
            except Stop:
                continue
            if ('pandoc' in o and not (pandoc or (source == 'pdf' and cible == 'docx'))) or ('libreoffice' in o and not office):
                continue
            possibles.append(cible)
        cibles[source] = possibles
    return {'pandoc': pandoc, 'libreoffice': office, 'cibles': cibles, 'formats': FORMATS}


# ------------------------------------------------------------------------------------------------ texte d'un fichier (contrôle)
def _texte_html(raw):
    from html.parser import HTMLParser

    class Lecteur(HTMLParser):
        def __init__(self):
            super().__init__(convert_charrefs=True)
            self.out, self.cache = [], 0

        def handle_starttag(self, tag, attrs):
            if tag in ('script', 'style'):
                self.cache += 1
            elif tag in ('p', 'br', 'div', 'li', 'tr', 'h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
                self.out.append('\n')

        def handle_endtag(self, tag):
            if tag in ('script', 'style') and self.cache:
                self.cache -= 1

        def handle_data(self, data):
            if not self.cache:
                self.out.append(data)
    lecteur = Lecteur()
    lecteur.feed(raw.decode('utf-8', errors='replace'))
    return ''.join(lecteur.out)


def _texte_rtf(raw):
    t = raw.decode('latin-1', errors='replace')
    t = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes([int(m.group(1), 16)]).decode('cp1252', errors='replace'), t)
    t = re.sub(r'\\u(-?\d+)\??', lambda m: chr(int(m.group(1)) % 65536), t)
    t = re.sub(r'\{\\\*[^{}]*\}', ' ', t)
    t = re.sub(r'\\(par|line)\b ?', '\n', t)
    t = re.sub(r'\\[a-zA-Z]+-?\d* ?', ' ', t)
    return re.sub(r'[{}]', ' ', t)


def _texte_pdf(raw):
    try:
        from ._vendor.pypdf import PdfReader
        lecteur = PdfReader(io.BytesIO(bytes(raw)))
        return '\n'.join((p.extract_text() or '') for p in lecteur.pages)
    except Exception:   # noqa: BLE001 — PDF illisible, quelle qu'en soit la raison
        return ''


def texte_de(raw, fmt):
    """Texte d'un fichier pour le contrôle (lecteurs existants, aucun outil lancé hormis la lecture) ; '' s'il est illisible."""
    from .documents import extract
    try:
        if fmt in ('docx', 'odt'):
            t = extract(raw, 'document.' + fmt, {'max_file_bytes': TAILLE_MAX + 1, 'max_document_chars': 4_000_000, 'ocr': False})
            return t if isinstance(t, str) else t.get('text', '')
        if fmt == 'md':
            return raw.decode('utf-8-sig', errors='replace')
        if fmt == 'html':
            return _texte_html(raw)
        if fmt == 'rtf':
            return _texte_rtf(raw)
        if fmt == 'pdf':
            return _texte_pdf(raw)
    except Stop:
        return ''
    return ''


def _mots(texte):
    return [m for m in re.findall(r'[a-z0-9]+', fold(str(texte or ''))) if len(m) >= 3]


def verifier(texte_source, octets, cible):
    """Le fichier produit est ROUVERT : signature du format, puis part des mots de l'original qu'il contient. Rend
    ``{etat: verifie|a_relire, couverture, manquants, mots}`` ; ``Stop('conversion_non_verifiee')`` s'il est illisible ou vide."""
    if not octets:
        raise Stop('conversion_non_verifiee')
    if cible in ('docx', 'odt'):
        try:
            with zipfile.ZipFile(io.BytesIO(octets)) as z:
                if z.testzip() is not None or (cible == 'docx' and 'word/document.xml' not in z.namelist()) or (cible == 'odt' and 'content.xml' not in z.namelist()):
                    raise Stop('conversion_non_verifiee')
        except zipfile.BadZipFile:
            raise Stop('conversion_non_verifiee') from None
    if cible == 'pdf' and not octets.startswith(b'%PDF-'):
        raise Stop('conversion_non_verifiee')
    if cible == 'rtf' and not octets.lstrip().startswith(b'{\\rtf'):
        raise Stop('conversion_non_verifiee')
    produit = texte_de(octets, cible)
    mots_produit = set(_mots(produit))
    if not mots_produit:
        raise Stop('conversion_non_verifiee')
    attendus = list(dict.fromkeys(_mots(texte_source)))
    if not attendus:
        return {'etat': 'a_relire', 'couverture': 0.0, 'manquants': [], 'mots': 0}
    manquants = [m for m in attendus if m not in mots_produit]
    couverture = round(1 - len(manquants) / len(attendus), 3)
    return {'etat': 'verifie' if couverture >= SEUIL else 'a_relire', 'couverture': couverture, 'manquants': manquants[:12], 'mots': len(attendus)}


# ------------------------------------------------------------------------------------------------ PDF → texte et structure
def _pages_pdf(raw):
    """Pages du PDF par les lecteurs existants (texte natif, ou reconnaissance de caractères pour un scan) ; [(numéro, texte)]."""
    from .documents import extract_pages
    try:
        pages = extract_pages(raw, 'document.pdf', {'max_file_bytes_long': TAILLE_MAX + 1, 'max_document_chars_long': 4_000_000, 'max_pdf_pages': 600,
                                                    'ocr': True})
    except Stop as ex:
        code = str(ex).split(':')[0]
        if 'ocr' in code or 'scan' in code:
            raise Stop('ocr_indisponible') from None
        raise
    out = [(int(p.get('page') or n), str(p.get('text') or '')) for n, p in enumerate(pages, 1)]
    if not any(t.strip() for _, t in out):
        raise Stop('pdf_sans_texte')
    return out


def _paragraphes(texte):
    blocs = re.split(r'\n\s*\n', str(texte or '').replace('\r', ''))
    return [re.sub(r'\s*\n\s*', ' ', b).strip() for b in blocs if b.strip()]


def _html_de_pages(pages, titre):
    """HTML ÉCHAPPÉ (aucun balisage venu du PDF) : titre, avertissement, une section par page, un paragraphe par bloc."""
    corps = ['<h1>%s</h1>' % e(titre), '<p><em>%s</em></p>' % e(AVERTISSEMENT_PDF)]
    for n, texte in pages:
        corps.append('<h2>Page %d</h2>' % n)
        corps += ['<p>%s</p>' % e(p) for p in _paragraphes(texte)]
    return ('<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><title>%s</title></head><body>%s</body></html>' % (e(titre), '\n'.join(corps))).encode('utf-8')


def _md_echappe(texte):
    return re.sub(r'([\\`*_{}\[\]<>#+\-.!|~^$@])', r'\\\1', texte)


def _md_de_pages(pages, titre):
    lignes = ['# ' + _md_echappe(titre), '', '*' + _md_echappe(AVERTISSEMENT_PDF) + '*', '']
    for n, texte in pages:
        lignes += ['## Page %d' % n, '']
        for p in _paragraphes(texte):
            lignes += [_md_echappe(p), '']
    return '\n'.join(lignes).encode('utf-8')


def _docx_de_pages(pages, titre):
    from . import bibliotheque5639
    paras = [(titre, 'titre'), (AVERTISSEMENT_PDF, 'texte')]
    for n, texte in pages:
        paras.append(('Page %d' % n, 'titre'))
        paras += [(p, 'texte') for p in _paragraphes(texte)]
    return bibliotheque5639.build_docx(paras, 'fr', notice=False)


# ------------------------------------------------------------------------------------------------ conversion
def _vers_pdf(desk, raw, source):
    """Word, ODT ou RTF → PDF par LibreOffice (outil existant) ; None s'il est absent ou échoue."""
    if source == 'docx':
        from .pieces510 import docx_to_pdf
        return docx_to_pdf(raw)
    from .explorateur56117 import _libreoffice
    return _libreoffice(raw, SUFFIXE[source], 'pdf')


def convertir_octets(desk, raw, nom, cible):
    """Conversion d'un contenu : ``{octets, nom, outil, a_relire, avertissements, controle, message}``. Rien n'est écrit ici."""
    if cible not in FORMATS:
        raise Stop('format_conversion_inconnu')
    if not isinstance(raw, (bytes, bytearray)) or not 0 < len(raw) <= TAILLE_MAX:
        raise Stop('piece_trop_volumineuse')
    raw = bytes(raw)
    source = format_de(nom)
    if source is None:
        raise Stop('conversion_format')
    choix = outil(source, cible)
    stem = PurePosixPath(str(nom)).stem.strip() or 'Document'
    avertissements = []
    if source == 'pdf':
        pages = _pages_pdf(raw)
        texte_source = '\n'.join(t for _, t in pages)
        avertissements.append(AVERTISSEMENT_PDF)
        titre = 'Document tiré du PDF « %s »' % PurePosixPath(str(nom)).name
        if P.disponible(desk):
            octets = P.lancer(desk, _html_de_pages(pages, titre), 'html', PANDOC[cible], extra=('--standalone',) if cible in ('html', 'rtf') else ())
        elif cible == 'docx':
            octets, choix = _docx_de_pages(pages, titre), 'lecture_pdf+word_simple'
        else:
            raise Stop('pandoc_absent')
        nom_sortie = '%s (à relire)%s' % (stem, SUFFIXE[cible])
    else:
        texte_source = texte_de(raw, source)
        if cible == 'pdf':
            if choix == 'pandoc+libreoffice':
                if not P.disponible(desk):
                    raise Stop('pandoc_absent')
                raw_docx = P.lancer(desk, raw, PANDOC[source], 'docx')
            else:
                raw_docx = raw
            if not _libreoffice_present() and _vers_pdf is _VERS_PDF_ORIGINE:
                raise Stop('conversion_indisponible')
            octets = _vers_pdf(desk, raw_docx, 'docx' if choix == 'pandoc+libreoffice' else source)
            if not octets:
                raise Stop('conversion_echec')
        else:
            if not P.disponible(desk):
                raise Stop('pandoc_absent')
            octets = P.lancer(desk, raw, PANDOC[source], PANDOC[cible], extra=('--standalone',) if cible in ('html', 'rtf') else ())
            if cible in ('md', 'html') and source in ('docx', 'odt', 'rtf'):
                avertissements.append('Les images et la mise en forme fine ne sont pas reprises dans ce format.')
        nom_sortie = stem + SUFFIXE[cible]
    controle = verifier(texte_source, octets, cible)
    a_relire = source == 'pdf' or controle['etat'] != 'verifie'
    if controle['etat'] == 'verifie':
        msg = 'Texte relu dans le fichier produit : %d %% des mots de l’original retrouvés.' % round(controle['couverture'] * 100)
    else:
        msg = 'À relire : %d %% des mots de l’original retrouvés%s.' % (
            round(controle['couverture'] * 100), (' (manquent : %s)' % ', '.join(controle['manquants'][:6])) if controle['manquants'] else '')
    return {'octets': octets, 'nom': nom_sortie, 'outil': choix, 'a_relire': a_relire, 'avertissements': avertissements, 'controle': controle,
            'message': ' '.join([msg] + avertissements), 'source': source, 'cible': cible, 'texte_source_sha256': hashlib.sha256(texte_source.encode()).hexdigest()}


_VERS_PDF_ORIGINE = _vers_pdf


def pour_explorateur(vers, ext):
    """Conversion confiée à ce module depuis le menu « Convertir » de l'explorateur (les autres gardent le parcours de la 5.6.117)."""
    source = EXTENSIONS.get(str(ext or '').lower())
    if source is None or vers not in FORMATS or source == vers:
        return False
    if vers in CIBLES_EXPLORATEUR:
        return True
    if vers == 'docx':
        return source in ('odt', 'md', 'html', 'rtf', 'pdf')
    return vers == 'pdf' and source in ('docx', 'odt', 'rtf', 'md', 'html')


def fabrique(desk):
    """Convertisseur de l'explorateur : (octets, nom, à relire, détails)."""
    def convertir(raw, nom, vers):
        r = convertir_octets(desk, raw, nom, vers)
        return r['octets'], r['nom'], r['a_relire'], {'message': r['message'], 'controle': r['controle'], 'outil': r['outil']}
    return convertir


def journaliser(desk, acteur, cle, origine, dossier, source, raw, r, resultat='', etat='fait'):
    ensure_schema(desk)
    ident = uuid.uuid4().hex
    desk.db.execute('INSERT OR IGNORE INTO conversions56118(id,acteur,cle,origine,dossier,source,source_sha256,cible,resultat,resultat_sha256,outil,controle,etat,message,cree_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, str(acteur)[:120], str(cle)[:80], origine, str(dossier or ''), str(source)[:500], hashlib.sha256(raw).hexdigest() if raw else '',
                     r.get('cible', ''), str(resultat)[:500], hashlib.sha256(r['octets']).hexdigest() if r.get('octets') else '', r.get('outil', ''),
                     json.dumps(r.get('controle') or {}, ensure_ascii=False), etat, str(r.get('message', ''))[:1000], _maintenant()))
    desk.db.commit()
    desk.audit('conversion56118', {'origine': origine, 'dossier': str(dossier or ''), 'cible': r.get('cible', ''), 'outil': r.get('outil', ''),
                                   'etat': (r.get('controle') or {}).get('etat', etat)})
    return ident


# ------------------------------------------------------------------------------------------------ Produire (export d'un document)
FORMATS_PRODUIRE = ('odt', 'md', 'html', 'rtf')


def formats_produire(ext, caps):
    """Formats d'export ajoutés dans Produire pour un document Word ou ODT quand Pandoc est disponible."""
    if ext not in ('docx', 'odt') or not caps.get('pandoc'):
        return []
    return [f for f in ('docx',) + FORMATS_PRODUIRE if f != ext]


def convertir_export(raw, source, cible):
    """Export de Produire (sans bureau : le dossier d'état est celui du processus de service) ; octets vérifiés, ou ``Stop``."""
    r = convertir_octets(None, raw, 'document.' + source, cible)
    return r['octets']


# ------------------------------------------------------------------------------------------------ assistant et missions
def _ecrire_a_cote(client, chemin, octets, nom, mime):
    from .livrables_export5689 import _chemin_libre
    dossier = str(PurePosixPath(chemin).parent)
    cible = _chemin_libre(client, dossier, nom)
    client.put_file(cible, octets, mime)          # création : aucun fichier existant n'est remplacé
    info = client.stat(cible)
    relu = client.download({**info, 'path': cible})
    return cible, relu


def depuis_assistant(desk, data, owner, role=None, client=None):
    """« Convertis ce document en Markdown » (assistant ou Missions) : format lu dans la demande (liste fermée), document coché dans le dossier
    (``context.selected_documents``) ; conversion, fichier écrit À CÔTÉ, relu, contrôlé et inscrit au registre des documents comme pièce
    « À relire ». Sans document coché : la carte le demande (aucun document deviné)."""
    from .missions567 import carte_fil, _role
    from .common import clean_path, load_matters, under
    texte = str(data.get('instruction') or '').strip()
    cible = detecter(texte)
    cle = str(data.get('request_key') or '')
    if not re.fullmatch(r'[A-Za-z0-9-]{16,80}', cle):
        raise Stop('identifiant_requete_invalide')
    role = role or _role(desk, owner)
    ensure_schema(desk)
    deja = desk.db.execute('SELECT * FROM conversions56118 WHERE acteur=? AND cle=?', (owner, cle)).fetchone()
    if deja is not None:
        return carte_fil(texte, deja['message'], data, perimetre='dossier')
    if cible is None:
        return carte_fil(texte, 'Dans quel format convertir ? Word, ODT, Markdown, HTML, RTF ou PDF.', data, perimetre='dossier')
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    choisis = [str(x) for x in (ctx.get('selected_documents') or []) if x][:1]
    dossier = str(data.get('matter') or '')
    matters = {str(m['id']): m for m in load_matters(desk.c)}
    if not choisis or dossier not in matters:
        return carte_fil(texte, 'Quel document convertir en %s ? Cochez-le dans la liste des documents du dossier (ou, dans l’explorateur de fichiers, '
                                'clic droit › Convertir), puis renvoyez la demande. Aucun document n’est choisi à votre place.' % FORMATS[cible], data,
                         perimetre='dossier')
    from .membres5650 import hidden_for
    if dossier in hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('dossier_absent')
    chemin = clean_path(choisis[0])
    if not under(chemin, matters[dossier]['path']):
        raise Stop('source_mission_autre_dossier')
    if client is None:
        from .document_projects import _dav
        client = _dav(desk)
    raw = client.download(client.stat(chemin))
    try:
        r = convertir_octets(desk, raw, PurePosixPath(chemin).name, cible)
    except Stop as ex:
        code = str(ex).split(':')[0]
        texte_carte = 'Conversion de « %s » en %s impossible : %s' % (PurePosixPath(chemin).name, FORMATS[cible], message(code))
        journaliser(desk, owner, cle, 'assistant', dossier, chemin, raw, {'cible': cible, 'message': texte_carte}, etat='echec:' + code)
        return carte_fil(texte, texte_carte, data, perimetre='dossier')
    resultat, relu = _ecrire_a_cote(client, chemin, r['octets'], r['nom'], MIME[cible])
    sha = hashlib.sha256(r['octets']).hexdigest()
    if hashlib.sha256(relu).hexdigest() != sha:
        texte_carte = '« %s » écrit mais relu différent : à vérifier, rien n’est validé.' % PurePosixPath(resultat).name
        journaliser(desk, owner, cle, 'assistant', dossier, chemin, raw, {**r, 'message': texte_carte}, resultat, etat='a_verifier')
        return carte_fil(texte, texte_carte, data, perimetre='dossier')
    from . import livrables5689 as liv
    sortie = liv.Sortie(desk, SERVICE, 'conv-' + sha[:24], sha, matter=dossier, kind='autre_document', title=PurePosixPath(resultat).stem,
                        path=resultat, mime=MIME[cible], sha256=sha, owner=owner,
                        provenance={'producteur': SERVICE, 'source': chemin, 'source_sha256': hashlib.sha256(raw).hexdigest(), 'outil': r['outil'],
                                    'controle': r['controle']},
                        label='Conversion en %s (à valider)' % FORMATS[cible])
    sortie.constater(client, resultat, relu)
    texte_carte = '« %s » enregistré à côté de l’original (inchangé), à valider dans Produire. %s' % (PurePosixPath(resultat).name, r['message'])
    journaliser(desk, owner, cle, 'assistant', dossier, chemin, raw, {**r, 'message': texte_carte}, resultat)
    return carte_fil(texte, texte_carte, data, perimetre='dossier')


# ------------------------------------------------------------------------------------------------ routes et écran
PREFIXE = 'm56118/conversions/'
LECTURES = ('etat',)
ECRITURES = ('pandoc/installer', 'pandoc/retirer')


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0][len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return reste in LECTURES and role in ('administrateur', 'avocat', 'assistant')
    return method == 'POST' and reste in ECRITURES and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')

    def prive(out):
        out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
        return out
    try:
        if reste not in LECTURES + ECRITURES:
            raise Stop('route_inconnue')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            return prive(json_out({'pandoc': P.etat(desk), 'capacites': capacites(desk)}))
        check_post(env, auth)
        if reste == 'pandoc/installer':
            return prive(json_out(P.demander(desk, owner, role)))
        return prive(json_out(P.retirer(desk, owner, role)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'route_inconnue': '404 Not Found', 'installation_pandoc_en_cours': '409 Conflict',
                  'pandoc_deja_installe': '409 Conflict', 'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '400 Bad Request')
        textes = {'github_non_admis_mode_local_strict': 'Mode local strict : GitHub doit d’abord être admis au registre des prestataires (Paramètres › Cabinet › Confidentialité).',
                  'pandoc_deja_installe': 'Pandoc est déjà installé.', 'installation_pandoc_en_cours': 'Une installation de Pandoc est déjà en cours.',
                  'pandoc_non_propose_sur_cette_machine': 'Pandoc n’est pas proposé pour ce système : installez-le avec le gestionnaire de paquets.',
                  'role_insuffisant': 'Réservé à l’administrateur.'}
        return prive(json_out({'error': code, 'message': textes.get(code) or message(code)}, statut))


def section_html(desk, prefix, role):
    """Paramètres › Documents et procédure : « Conversions de formats » (Pandoc à la demande ; installer et retirer : administrateur)."""
    s = P.etat(desk)
    caps = capacites(desk)
    if s['disponible']:
        ligne = 'Pandoc %s est disponible (%s).' % (P.VERSION, {'axiorhub': 'installé par AxiorHub', 'systeme': 'installé sur le système',
                                                                'essai': 'outil simulé'}.get(s['origine'], ''))
    else:
        ligne = 'Pandoc n’est pas installé : Word, ODT, Markdown, HTML et RTF ne se convertissent pas entre eux ; Word → PDF reste possible avec LibreOffice.'
    travail = s.get('travail') or {}
    suivi = ''
    if travail.get('etat') in ('en_file', 'en_cours'):
        suivi = '<p class="p118-note" role="status">Téléchargement en cours…</p>'
    elif travail.get('etat') == 'echec':
        erreur = str(travail.get('erreur', ''))
        suivi = '<div class="p118-note p118-ko" role="status"><p>Dernier téléchargement non abouti, rien n’a été installé.</p><p>%s</p></div>' % e(
            message(erreur) if erreur.split(':')[0] in MESSAGES else erreur.replace('_', ' '))
    boutons = ''
    if role == 'administrateur' and s['proposee']:
        if s['installe']:
            boutons = '<button type="button" class="ax-btn ghost" data-p118-pandoc="retirer">Retirer Pandoc</button>'
        elif not s['disponible']:
            if s['telechargement_permis']:
                boutons = ('<button type="button" class="ax-btn" data-p118-pandoc="installer">Installer Pandoc %s (environ %s Mo)</button>' %
                           (e(P.VERSION), e(str(s['taille_mo']).replace('.', ','))))
            else:
                boutons = '<p class="p118-note">Mode local strict : GitHub n’est pas admis au registre des prestataires ; le téléchargement n’est pas proposé.</p>'
    formats = ''.join('<li>%s</li>' % e(FORMATS[f]) for f in caps['cibles'].get('docx', [])) or '<li>Aucun format pour l’instant.</li>'
    return ('<section class="p118-section" id="p118-conversions" data-p118-api="%s"><h3>Conversions de formats</h3><p>%s</p>%s'
            '<p class="p118-note">Un document Word peut être converti maintenant en :</p><ul class="p118-formats">%s</ul>'
            '<p class="p118-note">Le résultat est un nouveau fichier, rouvert et contrôlé ; l’original n’est jamais remplacé.</p>'
            '<p class="p118-note">Pandoc (GPL-2.0 ou ultérieure) est un programme distinct, téléchargé depuis sa publication officielle avec contrôle de '
            'l’empreinte.</p><div class="p118-actions">%s</div><p class="p118-etat" role="status" aria-live="polite"></p></section>') % (
        e(prefix + '/api440/' + PREFIXE, quote=True), e(ligne), suivi, formats, boutons)

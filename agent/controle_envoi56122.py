"""5.6.122 (lot HV, HV7) : « Vérifier avant remise » — contrôle final de ce qui quitte réellement le cabinet.

Un seul contrôle, rejoué au départ :
- **manifeste** de l'envoi : canal, expéditeur, destinataires (À, Cc, Cci, réponse à), objet, corps (texte et texte de la partie HTML),
  fichiers (nom, taille, empreinte SHA-256) ;
- **constats**, chacun avec sa gravité : ``bloquant`` (à acquitter expressément), ``a_confirmer`` (à acquitter), ``info`` (affiché) :
  destinataires hors du dossier, partie adverse représentée écrite directement, Cci ; mentions internes ou stratégiques dans le corps ou
  dans un fichier (plafond, marge, consigne interne…) ; Word : commentaires, révisions suivies (le texte supprimé reste lisible), texte
  masqué, propriétés du document, objets incorporés, macros, contenus actifs ; PDF : fichiers incorporés, JavaScript, annotations,
  auteur ; fichier protégé non contrôlable ; « ci-joint » sans pièce jointe ; montant du message absent des pièces ; Word et PDF de même
  nom dont les montants ou dates diffèrent ;
- **validation** liée à l'empreinte du manifeste et aux constats acquittés ; tout écart ensuite (destinataire, octets d'un fichier, objet,
  corps, expéditeur, canal) rend la validation caduque et impose une nouvelle décision.

Sans aucun constat, rien n'est demandé (aucune friction). Aucun modèle, aucun appel réseau ; le texte des messages n'est jamais écrit au
journal d'audit. La décision de remise reste celle de l'avocat.
"""
from email.utils import getaddresses
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import sqlite3
import uuid
import zipfile

from .common import Stop

PREFIXE = 'm56122/controle/'
ROUTES_POST = ('inspecter', 'valider')
ROLES = ('administrateur', 'avocat', 'assistant')
REGLAGE = 'controle_envoi56122:actif'
GRAVITES = ('bloquant', 'a_confirmer', 'info')
MAX_FICHIER = 20_000_000
SCHEMA = '''CREATE TABLE IF NOT EXISTS hv7_validations(id TEXT PRIMARY KEY, ref TEXT NOT NULL, canal TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '',
  empreinte TEXT NOT NULL, acquittes TEXT NOT NULL DEFAULT '[]', resume TEXT NOT NULL DEFAULT '{}', acteur TEXT NOT NULL, le TEXT NOT NULL,
  etat TEXT NOT NULL DEFAULT 'valide', cause TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS hv7_validations_ref ON hv7_validations(ref, le);'''
EXPORT = (('dossiers', 'validations_avant_remise', 'hv7_validations', 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = ()
MESSAGES = {
    'controle_envoi_a_valider': 'Vérifiez avant remise : des points sont à confirmer avant que ce message parte.',
    'controle_envoi_a_revalider': 'Le message ou ses pièces ont changé depuis votre validation : vérifiez de nouveau avant remise.',
    'controle_envoi_perime': 'Le contenu a changé pendant la vérification : relancez « Vérifier avant remise ».',
    'controle_envoi_acquittement': 'Cochez chaque point bloquant ou à confirmer avant de valider.',
    'controle_envoi_source': 'Rien à vérifier : enregistrez d’abord le brouillon.',
}
STATUTS = {'controle_envoi_a_valider': '409 Conflict', 'controle_envoi_a_revalider': '409 Conflict', 'controle_envoi_perime': '409 Conflict'}

CI_JOINT = re.compile(r'\b(?:ci-joint|ci-jointe?s?|ci joint|en pi[eè]ce jointe|en annexe|veuillez trouver|trouverez ci|joint[es]? (?:à|au) (?:la )?pr[ée]sent)', re.I)
INTERNE = re.compile(r'\b(?:seuil confidentiel|plafond (?:interne|de n[ée]gociation|maximal|autoris[ée])|instruction interne|note interne au cabinet|'
                     r'ne pas communiquer|r[ée]serve confidentielle|marge de n[ée]gociation|position de repli|prix plancher|[àa] usage interne|'
                     r'strictement confidentiel|confidentiel cabinet|ne jamais r[ée]v[ée]ler)\b', re.I)


# ------------------------------------------------------------------------------------------------------------------- manifeste
def _adresses(valeurs):
    return sorted({a.strip().lower() for _n, a in getaddresses([str(v) for v in valeurs if v]) if '@' in a})


def manifeste_message(msg, canal='courriel'):
    """Ce qui partira, lu dans le message lui-même (jamais dans un aperçu du navigateur)."""
    from .mailbox import body_text
    textes_html = []
    for part in msg.walk():
        if part.get_content_type() == 'text/html' and not part.get_filename():
            try:
                brut = part.get_content()
            except Exception:   # noqa: BLE001
                brut = (part.get_payload(decode=True) or b'').decode('utf-8', 'replace')
            textes_html.append(_texte_html(str(brut)))
    fichiers = []
    for part in msg.iter_attachments():
        octets = part.get_payload(decode=True) or b''
        fichiers.append({'nom': str(part.get_filename() or 'piece-jointe'), 'taille': len(octets), 'sha256': hashlib.sha256(octets).hexdigest(),
                         'octets': octets})
    return {'canal': canal, 'expediteur': _adresses([msg.get('From', '')]), 'repondre_a': _adresses([msg.get('Reply-To', '')]),
            'a': _adresses(msg.get_all('To', [])), 'cc': _adresses(msg.get_all('Cc', [])), 'cci': _adresses(msg.get_all('Bcc', [])),
            'objet': ' '.join(str(msg.get('Subject', '')).split()), 'texte': body_text(msg) or '', 'html': '\n'.join(textes_html),
            'fichiers': fichiers}


def manifeste_fichiers(fichiers, canal='document', destinataires=(), objet='', texte=''):
    """Remise d'un ou plusieurs fichiers (vue scindée, livrable, portail) : ``fichiers`` = [{'nom', 'octets'}]."""
    return {'canal': canal, 'expediteur': [], 'repondre_a': [], 'a': _adresses(destinataires), 'cc': [], 'cci': [], 'objet': str(objet or ''),
            'texte': str(texte or ''), 'html': '',
            'fichiers': [{'nom': str(f['nom']), 'taille': len(f['octets']), 'sha256': hashlib.sha256(f['octets']).hexdigest(), 'octets': f['octets']}
                         for f in fichiers]}


def _texte_html(html):
    from html import unescape
    html = re.sub(r'(?is)<(script|style)\b.*?</\1>', ' ', html)
    return ' '.join(unescape(re.sub(r'<[^>]+>', ' ', html)).split())


def empreinte(m):
    sans_octets = dict(m, fichiers=[{k: f[k] for k in ('nom', 'taille', 'sha256')} for f in m['fichiers']],
                       texte=' '.join(m['texte'].split()), html=' '.join(m['html'].split()))
    return hashlib.sha256(json.dumps(sans_octets, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


# ------------------------------------------------------------------------------------------------------------------- constats
def _constat(code, gravite, libelle, detail='', fichier=''):
    return {'code': code, 'gravite': gravite, 'libelle': libelle, 'detail': str(detail)[:240], 'fichier': fichier,
            'cle': hashlib.sha256(json.dumps([code, fichier, str(detail)[:240]], ensure_ascii=False).encode()).hexdigest()[:16]}


def _mentions(texte, ou, fichier=''):
    out = []
    from .blancs56122 import champs_non_completes   # 5.6.124 (audit B123-07) : un livrable avec des champs à compléter n'est pas prêt
    blancs = champs_non_completes(texte)
    if blancs:
        out.append(_constat('champs_a_completer', 'bloquant', 'Champs encore à compléter %s (%d)' % (ou, len(blancs)), ', '.join(blancs[:4]), fichier))
    m = INTERNE.search(texte or '')
    if m:
        a, b = max(0, m.start() - 40), min(len(texte), m.end() + 40)
        out.append(_constat('mention_interne', 'a_confirmer', 'Mention interne ou stratégique %s' % ou, ' '.join(texte[a:b].split()), fichier))
    try:
        from .confidentialite56122 import niveau_demande
        n = niveau_demande(texte or '')
        for niveau, libelle, extrait in n['motifs']:
            if niveau >= 4 and not out:
                out.append(_constat('information_strategique', 'a_confirmer', '%s %s' % (libelle, ou), extrait, fichier))
    except Exception:   # noqa: BLE001 — le contrôle des mentions reste assuré par le motif ci-dessus
        pass
    return out


def _a_verifier(texte, ou, fichier=''):
    """5.6.126 (lot TV, décision D2) : références marquées « [à vérifier] » (non retrouvées, non en vigueur ou d'une autre version à la
    date utile) : constat à confirmer, jamais bloquant."""
    n = len(re.findall(r'\[à vérifier(?:\s*:[^\]]*)?\]', str(texte or ''), re.I))
    return [_constat('references_a_verifier', 'a_confirmer', 'Références marquées « [à vérifier] » %s (%d)' % (ou, n),
                     'Vérifiez-les (texte et version à la date utile) ou retirez la mention avant l’envoi.', fichier)] if n else []


def _docx(nom, raw):
    out, texte = [], ''
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
    except zipfile.BadZipFile:
        return [_constat('fichier_illisible', 'a_confirmer', 'Fichier Word illisible : contenu non contrôlé', '', nom)], ''
    with z:
        noms = set(z.namelist())
        lire = lambda n: z.read(n).decode('utf-8', 'replace') if n in noms else ''   # noqa: E731
        doc = lire('word/document.xml')
        texte = ' '.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', doc))
        n_comm = len(re.findall(r'<w:comment\b', lire('word/comments.xml')))
        if n_comm:
            out.append(_constat('word_commentaires', 'bloquant', 'Commentaires dans le Word (%d)' % n_comm, 'Ils partent avec le fichier.', nom))
        n_del = len(re.findall(r'<w:del\b', doc))
        n_ins = len(re.findall(r'<w:ins\b', doc))
        if n_del or n_ins:
            out.append(_constat('word_revisions', 'bloquant', 'Révisions suivies dans le Word (%d suppression(s), %d insertion(s))' % (n_del, n_ins),
                                'Le texte supprimé reste lisible par le destinataire.', nom))
        if re.search(r'<w:vanish\s*/?>|<w:vanish\s+w:val="(?:1|true|on)"', doc):
            out.append(_constat('word_texte_masque', 'bloquant', 'Texte masqué dans le Word', 'Invisible à l’écran, présent dans le fichier.', nom))
        embarques = sorted(n for n in noms if n.startswith(('word/embeddings/', 'word/activeX/')) or n.endswith('vbaProject.bin'))
        if embarques:
            out.append(_constat('word_objets', 'bloquant', 'Objets incorporés, macros ou contenus actifs dans le Word (%d)' % len(embarques),
                                ', '.join(PurePosixPath(n).name for n in embarques[:5]), nom))
        rels = lire('word/_rels/document.xml.rels')
        externes = [t for t in re.findall(r'<Relationship\b[^>]*>', rels)
                    if 'TargetMode="External"' in t and not re.search(r'Type="[^"]*/hyperlink"', t)]
        if externes:
            out.append(_constat('word_liens_externes', 'a_confirmer', 'Ressources externes liées au Word (%d)' % len(externes),
                                'Modèle, image ou cadre chargés depuis l’extérieur.', nom))
        props = []
        core = lire('docProps/core.xml')
        for balise, libelle in (('dc:creator', 'auteur'), ('cp:lastModifiedBy', 'dernière modification par'), ('cp:keywords', 'mots-clés'),
                                ('dc:description', 'commentaires du document')):
            v = re.search(r'<%s[^>]*>([^<]+)</%s>' % (balise, balise), core)
            if v and v.group(1).strip():
                props.append('%s : %s' % (libelle, v.group(1).strip()[:60]))
        app = lire('docProps/app.xml')
        v = re.search(r'<Company>([^<]+)</Company>', app)
        if v and v.group(1).strip():
            props.append('société : %s' % v.group(1).strip()[:60])
        if re.search(r'<property\b', lire('docProps/custom.xml')):
            props.append('propriétés personnalisées')
        if props:
            out.append(_constat('word_proprietes', 'a_confirmer', 'Propriétés du document Word', ' ; '.join(props), nom))
        supprime = ' '.join(re.findall(r'<w:delText[^>]*>([^<]*)</w:delText>', doc))   # le texte supprimé en suivi reste lisible
        out += _mentions(texte + ' ' + supprime + ' ' + ' '.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', lire('word/comments.xml'))), 'dans le Word', nom)
        out += _a_verifier(texte, 'dans le Word', nom)   # 5.6.126 (lot TV)
    return out, texte


def _pdf(nom, raw):
    out, texte = [], ''
    try:
        from ._vendor.pypdf import PdfReader
        r = PdfReader(io.BytesIO(raw))
        if r.is_encrypted:
            return [_constat('fichier_protege', 'a_confirmer', 'PDF protégé : contenu non contrôlé', '', nom)], ''
        racine = r.trailer['/Root']
        noms = racine.get('/Names') or {}
        if '/EmbeddedFiles' in noms:
            out.append(_constat('pdf_fichiers_incorpores', 'bloquant', 'Fichiers incorporés dans le PDF', 'Ils partent avec le PDF.', nom))
        if '/JavaScript' in noms or '/OpenAction' in racine:
            out.append(_constat('pdf_actif', 'bloquant', 'JavaScript ou action automatique dans le PDF', '', nom))
        annotations = 0
        for p in r.pages:
            for a in p.get('/Annots') or []:
                try:
                    if a.get_object().get('/Subtype') not in ('/Link',):
                        annotations += 1
                except Exception:   # noqa: BLE001
                    annotations += 1
        if annotations:
            out.append(_constat('pdf_annotations', 'bloquant', 'Annotations ou commentaires dans le PDF (%d)' % annotations, '', nom))
        try:   # 5.6.128 (P7) : texte encore lisible sous un rectangle noir ou une annotation (alerte par page, jamais de blocage)
            from .caviardage56128 import constats as _caviardage128
            out.extend(_caviardage128(nom, raw, _constat))
        except Exception:   # noqa: BLE001 — le contrôle des caviardages n'empêche jamais les autres contrôles
            pass
        info = r.metadata or {}
        props = ['%s : %s' % (l, str(info.get(k))[:60]) for k, l in (('/Author', 'auteur'), ('/Subject', 'sujet'), ('/Keywords', 'mots-clés'))
                 if info.get(k) and str(info.get(k)).strip()]
        if props:
            out.append(_constat('pdf_proprietes', 'a_confirmer', 'Propriétés du PDF', ' ; '.join(props), nom))
        texte = '\n'.join((p.extract_text() or '') for p in r.pages[:200])
    except Exception:   # noqa: BLE001 — un PDF illisible n'est jamais dit sûr
        return [_constat('fichier_illisible', 'a_confirmer', 'PDF illisible : contenu non contrôlé', '', nom)], ''
    return out + _mentions(texte, 'dans le PDF', nom) + _a_verifier(texte, 'dans le PDF', nom), texte


def _fichier(f):
    nom, raw = f['nom'], f.get('octets') or b''
    ext = PurePosixPath(nom).suffix.lower()
    if len(raw) > MAX_FICHIER:
        return [_constat('fichier_trop_grand', 'a_confirmer', 'Fichier trop volumineux pour être contrôlé', '', nom)], ''
    try:
        from .pieces56121 import chiffre
        if chiffre(nom, raw):
            return [_constat('fichier_protege', 'a_confirmer', 'Fichier protégé par mot de passe : contenu non contrôlé', '', nom)], ''
    except Exception:   # noqa: BLE001
        pass
    if ext == '.docx':
        return _docx(nom, raw)
    if ext == '.pdf':
        return _pdf(nom, raw)
    if ext in ('.doc', '.xls', '.xlsx', '.ppt', '.pptx', '.odt', '.ods', '.zip', '.msg', '.eml'):
        return [_constat('fichier_non_examine', 'a_confirmer', 'Contenu de ce type de fichier non examiné', 'Ouvrez-le avant de l’envoyer.', nom)], ''
    return [], ''


def _connus(desk, matter):
    """{adresse: rôle} du dossier : correspondants du registre et parties du registre unique."""
    out = {}
    if not matter:
        return out
    try:
        from .common import load_matters
        m = next((x for x in load_matters(desk.c) if str(x.get('id')) == str(matter)), None) or {}
        for c in m.get('correspondents') or []:
            if '@' in str(c.get('email') or ''):
                out.setdefault(str(c['email']).strip().lower(), str(c.get('role') or 'correspondant'))
    except Exception:   # noqa: BLE001
        pass
    try:
        for adr, role in desk.db.execute("SELECT courriel, role FROM dossier_parties5697 WHERE dossier_id=? AND courriel LIKE '%@%'", (matter,)):
            out[str(adr).strip().lower()] = str(role)
    except sqlite3.Error:
        pass
    return out


def _confidences(desk, matter, textes):
    """5.6.135 : l'envoi livre-t-il, tel quel ou par déduction (« trois cinquièmes de votre créance »), ce que seules les notes du dossier disent ? Tout se lit sur le poste. [(où, passage, raison)]"""
    if desk is None or not matter or not any(t.strip() for _ou, t in textes):
        return []
    try:
        from .fiabilite135 import retirer_confidences
        from .index import DocumentIndex
        index = DocumentIndex(desk.c['state_dir'], desk.c.get('rag'), desk.c.get('ollama'))
        lignes = index.db.execute("SELECT path,substr(text,1,%d) FROM docs WHERE matter=? AND COALESCE(error,'')='' AND COALESCE(text,'')<>'' ORDER BY path LIMIT %d" % (MAX_NOTE, MAX_NOTES), (str(matter),)).fetchall()
        pieces = [{'titre': PurePosixPath(str(p)).stem.replace('_', ' ').replace('-', ' '), 'texte': str(t)} for p, t in lignes]
        return [(ou, x['passage'], x['raison']) for ou, t in textes for x in retirer_confidences(t[:MAX_NOTE], pieces, 'Rédige une lettre à la partie adverse.')[1] if x['raison'] != 'faiblesse de notre dossier']
    except (sqlite3.Error, OSError, KeyError, TypeError, ValueError, AttributeError) as ex:
        desk.audit('controle_envoi_confidences', {'motif': type(ex).__name__})
        return [('', '', 'non controle')]


MAX_NOTE, MAX_NOTES = 40_000, 80


def _montants(texte):
    from .reprise56122 import valeurs
    return {k for k, _f in valeurs(texte or '') if k[0] == 'montant'}


def inspecter(desk, m, matter='', ref=''):
    """Constats sur le manifeste ``m``, écarts depuis la dernière validation et empreinte."""
    constats = []
    corps = (m['texte'] + '\n' + m['html']).strip()
    tous = m['a'] + m['cc'] + m['cci']
    if m['canal'] == 'courriel':
        if not tous:
            constats.append(_constat('sans_destinataire', 'bloquant', 'Aucun destinataire'))
        connus = _connus(desk, matter)
        roles = set(connus.values())
        inconnus = [adr for adr in tous if adr not in connus]
        if matter and connus and inconnus:
            # Aucun destinataire connu du dossier : erreur de dossier ou d'adresse possible (à confirmer) ; sinon simple information.
            grave = 'a_confirmer' if len(inconnus) == len(tous) else 'info'
            constats.append(_constat('destinataire_hors_dossier', grave, 'Destinataire absent des parties et correspondants du dossier', ', '.join(inconnus)))
        for adr in tous:
            role = connus.get(adr)
            if role == 'adverse' and 'conseil_adverse' in roles:
                constats.append(_constat('adverse_represente', 'bloquant', 'Partie adverse représentée par un conseil : écrire à son avocat', adr))
        if m['cci']:
            constats.append(_constat('copie_cachee', 'info', 'Copie cachée (Cci)', ', '.join(m['cci'])))
        if not matter:
            constats.append(_constat('dossier_inconnu', 'info', 'Dossier non identifié : destinataires non rapprochés du dossier'))
    constats += _mentions(corps, 'dans le message')
    constats += _a_verifier(corps, 'dans le message')   # 5.6.126 (lot TV)
    textes = {}
    for f in m['fichiers']:
        c, t = _fichier(f)
        constats += c
        textes[f['nom']] = t
        if PurePosixPath(f['nom']).suffix.lower() == '.docx' and f.get('octets'):   # 5.6.126 (lot CA) : contre-relecture adverse d'office
            from .contre_relecture56126 import constat as _contre
            cr = _contre(desk, matter, f['nom'], f['octets'])
            if cr:
                k = _constat('contre_relecture', 'a_confirmer', cr['libelle'], cr['detail'][:240], f['nom'])
                k['elements'] = cr['detail']
                constats.append(k)
    if m['canal'] == 'courriel' and CI_JOINT.search(corps) and not m['fichiers']:
        constats.append(_constat('piece_annoncee_absente', 'a_confirmer', 'Le message annonce une pièce jointe, mais aucun fichier n’est joint'))
    montants_corps = _montants(corps)
    lus = [t for t in textes.values() if t]
    if montants_corps and lus:
        pieces = set().union(*(_montants(t) for t in lus))
        absents = sorted(montants_corps - pieces)
        if pieces and absents:
            constats.append(_constat('montant_absent_des_pieces', 'a_confirmer', 'Montant du message absent des pièces jointes',
                                     ', '.join('%s €' % (format(c // 100, ',').replace(',', ' ')) for _g, c in absents[:3])))
    limite = set()
    try:   # 5.6.122 (HV8) : montant de la limite fixée par le client (fiche « Objectif et mandat ») ; jamais affiché ici
        from .strategie56122 import montants_limite
        limite = montants_limite(desk, matter) if desk is not None else set()
    except Exception:   # noqa: BLE001
        pass
    if limite:
        ou = (['le message'] if {c for _g, c in montants_corps} & limite else []) + [n for n, t in textes.items() if t and {c for _g, c in _montants(t)} & limite]
        if ou:
            constats.append(_constat('limite_mandat', 'bloquant', 'Montant de la limite fixée par le client présent dans l’envoi', ', '.join(ou)))
    au_client = m['canal'] == 'courriel' and tous and all(_connus(desk, matter).get(adr) == 'client' for adr in tous)
    for ou, passage, raison in [] if au_client else _confidences(desk, matter, [('le message', corps)] + [(n, t) for n, t in textes.items() if t])[:6]:
        if raison == 'non controle':
            constats.append(_constat('confidence_non_controlee', 'a_confirmer', 'Confidences du dossier non comparées à cet envoi', 'Relisez le message et ses pièces avant de l’envoyer.'))
        else:
            constats.append(_constat('confidence_dossier', 'a_confirmer', 'Peut révéler une confidence du client (%s)' % raison, '%s : « %s »' % (ou, passage), '' if ou == 'le message' else ou))
    par_nom = {}
    for nom, t in textes.items():
        par_nom.setdefault(PurePosixPath(nom).stem.lower(), {})[PurePosixPath(nom).suffix.lower()] = t
    for stem, paire in par_nom.items():
        if paire.get('.docx') and paire.get('.pdf'):
            from .reprise56122 import valeurs
            a, b = {k for k, _ in valeurs(paire['.docx'])}, {k for k, _ in valeurs(paire['.pdf'])}
            if a != b:
                constats.append(_constat('word_pdf_differents', 'a_confirmer', 'Le Word et le PDF « %s » ne portent pas les mêmes montants ou dates' % stem,
                                         '%d valeur(s) différente(s)' % len(a ^ b)))
    fp = empreinte(m)
    derniere = _derniere(desk, ref) if ref else None
    ecarts = _ecarts(json.loads(derniere['resume']), _resume(m)) if derniere and derniere['empreinte'] != fp else []
    ordre = {g: i for i, g in enumerate(GRAVITES)}
    constats.sort(key=lambda c: ordre[c['gravite']])
    return {'constats': constats, 'empreinte': fp, 'ecarts': ecarts, 'resume': _resume(m),
            'valide': bool(derniere and derniere['empreinte'] == fp),
            'a_valider': any(c['gravite'] != 'info' for c in constats)}


def _resume(m):
    """Ce qui se compare d'une validation à l'autre (sans le texte des messages)."""
    return {'canal': m['canal'], 'expediteur': m['expediteur'], 'a': m['a'], 'cc': m['cc'], 'cci': m['cci'],
            'objet_sha': hashlib.sha256(m['objet'].encode()).hexdigest(), 'corps_sha': hashlib.sha256(' '.join((m['texte'] + m['html']).split()).encode()).hexdigest(),
            'fichiers': {f['nom']: f['sha256'] for f in m['fichiers']}}


def _ecarts(avant, apres):
    out = []
    for cle, ajout, retrait in (('a', 'Destinataire ajouté', 'Destinataire retiré'), ('cc', 'Copie ajoutée', 'Copie retirée'),
                                ('cci', 'Copie cachée ajoutée', 'Copie cachée retirée'), ('expediteur', 'Expéditeur ajouté', 'Expéditeur retiré')):
        for x in sorted(set(apres.get(cle, [])) - set(avant.get(cle, []))):
            out.append('%s : %s' % (ajout, x))
        for x in sorted(set(avant.get(cle, [])) - set(apres.get(cle, []))):
            out.append('%s : %s' % (retrait, x))
    if avant.get('canal') != apres.get('canal'):
        out.append('Canal modifié')
    if avant.get('objet_sha') != apres.get('objet_sha'):
        out.append('Objet modifié')
    if avant.get('corps_sha') != apres.get('corps_sha'):
        out.append('Corps du message modifié')
    fa, fb = avant.get('fichiers', {}), apres.get('fichiers', {})
    out += ['Fichier ajouté : %s' % n for n in sorted(set(fb) - set(fa))]
    out += ['Fichier retiré : %s' % n for n in sorted(set(fa) - set(fb))]
    out += ['Fichier modifié : %s' % n for n in sorted(set(fa) & set(fb)) if fa[n] != fb[n]]
    return out


# ------------------------------------------------------------------------------------------------------------------- validation
def schema(desk):
    desk.db.executescript(SCHEMA)


def _derniere(desk, ref):
    try:
        schema(desk)
        return desk.db.execute("SELECT * FROM hv7_validations WHERE ref=? AND etat='valide' ORDER BY le DESC, rowid DESC LIMIT 1", (ref,)).fetchone()
    except sqlite3.Error:
        return None


def actif(desk):
    try:
        return desk.settings(REGLAGE, True) is not False
    except Exception:   # noqa: BLE001
        return True


def valider(desk, acteur, m, matter, ref, empreinte_vue, acquittes):
    """L'avocat valide ce qu'il a vu : même empreinte, chaque point bloquant ou à confirmer coché. La validation précédente est remplacée."""
    if acteur[1] not in ROLES:
        raise Stop('role_insuffisant')
    r = inspecter(desk, m, matter, ref)
    if r['empreinte'] != empreinte_vue:
        raise Stop('controle_envoi_perime')
    a_cocher = {c['cle'] for c in r['constats'] if c['gravite'] != 'info'}
    if not a_cocher <= set(acquittes or ()):
        raise Stop('controle_envoi_acquittement')
    from datetime import datetime, timezone
    maintenant = datetime.now(timezone.utc).isoformat(timespec='seconds')
    schema(desk)
    with desk.db:
        desk.db.execute("UPDATE hv7_validations SET etat='remplacee', cause='nouvelle validation' WHERE ref=? AND etat='valide'", (ref,))
        desk.db.execute('INSERT INTO hv7_validations(id,ref,canal,matter,empreinte,acquittes,resume,acteur,le) VALUES(?,?,?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex, ref, m['canal'], matter or '', r['empreinte'], json.dumps(sorted(a_cocher)),
                         json.dumps(r['resume'], ensure_ascii=False), str(acteur[0])[:120], maintenant))
    desk.audit('controle_envoi56122_valide', {'canal': m['canal'], 'matter': matter, 'constats': len(a_cocher), 'fichiers': len(m['fichiers'])})
    return {'ok': True, 'empreinte': r['empreinte'], 'message': 'Vérification enregistrée. Tout changement ultérieur demandera une nouvelle vérification.'}


def exiger(desk, m, matter, ref):
    """Au départ (et à l'aperçu) : sans constat, rien n'est demandé ; sinon une validation de CE contenu exact ; une validation dont le
    contenu a changé depuis n'a plus d'effet."""
    if not actif(desk):
        return None
    r = inspecter(desk, m, matter, ref)
    derniere = _derniere(desk, ref) if ref else None
    if derniere and derniere['empreinte'] != r['empreinte']:
        raise Stop('controle_envoi_a_revalider')
    if r['a_valider'] and not r['valide']:
        raise Stop('controle_envoi_a_valider')
    return r


def ref_message(msg):
    return str(msg.get('X-AxiorHub-Draft-Key') or msg.get('Message-ID') or '').strip()[:300] or (
        'sans-ref:' + hashlib.sha256((str(msg.get('Subject', '')) + str(msg.get('To', ''))).encode()).hexdigest()[:24])


# ------------------------------------------------------------------------------------------------------------------- sources et routes
def _brouillon(desk, acteur, uid, validity, compte=''):
    """Brouillon tel qu'il partira (même lecture que l'envoi) ; dossier retrouvé par le serveur et relu pour ce compte.
    5.6.129 (lot B, étape 3) : ``compte`` : brouillon d'un compte de messagerie ajouté."""
    from .web490 import brouillon_controle
    msg, matter = brouillon_controle(desk, uid, validity, compte)
    if matter:
        from .acces5697 import peut_lire_dossier
        if not peut_lire_dossier(desk, acteur, matter):
            raise Stop('introuvable')
    return manifeste_message(msg), matter, ref_message(msg)


def _session_word(desk, acteur, sid):
    """Copie de travail de la vue scindée : contrôle du fichier seul (aucune validation d'envoi)."""
    from . import vue_scindee56122 as V
    s = V._session(desk, sid, acteur[0])
    if s['matter']:
        from .acces5697 import peut_lire_dossier
        if not peut_lire_dossier(desk, acteur, s['matter']):
            raise Stop('introuvable')
    return manifeste_fichiers([{'nom': PurePosixPath(s['path']).name, 'octets': bytes(s['docx'])}], 'document'), s['matter'], ''


def _source(desk, acteur, data, auth=None):
    if isinstance(data.get('publication'), dict) or data.get('reponse_client'):   # 5.6.122 (HV7, suite) : espace client
        from .espace_client56120 import manifeste_controle
        return manifeste_controle(desk, acteur, data)
    if data.get('operation'):   # recommandé, courrier ou signature d'un document chez un prestataire
        from .connexions5652 import manifeste_controle
        return manifeste_controle(desk, acteur[0], acteur[1], str(data['operation']))
    if data.get('signature'):   # demande de signature (plusieurs PDF, signataires)
        from .signature56117 import manifeste_controle
        return manifeste_controle(desk, auth, acteur, str(data['signature']))
    if data.get('portail'):   # 5.6.122 (HV7, suite) : envoi préparé pour un portail (message exact et pièces)
        from .envoi_portail56111 import manifeste_controle
        return manifeste_controle(desk, acteur, str(data['portail']))
    if data.get('partage'):   # partage au client (paquet ou lien Nextcloud)
        from .partage_client56109 import manifeste_controle
        return manifeste_controle(desk, acteur, str(data['partage']))
    if isinstance(data.get('remise'), dict):   # remise directe (API de gestion)
        from .remises5697 import manifeste_controle
        return manifeste_controle(desk, acteur, data['remise'].get('dossier'), data['remise'])
    if data.get('session'):
        return _session_word(desk, acteur, str(data['session']))
    if data.get('uid'):
        return _brouillon(desk, acteur, str(data['uid']), str(data.get('uidvalidity') or data.get('validity') or ''), str(data.get('compte') or ''))
    raise Stop('controle_envoi_source')


def vue_inspection(desk, acteur, data, auth=None):
    m, matter, ref = _source(desk, acteur, data, auth)
    r = inspecter(desk, m, matter, ref)
    r['envoi'] = {'canal': m['canal'], 'a': m['a'], 'cc': m['cc'], 'cci': m['cci'], 'objet': m['objet'],
                  'fichiers': [{'nom': f['nom'], 'taille': f['taille']} for f in m['fichiers']]}
    r['validable'] = bool(ref)
    r.pop('resume', None)
    return r


def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'inspecter':
            return out(vue_inspection(desk, (owner, role), data, auth))
        m, matter, ref = _source(desk, (owner, role), data, auth)
        if not ref:
            raise Stop('controle_envoi_source')
        acq = data.get('acquittes') if isinstance(data.get('acquittes'), list) else []
        return out(valider(desk, (owner, role), m, matter, ref, str(data.get('empreinte') or ''), [str(x) for x in acq]))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': MESSAGES.get(code) or explain(code)},
                   STATUTS.get(code) or {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'route_inconnue': '404 Not Found',
                                         'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '422 Unprocessable Entity'))

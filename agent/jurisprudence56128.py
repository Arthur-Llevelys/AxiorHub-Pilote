"""5.6.128 (P5) : mode Bunker — décisions et conventions collectives hors ligne (données ouvertes de la DILA).

Décision de l'avocat (cahier 5.6.128, P5, 20 décembre 2026) : la copie locale des codes (``legi56126``) s'étend, sur les mêmes principes,
aux décisions et aux conventions collectives, pour vérifier une décision citée sans réseau.

- **Corpus** (choisis un par un par l'administrateur, Paramètres › Mode Bunker) : CASS (Cour de cassation, arrêts publiés), INCA (Cour de
  cassation, inédits), JADE (Conseil d'État, cours et tribunaux administratifs), CONSTIT (Conseil constitutionnel), KALI (conventions
  collectives : convention, IDCC, titre). Source : ``https://echanges.dila.gouv.fr/OPENDATA/<CORPUS>/`` (Licence Ouverte), archive globale
  ``Freemium_<corpus>_global_AAAAMMJJ-HHMMSS.tar.gz`` puis archives de mise à jour ``<CORPUS>_AAAAMMJJ-HHMMSS.tar.gz`` (dont les listes de
  suppression : une décision retirée de la source est retirée de la copie). Importable aussi depuis un fichier (clé USB, poste sans réseau).
- **Lecture en flux** de l'archive (jamais décompressée sur le disque), base séparée ``jurisprudence56128.sqlite3`` dans le dossier d'état.
- **Connecteur** : ``decision(q)`` au contrat de ``textes_verifies56126`` — retrouvée par son numéro (pourvoi, requête, numéro de décision,
  ECLI), texte rendu pour le contrôle des citations (P10) ; ``convention(idcc)`` pour l'IDCC.
Jamais en mode Bunker pour le téléchargement (la copie se fait avant) ; aucun appel réseau à la lecture.
"""
from datetime import datetime, timezone
import html
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import xml.etree.ElementTree as ET

from .common import Stop

CORPUS = {
    'CASS': {'libelle': 'Cour de cassation (arrêts publiés)', 'prefixe': 'JURITEXT', 'juridiction': 'Cour de cassation'},
    'INCA': {'libelle': 'Cour de cassation (arrêts inédits)', 'prefixe': 'JURITEXT', 'juridiction': 'Cour de cassation'},
    'JADE': {'libelle': 'Conseil d’État, cours et tribunaux administratifs', 'prefixe': 'CETATEXT', 'juridiction': ''},
    'CONSTIT': {'libelle': 'Conseil constitutionnel', 'prefixe': 'CONSTEXT', 'juridiction': 'Conseil constitutionnel'},
    'KALI': {'libelle': 'Conventions collectives (KALI)', 'prefixe': 'KALICONT', 'juridiction': ''},
}
SOURCE = 'https://echanges.dila.gouv.fr/OPENDATA/%s/'
BASE = 'jurisprudence56128.sqlite3'
TEXTE_MAX = 400_000
_FICHIER = re.compile(r'((?:JURITEXT|CETATEXT|CONSTEXT|KALICONT)\d{12})\.xml$')
_IDENT = re.compile(r'(?:JURITEXT|CETATEXT|CONSTEXT|KALICONT)\d{12}')
EXPORT_EXCLUES = tuple((t, 'Copie locale de décisions et de conventions publiques (open data de la DILA), recalculable par un nouveau téléchargement ; '
                            'aucune donnée propre au cabinet.') for t in ('decisions', 'numeros', 'conventions', 'meta', 'resumes', 'applique', 'mots_resumes'))   # 5.6.128 (P5)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS decisions(id TEXT PRIMARY KEY, corpus TEXT NOT NULL, juridiction TEXT NOT NULL, formation TEXT NOT NULL,
    date TEXT NOT NULL, titre TEXT NOT NULL, solution TEXT NOT NULL, ecli TEXT NOT NULL, texte TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS numeros(numero TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(numero, id));
CREATE TABLE IF NOT EXISTS conventions(id TEXT PRIMARY KEY, idcc TEXT NOT NULL, titre TEXT NOT NULL, etat TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS decisions_corpus ON decisions(corpus);
CREATE INDEX IF NOT EXISTS numeros_id ON numeros(id);
CREATE INDEX IF NOT EXISTS conventions_idcc ON conventions(idcc);
CREATE TABLE IF NOT EXISTS meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
'''


def chemin(config):
    return Path(str((config or {}).get('state_dir') or '.')) / BASE


def ouvrir(config):
    db = sqlite3.connect(str(chemin(config)))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    from .juris135 import SCHEMA as RECHERCHE   # 5.6.135 : sommaires, articles appliqués et index des mots
    db.executescript(RECHERCHE)
    return db


def numero_cle(s):
    """Numéro comparable : lettres et chiffres seuls, majuscules (« n° 21-14.490 » → « 2114490 »)."""
    return re.sub(r'[^0-9A-Z]', '', str(s or '').upper().replace('N°', ''))


def etat(config):
    """Par corpus : nombre d'éléments et date du dernier import ; place libre dans le dossier d'état."""
    out = {'corpus': {}, 'place_libre_go': None}
    try:
        out['place_libre_go'] = round(shutil.disk_usage(str(chemin(config).parent)).free / 1e9, 1)
    except OSError:
        pass
    if not chemin(config).exists():
        return out
    db = ouvrir(config)
    try:
        for c in CORPUS:
            n = (db.execute('SELECT COUNT(*) FROM conventions').fetchone()[0] if c == 'KALI'
                 else db.execute('SELECT COUNT(*) FROM decisions WHERE corpus=?', (c,)).fetchone()[0])
            r = db.execute('SELECT valeur FROM meta WHERE cle=?', ('importe_le:' + c,)).fetchone()
            out['corpus'][c] = {'nombre': n, 'importe_le': r[0] if r else ''}
    finally:
        db.close()
    return out


def _texte(element):
    if element is None:
        return ''
    brut = ET.tostring(element, encoding='unicode', method='html')
    brut = re.sub(r'<br\s*/?>|</p>', '\n', brut, flags=re.I)
    return re.sub(r'\n{3,}', '\n\n', html.unescape(re.sub(r'<[^>]+>', '', brut))).strip()


def _t(racine, *chemins):
    for c in chemins:
        v = racine.findtext(c)
        if v and v.strip():
            return v.strip()
    return ''


def lire_decision(xml_octets, corpus):
    """Décision JURI/CETA/CONSTIT (XML de la DILA) → dict, ou ``None`` si illisible."""
    try:
        racine = ET.fromstring(xml_octets)
    except ET.ParseError:
        return None
    ident = _t(racine, './/META_COMMUN/ID')
    if not ident:
        return None
    numeros = {n.text.strip() for n in racine.iter('NUMERO_AFFAIRE') if n.text and n.text.strip()}
    for chemin_num in ('.//META_JURI/NUMERO', './/NUMERO'):
        v = _t(racine, chemin_num)
        if v:
            numeros.add(v)
    ecli = _t(racine, './/ECLI', './/META_JURI/ECLI')
    if ecli:
        numeros.add(ecli)
    from .juris135 import lire
    texte = _texte(racine.find('.//BLOC_TEXTUEL/CONTENU'))[:TEXTE_MAX]
    return {'fiche': lire(racine, corpus, texte), 'id': ident, 'corpus': corpus, 'juridiction': _t(racine, './/JURIDICTION') or CORPUS[corpus]['juridiction'],
            'formation': _t(racine, './/FORMATION'), 'date': _t(racine, './/DATE_DEC')[:10], 'titre': _t(racine, './/TITRE')[:500],
            'solution': _t(racine, './/SOLUTION')[:200], 'ecli': ecli, 'numeros': sorted(numeros),
            'texte': texte}


def lire_convention(xml_octets):
    """Conteneur KALI (convention collective) → {id, idcc, titre, etat}, ou ``None``."""
    try:
        racine = ET.fromstring(xml_octets)
    except ET.ParseError:
        return None
    ident = _t(racine, './/META_COMMUN/ID', './/ID')
    idcc = _t(racine, './/IDCC', './/META_CONTENEUR/NUM', './/NUM')
    if not ident or not re.fullmatch(r'\d{1,4}', idcc or ''):
        return None
    return {'id': ident, 'idcc': idcc.zfill(4), 'titre': _t(racine, './/TITRE', './/TITREFULL')[:500], 'etat': _t(racine, './/ETAT')}


def importer(config, flux, corpus, nom=''):
    """Lit une archive de la DILA (``flux`` : .tar.gz) en flux. Ajoute ou remplace les décisions (ou conventions) du corpus ; applique les
    listes de suppression des archives de mise à jour. Rend ``{'ajoutes', 'retires'}``."""
    if corpus not in CORPUS:
        raise Stop('corpus_inconnu')
    from . import juris135
    prefixe = CORPUS[corpus]['prefixe']
    db = ouvrir(config)
    ajoutes = retires = 0
    try:
        with tarfile.open(fileobj=flux, mode='r|gz') as tar:
            for membre in tar:
                if not membre.isfile():
                    continue
                if 'suppression' in membre.name.lower():
                    f = tar.extractfile(membre)
                    for ident in set(_IDENT.findall((f.read() if f else b'').decode('utf-8', 'replace'))):
                        retires += _retirer(db, ident)
                    continue
                m = _FICHIER.search(membre.name)
                if not m or not m.group(1).startswith(prefixe):
                    continue
                f = tar.extractfile(membre)
                octets = f.read() if f else b''
                if corpus == 'KALI':
                    c = lire_convention(octets)
                    if c:
                        db.execute('INSERT OR REPLACE INTO conventions(id,idcc,titre,etat) VALUES(?,?,?,?)', (c['id'], c['idcc'], c['titre'], c['etat']))
                        ajoutes += 1
                else:
                    d = lire_decision(octets, corpus)
                    if d:
                        db.execute('INSERT OR REPLACE INTO decisions(id,corpus,juridiction,formation,date,titre,solution,ecli,texte) VALUES(?,?,?,?,?,?,?,?,?)',
                                   (d['id'], corpus, d['juridiction'], d['formation'], d['date'], d['titre'], d['solution'], d['ecli'], d['texte']))
                        db.execute('DELETE FROM numeros WHERE id=?', (d['id'],))
                        db.executemany('INSERT OR IGNORE INTO numeros(numero, id) VALUES(?, ?)', [(numero_cle(n), d['id']) for n in d['numeros'] if numero_cle(n)])
                        juris135.poser(db, d['id'], d['date'], d['fiche'])
                        ajoutes += 1
                if ajoutes and ajoutes % 2000 == 0:
                    db.commit()
        if corpus != 'KALI':
            juris135.indexer(db)
            db.execute('INSERT OR REPLACE INTO meta(cle, valeur) VALUES(?, ?)', ('recherche:' + corpus, '1'))
        db.execute('INSERT OR REPLACE INTO meta(cle, valeur) VALUES(?, ?)', ('importe_le:' + corpus, datetime.now(timezone.utc).isoformat(timespec='seconds')))
        if nom:
            db.execute('INSERT OR REPLACE INTO meta(cle, valeur) VALUES(?, ?)', ('archive:' + corpus, str(nom)[:200]))
        db.commit()
    except (tarfile.TarError, OSError, EOFError) as ex:
        db.commit()
        raise Stop('archive_dila_illisible') from ex
    finally:
        db.close()
    return {'ajoutes': ajoutes, 'retires': retires}


def _retirer(db, ident):
    n = db.execute('DELETE FROM decisions WHERE id=?', (ident,)).rowcount + db.execute('DELETE FROM conventions WHERE id=?', (ident,)).rowcount
    db.execute('DELETE FROM numeros WHERE id=?', (ident,))
    from .juris135 import oter
    oter(db, ident)
    return n


def archives(listing, corpus, depuis=''):
    """Archives à lire dans la page d'index de la DILA : la globale la plus récente (si aucune copie : ``depuis`` vide), puis les mises
    à jour postérieures, dans l'ordre. ``depuis`` : horodatage AAAAMMJJ-HHMMSS de la dernière archive lue."""
    globales = sorted(set(re.findall(r'Freemium_%s_global_(\d{8}-\d{6})\.tar\.gz' % corpus.lower(), listing or '')))
    majs = sorted(set(re.findall(r'\b%s_(\d{8}-\d{6})\.tar\.gz' % corpus, listing or '')))
    out = []
    if not depuis:
        if not globales:
            return []
        depuis = globales[-1]
        out.append('Freemium_%s_global_%s.tar.gz' % (corpus.lower(), depuis))
    out += ['%s_%s.tar.gz' % (corpus, h) for h in majs if h > depuis]
    return out


def telecharger(desk, corpus, ouvrir_url=None):
    """Travail de l'administrateur : archive globale puis mises à jour du corpus (jamais en mode Bunker)."""
    from .bunker56126 import actif as bunker
    if corpus not in CORPUS:
        raise Stop('corpus_inconnu')
    if bunker(desk.c.get('state_dir')):
        raise Stop('mode_bunker')
    if ouvrir_url is None:
        import urllib.request

        def ouvrir_url(url):
            from .passerelle5689 import presenter
            presenter('GET', url, controler=True)   # journal des sorties et politique (refus en mode Bunker)
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub'}), timeout=300)   # noqa: S310 (adresse fixe, https)
    source = SOURCE % corpus
    with ouvrir_url(source) as r:
        listing = r.read(4_000_000).decode('utf-8', 'replace')
    db = ouvrir(desk.c)
    try:
        r = db.execute('SELECT valeur FROM meta WHERE cle=?', ('archive:' + corpus,)).fetchone()
        if corpus != 'KALI' and db.execute('SELECT 1 FROM meta WHERE cle=?', ('recherche:' + corpus,)).fetchone() is None:
            r = None      # 5.6.135 : copie d'une version antérieure, sans sommaires : reprise depuis l'archive complète pour être cherchable
    finally:
        db.close()
    m = re.search(r'(\d{8}-\d{6})', r[0]) if r else None
    deja = m.group(1) if m else ''
    a_lire = archives(listing, corpus, deja)
    if not a_lire and not deja:
        raise Stop('archive_dila_introuvable')
    total = {'ajoutes': 0, 'retires': 0, 'archives': []}
    for nom in a_lire:
        with ouvrir_url(source + nom) as flux:
            res = importer(desk.c, flux, corpus, nom=nom)
        total['ajoutes'] += res['ajoutes']
        total['retires'] += res['retires']
        total['archives'].append(nom)
    return total


def job(desk, args=None):
    args = args or {}
    corpus = str(args.get('corpus') or '').upper()
    if args.get('fichier'):
        p = Path(str(args['fichier']))
        with p.open('rb') as f:
            return {'archive': p.name, **importer(desk.c, f, corpus, nom=p.name)}
    return telecharger(desk, corpus)


def present(config):
    """Vrai si au moins une décision est copiée (le connecteur local peut alors vérifier des décisions)."""
    return any(v['nombre'] for c, v in etat(config)['corpus'].items() if c != 'KALI')


def decision(config, q):
    """Décision par son numéro (``q['numero']``, éventuellement ``q['court']``) au contrat de ``textes_verifies56126`` : ``None`` si absente
    de la copie (jamais « inexistante » : la copie ne couvre que les corpus importés)."""
    cle = numero_cle((q or {}).get('numero'))
    if len(cle) < 4 or not chemin(config).exists():
        return None
    db = ouvrir(config)
    try:
        lignes = [dict(r) for r in db.execute('SELECT d.* FROM numeros n JOIN decisions d ON d.id=n.id WHERE n.numero=? ORDER BY d.date DESC', (cle,))]
    finally:
        db.close()
    cour = str((q or {}).get('court') or '').casefold()
    if cour:
        lignes = [l for l in lignes if cour[:5] in l['juridiction'].casefold()] or lignes
    if not lignes:
        return None
    d = lignes[0]
    genre = {'JADE': 'ceta', 'CONSTIT': 'cons'}.get(d['corpus'], 'juri')
    return {'id': d['id'], 'source_url': 'https://www.legifrance.gouv.fr/%s/id/%s' % (genre, d['id']), 'texte': d['texte'], 'zones': None,
            'date': d['date'], 'juridiction': d['juridiction'], 'solution': d['solution']}


def convention(config, idcc):
    """Convention collective par son IDCC dans la copie locale, ou ``None``."""
    idcc = str(idcc or '').strip().lstrip('0').zfill(4)
    if not re.fullmatch(r'\d{4}', idcc) or not chemin(config).exists():
        return None
    db = ouvrir(config)
    try:
        r = db.execute('SELECT * FROM conventions WHERE idcc=? ORDER BY etat', (idcc,)).fetchone()
    finally:
        db.close()
    return dict(r) if r else None

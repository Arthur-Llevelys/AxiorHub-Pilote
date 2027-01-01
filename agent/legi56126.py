"""5.6.126 (lot BK), refait en 5.6.135 (LOI-1, P0-08 à P0-10) : copie locale des codes et des lois (données ouvertes LEGI de la DILA), lue sans réseau.

- **Source** : archive « Freemium_legi_global_AAAAMMJJ-HHMMSS.tar.gz » (https://echanges.dila.gouv.fr/OPENDATA/LEGI/, Licence Ouverte), environ 1,3 Go, puis une archive
  « LEGI_AAAAMMJJ-HHMMSS.tar.gz » par jour. Téléchargées sur demande de l'administrateur (``legi56126_telecharger``, jamais en mode Bunker), ou importées d'un fichier.
- **Contenu** : tous les codes, et les lois, ordonnances et décrets non codifiés, avec TOUTES leurs versions : numéro, état, début, fin, texte, place dans le plan,
  « nota » (entrée en vigueur, dispositions transitoires) et renvois. Les arrêtés ne sont pas repris.
- **Générations** : chaque import construit une base à part (``legi135/legi-….sqlite3``). Elle n'est mise en service, d'un seul coup, qu'une fois lue jusqu'au bout et contrôlée.
  Un import interrompu ne change rien à la base en service ; la précédente est gardée. Une mise à jour s'applique, suppressions comprises, sur une copie.
- **Connecteur** (``ConnecteurLocal``) au contrat de ``textes_verifies56126`` : version en vigueur à la date demandée. La recherche par mots est dans ``droit135``.
"""
from datetime import date, datetime, timezone
import html

import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import tarfile
import threading
import xml.etree.ElementTree as ET

from .common import Stop, fold

CODES = {'LEGITEXT000006070721': 'Code civil', 'LEGITEXT000005634379': 'Code de commerce', 'LEGITEXT000006072050': 'Code du travail',
         'LEGITEXT000006069565': 'Code de la consommation', 'LEGITEXT000006070716': 'Code de procédure civile',
         'LEGITEXT000025024948': 'Code des procédures civiles d\'exécution', 'LEGITEXT000006070719': 'Code pénal'}
CATALOGUE = Path(__file__).resolve().parent / 'data' / 'codes135.json'      # identifiants et noms de tous les codes, relevés dans l'archive officielle
SOURCE = 'https://echanges.dila.gouv.fr/OPENDATA/LEGI/'
BASE = 'legi56126.sqlite3'            # base des versions 5.6.126 à 5.6.134 : lue tant qu'aucune génération n'existe
DOSSIER, ACTIVE = 'legi135', 'active.json'
FIN_OUVERTE = '2999-01-01'
NATURES = frozenset({'CODE', 'LOI', 'LOI_ORGANIQUE', 'LOI_CONSTIT', 'LOI_PROGRAMME', 'CONSTITUTION', 'ORDONNANCE', 'DECRET', 'DECRET_LOI'})
RECHERCHE_DEPUIS = '2005-01-01'       # une version finie avant se lit par son numéro ; elle n'entre pas dans la recherche par mots
RENVOIS_MAX = 40
PLACE_COMPLETE = 12_000_000_000       # archive reçue, base en construction et base en service
_CHEMIN = re.compile(r'/article/.*?(LEGIARTI\d{12})\.xml$')
_BALISE = re.compile(rb'<TEXTE\b[^>]*>', re.S)
_MISE_A_JOUR = re.compile(r'^LEGI_(\d{8}-\d{6})\.tar\.gz$')
_GLOBALE = re.compile(r'^Freemium_legi_global_(\d{8}-\d{6})\.tar\.gz$')
_CLE = "replace(replace(replace(upper(num),' ',''),'.',''),'*','')"      # « L. 441-10 », « L441-10 » et « 293 B », « 293B » : un seul article
SCHEMA = '''
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, legitext TEXT NOT NULL, num TEXT NOT NULL, etat TEXT NOT NULL, debut TEXT NOT NULL,
    fin TEXT NOT NULL, texte TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS articles_cle ON articles(legitext, %s);
CREATE TABLE IF NOT EXISTS fiches(id TEXT PRIMARY KEY, plan TEXT NOT NULL, nota TEXT NOT NULL, renvois TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS textes(id TEXT PRIMARY KEY, titre TEXT NOT NULL, court TEXT NOT NULL, nature TEXT NOT NULL, num TEXT NOT NULL, cle TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS textes_cle ON textes(cle);
CREATE INDEX IF NOT EXISTS textes_num ON textes(num);
CREATE TABLE IF NOT EXISTS meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
''' % _CLE
MOTS = "CREATE VIRTUAL TABLE IF NOT EXISTS mots USING fts5(titre, plan, texte, content='', tokenize='unicode61 remove_diacritics 2')"
_VERROU = threading.Lock()


def _norme(s):
    s = fold(html.unescape(str(s or ''))).replace('\u2019', "'")
    return re.sub(r'\s+', ' ', s).strip()


def _catalogue():
    try:
        return {str(k): str(v) for k, v in json.loads(CATALOGUE.read_text(encoding='utf-8'))['codes'].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


_PAR_NOM = {_norme(v): k for k, v in {**_catalogue(), **CODES}.items()}


def cle_numero(num):
    """« L. 441‑10 » → « L441-10 » : la forme que compare l'index."""
    s = re.sub(r'[\s.*\xa0\u202f]', '', re.sub(r'[\u2010-\u2015\u2212]', '-', str(num or ''))).upper()
    return re.sub(r'(?<=\d)-(?=(?:BIS|TER|QUATER|QUINQUIES|SEXIES|SEPTIES|OCTIES|NONIES|DECIES)(?![A-Z]{2}))', '', s)      # « 9-bis » et « 9 bis »


# ------------------------------------------------------------------------------------------------ générations
def dossier(config):
    return Path(str((config or {}).get('state_dir') or '.')) / DOSSIER


def _active(config):
    try:
        d = json.loads((dossier(config) / ACTIVE).read_text(encoding='utf-8'))
        return d if isinstance(d, dict) and re.fullmatch(r'legi-[\w-]+\.sqlite3', str(d.get('base') or '')) else {}
    except (OSError, ValueError):
        return {}


def chemin(config):
    """La base en service : la génération active, à défaut la précédente, à défaut celle des anciennes versions."""
    d = _active(config)
    for nom in (d.get('base'), d.get('precedente')):
        if nom and (dossier(config) / str(nom)).is_file():
            return dossier(config) / str(nom)
    return Path(str((config or {}).get('state_dir') or '.')) / BASE


def _connecter(p):
    db = sqlite3.connect(str(p), timeout=30)
    db.row_factory = sqlite3.Row
    return db


def ouvrir(config):
    db = _connecter(chemin(config))
    db.executescript(SCHEMA)
    return db


def cherchable(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='mots'").fetchone() is not None


def etat(config):
    """{'articles', 'codes', 'textes', 'importe_le', 'au' (date des données), 'cherchable'}. Lecture seule : aucune base n'est créée."""
    vide = {'articles': 0, 'codes': [], 'textes': 0, 'importe_le': '', 'au': '', 'cherchable': False}
    if not chemin(config).exists():
        return vide
    db = ouvrir(config)
    try:
        meta = {r[0]: r[1] for r in db.execute('SELECT cle, valeur FROM meta')}
        if meta.get('comptes'):                             # relevés à l'import : compter un million de lignes à chaque écran serait lent
            comptes = json.loads(meta['comptes'])
        else:
            codes = [r[0] for r in db.execute('SELECT DISTINCT legitext FROM articles')]
            comptes = {'articles': db.execute('SELECT COUNT(*) FROM articles').fetchone()[0], 'codes': [x for x in codes if x.startswith('LEGITEXT')], 'textes': len(codes)}
        return {**vide, **comptes, 'importe_le': meta.get('importe_le', ''), 'au': jour_archive(meta.get('archive', '')), 'cherchable': cherchable(db)}
    finally:
        db.close()


def jour_archive(nom):
    """Date des données : celle de la dernière archive appliquée."""
    m = re.search(r'_(\d{4})(\d{2})(\d{2})-\d{6}', str(nom or ''))
    return '-'.join(m.groups()) if m else ''


def _promouvoir(config, provisoire, nom):
    """Mise en service d'un seul coup : le nom de la base active change, le fichier des lecteurs en cours reste lisible. La précédente est gardée, les plus anciennes partent."""
    d, avant = dossier(config), _active(config)
    marque = re.sub(r'\W', '', str(nom or ''))[-20:] + '-' + datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S%f')
    base = 'legi-%s.sqlite3' % marque
    os.replace(provisoire, d / base)
    ecrit = d / (ACTIVE + '.tmp')
    ecrit.write_text(json.dumps({'base': base, 'precedente': avant.get('base') or '', 'archive': str(nom)[:200]}), encoding='utf-8')   # garde56109 : base exclue (petit fichier JSON, pas une base)
    os.replace(ecrit, d / ACTIVE)
    for p in d.glob('legi-*.sqlite3'):
        if p.name not in (base, avant.get('base')):
            try:
                p.unlink()
            except OSError:                                 # encore lue (Windows) : elle partira au prochain import
                pass


def precedente(config):
    """Une génération précédente est-elle gardée ?"""
    nom = _active(config).get('precedente')
    return bool(nom) and (dossier(config) / nom).is_file()


def revenir(config):
    """Remet en service la génération précédente. Vrai si elle existait."""
    d = _active(config)
    if not d.get('precedente') or not (dossier(config) / d['precedente']).is_file():
        return False
    ecrit = dossier(config) / (ACTIVE + '.tmp')
    ecrit.write_text(json.dumps({'base': d['precedente'], 'precedente': d['base'], 'archive': ''}), encoding='utf-8')
    os.replace(ecrit, dossier(config) / ACTIVE)
    return True


# ------------------------------------------------------------------------------------------------ lecture d'une fiche
_BLOCS = re.compile(r'<br\s*/?>|</p>|</div>|</tr>|</li>', re.I)


def _texte(element):
    if element is None:
        return ''
    brut = _BLOCS.sub('\n', ET.tostring(element, encoding='unicode', method='html').replace('\n', ' '))
    brut = html.unescape(re.sub(r'<[^>]+>', '', re.sub(r'</t[dh]>', ' | ', brut)))
    lignes = [' '.join(x.split()) for x in brut.split('\n')]
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(lignes)).strip()


def _plan(ctx, jour):
    """« Livre IV › Titre IV › Chapitre Ier » : les intitulés en vigueur au début de la version."""
    out, noeud = [], ctx.find('TM')
    while noeud is not None and len(out) < 12:
        titres = noeud.findall('TITRE_TM')
        t = next((x for x in titres if (x.get('debut') or '') <= jour < (x.get('fin') or FIN_OUVERTE)), titres[-1] if titres else None)
        if t is not None and (t.text or '').strip():
            out.append(' '.join(t.text.split()))
        noeud = noeud.find('TM')
    return ' \u203a '.join(out)


def _renvois(racine):
    """Les articles que celui-ci cite lui-même : [[texte, numéro]]."""
    out = []
    for x in racine.iter('LIEN'):
        if x.get('typelien') == 'CITATION' and x.get('sens') == 'source' and x.get('num') and x.get('cidtexte'):
            paire = [x.get('cidtexte'), x.get('num')]
            if paire not in out:
                out.append(paire)
    return out[:RENVOIS_MAX]


def lire_article(xml_octets):
    """Article LEGI (XML) → {id, legitext, num, etat, debut, fin, texte, titre, court, nature, num_texte, plan, nota, renvois} ou ``None``."""
    if b'<!DOCTYPE' in xml_octets[:2000] or b'<!ENTITY' in xml_octets[:4000]:      # les fiches officielles n'en ont pas : rien à développer
        return None
    try:
        racine = ET.fromstring(xml_octets)
    except ET.ParseError:
        return None
    ident = (racine.findtext('.//META_COMMUN/ID') or '').strip()
    meta, ctx = racine.find('.//META_ARTICLE'), racine.find('.//CONTEXTE/TEXTE')
    if not re.fullmatch(r'LEGIARTI\d{12}', ident) or meta is None:
        return None
    g = lambda nom, defaut='': (meta.findtext(nom) or defaut).strip()   # noqa: E731
    debut, titres = g('DATE_DEBUT'), ctx.findall('TITRE_TXT') if ctx is not None else []
    titre = next((x for x in titres if (x.get('debut') or '') <= debut < (x.get('fin') or FIN_OUVERTE)), titres[-1] if titres else None)
    return {'id': ident, 'legitext': (ctx.get('cid') if ctx is not None else '') or '', 'num': g('NUM'), 'etat': g('ETAT'), 'debut': debut, 'fin': g('DATE_FIN', FIN_OUVERTE),
            'texte': _texte(racine.find('.//BLOC_TEXTUEL/CONTENU')), 'titre': ' '.join((titre.text or '').split()) if titre is not None else '',
            'court': (titre.get('c_titre_court') or '') if titre is not None else '', 'nature': (ctx.get('nature') or 'CODE') if ctx is not None else '',
            'num_texte': (ctx.get('num') or '') if ctx is not None else '', 'plan': _plan(ctx, debut) if ctx is not None else '',
            'nota': _texte(racine.find('.//NOTA/CONTENU'))[:6000], 'renvois': _renvois(racine)}


# ------------------------------------------------------------------------------------------------ import
def _rang(ident):
    return int(ident[8:])


def _oter(db, ident):
    """Retire un article et ses mots (l'index sans contenu demande les valeurs d'origine)."""
    r = db.execute('SELECT a.rowid, a.texte, a.num, a.fin, a.legitext, f.plan FROM articles a LEFT JOIN fiches f ON f.id=a.id WHERE a.id=?', (ident,)).fetchone()
    if r is None:
        return False
    if r['fin'] >= RECHERCHE_DEPUIS and r['texte']:
        t = db.execute('SELECT court FROM textes WHERE id=?', (r['legitext'],)).fetchone()
        db.execute("INSERT INTO mots(mots, rowid, titre, plan, texte) VALUES('delete',?,?,?,?)", (_rang(ident), (t[0] if t else ''), r['plan'] or '', r['texte']))
    db.execute('DELETE FROM articles WHERE id=?', (ident,))
    db.execute('DELETE FROM fiches WHERE id=?', (ident,))
    return True


def _poser(db, a, neuve):
    if not neuve:
        _oter(db, a['id'])
    court = a['court'] or a['titre']
    connu = db.execute('SELECT court FROM textes WHERE id=?', (a['legitext'],)).fetchone()
    if connu is None:
        db.execute('INSERT INTO textes VALUES(?,?,?,?,?,?)', (a['legitext'], a['titre'] or court, court, a['nature'], a['num_texte'], _norme(a['titre'] or court)))
    else:
        court = connu[0]                                    # l'index des mots a été écrit avec ce titre : il sert aussi à en retirer l'article
    db.execute('INSERT OR REPLACE INTO articles(id,legitext,num,etat,debut,fin,texte) VALUES(?,?,?,?,?,?,?)', (a['id'], a['legitext'], a['num'], a['etat'], a['debut'], a['fin'], a['texte']))
    db.execute('INSERT OR REPLACE INTO fiches VALUES(?,?,?,?)', (a['id'], a['plan'], a['nota'], json.dumps(a['renvois'], ensure_ascii=False) if a['renvois'] else ''))
    if a['fin'] >= RECHERCHE_DEPUIS and a['texte']:
        db.execute('INSERT INTO mots(rowid, titre, plan, texte) VALUES(?,?,?,?)', (_rang(a['id']), court, a['plan'], a['texte']))


def _garde(entete, codes):
    """Tri rapide, avant toute analyse : le texte dont relève l'article est-il de ceux que la copie garde ?"""
    m = _BALISE.search(entete)
    cid, nature = (re.search(rb'\b%s="([^"]*)"' % x, m[0] if m else b'') for x in (b'cid', b'nature'))
    return bool(cid) and (cid[1].decode() in codes if codes else (nature[1].decode() if nature else 'CODE') in NATURES)


def lire_archive(db, flux, codes=None, neuve=True, arret=None):
    """Applique une archive entière à ``db`` (une transaction, close par l'appelant). Rend (articles lus, articles retirés). Une fiche déplacée (retirée ici, rendue là) reste."""
    lus, partis, n = set(), set(), 0
    with tarfile.open(fileobj=flux, mode='r|gz') as tar:
        for membre in tar:
            if arret and n % 500 == 0:
                arret()
            if not membre.isfile():
                continue
            if membre.name.endswith('liste_suppression_legi.dat'):
                partis |= set(re.findall(r'/(LEGIARTI\d{12})\s*$', tar.extractfile(membre).read(50_000_000).decode('utf-8', 'replace'), re.M))
                continue
            m = _CHEMIN.search(membre.name)
            if not m or membre.size > 20_000_000:
                continue
            brut = tar.extractfile(membre).read()
            if not _garde(brut, codes):
                continue
            a = lire_article(brut)
            if not a or not a['num'] or not a['legitext'] or a['id'] != m[1]:
                continue
            _poser(db, a, neuve and a['id'] not in lus)
            lus.add(a['id'])
            n += 1
    otes = sum(_oter(db, x) for x in sorted(partis - lus))
    return n, otes


def _place(config, besoin):
    libre = shutil.disk_usage(str(dossier(config))).free
    if libre < besoin:
        raise Stop('espace_disque_legi_insuffisant')


def installer(config, archives, codes=None, arret=None):
    """``archives`` : [(nom, ouvrir() → flux binaire)], dans l'ordre. Construit une génération complète puis la met en service. Rien ne change si une archive est illisible."""
    archives = list(archives)
    if not archives:
        return 0
    if not _VERROU.acquire(blocking=False):
        raise Stop('import_legi_deja_en_cours')
    d = dossier(config)
    d.mkdir(parents=True, exist_ok=True)
    provisoire, db, n = d / ('en-cours-%d.part' % os.getpid()), None, 0
    try:
        for reste in d.glob('en-cours-*'):
            reste.unlink(missing_ok=True)
        suite = bool(_MISE_A_JOUR.match(archives[0][0] or ''))
        avant = etat(config)
        if suite:                                           # une mise à jour s'applique sur une copie de la base en service
            if not avant['cherchable']:
                raise Stop('copie_legi_a_installer_d_abord')
            _place(config, int(chemin(config).stat().st_size * 1.3))
            shutil.copyfile(chemin(config), provisoire)   # garde56109 : base exclue (codes officiels : publiée, jamais modifiée, sans donnée du cabinet)
        db = _connecter(provisoire)
        db.execute('PRAGMA journal_mode=OFF')               # fichier jetable tant qu'il n'est pas en service
        db.execute('PRAGMA synchronous=OFF')
        db.execute('PRAGMA cache_size=-200000')
        db.executescript(SCHEMA)
        db.execute(MOTS)
        for i, (nom, ouvrir_flux) in enumerate(archives):
            with ouvrir_flux() as flux:
                lus, _ = lire_archive(db, flux, codes, neuve=not suite and i == 0, arret=arret)
            n += lus
            db.execute("INSERT OR REPLACE INTO meta VALUES('archive', ?)", (str(nom)[:200],))
        comptes = _compter(db)
        if not comptes['articles'] or (not suite and codes is None and avant['cherchable'] and comptes['articles'] < avant['articles'] * .8):
            raise Stop('archive_legi_incomplete')           # jamais une base plus pauvre à la place de la bonne
        db.execute("INSERT OR REPLACE INTO meta VALUES('comptes', ?)", (json.dumps(comptes),))
        db.execute("INSERT OR REPLACE INTO meta VALUES('importe_le', ?)", (datetime.now(timezone.utc).isoformat(timespec='seconds'),))
        db.commit()
        if db.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise Stop('archive_legi_illisible')
        db.close()
        db = None
        with open(provisoire, 'rb+') as f:
            os.fsync(f.fileno())
        _promouvoir(config, provisoire, archives[-1][0])
    except (tarfile.TarError, OSError, EOFError, sqlite3.DatabaseError) as ex:
        raise Stop('archive_legi_illisible') from ex
    finally:
        if db is not None:
            db.close()
        provisoire.unlink(missing_ok=True)
        _VERROU.release()
    return n


def _compter(db):
    r = db.execute('SELECT COUNT(*) FROM articles').fetchone()[0]
    codes = [x[0] for x in db.execute("SELECT id FROM textes WHERE nature='CODE' ORDER BY id")]
    return {'articles': r, 'codes': codes, 'textes': db.execute('SELECT COUNT(*) FROM textes').fetchone()[0]}


def importer(config, flux, codes=None, nom='', arret=None):
    """Une archive (``flux`` : fichier binaire, .tar.gz). ``codes`` : seulement ces textes ; None : tout ce que la copie garde. Rend le nombre d'articles lus."""
    from contextlib import nullcontext
    return installer(config, [(nom, lambda: nullcontext(flux))], codes, arret)


def derniere_archive(listing):
    """Nom de l'archive globale la plus récente dans la page d'index de la DILA."""
    noms = sorted(set(re.findall(r'Freemium_legi_global_\d{8}-\d{6}\.tar\.gz', listing or '')))
    return noms[-1] if noms else None


def mises_a_jour(listing, depuis):
    """Archives quotidiennes postérieures à ``depuis`` (nom d'une archive déjà appliquée), dans l'ordre."""
    m = re.search(r'(\d{8}-\d{6})', str(depuis or ''))
    noms = sorted(set(re.findall(r'(?<![\w-])LEGI_\d{8}-\d{6}\.tar\.gz', listing or '')))
    return [n for n in noms if m and _MISE_A_JOUR.match(n)[1] > m[1]]


def a_faire(listing, config):
    """Les archives à appliquer : les mises à jour qui manquent, ou l'archive complète si la base est absente, ancienne ou en retard sur elle."""
    globale, e = derniere_archive(listing), etat(config)
    en_place = _derniere(config) if e['cherchable'] else ''
    if en_place:
        premiere = min((_MISE_A_JOUR.match(n)[1] for n in re.findall(r'(?<![\w-])LEGI_\d{8}-\d{6}\.tar\.gz', listing or '')), default='')
        if re.search(r'(\d{8}-\d{6})', en_place)[1] >= premiere:      # aucune mise à jour intermédiaire n'a été retirée du dépôt
            return mises_a_jour(listing, en_place)
    return [globale] + mises_a_jour(listing, globale) if globale else []


def _derniere(config):
    db = ouvrir(config)
    try:
        r = db.execute("SELECT valeur FROM meta WHERE cle='archive'").fetchone()
        return r[0] if r and re.search(r'\d{8}-\d{6}', r[0]) else ''
    finally:
        db.close()


def _recevoir(ouvrir_url, nom, cible, arret=None):
    """Télécharge dans un fichier, reprend là où une coupure l'a laissé, contrôle la taille annoncée et la fin de l'archive compressée."""
    import gzip
    for _ in range(6):
        deja = cible.stat().st_size if cible.exists() else 0
        try:
            with ouvrir_url(SOURCE + nom, deja) if deja else ouvrir_url(SOURCE + nom) as r:
                suite = getattr(r, 'status', 200) == 206
                taille = int((getattr(r, 'headers', None) or {}).get('Content-Length') or 0)
                attendu = taille + (deja if suite else 0) if taille else 0
                with cible.open('ab' if suite else 'wb') as f:
                    while bloc := r.read(1 << 20):
                        if arret:
                            arret()
                        f.write(bloc)
        except (OSError, EOFError):
            continue
        if attendu and cible.stat().st_size != attendu:
            continue
        try:
            with gzip.open(cible, 'rb') as g:
                while g.read(1 << 22):
                    if arret:
                        arret()
            return
        except (OSError, EOFError):
            cible.unlink(missing_ok=True)                   # complet mais abîmé : repris du début
    raise Stop('telechargement_legi_interrompu')


def telecharger(desk, ouvrir_url=None):
    """Travail de l'administrateur : ce qui manque (archive complète ou mises à jour) → import (jamais en mode Bunker)."""
    from .bunker56126 import actif as bunker
    if bunker(desk.c.get('state_dir')):
        raise Stop('mode_bunker')
    if ouvrir_url is None:
        import urllib.request

        def ouvrir_url(url, depuis=0):
            from .passerelle5689 import presenter
            presenter('GET', url, controler=True)   # point unique de la passerelle : journal des sorties et politique (refus en mode Bunker)
            tete = {'User-Agent': 'AxiorHub', **({'Range': 'bytes=%d-' % depuis} if depuis else {})}
            return urllib.request.urlopen(urllib.request.Request(url, headers=tete), timeout=120)   # noqa: S310 (adresse fixe, https)
    with ouvrir_url(SOURCE) as r:
        noms = a_faire(r.read(4_000_000).decode('utf-8', 'replace'), desk.c)
    if not noms:
        if etat(desk.c)['cherchable']:
            return {'archive': '', 'articles': 0, 'a_jour': True, 'au': etat(desk.c)['au']}
        raise Stop('archive_legi_introuvable')

    def arret():
        from . import pause5629
        if getattr(desk, 'db', None) is not None:
            pause5629.checkpoint(desk)
    recus = dossier(desk.c) / 'recus'
    recus.mkdir(parents=True, exist_ok=True)
    if _GLOBALE.match(noms[0]):
        _place(desk.c, PLACE_COMPLETE)
    for vieux in recus.iterdir():
        if vieux.name not in noms:
            vieux.unlink(missing_ok=True)
    for nom in noms:
        _recevoir(ouvrir_url, nom, recus / nom, arret)
    n = installer(desk.c, [(nom, _lecteur(recus / nom)) for nom in noms], arret=arret)
    for nom in noms:
        (recus / nom).unlink(missing_ok=True)
    return {'archive': noms[-1], 'articles': n, 'a_jour': True, 'au': etat(desk.c)['au']}


def _lecteur(p):
    return lambda: p.open('rb')


def job(desk, args=None):
    if (args or {}).get('fichier'):
        p = Path(str(args['fichier']))
        return {'archive': p.name, 'articles': installer(desk.c, [(p.name, _lecteur(p))])}
    return telecharger(desk)


# ------------------------------------------------------------------------------------------------ lecture
def texte_de(db, code):
    """Identifiant du texte (code, loi, ordonnance, décret) désigné par ``code``, ou ''. Un nom qui désigne deux textes ne désigne rien."""
    from .refs470 import CODES as ALIAS, canonical_code
    s = str(code or '').strip()
    if re.fullmatch(r'(?:LEGI|JORF)TEXT\d{12}', s):
        return s
    canonique = canonical_code(s)
    for nom in (s, canonique, *ALIAS.get(canonique, ())[:1]):
        cle = _norme(nom)
        if not cle:
            continue
        r = [x[0] for x in db.execute('SELECT id FROM textes WHERE cle=? LIMIT 3', (cle,))]
        if len(r) == 1:
            return r[0]
        if not r and cle in _PAR_NOM:
            return _PAR_NOM[cle]
    m = re.search(r'\b(\d{2,4}-\d{1,5})\b', s)
    nature = re.match(r'\W*(loi|ordonnance|d[ée]cret)', s, re.I)
    if m and nature:
        r = [x[0] for x in db.execute('SELECT id FROM textes WHERE num=? AND nature LIKE ? LIMIT 3', (m[1], fold(nature[1]).upper() + '%'))]
        if len(r) == 1:
            return r[0]
    return ''


def _rendre(db, v, code=''):
    f = db.execute('SELECT plan, nota, renvois FROM fiches WHERE id=?', (v['id'],)).fetchone()
    t = db.execute('SELECT titre, court FROM textes WHERE id=?', (v['legitext'],)).fetchone()
    ancre = 'codes/article_lc' if v['legitext'].startswith('LEGITEXT') else 'loda/article_lc'
    return {'legiarti': v['id'], 'legitext': v['legitext'], 'num': v['num'], 'code': (t['court'] or t['titre']) if t else CODES.get(v['legitext']) or code, 'date_debut': v['debut'],
            'date_fin': v['fin'], 'etat': v['etat'], 'source_url': 'https://www.legifrance.gouv.fr/%s/%s/%s' % (ancre, v['id'], v['debut']), 'hors_date': False,
            'rupture_numerotation': False, 'info_numero': '', 'texte': v['texte'], 'plan': f['plan'] if f else '', 'nota': f['nota'] if f else '',
            'renvois': json.loads(f['renvois']) if f and f['renvois'] else []}


def version(db, legitext, num, jour):
    """La version en vigueur ce jour ; ``{'erreur'}`` si l'article n'existait pas encore ; ``None`` s'il est inconnu."""
    lignes = [dict(r) for r in db.execute('SELECT * FROM articles WHERE legitext=? AND %s=? ORDER BY debut, id' % _CLE, (legitext, cle_numero(num)))]
    exactes = [v for v in lignes if v['num'].upper() == str(num or '').strip().upper()]      # « R*123-4 » et « R123-4 » peuvent coexister
    versions = [v for v in exactes or lignes if v['debut'] < (v['fin'] or FIN_OUVERTE)]      # une version « mort-née » n'a jamais été en vigueur
    if not versions:
        return None
    ici = [v for v in versions if v['debut'] <= jour < (v['fin'] or FIN_OUVERTE)]
    if ici:
        return ici[-1]
    if all(v['debut'] > jour for v in versions):
        return {'erreur': 'not_in_force_at_date'}
    return [v for v in versions if v['debut'] <= jour][-1]      # abrogé avant la date demandée : la dernière version dit l'abrogation


class ConnecteurLocal:
    """Connecteur hors ligne au contrat de ``textes_verifies56126`` (``article`` et ``decision``)."""
    origine = 'copie locale des codes (données LEGI)'

    def __init__(self, config):
        self.config = config

    def article(self, q):
        jour = str(q.get('date') or date.today().isoformat())[:10]
        db = ouvrir(self.config)
        try:
            legitext = texte_de(db, q.get('code'))
            v = version(db, legitext, q.get('num'), jour) if legitext else None
            return v if v is None or v.get('erreur') else _rendre(db, v, str(q.get('code') or ''))
        finally:
            db.close()

    def decision(self, q):
        from .jurisprudence56128 import decision   # 5.6.128 (P5) : décisions copiées (CASS, INCA, JADE, CONSTIT), sinon absente
        return decision(self.config, q)

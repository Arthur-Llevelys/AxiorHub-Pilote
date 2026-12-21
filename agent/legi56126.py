"""5.6.126 (lot BK) : copie locale des codes (données ouvertes LEGI de la DILA) pour vérifier les textes à la date utile, sans réseau.

- **Source** : archive « Freemium_legi_global_AAAAMMJJ-HHMMSS.tar.gz » publiée par la DILA (https://echanges.dila.gouv.fr/OPENDATA/LEGI/,
  Licence Ouverte), environ 1,2 Go, puis archives de mise à jour au même format. Téléchargée par l'administrateur (travail
  ``legi56126_telecharger``, hors mode Bunker), ou importée depuis un fichier (clé USB) quand le poste n'a pas Internet.
- **Extraction** : lecture en flux de l'archive ; seuls les articles des codes choisis sont gardés (``…/LEGITEXT…/article/…/LEGIARTI….xml``),
  avec TOUTES leurs versions (numéro, état, début, fin, texte). Base séparée ``legi56126.sqlite3`` dans le dossier d'état.
- **Codes par défaut** (identifiants vérifiés le 18 décembre 2026) : civil, commerce, travail, consommation, procédure civile, procédures
  civiles d'exécution, pénal. L'administrateur peut en ajouter (identifiant LEGITEXT).
- **Connecteur** (``ConnecteurLocal``) au contrat de ``textes_verifies56126`` : version en vigueur à la date demandée, version
  d'aujourd'hui, abrogation ; aucune décision (non vérifiable hors ligne). Lien Légifrance de la version, pour contrôle.
"""
from datetime import date, datetime, timezone
import html
import io
from pathlib import Path
import re
import sqlite3
import tarfile
import xml.etree.ElementTree as ET

from .common import Stop

CODES = {'LEGITEXT000006070721': 'Code civil', 'LEGITEXT000005634379': 'Code de commerce', 'LEGITEXT000006072050': 'Code du travail',
         'LEGITEXT000006069565': 'Code de la consommation', 'LEGITEXT000006070716': 'Code de procédure civile',
         'LEGITEXT000025024948': 'Code des procédures civiles d\'exécution', 'LEGITEXT000006070719': 'Code pénal'}
SOURCE = 'https://echanges.dila.gouv.fr/OPENDATA/LEGI/'
BASE = 'legi56126.sqlite3'
FIN_OUVERTE = '2999-01-01'
_CHEMIN = re.compile(r'/(LEGITEXT\d{12})/article/.*?(LEGIARTI\d{12})\.xml$')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS articles(id TEXT PRIMARY KEY, legitext TEXT NOT NULL, num TEXT NOT NULL, etat TEXT NOT NULL, debut TEXT NOT NULL,
    fin TEXT NOT NULL, texte TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS articles_num ON articles(legitext, num, debut);
CREATE TABLE IF NOT EXISTS meta(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL);
'''


def _norme(s):
    s = html.unescape(str(s or '')).lower().replace('’', "'")
    return re.sub(r'\s+', ' ', s).strip()


_PAR_NOM = {_norme(v): k for k, v in CODES.items()}


def chemin(config):
    return Path(str((config or {}).get('state_dir') or '.')) / BASE


def ouvrir(config):
    db = sqlite3.connect(str(chemin(config)))
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def etat(config):
    if not chemin(config).exists():
        return {'articles': 0, 'codes': [], 'importe_le': ''}
    db = ouvrir(config)
    try:
        n = db.execute('SELECT COUNT(*) FROM articles').fetchone()[0]
        codes = [r[0] for r in db.execute('SELECT DISTINCT legitext FROM articles')]
        r = db.execute("SELECT valeur FROM meta WHERE cle='importe_le'").fetchone()
        return {'articles': n, 'codes': codes, 'importe_le': r[0] if r else ''}
    finally:
        db.close()


def _texte(element):
    if element is None:
        return ''
    brut = ET.tostring(element, encoding='unicode', method='html')
    brut = re.sub(r'<br\s*/?>|</p>', '\n', brut, flags=re.I)
    return re.sub(r'\n{3,}', '\n\n', html.unescape(re.sub(r'<[^>]+>', '', brut))).strip()


def lire_article(xml_octets):
    """Article LEGI (XML) → {id, legitext, num, etat, debut, fin, texte} ou ``None``."""
    try:
        racine = ET.fromstring(xml_octets)
    except ET.ParseError:
        return None
    ident = (racine.findtext('.//META_COMMUN/ID') or '').strip()
    meta = racine.find('.//META_ARTICLE')
    texte_ctx = racine.find('.//CONTEXTE/TEXTE')
    if not ident or meta is None:
        return None
    return {'id': ident, 'legitext': (texte_ctx.get('cid') if texte_ctx is not None else '') or '', 'num': (meta.findtext('NUM') or '').strip(),
            'etat': (meta.findtext('ETAT') or '').strip(), 'debut': (meta.findtext('DATE_DEBUT') or '').strip(),
            'fin': (meta.findtext('DATE_FIN') or FIN_OUVERTE).strip(), 'texte': _texte(racine.find('.//BLOC_TEXTUEL/CONTENU'))}


def importer(config, flux, codes=None, nom=''):
    """Lit une archive LEGI (``flux`` : fichier binaire, .tar.gz) en flux ; garde les articles des codes choisis. Rend le nombre d'articles."""
    codes = set(codes or CODES)
    db = ouvrir(config)
    n = 0
    try:
        with tarfile.open(fileobj=flux, mode='r|gz') as tar:
            for membre in tar:
                if not membre.isfile():
                    continue
                m = _CHEMIN.search(membre.name)
                if not m or m.group(1) not in codes:
                    continue
                f = tar.extractfile(membre)
                a = lire_article(f.read() if f else b'')
                if not a or not a['num']:
                    continue
                a['legitext'] = a['legitext'] or m.group(1)
                db.execute('INSERT OR REPLACE INTO articles(id,legitext,num,etat,debut,fin,texte) VALUES(?,?,?,?,?,?,?)',
                           (a['id'], a['legitext'], a['num'], a['etat'], a['debut'], a['fin'], a['texte']))
                n += 1
                if n % 2000 == 0:
                    db.commit()
        db.execute("INSERT OR REPLACE INTO meta(cle, valeur) VALUES('importe_le', ?)", (datetime.now(timezone.utc).isoformat(timespec='seconds'),))
        if nom:
            db.execute("INSERT OR REPLACE INTO meta(cle, valeur) VALUES('archive', ?)", (str(nom)[:200],))
        db.commit()
    except (tarfile.TarError, OSError, EOFError) as ex:
        db.commit()
        raise Stop('archive_legi_illisible') from ex
    finally:
        db.close()
    return n


def derniere_archive(listing):
    """Nom de l'archive globale la plus récente dans la page d'index de la DILA."""
    noms = sorted(set(re.findall(r'Freemium_legi_global_\d{8}-\d{6}\.tar\.gz', listing or '')))
    return noms[-1] if noms else None


def telecharger(desk, ouvrir_url=None):
    """Travail de l'administrateur : archive globale la plus récente → import (jamais en mode Bunker)."""
    from .bunker56126 import actif as bunker
    if bunker(desk.c.get('state_dir')):
        raise Stop('mode_bunker')
    if ouvrir_url is None:
        import urllib.request

        def ouvrir_url(url):
            from .passerelle5689 import presenter
            presenter('GET', url, controler=True)   # point unique de la passerelle : journal des sorties et politique (refus en mode Bunker)
            return urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub'}), timeout=120)   # noqa: S310 (adresse fixe, https)
    with ouvrir_url(SOURCE) as r:
        nom = derniere_archive(r.read(2_000_000).decode('utf-8', 'replace'))
    if not nom:
        raise Stop('archive_legi_introuvable')
    with ouvrir_url(SOURCE + nom) as r:
        return {'archive': nom, 'articles': importer(desk.c, r, nom=nom)}


def job(desk, args=None):
    if (args or {}).get('fichier'):
        p = Path(str(args['fichier']))
        with p.open('rb') as f:
            return {'archive': p.name, 'articles': importer(desk.c, f, nom=p.name)}
    return telecharger(desk)


class ConnecteurLocal:
    """Connecteur hors ligne au contrat de ``textes_verifies56126`` (``article`` et ``decision``)."""
    origine = 'copie locale des codes (données LEGI)'

    def __init__(self, config):
        self.config = config

    def article(self, q):
        legitext = _PAR_NOM.get(_norme(q.get('code')))
        if not legitext:
            return None
        num = str(q.get('num') or '').replace(' ', '').replace('L.', 'L').replace('R.', 'R').replace('D.', 'D')
        jour = str(q.get('date') or date.today().isoformat())[:10]
        db = ouvrir(self.config)
        try:
            versions = [dict(r) for r in db.execute('SELECT * FROM articles WHERE legitext=? AND num=? ORDER BY debut', (legitext, num))]
        finally:
            db.close()
        if not versions:
            return None
        en_vigueur = [v for v in versions if v['debut'] <= jour < (v['fin'] or FIN_OUVERTE)]
        if not en_vigueur:
            if all(v['debut'] > jour for v in versions):
                return {'erreur': 'not_in_force_at_date'}
            v = versions[-1]   # abrogé avant la date demandée : la dernière version dit l'abrogation
        else:
            v = en_vigueur[-1]
        return {'legiarti': v['id'], 'date_debut': v['debut'], 'date_fin': v['fin'], 'etat': v['etat'],
                'source_url': 'https://www.legifrance.gouv.fr/codes/article_lc/%s/%s' % (v['id'], v['debut']), 'hors_date': False,
                'rupture_numerotation': False, 'info_numero': '', 'texte': v['texte']}

    def decision(self, q):
        from .jurisprudence56128 import decision   # 5.6.128 (P5) : décisions copiées (CASS, INCA, JADE, CONSTIT), sinon absente
        return decision(self.config, q)

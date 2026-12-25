"""5.6.134 (lot AZ) : relais entre AxiorHub et la conduite des dossiers.

Ce qui arrive (dossier créé, pièce lue, courriel rattaché, audience) est noté dans un relais, dans la même transaction que l'événement lui-même :
rien ne se perd si la base de la conduite est arrêtée, et rien n'est compté deux fois. Le relais est vidé ensuite, dans n'importe quel ordre :
la date de chaque version décide, pas l'ordre d'arrivée.

- Un seul déclencheur par sorte d'événement ; la pièce est annoncée quand son TEXTE est lu, pas quand le fichier apparaît.
- Un événement illisible est mis de côté avec son motif ; les autres passent.
- Dossier nouveau d'un type essayé : préparation automatique. Tous les autres, et les dossiers déjà ouverts : observation.
- Dossier clos : l'événement est signalé, le dossier n'est jamais rouvert tout seul."""
from contextlib import closing, contextmanager
import re
import sqlite3
from pathlib import Path

from . import az134 as A
from .common import Stop, fold, load_matters

EXPORT = ()
_A_PART = 'Table de la base de la conduite, tenue hors de la base principale : écrite à part dans l’export, dossier conduite/.'
_TECHNIQUE = 'Suivi technique de la conduite des dossiers (travaux en attente, essais, version), sans contenu propre au cabinet.'
EXPORT_EXCLUES = (('conduite134_relais', 'Relais technique de la conduite des dossiers (événements en transit) ; les plans et projets sont dans l’export, dossier conduite/.'),
                  ('conduite134_pieces', 'Relais technique des pièces lues (index de recherche), vidé à chaque passage, sans contenu propre au cabinet.'),
                  ('az134_plan', _A_PART), ('az134_trace', _A_PART), ('az134_projet', _A_PART), ('az134_signal', _A_PART),
                  ('az134_job', _TECHNIQUE), ('az134_essai', _TECHNIQUE), ('az134_schema', _TECHNIQUE), ('az134_essai_acces', _TECHNIQUE))
FICHIERS_EXPORT = (('plans', 'az134_plan'), ('decisions', 'az134_trace'), ('projets', 'az134_projet'), ('evenements', 'az134_signal'))
MODES = 'conduite134:modes'           # {profil: mode} choisi par le cabinet pour les dossiers nouveaux
ACTIF = 'conduite134:actif'           # interrupteur du cabinet
ESSAIS = 5
SCHEMA = '''
CREATE TABLE IF NOT EXISTS conduite134_relais(n INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL UNIQUE, genre TEXT NOT NULL, dossier TEXT NOT NULL,
  objet TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0, titre TEXT NOT NULL DEFAULT '', gravite TEXT NOT NULL DEFAULT 'info', survenu TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL DEFAULT 'attente', essais INTEGER NOT NULL DEFAULT 0, motif TEXT NOT NULL DEFAULT '', recu TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS conduite134_relais_etat ON conduite134_relais(etat,n);
'''


def exporter(desk, paquet, net, reserves, bilan):
    """Export intégral du cabinet : plans, décisions, projets et événements, dossiers réservés exclus comme partout ailleurs.

    Base arrêtée : l'export se dit INCOMPLET et donne le motif ; jamais un export muet sur ce qui manque."""
    from . import base134 as B
    from .export5688 import _ecrire_table
    if B.choix(desk).get('etat') == 'a_regler':
        return ''                                            # base pas encore choisie : aucune conduite n'existe
    try:
        with closing_base(B.ouvrir(desk)) as b, b.transaction():
            lues = {t: b.tous('SELECT * FROM %s WHERE cabinet=? ORDER BY %s' % (t, ','.join(B.TABLES[t][1])), b.cabinet) for _n, t in FICHIERS_EXPORT}
    except Exception as ex:   # noqa: BLE001 — base arrêtée ou coupée pendant la lecture : l'export continue et le dit
        arret = ex if isinstance(ex, Stop) else B.panne(ex)
        if not arret or not str(arret).startswith('base134_'):
            raise
        bilan['complet'] = False
        bilan['non_couvertes'].append('conduite des dossiers')
        return B.MESSAGES.get(str(arret).split(':')[0], str(arret))
    d = {'tables': 0, 'attendu': 0, 'exporte': 0, 'exclu': 0, 'fichiers': [], 'motif_exclusion': 'dossiers réservés exclus'}
    for nom, table in FICHIERS_EXPORT:
        colonnes = [c for c in B.TABLES[table][0] if c != 'cabinet']
        gardees = [r for r in lues[table] if r['dossier'] not in reserves]
        ecrites = _ecrire_table(paquet, 'conduite', nom, colonnes, lambda g=gardees, k=colonnes: ({c: net.valeur(r[c]) for c in k} for r in g), net)
        d['tables'] += 1
        d['fichiers'].append('conduite/%s.json' % nom)
        d['attendu'] += len(lues[table])
        d['exporte'] += ecrites
        d['exclu'] += len(lues[table]) - ecrites
    bilan['domaines']['conduite'] = d
    return ''


@contextmanager
def closing_base(b):
    try:
        yield b
    finally:
        b.fermer()


_VIDE = "WHERE NOT EXISTS(SELECT 1 FROM conduite134_relais WHERE cle="
DECLENCHEURS = (
    ('events_v568', "CREATE TRIGGER IF NOT EXISTS conduite134_evenement AFTER INSERT ON events_v568 WHEN NEW.matter<>'' AND NEW.kind IN ('E10','E12','E15','E16') BEGIN "
     "INSERT INTO conduite134_relais(cle,genre,dossier,objet,version,titre,gravite,survenu,recu) SELECT NEW.source||'|'||NEW.object_key||'|'||NEW.version, "
     "CASE WHEN NEW.kind IN ('E10','E12') THEN 'audience' ELSE 'facturation' END, NEW.matter, NEW.source||'|'||NEW.object_key, COALESCE(CAST(strftime('%s',NEW.detected) AS INTEGER),0), "
     "substr(COALESCE(CASE WHEN json_valid(NEW.payload) THEN json_extract(NEW.payload,'$.title') END, CASE WHEN NEW.kind='E12' THEN 'Audience ou rendez-vous annulé' WHEN NEW.kind='E10' "
     "THEN 'Audience au calendrier' ELSE 'Élément de facturation' END),1,300), CASE WHEN NEW.kind IN ('E10','E12') THEN 'urgent' ELSE 'info' END, NEW.occurred, NEW.detected "
     + _VIDE + "NEW.source||'|'||NEW.object_key||'|'||NEW.version); END"),
    ('message_dossier5697', "CREATE TRIGGER IF NOT EXISTS conduite134_courriel AFTER INSERT ON message_dossier5697 WHEN NEW.dossier_id<>'' BEGIN "
     "INSERT INTO conduite134_relais(cle,genre,dossier,titre,survenu,recu) SELECT 'courriel|'||NEW.message_ref||'|'||NEW.dossier_id, 'courriel', NEW.dossier_id, "
     "substr('Courriel : '||NEW.sujet,1,300), COALESCE(NULLIF(NEW.date_message,''),NEW.cree_le), NEW.cree_le " + _VIDE + "'courriel|'||NEW.message_ref||'|'||NEW.dossier_id); END"),
    ('dossiers5697', "CREATE TRIGGER IF NOT EXISTS conduite134_dossier AFTER INSERT ON dossiers5697 BEGIN "
     "INSERT INTO conduite134_relais(cle,genre,dossier,titre,survenu,recu) SELECT 'dossier|'||NEW.id, CASE WHEN NEW.provenance='migre' THEN 'existant' ELSE 'ouverture' END, NEW.id, "
     "substr(NEW.titre,1,300), NEW.cree_le, NEW.cree_le " + _VIDE + "'dossier|'||NEW.id); END"),
)
INDEX = ('CREATE TABLE IF NOT EXISTS conduite134_pieces(n INTEGER PRIMARY KEY AUTOINCREMENT, matter TEXT NOT NULL, path TEXT NOT NULL, etag TEXT NOT NULL, modified TEXT NOT NULL)',
         "CREATE TRIGGER IF NOT EXISTS conduite134_piece AFTER INSERT ON docs BEGIN INSERT INTO conduite134_pieces(matter,path,etag,modified) "
         "VALUES(NEW.matter,NEW.path,COALESCE(NEW.etag,''),COALESCE(NEW.modified,'')); END")
_IMPAYE = re.compile(r'\b(impaye\w*|recouvrement|recouvrer|injonction de payer|facture\w*\s+(?:non\s+)?(?:impayee\w*|reglee\w*))\b')


def installer(desk):
    """Table du relais et déclencheurs ; rejouable. Aucun accès à la base de la conduite."""
    from . import dossiers5697
    dossiers5697.ensure_schema(desk)
    desk.db.executescript(SCHEMA)
    presentes = {r[0] for r in desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    for table, sql in DECLENCHEURS:
        if table in presentes:
            desk.db.execute(sql)
    desk.db.commit()


def _index(desk):
    chemin = Path(desk.c['state_dir']) / 'documents.sqlite3'
    if not chemin.is_file():
        return None
    db = sqlite3.connect(str(chemin), timeout=10)
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='docs'").fetchone():
        db.close()
        return None
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name='conduite134_piece'").fetchone():
        for sql in INDEX:
            db.execute(sql)
        db.commit()
    return db


def produit_par_axiorhub(chemin):
    return '/projets axiorhub/' in fold(chemin) or 'axiorhub' in fold(str(chemin).rsplit('/', 1)[-1])


def releve_pieces(desk, limite=500):
    """Pièces lues depuis le dernier passage : du relais de l'index vers le relais commun. Rend le nombre de pièces annoncées."""
    db, n = _index(desk), 0
    if db is None:
        return 0
    from email.utils import parsedate_to_datetime
    with closing(db):
        lignes = db.execute('SELECT n,matter,path,etag,modified FROM conduite134_pieces ORDER BY n LIMIT ?', (limite,)).fetchall()
        for rang, mid, chemin, etag, modifie in lignes:
            if produit_par_axiorhub(chemin):
                continue
            try:
                quand = parsedate_to_datetime(modifie)
            except (TypeError, ValueError):
                quand = None
            f = fold(chemin)
            n += desk.db.execute('INSERT INTO conduite134_relais(cle,genre,dossier,objet,version,titre,gravite,survenu,recu) SELECT ?,?,?,?,?,?,?,?,? ' + _VIDE + '?)', (
                'piece|%s|%s|%s' % (mid, chemin, etag), 'conclusions' if 'conclusion' in f and 'advers' in f else 'piece', mid, 'piece|' + chemin,
                int(quand.timestamp()) if quand else 0, ('Pièce nouvelle ou modifiée : ' + chemin.rsplit('/', 1)[-1])[:300],
                'urgent' if 'conclusion' in f and 'advers' in f else 'info', quand.isoformat() if quand else desk.now(), desk.now(),
                'piece|%s|%s|%s' % (mid, chemin, etag))).rowcount
        desk.db.commit()                                        # d'abord gardé ici, ensuite effacé là-bas : jamais l'inverse
        if lignes:
            db.execute('DELETE FROM conduite134_pieces WHERE n<=?', (lignes[-1][0],))
            db.commit()
    return n


def en_attente(desk):
    n = desk.db.execute("SELECT COUNT(*) FROM conduite134_relais WHERE etat='attente'").fetchone()[0]
    db = _index(desk)
    if db is not None:
        with closing(db):
            n += db.execute('SELECT COUNT(*) FROM conduite134_pieces').fetchone()[0]
    return n


# ------------------------------------------------------------------------------------------------ type et mode d'un dossier
def profil(desk, mid):
    """Type du dossier : intitulé et nature du registre. L'impayé n'est reconnu que pour un dossier de droit français (seul essayé)."""
    try:
        r = desk.db.execute('SELECT titre,nature FROM dossiers5697 WHERE id=?', (mid,)).fetchone()
    except sqlite3.OperationalError:
        r = None
    m = next((x for x in load_matters(desk.c, unfiltered=True) if str(x['id']) == str(mid)), {})
    titre, nature = fold('%s %s' % (r['titre'] if r else '', m.get('name') or m.get('title') or '')), r['nature'] if r else ''
    if nature != 'conseil' and _IMPAYE.search(titre):
        from .juridiction56120 import droit
        if str(droit(desk, mid)).upper() == 'FR':
            return 'impaye'
    return 'conseil' if nature == 'conseil' else 'contentieux'


def modes(desk):
    v = desk.settings(MODES, {}) or {}
    return {p: v[p] if v.get(p) in A.MODES else ('preparation' if p in A.ESSAYES else 'observation') for p in A.PROFILS}


def actif(desk):
    return bool(desk.settings(ACTIF, True))


def clos(desk):
    """Dossiers clos ou archivés, d'après les registres existants."""
    from .cloture5697 import _archives   # noqa: SLF001 — même liste que l'onglet « Archivés »
    return {str(x) for x in _archives(desk)}


def ouvrir(desk, b, mid, nouveau, acteur='axiorhub', operation=None):
    """Plan du dossier, une seule fois. Dans une transaction de ``b``."""
    p = profil(desk, mid)
    return A.ouvrir_plan(b, mid, p, modes(desk)[p] if nouveau else 'observation', acteur, operation or 'dos-ouvrir')


# ------------------------------------------------------------------------------------------------ vider le relais
def avancer(desk, b, limite=300):
    """Applique les événements en attente. Une panne de la base laisse tout en attente ; un événement en défaut est mis de côté, seul."""
    releve_pieces(desk)
    compte = {'pris': 0, 'erreurs': 0}
    connus = {str(m['id']) for m in load_matters(desk.c, unfiltered=True)}
    for r in [dict(x) for x in desk.db.execute("SELECT * FROM conduite134_relais WHERE etat='attente' ORDER BY essais,n LIMIT ?", (limite,)).fetchall()]:
        try:
            with b.transaction():
                if r['genre'] in ('ouverture', 'existant'):
                    issue = 'plan' if ouvrir(desk, b, r['dossier'], r['genre'] == 'ouverture')[1] else 'deja'
                elif r['dossier'] not in connus:
                    issue = 'dossier_inconnu'
                else:
                    issue = A.signaler(b, r['dossier'], 'evt-' + A.sha(r['cle'])[:40], r['genre'], r['titre'], r['survenu'], r['objet'], r['version'], r['gravite'])
            desk.db.execute("UPDATE conduite134_relais SET etat='fait',motif=? WHERE n=?", (issue, r['n']))
            compte['pris'] += 1
        except Exception as ex:   # noqa: BLE001
            from .base134 import panne
            if panne(ex) or str(ex).startswith('base134_'):
                raise
            fini = r['essais'] + 1 >= ESSAIS
            desk.db.execute('UPDATE conduite134_relais SET etat=?,essais=essais+1,motif=? WHERE n=?', ('erreur' if fini else 'attente', (str(ex) or type(ex).__name__)[:200], r['n']))
            compte['erreurs'] += 1
            if fini:
                desk.db.commit()
                desk.audit('conduite134_evenement_illisible', {'matter': r['dossier'], 'genre': r['genre'], 'motif': (str(ex) or type(ex).__name__)[:120]})
        desk.db.commit()
    return compte


def completer(desk, b, limite=60):
    """Dossiers déjà ouverts : un plan en observation, par petits lots ; dossiers clos ou rouverts : état du plan aligné. Rend le nombre de changements."""
    attente = {r[0] for r in desk.db.execute("SELECT dossier FROM conduite134_relais WHERE etat='attente' AND genre IN ('ouverture','existant')")}
    plans = {r['dossier']: r['etat'] for r in b.tous('SELECT dossier,etat FROM az134_plan WHERE cabinet=?', b.cabinet)}
    archives, n = clos(desk), 0
    from .bruit5668 import depot_folder
    for m in load_matters(desk.c, unfiltered=True):
        mid = str(m['id'])
        if n >= limite:
            break
        if mid in attente or depot_folder(m):
            continue
        ferme = mid in archives
        if mid not in plans:
            if ferme:
                continue
            with b.transaction():
                ouvrir(desk, b, mid, False)
            n += 1
        elif ferme != (plans[mid] == 'clos'):
            def poser(r, etat='clos' if ferme else 'actif'):
                r['etat'] = etat
            with b.transaction():
                revision = A.lire(b, mid)['revision']
                A.changer(b, mid, 'dos-etat-%d' % revision, 'axiorhub', 'clore' if ferme else 'rouvrir', poser, clos=True)
                if ferme:
                    from .file134 import annuler
                    annuler(b, mid, motif='dossier_clos134')
            n += 1
    return n

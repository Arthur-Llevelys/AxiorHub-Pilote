"""5.6.134 (chantier PG) : ranger les discussions dans PostgreSQL ou les reprendre dans la base intégrée, et les mettre dans la sauvegarde.

Même geste, même prudence que la conduite (``migration134``) : copie datée, copie ligne à ligne, comparaison, puis seulement le changement. À la
moindre différence, rien ne change. Pendant le changement, personne n'écrit : le réglage ``base134:fils`` porte ``en_cours``, et des déclencheurs
refusent toute écriture dans les tables de la base intégrée. Ils restent ensuite : l'ancienne copie est gardée, et ne peut plus être modifiée par
erreur. Seul un effacement définitif demandé (corbeille échue, administrateur) y retire aussi la discussion."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import time

from . import base134 as B, fils134 as F
from .common import Stop

COPIE = 'discussions134-copie.sqlite3'
LOT = 500
TABLES = {t: (list(c), cle) for t, (_, c, cle) in F.TABLES.items()}


def _valeur(t, c, v):
    if v is None:
        return None
    if c in F.ENTIERS[t]:
        return None if v == '' else int(v)
    return B._propre(v if isinstance(v, str) else str(v))   # noqa: SLF001


def _lire(cx, t):
    """Lignes de la table, dans l'ordre de la clé, par lots."""
    colonnes, cle = TABLES[t]
    vu = None
    while True:
        ou = '' if vu is None else ' WHERE (%s) > (%s)' % (','.join(cle), ','.join('?' * len(cle)))
        lot = cx.execute('SELECT %s FROM %s%s ORDER BY %s LIMIT %d' % (','.join(colonnes), t, ou, ','.join(cle), LOT), vu or ()).fetchall()
        if lot:
            yield [tuple(_valeur(t, c, v) for c, v in zip(colonnes, tuple(r))) for r in lot]
        if len(lot) < LOT:
            return
        vu = tuple(lot[-1][c] for c in cle)


def empreintes(cx):
    out = {}
    for t in TABLES:
        lignes = sorted(hashlib.sha256(json.dumps(r, ensure_ascii=False).encode('utf-8')).digest() for lot in _lire(cx, t) for r in lot)
        out[t] = (len(lignes), hashlib.sha256(b''.join(lignes)).hexdigest())
    return out


def pleine(cx):
    return any(cx.execute('SELECT 1 AS v FROM %s LIMIT 1' % t).fetchone() for t in TABLES)


def copier(source, cible, remplacer=False):
    """Dans la transaction déjà ouverte sur ``cible``. Rend {table: nombre} après comparaison ligne à ligne."""
    if pleine(cible):
        if not remplacer:
            raise Stop('fils134_pleine')
        for t in TABLES:
            cible.execute('DELETE FROM %s' % t)
    for t, (colonnes, _) in TABLES.items():
        sql = 'INSERT INTO %s(%s) VALUES(%s)' % (t, ','.join(colonnes), ','.join('?' * len(colonnes)))
        for lot in _lire(source, t):
            cible.executemany(sql, lot)
    if getattr(cible, 'pg', False):
        # le prochain numéro de message dépasse tous ceux qui viennent d'arriver ; le compteur ne fait qu'avancer : un autre cabinet peut s'en servir
        fin = cible.execute('SELECT COALESCE(MAX(id),0) AS n FROM assistant_messages').fetchone()[0]
        cible.pg_sql("SELECT max(nextval('dis134_message_id_seq')) AS n FROM generate_series(CAST(1 AS BIGINT), "
                     'greatest(CAST(0 AS BIGINT), CAST(%s AS BIGINT) - (SELECT last_value FROM dis134_message_id_seq) + 1))', fin)
    attendu, obtenu = empreintes(source), empreintes(cible)
    if attendu != obtenu:
        raise Stop('base134_copie_differente')
    return {t: n for t, (n, _) in obtenu.items()}


# ------------------------------------------------------------------------------------------------ fichiers
def fichier(chemin):
    """Fichier lisible seul, aux mêmes noms de tables que la base intégrée."""
    cn = sqlite3.connect(str(chemin), timeout=20, isolation_level=None)
    cn.row_factory = sqlite3.Row
    creer_tables(cn)
    cn.execute('CREATE TABLE IF NOT EXISTS az134_schema(cle TEXT PRIMARY KEY, valeur TEXT NOT NULL)')
    return cn


def creer_tables(cn, debut='CREATE TABLE IF NOT EXISTS', fin=''):
    for t, (_, colonnes, cle) in F.TABLES.items():
        types = ['%s %s' % (c, 'INTEGER' if d.startswith('BIGINT GENERATED') else d.replace(' COLLATE "C"', '').replace('BIGINT', 'INTEGER')) for c, d in colonnes.items()]
        cn.execute('%s %s(%s, PRIMARY KEY(%s))%s' % (debut, t, ', '.join(types), ','.join(cle), fin))


def _nom(desk):
    base = Path(desk.c['state_dir'])
    nom = 'discussions134-avant-%s' % time.strftime('%Y%m%d-%H%M%S')
    n, chemin = 1, base / (nom + '.sqlite3')
    while chemin.exists():
        n += 1
        chemin = base / ('%s-%d.sqlite3' % (nom, n))
    return chemin


def _vers_fichier(source, chemin):
    with closing(fichier(chemin)) as c:
        c.execute('BEGIN')
        n = copier(source, c)
        c.execute("INSERT OR REPLACE INTO az134_schema(cle,valeur) VALUES('copie_du',?)", (time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()),))
        c.execute('COMMIT')
    os.chmod(chemin, 0o600)
    return n


def copie_datee(desk, source):
    chemin = _nom(desk)
    _vers_fichier(source, chemin)
    return chemin.name


# ------------------------------------------------------------------------------------------------ changement
def _declencheurs(db):
    actif = ("EXISTS(SELECT 1 FROM settings WHERE key='%s' AND (json_extract(value,'$.moteur')='postgresql' OR "
             "json_extract(value,'$.en_cours')>CAST(strftime('%%s','now') AS INTEGER)-%d))" % (F.FILS, F.DUREE_CHANGEMENT))
    for t in TABLES:
        for geste in ('INSERT', 'UPDATE'):
            db.execute("CREATE TRIGGER IF NOT EXISTS fils134_%s_%s BEFORE %s ON %s WHEN %s BEGIN SELECT RAISE(ABORT,'fils134_migration'); END"
                       % (geste.lower(), t, geste, t, actif))


def _lever(db):
    for t in TABLES:
        for geste in ('insert', 'update'):
            db.execute('DROP TRIGGER IF EXISTS fils134_%s_%s' % (geste, t))


def garde_levee(db):
    """Effacement ou anonymisation demandés : la garde de l'ancienne copie est ôtée dans la transaction de l'appelant. Rend de quoi la remettre."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND name LIKE 'fils134_%'").fetchone():
        return lambda: None
    _lever(db)
    return lambda: _declencheurs(db)


def _noter(desk, valeur, valider=True):
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (F.FILS, json.dumps({**valeur, 'le': desk.now()})))
    if valider:
        desk.db.commit()


def _ouvrir_changement(desk, ancien):
    """Un seul changement à la fois, et pas pendant qu'une réponse s'écrit."""
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if F._en_cours(F.reglage(desk)):   # noqa: SLF001
            raise Stop('fils134_migration')
        if desk.db.execute("SELECT 1 FROM jobs WHERE kind=? AND status IN ('running','cancel_requested') LIMIT 1", (F.TRAVAIL,)).fetchone():
            raise Stop('fils134_reponse')
        if ancien == 'sqlite':
            _declencheurs(desk.db)
        _noter(desk, {'moteur': ancien, 'en_cours': time.time()})
    except BaseException:
        desk.db.rollback()
        raise


def _arret(ex):
    return ex if isinstance(ex, Stop) else F._arret(ex) or ex   # noqa: SLF001


def _bilan(n):
    return {'discussions': n['assistant_threads'], 'messages': n['assistant_messages']}


def vers_postgresql(desk, remplacer=False, par=''):
    """Range les discussions dans le PostgreSQL déjà choisi pour la conduite. Rend {'discussions', 'messages', 'copie'}."""
    if F.en_postgresql(desk):
        return {'discussions': 0, 'messages': 0, 'copie': ''}
    if (B.choix(desk)['moteur'], B.choix(desk).get('etat')) != ('postgresql', 'actif'):
        raise Stop('base134_a_regler')
    F.oublier_panne(desk)
    _ouvrir_changement(desk, 'sqlite')
    try:
        with closing(F.ouvrir(desk)) as cible:
            cible.libre = True
            cible.execute('BEGIN')
            copie = copie_datee(desk, desk.db) if pleine(desk.db) else ''
            if remplacer and pleine(cible):
                copie_datee(desk, cible)
            n = copier(desk.db, cible, remplacer)
            cible.pg_sql('DELETE FROM az134_schema WHERE cle=%s', 'quittee-fils:' + cible.cabinet, ecrit=True)
            if not F._en_cours(F.reglage(desk)):         # copie trop longue : les écritures ont pu reprendre   # noqa: SLF001
                raise Stop('base134_copie_differente')
            cible.commit()
        _noter(desk, {'moteur': 'postgresql'})
    except BaseException as ex:
        if desk.db.in_transaction:
            desk.db.rollback()
        _noter(desk, {'moteur': 'sqlite'})
        raise _arret(ex) from ex
    desk.audit('fils134_base', {'vers': 'postgresql', **_bilan(n), 'copie': copie, 'par': par})
    return {**_bilan(n), 'copie': copie}


def vers_integree(desk, par=''):
    """Reprend les discussions dans la base intégrée. PostgreSQL garde les siennes, marquées « quittées »."""
    if not F.en_postgresql(desk):
        return {'discussions': 0, 'messages': 0, 'copie': ''}
    F.oublier_panne(desk)
    B.ouvrir_choix(desk, B.choix(desk)).close()          # serveur perdu : la panne se dit comme pour la conduite, et l'écran propose de continuer sans lui
    F.reparer(desk, 0)                                   # une question sans travail retrouve le sien avant le changement
    with closing(F.ouvrir(desk)) as source:              # injoignable : rien n'a encore bougé
        _ouvrir_changement(desk, 'postgresql')
        try:
            source.libre = True
            source.execute('BEGIN')                      # attend les écritures commencées ; les suivantes attendent la fin
            if source.pg_sql("SELECT 1 AS v FROM dis134_message WHERE cabinet=%s AND travail IS NOT NULL AND job_id IS NULL AND status IN ('queued','running') LIMIT 1",
                             source.cabinet).fetchone():
                raise Stop('fils134_reponse')   # question arrivée à l'instant, sans travail encore
            copie = copie_datee(desk, source)
            n = _remplacer(desk, source)
            source.pg_sql('INSERT INTO az134_schema(cle,valeur) VALUES(%s,%s) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur',
                          'quittee-fils:' + source.cabinet, 'sqlite', ecrit=True)
            _noter(desk, {'moteur': 'sqlite'}, valider=False)
            source.commit()
            desk.db.commit()
        except BaseException as ex:
            source.rollback()
            if desk.db.in_transaction:
                desk.db.rollback()
            _noter(desk, {'moteur': 'postgresql'})
            raise _arret(ex) from ex
    desk.audit('fils134_base', {'vers': 'sqlite', **_bilan(n), 'copie': copie, 'par': par})
    return {**_bilan(n), 'copie': copie}


def _remplacer(desk, source):
    """Ce que la base intégrée contenait avant est gardé dans une copie datée, puis remplacé. La validation revient à l'appelant."""
    if pleine(desk.db):
        copie_datee(desk, desk.db)
    desk.db.execute('BEGIN IMMEDIATE')
    _lever(desk.db)
    return copier(source, desk.db, True)


def continuer_integree(desk, par=''):
    """PostgreSQL muet, l'administrateur choisit de continuer : la dernière copie de sauvegarde est reprise si elle est plus récente que l'ancienne
    copie de la base intégrée. Ce que PostgreSQL contenait depuis y reste ; l'écran le dit."""
    if not F.en_postgresql(desk):
        return None
    r, connue = F.reglage(desk), copie_connue(desk)
    chemin = Path(desk.c['state_dir']) / COPIE
    n, du = None, str(r.get('le') or '')
    try:
        if connue and connue[0] >= du[:19]:
            du = connue[0]
            with closing(fichier(chemin)) as source:
                n = _remplacer(desk, source)
        _noter(desk, {'moteur': 'sqlite', 'du': du})
    except BaseException as ex:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise _arret(ex) from ex
    out = {**(_bilan(n) if n else {'discussions': None, 'messages': None}), 'du': du}
    desk.audit('fils134_base', {'vers': 'sqlite', 'de': 'postgresql_absent', **out, 'par': par})
    return out


# ------------------------------------------------------------------------------------------------ sauvegarde, export
def photographie(desk):
    """Lecture figée des discussions de PostgreSQL : ni blocage des autres, ni changement en cours de copie. À fermer par l'appelant."""
    f = F.ouvrir(desk)
    try:
        f.b.cn.execute('BEGIN ISOLATION LEVEL REPEATABLE READ')
        f.in_transaction = f._explicite = f.libre = True   # noqa: SLF001
    except BaseException as ex:
        f.close()
        raise _arret(ex) from ex
    return f


def copie_de_sauvegarde(desk):
    """Avant chaque sauvegarde, quand les discussions sont dans PostgreSQL. Base intégrée : elles sont déjà dans son fichier (None)."""
    if not F.en_postgresql(desk):
        return None
    base = Path(desk.c['state_dir'])
    temporaire = base / (COPIE + '.partiel')
    if temporaire.exists():
        temporaire.unlink()
    F.fils(desk)                                         # un changement en cours refuse la copie
    try:
        with closing(photographie(desk)) as source:
            n = _vers_fichier(source, temporaire)
        os.replace(temporaire, base / COPIE)
    except Exception as ex:   # noqa: BLE001
        raise _arret(ex) from ex
    return sum(n.values())


def copie_connue(desk):
    """(date, nombre de discussions) de la dernière copie, ou None. Lecture seule."""
    chemin = Path(desk.c['state_dir']) / COPIE
    if not chemin.is_file():
        return None
    try:
        with closing(sqlite3.connect('file:%s?mode=ro' % chemin.as_posix(), uri=True, timeout=3)) as db:
            r = db.execute("SELECT valeur FROM az134_schema WHERE cle='copie_du'").fetchone()
            return (r[0] if r else '', db.execute('SELECT COUNT(*) FROM assistant_threads').fetchone()[0])
    except sqlite3.Error:
        return None


def reprendre_copie(desk, remplacer=False, par=''):
    """Après une restauration : la copie de la sauvegarde retourne dans PostgreSQL. None si les discussions sont dans la base intégrée."""
    if not F.en_postgresql(desk):
        return None
    chemin = Path(desk.c['state_dir']) / COPIE
    if not chemin.is_file():
        raise Stop('base134_copie_absente')
    try:
        with closing(fichier(chemin)) as source, closing(F.ouvrir(desk)) as cible:
            cible.libre = True
            cible.execute('BEGIN')
            if remplacer and pleine(cible):
                copie_datee(desk, cible)
            n = copier(source, cible, remplacer)
            cible.pg_sql('DELETE FROM az134_schema WHERE cle=%s', 'quittee-fils:' + cible.cabinet, ecrit=True)
            cible.commit()
    except Exception as ex:   # noqa: BLE001
        raise _arret(ex) from ex
    desk.audit('fils134_copie_reprise', {**_bilan(n), 'par': par})
    return sum(n.values())


def effacer_ancienne_copie(desk, thread_id):
    """Effacement définitif demandé : la discussion quitte aussi les tables gardées dans la base intégrée. Transaction de l'appelant."""
    if F.en_postgresql(desk):
        for t, (colonnes, _) in TABLES.items():
            if 'thread_id' in colonnes:
                desk.db.execute('DELETE FROM %s WHERE thread_id=?' % t, (thread_id,))
        desk.db.execute("DELETE FROM assistant_thread_links109 WHERE source_kind='ai_thread' AND source_id=?", (thread_id,))
        desk.db.execute('DELETE FROM assistant_drafts109 WHERE contexte=?', ('fil:' + thread_id,))
        desk.db.execute('DELETE FROM assistant_threads WHERE id=?', (thread_id,))


def en_memoire(desk):
    """Discussions de PostgreSQL recopiées en mémoire, pour une recherche qui lit toutes les colonnes de toutes les bases."""
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    creer_tables(db, fin=' WITHOUT ROWID')
    F.fils(desk)
    with closing(photographie(desk)) as source:
        _verser(source, db)
    return db


def _verser(source, db, schema=''):
    for t, (colonnes, _) in TABLES.items():
        for lot in _lire(source, t):
            db.executemany('INSERT INTO %s%s(%s) VALUES(%s)' % (schema, t, ','.join(colonnes), ','.join('?' * len(colonnes))), lot)


def tables_d_export(desk, db):
    """Export complet : les discussions de PostgreSQL prennent, pour cette seule connexion, la place des tables de la base intégrée (tables
    temporaires en mémoire, de même nom). Rend '' ou la phrase qui dit pourquoi elles manquent : l'ancienne copie n'est jamais exportée à leur place."""
    if not F.en_postgresql(desk):
        return ''
    db.execute('PRAGMA temp_store=MEMORY')
    creer_tables(db, 'CREATE TEMP TABLE')
    try:
        F.fils(desk)
        with closing(photographie(desk)) as source:
            _verser(source, db, 'temp.')
    except Exception as ex:   # noqa: BLE001
        arret = _arret(ex)
        if not isinstance(arret, Stop):
            raise
        for t in TABLES:
            db.execute('DELETE FROM temp.%s' % t)
        db.commit()
        return F.MESSAGES.get(str(arret), str(arret))
    db.commit()
    return ''


def comptes(desk):
    """{table: nombre} quand les discussions sont dans PostgreSQL ; zéro partout s'il est muet (l'export le dira). Vide : base intégrée."""
    if not F.en_postgresql(desk):
        return {}
    try:
        return {t: F.fils(desk).execute('SELECT COUNT(*) AS n FROM %s' % t).fetchone()[0] for t in TABLES}
    except Stop:
        return dict.fromkeys(TABLES, 0)

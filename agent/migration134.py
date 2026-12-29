"""5.6.134 (lot AZ) : changer la base de la conduite, dans les deux sens, et la mettre dans la sauvegarde.

Un changement ne se fait que sur un geste de l'administrateur : essai de la nouvelle base, copie datée de l'ancienne, copie ligne à ligne,
comparaison ligne à ligne, et seulement ensuite le basculement. À la moindre différence, rien ne change. L'ancienne base n'est jamais effacée.
Pendant tout ce temps l'ancienne base n'accepte aucune écriture ; ensuite elle porte la marque « quittée », et une page restée ouverte ne peut plus y écrire.

PostgreSQL entre dans la sauvegarde d'AxiorHub par une copie logique : un fichier ``conduite134-copie.sqlite3`` du dossier de données, relu et
comparé avant de compter. Aucun outil extérieur n'est nécessaire (``python -m agent.migration134 copie|reprendre <config.json>``)."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from . import base134 as B
from .common import Stop

COPIE = 'conduite134-copie.sqlite3'
LOT = 250


def _ligne(r, colonnes):
    return json.dumps([int(r[c]) if c in B.ENTIERS else str(r[c]) for c in colonnes], ensure_ascii=False)


def _lire(b, table):
    """Lignes du cabinet, dans l'ordre de la clé, par lots : jamais toute la table en mémoire côté programme."""
    colonnes, cle = B.TABLES[table]
    reste = cle[1:]
    vu = None
    while True:
        # comparaison de tuples : même sens des deux côtés ; l'ordre exact du serveur importe peu, la comparaison finale trie elle-même
        ou = '' if vu is None else ' AND (%s) > (%s)' % (','.join(reste), ','.join('?' * len(reste)))
        lot = b.tous('SELECT %s FROM %s WHERE cabinet=?%s ORDER BY %s LIMIT %d' % (','.join(colonnes), table, ou, ','.join(reste), LOT), b.cabinet, *(vu or ()))
        yield from lot
        if len(lot) < LOT:
            return
        vu = tuple(lot[-1][c] for c in reste)


def empreintes(b):
    """{table: (nombre, empreinte de toutes les lignes)} ; l'ordre de tri propre à chaque base n'y change rien."""
    out = {}
    for t, (colonnes, _) in B.TABLES.items():
        lignes = sorted(hashlib.sha256(_ligne(r, colonnes).encode('utf-8')).digest() for r in _lire(b, t))
        out[t] = (len(lignes), hashlib.sha256(b''.join(lignes)).hexdigest())
    return out


def pleine(b):
    return any(b.un('SELECT 1 AS v FROM %s WHERE cabinet=? LIMIT 1' % t, b.cabinet) for t in B.TABLES)


def copier(source, cible, remplacer=False):
    """Tout ou rien, comparé ligne à ligne. Une cible qui contient déjà ce cabinet est refusée, sauf remplacement demandé (et déjà copié)."""
    debut = 'BEGIN ISOLATION LEVEL REPEATABLE READ' if source.pg else 'BEGIN'
    source.cn.execute(debut)                          # photographie de la source : rien ne bouge pendant la copie
    try:
        with cible.transaction(libre=True):
            cible.exclusif()
            if pleine(cible):
                if not remplacer:
                    raise Stop('base134_cible_pleine')
                for t in B.TABLES:
                    cible.x('DELETE FROM %s WHERE cabinet=?' % t, cible.cabinet)
            for t, (colonnes, _) in B.TABLES.items():
                sql = 'INSERT INTO %s(%s) VALUES(%s)' % (t, ','.join(colonnes), ','.join('?' * len(colonnes)))
                for r in _lire(source, t):
                    cible.x(sql, *(r[c] for c in colonnes))
            attendu, obtenu = empreintes(source), empreintes(cible)
            if attendu != obtenu:
                raise Stop('base134_copie_differente')
            cible.reprendre()
    finally:
        source.cn.execute('ROLLBACK')
    return sum(n for n, _ in obtenu.values())


def _fichier(desk, chemin):
    b = B._connecter_sqlite(chemin, B.identite(desk), wal=False)   # noqa: SLF001
    B.schema(b)
    return b


def copie_datee(desk, b):
    """Copie gardée avant un changement : ``conduite134-avant-AAAAMMJJ-HHMMSS.sqlite3``."""
    base = Path(desk.c['state_dir'])
    nom = 'conduite134-avant-%s' % time.strftime('%Y%m%d-%H%M%S')
    n, chemin = 1, base / (nom + '.sqlite3')
    while chemin.exists():
        n += 1
        chemin = base / ('%s-%d.sqlite3' % (nom, n))
    with closing(_fichier(desk, chemin)) as c:
        copier(b, c)
    os.chmod(chemin, 0o600)
    return chemin.name


def basculer(desk, nouveau, remplacer=False, par=''):
    """Conduite ET discussions, d'un seul geste. Vers PostgreSQL : la conduite d'abord ; si les discussions n'ont pas pu suivre, elles restent où elles
    étaient et ``discussions`` dit pourquoi. Vers la base intégrée : les discussions d'abord ; si elles échouent, rien ne change."""
    from . import migration_fils134 as D
    if getattr(desk, 'db', None) is None:                # maintenance sans base AxiorHub : la conduite seule
        return _basculer_conduite(desk, nouveau, remplacer, par)
    if nouveau['moteur'] == 'sqlite':
        fils = D.vers_integree(desk, par)
        return {**_basculer_conduite(desk, nouveau, remplacer, par), 'discussions': fils}
    out = _basculer_conduite(desk, nouveau, remplacer, par)
    try:
        return {**out, 'discussions': D.vers_postgresql(desk, remplacer, par)}
    except Stop as ex:
        return {**out, 'discussions': {'code': str(ex)}}


def _basculer_conduite(desk, nouveau, remplacer=False, par=''):
    """Change de base après copie et comparaison. ``nouveau`` : {'moteur': …, réglages}. Rend {'lignes', 'copie'}."""
    ancien = B.choix(desk)
    if B.en_migration(desk):
        raise Stop('base134_migration')
    nouveau = {**nouveau, 'etat': 'actif', 'origine': ancien.get('origine', '')}
    if nouveau['moteur'] == 'postgresql':
        B.essayer(desk, nouveau)
    if ancien['moteur'] == nouveau['moteur'] == 'sqlite':
        return {'lignes': 0, 'copie': ''}
    if ancien['moteur'] == 'postgresql' and ancien.get('etat') != 'actif':              # jamais réglé : rien à copier
        with closing(B.ouvrir_choix(desk, nouveau)) as cible, cible.transaction(libre=True):
            cible.reprendre()
        B.noter_choix(desk, nouveau)
        desk.audit('conduite134_base', {'de': 'a_regler', 'vers': nouveau['moteur'], 'par': par})
        return {'lignes': 0, 'copie': ''}
    desk.setting(B.MIGRATION, time.time())
    try:
        with closing(B.ouvrir_choix(desk, ancien)) as garde, garde.transaction(libre=True):
            garde.exclusif()                              # les écritures déjà commencées se terminent ; les suivantes attendent la fin
            with closing(B.ouvrir_choix(desk, ancien)) as source:
                if source.un("SELECT 1 AS v FROM az134_job WHERE cabinet=? AND etat='en_cours' AND bail>=? LIMIT 1", source.cabinet, source.heure()):
                    raise Stop('base134_travail_en_cours')
                copie = copie_datee(desk, source)
                if nouveau['moteur'] == 'sqlite':
                    remplacer = _ranger_ancienne(desk) or remplacer
                with closing(B.ouvrir_choix(desk, nouveau)) as cible:
                    if remplacer and pleine(cible):
                        copie_datee(desk, cible)
                    n = copier(source, cible, remplacer)
            garde.quitter(nouveau['moteur'])              # échoue si le verrou a été perdu : rien n'a alors changé
            B.noter_choix(desk, nouveau)
    except Stop:
        raise
    except Exception as ex:   # noqa: BLE001
        arret = B.panne(ex)
        if arret:
            raise arret from ex
        raise
    finally:
        desk.setting(B.MIGRATION, 0)
    B.oublier_panne(desk)
    desk.audit('conduite134_base', {'de': ancien['moteur'], 'vers': nouveau['moteur'], 'lignes': n, 'copie': copie, 'par': par})
    return {'lignes': n, 'copie': copie}


def _ranger_ancienne(desk):
    """Retour vers la base intégrée : ce qu'elle contenait avant est remplacé, après la copie datée faite par l'appelant."""
    return (Path(desk.c['state_dir']) / B.FICHIER).is_file()


def continuer_integree(desk, par=''):
    """« Continuer sur la base intégrée » quand PostgreSQL ne répond pas : un geste, jamais un repli. La dernière copie de sauvegarde est reprise
    si elle existe ; ce que PostgreSQL contenait depuis y reste, et l'écran le dit."""
    from . import migration_fils134 as D
    ancien = B.choix(desk)
    if ancien['moteur'] == 'sqlite':
        return {'lignes': 0, 'perimee': False}
    if ancien.get('etat') != 'actif':
        return {**basculer(desk, {'moteur': 'sqlite'}, par=par), 'perimee': False}
    try:
        return {**basculer(desk, {'moteur': 'sqlite'}, par=par), 'perimee': False}      # il répond finalement : copie complète
    except Stop as ex:
        if str(ex) not in ('base134_indisponible', 'base134_acces_refuse', 'base134_certificat', 'base134_pilote_absent'):
            raise
    n, copie = 0, Path(desk.c['state_dir']) / COPIE
    with closing(B.ouvrir_choix(desk, {'moteur': 'sqlite'})) as cible:
        if pleine(cible):
            copie_datee(desk, cible)
        if copie.is_file():
            with closing(_fichier(desk, copie)) as source:
                n = copier(source, cible, True)
        else:
            with cible.transaction(libre=True):
                cible.reprendre()
    fils = D.continuer_integree(desk, par)
    B.noter_choix(desk, {'moteur': 'sqlite', 'etat': 'actif', 'origine': ancien.get('origine', ''), 'quittee': {k: ancien.get(k) for k in ('hote', 'port', 'base', 'utilisateur')}})
    desk.audit('conduite134_base', {'de': 'postgresql_absent', 'vers': 'sqlite', 'lignes': n, 'par': par})
    return {'lignes': n, 'perimee': True, 'discussions': fils}


# ------------------------------------------------------------------------------------------------ sauvegarde
def copie_de_sauvegarde(desk):
    """Avant chaque sauvegarde : PostgreSQL copié dans un fichier du dossier de données, relu et comparé. Base intégrée : rien à faire, son
    fichier est déjà pris. Une panne lève ``Stop`` : la sauvegarde doit le dire, jamais l'ignorer."""
    r = B.choix(desk)
    if r['moteur'] != 'postgresql' or r.get('etat') != 'actif':
        return None
    base = Path(desk.c['state_dir'])
    temporaire = base / (COPIE + '.partiel')
    if temporaire.exists():
        temporaire.unlink()
    try:
        with closing(B.ouvrir(desk)) as source, closing(_fichier(desk, temporaire)) as cible:
            n = copier(source, cible)
            cible.x("INSERT INTO az134_schema(cle,valeur) VALUES('copie_du',?) ON CONFLICT(cle) DO UPDATE SET valeur=excluded.valeur", desk.now())
        os.chmod(temporaire, 0o600)
        os.replace(temporaire, base / COPIE)
    except Exception as ex:   # noqa: BLE001
        arret = B.panne(ex)
        if arret:
            raise arret from ex
        raise
    from .migration_fils134 import copie_de_sauvegarde as discussions
    return n + (discussions(desk) or 0)


def copie_connue(desk):
    """(date, nombre de dossiers) de la dernière copie, ou None. Lecture seule."""
    chemin = Path(desk.c['state_dir']) / COPIE
    if not chemin.is_file():
        return None
    try:
        with closing(sqlite3.connect('file:%s?mode=ro' % chemin.as_posix(), uri=True, timeout=3)) as db:
            r = db.execute("SELECT valeur FROM az134_schema WHERE cle='copie_du'").fetchone()
            return (r[0] if r else '', db.execute('SELECT COUNT(*) FROM az134_plan').fetchone()[0])
    except sqlite3.Error:
        return None


def reprendre_copie(desk, remplacer=False, par=''):
    """Après une restauration : la copie de la sauvegarde retourne dans PostgreSQL."""
    copie = Path(desk.c['state_dir']) / COPIE
    if not copie.is_file():
        raise Stop('base134_copie_absente')
    try:
        with closing(_fichier(desk, copie)) as source, closing(B.ouvrir(desk)) as cible:
            if remplacer and pleine(cible):
                copie_datee(desk, cible)
            n = copier(source, cible, remplacer)
    except Stop:
        raise
    except Exception as ex:   # noqa: BLE001
        arret = B.panne(ex)
        if arret:
            raise arret from ex
        raise
    desk.audit('conduite134_copie_reprise', {'lignes': n, 'par': par})
    from .migration_fils134 import reprendre_copie as discussions
    return n + (discussions(desk, remplacer, par) or 0)


def main(argv):
    if len(argv) < 3 or argv[1] not in ('copie', 'reprendre'):
        print('usage : python -m agent.migration134 copie|reprendre <config.json> [--remplacer]', file=sys.stderr)
        return 2
    from .common import load_config
    from .desk import Desk
    desk = Desk(load_config(argv[2]))
    try:
        n = copie_de_sauvegarde(desk) if argv[1] == 'copie' else reprendre_copie(desk, '--remplacer' in argv, 'maintenance')
    except Stop as ex:
        print('conduite et discussions : %s' % B.MESSAGES.get(str(ex), str(ex)), file=sys.stderr)
        return 1
    finally:
        desk.db.close()
    print('conduite et discussions : %s' % ('base intégrée, rien à copier' if n is None else '%d lignes copiées et comparées' % n))
    return 0


if __name__ == '__main__':
    raise SystemExit(main(sys.argv))

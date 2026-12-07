"""5.6.96 (lot affichage) : services communs de l'interface.

- U05 : ``Server-Timing`` agrégé par requête de page : authentification, SQLite (durée et nombre de requêtes), construction de la page,
  total. Des nombres seulement : jamais de titre de dossier, de filtre, d'adresse ni de texte de requête. Les compteurs vivent dans le fil
  d'exécution de la requête et sont remis à zéro à chaque requête (``demarrer``) ; hors requête mesurée, rien n'est compté.
- U03 : police choisie par la personne (``tableau5688``), lue une fois puis gardée en mémoire du processus ; l'enregistrement d'un nouveau
  choix efface la valeur gardée (``oublier_police``). Par défaut : Figtree, sans attribut sur la page.
- U07 : ``compte_courant`` et ``empreinte_compte`` : repère court du compte (jamais l'identifiant), lu par ``v5689-navigation.js`` pour ne
  revenir en arrière par l'historique que vers une liste ouverte par le même compte.
"""
import hashlib
import json
import re
import sqlite3
import threading
import time
from html import escape
from pathlib import Path

_chrono = threading.local()
NOMS = ('auth', 'sqlite', 'blocs')


# ------------------------------------------------------------------------------------------------ U05 : mesure du retour
def demarrer():
    """Nouvelle requête : compteurs à zéro (un fil d'exécution n'hérite jamais des valeurs de la requête précédente)."""
    if getattr(_chrono, 'memo', None):   # 5.6.118 : requête précédente interrompue avant ``terminer`` : ses connexions sont fermées ici
        terminer()
    _chrono.valeurs = {}
    _chrono.requetes = 0
    _chrono.imap = 0
    _chrono.debut = time.perf_counter()
    _chrono.memo = {}


def memo_requete(cle, calcul):
    """U06 : un calcul demandé deux fois par la même page (ex. points de santé : en-tête et panneau d'Aujourd'hui) n'est fait qu'une fois.
    Mémoire limitée à l'affichage d'une page (requête GET en cours) ; une action (POST), le travailleur ou un test hors requête refont toujours
    le calcul : rien de ce qui vient d'être décidé n'est lu dans une valeur gardée."""
    memo = getattr(_chrono, 'memo', None)
    from .common import _TRACKED
    if memo is None or getattr(_chrono, 'valeurs', None) is None or getattr(_TRACKED, 'mode', '') != 'read':   # affichage (GET) seulement : une action relit tout
        return calcul()
    if cle not in memo:
        memo[cle] = calcul()
    return memo[cle]


def actif():
    return getattr(_chrono, 'valeurs', None) is not None


def reglage_brut(db, cle):
    """5.6.101 (lot P, P02) : valeur JSON brute d'un réglage (``Desk.settings``), ou ``None``. Pendant l'affichage d'une page (GET mesuré),
    une clé lue sur une connexion n'est relue que si cette connexion a écrit depuis (``total_changes``) : chaque appelant décode sa propre
    copie, rien de modifiable n'est partagé. Une action (POST), le travailleur ou un test hors requête lisent toujours la base."""
    memo = getattr(_chrono, 'memo', None)
    from .common import _TRACKED
    if memo is None or getattr(_chrono, 'valeurs', None) is None or getattr(_TRACKED, 'mode', '') != 'read':
        row = db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
        return row[0] if row else None
    vu = memo.get(('reglage', id(db), cle))
    if vu is not None and vu[0] is db and vu[1] == db.total_changes:
        return vu[2]
    row = db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
    memo[('reglage', id(db), cle)] = (db, db.total_changes, row[0] if row else None)   # la connexion est gardée : son identifiant ne resservira pas
    return row[0] if row else None


def une_fois(db, nom, calcul):
    """5.6.101 (lot P, P02) : préparation de schéma (tables, colonnes, index) demandée plusieurs fois par le même affichage (GET) : faite une
    fois par connexion et par page. Une action (POST), le travailleur ou un test hors requête la refont toujours."""
    memo = getattr(_chrono, 'memo', None)
    from .common import _TRACKED
    if memo is None or getattr(_chrono, 'valeurs', None) is None or getattr(_TRACKED, 'mode', '') != 'read':
        return calcul()
    vu = memo.get(('une_fois', nom, id(db)))
    if vu is not None and vu[0] is db:
        return vu[1]
    resultat = calcul()
    memo[('une_fois', nom, id(db))] = (db, resultat)
    return resultat


def table_presente(db, nom):
    """5.6.101 (lot P, P02) : la table existe-t-elle ? Pendant l'affichage d'une page (GET), la liste des tables est lue une fois par connexion.
    Une table créée plus tard dans la même lecture est vide : la dire absente ne change rien à ce qui est affiché."""
    memo = getattr(_chrono, 'memo', None)
    from .common import _TRACKED
    if memo is None or getattr(_chrono, 'valeurs', None) is None or getattr(_TRACKED, 'mode', '') != 'read':
        return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    vu = memo.get(('tables', id(db)))
    if vu is None or vu[0] is not db:
        vu = memo[('tables', id(db))] = (db, frozenset(r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")))
    return nom in vu[1]


def ajouter(nom, secondes):
    valeurs = getattr(_chrono, 'valeurs', None)
    if valeurs is not None and nom in NOMS:
        valeurs[nom] = valeurs.get(nom, 0.0) + max(0.0, secondes)


def requete_sqlite(secondes):
    """Appelé par la connexion du bureau (``ecritures5636.TimedConnection``) après chaque requête SQL ; sans mesure ouverte, rien."""
    if getattr(_chrono, 'valeurs', None) is not None:
        _chrono.valeurs['sqlite'] = _chrono.valeurs.get('sqlite', 0.0) + max(0.0, secondes)
        _chrono.requetes += 1


def requete_imap(secondes, commandes=1):
    """5.6.100 (lot F, R08) : appelé par ``mailbox`` pour chaque commande IMAP (et la connexion, sans commande) ; sans mesure ouverte, rien."""
    if getattr(_chrono, 'valeurs', None) is not None:
        _chrono.valeurs['imap'] = _chrono.valeurs.get('imap', 0.0) + max(0.0, secondes)
        _chrono.imap = getattr(_chrono, 'imap', 0) + int(commandes)


def releve():
    """5.6.100 (lot F) : nombres de la requête en cours (requêtes SQLite, commandes IMAP), pour les essais et ``scripts/mesure56100.py``."""
    if getattr(_chrono, 'valeurs', None) is None:
        return {}
    return {'requetes_sqlite': _chrono.requetes, 'commandes_imap': getattr(_chrono, 'imap', 0),
            'imap_ms': round(_chrono.valeurs.get('imap', 0.0) * 1000, 1), 'sqlite_ms': round(_chrono.valeurs.get('sqlite', 0.0) * 1000, 1)}


def marquer_auth():
    """Fin de l'authentification et de la préparation de la requête : le temps écoulé depuis ``demarrer`` est compté une fois."""
    if actif() and 'auth' not in _chrono.valeurs:
        _chrono.valeurs['auth'] = time.perf_counter() - _chrono.debut
        _chrono.apres_auth = time.perf_counter()


def entete():
    """Valeur de ``Server-Timing`` ou ``''`` hors mesure : ``auth;dur=3.1, sqlite;dur=20.5;desc="42", blocs;dur=60.0, total;dur=80.2``.
    ``blocs`` : temps écoulé après l'authentification (construction de la page, SQLite compris)."""
    valeurs = getattr(_chrono, 'valeurs', None)
    if valeurs is None or 'auth' not in valeurs:   # requête non authentifiée (connexion, fichier public) : rien à publier
        return ''
    fin = time.perf_counter()
    blocs = fin - _chrono.apres_auth
    parts = ['auth;dur=%.1f' % (valeurs.get('auth', 0.0) * 1000), 'sqlite;dur=%.1f;desc="%d"' % (valeurs.get('sqlite', 0.0) * 1000, _chrono.requetes),
             'blocs;dur=%.1f' % (blocs * 1000), 'total;dur=%.1f' % ((fin - _chrono.debut) * 1000)]
    if 'imap' in valeurs:   # 5.6.100 (lot F, R08) : temps IMAP et nombre de commandes, seulement si la route a parlé à la messagerie
        parts.insert(2, 'imap;dur=%.1f;desc="%d"' % (valeurs['imap'] * 1000, getattr(_chrono, 'imap', 0)))
    return ', '.join(parts)


def terminer():
    memo = getattr(_chrono, 'memo', None) or {}
    for cle, valeur in list(memo.items()):   # 5.6.118 (L3) : connexions de lecture partagées par la requête, fermées avec elle
        if isinstance(cle, tuple) and cle and cle[0] == 'lecture56118':
            try:
                valeur.close()
            except Exception:   # noqa: BLE001 — la fermeture ne gêne jamais la réponse
                pass
    _chrono.valeurs = None
    _chrono.apres_auth = None
    _chrono.memo = None


# ------------------------------------------------------------------------------------------------ 5.6.118 (L3) : sans attente du réseau
class sans_attente_reseau:
    """5.6.118 (lot L3) : bloc d'affichage pendant lequel les sondes de service qui le prévoient (Ollama dans les points de santé de
    l'en-tête d'Aujourd'hui) rendent leur dernière valeur connue et se relancent en arrière-plan, au lieu d'attendre le réseau (un
    Ollama arrêté faisait attendre la page 2 s sous Windows, le refus de connexion étant répété par le système). Imbricable."""

    def __enter__(self):
        self._avant = getattr(_chrono, 'sans_reseau', False)
        _chrono.sans_reseau = True
        return self

    def __exit__(self, *_exc):
        _chrono.sans_reseau = self._avant
        return False


def sans_reseau():
    """Vrai dans un bloc ``sans_attente_reseau`` du fil d'exécution courant."""
    return bool(getattr(_chrono, 'sans_reseau', False))


# ------------------------------------------------------------------------------------------------ 5.6.118 (L3) : lecture partagée
class _LecturePartagee:
    """5.6.118 (lot L3) : connexion SQLite en LECTURE SEULE partagée par l'affichage d'une page (GET, même fil d'exécution).

    Chaque connexion neuve à la base de l'état analyse tout le schéma à sa première requête (environ 1 500 tables, index et
    déclencheurs : 8 à 11 ms sous Windows) ; une page en ouvrait une quinzaine pour lire des réglages (barre de navigation, présentation,
    langue, dictée…). Ici, une seule par requête et par base. Mêmes données : en mode « autocommit », chaque lecture est sa propre
    transaction et voit tout ce qui est validé au moment où elle s'exécute, comme une connexion neuve. ``close`` est sans effet (la
    connexion est fermée avec la requête, ``terminer``) ; chaque appelant reçoit son propre objet : le ``row_factory`` qu'il pose ne vaut
    que pour ses lectures."""
    __slots__ = ('_con', 'row_factory')

    def __init__(self, con):
        self._con = con
        self.row_factory = None

    def execute(self, sql, parametres=()):
        if not str(sql).lstrip()[:6].upper().startswith(('SELECT', 'PRAGMA', 'WITH')):
            raise sqlite3.OperationalError('lecture seule')   # jamais d'écriture par ce chemin (la base est ouverte en lecture seule)
        curseur = self._con.cursor()
        curseur.row_factory = self.row_factory
        return curseur.execute(sql, parametres)

    def close(self):
        """Sans effet : la connexion appartient à la requête."""

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


def lecture_partagee(chemin):
    """5.6.118 (lot L3) : connexion de lecture partagée (``_LecturePartagee``) pendant l'affichage mesuré d'une page (GET), ``None`` sinon
    (action, travailleur, essai hors requête, base absente) : l'appelant ouvre alors sa propre connexion, comme avant."""
    memo = getattr(_chrono, 'memo', None)
    from .common import _TRACKED
    if memo is None or getattr(_chrono, 'valeurs', None) is None or getattr(_TRACKED, 'mode', '') != 'read' or not chemin:
        return None
    import os
    cle = ('lecture56118', os.path.normcase(os.path.abspath(str(chemin))))
    con = memo.get(cle)
    if con is None:
        fichier = Path(chemin)
        if not fichier.is_file():
            return None
        try:
            con = memo[cle] = sqlite3.connect(fichier.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        except sqlite3.Error:
            return None
    return _LecturePartagee(con)


# ------------------------------------------------------------------------------------------------ compte de la requête
def compte_courant():
    """Compte de la requête en cours (``i18n5631.begin`` le pose pour chaque requête authentifiée) ; ``cabinet`` hors requête."""
    from .i18n5631 import _ctx
    return getattr(_ctx, 'owner', '') or 'cabinet'


def empreinte_compte(owner):
    """Repère court et stable du compte : distingue deux comptes sur le même poste, sans écrire l'identifiant dans la page."""
    return hashlib.sha256(('axiorhub-compte:' + str(owner or 'cabinet')).encode('utf-8')).hexdigest()[:12]


# ------------------------------------------------------------------------------------------------ U03 : police par compte
_POLICES_GARDEES = {}
_VERROU = threading.Lock()
GARDE_S = 300


def oublier_police(state_dir, owner):
    with _VERROU:
        _POLICES_GARDEES.pop((str(state_dir), str(owner or 'cabinet')), None)


def police_compte(cfg, owner):
    """Police choisie par la personne : ``figtree`` (défaut), ``plex`` ou ``systeme``. Lecture seule de ``tableau5688`` sans ouvrir de bureau
    (aucune préparation de schéma), gardée cinq minutes ; une base illisible ou occupée rend la police par défaut, jamais une erreur."""
    from .ui_tokens5689 import POLICES, POLICE_DEFAUT
    state = str((cfg or {}).get('state_dir') or '')
    cle = (state, str(owner or 'cabinet'))
    with _VERROU:
        garde = _POLICES_GARDEES.get(cle)
    if garde and garde[1] > time.monotonic():
        return garde[0]
    valeur = POLICE_DEFAUT
    db = Path(state) / 'desk.sqlite3' if state else None
    if db is not None and db.is_file():
        try:
            con = sqlite3.connect('file:%s?mode=ro' % db.as_posix(), uri=True, timeout=0.5)
            try:
                row = con.execute('SELECT data FROM tableau5688 WHERE owner=?', (cle[1],)).fetchone()
            finally:
                con.close()
            choisie = (json.loads(row[0]) if row else {}).get('police')
            valeur = choisie if choisie in POLICES else POLICE_DEFAUT
        except (sqlite3.Error, ValueError, TypeError, AttributeError):
            valeur = POLICE_DEFAUT
    with _VERROU:
        if len(_POLICES_GARDEES) > 500:
            _POLICES_GARDEES.clear()
        _POLICES_GARDEES[cle] = (valeur, time.monotonic() + GARDE_S)
    return valeur


def marquer_police(html, police):
    """Pose ``data-police`` sur ``<html>`` pour une variante ; la police par défaut ne laisse aucune trace dans la page."""
    from .ui_tokens5689 import POLICES, POLICE_DEFAUT
    if police == POLICE_DEFAUT or police not in POLICES or 'data-police=' in html[:600]:
        return html
    return re.sub(r'<html(?=[\s>])', '<html data-police="%s"' % escape(police, quote=True), html, count=1)

"""5.6.113 (lot 2) : comptes AxiorHub et Open WebUI liés.

Toute création, tout changement de rôle, toute désactivation ou réactivation d'un compte d'AxiorHub met en file un travail
(``openwebui_comptes56113``, aiguillé par ``Desk.perform``) qui fait la même chose dans l'Open WebUI du cabinet, avec la clé d'API
d'administrateur gardée chiffrée par AxiorHub (``conversations56112.cle_admin``). Un changement de compte n'échoue JAMAIS à cause d'Open
WebUI : sans Open WebUI relié, en panne ou refusant, le compte d'AxiorHub est enregistré ; le travail est rejoué plus tard (essais espacés,
puis « Synchroniser les comptes » dans Paramètres › Open WebUI, carte « Open WebUI du cabinet »).

- Comptes concernés : ceux de l'annuaire local — version serveur (``connexion5648``, dont l'administrateur « cabinet ») ou distribution
  autonome (``standalone_auth``). Les membres vus par Nextcloud ou l'ExApp, sans compte local, ne sont pas synchronisés.
- Identifiant Open WebUI = adresse électronique : ``users.email`` (ou l'identifiant s'il en est une) ; pour « cabinet », l'adresse de
  récupération de l'administrateur. Sans adresse : état « sans_adresse », rien n'est créé.
- Correspondance gardée par identifiant Open WebUI (table ``openwebui_comptes_v56113``) : une adresse changée dans AxiorHub est reportée sur
  le même compte Open WebUI ; un compte Open WebUI déjà présent à cette adresse est repris (jamais doublé).
- Rôles : administrateur → ``admin`` (il lit les conversations de tous : décision du cabinet, ``ENABLE_ADMIN_CHAT_ACCESS`` reste vrai) ;
  avocat, assistant, secrétaire, stagiaire et tout autre rôle → ``user``. Désactivation → ``pending`` : Open WebUI relit le rôle à chaque
  requête, la session et les clés d'API de la personne n'ouvrent plus rien ; rien n'est supprimé (conversations gardées). Réactivation →
  rôle d'origine. AUCUNE suppression automatique (aucun ``DELETE``).
- Mot de passe : AxiorHub ne garde que l'empreinte. Le mot de passe saisi en clair (création, changement par la personne, mot de passe
  provisoire donné par l'administrateur) est recopié dans Open WebUI (``POST /api/v1/users/{id}/update``) par le travail ; en attendant,
  il est gardé CHIFFRÉ (coffre ``vault567``), jamais dans la file, la base, l'audit ni un journal, et effacé dès qu'il est recopié (ou au
  bout de 72 heures). Un compte existant reçoit son mot de passe Open WebUI à son prochain changement de mot de passe dans AxiorHub.
- Compte créé : sa clé d'API est créée avec la session rendue à la création et gardée chiffrée pour la personne (même coffre que la clé
  saisie à la main : conversation propre à chaque dossier, et lots suivants).

Routes Open WebUI employées (essayées sur la 0.13.5) : ``GET /api/v1/users/?query=``, ``POST /api/v1/auths/add``,
``POST /api/v1/users/{id}/update``, ``POST /api/v1/auths/api_key`` (session du compte créé).

Route AxiorHub : ``POST /api440/m56113/openwebui/comptes/synchroniser`` (administrateur, CSRF, clé d'idempotence, no-store).
"""
import base64
import copy
from html import escape as e
import json
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import quote

from .common import Stop

TABLE = 'openwebui_comptes_v56113'
TRAVAIL = 'openwebui_comptes56113'
PREFIXE = 'm56113/openwebui/'
ETAT_RECONCILIATION = 'openwebui56113:comptes'
SCHEMA = ('CREATE TABLE IF NOT EXISTS openwebui_comptes_v56113(owner TEXT NOT NULL, origin TEXT NOT NULL, owui_user_id TEXT NOT NULL DEFAULT \'\', '
          'email TEXT NOT NULL DEFAULT \'\', role_axh TEXT NOT NULL DEFAULT \'\', role_owui TEXT NOT NULL DEFAULT \'\', etat TEXT NOT NULL DEFAULT \'a_creer\', '
          'synced_at TEXT NOT NULL DEFAULT \'\', erreur TEXT NOT NULL DEFAULT \'\', essais INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(origin, owner));\n'
          'CREATE UNIQUE INDEX IF NOT EXISTS openwebui_comptes_v56113_id ON openwebui_comptes_v56113(origin, owui_user_id) WHERE owui_user_id<>\'\';')
DELAI = 20
DELAIS_ESSAI = (300, 900, 3600, 4 * 3600, 12 * 3600)   # nouvel essai après une panne d'Open WebUI ; ensuite : « Synchroniser les comptes »
MDP_VALIDITE = 72 * 3600
MDP_MAX_OCTETS = 72        # Open WebUI chiffre les mots de passe avec bcrypt : au-delà de 72 octets, il refuse ou tronque
COURRIEL = re.compile(r'[^@\s/\\]{1,64}@[A-Za-z0-9.\-]{1,190}\.[A-Za-z]{2,}')
ID_OWUI = re.compile(r'[A-Za-z0-9_\-]{1,100}')
PANNES = ('openwebui_injoignable',)
LIBELLES_ETAT = {'synchronise': 'synchronisé', 'en_attente': 'en attente (Open WebUI ne répond pas)', 'desactive': 'désactivé (en attente)',
                 'sans_adresse': 'sans adresse électronique', 'erreur': 'refusé par Open WebUI', 'a_creer': 'à créer',
                 'conflit_adresse': 'adresse en conflit : rien n’est fait', 'compte_existant': 'compte Open WebUI existant, non relié',
                 'confirmation_requise': 'compte administrateur d’Open WebUI : à appliquer par un administrateur'}
REGLAGE_MDP_ADMIN = 'openwebui56113:mot_de_passe_administrateurs'   # {'recopier': bool, 'revision': int} ; NON recopié par défaut (décision de l'utilisateur)
MESSAGES = {'role_insuffisant': 'Votre rôle ne permet pas cette action.', 'introuvable': 'Action inconnue.',
            'openwebui_non_configure': 'L’adresse d’Open WebUI n’est pas réglée (Paramètres › Open WebUI).',
            'cle_admin_absente': 'Open WebUI n’est pas encore relié à AxiorHub : lancez sudo axiorhub-mail openwebui sur le serveur.',
            'openwebui_injoignable': 'Open WebUI ne répond pas : les comptes seront synchronisés au prochain essai.',
            'cle_admin_refusee': 'Open WebUI refuse la clé d’administrateur gardée par AxiorHub : relancez sudo axiorhub-mail openwebui.',
            'requete_trop_longue': 'Demande trop longue.', 'cle_requise': 'Clé d’idempotence absente : rechargez la page.',
            'cle_reutilisee': 'Cette demande a déjà servi à autre chose : rechargez la page.', 'operation_en_cours': 'Synchronisation déjà en cours.',
            'destination_non_autorisee': 'Le mode « local strict » n’admet pas encore l’adresse d’Open WebUI.',
            'conflit_adresse': 'Cette adresse est portée par plusieurs comptes d’AxiorHub : corrigez-la avant de relier le compte.',
            'compte_open_webui_deja_lie': 'Ce compte Open WebUI est déjà relié à un autre compte d’AxiorHub.',
            'compte_open_webui_absent': 'Aucun compte Open WebUI relié à votre compte : synchronisez les comptes d’abord.',
            'valeur_invalide': 'Valeur refusée.', 'conflit_de_revision': 'Le réglage a changé depuis l’affichage de la page : rechargez-la.'}
STATUTS = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'openwebui_non_configure': '409 Conflict',
           'cle_admin_absente': '409 Conflict', 'openwebui_injoignable': '503 Service Unavailable', 'cle_admin_refusee': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'cle_requise': '400 Bad Request', 'cle_reutilisee': '409 Conflict',
           'operation_en_cours': '409 Conflict', 'destination_non_autorisee': '403 Forbidden', 'conflit_de_revision': '409 Conflict',
           'conflit_adresse': '409 Conflict', 'compte_open_webui_deja_lie': '409 Conflict', 'compte_open_webui_absent': '409 Conflict',
           'valeur_invalide': '400 Bad Request'}
_VERROU = threading.Lock()


# ------------------------------------------------------------------------------------------------ correspondances
def schema(desk, script):
    """Tables créées instruction par instruction, JAMAIS par ``executescript`` : dans la transaction de l'appelant (réponse de l'agent,
    suppression d'une discussion), il la validerait et ferait disparaître son point de sauvegarde. Rien n'est validé ici si l'appelant
    avait une transaction ouverte."""
    ouverte = desk.db.in_transaction
    for instruction in (x.strip() for x in script.split(';')):
        if instruction:
            desk.db.execute(instruction)
    if not ouverte and desk.db.in_transaction:
        desk.db.commit()


def ensure_schema(desk):
    schema(desk, SCHEMA)
    colonnes = {r[1] for r in desk.db.execute('PRAGMA table_info(%s)' % TABLE)}
    for nom in ('provenance', 'candidat'):   # correctif de sécurité : seuls les comptes créés (ou reliés par un administrateur) sont modifiés
        if nom not in colonnes:
            schema(desk, "ALTER TABLE %s ADD COLUMN %s TEXT NOT NULL DEFAULT ''" % (TABLE, nom))


def role_open_webui(role_axh, actif=True):
    """administrateur → admin ; tout autre rôle (avocat, assistant, secrétaire, stagiaire…) → user ; compte désactivé → pending."""
    if not actif:
        return 'pending'
    return 'admin' if str(role_axh or '') == 'administrateur' else 'user'


def _relie(desk):
    from .conversations56112 import adresse, cle_admin
    base = adresse(desk)
    return (base, cle_admin(desk)) if base else ('', '')


def _origine(base):
    from .conversations56112 import origine
    return origine(base)


def _ligne(desk, origine, owner):
    r = desk.db.execute('SELECT * FROM %s WHERE origin=? AND owner=?' % TABLE, (origine, owner)).fetchone()
    return dict(r) if r else None


def _enregistrer(desk, origine, owner, **champs):
    ensure_schema(desk)
    actuelle = _ligne(desk, origine, owner) or {'owner': owner, 'origin': origine, 'owui_user_id': '', 'email': '', 'role_axh': '', 'role_owui': '',
                                                  'etat': 'a_creer', 'synced_at': '', 'erreur': '', 'essais': 0, 'provenance': '', 'candidat': ''}
    actuelle.update(champs)
    if actuelle['owui_user_id'] and desk.db.execute('SELECT 1 FROM %s WHERE origin=? AND owui_user_id=? AND owner<>?' % TABLE,
                                                    (origine, actuelle['owui_user_id'], owner)).fetchone():
        raise Stop('compte_open_webui_deja_lie')   # un identifiant Open WebUI ne désigne qu'un compte d'AxiorHub : jamais repris à un autre
    desk.db.execute('INSERT OR REPLACE INTO %s(owner,origin,owui_user_id,email,role_axh,role_owui,etat,synced_at,erreur,essais,provenance,candidat) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)' % TABLE,
                    tuple(actuelle.get(k, '') for k in ('owner', 'origin', 'owui_user_id', 'email', 'role_axh', 'role_owui', 'etat', 'synced_at',
                                                       'erreur', 'essais', 'provenance', 'candidat')))
    desk.db.commit()
    return actuelle


def correspondances(desk):
    """Lecture seule (affichage d'une page) : la table n'est jamais créée ici."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return []
    return [dict(r) for r in desk.db.execute('SELECT owner,origin,owui_user_id,email,role_axh,role_owui,etat,synced_at,erreur,essais FROM %s ORDER BY owner' % TABLE)]


# ------------------------------------------------------------------------------------------------ annuaire local d'AxiorHub
def _nom_administrateur(state):
    from .comptes5642 import OVERRIDE
    try:
        return str(json.loads((Path(state) / OVERRIDE).read_text(encoding='utf-8')).get('username') or '') or 'Administrateur du cabinet'
    except (OSError, ValueError, AttributeError):
        return 'Administrateur du cabinet'


def comptes_axiorhub(desk):
    """{owner: {owner, email, name, role, actif, source}} : comptes de l'annuaire LOCAL (version serveur, dont « cabinet », ou distribution
    autonome). Les bases de comptes ne sont ouvertes que par ``sqlite3.connect``."""
    import sqlite3
    out = {}
    from .comptes5642 import standalone
    if standalone():
        from .missions567 import auth_root
        db = sqlite3.connect(str(auth_root() / 'users.sqlite3'), timeout=5)
        db.row_factory = sqlite3.Row
        try:
            colonnes = {r[1] for r in db.execute('PRAGMA table_info(users)')}
            for u in db.execute('SELECT * FROM users'):
                courriel = str(u['email'] or '').strip().lower()
                if courriel:
                    out[courriel] = {'owner': courriel, 'email': courriel, 'name': str(u['name'] if 'name' in colonnes else '') or courriel,
                                     'role': str(u['role'] if 'role' in colonnes else '') or 'avocat', 'actif': bool(u['active']), 'source': 'autonome'}
        finally:
            db.close()
        return out
    from . import connexion5648 as cx
    state = Path(str(desk.c['state_dir']))
    if not (state / cx.DB_NAME).is_file():
        return out
    db = cx.connect(state)
    try:
        out['cabinet'] = {'owner': 'cabinet', 'email': str(cx._setting(db, 'admin_email') or '').strip(), 'name': _nom_administrateur(state),
                          'role': 'administrateur', 'actif': True, 'source': 'serveur'}
        for u in cx.list_users(db):
            out[u['ident']] = {'owner': u['ident'], 'email': str(u['email'] or (u['ident'] if '@' in u['ident'] else '')).strip(),
                               'name': u['name'] or u['ident'], 'role': u['role'], 'actif': bool(u['active']), 'source': 'serveur'}
    finally:
        db.close()
    return out


def titulaires(comptes, courriel):
    """Comptes d'AxiorHub portant cette adresse (casse ignorée)."""
    c = str(courriel or '').strip().lower()
    return sorted(o for o, cpt in comptes.items() if c and str(cpt.get('email') or '').strip().lower() == c)


def reglage_mot_de_passe_administrateurs(desk):
    v = desk.settings(REGLAGE_MDP_ADMIN, None)
    v = v if isinstance(v, dict) else {}
    return {'recopier': v.get('recopier') is True, 'revision': v.get('revision') if type(v.get('revision')) is int else 0}


def recopier_mot_de_passe_administrateurs(desk):
    """Décision de l'utilisateur (28/11/2026) : le mot de passe d'AxiorHub d'un ADMINISTRATEUR n'est PAS recopié dans Open WebUI par défaut
    (Open WebUI n'a pas de second facteur : un mot de passe d'administrateur volé y ouvrirait l'accès administrateur sans la double
    authentification d'AxiorHub). Les autres rôles gardent la recopie au moment de la saisie. Réglable dans la carte Open WebUI."""
    return reglage_mot_de_passe_administrateurs(desk)['recopier']


def _sans_recopie(desk, compte):
    return str((compte or {}).get('role') or '') == 'administrateur' and not recopier_mot_de_passe_administrateurs(desk)


def ident_du_compte(db48, uid):
    """Identifiant (owner) d'un compte de la version serveur d'après son numéro, ou ``''``."""
    try:
        r = db48.execute('SELECT ident FROM users WHERE id=?', (int(uid),)).fetchone()
    except (TypeError, ValueError):
        return ''
    return str(r[0]) if r else ''


# ------------------------------------------------------------------------------------------------ mot de passe en attente (chiffré)
def _chemin_mdp(desk, owner):
    import hashlib
    nom = hashlib.sha256(('openwebui56113:mdp:' + str(owner)).encode('utf-8')).hexdigest()[:40]
    return Path(str(desk.c['state_dir'])) / 'secrets' / 'openwebui56113' / (nom + '.secret')


def _deposer_mdp(desk, owner, mot):
    """Mot de passe saisi en clair, gardé chiffré jusqu'à sa recopie (encodé : le coffre retire les espaces de bord)."""
    from .vault567 import write
    brut = base64.urlsafe_b64encode(json.dumps({'m': mot, 't': int(time.time()), 'n': secrets.token_hex(8)}).encode('utf-8')).decode('ascii')
    write(_chemin_mdp(desk, owner), brut, limit=2048)


def _lire_depot(desk, owner):
    """(mot de passe, marque du dépôt) ; la marque (horodatage et nonce) sert à n'effacer que CE dépôt une fois recopié."""
    p = _chemin_mdp(desk, owner)
    if not p.is_file():
        return '', None
    from .common import read_secret
    try:
        d = json.loads(base64.urlsafe_b64decode(read_secret(p).encode('ascii')).decode('utf-8'))
        mot, quand, marque = str(d['m']), int(d['t']), (int(d['t']), str(d.get('n') or ''))
    except (Stop, ValueError, KeyError, TypeError, OSError):
        _effacer_mdp(desk, owner)
        return '', None
    if time.time() - quand > MDP_VALIDITE:
        _effacer_mdp(desk, owner)
        return '', None
    return mot, marque


def _lire_mdp(desk, owner):
    return _lire_depot(desk, owner)[0]


def _effacer_mdp_si(desk, owner, marque):
    """Efface le dépôt seulement s'il est encore celui qui a été lu : un nouveau mot de passe saisi pendant la recopie (travail regroupé) est
    gardé pour le travail suivant (seconde relecture, point E)."""
    if marque is not None and _lire_depot(desk, owner)[1] == marque:
        _effacer_mdp(desk, owner)


def _effacer_mdp(desk, owner):
    try:
        _chemin_mdp(desk, owner).unlink()
    except OSError:
        pass


# ------------------------------------------------------------------------------------------------ mot de passe initial (montré une fois)
INITIAL_VALIDITE = 30 * 86400


def _chemin_initial(desk, owner):
    import hashlib
    nom = hashlib.sha256(('openwebui56113:initial:' + str(owner)).encode('utf-8')).hexdigest()[:40]
    return Path(str(desk.c['state_dir'])) / 'secrets' / 'openwebui56113' / ('initial-' + nom + '.secret')


def _deposer_initial(desk, owner, courriel, mot):
    """Compte créé par la réconciliation sans mot de passe connu : mot de passe initial gardé chiffré jusqu'à ce que la personne ELLE-MÊME
    l'ait vu une fois (page Conversations IA ou onglet d'un dossier), ou que son vrai mot de passe d'AxiorHub le remplace."""
    from .vault567 import write
    brut = base64.urlsafe_b64encode(json.dumps({'m': mot, 'i': courriel, 't': int(time.time())}).encode('utf-8')).decode('ascii')
    write(_chemin_initial(desk, owner), brut, limit=2048)


def _effacer_initial(desk, owner):
    try:
        _chemin_initial(desk, owner).unlink()
    except OSError:
        pass


def prendre_mot_de_passe_initial(desk, owner):
    """``{identifiant, mot_de_passe}`` à montrer UNE fois à ``owner`` (effacé aussitôt), ou ``None``."""
    p = _chemin_initial(desk, owner)
    if not p.is_file():
        return None
    from .common import read_secret
    try:
        d = json.loads(base64.urlsafe_b64decode(read_secret(p).encode('ascii')).decode('utf-8'))
        out = {'identifiant': str(d['i']), 'mot_de_passe': str(d['m'])}
        trop_vieux = time.time() - int(d['t']) > INITIAL_VALIDITE
    except (Stop, ValueError, KeyError, TypeError, OSError):
        out, trop_vieux = None, True
    _effacer_initial(desk, owner)
    return None if trop_vieux else out


# ------------------------------------------------------------------------------------------------ signalement (après un changement de compte)
def signaler(desk, owner, mot_de_passe=None):
    """Appelé APRÈS un changement de compte validé dans AxiorHub. Met en file la synchronisation de ce compte ; ne lève jamais (le changement
    de compte est déjà fait). Le mot de passe éventuel est gardé chiffré pour le travail, jamais mis dans la file."""
    owner = str(owner or '').strip()
    try:
        if not owner:
            return False
        base, admin = _relie(desk)
        if not base or not admin:
            return False   # Open WebUI pas relié : rien à reporter (la réconciliation créera le compte quand il le sera)
        compte = comptes_axiorhub(desk).get(owner)
        if not compte:
            return False   # membre sans compte local (Nextcloud, ExApp) : jamais synchronisé
        ensure_schema(desk)
        if _sans_recopie(desk, compte):   # rôle ACTUEL : un collaborateur promu n'est plus recopié, un administrateur rétrogradé l'est de nouveau
            mot_de_passe = None
        if mot_de_passe and COURRIEL.fullmatch(compte['email'] or ''):
            if len(str(mot_de_passe).encode('utf-8')) > MDP_MAX_OCTETS:
                _enregistrer(desk, _origine(base), owner, erreur='mot_de_passe_trop_long_pour_open_webui')
            else:
                _deposer_mdp(desk, owner, str(mot_de_passe))
        desk.enqueue(TRAVAIL, {'compte': owner}, origin='user')
        return True
    except Exception:   # noqa: BLE001 — Open WebUI, la file ou le coffre en panne : le compte d'AxiorHub reste enregistré
        return False


def signaler_hors_requete(config, owner, mot_de_passe=None):
    """Même chose depuis une page sans bureau ouvert (page de connexion, distribution autonome) : le bureau est ouvert puis refermé."""
    try:
        from .desk import Desk
        d = Desk(config)
        try:
            return signaler(d, owner, mot_de_passe)
        finally:
            d.db.close()
    except Exception:   # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ appels à Open WebUI
def _client(base, cle):
    from .conversations56112 import client
    return client(base, cle, DELAI)


def _exiger(c, methode, chemin, corps=None):
    from .openwebui_reglage56112 import ErreurOpenWebUI
    statut, data = c.appel(methode, chemin, corps)
    if statut in (401, 403):
        raise ErreurOpenWebUI('cle_admin_refusee')
    if statut >= 500:
        raise ErreurOpenWebUI('openwebui_injoignable')
    if statut >= 400:
        raise ErreurOpenWebUI('http_%d' % statut)
    return data


def _chercher(c, terme):
    data = _exiger(c, 'GET', '/api/v1/users/?query=' + quote(str(terme), safe=''))
    liste = data.get('users') if isinstance(data, dict) else data
    return [u for u in (liste or []) if isinstance(u, dict)]


def _trouver(c, ligne, courriel):
    """Compte Open WebUI de la personne : par l'identifiant gardé (cherché à l'ancienne et à la nouvelle adresse), sinon par l'adresse."""
    ident = (ligne or {}).get('owui_user_id') or ''
    vus = []
    for terme in dict.fromkeys(x for x in (courriel, (ligne or {}).get('email')) if x):
        vus.extend(_chercher(c, terme))
    for u in vus:
        if ident and str(u.get('id') or '') == ident:
            return u
    for u in vus:
        if str(u.get('email') or '').lower() == courriel.lower():
            return u
    return None


def _creer(desk, c, owner, courriel, nom, role, mot):
    """``POST /api/v1/auths/add`` puis clé d'API de la personne (session rendue à la création), gardée chiffrée pour elle."""
    from .openwebui_reglage56112 import ErreurOpenWebUI
    cree = _exiger(c, 'POST', '/api/v1/auths/add', {'name': str(nom or courriel.split('@', 1)[0])[:100], 'email': courriel, 'password': mot, 'role': role})
    ident = str((cree or {}).get('id') or '') if isinstance(cree, dict) else ''
    if not ID_OWUI.fullmatch(ident):
        raise ErreurOpenWebUI('reponse_inattendue')
    cle_creee = False
    jeton = str(cree.get('token') or '')
    from .conversations56112 import CLE_FORME, _chemin_cle, cle_api
    if role != 'pending' and CLE_FORME.fullmatch(jeton) and not cle_api(desk, owner):
        session = copy.copy(c)   # même instance, même passerelle, même faux Open WebUI des essais ; seule la clé change
        session.cle = jeton
        try:
            statut, k = session.appel('POST', '/api/v1/auths/api_key')
            cle = str((k or {}).get('api_key') or '') if isinstance(k, dict) else ''
            if statut == 200 and CLE_FORME.fullmatch(cle):
                from .vault567 import write
                write(_chemin_cle(desk, owner), cle, limit=512)
                cle_creee = True
        except Stop:   # clés d'API non permises : la personne pourra saisir la sienne ; le compte est créé
            pass
    return ident, cle_creee


def _mettre_a_jour(c, u, role, courriel, mot=''):
    """``POST /api/v1/users/{id}/update`` avec le formulaire complet relu (nom et image du compte gardés)."""
    forme = {'role': role, 'name': str(u.get('name') or courriel.split('@', 1)[0])[:100], 'email': courriel,
             'profile_image_url': str(u.get('profile_image_url') or '/user.png')}
    if mot:
        forme['password'] = mot
    _exiger(c, 'POST', '/api/v1/users/%s/update' % quote(str(u['id']), safe=''), forme)


# ------------------------------------------------------------------------------------------------ synchronisation d'un compte
def synchroniser_un(desk, owner, c=None, comptes=None, autoriser_admin=False):
    """Aligne le compte Open WebUI de ``owner`` sur son compte d'AxiorHub. Rend ``{owner, etat, action, erreur}`` (jamais de secret).
    Une panne d'Open WebUI (``openwebui_injoignable``) est rendue en état ``en_attente`` ; la clé d'administrateur refusée lève.

    Garde-fous (relecture de sécurité 5.6.113) : une adresse portée par plusieurs comptes d'AxiorHub, ou un compte Open WebUI déjà relié à un
    autre compte, donne ``conflit_adresse`` et rien n'est fait ; un compte Open WebUI qu'AxiorHub n'a pas créé n'est jamais modifié ni relié
    (``compte_existant`` : « Relier ce compte existant », par un administrateur) ; un compte administrateur d'Open WebUI n'est jamais rétrogradé
    ni réécrit par ce chemin automatique (``confirmation_requise`` : « Appliquer », par un administrateur ; ``autoriser_admin``)."""
    from .openwebui_reglage56112 import ErreurOpenWebUI
    base, admin = _relie(desk)
    if not base or not admin:
        return {'owner': owner, 'etat': 'non_relie', 'action': 'aucune', 'erreur': ''}
    compte = (comptes if comptes is not None else comptes_axiorhub(desk)).get(owner)
    if not compte:
        return {'owner': owner, 'etat': 'hors_annuaire', 'action': 'aucune', 'erreur': ''}
    ensure_schema(desk)
    o = _origine(base)
    courriel = str(compte['email'] or '').strip()
    role = role_open_webui(compte['role'], compte['actif'])
    with _VERROU:
        ligne = _ligne(desk, o, owner)
        if not COURRIEL.fullmatch(courriel):
            _enregistrer(desk, o, owner, email='', role_axh=compte['role'], role_owui='', etat='sans_adresse', erreur='', essais=0)
            _effacer_mdp(desk, owner)
            return {'owner': owner, 'etat': 'sans_adresse', 'action': 'aucune', 'erreur': ''}
        partage = titulaires(comptes if comptes is not None else comptes_axiorhub(desk), courriel)
        if len(partage) > 1:
            _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], etat='conflit_adresse', erreur='adresse_partagee', candidat='')
            _effacer_mdp(desk, owner)
            return {'owner': owner, 'etat': 'conflit_adresse', 'action': 'aucune', 'erreur': 'adresse_partagee'}
        c = c or _client(base, admin)
        mot, marque = _lire_depot(desk, owner)
        if mot and _sans_recopie(desk, compte):   # déposé avant une promotion ou un changement du réglage : jamais recopié pour un administrateur
            _effacer_mdp(desk, owner)
            mot, marque = '', None
        try:
            u = _trouver(c, ligne, courriel)
            if u is None:
                if not compte['actif']:   # compte désactivé sans compte Open WebUI : rien n'est créé
                    _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], role_owui='', etat='desactive', erreur='', essais=0,
                                 synced_at=desk.now())
                    _effacer_mdp(desk, owner)
                    return {'owner': owner, 'etat': 'desactive', 'action': 'aucune', 'erreur': ''}
                initial = '' if mot else secrets.token_urlsafe(12)
                ident, cle_creee = _creer(desk, c, owner, courriel, compte['name'], role, mot or initial)
                provenance = 'cree'
                if initial:   # compte antérieur au lot 2 (empreinte seulement) : mot de passe initial montré une fois à la personne elle-même
                    _deposer_initial(desk, owner, courriel, initial)
                action = 'cree'
                desk.audit('openwebui56113_compte_cree', {'owner': owner, 'role': role, 'mot_de_passe_recopie': bool(mot), 'cle_api': cle_creee})
            else:
                ident = str(u.get('id') or '')
                if not ID_OWUI.fullmatch(ident):
                    raise ErreurOpenWebUI('reponse_inattendue')
                autre = desk.db.execute('SELECT owner FROM %s WHERE origin=? AND owui_user_id=? AND owner<>?' % TABLE, (o, ident, owner)).fetchone()
                if autre:   # compte Open WebUI déjà relié à un autre compte d'AxiorHub : jamais repris
                    _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], etat='conflit_adresse', erreur='compte_lie_a_un_autre', candidat='')
                    _effacer_mdp(desk, owner)
                    return {'owner': owner, 'etat': 'conflit_adresse', 'action': 'aucune', 'erreur': 'compte_lie_a_un_autre'}
                lie = bool(ligne and ligne.get('owui_user_id') == ident and ligne.get('provenance') in ('cree', 'relie'))
                if not lie:   # compte qu'AxiorHub n'a pas créé (inscription libre, création à la main) : jamais modifié sans un administrateur
                    _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], role_owui=str(u.get('role') or ''), etat='compte_existant',
                                 erreur='', candidat=ident)
                    desk.audit('openwebui56113_compte_existant', {'owner': owner})
                    return {'owner': owner, 'etat': 'compte_existant', 'action': 'aucune', 'erreur': ''}
                change = str(u.get('role') or '') != role or str(u.get('email') or '').lower() != courriel.lower() or bool(mot)
                if change and str(u.get('role') or '') == 'admin' and not autoriser_admin:
                    _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], role_owui='admin', etat='confirmation_requise', erreur='')
                    return {'owner': owner, 'etat': 'confirmation_requise', 'action': 'aucune', 'erreur': ''}
                provenance = ligne.get('provenance')
                if change:
                    _mettre_a_jour(c, u, role, courriel, mot)
                action = 'modifie' if change else 'a_jour'
                if change:
                    desk.audit('openwebui56113_compte_modifie', {'owner': owner, 'role': role, 'mot_de_passe_recopie': bool(mot)})
        except ErreurOpenWebUI as ex:
            code = str(ex)
            if code == 'cle_admin_refusee':
                _enregistrer(desk, o, owner, email=courriel, role_axh=compte['role'], etat='erreur', erreur=code)
                raise
            etat = 'en_attente' if code in PANNES else 'erreur'
            _enregistrer(desk, o, owner, email=(ligne or {}).get('email') or courriel, role_axh=compte['role'], etat=etat, erreur=code,
                         essais=int((ligne or {}).get('essais') or 0) + 1)
            return {'owner': owner, 'etat': etat, 'action': 'aucune', 'erreur': code}
        if mot:
            _effacer_mdp_si(desk, owner, marque)
            _effacer_initial(desk, owner)   # le vrai mot de passe d'AxiorHub remplace le mot de passe initial
        _enregistrer(desk, o, owner, owui_user_id=ident, email=courriel, role_axh=compte['role'], role_owui=role,
                     etat='synchronise' if compte['actif'] else 'desactive', synced_at=desk.now(), erreur='', essais=0, provenance=provenance, candidat='')
        return {'owner': owner, 'etat': 'synchronise' if compte['actif'] else 'desactive', 'action': action, 'erreur': ''}


def nouveau_mot_de_passe(desk, owner):
    """« Nouveau mot de passe Open WebUI » (la personne, pour SON compte) : mot de passe propre généré, posé dans Open WebUI (action explicite :
    permise aussi sur un compte administrateur d'Open WebUI), gardé chiffré et montré UNE seule fois à la personne (page Conversations IA ou
    onglet d'un dossier, comme le mot de passe initial)."""
    from .openwebui_reglage56112 import ErreurOpenWebUI
    base, admin = _relie(desk)
    if not base or not admin:
        raise Stop('openwebui_non_configure' if not base else 'cle_admin_absente')
    o = _origine(base)
    ensure_schema(desk)
    compte = comptes_axiorhub(desk).get(owner)
    ligne = _ligne(desk, o, owner)
    if not compte or not ligne or not ligne.get('owui_user_id') or ligne.get('provenance') not in ('cree', 'relie'):
        raise Stop('compte_open_webui_absent')
    c = _client(base, admin)
    with _VERROU:
        try:
            u = _trouver(c, ligne, str(compte['email'] or ''))
            if not u or str(u.get('id') or '') != ligne['owui_user_id']:
                raise Stop('compte_open_webui_absent')
            mot = secrets.token_urlsafe(18)
            _mettre_a_jour(c, u, str(u.get('role') or 'user'), str(compte['email']), mot)
        except ErreurOpenWebUI as ex:
            raise Stop('openwebui_injoignable' if str(ex) in PANNES else str(ex)) from None
        _effacer_mdp(desk, owner)
        _deposer_initial(desk, owner, str(compte['email']), mot)
    desk.audit('openwebui56113_nouveau_mot_de_passe', {'owner': owner})
    return {'message': 'Nouveau mot de passe Open WebUI créé : il s’affiche une seule fois en haut de la page Conversations IA.'}


def regler_mot_de_passe_administrateurs(desk, qui, data):
    from .discussions56109 import revision_attendue
    valeur = data.get('recopier')
    if type(valeur) is not bool:
        raise Stop('valeur_invalide')
    rev = data.get('revision')
    rev = int(rev) if isinstance(rev, str) and rev.isdigit() else rev

    def faire():
        actuel = reglage_mot_de_passe_administrateurs(desk)
        revision_attendue(actuel['revision'], rev)
        desk.setting(REGLAGE_MDP_ADMIN, {'recopier': valeur, 'revision': actuel['revision'] + 1, 'par': qui[0], 'at': desk.now()})
        desk.audit('openwebui56113_reglage_mot_de_passe_administrateurs', {'recopier': valeur, 'par': qui[0]})
        return {'recopier': valeur, 'revision': actuel['revision'] + 1,
                'message': ('Le mot de passe des administrateurs sera recopié dans Open WebUI.' if valeur else
                            'Le mot de passe des administrateurs ne sera plus recopié dans Open WebUI.')}
    return une_fois(desk, qui[0], data.get('cle'), 'openwebui56113_mdp_admin', {'recopier': valeur, 'r': rev}, faire)


def _carte_mot_de_passe(desk, viewer):
    """Réglage (administrateurs) et « Nouveau mot de passe Open WebUI » pour le compte de la personne qui regarde."""
    r = reglage_mot_de_passe_administrateurs(desk)
    cle = lambda: '<input type="hidden" name="cle" value="' + e(secrets.token_urlsafe(18), quote=True) + '">'
    out = ('<form class="m5-form cv113-mdp-admin" data-api="' + PREFIXE + 'comptes/mot-de-passe-administrateurs" data-reload>' + cle() +
           '<input type="hidden" name="revision" value="' + str(r['revision']) + '"><label><input type="checkbox" name="recopier"' +
           (' checked' if r['recopier'] else '') + '> <span>Recopier aussi le mot de passe des administrateurs dans Open WebUI</span></label>'
           '<p class="cv112-aide">Déconseillé : Open WebUI n’a pas de second facteur, un mot de passe d’administrateur volé y ouvrirait l’accès '
           'administrateur sans la double authentification d’AxiorHub.</p><button class="ax-btn ghost" type="submit">Enregistrer</button></form>')
    if viewer and str((comptes_axiorhub(desk).get(viewer) or {}).get('role') or '') == 'administrateur':
        out += ('<form class="m5-form cv113-mdp-propre" data-api="' + PREFIXE + 'comptes/nouveau-mot-de-passe" data-reload>' + cle() +
                '<p class="cv112-aide">Votre mot de passe d’AxiorHub n’est pas recopié dans Open WebUI, qui n’a pas de second facteur. S’il l’a été '
                'pendant les essais, remplacez-le par un mot de passe propre à Open WebUI.</p>'
                '<button class="ax-btn ghost" type="submit">Nouveau mot de passe Open WebUI</button></form>')
    return out


def relier(desk, owner):
    """« Relier ce compte existant » (administrateur d'AxiorHub) : le compte Open WebUI trouvé à l'adresse devient celui de ``owner``, puis il
    est aligné (rôle, adresse ; mot de passe s'il vient d'être saisi)."""
    base, admin = _relie(desk)
    if not base or not admin:
        raise Stop('openwebui_non_configure' if not base else 'cle_admin_absente')
    o = _origine(base)
    ensure_schema(desk)
    ligne = _ligne(desk, o, owner)
    comptes = comptes_axiorhub(desk)
    if not ligne or ligne.get('etat') != 'compte_existant' or not ID_OWUI.fullmatch(str(ligne.get('candidat') or '')) or owner not in comptes:
        raise Stop('introuvable')
    if len(titulaires(comptes, comptes[owner]['email'])) != 1:
        raise Stop('conflit_adresse')
    with _VERROU:
        _enregistrer(desk, o, owner, owui_user_id=ligne['candidat'], provenance='relie', candidat='')
    desk.audit('openwebui56113_compte_relie', {'owner': owner})
    return synchroniser_un(desk, owner, comptes=comptes, autoriser_admin=True)


def reconcilier(desk, c=None):
    """Réconciliation complète (« Synchroniser les comptes ») : chaque compte de l'annuaire local, rien d'autre. S'arrête à la première panne
    d'Open WebUI (les suivants restent à faire)."""
    base, admin = _relie(desk)
    if not base:
        raise Stop('openwebui_non_configure')
    if not admin:
        raise Stop('cle_admin_absente')
    comptes = comptes_axiorhub(desk)
    c = c or _client(base, admin)
    resultats = []
    for owner in sorted(comptes):
        r = synchroniser_un(desk, owner, c, comptes)
        resultats.append(r)
        if r['erreur'] in PANNES:
            break
    resume = {k: sum(1 for r in resultats if r['action'] == k) for k in ('cree', 'modifie', 'a_jour')}
    resume.update(sans_adresse=sorted(r['owner'] for r in resultats if r['etat'] == 'sans_adresse'),
                  erreurs=[{'owner': r['owner'], 'erreur': r['erreur']} for r in resultats if r['erreur']],
                  total=len(comptes), at=desk.now())
    desk.setting(ETAT_RECONCILIATION, resume)
    desk.audit('openwebui56113_reconciliation', {k: v for k, v in resume.items() if k != 'at'})
    return {'resultats': resultats, 'resume': resume}


def job(desk, args):
    """Travail ``openwebui_comptes56113`` : ``{'compte'[, 'essai']}`` ou ``{'tous': True}``. Une panne d'Open WebUI replanifie le même travail
    (essais espacés) ; le résultat ne contient aucun secret."""
    args = args or {}
    if args.get('tous'):
        try:
            return {'resume': reconcilier(desk)['resume']}
        except Stop as ex:
            return {'erreur': str(ex).split(':')[0]}
    owner = str(args.get('compte') or '')
    try:
        r = synchroniser_un(desk, owner)
    except Stop as ex:
        return {'owner': owner, 'etat': 'erreur', 'erreur': str(ex).split(':')[0]}
    if r['etat'] == 'en_attente':
        r['nouvel_essai'] = planifier_essai(desk, owner, int(args.get('essai') or 0) + 1)
    return r


def planifier_essai(desk, owner, essai):
    if essai > len(DELAIS_ESSAI):
        return ''
    from datetime import datetime, timedelta, timezone
    quand = (datetime.now(timezone.utc) + timedelta(seconds=DELAIS_ESSAI[essai - 1])).isoformat()
    try:
        jid = desk.enqueue(TRAVAIL, {'compte': owner, 'essai': essai}, origin='user')
        desk.db.execute("UPDATE jobs SET not_before=? WHERE id=? AND status='pending'", (quand, jid))
        desk.db.commit()
    except Stop:
        return ''
    return quand


def compte_pour_conversation(desk, owner, base):
    """Ouverture de la conversation d'un dossier sans clé d'API (``conversations56112.compte_automatique``) : compte Open WebUI de la personne
    créé à son adresse s'il n'existe pas. Rend ``{cle, identifiant[, mot_de_passe]}`` (mot de passe initial à montrer UNE fois, absent quand
    le mot de passe d'AxiorHub vient d'être recopié), ``{existe: True}`` ou ``None``."""
    from .conversations56112 import cle_admin
    from .openwebui_reglage56112 import ErreurOpenWebUI
    admin = cle_admin(desk)
    if not admin:
        return None
    comptes = comptes_axiorhub(desk)
    compte = comptes.get(owner)
    if not compte:   # membre sans compte local (Nextcloud, ExApp) : aucun compte créé, il ne serait jamais suivi (départ, désactivation)
        return None
    courriel, nom, role = str(compte['email'] or ''), compte['name'], role_open_webui(compte['role'], compte['actif'])
    if not COURRIEL.fullmatch(courriel) or role == 'pending' or len(titulaires(comptes, courriel)) != 1:
        return None
    c = _client(base, admin)
    o = _origine(base)
    ensure_schema(desk)
    with _VERROU:
        try:
            u = _trouver(c, _ligne(desk, o, owner), courriel)
            if u is not None:   # jamais relié automatiquement : un administrateur le relie (carte des Paramètres) ou la personne saisit sa clé
                return {'existe': True}
            recopie, marque = _lire_depot(desk, owner)
            if recopie and _sans_recopie(desk, compte):
                _effacer_mdp(desk, owner)
                recopie, marque = '', None
            mot = recopie or secrets.token_urlsafe(12)
            ident, _ = _creer(desk, c, owner, courriel, nom, role, mot)
        except ErreurOpenWebUI:
            return None
        if recopie:
            _effacer_mdp_si(desk, owner, marque)
            _effacer_initial(desk, owner)
        _enregistrer(desk, o, owner, owui_user_id=ident, email=courriel, role_axh=(compte or {}).get('role', ''), role_owui=role, etat='synchronise',
                     synced_at=desk.now(), erreur='', essais=0, provenance='cree', candidat='')
    desk.audit('openwebui56112_compte_cree', {'owner': owner})
    from .conversations56112 import cle_api
    cle = cle_api(desk, owner)
    if not cle:
        return None
    out = {'cle': cle, 'identifiant': courriel}
    if not recopie:
        out['mot_de_passe'] = mot
    return out


# ------------------------------------------------------------------------------------------------ carte des Paramètres
def carte_html(desk):
    """Carte « Comptes Open WebUI » (Paramètres › Open WebUI, administrateur) : état de chaque compte et « Synchroniser les comptes »."""
    base, admin = _relie(desk)
    if not base or not admin:
        return ''
    comptes = comptes_axiorhub(desk)
    lignes = {r['owner']: r for r in correspondances(desk) if r['origin'] == _origine(base)}
    corps = ''
    for owner in sorted(comptes):
        cpt, r = comptes[owner], lignes.get(owner) or {}
        etat = LIBELLES_ETAT.get(r.get('etat') or 'a_creer', r.get('etat') or '')
        action = ''
        if r.get('etat') in ('compte_existant', 'confirmation_requise'):
            route, bouton = (('comptes/relier', 'Relier ce compte existant') if r['etat'] == 'compte_existant' else ('comptes/appliquer', 'Appliquer'))
            action = ('<form class="m5-form" data-api="' + PREFIXE + route + '" data-reload><input type="hidden" name="cle" value="' +
                      e(secrets.token_urlsafe(18), quote=True) + '"><input type="hidden" name="compte" value="' + e(owner, quote=True) + '">'
                      '<button class="ax-btn ghost" type="submit">' + e(bouton) + '</button></form>')
        corps += ('<tr><td>' + e(owner) + '</td><td>' + e(cpt['email'] or '—') + '</td><td><code>' + e(cpt['role']) + '</code> → <code>' +
                  e(role_open_webui(cpt['role'], cpt['actif'])) + '</code></td><td><span>' + e(etat) + '</span>' +
                  ((' <code>' + e(r['erreur']) + '</code>') if r.get('erreur') else '') + action +
                  '</td><td>' + e(str(r.get('synced_at') or '')[:16].replace('T', ' ')) + '</td></tr>')
    if not corps:
        corps = '<tr><td colspan="5">Aucun compte local à synchroniser.</td></tr>'
    resume = desk.settings(ETAT_RECONCILIATION, {}) or {}
    quand = str(resume.get('at') or '')[:16].replace('T', ' ')
    return ('<div class="cv113-comptes"><h4>Comptes Open WebUI</h4><p class="cv112-aide">Chaque compte d’AxiorHub a son compte Open WebUI à la même '
            'adresse : administrateur → administrateur, autres rôles → utilisateur, compte désactivé → en attente (rien n’est supprimé). '
            'Le mot de passe d’AxiorHub est recopié quand il est saisi (création, changement, mot de passe provisoire), sauf pour les '
            'administrateurs si le réglage ci-dessous n’est pas coché.</p>'
            '<table><thead><tr><th>Compte</th><th>Adresse</th><th>Rôle</th><th>État</th><th>Synchronisé le (UTC)</th></tr></thead><tbody>' + corps +
            '</tbody></table>' + (('<p class="cv112-aide"><span>Dernière synchronisation complète (UTC) :</span> <time>' + e(quand) + '</time></p>') if quand else '') +
            '<form class="m5-form" data-api="' + PREFIXE + 'comptes/synchroniser" data-reload>'
            '<input type="hidden" name="cle" value="' + e(secrets.token_urlsafe(18), quote=True) + '">'
            '<button class="ax-btn ghost" type="submit">Synchroniser les comptes</button></form>' + _carte_mot_de_passe(desk, _spectateur()) + '</div>')


def _spectateur():
    try:
        from .i18n5631 import _ctx
        return getattr(_ctx, 'owner', '') or ''
    except Exception:   # noqa: BLE001
        return ''


# ------------------------------------------------------------------------------------------------ une commande = un effet
def une_fois(desk, compte, cle, nature, parametres, fn):
    """Clé d'idempotence (mécanisme commun ``discussions56109.executer``) : même clé et mêmes paramètres après un succès → même reçu, rien
    n'est refait ; autre usage de la clé → 409. Une commande ÉCHOUÉE n'a rien changé : son reçu d'échec est retiré, le même formulaire peut
    être renvoyé tel quel (Open WebUI revenu, écart confirmé)."""
    from .discussions56109 import executer
    try:
        return executer(desk, compte, cle, nature, parametres, fn)
    except Stop as ex:
        if str(ex).split(':')[0] not in ('cle_reutilisee', 'operation_en_cours', 'cle_requise'):
            from . import fils134
            fils134.fils(desk).execute("DELETE FROM assistant_ops109 WHERE acteur=? AND cle=? AND etat='echec'", (compte, str(cle or '')))
            fils134.valider(desk)
        raise


# ------------------------------------------------------------------------------------------------ routes /api440/m56113/openwebui/*
ROUTES = {'comptes/synchroniser': 'POST', 'comptes/relier': 'POST', 'comptes/appliquer': 'POST', 'comptes/nouveau-mot-de-passe': 'POST',
          'comptes/mot-de-passe-administrateurs': 'POST'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):] if reste.startswith(PREFIXE) else ''
    if reste.startswith('parametres'):
        from .openwebui_parametres56113 import allowed as allowed_parametres
        return allowed_parametres(role, method, reste)
    if reste.startswith('liens/'):
        from .openwebui_liens56113 import allowed as allowed_liens
        return allowed_liens(role, method, reste)
    if reste.startswith('miroir/'):
        from .openwebui_miroir56113 import allowed as allowed_miroir
        return allowed_miroir(role, method, reste)
    if reste.startswith('maj/'):
        from .openwebui_maj56113 import allowed as allowed_maj
        return allowed_maj(role, method, reste)
    return role == 'administrateur' and ROUTES.get(reste) == method


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    if reste.startswith('parametres'):
        from . import openwebui_parametres56113 as P
        return P.api(env, desk, auth, prefix, reste, args, method, (owner, role))
    if reste.startswith('liens/'):
        from . import openwebui_liens56113 as L
        return L.api(env, desk, auth, reste, method, (owner, role))
    if reste.startswith('miroir/'):
        from . import openwebui_miroir56113 as M
        return M.api(env, desk, auth, reste, method, (owner, role))
    if reste.startswith('maj/'):
        from . import openwebui_maj56113 as MAJ
        return MAJ.api(env, desk, auth, reste, method, (owner, role))
    if ROUTES.get(reste) != method:
        return _json({'error': 'introuvable', 'message': MESSAGES['introuvable']}, STATUTS['introuvable'])
    if role != 'administrateur':
        return _json({'error': 'role_insuffisant', 'message': MESSAGES['role_insuffisant']}, STATUTS['role_insuffisant'])
    try:
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth) or {}
        if reste == 'comptes/nouveau-mot-de-passe':   # la personne elle-même, pour son propre compte (jamais celui d'un autre)
            return _json(une_fois(desk, owner, data.get('cle'), 'openwebui56113_nouveau_mdp', {}, lambda: nouveau_mot_de_passe(desk, owner)))
        if reste == 'comptes/mot-de-passe-administrateurs':
            return _json(regler_mot_de_passe_administrateurs(desk, (owner, role), data))
        if reste in ('comptes/relier', 'comptes/appliquer'):
            cible = str(data.get('compte') or '')[:200]

            def agir():
                r = relier(desk, cible) if reste == 'comptes/relier' else synchroniser_un(desk, cible, autoriser_admin=True)
                if r.get('erreur') in PANNES:
                    raise Stop('openwebui_injoignable')
                if r.get('etat') in ('hors_annuaire', 'non_relie'):
                    raise Stop('introuvable')
                desk.audit('openwebui56113_compte_action_admin', {'owner': cible, 'action': reste.split('/')[1], 'par': owner})
                return {'resultat': r, 'message': 'Compte Open WebUI relié et aligné.' if reste == 'comptes/relier' else 'Compte Open WebUI aligné.'}
            return _json(une_fois(desk, owner, data.get('cle'), 'openwebui56113_' + reste.replace('/', '_'), {'compte': cible}, agir))

        def faire():
            out = reconcilier(desk)['resume']
            pannes = [x for x in out['erreurs'] if x['erreur'] in PANNES]
            if pannes:
                raise Stop('openwebui_injoignable')
            texte = 'Comptes synchronisés : %d créé(s), %d modifié(s), %d déjà à jour' % (out['cree'], out['modifie'], out['a_jour'])
            if out['sans_adresse']:   # segments séparés par « · » : traduits un à un (ecrans5632), les adresses restent telles quelles
                texte += ' · Sans adresse électronique : ' + ', '.join(out['sans_adresse'])
            if out['erreurs']:
                texte += ' · Refusés par Open WebUI : ' + ', '.join('%s (%s)' % (x['owner'], x['erreur']) for x in out['erreurs'])
            return {'resume': out, 'message': texte}
        return _json(une_fois(desk, owner, data.get('cle'), 'openwebui56113_comptes', {}, faire))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': MESSAGES.get(code, code.replace('_', ' '))}, STATUTS.get(code, '400 Bad Request'))

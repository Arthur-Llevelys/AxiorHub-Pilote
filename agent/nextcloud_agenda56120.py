"""5.6.120 (lot N) : agenda Nextcloud sans adresse à saisir — connexion par le navigateur (« Login Flow v2 »), mot de passe d'application
révocable rangé au coffre, découverte CalDAV des agendas.

API de Nextcloud vérifiée le 2026-12-08 sur la documentation officielle (Nextcloud 36 Developer Manual, « Login Flow »,
https://docs.nextcloud.com/server/latest/developer_manual/client_apis/LoginFlow/index.html) :

- ``POST <serveur>/index.php/login/v2`` (anonyme) → ``{"poll": {"token", "endpoint"}, "login"}`` ; la page ``login`` s'ouvre dans le
  navigateur de la personne (connexion et double authentification faites chez Nextcloud, jamais par AxiorHub) ;
- ``POST <endpoint>`` avec ``token=…`` : 404 tant que l'accès n'est pas accordé, puis UNE SEULE FOIS 200
  ``{"server", "loginName", "appPassword"}`` ; jeton valable 20 minutes ;
- ``loginName`` peut différer de l'identifiant (adresse électronique par exemple) : l'identifiant réel, qui forme les adresses WebDAV et
  CalDAV, est lu par ``GET <serveur>/ocs/v2.php/cloud/user`` (en-tête ``OCS-APIRequest: true``) ;
- révocation : ``DELETE <serveur>/ocs/v2.php/core/apppassword`` avec le mot de passe d'application (en-tête ``OCS-APIRequest: true``).

Déroulé dans AxiorHub (Paramètres › Connexions › Agenda Nextcloud) :

1. **Adresse** saisie, ou devinée d'après le domaine de l'adresse électronique de la personne (``cloud.<domaine>``, ``nextcloud.<domaine>``,
   ``<domaine>`` puis ``/.well-known/caldav``) ; un candidat n'est retenu que si ``status.php`` répond comme un Nextcloud installé ;
   rien n'est deviné pour un fournisseur de messagerie grand public (gmail.com, outlook.fr…) ni pour avocat.fr ;
2. **Connexion** : la page de Nextcloud s'ouvre ; AxiorHub interroge le point de sondage au plus toutes les deux secondes ; le jeton de
   sondage est rangé au coffre (jamais en base, jamais au journal) et retiré dès qu'il a servi ;
3. **Mot de passe d'application** reçu : rangé au coffre (``vault/nextcloud56120/<compte>``), jamais renvoyé au navigateur ;
4. **Découverte CalDAV** (RFC 6764 et 4791) : ``/.well-known/caldav`` (une redirection suivie, même origine seulement, sinon
   ``/remote.php/dav/``) → ``current-user-principal`` → ``calendar-home-set`` → agendas (nom, composants, droit d'écriture) ;
5. **Choix** des agendas : chaque agenda coché devient une cible « caldav » de la personne (``calendar568.save_target`` : adresse
   vérifiée, secret au coffre), lue et alimentée comme les autres (``calendriers5697``) ; la configuration du cabinet n'est pas modifiée ;
6. **Déconnecter** (demande expresse) : mot de passe d'application révoqué chez Nextcloud, cibles désactivées (jamais supprimées).

Application intégrée à Nextcloud (ExApp, ``nextcloud.auth = app_api``) : rien à saisir ; les agendas du compte de service se découvrent
directement ; l'administrateur coche ceux qu'AxiorHub lit (``calendar.urls``, par l'enregistrement commun des réglages).

Sorties réseau : vers le seul Nextcloud de la personne, après ``data_policy5689.exiger`` (outil ``connexion_compte``, destination
« serveur du cabinet ») ; aucune donnée de dossier. ``TRANSPORT`` (tests) remplace le réseau : appelable (méthode, url, en-têtes, corps)
→ (statut, en-têtes, octets).
"""
import base64
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
from urllib.parse import quote, unquote, urlencode, urljoin, urlsplit
import uuid
from xml.etree import ElementTree

from .common import Stop

TRANSPORT = None
HORLOGE = time.time
DUREE_FLUX = 20 * 60                  # secondes : validité du jeton de sondage (documentation de Nextcloud)
SONDAGE_MIN = 2.0                     # secondes entre deux sondages d'un même flux
LIMITE = 2_000_000
AGENT = 'AxiorHub Pilote (agenda)'    # nom donné au mot de passe d'application dans Nextcloud (Paramètres › Sécurité › Appareils)
D, C, CS = '{DAV:}', '{urn:ietf:params:xml:ns:caldav}', '{http://calendarserver.org/ns/}'
# domaines de messagerie partagés : jamais de Nextcloud « deviné » chez eux
GRAND_PUBLIC = frozenset(('gmail.com', 'googlemail.com', 'outlook.com', 'outlook.fr', 'hotmail.com', 'hotmail.fr', 'live.com', 'live.fr',
                          'msn.com', 'yahoo.com', 'yahoo.fr', 'icloud.com', 'me.com', 'orange.fr', 'wanadoo.fr', 'free.fr', 'sfr.fr',
                          'laposte.net', 'gmx.fr', 'gmx.com', 'gmx.de', 'avocat.fr', 'proton.me', 'protonmail.com'))
SCHEMA = '''
CREATE TABLE IF NOT EXISTS nextcloud56120_flux(id TEXT PRIMARY KEY, owner TEXT NOT NULL, base TEXT NOT NULL, endpoint TEXT NOT NULL,
  expire REAL NOT NULL, dernier REAL NOT NULL DEFAULT 0, etat TEXT NOT NULL, compte TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, maj TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS nextcloud56120_comptes(id TEXT PRIMARY KEY, owner TEXT NOT NULL, base TEXT NOT NULL, utilisateur TEXT NOT NULL,
  agendas TEXT NOT NULL DEFAULT '[]', cibles TEXT NOT NULL DEFAULT '[]', etat TEXT NOT NULL, cree TEXT NOT NULL, maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS nextcloud56120_comptes_owner ON nextcloud56120_comptes(owner, etat);
'''
ETATS = {'actif': 'Connecté', 'revoque': 'Déconnecté (mot de passe d’application révoqué)', 'revocation_incertaine': 'Déconnecté ici ; révocation chez Nextcloud à vérifier'}
MESSAGES = {
    'nextcloud56120_adresse_invalide': 'Adresse du Nextcloud non reconnue : indiquez-la sous la forme https://cloud.exemple.fr (sans identifiant ni mot de passe).',
    'nextcloud56120_introuvable': 'Aucun Nextcloud trouvé à cette adresse ni d’après votre domaine. Indiquez l’adresse exacte de votre Nextcloud '
                                  '(celle que vous ouvrez dans le navigateur).',
    'nextcloud56120_domaine_grand_public': 'Ce domaine est celui d’un fournisseur de messagerie : AxiorHub ne peut pas deviner votre Nextcloud. '
                                           'Indiquez son adresse exacte.',
    'nextcloud56120_https_obligatoire': 'Le Nextcloud doit être joint en HTTPS : le mot de passe d’application ne circule jamais en clair.',
    'nextcloud56120_reponse_invalide': 'Réponse inattendue du Nextcloud : la connexion par le navigateur (Login Flow v2) n’est peut-être pas disponible '
                                       'sur ce serveur. Demandez à votre administrateur Nextcloud.',
    'nextcloud56120_origine_differente': 'Le Nextcloud a désigné une autre adresse que la sienne : connexion refusée par prudence.',
    'nextcloud56120_flux_inconnu': 'Connexion non reconnue ou déjà terminée : recommencez.',
    'nextcloud56120_flux_expire': 'La connexion a expiré (20 minutes) : recommencez.',
    'nextcloud56120_identite_illisible': 'Nextcloud n’a pas indiqué l’identifiant du compte : connexion non enregistrée.',
    'nextcloud56120_caldav_absent': 'Aucun agenda trouvé : l’application Agenda (CalDAV) n’est peut-être pas activée sur ce Nextcloud.',
    'nextcloud56120_compte_absent': 'Compte Nextcloud non relié.',
    'nextcloud56120_agenda_inconnu': 'Agenda non proposé par ce compte : rechargez la liste.',
    'nextcloud56120_aucun_agenda': 'Cochez au moins un agenda.',
    'nextcloud56120_exapp_seulement': 'Réservé à l’application intégrée à Nextcloud.',
    'nextcloud56120_injoignable': 'Nextcloud injoignable pour le moment : vérifiez l’adresse ou réessayez plus tard.',
    'nextcloud56120_refuse': 'Le Nextcloud a refusé l’accès (mot de passe d’application retiré ?) : reconnectez le compte.',
}

_JETON = re.compile(r'^[A-Za-z0-9]{16,256}$')


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def message(code):
    return MESSAGES.get(code, '')


# ------------------------------------------------------------------------------------------------ adresses
def normaliser_base(texte):
    """``https://hôte[:port][/chemin]`` sans barre finale ; chemins connus de Nextcloud retirés (``/index.php``, ``/remote.php/…``,
    ``/apps/…``, ``/login``). Refus : autre schéma, identifiant dans l'adresse, paramètres, fragment, ``..``."""
    valeur = str(texte or '').strip()
    if not valeur or len(valeur) > 300 or any(ord(c) < 33 for c in valeur):
        raise Stop('nextcloud56120_adresse_invalide')
    if '://' not in valeur:
        valeur = 'https://' + valeur
    p = urlsplit(valeur)
    try:
        p.port
    except ValueError:
        raise Stop('nextcloud56120_adresse_invalide') from None
    if p.scheme == 'http':
        raise Stop('nextcloud56120_https_obligatoire')
    if p.scheme != 'https' or not p.hostname or p.username or p.password or p.query or p.fragment or '..' in p.path.split('/'):
        raise Stop('nextcloud56120_adresse_invalide')
    if not re.fullmatch(r'[a-z0-9.-]{1,253}|[0-9a-f:]{2,39}', p.hostname.lower()):
        raise Stop('nextcloud56120_adresse_invalide')
    chemin = re.split(r'/(?:index\.php|remote\.php|apps|login|ocs|status\.php)(?:/|$)', p.path, maxsplit=1)[0].rstrip('/')
    return 'https://%s%s' % (p.netloc.lower(), chemin)


def _origine(url):
    p = urlsplit(url)
    return '%s://%s' % (p.scheme, p.netloc.lower())


def domaine_de(texte):
    t = str(texte or '').strip().lower()
    t = t.rsplit('@', 1)[-1] if '@' in t else t
    if not re.fullmatch(r'(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,24}', t):
        return ''
    return t


def candidats(texte):
    """Adresses à essayer, dans l'ordre. Une adresse (avec ``://``, un chemin ou un port) est prise telle quelle ; une adresse électronique
    ou un domaine donnent ``cloud.``, ``nextcloud.`` puis le domaine lui-même (et ``/.well-known/caldav``)."""
    t = str(texte or '').strip()
    if '://' in t or ('@' not in t and ('/' in t or ':' in t)):
        return [normaliser_base(t)], 'saisie'
    d = domaine_de(t)
    if not d:
        raise Stop('nextcloud56120_adresse_invalide')
    if d in GRAND_PUBLIC:
        raise Stop('nextcloud56120_domaine_grand_public')
    if '@' not in t and (d.startswith('cloud.') or d.startswith('nextcloud.')):
        return ['https://' + d], 'saisie'
    return ['https://cloud.' + d, 'https://nextcloud.' + d, 'https://' + d], 'devinee'


# ------------------------------------------------------------------------------------------------ transport
def _exiger(desk):
    from . import data_policy5689 as dp
    dp.exiger(getattr(desk, 'c', None) or {}, 'connexion_compte', 'serveur_cabinet', finalite='connexion_compte', local=True)


def _reel(methode, url, entetes, corps):
    """Réseau réel : client commun (aucun mandataire, TLS vérifié, barrière des sorties), redirections NON suivies mais rendues avec leur
    ``Location`` (découverte CalDAV)."""
    import urllib.error
    import urllib.request
    from . import common
    h = common.HTTP(_origine(url), timeout=20)
    common.release_before_network(urlsplit(url).netloc)
    if common.EGRESS_GUARD is not None:
        common.EGRESS_GUARD(h, methode, url, corps)
    req = urllib.request.Request(url, data=corps, method=methode, headers={**h.headers, **(entetes or {})})
    try:
        with h.opener.open(req, timeout=h.timeout) as r:
            brut = r.read(LIMITE + 1)
            return r.status, {k: v for k, v in r.headers.items()}, brut[:LIMITE]
    except urllib.error.HTTPError as e:
        try:
            brut = e.read(LIMITE)
        except OSError:
            brut = b''
        return e.code, {k: v for k, v in (e.headers or {}).items()}, brut
    except (urllib.error.URLError, OSError, TimeoutError):
        raise Stop('nextcloud56120_injoignable') from None


def _requete(desk, methode, url, entetes=None, corps=None, compte=None):
    p = urlsplit(url)
    if p.scheme != 'https' or p.username or p.password or p.fragment:
        raise Stop('nextcloud56120_https_obligatoire')
    _exiger(desk)
    head = {'User-Agent': AGENT, 'Accept-Language': 'fr', **(entetes or {})}
    if compte:
        head['Authorization'] = 'Basic ' + base64.b64encode(('%s:%s' % compte).encode('utf-8')).decode('ascii')
    if TRANSPORT is not None:
        return TRANSPORT(methode, url, dict(head), corps)
    return _reel(methode, url, head, corps)


def _json(brut):
    try:
        out = json.loads(brut or b'{}')
    except (ValueError, UnicodeError):
        raise Stop('nextcloud56120_reponse_invalide') from None
    if not isinstance(out, dict):
        raise Stop('nextcloud56120_reponse_invalide')
    return out


def est_nextcloud(desk, base):
    """Vrai si ``<base>/status.php`` répond comme un Nextcloud installé (aucune authentification, aucune donnée envoyée)."""
    try:
        statut, _e, brut = _requete(desk, 'GET', base + '/status.php', {'Accept': 'application/json'})
    except Stop as ex:
        if str(ex) in ('nextcloud56120_injoignable',):
            return None
        raise
    if statut != 200:
        return None
    try:
        out = _json(brut)
    except Stop:
        return None
    if out.get('installed') is True and ('nextcloud' in str(out.get('productname') or '').lower() or out.get('versionstring')):
        return {'version': str(out.get('versionstring') or out.get('version') or '')[:40], 'maintenance': bool(out.get('maintenance'))}
    return None


def _well_known(desk, origine):
    """``/.well-known/caldav`` → base du Nextcloud (même origine seulement), ou ''."""
    try:
        statut, entetes, _b = _requete(desk, 'GET', origine + '/.well-known/caldav')
    except Stop:
        return ''
    if statut not in (301, 302, 303, 307, 308):
        return ''
    loc = {k.lower(): v for k, v in (entetes or {}).items()}.get('location', '')
    cible = urljoin(origine + '/', loc)
    if _origine(cible) != origine:
        return ''
    chemin = urlsplit(cible).path
    m = re.match(r'(.*?)/remote\.php/(?:dav|caldav)', chemin)
    return origine + (m.group(1).rstrip('/') if m else '') if m else ''


def chercher(desk, texte):
    """Rend ``{'base', 'version', 'provenance'}`` du premier Nextcloud trouvé (au plus quatre essais)."""
    liste, provenance = candidats(texte)
    for base in liste:
        info = est_nextcloud(desk, base)
        if info:
            return {'base': base, 'version': info['version'], 'provenance': provenance}
    if provenance == 'devinee':
        origine = liste[-1]
        base = _well_known(desk, origine)
        if base:
            info = est_nextcloud(desk, base)
            if info:
                return {'base': base, 'version': info['version'], 'provenance': 'well-known'}
    raise Stop('nextcloud56120_introuvable')


# ------------------------------------------------------------------------------------------------ coffre
def _dossier(desk, ident):
    return Path(desk.c['state_dir']) / 'vault' / 'nextcloud56120' / re.sub(r'[^A-Za-z0-9_-]', '', ident)


def _ranger(desk, ident, nom, valeur):
    from .vault567 import write
    return write(_dossier(desk, ident) / (nom + '.secret'), valeur)


def _lire(desk, ident, nom):
    from .common import read_secret
    chemin = _dossier(desk, ident) / (nom + '.secret')
    if not chemin.is_file():
        return ''
    return read_secret(str(chemin))


def _retirer(desk, ident, nom):
    (_dossier(desk, ident) / (nom + '.secret')).unlink(missing_ok=True)


# ------------------------------------------------------------------------------------------------ Login Flow v2
def demarrer(desk, owner, base):
    """Ouvre un flux de connexion : rend ``{'flux', 'login', 'expire_secondes'}`` ; la page ``login`` est à ouvrir dans le navigateur."""
    ensure_schema(desk)
    base = normaliser_base(base)
    statut, _e, brut = _requete(desk, 'POST', base + '/index.php/login/v2', {'Accept': 'application/json'}, b'')
    if statut != 200:
        raise Stop('nextcloud56120_reponse_invalide')
    out = _json(brut)
    poll, login = out.get('poll') if isinstance(out.get('poll'), dict) else {}, str(out.get('login') or '')
    jeton, endpoint = str(poll.get('token') or ''), str(poll.get('endpoint') or '')
    if not _JETON.match(jeton) or not endpoint or not login:
        raise Stop('nextcloud56120_reponse_invalide')
    if _origine(endpoint) != _origine(base) or _origine(login) != _origine(base) or urlsplit(endpoint).scheme != 'https':
        raise Stop('nextcloud56120_origine_differente')
    ident = 'nf-' + uuid.uuid4().hex
    _ranger(desk, ident, 'sondage', jeton)
    t = HORLOGE()
    desk.db.execute('INSERT INTO nextcloud56120_flux(id, owner, base, endpoint, expire, etat, cree, maj) VALUES(?,?,?,?,?,?,?,?)',
                    (ident, str(owner), base, endpoint, t + DUREE_FLUX, 'attente', _iso(), _iso()))
    desk.db.commit()
    desk.audit('nextcloud56120_depart', {'owner': str(owner), 'serveur': _origine(base)})
    return {'flux': ident, 'login': login, 'expire_secondes': DUREE_FLUX}


def _flux(desk, owner, flux_id):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM nextcloud56120_flux WHERE id=? AND owner=?', (str(flux_id or ''), str(owner))).fetchone()
    if not row:
        raise Stop('nextcloud56120_flux_inconnu')
    return dict(row)


def _clore_flux(desk, flux_id, etat, compte=''):
    desk.db.execute('UPDATE nextcloud56120_flux SET etat=?, compte=?, maj=? WHERE id=?', (etat, compte, _iso(), flux_id))
    desk.db.commit()
    _retirer(desk, flux_id, 'sondage')        # jeton à usage unique : il ne sert plus


def sonder(desk, owner, flux_id):
    """Un sondage : ``{'etat': 'attente'}`` tant que Nextcloud n'a pas accordé l'accès ; puis le compte relié et ses agendas."""
    f = _flux(desk, owner, flux_id)
    if f['etat'] == 'termine' and f['compte']:
        return {'etat': 'termine', **vue_compte(desk, owner, f['compte'])}
    if f['etat'] != 'attente':
        raise Stop('nextcloud56120_flux_inconnu')
    t = HORLOGE()
    if f['expire'] < t:
        _clore_flux(desk, f['id'], 'expire')
        raise Stop('nextcloud56120_flux_expire')
    if t - f['dernier'] < SONDAGE_MIN:
        return {'etat': 'attente', 'intervalle': SONDAGE_MIN}
    desk.db.execute('UPDATE nextcloud56120_flux SET dernier=? WHERE id=?', (t, f['id']))
    desk.db.commit()
    jeton = _lire(desk, f['id'], 'sondage')
    if not jeton:
        raise Stop('nextcloud56120_flux_inconnu')
    statut, _e, brut = _requete(desk, 'POST', f['endpoint'], {'Content-Type': 'application/x-www-form-urlencoded', 'Accept': 'application/json'},
                                urlencode({'token': jeton}).encode('ascii'))
    if statut == 404:
        return {'etat': 'attente', 'intervalle': SONDAGE_MIN}
    if statut != 200:
        raise Stop('nextcloud56120_reponse_invalide')
    out = _json(brut)
    serveur, nom, mdp = str(out.get('server') or ''), str(out.get('loginName') or ''), str(out.get('appPassword') or '')
    if not nom or not mdp or len(mdp) > 400 or len(nom) > 200:
        _clore_flux(desk, f['id'], 'echec')
        raise Stop('nextcloud56120_reponse_invalide')
    if serveur and _origine(normaliser_base(serveur)) != _origine(f['base']):
        _clore_flux(desk, f['id'], 'echec')
        raise Stop('nextcloud56120_origine_differente')
    ident = 'nc-' + uuid.uuid4().hex
    _ranger(desk, ident, 'application', mdp)          # rangé AVANT toute autre requête : la réponse ne se redonne pas
    _ranger(desk, ident, 'connexion', nom)            # nom de connexion : c'est lui qui s'authentifie avec ce mot de passe d'application
    desk.db.execute('INSERT INTO nextcloud56120_comptes(id, owner, base, utilisateur, etat, cree, maj) VALUES(?,?,?,?,?,?,?)',
                    (ident, str(owner), f['base'], nom, 'actif', _iso(), _iso()))
    _clore_flux(desk, f['id'], 'termine', ident)
    desk.audit('nextcloud56120_connecte', {'owner': str(owner), 'serveur': _origine(f['base'])})
    rafraichir(desk, owner, ident)                    # identifiant réel et agendas ; un échec laisse le compte relié (« Relire les agendas »)
    return {'etat': 'termine', **vue_compte(desk, owner, ident)}


def _identifiant(desk, base, compte):
    statut, _e, brut = _requete(desk, 'GET', base + '/ocs/v2.php/cloud/user?format=json', {'OCS-APIRequest': 'true', 'Accept': 'application/json'},
                                compte=compte)
    if statut in (401, 403):
        raise Stop('nextcloud56120_refuse')
    if statut != 200:
        raise Stop('nextcloud56120_identite_illisible')
    ocs = _json(brut).get('ocs')
    data = ocs.get('data') if isinstance(ocs, dict) else None
    uid = str(data.get('id') or '') if isinstance(data, dict) else ''
    if not uid or len(uid) > 200 or any(ord(c) < 32 for c in uid) or '/' in uid:
        raise Stop('nextcloud56120_identite_illisible')
    return uid


# ------------------------------------------------------------------------------------------------ découverte CalDAV
def _propfind(desk, url, corps, compte, profondeur='0'):
    statut, entetes, brut = _requete(desk, 'PROPFIND', url, {'Depth': profondeur, 'Content-Type': 'application/xml; charset=utf-8'},
                                     corps.encode('utf-8'), compte=compte)
    return statut, entetes, brut


def _xml(brut):
    from .common import xml_bytes
    try:
        return xml_bytes(brut)
    except Stop:
        raise Stop('nextcloud56120_caldav_absent') from None


def _href_prop(root, chemin):
    for r in root.iter(D + 'response'):
        for ps in r.findall(D + 'propstat'):
            if ' 200 ' not in ps.findtext(D + 'status', ''):
                continue
            h = ps.find('.//' + chemin + '/' + D + 'href')
            if h is not None and (h.text or '').strip():
                return h.text.strip()
    return ''


def _meme_origine(base, href):
    url = urljoin(base + '/', href)
    if _origine(url) != _origine(base) or urlsplit(url).query or urlsplit(url).fragment or '..' in unquote(urlsplit(url).path).split('/'):
        raise Stop('nextcloud56120_origine_differente')
    return url


def decouvrir(desk, base, compte, uid=''):
    """Agendas du compte : ``[{'nom', 'url', 'composants', 'ecriture', 'couleur'}]`` (VEVENT seulement retenus pour l'écriture)."""
    corps = '<d:propfind xmlns:d="DAV:"><d:prop><d:current-user-principal/></d:prop></d:propfind>'
    racine = ''
    statut, entetes, brut = _propfind(desk, _origine(base) + '/.well-known/caldav', corps, compte)
    if statut in (301, 302, 303, 307, 308):
        loc = {k.lower(): v for k, v in (entetes or {}).items()}.get('location', '')
        racine = _meme_origine(base, loc)
        statut, entetes, brut = _propfind(desk, racine, corps, compte)
    if statut != 207:
        racine = base + '/remote.php/dav/'
        statut, entetes, brut = _propfind(desk, racine, corps, compte)
    if statut in (401, 403):
        raise Stop('nextcloud56120_refuse')
    if statut != 207:
        raise Stop('nextcloud56120_caldav_absent')
    principal = _href_prop(_xml(brut), D + 'current-user-principal')
    if not principal:
        raise Stop('nextcloud56120_caldav_absent')
    principal = _meme_origine(base, principal)
    statut, _e, brut = _propfind(desk, principal, '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav"><d:prop>'
                                 '<c:calendar-home-set/></d:prop></d:propfind>', compte)
    if statut != 207:
        raise Stop('nextcloud56120_caldav_absent')
    maison = _href_prop(_xml(brut), C + 'calendar-home-set')
    if not maison:
        raise Stop('nextcloud56120_caldav_absent')
    maison = _meme_origine(base, maison).rstrip('/') + '/'
    statut, _e, brut = _propfind(desk, maison, '<d:propfind xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" '
                                 'xmlns:a="http://apple.com/ns/ical/"><d:prop><d:displayname/><d:resourcetype/><c:supported-calendar-component-set/>'
                                 '<d:current-user-privilege-set/><a:calendar-color/></d:prop></d:propfind>', compte, '1')
    if statut != 207:
        raise Stop('nextcloud56120_caldav_absent')
    out = []
    for r in _xml(brut).iter(D + 'response'):
        href = (r.findtext(D + 'href') or '').strip()
        for ps in r.findall(D + 'propstat'):
            if ' 200 ' not in ps.findtext(D + 'status', ''):
                continue
            prop = ps.find(D + 'prop')
            if prop is None or prop.find('.//' + C + 'calendar') is None:
                continue
            url = _meme_origine(base, href).rstrip('/') + '/'
            if not url.startswith(maison) or url == maison:
                continue
            comps = sorted({x.get('name', '').upper() for x in prop.iter(C + 'comp')}) or ['VEVENT', 'VTODO']
            privs = {p.tag for priv in prop.iter(D + 'privilege') for p in priv}
            ecriture = bool(privs & {D + 'write', D + 'write-content', D + 'all'}) or not privs
            nom = (prop.findtext(D + 'displayname') or '').strip() or unquote(url.rstrip('/').rsplit('/', 1)[-1])
            couleur = (prop.findtext('{http://apple.com/ns/ical/}calendar-color') or '').strip()
            out.append({'nom': nom[:120], 'url': url, 'composants': comps, 'ecriture': ecriture,
                        'couleur': couleur if re.fullmatch(r'#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?', couleur) else ''})
    if not out:
        raise Stop('nextcloud56120_caldav_absent')
    return sorted(out, key=lambda x: (not x['ecriture'], x['nom'].lower()))


# ------------------------------------------------------------------------------------------------ comptes et choix des agendas
def _compte(desk, owner, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM nextcloud56120_comptes WHERE id=? AND owner=?', (str(ident or ''), str(owner))).fetchone()
    if not row:
        raise Stop('nextcloud56120_compte_absent')
    return dict(row)


def vue_compte(desk, owner, ident):
    r = _compte(desk, owner, ident)
    cibles = set(json.loads(r['cibles'] or '[]'))
    actives = {t['config'].get('url') for t in _cibles(desk, owner) if t['id'] in cibles and t['enabled']}
    agendas = [{**a, 'choisi': a['url'] in actives} for a in json.loads(r['agendas'] or '[]')]
    return {'compte': {'id': r['id'], 'serveur': r['base'], 'utilisateur': r['utilisateur'], 'etat': r['etat'],
                       'etat_libelle': ETATS.get(r['etat'], r['etat'])}, 'agendas': agendas}


def comptes(desk, owner):
    ensure_schema(desk)
    return [vue_compte(desk, owner, r['id']) for r in desk.db.execute(
        "SELECT id FROM nextcloud56120_comptes WHERE owner=? AND etat='actif' ORDER BY maj DESC", (str(owner),))]


def _cibles(desk, owner):
    from . import calendar568
    try:
        return calendar568.targets(desk, owner)
    except Exception:   # noqa: BLE001 — table absente : aucune cible
        return []


def rafraichir(desk, owner, ident):
    """Relit la liste des agendas (nouvel agenda créé dans Nextcloud, agenda partagé…)."""
    r = _compte(desk, owner, ident)
    if r['etat'] != 'actif':
        raise Stop('nextcloud56120_compte_absent')
    compte = (_lire(desk, r['id'], 'connexion'), _lire(desk, r['id'], 'application'))
    if not compte[1]:
        raise Stop('nextcloud56120_compte_absent')
    uid = _identifiant(desk, r['base'], compte)
    agendas = decouvrir(desk, r['base'], compte, uid)
    desk.db.execute('UPDATE nextcloud56120_comptes SET utilisateur=?, agendas=?, maj=? WHERE id=?', (uid, json.dumps(agendas, ensure_ascii=False), _iso(), r['id']))
    desk.db.commit()
    return vue_compte(desk, owner, r['id'])


def choisir(desk, owner, ident, urls):
    """Les agendas cochés deviennent des cibles « caldav » de la personne ; un agenda décoché est désactivé (jamais supprimé)."""
    from . import calendar568
    r = _compte(desk, owner, ident)
    if r['etat'] != 'actif':
        raise Stop('nextcloud56120_compte_absent')
    if not isinstance(urls, list) or len(urls) > 50:
        raise Stop('nextcloud56120_agenda_inconnu')
    connus = {a['url']: a for a in json.loads(r['agendas'] or '[]')}
    voulues = [str(u) for u in urls]
    if any(u not in connus for u in voulues):
        raise Stop('nextcloud56120_agenda_inconnu')
    if not voulues:
        raise Stop('nextcloud56120_aucun_agenda')
    nom, mdp = _lire(desk, r['id'], 'connexion'), _lire(desk, r['id'], 'application')
    if not mdp or not nom:
        raise Stop('nextcloud56120_compte_absent')
    deja = {t['config'].get('url'): t for t in _cibles(desk, owner) if t['provider'] == 'caldav' and t['id'] in set(json.loads(r['cibles'] or '[]'))}
    ids = set(json.loads(r['cibles'] or '[]'))
    for url, a in connus.items():
        if url in voulues:
            data = {'label': ('Nextcloud · ' + a['nom'])[:120], 'enabled': True}
            if url in deja:
                data['id'] = deja[url]['id']
            else:
                data.update(provider='caldav', url=url, base_url=_origine(r['base']), username=nom, password=mdp)
            ids.add(calendar568.save_target(desk, data, owner)['id'])
        elif url in deja and deja[url]['enabled']:
            calendar568.save_target(desk, {'id': deja[url]['id'], 'enabled': False}, owner)
    desk.db.execute('UPDATE nextcloud56120_comptes SET cibles=?, maj=? WHERE id=?', (json.dumps(sorted(ids)), _iso(), r['id']))
    desk.db.commit()
    desk.audit('nextcloud56120_agendas', {'owner': str(owner), 'choisis': len(voulues)})
    return vue_compte(desk, owner, r['id'])


def deconnecter(desk, owner, ident):
    """Demande expresse : révocation du mot de passe d'application chez Nextcloud, cibles désactivées, compte « déconnecté ». Un échec de
    révocation est dit (« à vérifier dans Nextcloud ») et n'empêche pas l'arrêt local."""
    from . import calendar568
    r = _compte(desk, owner, ident)
    for t in _cibles(desk, owner):
        if t['id'] in set(json.loads(r['cibles'] or '[]')) and t['enabled']:
            calendar568.save_target(desk, {'id': t['id'], 'enabled': False}, owner)
    etat = 'revoque'
    nom, mdp = _lire(desk, r['id'], 'connexion'), _lire(desk, r['id'], 'application')
    if mdp:
        try:
            statut, _e, _b = _requete(desk, 'DELETE', r['base'] + '/ocs/v2.php/core/apppassword', {'OCS-APIRequest': 'true'}, compte=(nom, mdp))
            etat = 'revoque' if statut in (200, 401, 403) else 'revocation_incertaine'
        except Stop:
            etat = 'revocation_incertaine'
    desk.db.execute('UPDATE nextcloud56120_comptes SET etat=?, maj=? WHERE id=?', (etat, _iso(), r['id']))
    desk.db.commit()
    desk.audit('nextcloud56120_deconnecte', {'owner': str(owner), 'etat': etat})
    return {'etat': etat, 'message': ETATS[etat]}


# ------------------------------------------------------------------------------------------------ application intégrée (ExApp)
def exapp(desk):
    return ((getattr(desk, 'c', None) or {}).get('nextcloud') or {}).get('auth') == 'app_api'


def agendas_exapp(desk):
    """ExApp : agendas du compte de service (aucune saisie), avec ceux que lit déjà AxiorHub."""
    if not exapp(desk):
        raise Stop('nextcloud56120_exapp_seulement')
    from .dav import DAV
    from . import calendar568
    _exiger(desk)
    lus = set()
    for u in (desk.c.get('calendar') or {}).get('urls') or []:
        try:
            lus.add(calendar568.nextcloud_url(desk, u))
        except Stop:
            continue
    try:
        liste = DAV(desk.c['nextcloud']).calendars()
    except Stop as ex:
        raise Stop('nextcloud56120_injoignable' if str(ex).startswith(('connexion_http', 'delai_http')) else 'nextcloud56120_caldav_absent') from None
    return [{'nom': x['name'] or x['url'].rstrip('/').rsplit('/', 1)[-1], 'url': x['url'], 'composants': x['components'], 'choisi': x['url'] in lus}
            for x in liste]


def choisir_exapp(desk, env, urls):
    """ExApp, administrateur : agendas lus par AxiorHub (``calendar.urls``) par l'enregistrement commun des réglages (révision, 409)."""
    connus = {a['url'] for a in agendas_exapp(desk)}
    voulues = [str(u) for u in (urls or [])]
    if not voulues:
        raise Stop('nextcloud56120_aucun_agenda')
    if any(u not in connus for u in voulues):
        raise Stop('nextcloud56120_agenda_inconnu')
    from .config567 import catalog, save
    out = save(desk, {'values': {'calendar.urls': voulues}, 'revision': int(catalog(desk, env)['revision'])}, env)
    desk.audit('nextcloud56120_agendas_exapp', {'choisis': len(voulues)})
    return {'revision': out.get('revision'), 'choisis': voulues}

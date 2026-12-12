"""5.6.120 (lot CX) : faux services pour les essais — faux Nextcloud (status.php, Login Flow v2, OCS, CalDAV), faux Google (point de jeton,
agenda), faux Microsoft (code d'appareil, point de jeton, Graph), fausse console (pages HTML et page simulée pour l'accompagnement).

Aucun réseau : chaque faux est un appelable (méthode, url, en-têtes, corps) → (statut, en-têtes, octets), branché sur le ``TRANSPORT`` du
module essayé. Données fictives (example.test) ; mots de passe, jetons et secrets fictifs, fabriqués à l'exécution."""
import base64
import json
import secrets
from urllib.parse import parse_qs, urlsplit

NC = 'https://cloud.example.test'
NOM = 'claire.durand@example.test'      # nom de connexion (≠ identifiant)
UID = 'cdurand'


def _json(valeur, statut=200, entetes=None):
    return statut, {'Content-Type': 'application/json', **(entetes or {})}, json.dumps(valeur).encode('utf-8')


def _multi(reponses):
    corps = ''.join(reponses)
    return (207, {'Content-Type': 'application/xml; charset=utf-8'},
            ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:c="urn:ietf:params:xml:ns:caldav" xmlns:a="http://apple.com/ns/ical/">%s'
             '</d:multistatus>' % corps).encode('utf-8'))


def _rep(href, prop):
    return '<d:response><d:href>%s</d:href><d:propstat><d:prop>%s</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>' % (href, prop)


class Injoignable(Exception):
    pass


class FauxNextcloud:
    """Un Nextcloud à ``base`` ; ``hotes_morts`` : hôtes qui ne répondent pas (comme une résolution de nom en échec)."""

    def __init__(self, base=NC, origine_poll=None, well_known=None):
        self.base = base.rstrip('/')
        p = urlsplit(self.base)
        self.origine = '%s://%s' % (p.scheme, p.netloc)
        self.jeton = secrets.token_hex(40)                       # jeton de sondage fictif
        self.mdp = 'app-' + secrets.token_hex(24)                # mot de passe d'application fictif
        self.accorde, self.remis, self.revoque = False, False, False
        self.origine_poll = origine_poll                         # attaque : point de sondage sur un autre hôte
        self.well_known = well_known                             # origine qui redirige /.well-known/caldav vers ce Nextcloud
        self.appels = []

    def accorder(self):
        self.accorde = True

    def _auth(self, entetes):
        h = {k.lower(): v for k, v in entetes.items()}.get('authorization', '')
        if not h.startswith('Basic ') or self.revoque:
            return False
        return base64.b64decode(h[6:]).decode() == '%s:%s' % (NOM, self.mdp)

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url))
        p = urlsplit(url)
        origine = '%s://%s' % (p.scheme, p.netloc)
        if self.well_known and origine == self.well_known and p.path == '/.well-known/caldav':
            return 301, {'Location': self.base + '/remote.php/dav/'}, b''
        if origine != self.origine:
            from agent.common import Stop
            raise Stop('nextcloud56120_injoignable')
        prefixe = urlsplit(self.base).path
        if prefixe and not p.path.startswith(prefixe + '/') and p.path != '/.well-known/caldav':
            return 404, {}, b''
        chemin = p.path[len(prefixe):]
        if methode == 'GET' and chemin == '/status.php':
            return _json({'installed': True, 'maintenance': False, 'versionstring': '31.0.0', 'productname': 'Nextcloud'})
        if methode == 'POST' and chemin == '/index.php/login/v2':
            poll = (self.origine_poll or self.base) + '/login/v2/poll'
            return _json({'poll': {'token': self.jeton, 'endpoint': poll}, 'login': self.base + '/login/v2/flow/' + secrets.token_hex(16)})
        if methode == 'POST' and chemin == '/login/v2/poll':
            f = {k: v[0] for k, v in parse_qs((corps or b'').decode()).items()}
            if f.get('token') != self.jeton or not self.accorde or self.remis:
                return 404, {}, b'{}'
            self.remis = True
            return _json({'server': self.base, 'loginName': NOM, 'appPassword': self.mdp})
        if p.path == '/.well-known/caldav' and methode in ('GET', 'PROPFIND'):
            return 301, {'Location': self.base + '/remote.php/dav/'}, b''
        if not self._auth(entetes):
            return 401, {}, b''
        if methode == 'GET' and chemin == '/ocs/v2.php/cloud/user':
            return _json({'ocs': {'meta': {'status': 'ok'}, 'data': {'id': UID, 'displayname': 'Claire DURAND'}}})
        if methode == 'DELETE' and chemin == '/ocs/v2.php/core/apppassword':
            self.revoque = True
            return _json({'ocs': {'meta': {'status': 'ok'}, 'data': []}})
        dav = urlsplit(self.base).path + '/remote.php/dav'
        if methode == 'PROPFIND' and p.path == dav + '/':
            return _multi([_rep(dav + '/', '<d:current-user-principal><d:href>%s/principals/users/%s/</d:href></d:current-user-principal>' % (dav, UID))])
        if methode == 'PROPFIND' and p.path == '%s/principals/users/%s/' % (dav, UID):
            return _multi([_rep(p.path, '<c:calendar-home-set><d:href>%s/calendars/%s/</d:href></c:calendar-home-set>' % (dav, UID))])
        maison = '%s/calendars/%s/' % (dav, UID)
        if methode == 'PROPFIND' and p.path == maison:
            ecrire = '<d:current-user-privilege-set><d:privilege><d:read/></d:privilege><d:privilege><d:write/></d:privilege></d:current-user-privilege-set>'
            lire = '<d:current-user-privilege-set><d:privilege><d:read/></d:privilege></d:current-user-privilege-set>'
            return _multi([
                _rep(maison, '<d:resourcetype><d:collection/></d:resourcetype>'),
                _rep(maison + 'personal/', '<d:displayname>Cabinet DURAND</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype>'
                     '<c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set>%s<a:calendar-color>#0082C9</a:calendar-color>' % ecrire),
                _rep(maison + 'contact_birthdays/', '<d:displayname>Anniversaires</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype>'
                     '<c:supported-calendar-component-set><c:comp name="VEVENT"/></c:supported-calendar-component-set>%s' % lire),
                _rep(maison + 'inbox/', '<d:resourcetype><d:collection/></d:resourcetype>')])
        return 404, {}, b''


# ------------------------------------------------------------------------------------------------ faux Google
class FauxGoogle:
    def __init__(self, client_id, secret):
        self.client_id, self.secret = client_id, secret
        self.codes, self.acces, self.api_desactivee, self.appels = {}, set(), False, []

    def consentir(self, url, compte='cabinet@example.test'):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        code = 'code-g-' + secrets.token_hex(8)
        self.codes[code] = {'redirect': q['redirect_uri'], 'scope': q['scope'], 'compte': compte}
        return {'state': q['state'], 'code': code}

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url))
        if url == 'https://oauth2.googleapis.com/token':
            f = {k: v[0] for k, v in parse_qs((corps or b'').decode()).items()}
            if f.get('client_id') != self.client_id or f.get('client_secret') != self.secret:
                return _json({'error': 'invalid_client', 'error_description': 'Unauthorized'}, 401)
            if f.get('grant_type') == 'authorization_code':
                d = self.codes.pop(f.get('code'), None)
                if not d:
                    return _json({'error': 'invalid_grant', 'error_description': 'Malformed auth code.'}, 400)
                if d['redirect'] != f.get('redirect_uri'):
                    return _json({'error': 'redirect_uri_mismatch'}, 400)
                acces = 'ya29.' + secrets.token_hex(12)
                self.acces.add(acces)
                return _json({'access_token': acces, 'refresh_token': '1//' + secrets.token_hex(12), 'expires_in': 3599, 'scope': d['scope'], 'token_type': 'Bearer'})
            if f.get('grant_type') == 'refresh_token':
                acces = 'ya29.' + secrets.token_hex(12)
                self.acces.add(acces)
                return _json({'access_token': acces, 'expires_in': 3599, 'token_type': 'Bearer'})
            return _json({'error': 'unsupported_grant_type'}, 400)
        h = {k.lower(): v for k, v in entetes.items()}.get('authorization', '')
        if h[7:] not in self.acces:
            return _json({'error': {'code': 401, 'status': 'UNAUTHENTICATED'}}, 401)
        if url.startswith('https://www.googleapis.com/calendar/v3/calendars/primary'):
            return _json({'id': 'cabinet@example.test', 'summary': 'Cabinet'})
        if url.startswith('https://www.googleapis.com/calendar/v3/users/me/calendarList'):
            if self.api_desactivee:
                return _json({'error': {'code': 403, 'status': 'PERMISSION_DENIED', 'message': 'Google Calendar API has not been used in project',
                                        'details': [{'@type': 'type.googleapis.com/google.rpc.ErrorInfo', 'reason': 'SERVICE_DISABLED'}]}}, 403)
            return _json({'items': [{'id': 'cabinet@example.test', 'summary': 'Cabinet', 'accessRole': 'owner', 'primary': True}]})
        return _json({'error': 'inattendu'}, 404)


# ------------------------------------------------------------------------------------------------ faux Microsoft
LOGIN = 'https://login.microsoftonline.com/common/oauth2/v2.0/'


class FauxMicrosoft:
    def __init__(self, applications=()):
        self.applications = set(applications)
        self.codes, self.renouvellements, self.acces, self.appels = {}, {}, set(), []
        self.compte = 'durand@example.test'

    def consentir(self, url, compte=None):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        code = 'code-m-' + secrets.token_hex(8)
        self.codes[code] = {'redirect': q['redirect_uri'], 'scope': q['scope'], 'client': q['client_id']}
        return {'state': q['state'], 'code': code}

    def _jetons(self, scope, client):
        acces, renouv = 'eyA.' + secrets.token_hex(12), 'M.R3_' + secrets.token_hex(16)
        self.acces.add(acces)
        self.renouvellements[renouv] = {'scope': scope, 'client': client}
        return _json({'access_token': acces, 'refresh_token': renouv, 'expires_in': 3600, 'scope': scope, 'token_type': 'Bearer'})

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url))
        f = {k: v[0] for k, v in parse_qs((corps or b'').decode()).items()}
        if url == LOGIN + 'devicecode':
            if f.get('client_id') not in self.applications:
                return _json({'error': 'unauthorized_client', 'error_description': 'AADSTS700016: Application with identifier was not found in the directory.',
                              'error_codes': [700016]}, 400)
            return _json({'device_code': 'dc-' + secrets.token_hex(8), 'user_code': 'ABCD1234', 'verification_uri': 'https://microsoft.com/devicelogin',
                          'expires_in': 900, 'interval': 5})
        if url == LOGIN + 'token':
            if f.get('client_id') not in self.applications:
                return _json({'error': 'unauthorized_client', 'error_description': 'AADSTS700016', 'error_codes': [700016]}, 400)
            if f.get('grant_type') == 'authorization_code':
                d = self.codes.pop(f.get('code'), None)
                if not d or d['redirect'] != f.get('redirect_uri'):
                    return _json({'error': 'invalid_grant', 'error_description': 'AADSTS70000'}, 400)
                return self._jetons(d['scope'], f['client_id'])
            if f.get('grant_type') == 'refresh_token':
                d = self.renouvellements.pop(f.get('refresh_token'), None)
                if not d or d['client'] != f['client_id']:
                    return _json({'error': 'invalid_grant', 'error_description': 'AADSTS70000'}, 400)
                return self._jetons(f.get('scope') or d['scope'], f['client_id'])
        h = {k.lower(): v for k, v in entetes.items()}.get('authorization', '')
        if url.startswith('https://graph.microsoft.com/v1.0/me') and h[7:] in self.acces:
            return _json({'id': 'u-durand', 'userPrincipalName': self.compte, 'displayName': 'Claire DURAND'})
        return _json({'error': 'inattendu'}, 404)


# ------------------------------------------------------------------------------------------------ fausse console (accompagnement)
PAGES_CONSOLE = {
    '/projectcreate': ('Nouveau projet', '<label for="p">Nom du projet</label><input id="p"><button>Créer</button><button>Annuler</button>'),
    '/auth/branding': ('Branding', '<label for="n">Nom de l’application</label><input id="n"><label for="s">Adresse e-mail d’assistance utilisateur</label>'
                       '<input id="s"><label for="d">Domaine autorisé 1</label><input id="d"><label><input type="checkbox"> J’accepte les règles</label>'
                       '<button>Enregistrer</button>'),
    '/auth/clients/create': ('Créer un client', '<label for="t">Type d’application</label><select id="t"><option>Application Web</option></select>'
                             '<label for="c">Nom du client</label><input id="c"><label for="u">URI de redirection autorisés 1</label><input id="u">'
                             '<label for="m">Mot de passe</label><input id="m" type="password"><button>Créer</button>'),
    '/auth/clients': ('Client OAuth créé', '<dl><dt>ID client</dt><dd>%(client)s</dd><dt>Code secret du client</dt><dd>%(secret)s</dd></dl><button>OK</button>'),
    '/inconnue': ('Nouvelle mise en page', '<label for="x">Autre chose</label><input id="x"><button>Créer</button>'),
}


def page_console(chemin, client='', secret=''):
    titre, corps = PAGES_CONSOLE[chemin]
    return ('<!doctype html><html lang="fr"><meta charset="utf-8"><title>%s</title><body><h1>%s</h1><main>%s</main></body></html>'
            % (titre, titre, corps % {'client': client, 'secret': secret} if '%(' in corps else corps)).encode('utf-8')


class FaussePage:
    """Page simulée pour ``accompagnement56120`` (sans navigateur) : éléments relevés, appels enregistrés ; jamais de clic possible."""

    def __init__(self, adresse, elements, lus=None):
        self.url, self.elements, self.lus = adresse, [dict(x, i=i) for i, x in enumerate(elements)], lus or {}
        self.remplis, self.surlignes, self.scripts = {}, [], []

    def adresse(self):
        return self.url

    def executer(self, expr):
        self.scripts.append(expr)
        if expr.startswith('(function'):
            return True
        if expr == 'window.__axAccomp56120.elements()':
            return [dict(x, rempli=x['i'] in self.remplis or bool(x.get('rempli'))) for x in self.elements]
        if expr.startswith('window.__axAccomp56120.remplir('):
            i, valeur = expr[len('window.__axAccomp56120.remplir('):-1].split(', ', 1)
            el = self.elements[int(i)]
            if el.get('type') == 'password':
                return False
            self.remplis[int(i)] = json.loads(valeur)
            return True
        if expr.startswith('window.__axAccomp56120.surligner('):
            self.surlignes.append(int(expr[len('window.__axAccomp56120.surligner('):].split(',', 1)[0]))
            return True
        if expr.startswith('window.__axAccomp56120.lire('):
            return dict(self.lus)
        raise AssertionError('script inattendu : %s' % expr[:80])

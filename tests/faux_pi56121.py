"""5.6.121 (lot PI) : FAUX offices de propriété industrielle sur 127.0.0.1, pour les essais et les parcours seulement.

Un seul serveur HTTP local répond, aux formes des documentations publiques relues le 2026-12-12 :
- ``/inpi/…`` : API PI de l'INPI (témoin ``XSRF-TOKEN`` par ``/services/uaa/api/authenticate``, ``/auth/login`` qui pose ``access_token`` et
  ``refresh_token``, recherches ``/services/apidiffusion/api/marques/search`` et ``…/modeles/search``) ;
- ``/euipo-auth/…`` et ``/euipo/…`` : jeton OAuth2 de l'EUIPO et API « Trademark search » / « Design search » (RSQL, ``X-IBM-Client-Id``) ;
- ``/oeb/3.2/…`` : Open Patent Services (jeton Basic, recherche ``published-data/search/biblio``, données bibliographiques, statut légal, famille).

Aucun appel vers les vrais offices : le client des essais remplace les adresses officielles par ce serveur (même chemin, même corps, mêmes
en-têtes) et refuse toute autre adresse. Données fictives seulement (KERVILAC, ZORVAL, DURAND). Les identifiants fictifs sont construits à
l'exécution.
"""
import base64
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from urllib.parse import parse_qs, urlsplit

INPI_ID = 'compte-technique-' + 'fictif'
INPI_MDP = 'mot-de-passe-' + 'fictif-0001'
EUIPO_ID = 'client-' + 'fictif-0001'
EUIPO_SECRET = 'secret-' + 'fictif-0001'
OEB_CLE = 'cle-ops-' + 'fictive-0001'
OEB_SECRET = 'secret-ops-' + 'fictif-0001'


def _inpi_marque(num, nom, classes, deposant, statut, depot, fin):
    return {'documentId': 'FR' + num, 'fields': [{'name': 'ApplicationNumber', 'value': num}, {'name': 'Mark', 'value': nom},
                                                  {'name': 'ClassNumber', 'value': classes}, {'name': 'MarkCurrentStatusCode', 'value': statut},
                                                  {'name': 'DEPOSANT', 'value': deposant}, {'name': 'ApplicationDate', 'value': depot},
                                                  {'name': 'ExpiryDate', 'value': fin}, {'name': 'ukey', 'value': 'FR' + num}]}


class FauxPI:
    """Serveur local ; ``requetes`` : (office, méthode, chemin, en-têtes, corps) ; ``erreur`` : {office: code HTTP} pour simuler un refus."""

    def __init__(self, fin_protection='2031-05-04'):
        self.requetes = []
        self.erreur = {}
        self.fin_protection = fin_protection
        self.jetons_emis = 0
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                return

            def _corps(self):
                n = int(self.headers.get('Content-Length') or 0)
                return self.rfile.read(n) if n else b''

            def _json(self, code, data, entetes=()):
                brut = json.dumps(data).encode()
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                for k, v in entetes:
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(brut)

            def _traiter(self, methode):
                corps = self._corps() if methode == 'POST' else b''
                office = self.path.split('/')[1]
                faux.requetes.append((office.split('-')[0], methode, self.path, dict(self.headers.items()), corps))
                code = faux.erreur.get(office.split('-')[0])
                if code:
                    return self._json(code, {'error': 'refus simulé'}, (('Retry-After', '60'),) if code == 429 else ())
                if office == 'inpi':
                    return faux._inpi(self, methode, corps)
                if office == 'euipo-auth':
                    return faux._euipo_jeton(self, corps)
                if office == 'euipo':
                    return faux._euipo(self)
                if office == 'oeb':
                    return faux._oeb(self, methode, corps)
                return self._json(404, {'error': 'inconnu'})

            def do_GET(self):
                return self._traiter('GET')

            def do_POST(self):
                return self._traiter('POST')

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

    def offices(self):
        return [r[0] for r in self.requetes]

    # ------------------------------------------------------------------------------------------- INPI
    def _inpi(self, h, methode, corps):
        chemin = urlsplit(h.path).path[len('/inpi'):]
        if chemin == '/services/uaa/api/authenticate':
            h.send_response(200)
            h.send_header('Set-Cookie', 'XSRF-TOKEN=xsrf-fictif-01; Path=/')
            h.send_header('Content-Length', '0')
            h.end_headers()
            return None
        temoins = h.headers.get('Cookie') or ''
        if chemin == '/auth/login':
            donnees = json.loads(corps or b'{}')
            if h.headers.get('X-XSRF-TOKEN') != 'xsrf-fictif-01' or 'XSRF-TOKEN=xsrf-fictif-01' not in temoins:
                return h._json(403, {'error': 'xsrf'})
            if donnees.get('username') != INPI_ID or donnees.get('password') != INPI_MDP:
                return h._json(401, {'error': 'identifiants'})
            return h._json(200, {}, (('Set-Cookie', 'access_token=acces-fictif-01; Path=/; HttpOnly'),
                                     ('Set-Cookie', 'refresh_token=rafraichi-fictif-01; Path=/; HttpOnly')))
        if 'access_token=acces-fictif-01' not in temoins or h.headers.get('X-XSRF-TOKEN') != 'xsrf-fictif-01':
            return h._json(401, {'error': 'session'})
        q = json.loads(corps or b'{}')
        if chemin == '/services/apidiffusion/api/marques/search':
            if '[ApplicationNumber=' in q.get('query', ''):
                num = re.search(r'ApplicationNumber=(\d+)', q['query']).group(1)
                return h._json(200, {'metadata': {'count': 1}, 'results': [_inpi_marque(num, 'KERVILAC', ['9', '42'], 'ZORVAL SAS', 'Marque enregistrée',
                                                                                        '20210504', self.fin_protection.replace('-', ''))]})
            return h._json(200, {'metadata': {'count': 2}, 'results': [
                _inpi_marque('4900001', 'KERVILAC', ['9', '42'], 'ZORVAL SAS', 'Marque enregistrée', '20210504', '20310504'),
                _inpi_marque('4900002', 'KERVILAK', ['42'], 'MARTIN Paul', 'Demande publiée', '20250110', '')]})
        if chemin == '/services/apidiffusion/api/modeles/search':
            return h._json(200, {'metadata': {'count': 1}, 'results': [{'fields': [
                {'name': 'DesignApplicationNumber', 'value': '20249999'}, {'name': 'DesignReference', 'value': '001'},
                {'name': 'DesignTitle', 'value': 'Lampe de bureau'}, {'name': 'DEPOSANT', 'value': 'ZORVAL SAS'}, {'name': 'ClassNumber', 'value': '2601'},
                {'name': 'DesignApplicationDate', 'value': '20240301'}, {'name': 'PublicationDate', 'value': '20240607'}]}]})
        return h._json(404, {'error': 'inconnu'})

    # ------------------------------------------------------------------------------------------- EUIPO
    def _euipo_jeton(self, h, corps):
        f = {k: v[0] for k, v in parse_qs(corps.decode()).items()}
        if f.get('grant_type') != 'client_credentials' or f.get('client_id') != EUIPO_ID or f.get('client_secret') != EUIPO_SECRET:
            return h._json(401, {'error': 'invalid_client'})
        self.jetons_emis += 1
        return h._json(200, {'access_token': 'jeton-euipo-fictif', 'token_type': 'bearer', 'expires_in': 28800, 'scope': 'uid'})

    def _euipo(self, h):
        if h.headers.get('Authorization') != 'Bearer jeton-euipo-fictif' or h.headers.get('X-IBM-Client-Id') != EUIPO_ID:
            return h._json(401, {'error': 'unauthorized'})
        u = urlsplit(h.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        chemin = u.path[len('/euipo'):]
        if chemin == '/trademark-search/trademarks':
            if 'query' in q and 'INTROUVABLE' in q['query']:
                return h._json(200, {'trademarks': [], 'size': 10, 'totalElements': 0, 'totalPages': 0, 'page': 0})
            return h._json(200, {'trademarks': [
                {'applicationNumber': '018900001', 'markFeature': 'WORD', 'wordMarkSpecification': {'verbalElement': 'KERVILAC'}, 'niceClasses': [9, 42],
                 'applicants': [{'office': 'EM', 'identifier': '1516', 'name': 'ZORVAL GmbH'}], 'applicationDate': '2022-02-10',
                 'registrationDate': '2022-06-28', 'expiryDate': '2032-02-10', 'status': 'REGISTERED'}],
                'size': 10, 'totalElements': 1, 'totalPages': 1, 'page': 0})
        m = re.fullmatch(r'/trademark-search/trademarks/(\d{9}|W\d{8}[A-Z]?)', chemin)
        if m:
            if m.group(1) != '018900001':
                return h._json(404, {'error': 'not found'})
            return h._json(200, {'applicationNumber': '018900001', 'wordMarkSpecification': {'verbalElement': 'KERVILAC'}, 'niceClasses': [9, 42],
                                 'applicants': [{'name': 'ZORVAL GmbH'}], 'applicationDate': '2022-02-10', 'expiryDate': self.fin_protection,
                                 'status': 'REGISTERED'})
        if chemin == '/design-search/designs':
            return h._json(200, {'designs': [{'designNumber': '000999999-0001', 'applicationDate': '2023-03-01', 'registrationDate': '2023-03-11',
                                              'expiryDate': '2028-03-01', 'status': 'REGISTERED_AND_FULLY_PUBLISHED', 'locarnoClasses': ['26.05'],
                                              'locarnoClassification': [{'classNumber': '26.05', 'description': [{'language': 'fr', 'terms': ['Lampes']}]}],
                                              'applicants': [{'name': 'ZORVAL GmbH'}]}], 'size': 10, 'totalElements': 1, 'totalPages': 1, 'page': 0})
        return h._json(404, {'error': 'inconnu'})

    # ------------------------------------------------------------------------------------------- OEB (OPS)
    def _oeb(self, h, methode, corps):
        u = urlsplit(h.path)
        chemin = u.path[len('/oeb/3.2'):]
        if chemin == '/auth/accesstoken':
            attendu = 'Basic ' + base64.b64encode(('%s:%s' % (OEB_CLE, OEB_SECRET)).encode()).decode()
            if h.headers.get('Authorization') != attendu or b'grant_type=client_credentials' not in corps:
                return h._json(401, {'error': 'invalid_client'})
            self.jetons_emis += 1
            return h._json(200, {'access_token': 'jeton-ops-fictif', 'token_type': 'BearerToken', 'expires_in': '1199'})
        if h.headers.get('Authorization') != 'Bearer jeton-ops-fictif':
            return h._json(401, {'error': 'invalid_access_token'})
        entetes = (('X-Throttling-Control', 'idle (search=green:30, retrieval=green:200)'),)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if chemin == '/rest-services/published-data/search/biblio':
            if 'INTROUVABLE' in q.get('q', ''):
                return h._json(404, {'fault': {'code': 'SERVER.EntityNotFound'}})
            return h._json(200, {'ops:world-patent-data': {'ops:biblio-search': {'@total-result-count': '1', 'ops:query': {'$': q.get('q', '')},
                                 'ops:search-result': {'exchange-documents': [{'exchange-document': _oeb_doc()}]}}}}, entetes)
        if chemin == '/rest-services/published-data/publication/epodoc/EP4000001/biblio':
            return h._json(200, {'ops:world-patent-data': {'exchange-documents': {'exchange-document': _oeb_doc()}}}, entetes)
        if chemin == '/rest-services/legal/publication/epodoc/EP4000001':
            return h._json(200, {'ops:world-patent-data': {'ops:patent-family': {'ops:family-member': {'ops:legal': [
                {'@code': 'AK', '@desc': 'DESIGNATED CONTRACTING STATES', 'ops:L007EP': {'$': '20230315'}},
                {'@code': 'PG25', '@desc': 'LAPSED IN A CONTRACTING STATE (non-paiement de l’annuité, fictif)', 'ops:L007EP': {'$': '20250120'}}]}}}}, entetes)
        if chemin == '/rest-services/family/publication/epodoc/EP4000001':
            return h._json(200, {'ops:world-patent-data': {'ops:patent-family': {'ops:family-member': [
                {'publication-reference': {'document-id': {'@document-id-type': 'docdb', 'country': {'$': 'EP'}, 'doc-number': {'$': '4000001'}, 'kind': {'$': 'A1'}}}},
                {'publication-reference': {'document-id': {'@document-id-type': 'docdb', 'country': {'$': 'FR'}, 'doc-number': {'$': '3100001'}, 'kind': {'$': 'A1'}}}}]}}},
                entetes)
        if '/epodoc/' in chemin:
            return h._json(404, {'fault': {'code': 'SERVER.EntityNotFound'}})
        return h._json(404, {'error': 'inconnu'})


def _oeb_doc():
    return {'@country': 'EP', '@doc-number': '4000001', '@kind': 'A1', 'bibliographic-data': {
        'publication-reference': {'document-id': [{'@document-id-type': 'docdb', 'date': {'$': '20230315'}}]},
        'invention-title': [{'@lang': 'en', '$': 'Solar panel mounting (fictive)'}, {'@lang': 'fr', '$': 'Support de panneau solaire (fictif)'}],
        'parties': {'applicants': {'applicant': [{'@data-format': 'epodoc', 'applicant-name': {'name': {'$': 'ZORVAL SA [FR]'}}},
                                                 {'@data-format': 'original', 'applicant-name': {'name': {'$': 'ZORVAL S.A.'}}}]}},
        'classifications-ipcr': {'classification-ipcr': [{'text': {'$': 'H02S  20/00  A I'}}]}}}


CORRESPONDANCES = ((r'^https://api-gateway\.inpi\.fr(/.*)$', '/inpi\\1'),
                   (r'^https://euipo\.europa\.eu/cas-server-webapp(/.*)$', '/euipo-auth\\1'),
                   (r'^https://auth-sandbox\.euipo\.europa\.eu(/.*)$', '/euipo-auth\\1'),
                   (r'^https://api(?:-sandbox)?\.euipo\.europa\.eu(/.*)$', '/euipo\\1'),
                   (r'^https://ops\.epo\.org(/.*)$', '/oeb\\1'))


class Client:
    """Client HTTP des essais (``connexions5652.HTTP_FACTORY``) : adresse officielle → faux serveur local ; le vrai transport ``common.HTTP``
    fait l'appel (127.0.0.1 seulement) ; toute autre adresse fait échouer l'essai."""

    def __init__(self, faux):
        from agent.common import HTTP
        self.faux = faux
        self.http = HTTP('http://127.0.0.1:%d' % faux.port, timeout=5)
        self.adresses = []

    @property
    def last_headers(self):
        return self.http.last_headers

    @property
    def last_cookies(self):
        return self.http.last_cookies

    def request(self, method, url, data=None, headers=None, limit=12_000_000):
        self.adresses.append(url)
        for motif, local in CORRESPONDANCES:
            if re.match(motif, url):
                return self.http.request(method, 'http://127.0.0.1:%d' % self.faux.port + re.sub(motif, local, url), data, headers, limit)
        raise AssertionError('adresse inattendue : ' + url)


def fabrique(faux):
    client = Client(faux)
    fn = lambda origine: client   # noqa: E731
    fn.client = client
    return fn

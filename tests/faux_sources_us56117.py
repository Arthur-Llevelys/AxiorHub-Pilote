"""5.6.117 (lot D) : FAUX services américains sur 127.0.0.1, pour les essais seulement.

Un seul serveur HTTP local répond pour :
- ``/cl/mcp`` : serveur MCP de CourtListener (jeton en ``Authorization: Token …`` ; ``Bearer`` refusé par 401, comme le dit sa documentation) ;
- ``/clrest/…`` : API REST v4 de CourtListener (recherche, cluster, opinion) ;
- ``/syfert/mcp`` : serveur MCP de Syfert (jeton facultatif ; ``brief_upload`` exige un jeton) ;
- ``/dingduff/mcp`` : serveur MCP de DingDuff (jeton exigé) ;
- ``/harvey/<région>/api/…`` : API de Harvey (``whoami``, ``v2/completion`` en formulaire).

Aucun appel vers les vrais services : le client des essais remplace les adresses officielles par ce serveur local (même chemin, même corps,
mêmes en-têtes) et refuse toute autre adresse. Données fictives seulement (DURAND, MARTIN, ZORVAL).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading

JETON_CL = 'cl-jeton-fictif-0001'
JETON_SYFERT = 'syfert-jeton-fictif-0001'
JETON_DINGDUFF = 'dingduff-jeton-fictif-0001'
JETON_HARVEY = 'harvey-jeton-fictif-0001'


def _outil(nom, props=None, requis=None):
    props = props or {}
    return {'name': nom, 'description': 'outil fictif ' + nom,
            'inputSchema': {'type': 'object', 'properties': {k: {'type': v} for k, v in props.items()}, 'required': list(requis if requis is not None else list(props)[:1])}}


OUTILS_CL = [_outil('search', {'q': 'string', 'type': 'string', 'order_by': 'string'}), _outil('read_document', {'opinion_id': 'integer', 'cluster_id': 'integer',
             'recap_document_id': 'integer', 'chunk_index': 'integer', 'chunk_size': 'integer'}, []),
             _outil('get_endpoint_item', {'endpoint_id': 'string', 'id': 'integer'}), _outil('call_endpoint', {'endpoint_id': 'string'}),
             _outil('create_search_alert', {'name': 'string', 'query': 'string'}), _outil('pray_for_document', {'recap_document_id': 'integer'}),
             _outil('create_tag', {'title': 'string'}), _outil('get_api_usage', {}, [])]
OUTILS_SYFERT = [_outil('check_citation', {'citation': 'string'}), _outil('verify_quote', {'citation': 'string', 'quote': 'string'}, ['citation', 'quote']),
                 _outil('get_treatment', {'citation': 'string'}), _outil('brief_upload', {'text': 'string'}), _outil('check_brief', {'brief_id': 'string'}),
                 _outil('get_brief_results', {'brief_id': 'string'}), _outil('search_cases', {'query': 'string'}), _outil('brief_delete', {'brief_id': 'string'}),
                 _outil('export_document', {'brief_id': 'string'})]
OUTILS_DINGDUFF = [_outil('search_opinions', {'query': 'string'}), _outil('opinion_extract', {'opinion_id': 'string', 'anthropic_api_key': 'string'})]


class FauxUS:
    """Serveur local : ``url`` de base ; ``requetes`` : (chemin, méthode, en-têtes, corps) ; ``appels`` MCP : (service, méthode, outil, arguments)."""

    def __init__(self):
        self.requetes, self.appels = [], []
        self.outils = {'cl': list(OUTILS_CL), 'syfert': list(OUTILS_SYFERT), 'dingduff': list(OUTILS_DINGDUFF)}
        self.lecture_cl = {'opinion_id': 78, 'cluster_id': 501, 'type': '020lead', 'text': 'Lead opinion text (fictive).', 'chunk_index': 0, 'total_chunks': 1}
        self.recherche_cl_texte = False       # vrai : le résultat de ``search`` n'arrive qu'en texte JSON (pas de structuredContent)
        self.harvey_panne = None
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

            def do_GET(self):
                corps = b''
                faux.requetes.append((self.path, 'GET', dict(self.headers.items()), corps))
                if self.path.startswith('/clrest/'):
                    return faux._rest(self)
                m = re.match(r'^/harvey/(us|eu|au)/api/whoami$', self.path)
                if m:
                    if self.headers.get('Authorization') != 'Bearer ' + JETON_HARVEY:
                        return self._json(401, {'error': 'unauthorized'})
                    return self._json(200, {'id': 'svc-fictif-01', 'name': 'Compte de service fictif', 'region': m.group(1)})
                self._json(404, {'error': 'introuvable'})

            def do_POST(self):
                corps = self._corps()
                faux.requetes.append((self.path, 'POST', dict(self.headers.items()), corps))
                m = re.match(r'^/harvey/(us|eu|au)/api/v2/completion', self.path)
                if m:
                    if self.headers.get('Authorization') != 'Bearer ' + JETON_HARVEY or faux.harvey_panne == 'http_401':
                        return self._json(401, {'error': 'unauthorized'})
                    return self._json(200, {'response': 'Réponse fictive de Harvey.', 'response_with_citations': None,
                                            'sources': [{'citation_num': 1, 'document_name': 'Source fictive', 'page': None, 'text': 'extrait fictif'}]})
                service = {'/cl/mcp': 'cl', '/syfert/mcp': 'syfert', '/dingduff/mcp': 'dingduff'}.get(self.path)
                if not service:
                    return self._json(404, {'error': 'introuvable'})
                try:
                    msg = json.loads(corps or b'{}')
                except ValueError:
                    msg = {}
                auth = self.headers.get('Authorization', '')
                methode, params = msg.get('method', ''), msg.get('params') or {}
                faux.appels.append((service, methode, params.get('name', ''), params.get('arguments')))
                if service == 'cl' and auth != 'Token ' + JETON_CL:
                    return self._json(401, {'jsonrpc': '2.0', 'id': msg.get('id'), 'error': {'code': -32001, 'message': 'invalid token'}})
                if service == 'dingduff' and auth != 'Bearer ' + JETON_DINGDUFF:
                    return self._json(401, {'jsonrpc': '2.0', 'id': msg.get('id'), 'error': {'code': -32001, 'message': 'invalid token'}})
                if service == 'syfert' and auth and auth != 'Bearer ' + JETON_SYFERT:
                    return self._json(401, {'jsonrpc': '2.0', 'id': msg.get('id'), 'error': {'code': -32001, 'message': 'invalid token'}})
                if 'id' not in msg:
                    self.send_response(202)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                if methode == 'initialize':
                    res = {'protocolVersion': '2025-06-18', 'serverInfo': {'name': 'faux-' + service, 'version': '0.0.1'}, 'capabilities': {'tools': {}}}
                    return self._json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'result': res}, (('Mcp-Session-Id', 'session-fictive-' + service),))
                if methode == 'tools/list':
                    res = {'tools': faux.outils[service]}
                elif methode == 'tools/call':
                    res = faux._outil(service, params.get('name', ''), params.get('arguments') or {}, bool(auth))
                else:
                    return self._json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'error': {'code': -32601, 'message': 'unknown method'}})
                self._json(200, {'jsonrpc': '2.0', 'id': msg['id'], 'result': res})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.port = self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    @staticmethod
    def _resultat(data, texte_seul=False):
        out = {'content': [{'type': 'text', 'text': json.dumps(data)}], 'isError': False}
        if not texte_seul:
            out['structuredContent'] = data
        return out

    def _outil(self, service, nom, args, jeton):
        if service == 'cl':
            if nom == 'search':
                return self._resultat({'count': 1, 'results': [{'cluster_id': 501, 'caseName': 'Durand v. Martin', 'dateFiled': '2020-01-02', 'court': 'scotus',
                                                                'citation': ['1 U.S. 1'], 'absolute_url': '/opinion/501/durand-v-martin/'}]}, self.recherche_cl_texte)
            if nom == 'read_document':
                return self._resultat(dict(self.lecture_cl))
        if service == 'syfert':
            if nom == 'check_citation':
                return self._resultat({'citation': args.get('citation'), 'found': True, 'case_name': 'Durand v. Martin'})
            if nom == 'verify_quote':
                return self._resultat({'verified': True, 'similarity': 1.0})
            if nom == 'get_treatment':
                return self._resultat({'treatment': 'positive', 'citing_cases': 3})
            if nom == 'brief_upload':
                if not jeton:
                    return {'content': [{'type': 'text', 'text': 'token required'}], 'isError': True}
                return self._resultat({'brief_id': 'brief-fictif-01', 'status': 'uploaded'})
            if nom == 'check_brief':
                return self._resultat({'brief_id': args.get('brief_id'), 'citations': 4, 'problems': 0})
        return self._resultat({'status': 'ok'})

    def _rest(self, h):
        chemin = h.path[len('/clrest'):]
        if h.headers.get('Authorization') != 'Token ' + JETON_CL:
            return h._json(401, {'detail': 'invalid token'})
        if chemin.startswith('/search/'):
            return h._json(200, {'results': [{'cluster_id': 501, 'caseName': 'Durand v. Martin', 'dateFiled': '2020-01-02', 'court': 'scotus',
                                              'citation': ['1 U.S. 1'], 'absolute_url': '/opinion/501/durand-v-martin/'}]})
        if chemin.startswith('/clusters/501/'):
            return h._json(200, {'id': 501, 'case_name': 'Durand v. Martin', 'sub_opinions': ['https://www.courtlistener.com/api/rest/v4/opinions/78/']})
        if chemin.startswith('/opinions/78/'):
            return h._json(200, {'id': 78, 'type': '020lead', 'plain_text': 'Lead opinion text (fictive).', 'cluster_id': 501})
        return h._json(404, {'detail': 'not found'})

    def appels_outils(self, service=None):
        return [a for a in self.appels if a[1] == 'tools/call' and (service is None or a[0] == service)]

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


CORRESPONDANCES = ((r'^https://mcp\.courtlistener\.com/$', '/cl/mcp'), (r'^https://www\.courtlistener\.com/api/rest/v4(/.*)$', '/clrest\\1'),
                   (r'^https://mcp\.syfert\.com/mcp$', '/syfert/mcp'), (r'^https://app\.dingduff\.com/mcp$', '/dingduff/mcp'),
                   (r'^https://api\.harvey\.ai(/.*)$', '/harvey/us\\1'), (r'^https://eu\.api\.harvey\.ai(/.*)$', '/harvey/eu\\1'),
                   (r'^https://au\.api\.harvey\.ai(/.*)$', '/harvey/au\\1'))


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

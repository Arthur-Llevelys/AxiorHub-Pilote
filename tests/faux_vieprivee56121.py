"""5.6.121 (lot QL) : faux serveur local de l'API publique « vie privée au Canada » (formes lues sur la page publique des développeurs ;
contenus FICTIFS écrits pour les essais, jamais recopiés de la source). Écoute sur 127.0.0.1, port choisi par le système.

- ``ETag`` sur chaque réponse ; ``If-None-Match`` identique → ``304`` ;
- ``quota`` : nombre d'appels admis avant ``429`` (``Retry-After``) ;
- ``requetes`` : (chemin, en-têtes) de chaque appel reçu.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
from urllib.parse import parse_qs, urlsplit

CORPUS = 'v2099.1.0'
LOI25 = {'lang': 'en', 'data': {'items': [
    {'id': 'gov-1', 'category': 'Governance', 'title': 'Designate a person in charge of privacy (fictional test item)', 'description': 'Test text.',
     'citation': 's. 3.1', 'source_url': 'https://example.test/loi25/officer'},
    {'id': 'pia-1', 'category': 'Privacy impact assessment', 'title': 'Assess projects before a transfer (fictional)', 'description': 'Test text.',
     'citation': 's. 3.3'},
    {'id': 'inc-1', 'category': 'Incidents', 'title': 'Keep an incident register (fictional)', 'description': 'Test text.'},
    {'id': 'con-1', 'category': 'Consent', 'title': 'Obtain consent (fictional)', 'description': 'Test text.'},
]}, 'meta': {'version': CORPUS, 'corpus_version': CORPUS}}
GLOSSAIRE = [{'term': 'Consentement fictif %02d' % i, 'slug': 'consentement-fictif-%02d' % i, 'definition': 'Définition fictive numéro %d.' % i}
             for i in range(1, 61)] + [{'term': 'Privacy by design (fictional)', 'slug': 'privacy-by-design', 'definition': 'Fictional definition.'}]
DECISIONS = [{'id': 'cai-2099-01-01-zorval', 'title': 'ZORVAL inc. (décision fictive)', 'regulator': 'cai', 'date': '2099-01-01',
              'summary': 'Résumé fictif pour les essais.', 'penalty': None, 'source_url': 'https://example.test/cai/zorval', 'type': 'decision'}]
INCIDENTS = {'lang': 'en', 'data': [{'regime': 'Quebec Law 25', 'standard': 'with diligence (fictional test value)', 'source_url': 'https://example.test/cai/incidents'},
                                    {'regime': 'PIPEDA', 'standard': 'as soon as feasible (fictional)'}], 'meta': {'corpus_version': CORPUS}}


def _page(liste, qs):
    page = int((qs.get('page') or ['1'])[0])
    par = int((qs.get('per_page') or ['20'])[0])
    return {'lang': 'en', 'data': liste[(page - 1) * par:page * par], 'meta': {'version': CORPUS, 'corpus_version': CORPUS, 'page': page, 'per_page': par,
                                                                               'total': len(liste)}}


class FauxViePrivee:
    def __init__(self, quota=10_000):
        self.quota = quota
        self.requetes = []
        self.verrou = threading.Lock()
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                p = urlsplit(self.path)
                qs = parse_qs(p.query)
                with faux.verrou:
                    faux.requetes.append((self.path, {k: v for k, v in self.headers.items()}))
                    n = len(faux.requetes)
                if n > faux.quota:
                    corps = json.dumps({'error': 'quota_exhausted', 'message': 'quota', 'key_url': 'https://example.test/keys'}).encode()
                    self.send_response(429)
                    self.send_header('Retry-After', '3600')
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(corps)))
                    self.end_headers()
                    self.wfile.write(corps)
                    return
                if p.path == '/api/v1/law25/checklist':
                    obj = LOI25
                elif p.path == '/api/v1/glossary':
                    obj = _page(GLOSSAIRE, qs)
                elif p.path == '/api/v1/enforcement':
                    obj = _page(DECISIONS, qs)
                elif p.path == '/api/v1/breach-deadlines':
                    obj = INCIDENTS
                elif p.path == '/api/v1/cookies/classify':
                    nom = (qs.get('name') or [''])[0]
                    obj = {'lang': 'en', 'data': {'name': nom, 'vendor': 'Fictional vendor', 'purpose': 'analytics (fictional)', 'party': 'third-party'},
                           'meta': {'corpus_version': CORPUS}}
                else:
                    obj = None
                if obj is None:
                    corps = b'{"error":"not_found"}'
                    self.send_response(404)
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(corps)))
                    self.end_headers()
                    self.wfile.write(corps)
                    return
                corps = json.dumps(obj, ensure_ascii=False).encode('utf-8')
                import hashlib
                etag = '"%s"' % hashlib.sha256(corps).hexdigest()[:16]
                if self.headers.get('If-None-Match') == etag:
                    self.send_response(304)
                    self.send_header('ETag', etag)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('ETag', etag)
                self.send_header('X-RateLimit-Limit', '2000')
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    @property
    def base(self):
        return 'http://127.0.0.1:%d' % self.port

    def chemins(self):
        return [r[0] for r in self.requetes]

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

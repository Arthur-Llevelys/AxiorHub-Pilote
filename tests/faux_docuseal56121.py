"""5.6.121 (lot SG, SG1) : faux DocuSeal (API publique relevée le 2026-12-12) pour les essais et les parcours — aucun service réel.

``FauxDocuSeal.traiter(méthode, adresse, corps, en-têtes)`` répond comme une instance auto-hébergée (``/api/templates``, ``/api/templates/pdf``,
``/api/submissions``, ``/api/submissions/{id}``, ``/api/submissions/{id}/documents``, fichiers ``/file/…``) ; la clé ``X-Auth-Token`` est
exigée. ``completer(id)`` simule la signature de tous les signataires (avec un code à usage unique vérifié). ``fabrique`` remplace
``connexions5652.HTTP_FACTORY`` (aucune socket) ; ``ServeurDocuSeal`` l'expose en HTTP sur 127.0.0.1 (parcours).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import threading
from urllib.parse import urlsplit

from agent.erreurs5634 import http_error

CLE = 'cle-docuseal-fictive-0001'


class FauxDocuSeal:
    def __init__(self, origine='https://signature.example.test', cle=CLE):
        self.origine = origine
        self.cle = cle
        self.modeles = {}
        self.soumissions = {}
        self.appels = []
        self.n = 100

    def _json(self, x):
        return json.dumps(x).encode()

    def completer(self, ident, refus=False):
        from datetime import datetime, timedelta, timezone
        maintenant = datetime.now(timezone.utc).replace(microsecond=0)
        moment = lambda minutes: (maintenant - timedelta(minutes=minutes)).isoformat().replace('+00:00', 'Z')   # dates relatives (jamais fixes)
        s = self.soumissions[int(ident)]
        s['status'] = 'declined' if refus else 'completed'
        s['completed_at'] = '' if refus else moment(0)
        for k, x in enumerate(s['submitters']):
            x['status'] = 'declined' if refus else 'completed'
            x['completed_at'] = '' if refus else moment(5 - k)
            x['opened_at'] = moment(10 - k)
        s['submission_events'] = [{'id': k, 'submitter_id': x['id'], 'event_type': ev, 'event_timestamp': moment(10 - k), 'data': {'methode': 'email'}}
                                  for k, x in enumerate(s['submitters']) for ev in ('view_form', 'email_verified', 'complete_form')]

    def traiter(self, method, url, data=None, headers=None):
        p = urlsplit(url)
        chemin = p.path
        self.appels.append((method, chemin, data, dict(headers or {})))
        if chemin.startswith('/file/'):
            m = re.fullmatch(r'/file/(\d+)/(doc(\d+)|audit)\.pdf', chemin)
            if not m or int(m.group(1)) not in self.soumissions:
                raise http_error(404, method, url)
            return ('%%PDF-1.4 signe %s %s' % (m.group(1), m.group(2))).encode()
        if (headers or {}).get('X-Auth-Token') != self.cle:
            raise http_error(401, method, url)
        if method == 'GET' and chemin == '/api/templates':
            return self._json({'data': [], 'pagination': {'count': 0}})
        if method == 'POST' and chemin == '/api/templates/pdf':
            corps = json.loads(data or b'{}')
            self.n += 1
            self.modeles[self.n] = corps
            return self._json({'id': self.n, 'name': corps.get('name'), 'documents': [{'name': d['name']} for d in corps.get('documents') or []]})
        if method == 'POST' and chemin == '/api/submissions':
            corps = json.loads(data or b'{}')
            if int(corps.get('template_id') or 0) not in self.modeles:
                raise http_error(422, method, url)
            self.n += 1
            sid = self.n
            sous = [{'id': 1000 * sid + k, 'submission_id': sid, 'email': x['email'], 'name': x.get('name'), 'role': x.get('role'), 'status': 'sent',
                     'external_id': x.get('external_id'), 'completed_at': None, 'opened_at': None, 'declined_at': None,
                     'require_email_2fa': x.get('require_email_2fa')} for k, x in enumerate(corps.get('submitters') or [])]
            self.soumissions[sid] = {'id': sid, 'status': 'pending', 'template_id': corps['template_id'], 'submitters': sous, 'corps': corps,
                                     'audit_log_url': '%s/file/%d/audit.pdf' % (self.origine, sid), 'submission_events': []}
            return self._json(sous)
        m = re.fullmatch(r'/api/submissions/(\d+)(/documents)?', chemin)
        if method == 'GET' and m and int(m.group(1)) in self.soumissions:
            s = self.soumissions[int(m.group(1))]
            if m.group(2):
                docs = self.modeles[s['template_id']].get('documents') or []
                return self._json({'id': s['id'], 'documents': [{'name': d['name'], 'url': '%s/file/%d/doc%d.pdf' % (self.origine, s['id'], j)}
                                                                 for j, d in enumerate(docs)]})
            return self._json({k: v for k, v in s.items() if k != 'corps'})
        raise http_error(404, method, url)

    def fabrique(self, origine):
        faux = self

        class Client:
            def request(self, method, url, data=None, headers=None, limit=0):
                return faux.traiter(method, url, data, headers)
        return Client()


class ServeurDocuSeal:
    """Faux DocuSeal HTTP sur 127.0.0.1 (parcours) ; ``faux`` porte l'état (``completer``)."""

    def __init__(self):
        faux_ = FauxDocuSeal()

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _repondre(self, method):
                n = int(self.headers.get('Content-Length') or 0)
                corps = self.rfile.read(n) if n else None
                try:
                    out = faux_.traiter(method, faux_.origine + self.path, corps, {k: v for k, v in self.headers.items()})
                    code = 200
                except Exception as ex:   # noqa: BLE001 — erreur HTTP simulée
                    out, code = b'{"error":"refus"}', int(str(ex).split(':')[0].replace('http_', '') or 500) if str(ex).startswith('http_') else 500
                self.send_response(code)
                self.send_header('Content-Type', 'application/pdf' if out.startswith(b'%PDF') else 'application/json')
                self.send_header('Content-Length', str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def do_GET(self):
                self._repondre('GET')

            def do_POST(self):
                self._repondre('POST')
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        faux_.origine = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        self.faux = faux_
        self.adresse = faux_.origine
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def arreter(self):
        self.httpd.shutdown()
        self.httpd.server_close()

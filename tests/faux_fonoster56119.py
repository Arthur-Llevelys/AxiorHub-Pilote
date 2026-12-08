"""5.6.119 (lot D1) : faux serveur Fonoster local pour les tests et le parcours P119i (aucun code de Fonoster, aucun service réel).

Écoute sur 127.0.0.1, port libre ; répond à toute requête GET par un petit JSON (état « joignable ») et note chaque requête reçue
(méthode, chemin, en-tête Authorization) pour vérifier qu'aucune donnée d'appel ni aucun identifiant ne lui est envoyé.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading


class FauxFonoster:
    """Faux serveur Fonoster : répond à toute requête GET (état « joignable ») et compte les requêtes reçues."""

    def __init__(self):
        requetes = self.requetes = []

        class Gestion(BaseHTTPRequestHandler):
            def do_GET(self):
                requetes.append(('GET', self.path, self.headers.get('Authorization')))
                corps = b'{"service": "fonoster-fictif"}'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

            def log_message(self, *a):
                pass
        self.srv = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.adresse = 'http://127.0.0.1:%d' % self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def arreter(self):
        if self.srv is not None:
            self.srv.shutdown()
            self.srv.server_close()
            self.srv = None

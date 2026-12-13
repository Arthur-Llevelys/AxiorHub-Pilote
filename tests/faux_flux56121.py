"""5.6.121 (lot RD) : faux modèle LOCAL qui écrit en flux, sur l'adresse de bouclage (aucun réseau réel).

Parle comme Ollama (``/api/show``, ``/api/tags``, ``/api/chat`` en lignes JSON) et comme le moteur local compatible OpenAI
(``/v1/chat/completions`` en événements ``data:``). Chaque génération écrit ses morceaux un par un, avec un délai réglable avant le premier
et entre deux morceaux ; une connexion coupée par le client (« Arrêter », page fermée) est relevée dans ``coupures``.
Utilisé par ``tests/test_v56121_redaction.py`` et ``scripts/parcours_p121d.py``. Données fictives seulement.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time


def decouper(texte):
    """Morceaux d'un texte, mot par mot (espaces et retours à la ligne gardés)."""
    import re
    return re.findall(r'\S+\s*|\s+', texte)


class FauxFlux:
    def __init__(self, texte='Bonjour Madame,\n\nJe vous remercie de votre message.\n\nBien à vous,', delai_premier=0.05, delai=0.02):
        self.texte, self.delai_premier, self.delai = texte, delai_premier, delai
        self.reponse = None          # fonction(corps) -> texte (prioritaire sur ``texte``)
        self.code = 0                # statut HTTP d'erreur à rendre (503 : occupé)
        self.requetes, self.coupures, self.fins, self.shows = [], [], [], 0
        self.verrou = threading.Lock()
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def _json(self, valeur, code=200):
                brut = json.dumps(valeur).encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def do_GET(self):
                if self.path.startswith('/v1/models'):
                    return self._json({'data': [{'id': 'faux-flux'}]})
                return self._json({'models': [{'name': 'faux-flux', 'model': 'faux-flux'}]})

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/show':
                    with faux.verrou:
                        faux.shows += 1
                    return self._json({'capabilities': ['completion'], 'details': {'family': 'faux'}, 'model_info': {'faux.context_length': 32768}})
                if self.path not in ('/api/chat', '/v1/chat/completions'):
                    return self._json({'error': 'route inconnue'}, 404)
                sse = self.path.startswith('/v1/')
                with faux.verrou:
                    faux.requetes.append(corps)
                    numero = len(faux.requetes)
                if faux.code:
                    return self._json({'error': 'occupé (fictif)'}, faux.code)
                texte = faux.reponse(corps) if faux.reponse else faux.texte
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream' if sse else 'application/x-ndjson')
                self.end_headers()
                time.sleep(faux.delai_premier)
                try:
                    for morceau in decouper(texte):
                        if sse:
                            ligne = b'data: ' + json.dumps({'choices': [{'delta': {'content': morceau}, 'finish_reason': None}]}).encode() + b'\n\n'
                        else:
                            ligne = json.dumps({'message': {'role': 'assistant', 'content': morceau}, 'done': False}).encode() + b'\n'
                        self.wfile.write(ligne)
                        self.wfile.flush()
                        time.sleep(faux.delai)
                    if sse:
                        self.wfile.write(b'data: ' + json.dumps({'choices': [{'delta': {}, 'finish_reason': 'stop'}]}).encode() + b'\n\ndata: [DONE]\n\n')
                    else:
                        self.wfile.write(json.dumps({'message': {'role': 'assistant', 'content': ''}, 'done': True, 'done_reason': 'stop',
                                                     'eval_count': 5}).encode() + b'\n')
                    self.wfile.flush()
                    with faux.verrou:
                        faux.fins.append(numero)
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                    with faux.verrou:
                        faux.coupures.append(numero)

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

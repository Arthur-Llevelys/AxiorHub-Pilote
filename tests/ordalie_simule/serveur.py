"""Serveur local de la page Ordalie SIMULÉE (essais AxiorHub 5.6.113, lot 12) : 127.0.0.1, port libre, aucun appel au vrai site.

- ``/os/`` : page de refus de Google si ``refuse`` (« Impossible de vous connecter », navigateur piloté), page de connexion tant que
  ``connecte`` est faux, accueil sinon (mêmes noms accessibles que l'interface relevée) ;
- ``/os/ordalie.js`` : script de la page simulée ;
- ``/os/config.js`` : comportement de « Télécharger le document » (``telechargement`` : ``export`` = fenêtre « Exporter le document »,
  ``direct`` = fichier tout de suite ; comportement réel non relevé, les deux sont essayés) et durée de chaque phase de travail d'Ordalie
  (``duree`` en millisecondes : étapes qui augmentent, « Annuler », « Tâche en cours ») ;
- ``/essai/connecte?valeur=1`` : bascule la connexion (le banc joue l'avocat qui se connecte lui-même).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import threading
from urllib.parse import parse_qs, urlsplit

ICI = Path(__file__).resolve().parent


class ServeurOrdalie:
    def __init__(self, connecte=True, telechargement='export', refuse=False, duree=1500, ecran=False):
        self.connecte, self.telechargement, self.refuse, self.duree = connecte, telechargement, refuse, int(duree)
        self.requetes = []
        self.ecran = bool(ecran)          # 5.6.133 : contrat donné à l'écran, sans fichier
        etat = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _rendre(self, corps, type_='text/html; charset=utf-8', code=200):
                self.send_response(code)
                self.send_header('Content-Type', type_)
                self.send_header('Content-Length', str(len(corps)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                p = urlsplit(self.path)
                etat.requetes.append(p.path)
                if p.path == '/essai/connecte':
                    etat.connecte = (parse_qs(p.query).get('valeur') or ['1'])[0] == '1'
                    return self._rendre(b'ok', 'text/plain')
                if p.path in ('/os', '/os/'):
                    page = 'refus_google.html' if etat.refuse else ('index.html' if etat.connecte else 'connexion.html')
                    return self._rendre((ICI / page).read_bytes())
                if p.path == '/os/config.js':
                    return self._rendre(('window.ORDALIE_TELECHARGEMENT = %r; window.ORDALIE_DUREE = %d; window.ORDALIE_ECRAN = %d;' % (etat.telechargement, etat.duree, etat.ecran)).encode(),
                                        'text/javascript; charset=utf-8')
                if p.path == '/os/ordalie.js':
                    return self._rendre((ICI / 'ordalie.js').read_bytes(), 'text/javascript; charset=utf-8')
                return self._rendre(b'introuvable', 'text/plain', 404)

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d/os/' % self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

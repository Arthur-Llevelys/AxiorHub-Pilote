"""5.6.121 (lot SX) : serveur simulé pour l'installation de SearXNG (essais et parcours ; rien n'est téléchargé ni installé).

``FausseMachine`` : racine de fichiers temporaire, faux ``systemctl``, ``docker``, ``ss`` ; l'image « téléchargée » est seulement notée ; la
sonde de santé répond 200 quand le service est actif. ``FauxSearxng`` : faux SearXNG sur 127.0.0.1 (``/healthz``, ``/search?format=json``),
pour le bouton « Relier » (test neutre) dans les parcours. Données fictives seulement (domaine example.test).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import threading
from urllib.parse import parse_qsl, urlsplit

from agent import searxng_serveur56121 as S

R = S.racine()


class FausseMachine:
    """Serveur simulé : faux ``systemctl``, ``docker``, ``ss`` ; l'image « téléchargée » est seulement notée ; la sonde répond 200 quand le
    service est actif."""

    def __init__(self, racine):
        self.racine = Path(racine)
        self.racine.mkdir(parents=True, exist_ok=True)
        self.commandes, self.unites, self.images = [], {}, set()
        self.sans_docker, self.pull_echoue, self.empreinte_recue, self.ecoute_publique, self.repond = False, False, None, False, True
        self.port_actif = None

    def systeme(self):
        return R.Systeme(self.racine, executer=self.executer, sonder=self.sonder, attendre=lambda s: None)

    def sonder(self, port, chemin='/healthz'):
        return 200 if self.repond and self.unites.get(R.NOM_UNITE) == 'active' else 0

    def _port_unite(self):
        unite = self.racine / str(R.UNITE).lstrip('/')
        if unite.is_file():
            m = re.search(r'127\.0\.0\.1:(\d+):8080', unite.read_text(encoding='utf-8'))
            return int(m.group(1)) if m else None
        return None

    def executer(self, args):
        self.commandes.append(list(args))
        if args[:2] == ['ss', '-Hltn']:
            lignes = ['LISTEN 0 128 0.0.0.0:443 0.0.0.0:*', 'LISTEN 0 128 127.0.0.1:8740 0.0.0.0:*']
            port = self._port_unite()
            if port and self.unites.get(R.NOM_UNITE) == 'active':
                lignes.append('LISTEN 0 4096 %s:%d 0.0.0.0:*' % ('0.0.0.0' if self.ecoute_publique else '127.0.0.1', port))
            return 0, '\n'.join(lignes) + '\n'
        if args[:2] == ['docker', 'version']:
            return (1, '') if self.sans_docker else (0, '27.3.1\n')
        if args[:2] == ['docker', 'pull']:
            if self.pull_echoue:
                return 1, 'erreur simulée'
            self.images.add(args[2])
            return 0, ''
        if args[:3] == ['docker', 'image', 'inspect']:
            ref = args[-1]
            if ref not in self.images:
                return 1, ''
            empreinte = self.empreinte_recue or ref.rsplit('@sha256:', 1)[1]
            return 0, json.dumps(['docker.io/searxng/searxng@sha256:' + empreinte]) + '\n'
        if args[:3] == ['docker', 'image', 'rm']:
            self.images.discard(args[-1])
            return 0, ''
        if args[:2] == ['docker', 'rm']:
            return 0, ''
        if args[0] == 'systemctl':
            if args[1] in ('enable', 'start', 'restart'):
                self.unites[args[-1]] = 'active'
            elif args[1] in ('stop', 'disable'):
                self.unites[args[-1]] = 'inactive'
            elif args[1] == 'is-active':
                return 0, self.unites.get(args[-1], 'inactive') + '\n'
            return 0, ''
        return 127, ''


class FauxSearxng:
    """Faux SearXNG local : ``/healthz`` répond OK, ``/search?format=json`` rend des résultats fictifs ; requêtes notées."""

    def __init__(self):
        self.requetes = []
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                p = urlsplit(self.path)
                faux.requetes.append({'chemin': p.path, 'params': dict(parse_qsl(p.query))})
                if p.path == '/healthz':
                    corps, genre = b'OK', 'text/plain'
                elif p.path == '/search':
                    corps = json.dumps({'query': 'test', 'results': [{'url': 'https://actualite.example.test/searxng', 'title': 'Résultat SearXNG fictif',
                                                                      'content': 'Extrait fictif.', 'engine': 'wikipedia', 'engines': ['wikipedia']}]}).encode()
                    genre = 'application/json'
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header('Content-Type', genre)
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                self.wfile.write(corps)

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True, name='faux-searxng56121').start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

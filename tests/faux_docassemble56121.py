"""5.6.121 (lot DA) : serveur simulé pour l'installation facultative de Docassemble (essais et parcours ; rien n'est téléchargé ni installé).

``FausseMachine`` : racine de fichiers temporaire, faux ``systemctl``, ``docker``, ``ss``, ``uname``, ``/proc/meminfo`` ; l'image
« téléchargée » est seulement notée ; quand le service démarre, le « conteneur » lit puis efface ``initial_credentials`` comme le fait
Docassemble, et la clé d'amorçage est connue du faux Docassemble. ``FauxDocassemble`` : faux Docassemble sur 127.0.0.1 (port libre) —
``/health_check?ready=1``, ``POST /api/user/api`` (nouvelle clé), ``GET /api/user``, ``GET /api/package`` — joint par le lanceur simulé
(appel en mémoire) et par « Relier » (vraie requête HTTP locale). Données fictives seulement (domaine example.test).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import string
import threading
from urllib.parse import urlsplit

from agent import docassemble_serveur56121 as S

R = S.racine()


class FauxDocassemble:
    """Faux Docassemble local : clés acceptées (amorçage puis clés créées), requêtes notées ; ``pret`` faux : santé en 400."""

    def __init__(self, http=True):
        self.cles, self.creees, self.requetes = set(), [], []
        self.pret, self.refuser_creation = True, False
        self.port = None
        faux = self
        if not http:
            return

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _repondre(self, methode):
                longueur = int(self.headers.get('Content-Length') or 0)
                corps = json.loads(self.rfile.read(longueur) or b'null') if longueur else None
                code, texte = faux.traiter(methode, self.path, corps, self.headers.get('X-API-Key') or '')
                brut = texte.encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def do_GET(self):
                self._repondre('GET')

            def do_POST(self):
                self._repondre('POST')

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True, name='faux-docassemble56121').start()

    def traiter(self, methode, chemin, corps, cle):
        p = urlsplit(chemin)
        self.requetes.append({'methode': methode, 'chemin': p.path, 'requete': p.query, 'cle': cle, 'corps': corps})
        if p.path == '/health_check':
            return (200, '"OK"') if self.pret else (400, '""')
        if cle not in self.cles:
            return 403, '"Access Denied"'
        if p.path == '/api/user/api' and methode == 'POST':
            if self.refuser_creation or not isinstance(corps, dict) or not corps.get('name'):
                return 400, '"A name must be supplied"'
            nouvelle = ''.join(secrets.choice(string.ascii_uppercase + string.digits) for _ in range(32))
            self.cles.add(nouvelle)
            self.creees.append({'nom': corps['name'], 'cle': nouvelle, 'methode': corps.get('method')})
            return 200, json.dumps(nouvelle)
        if p.path == '/api/user' and methode == 'GET':
            return 200, json.dumps({'email': 'administrateur@example.test', 'privileges': ['admin'], 'first_name': 'Essai'})
        if p.path == '/api/package' and methode == 'GET':
            return 200, json.dumps([{'name': 'docassemble.base', 'version': R.VERSION_DOCASSEMBLE, 'type': 'pip'}])
        return 404, '"not found"'

    def arreter(self):
        if self.port:
            self.serveur.shutdown()
            self.serveur.server_close()


class FausseMachine:
    """Serveur simulé : faux ``systemctl``, ``docker``, ``ss``, ``uname`` ; mémoire de 8 Go dans ``/proc/meminfo`` (réglable)."""

    def __init__(self, racine, faux=None, memoire_ko=8 * 1024 * 1024):
        self.racine = Path(racine)
        self.racine.mkdir(parents=True, exist_ok=True)
        self.faux = faux or FauxDocassemble(http=False)
        self.commandes, self.unites, self.images, self.volumes = [], {}, set(), set()
        self.sans_docker, self.pull_echoue, self.empreinte_recue, self.ecoute_publique = False, False, None, False
        self.arch = 'x86_64'
        self.credentials_lus = []
        (self.racine / 'proc').mkdir(exist_ok=True)
        self.regler_memoire(memoire_ko)

    def regler_memoire(self, ko):
        (self.racine / 'proc' / 'meminfo').write_text('MemTotal:       %d kB\nMemFree:        1024 kB\n' % ko, encoding='ascii')

    def systeme(self):
        return R.Systeme(self.racine, executer=self.executer, appeler=self.appeler, attendre=lambda s: None)

    def fichier(self, p):
        return self.racine / str(p).lstrip('/')

    def _port_unite(self):
        unite = self.fichier(R.UNITE)
        if unite.is_file():
            m = re.search(r'127\.0\.0\.1:(\d+):80 ', unite.read_text(encoding='utf-8'))
            return int(m.group(1)) if m else None
        return None

    def _demarrer_conteneur(self):
        """Comme ``initialize.sh`` de Docassemble : ``source /configdata/initial_credentials`` puis ``rm -f`` ; la clé d'amorçage est créée."""
        self.volumes.add(R.VOLUME)
        f = self.fichier(R.FICHIER_INITIAL)
        if f.is_file():
            texte = f.read_text(encoding='utf-8')
            self.credentials_lus.append(texte)
            m = re.search(r"DA_ADMIN_API_KEY='([A-Z0-9]{32})'", texte)
            if m:
                self.faux.cles.add(m.group(1))
            f.unlink()

    def appeler(self, port, methode, chemin, corps=None, cle=''):
        if self.unites.get(R.NOM_UNITE) != 'active' or port != self._port_unite():
            return 0, ''
        return self.faux.traiter(methode, chemin, corps, cle)

    def executer(self, args):
        self.commandes.append(list(args))
        if args[:2] == ['ss', '-Hltn']:
            lignes = ['LISTEN 0 128 0.0.0.0:443 0.0.0.0:*', 'LISTEN 0 128 127.0.0.1:8780 0.0.0.0:*']
            port = self._port_unite()
            if port and self.unites.get(R.NOM_UNITE) == 'active':
                lignes.append('LISTEN 0 4096 %s:%d 0.0.0.0:*' % ('0.0.0.0' if self.ecoute_publique else '127.0.0.1', port))
            return 0, '\n'.join(lignes) + '\n'
        if args[:2] == ['uname', '-m']:
            return 0, self.arch + '\n'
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
            return 0, json.dumps(['docker.io/jhpyle/docassemble@sha256:' + empreinte]) + '\n'
        if args[:3] == ['docker', 'image', 'rm']:
            self.images.discard(args[-1])
            return 0, ''
        if args[:3] == ['docker', 'volume', 'rm']:
            self.volumes.discard(args[-1])
            return 0, ''
        if args[:2] == ['docker', 'rm']:
            return 0, ''
        if args[0] == 'systemctl':
            if args[1] in ('enable', 'start', 'restart'):
                if args[-1] == R.NOM_UNITE:
                    self._demarrer_conteneur()
                self.unites[args[-1]] = 'active'
            elif args[1] in ('stop', 'disable'):
                self.unites[args[-1]] = 'inactive'
            elif args[1] == 'is-active':
                return 0, self.unites.get(args[-1], 'inactive') + '\n'
            return 0, ''
        return 127, ''

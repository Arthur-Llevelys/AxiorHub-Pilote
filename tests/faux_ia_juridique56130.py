"""Service d'IA juridique SIMULÉ (essais du lot NS, 5.6.130) : 127.0.0.1, port libre, aucun appel à un vrai service.

``/`` : page de connexion tant que ``connecte`` est faux, puis conversation (champ, « Envoyer », réponse écrite en deux temps, « Arrêter »
visible pendant l'écriture). ``ambigu`` : deux champs de texte (la main doit revenir à l'avocat). Chaque envoi est compté dans ``envois``.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

CONNEXION = '<!doctype html><html lang="fr"><title>Connexion</title><h1>Connexion</h1><label>Mot de passe <input type="password"></label><button>Se connecter</button>'
PAGE = '''<!doctype html><html lang="fr"><title>Assistant fictif</title><nav>Accueil</nav><main><div id="fil"></div>
<label>Votre question <textarea id="q" rows="3" cols="60"></textarea></label>%s<button id="ok">Envoyer</button> <button id="stop" hidden>Arrêter</button></main>
<footer>Service fictif</footer><script>
document.getElementById('ok').onclick = async () => { const q = document.getElementById('q'), fil = document.getElementById('fil'), stop = document.getElementById('stop');
  const texte = q.value; if (!texte) return; q.value = ''; await fetch('/envoi', {method: 'POST', body: JSON.stringify({texte})});
  const a = document.createElement('p'), b = document.createElement('p'); a.innerText = texte; fil.append(a, b); stop.hidden = false;
  setTimeout(() => { b.innerText = 'Le délai fictif est de cinq ans.'; }, 500);
  setTimeout(() => { b.innerText += '\\nSource fictive à vérifier.'; stop.hidden = true; }, 2000); };
</script>'''


class FauxService:
    def __init__(self, connecte=False, ambigu=False):
        self.connecte, self.ambigu, self.envois = connecte, ambigu, []
        etat = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _rendre(self, corps, type_='text/html; charset=utf-8'):
                corps = corps.encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', type_)
                self.send_header('Content-Length', str(len(corps)))
                self.send_header('Cache-Control', 'no-store')
                self.end_headers()
                self.wfile.write(corps)

            def do_GET(self):
                self._rendre(PAGE % ('<label>Autre champ <input type="text"></label>' if etat.ambigu else '') if etat.connecte else CONNEXION)

            def do_POST(self):
                etat.envois.append(json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)))['texte'])
                self._rendre('ok', 'text/plain')

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d/' % self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

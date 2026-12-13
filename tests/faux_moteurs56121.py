"""5.6.121 (lot SX) : faux moteurs de la métarecherche intégrée, sur 127.0.0.1 à un port libre (essais et parcours ; aucun réseau réel).

Un seul serveur local répond pour chaque moteur, à un chemin distinct qui imite la forme de son API officielle :
``/brave/res/v1/web/search`` (Brave Search), ``/mojeek/search`` (Mojeek), ``/wikipedia/<langue>/w/api.php`` (Wikipédia),
``/wikidata/w/api.php`` (Wikidata), ``/tavily/search`` (Tavily, POST). Chaque requête reçue est enregistrée (chemin, paramètres, en-têtes
utiles) ; un moteur peut être mis en panne (code HTTP) ou ralenti. Données fictives seulement (domaine example.test).
"""
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading
import time
from urllib.parse import parse_qsl, urlsplit

import dates_relatives as D


def iso(jours):
    return (D.maintenant_cabinet() - timedelta(days=jours)).strftime('%Y-%m-%dT08:00:00')


def epoch(jours):
    return int((D.maintenant_cabinet() - timedelta(days=jours)).timestamp())


def donnees_par_defaut():
    """Résultats fictifs : une même page rendue par Brave Search et Mojeek (doublon à fusionner), une page de Wikipédia, un élément de Wikidata."""
    return {
        'brave': [{'title': 'Réforme fictive de la prescription', 'url': 'https://actualite.example.test/prescription?utm_source=brave',
                   'description': 'Article public fictif sur la prescription.', 'page_age': iso(1)},
                  {'title': 'Guide fictif des délais', 'url': 'https://guide.example.test/delais', 'description': 'Guide public fictif.', 'page_age': iso(3)}],
        'mojeek': [{'title': 'Réforme fictive de la prescription', 'url': 'https://actualite.example.test/prescription', 'desc': 'Extrait Mojeek fictif.',
                    'pdate': epoch(1)},
                   {'title': 'Note fictive de doctrine', 'url': 'https://doctrine.example.test/note', 'desc': 'Note publique fictive.', 'pdate': 0}],
        'wikipedia': [{'title': 'Prescription en droit français', 'snippet': 'La <span class="searchmatch">prescription</span> fictive…', 'timestamp': iso(10) + 'Z'}],
        'wikidata': [{'title': 'Q4242', 'snippet': 'prescription notion juridique fictive', 'timestamp': iso(20) + 'Z'}],
        'tavily': [{'title': 'Actualité fictive Tavily', 'url': 'https://presse.example.test/prescription', 'content': 'Extrait Tavily fictif.',
                    'published_date': iso(2) + 'Z', 'score': 0.9}],
    }


class FauxMoteurs:
    def __init__(self, donnees=None):
        self.donnees = donnees or donnees_par_defaut()
        self.requetes, self.pannes, self.lenteur = [], {}, {}
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _repondre(self, moteur, corps):
                faux.requetes.append({'moteur': moteur, 'chemin': urlsplit(self.path).path, 'params': dict(parse_qsl(urlsplit(self.path).query)),
                                      'entetes': {k.lower(): v for k, v in self.headers.items() if k.lower() in ('x-subscription-token', 'authorization', 'accept')},
                                      'corps': corps})
                if faux.lenteur.get(moteur):
                    time.sleep(faux.lenteur[moteur])
                if faux.pannes.get(moteur):
                    self.send_response(faux.pannes[moteur])
                    self.send_header('Content-Type', 'application/json')
                    self.end_headers()
                    self.wfile.write(b'{"error": "panne simulee"}')
                    return
                rows = faux.donnees.get(moteur) or []
                if moteur == 'brave':
                    data = {'type': 'search', 'web': {'results': rows}}
                elif moteur == 'mojeek':
                    data = {'response': {'status': 'OK', 'head': {'query': 'x'}, 'results': rows}}
                elif moteur in ('wikipedia', 'wikidata'):
                    data = {'batchcomplete': True, 'query': {'search': rows}}
                else:
                    data = {'results': rows}
                brut = json.dumps(data).encode()
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def _moteur(self):
                chemin = urlsplit(self.path).path
                for prefixe, moteur in (('/brave/', 'brave'), ('/mojeek/', 'mojeek'), ('/wikipedia/', 'wikipedia'), ('/wikidata/', 'wikidata'), ('/tavily/', 'tavily')):
                    if chemin.startswith(prefixe):
                        return moteur
                return ''

            def do_GET(self):
                moteur = self._moteur()
                if not moteur or moteur == 'tavily':
                    self.send_error(404)
                    return
                self._repondre(moteur, None)

            def do_POST(self):
                moteur = self._moteur()
                n = int(self.headers.get('Content-Length') or 0)
                corps = self.rfile.read(n) if n else b''
                if moteur != 'tavily':
                    self.send_error(404)
                    return
                try:
                    corps = json.loads(corps)
                except ValueError:
                    corps = None
                self._repondre(moteur, corps)

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.port = self.serveur.server_address[1]
        self.base = 'http://127.0.0.1:%d' % self.port
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True, name='faux-moteurs56121')
        self.fil.start()

    def points(self):
        """Adresses à substituer à ``metarecherche56121.POINTS`` (Wikipédia garde « %s » pour la langue)."""
        return {'brave': self.base + '/brave/res/v1/web/search', 'mojeek': self.base + '/mojeek/search',
                'wikipedia': self.base + '/wikipedia/%s/w/api.php', 'wikidata': self.base + '/wikidata/w/api.php'}

    def tavily(self):
        return self.base + '/tavily'

    def recues(self, moteur=None):
        return [r for r in self.requetes if moteur is None or r['moteur'] == moteur]

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

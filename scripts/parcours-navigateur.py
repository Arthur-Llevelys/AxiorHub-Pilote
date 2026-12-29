#!/usr/bin/env python3
"""5.6.94 (lot parcours, P01) : banc de parcours dans un vrai navigateur.

Le banc démarre AxiorHub tel qu'il est servi en production (``agent.web.App`` derrière ``waitress``, page de connexion de la version serveur)
sur ``127.0.0.1`` et un port libre, avec un dossier d'état temporaire rempli de données fictives, puis joue les parcours P02 avec Playwright
pour Python. Outil de vérification seulement : il tourne sur le poste de développement et dans la recette GitHub, jamais sur le serveur
du cabinet, et n'entre dans aucun paquet.

- Compte : l'administrateur de la version serveur, créé au lancement ; identifiant et mot de passe aléatoires, gardés en mémoire seulement
  (jamais affichés, jamais écrits dans un journal ni dans une capture : le champ du mot de passe est masqué par le navigateur).
- Données : dossiers DOS-001 à DOS-003 (DURAND, MARTIN, ZORVAL), un document préparé au registre, stockage local (pas de Nextcloud), pas
  de messagerie, faux fournisseur de modèle (serveur de bouclage qui parle comme Ollama et compte ses appels).
- Travaux : aucun travailleur de fond. Le banc exécute lui-même la file (``Desk.work_once``), au moment voulu par le parcours.
- Réseau : toute requête du navigateur vers une autre adresse que le serveur du banc est bloquée et fait échouer le parcours.
  5.6.113 (lot 0.2) : le blocage se fait au lancement du navigateur (``--host-resolver-rules`` : aucun nom ne se résout, sauf l'adresse
  de bouclage) et non plus par une interception de toutes les requêtes (``context.route('**/*')``), qui coupait le cache HTTP : la
  feuille de style et les scripts étaient rechargés à chaque page. Le relevé est inchangé : toute requête tentée vers une autre adresse
  (``context.on('request')``) fait échouer le parcours.
- Style : 5.6.113 (lot 7) : le style « Épuré » est le défaut des installations ; les parcours historiques, qui mesurent des hauteurs et
  des lignes visibles (P106d, P106l, P107t…), tournent en « Classique » (rendu de la 5.6.112) : le banc pose ce défaut du cabinet au
  démarrage (``Banc.poser_style``), avant toute connexion. P113s le retire et vérifie le style « Épuré ».
- Attente : « réseau calme » (``attendre_calme``) = aucune requête en cours pendant 500 ms, SAUF le flux d'activité ``/live/events``
  (EventSource que le serveur garde ouvert 25 s : l'attente « networkidle » de Playwright perdait ~25 s par page).

Usage : ``python scripts/parcours-navigateur.py [--navigateur chromium|msedge|webkit] [--sortie DOSSIER] [--parcours P02a,P02b] [--voir]``.
5.6.117 (lot M) : ``webkit`` (moteur de Safari, poste macOS) : WebKit n'a pas d'option de résolution des noms ; les requêtes vers une
autre adresse que le banc y sont donc refusées par une route du contexte (``bloquer_hors_banc``), et relevées comme avant.
Code de sortie : 0 si tous les parcours réussissent, 1 au premier échec (capture d'écran et journal de la console dans le dossier de
sortie), 2 si Playwright est absent.
"""
import argparse
from contextlib import contextmanager
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sys
import tempfile
import threading
import time
import traceback
from urllib.parse import urlsplit


def _facteur_delai():
    """5.6.119 (lot 0, 0.9) : délais d'attente × AXIORHUB_FACTEUR_DELAI (1 à 5 ; machines lentes de GitHub). Même règle que
    scripts/parcours_delai.py, utilisé par les fichiers de parcours (le banc est aussi chargé seul par les tests)."""
    try:
        f = float(os.environ.get('AXIORHUB_FACTEUR_DELAI') or 1)
    except ValueError:
        return 1.0
    return min(max(f, 1.0), 5.0)


ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
MATTERS = (('DOS-001', 'DURAND', 'MARTIN'), ('DOS-002', 'MARTIN', 'BERNARD'), ('DOS-003', 'ZORVAL', 'KERVILAC'))
CONSOLE_IGNOREE = ()   # motifs de console tolérés (aucun pour l'instant : toute erreur JavaScript fait échouer le parcours)
CAPTURE_WEBKIT = {'faite': False}   # 5.6.117 (lot M) : une capture d'écran a été prise sous WebKit pendant ce lancement (voir capturer_webkit)


def capturer_webkit():
    """5.6.117 (lot M) : sous WebKit, Playwright pose une feuille de style dans la page pour prendre une capture d'écran ; la politique
    de sécurité de la page la refuse (« Refused to apply a stylesheet… », source vide, constaté sur P117Ma : le parcours réussit sans
    la capture). Ce refus vient de l'outil d'essai, pas d'AxiorHub : après une capture, il est gardé dans la console sans faire
    échouer le parcours. Les autres refus restent des erreurs, et Chromium et Edge (sans cette injection) contrôlent toute la CSP."""
    from playwright.sync_api import Locator, Page

    def envelopper(origine):
        def capture(self, *args, **kwargs):
            CAPTURE_WEBKIT['faite'] = True
            return origine(self, *args, **kwargs)
        return capture
    Page.screenshot = envelopper(Page.screenshot)
    Locator.screenshot = envelopper(Locator.screenshot)


CSP_JS = """document.addEventListener('securitypolicyviolation', e => console.warn('CSP ' + e.violatedDirective + ' [' + (e.documentURI || '').replace(location.origin, '').slice(0, 120) + '] : ' + (e.blockedURI || '') + ' @ ' + (e.sourceFile || '').replace(location.origin, '') + ':' + e.lineNumber + ':' + e.columnNumber + ' « ' + (e.sample || '').slice(0, 80) + ' » ' + (e.target && e.target.nodeType === 1 ? (e.target.getRootNode() instanceof ShadowRoot ? '(ombre de ' + e.target.getRootNode().host.tagName.toLowerCase() + ') ' : '') + e.target.outerHTML.slice(0, 160) : '')), true);"""
FLUX_PERMANENTS = ('/live/events',)   # 5.6.113 : requêtes longues par nature (EventSource), ignorées par ``attendre_calme``


class Echec(AssertionError):
    """Résultat métier différent de l'attendu."""


def regles_resolution():
    """5.6.113 (lot 0.2) : règles de résolution du navigateur d'essai : aucun nom d'hôte ne se résout (requête externe impossible,
    sans interception ni perte du cache HTTP), sauf l'adresse de bouclage du banc et, si elle est indiquée, l'instance Open WebUI
    d'essai du parcours P112 (``AXIORHUB_ESSAI_OPENWEBUI``, servie à côté du poste de développement)."""
    exclus = ['127.0.0.1', 'localhost']
    essai = urlsplit(os.environ.get('AXIORHUB_ESSAI_OPENWEBUI', '')).hostname
    if essai and essai not in exclus:
        exclus.append(essai)
    return 'MAP * ~NOTFOUND, ' + ', '.join('EXCLUDE ' + h for h in exclus)


def hors_banc(url):
    """5.6.117 (lot M) : adresse qu'un navigateur d'essai ne doit jamais joindre (autre que le bouclage, ``data:``, ``blob:``, ou
    l'instance Open WebUI d'essai admise par ``regles_resolution``)."""
    if url.startswith(('data:', 'blob:', 'about:')):
        return False
    admis = {'127.0.0.1', 'localhost'}
    essai = urlsplit(os.environ.get('AXIORHUB_ESSAI_OPENWEBUI', '')).hostname
    if essai:
        admis.add(essai)
    return urlsplit(url).hostname not in admis


def bloquer_hors_banc(context):
    """5.6.117 (lot M) : WebKit (sans ``--host-resolver-rules``) : toute requête hors du banc est refusée au navigateur. Route
    déclarée avant celles des parcours : une route de parcours, déclarée après, garde la main sur les adresses qu'elle simule."""
    context.route(hors_banc, lambda route: route.abort())


class _Reseau:
    """5.6.113 : requêtes en cours d'une page (événements ``request`` / ``requestfinished`` / ``requestfailed``), hors flux permanents."""

    def __init__(self, page):
        self.en_cours, self.dernier = set(), time.monotonic()
        page.on('request', self._debut)
        page.on('requestfinished', self._fin)
        page.on('requestfailed', self._fin)

    def _debut(self, requete):
        if any(f in requete.url for f in FLUX_PERMANENTS):
            return
        self.en_cours.add(requete)
        self.dernier = time.monotonic()

    def _fin(self, requete):
        if requete in self.en_cours:
            self.en_cours.discard(requete)
            self.dernier = time.monotonic()


def routes_suivies(cible, traitees):
    """Routes du parcours (``page.route`` / ``context.route``) enveloppées : chaque requête qu'elles traitent (réponse simulée, abandon,
    poursuite) est notée dans ``traitees``. Même sémantique qu'en 5.6.112, où le filtre ``context.route('**/*')`` passait APRÈS les routes
    du parcours : une requête servie par le parcours n'atteignait jamais le filtre et n'était pas une sortie. Toute autre requête vers une
    autre adresse que le banc reste un échec."""
    import inspect
    origine, enveloppes = cible.route, {}

    def route(url, handler, **options):
        try:
            deux = len(inspect.signature(handler).parameters) >= 2
        except (TypeError, ValueError):
            deux = False

        def traiter(route_, requete=None):
            traitees.add(route_.request)
            return handler(route_, route_.request) if deux else handler(route_)
        enveloppes[handler] = traiter
        return origine(url, traiter, **options)
    defaire = cible.unroute

    def unroute(url, handler=None):
        return defaire(url, enveloppes.pop(handler, handler)) if handler is not None else defaire(url)
    cible.route, cible.unroute = route, unroute
    return cible


def suivre_reseau(page):
    """Compteur de requêtes de la page (installé une fois ; une page ouverte hors ``Session`` est suivie à sa première attente)."""
    reseau = getattr(page, '_axh_reseau', None)
    if reseau is None:
        reseau = _Reseau(page)
        page._axh_reseau = reseau
    return reseau


def attendre_calme(page, calme=500, maximum=15000):
    """5.6.113 (lot 0.2) : remplace l'attente « networkidle » de Playwright : page chargée, puis aucune requête en cours depuis ``calme``
    millisecondes, le flux d'activité ``/live/events`` mis à part (il reste ouvert 25 s : « networkidle » attendait sa fin à chaque page).
    Au-delà de ``maximum`` millisecondes d'activité continue, l'attente s'arrête sans erreur (avertissement sur la sortie d'erreur, avec
    les requêtes encore en cours) : les vérifications qui suivent jugent.
    Le calme se compte à partir de l'appel au plus tôt : une requête finie avant (page précédente) ne le rend pas acquis d'avance."""
    reseau = suivre_reseau(page)
    reseau.dernier = time.monotonic()
    page.wait_for_load_state('load')
    fin = time.monotonic() + maximum * _facteur_delai() / 1000.0
    while True:
        page.wait_for_timeout(50)   # laisse Playwright distribuer les événements du réseau
        maintenant = time.monotonic()
        if not reseau.en_cours and (maintenant - reseau.dernier) * 1000 >= calme:
            return
        if maintenant >= fin:
            restantes = sorted(urlsplit(getattr(r, 'url', '')).path for r in list(reseau.en_cours))[:5]
            print('Avertissement : réseau jamais calme après %d ms (%s) ; requêtes en cours : %s'
                  % (maximum, urlsplit(getattr(page, 'url', '') or '').path or '?', ', '.join(restantes) or 'aucune (activité continue)'),
                  file=sys.stderr, flush=True)
            return


def deplier(page, cible):
    """5.6.128 : ouvre, comme l'avocat, les sections repliées qui contiennent ``cible`` (clic sur leur titre, de l'extérieur vers l'intérieur)."""
    for _ in range(5):
        if cible.is_visible():
            return
        fermees = page.locator('details:not([open])', has=cible)
        if not fermees.count():
            return
        fermees.first.locator(':scope > summary').click()


def verifier(condition, message):
    if not condition:
        raise Echec(message)


def docx_fictif(*paragraphes):
    """Document Word minimal (un paragraphe, un run, un texte par ligne)."""
    import io
    import zipfile
    w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    r = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
    corps = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % p for p in paragraphes)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="%s/officeDocument" Target="word/document.xml"/></Relationships>' % r)
        z.writestr('word/document.xml', '<w:document xmlns:w="%s"><w:body>%s<w:sectPr/></w:body></w:document>' % (w, corps))
    return tampon.getvalue()


def reponse_fictive(corps):
    """Réponse du faux modèle : une proposition de modification quand on lui en demande une, sinon un texte court."""
    for message in corps.get('messages') or []:
        try:
            donnees = json.loads(message.get('content') or '')
        except (TypeError, ValueError):
            continue
        if isinstance(donnees, dict) and isinstance(donnees.get('paragraphes'), list):
            cible = next((p for p in donnees['paragraphes'] if 'mille' in str(p.get('texte', ''))), None)
            if cible is not None:
                return json.dumps({'propositions': [{'index': cible['index'], 'texte': 'Le prix est de deux mille euros.', 'motif': 'Consigne du banc', 'sources': ['S1']}]})
            return json.dumps({'propositions': []})
    return 'Réponse fictive du banc.'


# ------------------------------------------------------------------------------------------------ faux fournisseur de modèle
class FauxModele:
    """Serveur de bouclage qui parle comme Ollama (``/api/show``, ``/api/chat``, ``/api/tags``) ; compte les appels de génération.

    ``pannes`` : nombre de prochaines générations refusées par une erreur du fournisseur (HTTP 503), pour la reprise après erreur."""

    def __init__(self):
        self.appels, self.pannes, self.verrou = [], 0, threading.Lock()
        self.reponse = reponse_fictive
        faux = self

        class Reponses(BaseHTTPRequestHandler):
            def log_message(self, *_args):
                pass

            def _rendre(self, valeur, code=200):
                brut = (json.dumps(valeur, ensure_ascii=False) + '\n').encode('utf-8')
                self.send_response(code)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(brut)))
                self.end_headers()
                self.wfile.write(brut)

            def do_GET(self):
                self._rendre({'version': '0.0-banc', 'models': [{'name': 'banc-local', 'model': 'banc-local'}]})

            def do_POST(self):
                corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
                if self.path == '/api/chat':
                    with faux.verrou:
                        faux.appels.append(time.time())
                        panne = faux.pannes > 0
                        faux.pannes -= 1 if panne else 0
                    if panne:
                        return self._rendre({'error': 'fournisseur fictif indisponible'}, 503)
                    return self._rendre({'message': {'role': 'assistant', 'content': faux.reponse(corps)}, 'done': True, 'done_reason': 'stop',
                                         'prompt_eval_count': 10, 'eval_count': 5})
                if self.path == '/api/embed':
                    return self._rendre({'embeddings': [[0.1] * 16 for _ in corps.get('input') or []]})
                return self._rendre({'capabilities': ['completion'], 'details': {'family': 'banc'}, 'model_info': {'banc.context_length': 65536}})

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Reponses)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def nombre(self):
        with self.verrou:
            return len(self.appels)

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


# ------------------------------------------------------------------------------------------------ installation fictive
class Banc:
    """Dossier d'état temporaire, configuration, compte, serveur ``waitress`` et file exécutée à la demande."""

    def __init__(self, base):
        self.base = Path(base)
        self.modele = FauxModele()
        self.ident = 'banc-' + secrets.token_hex(4)
        self.mot_de_passe = secrets.token_urlsafe(24)      # jamais affiché ni écrit en clair : seule son empreinte scrypt est sur le disque
        self.serveur = self.port = None
        self.verrou_file = threading.Lock()

    # -------------------------------------------------------------- préparation
    def preparer(self):
        from agent.common import private_json
        data = self.base / 'donnees'
        state, cloud = data / 'state', data / 'stockage'
        state.mkdir(parents=True)
        os.environ['AXIORHUB_DATA_DIR'] = str(data)              # jamais /data ni le dossier d'un vrai poste
        os.environ['AXIORHUB_AUTH_STATE'] = str(data / 'auth')   # pas de comptes de la distribution autonome : page de connexion du serveur
        matters = []
        for ident, client, adverse in MATTERS:
            path = '/Dossiers/%s - %s c. %s' % (ident, client, adverse)
            (cloud / path.lstrip('/')).mkdir(parents=True)
            matters.append({'id': ident, 'client_name': client, 'path': path, 'references': [ident, 'RG 24/01234'] if ident == 'DOS-001' else [ident],
                            'aliases': [client], 'correspondents': [{'email': client.lower() + '@example.test', 'role': 'client'}]})
        private_json(data / 'matters.json', matters)
        self.config = {
            'mode': 'drafts', 'state_dir': str(state), 'matters_file': str(data / 'matters.json'), 'max_messages_per_run': 2,
            'installation': {'done': True, 'at': 'banc', 'by': 'banc'},
            'mail': {'enabled': False, 'inbox': 'INBOX', 'drafts': 'Drafts', 'sent': 'Sent', 'host': 'mail.example.test', 'username': '',
                     'own_addresses': ['cabinet@example.test'], 'from_address': 'cabinet@example.test', 'from_name': 'Cabinet Valbrune'},
            'nextcloud': {'url': 'https://cloud.example.test', 'local_path': str(cloud), 'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']},
            'documents': {}, 'calendar': {'urls': [], 'timezone': 'Europe/Paris', 'notice_hours': 0},
            'ollama': {'url': self.modele.url, 'model': 'banc-local', 'timeout_seconds': 20, 'num_ctx': 65536},
            'model_routing': {'fast_model': 'banc-local', 'complex_model': 'banc-local', 'control_model': 'banc-local'},
            'speech568': {'external_allowed': False, 'fallback_local': True},   # aucun fournisseur choisi : celui d'une installation neuve
            'automation': {'health_enabled': False, 'sync_enabled': False}, 'autonomy': {'enabled': False}, 'orchestrator': {'enabled': False},
            'production': {'enabled': False}, 'updates': {'channel': 'stable', 'metadata_url': ''}, 'ai_providers': {}, 'lawve_extensions': {},
            'workstation': {}, 'audio': {'enabled': False}}
        self.config_path = data / 'config.json'
        private_json(self.config_path, self.config)
        salt = secrets.token_hex(16)
        self.auth_path = data / 'ui-auth.json'
        self.auth = {'username': self.ident, 'salt': salt, 'hash': hashlib.scrypt(self.mot_de_passe.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex(),
                     'csrf': secrets.token_urlsafe(32), 'origin': '', 'prefix': PREFIX}
        self.cloud = cloud

    def demarrer(self):
        from waitress import create_server
        from agent.common import private_json
        from agent.web import App
        # Port libre choisi avant l'écriture de l'origine (le contrôle d'hôte de l'application compare l'hôte et le port).
        import socket
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            self.port = probe.getsockname()[1]
        self.origine = 'http://127.0.0.1:%d' % self.port
        self.auth['origin'] = self.origine
        private_json(self.auth_path, self.auth)
        from agent import __version__, budget_ledger5689, passerelle5689
        budget_ledger5689.preparer(self.config, 'web', __version__)      # comme ``agent.web.serve`` : registre du budget, passerelle sortante
        passerelle5689.installer(self.config)
        app = App(str(self.config_path), str(self.auth_path))
        self.serveur = create_server(app, host='127.0.0.1', port=self.port, threads=8, send_bytes=1, max_request_body_size=20_100_000)
        threading.Thread(target=self.serveur.run, daemon=True, name='banc-waitress').start()
        self.url = self.origine + PREFIX
        self.poser_style(os.environ.get('AXIORHUB_BANC_STYLE') or 'classique')   # 5.6.113 (lot 7) : parcours historiques en « Classique » (AXIORHUB_BANC_STYLE=epure pour les voir en Épuré) ; P113s rend le défaut
        self.poser_presentation('complet')   # 5.6.121 (lot UI) : parcours historiques sur Aujourd'hui complet (défaut du produit : « Essentiel ») ; P121u rend le défaut

    def poser_style(self, style):
        """Défaut du cabinet pour le style d'affichage : ``classique``, ``epure``, ou ``None`` (aucun réglage : défaut du produit, Épuré)."""
        from agent import apparence56109
        with self.desk() as d:
            if style is None:
                d.db.execute('DELETE FROM settings WHERE key=?', (apparence56109.CLE_STYLE_CABINET,))
                d.db.commit()
            else:
                d.setting(apparence56109.CLE_STYLE_CABINET, {'style': style, 'revision': 0})
        apparence56109.oublier_style()

    def poser_presentation(self, valeur):
        """5.6.121 (lot UI) : présentation d'Aujourd'hui par défaut du cabinet : ``complet``, ``essentiel`` ou ``None`` (aucun réglage :
        défaut du produit, « Essentiel »). Le choix mémorisé par une personne prime toujours."""
        from agent import aujourdhui56121
        with self.desk() as d:
            if valeur is None:
                d.db.execute('DELETE FROM settings WHERE key=?', (aujourdhui56121.CLE_CABINET,))
                d.db.commit()
            else:
                d.setting(aujourdhui56121.CLE_CABINET, valeur)

    def arreter(self):
        if self.serveur is not None:
            self.serveur.close()
            # 5.6.124 (banc) : attendre la fin des requêtes encore en cours AVANT le parcours suivant. Le dossier de données est désigné par des
            # variables d'environnement du processus (AXIORHUB_DATA_DIR…) : une requête tardive de ce serveur écrivait sinon dans les fichiers du
            # banc suivant pendant leur préparation (« file is not a database », « Extra data », échecs en 0,0 s sur GitHub).
            repartiteur = getattr(self.serveur, 'task_dispatcher', None)
            if repartiteur is not None:
                try:
                    repartiteur.shutdown(cancel_pending=True, timeout=10)
                except Exception:   # noqa: BLE001 — l'arrêt du banc ne masque jamais le résultat du parcours
                    pass
        self.modele.arreter()

    # -------------------------------------------------------------- outils des parcours
    @contextmanager
    def desk(self):
        from agent.common import load_config
        from agent.desk import Desk
        d = Desk(load_config(str(self.config_path)))
        try:
            yield d
        finally:
            d.db.close()

    def semer_livrable(self):
        """Un document préparé au registre (contrat fictif du dossier DOS-001), comme le journal d'une demande de document l'inscrit."""
        from agent import docrequest520, livrables5689
        m = MATTERS[0]
        chemin = '/Dossiers/%s - %s c. %s/PROJETS/Contrat %s.docx' % (m[0], m[1], m[2], m[1])
        brut = docx_fictif('Contrat entre %s et %s.' % (m[1], m[2]), 'Le prix est de mille euros.', 'Fin du contrat.')
        fichier = self.cloud / chemin.lstrip('/')
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_bytes(brut)
        sha = hashlib.sha256(brut).hexdigest()
        maintenant = time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime())
        with self.desk() as d:
            docrequest520.ensure_schema(d)
            d.db.execute('INSERT INTO docreq520(id,matter,request,kind,status,path,result,created,updated) VALUES(?,?,?,?,?,?,?,?,?)',
                         ('banc-' + secrets.token_hex(6), m[0], 'Préparer un contrat fictif', 'contrat', 'cree', chemin,
                          json.dumps({'title': 'Contrat ' + m[1], 'sha256': sha, 'readback_sha256': sha}), maintenant, maintenant))
            d.db.commit()
            livrables5689.synchroniser(d, force=True)
            row = d.db.execute('SELECT document_id FROM prepared_items5689 WHERE path=? ORDER BY version_number DESC LIMIT 1', (chemin,)).fetchone()
        verifier(row, 'le document fictif n’a pas été inscrit au registre')
        return {'document_id': row[0], 'path': chemin, 'sha256': sha, 'octets': brut}

    def travailler(self, limite=20):
        """Exécute la file comme le travailleur (``Desk.work_once``) jusqu'à ce qu'elle soit vide ; rend le nombre de travaux pris."""
        pris = 0
        with self.verrou_file, self.desk() as d:
            d.worker_id = 'banc'
            while pris < limite and d.work_once():
                pris += 1
        return pris

    def travaux(self, kind=None):
        with self.desk() as d:
            sql, args = 'SELECT id,kind,status,attempts FROM jobs', ()
            if kind:
                sql, args = sql + ' WHERE kind=?', (kind,)
            return [dict(r) for r in d.db.execute(sql + ' ORDER BY id', args)]


# ------------------------------------------------------------------------------------------------ navigateur
class Session:
    """Page Playwright surveillée : erreurs JavaScript, messages d'erreur de la console (dont la CSP), requêtes vers une autre adresse."""

    def __init__(self, banc, context):
        self.banc, self.context = banc, context
        self.erreurs, self.console, self._hors_banc, self._traitees = [], [], [], set()
        hote = urlsplit(banc.origine).netloc

        def relever(requete):
            # 5.6.113 (lot 0.2) : relevé sans interception (le cache HTTP reste actif) ; la requête elle-même échoue au navigateur
            # (``regles_resolution``). Même règle qu'avant : seules l'adresse du banc et les adresses ``data:`` / ``blob:`` sont admises.
            if requete.url.startswith(('data:', 'blob:')) or urlsplit(requete.url).netloc == hote:
                return
            self._hors_banc.append(requete)   # jugée au contrôle : une requête traitée par une route du parcours n'est pas une sortie
        context.on('request', relever)
        routes_suivies(context, self._traitees)
        context.on('page', lambda page: routes_suivies(page, self._traitees))
        context.on('page', suivre_reseau)   # toute page du contexte (onglet, fenêtre ouverte par un lien) a son compteur dès sa création
        # 5.6.117 (lot M) : toute violation de la politique de sécurité (CSP) est décrite dans la console (directive, fichier, ligne,
        # extrait) : le message du navigateur seul ne dit pas quel script ou quelle balise est en faute.
        context.add_init_script(CSP_JS)
        self.page = context.new_page()
        suivre_reseau(self.page)
        self.page.on('pageerror', self._erreur_js)
        self.page.on('console', self._console)
        # 5.6.119 : la console ne dit pas quelle adresse a répondu en erreur ; elle est notée à côté (chemin seul, sans paramètres)
        self.page.on('response', lambda r: self.console.append('[http %d] %s %s' % (r.status, r.request.method, r.url.split('?', 1)[0].replace(self.banc.origine, '')[:160]))
                     if r.status >= 400 else None)

    def _erreur_js(self, exc):
        message = str(getattr(exc, 'message', exc))
        # 5.6.117 (lot M) : WebKit (Safari) signale une requête de la page vers sa propre adresse, interrompue par un changement de page,
        # comme « … due to access control checks » ; rien n'est visible pour l'utilisateur. Gardée dans la console, pas comptée en erreur.
        # Une requête vers une autre adresse reste une erreur.
        hote = self.banc.origine.split('//', 1)[-1]
        if 'due to access control checks' in message and hote in message:
            self.console.append('[webkit] requête interrompue par le changement de page : %s' % message[:300])
            return
        # Message et premier emplacement de la pile (fichier servi, ligne) : l'échec désigne le script en faute.
        lieu = next((l.strip() for l in str(getattr(exc, 'stack', '') or '').splitlines() if 'http' in l), '')
        self.erreurs.append('Erreur JavaScript : %s%s' % (str(getattr(exc, 'message', exc))[:300], (' (%s)' % lieu.replace(self.banc.origine, '')[:200]) if lieu else ''))

    def _console(self, message):
        texte = message.text[:400]
        self.console.append('[%s] %s' % (message.type, texte))
        if CAPTURE_WEBKIT['faite'] and message.type == 'error' and texte.startswith('Refused to apply a stylesheet because its hash'):
            self.console.append('[webkit] feuille de style de la capture d’écran refusée par la CSP (outil d’essai)')
            return
        if message.type == 'error' and not any(re.search(m, texte) for m in CONSOLE_IGNOREE):
            self.erreurs.append('Console : %s' % texte)

    def aller(self, chemin):
        try:
            reponse = self.page.goto(self.banc.url + chemin, wait_until='load')
        except Exception as ex:   # noqa: BLE001 — 5.6.122 (essai 4, P121t) : un rechargement lancé par la page interrompt la navigation
            if 'ERR_ABORTED' not in str(ex) and 'is interrupted by another navigation' not in str(ex):   # 5.6.126 (essai 2, P103g)
                raise
            attendre_calme(self.page)
            reponse = self.page.goto(self.banc.url + chemin, wait_until='load')
        attendre_calme(self.page)
        return reponse

    @property
    def externes(self):
        """Requêtes sorties (ou tentées) vers une autre adresse que le banc depuis le dernier contrôle."""
        # 5.6.126 (essai 2, P101v) : une adresse déjà servie par une route du parcours n'est pas une sortie, même quand le navigateur la
        # redemande (second chargement du script de l'éditeur) avant que la route ait noté ce nouvel objet requête
        servies = {t.url for t in list(self._traitees)}
        return [r.url[:200] for r in list(self._hors_banc) if r not in self._traitees and r.url not in servies]

    def propre(self, lieu):
        """Aucune erreur JavaScript ni CSP, aucune requête externe depuis le dernier contrôle."""
        erreurs, externes = list(self.erreurs), self.externes
        self.erreurs.clear()
        self._hors_banc.clear()
        self._traitees.clear()
        verifier(not externes, '%s : requête vers une autre adresse que le banc : %s' % (lieu, externes[:3]))
        verifier(not erreurs, '%s : %s' % (lieu, ' | '.join(erreurs[:5])))

    def connecter(self):
        p = self.page
        self.aller('/connexion')
        p.fill('#cx48-ident', self.banc.ident)
        p.fill('#cx48-pass', self.banc.mot_de_passe)
        with p.expect_navigation(timeout=60000):   # 5.6.118 (lot G) : première connexion lente sous WebKit sur les Mac Intel de GitHub
            p.click('form.cx48-form button[type=submit]')
        attendre_calme(p)

    def capture(self, chemin):
        """Capture d'écran sans l'identifiant du compte (bloc du compte et champs de connexion masqués)."""
        masques = [self.page.locator(s) for s in ('.cx48-user', '.ws-user', '#cx48-ident', '#cx48-pass')]
        self.page.screenshot(path=str(chemin), full_page=True, mask=masques, mask_color='#8a97a3')   # gris : le magenta d'origine passait pour un défaut d'affichage


# ------------------------------------------------------------------------------------------------ parcours (P02)
def envoyer(p, motif, clic, quoi, delai=30.0):
    """Envoi d'un formulaire ``data-reload`` : réponse de l'API attendue, puis rechargement de la page par son script (600 ms plus tard).

    5.6.117 (lot M) : le rechargement se constate par la disparition d'une marque posée dans la page avant l'envoi, et non par l'événement
    de navigation de Playwright, que WebKit sous macOS ne signale pas toujours pour ``location.reload()`` (page bien rechargée, attente
    échouée)."""
    from playwright.sync_api import Error as ErreurPage, TimeoutError as Delai
    p.evaluate('() => { window.__bancAvantEnvoi = true; }')
    try:
        with p.expect_response(lambda r: motif in r.url and r.request.method == 'POST', timeout=delai * 1000) as attendu:
            clic()
    except Delai:
        raise Echec('%s : aucune réponse du serveur après l’envoi' % quoi) from None
    reponse = attendu.value
    verifier(reponse.ok, '%s : refusé (HTTP %d)' % (quoi, reponse.status))
    fin = time.monotonic() + delai * _facteur_delai()
    while True:
        try:
            if not p.evaluate('() => !!window.__bancAvantEnvoi'):
                break
        except ErreurPage:   # contexte détruit pendant le rechargement : on relit au tour suivant
            pass
        if time.monotonic() > fin:
            raise Echec('%s : la page ne s’est pas rechargée après l’envoi' % quoi)
        p.wait_for_timeout(200)
    p.wait_for_load_state('load')
    attendre_calme(p)
    return reponse


def _proposition(session, doc, consigne='Porter le prix à deux mille euros'):
    """« Modifier avec l'IA » sur la page du document : une demande de proposition."""
    p = session.page
    session.aller('/livrables/' + doc['document_id'])
    p.click('details.l89-ia > summary')
    p.fill('details.l89-ia textarea[name=instruction]', consigne)
    envoyer(p, '/modifier-ia', lambda: p.click('details.l89-ia button[type=submit]'), 'la demande de proposition')


def _propositions(banc, doc):
    with banc.desk() as d:
        return [dict(r) for r in d.db.execute('SELECT id,state,job_id FROM document_patches5689 WHERE document_id=? ORDER BY created,rowid', (doc['document_id'],))]


def _etat_travail(banc, job_id):
    return next((j['status'] for j in banc.travaux() if j['id'] == job_id), None)


def p02a_connexion(banc, s):
    """Connexion par la page du serveur, puis déconnexion : la session est réellement fermée côté serveur."""
    p = s.page
    s.connecter()
    verifier(p.url.startswith(banc.url + '/aujourdhui'), 'après connexion, la page n’est pas Aujourd’hui : %s' % p.url.replace(banc.origine, ''))
    jeton = next((c['value'] for c in s.context.cookies() if c['name'] == 'axh_session'), '')
    verifier(jeton, 'aucun cookie de session après la connexion')
    s.propre('connexion')
    with p.expect_navigation():
        p.click('.cx48-user .cx48-logout')
    verifier('/connexion' in p.url and 'sortie=1' in p.url, 'la déconnexion ne ramène pas à la page de connexion')
    verifier(not any(c['name'] == 'axh_session' and c['value'] for c in s.context.cookies()), 'le cookie de session reste après la déconnexion')
    # Le jeton d'avant n'ouvre plus rien : la session est close sur le serveur, pas seulement oubliée par le navigateur.
    rejeu = s.context.request.get(banc.url + '/aujourdhui', headers={'Cookie': 'axh_session=' + jeton}, max_redirects=0)
    verifier(rejeu.status == 303 and '/connexion' in (rejeu.headers.get('location') or ''), 'l’ancien jeton de session ouvre encore une page (HTTP %d)' % rejeu.status)
    s.aller('/aujourdhui')
    verifier('/connexion' in p.url, 'Aujourd’hui s’ouvre encore après la déconnexion')
    s.propre('déconnexion')


def p02b_pause(banc, s):
    """Pause de l'IA depuis l'en-tête d'Aujourd'hui : persistée, aucun appel au modèle pendant la pause, reprise."""
    p = s.page
    doc = banc.semer_livrable()
    s.connecter()
    bouton = p.locator('#a92-pause')
    verifier(bouton.get_attribute('data-paused') == '0', 'l’IA est déjà en pause au départ')
    with p.expect_response(lambda r: 'automatismes/pause' in r.url) as attendu:
        bouton.click()
    verifier(attendu.value.ok and attendu.value.json().get('paused') is True, 'la pause est refusée')
    s.aller('/aujourdhui')
    verifier(p.locator('#a92-pause').get_attribute('data-paused') == '1', 'la pause n’est plus affichée après rechargement')
    with banc.desk() as d:
        verifier(d.settings('missions567:pause', False) is True, 'la pause n’est pas enregistrée sur le serveur')
    avant = banc.modele.nombre()
    _proposition(s, doc)                       # demande de l'avocat pendant la pause : acceptée, elle attend la reprise
    props = _propositions(banc, doc)
    verifier(len(props) == 1 and props[0]['job_id'], 'la demande faite pendant la pause n’est pas enregistrée')
    for _ in range(3):
        banc.travailler()                      # le travailleur passe plusieurs fois : rien ne doit partir chez le modèle
    verifier(banc.modele.nombre() == avant, 'le modèle a été appelé pendant la pause (%d appel(s))' % (banc.modele.nombre() - avant))
    etat = _etat_travail(banc, props[0]['job_id'])
    verifier(etat in ('pending', 'suspended'), 'le travail IA a démarré pendant la pause (état %s)' % etat)
    s.aller('/aujourdhui')
    with p.expect_response(lambda r: 'automatismes/pause' in r.url) as attendu:
        p.locator('#a92-pause').click()
    verifier(attendu.value.ok and attendu.value.json().get('paused') is False, 'la reprise est refusée')
    s.aller('/aujourdhui')
    verifier(p.locator('#a92-pause').get_attribute('data-paused') == '0', 'la reprise n’est pas affichée après rechargement')
    banc.travailler()
    verifier(banc.modele.nombre() == avant + 1, 'après la reprise, %d appel(s) au modèle au lieu d’un seul' % (banc.modele.nombre() - avant))
    verifier(_propositions(banc, doc)[0]['state'] == 'proposee', 'la demande n’a pas abouti après la reprise')
    s.propre('pause et reprise')


def p02c_annulation(banc, s):
    """Annulation d'une demande : elle reste annulée après rechargement ; « Relancer » crée une nouvelle demande."""
    p = s.page
    doc = banc.semer_livrable()
    s.connecter()
    _proposition(s, doc)
    premiere = _propositions(banc, doc)[0]
    s.aller('/aujourdhui')
    p.once('dialog', lambda dialog: dialog.accept())
    with p.expect_response(lambda r: 'm530/cancel' in r.url) as attendu:
        p.locator('[data-cancel-job="%d"]' % premiere['job_id']).first.click()
    verifier(attendu.value.ok, 'l’annulation est refusée (HTTP %d)' % attendu.value.status)
    banc.travailler()
    s.aller('/livrables/' + doc['document_id'])
    verifier(_etat_travail(banc, premiere['job_id']) == 'cancelled', 'le travail annulé n’est pas resté annulé')
    verifier(_propositions(banc, doc)[0]['state'] == 'annule', 'la demande annulée n’est pas restée annulée après rechargement')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé pour une demande annulée')
    relancer = p.locator('form[data-api$="/modifier-ia"] button', has_text='Relancer')
    verifier(relancer.count() == 1, 'aucun bouton « Relancer » pour la demande annulée')
    envoyer(p, '/modifier-ia', relancer.click, 'la relance')
    props = _propositions(banc, doc)
    verifier(len(props) == 2 and props[0]['state'] == 'annule' and props[1]['id'] != premiere['id'] and props[1]['job_id'] != premiere['job_id'],
             'la relance n’a pas créé une nouvelle demande distincte (%s)' % [x['state'] for x in props])
    banc.travailler()
    verifier(_propositions(banc, doc)[1]['state'] == 'proposee' and banc.modele.nombre() == 1, 'la nouvelle demande n’a pas abouti')
    s.aller('/livrables/' + doc['document_id'])
    verifier(_propositions(banc, doc)[0]['state'] == 'annule', 'l’ancienne demande a été réactivée')
    s.propre('annulation et relance')


def p02d_reprise_erreur(banc, s):
    """Erreur simulée du fournisseur : la demande échoue sans rafale d'essais ; « Relancer » fait un seul nouvel essai."""
    p = s.page
    doc = banc.semer_livrable()
    s.connecter()
    banc.modele.pannes = 1
    _proposition(s, doc)
    for _ in range(3):
        banc.travailler()
    verifier(banc.modele.nombre() == 1, 'erreur du fournisseur : %d appel(s) au lieu d’un seul (rafale)' % banc.modele.nombre())
    verifier(_propositions(banc, doc)[0]['state'] == 'echec', 'la demande n’est pas marquée en échec')
    s.aller('/livrables/' + doc['document_id'])
    relancer = p.locator('form[data-api$="/modifier-ia"] button', has_text='Relancer')
    verifier(relancer.count() == 1, 'aucun bouton « Relancer » après l’échec')
    envoyer(p, '/modifier-ia', relancer.dblclick, 'la relance')    # double clic impatient : une seule nouvelle demande attendue
    for _ in range(3):
        banc.travailler()
    props = _propositions(banc, doc)
    verifier(banc.modele.nombre() == 2, 'après la relance, %d appel(s) au modèle au lieu de 2 (un échec, un essai)' % banc.modele.nombre())
    verifier([x['state'] for x in props] == ['echec', 'proposee'], 'états des demandes inattendus : %s' % [x['state'] for x in props])
    s.propre('reprise après erreur')


def p02e_facture(banc, s):
    """Facture préparée en brouillon depuis la page Facturation : enregistrée, sans numéro, rien d'envoyé."""
    p = s.page
    s.connecter()
    s.aller('/facturation')
    p.click('details.b55-new > summary')
    formulaire = p.locator('form[data-api="m5653/document/preparer"]')
    formulaire.locator('input[name=type][value=facture]').check()
    formulaire.locator('select[name=matter]').select_option(MATTERS[0][0])
    envoyer(p, 'm5653/document/preparer', formulaire.locator('button[type=submit]').click, 'la préparation du brouillon')
    s.aller('/facturation')
    with banc.desk() as d:
        docs = [dict(r) for r in d.db.execute('SELECT * FROM b53_documents')]
    verifier(len(docs) == 1, '%d document(s) financier(s) au lieu d’un' % len(docs))
    doc = docs[0]
    verifier(doc['kind'] == 'facture' and doc['matter'] == MATTERS[0][0] and doc['state'] == 'brouillon',
             'le document n’est pas une facture en brouillon du dossier : %s/%s/%s' % (doc['kind'], doc['matter'], doc['state']))
    verifier(not str(doc.get('number') or '').strip(), 'un numéro fiscal a été attribué à un brouillon')
    verifier(not any(str(doc.get(k) or '').strip() for k in ('issue_date', 'issue_key', 'delivery_op', 'remote_status', 'approved_at')),
             'le brouillon porte une trace d’émission, d’approbation ou d’envoi')
    verifier(p.locator('#ax-main', has_text='Brouillon').count() >= 1, 'le brouillon n’apparaît pas sur la page après rechargement')
    s.propre('facture en brouillon')


def p02f_livrable(banc, s):
    """Document du registre ouvert depuis la liste, puis téléchargé : octets identiques au fichier du dossier."""
    p = s.page
    doc = banc.semer_livrable()
    s.connecter()
    s.aller('/livrables')
    lien = p.locator('#l89-liste a[href*="/livrables/%s"]' % doc['document_id']).first
    verifier(lien.count() == 1, 'le document fictif n’est pas dans la liste du registre')
    with p.expect_navigation():
        lien.click()
    attendre_calme(p)
    verifier(p.locator('h1', has_text='Contrat ' + MATTERS[0][1]).count() == 1, 'la page du document ne s’ouvre pas')
    with p.expect_download() as attendu:
        p.locator('a.ax-btn', has_text='Télécharger').click()
    telechargement = attendu.value
    brut = Path(telechargement.path()).read_bytes()
    verifier(hashlib.sha256(brut).hexdigest() == doc['sha256'], 'le fichier téléchargé diffère du document du dossier (%d octets)' % len(brut))
    verifier(telechargement.suggested_filename.endswith('.docx'), 'nom de fichier téléchargé inattendu : %s' % telechargement.suggested_filename)
    s.propre('ouverture et téléchargement')


def _liens_du_menu(s):
    """Pages du menu latéral et de « Toutes les fonctions », sans les liens qui déconnectent, téléchargent ou sortent du banc."""
    p, base = s.page, s.banc.url
    liens = set()
    for chemin, selecteur in (('/aujourdhui', 'aside a[href]'), ('/toutes-les-fonctions', 'aside a[href], #ax-main a[href]')):
        s.aller(chemin)
        for href in p.eval_on_selector_all(selecteur, 'els => els.map(e => e.href)'):
            href = href.split('#', 1)[0]
            if not href.startswith(base + '/') or re.search(r'/(deconnexion|logout|api440|api/|static/|live/)', href[len(base):]):
                continue
            liens.add(href[len(base):])
    return sorted(liens)


def p02g_menu(banc, s):
    """Tour du menu : chaque page se charge (HTTP 200) sans erreur JavaScript, sans erreur CSP et sans requête externe."""
    s.connecter()
    s.propre('Aujourd’hui')
    pages = _liens_du_menu(s)
    verifier(len(pages) >= 10, 'menu trop court : %d page(s)' % len(pages))
    rang, tranches = getattr(banc, 'tranche', (1, 1))      # 5.6.103 (lot 0) : « P02g@2/4 » ne parcourt qu'un quart des pages, en même temps que les autres
    pages = pages[rang - 1::tranches]
    fautes = []
    for chemin in pages:
        reponse = s.aller(chemin)
        if reponse is None or reponse.status != 200:
            fautes.append('%s : HTTP %s' % (chemin, reponse.status if reponse else '?'))
        try:
            s.propre(chemin)
        except Echec as ex:
            fautes.append(str(ex))
    verifier(not fautes, '%d page(s) en défaut sur %d : %s' % (len(fautes), len(pages), ' || '.join(fautes[:8])))
    print('    %d pages du menu parcourues' % len(pages))


# Relevé du son joué (tampon audio ou média blob:), injecté avant les scripts de la page.
AUDIO_JS = """(() => {
  window.__bancAudio = [];
  const start = AudioBufferSourceNode.prototype.start;
  AudioBufferSourceNode.prototype.start = function (...a) {
    try { const b = this.buffer; let m = 0; if (b) for (let c = 0; c < b.numberOfChannels; c++) { const d = b.getChannelData(c); for (let i = 0; i < d.length; i++) m = Math.max(m, Math.abs(d[i])); }
          window.__bancAudio.push({type: 'buffer', samples: b ? b.length : 0, peak: m}); } catch (e) {}
    return start.apply(this, a);
  };
  const play = HTMLMediaElement.prototype.play;
  HTMLMediaElement.prototype.play = function (...a) { window.__bancAudio.push({type: 'media', src: String(this.currentSrc || this.src).slice(0, 20)}); return play.apply(this, a); };
})();"""


def p02h_charge_voix(banc, s):
    """Page Charge du serveur (les travaux exécutés y figurent) ; page Voix ; lecture Brindille si le lot voix a livré ses fichiers."""
    p = s.page
    doc = banc.semer_livrable()
    s.connecter()
    _proposition(s, doc)
    banc.travailler()
    s.aller('/parametres?rubrique=poste')
    section = p.locator('#charge5693')
    verifier(section.count() == 1, 'section Charge du serveur absente')
    repli = p.locator('details:has(#charge5693) > summary')
    if repli.count() and not section.is_visible():
        repli.first.click()                    # rubrique repliée par défaut : la dépliée comme l'utilisateur
    verifier(section.is_visible(), 'la section Charge du serveur ne s’affiche pas')
    lignes = section.locator('table:has(caption:has-text("Travaux créés")) tbody tr').all_inner_texts()
    verifier(any(re.search(r'\t[1-9]\d*\t', '\t' + l.replace('\n', '\t') + '\t') for l in lignes),
             'le travail exécuté pendant le parcours n’apparaît pas dans « Travaux créés » : %s' % lignes[:5])
    s.propre('Charge du serveur')
    reponse = s.aller('/parametres?rubrique=voix')
    verifier(reponse is not None and reponse.status == 200, 'page Voix indisponible')
    s.propre('Voix')
    if not (ROOT / 'agent' / 'static' / 'brindille' / 'tts.js').is_file():
        print('    lecture Brindille ignorée : le lot voix n’a pas livré agent/static/brindille/')
        return
    page = s.context.new_page()
    page.add_init_script(AUDIO_JS)
    page.on('pageerror', s._erreur_js)
    page.on('console', s._console)
    page.goto(banc.url + '/parametres?rubrique=voix', wait_until='load')
    attendre_calme(page)
    verifier(page.locator('input[value=brindille], option[value=brindille]').count() >= 1, 'Brindille n’est pas proposée sur la page Voix')
    essai = page.locator('[data-v94-ecouter]')
    if not essai.count():
        essai = page.get_by_role('button', name=re.compile(r'(Essayer|Écouter|Tester)', re.I))
    verifier(essai.count() >= 1, 'aucun bouton d’essai d’écoute sur la page Voix')
    deplier(page, essai.first)   # 5.6.128 (P12) : « Installer la voix » ouverte en tête ; la section de l'essai est repliée
    essai.first.click()
    # Son joué (tampon ou média blob:), ou fin de l'essai signalée par la page (voix utilisée, ou erreur)
    # Attente par relevés successifs : ``wait_for_function`` évalue une chaîne, ce que la CSP de la page refuse (pas de 'unsafe-eval').
    fin = time.monotonic() + 180 * _facteur_delai()
    while time.monotonic() < fin and not page.evaluate('() => (window.__bancAudio || []).some(a => a.type === "media" || a.peak > 0) || '
                                                       '!!document.querySelector("[data-v94-etat][data-v94-voix], [data-v94-etat][data-v94-erreur]")'):
        page.wait_for_timeout(250)
    page.wait_for_timeout(500)
    joues = page.evaluate('window.__bancAudio')
    etat = page.evaluate('(() => { const n = document.querySelector("[data-v94-etat]"); return n ? Object.assign({}, n.dataset) : {}; })()')
    verifier(not etat.get('v94Erreur'), 'la lecture Brindille a échoué : %s' % etat.get('v94Erreur'))
    verifier(etat.get('v94Voix', 'brindille') == 'brindille', 'la lecture n’a pas été faite par Brindille mais par « %s »' % etat.get('v94Voix'))
    verifier(any((a.get('type') == 'buffer' and a.get('samples', 0) > 0 and a.get('peak', 0) > 0.001) or (a.get('type') == 'media' and a.get('src', '').startswith('blob:'))
                 for a in joues), 'la lecture Brindille n’a produit aucun son : %s' % joues[:3])
    page.close()
    s.propre('lecture Brindille')


def _jour_du_cabinet():
    """5.6.99 : date du jour à Paris (fuseau du banc), quelle que soit l'heure de la machine."""
    from datetime import datetime
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo('Europe/Paris')).date()


def _semis5695():
    """Semis fictifs de la mesure d'Aujourd'hui (``scripts/mesure-aujourdhui.py``) : mêmes tables, mêmes colonnes."""
    import importlib.util
    spec = importlib.util.spec_from_file_location('mesure_aujourdhui5695', ROOT / 'scripts' / 'mesure-aujourdhui.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _nombre5695(p, rubrique):
    texte = p.locator('#ax95-zone li[data-rubrique="%s"] .ax95-nombre' % rubrique).inner_text().strip()
    return int(texte) if texte.isdigit() else None


CACHE5695 = """(hidden) => { Object.defineProperty(document, 'hidden', {configurable: true, get: () => hidden});
                         document.dispatchEvent(new Event('visibilitychange')); }"""


def p95a_actuellement(banc, s):
    """5.6.95 (A01, A02) : encadré « Actuellement » en tête d'Aujourd'hui ; réponse 304 quand rien ne change, 200 et nombre à jour sinon ;
    Arrêter / Reprendre mémorisé ; mise à jour toutes les 60 s, suspendue onglet caché (horloge simulée) ; Écouter puis Arrêter la lecture."""
    from datetime import datetime, timedelta, timezone
    semis = _semis5695()
    maintenant = datetime.now(timezone.utc)
    banc.semer_livrable()
    with banc.desk() as d:
        semis.schemas(d)
        semis.evenement(d, 'banc-ev1', 'Audience fictive de mise en état', maintenant + timedelta(hours=3), matter='DOS-001')
        semis.tache(d, 'banc-t1', 'Relire les conclusions fictives du dossier DURAND contre MARTIN, version longue pour vérifier la troncature du titre',
                    maintenant.date().isoformat(), 'DOS-001')
        semis.courriel(d, 'banc-m1', 'Demande de pièces complémentaires', 'DOS-002')
        d.db.commit()
    p = s.page
    p.clock.install()                          # horloge simulée : les 60 s du rafraîchissement sont avancées sans attendre
    appels = []
    p.on('request', lambda r: appels.append(r.url) if '/actuellement/etat' in r.url else None)
    s.connecter()
    boite = p.locator('#ax95-actuellement')
    verifier(boite.count() == 1, 'encadré « Actuellement » absent d’Aujourd’hui')
    haut, travail = boite.bounding_box(), p.locator('#a89-travail').bounding_box()
    verifier(haut and travail and haut['y'] < travail['y'], 'l’encadré n’est pas en tête de la page (avant Travail préparé)')
    verifier(p.locator('#ax95-zone li[data-rubrique]').count() == 8, 'l’encadré n’a pas ses 8 rubriques')
    nombres = {r: _nombre5695(p, r) for r in ('agenda', 'taches', 'courriels', 'documents')}
    verifier(nombres == {'agenda': 1, 'taches': 1, 'courriels': 1, 'documents': 1}, 'nombres inattendus : %s' % nombres)
    if getattr(banc, 'sortie', None):
        boite.screenshot(path=str(Path(banc.sortie) / 'P95a-actuellement.png'))
        p.emulate_media(color_scheme='dark')
        boite.screenshot(path=str(Path(banc.sortie) / 'P95a-actuellement-sombre.png'))
        p.emulate_media(color_scheme='light')
    s.propre('encadré affiché')
    # Actualiser sans changement : 304, la zone n'est pas remplacée
    with p.expect_response(lambda r: '/actuellement/etat' in r.url) as attendu:
        p.click('[data-ax95="actualiser"]')
    verifier(attendu.value.status == 304, 'sans changement, la mise à jour n’a pas répondu 304 (HTTP %d)' % attendu.value.status)
    # Une donnée change : 200, nombre à jour sans recharger la page
    with banc.desk() as d:
        semis.courriel(d, 'banc-m2', 'Relance fictive du confrère', 'DOS-003')
        d.db.commit()
    with p.expect_response(lambda r: '/actuellement/etat' in r.url) as attendu:
        p.click('[data-ax95="actualiser"]')
    verifier(attendu.value.status == 200, 'après un nouveau courriel, la mise à jour a répondu %d' % attendu.value.status)
    p.wait_for_timeout(200)
    verifier(_nombre5695(p, 'courriels') == 2, 'le nombre de courriels n’a pas été mis à jour sans rechargement')
    s.propre('Actualiser')
    # Mise à jour automatique : une requête après 60 s ; aucune tant que l'onglet est caché ; une au retour
    avant = len(appels)
    p.clock.run_for(61000)
    p.wait_for_timeout(400)
    verifier(len(appels) == avant + 1, 'la mise à jour automatique n’a pas eu lieu après 60 s (%d requête(s))' % (len(appels) - avant))
    p.evaluate(CACHE5695, True)
    avant = len(appels)
    p.clock.run_for(300000)
    p.wait_for_timeout(400)
    verifier(len(appels) == avant, 'des mises à jour ont eu lieu onglet caché (%d)' % (len(appels) - avant))
    p.evaluate(CACHE5695, False)
    p.wait_for_timeout(400)
    verifier(len(appels) == avant + 1, 'au retour sur l’onglet, pas de mise à jour immédiate')
    s.propre('mise à jour automatique')
    # Arrêter / Reprendre : mémorisé pour la personne
    with p.expect_response(lambda r: '/actuellement/auto' in r.url) as attendu:
        p.click('[data-ax95="auto"]')
    verifier(attendu.value.ok and attendu.value.json().get('auto') is False, 'l’arrêt de la mise à jour est refusé')
    avant = len(appels)
    p.clock.run_for(180000)
    p.wait_for_timeout(400)
    verifier(len(appels) == avant, 'mise à jour automatique malgré l’arrêt')
    s.aller('/aujourdhui')
    verifier(p.locator('#ax95-actuellement').get_attribute('data-auto') == '0', 'l’arrêt n’est pas mémorisé après rechargement')
    verifier(p.locator('[data-ax95="auto"]').get_attribute('aria-pressed') == 'true', 'le bouton n’indique pas l’arrêt')
    with p.expect_response(lambda r: '/actuellement/auto' in r.url) as attendu:
        p.click('[data-ax95="auto"]')
    verifier(attendu.value.json().get('auto') is True, 'la reprise est refusée')
    s.propre('Arrêter / Reprendre')
    # Écouter : le texte de l'encadré part à la préparation de la voix commune (abréviations développées) ; Arrêter la lecture
    verifier(not p.locator('[data-ax95="taire"]').is_visible(), '« Arrêter la lecture » est affiché alors que rien n’est lu')
    with p.expect_request(lambda r: '/voix/preparer' in r.url and r.method == 'POST') as demande:
        p.click('[data-ax95="ecouter"]')
    corps = json.loads(demande.value.post_data or '{}')
    verifier(str(corps.get('text', '')).startswith('Actuellement, à '), 'Écouter n’envoie pas le texte de l’encadré : %r' % str(corps.get('text', ''))[:80])
    verifier(p.locator('[data-ax95="taire"]').is_visible(), 'le bouton « Arrêter la lecture » n’apparaît pas pendant la lecture')
    p.click('[data-ax95="taire"]')
    verifier(p.locator('[data-ax95="ecouter"]').is_visible(), 'le bouton Écouter ne revient pas après l’arrêt de la lecture')
    p.wait_for_timeout(500)
    s.propre('Écouter et Arrêter la lecture')
    with banc.desk() as d:
        verifier(not d.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('pending','running')").fetchone()[0], 'un bouton de l’encadré a mis un travail en file')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé pendant le parcours de l’encadré (%d)' % banc.modele.nombre())


def p95b_personnaliser(banc, s):
    """5.6.95 (A04) : « Personnaliser cette page » : case et nom sur la même ligne, Monter et Descendre juste après le nom ; Monter au clavier
    change l'ordre ; l'encadré « Actuellement » décoché puis enregistré n'est plus affiché. A03 : la veille juridique, ouverte par défaut,
    est repliée puis dépliée ; chaque état est enregistré pour la personne et retrouvé après rechargement, son contenu n'est jamais retiré."""
    p = s.page
    s.connecter()
    pli = 'details[data-pli="veille"]'
    verifier(p.locator(pli).count() == 1 and p.locator(pli).get_attribute('open') is not None, 'la veille juridique n’est pas ouverte par défaut')
    verifier(p.locator(pli + ' #c5632-veille').is_visible(), 'contenu de la veille invisible alors que le bloc est ouvert')
    for ouvert in (False, True):
        with p.expect_response(lambda r: '/actuellement/plis' in r.url) as attendu:
            p.click(pli + ' > summary')
        verifier(attendu.value.ok and attendu.value.json().get('ouvert') is ouvert, 'l’état du pli est refusé (%s)' % ('ouvert' if ouvert else 'replié'))
        if not ouvert and getattr(banc, 'sortie', None):
            p.locator(pli).screenshot(path=str(Path(banc.sortie) / 'P95b-veille-repliee.png'))
        s.aller('/aujourdhui')
        verifier((p.locator(pli).get_attribute('open') is not None) is ouvert, 'l’état %s du pli n’est pas retrouvé après rechargement' % ('ouvert' if ouvert else 'replié'))
        verifier(p.locator(pli + ' #c5632-veille').count() == 1, 'replier a retiré le contenu de la veille')
        verifier(p.locator(pli + ' #c5632-veille').is_visible() is ouvert, 'visibilité du contenu incohérente avec l’état du pli')
    s.propre('plis d’Aujourd’hui')
    p.click('#t88-panel > summary')
    lignes = p.locator('#t88-list > li')
    verifier(lignes.count() >= 10, 'liste des blocs incomplète')
    for i in range(lignes.count()):
        li = lignes.nth(i)
        case, nom, monter = li.locator('input[type=checkbox]').bounding_box(), li.locator('.t95-nom').bounding_box(), li.locator('[data-t88-move="-1"]').bounding_box()
        verifier(abs((case['y'] + case['height'] / 2) - (nom['y'] + nom['height'] / 2)) < 6, 'case et libellé décalés (ligne %d)' % (i + 1))
        verifier(case['x'] < nom['x'] and monter['x'] - (nom['x'] + nom['width']) < 260, 'Monter est loin du libellé (ligne %d)' % (i + 1))
    if getattr(banc, 'sortie', None):
        p.locator('#t88-panel').screenshot(path=str(Path(banc.sortie) / 'P95b-personnaliser.png'))
    p.locator('#t88-list > li[data-bloc="routines"] [data-t88-move="-1"]').focus()
    p.keyboard.press('Enter')
    verifier(p.locator('#t88-list > li').first.get_attribute('data-bloc') == 'routines', 'Monter au clavier ne change pas l’ordre')
    p.locator('#t88-list > li[data-bloc="actuellement"] input[type=checkbox]').uncheck()
    envoyer(p, 'tableau/enregistrer', lambda: p.click('#t88-panel form[data-api="m5688/tableau/enregistrer"] button[type=submit]'), 'l’enregistrement de la page')
    verifier(p.locator('#ax95-actuellement').count() == 0, 'l’encadré masqué s’affiche encore')
    s.propre('Personnaliser')


def p96k_mistral(banc, s):
    """5.6.96 (lot mistral, A01-A02) : carte « Mistral · clé Studio » dans Modèles d'IA. « Tester la connexion » vise sa propre route depuis le
    formulaire d'enregistrement ; une clé mal formée est refusée sur le serveur AVANT tout appel réseau (aucun appel à Mistral dans ce
    parcours), sans rechargement : la saisie reste en place. État « À connecter », quota « Non fourni », champ atteignable au clavier."""
    p = s.page
    s.connecter()
    s.aller('/ia-externe')
    # 5.6.122 (PT1-PT4) : Modèles d'IA rangé en sections repliables ; la carte est dans l'une d'elles
    p.evaluate("(sel) => { const n = document.querySelector(sel); let d = n && n.closest('details'); while (d) { d.open = true; "
               "d = d.parentElement && d.parentElement.closest('details'); } }", '#k96-mistral')
    carte = p.locator('#k96-mistral')
    verifier(carte.count() == 1 and carte.is_visible(), 'carte Mistral absente de Modèles d’IA')
    verifier('État : À connecter' in carte.inner_text() and 'Quota restant : Non fourni' in carte.inner_text(), 'état ou quota de la carte Mistral illisible')
    champ = carte.locator('input[name="cle"]')
    champ.focus()
    verifier(p.evaluate('document.activeElement && document.activeElement.name') == 'cle', 'champ de la clé hors d’atteinte au clavier')
    champ.fill('court')
    with p.expect_response(lambda r: '/m5682/mistral/tester' in r.url) as attendu:
        carte.locator('button[data-api="m5682/mistral/tester"]').click()
    verifier(attendu.value.status == 400 and attendu.value.json().get('error') == 'secret_fournisseur_invalide', 'clé mal formée non refusée par le serveur')
    p.wait_for_timeout(800)
    verifier(champ.input_value() == 'court', 'la page a été rechargée : la saisie est perdue')
    s.erreurs[:] = [x for x in s.erreurs if 'status of 400' not in x]      # refus attendu ci-dessus (le navigateur le note en console)
    if getattr(banc, 'sortie', None):
        carte.screenshot(path=str(Path(banc.sortie) / 'P96k-mistral.png'))
    s.propre('carte Mistral')



class _FauxOpenWeather96:
    """5.6.96 (lot accueil) : faux OpenWeather du banc, dans le processus du serveur de test (``meteo5696.HTTP_FACTORY``) : aucun appel réseau, clé fictive."""

    def __init__(self):
        self.appels = []

    def request(self, method, url, data=None, headers=None, limit=None):
        from datetime import datetime, timezone
        from urllib.parse import urlsplit
        self.appels.append(url)
        if urlsplit(url).path == '/geo/1.0/direct':
            return json.dumps([{'name': 'Valbrune', 'lat': 45.1234, 'lon': 4.5678, 'country': 'FR', 'state': 'Région fictive'}]).encode()
        t0 = int(datetime.now(timezone.utc).timestamp()) // 10800 * 10800
        codes = (800, 500, 803, 601, 211, 211)
        liste = [{'dt': t0 + i * 10800, 'main': {'temp_min': 4 + i // 8, 'temp_max': 9 + i // 8}, 'weather': [{'id': codes[i // 8]}]} for i in range(44)]
        return json.dumps({'cod': '200', 'list': liste}).encode()


def _accueil96(banc, meteo=True):
    """Semis du lot accueil : prénom du compte, une échéance à vérifier, une échéance confirmée du jour, un document préparé, météo réglée (faux service)."""
    from datetime import date, timedelta
    from agent import assistant567, meteo5696
    semis = _semis5695()
    banc.semer_livrable()
    faux = _FauxOpenWeather96()
    meteo5696.HTTP_FACTORY = lambda base: faux
    meteo5696.vider_cache()
    with banc.desk() as d:
        semis.schemas(d)
        jour = _jour_du_cabinet()   # 5.6.99 : la recette GitHub tourne en UTC ; entre 0 h et 1 h à Paris, date.today() donnait la veille
        semis.echeance(d, 'banc-ech-verifier', 'DOS-001', (jour + timedelta(days=3)).isoformat(), 'a_confirmer')
        semis.echeance(d, 'banc-ech-confirmee', 'DOS-002', jour.isoformat(), 'confirmee')
        d.db.commit()
        assistant567.save_profile(d, {'prenom': 'Claire'}, 'cabinet')
        if meteo:
            meteo5696.tester_cle(d, 'cabinet', 'cle-de-banc-fictive-0001')
            meteo5696.choisir_lieu(d, 'cabinet', {'ville': 'Valbrune', 'pays': 'FR', 'latitude': 45.123, 'longitude': 4.567})
            meteo5696.activer(d, 'cabinet', True)
    faux.appels.clear()
    return faux


def _sans_recouvrement(a, b):
    return a['x'] + a['width'] <= b['x'] or b['x'] + b['width'] <= a['x'] or a['y'] + a['height'] <= b['y'] or b['y'] + b['height'] <= a['y']


def p96f1_accueil(banc, s):
    """5.6.96 (lot accueil, I01, F01, F02, F04) : en-tête « Bonjour Claire, nous sommes le…, il est… » ; carte météo chargée après l'affichage (faux
    OpenWeather), à droite sans couvrir aucun bouton, sous la salutation en largeur réduite ; ordre Actuellement → rang (2 parts / 1 part) → Travail
    préparé ; « Actuellement » en deux colonnes de quatre lignes à 1920 × 950 ; Ma journée : échéance confirmée seule ; carte masquée par la personne,
    plus rien de chargé ; 125 %, mobile et mode sombre sans défilement horizontal."""
    from agent import meteo5696
    faux = _accueil96(banc)
    try:
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 950})
        s.connecter()
        p.wait_for_selector('[data-f96-meteo][data-statut="ok"]', timeout=10000)
        bandeau = p.locator('#f96-bandeau').inner_text()
        verifier(re.match(r'^(Bonjour|Bon après-midi|Bonsoir) Claire, nous sommes le .+, il est \d{1,2} h \d{2}\.$', bandeau), 'bandeau inattendu : %r' % bandeau)
        verifier(len([u for u in faux.appels if '/data/2.5/forecast' in u]) == 1, 'la météo n’a pas été demandée une seule fois : %s' % len(faux.appels))
        carte = p.locator('#f96-meteo').bounding_box()
        for bouton in ('#a92-pause', '.a89-mission'):
            boite = p.locator(bouton).bounding_box()
            verifier(boite and _sans_recouvrement(carte, boite), 'la carte météo recouvre %s' % bouton)
        verifier(carte['x'] > 960 and carte['y'] < 300, 'la carte météo n’est pas à droite de l’en-tête : %s' % carte)
        verifier('Données météo fournies par OpenWeather' in p.locator('#f96-meteo').inner_text(), 'attribution absente')
        # 5.6.120 : l'icône du jour est visible (au moins 30 px) et en couleur (les parties colorées ont un remplissage ou un trait non gris)
        icone = p.locator('#f96-meteo .f96-meteo-jour .f96-icone')
        boite_icone = icone.bounding_box() if icone.count() else None
        verifier(boite_icone and boite_icone['width'] >= 30 and boite_icone['height'] >= 30, 'icône météo du jour absente ou trop petite : %s' % boite_icone)
        couleurs = icone.evaluate("s => [...s.querySelectorAll('[class]')].map(n => getComputedStyle(n).fill + ' ' + getComputedStyle(n).stroke)")
        verifier(any(any(int(x) for x in re.findall(r'\d+', c)[:3]) and len(set(re.findall(r'\d+', c)[:3])) > 1 for c in couleurs), 'icône météo sans couleur : %s' % couleurs)
        if getattr(banc, 'sortie', None):
            p.locator('#f96-meteo').screenshot(path=str(Path(banc.sortie) / 'P96F1-meteo.png'))
        ys = [p.locator(sel).bounding_box()['y'] for sel in ('#ax95-actuellement', '.f96-rang', '#a89-travail')]
        verifier(ys == sorted(ys), 'ordre des zones inattendu : %s' % ys)
        # 5.6.98 : la colonne de gauche du rang porte les routines puis « À décider » ; c'est elle qui fait face à « Ma journée »
        gauche = p.locator('.f96-rang > .f98-gauche').bounding_box()
        # 5.6.120 : la colonne de droite peut commencer par « Situation du cabinet » (au-dessus de « Ma journée ») : c'est elle qui fait face
        droite = (p.locator('.f96-rang > .f120-droite') if p.locator('.f96-rang > .f120-droite').count() else p.locator('.f96-journee')).bounding_box()
        verifier(gauche and 1.6 < gauche['width'] / droite['width'] < 2.4 and abs(gauche['y'] - droite['y']) < 40, 'rang non réparti en 2/1 : %s / %s' % (gauche, droite))
        decider = p.locator('#f96-decider').bounding_box()
        verifier(decider and abs(decider['x'] - gauche['x']) < 2 and decider['y'] > gauche['y'], '« À décider » hors de la colonne de gauche, sous les routines : %s' % decider)
        xs = p.eval_on_selector_all('#ax95-zone li[data-rubrique]', 'l => l.map(e => Math.round(e.getBoundingClientRect().x))')
        verifier(len(xs) == 8 and len(set(xs[:4])) == 1 and len(set(xs[4:])) == 1 and xs[4] > xs[0], '« Actuellement » n’est pas en deux colonnes de quatre : %s' % xs)
        # 5.6.100 (lot E) : les échéances confirmées proches sont aussi dans le rang ; la date à vérifier y figure, ou, si elle n'entre pas dans
        # les premières lignes, elle est dite à part avec son lien, jamais cachée
        a_part = p.locator('#f96-lignes-zone .f100-a-verifier a')
        verifier(p.locator('#f96-lignes-zone a[data-f96-action="echeance"][data-f96-cle="banc-ech-verifier"]').count() == 1
                 or (a_part.count() == 1 and a_part.first.inner_text().startswith('1 date')), 'l’échéance à vérifier n’est pas dans le rang')
        journee = p.locator('.f96-echeances-jour').inner_text()
        verifier('banc-ech-verifier' not in p.locator('.f96-echeances-jour').inner_html() and p.locator('.f96-echeances a').count() == 1, 'Ma journée : %r' % journee)
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / 'P96F1-aujourdhui-1920.png'))
            p.emulate_media(color_scheme='dark')
            p.locator('.f96-tete').screenshot(path=str(Path(banc.sortie) / 'P96F1-entete-sombre.png'))
            p.emulate_media(color_scheme='light')
        s.propre('en-tête et rang à 1920 × 950')
        largeur = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'
        for vue, nom in (({'width': 1536, 'height': 760}, '125 %'), ({'width': 390, 'height': 844}, 'mobile')):
            p.set_viewport_size(vue)
            p.wait_for_timeout(200)
            verifier(p.evaluate(largeur), 'défilement horizontal en %s' % nom)
        b, c = p.locator('#f96-bandeau').bounding_box(), p.locator('#f96-meteo').bounding_box()
        verifier(c['y'] > b['y'] and _sans_recouvrement(c, p.locator('#a92-pause').bounding_box()), 'mobile : la carte n’est pas sous la salutation ou couvre la pause')
        p.set_viewport_size({'width': 1920, 'height': 950})
        # Masquer la carte : rien n'est plus chargé, même après rechargement
        p.click('#f96-meteo summary')
        with p.expect_response(lambda r: '/accueil/options' in r.url) as attendu:
            p.click('[data-f96-masquer]')
        verifier(attendu.value.ok, 'masquer la carte est refusé')
        try:   # 5.6.126 (essai 3) : la page retire la carte après la réponse ; on attend ce retrait au lieu de le lire à l'instant même
            p.locator('#f96-meteo').wait_for(state='detached', timeout=5000)
        except Exception:   # noqa: BLE001 — le constat ci-dessous dit l'échec
            pass
        verifier(p.locator('#f96-meteo').count() == 0, 'la carte reste affichée')
        demandes = []
        p.on('request', lambda r: demandes.append(r.url) if '/accueil/meteo' in r.url else None)
        s.aller('/aujourdhui')
        verifier(p.locator('[data-f96-meteo]').count() == 0 and not demandes, 'carte masquée encore chargée : %s' % demandes)
        s.propre('carte masquée')
        verifier(banc.modele.nombre() == 0, 'le modèle a été appelé sur Aujourd’hui (%d)' % banc.modele.nombre())
    finally:
        meteo5696.HTTP_FACTORY = None
        meteo5696.vider_cache()


def p96f2_fenetre(banc, s):
    """5.6.96 (lot accueil, I02) : une action d'Aujourd'hui s'ouvre en fenêtre flottante (<dialog>) depuis le fragment serveur ; titre, Fermer et
    Plein écran visibles sans défiler ; Échap ferme et rend le focus au bouton d'origine, sans recharger la page ; une saisie non enregistrée
    déclenche le choix Rester / Fermer sans enregistrer ; sur mobile, plein écran d'emblée."""
    from agent import meteo5696
    _accueil96(banc, meteo=False)
    try:
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 950})
        s.connecter()
        p.evaluate('window.__f96_page = 1')                   # marque : un rechargement de la page l'effacerait
        bouton = p.locator('#f96-lignes-zone a[data-f96-action="echeance"][data-f96-cle="banc-ech-verifier"]')   # 5.6.100 : l'échéance confirmée est aussi dans le rang
        bouton.click()
        fenetre = p.locator('dialog.f96-fenetre[open]')
        fenetre.wait_for(timeout=5000)
        p.wait_for_selector('dialog.f96-fenetre .f96-echeance', timeout=5000)
        verifier('à vérifier' in fenetre.inner_text(), 'la fenêtre ne dit pas que la date est à vérifier')
        for sel in ('.f96-fenetre-titre', '.f96-fenetre-fermer', '.f96-fenetre-taille'):
            boite = fenetre.locator(sel).bounding_box()
            verifier(boite and boite['y'] >= 0 and boite['y'] + boite['height'] <= 950, '%s hors de la vue' % sel)
        fenetre.locator('.f96-fenetre-taille').click()
        verifier(abs(fenetre.bounding_box()['width'] - 1920) < 2, 'Plein écran n’occupe pas toute la largeur')
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / 'P96F2-fenetre-echeance.png'))
        p.keyboard.press('Escape')
        verifier(p.locator('dialog.f96-fenetre[open]').count() == 0, 'Échap ne ferme pas la fenêtre')
        verifier(p.evaluate('document.activeElement && document.activeElement.getAttribute("data-f96-cle")') == 'banc-ech-verifier', 'le focus n’est pas rendu au bouton d’origine')
        verifier(p.evaluate('window.__f96_page') == 1, 'la page Aujourd’hui a été rechargée')
        s.propre('fenêtre d’une échéance')
        # Document : même détail que la page complète ; saisie non enregistrée → choix explicite
        p.locator('#a89-travail a[data-f96-action="document"]:visible').first.click()
        p.wait_for_selector('dialog.f96-fenetre[open] .l89-detail', timeout=10000)
        fenetre.locator('details.l89-ia > summary').click()
        fenetre.locator('details.l89-ia textarea[name=instruction]').fill('Consigne fictive non envoyée')
        p.keyboard.press('Escape')
        verifier(fenetre.locator('.f96-quitter').is_visible(), 'aucune question avant de perdre la saisie')
        fenetre.locator('.f96-q-rester').click()
        verifier(p.locator('dialog.f96-fenetre[open]').count() == 1, '« Rester » a fermé la fenêtre')
        fenetre.locator('.f96-fenetre-fermer').click()
        fenetre.locator('.f96-q-abandon').click()
        verifier(p.locator('dialog.f96-fenetre[open]').count() == 0, '« Fermer sans enregistrer » ne ferme pas')
        with banc.desk() as d:
            verifier(not d.db.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('pending','running')").fetchone()[0], 'la fenêtre a mis un travail en file')
        s.propre('fenêtre d’un document')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.locator('#f96-lignes-zone a[data-f96-action="echeance"][data-f96-cle="banc-ech-verifier"]').click()
        p.wait_for_selector('dialog.f96-fenetre.f96-plein[open]', timeout=5000)
        p.keyboard.press('Escape')
        s.propre('fenêtre sur mobile')
        verifier(banc.modele.nombre() == 0, 'le modèle a été appelé (%d)' % banc.modele.nombre())
    finally:
        meteo5696.HTTP_FACTORY = None


def _semer_courriels96(banc):
    """5.6.96 (lot courriels) : deux courriels reçus, relevés par l'agent (état, rapport, fil), projetés comme le fait le collecteur ; option active."""
    from datetime import datetime, timedelta, timezone
    from email.message import EmailMessage
    from agent import integration
    from agent.common import digest
    from agent.mailbox import Mail
    from agent.state import State
    compte = '%s@%s' % (banc.config['mail']['username'], banc.config['mail']['host'])
    fils = []
    with banc.desk() as d:
        etat = State(d.c['state_dir'])
        for n, (dossier, client, objet) in enumerate((('DOS-001', 'DURAND', 'Demande de rendez-vous'), ('DOS-002', 'MARTIN', 'Pièces complémentaires'))):
            m = EmailMessage()
            m['From'], m['To'], m['Subject'], m['Message-ID'] = '%s <%s@example.test>' % (client, client.lower()), 'cabinet@example.test', objet, '<banc96-%d@example.test>' % n
            m.set_content('Bonjour Maître, message fictif.')
            mail = Mail(str(200 + n), '7', 'INBOX', set(), datetime.now(timezone.utc) - timedelta(hours=n + 1), m)
            cle = mail.key(compte)
            etat.set(cle, digest(compte + mail.mid), digest(compte + mail.root), 'observed', '')
            etat.report(cle, {'key': cle, 'subject': objet, 'sender': client.lower() + '@example.test', 'source_uid': mail.uid, 'source_mailbox': 'INBOX',
                              'received_at': mail.timestamp.isoformat(), 'matter': dossier, 'account_key': digest(compte)})
            fils.append(digest(compte + mail.root))
        etat.db.close()
        integration.sync_work_items(d)
        d.setting('courriels5696:vue_assistee', True)
    return fils


def p96c_courriels(banc, s):
    """5.6.96 (C02, I03, C07) : vue « À traiter avec le Pilote » à 1920 × 1080 puis en mobile : ouvrir, lire (messagerie absente : refus clair,
    aucune connexion), reporter (focus dans le champ), écarter (motif exigé près du champ), revenir à la liste filtrée. Rien n'est envoyé."""
    _semer_courriels96(banc)
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 1080})
    s.connecter()
    s.aller('/courriels?vue=assistante')
    # 5.6.102 (lot N) : « À relire » est un accès principal distinct ; la barre de Courriels garde Boîte de réception et « À traiter avec le Pilote »
    verifier(p.locator('.bx5625-tabs a').count() == 2, 'les deux onglets de Courriels ne sont pas affichés')
    verifier(p.locator('.bx5625-tabs a[aria-current=page]').inner_text().strip() == 'À traiter avec le Pilote', 'l’onglet « À traiter avec le Pilote » n’est pas le courant')
    verifier(p.locator('.cx96-ligne').count() == 2, 'la liste n’a pas ses deux fils')
    verifier('DURAND' in p.locator('.cx96-lignes').inner_text() or 'DOS-001' in p.locator('.cx96-lignes').inner_text(), 'le dossier n’est pas affiché')
    s.propre('liste')
    p.locator('.cx96-ligne').first.click()
    attendre_calme(p)
    verifier(p.locator('.cx96-detail h2').count() == 1, 'le détail du fil ne s’ouvre pas')
    p.locator('.cx96-pourquoi summary').click()
    p.locator('[data-cx96-lire="fil"]').click()
    zone = p.locator('[data-cx96-zone="fil"]')
    zone.filter(has_text='Messagerie non configurée').wait_for(timeout=10000)            # refus clair, sans connexion tentée
    verifier('Lecture' not in zone.inner_text(), 'la lecture du fil reste en attente')
    if getattr(banc, 'sortie', None):
        p.screenshot(path=str(Path(banc.sortie) / 'P96c-courriels-1920.png'))
    s.propre('lecture du fil')
    p.locator('.cx96-menu > summary').click()
    p.locator('.cx96-geste > summary', has_text='Reporter').click()
    p.wait_for_timeout(300)                    # l'événement « toggle » est asynchrone
    verifier(p.evaluate('document.activeElement && document.activeElement.name') == 'jusqua', 'le focus n’est pas dans le champ du report')
    from datetime import date, timedelta
    p.locator('.cx96-geste[open] input[name=jusqua]').fill((date.today() + timedelta(days=2)).isoformat() + 'T09:30')
    envoyer(p, '/courriels/decision', lambda: p.locator('.cx96-geste[open] button[type=submit]').click(), 'reporter')
    verifier(p.locator('.cx96-ligne').count() == 1, 'le fil reporté est resté dans « À traiter »')
    s.propre('report')
    p.locator('.cx96-ligne').first.click()
    attendre_calme(p)
    p.locator('.cx96-menu > summary').click()
    p.locator('.cx96-geste > summary', has_text='Écarter').click()
    p.wait_for_timeout(300)
    motif = p.locator('.cx96-geste[open] input[name=motif]')
    verifier(p.evaluate('document.activeElement && document.activeElement.name') == 'motif', 'le focus n’est pas dans le motif')
    p.locator('.cx96-geste[open] button[type=submit]').click()
    verifier(motif.get_attribute('aria-invalid') == 'true' or p.evaluate('!document.querySelector(".cx96-geste[open] input[name=motif]").checkValidity()'),
             'le motif vide n’est pas signalé au champ')
    motif.fill('Déjà traité par téléphone')
    envoyer(p, '/courriels/decision', lambda: p.locator('.cx96-geste[open] button[type=submit]').click(), 'écarter')
    verifier(p.locator('.cx96-ligne').count() == 0, 'le fil écarté est resté dans la liste')
    s.aller('/courriels?vue=assistante&filtre=reportes')
    verifier(p.locator('.cx96-ligne').count() == 1, 'le filtre « Reportés » ne retrouve pas le fil')
    p.locator('.cx96-ligne').first.click()
    attendre_calme(p)
    with p.expect_navigation():
        p.locator('a.ui89-retour').click()
    verifier('filtre=reportes' in p.url and 'fil=' not in p.url, 'le retour ne rend pas la liste filtrée : %s' % p.url)
    s.propre('retour à la liste')
    p.set_viewport_size({'width': 390, 'height': 844})
    p.locator('.cx96-ligne').first.click()
    attendre_calme(p)
    verifier(not p.locator('.cx96-liste').is_visible() and p.locator('.cx96-retour').is_visible(), 'petite largeur : le détail ne remplace pas la liste')
    if getattr(banc, 'sortie', None):
        p.screenshot(path=str(Path(banc.sortie) / 'P96c-courriels-mobile.png'))
    p.locator('.cx96-retour').click()
    attendre_calme(p)
    verifier(p.locator('.cx96-liste').is_visible(), 'petite largeur : « Retour à la liste » ne rend pas la liste')
    s.propre('mobile')
    with banc.desk() as d:
        verifier(d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='prepare_reply'").fetchone()[0] == 0, 'un travail de préparation a été créé sans demande')
        verifier(d.db.execute('SELECT COUNT(*) FROM courriels5696_evenements').fetchone()[0] == 2, 'décisions inattendues')


DANS_LA_VUE96 = """(sel) => { const n = document.querySelector(sel); if (!n || !n.getClientRects().length) return false;
    const r = n.getBoundingClientRect(), vv = window.visualViewport || {width: innerWidth, height: innerHeight, offsetTop: 0, offsetLeft: 0};
    if (r.width < 1 || r.height < 1 || r.top < vv.offsetTop - 1 || r.left < -1 || r.bottom > vv.offsetTop + vv.height + 1 || r.right > vv.width + 1) return false;
    const x = Math.min(r.left + r.width / 2, vv.width - 1), y = Math.min(r.top + r.height / 2, vv.offsetTop + vv.height - 1), e = document.elementFromPoint(x, y);
    return !!e && (e === n || n.contains(e) || e.contains(n)); }"""
SANS_DEFILEMENT_HORIZONTAL96 = 'document.scrollingElement.scrollWidth <= window.innerWidth + 1'


def _volet_visible96(p, lieu):
    """Champ, Envoyer, micro et Fermer visibles sans défiler, non recouverts ; le volet n'a pas fait défiler la page."""
    for sel, nom in (('#ws-ai-question', 'le champ Instruction'), ('#ws-ai-send', 'Envoyer'), ('#ws-ai-dock .dictation-bar .micro-button', 'le micro'),
                     ('#ws-ai-close', 'Fermer'), ('#ws-ai-titre', 'le titre')):
        verifier(p.evaluate(DANS_LA_VUE96, sel), '%s : %s hors de la vue ou recouvert' % (lieu, nom))
    verifier(p.evaluate(SANS_DEFILEMENT_HORIZONTAL96), '%s : défilement horizontal' % lieu)


def p96a_volet(banc, s):
    """5.6.96 (lot affichage, U01, U04, I04, I07) : volet de l'assistant à 1920 × 950 : dès le clic, champ, Envoyer, micro et Fermer visibles sans
    défiler, aussi avec un historique long ; un seul titre ; page non déplacée ; fond inerte, Tab reste dans le volet ; Échap ferme et rend le
    focus au lanceur ; Ctrl+Entrée envoie une seule fois ; brouillon gardé à la fermeture ; 125 %, 200 %, sombre et mobile (clavier logiciel
    simulé par une hauteur réduite) : Fermer, Envoyer et micro utilisables, aucun défilement horizontal."""
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 950})
    s.connecter()
    s.aller('/dossiers')
    p.evaluate('window.scrollTo(0, 120)')
    avant = p.evaluate('window.scrollY')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    p.wait_for_timeout(250)
    _volet_visible96(p, '1920 × 950')
    verifier(p.evaluate('document.activeElement && document.activeElement.id') == 'ws-ai-question', 'le focus n’est pas sur le champ Instruction à l’ouverture')
    verifier(p.evaluate('window.scrollY') == avant, 'l’ouverture du volet a fait défiler la page (%s → %s)' % (avant, p.evaluate('window.scrollY')))
    titre = p.locator('#ws-ai-titre').inner_text().strip()
    verifier(titre == 'Assistant AxiorHub', 'titre du volet inattendu : %r' % titre)
    verifier('Pilote · Pilote' not in p.locator('#ws-ai-dock').inner_text(), 'titre en double')
    verifier(p.evaluate('document.getElementById("ws-main") ? !!document.getElementById("ws-main").closest("[inert]") : true'), 'le fond de la page n’est pas inerte')
    verifier(p.locator('#ws-ai-portee-dossier').inner_text() == 'Aucun dossier', 'contexte affiché inattendu')
    for _ in range(40):                                                        # Tab et Maj+Tab : le focus ne sort jamais du volet
        p.keyboard.press('Tab')
        verifier(p.evaluate('document.getElementById("ws-ai-dock").contains(document.activeElement)'), 'Tab a fait sortir le focus du volet')
    for _ in range(5):
        p.keyboard.press('Shift+Tab')
        verifier(p.evaluate('document.getElementById("ws-ai-dock").contains(document.activeElement)'), 'Maj+Tab a fait sortir le focus du volet')
    # historique long : le fil défile, le composeur reste
    p.evaluate("""() => { for (let i = 0; i < 30; i++) window.axiorhubPilot.addTurn('Question fictive ' + i + ' sur le dossier DURAND contre MARTIN',
        'Réponse fictive ' + i + ' : ' + 'texte de la réponse, '.repeat(40), 'text'); }""")
    p.wait_for_timeout(100)
    _volet_visible96(p, 'historique long')
    verifier(p.evaluate('(() => { const b = document.querySelector("#ws-ai-dock .ws-ai-body"); return b.scrollHeight > b.clientHeight; })()'), 'le fil long ne défile pas dans sa zone')
    if getattr(banc, 'sortie', None):
        p.screenshot(path=str(Path(banc.sortie) / 'P96a-volet-1920x950.png'))
    s.propre('volet ouvert à 1920 × 950')
    # Ctrl+Entrée : un seul envoi, même touche maintenue (répétition)
    creations = []
    p.on('request', lambda r: creations.append(r.url) if '/m567/mission/create' in r.url and r.method == 'POST' else None)
    p.fill('#ws-ai-question', 'Résume la situation fictive du dossier DURAND.')
    p.focus('#ws-ai-question')
    p.keyboard.down('Control')
    p.keyboard.press('Enter')
    p.evaluate("""() => { const q = document.getElementById('ws-ai-question');
        for (let i = 0; i < 3; i++) q.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', ctrlKey: true, repeat: true, bubbles: true, cancelable: true})); }""")
    p.keyboard.up('Control')
    p.wait_for_timeout(1500)
    verifier(len(creations) == 1, 'Ctrl+Entrée a envoyé %d demande(s) au lieu d’une' % len(creations))
    # mode « Général » et recherche publique confirmée en un clic (contrat du lot discussion ; réponses du serveur simulées : aucune clé)
    corps = []

    def simuler(route):
        corps.append(json.loads(route.request.post_data or '{}'))
        premier = len(corps) == 1
        carte = {'id': '', 'kind': 'question', 'state': 'decision' if premier else 'answered', 'label': 'À décider' if premier else 'Répondu', 'conversation': True,
                 'instruction': corps[-1].get('instruction', ''), 'matter': '', 'matter_label': '', 'lignes': {}, 'context': {},
                 'exceptions': [{'code': 'recherche_publique_a_confirmer', 'message': 'Texte exact qui partirait : « bail commercial jurisprudence ».',
                                 'requete': 'bail commercial jurisprudence'}] if premier else [],
                 'plan': {'deliverable': 'Réponse dans le fil', 'steps': ['Répondre dans le fil'], 'restrictions': ['Aucun envoi']},
                 'result': {} if premier else {'text': 'Résultat fictif de la recherche publique.'}}
        route.fulfill(status=200, content_type='application/json', body=json.dumps(carte))
    p.route('**/api440/m567/mission/create', simuler)
    p.click('#ws-ai-general')
    verifier(p.get_attribute('#ws-ai-general', 'aria-pressed') == 'true', 'le bouton Général ne s’active pas')
    verifier('ni dossier' in p.locator('#ws-ai-portee-dossier').inner_text(), 'l’en-tête ne dit pas le mode Général')
    p.fill('#ws-ai-question', 'Quelle est la jurisprudence récente sur le bail commercial ?')
    p.click('#ws-ai-send')
    p.wait_for_selector('[data-recherche-confirmer]')
    verifier(len(corps) == 1 and corps[0].get('portee') == 'general', 'le mode Général n’est pas transmis : %s' % corps[:1])
    verifier(not corps[0].get('confirmer_recherche'), 'une confirmation est partie sans clic')
    p.click('[data-recherche-confirmer]')
    p.wait_for_timeout(600)
    verifier(len(corps) == 2 and corps[1].get('confirmer_recherche') == 'bail commercial jurisprudence', 'la confirmation ne renvoie pas le texte exact : %s' % corps[1:])
    p.unroute('**/api440/m567/mission/create')
    p.click('#ws-ai-general')
    # Échap : fermeture, focus rendu au lanceur, fond de nouveau actif, page à la même place
    p.fill('#ws-ai-question', 'Brouillon fictif à garder')
    p.keyboard.press('Escape')
    p.wait_for_selector('#ws-ai-dock', state='hidden')
    verifier(p.evaluate('document.activeElement && document.activeElement.id') == 'ws-ai-launcher', 'le focus n’est pas rendu au lanceur')
    verifier(not p.evaluate('!!document.querySelector("[inert]")'), 'le fond reste inerte après la fermeture')
    verifier(p.evaluate('window.scrollY') == avant, 'la page n’a pas retrouvé sa position')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    verifier(p.input_value('#ws-ai-question') == 'Brouillon fictif à garder', 'le brouillon est perdu à la réouverture')
    p.keyboard.press('Escape')
    s.propre('Ctrl+Entrée, Échap et brouillon')
    # agrandissement (fenêtre de 1920 × 950 à 125 % et 200 %) et mode sombre
    for vue, nom in (({'width': 1536, 'height': 760}, '125 %'), ({'width': 960, 'height': 475}, '200 %')):
        p.set_viewport_size(vue)
        p.click('#ws-ai-launcher')
        p.wait_for_selector('#ws-ai-dock:not([hidden])')
        p.wait_for_timeout(200)
        _volet_visible96(p, nom)
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / ('P96a-volet-%s.png' % nom.replace(' %', ''))))
        p.keyboard.press('Escape')
    p.set_viewport_size({'width': 1920, 'height': 950})
    p.emulate_media(color_scheme='dark')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    _volet_visible96(p, 'mode sombre')
    if getattr(banc, 'sortie', None):
        p.screenshot(path=str(Path(banc.sortie) / 'P96a-volet-sombre.png'))
    p.keyboard.press('Escape')
    p.emulate_media(color_scheme='light')
    s.propre('125 %, 200 % et sombre')
    # mobile : appareil tactile ; le clavier logiciel ouvert réduit la hauteur visible, l'envoi reste au-dessus
    mobile = s.context.browser.new_context(viewport={'width': 375, 'height': 812}, is_mobile=True, has_touch=True, device_scale_factor=2, locale='fr-FR')
    try:
        m = Session(banc, mobile)
        m.connecter()
        m.aller('/dossiers')
        m.page.click('#ws-ai-launcher')
        m.page.wait_for_selector('#ws-ai-dock:not([hidden])')
        m.page.wait_for_timeout(200)
        _volet_visible96(m.page, 'mobile')
        m.page.focus('#ws-ai-question')
        m.page.set_viewport_size({'width': 375, 'height': 430})                # clavier logiciel ouvert (hauteur visible réduite)
        m.page.wait_for_timeout(300)
        if getattr(banc, 'sortie', None):
            m.page.screenshot(path=str(Path(banc.sortie) / 'P96a-volet-mobile-clavier.png'))
        for sel, nom in (('#ws-ai-question', 'le champ'), ('#ws-ai-send', 'Envoyer'), ('#ws-ai-close', 'Fermer')):
            verifier(m.page.evaluate(DANS_LA_VUE96, sel), 'mobile, clavier ouvert : %s masqué (%s)' % (nom, m.page.locator(sel).bounding_box()))
        m.propre('mobile')
    finally:
        mobile.close()
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé pendant le parcours du volet (%d)' % banc.modele.nombre())


def p96b_aujourdhui_densite(banc, s):
    """5.6.96 (lot affichage, U02, U04, U06) : Aujourd'hui rempli (jeu fictif) à 1920 × 950 : huit compteurs, au moins un livrable (5.6.99 : trois avant le
    bandeau des routines, choix du cabinet) et le premier
    élément de Ma journée visibles sans défiler ; densité « Compacte » mémorisée ; 125 %, 200 %, sombre : aucun bouton coupé, aucun défilement
    horizontal ; chaque bloc repliable se déplie au clavier ; un bloc replié n'est chargé qu'à son ouverture (mêmes droits)."""
    from datetime import datetime, timedelta, timezone
    semis = _semis5695()
    maintenant = datetime.now(timezone.utc)
    with banc.desk() as d:
        semis.schemas(d)
        for i, (ident, client, adverse) in enumerate(MATTERS):
            semis.prepare(d, 'banc-pr-%d' % i, 'Projet fictif %s contre %s' % (client, adverse), 'contrat', ident, '', 1)
        semis.prepare(d, 'banc-pr-c', 'Réponse fictive au confrère', 'courriel', 'DOS-002', '', 1)
        semis.evenement(d, 'banc-ev96', 'Audience fictive de mise en état', maintenant + timedelta(hours=2), matter='DOS-001')
        semis.tache(d, 'banc-t96', 'Relire les conclusions fictives', maintenant.date().isoformat(), 'DOS-003')
        semis.courriel(d, 'banc-m96', 'Demande de pièces complémentaires', 'DOS-002')
        semis.veille(d, 'banc-vj96', 'Décision fictive sur le bail commercial')
        d.db.commit()
    p = s.page
    p.set_viewport_size({'width': 1920, 'height': 950})
    s.connecter()
    verifier(p.locator('#ax95-zone li[data-rubrique]').count() == 8, 'l’encadré n’a pas ses huit rubriques')
    if getattr(banc, 'sortie', None):
        p.screenshot(path=str(Path(banc.sortie) / 'P96b-aujourdhui-1920x950.png'))
    hauteur = p.evaluate('window.innerHeight')
    def visibles(sel):
        return p.eval_on_selector_all(sel, 'l => l.filter(e => { const r = e.getBoundingClientRect(); return r.height > 0 && r.top >= 0 && r.bottom <= %d; }).length' % hauteur)
    verifier(visibles('#ax95-zone li[data-rubrique]') == 8, 'les huit compteurs ne sont pas visibles sans défiler (%d)' % visibles('#ax95-zone li[data-rubrique]'))
    # ordre I01 (décision du cabinet) : les livrables à relire sont d'abord dans le rang « À décider / À relire », puis dans Travail préparé
    livrables = visibles('#f96-lignes-zone li.f96-ligne, #a89-travail li.a89-ligne')
    verifier(livrables >= 1, 'aucun livrable visible sans défiler (%d)' % livrables)   # 5.6.99 : règle passée de 3 à 1 (routines en bandeau au-dessus)
    jour = p.locator('#c530-day li, .f96-journee li').first
    verifier(jour.count() == 1, 'Ma journée est vide malgré le jeu fictif')
    boite = jour.bounding_box()
    verifier(boite and boite['y'] + boite['height'] <= hauteur, 'le premier élément de Ma journée n’est pas visible sans défiler (%s)' % boite)
    s.propre('premier écran à 1920 × 950')
    # densité « Compacte » : mémorisée pour la personne, la page est plus courte, rien n'est retiré
    longueur = p.evaluate('document.scrollingElement.scrollHeight')
    blocs = p.eval_on_selector_all('[id]', 'l => l.map(e => e.id).filter(i => /^(ax95|a89|c530|c5656|c5632|t88)-/.test(i)).sort()')
    p.click('#t88-panel > summary')
    p.check('#t88-panel input[name=densite][value=compacte]')
    envoyer(p, 'tableau/enregistrer', lambda: p.click('#t88-panel form[data-api="m5688/tableau/enregistrer"] button[type=submit]'), 'l’enregistrement de la densité')
    verifier(p.locator('#c530').get_attribute('data-densite') == 'compacte', 'la densité compacte n’est pas appliquée après rechargement')
    apres = p.eval_on_selector_all('[id]', 'l => l.map(e => e.id).filter(i => /^(ax95|a89|c530|c5656|c5632|t88)-/.test(i)).sort()')
    verifier(apres == blocs, 'la densité compacte a retiré des éléments : %s' % sorted(set(blocs) - set(apres)))
    verifier(p.evaluate('document.scrollingElement.scrollHeight') <= longueur, 'la page compacte n’est pas plus courte (%d > %d)' % (p.evaluate('document.scrollingElement.scrollHeight'), longueur))
    s.propre('densité compacte')
    # 125 %, 200 %, sombre : aucun défilement horizontal, aucun bouton coupé
    coupes = """() => [...document.querySelectorAll('#ws-main button, #ws-main .ax-btn, #ws-main summary')].filter(b => b.getClientRects().length && getComputedStyle(b).visibility !== 'hidden')
        .filter(b => { let d = b.parentElement && b.parentElement.closest('details'); while (d) { if (!d.open && !(b.tagName === 'SUMMARY' && b.parentElement === d)) return false; d = d.parentElement && d.parentElement.closest('details'); } return true; })
        .filter(b => b.scrollWidth > b.clientWidth + 2 || b.getBoundingClientRect().right > window.innerWidth + 1).map(b => (b.id || b.className || b.tagName) + ':' + (b.textContent || '').trim().slice(0, 30) + ' [' + b.scrollWidth + '/' + b.clientWidth + ', droite ' + Math.round(b.getBoundingClientRect().right) + ', ' + (b.closest('[id]') || {}).id + ']')"""
    for vue, nom, sombre in (({'width': 1536, 'height': 760}, '125 %', False), ({'width': 960, 'height': 475}, '200 %', False), ({'width': 1920, 'height': 950}, 'sombre', True)):
        p.set_viewport_size(vue)
        p.emulate_media(color_scheme='dark' if sombre else 'light')
        p.wait_for_timeout(200)
        verifier(p.evaluate(SANS_DEFILEMENT_HORIZONTAL96), '%s : défilement horizontal' % nom)
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / ('P96b-aujourdhui-%s.png' % nom.replace(' %', ''))), full_page=True)
        coupe = p.evaluate(coupes)
        verifier(not coupe, '%s : bouton(s) coupé(s) : %s' % (nom, coupe[:5]))
    p.emulate_media(color_scheme='light')
    p.set_viewport_size({'width': 1920, 'height': 950})
    s.propre('125 %, 200 % et sombre')
    # blocs repliables au clavier ; la veille repliée n'est chargée qu'à l'ouverture
    plis = p.locator('details.t95-pli > summary')
    verifier(plis.count() >= 1, 'aucun bloc repliable')
    for i in range(plis.count()):
        resume = plis.nth(i)
        ouvert = resume.evaluate('s => s.parentElement.open')
        resume.focus()
        p.keyboard.press('Enter')
        p.wait_for_timeout(150)
        verifier(resume.evaluate('s => s.parentElement.open') is (not ouvert), 'le bloc %d ne se replie pas au clavier' % (i + 1))
        p.keyboard.press('Enter')
        p.wait_for_timeout(150)
    pli = 'details[data-pli="veille"]'
    if p.locator(pli).count():
        if p.locator(pli).get_attribute('open') is not None:
            with p.expect_response(lambda r: '/actuellement/plis' in r.url):
                p.click(pli + ' > summary')
        s.aller('/aujourdhui')
        verifier(p.locator(pli + ' [data-a96-part="veille"]').count() == 1, 'la veille repliée a été construite avec la page')
        with p.expect_response(lambda r: '/m530/part' in r.url and 'name=veille' in r.url) as attendu:
            p.click(pli + ' > summary')
        verifier(attendu.value.ok, 'chargement de la veille refusé (HTTP %d)' % attendu.value.status)
        p.wait_for_function('() => document.querySelector(\'%s [data-a96-part="veille"]\').dataset.a96Etat === "charge"' % pli)
        verifier(p.locator(pli + ' .a96-differe').count() == 0 and p.locator(pli + ' #c5632-veille').inner_text().strip() not in ('', 'Veille juridique'),
                 'la veille chargée à l’ouverture n’a pas remplacé le contenu d’attente')
    s.propre('blocs repliables')
    verifier(banc.modele.nombre() == 0, 'le modèle a été appelé sur Aujourd’hui (%d)' % banc.modele.nombre())


def p96v_voix(banc, s):
    """5.6.96 (lot voix, V05, V06) : Paramètres › Voix : « Français posé » proposé par défaut, « Écouter ce profil » lu par Brindille avec
    un son non vide ; aperçu dessiné après le choix. Aucun micro. Depuis la 5.6.117 (lot E), le robot est l'avatar par défaut : le module
    d'avatar est donc déclaré sur Aujourd'hui sans choix préalable (seul « Aucun avatar » choisi n'en déclare aucun, test_v56117_avatars)."""
    s.connecter()
    p = s.page
    s.aller('/aujourdhui')
    verifier(p.locator('script[src*="v5696-avatar.js"]').count() == 1, 'module d’avatar absent d’Aujourd’hui alors que le robot est l’avatar par défaut')
    s.propre('Aujourd’hui avec l’avatar par défaut')
    if not (ROOT / 'agent' / 'static' / 'brindille' / 'tts.js').is_file():
        print('    écoute du profil ignorée : agent/static/brindille/ absent')
        return
    page = s.context.new_page()
    page.add_init_script(AUDIO_JS)
    page.on('pageerror', s._erreur_js)
    page.on('console', s._console)
    page.goto(banc.url + '/parametres?rubrique=voix', wait_until='load')
    attendre_calme(page)
    choix = page.locator('select[name="voix_brindille"]')
    verifier(choix.count() == 1 and choix.input_value() == 'posee', 'le profil « Français posé » n’est pas proposé par défaut')
    deplier(page, page.locator('[data-v94-ecouter-profil]'))   # 5.6.128 (P12) : section repliée sous « Installer la voix »
    page.locator('[data-v94-ecouter-profil]').click()
    fin = time.monotonic() + 180 * _facteur_delai()
    while time.monotonic() < fin and not page.evaluate('() => !!document.querySelector("[data-v94-profil-etat][data-v94-voix], [data-v94-profil-etat][data-v94-erreur]")'):
        page.wait_for_timeout(250)
    etat = page.evaluate('(() => { const n = document.querySelector("[data-v94-profil-etat]"); return n ? Object.assign({}, n.dataset, {texte: n.textContent}) : {}; })()')
    verifier(not etat.get('v94Erreur'), 'l’écoute du profil a échoué : %s' % etat.get('v94Erreur'))
    verifier(etat.get('v94Voix') == 'brindille', 'l’écoute du profil n’a pas été faite par Brindille : %s' % etat)
    verifier('terminée' in etat.get('texte', ''), 'la fin de lecture n’est pas annoncée : %s' % etat.get('texte'))
    joues = page.evaluate('window.__bancAudio')
    verifier(any(a.get('type') == 'buffer' and a.get('samples', 0) > 0 and a.get('peak', 0) > 0.001 for a in joues), 'aucun son produit : %s' % joues[:3])
    diagnostic = page.evaluate('JSON.stringify(window.axiorhubVoix.diagnostic())')
    verifier('"profil":"posee"' in diagnostic and 'DURAND' not in diagnostic, 'diagnostic de lecture inattendu : %s' % diagnostic[:300])
    page.locator('.v117-vignette[data-v117-cle="portrait_a"]').click()   # 5.6.117 (lot E) : galerie de vignettes à la place de la liste
    verifier(page.locator('[data-v94-apercu-avatar] svg.v96-portrait').count() == 1, 'l’aperçu du portrait n’est pas dessiné')
    if getattr(banc, 'sortie', None):
        page.locator('#v94-voix').screenshot(path=str(Path(banc.sortie) / 'P96v-voix.png'))
    page.close()
    s.propre('profil de voix et avatar')


# ------------------------------------------------------------------------------------------------ 5.6.97 (lot fiabilite) : panneau flottant
PAGE97 = '/missions'   # page du lanceur flottant (même panneau que sur Dossiers ; la page Missions est celle de ce lot)


def _carte97(p):
    return p.locator('#ws-ai-current .mission567-card').first


def _etat97(p, code, quoi, delai=10000):
    """Attend la carte courante dans l'état ``code`` (attribut ``data-etat``) ; l'échec dit l'état réellement affiché."""
    from playwright.sync_api import TimeoutError as Delai
    try:
        p.wait_for_selector('#ws-ai-current .mission567-card[data-etat="%s"]' % code, timeout=delai)
    except Delai:
        vu = p.evaluate('(() => { const c = document.querySelector("#ws-ai-current .mission567-card"); return c ? c.dataset.etat + " : " + c.innerText.slice(0, 200) : "aucune carte"; })()')
        raise Echec('%s : état « %s » attendu, affiché : %s' % (quoi, code, vu)) from None
    return _carte97(p)


def _attendre97(p, expression, quoi, delai=8.0):
    """Attente par lecture répétée (la CSP de la page interdit l'évaluation de chaînes qu'utilise ``wait_for_function``)."""
    fin = time.monotonic() + delai * _facteur_delai()
    while not p.evaluate(expression):
        if time.monotonic() > fin:
            raise Echec('%s : non obtenu en %.0f s' % (quoi, delai))
        p.wait_for_timeout(100)


def _missions97(banc):
    with banc.desk() as d:
        try:
            return [dict(r) for r in d.db.execute('SELECT id,request_key,instruction,state,job_id,matter FROM missions_v567 ORDER BY created, rowid')]
        except Exception:   # noqa: BLE001 — table pas encore créée
            return []


def _envoyer97(p, texte):
    p.fill('#ws-ai-question', texte)
    p.click('#ws-ai-send')


def p97f_panneau(banc, s):
    """5.6.97 (lot fiabilite, B08-B10, scénario 1 de la recette) : panneau de l'assistant dans un vrai navigateur sur le vrai serveur du banc.
    Production sans dossier : « Choix requis », choix sur place, la même demande repart sans nouvelle saisie, le champ est vidé à la réception ;
    question : POST, identifiant et état réels, travail exécuté, bonne réponse ; 400 puis texte corrigé (nouvelle clé) ; réseau coupé avant et
    après la validation, 503 (« Envoi à vérifier », reprise sans doublon, demande modifiée avec avertissement) ; double clic et Ctrl+Entrée ;
    réponse tardive d'un ancien suivi ignorée ; fermeture et rechargement ; demande sans travail ; pause programmée qui passe minuit, annulation
    protégée ; mission interrompue reprise ; refus affiché « Refusée »."""
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    p = s.page
    # le faux modèle répond au format de la discussion de l'assistant (réponse, sources, limites)
    banc.modele.reponse = lambda corps: json.dumps({'answer': 'Réponse fictive du banc.', 'source_ids': [], 'limits': [], 'proposed_actions': []})
    p.set_viewport_size({'width': 1920, 'height': 950})
    s.connecter()
    s.aller(PAGE97)
    corps = []
    p.on('request', lambda r: corps.append(json.loads(r.post_data or '{}')) if '/m567/mission/create' in r.url and r.method == 'POST' else None)
    # passages sans IA affichés après 4 s (5.6.80) : hors du sujet de ce parcours, et sans index plein texte sur le banc : liste vide
    p.route('**/api440/m5680/passages', lambda route: route.fulfill(status=200, content_type='application/json', body='{"passages": []}'))
    refus = []                 # réponses 4xx et 5xx reçues par la page : chaque refus attendu est vérifié, tout autre fait échouer
    p.on('response', lambda r: refus.append('%d %s' % (r.status, r.url.split('/api440/')[-1][:80])) if r.status >= 400 else None)
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-dock:not([hidden])')
    _attendre97(p, 'document.querySelectorAll("#ws-ai-matter option").length > 3', 'liste des dossiers du panneau')

    # 1. le point du cabinet : production sans dossier -> « Choix requis », choix sur place, même demande relancée
    p.select_option('#ws-ai-matter', '')
    texte = 'Prépare une note de plaidoirie pour l’audience fictive.'
    _envoyer97(p, texte)
    carte = _etat97(p, 'choix_requis', 'production sans dossier')
    verifier(p.input_value('#ws-ai-question') == '', 'le texte reste dans le champ après la réception : l’avocat croit que rien n’est parti')
    verifier('Choix requis' in carte.locator('.mission567-state').inner_text(), 'l’état « Choix requis » n’est pas écrit en mots')
    verifier('Lancer dans ce dossier' in carte.inner_text() and texte[:30] in carte.inner_text(), 'la carte ne dit pas quoi choisir ni quelle demande repartira')
    verifier(p.evaluate('!!document.activeElement && document.activeElement.classList.contains("mission567-choice")'), 'le choix du dossier n’a pas le focus')
    for sel, nom in (('#ws-ai-current .mission567-choice', 'la liste des dossiers'), ('#ws-ai-current [data-mission-control="resolve"]', '« Lancer dans ce dossier »')):
        verifier(p.evaluate(DANS_LA_VUE96, sel), '%s hors de la vue du volet (1920 × 950)' % nom)
    bouton = carte.locator('[data-mission-control="resolve"]:not([data-matter])')
    # 5.6.120 : sans choix, le bouton n'est plus désactivé en silence : le clic n'envoie rien et dit quoi faire sous la liste
    verifier(bouton.get_attribute('aria-disabled') == 'true', '« Lancer dans ce dossier » présenté comme actif sans dossier choisi')
    avant = len(corps)
    bouton.click(force=True)   # aria-disabled : Playwright attendrait un bouton « actif » ; une souris, elle, clique
    p.wait_for_selector('#ws-ai-current .mission120-aide:not([hidden])', timeout=3000)
    verifier('Choisissez d’abord le dossier' in carte.locator('.mission120-aide').inner_text(), 'aucune explication après un clic sans dossier choisi')
    verifier(len(corps) == avant and _missions97(banc)[0]['state'] == 'decision', 'un clic sans dossier choisi a envoyé quelque chose')
    m = _missions97(banc)
    verifier(len(m) == 1 and m[0]['state'] == 'decision' and not m[0]['job_id'], 'mission attendue en attente du choix, sans travail : %s' % m)
    if getattr(banc, 'sortie', None):
        p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P97f-choix-requis.png'))
    carte.locator('.mission567-choice').select_option('DOS-001')
    with p.expect_response(lambda r: '/m567/mission/control' in r.url) as rep:
        bouton.click()
    verifier(rep.value.ok, 'le choix du dossier est refusé (HTTP %d)' % rep.value.status)
    _etat97(p, 'attente', 'demande relancée dans le dossier choisi')
    m = _missions97(banc)
    verifier(len(m) == 1 and m[0]['matter'] == 'DOS-001' and m[0]['job_id'] and m[0]['instruction'] == texte, 'la même demande n’est pas repartie dans DOS-001 : %s' % m)
    verifier(len(corps) == 1 and len(banc.travaux('docrequest520')) == 1, 'nouvelle saisie ou travail en double (%d envoi(s))' % len(corps))
    s.propre('choix requis')
    # annulation (page Missions) : le travail en file est arrêté, la carte dit « Annulée »
    s.aller('/missions')
    p.once('dialog', lambda d: d.accept())
    with p.expect_navigation():
        p.click('#mission115-detail .mission567-card[data-mission-id="%s"] [data-mission5636="annuler"]' % m[0]['id'])   # 5.6.115 (E3) : actions dans le pied du détail
    verifier(_missions97(banc)[0]['state'] == 'cancelled' and banc.travaux('docrequest520')[0]['status'] == 'cancelled', 'annulation non enregistrée')
    s.aller(PAGE97)
    p.click('#ws-ai-launcher')
    _etat97(p, 'annulee', 'mission annulée relue après rechargement')
    s.propre('annulation')

    # 2. question : POST, identifiant et état réels, worker exécuté, bonne réponse
    p.select_option('#ws-ai-matter', 'DOS-001')
    _envoyer97(p, 'Résume la situation fictive du dossier DURAND.')
    carte = _etat97(p, 'attente', 'question enregistrée')
    q1 = _missions97(banc)[-1]
    verifier(carte.get_attribute('data-mission-id') == q1['id'] and q1['request_key'] == corps[-1]['request_key'], 'la carte ne montre pas la mission créée par ce POST')
    verifier(p.input_value('#ws-ai-question') == '', 'champ non vidé après la réception')
    p.evaluate('document.body.setAttribute("data-details-techniques", "")')   # 5.6.115 (E1) : « Détails » est un détail technique (Mon compte)
    carte.locator('details.mission5697-details > summary').click()
    verifier(q1['id'] in carte.inner_text() and q1['request_key'] in carte.inner_text(), 'Détails : identifiants de la demande et de la mission absents')
    verifier(banc.travailler() >= 1 and banc.modele.nombre() >= 1, 'le travail n’a pas été exécuté')
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    carte = _etat97(p, 'reponse_prete', 'réponse du travail exécuté')
    verifier('Réponse fictive du banc.' in carte.text_content(), 'la réponse affichée n’est pas celle du travail')
    s.propre('question nominale')

    # 3. refus 400 puis texte corrigé : nouvelle clé, bon texte
    _envoyer97(p, 'xy')
    carte = _etat97(p, 'refusee', 'texte trop court refusé')
    verifier(p.input_value('#ws-ai-question') == 'xy', 'le texte refusé n’est pas gardé pour correction')
    _envoyer97(p, 'Liste les pièces fictives du dossier DURAND.')
    _etat97(p, 'attente', 'texte corrigé')
    verifier(corps[-1]['instruction'] == 'Liste les pièces fictives du dossier DURAND.' and corps[-1]['request_key'] != corps[-2]['request_key'],
             'le texte corrigé repart avec l’ancien texte ou l’ancienne clé : %s' % corps[-2:])
    verifier(_missions97(banc)[-1]['instruction'] == 'Liste les pièces fictives du dossier DURAND.', 'la mission enregistrée n’a pas le texte corrigé')
    s.erreurs.clear()          # la console du navigateur signale la réponse 400 elle-même : attendu ici
    s.propre('400 puis texte corrigé')

    # 4. réseau coupé AVANT la validation : « Envoi à vérifier », reprise avec la même clé, une seule mission
    avant = len(_missions97(banc))
    p.route('**/api440/m567/mission/create', lambda route: route.abort())
    _envoyer97(p, 'Prépare la liste des échéances fictives du dossier DURAND.')
    carte = _etat97(p, 'incertaine', 'réseau coupé avant la validation')
    verifier(p.input_value('#ws-ai-question') == 'Prépare la liste des échéances fictives du dossier DURAND.', 'texte perdu après une coupure')
    verifier(len(_missions97(banc)) == avant, 'une mission existe alors que la demande n’est pas arrivée')
    cle = corps[-1]['request_key']
    p.reload(wait_until='load')                         # rechargement : la tentative reste proposée, texte remis, même clé
    p.click('#ws-ai-launcher')
    carte = _etat97(p, 'incertaine', 'tentative incertaine après rechargement')
    verifier(p.input_value('#ws-ai-question') == 'Prépare la liste des échéances fictives du dossier DURAND.', 'texte non remis après le rechargement')
    p.unroute('**/api440/m567/mission/create')
    carte.locator('[data-ai-reprendre]').click()
    _etat97(p, 'attente', 'reprise de la demande coupée')
    verifier(corps[-1]['request_key'] == cle and len(_missions97(banc)) == avant + 1, 'reprise avec une autre clé ou doublon')

    # 5. réseau coupé APRÈS la validation (réponse perdue) puis 503 : reprise sans doublon ; demande modifiée avec avertissement
    def perdue(route):
        route.fetch()             # le serveur reçoit et valide la demande
        route.abort()             # la réponse n'arrive jamais au navigateur
    p.route('**/api440/m567/mission/create', perdue)
    _envoyer97(p, 'Rédige un point d’étape fictif pour le client DURAND.')
    _etat97(p, 'incertaine', 'réponse perdue après la validation')
    p.unroute('**/api440/m567/mission/create')
    recue = _missions97(banc)[-1]
    verifier(recue['instruction'] == 'Rédige un point d’étape fictif pour le client DURAND.', 'la demande validée n’est pas en base')
    _carte97(p).locator('[data-ai-reprendre]').click()
    carte = _etat97(p, 'attente', 'vérification de la demande reçue')
    verifier(carte.get_attribute('data-mission-id') == recue['id'] and len(_missions97(banc)) == avant + 2, 'la vérification a créé un doublon')
    p.route('**/api440/m567/mission/create', lambda route: (route.fetch(), route.fulfill(status=503, content_type='application/json',
                                                                                            body=json.dumps({'error': 'indisponible', 'message': 'Service momentanément indisponible.'})))[1])
    _envoyer97(p, 'Rédige une relance fictive pour DURAND.')
    carte = _etat97(p, 'incertaine', '503 après la validation')
    verifier(carte.locator('[data-ai-modifiee]').is_hidden(), '« Envoyer la demande modifiée » proposé alors que rien n’a changé')
    p.unroute('**/api440/m567/mission/create')
    p.fill('#ws-ai-question', 'Rédige une relance fictive pour DURAND, ton cordial.')
    verifier(carte.locator('[data-ai-modifiee]').is_visible(), '« Envoyer la demande modifiée » absent après la modification')
    carte.locator('[data-ai-modifiee]').click()
    _etat97(p, 'attente', 'demande modifiée')
    # 5.6.118 : avertissement durable au-dessus de la carte (la ligne d'état était aussitôt réécrite : échec intermittent sur GitHub)
    _attendre97(p, '((document.querySelector("[data-ai-ancienne-recue]") || {}).textContent || "").includes("avait aussi été reçue")',
                'avertissement : l’ancienne demande avait été reçue', delai=20.0)
    dernieres = _missions97(banc)[-2:]
    verifier([x['instruction'] for x in dernieres] == ['Rédige une relance fictive pour DURAND.', 'Rédige une relance fictive pour DURAND, ton cordial.']
             and dernieres[0]['request_key'] != dernieres[1]['request_key'], 'demande modifiée : clés ou textes inattendus : %s' % dernieres)
    s.erreurs.clear()          # erreurs réseau volontaires (coupures, 503) signalées par la console
    s.propre('coupures et 503')

    # 6. double clic et Ctrl+Entrée dans le même instant : une seule demande
    n, n_refus = len(corps), len(refus)
    p.fill('#ws-ai-question', 'Résume le dernier courrier fictif de DURAND.')
    p.focus('#ws-ai-question')
    p.evaluate("""() => { const b = document.getElementById('ws-ai-send'), q = document.getElementById('ws-ai-question');
        b.click(); b.click(); q.dispatchEvent(new KeyboardEvent('keydown', {key: 'Enter', ctrlKey: true, bubbles: true, cancelable: true})); }""")
    _etat97(p, 'attente', 'double clic')
    p.wait_for_timeout(500)
    verifier(len(corps) == n + 1, 'double clic et Ctrl+Entrée : %d demande(s) au lieu d’une' % (len(corps) - n))

    # 7. réponse tardive d'un ancien suivi : ignorée, ni la carte ni le brouillon ne sont remplacés
    ancienne = _carte97(p).get_attribute('data-mission-id')
    retenues, retenir = [], [True]
    suivi = lambda url: '/api440/m567/mission?id=' in url   # noqa: E731
    p.route(suivi, lambda route: retenues.append(route) if retenir[0] else route.continue_())
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    p.wait_for_timeout(700)
    verifier(retenues, 'le suivi n’a pas été demandé')
    retenir[0] = False
    _envoyer97(p, 'Prépare une note fictive sur le bail de DURAND.')
    # 5.6.122 : la demande peut d'abord passer par la recherche d'un modèle d'acte du cabinet (m56122/actes/proposer) ; l'ancienne carte,
    # elle aussi « en attente », ne compte pas comme la nouvelle
    _attendre97(p, '(() => { const c = document.querySelector("#ws-ai-current .mission567-card"); return !!c && c.dataset.etat === "attente" && '
                   '!!c.dataset.missionId && c.dataset.missionId !== %s; })()' % json.dumps(ancienne), 'nouvelle demande pendant un suivi lent', delai=15.0)
    carte = _etat97(p, 'attente', 'nouvelle demande pendant un suivi lent')
    nouvelle = carte.get_attribute('data-mission-id')
    p.fill('#ws-ai-question', 'Brouillon en cours de saisie')
    for route in retenues:
        route.fulfill(status=200, content_type='application/json', body=json.dumps({'id': ancienne, 'state': 'answered', 'label': 'Réponse disponible',
                      'panneau': {'code': 'reponse_prete', 'libelle': 'Réponse prête', 'geste': ''}, 'instruction': 'Ancienne demande', 'matter': '', 'matter_label': '',
                      'exceptions': [], 'plan': {'deliverable': '', 'steps': [], 'restrictions': []}, 'result': {'text': 'Ancienne réponse tardive'}, 'context': {}, 'lignes': {}}))
    p.wait_for_timeout(500)
    p.unroute(suivi)
    verifier(_carte97(p).get_attribute('data-mission-id') == nouvelle and 'Ancienne réponse tardive' not in p.locator('#ws-ai-current').inner_text(),
             'une réponse tardive a remplacé la carte courante')
    verifier(p.input_value('#ws-ai-question') == 'Brouillon en cours de saisie', 'une réponse tardive a remplacé le brouillon')
    verifier(not refus[n_refus:], 'refus inattendus : %s' % refus[n_refus:])
    s.propre('réponse tardive')

    # 8. fermeture, réouverture, rechargement : le même travail est repris
    p.keyboard.press('Escape')
    p.click('#ws-ai-launcher')
    verifier(_carte97(p).get_attribute('data-mission-id') == nouvelle, 'la réouverture ne reprend pas la même demande')
    p.reload(wait_until='load')
    p.click('#ws-ai-launcher')
    p.wait_for_selector('#ws-ai-current .mission567-card[data-mission-id="%s"]' % nouvelle)
    s.propre('fermeture et rechargement')

    # 9. demande sans travail : réponse immédiate, aucune mission en file
    travaux = len(banc.travaux())
    _envoyer97(p, 'Merci beaucoup')
    _etat97(p, 'reponse_prete', 'remerciement')
    verifier(len(banc.travaux()) == travaux, 'un travail a été créé pour une simple formule de politesse')

    # 10. pause programmée qui passe minuit : « Suspendue jusqu'à … 7 h », reprise automatique ; rien ne s'exécute ; annulation protégée
    paris = ZoneInfo('Europe/Paris')
    ici = datetime.now(paris)
    debut = (ici - timedelta(hours=1)).strftime('%H:%M')
    fin = '07:00' if not (6 <= ici.hour < 8) else (ici + timedelta(hours=3)).strftime('%H:%M')
    politique = {'schema_version': 1, 'revision': 1, 'enabled': True, 'timezone': 'Europe/Paris', 'scope': 'cabinet',
                 'windows': [{'id': 'banc-nuit', 'days': [1, 2, 3, 4, 5, 6, 7], 'kind': 'period', 'start': debut, 'end': fin}]}
    with banc.desk() as d:
        d.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', ('horaires_ia5689:policy', json.dumps(politique)))
        d.db.commit()
    appels = banc.modele.nombre()
    _envoyer97(p, 'Résume les échanges fictifs avec DURAND.')
    _etat97(p, 'attente', 'demande pendant la pause programmée')
    banc.travailler()                                   # le travailleur la prend : retenue par le planning, sans appel au modèle
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    carte = _etat97(p, 'suspendue', 'travail retenu par la pause programmée')
    libelle = carte.locator('.mission567-state').inner_text()
    attendu = '%d h' % int(fin[:2]) + ('' if fin.endswith(':00') else ' ' + fin[3:])
    verifier(libelle.startswith('Suspendue jusqu’à') and libelle.strip().endswith(attendu), 'libellé de suspension inattendu : %r (fin %s)' % (libelle, attendu))
    verifier('une seule fois' in carte.inner_text(), 'la reprise automatique n’est pas annoncée')
    verifier(banc.modele.nombre() == appels, 'le modèle a été appelé pendant la pause programmée')
    if getattr(banc, 'sortie', None):
        p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P97f-suspendue.png'))
    suspendue = _missions97(banc)[-1]
    with banc.desk() as d:
        d.db.execute('DELETE FROM settings WHERE key=?', ('horaires_ia5689:policy',))
        d.db.commit()
        from agent import missions567
        missions567.control(d, {'id': suspendue['id'], 'action': 'cancel'})
        d.db.execute("UPDATE jobs SET status='suspended', stop_reason='pause' WHERE id=?", (suspendue['job_id'],))   # un travail suspendu ne rouvre pas une annulée
        d.db.commit()
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    _etat97(p, 'annulee', 'annulation protégée malgré un travail suspendu')
    s.propre('pause programmée')

    # 11. mission ancienne restée sans travail : « Non terminée » (5.6.115, E2), reprise d'un clic jusqu'à la réponse ; refus en clair
    import uuid as _uuid
    from datetime import timezone as _tz
    ident, ancien = _uuid.uuid4().hex, (datetime.now(_tz.utc) - timedelta(hours=3)).isoformat()
    plan = {'objective': 'x', 'deliverable': 'Réponse dans le fil', 'steps': ['Répondre'], 'restrictions': ['Aucun envoi'], 'intent': 'question', 'autonomy': 'prepare', 'document_kind': ''}
    ctx = {'page': '/', 'selected_documents': [], 'mail_key': '', 'attachments': [], 'channel': 'text', 'thread_id': ''}
    with banc.desk() as d:
        d.db.execute('INSERT INTO missions_v567 VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)',
                     (ident, 'cabinet', 'banc-ancienne-' + _uuid.uuid4().hex, 'f' * 64, 'Résume le dossier fictif DURAND.', 'DOS-001', 'question', 'creating',
                      json.dumps(ctx), json.dumps(plan), '[]', '', ancien, ancien))
        d.db.commit()
    s.aller(PAGE97)
    p.evaluate('id => sessionStorage.setItem("axiorhub567-last-mission:" + %s, id)' % json.dumps(PREFIX), ident)
    p.reload(wait_until='load')
    p.click('#ws-ai-launcher')
    carte = _etat97(p, 'interrompue', 'mission ancienne sans travail')
    verifier('Non terminée' in carte.locator('.mission567-state').inner_text(), 'l’état « Non terminée » n’est pas écrit')   # 5.6.115 (E2)
    carte.locator('[data-mission-control="resume"]').click()
    _etat97(p, 'attente', 'reprise de la mission interrompue')
    banc.travailler()
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    _etat97(p, 'reponse_prete', 'mission reprise jusqu’à la réponse')
    with banc.desk() as d:
        job = d.db.execute('SELECT job_id FROM missions_v567 WHERE id=?', (ident,)).fetchone()[0]
        d.db.execute("UPDATE jobs SET status='error', result=? WHERE id=?", (json.dumps({'erreur': 'autorisation_mission_revoquee'}), job))
        d.db.execute("UPDATE missions_v567 SET state='queued' WHERE id=?", (ident,))
        d.db.commit()
    p.evaluate('document.dispatchEvent(new Event("axiorhub:activity"))')
    carte = _etat97(p, 'refusee', 'droits révoqués')
    if getattr(banc, 'sortie', None):
        p.locator('#ws-ai-dock').screenshot(path=str(Path(banc.sortie) / 'P97f-refusee.png'))
    s.propre('interrompue, reprise et refus')


# ------------------------------------------------------------------------------------------------ 5.6.97 (lot gmail) : Gmail, de la connexion à l'envoi relu
def _gmail97(banc):
    """Faux Google dans le processus du banc (transport de ``google5697``), client OAuth fictif, boîte de l'administrateur autorisée côté
    serveur (la page de consentement de Google n'est jamais ouverte), un courriel reçu relevé. Rend le faux Google."""
    sys.path.insert(0, str(ROOT / 'tests'))
    from test_v5697_gmail import CLIENT_ID, SECRET, FauxGoogle
    from agent import google5697 as gg, gmail5697 as gm
    from agent.common import private_json
    from agent.vault567 import write
    secret = Path(banc.config['state_dir']) / 'secrets-banc' / 'google.secret'
    write(secret, SECRET)
    banc.config['google5697'] = {'client_id': CLIENT_ID, 'client_secret_file': str(secret), 'redirect_uri': 'https://pilote.example.test' + PREFIX + '/api440/m5689/oauth/google/callback'}
    private_json(banc.config_path, banc.config)
    faux = FauxGoogle()
    gg.TRANSPORT = faux
    with banc.desk() as d:
        gm.regler(d, 'administrateur', True)
        d.setting('courriels5696:vue_assistee', True)
        depart = gg.demarrer(d, 'cabinet', 'gmail', 'session-banc', ['gmail.lecture', 'gmail.brouillons'])
        gg.terminer(d, 'cabinet', 'session-banc', faux.consentir(depart['url'], 'cabinet.gmail@example.test'))
        faux.message('cabinet.gmail@example.test', 'Camille MARTIN <camille.martin@example.test>', 'Bordereau KERVILAC', 'Bonjour Maître, voici le bordereau.',
                     cc='Greffe Valbrune <greffe@example.test>')
        gm.synchroniser(d, gm.connexion_de(d, 'cabinet')['id'])
    return faux


def p97g_gmail(banc, s):
    """5.6.97 (lot gmail, C03-C07) : Paramètres › Connexions › Gmail (état, autorisations, guide), puis dans « À traiter avec le Pilote » à
    1920 × 1080 : ouvrir le fil Gmail, préparer un projet local, le déposer dans Gmail, relire exactement ce qui partira, envoyer une seule
    fois ; enfin la vue mobile. Aucune requête hors du banc ; le faux Google compte les envois."""
    from agent import google5697 as gg
    faux = _gmail97(banc)
    try:
        p = s.page
        p.set_viewport_size({'width': 1920, 'height': 1080})
        s.connecter()
        s.aller('/parametres?rubrique=connexions')
        carte = p.locator('#gmail5697')
        verifier(carte.count() == 1, 'la carte Gmail est absente de Paramètres › Connexions')
        repli = p.locator('details:has(#gmail5697) > summary')
        if repli.count() and not carte.is_visible():
            repli.first.click()                    # 5.6.103 : section repliée (la mise en service des comptes est la première ouverte)
        texte = carte.inner_text()
        verifier('cabinet.gmail@example.test' in texte and 'Enregistrer des brouillons dans Gmail' in texte, 'la carte Gmail ne dit ni la boîte ni les autorisations')
        verifier(p.locator('#gmail5697-guide').count() == 1, 'le guide de l’administrateur est absent')
        if getattr(banc, 'sortie', None):
            carte.screenshot(path=str(Path(banc.sortie) / 'P97g-parametres-gmail.png'))
        s.propre('Paramètres › Gmail')
        s.aller('/courriels?vue=assistante')
        ligne = p.locator('.cx96-ligne', has_text='Bordereau KERVILAC')
        verifier(ligne.count() == 1, 'le fil Gmail n’apparaît pas dans la vue')
        ligne.click()
        # 5.6.111 : sous Chromium sans carte graphique, le réseau ne devient pas toujours « inactif » en 30 s ; attendre le formulaire attendu.
        p.locator('.cx96-preparer textarea[name=texte]').wait_for(state='visible', timeout=60000)
        try:
            attendre_calme(p, maximum=20000)
        except Exception:
            p.wait_for_load_state('load')
        s.propre('fil Gmail')
        p.locator('.cx96-preparer textarea[name=texte]').fill('Bien reçu, merci.')
        envoyer(p, '/courriels/preparer', lambda: p.locator('.cx96-preparer button[type=submit]').click(), 'préparer')
        verifier(p.locator('.gm97-projet').count() == 1, 'le projet local n’est pas affiché')
        verifier(not faux.ecritures_gmail(), 'préparer a écrit dans Gmail')
        envoyer(p, '/gmail/deposer', lambda: p.locator('form[data-api="m5689/gmail/deposer"] button[type=submit]').click(), 'déposer')
        releve = p.locator('.gm97-releve').inner_text()
        for attendu in ('cabinet.gmail@example.test', 'camille.martin@example.test', 'Re: Bordereau KERVILAC', 'Bien reçu, merci.', 'Aucune pièce jointe'):
            verifier(attendu in releve, 'relecture incomplète : %s absent' % attendu)
        verifier('greffe@example.test' in releve, 'réponse à tous non appliquée par défaut (5.6.123 : activée par défaut)')
        verifier(not faux.boite('cabinet.gmail@example.test')['envoyes'], 'déposer a envoyé')
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / 'P97g-relecture-1920.png'))
        s.propre('relecture')
        p.locator('.gm97-envoyer input[name=relu]').check()
        envoyer(p, '/gmail/envoyer', lambda: p.locator('.gm97-envoyer button[type=submit]').click(), 'envoyer')
        verifier(len(faux.boite('cabinet.gmail@example.test')['envoyes']) == 1, 'nombre d’envois inattendu')
        s.aller('/courriels?vue=assistante&filtre=termines')
        verifier(p.locator('.cx96-ligne', has_text='Bordereau KERVILAC').count() == 1, 'le fil envoyé n’est pas dans « Terminés »')
        p.set_viewport_size({'width': 390, 'height': 844})
        p.locator('.cx96-ligne', has_text='Bordereau KERVILAC').click()
        try:
            attendre_calme(p, maximum=15000)
        except Exception:
            p.wait_for_load_state('load')
        verifier(p.evaluate(SANS_DEFILEMENT_HORIZONTAL96), 'petite largeur : défilement horizontal')
        if getattr(banc, 'sortie', None):
            p.screenshot(path=str(Path(banc.sortie) / 'P97g-mobile.png'))
        s.propre('mobile')
        verifier(len([a for a in faux.appels if a[1].endswith('/drafts/send')]) == 1, 'drafts.send appelé plus d’une fois')
    finally:
        gg.TRANSPORT = None


PARCOURS = (('P02a', 'connexion puis déconnexion', p02a_connexion), ('P02b', 'pause de l’IA depuis Aujourd’hui', p02b_pause),
            ('P02c', 'annulation puis relance d’une demande', p02c_annulation), ('P02d', 'reprise après une erreur du fournisseur', p02d_reprise_erreur),
            ('P02e', 'facture en brouillon', p02e_facture), ('P02f', 'ouverture et téléchargement d’un document', p02f_livrable),
            ('P02g', 'tour du menu', p02g_menu), ('P02h', 'Charge du serveur et Voix', p02h_charge_voix),
            ('P95a', 'encadré « Actuellement » d’Aujourd’hui', p95a_actuellement), ('P95b', 'Personnaliser Aujourd’hui', p95b_personnaliser),
            ('P96k', 'carte Mistral : tester sans recharger', p96k_mistral),
            ('P96F1', 'en-tête, météo et ordre d’Aujourd’hui', p96f1_accueil), ('P96F2', 'action en fenêtre flottante', p96f2_fenetre),
            ('P96c', 'Courriels : vue « À traiter avec le Pilote »', p96c_courriels),
            ('P96a', 'volet de l’assistant : composeur visible, focus, clavier', p96a_volet), ('P96b', 'Aujourd’hui : premier écran, densité, plis', p96b_aujourdhui_densite),
            ('P96v', 'Voix : profil « Français posé » et avatar facultatif', p96v_voix),
            ('P97f', 'panneau : états, choix requis, coupures, doublons, réponse tardive, pause et reprise', p97f_panneau),   # 5.6.97 (lot fiabilite)
            ('P97g', 'Gmail : carte de connexion, projet local, dépôt, relecture exacte et envoi unique', p97g_gmail))   # 5.6.97 (lot gmail)

sys.path.insert(0, str(Path(__file__).resolve().parent))   # 5.6.97 : parcours des lots dans scripts/, aussi quand le banc est importé
from parcours_p97m import p97m_documents_mission   # noqa: E402 — 5.6.97 (lot documents-mission) : parcours dans un module à part
PARCOURS = PARCOURS + (('P97m', 'Nouveau document, versions et conflit, demande de mission, suivi des dossiers', p97m_documents_mission),)
from parcours_p97c import p97c_chatgpt   # noqa: E402 — 5.6.97 (lot chatgpt) : connexion ChatGPT suivie, liaison poste → serveur
PARCOURS = PARCOURS + (('P97c', 'ChatGPT : connexion suivie sur le poste, liaison poste → serveur par code court', p97c_chatgpt),)
from parcours_p97s import p97s_sources   # noqa: E402 — 5.6.97 (lot sources) : cartes communes, adaptateur intégré, guide
PARCOURS = PARCOURS + (('P97s', 'Sources juridiques : cartes par zone, adaptateur intégré testé puis activé, mêmes liens dans le guide', p97s_sources),)
from parcours_p97d import p97d_dossiers   # noqa: E402 — 5.6.97 (lot dossiers) : Dossiers, Nouveau dossier, import, fiche
PARCOURS = PARCOURS + (('P97d', 'Dossiers : écran de départ, import, Nouveau dossier, conflits, fiche, retour et petite largeur', p97d_dossiers),)
from parcours_p97a import p97a_agenda   # noqa: E402 — 5.6.97 (lot agenda) : grille sur un écran, saisie (clic, glisser, clavier), 125 %, mobile
PARCOURS = PARCOURS + (('P97a', 'Agenda : grille Jour/Semaine sans défilement à 1920 × 950, clic, glisser, clavier, double clic, 125 %, 200 %, mobile', p97a_agenda),)
from parcours_p98 import p98_aujourdhui, p98_nouveau_dossier, p98_parametres   # noqa: E402 — 5.6.98 : Aujourd'hui, cases des Paramètres, Nouveau dossier
PARCOURS = PARCOURS + (('P98a', 'Aujourd’hui : routines sous « Actuellement », au-dessus de la file, Ma journée à droite', p98_aujourdhui),
                       ('P98p', 'Paramètres › Connexions : cases collées à leur libellé, champs Microsoft sans remplissage automatique', p98_parametres),
                       ('P98d', 'Nouveau dossier : un ancien dossier posé sur la racine ne bloque plus la création', p98_nouveau_dossier))
from parcours_p99 import p99_aujourdhui   # noqa: E402 — 5.6.99 : routines en bandeau, « Ouvrir » d'une décision, intitulés sans consigne
PARCOURS = PARCOURS + (('P99a', 'Aujourd’hui : routines en bandeau d’une ligne, « Ouvrir » d’une décision, intitulés lisibles', p99_aujourdhui),)
from parcours_p100 import p100_dossiers, p100_produire, p100_relecture   # noqa: E402 — 5.6.100 : relecture en série, Dossiers, Produire
PARCOURS = PARCOURS + (('P100r', 'À relire : lecteur à droite, dix décisions sans rechargement, 390 px (menu replié compris)', p100_relecture),
                       ('P100d', 'Dossiers : trois dossiers récents et Nouveau dossier visibles d’emblée', p100_dossiers),
                       ('P100p', 'Produire : documents prêts d’abord', p100_produire))
from parcours_p101s import p101s_securite   # noqa: E402 — 5.6.101 (lot S) : veille de sécurité du serveur
from parcours_p101f import p101f_familles   # noqa: E402 — 5.6.101 (lot F) : fonctions en familles à onglets
from parcours_p101r import p101r_relecture   # noqa: E402 — 5.6.101 (lot R) : « À relire » unique
PARCOURS = PARCOURS + (('P101s', 'Sécurité du serveur : état, constat critique, commande à copier, Marquer comme connu, bandeau', p101s_securite),
                       ('P101f', 'Toutes les fonctions : familles à onglets, clavier, anciennes adresses', p101f_familles),
                       ('P101r', 'À relire unique : courriels, Gmail, documents et notes de l’IA, filtres, 390 px', p101r_relecture))
from parcours_p101v import p101v_volet   # noqa: E402 — 5.6.101 (lot V) : volet de relecture à droite d'Aujourd'hui
PARCOURS = PARCOURS + (('P101v', 'Aujourd’hui : volet de relecture à droite, quatre actions, cadre de l’éditeur, courriel HTML, 390 px', p101v_volet),)
from parcours_p102m import p102m_pilote   # noqa: E402 — 5.6.102 (lot M) : Pilote dans la messagerie instantanée
PARCOURS = PARCOURS + (('P102m', 'Messagerie instantanée : @pilote, réponse de Pilote, projet de courriel ouvert à droite, 390 px', p102m_pilote),)
from parcours_p103f import p103f_fichiers   # noqa: E402 — 5.6.103 (lot F) : page « Fichiers »
from parcours_p103g import p103g_comptes   # noqa: E402 — 5.6.103 (lot G) : comptes Google et Microsoft dans l'assistant
PARCOURS = PARCOURS + (('P103f', 'Fichiers : deux volets, onglet, filtre, 390 px en onglets, 200 %, aucune écriture à l’affichage', p103f_fichiers),
                       ('P103g', 'Comptes Google et Microsoft : étapes facultatives, passer puis reprendre, mot de passe d’application', p103g_comptes))
from parcours_p103t import p103t_tableau   # noqa: E402 — 5.6.103 (lot T) : tableau blanc (Excalidraw) dans la messagerie
PARCOURS = PARCOURS + (('P103t', 'Tableau blanc : volet de la discussion, dessin enregistré, Pilote dessine (Mermaid), aucune requête externe', p103t_tableau),)
from parcours_p106l import p106l_courriels   # noqa: E402 — 5.6.106 (lot L) : liste dense, dossiers IMAP, actions groupées
from parcours_p106r import p106r_redaction   # noqa: E402 — 5.6.106 (lot R) : rédaction compacte, dictée, images, modèles
from parcours_p106v import p106v_lecteur   # noqa: E402 — 5.6.106 (lot V) : lecteur HTML isolé, impression, résumé, tâche, agenda
from parcours_p106d import p106d_densite   # noqa: E402 — 5.6.106 (lot D) : densité de toutes les pages, logo du cabinet
from parcours_p106p import p106p_avocatfr   # noqa: E402 — 5.6.106 (lot P) : réglage @avocat.fr
from parcours_p106i import p106i_images   # noqa: E402 — 5.6.106 (lot I) : image ou page jointe à l'assistant
PARCOURS = PARCOURS + (('P106l', 'Courriels : 14 lignes visibles, actions groupées, Marquer, épingle, dossiers IMAP, recherche étendue', p106l_courriels),
                       ('P106r', 'Rédaction : compacte, dictée, mise en forme, cases, images collées, brouillon repris, modèles', p106r_redaction),
                       ('P106v', 'Lecteur : HTML isolé, images bloquées, impression, Enregistrer sous, résumé, tâche et agenda', p106v_lecteur),
                       ('P106d', 'Densité compacte de toutes les pages, logo et nom du cabinet en haut de la barre latérale', p106d_densite),
                       ('P106p', 'Messagerie @avocat.fr : réglage prêt à l’emploi, mot de passe applicatif, aide', p106p_avocatfr),
                       ('P106i', 'Assistant : joindre une image ou une page, aperçu masqué avant envoi', p106i_images))
from parcours_p107m import p107m_demo   # noqa: E402 — 5.6.107 (lot M) : mode Démo
from parcours_p107t import p107t_langues   # noqa: E402 — 5.6.107 (lot T) : interface en anglais, allemand, espagnol
from parcours_p107f import p107f_fraude   # noqa: E402 — 5.6.107 (lot F2) : alerte de fraude discrète
PARCOURS = PARCOURS + (('P107m', 'Mode Démo : courriel, dossier, À relire, résumé, fraude, recommencer, aucune action masquée', p107m_demo),
                       ('P107t', 'Interface en EN, DE, ES : aucun texte français, densité tenue, formats locaux', p107t_langues),
                       ('P107f', 'Alerte de fraude repliée en une ligne de puces, stockage du navigateur bloqué', p107f_fraude))
from parcours_p108c import p108c_sans_perte   # noqa: E402 — 5.6.108 (lot C) : B01, aucune perte de texte pendant l'enregistrement
from parcours_p108t import p108t_mobile, p108t_assistance   # noqa: E402 — 5.6.108 (lot T) : Accès mobile, Assistance métier
PARCOURS = PARCOURS + (('P108c', 'Courriels : zéro perte de texte (enregistrement lent, fermeture, panne, pièce, changement de message)', p108c_sans_perte),
                       ('P108t-mobile', 'Accès mobile : explication, association réelle, lecteur commun au téléphone', p108t_mobile),
                       ('P108t-assistance', 'Assistance métier : cinq entrées, calcul au téléphone, saisie conservée', p108t_assistance))
from parcours_p108p import p108p_pause_et_envois   # noqa: E402 — 5.6.108 (lot P) : pause de l'IA distincte des envois programmés
import parcours_p108a   # noqa: E402 — 5.6.108 (lot A) : Aujourd'hui, À relire, assistant
import parcours_p108g   # noqa: E402 — 5.6.108 (lot G) : agenda, Produire, Dossiers
import parcours_p108q   # noqa: E402 — 5.6.108 (lot Q) : questionnaire de l'acte
import parcours_p108s   # noqa: E402 — 5.6.108 (lot S) : synchronisation de deux postes sans serveur
PARCOURS = PARCOURS + ((('P108p', 'Pause de l’IA distincte de la suspension des envois programmés (en-tête, Envois programmés, reprise)',
                         p108p_pause_et_envois),)
                       + tuple(parcours_p108a.PARCOURS) + tuple(parcours_p108g.PARCOURS_G) + tuple(parcours_p108q.PARCOURS)
                       + tuple(parcours_p108s.PARCOURS))
import parcours_p108k   # noqa: E402 — 5.6.108 (lot K) : conseil de modèles
import parcours_p108w   # noqa: E402 — 5.6.108 (lot W) : éditeur intégré WordCraft
import parcours_p108f   # noqa: E402 — 5.6.108 (lot F) : onglet Fichiers, PDF à champs, boîte à outils PDF
PARCOURS = PARCOURS + ((('P108k', 'Conseil de modèles (préréglage détecté, personnalisation, Examiner les arguments, volet, annonce, '
                                  'reçu, désaccords, trace ; 1920 et 375 px)', parcours_p108k.p108k_conseil),)
                       + tuple(parcours_p108w.PARCOURS_W) + tuple(parcours_p108f.PARCOURS_F))
import parcours_p108l   # noqa: E402 — 5.6.108 (lot L) : assistant « Configurer l'IA locale »
PARCOURS = PARCOURS + (('P108l', 'Configurer l’IA locale (détection, machine, modèles, suggestions, téléchargement confirmé, réglages, essai)',
                        parcours_p108l.p108l_ia_locale),)
import parcours_p109h   # noqa: E402 — 5.6.109 (lot H) : historique de l'assistant, apparence
PARCOURS = PARCOURS + tuple(parcours_p109h.PARCOURS)
import parcours_p110d   # noqa: E402 — 5.6.110 (lot D) : dictée sur ce poste
PARCOURS = PARCOURS + tuple(parcours_p110d.PARCOURS)
import parcours_p110e   # noqa: E402 — 5.6.110 (lot E) : GridCraft, PdfCraft, DeckCraft embarqués
PARCOURS = PARCOURS + tuple(parcours_p110e.PARCOURS_E)
import parcours_p110s   # noqa: E402 — 5.6.110 (lot S) : serveur de documents en un clic
PARCOURS = PARCOURS + tuple(parcours_p110s.PARCOURS)
import parcours_p111c   # noqa: E402 — 5.6.111 (lot C) : indicateur d'activité
PARCOURS = PARCOURS + tuple(parcours_p111c.PARCOURS_C)
import parcours_p111f   # noqa: E402 — 5.6.111 (lot F) : Conversation IA du dossier
PARCOURS = PARCOURS + tuple(parcours_p111f.PARCOURS)
import parcours_p111k   # noqa: E402 — 5.6.111 (lot K) : Conseil, matrice et questionnaires
PARCOURS = PARCOURS + tuple(parcours_p111k.PARCOURS)
import parcours_p111p   # noqa: E402 — 5.6.111 (lot P) : envoi préparé sur un portail
PARCOURS = PARCOURS + tuple(parcours_p111p.PARCOURS_P)
import parcours_p111u   # noqa: E402 — 5.6.111 (lot U) : relecture, accueil, précontrôle (P111u-mesures se lance seul : outil de mesure)
PARCOURS = PARCOURS + tuple(p for p in parcours_p111u.PARCOURS_U if p[0] != 'P111u-mesures')
import parcours_p112   # noqa: E402 — 5.6.112 : survol lisible (P112c, essai réel avec une vraie Open WebUI, se lance seul)
PARCOURS = PARCOURS + tuple(p for p in parcours_p112.PARCOURS_112 if p[0] != 'P112c-openwebui')
import parcours_p113s   # noqa: E402 — 5.6.113 (lot 7) : style « Épuré » (1920 et 390 px, clair et sombre, menu, bascule vers Classique)
PARCOURS = PARCOURS + tuple(parcours_p113s.PARCOURS)
import parcours_p113r   # noqa: E402 — 5.6.113 (lot 9) : Réunions (micro et transcription simulés)
PARCOURS = PARCOURS + tuple(parcours_p113r.PARCOURS)
import parcours_p113n   # noqa: E402 — 5.6.113 (lot 8) : notes d'Aujourd'hui (fenêtre flottante, saisie, dossier, commandes « / », pièces, 390 px)
PARCOURS = PARCOURS + parcours_p113n.PARCOURS_113N
import parcours_p113o   # noqa: E402 — 5.6.113 (lot 12) : Ordalie par le navigateur supervisé, contre une page Ordalie simulée locale
PARCOURS = PARCOURS + parcours_p113o.PARCOURS_113O
import parcours_p113w   # noqa: E402 — 5.6.113 : rubrique Paramètres › Open WebUI (depuis le menu des rubriques), sections repliées de Connexions
PARCOURS = PARCOURS + parcours_p113w.PARCOURS
import parcours_p113p   # noqa: E402 — 5.6.113 (RGPD) : « Données d'une personne » (recherche, export, aperçu, anonymisation confirmée)
PARCOURS = PARCOURS + parcours_p113p.PARCOURS
import parcours_p113m   # noqa: E402 — 5.6.113 (lot 12) : réponses aux courriels par Ordalie (messagerie IMAP et page Ordalie simulées)
PARCOURS = PARCOURS + parcours_p113m.PARCOURS_113M
import parcours_p113d   # noqa: E402 — 5.6.113 (RGPD) : Paramètres › Données et conservation
PARCOURS = PARCOURS + parcours_p113d.PARCOURS
import parcours_p114i   # noqa: E402 — 5.6.114 (lot interface) : adresse avec ?p=, icône des pages, État du système
PARCOURS = PARCOURS + parcours_p114i.PARCOURS
import parcours_p114l   # noqa: E402 — 5.6.114 (lot L4) : Open WebUI sur ce poste (faux uv, faux Open WebUI)
PARCOURS = PARCOURS + parcours_p114l.PARCOURS
import parcours_p115l3   # noqa: E402 — 5.6.115 (lot L3) : Aujourd'hui sans mouvement et sur un écran, Conversations IA, détails techniques
PARCOURS = PARCOURS + parcours_p115l3.PARCOURS
import parcours_p115l2   # noqa: E402 — 5.6.115 (lot L2) : À relire et Courriels (variante bloquée, envoi programmé, répondre plus tard, un écran, « Plus », relance)
PARCOURS = PARCOURS + parcours_p115l2.PARCOURS
import parcours_p115l1   # noqa: E402 — 5.6.115 (lot L1) : Missions et assistant (sans dossier, sorties du choix, un clic, stabilité, un écran, mode simple)
PARCOURS = PARCOURS + parcours_p115l1.PARCOURS
import parcours_p116l1   # noqa: E402 — 5.6.116 (lot L1) : gros courriel lu en deux temps, lettre faite d'une image, erreur en clair
PARCOURS = PARCOURS + parcours_p116l1.PARCOURS
import parcours_p116l3   # noqa: E402 — 5.6.116 (lot L3) : Courriels allégée (barre sur une ligne, Classer…, liste, colonne des dossiers, erreurs en clair)
PARCOURS = PARCOURS + parcours_p116l3.PARCOURS
import parcours_p116l2   # noqa: E402 — 5.6.116 (lot L2) : « Répondre avec l'IA » guidé, créneaux de l'agenda dans la réponse, Paramètres › Agenda
PARCOURS = PARCOURS + parcours_p116l2.PARCOURS
import parcours_p116l4   # noqa: E402 — 5.6.116 (lot L4) : projets Open WebUI (faux Open WebUI : création, instructions délimitées, réglage, panne)
PARCOURS = PARCOURS + parcours_p116l4.PARCOURS
import parcours_p117b   # noqa: E402 — 5.6.117 (lot B) : revue des documents (Fichiers › Revue), passage cité surligné, correction motivée, pause de l'IA
PARCOURS = PARCOURS + parcours_p117b.PARCOURS
import parcours_p117c   # noqa: E402 — 5.6.117 (lot C) : convention d'honoraires et lettre de mission (questionnaire prérempli, Word, PDF), Docassemble facultatif
PARCOURS = PARCOURS + parcours_p117c.PARCOURS
import parcours_p117e   # noqa: E402 — 5.6.117 (lot E) : galerie de l'avatar vocal (Paramètres › Voix, volet vocal), Mon image, clignement
PARCOURS = PARCOURS + parcours_p117e.PARCOURS
import parcours_p117a   # noqa: E402 — 5.6.117 (lot A) : « Vérifier les parties », fiches Infogreffe, veille en lecture partielle (registres simulés)
PARCOURS = PARCOURS + parcours_p117a.PARCOURS
import parcours_p117v   # noqa: E402 — 5.6.117 : volet de l'assistant (Envoyer lisible en sombre, Historique à gauche, Ouvrir en grand et Réduire)
PARCOURS = PARCOURS + parcours_p117v.PARCOURS
import parcours_p117n   # noqa: E402 — 5.6.117 : Notes agrandies sur toute la largeur
PARCOURS = PARCOURS + parcours_p117n.PARCOURS
import parcours_p117f2   # noqa: E402 — 5.6.117 (lot F, F4) : signature de plusieurs PDF (Documenso simulé), Certificat24 dans Paramètres, fenêtre à 390 px
PARCOURS = PARCOURS + parcours_p117f2.PARCOURS
import parcours_p117f   # noqa: E402 — 5.6.117 (lot F) : explorateur de fichiers (vue « Par répertoire » d'un dossier, page « Explorateur de fichiers », corbeille)
PARCOURS = PARCOURS + parcours_p117f.PARCOURS
import parcours_p117d   # noqa: E402 — 5.6.117 (lot D) : sources américaines et Harvey désactivées par défaut (Paramètres › Connexions), comparaison dans la recherche juridique
PARCOURS = PARCOURS + parcours_p117d.PARCOURS
import parcours_p117g   # noqa: E402 — 5.6.117 (lot G) : Courriels — Résumer, Répondre par IA, Classer automatiquement, bandeau Annuler, Derniers classements (fausse messagerie)
PARCOURS = PARCOURS + parcours_p117g.PARCOURS
import parcours_p117h   # noqa: E402 — 5.6.117 (lot H) : pièces au soutien d'un acte, demandées à l'assistant (bordereau, tableau à valider, format, PDF produits)
PARCOURS = PARCOURS + parcours_p117h.PARCOURS
import parcours_p117m   # noqa: E402 — 5.6.117 (lot M) : poste macOS simulé (IA locale sans commande Linux, Open WebUI du poste « pas encore sous macOS »)
PARCOURS = PARCOURS + parcours_p117m.PARCOURS
import parcours_p118h   # noqa: E402 — 5.6.118 (lot H, H2) : alertes regroupées dans la file commune, file filtrée par type, carte rouverte (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118h.PARCOURS
import parcours_p118i   # noqa: E402 — 5.6.118 (lot I, I1 et I2) : Missions — accord de mission et échanges réellement effectués (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118i.PARCOURS
import parcours_p118w   # noqa: E402 — 5.6.118 (lot H, H1 et H3) : lecteur commun, « Pourquoi cette proposition ? » et « Informations à compléter » (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118w.PARCOURS
import parcours_p118d   # noqa: E402 — 5.6.118 (lot K2) : étape du navigateur demandée sur le serveur, en attente d'un poste puis confiée à un poste appairé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118d.PARCOURS
import parcours_p118k   # noqa: E402 — 5.6.118 (lot K1) : profils de sites (Paramètres) ; navigateur supervisé sur pages locales : prépare, ne soumet jamais, main rendue (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118k.PARCOURS
import parcours_p118f   # noqa: E402 — 5.6.118 (lot D, lot O) : devis demandé à l'assistant → fiche, questions, brouillon Invoice Ninja simulé, PDF rouvert, projet de courriel avec la pièce jointe (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118f.PARCOURS
import parcours_p118e   # noqa: E402 — 5.6.118 (lot E, E1 et E4) : moteur local compatible OpenAI (Paramètres › IA, faux moteur, rôle) et « Refuser » de 3 s avant l'envoi (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118e.PARCOURS
import parcours_p118p   # noqa: E402 — 5.6.118 (lot P) : archive ZIP analysée dans l'explorateur (lus, non lus, doublon) ; Convertir Word → Markdown → Word et Word → PDF (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118p.PARCOURS
import parcours_p118m   # noqa: E402 — 5.6.118 (lot M) : Paramètres › Open WebUI — connecteurs recopiés, OAuth à relier, clés des registres jamais recopiées, AxiorHub serveur MCP, moteur local (faux Open WebUI ; 1920, 390 px)
PARCOURS = PARCOURS + parcours_p118m.PARCOURS
import parcours_p118j   # noqa: E402 — 5.6.118 (lot J, J1 et J2) : qualification des modèles par tâche (Paramètres › IA, mesure en travail de fond) et essai guidé avec un dossier fictif (guide ; 1920, 390 px)
PARCOURS = PARCOURS + parcours_p118j.PARCOURS
import parcours_p118o   # noqa: E402 — 5.6.118 (lot O, cas 1) : mission « Réponds aux dernières conclusions de MARTIN » → questions regroupées → résultat complet à valider → validation de l'ensemble → correction ciblée (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118o.PARCOURS
import parcours_p118r   # noqa: E402 — 5.6.118 (lots O4 et O5) : même mission découpée en six sous-missions (adversaire, dossier, droit, recherches complémentaires, rédaction, relecture contradictoire) → note de synthèse, questions au client, couverture, comparaison, paragraphes et sources (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118r.PARCOURS
import parcours_p118a   # noqa: E402 — 5.6.118 (lot O, cas 2) : mission « Rédige les CGV de la société KERVILAC » → questions regroupées → acte complet à valider (Word, PDF rouvert) → validation → correction ciblée (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118a.PARCOURS
import parcours_p118q   # noqa: E402 — 5.6.118 (lot O, cas 3) : mission « Prépare le transfert de siège de ZORVAL » → formalité prête « En attente d'un poste connecté » → poste simulé sur le faux Guichet unique, sans soumettre ni payer → récapitulatif contrôlé → validation (1920, 390 px)
PARCOURS = PARCOURS + parcours_p118q.PARCOURS
import parcours_p119e   # noqa: E402 — 5.6.119 (lot C, C1) : décision inventée → « À relire » et « Ce qui n'a pas pu être vérifié » dans la carte (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119e.PARCOURS
import parcours_p119f   # noqa: E402 — 5.6.119 (lot C, C2) : un article de loi à deux dates, côte à côte (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119f.PARCOURS
import parcours_p119o   # noqa: E402 — 5.6.119 (lot F, F5) : Unsloth sur le serveur installé par paquet (récapitulatif, Installer, progression, Réglage proposé, Appliquer, essai) ; Libérer les cartes et recharger (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119o.PARCOURS
import parcours_p119q   # noqa: E402 — 5.6.119 (lot F, F6) : entraînement simplifié (activer, jeu anonymisé, lancer, comparer, adopter, revenir ; 1920, 390 px)
PARCOURS = PARCOURS + parcours_p119q.PARCOURS
import parcours_p119s   # noqa: E402 — 5.6.119 (audit 5.6.118, R02) : facturation — fichiers locaux vérifiés et état chez le prestataire ; « Vérifier chez le prestataire » (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119s.PARCOURS
import parcours_p119a   # noqa: E402 — 5.6.119 (lot A, A2 et A3) : mode léger sur page locale ; page publique lue sans navigateur puis bascule (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119a.PARCOURS
import parcours_p119c   # noqa: E402 — 5.6.119 (lot A4) : enregistrer un parcours, brouillon de profil comparé, nouvelle version jamais activée (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119c.PARCOURS
import parcours_p119k   # noqa: E402 — 5.6.119 (lot D, D2) : LegalMCP dans Paramètres › Connexions (désactivé, PACER désactivés, Clio un par un, installation refusée sans empreinte valide ; 1440, 390 px, sombre)
PARCOURS = PARCOURS + parcours_p119k.PARCOURS
import parcours_p119l   # noqa: E402 — 5.6.119 (lot C, C7) : registres norvégien et tchèque (Paramètres › Sources, activation), droit autrichien (RIS), registre étranger lu depuis « Vérifier les parties » (1440, 390 px, sombre)
PARCOURS = PARCOURS + parcours_p119l.PARCOURS
import parcours_p119m   # noqa: E402 — 5.6.119 (lot C, C3) : Service-Public et Annuaire (fiche des Paramètres, import de fichiers déposés, coordonnées de la juridiction ; 1440, 390 px, sombre)
PARCOURS = PARCOURS + parcours_p119m.PARCOURS
import parcours_p119d   # noqa: E402 — 5.6.119 (lot B, B1) : corrections répétées → règle proposée dans « À retenir ? » (Voir les exemples) → Retenir → appliquée au projet suivant (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119d.PARCOURS
import parcours_p119v   # noqa: E402 — 5.6.119 (lot C, C5) : compétences du cabinet — activation avec contrôle de qualité et version épinglée ; égalité → l'assistant demande laquelle utiliser (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119v.PARCOURS
import parcours_p119h   # noqa: E402 — 5.6.119 (lot C, C4) : formulaire PDF sans champs — zones repérées, déplacées sur l'aperçu, validées pour le millésime, remplissage par surimpression (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119h.PARCOURS
import parcours_p119t   # noqa: E402 — 5.6.119 (lot B, B2) : export OpenTelemetry d'une période (lignes JSON), échanges en spans enfants, aucun envoi (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119t.PARCOURS
import parcours_p119i   # noqa: E402 — 5.6.119 (lot D1) : accueil Fonoster — réglages, état (faux serveur), appel d’essai simulé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119i.PARCOURS
import parcours_p119x   # noqa: E402 — 5.6.119 (C8) : « Placer mes tâches » (P119x), carte mentale Freeplane (P119y), impôt latent par enveloppe (P119z) (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119x.PARCOURS
import parcours_p119j   # noqa: E402 — 5.6.119 (lot E) : roue crantée « Forcer l’IA, les compétences ou les connecteurs » (P119j), local strict et modèle forcé muet (P119n), feuille du bas et égalité de deux compétences (P119g) (1920, 390 px)
PARCOURS = PARCOURS + parcours_p119j.PARCOURS
import parcours_p119r   # noqa: E402 — 5.6.119 (audit 5.6.118, R04) : interface et état fiables — une action principale par carte, détails repliés, même identifiant de livrable (Aujourd'hui, Courriels, Produire, dossier, assistant ; 1920 × 1080, 125 %, 390 px)
PARCOURS = PARCOURS + parcours_p119r.PARCOURS
import parcours_p119w   # noqa: E402 — 5.6.119 (lot V) : volet de l'assistant allégé (réponse visible, une ligne d'actions, Réessayer, rangée d'envoi en icônes, Ctrl+Entrée) et contrastes du mode sombre ≥ 4,5:1 (volet et écrans principaux ; 1920, 390 px)
PARCOURS = PARCOURS + parcours_p119w.PARCOURS
import parcours_p120s   # noqa: E402 — 5.6.120 (lot S2) : messagerie Microsoft 365 sans mot de passe — avertissement, connexion (faux Microsoft), tests de lecture et d’envoi par XOAUTH2 sans message, mode Microsoft (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120s.PARCOURS
import parcours_p120m   # noqa: E402 — 5.6.120 (lot M) : messagerie par adresse et mot de passe — serveurs trouvés, motif d’un refus, réglage à la main prérempli, test réussi puis enregistrement, Outlook.com vers la connexion Microsoft, carte du guide (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120m.PARCOURS
import parcours_p120a   # noqa: E402 — 5.6.120 (lot AV) : carte de l'avatar sur Aujourd'hui — clic (accueil dit, à l'écoute, fenêtre flottante non ouverte), second clic (micro coupé), « + », clavier, micro refusé, dictée absente, sombre, contrastes, 390 px
PARCOURS = PARCOURS + parcours_p120a.PARCOURS
import parcours_p120f   # noqa: E402 — 5.6.120 (lot FO) : carte « Accueil téléphonique » (Paramètres, guide, /accueil-administratif) — Twilio ou Fonoster, ligne SIP fictive, jeton de liaison jamais affiché, installation « Bientôt disponible », état et appel d’essai simulé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120f.PARCOURS
import parcours_p120c   # noqa: E402 — 5.6.120 (lot CX) : connexions guidées — agenda Nextcloud par la page de Nextcloud, assistants Google et Microsoft pas à pas, mode accompagné sur une fausse console (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120c.PARCOURS
import parcours_p120p   # noqa: E402 — 5.6.120 (lot P) : « Analyse les documents de procédure ci-joints… » dans le volet → plan avant l’envoi → carte unique « Résultat à valider » → dates cochées par agenda (Google en échec repris seul) → brouillon déposé (faux IMAP), rien d’envoyé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120p.PARCOURS
import parcours_p120r   # noqa: E402 — 5.6.120 (lot PR) : Produire en cartes — carte → questions en cartes → récapitulatif → mission ; volet « Je vois », « Cherche dans le dossier », « Retiens » à la voix, contexte d’écran joint à la demande ; assignation en cartes ; 1920 et 390 px, clair et sombre
PARCOURS = PARCOURS + parcours_p120r.PARCOURS
import parcours_p120x   # noqa: E402 — 5.6.120 (lot MM) : missions guidées — Prospect (courriel → carte à quatre éléments → barème → lettre de mission → brouillon avec le PDF exact) et Contentieux (nouveautés, dates, projet mis à jour sans perdre les corrections, bordereau, version remise, compte rendu) ; 1920 et 390 px
PARCOURS = PARCOURS + parcours_p120x.PARCOURS
import parcours_p120q   # noqa: E402 — 5.6.120 (lot QA) : droit applicable — réglage du cabinet avec l’écran « ce qui change », confirmation journalisée, champ « Droit applicable » du dossier (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120q.PARCOURS
import parcours_p120e   # noqa: E402 — 5.6.120 (lot EC) : espace client — invitation relue et lien rendu une fois, version exacte publiée, activation avec double authentification obligatoire, Accueil et Documents (390, 1920 px, sombre), fichier piégé refusé, cloisonnement, « Voir comme ce client », révocation
PARCOURS = PARCOURS + parcours_p120e.PARCOURS
import parcours_p120b   # noqa: E402 — 5.6.120 (lot AB) : Situation du cabinet et du dossier — quatre rubriques, vue détaillée, synthèse sourcée IA en pause, confrère désigné, relais, confrère limité au dossier délégué, interventions, révocation (1920, 390 px, sombre)
PARCOURS = PARCOURS + parcours_p120b.PARCOURS
import parcours_p120xm   # noqa: E402 — 5.6.120 (lot MM, MM3) : modèles de mission métier expérimentaux — prud’hommes depuis Produire (calculs par le code), désordres après travaux depuis la fiche du dossier (index, chronologie, preuves rattachées) ; 1920 et 390 px
PARCOURS = PARCOURS + parcours_p120xm.PARCOURS
import parcours_p120qb   # noqa: E402 — 5.6.120 (lot QB) : version Québec — délais du registre québécois et ordonnance du dossier qui prime, états d’un acte jusqu’à « accepté » (refus sans preuve), circuit Lexius, ouverture de mandat, services français masqués (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120qb.PARCOURS
import parcours_p120qc   # noqa: E402 — 5.6.120 (lot QC) : facturation d’un cabinet québécois (taux datés, lieu de fourniture, TPS et TVQ en CAD) et relevé du fidéicommis (couverture, avance ≠ règlement, contre-écriture, export CSV) ; 1920 et 390 px
PARCOURS = PARCOURS + parcours_p120qc.PARCOURS
import parcours_p120qd   # noqa: E402 — 5.6.120 (lot QD) : version Québec — Confidentialité et Loi 25 (EFVP signée, flux et entente, incident, demande), sources (liens seulement), langue, registres des entreprises (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120qd.PARCOURS
import parcours_p120st   # noqa: E402 — 5.6.120 (lot ST) : standard du cabinet — quatre rubriques, appel simulé par le pont factice (annonce de l’assistante automatique, urgence, créneau « à confirmer », message audio et transcription), conservation proposée, appel confié à l’assistante, IA en pause (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120st.PARCOURS
import parcours_p120pv   # noqa: E402 — 5.6.120 (lot PV2) : plusieurs postes sans serveur — relier, rôle à l'adhésion, « Ne rien perdre », autorité de secours, fusion des champs distincts, conflit tranché, bascule (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120pv.PARCOURS
import parcours_p120pv3   # noqa: E402 — 5.6.120 (lots PV3, PV6) : méthodes du cabinet — exporter, importer en aperçu (conflit gardé local, décision appliquée), parcours signé, quarantaine, relecture par l’avocat, expérimental dans Produire, paquet piégé refusé ; 1920 et 390 px
PARCOURS = PARCOURS + parcours_p120pv3.PARCOURS
import parcours_p120pv5   # noqa: E402 — 5.6.120 (lot PV5) : de la demande au règlement, IA en pause, à la main — accord inscrit puis signé, version remise au registre des remises, forfait facturable, facture préparée, émise et réglée, engagements restants (1920, 390 px)
PARCOURS = PARCOURS + parcours_p120pv5.PARCOURS
import parcours_p121d   # noqa: E402 — 5.6.121 (lot RD) : « Rédiger la réponse » en direct — premier mot < 2 s, correction pendant l'écriture, Arrêter, Recommencer, créneau corrigé en fin de flux, Plus court, rien d'enregistré sans geste, modèle occupé → arrière-plan
PARCOURS = PARCOURS + parcours_p121d.PARCOURS
import parcours_p121u   # noqa: E402 — 5.6.121 (lot UI) : Aujourd'hui « Essentiel » par défaut (sans défilement à 1366 × 768, 12 cliquables au plus, < 300 ms, rien qui bouge), Me résumer ma journée sans micro, avatar vivant, Tout voir, Affichage complet mémorisé, sombre, 1920, 390 px, moins d'animations
PARCOURS = PARCOURS + parcours_p121u.PARCOURS
import parcours_p121m   # noqa: E402 — 5.6.121 (lots MP et PS) : « Masquer une pièce » — relecture, copie masquée, table chiffrée, remise des noms (P121m) ; pièce brute refusée avant une IA externe, archive bloquée, relevé « ce qui part » exporté en CSV et PDF (P121p) (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121m.PARCOURS
import parcours_p121i   # noqa: E402 — 5.6.121 (lot PI) : antériorités d'une marque (INPI, EUIPO simulés) — ce qui part montré, pistes datées avec lien officiel, pièce datée au dossier, échéance après accord
PARCOURS = PARCOURS + parcours_p121i.PARCOURS
import parcours_p121o   # noqa: E402 — 5.6.121 (lot PI) : brevets de l'OEB (OPS simulé) — confirmation d'un nom du cabinet, statut légal et famille, pièce datée, quota lisible
PARCOURS = PARCOURS + parcours_p121o.PARCOURS
import parcours_p121s   # noqa: E402 — 5.6.121 (lot SX) : métarecherche intégrée (réglage, test, aperçu de ce qui part, recherche sur faux moteurs, panne) ; SearXNG installé en quelques clics sur le serveur simulé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121s.PARCOURS
import parcours_p121f   # noqa: E402 — 5.6.121 (lot FA) : onglet « Facturation » du dossier — barème des diligences confirmé, carte « Facture prête à relire », sources de la convention, ajustement motivé, brouillons sans double facturation, diligence du barème, fiche de pré-facturation (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121f.PARCOURS
import parcours_p121r   # noqa: E402 — 5.6.121 (lot FA) : relances graduées — relance appuyée d’un professionnel (40 €, L441-10, D441-5), mise en demeure d’un consommateur sans mention professionnelle et refusée sans signature, échéancier accordé (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121r.PARCOURS
import parcours_p121b   # noqa: E402 — 5.6.121 (lot FA) : tableau de bord, relevés CSV et OFX, rapprochement proposé puis validé, trésorerie du dossier, aucun doublon (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121b.PARCOURS
import parcours_p121a   # noqa: E402 — 5.6.121 (lot DA) : Docassemble — bouton « Régler la connexion Docassemble » vers la fiche, présentation avant tout bouton (ce qu'il permet, taille, ressources, licence), installation simulée, Relier (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121a.PARCOURS
import parcours_p121w   # noqa: E402 — 5.6.121 (lot OW) : Paramètres › Open WebUI — veille des versions (correctif de sécurité, non encore essayée), version au banc à confirmer, retour automatique, fonctions qui doublent AxiorHub ; couper et rallumer la veille (aucune lecture réelle)
PARCOURS = PARCOURS + parcours_p121w.PARCOURS
import parcours_p121g   # noqa: E402 — 5.6.121 (lot SG) : signature électronique — page et envoi DocuSeal simulé (P121g), horodatage RFC 3161 et coffre de preuve (P121h), acte d'avocat électronique supervisé sur faux site (P121e) ; 1920, 390 px
PARCOURS = PARCOURS + parcours_p121g.PARCOURS
import parcours_p121x   # noqa: E402 — 5.6.121 (lots OT et AG) : agents et outils de l'IA — plan visible (niveaux, rien avant « Exécuter »), lectures puis révision, propositions confirmées d'un clic, arrêt (P121x) ; galerie, fiche d'après une phrase, essai sans effet, agent activé puis en pause (P121y) ; 390 px, sombre
PARCOURS = PARCOURS + parcours_p121x.PARCOURS
import parcours_p121k   # noqa: E402 — 5.6.121 (lot OS) : recherches ouvertes — depuis le dossier, finalité obligatoire, ce qui part montré, RDAP, archives, certificats et site simulés, fiche entreprise, pièce datée, journal (390 px, sombre)
PARCOURS = PARCOURS + parcours_p121k.PARCOURS
import parcours_p121j   # noqa: E402 — 5.6.121 (lots RG et QL) : registre RGPD du dossier et demande d'une personne jusqu'à la réponse validée, effacement proposé jamais exécuté sans l'administrateur (P121j) ; Loi 25 avec la source movahedi.ca simulée, jamais « conforme » (P121q) (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121j.PARCOURS
import parcours_p121c   # noqa: E402 — 5.6.121 (lot EC2) : espace client — questionnaire d’accueil joint à l’invitation, réponses déclarées par le client, accusé de réception d’un dépôt (heure du serveur, empreinte SHA-256), valeurs acceptées une à une dans la fiche (390, 1920 px)
PARCOURS = PARCOURS + parcours_p121c.PARCOURS
import parcours_p121v   # noqa: E402 — 5.6.121 (lot CO) : validation interne avant envoi au client — circuit collaborateur → associé, demande, partage refusé avant le dernier niveau, commentaire sur un passage, validation tracée, partage permis (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121v.PARCOURS
import parcours_p121l   # noqa: E402 — 5.6.121 (lot CO) : répartition et charge — seuils, attribution en un geste, alertes de surcharge, réaffectation journalisée avec les tâches, vue du collaborateur (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121l.PARCOURS
import parcours_p121z   # noqa: E402 — 5.6.121 (lot RR) : panneau de l'assistant, « Réponse rapide » — bouton à gauche d'Envoyer, premier mot < 1 s, réponse en direct avec « à vérifier » et le modèle, aucune mission, Ctrl+Maj+Entrée, Arrêter, Approfondir, refus lisible, 390 px, sombre
PARCOURS = PARCOURS + parcours_p121z.PARCOURS
import parcours_p121n   # noqa: E402 — 5.6.121 (lot PL) : premier lancement — premier écran (« Confiez un travail », trois cartes), dossier fictif « en vrai » chronométré jusqu'au Word, corriger, valider, « Et pour votre cabinet ? », exemple préparé, dossier de travail créé d'office ; poste trop faible (deux choix, consentement, aucune bascule silencieuse)
PARCOURS = PARCOURS + parcours_p121n.PARCOURS
import parcours_p121pc   # noqa: E402 — 5.6.121 (lot PC) : « Prendre en charge » — Préparer ma réponse (dossier retrouvé, projet, pièces utilisées, ce qui manque, une question, dépôt sur geste ; sans dossier) (P121h2) ; Relire ce contrat et Faire le point (P121o2)
PARCOURS = PARCOURS + parcours_p121pc.PARCOURS
import parcours_p121b2   # noqa: E402 — 5.6.121 (lots PB et PM) : bureau de l'avocat — Confiez un travail, trois listes, ouverture directe avec zoom, Terminé seulement avec preuve (P121b2) ; préréglage « Cabinet individuel · France », ce que l'assistant peut lire, ce que le logiciel a retenu de vous (P121r2)
PARCOURS = PARCOURS + parcours_p121b2.PARCOURS
import parcours_p121sv   # noqa: E402 — 5.6.121 (lot SVA) : utile sans dizaines de validations — budgets de gestes (Préparer ma réponse, Relire ce contrat, Faire le point : deux gestes), choix dits en une ligne, messagerie reliée au moment du dépôt puis reprise, « À vérifier » réservé
PARCOURS = PARCOURS + parcours_p121sv.PARCOURS
import parcours_p121ms   # noqa: E402 — 5.6.121 (lot P12, PL6) : poste trop faible — IA du serveur du cabinet (lien pour relier, choix, rédaction par le serveur simulé, serveur occupé)
PARCOURS = PARCOURS + parcours_p121ms.PARCOURS
import parcours_p121q2   # noqa: E402 — 5.6.121 (lot SVB) : « Ce que le logiciel a retenu de vous » — préférence apprise de corrections concordantes, indicateur « Vos corrections ont baissé de … % », qualité des brouillons, « Retirer », seuil réglé (P121q2) ; 1920 et 390 px
PARCOURS = PARCOURS + parcours_p121q2.PARCOURS
import parcours_p121qc   # noqa: E402 — 5.6.121 (lot QC) : cabinet québécois — signature sans acte d’avocat électronique ni e-Barreau, cadre LCCJTI ; barème et facturation en dollars « avant taxes » (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121qc.PARCOURS
import parcours_p121qb   # noqa: E402 — 5.6.121 (lots QB et MC) : dossier québécois — Faire le point (échéance du registre québécois, renvoi vers l’onglet Juridiction), Relire ce contrat (playbook québécois) (P121qb) ; Importer vos modèles — analyse, validation un par un (P121mc)
PARCOURS = PARCOURS + parcours_p121qb.PARCOURS
import parcours_p121qa   # noqa: E402 — 5.6.121 (lots QA et CJ) : Québec — préréglage proposé selon le droit, aucune bascule sans confirmation, premier écran québécois (P121qa) ; cadrage de l'IA (avancé) — couches, brouillon, essai à blanc, activation, retour à l'origine (P121cj)
PARCOURS = PARCOURS + parcours_p121qa.PARCOURS
import parcours_p121pk   # noqa: E402 — 5.6.121 (lot PK) : packs de droit — liste des onze droits, pack allemand « à vérifier », version du cabinet enregistrée, comparée, origine rétablie (1920, 390 px)
PARCOURS = PARCOURS + parcours_p121pk.PARCOURS
import parcours_p121pe   # noqa: E402 — 5.6.121 (lot PE) : présentable à des avocats étrangers — droit allemand en allemand, droit anglais en anglais : bandeau « cadrage seulement », dossier fictif neutre, Aujourd'hui, Paramètres › Droit applicable, onglet Juridiction sans institution française
PARCOURS = PARCOURS + parcours_p121pe.PARCOURS
import parcours_p121pf   # noqa: E402 — 5.6.121 (lot PF) : facturation et Toutes les fonctions d'un cabinet d'un autre droit (allemand en allemand, États-Unis en anglais) : taxe du pack annoncée non relue ou aucune taxe, confirmation de l'avocat, devise du profil, ni taxe canadienne ni plateforme ou fonction française
PARCOURS = PARCOURS + parcours_p121pf.PARCOURS
import parcours_p122b   # noqa: E402 — 5.6.122 (lot RW2) : vue scindée « Rédiger à deux » sans serveur de documents — contrôle daté, formulaire officiel en révision, rejet, clause et annulation, nouvelle version à côté de l'original intact, export Word, 390 px
PARCOURS = PARCOURS + parcours_p122b.PARCOURS
import parcours_p122c   # noqa: E402 — 5.6.122 (lots PT1 à PT4) : Paramètres rangés par besoin — Droit applicable et packs, désactiver un pack, outils réglés par le droit, recherche réglage par réglage, Essentiel / Tout, Aujourd'hui par défaut, 390 px
PARCOURS = PARCOURS + parcours_p122c.PARCOURS
import parcours_p122e   # noqa: E402 — 5.6.122 (§ 0 Adoption) : Nos garanties, socle et maturité des fonctions, panneau allégé, 390 px
PARCOURS = PARCOURS + parcours_p122e.PARCOURS
import parcours_p122d   # noqa: E402 — 5.6.122 (lot MT) : modèles d'actes du cabinet — import, blancs → formulaire (familles, même valeur partout, ignorer), zones, validation ; « prépare les statuts de… » → carte préremplie, production contrôlée, 390 px
PARCOURS = PARCOURS + parcours_p122d.PARCOURS
import parcours_p122f   # noqa: E402 — 5.6.122 (AD2/AD12) : Paramètres › Accès à distance — Tailscale ou Headscale, étapes, métadonnées et rappel AD7, mot-clé, 390 px
PARCOURS = PARCOURS + parcours_p122f.PARCOURS
import parcours_p122g   # noqa: E402 — 5.6.122 (AD13) : complément Outlook à côté du complément Word — section, installation, manifeste téléchargé (lecture seule), 390 px
PARCOURS = PARCOURS + parcours_p122g.PARCOURS
import parcours_p122h   # noqa: E402 — 5.6.122 (lot « Ma voix ») : Paramètres › Voix › « Ma voix » — accord, faux micro, extrait trop court refusé, extrait gardé et déposé sur un faux Chatterbox local, utiliser, tester, supprimer, 390 px
PARCOURS = PARCOURS + parcours_p122h.PARCOURS
import parcours_p122i   # noqa: E402 — 5.6.122 (lot CJ5, A1 à A3) : contrôles du dossier sans IA — textes à la date du contrat, prix, registre étranger en relevé manuel, 390 px, sombre
PARCOURS = PARCOURS + parcours_p122i.PARCOURS
import parcours_p122j   # noqa: E402 — 5.6.122 (lot IE) : Confidentialité et secret professionnel — encadré, niveaux, bouton rouge « Confier quand même », autorisation durable puis retrait, 390 px, sombre
PARCOURS = PARCOURS + parcours_p122j.PARCOURS
import parcours_p122k   # noqa: E402 — 5.6.122 (CJ6, R29) : volet d'aperçu — pièce précédente et suivante, « Ajouter au bordereau », 390 px, sombre
PARCOURS = PARCOURS + parcours_p122k.PARCOURS
import parcours_p122l   # noqa: E402 — 5.6.122 (lot US) : Unsloth Studio, moteur local par défaut — préparer (script et empreinte), choix, 390 px, sombre
PARCOURS = PARCOURS + parcours_p122l.PARCOURS
import parcours_p122m   # noqa: E402 — 5.6.122 (HV1) : relire comme le confrère adverse — objections, preuve, raisonnement, correction appliquée en révision
PARCOURS = PARCOURS + parcours_p122m.PARCOURS
import parcours_p122n   # noqa: E402 — 5.6.122 (HV2) : reprise après une nouvelle pièce — rattacher, sélectionner, mesurer, conserver, valider
PARCOURS = PARCOURS + parcours_p122n.PARCOURS
import parcours_p122o   # noqa: E402 — 5.6.122 (correctif) : relecture d'un Word face à une pièce, alerte dans Aujourd'hui
PARCOURS = PARCOURS + parcours_p122o.PARCOURS
import parcours_p122p   # noqa: E402 — 5.6.122 (lot DM) : deux droits applicables
PARCOURS = PARCOURS + parcours_p122p.PARCOURS
import parcours_p122q   # noqa: E402 — 5.6.122 (lot FI, FI3) : interface en finnois
PARCOURS = PARCOURS + parcours_p122q.PARCOURS
import parcours_p122r   # noqa: E402 — 5.6.122 (HV7) : vérifier avant remise
PARCOURS = PARCOURS + parcours_p122r.PARCOURS
import parcours_p122s   # noqa: E402 — 5.6.122 (HV8) : recommandation stratégique
PARCOURS = PARCOURS + parcours_p122s.PARCOURS
import parcours_p122t   # noqa: E402 — 5.6.122 (HV9) : vérification du raisonnement juridique
PARCOURS = PARCOURS + parcours_p122t.PARCOURS
import parcours_p122u   # noqa: E402 — 5.6.122 (HV10) : continuité du travail
PARCOURS = PARCOURS + parcours_p122u.PARCOURS
import parcours_p122v   # noqa: E402 — 5.6.122 (HV11) : mémoire des négociations
PARCOURS = PARCOURS + parcours_p122v.PARCOURS
import parcours_p122w   # noqa: E402 — 5.6.122 (HV12) : suivi après signature ou jugement
PARCOURS = PARCOURS + parcours_p122w.PARCOURS
import parcours_p122x   # noqa: E402 — 5.6.122 (HV13) : apprentissage du cabinet
PARCOURS = PARCOURS + parcours_p122x.PARCOURS
import parcours_p122y   # noqa: E402 — 5.6.122 (HV7 suite) : vérifier avant remise sur un portail
PARCOURS = PARCOURS + parcours_p122y.PARCOURS
import parcours_p122z   # noqa: E402 — 5.6.122 (HV7 suite) : vérifier avant remise dans l'espace client
PARCOURS = PARCOURS + parcours_p122z.PARCOURS
import parcours_p122hn   # noqa: E402 — 5.6.122 (lot HN) : contrôle approfondi en quatre étapes (négociation)
PARCOURS = PARCOURS + parcours_p122hn.PARCOURS
import parcours_p122hn2   # noqa: E402 — 5.6.122 (lot HN) : nouvelle pièce, modifications préparées et vérifiées
PARCOURS = PARCOURS + parcours_p122hn2.PARCOURS
import parcours_p122a   # noqa: E402 — 5.6.122 (lot AGD) : panneau de l'assistant, « inscris dans mon agenda … » — carte sans mission ni modèle, inscription, suites sans envoi, annulation, Ctrl+Entrée, « Ce n'est pas une inscription », question en mission, volet compact, 390 px
PARCOURS = PARCOURS + parcours_p122a.PARCOURS
import parcours_p127   # noqa: E402 — 5.6.127 (lots AP et NA) : notes faites sur des notes d'AxiorHub, dates douteuses de l'agenda
PARCOURS = PARCOURS + parcours_p127.PARCOURS
import parcours_p128   # noqa: E402 — 5.6.128 (P16 à P18) : langue de la réponse, traduction, colonnes de la messagerie
PARCOURS = PARCOURS + parcours_p128.PARCOURS
import parcours_p128p   # noqa: E402 — 5.6.128 (P3) : grille de preuve de la Synthèse du dossier
PARCOURS = PARCOURS + parcours_p128p.PARCOURS
import parcours_p130   # noqa: E402 — 5.6.130 : « Mon IA entraînée sur mes données » (cinq étapes, dossier relu, mise en service)
PARCOURS = PARCOURS + parcours_p130.PARCOURS
import parcours_p134   # noqa: E402 — 5.6.134 : modes de l'IA, IA de contrôle
PARCOURS = PARCOURS + parcours_p134.PARCOURS
import parcours_p135   # noqa: E402 — 5.6.135 : codes officiels sur le poste
PARCOURS = PARCOURS + parcours_p135.PARCOURS
import parcours_p132   # noqa: E402 — 5.6.132 : six étapes de configuration, validation groupée d’un dossier
PARCOURS = PARCOURS + parcours_p132.PARCOURS
import parcours_p118u   # noqa: E402 — 5.6.118 (lot L, L1 à L4) : bout en bout — pagination annulée, dix courriels sans quitter le lecteur, IA en pause et reprise sans perte, réseau coupé après une écriture, accès révoqué, tailles (1920, 1024 × 576, 390 px) ; en dernier
PARCOURS = PARCOURS + parcours_p118u.PARCOURS

# ------------------------------------------------------------------------------------------------ lancement
def _tranche(ident):
    """« P02g@2/4 » → ('P02g', (2, 4)) ; un identifiant simple → (ident, (1, 1))."""
    if '@' not in ident:
        return ident, (1, 1)
    base, _, frac = ident.partition('@')
    rang, _, total = frac.partition('/')
    rang, total = int(rang), int(total)
    if not 1 <= rang <= total:
        raise ValueError('tranche invalide : %s' % ident)
    return base, (rang, total)


DECOUPABLES = {'P02g': 4}      # parcours découpés en tranches quand plusieurs navigateurs tournent (le tour du menu : 93 pages, 45 min seul)
DUREES_PARCOURS = ROOT / '.durees-parcours.json'


def _durees():
    try:
        return json.loads(DUREES_PARCOURS.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def repartir(idents, processus, durees=None):
    """Groupes équilibrés par durée mesurée (la plus longue d'abord, vers le groupe le moins chargé) ; tranches pour les parcours découpables."""
    durees = _durees() if durees is None else durees
    taches = []
    for ident in idents:
        n = DECOUPABLES.get(ident, 1) if processus > 1 else 1
        taches.extend([ident] if n == 1 else ['%s@%d/%d' % (ident, i, n) for i in range(1, n + 1)])

    def estimation(t):
        base, (_, n) = _tranche(t)
        return durees.get(t) or durees.get(base, 180.0) / n
    groupes = [[] for _ in range(max(1, processus))]
    charges = [0.0] * len(groupes)
    for t in sorted(taches, key=estimation, reverse=True):
        i = charges.index(min(charges))
        groupes[i].append(t)
        charges[i] += estimation(t)
    return [g for g in groupes if g]


def lancer_parallele(navigateur, sortie, choisis, processus, voir=False):
    """Un processus (et un navigateur) par groupe ; chaque groupe va jusqu'au bout même après un échec ; résultats réunis à la fin."""
    import subprocess
    idents = list(choisis) or [i for i, _, _ in PARCOURS]
    groupes = repartir(idents, processus)
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    print('%d parcours en %d groupes simultanés.' % (len(idents), len(groupes)), flush=True)
    procs = []
    for n, groupe in enumerate(groupes, 1):
        dossier = sortie / ('groupe%d' % n)
        journal = open(sortie / ('groupe%d.log' % n), 'w', encoding='utf-8')
        cmd = [sys.executable, str(Path(__file__).resolve()), '--navigateur', navigateur, '--sortie', str(dossier),
               '--parcours', ','.join(groupe), '--continuer'] + (['--voir'] if voir else [])
        env = dict(os.environ, AXIORHUB_PARCOURS_GROUPE='1')
        procs.append((n, groupe, dossier, journal, subprocess.Popen(cmd, stdout=journal, stderr=subprocess.STDOUT, cwd=str(ROOT), env=env)))
        time.sleep(5)                           # démarrages décalés : les bancs ne préparent pas leur base au même instant
    resultats = []
    for n, groupe, dossier, journal, proc in procs:
        proc.wait()
        journal.close()
        try:
            lus = json.loads((dossier / 'resultats.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            lus = []
        vus = {x['parcours'] for x in lus}
        lus += [{'parcours': t, 'resultat': 'non lancé', 'secondes': 0} for t in groupe if t not in vus]
        resultats += lus
    durees = _durees()
    for x in resultats:
        if x['resultat'] in RESULTATS_BONS:
            durees[x['parcours']] = x['secondes']
            base, (_, n) = _tranche(x['parcours'])
            if n > 1:
                parts = [durees.get('%s@%d/%d' % (base, i, n)) for i in range(1, n + 1)]
                if all(parts):
                    durees[base] = round(sum(parts), 1)
    try:
        DUREES_PARCOURS.write_text(json.dumps(durees, indent=1, sort_keys=True), encoding='utf-8')
    except OSError:
        pass
    (sortie / 'resultats.json').write_text(json.dumps(resultats, ensure_ascii=False, indent=1), encoding='utf-8')
    for x in sorted(resultats, key=lambda x: x['parcours']):
        print('%-12s %-10s %7.1f s' % (x['parcours'], x['resultat'], x['secondes']))
    resume_github(resultats)
    echecs = [x['parcours'] for x in resultats if x['resultat'] not in RESULTATS_BONS]
    instables = [x['parcours'] for x in resultats if x['resultat'] == 'instable']
    if instables:
        print('Parcours instables (réussis à la seconde tentative, à corriger à la source) : ' + ', '.join(instables))
    print('%d parcours réussis sur %d%s' % (len(resultats) - len(echecs), len(resultats),
                                          (' ; en défaut : ' + ', '.join(echecs) + ' (journaux groupeN.log)') if echecs else ''))
    return 1 if echecs or not resultats else 0


RESULTATS_BONS = ('réussi', 'instable')     # 5.6.127 (lot BN) : « instable » ne fait pas échouer l'essai, il est listé à part


def attente_depassee(ex):
    """5.6.127 (lot BN) : seules les attentes dépassées de Playwright (``TimeoutError``) sont rejouées ; jamais une vérification fausse."""
    if isinstance(ex, Echec):
        return False
    return type(ex).__name__ == 'TimeoutError' or ('Timeout' in str(ex) and 'exceeded' in str(ex))


_DERNIERE_SESSION = {}


def _traces_echec(sortie, ident, ex):
    session = _DERNIERE_SESSION.get(ident)
    if not isinstance(ex, Echec):
        traceback.print_exception(type(ex), ex, ex.__traceback__)
    if session is None:
        return
    try:
        session.capture(sortie / ('%s-echec.png' % ident))
    except Exception:   # noqa: BLE001 — la capture ne remplace jamais le motif
        pass
    try:
        (sortie / ('%s-console.log' % ident)).write_text('\n'.join(session.console + ['--- requêtes externes bloquées'] + session.externes)
                                                         + '\n--- erreur\n' + str(ex) + '\n', encoding='utf-8')
    except Exception:   # noqa: BLE001
        pass


def _jouer_une_fois(browser, navigateur, sortie, ident, fonction, tranche, garder_traces=True):
    """Un passage complet (banc neuf, contexte neuf). Rend ``None`` si réussi, sinon l'exception ; capture et console de l'échec
    écrites aussitôt (celles d'une seconde tentative remplacent celles de la première)."""
    base = tempfile.mkdtemp(prefix='axh-parcours-')
    banc, context, session = Banc(base), None, None
    banc.sortie = sortie                   # 5.6.95 : captures d'un parcours réussi (encadré, réglages)
    banc.tranche = tranche                 # 5.6.103 (lot 0) : part des pages d'un parcours découpé
    try:
        banc.preparer()
        banc.demarrer()
        context = browser.new_context(viewport={'width': 1366, 'height': 900}, accept_downloads=True, locale='fr-FR')
        context.set_default_timeout(30000 * _facteur_delai())   # 5.6.119 (lot 0, 0.9) : machines lentes de GitHub
        if navigateur == 'webkit':
            bloquer_hors_banc(context)
        session = Session(banc, context)
        fonction(banc, session)
        return None
    except Exception as ex:   # noqa: BLE001 — tout échec est rapporté avec sa capture et la console (écrites avant la fermeture)
        _DERNIERE_SESSION[ident] = session
        _traces_echec(sortie, ident, ex)
        _DERNIERE_SESSION.pop(ident, None)
        return ex
    finally:
        if context is not None:
            context.close()
        banc.arreter()
        shutil.rmtree(base, ignore_errors=True)


def lancer(navigateur, sortie, choisis=(), voir=False, continuer=False):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print('Playwright pour Python est absent : pip install playwright (outil de développement seulement).', file=sys.stderr)
        return 2
    import logging
    # « Task queue depth » et flux d'activité coupés à l'arrêt du serveur de test : bruit sans rapport avec les parcours. Les erreurs de
    # l'application restent écrites par elle-même (``log_interface_error``) et toute réponse 500 fait échouer le parcours par la console.
    logging.getLogger('waitress').setLevel(logging.CRITICAL)
    sortie = Path(sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    resultats, motifs = [], {}
    with sync_playwright() as pw:
        if navigateur == 'webkit':   # 5.6.117 (lot M) : moteur de Safari ; blocage du réseau par route (bloquer_hors_banc)
            browser = pw.webkit.launch(headless=not voir)
            capturer_webkit()
        else:
            browser = pw.chromium.launch(headless=not voir, args=['--host-resolver-rules=' + regles_resolution()],
                                         **({'channel': 'msedge'} if navigateur == 'msedge' else {}))
        try:
            demandes = [_tranche(c) for c in choisis]
            connus = {i for i, _, _ in PARCOURS}
            for ident, _ in demandes:
                if ident not in connus:
                    raise SystemExit('parcours inconnu : %s' % ident)
            plan = [(i, l, f, (1, 1)) for i, l, f in PARCOURS] if not choisis else \
                [(i, l, f, t) for i, l, f in PARCOURS for d, t in demandes if d == i]
            for ident, libelle, fonction, tranche in plan:
                if tranche != (1, 1):
                    ident = '%s@%d/%d' % (ident, tranche[0], tranche[1])
                debut = time.monotonic()
                print('%s %s…' % (ident, libelle), flush=True)
                ex = _jouer_une_fois(browser, navigateur, sortie, ident, fonction, tranche, garder_traces=False)
                if ex is not None and attente_depassee(ex):
                    # 5.6.127 (lot BN) : une attente dépassée (machine lente de GitHub) est rejouée UNE fois, délais doublés ; une
                    # vérification fausse (Echec) ne l'est jamais. Réussite à la seconde tentative : « instable », listé à part.
                    print('  attente dépassée (%s) : seconde tentative, délais doublés' % str(ex).strip().splitlines()[0][:160], flush=True)
                    avant = os.environ.get('AXIORHUB_FACTEUR_DELAI')
                    os.environ['AXIORHUB_FACTEUR_DELAI'] = str(min(5.0, 2 * _facteur_delai()))
                    try:
                        ex2 = _jouer_une_fois(browser, navigateur, sortie, ident, fonction, tranche, garder_traces=True)
                    finally:
                        if avant is None:
                            os.environ.pop('AXIORHUB_FACTEUR_DELAI', None)
                        else:
                            os.environ['AXIORHUB_FACTEUR_DELAI'] = avant
                    if ex2 is None:
                        resultats.append((ident, 'instable', time.monotonic() - debut))
                        motifs[ident] = 'réussi à la seconde tentative après : ' + (str(ex).strip().splitlines()[0][:240] if str(ex).strip() else type(ex).__name__)
                        print('  instable : réussi à la seconde tentative (%.1f s)' % (time.monotonic() - debut), flush=True)
                        continue
                    ex = ex2
                if ex is None:
                    resultats.append((ident, 'réussi', time.monotonic() - debut))
                    print('  réussi (%.1f s)' % (time.monotonic() - debut), flush=True)
                    continue
                resultats.append((ident, 'échec', time.monotonic() - debut))
                motifs[ident] = str(ex).strip().splitlines()[0][:300] if str(ex).strip() else type(ex).__name__
                print('  ÉCHEC : %s' % ex, flush=True)
                if not continuer:
                    break
        finally:
            browser.close()
    lignes = [dict({'parcours': i, 'resultat': r, 'secondes': round(t, 1)}, **({'motif': motifs[i]} if i in motifs else {}))
              for i, r, t in resultats]
    (sortie / 'resultats.json').write_text(json.dumps(lignes, ensure_ascii=False, indent=1), encoding='utf-8')
    if not os.environ.get('AXIORHUB_PARCOURS_GROUPE'):   # en parallèle, le résumé est écrit une fois par le lanceur des groupes
        resume_github(lignes)
    return 0 if resultats and all(r in RESULTATS_BONS for _, r, _ in resultats) else 1


# ------------------------------------------------------------------------------------------------ 5.6.119 (lot 0) : choix des parcours
DUREES_REFERENCE_PARCOURS = ROOT / 'scripts' / 'durees-parcours-reference.json'   # versionnée, mise à jour en fin de version
SOCLE_PARCOURS = ('P02a', 'P02b', 'P02c', 'P96a', 'P96b')     # toujours joués par --cibles : rapides, couvrent connexion, pause, missions
# Un changement de ces fichiers rejoue tous les parcours (chaque écran en dépend).
CENTRAUX_PARCOURS = ('agent/web.py', 'agent/shell501.py', 'agent/ui_helpers.py', 'agent/common.py', 'agent/desk.py',
                     'agent/static/app520.css', 'agent/static/v567.js', 'scripts/parcours-navigateur.py')
# Parcours → motifs de chemins du produit qu'il exerce, en plus de son propre fichier de parcours (fnmatch). À compléter avec chaque lot.
TOUCHE = {
    'P127m': ('agent/static/v56127-messagerie.js', 'agent/static/v56127-messagerie.css', 'agent/chrono_diligences56127.py', 'agent/static/v56106-lecteur.js',
              'agent/static/v5628.js'),   # 5.6.127 (lot MC)
    'P127w': ('agent/whatsapp56127.py', 'agent/whatsapp_import56127.py', 'agent/static/v56127-whatsapp.js', 'agent/pdf_formulaire56108.py'),   # 5.6.127 (lot WA)
    'P127a': ('agent/delta56100.py', 'agent/relecture56100.py', 'agent/agenda_douteuses56127.py', 'agent/productions56127.py',
              'agent/notices440.py', 'agent/static/v56100-lecteur.js'),   # 5.6.127 (lots AP et NA)
    'P113o': ('agent/cdp5673.py', 'agent/navigateur5673.py', 'agent/nav5673.py', 'agent/barriere_reseau56118.py'),
    'P113m': ('agent/cdp5673.py', 'agent/navigateur5673.py'),
    'P118k': ('agent/cdp5673.py', 'agent/navigateur5673.py', 'agent/barriere_reseau56118.py', 'agent/profils_sites56118.py'),
    'P119r': ('agent/interface56119.py', 'agent/static/v56119-interface.css', 'agent/produire56100.py', 'agent/resultat56118.py', 'agent/static/v56118-resultat.js', 'agent/boite5625.py', 'agent/missions5651.py', 'agent/accueil5689.py'),
    'P119w': ('agent/static/v567.js', 'agent/static/v56119-volet.css', 'agent/ui_helpers.py', 'agent/static/v56106-vision.js', 'agent/static/v56109-historique.js',
              'agent/acces5683.py', 'agent/integration.py', 'agent/missions567.py'),
    'P119j': ('agent/forcages56119.py', 'agent/static/v56119-forcages.*', 'agent/ui_helpers.py', 'agent/static/v567.js', 'agent/missions567.py', 'agent/model.py'),
    'P119n': ('agent/forcages56119.py', 'agent/static/v56119-forcages.*', 'agent/missions567.py', 'agent/politique5682.py', 'agent/selection_sources5697.py'),
    'P119g': ('agent/forcages56119.py', 'agent/static/v56119-forcages.*', 'agent/competences56109.py', 'agent/integration.py'),
    'P119x': ('agent/creneaux56119.py', 'agent/static/v56119-creneaux.*', 'agent/agenda5697.py', 'agent/web.py'),
    'P119y': ('agent/carte_mentale56119.py', 'agent/static/v56119-dossier.*', 'agent/dossiers_ui5697.py'),
    'P119z': ('agent/impot_latent56119.py', 'agent/static/v56119-dossier.*', 'agent/dossiers_ui5697.py'),
    'P120pv': ('agent/sync56120_postes.py', 'agent/sync56120_domaines.py', 'agent/sync56108*.py', 'agent/static/v56120-postes.css', 'agent/liaison56103.py',
               'scripts/parcours_p108s.py'),
    'P120m': ('agent/autoconfig56120.py', 'agent/static/v56120-autoconfig.js', 'agent/avocatfr56106.py', 'agent/config567.py', 'agent/web567.py',
              'agent/parametres5621.py', 'agent/guide5631.py', 'tests/faux_messagerie56120.py'),
    'P120xa': ('agent/modeles_mission56120.py', 'agent/static/v56120-modeles-mission.*', 'agent/questionnaire56117.py', 'agent/missions567.py', 'agent/static/v567.js'),
    'P120xc': ('agent/modeles_mission56120.py', 'agent/static/v56120-modeles-mission.*', 'agent/dossier5679.py', 'agent/procedure568.py', 'agent/pieces56117.py'),
    'P120xm': ('agent/modeles_metier56120.py', 'agent/modeles_mission56120.py', 'agent/static/v56120-modeles-mission.*', 'agent/produire56120.py',
               'agent/dossier5679.py'),   # 5.6.120 (lot MM, MM3)
    'P120pv3': ('agent/methodes56120.py', 'agent/static/v56120-methodes.*', 'agent/export5688.py', 'agent/modeles_mission56120.py', 'agent/produire56120.py',
                'agent/parametres5621.py', 'agent/competences5683.py'),   # 5.6.120 (lots PV3, PV6)
    'P120pv5': ('agent/modeles_mission56120.py', 'agent/static/v56120-modeles-mission.*', 'agent/facturation5653.py', 'agent/honoraires5697.py',
                'agent/remises5697.py', 'agent/gestion56109.py'),   # 5.6.120 (lot PV5)
    'P120p': ('agent/procedure56120.py', 'agent/static/v56120-procedure.*', 'agent/procedure5632.py', 'agent/procedure568.py', 'agent/executeur56118.py',
              'agent/missions567.py', 'agent/pilote5613.py', 'agent/web5632.py', 'agent/web567.py', 'agent/static/v567.js', 'agent/improvements36.py',
              'agent/fiche5698.py', 'agent/calendar568.py', 'tests/fake_imap440.py'),   # 5.6.120 (lot P)
    'P120r': ('agent/produire56120.py', 'agent/static/v56120-produire.*', 'agent/artefacts56109.py', 'agent/questionnaires56108.py', 'agent/mission_web5697.py',
              'agent/static/v567.js', 'agent/static/v568.js', 'agent/missions567.py', 'agent/integration.py', 'agent/web.py'),   # 5.6.120 (lot PR)
    'P120b': ('agent/situation56120.py', 'agent/situation_web56120.py', 'agent/static/v56120-situation.*', 'agent/membres5650.py', 'agent/acces5697.py',
              'agent/accueil5689.py', 'agent/dossier5679.py', 'agent/relecture56100.py'),   # 5.6.120 (lot AB)
    'P122hn2': ('agent/conduite56122.py', 'agent/reprise56122.py', 'agent/static/v56122-conduite.js', 'agent/static/v56122-reprise.js'),
    'P122hn': ('agent/conduite56122.py', 'agent/negociation56122.py', 'agent/static/v56122-conduite.js', 'agent/static/v56122-adverse.css'),
    'P122z': ('agent/espace_client56120.py', 'agent/controle_envoi56122.py', 'agent/static/v500.js', 'agent/static/v56122-controle.*'),
    'P122y': ('agent/envoi_portail56111.py', 'agent/controle_envoi56122.py', 'agent/static/v56111-portail.js', 'agent/static/v56122-controle.*'),
    'P122x': ('agent/apprentissage56122.py', 'agent/preferences_web56121.py', 'agent/memoire5688.py', 'agent/static/v56122-negociation.js'),
    'P122w': ('agent/suivi56122.py', 'agent/suites56109.py', 'agent/cockpit530.py', 'agent/static/v56122-continuite.*'),
    'P122v': ('agent/negociation56122.py', 'agent/static/v56122-negociation.js', 'agent/static/v56122-adverse.*', 'agent/web440.py'),
    'P122u': ('agent/continuite56122.py', 'agent/reprise5657.py', 'agent/static/v56122-continuite.*', 'agent/queue567.py'),
    'P122t': ('agent/raisonnement56122.py', 'agent/relecture_adverse56122.py', 'agent/static/v56122-adverse.*'),
    'P122s': ('agent/strategie56122.py', 'agent/relecture_adverse56122.py', 'agent/static/v56122-adverse.*', 'agent/dossier5679.py'),
    'P122r': ('agent/controle_envoi56122.py', 'agent/static/v56122-controle.*', 'agent/vue_scindee56122.py', 'agent/static/v56122-scinde.js'),
    'P122q': ('agent/locales/fi.json', 'agent/locales/ecrans_fi.json', 'agent/aide/fi.json', 'agent/i18n5631.py', 'agent/ecrans5632.py', 'agent/static/v5634t.js'),
    'P122p': ('agent/juridiction56120.py', 'agent/web5634.py', 'agent/registre5634.py', 'agent/routage56122.py', 'agent/branchement56122.py'),
    'P122o': ('agent/confronter56122.py', 'agent/suivi_pieces56122.py', 'agent/vue_scindee56122.py', 'agent/static/v56122-scinde.*', 'agent/static/v56121-aujourdhui.js', 'agent/aujourdhui56121.py'),
    'P122n': ('agent/reprise56122.py', 'agent/static/v56122-reprise.*', 'agent/delta56100.py', 'agent/vue_scindee56122.py', 'agent/static/v56122-scinde.js',
              'agent/file5651.py', 'agent/notes5666.py', 'agent/contentieux_pieces5689.py'),
    'P122m': ('agent/relecture_adverse56122.py', 'agent/static/v56122-adverse.*', 'agent/adversarial470.py', 'agent/vue_scindee56122.py',
              'agent/static/v56122-scinde.js', 'agent/apercu5679.py', 'agent/static/v5679.js'),
    'P122l': ('agent/unsloth_poste56122.py', 'agent/installation_moteur56118.py', 'agent/pilote_moteur56118.py', 'agent/moteur56118.py'),
    'P122k': ('agent/static/v56117-explorateur.js', 'agent/explorateur56117.py', 'agent/contentieux_pieces5689.py'),
    'P122j': ('agent/confidentialite56122.py', 'agent/static/v56122-derogation.js', 'agent/parametres5621.py', 'agent/model.py', 'agent/releve56121.py', 'agent/ui_helpers.py'),
    'P122i': ('agent/controles56122.py', 'agent/static/v56122-controles.*', 'agent/registres_etrangers56119.py', 'agent/dossier5679.py', 'agent/modeles_metier56120.py'),
    'P122h': ('agent/ma_voix56122.py', 'agent/static/v56122-ma-voix.js', 'agent/voix_web5694.py', 'agent/voix5694.py', 'agent/voice568.py',
              'agent/parametres5621.py', 'tests/test_v56122_ma_voix.py'),   # 5.6.122 (lot « Ma voix »)
    'P120a': ('agent/avatar_accueil56120.py', 'agent/static/v56120-avatar.*', 'agent/static/v568.js', 'agent/accueil_web5696.py', 'agent/accueil5689.py',
              'agent/static/v5696-accueil.js', 'agent/static/v5696-avatar.js', 'agent/assistant567.py', 'agent/web568.py', 'agent/voice568.py'),   # 5.6.120 (lot AV)
    'P120c': ('agent/nextcloud_agenda56120.py', 'agent/assistants_connexion56120.py', 'agent/connexions_web56120.py', 'agent/accompagnement56120.py',
              'agent/transfert_poste56120.py', 'agent/static/v56120-connexions.*', 'agent/google5697.py', 'agent/microsoft56103.py', 'tests/faux_connexions56120.py'),
    'P120s': ('agent/messagerie_microsoft56120.py', 'agent/messagerie_microsoft_web56120.py', 'agent/static/v56120-messagerie.js', 'agent/microsoft56103.py',
              'agent/mailbox.py', 'agent/send490.py', 'agent/config567.py', 'agent/web567.py', 'agent/parametres5621.py'),
    'P120q': ('agent/juridiction56120.py', 'agent/fiche_ui5698.py', 'agent/parametres5621.py', 'agent/bibliotheque5639.py', 'agent/web440.py',
              'agent/standalone_auth.py', 'agent/static/v5697-dossiers.js', 'agent/profil56120.py', 'agent/identites56120.py'),   # 5.6.120 (lots QA, QA2)
    'P120qb': ('agent/quebec_web56120.py', 'agent/delais_qc56120.py', 'agent/actes_qc56120.py', 'agent/mandat_qc56120.py', 'agent/bibliotheque_qc56120.py',
               'agent/vocabulaire_qc56120.py', 'agent/data/regles_delais_caqc56120.json', 'agent/juridiction56120.py', 'agent/profil56120.py',
               'agent/envoi_portail56111.py', 'agent/fiche_ui5698.py', 'agent/static/v56120-qb.css', 'agent/static/v5697-dossiers.js'),   # 5.6.120 (lot QB)
    'P121f': ('agent/facturation56121.py', 'agent/facturation_web56121.py', 'agent/static/v56121-facturation.*', 'agent/dossier5679.py', 'agent/honoraires5697.py',
              'agent/parametres5621.py', 'agent/web5653.py'),   # 5.6.121 (lot FA)
    'P121r': ('agent/facturation56121.py', 'agent/relances5636.py', 'agent/fonctions5636.py', 'agent/messages5636.py'),   # 5.6.121 (lot FA)
    'P121b': ('agent/banque56121.py', 'agent/facturation56121.py', 'agent/facturation_web56121.py', 'agent/web5653.py', 'agent/static/v56121-facturation.*'),   # 5.6.121 (lot FA)
    'P120qc': ('agent/taxes_ca56120.py', 'agent/fideicommis56120.py', 'agent/facturation5653.py', 'agent/web5653.py', 'agent/modeles5653.py',
               'agent/data/modeles56120/*', 'agent/static/v5653.js', 'agent/profil56120.py', 'agent/juridiction56120.py'),   # 5.6.120 (lot QC)
    'P121s': ('agent/metarecherche56121.py', 'agent/recherche_publique5696.py', 'agent/veille5632.py', 'agent/web5632.py', 'agent/searxng56106.py',
              'agent/static/v5632.js', 'tests/faux_moteurs56121.py'),   # 5.6.121 (lot SX) : métarecherche intégrée
    'P121k': ('agent/recherches_ouvertes56121.py', 'agent/static/v56121-osint.*', 'agent/registres5688.py', 'agent/dossier5679.py',
              'agent/conservation56113.py', 'agent/searxng56106.py', 'agent/metarecherche56121.py', 'tests/faux_osint56121.py'),   # 5.6.121 (lot OS)
    'P121g': ('agent/signature_page56121.py', 'agent/signature56117.py', 'agent/docuseal56121.py', 'agent/static/v56121-signature.js',
              'agent/static/v56117-signature.js', 'tests/faux_docuseal56121.py'),   # 5.6.121 (lot SG)
    'P121h': ('agent/horodatage56121.py', 'agent/coffre_preuve56121.py', 'agent/signature_page56121.py', 'tests/faux_horodateur56121.py'),
    'P121e': ('agent/eacte56121.py', 'agent/signature_page56121.py', 'agent/navigateur5673.py', 'tests/faux_eacte56121.py'),
    'P121a': ('agent/docassemble_serveur56121.py', 'configure-docassemble-serveur.py', 'agent/docassemble56117.py', 'agent/connexions5652.py',
              'agent/web5632.py', 'agent/static/v5632.js', 'agent/static/v5660.js', 'tests/faux_docassemble56121.py'),   # 5.6.121 (lot DA) : Docassemble
    'P121t': ('agent/searxng_serveur56121.py', 'configure-searxng-serveur.py', 'agent/searxng56106.py', 'agent/web5632.py', 'agent/static/v5632.js',
              'tests/faux_searxng56121.py'),   # 5.6.121 (lot SX) : SearXNG installé en quelques clics sur le serveur
    'P120st': ('agent/standard56120.py', 'agent/standard_web56120.py', 'agent/static/v56120-standard.*', 'agent/web567.py', 'agent/telephonie56120.py',
               'agent/creneaux56116.py', 'agent/agenda5634.py', 'agent/export5688.py'),
    'P120f': ('agent/telephonie56120.py', 'agent/fonoster_serveur56120.py', 'configure-fonoster-serveur.py', 'agent/fonoster56119.py',
              'agent/static/v56119-fonoster.js', 'agent/guide5631.py', 'agent/web567.py', 'agent/config567.py', 'tests/faux_fonoster56119.py'),
    'P119i': ('agent/fonoster56119.py', 'agent/reception567.py', 'agent/static/v56119-fonoster.js', 'agent/config567.py', 'agent/web567.py',
              'agent/parametres5621.py', 'tests/faux_fonoster56119.py'),
    'P119d': ('agent/corrections56119.py', 'agent/memoire5688.py', 'agent/livrables5689.py'),
    'P119v': ('agent/competences56109.py', 'agent/competences5643.py', 'agent/competences5632.py', 'agent/integration.py', 'agent/web5632.py'),
    'P119h': ('agent/formulaires5683.py', 'agent/web5683.py', 'agent/static/v56119-formulaires.*'),
    'P119t': ('agent/traces5694.py', 'agent/traces_web5694.py'),
    'P119k': ('agent/legalmcp56119.py', 'agent/sources_us56117.py'),
    'P119l': ('agent/registres5688.py', 'agent/registres_etrangers56119.py', 'agent/fonds_at56119.py', 'agent/mcp_internationaux5697.py', 'agent/parties56117.py', 'agent/static/v56117-parties.js'),
    'P119m': ('agent/service_public56119.py', 'agent/static/v56119-service-public.js', 'agent/static/v56119-sources.css', 'agent/fiche_ui5698.py', 'agent/web5632.py'),
    'P119a': ('agent/cdp5673.py', 'agent/navigateur5673.py', 'agent/barriere_reseau56118.py', 'agent/profils_sites56118.py', 'agent/static/v5673.js'),
    'P119b': ('agent/navigateur5673.py', 'agent/lecture_http56119.py', 'agent/profils_sites56118.py', 'agent/static/v5673.js', 'agent/poste56109.py'),
    'P119c': ('agent/enregistrement56119.py', 'agent/static/v56119-enregistrement.*', 'agent/profils_sites56118.py', 'agent/nav5673.py'),
    'P118d': ('agent/factures56118.py', 'agent/invoice_ninja56118.py', 'agent/indy56118.py', 'agent/static/v56118-factures.js'),
    'P02e': ('agent/factures56118.py', 'agent/invoice_ninja56118.py', 'agent/facturation5614.py'),
    'P118o': ('agent/resultat56118.py', 'agent/static/v56118-*.js'),
    'P118a': ('agent/resultat56118.py', 'agent/actes56118.py'),
    'P118e': ('agent/moteur56118.py', 'agent/installation_moteur56118.py', 'agent/pilote_moteur56118.py', 'agent/static/v56118-moteur.js'),
    'P118p': ('agent/archives56118.py', 'agent/conversion56118.py', 'agent/pandoc56118.py'),
    'P97f': ('agent/static/v567.js',),
}


def fichier_du_parcours(fonction):
    """Fichier de parcours qui définit la fonction (« scripts/parcours_p118o.py »), ou le banc lui-même."""
    nom = getattr(fonction, '__module__', '') or ''
    if nom.startswith('parcours_'):
        return 'scripts/%s.py' % nom
    return 'scripts/parcours-navigateur.py'


def parcours_touches(modifies, parcours=None):
    """Identifiants à rejouer pour ces fichiers modifiés (ordre de ``PARCOURS``) : socle, parcours dont le fichier a changé, motifs de
    ``TOUCHE`` ; tous si un fichier central a changé."""
    import fnmatch
    parcours = PARCOURS if parcours is None else parcours
    modifies = [str(m).replace('\\', '/') for m in modifies]
    if any(m in CENTRAUX_PARCOURS for m in modifies):
        return [i for i, _, _ in parcours]
    choisis = []
    for ident, _libelle, fonction in parcours:
        motifs = TOUCHE.get(ident, ())
        if ident in SOCLE_PARCOURS or fichier_du_parcours(fonction) in modifies or \
                any(fnmatch.fnmatch(m, motif) for m in modifies for motif in motifs):
            choisis.append(ident)
    return choisis


def modifies_depuis(ref):
    import subprocess
    r = subprocess.run(['git', '-c', 'core.quotepath=off', 'diff', '--name-only', ref], cwd=str(ROOT), capture_output=True, text=True,
                       encoding='utf-8', stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise SystemExit('git diff %s impossible : %s' % (ref, r.stderr.strip()[:300]))
    nouveaux = subprocess.run(['git', 'ls-files', '--others', '--exclude-standard'], cwd=str(ROOT), capture_output=True, text=True,
                              encoding='utf-8', stdin=subprocess.DEVNULL).stdout
    return [x for x in (r.stdout + nouveaux).splitlines() if x.strip()]


def repartir_tranches(idents, total, durees=None):
    """Tranches équilibrées et déterministes (durées de référence ; à défaut 180 s), chaque parcours dans une seule tranche."""
    if durees is None:
        try:
            durees = json.loads(DUREES_REFERENCE_PARCOURS.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            durees = {}
    tranches, charges = [[] for _ in range(total)], [0.0] * total
    for ident in sorted(set(idents), key=lambda x: (-float(durees.get(x, 180.0)), x)):
        i = min(range(total), key=lambda k: (charges[k], k))
        tranches[i].append(ident)
        charges[i] += float(durees.get(ident, 180.0))
    ordre = {i: n for n, (i, _, _) in enumerate(PARCOURS)}
    return [sorted(tr, key=lambda x: ordre.get(x, 10 ** 6)) for tr in tranches]


def resume_github(resultats, titre='Parcours navigateur'):
    """Résumé dans la page de l'essai GitHub ($GITHUB_STEP_SUMMARY) : une ligne par parcours en défaut."""
    chemin = os.environ.get('GITHUB_STEP_SUMMARY')
    if not chemin:
        return
    defauts = [x for x in resultats if x['resultat'] not in RESULTATS_BONS]
    instables = [x for x in resultats if x['resultat'] == 'instable']
    lignes = ['### %s : %d réussis sur %d' % (titre, len(resultats) - len(defauts), len(resultats))]
    lignes += ['- `%s` : %s' % (x['parcours'], x.get('motif') or x['resultat']) for x in defauts] or ['Aucun parcours en défaut.']
    if instables:   # 5.6.127 (lot BN) : liste des parcours instables, à corriger à la source
        lignes += ['', '#### Parcours instables (réussis à la seconde tentative, à corriger)']
        lignes += ['- `%s` : %s' % (x['parcours'], x.get('motif') or '') for x in instables]
    try:
        with open(chemin, 'a', encoding='utf-8') as f:
            f.write('\n'.join(lignes) + '\n')
    except OSError:
        pass


def main(argv=None):
    parser = argparse.ArgumentParser(description='Parcours navigateur d’AxiorHub (outil de développement, jamais sur le serveur du cabinet).')
    parser.add_argument('--navigateur', choices=('chromium', 'msedge', 'webkit'), default='msedge' if os.name == 'nt' else 'chromium')
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axiorhub-parcours'))
    parser.add_argument('--parcours', default='', help='identifiants séparés par des virgules (P02a,P02c…) ; vide : tous')
    parser.add_argument('--voir', action='store_true', help='navigateur visible')
    parser.add_argument('-j', '--processus', type=int, default=1,
                        help='navigateurs simultanés (5.6.103) ; le tour du menu est alors découpé en tranches')
    parser.add_argument('--continuer', action='store_true', help='poursuivre après un parcours en échec (toujours vrai avec -j)')
    parser.add_argument('--cibles', metavar='REF', help='5.6.119 : seulement les parcours touchés par « git diff REF » (plus le socle)')
    parser.add_argument('--tranche', metavar='N/M', help='5.6.119 : seulement la tranche N sur M des parcours choisis')
    args = parser.parse_args(argv)
    choisis = tuple(x.strip() for x in args.parcours.split(',') if x.strip())
    if args.cibles:
        if choisis:
            parser.error('--cibles choisit lui-même les parcours')
        choisis = tuple(parcours_touches(modifies_depuis(args.cibles)))
        print('Parcours ciblés (%d) : %s' % (len(choisis), ', '.join(choisis)), flush=True)
    if args.tranche:
        try:
            rang, total = (int(x) for x in args.tranche.split('/'))
            assert 1 <= rang <= total
        except (ValueError, AssertionError):
            parser.error('tranche attendue sous la forme N/M (1 ≤ N ≤ M)')
        tous = list(choisis) or [i for i, _, _ in PARCOURS]
        choisis = tuple(repartir_tranches(tous, total)[rang - 1])
        print('Tranche %d sur %d : %d parcours.' % (rang, total, len(choisis)), flush=True)
        if not choisis:
            return 0
    if args.processus > 1:
        return lancer_parallele(args.navigateur, args.sortie, choisis, args.processus, args.voir)
    return lancer(args.navigateur, args.sortie, choisis, args.voir, args.continuer)


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    sys.exit(main())

#!/usr/bin/env python3
"""5.6.118 (lot L3, U03) : banc de mesure de l'OUVERTURE des pages Aujourd'hui et Courriels dans un vrai navigateur (Edge par Playwright).

Outil du poste de développement seulement (jamais le serveur du cabinet, jamais l'installation réelle) ; il réutilise le banc de
``scripts/parcours-navigateur.py`` (application servie par ``waitress`` sur 127.0.0.1 et un port libre, dossier d'état temporaire, page de
connexion de la version serveur, faux fournisseur de modèle, navigateur sans accès à une autre adresse que le banc).

Protocole (écrit dans le rapport, section ``protocole``) :
- Cabinet fictif : ``--dossiers`` dossiers clients (DOS-001…, parties DURAND, MARTIN…), le semis de ``scripts/mesure-aujourdhui.py``
  (rendez-vous, tâches, échéances, documents préparés, veille, travaux de l'agent, ``--suivis`` courriels suivis dans la base locale),
  ``--missions`` missions de l'assistant, ``--a-relire`` réponses préparées à décider ; messagerie : faux serveur IMAP
  (``tests/faux_imap56106.py``) dont la boîte de réception compte ``--courriels`` messages (11 000 par défaut, soit 441 pages de 25),
  plus Envoyés, Brouillons, Corbeille ; stockage et agendas : faux Nextcloud (serveur HTTP de bouclage : PROPFIND, REPORT, OCS),
  configuré comme un Nextcloud distant (pas de dossier local synchronisé).
- Réseau simulé : chaque commande IMAP et chaque requête Nextcloud attend ``--latence-min`` à ``--latence-max`` ms (tirage uniforme) ;
  l'ouverture d'une connexion IMAP en attend deux (TCP puis TLS). Le temps de calcul propre du faux IMAP (Python) est relevé à part.
- IA : faux fournisseur du banc (répond, compte ses appels) ; aucune mission lancée pendant la mesure (IA « au repos ») ;
  ``--modele-arrete`` : Ollama arrêté (adresse sur un port de bouclage fermé : refus de connexion, environ 2 s sous Windows).
- Démarrage : comme ``agent.web.serve`` (registre du budget, passerelle sortante et, s'il existe, ``agent.web.prechauffer``).
- À froid : processus neuf (serveur, caches en mémoire et navigateur neufs, cache HTTP vide), connexion par la page de connexion avec
  retour sur une page neutre (``/guide``), puis première ouverture de la page mesurée. À chaud : ``--chaudes`` réouvertures de la même page
  dans la même session (cache HTTP rempli, serveur chaud). Chaque mesure à froid est refaite ``--sessions`` fois (un processus par
  session) : médiane et 95e centile sur l'ensemble des sessions.
- Relevés par ouverture : premier affichage utile (contenu principal visible : sélecteur de la page sondé toutes les 10 ms,
  ``performance.now()`` depuis le début de la navigation), première image produite ensuite (``requestAnimationFrame``), premier rendu (``first-contentful-paint``), DOMContentLoaded, ``load``, calme du réseau (fin de la dernière requête
  hors flux d'activité ``/live/events``), et TOUTES les requêtes de l'ouverture : chemin, type, début, durée vue du navigateur, octets
  transférés (0 = cache), et côté serveur (journal réservé au banc, enveloppe WSGI du banc : rien ne change en production) : durée
  serveur, temps et commandes IMAP, temps et requêtes Nextcloud, appels au modèle, requêtes SQLite (en-tête ``Server-Timing`` existant).
- Charge de la machine : un étalon de calcul (boucle Python fixe) est chronométré avant et après chaque session ; une suite de tests
  qui tourne en parallèle l'allonge (le rapport le dit, les chiffres ne sont pas corrigés).
- Rejeu isolé : ``--isoler N`` rejoue ensuite N fois, l'une après l'autre (aucune autre requête en cours), chaque requête non statique de
  la dernière ouverture, par l'application WSGI enveloppée : coût serveur propre de chaque requête, sans la concurrence du navigateur.
- Profil : ``--profil REGEX`` enregistre, pendant le rejeu isolé, un profil cProfile de chaque requête dont le chemin correspond
  (fichiers ``.prof`` et résumé texte des 45 fonctions les plus coûteuses, dans le dossier de sortie ; sous Python 3.12, cProfile observe
  tout le processus : d'où le rejeu isolé).

Usage : ``python scripts/mesure_ouverture56118.py [--pages aujourdhui,courriels] [--sessions 5] [--chaudes 6] [--courriels 11000]
[--latence-min 40] [--latence-max 80] [--profil /courriels] [--sortie DOSSIER] [--navigateur msedge]``.
Le rapport (``rapport.json`` et ``rapport.txt``) ne contient que des nombres, des chemins de routes et des noms de fichiers statiques.
"""
import argparse
import cProfile
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import platform
import pstats
import random
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
PAGES = {
    # page : (chemin, expression JS vraie quand le contenu principal est visible)
    'aujourdhui': ('/aujourdhui', """() => { const n = document.querySelector('#ws-main');
        if (!n) return 0;
        const cartes = document.querySelectorAll('#ws-main .c5651-card, #ws-main .ax56101-ligne, #ws-main [data-ax-file-item], #ws-main .c530-day li, #ws-main .ax95-rubrique');
        const visibles = Array.from(cartes).filter(x => x.getClientRects().length && x.getBoundingClientRect().height > 0);
        return visibles.length ? performance.now() : 0; }"""),
    'courriels': ('/courriels', """() => { const lignes = document.querySelectorAll('#bx5625-rows .ax-row[data-uid]');
        const v = Array.from(lignes).filter(x => x.getClientRects().length && x.getBoundingClientRect().height > 0);
        return v.length ? performance.now() : 0; }"""),
}
PERF_JS = """() => {
  const nav = performance.getEntriesByType('navigation')[0] || {};
  const paint = performance.getEntriesByType('paint').find(p => p.name === 'first-contentful-paint');
  const st = e => (e.serverTiming || []).map(s => ({nom: s.name, ms: s.duration, desc: s.description}));
  const res = performance.getEntriesByType('resource').map(r => ({url: r.name, type: r.initiatorType, debut: r.startTime, fin: r.responseEnd,
      duree: r.duration, octets: r.transferSize, corps: r.decodedBodySize, attente: r.responseStart ? r.responseStart - r.requestStart : 0, st: st(r)}));
  return {fcp: paint ? paint.startTime : null, dcl: nav.domContentLoadedEventEnd || null, load: nav.loadEventEnd || null,
          doc: {url: nav.name, duree: nav.duration, octets: nav.transferSize, attente: nav.responseStart ? nav.responseStart - nav.requestStart : 0,
                fin: nav.responseEnd, st: st(nav)}, ressources: res};
}"""
FLUX_PERMANENTS = ('/live/events',)
# ``--trace`` : journal, dans la page, des changements de la liste des courriels (ajout de lignes, première ligne de hauteur non nulle,
# élément qui la masque) avec l'horodatage ``performance.now()`` : sert à situer un délai d'affichage côté navigateur.
TRACE_JS = """(() => { const t = window.__axTrace = []; const note = (q) => t.push([Math.round(performance.now()), q]);
  const visible = () => { const l = document.querySelector('#bx5625-rows .ax-row[data-uid]'); if (!l) return 'absente';
    const r = l.getBoundingClientRect(); if (r.height > 0 && l.getClientRects().length) return 'visible';
    for (let n = l; n; n = n.parentElement) { const s = getComputedStyle(n); if (s.display === 'none' || s.visibility === 'hidden') return 'masquée par ' + n.tagName + '#' + n.id + '.' + String(n.className).slice(0, 60); }
    return 'hauteur nulle'; };
  let dernier = '';
  const suivre = () => { const v = visible(); if (v !== dernier) { dernier = v; note(v);
    if (v === 'visible') { const t0 = performance.now(); setTimeout(() => note('minuterie 0 après ' + Math.round(performance.now() - t0) + ' ms'), 0);
      requestAnimationFrame(() => note('image après ' + Math.round(performance.now() - t0) + ' ms (depuis visible)')); } } };
  new MutationObserver(suivre).observe(document, {childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'style', 'hidden']});
  const f = window.fetch; window.fetch = function (u) { const d = String(u).replace(/^.*agent-courriel/, '').slice(0, 50); note('fetch ' + d);
    return f.apply(this, arguments).then(r => { note('réponse ' + d); return r; }); };
  let avant = 0; const image = (h) => { if (!avant || h - avant > 40) note('image après ' + Math.round(avant ? h - avant : 0) + ' ms'); avant = h; if (h < 2500) requestAnimationFrame(image); };
  requestAnimationFrame(image);
  try { new PerformanceObserver(l => l.getEntries().forEach(e => note('tâche longue ' + Math.round(e.startTime) + ' +' + Math.round(e.duration) + ' ms'))).observe({type: 'longtask', buffered: true}); } catch (e) { /* non pris en charge */ }
  try { new PerformanceObserver(l => l.getEntries().forEach(e => note('peinture ' + e.name))).observe({type: 'paint', buffered: true}); } catch (e) { /* ancien navigateur */ }
  document.addEventListener('DOMContentLoaded', () => note('DOMContentLoaded')); window.addEventListener('load', () => note('load'));
})();"""


def _module(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, chemin)
    module = importlib.util.module_from_spec(spec)
    sys.modules[nom] = module
    spec.loader.exec_module(module)
    return module


def centile(valeurs, c):
    v = sorted(x for x in valeurs if x is not None)
    return round(v[min(len(v) - 1, max(0, math.ceil(len(v) * c) - 1))], 1) if v else None


def resume(valeurs):
    v = [x for x in valeurs if x is not None]
    return {'n': len(v), 'mediane': round(statistics.median(v), 1) if v else None, 'p95': centile(v, .95), 'max': round(max(v), 1) if v else None}


def etalon():
    """Durée (ms) d'un calcul Python fixe : témoin de la charge du processeur au moment de la mesure."""
    debut = time.perf_counter()
    x = 0
    for i in range(1_500_000):
        x = (x + i * i) % 1000003
    return round((time.perf_counter() - debut) * 1000, 1)


def machine():
    info = {'systeme': platform.platform(), 'processeur': platform.processor(), 'coeurs_logiques': os.cpu_count(), 'python': sys.version.split()[0]}
    if os.name == 'nt':
        try:
            import ctypes

            class Memoire(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                            ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('ullAvailExtendedVirtual', ctypes.c_ulonglong)]
            m = Memoire()
            m.dwLength = ctypes.sizeof(Memoire)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            info['memoire_go'] = round(m.ullTotalPhys / 2 ** 30, 1)
        except Exception:   # noqa: BLE001 — information facultative
            pass
    return info


# ------------------------------------------------------------------------------------------------ latence simulée
class Latence:
    def __init__(self, minimum, maximum, graine=56118):
        self.minimum, self.maximum = minimum / 1000.0, maximum / 1000.0
        self.alea = random.Random(graine)
        self.verrou = threading.Lock()

    def tirer(self):
        with self.verrou:
            return self.alea.uniform(self.minimum, self.maximum)

    def attendre(self, fois=1):
        attente = sum(self.tirer() for _ in range(fois))
        time.sleep(attente)
        return attente


_FIL = threading.local()   # relevés de la requête serveur en cours (fil de waitress)


def _cumuler(categorie, secondes, nombre=1):
    acc = getattr(_FIL, 'acc', None)
    if acc is not None:
        a = acc.setdefault(categorie, [0, 0.0])
        a[0] += nombre
        a[1] += secondes


# ------------------------------------------------------------------------------------------------ faux IMAP lent
COMMANDES_IMAP = frozenset(('login', 'select', 'uid', 'search', 'fetch', 'append', 'list', 'lsub', 'status', 'store', 'copy', 'expunge', 'noop',
                            'create', 'delete', 'rename', 'subscribe', 'unsubscribe', 'logout', 'capability', 'namespace', 'getquota', 'idle', 'move'))


class ConnexionLente:
    """Connexion du faux IMAP dont chaque commande attend la latence simulée ; le calcul du faux serveur est chronométré à part."""
    __slots__ = ('_conn', '_latence', '_journal')

    def __init__(self, conn, latence, journal):
        object.__setattr__(self, '_conn', conn)
        object.__setattr__(self, '_latence', latence)
        object.__setattr__(self, '_journal', journal)

    def __getattr__(self, nom):
        valeur = getattr(self._conn, nom)
        if nom not in COMMANDES_IMAP or not callable(valeur):
            return valeur

        def lente(*args, **kwargs):
            attente = self._latence.attendre()
            debut = time.perf_counter()
            try:
                return valeur(*args, **kwargs)
            finally:
                calcul = time.perf_counter() - debut
                _cumuler('imap_faux_cpu', calcul, 0)
                _cumuler('imap_reseau', attente)
                self._journal.append((time.time(), nom, str(args[0])[:12] if args else '', round(attente * 1000, 1), round(calcul * 1000, 1)))
        return lente

    def __setattr__(self, nom, valeur):
        setattr(self._conn, nom, valeur)


def preparer_messagerie(banc, n, latence, sort=True):
    """Faux serveur IMAP du processus du banc, ``n`` messages dans la boîte de réception (et quelques-uns ailleurs)."""
    sys.path.insert(0, str(ROOT / 'tests'))
    from faux_imap56106 import Serveur, message
    from agent import mailbox as mbx
    from agent.common import private_json
    capacites = ('IMAP4REV1', 'UIDPLUS', 'MOVE') + (('SORT',) if sort else ())
    serveur = Serveur(separateur='/', capacites=capacites)
    serveur.semer(n)
    for i in range(1, 301):
        serveur.ajouter('Sent', message(20000 + i, expediteur='Cabinet <cabinet@example.test>', destinataire='durand.%d@example.test' % i), {'\\Seen'})
    for i in range(1, 6):
        serveur.ajouter('Drafts', message(30000 + i, expediteur='Cabinet <cabinet@example.test>'), {'\\Seen', '\\Draft'})
    for i in range(1, 41):
        serveur.ajouter('Trash', message(40000 + i), {'\\Seen'})
    secret = Path(banc.base) / 'donnees' / 'imap.secret'
    secret.write_text('mot-de-passe-fictif-du-banc', encoding='utf-8')
    secret.chmod(0o600)
    banc.config['mail'].update({'enabled': True, 'username': 'cabinet', 'host': 'mail.example.test', 'password_file': str(secret), 'trash': 'Trash'})
    private_json(banc.config_path, banc.config)
    journal = []

    def connexion(*_a, **_k):
        attente = latence.attendre(2)      # TCP puis TLS
        _cumuler('imap_reseau', attente, 0)
        _cumuler('imap_connexions', 0.0)
        journal.append((time.time(), 'connexion', '', round(attente * 1000, 1), 0.0))
        return ConnexionLente(serveur.connexion(), latence, journal)
    mbx.connect = connexion
    serveur.journal_lent = journal
    return serveur


# ------------------------------------------------------------------------------------------------ faux Nextcloud lent
def _multistatus(reponses):
    return ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns" xmlns:cal="urn:ietf:params:xml:ns:caldav" '
            'xmlns:cs="http://calendarserver.org/ns/">' + ''.join(reponses) + '</d:multistatus>').encode('utf-8')


def _element(href, collection=True, calendrier=False, taille=0):
    genre = '<d:resourcetype><d:collection/>%s</d:resourcetype>' % ('<cal:calendar/>' if calendrier else '') if collection else '<d:resourcetype/>'
    extra = '<cal:supported-calendar-component-set><cal:comp name="VEVENT"/><cal:comp name="VTODO"/></cal:supported-calendar-component-set>' if calendrier else ''
    return ('<d:response><d:href>%s</d:href><d:propstat><d:prop>%s<d:getetag>"e-%d"</d:getetag><d:displayname>%s</d:displayname>'
            '<d:getlastmodified>Mon, 02 Nov 2026 09:00:00 GMT</d:getlastmodified><d:getcontentlength>%d</d:getcontentlength>%s'
            '<oc:fileid>%d</oc:fileid><oc:permissions>RGDNVCK</oc:permissions></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>'
            % (href, genre, abs(hash(href)) % 100000, href.rstrip('/').rsplit('/', 1)[-1], taille, extra, abs(hash(href)) % 100000))


class FauxNextcloud:
    """Serveur de bouclage qui répond comme un Nextcloud (WebDAV, CalDAV, OCS) après la latence simulée ; note chaque requête."""

    def __init__(self, latence, dossiers):
        self.latence, self.journal, self.dossiers = latence, [], dossiers
        faux = self

        class Reponses(BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'

            def log_message(self, *_a):
                pass

            def _rendre(self, code, corps=b'', genre='application/xml; charset=utf-8'):
                self.send_response(code)
                self.send_header('Content-Type', genre)
                self.send_header('Content-Length', str(len(corps)))
                self.end_headers()
                if self.command != 'HEAD':
                    self.wfile.write(corps)

            def _traiter(self):
                longueur = int(self.headers.get('Content-Length') or 0)
                if longueur:
                    self.rfile.read(longueur)
                attente = faux.latence.attendre()
                chemin = urlsplit(self.path).path
                faux.journal.append((time.time(), self.command, chemin[:160], round(attente * 1000, 1)))
                if chemin.startswith('/ocs/'):
                    return self._rendre(200, json.dumps({'ocs': {'meta': {'status': 'ok', 'statuscode': 200}, 'data': []}}).encode(), 'application/json')
                if self.command == 'PROPFIND':
                    profondeur = self.headers.get('Depth', '1')
                    reponses = [_element(chemin if chemin.endswith('/') else chemin + '/', True, '/calendars/' in chemin and chemin.count('/') > 6)]
                    if profondeur != '0':
                        if chemin.rstrip('/').endswith('/calendars/cabinet'):
                            reponses.append(_element(chemin.rstrip('/') + '/personnel/', True, True))
                        elif chemin.rstrip('/').endswith('/Dossiers'):
                            reponses += [_element(chemin.rstrip('/') + '/' + d.replace(' ', '%20') + '/') for d in faux.dossiers]
                    return self._rendre(207, _multistatus(reponses))
                if self.command == 'REPORT':
                    return self._rendre(207, _multistatus([]))
                if self.command in ('GET', 'HEAD'):
                    return self._rendre(404, b'')
                if self.command in ('PUT', 'MKCOL'):
                    return self._rendre(201, b'')
                return self._rendre(204, b'')

            do_GET = do_HEAD = do_PROPFIND = do_REPORT = do_PUT = do_MKCOL = do_DELETE = do_MOVE = do_COPY = do_POST = do_PROPPATCH = _traiter

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Reponses)
        self.serveur.daemon_threads = True
        self.port = self.serveur.server_address[1]
        self.url = 'http://127.0.0.1:%d' % self.port
        threading.Thread(target=self.serveur.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


# ------------------------------------------------------------------------------------------------ relevé côté serveur (banc seulement)
def instrumenter_http(ports):
    """Chaque appel HTTP sortant de l'application (``agent.common.HTTP.request``) est chronométré et classé (Nextcloud, modèle, autre)."""
    from agent import common
    origine = common.HTTP.request
    if getattr(origine, '_banc56118', False):
        return

    def request(self, method, url, *args, **kwargs):
        debut = time.perf_counter()
        try:
            return origine(self, method, url, *args, **kwargs)
        finally:
            port = urlsplit(url).port
            _cumuler(ports.get(port, 'http_autre'), time.perf_counter() - debut)
    request._banc56118 = True
    common.HTTP.request = request


APPELANTS_SQLITE = {}


def instrumenter_sqlite():
    """Chaque connexion SQLite ouverte pendant une requête est comptée (l'analyse du schéma, environ 1 500 objets, coûte 8 à 11 ms par
    connexion) ; l'appelant (module:fonction:ligne) est noté pour le diagnostic."""
    import sqlite3
    origine = sqlite3.connect
    if getattr(origine, '_banc56118', False):
        return

    def connect(*args, **kwargs):
        debut = time.perf_counter()
        try:
            return origine(*args, **kwargs)
        finally:
            if getattr(_FIL, 'acc', None) is not None:
                _cumuler('sqlite_connexions', time.perf_counter() - debut)
                f = sys._getframe(1)
                cle = '%s:%s:%d' % (Path(f.f_code.co_filename).stem, f.f_code.co_name, f.f_lineno)
                APPELANTS_SQLITE[cle] = APPELANTS_SQLITE.get(cle, 0) + 1
    connect._banc56118 = True
    sqlite3.connect = connect


class Releve:
    """Enveloppe WSGI du banc : durée serveur de chaque requête, IMAP, Nextcloud, modèle, ``Server-Timing`` de l'application ; profil
    cProfile des requêtes choisies. Ajoute ``banc-…`` à ``Server-Timing`` (en-tête lu par le navigateur) ; production inchangée."""

    def __init__(self, app, sortie=None, profil=''):
        self.app, self.journal, self.sortie = app, [], sortie
        self.profil = re.compile(profil) if profil else None
        self.verrou = threading.Lock()
        self.n_profil = 0
        self.verrou_profil = threading.Lock()
        self.isole = False        # rejeu séquentiel (``--isoler``) : profil propre, aucune autre requête en cours

    def __call__(self, env, start_response):
        chemin = env.get('PATH_INFO', '')
        requete = env.get('QUERY_STRING', '')
        _FIL.acc = {}
        debut = time.perf_counter()
        horodatage = time.time()
        retenu = {}

        def sr(status, headers, exc_info=None):
            retenu['status'] = status
            retenu['st'] = dict(headers).get('Server-Timing', '')
            retenu['ttfb'] = time.perf_counter() - debut
            acc = getattr(_FIL, 'acc', {}) or {}
            ajout = ['banc-%s;dur=%.1f;desc="%d"' % (k, v[1] * 1000, v[0]) for k, v in sorted(acc.items())]
            ajout.append('banc-serveur;dur=%.1f' % (retenu['ttfb'] * 1000))
            if retenu['st'] or not '/static/' in chemin:
                headers = [h for h in headers if h[0] != 'Server-Timing'] + [('Server-Timing', ', '.join(([retenu['st']] if retenu['st'] else []) + ajout))]
            return start_response(status, headers, exc_info) if exc_info else start_response(status, headers)
        profileur = None
        if self.profil is not None and self.isole and self.profil.search(chemin + ('?' + requete if requete else '')) \
                and '/static/' not in chemin and self.verrou_profil.acquire(blocking=False):
            profileur = cProfile.Profile()
        try:
            if profileur is not None:
                corps = profileur.runcall(lambda: list(self.app(env, sr)))
            else:
                corps = self.app(env, sr)
                if not isinstance(corps, list):
                    corps = list(corps)
        finally:
            total = time.perf_counter() - debut
            acc = getattr(_FIL, 'acc', {}) or {}
            _FIL.acc = None
            ligne = {'t': horodatage, 'chemin': chemin, 'requete': requete[:200], 'statut': str(retenu.get('status', '?')).split(' ')[0],
                     'serveur_ms': round(total * 1000, 1), 'st': retenu.get('st', ''), 'fil': threading.current_thread().name}
            for k, v in acc.items():
                ligne[k + '_ms'] = round(v[1] * 1000, 1)
                ligne[k + '_n'] = v[0]
            with self.verrou:
                self.journal.append(ligne)
            try:
                if profileur is not None and self.sortie is not None:
                    self.n_profil += 1
                    nom = 'profil-%02d-%s' % (self.n_profil, re.sub(r'[^a-z0-9]+', '-', (chemin.rsplit('/agent-courriel', 1)[-1] + '-' + requete).lower())[:60].strip('-'))
                    profileur.dump_stats(str(self.sortie / (nom + '.prof')))
                    texte = io.StringIO()
                    pstats.Stats(profileur, stream=texte).sort_stats('cumulative').print_stats(45)
                    (self.sortie / (nom + '.txt')).write_text('durée serveur %.1f ms (rejeu isolé)\n' % (total * 1000) + texte.getvalue(), encoding='utf-8')
            finally:
                if profileur is not None:
                    self.verrou_profil.release()
        return corps


# ------------------------------------------------------------------------------------------------ cabinet fictif
def semer_cabinet(banc, aujourdhui_mod, dossiers, suivis, missions, a_relire):
    from agent.common import private_json, oublier_registre
    import hashlib
    liste = aujourdhui_mod.matters(dossiers)
    for m in liste:
        m['client_name'] = '%s %s' % (aujourdhui_mod.NOMS[int(m['id'][-3:]) % 6], m['id'])
        m['correspondents'] = [{'email': 'client.%s@example.test' % m['id'].lower(), 'role': 'client'}]
    private_json(banc.config['matters_file'], liste)
    try:
        oublier_registre()
    except Exception:   # noqa: BLE001
        pass
    maintenant = datetime.now(timezone.utc)
    with banc.desk() as d:
        aujourdhui_mod.semer(d, liste, courriels=suivis)
        for i in range(a_relire):
            cle = hashlib.sha256(('mesure56118-%d' % i).encode()).hexdigest()
            d.db.execute('INSERT OR REPLACE INTO manual_drafts(mail_key,data,updated) VALUES(?,?,?)',
                         (cle, json.dumps({'matter': liste[i % len(liste)]['id'], 'result': {'requires_decision': True, 'limits': []}}),
                          (maintenant - timedelta(minutes=i * 13)).isoformat()))
        from agent import missions567
        missions567.ensure_schema(d)
        etats = ('answered', 'prepared', 'verified', 'error', 'cancelled', 'answered', 'abstained', 'decision')
        for i in range(missions):
            quand = (maintenant - timedelta(hours=i * 5)).isoformat()
            d.db.execute('INSERT OR IGNORE INTO missions_v567(id,owner,request_key,fingerprint,instruction,matter,kind,state,context,plan,exceptions,job_id,ref,created,updated) '
                         'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                         ('m56118-%03d' % i, 'cabinet', 'cle-%03d' % i, 'empreinte-%03d' % i, 'Préparer une note fictive %d pour le dossier %s' % (i, liste[i % len(liste)]['id']),
                          liste[i % len(liste)]['id'], 'note', etats[i % len(etats)], '{}', '{}', '[]', None, '', quand, quand))
        d.db.commit()
    return liste


# ------------------------------------------------------------------------------------------------ une session (processus neuf)
def session(args):
    sys.path.insert(0, str(ROOT))
    sys.path.insert(0, str(ROOT / 'scripts'))
    nav = _module('parcours_navigateur_banc56118', ROOT / 'scripts' / 'parcours-navigateur.py')
    aujourdhui_mod = _module('mesure_aujourdhui_banc56118', ROOT / 'scripts' / 'mesure-aujourdhui.py')
    import logging
    logging.getLogger('waitress').setLevel(logging.CRITICAL)
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    latence = Latence(args.latence_min, args.latence_max, graine=args.graine)
    chemin_page, utile_js = PAGES[args.session]
    resultat = {'page': args.session, 'etalon_avant_ms': etalon(), 'ouvertures': []}
    base = tempfile.mkdtemp(prefix='axh-mesure56118-')
    banc = nav.Banc(base)
    nc = None
    try:
        banc.preparer()
        noms = ['DOS-%03d - %s' % (i + 1, aujourdhui_mod.NOMS[(i + 1) % 6]) for i in range(args.dossiers)]
        nc = FauxNextcloud(latence, noms)
        secret_nc = Path(base) / 'donnees' / 'nextcloud.secret'
        secret_nc.write_text('mot-de-passe-fictif-nextcloud', encoding='utf-8')
        secret_nc.chmod(0o600)
        if not args.stockage_local:
            banc.config['nextcloud'] = {'url': nc.url, 'username': 'cabinet', 'password_file': str(secret_nc), 'roots': ['/Dossiers'], 'matter_roots': ['/Dossiers']}
        banc.config['calendar'] = {'urls': [nc.url + '/remote.php/dav/calendars/cabinet/personnel/'], 'timezone': 'Europe/Paris', 'notice_hours': 0}
        if args.modele_arrete:              # Ollama arrêté : port de bouclage fermé (refus de connexion, ~2 s sous Windows)
            import socket as _socket
            with _socket.socket() as _sonde:
                _sonde.bind(('127.0.0.1', 0))
                ferme = _sonde.getsockname()[1]
            banc.config['ollama']['url'] = 'http://127.0.0.1:%d' % ferme
        from agent.common import private_json
        private_json(banc.config_path, banc.config)
        t0 = time.perf_counter()
        imap = preparer_messagerie(banc, args.courriels, latence, sort=not args.sans_sort)
        semer_cabinet(banc, aujourdhui_mod, args.dossiers, args.suivis, args.missions, args.a_relire)
        resultat['semis_s'] = round(time.perf_counter() - t0, 1)
        instrumenter_http({nc.port: 'nextcloud', urlsplit(banc.modele.url).port: 'modele'})
        instrumenter_sqlite()
        # démarrage du banc avec l'enveloppe de relevé (même code que ``Banc.demarrer``, application enveloppée)
        from waitress import create_server
        from agent.web import App
        from agent import __version__, budget_ledger5689, passerelle5689
        import socket
        with socket.socket() as probe:
            probe.bind(('127.0.0.1', 0))
            banc.port = probe.getsockname()[1]
        banc.origine = 'http://127.0.0.1:%d' % banc.port
        banc.auth['origin'] = banc.origine
        private_json(banc.auth_path, banc.auth)
        budget_ledger5689.preparer(banc.config, 'web', __version__)
        passerelle5689.installer(banc.config)
        application = App(str(banc.config_path), str(banc.auth_path))
        import agent.web as _web
        if hasattr(_web, 'prechauffer'):     # comme ``agent.web.serve`` (5.6.118) : modules des pages importés avant l'écoute du port
            resultat['prechauffage_ms'] = round(_web.prechauffer() * 1000)
        releve = Releve(application, sortie, args.profil)
        banc.serveur = create_server(releve, host='127.0.0.1', port=banc.port, threads=8, send_bytes=1, max_request_body_size=20_100_000)
        threading.Thread(target=banc.serveur.run, daemon=True, name='banc-waitress').start()
        banc.url = banc.origine + nav.PREFIX
        banc.poser_style(os.environ.get('AXIORHUB_BANC_STYLE') or 'classique')
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=not args.voir, args=['--host-resolver-rules=' + nav.regles_resolution()],
                                         **({'channel': 'msedge'} if args.navigateur == 'msedge' else {}))
            try:
                context = browser.new_context(viewport={'width': 1366, 'height': 900}, locale='fr-FR')
                if args.trace:
                    context.add_init_script(TRACE_JS)
                s = nav.Session(banc, context)
                p = s.page
                # connexion, retour sur une page neutre (la page mesurée reste froide)
                s.aller('/connexion')
                p.fill('#cx48-ident', banc.ident)
                p.fill('#cx48-pass', banc.mot_de_passe)
                p.eval_on_selector('input[name=suite]', "(e, v) => { e.value = v; }", nav.PREFIX + '/guide')
                with p.expect_navigation(timeout=60000):
                    p.click('form.cx48-form button[type=submit]')
                nav.attendre_calme(p)
                time.sleep(args.pause)
                for n in range(1 + args.chaudes):
                    resultat['ouvertures'].append(ouvrir(p, banc, releve, imap, nc, chemin_page, utile_js, 'froide' if n == 0 else 'chaude', args))
                    if n == 0 and args.capture:
                        s.capture(sortie / ('%s-froide.png' % args.session))
                    time.sleep(args.pause)
                if args.isoler:
                    resultat['isole'] = rejouer(banc, releve, context, resultat['ouvertures'][-1], args)
                resultat['erreurs_console'] = s.erreurs[:10]
                resultat['externes'] = s.externes[:5]
                context.close()
            finally:
                browser.close()
        resultat['appels_modele'] = banc.modele.nombre()
        resultat['appelants_sqlite'] = dict(sorted(APPELANTS_SQLITE.items(), key=lambda x: -x[1])[:40])
    finally:
        try:
            banc.arreter()
        except Exception:   # noqa: BLE001
            pass
        if nc is not None:
            nc.arreter()
        shutil.rmtree(base, ignore_errors=True)
    resultat['etalon_apres_ms'] = etalon()
    return resultat


def _chemin(url):
    parts = urlsplit(url)
    return parts.path.replace('/agent-courriel', '', 1) + ('?' + parts.query[:120] if parts.query else '')


def ouvrir(p, banc, releve, imap, nc, chemin_page, utile_js, nature, args):
    debut_journal, debut_nc, debut_imap = len(releve.journal), len(nc.journal), len(imap.journal_lent)
    p.evaluate('performance.clearResourceTimings()') if nature != 'froide' else None
    t0 = time.time()
    p.goto(banc.url + chemin_page, wait_until='commit')
    try:
        # 5.6.118 : sondage toutes les 10 ms (et non à chaque image) : pendant le chargement, Edge ne produit parfois qu'une image toutes
        # les 230 à 700 ms (relevé par ``--trace``, sans tâche longue) ; un sondage par image mesurait cette cadence, pas la page.
        utile = p.wait_for_function(utile_js, timeout=args.delai * 1000, polling=10).json_value()
        image = p.evaluate('() => new Promise(r => requestAnimationFrame(() => r(performance.now())))')
    except Exception:   # noqa: BLE001 — contenu jamais visible : noté, sans arrêter la mesure
        utile = image = None
    nav_calme(p, args)
    perf = p.evaluate(PERF_JS)
    trace = p.evaluate('window.__axTrace || null') if args.trace else None
    ressources = [r for r in perf['ressources'] if not any(f in r['url'] for f in FLUX_PERMANENTS)]
    calme = max([perf['doc'].get('fin') or 0] + [r['fin'] for r in ressources]) if ressources or perf['doc'] else None
    journal = [dict(x) for x in releve.journal[debut_journal:]]
    requetes = []
    for r in [dict(perf['doc'], type='document')] + ressources:
        chemin = _chemin(r['url'])
        st = {x['nom']: round(x['ms'], 1) for x in r.get('st') or []}
        desc = {x['nom']: x.get('desc') for x in r.get('st') or []}
        ligne = {'chemin': chemin, 'type': r['type'], 'debut_ms': round(r.get('debut', 0) or 0, 1), 'fin_ms': round(r.get('fin') or 0, 1),
                 'duree_nav_ms': round(r.get('duree') or 0, 1), 'octets': r.get('octets'), 'attente_ms': round(r.get('attente') or 0, 1)}
        for cle in ('banc-serveur', 'imap', 'banc-imap_reseau', 'banc-imap_faux_cpu', 'banc-nextcloud', 'banc-modele', 'banc-http_autre', 'sqlite', 'blocs',
                    'auth', 'banc-sqlite_connexions'):
            if cle in st:
                ligne[cle.replace('banc-', '') + '_ms'] = st[cle]
        for cle in ('imap', 'banc-nextcloud', 'sqlite', 'banc-modele', 'banc-sqlite_connexions'):
            if desc.get(cle):
                ligne[cle.replace('banc-', '') + '_n'] = desc[cle]
        requetes.append(ligne)
    return {'trace': trace, 'nature': nature, 'utile_ms': round(utile, 1) if utile else None, 'image_ms': round(image, 1) if image else None, 'fcp_ms': round(perf['fcp'], 1) if perf['fcp'] else None,
            'dcl_ms': round(perf['dcl'], 1) if perf['dcl'] else None, 'load_ms': round(perf['load'], 1) if perf['load'] else None,
            'calme_ms': round(calme, 1) if calme else None, 'requetes': requetes, 'journal_serveur': journal,
            'nextcloud': [list(x[1:]) for x in nc.journal[debut_nc:]], 'imap': [list(x[1:]) for x in imap.journal_lent[debut_imap:]],
            'duree_totale_s': round(time.time() - t0, 2)}


def rejouer(banc, releve, context, ouverture, args):
    """Rejeu séquentiel (aucune autre requête en cours) de chaque requête non statique de la dernière ouverture, ``--isoler`` fois,
    directement par l'application WSGI enveloppée (cookies de la session) : coût serveur propre de chaque requête, sans concurrence."""
    import io as _io
    cookies = '; '.join('%s=%s' % (c['name'], c['value']) for c in context.cookies())
    hote = urlsplit(banc.origine).netloc
    out = []
    vus = set()
    for r in ouverture['requetes']:
        if r['chemin'].startswith(('/static/', '/sw.js', '/live/events')) or r['chemin'] in vus or r['type'] == 'beacon':
            continue
        vus.add(r['chemin'])
        chemin, _, requete = r['chemin'].partition('?')
        durees, statut = [], ''
        releve.isole = True
        for k in range(args.isoler):
            env = {'REQUEST_METHOD': 'GET', 'PATH_INFO': '/agent-courriel' + chemin, 'QUERY_STRING': requete, 'SERVER_NAME': '127.0.0.1',
                   'SERVER_PORT': hote.split(':')[1], 'HTTP_HOST': hote, 'REMOTE_ADDR': '127.0.0.1', 'HTTP_COOKIE': cookies,
                   'HTTP_ACCEPT': 'text/html' if r['type'] == 'document' else 'application/json', 'HTTP_SEC_FETCH_SITE': 'same-origin',
                   'HTTP_SEC_FETCH_MODE': 'navigate' if r['type'] == 'document' else 'cors', 'wsgi.url_scheme': 'http',
                   'wsgi.input': _io.BytesIO(b''), 'wsgi.errors': _io.StringIO(), 'SCRIPT_NAME': ''}
            retenu = {}

            def sr(status, headers, exc_info=None):
                retenu['status'] = status
            debut = time.perf_counter()
            b''.join(releve(env, sr))
            durees.append((time.perf_counter() - debut) * 1000)
            statut = retenu.get('status', '?').split(' ')[0]
        releve.isole = False
        j = releve.journal[-1]
        out.append({'chemin': r['chemin'], 'statut': statut, 'ms': resume(durees), 'st': j.get('st', ''),
                    **{k: v for k, v in j.items() if k.startswith(('imap', 'nextcloud', 'modele', 'http_autre'))}})
    return out


def nav_calme(p, args):
    """Calme du réseau : aucune requête en cours depuis 700 ms (flux d'activité exclu), au plus ``--delai`` secondes."""
    import parcours_navigateur_banc56118 as nav
    nav.attendre_calme(p, calme=700, maximum=args.delai * 1000)


# ------------------------------------------------------------------------------------------------ rapport
def synthese(sessions):
    par_page = {}
    for s in sessions:
        par_page.setdefault(s['page'], []).append(s)
    out = {}
    for page, liste in par_page.items():
        ligne = {}
        for nature in ('froide', 'chaude'):
            ouvertures = [o for s in liste for o in s['ouvertures'] if o['nature'] == nature]
            ligne[nature] = {k: resume([o.get(k) for o in ouvertures]) for k in ('utile_ms', 'image_ms', 'fcp_ms', 'dcl_ms', 'load_ms', 'calme_ms')}
            ligne[nature]['contenu_jamais_visible'] = sum(1 for o in ouvertures if o['utile_ms'] is None)
            # requêtes de l'ouverture, regroupées par chemin (sans les paramètres variables)
            groupes = {}
            for o in ouvertures:
                for r in o['requetes']:
                    cle = re.sub(r'([?&](?:v|t|_)=)[^&]*', r'\1…', r['chemin'])
                    g = groupes.setdefault(cle, {'type': r['type'], 'n': 0, 'nav': [], 'serveur': [], 'imap': [], 'nextcloud': [], 'octets': [], 'debut': []})
                    g['n'] += 1
                    g['nav'].append(r['duree_nav_ms'])
                    g['debut'].append(r['debut_ms'])
                    g['octets'].append(r.get('octets') or 0)
                    for k in ('serveur', 'imap', 'nextcloud'):
                        if r.get(k + '_ms') is not None:
                            g[k].append(r[k + '_ms'])
            ligne[nature]['requetes'] = sorted(({'chemin': c, 'type': g['type'], 'par_ouverture': round(g['n'] / max(1, len(ouvertures)), 2),
                                                 'debut_mediane_ms': resume(g['debut'])['mediane'], 'nav_ms': resume(g['nav']),
                                                 'serveur_ms': resume(g['serveur']) if g['serveur'] else None,
                                                 'imap_ms': resume(g['imap']) if g['imap'] else None,
                                                 'nextcloud_ms': resume(g['nextcloud']) if g['nextcloud'] else None,
                                                 'octets_mediane': resume(g['octets'])['mediane']} for c, g in groupes.items()),
                                               key=lambda x: -(x['nav_ms']['mediane'] or 0))
            ligne[nature]['commandes_imap_par_ouverture'] = resume([len(o['imap']) for o in ouvertures])
            ligne[nature]['requetes_nextcloud_par_ouverture'] = resume([len(o['nextcloud']) for o in ouvertures])
        ligne['etalon_ms'] = resume([s['etalon_avant_ms'] for s in liste] + [s['etalon_apres_ms'] for s in liste])
        ligne['appels_modele'] = sum(s.get('appels_modele', 0) for s in liste)
        ligne['erreurs_console'] = sorted({e for s in liste for e in s.get('erreurs_console', [])})[:10]
        out[page] = ligne
    return out


def texte_rapport(rapport):
    lignes = ['Mesure de l’ouverture des pages (5.6.118, lot L3) — %s' % rapport['mesure_le'],
              'Machine : %(systeme)s, %(coeurs_logiques)s cœurs logiques, %(processeur)s' % rapport['machine'] + (', %s Go' % rapport['machine']['memoire_go'] if rapport['machine'].get('memoire_go') else ''),
              'Protocole : %s' % json.dumps(rapport['protocole'], ensure_ascii=False), '']
    for page, l in rapport['synthese'].items():
        lignes.append('== %s (étalon de charge : médiane %s ms, max %s ms ; appels au modèle : %s)' % (page, l['etalon_ms']['mediane'], l['etalon_ms']['max'], l['appels_modele']))
        for nature in ('froide', 'chaude'):
            x = l[nature]
            lignes.append('  %-7s utile méd %s / p95 %s ms | image suivante méd %s / p95 %s | FCP méd %s | DCL méd %s | load méd %s | calme méd %s / p95 %s ms | IMAP/ouv. %s | Nextcloud/ouv. %s | jamais visible %d'
                          % (nature, x['utile_ms']['mediane'], x['utile_ms']['p95'], x['image_ms']['mediane'], x['image_ms']['p95'], x['fcp_ms']['mediane'], x['dcl_ms']['mediane'], x['load_ms']['mediane'],
                             x['calme_ms']['mediane'], x['calme_ms']['p95'], x['commandes_imap_par_ouverture']['mediane'], x['requetes_nextcloud_par_ouverture']['mediane'],
                             x['contenu_jamais_visible']))
            for r in x['requetes'][:25]:
                lignes.append('     %-70s %-10s ×%-4s début %7s nav %7s/%7s srv %7s imap %7s nc %7s  %s o'
                              % (r['chemin'][:70], r['type'], r['par_ouverture'], r['debut_mediane_ms'], r['nav_ms']['mediane'], r['nav_ms']['p95'],
                                 (r['serveur_ms'] or {}).get('mediane'), (r['imap_ms'] or {}).get('mediane'), (r['nextcloud_ms'] or {}).get('mediane'), r['octets_mediane']))
        if l['erreurs_console']:
            lignes.append('  erreurs console : %s' % ' | '.join(l['erreurs_console']))
        lignes.append('')
    return '\n'.join(lignes)


def main(argv=None):
    parser = argparse.ArgumentParser(description='Mesure de l’ouverture d’Aujourd’hui et de Courriels (poste de développement, données fictives).')
    parser.add_argument('--pages', default='aujourdhui,courriels')
    parser.add_argument('--sessions', type=int, default=5, help='sessions (processus neufs) par page : une ouverture froide chacune')
    parser.add_argument('--chaudes', type=int, default=6, help='réouvertures à chaud par session')
    parser.add_argument('--courriels', type=int, default=11000)
    parser.add_argument('--dossiers', type=int, default=20)
    parser.add_argument('--suivis', type=int, default=3000, help='courriels suivis dans la base locale (work_items)')
    parser.add_argument('--missions', type=int, default=40)
    parser.add_argument('--a-relire', type=int, default=40)
    parser.add_argument('--latence-min', type=float, default=40.0)
    parser.add_argument('--latence-max', type=float, default=80.0)
    parser.add_argument('--sans-sort', action='store_true', help='serveur IMAP sans SORT (RFC 5256)')
    parser.add_argument('--modele-arrete', action='store_true', help='Ollama arrêté : adresse du modèle sur un port fermé (IA en pause)')
    parser.add_argument('--stockage-local', action='store_true', help='dossier local synchronisé au lieu de WebDAV (agendas toujours en CalDAV)')
    parser.add_argument('--profil', default='', help='expression régulière : profil cProfile des requêtes serveur correspondantes')
    parser.add_argument('--pause', type=float, default=1.0, help='secondes entre deux ouvertures')
    parser.add_argument('--delai', type=int, default=30, help='attente maximale (s) du contenu et du calme')
    parser.add_argument('--capture', action='store_true')
    parser.add_argument('--trace', action='store_true', help='journal des changements de la liste des courriels dans la page')
    parser.add_argument('--isoler', type=int, default=0, help='rejeu séquentiel de chaque requête non statique (N fois) après les ouvertures')
    parser.add_argument('--graine', type=int, default=56118)
    parser.add_argument('--navigateur', choices=('msedge', 'chromium'), default='msedge')
    parser.add_argument('--voir', action='store_true')
    parser.add_argument('--sortie', default=str(Path(tempfile.gettempdir()) / 'axh-mesure56118'))
    parser.add_argument('--session', default='', help=argparse.SUPPRESS)      # usage interne : une session dans ce processus
    parser.add_argument('--resultat', default='', help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.session:
        resultat = session(args)
        Path(args.resultat).write_text(json.dumps(resultat, ensure_ascii=False), encoding='utf-8')
        return 0
    sortie = Path(args.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    sessions = []
    pages = [x.strip() for x in args.pages.split(',') if x.strip()]
    for k in range(args.sessions):
        for page in (pages if k % 2 == 0 else list(reversed(pages))):
            fichier = sortie / ('session-%s-%02d.json' % (page, k + 1))
            cmd = [sys.executable, str(Path(__file__).resolve()), '--session', page, '--resultat', str(fichier)]
            for nom in ('isoler', 'chaudes', 'courriels', 'dossiers', 'suivis', 'missions', 'a_relire', 'latence_min', 'latence_max', 'pause', 'delai', 'navigateur', 'profil', 'sortie'):
                cmd += ['--' + nom.replace('_', '-'), str(getattr(args, nom))]
            cmd += ['--graine', str(args.graine + k)]
            cmd += [x for x, v in (('--sans-sort', args.sans_sort), ('--modele-arrete', args.modele_arrete), ('--stockage-local', args.stockage_local), ('--capture', args.capture and k == 0), ('--voir', args.voir)) if v]
            debut = time.monotonic()
            proc = subprocess.run(cmd, cwd=str(ROOT), capture_output=True, text=True, encoding='utf-8', errors='replace')
            if proc.returncode != 0 or not fichier.is_file():
                print('session %s %d en échec :\n%s' % (page, k + 1, (proc.stdout + proc.stderr)[-3000:]), file=sys.stderr, flush=True)
                continue
            sessions.append(json.loads(fichier.read_text(encoding='utf-8')))
            print('session %-10s %d/%d : %.0f s' % (page, k + 1, args.sessions, time.monotonic() - debut), flush=True)
    from agent import __version__
    rapport = {'version': __version__, 'mesure_le': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'machine': machine(),
               'protocole': {'navigateur': args.navigateur, 'fenetre': '1366x900', 'sessions_par_page': args.sessions, 'chaudes_par_session': args.chaudes,
                             'courriels_reception': args.courriels, 'pages_de_25': math.ceil(args.courriels / 25), 'dossiers': args.dossiers,
                             'courriels_suivis_locaux': args.suivis, 'missions': args.missions, 'a_relire': args.a_relire,
                             'latence_ms': [args.latence_min, args.latence_max], 'connexion_imap': '2 latences (TCP, TLS)',
                             'imap_sort': not args.sans_sort, 'stockage': 'dossier local' if args.stockage_local else 'WebDAV distant (faux Nextcloud)',
                             'agendas': 'CalDAV distant (faux Nextcloud), cache local semé',
                             'ia': ('Ollama arrêté (port fermé)' if args.modele_arrete else 'faux fournisseur qui répond') + ', au repos (aucune mission lancée)',
                             'froide': 'processus neuf, cache HTTP vide, connexion puis page neutre /guide', 'chaude': 'réouverture dans la même session',
                             'utile': 'premier élément du contenu principal visible (sélecteur de la page, sondé toutes les 10 ms)',
                             'image': 'première image (requestAnimationFrame) produite après le contenu utile', 'calme': 'fin de la dernière requête hors /live/events'},
               'synthese': synthese(sessions)}
    (sortie / 'rapport.json').write_text(json.dumps(rapport, ensure_ascii=False, indent=1), encoding='utf-8')
    texte = texte_rapport(rapport)
    (sortie / 'rapport.txt').write_text(texte, encoding='utf-8')
    print(texte)
    return 0 if sessions else 1


if __name__ == '__main__':
    sys.path.insert(0, str(ROOT))
    sys.exit(main())

#!/usr/bin/env python3
"""AxiorHub Pilote — mode poste : l'agent sur un poste de travail, sans serveur, dans une fenêtre.

Ubuntu 24.04 (5.6.20), Windows 11 (5.6.25) et macOS (5.6.117, lot M), même interface et mêmes services.

  poste.py                   démarre les services s'ils ne tournent pas, puis ouvre la fenêtre
  poste.py --no-window       services seulement (Ubuntu : unité systemd utilisateur ; Windows : lancement à l'ouverture de session)
  poste.py --stop            arrête les services lancés par ce poste
  poste.py --status          état (port, processus) et emplacement des dossiers
  poste.py --print-password  identifiant et mot de passe locaux (pour un navigateur ordinaire)
  poste.py --liaison URI     5.6.97 : lien axiorhub://chatgpt/liaison?id=… (liaison ChatGPT demandée par le serveur du cabinet)
  poste.py --demo [--langue en|de|es|fr]   5.6.107 (lot M) : mode Démo (données et interface dans la langue choisie, français par défaut)
  poste.py --demo            5.6.107 (lot M) : mode Démo — cabinet fictif prérempli, dossier de données et port propres (8779),
                             session ouverte d'office, aucun effet externe (agent/demo56107.py) ; jamais par-dessus l'installation réelle

Dossiers :
- Ubuntu (XDG) : données, configuration et secrets dans ~/.local/share/axiorhub-pilote ; journaux dans ~/.local/state/axiorhub-pilote.
- Windows : %LOCALAPPDATA%\\AxiorHub Pilote\\donnees et ...\\journaux (profil de l'utilisateur, réservé à son compte).
- macOS (5.6.117, lot M) : ~/Library/Application Support/AxiorHub Pilote/donnees ; journaux dans ~/Library/Logs/AxiorHub Pilote
  (agent/macos56117.py) ; services à l'ouverture de session par un LaunchAgent (macos/deploiement.py).

Fenêtre :
- Ubuntu : WebKitGTK ; les identifiants locaux ne répondent qu'à l'origine locale.
- Windows : Microsoft Edge en mode application (moteur WebView2 intégré à Windows 11), profil dédié ; connexion par jeton de
  lancement à usage unique échangé contre un cookie de session (agent/poste_session.py), aucun mot de passe à saisir.
- macOS (5.6.117, lot M) : même jeton de lancement ; fenêtre d'application d'Edge, de Chrome ou de Chromium s'il est installé
  (profil dédié), sinon le navigateur par défaut (Safari) ; une petite fenêtre « AxiorHub Pilote » (Tk) rouvre la page et arrête
  les services (« Quitter », Cmd-Q), puisque fermer un onglet ne dit rien à l'application.

Premier lancement : configuration sans secret (même modèle que le conteneur Docker, adresses locales pour Ollama et Kokoro),
compte local « admin » avec un mot de passe aléatoire enregistré en privé ; la fenêtre ouvre ensuite Paramètres › Connexions.
Services : interface (127.0.0.1 seulement), worker, veille IMAP, passage périodique de l'agent, surveillés et relancés de façon bornée.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

try:
    from agent.portable import fcntl, kill_tree, pid_alive   # 5.6.25 : verrous et processus portables Linux / Windows
except ImportError:   # pragma: no cover - arbre incomplet
    fcntl = None
    kill_tree = pid_alive = None
RESTART_LIMIT = (5, 600)   # 5.6.24 (F24) : au plus 5 reprises par service en 10 minutes, puis défaut visible

ROOT = Path(__file__).resolve().parent
APP = 'axiorhub-pilote'
WINDOWS_APP = 'AxiorHub Pilote'
DEFAULT_PORT = 8769
PREFIX = '/agent-courriel'
WINDOWS = os.name == 'nt'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def paths(home=None):
    explicit = home or os.environ.get('AXIORHUB_POSTE_HOME')
    home = Path(explicit or Path.home()).expanduser().absolute()   # 5.6.25 : les services travaillent depuis le dossier de l'application
    if sys.platform == 'darwin':   # 5.6.117 (lot M) : emplacements de macOS
        from agent.macos56117 import dossiers
        d = dossiers(home)
        data, logs = d['donnees'], d['journaux']
    elif WINDOWS:
        local = (home / 'AppData' / 'Local') if explicit else Path(os.environ.get('LOCALAPPDATA') or home / 'AppData' / 'Local')
        base = local / WINDOWS_APP
        data, logs = base / 'donnees', base / 'journaux'
    else:
        data = home / '.local' / 'share' / APP
        logs = home / '.local' / 'state' / APP
    return {'home': home, 'data': data, 'logs': logs, 'config': data / 'config.json', 'auth': data / 'ui-auth.json',
            'password': data / 'mot-de-passe-local', 'runtime': logs / 'runtime.json', 'state': data / 'state'}


def service_python():
    """Interpréteur des services : Python courant, ou l'exécutable console de l'application empaquetée (Windows :
    ``axiorhub-service.exe`` ; macOS, 5.6.117 : ``axiorhub-service`` dans ``Contents/MacOS``)."""
    if getattr(sys, 'frozen', False):
        for nom in ('axiorhub-service.exe', 'axiorhub-service'):
            console = Path(sys.executable).with_name(nom)
            if console.is_file():
                return str(console)
    return sys.executable


def _write_private(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, 'w', encoding='utf-8') as handle:
        handle.write(text)


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=16384, r=8, p=1).hex()


def origin_for(port):
    return 'http://127.0.0.1:%d' % int(port)


def bootstrap(p, port=DEFAULT_PORT, python=None):
    """Configuration sans secret et compte local au premier lancement ; ensuite, seule l'origine (port) est mise à jour."""
    p['data'].mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p['data'], 0o700)
    except OSError:
        pass
    p['logs'].mkdir(parents=True, exist_ok=True)
    if not p['config'].exists():
        env = {**os.environ, 'AXIORHUB_DATA_DIR': str(p['data']),
               'AXIORHUB_OLLAMA_URL': os.environ.get('AXIORHUB_OLLAMA_URL', 'http://127.0.0.1:11434'),
               'AXIORHUB_SPEECH_URL': os.environ.get('AXIORHUB_SPEECH_URL', 'http://127.0.0.1:8880'),
               'AXIORHUB_PUBLIC_URL': origin_for(port), 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONUTF8': '1'}
        subprocess.run([python or service_python(), str(ROOT / 'docker' / 'bootstrap.py')], env=env, check=True,
                       stdout=subprocess.DEVNULL, cwd=str(ROOT), creationflags=NO_WINDOW)
    origin = origin_for(port)
    if p['auth'].exists():
        auth = json.loads(p['auth'].read_text(encoding='utf-8'))
        if auth.get('origin') != origin or not auth.get('poste'):
            auth['origin'] = origin
            auth['poste'] = True   # 5.6.25 : connexion de la fenêtre locale par jeton de lancement
            _write_private(p['auth'], json.dumps(auth, ensure_ascii=False) + '\n')
        return auth
    password = secrets.token_urlsafe(18)
    salt = secrets.token_bytes(16)
    auth = {'username': 'admin', 'salt': salt.hex(), 'hash': _scrypt(password, salt), 'csrf': secrets.token_urlsafe(32),
            'origin': origin, 'prefix': PREFIX, 'poste': True}
    internal = p['data'] / 'internal-auth.json'
    if internal.exists():
        try:
            token_hash = json.loads(internal.read_text(encoding='utf-8')).get('api_token_sha256')
            if token_hash:
                auth['api_token_sha256'] = token_hash
        except (OSError, ValueError):
            pass
    _write_private(p['password'], password + '\n')
    _write_private(p['auth'], json.dumps(auth, ensure_ascii=False) + '\n')
    return auth


def credentials(p):
    auth = json.loads(p['auth'].read_text(encoding='utf-8'))
    password = p['password'].read_text(encoding='utf-8').strip() if p['password'].exists() else ''
    return auth.get('username', 'admin'), password


def _lock_path(p):
    return p['logs'] / 'poste.lock'


def _lock_held(p):
    """5.6.24 (F24) : l'instance est vivante si son verrou est tenu ; un ancien PID réutilisé par un autre programme ne compte pas."""
    if fcntl is None:
        return None
    try:
        with open(_lock_path(p), 'a') as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            fcntl.flock(handle, fcntl.LOCK_UN)
            return False
    except OSError:
        return None


def _alive(pid):
    if pid_alive is not None:
        return pid_alive(pid)
    try:
        os.kill(int(pid), 0)
        return True
    except (OSError, ValueError, TypeError):
        return False


def runtime(p):
    try:
        info = json.loads(p['runtime'].read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not _alive(info.get('pid')):   # 5.6.25 : jamais os.kill(pid, 0) sous Windows (cela terminerait le processus)
        return None
    if _lock_held(p) is False:
        return None   # fichier périmé : PID vivant mais ce n'est plus l'instance AxiorHub
    return info


def first_run(p):
    """5.6.24 (F19) : profil neuf = ni dossier de travail local ni Nextcloud renseigné."""
    try:
        cfg = json.loads(p['config'].read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return True
    nc = cfg.get('nextcloud') or {}
    return not nc.get('local_path') and 'example.com' in str(nc.get('url', 'example.com'))


def chemin_ouverture(p):
    """5.6.121 (lot PL2) : au premier lancement, le premier écran (« Confiez un travail », dossier fictif, ouvrir un dossier, configurer) ;
    ensuite l'accueil. Paramètres n'est plus le point d'entrée : le guide détaillé reste derrière « Configurer ». 5.6.122 : l'accueil est
    la page Aujourd'hui (« / » affiche encore l'ancien tableau de la messagerie)."""
    return '/premiers-pas' if first_run(p) else '/aujourdhui'


def probe(port, timeout=2):
    """Code HTTP de l'interface locale (401 = service prêt, authentification attendue) ou None."""
    try:
        with urllib.request.urlopen(origin_for(port) + PREFIX + '/', timeout=timeout) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (urllib.error.URLError, OSError):
        return None


class Supervisor:
    """Interface, worker, veille IMAP et passage périodique de l'agent, comme les unités systemd du serveur."""

    SERVICES = ('interface', 'worker', 'veille')

    def __init__(self, p, port=DEFAULT_PORT, python=None, interval_minutes=5, root=ROOT, demo=False):
        self.p, self.port, self.python, self.root = p, int(port), python or service_python(), Path(root)
        # 5.6.107 (lot M) : démo — interface et travailleur seulement (ni veille IMAP, ni passage périodique, ni liaison), environnement de la démo
        self.demo = bool(demo)
        self.services = ('interface', 'worker') if self.demo else self.SERVICES
        self.interval = max(1, int(interval_minutes)) * 60
        self.procs, self.logs, self.stop_event = {}, {}, threading.Event()
        self.timer = self.monitor = None
        self.args, self.restarts, self.faults, self.lock = {}, {}, {}, None
        self.registry_lock = threading.Lock()
        self.owui_generation = None   # 5.6.114 (lot L4) : génération d'Open WebUI du poste en marche (changée par une mise à jour)

    def _spawn(self, name, args, commande=None, extra_env=None, cwd=None):
        """``commande`` (5.6.114, lot L4) : programme lancé tel quel (Open WebUI du poste, dans son propre environnement) au lieu de
        l'interpréteur des services ; ``extra_env`` et ``cwd`` lui sont propres."""
        log = self.logs.get(name)
        if log is None or log.closed:
            log = open(self.p['logs'] / (name + '.log'), 'ab')
            self.logs[name] = log
        env = {**os.environ, 'PYTHONDONTWRITEBYTECODE': '1', 'PYTHONIOENCODING': 'utf-8', 'PYTHONUTF8': '1'}
        if commande is not None:   # programme d'un autre environnement Python : rien de l'interpréteur de l'application (paquet figé)
            env = {k: v for k, v in env.items() if not k.startswith(('_PYI', '_MEIPASS')) and k not in ('PYTHONHOME', 'PYTHONPATH', 'VIRTUAL_ENV')}
        if extra_env:
            env.update(extra_env)
        if self.demo:   # 5.6.107 (lot M) : dossier de données et comptes de la démo, jamais ceux du poste réel
            from agent.demo56107 import environnement
            env.update(environnement(self.p['data']))
        if os.name == 'posix':
            extra = {'start_new_session': True}   # groupe de processus : les descendants s'arrêtent avec lui
        else:
            extra = {'creationflags': NO_WINDOW | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)}   # 5.6.25 : sans console visible
        self.args[name] = args
        argv = list(commande) if commande is not None else [self.python, *args]
        self.procs[name] = subprocess.Popen(argv, cwd=str(cwd or self.root), stdout=log, stderr=subprocess.STDOUT, env=env, **extra)
        return self.procs[name]

    def _write_runtime(self):
        _write_private(self.p['runtime'], json.dumps({'pid': os.getpid(), 'port': self.port, 'started': getattr(self, 'started', ''),
                                                      'processes': {k: self.procs[k].pid for k in self.services if k in self.procs},
                                                      'restarts': {k: len(v) for k, v in self.restarts.items()}, 'defauts': self.faults}) + '\n')

    def start(self):
        self.p['logs'].mkdir(parents=True, exist_ok=True)
        if fcntl is not None:   # 5.6.24 (F24) : une seule instance par profil, verrou du système tenu pendant toute la vie du superviseur
            self.lock = open(_lock_path(self.p), 'a')
            try:
                fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                self.lock.close(); self.lock = None
                raise RuntimeError('instance_axiorhub_deja_active')
        cfg = ['--config', str(self.p['config'])]
        self._spawn('interface', [str(self.root / 'web.py'), 'serve', *cfg, '--auth', str(self.p['auth']), '--port', str(self.port)])
        self._spawn('worker', [str(self.root / 'web.py'), 'worker', *cfg])
        if not self.demo:   # 5.6.107 (lot M) : en démo, aucune veille IMAP ni passage périodique
            self._spawn('veille', [str(self.root / 'web.py'), 'watch', *cfg])
        self.started = time.strftime('%Y-%m-%dT%H:%M:%S')
        if not self.demo:
            self.timer = threading.Thread(target=self._periodic, name='axiorhub-poste-periodique', daemon=True)
            self.timer.start()
        self.monitor = threading.Thread(target=self._watch, name='axiorhub-poste-surveillance', daemon=True)
        self.monitor.start()
        self.p['runtime'].parent.mkdir(parents=True, exist_ok=True)
        self._write_runtime()
        return self

    def _liaison103(self):
        """5.6.103 (lot L) : processus « liaison » (``web.py liaison``) lancé seulement quand la liaison entre postes est activée dans
        Paramètres, arrêté dès qu'elle ne l'est plus : sans activation, aucun port n'est ouvert au réseau. Relances bornées comme les autres."""
        try:
            from agent.liaison56103 import active_dans
            voulu = active_dans(self.p['config'])
        except Exception:   # pylint: disable=broad-except — module absent ou base illisible : la liaison reste fermée
            voulu = False
        with self.registry_lock:
            if self.stop_event.is_set():
                return
            proc = self.procs.get('liaison')
            vivant = proc is not None and proc.poll() is None
            if voulu and not vivant and 'liaison' not in self.faults:
                now = time.time()
                history = [t for t in self.restarts.get('liaison', []) if now - t < RESTART_LIMIT[1]]
                if proc is not None:
                    if len(history) >= RESTART_LIMIT[0]:
                        self.faults['liaison'] = 'arrets_repetes_code_%s' % proc.returncode
                        self._log('Liaison entre postes arrêtée %d fois en 10 minutes : relance suspendue (voir liaison.log).' % len(history))
                        return
                    history.append(now)
                    self.restarts['liaison'] = history
                self._spawn('liaison', [str(self.root / 'web.py'), 'liaison', '--config', str(self.p['config'])])
            elif not voulu:
                self.faults.pop('liaison', None)
                if vivant:
                    self._terminate(proc)

    def _openwebui114(self):
        """5.6.114 (lot L4) : Open WebUI installé sur ce poste, lancé seulement s'il est installé et choisi (Paramètres › Open WebUI),
        arrêté dès qu'il ne l'est plus, relancé sur une nouvelle génération (mise à jour, retour) ; relances bornées comme les autres ;
        journal ``openwebui.log``. Jamais en démo."""
        try:
            from agent.openwebui_poste56114 import commande_service, generation_voulue
            generation = generation_voulue(self.p['config'])
        except Exception:   # pylint: disable=broad-except — module absent ou état illisible : rien n'est lancé
            generation = None
        with self.registry_lock:
            if self.stop_event.is_set():
                return
            proc = self.procs.get('openwebui')
            vivant = proc is not None and proc.poll() is None
            if generation is None:
                self.faults.pop('openwebui', None)
                self.owui_generation = None
                if vivant:
                    self._terminate(proc)
                return
            if vivant and self.owui_generation != generation:
                self._terminate(proc)
                try:
                    proc.wait(30)
                except subprocess.TimeoutExpired:
                    pass
                self.faults.pop('openwebui', None)
                self.restarts.pop('openwebui', None)
                proc, vivant = None, False
            if vivant or 'openwebui' in self.faults:
                return
            try:   # port (repris s'il est libre) et environnement choisis seulement au lancement
                voulu = commande_service(self.p['config'], self.port)
            except Exception:   # pylint: disable=broad-except — aucun port libre, coffre illisible : nouvel essai au tour suivant
                voulu = None
            if voulu is None:
                return
            if proc is not None and self.owui_generation == voulu['generation']:
                now = time.time()
                history = [t for t in self.restarts.get('openwebui', []) if now - t < RESTART_LIMIT[1]]
                if len(history) >= RESTART_LIMIT[0]:
                    self.faults['openwebui'] = 'arrets_repetes_code_%s' % proc.returncode
                    self._log('Open WebUI du poste arrêté %d fois en 10 minutes : relance suspendue (voir openwebui.log).' % len(history))
                    return
                history.append(now)
                self.restarts['openwebui'] = history
                self._log('Open WebUI du poste arrêté (code %s) : relance n° %d.' % (proc.returncode, len(history)))
            self.owui_generation = voulu['generation']
            self._spawn('openwebui', [], commande=voulu['argv'], extra_env=voulu['env'], cwd=voulu['cwd'])

    def _moteur118(self):
        """5.6.118 (lot E2) : moteur local (llama-server) installé par l'administrateur et voulu « en marche » : lancé avec AxiorHub, relancé
        au plus 5 fois en 10 minutes (puis défaut visible dans Paramètres › IA) ; rien sans installation. Jamais en démo."""
        try:
            from agent.pilote_moteur56118 import surveiller
        except Exception:   # pylint: disable=broad-except — module absent : rien n'est lancé
            return
        if not self.stop_event.is_set():
            surveiller(self.p['config'])

    def _chatterbox123(self):
        try:
            from agent.chatterbox_poste56123 import surveiller
        except Exception:   # pylint: disable=broad-except — module absent : rien n'est lancé
            return
        if not self.stop_event.is_set():
            surveiller(self.p['config'])

    def _watch(self):
        """5.6.24 (F24) : surveillance bornée — un service arrêté est relancé avec une temporisation progressive ; au-delà de
        RESTART_LIMIT, la boucle de plantage devient un défaut visible (runtime.json, journal) au lieu d'une relance infinie."""
        while not self.stop_event.wait(2):
            if not self.demo:   # 5.6.107 (lot M) : jamais de liaison entre postes en démo
                self._liaison103()
                self._openwebui114()   # 5.6.114 (lot L4) : Open WebUI de ce poste
                self._moteur118()      # 5.6.118 (lot E2) : llama-server installé par l'administrateur (démarré avec AxiorHub, relances bornées)
                self._chatterbox123()  # 5.6.123 : serveur Chatterbox de « Ma voix » installé par boutons (voulu en marche → lancé, relances bornées)
            for name in self.services:
                proc = self.procs.get(name)
                if proc is None or proc.poll() is None or name in self.faults:
                    continue
                now = time.time()
                history = [t for t in self.restarts.get(name, []) if now - t < RESTART_LIMIT[1]]
                if len(history) >= RESTART_LIMIT[0]:
                    self.faults[name] = 'arrets_repetes_code_%s' % proc.returncode
                    self._log('Service %s arrêté %d fois en 10 minutes : relance suspendue (voir %s.log).' % (name, len(history), name))
                    self._write_runtime()
                    continue
                if self.stop_event.wait(min(60, 2 ** len(history))):
                    return
                with self.registry_lock:
                    if self.stop_event.is_set():
                        return
                    history.append(time.time())
                    self.restarts[name] = history
                    self._log('Service %s arrêté (code %s) : relance n° %d.' % (name, proc.returncode, len(history)))
                    self._spawn(name, self.args[name])
                    self._write_runtime()

    def _log(self, message):
        try:
            with open(self.p['logs'] / 'superviseur.log', 'a', encoding='utf-8') as handle:
                handle.write(time.strftime('%Y-%m-%dT%H:%M:%S ') + message + '\n')
        except OSError:
            pass

    def _periodic(self):
        """Passage périodique de l'agent : processus enregistré (arrêté avec les autres), jamais un subprocess.run non suivi (F24)."""
        while not self.stop_event.wait(self.interval):
            with self.registry_lock:
                if self.stop_event.is_set():
                    return
                try:
                    proc = self._spawn('passage', [str(self.root / 'manage.py'), '--config', str(self.p['config']), 'run'])
                except OSError:
                    continue
            deadline = time.time() + 3600
            while proc.poll() is None and not self.stop_event.is_set() and time.time() < deadline:
                time.sleep(1)
            if proc.poll() is None and not self.stop_event.is_set():
                self._log('Passage périodique interrompu après une heure.')
                self._terminate(proc)

    def wait_ready(self, timeout=60):
        deadline = time.time() + timeout
        while time.time() < deadline:
            if probe(self.port) in (200, 401):
                return True
            if self.procs['interface'].poll() is not None:
                return False
            time.sleep(0.5)
        return False

    def alive(self):
        return {name: proc.poll() is None for name, proc in self.procs.items()}

    @staticmethod
    def _terminate(proc, sig=signal.SIGTERM):
        if proc.poll() is not None:
            return
        try:
            if os.name == 'posix':
                os.killpg(proc.pid, sig)   # le groupe entier : aucun descendant oublié
            elif kill_tree is not None:
                kill_tree(proc.pid)        # 5.6.25 : Windows — arbre de processus (taskkill /T), aucun descendant oublié
            else:
                proc.kill()
        except (OSError, ProcessLookupError):
            pass

    def stop(self, timeout=15):
        self.stop_event.set()
        if not self.demo:   # 5.6.118 (lot E2) : llama-server arrêté proprement avec AxiorHub (état voulu gardé : il redémarrera avec lui)
            try:
                from agent.pilote_moteur56118 import arreter_service
                arreter_service(self.p['config'])
            except Exception:   # pylint: disable=broad-except
                pass
            try:   # 5.6.123 : serveur Chatterbox de « Ma voix » arrêté avec AxiorHub (état voulu gardé)
                from agent.chatterbox_poste56123 import arreter_tout
                arreter_tout()
            except Exception:   # pylint: disable=broad-except
                pass
        with self.registry_lock:
            procs = list(self.procs.values())
        for proc in procs:
            self._terminate(proc)
        deadline = time.time() + timeout
        for proc in procs:
            try:
                proc.wait(max(0.1, deadline - time.time()))
            except subprocess.TimeoutExpired:
                self._terminate(proc, getattr(signal, 'SIGKILL', signal.SIGTERM))
                try:
                    proc.wait(5)
                except subprocess.TimeoutExpired:
                    pass
        for log in self.logs.values():
            log.close()
        try:
            self.p['runtime'].unlink()
        except OSError:
            pass
        if self.lock is not None:
            try:
                fcntl.flock(self.lock, fcntl.LOCK_UN)
            except OSError:
                pass
            self.lock.close()
            self.lock = None


def open_window(url, user, password, title='AxiorHub Pilote'):
    """Fenêtre WebKitGTK (Ubuntu 24.04 : gir1.2-webkit2-4.1) avec authentification locale automatique ; False si GTK manque."""
    try:
        import gi
        gi.require_version('Gtk', '3.0')
        gi.require_version('WebKit2', '4.1')
        from gi.repository import Gtk, WebKit2
    except (ImportError, ValueError):
        return False
    window = Gtk.Window(title=title)
    window.set_default_size(1280, 860)
    view = WebKit2.WebView()
    parsed = urllib.parse.urlsplit(url)
    origin = '%s://%s' % (parsed.scheme, parsed.netloc)

    def authenticate(_view, request):
        # 5.6.24 (F24) : les identifiants locaux ne répondent qu'à l'origine locale attendue (hôte et port) ; toute autre demande est annulée
        try:
            ok = request.get_host() in ('127.0.0.1', 'localhost') and int(request.get_port()) == int(parsed.port or 80)
        except (AttributeError, TypeError, ValueError):
            ok = False
        if not ok:
            request.cancel()
            return True
        request.authenticate(WebKit2.Credential.new(user, password, WebKit2.CredentialPersistence.FOR_SESSION))
        return True

    def policy(_view, decision, kind):
        # liens externes : navigateur du système ; la fenêtre AxiorHub ne quitte jamais l'origine locale
        if kind in (WebKit2.PolicyDecisionType.NAVIGATION_ACTION, WebKit2.PolicyDecisionType.NEW_WINDOW_ACTION):
            try:
                target = decision.get_navigation_action().get_request().get_uri() or ''
            except AttributeError:
                return False
            if target and not (target == origin or target.startswith(origin + '/') or target.startswith('about:')):
                webbrowser.open(target)
                decision.ignore()
                return True
        return False
    view.connect('authenticate', authenticate)
    view.connect('decide-policy', policy)
    window.add(view)
    view.load_uri(url)
    window.connect('destroy', Gtk.main_quit)
    window.show_all()
    Gtk.main()
    return True


def edge_path():
    """Microsoft Edge (présent sur tout Windows 11) ; None s'il est introuvable."""
    for base in (os.environ.get('ProgramFiles(x86)'), os.environ.get('ProgramFiles'), os.environ.get('LOCALAPPDATA')):
        if base:
            candidate = Path(base) / 'Microsoft' / 'Edge' / 'Application' / 'msedge.exe'
            if candidate.is_file():
                return str(candidate)
    return None


def edge_command(edge, url, profile):
    """Fenêtre d'application Edge : sans barre d'adresse ni onglets, profil dédié à AxiorHub (cookies, cache, réglages séparés)."""
    return [edge, '--app=' + url, '--user-data-dir=' + str(profile), '--no-first-run', '--no-default-browser-check',
            '--disable-sync', '--window-size=1320,900', '--disable-features=msEdgeStartupBoost,Translate']


def open_window_windows(url, p):
    """5.6.25 : fenêtre Windows. Attend sa fermeture ; retourne False si Edge est introuvable, None si une fenêtre existait déjà."""
    edge = edge_path()
    if not edge:
        return False
    profile = p['data'] / 'fenetre-edge'
    profile.mkdir(parents=True, exist_ok=True)
    started = time.time()
    proc = subprocess.Popen(edge_command(edge, url, profile))
    state, watcher = {}, None
    try:   # 5.6.30 : identité AxiorHub dans la barre des tâches (icône, groupe, épinglage) et suivi réel de la fenêtre
        from windows import marque
        watcher = marque.brand(proc, sys.executable, state=state)
    except Exception:   # pylint: disable=broad-except
        watcher = None
    proc.wait()
    if watcher is not None:
        watcher.join()   # Edge confie la fenêtre à un processus enfant : on attend la fermeture de la fenêtre elle-même
        if state.get('seen'):
            return True
    if time.time() - started < 4:
        return None   # Edge a confié l'adresse à une fenêtre AxiorHub déjà ouverte avec ce profil
    return True


def local_url(p, port, path):
    """Adresse d'ouverture : Windows et macOS — jeton de lancement à usage unique (aucun mot de passe à saisir) ; Ubuntu — adresse
    directe (la fenêtre WebKitGTK répond elle-même à l'authentification)."""
    if not (WINDOWS or sys.platform == 'darwin'):
        return origin_for(port) + PREFIX + path
    from agent.poste_session import new_launch_token
    token = new_launch_token(p['auth'])
    return origin_for(port) + PREFIX + '/poste-session?' + urllib.parse.urlencode({'jeton': token, 'suite': path})


def macos_browser_command(navigateur, url, profile):
    """5.6.117 (lot M) : fenêtre d'application d'un navigateur Chromium sous macOS (même forme que sous Windows)."""
    return edge_command(navigateur, url, profile)


def open_window_macos(url, p, owner=True, reopen=None, stopping=None):
    """5.6.117 (lot M) : page d'AxiorHub dans une fenêtre d'application (Edge, Chrome, Chromium) ou dans le navigateur par défaut
    (``open``), puis petite fenêtre de contrôle Tk (« Rouvrir », « Quitter ») tant que l'utilisateur ne quitte pas. ``owner`` : ce
    processus a lancé les services (Quitter les arrête) ; sinon ils appartiennent au LaunchAgent (la fenêtre se ferme seulement).
    Rend True si la fenêtre de contrôle a été montrée, False sinon (Tk absent : l'appelant attend l'arrêt)."""
    from agent import macos56117 as M

    def ouvrir(adresse):
        navigateur = M.executable_navigateur()
        if navigateur:
            profile = p['data'] / 'fenetre-navigateur'
            profile.mkdir(parents=True, exist_ok=True)
            M.lancer(macos_browser_command(navigateur, adresse, profile))
        else:
            M.lancer([M.OPEN, adresse])
    ouvrir(url)
    try:
        import tkinter
        from tkinter import ttk
    except ImportError:
        return False
    try:
        root = tkinter.Tk()
    except tkinter.TclError:   # pas de session graphique
        return False
    root.title('AxiorHub Pilote')
    root.resizable(False, False)
    frame = ttk.Frame(root, padding=16)
    frame.grid()
    ttk.Label(frame, text='AxiorHub Pilote est ouvert dans votre navigateur.', wraplength=360, justify='left').grid(sticky='w')
    ttk.Label(frame, wraplength=360, justify='left',
              text=('Gardez cette fenêtre : « Quitter » arrête AxiorHub Pilote sur ce Mac.' if owner else
                    'Les services ont été démarrés ailleurs (ouverture de session ou autre fenêtre) ; fermer celle-ci ne les arrête pas.')).grid(sticky='w', pady=(6, 10))
    boutons = ttk.Frame(frame)
    boutons.grid(sticky='e')
    ttk.Button(boutons, text='Rouvrir la fenêtre', command=lambda: ouvrir(reopen() if reopen else url)).grid(row=0, column=0, padx=4)
    ttk.Button(boutons, text='Quitter' if owner else 'Fermer', command=root.destroy).grid(row=0, column=1)
    try:
        root.createcommand('tk::mac::Quit', root.destroy)   # Cmd-Q et « Quitter » du menu de l'application
        root.createcommand('tk::mac::ReopenApplication', lambda *_: ouvrir(reopen() if reopen else url))   # clic sur l'icône du Dock
    except tkinter.TclError:
        pass

    def veille():   # arrêt demandé de l'extérieur (« poste.py --stop », fin de session) : la fenêtre se ferme aussi
        if stopping is not None and stopping.is_set():
            root.destroy()
            return
        root.after(1000, veille)
    root.after(1000, veille)
    root.mainloop()
    return True


def basic_header(user, password):
    return 'Basic ' + base64.b64encode((user + ':' + password).encode('utf-8')).decode('ascii')


def stop_instance(p):
    """Arrête l'instance enregistrée et ses services (Windows : arbre de processus ; Ubuntu : signal au superviseur)."""
    info = runtime(p)
    if not info:
        return None
    if WINDOWS:
        if kill_tree is not None:
            kill_tree(info['pid'])
        for pid in (info.get('processes') or {}).values():
            if kill_tree is not None and _alive(pid):
                kill_tree(pid)
        try:
            p['runtime'].unlink()
        except OSError:
            pass
    else:
        os.kill(int(info['pid']), signal.SIGTERM)
    return info


DEMO_PORT = 8779   # 5.6.107 (lot M) : port de la démo, distinct de celui du poste réel


def paths_demo(home=None):
    """5.6.107 (lot M) : dossiers de la démo — à côté des données réelles (Windows : « AxiorHub Pilote/demo » dans LOCALAPPDATA ; Ubuntu :
    ~/.local/share/axiorhub-pilote-demo), jamais dedans ; journaux, verrou et profil de fenêtre dans le dossier de la démo."""
    from agent.demo56107 import dossier_poste
    data = dossier_poste(home)
    logs = data / 'journaux'
    return {'home': Path(home or os.environ.get('AXIORHUB_POSTE_HOME') or Path.home()).expanduser().absolute(), 'data': data, 'logs': logs,
            'config': data / 'config.json', 'auth': data / 'ui-auth.json', 'password': data / 'mot-de-passe-local', 'runtime': logs / 'runtime.json',
            'state': data / 'state', 'demo': True}


def preparer_demo(p, port, langue=None):
    """5.6.107 (lot M) : crée la démo au premier lancement, la remet à neuf si elle date d'un autre jour ; refuse un dossier occupé
    par autre chose qu'une démo (installation réelle) et vérifie l'isolement de sa configuration avant tout lancement. Langue : celle
    demandée (``--langue``) ; sans demande, celle de la démo existante ; une autre langue que celle de la démo existante la refait."""
    from agent import demo56107
    if not p['config'].exists():
        demo56107.creer(p['data'], origine=origin_for(port), langue=langue or 'fr')
    elif langue and demo56107.langue_de(p['data']) != langue:
        demo56107.reinitialiser(p['data'], langue=langue)
    else:
        demo56107.preparer_lancement(p['data'])
    demo56107.verifier_isolement(json.loads(p['config'].read_text(encoding='utf-8')))
    try:
        (p['data'] / 'quitter.demande').unlink()
    except OSError:
        pass


def _surveiller_quitter(p, supervisor, stopping):
    """5.6.107 (lot M) : « Quitter » dans le bandeau : les services de la démo s'arrêtent ; la fenêtre affiche le message de fin."""
    from agent.demo56107 import quitter_demande
    while not stopping.wait(2):
        if quitter_demande(p['data']):
            time.sleep(1)
            stopping.set()
            supervisor.stop()
            return


def main(argv=None):
    parser = argparse.ArgumentParser(description='AxiorHub Pilote — mode poste')
    parser.add_argument('--no-window', action='store_true', help='services seulement (sans fenêtre)')
    parser.add_argument('--stop', action='store_true')
    parser.add_argument('--status', action='store_true')
    parser.add_argument('--print-password', action='store_true')
    parser.add_argument('--port', type=int, default=int(os.environ.get('AXIORHUB_POSTE_PORT', DEFAULT_PORT)))
    parser.add_argument('--home', default=None)
    parser.add_argument('--interval', type=int, default=5, help='passage périodique de l’agent (minutes)')
    parser.add_argument('--keep-running', action='store_true', help='laisser les services tourner après la fermeture de la fenêtre')
    parser.add_argument('--liaison', default='', help='lien axiorhub://chatgpt/liaison?id=… (identifiant opaque seulement)')
    parser.add_argument('--demo', action='store_true', help='mode Démo : cabinet fictif prérempli, sans compte ni modèle, aucun effet externe')
    parser.add_argument('--langue', choices=('fr', 'en', 'de', 'es'), default=None, help='mode Démo : langue des données et de l’interface')
    args = parser.parse_args(argv)
    p = paths(args.home)
    if args.demo:   # 5.6.107 (lot M) : dossier, port, verrou et fenêtre propres à la démo ; l'installation réelle n'est ni lue ni modifiée
        if args.liaison:
            print('La liaison n’existe pas en mode Démo.', file=sys.stderr)
            return 2
        p = paths_demo(args.home)
        if args.port == DEFAULT_PORT:
            args.port = DEMO_PORT
    liaison_id = ''
    if args.liaison:   # 5.6.97 (A05) : jamais une commande ni un domaine venus du lien ; seul l'identifiant opaque est retenu
        from agent.chatgpt5697 import lire_lien
        from agent.common import Stop
        try:
            liaison_id = lire_lien(args.liaison)
        except Stop:
            print('Lien de liaison refusé.', file=sys.stderr)
            return 2
    if args.status:
        info = runtime(p)
        print(json.dumps({'actif': bool(info), 'runtime': info, 'interface': probe(info['port']) if info else None,
                          'dossiers': {'donnees': str(p['data']), 'journaux': str(p['logs'])}}, ensure_ascii=False, indent=2))
        return 0
    if args.stop:
        info = stop_instance(p)
        print(('Arrêt demandé (pid %s).' % info['pid']) if info else 'Aucun service AxiorHub lancé par ce poste.')
        return 0
    if args.demo and not (args.status or args.stop):
        try:
            preparer_demo(p, args.port, args.langue)
        except Exception as error:   # pylint: disable=broad-except — refus d'isolement ou dossier occupé : rien n'est lancé
            print('Démo impossible : ' + str(error), file=sys.stderr)
            return 1
    auth = bootstrap(p, args.port)
    user, password = credentials(p)
    if args.print_password:
        print('Adresse : ' + auth['origin'] + PREFIX + '/\nIdentifiant : ' + user + '\nMot de passe : ' + password)
        return 0
    existing = runtime(p)
    supervisor = None
    stopping = threading.Event()
    if existing and probe(existing['port']) in (200, 401):
        port = int(existing['port'])
    else:
        port = args.port
        try:
            supervisor = Supervisor(p, port, interval_minutes=args.interval, demo=args.demo).start()
        except RuntimeError as error:
            print('Une instance AxiorHub est déjà active pour ce profil (' + str(error) + ').', file=sys.stderr)
            return 1

        def on_signal(*_):
            stopping.set()
        for sig in (signal.SIGTERM, signal.SIGINT) + ((signal.SIGBREAK,) if hasattr(signal, 'SIGBREAK') else ()):
            signal.signal(sig, on_signal)
        if not supervisor.wait_ready(90):
            supervisor.stop()
            print('L’interface locale n’a pas démarré : consultez ' + str(p['logs'] / 'interface.log'), file=sys.stderr)
            return 1
    path = chemin_ouverture(p)   # 5.6.24 (F19) : premier lancement guidé ; 5.6.121 (lot PL2) : premier écran unique, plus Paramètres
    if args.demo:   # 5.6.107 (lot M) : la découverte commence par le courriel ; « Quitter » arrête les services de la démo
        path = '/courriels'
        if supervisor:
            threading.Thread(target=_surveiller_quitter, args=(p, supervisor, stopping), daemon=True, name='axiorhub-demo-quitter').start()
    if liaison_id:   # 5.6.97 (A05) : carte ChatGPT du poste, volet « Liaison demandée par le serveur du cabinet »
        path = '/parametres?' + urllib.parse.urlencode({'rubrique': 'ia', 'liaison': liaison_id}) + '#chatgpt5662'
    if args.no_window:
        print('Services AxiorHub actifs sur ' + origin_for(port) + PREFIX + path + ' (identifiants : --print-password)')
        if supervisor:
            while not stopping.wait(1):
                pass
            supervisor.stop()
        return 0
    url = local_url(p, port, path)
    if sys.platform == 'darwin':   # 5.6.117 (lot M) : navigateur (fenêtre d'application si possible) et fenêtre de contrôle
        shown = open_window_macos(url, p, owner=supervisor is not None, reopen=lambda: local_url(p, port, path),
                                  stopping=stopping)
        if not shown and supervisor:   # sans fenêtre de contrôle : les services restent actifs jusqu'au signal d'arrêt
            while not stopping.wait(1):
                pass
    elif WINDOWS:
        shown = open_window_windows(url, p)
        if shown is False:
            webbrowser.open(url)
        if shown is not True and supervisor:   # navigateur ordinaire ou fenêtre déjà ouverte : les services restent actifs
            while not stopping.wait(1):
                pass
    elif not open_window(url, user, password):
        print('Fenêtre indisponible (python3-gi, gir1.2-gtk-3.0 et gir1.2-webkit2-4.1 requis) : ouverture du navigateur.\n'
              'Identifiant : ' + user + ' — mot de passe dans ' + str(p['password']))
        webbrowser.open(url)
        if supervisor:
            while not stopping.wait(1):
                pass
    if supervisor and not args.keep_running:
        supervisor.stop()
    return 0


if __name__ == '__main__':
    sys.exit(main())

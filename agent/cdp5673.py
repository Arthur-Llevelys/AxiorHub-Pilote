"""5.6.73 : pilotage d'un navigateur Chromium (Edge, Chrome, Chromium) installé sur le poste, par le protocole DevTools.

Aucune dépendance ajoutée : un petit client WebSocket (RFC 6455, côté client) et le protocole DevTools en JSON. Le navigateur est
lancé VISIBLE, avec un profil propre à AxiorHub (connexions conservées d'une séance à l'autre, jamais le profil personnel de
l'avocat), sur un port de débogage choisi par le navigateur et lié à 127.0.0.1 seulement.

Fonctionne seulement sur le poste (application Windows ou Ubuntu) : jamais sur le serveur du cabinet.
"""
import base64
import json
import os
from pathlib import Path
import queue
import re
import secrets
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request

from .common import Stop

WINDOWS_CANDIDATES = (
    r'%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe',
    r'%ProgramFiles%\Microsoft\Edge\Application\msedge.exe',
    r'%ProgramFiles%\Google\Chrome\Application\chrome.exe',
    r'%ProgramFiles(x86)%\Google\Chrome\Application\chrome.exe',
    r'%LocalAppData%\Google\Chrome\Application\chrome.exe',
    r'%LocalAppData%\Chromium\Application\chrome.exe',
)
UNIX_NAMES = ('microsoft-edge', 'microsoft-edge-stable', 'google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser')


def find_browser(env=None):
    """Chemin du navigateur Chromium du poste ('' s'il n'y en a pas). ``AXIORHUB_NAVIGATEUR`` force un chemin."""
    env = os.environ if env is None else env
    forced = str(env.get('AXIORHUB_NAVIGATEUR') or '').strip()
    if forced:
        return forced if Path(forced).is_file() else ''
    if os.name == 'nt':
        for raw in WINDOWS_CANDIDATES:
            path = os.path.expandvars(raw)
            if '%' not in path and Path(path).is_file():
                return path
        return ''
    for name in UNIX_NAMES:
        found = shutil.which(name)
        if found:
            return found
    if sys.platform == 'darwin':   # 5.6.117 (lot M) : Edge, Chrome ou Chromium dans /Applications ou ~/Applications
        from .macos56117 import executable_navigateur
        return executable_navigateur() or ''
    return ''


# ------------------------------------------------------------------------------------------------------- WebSocket (client)
class WebSocket:
    """Client WebSocket minimal : trames texte, fragmentation, ping/pong, fermeture. Pas de TLS (127.0.0.1 seulement)."""

    def __init__(self, url, timeout=15):
        if not url.startswith('ws://127.0.0.1:') and not url.startswith('ws://localhost:'):
            raise Stop('navigateur_adresse_devtools_invalide')
        rest = url[len('ws://'):]
        hostport, _, path = rest.partition('/')
        host, _, port = hostport.partition(':')
        self.sock = socket.create_connection((host, int(port)), timeout=timeout)
        key = base64.b64encode(secrets.token_bytes(16)).decode()
        request = ('GET /%s HTTP/1.1\r\nHost: %s\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
                   'Sec-WebSocket-Version: 13\r\n\r\n') % (path, hostport, key)
        self.sock.sendall(request.encode('ascii'))
        head = b''
        while b'\r\n\r\n' not in head:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise Stop('navigateur_devtools_ferme')
            head += chunk
            if len(head) > 65536:
                raise Stop('navigateur_devtools_reponse_invalide')
        status, _, self._buffer = head.partition(b'\r\n\r\n')
        if b' 101 ' not in status.split(b'\r\n', 1)[0]:
            raise Stop('navigateur_devtools_refuse')
        self.sock.settimeout(None)
        self._lock = threading.Lock()

    def _recv_exact(self, n):
        while len(self._buffer) < n:
            chunk = self.sock.recv(max(65536, n - len(self._buffer)))
            if not chunk:
                raise ConnectionError('websocket_ferme')
            self._buffer += chunk
        data, self._buffer = self._buffer[:n], self._buffer[n:]
        return data

    def send_text(self, text):
        payload = text.encode('utf-8')
        header = bytearray([0x81])
        n = len(payload)
        if n < 126:
            header.append(0x80 | n)
        elif n < 65536:
            header.append(0x80 | 126)
            header += struct.pack('!H', n)
        else:
            header.append(0x80 | 127)
            header += struct.pack('!Q', n)
        mask = secrets.token_bytes(4)
        header += mask
        masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self._lock:
            self.sock.sendall(bytes(header) + masked)

    def _send_control(self, opcode, payload=b''):
        mask = secrets.token_bytes(4)
        frame = bytes([0x80 | opcode, 0x80 | len(payload)]) + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
        with self._lock:
            self.sock.sendall(frame)

    def recv_text(self):
        """Message texte suivant (fragments réassemblés) ; ``None`` à la fermeture."""
        parts = []
        while True:
            b1, b2 = self._recv_exact(2)
            fin, opcode = b1 & 0x80, b1 & 0x0F
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack('!H', self._recv_exact(2))[0]
            elif n == 127:
                n = struct.unpack('!Q', self._recv_exact(8))[0]
            if b2 & 0x80:   # le serveur ne masque pas ; par prudence
                mask = self._recv_exact(4)
                data = bytes(b ^ mask[i % 4] for i, b in enumerate(self._recv_exact(n)))
            else:
                data = self._recv_exact(n)
            if opcode == 0x8:
                return None
            if opcode == 0x9:
                self._send_control(0xA, data[:125])
                continue
            if opcode == 0xA:
                continue
            parts.append(data)
            if fin:
                return b''.join(parts).decode('utf-8', 'replace')

    def close(self):
        try:
            self._send_control(0x8)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


# ------------------------------------------------------------------------------------------------------- client DevTools
class CDP:
    """Connexion DevTools : commandes avec réponse, événements en file ; sessions « à plat » (flatten) par onglet."""

    def __init__(self, ws):
        self.ws = ws
        self._next = 0
        self._waiting = {}
        self._lock = threading.Lock()
        self.events = queue.Queue()
        self.closed = False
        # 5.6.118 (lot C) : événements traités sans attendre la boucle de la séance (barrière réseau : une requête en pause ne peut pas
        # attendre le prochain pas) ; traités par un fil à part, jamais par le fil de lecture (qui doit rester libre pour les réponses).
        self._hooks = {}
        self._ecouteurs = {}         # 5.6.119 (lot A1) : observateurs supplémentaires (étapes de chargement d'un onglet), sans retirer l'événement
        self._hook_queue = queue.Queue()
        self._hook_thread = None
        self._reader = threading.Thread(target=self._read, name='cdp5673', daemon=True)
        self._reader.start()

    def brancher(self, methodes, rappel, garder=False):
        """5.6.118 (lot C) : ``rappel(message)`` reçoit les événements ``methodes`` dès leur arrivée, dans un fil dédié (ordre conservé).
        ``garder`` : l'événement reste aussi dans la file ordinaire (``drain``) pour la séance (téléchargements)."""
        for m in methodes:
            self._hooks[m] = (rappel, bool(garder))
        with self._lock:
            if self._hook_thread is None:
                self._hook_thread = threading.Thread(target=self._dispatch, name='cdp5673-barriere', daemon=True)
                self._hook_thread.start()

    def ecouter(self, methodes, rappel):
        """5.6.119 (lot A1) : ``rappel(message)`` reçoit AUSSI les événements ``methodes`` (dans le fil des rappels, ordre conservé), sans
        remplacer un rappel ``brancher`` ni retirer l'événement de la file ordinaire. Rend une fonction qui retire l'observateur."""
        with self._lock:
            for m in methodes:
                self._ecouteurs.setdefault(m, []).append(rappel)
            if self._hook_thread is None:
                self._hook_thread = threading.Thread(target=self._dispatch, name='cdp5673-barriere', daemon=True)
                self._hook_thread.start()

        def retirer():
            with self._lock:
                for m in methodes:
                    liste = self._ecouteurs.get(m) or []
                    if rappel in liste:
                        liste.remove(rappel)
        return retirer

    def _dispatch(self):
        while True:
            item = self._hook_queue.get()
            if item is None:
                return
            rappel, msg = item
            try:
                rappel(msg)
            except Exception:   # noqa: BLE001 — le rappel décide lui-même en échec fermé ; ce fil ne s'arrête jamais sur une erreur
                pass

    def _read(self):
        try:
            while True:
                raw = self.ws.recv_text()
                if raw is None:
                    break
                try:
                    msg = json.loads(raw)
                except ValueError:
                    continue
                if 'id' in msg:
                    box = self._waiting.pop(msg['id'], None)
                    if box is not None:
                        box.put(msg)
                else:
                    hook = self._hooks.get(msg.get('method'))
                    for rappel in tuple(self._ecouteurs.get(msg.get('method')) or ()):
                        self._hook_queue.put((rappel, msg))
                    if hook is not None:
                        self._hook_queue.put((hook[0], msg))
                    if hook is None or hook[1]:
                        self.events.put(msg)
        except (OSError, ConnectionError, ValueError):
            pass
        finally:
            self.closed = True
            for box in list(self._waiting.values()):
                box.put({'error': {'message': 'navigateur_ferme'}})
            self._waiting.clear()
            self._hook_queue.put(None)

    def envoyer(self, method, params=None, session=None):
        """5.6.118 (lot C) : commande sans attente de la réponse (décision d'une requête en pause : la réponse n'apporte rien)."""
        if self.closed:
            raise Stop('navigateur_ferme')
        with self._lock:
            self._next += 1
            ident = self._next
        msg = {'id': ident, 'method': method, 'params': params or {}}
        if session:
            msg['sessionId'] = session
        self.ws.send_text(json.dumps(msg))

    def send(self, method, params=None, session=None, timeout=30):
        if self.closed:
            raise Stop('navigateur_ferme')
        with self._lock:
            self._next += 1
            ident = self._next
        box = queue.Queue(maxsize=1)
        self._waiting[ident] = box
        msg = {'id': ident, 'method': method, 'params': params or {}}
        if session:
            msg['sessionId'] = session
        self.ws.send_text(json.dumps(msg))
        try:
            reply = box.get(timeout=timeout)
        except queue.Empty:
            self._waiting.pop(ident, None)
            raise Stop('navigateur_delai_depasse') from None
        if 'error' in reply:
            raise Stop('navigateur_erreur:' + str(reply['error'].get('message') or '')[:160])
        return reply.get('result') or {}

    def drain(self, method=None):
        """Événements reçus depuis le dernier appel (filtrés par méthode si demandé)."""
        out = []
        while True:
            try:
                ev = self.events.get_nowait()
            except queue.Empty:
                return out
            if method is None or ev.get('method') == method:
                out.append(ev)

    def close(self):
        self.ws.close()


# ------------------------------------------------------------------------------------------------------- lancement
class Browser:
    """Navigateur visible du poste, profil AxiorHub, port DevTools choisi par le navigateur (fichier DevToolsActivePort)."""

    def __init__(self, profile_dir, executable='', downloads_dir='', headless=False):
        self.headless = bool(headless)   # essais automatiques seulement : la séance de l'avocat est toujours visible
        self.profile = Path(profile_dir)
        self.executable = executable or find_browser()
        self.downloads = Path(downloads_dir) if downloads_dir else self.profile.parent / 'telechargements'
        self.process = None
        self.cdp = None

    def start(self, timeout=30, essais=2):
        if not self.executable:
            raise Stop('navigateur_absent_du_poste')
        self.profile.mkdir(parents=True, exist_ok=True)
        self.downloads.mkdir(parents=True, exist_ok=True)
        # 5.6.118 : un premier démarrage peut échouer (machine chargée, navigateur fermé aussitôt) : un second essai, puis le refus
        for essai in range(max(1, essais)):
            if self._lancer(timeout):
                return self
            if os.name != 'nt' and self.process is not None and self.process.poll() is None:   # lancé par nous, jamais connecté : arrêté
                try:
                    self.process.kill()
                    self.process.wait(timeout=5)
                except (OSError, subprocess.TimeoutExpired):
                    pass
            self.stop()
        raise Stop('navigateur_demarrage_impossible')

    def _lancer(self, timeout):
        marker = self.profile / 'DevToolsActivePort'
        try:
            marker.unlink()
        except OSError:
            pass
        args = [self.executable, '--remote-debugging-port=0', '--remote-debugging-address=127.0.0.1', '--user-data-dir=' + str(self.profile),
                '--no-first-run', '--no-default-browser-check', '--disable-sync', '--lang=fr-FR', '--new-window', 'about:blank']
        if self.headless:
            args.insert(1, '--headless=new')
        flags = 0x08000000 if os.name == 'nt' else 0   # CREATE_NO_WINDOW : pas de console (la fenêtre du navigateur reste visible)
        self.process = subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if marker.is_file():
                lines = marker.read_text(encoding='utf-8', errors='replace').splitlines()
                if len(lines) >= 2 and lines[0].strip().isdigit():
                    port, path = int(lines[0].strip()), lines[1].strip()
                    self.cdp = CDP(WebSocket('ws://127.0.0.1:%d%s' % (port, path)))
                    self.cdp.send('Browser.setDownloadBehavior', {'behavior': 'allowAndName', 'downloadPath': str(self.downloads),
                                                                  'eventsEnabled': True})
                    return True
            # pas d'arrêt si le processus lancé se termine : sous Windows, msedge.exe peut passer la main au navigateur et se fermer ;
            # ailleurs, un navigateur sorti sans fichier DevToolsActivePort ne démarrera plus : essai suivant sans attendre
            if os.name != 'nt' and self.process.poll() is not None and not marker.is_file():
                return False
            time.sleep(0.2)
        return False

    def alive(self):
        # 5.6.113 (essai réel) : sous Windows, msedge.exe lancé peut confier la fenêtre au navigateur déjà présent et sortir aussitôt ;
        # seule la connexion DevTools dit si le navigateur piloté est là.
        return bool(self.cdp and not self.cdp.closed)

    def reconnecter(self, timeout=5):
        """Reconnexion au navigateur piloté encore ouvert (fichier DevToolsActivePort du profil) : même profil, cookies conservés."""
        marker = self.profile / 'DevToolsActivePort'
        try:
            lines = marker.read_text(encoding='utf-8', errors='replace').splitlines()
            port, path = int(lines[0].strip()), lines[1].strip()
        except (OSError, ValueError, IndexError):
            return False
        try:
            if self.cdp is not None:
                self.cdp.close()
        except OSError:
            pass
        try:
            self.cdp = CDP(WebSocket('ws://127.0.0.1:%d%s' % (port, path), timeout=timeout))
            self.cdp.send('Browser.setDownloadBehavior', {'behavior': 'allowAndName', 'downloadPath': str(self.downloads), 'eventsEnabled': True})
            return True
        except (OSError, Stop, ValueError, ConnectionError):
            self.cdp = None
            return False

    def stop(self):
        if self.cdp is not None:
            try:
                self.cdp.send('Browser.close', timeout=5)
            except Stop:
                pass
            self.cdp.close()
            self.cdp = None
            deadline = time.monotonic() + 10   # le navigateur libère son profil (verrou supprimé à la sortie)
            while profil_occupe(self.profile) and time.monotonic() < deadline:   # « lockfile » (Windows) ou « SingletonLock » (ailleurs)
                time.sleep(0.2)
        # fermeture propre par DevTools (Browser.close : profil et cookies écrits) ; terminate seulement si le navigateur ne s'est pas fermé
        if self.process is not None and self.process.poll() is None and profil_occupe(self.profile):
            try:
                self.process.terminate()
                self.process.wait(timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                try:
                    self.process.kill()
                except OSError:
                    pass
        self.process = None


TELECHARGEMENTS_ENV = 'AXIORHUB_TELECHARGEMENTS'   # essais seulement : dossier « Téléchargements » simulé (jamais celui de l'utilisateur)
GUID = re.compile(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$')   # nom d'un téléchargement « allowAndName »


def telechargements_utilisateur():
    """5.6.113 (2nd essai réel) : dossier « Téléchargements » de l'utilisateur du système, que l'utilisateur sait retrouver (Windows :
    dossier connu FOLDERID_Downloads ; Ubuntu : XDG_DOWNLOAD_DIR, sinon ~/Téléchargements ou ~/Downloads). Jamais l'état interne."""
    essai = os.environ.get(TELECHARGEMENTS_ENV, '').strip()
    if essai:
        return Path(essai)
    if os.name == 'nt':
        try:
            import ctypes
            from ctypes import wintypes

            class _GUID(ctypes.Structure):
                _fields_ = [('Data1', wintypes.DWORD), ('Data2', wintypes.WORD), ('Data3', wintypes.WORD), ('Data4', ctypes.c_ubyte * 8)]
            dossier = _GUID(0x374DE290, 0x123F, 0x4565, (ctypes.c_ubyte * 8)(0x91, 0x64, 0x39, 0xC4, 0x92, 0x5E, 0x46, 0x7B))
            chemin = ctypes.c_wchar_p()
            if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(dossier), 0, None, ctypes.byref(chemin)) == 0 and chemin.value:
                valeur = chemin.value
                ctypes.windll.ole32.CoTaskMemFree(chemin)
                return Path(valeur)
        except (OSError, AttributeError, ValueError):
            pass
        return Path.home() / 'Downloads'
    try:
        conf = Path(os.environ.get('XDG_CONFIG_HOME') or (Path.home() / '.config')) / 'user-dirs.dirs'
        for ligne in conf.read_text(encoding='utf-8').splitlines():
            if ligne.strip().startswith('XDG_DOWNLOAD_DIR='):
                valeur = ligne.split('=', 1)[1].strip().strip('"').replace('$HOME', str(Path.home()))
                if valeur and valeur != str(Path.home()):
                    return Path(valeur)
    except OSError:
        pass
    for nom in ('Téléchargements', 'Downloads'):
        if (Path.home() / nom).is_dir():
            return Path.home() / nom
    return Path.home() / 'Downloads'


def extension_constatee(octets):
    """Extension déduite de la signature du fichier : PK… → .docx / .xlsx / .pptx (selon le contenu), sinon .zip ; %PDF → .pdf."""
    tete = bytes(octets[:8])
    if tete.startswith(b'%PDF-'):
        return '.pdf'
    if tete.startswith(b'PK\x03\x04'):
        import io
        import zipfile
        try:
            noms = zipfile.ZipFile(io.BytesIO(octets)).namelist()
        except (zipfile.BadZipFile, ValueError, OSError):
            return '.zip'
        for prefixe, ext in (('word/', '.docx'), ('xl/', '.xlsx'), ('ppt/', '.pptx')):
            if any(n.startswith(prefixe) for n in noms):
                return ext
        return '.zip'
    return ''


def nom_telecharge(nom, octets, defaut='Document'):
    """Nom d'un téléchargement : ``suggestedFilename`` (extension comprise) ; jamais un identifiant GUID ; extension déduite au besoin."""
    nom = Path(str(nom or '').replace('\\', '/')).name
    nom = re.sub(r'[\x00-\x1f<>:"|?*/\\]+', ' ', nom).strip(' .')[:120]
    souche = Path(nom).stem if nom else ''
    if not nom or GUID.fullmatch(souche or nom):
        nom = '%s %s' % (defaut, time.strftime('%Y-%m-%d %Hh%M'))
    if not Path(nom).suffix or GUID.fullmatch(Path(nom).stem):
        nom += extension_constatee(octets)
    return nom


def lancer_fenetre_normale(profile_dir, url, executable=''):
    """5.6.113 : même navigateur, MÊME profil AxiorHub, SANS port de débogage ni aucun drapeau de pilotage : une fenêtre ordinaire où
    l'avocat se connecte lui-même (Google refuse les connexions dans un navigateur piloté ; aucune protection n'est contournée)."""
    exe = executable or find_browser()
    if not exe:
        raise Stop('navigateur_absent_du_poste')
    args = [exe, '--user-data-dir=' + str(Path(profile_dir)), '--no-first-run', '--no-default-browser-check', str(url)]
    flags = 0x08000000 if os.name == 'nt' else 0
    return subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=flags)


def _processus_vivant(pid):
    if os.name == 'nt':     # sous Windows, os.kill(pid, 0) TERMINE le processus : jamais appelé ici (pas de « SingletonLock » sous Windows)
        return True
    try:
        os.kill(int(pid), 0)
    except ProcessLookupError:
        return False
    except (PermissionError, OverflowError, ValueError):
        return True     # processus d'un autre compte, ou valeur inattendue : prudence, on le tient pour vivant
    except OSError:
        return True
    return True


def _verrou_perime(lien):
    """5.6.118 (lot G) : « SingletonLock » de Chromium (Linux, macOS) : lien symbolique « machine-pid ». Après un arrêt brutal, le lien
    reste ; Chromium le tient lui-même pour périmé quand il désigne cette machine et un processus disparu. Même règle ici : sinon le profil
    paraît occupé pour toujours (« Se connecter dans une fenêtre normale » refusé, reconnexion à un navigateur mort)."""
    try:
        cible = os.readlink(lien)
    except OSError:
        return False
    machine, _, pid = str(cible).rpartition('-')
    if not machine or not pid.isdigit() or machine != socket.gethostname():
        return False
    return not _processus_vivant(pid)


def profil_occupe(profile_dir):
    """Le profil est-il ouvert par un navigateur ? Verrou du profil (« lockfile » sous Windows, « SingletonLock » ailleurs), qui reste
    posé tant qu'une fenêtre utilise ce profil, même quand le lanceur (msedge.exe) s'est déjà terminé. Un « SingletonLock » périmé
    (processus disparu sur cette machine) ne compte pas."""
    p = Path(profile_dir)
    if (p / 'lockfile').exists():
        return True
    lien = str(p / 'SingletonLock')
    return os.path.lexists(lien) and not _verrou_perime(lien)


def version_info(port):
    """Lecture de /json/version (diagnostic)."""
    with urllib.request.urlopen('http://127.0.0.1:%d/json/version' % int(port), timeout=5) as r:
        return json.loads(r.read().decode('utf-8'))

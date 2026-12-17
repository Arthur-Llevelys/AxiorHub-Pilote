"""5.6.25 : couche portable Linux / Windows du cœur d'AxiorHub.

Le code métier n'appelle plus directement les fonctions propres à Unix :

- ``fcntl.flock`` : verrous consultatifs de fichiers. Sous Linux, ``fcntl`` lui-même ; sous Windows, ``LockFileEx`` /
  ``UnlockFileEx`` (verrou partagé ou exclusif, non bloquant à la demande), avec la même sémantique que ``flock`` pour un
  fichier de verrou dédié : verrou porté par la poignée ouverte, libéré à sa fermeture, ``BlockingIOError`` si occupé.
- droits et propriétaires (``fchmod``, ``chmod``, ``chown``, ``geteuid``) : sous Windows, les données du poste vivent dans le
  profil de l'utilisateur (``%LOCALAPPDATA%``), déjà réservé à son compte ; ces appels deviennent sans effet au lieu d'échouer.
- programmes externes (LibreOffice, Tesseract, Poppler, eSpeak NG) : recherchés dans le ``PATH`` puis dans leurs dossiers
  d'installation habituels ; les limites de ressources (``preexec_fn``) n'existent que sous Linux, le délai maximal s'applique
  partout.
- 5.6.117 (lot M) : macOS se comporte comme Linux pour les verrous, les droits et les processus ; seuls les emplacements des
  programmes externes diffèrent (Homebrew ``/opt/homebrew/bin`` ou ``/usr/local/bin``, ``/Applications/LibreOffice.app``) et le
  ``PATH`` minimal des outils les inclut (``agent/macos56117.py``).
"""
import os
import threading
from contextlib import contextmanager
import re
from pathlib import Path
import shutil
import subprocess
import sys

WINDOWS = os.name == 'nt'
_VERROU_DLL = threading.Lock()


class _WinFlock:
    """Équivalent de ``fcntl`` limité à ``flock`` et à ses constantes, fondé sur LockFileEx."""
    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8
    _LOCKFILE_FAIL_IMMEDIATELY, _LOCKFILE_EXCLUSIVE_LOCK = 0x1, 0x2
    _ERROR_LOCK_VIOLATION, _ERROR_NOT_LOCKED = 33, 158

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        import msvcrt

        class OVERLAPPED(ctypes.Structure):
            _fields_ = [('Internal', ctypes.c_void_p), ('InternalHigh', ctypes.c_void_p), ('Offset', wintypes.DWORD),
                        ('OffsetHigh', wintypes.DWORD), ('hEvent', wintypes.HANDLE)]
        self._ctypes, self._msvcrt, self._OVERLAPPED = ctypes, msvcrt, OVERLAPPED
        k = ctypes.WinDLL('kernel32', use_last_error=True)
        self._lock = k.LockFileEx
        self._lock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(OVERLAPPED)]
        self._lock.restype = wintypes.BOOL
        self._unlock = k.UnlockFileEx
        self._unlock.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(OVERLAPPED)]
        self._unlock.restype = wintypes.BOOL

    def _handle(self, f):
        fd = f if isinstance(f, int) else f.fileno()
        return self._msvcrt.get_osfhandle(fd)

    def _release(self, handle):
        # Aucun état gardé par poignée : Windows réutilise les numéros de poignées fermées (un état mémorisé ferait croire
        # qu'un nouveau fichier est déjà verrouillé). Libérer une région non verrouillée renvoie ERROR_NOT_LOCKED, ignoré.
        ov = self._OVERLAPPED()
        if not self._unlock(handle, 0, 0xFFFFFFFF, 0xFFFFFFFF, self._ctypes.byref(ov)):
            err = self._ctypes.get_last_error()
            if err != self._ERROR_NOT_LOCKED:
                raise OSError(err, 'UnlockFileEx')

    def flock(self, f, op):
        handle = self._handle(f)
        if op & self.LOCK_UN:
            self._release(handle)
            return None
        self._release(handle)   # conversion partagé ↔ exclusif ou renouvellement : comme flock, non atomique
        flags = (self._LOCKFILE_EXCLUSIVE_LOCK if op & self.LOCK_EX else 0) | (self._LOCKFILE_FAIL_IMMEDIATELY if op & self.LOCK_NB else 0)
        ov = self._OVERLAPPED()
        if not self._lock(handle, flags, 0, 0xFFFFFFFF, 0xFFFFFFFF, self._ctypes.byref(ov)):
            err = self._ctypes.get_last_error()
            if err == self._ERROR_LOCK_VIOLATION:
                raise BlockingIOError(11, 'Resource temporarily unavailable')
            raise OSError(err, 'LockFileEx')
        return None


if WINDOWS:
    fcntl = _WinFlock()
else:   # pragma: no cover - Linux
    import fcntl  # noqa: F401  (réexporté)


def fchmod(fd, mode):
    if not WINDOWS:
        os.fchmod(fd, mode)


def chmod(path, mode):
    """Sous Windows, ``os.chmod`` ne gère que la lecture seule : on ne retire jamais l'écriture d'un fichier du profil."""
    if not WINDOWS:
        os.chmod(path, mode)


def fchown(fd, uid, gid):
    if not WINDOWS and hasattr(os, 'fchown'):
        os.fchown(fd, uid, gid)


def chown(path, uid, gid):
    if not WINDOWS and hasattr(os, 'chown'):
        os.chown(path, uid, gid)


def proteger(path, dossier=False):
    """5.6.123 (cahier, limite de sécurité Windows) : réserve un fichier ou un dossier de secrets au compte qui exécute AxiorHub.
    Linux et macOS : 0o700 (dossier) ou 0o600 (fichier). Windows : liste de contrôle d'accès PROTÉGÉE (sans héritage du dossier parent) qui
    n'autorise que ce compte, le système et les administrateurs ; un dossier transmet ces seules entrées à ce qu'il contient.
    Rend True si la protection est posée, False sinon (l'appelant décide : un secret n'est jamais écrit sans elle)."""
    if not WINDOWS:
        os.chmod(path, 0o700 if dossier else 0o600)
        return True
    import ctypes
    from ctypes import wintypes
    from .diagnostic5634 import windows_user_sid
    moi = windows_user_sid()
    if not moi or not re.fullmatch(r'S-1-[0-9-]+', moi):
        return False
    h = 'OICI' if dossier else ''
    sddl = 'D:P(A;{0};FA;;;SY)(A;{0};FA;;;BA)(A;{0};FA;;;{1})'.format(h, moi)
    advapi = ctypes.WinDLL('advapi32', use_last_error=True)
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    conv = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    conv.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    conv.restype = wintypes.BOOL
    lire = advapi.GetSecurityDescriptorDacl
    lire.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL), ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(wintypes.BOOL)]
    lire.restype = wintypes.BOOL
    poser = advapi.SetNamedSecurityInfoW
    poser.argtypes = [wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
    poser.restype = wintypes.DWORD
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    sd = ctypes.c_void_p()
    if not conv(sddl, 1, ctypes.byref(sd), None):
        return False
    try:
        present, defaut, dacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not lire(sd, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaut)) or not present:
            return False
        # SE_FILE_OBJECT = 1 ; DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION
        return poser(str(path), 1, 0x00000004 | 0x80000000, None, None, dacl, None) == 0
    finally:
        kernel.LocalFree(sd)


def too_open(st_mode, mask):
    """5.6.25 : droits trop larges ? Sous Windows, les bits POSIX rendus par stat ne reflètent pas les ACL (toujours 0o666) ;
    la protection vient du profil de l'utilisateur (%LOCALAPPDATA%, privé par défaut). Sous Linux, contrôle inchangé."""
    return False if WINDOWS else bool(st_mode & mask)


def geteuid():
    """Identifiant effectif ; sous Windows, jamais « root » (0)."""
    return os.geteuid() if hasattr(os, 'geteuid') else 1000


KNOWN = {
    'libreoffice': [r'{ProgramFiles}\LibreOffice\program\soffice.exe', r'{ProgramFiles(x86)}\LibreOffice\program\soffice.exe', '/usr/bin/libreoffice', '/usr/bin/soffice'],
    'tesseract': [r'{ProgramFiles}\Tesseract-OCR\tesseract.exe', r'{LOCALAPPDATA}\Programs\Tesseract-OCR\tesseract.exe', '/usr/bin/tesseract'],
    'pdftoppm': [r'{ProgramFiles}\poppler\Library\bin\pdftoppm.exe', r'{LOCALAPPDATA}\Programs\poppler\Library\bin\pdftoppm.exe', '/usr/bin/pdftoppm'],
    'pdfinfo': [r'{ProgramFiles}\poppler\Library\bin\pdfinfo.exe', r'{LOCALAPPDATA}\Programs\poppler\Library\bin\pdfinfo.exe', '/usr/bin/pdfinfo'],
    'espeak-ng': [r'{ProgramFiles}\eSpeak NG\espeak-ng.exe', r'{ProgramFiles(x86)}\eSpeak NG\espeak-ng.exe', '/usr/bin/espeak-ng'],
}
ALIASES = {'libreoffice': ('libreoffice', 'soffice'), 'soffice': ('soffice', 'libreoffice')}


def which(name):
    """Chemin d'un programme externe : ``PATH`` d'abord, puis dossiers d'installation habituels (Windows ou Linux) ; ``None`` sinon.
    5.6.30 : sous Windows, LibreOffice est lancé par ``soffice.com`` (variante console qui attend la fin de la conversion) ;
    ``soffice.exe`` rend la main avant d'avoir écrit le fichier.
    5.6.119 (lot 0, 0.8) : ``AXIORHUB_SANS_OUTILS=libreoffice,pandoc,…`` simule l'absence de ces outils pendant les essais (machine de
    GitHub reproduite sur le poste sans masquer ``Program Files``, qui cachait aussi Edge et Chrome). Honoré SEULEMENT avec
    ``AXIORHUB_ESSAIS=1`` : jamais en production."""
    if _sans_outil(name):
        return None
    if WINDOWS and name in ('tesseract', 'pdftoppm', 'pdftotext', 'pdfinfo'):   # 5.6.106 (lot W) : Tesseract et Poppler embarqués d'abord
        from .outils_ocr56106 import embarque
        found = embarque(name)
        if found:
            return found
    found = _which(name)
    if found and WINDOWS and name in ('libreoffice', 'soffice') and found.lower().endswith('soffice.exe'):
        console = found[:-len('soffice.exe')] + 'soffice.com'
        if Path(console).is_file():
            return console
    return found


def _sans_outil(name):
    """5.6.119 (lot 0) : outil déclaré absent par ``AXIORHUB_SANS_OUTILS`` (essais seulement, voir ``which``)."""
    if os.environ.get('AXIORHUB_ESSAIS') != '1':
        return False
    absents = {x.strip().lower() for x in os.environ.get('AXIORHUB_SANS_OUTILS', '').split(',') if x.strip()}
    if not absents:
        return False
    nom = str(name).lower()
    groupe = {'soffice': 'libreoffice'}.get(nom, nom)
    return nom in absents or groupe in absents


def _which(name):
    for candidate in ALIASES.get(name, (name,)):
        found = shutil.which(candidate)
        if found:
            return found
    if sys.platform == 'darwin':   # 5.6.117 (lot M) : Homebrew et paquets .app de macOS
        from .macos56117 import trouver_outil
        return trouver_outil(name, which=lambda _n: None)
    key = 'libreoffice' if name in ('libreoffice', 'soffice') else name
    for pattern in KNOWN.get(key, ()):
        try:
            path = pattern.format(**{k: os.environ.get(k, '') for k in ('ProgramFiles', 'ProgramFiles(x86)', 'LOCALAPPDATA')})
        except (KeyError, IndexError):
            continue
        if path and not path.startswith('\\') and Path(path).is_file():
            return path
    return None


def tool_env(**extra):
    """Environnement minimal des outils externes : Linux strict (PATH système), Windows avec les variables indispensables au système."""
    if WINDOWS:
        keep = ('SystemRoot', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'PATH', 'PATHEXT', 'COMSPEC', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA',
                'ProgramFiles', 'ProgramFiles(x86)', 'ProgramData', 'NUMBER_OF_PROCESSORS', 'PROCESSOR_ARCHITECTURE')
        env = {k: os.environ[k] for k in keep if k in os.environ}
        try:   # 5.6.106 (lot W) : données de Tesseract embarquées ou du cabinet (langues ajoutées)
            from .outils_ocr56106 import env_tesseract
            env.update(env_tesseract())
        except Exception:   # noqa: BLE001 — sans ces données, Tesseract installé à part garde son propre dossier
            pass
    elif sys.platform == 'darwin':   # 5.6.117 (lot M) : outils de Homebrew (et leurs propres programmes) atteignables
        from .macos56117 import PATH_OUTILS
        env = {'PATH': PATH_OUTILS, 'LANG': 'en_US.UTF-8', 'HOME': os.environ.get('HOME', '')}
    else:
        env = {'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}
    env.update({k: str(v) for k, v in extra.items()})
    return env


def read_output(path, tries=10, pause=0.3):
    """Lit un fichier produit par un outil externe ; sous Windows, LibreOffice le garde parfois ouvert un instant après sa sortie."""
    import time
    for attempt in range(tries):
        try:
            return Path(path).read_bytes()
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(pause)


def run_tool(args, timeout, limits=None, **kwargs):
    """``subprocess.run`` d'un outil externe : limites de ressources sous Linux seulement, aucune fenêtre console sous Windows."""
    if WINDOWS:
        kwargs.setdefault('creationflags', getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    elif limits is not None:
        kwargs['preexec_fn'] = limits
    return subprocess.run(args, timeout=timeout, check=False, **kwargs)


@contextmanager
def dll_systeme():
    """5.6.124 (import des modèles Word) : sous Windows, le programme empaqueté (PyInstaller) peut avoir fixé un dossier de DLL
    (``SetDllDirectoryW``) dont héritent les programmes lancés ; LibreOffice y chargeait alors les DLL d'AxiorHub au lieu des siennes et
    échouait. Le temps de lancer l'outil, l'ordre de recherche du système est rétabli, puis le réglage d'avant est remis."""
    if not (WINDOWS and frozen()):
        yield
        return
    import ctypes
    with _VERROU_DLL:
        k = ctypes.windll.kernel32
        tampon = ctypes.create_unicode_buffer(32768)
        n = k.GetDllDirectoryW(len(tampon), tampon)
        avant = tampon.value if n else None
        k.SetDllDirectoryW(None)
        try:
            yield
        finally:
            k.SetDllDirectoryW(avant)


def frozen():
    """Vrai dans l'application Windows empaquetée (PyInstaller)."""
    return bool(getattr(sys, 'frozen', False))


def pid_alive(pid):
    """Vrai si le processus existe encore. Sous Windows, ``os.kill(pid, 0)`` TERMINERAIT le processus : on interroge son code de sortie."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if not WINDOWS:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            return False
        return True
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL('kernel32', use_last_error=True)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    handle = k.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.get_last_error() == 5      # accès refusé : le processus existe
    try:
        code = wintypes.DWORD()
        if not k.GetExitCodeProcess(handle, ctypes.byref(code)):
            return False
        return code.value == 259                  # STILL_ACTIVE
    finally:
        k.CloseHandle(handle)


def kill_tree(pid):
    """Arrête un processus et tous ses descendants (Windows : taskkill /T /F ; Linux : groupe de processus)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if WINDOWS:
        done = subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=False)
        return done.returncode == 0
    import signal
    try:
        os.killpg(pid, signal.SIGKILL)
        return True
    except OSError:
        return False

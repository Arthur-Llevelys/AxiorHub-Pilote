"""5.6.30 : la fenêtre AxiorHub (ouverte par Microsoft Edge en mode application) porte sa propre identité dans la barre des tâches.

Sans cela, Windows range la fenêtre sous Edge et affiche l'icône d'Edge. Dès que la fenêtre apparaît, on lui attribue :
- un identifiant d'application propre (System.AppUserModel.ID = « AxiorHub.Pilote ») : groupe séparé dans la barre des tâches ;
- l'icône, le nom et la commande de relance d'AxiorHub Pilote (épingler la fenêtre épingle AxiorHub, pas Edge) ;
- l'icône AxiorHub dans la barre de titre et le bouton de la barre des tâches (WM_SETICON).
Tout passe par l'API du shell Windows (ctypes) ; en cas d'échec, la fenêtre reste simplement celle d'Edge.

5.6.114 (B2) : l'icône disparaissait de la barre des tâches.
- Edge remplace l'icône de la fenêtre à chaque changement de page (icône de la page, ou icône générique si la page n'en déclare pas :
  essai réel, Edge --app, profil temporaire). L'icône n'était posée qu'une fois : elle est désormais vérifiée à chaque tour de
  surveillance (WM_GETICON) et reposée dès qu'Edge l'a changée ; l'identifiant d'application est revérifié de même.
- La commande et l'icône de relance (reprises par Windows dans le raccourci épinglé) visaient ``app-<version>/AxiorHub Pilote.exe`` :
  après une mise à jour, ce dossier est retiré et l'épingle perdait son icône. L'icône de relance vise maintenant un fichier stable,
  ``AxiorHub Pilote.ico`` à la racine du programme (hors des dossiers de version), et l'installateur remet à jour à chaque mise à jour
  les raccourcis épinglés qui visent un ancien dossier de version (``rafraichir_epingles`` dans ``deploiement``).
"""
import ctypes
import os
from pathlib import Path
import shutil
import struct
import sys
import threading
import time
import uuid

APP_ID = 'AxiorHub.Pilote'
APP_NAME = 'AxiorHub Pilote'
VT_LPWSTR = 31
WM_SETICON = 0x0080
WM_GETICON = 0x007F
SMTO_ABORTIFHUNG = 0x0002
ICONE_STABLE = 'AxiorHub Pilote.ico'   # 5.6.114 (B2) : à la racine du programme, hors des dossiers app-<version>
PNG_SIGNATURE = bytes((0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A))
ICONE_LIVREE = 'axiorhub.ico'          # à côté des exécutables (construction Windows)
IID_PROPERTY_STORE = '886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99'
FMTID_APPUSERMODEL = '9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3'   # PKEY_AppUserModel_* (2 commande, 3 icône, 4 nom, 5 identifiant)
CLSID_SHELL_LINK = '00021401-0000-0000-C000-000000000046'
IID_SHELL_LINK_W = '000214F9-0000-0000-C000-000000000046'
IID_PERSIST_FILE = '0000010B-0000-0000-C000-000000000046'


def _structs():
    from ctypes import wintypes

    class GUID(ctypes.Structure):
        _fields_ = [('Data1', ctypes.c_ulong), ('Data2', ctypes.c_ushort), ('Data3', ctypes.c_ushort), ('Data4', ctypes.c_ubyte * 8)]

    class PROPERTYKEY(ctypes.Structure):
        _fields_ = [('fmtid', GUID), ('pid', ctypes.c_ulong)]

    class PROPVARIANT(ctypes.Structure):
        _fields_ = [('vt', ctypes.c_ushort), ('r1', ctypes.c_ushort), ('r2', ctypes.c_ushort), ('r3', ctypes.c_ushort),
                    ('value', ctypes.c_void_p), ('pad', ctypes.c_void_p)]
    return wintypes, GUID, PROPERTYKEY, PROPVARIANT


def _guid(GUID, text):
    u = uuid.UUID(text)
    g = GUID()
    g.Data1, g.Data2, g.Data3 = u.time_low, u.time_mid, u.time_hi_version
    for i, b in enumerate(u.bytes[8:]):
        g.Data4[i] = b
    return g


def _methode(obj, index, *argtypes):
    """Méthode ``index`` de la table virtuelle d'un objet COM (appel direct, sans bibliothèque COM)."""
    vtable = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *argtypes)(vtable[index])


def _lire_texte(store, PROPERTYKEY, PROPVARIANT, GUID, pid):
    """Valeur texte d'une propriété PKEY_AppUserModel_* d'un magasin de propriétés ('' si absente)."""
    var = PROPVARIANT()
    key = PROPERTYKEY(_guid(GUID, FMTID_APPUSERMODEL), pid)
    if _methode(store, 5, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(store, ctypes.byref(key), ctypes.byref(var)) < 0:   # S_FALSE (1) : valeur lue quand même
        return ''
    try:
        return ctypes.wstring_at(var.value) if var.vt == VT_LPWSTR and var.value else ''
    finally:
        ctypes.windll.ole32.PropVariantClear(ctypes.byref(var))


def window_app_id(hwnd):
    """5.6.114 (B2) : identifiant d'application actuellement porté par une fenêtre ('' si aucun ou illisible)."""
    wintypes, GUID, PROPERTYKEY, PROPVARIANT = _structs()
    store = ctypes.c_void_p()
    iid = _guid(GUID, IID_PROPERTY_STORE)
    if ctypes.windll.shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid), ctypes.byref(store)) != 0 or not store:
        return ''
    try:
        return _lire_texte(store, PROPERTYKEY, PROPVARIANT, GUID, 5)
    finally:
        _methode(store, 2)(store)


def stable_icon(exe):
    """5.6.114 (B2) : icône qui survit aux mises à jour. Programme installé (``…/AxiorHub Pilote/app-<version>/AxiorHub Pilote.exe``) :
    ``…/AxiorHub Pilote/AxiorHub Pilote.ico``, recopiée depuis l'icône livrée si elle manque. Sinon (essais, source) : ``None``."""
    exe = Path(exe)
    if not exe.parent.name.startswith('app-'):
        return None
    target = exe.parent.parent / ICONE_STABLE
    if not target.is_file():
        source = exe.parent / ICONE_LIVREE
        try:
            if source.is_file():
                shutil.copyfile(source, target)
        except OSError:
            return None
    return target if target.is_file() else None


def ico_from_pngs(pngs):
    """Fichier .ico (format Windows Vista et suivants) qui contient tels quels des PNG carrés de 256 pixels au plus (secours, sans Pillow)."""
    pngs = [p for p in pngs if p[:8] == PNG_SIGNATURE]
    out, offset = [struct.pack('<HHH', 0, 1, len(pngs))], 6 + 16 * len(pngs)
    for data in pngs:
        w, h = struct.unpack('>II', data[16:24])
        if w > 256 or h > 256:
            raise ValueError('icone_trop_grande')
        out.append(struct.pack('<BBBBHHII', w % 256, h % 256, 0, 0, 1, 32, len(data), offset))
        offset += len(data)
    return b''.join(out + pngs)


def set_identity(hwnd, exe, app_id=APP_ID, name=APP_NAME, icon=None):
    """Attribue l'identifiant d'application, l'icône, le nom et la commande de relance à une fenêtre (même d'un autre processus).
    5.6.114 (B2) : ``icon`` — fichier d'icône stable (raccourci épinglé) ; à défaut, l'icône intégrée de ``exe``."""
    wintypes, GUID, PROPERTYKEY, PROPVARIANT = _structs()
    shell32 = ctypes.windll.shell32
    store = ctypes.c_void_p()
    iid = _guid(GUID, '886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99')   # IID_IPropertyStore
    if shell32.SHGetPropertyStoreForWindow(wintypes.HWND(hwnd), ctypes.byref(iid), ctypes.byref(store)) != 0 or not store:
        return False
    vtable = ctypes.cast(store, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    set_value = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(vtable[6])
    commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtable[7])
    release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
    fmtid = _guid(GUID, '9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3')   # PKEY_AppUserModel_*
    keep = []
    ok = True
    try:
        # Les propriétés de relance d'abord, l'identifiant en dernier (ordre recommandé par Windows).
        for pid, text in ((2, '"%s"' % exe), (3, '%s,0' % (icon or exe)), (4, name), (5, app_id)):
            buf = ctypes.create_unicode_buffer(text)
            keep.append(buf)
            var = PROPVARIANT()
            var.vt = VT_LPWSTR
            var.value = ctypes.cast(buf, ctypes.c_void_p)
            key = PROPERTYKEY(fmtid, pid)
            ok = set_value(store, ctypes.byref(key), ctypes.byref(var)) == 0 and ok
        ok = commit(store) == 0 and ok
    finally:
        release(store)
    return ok


def _icons(exe):
    large, small = ctypes.c_void_p(), ctypes.c_void_p()
    if ctypes.windll.shell32.ExtractIconExW(exe, 0, ctypes.byref(large), ctypes.byref(small), 1) and large:
        return large.value, small.value or large.value
    return None, None


# ------------------------------------------------------------------------------------------------ raccourcis (.lnk) — 5.6.114 (B2)
def _com():
    """Initialise COM pour ce fil ; vrai s'il faudra appeler CoUninitialize (déjà initialisé autrement : rien à défaire)."""
    return ctypes.windll.ole32.CoInitializeEx(None, 2) in (0, 1)   # COINIT_APARTMENTTHREADED ; S_OK ou S_FALSE


def _open_shortcut(link, mode):
    """Charge un raccourci : (IShellLinkW, IPersistFile), à libérer par l'appelant. ``mode`` : 0 lecture, 2 lecture et écriture."""
    _, GUID, _, _ = _structs()
    lien, fichier = ctypes.c_void_p(), ctypes.c_void_p()
    clsid, iid, iid_pf = _guid(GUID, CLSID_SHELL_LINK), _guid(GUID, IID_SHELL_LINK_W), _guid(GUID, IID_PERSIST_FILE)
    if ctypes.windll.ole32.CoCreateInstance(ctypes.byref(clsid), None, 1, ctypes.byref(iid), ctypes.byref(lien)) != 0 or not lien:
        raise OSError('raccourci_illisible')
    if _methode(lien, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(lien, ctypes.byref(iid_pf), ctypes.byref(fichier)) != 0:
        _methode(lien, 2)(lien)
        raise OSError('raccourci_illisible')
    if _methode(fichier, 5, ctypes.c_wchar_p, ctypes.c_ulong)(fichier, str(link), mode) != 0:
        _methode(fichier, 2)(fichier)
        _methode(lien, 2)(lien)
        raise OSError('raccourci_illisible')
    return lien, fichier


def _store_of(lien):
    _, GUID, _, _ = _structs()
    store, iid = ctypes.c_void_p(), _guid(GUID, IID_PROPERTY_STORE)
    if _methode(lien, 0, ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p))(lien, ctypes.byref(iid), ctypes.byref(store)) != 0:
        return None
    return store or None


def shortcut_info(link):
    """Cible (telle qu'enregistrée, même absente), arguments, dossier de travail, icône et identifiant d'application d'un raccourci."""
    _, GUID, PROPERTYKEY, PROPVARIANT = _structs()
    undo = _com()
    try:
        lien, fichier = _open_shortcut(link, 0)
        try:
            out = {}
            buf = ctypes.create_unicode_buffer(1024)
            _methode(lien, 3, ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_ulong)(lien, buf, 1024, None, 4)   # SLGP_RAWPATH
            out['target'] = buf.value
            buf = ctypes.create_unicode_buffer(1024)
            _methode(lien, 10, ctypes.c_wchar_p, ctypes.c_int)(lien, buf, 1024)
            out['arguments'] = buf.value
            buf = ctypes.create_unicode_buffer(1024)
            _methode(lien, 8, ctypes.c_wchar_p, ctypes.c_int)(lien, buf, 1024)
            out['workdir'] = buf.value
            buf, index = ctypes.create_unicode_buffer(1024), ctypes.c_int()
            _methode(lien, 16, ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int))(lien, buf, 1024, ctypes.byref(index))
            out['icon'], out['icon_index'] = buf.value, index.value
            store = _store_of(lien)
            out['app_id'] = ''
            if store:
                try:
                    out['app_id'] = _lire_texte(store, PROPERTYKEY, PROPVARIANT, GUID, 5)
                finally:
                    _methode(store, 2)(store)
            return out
        finally:
            _methode(fichier, 2)(fichier)
            _methode(lien, 2)(lien)
    finally:
        if undo:
            ctypes.windll.ole32.CoUninitialize()


def update_shortcut(link, target=None, workdir=None, icon=None, app_id=None):
    """Met à jour un raccourci existant sur place (cible, dossier de travail, icône ``fichier,index`` ou chemin, identifiant
    d'application) ; les autres réglages (arguments, nom, emplacement de l'épingle) sont conservés. Vrai si tout est enregistré."""
    _, GUID, PROPERTYKEY, PROPVARIANT = _structs()
    undo = _com()
    try:
        lien, fichier = _open_shortcut(link, 2)
        try:
            ok = True
            if target is not None:
                ok = _methode(lien, 20, ctypes.c_wchar_p)(lien, str(target)) == 0 and ok
            if workdir is not None:
                ok = _methode(lien, 9, ctypes.c_wchar_p)(lien, str(workdir)) == 0 and ok
            if icon is not None:
                path, _, index = str(icon).rpartition(',') if str(icon).rpartition(',')[2].strip().lstrip('-').isdigit() else (str(icon), '', '0')
                ok = _methode(lien, 17, ctypes.c_wchar_p, ctypes.c_int)(lien, path, int(index)) == 0 and ok
            if app_id:
                store = _store_of(lien)
                if not store:
                    ok = False
                else:
                    try:
                        buf = ctypes.create_unicode_buffer(app_id)
                        var = PROPVARIANT()
                        var.vt = VT_LPWSTR
                        var.value = ctypes.cast(buf, ctypes.c_void_p)
                        key = PROPERTYKEY(_guid(GUID, FMTID_APPUSERMODEL), 5)
                        ok = _methode(store, 6, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT))(store, ctypes.byref(key), ctypes.byref(var)) == 0 and ok
                        ok = _methode(store, 7)(store) == 0 and ok
                    finally:
                        _methode(store, 2)(store)
            ok = _methode(fichier, 6, ctypes.c_wchar_p, ctypes.c_int)(fichier, None, 1) == 0 and ok
            return ok
        finally:
            _methode(fichier, 2)(fichier)
            _methode(lien, 2)(lien)
    finally:
        if undo:
            ctypes.windll.ole32.CoUninitialize()


def notify_shell():
    """Demande à l'Explorateur de relire les icônes (barre des tâches, menu Démarrer) après la mise à jour des raccourcis."""
    try:
        ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)   # SHCNE_ASSOCCHANGED, SHCNF_IDLIST
    except (OSError, AttributeError):
        pass


def _send(hwnd, message, wparam, lparam):
    """Message à une fenêtre d'un autre processus, sans attendre plus de 2 s une fenêtre bloquée ; None si sans réponse."""
    from ctypes import wintypes
    result = ctypes.c_size_t()
    fn = ctypes.windll.user32.SendMessageTimeoutW
    fn.argtypes = [wintypes.HWND, wintypes.UINT, ctypes.c_size_t, ctypes.c_ssize_t, wintypes.UINT, wintypes.UINT, ctypes.POINTER(ctypes.c_size_t)]
    fn.restype = ctypes.c_ssize_t
    if not fn(hwnd, message, wparam or 0, lparam or 0, SMTO_ABORTIFHUNG, 2000, ctypes.byref(result)):
        return None
    return result.value


def apply_icon(hwnd, big, small):
    """Pose l'icône AxiorHub (grande : barre des tâches et Alt+Tab ; petite : barre de titre)."""
    _send(hwnd, WM_SETICON, 1, big)
    _send(hwnd, WM_SETICON, 0, small or big)


def keep_identity(hwnd, exe, big, small, icon=None):
    """5.6.114 (B2) : Edge remplace l'icône de la fenêtre à chaque changement de page (icône de la page, ou générique) : on la repose
    si elle a changé, et l'identifiant d'application aussi. Retourne vrai si quelque chose a dû être reposé."""
    redone = False
    if big and _send(hwnd, WM_GETICON, 1, 0) != big:
        apply_icon(hwnd, big, small)
        redone = True
    if window_app_id(hwnd) != APP_ID:
        set_identity(hwnd, exe, icon=icon)
        redone = True
    return redone


def _process_tree(root):
    """PID du processus ``root`` et de tous ses descendants (Edge confie la fenêtre à un processus enfant puis rend la main)."""
    from ctypes import wintypes

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [('dwSize', wintypes.DWORD), ('cntUsage', wintypes.DWORD), ('th32ProcessID', wintypes.DWORD),
                    ('th32DefaultHeapID', ctypes.c_void_p), ('th32ModuleID', wintypes.DWORD), ('cntThreads', wintypes.DWORD),
                    ('th32ParentProcessID', wintypes.DWORD), ('pcPriClassBase', ctypes.c_long), ('dwFlags', wintypes.DWORD),
                    ('szExeFile', ctypes.c_wchar * 260)]
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = kernel32.CreateToolhelp32Snapshot(2, 0)
    if not snap or snap == wintypes.HANDLE(-1).value:
        return {root}
    parents = {}
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        ok = kernel32.Process32FirstW(snap, ctypes.byref(entry))
        while ok:
            parents.setdefault(entry.th32ParentProcessID, []).append(entry.th32ProcessID)
            ok = kernel32.Process32NextW(snap, ctypes.byref(entry))
    finally:
        kernel32.CloseHandle(snap)
    tree, todo = {root}, [root]
    while todo:
        for child in parents.get(todo.pop(), []):
            if child not in tree:
                tree.add(child)
                todo.append(child)
    return tree


def windows_of(pids):
    """Fenêtres visibles et titrées appartenant à l'un des processus ``pids``."""
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    pids = set(pids) if not isinstance(pids, int) else {pids}
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def each(hwnd, _):
        owner = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
        if owner.value in pids and user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd) > 0:
            found.append(hwnd)
        return True
    user32.EnumWindows(each, 0)
    return found


def brand(proc, exe=None, interval=1.0, first_wait=90, state=None):
    """Donne l'identité AxiorHub aux fenêtres ouvertes par le processus Edge ``proc`` et ses descendants (fil de fond).
    S'arrête quand plus aucun processus de l'arbre ne vit, ou si aucune fenêtre n'est apparue après ``first_wait`` secondes."""
    if os.name != 'nt':
        return None
    exe = exe or sys.executable
    icon = stable_icon(exe)   # 5.6.114 (B2) : icône de relance hors du dossier de version
    big, small = _icons(str(icon) if icon else exe)
    if not big:
        big, small = _icons(exe)
    done = set()
    started = time.time()
    state = state if state is not None else {}
    state.update(seen=False, closed=False, reposees=0, icone=big)
    last_seen = [started]

    def run():
        while True:
            try:
                tree = _process_tree(proc.pid)
                alive = [pid for pid in tree if pid != proc.pid] or ([proc.pid] if proc.poll() is None else [])
                if not alive and (done or time.time() - started > 10):
                    state['closed'] = bool(done)
                    return
                if not done and time.time() - started > first_wait:
                    return
                visible = windows_of(tree)
                if visible:
                    last_seen[0] = time.time()
                    state['seen'] = True
                elif done and time.time() - last_seen[0] > 3:   # fenêtre fermée : fin de la surveillance
                    state['closed'] = True
                    return
                for hwnd in visible:
                    if hwnd in done:
                        # 5.6.114 (B2) : Edge remet l'icône de la page à chaque navigation (générique pour une page sans icône)
                        if keep_identity(hwnd, exe, big, small, icon):
                            state['reposees'] += 1
                        continue
                    set_identity(hwnd, exe, icon=icon)
                    if big:
                        apply_icon(hwnd, big, small)
                    done.add(hwnd)
            except (OSError, AttributeError, ValueError):
                return
            time.sleep(interval)
    thread = threading.Thread(target=run, name='axiorhub-marque-fenetre', daemon=True)
    thread.start()
    return thread

"""5.6.124 (lot 2) : pilotage de l'ordinateur ACTIVÉ — réglage par personne, arrêt d'urgence de tout le cabinet, ouverture du panneau.

Le moteur existe depuis la 5.6.123 (``poste56123`` : une cible, un geste, une confirmation dans la fenêtre native ; ``panneau56123`` : la
fenêtre ; adaptateurs Windows UI Automation, Ubuntu AT-SPI, macOS Freefall). Ce lot le branche :

- **par personne** (désactivé par défaut) : « Autoriser l'assistant à piloter mon ordinateur » ; rien ne s'ouvre sans ce réglage ;
- **arrêt d'urgence global** : n'importe quelle personne du cabinet l'enclenche (bouton rouge, une fois) ; il ferme les panneaux ouverts et
  bloque toute nouvelle séance ; seul un administrateur le lève. Il est relu par chaque séance À CHAQUE geste (``poste56123.Session._ok``
  appelle ``actif()``), hors de la boucle du modèle : un modèle qui ne répond plus ne retarde pas l'arrêt. Dans le panneau : bouton
  ARRÊTER et touche Échap (aucun raccourci clavier global : décision de la 5.6.123) ;
- **ouverture** : seulement sur le poste (application Windows, Ubuntu ou macOS), jamais sur le serveur ; le panneau est une fenêtre native
  lancée par l'exécutable de service (``agent/pilotage_fenetre56124.py``), qui relit ces réglages dans la base du poste.

Essais réels à faire sur les trois systèmes (UIA, Word, mise à l'échelle ; Wayland/X11 et portail ; Freefall figé) : tant qu'ils ne sont
pas faits, la carte le dit.
"""
import json
import os
import signal
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from .common import Stop

CLE = 'pilotage124:'
ARRET = 'pilotage124:arret'
PIDS = 'pilotage124:panneaux'
ROOT = Path(__file__).resolve().parents[1]
SCRIPT = 'agent/pilotage_fenetre56124.py'

MESSAGES = {
    'pilotage124_desactive': 'Le pilotage de l’ordinateur est désactivé pour vous : activez-le d’abord (Paramètres › Assistant).',
    'pilotage124_arret_urgence': 'Arrêt d’urgence en cours pour tout le cabinet : un administrateur doit le lever avant toute nouvelle séance.',
    'pilotage124_poste_requis': 'Le pilotage de l’ordinateur fonctionne seulement dans l’application AxiorHub Pilote de ce poste.',
    'pilotage124_admin_requis': 'Seul un administrateur peut lever l’arrêt d’urgence.',
    'pilotage124_lancement': 'Le panneau de pilotage n’a pas pu s’ouvrir sur ce poste.',
}


def message(code):
    return MESSAGES.get(code, code)


def _maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def personnel(desk, owner):
    return desk.settings(CLE + str(owner), False) is True


def arret(desk):
    v = desk.settings(ARRET, None)
    return v if isinstance(v, dict) and v.get('actif') else None


def actif(desk, owner):
    """Relu à chaque geste par la séance : réglage de la personne ET aucun arrêt d'urgence."""
    try:
        return personnel(desk, owner) and arret(desk) is None
    except Exception:   # noqa: BLE001 — base illisible : prudence, rien ne bouge
        return False


def regler(desk, owner, on):
    desk.setting(CLE + str(owner), bool(on))
    desk.audit('pilotage124_reglage', {'par': str(owner)[:80], 'actif': bool(on)})
    if not on:
        fermer_panneaux(desk)
    return vue(desk, owner)


def arret_urgence(desk, acteur):
    desk.setting(ARRET, {'actif': True, 'par': str(acteur)[:80], 'a': _maintenant()})
    fermes = fermer_panneaux(desk)
    desk.audit('pilotage124_arret_urgence', {'par': str(acteur)[:80], 'panneaux_fermes': fermes})
    return {'ok': True, 'message': 'Arrêt d’urgence enclenché : pilotage coupé pour tout le cabinet (%d panneau(x) fermé(s)).' % fermes}


def lever_arret(desk, acteur, role):
    if role != 'administrateur':
        raise Stop('pilotage124_admin_requis')
    desk.setting(ARRET, {'actif': False, 'par': str(acteur)[:80], 'a': _maintenant()})
    desk.audit('pilotage124_arret_leve', {'par': str(acteur)[:80]})
    return {'ok': True, 'message': 'Arrêt d’urgence levé : chacun peut de nouveau ouvrir le pilotage, s’il l’a activé pour lui.'}


def _pids(desk):
    v = desk.settings(PIDS, [])
    return [int(x) for x in v if isinstance(x, int) or str(x).isdigit()] if isinstance(v, list) else []


def fermer_panneaux(desk):
    """Ferme les panneaux ouverts par ce poste (le panneau relit aussi l'arrêt à chaque geste et toutes les 500 ms)."""
    n = 0
    for pid in _pids(desk):
        try:
            if os.name == 'nt':
                subprocess.run(['taskkill', '/PID', str(pid), '/T', '/F'], capture_output=True, timeout=10,
                               creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            else:
                os.kill(pid, signal.SIGTERM)
            n += 1
        except (OSError, subprocess.SubprocessError):
            pass
    desk.setting(PIDS, [])
    return n


def systeme():
    if sys.platform.startswith('win'):
        return 'windows'
    if sys.platform == 'darwin':
        return 'macos'
    return 'linux'


def vue(desk, owner):
    a = arret(desk)
    return {'actif': personnel(desk, owner), 'arret': bool(a), 'arret_par': (a or {}).get('a', ''), 'systeme': systeme(),
            'essais': 'Essais réels à faire sur Windows, Ubuntu et macOS avant un usage courant.'}


def _python_service():
    if getattr(sys, 'frozen', False):
        for nom in ('axiorhub-service.exe', 'axiorhub-service'):
            console = Path(sys.executable).with_name(nom)
            if console.is_file():
                return str(console)
    return sys.executable


def _config_poste(desk):
    """Fichier de configuration du poste (<données>/config.json, à côté du dossier d'état)."""
    p = Path(str(desk.c.get('state_dir') or '')).parent / 'config.json'
    return str(p) if p.is_file() else ''


def ouvrir(desk, owner, role, local):
    """Lance le panneau natif (processus à part) pour cette personne, sur ce poste seulement."""
    if not local:
        raise Stop('pilotage124_poste_requis')
    if arret(desk) is not None:
        raise Stop('pilotage124_arret_urgence')
    if not personnel(desk, owner):
        raise Stop('pilotage124_desactive')
    if not _config_poste(desk):
        raise Stop('pilotage124_poste_requis')
    env = dict(os.environ, AXIORHUB_PILOTAGE_PERSONNE=str(owner), AXIORHUB_PILOTAGE_CONFIG=_config_poste(desk))
    try:
        p = subprocess.Popen([_python_service(), str(ROOT / SCRIPT)], cwd=str(ROOT), env=env, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except OSError:
        raise Stop('pilotage124_lancement') from None
    desk.setting(PIDS, (_pids(desk) + [p.pid])[-5:])
    desk.audit('pilotage124_ouverture', {'par': str(owner)[:80], 'systeme': systeme()})
    return {'ok': True, 'message': 'Panneau de pilotage ouvert sur ce poste : une cible, un geste, une confirmation. Échap ou ARRÊTER à tout moment.'}


# ================================================================================================ désignation de la cible (Windows)
NAVIGATION_NOMS = {'suivant': 'suivant', 'page suivante': 'suivant', 'precedent': 'precedent', 'page precedente': 'precedent',
                   'agrandir': 'agrandir', 'reduire': 'reduire'}


def cibles_windows(max_elements=400):
    """Contrôles utilisables de la fenêtre au premier plan : boutons de navigation (nom reconnu) et champs de saisie (brouillon), jamais
    un champ de mot de passe. ``[(libellé, Cible)]``. Exige pywinauto (installé avec l'application Windows)."""
    from .common import fold
    from .poste56123 import Cible
    try:
        from pywinauto import Desktop
        import ctypes
    except ImportError:
        raise Stop('poste_accessibilite_absente') from None
    hwnd = ctypes.windll.user32.GetForegroundWindow()
    fen = Desktop(backend='uia').window(handle=hwnd).wrapper_object()
    titre = fen.window_text()[:80]
    out = []
    for x in fen.descendants()[:max_elements]:
        info = x.element_info
        ident = info.automation_id or ''
        if not ident or not x.is_visible() or not x.is_enabled():
            continue
        if info.control_type == 'Button':
            role = NAVIGATION_NOMS.get(fold(x.window_text()).strip())
            if role:
                out.append(('Bouton « %s » — %s' % (x.window_text()[:40], titre), Cible(str(fen.process_id()), str(hwnd), ident, role)))
        elif info.control_type == 'Edit' and not info.element.CurrentIsPassword and not x.get_value():
            out.append(('Champ vide « %s » — %s' % ((x.window_text() or ident)[:40], titre), Cible(str(fen.process_id()), str(hwnd), ident, 'brouillon')))
    return out


def capacites(role):
    return {role, 'lire'} if role != 'brouillon' else {'brouillon', 'lire'}

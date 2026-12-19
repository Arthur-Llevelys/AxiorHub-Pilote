"""5.6.126 (lot DP) : « Vérifier ce poste » — diagnostic d'ensemble de l'ordinateur, au premier lancement et à la demande.

Points vérifiés, chacun dit en clair avec ce qu'il faut faire :
- **système** : Windows 10 ou 11 (11 recommandé), macOS 13 ou plus, Ubuntu 22.04 ou 24.04 ;
- **chemins longs** (Windows) : réglage « LongPathsEnabled » et longueur du dossier d'installation (AxiorHub sait copier au-delà de 260
  caractères depuis la 5.6.125, mais d'autres programmes — antivirus, sauvegarde — peuvent buter) ;
- **espace disque** du dossier des données ;
- **droits d'écriture** dans le dossier des données (fichier d'essai écrit, relu puis effacé : la seule écriture faite ici) ;
- **ports** : celui de l'interface d'AxiorHub et celui d'Ollama, occupés par un autre programme ou libres ;
- **modèle local** : Ollama joignable, au moins un modèle, mémoire de l'ordinateur suffisante pour le plus petit modèle installé ;
- **serveur du cabinet** (Nextcloud, s'il est réglé) : connexion TCP seulement (aucune donnée envoyée) ;
- **antivirus** : Windows Defender actif (simple information : si AxiorHub est lent, ajouter le dossier des données aux exclusions).
Le **rapport copiable** (``rapport``) ne contient ni donnée de client, ni secret, ni nom du compte : les chemins sont réduits au dossier de
l'utilisateur (« ~ ») et l'adresse du serveur du cabinet à son seul état.

Chaque mesure passe par une **sonde** remplaçable (``SONDES``) : les essais simulent des postes (disque plein, port pris, chemins longs
désactivés, modèle absent) sans toucher à l'ordinateur réel.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import socket
import sys
import urllib.request

from .common import Stop

ETATS = {'ok': 'Bon', 'attention': 'À surveiller', 'probleme': 'À corriger', 'info': 'Information'}
VU = 'diagnostic_poste56126:premier_lancement'
GO = 1024 ** 3
DISQUE_MIN_GO, DISQUE_CONFORT_GO = 5, 15
CHEMIN_RISQUE = 140          # longueur du dossier d'installation au-delà de laquelle les chemins longs comptent
PORT_OLLAMA = 11434


# ------------------------------------------------------------------------------------------------ sondes (remplaçables en test)
def _systeme():
    s = sys.platform
    if s.startswith('win'):
        v = sys.getwindowsversion()
        return {'famille': 'windows', 'version': '%d.%d' % (v.major, v.minor), 'build': v.build, 'libelle': 'Windows %s (build %d)' % (
            '11' if v.build >= 22000 else '10', v.build)}
    if s == 'darwin':
        return {'famille': 'macos', 'version': platform.mac_ver()[0], 'build': 0, 'libelle': 'macOS %s' % platform.mac_ver()[0]}
    libelle, version = 'Linux', ''
    try:
        lignes = dict(l.split('=', 1) for l in Path('/etc/os-release').read_text(encoding='utf-8').splitlines() if '=' in l)
        libelle, version = lignes.get('PRETTY_NAME', 'Linux').strip('"'), lignes.get('VERSION_ID', '').strip('"')
    except OSError:
        pass
    return {'famille': 'linux', 'version': version, 'build': 0, 'libelle': libelle}


def _chemins_longs():
    if not sys.platform.startswith('win'):
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r'SYSTEM\CurrentControlSet\Control\FileSystem') as cle:
            return bool(winreg.QueryValueEx(cle, 'LongPathsEnabled')[0])
    except OSError:
        return False


def _disque(chemin):
    u = shutil.disk_usage(chemin)
    return {'libre': u.free, 'total': u.total}


def _ecriture(chemin):
    essai = Path(chemin) / ('.essai-ecriture-%d' % os.getpid())
    try:
        essai.write_bytes(b'axiorhub')
        ok = essai.read_bytes() == b'axiorhub'
        essai.unlink()
        return {'ok': ok, 'erreur': '' if ok else 'relecture différente'}
    except OSError as ex:
        try:
            if essai.exists():
                essai.unlink()
        except OSError:
            pass
        return {'ok': False, 'erreur': type(ex).__name__}


def _port(port, hote='127.0.0.1'):
    """'libre', 'ecoute' (un programme répond)."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.settimeout(0.5)
    try:
        return 'ecoute' if s.connect_ex((hote, int(port))) == 0 else 'libre'
    finally:
        s.close()


def _ollama(url):
    """{'joignable', 'modeles': [{'nom', 'taille'}]} (lecture seule, ``/api/tags``)."""
    try:
        with urllib.request.urlopen(url.rstrip('/') + '/api/tags', timeout=3) as r:
            data = json.loads(r.read().decode('utf-8'))
        return {'joignable': True, 'modeles': [{'nom': str(m.get('name') or ''), 'taille': int(m.get('size') or 0)} for m in data.get('models') or []]}
    except Exception:   # noqa: BLE001
        return {'joignable': False, 'modeles': []}


def _memoire():
    try:
        if sys.platform.startswith('win'):
            import ctypes

            class Etat(ctypes.Structure):
                _fields_ = [('dwLength', ctypes.c_ulong), ('dwMemoryLoad', ctypes.c_ulong), ('ullTotalPhys', ctypes.c_ulonglong),
                            ('ullAvailPhys', ctypes.c_ulonglong), ('ullTotalPageFile', ctypes.c_ulonglong), ('ullAvailPageFile', ctypes.c_ulonglong),
                            ('ullTotalVirtual', ctypes.c_ulonglong), ('ullAvailVirtual', ctypes.c_ulonglong), ('sullAvailExtendedVirtual', ctypes.c_ulonglong)]
            e = Etat()
            e.dwLength = ctypes.sizeof(Etat)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
            return int(e.ullTotalPhys)
        if sys.platform == 'darwin':
            import subprocess
            return int(subprocess.run(['sysctl', '-n', 'hw.memsize'], capture_output=True, text=True, timeout=5).stdout.strip())
        for l in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
            if l.startswith('MemTotal:'):
                return int(l.split()[1]) * 1024
    except Exception:   # noqa: BLE001
        return 0
    return 0


def _tcp(hote, port):
    try:
        with socket.create_connection((hote, int(port)), timeout=4):
            return True
    except OSError:
        return False


_DEFENDER = {}


def _defender():
    """État de la protection en temps réel, gardé 10 minutes (la lecture par PowerShell prend quelques secondes)."""
    import time
    if _DEFENDER and time.monotonic() - _DEFENDER['quand'] < 600:
        return _DEFENDER['valeur']
    valeur = _defender_lire()
    _DEFENDER.update(quand=time.monotonic(), valeur=valeur)
    return valeur


def _defender_lire():
    if not sys.platform.startswith('win'):
        return None
    try:
        import subprocess
        r = subprocess.run(['powershell', '-NoProfile', '-Command', '(Get-MpComputerStatus).RealTimeProtectionEnabled'], capture_output=True, text=True,
                           timeout=15, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        return r.stdout.strip().lower() == 'true'
    except Exception:   # noqa: BLE001
        return None


SONDES = {'systeme': _systeme, 'chemins_longs': _chemins_longs, 'disque': _disque, 'ecriture': _ecriture, 'port': _port, 'ollama': _ollama,
          'memoire': _memoire, 'tcp': _tcp, 'defender': _defender}


# ------------------------------------------------------------------------------------------------ points
def _point(cle, etat, titre, constat, a_faire=''):
    return {'cle': cle, 'etat': etat, 'etat_libelle': ETATS[etat], 'titre': titre, 'constat': constat, 'a_faire': a_faire}


def _go(octets):
    return '%.1f Go' % (octets / GO)


def _court(chemin):
    """Chemin sans le nom du compte : le dossier de l'utilisateur devient « ~ »."""
    texte = str(chemin)
    maison = str(Path.home())
    return '~' + texte[len(maison):] if maison and texte.lower().startswith(maison.lower()) else texte


def _systeme_point(s):
    f, v = s['famille'], s['version']
    if f == 'windows':
        if s['build'] >= 22000:
            return _point('systeme', 'ok', 'Système', s['libelle'] + ' : pris en charge.')
        return _point('systeme', 'attention', 'Système', s['libelle'] + ' : fonctionne, mais Windows 11 est recommandé.',
                      'Prévoyez la mise à niveau vers Windows 11 (Windows 10 n’a plus de mises à jour de sécurité gratuites).')
    if f == 'macos':
        try:
            majeur = int(v.split('.')[0])
        except ValueError:
            majeur = 0
        return (_point('systeme', 'ok', 'Système', s['libelle'] + ' : pris en charge.') if majeur >= 13 else
                _point('systeme', 'probleme', 'Système', s['libelle'] + ' : version trop ancienne.', 'Mettez le Mac à jour (macOS 13 Ventura ou plus récent).'))
    if v in ('22.04', '24.04'):
        return _point('systeme', 'ok', 'Système', s['libelle'] + ' : pris en charge.')
    return _point('systeme', 'attention', 'Système', s['libelle'] + ' : non testé.', 'Ubuntu 22.04 ou 24.04 est recommandé.')


def diagnostiquer(desk, cfg=None, sondes=None, racine_installation=None, port_web=None):
    """Liste des points (lecture seule, sauf le fichier d'essai d'écriture aussitôt effacé)."""
    s = dict(SONDES, **(sondes or {}))
    cfg = cfg if cfg is not None else (getattr(desk, 'c', None) or {})
    donnees = Path(cfg.get('state_dir') or '.')
    points = []
    systeme = s['systeme']()
    points.append(_systeme_point(systeme))
    if systeme['famille'] == 'windows':
        if racine_installation is None:
            try:
                sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
                from windows.deploiement import install_root
                racine_installation = install_root()
            except Exception:   # noqa: BLE001
                racine_installation = Path.home()
        longs = s['chemins_longs']()
        longueur = len(str(racine_installation))
        if longs:
            points.append(_point('chemins_longs', 'ok', 'Chemins longs', 'Activés dans Windows.'))
        elif longueur > CHEMIN_RISQUE:
            points.append(_point('chemins_longs', 'attention', 'Chemins longs',
                                 'Désactivés, et le dossier d’installation est long (%d caractères) : AxiorHub s’en accommode, mais un antivirus ou un '
                                 'logiciel de sauvegarde peut échouer sur certains fichiers.' % longueur,
                                 'Demandez à la personne qui administre l’ordinateur d’activer les chemins longs (stratégie « Activer les chemins '
                                 'longs Win32 »), puis redémarrez.'))
        else:
            points.append(_point('chemins_longs', 'ok', 'Chemins longs', 'Désactivés, mais le dossier d’installation est court (%d caractères) : '
                                 'rien à faire.' % longueur))
    try:
        d = s['disque'](donnees if donnees.exists() else Path.home())
        libre = d['libre']
        if libre < DISQUE_MIN_GO * GO:
            points.append(_point('disque', 'probleme', 'Espace disque', 'Il reste %s : trop peu pour les modèles et les documents.' % _go(libre),
                                 'Libérez au moins %d Go (Corbeille, Téléchargements, anciens fichiers volumineux) ou déplacez les données.' % DISQUE_CONFORT_GO))
        elif libre < DISQUE_CONFORT_GO * GO:
            points.append(_point('disque', 'attention', 'Espace disque', 'Il reste %s.' % _go(libre), 'Prévoyez de libérer de la place.'))
        else:
            points.append(_point('disque', 'ok', 'Espace disque', 'Il reste %s.' % _go(libre)))
    except OSError:
        points.append(_point('disque', 'attention', 'Espace disque', 'Espace libre non lisible.'))
    if donnees.exists():
        w = s['ecriture'](donnees)
        points.append(_point('ecriture', 'ok', 'Droits d’écriture', 'Le dossier des données accepte l’écriture.') if w['ok'] else
                      _point('ecriture', 'probleme', 'Droits d’écriture', 'Écriture refusée dans le dossier des données (%s).' % w['erreur'],
                             'Vérifiez que le dossier n’est ni en lecture seule ni bloqué par un antivirus (« Accès contrôlé aux dossiers »), puis relancez.'))
    if port_web is None:   # vérification lancée depuis l'interface : elle répond, puisque la page s'affiche
        points.append(_point('port_interface', 'ok', 'Interface d’AxiorHub', 'L’interface répond (cette page s’affiche).'))
    else:
        etat_web = s['port'](int(port_web))
        points.append(_point('port_interface', 'ok' if etat_web == 'ecoute' else 'probleme', 'Port de l’interface (%d)' % int(port_web),
                             'L’interface d’AxiorHub répond.' if etat_web == 'ecoute' else 'Personne ne répond sur ce port.',
                             '' if etat_web == 'ecoute' else 'Relancez AxiorHub ; si le problème persiste, un autre programme utilise peut-être ce port.'))
    url = str((cfg.get('ollama') or {}).get('url') or 'http://127.0.0.1:%d' % PORT_OLLAMA)
    o = s['ollama'](url)
    if o['joignable']:
        if not o['modeles']:
            points.append(_point('modele_local', 'probleme', 'Modèle local', 'Ollama répond, mais aucun modèle n’est installé.',
                                 'Ouvrez « Paramètres › IA locale » et installez le modèle proposé pour cet ordinateur.'))
        else:
            memoire = s['memoire']()
            plus_petit = min(m['taille'] for m in o['modeles'])
            if memoire and plus_petit * 1.3 > memoire:
                points.append(_point('modele_local', 'probleme', 'Modèle local', 'Le plus petit modèle installé (%s) demande plus de mémoire que '
                                     'l’ordinateur n’en a (%s).' % (_go(plus_petit), _go(memoire)), 'Installez un modèle plus petit (Paramètres › IA locale).'))
            else:
                points.append(_point('modele_local', 'ok', 'Modèle local', '%d modèle(s) installé(s)%s.' % (
                    len(o['modeles']), (' ; mémoire de l’ordinateur : %s' % _go(memoire)) if memoire else '')))
    else:
        occupe = s['port'](PORT_OLLAMA) == 'ecoute' and url.startswith(('http://127.0.0.1', 'http://localhost'))
        points.append(_point('modele_local', 'attention', 'Modèle local',
                             'Le port %d est occupé par un autre programme qu’Ollama.' % PORT_OLLAMA if occupe else 'Ollama ne répond pas.',
                             'Fermez le programme qui occupe ce port, ou réglez une autre adresse d’Ollama.' if occupe else
                             'Démarrez Ollama, ou installez-le depuis « Paramètres › IA locale » ; sans modèle local, seule une IA externe '
                             '(annoncée et pseudonymisée) peut travailler.'))
    nextcloud = str((cfg.get('nextcloud') or {}).get('url') or '')
    if nextcloud.startswith(('http://', 'https://')):
        from urllib.parse import urlsplit
        u = urlsplit(nextcloud)
        ok = s['tcp'](u.hostname or '', u.port or (443 if u.scheme == 'https' else 80))
        points.append(_point('serveur_cabinet', 'ok' if ok else 'probleme', 'Serveur du cabinet', 'Joignable.' if ok else 'Injoignable depuis ce poste.',
                             '' if ok else 'Vérifiez la connexion Internet ou le réseau du cabinet, puis « Paramètres › Connexions ».'))
    else:
        points.append(_point('serveur_cabinet', 'info', 'Serveur du cabinet', 'Aucun serveur du cabinet réglé (utilisation sur ce poste seul).'))
    defender = s['defender']()
    if defender is True:
        points.append(_point('antivirus', 'info', 'Antivirus', 'Protection en temps réel de Windows active.',
                             'Si AxiorHub est lent à lire les documents, ajoutez le dossier « %s » aux exclusions (Sécurité Windows).' % _court(donnees)))
    return points


def rapport(points, version=''):
    """Texte à copier pour l'assistance : version, système, états et conseils ; ni donnée de client, ni secret, ni nom du compte."""
    lignes = ['Vérification du poste — AxiorHub Pilote %s — %s' % (version, datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M UTC'))]
    for p in points:
        lignes.append('- %s : %s — %s%s' % (p['titre'], p['etat_libelle'], p['constat'], (' (à faire : %s)' % p['a_faire']) if p['a_faire'] else ''))
    texte = '\n'.join(lignes)
    maison = str(Path.home())
    if maison and len(maison) > 3:
        texte = texte.replace(maison, '~')
    return texte


def premier_lancement(desk):
    """Vrai la première fois seulement (la vérification est alors proposée sur « Aujourd'hui »)."""
    if desk.settings(VU, False):
        return False
    desk.setting(VU, datetime.now(timezone.utc).replace(microsecond=0).isoformat())
    return True


def section_html(desk, prefix, cfg=None, points=None, port_web=None):
    from html import escape as e
    from . import __version__
    points = points if points is not None else diagnostiquer(desk, cfg, port_web=port_web)
    premier_lancement(desk)   # la vérification est faite : le rappel d'« Aujourd'hui » disparaît
    lignes = ''.join('<li class="dp126-%s"><strong>%s</strong> — <span class="dp126-etat">%s</span> : %s%s</li>' % (
        e(p['etat'], quote=True), e(p['titre']), e(p['etat_libelle']), e(p['constat']), (' <em>À faire : %s</em>' % e(p['a_faire'])) if p['a_faire'] else '')
        for p in points)
    graves = sum(1 for p in points if p['etat'] == 'probleme')
    return ('<section class="ax-card" id="verifier-ce-poste"><h2>Vérifier ce poste</h2><p class="vf-note">%s</p><ul class="dp126-points">%s</ul>'
            '<details><summary>Rapport à copier pour l’assistance (sans donnée de client ni secret)</summary><textarea readonly rows="10" data-no-dictation '
            'aria-label="Rapport de vérification du poste">%s</textarea></details></section>') % (
        ('%d point(s) à corriger.' % graves) if graves else 'Rien à corriger sur ce poste.', lignes, e(rapport(points, __version__)))

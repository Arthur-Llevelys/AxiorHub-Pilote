"""5.6.117 (lot M) : installation, ouverture de session, mise à jour et désinstallation du poste macOS, pour l'utilisateur courant.

Modèle : ``windows/deploiement.py``. Aucune commande d'administrateur, aucun interpréteur de commandes (listes d'arguments seulement).

- **Installation** : l'image disque (``.dmg``) contient ``AxiorHub Pilote.app`` et un raccourci vers ``Applications`` ; l'utilisateur
  glisse l'application, ou, s'il l'ouvre directement depuis l'image disque (ou depuis « Téléchargements », où macOS l'isole), le
  premier lancement propose de la copier dans ``/Applications`` (dossier commun, si le compte peut y écrire) ou ``~/Applications``
  (``ditto``, qui garde liens et attributs du paquet).
- **Ouverture de session** (au choix) : LaunchAgent de l'utilisateur, ``AxiorHub Pilote --no-window`` (``agent/macos56117.py``).
- **Mise à jour** (``mettre_a_jour``, lancé détaché par ``maj5661`` après vérification de l'empreinte ET de la signature) : arrêt
  des services, extraction de l'archive à côté de l'application (``ditto -x -k``), contrôle de la version de l'``Info.plist``,
  échange par renommage, l'ancienne version va à la Corbeille (jamais effacée), réouverture (``open``). En cas d'échec, l'application
  en place n'est pas touchée.
- **Désinstallation** : LaunchAgent retiré, application mise à la Corbeille ; les données (``~/Library/Application Support/AxiorHub
  Pilote``) et les journaux sont conservés, sauf demande explicite (alors mis à la Corbeille eux aussi, jamais effacés).

Les emplacements peuvent être redirigés (``AXIORHUB_MAC_HOME`` : dossier personnel ; ``AXIORHUB_MAC_APPLICATIONS`` : dossier
d'installation) pour les essais à blanc.
"""
import json
import os
from pathlib import Path
import plistlib
import shutil
import signal
import subprocess
import sys
import tempfile
import time

from agent import macos56117 as M

APP = M.APP
PAQUET = APP + '.app'
DITTO = '/usr/bin/ditto'


def home():
    return Path(os.environ.get('AXIORHUB_MAC_HOME') or Path.home())


def dossiers():
    return M.dossiers(home())


def paquet_courant(executable=None):
    """Paquet ``.app`` qui contient l'exécutable en cours (``…/AxiorHub Pilote.app/Contents/MacOS/…``) ; None hors paquet."""
    exe = Path(executable or sys.executable).resolve()
    for parent in exe.parents:
        if parent.suffix == '.app':
            return parent
    return None


def executable_principal(paquet):
    return Path(paquet) / 'Contents' / 'MacOS' / APP


def isole(paquet):
    """Vrai si l'application tourne depuis l'image disque ou depuis l'emplacement isolé où macOS lance une application téléchargée
    (« App Translocation ») : il faut alors la copier dans un dossier Applications."""
    texte = Path(paquet).as_posix() if paquet else ''
    return texte.startswith('/Volumes/') or '/AppTranslocation/' in texte


def cible_installation(ecrivable=None):
    """``/Applications`` si le compte peut y écrire (cas d'un administrateur), sinon ``~/Applications``."""
    force = os.environ.get('AXIORHUB_MAC_APPLICATIONS')
    if force:
        return Path(force)
    commun = Path('/Applications')
    if (ecrivable or os.access)(str(commun), os.W_OK):
        return commun
    return home() / 'Applications'


def version_paquet(paquet):
    try:
        return str(plistlib.loads((Path(paquet) / 'Contents' / 'Info.plist').read_bytes()).get('CFBundleShortVersionString') or '')
    except (OSError, ValueError, plistlib.InvalidFileException):
        return ''


def nom_corbeille(nom, dossier):
    """Nom libre dans la Corbeille (« AxiorHub Pilote 5.6.116.app », puis « … 2.app »…)."""
    candidat = Path(dossier) / nom
    n = 2
    while candidat.exists():
        base, ext = (nom[:-4], '.app') if nom.endswith('.app') else (nom, '')
        candidat = Path(dossier) / ('%s %d%s' % (base, n, ext))
        n += 1
    return candidat


def corbeille(chemin, nom=None):
    """Déplace ``chemin`` dans la Corbeille de l'utilisateur (``~/.Trash``) ; jamais d'effacement. Rend le nouvel emplacement."""
    dossier = home() / '.Trash'
    dossier.mkdir(parents=True, exist_ok=True)
    cible = nom_corbeille(nom or Path(chemin).name, dossier)
    shutil.move(str(chemin), str(cible))
    return cible


def installer(source=None, cible=None, runner=None):
    """Copie le paquet en cours (image disque, Téléchargements) dans un dossier Applications. Une version déjà installée va à la
    Corbeille. Rend le chemin du paquet installé."""
    source = Path(source or paquet_courant() or '')
    if source.suffix != '.app' or not source.is_dir():
        raise ValueError('paquet_introuvable')
    dossier = Path(cible or cible_installation())
    dossier.mkdir(parents=True, exist_ok=True)
    final = dossier / PAQUET
    attente = dossier / ('.' + PAQUET + '.installation-%d' % os.getpid())
    fait = (runner or subprocess.run)([DITTO, str(source), str(attente)], capture_output=True, text=True, timeout=600, check=False)
    if getattr(fait, 'returncode', 1) != 0 or not (attente / 'Contents' / 'Info.plist').is_file():
        if attente.exists():
            corbeille(attente, PAQUET + ' (copie interrompue)')
        raise OSError('copie_impossible')
    if final.exists():
        arreter_instance()   # services de l'ancienne version (ouverture de session) arrêtés avant l'échange
        corbeille(final, '%s %s.app' % (APP, version_paquet(final) or 'ancienne'))
    os.replace(attente, final)
    return final


def activer_demarrage(paquet=None, runner=None):
    """Services à l'ouverture de session (LaunchAgent) pour l'application installée ``paquet``."""
    paquet = Path(paquet or paquet_courant() or cible_installation() / PAQUET)
    return M.installer_launchagent(executable_principal(paquet), home(), runner=runner)


def desactiver_demarrage(runner=None):
    return M.retirer_launchagent(home(), runner=runner)


def runtime_path():
    return dossiers()['journaux'] / 'runtime.json'


def arreter_instance(attente=15, kill=None, alive=None):
    """Arrête le superviseur en cours (SIGTERM : il arrête lui-même ses services), puis, s'il tarde, ses groupes de processus."""
    kill = kill or os.kill
    try:
        info = json.loads(runtime_path().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    pid = info.get('pid')
    if not isinstance(pid, int) or pid <= 0 or pid == os.getpid():
        return False
    from agent.portable import pid_alive
    alive = alive or pid_alive
    try:
        kill(pid, signal.SIGTERM)
    except OSError:
        return False
    fin = time.monotonic() + attente
    while time.monotonic() < fin and alive(pid):
        time.sleep(0.5)
    if alive(pid):
        for autre in [pid] + [p for p in (info.get('processes') or {}).values() if isinstance(p, int) and p > 0]:
            try:
                os.killpg(autre, getattr(signal, 'SIGKILL', signal.SIGTERM))
            except OSError:
                pass
    return True


def mettre_a_jour(archive, version, paquet=None, runner=None, ouvrir=True):
    """Remplace l'application par celle de ``archive`` (zip ``ditto`` vérifié par ``maj5661``). Rend le chemin du paquet installé."""
    run = runner or subprocess.run
    paquet = Path(paquet or paquet_courant() or '')
    if paquet.suffix != '.app' or not paquet.is_dir():
        raise ValueError('paquet_introuvable')
    attente = Path(tempfile.mkdtemp(prefix='.axiorhub-maj-', dir=str(paquet.parent)))
    try:
        fait = run([DITTO, '-x', '-k', str(archive), str(attente)], capture_output=True, text=True, timeout=900, check=False)
        nouveau = attente / PAQUET
        if getattr(fait, 'returncode', 1) != 0 or not nouveau.is_dir():
            raise OSError('archive_illisible')
        if version_paquet(nouveau) != str(version):
            raise ValueError('version_inattendue')
        arreter_instance()
        ancienne = paquet.with_name('.' + PAQUET + '.ancienne-%d' % os.getpid())
        os.replace(paquet, ancienne)
        try:
            os.replace(nouveau, paquet)
        except OSError:
            os.replace(ancienne, paquet)   # rien n'a changé pour l'utilisateur
            raise
        corbeille(ancienne, '%s %s.app' % (APP, version_paquet(ancienne) or 'ancienne'))
    finally:
        if attente.exists() and any(attente.iterdir()):
            corbeille(attente, 'AxiorHub Pilote (mise à jour interrompue)')
        elif attente.exists():
            attente.rmdir()
    if ouvrir:
        M.lancer([M.OPEN, str(paquet)])
    return paquet


def desinstaller(purge_data=False, paquet=None, runner=None):
    """LaunchAgent retiré, application à la Corbeille ; données conservées sauf ``purge_data`` (alors à la Corbeille aussi)."""
    arreter_instance()
    desactiver_demarrage(runner=runner)
    faits = []
    paquet = Path(paquet or paquet_courant() or '')
    if paquet.suffix == '.app' and paquet.is_dir():
        faits.append(str(corbeille(paquet)))
    if purge_data:
        for chemin in (dossiers()['base'], dossiers()['journaux']):
            if chemin.exists():
                faits.append(str(corbeille(chemin, 'AxiorHub Pilote — ' + chemin.parent.name)))
    return faits

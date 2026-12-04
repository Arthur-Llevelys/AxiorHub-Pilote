"""5.6.117 (lot M) : poste macOS — équivalents macOS de ce qui est propre à Windows ou à Ubuntu dans le poste.

Décision : un seul module rassemble ce qui dépend de macOS, pour que le code métier n'ait qu'une question à poser
(``plateforme_poste()``) et que les essais puissent simuler macOS sous Windows ou Linux (``sys.platform`` remplacé, faux outils
``security`` / ``launchctl`` / ``open`` passés en paramètre ``runner``). Rien ici ne s'exécute à l'import.

- **Emplacements** : données ``~/Library/Application Support/AxiorHub Pilote/donnees`` (démo à côté : ``…/demo``), journaux
  ``~/Library/Logs/AxiorHub Pilote`` ; port 8769 propre au poste, comme sous Windows et Ubuntu (aucun conflit avec un serveur, qui
  n'écoute pas sur ce port et range son état dans ``/var/lib``).
- **Ouverture de session** : un LaunchAgent de l'utilisateur (``~/Library/LaunchAgents/com.axiorhub.pilote.plist``) lance
  ``AxiorHub Pilote --no-window`` ; installation et retrait par l'application (``launchctl bootstrap gui/<uid>`` / ``bootout``),
  jamais de droit administrateur. Relancé par launchd seulement après un arrêt anormal (``KeepAlive.SuccessfulExit = false``).
- **Trousseau** : ``Trousseau`` (outil ``/usr/bin/security``) offre la même interface d'écriture, de lecture et d'effacement
  que le coffre. La valeur n'apparaît jamais dans les arguments d'un processus : l'écriture passe par ``security -i`` (commande
  lue sur l'entrée standard), en hexadécimal (``-X``) ; la lecture (``find-generic-password -w``) rend la valeur par un tube
  réservé à AxiorHub. **Limites** : (1) l'élément est protégé par le trousseau de session (déverrouillé à l'ouverture de
  session), pas contre un programme qui tourne sous le même compte et appelle lui-même ``security`` ; (2) l'accès est accordé à
  l'outil ``security`` d'Apple, pas à AxiorHub seul ; (3) si le trousseau est verrouillé ou refuse, le coffre garde sa clé dans
  un fichier privé, comme sous Windows et Ubuntu (repli annoncé dans le journal, jamais silencieux pour l'utilisateur).
- **Ouvrir avec** : ``open`` (application par défaut), ``open -a`` (Word, LibreOffice, Aperçu), ``open -R`` (Finder, fichier
  sélectionné). Toujours une liste d'arguments, jamais d'interpréteur de commandes.
- **Outils** : LibreOffice (``/Applications/LibreOffice.app/Contents/MacOS/soffice``), Tesseract, Poppler, eSpeak NG et Ollama
  cherchés dans le ``PATH`` puis aux emplacements de Homebrew (``/opt/homebrew/bin`` sur Apple Silicon, ``/usr/local/bin`` sur
  Intel) et dans ``/Applications`` / ``~/Applications``.
- **Sans équivalent** : ``message_sans_equivalent`` rend la phrase affichée à l'écran.

Rien de ce module n'a été exécuté sur un vrai Mac pendant le développement (poste Windows) : la tâche ``macos`` de l'intégration
continue (macOS 14 arm64 et macOS 13 Intel) l'exerce, y compris un essai réel du trousseau.
"""
import base64
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys

APP = 'AxiorHub Pilote'
LABEL = 'com.axiorhub.pilote'           # LaunchAgent et identifiant du paquet (CFBundleIdentifier)
BUNDLE_ID = LABEL
SERVICE_TROUSSEAU = 'AxiorHub Pilote'
SECURITY = '/usr/bin/security'
LAUNCHCTL = '/bin/launchctl'
OPEN = '/usr/bin/open'
HOMEBREW = ('/opt/homebrew/bin', '/usr/local/bin')     # Apple Silicon, puis Intel
PATH_OUTILS = ':'.join(HOMEBREW + ('/usr/bin', '/bin', '/usr/sbin', '/sbin'))
LANCEMENT_SESSION = ('--no-window',)


def est_macos():
    return sys.platform == 'darwin'


def plateforme_poste():
    """« macos », « windows » ou « linux » : la seule question que le code du poste pose sur le système."""
    if sys.platform == 'darwin':
        return 'macos'
    if sys.platform.startswith('win'):
        return 'windows'
    return 'linux'


# ------------------------------------------------------------------------------------------------ emplacements
def dossiers(home=None):
    """Emplacements du poste macOS pour le dossier personnel ``home`` (par défaut celui de l'utilisateur)."""
    home = Path(home or Path.home()).expanduser().absolute()
    base = home / 'Library' / 'Application Support' / APP
    return {'base': base, 'donnees': base / 'donnees', 'demo': base / 'demo', 'journaux': home / 'Library' / 'Logs' / APP,
            'launchagents': home / 'Library' / 'LaunchAgents', 'applications': home / 'Applications'}


# ------------------------------------------------------------------------------------------------ LaunchAgent
def chemin_launchagent(home=None):
    return dossiers(home)['launchagents'] / (LABEL + '.plist')


def plist_launchagent(executable, home=None, arguments=LANCEMENT_SESSION):
    """Contenu du LaunchAgent : services sans fenêtre à l'ouverture de session de l'utilisateur (jamais en root)."""
    journaux = dossiers(home)['journaux']
    return {
        'Label': LABEL,
        'ProgramArguments': [str(executable)] + [str(a) for a in arguments],
        'RunAtLoad': True,
        'KeepAlive': {'SuccessfulExit': False},       # relancé après un arrêt anormal seulement ; « Arrêter » reste arrêté
        'ThrottleInterval': 60,
        'ProcessType': 'Standard',
        'LimitLoadToSessionType': 'Aqua',             # session graphique de l'utilisateur
        'StandardOutPath': str(journaux / 'launchagent.log'),
        'StandardErrorPath': str(journaux / 'launchagent.log'),
        'EnvironmentVariables': {'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8'},
    }


def plist_octets(donnees):
    return plistlib.dumps(donnees, fmt=plistlib.FMT_XML, sort_keys=True)


def _uid():
    return os.getuid() if hasattr(os, 'getuid') else 501


def _run(runner, argv, **kw):
    kw.setdefault('capture_output', True)
    kw.setdefault('text', True)
    kw.setdefault('timeout', 30)
    kw.setdefault('check', False)
    try:
        return (runner or subprocess.run)(argv, **kw)
    except (OSError, subprocess.SubprocessError) as erreur:   # outil absent ou délai dépassé : échec ordinaire, jamais une trace
        return subprocess.CompletedProcess(argv, 127, '', type(erreur).__name__)


def installer_launchagent(executable, home=None, runner=None, uid=None):
    """Écrit le LaunchAgent (création atomique, 0644 comme l'exige launchd) puis le charge dans la session. Rend
    {'plist', 'charge', 'message'} ; une session sans interface (essai, connexion SSH) garde le fichier, chargé à la prochaine
    ouverture de session."""
    chemin = chemin_launchagent(home)
    chemin.parent.mkdir(parents=True, exist_ok=True)
    dossiers(home)['journaux'].mkdir(parents=True, exist_ok=True)
    tmp = chemin.with_name('.' + chemin.name + '.%d.tmp' % os.getpid())
    tmp.write_bytes(plist_octets(plist_launchagent(executable, home)))
    try:
        os.chmod(tmp, 0o644)
    except OSError:
        pass
    os.replace(tmp, chemin)
    domaine = 'gui/%d' % (uid if uid is not None else _uid())
    _run(runner, [LAUNCHCTL, 'bootout', domaine + '/' + LABEL])          # ancienne définition : ignorée si absente
    fait = _run(runner, [LAUNCHCTL, 'bootstrap', domaine, str(chemin)])
    charge = getattr(fait, 'returncode', 1) == 0
    return {'plist': str(chemin), 'charge': charge,
            'message': 'Les services d’AxiorHub Pilote démarreront à chaque ouverture de session.' if charge else
            'Réglage enregistré : il prendra effet à la prochaine ouverture de session.'}


def retirer_launchagent(home=None, runner=None, uid=None):
    """Décharge le LaunchAgent de la session puis retire son fichier (réglage de l'application, jamais une donnée)."""
    chemin = chemin_launchagent(home)
    domaine = 'gui/%d' % (uid if uid is not None else _uid())
    _run(runner, [LAUNCHCTL, 'bootout', domaine + '/' + LABEL])
    present = chemin.is_file()
    if present:
        chemin.unlink()
    return {'plist': str(chemin), 'retire': present}


def launchagent_installe(home=None):
    chemin = chemin_launchagent(home)
    try:
        return plistlib.loads(chemin.read_bytes()).get('Label') == LABEL
    except (OSError, ValueError, plistlib.InvalidFileException, AttributeError):
        return False


# ------------------------------------------------------------------------------------------------ Trousseau
_NOM_SUR = re.compile(r'^[A-Za-z0-9 ._@:+-]{1,120}$')
_PREFIXE = 'axh1:'


class TrousseauErreur(Exception):
    pass


class Trousseau:
    """Éléments « mot de passe générique » du trousseau de session, par compte, pour le service ``AxiorHub Pilote``.

    Même interface que le coffre : ``ecrire`` (remplace), ``lire`` (None si absent), ``effacer``. La valeur est rangée encodée
    (``axh1:`` + base64 de l'UTF-8) : ``security -w`` la rend telle quelle, sans ambiguïté avec son affichage hexadécimal."""

    def __init__(self, service=SERVICE_TROUSSEAU, runner=None, outil=SECURITY):
        if not _NOM_SUR.match(str(service)):
            raise TrousseauErreur('service_refuse')
        self.service, self.runner, self.outil = str(service), runner, outil

    def disponible(self):
        return self.runner is not None or (est_macos() and Path(self.outil).is_file())

    @staticmethod
    def _compte(compte):
        compte = str(compte)
        if not _NOM_SUR.match(compte):
            raise TrousseauErreur('compte_refuse')
        return compte

    def ecrire(self, compte, valeur):
        compte = self._compte(compte)
        valeur = str(valeur)
        if not valeur or len(valeur) > 8192 or any(c in valeur for c in '\r\n\0'):
            raise TrousseauErreur('valeur_refusee')
        code = (_PREFIXE + base64.b64encode(valeur.encode('utf-8')).decode('ascii')).encode('ascii').hex()
        # ``security -i`` lit la commande sur l'entrée standard : la valeur n'apparaît dans aucun argument visible (ps)
        commande = 'add-generic-password -U -a "%s" -s "%s" -l "%s" -X %s\n' % (compte, self.service, self.service, code)
        fait = _run(self.runner, [self.outil, '-i'], input=commande)
        if getattr(fait, 'returncode', 1) != 0 or self.lire(compte) != valeur:   # le mode interactif ne rend pas toujours l'échec
            raise TrousseauErreur('ecriture_trousseau_echouee')
        return True

    def lire(self, compte):
        compte = self._compte(compte)
        fait = _run(self.runner, [self.outil, 'find-generic-password', '-a', compte, '-s', self.service, '-w'])
        if getattr(fait, 'returncode', 1) != 0:
            return None
        brut = str(fait.stdout or '').strip()
        if brut.startswith(_PREFIXE):
            try:
                return base64.b64decode(brut[len(_PREFIXE):].encode('ascii'), validate=True).decode('utf-8')
            except (ValueError, UnicodeDecodeError):
                return None
        return brut or None

    def effacer(self, compte):
        compte = self._compte(compte)
        fait = _run(self.runner, [self.outil, 'delete-generic-password', '-a', compte, '-s', self.service])
        return getattr(fait, 'returncode', 1) == 0


def trousseau_actif():
    """Vrai sur un poste macOS dont le trousseau peut servir (``AXIORHUB_TROUSSEAU=0`` le désactive, par exemple sur un Mac de
    construction sans session graphique)."""
    return est_macos() and os.environ.get('AXIORHUB_TROUSSEAU', '1') != '0' and Path(SECURITY).is_file()


# ------------------------------------------------------------------------------------------------ applications et outils
def dossiers_applications(home=None):
    return [Path('/Applications'), dossiers(home)['applications'], Path('/System/Applications')]


APPLICATIONS = {
    'word': ('Microsoft Word.app', 'Microsoft Word'),
    'libreoffice': ('LibreOffice.app', 'LibreOffice'),
    'apercu': ('Preview.app', 'Aperçu'),
    'ollama': ('Ollama.app', 'Ollama'),
    'edge': ('Microsoft Edge.app', 'Microsoft Edge'),
    'chrome': ('Google Chrome.app', 'Google Chrome'),
    'chromium': ('Chromium.app', 'Chromium'),
}
NAVIGATEURS = ('edge', 'chrome', 'chromium')     # navigateurs capables d'une fenêtre d'application (--app)


def application(nom, home=None, isdir=os.path.isdir):
    """Chemin du paquet ``.app`` installé (``/Applications``, ``~/Applications``, ``/System/Applications``) ou None."""
    paquet = APPLICATIONS[nom][0]
    for dossier in dossiers_applications(home):
        chemin = dossier / paquet
        if isdir(str(chemin)):
            return chemin
    return None


def executable_navigateur(home=None, isfile=os.path.isfile):
    """Exécutable d'un navigateur Chromium (Edge, Chrome, Chromium) installé, pour une fenêtre d'application ; None sinon."""
    for nom in NAVIGATEURS:
        paquet, libelle = APPLICATIONS[nom]
        for dossier in dossiers_applications(home):
            chemin = dossier / paquet / 'Contents' / 'MacOS' / libelle
            if isfile(str(chemin)):
                return str(chemin)
    return None


def candidats_outil(nom, home=None):
    """Emplacements habituels d'un programme sous macOS (Homebrew, paquets .app), du plus probable au moins probable."""
    if nom in ('libreoffice', 'soffice'):
        return [str(d / 'LibreOffice.app' / 'Contents' / 'MacOS' / 'soffice') for d in dossiers_applications(home)[:2]] + \
            [b + '/soffice' for b in HOMEBREW]
    if nom == 'ollama':
        return [b + '/ollama' for b in HOMEBREW] + \
            [str(d / 'Ollama.app' / 'Contents' / 'Resources' / 'ollama') for d in dossiers_applications(home)[:2]]
    return [b + '/' + nom for b in HOMEBREW]


def trouver_outil(nom, home=None, which=shutil.which, isfile=os.path.isfile):
    """Programme externe : ``PATH`` d'abord, puis emplacements habituels de macOS ; None s'il est absent."""
    for candidat in ((nom,) if nom not in ('libreoffice', 'soffice') else ('soffice', 'libreoffice')):
        trouve = which(candidat)
        if trouve:
            return trouve
    for chemin in candidats_outil(nom, home):
        if isfile(chemin):
            return chemin
    return None


# ------------------------------------------------------------------------------------------------ ouvrir
def commande_ouvrir(chemin, application_=None):
    """``open`` (application par défaut) ou ``open -a <application>`` ; liste d'arguments, jamais d'interpréteur."""
    if application_:
        return [OPEN, '-a', str(application_), str(chemin)]
    return [OPEN, str(chemin)]


def commande_reveler(chemin):
    """Finder ouvert sur le dossier, le fichier sélectionné."""
    return [OPEN, '-R', str(chemin)]


def lancer(argv, popen=None):
    """Lance une commande détachée (aucune attente, aucune console)."""
    return (popen or subprocess.Popen)(list(argv), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                       close_fds=True, start_new_session=True)


# ------------------------------------------------------------------------------------------------ fonctions sans équivalent
SANS_EQUIVALENT = {
    'openwebui_poste': ('Open WebUI installé sur ce poste n’est pas encore proposé sous macOS. Utilisez l’Open WebUI du cabinet : '
                        'indiquez son adresse dans Paramètres › Open WebUI.'),
    'epingles': 'Sous macOS, gardez AxiorHub Pilote dans le Dock : clic droit sur son icône › Options › Garder dans le Dock.',
    'dictee_integree': ('Le moteur de dictée intégré n’est pas encore livré avec la version macOS. La dictée du navigateur ou de macOS '
                        '(touche Fn deux fois) reste utilisable.'),
    'ocr_integre': ('La version macOS n’embarque pas Tesseract ni Poppler. Installez-les avec Homebrew (brew install tesseract '
                    'tesseract-lang poppler) pour lire les documents scannés.'),
}


def message_sans_equivalent(cle):
    return SANS_EQUIVALENT.get(cle, 'Cette fonction n’existe pas encore dans la version macOS d’AxiorHub Pilote.')

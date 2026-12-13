"""5.6.114 (lot L4) : Open WebUI installé sur le poste, à la demande (Windows 11 et Ubuntu 24.04, paquet du poste).

Conception : cahier des charges 5.6.114, § 2. Rien n'est installé d'office : Paramètres › Open WebUI › « Open WebUI sur ce poste ».

- **Emplacement** : ``<dossier de données du poste>/openwebui-poste`` (Windows : ``%LOCALAPPDATA%\\AxiorHub Pilote\\donnees\\openwebui-poste`` ;
  Ubuntu : ``~/.local/share/axiorhub-pilote/openwebui-poste``), à côté du dossier d'état (jamais dedans : la sauvegarde d'AxiorHub ne
  recopie pas 2 Go de programmes). Sous-dossiers : ``uv`` (outil d'installation), ``python`` (Python 3.12 géré par uv), ``env-<version>``
  (environnement d'Open WebUI, séparé de l'application : le paquet Windows est figé), ``donnees`` (``DATA_DIR`` : conversations, réglages),
  ``sauvegardes`` (base d'Open WebUI avant chaque mise à jour, jamais effacée seule), ``etat.json`` (état et choix du poste).
- **uv** : exécutable officiel d'Astral (GitHub, version figée ``UV_VERSION``), taille et SHA-256 vérifiés avant usage, extrait de l'archive
  sans rien d'autre ; jamais de script ``curl | sh``. Python 3.12 est installé par uv (empreintes vérifiées par uv) sans lien dans le
  profil (``--no-bin``) ni inscription au registre de Windows (``--no-registry``). Open WebUI **en version figée** (``VERSION``), dépendances
  résolues telles qu'elles étaient le jour de sa publication (``--exclude-newer``) : deux postes installés à un mois d'écart ont les mêmes.
- **Téléchargements** (annoncés avant l'accord) : GitHub (uv, Python), PyPI (Open WebUI et ses dépendances ; sous Linux, PyTorch pour
  processeur seul depuis l'index de PyTorch, sans les 5 Go de bibliothèques CUDA), Hugging Face (modèle de
  recherche documentaire d'Open WebUI, au premier démarrage). Ils se présentent à la passerelle des sorties (journal des envois ; mode
  « local strict » : refus avant tout téléchargement) ; aucune donnée du cabinet ne part.
- **Service** : lancé et arrêté par le superviseur du poste (``poste.py``, même mécanique que l'interface et le travailleur ;
  ``commande_service``) quand Open WebUI de ce poste est choisi ; écoute sur 127.0.0.1 seulement, port libre de ``PORTS`` (jamais 8797
  ni 8769) ; ``WEBUI_SECRET_KEY`` aléatoire gardée chiffrée dans le coffre ; journal ``journaux/openwebui.log`` ; ``DATA_DIR`` et caches
  (Hugging Face) dans le dossier ci-dessus ; statistiques anonymes coupées ; connexions OpenAI coupées tant qu'AxiorHub n'en règle pas ;
  aucune installation de paquet par Open WebUI lui-même (``ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS`` coupé : l'environnement reste
  celui qu'AxiorHub a installé ; l'outil AxiorHub n'a besoin que de pydantic, déjà présent ; essai réel : sans ce réglage, la création de
  l'outil échouait, l'environnement créé par uv n'ayant pas pip) ;
  affichage dans un cadre permis à la seule origine d'AxiorHub (``frame-ancestors``).
- **Compte** : premier compte (administrateur) créé pour la personne du poste ; mot de passe et clé d'API gardés chiffrés (coffre
  ``vault567``) ; inscription fermée ensuite. Connexion automatique dans le cadre : la page « Conversations IA » pose le jeton de session
  d'Open WebUI (cookie ``token`` de l'hôte 127.0.0.1, lu par la page de connexion d'Open WebUI, comme après une connexion SSO) ; le mot de
  passe reste consultable par l'administrateur du poste (« Afficher le mot de passe »), pour un navigateur ordinaire.
- **Réglage** : le réglage complet existant (``openwebui_reglage56112.regler``, toutes les étapes) appliqué à l'instance locale : outil
  pointé vers l'AxiorHub du poste (``http://127.0.0.1:<port>/agent-courriel/api/v1``, jeton de service du poste), modèles (Ollama du poste ou
  du serveur, adresse d'AxiorHub sans traduction ``host.docker.internal``), voix, modèle « AxiorHub Avocat ».
- **Choix du poste** : « Open WebUI du cabinet (serveur) » ou « Open WebUI de ce poste ». Avec le second, ``conversations56112.adresse``
  rend l'adresse locale (page Conversations IA dans le cadre, même machine) ; les conversations de chaque côté sont gardées.
- **Mise à jour** par bouton (version livrée avec AxiorHub) : nouvel environnement installé à côté, base sauvegardée, nouvelle version
  démarrée ; si elle ne démarre pas, retour automatique à l'environnement et à la base précédents. L'ancien environnement n'est retiré
  qu'une fois la nouvelle version démarrée.
- **Désinstallation** : seulement après confirmation ; export des conversations proposé d'abord ; programmes retirés ; conversations et
  réglages gardés sauf case cochée (et alors exportés d'abord dans ``openwebui-poste-exports``, jamais effacé).

Point 8 (synchronisation vers le serveur, autre lot) : ``acces_local(desk)`` rend l'adresse, le compte et la clé de l'instance locale.

Routes ``/api440/m56114/openwebui-poste/<action>`` : ``etat`` et ``export`` (GET), ``installer``, ``choisir``, ``regler``,
``mettre_a_jour``, ``desinstaller``, ``mot_de_passe`` (POST, CSRF) ; administrateur d'un poste seulement.
"""
from html import escape as e
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tarfile
import threading
import time
from datetime import datetime, timezone
from urllib.parse import quote, urlsplit
import zipfile

from .common import Stop

# 5.6.121 (lot OW2) : 0.14.0, celle du catalogue du serveur. Installation par uv vérifiée d'après ses métadonnées publiées (12/12/2026) :
# Python >=3.11,<3.13 (3.12 ici), roue « py3-none-any » ; résolution complète des dépendances avec --exclude-newer ci-dessous, roues seules
# (--no-build), réussie pour Windows x86_64, Linux x86_64 (PyTorch pour processeur seul) et macOS arm64 (macOS 14 ou plus, comme la 0.13.5 :
# onnxruntime 1.26.0 n'a de roue que pour macOS 14+). Ajoutées : icalendar, pydantic-monty (bac à sable des outils) ; retirée : pypandoc.
# 5.6.121 (lot P12, OW9) : ESSAI RÉEL d'installation le 12/12/2026, par les fonctions de ce module (uv 0.13.7 vérifié, Python 3.12 de uv,
# environnement séparé, --exclude-newer ci-dessous), dans des dossiers d'essai jetables : conteneur python:3.12 (Linux x86_64, PyTorch
# processeur seul) et poste Windows 11 x86_64 ; démarrage sur 127.0.0.1 avec l'environnement de ``environnement_service`` (≈ 30 s) puis
# ``scripts/qualifier-openwebui.py`` : 63 appels, 0 écart sur les deux systèmes ; mise à jour réelle 0.13.5 → 0.14.0 sur les mêmes données
# essayée dans le conteneur (journal du lot P12). Mise à jour d'un poste en 0.13.5 : nouvel environnement à côté, retour automatique à
# l'environnement et à la base précédents si la nouvelle version ne démarre pas (``_mettre_a_jour``).
VERSION = '0.14.0'
# Dépendances telles qu'au lendemain de la publication de la version sur PyPI, à 0 h UTC (même règle que pour la 0.13.5, publiée le
# 25/11/2026 à 09:47 UTC → '2026-11-26T00:00:00Z') : roue d'open-webui 0.14.0 déposée le 07/12/2026 à 23:30 UTC → '2026-12-08T00:00:00Z'.
# Toutes les dépendances directes de la 0.14.0 sont épinglées (==) et déposées avant elle ; la date ne fixe que les dépendances indirectes
# (résolution réussie à cette date pour Windows x86_64, Linux x86_64 et macOS arm64 ≥ 14, et installation réelle sous Windows et Linux).
EXCLURE_APRES = '2026-12-08T00:00:00Z'
PYTHON = '3.12'
UV_VERSION = '0.13.7'
UV_URL = 'https://github.com/astral-sh/uv/releases/download/%s/%s'
UV_ARCHIVES = {   # (fichier, taille, SHA-256) — publiés par Astral avec la version (fichiers .sha256 et empreintes de GitHub, relevés le 30/11/2026)
    ('windows', 'x86_64'): ('uv-x86_64-pc-windows-msvc.zip', 15236317, '0cdc5b38fe5a8168ed6a25814f5ba43c21d313dd3187314fccb37b7cec46e021'),
    ('windows', 'aarch64'): ('uv-aarch64-pc-windows-msvc.zip', 15538425, '505d9e65e7692bac3ddf98c66754aa26c5050c409c184af30a881a0a72cc85e3'),
    ('linux', 'x86_64'): ('uv-x86_64-unknown-linux-gnu.tar.gz', 16671812, 'c5221ff41b7892bfc223543883600125f6a47fe845093e0f5bdff4f359196d83'),
    ('linux', 'aarch64'): ('uv-aarch64-unknown-linux-gnu.tar.gz', 15896996, '71279f8d3c67241e807b9d8db872d1bf541579fb9f08b7d1eb1682196d1e57dc'),
}
PORTS = tuple(range(8781, 8797))                # jamais 8797 ni 8769 (interface du poste), ni 8779 (démo)
INTERDITS = (8769, 8797)
DOSSIER = 'openwebui-poste'
EXPORTS = 'openwebui-poste-exports'
COFFRE = 'openwebui-poste56114'
ESPACE_MIN = 5 * 1024 ** 3                       # 5 Go libres avant d'installer (environnement + cache pendant l'installation)
# Mesures réelles (Windows 11, 30/11/2026, connexion fibre) : voir CHANGELOG 5.6.114 ; reprises dans l'annonce.
ANNONCE = {'disque': 'environ 3,5 à 4 Go (programmes 2,3 Go sous Windows, 3 Go sous Ubuntu ; modèles d’Open WebUI pour la recherche '
                     'documentaire et la dictée 1,3 Go ; jusqu’à 5,5 Go pendant l’installation)',
           'duree': 'de 2 à 10 minutes selon la connexion', 'premier': 'environ 1 minute',
           'memoire': 'environ 1 Go de mémoire vive en marche (jusqu’à 2 Go réservés)'}
DELAIS = {'python': 900, 'venv': 300, 'pip': 3600, 'demarrage': 900, 'arret': 90}
ETAPES_INSTALLATION = ('espace', 'uv', 'python', 'environnement', 'open_webui', 'demarrage', 'compte', 'reglage')
ETAPES_MISE_A_JOUR = ('environnement', 'open_webui', 'sauvegarde', 'demarrage', 'reglage', 'nettoyage')
ETAPES_DESINSTALLATION = ('export', 'arret', 'programmes', 'donnees')
LIBELLES_ETAPES = {'espace': 'Place disponible sur le disque', 'uv': 'Outil d’installation uv (vérifié par son empreinte)',
                   'python': 'Python 3.12', 'environnement': 'Environnement séparé d’Open WebUI', 'open_webui': 'Open WebUI ' + VERSION + ' et ses dépendances',
                   'demarrage': 'Premier démarrage (127.0.0.1 seulement)', 'compte': 'Compte local et clé d’API (gardés chiffrés)',
                   'reglage': 'Réglage par AxiorHub (outil, modèles, voix, modèle « AxiorHub Avocat »)', 'sauvegarde': 'Sauvegarde de la base d’Open WebUI',
                   'nettoyage': 'Retrait de l’ancienne version', 'export': 'Export des conversations', 'arret': 'Arrêt d’Open WebUI',
                   'programmes': 'Retrait des programmes', 'donnees': 'Conversations et réglages de ce poste'}
ETATS_ETAPE = {'attente': 'à faire', 'en_cours': 'en cours', 'fait': 'fait', 'echec': 'en échec', 'saute': 'sans objet'}
PREFIXE = 'm56114/openwebui-poste/'
ECRITURES = ('installer', 'choisir', 'regler', 'mettre_a_jour', 'desinstaller', 'mot_de_passe')
LECTURES = ('etat', 'export')
MAX_POST = 4_000
MESSAGES = {'introuvable': 'Action inconnue.', 'role_insuffisant': 'Réservé à l’administrateur de ce poste.',
            'reserve_au_poste': 'Open WebUI ne s’installe ainsi que sur un poste (AxiorHub Pilote installé sur l’ordinateur).',
            'tache_en_cours': 'Une installation, une mise à jour ou une désinstallation est déjà en cours.',
            'confirmation_requise': 'Confirmez d’abord (taille, durée et emplacement annoncés).',
            'plateforme_non_prise_en_charge': 'Ce système n’est pas pris en charge (Windows 11 ou Ubuntu 24.04, processeur x86-64 ou ARM 64 bits). '
                                              'Sous macOS, utilisez l’Open WebUI du cabinet.',
            'espace_insuffisant': 'Place insuffisante : il faut au moins 5 Go libres sur le disque du profil.',
            'telechargement_impossible': 'Téléchargement impossible : vérifiez la connexion à Internet et réessayez.',
            'empreinte_incorrecte': 'Le fichier téléchargé ne correspond pas à l’empreinte attendue : rien n’a été installé.',
            'installation_python_echec': 'Python 3.12 n’a pas pu être installé (voir installation.log dans le dossier d’Open WebUI).',
            'installation_open_webui_echec': 'Open WebUI n’a pas pu être installé (voir installation.log dans le dossier d’Open WebUI).',
            'delai_depasse': 'L’étape a dépassé le délai prévu : réessayez (la reprise repart de l’étape en échec).',
            'demarrage_trop_long': 'Open WebUI n’a pas démarré à temps : voir journaux/openwebui.log. AxiorHub doit tourner par son lanceur du poste.',
            'compte_refuse': 'Open WebUI a refusé la création du compte local.',
            'compte_existant_inconnu': 'Un compte existe déjà dans les données d’Open WebUI de ce poste, sans mot de passe connu d’AxiorHub : '
                                       'connectez-vous dans Open WebUI, ou désinstallez en supprimant les données pour repartir de zéro.',
            'compte_non_administrateur': 'Le premier compte d’Open WebUI n’est pas celui créé par AxiorHub : rien n’a été réglé.',
            'reglage_echec': 'Open WebUI ne répond pas au réglage : réessayez « Régler à nouveau ».',
            'non_installe': 'Open WebUI n’est pas installé sur ce poste.', 'deja_a_jour': 'Open WebUI de ce poste est déjà à la version livrée.',
            'choix_invalide': 'Choix inconnu.', 'openwebui_arrete': 'Open WebUI de ce poste ne répond pas (démarrage en cours ou arrêté).',
            'mise_a_jour_annulee': 'La nouvelle version n’a pas démarré : retour automatique à la version précédente, rien n’est perdu.',
            'destination_non_autorisee': 'Le mode « local strict » interdit ce téléchargement (Paramètres › Données et budget de l’IA).',
            'origine_ou_csrf_refuse': 'Demande refusée (origine ou jeton).', 'requete_trop_longue': 'Demande trop longue.',
            'json_requis': 'Demande mal formée.', 'json_invalide': 'Demande mal formée.', 'objet_json_requis': 'Demande mal formée.',
            'echec_interne': 'Échec inattendu : voir installation.log dans le dossier d’Open WebUI.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'reserve_au_poste': '403 Forbidden', 'tache_en_cours': '409 Conflict',
           'confirmation_requise': '409 Conflict', 'non_installe': '409 Conflict', 'deja_a_jour': '409 Conflict', 'choix_invalide': '400 Bad Request',
           'openwebui_arrete': '503 Service Unavailable', 'origine_ou_csrf_refuse': '403 Forbidden', 'requete_trop_longue': '413 Payload Too Large',
           'destination_non_autorisee': '403 Forbidden', 'compte_existant_inconnu': '409 Conflict'}
WINDOWS = os.name == 'nt'
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
_TACHE = {'en_cours': False, 'action': '', 'etapes': [], 'erreur': '', 'racine': '', 'debut': 0.0, 'fin': 0.0}
_VERROU = threading.Lock()                       # une seule tâche à la fois par processus
_ECRITURE = threading.Lock()                     # écritures de etat.json
_JETONS = {}                                     # racine -> (jeton de session Open WebUI, expiration) : connexion automatique du cadre


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ================================================================================================ emplacements et état
def racine_de(state_dir):
    """Dossier d'Open WebUI du poste : à côté du dossier d'état (``<données>/openwebui-poste``)."""
    return Path(str(state_dir)).absolute().parent / DOSSIER


def racine(desk):
    return racine_de(desk.c['state_dir'])


def coffre(state_dir):
    return Path(str(state_dir)) / 'secrets' / COFFRE


def _defaut():
    return {'installe': False, 'version': '', 'env': '', 'port': 0, 'choix': 'serveur', 'service': 'marche', 'generation': 0,
            'installe_le': '', 'compte': {}, 'reglage': {}, 'donnees_gardees': False}


def lire_etat(rac):
    out = _defaut()
    try:
        lu = json.loads((Path(rac) / 'etat.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return out
    if isinstance(lu, dict):
        out.update({k: v for k, v in lu.items() if k in out})
    return out


def ecrire_etat(rac, **champs):
    rac = Path(rac)
    with _ECRITURE:
        etat = lire_etat(rac)
        etat.update(champs)
        rac.mkdir(parents=True, exist_ok=True)
        tmp = rac / ('.etat-%s.tmp' % secrets.token_hex(4))
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(etat, ensure_ascii=False, indent=2) + '\n')
        os.replace(tmp, rac / 'etat.json')
        return etat


def plateforme():
    from .macos56117 import plateforme_poste   # 5.6.117 (lot M) : « macos » n'a pas d'archive d'uv relevée : installation refusée, dite à l'écran
    systeme = plateforme_poste()
    machine = platform.machine().lower()
    machine = {'amd64': 'x86_64', 'x64': 'x86_64', 'arm64': 'aarch64'}.get(machine, machine)
    return systeme, machine


def archive_uv():
    cle = plateforme()
    if cle not in UV_ARCHIVES:
        raise Stop('plateforme_non_prise_en_charge')
    return UV_ARCHIVES[cle]


def chemin_uv(rac):
    return Path(rac) / 'uv' / ('uv.exe' if WINDOWS else 'uv')


def python_env(rac, env):
    return Path(rac) / env / ('Scripts/python.exe' if WINDOWS else 'bin/python')


def executable(rac, env):
    return Path(rac) / env / ('Scripts/open-webui.exe' if WINDOWS else 'bin/open-webui')


def nom_env(version):
    return 'env-' + re.sub(r'[^0-9A-Za-z.]', '-', str(version))[:40]


def adresse_de(port):
    return 'http://127.0.0.1:%d' % int(port)


# ================================================================================================ secrets (coffre chiffré du poste)
def _secret(state_dir, nom):
    p = coffre(state_dir) / (nom + '.secret')
    if not p.is_file():
        return ''
    from .common import read_secret
    try:
        return read_secret(p)
    except (Stop, OSError):
        return ''


def _garder(state_dir, nom, valeur):
    from .vault567 import write
    write(coffre(state_dir) / (nom + '.secret'), valeur, limit=2048)


def cle_secrete(state_dir):
    """``WEBUI_SECRET_KEY`` de l'instance du poste : aléatoire, créée une fois, gardée chiffrée (jamais affichée ni journalisée)."""
    valeur = _secret(state_dir, 'webui-secret-key')
    if not valeur:
        valeur = secrets.token_urlsafe(48)
        _garder(state_dir, 'webui-secret-key', valeur)
    return valeur


# ================================================================================================ lecture par les autres modules
def _actif(desk):
    """État de l'instance du poste si elle est installée ET choisie, sinon ``None`` (serveur du cabinet : rien de changé)."""
    try:
        state_dir = desk.c.get('state_dir')
        if not state_dir:
            return None
        rac = racine_de(state_dir)
        if not (rac / 'etat.json').is_file():
            return None
        etat = lire_etat(rac)
    except Exception:   # noqa: BLE001 — lecture impossible : l'instance du cabinet reste la référence
        return None
    if etat['installe'] and etat['choix'] == 'poste' and int(etat.get('port') or 0) in PORTS:
        return etat
    return None


def adresse_locale(desk):
    """Adresse de l'Open WebUI de ce poste s'il est installé et choisi (``conversations56112.adresse``), sinon ``''``."""
    etat = _actif(desk)
    return adresse_de(etat['port']) if etat else ''


def cle_locale(desk):
    """Clé d'API du compte local (administrateur de l'instance du poste) si elle est choisie, sinon ``''``."""
    if not _actif(desk):
        return ''
    return _secret(desk.c['state_dir'], 'cle-api')


def acces_local(desk):
    """Point 8 (synchronisation vers le serveur, autre lot) : ``{'adresse', 'courriel', 'cle', 'version', 'choisi', 'en_marche'}`` de
    l'instance du poste si elle est installée (choisie ou non), sinon ``None``. La clé est celle du compte local ; elle ne quitte pas le poste."""
    try:
        rac = racine(desk)
        etat = lire_etat(rac)
    except Exception:   # noqa: BLE001
        return None
    if not etat['installe'] or int(etat.get('port') or 0) not in PORTS:
        return None
    base = adresse_de(etat['port'])
    return {'adresse': base, 'courriel': str((etat.get('compte') or {}).get('courriel') or ''), 'cle': _secret(desk.c['state_dir'], 'cle-api'),
            'version': etat['version'], 'choisi': etat['choix'] == 'poste', 'en_marche': sonde(etat['port'])}


def source_synchronisation(desk, owner):
    """5.6.114 (point 8) : ``(adresse, clé)`` de l'Open WebUI de ce poste quand il est installé ET choisi, sinon ``None`` (lu par
    ``openwebui_synchro56114.source_locale``). Le compte local est celui de la personne du poste : ``owner`` n'en change pas."""
    acces = acces_local(desk)
    if not acces or not acces.get('choisi') or not acces.get('cle'):
        return None
    return acces['adresse'], acces['cle']


def adapter_entrees(desk, e):
    """Réglages reportés à l'instance du poste : adresses de bouclage d'AxiorHub gardées telles quelles (même machine, pas de conteneur),
    inscription fermée. Sans instance du poste choisie, ``e`` est rendu inchangé."""
    if not _actif(desk):
        return e
    return dict(_local(e), fermer_inscription=True)


def _local(valeur):
    if isinstance(valeur, str):
        return valeur.replace('://host.docker.internal', '://127.0.0.1')
    if isinstance(valeur, dict):
        return {k: (_local(v) if k != 'config' else v) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [_local(v) for v in valeur]
    if isinstance(valeur, tuple):
        return tuple(_local(v) for v in valeur)
    return valeur


def origine_cadre(config):
    """Origine à ajouter à ``frame-src`` (page Conversations IA) : instance du poste installée et choisie, sinon ``''``."""
    try:
        rac = racine_de((config or {}).get('state_dir') or '')
        if not (rac / 'etat.json').is_file():
            return ''
        etat = lire_etat(rac)
    except Exception:   # noqa: BLE001
        return ''
    if etat['installe'] and etat['choix'] == 'poste' and int(etat.get('port') or 0) in PORTS:
        return adresse_de(etat['port'])
    return ''


# ================================================================================================ service (superviseur du poste)
def _port_libre(port):
    """Port libre sur 127.0.0.1 (ouverture d'écoute d'essai, refermée aussitôt)."""
    if int(port) in INTERDITS:
        return False
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if not WINDOWS:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(('127.0.0.1', int(port)))
        return True
    except OSError:
        return False
    finally:
        s.close()


def choisir_port(prefere=0):
    if int(prefere or 0) in PORTS and _port_libre(prefere):
        return int(prefere)
    for port in PORTS:
        if _port_libre(port):
            return port
    raise Stop('aucun_port_libre')


def environnement_service(rac, state_dir, port, origine_axiorhub):
    """Variables d'environnement d'Open WebUI (le secret n'est jamais écrit ailleurs que dans le coffre)."""
    rac = Path(rac)
    donnees = rac / 'donnees'
    soi = adresse_de(port)
    ancetres = "'self' %s" % origine_axiorhub if origine_axiorhub else "'self'"
    return {'DATA_DIR': str(donnees), 'WEBUI_SECRET_KEY': cle_secrete(state_dir), 'WEBUI_URL': soi, 'HOST': '127.0.0.1', 'PORT': str(int(port)),
            'ENABLE_API_KEYS': 'True', 'ENABLE_OPENAI_API': 'False', 'ENABLE_SIGNUP': 'False', 'ENABLE_VERSION_UPDATE_CHECK': 'false',
            'ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS': 'False',
            'SCARF_NO_ANALYTICS': 'true', 'DO_NOT_TRACK': 'true', 'ANONYMIZED_TELEMETRY': 'false',
            'CONTENT_SECURITY_POLICY': 'frame-ancestors %s' % ancetres, 'CORS_ALLOW_ORIGIN': ';'.join(x for x in (soi, origine_axiorhub) if x),
            'HF_HOME': str(donnees / 'cache' / 'huggingface'), 'SENTENCE_TRANSFORMERS_HOME': str(donnees / 'cache' / 'embedding' / 'models'),
            'USER_AGENT': 'AxiorHub-Pilote-OpenWebUI', 'PYTHONUTF8': '1', 'PYTHONIOENCODING': 'utf-8'}


def _etat_config(config_path):
    try:
        config = json.loads(Path(config_path).read_text(encoding='utf-8'))
        state_dir = config['state_dir']
    except (OSError, ValueError, KeyError, TypeError):
        return None, None, None
    rac = racine_de(state_dir)
    if not (rac / 'etat.json').is_file():
        return None, None, None
    return state_dir, rac, lire_etat(rac)


def generation_voulue(config_path):
    """Pour le superviseur, à chaque tour (lecture seule, sans choix de port) : génération d'Open WebUI à faire tourner, ou ``None``."""
    _state_dir, rac, etat = _etat_config(config_path)
    if not etat or not (etat['installe'] and etat['choix'] == 'poste' and etat['service'] == 'marche' and etat['env']):
        return None
    if not executable(rac, etat['env']).is_file():
        return None
    return int(etat.get('generation') or 0)


def commande_service(config_path, port_axiorhub):
    """Pour le superviseur du poste (``poste.py``), au lancement seulement : ``None`` si Open WebUI ne doit pas tourner, sinon ``{argv, env,
    cwd, generation, port}``. Le port enregistré est repris s'il est libre ; sinon un autre de ``PORTS`` est choisi et enregistré."""
    state_dir, rac, etat = _etat_config(config_path)
    if not etat or not (etat['installe'] and etat['choix'] == 'poste' and etat['service'] == 'marche' and etat['env']):
        return None
    exe = executable(rac, etat['env'])
    if not exe.is_file():
        return None
    port = choisir_port(etat.get('port'))
    if port != etat.get('port'):
        etat = ecrire_etat(rac, port=port)
    env = environnement_service(rac, state_dir, port, 'http://127.0.0.1:%d' % int(port_axiorhub))
    (rac / 'donnees').mkdir(parents=True, exist_ok=True)
    return {'argv': [str(exe), 'serve', '--host', '127.0.0.1', '--port', str(port)], 'env': env, 'cwd': str(rac),
            'generation': int(etat.get('generation') or 0), 'port': port}


def sonde(port, delai=3):
    """Open WebUI du poste répond (``/health``) ; adresse de bouclage seulement."""
    try:
        from .openwebui_reglage56112 import Client
        statut, _ = Client(adresse_de(port), '', delai=delai, sans_cle=True).appel('GET', '/health')
        return statut == 200
    except Exception:   # noqa: BLE001
        return False


# ================================================================================================ installation (fil d'arrière-plan)
def _pause(secondes):
    time.sleep(secondes)


def _telecharger(url, limite):
    """Téléchargement HTTPS (GitHub seulement), présenté d'abord à la passerelle des sorties (journal ; refus en mode « local strict »)."""
    import urllib.request
    if not url.startswith('https://github.com/'):
        raise Stop('telechargement_impossible')
    from .passerelle5689 import presenter
    presenter('GET', url, controler=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote'})
    morceaux, taille = [], 0
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            if not r.geturl().startswith('https://'):
                raise Stop('telechargement_impossible')
            while True:
                bloc = r.read(1 << 20)
                if not bloc:
                    break
                taille += len(bloc)
                if taille > limite:
                    raise Stop('telechargement_impossible')
                morceaux.append(bloc)
    except OSError:
        raise Stop('telechargement_impossible') from None
    return b''.join(morceaux)


def extraire_uv(nom, donnees):
    """L'exécutable ``uv`` seul, lu dans l'archive vérifiée (aucun autre fichier écrit, aucun chemin venu de l'archive)."""
    if nom.endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(donnees)) as z:
            membres = [m for m in z.namelist() if m.split('/')[-1] == 'uv.exe']
            if len(membres) != 1:
                raise Stop('empreinte_incorrecte')
            return z.read(membres[0])
    with tarfile.open(fileobj=io.BytesIO(donnees), mode='r:gz') as t:
        membres = [m for m in t.getmembers() if m.isfile() and m.name.split('/')[-1] == 'uv']
        if len(membres) != 1:
            raise Stop('empreinte_incorrecte')
        return t.extractfile(membres[0]).read()


def installer_uv(rac):
    """uv officiel, version figée, vérifié par sa taille et son SHA-256 avant d'être écrit ; déjà présent et intègre : rien n'est téléchargé."""
    nom, taille, empreinte = archive_uv()
    cible = chemin_uv(rac)
    marque = cible.parent / 'uv.sha256'
    try:
        if cible.is_file() and marque.read_text(encoding='utf-8').strip() == hashlib.sha256(cible.read_bytes()).hexdigest() + ' ' + UV_VERSION:
            return 'saute'
    except OSError:
        pass
    donnees = _telecharger(UV_URL % (UV_VERSION, nom), taille + 1024)
    if len(donnees) != taille or hashlib.sha256(donnees).hexdigest() != empreinte:
        raise Stop('empreinte_incorrecte')
    binaire = extraire_uv(nom, donnees)
    cible.parent.mkdir(parents=True, exist_ok=True)
    tmp = cible.with_name(cible.name + '.part')
    tmp.write_bytes(binaire)
    if not WINDOWS:
        os.chmod(tmp, 0o755)
    os.replace(tmp, cible)
    marque.write_text(hashlib.sha256(binaire).hexdigest() + ' ' + UV_VERSION + '\n', encoding='utf-8')
    return 'fait'


def env_uv(rac):
    """uv confiné au dossier d'Open WebUI : ni configuration du profil, ni lien dans le profil, ni registre (Windows), ni Python du système."""
    rac = Path(rac)
    base = {k: v for k, v in os.environ.items() if not k.startswith(('UV_', 'PYTHON', 'VIRTUAL_ENV', 'CONDA'))}
    base.update({'UV_CACHE_DIR': str(rac / 'cache'), 'UV_PYTHON_INSTALL_DIR': str(rac / 'python'), 'UV_PYTHON_BIN_DIR': str(rac / 'python' / 'bin'),
                 'UV_NO_CONFIG': '1', 'UV_PYTHON_PREFERENCE': 'only-managed', 'UV_NO_PROGRESS': '1', 'UV_TOOL_DIR': str(rac / 'uv' / 'outils'),
                 'PYTHONUTF8': '1'})
    return base


def _lancer(args, env, delai, journal, cwd):
    """Commande en liste (jamais de shell), sortie dans ``installation.log`` (jamais affichée), délai borné ; rend le code de sortie."""
    with open(journal, 'ab') as log:
        log.write(('\n[%s] %s\n' % (_now(), ' '.join(str(a) for a in args))).encode('utf-8'))
        log.flush()
        try:
            r = subprocess.run([str(a) for a in args], env=env, cwd=str(cwd), stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                               timeout=delai, creationflags=NO_WINDOW, check=False)
        except subprocess.TimeoutExpired:
            raise Stop('delai_depasse') from None
        except OSError:
            raise Stop('echec_interne') from None
    return r.returncode


def _uv(rac, args, delai, erreur):
    rac = Path(rac)
    if _lancer([chemin_uv(rac), *args], env_uv(rac), delai, rac / 'installation.log', rac) != 0:
        raise Stop(erreur)


def installer_python(rac):
    _presenter_pypi('https://github.com/astral-sh/python-build-standalone/releases')
    args = ['python', 'install', PYTHON, '--no-bin'] + (['--no-registry'] if WINDOWS else [])
    _uv(rac, args, DELAIS['python'], 'installation_python_echec')


def creer_env(rac, env):
    cible = Path(rac) / env
    if cible.exists():
        _retirer(rac, cible)
    _uv(rac, ['venv', '--python', PYTHON, '--no-python-downloads', str(cible)], DELAIS['venv'], 'installation_python_echec')


def installer_paquet(rac, env, version):
    _presenter_pypi('https://pypi.org/simple/open-webui/')
    # Linux : PyTorch pour processeur seul (index de PyTorch) ; sinon PyPI ajoute les bibliothèques CUDA (mesure réelle sous Ubuntu 24.04 :
    # environnement de 7,2 Go au lieu de 1,9 Go). Windows : les paquets de PyPI sont déjà pour processeur seul.
    torche = [] if WINDOWS else ['--torch-backend', 'cpu']
    if torche:
        _presenter_pypi('https://download.pytorch.org/whl/cpu')
    # --compile-bytecode : Python compile les modules pendant l'installation (mesure réelle : sinon le premier démarrage dure plusieurs
    # minutes, et une mise à jour laisse Open WebUI arrêté pendant ce temps ; l'ancienne version tourne encore pendant l'installation)
    _uv(rac, ['pip', 'install', '--python', str(python_env(rac, env)), '--compile-bytecode', *torche, '--exclude-newer', EXCLURE_APRES, 'open-webui==' + version],
        DELAIS['pip'], 'installation_open_webui_echec')
    if not executable(rac, env).is_file():
        raise Stop('installation_open_webui_echec')
    cache = Path(rac) / 'cache'
    if cache.is_dir():   # l'environnement garde ses fichiers ; le cache de téléchargement n'est plus utile (place rendue)
        _retirer(rac, cache)


def _presenter_pypi(url):
    """Téléchargements faits par uv (processus séparé) : présentés d'abord à la passerelle (journal ; refus en mode « local strict »)."""
    from .passerelle5689 import presenter
    presenter('GET', url, controler=True)


def _retirer(rac, chemin):
    """Suppression bornée au dossier d'Open WebUI du poste (jamais un lien, jamais au-dessus)."""
    rac, chemin = Path(rac).absolute(), Path(chemin).absolute()
    if chemin == rac or rac not in chemin.parents or chemin.is_symlink():
        raise Stop('echec_interne')
    if chemin.is_dir():
        def _droits(fonction, p, _exc):   # Windows : fichiers en lecture seule de Python
            try:
                os.chmod(p, 0o700)
                fonction(p)
            except OSError:
                pass
        shutil.rmtree(chemin, onerror=_droits)
    elif chemin.exists():
        chemin.unlink()


def attendre(port, voulu=True, delai=None):
    """Attend qu'Open WebUI réponde (``voulu``) ou ne réponde plus ; ``False`` au-delà du délai."""
    fin = time.monotonic() + (delai if delai is not None else DELAIS['demarrage'])
    while time.monotonic() < fin:
        if sonde(port) == voulu:
            return True
        _pause(2)
    return False


def _jeton_session(base, courriel, mot, delai=30):
    from .openwebui_reglage56112 import Client
    statut, rep = Client(base, '', delai=delai, sans_cle=True).appel('POST', '/api/v1/auths/signin', {'email': courriel, 'password': mot})
    if statut != 200 or not isinstance(rep, dict) or not rep.get('token'):
        return None
    return rep


def identite(desk):
    """Nom et courriel du compte local : ceux de la messagerie du poste s'ils sont réglés, sinon une adresse locale."""
    mail = (desk.c.get('mail') or {})
    courriel = str(mail.get('from_address') or mail.get('username') or '').strip().lower()
    if not re.fullmatch(r'[^@\s]{1,64}@[a-z0-9.\-]{1,190}\.[a-z]{2,}', courriel) or courriel.endswith(('example.com', 'example.org', 'example.net')):
        courriel = 'axiorhub@localhost'
    nom = re.sub(r'\s+', ' ', str(mail.get('from_name') or '')).strip()[:80]
    if not nom or nom.lower() == 'cabinet exemple':
        nom = 'AxiorHub Pilote (ce poste)'
    return nom, courriel


def creer_compte(desk, base):
    """Premier compte (administrateur) pour la personne du poste ; mot de passe et clé d'API gardés chiffrés. Données gardées d'une
    installation précédente : le compte connu est repris (connexion avec le mot de passe gardé)."""
    from .openwebui_reglage56112 import Client
    state_dir = desk.c['state_dir']
    nom, courriel = identite(desk)
    ancien_courriel, ancien_mot = _secret(state_dir, 'courriel'), _secret(state_dir, 'mot-de-passe')
    rep = _jeton_session(base, ancien_courriel, ancien_mot) if ancien_courriel and ancien_mot else None
    if rep:
        courriel, mot = ancien_courriel, ancien_mot
    else:
        mot = secrets.token_urlsafe(24)
        statut, rep = Client(base, '', delai=60, sans_cle=True).appel('POST', '/api/v1/auths/signup', {'name': nom, 'email': courriel, 'password': mot})
        if statut == 403:
            raise Stop('compte_existant_inconnu')
        if statut != 200 or not isinstance(rep, dict) or not rep.get('token'):
            raise Stop('compte_refuse')
    if rep.get('role') != 'admin':
        raise Stop('compte_non_administrateur')
    session = Client(base, rep['token'], delai=30)
    statut, cle = session.appel('GET', '/api/v1/auths/api_key')
    # 5.6.121 (lot OW) : Open WebUI 0.14.0 ne rend plus une clé existante, seulement un indice (« sk-…abcd ») : sans clé entière lisible,
    # une nouvelle clé est créée (compte propre à ce poste, clé gardée chiffrée par AxiorHub seul).
    if not (statut == 200 and isinstance(cle, dict) and re.fullmatch(r'[A-Za-z0-9._\-]{8,512}', str(cle.get('api_key') or ''))):
        statut, cle = session.appel('POST', '/api/v1/auths/api_key')
    if statut != 200 or not isinstance(cle, dict) or not re.fullmatch(r'[A-Za-z0-9._\-]{8,512}', str(cle.get('api_key') or '')):
        raise Stop('compte_refuse')
    _garder(state_dir, 'courriel', courriel)
    _garder(state_dir, 'mot-de-passe', mot)
    _garder(state_dir, 'cle-api', cle['api_key'])
    _JETONS.pop(str(racine(desk)), None)
    return {'nom': nom, 'courriel': courriel}


def jeton_service_axiorhub(state_dir, auth):
    """Jeton de service du poste (celui de l'outil AxiorHub), vérifié contre l'empreinte de l'interface ; ``''`` s'il ne correspond pas."""
    p = Path(str(state_dir)).absolute().parent / 'secrets' / 'internal-api-token.secret'
    try:
        jeton = p.read_text(encoding='utf-8').strip()
    except OSError:
        return ''
    attendu = str((auth or {}).get('api_token_sha256') or '')
    if len(jeton) < 32 or not attendu or hashlib.sha256(jeton.encode('utf-8')).hexdigest() != attendu:
        return ''
    return jeton


def source_outil():
    racine_code = Path(__file__).resolve().parents[1]
    return (racine_code / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')


def entrees_locales(desk, auth):
    """Entrées du réglage complet (``openwebui_reglage56112.regler``) pour l'instance du poste."""
    from .conversations56112 import entrees_service
    e = dict(_local(entrees_service(desk)), fermer_inscription=True)
    origine = str((auth or {}).get('origin') or 'http://127.0.0.1:8769').rstrip('/')
    e['api_url'] = origine + str((auth or {}).get('prefix') or '/agent-courriel') + '/api/v1'
    e['jeton'] = jeton_service_axiorhub(desk.c['state_dir'], auth)
    e['source'] = source_outil()
    return e


def regler_local(desk, auth, journal=None):
    """Réglage complet de l'instance du poste (toutes les étapes ; l'outil seulement si le jeton de service du poste est vérifié)."""
    from . import openwebui_reglage56112 as R
    rac = racine(desk)
    etat = lire_etat(rac)
    cle = _secret(desk.c['state_dir'], 'cle-api')
    if not etat['installe'] or not cle:
        raise Stop('non_installe')
    e = entrees_locales(desk, auth)
    etapes = tuple(x for x in R.ETAPES if x != 'outil' or e['jeton'])
    try:
        res = R.regler(R.Client(adresse_de(etat['port']), cle, delai=120), e, etapes, journal=journal)
    except R.ErreurOpenWebUI:
        raise Stop('reglage_echec') from None
    if not e['jeton']:
        res.insert(0, {'etape': 'outil', 'etat': 'echec', 'detail': 'Jeton de service du poste introuvable ou différent : outil AxiorHub non installé.'})
    ecrire_etat(rac, reglage={'le': _now(), 'etapes': {r['etape']: r['etat'] for r in res}})
    try:   # empreinte de la synchronisation automatique (conversations56112) : pas de second réglage aussitôt
        from .conversations56112 import EMPREINTE, _empreinte
        desk.setting(EMPREINTE, {'empreinte': _empreinte(e), 'at': desk.now(), 'echecs': [r['etape'] for r in res if r['etat'] == 'echec']})
    except Exception:   # noqa: BLE001
        pass
    return res


# ------------------------------------------------------------------------------------------------ tâche et étapes
def tache(rac):
    t = _TACHE if _TACHE.get('racine') == str(rac) else None
    if not t:
        return {'en_cours': False, 'action': '', 'etapes': [], 'erreur': '', 'message': ''}
    return {'en_cours': bool(t['en_cours']), 'action': t['action'], 'etapes': [dict(x) for x in t['etapes']], 'erreur': t['erreur'],
            'message': MESSAGES.get(t['erreur'], '') if t['erreur'] else '',
            'duree': round((t['fin'] or time.monotonic()) - t['debut'], 1) if t['debut'] else 0}


def _debut(rac, action, etapes):
    _TACHE.update({'en_cours': True, 'action': action, 'etapes': [{'id': x, 'etat': 'attente', 'duree': 0} for x in etapes], 'erreur': '',
                   'racine': str(rac), 'debut': time.monotonic(), 'fin': 0.0})


def _etape(ident, etat_, duree=None):
    for x in _TACHE['etapes']:
        if x['id'] == ident:
            x['etat'] = etat_
            if duree is not None:
                x['duree'] = round(duree, 1)


def _executer(etapes, fonctions):
    for ident in etapes:
        _etape(ident, 'en_cours')
        t0 = time.monotonic()
        try:
            r = fonctions[ident]()
        except Stop as ex:
            _etape(ident, 'echec', time.monotonic() - t0)
            raise Stop(str(ex).split(':')[0]) from None
        _etape(ident, 'saute' if r == 'saute' else 'fait', time.monotonic() - t0)


def _desk(config):
    from .desk import Desk
    return Desk(config)


def _installer(ctx):
    config, auth = ctx['config'], ctx['auth']
    rac = racine_de(config['state_dir'])
    rac.mkdir(parents=True, exist_ok=True)
    env = nom_env(VERSION)
    mesures = ctx.setdefault('mesures', {})

    def espace():
        if shutil.disk_usage(str(rac)).free < ESPACE_MIN:
            raise Stop('espace_insuffisant')

    def uv():
        return installer_uv(rac)

    def python():
        installer_python(rac)

    def environnement():
        creer_env(rac, env)

    def paquet():
        t0 = time.monotonic()
        installer_paquet(rac, env, VERSION)
        mesures['paquet_s'] = round(time.monotonic() - t0, 1)

    def demarrage():
        etat = lire_etat(rac)
        port = etat['port'] if etat['port'] in PORTS and _port_libre(etat['port']) else choisir_port()
        cle_secrete(config['state_dir'])
        from .passerelle5689 import presenter
        presenter('GET', 'https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2', controler=True)   # modèle téléchargé par Open WebUI
        ecrire_etat(rac, installe=True, version=VERSION, env=env, port=port, choix='poste', service='marche',
                    generation=int(etat.get('generation') or 0) + 1, installe_le=_now(), donnees_gardees=False)
        t0 = time.monotonic()
        if not attendre(port):
            raise Stop('demarrage_trop_long')
        mesures['premier_demarrage_s'] = round(time.monotonic() - t0, 1)
        ctx['port'] = port

    def compte():
        d = _desk(config)
        try:
            ecrire_etat(rac, compte=creer_compte(d, adresse_de(lire_etat(rac)['port'])))
        finally:
            d.db.close()

    def reglage():
        d = _desk(config)
        try:
            res = regler_local(d, auth)
        finally:
            d.db.close()
        ctx['reglage'] = {r['etape']: r['etat'] for r in res}
    _executer(ETAPES_INSTALLATION, {'espace': espace, 'uv': uv, 'python': python, 'environnement': environnement, 'open_webui': paquet,
                                    'demarrage': demarrage, 'compte': compte, 'reglage': reglage})
    mesures['taille_mo'] = taille_mo(rac)


def taille_mo(rac):
    total = 0
    for base, _dossiers, fichiers in os.walk(str(rac), followlinks=False):
        for nom in fichiers:
            try:
                total += os.lstat(os.path.join(base, nom)).st_size
            except OSError:
                pass
    return round(total / 2 ** 20)


def _sauvegarder_base(rac, version):
    """Copie cohérente de la base d'Open WebUI (instance arrêtée), jamais effacée seule ; ``None`` s'il n'y a pas de base."""
    import sqlite3
    source = Path(rac) / 'donnees' / 'webui.db'
    if not source.is_file():
        return None
    dossier = Path(rac) / 'sauvegardes'
    dossier.mkdir(parents=True, exist_ok=True)
    cible = dossier / ('webui-avant-%s-%s.db' % (re.sub(r'[^0-9A-Za-z.]', '-', version), datetime.now().strftime('%Y%m%d-%H%M%S')))
    src = sqlite3.connect(str(source))
    try:
        dst = sqlite3.connect(str(cible))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    return cible


def _copier_base(source, cible):
    """Copie cohérente d'une base SQLite par ``sqlite3`` (jamais une copie de fichier brute)."""
    import sqlite3
    src = sqlite3.connect(str(source))
    try:
        dst = sqlite3.connect(str(cible))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _restaurer_base(rac, copie):
    import sqlite3
    if not copie:
        return
    cible = Path(rac) / 'donnees' / 'webui.db'
    src = sqlite3.connect(str(copie))
    try:
        dst = sqlite3.connect(str(cible))
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _mettre_a_jour(ctx):
    """Nouvel environnement à côté ; base sauvegardée ; nouvelle version démarrée ; échec : retour automatique (environnement et base)."""
    config, auth, version = ctx['config'], ctx['auth'], ctx['version']
    rac = racine_de(config['state_dir'])
    avant = lire_etat(rac)
    nouveau = nom_env(version)
    if nouveau == avant['env']:
        nouveau += '-' + datetime.now().strftime('%Y%m%d%H%M%S')
    copie = {}

    def environnement():
        installer_uv(rac)
        installer_python(rac)
        creer_env(rac, nouveau)

    def paquet():
        installer_paquet(rac, nouveau, version)

    def sauvegarde():
        ecrire_etat(rac, service='arret')
        if not attendre(avant['port'], voulu=False, delai=DELAIS['arret']):
            ecrire_etat(rac, service='marche')
            raise Stop('delai_depasse')
        copie['base'] = _sauvegarder_base(rac, avant['version'])

    def demarrage():
        ecrire_etat(rac, env=nouveau, version=version, service='marche', generation=int(lire_etat(rac)['generation']) + 1)
        if attendre(lire_etat(rac)['port']):
            return
        ecrire_etat(rac, service='arret')                       # retour automatique : ancienne version, ancienne base
        attendre(lire_etat(rac)['port'], voulu=False, delai=DELAIS['arret'])
        _restaurer_base(rac, copie.get('base'))
        ecrire_etat(rac, env=avant['env'], version=avant['version'], service='marche', generation=int(lire_etat(rac)['generation']) + 1)
        attendre(lire_etat(rac)['port'])
        _retirer(rac, rac / nouveau)
        raise Stop('mise_a_jour_annulee')

    def reglage():
        d = _desk(config)
        try:
            regler_local(d, auth)
        finally:
            d.db.close()

    def nettoyage():
        if avant['env'] and avant['env'] != nouveau and (rac / avant['env']).exists():
            _retirer(rac, rac / avant['env'])
            return 'fait'
        return 'saute'
    _executer(ETAPES_MISE_A_JOUR, {'environnement': environnement, 'open_webui': paquet, 'sauvegarde': sauvegarde, 'demarrage': demarrage,
                                   'reglage': reglage, 'nettoyage': nettoyage})


def exporter(desk):
    """Conversations du compte local (``/api/v1/chats/all``) : liste JSON, telle qu'Open WebUI la rend (réimportable dans Open WebUI)."""
    from .openwebui_reglage56112 import Client
    etat = lire_etat(racine(desk))
    cle = _secret(desk.c['state_dir'], 'cle-api')
    if not etat['installe'] or not cle:
        raise Stop('non_installe')
    statut, corps = Client(adresse_de(etat['port']), cle, delai=120).appel('GET', '/api/v1/chats/all')
    if statut != 200:
        raise Stop('openwebui_arrete')
    return corps if isinstance(corps, list) else []


def dossier_exports(state_dir):
    return Path(str(state_dir)).absolute().parent / EXPORTS


def _desinstaller(ctx):
    config, supprimer = ctx['config'], bool(ctx.get('supprimer_donnees'))
    state_dir = config['state_dir']
    rac = racine_de(state_dir)
    avant = lire_etat(rac)

    def export():
        if not supprimer:
            return 'saute'
        d = _desk(config)
        try:
            conversations = exporter(d)
        except Stop:
            if (rac / 'donnees' / 'webui.db').is_file():   # instance arrêtée : la base elle-même est copiée à côté des exports
                cible = dossier_exports(state_dir)
                cible.mkdir(parents=True, exist_ok=True)
                _copier_base(rac / 'donnees' / 'webui.db', cible / ('webui-%s.db' % datetime.now().strftime('%Y%m%d-%H%M%S')))
                return 'fait'
            return 'saute'
        finally:
            d.db.close()
        cible = dossier_exports(state_dir)
        cible.mkdir(parents=True, exist_ok=True)
        fichier = cible / ('conversations-%s.json' % datetime.now().strftime('%Y%m%d-%H%M%S'))
        fichier.write_text(json.dumps(conversations, ensure_ascii=False, indent=1), encoding='utf-8')
        ctx['export'] = str(fichier)
        return 'fait'

    def arret():
        ecrire_etat(rac, service='arret', choix='serveur')
        if avant['port'] in PORTS and not attendre(avant['port'], voulu=False, delai=DELAIS['arret']):
            raise Stop('delai_depasse')

    def programmes():
        for nom in os.listdir(str(rac)):
            if nom in ('uv', 'python', 'cache') or nom.startswith('env-'):
                _retirer(rac, rac / nom)
        ecrire_etat(rac, installe=False, env='', version='', donnees_gardees=not supprimer)

    def donnees():
        if not supprimer:
            return 'saute'
        for nom in os.listdir(str(rac)):
            if nom in ('donnees', 'sauvegardes', 'installation.log') or nom.startswith('.etat-'):
                _retirer(rac, rac / nom)
        for nom in ('courriel', 'mot-de-passe', 'cle-api', 'webui-secret-key'):   # données retirées : leurs secrets aussi
            p = coffre(state_dir) / (nom + '.secret')
            if p.is_file():
                p.unlink()
        _retirer(rac, rac / 'etat.json')
        try:
            rac.rmdir()
        except OSError:
            pass
    _executer(ETAPES_DESINSTALLATION, {'export': export, 'arret': arret, 'programmes': programmes, 'donnees': donnees})
    _JETONS.pop(str(rac), None)


def _fil(action, ctx, owner):
    audit, detail = 'openwebui_poste56114_%s_termine' % action, {}
    try:
        {'installation': _installer, 'mise_a_jour': _mettre_a_jour, 'desinstallation': _desinstaller}[action](ctx)
        detail = {'duree': round(time.monotonic() - _TACHE['debut'], 1), 'mesures': ctx.get('mesures') or {}, 'reglage': ctx.get('reglage') or {}}
    except Stop as ex:
        _TACHE['erreur'] = str(ex).split(':')[0]
        etape = next((x['id'] for x in _TACHE['etapes'] if x['etat'] == 'echec'), '')
        audit, detail = 'openwebui_poste56114_%s_echec' % action, {'etape': etape, 'motif': _TACHE['erreur']}
    except Exception:   # noqa: BLE001 — jamais de fil mort silencieux : l'échec est dit dans la carte
        _TACHE['erreur'] = 'echec_interne'
        for x in _TACHE['etapes']:
            if x['etat'] == 'en_cours':
                x['etat'] = 'echec'
        audit, detail = 'openwebui_poste56114_%s_echec' % action, {'motif': 'echec_interne'}
        try:
            import traceback
            with open(racine_de(ctx['config']['state_dir']) / 'installation.log', 'a', encoding='utf-8') as f:
                f.write(traceback.format_exc())
        except OSError:
            pass
    finally:
        _TACHE['en_cours'] = False
        _TACHE['fin'] = time.monotonic()
        _VERROU.release()
    try:
        d = _desk(ctx['config'])
        try:
            d.audit(audit, dict(detail, auteur=str(owner)[:120]))
        finally:
            d.db.close()
    except Exception:   # noqa: BLE001
        pass


def lancer(action, config, auth, owner='cabinet', **options):
    if not _VERROU.acquire(blocking=False):
        raise Stop('tache_en_cours')
    etapes = {'installation': ETAPES_INSTALLATION, 'mise_a_jour': ETAPES_MISE_A_JOUR, 'desinstallation': ETAPES_DESINSTALLATION}[action]
    _debut(racine_de(config['state_dir']), action, etapes)
    ctx = dict(options, config=dict(config), auth={k: (auth or {}).get(k) for k in ('origin', 'prefix', 'poste', 'api_token_sha256')})
    try:
        fil = threading.Thread(target=_fil, args=(action, ctx, owner), daemon=True, name='openwebui-poste56114-' + action)
        _TACHE['fil'] = fil
        fil.start()
    except Exception:   # noqa: BLE001
        _TACHE['en_cours'] = False
        _VERROU.release()
        raise Stop('echec_interne') from None
    return fil


# ================================================================================================ connexion automatique dans le cadre
def jeton_cadre(config):
    """Jeton de session Open WebUI du compte local (connexion avec le mot de passe gardé), gardé en mémoire jusqu'à une heure avant son
    expiration ; ``''`` si l'instance n'est pas choisie, pas prête ou refuse."""
    base = origine_cadre(config)
    if not base:
        return ''
    rac = str(racine_de(config['state_dir']))
    memo = _JETONS.get(rac)
    if memo and memo[0] == base and memo[2] > time.time() + 3600:
        return memo[1]
    courriel, mot = _secret(config['state_dir'], 'courriel'), _secret(config['state_dir'], 'mot-de-passe')
    if not courriel or not mot:
        return ''
    try:
        rep = _jeton_session(base, courriel, mot, delai=5)   # la page ne l'attend jamais longtemps
    except Exception:   # noqa: BLE001 — Open WebUI arrêté ou en démarrage : la page s'affiche sans connexion automatique
        rep = None
    if not rep or not re.fullmatch(r'[A-Za-z0-9._\-]{20,4096}', str(rep['token'])):
        return ''
    expire = int(rep.get('expires_at') or 0) or int(time.time()) + 24 * 3600
    _JETONS[rac] = (base, rep['token'], expire)
    return rep['token']


def cookie_cadre(config):
    """En-tête ``Set-Cookie`` de la page Conversations IA (instance du poste choisie) : cookie ``token`` de l'hôte 127.0.0.1 (les cookies ne
    distinguent pas les ports), lu par la page de connexion d'Open WebUI ; ``SameSite=Strict`` (même site), durée de la session, sans
    ``HttpOnly`` (Open WebUI le lit dans la page, comme après une connexion SSO). ``''`` si rien à poser."""
    jeton = jeton_cadre(config)
    if not jeton:
        return ''
    memo = _JETONS.get(str(racine_de(config['state_dir'])))
    duree = max(60, min(7 * 24 * 3600, int((memo[2] if memo else time.time() + 3600) - time.time())))
    return 'token=%s; Path=/; Max-Age=%d; SameSite=Strict' % (jeton, duree)


def tester(desk, env=None):
    """« Tester l'affichage » pour l'instance du poste : elle répond, et sa politique d'affichage accepte l'origine d'AxiorHub."""
    import http.client
    etat = lire_etat(racine(desk))
    port = int(etat.get('port') or 0)
    moi = ''
    try:
        from .talk5643 import axiorhub_origin
        moi = axiorhub_origin(env) or ''
    except Exception:   # noqa: BLE001
        pass
    politique, statut = '', 'connexion_impossible'
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=10)
    try:
        conn.request('GET', '/', headers={'User-Agent': 'AxiorHub-Pilote'})
        r = conn.getresponse()
        politique = r.getheader('Content-Security-Policy') or ''
        statut = 'joignable' if r.status < 500 else 'http_%d' % r.status
    except (OSError, http.client.HTTPException):
        pass
    finally:
        conn.close()
    if statut != 'joignable':
        message = 'Open WebUI de ce poste ne répond pas (%s) : il démarre peut-être encore (une à deux minutes) ; sinon voir journaux/openwebui.log.' % statut
        bloque = False
    else:
        ancetres = re.search(r'frame-ancestors([^;]*)', politique)
        bloque = bool(ancetres) and bool(moi) and moi not in ancetres.group(1)
        message = ('Open WebUI de ce poste (%s) refuse d’être affiché dans cette page : redémarrez AxiorHub pour qu’il reprenne la bonne règle.' % adresse_de(port)
                   if bloque else 'Affichage autorisé : Open WebUI de ce poste (%s) accepte cette page ; connexion automatique.' % adresse_de(port))
    return {'statut': statut, 'bloque': bloque, 'regle': 'frame-ancestors' if politique else '', 'formulaire_connexion': True, 'x_frame_options': '',
            'frame_ancestors': politique, 'origine': moi, 'conseil': '', 'message': message, 'noreload': True, 'poste': True}


# ================================================================================================ routes /api440/m56114/openwebui-poste/*
def est_poste(auth):
    from .documents56110 import est_poste as _est
    return _est(auth)


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):] if reste.startswith(PREFIXE) else ''
    if role != 'administrateur':
        return False
    if method in ('GET', 'HEAD') and reste in LECTURES:
        return True
    return method == 'POST' and reste in ECRITURES


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def message(code):
    return MESSAGES.get(code) or code.replace('_', ' ')


def etat(desk, auth, sonder=True):
    rac = racine(desk)
    s = lire_etat(rac)
    out = {'poste': est_poste(auth), 'version_livree': VERSION, 'installe': s['installe'], 'version': s['version'], 'choix': s['choix'],
           'port': s['port'], 'adresse': adresse_de(s['port']) if s['port'] in PORTS else '', 'emplacement': str(rac),
           'compte': {'courriel': str((s.get('compte') or {}).get('courriel') or '')}, 'reglage': s.get('reglage') or {},
           'donnees_gardees': bool(s.get('donnees_gardees')), 'tache': tache(rac)}
    out['en_marche'] = bool(sonder and s['installe'] and s['port'] in PORTS and sonde(s['port']))
    return out


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    brut = str(name)
    reste = brut.split('?', 1)[0][len(PREFIXE):].strip('/')
    if (reste not in LECTURES or method != 'GET') and (reste not in ECRITURES or method != 'POST'):
        return _json({'error': 'introuvable', 'message': MESSAGES['introuvable']}, STATUTS['introuvable'])
    if not allowed(role, method, PREFIXE + reste):
        return _json({'error': 'role_insuffisant', 'message': MESSAGES['role_insuffisant']}, STATUTS['role_insuffisant'])
    if not est_poste(auth):
        return _json({'error': 'reserve_au_poste', 'message': MESSAGES['reserve_au_poste']}, STATUTS['reserve_au_poste'])
    try:
        if method == 'GET':
            if reste == 'export':
                conversations = exporter(desk)
                desk.audit('openwebui_poste56114_export', {'conversations': len(conversations), 'auteur': owner})
                nom = 'conversations-open-webui-%s.json' % datetime.now().strftime('%Y%m%d-%H%M%S')
                return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(conversations, ensure_ascii=False, indent=1),
                        'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'attachment; filename="%s"' % nom)]}
            seule_tache = 'tache=1' in (brut.split('?', 1)[1] if '?' in brut else '') or str((args or {}).get('tache') or '') == '1'
            return _json(etat(desk, auth, sonder=not seule_tache))
        if int(env.get('CONTENT_LENGTH') or 0) > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        return _json(ecrire(desk, owner, reste, data, auth))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request'))


def _vrai(v):
    return v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')


def ecrire(desk, owner, action, d, auth):
    rac = racine(desk)
    s = lire_etat(rac)
    if _TACHE['en_cours'] and action in ('installer', 'mettre_a_jour', 'desinstaller', 'regler', 'choisir'):
        raise Stop('tache_en_cours')
    if action == 'installer':
        if not _vrai(d.get('confirme')):
            raise Stop('confirmation_requise')
        lancer('installation', desk.c, auth, owner)
        desk.audit('openwebui_poste56114_installation_demandee', {'version': VERSION, 'emplacement': str(rac), 'auteur': owner})
        return {'message': 'Installation lancée : suivez les étapes ci-dessous.'}
    if action == 'choisir':
        choix = str(d.get('choix') or '')
        if choix not in ('serveur', 'poste'):
            raise Stop('choix_invalide')
        if choix == 'poste' and not s['installe']:
            raise Stop('non_installe')
        ecrire_etat(rac, choix=choix, service='marche')
        desk.audit('openwebui_poste56114_choix', {'choix': choix, 'auteur': owner})
        return {'message': 'Conversations IA : Open WebUI de ce poste (démarrage en une à deux minutes).' if choix == 'poste'
                else 'Conversations IA : Open WebUI du cabinet (serveur). Les conversations de ce poste restent gardées.'}
    if not s['installe']:
        raise Stop('non_installe')
    if action == 'regler':
        if not sonde(s['port']):
            raise Stop('openwebui_arrete')
        res = regler_local(desk, auth)
        echecs = [r for r in res if r['etat'] == 'echec']
        desk.audit('openwebui_poste56114_reglage', {'etapes': {r['etape']: r['etat'] for r in res}})
        return {'message': 'Open WebUI de ce poste réglé par AxiorHub.' if not echecs else
                'Réglage partiel : ' + ' ; '.join(r['detail'] for r in echecs)}
    if action == 'mettre_a_jour':
        version = VERSION
        if s['version'] == version:
            raise Stop('deja_a_jour')
        lancer('mise_a_jour', desk.c, auth, owner, version=version)
        desk.audit('openwebui_poste56114_mise_a_jour_demandee', {'de': s['version'], 'vers': version, 'auteur': owner})
        return {'message': 'Mise à jour lancée : la version actuelle est gardée jusqu’à ce que la nouvelle démarre.'}
    if action == 'desinstaller':
        if not _vrai(d.get('confirme')):
            raise Stop('confirmation_requise')
        supprimer = _vrai(d.get('supprimer_donnees'))
        lancer('desinstallation', desk.c, auth, owner, supprimer_donnees=supprimer)
        desk.audit('openwebui_poste56114_desinstallation_demandee', {'supprimer_donnees': supprimer, 'auteur': owner})
        return {'message': 'Désinstallation lancée.' + ('' if supprimer else ' Les conversations et réglages de ce poste sont gardés.')}
    # mot_de_passe : compte local de la personne du poste, montré à l'administrateur du poste qui le demande (audit sans le mot de passe)
    courriel, mot = _secret(desk.c['state_dir'], 'courriel'), _secret(desk.c['state_dir'], 'mot-de-passe')
    if not mot:
        raise Stop('non_installe')
    desk.audit('openwebui_poste56114_mot_de_passe_montre', {'auteur': owner})
    return {'message': 'Open WebUI de ce poste (%s) — identifiant : %s ; mot de passe : %s' % (adresse_de(s['port']), courriel, mot), 'noreload': True}


# ================================================================================================ présentation (Paramètres › Open WebUI)
def _etapes_html(t):
    lignes = []
    for x in t['etapes']:
        etats = ''.join('<span data-pour="%s"%s>%s</span>' % (k, '' if k == x['etat'] else ' hidden', e(v)) for k, v in ETATS_ETAPE.items())
        lignes.append('<li data-etape="%s" data-etat="%s"><span class="ds110-libelle">%s</span> <span class="ds110-statut">%s</span></li>' % (
            e(x['id']), e(x['etat']), e(LIBELLES_ETAPES.get(x['id'], x['id'])), etats))
    titres = {'installation': ('Installation en cours…', 'Installation terminée.'), 'mise_a_jour': ('Mise à jour en cours…', 'Mise à jour terminée.'),
              'desinstallation': ('Désinstallation en cours…', 'Désinstallation terminée.')}.get(t['action'], ('En cours…', 'Terminé.'))
    tete = titres[0] if t['en_cours'] else ('Échec.' if t['erreur'] else titres[1])
    h = '<div class="ds110-tache" data-owp114-tache%s role="status" aria-live="polite"><p><strong>%s</strong></p><ol class="ds110-etapes">%s</ol>' % (
        ' data-en-cours="1"' if t['en_cours'] else '', e(tete), ''.join(lignes))
    if not t['en_cours'] and t['erreur']:
        h += '<p class="ax-alert">%s</p>' % e(t['message'])
    return h + '</div>'


def _formulaire(action, libelle, corps='', ghost=True, confirm='', noreload=False):
    return ('<form class="m5-form ds110-inline" data-api="%s%s"%s%s>%s<button class="ax-btn%s" type="submit">%s</button>'
            '<p role="status" class="m5-status"></p></form>') % (PREFIXE, action, '' if noreload else ' data-reload',
                                                                 (' data-confirm="%s"' % e(confirm)) if confirm else '', corps, ' ghost' if ghost else '', e(libelle))


def carte_html(desk, prefix, auth, role):
    """Carte « Open WebUI sur ce poste » : poste et administrateur seulement ; chaîne vide sur un serveur du cabinet."""
    if role != 'administrateur' or not est_poste(auth):
        return ''
    s = etat(desk, auth)
    t = s['tache']
    h = ['<section class="ds110-carte" id="openwebui-poste56114" aria-labelledby="owp114-titre"><h3 id="owp114-titre">Open WebUI sur ce poste</h3>'
         '<p>Open WebUI peut tourner sur cet ordinateur, à côté d’AxiorHub : la page « Conversations IA » l’affiche alors sans réglage '
         'd’affichage, son outil lit les données de ce poste (courriels, dossiers, notes) et les modèles restent ceux du poste ou du serveur. '
         'Open WebUI est un logiciel distinct, sous sa propre licence ; son nom et son logo restent les siens.</p>']
    serveur = s['choix'] != 'poste' or not s['installe']
    mac = plateforme()[0] == 'macos'   # 5.6.117 (lot M)
    h.append('<form class="m5-form" data-api="%schoisir" data-reload><fieldset><legend>Conversations IA de ce poste</legend>'
             '<label class="ds110-case"><input type="radio" name="choix" value="serveur"%s> Open WebUI du cabinet (serveur)</label>'
             '<label class="ds110-case"><input type="radio" name="choix" value="poste"%s%s> Open WebUI de ce poste%s</label></fieldset>'
             '<button class="ax-btn ghost" type="submit"%s>Enregistrer le choix</button><p role="status" class="m5-status"></p></form>' % (
                 PREFIXE, ' checked' if serveur else '', '' if serveur else ' checked', '' if s['installe'] else ' disabled',
                 '' if s['installe'] else (' (non proposé sous macOS)' if mac else ' (à installer d’abord)'), ' disabled' if t['en_cours'] else ''))
    if t['etapes']:
        h.append(_etapes_html(t))
    if s['installe']:
        lignes = ['<li>Version : <strong>Open WebUI %s</strong>%s</li>' % (e(s['version']), '' if s['version'] == VERSION else ' (version livrée avec AxiorHub : %s)' % e(VERSION)),
                  '<li>Adresse : <code>%s</code> (cet ordinateur seulement) — %s</li>' % (e(s['adresse']), 'en marche' if s['en_marche'] else
                                                                                             ('arrêté (Open WebUI du cabinet choisi)' if s['choix'] != 'poste' else 'ne répond pas encore (démarrage ou arrêt)')),
                  '<li>Emplacement : <code>%s</code></li>' % e(s['emplacement'])]
        if s['compte']['courriel']:
            lignes.append('<li>Compte local : <code>%s</code> (administrateur ; mot de passe et clé gardés chiffrés ; connexion automatique dans « Conversations IA »)</li>' % e(s['compte']['courriel']))
        if s['reglage'].get('le'):
            echecs = [k for k, v in (s['reglage'].get('etapes') or {}).items() if v == 'echec']
            lignes.append('<li>Dernier réglage par AxiorHub : %s UTC%s</li>' % (e(str(s['reglage']['le'])[:16].replace('T', ' ')),
                                                                              (' — en échec : ' + e(', '.join(echecs))) if echecs else ''))
        h.append('<ul class="ds110-etat">%s</ul>' % ''.join(lignes))
        if not t['en_cours']:
            actions = [_formulaire('regler', 'Régler à nouveau'), _formulaire('mot_de_passe', 'Afficher le mot de passe', noreload=True),
                       '<a class="ax-btn ghost" href="%s" download>Exporter les conversations (JSON)</a>' % e(prefix + '/api440/' + PREFIXE + 'export', quote=True)]
            if s['version'] != VERSION:
                actions.insert(0, _formulaire('mettre_a_jour', 'Mettre à jour vers Open WebUI ' + VERSION, ghost=False,
                                              confirm='Mettre à jour Open WebUI de ce poste vers %s ? La version actuelle est gardée jusqu’à ce que la '
                                                      'nouvelle démarre ; sinon, retour automatique.' % VERSION))
            h.append('<div class="ds110-actions">%s</div>' % ''.join(actions))
            h.append('<details class="owp114-desinstaller"><summary>Désinstaller Open WebUI de ce poste…</summary>'
                     '<p>Exportez d’abord vos conversations (bouton « Exporter les conversations » ci-dessus). Les programmes (2,3 à 3 Go) sont retirés ; '
                     'vos conversations et réglages restent sur ce poste, sauf si vous cochez la case ci-dessous (ils sont alors exportés d’abord dans <code>%s</code>).</p>%s</details>' % (
                         e(str(dossier_exports(desk.c['state_dir']))),
                         _formulaire('desinstaller', 'Désinstaller', '<input type="hidden" name="confirme" value="1"><label class="ds110-case"><input type="checkbox" '
                                     'name="supprimer_donnees" value="1"> Supprimer aussi les conversations et réglages d’Open WebUI de ce poste</label>',
                                     confirm='Désinstaller Open WebUI de ce poste ? Rien n’est supprimé des conversations sans la case cochée.')))
    elif mac:   # 5.6.117 (lot M) : fonction sans équivalent macOS, dite à l'écran (aucun bouton d'installation)
        from .macos56117 import message_sans_equivalent
        h.append('<p class="d51-warn" id="owp114-macos">%s</p>' % e(message_sans_equivalent('openwebui_poste')))
    elif not t['en_cours']:
        gardees = ('<p class="ax-muted">Les conversations et réglages d’une installation précédente sont gardés dans ce dossier : ils seront repris.</p>'
                   if s['donnees_gardees'] else '')
        h.append('<details class="owp114-installer"><summary class="ax-btn">Installer Open WebUI sur ce poste</summary>'
                 '<p>Avant d’installer :</p><ul class="ds110-etat">'
                 '<li>Taille sur le disque : %s.</li><li>Durée : %s ; premier démarrage : %s.</li><li>Mémoire : %s.</li>'
                 '<li>Emplacement : <code>%s</code> (votre profil ; rien dans l’application elle-même).</li>'
                 '<li>Téléchargements : outil uv %s et Python %s (GitHub, empreintes vérifiées), Open WebUI %s et ses dépendances (PyPI ; sous '
                 'Ubuntu, PyTorch pour processeur seul depuis download.pytorch.org), '
                 'modèles de recherche documentaire et de dictée d’Open WebUI (Hugging Face, au premier démarrage). Aucune donnée du cabinet n’est envoyée.</li>'
                 '<li>Open WebUI écoute sur cet ordinateur seulement (127.0.0.1) et démarre avec AxiorHub.</li></ul>%s%s</details>' % (
                     e(ANNONCE['disque']), e(ANNONCE['duree']), e(ANNONCE['premier']), e(ANNONCE['memoire']), e(str(s['emplacement'])),
                     e(UV_VERSION), e(PYTHON), e(VERSION), gardees,
                     _formulaire('installer', 'Confirmer l’installation', '<input type="hidden" name="confirme" value="1">', ghost=False)))
    h.append('</section>')
    return ''.join(h)


def statiques():
    return {'/static/v56114-openwebui-poste.js': 'text/javascript'}

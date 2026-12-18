#!/usr/bin/env python3
"""5.6.124 (lot 5) : lanceur ROOT de PolyTalk (traduction parole vers parole, PolyTalkIO/polytalk, AGPL-3.0) sur le serveur installé par
paquet, piloté par des boutons de Paramètres › IA et automatisations › « Traduction en direct » — aucune commande à taper, plus de dépôt
cloné à la main. Même modèle que ``configure-fonoster-serveur.py`` (5.6.120, lot FO) et ``configure-searxng-serveur.py`` (5.6.121, lot SX) :
l'interface (compte ``axiorhub-mail``, sans droits root) dépose une demande ``/var/lib/axiorhub-mail-agent/polytalk-serveur/demande.json`` ;
``axiorhub-polytalk-demande.path`` lance ce script en root, copié hors du dossier du code
(``/usr/local/lib/axiorhub-mail-agent/configure-polytalk-serveur.py``, avec ``install-polytalk.py`` dont il reprend les fonctions). Il ne
retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien télécharger ni changer : Docker, Docker Compose 2.24.4 ou plus, Ollama
  joignable sur le serveur et modèles présents, espace disque, mémoire, carte graphique facultative, port libre, version figée et empreinte
  attendue de l'archive), ``installer``, ``configurer`` (modèle Ollama, port), ``demarrer``, ``arreter``, ``mettre_a_jour``,
  ``desinstaller`` ;
- paramètres typés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), modèle (nom d'un modèle
  Ollama), port (9100 à 9119), ``supprimer_donnees`` (case à cocher). Tout autre champ (commande, chemin, adresse, image) est ignoré.

**Configuration fermée, reprise d'``install-polytalk.py``** (importé, rien n'est recopié) : surcharge Docker Compose qui publie PolyTalk sur
127.0.0.1 seulement, retire la publication des services internes, force la transcription et la synthèse sur les services locaux, traduit par
l'Ollama du serveur, éteint le contexte visuel, garde l'audio en mémoire (tmpfs) ; ``config.yaml`` avec ``save_media: false`` ; réseaux
fermés (réseau interne sans sortie, pont vers le serveur sans traduction d'adresse) ; démarrage de préparation au premier lancement seulement,
pour télécharger les modèles de reconnaissance et de voix avant toute activation. L'état lu par AxiorHub reste
``/etc/axiorhub-mail-agent/polytalk.json`` (port, révision, modèle), écrit comme par la commande manuelle.

**Version figée.** PolyTalk CE ``v0.4.0-ce`` (publiée le 2026-07-06, dernière étiquette du dépôt officiel au 2026-12-18), révision
``2aeadfde…`` relevée par l'API de GitHub ; archive des sources de l'étiquette téléchargée à l'installation (hôtes de GitHub seulement,
redirections comprises), son empreinte SHA-256 comparée à ``EMPREINTE_ARCHIVE`` figée ici. **Cette empreinte n'est pas encore relevée** :
elle le sera au premier téléchargement contrôlé (qualification) ; tant qu'elle est vide, toute installation est refusée
(``empreinte_non_figee``). Les images de base des Dockerfile de PolyTalk (``IMAGES_DE_BASE``) ne sont pas figées par empreinte, ni par
PolyTalk ni par ``install-polytalk.py`` : c'est écrit au récapitulatif et dans ``RESTE_A_QUALIFIER``.

**Non qualifié (``QUALIFIE = False``).** Rien de ceci n'a été essayé sur un vrai serveur ; tant que ``QUALIFIE`` est faux, toute demande est
refusée (``polytalk_non_qualifie``) et la carte affiche « Bientôt disponible », sans bouton. Les fonctions sont pures (système injecté) :
les essais les exercent sur une machine simulée (faux ``docker``, faux ``ss``, archive fictive), sans jamais lancer ce script en root ni
rien télécharger.

    python3 configure-polytalk-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-polytalk-demande.service)
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/polytalk-serveur')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/polytalk-serveur.json')
CACHE = PurePosixPath('/var/cache/axiorhub-polytalk')
HOME = PurePosixPath('/opt/axiorhub-polytalk')
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py et les autres lanceurs
SERVICE = 'axiorhub-mail'
VERSION_POLYTALK = 'v0.4.0-ce'
REVISION = '2aeadfdeabf3f05388fcf0ef4e1d79f324fabdbc'        # commit de l'étiquette v0.4.0-ce (API de GitHub, relevé du 2026-12-18)
PUBLIEE_LE = '2026-07-06'
ARCHIVE_URL = 'https://github.com/PolyTalkIO/polytalk/archive/refs/tags/%s.tar.gz' % VERSION_POLYTALK
HOTES_ARCHIVE = ('github.com', 'codeload.github.com')
# 5.6.124 (lot 5) : À RELEVER À LA QUALIFICATION — SHA-256 de l'archive ARCHIVE_URL (GitHub n'en publie pas pour les archives des sources).
# Tant que cette constante est vide, l'installation est refusée (« empreinte_non_figee »), même si QUALIFIE devenait vrai.
EMPREINTE_ARCHIVE = ''
LICENCE = 'AGPL-3.0 (PolyTalk CE, logiciel libre ; utilisé tel quel, non modifié)'
FICHIERS_EXIGES = ('docker-compose.yml', 'Dockerfile', 'app/main.py', 'config/config.yaml.example')
# Images de base des Dockerfile de PolyTalk à l'étiquette v0.4.0-ce (relevé du 2026-12-18) : NON figées par empreinte (ni par PolyTalk, ni par
# install-polytalk.py). Montrées au récapitulatif ; leur empreinte est à relever et à figer à la qualification.
IMAGES_DE_BASE = ('python:3.11-slim', 'python:3.12-slim', 'nvidia/cuda:12.2.2-cudnn8-runtime-ubuntu22.04')
HOTES_CONSTRUCTION = ('github.com', 'registry-1.docker.io', 'pypi.org', 'files.pythonhosted.org', 'huggingface.co')
OLLAMA = 'http://127.0.0.1:11434'
ESPACE_MIN = 20 * 1024 ** 3                                  # images (CUDA), modèles de reconnaissance et de voix : estimation prudente
MEMOIRE_MIN = 8 * 1024 ** 3
MAX_ARCHIVE = 100 * 1024 ** 2                               # archive v0.4.0-ce : 143 entrées, environ 3,5 Mo de fichiers (relevé du 2026-12-18)
MAX_EXTRAIT = 200 * 1024 ** 2
MAX_MEMBRES = 5000
MAX_DEMANDE = 4096
DUREE_RECAPITULATIF_H = 24
ACTIONS = ('preparer', 'installer', 'configurer', 'demarrer', 'arreter', 'mettre_a_jour', 'desinstaller')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
MODELE = re.compile(r'^[A-Za-z0-9._:/-]{1,120}$')            # même règle qu'install-polytalk.modele_local
PARAMETRES = {'empreinte': 'hex64', 'modele': 'modele', 'port': 'port', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': ('modele',), 'installer': ('empreinte', 'modele'), 'configurer': ('modele', 'port'),
                     'mettre_a_jour': ('empreinte',), 'demarrer': (), 'arreter': (), 'desinstaller': ('supprimer_donnees',)}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',)}
QUALIFIE = False
RESTE_A_QUALIFIER = (
    'L’empreinte SHA-256 de l’archive officielle v0.4.0-ce : GitHub n’en publie pas ; elle sera relevée au premier téléchargement contrôlé '
    'puis figée dans le lanceur (installation refusée tant qu’elle ne l’est pas).',
    'Les images de base des Dockerfile de PolyTalk (python:3.11-slim, python:3.12-slim, nvidia/cuda:12.2.2-cudnn8-runtime-ubuntu22.04) ne '
    'sont pas figées par empreinte, pas plus que les bibliothèques Python et les paquets Debian installés pendant la construction.',
    'La surcharge fermée relue sur la version v0.4.0-ce (« docker compose config ») : services stt, tts, supertonic-tts et polytalk, '
    'dossiers /app/config et /app/media/output, variables d’environnement écrites en liste dans le fichier de PolyTalk.',
    'Ollama joint depuis les conteneurs (host.docker.internal, écoute d’Ollama sur le pont Docker) et la qualité de traduction du modèle choisi.',
    'La durée et l’espace réels de la première construction (modèles de reconnaissance et de voix téléchargés une fois), avec et sans carte graphique.',
)
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours', 'polytalk_non_qualifie', 'recapitulatif_requis', 'recapitulatif_perime', 'empreinte_non_figee')


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


_PI = {}


def PI():
    """Module ``install-polytalk.py`` (même dossier que ce lanceur) : configuration fermée de PolyTalk, reprise telle quelle."""
    chemin = Path(__file__).resolve().parent / 'install-polytalk.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _PI:
        spec = importlib.util.spec_from_file_location('install_polytalk56124', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _PI.clear()
        _PI[cle] = m
    return _PI[cle]


def ports_proposes():
    return tuple(PI().PORTS)


# ================================================================================================ validation (sans effet)
def valider_demande(data):
    """Demande propre (dict) ou ``Refus`` : action de la liste fermée, paramètres de l'action seulement, typés. Commune à l'interface
    (contrôle avant le dépôt) et au lanceur root (contrôle à la lecture)."""
    if not isinstance(data, dict):
        raise Refus('demande_refusee')
    action = data.get('action')
    if action not in ACTIONS:
        raise Refus('action_inconnue')
    propre = {'action': action, 'id': re.sub(r'[^A-Za-z0-9_.:-]', '', str(data.get('id') or ''))[:80],
              'par': re.sub(r'[^\w@.\-]', '', str(data.get('par') or ''))[:80]}
    for nom in PARAMETRES_ACTION[action]:
        if nom not in data or data[nom] is None:
            continue
        valeur, genre = data[nom], PARAMETRES[nom]
        if genre == 'hex64':
            ok = isinstance(valeur, str) and bool(HEX64.fullmatch(valeur))
        elif genre == 'modele':
            ok = isinstance(valeur, str) and bool(MODELE.fullmatch(valeur))
        elif genre == 'port':
            ok = type(valeur) is int and valeur in ports_proposes()
        else:
            ok = type(valeur) is bool
        if not ok:
            raise Refus('valeur_invalide')
        propre[nom] = valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre


def recapitulatif_valide(recap, quand=None):
    """'' si le récapitulatif vaut pour une installation ; sinon le motif (requis ou périmé : autre version, autre empreinte, trop ancien)."""
    if not isinstance(recap, dict) or not recap.get('le'):
        return 'recapitulatif_requis'
    if recap.get('version') != VERSION_POLYTALK or recap.get('empreinte') != EMPREINTE_ARCHIVE:
        return 'recapitulatif_perime'
    try:
        age = (quand or datetime.now(timezone.utc)) - datetime.fromisoformat(str(recap['le']))
    except (TypeError, ValueError):
        return 'recapitulatif_perime'
    return 'recapitulatif_perime' if age > timedelta(hours=DUREE_RECAPITULATIF_H) or age < timedelta(minutes=-5) else ''


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    """Racine des fichiers (``/`` en vrai, un dossier simulé dans les essais), commandes, téléchargement de l'archive officielle, lecture
    locale (Ollama et santé de PolyTalk sur 127.0.0.1)."""

    def __init__(self, racine='/', executer=None, telecharger=None, ouvrir=None, delai_sante=None, pause_sante=10):
        self.racine = Path(racine)
        self._executer = executer
        self._telecharger = telecharger
        self._ouvrir = ouvrir
        self.delai_sante = delai_sante
        self.pause_sante = pause_sante

    def chemin(self, p):
        return self.racine / str(p).replace(chr(92), '/').lstrip('/')

    def lancer(self, args, delai=1800, cwd=None):
        """(code, sortie) ; commande absente : (127, '')."""
        if self._executer:
            return self._executer(list(args), cwd=cwd)
        try:
            r = subprocess.run(list(args), capture_output=True, text=True, timeout=delai, check=False, cwd=cwd)
        except FileNotFoundError:
            return 127, ''
        except subprocess.TimeoutExpired:
            return 124, ''
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def ouvrir(self, url, timeout=10):
        """Lecture LOCALE seulement (127.0.0.1) : Ollama, santé de PolyTalk."""
        from urllib.parse import urlsplit
        if urlsplit(url).hostname != '127.0.0.1':
            raise Refus('adresse_non_locale')
        if self._ouvrir:
            return self._ouvrir(url, timeout=timeout)
        import urllib.request
        return urllib.request.urlopen(url, timeout=timeout)

    def telecharger(self, url, cible, annule=None):
        """Archive officielle : hôtes de GitHub seulement (redirections comprises), taille bornée ; rend l'empreinte SHA-256."""
        if self._telecharger:
            return self._telecharger(url, Path(cible))
        import urllib.request
        from urllib.parse import urlsplit

        def permis(u):
            return urlsplit(u).scheme == 'https' and (urlsplit(u).hostname or '').lower() in HOTES_ARCHIVE
        if not permis(url):
            raise Refus('source_non_officielle')
        cible = Path(cible)
        cible.parent.mkdir(parents=True, exist_ok=True)
        part = cible.with_name(cible.name + '.part')
        h, n = hashlib.sha256(), 0
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote'}), timeout=60) as r:
            if not permis(r.geturl()):
                raise Refus('redirection_refusee')
            with open(part, 'wb') as f:
                for bloc in iter(lambda: r.read(1 << 20), b''):
                    if annule and annule():
                        raise Refus('operation_annulee')
                    n += len(bloc)
                    if n > MAX_ARCHIVE:
                        raise Refus('archive_inattendue')
                    f.write(bloc)
                    h.update(bloc)
        os.replace(part, cible)
        return h.hexdigest()


def _sha256(chemin):
    h = hashlib.sha256()
    with open(chemin, 'rb') as f:
        for bloc in iter(lambda: f.read(1 << 20), b''):
            h.update(bloc)
    return h.hexdigest()


def membres_archive(archive):
    """(chemin relatif, membre) des fichiers et dossiers ordinaires de l'archive, sans le dossier de premier niveau ; un lien, un chemin
    absolu ou sortant (``..``), trop de membres ou trop d'octets font refuser l'archive entière."""
    out, total = [], 0
    with tarfile.open(archive, 'r:gz') as t:
        for m in t.getmembers():
            if len(out) > MAX_MEMBRES:
                raise Refus('archive_inattendue')
            if m.name.startswith('/') or '..' in PurePosixPath(m.name).parts or not (m.isfile() or m.isdir()):
                raise Refus('archive_inattendue')
            parts = PurePosixPath(m.name).parts
            if len(parts) < 2:
                continue
            total += m.size if m.isfile() else 0
            if total > MAX_EXTRAIT:
                raise Refus('archive_inattendue')
            out.append(('/'.join(parts[1:]), m))
    if not all(any(r == x for r, _ in out) for x in FICHIERS_EXIGES):
        raise Refus('archive_inattendue')
    return out


def extraire(archive, cible):
    """Extraction contrôlée dans ``cible`` (root, 0755 / 0644) ; un ancien dossier de la même version est remplacé (configuration réécrite)."""
    cible = Path(cible)
    membres = membres_archive(archive)
    if cible.is_symlink():
        raise Refus('lien_refuse')
    if cible.exists():
        shutil.rmtree(cible)
    cible.mkdir(parents=True)
    with tarfile.open(archive, 'r:gz') as t:
        for rel, m in membres:
            dest = cible / rel
            if m.isdir():
                dest.mkdir(parents=True, exist_ok=True)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            with t.extractfile(m) as src, open(dest, 'wb') as out:
                shutil.copyfileobj(src, out)
            os.chmod(dest, 0o755 if rel.endswith('.sh') else 0o644)
    return cible


# ================================================================================================ mesure (lecture seule)
def ports_occupes(systeme):
    """{port tcp} en écoute (``ss``) ; illisible : ``Refus``."""
    code, sortie = systeme.lancer(['ss', '-Hltn'])
    if code:
        raise Refus('ports_illisibles')
    occupes = set()
    for ligne in sortie.splitlines():
        for c in ligne.split()[3:4]:
            m = re.search(r':(\d+)$', c)
            if m:
                occupes.add(int(m.group(1)))
    return occupes


def port_libre(occupes, garde=None):
    if garde in ports_proposes():
        return garde
    for p in ports_proposes():
        if p not in occupes:
            return p
    raise Refus('aucun_port_libre')


def disque_libre(systeme, p='/var/lib'):
    try:
        st = os.statvfs(str(systeme.chemin(p)))
        return st.f_bavail * st.f_frsize
    except (OSError, AttributeError):
        return None


def memoire(systeme):
    try:
        for ligne in systeme.chemin('/proc/meminfo').read_text(encoding='ascii', errors='replace').splitlines():
            if ligne.startswith('MemTotal:'):
                return int(ligne.split()[1]) * 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def docker(systeme):
    """(moteur, compose) : versions lues, ou '' si absent."""
    code, v = systeme.lancer(['docker', 'version', '--format', '{{.Server.Version}}'], delai=30)
    moteur = v.strip()[:40] if code == 0 else ''
    code, c = systeme.lancer(['docker', 'compose', 'version', '--short'], delai=30)
    return moteur, (c.strip()[:40] if code == 0 else '')


def carte_graphique(systeme):
    """Facultative : nom de la première carte NVIDIA (``nvidia-smi -L``), sinon ''. Cette installation ne s'en sert pas (configuration CPU)."""
    code, sortie = systeme.lancer(['nvidia-smi', '-L'], delai=30)
    return sortie.strip().splitlines()[0][:120] if code == 0 and sortie.strip() else ''


def modeles_ollama(systeme):
    """Modèles d'Ollama sur ce serveur (``/api/tags`` sur 127.0.0.1) ; None si Ollama ne répond pas."""
    try:
        with systeme.ouvrir(OLLAMA + '/api/tags', timeout=5) as r:
            data = json.loads(r.read(1_000_000).decode('utf-8'))
        return [str(m.get('name') or '')[:120] for m in (data.get('models') or []) if isinstance(m, dict) and m.get('name')][:50]
    except (OSError, ValueError, AttributeError, Refus):
        return None


def modele_dans(modele, liste):
    """Modèle présent dans Ollama (« nom » vaut « nom:latest »)."""
    return bool(modele) and (modele in (liste or []) or (':' not in modele and modele + ':latest' in (liste or [])))


def modele_choisi(modele):
    """Nom du modèle validé par ``install-polytalk.modele_local`` ; absent ou refusé : ``Refus('modele_requis')``."""
    if not modele:
        raise Refus('modele_requis')
    try:
        return PI().modele_local(modele)
    except RuntimeError:
        raise Refus('modele_requis') from None


def modele_config(systeme):
    """Modèle local d'AxiorHub (``ollama.model`` de la configuration), comme ``install-polytalk.modele_local`` sans argument."""
    try:
        data = json.loads(systeme.chemin(PI().CONFIG_AXIORHUB).read_text(encoding='utf-8'))
        return str((data.get('ollama') or {}).get('model') or '')
    except (OSError, ValueError, AttributeError):
        return ''


def installation_existante(systeme):
    """``polytalk.json`` écrit par la commande manuelle ou par ce lanceur : {port, source, modele, ...} ou {}."""
    try:
        data = json.loads(systeme.chemin(PI().ETAT).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# ================================================================================================ fichiers (sans suivre de lien)
def ouvrir_dossier(chemin, creer=False, uid=None, gid=None, mode=None):
    chemin = str(chemin)
    if creer:
        try:
            os.mkdir(chemin, 0o750)
        except FileExistsError:
            pass
    st = os.lstat(chemin)
    if not stat.S_ISDIR(st.st_mode):
        raise PermissionError('dossier_refuse')
    if os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
        return None
    fd = os.open(chemin, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st2 = os.fstat(fd)
        if not stat.S_ISDIR(st2.st_mode) or (st2.st_dev, st2.st_ino) != (st.st_dev, st.st_ino):
            raise PermissionError('dossier_refuse')
        if uid is not None or gid is not None:
            os.fchown(fd, -1 if uid is None else uid, -1 if gid is None else gid)
        if mode is not None:
            os.fchmod(fd, mode)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _dans(dossier, dfd, nom):
    return nom if dfd is not None else os.path.join(str(dossier), nom)


def lire_demande(dossier, uid_service=None):
    """Demande déposée par l'interface : fichier ordinaire, petit, du compte du service, retiré aussitôt lu, puis ``valider_demande``."""
    try:
        dfd = ouvrir_dossier(dossier)
    except FileNotFoundError:
        return None
    except OSError:
        raise Refus('dossier_refuse') from None
    nom = _dans(dossier, dfd, 'demande.json')
    try:
        try:
            st = os.stat(nom, dir_fd=dfd, follow_symlinks=False)
        except FileNotFoundError:
            return None
        try:
            if not stat.S_ISREG(st.st_mode):
                raise Refus('demande_refusee')
            fd = os.open(nom, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0), dir_fd=dfd)
            with os.fdopen(fd, 'rb') as f:
                st2 = os.fstat(f.fileno())
                if not stat.S_ISREG(st2.st_mode) or st2.st_size > MAX_DEMANDE or (uid_service is not None and st2.st_uid != uid_service):
                    raise Refus('demande_refusee')
                data = json.loads(f.read(MAX_DEMANDE).decode('utf-8'))
        except (OSError, ValueError):
            raise Refus('demande_refusee') from None
        finally:
            try:
                os.unlink(nom, dir_fd=dfd)
            except OSError:
                pass
    finally:
        if dfd is not None:
            os.close(dfd)
    return valider_demande(data)


def _ecrire_dans(dossier, nom, contenu, mode, uid=None, gid=None):
    dfd = ouvrir_dossier(dossier)
    try:
        tmp, cible = _dans(dossier, dfd, '.%s.tmp' % nom), _dans(dossier, dfd, nom)
        try:
            os.unlink(tmp, dir_fd=dfd)
        except FileNotFoundError:
            pass
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), mode, dir_fd=dfd)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            if hasattr(os, 'fchmod'):
                os.fchmod(f.fileno(), mode)
                if uid is not None or gid is not None:
                    try:
                        os.fchown(f.fileno(), -1 if uid is None else uid, -1 if gid is None else gid)
                    except OSError:
                        pass
            f.write(contenu)
        os.replace(tmp, cible, src_dir_fd=dfd, dst_dir_fd=dfd)
    finally:
        if dfd is not None:
            os.close(dfd)


def ecrire_etat(dossier, etat, gid=None):
    """``etat.json`` (0640, groupe du service) : aucun secret (PolyTalk n'en a pas)."""
    _ecrire_dans(dossier, 'etat.json', json.dumps(etat, ensure_ascii=False), 0o640, uid=0 if gid is not None else None, gid=gid)


def annulation_demandee(dossier):
    return os.path.lexists(os.path.join(str(dossier), 'annulation'))


def _ecrire_systeme(systeme, chemin, contenu, mode=0o644):
    """Fichier système écrit par un temporaire puis renommage ; un lien à la place de la cible est refusé."""
    cible = systeme.chemin(chemin)
    cible.parent.mkdir(parents=True, exist_ok=True)
    if cible.is_symlink():
        raise Refus('lien_refuse')
    tmp = cible.with_name('.' + cible.name + '.tmp')
    if os.path.lexists(tmp):
        os.unlink(tmp)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), mode)
    with os.fdopen(fd, 'wb') as f:
        if hasattr(os, 'fchmod'):
            os.fchmod(f.fileno(), mode)
        f.write(contenu if isinstance(contenu, bytes) else contenu.encode('utf-8'))
    os.replace(tmp, cible)


def _retirer(systeme, chemin):
    c = systeme.chemin(chemin)
    if c.is_symlink() or c.is_file():
        c.unlink()


def lire_prive(systeme):
    try:
        data = json.loads(systeme.chemin(ETAT_PRIVE).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_prive(systeme, prive):
    _ecrire_systeme(systeme, ETAT_PRIVE, json.dumps(prive, ensure_ascii=False, indent=1), 0o600)


def _ids(nom):
    try:
        import pwd
        p = pwd.getpwnam(nom)
        return p.pw_uid, p.pw_gid
    except (ImportError, KeyError):
        return None, None


@contextmanager
def verrou(chemin=None):
    chemin = Path(chemin or VERROU)
    if not chemin.parent.is_dir():
        yield
        return
    f = open(chemin, 'a')
    try:
        import fcntl
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Refus('autre_operation_en_cours') from None
        yield
    finally:
        f.close()


# ================================================================================================ actions
def _compose(systeme, source, *args, delai=1800):
    """``docker compose`` du projet de PolyTalk avec la surcharge fermée (``install-polytalk.compose``, réutilisé tel quel)."""
    return systeme.lancer(PI().compose(systeme.chemin(source), *args), delai=delai)


def _sain(systeme, port):
    pi = PI()
    delai = pi.DELAI_DEMARRAGE if systeme.delai_sante is None else systeme.delai_sante
    return pi.sain(port, delai=delai, pause=systeme.pause_sante, ouvrir=systeme.ouvrir)


def etat_service(systeme, prive):
    if not prive.get('installe'):
        return 'absent'
    code, sortie = _compose(systeme, prive['source'], 'ps', '--status', 'running', '--quiet', delai=60)
    return 'actif' if code == 0 and sortie.strip() else 'arrete'


def _ecrire_surcharge(systeme, port, modele, source, preparation=False):
    pi = PI()
    _ecrire_systeme(systeme, pi.SURCHARGE, pi.contenu_surcharge(port, modele, systeme.chemin(source), preparation=preparation), 0o644)
    code, _ = _compose(systeme, source, 'config', '--quiet', delai=120)
    if code:
        raise Refus('surcharge_refusee')


def _ecrire_installation(systeme, prive):
    """``polytalk.json`` : le seul fichier lu par AxiorHub (``traduction56113.installation``), mêmes clés que la commande manuelle."""
    _ecrire_systeme(systeme, PI().ETAT, json.dumps({'port': prive['port'], 'revision': prive.get('revision', ''), 'source': str(systeme.chemin(prive['source'])),
                                                    'modele': prive['modele'], 'version': prive.get('version', ''), 'installe_le': prive.get('installe_le', ''),
                                                    'par': 'boutons'}, ensure_ascii=False) + '\n', 0o644)


def preparer(systeme, prive, demande, etape, annule):
    """Récapitulatif : rien n'est téléchargé, installé ni changé."""
    pi = PI()
    etape('Docker et Docker Compose')
    moteur, compose = docker(systeme)
    if not moteur:
        raise Refus('docker_absent')
    if not compose:
        raise Refus('docker_compose_absent')
    if pi.version_compose(compose) < pi.COMPOSE_MINI:
        raise Refus('docker_compose_trop_ancien')
    etape('Ollama sur ce serveur (127.0.0.1:11434)')
    modeles = modeles_ollama(systeme)
    if modeles is None:
        raise Refus('ollama_injoignable')
    existante = installation_existante(systeme)
    modele = demande.get('modele') or prive.get('modele') or existante.get('modele') or modele_config(systeme) or (modeles[0] if modeles else '')
    if annule():
        raise Refus('operation_annulee')
    etape('Port local, espace disque, mémoire, carte graphique (facultative)')
    occupes = ports_occupes(systeme)
    garde = prive.get('port') or existante.get('port')
    port = port_libre(occupes, garde if isinstance(garde, int) else None)
    libre, mem = disque_libre(systeme), memoire(systeme)
    recap = {'le': maintenant(), 'version': VERSION_POLYTALK, 'revision': REVISION, 'publiee_le': PUBLIEE_LE, 'source': ARCHIVE_URL,
             'empreinte': EMPREINTE_ARCHIVE, 'empreinte_figee': bool(HEX64.fullmatch(EMPREINTE_ARCHIVE)), 'licence': LICENCE,
             'images_de_base': list(IMAGES_DE_BASE), 'hotes': list(HOTES_CONSTRUCTION), 'docker': moteur, 'compose': compose,
             'ollama': True, 'modeles_ollama': modeles, 'modele': modele, 'modele_present': modele_dans(modele, modeles),
             'port': port, 'ports': '%d-%d' % (ports_proposes()[0], ports_proposes()[-1]), 'disque_libre': libre, 'memoire': mem,
             'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'memoire_suffisante': mem is None or mem >= MEMOIRE_MIN,
             'gpu': carte_graphique(systeme), 'reprise_manuelle': bool(existante) and not prive.get('installe'),
             'premiere_preparation': not (prive.get('modeles_prepares') or existante), 'duree_estimee_min': 45}
    return dict(prive, recapitulatif=recap)


def installer(systeme, prive, demande, etape, annule, mettre_a_jour=False):
    """Archive figée téléchargée et contrôlée, sources extraites, configuration fermée (``install-polytalk``), construction, démarrage."""
    pi = PI()
    recap = prive.get('recapitulatif') or {}
    motif = recapitulatif_valide(recap)
    if motif:
        raise Refus(motif)
    if not HEX64.fullmatch(EMPREINTE_ARCHIVE):
        raise Refus('empreinte_non_figee')
    if demande['empreinte'] != recap['empreinte']:
        raise Refus('empreinte_differente_du_recapitulatif')
    if mettre_a_jour and not prive.get('installe'):
        raise Refus('polytalk_non_installe')
    if not recap.get('disque_suffisant', True):
        raise Refus('espace_insuffisant')
    modele = modele_choisi(demande.get('modele') or recap.get('modele') or '')
    if not modele_dans(modele, recap.get('modeles_ollama')):
        raise Refus('modele_absent')
    existante = installation_existante(systeme)
    etape('Téléchargement de l’archive officielle de PolyTalk %s (GitHub)' % VERSION_POLYTALK)
    cache = systeme.chemin(CACHE)
    cache.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cache, 0o700)
    except OSError:
        pass
    archive = cache / ('polytalk-%s.tar.gz' % VERSION_POLYTALK)
    empreinte = systeme.telecharger(ARCHIVE_URL, archive, annule)
    if empreinte != EMPREINTE_ARCHIVE or _sha256(archive) != EMPREINTE_ARCHIVE:
        try:
            archive.unlink()
        except OSError:
            pass
        raise Refus('empreinte_archive_differente')
    if annule():
        raise Refus('operation_annulee')
    etape('Sources extraites (archive contrôlée : ni lien ni chemin sortant)')
    rel = HOME / ('polytalk-' + VERSION_POLYTALK.lstrip('v'))
    source = extraire(archive, systeme.chemin(rel))
    etape('Configuration fermée : save_media à faux, surcharge 127.0.0.1, réseaux sans sortie')
    pi.preparer_config(source)
    port = recap['port']
    neuf = dict(prive, source=str(rel), version=VERSION_POLYTALK, revision=REVISION, port=port, modele=modele)
    ancien = prive.get('source') or (existante.get('source') if existante else '')
    if ancien and str(systeme.chemin(ancien)) != str(source) and (prive.get('installe') or existante):
        etape('Arrêt de la version précédente (modèles téléchargés gardés)')
        _compose(systeme, ancien, 'down', delai=600)
    if not (prive.get('modeles_prepares') or existante):
        _ecrire_surcharge(systeme, port, modele, rel, preparation=True)
        etape('Préparation : construction et téléchargement des modèles de reconnaissance et de voix (une seule fois, avant toute activation)')
        code, _ = _compose(systeme, rel, 'up', '-d', '--build', delai=7200)
        if code:
            raise Refus('construction_echouee')
        if not _sain(systeme, port):
            raise Refus('preparation_inachevee')
        _compose(systeme, rel, 'down', delai=600)
    if annule():
        raise Refus('operation_annulee')
    _ecrire_surcharge(systeme, port, modele, rel)
    etape('Démarrage de PolyTalk, réseaux fermés (aucune sortie vers Internet)')
    code, _ = _compose(systeme, rel, 'up', '-d', '--build', '--force-recreate', delai=7200)
    if code:
        raise Refus('construction_echouee')
    if not _sain(systeme, port):
        raise Refus('polytalk_ne_repond_pas')
    neuf.update(installe=True, installe_le=maintenant(), empreinte_installee=EMPREINTE_ARCHIVE, modeles_prepares=True)
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'version': VERSION_POLYTALK, 'empreinte': EMPREINTE_ARCHIVE}])[-10:]
    etape('État écrit pour AxiorHub (polytalk.json : port, révision, modèle)')
    _ecrire_installation(systeme, neuf)
    return neuf


def configurer(systeme, prive, demande, etape):
    """Modèle Ollama et port : surcharge réécrite, conteneurs recréés (sans reconstruction ni téléchargement), santé, ``polytalk.json``."""
    modele = modele_choisi(demande.get('modele') or prive['modele'])
    port = demande.get('port') or prive['port']
    if port != prive['port'] and port in ports_occupes(systeme):
        raise Refus('port_pris')
    etape('Configuration : modèle %s, port %d (127.0.0.1 seulement)' % (modele, port))
    _ecrire_surcharge(systeme, port, modele, prive['source'])
    code, _ = _compose(systeme, prive['source'], 'up', '-d', '--force-recreate', delai=1800)
    if code:
        raise Refus('demarrage_polytalk_echoue')
    if not _sain(systeme, port):
        raise Refus('polytalk_ne_repond_pas')
    neuf = dict(prive, modele=modele, port=port, configure_le=maintenant())
    _ecrire_installation(systeme, neuf)
    return neuf


def desinstaller(systeme, prive, demande, etape):
    """PolyTalk arrêté, ``polytalk.json`` et surcharge retirés ; sources, archive, images et modèles GARDÉS sauf case cochée."""
    pi = PI()
    supprimer = bool(demande.get('supprimer_donnees'))
    etape('PolyTalk arrêté' + (' ; images, modèles et sources supprimés (demande expresse)' if supprimer else ' ; modèles et sources gardés'))
    _compose(systeme, prive['source'], 'down', *(('--volumes', '--rmi', 'all') if supprimer else ()), delai=1800)
    for p in (pi.ETAT, pi.SURCHARGE):
        _retirer(systeme, p)
    if supprimer:
        d = systeme.chemin(prive['source'])
        if d.is_dir() and not d.is_symlink():
            shutil.rmtree(d)
        _retirer(systeme, CACHE / ('polytalk-%s.tar.gz' % prive.get('version', VERSION_POLYTALK)))
    neuf = {k: v for k, v in prive.items() if k in ('empreintes', 'port', 'modele')}
    neuf['desinstalle_le'] = maintenant()
    if not supprimer:
        neuf.update(source_gardee=prive['source'], modeles_prepares=bool(prive.get('modeles_prepares')))
    return neuf


def traiter(systeme, demande, prive, etape, annule):
    """Exécute une demande validée ; rend le nouvel état privé. ``Refus`` : arrêt propre, l'état dit ce qui a été fait."""
    action = demande['action']
    if not QUALIFIE:
        raise Refus('polytalk_non_qualifie')
    if action == 'preparer':
        return preparer(systeme, prive, demande, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        return installer(systeme, prive, demande, etape, annule, mettre_a_jour=action == 'mettre_a_jour')
    if not prive.get('installe'):
        raise Refus('polytalk_non_installe')
    if action == 'configurer':
        return configurer(systeme, prive, demande, etape)
    if action in ('demarrer', 'arreter'):
        etape('PolyTalk : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        code, _ = _compose(systeme, prive['source'], 'start' if action == 'demarrer' else 'stop', delai=600)
        if code:
            raise Refus('demarrage_polytalk_echoue' if action == 'demarrer' else 'arret_polytalk_echoue')
        return dict(prive)
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'revision', 'port', 'modele', 'installe_le', 'configure_le', 'empreinte_installee',
                                     'desinstalle_le', 'source_gardee')}
    pub['recapitulatif'] = dict(recap)
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['service'] = etat_service(systeme, prive)
    pub['installation_manuelle'] = bool(installation_existante(systeme)) and not prive.get('installe')
    pub['qualifie'] = QUALIFIE
    pub['maj'] = maintenant()
    pub['derniere_action'] = derniere
    return pub


def droits_du_code(lstat=os.lstat, exiger_root=None):
    """Ce lanceur et ``install-polytalk.py`` (même dossier) : root seulement, non modifiables par un autre compte."""
    exiger_root = hasattr(os, 'geteuid') if exiger_root is None else exiger_root
    if not exiger_root:
        return []
    fautes = []
    for p in (Path(__file__).resolve(), Path(__file__).resolve().parent / 'install-polytalk.py'):
        try:
            st = lstat(str(p))
        except OSError:
            fautes.append(str(p))
            continue
        if st.st_uid != 0 or st.st_mode & 0o022 or stat.S_ISLNK(st.st_mode):
            fautes.append(str(p))
    return fautes


def appliquer_demande(dossier=None, systeme=None, uid_service=None, gid_service=None, verrou_chemin=None):
    """Lancé par ``axiorhub-polytalk-demande.service`` ; rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
    dossier = Path(dossier or DOSSIER)
    vrai_systeme = systeme is None
    systeme = systeme or Systeme()
    if uid_service is None and gid_service is None and hasattr(os, 'geteuid'):
        uid_service, gid_service = _ids(SERVICE)
    rapport = {'action': '', 'etat': 'refusee', 'debut': maintenant(), 'etapes': [], 'etape_n': 0}
    prive = lire_prive(systeme)
    try:
        if vrai_systeme and droits_du_code():
            raise Refus('code_modifiable_par_un_autre_compte')
        demande = lire_demande(dossier, uid_service)
        if demande is None:
            return {'etat': 'aucune_demande'}
        rapport.update(action=demande['action'], demande=demande['id'], par=demande['par'])

        def etape(texte):
            rapport['etapes'].append('%s %s' % (maintenant()[11:19], str(texte)[:300]))
            rapport['etape_n'] += 1
            ecrire_etat(dossier, etat_public(systeme, prive, dict(rapport, etat='en_cours')), gid_service)
        with verrou(verrou_chemin):
            prive = traiter(systeme, demande, prive, etape, lambda: annulation_demandee(dossier))
        ecrire_prive(systeme, prive)
        rapport.update(etat='reussie', fin=maintenant())
    except Refus as ex:
        rapport.update(etat='annulee' if str(ex) == 'operation_annulee' else ('refusee' if str(ex) in REFUS_DEMANDE else 'echec'),
                       motif=str(ex), fin=maintenant())
    except Exception as ex:   # noqa: BLE001 — rapporté sans détail technique sensible
        rapport.update(etat='echec', motif=type(ex).__name__, fin=maintenant())
    try:
        os.unlink(os.path.join(str(dossier), 'annulation'))
    except OSError:
        pass
    try:
        ecrire_etat(dossier, etat_public(systeme, prive, rapport), gid_service)
    except OSError:
        rapport['etat_non_ecrit'] = True
    return rapport


LANCEURS = Path('/usr/local/lib/axiorhub-mail-agent')
UNITES_DEMANDE = ('axiorhub-polytalk-demande.path', 'axiorhub-polytalk-demande.service')
FICHIERS_LANCEUR = ('configure-polytalk-serveur.py', 'install-polytalk.py')


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé sans commande à taper (appelé par la mise à jour d'AxiorHub, en root) : lanceur et
    ``install-polytalk.py`` copiés hors du dossier du code (root, 0755), unités de la demande (0644), dossier des demandes
    ``root:<groupe du service>`` 1770, ``.path`` activé. Relancer remet à jour sans doublon. Rend ``{ecrits, active}`` ou ``False``."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de PolyTalk depuis les Paramètres non installé.')
        return False
    ecrits = []
    for cible, contenu, mode in [(lanceurs / n, (source / n).read_bytes(), 0o755) for n in FICHIERS_LANCEUR if (source / n).is_file()] + [
            (systemd / u, (source / 'deploy' / u).read_bytes(), 0o644) for u in UNITES_DEMANDE]:
        cible.parent.mkdir(parents=True, exist_ok=True)
        if cible.is_symlink():
            raise Refus('lien_refuse')
        if cible.is_file() and cible.read_bytes() == contenu:
            continue
        tmp = cible.with_name('.' + cible.name + '.tmp')
        tmp.write_bytes(contenu)
        os.chmod(tmp, mode)
        if hasattr(os, 'chown'):
            try:
                os.chown(tmp, 0, 0)
            except OSError:
                pass
        os.replace(tmp, cible)
        ecrits.append(str(cible))
    try:
        import grp
        gid = grp.getgrnam(SERVICE).gr_gid
    except (ImportError, KeyError):
        gid = None
    dossier.parent.mkdir(parents=True, exist_ok=True)
    fd = ouvrir_dossier(dossier, creer=True, uid=0 if gid is not None else None, gid=gid, mode=0o1770 if gid is not None else 0o750)
    if fd is not None:
        os.close(fd)
    if activer:
        executer(['systemctl', 'daemon-reload'])
        executer(['systemctl', 'enable', '--now', UNITES_DEMANDE[0]])
    sortie('Pilotage de PolyTalk (traduction en direct) depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur PolyTalk, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-polytalk-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

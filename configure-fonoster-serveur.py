#!/usr/bin/env python3
"""5.6.120 (lot FO) : lanceur ROOT du pont AxiorHub ↔ Fonoster et de Fonoster sur le serveur installé par paquet, piloté par des boutons
de la carte « Accueil téléphonique » (Paramètres › Connexions) — aucune commande à taper. Même modèle que ``configure-moteur-serveur.py``
(Unsloth, 5.6.119 lot F) : l'interface (compte ``axiorhub-mail``, sans droits root) dépose une demande
``/var/lib/axiorhub-mail-agent/fonoster-serveur/demande.json`` ; ``axiorhub-fonoster-demande.path`` lance ce script en root, copié hors du
dossier du code (``/usr/local/lib/axiorhub-mail-agent/configure-fonoster-serveur.py``). Il ne retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : Docker présent, ports, espace disque, archive officielle de la
  version figée téléchargée et son empreinte SHA-256 calculée), ``installer``, ``demarrer``, ``arreter``, ``mettre_a_jour``,
  ``desinstaller``, ``transmettre_jeton`` (nouveau jeton de liaison remis au pont, pont redémarré) ;
- paramètres typés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), ``supprimer_donnees``
  (case à cocher, désinstallation). Tout autre champ (commande, chemin, adresse, image, variable) est ignoré.

**Jeton de liaison.** AxiorHub le crée (64 caractères hexadécimaux) et le range au coffre ; l'interface dépose seulement le CHEMIN du
fichier du coffre (``jeton-coffre.json``, aucun secret) ; ce lanceur le lit sans suivre de lien, le déchiffre avec la clé du coffre et
l'écrit dans ``/etc/axiorhub-mail-agent/fonoster-pont.env`` (0600, compte du pont), lu par systemd (``EnvironmentFile``). Le jeton n'est
jamais écrit dans ``etat.json``, au journal, ni affiché.

**Version figée.** Fonoster ``v0.68.0`` (publiée le 2026-12-02, licence MIT) : archive des sources de l'étiquette sur GitHub, dont seul
``ops/bundle/`` (fichiers de déploiement : ``compose.yaml``, ``init.sh``, ``config/``) est extrait, sans lien ni chemin sortant ; empreinte
calculée au récapitulatif (GitHub n'en publie pas) et exigée à l'installation. Envoy (API et tableau de bord de Fonoster) écoute sur
127.0.0.1 seulement, à un port libre (jamais 80 ni 443, pris par le serveur web du cabinet).

**Non qualifié (``QUALIFIE = False``).** Rien de ceci n'a été essayé sur un vrai serveur ni avec une vraie ligne SIP ; plusieurs points ne
se vérifient qu'en réel (``RESTE_A_QUALIFIER``). Tant que ``QUALIFIE`` est faux, toute demande est refusée (``fonoster_non_qualifie``) et
la carte affiche « Bientôt disponible », sans bouton. Les fonctions sont pures (système injecté) : les essais les exercent sur une
machine simulée (faux ``systemctl``, faux ``docker``), sans jamais lancer ce script en root.

    python3 configure-fonoster-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-fonoster-demande.service)
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import time

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/fonoster-serveur')
ETAT_SERVICE_DIR = Path('/var/lib/axiorhub-mail-agent')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/fonoster-serveur.json')
ENV_PONT = PurePosixPath('/etc/axiorhub-mail-agent/fonoster-pont.env')
CACHE = PurePosixPath('/var/cache/axiorhub-fonoster')
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py, openwebui-root.py et configure-moteur-serveur.py
SERVICE = 'axiorhub-mail'
COMPTE = 'axiorhub-fonoster'
HOME = PurePosixPath('/opt/axiorhub-fonoster')
PONT = HOME / 'pont'
NOM_UNITE = 'axiorhub-fonoster-pont.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
PROJET = 'axiorhub-fonoster'                                 # nom du projet Docker Compose
VERSION_FONOSTER = 'v0.68.0'
ARCHIVE_URL = 'https://github.com/fonoster/fonoster/archive/refs/tags/%s.tar.gz' % VERSION_FONOSTER
HOTES_ARCHIVE = ('github.com', 'codeload.github.com')
SOUS_DOSSIER = 'ops/bundle/'
FICHIERS_EXIGES = ('compose.yaml', 'init.sh')
FICHIERS_PONT = ('pont_axiorhub.py',)
# Images de ``ops/bundle/compose.yaml`` à l'étiquette v0.68.0 (relevé du 2026-12-08, pour le récapitulatif ; l'installation prend celles
# du fichier téléchargé, dont l'empreinte est contrôlée).
IMAGES = ('fonoster/apiserver', 'fonoster/appbridge', 'fonoster/autopilot', 'fonoster/dashboard', 'fonoster/routr-one:3.1.2',
          'fonoster/routr-pgdata-migrations:3.1.2', 'fonoster/rtpengine:0.3.17', 'fonoster/roomr:0.5.0', 'nats:2.11.8-alpine',
          'postgres:18.6-alpine3.24', 'bitnamilegacy/minio:2025.4.22', 'envoyproxy/envoy:v1.35.0')
PORTS_SIP = ((5060, 'udp'), (5060, 'tcp'))
PLAGES_RTP = ((10000, 10999, 'udp'), (11000, 11999, 'udp'))  # valeurs par défaut du compose de v0.68.0 (le guide d'exploitation en cite d'autres)
PORT_HTTPS_DEBUT = 8450
PORT_PONT = 8771                                             # pont : session vocale de Fonoster (bouclage seulement)
PORT_AXIORHUB = 8769                                         # interface d'AxiorHub sur le serveur (web.py serve, bouclage)
PORTS_EXCLUS = frozenset((8769, 8795, 8797, 8799, 8888))
ESPACE_MIN = 8 * 1024 ** 3                                   # images et données : estimation prudente
MEMOIRE_MIN = 4 * 1024 ** 3
MAX_DEMANDE = 4096
ACTIONS = ('preparer', 'installer', 'demarrer', 'arreter', 'mettre_a_jour', 'desinstaller', 'transmettre_jeton')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
PARAMETRES = {'empreinte': 'hex64', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': (), 'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',), 'demarrer': (), 'arreter': (),
                     'desinstaller': ('supprimer_donnees',), 'transmettre_jeton': ()}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',)}
QUALIFIE = False
RESTE_A_QUALIFIER = (
    'L’application vocale du pont : Fonoster 0.68 ouvre pour chaque appel une session WebSocket signée vers l’application '
    '(kit @fonoster/voice) ; ce protocole vient de changer et l’adaptateur entre cette session et le pont n’a pas pu être essayé.',
    'La déclaration de la ligne SIP OVH (passerelle sortante), du numéro et de l’application dans Fonoster : le guide d’exploitation de '
    'Fonoster ne la décrit pas.',
    'La reconnaissance et la voix locales : Fonoster rend un texte reconnu par son propre service ; l’audio brut de l’appelant (pour la '
    'dictée du cabinet) n’est pas documenté.',
    'Les ports réels de la version retenue (le fichier de déploiement et le guide d’exploitation donnent des plages différentes) et '
    'l’adresse publique du serveur à déclarer.',
)
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours', 'fonoster_non_qualifie')


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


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
        if nom in data and data[nom] is not None:
            valeur = data[nom]
            if (PARAMETRES[nom] == 'hex64' and not (isinstance(valeur, str) and HEX64.fullmatch(valeur))) or (
                    PARAMETRES[nom] == 'bool' and type(valeur) is not bool):
                raise Refus('valeur_invalide')
            propre[nom] = valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre


def regler_env(texte, valeurs):
    """Fichier ``.env`` de Fonoster : chaque variable de ``valeurs`` remplacée (ou ajoutée), le reste gardé tel quel (secrets d'``init.sh``)."""
    lignes, vues = [], set()
    for ligne in str(texte or '').splitlines():
        m = re.match(r'^\s*([A-Z][A-Z0-9_]*)\s*=', ligne)
        if m and m.group(1) in valeurs:
            lignes.append('%s=%s' % (m.group(1), valeurs[m.group(1)]))
            vues.add(m.group(1))
        else:
            lignes.append(ligne)
    lignes += ['%s=%s' % (k, v) for k, v in valeurs.items() if k not in vues]
    return '\n'.join(lignes) + '\n'


def contenu_env_pont(jeton, port_pont=PORT_PONT, port_axiorhub=PORT_AXIORHUB):
    """``fonoster-pont.env`` : lu par systemd seulement (0600, compte du pont). Le jeton n'apparaît nulle part ailleurs."""
    if not HEX64.fullmatch(str(jeton or '')):
        raise Refus('jeton_absent')
    return ('# AxiorHub Pilote — pont Fonoster (écrit par configure-fonoster-serveur.py ; ne pas recopier ce fichier)\n'
            'AXIORHUB_PONT_JETON=%s\nAXIORHUB_URL=http://127.0.0.1:%d\nPONT_PORT=%d\n' % (jeton, port_axiorhub, port_pont))


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    """Racine des fichiers (``/`` en vrai, un dossier simulé dans les essais), commandes, téléchargement de l'archive officielle seulement."""

    def __init__(self, racine='/', executer=None, telecharger=None):
        self.racine = Path(racine)
        self._executer = executer
        self._telecharger = telecharger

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

    def telecharger(self, url, cible, annule=None):
        """Archive officielle : hôtes de GitHub seulement (redirections comprises) ; rend l'empreinte SHA-256."""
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
        h = hashlib.sha256()
        with urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote'}), timeout=60) as r:
            if not permis(r.geturl()):
                raise Refus('redirection_refusee')
            with open(part, 'wb') as f:
                for bloc in iter(lambda: r.read(1 << 20), b''):
                    if annule and annule():
                        raise Refus('operation_annulee')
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


def membres_bundle(archive):
    """Membres de ``ops/bundle/`` de l'archive : (chemin relatif, membre) des fichiers et dossiers ordinaires seulement ; un lien, un chemin
    absolu ou sortant (``..``) fait refuser l'archive entière."""
    out = []
    with tarfile.open(archive, 'r:gz') as t:
        for m in t.getmembers():
            parts = PurePosixPath(m.name).parts
            if len(parts) < 2:
                continue
            rel = '/'.join(parts[1:])                         # premier niveau : « fonoster-0.68.0/ »
            if not (rel + '/').startswith(SOUS_DOSSIER):
                continue
            rel = rel[len(SOUS_DOSSIER):]
            if not rel:
                continue
            if m.name.startswith('/') or '..' in PurePosixPath(rel).parts or not (m.isfile() or m.isdir()):
                raise Refus('archive_inattendue')
            out.append((rel, m))
    if not all(any(r == x for r, _ in out) for x in FICHIERS_EXIGES):
        raise Refus('archive_inattendue')
    return out


def extraire_bundle(archive, cible):
    """Extraction contrôlée de ``ops/bundle/`` dans ``cible`` (root, 0755 / 0644 ; ``init.sh`` exécutable)."""
    cible = Path(cible)
    cible.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, 'r:gz') as t:
        for rel, m in membres_bundle(archive):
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
    """{(port, protocole)} en écoute (``ss``) ; illisible : ``Refus``."""
    occupes = set()
    for proto, option in (('tcp', '-Hltn'), ('udp', '-Hlun')):
        code, sortie = systeme.lancer(['ss', option])
        if code:
            raise Refus('ports_illisibles')
        for ligne in sortie.splitlines():
            champs = ligne.split()
            for c in champs[3:5]:
                m = re.search(r':(\d+)$', c)
                if m:
                    occupes.add((int(m.group(1)), proto))
                    break
    return occupes


def port_libre(occupes, debut=PORT_HTTPS_DEBUT, nombre=2):
    for p in range(debut, debut + 200):
        if all((q, 'tcp') not in occupes and q not in PORTS_EXCLUS for q in range(p, p + nombre)):
            return p
    raise Refus('aucun_port_libre')


def disque_libre(systeme, p='/opt'):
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
    code, v = systeme.lancer(['docker', 'version', '--format', '{{.Server.Version}}'])
    moteur = v.strip()[:40] if code == 0 else ''
    code, c = systeme.lancer(['docker', 'compose', 'version', '--short'])
    return moteur, (c.strip()[:40] if code == 0 else '')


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
    """``etat.json`` (0640, groupe du service) : aucun secret."""
    _ecrire_dans(dossier, 'etat.json', json.dumps(etat, ensure_ascii=False), 0o640, uid=0 if gid is not None else None, gid=gid)


def annulation_demandee(dossier):
    return os.path.lexists(os.path.join(str(dossier), 'annulation'))


def _ecrire_systeme(systeme, chemin, contenu, mode=0o644, uid=None):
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
            if uid is not None:
                try:
                    os.fchown(f.fileno(), uid, -1)
                except OSError:
                    pass
        f.write(contenu if isinstance(contenu, bytes) else contenu.encode('utf-8'))
    os.replace(tmp, cible)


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


def lire_secret_sans_lien(chemin, racine):
    """Jeton de liaison lu au coffre d'AxiorHub sans suivre de lien (même règle qu'``openwebui-root`` et ``configure-moteur-serveur``) ;
    déchiffré avec ``.master.key`` du même dossier ; '' s'il ne s'agit pas de 64 chiffres hexadécimaux."""
    racine, chemin = Path(racine), Path(chemin)
    try:
        parties = chemin.relative_to(racine).parts
    except ValueError:
        return ''
    if not parties or os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
        return ''
    fds = []
    try:
        fd = os.open(str(racine), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        fds.append(fd)
        for p in parties[:-1]:
            fd = os.open(p, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            fds.append(fd)

        def lire(nom, limite):
            f = os.open(nom, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fds[-1])
            try:
                st = os.fstat(f)
                if not stat.S_ISREG(st.st_mode) or st.st_size > limite:
                    raise PermissionError('secret_refuse')
                return os.read(f, limite)
            finally:
                os.close(f)
        valeur = lire(parties[-1], 16384).decode('utf-8').strip()
        if valeur.startswith('AXIORHUB-VAULT-V1:'):
            from cryptography.fernet import Fernet
            valeur = Fernet(lire('.master.key', 4096).strip()).decrypt(valeur[len('AXIORHUB-VAULT-V1:'):].encode()).decode()
        return valeur if HEX64.fullmatch(valeur) else ''
    except Exception:   # noqa: BLE001 — jeton illisible : traité comme absent
        return ''
    finally:
        for f in reversed(fds):
            os.close(f)


def jeton_du_coffre(dossier, racine=ETAT_SERVICE_DIR):
    """Chemin du jeton rangé par l'interface (``jeton-coffre.json`` : chemin seul, aucun secret), lu sans suivre de lien."""
    try:
        ref = json.loads((Path(dossier) / 'jeton-coffre.json').read_text(encoding='utf-8'))
        return lire_secret_sans_lien(str(ref.get('chemin') or ''), racine)
    except (OSError, ValueError, AttributeError):
        return ''


# ================================================================================================ actions
def _compose(systeme, prive, *args):
    dossier = prive.get('dossier') or ''
    return systeme.lancer(['docker', 'compose', '--project-name', PROJET, '--project-directory', str(systeme.chemin(dossier)),
                           '--file', str(systeme.chemin(dossier) / 'compose.yaml')] + list(args))


def etat_pont(systeme):
    code, sortie = systeme.lancer(['systemctl', 'is-active', NOM_UNITE])
    return 'actif' if sortie.strip() == 'active' else ('absent' if not systeme.chemin(UNITE).is_file() else 'arrete')


def etat_fonoster(systeme, prive):
    if not prive.get('installe'):
        return 'absent'
    code, sortie = _compose(systeme, prive, 'ps', '--status', 'running', '--quiet')
    return 'actif' if code == 0 and sortie.strip() else 'arrete'


def preparer(systeme, prive, etape, annule):
    """Récapitulatif : rien n'est installé ni changé (archive gardée en cache, root 0700, pour l'installation)."""
    etape('Docker et Docker Compose')
    moteur, compose = docker(systeme)
    if not moteur:
        raise Refus('docker_absent')
    if not compose:
        raise Refus('docker_compose_absent')
    etape('Ports du serveur')
    occupes = ports_occupes(systeme)
    sip_pris = [('%d/%s' % (p, q)) for p, q in PORTS_SIP if (p, q) in occupes and not prive.get('installe')]
    rtp_pris = ['%d-%d/%s' % (a, b, q) for a, b, q in PLAGES_RTP if any((x, q) in occupes for x in range(a, b + 1)) and not prive.get('installe')]
    port_https = prive.get('port_https') or port_libre(occupes)
    etape('Espace disque et mémoire')
    libre, mem = disque_libre(systeme), memoire(systeme)
    if annule():
        raise Refus('operation_annulee')
    etape('Téléchargement de l’archive officielle de Fonoster %s' % VERSION_FONOSTER)
    cache = systeme.chemin(CACHE)
    cache.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cache, 0o700)
    except OSError:
        pass
    archive = cache / ('fonoster-%s.tar.gz' % VERSION_FONOSTER)
    empreinte = systeme.telecharger(ARCHIVE_URL, archive, annule)
    membres = membres_bundle(archive)
    recap = {'le': maintenant(), 'version': VERSION_FONOSTER, 'source': ARCHIVE_URL, 'empreinte': empreinte, 'taille': archive.stat().st_size,
             'fichiers': len([1 for _r, m in membres if m.isfile()]), 'images': list(IMAGES), 'docker': moteur, 'compose': compose,
             'ports_sip': ['%d/%s' % x for x in PORTS_SIP], 'plages_rtp': ['%d-%d/%s' % x for x in PLAGES_RTP], 'port_https': port_https,
             'port_pont': PORT_PONT, 'sip_pris': sip_pris, 'rtp_pris': rtp_pris, 'disque_libre': libre, 'memoire': mem,
             'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'memoire_suffisante': mem is None or mem >= MEMOIRE_MIN,
             'duree_estimee_min': 15, 'compte': COMPTE}
    return dict(prive, recapitulatif=recap)


def _compte(systeme, etape):
    code, _ = systeme.lancer(['id', '-u', COMPTE])
    if code:
        etape('Compte système « %s »' % COMPTE)
        code, _ = systeme.lancer(['useradd', '--system', '--home-dir', str(HOME), '--no-create-home', '--shell', '/usr/sbin/nologin', COMPTE])
        if code:
            raise Refus('compte_non_cree')


def _installer_pont(systeme, jeton, etape):
    """Pont : fichiers du paquet d'AxiorHub (root, lecture seule), unité systemd, fichier d'environnement 0600 (jeton), démarrage."""
    etape('Pont AxiorHub ↔ Fonoster')
    source = systeme.chemin(BASE / 'deploy' / 'fonoster')
    for nom in FICHIERS_PONT:
        _ecrire_systeme(systeme, PONT / nom, (source / 'pont' / nom).read_bytes(), 0o644)
    _ecrire_systeme(systeme, UNITE, (source / NOM_UNITE).read_bytes(), 0o644)
    _transmettre(systeme, jeton, etape)
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['systemctl', 'enable', '--now', NOM_UNITE])


def _transmettre(systeme, jeton, etape):
    etape('Jeton de liaison remis au pont (jamais affiché)')
    uid, _ = _ids(COMPTE)
    _ecrire_systeme(systeme, ENV_PONT, contenu_env_pont(jeton), 0o600, uid=uid)


def installer(systeme, prive, demande, etape, annule, jeton, mettre_a_jour=False):
    if not QUALIFIE:
        raise Refus('fonoster_non_qualifie')
    recap = prive.get('recapitulatif') or {}
    if not recap.get('empreinte'):
        raise Refus('recapitulatif_requis')
    if demande['empreinte'] != recap['empreinte']:
        raise Refus('empreinte_differente_du_recapitulatif')
    archive = systeme.chemin(CACHE) / ('fonoster-%s.tar.gz' % recap.get('version', VERSION_FONOSTER))
    if not archive.is_file() or _sha256(archive) != recap['empreinte']:
        raise Refus('empreinte_differente_du_recapitulatif')
    if not HEX64.fullmatch(jeton or ''):
        raise Refus('jeton_absent')
    if mettre_a_jour and not prive.get('installe'):
        raise Refus('fonoster_non_installe')
    _compte(systeme, etape)
    if annule():
        raise Refus('operation_annulee')
    etape('Fichiers de déploiement de Fonoster %s (ops/bundle, empreinte contrôlée)' % recap['version'])
    rel = HOME / ('fonoster-' + recap['version'].lstrip('v'))
    cible = extraire_bundle(archive, systeme.chemin(rel))
    ancien = systeme.chemin(prive['dossier']) / '.env' if prive.get('dossier') else None
    if ancien is not None and ancien.is_file() and ancien != cible / '.env':
        etape('Secrets de Fonoster repris de l’installation précédente')
        shutil.copyfile(ancien, cible / '.env')
        os.chmod(cible / '.env', 0o600)
    elif not (cible / '.env').is_file():
        etape('Secrets et clés de Fonoster générés (init.sh officiel)')
        code, _ = systeme.lancer(['sh', 'init.sh'], cwd=str(cible))
        if code or not (cible / '.env').is_file():
            raise Refus('initialisation_fonoster_echouee')
    texte = (cible / '.env').read_text(encoding='utf-8')
    (cible / '.env').write_text(regler_env(texte, {'FONOSTER_VERSION': recap['version'].lstrip('v'), 'HTTPS_BIND': '127.0.0.1',
                                                   'HTTPS_PORT': str(recap['port_https']), 'HTTPS_REDIRECT_PORT': str(recap['port_https'] + 1)}),
                                encoding='utf-8')
    os.chmod(cible / '.env', 0o600)
    if annule():
        raise Refus('operation_annulee')
    neuf = dict(prive, dossier=str(rel), version=recap['version'], port_https=recap['port_https'])
    if mettre_a_jour and prive.get('dossier') and prive['dossier'] != str(rel):
        etape('Arrêt de la version précédente (données gardées)')
        _compose(systeme, prive, 'down')
    etape('Images de Fonoster téléchargées et démarrées (Docker Compose)')
    code, _ = _compose(systeme, neuf, 'up', '--detach', '--pull', 'missing')
    if code:
        raise Refus('demarrage_fonoster_echoue')
    _installer_pont(systeme, jeton, etape)
    neuf.update(installe=True, installe_le=maintenant(), empreinte_installee=recap['empreinte'])
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'version': recap['version'], 'empreinte': recap['empreinte']}])[-10:]
    return neuf


def desinstaller(systeme, prive, demande, etape):
    """Pont arrêté et retiré ; Fonoster arrêté ; données (volumes, secrets ``.env``) GARDÉES sauf case « supprimer les données » cochée."""
    etape('Pont arrêté et retiré')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE])
    for p in (UNITE, ENV_PONT) + tuple(PONT / n for n in FICHIERS_PONT):
        c = systeme.chemin(p)
        if c.is_file() and not c.is_symlink():
            c.unlink()
    systeme.lancer(['systemctl', 'daemon-reload'])
    supprimer = bool(demande.get('supprimer_donnees'))
    etape('Fonoster arrêté' + (' ; données supprimées (demande expresse)' if supprimer else ' ; données gardées'))
    _compose(systeme, prive, 'down', *(('--volumes',) if supprimer else ()))
    if supprimer and prive.get('dossier'):
        d = systeme.chemin(prive['dossier'])
        if d.is_dir() and not d.is_symlink():
            shutil.rmtree(d)
    neuf = {k: v for k, v in prive.items() if k in ('empreintes', 'port_https')}
    neuf['desinstalle_le'] = maintenant()
    if not supprimer and prive.get('dossier'):
        neuf['dossier_garde'] = prive['dossier']
    return neuf


def traiter(systeme, demande, prive, etape, annule, jeton=''):
    """Exécute une demande validée ; rend le nouvel état privé. ``Refus`` : arrêt propre, l'état dit ce qui a été fait."""
    action = demande['action']
    if not QUALIFIE:
        raise Refus('fonoster_non_qualifie')
    if action == 'preparer':
        return preparer(systeme, prive, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        return installer(systeme, prive, demande, etape, annule, jeton, mettre_a_jour=action == 'mettre_a_jour')
    if not prive.get('installe'):
        raise Refus('fonoster_non_installe')
    if action in ('demarrer', 'arreter'):
        etape('Fonoster et le pont : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        if action == 'demarrer':
            code, _ = _compose(systeme, prive, 'start')
            systeme.lancer(['systemctl', 'start', NOM_UNITE])
        else:
            systeme.lancer(['systemctl', 'stop', NOM_UNITE])
            code, _ = _compose(systeme, prive, 'stop')
        if code:
            raise Refus('demarrage_fonoster_echoue' if action == 'demarrer' else 'arret_fonoster_echoue')
        return dict(prive)
    if action == 'transmettre_jeton':
        if not HEX64.fullmatch(jeton or ''):
            raise Refus('jeton_absent')
        _transmettre(systeme, jeton, etape)
        systeme.lancer(['systemctl', 'restart', NOM_UNITE])
        return dict(prive, jeton_transmis_le=maintenant())
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'port_https', 'installe_le', 'empreinte_installee', 'jeton_transmis_le',
                                     'desinstalle_le', 'dossier_garde')}
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'version', 'source', 'empreinte', 'taille', 'fichiers', 'images', 'docker', 'compose',
                                                      'ports_sip', 'plages_rtp', 'port_https', 'port_pont', 'sip_pris', 'rtp_pris',
                                                      'disque_libre', 'memoire', 'disque_suffisant', 'memoire_suffisante', 'duree_estimee_min',
                                                      'compte')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['pont'] = etat_pont(systeme) if prive.get('installe') else 'absent'
    pub['fonoster'] = etat_fonoster(systeme, prive)
    pub['qualifie'] = QUALIFIE
    pub['maj'] = maintenant()
    pub['derniere_action'] = derniere
    return pub


def droits_du_code(lstat=os.lstat, exiger_root=None):
    exiger_root = hasattr(os, 'geteuid') if exiger_root is None else exiger_root
    if not exiger_root:
        return []
    p = Path(__file__).resolve()
    try:
        st = lstat(str(p))
    except OSError:
        return []
    return [str(p)] if st.st_uid != 0 or st.st_mode & 0o022 else []


def appliquer_demande(dossier=None, systeme=None, uid_service=None, gid_service=None, verrou_chemin=None, jeton_lu=None):
    """Lancé par ``axiorhub-fonoster-demande.service`` ; rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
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
        jeton = jeton_lu if jeton_lu is not None else jeton_du_coffre(dossier)
        with verrou(verrou_chemin):
            prive = traiter(systeme, demande, prive, etape, lambda: annulation_demandee(dossier), jeton)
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
UNITES_DEMANDE = ('axiorhub-fonoster-demande.path', 'axiorhub-fonoster-demande.service')
FICHIERS_LANCEUR = ('configure-fonoster-serveur.py',)


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé sans commande à taper (appelé par la mise à jour d'AxiorHub, en root) : lanceur copié hors
    du dossier du code (root, 0755), unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé.
    Relancer remet à jour sans doublon. Rend ``{ecrits, active}`` ou ``False`` (pas de systemd)."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de Fonoster depuis les Paramètres non installé.')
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
    sortie('Pilotage de Fonoster (pont et installation) depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur le pont et Fonoster, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-fonoster-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

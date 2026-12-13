#!/usr/bin/env python3
"""5.6.121 (lot SX) : lanceur ROOT de SearXNG sur le serveur installé par paquet, piloté par des boutons de Paramètres › Recherche
juridique et veille — aucune commande à taper. Même modèle que ``configure-moteur-serveur.py`` (Unsloth, 5.6.119) et
``configure-fonoster-serveur.py`` (5.6.120) : l'interface (compte ``axiorhub-mail``, sans droits root) dépose une demande
``/var/lib/axiorhub-mail-agent/searxng-serveur/demande.json`` ; ``axiorhub-searxng-demande.path`` lance ce script en root, copié hors du
dossier du code (``/usr/local/lib/axiorhub-mail-agent/configure-searxng-serveur.py``). Il ne retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : Docker présent, port libre, espace disque, version figée,
  empreinte attendue, moteurs choisis), ``installer``, ``regler`` (moteurs), ``demarrer``, ``arreter``, ``mettre_a_jour``,
  ``desinstaller`` ;
- paramètres typés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), moteurs (noms de la liste
  fermée ``MOTEURS``), ``supprimer_donnees`` (case à cocher). Tout autre champ (commande, chemin, adresse, image, variable) est ignoré.

**Version figée et empreinte contrôlée.** Image officielle ``searxng/searxng`` à l'étiquette ``VERSION_SEARXNG`` (révision ``REVISION``
du dépôt de SearXNG), désignée par son empreinte d'index ``sha256:EMPREINTE_IMAGE`` (relevé ``RELEVE``). ``docker pull`` d'une référence
``image:étiquette@sha256:…`` vérifie lui-même que le contenu reçu a cette empreinte (sinon il refuse) ; le lanceur relit ensuite
``RepoDigests`` de l'image (``docker image inspect``) et refuse toute autre empreinte ; le service démarre avec ``--pull never`` (jamais
une autre image). L'empreinte montrée dans le récapitulatif part avec la demande d'installation : une autre ne serait pas installée.

**Réglages sûrs** (``contenu_reglages``, écrits par ce lanceur, jamais copiés d'ailleurs) : écoute sur la boucle locale seulement
(``-p 127.0.0.1:<port>:8080``, vérifiée après le démarrage avec ``ss`` : une écoute sur une autre adresse fait tout arrêter) ; aucun journal
des requêtes (journaux du conteneur coupés : ``--log-driver none`` ; ``debug`` et métriques coupés ; requête jamais dans le titre) ;
moteurs choisis par l'administrateur dans ``MOTEURS`` (``keep_only``), API JSON activée pour AxiorHub ; limiteur : AxiorHub est le seul
client (boucle locale) et réserve chaque requête dans son plafond horaire (``searxng56106``) ; SearXNG suspend de lui-même un moteur en
échec (``ban_time_on_fail``) et borne la durée des requêtes sortantes. Le limiteur intégré de SearXNG (prévu pour une instance publique,
il suppose Valkey) n'est pas activé : il ne verrait qu'un seul client. Conteneur sans privilège (``--cap-drop ALL`` sauf CHOWN, SETUID,
SETGID nécessaires à l'image, ``no-new-privileges``), mémoire et processus bornés ; clé secrète de l'instance aléatoire, dans un fichier
0600 lu par systemd (``EnvironmentFile``), jamais dans ``etat.json`` ni au journal.

**Non essayé sur un vrai serveur** au moment de l'écriture : ``RESTE_A_VERIFIER`` le dit (rien n'y est caché à l'écran). Les fonctions sont
pures (système injecté) : les essais les exercent sur une machine simulée (faux ``systemctl``, faux ``docker``, faux ``ss``), sans jamais
lancer ce script en root ni rien télécharger.

    python3 configure-searxng-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-searxng-demande.service)
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import stat
import subprocess
import sys
import time

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/searxng-serveur')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/searxng-serveur.json')
ENV = PurePosixPath('/etc/axiorhub-mail-agent/searxng.env')         # clé secrète de l'instance (0600, lue par systemd seulement)
REGLAGES = PurePosixPath('/etc/axiorhub-searxng')
FICHIER_REGLAGES = REGLAGES / 'settings.yml'
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py, openwebui-root.py et les autres lanceurs
SERVICE = 'axiorhub-mail'
NOM_UNITE = 'axiorhub-searxng.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
CONTENEUR = 'axiorhub-searxng'
IMAGE = 'docker.io/searxng/searxng'
VERSION_SEARXNG = '2026.12.11-810901eb5'
REVISION = '810901eb5'
EMPREINTE_IMAGE = '67af0a37a3c4e391971a4926940070a1716b28100922ca4275e759d650391c9e'
RELEVE = 'relevée le 2026-12-12 sur Docker Hub (index multi-architecture : amd64, arm64, arm/v7)'
TAILLE_ESTIMEE = 104_000_000
PORT_INTERNE = 8080
PORT_DEBUT = 8740
PORTS_EXCLUS = frozenset((8769, 8771, 8795, 8797, 8799, 8888, 8890))
ESPACE_MIN = 1024 ** 3
MEMOIRE_CONTENEUR = '1g'
PROCESSUS_MAX = 256
MAX_DEMANDE = 4096
DELAI_SANTE = 90
# Moteurs proposés : (nom SearXNG, libellé, nature). « api » : interface publique prévue pour être interrogée par programme ;
# « pages » : SearXNG lit les pages de résultats du moteur, ce que ses conditions d'utilisation peuvent interdire (choix de l'administrateur).
MOTEURS = (('wikipedia', 'Wikipédia', 'api'), ('wikidata', 'Wikidata', 'api'), ('wikisource', 'Wikisource', 'api'),
           ('mojeek', 'Mojeek', 'pages'), ('qwant', 'Qwant', 'pages'), ('duckduckgo', 'DuckDuckGo', 'pages'), ('brave', 'Brave', 'pages'),
           ('startpage', 'Startpage', 'pages'), ('bing', 'Bing', 'pages'))
NOMS_MOTEURS = tuple(m[0] for m in MOTEURS)
MOTEURS_DEFAUT = ('wikipedia', 'wikidata')
ACTIONS = ('preparer', 'installer', 'regler', 'demarrer', 'arreter', 'mettre_a_jour', 'desinstaller')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
PARAMETRES = {'empreinte': 'hex64', 'moteurs': 'moteurs', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': ('moteurs',), 'installer': ('empreinte', 'moteurs'), 'regler': ('moteurs',), 'mettre_a_jour': ('empreinte',),
                     'demarrer': (), 'arreter': (), 'desinstaller': ('supprimer_donnees',)}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',), 'regler': ('moteurs',)}
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours')
RESTE_A_VERIFIER = (
    'Installation complète sur le serveur de banc (Docker réel, image téléchargée, service démarré) : pas encore faite.',
    'Réponse JSON de l’instance avec les moteurs choisis, et suspension effective d’un moteur en échec.',
)


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference_image(version=None, empreinte=None):
    return '%s:%s@sha256:%s' % (IMAGE, version or VERSION_SEARXNG, empreinte or EMPREINTE_IMAGE)


# ================================================================================================ validation (sans effet)
def _moteurs(valeur):
    if not isinstance(valeur, list) or not valeur or len(valeur) > len(NOMS_MOTEURS) or any(not isinstance(x, str) or x not in NOMS_MOTEURS for x in valeur):
        raise Refus('valeur_invalide')
    return [m for m in NOMS_MOTEURS if m in valeur]          # ordre de la liste fermée, sans doublon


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
            valeur, genre = data[nom], PARAMETRES[nom]
            if genre == 'hex64' and not (isinstance(valeur, str) and HEX64.fullmatch(valeur)):
                raise Refus('valeur_invalide')
            if genre == 'bool' and type(valeur) is not bool:
                raise Refus('valeur_invalide')
            propre[nom] = _moteurs(valeur) if genre == 'moteurs' else valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre


# ================================================================================================ contenus écrits (purs)
def contenu_reglages(moteurs, langue='fr', safesearch=1):
    """``settings.yml`` de l'instance : valeurs venues de listes fermées seulement (aucune chaîne de la demande n'y est recopiée)."""
    moteurs = _moteurs(list(moteurs))
    if langue not in ('fr', 'en', 'de', 'es') or safesearch not in (0, 1, 2):
        raise Refus('valeur_invalide')
    lignes = ['# AxiorHub Pilote — réglages de SearXNG écrits par configure-searxng-serveur.py (réécrits à chaque réglage : ne pas modifier ici)',
              'use_default_settings:', '  engines:', '    keep_only:'] + ['      - %s' % m for m in moteurs] + [
             'general:', '  instance_name: "SearXNG du cabinet"', '  debug: false', '  enable_metrics: false',
             'search:', '  safe_search: %d' % safesearch, '  default_lang: "%s"' % langue, '  autocomplete: ""',
             '  formats:', '    - html', '    - json',
             '  ban_time_on_fail: 30', '  max_ban_time_on_fail: 600',
             'server:', '  limiter: false              # limiteur : plafond horaire d’AxiorHub, seul client (boucle locale)',
             '  public_instance: false', '  image_proxy: false',
             'outgoing:', '  request_timeout: 4.0', '  max_request_timeout: 8.0',
             'ui:', '  query_in_title: false']
    return '\n'.join(lignes) + '\n'


def contenu_env(secret):
    if not re.fullmatch(r'[0-9a-f]{64}', str(secret or '')):
        raise Refus('secret_invalide')
    return '# AxiorHub Pilote — clé secrète de SearXNG (écrite par configure-searxng-serveur.py ; ne pas recopier)\nSEARXNG_SECRET=%s\n' % secret


def contenu_unite(port, version=None, empreinte=None):
    """Unité systemd : conteneur sans privilège, boucle locale seulement, journaux coupés, image figée jamais retéléchargée."""
    version, empreinte = version or VERSION_SEARXNG, empreinte or EMPREINTE_IMAGE
    if not isinstance(port, int) or not 1024 < port < 65536 or not HEX64.fullmatch(empreinte):
        raise Refus('valeur_invalide')
    run = ['/usr/bin/docker', 'run', '--rm', '--name', CONTENEUR, '--pull', 'never', '--log-driver', 'none',
           '--publish', '127.0.0.1:%d:%d' % (port, PORT_INTERNE), '--cap-drop', 'ALL', '--cap-add', 'CHOWN', '--cap-add', 'SETGID',
           '--cap-add', 'SETUID', '--security-opt', 'no-new-privileges:true', '--memory', MEMOIRE_CONTENEUR, '--pids-limit', str(PROCESSUS_MAX),
           '--env', 'SEARXNG_SECRET', '--env', 'SEARXNG_BASE_URL=http://127.0.0.1:%d/' % port,
           '--volume', '%s:/etc/searxng/settings.yml:ro' % FICHIER_REGLAGES, '--label', 'axiorhub=searxng', reference_image(version, empreinte)]
    return ('[Unit]\nDescription=AxiorHub Pilote — SearXNG du cabinet (boucle locale seulement, aucun journal des requêtes)\n'
            'After=docker.service network-online.target\nRequires=docker.service\n\n[Service]\nType=simple\n'
            'EnvironmentFile=%s\nExecStartPre=-/usr/bin/docker rm --force %s\nExecStart=%s\n'
            'ExecStop=/usr/bin/docker stop --time 10 %s\nRestart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n'
            % (ENV, CONTENEUR, ' '.join(run), CONTENEUR))


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    """Racine des fichiers (``/`` en vrai, un dossier simulé dans les essais), commandes, sonde HTTP vers 127.0.0.1 seulement."""

    def __init__(self, racine='/', executer=None, sonder=None, attendre=None):
        self.racine = Path(racine)
        self._executer = executer
        self._sonder = sonder
        self.attendre = attendre or time.sleep

    def chemin(self, p):
        return self.racine / str(p).replace(chr(92), '/').lstrip('/')

    def lancer(self, args, delai=1800):
        """(code, sortie) ; commande absente : (127, '')."""
        if self._executer:
            return self._executer(list(args))
        try:
            r = subprocess.run(list(args), capture_output=True, text=True, timeout=delai, check=False)
        except FileNotFoundError:
            return 127, ''
        except subprocess.TimeoutExpired:
            return 124, ''
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def sonder(self, port, chemin='/healthz'):
        """Code HTTP rendu par l'instance sur la boucle locale (0 si elle ne répond pas). Jamais une autre adresse."""
        if self._sonder:
            return self._sonder(port, chemin)
        import http.client
        conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=5)
        try:
            conn.request('GET', chemin)
            return conn.getresponse().status
        except OSError:
            return 0
        finally:
            conn.close()


# ================================================================================================ mesure (lecture seule)
def ecoutes(systeme):
    """[(adresse, port)] des sockets TCP en écoute (``ss -Hltn``) ; illisible : ``Refus``."""
    code, sortie = systeme.lancer(['ss', '-Hltn'])
    if code:
        raise Refus('ports_illisibles')
    out = []
    for ligne in sortie.splitlines():
        champs = ligne.split()
        if len(champs) < 4:
            continue
        m = re.match(r'^\[?(.*?)\]?(?:%\S+)?:(\d+)$', champs[3])
        if m:
            out.append((m.group(1), int(m.group(2))))
    return out


def port_libre(occupes, debut=None):
    debut = debut or PORT_DEBUT
    pris = {p for _a, p in occupes}
    for p in range(debut, debut + 200):
        if p not in pris and p not in PORTS_EXCLUS:
            return p
    raise Refus('aucun_port_libre')


def ecoute_locale_seulement(occupes, port):
    """Vrai si le port n'écoute QUE sur la boucle locale (127.0.0.1 ou ::1) ; faux s'il n'écoute pas ou écoute ailleurs."""
    adresses = [a for a, p in occupes if p == port]
    return bool(adresses) and all(a in ('127.0.0.1', '::1') for a in adresses)


def disque_libre(systeme, p='/var/lib'):
    try:
        st = os.statvfs(str(systeme.chemin(p)))
        return st.f_bavail * st.f_frsize
    except (OSError, AttributeError):
        return None


def docker(systeme):
    code, v = systeme.lancer(['docker', 'version', '--format', '{{.Server.Version}}'])
    return v.strip()[:40] if code == 0 else ''


def empreintes_image(systeme, reference):
    """Empreintes (``RepoDigests``) de l'image locale ; [] si elle est absente ou illisible."""
    code, sortie = systeme.lancer(['docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', reference])
    if code:
        return []
    try:
        valeurs = json.loads(sortie.strip() or '[]')
    except ValueError:
        return []
    return [str(x) for x in valeurs if isinstance(x, str)] if isinstance(valeurs, list) else []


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
    if c.is_file() and not c.is_symlink():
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
def etat_service(systeme, prive):
    if not prive.get('installe'):
        return 'absent'
    _code, sortie = systeme.lancer(['systemctl', 'is-active', NOM_UNITE])
    return 'actif' if sortie.strip() == 'active' else 'arrete'


def preparer(systeme, prive, demande, etape, annule):
    """Récapitulatif : rien n'est téléchargé, installé ni changé (l'empreinte attendue est figée dans ce lanceur)."""
    etape('Docker')
    version_docker = docker(systeme)
    if not version_docker:
        raise Refus('docker_absent')
    etape('Port local libre')
    occupes = ecoutes(systeme)
    port = prive.get('port') if prive.get('installe') else port_libre(occupes)
    etape('Espace disque')
    libre = disque_libre(systeme)
    if annule():
        raise Refus('operation_annulee')
    moteurs = demande.get('moteurs') or prive.get('moteurs') or list(MOTEURS_DEFAUT)
    natures = {m: n for m, _l, n in MOTEURS}
    recap = {'le': maintenant(), 'version': VERSION_SEARXNG, 'revision': REVISION, 'image': IMAGE, 'empreinte': EMPREINTE_IMAGE, 'releve': RELEVE,
             'reference': reference_image(), 'taille_estimee': TAILLE_ESTIMEE, 'port': port, 'adresse': 'http://127.0.0.1:%d' % port,
             'moteurs': moteurs, 'moteurs_pages': [m for m in moteurs if natures.get(m) == 'pages'], 'docker': version_docker,
             'disque_libre': libre, 'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'duree_estimee_min': 5,
             'mise_a_jour': bool(prive.get('installe')) and prive.get('version') != VERSION_SEARXNG}
    return dict(prive, recapitulatif=recap)


def _tirer_image(systeme, etape, version=None, empreinte=None):
    version, empreinte = version or VERSION_SEARXNG, empreinte or EMPREINTE_IMAGE
    reference = reference_image(version, empreinte)
    etape('Image officielle de SearXNG %s téléchargée (empreinte vérifiée par Docker)' % version)
    code, _ = systeme.lancer(['docker', 'pull', reference], delai=1800)
    if code:
        raise Refus('telechargement_image_echoue')
    etape('Empreinte de l’image relue (sha256:%s…)' % empreinte[:12])
    if not any(d.endswith('@sha256:' + empreinte) for d in empreintes_image(systeme, reference)):
        raise Refus('empreinte_image_differente')


def _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=False):
    etape('Service SearXNG ' + ('redémarré' if redemarrer else 'démarré'))
    systeme.lancer(['systemctl', 'daemon-reload'])
    code, _ = systeme.lancer(['systemctl', 'restart' if redemarrer else 'enable', *([] if redemarrer else ['--now']), NOM_UNITE])
    if code:
        raise Refus('demarrage_searxng_echoue')
    etape('Réponse de l’instance sur 127.0.0.1:%d' % port)
    fin = time.monotonic() + DELAI_SANTE
    while systeme.sonder(port) != 200:
        if annule():
            raise Refus('operation_annulee')
        if time.monotonic() > fin:
            raise Refus('searxng_ne_repond_pas')
        systeme.attendre(2)
    etape('Écoute vérifiée : boucle locale seulement')
    if not ecoute_locale_seulement(ecoutes(systeme), port):
        systeme.lancer(['systemctl', 'stop', NOM_UNITE])
        raise Refus('ecoute_non_locale')


def _ecrire_reglages(systeme, moteurs):
    _ecrire_systeme(systeme, FICHIER_REGLAGES, contenu_reglages(moteurs), 0o644)


def installer(systeme, prive, demande, etape, annule, mettre_a_jour=False):
    recap = prive.get('recapitulatif') or {}
    if not recap.get('empreinte'):
        raise Refus('recapitulatif_requis')
    if demande['empreinte'] != recap['empreinte'] or demande['empreinte'] != EMPREINTE_IMAGE:
        raise Refus('empreinte_differente_du_recapitulatif')
    if mettre_a_jour and not prive.get('installe'):
        raise Refus('searxng_non_installe')
    if not mettre_a_jour and prive.get('installe'):
        raise Refus('searxng_deja_installe')
    port = prive.get('port') if mettre_a_jour else recap.get('port')
    if not isinstance(port, int):
        raise Refus('recapitulatif_requis')
    if not mettre_a_jour and port in {p for _a, p in ecoutes(systeme)}:
        raise Refus('port_pris')
    moteurs = (prive.get('moteurs') if mettre_a_jour else None) or demande.get('moteurs') or recap.get('moteurs') or list(MOTEURS_DEFAUT)
    _tirer_image(systeme, etape)
    if annule():
        raise Refus('operation_annulee')
    etape('Réglages sûrs écrits (moteurs : %s ; API JSON ; aucun journal des requêtes)' % ', '.join(moteurs))
    _ecrire_reglages(systeme, moteurs)
    if not systeme.chemin(ENV).is_file():
        _ecrire_systeme(systeme, ENV, contenu_env(secrets.token_hex(32)), 0o600)
    etape('Service systemd « %s » (image figée, boucle locale, sans privilège)' % NOM_UNITE)
    _ecrire_systeme(systeme, UNITE, contenu_unite(port), 0o644)
    if annule():
        raise Refus('operation_annulee')
    _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=mettre_a_jour)
    neuf = dict(prive, installe=True, version=VERSION_SEARXNG, revision=REVISION, empreinte_installee=EMPREINTE_IMAGE, port=port, moteurs=moteurs)
    neuf['installe_le' if not mettre_a_jour else 'mis_a_jour_le'] = maintenant()
    if mettre_a_jour and prive.get('version') and prive.get('version') != VERSION_SEARXNG:
        neuf['version_precedente'] = prive.get('version')          # ancienne image gardée (aucune suppression sans demande)
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'version': VERSION_SEARXNG, 'empreinte': EMPREINTE_IMAGE}])[-10:]
    neuf.pop('desinstalle_le', None)
    return neuf


def regler(systeme, prive, demande, etape, annule):
    moteurs = demande['moteurs']
    etape('Moteurs choisis : %s' % ', '.join(moteurs))
    _ecrire_reglages(systeme, moteurs)
    _demarrer_et_verifier(systeme, prive['port'], etape, annule, redemarrer=True)
    return dict(prive, moteurs=moteurs, regle_le=maintenant())


def desinstaller(systeme, prive, demande, etape):
    """Service arrêté et retiré ; réglages, clé et image GARDÉS sauf case « supprimer les données » cochée."""
    etape('Service SearXNG arrêté et retiré')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE])
    _retirer(systeme, UNITE)
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['docker', 'rm', '--force', CONTENEUR])
    supprimer = bool(demande.get('supprimer_donnees'))
    if supprimer:
        etape('Réglages, clé de l’instance et image supprimés (demande expresse)')
        _retirer(systeme, FICHIER_REGLAGES)
        _retirer(systeme, ENV)
        d = systeme.chemin(REGLAGES)
        if d.is_dir() and not d.is_symlink() and not any(d.iterdir()):
            d.rmdir()
        systeme.lancer(['docker', 'image', 'rm', reference_image(prive.get('version') or VERSION_SEARXNG, prive.get('empreinte_installee') or EMPREINTE_IMAGE)])
    else:
        etape('Réglages, clé de l’instance et image gardés')
    neuf = {k: v for k, v in prive.items() if k in ('empreintes', 'moteurs')}
    neuf['desinstalle_le'] = maintenant()
    return neuf


def traiter(systeme, demande, prive, etape, annule):
    """Exécute une demande validée ; rend le nouvel état privé. ``Refus`` : arrêt propre, l'état dit ce qui a été fait."""
    action = demande['action']
    if action == 'preparer':
        return preparer(systeme, prive, demande, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        return installer(systeme, prive, demande, etape, annule, mettre_a_jour=action == 'mettre_a_jour')
    if not prive.get('installe'):
        raise Refus('searxng_non_installe')
    if action == 'regler':
        return regler(systeme, prive, demande, etape, annule)
    if action in ('demarrer', 'arreter'):
        etape('SearXNG : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        code, _ = systeme.lancer(['systemctl', 'start' if action == 'demarrer' else 'stop', NOM_UNITE])
        if code:
            raise Refus('demarrage_searxng_echoue' if action == 'demarrer' else 'arret_searxng_echoue')
        return dict(prive)
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'revision', 'port', 'moteurs', 'installe_le', 'mis_a_jour_le', 'regle_le',
                                     'empreinte_installee', 'version_precedente', 'desinstalle_le')}
    pub['adresse'] = 'http://127.0.0.1:%d' % prive['port'] if prive.get('installe') and isinstance(prive.get('port'), int) else ''
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'version', 'revision', 'image', 'empreinte', 'releve', 'reference', 'taille_estimee',
                                                      'port', 'adresse', 'moteurs', 'moteurs_pages', 'docker', 'disque_libre', 'disque_suffisant',
                                                      'duree_estimee_min', 'mise_a_jour')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['service'] = etat_service(systeme, prive)
    pub['version_figee'] = VERSION_SEARXNG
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


def appliquer_demande(dossier=None, systeme=None, uid_service=None, gid_service=None, verrou_chemin=None):
    """Lancé par ``axiorhub-searxng-demande.service`` ; rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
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
UNITES_DEMANDE = ('axiorhub-searxng-demande.path', 'axiorhub-searxng-demande.service')
FICHIERS_LANCEUR = ('configure-searxng-serveur.py',)


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé sans commande à taper (appelé par la mise à jour d'AxiorHub, en root) : lanceur copié hors
    du dossier du code (root, 0755), unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé.
    Relancer remet à jour sans doublon. Rend ``{ecrits, active}`` ou ``False`` (pas de systemd). Rien n'est installé côté SearXNG."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de SearXNG depuis les Paramètres non installé.')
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
    sortie('Pilotage de SearXNG depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur SearXNG, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-searxng-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

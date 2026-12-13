#!/usr/bin/env python3
"""5.6.121 (lot DA, DA2) : lanceur ROOT de Docassemble sur le serveur installé par paquet, piloté par des boutons de Paramètres ›
Connexions (section « Questionnaires Docassemble ») — installation FACULTATIVE, aucune commande à taper. Même modèle que
``configure-searxng-serveur.py`` (5.6.121, lot SX) : l'interface (compte ``axiorhub-mail``, sans droits root) dépose une demande
``/var/lib/axiorhub-mail-agent/docassemble-serveur/demande.json`` ; ``axiorhub-docassemble-demande.path`` lance ce script en root, copié hors
du dossier du code (``/usr/local/lib/axiorhub-mail-agent/configure-docassemble-serveur.py``). Il ne retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : Docker, architecture, port libre, espace disque et mémoire
  MESURÉS, version figée, empreinte attendue, taille du téléchargement relevée), ``installer``, ``demarrer``, ``arreter``,
  ``mettre_a_jour``, ``creer_cle`` (nouvelle clé API pour AxiorHub), ``desinstaller`` ;
- paramètres typés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), ``supprimer_donnees``
  (case à cocher). Tout autre champ (commande, chemin, adresse, image, variable) est ignoré.

**Version figée et empreinte contrôlée.** Image officielle ``jhpyle/docassemble`` (seule image publiée par l'auteur de Docassemble, d'après
https://docassemble.org/docs/docker.html) à l'étiquette ``VERSION_DOCASSEMBLE`` (étiquette ``v1.10.20`` du dépôt), désignée par son
empreinte d'index ``sha256:EMPREINTE_IMAGE`` (``RELEVE`` : lue sur le registre SANS tirer l'image — en-tête ``Docker-Content-Digest`` du
manifeste et empreinte recalculée sur le manifeste reçu). ``docker pull image:étiquette@sha256:…`` vérifie lui-même le contenu reçu ; le
lanceur relit ensuite ``RepoDigests`` et refuse toute autre empreinte ; le service démarre avec ``--pull never``.

**Ce que Docassemble demande** (affiché AVANT toute installation) : téléchargement de ``TAILLES_TELECHARGEMENT`` octets selon
l'architecture (somme des couches compressées des manifestes relevés), et d'après la documentation officielle : image d'environ 4 Go,
conteneur d'environ 10 Go sur le disque, au moins 4 Go de mémoire et 40 Go de disque, au moins 20 Go toujours libres. Le lanceur MESURE
l'espace libre et la mémoire du serveur ; un espace libre inférieur à ``ESPACE_MIN`` bloque l'installation ; une mémoire inférieure à
``MEMOIRE_RECOMMANDEE`` est signalée (recommandation de la documentation, pas un blocage).

**Écoute sur la boucle locale seulement** (``-p 127.0.0.1:<port>:80``, vérifiée après le démarrage avec ``ss`` : une écoute sur une autre
adresse fait tout arrêter). Choix : AxiorHub parle à l'instance par son API depuis le serveur même ; ouvrir des entretiens guidés à des
clients hors du cabinet demanderait de publier l'instance derrière le mandataire du cabinet (HTTPS, ``DAHOSTNAME``,
``BEHINDHTTPSLOADBALANCER``), ce que ces boutons ne font pas : c'est un réglage de l'hébergement, laissé à l'administrateur.

**Identifiants de l'instance** : mot de passe de l'administrateur de Docassemble et clé API d'amorçage (32 caractères, format exigé par
Docassemble) tirés au hasard, transmis à la PREMIÈRE initialisation par le fichier ``/configdata/initial_credentials`` (lu puis supprimé
par le conteneur, voie conseillée par la documentation plutôt que des variables d'environnement), gardés root seulement (0600). Après le
démarrage, la clé d'amorçage crée par l'API (``POST /api/user/api``) une clé dédiée « AxiorHub … », remise à l'interface dans un fichier
0600 du compte du service (``cle-axiorhub.json``) que « Relier AxiorHub à cette instance » range au coffre puis efface. Aucun secret dans
``etat.json`` ni au journal.

**Données** : volume Docker ``VOLUME`` (dossier de sauvegarde de Docassemble, ``/usr/share/docassemble/backup``), gardé à la mise à jour
et à la désinstallation sauf case « supprimer les données » cochée ; arrêt laissé à Docassemble pendant 600 s (sauvegarde propre).

**Non essayé sur un vrai serveur** au moment de l'écriture : ``RESTE_A_VERIFIER`` le dit. Les fonctions sont pures (système injecté) :
les essais les exercent sur une machine simulée (faux ``systemctl``, ``docker``, ``ss``, ``uname``, faux Docassemble), sans jamais
lancer ce script en root ni rien télécharger.

    python3 configure-docassemble-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-docassemble-demande.service)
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
import string
import subprocess
import sys
import time

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/docassemble-serveur')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/docassemble-serveur.json')
IDENTIFIANTS = PurePosixPath('/etc/axiorhub-mail-agent/docassemble-identifiants.json')   # root 0600 : mot de passe et clé d'amorçage
CONFIGDATA = PurePosixPath('/var/lib/axiorhub-docassemble/configdata')                     # monté en /configdata (root 0700)
FICHIER_INITIAL = CONFIGDATA / 'initial_credentials'
LIVRAISON = 'cle-axiorhub.json'                     # dans le dossier des demandes : 0600, compte du service, effacé par « Relier »
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py, openwebui-root.py et les autres lanceurs
SERVICE = 'axiorhub-mail'
NOM_UNITE = 'axiorhub-docassemble.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
CONTENEUR = 'axiorhub-docassemble'
VOLUME = 'axiorhub-docassemble-donnees'
IMAGE = 'docker.io/jhpyle/docassemble'
VERSION_DOCASSEMBLE = '1.10.20'
ETIQUETTE_DEPOT = 'v1.10.20'
EMPREINTE_IMAGE = '8ba2144d2b8d18ddd54ae6798176f2459e03b9d81d57a9d11067d50359c1b7ff'
RELEVE = ('relevée le 2026-12-12 sur registry-1.docker.io sans tirer l’image (en-tête Docker-Content-Digest du manifeste, empreinte '
          'recalculée sur le manifeste reçu ; index : amd64 et arm64 ; étiquette publiée le 2026-12-07)')
TAILLES_TELECHARGEMENT = {'amd64': 4_296_580_095, 'arm64': 4_053_836_714}    # somme des couches compressées (manifestes relevés le 2026-12-12)
ARCHITECTURES = {'x86_64': 'amd64', 'amd64': 'amd64', 'aarch64': 'arm64', 'arm64': 'arm64'}
DOC_IMAGE = 'environ 4 Go (documentation officielle)'
DOC_CONTENEUR = 'environ 10 Go de disque une fois démarré (documentation officielle)'
MEMOIRE_RECOMMANDEE = 4 * 1024 ** 3          # « at least 4GB of memory » (documentation officielle)
DISQUE_RECOMMANDE = 40 * 1000 ** 3            # « 40GB of hard drive space » (documentation officielle)
ESPACE_MIN = 20 * 1000 ** 3                   # « always have at least 20GB free » (documentation officielle) : en dessous, rien n'est installé
LICENCE = 'MIT (fichier LICENSE.txt du dépôt jhpyle/docassemble, étiquette v1.10.20, relu le 2026-12-12)'
DEPOT = 'https://github.com/jhpyle/docassemble'
IDENTIFIANT_ADMIN = '@'.join(('admin', 'example.com'))   # compte administrateur créé par défaut par Docassemble (create_tables.py)
PORT_INTERNE = 80
PORT_DEBUT = 8780
PORTS_EXCLUS = frozenset((8769, 8771, 8795, 8797, 8799, 8888, 8890))
MEMOIRE_CONTENEUR = '4g'
PROCESSUS_MAX = 4096
ARRET_SECONDES = 600                          # « docker stop -t 600 » : Docassemble sauvegarde avant de s'arrêter
MAX_DEMANDE = 4096
DELAI_SANTE = 1800                            # première initialisation longue (tables, paquets)
CHEMIN_SANTE = '/health_check?ready=1'        # 200 quand l'instance est prête (400 avant) ; route du code de Docassemble v1.10.20
ALPHABET_CLE = string.ascii_uppercase + string.digits
ACTIONS = ('preparer', 'installer', 'demarrer', 'arreter', 'mettre_a_jour', 'creer_cle', 'desinstaller')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
PARAMETRES = {'empreinte': 'hex64', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': (), 'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',), 'demarrer': (), 'arreter': (),
                     'creer_cle': (), 'desinstaller': ('supprimer_donnees',)}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',)}
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours')
RESTE_A_VERIFIER = (
    'Installation complète sur le serveur de banc (Docker réel, image d’environ 4 Go téléchargée, première initialisation) : pas encore faite.',
    'Création de la clé dédiée par POST /api/user/api avec la clé d’amorçage, puis test GET /api/user depuis AxiorHub, sur une vraie instance.',
    'Options du conteneur (mémoire bornée à 4 Go, nombre de processus, journaux coupés) à confirmer sous charge réelle.',
)


class Refus(Exception):
    pass


class RefusApres(Refus):
    """Refus survenu APRÈS un changement fait (instance installée et démarrée) : l'état privé ``prive`` est gardé, puis le motif rapporté."""

    def __init__(self, code, prive):
        super().__init__(code)
        self.prive = prive


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference_image(version=None, empreinte=None):
    return '%s:%s@sha256:%s' % (IMAGE, version or VERSION_DOCASSEMBLE, empreinte or EMPREINTE_IMAGE)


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
            valeur, genre = data[nom], PARAMETRES[nom]
            if genre == 'hex64' and not (isinstance(valeur, str) and HEX64.fullmatch(valeur)):
                raise Refus('valeur_invalide')
            if genre == 'bool' and type(valeur) is not bool:
                raise Refus('valeur_invalide')
            propre[nom] = valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre


# ================================================================================================ contenus écrits (purs)
def nouvelle_cle():
    """Clé API au format de Docassemble (32 caractères ; ``add_specific_api_key`` refuse toute autre longueur)."""
    return ''.join(secrets.choice(ALPHABET_CLE) for _ in range(32))


def nouveau_mot_de_passe():
    return 'Axh-' + ''.join(secrets.choice(string.ascii_letters + string.digits) for _ in range(24))


def contenu_initial(mot_de_passe, cle):
    """``/configdata/initial_credentials`` (lu par ``source`` dans le conteneur, puis supprimé par lui) : valeurs d'alphabets fermés."""
    if not re.fullmatch(r'Axh-[A-Za-z0-9]{24}', str(mot_de_passe or '')) or not re.fullmatch(r'[A-Z0-9]{32}', str(cle or '')):
        raise Refus('secret_invalide')
    return "DA_ADMIN_PASSWORD='%s'\nDA_ADMIN_API_KEY='%s'\n" % (mot_de_passe, cle)


def contenu_unite(port, version=None, empreinte=None):
    """Unité systemd : boucle locale seulement, journaux du conteneur coupés, image figée jamais retéléchargée, données dans un volume."""
    version, empreinte = version or VERSION_DOCASSEMBLE, empreinte or EMPREINTE_IMAGE
    if not isinstance(port, int) or not 1024 < port < 65536 or not HEX64.fullmatch(empreinte):
        raise Refus('valeur_invalide')
    run = ['/usr/bin/docker', 'run', '--rm', '--name', CONTENEUR, '--pull', 'never', '--log-driver', 'none',
           '--publish', '127.0.0.1:%d:%d' % (port, PORT_INTERNE), '--security-opt', 'no-new-privileges:true', '--memory', MEMOIRE_CONTENEUR,
           '--pids-limit', str(PROCESSUS_MAX), '--stop-timeout', str(ARRET_SECONDES), '--env', 'TIMEZONE=Europe/Paris',
           '--volume', '%s:/usr/share/docassemble/backup' % VOLUME, '--volume', '%s:/configdata' % CONFIGDATA,
           '--label', 'axiorhub=docassemble', reference_image(version, empreinte)]
    return ('[Unit]\nDescription=AxiorHub Pilote — Docassemble du cabinet (facultatif ; boucle locale seulement)\n'
            'After=docker.service network-online.target\nRequires=docker.service\n\n[Service]\nType=simple\n'
            'ExecStartPre=-/usr/bin/docker rm --force %s\nExecStart=%s\n'
            'ExecStop=/usr/bin/docker stop --time %d %s\nTimeoutStopSec=%d\nRestart=on-failure\nRestartSec=10\n\n[Install]\nWantedBy=multi-user.target\n'
            % (CONTENEUR, ' '.join(run), ARRET_SECONDES, CONTENEUR, ARRET_SECONDES + 60))


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    """Racine des fichiers (``/`` en vrai, un dossier simulé dans les essais), commandes, appels HTTP vers 127.0.0.1 seulement."""

    def __init__(self, racine='/', executer=None, appeler=None, attendre=None):
        self.racine = Path(racine)
        self._executer = executer
        self._appeler = appeler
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

    def appeler(self, port, methode, chemin, corps=None, cle=''):
        """(code HTTP, texte) rendu par l'instance sur la boucle locale ; (0, '') si elle ne répond pas. Jamais une autre adresse."""
        if self._appeler:
            return self._appeler(port, methode, chemin, corps, cle)
        import http.client
        conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=30)
        entetes = {'Accept': 'application/json'}
        if cle:
            entetes['X-API-Key'] = cle
        brut = None
        if corps is not None:
            brut = json.dumps(corps).encode('utf-8')
            entetes['Content-Type'] = 'application/json'
        try:
            conn.request(methode, chemin, body=brut, headers=entetes)
            r = conn.getresponse()
            return r.status, r.read(200_000).decode('utf-8', 'replace')
        except OSError:
            return 0, ''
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
    adresses = [a for a, p in occupes if p == port]
    return bool(adresses) and all(a in ('127.0.0.1', '::1') for a in adresses)


def disque_libre(systeme, p='/var/lib'):
    try:
        st = os.statvfs(str(systeme.chemin(p)))
        return st.f_bavail * st.f_frsize
    except (OSError, AttributeError):
        return None


def memoire_totale(systeme):
    """Octets de mémoire du serveur (``/proc/meminfo``, MemTotal) ; ``None`` si illisible."""
    try:
        for ligne in systeme.chemin('/proc/meminfo').read_text(encoding='ascii', errors='replace').splitlines():
            m = re.match(r'^MemTotal:\s+(\d+)\s*kB', ligne)
            if m:
                return int(m.group(1)) * 1024
    except OSError:
        return None
    return None


def architecture(systeme):
    code, sortie = systeme.lancer(['uname', '-m'])
    return ARCHITECTURES.get(sortie.strip()) if code == 0 else None


def docker(systeme):
    code, v = systeme.lancer(['docker', 'version', '--format', '{{.Server.Version}}'])
    return v.strip()[:40] if code == 0 else ''


def empreintes_image(systeme, reference):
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


def livrer_cle(dossier, livraison, uid=None, gid=None):
    """Clé dédiée remise à l'interface : ``cle-axiorhub.json`` 0600, propriété du compte du service (qu'il lit puis efface)."""
    _ecrire_dans(dossier, LIVRAISON, json.dumps(livraison, ensure_ascii=False), 0o600, uid=uid, gid=gid)


def annulation_demandee(dossier):
    return os.path.lexists(os.path.join(str(dossier), 'annulation'))


def _ecrire_systeme(systeme, chemin, contenu, mode=0o644):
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


def _lire_json(systeme, chemin):
    try:
        data = json.loads(systeme.chemin(chemin).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def lire_prive(systeme):
    return _lire_json(systeme, ETAT_PRIVE)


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
    """Récapitulatif : rien n'est téléchargé, installé ni changé ; espace disque et mémoire MESURÉS, taille du téléchargement relevée."""
    etape('Docker')
    version_docker = docker(systeme)
    if not version_docker:
        raise Refus('docker_absent')
    etape('Architecture du serveur')
    arch = architecture(systeme)
    if arch not in TAILLES_TELECHARGEMENT:
        raise Refus('architecture_non_prise_en_charge')
    etape('Port local libre')
    occupes = ecoutes(systeme)
    port = prive.get('port') if prive.get('installe') else port_libre(occupes)
    etape('Espace disque et mémoire mesurés')
    libre, memoire = disque_libre(systeme), memoire_totale(systeme)
    if annule():
        raise Refus('operation_annulee')
    recap = {'le': maintenant(), 'version': VERSION_DOCASSEMBLE, 'etiquette_depot': ETIQUETTE_DEPOT, 'image': IMAGE, 'empreinte': EMPREINTE_IMAGE,
             'releve': RELEVE, 'reference': reference_image(), 'architecture': arch, 'taille_telechargement': TAILLES_TELECHARGEMENT[arch],
             'doc_image': DOC_IMAGE, 'doc_conteneur': DOC_CONTENEUR, 'disque_recommande': DISQUE_RECOMMANDE, 'espace_min': ESPACE_MIN,
             'disque_libre': libre, 'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'memoire_totale': memoire,
             'memoire_recommandee': MEMOIRE_RECOMMANDEE, 'memoire_suffisante': memoire is None or memoire >= MEMOIRE_RECOMMANDEE,
             'port': port, 'adresse': 'http://127.0.0.1:%d' % port, 'docker': version_docker, 'licence': LICENCE, 'depot': DEPOT,
             'duree_estimee_min': 20, 'mise_a_jour': bool(prive.get('installe')) and prive.get('version') != VERSION_DOCASSEMBLE}
    return dict(prive, recapitulatif=recap)


def _tirer_image(systeme, etape, version=None, empreinte=None):
    version, empreinte = version or VERSION_DOCASSEMBLE, empreinte or EMPREINTE_IMAGE
    reference = reference_image(version, empreinte)
    etape('Image officielle de Docassemble %s téléchargée (empreinte vérifiée par Docker ; environ 4 Go)' % version)
    code, _ = systeme.lancer(['docker', 'pull', reference], delai=3600)
    if code:
        raise Refus('telechargement_image_echoue')
    etape('Empreinte de l’image relue (sha256:%s…)' % empreinte[:12])
    if not any(d.endswith('@sha256:' + empreinte) for d in empreintes_image(systeme, reference)):
        raise Refus('empreinte_image_differente')


def _attendre_pret(systeme, port, etape, annule):
    etape('Docassemble prêt sur 127.0.0.1:%d (première initialisation : plusieurs minutes)' % port)
    fin = time.monotonic() + DELAI_SANTE
    while systeme.appeler(port, 'GET', CHEMIN_SANTE)[0] != 200:
        if annule():
            raise Refus('operation_annulee')
        if time.monotonic() > fin:
            systeme.lancer(['systemctl', 'stop', NOM_UNITE])          # rien ne reste démarré à moitié : une nouvelle tentative repart propre
            raise Refus('docassemble_ne_repond_pas')
        systeme.attendre(5)


def _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=False):
    etape('Service Docassemble ' + ('redémarré' if redemarrer else 'démarré'))
    systeme.lancer(['systemctl', 'daemon-reload'])
    code, _ = systeme.lancer(['systemctl', 'restart' if redemarrer else 'enable', *([] if redemarrer else ['--now']), NOM_UNITE])
    if code:
        raise Refus('demarrage_docassemble_echoue')
    _attendre_pret(systeme, port, etape, annule)
    etape('Écoute vérifiée : boucle locale seulement')
    if not ecoute_locale_seulement(ecoutes(systeme), port):
        systeme.lancer(['systemctl', 'stop', NOM_UNITE])
        raise Refus('ecoute_non_locale')


def _identifiants(systeme):
    return _lire_json(systeme, IDENTIFIANTS)


def creer_cle_axiorhub(systeme, prive, etape, livrer):
    """Nouvelle clé API dédiée « AxiorHub … » créée par l'API de l'instance (``POST /api/user/api``) avec la clé d'amorçage (root seulement),
    puis remise à l'interface par ``livrer`` (fichier 0600 du compte du service). Rien n'est écrit dans l'état ni au journal."""
    ident = _identifiants(systeme)
    amorce = str(ident.get('cle_amorce') or '')
    if not re.fullmatch(r'[A-Z0-9]{32}', amorce):
        raise Refus('identifiants_absents')
    nom = 'AxiorHub %s %s' % (maintenant()[:19].replace('T', ' '), secrets.token_hex(2))
    etape('Clé API dédiée « %s » créée sur l’instance' % nom)
    code, texte = systeme.appeler(prive['port'], 'POST', '/api/user/api', {'name': nom, 'method': 'none'}, amorce)
    if code in (401, 403):
        raise Refus('cle_amorce_refusee')
    try:
        cle = json.loads(texte) if code == 200 else None
    except ValueError:
        cle = None
    if not isinstance(cle, str) or not re.fullmatch(r'[A-Za-z0-9]{16,128}', cle):
        raise Refus('creation_cle_echouee')
    livrer({'cle': cle, 'nom': nom, 'adresse': 'http://127.0.0.1:%d' % prive['port'], 'identifiant_admin': IDENTIFIANT_ADMIN,
            'mot_de_passe_admin': str(ident.get('mot_de_passe') or ''), 'le': maintenant()})
    etape('Clé remise à AxiorHub (fichier réservé au compte du service, effacé par « Relier AxiorHub à cette instance »)')
    return dict(prive, cle_creee_le=maintenant(), cle_nom=nom)


def installer(systeme, prive, demande, etape, annule, livrer, mettre_a_jour=False):
    recap = prive.get('recapitulatif') or {}
    if not recap.get('empreinte'):
        raise Refus('recapitulatif_requis')
    if demande['empreinte'] != recap['empreinte'] or demande['empreinte'] != EMPREINTE_IMAGE:
        raise Refus('empreinte_differente_du_recapitulatif')
    if mettre_a_jour and not prive.get('installe'):
        raise Refus('docassemble_non_installe')
    if not mettre_a_jour and prive.get('installe'):
        raise Refus('docassemble_deja_installe')
    port = prive.get('port') if mettre_a_jour else recap.get('port')
    if not isinstance(port, int):
        raise Refus('recapitulatif_requis')
    if not mettre_a_jour and port in {p for _a, p in ecoutes(systeme)}:
        raise Refus('port_pris')
    libre = disque_libre(systeme)
    if libre is not None and libre < ESPACE_MIN:
        raise Refus('disque_insuffisant')
    _tirer_image(systeme, etape)
    if annule():
        raise Refus('operation_annulee')
    nouvelle_instance = not _identifiants(systeme).get('cle_amorce')
    if nouvelle_instance:
        etape('Identifiants de l’instance tirés au hasard (gardés par root ; transmis une seule fois au conteneur, qui efface le fichier)')
        mot_de_passe, amorce = nouveau_mot_de_passe(), nouvelle_cle()
        _ecrire_systeme(systeme, IDENTIFIANTS, json.dumps({'mot_de_passe': mot_de_passe, 'cle_amorce': amorce, 'le': maintenant()}), 0o600)
        systeme.chemin(CONFIGDATA).mkdir(parents=True, exist_ok=True)
        if hasattr(os, 'chmod'):
            os.chmod(str(systeme.chemin(CONFIGDATA)), 0o700)
        _ecrire_systeme(systeme, FICHIER_INITIAL, contenu_initial(mot_de_passe, amorce), 0o600)
    else:
        etape('Identifiants de l’instance déjà présents : gardés (données de l’instance conservées)')
    etape('Service systemd « %s » (image figée, boucle locale, données dans le volume %s)' % (NOM_UNITE, VOLUME))
    _ecrire_systeme(systeme, UNITE, contenu_unite(port), 0o644)
    if annule():
        raise Refus('operation_annulee')
    _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=mettre_a_jour)
    neuf = dict(prive, installe=True, version=VERSION_DOCASSEMBLE, empreinte_installee=EMPREINTE_IMAGE, port=port)
    neuf['installe_le' if not mettre_a_jour else 'mis_a_jour_le'] = maintenant()
    if mettre_a_jour and prive.get('version') and prive.get('version') != VERSION_DOCASSEMBLE:
        neuf['version_precedente'] = prive.get('version')          # ancienne image gardée (aucune suppression sans demande)
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'version': VERSION_DOCASSEMBLE, 'empreinte': EMPREINTE_IMAGE}])[-10:]
    neuf.pop('desinstalle_le', None)
    if not mettre_a_jour:
        try:
            neuf = creer_cle_axiorhub(systeme, neuf, etape, livrer)
        except Refus as ex:          # instance installée et en marche : gardée ; la clé se recrée par « Créer une clé API pour AxiorHub »
            raise RefusApres(str(ex), neuf) from None
    return neuf


def desinstaller(systeme, prive, demande, etape):
    """Service arrêté et retiré ; données (volume), identifiants et image GARDÉS sauf case « supprimer les données » cochée."""
    etape('Service Docassemble arrêté (sauvegarde laissée à Docassemble) et retiré')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE])
    _retirer(systeme, UNITE)
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['docker', 'rm', '--force', CONTENEUR])
    if demande.get('supprimer_donnees'):
        etape('Données de l’instance (volume), identifiants et image supprimés (demande expresse)')
        systeme.lancer(['docker', 'volume', 'rm', VOLUME])
        _retirer(systeme, IDENTIFIANTS)
        _retirer(systeme, FICHIER_INITIAL)
        d = systeme.chemin(CONFIGDATA)
        if d.is_dir() and not d.is_symlink() and not any(d.iterdir()):
            d.rmdir()
        systeme.lancer(['docker', 'image', 'rm', reference_image(prive.get('version') or VERSION_DOCASSEMBLE, prive.get('empreinte_installee') or EMPREINTE_IMAGE)])
    else:
        etape('Données de l’instance (volume %s), identifiants et image gardés' % VOLUME)
    neuf = {k: v for k, v in prive.items() if k in ('empreintes',)}
    neuf['desinstalle_le'] = maintenant()
    neuf['donnees_gardees'] = not demande.get('supprimer_donnees')
    return neuf


def traiter(systeme, demande, prive, etape, annule, livrer):
    """Exécute une demande validée ; rend le nouvel état privé. ``Refus`` : arrêt propre, l'état dit ce qui a été fait."""
    action = demande['action']
    if action == 'preparer':
        return preparer(systeme, prive, demande, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        return installer(systeme, prive, demande, etape, annule, livrer, mettre_a_jour=action == 'mettre_a_jour')
    if not prive.get('installe'):
        raise Refus('docassemble_non_installe')
    if action in ('demarrer', 'arreter'):
        etape('Docassemble : %s' % ('démarrage' if action == 'demarrer' else 'arrêt (sauvegarde laissée à Docassemble, jusqu’à 10 minutes)'))
        code, _ = systeme.lancer(['systemctl', 'start' if action == 'demarrer' else 'stop', NOM_UNITE])
        if code:
            raise Refus('demarrage_docassemble_echoue' if action == 'demarrer' else 'arret_docassemble_echoue')
        return dict(prive)
    if action == 'creer_cle':
        if etat_service(systeme, prive) != 'actif':
            raise Refus('docassemble_arrete')
        return creer_cle_axiorhub(systeme, prive, etape, livrer)
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere, dossier=None):
    """Ce que l'interface lit (``etat.json``) : aucun secret."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'port', 'installe_le', 'mis_a_jour_le', 'empreinte_installee', 'version_precedente',
                                     'desinstalle_le', 'donnees_gardees', 'cle_creee_le', 'cle_nom')}
    pub['adresse'] = 'http://127.0.0.1:%d' % prive['port'] if prive.get('installe') and isinstance(prive.get('port'), int) else ''
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'version', 'etiquette_depot', 'image', 'empreinte', 'releve', 'reference', 'architecture',
                                                      'taille_telechargement', 'doc_image', 'doc_conteneur', 'disque_recommande', 'espace_min',
                                                      'disque_libre', 'disque_suffisant', 'memoire_totale', 'memoire_recommandee',
                                                      'memoire_suffisante', 'port', 'adresse', 'docker', 'licence', 'depot', 'duree_estimee_min',
                                                      'mise_a_jour')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['service'] = etat_service(systeme, prive)
    pub['version_figee'] = VERSION_DOCASSEMBLE
    pub['volume'] = VOLUME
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
    """Lancé par ``axiorhub-docassemble-demande.service`` ; rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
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

        def livrer(livraison):
            livrer_cle(dossier, livraison, uid=uid_service, gid=gid_service)
        with verrou(verrou_chemin):
            prive = traiter(systeme, demande, prive, etape, lambda: annulation_demandee(dossier), livrer)
        ecrire_prive(systeme, prive)
        rapport.update(etat='reussie', fin=maintenant())
    except Refus as ex:
        if isinstance(ex, RefusApres):
            prive = ex.prive
            try:
                ecrire_prive(systeme, prive)
            except (OSError, Refus):
                rapport['etat_prive_non_ecrit'] = True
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
UNITES_DEMANDE = ('axiorhub-docassemble-demande.path', 'axiorhub-docassemble-demande.service')
FICHIERS_LANCEUR = ('configure-docassemble-serveur.py',)


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé sans commande à taper (appelé par la mise à jour d'AxiorHub, en root) : lanceur copié hors
    du dossier du code (root, 0755), unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé.
    Relancer remet à jour sans doublon. Rend ``{ecrits, active}`` ou ``False`` (pas de systemd). RIEN n'est installé côté Docassemble."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de Docassemble depuis les Paramètres non installé.')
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
    sortie('Pilotage de Docassemble depuis les Paramètres d’AxiorHub installé (Docassemble lui-même n’est pas installé).')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur Docassemble (facultatif), demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-docassemble-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

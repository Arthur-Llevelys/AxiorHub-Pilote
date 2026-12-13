#!/usr/bin/env python3
"""5.6.121 (lot SG, SG1) : lanceur ROOT de DocuSeal (AGPL-3.0) sur le serveur installé par paquet, piloté par des boutons de
Paramètres › Connexions — aucune commande à taper. Même modèle que ``configure-searxng-serveur.py`` (5.6.121, lot SX) : l'interface (compte
``axiorhub-mail``, sans droits root) dépose une demande ``/var/lib/axiorhub-mail-agent/docuseal-serveur/demande.json`` ;
``axiorhub-docuseal-demande.path`` lance ce script en root, copié hors du dossier du code
(``/usr/local/lib/axiorhub-mail-agent/configure-docuseal-serveur.py``). Il ne retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : Docker présent, port libre, espace disque, mémoire, version
  figée, empreinte attendue, exposition), ``installer``, ``regler`` (exposition), ``demarrer``, ``arreter``, ``mettre_a_jour``,
  ``desinstaller`` ;
- paramètres typés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), exposition (``boucle`` ou
  ``mandataire``), adresse publique (https://nom-d-hote, sans chemin), ``supprimer_donnees`` (case à cocher). Tout autre champ est ignoré.

**Version figée et empreinte contrôlée.** Image officielle ``docuseal/docuseal`` à l'étiquette ``VERSION_DOCUSEAL``, désignée par son
empreinte d'index ``sha256:EMPREINTE_IMAGE`` (``RELEVE`` : lue sur le registre, jamais devinée). ``docker pull`` d'une référence
``image:étiquette@sha256:…`` vérifie lui-même le contenu reçu ; le lanceur relit ensuite ``RepoDigests`` et refuse toute autre empreinte ;
le service démarre avec ``--pull never``. Si l'empreinte n'était pas relevée (« à relever »), l'installation serait REFUSÉE.

**Exposition** : le conteneur n'écoute QUE sur la boucle locale (``-p 127.0.0.1:<port>:3000``, vérifié après le démarrage) ; en mode
``mandataire``, le mandataire inverse du cabinet (Apache ou nginx déjà devant AxiorHub) publie l'adresse https déclarée, que DocuSeal met dans
ses liens de signature (``HOST``, ``FORCE_SSL``) ; ce lanceur ne modifie PAS le mandataire (exemple de configuration affiché à l'écran). En
mode ``boucle`` seul, les signataires extérieurs ne peuvent pas ouvrir les liens : l'écran le dit.

**Données** : base et fichiers de DocuSeal dans ``/var/lib/axiorhub-docuseal`` (documents signés, journaux d'audit) : jamais supprimés sauf
case « supprimer aussi les données » cochée à la désinstallation (définitif, annoncé). Clé secrète de l'instance aléatoire, fichier 0600 lu
par systemd (``EnvironmentFile``), jamais dans ``etat.json`` ni au journal. Conteneur sans privilège superflu, mémoire et processus bornés.

**Non essayé sur un vrai serveur** au moment de l'écriture : ``RESTE_A_VERIFIER`` le dit. Les fonctions sont pures (système injecté) : les
essais les exercent sur une machine simulée (faux ``systemctl``, faux ``docker``, faux ``ss``), sans jamais lancer ce script en root ni rien
télécharger.

    python3 configure-docuseal-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-docuseal-demande.service)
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

DOSSIER = Path('/var/lib/axiorhub-mail-agent/docuseal-serveur')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/docuseal-serveur.json')
ENV = PurePosixPath('/etc/axiorhub-mail-agent/docuseal.env')
DONNEES = PurePosixPath('/var/lib/axiorhub-docuseal')
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py et les autres lanceurs
SERVICE = 'axiorhub-mail'
NOM_UNITE = 'axiorhub-docuseal.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
CONTENEUR = 'axiorhub-docuseal'
IMAGE = 'docker.io/docuseal/docuseal'
VERSION_DOCUSEAL = '3.4.2'
EMPREINTE_IMAGE = '584721be5dc8ca58cbb91213d0e1f8e80ac661593fc3f33f0796d9f00f6425bd'
RELEVE = ('relevée le 2026-12-12 sur Docker Hub (étiquette 3.4.2) et confirmée sur le registre (en-tête Docker-Content-Digest) ; '
          'index multi-architecture : amd64, arm64')
LICENCE = 'AGPL-3.0 (DocuSeal, logiciel libre ; utilisé tel quel, non modifié)'
TAILLE_ESTIMEE = 251_000_000            # téléchargement compressé (amd64), d'après le registre
ESPACE_MIN = 3 * 1024 ** 3
MEMOIRE_CONTENEUR = '2g'
MEMOIRE_CONSEILLEE = 2 * 1024 ** 3
PROCESSUS_MAX = 512
PORT_INTERNE = 3000
PORT_DEBUT = 8750
PORTS_EXCLUS = frozenset((8769, 8771, 8795, 8797, 8799, 8888, 8890))
MAX_DEMANDE = 4096
DELAI_SANTE = 180
ACTIONS = ('preparer', 'installer', 'regler', 'demarrer', 'arreter', 'mettre_a_jour', 'desinstaller')
EXPOSITIONS = ('boucle', 'mandataire')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
HOTE = re.compile(r'^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$')
PARAMETRES = {'empreinte': 'hex64', 'exposition': 'exposition', 'adresse_publique': 'adresse', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': ('exposition', 'adresse_publique'), 'installer': ('empreinte', 'exposition', 'adresse_publique'),
                     'regler': ('exposition', 'adresse_publique'), 'mettre_a_jour': ('empreinte',), 'demarrer': (), 'arreter': (),
                     'desinstaller': ('supprimer_donnees',)}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',), 'regler': ('exposition',)}
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours', 'adresse_publique_requise', 'empreinte_a_relever')
RESTE_A_VERIFIER = (
    'Installation complète sur le serveur de banc (Docker réel, image téléchargée, service démarré) : pas encore faite.',
    'Variables HOST et FORCE_SSL derrière le mandataire du cabinet, droits du dossier /data du conteneur, premier compte administrateur.',
)


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference_image(version=None, empreinte=None):
    return '%s:%s@sha256:%s' % (IMAGE, version or VERSION_DOCUSEAL, empreinte or EMPREINTE_IMAGE)


def empreinte_relevee():
    return bool(HEX64.fullmatch(EMPREINTE_IMAGE or ''))


# ================================================================================================ validation (sans effet)
def adresse_publique(valeur):
    """``https://hote`` (minuscules, sans port, chemin, paramètre ni identifiant) ou ``Refus``."""
    v = str(valeur or '').strip().rstrip('/')
    m = re.fullmatch(r'https://([a-z0-9.-]+)', v)
    if not m or not HOTE.fullmatch(m.group(1)):
        raise Refus('valeur_invalide')
    return v


def valider_demande(data):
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
            if genre == 'exposition' and valeur not in EXPOSITIONS:
                raise Refus('valeur_invalide')
            propre[nom] = adresse_publique(valeur) if genre == 'adresse' else valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    if propre.get('exposition') == 'mandataire' and not propre.get('adresse_publique'):
        raise Refus('adresse_publique_requise')
    if propre.get('exposition') == 'boucle':
        propre.pop('adresse_publique', None)
    return propre


# ================================================================================================ contenus écrits (purs)
def contenu_env(secret, port, exposition='boucle', publique=''):
    if not re.fullmatch(r'[0-9a-f]{128}', str(secret or '')) or not isinstance(port, int):
        raise Refus('valeur_invalide')
    if exposition == 'mandataire':
        hote, ssl = re.sub(r'^https://', '', adresse_publique(publique)), 'true'
    else:
        hote, ssl = '127.0.0.1:%d' % port, 'false'
    return ('# AxiorHub Pilote — réglages de DocuSeal (écrits par configure-docuseal-serveur.py ; ne pas recopier)\n'
            'SECRET_KEY_BASE=%s\nHOST=%s\nFORCE_SSL=%s\n' % (secret, hote, ssl))


def contenu_unite(port, version=None, empreinte=None):
    version, empreinte = version or VERSION_DOCUSEAL, empreinte or EMPREINTE_IMAGE
    if not isinstance(port, int) or not 1024 < port < 65536 or not HEX64.fullmatch(empreinte):
        raise Refus('valeur_invalide')
    run = ['/usr/bin/docker', 'run', '--rm', '--name', CONTENEUR, '--pull', 'never', '--log-driver', 'none',
           '--publish', '127.0.0.1:%d:%d' % (port, PORT_INTERNE), '--cap-drop', 'ALL', '--cap-add', 'CHOWN', '--cap-add', 'SETGID',
           '--cap-add', 'SETUID', '--cap-add', 'DAC_OVERRIDE', '--cap-add', 'FOWNER', '--security-opt', 'no-new-privileges:true',
           '--memory', MEMOIRE_CONTENEUR, '--pids-limit', str(PROCESSUS_MAX), '--env', 'SECRET_KEY_BASE', '--env', 'HOST', '--env', 'FORCE_SSL',
           '--volume', '%s:/data' % DONNEES, '--label', 'axiorhub=docuseal', reference_image(version, empreinte)]
    return ('[Unit]\nDescription=AxiorHub Pilote — DocuSeal du cabinet (signature électronique simple ; boucle locale seulement)\n'
            'After=docker.service network-online.target\nRequires=docker.service\n\n[Service]\nType=simple\n'
            'EnvironmentFile=%s\nExecStartPre=-/usr/bin/docker rm --force %s\nExecStart=%s\n'
            'ExecStop=/usr/bin/docker stop --time 20 %s\nRestart=on-failure\nRestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n'
            % (ENV, CONTENEUR, ' '.join(run), CONTENEUR))


def exemple_mandataire(port, publique):
    """Exemple (affiché, jamais appliqué) de publication par le mandataire Apache du cabinet."""
    hote = re.sub(r'^https://', '', adresse_publique(publique))
    return ('<VirtualHost *:443>\n  ServerName %s\n  ProxyPreserveHost On\n  RequestHeader set X-Forwarded-Proto "https"\n'
            '  ProxyPass / http://127.0.0.1:%d/\n  ProxyPassReverse / http://127.0.0.1:%d/\n  # certificat TLS du cabinet (SSLCertificateFile, SSLCertificateKeyFile)\n'
            '</VirtualHost>\n') % (hote, port, port)


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    def __init__(self, racine='/', executer=None, sonder=None, attendre=None, memoire=None):
        self.racine = Path(racine)
        self._executer = executer
        self._sonder = sonder
        self._memoire = memoire
        self.attendre = attendre or time.sleep

    def chemin(self, p):
        return self.racine / str(p).replace(chr(92), '/').lstrip('/')

    def lancer(self, args, delai=1800):
        if self._executer:
            return self._executer(list(args))
        try:
            r = subprocess.run(list(args), capture_output=True, text=True, timeout=delai, check=False)
        except FileNotFoundError:
            return 127, ''
        except subprocess.TimeoutExpired:
            return 124, ''
        return r.returncode, (r.stdout or '') + (r.stderr or '')

    def sonder(self, port, chemin='/'):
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

    def memoire(self):
        if self._memoire is not None:
            return self._memoire
        try:
            with open('/proc/meminfo', encoding='ascii') as f:
                for ligne in f:
                    if ligne.startswith('MemTotal:'):
                        return int(ligne.split()[1]) * 1024
        except (OSError, ValueError):
            return None
        return None


# ================================================================================================ mesure (lecture seule)
def ecoutes(systeme):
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
    _ecrire_dans(dossier, 'etat.json', json.dumps(etat, ensure_ascii=False), 0o640, uid=0 if gid is not None else None, gid=gid)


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
    """Récapitulatif : rien n'est téléchargé, installé ni changé."""
    etape('Docker')
    version_docker = docker(systeme)
    if not version_docker:
        raise Refus('docker_absent')
    etape('Port local libre')
    occupes = ecoutes(systeme)
    port = prive.get('port') if prive.get('installe') else port_libre(occupes)
    etape('Espace disque et mémoire')
    libre = disque_libre(systeme)
    memoire = systeme.memoire()
    if annule():
        raise Refus('operation_annulee')
    exposition = demande.get('exposition') or prive.get('exposition') or 'boucle'
    publique = demande.get('adresse_publique') or (prive.get('adresse_publique') if exposition == 'mandataire' else '') or ''
    recap = {'le': maintenant(), 'version': VERSION_DOCUSEAL, 'image': IMAGE, 'empreinte': EMPREINTE_IMAGE if empreinte_relevee() else '',
             'empreinte_relevee': empreinte_relevee(), 'releve': RELEVE, 'licence': LICENCE, 'reference': reference_image() if empreinte_relevee() else '',
             'taille_estimee': TAILLE_ESTIMEE, 'port': port, 'adresse': 'http://127.0.0.1:%d' % port, 'exposition': exposition, 'adresse_publique': publique,
             'mandataire': exemple_mandataire(port, publique) if exposition == 'mandataire' and publique else '', 'docker': version_docker,
             'disque_libre': libre, 'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'memoire': memoire,
             'memoire_suffisante': memoire is None or memoire >= MEMOIRE_CONSEILLEE, 'memoire_conteneur': MEMOIRE_CONTENEUR, 'duree_estimee_min': 10,
             'donnees': str(DONNEES), 'mise_a_jour': bool(prive.get('installe')) and prive.get('version') != VERSION_DOCUSEAL}
    return dict(prive, recapitulatif=recap)


def _tirer_image(systeme, etape):
    if not empreinte_relevee():
        raise Refus('empreinte_a_relever')
    reference = reference_image()
    etape('Image officielle de DocuSeal %s téléchargée (empreinte vérifiée par Docker)' % VERSION_DOCUSEAL)
    code, _ = systeme.lancer(['docker', 'pull', reference], delai=1800)
    if code:
        raise Refus('telechargement_image_echoue')
    etape('Empreinte de l’image relue (sha256:%s…)' % EMPREINTE_IMAGE[:12])
    if not any(d.endswith('@sha256:' + EMPREINTE_IMAGE) for d in empreintes_image(systeme, reference)):
        raise Refus('empreinte_image_differente')


def _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=False):
    etape('Service DocuSeal ' + ('redémarré' if redemarrer else 'démarré'))
    systeme.lancer(['systemctl', 'daemon-reload'])
    code, _ = systeme.lancer(['systemctl', 'restart' if redemarrer else 'enable', *([] if redemarrer else ['--now']), NOM_UNITE])
    if code:
        raise Refus('demarrage_docuseal_echoue')
    etape('Réponse de l’instance sur 127.0.0.1:%d' % port)
    fin = time.monotonic() + DELAI_SANTE
    while not 200 <= systeme.sonder(port) < 400:
        if annule():
            raise Refus('operation_annulee')
        if time.monotonic() > fin:
            raise Refus('docuseal_ne_repond_pas')
        systeme.attendre(2)
    etape('Écoute vérifiée : boucle locale seulement')
    if not ecoute_locale_seulement(ecoutes(systeme), port):
        systeme.lancer(['systemctl', 'stop', NOM_UNITE])
        raise Refus('ecoute_non_locale')


def _ecrire_env(systeme, prive, port, exposition, publique):
    secret = prive.get('_secret_present') and systeme.chemin(ENV).is_file()
    if secret:
        try:
            ancien = re.search(r'^SECRET_KEY_BASE=([0-9a-f]{128})$', systeme.chemin(ENV).read_text(encoding='utf-8'), re.M).group(1)
        except (OSError, AttributeError):
            ancien = secrets.token_hex(64)
    else:
        ancien = secrets.token_hex(64)
    _ecrire_systeme(systeme, ENV, contenu_env(ancien, port, exposition, publique), 0o600)


def installer(systeme, prive, demande, etape, annule, mettre_a_jour=False):
    if not empreinte_relevee():
        raise Refus('empreinte_a_relever')
    recap = prive.get('recapitulatif') or {}
    if not recap.get('empreinte'):
        raise Refus('recapitulatif_requis')
    if demande['empreinte'] != recap['empreinte'] or demande['empreinte'] != EMPREINTE_IMAGE:
        raise Refus('empreinte_differente_du_recapitulatif')
    if mettre_a_jour and not prive.get('installe'):
        raise Refus('docuseal_non_installe')
    if not mettre_a_jour and prive.get('installe'):
        raise Refus('docuseal_deja_installe')
    port = prive.get('port') if mettre_a_jour else recap.get('port')
    if not isinstance(port, int):
        raise Refus('recapitulatif_requis')
    if not mettre_a_jour and port in {p for _a, p in ecoutes(systeme)}:
        raise Refus('port_pris')
    exposition = (prive.get('exposition') if mettre_a_jour else None) or demande.get('exposition') or recap.get('exposition') or 'boucle'
    publique = (prive.get('adresse_publique') if mettre_a_jour else None) or demande.get('adresse_publique') or recap.get('adresse_publique') or ''
    if exposition == 'mandataire' and not publique:
        raise Refus('adresse_publique_requise')
    _tirer_image(systeme, etape)
    if annule():
        raise Refus('operation_annulee')
    etape('Dossier des données : %s (gardé à la désinstallation)' % DONNEES)
    systeme.chemin(DONNEES).mkdir(parents=True, exist_ok=True)
    etape('Réglages écrits (exposition : %s ; clé secrète de l’instance au coffre du système)' % ('mandataire du cabinet, ' + publique if exposition == 'mandataire' else 'boucle locale'))
    _ecrire_env(systeme, dict(prive, _secret_present=mettre_a_jour), port, exposition, publique)
    etape('Service systemd « %s » (image figée, boucle locale)' % NOM_UNITE)
    _ecrire_systeme(systeme, UNITE, contenu_unite(port), 0o644)
    if annule():
        raise Refus('operation_annulee')
    _demarrer_et_verifier(systeme, port, etape, annule, redemarrer=mettre_a_jour)
    neuf = dict(prive, installe=True, version=VERSION_DOCUSEAL, empreinte_installee=EMPREINTE_IMAGE, port=port, exposition=exposition,
                adresse_publique=publique if exposition == 'mandataire' else '')
    neuf['installe_le' if not mettre_a_jour else 'mis_a_jour_le'] = maintenant()
    if mettre_a_jour and prive.get('version') and prive.get('version') != VERSION_DOCUSEAL:
        neuf['version_precedente'] = prive.get('version')
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'version': VERSION_DOCUSEAL, 'empreinte': EMPREINTE_IMAGE}])[-10:]
    neuf.pop('desinstalle_le', None)
    return neuf


def regler(systeme, prive, demande, etape, annule):
    exposition = demande['exposition']
    publique = demande.get('adresse_publique') or ''
    etape('Exposition : %s' % ('mandataire du cabinet (' + publique + ')' if exposition == 'mandataire' else 'boucle locale seulement'))
    _ecrire_env(systeme, dict(prive, _secret_present=True), prive['port'], exposition, publique)
    _demarrer_et_verifier(systeme, prive['port'], etape, annule, redemarrer=True)
    return dict(prive, exposition=exposition, adresse_publique=publique, regle_le=maintenant())


def desinstaller(systeme, prive, demande, etape):
    """Service arrêté et retiré ; données, clé et image GARDÉES sauf case « supprimer les données » cochée."""
    etape('Service DocuSeal arrêté et retiré')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE])
    _retirer(systeme, UNITE)
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['docker', 'rm', '--force', CONTENEUR])
    if demande.get('supprimer_donnees'):
        etape('Données de DocuSeal, clé et image supprimées (demande expresse)')
        systeme.lancer(['rm', '-rf', '--one-file-system', '--', str(systeme.chemin(DONNEES))])
        _retirer(systeme, ENV)
        systeme.lancer(['docker', 'image', 'rm', reference_image(prive.get('version') or VERSION_DOCUSEAL, prive.get('empreinte_installee') or EMPREINTE_IMAGE)])
    else:
        etape('Données (documents signés, journaux d’audit), clé et image gardées dans %s' % DONNEES)
    neuf = {k: v for k, v in prive.items() if k in ('empreintes', 'exposition', 'adresse_publique')}
    neuf['desinstalle_le'] = maintenant()
    return neuf


def traiter(systeme, demande, prive, etape, annule):
    action = demande['action']
    if action == 'preparer':
        return preparer(systeme, prive, demande, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        return installer(systeme, prive, demande, etape, annule, mettre_a_jour=action == 'mettre_a_jour')
    if not prive.get('installe'):
        raise Refus('docuseal_non_installe')
    if action == 'regler':
        return regler(systeme, prive, demande, etape, annule)
    if action in ('demarrer', 'arreter'):
        etape('DocuSeal : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        code, _ = systeme.lancer(['systemctl', 'start' if action == 'demarrer' else 'stop', NOM_UNITE])
        if code:
            raise Refus('demarrage_docuseal_echoue' if action == 'demarrer' else 'arret_docuseal_echoue')
        return dict(prive)
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'port', 'exposition', 'adresse_publique', 'installe_le', 'mis_a_jour_le', 'regle_le',
                                     'empreinte_installee', 'version_precedente', 'desinstalle_le')}
    pub['adresse'] = 'http://127.0.0.1:%d' % prive['port'] if prive.get('installe') and isinstance(prive.get('port'), int) else ''
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'version', 'image', 'empreinte', 'empreinte_relevee', 'releve', 'licence', 'reference',
                                                      'taille_estimee', 'port', 'adresse', 'exposition', 'adresse_publique', 'mandataire', 'docker',
                                                      'disque_libre', 'disque_suffisant', 'memoire', 'memoire_suffisante', 'memoire_conteneur',
                                                      'duree_estimee_min', 'donnees', 'mise_a_jour')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['service'] = etat_service(systeme, prive)
    pub['version_figee'] = VERSION_DOCUSEAL
    pub['empreinte_relevee'] = empreinte_relevee()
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
UNITES_DEMANDE = ('axiorhub-docuseal-demande.path', 'axiorhub-docuseal-demande.service')
FICHIERS_LANCEUR = ('configure-docuseal-serveur.py',)


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé par la mise à jour d'AxiorHub (en root) : lanceur copié hors du dossier du code (root, 0755),
    unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé. Rien n'est installé côté DocuSeal."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de DocuSeal depuis les Paramètres non installé.')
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
    sortie('Pilotage de DocuSeal depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur DocuSeal, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-docuseal-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

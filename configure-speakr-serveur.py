#!/usr/bin/env python3
"""5.6.124 (lot 6) : lanceur ROOT de Speakr (transcription de réunions avec identification des intervenants) sur le serveur installé par
paquet, piloté par des boutons de Paramètres › Réunions — aucune commande à taper. Même modèle que ``configure-docuseal-serveur.py``
(5.6.121) : l'interface (compte ``axiorhub-mail``, sans droits root) dépose une demande
``/var/lib/axiorhub-mail-agent/speakr-serveur/demande.json`` ; ``axiorhub-speakr-demande.path`` lance ce script en root, copié hors du dossier
du code (``/usr/local/lib/axiorhub-mail-agent/configure-speakr-serveur.py``). Il ne retient qu'une liste FERMÉE :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : Docker, carte graphique, port libre, disque, mémoire, versions
  figées, empreintes attendues), ``installer``, ``configurer`` (résumés par l'Ollama du cabinet, compte et clé d'API remis à AxiorHub),
  ``diarisation`` (jeton Hugging Face de l'avocat remis au service de transcription, ou retiré), ``demarrer``, ``arreter``, ``desinstaller`` ;
- paramètres typés (``PARAMETRES``) : empreintes (64 chiffres hexadécimaux, celles montrées à l'administrateur), carte graphique (case),
  modèle Whisper (liste fermée), adresse de l'Ollama du cabinet (http, hôte local ou du réseau privé, sans chemin), modèle de texte (nom
  Ollama), ``activer`` et ``supprimer_donnees`` (cases). Tout autre champ est ignoré.

**Deux conteneurs, un réseau Docker privé.** Speakr (AGPL-3.0, image ``learnedmachine/speakr``, étiquette « lite » sans PyTorch) n'écoute QUE
sur la boucle locale du serveur (``--publish 127.0.0.1:<port>:8899``, vérifié après le démarrage) : AxiorHub est son seul client. Son
service de transcription (WhisperX ASR, MIT, image ``learnedmachine/whisperx-asr-service``) n'est publié sur AUCUN port : Speakr le joint
par le réseau Docker ``axiorhub-speakr``. Aucun fournisseur de transcription ni de modèle n'est réglé : ``ASR_BASE_URL`` vise le service
local, ``TEXT_MODEL_BASE_URL`` vise l'Ollama du cabinet (avant « Configurer » : une adresse morte de la boucle du conteneur, pour que rien
ne parte jamais vers un modèle par défaut).

**Versions figées et empreintes contrôlées.** Chaque image est désignée par ``image:étiquette@sha256:…`` (``RELEVE`` : lu sur Docker Hub
et confirmé sur le registre, jamais deviné) ; ``docker pull`` vérifie le contenu reçu, le lanceur relit ``RepoDigests`` et refuse toute
autre empreinte ; les services démarrent avec ``--pull never``. Une empreinte « à relever » : installation REFUSÉE.

**Sorties réseau du serveur** (faites ici, en root, annoncées et contrôlées côté interface avant le dépôt) : Docker Hub (images, à
l'installation) ; huggingface.co (modèles Whisper au premier démarrage du service de transcription ; modèles pyannote de diarisation avec
le jeton de l'avocat). Aucun son, aucun texte n'y part : seuls les modèles sont téléchargés.

**Secrets** : clé de session de Speakr, mot de passe du compte ``axiorhub`` (créé par Speakr au premier démarrage) et jeton Hugging Face
sont dans des fichiers 0600 lus par Docker (``--env-file``), jamais dans ``etat.json`` ni au journal. La clé d'API créée pour AxiorHub est
remise une fois (``LIVRAISON``, 0600, compte du service) puis rangée au coffre d'AxiorHub par l'interface, qui efface la remise. Le jeton
Hugging Face est lu au coffre d'AxiorHub (``hf-coffre.json`` ne contient que son CHEMIN) sans suivre de lien.

**Données** : enregistrements et base de Speakr dans ``/var/lib/axiorhub-speakr``, modèles dans ``/var/lib/axiorhub-speakr-asr`` : jamais
supprimés sauf case « supprimer aussi les données » cochée à la désinstallation (définitif, annoncé).

**Non qualifié (``QUALIFIE = False``)** : rien n'a été essayé sur un vrai serveur (``RESTE_A_QUALIFIER``) ; toute demande est alors refusée
(``speakr_non_qualifie``) et l'interface affiche « Bientôt disponible » sans bouton. Les fonctions sont pures (système injecté) : les essais
les exercent sur une machine simulée (faux ``docker``, ``systemctl``, ``ss``, ``nvidia-smi``), sans jamais lancer ce script en root ni rien
télécharger.

    python3 configure-speakr-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-speakr-demande.service)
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

DOSSIER = Path('/var/lib/axiorhub-mail-agent/speakr-serveur')
ETAT_SERVICE_DIR = Path('/var/lib/axiorhub-mail-agent')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/speakr-serveur.json')
ENV_SPEAKR = PurePosixPath('/etc/axiorhub-mail-agent/speakr.env')
ENV_ASR = PurePosixPath('/etc/axiorhub-mail-agent/speakr-asr.env')
DONNEES = PurePosixPath('/var/lib/axiorhub-speakr')
MODELES = PurePosixPath('/var/lib/axiorhub-speakr-asr')
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py et les autres lanceurs
SERVICE = 'axiorhub-mail'
RESEAU = 'axiorhub-speakr'
NOM_UNITE = 'axiorhub-speakr.service'
NOM_UNITE_ASR = 'axiorhub-speakr-asr.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
UNITE_ASR = PurePosixPath('/etc/systemd/system') / NOM_UNITE_ASR
CONTENEUR, CONTENEUR_ASR = 'axiorhub-speakr', 'axiorhub-speakr-asr'
IMAGE_SPEAKR = 'docker.io/learnedmachine/speakr'
VERSION_SPEAKR = '0.12.5-lite'
EMPREINTE_SPEAKR = 'da73040564edd449bdc30c984b6ef93a47b8e1b284c2337143367c511b0ce1c6'
IMAGE_ASR = 'docker.io/learnedmachine/whisperx-asr-service'
VERSION_ASR = '0.5.1'
EMPREINTE_ASR = '91308a0ed9655e4f39331aebdf5338c4277719b216b02fb55be67eda5ab2c4db'
RELEVE = ('relevées le 2026-12-18 sur Docker Hub (étiquettes 0.12.5-lite et 0.5.1) et confirmées sur le registre (en-tête '
          'Docker-Content-Digest) ; Speakr : index amd64 et arm64 ; service de transcription : amd64 seulement')
LICENCE = 'Speakr : AGPL-3.0 (double licence, version libre utilisée telle quelle) ; service de transcription WhisperX ASR : MIT'
TAILLE_ESTIMEE = 391_422_828 + 3_698_986_588     # téléchargement compressé (amd64), d'après Docker Hub
ESPACE_MIN = 25 * 1024 ** 3                       # images décompressées, modèles Whisper et pyannote, enregistrements
MEMOIRE_CONSEILLEE = 16 * 1024 ** 3
MEMOIRE_SPEAKR, MEMOIRE_ASR = '2g', '12g'
PROCESSUS_MAX = 512
PORT_INTERNE = 8899
PORT_DEBUT = 8760
PORTS_EXCLUS = frozenset((8769, 8771, 8795, 8797, 8799, 8888, 8890))
MAX_DEMANDE = 4096
DELAI_SANTE = 300
COMPTE_SPEAKR = 'axiorhub'
COURRIEL_SPEAKR = 'speakr-axiorhub@example.com'      # adresse du compte local (aucun courriel n'est envoyé)
OLLAMA_MORT = 'http://127.0.0.1:9/v1'                       # avant « Configurer » : boucle du conteneur, rien n'y écoute, rien ne part
LIVRAISON = 'cle-axiorhub.json'                             # dans le dossier des demandes : 0600, compte du service, effacé par l'interface
REFERENCE_HF = 'hf-coffre.json'                             # chemin seul du jeton Hugging Face rangé au coffre d'AxiorHub
MODELES_PYANNOTE = ('pyannote/speaker-diarization-community-1', 'pyannote/segmentation-3.0', 'pyannote/speaker-diarization-3.1')
MODELES_WHISPER = ('small', 'medium', 'large-v3')
QUALIFIE = False
RESTE_A_QUALIFIER = (
    'Installation complète sur le serveur de banc (Docker réel, deux images téléchargées, services démarrés, réseau Docker privé).',
    'Création du compte « axiorhub » par Speakr au premier démarrage (variables ADMIN_*), adresse du compte acceptée par Speakr.',
    'Création de la clé d’API par le formulaire de connexion de Speakr (jeton CSRF, puis /api/tokens) sur la boucle locale.',
    'Résumés de Speakr par l’Ollama du cabinet joint depuis le conteneur (host.docker.internal : Ollama doit écouter sur l’interface Docker).',
    'Absence de toute connexion sortante de Speakr pendant une transcription (relevé des connexions du conteneur).',
    'Diarisation pyannote avec un vrai jeton Hugging Face (conditions acceptées), durée sans carte graphique sur un enregistrement fictif d’une heure.',
)
ACTIONS = ('preparer', 'installer', 'configurer', 'diarisation', 'demarrer', 'arreter', 'desinstaller')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
MODELE_TEXTE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}$')
JETON_HF = re.compile(r'^hf_[A-Za-z0-9]{20,80}$')
PARAMETRES = {'empreinte_speakr': 'hex64', 'empreinte_asr': 'hex64', 'gpu': 'bool', 'modele_whisper': 'whisper', 'adresse_ollama': 'ollama',
              'modele_texte': 'texte', 'activer': 'bool', 'supprimer_donnees': 'bool'}
PARAMETRES_ACTION = {'preparer': ('gpu', 'modele_whisper'), 'installer': ('empreinte_speakr', 'empreinte_asr', 'gpu', 'modele_whisper'),
                     'configurer': ('adresse_ollama', 'modele_texte'), 'diarisation': ('activer',), 'demarrer': (), 'arreter': (),
                     'desinstaller': ('supprimer_donnees',)}
OBLIGATOIRES = {'installer': ('empreinte_speakr', 'empreinte_asr'), 'configurer': ('adresse_ollama', 'modele_texte'), 'diarisation': ('activer',)}
REFUS_DEMANDE = ('action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
                 'autre_operation_en_cours', 'empreinte_a_relever', 'speakr_non_qualifie', 'recapitulatif_requis', 'jeton_hf_absent',
                 'carte_graphique_absente')


class Refus(Exception):
    pass


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def reference(image, version, empreinte):
    return '%s:%s@sha256:%s' % (image, version, empreinte)


def reference_speakr():
    return reference(IMAGE_SPEAKR, VERSION_SPEAKR, EMPREINTE_SPEAKR)


def reference_asr():
    return reference(IMAGE_ASR, VERSION_ASR, EMPREINTE_ASR)


def empreintes_relevees():
    return bool(HEX64.fullmatch(EMPREINTE_SPEAKR or '')) and bool(HEX64.fullmatch(EMPREINTE_ASR or ''))


# ================================================================================================ validation (sans effet)
def adresse_ollama(valeur):
    """``http://hote:port`` vers l'Ollama du cabinet vu DEPUIS le conteneur : ``host.docker.internal`` ou une adresse IPv4 privée (réseau du
    cabinet ou interface Docker) ; jamais une adresse publique, jamais de chemin, d'identifiant ni de paramètre. Sinon ``Refus``."""
    import ipaddress
    v = str(valeur or '').strip().rstrip('/')
    m = re.fullmatch(r'http://([a-z0-9.-]+):(\d{2,5})', v)
    if not m or not 0 < int(m.group(2)) < 65536:
        raise Refus('valeur_invalide')
    hote = m.group(1)
    if hote != 'host.docker.internal':
        try:
            ip = ipaddress.ip_address(hote)
        except ValueError:
            raise Refus('valeur_invalide') from None
        if ip.version != 4 or not ip.is_private or ip.is_loopback or ip.is_link_local:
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
            if genre == 'whisper' and valeur not in MODELES_WHISPER:
                raise Refus('valeur_invalide')
            if genre == 'texte' and not (isinstance(valeur, str) and MODELE_TEXTE.fullmatch(valeur)):
                raise Refus('valeur_invalide')
            propre[nom] = adresse_ollama(valeur) if genre == 'ollama' else valeur
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre


# ================================================================================================ contenus écrits (purs)
def _ligne_env(nom, valeur):
    valeur = str(valeur)
    if not re.fullmatch(r'[A-Z_]{2,40}', nom) or any(c in valeur for c in '\n\r\0'):
        raise Refus('valeur_invalide')
    return '%s=%s\n' % (nom, valeur)


def contenu_env_speakr(secret, mot_de_passe, ollama=None, modele_texte=None):
    """Réglages de Speakr (fichier 0600 lu par Docker). Aucun fournisseur : transcription par le service local, résumés par l'Ollama du
    cabinet (adresse morte tant que « Configurer » n'est pas fait) ; inscription fermée ; mode « Inquire » (recherche sémantique) coupé."""
    if not re.fullmatch(r'[0-9a-f]{64}', str(secret or '')) or not re.fullmatch(r'[A-Za-z0-9_-]{24,64}', str(mot_de_passe or '')):
        raise Refus('valeur_invalide')
    base = adresse_ollama(ollama) + '/v1' if ollama else OLLAMA_MORT
    if modele_texte is not None and not MODELE_TEXTE.fullmatch(str(modele_texte)):
        raise Refus('valeur_invalide')
    lignes = [('SECRET_KEY', secret), ('ADMIN_USERNAME', COMPTE_SPEAKR), ('ADMIN_EMAIL', COURRIEL_SPEAKR), ('ADMIN_PASSWORD', mot_de_passe),
              ('ALLOW_REGISTRATION', 'false'), ('ASR_BASE_URL', 'http://%s:9000' % CONTENEUR_ASR), ('ASR_RETURN_SPEAKER_EMBEDDINGS', 'false'),
              ('TEXT_MODEL_BASE_URL', base), ('TEXT_MODEL_NAME', modele_texte or 'non-configure'), ('ENABLE_INQUIRE_MODE', 'false'),
              ('LOG_LEVEL', 'WARNING')]
    return ('# AxiorHub Pilote — réglages de Speakr (écrits par configure-speakr-serveur.py ; ne pas recopier)\n' +
            ''.join(_ligne_env(n, v) for n, v in lignes))


def contenu_env_asr(gpu, modele_whisper, jeton_hf=''):
    """Réglages du service de transcription (0600) : processeur ou carte graphique, modèle Whisper, jeton Hugging Face (diarisation) s'il
    a été remis ; cache des modèles dans le volume ``/.cache``."""
    if modele_whisper not in MODELES_WHISPER or (jeton_hf and not JETON_HF.fullmatch(jeton_hf)):
        raise Refus('valeur_invalide')
    lignes = [('DEVICE', 'cuda' if gpu else 'cpu'), ('COMPUTE_TYPE', 'float16' if gpu else 'int8'), ('BATCH_SIZE', '16' if gpu else '4'),
              ('PRELOAD_MODEL', modele_whisper), ('HF_HOME', '/.cache')]
    if jeton_hf:
        lignes.append(('HF_TOKEN', jeton_hf))
    return ('# AxiorHub Pilote — service de transcription de Speakr (écrit par configure-speakr-serveur.py ; ne pas recopier)\n' +
            ''.join(_ligne_env(n, v) for n, v in lignes))


def _durcir():
    return ['--cap-drop', 'ALL', '--cap-add', 'CHOWN', '--cap-add', 'SETGID', '--cap-add', 'SETUID', '--cap-add', 'DAC_OVERRIDE',
            '--cap-add', 'FOWNER', '--security-opt', 'no-new-privileges:true', '--pids-limit', str(PROCESSUS_MAX)]


def contenu_unite_asr(gpu=False, empreinte=None):
    empreinte = empreinte or EMPREINTE_ASR
    if not HEX64.fullmatch(empreinte):
        raise Refus('valeur_invalide')
    run = (['/usr/bin/docker', 'run', '--rm', '--name', CONTENEUR_ASR, '--network', RESEAU, '--pull', 'never', '--log-driver', 'none'] +
           (['--gpus', 'all'] if gpu else []) + _durcir() + ['--memory', MEMOIRE_ASR, '--env-file', str(ENV_ASR), '--volume', '%s:/.cache' % MODELES,
                                                               '--label', 'axiorhub=speakr-asr', reference(IMAGE_ASR, VERSION_ASR, empreinte)])
    return ('[Unit]\nDescription=AxiorHub Pilote — transcription locale de Speakr (WhisperX ; réseau Docker privé, aucun port publié)\n'
            'After=docker.service network-online.target\nRequires=docker.service\n\n[Service]\nType=simple\n'
            'ExecStartPre=-/usr/bin/docker rm --force %s\nExecStart=%s\nExecStop=/usr/bin/docker stop --time 20 %s\nRestart=on-failure\n'
            'RestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n' % (CONTENEUR_ASR, ' '.join(run), CONTENEUR_ASR))


def contenu_unite(port, empreinte=None):
    empreinte = empreinte or EMPREINTE_SPEAKR
    if not isinstance(port, int) or not 1024 < port < 65536 or not HEX64.fullmatch(empreinte):
        raise Refus('valeur_invalide')
    run = (['/usr/bin/docker', 'run', '--rm', '--name', CONTENEUR, '--network', RESEAU, '--pull', 'never', '--log-driver', 'none',
            '--publish', '127.0.0.1:%d:%d' % (port, PORT_INTERNE), '--add-host', 'host.docker.internal:host-gateway'] + _durcir() +
           ['--memory', MEMOIRE_SPEAKR, '--env-file', str(ENV_SPEAKR), '--volume', '%s/uploads:/data/uploads' % DONNEES,
            '--volume', '%s/instance:/data/instance' % DONNEES, '--label', 'axiorhub=speakr', reference(IMAGE_SPEAKR, VERSION_SPEAKR, empreinte)])
    return ('[Unit]\nDescription=AxiorHub Pilote — Speakr du cabinet (réunions, intervenants ; boucle locale seulement, AxiorHub seul client)\n'
            'After=docker.service network-online.target %s\nRequires=docker.service %s\n\n[Service]\nType=simple\n'
            'ExecStartPre=-/usr/bin/docker rm --force %s\nExecStart=%s\nExecStop=/usr/bin/docker stop --time 20 %s\nRestart=on-failure\n'
            'RestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n' % (NOM_UNITE_ASR, NOM_UNITE_ASR, CONTENEUR, ' '.join(run), CONTENEUR))


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    def __init__(self, racine='/', executer=None, sonder=None, attendre=None, memoire=None, creer_cle=None):
        self.racine = Path(racine)
        self._executer = executer
        self._sonder = sonder
        self._memoire = memoire
        self._creer_cle = creer_cle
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

    def sonder(self, port, chemin='/login'):
        """Code HTTP rendu par Speakr sur la boucle locale (0 s'il ne répond pas). Jamais une autre adresse."""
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

    def creer_cle(self, port, courriel, mot_de_passe):
        """Clé d'API de Speakr pour AxiorHub, créée sur la boucle locale (connexion du compte, puis ``POST /api/tokens``)."""
        if self._creer_cle:
            return self._creer_cle(port, courriel, mot_de_passe)
        return creer_cle_locale(int(port), courriel, mot_de_passe)


def creer_cle_locale(port, courriel, mot_de_passe, delai=20):
    """Connexion au formulaire de Speakr (jeton CSRF de la page, cookie de session) puis création d'une clé sans expiration aux droits
    utiles à AxiorHub (lire, envoyer, traiter, modifier, supprimer). Boucle locale seulement ; rien n'est journalisé. À QUALIFIER."""
    import http.client
    import urllib.parse

    def demander(methode, chemin, corps=None, entetes=None, cookies=None):
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=delai)
        try:
            h = dict(entetes or {})
            if cookies:
                h['Cookie'] = '; '.join('%s=%s' % kv for kv in cookies.items())
            conn.request(methode, chemin, body=corps, headers=h)
            r = conn.getresponse()
            donnees = r.read(2_000_000)
            for valeur in r.headers.get_all('Set-Cookie') or []:
                nom, _, reste = valeur.partition('=')
                cookies[nom.strip()] = reste.split(';', 1)[0]
            return r.status, donnees
        finally:
            conn.close()
    cookies = {}
    _code, page = demander('GET', '/login', cookies=cookies)
    m = re.search(rb'name="csrf_token"[^>]*value="([^"]+)"', page) or re.search(rb'value="([^"]+)"[^>]*name="csrf_token"', page)
    if not m:
        raise Refus('cle_api_non_creee')
    jeton = m.group(1).decode('ascii', 'replace')
    corps = urllib.parse.urlencode({'csrf_token': jeton, 'email': courriel, 'password': mot_de_passe}).encode()
    code, _ = demander('POST', '/login', corps, {'Content-Type': 'application/x-www-form-urlencoded'}, cookies)
    if code not in (200, 302, 303):
        raise Refus('cle_api_non_creee')
    corps = json.dumps({'name': 'AxiorHub Pilote', 'expires_in_days': 0, 'scopes': ['read', 'upload', 'process', 'write', 'delete']}).encode()
    code, rep = demander('POST', '/api/tokens', corps, {'Content-Type': 'application/json', 'X-CSRFToken': jeton}, cookies)
    try:
        cle = str(json.loads(rep).get('token') or '')
    except (ValueError, AttributeError):
        cle = ''
    if code not in (200, 201) or not re.fullmatch(r'[A-Za-z0-9_.-]{16,200}', cle):
        raise Refus('cle_api_non_creee')
    return cle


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


def carte_graphique(systeme):
    """Carte NVIDIA vue par ``nvidia-smi`` ET moteur Docker capable de la prêter (runtime nvidia) ; sinon processeur."""
    code, nom = systeme.lancer(['nvidia-smi', '--query-gpu=name', '--format=csv,noheader'])
    if code or not nom.strip():
        return ''
    code, runtimes = systeme.lancer(['docker', 'info', '--format', '{{json .Runtimes}}'])
    return nom.strip().splitlines()[0][:80] if code == 0 and 'nvidia' in runtimes else ''


def empreintes_image(systeme, ref):
    code, sortie = systeme.lancer(['docker', 'image', 'inspect', '--format', '{{json .RepoDigests}}', ref])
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


def livrer_cle(dossier, livraison, uid=None, gid=None):
    """Clé d'API remise UNE fois à l'interface (0600, compte du service) ; l'interface la range au coffre puis efface ce fichier."""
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


def _lire_env(systeme, chemin):
    """Valeurs d'un fichier de réglages déjà écrit par ce lanceur (``NOM=valeur``) ; {} s'il manque."""
    c = systeme.chemin(chemin)
    if not c.is_file() or c.is_symlink():
        return {}
    out = {}
    for ligne in c.read_text(encoding='utf-8').splitlines():
        if '=' in ligne and not ligne.startswith('#'):
            k, _, v = ligne.partition('=')
            out[k.strip()] = v.strip()
    return out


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
    """Jeton Hugging Face lu au coffre d'AxiorHub sans suivre de lien (même règle que ``configure-fonoster-serveur``) ; déchiffré avec
    ``.master.key`` du même dossier ; '' s'il ne ressemble pas à un jeton Hugging Face."""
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
        return valeur if JETON_HF.fullmatch(valeur) else ''
    except Exception:   # noqa: BLE001 — jeton illisible : traité comme absent
        return ''
    finally:
        for f in reversed(fds):
            os.close(f)


def jeton_hf_du_coffre(dossier, racine=ETAT_SERVICE_DIR):
    """Chemin du jeton rangé par l'interface (``hf-coffre.json`` : chemin seul, aucun secret), lu sans suivre de lien."""
    try:
        p = Path(dossier) / REFERENCE_HF
        if p.is_symlink():
            return ''
        ref = json.loads(p.read_text(encoding='utf-8'))
        return lire_secret_sans_lien(str(ref.get('chemin') or ''), racine)
    except (OSError, ValueError, AttributeError):
        return ''


# ================================================================================================ actions
def etat_service(systeme, prive, unite=NOM_UNITE):
    if not prive.get('installe'):
        return 'absent'
    _code, sortie = systeme.lancer(['systemctl', 'is-active', unite])
    return 'actif' if sortie.strip() == 'active' else 'arrete'


def preparer(systeme, prive, demande, etape, annule):
    """Récapitulatif : rien n'est téléchargé, installé ni changé."""
    etape('Docker')
    version_docker = docker(systeme)
    if not version_docker:
        raise Refus('docker_absent')
    etape('Carte graphique (facultative)')
    gpu_nom = carte_graphique(systeme)
    etape('Port local libre')
    occupes = ecoutes(systeme)
    port = prive.get('port') if prive.get('installe') else port_libre(occupes)
    etape('Espace disque et mémoire')
    libre = disque_libre(systeme)
    memoire = systeme.memoire()
    if annule():
        raise Refus('operation_annulee')
    gpu = bool(demande.get('gpu')) and bool(gpu_nom)
    modele = demande.get('modele_whisper') or ('large-v3' if gpu else 'medium')
    relevees = empreintes_relevees()
    recap = {'le': maintenant(), 'version': VERSION_SPEAKR, 'version_asr': VERSION_ASR, 'image': IMAGE_SPEAKR, 'image_asr': IMAGE_ASR,
             'empreinte_speakr': EMPREINTE_SPEAKR if relevees else '', 'empreinte_asr': EMPREINTE_ASR if relevees else '',
             'empreintes_relevees': relevees, 'releve': RELEVE, 'licence': LICENCE, 'taille_estimee': TAILLE_ESTIMEE, 'port': port,
             'adresse': 'http://127.0.0.1:%d' % port, 'docker': version_docker, 'carte_graphique': gpu_nom, 'gpu': gpu, 'modele_whisper': modele,
             'disque_libre': libre, 'disque_suffisant': libre is None or libre >= ESPACE_MIN, 'espace_conseille': ESPACE_MIN, 'memoire': memoire,
             'memoire_suffisante': memoire is None or memoire >= MEMOIRE_CONSEILLEE, 'memoire_conteneurs': '%s + %s' % (MEMOIRE_SPEAKR, MEMOIRE_ASR),
             'duree_estimee_min': 20, 'donnees': str(DONNEES), 'modeles': str(MODELES),
             'sorties': ['registry-1.docker.io (images, à l’installation)', 'huggingface.co (modèles Whisper au premier démarrage ; modèles pyannote '
                         'avec votre jeton)']}
    return dict(prive, recapitulatif=recap)


def _tirer(systeme, etape, image, version, empreinte, libelle):
    ref = reference(image, version, empreinte)
    etape('Image %s %s téléchargée (empreinte vérifiée par Docker)' % (libelle, version))
    code, _ = systeme.lancer(['docker', 'pull', ref], delai=3600)
    if code:
        raise Refus('telechargement_image_echoue')
    etape('Empreinte relue (sha256:%s…)' % empreinte[:12])
    if not any(d.endswith('@sha256:' + empreinte) for d in empreintes_image(systeme, ref)):
        raise Refus('empreinte_image_differente')


def _reseau(systeme, etape):
    etape('Réseau Docker privé « %s » (Speakr et sa transcription seulement)' % RESEAU)
    code, _ = systeme.lancer(['docker', 'network', 'inspect', RESEAU])
    if code:
        code, _ = systeme.lancer(['docker', 'network', 'create', '--driver', 'bridge', RESEAU])
        if code:
            raise Refus('reseau_docker_non_cree')


def _attendre_speakr(systeme, port, etape, annule):
    etape('Réponse de Speakr sur 127.0.0.1:%d' % port)
    fin = time.monotonic() + DELAI_SANTE
    while not 200 <= systeme.sonder(port) < 400:
        if annule():
            raise Refus('operation_annulee')
        if time.monotonic() > fin:
            raise Refus('speakr_ne_repond_pas')
        systeme.attendre(2)
    etape('Écoute vérifiée : boucle locale seulement')
    if not ecoute_locale_seulement(ecoutes(systeme), port):
        systeme.lancer(['systemctl', 'stop', NOM_UNITE, NOM_UNITE_ASR])
        raise Refus('ecoute_non_locale')


def _demarrer(systeme, port, etape, annule, redemarrer=False):
    etape('Services Speakr et transcription ' + ('redémarrés' if redemarrer else 'démarrés'))
    systeme.lancer(['systemctl', 'daemon-reload'])
    code, _ = systeme.lancer(['systemctl', 'restart' if redemarrer else 'enable', *([] if redemarrer else ['--now']), NOM_UNITE_ASR, NOM_UNITE])
    if code:
        raise Refus('demarrage_speakr_echoue')
    _attendre_speakr(systeme, port, etape, annule)


def installer(systeme, prive, demande, etape, annule):
    if not empreintes_relevees():
        raise Refus('empreinte_a_relever')
    recap = prive.get('recapitulatif') or {}
    if not recap.get('empreinte_speakr') or not recap.get('empreinte_asr'):
        raise Refus('recapitulatif_requis')
    if (demande['empreinte_speakr'], demande['empreinte_asr']) != (recap['empreinte_speakr'], recap['empreinte_asr']) or \
            (demande['empreinte_speakr'], demande['empreinte_asr']) != (EMPREINTE_SPEAKR, EMPREINTE_ASR):
        raise Refus('empreinte_differente_du_recapitulatif')
    if prive.get('installe'):
        raise Refus('speakr_deja_installe')
    port = recap.get('port')
    if not isinstance(port, int):
        raise Refus('recapitulatif_requis')
    if port in {p for _a, p in ecoutes(systeme)}:
        raise Refus('port_pris')
    gpu = bool(demande.get('gpu', recap.get('gpu')))
    if gpu and not carte_graphique(systeme):
        raise Refus('carte_graphique_absente')
    modele = demande.get('modele_whisper') or recap.get('modele_whisper') or ('large-v3' if gpu else 'medium')
    _tirer(systeme, etape, IMAGE_SPEAKR, VERSION_SPEAKR, EMPREINTE_SPEAKR, 'de Speakr')
    if annule():
        raise Refus('operation_annulee')
    _tirer(systeme, etape, IMAGE_ASR, VERSION_ASR, EMPREINTE_ASR, 'du service de transcription')
    if annule():
        raise Refus('operation_annulee')
    _reseau(systeme, etape)
    etape('Dossiers des données : %s et %s (gardés à la désinstallation)' % (DONNEES, MODELES))
    for d in (DONNEES / 'uploads', DONNEES / 'instance', MODELES):
        systeme.chemin(d).mkdir(parents=True, exist_ok=True)
    etape('Réglages écrits (transcription locale, aucun fournisseur ; compte « %s » et clé de session dans un fichier 0600)' % COMPTE_SPEAKR)
    ancien = _lire_env(systeme, ENV_SPEAKR)
    secret = ancien.get('SECRET_KEY') if re.fullmatch(r'[0-9a-f]{64}', ancien.get('SECRET_KEY', '')) else secrets.token_hex(32)
    mot = ancien.get('ADMIN_PASSWORD') if re.fullmatch(r'[A-Za-z0-9_-]{24,64}', ancien.get('ADMIN_PASSWORD', '')) else secrets.token_urlsafe(24)
    _ecrire_systeme(systeme, ENV_SPEAKR, contenu_env_speakr(secret, mot), 0o600)
    _ecrire_systeme(systeme, ENV_ASR, contenu_env_asr(gpu, modele), 0o600)
    etape('Services systemd « %s » et « %s » (images figées)' % (NOM_UNITE, NOM_UNITE_ASR))
    _ecrire_systeme(systeme, UNITE_ASR, contenu_unite_asr(gpu), 0o644)
    _ecrire_systeme(systeme, UNITE, contenu_unite(port), 0o644)
    if annule():
        raise Refus('operation_annulee')
    _demarrer(systeme, port, etape, annule)
    neuf = dict(prive, installe=True, version=VERSION_SPEAKR, version_asr=VERSION_ASR, empreinte_installee=EMPREINTE_SPEAKR,
                empreinte_asr_installee=EMPREINTE_ASR, port=port, gpu=gpu, modele_whisper=modele, configure=False, diarisation=False,
                installe_le=maintenant())
    neuf['empreintes'] = (list(prive.get('empreintes') or []) + [{'le': maintenant(), 'speakr': EMPREINTE_SPEAKR, 'asr': EMPREINTE_ASR}])[-10:]
    neuf.pop('desinstalle_le', None)
    return neuf


def configurer(systeme, prive, demande, etape, annule, livrer=None):
    """Résumés par l'Ollama du cabinet ; Speakr redémarré ; clé d'API créée pour AxiorHub et remise une fois (jamais au journal)."""
    env = _lire_env(systeme, ENV_SPEAKR)
    if not env.get('SECRET_KEY') or not env.get('ADMIN_PASSWORD'):
        raise Refus('speakr_non_installe')
    etape('Résumés de Speakr par l’Ollama du cabinet (%s, modèle %s)' % (demande['adresse_ollama'], demande['modele_texte']))
    _ecrire_systeme(systeme, ENV_SPEAKR, contenu_env_speakr(env['SECRET_KEY'], env['ADMIN_PASSWORD'], demande['adresse_ollama'],
                                                           demande['modele_texte']), 0o600)
    etape('Speakr redémarré')
    code, _ = systeme.lancer(['systemctl', 'restart', NOM_UNITE])
    if code:
        raise Refus('demarrage_speakr_echoue')
    _attendre_speakr(systeme, prive['port'], etape, annule)
    etape('Clé d’API créée pour AxiorHub (remise une fois, rangée au coffre d’AxiorHub, jamais affichée)')
    cle = systeme.creer_cle(prive['port'], COURRIEL_SPEAKR, env['ADMIN_PASSWORD'])
    if livrer:
        livrer({'cle': cle, 'adresse': 'http://127.0.0.1:%d' % prive['port'], 'compte': COMPTE_SPEAKR, 'le': maintenant()})
    return dict(prive, configure=True, configure_le=maintenant(), ollama=demande['adresse_ollama'], modele_texte=demande['modele_texte'])


def diarisation(systeme, prive, demande, etape, annule, jeton=''):
    """Jeton Hugging Face de l'avocat remis au service de transcription (ou retiré) ; le service redémarre et télécharge les modèles pyannote."""
    if demande['activer'] and not jeton:
        raise Refus('jeton_hf_absent')
    etape('Diarisation pyannote %s' % ('activée (jeton Hugging Face remis au service de transcription, jamais affiché)' if demande['activer']
                                       else 'désactivée (jeton retiré du service)'))
    _ecrire_systeme(systeme, ENV_ASR, contenu_env_asr(bool(prive.get('gpu')), prive.get('modele_whisper') or 'medium',
                                                      jeton if demande['activer'] else ''), 0o600)
    code, _ = systeme.lancer(['systemctl', 'restart', NOM_UNITE_ASR])
    if code:
        raise Refus('demarrage_speakr_echoue')
    return dict(prive, diarisation=bool(demande['activer']), diarisation_le=maintenant())


def desinstaller(systeme, prive, demande, etape):
    """Services arrêtés et retirés ; données, modèles, réglages et images GARDÉS sauf case « supprimer les données » cochée."""
    etape('Services Speakr et transcription arrêtés et retirés')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE, NOM_UNITE_ASR])
    _retirer(systeme, UNITE)
    _retirer(systeme, UNITE_ASR)
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['docker', 'rm', '--force', CONTENEUR, CONTENEUR_ASR])
    if demande.get('supprimer_donnees'):
        etape('Données de Speakr, modèles, réglages et images supprimés (demande expresse)')
        for d in (DONNEES, MODELES):
            systeme.lancer(['rm', '-rf', '--one-file-system', '--', str(systeme.chemin(d))])
        _retirer(systeme, ENV_SPEAKR)
        _retirer(systeme, ENV_ASR)
        systeme.lancer(['docker', 'network', 'rm', RESEAU])
        systeme.lancer(['docker', 'image', 'rm', reference_speakr(), reference_asr()])
    else:
        etape('Enregistrements, transcriptions, modèles et réglages gardés dans %s et %s' % (DONNEES, MODELES))
    neuf = {k: v for k, v in prive.items() if k in ('empreintes',)}
    neuf['desinstalle_le'] = maintenant()
    return neuf


def traiter(systeme, demande, prive, etape, annule, jeton_hf='', livrer=None):
    if not QUALIFIE:
        raise Refus('speakr_non_qualifie')
    action = demande['action']
    if action == 'preparer':
        return preparer(systeme, prive, demande, etape, annule)
    if action == 'installer':
        return installer(systeme, prive, demande, etape, annule)
    if not prive.get('installe'):
        raise Refus('speakr_non_installe')
    if action == 'configurer':
        return configurer(systeme, prive, demande, etape, annule, livrer)
    if action == 'diarisation':
        return diarisation(systeme, prive, demande, etape, annule, jeton_hf)
    if action in ('demarrer', 'arreter'):
        etape('Speakr : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        code, _ = systeme.lancer(['systemctl', 'start' if action == 'demarrer' else 'stop', NOM_UNITE_ASR, NOM_UNITE])
        if code:
            raise Refus('demarrage_speakr_echoue' if action == 'demarrer' else 'arret_speakr_echoue')
        return dict(prive)
    return desinstaller(systeme, prive, demande, etape)


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret (ni mot de passe, ni clé, ni jeton)."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'version', 'version_asr', 'port', 'gpu', 'modele_whisper', 'configure', 'diarisation', 'ollama',
                                     'modele_texte', 'installe_le', 'configure_le', 'diarisation_le', 'empreinte_installee', 'empreinte_asr_installee',
                                     'desinstalle_le')}
    pub['adresse'] = 'http://127.0.0.1:%d' % prive['port'] if prive.get('installe') and isinstance(prive.get('port'), int) else ''
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'version', 'version_asr', 'image', 'image_asr', 'empreinte_speakr', 'empreinte_asr',
                                                      'empreintes_relevees', 'releve', 'licence', 'taille_estimee', 'port', 'adresse', 'docker',
                                                      'carte_graphique', 'gpu', 'modele_whisper', 'disque_libre', 'disque_suffisant', 'espace_conseille',
                                                      'memoire', 'memoire_suffisante', 'memoire_conteneurs', 'duree_estimee_min', 'donnees', 'modeles',
                                                      'sorties')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['service'] = etat_service(systeme, prive)
    pub['service_asr'] = etat_service(systeme, prive, NOM_UNITE_ASR)
    pub['version_figee'] = VERSION_SPEAKR
    pub['empreintes_relevees'] = empreintes_relevees()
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


def appliquer_demande(dossier=None, systeme=None, uid_service=None, gid_service=None, verrou_chemin=None, racine_coffre=None):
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
            livrer_cle(dossier, livraison, uid_service, gid_service)
        jeton = jeton_hf_du_coffre(dossier, racine_coffre or ETAT_SERVICE_DIR) if demande['action'] == 'diarisation' else ''
        with verrou(verrou_chemin):
            prive = traiter(systeme, demande, prive, etape, lambda: annulation_demandee(dossier), jeton, livrer)
        ecrire_prive(systeme, prive)
        rapport.update(etat='reussie', fin=maintenant())
    except Refus as ex:
        rapport.update(etat='annulee' if str(ex) == 'operation_annulee' else ('refusee' if str(ex) in REFUS_DEMANDE else 'echec'),
                       motif=str(ex), fin=maintenant())
    except Exception as ex:   # noqa: BLE001 — rapporté sans détail technique sensible
        rapport.update(etat='echec', motif=type(ex).__name__, fin=maintenant())
    for nom in ('annulation', REFERENCE_HF):
        try:
            os.unlink(os.path.join(str(dossier), nom))
        except OSError:
            pass
    try:
        ecrire_etat(dossier, etat_public(systeme, prive, rapport), gid_service)
    except OSError:
        rapport['etat_non_ecrit'] = True
    return rapport


LANCEURS = Path('/usr/local/lib/axiorhub-mail-agent')
UNITES_DEMANDE = ('axiorhub-speakr-demande.path', 'axiorhub-speakr-demande.service')
FICHIERS_LANCEUR = ('configure-speakr-serveur.py',)


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé par la mise à jour d'AxiorHub (en root) : lanceur copié hors du dossier du code (root, 0755),
    unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé. Rien n'est installé côté Speakr."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage de Speakr depuis les Paramètres non installé.')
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
    sortie('Pilotage de Speakr depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur Speakr, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-speakr-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""5.6.119 (lot F) : lanceur ROOT d'Unsloth Studio sur le serveur, piloté par des boutons des Paramètres d'AxiorHub (aucune commande à taper).

Même modèle que ``openwebui-root.py`` (5.6.113) : l'interface (compte ``axiorhub-mail``, sans droits root, qui ne doit jamais en avoir)
dépose une demande ``/var/lib/axiorhub-mail-agent/moteur-serveur/demande.json`` ; ``axiorhub-moteur-demande.path`` lance ce script en root,
copié hors du dossier du code (``/usr/local/lib/axiorhub-mail-agent/configure-moteur-serveur.py``). Il ne fait confiance qu'à une liste
fermée de champs, validés ici (``lire_demande``), JAMAIS à une commande, un chemin, une adresse ou une variable venus de la demande :

- ``action`` ∈ ``ACTIONS`` : ``preparer`` (récapitulatif sans rien changer : script officiel téléchargé et son empreinte SHA-256 calculée,
  machine mesurée, moteur de calcul, port, bac à sable), ``installer``, ``regler``, ``recharger``, ``demarrer``, ``arreter``,
  ``mettre_a_jour``, ``desinstaller`` ; entraînement (F6) : ``activer_entrainement``, ``entrainer``, ``entrainement_pause``,
  ``entrainement_reprendre``, ``entrainement_annuler``, ``adopter``, ``revenir_modele`` ;
- paramètres typés et bornés (``PARAMETRES``) : empreinte (64 chiffres hexadécimaux, celle montrée à l'administrateur), modèle du
  ``CATALOGUE``, contexte (puissance de deux bornée), cache (liste), créneaux (1 à 2), cases à cocher, réglages d'entraînement bornés,
  identifiant d'un jeu de données (32 chiffres hexadécimaux). Tout autre champ est ignoré.

Garanties :
- **Installation** (F1) : compte système ``unsloth``, ``UNSLOTH_STUDIO_HOME=/opt/unsloth/studio`` ; moteur de calcul choisi d'après la
  machine (NVIDIA → CUDA ; AMD de la liste officielle de ROCm avec une installation ROCm complète → ROCm ; autre AMD ou Intel → Vulkan, avec
  ``mesa-vulkan-drivers libvulkan1`` installés au besoin ; sans carte → processeur) ; groupes ``render`` et ``video`` quand une carte est
  là ; script officiel lancé avec ``UNSLOTH_NO_TORCH=1``, ``UNSLOTH_LLAMA_CPP_BACKEND``, ``UNSLOTH_SKIP_AUTOSTART=1`` — seulement si son
  empreinte est celle montrée dans le récapitulatif ; commande prise à son vrai chemin (``/opt/unsloth/studio/bin/unsloth``) ; premier port
  libre à partir de 8890 (lu avec ``ss``), écoute sur 127.0.0.1 seulement ; ``--disable-tools`` quand le bac à sable (bubblewrap) ne marche
  pas ; service systemd écrit et démarré ; mot de passe initial (``auth/.bootstrap_password``) remplacé par un mot de passe aléatoire et clé
  d'accès créée, tous deux remis à l'interface qui les range au coffre (fichier de remise 0600 au compte du service, jamais au journal).
- **Réglages** (F2) et **chargement contrôlé** (F3) : modèle téléchargé depuis la révision figée de Hugging Face (taille et sha256
  contrôlés), chargé avec les réglages calculés par AxiorHub ; part réellement sur les cartes lue dans le journal du moteur
  (``load_tensors: … model buffer size``, ``offloaded N/M layers``) ; « Libérer les cartes » demande à Ollama de décharger ses modèles
  (``keep_alive: 0`` sur son API locale, aucun arrêt de conteneur), attend que la mémoire des cartes redescende, recharge et remesure.
- **Entretien** (F4) : démarrer, arrêter, mettre à jour (même moteur de calcul), désinstaller (modèles gardés sauf case cochée).
- Annulation entre deux étapes (fichier ``annulation`` déposé par l'interface) ; verrou partagé avec ``miseajour.py`` et
  ``openwebui-root.py`` ; état lisible par l'interface : ``etat.json`` (0640, groupe du service), sans secret.

Limites, à vérifier sur une vraie installation (aucune ne casse l'installation : repli guidé) : changement du mot de passe initial
(``unsloth studio reset-password`` ou API), création de la clé par l'API, chargement d'un modèle avec ses réglages par l'API, API
d'entraînement. Si l'une manque, l'état le dit et l'interface propose un seul geste guidé (« Ouvrir Unsloth »).

Les fonctions de mesure et de calcul sont pures (racine du système, commandes et HTTP injectés) : l'interface les relit par
``importlib`` (``unsloth_serveur56119``) et les essais les exercent sur une machine simulée, sans jamais lancer ce script en root.

    python3 configure-moteur-serveur.py --appliquer-demande      # lancé par systemd (axiorhub-moteur-demande.service)
"""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import secrets
import shutil
import stat
import subprocess
import sys
import time

BASE = Path('/opt/axiorhub-mail-agent/current')
DOSSIER = Path('/var/lib/axiorhub-mail-agent/moteur-serveur')
ETAT_PRIVE = PurePosixPath('/etc/axiorhub-mail-agent/moteur-serveur.json')
CACHE = PurePosixPath('/var/cache/axiorhub-moteur-serveur')          # script officiel gardé (root, 0700) entre le récapitulatif et l'installation
VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')     # partagé avec miseajour.py et openwebui-root.py
SERVICE = 'axiorhub-mail'
COMPTE = 'unsloth'
HOME = PurePosixPath('/opt/unsloth')
STUDIO = HOME / 'studio'
MODELES = HOME / 'modeles'
COMMANDE = STUDIO / 'bin' / 'unsloth'
NOM_UNITE = 'unsloth-studio.service'
UNITE = PurePosixPath('/etc/systemd/system') / NOM_UNITE
UNITE_D = PurePosixPath('/etc/systemd/system') / (NOM_UNITE + '.d')
SCRIPT_URL = 'https://unsloth.ai/install.sh'
HOTES_SCRIPT = ('unsloth.ai',)
HOTES_HF = ('huggingface.co', '.huggingface.co', '.hf.co')
URL_HF = 'https://huggingface.co/%s/resolve/%s/%s'
OLLAMA = ('127.0.0.1', 11434)
PORT_DEBUT = 8890
PORTS_EXCLUS = frozenset((8795, 8797, 8799, 8888))           # ports des essais d'AxiorHub ; 8888 souvent pris (Jitsi)
MAX_DEMANDE = 8192
ACTIONS = ('preparer', 'installer', 'regler', 'recharger', 'demarrer', 'arreter', 'mettre_a_jour', 'desinstaller',
           'activer_entrainement', 'entrainer', 'entrainement_pause', 'entrainement_reprendre', 'entrainement_annuler', 'adopter',
           'revenir_modele')
CONTEXTES = (8192, 16384, 32768, 65536, 131072)
CACHES = ('q8_0', 'f16', 'q4_0')
OCTETS_CACHE = {'f16': 2.0, 'q8_0': 34 / 32, 'q4_0': 18 / 32}   # octets par élément du cache de clés et valeurs (blocs de 32 de llama.cpp)
RANGS = (8, 16, 32, 64)
SEQUENCES = (512, 1024, 2048, 4096)
HEX32 = re.compile(r'^[0-9a-f]{32}$')
HEX64 = re.compile(r'^[0-9a-f]{64}$')
HEURE = re.compile(r'^(?:[01]\d|2[0-3]):[0-5]\d$')
# paramètre → (type, contrainte) ; liste fermée, jamais de texte libre
PARAMETRES = {
    'empreinte': ('hex64', None), 'modele': ('catalogue', None), 'contexte': ('choix', CONTEXTES), 'cache': ('choix', CACHES),
    'creneaux': ('entier', (1, 2)), 'vision': ('bool', None), 'reflexion': ('bool', None), 'telecharger': ('bool', None),
    'liberer': ('bool', None), 'supprimer_modeles': ('bool', None),
    'rang': ('choix', RANGS), 'sequence': ('choix', SEQUENCES), 'epoques': ('entier', (1, 5)), 'lot': ('entier', (1, 8)),
    'taux': ('reel', (1e-5, 5e-4)), 'jeu': ('hex32', None), 'base': ('catalogue', None), 'nuit': ('bool', None),
    'debut': ('heure', None), 'fin': ('heure', None), 'version': ('entier', (1, 1000)),
}
PARAMETRES_ACTION = {
    'preparer': (), 'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',),
    'regler': ('modele', 'contexte', 'cache', 'creneaux', 'vision', 'reflexion', 'telecharger'),
    'recharger': ('liberer',), 'demarrer': (), 'arreter': (), 'desinstaller': ('supprimer_modeles',),
    'activer_entrainement': (), 'entrainer': ('base', 'jeu', 'rang', 'sequence', 'epoques', 'lot', 'taux', 'nuit', 'debut', 'fin'),
    'entrainement_pause': (), 'entrainement_reprendre': (), 'entrainement_annuler': (), 'adopter': ('version',), 'revenir_modele': (),
}
OBLIGATOIRES = {'installer': ('empreinte',), 'mettre_a_jour': ('empreinte',), 'regler': ('modele',), 'entrainer': ('base', 'jeu'),
                'adopter': ('version',)}

# Catalogue qualifié (modèles GGUF d'Unsloth) : révision, fichiers, tailles et sha256 relevés sur Hugging Face le 2026-12-06 (mêmes valeurs
# que ``agent/installation_moteur56118.GGUF``) ; architecture lue le 2026-12-07 dans les ``config.json`` officiels (``Qwen/Qwen3.5-9B``,
# ``Qwen/Qwen4-35B-A3B``) : couches, une couche d'attention complète sur quatre (``full_attention_interval``), têtes de clés et valeurs,
# dimension des têtes, couches à attention linéaire (état constant). ``cpu_prevu`` : octets gardés en mémoire ordinaire PAR CONCEPTION (table
# « engram » de Qwen4, ``-ot per_layer_token_embd=CPU``) : ils ne comptent jamais comme « restés hors des cartes ».
CATALOGUE = {
    'qwen3.5-9b': {'nom': 'Qwen3.5-9B', 'depot': 'unsloth/Qwen3.5-9B-GGUF', 'revision': '3885219b6810b007914f3a7950a8d1b469d598a5',
                   'alias': 'Qwen3.5-9B-Q4_K_M', 'quantification': 'Q4_K_M', 'licence': 'Apache-2.0', 'experts': False, 'milliards': 9,
                   'famille': 'qwen3.5',
                   'fichiers': (('Qwen3.5-9B-Q4_K_M.gguf', 5680522464, '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8'),),
                   'vision': ('mmproj-F16.gguf', 918166080, 'f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f'),
                   'cpu_prevu': 0, 'couches': 32, 'couches_attention': 8, 'tetes_kv': 4, 'dim_tete': 256,
                   'lineaire': {'tetes_v': 32, 'dim_k': 128, 'dim_v': 128}, 'options': ()},
    'qwen4-35b-a3b': {'nom': 'Qwen4-35B-A3B', 'depot': 'unsloth/Qwen4-35B-A3B-GGUF', 'revision': '85a51187d937d87d799be9a10fa30732ee31432c',
                      'alias': 'Qwen4-35B-A3B-UD-Q4_K_M', 'quantification': 'UD-Q4_K_M', 'licence': 'Apache-2.0', 'experts': True, 'milliards': 35,
                      'famille': 'qwen4',
                      'fichiers': (('UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf', 23664328800,
                                    'e726deb276e49404c7f4c9f9b095755f658504fc7a2debd81c23f50be45f7d76'),
                                   ('UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf', 11520258240,
                                    '419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4')),
                      'vision': ('mmproj-F16.gguf', 899283200, '3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6'),
                      'cpu_prevu': 11520258240, 'couches': 40, 'couches_attention': 10, 'tetes_kv': 2, 'dim_tete': 256,
                      'lineaire': {'tetes_v': 32, 'dim_k': 128, 'dim_v': 128}, 'options': ('-ot', 'per_layer_token_embd=CPU')},
}
# Cartes : identifiants PCI des fabricants ; ROCm : architectures de la liste officielle (consommateur et station), à tenir à jour
VENDEURS = {'0x10de': 'nvidia', '0x1002': 'amd', '0x8086': 'intel'}
ROCM_OFFICIEL = frozenset(('gfx906', 'gfx908', 'gfx90a', 'gfx940', 'gfx941', 'gfx942', 'gfx1030', 'gfx1100', 'gfx1101', 'gfx1200', 'gfx1201'))
# Quelques identifiants de cartes AMD grand public (lus dans ``/sys/class/drm/card*/device/device``) quand rocminfo est absent
AMD_GFX = {'0x7480': 'gfx1102', '0x7483': 'gfx1102', '0x744c': 'gfx1100', '0x747e': 'gfx1101', '0x73bf': 'gfx1030', '0x73df': 'gfx1031',
           '0x73ff': 'gfx1032', '0x67df': 'gfx803', '0x687f': 'gfx900', '0x7550': 'gfx1201'}
MARGE_CALCUL = 1_500_000_000      # tampons de calcul de llama.cpp, toutes cartes (prudent)
RESTE_MINI = 2_000_000_000         # marge restante exigée pour porter le contexte à 65 536 ou passer à deux créneaux
RESERVE_OLLAMA_DEFAUT = 1_000_000_000
SEUIL_HORS_CARTES = 0.10           # au-delà de 10 % du modèle hors des cartes : avertissement et « Libérer les cartes et recharger »
LIGNE_BUFFER = re.compile(r'load_tensors:\s+(?P<nom>[A-Za-z_]+\d*(?:_[A-Za-z]+)?)\s+model buffer size\s*=\s*(?P<mio>[\d.]+)\s*MiB')
LIGNE_COUCHES = re.compile(r'offloaded\s+(?P<n>\d+)/(?P<m>\d+)\s+layers\s+to\s+GPU')
LIGNE_GARDEE = re.compile(r'load_tensors:|offloaded \d+/\d+ layers|llama_model_load|model loaded|failed to load')
# API d'Unsloth Studio : À VÉRIFIER sur une vraie installation (seuls ``/v1/models`` et ``/v1/chat/completions`` sont documentés). Chaque
# appel a un repli guidé ; aucune de ces adresses n'est jamais reçue d'une demande.
API_UNSLOTH = {'sante': ('GET', '/api/health'), 'connexion': ('POST', '/api/auth/login'), 'mot_de_passe': ('POST', '/api/auth/change-password'),
               'cle': ('POST', '/api/auth/api-keys'), 'charger': ('POST', '/api/inference/load'), 'decharger': ('POST', '/api/inference/unload'),
               'entrainer': ('POST', '/api/train/start'), 'entrainement': ('GET', '/api/train/status'), 'exporter': ('POST', '/api/export/gguf'),
               # 5.6.127 : « Keep multiple models loaded » (Settings > System > Model memory), lu dans le code d'Unsloth Studio
               # (routes/settings.py, PUT /api/settings/multi-model, {"mode": "off" | "fit" | "always"}, effet au chargement suivant)
               'multi_modele': ('PUT', '/api/settings/multi-model')}
UTILISATEUR_UNSLOTH = 'unsloth'    # compte d'administration créé par Unsloth au premier démarrage (à vérifier)


class Refus(Exception):
    """Refus ou échec propre ; ``prive`` : état à garder malgré l'échec (par exemple « entraînement impossible, retour effectué »)."""

    def __init__(self, code='', prive=None):
        super().__init__(code)
        self.prive = prive


def maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ================================================================================================ validation (sans effet)
def valider_parametre(nom, valeur):
    genre, c = PARAMETRES[nom]
    ok = ((genre == 'bool' and type(valeur) is bool) or (genre == 'hex64' and isinstance(valeur, str) and bool(HEX64.fullmatch(valeur)))
          or (genre == 'hex32' and isinstance(valeur, str) and bool(HEX32.fullmatch(valeur)))
          or (genre == 'catalogue' and isinstance(valeur, str) and valeur in CATALOGUE)
          or (genre == 'choix' and type(valeur) in (int, str) and valeur in c)
          or (genre == 'entier' and type(valeur) is int and c[0] <= valeur <= c[1])
          or (genre == 'reel' and type(valeur) in (int, float) and c[0] <= float(valeur) <= c[1])
          or (genre == 'heure' and isinstance(valeur, str) and bool(HEURE.fullmatch(valeur))))
    if not ok:
        raise Refus('valeur_invalide')
    return float(valeur) if genre == 'reel' else valeur


def valider_demande(data):
    """Demande propre (dict) ou ``Refus`` : action de la liste fermée, paramètres de l'action seulement, typés et bornés. Commun à
    l'interface (contrôle avant le dépôt) et au lanceur root (contrôle à la lecture)."""
    if not isinstance(data, dict):
        raise Refus('demande_refusee')
    action = data.get('action')
    if action not in ACTIONS:
        raise Refus('action_inconnue')
    propre = {'action': action, 'id': re.sub(r'[^A-Za-z0-9_.:-]', '', str(data.get('id') or ''))[:80],
              'par': re.sub(r'[^\w@.\-]', '', str(data.get('par') or ''))[:80]}
    for nom in PARAMETRES_ACTION[action]:
        if nom in data and data[nom] is not None:
            propre[nom] = valider_parametre(nom, data[nom])
    for nom in OBLIGATOIRES.get(action, ()):
        if nom not in propre:
            raise Refus('parametre_manquant')
    return propre   # tout autre champ (commande, chemin, adresse, variable, image…) est ignoré


# ================================================================================================ système (injecté pour les essais)
class Systeme:
    """Accès au système : racine des fichiers (``/`` en vrai, un dossier simulé dans les essais), commandes, HTTP de bouclage,
    téléchargements des seules sources officielles. Rien d'autre ne touche la machine."""

    def __init__(self, racine='/', executer=None, http=None, telecharger=None, attendre=time.sleep, horloge=time.time):
        self.racine = Path(racine)
        self._executer = executer
        self._http = http
        self._telecharger = telecharger
        self.attendre, self.horloge = attendre, horloge

    def chemin(self, p):
        return self.racine / str(p).replace(chr(92), '/').lstrip('/')

    def lancer(self, args, entree=None, delai=600, env=None):
        """(code, sortie) ; commande absente : (127, '')."""
        if self._executer:
            return self._executer(list(args), entree=entree, env=env)
        try:
            r = subprocess.run(list(args), input=entree, capture_output=True, timeout=delai, check=False,
                               env=dict(os.environ, **env) if env else None)
        except FileNotFoundError:
            return 127, ''
        except subprocess.TimeoutExpired:
            return 124, ''
        sortie = r.stdout if isinstance(r.stdout, str) else (r.stdout or b'').decode('utf-8', 'replace')
        return r.returncode, sortie

    def http(self, methode, port, chemin, corps=None, entetes=None, delai=30, hote='127.0.0.1'):
        """(statut, données JSON ou None) ; bouclage seulement. Injoignable : (0, None)."""
        if hote != '127.0.0.1':
            raise Refus('adresse_non_locale')
        if self._http:
            return self._http(methode, int(port), chemin, corps, dict(entetes or {}))
        import http.client
        conn = http.client.HTTPConnection('127.0.0.1', int(port), timeout=delai)
        try:
            brut = json.dumps(corps).encode() if corps is not None else None
            h = dict(entetes or {}, Accept='application/json')
            if brut is not None:
                h['Content-Type'] = 'application/json'
            conn.request(methode, chemin, body=brut, headers=h)
            r = conn.getresponse()
            data = r.read(2_000_000)
            try:
                return r.status, (json.loads(data.decode('utf-8')) if data else None)
            except ValueError:
                return r.status, None
        except OSError:
            return 0, None
        finally:
            conn.close()

    def telecharger(self, url, cible, hotes, taille=None, sha256=None, annule=None):
        """Fichier officiel : hôtes de la source seulement (redirections comprises), taille et empreinte contrôlées avant de le garder."""
        if self._telecharger:
            return self._telecharger(url, Path(cible), hotes, taille, sha256)
        import urllib.request
        from urllib.parse import urlsplit

        def permis(u):
            h = (urlsplit(u).hostname or '').lower()
            return urlsplit(u).scheme == 'https' and any(h == x.lstrip('.') or (x.startswith('.') and h.endswith(x)) for x in hotes)
        if not permis(url):
            raise Refus('source_non_officielle')
        cible = Path(cible)
        cible.parent.mkdir(parents=True, exist_ok=True)
        part = cible.with_name(cible.name + '.part')
        deja = part.stat().st_size if part.is_file() else 0
        req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote', **({'Range': 'bytes=%d-' % deja} if deja else {})})
        h = hashlib.sha256()
        with urllib.request.urlopen(req, timeout=60) as r:
            if not permis(r.geturl()):
                raise Refus('redirection_refusee')
            if deja and getattr(r, 'status', 200) == 206:
                with open(part, 'rb') as f:
                    for bloc in iter(lambda: f.read(1 << 20), b''):
                        h.update(bloc)
                mode = 'ab'
            else:
                mode = 'wb'
            with open(part, mode) as f:
                for bloc in iter(lambda: r.read(1 << 20), b''):
                    if annule and annule():
                        raise Refus('operation_annulee')
                    f.write(bloc)
                    h.update(bloc)
        if taille is not None and part.stat().st_size != taille:
            raise Refus('taille_differente')
        if sha256 is not None and h.hexdigest() != sha256:
            part.unlink()
            raise Refus('empreinte_differente')
        os.replace(part, cible)
        return h.hexdigest()


# ================================================================================================ mesure de la machine (lecture seule)
def _lire(systeme, p, limite=4096):
    try:
        return systeme.chemin(p).read_text(encoding='utf-8', errors='replace')[:limite].strip()
    except OSError:
        return ''


def cartes(systeme):
    """[{carte, fabricant, device, gfx, vram_total, vram_utilisee}] d'après ``/sys/class/drm/card*/device`` (AMD : ``mem_info_vram_*`` ;
    NVIDIA : ``nvidia-smi``)."""
    out = []
    drm = systeme.chemin('/sys/class/drm')
    try:
        noms = sorted(n for n in os.listdir(drm) if re.fullmatch(r'card\d+', n))
    except OSError:
        noms = []
    for nom in noms:
        dev = '/sys/class/drm/%s/device' % nom
        fab = VENDEURS.get(_lire(systeme, dev + '/vendor').lower(), '')
        if not fab:
            continue
        device = _lire(systeme, dev + '/device').lower()
        total = _lire(systeme, dev + '/mem_info_vram_total')
        utilisee = _lire(systeme, dev + '/mem_info_vram_used')
        out.append({'carte': nom, 'fabricant': fab, 'device': device, 'gfx': AMD_GFX.get(device, '') if fab == 'amd' else '',
                    'vram_total': int(total) if total.isdigit() else 0, 'vram_utilisee': int(utilisee) if utilisee.isdigit() else 0})
    if any(c['fabricant'] == 'nvidia' for c in out):
        code, sortie = systeme.lancer(['nvidia-smi', '--query-gpu=name,memory.total,memory.used', '--format=csv,noheader,nounits'], delai=20)
        lignes = [l for l in sortie.splitlines() if l.strip()] if code == 0 else []
        nv = [c for c in out if c['fabricant'] == 'nvidia']
        for c, ligne in zip(nv, lignes):
            parts = [x.strip() for x in ligne.split(',')]
            if len(parts) >= 3 and parts[1].isdigit() and parts[2].isdigit():
                c.update(nom=parts[0][:60], vram_total=int(parts[1]) * 1024 * 1024, vram_utilisee=int(parts[2]) * 1024 * 1024)
    return out


def rocm(systeme):
    """{'gfx': [...], 'complet': bool} : architectures vues par ``rocminfo`` ; installation complète si le compilateur de ROCm est là."""
    code, sortie = systeme.lancer(['rocminfo'], delai=30)
    gfx = sorted(set(re.findall(r'\bName:\s+(gfx[0-9a-f]+)\b', sortie))) if code == 0 else []
    complet = bool(gfx) and (systeme.chemin('/opt/rocm/llvm/bin/clang').exists() or systeme.chemin('/opt/rocm/bin/hipcc').exists())
    return {'gfx': gfx, 'complet': complet}


def vulkan(systeme):
    code, sortie = systeme.lancer(['vulkaninfo', '--summary'], delai=30)
    return code == 0 and bool(re.search(r'deviceName\s*=', sortie))


def nvidia_cuda(systeme):
    code, _ = systeme.lancer(['nvidia-smi', '-L'], delai=20)
    return code == 0


def memoire(systeme):
    """(mémoire ordinaire totale, disponible) en octets d'après ``/proc/meminfo``."""
    texte = _lire(systeme, '/proc/meminfo', 20000)
    vals = {k: int(v) * 1024 for k, v in re.findall(r'^(MemTotal|MemAvailable):\s+(\d+)\s+kB', texte, re.M)}
    return vals.get('MemTotal', 0), vals.get('MemAvailable', 0)


def disque_libre(systeme, p='/opt'):
    d = systeme.chemin(p)
    while not d.exists() and d.parent != d:
        d = d.parent
    try:
        return shutil.disk_usage(d).free
    except OSError:
        return 0


def ports_occupes(systeme):
    """Ports TCP en écoute d'après ``ss -ltnH`` (aucune connexion ouverte) ; ``ss`` absent : None."""
    code, sortie = systeme.lancer(['ss', '-ltnH'], delai=20)
    if code != 0:
        return None
    ports = set()
    for ligne in sortie.splitlines():
        cols = ligne.split()
        if len(cols) >= 4:
            m = re.search(r':(\d+)$', cols[3])
            if m:
                ports.add(int(m.group(1)))
    return ports


def port_libre(occupes, debut=None, fin=None):
    """Premier port libre à partir de 8890 (jamais les ports des essais ni 8888)."""
    if occupes is None:
        raise Refus('ports_illisibles')
    debut = PORT_DEBUT if debut is None else debut
    for p in range(debut, fin or debut + 200):
        if p not in occupes and p not in PORTS_EXCLUS:
            return p
    raise Refus('aucun_port_libre')


def bac_a_sable(systeme):
    """Bac à sable d'Unsloth (bubblewrap) utilisable par un compte ordinaire ? AppArmor peut l'interdire
    (``kernel.apparmor_restrict_unprivileged_userns = 1``) : essai réel avec ``nobody``, jamais supposé."""
    code, _ = systeme.lancer(['runuser', '-u', 'nobody', '--', 'bwrap', '--ro-bind', '/', '/', '--dev', '/dev', 'true'], delai=20)
    return code == 0


def moteur_calcul(cartes_, rocm_, vulkan_ok, cuda_ok):
    """(moteur, raison) : NVIDIA → CUDA ; AMD officiellement pris en charge par ROCm avec installation complète → ROCm ; autre AMD ou
    Intel → Vulkan ; sans carte → processeur."""
    fabs = {c['fabricant'] for c in cartes_}
    if 'nvidia' in fabs and cuda_ok:
        return 'cuda', 'carte NVIDIA'
    if 'amd' in fabs:
        gfx = set(rocm_.get('gfx') or ()) or {c['gfx'] for c in cartes_ if c['fabricant'] == 'amd' and c['gfx']}
        if rocm_.get('complet') and gfx and gfx <= ROCM_OFFICIEL:
            return 'rocm', 'carte AMD prise en charge par ROCm'
        return 'vulkan', 'carte AMD sans ROCm complet (%s)' % (', '.join(sorted(gfx)) or 'architecture inconnue')
    if 'intel' in fabs or 'nvidia' in fabs:
        return 'vulkan', 'carte sans pilote de calcul dédié'
    return 'cpu', 'aucune carte graphique'


def mesurer(systeme, avec_ports=True):
    """Machine mesurée en lecture seule : cartes, ROCm, Vulkan, CUDA, mémoire, disque, ports, bac à sable, moteur de calcul proposé."""
    cs = cartes(systeme)
    r = rocm(systeme) if any(c['fabricant'] == 'amd' for c in cs) else {'gfx': [], 'complet': False}
    vk = vulkan(systeme) if cs else False
    cu = nvidia_cuda(systeme) if any(c['fabricant'] == 'nvidia' for c in cs) else False
    total, dispo = memoire(systeme)
    moteur, raison = moteur_calcul(cs, r, vk, cu)
    out = {'cartes': cs, 'rocm': r, 'vulkan': vk, 'cuda': cu, 'memoire_totale': total, 'memoire_disponible': dispo,
           'disque_libre': disque_libre(systeme), 'moteur': moteur, 'raison': raison, 'bac_a_sable': bac_a_sable(systeme)}
    if avec_ports:
        occ = ports_occupes(systeme)
        out['ports_occupes'] = sorted(occ) if occ is not None else None
        try:
            out['port'] = port_libre(occ)
        except Refus as ex:
            out['port'], out['port_motif'] = None, str(ex)
    return out


# ================================================================================================ calcul des réglages (F2)
def besoin(modele, contexte=32768, cache='q8_0', creneaux=1, vision=False):
    """Mémoire des cartes nécessaire (octets), formule écrite : poids sur les cartes (fichiers GGUF moins la part gardée en mémoire ordinaire
    par conception) + cache de contexte (2 × couches d'attention × têtes kv × dimension × octets par élément × contexte × créneaux) + état des
    couches à attention linéaire (constant, float32, par créneau) + projecteur d'images (si la vision est sur ce moteur) + tampons de calcul."""
    m = CATALOGUE[modele]
    poids = sum(t for _n, t, _s in m['fichiers']) - m['cpu_prevu']
    kv = 2 * m['couches_attention'] * m['tetes_kv'] * m['dim_tete'] * OCTETS_CACHE[cache] * contexte * creneaux
    lin = m.get('lineaire') or {}
    etat = (m['couches'] - m['couches_attention']) * lin.get('tetes_v', 0) * lin.get('dim_k', 0) * lin.get('dim_v', 0) * 4 * creneaux
    proj = m['vision'][1] if vision and m.get('vision') else 0
    return {'poids': int(poids), 'cache': int(kv), 'etat': int(etat), 'vision': int(proj), 'marge': MARGE_CALCUL,
            'total': int(poids + kv + etat + proj + MARGE_CALCUL)}


def reserve_ollama(modeles_ollama, controle=''):
    """Réserve laissée à Ollama : taille du plus petit modèle de relecture installé (le modèle du rôle Contrôle s'il est connu, sinon le
    plus petit modèle d'Ollama hors modèles d'index), plus 1 Go. Sans Ollama : 0."""
    tailles = [(str(m.get('nom') or ''), int(m.get('taille') or 0)) for m in modeles_ollama or ()
               if int(m.get('taille') or 0) > 0 and 'embed' not in str(m.get('nom') or '').lower()]   # un modèle d'index ne relit pas
    if not tailles:
        return 0
    choisis = [t for n, t in tailles if controle and n == controle] or [min(t for _n, t in tailles)]
    return choisis[0] + RESERVE_OLLAMA_DEFAUT


def disponible_cartes(cartes_, charges_ollama, reserve):
    """Mémoire des cartes utilisable par Unsloth : total − réserve d'Ollama − mémoire prise par d'autres programmes qu'Ollama (les modèles
    qu'Ollama a chargés seront déchargés au besoin et ne comptent pas)."""
    total = sum(int(c.get('vram_total') or 0) for c in cartes_)
    utilisee = sum(int(c.get('vram_utilisee') or 0) for c in cartes_)
    ollama = sum(int(m.get('vram') or 0) for m in charges_ollama or ())
    autres = max(0, utilisee - ollama)
    return max(0, total - reserve - autres)


def proposer(machine, modeles_ollama=(), charges_ollama=(), controle='', vision_ollama=True, choix=None):
    """Réglage proposé (F2) : le plus grand modèle du catalogue qui tient ENTIÈREMENT sur les cartes, réserve d'Ollama laissée ; modèles à
    experts préférés quand la mémoire des cartes est limitée (moins de 24 Go) ; contexte 32 768 porté à 65 536 si la marge le permet ;
    cache q8_0 ; un créneau, deux si la marge le permet ; vision coupée quand Ollama garde les images ; réflexion coupée ; répartition
    automatique sur toutes les cartes. ``choix`` : même calcul pour un modèle imposé (« Choisir moi-même »)."""
    cs = [c for c in machine.get('cartes') or () if c.get('vram_total')]
    reserve = reserve_ollama(modeles_ollama, controle)
    dispo = disponible_cartes(cs, charges_ollama, reserve)
    vision = not vision_ollama
    total_cartes = sum(c['vram_total'] for c in cs)
    lignes = []
    for cle, m in CATALOGUE.items():
        b = besoin(cle, 32768, 'q8_0', 1, vision)
        lignes.append({'modele': cle, 'nom': m['nom'], 'experts': m['experts'], 'milliards': m['milliards'], 'besoin': b['total'],
                       'tient': bool(cs) and b['total'] <= dispo, 'taille': sum(t for _n, t, _s in m['fichiers'])})
    tiennent = [l for l in lignes if l['tient']]
    limite = total_cartes < 24_000_000_000
    tiennent.sort(key=lambda l: ((l['experts'] if limite else 0), l['milliards']), reverse=True)
    if choix:
        if choix not in CATALOGUE:
            raise Refus('modele_inconnu')
        retenu = next(l for l in lignes if l['modele'] == choix)
    else:
        retenu = tiennent[0] if tiennent else None
    if retenu is None:
        return {'modele': '', 'tient': False, 'reserve_ollama': reserve, 'disponible': dispo, 'cartes': len(cs), 'catalogue': lignes,
                'motif': 'aucune_carte' if not cs else 'aucun_modele_ne_tient'}
    cle = retenu['modele']
    contexte, creneaux = 32768, 1
    if besoin(cle, 65536, 'q8_0', 1, vision)['total'] + RESTE_MINI <= dispo:
        contexte = 65536
    if besoin(cle, contexte, 'q8_0', 2, vision)['total'] + RESTE_MINI <= dispo:
        creneaux = 2
    b = besoin(cle, contexte, 'q8_0', creneaux, vision)
    part = min(1.0, dispo / b['total']) if b['total'] else 0.0
    return {'modele': cle, 'nom': CATALOGUE[cle]['nom'], 'quantification': CATALOGUE[cle]['quantification'], 'tient': b['total'] <= dispo,
            'contexte': contexte, 'cache': 'q8_0', 'creneaux': creneaux, 'vision': vision, 'reflexion': False, 'repartition': 'toutes',
            'besoin': b, 'disponible': dispo, 'reserve_ollama': reserve, 'part_prevue': round(part, 3), 'cartes': len(cs),
            'taille': retenu['taille'], 'catalogue': lignes}


# ================================================================================================ part sur les cartes (F3)
def analyser_journal(lignes, cpu_prevu=0):
    """Part du modèle réellement sur les cartes d'après le DERNIER chargement du journal : tampons « Vulkan0 », « CUDA0 », « ROCm0 »,
    « Metal » → cartes ; « CPU », « CPU_Mapped », « *_Host » → mémoire ordinaire. La part gardée en mémoire ordinaire par conception
    (``cpu_prevu``) est retirée avant le calcul. Rend None si aucun chargement n'est lu."""
    blocs, courant, fin_bloc = [], None, False
    for ligne in lignes or ():
        m = LIGNE_BUFFER.search(str(ligne))
        c = LIGNE_COUCHES.search(str(ligne))
        if m:
            if courant is None or fin_bloc:
                courant = {'cartes': {}, 'ordinaire': {}, 'couches': None}
                blocs.append(courant)
                fin_bloc = False
            nom, mio = m.group('nom'), float(m.group('mio'))
            hote = nom.upper().startswith('CPU') or nom.endswith('_Host')
            (courant['ordinaire'] if hote else courant['cartes'])[nom] = mio
        elif c:
            if courant is None or fin_bloc:
                courant = {'cartes': {}, 'ordinaire': {}, 'couches': None}
                blocs.append(courant)
            courant['couches'] = (int(c.group('n')), int(c.group('m')))
            fin_bloc = bool(courant['cartes'] or courant['ordinaire'])
    if not blocs:
        return None
    b = blocs[-1]
    cartes_o = sum(b['cartes'].values()) * 1048576
    ordinaire = sum(b['ordinaire'].values()) * 1048576
    hors = max(0.0, ordinaire - cpu_prevu)
    total = cartes_o + hors
    part = (cartes_o / total) if total else (1.0 if b['couches'] and b['couches'][0] == b['couches'][1] else 0.0)
    return {'part': round(part, 3), 'cartes_octets': int(cartes_o), 'ordinaire_octets': int(ordinaire), 'hors_cartes_octets': int(hors),
            'couches': '%d/%d' % b['couches'] if b['couches'] else '', 'avertir': total > 0 and hors / total > SEUIL_HORS_CARTES,
            'detail': {k: round(v) for k, v in dict(b['cartes'], **b['ordinaire']).items()}}


def lignes_chargement(texte, limite=200):
    """Lignes utiles du journal (chargement du modèle) : rien d'autre ne sort du journal (aucune requête, aucun texte de conversation)."""
    out = [l.strip()[:240] for l in str(texte or '').splitlines() if LIGNE_GARDEE.search(l)]
    return out[-limite:]


# ================================================================================================ unité systemd
def contenu_unite(port, outils_coupes, moteur):
    """Service d'Unsloth Studio : compte dédié, écoute sur 127.0.0.1 seulement, port choisi par le code, outils coupés sans bac à sable."""
    if not isinstance(port, int) or not 1024 < port < 65536 or port in PORTS_EXCLUS:
        raise Refus('port_invalide')
    if moteur not in ('cuda', 'rocm', 'vulkan', 'cpu'):
        raise Refus('moteur_invalide')
    args = '%s studio -H 127.0.0.1 -p %d%s' % (COMMANDE, port, ' --disable-tools' if outils_coupes else '')
    groupes = 'SupplementaryGroups=render video\n' if moteur in ('rocm', 'vulkan', 'cuda') else ''
    return ('[Unit]\nDescription=Unsloth Studio (moteur local d’AxiorHub, installé depuis les Paramètres)\nAfter=network-online.target\n\n'
            '[Service]\nUser=%s\nGroup=%s\n%sEnvironment=UNSLOTH_STUDIO_HOME=%s\nEnvironment=HOME=%s\nExecStart=%s\nRestart=on-failure\n'
            'RestartSec=5\nNoNewPrivileges=yes\nPrivateTmp=yes\nProtectSystem=full\n\n[Install]\nWantedBy=multi-user.target\n') % (
        COMPTE, COMPTE, groupes, STUDIO, HOME, args)


def contenu_rocm(gfx):
    """``unsloth-studio.service.d/rocm.conf`` (F6) : variables de compatibilité déduites de la génération de la carte, jamais reçues."""
    hsa = hsa_override(gfx)
    if not hsa:
        raise Refus('carte_non_compatible')
    return '[Service]\nEnvironment=HSA_OVERRIDE_GFX_VERSION=%s\nEnvironment=UNSLOTH_ROCM_GFX_ARCH=%s\n' % (hsa, gfx)


def hsa_override(gfx):
    """RDNA3 (gfx110x) → 11.0.0 ; RDNA2 (gfx103x) → 10.3.0 ; architecture officielle → '' (aucun réglage) ; trop ancienne → None."""
    gfx = str(gfx or '')
    if gfx in ROCM_OFFICIEL:
        return ''
    if re.fullmatch(r'gfx110[0-3]', gfx):
        return '11.0.0'
    if re.fullmatch(r'gfx103[0-6]', gfx):
        return '10.3.0'
    return None


# ================================================================================================ dossiers sans suivre de lien (root)
def ouvrir_dossier(chemin, creer=False, uid=None, gid=None, mode=None):
    """Dossier ouvert sans suivre de lien (``O_DIRECTORY|O_NOFOLLOW``), droits réglés sur le descripteur (même règle qu'``openwebui-root``)."""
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
        if stat.S_ISDIR(st.st_mode):
            os.rename(nom, _dans(dossier, dfd, '.demande-refusee-%d' % int(time.time() * 1000)), src_dir_fd=dfd, dst_dir_fd=dfd)
            raise Refus('demande_refusee')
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
    """Fichier écrit dans le dossier ouvert sans suivre de lien : temporaire exclusif, droits sur le descripteur, puis renommage."""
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


def remettre(dossier, nature, valeur, uid=None):
    """Secret remis à l'interface (``remise-<nature>.json``, 0600, au compte du service) : elle le range au coffre puis efface le fichier.
    Jamais écrit dans ``etat.json`` ni au journal."""
    if nature not in ('cle', 'mot_de_passe'):
        raise Refus('remise_inconnue')
    _ecrire_dans(dossier, 'remise-%s.json' % nature, json.dumps({'nature': nature, 'valeur': valeur, 'le': maintenant()}), 0o600, uid=uid)


def annulation_demandee(dossier):
    return os.path.lexists(os.path.join(str(dossier), 'annulation'))


def _ids_service():
    try:
        import pwd
        p = pwd.getpwnam(SERVICE)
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


# ================================================================================================ Unsloth Studio (adaptateur, à vérifier)
class Unsloth:
    """Appels à Unsloth Studio sur 127.0.0.1. Les adresses d'API (``API_UNSLOTH``) sont À VÉRIFIER : chaque méthode rend None quand
    l'appel n'est pas pris en charge, et l'appelant passe au repli guidé."""

    def __init__(self, systeme, port):
        self.s, self.port = systeme, int(port)

    def _appel(self, nom, corps=None, jeton=''):
        methode, chemin = API_UNSLOTH[nom]
        return self.s.http(methode, self.port, chemin, corps, {'Authorization': 'Bearer ' + jeton} if jeton else {})

    def sante(self):
        statut, _ = self.s.http('GET', self.port, '/v1/models')
        return statut in (200, 401, 403)

    def connexion(self, mot_de_passe):
        statut, d = self._appel('connexion', {'username': UTILISATEUR_UNSLOTH, 'password': mot_de_passe})
        jeton = (d or {}).get('access_token') if isinstance(d, dict) else None
        return str(jeton) if statut == 200 and jeton else None

    def changer_mot_de_passe(self, ancien, nouveau):
        """CLI ``unsloth studio reset-password`` (mot de passe sur l'entrée standard), sinon API ; True si l'un des deux a marché."""
        code, _ = self.s.lancer(['runuser', '-u', COMPTE, '--', str(COMMANDE), 'studio', 'reset-password', '--password-stdin'],
                                entree=nouveau + '\n', env={'UNSLOTH_STUDIO_HOME': str(STUDIO), 'HOME': str(HOME)})
        if code == 0:
            return True
        jeton = self.connexion(ancien)
        if not jeton:
            return False
        statut, _ = self._appel('mot_de_passe', {'current_password': ancien, 'new_password': nouveau}, jeton)
        return statut in (200, 204)

    def creer_cle(self, mot_de_passe):
        jeton = self.connexion(mot_de_passe)
        if not jeton:
            return None
        statut, d = self._appel('cle', {'name': 'AxiorHub Pilote'}, jeton)
        cle = (d or {}).get('key') if isinstance(d, dict) else None
        return cle if statut in (200, 201) and isinstance(cle, str) and re.fullmatch(r'sk-unsloth-[A-Za-z0-9_-]{8,200}', cle) else None

    def charger(self, cle, chemins, reglages):
        statut, _ = self._appel('charger', {'model_path': str(chemins[0]), 'mmproj_path': str(reglages.get('mmproj') or '') or None,
                                            'n_ctx': reglages['contexte'], 'cache_type_k': reglages['cache'], 'cache_type_v': reglages['cache'],
                                            'n_parallel': reglages['creneaux'], 'n_gpu_layers': -1, 'split_mode': 'layer',
                                            'reasoning': bool(reglages.get('reflexion')), 'extra_args': list(reglages.get('options') or ())}, cle)
        return statut in (200, 201, 202)

    def decharger(self, cle):
        statut, _ = self._appel('decharger', {}, cle)
        return statut in (200, 204)


# ================================================================================================ Ollama (bouclage)
def ollama_charges(systeme):
    statut, d = systeme.http('GET', OLLAMA[1], '/api/ps')
    if statut != 200 or not isinstance(d, dict):
        return []
    return [{'nom': str(m.get('name') or m.get('model') or '')[:120], 'taille': int(m.get('size') or 0), 'vram': int(m.get('size_vram') or 0)}
            for m in (d.get('models') or [])[:20] if isinstance(m, dict)]


def ollama_installes(systeme):
    statut, d = systeme.http('GET', OLLAMA[1], '/api/tags')
    if statut != 200 or not isinstance(d, dict):
        return []
    return [{'nom': str(m.get('name') or m.get('model') or '')[:120], 'taille': int(m.get('size') or 0)}
            for m in (d.get('models') or [])[:200] if isinstance(m, dict)]


def liberer_cartes(systeme, etape, delai=90):
    """Demande à Ollama de décharger ses modèles (``keep_alive: 0``, aucun arrêt de conteneur), puis attend que la mémoire des cartes
    redescende (au plus ``delai`` secondes). Rend la mémoire libérée (octets)."""
    charges = ollama_charges(systeme)
    avant = sum(c['vram_utilisee'] for c in cartes(systeme))
    for m in charges:
        etape('Ollama décharge %s' % m['nom'])
        systeme.http('POST', OLLAMA[1], '/api/generate', {'model': m['nom'], 'keep_alive': 0})
    attendu = sum(m['vram'] for m in charges)
    fin = systeme.horloge() + delai
    while True:
        apres = sum(c['vram_utilisee'] for c in cartes(systeme))
        if not attendu or avant - apres >= attendu * 0.8 or systeme.horloge() >= fin:
            break
        systeme.attendre(2)
    etape('Mémoire des cartes libérée : %.1f Go' % (max(0, avant - apres) / 1e9))
    return max(0, avant - apres)


# ================================================================================================ opérations
def lire_prive(systeme):
    try:
        data = json.loads(systeme.chemin(ETAT_PRIVE).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_prive(systeme, prive):
    p = systeme.chemin(ETAT_PRIVE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + '.tmp')
    tmp.write_text(json.dumps(prive, ensure_ascii=False, indent=1) + '\n', encoding='utf-8')
    try:
        os.chmod(tmp, 0o600)
    except OSError:
        pass
    os.replace(tmp, p)


def _sha256(chemin):
    h = hashlib.sha256()
    with open(chemin, 'rb') as f:
        for bloc in iter(lambda: f.read(1 << 20), b''):
            h.update(bloc)
    return h.hexdigest()


def _script_garde(systeme):
    return systeme.chemin(CACHE) / 'install.sh'


def _compte_existe(systeme):
    code, _ = systeme.lancer(['getent', 'passwd', COMPTE])
    return code == 0


def _attendre_service(systeme, port, delai=180):
    u = Unsloth(systeme, port)
    fin = systeme.horloge() + delai
    while systeme.horloge() < fin:
        if u.sante():
            return True
        systeme.attendre(3)
    return u.sante()


def _env_installation(moteur, entrainement=False):
    env = {'UNSLOTH_STUDIO_HOME': str(STUDIO), 'HOME': str(HOME), 'UNSLOTH_SKIP_AUTOSTART': '1',
           'UNSLOTH_LLAMA_CPP_BACKEND': {'cuda': 'cuda', 'rocm': 'rocm', 'vulkan': 'vulkan', 'cpu': 'cpu'}[moteur]}
    if not entrainement:
        env['UNSLOTH_NO_TORCH'] = '1'
    return env


def _lancer_script(systeme, moteur, entrainement=False, torch=''):
    """Script officiel gardé (empreinte déjà contrôlée), exécuté par le compte ``unsloth`` sur l'entrée standard (aucun fichier à lui)."""
    script = _script_garde(systeme).read_bytes()
    env = _env_installation(moteur, entrainement)
    if torch:
        env['UNSLOTH_TORCH_BACKEND'] = torch
    args = ['runuser', '-u', COMPTE, '--', 'env'] + ['%s=%s' % kv for kv in sorted(env.items())] + ['sh', '-s']
    code, sortie = systeme.lancer(args, entree=script.decode('utf-8', 'replace'), delai=7200)
    return code, sortie


def _ecrire_systeme(systeme, chemin, contenu, mode=0o644):
    p = systeme.chemin(chemin)
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.is_symlink():
        raise Refus('lien_refuse')
    tmp = p.with_name('.' + p.name + '.tmp')
    tmp.write_text(contenu, encoding='utf-8')
    try:
        os.chmod(tmp, mode)
    except OSError:
        pass
    os.replace(tmp, p)


def preparer(systeme, prive, etape, annule):
    """Récapitulatif sans rien changer : script officiel téléchargé (gardé par root) et son empreinte, machine mesurée."""
    etape('Téléchargement du script officiel d’Unsloth (unsloth.ai)')
    cible = _script_garde(systeme)
    cible.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(cible.parent, 0o700)
    except OSError:
        pass
    systeme.telecharger(SCRIPT_URL, cible, HOTES_SCRIPT)
    empreinte, taille = _sha256(cible), cible.stat().st_size
    etape('Empreinte SHA-256 du script : %s' % empreinte)
    etape('Mesure de la machine (cartes, mémoire, disque, ports, bac à sable)')
    m = mesurer(systeme)
    charges = ollama_charges(systeme)
    installes = ollama_installes(systeme)
    prive = dict(prive)
    historique = list(prive.get('empreintes') or [])[-9:] + [{'le': maintenant(), 'empreinte': empreinte, 'taille': taille}]
    prive.update(empreintes=historique)
    recap = {'le': maintenant(), 'empreinte': empreinte, 'taille_script': taille, 'machine': m, 'ollama_charges': charges,
             'ollama_installes': installes, 'espace_estime': 6_000_000_000, 'duree_estimee_min': 15,
             'paquets_vulkan': m['moteur'] == 'vulkan' and not m['vulkan'], 'outils_coupes': not m['bac_a_sable']}
    prive['recapitulatif'] = recap
    return prive


def installer(systeme, prive, demande, etape, annule, mettre_a_jour=False):
    """Installation (ou mise à jour) d'Unsloth Studio, sans autre question (F1)."""
    recap = prive.get('recapitulatif') or {}
    script = _script_garde(systeme)
    if not script.is_file() or _sha256(script) != demande['empreinte'] or recap.get('empreinte') != demande['empreinte']:
        raise Refus('empreinte_differente_du_recapitulatif')
    machine = recap.get('machine') or mesurer(systeme)
    moteur = prive.get('moteur') if mettre_a_jour and prive.get('moteur') else machine['moteur']
    prive = dict(prive)

    def point(texte):
        if annule():
            raise Refus('operation_annulee')
        etape(texte)
    if not mettre_a_jour:
        point('Compte système « unsloth » et dossier %s' % STUDIO)
        if not _compte_existe(systeme):
            code, _ = systeme.lancer(['useradd', '--system', '--create-home', '--home-dir', str(HOME), '--shell', '/usr/sbin/nologin', COMPTE])
            if code != 0:
                raise Refus('compte_non_cree')
        if machine.get('cartes'):
            point('Accès aux cartes : groupes « render » et « video »')
            systeme.lancer(['usermod', '-aG', 'render,video', COMPTE])
        if moteur == 'vulkan' and not machine.get('vulkan'):
            point('Installation de Vulkan (mesa-vulkan-drivers, libvulkan1)')
            code, _ = systeme.lancer(['apt-get', 'install', '-y', '--no-install-recommends', 'mesa-vulkan-drivers', 'libvulkan1'],
                                     env={'DEBIAN_FRONTEND': 'noninteractive'}, delai=1800)
            if code != 0:
                raise Refus('vulkan_non_installe')
    point('Installation officielle d’Unsloth Studio (moteur de calcul : %s, sans PyTorch)' % moteur)
    code, _ = _lancer_script(systeme, moteur)
    if code != 0 or not systeme.chemin(COMMANDE).exists():
        raise Refus('installation_unsloth_echouee')
    port = prive.get('port') if mettre_a_jour and prive.get('port') else machine.get('port')
    if not mettre_a_jour:
        point('Choix du port : premier libre à partir de %d' % PORT_DEBUT)
        port = port_libre(ports_occupes(systeme))
    outils_coupes = not bac_a_sable(systeme)
    point('Service systemd sur 127.0.0.1:%d%s' % (port, ' (outils coupés : bac à sable inactif)' if outils_coupes else ''))
    _ecrire_systeme(systeme, UNITE, contenu_unite(port, outils_coupes, moteur))
    systeme.lancer(['systemctl', 'daemon-reload'])
    systeme.lancer(['systemctl', 'enable', NOM_UNITE])
    systeme.lancer(['systemctl', 'restart', NOM_UNITE])
    point('Démarrage d’Unsloth Studio')
    if not _attendre_service(systeme, port):
        raise Refus('unsloth_ne_repond_pas')
    prive.update(installe=True, moteur=moteur, port=port, outils_coupes=outils_coupes, installe_le=maintenant(),
                 empreinte_installee=demande['empreinte'], gfx=sorted({c['gfx'] for c in machine.get('cartes') or () if c.get('gfx')}))
    if not mettre_a_jour:
        prive.update(acces(systeme, prive, port, etape))
    return prive


def acces(systeme, prive, port, etape):
    """Mot de passe initial remplacé et clé créée ; tous deux remis à l'interface (coffre). Repli guidé si Unsloth ne le permet pas."""
    u = Unsloth(systeme, port)
    out = {'mot_de_passe': 'a_changer', 'cle': 'a_creer'}
    bootstrap = systeme.chemin(STUDIO / 'auth' / '.bootstrap_password')
    ancien = ''
    try:
        if bootstrap.is_file() and not bootstrap.is_symlink() and bootstrap.stat().st_size < 4096:
            ancien = bootstrap.read_text(encoding='utf-8').strip()
    except OSError:
        ancien = ''
    nouveau = secrets.token_urlsafe(24)
    etape('Mot de passe initial d’Unsloth remplacé par un mot de passe aléatoire')
    if ancien and u.changer_mot_de_passe(ancien, nouveau):
        out['mot_de_passe'] = 'remplace'
        out['_remise_mot_de_passe'] = nouveau
        courant = nouveau
    else:
        out['_remise_mot_de_passe'] = ancien     # repli : l'interface le range au coffre et propose « Ouvrir Unsloth »
        courant = ancien
    etape('Clé d’accès d’AxiorHub créée')
    cle = u.creer_cle(courant) if courant else None
    if cle:
        out['cle'] = 'creee'
        out['_remise_cle'] = cle
    return out


def regler(systeme, prive, demande, etape, annule, cle=''):
    """Modèle téléchargé au besoin (révision figée, sha256), puis chargé avec les réglages calculés ; part sur les cartes mesurée."""
    if not prive.get('installe'):
        raise Refus('unsloth_non_installe')
    cle_modele = demande['modele']
    m = CATALOGUE[cle_modele]
    reglages = {'modele': cle_modele, 'contexte': demande.get('contexte', 32768), 'cache': demande.get('cache', 'q8_0'),
                'creneaux': demande.get('creneaux', 1), 'vision': demande.get('vision', False), 'reflexion': demande.get('reflexion', False),
                'options': list(m.get('options') or ())}
    dossier = MODELES / cle_modele
    fichiers = list(m['fichiers']) + ([m['vision']] if reglages['vision'] and m.get('vision') else [])
    manquants = [f for f in fichiers if not systeme.chemin(dossier / f[0].rsplit('/', 1)[-1]).is_file()]
    if manquants and not demande.get('telecharger'):
        raise Refus('modele_a_telecharger')
    for nom, taille, sha in manquants:
        if annule():
            raise Refus('operation_annulee')
        court = nom.rsplit('/', 1)[-1]
        etape('Téléchargement de %s (%.1f Go, Hugging Face · %s)' % (court, taille / 1e9, m['depot']))
        systeme.telecharger(URL_HF % (m['depot'], m['revision'], nom), systeme.chemin(dossier / court), HOTES_HF, taille, sha)
    systeme.lancer(['chown', '-R', '%s:%s' % (COMPTE, COMPTE), str(systeme.chemin(MODELES))])
    chemins = [dossier / f[0].rsplit('/', 1)[-1] for f in m['fichiers']]
    if reglages['vision'] and m.get('vision'):
        reglages['mmproj'] = str(dossier / m['vision'][0])
    _ecrire_systeme(systeme, STUDIO / 'axiorhub-chargement.json', json.dumps(dict(reglages, fichiers=[str(c) for c in chemins]), indent=1))
    prive = dict(prive, modele=cle_modele, reglages=reglages)
    return charger_et_mesurer(systeme, prive, etape, annule, cle, liberer=False)


def charger_et_mesurer(systeme, prive, etape, annule, cle='', liberer=False):
    """(Libère les cartes,) charge le modèle d'Unsloth avec ses réglages, puis lit la part réellement sur les cartes dans le journal."""
    if not prive.get('installe'):
        raise Refus('unsloth_non_installe')
    if not prive.get('modele'):
        raise Refus('aucun_modele_regle')
    prive = dict(prive)
    if liberer:
        etape('Libération des cartes : Ollama décharge ses modèles (le conteneur reste en marche)')
        liberer_cartes(systeme, etape)
    if annule():
        raise Refus('operation_annulee')
    debut = int(systeme.horloge())
    m = CATALOGUE[prive['modele']]
    reglages = prive.get('reglages') or {}
    chemins = [MODELES / prive['modele'] / f[0].rsplit('/', 1)[-1] for f in m['fichiers']]
    u = Unsloth(systeme, prive['port'])
    etape('Chargement de %s (contexte %d, cache %s, %d créneau(x))' % (m['nom'], reglages.get('contexte', 32768), reglages.get('cache', 'q8_0'),
                                                                     reglages.get('creneaux', 1)))
    charge = False
    if cle:
        u.decharger(cle)
        charge = u.charger(cle, chemins, dict(reglages, options=list(m.get('options') or ())))
    if not charge:          # repli : redémarrage du service, qui relit ``axiorhub-chargement.json`` (à vérifier) ; sinon geste guidé
        systeme.lancer(['systemctl', 'restart', NOM_UNITE])
        _attendre_service(systeme, prive['port'], 120)
    prive['chargement_api'] = bool(charge)
    etape('Lecture du journal du moteur (part du modèle sur les cartes)')
    code, texte = systeme.lancer(['journalctl', '-u', NOM_UNITE, '--since', '@%d' % debut, '-o', 'cat', '--no-pager', '-n', '4000'], delai=60)
    lignes = lignes_chargement(texte if code == 0 else '')
    mesure = analyser_journal(lignes, m['cpu_prevu'])
    prive['chargement'] = dict(mesure or {'part': None}, le=maintenant(), lignes=lignes[-12:], modele=prive['modele'], libere=bool(liberer))
    if mesure:
        etape('%d %% du modèle sur les cartes%s' % (round(mesure['part'] * 100), ' — avertissement : une partie est restée en mémoire ordinaire'
                                                     if mesure['avertir'] else ''))
    else:
        etape('Aucun chargement lu dans le journal : chargez le modèle dans Unsloth, puis « Recharger sur les cartes »')
    return prive


def desinstaller(systeme, prive, demande, etape, annule):
    """Service arrêté et retiré, programme retiré ; modèles gardés sauf case cochée (accord explicite de l'administrateur)."""
    etape('Arrêt et retrait du service Unsloth Studio')
    systeme.lancer(['systemctl', 'disable', '--now', NOM_UNITE])
    for p in (systeme.chemin(UNITE), systeme.chemin(UNITE_D / 'rocm.conf')):
        if p.is_file() and not p.is_symlink():
            p.unlink()
    systeme.lancer(['systemctl', 'daemon-reload'])
    etape('Retrait du programme (%s)' % STUDIO)
    _retirer(systeme, STUDIO)
    if demande.get('supprimer_modeles'):
        etape('Retrait des modèles téléchargés (case cochée par l’administrateur)')
        _retirer(systeme, MODELES)
    garde = {k: prive[k] for k in ('empreintes', 'versions_entrainees') if k in prive}
    return dict(garde, installe=False, desinstalle_le=maintenant())


def _retirer(systeme, chemin):
    p = systeme.chemin(chemin)
    racine = systeme.chemin(HOME)
    if p.is_symlink() or not str(p.resolve()).startswith(str(racine.resolve())):
        raise Refus('suppression_refusee')
    if p.is_dir():
        shutil.rmtree(p)


def etat_service(systeme):
    code, sortie = systeme.lancer(['systemctl', 'is-active', NOM_UNITE])
    return 'actif' if sortie.strip() == 'active' else ('absent' if not systeme.chemin(UNITE).is_file() else 'arrete')


def traiter(systeme, demande, prive, etape, annule, cle_lue=''):
    """Exécute une demande validée ; rend le nouvel état privé. ``Refus`` : arrêt propre, l'état dit ce qui a été fait."""
    action = demande['action']
    if action == 'preparer':
        return preparer(systeme, prive, etape, annule)
    if action in ('installer', 'mettre_a_jour'):
        if action == 'mettre_a_jour' and not prive.get('installe'):
            raise Refus('unsloth_non_installe')
        return installer(systeme, prive, demande, etape, annule, mettre_a_jour=action == 'mettre_a_jour')
    if action == 'regler':
        return regler(systeme, prive, demande, etape, annule, cle_lue)
    if action == 'recharger':
        return charger_et_mesurer(systeme, prive, etape, annule, cle_lue, liberer=bool(demande.get('liberer')))
    if action in ('demarrer', 'arreter'):
        if not prive.get('installe'):
            raise Refus('unsloth_non_installe')
        etape('Unsloth Studio : %s' % ('démarrage' if action == 'demarrer' else 'arrêt'))
        systeme.lancer(['systemctl', 'start' if action == 'demarrer' else 'stop', NOM_UNITE])
        if action == 'demarrer' and not _attendre_service(systeme, prive['port'], 120):
            raise Refus('unsloth_ne_repond_pas')
        return dict(prive)
    if action == 'desinstaller':
        if not prive.get('installe'):
            raise Refus('unsloth_non_installe')
        return desinstaller(systeme, prive, demande, etape, annule)
    return entrainement().traiter(_moi(), systeme, demande, prive, etape, annule, cle_lue)


def _moi():
    """Ce module tel qu'il est à l'appel (réglages éventuellement ajustés par les essais), pour le module d'entraînement voisin."""
    import types
    return types.SimpleNamespace(**globals())


def entrainement():
    """Module voisin ``configure-moteur-serveur-entrainement.py`` (F6), même dossier, mêmes droits (``droits_du_code``)."""
    import importlib.util
    chemin = Path(__file__).with_name('configure-moteur-serveur-entrainement.py')
    if not chemin.is_file():
        raise Refus('entrainement_indisponible')
    spec = importlib.util.spec_from_file_location('entrainement_root56119', str(chemin))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def etat_public(systeme, prive, derniere):
    """Ce que l'interface lit (``etat.json``) : aucun secret (les remises ont leurs propres fichiers)."""
    recap = prive.get('recapitulatif') or {}
    pub = {k: prive.get(k) for k in ('installe', 'moteur', 'port', 'outils_coupes', 'modele', 'reglages', 'chargement', 'mot_de_passe', 'cle',
                                     'installe_le', 'empreinte_installee', 'gfx', 'chargement_api', 'entrainement', 'versions_entrainees',
                                     'modele_adopte')}
    pub['recapitulatif'] = {k: recap.get(k) for k in ('le', 'empreinte', 'taille_script', 'machine', 'ollama_charges', 'ollama_installes',
                                                      'espace_estime', 'duree_estimee_min', 'paquets_vulkan', 'outils_coupes')} if recap else {}
    pub['empreintes'] = list(prive.get('empreintes') or [])[-10:]
    pub['modeles_presents'] = [k for k, m in CATALOGUE.items()
                               if all(systeme.chemin(MODELES / k / n.rsplit('/', 1)[-1]).is_file() for n, _t, _s in m['fichiers'])]
    pub['service'] = etat_service(systeme) if prive.get('installe') else 'absent'
    pub['maj'] = maintenant()
    pub['derniere_action'] = derniere
    return pub


def lire_secret_sans_lien(chemin, racine):
    """Clé d'Unsloth lue au coffre d'AxiorHub sans suivre de lien (même règle qu'``openwebui-root.lire_secret_sans_lien``) ; '' sinon."""
    racine, chemin = Path(racine), Path(chemin)
    try:
        parties = chemin.relative_to(racine).parts
    except ValueError:
        return ''
    if os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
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
        return valeur if re.fullmatch(r'sk-unsloth-[A-Za-z0-9_-]{8,200}', valeur) else ''
    except Exception:   # noqa: BLE001
        return ''
    finally:
        for f in reversed(fds):
            os.close(f)


def cle_du_coffre(dossier, etat_service_dir=Path('/var/lib/axiorhub-mail-agent')):
    """Chemin de la clé rangée par l'interface (``cle-coffre.json`` : chemin seul, aucun secret), lue sans suivre de lien."""
    try:
        ref = json.loads((Path(dossier) / 'cle-coffre.json').read_text(encoding='utf-8'))
        return lire_secret_sans_lien(str(ref.get('chemin') or ''), etat_service_dir)
    except (OSError, ValueError, AttributeError):
        return ''


def droits_du_code(base=None, lstat=os.lstat, exiger_root=None, limite=20):
    """Tout ce que root importe (module d'entraînement voisin) doit être à root et non modifiable par le groupe ni les autres."""
    exiger_root = hasattr(os, 'geteuid') if exiger_root is None else exiger_root
    if not exiger_root:
        return []
    problemes = []
    for p in [Path(__file__).resolve(), Path(__file__).resolve().with_name('configure-moteur-serveur-entrainement.py')]:
        try:
            st = lstat(str(p))
        except OSError:
            continue
        if st.st_uid != 0 or st.st_mode & 0o022:
            problemes.append(str(p))
    return problemes[:limite]


def appliquer_demande(dossier=None, systeme=None, uid_service=None, gid_service=None, verrou_chemin=None, cle_lue=None):
    """Lancé par ``axiorhub-moteur-demande.service`` ; rend le rapport de la dernière action (écrit aussi dans ``etat.json``)."""
    dossier = Path(dossier or DOSSIER)
    vrai_systeme = systeme is None          # essais : système simulé, le contrôle des droits du code installé ne s'applique pas
    systeme = systeme or Systeme()
    if uid_service is None and gid_service is None and hasattr(os, 'geteuid'):
        uid_service, gid_service = _ids_service()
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
        cle = cle_lue if cle_lue is not None else cle_du_coffre(dossier)
        with verrou(verrou_chemin):
            neuf = traiter(systeme, demande, prive, etape, lambda: annulation_demandee(dossier), cle)
        for nature in ('mot_de_passe', 'cle'):
            valeur = neuf.pop('_remise_' + nature, None)
            if valeur:
                remettre(dossier, nature, valeur, uid_service)
        prive = neuf
        ecrire_prive(systeme, prive)
        rapport.update(etat='reussie', fin=maintenant())
    except Refus as ex:
        if isinstance(getattr(ex, 'prive', None), dict):
            prive = ex.prive
            ecrire_prive(systeme, prive)
        rapport.update(etat='annulee' if str(ex) == 'operation_annulee' else ('refusee' if str(ex) in (
            'action_inconnue', 'valeur_invalide', 'parametre_manquant', 'demande_refusee', 'empreinte_differente_du_recapitulatif',
            'autre_operation_en_cours') else 'echec'), motif=str(ex), fin=maintenant())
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


JEUX_ENTRAINEMENT = Path('/var/lib/axiorhub-mail-agent/entrainement56119/jeux')   # jeux validés dans AxiorHub (F6), relus sans suivre de lien
LANCEURS = Path('/usr/local/lib/axiorhub-mail-agent')
UNITES_DEMANDE = ('axiorhub-moteur-demande.path', 'axiorhub-moteur-demande.service')
FICHIERS_LANCEUR = ('configure-moteur-serveur.py', 'configure-moteur-serveur-entrainement.py')


def installer_pilotage(source=None, lanceurs=None, systemd=None, dossier=None, executer=None, activer=True, sortie=print):
    """Pilotage depuis les Paramètres installé sans commande à taper (appelé par la mise à jour d'AxiorHub, en root) : lanceurs copiés hors
    du dossier du code (root, 0755), unités de la demande (0644), dossier des demandes ``root:<groupe du service>`` 1770, ``.path`` activé.
    Relancer remet à jour sans doublon. Rend ``{ecrits, active}`` ou ``False`` (pas de systemd)."""
    source = Path(source or Path(__file__).resolve().parent)
    lanceurs, systemd, dossier = Path(lanceurs or LANCEURS), Path(systemd or '/etc/systemd/system'), Path(dossier or DOSSIER)
    executer = executer or (lambda args: subprocess.run(args, check=False, capture_output=True, timeout=60))
    if not systemd.is_dir():
        sortie('systemd absent : pilotage du moteur local depuis les Paramètres non installé.')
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
    sortie('Pilotage du moteur local (Unsloth Studio) depuis les Paramètres d’AxiorHub installé.')
    return {'ecrits': ecrits, 'active': bool(activer)}


def main(argv=None):
    p = argparse.ArgumentParser(description='Actions root sur Unsloth Studio, demandées depuis AxiorHub (liste fermée).')
    p.add_argument('--appliquer-demande', action='store_true')
    p.add_argument('--installer-pilotage', action='store_true', help='unités et dossier des demandes (fait par la mise à jour d’AxiorHub)')
    a = p.parse_args(argv)
    os.umask(0o027)
    if not (a.appliquer_demande or a.installer_pilotage):
        p.print_help()
        return 2
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        sys.exit('Lancé par systemd en root (axiorhub-moteur-demande.service).')
    if a.installer_pilotage:
        return 0 if installer_pilotage() else 1
    r = appliquer_demande()
    return 0 if r.get('etat') in ('reussie', 'aucune_demande') else 1


if __name__ == '__main__':
    sys.exit(main())

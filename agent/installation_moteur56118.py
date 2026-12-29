"""5.6.118 (lot E, point E2, volet 2) : « Installer et configurer » le moteur local sur le poste (décisions 3, 6 et 11 de l'avocat).

Décision 11 : sur les postes Windows et macOS, AxiorHub installe et pilote ``llama-server`` (llama.cpp officiel, licence MIT) avec les
modèles GGUF d'Unsloth. Décision 3 : installation automatique après le clic « Installer » de l'administrateur et un récapitulatif (ce qui sera
téléchargé, taille, espace disque disponible, durée estimée) ; source officielle seulement, empreinte contrôlée, environnement propre à
AxiorHub (aucune modification du système), journal, progression, annulation et « Désinstaller » ; aucun fichier supprimé sans le clic
explicite de l'administrateur.

**Catalogue figé et vérifié le 2026-12-06** (aucune donnée devinée ; lue dans les sources officielles avec les outils web, aucune donnée du
cabinet envoyée) :
- llama.cpp : publication ``b13023`` (2026-12-05, commit ``7258196b``) de ``ggml-org/llama.cpp`` ; nom, taille et sha256 de chaque archive
  relevés dans l'API GitHub des publications (champ ``digest`` des fichiers joints). La prise en charge de Qwen4 date de ``b12969``
  (2026-12-03, « model: qwen4 (#33626) ») : ``b13023`` la contient. Windows x64 (processeur), macOS Apple Silicon (Metal), macOS Intel,
  Linux x64 (pour l'essai). Windows sur ARM et les variantes CUDA, Vulkan ou ROCm ne sont pas proposées.
- Modèles : dépôts ``unsloth/Qwen3.5-9B-GGUF`` (révision ``3885219b``) et ``unsloth/Qwen4-35B-A3B-GGUF`` (révision ``85a51187``) ; taille et
  sha256 (``lfs.oid``) relevés dans l'API Hugging Face ``tree/<révision>``. Qwen3.5-9B : ``Q4_K_M`` (un fichier). Qwen4-35B-A3B : le dépôt
  ne publie pas de ``Q4_K_M`` simple ; la quantification 4 bits retenue est ``UD-Q4_K_M``, en DEUX fichiers : le modèle
  (``-00001-of-00002``) et la table « engram » (``-00002-of-00002``, table n-grammes par couche IQ4_NL de 11,52 Go, d'après le
  ``engram/README.md`` du dépôt) ; sans la table, llama-server ne démarre pas. Option « lecture des images » : projecteur ``mmproj-F16.gguf``
  du même dépôt et de la même révision (cochée par défaut : les deux modèles proposés lisent les images).
- Index de recherche (option « Index de recherche sur ce moteur », décision du 2026-12-06) : dépôt officiel ``Qwen/Qwen3-Embedding-0.6B-GGUF``
  (révision ``370f27d7``, Apache-2.0 ; même famille que le modèle d'embeddings d'Ollama), fichier ``Qwen3-Embedding-0.6B-Q8_0.gguf``, taille
  et sha256 (``lfs.oid``) relevés dans l'API Hugging Face ``tree/<révision>`` ; servi par une SECONDE instance de llama-server
  (``--embeddings --pooling last``, consigne du dépôt) sur ``127.0.0.1:8889`` (``pilote_moteur56118``). Le dépôt d'Unsloth n'en publie pas.

**Déroulement** (travail de fond ``moteur_local56118``, jamais pendant l'affichage d'une page) :
1. contrôles : administrateur, version poste (sur le serveur Ubuntu, AxiorHub tourne en conteneur et n'installe rien sur l'hôte : marche à
   suivre dans ``DOCKER-INSTALLATION.md``), plateforme livrée, mode local strict (GitHub et Hugging Face admis au registre des prestataires,
   même règle que le registre d'Ollama), espace disque, un seul travail à la fois ;
2. téléchargements présentés à la passerelle des sorties (``passerelle5689.presenter``), redirections limitées aux hôtes de la source,
   **reprenables** (fichier ``.part`` gardé après une coupure ou une annulation, reprise par ``Range``), **annulables** (contrôle à chaque
   bloc), taille et **sha256** contrôlés avant de garder le fichier ; un fichier dont l'empreinte diffère n'est jamais gardé ;
3. extraction sûre de l'archive dans ``<dossier d'état>/moteur56118/llama/<publication>`` : aucun chemin absolu ni sortant, aucun lien créé
   (un lien de l'archive vers un fichier voisin de la même archive est remplacé par une copie de ce fichier ; tout autre lien est refusé),
   aucun fichier spécial, taille et nombre de fichiers plafonnés ;
4. clé ``--api-key`` générée, rangée au coffre par ``moteur56118.noter_installation`` (jamais en clair dans la configuration, la base ou les
   journaux) ; profil du modèle avec l'empreinte du GGUF ; lancement de llama-server (``pilote_moteur56118``) sur ``127.0.0.1:8888`` ;
   essai court avec une question fictive (``moteur56118.essai``), lancé d'office : l'écran des capacités ne reste pas « à vérifier » ; un
   échec de l'essai ne fait pas échouer l'installation, il est dit (journal et message de fin).

Dossier propre à AxiorHub : ``<dossier d'état>/moteur56118`` (``llama/``, ``modeles/``, ``telechargements/``, ``journal/``) ; rien n'est
écrit ailleurs, aucun réglage du système n'est modifié. Le dossier est exclu des sauvegardes d'AxiorHub (``sauvegarde5688``) : ce sont des
programmes et des modèles publics, retéléchargeables.
"""
from datetime import datetime, timezone
from html import escape as e
import hashlib
import json
import os
from pathlib import Path
import platform as _platform
import re
import secrets
import shutil
import sys
import tarfile
import time
import zipfile

from .common import Stop

JOB = 'moteur_local56118'
CLE_TRAVAIL = 'moteur56118:installation'
LLAMA = {'tag': 'b13023', 'commit': '7258196bf3df9cd7d78e8a00111f5412cf8c55da', 'publie_le': '2026-12-05', 'licence': 'MIT',
         'depot': 'ggml-org/llama.cpp', 'qwen4_depuis': 'b12969'}
URL_LLAMA = 'https://github.com/ggml-org/llama.cpp/releases/download/%s/%s'
URL_HF = 'https://huggingface.co/%s/resolve/%s/%s'
HOTES_GITHUB = ('github.com', '.githubusercontent.com')       # publications : github.com puis le réseau de diffusion de GitHub
HOTES_HF = ('huggingface.co', '.huggingface.co', '.hf.co')     # gros fichiers servis par le réseau de diffusion de Hugging Face
PRESTATAIRES = ('github.com', 'huggingface.co')                # à admettre au registre des prestataires en mode local strict
# Archives de la publication b13023 : nom, taille (octets) et sha256 du champ ``digest`` de l'API GitHub (relevés le 2026-12-06).
ARCHIVES = {
    'windows-x64': {'archive': 'llama-b13023-bin-win-cpu-x64.zip', 'taille': 25622384,
                    'sha256': 'f82fe1590fae667387a3700be3f91430d489ef65ae8855db50af7112c7e903dd', 'libelle': 'Windows x64 (processeur)'},
    'macos-arm64': {'archive': 'llama-b13023-bin-macos-arm64.tar.gz', 'taille': 17087465,
                    'sha256': 'aa01858e84cb7fd320f0f99283acdccc39e715d3b49c3fc3c93649bfb1ed76a4', 'libelle': 'macOS Apple Silicon (Metal)'},
    'macos-x64': {'archive': 'llama-b13023-bin-macos-x64.tar.gz', 'taille': 12799435,
                  'sha256': 'ce8e82f1ebbbc77b4759a9831294ec351f5986233cc302481d41c06ff29f27b4', 'libelle': 'macOS Intel'},
    'linux-x64': {'archive': 'llama-b13023-bin-ubuntu-x64.tar.gz', 'taille': 23802273,
                  'sha256': 'f5bdd1bd1d7eec4619564063e03dbfb6ed454bc504bd6f93d1ba49d69504c648', 'libelle': 'Linux x64 (essai)'},
    # 5.6.127 (décision D1 de l'avocat, 19 décembre 2026) : la carte graphique est utilisée. AMD et Intel : Vulkan (une archive). NVIDIA :
    # CUDA 12.4 (pilote NVIDIA récent ; deux archives : le moteur et les bibliothèques CUDA, extraites ensemble). Noms, tailles et sha256
    # relevés le 2026-12-19 dans l'API GitHub de la publication b13023 (champ ``digest``).
    'windows-x64-vulkan': {'archive': 'llama-b13023-bin-win-vulkan-x64.zip', 'taille': 38669462, 'suffixe': 'vulkan',
                           'sha256': '9218ccb629623c4ce29e6ec4f0c41a49996c3d991d5342d42896de65f71fa21e',
                           'libelle': 'Windows x64 (carte graphique AMD ou Intel : Vulkan)'},
    'windows-x64-cuda': {'archive': 'llama-b13023-bin-win-cuda-12.4-x64.zip', 'taille': 375825095, 'suffixe': 'cuda',
                         'sha256': '78a501b5dd5603aaa9228e50e91d18124e1ddd4f66525d9f7743e22cba670296',
                         'libelle': 'Windows x64 (carte graphique NVIDIA : CUDA 12.4)',
                         'complement': {'archive': 'cudart-llama-bin-win-cuda-12.4-x64.zip', 'taille': 391443627,
                                        'sha256': '8c79a9b226de4b3cacfd1f83d24f962d0773be79f1e7b75c6af4ded7e32ae1d6'}},
    'linux-x64-vulkan': {'archive': 'llama-b13023-bin-ubuntu-vulkan-x64.tar.gz', 'taille': 36582686, 'suffixe': 'vulkan',
                         'sha256': 'b798b2289dd9c1e9647a8749f37e5f92f224916fd1d82fa24160bcd0936e35f9',
                         'libelle': 'Linux x64 (carte graphique : Vulkan)'},
}
VRAM_MIN_GO = 4      # en dessous (puce graphique intégrée) : moteur sur le processeur
# Modèles GGUF : dépôt, révision (commit), fichiers (chemin dans le dépôt, taille, sha256 ``lfs.oid``, rôle) relevés le 2026-12-06.
GGUF = {
    'qwen3.5-9b': {'nom': 'Qwen3.5-9B', 'depot': 'unsloth/Qwen3.5-9B-GGUF', 'revision': '3885219b6810b007914f3a7950a8d1b469d598a5',
                   'alias': 'Qwen3.5-9B-Q4_K_M', 'quantification': 'Q4_K_M', 'contexte': 16384, 'options': (),
                   'fichiers': (('Qwen3.5-9B-Q4_K_M.gguf', 5680522464, '03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8', 'modèle'),),
                   'vision': ('mmproj-F16.gguf', 918166080, 'f70dc3509053962b0d0d3ee8a7eacebf5d60aa560cad78254ae8698516ae029f')},
    'qwen4-35b-a3b': {'nom': 'Qwen4-35B-A3B', 'depot': 'unsloth/Qwen4-35B-A3B-GGUF', 'revision': '85a51187d937d87d799be9a10fa30732ee31432c',
                      'alias': 'Qwen4-35B-A3B-UD-Q4_K_M', 'quantification': 'UD-Q4_K_M', 'contexte': 16384,
                      # table engram gardée en mémoire vive (consigne du README du dépôt : « -ot per_layer_token_embd=CPU »)
                      'options': ('-ot', 'per_layer_token_embd=CPU'),
                      'fichiers': (('UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf', 23664328800,
                                    'e726deb276e49404c7f4c9f9b095755f658504fc7a2debd81c23f50be45f7d76', 'modèle'),
                                   ('UD-Q4_K_M/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf', 11520258240,
                                    '419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4', 'table engram (IQ4_NL)')),
                      'vision': ('mmproj-F16.gguf', 899283200, '3805de49141d2695d7d399ec67766b9f9d9b5f7b00050c1f3e78b3793be77ac6')},
    # 5.6.127 (décision D2 de l'avocat, 19 décembre 2026) : modèle par défaut du poste standard (carte de 8 Go, 32 Go de mémoire vive).
    # Révision, taille et sha256 (``lfs.oid``) relevés le 2026-12-19 dans l'API Hugging Face ``tree/<révision>`` ; fichier téléchargé
    # et empreinte vérifiée le même jour. Gemma 4 lu par llama.cpp depuis avril 2026 (b13023 le contient). Options mesurées au cabinet :
    # experts sur le processeur (``--n-cpu-moe 22`` : moins de 8 Go de carte), réflexion coupée (sinon sortie JSON incomplète).
    'gemma4-26b-a4b': {'nom': 'Gemma 4 26B A4B', 'depot': 'unsloth/gemma-4-26B-A4B-it-GGUF', 'revision': 'c099eb48e663fd284577b04978a94ffccb261841',
                       'alias': 'gemma-4-26B-A4B-it-UD-Q4_K_XL', 'quantification': 'UD-Q4_K_XL', 'contexte': 16384,
                       'options': ('-ngl', '99', '--n-cpu-moe', '22', '-fa', 'on', '--jinja', '--chat-template-kwargs', '{"enable_thinking":false}'),
                       'fichiers': (('gemma-4-26B-A4B-it-UD-Q4_K_XL.gguf', 17010980576,
                                     'ef728c8e0c337fd1067b947af006e38a9ef2419e56feced4fd29b4bf0636e30c', 'modèle'),),
                       'vision': ('mmproj-F16.gguf', 1193058784, '418a6d8723067cd712235facbbc5cba6c8fbbd413fc1292d2aace5a027d5a42f')},
    # 5.6.127 (demande de l'avocat du 19 décembre 2026) : modèle des postes SANS carte graphique (gemma4:e2b). Révision, taille et sha256
    # relevés le 2026-12-19 dans l'API Hugging Face, fichier téléchargé et empreinte vérifiée ; mesuré au cabinet sur le processeur seul.
    'gemma4-e2b': {'nom': 'Gemma 4 E2B', 'depot': 'unsloth/gemma-4-E2B-it-GGUF', 'revision': '0314792d7f1f7e229411f620751375812bb9faf2',
                   'alias': 'gemma-4-E2B-it-UD-Q4_K_XL', 'quantification': 'UD-Q4_K_XL', 'contexte': 16384,
                   'options': ('--jinja', '--chat-template-kwargs', '{"enable_thinking":false}'),
                   'fichiers': (('gemma-4-E2B-it-UD-Q4_K_XL.gguf', 3184496736,
                                 'b52f438017efaec5debf1c0d8be690571e212a07c312f1102bbce927258cfc32', 'modèle'),),
                   'vision': ('mmproj-F16.gguf', 985654080, '140be8d7849741f88c50757d529b84373ee8e27052cc2236855b537f4a8215fa')},
    # 5.6.134 : relevé le 2026-12-28 ; fichier téléchargé, empreinte vérifiée, essayé sur une carte de 16 Go avec cette fenêtre.
    'muse-glimmer-1.5-30b': {'nom': 'Muse Glimmer 1.5 30B', 'depot': 'unsloth/Muse-Glimmer-1.5-30B-GGUF', 'revision': '3fd47b689ebdc2e160b537717cae869a85e1811a',
                             'alias': 'Muse-Glimmer-1.5-30B-UD-Q4_K_XL', 'quantification': 'UD-Q4_K_XL', 'contexte': 56320, 'options': ('-ngl', '99', '-fa', 'on', '--jinja'),
                             'fichiers': (('Muse-Glimmer-1.5-30B-UD-Q4_K_XL.gguf', 15686273120,
                                           '638bff03d01a73b9a6efb869f8044e629f42664e947d1fc41956cdc192d584fa', 'modèle'),),
                             'vision': ('mmproj-Muse-Glimmer-1.5-30B-Q8_0.gguf', 2055298080, 'c4710bf65bd1434e801932207a8912944b0b00153c748949fd76b266f7e5eb48')},
}
# Index de recherche : modèle d'embeddings officiel de Qwen (Unsloth n'en publie pas), relevé le 2026-12-06 dans l'API Hugging Face
# ``https://huggingface.co/api/models/Qwen/Qwen3-Embedding-0.6B-GGUF/tree/<révision>`` (taille et ``lfs.oid``). Dimension 1024.
GGUF_EMBEDDINGS = {'nom': 'Qwen3-Embedding-0.6B', 'depot': 'Qwen/Qwen3-Embedding-0.6B-GGUF', 'revision': '370f27d7550e0def9b39c1f16d3fbaa13aa67728',
                   'alias': 'Qwen3-Embedding-0.6B-Q8_0', 'quantification': 'Q8_0', 'licence': 'Apache-2.0', 'contexte': 8192, 'pooling': 'last',
                   'fichier': ('Qwen3-Embedding-0.6B-Q8_0.gguf', 639150592, '06507c7b42688469c4e7298b0a1e16deff06caf291cf0a5b278c308249c3e439')}
DEBITS = ((12.5e6, '100 Mbit/s'), (2.5e6, '20 Mbit/s'))       # durée estimée à deux débits (aucune mesure de la connexion)
MARGE = 1_000_000_000
EXTRACTION_FACTEUR = 4                                          # place de l'archive décompressée (estimation prudente)
PLAFOND_EXTRACTION = 3_000_000_000      # 5.6.127 : archives CUDA de NVIDIA (moteur + bibliothèques) plus lourdes
MAX_MEMBRES = 5000
BLOC = 1 << 20
BINAIRES = ('llama-server', 'llama-server.exe')
ARRETS = ('operation_annulee',)
MESSAGES = {
    'role_insuffisant': 'Seul l’administrateur installe le moteur local.',
    'moteur_installation_serveur': 'Sur le serveur Ubuntu, AxiorHub tourne en conteneur et n’installe rien sur la machine : suivez la marche à suivre ci-dessous, puis réglez l’adresse et la clé.',
    'moteur_plateforme_non_prise_en_charge': 'Système non pris en charge par l’installation automatique (Windows x64, macOS Apple Silicon ou Intel, Linux x64).',
    'telechargement_moteur_local_strict': 'Mode local strict : admettez github.com (publications de llama.cpp) et huggingface.co (modèles) au registre des prestataires (Paramètres › Confidentialité), ou réglez un moteur déjà installé.',
    'moteur_espace_insuffisant': 'Espace disque insuffisant pour cette installation : libérez de la place ou choisissez un modèle plus petit.',
    'moteur_modele_inconnu': 'Modèle inconnu.',
    'moteur_modele_non_propose': 'Ce modèle ne tient pas dans la mémoire de cette machine : il n’est pas proposé.',
    'moteur_installation_en_cours': 'Une installation du moteur local est déjà en cours.',
    'moteur_recapitulatif_requis': 'Lisez le récapitulatif puis cliquez sur « Installer ».',
    'moteur_aucune_installation': 'Aucune installation en cours.',
    'moteur_confirmation_requise': 'Confirmez la désinstallation.',
    'moteur_non_installe': 'Le moteur local n’est pas installé sur ce poste.',
    'moteur_port_occupe': 'Le port 8888 est déjà occupé par un autre programme : fermez-le, puis cliquez sur « Démarrer le moteur ».',
    'moteur_operation_en_cours': 'Une autre opération sur le moteur local est en cours : réessayez dans un instant.',
    'moteur_arrete_au_demarrage': 'llama-server s’est arrêté pendant son démarrage : voir le journal.',
    'moteur_demarrage_trop_long': 'llama-server ne répond toujours pas : voir le journal.',
    'moteur_binaire_absent': 'Programme llama-server introuvable : relancez l’installation.',
    'moteur_modele_absent': 'Fichier du modèle introuvable : relancez l’installation.',
    'moteur_cle_absente': 'Clé du moteur local absente du coffre : relancez l’installation.',
    'empreinte_moteur_differente': 'Empreinte différente de celle publiée : le fichier n’a pas été gardé.',
    'taille_moteur_differente': 'Taille différente de celle publiée : le fichier n’a pas été gardé.',
    'redirection_refusee': 'Redirection vers un hôte qui n’est pas la source officielle : téléchargement refusé.',
    'reponse_telechargement_inattendue': 'Réponse inattendue du serveur de téléchargement.',
    'archive_chemin_refuse': 'Archive refusée : chemin absolu ou sortant du dossier.',
    'archive_lien_refuse': 'Archive refusée : lien qui ne désigne pas un fichier de l’archive.',
    'archive_type_refuse': 'Archive refusée : fichier spécial.',
    'archive_trop_volumineuse': 'Archive refusée : trop volumineuse une fois décompressée.',
    'archive_doublon': 'Archive refusée : fichier présent deux fois.',
    'archive_moteur_sans_llama_server': 'Archive sans programme llama-server.',
    'operation_annulee': 'Installation annulée : les fichiers déjà téléchargés sont gardés pour la reprise.',
    'telechargement_interrompu': 'Téléchargement interrompu : relancez « Installer », il reprendra où il s’est arrêté.',
    'reseau_ou_disque': 'Réseau ou disque indisponible : relancez « Installer », le téléchargement reprendra.',
    'moteur_suppression_refusee': 'Suppression refusée : chemin hors du dossier du moteur local.',
    'moteur_index_non_installe': 'Index de recherche non installé sur ce poste : relancez l’installation avec la case « Index de recherche sur ce moteur ».',
    'moteur_port_occupe_index': 'Le port 8889 de l’index de recherche est déjà occupé par un autre programme : fermez-le, puis cliquez sur « Redémarrer le moteur ».',
}
ETAPES = {'en_file': 'En file', 'telechargement': 'Téléchargement', 'extraction': 'Extraction', 'demarrage': 'Démarrage de llama-server',
          'essai': 'Essai avec une question fictive', 'termine': 'Terminé', 'echec': 'Échec', 'annule': 'Annulée', 'suspendu': 'Suspendue'}


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from .moteur56118 import message as m
    return m(code)


def racine(desk):
    return Path(desk.c['state_dir']) / 'moteur56118'


def _go(n):
    n = float(n or 0)
    if n >= 1e9:
        return ('%.2f Go' % (n / 1e9)).replace('.', ',')
    return ('%.1f Mo' % (n / 1e6)).replace('.', ',')


# ================================================================================================ plateforme et éléments
def plateforme(config=None):
    """Clé de ``ARCHIVES`` pour ce poste, ou '' (non pris en charge) ; réglable pour les essais (``moteur56118_plateforme``)."""
    force = str((config or {}).get('moteur56118_plateforme') or '')
    if force:
        return force if force in ARCHIVES else ''
    machine = _platform.machine().lower()
    x64 = machine in ('amd64', 'x86_64')
    if sys.platform == 'win32':
        return ('windows-x64' + _variante_carte(config, 'windows')) if x64 else ''
    if sys.platform == 'darwin':
        return 'macos-arm64' if machine in ('arm64', 'aarch64') else ('macos-x64' if x64 else '')
    if sys.platform.startswith('linux'):
        return ('linux-x64' + _variante_carte(config, 'linux')) if x64 else ''
    return ''


def carte_graphique(config=None):
    """('nvidia' | 'autre' | '', nom, mémoire en Go) de la carte la plus grande, d'après la sonde d'``ia_locale56108`` (gardée 10 minutes) ;
    réglable pour les essais (``moteur56118_carte`` : 'nvidia', 'autre' ou 'aucune')."""
    force = str((config or {}).get('moteur56118_carte') or '')
    if force:
        return ('' if force == 'aucune' else force), force, (8.0 if force != 'aucune' else 0.0)
    try:
        from .ia_locale56108 import _sonde
        cartes = [c for c in (_sonde().get('cartes') or []) if float(c.get('vram_go') or 0) >= VRAM_MIN_GO]
    except Exception:   # noqa: BLE001 — sans relevé : moteur sur le processeur, jamais une erreur
        return '', '', 0.0
    if not cartes:
        return '', '', 0.0
    c = max(cartes, key=lambda x: float(x.get('vram_go') or 0))
    nvidia = c.get('source') == 'nvidia-smi' or 'nvidia' in str(c.get('nom') or '').lower()
    return ('nvidia' if nvidia else 'autre'), str(c.get('nom') or ''), float(c.get('vram_go') or 0)


def _variante_carte(config, systeme):
    genre = carte_graphique(config)[0]
    if not genre:
        return ''
    if systeme == 'windows':
        return '-cuda' if genre == 'nvidia' else '-vulkan'
    return '-vulkan'            # Linux : Vulkan pour toutes les cartes (CUDA demande la boîte à outils de NVIDIA sur le système)


def dossier_llama(rac, plat):
    a = ARCHIVES.get(plat) or {}
    return rac / 'llama' / (LLAMA['tag'] + ('-' + a['suffixe'] if a.get('suffixe') else ''))


def elements(cle, vision=False, plat='', embeddings=False):
    """Ce qui sera téléchargé, dans l'ordre : archive de llama.cpp, fichiers du modèle, projecteur d'images (facultatif), modèle de
    l'index de recherche (facultatif)."""
    out = []
    a = ARCHIVES.get(plat)
    if a:
        out.append({'id': 'llama', 'nom': a['archive'], 'url': URL_LLAMA % (LLAMA['tag'], a['archive']), 'taille': a['taille'], 'sha256': a['sha256'],
                    'hotes': HOTES_GITHUB, 'cible': ('telechargements', a['archive']),
                    'role': 'llama-server (llama.cpp %s, %s, licence MIT)' % (LLAMA['tag'], a['libelle']), 'source': 'GitHub · ggml-org/llama.cpp'})
        c = a.get('complement')
        if c:                                               # NVIDIA : bibliothèques CUDA de la même publication, extraites avec le moteur
            out.append({'id': 'llama_complement', 'nom': c['archive'], 'url': URL_LLAMA % (LLAMA['tag'], c['archive']), 'taille': c['taille'],
                        'sha256': c['sha256'], 'hotes': HOTES_GITHUB, 'cible': ('telechargements', c['archive']),
                        'role': 'bibliothèques CUDA de llama.cpp %s (NVIDIA)' % LLAMA['tag'], 'source': 'GitHub · ggml-org/llama.cpp'})
    m = GGUF[cle]
    fichiers = [(c, t, s, r) for c, t, s, r in m['fichiers']]
    if vision and m.get('vision'):
        fichiers.append(m['vision'] + ('projecteur d’images',))
    for chemin, taille, sha, role in fichiers:
        nom = chemin.rsplit('/', 1)[-1]
        out.append({'id': nom, 'nom': nom, 'url': URL_HF % (m['depot'], m['revision'], chemin), 'taille': taille, 'sha256': sha, 'hotes': HOTES_HF,
                    'cible': ('modeles', cle, nom), 'role': '%s %s : %s (Apache-2.0)' % (m['nom'], m['quantification'], role),
                    'source': 'Hugging Face · %s' % m['depot']})
    if embeddings:
        g = GGUF_EMBEDDINGS
        nom, taille, sha = g['fichier']
        out.append({'id': 'embeddings', 'nom': nom, 'url': URL_HF % (g['depot'], g['revision'], nom), 'taille': taille, 'sha256': sha, 'hotes': HOTES_HF,
                    'cible': ('modeles', 'embeddings', nom), 'role': '%s %s : %s (%s)' % (g['nom'], g['quantification'], 'index de recherche', g['licence']),
                    'source': 'Hugging Face · %s' % g['depot']})
    return out


def _verifies(rac):
    try:
        v = json.loads((rac / 'verifies.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return v if isinstance(v, dict) else {}


def _noter_verifie(rac, rel, sha):
    v = _verifies(rac)
    v[rel] = sha
    tmp = rac / ('verifies.json.%s.tmp' % secrets.token_hex(4))
    tmp.write_text(json.dumps(v, indent=1), encoding='utf-8')
    os.replace(tmp, rac / 'verifies.json')


def _present(rac, el):
    """(« complet » | « partiel » | '', octets déjà là). Complet : fichier à la taille publiée dont l'empreinte a été contrôlée."""
    cible = rac.joinpath(*el['cible'])
    rel = '/'.join(el['cible'])
    try:
        if cible.is_file() and cible.stat().st_size == el['taille'] and _verifies(rac).get(rel) == el['sha256']:
            return 'complet', el['taille']
        part = cible.with_name(cible.name + '.part')
        if part.is_file():
            return 'partiel', min(part.stat().st_size, el['taille'])
    except OSError:
        pass
    return '', 0


# ================================================================================================ récapitulatif (lecture seule)
def telechargement_permis(desk):
    """(permis, code) : en mode local strict, seulement si GitHub et Hugging Face sont admis au registre des prestataires."""
    from .selection_sources5697 import local_strict
    if not local_strict(desk):
        return True, ''
    try:
        from .passerelle5689 import _admis
        if set(PRESTATAIRES) <= _admis(desk.c.get('state_dir'))[0]:
            return True, ''
    except Exception:   # noqa: BLE001 — registre illisible : refus, jamais un accès élargi
        pass
    return False, 'telechargement_moteur_local_strict'


def _espace_libre(rac):
    d = rac
    while not d.exists() and d.parent != d:
        d = d.parent
    try:
        return shutil.disk_usage(d).free
    except OSError:
        return 0


def _en_cours(desk):
    return desk.db.execute("SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended','cancel_requested') ORDER BY id DESC LIMIT 1",
                           (JOB,)).fetchone()


def proposes(desk):
    from . import moteur56118 as M
    classe, memoire, m = M._memoire_machine(desk)
    return M.modeles_proposes(M.version_installation(desk.c), classe, memoire, carte=bool(carte_graphique(desk.c)[0]), cumul=m.get('vram_cumul_go'))


def recapitulatif(desk, cle, vision=False, embeddings=False):
    """Ce qui sera téléchargé (source, taille), déjà présent, espace libre et requis, durée estimée, motifs de refus. Aucun réseau."""
    from . import moteur56118 as M
    if cle not in GGUF:
        raise Stop('moteur_modele_inconnu')
    rac = racine(desk)
    plat = plateforme(desk.c)
    els = elements(cle, vision, plat, embeddings)
    lignes, deja = [], 0
    for el in els:
        etat, octets = _present(rac, el)
        deja += octets
        lignes.append({'role': el['role'], 'source': el['source'], 'nom': el['nom'], 'taille': el['taille'], 'etat': etat, 'deja': octets})
    total = sum(el['taille'] for el in els)
    reste = total - deja
    archive_extraite = dossier_llama(rac, plat).is_dir()
    a_plat = ARCHIVES.get(plat) or {}
    requis = reste + (0 if archive_extraite or not plat else (a_plat['taille'] + (a_plat.get('complement') or {}).get('taille', 0))
                      * EXTRACTION_FACTEUR) + MARGE
    libre = _espace_libre(rac)
    motifs = []
    if M.version_installation(desk.c) == 'serveur':
        motifs.append('moteur_installation_serveur')
    if not plat:
        motifs.append('moteur_plateforme_non_prise_en_charge')
    if cle not in [k for k, _o in proposes(desk)]:
        motifs.append('moteur_modele_non_propose')
    permis, code = telechargement_permis(desk)
    if not permis:
        motifs.append(code)
    if libre < requis:
        motifs.append('moteur_espace_insuffisant')
    if _en_cours(desk):
        motifs.append('moteur_installation_en_cours')
    return {'modele': cle, 'nom': GGUF[cle]['nom'], 'vision': bool(vision), 'embeddings': bool(embeddings), 'plateforme': plat,
            'plateforme_libelle': ARCHIVES[plat]['libelle'] if plat else '', 'elements': lignes, 'total': total, 'deja': deja, 'reste': reste,
            'libre': libre, 'requis': requis, 'suffisant': libre >= requis,
            'durees': [(libelle, max(1, round(reste / debit / 60))) for debit, libelle in DEBITS], 'motifs': motifs, 'peut': not motifs}


# ================================================================================================ demande (administrateur)
def demander(desk, owner, role, data):
    """« Installer » (après le récapitulatif) : travail en file ; administrateur seulement ; liste fermée de modèles."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cle = str(data.get('modele') or '')
    if cle not in GGUF:
        raise Stop('moteur_modele_inconnu')
    if data.get('confirme') not in (True, '1', 'oui', 'on'):
        raise Stop('moteur_recapitulatif_requis')
    vision = data.get('vision') in (True, '1', 'oui', 'on')
    embeddings = data.get('embeddings') in (True, '1', 'oui', 'on')
    recap = recapitulatif(desk, cle, vision, embeddings)
    if recap['motifs']:
        raise Stop(recap['motifs'][0])
    args = {'modele': cle, 'vision': vision, 'embeddings': embeddings, 'plateforme': recap['plateforme'], 'par': str(owner)[:120]}
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if _en_cours(desk):
            raise Stop('moteur_installation_en_cours')
        job = desk.enqueue(JOB, args, transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job, {'modele': cle})
    desk.setting(CLE_TRAVAIL, {'job': job, 'modele': cle, 'vision': vision, 'embeddings': embeddings, 'etat': 'en_file', 'etape': 'en_file', 'fichier': '', 'fait': recap['deja'],
                               'total': recap['total'], 'erreur': '', 'debut': _now(), 'fin': '', 'par': str(owner)[:120]})
    desk.audit('moteur56118_installation_demandee', {'modele': cle, 'vision': vision, 'embeddings': embeddings, 'plateforme': recap['plateforme'], 'octets': recap['reste'],
                                                     'par': str(owner)[:80]})
    _journal(racine(desk), 'Installation demandée : %s%s%s, %s (%s à télécharger).' % (
        GGUF[cle]['nom'], ' avec lecture des images' if vision else '', ' et index de recherche' if embeddings else '', recap['plateforme_libelle'],
        _go(recap['reste'])))
    return {'ok': True, 'job': job, 'message': 'Installation du moteur local mise en file (%s à télécharger) : vous pouvez continuer à travailler.' % _go(recap['reste'])}


def annuler(desk, owner, role):
    """« Annuler » : demande d'arrêt du travail ; les fichiers déjà téléchargés sont gardés pour la reprise."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    row = _en_cours(desk)
    if not row:
        raise Stop('moteur_aucune_installation')
    desk.cancel_job(row['id'])
    suivi = desk.settings(CLE_TRAVAIL, None) or {}
    if suivi.get('job') == row['id'] and suivi.get('etat') in ('en_file', 'en_cours'):
        statut = desk.db.execute('SELECT status FROM jobs WHERE id=?', (row['id'],)).fetchone()
        suivi.update({'etat': 'annule' if statut and statut['status'] == 'cancelled' else 'annulation', 'erreur': 'operation_annulee'})
        desk.setting(CLE_TRAVAIL, suivi)
    desk.audit('moteur56118_installation_annulee', {'job': row['id'], 'par': str(owner)[:80]})
    _journal(racine(desk), 'Annulation demandée par l’administrateur.')
    return {'ok': True, 'message': 'Annulation demandée : les fichiers déjà téléchargés sont gardés, « Installer » reprendra où l’installation s’est arrêtée.'}


# ================================================================================================ travail de fond
def _journal(rac, texte):
    """Journal de l'installation (aucune clé, aucune donnée du cabinet)."""
    try:
        (rac / 'journal').mkdir(parents=True, exist_ok=True)
        with open(rac / 'journal' / 'installation.log', 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (time.strftime('%Y-%m-%dT%H:%M:%S'), str(texte)[:500]))
    except OSError:
        pass


def journal_installation(desk, lignes=12):
    try:
        texte = (racine(desk) / 'journal' / 'installation.log').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return []
    return texte.splitlines()[-int(lignes):]


class _Suivi:
    """Progression gardée dans le réglage ``moteur56118:installation`` (au plus une écriture par seconde)."""

    def __init__(self, desk, base):
        self.desk, self.valeur, self.dernier = desk, dict(base), 0.0

    def poser(self, force=True, **champs):
        self.valeur.update(champs)
        if force or time.monotonic() - self.dernier >= 1.0:
            self.desk.setting(CLE_TRAVAIL, self.valeur)
            self.dernier = time.monotonic()


def _hote_permis(url, hotes):
    from urllib.parse import urlsplit
    p = urlsplit(url)
    hote = (p.hostname or '').lower()
    return p.scheme == 'https' and any(hote == h.lstrip('.') or (h.startswith('.') and hote.endswith(h)) for h in hotes)


def telecharger(rac, el, verifier=None, progres=None):
    """Un élément : reprise du ``.part`` (``Range``), annulation à chaque bloc, taille et sha256 contrôlés avant de garder le fichier."""
    import urllib.error
    import urllib.request
    from .passerelle5689 import presenter
    cible = rac.joinpath(*el['cible'])
    etat, _o = _present(rac, el)
    if etat == 'complet':
        return cible
    cible.parent.mkdir(parents=True, exist_ok=True)
    part = cible.with_name(cible.name + '.part')
    h, deja = hashlib.sha256(), 0
    if part.is_file():
        if part.stat().st_size > el['taille']:
            part.unlink()                                   # notre propre fichier partiel, plus long que publié : inutilisable
        else:
            with open(part, 'rb') as f:                     # empreinte reprise sur la partie déjà reçue
                while True:
                    if verifier:
                        verifier()
                    bloc = f.read(BLOC)
                    if not bloc:
                        break
                    h.update(bloc)
                    deja += len(bloc)
    if deja < el['taille']:
        presenter('GET', el['url'], controler=True)        # passerelle des sorties : politique du cabinet, journal des envois
        entetes = {'User-Agent': 'AxiorHub-Pilote-moteur-local'}
        if deja:
            entetes['Range'] = 'bytes=%d-' % deja
        req = urllib.request.Request(el['url'], headers=entetes)
        try:
            r = urllib.request.urlopen(req, timeout=60)
        except urllib.error.HTTPError as ex:
            if ex.code == 416 and deja:
                raise Stop('reponse_telechargement_inattendue') from None
            raise Stop('http_%d' % ex.code) from None
        with r:
            if not _hote_permis(r.geturl(), el['hotes']):
                raise Stop('redirection_refusee')
            statut = getattr(r, 'status', None) or r.getcode()
            if deja and statut == 200:                      # le serveur ne reprend pas : tout recommence
                h, deja = hashlib.sha256(), 0
                mode = 'wb'
            elif deja and statut == 206:
                plage = str(r.headers.get('Content-Range') or '')
                if not plage.startswith('bytes %d-' % deja):
                    raise Stop('reponse_telechargement_inattendue')
                mode = 'ab'
            elif statut == 200:
                mode = 'wb'
            else:
                raise Stop('reponse_telechargement_inattendue')
            with open(part, mode) as out:
                while True:
                    if verifier:
                        verifier()
                    bloc = r.read(BLOC)
                    if not bloc:
                        break
                    deja += len(bloc)
                    if deja > el['taille']:
                        out.close()
                        part.unlink()
                        raise Stop('taille_moteur_differente')
                    h.update(bloc)
                    out.write(bloc)
                    if progres:
                        progres(len(bloc))
    if deja != el['taille']:
        raise Stop('telechargement_interrompu')            # coupure : le ``.part`` est gardé pour la reprise
    if h.hexdigest() != el['sha256']:
        part.unlink()                                       # jamais gardé : une reprise repartira de zéro
        raise Stop('empreinte_moteur_differente')
    os.replace(part, cible)
    _noter_verifie(rac, '/'.join(el['cible']), el['sha256'])
    return cible


# ------------------------------------------------------------------------------------------------ extraction sûre
def _parties(nom):
    nom = str(nom).replace('\\', '/')
    if not nom or nom.startswith('/') or re.match(r'^[A-Za-z]:', nom) or '\x00' in nom:
        raise Stop('archive_chemin_refuse')
    parties = [p for p in nom.split('/') if p not in ('', '.')]
    if not parties or any(p == '..' or ':' in p for p in parties):
        raise Stop('archive_chemin_refuse')
    return parties


def _dans(dest, parties):
    cible = dest.joinpath(*parties)
    if dest.resolve() not in cible.resolve().parents:
        raise Stop('archive_chemin_refuse')
    return cible


def _ecrire_membre(dest, parties, flux, mode, compte):
    cible = _dans(dest, parties)
    cible.parent.mkdir(parents=True, exist_ok=True)
    try:
        out = open(cible, 'xb')
    except FileExistsError:
        raise Stop('archive_doublon') from None
    with out:
        while True:
            bloc = flux.read(BLOC)
            if not bloc:
                break
            compte[0] += len(bloc)
            if compte[0] > PLAFOND_EXTRACTION:
                raise Stop('archive_trop_volumineuse')
            out.write(bloc)
    if os.name == 'posix':
        os.chmod(cible, (mode & 0o755) | 0o600)
    return cible


def _materialiser(dest, liens, fichiers):
    """Liens de l'archive (bibliothèques versionnées) : remplacés par une COPIE du fichier voisin qu'ils désignent ; sinon refusés."""
    restants = dict(liens)
    for _tour in range(8):
        if not restants:
            return
        for cle, (parties, cible) in list(restants.items()):
            if '/' in cible.replace('\\', '/') or cible in ('', '.', '..'):
                raise Stop('archive_lien_refuse')
            voisin = tuple(parties[:-1]) + (cible,)
            if voisin in fichiers:
                source = _dans(dest, list(voisin))
                arrivee = _dans(dest, list(parties))
                if arrivee.exists():
                    raise Stop('archive_doublon')
                shutil.copyfile(source, arrivee)
                shutil.copymode(source, arrivee)
                fichiers.add(tuple(parties))
                del restants[cle]
    if restants:
        raise Stop('archive_lien_refuse')


def _extraire_zip(archive, dest):
    fichiers, liens, compte = set(), {}, [0]
    with zipfile.ZipFile(archive) as z:
        infos = z.infolist()
        if len(infos) > MAX_MEMBRES:
            raise Stop('archive_trop_volumineuse')
        for zi in infos:
            parties = _parties(zi.filename)
            type_ = (zi.external_attr >> 16) & 0o170000
            if zi.is_dir():
                _dans(dest, parties).mkdir(parents=True, exist_ok=True)
                continue
            if type_ == 0o120000:                        # lien symbolique (7z -snl)
                if zi.file_size > 4096:
                    raise Stop('archive_lien_refuse')
                liens[tuple(parties)] = (parties, z.read(zi).decode('utf-8', 'replace'))
                continue
            if type_ not in (0, 0o100000):
                raise Stop('archive_type_refuse')
            with z.open(zi) as flux:
                _ecrire_membre(dest, parties, flux, (zi.external_attr >> 16) & 0o777 or 0o644, compte)
            fichiers.add(tuple(parties))
    _materialiser(dest, liens, fichiers)


def _extraire_tar(archive, dest):
    fichiers, liens, compte, n = set(), {}, [0], 0
    with tarfile.open(archive, 'r:gz') as t:
        for m in t:
            n += 1
            if n > MAX_MEMBRES:
                raise Stop('archive_trop_volumineuse')
            parties = _parties(m.name)
            if m.isdir():
                _dans(dest, parties).mkdir(parents=True, exist_ok=True)
            elif m.isreg():
                flux = t.extractfile(m)
                _ecrire_membre(dest, parties, flux, m.mode, compte)
                fichiers.add(tuple(parties))
            elif m.issym():
                liens[tuple(parties)] = (parties, m.linkname)
            elif m.islnk():                               # lien dur : chemin d'un membre de l'archive
                cible = _parties(m.linkname)
                if cible[:-1] != parties[:-1]:
                    raise Stop('archive_lien_refuse')
                liens[tuple(parties)] = (parties, cible[-1])
            else:
                raise Stop('archive_type_refuse')
    _materialiser(dest, liens, fichiers)


def _supprimer_arbre(chemin, rac):
    """Suppression bornée au dossier du moteur (jamais au-delà, liens jamais suivis)."""
    chemin, base = Path(chemin), Path(rac).resolve()
    if not chemin.exists() and not chemin.is_symlink():
        return 0
    if chemin.is_symlink() or base not in chemin.resolve().parents:
        raise Stop('moteur_suppression_refusee')
    n = 0
    for haut, dossiers, fichiers in os.walk(chemin, topdown=False, followlinks=False):
        for f in fichiers:
            os.unlink(os.path.join(haut, f))
            n += 1
        for d in dossiers:
            p = os.path.join(haut, d)
            if os.path.islink(p):
                os.unlink(p)
            else:
                os.rmdir(p)
    os.rmdir(chemin)
    return n


def extraire(rac, archive, complement=None, dest=None):
    """Archive contrôlée (et, pour NVIDIA, les bibliothèques CUDA) → ``llama/<publication>[-variante]`` ; rend le chemin du binaire,
    relatif au dossier du moteur."""
    dest = dest or rac / 'llama' / LLAMA['tag']

    def binaires_de(dossier):
        trouves = [p for p in dossier.rglob('*') if p.is_file() and p.name in BINAIRES]
        if len(trouves) != 1:
            raise Stop('archive_moteur_sans_llama_server')
        return trouves[0]
    if not dest.is_dir():
        tmp = rac / 'llama' / ('.extraction-%s' % secrets.token_hex(6))
        tmp.mkdir(parents=True)
        try:
            (_extraire_zip if str(archive).endswith('.zip') else _extraire_tar)(archive, tmp)
            binaires_de(tmp)
            if complement is not None:                      # bibliothèques CUDA posées à côté de llama-server
                (_extraire_zip if str(complement).endswith('.zip') else _extraire_tar)(complement, binaires_de(tmp).parent)
            os.replace(tmp, dest)
        finally:
            if tmp.exists():
                _supprimer_arbre(tmp, rac)                  # extraction refusée : copie temporaire retirée, rien n'est gardé
    binaires = [binaires_de(dest)]
    if os.name == 'posix':
        os.chmod(binaires[0], 0o755)
    return binaires[0].relative_to(rac).as_posix()


def _ecrire_installation(rac, valeur):
    tmp = rac / ('installation.json.%s.tmp' % secrets.token_hex(4))
    tmp.write_text(json.dumps(valeur, ensure_ascii=False, indent=1), encoding='utf-8')
    os.replace(tmp, rac / 'installation.json')


def _noter_index(desk, par, index):
    """Connexion du moteur : adresse de la seconde instance (index de recherche) et modèle d'embeddings ; sans index, l'adresse est retirée
    et un index confié au moteur revient à Ollama (audité, aucun vecteur supprimé)."""
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    f = dict(M.fournisseur(desk.c) or {})
    if not f:
        return
    f['embeddings'] = ({'url': 'http://127.0.0.1:%d' % P.PORT_EMBEDDINGS, 'modele': index['alias']} if index else {'url': '', 'modele': ''})
    desk.setting(M.CLE_FOURNISSEUR, f)
    desk.c.setdefault('ai_providers', {})[M.ID] = f
    if not index:
        M.remettre_index_ollama(desk, par, 'installation_sans_index')


def job(desk, args):
    """Travail ``moteur_local56118`` : téléchargements contrôlés, extraction, clé au coffre, lancement, essai fictif."""
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    from .pause5629 import checkpoint
    cle = str((args or {}).get('modele') or '')
    if cle not in GGUF:
        raise Stop('moteur_modele_inconnu')
    vision = bool(args.get('vision'))
    embeddings = bool(args.get('embeddings'))
    par = str(args.get('par') or 'administrateur')[:120]
    plat = str(args.get('plateforme') or plateforme(desk.c))
    rac = racine(desk)
    rac.mkdir(parents=True, exist_ok=True)
    state_dir = desk.c['state_dir']
    els = elements(cle, vision, plat, embeddings)
    if not plat or not els or els[0]['id'] != 'llama':
        raise Stop('moteur_plateforme_non_prise_en_charge')
    suivi = _Suivi(desk, desk.settings(CLE_TRAVAIL, None) or {})
    total = sum(el['taille'] for el in els)
    fait = [sum(_present(rac, el)[1] for el in els)]
    suivi.poser(job=getattr(desk, 'active_job_id', None) or suivi.valeur.get('job'), modele=cle, vision=vision, embeddings=embeddings, etat='en_cours',
                etape='telechargement', fichier='', fait=fait[0], total=total, erreur='', fin='', essai_erreur='')

    def verifier():
        checkpoint(desk)

    def progres(n):
        fait[0] += n
        suivi.poser(force=False, fait=fait[0])
    try:
        permis, code = telechargement_permis(desk)
        if not permis:
            raise Stop(code)
        for el in els:
            suivi.poser(etape='telechargement', fichier=el['nom'])
            avant = _present(rac, el)
            if avant[0] != 'complet':
                _journal(rac, 'Téléchargement de %s (%s) depuis %s%s.' % (el['nom'], _go(el['taille']), el['source'],
                                                                        ', reprise à %s' % _go(avant[1]) if avant[1] else ''))
            try:
                telecharger(rac, el, verifier, progres)
            finally:
                fait[0] = sum(_present(rac, x)[1] for x in els)
                suivi.poser(fait=fait[0])
            if avant[0] != 'complet':
                _journal(rac, 'Empreinte sha256 contrôlée : %s.' % el['nom'])
        verifier()
        suivi.poser(etape='extraction', fichier=els[0]['nom'])
        comp = next((x for x in els if x['id'] == 'llama_complement'), None)
        binaire = extraire(rac, rac.joinpath(*els[0]['cible']), rac.joinpath(*comp['cible']) if comp else None, dossier_llama(rac, plat))
        _journal(rac, 'Archive extraite sans lien ni chemin sortant : %s.' % binaire)
        m = GGUF[cle]
        modeles = {cle: {'alias': m['alias'], 'contexte': m['contexte'], 'quantification': m['quantification'], 'options': list(m['options']),
                         'fichiers': [{'nom': el['nom'], 'sha256': el['sha256'], 'taille': el['taille']} for el in els[1:]
                                      if el['id'] != 'llama_complement'
                                      if not (m.get('vision') and el['nom'] == m['vision'][0]) and el['id'] != 'embeddings'],
                         'vision': m['vision'][0] if vision and m.get('vision') else ''}}
        g = GGUF_EMBEDDINGS
        index = ({'alias': g['alias'], 'fichier': g['fichier'][0], 'sha256': g['fichier'][2], 'taille': g['fichier'][1], 'contexte': g['contexte'],
                  'pooling': g['pooling'], 'depot': g['depot'], 'revision': g['revision']} if embeddings else {})
        verifier()
        suivi.poser(etape='demarrage', fichier='')
        P.arreter(state_dir, voulu='arret')                 # réinstallation : l'ancien processus ne garde pas le port
        _ecrire_installation(rac, {'tag': LLAMA['tag'], 'commit': LLAMA['commit'], 'plateforme': plat, 'binaire': binaire,
                                   'archive': els[0]['nom'], 'archive_sha256': els[0]['sha256'], 'modeles': modeles, 'modele_actif': cle,
                                   'embeddings': index, 'le': _now(), 'par': par})
        cle_api = secrets.token_urlsafe(32)                 # rangée au coffre par ``noter_installation`` ; jamais écrite ailleurs
        premier = next(x for x in els[1:] if x['id'] != 'llama_complement')
        M.noter_installation(desk, par, 'llama_server', 'http://127.0.0.1:%d' % P.PORT, cle_api, 'llama.cpp %s' % LLAMA['tag'],
                             [{'modele': m['alias'], 'fichier': premier['nom'], 'empreinte': premier['sha256'], 'quantification': m['quantification'],
                               'contexte': m['contexte']}])
        del cle_api
        _noter_index(desk, par, index)
        p = P.pilotage(state_dir)
        P.poser(state_dir, voulu='marche', generation=p['generation'] + 1, defaut='')
        P.demarrer(state_dir, par)
        _journal(rac, 'llama-server lancé sur 127.0.0.1:%d (clé au coffre, hors ligne, sans outils intégrés).' % P.PORT)
        P.attendre_pret(state_dir, verifier=verifier)
        if index:
            try:
                P.attendre_pret(state_dir, delai=300, verifier=verifier, instance='embeddings')
                _journal(rac, 'Index de recherche lancé sur 127.0.0.1:%d (seconde instance, --embeddings).' % P.PORT_EMBEDDINGS)
            except Stop as ex:
                if str(ex).split(':')[0] in ARRETS or str(ex).startswith('pause'):
                    raise
                _journal(rac, 'Index de recherche non démarré : %s' % message(ex))
        suivi.poser(etape='essai')
        res, essai_erreur = {}, ''
        try:                                                # essai d'office ; son échec ne fait pas échouer l'installation : il est dit
            res = M.essai(desk, par)
            _journal(rac, 'Essai avec une question fictive : %s' % res.get('message', ''))
        except Stop as ex:
            essai_erreur = str(ex).split(':')[0]
            if essai_erreur in ARRETS or essai_erreur.startswith('pause'):
                raise
            _journal(rac, 'Essai automatique en échec : %s Relancez « Essayer le moteur ».' % message(essai_erreur))
        suivi.poser(etat='termine', etape='termine', fin=_now(), essai_erreur=essai_erreur)
        desk.audit('moteur56118_installe', {'modele': cle, 'vision': vision, 'embeddings': embeddings, 'plateforme': plat, 'llama': LLAMA['tag'],
                                            'essai_erreur': essai_erreur, 'par': par[:80]})
        return {'installe': cle, 'essai': (res.get('resultat') or {}).get('fonctions'), 'essai_erreur': essai_erreur}
    except Stop as ex:
        code = str(ex).split(':')[0]
        etat = 'annule' if code in ARRETS else ('suspendu' if code.startswith('pause') else 'echec')
        suivi.poser(etat=etat, etape=etat, erreur=code, fin=_now())
        _journal(rac, 'Installation %s : %s' % ({'annule': 'annulée', 'suspendu': 'suspendue'}.get(etat, 'interrompue'), message(code)))
        raise
    except OSError as ex:
        code = 'reseau_ou_disque:%s' % type(ex).__name__
        suivi.poser(etat='echec', etape='echec', erreur=code, fin=_now())
        _journal(rac, 'Installation interrompue : réseau ou disque (%s).' % type(ex).__name__)
        raise Stop(code) from None


# ================================================================================================ désinstallation (clic explicite)
def desinstaller(desk, owner, role, data):
    """« Désinstaller » : processus arrêté, programme retiré ; les modèles seulement si la case est cochée. Rien d'autre n'est touché."""
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if data.get('confirme') not in (True, '1', 'oui', 'on'):
        raise Stop('moteur_confirmation_requise')
    if _en_cours(desk):
        raise Stop('moteur_installation_en_cours')
    rac = racine(desk)
    state_dir = desk.c['state_dir']
    if not (rac / 'installation.json').is_file() and not (rac / 'llama').exists():
        raise Stop('moteur_non_installe')
    P.arreter(state_dir, voulu='arret')
    modeles = data.get('modeles') in (True, '1', 'oui', 'on')
    n = 0
    for sous in (('llama',), ('telechargements',)) + ((('modeles',),) if modeles else ()):
        n += _supprimer_arbre(rac.joinpath(*sous), rac)
    for nom in ('installation.json', 'processus.json', 'pilote.json'):
        (rac / nom).unlink(missing_ok=True)
    v = {k: s for k, s in _verifies(rac).items() if not k.startswith('telechargements/') and not (modeles and k.startswith('modeles/'))}
    if v:
        (rac / 'verifies.json').write_text(json.dumps(v, indent=1), encoding='utf-8')
    else:
        (rac / 'verifies.json').unlink(missing_ok=True)
    for r, _r5667, _l in M.ROLES:                           # rôles qui passaient par le moteur : remis selon le mode général (Ollama)
        if M.roles_actuels(desk.c)[r]['sur_moteur']:
            M.appliquer_role(desk, owner, {'role': r, 'moteur': 'ollama'})
    M.remettre_index_ollama(desk, owner, 'desinstallation')   # index de recherche rendu à Ollama (vecteurs gardés, aucun supprimé)
    f = dict(M.fournisseur(desk.c) or {})
    if f:
        f.update({'enabled': False, 'installation': {}, 'embeddings': {'url': '', 'modele': ''}, 'revision': M._version(desk) + 1})
        desk.setting(M.CLE_FOURNISSEUR, f)
        desk.c.setdefault('ai_providers', {})[M.ID] = f
    desk.setting(CLE_TRAVAIL, {})
    desk.audit('moteur56118_desinstalle', {'modeles_supprimes': modeles, 'fichiers': n, 'par': str(owner)[:80]})
    _journal(rac, 'Désinstallation par l’administrateur : programme retiré%s.' % (', modèles supprimés' if modeles else ', modèles gardés'))
    return {'ok': True, 'message': 'Moteur local désinstallé%s.' % (' (modèles supprimés)' if modeles else ' ; les modèles téléchargés sont gardés')}


# ================================================================================================ pilotage (boutons de l'administrateur)
def piloter(desk, owner, role, action):
    from . import pilote_moteur56118 as P
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    state_dir = desk.c['state_dir']
    if not P.installation(state_dir):
        raise Stop('moteur_non_installe')
    if action == 'demarrer':
        P.poser(state_dir, defaut='')
        out = P.demarrer(state_dir, owner)
        texte = 'llama-server est déjà en marche.' if out['deja'] else 'llama-server démarre : le modèle se charge (quelques secondes à quelques minutes).'
    elif action == 'arreter':
        P.arreter(state_dir, voulu='arret')
        texte = 'llama-server est arrêté ; il ne redémarrera pas avec AxiorHub tant que vous ne cliquez pas sur « Démarrer le moteur ».'
    else:
        P.redemarrer(state_dir, owner)
        texte = 'llama-server redémarre : le modèle se charge.'
    desk.audit('moteur56118_' + action, {'par': str(owner)[:80]})
    return {'ok': True, 'message': texte}


# ================================================================================================ état et section (Paramètres › IA)
def etat(desk):
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    state_dir = desk.c['state_dir']
    suivi = desk.settings(CLE_TRAVAIL, None) or {}
    total = int(suivi.get('total') or 0)
    fait = int(suivi.get('fait') or 0)
    pourcent = int(fait * 100 / total) if total else 0
    out = {'version': M.version_installation(desk.c), 'plateforme': plateforme(desk.c), 'installation': P.installation(state_dir),
           'travail': suivi, 'pourcent': pourcent}
    if suivi.get('etat') in ('en_file', 'en_cours', 'annulation'):
        out['message'] = ('%s : %d %% (%s sur %s).' % (ETAPES.get(suivi.get('etape'), 'Installation'), pourcent, _go(fait), _go(total)))
    return out


def etat_api(desk):
    """``GET m56118/moteur/installation`` : progression (lecture seule), avec l'état réel du processus une fois installé."""
    from . import pilote_moteur56118 as P
    from . import moteur56118 as M
    if M.version_installation(desk.c) == 'serveur':   # 5.6.119 (lot F) : progression des demandes au lanceur root (même composant d'écran)
        from . import unsloth_serveur56119 as U
        if U.type_installation(desk.c) == 'paquet':
            return U.etat_progression(desk)
    out = etat(desk)
    if out['installation'] and out['travail'].get('etat') not in ('en_file', 'en_cours'):
        pe = P.etat(desk.c['state_dir'])
        out['pilote'] = {'etat': pe['etat'], 'libelle': pe['libelle']}
    out.pop('installation', None)
    return out


def _recap_html(r):
    lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(x['role']), e(x['source']), e(_go(x['taille'])),
        e('déjà téléchargé et contrôlé' if x['etat'] == 'complet' else ('reprise à %s' % _go(x['deja']) if x['etat'] == 'partiel' else 'à télécharger')))
        for x in r['elements'])
    durees = ' · '.join('<span>environ %d min à %s</span>' % (m, e(lib)) for lib, m in r['durees'])
    return ('<div class="table"><table class="vf-table m118-table m118-recap"><thead><tr><th scope="col">Élément</th><th scope="col">Source officielle</th>'
            '<th scope="col">Taille</th><th scope="col">État</th></tr></thead><tbody>%s</tbody></table></div>'
            '<p class="m118-recap-total"><span>À télécharger : <strong>%s</strong></span> · <span>Espace disque disponible : %s</span> · '
            '<span>Espace nécessaire : %s</span> · <span>Durée estimée : %s</span></p>') % (
        lignes, e(_go(r['reste'])), e(_go(r['libre'])), e(_go(r['requis'])), durees)


def section_html(desk, prefix, role):
    """Bloc « Installer et configurer » de la section du moteur local (administrateur ; lecture seule, aucun réseau hors bouclage)."""
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    if role != 'administrateur':
        return ''
    version = M.version_installation(desk.c)
    if version == 'serveur':
        return serveur_html(desk, prefix)
    from .unsloth_poste56122 import section_html as _unsloth122   # 5.6.122 (lot US) : Unsloth Studio, moteur local par défaut du poste
    try:
        us122 = _unsloth122(desk, prefix, role)
    except Exception:   # noqa: BLE001 — la section du moteur s'affiche toujours
        us122 = ''
    st = etat(desk)
    travail = st['travail']
    titre = '<h3 id="m118-installation-titre">Installation sur ce poste</h3>'
    if travail.get('etat') in ('en_file', 'en_cours', 'annulation'):
        fichier = travail.get('fichier') or ''
        corps = ('<div class="m118-progression" data-m118-progression data-m118-etat-travail="%s">'
                 '<p><strong>%s</strong>%s</p>'
                 '<progress max="100" value="%d" aria-labelledby="m118-installation-titre"></progress>'
                 '<p class="m5-status" role="status" aria-live="polite" data-m118-message>%s</p>'
                 '<form class="m5-form m118-annuler" data-api="m56118/moteur/annuler" data-reload="1" data-confirm="%s">'
                 '<button class="ax-btn ghost" type="submit">Annuler</button></form></div>') % (
            e(travail.get('etat', ''), quote=True), e(ETAPES.get(travail.get('etape'), 'Installation')),
            (' · <span>%s</span>' % e(fichier)) if fichier else '', st['pourcent'], e(st.get('message', '')),
            e('Annuler l’installation ? Les fichiers déjà téléchargés sont gardés pour la reprise.', quote=True))
        return us122 + '<div class="m118-installation" id="m118-installation">%s%s%s</div>' % (titre, corps, _journal_html(desk))
    alerte = ''
    if travail.get('etat') in ('echec', 'annule', 'suspendu') and travail.get('erreur'):
        alerte = '<p class="ax-alert m118-alerte" role="status"><strong>%s</strong> : %s</p>' % (e(ETAPES.get(travail['etat'], 'Installation')),
                                                                                           e(message(travail['erreur'])))
    elif travail.get('etat') == 'termine' and travail.get('essai_erreur'):
        alerte = ('<p class="ax-alert m118-alerte" role="status" data-m118-essai="echec"><strong>Installation terminée, mais l’essai automatique a échoué</strong> : '
                  '<span>%s</span> <span>Relancez « Essayer le moteur ».</span></p>') % e(message(travail['essai_erreur']))
    elif travail.get('etat') == 'termine':
        alerte = '<p class="m118-ok" role="status">Installation terminée : llama-server tourne sur cet ordinateur, la clé est au coffre et l’essai est fait.</p>'
    inst = st['installation']
    if inst:
        pe = P.etat(desk.c['state_dir'])
        m = (inst.get('modeles') or {}).get(inst.get('modele_actif')) or {}
        boutons = ''.join('<form class="m5-form m5-inline m118-pilote" data-api="m56118/moteur/%s" data-reload="1"><button class="ax-btn ghost" type="submit">%s</button></form>' % (a, l)
                          for a, l in (('demarrer', 'Démarrer le moteur'), ('arreter', 'Arrêter le moteur'), ('redemarrer', 'Redémarrer le moteur')))
        index_moteur = ''
        if pe.get('embeddings'):
            ie = pe['embeddings']
            index_moteur = ('<p class="m118-processus" data-m118-processus-index="%s"><span>Index de recherche</span> · <span class="m118-badge m118-proc-%s">%s</span> · '
                            '<span>%s</span> · <span>127.0.0.1:%d</span>%s</p>') % (
                ie['etat'], ie['etat'], e(ie['libelle']), e(str((inst.get('embeddings') or {}).get('alias') or '')), ie['port'],
                (' · <span>%s</span>' % e(MESSAGES['moteur_port_occupe_index'])) if ie['etat'] == 'port_occupe' else '')
        journal_moteur = ''
        if pe['journal']:
            journal_moteur = '<details class="m118-journal"><summary>Journal de llama-server</summary><pre>%s</pre></details>' % e('\n'.join(pe['journal']))
        taille_modeles = sum(f.stat().st_size for f in (racine(desk) / 'modeles').rglob('*') if f.is_file()) if (racine(desk) / 'modeles').is_dir() else 0
        corps = ('<p class="m118-processus" data-m118-processus="%s"><span class="m118-badge m118-proc-%s">%s</span> · <span>%s</span> · '
                 '<span>%s</span> · <span>127.0.0.1:%d</span>%s</p>%s<div class="m118-boutons">%s</div>%s'
                 '<form class="m5-form m118-desinstaller" data-api="m56118/moteur/desinstaller" data-reload="1" data-confirm="%s">'
                 '<input type="hidden" name="confirme" value="1">'
                 '<label class="m118-case"><input type="checkbox" name="modeles"> Supprimer aussi les modèles téléchargés (%s)</label>'
                 '<button class="ax-btn ghost" type="submit">Désinstaller</button></form>') % (
            pe['etat'], pe['etat'], e(pe['libelle']), e('Unsloth Studio' if inst.get('famille') == 'unsloth' else 'llama.cpp %s' % inst.get('tag', '')),
            e(m.get('alias') or inst.get('modele_actif', '')), int(pe.get('port') or P.PORT),
            (' · <span>%s</span>' % e(MESSAGES['moteur_port_occupe'])) if pe['etat'] == 'port_occupe' else '', index_moteur, boutons, journal_moteur,
            e('Désinstaller le moteur local de ce poste ? Le programme est retiré ; les modèles ne le sont que si la case est cochée.', quote=True),
            e(_go(taille_modeles)))
        return us122 + '<div class="m118-installation" id="m118-installation">%s%s%s%s%s</div>' % (titre, alerte, corps, _installer_html(desk, autre=True), _journal_html(desk))
    intro = ('<p class="m118-etat" data-m118-etat="non_installe"><strong>Moteur non installé sur ce poste.</strong> « Installer et configurer » télécharge '
             'llama-server (llama.cpp %s, licence MIT) depuis GitHub et le modèle depuis Hugging Face, contrôle leurs empreintes, range la clé au coffre, '
             'lance le moteur sur cet ordinateur et fait un essai avec une question fictive.</p>') % e(LLAMA['tag'])
    autre = ('<details class="m122-autre-moteur"><summary>Autre moteur : llama-server (avancé)</summary>%s%s</details>' % (intro, _installer_html(desk))
             if us122 else intro + _installer_html(desk))   # 5.6.122 (lot US) : Unsloth Studio d'abord ; llama-server reste possible
    return us122 + '<div class="m118-installation" id="m118-installation">%s%s%s%s</div>' % (titre, alerte, autre, _journal_html(desk))


def _installer_html(desk, autre=False):
    proposes_ = proposes(desk)
    if not proposes_:
        return ''
    choix, recaps = '', ''
    index_defaut = _index_par_defaut(desk)
    for n, (cle, office) in enumerate(proposes_):
        m = GGUF[cle]
        r = recapitulatif(desk, cle, True, index_defaut)      # cases cochées par défaut : lecture des images (et index s'il est déjà là)
        choix += '<label class="m118-case"><input type="radio" name="modele" value="%s"%s> %s %s%s</label>' % (
            e(cle, quote=True), ' checked' if n == 0 else '', e(m['nom']), e(m['quantification']), ' (proposé d’office)' if office else '')
        motifs = ''.join('<li>%s</li>' % e(message(c)) for c in r['motifs'])
        recaps += '<div class="m118-recap-modele" data-m118-recap="%s"><h4>%s</h4>%s%s</div>' % (
            e(cle, quote=True), e(m['nom']), _recap_html(r), ('<ul class="m118-motifs" role="list">%s</ul>' % motifs) if motifs else '')
    vision = GGUF[proposes_[0][0]].get('vision')
    titre = 'Installer un autre modèle' if autre else 'Installer et configurer'
    return ('<details class="m118-installer"%s><summary class="ax-btn">%s</summary>'
            '<p class="ax-muted">Récapitulatif avant de commencer : rien n’est téléchargé avant le clic sur « Installer ». Sources officielles seulement, '
            'empreintes sha256 contrôlées, fichiers rangés dans le dossier d’AxiorHub (aucune modification du système). Annulable ; reprise après une coupure.</p>'
            '%s<form class="m5-form m118-form" data-api="m56118/moteur/installer" data-reload="1">'
            '<input type="hidden" name="confirme" value="1"><fieldset><legend>Modèle</legend>%s</fieldset>'
            '<label class="m118-case"><input type="checkbox" name="vision" checked> Ajouter la lecture des images (projecteur %s, %s de plus)</label>'
            '<label class="m118-case"><input type="checkbox" name="embeddings"%s> Index de recherche sur ce moteur (%s, %s de plus)</label>'
            '<p class="ax-muted">Index de recherche : seconde instance de llama-server sur cet ordinateur ; à confier ensuite au moteur local dans « Index de recherche ».</p>'
            '<div class="m118-boutons"><button class="ax-btn" type="submit">Installer</button></div></form></details>') % (
        '' if autre else ' open', titre, recaps, choix, e(vision[0] if vision else ''), e(_go(vision[1]) if vision else ''),
        ' checked' if index_defaut else '', e(GGUF_EMBEDDINGS['fichier'][0]), e(_go(GGUF_EMBEDDINGS['fichier'][1])))


def _index_par_defaut(desk):
    """Case « Index de recherche » cochée si le modèle est déjà téléchargé et contrôlé, ou si l'index est confié au moteur local."""
    from . import moteur56118 as M
    el = elements('qwen3.5-9b', False, '', True)[-1]
    return _present(racine(desk), el)[0] == 'complet' or M.index_reglage(desk.c.get('state_dir'))['moteur'] == M.ID


def _journal_html(desk):
    lignes = journal_installation(desk)
    if not lignes:
        return ''
    return '<details class="m118-journal"><summary>Journal de l’installation</summary><pre>%s</pre></details>' % e('\n'.join(lignes))


def serveur_html(desk=None, prefix=''):
    """Serveur Ubuntu. 5.6.119 (R1) : deux installations, deux marches. Installé par le paquet .deb (services systemd, pas de conteneur) :
    Unsloth Studio installé et réglé par des boutons (``unsloth_serveur56119``), marche manuelle en secours. En conteneur : AxiorHub
    n'installe rien sur l'hôte ; marche à suivre de l'administrateur (``DOCKER-INSTALLATION.md``)."""
    if desk is not None:
        from . import unsloth_serveur56119 as U
        if U.type_installation(desk.c) == 'paquet':
            return U.section_html(desk, prefix)
    return ('<div class="m118-installation" id="m118-installation" data-m119u-type="conteneur"><h3>Installation sur le serveur Ubuntu</h3>'
            '<p class="m118-etat" data-m118-etat="serveur">AxiorHub tourne en conteneur et n’installe rien sur la machine hôte. L’administrateur du serveur '
            'choisit l’une des deux voies décrites dans DOCKER-INSTALLATION.md (« Moteur local du serveur »), puis règle ci-dessous l’adresse et la clé.</p>'
            '<ol class="m118-etapes"><li>Service ajouté à Docker Compose : image officielle de llama.cpp épinglée par empreinte '
            '(<code>ghcr.io/ggml-org/llama.cpp:server-b13004@sha256:6b0fd6310fcc703a1a28159848a4c34f4342b739c0bbe3d6ad681ed9b561faca</code>), '
            'fichier <code>docker-compose.moteur56118.yml</code>, modèle vérifié par <code>sha256sum -c</code>.</li>'
            '<li>Ou Unsloth Studio installé par son script officiel (<code>UNSLOTH_NO_TORCH=1</code>, dossier dédié <code>UNSLOTH_STUDIO_HOME</code>), '
            'en service systemd.</li>'
            '<li>Ici : type de moteur, adresse (nom du service ou adresse privée déclarée), clé, Enregistrer, puis « Essayer le moteur ».</li></ol>'
            '<p class="ax-muted">Exécution de code coupée sur le serveur : AxiorHub n’autorise que la recherche web d’Unsloth, avec le « Refuser ». Si Unsloth ne '
            'sait pas séparer recherche et code, décochez la case prévue plus bas : les deux sont alors coupés.</p></div>')


def carte_guide(desk, env, prefix, admin=False):
    """Configuration du premier démarrage (étape « IA ») : état et lien vers « Installer et configurer » (aucun formulaire en double)."""
    from . import moteur56118 as M
    from . import pilote_moteur56118 as P
    if M.version_installation(desk.c) == 'serveur':
        from .unsloth_serveur56119 import type_installation
        texte = ('Sur le serveur installé par paquet, Unsloth Studio s’installe et se règle par des boutons dans Paramètres › IA.'
                 if type_installation(desk.c) == 'paquet' else
                 'Sur le serveur, le moteur local se règle dans Paramètres › IA après l’installation décrite dans DOCKER-INSTALLATION.md.')
    elif P.installation(desk.c['state_dir']):
        texte = 'Moteur local installé sur ce poste (%s).' % ('Unsloth Studio' if P.famille(desk.c['state_dir']) == 'unsloth' else 'llama-server')
    else:
        from .unsloth_poste56122 import moteur_par_defaut   # 5.6.122 (lot US) : Unsloth Studio par défaut, Ollama au choix
        texte = ('Moteur local par défaut : Unsloth Studio, installé par l’administrateur avec le script officiel d’Unsloth (empreinte montrée avant '
                 'l’installation, outils coupés) et un modèle Qwen vérifié. Ollama reste disponible à la place.'
                 if moteur_par_defaut(desk) == 'unsloth' else
                 'Votre cabinet travaille avec Ollama et le garde ; Unsloth Studio peut être installé quand vous le souhaitez.')
    lien = ('<p><a class="g5631-open" href="%s">Installer et configurer le moteur local</a></p>' % e(prefix + '/parametres?rubrique=ia#moteur56118', quote=True)) if admin else ''
    return '<section class="g5631-sub m118-guide"><h3>Moteur local compatible OpenAI</h3><p>%s</p>%s</section>' % (e(texte), lien)

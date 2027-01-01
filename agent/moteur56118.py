"""5.6.118 (lot E, points E1, E3, E4 et E5) : moteur local compatible OpenAI, à côté d'Ollama.

Décision 11 de l'avocat : sur les postes Windows et macOS, le moteur local est ``llama-server`` (llama.cpp officiel, MIT) avec les modèles
GGUF d'Unsloth ; Unsloth Studio reste proposé sur le serveur Ubuntu. Les deux parlent l'API compatible OpenAI (``/v1/models``,
``/v1/chat/completions``, ``/v1/embeddings``, clé « Bearer » : ``--api-key`` pour llama-server, ``sk-unsloth-…`` pour Unsloth).

**E1. Une connexion de plus, pas un second mécanisme.**
- Une seule connexion, identifiant ``moteur_local``, type ``openai_local``, rangée comme les autres (réglage ``ai:provider:moteur_local``,
  relu par ``ai_gateway.load_runtime_settings``) ; clé au coffre (``ai_gateway.save_secret_version``), jamais en clair dans la configuration,
  la base, le journal d'audit ni une page.
- « Local » seulement pour une adresse de bouclage, ou une adresse privée (plages privées, nom ``….local``, nom de service) DÉCLARÉE par
  l'administrateur ; ``http`` n'est admis que pour ces adresses. Une adresse publique n'est pas un moteur local : elle se déclare comme
  fournisseur externe (Paramètres › Connexions), soumis à la politique de sortie. ``est_local`` est le seul juge ; les contrôles qui
  disaient « seul Ollama est local » (``data_policy5689``, ``policy567``, ``politique5682``, ``choix_modele56109``, ``vision56106``,
  ``echanges56118``, ``model``) l'appellent.
- Ollama reste inchangé. Le choix du moteur se fait par fonction dans le tableau existant « Modèles locaux et routage »
  (``choix_modele56109``), et par rôle depuis la section de ce module (« Appliquer à un rôle » = une ligne de ce tableau par fonction du
  rôle). Rapide, complexe et contrôle peuvent passer sur ce moteur ; le navigateur supervisé aussi depuis le 2026-12-06 (décision de
  l'avocat), sous le verrou de ``navigateur56109`` (profil, empreinte du fichier GGUF chargé, aucun outil) ; un modèle de la même famille que
  qwen3.5:9b peut reprendre la qualification d'Ollama sur décision de l'administrateur (« qualifié par équivalence »). L'essai vérifie chaque fonction (conversation, sortie JSON, vision, embeddings) ;
  ce que le moteur ne sait pas faire reste sur Ollama, et l'écran le dit. Index de recherche dans les documents (décision du 2026-12-06) :
  réglage « Index de recherche : Ollama | moteur local » (``enregistrer_index``, après un essai réussi des embeddings) ; les vecteurs du
  moteur sont rangés sous ``moteur_local/<modèle>`` (``rag.modele_effectif``), recalculés en tâche de fond, ceux d'Ollama conservés.

**E3. Modèles proposés selon la version (poste / serveur) et la classe de machine** déjà calculée par ``ia_locale56108`` ; un modèle qui ne
tient pas n'est pas proposé. Profil de chaque modèle installé : fichier exact et empreinte (relevés par l'installation, E2), quantification,
version du moteur, contexte testé, date. Aucun chiffre de performance n'est annoncé.

**E4. Outils intégrés d'Unsloth** (recherche web, exécution de code ; llama-server n'en a pas : aucune notification pour lui).
- Décision 4 : « Refuser » de 3 secondes affiché AVANT l'envoi, une fois par conversation ; le premier choix vaut pour toute la conversation
  (table ``moteur56118_outils_conversation``, premier choix gardé). Sans notification vue (demande automatique, autre écran, API), les outils
  sont coupés : personne n'a pu refuser.
- Décision 5 : coupés d'office, sans notification, en mode local strict, sur un dossier confidentiel (dossier exclu des envois externes ou
  réservé) et pour une correspondance entre avocats (``confidentiel5664``) ; réglage « Toujours refuser les outils d'Unsloth ».
- Décision 6 : sur le serveur, exécution de code coupée (``enabled_tools: ['web_search']``) ; si l'administrateur indique qu'Unsloth ne sait
  pas séparer les deux, les deux sont coupés sur le serveur. Sur le poste, recherche web et code restent actifs.
- Sécurité (lot F3) : une pièce piégée signalée par ``bouclier5659`` (alerte transmise au modèle) coupe les outils pour l'appel, et seules
  les réponses de l'assistant (étape « chat ») peuvent les utiliser ; les traitements internes (résumés, contrôles) ne les ont jamais.
- Décision 7 : chaque recherche web observée dans la réponse d'Unsloth est inscrite (date, dossier, poste) sans le texte de la requête ; le
  texte seulement si l'administrateur l'active. Une recherche faite pendant une mission est aussi un échange de la mission
  (``echanges56118.recherche_web_unsloth``).
- ``enable_tools: false`` ne coupe que les outils propres à Unsloth : les résultats des sources juridiques (MCP) appelées par AxiorHub sont
  déjà dans les messages et partent tels quels (E5).

**Points d'accroche pour E2** : ``etat_installation`` (« non installé » tant qu'aucune connexion n'est réglée), ``noter_installation``
(adresse, clé, version, modèles et profils écrits par l'installeur), ``noter_profil`` (fichier exact et empreinte sha256). L'installation et
le pilotage de llama-server sont dans ``installation_moteur56118`` et ``pilote_moteur56118`` (volet 2) ; rien n'est installé ni lancé ici.

Aucune écriture pendant une lecture ; tables créées à la première écriture. Aucun appel réseau à l'affichage d'une page.
"""
from contextlib import contextmanager
import contextvars
from datetime import datetime, timezone
from html import escape as e
import ipaddress
import json
from pathlib import Path
import re
import socket
import sqlite3
from urllib.parse import urlsplit

from .common import HTTP, Stop

TYPE = 'openai_local'
ID = 'moteur_local'
CLE_FOURNISSEUR = 'ai:provider:' + ID
CLE_REGLAGES = 'moteur56118:reglages'
CLE_PROFILS = 'moteur56118:profils'
# Index de recherche dans les documents (décision de l'avocat du 2026-12-06) : Ollama ou ce moteur, réglage de l'administrateur.
CLE_INDEX = 'moteur56118:index'
PREFIXE_INDEX = 'moteur_local/'      # nom des vecteurs de ce moteur : jamais confondu avec un modèle d'Ollama (aucun mélange de vecteurs)
INDEX_MOTEURS = {'ollama': 'Ollama', 'moteur_local': 'Moteur local'}
PREFIXE = 'm56118/moteur/'
LECTURES = ('etat', 'conversation', 'installation')
ECRITURES = ('enregistrer', 'essai', 'role', 'reglages', 'index',
             'installer', 'annuler', 'desinstaller', 'demarrer', 'arreter', 'redemarrer')   # E2 (volet 2) : ``installation_moteur56118``
ROLES_LECTURE_CONVERSATION = ('administrateur', 'avocat', 'assistant')
ADRESSE_DEFAUT = 'http://127.0.0.1:8888'
MAX_POST = 16_000
FAMILLES = {'llama_server': 'llama-server (llama.cpp)', 'unsloth': 'Unsloth Studio', 'autre': 'Autre serveur compatible OpenAI'}
FAMILLE_DEFAUT = {'poste': 'llama_server', 'serveur': 'unsloth'}
REFLEXIONS = {'desactivee': 'Désactivée (réponses directes)', 'activee': 'Activée'}
OUTILS_UNSLOTH = ('web_search', 'python', 'terminal')
NOM_RX = re.compile(r'^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*$')
MODELE_RX = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.:/@+-]{0,159}$')
QUANT_RX = re.compile(r'(?i)(?<![A-Za-z0-9])(UD-[A-Z0-9_]+|IQ\d_[A-Z]+|Q\d_K_[SMLX]{1,2}|Q\d_K|Q\d_\d|BF16|F16|F32)(?![A-Za-z0-9])')
ROLES = (('rapide', 'fast', 'Rapide (tri, pièces jointes, voix)'), ('complexe', 'complex', 'Complexe (rédaction, analyse, assistant)'),
         ('controle', 'control', 'Contrôle indépendant'))
QUESTION_ESSAI = 'Question d’essai fictive : en une phrase, qu’est-ce qu’une mise en demeure ?'
TEXTE_EMBED = 'Essai fictif de recherche : bail commercial du dossier DOS-001.'
# image PNG 2 × 2 pixels gris, fictive (essai de la vision, aucune pièce du cabinet)
PNG_ESSAI = ('iVBORw0KGgoAAAANSUhEUgAAAAIAAAACCAAAAABX3VL4AAAADklEQVR4nGNgYGBgYAAAAAUAAXpeqz8AAAAASUVORK5CYII=')

# E3 (cahier, tableau E3) : modèles proposés. Tailles exactes des fichiers figés par l'installation (``installation_moteur56118.GGUF`` :
# révision, fichier, taille et sha256 relevés sur Hugging Face le 2026-12-06), jamais devinés ici. Aucun chiffre de performance.
MODELES = {
    'qwen3.5-9b': {'nom': 'Qwen3.5-9B', 'depot': 'unsloth/Qwen3.5-9B-GGUF', 'licence': 'Apache-2.0', 'quantification': 'Q4_K_M',
                   'telechargement': '5,68 Go (un fichier)', 'memoire_go': 8, 'remarque': ''},
    'qwen4-35b-a3b': {'nom': 'Qwen4-35B-A3B', 'depot': 'unsloth/Qwen4-35B-A3B-GGUF', 'licence': 'Apache-2.0', 'quantification': 'UD-Q4_K_M',
                      'telechargement': '35,18 Go (deux fichiers, dont la table engram de 11,52 Go)', 'memoire_go': 25,
                      'remarque': 'llama.cpp récent exigé (Qwen4 pris en charge depuis le 2026-12-03)'},
    # 5.6.127 (D2) : modèle par défaut du poste standard ; mesuré au cabinet : 48/50 sur les cas fictifs, 22-25 jetons/s avec moins de 8 Go
    # de carte graphique et les experts en mémoire vive.
    'gemma4-26b-a4b': {'nom': 'Gemma 4 26B A4B', 'depot': 'unsloth/gemma-4-26B-A4B-it-GGUF', 'licence': 'Apache-2.0', 'quantification': 'UD-Q4_K_XL',
                       'telechargement': '17,01 Go (un fichier)', 'memoire_go': 24,
                       'remarque': 'modèle par défaut du poste standard : carte de 8 Go et 32 Go de mémoire vive suffisent (experts en mémoire vive)'},
    'gemma4-e2b': {'nom': 'Gemma 4 E2B', 'depot': 'unsloth/gemma-4-E2B-it-GGUF', 'licence': 'Apache-2.0', 'quantification': 'UD-Q4_K_XL',
                   'telechargement': '3,18 Go (un fichier)', 'memoire_go': 6,
                   'remarque': 'poste sans carte graphique : tourne sur le processeur'},
    # 5.6.134 (décision de l'avocat du 28 décembre 2026) : plus de 16 Go de cartes, Muse pour tout ; ce moteur ne garde qu'une IA en mémoire.
    'muse-glimmer-1.5-30b': {'nom': 'Muse Glimmer 1.5 30B', 'depot': 'unsloth/Muse-Glimmer-1.5-30B-GGUF', 'licence': 'Apache-2.0', 'quantification': 'UD-Q4_K_XL',
                             'telechargement': '15,69 Go (un fichier)', 'memoire_go': 20,
                             'remarque': 'cartes graphiques de plus de 16 Go au total ; réfléchit avant chaque réponse'},
}
SEUIL_FORT_GO = 32            # « ≈ 32 Go de mémoire ou plus » (cahier, tableau E3) ; seuil exact à mesurer pendant le développement

MESSAGES = {
    'introuvable': 'Élément introuvable.',
    'role_insuffisant': 'Seul l’administrateur règle le moteur local.',
    'requete_trop_longue': 'Demande trop longue.',
    'version_perimee': 'Le réglage a changé entre-temps : rechargez la page. Rien n’a été modifié.',
    'moteur_adresse_invalide': 'Adresse invalide : http(s)://hôte:port, sans identifiant, chemin ni paramètre.',
    'moteur_adresse_publique': 'Adresse publique : ce n’est pas un moteur local. Déclarez-la comme fournisseur externe (Paramètres › Connexions), soumis à la politique de sortie.',
    'moteur_adresse_privee_non_declaree': 'Adresse du réseau privé non déclarée : ajoutez cet hôte à « Adresses privées déclarées » pour qu’il soit traité comme local.',
    'moteur_hote_declare_invalide': 'Adresse privée déclarée invalide : une IP d’une plage privée, un nom ….local ou un nom de service, jamais une adresse publique.',
    'moteur_famille_invalide': 'Type de moteur inconnu.',
    'moteur_modele_invalide': 'Nom de modèle invalide.',
    'moteur_reflexion_invalide': 'Réglage de la réflexion inconnu.',
    'moteur_cle_invalide': 'Clé d’accès invalide (8 à 4 096 caractères, sur une ligne).',
    'moteur_non_regle': 'Le moteur local n’est pas encore réglé : indiquez son adresse et enregistrez.',
    'moteur_local_inactif': 'Le moteur local est désactivé : activez-le dans Paramètres › IA.',
    'moteur_local_injoignable': 'Le moteur local ne répond pas à cette adresse (est-il lancé ?).',
    'moteur_local_cle_refusee': 'Clé d’accès refusée par le moteur local.',
    'moteur_local_modele_absent': 'Modèle introuvable sur le moteur local.',
    'moteur_local_reponse_invalide': 'Réponse inattendue du moteur local.',
    'moteur_local_adresse_non_locale': 'L’adresse du moteur local n’est plus locale : rien n’a été envoyé.',
    'moteur_role_invalide': 'Rôle inconnu.',
    'moteur_role_navigateur': 'Le navigateur supervisé reste sur Ollama : son modèle est qualifié par l’empreinte du modèle Ollama.',
    'moteur_choix_invalide': 'Choix inconnu.',
    'navigateur_moteur_local_non_qualifie': 'Le navigateur supervisé reste sur Ollama : le moteur local n’est pas qualifié pour lui.',
    'choix_modele_non_installe_moteur': 'Ce modèle n’est pas dans la liste du moteur local (dernier essai) : essayez le moteur, puis choisissez un modèle de la liste.',
    'choix_modele_liste_moteur_inconnue': 'Liste des modèles du moteur local inconnue : lancez « Essayer le moteur » avant de fixer un modèle.',
    'moteur_index_invalide': 'Index de recherche inconnu : Ollama ou moteur local.',
    'moteur_index_essai_requis': 'Le moteur local ne calcule l’index de recherche qu’après un essai réussi des embeddings : lancez « Essayer le moteur ».',
    'moteur_index_poste_sans_instance': 'Sur ce poste, installez d’abord l’index de recherche (case « Index de recherche sur ce moteur » de l’installation), puis lancez « Essayer le moteur ».',
}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'version_perimee': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large',
           'moteur_installation_en_cours': '409 Conflict', 'moteur_operation_en_cours': '409 Conflict'}
MOTIFS_OUTILS = {
    'local_strict': 'mode local strict',
    'toujours_refuser': 'réglage « Toujours refuser les outils d’Unsloth »',
    'tache_interne': 'traitement interne (seules les réponses de l’assistant peuvent utiliser les outils)',
    'sans_notification': 'aucune notification vue pour cette demande',
    'refuse': 'refusés pour cette conversation',
    'dossier_confidentiel': 'dossier confidentiel',
    'dossier_outils_coupes': 'demande sur un dossier : outils coupés par défaut (décision du cabinet du 2026-12-15)',
    'correspondance_entre_avocats': 'correspondance entre avocats',
    'piece_suspecte': 'pièce suspecte signalée par le contrôle des sources',
    'serveur_sans_separation': 'serveur : recherche et code non séparables',
}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS moteur56118_outils_conversation(fil TEXT PRIMARY KEY, choix TEXT NOT NULL, par TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS moteur56118_recherches(id INTEGER PRIMARY KEY, le TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', poste TEXT NOT NULL DEFAULT '',
  fil TEXT NOT NULL DEFAULT '', mission TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL DEFAULT '');
'''
TABLES = ('moteur56118_outils_conversation', 'moteur56118_recherches')
# Réversibilité (``export5688.MODULES_DECLARANTS``) : le journal des recherches web est une trace du dossier ; les choix par conversation sont
# un état technique de l'interface.
EXPORT = (('gouvernance', 'recherches_web_du_moteur_local', 'moteur56118_recherches', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (('moteur56118_outils_conversation', 'Choix « Refuser » des outils du moteur local par conversation : état technique de l’interface, sans contenu propre au cabinet.'),)

_CONVERSATION = contextvars.ContextVar('moteur56118_conversation', default=None)


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:   # E2 (volet 2) : messages de l'installation et du pilotage de llama-server
        from .installation_moteur56118 import MESSAGES as INSTALLATION
        if code in INSTALLATION:
            return INSTALLATION[code]
    except ImportError:
        pass
    try:   # 5.6.118 (2026-12-06) : navigateur supervisé réglé depuis « Moteur par rôle »
        from .navigateur56109 import MESSAGES as NAVIGATEUR
        if code in NAVIGATEUR:
            return NAVIGATEUR[code]
    except ImportError:
        pass
    try:
        from .web import REASONS
        return REASONS.get(code) or code.replace('_', ' ')
    except Exception:   # noqa: BLE001
        return code.replace('_', ' ')


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


# ================================================================================================ adresses (E1)
def _hote(url):
    try:
        return (urlsplit(str(url or '')).hostname or '').lower().rstrip('.')
    except ValueError:
        return ''


def _ip(hote):
    try:
        ip = ipaddress.ip_address(hote)
    except ValueError:
        return None
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip


def bouclage(hote):
    if hote == 'localhost':
        return True
    ip = _ip(hote)
    return bool(ip is not None and ip.is_loopback)


def _prive(hote):
    """Hôte du réseau du cabinet : IP d'une plage privée ou de lien local, nom ``….local`` ou nom de service sans point."""
    ip = _ip(hote)
    if ip is not None:
        return (ip.is_private or ip.is_link_local) and not ip.is_loopback and not ip.is_unspecified and not ip.is_multicast
    return bool(NOM_RX.match(hote or '')) and (hote.endswith('.local') or '.' not in hote)


def normaliser_hotes(valeur):
    """« Adresses privées déclarées » : une par ligne (ou séparées par des virgules) ; une adresse publique est refusée."""
    if isinstance(valeur, (list, tuple)):
        brut = [str(x) for x in valeur]
    else:
        brut = re.split(r'[\s,;]+', str(valeur or ''))
    out = []
    for h in brut:
        h = h.strip().lower().rstrip('.')
        if not h:
            continue
        if h.startswith('[') and h.endswith(']'):
            h = h[1:-1]
        if len(h) > 120 or not _prive(h):
            raise Stop('moteur_hote_declare_invalide')
        if h not in out:
            out.append(h)
    if len(out) > 20:
        raise Stop('moteur_hote_declare_invalide')
    return out


def adresse_locale(url, declares=()):
    """Vrai pour une adresse de bouclage, ou une adresse privée déclarée par l'administrateur. Jamais d'exception."""
    hote = _hote(url)
    if not hote:
        return False
    if bouclage(hote):
        return True
    return hote in {str(x).lower() for x in (declares or ())} and _prive(hote)


def verifier_adresse(url, declares=()):
    """Adresse saisie : normalisée (``scheme://hôte:port``, sans ``/v1``) ; refus motivé sinon (publique, privée non déclarée)."""
    texte = str(url or '').strip() or ADRESSE_DEFAUT
    if '://' not in texte:
        texte = 'http://' + texte
    try:
        parts = urlsplit(texte)
        port = parts.port
    except ValueError:
        raise Stop('moteur_adresse_invalide') from None
    chemin = parts.path.rstrip('/')
    if (parts.scheme not in ('http', 'https') or parts.username or parts.password or parts.query or parts.fragment or chemin not in ('', '/v1')
            or not parts.hostname or len(texte) > 300):
        raise Stop('moteur_adresse_invalide')
    hote = parts.hostname.lower().rstrip('.')
    if not bouclage(hote):
        if not _prive(hote):
            raise Stop('moteur_adresse_publique')
        if hote not in {str(x).lower() for x in (declares or ())}:
            raise Stop('moteur_adresse_privee_non_declaree')
    ip = _ip(hote)
    hote_txt = ('[%s]' % ip if ip is not None and ip.version == 6 else hote)
    return '%s://%s:%d' % (parts.scheme, hote_txt, port or (443 if parts.scheme == 'https' else 80))


def est_local(cfg):
    """Seul juge du caractère local d'une connexion : Ollama, ou le moteur local à une adresse locale (bouclage ou privée déclarée)."""
    cfg = cfg if isinstance(cfg, dict) else {}
    kind = str(cfg.get('provider_type') or cfg.get('type') or 'ollama')
    if kind == 'ollama':
        return True
    if kind != TYPE:
        return False
    return adresse_locale(cfg.get('url'), cfg.get('hotes_declares') or ())


def est_moteur(cfg):
    cfg = cfg if isinstance(cfg, dict) else {}
    return str(cfg.get('provider_type') or cfg.get('type') or '') == TYPE


def type_politique(cfg):
    """Type vu par les politiques : ``ollama`` (local) pour le moteur local à une adresse locale, le type réel sinon."""
    cfg = cfg if isinstance(cfg, dict) else {}
    kind = str(cfg.get('provider_type') or cfg.get('type') or 'ollama')
    return 'ollama' if kind == TYPE and est_local(cfg) else kind


# ================================================================================================ lecture des réglages
def _lire_setting(state_dir, cle):
    """Valeur fraîche de la base (un travailleur suit un changement sans redémarrer) ; None si absente ou illisible. Lecture seule."""
    path = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not state_dir or not path.is_file():
        return None
    try:
        db = sqlite3.connect('file:%s?mode=ro' % path.as_posix(), uri=True, timeout=5)
        try:
            row = db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
        finally:
            db.close()
        return json.loads(row[0]) if row else None
    except (sqlite3.Error, TypeError, ValueError):
        return None


def fournisseur(config):
    """Connexion du moteur local telle que le registre la voit (``ai_gateway.provider_registry``), ou None."""
    from .ai_gateway import provider_registry
    item = provider_registry(config or {}).get(ID)
    return item if isinstance(item, dict) and item.get('type') == TYPE else None


def reglages(state_dir):
    brut = _lire_setting(state_dir, CLE_REGLAGES)
    brut = brut if isinstance(brut, dict) else {}
    return {'toujours_refuser': brut.get('toujours_refuser') is True, 'journal_texte': brut.get('journal_texte') is True,
            'separation_outils': brut.get('separation_outils') is not False, 'version': int(brut.get('version') or 0),
            'outils_sur_dossiers': brut.get('outils_sur_dossiers') is True}   # 5.6.122 (lot US) : coupés par défaut sur les dossiers


def version_installation(config=None):
    """« poste » (Windows, macOS, Ubuntu poste) ou « serveur » ; réglable pour les essais (``moteur56118_version``)."""
    force = str((config or {}).get('moteur56118_version') or '')
    if force in ('poste', 'serveur'):
        return force
    try:
        from .maj5661 import platform
        return 'serveur' if platform() == 'serveur' else 'poste'
    except Exception:   # noqa: BLE001
        return 'poste'


def etat_installation(desk):
    """Point d'accroche E2 : « non_installe » tant qu'aucune connexion n'est réglée ; « regle » ; « actif » (activée et essayée)."""
    f = fournisseur(desk.c)
    if not f:
        return 'non_installe'
    if f.get('enabled') and (f.get('essai') or {}).get('le'):
        return 'actif'
    return 'regle'


# ================================================================================================ client HTTP (bouclage ou réseau privé déclaré)
def client(cfg, timeout=None):
    """Client du moteur : ``HTTP(local_only=True)`` (aucune garde de sortie, aucune adresse publique), clé « Bearer » lue au coffre."""
    if not est_local(cfg):
        raise Stop('moteur_local_adresse_non_locale')
    url = str(cfg.get('url') or ADRESSE_DEFAUT).rstrip('/')
    if url.endswith('/v1'):
        url = url[:-3]
    http = HTTP(url, local_only=True, timeout=timeout or int(cfg.get('timeout_seconds') or 240), local_hosts=tuple(cfg.get('hotes_declares') or ()))
    secret = str(cfg.get('secret_file') or '')
    if secret:
        from .common import read_secret
        http.headers['Authorization'] = 'Bearer ' + read_secret(secret)
    return http


def traduire(error):
    code = str(error).split(':')[0]
    if code == 'http_401' or code == 'http_403':
        return Stop('moteur_local_cle_refusee')
    if code == 'http_404':
        return Stop('moteur_local_modele_absent')
    if code == 'delai_http_depasse':
        return Stop('generation_ia_delai_depasse')
    if code == 'connexion_http_indisponible':
        return Stop('moteur_local_injoignable')
    if code == 'json_http_invalide':
        return Stop('moteur_local_reponse_invalide')
    return error


def lister_modeles(cfg, http=None):
    try:
        data = (http or client(cfg, 10)).json('GET', '/v1/models')
    except Stop as error:
        raise traduire(error) from None
    rows = data.get('data') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        raise Stop('moteur_local_reponse_invalide')
    out = []
    for r in rows[:100]:
        if isinstance(r, dict) and MODELE_RX.match(str(r.get('id') or '')):
            meta = r.get('meta') if isinstance(r.get('meta'), dict) else {}
            out.append({'id': str(r['id']), 'contexte_entrainement': meta.get('n_ctx_train') if isinstance(meta.get('n_ctx_train'), int) else None})
    return out


# ================================================================================================ appel du modèle (``Model``)
def ouvrir(model, cfg):
    """``Model.__init__`` : adresse locale exigée, client prêt, capacités relevées par l'essai ; contrôle de connexion seul : liste des modèles."""
    if not cfg.get('enabled', True):
        raise Stop('moteur_local_inactif')
    model.http = client(cfg)
    fonctions = (cfg.get('essai') or {}).get('fonctions') or {}
    model.capabilities = ['completion'] + (['vision'] if fonctions.get('vision') else [])
    contexte = (cfg.get('essai') or {}).get('contexte')
    model.context_limit = int(contexte) if isinstance(contexte, int) and contexte > 0 else None
    if cfg.get('diagnostic5682'):
        lister_modeles(cfg, model.http)


def _reflexion(cfg, req, mission=False):
    active = str(cfg.get('reflexion') or 'desactivee') == 'activee'
    if mission and not active and not cfg.get('browser_pin109'):   # 5.6.122 : « Réfléchir » demandé pour cette mission (jamais pour l'essai)
        from .forcages56119 import reflexion_imposee
        active = reflexion_imposee(cfg.get('purpose') or 'assistant')
    from .modeles134 import TOUJOURS_REFLECHIT, actif
    reglage = None if cfg.get('browser_pin109') else actif()        # 5.6.134 : travail complet : réflexion et effort propres au modèle, pour cet appel seulement
    if reglage is not None:
        active = reglage['reflechir']
        if active and reglage.get('effort'):
            req['reasoning_effort'] = reglage['effort']
    req['chat_template_kwargs'] = {'enable_thinking': active}       # llama-server (gabarit Qwen) et Unsloth
    if str(cfg.get('famille') or '') == 'unsloth':
        req['enable_thinking'] = active                             # paramètre propre à Unsloth Studio (E6)
    elif not active and not cfg.get('browser_pin109') and TOUJOURS_REFLECHIT.search(str(cfg.get('model') or '')):
        req['reasoning_effort'] = 'low'
    return active, reglage


def _avocats(messages):
    """Une source du message est-elle une correspondance entre avocats ? (règle de ``confidentiel5664``)."""
    from .confidentiel5664 import TEXT_RX, entry_is_confidential

    def parcourir(v, n=0):
        if n > 8:
            return False
        if isinstance(v, dict):
            if ('excerpt' in v or 'path' in v or v.get('correspondance_confidentielle')) and entry_is_confidential(v):
                return True
            return any(parcourir(x, n + 1) for x in v.values())
        if isinstance(v, list):
            return any(parcourir(x, n + 1) for x in v[:400])
        return False
    for m in messages or ():
        if not isinstance(m, dict) or m.get('role') == 'system':
            continue
        texte = m.get('content') if isinstance(m.get('content'), str) else ''
        try:
            if parcourir(json.loads(texte)):
                return True
        except (ValueError, TypeError):
            if TEXT_RX.search(texte[:20000]):
                return True
    return False


def dossier_confidentiel(config, dossier):
    """Dossier exclu des envois externes (mode mixte) ou réservé à des comptes ; contrôle illisible : confidentiel (jamais plus large)."""
    if not dossier:
        return False
    try:
        from .hybrid400 import policy as hybrid_policy
        if str(dossier) in set(hybrid_policy(config or {}).get('excluded_matters') or ()):
            return True
        from .membres5650 import load
        return str(dossier) in (load((config or {}).get('state_dir')).get('reserves') or {})
    except Exception:   # noqa: BLE001
        return True


def _strict(state_dir):
    try:
        from . import data_policy5689
        return data_policy5689.charger(state_dir)['mode'] == 'local_strict'
    except Exception:   # noqa: BLE001 — politique illisible : comme local strict
        return True


def decision_outils(cfg, messages, stage=''):
    """Décision E4 pour CET appel : ``{'unsloth': bool, 'actifs': bool, 'outils': [...], 'motif': code}``. llama-server et les autres
    moteurs n'ont pas d'outils intégrés : rien n'est envoyé pour eux."""
    if str(cfg.get('famille') or '') != 'unsloth':
        return {'unsloth': False, 'actifs': False, 'outils': [], 'motif': ''}
    policy_config = cfg.get('external_policy_config') if isinstance(cfg.get('external_policy_config'), dict) else {}
    state_dir = cfg.get('state_dir') or policy_config.get('state_dir')
    config = policy_config or {'state_dir': state_dir}
    r = reglages(state_dir)
    serveur = version_installation(config) == 'serveur'
    ctx = _CONVERSATION.get()
    motif = ''
    if _strict(state_dir):
        motif = 'local_strict'
    elif r['toujours_refuser']:
        motif = 'toujours_refuser'
    elif stage != 'chat':
        motif = 'tache_interne'
    elif ctx and ctx.get('dossier') and not r['outils_sur_dossiers']:   # 5.6.122 (lot US) : outils coupés par défaut sur les dossiers
        motif = 'dossier_outils_coupes'
    elif not ctx or ctx.get('choix') != 'accepte':
        motif = 'refuse' if ctx and ctx.get('choix') == 'refuse' else 'sans_notification'
    elif dossier_confidentiel(config, ctx.get('dossier')):
        motif = 'dossier_confidentiel'
    elif _avocats(messages):
        motif = 'correspondance_entre_avocats'
    elif any(isinstance(m, dict) and m.get('role') == 'system' and str(m.get('content') or '').startswith(_alerte()) for m in messages or ()):
        motif = 'piece_suspecte'
    elif serveur and not r['separation_outils']:
        motif = 'serveur_sans_separation'
    if motif:
        return {'unsloth': True, 'actifs': False, 'outils': [], 'motif': motif}
    return {'unsloth': True, 'actifs': True, 'outils': ['web_search'] if serveur else list(OUTILS_UNSLOTH), 'motif': ''}


def _alerte():
    from .bouclier5659 import ALERT_HEAD
    return ALERT_HEAD


def options_outils(req, decision):
    """Champs de la requête Unsloth : ``enable_tools`` toujours explicite ; ``enabled_tools`` sépare recherche web et code."""
    if not decision.get('unsloth'):
        return req
    req['enable_tools'] = bool(decision['actifs'])
    if decision['actifs']:
        req['enabled_tools'] = list(decision['outils'])
    return req


def completer(model, messages, temperature, max_tokens, json_schema):
    """``Model._feuille`` pour le moteur local : même circuit en amont (politique des données, bouclier, socle de valeurs, compétences),
    aucune pseudonymisation (rien ne quitte le cabinet), aucun budget. Rend le texte de la réponse."""
    cfg = model.cfg
    nav = bool(cfg.get('browser_pin109'))    # 5.6.118 (2026-12-06) : navigateur supervisé sur ce moteur, sous le verrou de navigateur56109
    if not est_local(cfg):
        raise Stop('moteur_local_adresse_non_locale')
    limite = getattr(model, 'context_limit', None)
    estime = len(json.dumps(messages, ensure_ascii=False)) // 3
    if limite and estime + int(max_tokens) > limite - 256:
        raise Stop('contexte_ia_insuffisant')
    req = {'model': cfg['model'], 'messages': messages, 'stream': False, 'max_tokens': int(max_tokens),
           'temperature': max(0.0, min(float(temperature or 0), 2.0))}
    if json_schema is not None:
        req['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'axiorhub_result', 'schema': json_schema}}
    reflechit, reglage134 = _reflexion(cfg, req, mission=not nav)
    if reglage134 is not None:
        req['temperature'] = max(0.0, min(float(reglage134.get('temperature') or 0) if reflechit else float(temperature or 0), 2.0))
    if not nav and (reflechit or req.get('reasoning_effort')):
        # 5.6.122 : la réflexion consomme max_tokens : budget relevé dans la place restante (fenêtre connue). 5.6.134 : aussi quand elle est toujours activée
        from .forcages56119 import reserve_reflexion
        req['max_tokens'] = int(max_tokens) + reserve_reflexion(((reglage134 or {}).get('reserve') or max_tokens) if reflechit else 0, (limite - 256 - estime - int(max_tokens)) if limite else None)
    from .vision56106 import monter as _monter56106
    _monter56106(model, req)
    if nav:      # profil du navigateur transmis tel quel ; aucun outil d'Unsloth ; requête finale contrôlée avant l'envoi
        from . import navigateur56109 as _nav
        req.update(_nav.options_requete_locale(cfg))
        decision = {'unsloth': str(cfg.get('famille') or '') == 'unsloth', 'actifs': False, 'outils': [], 'motif': 'navigateur'}
        options_outils(req, decision)
        req.pop('enabled_tools', None)
        _nav.verifier_local(model, req)
    else:
        decision = decision_outils(cfg, messages, str(getattr(model, 'stage5689', '') or ''))
        options_outils(req, decision)
    model.last_options = {k: req[k] for k in ('temperature', 'max_tokens', 'enable_tools', 'enabled_tools', 'chat_template_kwargs', 'enable_thinking', 'reasoning_effort') if k in req}
    model.decision_outils56118 = decision
    from .ecriture134 import brancher as _brancher134
    if _brancher134(model.http) is not None and not nav and not decision.get('actifs'):      # 5.6.134 (J134-25) : réponse affichée au fil de l'écriture
        req.update({'stream': True, 'stream_options': {'include_usage': True}})
    from .repartiteur56127 import reveiller as _reveiller56127
    _reveiller56127(cfg.get('state_dir'))   # 5.6.127 (lot RP) : moteur mis en veille par le répartiteur → relancé avant l'appel
    from .arret5643 import interruptible
    from .modeles134 import DELAI_LONG
    try:
        if reglage134 is not None and hasattr(model.http, 'timeout'):      # réponse rendue d'un bloc : un quart d'heure de silence est normal ici
            attente, model.http.timeout = model.http.timeout, max(float(model.http.timeout or 0), DELAI_LONG)
            try:
                result = interruptible(lambda: model.http.json('POST', '/v1/chat/completions', req), cfg)
            finally:
                model.http.timeout = attente
        else:
            result = interruptible(lambda: model.http.json('POST', '/v1/chat/completions', req), cfg)
    except Stop as error:
        raise traduire(error) from None
    try:
        choice = result['choices'][0]
        msg = choice['message']
        content = msg.get('content')
        finish = choice.get('finish_reason')
    except (KeyError, IndexError, TypeError, AttributeError):
        raise Stop('moteur_local_reponse_invalide') from None
    recherches = recherches_de(result) if decision.get('actifs') else []
    appels = msg.get('tool_calls') if isinstance(msg.get('tool_calls'), list) else []
    if appels and not (decision.get('actifs') and all(_nom_outil(a) in decision['outils'] for a in appels) and isinstance(content, str) and content.strip()):
        raise Stop('appel_outil_ia_refuse')     # un outil demandé au client (ou un outil intégré non autorisé) n'est jamais exécuté
    if recherches:
        noter_recherches(cfg, recherches)
    if finish in ('length', 'max_tokens'):
        raise Stop('generation_ia_incomplete')
    if isinstance(content, list):
        content = ''.join(str(x.get('text') or '') if isinstance(x, dict) else str(x) for x in content)
    content = re.sub(r'(?s)^\s*<think>.*?</think>\s*', '', str(content or ''))
    if json_schema is not None and content:
        content = re.sub(r'^```(?:json)?\s*|\s*```$', '', content.strip())
    usage = result.get('usage') if isinstance(result.get('usage'), dict) else {}
    try:
        from .traces5694 import jetons
        if isinstance(usage.get('prompt_tokens'), int) and isinstance(usage.get('completion_tokens'), int):
            jetons(usage['prompt_tokens'], usage['completion_tokens'])
    except Exception:   # noqa: BLE001 — trace facultative
        pass
    return content


def _nom_outil(appel):
    if not isinstance(appel, dict):
        return ''
    f = appel.get('function') if isinstance(appel.get('function'), dict) else {}
    return str(f.get('name') or appel.get('name') or appel.get('type') or '')


def recherches_de(result):
    """Recherches web exécutées par Unsloth et rapportées dans sa réponse (appels d'outils du message, ou liste ``tool_calls`` /
    ``tools_used`` de la réponse). Rend des textes de requête (vides si non fournis) ; le format d'Unsloth, en bêta, est relu tel quel."""
    vus = []
    sources = []
    try:
        msg = result['choices'][0]['message']
        sources += list(msg.get('tool_calls') or [])
    except (KeyError, IndexError, TypeError, AttributeError):
        pass
    for cle in ('tool_calls', 'tools_used'):
        if isinstance(result.get(cle), list):
            sources += result[cle]
    for a in sources[:50]:
        if 'web_search' not in _nom_outil(a) and 'search' != _nom_outil(a):
            continue
        f = a.get('function') if isinstance(a, dict) and isinstance(a.get('function'), dict) else (a if isinstance(a, dict) else {})
        args = f.get('arguments')
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except ValueError:
                args = {'query': args}
        q = str((args or {}).get('query') or (args or {}).get('q') or '') if isinstance(args, dict) else ''
        vus.append(q[:500])
    return vus


# ================================================================================================ journal des recherches web (décision 7)
def _schema(db):
    db.executescript(SCHEMA)


def _poste():
    try:
        return str(socket.gethostname() or version_installation())[:120]
    except OSError:
        return version_installation()


def noter_recherches(cfg, requetes):
    """Une ligne par recherche : date, dossier, poste ; le texte seulement si l'administrateur l'a activé. Échange de la mission en plus."""
    policy_config = cfg.get('external_policy_config') if isinstance(cfg.get('external_policy_config'), dict) else {}
    state_dir = cfg.get('state_dir') or policy_config.get('state_dir')
    if not state_dir or not (Path(str(state_dir)) / 'desk.sqlite3').is_file():
        return 0
    ctx = _CONVERSATION.get() or {}
    texte = reglages(state_dir)['journal_texte']
    mission = str(cfg.get('mission5682') or '')
    try:
        db = sqlite3.connect(Path(str(state_dir)) / 'desk.sqlite3', timeout=10)
        try:
            _schema(db)
            for q in requetes:
                db.execute('INSERT INTO moteur56118_recherches(le,dossier,poste,fil,mission,texte) VALUES(?,?,?,?,?,?)',
                           (_now(), str(ctx.get('dossier') or '')[:80], _poste(), str(ctx.get('fil') or '')[:40], mission[:80], q[:500] if texte else ''))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        return 0
    try:
        from . import echanges56118
        for _ in requetes:
            ech = echanges56118.recherche_web_unsloth(state_dir, 'unsloth-web-search')
            if ech is not None:
                ech.commencer()
                ech.confirmer()
    except Exception:   # noqa: BLE001 — le journal du lot E est écrit ; l'échange de mission est un complément
        pass
    return len(requetes)


def journal(state_dir, limite=20):
    path = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not path.is_file():
        return []
    try:
        db = sqlite3.connect('file:%s?mode=ro' % path.as_posix(), uri=True, timeout=5)
        try:
            rows = db.execute('SELECT le,dossier,poste,texte FROM moteur56118_recherches ORDER BY id DESC LIMIT ?', (int(limite),)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return []
    return [{'le': r[0], 'dossier': r[1], 'poste': r[2], 'texte': r[3]} for r in rows]


# ================================================================================================ conversation : choix « Refuser » (décision 4)
def choix_conversation(state_dir, fil):
    if not fil:
        return ''
    path = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not path.is_file():
        return ''
    try:
        db = sqlite3.connect('file:%s?mode=ro' % path.as_posix(), uri=True, timeout=5)
        try:
            row = db.execute('SELECT choix FROM moteur56118_outils_conversation WHERE fil=?', (str(fil),)).fetchone()
        finally:
            db.close()
    except sqlite3.Error:
        return ''
    return row[0] if row else ''


def noter_choix(state_dir, fil, choix, par=''):
    """Premier choix de la conversation gardé (« le choix vaut pour toute la conversation ») ; rend le choix en vigueur."""
    if not fil or choix not in ('accepte', 'refuse'):
        return choix_conversation(state_dir, fil)
    try:
        db = sqlite3.connect(Path(str(state_dir)) / 'desk.sqlite3', timeout=10)
        try:
            _schema(db)
            db.execute('INSERT OR IGNORE INTO moteur56118_outils_conversation(fil,choix,par,le) VALUES(?,?,?,?)', (str(fil)[:40], choix, str(par)[:120], _now()))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        return ''
    return choix_conversation(state_dir, fil)


@contextmanager
def conversation(state_dir, fil='', choix='', dossier='', par=''):
    """``integration.answer_question`` : cadre de la demande (conversation, dossier) ; le choix noté au premier message vaut pour la suite."""
    en_vigueur = noter_choix(state_dir, fil, choix, par) if fil else (choix if choix in ('accepte', 'refuse') else '')
    jeton = _CONVERSATION.set({'fil': str(fil or ''), 'choix': en_vigueur, 'dossier': str(dossier or '')})
    try:
        yield en_vigueur
    finally:
        _CONVERSATION.reset(jeton)


def notification(desk, dossier='', fil=''):
    """Faut-il afficher le « Refuser » de 3 secondes avant d'envoyer ? Seulement si l'assistant passe par Unsloth et qu'aucune règle ne
    coupe déjà les outils (alors : coupés sans notification). Lecture seule, aucun appel réseau."""
    out = {'notifier': False, 'choix': choix_conversation(desk.c.get('state_dir'), fil), 'texte': '', 'motif': ''}
    try:
        from .model import routed_config
        route = routed_config(desk.c, 'assistant')
    except Stop:
        return out
    if not est_moteur(route) or str(route.get('famille') or '') != 'unsloth':
        return out
    r = reglages(desk.c.get('state_dir'))
    serveur = version_installation(desk.c) == 'serveur'
    if _strict(desk.c.get('state_dir')):
        out['motif'] = 'local_strict'
    elif r['toujours_refuser']:
        out['motif'] = 'toujours_refuser'
    elif dossier and not r['outils_sur_dossiers']:   # 5.6.122 (lot US)
        out['motif'] = 'dossier_outils_coupes'
    elif dossier_confidentiel(desk.c, dossier):
        out['motif'] = 'dossier_confidentiel'
    elif serveur and not r['separation_outils']:
        out['motif'] = 'serveur_sans_separation'
    if out['motif'] or out['choix']:
        return out
    out['notifier'] = True
    out['texte'] = ('Unsloth peut chercher sur le web pour cette demande (exécution de code coupée sur le serveur).' if serveur else
                    'Unsloth peut chercher sur le web et exécuter du code pour cette demande.')
    return out


# ================================================================================================ enregistrement (administrateur)
def _version(desk):
    f = fournisseur(desk.c) or {}
    try:
        return int(f.get('revision') or 0)
    except (TypeError, ValueError):
        return 0


def enregistrer(desk, data, acteur):
    """Connexion du moteur local : type, adresse, clé (coffre), modèle, adresses privées déclarées, réflexion, activation. 409 si périmé."""
    from .ai_gateway import save_secret_version
    actuel = fournisseur(desk.c) or {}
    if data.get('version') not in (None, '') and str(data.get('version')) != str(_version(desk)):
        raise Stop('version_perimee')
    famille = str(data.get('famille') or actuel.get('famille') or FAMILLE_DEFAUT[version_installation(desk.c)])
    if famille not in FAMILLES:
        raise Stop('moteur_famille_invalide')
    declares = normaliser_hotes(data.get('hotes_declares') if 'hotes_declares' in data else actuel.get('hotes_declares') or ())
    url = verifier_adresse(data.get('adresse') or actuel.get('url') or ADRESSE_DEFAUT, declares)
    modele = str(data.get('modele') or '').strip()
    if modele and not MODELE_RX.match(modele):
        raise Stop('moteur_modele_invalide')
    reflexion = str(data.get('reflexion') or actuel.get('reflexion') or 'desactivee')
    if reflexion not in REFLEXIONS:
        raise Stop('moteur_reflexion_invalide')
    cle = str(data.get('cle') or '').strip()
    if cle and (len(cle) < 8 or len(cle) > 4096 or any(c in cle for c in '\r\n\x00')):
        raise Stop('moteur_cle_invalide')
    secret = str(actuel.get('secret_file') or '')
    if cle:
        secret = save_secret_version(desk, ID, cle)
    if data.get('oublier_cle') is True:
        secret = ''
    adresse_changee = url != actuel.get('url')
    # Index de recherche : seconde instance du poste (adresse posée par l'installation, abandonnée si l'adresse principale change) et
    # modèle d'embeddings facultatif (serveur : modèle chargé dans Unsloth Studio) ; un changement impose un nouvel essai.
    emb_avant = actuel.get('embeddings') if isinstance(actuel.get('embeddings'), dict) else {}
    modele_emb = str(data.get('modele_embeddings') if 'modele_embeddings' in data else emb_avant.get('modele') or '').strip()
    if modele_emb and not MODELE_RX.match(modele_emb):
        raise Stop('moteur_modele_invalide')
    embeddings = {'url': '' if adresse_changee else str(emb_avant.get('url') or ''), 'modele': modele_emb}
    essai_perime = embeddings != {'url': str(emb_avant.get('url') or ''), 'modele': str(emb_avant.get('modele') or '')}
    valeur = {'type': TYPE, 'url': url, 'model': modele, 'enabled': data.get('active') is True, 'external_data_allowed': False,
              'secret_file': secret, 'hotes_declares': declares, 'famille': famille, 'reflexion': reflexion, 'timeout_seconds': 240,
              'max_context_chars': 65000, 'temperature': 0, 'revision': _version(desk) + 1,
              # l'essai d'une autre adresse ne vaut pas pour celle-ci : capacités à revérifier
              'essai': {} if adresse_changee or cle or essai_perime else dict(actuel.get('essai') or {}),
              'modeles': [] if adresse_changee else list(actuel.get('modeles') or []), 'installation': dict(actuel.get('installation') or {}),
              'embeddings': embeddings}
    desk.setting(CLE_FOURNISSEUR, valeur)
    desk.c.setdefault('ai_providers', {})[ID] = valeur
    desk.audit('moteur56118_regle', {'famille': famille, 'adresse': url, 'modele': modele, 'active': valeur['enabled'], 'cle_remplacee': bool(cle),
                                     'hotes_declares': len(declares), 'reflexion': reflexion, 'par': str(acteur)[:120]})
    return {'ok': True, 'version': valeur['revision'], 'message': 'Moteur local enregistré (%s, %s). Lancez « Essayer le moteur » pour vérifier ce qu’il sait faire.' % (
        FAMILLES[famille], url)}


def _sonde_props(http):
    """llama-server : ``/props`` (version, fichier du modèle, contexte) ; Unsloth ou autre : rien d'obligatoire. Jamais d'exception."""
    for chemin in ('/props', '/version'):
        try:
            d = http.json('GET', chemin)
        except Stop:
            continue
        if isinstance(d, dict):
            return d
    return {}


def essai(desk, acteur):
    """« Essayer le moteur » : liste des modèles, version, conversation, sortie JSON, vision, embeddings, avec des données fictives. Le
    résultat (et le profil du modèle) est gardé avec la connexion ; aucune pièce du cabinet n'est envoyée."""
    import time
    f = fournisseur(desk.c)
    if not f:
        raise Stop('moteur_non_regle')
    http = client(f, 60)
    modeles = lister_modeles(f, http)
    modele = str(f.get('model') or '') or (modeles[0]['id'] if modeles else '')
    props = _sonde_props(http)
    gen = props.get('default_generation_settings') if isinstance(props.get('default_generation_settings'), dict) else {}
    contexte = gen.get('n_ctx') if isinstance(gen.get('n_ctx'), int) else (props.get('n_ctx') if isinstance(props.get('n_ctx'), int) else None)
    version_moteur = str(props.get('build_info') or props.get('version') or '')[:80]
    fonctions, erreurs, duree = {}, {}, None

    def appel(nom, chemin, corps, controle):
        try:
            d = http.json('POST', chemin, corps)
            try:
                fonctions[nom] = bool(controle(d))
            except (KeyError, IndexError, TypeError, AttributeError, ValueError):
                fonctions[nom] = False
            if not fonctions[nom]:
                erreurs[nom] = 'reponse_inattendue'
        except Stop as ex:
            fonctions[nom] = False
            erreurs[nom] = str(traduire(ex)).split(':')[0]
    base = {'model': modele, 'stream': False, 'max_tokens': 200, 'temperature': 0}
    _reflexion(f, base)
    if f.get('famille') == 'unsloth':
        base['enable_tools'] = False                        # essai : jamais d'outil intégré

    def texte(d):
        try:
            return str(d['choices'][0]['message'].get('content') or '').strip()
        except (KeyError, IndexError, TypeError, AttributeError):
            return ''
    debut = time.monotonic()
    appel('conversation', '/v1/chat/completions', {**base, 'messages': [{'role': 'user', 'content': QUESTION_ESSAI}]}, texte)
    duree = round((time.monotonic() - debut) * 1000)
    schema = {'type': 'object', 'properties': {'reponse': {'type': 'string'}}, 'required': ['reponse'], 'additionalProperties': False}

    def json_ok(d):
        try:
            return isinstance(json.loads(re.sub(r'^```(?:json)?\s*|\s*```$', '', texte(d))).get('reponse'), str)
        except (ValueError, AttributeError):
            return False
    appel('json', '/v1/chat/completions', {**base, 'messages': [{'role': 'user', 'content': QUESTION_ESSAI + ' Réponds en JSON {"reponse": "…"}.'}],
                                          'response_format': {'type': 'json_schema', 'json_schema': {'name': 'essai', 'schema': schema}}}, json_ok)
    http_texte, http = http, client(f, 120)   # 5.6.119 (F3) : premier chargement du module d'images : 120 s avant de conclure « Reste sur Ollama »
    appel('vision', '/v1/chat/completions', {**base, 'messages': [{'role': 'user', 'content': [
        {'type': 'text', 'text': 'Image d’essai fictive : de quelle couleur est-elle ?'},
        {'type': 'image_url', 'image_url': {'url': 'data:image/png;base64,' + PNG_ESSAI}}]}]}, texte)
    http = http_texte
    # embeddings : sur la seconde instance du poste (``llama-server --embeddings``) quand l'installation l'a lancée, sinon à l'adresse
    # principale ; modèle d'embeddings déclaré, sinon le modèle de l'essai
    emb = f.get('embeddings') if isinstance(f.get('embeddings'), dict) else {}
    modele_emb = str(emb.get('modele') or '') or modele
    dimension = []

    def vecteur_ok(d):
        v = (d.get('data') or [{}])[0].get('embedding') if isinstance(d, dict) else None
        ok = isinstance(v, list) and 8 < len(v) <= 16384 and all(isinstance(x, (int, float)) for x in v)
        if ok:
            dimension.append(len(v))
        return ok
    if emb.get('url'):
        try:
            http_emb = client({**f, 'url': emb['url']}, 60)
        except Stop as ex:
            fonctions['embeddings'], erreurs['embeddings'] = False, str(ex).split(':')[0]
            http_emb = None
    else:
        http_emb = http
    if http_emb is not None:
        http_principal, http = http, http_emb
        try:
            appel('embeddings', '/v1/embeddings', {'model': modele_emb, 'input': TEXTE_EMBED}, vecteur_ok)
        finally:
            http = http_principal
    resultat = {'le': _now(), 'modele': modele, 'version_moteur': version_moteur, 'contexte': contexte, 'fonctions': fonctions, 'erreurs': erreurs,
                'duree_conversation_ms': duree if fonctions.get('conversation') else None,
                'embeddings_modele': modele_emb if fonctions.get('embeddings') else '', 'embeddings_dimension': dimension[0] if dimension else None}
    valeur = dict(f)
    valeur.update({'essai': resultat, 'modeles': [m['id'] for m in modeles][:100], 'revision': _version(desk) + 1})
    if not valeur.get('model') and modele:
        valeur['model'] = modele
    desk.setting(CLE_FOURNISSEUR, valeur)
    desk.c.setdefault('ai_providers', {})[ID] = valeur
    if modele:
        fichier = str(props.get('model_path') or modele)
        noter_profil(desk, modele, fichier=Path(fichier.replace('\\', '/')).name, version_moteur=version_moteur, contexte=contexte, source='essai')
    desk.audit('moteur56118_essai', {'modele': modele, 'fonctions': fonctions, 'erreurs': erreurs, 'par': str(acteur)[:120]})
    ok = [k for k, v in fonctions.items() if v]
    return {'ok': True, 'resultat': resultat, 'version': valeur['revision'],
            'message': 'Essai terminé : %s.' % (', '.join(LIBELLES_FONCTIONS[k] for k in ok) + ' vérifiés' if ok else 'aucune fonction vérifiée')}


LIBELLES_FONCTIONS = {'conversation': 'conversation', 'json': 'sortie JSON', 'vision': 'vision', 'embeddings': 'embeddings'}


def modeles_connus(config):
    """Modèles du moteur relevés par le dernier essai (aucun appel réseau) ; None si jamais relevés."""
    f = fournisseur(config) or {}
    noms = f.get('modeles')
    return list(noms) if isinstance(noms, list) and (noms or (f.get('essai') or {}).get('le')) else None


def verifier_modele_choisi(config, model):
    if not MODELE_RX.match(model or ''):
        raise Stop('choix_modele_invalide')
    noms = modeles_connus(config)
    if noms is None:
        raise Stop('choix_modele_liste_moteur_inconnue')
    if model not in noms:
        raise Stop('choix_modele_non_installe_moteur')


# ================================================================================================ profils des modèles (E3) et installation (E2)
def quantification_de(nom):
    m = QUANT_RX.search(str(nom or ''))
    return m.group(1).upper() if m else ''


def profils(state_dir):
    brut = _lire_setting(state_dir, CLE_PROFILS)
    return brut if isinstance(brut, dict) else {}


def noter_profil(desk, modele, fichier='', empreinte='', quantification='', version_moteur='', contexte=None, source='essai'):
    """Profil d'un modèle installé (sur le modèle de l'évolution E07) : fichier exact, empreinte sha256 (relevée par l'installation),
    quantification, version du moteur, contexte testé, date. Une empreinte déjà relevée n'est jamais effacée par un essai."""
    if not MODELE_RX.match(str(modele or '')):
        raise Stop('moteur_modele_invalide')
    if empreinte and not re.fullmatch(r'[0-9a-f]{64}', str(empreinte)):
        raise Stop('moteur_empreinte_invalide')
    tous = profils(desk.c.get('state_dir'))
    avant = tous.get(modele) if isinstance(tous.get(modele), dict) else {}
    tous[modele] = {'fichier': str(fichier or avant.get('fichier') or modele)[:200], 'empreinte': str(empreinte or avant.get('empreinte') or ''),
                    'quantification': str(quantification or quantification_de(fichier) or quantification_de(modele) or avant.get('quantification') or '')[:40],
                    'version_moteur': str(version_moteur or avant.get('version_moteur') or '')[:80],
                    'contexte': contexte if isinstance(contexte, int) else avant.get('contexte'), 'le': _now(),
                    'source': source if source in ('essai', 'installation') else 'essai'}
    desk.setting(CLE_PROFILS, tous)
    return tous[modele]


def noter_installation(desk, acteur, famille, adresse, cle='', version_moteur='', modeles=()):
    """Point d'accroche E2 : l'installeur (volet suivant) déclare le moteur lancé et les modèles installés (fichier exact, empreinte).
    Même enregistrement que le formulaire, puis profils ; rien n'est lancé ni téléchargé ici."""
    out = enregistrer(desk, {'famille': famille, 'adresse': adresse, 'cle': cle, 'active': True,
                             'modele': (modeles[0].get('modele') if modeles and isinstance(modeles[0], dict) else '')}, acteur)
    f = dict(fournisseur(desk.c) or {})
    f['installation'] = {'le': _now(), 'version_moteur': str(version_moteur)[:80], 'par': str(acteur)[:120]}
    desk.setting(CLE_FOURNISSEUR, f)
    desk.c.setdefault('ai_providers', {})[ID] = f
    for m in modeles or ():
        if isinstance(m, dict):
            noter_profil(desk, m.get('modele'), m.get('fichier', ''), m.get('empreinte', ''), m.get('quantification', ''), version_moteur,
                         m.get('contexte'), 'installation')
    return out


# ================================================================================================ index de recherche dans les documents
def index_reglage(state_dir):
    """Réglage « Index de recherche » (lecture seule, valeur fraîche de la base : un travailleur suit le changement sans redémarrer).
    ``moteur`` : « ollama » (défaut, aussi quand le réglage est illisible) ou « moteur_local » ; ``modele`` : modèle d'embeddings du moteur."""
    brut = _lire_setting(state_dir, CLE_INDEX)
    brut = brut if isinstance(brut, dict) else {}
    moteur = ID if brut.get('moteur') == ID and MODELE_RX.match(str(brut.get('modele') or '')) else 'ollama'
    return {'moteur': moteur, 'modele': str(brut.get('modele') or '') if moteur == ID else '', 'version': int(brut.get('version') or 0),
            'le': str(brut.get('le') or ''), 'par': str(brut.get('par') or '')}


def modele_index(state_dir):
    """Nom sous lequel les vecteurs du moteur local sont rangés (``moteur_local/<modèle>``), ou '' quand l'index reste sur Ollama.
    Seul ``rag.modele_effectif`` l'appelle : index, Qdrant et calcul des empreintes lisent ainsi le même nom."""
    r = index_reglage(state_dir)
    return PREFIXE_INDEX + r['modele'] if r['moteur'] == ID else ''


def cfg_embeddings(state_dir):
    """Connexion utilisée pour les embeddings : celle du moteur local (relue dans la base), à l'adresse de sa seconde instance quand
    l'installation du poste en a lancé une (``llama-server --embeddings``), à son adresse principale sinon (serveur, Unsloth Studio)."""
    f = _lire_setting(state_dir, CLE_FOURNISSEUR)
    if not isinstance(f, dict) or f.get('type') != TYPE:
        raise Stop('moteur_non_regle')
    emb = f.get('embeddings') if isinstance(f.get('embeddings'), dict) else {}
    cfg = dict(f)
    if emb.get('url'):
        cfg['url'] = emb['url']
    cfg['model'] = index_reglage(state_dir)['modele'] or str(emb.get('modele') or f.get('model') or '')
    return cfg


def index_possible(config):
    """(permis, code) : le moteur local ne calcule l'index qu'après un essai réussi des embeddings, à une adresse locale ; sur le poste,
    l'installation doit avoir lancé la seconde instance (``--embeddings``) quand le moteur est celui installé par AxiorHub."""
    f = fournisseur(config) or {}
    if not f:
        return False, 'moteur_non_regle'
    if not f.get('enabled'):
        return False, 'moteur_local_inactif'
    if not est_local(f):
        return False, 'moteur_local_adresse_non_locale'
    emb = f.get('embeddings') if isinstance(f.get('embeddings'), dict) else {}
    if version_installation(config) == 'poste' and f.get('famille') == 'llama_server' and (f.get('installation') or {}).get('le') and not emb.get('url'):
        return False, 'moteur_index_poste_sans_instance'
    ess = f.get('essai') or {}
    if not ess.get('le') or not (ess.get('fonctions') or {}).get('embeddings') or not MODELE_RX.match(str(ess.get('embeddings_modele') or '')):
        return False, 'moteur_index_essai_requis'
    return True, ''


def enregistrer_index(desk, data, acteur):
    """« Index de recherche : Ollama | moteur local » (administrateur, audité). Aucune suppression : les vecteurs déjà calculés restent
    rangés sous le nom de leur modèle ; l'index du moteur choisi se complète en tâche de fond (``index.ensure_embeddings``), la recherche
    plein texte continuant pendant ce temps. Revenir à Ollama reprend ses vecteurs, intacts."""
    actuel = index_reglage(desk.c.get('state_dir'))
    if data.get('version') not in (None, '') and str(data.get('version')) != str(actuel['version']):
        raise Stop('version_perimee')
    moteur = str(data.get('moteur') or '')
    if moteur not in INDEX_MOTEURS:
        raise Stop('moteur_index_invalide')
    modele = ''
    if moteur == ID:
        permis, code = index_possible(desk.c)
        if not permis:
            raise Stop(code)
        modele = str((fournisseur(desk.c) or {}).get('essai', {}).get('embeddings_modele') or '')
    valeur = {'moteur': moteur, 'modele': modele, 'version': actuel['version'] + 1, 'le': _now(), 'par': str(acteur)[:120]}
    desk.setting(CLE_INDEX, valeur)
    desk.audit('moteur56118_index', {'avant': actuel['moteur'], 'apres': moteur, 'modele': modele, 'vecteurs_supprimes': 0, 'par': str(acteur)[:120]})
    if moteur == ID:
        texte = ('Index de recherche confié au moteur local : il est recalculé en tâche de fond et la recherche plein texte continue pendant ce temps. '
                 'Les vecteurs d’Ollama sont conservés : revenir à Ollama ne coûte rien.')
    else:
        texte = 'Index de recherche rendu à Ollama : ses vecteurs, conservés, servent de nouveau. Les vecteurs du moteur local sont gardés eux aussi.'
    return {'ok': True, 'version': valeur['version'], 'message': texte}


def remettre_index_ollama(desk, acteur, motif):
    """Désinstallation (ou installation sans l'index) : l'index revient à Ollama, audité ; aucun vecteur n'est supprimé."""
    actuel = index_reglage(desk.c.get('state_dir'))
    if actuel['moteur'] != ID:
        return False
    desk.setting(CLE_INDEX, {'moteur': 'ollama', 'modele': '', 'version': actuel['version'] + 1, 'le': _now(), 'par': str(acteur)[:120]})
    desk.audit('moteur56118_index', {'avant': ID, 'apres': 'ollama', 'modele': '', 'motif': str(motif)[:60], 'vecteurs_supprimes': 0, 'par': str(acteur)[:120]})
    return True


def avancement_index(config):
    """Passages restant à recalculer pour le modèle de l'index (lecture seule de l'index, aucun appel réseau) ; None si illisible."""
    state_dir = (config or {}).get('state_dir')
    nom = modele_index(state_dir)
    if not nom:
        return None
    from .index import passages_sans_empreinte
    return passages_sans_empreinte(state_dir, nom)


def _index_html(desk, f):
    """Section « Index de recherche dans les documents » : réglage, explication, avancement (lecture seule, aucun appel réseau)."""
    r = index_reglage(desk.c.get('state_dir'))
    permis, code = index_possible(desk.c)
    options = ''.join('<option value="%s"%s%s>%s</option>' % (k, ' selected' if k == r['moteur'] else '', ' disabled' if k == ID and not permis and r['moteur'] != ID else '', e(v))
                      for k, v in INDEX_MOTEURS.items())
    if r['moteur'] == ID:
        reste = avancement_index(desk.c)
        if reste is None:
            etat = 'Calculé par le moteur local ; avancement illisible pour le moment.'
        elif reste:
            etat = 'Calculé par le moteur local : %d passage(s) restant(s) à recalculer en tâche de fond.' % reste
        else:
            etat = 'Calculé par le moteur local : index à jour.'
        etat_html = '<p class="m118-etat" data-m118-index="moteur_local"><strong>%s</strong> <code>%s</code></p>' % (e(etat), e(r['modele']))
    else:
        etat_html = '<p class="m118-etat" data-m118-index="ollama"><strong>Calculé par Ollama.</strong></p>'
    motif = '' if permis or r['moteur'] == ID else '<p class="ax-muted" data-m118-index-motif="%s">%s</p>' % (e(code, quote=True), e(message(code)))
    return ('<h3>Index de recherche dans les documents</h3>%s'
            '<p class="ax-muted">Moteur qui calcule l’index sémantique de la recherche dans les documents. Après un changement, l’index est recalculé '
            'en tâche de fond et la recherche plein texte continue pendant ce temps. Les vecteurs d’Ollama sont conservés (aucune suppression) : '
            'revenir à Ollama ne coûte rien.</p>'
            '<form class="m5-form m118-form" data-api="m56118/moteur/index" data-reload="1"><input type="hidden" name="version" value="%d">'
            '<label for="m118-index">Index de recherche</label><select id="m118-index" name="moteur">%s</select>%s'
            '<div class="m118-boutons"><button class="ax-btn ghost" type="submit"%s>Enregistrer l’index de recherche</button></div></form>') % (
        etat_html, r['version'], options, motif, '' if f else ' disabled')


def _memoire_machine(desk):
    """(classe, mémoire utile en Go) d'après ``ia_locale56108`` (sonde du poste gardée 10 minutes) ; jamais d'exception."""
    try:
        from . import ia_locale56108 as L
        m = L.evaluer_machine('', True)
        return m.get('classe') or 'inconnue', max(float(m.get('ram_go') or 0), float(m.get('vram_go') or 0)), m
    except Exception:   # noqa: BLE001
        return 'inconnue', 0.0, {}


def modeles_proposes(version, classe, memoire_go, carte=None, cumul=0):
    """Tableau E3 : [(clé, proposé d'office : bool)] ; un modèle qui ne tient pas dans la machine n'est pas proposé. ``carte`` (5.6.127) :
    False quand le poste n'a pas de carte graphique d'au moins 4 Go (relevé de ``installation_moteur56118.carte_graphique``) → Gemma 4 E2B
    proposé d'office (demande de l'avocat du 19 décembre 2026) ; None : inconnu, règle d'avant."""
    if version != 'serveur' and carte is False:
        return [('gemma4-e2b', True), ('qwen3.5-9b', False)]
    fort = float(memoire_go or 0) >= SEUIL_FORT_GO or classe == 'forte'
    if version == 'serveur':
        return [('qwen4-35b-a3b', True), ('gemma4-26b-a4b', False), ('qwen3.5-9b', False)] if fort else [('qwen3.5-9b', True)]
    from .ia_travaux134 import PLUS      # ce moteur ne tient qu'une IA à la fois : celle du droit, si les cartes la portent avec de la marge
    if float(cumul or 0) > PLUS:
        return [('muse-glimmer-1.5-30b', True), ('gemma4-26b-a4b', False), ('qwen3.5-9b', False)]
    # 5.6.127 (décision D2) : Gemma 4 26B proposé d'office au poste de 32 Go ou plus ; Qwen3.5-9B en secours (16 Go)
    return [('gemma4-26b-a4b', True), ('qwen3.5-9b', False), ('qwen4-35b-a3b', False)] if fort else [('qwen3.5-9b', True)]


# ================================================================================================ capacités et choix par rôle (E1)
def capacites(config):
    """Ce que le moteur sait faire, d'après le dernier essai ; ce qu'il ne sait pas faire reste sur Ollama (et l'écran le dit)."""
    f = fournisseur(config) or {}
    fx = (f.get('essai') or {}).get('fonctions') or {}
    essaye = bool((f.get('essai') or {}).get('le'))

    def etat(ok):
        return ('ce_moteur' if ok else 'ollama') if essaye else 'a_essayer'
    rows = [
        ('Conversation, rédaction et analyse (rôles rapide, complexe, contrôle)', etat(fx.get('conversation') and fx.get('json')),
         'Réponses en JSON vérifiées par l’essai.' if fx.get('conversation') and fx.get('json') else 'Sortie JSON non vérifiée : ces rôles restent sur Ollama.'),
        ('Vision (images et pages jointes)', etat(fx.get('vision')),
         'Images lues sur ce moteur (rien ne quitte le cabinet).' if fx.get('vision') else 'Images non lues par ce moteur : pour les images, laissez la fonction sur Ollama.'),
        _ligne_embeddings(config, fx),
        _ligne_navigateur(config),
    ]
    return rows


def _ligne_embeddings(config, fx):
    """Index de recherche : « Sur ce moteur » quand le réglage le lui confie, avec l'avancement du recalcul (lecture seule, sans réseau)."""
    nom = 'Embeddings de la recherche dans les documents'
    if index_reglage((config or {}).get('state_dir'))['moteur'] == ID:
        reste = avancement_index(config)
        if reste:
            texte = ('Index de recherche recalculé par ce moteur en tâche de fond : %d passage(s) restant(s). La recherche plein texte continue '
                     'pendant ce temps ; les vecteurs d’Ollama sont conservés.') % reste
        else:
            texte = ('Index de recherche calculé par ce moteur, à jour.' if reste == 0 else
                     'Index de recherche calculé par ce moteur ; avancement illisible pour le moment.')
            texte += ' Les vecteurs d’Ollama sont conservés : revenir à Ollama ne coûte rien.'
        return (nom, 'ce_moteur', texte)
    return (nom, 'ollama', 'L’index sémantique est calculé par Ollama ; en changer imposerait de le recalculer.'
            + (' Le moteur sait produire des embeddings (essai) : réglage « Index de recherche » ci-dessous.' if fx.get('embeddings') else ''))


def _ligne_navigateur(config):
    """5.6.118 (2026-12-06) : navigateur supervisé sur ce moteur si sa route le désigne ; qualification lue sans appel réseau."""
    route = ((config or {}).get('model_routing') or {}).get('browser_navigation')
    if isinstance(route, dict) and route.get('provider') == ID:
        try:
            from . import navigateur56109 as N
            pin = N.config_navigateur(config)['browser_pin109']
            eq = N._lire_reglage(config, N.QUALIF_EQUIV_KEY)
            etat = N.qualification(config, pin, str((eq or {}).get('digest') or '') if isinstance(eq, dict) else '')
            texte = N.QUALIFICATIONS.get(etat, etat)      # le modèle est affiché dans « Moteur par rôle »
        except Stop as ex:
            texte = 'Réglage refusé : %s' % str(ex).split(':')[0]
        return ('Navigateur supervisé', 'ce_moteur', texte)
    return ('Navigateur supervisé', 'ollama', 'Sur Ollama. Le moteur local peut le remplacer (« Moteur par rôle », ligne « Navigateur supervisé ») ; '
            'un modèle de la même famille peut reprendre la qualification d’Ollama sur décision de l’administrateur.')


def roles_actuels(config):
    """Pour chaque rôle : moteur des fonctions du rôle d'après le tableau « Modèles locaux et routage » (aucun appel réseau)."""
    from .ai_gateway import PURPOSES
    from .choix_modele56109 import lire
    fonctions = lire(config)['fonctions']
    out = {}
    for role, r5667, _l in ROLES:
        purposes = [p for p, (_x, rr) in PURPOSES.items() if rr == r5667 and p != 'browser_navigation']
        sur = [p for p in purposes if (fonctions.get(p) or {}).get('connexion') == ID]
        modeles = sorted({(fonctions.get(p) or {}).get('modele', '') for p in sur})
        out[role] = {'fonctions': purposes, 'sur_moteur': sur, 'modele': modeles[0] if len(modeles) == 1 else ', '.join(modeles)}
    return out


def appliquer_role(desk, acteur, data):
    """« Appliquer à un rôle » : une ligne du tableau existant par fonction du rôle (``choix_modele56109.enregistrer``), même contrôle de
    la politique, même audit. « Ollama » remet ces fonctions selon le mode général (seulement celles qui étaient sur ce moteur)."""
    from . import choix_modele56109 as C
    role = str(data.get('role') or '')
    if role == 'navigateur':      # 5.6.118 (2026-12-06) : même réglage que la ligne « Navigateur supervisé » (verrou, révision, audit)
        from . import navigateur56109 as N
        moteur = str(data.get('moteur') or '')
        if moteur not in (ID, 'ollama'):
            raise Stop('moteur_choix_invalide')
        f = fournisseur(desk.c) or {}
        modele = str(data.get('modele') or '').strip() or (str(f.get('model') or '') if moteur == ID else N.MODEL_CIBLE)
        return N.enregistrer_modele(desk, acteur, moteur, modele)
    ligne = next((r for r in ROLES if r[0] == role), None)
    if not ligne:
        raise Stop('moteur_role_invalide')
    moteur = str(data.get('moteur') or '')
    if moteur not in (ID, 'ollama'):
        raise Stop('moteur_choix_invalide')
    modele = str(data.get('modele') or '').strip()
    actuel = roles_actuels(desk.c)[role]
    fonctions = C.lire(desk.c)['fonctions']
    faites = []
    for p in actuel['fonctions']:
        contexte = (fonctions.get(p) or {}).get('contexte', 'normal')
        if moteur == ID:
            C.enregistrer(desk, acteur, p, ID, modele, contexte)
            faites.append(p)
        elif p in actuel['sur_moteur']:
            C.enregistrer(desk, acteur, p, C.GENERAL, '', contexte)
            faites.append(p)
    desk.audit('moteur56118_role', {'role': role, 'moteur': moteur, 'modele': modele, 'fonctions': faites, 'par': str(acteur)[:120]})
    libelle = ligne[2]
    if moteur == ID:
        texte = 'Rôle « %s » : %d fonction(s) sur le moteur local (modèle %s).' % (libelle, len(faites), modele)
    else:
        texte = 'Rôle « %s » : %d fonction(s) remises selon le mode général (Ollama).' % (libelle, len(faites))
    return {'ok': True, 'message': texte, 'fonctions': faites}


def enregistrer_reglages(desk, data, acteur):
    actuel = reglages(desk.c.get('state_dir'))
    if data.get('version') not in (None, '') and str(data.get('version')) != str(actuel['version']):
        raise Stop('version_perimee')
    valeur = {'toujours_refuser': data.get('toujours_refuser') is True, 'journal_texte': data.get('journal_texte') is True,
              'separation_outils': data.get('separation_outils') is not False, 'version': actuel['version'] + 1,
              'outils_sur_dossiers': data.get('outils_sur_dossiers') is True}
    desk.setting(CLE_REGLAGES, valeur)
    desk.audit('moteur56118_outils', {**{k: valeur[k] for k in ('toujours_refuser', 'journal_texte', 'separation_outils', 'outils_sur_dossiers')}, 'par': str(acteur)[:120]})
    return {'ok': True, 'version': valeur['version'], 'message': 'Réglages des outils d’Unsloth enregistrés.'}


# ================================================================================================ routes
def allowed(role, method, api):
    """Réglages : administrateur ; ``conversation`` (faut-il le « Refuser » ?) : les trois rôles, fil et dossier relus par le service."""
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if reste.startswith('serveur/'):   # 5.6.119 (lot F) : Unsloth Studio piloté sur le serveur (administrateur)
        from .unsloth_serveur56119 import allowed as allowed56119f
        return allowed56119f(role, method, reste)
    if method in ('GET', 'HEAD'):
        if reste == 'conversation':
            return role in ROLES_LECTURE_CONVERSATION
        return role == 'administrateur' and reste in LECTURES
    return method == 'POST' and role == 'administrateur' and reste in ECRITURES


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def etat_public(desk):
    f = fournisseur(desk.c) or {}
    return {'installation': etat_installation(desk), 'famille': f.get('famille', ''), 'adresse': f.get('url', ''), 'modele': f.get('model', ''),
            'active': bool(f.get('enabled')), 'cle': bool(f.get('secret_file')), 'version': _version(desk), 'essai': f.get('essai') or {},
            'modeles': f.get('modeles') or [], 'hotes_declares': f.get('hotes_declares') or [], 'reflexion': f.get('reflexion', 'desactivee'),
            'roles': roles_actuels(desk.c), 'reglages': reglages(desk.c.get('state_dir')), 'index': index_reglage(desk.c.get('state_dir'))}


def _conversation_api(desk, acteur, args):
    fil = str(args.get('fil') or '')
    dossier = str(args.get('dossier') or '')
    if fil:
        if not re.fullmatch(r'[a-f0-9]{32}', fil):
            raise Stop('introuvable')
        from .historique56109 import lisible
        if not lisible(desk, acteur, fil):
            raise Stop('introuvable')
    if dossier:
        from .common import load_matters
        if not re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', dossier) or not any(m['id'] == dossier for m in load_matters(desk.c)):
            raise Stop('introuvable')
        try:
            from .membres5650 import viewer_hidden
            if dossier in set(viewer_hidden()):
                raise Stop('introuvable')
        except Stop:
            raise
        except Exception:   # noqa: BLE001
            pass
    from .forcages56119 import modele_de_requete   # 5.6.119 (lot E3) : la confirmation de 3 s suit aussi le modèle forcé (Unsloth)
    with modele_de_requete(desk, acteur[0], acteur[1], args.get('forcage'), dossier):
        return notification(desk, dossier, fil)


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste.startswith('serveur/'):   # 5.6.119 (lot F) : Unsloth Studio sur le serveur — état, demandes au lanceur root, réglage, essai, relais
            from . import unsloth_serveur56119 as U
            if not U.allowed(acteur[1], method, reste):
                raise Stop('role_insuffisant' if acteur[1] in ROLES_LECTURE_CONVERSATION else 'introuvable')
            if method == 'POST' and not reste.startswith(U.RELAIS):
                try:
                    longueur = int(env.get('CONTENT_LENGTH') or 0)
                except ValueError:
                    longueur = MAX_POST + 1
                if longueur > MAX_POST:
                    raise Stop('requete_trop_longue')
            return U.api(env, desk, auth, prefix, reste, method, acteur)
        if reste not in LECTURES + ECRITURES:
            raise Stop('introuvable')
        if not allowed(acteur[1], method, PREFIXE + reste):
            raise Stop('role_insuffisant' if acteur[1] in ROLES_LECTURE_CONVERSATION and reste != 'conversation' else 'introuvable')
        if method in ('GET', 'HEAD'):
            if reste == 'conversation':
                return _json(_conversation_api(desk, acteur, args))
            if reste == 'installation':   # E2 (volet 2) : progression de l'installation, état réel du processus
                from .installation_moteur56118 import etat_api
                return _json(etat_api(desk))
            return _json(etat_public(desk))
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if reste == 'enregistrer':
            return _json(enregistrer(desk, data, acteur[0]))
        if reste == 'essai':
            return _json(essai(desk, acteur[0]))
        if reste == 'role':
            return _json(appliquer_role(desk, acteur[0], data))
        if reste == 'index':
            return _json(enregistrer_index(desk, data, acteur[0]))
        if reste in ('installer', 'annuler', 'desinstaller', 'demarrer', 'arreter', 'redemarrer'):   # E2 (volet 2)
            from . import installation_moteur56118 as I
            if reste == 'installer':
                return _json(I.demander(desk, acteur[0], acteur[1], data))
            if reste == 'annuler':
                return _json(I.annuler(desk, acteur[0], acteur[1]))
            if reste == 'desinstaller':
                return _json(I.desinstaller(desk, acteur[0], acteur[1], data))
            return _json(I.piloter(desk, acteur[0], acteur[1], reste))
        return _json(enregistrer_reglages(desk, data, acteur[0]))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code.startswith('choix_modele_'):
            from .choix_modele56109 import MESSAGES as CM
            texte = MESSAGES.get(code) or CM.get(code) or message(code)
        elif reste.startswith('serveur/'):   # 5.6.119 (lot F)
            from .unsloth_serveur56119 import MESSAGES as UM, STATUTS as US
            from . import entrainement56119 as EN      # 5.6.120 (lot AU) : refus de l'entraînement en mots (adoption, comparaison)
            texte = UM.get(code) or (EN.message(code, str(ex).partition(':')[2]) if code in EN.MESSAGES else message(code))
            return _json({'error': code, 'message': texte}, US.get(code) or STATUTS.get(code, '422 Unprocessable Entity'))
        else:
            texte = message(code)
        return _json({'error': code, 'message': texte}, STATUTS.get(code, '422 Unprocessable Entity'))


# ================================================================================================ section (Paramètres › IA)
def _oui(v):
    return 'oui' if v else 'non'


ETATS_CAPACITE = {'ce_moteur': 'Sur ce moteur', 'ollama': 'Reste sur Ollama', 'a_essayer': 'À vérifier (essai)'}
ETATS_INSTALLATION = {'non_installe': 'Moteur non installé ou non réglé', 'regle': 'Réglé, à essayer ou à activer', 'actif': 'Actif'}


def section_html(desk, prefix, role):
    """Paramètres › IA : connexion du moteur local, capacités, moteur par rôle, modèles proposés, profils, outils d'Unsloth et journal.
    Lecture seule : aucun appel réseau (la sonde de la machine est celle, gardée 10 minutes, de ``ia_locale56108``)."""
    titre = '<h2>Moteur local compatible OpenAI</h2>'
    intro = ('<p>À côté d’Ollama : Unsloth Studio (moteur local par défaut, sur les postes et le serveur), llama-server (llama.cpp) en option sur les '
             'postes, ou tout serveur compatible OpenAI du cabinet. Une adresse locale seulement : cet ordinateur, ou une adresse privée que vous déclarez.</p>')
    if role != 'administrateur':
        return '<section class="ax-card m118" id="moteur56118">%s%s<p class="ax-muted">Seul l’administrateur règle le moteur local.</p></section>' % (titre, intro)
    f = fournisseur(desk.c) or {}
    version = version_installation(desk.c)
    inst = etat_installation(desk)
    ess = f.get('essai') or {}
    famille = f.get('famille') or FAMILLE_DEFAUT[version]
    fam = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == famille else '', e(v)) for k, v in FAMILLES.items())
    refl = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == f.get('reflexion', 'desactivee') else '', e(v)) for k, v in REFLEXIONS.items())
    noms = f.get('modeles') or []
    liste = '<datalist id="m118-modeles">%s</datalist>' % ''.join('<option value="%s">' % e(n, quote=True) for n in noms)
    if inst == 'non_installe':
        etat = ('<p class="m118-etat" data-m118-etat="non_installe"><strong>%s.</strong> Installez-le avec « Installer et configurer » ou '
                'indiquez l’adresse et la clé d’un moteur déjà lancé.</p>') % e(ETATS_INSTALLATION[inst])
    else:
        etat = '<p class="m118-etat" data-m118-etat="%s"><strong>%s</strong> · <span>%s</span> · <span>%s</span>%s</p>' % (
            inst, e(ETATS_INSTALLATION[inst]), e(FAMILLES.get(famille, famille)), e(f.get('url', '')),
            (' · <span>Dernier essai : %s</span>' % e(ess['le'][:16].replace('T', ' '))) if ess.get('le') else '')
    try:   # E2 (volet 2) : « Installer et configurer » (poste), progression, pilotage de llama-server ; marche à suivre (serveur)
        from .installation_moteur56118 import section_html as _installation
        etat += _installation(desk, prefix, role)
    except Exception:   # noqa: BLE001 — la section reste utilisable ; l'absence est dite
        etat += '<p class="ax-alert" role="status">Installation automatique indisponible pour le moment.</p>'
    adresse_defaut = ADRESSE_DEFAUT
    if version == 'serveur':   # 5.6.119 (R1) : serveur installé par paquet : 127.0.0.1:<port choisi> ; en conteneur : passerelle Docker
        try:
            from .unsloth_serveur56119 import adresse_proposee, _etat_sur
            adresse_defaut = adresse_proposee(desk.c, _etat_sur(desk))
        except Exception:   # noqa: BLE001
            pass
    cle_aide = 'Clé enregistrée au coffre : laissez vide pour la garder.' if f.get('secret_file') else 'Clé « --api-key » de llama-server ou « sk-unsloth-… » d’Unsloth (facultative).'
    connexion = ('<h3 id="m118-connexion">Connexion</h3><form class="m5-form m118-form" data-api="m56118/moteur/enregistrer" data-reload="1" autocomplete="off">'
                 '<input type="hidden" name="version" value="%d">'
                 '<label for="m118-famille">Moteur</label><select id="m118-famille" name="famille">%s</select>'
                 '<label for="m118-adresse">Adresse</label><input id="m118-adresse" name="adresse" type="text" inputmode="url" spellcheck="false" maxlength="300" value="%s" placeholder="%s">'
                 '<label for="m118-cle">Clé d’accès</label><input id="m118-cle" name="cle" type="password" autocomplete="new-password" maxlength="4096" value="">'
                 '<p class="ax-muted">%s Elle ne s’affiche jamais.</p>'
                 '<label for="m118-modele">Modèle par défaut</label><input id="m118-modele" name="modele" maxlength="160" list="m118-modeles" value="%s" placeholder="nom exact">'
                 '<label for="m118-modele-emb">Modèle d’embeddings (facultatif)</label><input id="m118-modele-emb" name="modele_embeddings" maxlength="160" list="m118-modeles" value="%s" placeholder="nom exact">'
                 '<p class="ax-muted">Pour l’index de recherche : laissez vide pour le modèle installé sur ce poste, ou le modèle par défaut.</p>'
                 '<label for="m118-hotes">Adresses privées déclarées</label><textarea id="m118-hotes" name="hotes_declares" rows="2" maxlength="2000" spellcheck="false" data-no-dictation placeholder="serveur-ia.local">%s</textarea>'
                 '<p class="ax-muted">Une par ligne : IP d’une plage privée ou nom ….local du réseau du cabinet. Elles seules, avec cet ordinateur, sont traitées comme locales.</p>'
                 '<label for="m118-reflexion">Réflexion du modèle</label><select id="m118-reflexion" name="reflexion">%s</select>'
                 '<label class="m118-case"><input type="checkbox" name="active"%s> Activer le moteur local</label>'
                 '<div class="m118-boutons"><button class="ax-btn" type="submit">Enregistrer</button></div></form>%s'
                 '<form class="m5-form m118-essai" data-api="m56118/moteur/essai" data-reload="1"><button class="ax-btn ghost" type="submit"%s>Essayer le moteur</button>'
                 '<span class="ax-muted">Question fictive, image fictive et texte fictif : aucune pièce du cabinet.</span></form>') % (
        _version(desk), fam, e(f.get('url') or adresse_defaut, quote=True), e(adresse_defaut, quote=True), e(cle_aide), e(f.get('model', ''), quote=True),
        e(str((f.get('embeddings') or {}).get('modele') or '') if isinstance(f.get('embeddings'), dict) else '', quote=True),
        e('\n'.join(f.get('hotes_declares') or [])), refl, ' checked' if f.get('enabled') else '', liste, '' if f else ' disabled')
    caps = ''.join('<tr><th scope="row">%s</th><td><span class="m118-badge m118-%s">%s</span></td><td>%s</td></tr>' % (e(n), k, e(ETATS_CAPACITE[k]), e(t))
                   for n, k, t in capacites(desk.c))
    detail_essai = ''
    if ess.get('le'):
        detail_essai = '<p class="ax-muted"><span>Modèle essayé : %s</span> · <span>Version du moteur : %s</span> · <span>Contexte : %s</span></p>' % (
            e(ess.get('modele') or '—'), e(ess.get('version_moteur') or 'non communiquée'), e(str(ess.get('contexte') or 'non communiqué')))
    capacites_html = ('<h3>Ce que ce moteur sait faire</h3><div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Fonction</th>'
                      '<th scope="col">Moteur</th><th scope="col">Pourquoi</th></tr></thead><tbody>%s</tbody></table></div>%s') % (caps, detail_essai)
    capacites_html += _index_html(desk, f)
    actuels = roles_actuels(desk.c)
    lignes = ''
    for r, _r5667, libelle in ROLES:
        a = actuels[r]
        n, total = len(a['sur_moteur']), len(a['fonctions'])
        courant = ('Moteur local · %s (%d/%d fonctions)' % (a['modele'] or '—', n, total)) if n else 'Ollama (selon le mode général)'
        choix = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if (k == ID) == bool(n) else '', l)
                        for k, l in (('ollama', 'Ollama'), (ID, 'Moteur local')))
        lignes += ('<tr><th scope="row">%s</th><td>%s</td><td><form class="m5-form m5-inline m118-role" data-api="m56118/moteur/role" data-reload="1">'
                   '<input type="hidden" name="role" value="%s"><label class="m118-l">Moteur<select name="moteur">%s</select></label>'
                   '<label class="m118-l">Modèle<input name="modele" maxlength="160" list="m118-modeles" value="%s" placeholder="nom exact"></label>'
                   '<button class="ax-btn ghost m5-mini" type="submit">Appliquer</button></form></td></tr>') % (
            e(libelle), e(courant), r, choix, e(a['modele'] or f.get('model', ''), quote=True))
    try:      # 5.6.118 (2026-12-06) : le navigateur supervisé peut passer sur ce moteur (même réglage que sa ligne du tableau des fonctions)
        from . import navigateur56109 as _N
        _r = _N.etat_reglage(desk)
    except Exception:   # noqa: BLE001 — la ligne reste affichée
        _r = {}
    _sur = _r.get('type') == TYPE
    courant = ('Moteur local · %s · %s' % (_r.get('modele') or '—', _r.get('qualification') or '—')) if _sur else \
        ('Ollama · %s' % (_r.get('modele') or '—') if not _r.get('erreur') else _r.get('message', ''))
    choix = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if (k == ID) == _sur else '', l)
                    for k, l in (('ollama', 'Ollama'), (ID, 'Moteur local')))
    lignes += ('<tr><th scope="row">Navigateur supervisé</th><td>%s</td><td><form class="m5-form m5-inline m118-role" data-api="m56118/moteur/role" data-reload="1">'
               '<input type="hidden" name="role" value="navigateur"><label class="m118-l">Moteur<select name="moteur">%s</select></label>'
               '<label class="m118-l">Modèle<input name="modele" maxlength="160" list="m118-modeles" value="%s" placeholder="nom exact"></label>'
               '<button class="ax-btn ghost m5-mini" type="submit">Appliquer</button></form></td></tr>') % (
        e(courant), choix, e((_r.get('modele') if _sur else f.get('model', '')) or '', quote=True))
    roles_html = ('<h3>Moteur par rôle</h3><p class="ax-muted">« Appliquer » fixe le moteur de chaque fonction du rôle dans le tableau « Modèles locaux et routage », '
                  'où chaque fonction reste réglable une à une. Le mode général et ses règles s’appliquent comme pour tout modèle fixé.</p>'
                  '<div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Rôle</th><th scope="col">Moteur actuel</th>'
                  '<th scope="col">Choix</th></tr></thead><tbody>%s</tbody></table></div>') % lignes
    classe, memoire, _m = _memoire_machine(desk)
    props = ''
    from .installation_moteur56118 import carte_graphique as _carte127
    for cle, office in modeles_proposes(version, classe, memoire, carte=bool(_carte127(desk.c)[0]), cumul=_m.get('vram_cumul_go')):
        mo = MODELES[cle]
        props += '<tr><th scope="row">%s%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(mo['nom']), ' <span class="m118-badge m118-ce_moteur">proposé d’office</span>' if office else '', e(mo['depot']), e(mo['telechargement']),
            e(mo['licence']), e(mo['remarque'] or '—'))
    machine = {'legere': 'légère', 'moyenne': 'moyenne', 'forte': 'forte', 'inconnue': 'inconnue'}.get(classe, 'inconnue')
    proposes_html = ('<h3>Modèles proposés pour cette machine</h3><p class="ax-muted"><span>Version : %s</span> · <span>Classe de la machine : %s</span>%s</p>'
                     '<p class="ax-muted">Un modèle qui ne tient pas dans la machine n’est pas proposé ; aucun chiffre de performance n’est annoncé avant mesure sur la '
                     'machine. Outils Open WebUI : à vérifier.</p>'
                     '<div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Modèle</th><th scope="col">Dépôt</th>'
                     '<th scope="col">Téléchargement</th><th scope="col">Licence</th><th scope="col">Remarque</th></tr></thead><tbody>%s</tbody></table></div>') % (
        'serveur' if version == 'serveur' else 'poste', e(machine), (' <span>(%s Go de mémoire)</span>' % ('%.0f' % memoire)) if memoire else '', props)
    pr = profils(desk.c.get('state_dir'))
    if pr:
        lp = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(k), e(v.get('fichier') or '—'), e(v.get('empreinte') or 'relevée à l’installation'), e(v.get('quantification') or '—'),
            e(v.get('version_moteur') or 'non communiquée'), e(str(v.get('contexte') or '—')), e(str(v.get('le') or '')[:10]))
            for k, v in sorted(pr.items()) if isinstance(v, dict))
        profils_html = ('<h3>Profil des modèles installés</h3><div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Modèle</th>'
                        '<th scope="col">Fichier</th><th scope="col">Empreinte</th><th scope="col">Quantification</th><th scope="col">Version du moteur</th>'
                        '<th scope="col">Contexte testé</th><th scope="col">Date</th></tr></thead><tbody>%s</tbody></table></div>') % lp
    else:
        profils_html = '<h3>Profil des modèles installés</h3><p class="ax-muted">Aucun profil : il est relevé à l’essai du moteur et à l’installation.</p>'
    rg = reglages(desk.c.get('state_dir'))
    sep = ('<label class="m118-case"><input type="checkbox" name="separation_outils"%s> Unsloth sépare la recherche web de l’exécution de code '
           '(sinon les deux sont coupés sur le serveur)</label>') % (' checked' if rg['separation_outils'] else '') if version == 'serveur' else \
        '<input type="hidden" name="separation_outils" value="1">'
    outils_html = ('<h3>Outils intégrés d’Unsloth</h3><p class="ax-muted">Recherche web et exécution de code d’Unsloth : actives après un « Refuser » de 3 secondes, '
                   'affiché avant l’envoi, une fois par conversation. Coupées d’office, sans notification, en mode local strict, sur toute demande liée à un dossier (sauf case ci-dessous), pour une '
                   'correspondance entre avocats, pour les demandes sans notification et quand une pièce suspecte est signalée. Sur le serveur, l’exécution de code '
                   'est toujours coupée. llama-server n’a pas d’outils intégrés. Les résultats des sources juridiques consultées par AxiorHub sont toujours transmis.</p>'
                   '<form class="m5-form m118-form" data-api="m56118/moteur/reglages" data-reload="1"><input type="hidden" name="version" value="%d">'
                   '<label class="m118-case"><input type="checkbox" name="toujours_refuser"%s> Toujours refuser les outils d’Unsloth</label>'
                   '<label class="m118-case"><input type="checkbox" name="outils_sur_dossiers"%s> Permettre les outils d’Unsloth sur les demandes liées à un dossier '
                   '(déconseillé : coupés par défaut)</label>'
                   '<label class="m118-case"><input type="checkbox" name="journal_texte"%s> Inscrire aussi le texte des recherches web au journal</label>%s'
                   '<div class="m118-boutons"><button class="ax-btn ghost" type="submit">Enregistrer les réglages des outils</button></div></form>') % (
        rg['version'], ' checked' if rg['toujours_refuser'] else '', ' checked' if rg['outils_sur_dossiers'] else '', ' checked' if rg['journal_texte'] else '', sep)
    j = journal(desk.c.get('state_dir'))
    if j:
        lj = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (e(x['le'][:16].replace('T', ' ')), e(x['dossier'] or '—'), e(x['poste'] or '—'),
                                                                               e(x['texte'] or 'non inscrit')) for x in j)
        journal_html = ('<h3>Journal des recherches web d’Unsloth</h3><div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Date</th>'
                        '<th scope="col">Dossier</th><th scope="col">Poste</th><th scope="col">Texte de la recherche</th></tr></thead><tbody>%s</tbody></table></div>') % lj
    else:
        journal_html = '<h3>Journal des recherches web d’Unsloth</h3><p class="ax-muted">Aucune recherche web inscrite.</p>'
    return ('<section class="ax-card m118" id="moteur56118" data-m118-version="%s">%s%s%s%s%s%s%s%s%s%s</section>') % (
        version, titre, intro, etat, connexion, capacites_html, roles_html, proposes_html, profils_html, outils_html, journal_html)

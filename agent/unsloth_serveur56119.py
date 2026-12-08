"""5.6.119 (lot F et correction R1) : Unsloth Studio en quelques clics sur le serveur (Paramètres › IA, section du moteur local).

**R1. Deux installations du serveur, deux marches.** Le serveur installé par le paquet ``.deb`` (services systemd ``axiorhub-mail-*``, code
sous ``/opt/axiorhub-mail-agent/current``) n'est pas en conteneur : le moteur local s'y joint à ``http://127.0.0.1:<port>``. Le serveur en
conteneur garde la marche de ``DOCKER-INSTALLATION.md`` (passerelle Docker). ``type_installation`` distingue les deux (indices sur le disque
ou réglage ``moteur56118_installation``) ; ``adresse_proposee`` donne l'adresse du champ « Adresse ». La marche manuelle du serveur installé
par paquet est dans ``docs/MOTEUR-LOCAL-SERVEUR.md`` (documentation de secours, rappelée en bas de la section).

**Lot F. Plus aucune commande à taper.** L'interface n'a aucun droit root et n'en aura jamais : elle dépose une demande que le lanceur root
``configure-moteur-serveur.py`` (unités ``axiorhub-moteur-demande.path/.service``) traite en ne retenant qu'une liste fermée d'actions et de
valeurs bornées ; elle lit l'état qu'il écrit (``etat.json``, sans secret). Validation commune : ``valider_demande`` du lanceur, relu ici
par ``importlib`` (aucune copie de la liste).

- F1 : « Préparer l'installation » (le lanceur télécharge le script officiel, calcule son empreinte SHA-256 — le script n'en publie pas —,
  mesure la machine) → récapitulatif (ce qui sera installé, moteur de calcul et sa raison, port, outils coupés ou non, espace disque, durée
  estimée, empreinte) → « Installer » (l'empreinte montrée part avec la demande : un autre script ne serait pas lancé) → progression étape
  par étape avec « Annuler » et le journal, dans le composant de l'installation du poste (``data-m118-progression``, ``v56118-moteur.js``).
  Mot de passe initial remplacé et clé créée par le lanceur, remis dans un fichier 0600 au compte du service : ``recevoir_remises`` les
  range au coffre (``ai_gateway.save_secret_version``) au premier geste suivant de l'administrateur et efface la remise. Si Unsloth ne
  permet pas de créer la clé sans son interface : « Ouvrir Unsloth » par un relais d'AxiorHub (administrateur, bouclage seulement) et un
  champ pour coller la clé, rangée au coffre.
- F2 : « Réglage proposé » calculé par le code (``proposer`` du lanceur : formule écrite et testée) d'après la machine mesurée et les modèles
  d'Ollama ; « Appliquer » (téléchargement compris, récapitulatif de la taille et de la durée sur la carte) ou « Choisir moi-même » (même
  calcul affiché pour chaque modèle du catalogue). Rôles proposés : Rapide et Complexe sur Unsloth, Contrôle sur Ollama (mode général),
  index et images sur Ollama ; appliqués après un essai réussi (le modèle doit figurer dans la liste du moteur).
- F3 : part réellement sur les cartes lue dans le journal du moteur par le lanceur (« 97 % sur les cartes · 52 mots/s ») ; au-delà de
  10 % en mémoire ordinaire : avertissement et « Libérer les cartes et recharger » ; avertissement si Open WebUI est réglé sur un gros
  modèle d'Ollama.
- F4 : Démarrer, Arrêter, Recharger sur les cartes, Mettre à jour Unsloth (même moteur de calcul, après un nouveau récapitulatif),
  Changer de modèle, Désinstaller (modèles gardés sauf case cochée) ; état en direct (service, port, mémoire des cartes lue dans
  ``/sys``, vitesse du dernier essai).

Sorties réseau : faites par le lanceur root (unsloth.ai, Hugging Face, dépôts du script officiel) ; avant tout dépôt d'une demande qui
télécharge, ``sortie_permise`` applique la règle du mode local strict (refus sauf prestataires admis au registre) puis
``data_policy5689.exiger`` ; les hôtes sont inscrits au registre des prestataires (non admis par défaut, jamais élargi ici). Une
installation n'est pas une mission : rien n'est inscrit au journal des échanges des missions (``echanges56118.ouvrir`` rend None hors
mission). Aucun appel réseau à l'affichage ; aucune écriture pendant une lecture.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import time

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'moteur-serveur'
CLE_REGLAGE = 'unsloth56119:serveur'
ID_MOT_DE_PASSE = 'unsloth_serveur56119'
PREFIXE = 'serveur/'
LECTURES = ('serveur/etat',)
ECRITURES = ('serveur/demander', 'serveur/annuler', 'serveur/appliquer', 'serveur/essai', 'serveur/cle')
RELAIS = 'serveur/relais'
ADRESSE_CONTENEUR = 'http://172.17.0.1:8888'
PRESTATAIRES = (('unsloth_ai', 'Unsloth (script d’installation officiel)', 'unsloth.ai'),
                ('huggingface_co', 'Hugging Face (modèles GGUF)', 'huggingface.co'),
                ('github_com', 'GitHub (programmes téléchargés par le script officiel)', 'github.com'),
                ('pypi_org', 'PyPI (bibliothèques Python du script officiel)', 'pypi.org'))
ACTIONS_RESEAU = ('preparer', 'installer', 'mettre_a_jour', 'activer_entrainement')
DEBITS = ((12.5e6, '100 Mbit/s'), (2.5e6, '20 Mbit/s'))
GROS_MODELE = 8_000_000_000
LIBELLES_MOTEUR = {'cuda': 'CUDA (carte NVIDIA)', 'rocm': 'ROCm (carte AMD)', 'vulkan': 'Vulkan', 'cpu': 'processeur'}
ETATS_SERVICE = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETAPES_ESTIMEES = {'preparer': 3, 'installer': 9, 'mettre_a_jour': 5, 'regler': 5, 'recharger': 4, 'demarrer': 1, 'arreter': 1, 'desinstaller': 3}
MESSAGES = {
    'role_insuffisant': 'Seul l’administrateur règle le moteur local du serveur.',
    'introuvable': 'Élément introuvable.',
    'requete_trop_longue': 'Demande trop longue.',
    'pilotage_non_installe': 'Le pilotage du moteur local depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur le moteur local est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État du moteur local indisponible pour le moment.',
    'action_inconnue': 'Action inconnue.',
    'valeur_invalide': 'Valeur refusée.',
    'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'empreinte_differente_du_recapitulatif': 'Le script officiel a changé depuis le récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'telechargement_local_strict': 'Mode local strict : admettez unsloth.ai, huggingface.co, github.com et pypi.org au registre des prestataires (Paramètres › Confidentialité), ou installez Unsloth à la main (marche de secours).',
    'unsloth_non_installe': 'Unsloth Studio n’est pas installé sur ce serveur.',
    'aucun_modele_regle': 'Aucun modèle réglé : appliquez d’abord le réglage proposé.',
    'modele_a_telecharger': 'Le modèle n’est pas encore téléchargé : cliquez sur « Télécharger et appliquer ».',
    'aucun_modele_ne_tient': 'Aucun modèle du catalogue ne tient entièrement sur les cartes avec la réserve laissée à Ollama.',
    'aucune_carte': 'Aucune carte graphique mesurée : le moteur tournerait sur le processeur.',
    'cle_invalide': 'Clé refusée : une clé « sk-unsloth-… » d’Unsloth Studio, sur une ligne.',
    'moteur_non_regle': 'Le moteur local n’est pas encore réglé.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'aucune_operation': 'Aucune opération en cours.',
    'compte_non_cree': 'Le compte système « unsloth » n’a pas pu être créé.',
    'vulkan_non_installe': 'Vulkan n’a pas pu être installé (paquets mesa-vulkan-drivers, libvulkan1).',
    'installation_unsloth_echouee': 'L’installation officielle d’Unsloth a échoué : voir le journal.',
    'unsloth_ne_repond_pas': 'Unsloth Studio ne répond pas après le démarrage : voir le journal.',
    'aucun_port_libre': 'Aucun port libre trouvé à partir de 8890.',
    'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'relais_indisponible': 'Unsloth Studio ne répond pas sur ce serveur.',
    'cle_requise': 'Formulaire incomplet : rechargez la page.',
    'cle_reutilisee': 'Ce formulaire a déjà servi : rechargez la page.',
    'operation_en_cours': 'Cette demande est déjà en cours de traitement.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur du moteur local est modifiable par un autre compte que root : opération refusée.',
}
STATUTS = {'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'demande_en_cours': '409 Conflict', 'pilotage_non_installe': '409 Conflict',
           'recapitulatif_perime': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large', 'etat_illisible': '503 Service Unavailable'}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    return MESSAGES.get(code) or code.replace('_', ' ')


# ================================================================================================ lanceur root (validation et calcul partagés)
def racine():
    """Module ``configure-moteur-serveur.py`` du dépôt : validation de la liste fermée, mesure et calculs purs (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-moteur-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_moteur_serveur56119', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


# ================================================================================================ R1 : type d'installation et adresse
def type_installation(config=None):
    """« paquet » (serveur installé par le .deb : code sous /opt/axiorhub-mail-agent/current et unité axiorhub-mail-ui.service) ou
    « conteneur » ; réglable (``moteur56118_installation``) pour les essais et pour un cas particulier."""
    force = str((config or {}).get('moteur56118_installation') or '')
    if force in ('paquet', 'conteneur'):
        return force
    if Path('/opt/axiorhub-mail-agent/current').exists() and Path('/etc/systemd/system/axiorhub-mail-ui.service').exists():
        return 'paquet'
    return 'conteneur'


def adresse_proposee(config=None, etat=None):
    """Adresse proposée dans le champ « Adresse » : ``http://127.0.0.1:<port>`` sur un serveur installé par paquet (port choisi par le
    lanceur s'il est connu, sinon le premier port proposé), passerelle Docker sur un serveur en conteneur."""
    if type_installation(config) == 'paquet':
        port = (etat or {}).get('port') if isinstance(etat, dict) else None
        return 'http://127.0.0.1:%d' % (port if isinstance(port, int) else racine().PORT_DEBUT)
    return ADRESSE_CONTENEUR


# ================================================================================================ état écrit par le lanceur root
def dossier(desk):
    return Path(str(desk.c['state_dir'])) / NOM_DOSSIER


def pilotage_installe(desk):
    d = dossier(desk)
    return d.is_dir() and not d.is_symlink()


def lire_etat(desk):
    """``etat.json`` du lanceur : absent → ``{}`` ; illisible → ``Stop('etat_illisible')``."""
    p = dossier(desk) / 'etat.json'
    if not os.path.lexists(p):
        return {}
    try:
        if p.is_symlink() or p.stat().st_size > 500_000:
            raise ValueError
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('etat_illisible') from None
    return data


def _etat_sur(desk):
    try:
        return lire_etat(desk)
    except Stop:
        return {}


def en_file(desk):
    return os.path.lexists(dossier(desk) / 'demande.json')


def en_cours(desk, etat=None):
    etat = _etat_sur(desk) if etat is None else etat
    return en_file(desk) or ((etat.get('derniere_action') or {}).get('etat') == 'en_cours')


def reglage(desk):
    v = desk.settings(CLE_REGLAGE, None)
    return dict(v) if isinstance(v, dict) else {}


def _poser(desk, **champs):
    v = reglage(desk)
    v.update(champs)
    desk.setting(CLE_REGLAGE, v)
    return v


def _systeme_lecture(desk):
    """Lecture de ``/sys`` et ``/proc`` par l'interface (aucune commande lancée, aucun réseau) : mémoire des cartes en direct."""
    R = racine()
    return R.Systeme(racine=str(desk.c.get('moteur56119_racine') or '/'), executer=lambda args, entree=None, env=None: (127, ''))


def cartes_en_direct(desk):
    try:
        return racine().cartes(_systeme_lecture(desk))
    except Exception:   # noqa: BLE001 — lecture impossible : rien d'affiché
        return []


# ================================================================================================ remises (clé et mot de passe → coffre)
def recevoir_remises(desk, acteur):
    """Secrets remis par le lanceur (``remise-*.json``, 0600, au compte du service) rangés au coffre, puis effacés. La clé règle la
    connexion du moteur local (Unsloth Studio, adresse de bouclage, active) ; le chemin de la clé au coffre est noté pour le lanceur
    (``cle-coffre.json`` : chemin seul). Rend la liste des natures reçues."""
    from .ai_gateway import save_secret_version
    recues = []
    d = dossier(desk)
    if not pilotage_installe(desk):
        return recues
    etat = _etat_sur(desk)
    for nature in ('mot_de_passe', 'cle'):
        p = d / ('remise-%s.json' % nature)
        if not os.path.lexists(p):
            continue
        try:
            if p.is_symlink() or p.stat().st_size > 8192:
                raise ValueError
            valeur = str(json.loads(p.read_text(encoding='utf-8')).get('valeur') or '').strip()
        except (OSError, ValueError, AttributeError):
            valeur = ''
        if nature == 'cle' and re.fullmatch(r'sk-unsloth-[A-Za-z0-9_-]{8,200}', valeur):
            ranger_cle(desk, acteur, valeur, etat)
            recues.append('cle')
        elif nature == 'mot_de_passe' and 8 <= len(valeur) <= 400 and '\n' not in valeur:
            chemin = save_secret_version(desk, ID_MOT_DE_PASSE, valeur)
            _poser(desk, mot_de_passe=chemin, mot_de_passe_le=desk.now())
            recues.append('mot_de_passe')
        try:
            p.unlink()
        except OSError:
            pass
    if recues:
        desk.audit('unsloth56119_remises_rangees', {'natures': recues, 'par': str(acteur)[:120]})
    return recues


def ranger_cle(desk, acteur, cle, etat=None):
    """Clé d'Unsloth rangée au coffre par l'enregistrement de la connexion du moteur local (jamais affichée), chemin noté pour le lanceur."""
    from . import moteur56118 as M
    etat = _etat_sur(desk) if etat is None else etat
    actuel = M.fournisseur(desk.c) or {}
    M.enregistrer(desk, {'famille': 'unsloth', 'adresse': adresse_proposee(desk.c, etat), 'cle': cle, 'active': True,
                         'modele': str(actuel.get('model') or '')}, acteur)
    secret = str((M.fournisseur(desk.c) or {}).get('secret_file') or '')
    if secret and pilotage_installe(desk):
        tmp = dossier(desk) / ('.cle-coffre-%s.json' % secrets.token_hex(4))
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps({'chemin': secret}))
        os.replace(str(tmp), str(dossier(desk) / 'cle-coffre.json'))
    _poser(desk, cle_rangee_le=desk.now())


# ================================================================================================ sorties réseau (faites par le lanceur)
def sortie_permise(desk):
    """(permis, code) avant une demande qui télécharge : mode local strict → refus sauf prestataires admis ; puis politique de sortie."""
    from .selection_sources5697 import local_strict
    hotes = {h for _i, _n, h in PRESTATAIRES}
    if local_strict(desk):
        try:
            from .passerelle5689 import _admis
            if not hotes <= _admis(desk.c.get('state_dir'))[0]:
                return False, 'telechargement_local_strict'
        except Exception:   # noqa: BLE001 — registre illisible : refus
            return False, 'telechargement_local_strict'
    try:
        from .data_policy5689 import exiger
        for h in sorted(hotes):
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_moteur_serveur', local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def inscrire_prestataires(desk, acteur):
    """Hôtes du lanceur inscrits au registre des prestataires s'ils n'y sont pas (non admis : jamais un accès élargi ici)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for ident, nom, hote in PRESTATAIRES:
            if ident not in connus:
                enregistrer_prestataire(desk, {'id': ident, 'nom': nom, 'hote': hote, 'nature': 'logiciel', 'public': True, 'admis': False,
                                               'finalites': ['installation_moteur_serveur'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


# ================================================================================================ demandes
def _entier(v):
    if isinstance(v, bool):
        return v
    if isinstance(v, int):
        return v
    s = str(v or '').strip()
    return int(s) if re.fullmatch(r'\d{1,7}', s) else v


def _bool(v):
    return v is True or str(v or '').strip().lower() in ('1', 'true', 'on', 'oui')


def _reel(v):
    try:
        return float(str(v).replace(',', '.'))
    except (TypeError, ValueError):
        return v


def normaliser(data):
    """Valeurs du formulaire converties en types (cases, nombres) avant la validation commune ; rien d'autre n'est ajouté."""
    R = racine()
    out = {'action': data.get('action')}
    for nom in R.PARAMETRES_ACTION.get(data.get('action'), ()):
        if nom not in data or data[nom] in (None, ''):
            continue
        genre = R.PARAMETRES[nom][0]
        v = data[nom]
        if genre == 'bool':
            v = _bool(v)
        elif genre in ('entier', 'choix'):
            v = _entier(v)
        elif genre == 'reel':
            v = _reel(v)
        out[nom] = v
    return out


def demander(desk, qui, data):
    """Dépose UNE demande pour le lanceur root (mêmes contrôles qu'à la lecture par le lanceur, faits ici avant tout dépôt)."""
    from .openwebui_comptes56113 import une_fois
    R = racine()
    recevoir_remises(desk, qui[0])
    try:
        demande = R.valider_demande(normaliser(data))
    except R.Refus as ex:
        raise Stop(str(ex)) from None
    action = demande['action']
    etat = _etat_sur(desk)
    if action in ('installer', 'mettre_a_jour'):
        recap = etat.get('recapitulatif') or {}
        if not recap.get('empreinte'):
            raise Stop('recapitulatif_requis')
        if recap.get('empreinte') != demande['empreinte']:
            raise Stop('recapitulatif_perime')
    if action == 'regler' and demande.get('telecharger') is not True and demande['modele'] not in (etat.get('modeles_presents') or []):
        raise Stop('modele_a_telecharger')
    if action in ACTIONS_RESEAU or (action == 'regler' and demande.get('telecharger')):
        inscrire_prestataires(desk, qui[0])
        permis, code = sortie_permise(desk)
        if not permis:
            raise Stop(code)
    return une_fois(desk, qui[0], data.get('cle'), 'unsloth56119_' + action, {k: v for k, v in demande.items() if k not in ('id', 'par')},
                    lambda: _deposer(desk, qui, demande))


def _deposer(desk, qui, demande):
    d = dossier(desk)
    if not pilotage_installe(desk):
        raise Stop('pilotage_non_installe')
    if en_cours(desk):
        raise Stop('demande_en_cours')
    ident = secrets.token_hex(8)
    contenu = dict(demande, id=ident, par=str(qui[0])[:80], at=desk.now())
    tmp = d / ('.demande-%s.json' % ident)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps(contenu, ensure_ascii=False))
    os.replace(str(tmp), str(d / 'demande.json'))
    try:
        os.unlink(str(d / 'annulation'))
    except OSError:
        pass
    desk.audit('unsloth56119_demande', {'action': demande['action'], 'modele': demande.get('modele', ''), 'par': str(qui[0])[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur télécharge le script officiel et mesure la machine (quelques secondes).',
              'installer': 'Installation d’Unsloth Studio demandée : le serveur l’applique étape par étape (une dizaine de minutes).',
              'mettre_a_jour': 'Mise à jour d’Unsloth Studio demandée.', 'regler': 'Réglage demandé : le serveur prépare et charge le modèle.',
              'recharger': 'Rechargement demandé : le serveur recharge le modèle et mesure la part sur les cartes.',
              'demarrer': 'Démarrage demandé.', 'arreter': 'Arrêt demandé.', 'desinstaller': 'Désinstallation demandée.'}
    return {'ok': True, 'demande': ident, 'action': demande['action'], 'message': textes.get(demande['action'], 'Demande transmise au serveur.')}


def annuler(desk, qui):
    """« Annuler » : le lanceur s'arrête à la fin de l'étape en cours (ce qui est fait est gardé, rien n'est retiré sans clic)."""
    if not en_cours(desk):
        raise Stop('aucune_operation')
    p = dossier(desk) / 'annulation'
    if not os.path.lexists(p):
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        os.close(fd)
    desk.audit('unsloth56119_annulation', {'par': str(qui[0])[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


# ================================================================================================ F2 : réglage proposé
def _controle_ollama(desk):
    try:
        from .choix_modele56109 import lire
        f = lire(desk.c)['fonctions']
        for p, v in f.items():
            if (v or {}).get('connexion') == 'ollama' and 'control' in p:
                return str(v.get('modele') or '')
    except Exception:   # noqa: BLE001
        pass
    return ''


def proposition(desk, etat=None, choix=None):
    """Réglage proposé d'après la dernière mesure du lanceur (cartes, modèles d'Ollama) ; la mémoire des cartes est relue en direct."""
    R = racine()
    etat = _etat_sur(desk) if etat is None else etat
    recap = etat.get('recapitulatif') or {}
    machine = dict(recap.get('machine') or {})
    direct = cartes_en_direct(desk)
    if direct and all(c.get('vram_total') for c in direct):
        machine['cartes'] = direct
    try:
        return R.proposer(machine, recap.get('ollama_installes') or [], recap.get('ollama_charges') or [], _controle_ollama(desk), True, choix)
    except R.Refus as ex:
        raise Stop(str(ex)) from None


def appliquer(desk, qui, data):
    """« Appliquer » (ou un modèle choisi) : dépose ``regler`` avec les réglages calculés ; les rôles seront appliqués après un essai
    réussi (le modèle doit figurer dans la liste du moteur). Téléchargement compris si le modèle n'est pas là (taille et durée sur la carte)."""
    choix = str(data.get('modele') or '') or None
    p = proposition(desk, choix=choix)
    if not p.get('modele'):
        raise Stop(p.get('motif') or 'aucun_modele_ne_tient')
    etat = _etat_sur(desk)
    corps = {'action': 'regler', 'modele': p['modele'], 'contexte': p['contexte'], 'cache': p['cache'], 'creneaux': p['creneaux'],
             'vision': p['vision'], 'reflexion': False, 'telecharger': p['modele'] not in (etat.get('modeles_presents') or []), 'cle': data.get('cle')}
    out = demander(desk, qui, corps)
    _poser(desk, roles_a_appliquer=True, proposition={k: p[k] for k in ('modele', 'contexte', 'cache', 'creneaux', 'vision')}, applique_le=desk.now())
    desk.audit('unsloth56119_reglage_applique', {'modele': p['modele'], 'contexte': p['contexte'], 'creneaux': p['creneaux'], 'par': str(qui[0])[:120]})
    out['message'] = 'Réglage %s transmis au serveur%s : lancez ensuite « Essayer le moteur ».' % (
        racine().CATALOGUE[p['modele']]['nom'], ' (téléchargement du modèle compris)' if corps['telecharger'] else '')
    return out


def _alias(desk, cle):
    from . import moteur56118 as M
    R = racine()
    alias = R.CATALOGUE[cle]['alias']
    noms = M.modeles_connus(desk.c) or []
    if alias in noms:
        return alias
    proches = [n for n in noms if alias.lower() in n.lower() or R.CATALOGUE[cle]['nom'].lower() in n.lower()]
    return proches[0] if proches else (noms[0] if noms else alias)


def appliquer_roles(desk, acteur, cle):
    """Rôles proposés : Rapide et Complexe sur Unsloth, Contrôle sur Ollama (mode général) ; index et images restent sur Ollama."""
    from . import moteur56118 as M
    modele = _alias(desk, cle)
    faits = []
    for role in ('rapide', 'complexe'):
        M.appliquer_role(desk, acteur, {'role': role, 'moteur': M.ID, 'modele': modele})
        faits.append(role)
    M.appliquer_role(desk, acteur, {'role': 'controle', 'moteur': 'ollama', 'modele': ''})
    _poser(desk, roles_a_appliquer=False, roles_appliques_le=desk.now(), roles_modele=modele)
    return modele


def essayer(desk, qui):
    """« Essayer le moteur » : essai du lot E (fonctions vérifiées, modèles relevés), vitesse mesurée sur une question fictive, puis rôles
    proposés appliqués s'ils attendaient cet essai."""
    from . import moteur56118 as M
    recevoir_remises(desk, qui[0])
    if not M.fournisseur(desk.c):
        raise Stop('moteur_non_regle')
    out = M.essai(desk, qui[0])
    vitesse = mesurer_vitesse(desk)
    if vitesse:
        _poser(desk, vitesse=vitesse, vitesse_le=desk.now())
    r = reglage(desk)
    texte = out.get('message', '')
    if r.get('roles_a_appliquer') and (out.get('resultat') or {}).get('fonctions', {}).get('conversation'):
        cle = (r.get('proposition') or {}).get('modele') or (_etat_sur(desk).get('modele') or '')
        if cle in racine().CATALOGUE:
            modele = appliquer_roles(desk, qui[0], cle)
            texte += ' Rôles Rapide et Complexe sur Unsloth (%s), Contrôle sur Ollama.' % modele
    if vitesse:
        texte += ' Vitesse : %s mots/s.' % vitesse
    return {'ok': True, 'message': texte, 'vitesse': vitesse}


def mesurer_vitesse(desk):
    """Mots par seconde sur une question fictive (bouclage), ou None."""
    from . import moteur56118 as M
    f = M.fournisseur(desk.c)
    if not f:
        return None
    try:
        http = M.client(f, 120)
        corps = {'model': f.get('model') or 'default', 'stream': False, 'max_tokens': 160, 'temperature': 0,
                 'messages': [{'role': 'user', 'content': 'Question d’essai fictive : décrivez en cinq phrases une mise en demeure.'}]}
        M._reflexion(f, corps)
        if f.get('famille') == 'unsloth':
            corps['enable_tools'] = False
        debut = time.monotonic()
        d = http.json('POST', '/v1/chat/completions', corps)
        duree = max(0.001, time.monotonic() - debut)
        texte = str(d['choices'][0]['message'].get('content') or '')
        mots = len(texte.split())
        return round(mots / duree) if mots else None
    except (Stop, KeyError, IndexError, TypeError, AttributeError, ValueError):
        return None


def coller_cle(desk, qui, data):
    """Repli guidé : clé créée dans Unsloth (« Ouvrir Unsloth ») et collée ici ; rangée au coffre, jamais réaffichée."""
    cle = str(data.get('cle_unsloth') or '').strip()
    if not re.fullmatch(r'sk-unsloth-[A-Za-z0-9_-]{8,200}', cle):
        raise Stop('cle_invalide')
    ranger_cle(desk, qui[0], cle)
    desk.audit('unsloth56119_cle_collee', {'par': str(qui[0])[:120]})
    return {'ok': True, 'message': 'Clé d’Unsloth rangée au coffre. Lancez « Essayer le moteur ».'}


# ================================================================================================ progression (composant du poste)
def etat_progression(desk):
    """Forme lue par ``v56118-moteur.js`` (``GET m56118/moteur/installation``) : ``travail.etat`` en_file / en_cours / annulation, puis
    l'état final (la page se recharge)."""
    etat = _etat_sur(desk)
    d = etat.get('derniere_action') or {}
    if en_file(desk):
        return {'version': 'serveur', 'travail': {'etat': 'en_file', 'etape': 'en_file'}, 'pourcent': 0, 'message': 'En file : le serveur va commencer.'}
    if d.get('etat') == 'en_cours':
        total = ETAPES_ESTIMEES.get(d.get('action'), 5)
        n = int(d.get('etape_n') or 0)
        pourcent = min(95, int(n * 100 / max(total, 1)))
        annulation = os.path.lexists(dossier(desk) / 'annulation')
        derniere = (d.get('etapes') or [''])[-1]
        return {'version': 'serveur', 'travail': {'etat': 'annulation' if annulation else 'en_cours', 'etape': d.get('action')}, 'pourcent': pourcent,
                'message': '%s (%d %%)' % (derniere[9:] if len(derniere) > 9 else derniere, pourcent)}
    return {'version': 'serveur', 'travail': {'etat': d.get('etat') or 'aucun'}, 'pourcent': 100 if d.get('etat') == 'reussie' else 0, 'message': ''}


# ================================================================================================ relais « Ouvrir Unsloth » (administrateur)
def relais(env, desk, prefix, chemin, methode):
    """Interface d'Unsloth Studio relayée par AxiorHub (administrateur, 127.0.0.1 seulement, aucun tunnel SSH) : GET et POST, adresses
    absolues réécrites sous le relais. À VÉRIFIER sur une vraie installation (l'interface d'Unsloth doit accepter un chemin de base)."""
    import http.client
    etat = _etat_sur(desk)
    port = etat.get('port')
    if type_installation(desk.c) != 'paquet' or not isinstance(port, int):
        raise Stop('relais_indisponible')
    chemin = '/' + str(chemin or '').lstrip('/')
    if '..' in chemin or '\\' in chemin or not re.fullmatch(r'[/A-Za-z0-9._~%!$&\'()*+,;=:@?-]*', chemin):
        raise Stop('introuvable')
    corps = None
    if methode == 'POST':
        n = int(env.get('CONTENT_LENGTH') or 0)
        if n > 200_000:
            raise Stop('requete_trop_longue')
        corps = env['wsgi.input'].read(n)
    base = prefix + '/api440/m56118/moteur/' + RELAIS
    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=30)
    try:
        entetes = {'Accept': env.get('HTTP_ACCEPT') or '*/*'}
        if corps is not None:
            entetes['Content-Type'] = env.get('CONTENT_TYPE') or 'application/json'
        if env.get('HTTP_COOKIE'):
            entetes['Cookie'] = env['HTTP_COOKIE']
        if env.get('HTTP_AUTHORIZATION', '').startswith('Bearer '):
            entetes['Authorization'] = env['HTTP_AUTHORIZATION']
        conn.request(methode, chemin, body=corps, headers=entetes)
        r = conn.getresponse()
        brut = r.read(20_000_000)
        genre = r.getheader('Content-Type') or 'application/octet-stream'
        if genre.startswith(('text/html', 'application/javascript', 'text/javascript', 'text/css')):
            texte = brut.decode('utf-8', 'replace')
            texte = re.sub(r'((?:src|href|action)=["\'])/(?!/)', r'\1' + base + '/', texte)
            brut = texte.encode('utf-8')
        sortants = [('Cache-Control', 'private, no-store')]
        for n, v in r.getheaders():
            if n.lower() == 'location' and v.startswith('/'):
                sortants.append(('Location', base + v))
            elif n.lower() == 'set-cookie':
                sortants.append(('Set-Cookie', re.sub(r'(?i)path=/[^;]*', 'Path=' + base, v)))
        return {'status': '%d %s' % (r.status, r.reason), 'kind': genre, 'body': brut, 'headers': sortants}
    except OSError:
        raise Stop('relais_indisponible') from None
    finally:
        conn.close()


# ================================================================================================ routes (sous m56118/moteur/serveur/)
def allowed(role, method, reste):
    reste = str(reste or '').split('?', 1)[0].strip('/')
    if reste.startswith(RELAIS):
        return role == 'administrateur' and method in ('GET', 'POST')
    if method in ('GET', 'HEAD'):
        return role == 'administrateur' and reste in LECTURES
    return method == 'POST' and role == 'administrateur' and (reste in ECRITURES or reste.startswith('serveur/entrainement'))


def api(env, desk, auth, prefix, reste, method, acteur):
    """Rend un dict de réponse (comme ``moteur56118._json``) ; ``Stop`` est traduit par l'appelant."""
    from .moteur56118 import _json
    reste = str(reste or '').split('?', 1)[0].strip('/')
    if reste.startswith(RELAIS):
        return relais(env, desk, prefix, reste[len(RELAIS):] + (('?' + env['QUERY_STRING']) if env.get('QUERY_STRING') else ''), method)
    if method in ('GET', 'HEAD'):
        etat = lire_etat(desk)
        return _json({'etat': etat, 'progression': etat_progression(desk), 'type': type_installation(desk.c), 'reglage': {
            k: v for k, v in reglage(desk).items() if k not in ('mot_de_passe',)}})
    from .web440 import check_post
    data = check_post(env, auth) or {}
    if reste == 'serveur/demander':
        return _json(demander(desk, acteur, data))
    if reste == 'serveur/annuler':
        return _json(annuler(desk, acteur))
    if reste == 'serveur/appliquer':
        return _json(appliquer(desk, acteur, data))
    if reste == 'serveur/essai':
        return _json(essayer(desk, acteur))
    if reste == 'serveur/cle':
        return _json(coller_cle(desk, acteur, data))
    if reste.startswith('serveur/entrainement'):
        from . import entrainement56119
        return _json(entrainement56119.api(desk, acteur, reste[len('serveur/entrainement'):].strip('/'), data))
    raise Stop('introuvable')


# ================================================================================================ écran (Paramètres › IA)
def _go(n):
    n = float(n or 0)
    return ('%.2f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else ('%.0f Mo' % (n / 1e6))


def _form(action, contenu, bouton, confirmation='', classe='ghost', api='serveur/demander', id_=''):
    return ('<form class="m5-form m5-inline m119u-form" data-api="m56118/moteur/%s" data-reload="1"%s%s>'
            '<input type="hidden" name="cle" value="%s"><input type="hidden" name="action" value="%s">%s'
            '<button class="ax-btn %s" type="submit">%s</button></form>') % (
        api, (' data-confirm="%s"' % e(confirmation, quote=True)) if confirmation else '', (' id="%s"' % id_) if id_ else '',
        e(secrets.token_urlsafe(18), quote=True), e(action, quote=True), contenu, classe, e(bouton))


def _journal_html(derniere, ouvert=False):
    etapes = list((derniere or {}).get('etapes') or [])[-30:]
    if not etapes:
        return ''
    return '<details class="m118-journal m119u-journal"%s><summary>Journal de la dernière opération</summary><pre>%s</pre></details>' % (
        ' open' if ouvert else '', e('\n'.join(str(x) for x in etapes)))


def _alerte_derniere(derniere):
    if not derniere or derniere.get('etat') in (None, 'en_cours', 'reussie'):
        return ''
    titre = {'annulee': 'Opération annulée', 'refusee': 'Demande refusée', 'echec': 'Échec'}.get(derniere.get('etat'), 'Opération')
    return '<p class="ax-alert m118-alerte" role="status" data-m119u-derniere="%s"><strong>%s</strong> : %s</p>' % (
        e(str(derniere.get('etat')), quote=True), e(titre), e(message(derniere.get('motif') or derniere.get('etat'))))


def _recapitulatif_html(recap):
    R = racine()
    m = recap.get('machine') or {}
    cartes = m.get('cartes') or []
    ligne_cartes = ', '.join('%s %s (%s)' % (c.get('fabricant', '').upper(), c.get('gfx') or c.get('device') or '', _go(c.get('vram_total'))) for c in cartes) or 'aucune'
    lignes = [('Programme', 'Unsloth Studio, script officiel (unsloth.ai), sans PyTorch'),
              ('Moteur de calcul', '%s — %s' % (LIBELLES_MOTEUR.get(m.get('moteur'), m.get('moteur') or '—'), m.get('raison') or '')),
              ('Cartes mesurées', ligne_cartes),
              ('Compte et dossier', 'compte système « unsloth », %s' % R.STUDIO)]
    if cartes:
        lignes.append(('Accès aux cartes', 'groupes « render » et « video »'))
    if recap.get('paquets_vulkan'):
        lignes.append(('Paquets du système', 'mesa-vulkan-drivers, libvulkan1'))
    lignes += [('Adresse', '127.0.0.1:%s (premier port libre à partir de %d)' % (m.get('port') or '—', R.PORT_DEBUT)),
               ('Outils d’Unsloth', 'coupés d’office (--disable-tools) : le bac à sable n’est pas actif sur ce serveur' if recap.get('outils_coupes')
                else 'recherche web seulement, sur autorisation d’AxiorHub (bac à sable actif)'),
               ('Espace disque', 'environ %s nécessaires · %s disponibles' % (_go(recap.get('espace_estime')), _go(m.get('disque_libre')))),
               ('Durée estimée', 'environ %d minutes' % int(recap.get('duree_estimee_min') or 15)),
               ('Empreinte SHA-256 du script', recap.get('empreinte') or '—')]
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), ('<code class="m119u-empreinte">%s</code>' % e(b)) if a.startswith('Empreinte')
                                                                   else e(b)) for a, b in lignes)
    return ('<div class="table"><table class="vf-table m118-table m119u-recap"><tbody>%s</tbody></table></div>'
            '<p class="ax-muted">Le script officiel n’a pas d’empreinte publiée : elle est calculée par le serveur, montrée ici et gardée au journal. '
            '« Installer » ne lance que ce script-là.</p>') % corps


def _proposition_html(desk, etat, p):
    R = racine()
    if not p.get('modele'):
        return '<div class="m119u-carte" id="m119u-proposition"><h4>Réglage proposé</h4><p class="ax-alert" role="status">%s</p></div>' % e(
            message(p.get('motif') or 'aucun_modele_ne_tient'))
    m = R.CATALOGUE[p['modele']]
    presents = etat.get('modeles_presents') or []
    a_telecharger = p['modele'] not in presents
    r = reglage(desk)
    vitesse = ('%s mots/s (dernier essai)' % r['vitesse']) if r.get('vitesse') else 'mesurée au premier essai'
    roles = 'Rapide et Complexe sur Unsloth · Contrôle sur un petit modèle d’Ollama · index de recherche et images sur Ollama'
    lignes = [('Modèle', '%s %s%s' % (m['nom'], m['quantification'], ' (à experts)' if m['experts'] else '')),
              ('Taille', _go(p['taille'])), ('Part sur les cartes prévue', '%d %%' % round(p['part_prevue'] * 100)),
              ('Mémoire des cartes', '%s nécessaires sur %s utilisables (%d carte%s)' % (_go(p['besoin']['total']), _go(p['disponible']), p['cartes'],
                                                                                         's' if p['cartes'] > 1 else '')),
              ('Contexte', '%d (cache %s, %d créneau%s)' % (p['contexte'], p['cache'], p['creneaux'], 'x' if p['creneaux'] > 1 else '')),
              ('Vision', 'sur Ollama (coupée ici)' if not p['vision'] else 'sur ce moteur'), ('Réflexion', 'coupée'),
              ('Répartition', 'automatique sur toutes les cartes'), ('Vitesse attendue', vitesse),
              ('Réserve laissée à Ollama', _go(p['reserve_ollama'])), ('Rôles proposés', roles)]
    if a_telecharger:
        durees = ' · '.join('environ %d min à %s' % (max(1, round(p['taille'] / d / 60)), lib) for d, lib in DEBITS)
        lignes.append(('Téléchargement', '%s depuis Hugging Face (%s), %s' % (_go(p['taille']), m['depot'], durees)))
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(b)) for a, b in lignes)
    autres = ''
    for l in p.get('catalogue') or ():
        b = R.besoin(l['modele'], 32768, 'q8_0', 1, p['vision'])
        autres += ('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>') % (
            e(l['nom']), e(_go(l['taille'])), e(_go(b['total'])), e('tient entièrement sur les cartes' if l['tient'] else 'ne tient pas entièrement'),
            _form('regler', '<input type="hidden" name="modele" value="%s">' % e(l['modele'], quote=True), 'Choisir', api='serveur/appliquer'))
    bouton = 'Télécharger et appliquer' if a_telecharger else 'Appliquer'
    return ('<div class="m119u-carte" id="m119u-proposition" data-m119u-modele="%s"><h4>Réglage proposé</h4>'
            '<div class="table"><table class="vf-table m118-table m119u-reglage"><tbody>%s</tbody></table></div>'
            '<div class="m118-boutons">%s</div>'
            '<details class="m119u-choisir"><summary>Choisir moi-même</summary><p class="ax-muted">Même calcul pour chaque modèle du catalogue qualifié '
            '(contexte 32 768, cache q8_0, un créneau).</p><div class="table"><table class="vf-table m118-table"><thead><tr><th scope="col">Modèle</th>'
            '<th scope="col">Taille</th><th scope="col">Mémoire des cartes nécessaire</th><th scope="col">Calcul</th><th scope="col">Choix</th></tr></thead>'
            '<tbody>%s</tbody></table></div></details></div>') % (
        e(p['modele'], quote=True), corps, _form('regler', '', bouton, classe='', api='serveur/appliquer', id_='m119u-appliquer'), autres)


def _chargement_html(desk, etat):
    ch = etat.get('chargement') or {}
    if not ch or ch.get('part') is None:
        if etat.get('modele'):
            return ('<div class="m119u-carte" id="m119u-chargement"><h4>Chargement sur les cartes</h4><p class="ax-muted">Aucun chargement lu dans le '
                    'journal du moteur. Si Unsloth ne charge pas le modèle seul, chargez-le dans Unsloth (« Ouvrir Unsloth »), puis cliquez sur '
                    '« Recharger sur les cartes ».</p></div>')
        return ''
    r = reglage(desk)
    part = round(float(ch['part']) * 100)
    vitesse = (' · %s mots/s' % r['vitesse']) if r.get('vitesse') else ''
    corps = '<p class="m119u-part" data-m119u-part="%d"><strong>%d %% sur les cartes</strong>%s%s</p>' % (
        part, part, e(vitesse), (' · <span>%s couches sur les cartes</span>' % e(ch['couches'])) if ch.get('couches') else '')
    if ch.get('avertir'):
        corps += ('<p class="ax-alert m119u-avertissement" role="status" data-m119u-avertissement="hors_cartes">Une partie du modèle n’a pas trouvé de '
                  'place sur les cartes (Ollama les occupait) : %s restés en mémoire ordinaire.</p>%s') % (
            e(_go(ch.get('hors_cartes_octets'))), _form('recharger', '<input type="hidden" name="liberer" value="1">', 'Libérer les cartes et recharger',
                                                        'Ollama va décharger ses modèles (le conteneur reste en marche), puis le modèle d’Unsloth sera rechargé.',
                                                        classe='', id_='m119u-liberer'))
    detail = ch.get('detail') or {}
    if detail:
        corps += '<p class="ax-muted">%s</p>' % e(' · '.join('%s : %s Mio' % (k, v) for k, v in sorted(detail.items())))
    return '<div class="m119u-carte" id="m119u-chargement"><h4>Chargement sur les cartes</h4>%s</div>' % corps


def _openwebui_alerte(desk, etat):
    try:
        from .openwebui_reglage56114 import CLE
        base = str((desk.settings(CLE, None) or {}).get('base') or '')
    except Exception:   # noqa: BLE001
        base = ''
    if not base:
        return ''
    tailles = {str(m.get('nom') or ''): int(m.get('taille') or 0) for m in ((etat.get('recapitulatif') or {}).get('ollama_installes') or [])}
    if tailles.get(base, 0) < GROS_MODELE:
        return ''
    return ('<p class="ax-alert m119u-openwebui" role="status">Open WebUI est réglé sur un gros modèle d’Ollama (%s, %s) : chaque conversation le '
            'recharge sur les cartes et en chasse Unsloth. Choisissez un modèle plus petit ou le moteur local dans Paramètres › Open WebUI.</p>') % (
        e(base), e(_go(tailles[base])))


def _acces_html(desk, prefix, etat):
    from . import moteur56118 as M
    f = M.fournisseur(desk.c) or {}
    lignes = []
    if f.get('secret_file') and f.get('famille') == 'unsloth':
        lignes.append('<li data-m119u-cle="coffre">Clé d’accès d’AxiorHub : au coffre (jamais affichée).</li>')
    elif os.path.lexists(dossier(desk) / 'remise-cle.json'):
        lignes.append('<li data-m119u-cle="remise">Clé d’accès créée par l’installation : rangée au coffre à votre prochain clic.</li>')
    else:
        lignes.append('<li data-m119u-cle="a_creer">Clé d’accès à créer : Unsloth ne permet pas de la créer seul sur cette version.</li>')
    if etat.get('mot_de_passe') == 'remplace':
        lignes.append('<li>Mot de passe initial d’Unsloth remplacé par un mot de passe aléatoire, au coffre.</li>')
    elif etat.get('installe'):
        lignes.append('<li>Mot de passe initial gardé au coffre : changez-le dans Unsloth dans l’heure (sinon Unsloth s’arrête).</li>')
    guide = ''
    if not (f.get('secret_file') and f.get('famille') == 'unsloth') and not os.path.lexists(dossier(desk) / 'remise-cle.json'):
        guide = ('<p class="ax-muted">Un seul geste : « Ouvrir Unsloth » (relayé par AxiorHub, aucun tunnel SSH), <em>Settings › API keys › New</em>, puis '
                 'collez la clé ici.</p><p><a class="ax-btn ghost" href="%s" target="_blank" rel="noopener">Ouvrir Unsloth</a></p>'
                 '<form class="m5-form m119u-form" data-api="m56118/moteur/serveur/cle" data-reload="1" autocomplete="off">'
                 '<label for="m119u-cle">Clé d’Unsloth</label><input id="m119u-cle" name="cle_unsloth" type="password" autocomplete="new-password" '
                 'maxlength="220" spellcheck="false"><button class="ax-btn" type="submit">Ranger au coffre</button></form>') % e(
            prefix + '/api440/m56118/moteur/' + RELAIS + '/', quote=True)
    return '<div class="m119u-carte" id="m119u-acces"><h4>Accès</h4><ul class="m119u-liste">%s</ul>%s</div>' % (''.join(lignes), guide)


def _etat_direct_html(desk, etat):
    cartes = cartes_en_direct(desk) or ((etat.get('recapitulatif') or {}).get('machine') or {}).get('cartes') or []
    mem = ' · '.join('%s : %s / %s' % (c['carte'], _go(c.get('vram_utilisee')), _go(c.get('vram_total'))) for c in cartes if c.get('vram_total')) or 'non mesurée'
    r = reglage(desk)
    service = etat.get('service') or 'absent'
    return ('<p class="m118-processus m119u-direct" data-m119u-service="%s"><span class="m118-badge m118-proc-%s">%s</span> · <span>Unsloth Studio</span> · '
            '<span>127.0.0.1:%s</span> · <span>%s</span> · <span>Mémoire des cartes : %s</span> · <span>Dernier essai : %s</span>%s</p>') % (
        e(service, quote=True), 'en_marche' if service == 'actif' else 'arrete', e(ETATS_SERVICE.get(service, service)), e(str(etat.get('port') or '—')),
        e(LIBELLES_MOTEUR.get(etat.get('moteur'), etat.get('moteur') or '—')), e(mem), e(('%s mots/s' % r['vitesse']) if r.get('vitesse') else 'aucun'),
        ' · <span>outils coupés (bac à sable inactif)</span>' if etat.get('outils_coupes') else '')


def _entretien_html(etat):
    recap = etat.get('recapitulatif') or {}
    maj = _form('preparer', '', 'Préparer la mise à jour')
    if recap.get('empreinte') and recap.get('empreinte') != etat.get('empreinte_installee'):
        maj = _form('mettre_a_jour', '<input type="hidden" name="empreinte" value="%s"><span class="ax-muted">Script %s…</span> ' % (
            e(recap['empreinte'], quote=True), e(recap['empreinte'][:12])), 'Mettre à jour Unsloth',
                    'Mettre à jour Unsloth Studio avec le même moteur de calcul ? Le moteur est indisponible quelques minutes.')
    return ('<div class="m119u-carte" id="m119u-entretien"><h4>Entretien</h4><div class="m118-boutons">%s%s%s%s'
            '<a class="ax-btn ghost" href="#m119u-proposition">Changer de modèle</a></div>'
            '<form class="m5-form m119u-form m118-desinstaller" data-api="m56118/moteur/serveur/demander" data-reload="1" data-confirm="%s">'
            '<input type="hidden" name="cle" value="%s"><input type="hidden" name="action" value="desinstaller">'
            '<label class="m118-case"><input type="checkbox" name="supprimer_modeles"> Supprimer aussi les modèles téléchargés</label>'
            '<button class="ax-btn ghost" type="submit">Désinstaller</button></form></div>') % (
        _form('demarrer', '', 'Démarrer'), _form('arreter', '', 'Arrêter', 'Arrêter Unsloth Studio ? Les rôles réglés sur lui passeront par Ollama.'),
        _form('recharger', '', 'Recharger sur les cartes'), maj,
        e('Désinstaller Unsloth Studio de ce serveur ? Le programme est retiré ; les modèles ne le sont que si la case est cochée.', quote=True),
        e(secrets.token_urlsafe(18), quote=True))


def marche_secours_html(desk=None):
    """R1 : marche manuelle du serveur installé par paquet (documentation de secours, ``docs/MOTEUR-LOCAL-SERVEUR.md``)."""
    adresse = adresse_proposee((desk.c if desk else {'moteur56118_installation': 'paquet'}))
    return ('<details class="m119u-secours"><summary>Installation à la main (secours)</summary><p class="m118-etat" data-m118-etat="serveur_paquet">'
            'Serveur installé par le paquet (services axiorhub-mail-*) : AxiorHub n’est pas en conteneur, le moteur local s’y joint à l’adresse de '
            'bouclage. Marche détaillée dans docs/MOTEUR-LOCAL-SERVEUR.md.</p><ol class="m118-etapes">'
            '<li>Compte « unsloth » dédié, script officiel avec <code>UNSLOTH_NO_TORCH=1</code> et <code>UNSLOTH_STUDIO_HOME=/opt/unsloth/studio</code> ; '
            'la commande est <code>/opt/unsloth/studio/bin/unsloth</code> (le script ne modifie pas le PATH).</li>'
            '<li>Port libre vérifié avec <code>ss -ltnp</code> (8888 est souvent pris, par Jitsi par exemple) ; service systemd '
            '<code>unsloth studio -H 127.0.0.1 -p &lt;port&gt;</code>, avec <code>--disable-tools</code> si AppArmor bloque bubblewrap.</li>'
            '<li>Carte AMD sans ROCm : moteur sur le processeur, ou voie Vulkan (<code>UNSLOTH_LLAMA_CPP_BACKEND=vulkan</code>, groupe « render »).</li>'
            '<li>Clé créée dans Unsloth (tunnel SSH vers le port), puis ici : type Unsloth Studio, adresse <code>%s</code>, clé, Enregistrer ; '
            'avec <code>--disable-tools</code>, décochez « Unsloth sépare la recherche web… ».</li></ol></details>') % e(adresse)


def section_html(desk, prefix):
    """Bloc du serveur installé par paquet : récapitulatif et « Installer », progression, réglage proposé, chargement, accès, entretien.
    Lecture seule : ``etat.json``, ``/sys`` et la base ; aucun appel réseau."""
    titre = '<h3 id="m118-installation-titre">Unsloth Studio sur ce serveur</h3>'
    if not pilotage_installe(desk):
        return ('<div class="m118-installation" id="m118-installation" data-m119u-type="paquet">%s<p class="ax-alert" role="status">%s</p>%s</div>') % (
            titre, e(MESSAGES['pilotage_non_installe']), marche_secours_html(desk))
    try:
        etat = lire_etat(desk)
    except Stop:
        return '<div class="m118-installation" id="m118-installation" data-m119u-type="paquet">%s<p class="ax-alert">%s</p>%s</div>' % (
            titre, e(MESSAGES['etat_illisible']), marche_secours_html(desk))
    derniere = etat.get('derniere_action') or {}
    if en_cours(desk, etat):
        prog = etat_progression(desk)
        corps = ('<div class="m118-progression" data-m118-progression data-m118-etat-travail="%s"><p><strong>%s</strong></p>'
                 '<progress max="100" value="%d" aria-labelledby="m118-installation-titre"></progress>'
                 '<p class="m5-status" role="status" aria-live="polite" data-m118-message>%s</p>%s</div>') % (
            e(prog['travail']['etat'], quote=True), e({'preparer': 'Préparation du récapitulatif', 'installer': 'Installation d’Unsloth Studio',
                                                       'regler': 'Réglage du modèle', 'recharger': 'Rechargement sur les cartes',
                                                       'mettre_a_jour': 'Mise à jour d’Unsloth Studio', 'desinstaller': 'Désinstallation'}.get(
                derniere.get('action') if derniere.get('etat') == 'en_cours' else '', 'Opération sur le moteur local')), prog['pourcent'],
            e(prog['message']), ('<form class="m5-form m118-annuler" data-api="m56118/moteur/serveur/annuler" data-reload="1" data-confirm="%s">'
                                 '<button class="ax-btn ghost" type="submit">Annuler</button></form>') % e(
                'Annuler ? Le serveur s’arrête à la fin de l’étape en cours ; ce qui est fait est gardé.', quote=True))
        return '<div class="m118-installation" id="m118-installation" data-m119u-type="paquet">%s%s%s</div>' % (titre, corps, _journal_html(derniere, True))
    alerte = _alerte_derniere(derniere)
    if not etat.get('installe'):
        recap = etat.get('recapitulatif') or {}
        intro = ('<p class="m118-etat" data-m118-etat="non_installe"><strong>Unsloth Studio n’est pas installé.</strong> AxiorHub choisit seul le moteur de '
                 'calcul, le port, la coupure des outils et les réglages ; rien n’est installé avant le clic sur « Installer ».</p>')
        if not recap.get('empreinte'):
            corps = intro + '<div class="m118-boutons">%s</div>' % _form('preparer', '', 'Préparer l’installation', classe='', id_='m119u-preparer')
        else:
            corps = (intro + '<h4>Récapitulatif</h4>' + _recapitulatif_html(recap) + '<div class="m118-boutons">%s%s</div>') % (
                _form('installer', '<input type="hidden" name="empreinte" value="%s">' % e(recap['empreinte'], quote=True), 'Installer', classe='',
                      id_='m119u-installer'), _form('preparer', '', 'Mesurer de nouveau'))
        return '<div class="m118-installation" id="m118-installation" data-m119u-type="paquet">%s%s%s%s%s</div>' % (
            titre, alerte, corps, _journal_html(derniere), marche_secours_html(desk))
    try:
        p = proposition(desk, etat)
    except Stop as ex:
        p = {'modele': '', 'motif': str(ex)}
    essai = ('<form class="m5-form m5-inline m119u-form" data-api="m56118/moteur/serveur/essai" data-reload="1" id="m119u-essai">'
             '<button class="ax-btn ghost" type="submit">Essayer le moteur</button><span class="ax-muted"> Question fictive : conversation, JSON, vision '
             '(120 s pour la première image), vitesse ; puis rôles proposés.</span></form>')
    corps = (_etat_direct_html(desk, etat) + _openwebui_alerte(desk, etat) + _acces_html(desk, prefix, etat) + _chargement_html(desk, etat) +
             _proposition_html(desk, etat, p) + essai + _entretien_html(etat))
    try:
        from . import entrainement56119
        corps += entrainement56119.section_html(desk, prefix, etat)
    except ImportError:
        pass
    return '<div class="m118-installation" id="m118-installation" data-m119u-type="paquet">%s%s%s%s%s</div>' % (
        titre, alerte, corps, _journal_html(derniere), marche_secours_html(desk))

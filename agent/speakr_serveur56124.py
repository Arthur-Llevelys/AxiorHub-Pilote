"""5.6.124 (lot 6) : Speakr installé en quelques clics sur le serveur installé par paquet — côté interface (Paramètres › Réunions,
administrateur). Speakr transcrit les réunions en identifiant les intervenants (diarisation) ; la page « Réunions » s'en sert quand il est
installé et configuré (``speakr56124``), sinon elle garde la transcription locale d'AxiorHub.

Même modèle que DocuSeal (``docuseal_serveur56121``) : l'interface n'a aucun droit root ; elle dépose une demande que le lanceur root
``configure-speakr-serveur.py`` (unités ``axiorhub-speakr-demande.path`` et ``.service``) traite en ne retenant qu'une liste fermée d'actions
(relue ici par ``importlib`` : ``valider_demande``, aucune copie) ; elle lit l'état qu'il écrit (``etat.json``, sans secret).

1. **Préparer** : Docker, carte graphique (facultative), port local, disque, mémoire ; récapitulatif (versions figées, empreintes des deux
   images, port, disque, sorties réseau) avant toute action.
2. **Installer** : les deux empreintes montrées partent avec la demande ; Speakr n'écoute que sur 127.0.0.1, son service de transcription n'a
   aucun port publié ; aucun fournisseur de transcription ni de modèle.
3. **Configurer** : résumés de Speakr par l'Ollama du cabinet (modèle local) ; le lanceur crée le compte et la clé d'API d'AxiorHub et la
   remet UNE fois ; l'interface la range au coffre (``vault567``) et efface la remise ; jamais affichée. Essai sur un enregistrement FICTIF.
4. **Diarisation pyannote** : l'avocat accepte LUI-MÊME les conditions des modèles pyannote sur Hugging Face, puis colle son jeton, rangé au
   coffre (jamais affiché) ; seul le CHEMIN du coffre est déposé pour le lanceur (``hf-coffre.json``). Lente sans carte graphique : dit.

**Bientôt disponible** : tant que le lanceur n'est pas qualifié sur un vrai serveur (``QUALIFIE`` faux, raisons dans ``RESTE_A_QUALIFIER``),
la section l'écrit et n'affiche AUCUN bouton ; ``demander`` refuse toute demande (``speakr_non_qualifie``).

Sorties réseau : faites par le lanceur root (Docker Hub à l'installation ; huggingface.co pour les modèles) ; avant le dépôt d'une demande
qui télécharge, ``sortie_permise`` applique le mode local strict (refus sauf hôtes admis) puis ``data_policy5689.exiger``. Aucun appel
réseau à l'affichage ; aucune écriture pendant une lecture. Routes (administrateur, POST, CSRF) servies par la page « Réunions »
(``m56113/reunions/speakr/...``).
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets

from .common import Stop

ROOT = Path(__file__).resolve().parents[1]
NOM_DOSSIER = 'speakr-serveur'
ACTIONS_RESEAU = ('installer', 'diarisation')
PRESTATAIRES = (('docker_hub', 'Docker Hub (images officielles)', 'registry-1.docker.io'),
                ('hugging_face', 'Hugging Face (modèles Whisper et pyannote)', 'huggingface.co'))
FINALITE = 'installation_speakr_serveur'
API = 'm56113/reunions/'
ROUTES = ('speakr/demander', 'speakr/annuler', 'speakr/relier', 'speakr/diarisation', 'speakr/essai', 'speakr/essai-resultat', 'speakr/etat')
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETATS_OPERATION = {'en_cours': 'en cours', 'reussie': 'réussie', 'refusee': 'refusée', 'echec': 'en échec', 'annulee': 'annulée'}
LIBELLES_ACTION = {'preparer': 'Préparer l’installation', 'installer': 'Installer', 'configurer': 'Configurer', 'diarisation': 'Diarisation',
                   'demarrer': 'Démarrer', 'arreter': 'Arrêter', 'desinstaller': 'Désinstaller'}
LIENS_HF = tuple('https://huggingface.co/' + m for m in ('pyannote/speaker-diarization-community-1', 'pyannote/segmentation-3.0',
                                                          'pyannote/speaker-diarization-3.1'))
MESSAGES = {
    'speakr_non_qualifie': 'L’installation de Speakr depuis AxiorHub sera proposée après l’essai réel sur un serveur du cabinet. En attendant, '
                           'la page « Réunions » transcrit avec la transcription locale d’AxiorHub (sans identification des intervenants).',
    'installation_poste': 'Sur un poste Windows ou macOS, Speakr n’est pas proposé : il s’installe sur le serveur Linux du cabinet. La page '
                          '« Réunions » garde la transcription locale d’AxiorHub.',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de Speakr en quelques clics n’est proposée que sur un '
                              'serveur installé par paquet.',
    'pilotage_non_installe': 'Le pilotage de Speakr depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur Speakr est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de Speakr indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'telechargement_local_strict': 'Mode local strict : admettez registry-1.docker.io et huggingface.co au registre des prestataires (Paramètres › '
                                   'Confidentialité) avant d’installer Speakr.',
    'empreinte_a_relever': 'Les empreintes des images de Speakr n’ont pas été relevées pour cette version d’AxiorHub : installation refusée.',
    'confirmation_requise': 'Cochez « Je confirme la désinstallation » pour désinstaller Speakr.',
    'confirmation_donnees_requise': 'Supprimer les données efface les enregistrements et transcriptions gardés par Speakr : cochez aussi « Je sais que '
                                    'c’est définitif ».',
    'licence_hf_requise': 'Acceptez vous-même les conditions des trois modèles pyannote sur Hugging Face, puis cochez la case.',
    'jeton_hf_invalide': 'Jeton Hugging Face refusé : il commence par « hf_ » (jeton de lecture créé dans les réglages de votre compte Hugging Face).',
    'jeton_hf_absent': 'Collez d’abord votre jeton Hugging Face.',
    'speakr_non_installe': 'Speakr n’est pas installé sur ce serveur.', 'speakr_deja_installe': 'Speakr est déjà installé.',
    'speakr_non_configure': 'Speakr n’est pas encore configuré et relié (étape 3).',
    'cle_api_requise': 'Aucune clé d’API remise par le serveur : cliquez d’abord sur « Configurer », ou collez une clé créée dans Speakr.',
    'cle_api_invalide': 'Clé d’API refusée.', 'livraison_illisible': 'La clé remise par le serveur est illisible : refaites « Configurer ».',
    'speakr_aucun_essai': 'Aucun essai en cours : lancez d’abord l’essai.',
    'speakr_cle_refusee': 'Speakr refuse la clé d’API : refaites « Configurer ».', 'speakr_injoignable': 'Speakr ne répond pas sur la boucle locale du serveur.',
    'speakr_adresse_non_locale': 'Adresse de Speakr refusée : AxiorHub ne joint Speakr que sur la boucle locale (127.0.0.1).',
    'speakr_reponse_invalide': 'Réponse inattendue de Speakr.',
    'action_inconnue': 'Action inconnue.', 'valeur_invalide': 'Valeur refusée.', 'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.', 'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé sur le serveur.', 'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre trouvé pour Speakr.', 'port_pris': 'Le port prévu a été pris entre-temps : préparez de nouveau l’installation.',
    'carte_graphique_absente': 'Aucune carte graphique utilisable par Docker : décochez « Utiliser la carte graphique ».',
    'telechargement_image_echoue': 'Une image n’a pas pu être téléchargée (réseau ou Docker Hub) : rien n’a été installé.',
    'empreinte_image_differente': 'Une image reçue n’a pas l’empreinte attendue : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'Les empreintes ne correspondent pas au récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'reseau_docker_non_cree': 'Le réseau Docker privé de Speakr n’a pas pu être créé.',
    'demarrage_speakr_echoue': 'Speakr n’a pas démarré : voir le journal.', 'arret_speakr_echoue': 'Speakr ne s’est pas arrêté : voir le journal.',
    'speakr_ne_repond_pas': 'Speakr a démarré mais ne répond pas sur la boucle locale : voir le journal.',
    'ecoute_non_locale': 'Speakr écoutait sur une autre adresse que la boucle locale : il a été arrêté par sécurité.',
    'cle_api_non_creee': 'La clé d’API de Speakr n’a pas pu être créée : voir le journal.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de Speakr est modifiable par un autre compte que root : opération refusée.',
    'lien_refuse': 'Un lien symbolique a été trouvé à la place d’un fichier attendu : opération refusée.', 'route_inconnue': 'Action inconnue.',
    'role_insuffisant': 'Réservé à l’administrateur.',
}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return 'Action impossible.'


def racine():
    """Module ``configure-speakr-serveur.py`` du dépôt : liste fermée, validation, versions figées (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-speakr-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_speakr_serveur56124', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def type_installation(config=None):
    """« paquet », « conteneur » ou « poste » ; réglable (``speakr56124_installation``) pour les essais."""
    force = str((config or {}).get('speakr56124_installation') or '')
    if force in ('paquet', 'conteneur', 'poste'):
        return force
    from .chatgpt5697 import est_poste
    if est_poste():
        return 'poste'
    from .unsloth_serveur56119 import type_installation as t
    return t(config)


def dossier(desk):
    return Path(str(desk.c['state_dir'])) / NOM_DOSSIER


def pilotage_installe(desk):
    d = dossier(desk)
    return d.is_dir() and not d.is_symlink()


def reste_a_qualifier():
    return list(racine().RESTE_A_QUALIFIER)


def disponible(desk):
    """(proposée, code) : seulement qualifiée, sur un serveur installé par paquet, pilotage installé."""
    if not racine().QUALIFIE:
        return False, 'speakr_non_qualifie'
    genre = type_installation(desk.c)
    if genre != 'paquet':
        return False, 'installation_poste' if genre == 'poste' else 'installation_conteneur'
    if not pilotage_installe(desk):
        return False, 'pilotage_non_installe'
    return True, ''


def lire_etat(desk):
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


def en_cours(desk, etat=None):
    etat = _etat_sur(desk) if etat is None else etat
    return os.path.lexists(dossier(desk) / 'demande.json') or ((etat.get('derniere_action') or {}).get('etat') == 'en_cours')


def sortie_permise(desk):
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
            exiger(desk.c, 'mise_a_jour', h, finalite=FINALITE, local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def inscrire_prestataires(desk, acteur):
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
                                               'finalites': [FINALITE], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — commodité ; la politique des données reste appliquée
        pass


def _vrai(v):
    return v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')


def _normaliser(data):
    out = {'action': data.get('action')}
    R = racine()
    for nom in R.PARAMETRES_ACTION.get(data.get('action'), ()):
        if nom not in data or data[nom] in (None, ''):
            continue
        v = data[nom]
        if R.PARAMETRES[nom] == 'bool':
            v = _vrai(v)
        out[nom] = v.strip() if isinstance(v, str) else v
    return out


def demander(desk, acteur, data):
    """Dépose UNE demande pour le lanceur root (mêmes contrôles qu'à la lecture par le lanceur, faits ici avant tout dépôt)."""
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    data = data if isinstance(data, dict) else {}
    R = racine()
    if data.get('action') == 'desinstaller':
        if not _vrai(data.get('confirmer')):
            raise Stop('confirmation_requise')
        if _vrai(data.get('supprimer_donnees')) and not _vrai(data.get('confirmer_donnees')):
            raise Stop('confirmation_donnees_requise')
    if data.get('action') == 'installer' and not R.empreintes_relevees():
        raise Stop('empreinte_a_relever')
    try:
        demande = R.valider_demande(_normaliser(data))
    except R.Refus as ex:
        raise Stop(str(ex)) from None
    action = demande['action']
    etat = _etat_sur(desk)
    if action == 'installer':
        recap = etat.get('recapitulatif') or {}
        if not recap.get('empreinte_speakr') or not recap.get('empreinte_asr'):
            raise Stop('recapitulatif_requis')
        if (recap.get('empreinte_speakr'), recap.get('empreinte_asr')) != (demande['empreinte_speakr'], demande['empreinte_asr']) or \
                recap.get('version') != R.VERSION_SPEAKR:
            raise Stop('recapitulatif_perime')
    if action == 'diarisation' and demande['activer'] and not _reference_hf_presente(desk):
        raise Stop('jeton_hf_absent')
    if action in ACTIONS_RESEAU:
        inscrire_prestataires(desk, acteur)
        permis, code = sortie_permise(desk)
        if not permis:
            raise Stop(code)
    if en_cours(desk, etat):
        raise Stop('demande_en_cours')
    ident = secrets.token_hex(8)
    d = dossier(desk)
    tmp = d / ('.demande-%s.json' % ident)
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps(dict(demande, id=ident, par=str(acteur)[:80], at=desk.now()), ensure_ascii=False))
    os.replace(str(tmp), str(d / 'demande.json'))
    try:
        os.unlink(str(d / 'annulation'))
    except OSError:
        pass
    desk.audit('speakr56124_demande', {'action': action, 'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, la carte graphique, le port local, la mémoire et l’espace disque (rien '
                          'n’est téléchargé ni installé).',
              'installer': 'Installation demandée : le serveur télécharge les deux images, vérifie leurs empreintes et démarre Speakr.',
              'configurer': 'Configuration demandée : résumés par l’Ollama du cabinet, puis clé d’API créée pour AxiorHub.',
              'diarisation': 'Diarisation demandée : le service de transcription redémarre avec votre jeton (jamais affiché).',
              'demarrer': 'Démarrage demandé.', 'arreter': 'Arrêt demandé.', 'desinstaller': 'Désinstallation demandée.'}
    return {'ok': True, 'demande': ident, 'action': action, 'message': textes.get(action, 'Demande transmise au serveur.') +
            ' Cliquez sur « Actualiser l’état » pour suivre les étapes.'}


def annuler(desk, acteur=''):
    if not en_cours(desk):
        raise Stop('aucune_operation')
    p = dossier(desk) / 'annulation'
    if not os.path.lexists(p):
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        os.close(fd)
    desk.audit('speakr56124_annulation', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


# ------------------------------------------------------------------------------------------------ secrets : au coffre, jamais rendus
def _reference_hf_presente(desk):
    return os.path.lexists(dossier(desk) / racine().REFERENCE_HF)


def _deposer_reference_hf(desk, chemin):
    """Chemin (seul, aucun secret) du jeton rangé au coffre, pour le lanceur root."""
    d = dossier(desk)
    tmp = d / ('.hf-coffre-%s.json' % secrets.token_hex(6))
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
    with os.fdopen(fd, 'w', encoding='utf-8') as f:
        f.write(json.dumps({'chemin': str(chemin)}))
    os.replace(str(tmp), str(d / racine().REFERENCE_HF))


def _lire_livraison(desk):
    p = dossier(desk) / racine().LIVRAISON
    if not os.path.lexists(p):
        return None
    try:
        if p.is_symlink() or p.stat().st_size > 8000:
            raise ValueError
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not re.fullmatch(r'[A-Za-z0-9_.-]{16,200}', str(data.get('cle') or '')):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('livraison_illisible') from None
    return data


def _absorber_livraison(desk, acteur=''):
    """Clé remise par le lanceur rangée au coffre, fichier de remise effacé ; rend vrai si une clé a été rangée."""
    from . import speakr56124 as SK
    livraison = _lire_livraison(desk)
    if livraison is None:
        return False
    SK.ranger_secret(desk, SK.CLE_API, livraison['cle'])
    try:
        os.unlink(str(dossier(desk) / racine().LIVRAISON))
    except OSError:
        pass
    desk.audit('speakr56124_cle_rangee', {'par': str(acteur)[:120]})
    return True


def relier(desk, acteur, data):
    """Clé d'API rangée au coffre (remise par le lanceur, ou collée par l'administrateur), Speakr inscrit au registre des prestataires
    (instance auto-hébergée, boucle locale, admise), puis test de la clé. La clé n'est jamais rendue."""
    from . import speakr56124 as SK
    etat = lire_etat(desk)
    if not etat.get('installe') or not etat.get('adresse'):
        raise Stop('speakr_non_installe')
    SK.adresse_locale(etat['adresse'])
    colle = str((data or {}).get('jeton') or '').strip()
    if colle:
        if not re.fullmatch(r'[A-Za-z0-9_.-]{16,200}', colle):
            raise Stop('cle_api_invalide')
        SK.ranger_secret(desk, SK.CLE_API, colle)
    elif not _absorber_livraison(desk, acteur) and not SK.secret_present(desk, SK.CLE_API):
        raise Stop('cle_api_requise')
    try:   # registre des prestataires : instance auto-hébergée du cabinet, admise (comme DocuSeal relié)
        from .data_policy5689 import REGION_CABINET, _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            ligne = db.execute("SELECT revision FROM prestataires5689 WHERE id='speakr'").fetchone()
        finally:
            db.close()
        enregistrer_prestataire(desk, {'id': 'speakr', 'nom': 'Speakr (serveur du cabinet)', 'hote': '127.0.0.1', 'nature': 'auto_heberge',
                                       'public': False, 'admis': True, 'region_inference': REGION_CABINET, 'region_stockage': REGION_CABINET,
                                       'finalites': ['transcription_reunion'], 'categories': [],
                                       'version': ligne['revision'] if ligne is not None else None}, acteur)
    except Exception:   # noqa: BLE001 — commodité ; la politique des données reste appliquée
        pass
    desk.audit('speakr56124_relie', {'adresse': etat['adresse'], 'cle_collee': bool(colle), 'par': str(acteur)[:120]})
    conf = SK.configuration(desk)
    if conf is None:
        return {'ok': True, 'message': 'Clé rangée au coffre. Speakr sera utilisé par la page « Réunions » une fois « Configurer » terminé.'}
    try:
        test = SK.tester(conf)
    except Stop as ex:
        return {'ok': False, 'message': 'Clé rangée au coffre, mais le test a échoué : %s' % message(ex)}
    return {'ok': True, 'message': 'Speakr relié (%s, version %s) : la page « Réunions » l’utilise désormais. Lancez l’essai sur un enregistrement '
                                   'fictif.' % (etat['adresse'], test.get('version') or '?')}


def diarisation(desk, acteur, data):
    """Étape guidée : l'avocat accepte LUI-MÊME les conditions des modèles pyannote sur Hugging Face, colle son jeton (coffre, jamais
    affiché), puis la demande part au lanceur (chemin du coffre seulement). Désactiver retire le jeton du service."""
    from . import speakr56124 as SK
    data = data if isinstance(data, dict) else {}
    activer = _vrai(data.get('activer', True))
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    if activer:
        if not _vrai(data.get('licence_acceptee')):
            raise Stop('licence_hf_requise')
        jeton = str(data.get('jeton_hf') or '').strip()
        if jeton:
            if not SK.JETON_HF_RE.fullmatch(jeton):
                raise Stop('jeton_hf_invalide')
            chemin = SK.ranger_secret(desk, SK.JETON_HF, jeton)
        elif SK.secret_present(desk, SK.JETON_HF):
            chemin = str(SK.chemin_coffre(desk, SK.JETON_HF))
        else:
            raise Stop('jeton_hf_absent')
        if en_cours(desk):
            raise Stop('demande_en_cours')
        _deposer_reference_hf(desk, chemin)
        desk.audit('speakr56124_jeton_hf', {'par': str(acteur)[:120], 'licence_acceptee_par_l_avocat': True})
    out = demander(desk, acteur, {'action': 'diarisation', 'activer': activer})
    out['message'] = ('Jeton rangé au coffre (jamais affiché). ' if activer else '') + out['message'] + (
        ' Sans carte graphique, la diarisation est lente : comptez au moins la durée de la réunion.' if activer and not _etat_sur(desk).get('gpu') else '')
    return out


def api(desk, route, data, acteur):
    """Routes ``m56113/reunions/speakr/...`` (administrateur ; contrôle du rôle, de l'origine et du CSRF fait par la page « Réunions »)."""
    from . import speakr56124 as SK
    data = data if isinstance(data, dict) else {}
    if route == 'speakr/demander':
        return demander(desk, acteur, data)
    if route == 'speakr/annuler':
        return annuler(desk, acteur)
    if route == 'speakr/relier':
        return relier(desk, acteur, data)
    if route == 'speakr/diarisation':
        return diarisation(desk, acteur, data)
    if route == 'speakr/essai':
        return SK.lancer_essai(desk, acteur)
    if route == 'speakr/essai-resultat':
        return SK.resultat_essai(desk)
    if route == 'speakr/etat':
        etat = lire_etat(desk)
        range_ = False
        if etat.get('configure'):
            try:
                range_ = _absorber_livraison(desk, acteur)
            except Stop:
                range_ = False
        der = etat.get('derniere_action') or {}
        texte = 'État relu.'
        if der:
            texte = 'Dernière opération : %s, %s.' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''),
                                                       ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
        return {'ok': True, 'message': texte + (' Clé d’API de Speakr rangée au coffre.' if range_ else '')}
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _form(route, corps, bouton, classe='', ident='', confirmer=''):
    return ('<form class="m5-form sk124-form" data-api="%s%s" data-reload%s%s>%s<button type="submit" class="ax-btn %s">%s</button>'
            '<p class="m5-status" role="status" aria-live="polite"></p></form>') % (
        e(API, quote=True), e(route, quote=True), (' id="%s"' % e(ident, quote=True)) if ident else '',
        (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '', corps, e(classe, quote=True), e(bouton))


def _action(action, corps=''):
    return '<input type="hidden" name="action" value="%s">%s' % (e(action, quote=True), corps)


def _octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return '—'
    return ('%.1f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else '%.0f Mo' % (n / 1e6)


def _choix_preparer(recap):
    R = racine()
    options = ''.join('<option value="%s"%s>%s</option>' % (m, ' selected' if recap.get('modele_whisper') == m else '', m) for m in R.MODELES_WHISPER)
    return ('<label class="f5632-check"><input type="checkbox" name="gpu"%s> Utiliser la carte graphique du serveur si Docker peut s’en servir '
            '(sans elle : transcription et diarisation lentes)</label><label>Modèle de transcription (Whisper)<select name="modele_whisper">'
            '<option value="">Choix automatique (medium sans carte graphique, large-v3 avec)</option>%s</select></label>') % (
        ' checked' if recap.get('gpu') else '', options)


def _recapitulatif_html(recap):
    R = racine()
    lignes = [('Versions', 'Speakr %s, service de transcription %s — %s' % (recap.get('version'), recap.get('version_asr'), R.LICENCE)),
              ('Images officielles', '%s ; %s' % (recap.get('image') or '', recap.get('image_asr') or '')),
              ('Empreintes attendues', ('sha256:%s (Speakr) et sha256:%s (transcription) — %s ; vérifiées par Docker au téléchargement, puis relues'
                                        % (recap.get('empreinte_speakr'), recap.get('empreinte_asr'), recap.get('releve') or ''))
               if recap.get('empreinte_speakr') and recap.get('empreinte_asr') else 'à relever : installation refusée'),
              ('Téléchargement', 'environ %s (compressé), puis les modèles Whisper au premier démarrage' % _octets(recap.get('taille_estimee'))),
              ('Carte graphique', (recap.get('carte_graphique') + (' — utilisée' if recap.get('gpu') else ' — non utilisée'))
               if recap.get('carte_graphique') else 'aucune utilisable : transcription sur le processeur, lente (diarisation surtout)'),
              ('Modèle de transcription', 'Whisper %s' % (recap.get('modele_whisper') or '')),
              ('Mémoire', 'conteneurs bornés à %s ; mémoire du serveur : %s%s' % (recap.get('memoire_conteneurs') or '', _octets(recap.get('memoire')),
                                                                                   '' if recap.get('memoire_suffisante', True) else ' — moins de 16 Go : déconseillé')),
              ('Espace disque libre', _octets(recap.get('disque_libre')) + ('' if recap.get('disque_suffisant', True) else
                                                                           ' — insuffisant (%s conseillés)' % _octets(recap.get('espace_conseille')))),
              ('Adresse locale', '%s (boucle locale seulement ; AxiorHub est le seul client ; transcription sans port publié)' % (recap.get('adresse') or '')),
              ('Sorties réseau du serveur', ' ; '.join(recap.get('sorties') or []) + ' — aucun son ni texte n’y part'),
              ('Données', '%s (enregistrements, transcriptions) et %s (modèles) ; gardées à la désinstallation' % (recap.get('donnees') or '',
                                                                                                                 recap.get('modeles') or '')),
              ('Docker', str(recap.get('docker') or '—')), ('Durée estimée', 'environ %s minutes' % (recap.get('duree_estimee_min') or 20))]
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    return '<div class="table"><table class="vf-table sk124-recap"><caption>Récapitulatif (rien n’a encore été installé)</caption><tbody>%s</tbody></table></div>' % corps


def _journal_html(der):
    if not der:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in (der.get('etapes') or [])[-30:])
    tete = 'Dernière opération : %s — %s' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''), ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
    motif = '<p class="ax-alert" role="status">%s</p>' % e(message(der['motif'])) if der.get('motif') else ''
    return '<details class="sk124-journal"%s><summary>%s</summary>%s<ol>%s</ol></details>' % (
        ' open' if der.get('etat') in ('en_cours', 'echec', 'refusee') else '', e(tete), motif, etapes)


def _ollama_propose(desk):
    """Adresse de l'Ollama du cabinet vue depuis le conteneur : la boucle locale du serveur devient ``host.docker.internal``."""
    import urllib.parse
    try:
        p = urllib.parse.urlsplit(str(desk.c.get('ollama') or 'http://127.0.0.1:11434'))
        hote = 'host.docker.internal' if p.hostname in ('127.0.0.1', 'localhost', '::1', None) else p.hostname
        return 'http://%s:%d' % (hote, p.port or 11434)
    except ValueError:
        return 'http://host.docker.internal:11434'


def _diarisation_html(etat):
    liens = ''.join('<li><a href="%s" target="_blank" rel="noopener noreferrer">%s</a></li>' % (e(u, quote=True), e(u.split('huggingface.co/')[1]))
                    for u in LIENS_HF)
    lent = '' if etat.get('gpu') else '<p class="ax-alert" role="note">Sans carte graphique, la diarisation est lente : comptez au moins la durée de la réunion.</p>'
    if etat.get('diarisation'):
        return ('<h3>4. Identification des intervenants (pyannote)</h3><p class="cx52-note">Activée : votre jeton Hugging Face est au coffre (jamais affiché).</p>%s%s'
                % (lent, _form('speakr/diarisation', '<input type="hidden" name="activer" value="false">', 'Désactiver la diarisation', 'ghost',
                               ident='sk124-diar-off')))
    corps = ('<ol class="sk124-etapes"><li>Créez (ou ouvrez) votre compte sur Hugging Face.</li><li>Sur chacune de ces trois pages, lisez les '
             'conditions puis cliquez vous-même sur « Agree and access repository » :<ul>%s</ul></li><li>Créez un jeton de lecture (Settings › Access '
             'Tokens) et collez-le ci-dessous.</li></ol><label class="f5632-check"><input type="checkbox" name="licence_acceptee"> J’ai accepté moi-même '
             'les conditions des trois modèles pyannote sur Hugging Face</label><label>Jeton Hugging Face (commence par hf_)<input type="password" '
             'name="jeton_hf" autocomplete="off" spellcheck="false"></label><input type="hidden" name="activer" value="true">') % liens
    return ('<h3>4. Identification des intervenants (pyannote)</h3><p class="cx52-note">Le jeton ne sert qu’à télécharger les modèles depuis '
            'Hugging Face ; aucun son n’y part. Il est rangé au coffre et n’est jamais réaffiché.</p>%s%s' % (
                lent, _form('speakr/diarisation', corps, 'Ranger le jeton et activer la diarisation', '', ident='sk124-diar')))


def section_html(desk):
    """Bloc « Réunions : Speakr » de Paramètres (aucun appel réseau, aucune écriture)."""
    titre = '<h2>Réunions : intervenants identifiés (Speakr)</h2>'
    ok, code = disponible(desk)
    if not ok:
        if code == 'speakr_non_qualifie':
            raisons = ''.join('<li>%s</li>' % e(x) for x in reste_a_qualifier())
            return ('<section class="ax-card sk124" id="speakr56124" data-sk124-installation="bientot">%s<p><span class="t120-badge">Bientôt disponible'
                    '</span> %s</p><details class="sk124-aide"><summary>Ce qui reste à vérifier sur un vrai serveur</summary><ul>%s</ul></details></section>'
                    % (titre, e(message(code)), raisons))
        return '<section class="ax-card sk124" id="speakr56124" data-sk124-installation="%s">%s<p class="cx52-note">%s</p></section>' % (
            e(code, quote=True), titre, e(message(code)))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<section class="ax-card sk124" id="speakr56124">%s<p class="ax-alert" role="status">%s</p></section>' % (titre, e(message(ex)))
    from . import speakr56124 as SK
    R = racine()
    installe = bool(etat.get('installe'))
    lignes = [('Speakr', ETATS.get(etat.get('service') or 'absent', 'Non installé')),
              ('Transcription', ETATS.get(etat.get('service_asr') or 'absent', 'Non installé')), ('Version', etat.get('version') or '—'),
              ('Adresse locale', etat.get('adresse') or '—'), ('Résumés', ('Ollama du cabinet, modèle %s' % etat.get('modele_texte'))
                                                               if etat.get('configure') else 'non configurés'),
              ('Clé d’API', 'au coffre (jamais affichée)' if SK.secret_present(desk, SK.CLE_API) else 'absente'),
              ('Diarisation', 'activée' if etat.get('diarisation') else 'désactivée')]
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    recap = etat.get('recapitulatif') or {}
    blocs = []
    if en_cours(desk, etat):
        blocs.append('<p class="cx52-note" role="status">Opération en cours sur le serveur.</p>' + _form('speakr/annuler', '', 'Annuler', 'ghost'))
    elif not installe:
        blocs.append('<h3>1. Préparer</h3>' + _form('speakr/demander', _action('preparer', _choix_preparer(recap)), 'Préparer l’installation', 'ghost',
                                                    ident='sk124-preparer'))
        if recap and recap.get('version') == R.VERSION_SPEAKR:
            if recap.get('empreinte_speakr') and recap.get('empreinte_asr'):
                cache = ''.join('<input type="hidden" name="%s" value="%s">' % (k, e(str(v), quote=True)) for k, v in (
                    ('empreinte_speakr', recap['empreinte_speakr']), ('empreinte_asr', recap['empreinte_asr']),
                    ('modele_whisper', recap.get('modele_whisper') or ''), ('gpu', 'true' if recap.get('gpu') else 'false')))
                blocs.append('<h3>2. Installer</h3>' + _recapitulatif_html(recap) + _form('speakr/demander', _action('installer', cache), 'Installer', '',
                                                                                          ident='sk124-installer'))
            else:
                blocs.append(_recapitulatif_html(recap) + '<p class="ax-alert" role="status">%s</p>' % e(MESSAGES['empreinte_a_relever']))
    else:
        conf = ('<label>Adresse de l’Ollama du cabinet vue depuis Speakr<input name="adresse_ollama" value="%s" maxlength="80" required></label>'
                '<label>Modèle local pour les résumés de Speakr<input name="modele_texte" value="%s" maxlength="80" required></label>'
                '<p class="cx52-note">Ollama doit écouter sur l’interface Docker du serveur pour que Speakr le joigne. Les comptes rendus de la page '
                '« Réunions » restent rédigés par AxiorHub avec le modèle local.</p>') % (
            e(etat.get('ollama') or _ollama_propose(desk), quote=True), e(etat.get('modele_texte') or str(desk.c.get('model') or ''), quote=True))
        blocs.append('<h3>3. Configurer</h3>' + _form('speakr/demander', _action('configurer', conf), 'Configurer', '', ident='sk124-configurer'))
        blocs.append(_form('speakr/relier', '<details><summary>Ou coller une clé d’API créée dans Speakr</summary><label>Clé d’API<input type="password" '
                                            'name="jeton" autocomplete="off" spellcheck="false"></label></details>',
                           'Ranger la clé au coffre et tester', 'ghost', ident='sk124-relier'))
        if SK.secret_present(desk, SK.CLE_API) and etat.get('configure'):
            blocs.append('<p class="cx52-note">Essai de bout en bout sur un enregistrement FICTIF (tonalités, aucune voix réelle) ; sa copie est retirée de '
                         'Speakr ensuite.</p>' + _form('speakr/essai', '', 'Lancer l’essai fictif', 'ghost', ident='sk124-essai') +
                         _form('speakr/essai-resultat', '', 'Voir le résultat de l’essai', 'ghost', ident='sk124-essai-resultat'))
        blocs.append(_diarisation_html(etat))
        blocs.append(_form('speakr/demander', _action('demarrer'), 'Démarrer', 'ghost', ident='sk124-demarrer') +
                     _form('speakr/demander', _action('arreter'), 'Arrêter', 'ghost', ident='sk124-arreter'))
        blocs.append(_form('speakr/demander', _action('desinstaller', '<label class="f5632-check"><input type="checkbox" name="confirmer"> Je confirme la '
                           'désinstallation</label><label class="f5632-check"><input type="checkbox" name="supprimer_donnees"> Supprimer aussi les données '
                           'de Speakr (enregistrements, transcriptions), les modèles et les images</label><label class="f5632-check"><input type="checkbox" '
                           'name="confirmer_donnees"> Je sais que la suppression des données est définitive</label>'), 'Désinstaller', 'ghost danger',
                           ident='sk124-desinstaller'))
    blocs.append(_form('speakr/etat', '', 'Actualiser l’état', 'ghost'))
    aide = ('<p class="cx52-note">Aucune commande à taper : chaque bouton dépose une demande que le serveur applique avec les droits prévus (liste '
            'fermée d’actions). Versions figées : Speakr %s et son service de transcription %s, images vérifiées par leurs empreintes. Speakr '
            'n’écoute que sur la boucle locale du serveur ; AxiorHub est son seul client ; la transcription se fait sur le serveur, sans '
            'fournisseur.</p>' % (e(R.VERSION_SPEAKR), e(R.VERSION_ASR)))
    return ('<section class="ax-card sk124" id="speakr56124" data-sk124-installation="proposee">%s%s<div class="table"><table class="vf-table sk124-etat">'
            '<tbody>%s</tbody></table></div>%s%s</section>' % (titre, aide, tableau, ''.join(blocs), _journal_html(etat.get('derniere_action') or {})))

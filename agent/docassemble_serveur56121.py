"""5.6.121 (lot DA, DA2) : Docassemble installé en quelques clics sur le serveur installé par paquet — FACULTATIF — côté interface
(Paramètres › Connexions, section « Questionnaires Docassemble », administrateur).

Même principe que SearXNG (``searxng_serveur56121``) : l'interface n'a aucun droit root ; elle dépose une demande que le lanceur root
``configure-docassemble-serveur.py`` (unités ``axiorhub-docassemble-demande.path`` et ``.service``) traite en ne retenant qu'une liste
fermée d'actions (relue ici par ``importlib`` : ``valider_demande``, aucune copie) ; elle lit l'état qu'il écrit (``etat.json``, sans secret).

**Rien n'est installé tant que l'administrateur n'a pas cliqué.** Avant tout bouton, l'écran dit ce que Docassemble permet (questionnaires
longs à embranchements, entretiens guidés), ce qu'il demande (taille du téléchargement RELEVÉE sur le registre, image et disque d'après la
documentation officielle, mémoire d'au moins 4 Go recommandée), sa licence (MIT) et que le formulaire natif d'AxiorHub suffit sans lui.
« Préparer l'installation » fait MESURER par le serveur l'espace libre et la mémoire (récapitulatif, rien n'est téléchargé) ; « Installer »
exige la case « J'ai pris connaissance… » et l'empreinte montrée part avec la demande.

**Relier AxiorHub à cette instance** : à l'installation, le lanceur crée par l'API de Docassemble (``POST /api/user/api``) une clé dédiée à
AxiorHub et la remet dans un fichier 0600 du compte du service ; « Relier » la range au coffre par la fiche « Docassemble » du registre
commun (``connexions5652.save`` : adresse ``http://127.0.0.1:<port>``, clé), efface le fichier, garde le mot de passe de l'administrateur de
l'instance au coffre (affiché sur demande), puis fait le test neutre de la fiche (``GET /api/user``). L'activation des questionnaires depuis
les dossiers (capacité « questionnaire.session ») reste un geste de l'administrateur (case de ce bouton, ou fiche). Une fiche déjà réglée
vers une AUTRE instance n'est remplacée qu'avec la case « Remplacer ». Après une désinstallation, le premier geste suivant de l'administrateur
retire la capacité « questionnaire.session » de la fiche renseignée automatiquement (aucune suppression).

**Postes Windows et macOS** : non proposé (Docassemble demande un serveur Linux avec Docker, une image d'environ 4 Go et au moins 4 Go de
mémoire) ; l'écran le dit et renvoie à la fiche pour une instance existante. Serveur en conteneur : renvoi au déploiement Docker.

Sorties réseau : faites par le lanceur root (image officielle sur Docker Hub, à l'installation et à la mise à jour) ; avant le dépôt d'une
demande qui télécharge, ``sortie_permise`` applique la règle du mode local strict (refus sauf hôte admis au registre) puis
``data_policy5689.exiger`` ; l'hôte est inscrit au registre des prestataires, non admis. Aucun appel réseau à l'affichage ; aucune écriture
pendant une lecture.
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
NOM_DOSSIER = 'docassemble-serveur'
CLE_AUTO = 'docassemble56121:adresse_auto'      # adresse écrite par « Relier » (pour retirer la capacité après une désinstallation)
ACTIONS_RESEAU = ('installer', 'mettre_a_jour')
PRESTATAIRES = (('docker_hub', 'Docker Hub (images officielles)', 'registry-1.docker.io'),)
FINALITE = 'installation_docassemble_serveur'
ROUTES = ('admin/docassemble_serveur/demander', 'admin/docassemble_serveur/annuler', 'admin/docassemble_serveur/relier',
          'admin/docassemble_serveur/identifiants', 'admin/docassemble_serveur/etat')
ETATS = {'actif': 'En marche', 'arrete': 'Arrêté', 'absent': 'Non installé'}
ETATS_OPERATION = {'en_cours': 'en cours', 'reussie': 'réussie', 'refusee': 'refusée', 'echec': 'en échec', 'annulee': 'annulée'}
LIBELLES_ACTION = {'preparer': 'Préparer l’installation', 'installer': 'Installer', 'demarrer': 'Démarrer', 'arreter': 'Arrêter',
                   'mettre_a_jour': 'Mettre à jour', 'creer_cle': 'Créer une clé API pour AxiorHub', 'desinstaller': 'Désinstaller'}
ANCRE_FICHE = 'cx52-docassemble'
MESSAGES = {
    'installation_poste': 'Sur un poste Windows ou macOS, l’installation de Docassemble n’est pas proposée : Docassemble demande un serveur Linux '
                          'avec Docker, une image d’environ 4 Go et au moins 4 Go de mémoire. Le formulaire natif d’AxiorHub suffit ; pour une '
                          'instance existante du cabinet, réglez la fiche « Docassemble ».',
    'installation_conteneur': 'Ce serveur fait tourner AxiorHub en conteneur : l’installation de Docassemble en quelques clics n’est proposée que sur '
                              'un serveur installé par paquet. Ajoutez Docassemble à votre déploiement Docker si vous en avez besoin, puis réglez la '
                              'fiche « Docassemble ».',
    'pilotage_non_installe': 'Le pilotage de Docassemble depuis les Paramètres n’est pas encore installé sur ce serveur : il l’est à la prochaine mise à '
                             'jour d’AxiorHub.',
    'demande_en_cours': 'Une opération sur Docassemble est déjà en cours : attendez sa fin.',
    'etat_illisible': 'État de l’installation de Docassemble indisponible pour le moment.',
    'recapitulatif_requis': 'Lisez d’abord le récapitulatif (« Préparer l’installation »), puis cliquez sur « Installer ».',
    'recapitulatif_perime': 'Le récapitulatif a changé entre-temps : relisez-le, puis cliquez de nouveau.',
    'lecture_requise': 'Cochez « J’ai pris connaissance de la taille et des ressources demandées » pour installer Docassemble.',
    'telechargement_local_strict': 'Mode local strict : admettez registry-1.docker.io au registre des prestataires (Paramètres › Confidentialité) avant '
                                   'd’installer Docassemble.',
    'confirmation_requise': 'Cochez « Je confirme la désinstallation » pour désinstaller Docassemble.',
    'docassemble_non_installe': 'Docassemble n’est pas installé sur ce serveur.',
    'docassemble_deja_installe': 'Docassemble est déjà installé : utilisez « Mettre à jour ».',
    'docassemble_arrete': 'Docassemble est arrêté : démarrez-le d’abord.',
    'cle_a_creer': 'Aucune clé à relier : cliquez sur « Créer une clé API pour AxiorHub », puis de nouveau sur « Relier ».',
    'fiche_autre_instance': 'La fiche « Docassemble » est déjà réglée sur une autre instance : cochez « Remplacer le réglage actuel » pour la relier à '
                            'celle de ce serveur.',
    'livraison_illisible': 'La clé remise par le serveur est illisible : cliquez sur « Créer une clé API pour AxiorHub ».',
    'identifiants_absents': 'Les identifiants de l’administrateur de l’instance ne sont pas connus d’AxiorHub (ils le sont après « Relier »).',
    'action_inconnue': 'Action inconnue.',
    'valeur_invalide': 'Valeur refusée.',
    'parametre_manquant': 'Réglage manquant.',
    'demande_refusee': 'Demande refusée.',
    'aucune_operation': 'Aucune opération en cours.',
    'docker_absent': 'Docker n’est pas installé sur le serveur.',
    'architecture_non_prise_en_charge': 'L’image officielle de Docassemble n’existe que pour les serveurs amd64 et arm64.',
    'ports_illisibles': 'Les ports occupés n’ont pas pu être lus (commande ss).',
    'aucun_port_libre': 'Aucun port local libre trouvé pour Docassemble.',
    'port_pris': 'Le port prévu a été pris entre-temps : préparez de nouveau l’installation.',
    'disque_insuffisant': 'Espace disque insuffisant : Docassemble demande au moins 20 Go libres (documentation officielle). Rien n’a été installé.',
    'telechargement_image_echoue': 'L’image officielle de Docassemble n’a pas pu être téléchargée (réseau ou Docker Hub) : rien n’a été installé.',
    'empreinte_image_differente': 'L’image reçue n’a pas l’empreinte attendue : rien n’a été installé.',
    'empreinte_differente_du_recapitulatif': 'L’empreinte ne correspond pas au récapitulatif : rien n’a été installé. Préparez de nouveau l’installation.',
    'demarrage_docassemble_echoue': 'Docassemble n’a pas démarré : voir le journal.',
    'arret_docassemble_echoue': 'Docassemble ne s’est pas arrêté : voir le journal.',
    'docassemble_ne_repond_pas': 'Docassemble a démarré mais n’est pas prêt sur la boucle locale : voir le journal.',
    'ecoute_non_locale': 'Docassemble écoutait sur une autre adresse que la boucle locale : il a été arrêté par sécurité.',
    'cle_amorce_refusee': 'L’instance a refusé la clé d’amorçage : la clé API pour AxiorHub n’a pas été créée.',
    'creation_cle_echouee': 'L’instance n’a pas rendu de clé API : la clé pour AxiorHub n’a pas été créée.',
    'secret_invalide': 'Identifiants de l’instance invalides : opération refusée.',
    'operation_annulee': 'Opération annulée : ce qui était fait est gardé ; relancez quand vous voulez.',
    'autre_operation_en_cours': 'Une autre opération système (mise à jour) est en cours : réessayez dans quelques minutes.',
    'code_modifiable_par_un_autre_compte': 'Le lanceur de Docassemble est modifiable par un autre compte que root : opération refusée.',
    'lien_refuse': 'Un lien symbolique a été trouvé à la place d’un fichier attendu : opération refusée.',
    'route_inconnue': 'Action inconnue.',
}
_RACINE = {}


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from . import docassemble56117 as DA
    return DA.MESSAGES.get(code, 'Demande refusée.')


def racine():
    """Module ``configure-docassemble-serveur.py`` du dépôt : liste fermée, validation, version figée (rien n'y est exécuté en root)."""
    chemin = ROOT / 'configure-docassemble-serveur.py'
    cle = (str(chemin), chemin.stat().st_mtime_ns)
    if cle not in _RACINE:
        spec = importlib.util.spec_from_file_location('configure_docassemble_serveur56121', str(chemin))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _RACINE.clear()
        _RACINE[cle] = m
    return _RACINE[cle]


def lien_fiche(prefix):
    """DA1 : adresse de la fiche « Docassemble » (Paramètres › Connexions API, famille « Questionnaires », ancre de la carte)."""
    return prefix + '/parametres?rubrique=connexions&famille=questionnaires#' + ANCRE_FICHE


def type_installation(config=None):
    """« paquet », « conteneur » ou « poste » ; réglable (``docassemble56121_installation``) pour les essais."""
    force = str((config or {}).get('docassemble56121_installation') or '')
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


def disponible(desk):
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


def livraison_presente(desk):
    p = dossier(desk) / racine().LIVRAISON
    return p.is_file() and not p.is_symlink()


# ================================================================================================ sorties réseau (faites par le lanceur)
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
    except Exception:   # noqa: BLE001 — l'inscription est une commodité ; la politique des données reste appliquée
        pass


# ================================================================================================ demandes
def _oui(v):
    return v is True or str(v).strip().lower() in ('1', 'true', 'on', 'oui')


def _normaliser(data):
    out = {'action': data.get('action')}
    R = racine()
    for nom in R.PARAMETRES_ACTION.get(data.get('action'), ()):
        if nom not in data or data[nom] in (None, ''):
            continue
        out[nom] = _oui(data[nom]) if R.PARAMETRES[nom] == 'bool' else data[nom]
    return out


def demander(desk, acteur, data):
    """Dépose UNE demande pour le lanceur root (mêmes contrôles qu'à la lecture par le lanceur, faits ici avant tout dépôt)."""
    ok, code = disponible(desk)
    if not ok:
        raise Stop(code)
    data = data if isinstance(data, dict) else {}
    R = racine()
    if data.get('action') == 'desinstaller' and not _oui(data.get('confirmer')):
        raise Stop('confirmation_requise')
    try:
        demande = R.valider_demande(_normaliser(data))
    except R.Refus as ex:
        raise Stop(str(ex)) from None
    action = demande['action']
    etat = _etat_sur(desk)
    if action in ('installer', 'mettre_a_jour'):
        recap = etat.get('recapitulatif') or {}
        if not recap.get('empreinte'):
            raise Stop('recapitulatif_requis')
        if recap.get('empreinte') != demande['empreinte'] or recap.get('version') != R.VERSION_DOCASSEMBLE:
            raise Stop('recapitulatif_perime')
        if not _oui(data.get('compris')):
            raise Stop('lecture_requise')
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
    desk.audit('docassemble56121_demande', {'action': action, 'par': str(acteur)[:120]})
    textes = {'preparer': 'Récapitulatif demandé : le serveur vérifie Docker, l’architecture, le port local, l’espace disque et la mémoire (rien n’est '
                          'téléchargé ni installé).',
              'installer': 'Installation demandée : le serveur télécharge l’image officielle (environ 4 Go), vérifie son empreinte, démarre Docassemble '
                           'et crée une clé API pour AxiorHub.',
              'mettre_a_jour': 'Mise à jour demandée (données de l’instance gardées).', 'creer_cle': 'Nouvelle clé API pour AxiorHub demandée.',
              'demarrer': 'Démarrage demandé.', 'arreter': 'Arrêt demandé (Docassemble sauvegarde avant de s’arrêter).',
              'desinstaller': 'Désinstallation demandée.'}
    return {'ok': True, 'demande': ident, 'action': action, 'message': textes.get(action, 'Demande transmise au serveur.') +
            ' Cliquez sur « Actualiser l’état » pour suivre les étapes.'}


def annuler(desk, acteur=''):
    if not en_cours(desk):
        raise Stop('aucune_operation')
    p = dossier(desk) / 'annulation'
    if not os.path.lexists(p):
        fd = os.open(str(p), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        os.close(fd)
    desk.audit('docassemble56121_annulation', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Annulation demandée : le serveur s’arrête à la fin de l’étape en cours.'}


# ================================================================================================ relier (fiche « Docassemble »)
def _coffre_admin(desk):
    return Path(desk.c['state_dir']) / 'vault' / 'docassemble56121' / 'administrateur-instance.json'


def _lire_livraison(desk):
    """Clé remise par le lanceur (fichier 0600 du compte du service) ; ``None`` s'il n'y en a pas."""
    p = dossier(desk) / racine().LIVRAISON
    if not os.path.lexists(p):
        return None
    try:
        if p.is_symlink() or p.stat().st_size > 8000:
            raise ValueError
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict) or not re.fullmatch(r'[A-Za-z0-9]{16,128}', str(data.get('cle') or '')):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('livraison_illisible') from None
    return data


def relier(desk, acteur, activer=False, remplacer=False):
    """Fiche « Docassemble » renseignée (adresse locale, clé remise par le lanceur rangée au coffre), fichier de remise effacé, test neutre."""
    from . import connexions5652 as CX, docassemble56117 as DA
    etat = lire_etat(desk)
    adresse = str(etat.get('adresse') or '')
    if not etat.get('installe') or not adresse:
        raise Stop('docassemble_non_installe')
    DA.enregistrer()
    row = DA.connexion(desk)
    params = json.loads(row['params_json'] or '{}') if row else {}
    actuelle = str(params.get('base_url') or '').rstrip('/')
    if actuelle and actuelle != adresse and not remplacer:
        raise Stop('fiche_autre_instance')
    livraison = _lire_livraison(desk)
    if livraison is None and not (row and json.loads(row['secrets_json'] or '{}').get('api_key') and actuelle == adresse):
        raise Stop('cle_a_creer')
    data = {'provider': DA.PROVIDER, 'portee': 'cabinet', 'base_url': adresse, 'cap_questionnaire_read': True}
    if row:
        data.update(id=row['id'], version=row['version'])
    if livraison:
        data['api_key'] = livraison['cle']
    if activer:
        data['cap_questionnaire_session'] = True
    vue = CX.save(desk, str(acteur), 'administrateur', data)
    if livraison:
        if livraison.get('mot_de_passe_admin'):
            from .vault567 import write
            write(_coffre_admin(desk), json.dumps({'identifiant': str(livraison.get('identifiant_admin') or '')[:160],
                                                   'mot_de_passe': str(livraison['mot_de_passe_admin'])[:200], 'adresse': adresse}))
        try:
            os.unlink(str(dossier(desk) / racine().LIVRAISON))
        except OSError:
            pass
    desk.setting(CLE_AUTO, adresse)
    desk.audit('docassemble56121_relie', {'adresse': adresse, 'nouvelle_cle': bool(livraison), 'questionnaires_actives': bool(activer),
                                          'par': str(acteur)[:120]})
    test = CX.test(desk, str(acteur), 'administrateur', vue['id'])
    if test.get('ok'):
        resultat = 'Test réussi : l’instance a reconnu la clé (compte %s).' % ((test.get('identite') or {}).get('compte') or '?')
    else:
        code = str(test.get('erreur') or '')
        resultat = 'Test en échec : %s' % DA.MESSAGES['acces_refuse_instance' if code in ('http_401', 'http_403') else 'instance_indisponible']
    session = DA.capacite_active(DA.connexion(desk), 'questionnaire.session')
    return {'ok': True, 'test': {'ok': bool(test.get('ok')), 'erreur': test.get('erreur') or ''},
            'message': 'Fiche « Docassemble » renseignée : %s (instance de ce serveur, boucle locale)%s. %s %s' % (
                adresse, ', nouvelle clé rangée au coffre' if livraison else '', resultat,
                'Les questionnaires sont activés pour les dossiers.' if session else
                'Cochez « Activer aussi les questionnaires depuis les dossiers » (ou la capacité sur la fiche) pour les utiliser.')}


def identifiants(desk, acteur):
    """Identifiant et mot de passe de l'administrateur de l'instance (pour y installer les questionnaires), au coffre depuis « Relier »."""
    from .common import read_secret
    p = _coffre_admin(desk)
    if not p.is_file():
        raise Stop('identifiants_absents')
    try:
        data = json.loads(read_secret(str(p)))
    except (OSError, ValueError, Stop):
        raise Stop('identifiants_absents') from None
    desk.audit('docassemble56121_identifiants_affiches', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Administrateur de l’instance : %s — mot de passe : %s (page de Docassemble sur %s, accessible depuis le serveur '
                                   'seulement).' % (data.get('identifiant') or '?', data.get('mot_de_passe') or '?', data.get('adresse') or '?')}


def synchroniser(desk, acteur):
    """Après une désinstallation : la capacité « questionnaire.session » de la fiche renseignée automatiquement est retirée au premier geste
    suivant de l'administrateur (la fiche et sa clé restent : aucune suppression)."""
    from . import connexions5652 as CX, docassemble56117 as DA
    auto = desk.settings(CLE_AUTO, '') or ''
    etat = _etat_sur(desk)
    if not auto or etat.get('installe') or not etat.get('desinstalle_le'):
        return False
    row = DA.connexion(desk)
    if not row or str(json.loads(row['params_json'] or '{}').get('base_url') or '').rstrip('/') != auto or not DA.capacite_active(row, 'questionnaire.session'):
        return False
    CX.save(desk, str(acteur), 'administrateur', {'provider': DA.PROVIDER, 'id': row['id'], 'version': row['version'], 'cap_questionnaire_session': False})
    desk.audit('docassemble56121_desactive_apres_desinstallation', {'par': str(acteur)[:120]})
    return True


def api(desk, route, data, acteur):
    """Routes ``m5632/admin/docassemble_serveur/*`` (administrateur, POST)."""
    data = data if isinstance(data, dict) else {}
    try:
        synchroniser(desk, acteur)
    except Stop:
        pass
    if route == 'admin/docassemble_serveur/demander':
        return demander(desk, acteur, data)
    if route == 'admin/docassemble_serveur/annuler':
        return annuler(desk, acteur)
    if route == 'admin/docassemble_serveur/relier':
        return relier(desk, acteur, _oui(data.get('activer')), _oui(data.get('remplacer')))
    if route == 'admin/docassemble_serveur/identifiants':
        return identifiants(desk, acteur)
    if route == 'admin/docassemble_serveur/etat':
        etat = lire_etat(desk)
        der = etat.get('derniere_action') or {}
        texte = 'État relu.'
        if der:
            texte = 'Dernière opération : %s, %s.' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''),
                                                      ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
        return {'ok': True, 'message': texte}
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _form(route, corps, bouton, classe='', reload=True, ident=''):
    return ('<form class="f5632 da121-form" data-m5632="%s"%s%s>%s<button type="submit" class="ax-btn %s">%s</button>'
            '<p class="f5632-out m50-text" role="status" aria-live="polite"></p></form>') % (
        e(route, quote=True), ' data-reload="1"' if reload else '', (' id="%s"' % e(ident, quote=True)) if ident else '', corps, e(classe, quote=True), e(bouton))


def _action(action, corps=''):
    return '<input type="hidden" name="action" value="%s">%s' % (e(action, quote=True), corps)


def _octets(n):
    try:
        n = float(n)
    except (TypeError, ValueError):
        return '—'
    return ('%.1f Go' % (n / 1e9)).replace('.', ',') if n >= 1e9 else '%.0f Mo' % (n / 1e6)


def _go(n):
    return ('%.0f Go' % (n / 1e9)) if n % 1e9 == 0 else _octets(n)


def presentation_html():
    """Ce que Docassemble permet et ce qu'il demande — montré AVANT tout bouton (valeurs relevées ou tirées de la documentation, jamais
    inventées ; les mesures du serveur viennent ensuite dans le récapitulatif)."""
    R = racine()
    tailles = ' ; '.join('%s : %s' % (a, _octets(t)) for a, t in sorted(R.TAILLES_TELECHARGEMENT.items()))
    return ('<div class="da121-presentation"><p><strong>Facultatif.</strong> Le formulaire natif d’AxiorHub (questionnaire de mission) suffit sans '
            'Docassemble : rien n’est installé tant que vous ne cliquez pas.</p>'
            '<p>Ce que Docassemble permet :</p><ul><li>des questionnaires longs à embranchements (les questions suivantes dépendent des réponses) ;</li>'
            '<li>des entretiens guidés avec le client, menés sur l’instance ;</li><li>des réponses reprises dans le dossier comme source du formulaire '
            'natif (jamais à la place des vôtres).</li></ul>'
            '<p>Ce qu’il demande :</p><ul><li>téléchargement de l’image officielle : %s (taille relevée sur le registre, version %s) ;</li>'
            '<li>place disque : image %s, %s ; au moins %s de disque et %s toujours libres (documentation officielle) ;</li>'
            '<li>mémoire : au moins %s recommandés (documentation officielle) ;</li><li>Docker sur le serveur.</li></ul>'
            '<p>Licence : %s.</p></div>') % (
        e(tailles), e(R.VERSION_DOCASSEMBLE), e(R.DOC_IMAGE), e(R.DOC_CONTENEUR), e(_go(R.DISQUE_RECOMMANDE)), e(_go(R.ESPACE_MIN)),
        e('%d Go' % (R.MEMOIRE_RECOMMANDEE // 1024 ** 3)), e(R.LICENCE))


def _recapitulatif_html(recap):
    R = racine()
    memoire = _octets(recap.get('memoire_totale')) if recap.get('memoire_totale') else 'non mesurée'
    lignes = [('Version', '%s (étiquette %s du dépôt de Docassemble)' % (recap.get('version'), recap.get('etiquette_depot'))),
              ('Image officielle', str(recap.get('image') or '')),
              ('Empreinte attendue', 'sha256:%s — %s ; vérifiée par Docker au téléchargement, puis relue' % (recap.get('empreinte'), recap.get('releve') or '')),
              ('Téléchargement', '%s (architecture %s, taille relevée sur le registre)' % (_octets(recap.get('taille_telechargement')), recap.get('architecture'))),
              ('Place disque', 'image %s, %s ; au moins %s de disque recommandés' % (recap.get('doc_image') or '', recap.get('doc_conteneur') or '',
                                                                                    _go(recap.get('disque_recommande') or R.DISQUE_RECOMMANDE))),
              ('Espace disque libre (mesuré)', _octets(recap.get('disque_libre')) + ('' if recap.get('disque_suffisant', True) else
                                                                                    ' — insuffisant : au moins %s libres demandés, rien ne sera installé'
                                                                                    % _go(recap.get('espace_min') or R.ESPACE_MIN))),
              ('Mémoire du serveur (mesurée)', memoire + ('' if recap.get('memoire_suffisante', True) else
                                                          ' — en dessous des %d Go recommandés : Docassemble risque d’être lent ou de s’arrêter'
                                                          % ((recap.get('memoire_recommandee') or R.MEMOIRE_RECOMMANDEE) // 1024 ** 3))),
              ('Adresse', '%s (boucle locale seulement, aucun accès depuis l’extérieur)' % (recap.get('adresse') or '')),
              ('Données', 'volume Docker %s, gardé à la mise à jour et à la désinstallation (sauf demande expresse)' % R.VOLUME),
              ('Licence', '%s — %s' % (recap.get('licence') or R.LICENCE, recap.get('depot') or R.DEPOT)),
              ('Docker', str(recap.get('docker') or '—')),
              ('Durée estimée', 'environ %s minutes (téléchargement et première initialisation)' % (recap.get('duree_estimee_min') or 20))]
    corps = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    return ('<div class="table"><table class="vf-table da121-recap"><caption>Récapitulatif (rien n’a encore été installé)</caption><tbody>%s</tbody>'
            '</table></div>' % corps)


def _journal_html(der):
    if not der:
        return ''
    etapes = ''.join('<li>%s</li>' % e(x) for x in (der.get('etapes') or [])[-30:])
    tete = 'Dernière opération : %s — %s' % (LIBELLES_ACTION.get(der.get('action'), der.get('action') or ''),
                                              ETATS_OPERATION.get(der.get('etat'), der.get('etat') or ''))
    motif = '<p class="ax-alert" role="status">%s</p>' % e(message(der['motif'])) if der.get('motif') else ''
    return '<details class="da121-journal"%s><summary>%s</summary>%s<ol>%s</ol></details>' % (
        ' open' if der.get('etat') in ('en_cours', 'echec', 'refusee') else '', e(tete), motif, etapes)


def section_html(desk, prefix=''):
    """Bloc « Docassemble sur ce serveur » (administrateur ; aucun appel réseau, aucune écriture)."""
    titre = '<h3>Docassemble sur ce serveur (installation facultative)</h3>'
    ok, code = disponible(desk)
    if not ok:
        return '<div class="da121-serveur" id="da121-serveur" data-da121-installation="%s">%s<p class="f5632-hint">%s</p></div>' % (
            e(code, quote=True), titre, e(message(code)))
    try:
        etat = lire_etat(desk)
    except Stop as ex:
        return '<div class="da121-serveur" id="da121-serveur">%s<p class="ax-alert" role="status">%s</p></div>' % (titre, e(message(ex)))
    R = racine()
    installe = bool(etat.get('installe'))
    service = etat.get('service') or 'absent'
    lignes = [('État', ETATS.get(service, 'Non installé')), ('Version', etat.get('version') or '—'), ('Adresse', etat.get('adresse') or '—')]
    if installe:
        lignes.append(('Données', 'volume Docker %s' % (etat.get('volume') or R.VOLUME)))
    elif etat.get('desinstalle_le') and etat.get('donnees_gardees'):
        lignes.append(('Données', 'gardées (volume Docker %s) : une nouvelle installation les reprend' % (etat.get('volume') or R.VOLUME)))
    tableau = ''.join('<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(a), e(str(b))) for a, b in lignes)
    occupe = en_cours(desk, etat)
    recap = etat.get('recapitulatif') or {}
    blocs = []
    if occupe:
        blocs.append('<p class="f5632-hint" role="status">Opération en cours sur le serveur.</p>' + _form('admin/docassemble_serveur/annuler', '', 'Annuler', 'ghost'))
    elif not installe:
        blocs.append(_form('admin/docassemble_serveur/demander', _action('preparer'), 'Préparer l’installation (récapitulatif, rien n’est installé)', 'ghost',
                           ident='da121-preparer'))
        if recap.get('empreinte') and recap.get('version') == R.VERSION_DOCASSEMBLE:
            blocs.append(_recapitulatif_html(recap) + _form('admin/docassemble_serveur/demander', _action('installer', '<input type="hidden" name="empreinte" value="%s">'
                         '<label class="f5632-check"><input type="checkbox" name="compris"> J’ai pris connaissance de la taille et des ressources demandées ; '
                         'Docassemble reste facultatif</label>' % e(recap['empreinte'], quote=True)), 'Installer Docassemble', '', ident='da121-installer'))
    else:
        blocs.append(_form('admin/docassemble_serveur/demander', _action('demarrer'), 'Démarrer', 'ghost', ident='da121-demarrer') +
                     _form('admin/docassemble_serveur/demander', _action('arreter'), 'Arrêter', 'ghost', ident='da121-arreter'))
        a_relier = livraison_presente(desk)
        blocs.append(('<p class="f5632-hint">Une clé API dédiée à AxiorHub attend d’être reliée.</p>' if a_relier else '') +
                     _form('admin/docassemble_serveur/relier', '<label class="f5632-check"><input type="checkbox" name="activer"> Activer aussi les questionnaires '
                           'depuis les dossiers</label><label class="f5632-check"><input type="checkbox" name="remplacer"> Remplacer le réglage actuel de la fiche '
                           '(s’il vise une autre instance)</label>', 'Relier AxiorHub à cette instance (fiche renseignée, puis test)', '', ident='da121-relier'))
        blocs.append(_form('admin/docassemble_serveur/demander', _action('creer_cle'), 'Créer une clé API pour AxiorHub', 'ghost', ident='da121-creer-cle') +
                     _form('admin/docassemble_serveur/identifiants', '', 'Afficher les identifiants de l’administrateur de l’instance', 'ghost', reload=False,
                           ident='da121-identifiants'))
        if etat.get('version') != R.VERSION_DOCASSEMBLE:
            if recap.get('mise_a_jour') and recap.get('version') == R.VERSION_DOCASSEMBLE:
                blocs.append(_recapitulatif_html(recap) + _form('admin/docassemble_serveur/demander', _action(
                    'mettre_a_jour', '<input type="hidden" name="empreinte" value="%s"><label class="f5632-check"><input type="checkbox" name="compris"> J’ai pris '
                    'connaissance de la taille et des ressources demandées</label>' % e(recap['empreinte'], quote=True)), 'Mettre à jour', '', ident='da121-maj'))
            else:
                blocs.append('<p class="f5632-hint">Version %s disponible (figée par cette version d’AxiorHub).</p>' % e(R.VERSION_DOCASSEMBLE) +
                             _form('admin/docassemble_serveur/demander', _action('preparer'), 'Préparer la mise à jour', 'ghost', ident='da121-preparer-maj'))
        blocs.append(_form('admin/docassemble_serveur/demander', _action('desinstaller', '<label class="f5632-check"><input type="checkbox" name="confirmer"> Je confirme '
                           'la désinstallation</label><label class="f5632-check"><input type="checkbox" name="supprimer_donnees"> Supprimer aussi les données de '
                           'l’instance (questionnaires installés, sessions), ses identifiants et l’image (définitif)</label>'), 'Désinstaller', 'ghost danger',
                           ident='da121-desinstaller'))
    blocs.append(_form('admin/docassemble_serveur/etat', '', 'Actualiser l’état', 'ghost'))
    aide = ('<p class="f5632-hint">Aucune commande à taper : chaque bouton dépose une demande que le serveur applique avec les droits prévus (liste fermée '
            'd’actions). Version figée : Docassemble %s, image vérifiée par son empreinte. L’instance n’écoute que sur la boucle locale du serveur : '
            'AxiorHub lui parle par son API. Pour ouvrir des entretiens à des clients hors du cabinet, il faudrait la publier derrière le mandataire du '
            'cabinet (HTTPS) : ce réglage de l’hébergement n’est pas fait par ces boutons.</p>' % e(R.VERSION_DOCASSEMBLE))
    return ('<div class="da121-serveur" id="da121-serveur" data-da121-installation="proposee">%s%s%s<div class="table"><table class="vf-table da121-etat"><tbody>%s'
            '</tbody></table></div>%s%s</div>' % (titre, '' if installe else presentation_html(), aide, tableau, ''.join(blocs),
                                                 _journal_html(etat.get('derniere_action') or {})))

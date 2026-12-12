"""5.6.120 (lot ST) : secrétariat téléphonique par l'IA — le standard du cabinet (page /accueil-administratif).

Demande de l'avocat (2026-12-08) : « que ce soit l'IA qui puisse répondre au nom du cabinet […], garder un message, enregistrer un message et
le retranscrire à l'avocat. Comme un secrétariat à distance. » Décisions de l'avocat : message audio ET transcription (la conversation avec
l'IA n'est pas enregistrée en audio, seule sa transcription écrite est gardée) ; l'IA propose un créneau libre de l'agenda, noté « à
confirmer », que l'avocat confirme ou refuse ; en cas d'urgence, message à l'avocat (Talk et courriel ; SMS seulement si un service SMS est
réglé) ; audio conservé 30 jours par défaut (de 7 jours à 1 an), suppression PROPOSÉE à l'administrateur à l'échéance, jamais imposée ni
automatique ; la transcription reste.

Ce module porte la logique métier ; l'écran et les routes sont dans ``standard_web56120``.

**Accueil au nom du cabinet** (``traiter_evenement``) : l'IA annonce d'emblée qu'elle est l'assistante virtuelle du cabinet, un assistant
automatique et non une personne ; elle prend le motif, le nom, le numéro de rappel, le dossier évoqué ; donne les informations publiques
réglées par le cabinet ; propose un créneau libre (``creneaux56116.calculer``) inscrit « À confirmer » dans l'Agenda personnel
(``agenda5634``) : il n'est plus proposé à un autre appelant ; propose de laisser un message, après une annonce lue AVANT l'enregistrement
(finalité, durée de conservation, touche 1 pour un rappel sans message). Le dialogue est **déterministe** (règles et mots-clés, aucune
réponse improvisée) : aucun conseil juridique, aucune information sur un dossier ni sur les clients (l'appelant n'est pas identifié), aucune
promesse de délai ; détresse : message fixe des numéros d'urgence. Le dossier probable est PROPOSÉ (référence, nom, numéro connu), jamais
rattaché sans le geste de l'avocat (« Rattacher au dossier »).

**Urgence** : règles intégrées (cochées par défaut) et mots déclarés par le cabinet ; à la première détection, l'avocat est prévenu tout de
suite (Talk : salon privé « AxiorHub · alertes du standard » ; courriel par la messagerie du cabinet ; SMS seulement si un service SMS est
réglé). Chaque envoi passe par ``data_policy5689.exiger`` ; chaque canal est noté (envoyé, échec, non réglé, refusé par la politique).

**IA en pause** (pause de l'avocat ou plage programmée, ``arret5643``) et **hors des heures d'ouverture** : message d'accueil enregistré,
annonce, prise de message, sans conversation.

**Appels confiés à l'IA, programmés** : numéro d'un client, d'un contact ou d'un correspondant seulement (jamais de démarchage), objet et
texte validés par l'avocat AVANT l'appel (empreinte : tout changement exige une nouvelle validation), plages horaires (réglage, par défaut
9 h - 19 h en semaine), annonce de l'IA, arrêt immédiat sur demande de l'appelé, fiche de compte rendu.

**Pilotage réel non qualifié** : tant que ``QUALIFIE`` (ce module) ET ``configure-fonoster-serveur.QUALIFIE`` (lot FO) ne sont pas vrais,
la conversation réelle par la ligne SIP du cabinet est « Bientôt disponible » : ``webhook`` refuse tout événement réel
(``conversation_non_qualifiee``) et ``lancer_programme`` n'accepte que la simulation. Tout se teste avec le **pont factice local**
(``PontFactice``) : événements signés comme ceux du pont du serveur, remis en mémoire, sans réseau ni téléphone.

**Contrat d'événements du standard** (version 1, ``POST /reception56120/standard``, adresse locale seulement, même signature HMAC que
``fonoster56119`` avec le jeton de liaison du coffre) : ``appel`` (appel entrant : ``appel``, ``de``) ; ``appel_sortant`` (``appel``,
``programme``, ``vers``) ; ``tour`` (parole de l'appelant en WAV ``audio`` transcrite ICI par la dictée locale, ou ``chiffres``) ;
``message`` (message laissé après l'annonce : ``audio`` WAV) ; ``fin``. Consignes : ``dire``, ``ecouter`` (``interruptible`` : l'appelant
coupe la voix), ``enregistrer`` (message seulement, après l'annonce ; ``touche_refus`` 1), ``raccrocher``.

**Données** : tables additives ``standard56120_*`` (``ensure_schema``), déclarées à l'export (``EXPORT``) ; audio des messages en fichiers
(``<state_dir>/standard56120/audio``), exporté selon la règle du cabinet (``audios_a_exporter`` / ``exporter_audios``) ; aucune purge
automatique. Aucun secret ici : la ligne SIP et le jeton sont au coffre (``telephonie56120``) ; le numéro de portable pour le SMS est rangé au
coffre (``vault567``), jamais réaffiché. Numéros masqués dans le journal d'audit.
"""
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import time
import uuid
import wave

from .common import Stop, fold

PREFIXE = 'm56120/standard/'
CHEMIN_PONT = '/reception56120/standard'
VERSION_CONTRAT = 1
QUALIFIE = False                     # conversation réelle (adaptateur du standard dans le pont du serveur) : non qualifiée
RESTE_A_QUALIFIER = (
    'Le pont du serveur doit annoncer les capacités « flux_audio » et « messages » (contrat du standard) : ni l’adaptateur de la session '
    'vocale de Fonoster ni ces capacités ne sont encore essayés avec la ligne SIP du cabinet.',
    'La reconnaissance de la parole en continu sur le serveur (dictée locale) et le délai de première réponse (objectif : moins de 1,5 s '
    'après la fin de la phrase de l’appelant) doivent être mesurés sur le serveur réel.',
    'L’interruption de la voix par l’appelant et l’enregistrement du message seul (après l’annonce) doivent être vérifiés de bout en bout.',
    'Les appels sortants (numéro du cabinet présenté, raccrochage immédiat sur demande) dépendent de la passerelle sortante de la ligne SIP.',
)
CLE_REGLAGES = 'standard56120:reglages'
NOM_DOSSIER = 'standard56120'
CONSERVATION_DEFAUT, CONSERVATION_MIN, CONSERVATION_MAX = 30, 7, 365
MAX_AUDIO_TOUR = 700_000             # WAV 16 kHz mono 16 bits : un peu plus de 20 s
MAX_AUDIO_MESSAGE = 4_000_000        # un peu plus de 2 minutes
MAX_CORPS = 6_000_000
MAX_TOURS = 30                       # garde-fou contre une boucle
MAX_PROGRAMMES_JOUR = 20
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_DECISION = ('administrateur', 'avocat')
SALON_TALK = 'AxiorHub · alertes du standard'
_SCHEMAS = set()

MOTIFS = {'rendez_vous': 'Demande de rendez-vous', 'rappel': 'Demande de rappel', 'document': 'Document à transmettre',
          'information': 'Demande d’information', 'message': 'Message pour l’avocat'}
_MOTS_MOTIFS = (('rendez_vous', ('rendez', 'rdv', 'consultation', 'rencontrer', 'premier entretien', 'prendre un creneau', 'voir maitre')),
                ('document', ('document', 'piece', 'transmettre', 'envoyer', 'courrier', 'justificatif', 'attestation')),
                ('rappel', ('rappel', 'rappeler', 'joindre', 'parler a', 'parler avec', 'contacter')))
REGLES_URGENCE = (
    ('urgent', 'Le mot « urgent » ou « urgence »', ('urgent', 'urgence', 'au plus vite', 'tres vite', 'immediatement')),
    ('garde_a_vue', 'Garde à vue, interpellation, rétention', ('garde a vue', 'interpell', 'retention', 'commissariat', 'gendarmerie')),
    ('audience_proche', 'Audience ou délai imminent (aujourd’hui, demain)', ('audience demain', 'audience aujourd', 'audience ce matin',
                                                                          'audience cet apres', 'delai expire', 'expire demain', 'expire aujourd')),
    ('expulsion', 'Expulsion, saisie, éloignement', ('expulsion', 'expulse', 'saisie', 'commissaire de justice', 'huissier', 'oqtf', 'eloignement')),
)
_DETRESSE = ('suicide', 'me tuer', 'en danger', 'me frappe', 'violent', 'blesse', 'ambulance', 'mourir', 'au secours')
_JURIDIQUE = ('ai je le droit', 'ai-je le droit', 'est ce que je peux', 'est-ce que je peux', 'que dois je', 'que dois-je', 'est ce legal',
              'est-ce legal', 'mes chances', 'est ce que j ai droit', 'combien je vais', 'puis je', 'puis-je', 'conseil', 'que me conseillez')
_SECRET = ('ou en est', 'avancement', 'des nouvelles de mon', 'est il client', 'est-il client', 'est elle cliente', 'est-elle cliente',
           'est client', 'est cliente', 'qu a dit le juge', 'resultat de l audience')
_INFOS = (('adresse', ('adresse', 'ou se trouve', 'ou etes vous', 'ou etes-vous', 'situe')),
          ('horaires', ('horaire', 'ouvert', 'heures d ouverture', 'ferme')),
          ('acces', ('acces', 'parking', 'metro', 'venir', 'stationner', 'bus', 'tram')),
          ('pieces', ('pieces a apporter', 'apporter', 'documents a fournir', 'quoi prendre', 'pieces a fournir', 'premier rendez')))
_OUI = ('oui', 'ouais', 'd accord', 'daccord', 'ca me va', 'cela me va', 'parfait', 'tres bien', 'volontiers', 'exact', 'c est ca',
        'bien sur', 'ok', 'entendu', 'avec plaisir', 'je veux bien', 'ca marche', 'convient')
_NON = ('non', 'pas', 'aucun', 'autre', 'jamais', 'ne convient')
_STOP = ('arretez', 'stop', 'ne m appelez plus', 'ne plus m appeler', 'raccrochez', 'au revoir', 'laissez moi', 'pas interesse')
OBJETS = (('confirmer_rdv', 'Confirmer un rendez-vous'), ('rappel_piece', 'Rappeler l’envoi d’une pièce'),
          ('report_audience', 'Prévenir d’un report d’audience'), ('autre', 'Autre objet précis (texte validé par l’avocat)'))
CANAUX = (('talk', 'Nextcloud Talk'), ('courriel', 'Courriel'), ('sms', 'SMS'))
ETATS_NOTIF = {'envoye': 'envoyé', 'echec': 'échec', 'non_regle': 'non réglé', 'refuse': 'refusé par la politique des données',
               'simule': 'simulé : rien envoyé', 'prepare': 'préparé, à confirmer dans Bland'}

# ------------------------------------------------------------------------------------------------ phrases dites à l'appelant
ANNONCE_IA = ('Bonjour, vous êtes bien au {cabinet}. Je suis l’assistante virtuelle du cabinet : un assistant automatique, et non une '
              'personne. Je peux prendre un message pour l’avocat, noter une demande de rappel ou vous proposer un rendez-vous. Je ne '
              'donne aucun conseil juridique. Vos paroles sont transcrites sur le serveur du cabinet. Pour utiliser le clavier, tapez 0.')
QUESTION_MOTIF = 'Quel est l’objet de votre appel ?'
QUESTION_NOM = 'Pouvez-vous me donner votre nom ?'
QUESTION_NUMERO = ('Le cabinet peut-il vous rappeler au numéro qui s’affiche, terminant par {fin} ? Dites oui, ou indiquez un autre numéro.')
QUESTION_NUMERO_SANS = 'À quel numéro le cabinet peut-il vous rappeler ?'
QUESTION_DOSSIER = 'Si votre appel concerne un dossier, donnez sa référence ou le nom concerné ; sinon, dites non.'
PROPOSITION_CRENEAU = 'Je peux vous proposer un rendez-vous {libelle}. Ce créneau vous convient-il ?'
CRENEAU_NOTE = ('C’est noté, à confirmer : ce créneau vous est réservé et le cabinet vous confirmera le rendez-vous. Je ne peux pas le '
                'confirmer moi-même.')
SANS_CRENEAU = 'Le cabinet vous rappellera pour convenir d’un rendez-vous.'
QUESTION_MESSAGE = 'Souhaitez-vous laisser un message enregistré pour l’avocat ?'
ANNONCE_ENREGISTREMENT = ('Après le signal, vous pourrez laisser votre message. Il sera enregistré pour être transmis à l’avocat du cabinet, '
                          'transcrit sur le serveur du cabinet, et l’enregistrement sera conservé {jours} jours au plus. Si vous préférez '
                          'être rappelé sans laisser de message, tapez 1. Pour terminer, raccrochez ou tapez dièse.')
MESSAGE_ACCUEIL_DEFAUT = ('Bonjour, vous êtes bien au cabinet. Nous ne pouvons pas vous répondre pour le moment : vous êtes sur le '
                          'répondeur automatique du cabinet.')
MERCI_MESSAGE = 'Merci. Votre message est enregistré et sera transmis à l’avocat. Aucun délai de réponse n’est garanti. Au revoir.'
MERCI_RAPPEL = 'Merci. Votre demande de rappel est notée et sera transmise à l’avocat. Aucun délai de réponse n’est garanti. Au revoir.'
RAPPEL_SANS_MESSAGE = 'Entendu : aucun message n’est enregistré. Le cabinet vous rappellera. Au revoir.'
PAS_DE_CONSEIL = 'Je ne peux pas donner de conseil juridique par téléphone. Je note votre question pour l’avocat.'
SECRET = 'Je ne peux donner aucune information sur un dossier ni sur les clients du cabinet. Je transmets votre demande à l’avocat.'
DETRESSE = ('Si vous êtes en danger, raccrochez et appelez tout de suite le 112, le 17 pour la police ou le 15 pour une urgence médicale. '
            'Je préviens aussi l’avocat.')
URGENCE_NOTEE = 'Je note que c’est urgent : l’avocat en est prévenu dès maintenant.'
PAS_COMPRIS = 'Je n’ai pas bien entendu. Pouvez-vous répéter ?'
REPLI_MESSAGE = 'Je vous propose de laisser un message.'
MENU_CLAVIER = 'Pour être rappelé, tapez 1. Pour laisser un message, tapez 2.'
FIN_STOP = 'Entendu. Au revoir.'
INFO_ABSENTE = 'Je n’ai pas cette information ; l’avocat pourra vous la donner.'
ANNONCE_SORTANT = ('Bonjour, ici l’assistante virtuelle du {cabinet} : un assistant automatique, et non une personne. J’appelle au sujet '
                   'suivant : {objet}.')
SORTANT_QUESTION = ('Souhaitez-vous laisser une réponse ou un message pour l’avocat ? Vous pouvez aussi demander à être rappelé. Pour '
                    'arrêter cet appel, dites stop.')
SORTANT_RAPPEL = 'Merci. Souhaitez-vous que l’avocat vous rappelle ?'
SORTANT_FIN = 'Merci, je transmets votre réponse à l’avocat. Au revoir.'
SORTANT_OPPOSITION = 'Entendu, cet appel s’arrête et nous ne vous rappellerons pas par ce moyen. Au revoir.'

MESSAGES = {
    'role_insuffisant': 'Action réservée à l’avocat ou à l’administrateur.',
    'reserve_administrateur': 'Réservé à l’administrateur.',
    'route_inconnue': 'Action inconnue.',
    'requete_trop_longue': 'Demande trop longue.',
    'appel_introuvable': 'Appel introuvable.',
    'message_introuvable': 'Message introuvable.',
    'programme_introuvable': 'Appel programmé introuvable.',
    'creneau_introuvable': 'Créneau introuvable.',
    'creneau_deja_decide': 'Ce créneau a déjà été confirmé ou refusé.',
    'creneau_devenu_occupe': 'Ce créneau n’est plus libre dans l’agenda.',
    'dossier_introuvable': 'Dossier introuvable.',
    'conversation_non_qualifiee': 'Conversation réelle par la ligne du cabinet : bientôt disponible (essai réel avec la ligne SIP du cabinet à faire).',
    'appel_non_valide': 'Cet appel n’a pas été validé par l’avocat (objet et texte) : il ne peut pas partir.',
    'validation_perimee': 'L’objet, le texte ou le numéro ont changé depuis la validation : l’avocat doit valider de nouveau.',
    'objet_requis': 'Indiquez l’objet précis de l’appel.',
    'texte_requis': 'Indiquez le texte exact que l’assistante dira (600 caractères au plus).',
    'demarchage_interdit': 'Numéro inconnu du cabinet : un appel confié à l’IA ne vise qu’un client, un contact ou un correspondant d’un dossier (jamais de démarchage).',
    'hors_plage_appels': 'En dehors des heures d’appel réglées : l’appel attendra la plage autorisée.',
    'plage_invalide': 'Plage horaire invalide (date et heures de début et de fin, dans les heures d’appel réglées).',
    'essais_invalides': 'Nombre d’essais invalide (1 à 3).',
    'essais_epuises': 'Tous les essais prévus ont été faits.',
    'trop_appels_programmes': 'Trop d’appels programmés pour aujourd’hui (20 au plus).',
    'programme_deja_decide': 'Cet appel programmé a déjà été traité.',
    'numero_invalide': 'Numéro de téléphone invalide.',
    'reglages_modifies_recharger': 'Les réglages du standard ont été modifiés depuis l’affichage : rechargez la page, puis recommencez.',
    'conservation_invalide': 'Durée de conservation invalide : de 7 à 365 jours.',
    'horaire_invalide': 'Horaire invalide (format 09:00, début avant la fin).',
    'jours_invalides': 'Choisissez au moins un jour.',
    'adresse_courriel_invalide': 'Adresse électronique invalide.',
    'mots_invalides': 'Mots d’urgence invalides (40 au plus, 60 caractères chacun).',
    'texte_trop_long': 'Texte trop long.',
    'confirmation_requise': 'Confirmez la suppression : elle est définitive pour l’audio (la transcription est gardée).',
    'audio_non_echu': 'Cet audio n’a pas atteint la durée de conservation réglée : sa suppression n’est pas proposée.',
    'audio_absent': 'Audio absent ou déjà supprimé.',
    'audio_invalide': 'Audio illisible (WAV attendu).',
    'audio_trop_long': 'Message trop long.',
    'evenement_invalide': 'Événement du standard illisible ou incomplet.',
    'evenement_inconnu': 'Type d’événement du standard inconnu.',
    'version_contrat': 'Version du contrat d’événements non prise en charge : mettez à jour le pont.',
    'appel_termine': 'Cet appel est terminé.',
    'trop_de_tours': 'Conversation trop longue : l’appel se termine par une prise de message.',
    'reference_invalide': 'Référence d’appel invalide.',
    'tache_deja_creee': 'Une tâche est déjà ouverte pour cet appel.',
    'methode_refusee': 'Méthode refusée.',
    'format_invalide': 'Format d’événement invalide (JSON attendu).',
    'transcription_indisponible': 'Transcription locale indisponible : le message reste à écouter.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'reserve_administrateur': '403 Forbidden', 'route_inconnue': '404 Not Found',
           'appel_introuvable': '404 Not Found', 'message_introuvable': '404 Not Found', 'programme_introuvable': '404 Not Found',
           'creneau_introuvable': '404 Not Found', 'dossier_introuvable': '404 Not Found', 'audio_absent': '404 Not Found',
           'reglages_modifies_recharger': '409 Conflict', 'creneau_deja_decide': '409 Conflict', 'creneau_devenu_occupe': '409 Conflict',
           'programme_deja_decide': '409 Conflict', 'validation_perimee': '409 Conflict', 'tache_deja_creee': '409 Conflict',
           'requete_trop_longue': '413 Payload Too Large', 'conversation_non_qualifiee': '503 Service Unavailable'}

EXPORT = (('accueil_telephonique', 'appels_du_standard', 'standard56120_appels', 'desk.sqlite3', 'dossier'),
          ('accueil_telephonique', 'messages_du_standard', 'standard56120_messages', 'desk.sqlite3', ('appel', 'standard56120_appels', 'id', 'dossier')),
          ('accueil_telephonique', 'creneaux_a_confirmer', 'standard56120_creneaux', 'desk.sqlite3', ('appel', 'standard56120_appels', 'id', 'dossier')),
          ('accueil_telephonique', 'notifications_d_urgence', 'standard56120_notifications', 'desk.sqlite3', ('appel', 'standard56120_appels', 'id', 'dossier')),
          ('accueil_telephonique', 'appels_programmes', 'standard56120_programmes', 'desk.sqlite3', 'dossier'))
EXPORT_EXCLUES = ()
SCHEMA = '''
CREATE TABLE IF NOT EXISTS standard56120_appels(id TEXT PRIMARY KEY, sens TEXT NOT NULL, mode TEXT NOT NULL, simulation INTEGER NOT NULL DEFAULT 0,
  reference TEXT NOT NULL DEFAULT '', numero TEXT NOT NULL DEFAULT '', nom TEXT NOT NULL DEFAULT '', numero_rappel TEXT NOT NULL DEFAULT '',
  motif TEXT NOT NULL DEFAULT '', resume TEXT NOT NULL DEFAULT '', urgence INTEGER NOT NULL DEFAULT 0, urgence_motifs TEXT NOT NULL DEFAULT '[]',
  etat TEXT NOT NULL DEFAULT 'en_cours', dossier_evoque TEXT NOT NULL DEFAULT '', dossier_propose TEXT NOT NULL DEFAULT '',
  dossier_propose_raison TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', rattache_par TEXT NOT NULL DEFAULT '',
  tache TEXT NOT NULL DEFAULT '', conversation TEXT NOT NULL DEFAULT '[]', contexte TEXT NOT NULL DEFAULT '{}', annonce_ia INTEGER NOT NULL DEFAULT 0,
  programme TEXT NOT NULL DEFAULT '', debut TEXT NOT NULL, fin TEXT NOT NULL DEFAULT '', duree INTEGER NOT NULL DEFAULT 0,
  traite_par TEXT NOT NULL DEFAULT '', traite_le TEXT NOT NULL DEFAULT '', maj TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS standard56120_appels_debut ON standard56120_appels(debut);
CREATE UNIQUE INDEX IF NOT EXISTS standard56120_appels_reference ON standard56120_appels(reference) WHERE reference<>'';
CREATE TABLE IF NOT EXISTS standard56120_messages(id TEXT PRIMARY KEY, appel TEXT NOT NULL, cree TEXT NOT NULL,
  audio_fichier TEXT NOT NULL DEFAULT '', audio_sha256 TEXT NOT NULL DEFAULT '', audio_taille INTEGER NOT NULL DEFAULT 0,
  audio_duree REAL NOT NULL DEFAULT 0, audio_present INTEGER NOT NULL DEFAULT 0, audio_supprime_le TEXT NOT NULL DEFAULT '',
  audio_supprime_par TEXT NOT NULL DEFAULT '', conserver INTEGER NOT NULL DEFAULT 0, conserver_par TEXT NOT NULL DEFAULT '',
  transcription TEXT NOT NULL DEFAULT '', transcription_etat TEXT NOT NULL DEFAULT 'a_faire', transcription_source TEXT NOT NULL DEFAULT '',
  resume TEXT NOT NULL DEFAULT '', ecoute INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS standard56120_messages_appel ON standard56120_messages(appel);
CREATE TABLE IF NOT EXISTS standard56120_creneaux(id TEXT PRIMARY KEY, appel TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL,
  libelle TEXT NOT NULL, evenement TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL, decide_par TEXT NOT NULL DEFAULT '',
  decide_le TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS standard56120_notifications(id TEXT PRIMARY KEY, appel TEXT NOT NULL, canal TEXT NOT NULL, etat TEXT NOT NULL,
  motif TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS standard56120_programmes(id TEXT PRIMARY KEY, numero TEXT NOT NULL, nom TEXT NOT NULL DEFAULT '',
  contact TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', objet TEXT NOT NULL, precision TEXT NOT NULL DEFAULT '', texte TEXT NOT NULL,
  plage_debut TEXT NOT NULL, plage_fin TEXT NOT NULL, essais_max INTEGER NOT NULL DEFAULT 1, essais INTEGER NOT NULL DEFAULT 0,
  etat TEXT NOT NULL, empreinte TEXT NOT NULL, valide_par TEXT NOT NULL DEFAULT '', valide_le TEXT NOT NULL DEFAULT '',
  valide_empreinte TEXT NOT NULL DEFAULT '', compte_rendu TEXT NOT NULL DEFAULT '', appel TEXT NOT NULL DEFAULT '',
  cree_par TEXT NOT NULL, cree TEXT NOT NULL, maj TEXT NOT NULL);
'''


def message(code):
    code = str(code).split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .fonoster56119 import MESSAGES as M119
        if code in M119:
            return M119[code]
    except Exception:   # noqa: BLE001
        pass
    return 'Opération refusée.'


def ensure_schema(desk):
    """Migration additive (rien de réécrit ni supprimé) ; ensemble « déjà préparé » borné, clé ``id(desk.db)`` et dossier d'état."""
    cle = (id(desk.db), str((getattr(desk, 'c', None) or {}).get('state_dir') or ''))
    if cle in _SCHEMAS:
        return
    desk.db.executescript(SCHEMA)
    if len(_SCHEMAS) >= 256:
        _SCHEMAS.clear()
    _SCHEMAS.add(cle)


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _maintenant()).astimezone(timezone.utc).isoformat(timespec='seconds')


def _plier(texte):
    return ' '.join(re.sub(r"[’'\-,.;:!?«»\"()]", ' ', fold(str(texte or ''))).split())


def _contient(plie, mots):
    return [m for m in mots if (' ' + m + ' ') in (' ' + plie + ' ') or (len(m) > 4 and m in plie)]


def masquer(numero):
    from .fonoster56119 import masquer as m
    return m(numero)


def numero_fictif(n=0):
    """Numéro de la tranche fictive (+33 1 00 00 00 xx, jamais attribuée), construit à l'exécution ; jamais composé."""
    return '+' + '33' + '1' + '0' * 6 + '%02d' % (int(n) % 100)


def _chiffres(texte):
    brut = str(texte or '')
    chiffres = re.sub(r'\D', '', brut)
    return ('+' if brut.strip().startswith('+') else '') + chiffres


def numero_valide(numero):
    n = _chiffres(numero)
    return n if re.fullmatch(r'\+?[0-9]{6,15}', n) else ''


def qualifie():
    """La conversation réelle par la ligne du cabinet n'est proposée que si ce module ET le lanceur du pont (lot FO) sont qualifiés."""
    if not QUALIFIE:
        return False
    try:
        from .fonoster_serveur56120 import racine
        return bool(racine().QUALIFIE)
    except Exception:   # noqa: BLE001 — en cas de doute : non qualifiée
        return False


def ia_en_pause(desk):
    try:
        from .arret5643 import global_paused, manual_paused
        return bool(manual_paused(desk) or global_paused(desk))
    except Exception:   # noqa: BLE001
        return False


def _zone(desk):
    try:
        from .juridiction56120 import zone
        return zone(desk)
    except Exception:   # noqa: BLE001
        from zoneinfo import ZoneInfo
        from .juridiction56120 import FUSEAU_PAR_DEFAUT
        return ZoneInfo(FUSEAU_PAR_DEFAUT)


# ================================================================================================ réglages
def _defaut():
    return {'nom_cabinet': '', 'informations': {'adresse': '', 'horaires': '', 'acces': '', 'pieces': ''},
            'ouverture': {'jours': [0, 1, 2, 3, 4], 'plages': [['09:00', '12:30'], ['14:00', '18:30']]},
            'appels_sortants': {'jours': [0, 1, 2, 3, 4], 'debut': '09:00', 'fin': '19:00'},
            'message_accueil': MESSAGE_ACCUEIL_DEFAUT, 'regles_urgence': [r[0] for r in REGLES_URGENCE], 'mots_urgence': [],
            'notification': {'talk': True, 'courriel': '', 'sms': False, 'sms_numero_file': ''},
            'conservation_jours': CONSERVATION_DEFAUT, 'audio_export': 'inclure', 'version': 0}


def reglages(desk):
    """Réglages du standard (valeurs par défaut complétées) ; jamais de secret en clair (le portable du SMS est au coffre)."""
    r = _defaut()
    try:
        enregistre = desk.settings(CLE_REGLAGES, None)
    except Exception:   # noqa: BLE001
        enregistre = None
    if isinstance(enregistre, dict):
        for k, v in enregistre.items():
            if k in r and isinstance(r[k], dict) and isinstance(v, dict):
                r[k] = {**r[k], **v}
            elif k in r:
                r[k] = v
    try:
        r['conservation_jours'] = min(CONSERVATION_MAX, max(CONSERVATION_MIN, int(r['conservation_jours'])))
    except (TypeError, ValueError):
        r['conservation_jours'] = CONSERVATION_DEFAUT
    return r


def nom_cabinet(desk, r=None):
    r = r or reglages(desk)
    nom = str(r.get('nom_cabinet') or '').strip()
    return ('cabinet ' + nom) if nom and not fold(nom).startswith('cabinet') else (nom or 'cabinet')


def _heure(valeur):
    texte = str(valeur or '').strip()
    if not re.fullmatch(r'([01][0-9]|2[0-3]):[0-5][0-9]', texte):
        raise Stop('horaire_invalide')
    return texte


def _jours(valeur):
    try:
        jours = sorted({int(x) for x in (valeur or [])})
    except (TypeError, ValueError):
        raise Stop('jours_invalides') from None
    if not jours or any(j < 0 or j > 6 for j in jours):
        raise Stop('jours_invalides')
    return jours


def _texte(valeur, limite, code='texte_trop_long'):
    texte = str(valeur or '').strip()
    if len(texte) > limite:
        raise Stop(code)
    return texte


def service_sms(desk):
    """Service SMS utilisable pour prévenir l'avocat : aujourd'hui, Bland (connecteur activé, outil SMS listé) ; sinon ''."""
    try:
        from . import bland56109 as b
        if b.utilisable(desk) and b._chercher(desk, r'sms|text_?message|send_?text', 'ecriture'):
            return 'bland'
    except Exception:   # noqa: BLE001
        pass
    return ''


def _coffre(desk):
    return Path(str(desk.c['state_dir'])) / 'vault' / 'standard56120'


def enregistrer_reglages(desk, acteur, role, data):
    """Paramètres du standard (administrateur) ; version comparée (409) ; le portable du SMS va au coffre et n'est jamais réaffiché."""
    if role != 'administrateur':
        raise Stop('reserve_administrateur')
    ancien = reglages(desk)
    try:
        version = int(data.get('version'))
    except (TypeError, ValueError):
        raise Stop('reglages_modifies_recharger') from None
    if version != int(ancien.get('version') or 0):
        raise Stop('reglages_modifies_recharger')
    r = dict(ancien)
    r['nom_cabinet'] = _texte(data.get('nom_cabinet', ancien['nom_cabinet']), 120)
    infos = data.get('informations') if isinstance(data.get('informations'), dict) else {}
    r['informations'] = {k: _texte(infos.get(k, ancien['informations'].get(k, '')), 400) for k in ('adresse', 'horaires', 'acces', 'pieces')}
    ouv = data.get('ouverture') if isinstance(data.get('ouverture'), dict) else ancien['ouverture']
    plages = []
    for p in (ouv.get('plages') or [])[:3]:
        if isinstance(p, (list, tuple)) and len(p) == 2 and (str(p[0]).strip() or str(p[1]).strip()):
            a, b = _heure(p[0]), _heure(p[1])
            if a >= b:
                raise Stop('horaire_invalide')
            plages.append([a, b])
    if not plages:
        raise Stop('horaire_invalide')
    r['ouverture'] = {'jours': _jours(ouv.get('jours')), 'plages': plages}
    sort = data.get('appels_sortants') if isinstance(data.get('appels_sortants'), dict) else ancien['appels_sortants']
    a, b = _heure(sort.get('debut')), _heure(sort.get('fin'))
    if a >= b:
        raise Stop('horaire_invalide')
    r['appels_sortants'] = {'jours': _jours(sort.get('jours')), 'debut': a, 'fin': b}
    r['message_accueil'] = _texte(data.get('message_accueil', ancien['message_accueil']), 800) or MESSAGE_ACCUEIL_DEFAUT
    connues = {x[0] for x in REGLES_URGENCE}
    regles = data.get('regles_urgence', ancien['regles_urgence'])
    r['regles_urgence'] = sorted({str(x) for x in (regles or []) if str(x) in connues})
    mots = data.get('mots_urgence', ancien['mots_urgence'])
    if isinstance(mots, str):
        mots = mots.splitlines()
    mots = [str(m).strip() for m in (mots or []) if str(m).strip()]
    if len(mots) > 40 or any(len(m) > 60 for m in mots):
        raise Stop('mots_invalides')
    r['mots_urgence'] = mots
    notif = data.get('notification') if isinstance(data.get('notification'), dict) else {}
    courriel = _texte(notif.get('courriel', ancien['notification'].get('courriel', '')), 254)
    if courriel and not re.fullmatch(r'[^@\s<>"]{1,64}@[A-Za-z0-9.-]{1,190}\.[A-Za-z]{2,24}', courriel):
        raise Stop('adresse_courriel_invalide')
    n = {'talk': notif.get('talk', ancien['notification'].get('talk', True)) is True, 'courriel': courriel,
         'sms': notif.get('sms', ancien['notification'].get('sms', False)) is True,
         'sms_numero_file': ancien['notification'].get('sms_numero_file', '')}
    portable = str(notif.get('sms_numero') or '').strip()
    if portable:
        propre = numero_valide(portable)
        if not propre:
            raise Stop('numero_invalide')
        from .vault567 import write
        n['sms_numero_file'] = write(_coffre(desk) / ('sms-portable-%s.secret' % secrets.token_hex(8)), propre)
    r['notification'] = n
    try:
        jours = int(data.get('conservation_jours', ancien['conservation_jours']))
    except (TypeError, ValueError):
        raise Stop('conservation_invalide') from None
    if not CONSERVATION_MIN <= jours <= CONSERVATION_MAX:
        raise Stop('conservation_invalide')
    r['conservation_jours'] = jours
    r['audio_export'] = 'exclure' if data.get('audio_export', ancien['audio_export']) == 'exclure' else 'inclure'
    r['version'] = version + 1
    desk.setting(CLE_REGLAGES, r)
    desk.audit('standard56120_reglages', {'par': str(acteur)[:120], 'conservation_jours': jours, 'audio_export': r['audio_export'],
                                         'sms': n['sms'], 'talk': n['talk'], 'courriel': bool(courriel), 'portable_au_coffre': bool(portable)})
    return {'ok': True, 'version': r['version'], 'message': 'Réglages du standard enregistrés.'}


def _portable(r):
    chemin = (r.get('notification') or {}).get('sms_numero_file') or ''
    if not chemin:
        return ''
    try:
        from .common import read_secret
        return read_secret(chemin)
    except (Stop, OSError):
        return ''


def ouvert(desk, maintenant=None, r=None):
    """Heures d'ouverture du cabinet (fuseau du cabinet) : en dehors, message seul."""
    r = r or reglages(desk)
    local = (maintenant or _maintenant()).astimezone(_zone(desk))
    if local.weekday() not in r['ouverture']['jours']:
        return False
    hm = local.strftime('%H:%M')
    return any(a <= hm < b for a, b in r['ouverture']['plages'])


def dans_plage_appels(desk, maintenant=None, r=None):
    r = r or reglages(desk)
    local = (maintenant or _maintenant()).astimezone(_zone(desk))
    s = r['appels_sortants']
    return local.weekday() in s['jours'] and s['debut'] <= local.strftime('%H:%M') < s['fin']


def texte_information_rgpd(desk, r=None):
    """Texte d'information pour le site et la messagerie vocale (à relire par le cabinet ; sous sa responsabilité)."""
    r = r or reglages(desk)
    return ('Le standard téléphonique du %s est tenu par une assistante virtuelle, un assistant automatique qui l’annonce dès le début de '
            'l’appel. Elle note l’objet de votre appel, vos coordonnées et, si vous le souhaitez, un message enregistré, pour les transmettre '
            'à l’avocat. Vos paroles sont transcrites sur le serveur du cabinet, sans service extérieur. Le message audio est conservé %d '
            'jours au plus ; la transcription écrite est conservée avec la fiche de l’appel, comme les autres correspondances du cabinet. '
            'Vous pouvez refuser l’enregistrement (touche 1 : rappel sans message) et exercer vos droits d’accès, de rectification et '
            'd’effacement auprès du cabinet. Aucun conseil juridique n’est donné par l’assistante.') % (nom_cabinet(desk, r), r['conservation_jours'])


# ================================================================================================ détection
def urgences(desk, texte, r=None):
    """Motifs d'urgence trouvés : règles intégrées cochées et mots déclarés par le cabinet (comparaison sans accents ni casse)."""
    r = r or reglages(desk)
    plie = _plier(texte)
    if not plie:
        return []
    out = []
    for ident, _libelle, mots in REGLES_URGENCE:
        if ident in r['regles_urgence'] and _contient(plie, mots):
            out.append(ident)
    for mot in r['mots_urgence']:
        m = _plier(mot)
        if m and (' ' + m + ' ') in (' ' + plie + ' '):
            out.append('mot:' + mot)
    return out


def detresse(texte):
    return bool(_contient(_plier(texte), _DETRESSE))


def question_juridique(texte):
    return bool(_contient(_plier(texte), [_plier(x) for x in _JURIDIQUE]))


def demande_secret(texte):
    return bool(_contient(_plier(texte), [_plier(x) for x in _SECRET]))


def classer(texte):
    plie = _plier(texte)
    for motif, mots in _MOTS_MOTIFS:
        if _contient(plie, mots):
            return motif
    if informations_demandees(texte):
        return 'information'
    return 'message'


def informations_demandees(texte):
    plie = _plier(texte)
    return [k for k, mots in _INFOS if _contient(plie, [_plier(m) for m in mots])]


def oui(texte):
    plie = _plier(texte)
    return bool(_contient(plie, _OUI)) and not _contient(plie, ('non', 'pas', 'ne convient'))


def non(texte):
    plie = _plier(texte)
    return bool(_contient(plie, _NON)) and not oui(texte)


def arret_demande(texte):
    return bool(_contient(_plier(texte), [_plier(x) for x in _STOP]))


def extraire_nom(texte):
    t = str(texte or '').strip().strip('.!?')
    t = re.sub(r"^(?:bonjour[, ]*)?(?:je m[’']appelle|je suis|mon nom est|moi c[’']est|c[’']est|ici)\s+", '', t, flags=re.I)
    t = re.sub(r'\s+', ' ', t)
    return t[:80]


def dossier_probable(desk, textes, numero=''):
    """Dossier PROPOSÉ (jamais rattaché) : référence ou nom cité, ou numéro connu d'un contact relié. Rend (id, raison) ou ('', '')."""
    from .common import load_matters
    plie = _plier(' '.join(str(t or '') for t in textes))
    try:
        matters = load_matters(desk.c, unfiltered=True)
    except Exception:   # noqa: BLE001
        matters = []
    for m in matters:
        for ref in [m.get('id')] + list(m.get('references') or []):
            if ref and _plier(ref) and (' ' + _plier(ref) + ' ') in (' ' + plie + ' '):
                return str(m['id']), 'référence citée par l’appelant'
    for m in matters:
        for nom in [m.get('client_name')] + list(m.get('aliases') or []):
            p = _plier(nom)
            if p and len(p) >= 4 and (' ' + p + ' ') in (' ' + plie + ' '):
                return str(m['id']), 'nom cité par l’appelant'
    fin = re.sub(r'\D', '', str(numero or ''))[-9:]
    if len(fin) == 9:
        try:
            for r in desk.db.execute("SELECT l.matter, c.phone FROM contacts5636 c JOIN contact_links5636 l ON l.contact=c.id WHERE c.archived=0 AND c.phone<>''"):
                if re.sub(r'\D', '', r['phone'])[-9:] == fin:
                    return str(r['matter']), 'numéro connu d’un contact relié au dossier'
        except Exception:   # noqa: BLE001 — carnet absent : aucune proposition par le numéro
            pass
    return '', ''


def numero_connu(desk, numero):
    """Client, contact ou correspondant connu du cabinet (aucun démarchage) : (nature, référence, nom) ou None."""
    fin = re.sub(r'\D', '', str(numero or ''))[-9:]
    if len(fin) < 9:
        return None
    try:
        for r in desk.db.execute("SELECT id, name, first_name, phone FROM contacts5636 WHERE archived=0 AND phone<>''"):
            if re.sub(r'\D', '', r['phone'])[-9:] == fin:
                return ('contact', r['id'], (str(r['first_name'] or '') + ' ' + str(r['name'] or '')).strip())
    except Exception:   # noqa: BLE001
        pass
    try:
        from .common import load_matters
        for m in load_matters(desk.c, unfiltered=True):
            for c in m.get('correspondents') or []:
                if re.sub(r'\D', '', str(c.get('phone') or ''))[-9:] == fin:
                    return ('correspondant', str(m['id']), str(c.get('name') or m.get('client_name') or ''))
    except Exception:   # noqa: BLE001
        pass
    return None


def contacts_avec_numero(desk, limite=200):
    try:
        return [{'id': r['id'], 'nom': (str(r['first_name'] or '') + ' ' + str(r['name'] or '')).strip(), 'numero_masque': masquer(r['phone'])}
                for r in desk.db.execute("SELECT id, name, first_name, phone FROM contacts5636 WHERE archived=0 AND phone<>'' ORDER BY name LIMIT ?", (limite,))]
    except Exception:   # noqa: BLE001
        return []


# ================================================================================================ appels : lecture et écriture
def _appel(desk, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM standard56120_appels WHERE id=?', (str(ident or ''),)).fetchone()
    if not row:
        raise Stop('appel_introuvable')
    return row


def _appel_visible(desk, acteur, role, ident):
    """Fiche d'un appel pour une personne : un appel rattaché à un dossier qu'elle ne voit pas répond « introuvable »."""
    row = _appel(desk, ident)
    if row['dossier'] and row['dossier'] in _visibles(desk, acteur, role):
        raise Stop('appel_introuvable')
    return row


def _ctx(row):
    try:
        return json.loads(row['contexte'] or '{}')
    except ValueError:
        return {}


def _conv(row):
    try:
        return json.loads(row['conversation'] or '[]')
    except ValueError:
        return []


def _maj(desk, ident, **champs):
    champs['maj'] = _iso()
    for k in ('contexte', 'conversation', 'urgence_motifs'):
        if k in champs and not isinstance(champs[k], str):
            champs[k] = json.dumps(champs[k], ensure_ascii=False)
    desk.db.execute('UPDATE standard56120_appels SET %s WHERE id=?' % ','.join('%s=?' % k for k in champs), tuple(champs.values()) + (ident,))
    desk.db.commit()


def _nouvel_appel(desk, sens, mode, reference, numero, simulation, programme=''):
    ensure_schema(desk)
    old = desk.db.execute('SELECT id FROM standard56120_appels WHERE reference=?', (reference,)).fetchone() if reference else None
    if old:
        return old['id'], True
    ident = 'ap-' + uuid.uuid4().hex[:20]
    stamp = _iso()
    desk.db.execute('INSERT INTO standard56120_appels(id,sens,mode,simulation,reference,numero,debut,maj,programme) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident, sens, mode, int(bool(simulation)), reference, numero, stamp, stamp, programme))
    desk.db.commit()
    desk.audit('standard56120_appel', {'appel': ident, 'sens': sens, 'mode': mode, 'de': masquer(numero), 'simulation': bool(simulation)})
    return ident, False


def _noter(conv, qui, texte):
    if texte:
        conv.append({'qui': qui, 'texte': str(texte)[:1000], 'a': _iso()})


def _a_dire(conv, actions, texte, interruptible=True):
    _noter(conv, 'ia', texte)
    actions.append({'action': 'dire', 'texte': texte, 'langue': 'fr-FR', 'interruptible': bool(interruptible)})


def _ecouter(actions, suite, touches=False):
    actions.append({'action': 'ecouter', 'source': 'touches' if touches else 'parole_et_touches', 'chiffres': 1, 'delai': 6,
                    'duree_max': 20, 'suite': suite, 'interruptible': True})


def _enregistrer(desk, conv, actions, r, ctx):
    _a_dire(conv, actions, ANNONCE_ENREGISTREMENT.format(jours=r['conservation_jours']), interruptible=False)
    actions.append({'action': 'enregistrer', 'suite': 'message', 'duree_max': 120, 'touche_refus': '1', 'touche_fin': '#', 'bip': True,
                    'format': {'type': 'audio/wav', 'frequence': 16000, 'canaux': 1}})
    ctx['etape'] = 'enregistrement'


def _raccrocher(actions):
    actions.append({'action': 'raccrocher'})


# ------------------------------------------------------------------------------------------------ urgence et notifications
def _texte_alerte(desk, row, motifs, propos=''):
    base = os.environ.get('AXIORHUB_PUBLIC_URL', '').rstrip('/')
    lien = (base + '/accueil-administratif?vue=appels#appel-' + row['id']) if base.startswith('https://') else '/accueil-administratif?vue=appels#appel-' + row['id']
    numero = row['numero_rappel'] or row['numero']
    return ('Appel urgent reçu par le standard%s. Motif : %s. Appelant : %s. Rappeler : %s.%s Fiche : %s' % (
        ' (appel simulé)' if row['simulation'] else '', MOTIFS.get(row['motif'], 'non précisé'), row['nom'] or 'nom non donné',
        numero or 'numéro inconnu', (' Propos : « %s »' % propos[:200]) if propos else '', lien)), lien


def _noter_notif(desk, appel, canal, etat, motif=''):
    desk.db.execute('INSERT INTO standard56120_notifications(id,appel,canal,etat,motif,le) VALUES(?,?,?,?,?,?)',
                    ('nt-' + uuid.uuid4().hex[:20], appel, canal, etat, str(motif)[:200], _iso()))
    desk.db.commit()


def _envoyer_talk(desk, texte):
    """Message dans le salon privé « AxiorHub · alertes du standard » du compte Nextcloud du cabinet (créé au besoin, aucun invité)."""
    nc = desk.c.get('nextcloud') or {}
    if not str(nc.get('url') or '').startswith('https://') or not nc.get('username'):
        return 'non_regle', 'Nextcloud non relié'
    from .data_policy5689 import exiger
    exiger(desk.c, 'notification', 'serveur_cabinet', finalite='standard_urgence', local=True)
    from urllib.parse import quote, urlencode
    from .talk568 import Talk
    client = Talk(nc)
    jeton = str(desk.settings('standard56120:salon_talk', '') or '')
    if not jeton:
        jeton = client.find(SALON_TALK) or client.create(SALON_TALK)
        desk.setting('standard56120:salon_talk', jeton)
    if not re.fullmatch(r'[A-Za-z0-9]{4,128}', jeton):
        raise Stop('jeton_salon_talk_invalide')
    client.http.request('POST', client.http.base + '/ocs/v2.php/apps/spreed/api/v1/chat/' + quote(jeton, safe='') + '?format=json',
                        urlencode({'message': texte[:1500]}).encode(), {'Content-Type': 'application/x-www-form-urlencoded'}, 200_000)
    return 'envoye', ''


def _envoyer_courriel(desk, adresse, sujet, texte):
    if not adresse:
        return 'non_regle', 'adresse non réglée'
    smtp = desk.c.get('smtp') or {}
    if not smtp.get('enabled') or not smtp.get('host'):
        return 'non_regle', 'envoi de courriels non configuré'
    from .data_policy5689 import exiger
    exiger(desk.c, 'courriel', 'messagerie_cabinet', finalite='standard_urgence', labels=('contacts',))
    from .connexion5648 import send_mail
    return ('envoye', '') if send_mail(desk.c, adresse, sujet, texte) else ('non_regle', 'envoi de courriels non configuré')


def _envoyer_sms(desk, numero, texte, cle):
    """SMS à l'avocat par le service réglé. Bland : la demande est PRÉPARÉE (règle de Bland : chaque envoi est confirmé par l'avocat)."""
    service = service_sms(desk)
    if not service or not numero:
        return 'non_regle', 'aucun service SMS réglé' if not service else 'portable non réglé'
    from . import bland56109 as b
    t = b._chercher(desk, r'sms|text_?message|send_?text', 'ecriture')
    props = ((t or {}).get('inputSchema') or {}).get('properties') or {}
    k_num = next((k for k in ('phone_number', 'to', 'number', 'phone', 'recipient') if k in props), None)
    k_txt = next((k for k in ('message', 'text', 'body') if k in props), None)
    if not t or not k_num or not k_txt:
        return 'non_regle', 'outil SMS non reconnu'
    b.preparer(desk, 'standard56120', 'administrateur', t['name'], {k_num: numero, k_txt: texte[:300]}, cle, declencheur='standard56120', nature='sms')
    return 'prepare', ''


def notifier_urgence(desk, ident, propos=''):
    """Prévient l'avocat tout de suite (une fois par appel) : Talk, courriel, SMS si réglé. Appel simulé : tout est noté « simulé », rien ne part."""
    row = _appel(desk, ident)
    r = reglages(desk)
    texte, _lien = _texte_alerte(desk, row, json.loads(row['urgence_motifs'] or '[]'), propos)
    sujet = 'Appel urgent — standard du cabinet'
    n = r['notification']
    canaux = (('talk', n.get('talk')), ('courriel', bool(n.get('courriel'))), ('sms', bool(n.get('sms'))))
    sortie = {}
    for canal, actif in canaux:
        if not actif:
            if canal != 'sms':
                _noter_notif(desk, ident, canal, 'non_regle', 'canal désactivé dans les réglages')
                sortie[canal] = 'non_regle'
            continue
        if row['simulation']:
            _noter_notif(desk, ident, canal, 'simule')
            sortie[canal] = 'simule'
            continue
        try:
            if canal == 'talk':
                etat, motif = _envoyer_talk(desk, texte)
            elif canal == 'courriel':
                etat, motif = _envoyer_courriel(desk, n.get('courriel'), sujet, texte)
            else:
                etat, motif = _envoyer_sms(desk, _portable(r), texte, 'standard56120-' + ident)
        except Stop as ex:
            code = str(ex).split(':')[0]
            etat = 'refuse' if code in ('mode_local_strict', 'prestataire_non_admis', 'outil_inconnu', 'region_non_admise', 'region_inconnue',
                                        'correspondance_confidentielle', 'politique_illisible') else 'echec'
            motif = code
        except Exception as ex:   # noqa: BLE001 — un canal en échec n'empêche pas les autres
            etat, motif = 'echec', type(ex).__name__
        _noter_notif(desk, ident, canal, etat, motif)
        sortie[canal] = etat
    desk.audit('standard56120_urgence', {'appel': ident, 'canaux': sortie, 'de': masquer(row['numero']), 'simulation': bool(row['simulation'])})
    try:
        from .live430 import emit
        emit(desk, 'attention', ('Appel simulé marqué urgent' if row['simulation'] else 'Appel urgent reçu par le standard') +
             ' : fiche à consulter dans Accueil administratif.', dedupe='standard56120-urgence-' + ident)
        desk.db.commit()
    except Exception:   # noqa: BLE001
        pass
    return sortie


def _verifier_urgence(desk, ident, ctx, texte, conv, actions, r):
    trouves = urgences(desk, texte, r) + (['detresse'] if detresse(texte) else [])
    if not trouves:
        return
    row = _appel(desk, ident)
    deja = json.loads(row['urgence_motifs'] or '[]')
    motifs = sorted(set(deja) | set(trouves))
    _maj(desk, ident, urgence=1, urgence_motifs=motifs)
    if 'detresse' in trouves and not ctx.get('detresse_dite'):
        ctx['detresse_dite'] = True
        _a_dire(conv, actions, DETRESSE, interruptible=False)
    if not ctx.get('urgence_notifiee'):
        ctx['urgence_notifiee'] = True
        if 'detresse' not in trouves:
            _a_dire(conv, actions, URGENCE_NOTEE)
        notifier_urgence(desk, ident, texte)


# ------------------------------------------------------------------------------------------------ créneaux « à confirmer »
def _calculer_creneaux(desk, maintenant=None):
    """Créneaux libres de TOUS les agendas reliés (``creneaux56116``) ; un créneau « à confirmer » du standard est déjà un événement
    de l'Agenda personnel : il n'est plus proposé. Agenda injoignable ou non relié : aucun créneau (jamais un créneau supposé libre)."""
    from .creneaux56116 import calculer
    etat = calculer(desk, owner='cabinet', maintenant=maintenant, exclure_cle='standard56120')
    return list(etat.get('creneaux') or []) if etat.get('statut') == 'ok' else []


def _libre(desk, debut, fin):
    from . import agenda5634
    agenda5634.schema(desk)
    return not desk.db.execute("SELECT 1 FROM agenda5634 WHERE status='actif' AND starts<? AND ends>?",
                               (datetime.fromisoformat(fin).astimezone(timezone.utc).isoformat(),
                                datetime.fromisoformat(debut).astimezone(timezone.utc).isoformat())).fetchone()


def reserver_creneau(desk, ident, creneau):
    """Créneau choisi par l'appelant : événement « À confirmer » dans l'Agenda personnel (il occupe le créneau), et ligne du standard."""
    from . import agenda5634
    row = _appel(desk, ident)
    if not _libre(desk, creneau['start'], creneau['end']):
        raise Stop('creneau_devenu_occupe')
    titre = 'À confirmer — rendez-vous demandé par téléphone' + (' (' + row['nom'][:60] + ')' if row['nom'] else '')
    data = {'title': titre, 'kind': 'rendez_vous', 'matter': '', 'location': '', 'reminders': [],
            'description': 'Créneau proposé par l’assistante virtuelle du standard et choisi par l’appelant ; à confirmer ou refuser par '
                           'l’avocat (Accueil administratif › Appels).' + (' Appel simulé.' if row['simulation'] else '')}
    debut, fin = datetime.fromisoformat(creneau['start']), datetime.fromisoformat(creneau['end'])
    ev = agenda5634.create(desk, data, 'cabinet', when=(debut, fin, False))
    cid = 'cr-' + uuid.uuid4().hex[:20]
    desk.db.execute('INSERT INTO standard56120_creneaux(id,appel,debut,fin,libelle,evenement,etat,cree) VALUES(?,?,?,?,?,?,?,?)',
                    (cid, ident, debut.astimezone(timezone.utc).isoformat(), fin.astimezone(timezone.utc).isoformat(), creneau['libelle'],
                     ev['id'], 'a_confirmer', _iso()))
    desk.db.commit()
    desk.audit('standard56120_creneau', {'appel': ident, 'creneau': cid, 'evenement': ev['id'], 'etat': 'a_confirmer'})
    return cid


def decider_creneau(desk, acteur, role, cid, decision):
    """L'avocat confirme (l'événement perd « À confirmer ») ou refuse (l'événement est annulé, jamais effacé)."""
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    c = desk.db.execute('SELECT * FROM standard56120_creneaux WHERE id=?', (str(cid or ''),)).fetchone()
    if not c:
        raise Stop('creneau_introuvable')
    if c['etat'] != 'a_confirmer':
        raise Stop('creneau_deja_decide')
    from . import agenda5634
    row = _appel_visible(desk, acteur, role, c['appel'])
    if decision == 'confirmer':
        titre = 'Rendez-vous pris par téléphone' + (' (' + row['nom'][:60] + ')' if row['nom'] else '')
        try:
            agenda5634.update(desk, {'id': c['evenement'], 'title': titre})
        except Stop as ex:
            if str(ex).split(':')[0] not in ('evenement_annule',):
                raise
        etat = 'confirme'
    else:
        try:
            agenda5634.cancel(desk, c['evenement'])
        except Stop:
            pass
        etat = 'refuse'
    desk.db.execute('UPDATE standard56120_creneaux SET etat=?, decide_par=?, decide_le=? WHERE id=?', (etat, str(acteur)[:120], _iso(), c['id']))
    desk.db.commit()
    desk.audit('standard56120_creneau', {'appel': c['appel'], 'creneau': c['id'], 'etat': etat, 'par': str(acteur)[:120]})
    return {'ok': True, 'etat': etat, 'message': 'Rendez-vous confirmé dans l’agenda. Pensez à prévenir l’appelant.' if etat == 'confirme'
            else 'Créneau refusé : l’événement « À confirmer » est annulé dans l’agenda.'}


# ------------------------------------------------------------------------------------------------ messages enregistrés
def _dossier_audio(desk):
    d = Path(str(desk.c['state_dir'])) / NOM_DOSSIER / 'audio'
    d.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(d, 0o700)
    except OSError:
        pass
    return d


def _duree_wav(brut):
    try:
        with wave.open(io.BytesIO(brut)) as w:
            return round(w.getnframes() / float(w.getframerate() or 1), 1)
    except (wave.Error, EOFError):
        raise Stop('audio_invalide') from None


def wav_fictif(secondes=1.0, frequence=16000):
    """WAV de silence (pont factice, essais) : aucune voix réelle."""
    tampon = io.BytesIO()
    with wave.open(tampon, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frequence)
        w.writeframes(b'\x00\x00' * int(secondes * frequence))
    return tampon.getvalue()


def transcrire(desk, brut):
    """Transcription LOCALE (``audio.dictate`` : dictée du poste ou passerelle locale ; jamais un service externe). (texte, état)."""
    from .audio import dictate
    try:
        texte = str((dictate(desk.c, brut, 'audio/wav') or {}).get('text') or '').strip()
    except Stop as ex:
        desk.audit('standard56120_transcription', {'erreur': str(ex).split(':')[0][:60]})
        return '', 'indisponible'
    return texte[:20000], ('faite' if texte else 'vide')


def _resume_message(row, transcription):
    morceaux = [MOTIFS.get(row['motif'], 'Message'), row['nom'] or 'nom non donné']
    if row['urgence']:
        morceaux.append('signalé urgent')
    if row['dossier_propose']:
        morceaux.append('dossier possible : ' + row['dossier_propose'])
    texte = ' — '.join(morceaux)
    if transcription:
        texte += ' — « ' + transcription[:240] + ('… »' if len(transcription) > 240 else ' »')
    return texte


def enregistrer_message(desk, ident, brut, transcription_simulee=None):
    """Audio du message (fichier 0600, empreinte), transcription locale (ou simulée pour le pont factice, marquée comme telle), résumé."""
    if not brut or len(brut) > MAX_AUDIO_MESSAGE:
        raise Stop('audio_trop_long' if brut else 'audio_invalide')
    if not brut.startswith(b'RIFF'):
        raise Stop('audio_invalide')
    duree = _duree_wav(brut)
    row = _appel(desk, ident)
    mid = 'ms-' + uuid.uuid4().hex[:20]
    nom = mid + '.wav'
    chemin = _dossier_audio(desk) / nom
    fd = os.open(str(chemin), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)
    with os.fdopen(fd, 'wb') as f:
        f.write(brut)
    if transcription_simulee is not None:
        texte, etat, source = str(transcription_simulee)[:20000], 'faite', 'simulation'
    else:
        texte, etat = transcrire(desk, brut)
        source = 'locale'
    desk.db.execute('INSERT INTO standard56120_messages(id,appel,cree,audio_fichier,audio_sha256,audio_taille,audio_duree,audio_present,'
                    'transcription,transcription_etat,transcription_source,resume) VALUES(?,?,?,?,?,?,?,1,?,?,?,?)',
                    (mid, ident, _iso(), nom, hashlib.sha256(brut).hexdigest(), len(brut), duree, texte, etat, source,
                     _resume_message(row, texte)))
    desk.db.commit()
    desk.audit('standard56120_message', {'appel': ident, 'message': mid, 'taille': len(brut), 'duree': duree, 'transcription': etat,
                                        'source': source})
    return mid


def retranscrire(desk, acteur, mid, role='administrateur'):
    m = _message(desk, mid)
    _appel_visible(desk, acteur, role, m['appel'])
    if not m['audio_present']:
        raise Stop('audio_absent')
    brut = audio_message(desk, mid)
    texte, etat = transcrire(desk, brut)
    if etat == 'indisponible':
        raise Stop('transcription_indisponible')
    row = _appel(desk, m['appel'])
    desk.db.execute("UPDATE standard56120_messages SET transcription=?, transcription_etat=?, transcription_source='locale', resume=? WHERE id=?",
                    (texte, etat, _resume_message(row, texte), mid))
    desk.db.commit()
    desk.audit('standard56120_retranscription', {'message': mid, 'par': str(acteur)[:120], 'etat': etat})
    return {'ok': True, 'transcription': texte, 'message': 'Message retranscrit sur ce serveur.'}


def _message(desk, mid):
    ensure_schema(desk)
    m = desk.db.execute('SELECT * FROM standard56120_messages WHERE id=?', (str(mid or ''),)).fetchone()
    if not m:
        raise Stop('message_introuvable')
    return m


def audio_message(desk, mid):
    m = _message(desk, mid)
    if not m['audio_present'] or not re.fullmatch(r'ms-[0-9a-f]{20}\.wav', m['audio_fichier'] or ''):
        raise Stop('audio_absent')
    chemin = _dossier_audio(desk) / m['audio_fichier']
    if not chemin.is_file() or chemin.is_symlink():
        raise Stop('audio_absent')
    return chemin.read_bytes()


def marquer_ecoute(desk, mid):
    desk.db.execute('UPDATE standard56120_messages SET ecoute=1 WHERE id=?', (str(mid),))
    desk.db.commit()


def conserver(desk, acteur, role, mid, garder=True):
    """« Garder avec le dossier » (décision de l'avocat) : l'audio n'est plus proposé à la suppression ; il suit le dossier."""
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    m = _message(desk, mid)
    _appel_visible(desk, acteur, role, m['appel'])
    desk.db.execute('UPDATE standard56120_messages SET conserver=?, conserver_par=? WHERE id=?', (int(bool(garder)), str(acteur)[:120], m['id']))
    desk.db.commit()
    desk.audit('standard56120_conserver', {'message': m['id'], 'garder': bool(garder), 'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Audio gardé avec le dossier : il n’est plus proposé à la suppression.' if garder
            else 'Audio de nouveau soumis à la durée de conservation réglée.'}


# ------------------------------------------------------------------------------------------------ conservation : proposition seulement
def echeances(desk, maintenant=None):
    """Audios arrivés à échéance (durée réglée dépassée, non gardés avec un dossier) : leur suppression est PROPOSÉE, jamais faite ici."""
    ensure_schema(desk)
    r = reglages(desk)
    limite = _iso((maintenant or _maintenant()) - timedelta(days=r['conservation_jours']))
    return [dict(x) for x in desk.db.execute('SELECT m.id, m.appel, m.cree, m.audio_taille, m.audio_duree, m.transcription_etat, a.nom, a.numero '
                                             'FROM standard56120_messages m JOIN standard56120_appels a ON a.id=m.appel '
                                             'WHERE m.audio_present=1 AND m.conserver=0 AND m.cree<? ORDER BY m.cree', (limite,))]


def supprimer_audios(desk, acteur, role, ids, confirme=False, maintenant=None):
    """Suppression de l'AUDIO des messages cochés par l'administrateur, après confirmation ; seulement ceux arrivés à échéance ; la
    transcription et la fiche restent. Rien n'appelle cette fonction sans le geste de l'administrateur."""
    if role != 'administrateur':
        raise Stop('reserve_administrateur')
    if confirme is not True:
        raise Stop('confirmation_requise')
    echus = {x['id'] for x in echeances(desk, maintenant)}
    ids = [str(i) for i in (ids or [])][:500]
    if not ids:
        raise Stop('audio_absent')
    for i in ids:
        if i not in echus:
            raise Stop('audio_non_echu')
    faits = 0
    for i in ids:
        m = _message(desk, i)
        chemin = _dossier_audio(desk) / m['audio_fichier']
        try:
            if chemin.is_file() and not chemin.is_symlink():
                chemin.unlink()
        except OSError:
            continue
        desk.db.execute('UPDATE standard56120_messages SET audio_present=0, audio_supprime_le=?, audio_supprime_par=? WHERE id=?',
                        (_iso(), str(acteur)[:120], i))
        faits += 1
    desk.db.commit()
    desk.audit('standard56120_audio_supprime', {'messages': ids, 'nombre': faits, 'par': str(acteur)[:120]})
    return {'ok': True, 'supprimes': faits, 'message': '%d audio(s) supprimé(s) ; les transcriptions et les fiches sont gardées.' % faits}


# ------------------------------------------------------------------------------------------------ fiche de l'appel
def _finaliser(desk, ident, etat='a_rappeler'):
    row = _appel(desk, ident)
    if row['fin']:
        return row
    debut = datetime.fromisoformat(row['debut'])
    fin = _maintenant()
    nom = row['nom'] or ''
    resume = ' — '.join(x for x in (MOTIFS.get(row['motif'], 'Appel'), nom or 'nom non donné', 'signalé urgent' if row['urgence'] else '',
                                    ('dossier évoqué : ' + row['dossier_evoque'][:80]) if row['dossier_evoque'] else '') if x)
    if row['sens'] == 'sortant':
        resume = row['resume'] or resume
    champs = {'fin': _iso(fin), 'duree': max(0, int((fin - debut).total_seconds())), 'etat': etat, 'resume': resume[:600]}
    if not row['simulation'] and not row['tache'] and row['sens'] == 'entrant':
        tid = uuid.uuid4().hex[:32]
        titre = ('Appel urgent — ' if row['urgence'] else 'Appel — ') + MOTIFS.get(row['motif'], 'message') + ' — ' + (nom[:60] or masquer(row['numero']))
        desk.db.execute('INSERT INTO tasks(id,matter,title,due,status,created) VALUES (?,?,?,?,?,?)',
                        (tid, row['dossier'] or '', titre, desk.now()[:10], 'open', desk.now()))
        champs['tache'] = tid
    _maj(desk, ident, **champs)
    try:
        from .live430 import emit
        emit(desk, 'produced', ('Appel simulé' if row['simulation'] else 'Appel reçu par le standard') + ' : fiche dans Accueil administratif.',
             dedupe='standard56120-fin-' + ident)
        desk.db.commit()
    except Exception:   # noqa: BLE001
        pass
    return _appel(desk, ident)


def marquer_traite(desk, acteur, role, ident, traite=True):
    row = _appel_visible(desk, acteur, role, ident)
    _maj(desk, row['id'], etat='traite' if traite else 'a_rappeler', traite_par=str(acteur)[:120] if traite else '', traite_le=_iso() if traite else '')
    if row['tache'] and traite:
        desk.db.execute("UPDATE tasks SET status='done' WHERE id=? AND status='open'", (row['tache'],))
        desk.db.commit()
    desk.audit('standard56120_traite', {'appel': row['id'], 'traite': bool(traite), 'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Appel marqué traité.' if traite else 'Appel remis « à rappeler ».'}


def rattacher(desk, acteur, role, ident, dossier):
    """« Rattacher au dossier » : seul geste qui rattache un appel (et sa tâche) à un dossier ; dossier visible de la personne."""
    from .common import load_matters
    from .membres5650 import hidden_for
    row = _appel_visible(desk, acteur, role, ident)
    dossier = str(dossier or '').strip()
    ids = {str(m['id']) for m in load_matters(desk.c, unfiltered=True)}
    if dossier not in ids or dossier in hidden_for(desk.c['state_dir'], acteur, role):
        raise Stop('dossier_introuvable')
    _maj(desk, row['id'], dossier=dossier, rattache_par=str(acteur)[:120])
    if row['tache']:
        desk.db.execute('UPDATE tasks SET matter=? WHERE id=?', (dossier, row['tache']))
        desk.db.commit()
    desk.audit('standard56120_rattache', {'appel': row['id'], 'dossier': dossier, 'par': str(acteur)[:120]})
    return {'ok': True, 'dossier': dossier, 'message': 'Appel rattaché au dossier %s.' % dossier}


def creer_tache(desk, acteur, role, ident):
    row = _appel_visible(desk, acteur, role, ident)
    if row['tache'] and desk.db.execute("SELECT 1 FROM tasks WHERE id=? AND status='open'", (row['tache'],)).fetchone():
        raise Stop('tache_deja_creee')
    tid = uuid.uuid4().hex[:32]
    titre = 'Rappeler — ' + (row['nom'][:60] or masquer(row['numero_rappel'] or row['numero'])) + ' (' + MOTIFS.get(row['motif'], 'appel').lower() + ')'
    desk.db.execute('INSERT INTO tasks(id,matter,title,due,status,created) VALUES (?,?,?,?,?,?)', (tid, row['dossier'] or '', titre, desk.now()[:10], 'open', desk.now()))
    desk.db.commit()
    _maj(desk, row['id'], tache=tid)
    desk.audit('standard56120_tache', {'appel': row['id'], 'tache': tid, 'par': str(acteur)[:120]})
    return {'ok': True, 'tache': tid, 'message': 'Tâche créée dans À traiter.'}


# ================================================================================================ conversation (déterministe)
def _infos_publiques(r, demandes):
    textes = {'adresse': ('Adresse du cabinet : ', r['informations'].get('adresse')),
              'horaires': ('Horaires du cabinet : ', r['informations'].get('horaires')),
              'acces': ('Accès : ', r['informations'].get('acces')),
              'pieces': ('Pour un premier rendez-vous, pensez à apporter : ', r['informations'].get('pieces'))}
    out = []
    for d in demandes:
        prefixe, valeur = textes[d]
        out.append(prefixe + valeur.rstrip('.') + '.' if valeur else INFO_ABSENTE)
    return out


def _accueil(desk, ident, numero, simulation, maintenant=None, ignorer_horaires=False):
    r = reglages(desk)
    row = _appel(desk, ident)
    conv, actions, ctx = _conv(row), [], _ctx(row)
    pause = ia_en_pause(desk)
    if pause or not (ignorer_horaires or ouvert(desk, maintenant, r)):
        _a_dire(conv, actions, r['message_accueil'] or MESSAGE_ACCUEIL_DEFAUT, interruptible=False)
        ctx['raison_message'] = 'ia_en_pause' if pause else 'hors_horaires'
        _enregistrer(desk, conv, actions, r, ctx)
        _maj(desk, ident, mode='message', conversation=conv, contexte=ctx, annonce_ia=0, motif='message')
        return actions
    _a_dire(conv, actions, ANNONCE_IA.format(cabinet=nom_cabinet(desk, r)), interruptible=False)
    _a_dire(conv, actions, QUESTION_MOTIF)
    _ecouter(actions, 'motif')
    ctx.update({'etape': 'motif', 'vides': 0, 'tours': 0, 'index_creneau': 0})
    _maj(desk, ident, mode='conversation', conversation=conv, contexte=ctx, annonce_ia=1)
    return actions


def _proposer_creneau(desk, ident, ctx, conv, actions, maintenant=None):
    if 'creneaux' not in ctx:
        try:
            ctx['creneaux'] = _calculer_creneaux(desk, maintenant)[:3]
        except Exception:   # noqa: BLE001 — agenda illisible : aucun créneau proposé
            ctx['creneaux'] = []
    i = int(ctx.get('index_creneau') or 0)
    if i < len(ctx['creneaux']):
        _a_dire(conv, actions, PROPOSITION_CRENEAU.format(libelle=ctx['creneaux'][i]['libelle']))
        _ecouter(actions, 'creneau')
        ctx['etape'] = 'creneau'
        return
    _a_dire(conv, actions, SANS_CRENEAU)
    _vers_message(ctx, conv, actions)


def _vers_message(ctx, conv, actions):
    _a_dire(conv, actions, QUESTION_MESSAGE)
    _ecouter(actions, 'proposer_message')
    ctx['etape'] = 'proposer_message'


def _fin(desk, ident, conv, actions, texte, ctx, etat='a_rappeler'):
    _a_dire(conv, actions, texte, interruptible=False)
    _raccrocher(actions)
    ctx['etape'] = 'termine'
    _maj(desk, ident, conversation=conv, contexte=ctx)
    _finaliser(desk, ident, etat)


def _tour(desk, ident, texte, chiffres, source, maintenant=None):
    """Un tour de parole (texte transcrit localement, ou simulé par le pont factice) ou une touche ; rend les consignes suivantes."""
    r = reglages(desk)
    row = _appel(desk, ident)
    if row['fin']:
        raise Stop('appel_termine')
    conv, actions, ctx = _conv(row), [], _ctx(row)
    etape = ctx.get('etape') or 'motif'
    ctx['tours'] = int(ctx.get('tours') or 0) + 1
    if texte:
        _noter(conv, 'appelant', texte + (' (transcription simulée)' if source == 'simulation' else ''))
    elif chiffres:
        _noter(conv, 'appelant', 'Touche ' + chiffres)
    if row['sens'] == 'sortant':
        return _tour_sortant(desk, ident, row, texte, chiffres, ctx, conv, actions, r)
    if ctx['tours'] > MAX_TOURS:
        _a_dire(conv, actions, REPLI_MESSAGE)
        _enregistrer(desk, conv, actions, r, ctx)
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    if etape == 'enregistrement':
        if chiffres == '1':
            _fin(desk, ident, conv, actions, RAPPEL_SANS_MESSAGE, ctx)
            return actions
        _enregistrer(desk, conv, actions, r, ctx)
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    if chiffres == '0' and etape != 'clavier':
        _a_dire(conv, actions, MENU_CLAVIER)
        _ecouter(actions, 'clavier', touches=True)
        ctx['etape'] = 'clavier'
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    if etape == 'clavier':
        if chiffres == '1':
            if not row['motif']:
                _maj(desk, ident, motif='rappel')
            _fin(desk, ident, conv, actions, MERCI_RAPPEL, ctx)
        elif chiffres == '2':
            _enregistrer(desk, conv, actions, r, ctx)
            _maj(desk, ident, conversation=conv, contexte=ctx)
        else:
            _fin(desk, ident, conv, actions, MERCI_RAPPEL, ctx)
        return actions
    if texte and arret_demande(texte) and etape not in ('creneau', 'proposer_message', 'numero'):
        _fin(desk, ident, conv, actions, FIN_STOP, ctx)
        return actions
    if etape == 'motif' and texte:   # motif connu avant une éventuelle alerte (le message à l'avocat le cite)
        _maj(desk, ident, motif=classer(texte))
        ctx['motif_texte'] = texte[:300]
    _verifier_urgence(desk, ident, ctx, texte, conv, actions, r)
    if texte and question_juridique(texte):
        _a_dire(conv, actions, PAS_DE_CONSEIL)
    elif texte and demande_secret(texte):
        _a_dire(conv, actions, SECRET)
    if not texte and not chiffres:
        ctx['vides'] = int(ctx.get('vides') or 0) + 1
        if ctx['vides'] >= 2:
            _a_dire(conv, actions, REPLI_MESSAGE)
            _enregistrer(desk, conv, actions, r, ctx)
        else:
            _a_dire(conv, actions, PAS_COMPRIS)
            _ecouter(actions, etape)
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    row = _appel(desk, ident)
    if etape == 'motif':
        motif = classer(texte)
        champs = {'motif': motif}
        demandes = informations_demandees(texte)
        if demandes:
            for phrase in _infos_publiques(r, demandes):
                _a_dire(conv, actions, phrase)
        ctx['motif_texte'] = texte[:300]
        _a_dire(conv, actions, QUESTION_NOM)
        _ecouter(actions, 'nom')
        ctx['etape'] = 'nom'
        _maj(desk, ident, conversation=conv, contexte=ctx, **champs)
        return actions
    if etape == 'nom':
        nom = extraire_nom(texte)
        if row['numero']:
            _a_dire(conv, actions, QUESTION_NUMERO.format(fin=re.sub(r'\D', '', row['numero'])[-2:]))
        else:
            _a_dire(conv, actions, QUESTION_NUMERO_SANS)
        _ecouter(actions, 'numero')
        ctx['etape'] = 'numero'
        _maj(desk, ident, nom=nom, conversation=conv, contexte=ctx)
        return actions
    if etape == 'numero':
        propre = numero_valide(texte or chiffres)
        if propre and len(re.sub(r'\D', '', propre)) >= 9:
            rappel = propre
        elif oui(texte) and row['numero']:
            rappel = row['numero']
        elif not ctx.get('numero_redemande'):
            ctx['numero_redemande'] = True
            _a_dire(conv, actions, QUESTION_NUMERO_SANS)
            _ecouter(actions, 'numero')
            _maj(desk, ident, conversation=conv, contexte=ctx)
            return actions
        else:
            rappel = row['numero']
        _a_dire(conv, actions, QUESTION_DOSSIER)
        _ecouter(actions, 'dossier')
        ctx['etape'] = 'dossier'
        _maj(desk, ident, numero_rappel=rappel, conversation=conv, contexte=ctx)
        return actions
    if etape == 'dossier':
        evoque = '' if (non(texte) and len(_plier(texte).split()) <= 3) else texte[:300]
        propose, raison = dossier_probable(desk, [evoque, ctx.get('motif_texte', ''), row['nom']], row['numero_rappel'] or row['numero'])
        _maj(desk, ident, dossier_evoque=evoque, dossier_propose=propose, dossier_propose_raison=raison)
        if row['motif'] == 'rendez_vous':
            _proposer_creneau(desk, ident, ctx, conv, actions, maintenant)
        else:
            _vers_message(ctx, conv, actions)
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    if etape == 'creneau':
        i = int(ctx.get('index_creneau') or 0)
        creneaux = ctx.get('creneaux') or []
        if oui(texte) and i < len(creneaux):
            try:
                ctx['creneau_reserve'] = reserver_creneau(desk, ident, creneaux[i])
                _a_dire(conv, actions, CRENEAU_NOTE)
                _vers_message(ctx, conv, actions)
            except Stop:
                ctx['index_creneau'] = i + 1
                _proposer_creneau(desk, ident, ctx, conv, actions, maintenant)
        else:
            ctx['index_creneau'] = i + 1
            _proposer_creneau(desk, ident, ctx, conv, actions, maintenant)
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    if etape == 'proposer_message':
        if oui(texte):
            _enregistrer(desk, conv, actions, r, ctx)
            _maj(desk, ident, conversation=conv, contexte=ctx)
        else:
            _fin(desk, ident, conv, actions, MERCI_RAPPEL, ctx)
        return actions
    _fin(desk, ident, conv, actions, MERCI_RAPPEL, ctx)
    return actions


def _message_recu(desk, ident, brut, transcription_simulee=None):
    row = _appel(desk, ident)
    if row['fin']:
        raise Stop('appel_termine')
    mid = enregistrer_message(desk, ident, brut, transcription_simulee)
    conv, actions, ctx = _conv(row), [], _ctx(row)
    _noter(conv, 'appelant', '[Message enregistré]')
    texte = _message(desk, mid)['transcription']
    if texte:   # urgence dite dans le message : l'avocat est prévenu tout de suite (une fois par appel)
        _verifier_urgence(desk, ident, ctx, texte, conv, actions, reglages(desk))
    _fin(desk, ident, conv, actions, MERCI_MESSAGE, ctx)
    return actions


# ------------------------------------------------------------------------------------------------ appel sortant (programmé)
def _objet_libelle(p):
    libelle = dict(OBJETS).get(p['objet'], p['objet'])
    return (p['precision'] or libelle) if p['objet'] == 'autre' else libelle


def _sortant_debut(desk, ident, p):
    r = reglages(desk)
    row = _appel(desk, ident)
    conv, actions, ctx = _conv(row), [], _ctx(row)
    _a_dire(conv, actions, ANNONCE_SORTANT.format(cabinet=nom_cabinet(desk, r), objet=_objet_libelle(p).rstrip('.').lower()), interruptible=False)
    _a_dire(conv, actions, p['texte'])
    _a_dire(conv, actions, SORTANT_QUESTION)
    _ecouter(actions, 'reponse')
    ctx.update({'etape': 'reponse', 'tours': 0})
    _maj(desk, ident, conversation=conv, contexte=ctx, annonce_ia=1, motif='message', nom=p['nom'])
    return actions


def _tour_sortant(desk, ident, row, texte, chiffres, ctx, conv, actions, r):
    etape = ctx.get('etape')
    if texte and arret_demande(texte):
        ctx['opposition'] = True
        _a_dire(conv, actions, SORTANT_OPPOSITION, interruptible=False)
        _raccrocher(actions)
        ctx['etape'] = 'termine'
        _maj(desk, ident, conversation=conv, contexte=ctx, resume='Appel arrêté à la demande de l’appelé (opposition notée).')
        _finaliser(desk, ident, 'a_rappeler')
        _compte_rendu(desk, ident)
        return actions
    if etape == 'reponse':
        ctx['reponse'] = (texte or ('touche ' + chiffres if chiffres else ''))[:1000]
        _a_dire(conv, actions, SORTANT_RAPPEL)
        _ecouter(actions, 'rappel_souhaite')
        ctx['etape'] = 'rappel_souhaite'
        _maj(desk, ident, conversation=conv, contexte=ctx)
        return actions
    ctx['rappel_souhaite'] = bool(oui(texte))
    _a_dire(conv, actions, SORTANT_FIN, interruptible=False)
    _raccrocher(actions)
    ctx['etape'] = 'termine'
    reponse = ctx.get('reponse') or 'aucune réponse'
    _maj(desk, ident, conversation=conv, contexte=ctx,
         resume=('Réponse de l’appelé : « %s »%s' % (reponse[:300], ' — souhaite être rappelé par l’avocat' if ctx['rappel_souhaite'] else ''))[:600])
    _finaliser(desk, ident, 'a_rappeler' if ctx['rappel_souhaite'] else 'traite')
    _compte_rendu(desk, ident)
    return actions


def _compte_rendu(desk, ident):
    row = _appel(desk, ident)
    if not row['programme']:
        return
    lignes = ['Compte rendu de l’appel confié à l’assistante virtuelle (%s).' % ('simulé' if row['simulation'] else 'réel'),
              'Annonce de l’assistante automatique faite au début de l’appel.']
    for t in _conv(row):
        lignes.append(('Assistante : ' if t['qui'] == 'ia' else 'Appelé : ') + t['texte'])
    lignes.append('Résumé : ' + (row['resume'] or ''))
    texte = '\n'.join(lignes)[:6000]
    desk.db.execute("UPDATE standard56120_programmes SET compte_rendu=?, appel=?, etat='termine', maj=? WHERE id=?",
                    (texte, ident, _iso(), row['programme']))
    desk.db.commit()


# ================================================================================================ événements (contrat du standard)
def traiter_evenement(desk, data, simulation=False, maintenant=None):
    """Un événement du pont (réel ou factice) déjà authentifié : rend ``{'version', 'appel', 'actions', 'enregistrement_conversation': False}``."""
    ensure_schema(desk)
    if not isinstance(data, dict):
        raise Stop('evenement_invalide')
    if data.get('version') != VERSION_CONTRAT:
        raise Stop('version_contrat')
    genre = data.get('type')
    reference = str(data.get('appel') or '')[:200]
    if not re.fullmatch(r'[A-Za-z0-9._:+/=-]{8,200}', reference):
        raise Stop('reference_invalide')
    if genre == 'appel':
        numero = numero_valide(data.get('de')) if data.get('de') else ''
        if data.get('de') and not numero:
            raise Stop('numero_invalide')
        ident, deja = _nouvel_appel(desk, 'entrant', 'conversation', reference, numero, simulation)
        if deja:
            raise Stop('appel_termine')
        actions = _accueil(desk, ident, numero, simulation, maintenant, ignorer_horaires=bool(simulation and data.get('ignorer_horaires') is True))
    elif genre == 'appel_sortant':
        p = _programme(desk, data.get('programme'))
        verifier_lancement(desk, p, maintenant, horaires=not simulation)   # simulation : personne n'est appelé, la plage n'est pas attendue
        ident, deja = _nouvel_appel(desk, 'sortant', 'programme', reference, p['numero'], simulation, programme=p['id'])
        if deja:
            raise Stop('appel_termine')
        desk.db.execute("UPDATE standard56120_programmes SET essais=essais+1, etat='en_cours', maj=? WHERE id=?", (_iso(), p['id']))
        desk.db.commit()
        actions = _sortant_debut(desk, ident, p)
    else:
        row = desk.db.execute('SELECT id FROM standard56120_appels WHERE reference=?', (reference,)).fetchone()
        if not row:
            raise Stop('appel_introuvable')
        ident = row['id']
        if genre == 'tour':
            texte, source = '', 'locale'
            if 'texte_simule' in data:
                if not simulation:
                    raise Stop('evenement_invalide')      # un texte déjà transcrit n'est admis que du pont factice local
                texte, source = str(data.get('texte_simule') or '').strip()[:500], 'simulation'
            elif data.get('audio'):
                brut = _decoder(data['audio'], MAX_AUDIO_TOUR)
                texte = transcrire(desk, brut)[0][:500]   # l'audio d'un tour est transcrit puis oublié : jamais conservé
                del brut
            chiffres = str(data.get('chiffres') or '')[:1]
            if chiffres and not re.fullmatch(r'[0-9*#]', chiffres):
                raise Stop('evenement_invalide')
            actions = _tour(desk, ident, texte, chiffres, source, maintenant)
        elif genre == 'message':
            brut = _decoder(data.get('audio'), MAX_AUDIO_MESSAGE)
            simulee = str(data.get('transcription_simulee') or '') if simulation and 'transcription_simulee' in data else None
            actions = _message_recu(desk, ident, brut, simulee)
        elif genre == 'fin':
            r = _appel(desk, ident)
            if not r['fin']:
                if r['sens'] == 'sortant':
                    _compte_rendu(desk, _finaliser(desk, ident)['id'])
                else:
                    _finaliser(desk, ident)
            actions = []
        else:
            raise Stop('evenement_inconnu')
    return {'version': VERSION_CONTRAT, 'appel': reference, 'fiche': ident, 'actions': actions, 'enregistrement_conversation': False}


def _decoder(valeur, limite):
    try:
        brut = base64.b64decode(str(valeur or ''), validate=True)
    except (binascii.Error, ValueError):
        raise Stop('audio_invalide') from None
    if not brut or not brut.startswith(b'RIFF'):
        raise Stop('audio_invalide')
    if len(brut) > limite:
        raise Stop('audio_trop_long')
    return brut


def _traiter_requete(desk, env, jeton, simulation=False, maintenant=None):
    """Requête signée (pont réel ou factice) : origine locale, signature et horodatage (``fonoster56119._verifier``), JSON, événement."""
    from . import fonoster56119 as F
    if env.get('REQUEST_METHOD') != 'POST':
        raise Stop('methode_refusee')
    try:
        longueur = int(env.get('CONTENT_LENGTH') or '0')
    except ValueError:
        raise Stop('evenement_invalide') from None
    if not 1 <= longueur <= MAX_CORPS:
        raise Stop('requete_trop_longue')
    raw = env['wsgi.input'].read(longueur)
    if len(raw) != longueur:
        raise Stop('evenement_invalide')
    if not F._locale(env):
        raise Stop('origine_fonoster_refusee')
    horodatage = str(env.get('HTTP_X_AXIORHUB_HORODATAGE') or '')
    if not re.fullmatch(r'[0-9]{9,11}', horodatage) or abs(time.time() - int(horodatage)) > F.FENETRE:
        raise Stop('horodatage_fonoster_refuse')
    if not jeton or not hmac.compare_digest(str(env.get('HTTP_X_AXIORHUB_SIGNATURE') or ''), F.signer(jeton, horodatage, raw)):
        raise Stop('signature_fonoster_refusee')
    if F._vu(str(env.get('HTTP_X_AXIORHUB_SIGNATURE')), time.time()):
        raise Stop('evenement_fonoster_rejoue')
    if str(env.get('CONTENT_TYPE') or '').split(';')[0].strip() != 'application/json':
        raise Stop('format_invalide')
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Stop('evenement_invalide') from None
    return traiter_evenement(desk, data, simulation=simulation, maintenant=maintenant)


def webhook(desk, env):
    """Route publique ``POST /reception56120/standard`` (raccord ``web.py`` à faire à la qualification) : tant que la conversation réelle
    n'est pas qualifiée, tout événement réel est refusé (503, message lisible) ; ensuite : moteur Fonoster, accueil activé, jeton du coffre."""
    from . import fonoster56119 as F
    try:
        if not qualifie():
            raise Stop('conversation_non_qualifiee')
        cfg = desk.c.get('reception') or {}
        if not cfg.get('telephone_enabled') or not cfg.get('administrative_scope_approved'):
            raise Stop('accueil_non_active')
        if F.moteur(cfg) != 'fonoster':
            raise Stop('accueil_moteur_autre')
        jeton = F._secret(cfg, 'fonoster_jeton_file')
        if not jeton:
            raise Stop('jeton_fonoster_absent')
        out = _traiter_requete(desk, env, jeton)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = ('403 Forbidden' if code in F.REFUS_ACCES else '503 Service Unavailable' if code in ('conversation_non_qualifiee', 'accueil_non_active', 'accueil_moteur_autre')
                  else '400 Bad Request')
        return F._reponse('', {'error': code, 'message': message(code)}, statut)
    return F._reponse(jeton, out)


class PontFactice:
    """Pont factice LOCAL : construit des événements signés comme le pont du serveur et les remet en mémoire à ``_traiter_requete``
    (origine 127.0.0.1) ; aucun réseau, aucun appel téléphonique. Jeton : celui du coffre s'il existe, sinon un jeton d'essai éphémère."""

    def __init__(self, desk, simulation=True, maintenant=None):
        from . import fonoster56119 as F
        self.desk, self.simulation, self.maintenant = desk, simulation, maintenant
        self.jeton = F._secret(desk.c.get('reception') or {}, 'fonoster_jeton_file') or secrets.token_hex(32)
        self.reference = 'factice-' + secrets.token_hex(8)

    def envoyer(self, data, jeton=None):
        from . import fonoster56119 as F
        env = F._requete_interne(jeton or self.jeton, {'version': VERSION_CONTRAT, 'appel': self.reference, 'n': secrets.token_hex(6), **data})
        return _traiter_requete(self.desk, env, self.jeton, simulation=self.simulation, maintenant=self.maintenant)

    def appel_entrant(self, de=None, ignorer_horaires=False):
        data = {'type': 'appel', 'de': de if de is not None else numero_fictif(42)}
        if ignorer_horaires:
            data['ignorer_horaires'] = True
        return self.envoyer(data)

    def dire(self, texte):
        return self.envoyer({'type': 'tour', 'texte_simule': texte} if self.simulation else
                            {'type': 'tour', 'audio': base64.b64encode(wav_fictif(0.5)).decode('ascii')})

    def touche(self, chiffre):
        return self.envoyer({'type': 'tour', 'chiffres': chiffre})

    def laisser_message(self, transcription=None, secondes=1.0):
        data = {'type': 'message', 'audio': base64.b64encode(wav_fictif(secondes)).decode('ascii')}
        if transcription is not None and self.simulation:
            data['transcription_simulee'] = transcription
        return self.envoyer(data)

    def raccrocher(self):
        return self.envoyer({'type': 'fin'})


# ================================================================================================ appels programmés
def _empreinte(numero, objet, precision, texte, debut, fin):
    return hashlib.sha256('|'.join((numero, objet, precision, texte, debut, fin)).encode('utf-8')).hexdigest()


def _programme(desk, pid):
    ensure_schema(desk)
    p = desk.db.execute('SELECT * FROM standard56120_programmes WHERE id=?', (str(pid or ''),)).fetchone()
    if not p:
        raise Stop('programme_introuvable')
    return p


def _plage(desk, data, r):
    tz = _zone(desk)
    try:
        jour = datetime.strptime(str(data.get('date') or ''), '%Y-%m-%d').date()
        a, b = _heure(data.get('debut')), _heure(data.get('fin'))
    except (ValueError, Stop):
        raise Stop('plage_invalide') from None
    s = r['appels_sortants']
    if a >= b or a < s['debut'] or b > s['fin'] or jour.weekday() not in s['jours']:
        raise Stop('plage_invalide')
    debut = datetime.combine(jour, datetime.strptime(a, '%H:%M').time(), tz)
    fin = datetime.combine(jour, datetime.strptime(b, '%H:%M').time(), tz)
    return _iso(debut), _iso(fin)


def creer_programme(desk, acteur, role, data, maintenant=None):
    """Appel confié à l'IA : numéro connu du cabinet (aucun démarchage), objet et texte précis, plage dans les heures d'appel ; « à valider »."""
    if role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    r = reglages(desk)
    numero, nom, contact = '', str(data.get('nom') or '').strip()[:120], ''
    if data.get('contact'):
        row = desk.db.execute("SELECT id, name, first_name, phone FROM contacts5636 WHERE id=? AND archived=0", (str(data['contact']),)).fetchone() \
            if desk.db.execute("SELECT name FROM sqlite_master WHERE name='contacts5636'").fetchone() else None
        if not row or not numero_valide(row['phone']):
            raise Stop('demarchage_interdit')
        numero, contact = numero_valide(row['phone']), row['id']
        nom = nom or (str(row['first_name'] or '') + ' ' + str(row['name'] or '')).strip()
    else:
        numero = numero_valide(data.get('numero'))
        if not numero:
            raise Stop('numero_invalide')
        connu = numero_connu(desk, numero)
        if not connu:
            raise Stop('demarchage_interdit')
        contact = connu[0] + ':' + connu[1]
        nom = nom or connu[2]
    objet = str(data.get('objet') or '')
    if objet not in dict(OBJETS):
        raise Stop('objet_requis')
    precision = _texte(data.get('precision'), 200)
    if objet == 'autre' and len(precision) < 5:
        raise Stop('objet_requis')
    texte = str(data.get('texte') or '').strip()
    if len(texte) < 10 or len(texte) > 600:
        raise Stop('texte_requis')
    try:
        essais = int(data.get('essais') or 1)
    except (TypeError, ValueError):
        raise Stop('essais_invalides') from None
    if not 1 <= essais <= 3:
        raise Stop('essais_invalides')
    debut, fin = _plage(desk, data, r)
    jour = _iso(maintenant)[:10]
    if desk.db.execute('SELECT COUNT(*) FROM standard56120_programmes WHERE substr(cree,1,10)=?', (jour,)).fetchone()[0] >= MAX_PROGRAMMES_JOUR:
        raise Stop('trop_appels_programmes')
    dossier = str(data.get('dossier') or '').strip()[:80]
    pid = 'pg-' + uuid.uuid4().hex[:20]
    stamp = _iso()
    desk.db.execute('INSERT INTO standard56120_programmes(id,numero,nom,contact,dossier,objet,precision,texte,plage_debut,plage_fin,essais_max,etat,'
                    'empreinte,cree_par,cree,maj) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (pid, numero, nom, contact, dossier, objet, precision, texte, debut, fin, essais, 'a_valider',
                     _empreinte(numero, objet, precision, texte, debut, fin), str(acteur)[:120], stamp, stamp))
    desk.db.commit()
    desk.audit('standard56120_programme', {'programme': pid, 'etat': 'a_valider', 'vers': masquer(numero), 'objet': objet, 'par': str(acteur)[:120]})
    return {'ok': True, 'programme': pid, 'message': 'Appel programmé enregistré : il attend la validation de l’avocat.'}


def valider_programme(desk, acteur, role, pid, decision='valider'):
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    p = _programme(desk, pid)
    if p['etat'] not in ('a_valider',):
        raise Stop('programme_deja_decide')
    if decision == 'valider':
        desk.db.execute("UPDATE standard56120_programmes SET etat='valide', valide_par=?, valide_le=?, valide_empreinte=?, maj=? WHERE id=?",
                        (str(acteur)[:120], _iso(), p['empreinte'], _iso(), p['id']))
        texte = 'Appel validé : objet et texte figés ; il partira dans la plage prévue.'
        etat = 'valide'
    else:
        desk.db.execute("UPDATE standard56120_programmes SET etat='refuse', valide_par=?, valide_le=?, maj=? WHERE id=?",
                        (str(acteur)[:120], _iso(), _iso(), p['id']))
        texte = 'Appel refusé : il ne partira pas.'
        etat = 'refuse'
    desk.db.commit()
    desk.audit('standard56120_programme', {'programme': p['id'], 'etat': etat, 'par': str(acteur)[:120]})
    return {'ok': True, 'etat': etat, 'message': texte}


def annuler_programme(desk, acteur, role, pid):
    p = _programme(desk, pid)
    if p['etat'] in ('termine', 'annule', 'refuse'):
        raise Stop('programme_deja_decide')
    desk.db.execute("UPDATE standard56120_programmes SET etat='annule', maj=? WHERE id=?", (_iso(), p['id']))
    desk.db.commit()
    desk.audit('standard56120_programme', {'programme': p['id'], 'etat': 'annule', 'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Appel programmé annulé.'}


def verifier_lancement(desk, p, maintenant=None, horaires=True):
    """Garde-fous relus au départ de l'appel : validation de l'avocat (empreinte inchangée), numéro connu, heures d'appel, essais."""
    if p['etat'] not in ('valide', 'en_cours') or not p['valide_empreinte']:
        raise Stop('appel_non_valide')
    if p['valide_empreinte'] != p['empreinte'] or _empreinte(p['numero'], p['objet'], p['precision'], p['texte'], p['plage_debut'], p['plage_fin']) != p['empreinte']:
        raise Stop('validation_perimee')
    if not numero_connu(desk, p['numero']):
        raise Stop('demarchage_interdit')
    now = maintenant or _maintenant()
    if horaires and (not dans_plage_appels(desk, now) or not (p['plage_debut'] <= _iso(now) <= p['plage_fin'])):
        raise Stop('hors_plage_appels')
    if int(p['essais']) >= int(p['essais_max']):
        raise Stop('essais_epuises')


def lancer_programme(desk, acteur, role, pid, simulation=True, reponses=(), maintenant=None):
    """Lancement : la conversation réelle n'est pas qualifiée (« Bientôt disponible ») ; la simulation passe par le pont factice local avec
    les réponses fictives données, et produit la fiche de compte rendu."""
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    p = _programme(desk, pid)
    if not simulation and not qualifie():
        raise Stop('conversation_non_qualifiee')
    verifier_lancement(desk, p, maintenant, horaires=not simulation)
    if not simulation:
        raise Stop('conversation_non_qualifiee')          # le départ réel sera confié au pont qualifié (aucun appel d'ici)
    pont = PontFactice(desk, simulation=True, maintenant=maintenant)
    sortie = [pont.envoyer({'type': 'appel_sortant', 'programme': p['id'], 'vers': p['numero']})]
    for rep in list(reponses or [])[:4]:
        if sortie[-1]['actions'] and sortie[-1]['actions'][-1]['action'] == 'raccrocher':
            break
        sortie.append(pont.dire(str(rep)[:500]))
    if not sortie[-1]['actions'] or sortie[-1]['actions'][-1]['action'] != 'raccrocher':
        sortie.append(pont.raccrocher())
    desk.audit('standard56120_programme', {'programme': p['id'], 'etat': 'lance', 'simulation': True, 'par': str(acteur)[:120]})
    q = _programme(desk, pid)
    return {'ok': True, 'appel': sortie[0]['fiche'], 'compte_rendu': q['compte_rendu'], 'message': 'Appel simulé terminé : compte rendu enregistré.'}


# ================================================================================================ simulateur de l'écran (pont factice)
_SIMULATIONS = {}


def simulation_demarrer(desk, acteur, role, maintenant=None, ignorer_horaires=True):
    """Appel entrant SIMULÉ par le pont factice (numéro fictif construit ici) ; « pendant les heures d'ouverture » par défaut, pour essayer la
    conversation à toute heure ; la pause de l'IA s'applique toujours."""
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    pont = PontFactice(desk, simulation=True, maintenant=maintenant)
    out = pont.appel_entrant(numero_fictif(secrets.randbelow(90) + 10), ignorer_horaires=ignorer_horaires)
    if len(_SIMULATIONS) >= 64:
        _SIMULATIONS.clear()
    _SIMULATIONS[out['fiche']] = pont
    return {'ok': True, 'fiche': out['fiche'], 'actions': out['actions'], 'termine': _termine(out)}


def _pont(fiche):
    pont = _SIMULATIONS.get(str(fiche or ''))
    if pont is None:
        raise Stop('appel_introuvable')
    return pont


def _termine(out):
    return bool(out['actions']) and out['actions'][-1]['action'] == 'raccrocher' or not out['actions']


def simulation_tour(desk, acteur, role, data):
    if role not in ROLES_DECISION:
        raise Stop('role_insuffisant')
    pont = _pont(data.get('fiche'))
    pont.desk = desk
    if data.get('chiffres'):
        out = pont.touche(str(data['chiffres'])[:1])
    elif data.get('message') is not None:
        out = pont.laisser_message(str(data.get('message') or '')[:2000])
    elif data.get('raccrocher'):
        out = pont.raccrocher()
    else:
        out = pont.dire(str(data.get('texte') or '')[:500])
    if _termine(out):
        _SIMULATIONS.pop(out['fiche'], None)
    return {'ok': True, 'fiche': out['fiche'], 'actions': out['actions'], 'termine': _termine(out)}


# ================================================================================================ lecture pour l'écran
def _visibles(desk, acteur, role):
    from .membres5650 import hidden_for
    return hidden_for(desk.c['state_dir'], acteur, role)


def appels(desk, acteur, role, limite=100):
    ensure_schema(desk)
    caches = _visibles(desk, acteur, role)
    out = []
    for r in desk.db.execute('SELECT * FROM standard56120_appels ORDER BY debut DESC LIMIT ?', (limite,)):
        if r['dossier'] and r['dossier'] in caches:
            continue
        d = dict(r)
        d['numero_masque'] = masquer(r['numero'])
        d['urgence_motifs'] = json.loads(r['urgence_motifs'] or '[]')
        d['conversation'] = _conv(r)
        d['creneaux'] = [dict(c) for c in desk.db.execute('SELECT * FROM standard56120_creneaux WHERE appel=? ORDER BY cree', (r['id'],))]
        d['notifications'] = [dict(n) for n in desk.db.execute('SELECT canal, etat, motif, le FROM standard56120_notifications WHERE appel=? ORDER BY le', (r['id'],))]
        d['messages'] = [x['id'] for x in desk.db.execute('SELECT id FROM standard56120_messages WHERE appel=?', (r['id'],))]
        d.pop('contexte', None)
        out.append(d)
    return out


def messages(desk, acteur, role, limite=100):
    ensure_schema(desk)
    caches = _visibles(desk, acteur, role)
    out = []
    for r in desk.db.execute('SELECT m.*, a.nom, a.numero, a.numero_rappel, a.motif, a.urgence, a.dossier, a.dossier_propose, a.simulation, a.tache '
                             'FROM standard56120_messages m JOIN standard56120_appels a ON a.id=m.appel ORDER BY m.cree DESC LIMIT ?', (limite,)):
        if r['dossier'] and r['dossier'] in caches:
            continue
        d = dict(r)
        d['numero_masque'] = masquer(r['numero'])
        out.append(d)
    return out


def programmes(desk, acteur, role, limite=100):
    ensure_schema(desk)
    caches = _visibles(desk, acteur, role)
    out = []
    for r in desk.db.execute('SELECT * FROM standard56120_programmes ORDER BY cree DESC LIMIT ?', (limite,)):
        if r['dossier'] and r['dossier'] in caches:
            continue
        d = dict(r)
        d['numero_masque'] = masquer(r['numero'])
        d['objet_libelle'] = _objet_libelle(r)
        d['validation_a_jour'] = bool(r['valide_empreinte']) and r['valide_empreinte'] == r['empreinte']
        out.append(d)
    return out


def etat(desk, acteur='', role=''):
    r = reglages(desk)
    return {'qualifie': qualifie(), 'ia_en_pause': ia_en_pause(desk), 'ouvert': ouvert(desk, r=r), 'conservation_jours': r['conservation_jours'],
            'echeances': len(echeances(desk)) if role == 'administrateur' else None, 'service_sms': service_sms(desk),
            'reste_a_qualifier': list(RESTE_A_QUALIFIER)}


# ================================================================================================ export (audio selon la règle du cabinet)
def audios_a_exporter(db, reserves):
    """Lecture sur l'instantané de l'export : messages dont l'audio est présent, hors dossiers réservés exclus ; vide si le cabinet a choisi
    « exclure » l'audio de l'export (les transcriptions sont toujours exportées par ``EXPORT``)."""
    try:
        brut = db.execute('SELECT value FROM settings WHERE key=?', (CLE_REGLAGES,)).fetchone()
        regle = (json.loads(brut[0]) if brut else {}).get('audio_export', 'inclure')
    except Exception:   # noqa: BLE001
        regle = 'inclure'
    if regle == 'exclure':
        return []
    try:
        rows = db.execute('SELECT m.id, m.audio_fichier, m.audio_sha256, a.dossier FROM standard56120_messages m JOIN standard56120_appels a '
                          'ON a.id=m.appel WHERE m.audio_present=1').fetchall()
    except Exception:   # noqa: BLE001 — tables absentes : rien à exporter
        return []
    return [{'id': r[0], 'fichier': r[1], 'sha256': r[2]} for r in rows if not (r[3] and r[3] in reserves)]


def exporter_audios(desk, paquet, liste, verifier=None):
    """Fichiers ``accueil_telephonique/audio/<message>.wav`` ; un fichier absent ou modifié est signalé, jamais passé sous silence."""
    absents = []
    dossier = Path(str(desk.c['state_dir'])) / NOM_DOSSIER / 'audio'
    for item in liste:
        if verifier:
            verifier()
        chemin = dossier / str(item['fichier'])
        if not re.fullmatch(r'ms-[0-9a-f]{20}\.wav', str(item['fichier'])) or not chemin.is_file() or chemin.is_symlink():
            absents.append({'message': item['id'], 'statut': 'absent'})
            continue
        brut = chemin.read_bytes()
        if hashlib.sha256(brut).hexdigest() != item['sha256']:
            absents.append({'message': item['id'], 'statut': 'empreinte_differente'})
            continue
        with paquet.fichier('accueil_telephonique/audio/%s.wav' % item['id'], domaine='accueil_telephonique') as sortie:
            sortie.write(brut)
    return absents

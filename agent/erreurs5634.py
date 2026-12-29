"""5.6.34 (B15, O01) : erreurs qualifiées au point de leur origine.

Une erreur garde son code public (compatibilité : ``str(erreur) == 'http_404'``) mais porte un détail structuré : service, opération,
étape, statut distant, possibilité de reprise, identifiant de corrélation et ressource ANONYMISÉE (jamais d'URL signée, de mot de
passe, de jeton ni de contenu de document). Le message montré à l'avocat dépend de la cause réelle, pas du seul numéro 404.
"""
from contextlib import contextmanager
import hashlib
import json
import re
import uuid
from urllib.parse import urlsplit

from .common import Stop

STAGES = {'inventaire': 'inventaire des pièces', 'extraction': 'extraction du texte', 'lecture_fichier': 'lecture d’un fichier',
          'releves': 'relevés des pièces', 'modele_show': 'initialisation du modèle (/api/show)', 'generation': 'génération (/api/chat)',
          'enregistrement': 'enregistrement du résultat', 'publication': 'publication du résultat'}
SERVICES = {'nextcloud': 'Nextcloud (WebDAV)', 'stockage_local': 'dossier de travail local', 'ollama': 'moteur Ollama', 'index': 'index des pièces',
            'base': 'base locale', 'fournisseur_ia': 'fournisseur d’IA externe'}
RETRYABLE = {'delai_http_depasse', 'connexion_http_indisponible', 'http_429', 'http_502', 'http_503', 'http_504', 'moteur_ollama_injoignable',
             'generation_ia_delai_depasse', 'fournisseur_ia_injoignable', 'index_documents_verrouille', 'contexte_ia_insuffisant'}


class Qualified(Stop):
    """Stop dont ``str()`` reste le code public, avec un détail structuré et sans secret."""

    def __init__(self, code, **detail):
        super().__init__(code)
        self.detail = {k: v for k, v in detail.items() if v not in (None, '')}


def anonymize(resource):
    """Ressource anonymisée : schéma et hôte, deux premiers segments, puis une empreinte courte du reste (aucun nom de client)."""
    raw = str(resource or '')
    if not raw:
        return ''
    p = urlsplit(raw)
    path = p.path if p.scheme else raw
    segments = [s for s in path.split('/') if s]
    head = '/'.join(segments[:2]) if p.scheme else ''
    tail = hashlib.sha256(path.encode('utf-8')).hexdigest()[:10]
    prefix = (p.scheme + '://' + (p.hostname or '') + (':%d' % p.port if p.port else '')) if p.scheme else ''
    return '%s/%s%s#%s' % (prefix, head, '/…' if len(segments) > 2 or not p.scheme else '', tail)


def provider_error(body):
    """5.6.89 (chap. 20) : champs structurés d'une erreur de fournisseur (type, code, paramètre). Le message libre n'est jamais repris : il peut recopier le texte envoyé."""
    try:
        data = json.loads(body or b'{}')
    except (ValueError, UnicodeError, TypeError):
        return {}
    if isinstance(data, list) and data and isinstance(data[0], dict):   # 5.6.109 (lot E) : erreur enveloppée dans une liste (compatibilité OpenAI de Google)
        data = data[0]
    if isinstance(data, dict) and isinstance(data.get('ocs'), dict) and isinstance(data['ocs'].get('data'), dict):   # 5.6.117 (lot F) : réponse OCS de Nextcloud (Certificate24)
        data = data['ocs']['data']
    error = data.get('error') if isinstance(data, dict) else None
    source = error if isinstance(error, dict) else (data if isinstance(data, dict) else {})
    out = {k: str(source[k]) for k in ('type', 'code', 'param', 'status') if isinstance(source.get(k), (str, int)) and re.fullmatch(r'[A-Za-z0-9_.\[\]-]{1,60}', str(source[k]))}
    if isinstance(error, str) and re.fullmatch(r'[a-z_]{3,40}', error):   # 5.6.97 (lot gmail) : code d'erreur OAuth (RFC 6749, « invalid_grant »)
        out['oauth'] = error
    if isinstance(error, dict):   # 5.6.120 (lot CX) : raison structurée d'une erreur d'API Google (SERVICE_DISABLED, accessNotConfigured…), jamais le message libre
        for detail in list(error.get('details') or [])[:10] + list(error.get('errors') or [])[:10]:
            raison = detail.get('reason') if isinstance(detail, dict) else None
            if isinstance(raison, str) and re.fullmatch(r'[A-Za-z_]{3,60}', raison):
                out['reason'] = raison
                break
    return {k: v for k, v in out.items() if not v.startswith('sk-')}


def http_error(code, method, url, body=None, retry_after=None, content_type=None):
    """Erreur HTTP structurée (appelée par common.HTTP) : statut, opération, hôte et ressource anonymisée.
    5.6.94 (F01) : ``Retry-After`` (secondes ou date HTTP) conservé en secondes, pour espacer le nouvel essai d'une indisponibilité."""
    status = int(code)
    return Qualified('http_%d' % status, service=urlsplit(url).hostname or '', operation=method, remote_status=status,
                     resource=anonymize(url), retryable=('http_%d' % status) in RETRYABLE, provider_error=provider_error(body) if status >= 400 else None,
                     retry_after=retry_after_seconds(retry_after),
                     content_type=str(content_type or '').split(';')[0].strip().lower()[:80])   # 5.6.124 (lot 7) : page HTML d'un pare-feu ≠ refus JSON


def retry_after_seconds(value):
    """5.6.94 (F01) : en-tête Retry-After en secondes (0 à 7 jours) ; None s'il est absent ou illisible."""
    text = str(value or '').strip()
    if not text:
        return None
    if text.isdigit():
        return min(int(text), 7 * 86400)
    try:
        from email.utils import parsedate_to_datetime
        from datetime import datetime, timezone
        when = parsedate_to_datetime(text)
        when = when if when.tzinfo else when.replace(tzinfo=timezone.utc)
        return max(0, min(int((when - datetime.now(timezone.utc)).total_seconds()), 7 * 86400))
    except (TypeError, ValueError, IndexError, OverflowError):
        return None


def local_missing(path):
    return Qualified('http_404', service='stockage_local', operation='lecture', remote_status=404, resource=anonymize(path), retryable=False,
                     cause='fichier_local_absent')


def detail_of(error):
    return dict(getattr(error, 'detail', None) or {})


@contextmanager
def stage(name, service=''):
    """Encadre une étape : toute erreur en sort qualifiée (étape, service, corrélation), son code public inchangé."""
    try:
        yield
    except Stop as error:
        if getattr(error, 'detail', {}).get('stage'):
            raise
        detail = detail_of(error)
        detail.setdefault('service', service)
        if detail.get('service') in ('', None):
            detail['service'] = service
        if service == 'stockage_local' or detail.get('service') == 'stockage_local':
            detail['service'] = 'stockage_local'
        detail.update(stage=name, correlation_id=uuid.uuid4().hex[:12], retryable=detail.get('retryable', str(error) in RETRYABLE))
        raise Qualified(str(error), **detail) from None


MESSAGES = {
    'creneau_indisponible': 'Créneau devenu indisponible : mettre à jour les dates. Rien n’est parti ; le message est resté dans Brouillons.',   # 5.6.116 (C2)
    'agenda_injoignable_envoi': 'Agenda injoignable : les créneaux proposés n’ont pas pu être revérifiés. Réessayez dans un instant ; rien n’est parti.',   # 5.6.116 (C2)
    'ollama_non_configure':'Adresse ou modèle Ollama non renseigné : Paramètres › Connexions › Intelligence artificielle.',
    'conflit_de_correction': 'Cette rubrique a été corrigée entre-temps (autre onglet ou autre poste) : rechargez la page ; aucune correction n’a été écrasée.',
    'correction_absente': 'Aucune correction active dans cette rubrique.',
    'demande_annulee': 'Cette demande a été annulée : elle ne repart pas. Créez une nouvelle demande si nécessaire.',
    'mission_annulee': 'Cette mission a été annulée : elle ne repart pas.',
    'annulation_non_prise_en_charge': 'Ce type de décision ne s’annule pas ici : ouvrez son détail.',
    'decision_absente': 'Cette demande est introuvable ou ne vous est pas accessible.',
    'type_decision_inconnu': 'Type de demande inconnu.',
    'document_absent_du_dossier': 'Ce document n’appartient pas au dossier choisi (ou n’est plus indexé) : choisissez-le de nouveau.',
    'document_modifie_depuis_la_selection': 'Le document a changé depuis votre sélection : rechargez la page et choisissez la nouvelle version.',
    'format_document_incorrect': 'Format non accepté pour cette action (DOCX ou PDF selon le cas).',
    'nos_ecritures_requises': 'Choisissez nos dernières écritures pour préparer la plaidoirie.',
    'aucune_source_juridique_active': 'Aucune source juridique active : configurez et testez une source (Paramètres › Sources juridiques).',
    'fichier_ics_invalide': 'Ce fichier n’est pas un agenda iCalendar (.ics).',
    'fichier_ics_trop_volumineux': 'Agenda trop volumineux (8 Mo au plus).',
    'adresse_ics_https_requise': 'Indiquez une adresse iCal commençant par https:// (ou webcal://).',
    'evenement_deja_present': 'Cet événement figure déjà dans l’agenda.',
    'evenement_absent': 'Événement introuvable.',
    'evenement_annule': 'Cet événement a été annulé.',
    'rappel_invalide': 'Rappels possibles : à l’heure, 10 min, 30 min, 1 h, 2 h, 1 jour, 2 jours, 1 semaine (quatre au plus).',
    'type_evenement_invalide': 'Type d’événement inconnu.',
    'creneau_evenement_invalide': 'Date, heure ou durée invalide (5 minutes à 24 heures).',
    'titre_evenement_invalide': 'Indiquez un intitulé (2 à 200 caractères).',
    'sauvegarde_invalide': 'Sauvegarde inconnue.',
    'sauvegarde_absente': 'Sauvegarde introuvable.',
    'phrase_de_sauvegarde_absente': 'Aucune phrase de sauvegarde n’est définie : la sauvegarde ne démarre pas. Choisissez-la dans Paramètres, Confort et maintenance.',
    'phrase_de_sauvegarde_trop_courte': 'La phrase doit compter de 16 à 200 caractères.',
    'phrase_de_sauvegarde_differente': 'Les deux saisies de la phrase ne sont pas identiques.',
    'phrase_actuelle_incorrecte': 'Ce n’est pas la phrase enregistrée.',
    'phrase_ou_cle_incorrecte': 'Cette phrase n’ouvre pas cette archive.',
    'archive_inconnue': 'Ce fichier n’est pas une archive de sauvegarde d’AxiorHub.',
    'archive_alteree': 'Archive altérée : son contenu ne correspond plus à ce qui a été écrit.',
    'archive_tronquee': 'Archive incomplète : la fin du fichier manque.',
    'archive_incomplete': 'Archive incomplète : des fichiers annoncés par son manifeste manquent.',
    'archive_autre_phrase': 'Cette archive a été faite avec une ancienne phrase : contrôlez-la en ligne de commande, avec cette phrase (voir la documentation).',
    'dossier_extraction_non_vide': 'Le dossier d’extraction doit être neuf ou vide : rien n’est écrit par-dessus des données.',
    'dossier_sauvegarde_invalide': 'Indiquez un chemin complet pour le dossier de sauvegarde.',
    'dossier_sauvegarde_non_inscriptible': 'Le service ne peut pas écrire dans ce dossier de sauvegarde.',
    'heure_sauvegarde_invalide': 'L’heure doit être comprise entre 0 et 23.',
    'retention_invalide': 'Rétention : 1 à 60 quotidiennes, 0 à 52 hebdomadaires.',
    'taille_maximale_invalide': 'Le volume maximal doit être compris entre 1 et 2000 Go.',
    'sauvegarde_trop_volumineuse': 'Les données dépassent le volume maximal réglé : relevez-le ou libérez de la place.',
    'espace_disque_insuffisant': 'Espace disque insuffisant : rien n’a été écrit au-delà de la marge de sécurité.',
    'erreur_disque': 'Écriture ou lecture impossible sur le disque.',
    'base_principale_illisible': 'La base principale n’a pas pu être copiée : aucune archive n’a été créée.',
    'copie_base_impossible': 'Une base n’a pas pu être copiée (détail dans les avertissements) : la sauvegarde est en échec, l’original n’a pas été touché et les anciennes archives sont conservées.',   # 5.6.109 (lot R)
    'base_illisible': 'La base de travail du bureau est illisible : AxiorHub est arrêté par sécurité (procédure « Base illisible » du guide de réversibilité).',   # 5.6.109 (lot R)
    'retention_impossible': 'L’archive est bonne, mais les plus anciennes n’ont pas pu être retirées : vérifiez les droits du dossier.',
    'travail_interrompu': 'Le travail a été interrompu (redémarrage du service) : il sera refait.',
    'second_emplacement_absent': 'Aucun second emplacement n’est réglé.',
    'second_emplacement_non_autorise': 'Cochez l’autorisation de dépôt automatique pour cet emplacement.',
    'second_emplacement_invalide': 'Réglages du second emplacement incomplets ou invalides.',
    'dossier_sauvegarde_invalide': 'Indiquez le chemin complet d’un dossier situé sur un disque externe ou un dossier réseau (NAS), hors du dossier d’AxiorHub.',   # 5.6.120 (lot PV2)
    'dossier_sauvegarde_absent': 'Dossier de sauvegarde introuvable : branchez le disque externe ou vérifiez l’accès au dossier réseau, puis recommencez.',   # 5.6.120 (lot PV2)
    'dossier_sauvegarde_inaccessible': 'Écriture impossible dans le dossier de sauvegarde (droits, place ou disque retiré) : l’archive locale reste vérifiée.',   # 5.6.120 (lot PV2)
    'dossier_sauvegarde_nom_pris': 'Une autre archive porte déjà ce nom dans le dossier de sauvegarde : rien n’a été écrasé.',   # 5.6.120 (lot PV2)
    'identifiants_second_emplacement_requis': 'Indiquez l’identifiant et le mot de passe (ou les clés S3) de cet emplacement.',
    'verification_distante_echouee': 'La copie relue au second emplacement ne correspond pas à l’archive : elle a été retirée.',
    'reponse_s3_invalide': 'Réponse inattendue du stockage S3.',
    'export_deja_en_cours': 'Un export est déjà en préparation.',
    'export_inconnu': 'Cet export n’est plus disponible.',
    'export_trop_volumineux': 'Le volume de l’export dépasse le plafond autorisé : il a été arrêté, aucun fichier partiel n’est conservé.',
    'export_verification_echouee': 'L’export créé ne correspond pas à son manifeste : il a été retiré.',
    'option_export_invalide': 'Option d’export invalide.',
    'confirmation_dossiers_reserves_requise': 'Cochez la confirmation pour inclure les dossiers réservés.',
    'phrase_trop_courte': 'Phrase de passe des réglages trop courte : 12 caractères au moins.',   # 5.6.128 (P14)
    'apercu_creation_indisponible': 'L’aperçu n’est pas proposé pour une création : les actes se préparent avec la société.',   # 5.6.128 (P13)
    'apercu_incomplet': 'Aperçu impossible en l’état : complétez les champs signalés (montants, dates, dirigeant) puis recommencez.',
    'phrase_differente': 'Les deux saisies de la phrase de passe des réglages diffèrent.',
    'archive_zip_illisible': 'Ce fichier n’est pas un ZIP lisible.',
    'manifeste_absent': 'Ce ZIP ne contient pas de manifeste d’export AxiorHub.',
    'manifeste_illisible': 'Le manifeste de ce ZIP est illisible.',
    'depot_invalide': 'Envoi interrompu ou invalide : recommencez.',
    'depot_trop_volumineux': 'Ce fichier dépasse la taille admise.',
    'controle_inconnu': 'Contrôle inconnu.',
    'profil_modele_invalide': 'Profil inconnu : Juridique ou Personnalisé.',
    'mode_contexte_invalide': 'Fenêtre de contexte : automatique ou fixée.',
    'reglage_nombre_invalide': 'Valeur numérique invalide (la virgule décimale est acceptée).',
    'aucune_action_a_annuler': 'Aucune action à annuler sur cette alerte.',
    'rapprochement_invalide': 'Rapprochement invalide.',
    'index_documents_indisponible': 'Incident de l’index des pièces (base locale indisponible) : ce n’est pas un dossier vide.',
    'piece_absente_de_l_index': 'Cette pièce n’est plus dans l’index du dossier.',
    'integration_desactivee': 'Liaison Nextcloud désactivée sur ce moteur.',
    'moteur_poste_non_pris_en_charge': 'AxiorHub installé sur un poste de travail : utilisable seulement en mode découverte, depuis l’ordinateur où il est installé (Nextcloud sur ce même ordinateur, ou lien « Mon AxiorHub local »). Pour le cabinet, installez la version serveur (Linux, HTTPS).',   # 5.6.41
    'dossier_hors_perimetre': 'Ce dossier n’entre pas dans votre périmètre.',
    'autorisation_retiree': 'Classement automatique arrêté : l’autorisation a été retirée avant le dépôt ; les fichiers déjà vérifiés restent enregistrés.',   # 5.6.44
    'dossier_du_mandat_modifie': 'Le dossier choisi pour ce courriel a changé depuis la demande : rien n’a été déposé ; relancez le classement.',   # 5.6.44
    'correction_invalide': 'Correction invalide : rechargez la page du dossier.',   # 5.6.44
    'correction_vide': 'Indiquez le texte exact à enregistrer.',   # 5.6.44
    'correction_trop_longue': 'Texte trop long (300 caractères au plus).',   # 5.6.44
    'partie_de_la_configuration': 'Cette partie vient de la configuration du dossier : modifiez-la dans la configuration des dossiers.',   # 5.6.44
    'operation_annulee': 'Travail arrêté à votre demande ; les fichiers déjà enregistrés et vérifiés sont conservés.',   # 5.6.43
    'ia_en_pause': 'L’IA est en pause : ce travail reprendra quand vous cliquerez sur « IA en pause — reprendre ».',   # 5.6.43
    'automatismes_en_pause': 'L’IA est en pause : aucun travail automatique ne démarre avant la reprise.',   # 5.6.43
    'controle_pause_indisponible': 'L’état de pause n’a pas pu être vérifié : le travail est suspendu par précaution.',   # 5.6.43
    'ia_en_pause_horaire': 'L’IA est en pause programmée : ce travail reprendra seul à la fin de la plage (Paramètres › Horaires de fonctionnement).',   # 5.6.89
    'horaires_ia_illisibles': 'Les horaires de l’IA sont illisibles : les nouveaux appels à l’IA sont bloqués. Corrigez le réglage dans Paramètres › Horaires de fonctionnement.',   # 5.6.89
    'horaires_format_invalide': 'Réglage des horaires invalide : rechargez la page.',   # 5.6.89
    'horaires_fuseau_inconnu': 'Fuseau horaire inconnu sur ce serveur : choisissez un fuseau de la liste, par exemple Europe/Paris.',   # 5.6.89
    'horaires_trop_de_plages': 'Cinquante plages au plus.',   # 5.6.89
    'horaires_plage_en_double': 'Deux plages portent le même identifiant : rechargez la page.',   # 5.6.89
    'horaires_jours_invalides': 'Choisissez au moins un jour pour chaque plage.',   # 5.6.89
    'horaires_heure_invalide': 'Heure invalide : utilisez le format 24 h, par exemple 18:00.',   # 5.6.89
    'horaires_debut_egal_fin': 'Le début et la fin sont identiques : choisissez « Journée entière » pour couvrir toute la journée.',   # 5.6.89
    'revision_perimee': 'Ce réglage a été modifié entre-temps (autre onglet ou autre poste) : rechargez la page ; rien n’a été écrasé.',   # 5.6.89
    'confirmation_pause_immediate_requise': 'Ce réglage met l’IA en pause dès maintenant : confirmez pour l’enregistrer.',   # 5.6.89
    'aucune_pause_programmee_en_cours': 'Aucune pause programmée n’est en cours : il n’y a rien à autoriser.',   # 5.6.89
    'derogation_perimetre_invalide': 'Périmètre de dérogation invalide : rechargez la page.',   # 5.6.89
    'origine_travail_invalide': 'Origine du travail invalide.',   # 5.6.43
    'reponse_a_soi_meme_refusee': 'Aucun brouillon adressé au cabinet lui-même : vérifiez les destinataires du message.',   # 5.6.43
    'destinataire_absent': 'Aucun destinataire extérieur pour ce brouillon.',   # 5.6.43
    'action_de_classement_a_choisir': 'Choisissez au moins une action : enregistrer le courriel ou ses pièces jointes.',   # 5.6.43
    'aucune_piece_jointe_a_enregistrer': 'Aucune pièce jointe à enregistrer pour ce courriel.',   # 5.6.43
    'piece_jointe_inconnue': 'Cette pièce jointe ne fait pas partie du courriel lu : rechargez le message.',   # 5.6.43
    'proposition_absente': 'Préparation introuvable : relancez « Enregistrer… maintenant ».',   # 5.6.43
    'proposition_obsolete': 'Le classement a changé depuis l’affichage : rechargez le message ; vos choix restent à refaire.',   # 5.6.43
    'confirmation_invalide': 'Confirmation de classement invalide.',   # 5.6.43
    'proposition_autre_utilisateur': 'Cette préparation appartient à un autre utilisateur.',   # 5.6.43
    'courriel_source_deplace_ou_absent': 'Le courriel a été déplacé ou supprimé de la messagerie depuis la préparation : rouvrez-le à son nouvel emplacement.',   # 5.6.43
    'courriel_source_modifie_depuis_la_preparation': 'Le courriel lu n’a plus les mêmes octets que lors de la préparation : rien n’a été enregistré.',   # 5.6.43
    'uidvalidity_modifiee': 'La boîte de messagerie a été renumérotée par le serveur : rouvrez le courriel avant de le classer.',   # 5.6.43
    'uidvalidity_requise': 'Identifiant de boîte manquant : rouvrez le courriel.',   # 5.6.43
    'message_trop_volumineux_pour_conservation': 'Courriel trop volumineux pour la conservation (limite de la configuration « archive_max_message_bytes »).',   # 5.6.43
    'octets_imap_incomplets': 'Le serveur de messagerie n’a pas transmis le message complet : réessayez.',   # 5.6.43
    'taille_imap_absente': 'Le serveur de messagerie n’indique pas la taille du message.',   # 5.6.43
    'archive_trop_volumineuse': 'Fichier trop volumineux pour la conservation.',   # 5.6.43
    'conflit_fichier_existant': 'Un fichier différent existe déjà à cet emplacement : rien n’a été écrasé.',   # 5.6.43
    'empreinte_depot_differente': 'Le fichier relu après dépôt ne correspond pas : enregistrement non validé, réessayez.',   # 5.6.43
    'relecture_depot_impossible': 'Le dépôt n’a pas pu être relu : son état est incertain ; il sera vérifié avant toute nouvelle copie.',   # 5.6.43
    'original_non_conserve': 'L’original de ce courriel n’est pas (encore) conservé.',   # 5.6.43
    'original_altere': 'L’original conservé ne correspond plus à son empreinte : vérifiez le fichier dans le dossier.',   # 5.6.43
    'classement_absent': 'Classement introuvable.',   # 5.6.43
    'classement_modifie_entre_temps': 'Ce classement a été modifié ailleurs : rechargez la page.',   # 5.6.43
    'annotation_invalide': 'Note vide ou trop longue (20 000 caractères au plus).',   # 5.6.43
    'autorisation_invalide': 'Choix d’autorisation invalide.',   # 5.6.43
    'aucune_piece_enregistree': 'Aucune pièce jointe n’a pu être enregistrée : voir le détail par fichier.',   # 5.6.43
    'source_du_courriel_absente': 'La source de ce courriel n’est plus connue : rouvrez-le depuis la messagerie.',   # 5.6.43
    'reglage_modifie_entre_temps': 'Ce réglage a été modifié ailleurs : rechargez la page.',   # 5.6.43
    'version_invalide': 'Version de réglage invalide.',   # 5.6.43
    'adresse_talk_invalide': 'Adresse de Talk invalide : utilisez l’adresse HTTPS de l’application Talk de votre Nextcloud (…/apps/spreed/).',   # 5.6.43
    'adresse_talk_hors_nextcloud': 'L’adresse de Talk doit être sur la même instance Nextcloud que la connexion configurée.',   # 5.6.43
    'parcours_annule': 'Ce parcours est annulé : démarrez-en un nouveau.',   # 5.6.43
    'etape_non_reprenable': 'Seule une étape en erreur ou annulée peut être reprise.',   # 5.6.43
    'evenement_deja_reparti': 'Cet événement a déjà été réparti.',   # 5.6.43
    'decision_agenda_invalide': 'Choix invalide pour cet ancien événement.',   # 5.6.43
    'courriel_invalide': 'Courriel invalide : rouvrez-le depuis la messagerie.',   # 5.6.43
    'instantane_modele_introuvable': 'La trame choisie pour cette rédaction est introuvable : choisissez de nouveau le modèle dans la bibliothèque. La rédaction ne se fera pas sur une autre version.',   # 5.6.42
    'instantane_modele_altere': 'La trame enregistrée pour cette rédaction ne correspond plus à son empreinte : choisissez de nouveau le modèle.',   # 5.6.42
    'modele_word_modifie': 'Le modèle Word a été modifié depuis son enregistrement : rechargez la page, vérifiez les informations et les clauses, puis relancez.',   # 5.6.42
    'modele_modifie_depuis_affichage': 'Le modèle a changé depuis l’affichage de cette page : rechargez-la, vérifiez les options et relancez l’aperçu.',   # 5.6.42
    'modele_word_absent': 'Aucun modèle Word n’est enregistré pour cette trame.',   # 5.6.42
    'mot_de_passe_actuel_incorrect': 'Mot de passe actuel incorrect.',   # 5.6.42
    'mot_de_passe_trop_court': 'Le nouveau mot de passe doit compter 16 caractères au moins.',   # 5.6.42
    'mots_de_passe_differents': 'Les deux saisies du nouveau mot de passe sont différentes.',   # 5.6.42
    'mot_de_passe_inchange': 'Le nouveau mot de passe est identique à l’actuel.',   # 5.6.42
    'identifiant_invalide': 'Identifiant invalide : 3 à 64 caractères (lettres, chiffres, point, tiret, @).',   # 5.6.42
    'identifiant_reserve': 'Identifiant réservé (« pilote » : l’IA de la messagerie instantanée) : choisissez-en un autre.',   # 5.6.102 (lot M)
    'comptes_du_cabinet_dans_la_page_comptes': 'Les comptes du cabinet se gèrent dans la page Comptes.',   # 5.6.42
    'compte_interface_absent': 'Compte de l’interface introuvable : relancez l’installation de l’interface.',   # 5.6.42
    'mot_de_passe_trop_court_12': 'Le mot de passe doit compter 12 caractères au moins.',   # 5.6.48
    'adresse_recuperation_invalide': 'Adresse électronique de récupération invalide.',   # 5.6.48
    'compte_existe_deja': 'Un compte porte déjà cet identifiant.',   # 5.6.48
    'personne_requise': 'L’outil AxiorHub d’Open WebUI doit transmettre la personne qui l’utilise : mettez l’outil à jour (sudo axiorhub-mail openwebui --auto).',   # 5.6.113
    'personne_inconnue': 'Personne inconnue d’AxiorHub ou compte désactivé : l’outil AxiorHub lui est refusé.',   # 5.6.113
    'adresse_deja_utilisee': 'Cette adresse électronique est déjà celle d’un autre compte du cabinet : choisissez-en une autre.',   # 5.6.113
    'role_invalide': 'Rôle invalide : administrateur, avocat ou assistant(e).',   # 5.6.48
    'action_compte_invalide': 'Action sur le compte invalide.',   # 5.6.48
    'compte_absent': 'Compte introuvable : rechargez la page.',   # 5.6.48
    'mot_de_passe_a_changer': 'Choisissez d’abord votre mot de passe personnel (page de connexion).',   # 5.6.48
    'conversation_absente': 'Conversation introuvable ou réservée à ses membres.',   # 5.6.50
    'destinataire_inconnu': 'Membre du cabinet inconnu : choisissez un destinataire dans la liste.',   # 5.6.50
    'titre_groupe_requis': 'Donnez un nom au groupe.',   # 5.6.50
    'membres_groupe_requis': 'Choisissez au moins un autre membre pour le groupe.',   # 5.6.50
    'groupe_trop_grand': 'Un groupe compte 50 membres au plus.',   # 5.6.50
    'conversation_non_groupe': 'Cette conversation n’est pas un groupe.',   # 5.6.50
    'retrait_reserve_au_createur': 'Seul le créateur du groupe peut en retirer un autre membre ; chacun peut quitter le groupe.',   # 5.6.50
    'suivi_reserve_aux_dossiers': 'Seuls les fils de dossier se suivent.',   # 5.6.50
    'message_vide': 'Le message est vide.',   # 5.6.50
    'message_trop_long': 'Message trop long : 8 000 caractères au plus.',   # 5.6.50
    'lien_interne_invalide': 'Le lien doit mener à une page d’AxiorHub.',   # 5.6.50
    'message_absent': 'Message introuvable, ou écrit par un autre membre.',   # 5.6.50
    'droits_administrateur_non_modifiables': 'Un administrateur garde tous ses droits ; changez d’abord son rôle.',   # 5.6.50
    'droits_compte_invalide': 'Vous ne pouvez pas modifier vos propres droits.',   # 5.6.50
    'dossier_reserve': 'Ce dossier est réservé à d’autres membres du cabinet.',   # 5.6.50
    'audience_absente': 'Cette audience n’existe plus.',   # 5.6.88
    'audience_modifiee_entre_temps': 'Cette audience a été modifiée entre-temps : rechargez la page ; rien n’a été enregistré.',
    'audience_reservee_aux_personnes': 'Une audience est saisie par une personne du cabinet.',
    'type_audience_invalide': 'Ce type d’audience n’existe pas.',
    'statut_audience_invalide': 'Ce statut d’audience n’existe pas.',
    'avocat_inconnu': 'Cette personne n’est pas un membre connu du cabinet.',
    'avocat_libre_vide': 'Indiquez le nom de l’avocat qui se rend à l’audience (confrère, substitut, postulant).',   # 5.6.122
    'responsable_inconnu': 'Cette personne n’est pas un membre connu du cabinet.',
    'personne_sans_acces_au_dossier': 'Cette personne n’a pas accès à ce dossier réservé : donnez-lui d’abord l’accès.',
    'tache_reservee_aux_personnes': 'Une tâche est créée par une personne du cabinet ; ce que propose l’IA reste une proposition à confirmer.',
    'origine_tache_invalide': 'L’origine de cette tâche n’est pas reconnue.',
    'statut_tache_invalide': 'Ce statut de tâche n’existe pas.',
    'tache_nextcloud_a_clore_dans_sa_liste': 'Cette tâche vient d’une liste Nextcloud : terminez-la dans Agenda et tâches › Tâches.',
    'courriel_introuvable': 'Ce courriel n’a pas été retrouvé.',
    'echeance_rappel_invalide': 'Échéance de rappel invalide : indiquez des jours parmi 0, 1, 2, 3, 7, 14 et 30, séparés par des virgules.',
    'adresse_du_compte_absente': 'Votre compte n’a pas d’adresse de courriel : renseignez-la d’abord.',
    'agenda_distant_non_relie': 'Cet agenda n’est plus relié ou la copie y a été désactivée : vérifiez Paramètres › Connexions.',
    'copie_distante_absente': 'Cette audience n’a pas de copie dans cet agenda.',
    'arbitrage_invalide': 'Ce choix n’est plus possible : rechargez la page.',
    'version_distante_inconnue': 'La version distante n’a pas pu être lue : gardez la version d’AxiorHub ou réessayez plus tard.',
    'source_registre_indisponible': 'Le registre public ne répond pas pour l’instant. Rien n’a été modifié ; réessayez plus tard.',   # 5.6.88
    'entreprise_inconnue_du_registre': 'Le registre public ne connaît pas ce SIREN.',
    'couleur_hors_palette': 'Cette couleur ne fait pas partie de la palette proposée.',
    'veille_evenement_requis': 'Choisissez au moins un événement à écouter.',
    'trop_de_societes_suivies': 'La liste des sociétés suivies est pleine : retirez-en une avant d’en ajouter.',
    'societe_absente': 'Cette société n’est plus suivie.',
    'annonce_absente': 'Cette annonce n’est plus disponible.',
    'note_trop_longue': 'La note dépasse la longueur permise.',
    'proposition_deja_traitee': 'Cette proposition a déjà été traitée.',
    'controle_acces_indisponible': 'Contrôle des accès indisponible : réessayez dans un instant.',   # 5.6.50
    'adresse_webdav_invalide': 'Adresse WebDAV invalide : adresse HTTPS du dossier racine des fichiers, sans identifiant ni paramètre.',   # 5.6.50
    'ouverture_en_ligne_nextcloud_seulement': 'L’ouverture en ligne d’un fichier passe par Nextcloud : avec un autre serveur WebDAV, ouvrez le fichier depuis ce serveur.',   # 5.6.50
    'agendas_dans_parametres_agendas': 'Ce serveur de fichiers n’a pas d’agenda : ajoutez vos agendas CalDAV dans Paramètres › Agendas.',   # 5.6.50
    'registre_acces_occupe': 'Le registre des accès est en cours de modification : réessayez dans un instant.',   # 5.6.51
    'restauration_invalide': 'Choix de restauration invalide.',   # 5.6.51
    'droit_invalide': 'Valeur de droit invalide (oui ou non attendu).',   # 5.6.51
    'curseur_invalide': 'Position dans la conversation invalide : rechargez la page.',   # 5.6.51
    'version_en_conflit': 'L’élément a été modifié entre-temps : rechargez la page pour voir sa version actuelle avant de décider.',   # 5.6.51
    'preuve_notification_a_verifier': 'Notification non prouvée par la source : vérifiez-la, puis corrigez la date (avec le motif) ou écartez cette détection.',   # 5.6.96 (D02)
    'acte_incident_sans_delai_au_fond': 'Acte d’incident : aucun délai au fond ne court à partir de cet acte. Écartez cette détection.',   # 5.6.96 (D01)
    'depart_anterieur_declaration_a_verifier': 'La date de départ précède la déclaration d’appel connue du dossier : vérifiez-la, puis corrigez-la ou écartez la détection.',   # 5.6.96 (D01)
    'echeance_close': 'Cette échéance est déjà close (accomplie, annulée ou écartée) : rechargez la page.',   # 5.6.96 (D03)
    'echeance_non_annulee': 'Seule une échéance annulée ou écartée peut être retirée de l’agenda.',   # 5.6.96 (D04)
    'echeance_non_validee_ou_modifiee': 'Cette proposition d’agenda ne correspond plus à une échéance confirmée : elle a été écartée, rien n’a été écrit dans l’agenda.',   # 5.6.96 (D02)
    'partie_absente': 'Partie introuvable dans ce dossier.',   # 5.6.51
    'fusion_personne_societe_refusee': 'Une personne et une société ne peuvent pas être réunies.',   # 5.6.51
    'nom_partie_requis': 'Indiquez le nom de la partie.',   # 5.6.51
    'nom_partie_invalide': 'Nom de partie non reconnu (un juge, un greffier ou un avocat n’est pas une partie).',   # 5.6.51
    'document_absent': 'Document introuvable dans ce dossier.',   # 5.6.51
    'nature_invalide': 'Nature de document inconnue.',   # 5.6.51
    'statut_procedure_invalide': 'Statut de procédure inconnu (active, historique ou citée).',   # 5.6.51
    'procedure_absente': 'Procédure introuvable dans ce dossier.',   # 5.6.51
    'procedure_vide': 'Indiquez au moins la juridiction ou le numéro de RG.',   # 5.6.51
    'information_absente': 'Information introuvable dans ce dossier.',   # 5.6.51
    'texte_information_invalide': 'Le texte doit compter entre 3 et 2 000 caractères.',   # 5.6.51
    'qualification_invalide': 'Qualification probatoire inconnue.',   # 5.6.51
    'date_information_invalide': 'Date non reconnue : indiquez un jour, un mois ou une année.',   # 5.6.51
    'action_information_invalide': 'Décision inconnue pour cette information.',   # 5.6.51
    'type_information_invalide': 'Type d’information inconnu.',   # 5.6.51
    'type_decision_cabinet_invalide': 'Type de décision du cabinet inconnu.',   # 5.6.51
    'texte_decision_cabinet_invalide': 'Le texte de la décision doit compter entre 3 et 2 000 caractères.',   # 5.6.51
    'portee_lacune_invalide': 'Portée du blocage inconnue.',   # 5.6.51
    'type_lacune_invalide': 'Type d’information manquante inconnu.',   # 5.6.51
    'lacune_invalide': 'Décrivez l’information attendue.',   # 5.6.51
    'etat_lacune_invalide': 'État inconnu pour cette information manquante.',   # 5.6.51
    'lacune_absente': 'Information manquante introuvable dans ce dossier.',   # 5.6.51
    'decision_file_invalide': 'Décision inconnue.',   # 5.6.51
    'element_absent': 'Élément introuvable : il a peut-être déjà été traité ou sa source a été retirée.',   # 5.6.51
    'selection_vide': 'Aucun élément sélectionné.',   # 5.6.51
    'selection_heterogene': 'Une validation regroupée ne porte que sur des éléments de même nature.',   # 5.6.51
    'selection_non_regroupable': 'Les choix stratégiques, les projets et les engagements se décident un par un.',   # 5.6.51
    'document_word_illisible': 'Document Word illisible.',   # 5.6.51
    'fichier_hors_dossier': 'Ce fichier n’appartient pas au dossier.',   # 5.6.51
    'chatgpt_non_connecte': 'ChatGPT n’est pas connecté : Paramètres › Modèles d’IA › ChatGPT, « Continuer avec ChatGPT ».',   # 5.6.62
    'chatgpt_reconnexion_requise': 'La connexion à ChatGPT a expiré ou a été retirée : reconnectez-vous (Paramètres › Modèles d’IA › ChatGPT).',
    'fournisseur_interdit_par_politique': 'Ce fournisseur n’est pas permis par le mode choisi (Paramètres › Modèles d’IA).',   # 5.6.82
    'unsloth_poste_preparer_dabord': 'Préparez d’abord l’installation : le script officiel et son empreinte doivent être montrés avant « Installer ».',   # 5.6.122 (lot US)
    'unsloth_poste_empreinte_differente': 'Le script d’Unsloth a changé depuis le récapitulatif : rien n’est lancé. Préparez de nouveau l’installation.',   # 5.6.122 (lot US)
    'unsloth_poste_script_trop_gros': 'Le script reçu dépasse la taille attendue : rien n’est gardé ni lancé.',   # 5.6.122 (lot US)
    'unsloth_poste_hote_refuse': 'Le script doit venir d’unsloth.ai (aucune redirection vers un autre site) : rien n’est gardé ni lancé.',   # 5.6.122 (lot US)
    'unsloth_poste_installation_echouee': 'Le script officiel d’Unsloth s’est terminé en erreur, ou la commande « unsloth » est introuvable : voir le journal.',   # 5.6.122 (lot US)
    'unsloth_poste_aucun_port': 'Aucun port libre entre 8890 et 8990 sur ce poste : fermez un programme qui en occupe, puis réessayez.',   # 5.6.122 (lot US)
    'unsloth_poste_cle_a_coller': 'Unsloth n’a pas créé la clé par son API : ouvrez Unsloth, créez une clé « AxiorHub Pilote » et collez-la ici.',   # 5.6.122 (lot US)
    'unsloth_poste_seulement_poste': 'Sur le serveur, Unsloth Studio s’installe depuis la section du serveur (lanceur dédié).',   # 5.6.122 (lot US)
    'moteur_aucun_permis': ('Aucun moteur d’IA n’est permis pour cette demande : le mode choisi par le cabinet exclut le modèle local, et le '
                            'fournisseur prévu n’est pas admis pour cette demande ou ce dossier. Rien n’a été envoyé ; la demande est suspendue '
                            '(Paramètres › Modèles d’IA).'),   # 5.6.122 (HV0.1)
    'chatgpt_usage_plan_non_autorise': 'La connexion ChatGPT n’autorise pas l’usage de votre forfait : reconnectez-vous et acceptez cette permission.',
    'aucun_modele_admissible': 'Aucun modèle de cette connexion ne convient à ce travail : il reste à vérifier. Actualisez le catalogue (Paramètres › Modèles d’IA).',
    'contexte_insuffisant': 'Ce travail dépasse le contexte admis par les modèles disponibles : il reste à vérifier.',
    'sortie_structuree_absente': 'Aucun modèle disponible ne sait rendre ce résultat structuré : le travail reste à vérifier.',
    'niveau_local_non_mesure': 'Le modèle local n’a pas été mesuré pour ce niveau de travail : il reste à vérifier.',
    'tarif_inconnu': 'Le tarif de ce modèle n’est pas connu : renseignez-le dans Fournisseurs.',
    'plafond_automatique_atteint': 'Plafond journalier des appels automatiques atteint : ces travaux reprennent demain. Vos demandes restent traitées (Paramètres › Modèles d’IA, volet avancé).',
    'budget_mission_atteint': 'Le plafond local de cette mission est atteint : le travail reste à vérifier (Paramètres › Modèles d’IA, volet avancé).',
    'escalade_sans_modele_superieur': 'Aucun modèle supérieur n’est disponible pour cette étape.',
    'catalogue_modeles_vide': 'Cette connexion ne propose aucun modèle utilisable.',
    'politique_ia_absente': 'Le mode de l’IA n’est pas réglé.',
    'fournisseur_ia_requis': 'Cochez au moins une connexion.',
    'reponse_ia_refusee': 'Le modèle a refusé cette demande : le travail reste à vérifier.',
    'phrase_de_passe_trop_courte': 'La phrase de passe doit compter 12 caractères au moins.',
    'paquet_session_invalide': 'Ce paquet est illisible ou la phrase de passe est fausse. La connexion en place n’a pas changé.',
    'chatgpt_limite_usage_atteinte': 'Limite d’utilisation de votre abonnement ChatGPT atteinte : consultez ChatGPT › Paramètres › Utilisation '
                                     '(chatgpt.com/settings/usage). Le modèle local reste disponible.',
    'chatgpt_compte_non_eligible': 'Ce compte ou cet espace ChatGPT ne peut pas utiliser son abonnement dans AxiorHub (offre Plus ou Pro requise, '
                                   'selon les règles d’OpenAI).',
    'chatgpt_indisponible': 'ChatGPT est momentanément indisponible ; réessayez plus tard.',
    # 5.6.96 (lot mistral, A02-A03) : clé Studio Mistral, limites et pannes ; la connexion en service n'est jamais remplacée par une clé refusée
    'secret_fournisseur_invalide': 'Clé mal formée : collez la clé en entier, sans espace ni retour à la ligne. Rien n’a été envoyé ni enregistré.',
    'fournisseur_limite_a_preciser': 'Le fournisseur limite le débit pour cette clé (429) : réessayez dans quelques minutes. La connexion en service n’a pas changé.',
    'fournisseur_quota_atteint': 'Quota ou crédits épuisés chez le fournisseur, confirmé par sa réponse : la clé n’a pas été enregistrée.',
    'catalogue_fournisseur_indisponible': 'Le fournisseur ne répond pas pour le moment : la clé n’a pas pu être vérifiée. La connexion en service n’a pas changé.',
    'catalogue_fournisseur_invalide': 'La liste des modèles renvoyée par le fournisseur est illisible : la clé n’a pas été enregistrée.',
    'mistral_limite_a_preciser': 'Mistral limite le débit pour cette clé (429) : réessayez dans quelques minutes. La connexion en service n’a pas changé.',
    'mistral_quota_atteint': 'Quota de votre offre Mistral ou crédits épuisés, confirmé par Mistral : consultez Gérer l’usage Mistral (admin.mistral.ai).',
    'mistral_catalogue_indisponible': 'Mistral ne répond pas pour le moment : la clé n’a pas pu être vérifiée. La connexion en service n’a pas changé.',
    'mistral_catalogue_invalide': 'La liste des modèles renvoyée par Mistral est illisible : la clé n’a pas été enregistrée.',
    'mistral_generation_refusee': 'Le test de génération n’a pas abouti : la clé n’a pas été enregistrée.',
    'mistral_cle_a_verifier': 'Clé Mistral à vérifier (refusée par Mistral) : remplacez-la dans Paramètres › Modèles d’IA. Le travail attend sur sa ligne.',
    'mistral_acces_refuse': 'Accès refusé par Mistral : la clé n’a pas les droits nécessaires. Le travail attend sur sa ligne.',
    'mistral_limite_temporaire': 'Limite de débit Mistral atteinte : le travail reprend seul après le délai indiqué, sans autre fournisseur.',
    'mistral_indisponible': 'Mistral indisponible : nouvel essai borné sur la même ligne, sans autre fournisseur.',
    'mistral_decision_requise': 'Mistral n’a pas répondu après plusieurs essais : réexaminez la connexion dans Paramètres › Modèles d’IA pour reprendre.',
    'modele_en_service_absent': 'Le modèle en service n’est plus proposé par cette clé : choisissez un modèle de la liste testée avant d’enregistrer.',
    'modele_non_teste': 'Ce modèle ne figure pas parmi les modèles de conversation testés pour cette clé.',
    'test_generation_envoi_non_autorise': 'Le test de génération envoie un texte fictif à Mistral : il n’est possible qu’une fois l’envoi à Mistral autorisé. '
                                          'Rien n’a été envoyé ni enregistré. Enregistrez d’abord la clé sans cocher ce test, autorisez l’envoi '
                                          '(« Profil Mixte recommandé » ou « Mode de l’IA »), puis lancez « Essayer une requête réelle ».',
    'fournisseur_externe_non_autorise': 'Cette connexion externe n’est pas autorisée à recevoir des données : rien n’a été envoyé. Autorisez l’envoi dans '
                                        'Paramètres › Modèles d’IA (« Profil Mixte recommandé » ou « Mode de l’IA »).',
    'cle_geree_par_le_systeme': 'Cette clé est gérée par l’administrateur du serveur : elle ne se remplace pas depuis l’interface.',
    'identifiant_fournisseur_occupe': 'Cet identifiant de connexion est déjà utilisé par un autre fournisseur.',
    'coffre_relecture_differente': 'La clé relue dans le coffre ne correspond pas à la clé saisie : rien n’a été publié.',
    'chatgpt_option_non_prise_en_charge': 'Cette demande utilise une option que l’abonnement ChatGPT n’accepte pas.',
    'chatgpt_acces_refuse': 'OpenAI a refusé l’accès (droit ou région non pris en charge).',
    'chatgpt_generation_echouee': 'ChatGPT n’a pas pu terminer la réponse.',
    'chatgpt_tentative_inconnue': 'Cette adresse ne correspond à aucune connexion en cours : cliquez de nouveau sur « Continuer avec ChatGPT ».',
    'chatgpt_tentative_expiree': 'La connexion a expiré (15 min) : cliquez de nouveau sur « Continuer avec ChatGPT ».',
    'chatgpt_autorisation_refusee': 'Vous avez refusé l’accès sur la page d’OpenAI : rien n’a été enregistré.',
    'chatgpt_autorisation_echouee': 'OpenAI n’a pas accordé l’accès ; réessayez.',
    'chatgpt_client_different': 'Le retour d’OpenAI ne correspond pas à l’inscription de ce compte : connexion refusée.',
    'chatgpt_compte_different': 'Ce n’est pas le compte ChatGPT déjà connecté : déconnectez d’abord le compte actuel.',
    'chatgpt_inscription_incomplete': 'Inscription incomplète chez OpenAI : recommencez la connexion.',
    'chatgpt_code_absent': 'Adresse incomplète : copiez l’adresse entière affichée après votre accord.',
    'chatgpt_code_refuse': 'Ce code a déjà servi ou a expiré : recommencez la connexion.',
    'chatgpt_jeton_identite_invalide': 'Le jeton d’identité d’OpenAI n’a pas pu être vérifié : connexion refusée.',
    'chatgpt_client_invalide': 'Inscription refusée par OpenAI : recommencez la connexion.',
    'chatgpt_port_local_indisponible': 'Impossible d’attendre le retour d’OpenAI sur ce poste (port local occupé).',
    'fichier_nextcloud_introuvable': 'Fichier introuvable dans Nextcloud : il a peut-être été déplacé, renommé ou supprimé. Son emplacement '
                                     'prévu est indiqué à côté du bouton.',   # 5.6.62
    'relecture_word_seulement': 'La relecture par propositions porte sur un document Word (.docx).',   # 5.6.51
    'consigne_relecture_invalide': 'Indiquez une consigne de relecture (3 à 4 000 caractères).',   # 5.6.51
    'aucun_paragraphe_a_relire': 'Aucun paragraphe à relire dans la portée demandée.',   # 5.6.51
    'relecture_absente': 'Relecture introuvable dans ce dossier.',   # 5.6.51
    'reponse_modele_invalide': 'Le modèle d’IA a rendu une réponse illisible ; les résultats déjà enregistrés sont conservés.',   # 5.6.51
    'proposition_close': 'Cette proposition a déjà été appliquée ou est périmée.',   # 5.6.51
    'texte_proposition_invalide': 'Le texte proposé est vide ou trop long.',   # 5.6.51
    'action_proposition_invalide': 'Décision inconnue pour cette proposition.',   # 5.6.51
    'aucune_proposition_acceptee': 'Aucune proposition acceptée sur sa version actuelle.',   # 5.6.51
    'aucune_modification_applicable': 'Aucune modification applicable : les paragraphes ont changé depuis ou contiennent des éléments à reporter à la main.',   # 5.6.51
    'ecriture_non_verifiee': 'Le fichier enregistré ne correspond pas au contenu attendu : vérifiez le dossier.',   # 5.6.51
    'objectif_mission_invalide': 'Résultat attendu inconnu.',   # 5.6.51
    'mode_preparation_invalide': 'Mode de préparation inconnu.',   # 5.6.51
    'paliers_invalides': 'Paliers invalides : indiquez des nombres de jours entre 1 et 60.',   # 5.6.51
    'portee_apprentissage_invalide': 'Portée inconnue (ce document, ce dossier ou mon style).',   # 5.6.51
    'categorie_correction_invalide': 'Catégorie de correction inconnue.',   # 5.6.51
    'correction_factuelle_hors_style': 'Une correction de faits, d’attribution, de classement ou de stratégie ne peut pas devenir une préférence de style.',   # 5.6.51
    'apprentissage_suspendu': 'Correction non retenue : un contrôle des données du dossier (parties, réglage de la mémoire ou politique du cabinet) est illisible. Rien n’a été appris ; réessayez plus tard.',   # 5.6.120 (lot AU)
    'dossier_requis': 'Dossier requis.',   # 5.6.51
    'document_requis': 'Document requis.',   # 5.6.51
    'etat_regle_invalide': 'État de règle inconnu.',   # 5.6.51
    'regle_absente': 'Règle introuvable.',   # 5.6.51
    'campagne_absente': 'Campagne d’évaluation introuvable.',   # 5.6.51
    'preference_invalide': 'Préférence inconnue.',   # 5.6.51
    'relance_inutile': 'Relance inutile pour ce type d’erreur : fournissez une version lisible du document.',   # 5.6.51
    'type_rappel_invalide': 'Type de rappel inconnu.',   # 5.6.51
    'aucune_information_pour_le_rappel': 'Aucune information du dossier à rédiger : actualisez d’abord les données.',   # 5.6.51
    'rappel_sans_source': 'Le rappel proposé ne s’appuyait sur aucune information du dossier : rien n’a été enregistré.',   # 5.6.51
    'routine_absente': 'Routine introuvable : elle a peut-être été supprimée.',   # 5.6.52
    'nom_routine_requis': 'Donnez un nom à la routine (120 caractères au plus).',   # 5.6.52
    'type_routine_invalide': 'Type de tâche inconnu pour cette routine.',   # 5.6.52
    'consigne_routine_requise': 'Indiquez la consigne de la routine (4 000 caractères au plus).',   # 5.6.52
    'dossiers_routine_requis': 'Choisissez au moins un dossier pour cette routine.',   # 5.6.52
    'portee_routine_invalide': 'Portée inconnue (cabinet ou personnelle).',   # 5.6.52
    'limites_routine_invalides': 'Limites invalides : nombre d’éléments et durée maximale hors des bornes autorisées.',   # 5.6.52
    'fuseau_invalide': 'Fuseau horaire inconnu.',   # 5.6.52
    'frequence_routine_invalide': 'Fréquence inconnue (une fois, chaque jour, certains jours, chaque mois).',   # 5.6.52
    'heure_routine_invalide': 'Heure invalide : indiquez HH:MM.',   # 5.6.52
    'jours_routine_invalides': 'Cochez au moins un jour de la semaine.',   # 5.6.52
    'jour_du_mois_invalide': 'Jour du mois invalide (1 à 31, ou dernier jour).',   # 5.6.52
    'date_routine_invalide': 'Date invalide : indiquez une date à venir.',   # 5.6.52
    'routine_historique_desactivable': 'Les routines historiques (briefing, tri, bilan) ne se suppriment pas : désactivez-les.',   # 5.6.52
    'occurrence_absente': 'Passage de routine introuvable.',   # 5.6.52
    'routine_arretee': 'La routine a été désactivée ou modifiée pendant son exécution : le passage s’est arrêté proprement.',   # 5.6.52
    'remplacee_par_nouvelle_version': 'Passage annulé : la routine a été modifiée avant son exécution.',   # 5.6.52
    'routine_supprimee': 'Passage annulé : la routine a été supprimée.',   # 5.6.52
    'pause_au_dela_du_passage': 'Passage non exécuté : la pause a duré au-delà de l’horaire suivant.',   # 5.6.52
    'source_a_recontroler': 'La source de cette proposition a changé : contrôlez-la, puis cochez « sources vérifiées » pour l’accepter.',   # 5.6.52
    'source_retiree': 'La source de cette proposition a été retirée du dossier.',   # 5.6.52
    'sources_modifiees_a_recontroler': 'Des sources ont changé depuis l’acceptation : les propositions concernées sont à revoir.',   # 5.6.52
    'connexion_absente': 'Connexion introuvable.',   # 5.6.52
    'fournisseur_inconnu': 'Fournisseur inconnu.',   # 5.6.52
    'environnement_invalide': 'Environnement inconnu (bac à sable ou production).',   # 5.6.52
    'parametre_connexion_invalide': 'Paramètre de connexion invalide.',   # 5.6.52
    'connexion_a_autoriser': 'Connexion à autoriser : utilisez « Connecter mon compte » dans Paramètres › Connexions.',   # 5.6.52
    'oauth_non_prevu': 'Ce fournisseur ne s’autorise pas par compte : renseignez sa clé d’API.',   # 5.6.52
    'identifiant_application_requis': 'Renseignez l’identifiant d’application fourni par le service.',   # 5.6.52
    'etat_oauth_invalide': 'Autorisation expirée ou déjà utilisée : recommencez depuis Paramètres › Connexions.',   # 5.6.52
    'autorisation_refusee': 'Le service a refusé l’autorisation : rien n’a été enregistré.',   # 5.6.52
    'adresse_retour_invalide': 'Adresse de retour invalide : elle doit être en HTTPS sur l’adresse publique du moteur.',   # 5.6.52
    'outil_inconnu': 'Outil de connexion inconnu.',   # 5.6.52
    'outil_a_effet_externe_preparer_une_operation': 'Cet outil agit chez le fournisseur : préparez une opération, qui sera validée avant envoi.',   # 5.6.52
    'ia_externe_non_autorisee': 'L’envoi de données à une IA externe n’est pas autorisé pour cette connexion.',   # 5.6.52
    'aucune_connexion_verifiee_pour_cet_outil': 'Aucune connexion vérifiée et active ne propose cet outil.',   # 5.6.52
    'document_pdf_requis': 'Un document PDF du dossier est requis.',   # 5.6.52
    'operation_absente': 'Opération introuvable.',   # 5.6.52
    'capacite_desactivee': 'Cette capacité est désactivée pour la connexion : activez-la dans Paramètres › Connexions.',   # 5.6.52
    'document_modifie_depuis_validation': 'Le document a changé depuis sa préparation : préparez une nouvelle opération.',   # 5.6.52
    'operation_deja_transmise': 'Opération déjà transmise : aucun second envoi.',   # 5.6.52
    'objet_requis': 'Indiquez l’objet.',   # 5.6.52
    'signataire_incomplet': 'Signataire incomplet : prénom, nom et adresse électronique.',   # 5.6.52
    'destinataire_incomplet': 'Destinataire incomplet : nom et adresse électronique.',   # 5.6.52
    'adresse_incomplete': 'Adresse postale incomplète.',   # 5.6.52
    'capacite_non_codee': 'Cette capacité n’est pas encore disponible pour ce fournisseur.',   # 5.6.52
    'test_non_disponible': 'Test de connexion indisponible pour ce fournisseur.',   # 5.6.52
    'reponse_fournisseur_invalide': 'Réponse du fournisseur illisible : l’opération est à vérifier chez le fournisseur.',   # 5.6.52
    'jeton_fournisseur_invalide': 'Jeton refusé par le fournisseur : reconnectez le compte.',   # 5.6.52
    'societe_incorrecte': 'Identifiant de société inconnu chez ce fournisseur.',   # 5.6.52
    'compte_docusign_introuvable': 'Compte DocuSign introuvable pour cet utilisateur.',   # 5.6.52
    'compte_b2brouter_introuvable': 'Compte B2Brouter introuvable : vérifiez l’identifiant de compte.',   # 5.6.52
    'signature_non_terminee': 'Signature non terminée : le document signé n’est pas encore disponible.',   # 5.6.52
    'dossier_onedrive_non_choisi': 'Choisissez d’abord un dossier OneDrive.',   # 5.6.52
    'dossier_drive_non_choisi': 'Choisissez d’abord un dossier Google Drive.',   # 5.6.52
    'dossier_onedrive_requis': 'Indiquez le dossier OneDrive autorisé, ou décochez « Lire le dossier OneDrive choisi » : sans dossier, aucun fichier ne peut être lu.',   # 5.6.122
    'dossier_drive_requis': 'Indiquez l’identifiant du dossier Drive autorisé, ou décochez « Lister le dossier Drive choisi » : sans dossier, aucun fichier ne peut être lu.',   # 5.6.122
    'identifiant_decision_requis': 'Indiquez l’identifiant de la décision.',   # 5.6.52
    'lecture_test_sans_resultat': 'Le test a répondu sans résultat : vérifiez les droits du compte.',   # 5.6.52
    'compte_a_revalider': 'Le compte du service a changé depuis la préparation : relisez l’opération sur le compte actuel (« Préparer à nouveau »).',   # 5.6.53
    'connexion_personnelle_non_deleguee': 'Cette opération utilise la connexion personnelle d’un autre compte, sans délégation : elle ne peut pas être validée par vous.',   # 5.6.53
    'connexions_personnelles_desactivees': 'Les connexions personnelles sont désactivées par l’administrateur du cabinet.',   # 5.6.53
    'fiche_modifiee_depuis_affichage': 'La fiche a changé depuis son affichage : rechargez la page et relisez-la avant de valider.',   # 5.6.53
    'identifiant_requete_invalide': 'Identifiant de demande invalide : rechargez la page.',   # 5.6.53
    'apercu_seulement_avant_emission': 'Une facture non émise n’existe qu’en aperçu : approuvez-la puis émettez-la.',   # 5.6.53
    'approbation_requise_ou_perimee': 'Le document doit être approuvé dans sa version actuelle (toute modification annule l’approbation).',   # 5.6.53
    'aucun_temps_a_facturer': 'Aucun temps validé à facturer : tous sont déjà facturés ou réservés dans un autre brouillon.',   # 5.6.53
    'aucun_trajet_configure': 'Aucun trajet de facturation électronique n’est configuré (Facturation › Réglages).',   # 5.6.53
    'autorite_facturation_invalide': 'Outil de numérotation inconnu.',   # 5.6.53
    'avoir_superieur_a_la_facture': 'L’avoir ne peut pas dépasser la facture qu’il corrige.',   # 5.6.53
    'avoir_sur_facture_emise_seulement': 'Un avoir se prépare depuis une facture émise.',   # 5.6.53
    'bibliotheque_illisible': 'Bibliothèque illisible : fichier JSON au format Honorium attendu.',   # 5.6.53
    'controles_structure_en_echec': 'Les contrôles de la facture structurée ont échoué : corrigez avant toute transmission.',   # 5.6.53
    'convention_requise_pour_provision': 'Une facture de provision s’appuie sur une convention approuvée ou signée.',   # 5.6.53
    'convention_requise_pour_solde': 'Une facture de solde s’appuie sur une convention approuvée ou signée.',   # 5.6.53
    'delai_paiement_invalide': 'Délai de paiement invalide (60 jours au plus entre professionnels).',   # 5.6.53
    'diligence_deja_facturee_invoice_ninja': 'Ce temps a déjà été facturé dans Invoice Ninja.',   # 5.6.53
    'diligence_deja_reservee': 'Cette diligence est déjà réservée dans un autre brouillon ou une autre facture.',   # 5.6.53
    'diligences_invalides': 'Liste de diligences invalide.',   # 5.6.53
    'document_a_completer': 'Le document a des points bloquants : complétez-le (voir les contrôles) avant de l’approuver ou de l’émettre.',   # 5.6.53
    'document_emis_non_modifiable': 'Document émis : il ne se modifie plus ; une correction passe par un avoir.',   # 5.6.53
    'document_financier_absent': 'Document de facturation introuvable.',   # 5.6.53
    'emission_reservee_aux_factures': 'Seules les factures et les avoirs s’émettent avec un numéro fiscal.',   # 5.6.53
    'estimation_a_retenir': 'Retenez d’abord un montant pour l’estimation avant de préparer la convention.',   # 5.6.53
    'estimation_absente': 'Estimation introuvable pour ce dossier.',   # 5.6.53
    'etat_document_invalide': 'État inconnu pour ce document.',   # 5.6.53
    'facturx_requis_pour_la_transmission': 'La transmission demande une facture Factur-X (PDF/A-3 avec XML) : LibreOffice est nécessaire pour la produire.',   # 5.6.53
    'fichier_illisible': 'Fichier illisible.',   # 5.6.53
    'forfait_zero_sans_gratuite': 'Un forfait de 0 € doit être déclaré comme « mission gratuite ou remise totale », avec son motif.',   # 5.6.53
    'iban_invalide': 'IBAN invalide : longueur du pays ou clé de contrôle incorrecte.',   # 5.6.53, 5.6.56 (clé MOD 97)
    'facture_modifiee_depuis_validation': 'Ce document a été modifié ou abandonné depuis votre validation : ouvrez la version actuelle.',   # 5.6.56
    'avoir_superieur_au_restant': 'Les avoirs déjà émis et celui-ci dépasseraient la facture d’origine : réduisez cet avoir.',   # 5.6.56
    'reference_reglement_deja_utilisee': 'Cette référence correspond déjà à un règlement d’un autre montant, d’une autre date ou d’un autre moyen : vérifiez avant de corriger.',   # 5.6.56
    'date_invalide': 'Date invalide : indiquez une date qui existe au calendrier (AAAA-MM-JJ).',   # 5.6.56
    'publication_non_verifiee': 'Le fichier déposé n’a pas pu être relu à l’identique : nouvel essai possible.',   # 5.6.56
    'contact_absent': 'Ce contact n’existe pas.',   # 5.6.56
    'libelle_ligne_requis': 'Chaque ligne doit avoir un libellé.',   # 5.6.53
    'lignes_invalides': 'Lignes du document invalides.',   # 5.6.53
    'logo_illisible': 'Image du logo illisible.',   # 5.6.53
    'logo_png_ou_jpeg_requis': 'Logo au format PNG ou JPEG seulement (un SVG peut contenir du script).',   # 5.6.53
    'logo_trop_lourd': 'Logo trop lourd (1 Mo au plus).',   # 5.6.53
    'modele_absent': 'Modèle introuvable.',   # 5.6.53
    'modele_avec_macros_refuse': 'Modèle refusé : il contient des macros.',   # 5.6.53
    'modele_honoraires_inconnu': 'Modèle de dossier inconnu dans la bibliothèque des diligences.',   # 5.6.53
    'modele_liens_externes_refuses': 'Modèle refusé : il référence des ressources externes.',   # 5.6.53
    'modele_objets_incorpores_refuses': 'Modèle refusé : il contient des objets incorporés.',   # 5.6.53
    'modele_trop_lourd': 'Modèle trop lourd (5 Mo au plus).',   # 5.6.53
    'modele_word_requis': 'Un vrai fichier Word (.docx) est attendu.',   # 5.6.53
    'motif_avoir_requis': 'Indiquez le motif de l’avoir.',   # 5.6.53
    'motif_gratuite_requis': 'Indiquez le motif de la gratuité ou de la remise totale.',   # 5.6.53
    'nature_ligne_invalide': 'Nature de ligne inconnue (honoraires, frais refacturés ou débours).',   # 5.6.53
    'niveau_invalide': 'Niveau de complexité inconnu.',   # 5.6.53
    'numerotation_concurrente': 'Une autre émission a eu lieu au même instant : réessayez (aucun numéro n’a été perdu ni doublé).',   # 5.6.53
    'numerotation_par_outil_de_reference': 'La numérotation relève de l’outil de référence choisi (Invoice Ninja ou Pennylane) : AxiorHub ne délivre pas de second numéro.',   # 5.6.53
    'numerotation_unique_plusieurs_postes': 'Plusieurs postes synchronisés : la numérotation des factures relève de l’outil de facturation en ligne (Invoice Ninja ou équivalent). Choisissez-le comme autorité de numérotation ; AxiorHub ne délivre pas de numéro local.',   # 5.6.120 (lot PV2)
    'pdf_a_indisponible': 'Conversion PDF/A indisponible (LibreOffice) : les fichiers Word et XML restent produits.',   # 5.6.53
    'pdf_non_modifiable': 'Le PDF produit ne permet pas d’y joindre le XML sans réécriture : facture non Factur-X.',   # 5.6.53
    'preuve_accord_requise': 'Indiquez la preuve de l’accord (document signé ou courriel d’accord confirmé par vous).',   # 5.6.53
    'qualite_client_invalide': 'Qualité du client inconnue (professionnel, particulier ou organisme public).',   # 5.6.53
    'regime_tva_invalide': 'Régime de TVA inconnu (TVA française ou franchise en base choisie).',   # 5.6.53
    'reglement_sur_facture_emise_seulement': 'Un règlement s’enregistre sur une facture émise.',   # 5.6.53
    'siren_invalide': 'SIREN invalide (9 chiffres).',   # 5.6.53
    'siren_particulier_refuse': 'Un particulier n’a pas de SIREN : aucun identifiant n’est fabriqué.',   # 5.6.53
    'siret_invalide': 'SIRET invalide (14 chiffres).',   # 5.6.53
    'statut_diligence_invalide': 'Statut de diligence inconnu (inclus, option, exclu).',   # 5.6.53
    'trajet_facturation_invalide': 'Trajet de facturation électronique inconnu.',   # 5.6.53
    'trajet_non_qualifie': 'Ce trajet n’est pas encore qualifié (format et routage à valider avec la plateforme) : transmission bloquée.',   # 5.6.53
    'transmission_apres_emission': 'La transmission porte sur une facture émise.',   # 5.6.53
    'type_document_financier_invalide': 'Type de document inconnu.',   # 5.6.53
    'relance_identique_refusee': 'Ce travail a échoué sur une erreur qu’un nouvel essai identique ne corrige pas : corrigez la cause puis relancez-le vous-même.',   # 5.6.89
    'brouillon_source_absent': 'Le brouillon de cette note n’est plus dans la messagerie et son fichier n’a pas été retrouvé : vérifiez le dossier avant de la refaire.',   # 5.6.89
    'note_non_verifiee_apres_depot': 'Le fichier de la note n’a pas pu être relu après son dépôt : le brouillon reste dans la messagerie.',   # 5.6.89
    'observation_evenement_different': 'Le document a envoyé deux observations différentes sous le même numéro : la deuxième est refusée, le document est relu.',   # 5.6.89
    'type_facture_invalide': 'Type de facture inconnu.',   # 5.6.53
    'type_modele_invalide': 'Type de modèle inconnu ou ne correspondant pas au document.',   # 5.6.53
    'unite_ligne_invalide': 'Unité inconnue (forfait, heure, unité).',   # 5.6.53
    'xml_joint_illisible': 'Le XML joint au PDF ne se relit pas à l’identique : facture non Factur-X.',   # 5.6.53
    # 5.6.35 : contrat /integration/v1 (application Nextcloud)
    'operation_non_signee': 'La requête ne correspond pas à l’opération autorisée par Nextcloud : elle est refusée.',
    'contexte_sans_fuseau': 'Contexte Nextcloud invalide : l’expiration doit comporter un fuseau horaire.',
    'requete_invalide': 'Requête de l’application Nextcloud mal formée : elle est refusée sans effet.',
    'secret_integration_trop_court': 'Le secret partagé avec Nextcloud doit compter au moins 8 caractères (32 aléatoires recommandés).',
    'liste_reservee_administrateur': 'La liste des dossiers du moteur est réservée à l’administrateur Nextcloud.',
    'manifeste_absent_ou_hors_perimetre': 'Sélection de pièces introuvable ou établie pour un autre utilisateur ou un autre dossier.',
    'manifeste_perime': 'Sélection de pièces trop ancienne : choisissez de nouveau les pièces.',
    'aucune_piece_selectionnee_lisible': 'Aucune des pièces choisies n’est lisible dans l’index du dossier : actualisez le dossier ou changez la sélection.',
    'manifeste_non_applicable': 'Une recherche juridique ne porte pas sur une sélection de pièces.',
    'cle_idempotence_deja_utilisee': 'Cette demande porte la clé d’une demande différente : relancez-la depuis l’écran.',
    'cle_idempotence_invalide': 'Numéro de commande illisible : rechargez la page puis réessayez (votre texte est conservé sur ce poste).',   # 5.6.118 (lot F)
    'enregistrement_en_cours': 'Un enregistrement de ce texte est déjà en cours : il sera repris dans quelques secondes.',   # 5.6.118 (lot F)
    'version_produite_introuvable': 'La version de fiche produite par ce travail est introuvable.',
    'commentaire_invalide': 'Commentaire trop long.',
    'correction_a_preciser': 'Précisez la correction demandée.',
    'piece_absente_de_l_index_du_dossier': 'Pièce absente de l’index du dossier côté moteur.',
    'reservation_sans_travail': 'La demande n’a pas pu être mise en file : relancez-la.',
    'requete_rejouee': 'Requête déjà reçue (protection contre le rejeu).',
    'contexte_expire': 'Requête expirée : réessayez.',
    'signature_invalide': 'Signature de la requête invalide.',
    'resultat_indisponible': 'Le résultat n’est pas encore disponible.',
    'resultat_modifie_depuis_lecture': 'Le résultat a changé depuis votre lecture : rechargez-le avant d’approuver.',
}


FIELDS_5653 = {'montant': 'montant', 'forfait': 'forfait', 'taux_horaire': 'taux horaire', 'quantite': 'quantité', 'prix_unitaire': 'prix unitaire', 'duree': 'durée', 'montant_retenu': 'montant retenu', 'provision': 'provision', 'delai': 'délai', 'taux_tva': 'taux de TVA', 'part_gain': 'part du gain', 'reduction': 'réduction', 'charges': 'charges', 'revenu': 'revenu', 'cotisations': 'cotisations', 'heures_facturables': 'heures facturables', 'majoration': 'majoration', 'cout_horaire': 'coût horaire'}


DICTEE56110 = frozenset(('dictee_poste_format_non_wav', 'dictee_wav_invalide', 'dictee_wav_format_refuse', 'dictee_trop_longue',
                         'dictee_poste_delai_depasse', 'composant_microsoft_absent', 'modele_illisible', 'bibliotheque_systeme_absente',
                         'moteur_en_echec', 'dictee_poste_sortie_absente', 'modele_empreinte_incorrecte', 'moteur_absent', 'modele_non_installe', 'telechargement_en_cours',
                         'espace_insuffisant'))


def explain(code, detail=None):
    """Message propre à la cause (étape, service, statut) ; à défaut, le message générique historique."""
    d = detail or {}
    code = str(code or '')
    st, svc = d.get('stage', ''), d.get('service', '')
    where = (' — étape : %s' % STAGES.get(st, st)) if st else ''
    ref = (' (réf. %s)' % d['correlation_id']) if d.get('correlation_id') else ''
    if code == 'regles_francaises_non_applicables':   # 5.6.120 (lot QB) : moteur français refusé pour un dossier d'un autre droit
        from .delais_qc56120 import MESSAGES as _messages_qb
        return _messages_qb[code] + ref
    if code.startswith(('compte_', 'identite_')) or code == 'selection_de_comptes_invalide':   # 5.6.129 (lot B) : comptes et identités de messagerie
        from .comptes56129 import MESSAGES as _m129
        if code in _m129:
            return _m129[code] + ref
    if code.startswith('fils134_'):   # 5.6.134 : discussions rangées dans PostgreSQL
        from .fils134 import MESSAGES as _m134
        if code in _m134:
            return _m134[code] + ref
    if code.startswith('controle_envoi_'):   # 5.6.122 (HV7) : « Vérifier avant remise » (prestataires, signatures, espace client)
        from .controle_envoi56122 import MESSAGES as _m122hv7
        if code in _m122hv7:
            return _m122hv7[code] + ref
    if code.startswith(('piece_', 'releve56121_', 'masquer56121_')):   # 5.6.121 (lots PS et MP) : pièces bloquées, relevé « ce qui part », page « Masquer une pièce »
        from .pieces56121 import MESSAGES as _m121p
        from .releve56121 import MESSAGES as _m121r
        from .masquer56121 import MESSAGES as _m121m
        for _table121 in (_m121p, _m121r, _m121m):
            if code in _table121:
                return _table121[code] + ref
    if code == 'demonstration_hors_ligne':   # 5.6.107 (lot M) : mode Démo, aucune connexion extérieure
        from .demo56107 import MESSAGES as _messages107
        return _messages107[code]
    if 'essais_restants56111' in d:   # 5.6.111 (lot C, C03) : code faux d'une confirmation bornée, avec le nombre d'essais restants
        from .confirmations56111 import expliquer as _expliquer56111
        return _expliquer56111(code, d) + ref
    if code.startswith('fidei56120_'):   # 5.6.120 (lot QC) : relevé du fidéicommis (messages avec le solde ou le reste dû)
        from .fideicommis56120 import MESSAGES as _messages_fidei, message as _message_fidei
        if code in _messages_fidei:
            return _message_fidei(code, d) + ref
    if code.startswith(('ot56121_', 'ag56121_')):   # 5.6.121 (lots OT et AG) : registre des outils de l'IA, plan visible, agents créés en une phrase
        from .outils56121 import MESSAGES as _m121ot
        from .agents56121 import MESSAGES as _m121ag
        for _table121 in (_m121ot, _m121ag):
            if code in _table121:
                return _table121[code] + ref
    if code.startswith('relance124_'):   # 5.6.124 (lot 8) : « Relancer avec une autre IA »
        from .quelle_ia56124 import MESSAGES as _m124q
        if code in _m124q:
            return _m124q[code] + ref
    if code.startswith('collab56121_'):   # 5.6.121 (lot CO) : validation avant envoi au client, verrous de coédition, charge et réaffectation
        from .collab56121 import MESSAGES as _m121co
        if code in _m121co:
            return _m121co[code] + ref
    if code.startswith('fa56121_'):   # 5.6.121 (lot FA) : facturation proposée, barème des diligences, relances graduées, relevés bancaires
        from .facturation56121 import MESSAGES as _messages_fa
        from .banque56121 import MESSAGES as _messages_banque
        if code in _messages_fa or code in _messages_banque:
            return {**_messages_fa, **_messages_banque}[code] + ref
    if code.startswith('taxes56120_'):   # 5.6.120 (lot QC) : taux de taxes datés, province du client
        from .taxes_ca56120 import MESSAGES as _messages_taxes
        if code in _messages_taxes:
            return _messages_taxes[code] + ref
    if code.startswith('fp121_'):   # 5.6.121 (lot PF) : taxe d'un cabinet d'un autre droit (régime « sans module fiscal vérifié »)
        from .fiscal_pack56121 import MESSAGES as _messages_pf
        if code in _messages_pf:
            return _messages_pf[code] + ref
    if code.startswith('messagerie56120_'):   # 5.6.120 (lot S2) : messagerie Microsoft par jeton (XOAUTH2)
        from .messagerie_microsoft56120 import MESSAGES as _messages120
        if code in _messages120:
            return _messages120[code] + ref
    if code in DICTEE56110:   # 5.6.110 (lot D) : dictée sur ce poste (moteur, modèle, enregistrement WAV)
        from .dictee56110 import MESSAGES as _messages110
        return _messages110[code] + ref
    if d.get('choix_fixe56109') or code.startswith('choix_modele_'):   # 5.6.109 (lot T) : modèle fixé dans Paramètres : la fonction et le modèle sont nommés
        from .choix_modele56109 import MESSAGES as _m56109, expliquer_echec
        return (expliquer_echec(code, d) if d.get('fonction') else _m56109.get(code, code)) + ref
    if code in ('modele_absent_du_catalogue', 'modele_inconnu_du_fournisseur', 'parametre_refuse_par_fournisseur', 'echantillonnage_refuse_par_fournisseur',
                'requete_refusee_par_fournisseur') or (
            code == 'modele_ou_route_fournisseur_absent' and 'proposes' in d):   # 5.6.109 (lot E) : catalogue de la clé, refus lisible du fournisseur
        from .modeles_catalogue56109 import expliquer
        return expliquer(code, d) + ref
    if code == 'modele_ollama_absent':
        return 'Le modèle choisi n’est pas installé sur le moteur Ollama : installez-le ou choisissez un modèle présent (Paramètres › IA). Les dossiers ne sont pas en cause.' + ref
    if code in ('moteur_ollama_injoignable', 'fournisseur_ia_injoignable'):
        return 'Le moteur d’IA ne répond pas : vérifiez qu’Ollama est démarré et que son adresse est correcte (Paramètres › IA › Tester). Aucune pièce n’est perdue ; le travail pourra reprendre.' + ref
    if code == 'contexte_ia_insuffisant':
        from .depassement56127 import explication as _cp127   # 5.6.127 (lot CP) : solutions proposées (poste puissant, IA externe en second choix, découper)
        return 'Le dossier dépasse la fenêtre du modèle même après compression : le travail se poursuit par étapes (relevés des pièces) ; relancez une fois les relevés terminés.' + _cp127() + ref
    if code in ('index_documents_indisponible', 'index_documents_verrouille'):
        return 'Incident de l’index des pièces (base locale indisponible ou occupée) : ce n’est pas un dossier vide. Réessayez dans quelques minutes ; si l’incident persiste, consultez État du logiciel.' + ref
    if code == 'http_404':
        if svc == 'stockage_local' or d.get('cause') == 'fichier_local_absent':
            return 'Fichier introuvable dans le dossier de travail local : il a été déplacé, renommé ou supprimé%s. Réindexez le dossier.%s' % (where, ref)
        if st in ('modele_show', 'generation') or svc == 'ollama':
            return 'Le moteur d’IA a répondu « introuvable » (404)%s : l’adresse configurée ne correspond pas à un serveur Ollama ou le modèle a été retiré. Vérifiez Paramètres › IA › Tester.%s' % (where, ref)
        if st == 'lecture_fichier':
            return 'Une pièce a été déplacée ou supprimée sur Nextcloud pendant la lecture (404)%s : réindexez le dossier puis relancez.%s' % (where, ref)
        if st == 'inventaire':
            return 'Le dossier du cabinet est introuvable sur Nextcloud (404)%s : il a pu être renommé ou déplacé. Vérifiez son emplacement dans le registre des dossiers ; rien n’a été effacé.%s' % (where, ref)
        if st in ('enregistrement', 'publication'):
            return 'Le dossier de destination est introuvable (404)%s : le résultat n’a pas été publié ; la version précédente reste valable.%s' % (where, ref)
    if code == 'http_403':
        return 'Accès refusé (403)%s : le compte utilisé par le moteur n’a pas le droit nécessaire sur %s.%s' % (where, SERVICES.get(svc, svc or 'ce service'), ref)
    if code == 'http_401':
        return 'Identifiants refusés (401)%s par %s : renouvelez le mot de passe d’application ou le jeton.%s' % (where, SERVICES.get(svc, svc or 'le service'), ref)
    if code in ('delai_http_depasse', 'generation_ia_delai_depasse'):
        return 'Délai dépassé%s : le service n’a pas répondu à temps ; le travail peut être repris.%s' % (where, ref)
    if code.startswith('reglage_hors_plage_'):
        return 'Valeur hors de la plage autorisée pour %s.' % code[len('reglage_hors_plage_'):]
    m53 = re.fullmatch(r'([a-z_]+)_(invalide|requis)', code)
    if m53 and code not in MESSAGES and m53.group(1) in FIELDS_5653:   # 5.6.53 : nombres et montants contrôlés
        return ('Valeur invalide : %s (nombre positif attendu).' if m53.group(2) == 'invalide' else 'Information requise : %s.') % FIELDS_5653[m53.group(1)]
    if code.startswith('ar24_'):
        return 'AR24 a refusé la demande (%s) : vérifiez le compte et le destinataire.%s' % (code[5:], ref)   # 5.6.52
    if code in MESSAGES:
        return MESSAGES[code] + (where + ref if (where or ref) else '')
    from .web440 import human
    base = human(code)
    if base == code.replace('_', ' '):   # 5.6.116 (E6) : lecture des courriels (IMAP, lecteur, pièces) en français clair, jamais le code brut
        from .lecture56116 import expliquer as _expliquer56116
        base = _expliquer56116(code) or base
    return base + (where + ref if (where or ref) else '')


def public(detail):
    """Détail affichable (section technique repliée) : aucune donnée confidentielle n'y figure par construction."""
    keep = ('service', 'operation', 'stage', 'remote_status', 'retryable', 'correlation_id', 'resource', 'cause', 'provider_error',
            'retry_after')   # 5.6.94 (F01) : délai demandé par le serveur, en secondes
    return {k: detail[k] for k in keep if k in detail}


def safe_text(text):
    """Dernier filet : retire d'un texte d'erreur tout ce qui ressemble à un secret (jeton, mot de passe, URL signée)."""
    t = re.sub(r'(?i)(authorization|bearer|token|password|passwd|secret|signature|sig)=?[:\s]*[A-Za-z0-9._~+/=-]{6,}', r'\1=***', str(text or ''))
    return re.sub(r'https?://[^\s]*[?&][^\s]*', lambda m: anonymize(m.group(0)), t)


# 5.6.117 (lot A) : Infogreffe, veille BODACC et contrôle des parties (textes en français, sans code interne ni adresse)
MESSAGES.update({
    'cle_refusee': 'Le service refuse la clé : vérifiez-la dans Paramètres › Connexions API.',
    'credits_insuffisants': 'Crédits insuffisants sur le compte du service (Infogreffe : datainfogreffe.fr), puis relancez.',
    'siren_non_trouve': 'Le registre ne connaît pas ce SIREN.',
    'quota_atteint': 'Quota du service atteint : réessayez plus tard.',
    'cle_infogreffe_absente': 'Aucune clé Infogreffe pour ce mode : saisissez la clé de test ou de production dans Paramètres › Connexions API.',
    'essai_production_payant': 'En production, chaque lecture Infogreffe consomme un crédit : faites l’essai en mode Test ; la première vraie fiche se lit depuis « Vérifier les parties ».',
    'lecture_infogreffe_non_confirmee': 'Réponse d’Infogreffe perdue : la lecture a pu consommer un crédit. Elle n’est pas relancée d’office.',
    'lecture_infogreffe_en_cours': 'Cette fiche Infogreffe est déjà en cours de lecture.',
    'schema_infogreffe_a_qualifier': 'Réponse d’Infogreffe dans une forme inattendue : rien n’est repris.',
    'code_insee_invalide': 'Code INSEE invalide : cinq caractères (2A ou 2B pour la Corse).',
    'donnees_greffes_reservees': 'Le portail open data ne montre ce jeu qu’aux comptes connectés : ajoutez la clé du portail dans la connexion « Greffes ».',
    'connexion_infogreffe_absente': 'Connexion Infogreffe « Identité des entreprises » non réglée : Paramètres › Connexions API.',
    'bail_veille_en_cours': 'Le poste désigné exécute encore la veille des sociétés : la reprise n’est possible qu’après expiration de son bail.',
    'controle_parties_introuvable': 'Contrôle des parties introuvable pour ce dossier.',
    'selection_parties_invalide': 'Choisissez au moins une partie du dossier (quarante au plus).',
    'source_registre_invalide': 'Choisissez au moins une source.',
    'accord_requis': 'Cochez l’accord pour lancer les lectures affichées.',
    'donnees_de_test': 'Données de test : elles ne peuvent confirmer aucune partie réelle.',
    'acte_verrouille': 'Cette partie figure dans un acte signé ou transmis : seule une proposition de correction est possible.',
})
MESSAGES.setdefault('moteur_piper_absent', 'Le moteur des voix naturelles (Piper) n’est pas présent sur cette installation : la voix par défaut est utilisée.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('voix_non_installee', 'Cette voix n’est pas installée sur ce serveur : l’administrateur l’installe dans Paramètres › Voix.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('voix_deja_installees', 'Toutes les voix demandées sont déjà installées.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('installation_voix_en_cours', 'Un téléchargement de voix est déjà en cours : attendez qu’il se termine.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('empreinte_voix_differente', 'Le fichier de voix reçu ne correspond pas à la version contrôlée : il n’a pas été gardé.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('redirection_refusee', 'Le téléchargement a été redirigé hors du dépôt officiel : il a été refusé.')   # 5.6.118 (lot N2)
MESSAGES.setdefault('voix_inconnue', 'Voix inconnue.')   # 5.6.118 (lot N2)
# 5.6.120 (lot QD, Q7) : Loi 25 — cabinet québécois (évaluation des facteurs relatifs à la vie privée, flux examinés, ententes écrites)
from .loi25_56120 import MESSAGES as _MESSAGES_LOI25   # noqa: E402
for _code25 in ('loi25_efvp_requise', 'loi25_flux_non_examine', 'loi25_efvp_non_signee', 'loi25_usage_non_couvert', 'loi25_entente_requise'):
    MESSAGES.setdefault(_code25, _MESSAGES_LOI25[_code25])
MESSAGES.setdefault('cle_canlii_absente', 'Aucune clé CanLII n’est enregistrée : aucune recherche n’est faite sur CanLII (liens seulement).')   # 5.6.120 (lot QD, Q5)
# 5.6.122 (lot CJ5, § 39) : textes à date, prix, registres étrangers, sortie de la revue, accord d'envoi, règles du cabinet
MESSAGES.setdefault('regle_depuis_message_externe', 'Une règle du cabinet ne s’apprend jamais d’un message reçu (cocontractant, adversaire) : '
                    'rédigez-la vous-même dans le playbook.')
MESSAGES.setdefault('apercu_d_une_autre_personne', 'Cet aperçu d’envoi a été ouvert par une autre personne : ouvrez votre propre aperçu avant de confirmer.')
MESSAGES.setdefault('donnee_interne_dans_le_message', 'Le projet reprend une donnée interne (seuil, motif, repli ou note) : rien n’a été déposé. '
                    'Corrigez la proposition avant de reporter.')
# 5.6.122 (lot IE) : niveau de confidentialité de la demande et niveau admis par le fournisseur
MESSAGES.setdefault('confidentialite_niveau_insuffisant',
                    'Certaines informations confidentielles sont indispensables à l’analyse demandée, et le fournisseur choisi ne présente pas les garanties '
                    'réglées pour ce niveau de confidentialité : rien n’a été transmis. Vous pouvez utiliser une IA locale, choisir un fournisseur '
                    'professionnel autorisé (Paramètres › Intelligence artificielle › Confidentialité et secret professionnel), consulter et modifier '
                    'les informations à transmettre, poursuivre avec une analyse juridique générale (demande sans le dossier) ou, à titre exceptionnel '
                    'et sous votre responsabilité, « Confier quand même ».')
MESSAGES.setdefault('derogation_reservee_avocat', 'Votre compte ne permet pas de confier une demande au-delà du niveau admis.')
MESSAGES.setdefault('derogation_sans_refus', 'Aucune demande refusée récemment : rien à confier.')
MESSAGES.setdefault('derogation_engagement_requis', 'Confirmez l’engagement affiché pour confier la demande sous votre responsabilité.')
MESSAGES.setdefault('releve_duree_requise', 'Indiquez une durée de conservation du texte, entre 1 et 3650 jours.')
MESSAGES.update({   # 5.6.122 (HV7) : « Vérifier avant remise »
    'controle_envoi_a_valider': 'Vérifiez avant remise : des points sont à confirmer avant que ce message parte.',
    'controle_envoi_a_revalider': 'Le message ou ses pièces ont changé depuis votre vérification : vérifiez de nouveau avant remise.',
    'controle_envoi_perime': 'Le contenu a changé pendant la vérification : relancez « Vérifier avant remise ».',
    'controle_envoi_acquittement': 'Cochez chaque point bloquant ou à confirmer avant de valider.',
    'controle_envoi_source': 'Rien à vérifier : enregistrez d’abord le brouillon.',
})

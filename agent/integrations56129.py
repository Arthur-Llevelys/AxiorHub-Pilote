"""5.6.129 (lot IN) : s'intégrer à l'existant — logiciels de gestion de cabinet (IN1) et IA juridiques du cabinet (IN2).

**IN1 — Secib, Septeo, Jurisoft : export et import.** Recherche du 22 décembre 2026, sur les seules sources publiques des éditeurs
(``LOGICIELS``) : aucun éditeur ne publie de format de reprise (fichier, colonnes, séparateur, encodage). AxiorHub n'invente donc aucun
format « Secib » ou « Septeo » : l'export retombe sur un **CSV générique documenté** (``COLONNES``, ``FORMAT_CSV``, ``docs/INTEGRATIONS.md``)
que le cabinet adapte au modèle de reprise que lui remettra l'éditeur ; ce qui n'a pas pu être confirmé reste marqué « [à vérifier] ».
- jamais de migration imposée : export et import sont des gestes de l'administrateur ;
- l'import montre d'abord un **aperçu** (lignes reconnues, doublons, conflits, refus) ; il n'écrit qu'après confirmation de la MÊME
  personne, sur un aperçu identique (empreinte) vu depuis moins de 30 minutes ; un doublon ou un conflit n'est jamais écrit ; **rien n'est
  supprimé ni remplacé** ;
- aucun second registre : l'export lit les tables existantes (dossiers ``load_matters`` et ``dossiers5697``, contacts ``crm5636``, temps
  ``time500``, factures ``fees500_invoices`` et ``b53_documents``) ; l'import écrit par les fonctions existantes (``dossiers5697.creer``,
  ``crm5636.save``, ``time500.add_manual``, ``time500.add_invoice``), avec leurs contrôles ;
- dossiers réservés exclus de l'export ; contacts reliés à un dossier masqué ou réservé exclus.

**IN2 — IA juridiques (Ordalie, Haiku, Lexis+ AI, Legora, GenIA-L, Hector).** Connecteur officiel (API ou MCP) en priorité ; à défaut,
navigateur supervisé où l'avocat s'est connecté lui-même. Décision D3 de l'avocat (22 décembre 2026) : **service par service**, seulement
après lecture du résumé des conditions d'utilisation (``SERVICES[...]['conditions']``, rédigé à partir de la page officielle) et accord
coché par l'administrateur ; l'accord porte l'empreinte du résumé lu : si le résumé change, l'accord tombe et le service redevient inactif.
Conditions introuvables : « non activable — conditions d'utilisation à lire [à vérifier] ». Conditions qui excluent l'accès par un logiciel
tiers ou une IA : navigateur supervisé non activable. Jamais de mot de passe saisi par AxiorHub, jamais de contournement de CAPTCHA, aucune
connexion automatique ; requête toujours pseudonymisée ; arrêt d'urgence du cabinet relu avant chaque préparation ; rien n'est envoyé par
ce module : il prépare (texte pseudonymisé, consignes de séance) et range le résultat rapporté dans le dossier (note « à relire »).
"""
import csv
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import io
import json
from pathlib import Path
import re
import unicodedata
import zipfile

from .common import Stop

PREFIXE = 'm56129/integrations/'
LU_LE = '22/12/2026'
A_VERIFIER = '[à vérifier]'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS integrations56129_accords(id INTEGER PRIMARY KEY AUTOINCREMENT, service TEXT NOT NULL, mode TEXT NOT NULL,
  action TEXT NOT NULL, empreinte TEXT NOT NULL DEFAULT '', version_conditions TEXT NOT NULL DEFAULT '', par TEXT NOT NULL, le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS integrations56129_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, le TEXT NOT NULL, par TEXT NOT NULL,
  action TEXT NOT NULL, cible TEXT NOT NULL DEFAULT '', details TEXT NOT NULL DEFAULT '{}');
'''
EXPORT = (('reglages', 'integrations_accords', 'integrations56129_accords', 'desk.sqlite3', None),
          ('reglages', 'integrations_journal', 'integrations56129_journal', 'desk.sqlite3', None))
ROLES_LECTURE = ('administrateur', 'avocat')
ROLES_IA = ('administrateur', 'avocat')
DOMAINES = ('dossiers', 'contacts', 'temps', 'factures')
DOSSIER_DEPOT = 'imports56129'                 # gros fichiers : déposés par l'administrateur dans ce dossier de l'état
MAX_CONTENU = 250_000                          # caractères par requête (la requête JSON est bornée à 260 000 octets)
MAX_FICHIER = 20_000_000                       # octets, fichier déposé
MAX_LIGNES = 5000
DETAIL_MAX = 200                               # lignes détaillées dans l'aperçu
APERCU_VALIDE = timedelta(minutes=30)
MAX_QUESTION = 20_000
MAX_REPONSE = 200_000
FICHIER = re.compile(r'^[A-Za-z0-9][A-Za-z0-9 ._-]{0,120}\.(?:csv|txt)$')

MESSAGES = {
    'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'introuvable': 'Action inconnue.',
    'logiciel_inconnu': 'Logiciel inconnu.', 'domaine_inconnu': 'Choisissez dossiers, contacts, temps ou factures.',
    'fichier_vide': 'Fichier vide.', 'fichier_trop_long': 'Fichier trop long : découpez-le ou déposez-le dans le dossier imports56129.',
    'fichier_illisible': 'Fichier illisible : enregistrez-le en CSV (UTF-8 de préférence).', 'fichier_absent': 'Fichier introuvable dans imports56129.',
    'entetes_inconnus': 'Aucune colonne reconnue : reprenez les noms de colonnes du modèle.',
    'apercu_requis': 'Affichez d’abord l’aperçu de ce fichier : rien n’est importé sans aperçu.',
    'apercu_change': 'Les données ont changé depuis l’aperçu : affichez un nouvel aperçu avant d’importer.',
    'service_inconnu': 'Service inconnu.', 'non_activable': 'Ce service ne peut pas être activé (voir ses conditions d’utilisation).',
    'lecture_requise': 'Cochez « J’ai lu le résumé des conditions » pour donner votre accord.',
    'conditions_changees': 'Le résumé des conditions a changé : relisez-le avant de donner votre accord.',
    'service_inactif': 'Service non activé : l’administrateur doit d’abord lire ses conditions et donner son accord.',
    'arret_urgence': 'Arrêt d’urgence enclenché : aucune séance de navigateur ne peut être préparée.',
    'question_invalide': 'Question vide ou trop longue.', 'reponse_invalide': 'Réponse vide ou trop longue.',
    'dossier_reserve': 'Dossier réservé : jamais transmis à un service externe.', 'dossier_absent': 'Dossier inconnu.',
    'pseudonymisation_impossible': 'Pseudonymisation impossible : rien n’a été préparé.',
}


# ===================================================================================================== IN1 : registre des logiciels
def _c(texte, source='', confirme=True):
    """Constat : confirmé seulement avec une source officielle de l'éditeur ; sinon affiché suivi de « [à vérifier] »."""
    return {'texte': texte, 'source': source, 'confirme': bool(confirme and source)}


FORMAT_CSV = {'encodage': 'UTF-8 avec BOM (ouvrable tel quel dans Excel)', 'separateur': 'point-virgule (;)', 'fin_de_ligne': 'CRLF',
              'dates': 'AAAA-MM-JJ (JJ/MM/AAAA accepté à l’import)', 'montants': 'euros, virgule décimale, sans symbole (1234,56)',
              'guillemets': 'doubles, seulement si nécessaire',
              'formules': 'une cellule de texte commençant par =, +, - ou @ est précédée d’une apostrophe (protection contre les formules)'}
COLONNES = {
    'dossiers': (('reference', 'Référence du dossier'), ('intitule', 'Intitulé'), ('client', 'Client'),
                 ('nature', 'conseil, contentieux ou a_qualifier'), ('statut', 'actif ou archive'), ('responsable', 'Responsable'),
                 ('juridiction', 'Juridiction'), ('rg', 'Numéro RG'), ('ouvert_le', 'Date d’ouverture')),
    'contacts': (('type', 'personne ou societe'), ('categorie', 'client, partie_adverse, confrere, juridiction, commissaire, expert, '
                 'prospect, autre'), ('nom', 'Nom ou dénomination'), ('prenom', 'Prénom'), ('societe', 'Société'), ('fonction', 'Fonction'),
                 ('courriel', 'Adresse électronique'), ('telephone', 'Téléphone'), ('adresse', 'Adresse postale'), ('siren', 'SIREN ou SIRET'),
                 ('barreau', 'Barreau'), ('notes', 'Notes')),
    'temps': (('dossier', 'Référence du dossier'), ('date', 'Date de la diligence'), ('minutes', 'Durée en minutes'),
              ('taux_horaire_ht', 'Taux horaire HT'), ('montant_ht', 'Montant HT (recalculé à l’import)'), ('libelle', 'Libellé'),
              ('personne', 'Personne'), ('origine', 'Origine (informative)')),
    'factures': (('dossier', 'Référence du dossier'), ('numero', 'Numéro de facture'), ('date', 'Date de facture'),
                 ('montant_ht', 'Montant HT'), ('montant_ttc', 'Montant TTC (informatif)'), ('etat', 'État (informatif)'),
                 ('origine', 'Origine (informative)')),
}
# Synonymes génériques reconnus à l'import (noms de colonnes courants, français ou anglais) — aucun nom de colonne propre à un éditeur.
ALIAS = {
    'dossiers': {'reference': ('reference', 'ref', 'reference_dossier', 'numero_dossier', 'n_dossier', 'code_dossier', 'dossier', 'matter',
                               'matter_id'),
                 'intitule': ('intitule', 'titre', 'libelle', 'nom_dossier', 'objet', 'title', 'name'),
                 'client': ('client', 'nom_client', 'client_name'), 'nature': ('nature', 'type', 'type_dossier'),
                 'statut': ('statut', 'etat', 'status'), 'responsable': ('responsable', 'avocat', 'avocat_responsable', 'owner'),
                 'juridiction': ('juridiction', 'tribunal', 'court'), 'rg': ('rg', 'numero_rg', 'n_rg'),
                 'ouvert_le': ('ouvert_le', 'date_ouverture', 'date_creation', 'created', 'opened')},
    'contacts': {'type': ('type', 'kind', 'nature'), 'categorie': ('categorie', 'category', 'qualite', 'role'),
                 'nom': ('nom', 'name', 'last_name', 'nom_de_famille', 'raison_sociale', 'denomination'),
                 'prenom': ('prenom', 'first_name', 'firstname'), 'societe': ('societe', 'company', 'entreprise', 'organisation'),
                 'fonction': ('fonction', 'function', 'job_title', 'poste'),
                 'courriel': ('courriel', 'email', 'e_mail', 'mail', 'adresse_email', 'adresse_electronique'),
                 'telephone': ('telephone', 'tel', 'phone', 'mobile', 'portable'), 'adresse': ('adresse', 'address', 'adresse_postale'),
                 'siren': ('siren', 'siret'), 'barreau': ('barreau', 'bar'), 'notes': ('notes', 'note', 'commentaire', 'observations')},
    'temps': {'dossier': ('dossier', 'reference', 'ref', 'reference_dossier', 'numero_dossier', 'code_dossier', 'matter'),
              'date': ('date', 'jour', 'day', 'date_diligence'), 'minutes': ('minutes', 'duree_minutes', 'duree_min'),
              'heures': ('heures', 'duree', 'duree_heures', 'hours', 'temps'), 'taux_horaire_ht': ('taux_horaire_ht', 'taux', 'taux_horaire', 'rate'),
              'montant_ht': ('montant_ht', 'montant', 'amount'), 'libelle': ('libelle', 'description', 'diligence', 'label', 'intitule'),
              'personne': ('personne', 'intervenant', 'collaborateur', 'avocat', 'author', 'utilisateur'), 'origine': ('origine', 'origin')},
    'factures': {'dossier': ('dossier', 'reference', 'ref', 'reference_dossier', 'numero_dossier', 'code_dossier', 'matter'),
                 'numero': ('numero', 'numero_facture', 'n_facture', 'facture', 'invoice', 'number'),
                 'date': ('date', 'date_facture', 'invoice_date'), 'montant_ht': ('montant_ht', 'total_ht', 'ht', 'amount_ht', 'subtotal'),
                 'montant_ttc': ('montant_ttc', 'total_ttc', 'ttc'), 'etat': ('etat', 'statut', 'status'), 'origine': ('origine', 'origin'),
                 'note': ('note', 'notes', 'commentaire')},
}
REQUIS = {'dossiers': ('reference', 'intitule'), 'contacts': ('nom',), 'temps': ('dossier', 'date'), 'factures': ('dossier', 'numero', 'date', 'montant_ht')}

SEPTEO_MCP = 'https://www.septeo.legal/fr-fr/mcp/documentation'
LOGICIELS = {
    'secib': {'nom': 'Secib (Secib néo, Secib Air)', 'editeur': 'Septeo Solutions Avocats (groupe Septeo)', 'site': 'https://www.secib.septeo.com/',
              'constats': (
                  _c('Secib est une marque de Septeo Solutions Avocats, filiale du groupe Septeo (site « Secib by Septeo »).',
                     'https://www.secib.septeo.com/'),
                  _c('Export des données financières annoncé (Secib Air) ; aucun format de fichier publié.',
                     'https://www.septeo.com/fr/offres/avocat-logiciel-gestion-cabinet-secib-air'),
                  _c('Offres : pont comptable, console d’import de frais, paramètres et exports comptables ; formats non publiés.',
                     'https://www.secib.septeo.com/tarifs/nos-offres'),
                  _c('API : offre « Secib + » et « API Secib Connect » sur devis ; l’éditeur indique qu’aucun catalogue d’API n’est public.',
                     'https://www.septeo.com/fr/offres/avocat-api-logiciel-gestion-cabinet-secib-plus'),
                  _c('Connecteur Power Platform « SECIB (Preview) » publié par l’éditeur : lecture d’une vue, déclencheur à la création d’un '
                     'dossier ; accès sur demande à l’éditeur.', 'https://learn.microsoft.com/en-us/connectors/secib/'),
                  _c('Connecteur MCP officiel « MCP Septeo Legal » : consultation en lecture seule des dossiers, personnes, temps, frais, '
                     'factures et règlements (OAuth Septeo, activé par l’éditeur pour le cabinet) ; l’éditeur précise que ce n’est pas un '
                     'outil d’export.', SEPTEO_MCP),
                  _c('Facturation électronique : format Factur-X (plateforme agréée Septeo intégrée à Secib).',
                     'https://www.secib.septeo.com/reformes/facturation-electronique-avocats'),
                  _c('Format d’import des dossiers, contacts, temps et factures (fichier, colonnes, encodage) : non publié.', confirme=False))},
    'septeo': {'nom': 'Septeo — gamme avocats (Adapps, Septeo Legal)', 'editeur': 'Septeo Solutions Avocats (groupe Septeo)',
               'site': 'https://www.septeo.com/',
               'constats': (
                   _c('Gamme avocats portée par Septeo Solutions Avocats : Secib, Secib néo, Secib Air, Adapps, Secib Online, Septeo Legal.',
                      'https://www.septeo.com/fr/offres/avocat-api-logiciel-gestion-cabinet-secib-plus'),
                   _c('Adapps : export complet annoncé des frais, débours, honoraires, temps passés, factures et règlements ; format non publié.',
                      'https://www.septeo.com/fr/offres/avocat-logiciel-gestion-cabinet-adapps'),
                   _c('Connecteur MCP officiel « MCP Septeo Legal » (lecture seule, 35 outils, pages de 50 éléments au plus, hébergé en '
                      'France) ; consultation, pas export.', SEPTEO_MCP),
                   _c('Portail développeurs public pour les avocats.', confirme=False),
                   _c('Assistant de reprise de données lors d’un changement de logiciel.', confirme=False))},
    'jurisoft': {'nom': 'Jurisoft', 'editeur': 'Jurisoft Applications', 'site': 'https://www.jurisoft.fr/',
                 'constats': (
                     _c('Jurisoft Applications édite des sites web et services en ligne pour avocats et commissaires de justice ; aucun '
                        'logiciel de gestion de cabinet n’apparaît sur le site de l’éditeur.', 'https://www.jurisoft.fr/nos-dates-cles'),
                     _c('Logiciel de gestion de cabinet « Jurisoft » visé par le cabinet (nom exact du produit à préciser).', confirme=False),
                     _c('Format d’import ou d’export, API ou MCP.', confirme=False))},
    'generique': {'nom': 'Autre logiciel (CSV générique)', 'editeur': '', 'site': '',
                  'constats': (_c('CSV générique documenté par AxiorHub (docs/INTEGRATIONS.md), à adapter au modèle de reprise du logiciel '
                                  'destinataire.', 'docs/INTEGRATIONS.md'),)},
}


# ===================================================================================================== IN2 : registre des services
def _p(texte, explicite=True):
    return {'texte': texte, 'explicite': bool(explicite)}


MUET_TIERS = _p('Aucune clause n’autorise ni n’interdit expressément l’usage du service par un logiciel tiers agissant dans la session de '
                'l’utilisateur.', explicite=False)
SERVICES = {
    'ordalie': {
        'nom': 'Ordalie', 'editeur': 'Ordalie SAS', 'site': 'https://ordalie.com/fr/', 'origine': 'https://ordalie.com',
        'connecteur': _c('Pas d’API ni de MCP publics pour l’assistant (le serveur MCP officiel ne couvre que Folio, registre des '
                         'entreprises) ; compléments Word et Outlook.', 'https://ordalie.com/fr/docs/'),
        'mode': 'navigateur', 'module': 'ordalie56113',
        'conditions': {'url': 'https://ordalie.com/fr/legal/cgu/', 'version': 'CGU en vigueur au 22/10/2026 (06/11/2026 pour les comptes '
                       'existants)', 'statut': 'muet', 'resume': (
                           _p('Interdit de chercher à accéder au code source ou à la base de données, et de reproduire les éléments '
                              'protégés sans accord écrit (art. 4.3) ; rien sur les robots en tant que tels.'),
                           MUET_TIERS,
                           _p('Partage de compte : les CGU ne le traitent pas.', explicite=False),
                           _p('Les contenus saisis figurent parmi les données collectées, notamment pour l’amélioration des services '
                              '(art. 3) ; l’absence d’entraînement est affirmée hors CGU (FAQ, accord de sous-traitance).'),
                           _p('Hébergement en France (S3NS, offre qualifiée SecNumCloud) ; sauvegardes chiffrées chez Scaleway à Paris '
                              '(art. 1 et 3).'),
                           _p('Ordalie ne rend pas de services juridiques ; ses analyses ne sont pas des conseils (art. 5.2) ; '
                              'responsabilité limitée aux dommages directs (art. 5.5).'))}},
    'haiku': {
        'nom': 'Haiku', 'editeur': 'CLERK SAS', 'site': 'https://www.haiku.fr/', 'origine': 'https://app.haiku.fr',
        'connecteur': _c('API ou serveur MCP exposant Haiku : non trouvés ; complément Word publié.', confirme=False),
        'mode': 'navigateur',
        'conditions': {'url': 'https://www.haiku.fr/cgu', 'version': 'CGU sans date ni version affichée (lues le %s)' % LU_LE,
                       'statut': 'muet', 'resume': (
                           _p('Interdits : contourner les dispositifs de sécurité et de contrôle d’accès, extraire ou réutiliser les '
                              'bases et composants, saturer le service, notamment par scripts automatisés (art. 7).'),
                           MUET_TIERS,
                           _p('Identifiant strictement personnel : ni prêt, ni partage, ni cession (art. 2.2).'),
                           _p('Confidentialité renvoyée à la documentation contractuelle ; statistiques anonymes permises (art. 5.4) ; '
                              'pas d’entraînement selon la page sécurité (hors CGU).'),
                           _p('Hébergement : les CGU sont muettes ; la page sécurité de l’éditeur se contredit sur les pays.',
                              explicite=False),
                           _p('Outil d’assistance aux résultats possiblement inexacts, pas un conseil juridique ; l’utilisateur vérifie '
                              'sources, actualité et délais (art. 6.3).'))}},
    'lexis': {
        'nom': 'Lexis+ AI', 'editeur': 'LexisNexis (France), groupe RELX', 'site': 'https://www.lexisnexis.com/fr-fr',
        'origine': '',
        'connecteur': _c('API « Protégé » documentée pour les États-Unis seulement ; disponibilité en France et serveur MCP non '
                         'confirmés.', confirme=False),
        'mode': 'aucun',
        'conditions': {'url': 'https://www.lexisnexis.com/fr-fr/cgu/lexis-plus', 'version': 'CGU sans date ni version affichée (lues le %s) ; '
                       'les CGV et l’abonnement priment' % LU_LE, 'statut': 'interdit', 'resume': (
                           _p('Interdit d’utiliser le service, y compris le contenu reçu, avec une solution d’IA générative, quel que '
                              'soit le mode de transmission (art. II.2).'),
                           _p('Extraction substantielle ou répétée et systématique interdite (art. II.1 et II.2) ; intervention d’une '
                              'application interfacée sans accord préalable exclue du support (art. III).'),
                           _p('Codes personnels, confidentiels et intransmissibles, réservés aux utilisateurs désignés (art. I.3.2).'),
                           _p('Confidentialité : renvoi à la politique et à l’avenant de traitement RELX (art. I.3.3).'),
                           _p('Service hébergé sous la responsabilité de LexisNexis, sous-traitance autorisée (art. I.7) ; '
                              'localisation non précisée.'),
                           _p('Ne remplace pas l’expertise d’un professionnel ; responsabilité plafonnée au titre des CGU (art. I.1, I.4).'))}},
    'legora': {
        'nom': 'Legora', 'editeur': 'Legora AB', 'site': 'https://legora.com/', 'origine': '',
        'connecteur': _c('API publique documentée (clé par organisation, région UE) et serveur MCP « Ask Legora » (documentation réservée '
                         'aux clients) ; compléments Word, Outlook et Excel.', 'https://support.legora.com/api'),
        'mode': 'connecteur',
        'conditions': {'url': 'https://legora.com/legal/eu-general-terms-and-conditions', 'version': 'Conditions générales UE (mai 2026) et '
                       'politique d’usage acceptable du 4 mai 2026', 'statut': 'interdit', 'resume': (
                           _p('Aucune extraction automatisée ou programmatique, scraping compris, sauf par les moyens fournis par Legora '
                              '(API, MCP, compléments) — art. 2.3.1 et politique d’usage.'),
                           _p('Licence individuelle non partageable ; partage de comptes interdit (art. 2.2.3).'),
                           _p('Pas d’entraînement sur les informations confidentielles du client, y compris chez les sous-traitants '
                              '(art. 8.3.3).'),
                           _p('Sous-traitants publiés, résidence des données UE/EEE pour l’offre européenne.'),
                           _p('Les résultats ne sont pas des conseils juridiques ; vérification humaine nécessaire.'))}},
    'genial': {
        'nom': 'GenIA-L', 'editeur': 'Lefebvre Dalloz (Éditions Législatives, Dalloz, Francis Lefebvre)',
        'site': 'https://www.lefebvre-dalloz.fr/genia-l/', 'origine': '',
        'connecteur': _c('API ou serveur MCP offerts aux clients : non trouvés.', confirme=False),
        'mode': 'aucun',
        'conditions': {'url': 'https://assistance.lefebvre-dalloz.fr/wp-content/uploads/2026/03/GenIA-L-Metiers-References-CGV-mars-2026-vf.pdf',
                       'version': 'Conditions générales du service GenIA-L, version de mars 2026 (titre interne « projet » : statut à '
                       'confirmer)', 'statut': 'interdit', 'resume': (
                           _p('Opposition à la fouille de textes et de données ; collecte par robots, scripts ou logiciels interdite sauf '
                              'accord préalable (art. 6.3).'),
                           _p('Interdit d’intégrer les synthèses dans un système fondé sur l’IA, du client ou d’un tiers (art. 6.3).'),
                           _p('Licence nominative, accès strictement personnels (art. 3 et 7.2).'),
                           _p('Données saisies non conservées au-delà de la conversation, pas d’entraînement (art. 11) ; limiter les '
                              'données personnelles ou secrètes dans les requêtes (art. 7.1).'),
                           _p('Hébergement et IA sous-traités, liste communiquée au client (art. 8.3).'),
                           _p('Ne remplace pas l’analyse d’un professionnel (art. 9 et 10).'))}},
    'hector': {
        'nom': 'Hector AI', 'editeur': 'HECTOR.LEGAL SAS', 'site': 'https://www.hector.legal/', 'origine': 'https://www.hector.legal',
        'connecteur': _c('API ou serveur MCP : non trouvés ; compléments Word, Outlook et extension Gmail de l’éditeur.', confirme=False),
        'mode': 'navigateur',
        'conditions': {'url': 'https://www.hector.legal/cgu.html', 'version': 'CGU, CGV et accord de sous-traitance mis à jour le 22/10/2026',
                       'statut': 'muet', 'resume': (
                           _p('Suspension possible en cas de contournement des mesures de sécurité ou d’ingénierie inverse (CGU art. 7) ; '
                              'rien sur les robots.'),
                           MUET_TIERS,
                           _p('Identifiants personnels et confidentiels ; le cabinet répond de tout usage (CGU art. 1 et 2.1).'),
                           _p('Pas d’entraînement des modèles sur les données (accord de sous-traitance, art. 2) ; secret professionnel '
                              'reconnu (CGU art. 3.3).'),
                           _p('Contenu client en France, modèles dans l’UE ; outils accessoires hors UE possibles (accord de '
                              'sous-traitance, art. 6).'),
                           _p('Aucun conseil juridique ; vérification humaine systématique ; l’avocat reste seul responsable (CGU art. 3).'))}},
}
STATUTS_CONDITIONS = {'muet': 'Conditions lues : rien n’y exclut une séance supervisée ouverte par l’avocat lui-même — à apprécier par le cabinet.',
                      'interdit': 'Conditions lues : elles excluent l’accès par un logiciel tiers ou une IA — navigateur supervisé non activable.',
                      'introuvable': 'Non activable — conditions d’utilisation à lire ' + A_VERIFIER}
CONSIGNES = ('Connexion faite par l’avocat lui-même dans la fenêtre du navigateur : AxiorHub ne saisit jamais de mot de passe ni de code.',
             'Vérification anti-robot (CAPTCHA), page de connexion ou fenêtre inattendue : la main est rendue à l’avocat, jamais contournée.',
             'Une demande à la fois, à rythme humain ; aucune connexion automatique, aucune extraction en masse.',
             'Vue en direct, « Prendre la main » et « Arrêter » à tout moment ; l’arrêt d’urgence du cabinet coupe la séance.',
             'Le texte envoyé est pseudonymisé ; la correspondance reste dans AxiorHub.',
             'La réponse est rangée dans le dossier comme note « à relire » ; rien n’est envoyé, déposé ni signé sans validation.')


# ===================================================================================================== outils
def ensure_schema(desk):
    desk.db.executescript(SCHEMA)


def _maintenant():
    return datetime.now(timezone.utc)


def _existe(db, table):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone() is not None


def _journal(desk, par, action, cible='', details=None):
    ensure_schema(desk)
    desk.db.execute('INSERT INTO integrations56129_journal(le,par,action,cible,details) VALUES(?,?,?,?,?)',
                    (_maintenant().isoformat(timespec='seconds'), str(par)[:80], action, str(cible)[:80],
                     json.dumps(details or {}, ensure_ascii=False, sort_keys=True)))
    desk.db.commit()
    audit = getattr(desk, 'audit', None)
    if callable(audit):
        audit('integrations56129_' + action, dict(details or {}, cible=str(cible)[:80]))


def _plier(texte):
    t = unicodedata.normalize('NFKD', str(texte or '')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+', '_', t).strip('_')


def _sha(obj):
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def libelle(constat):
    return constat['texte'] + ('' if constat['confirme'] else ' ' + A_VERIFIER)


# ===================================================================================================== IN1 : lecture des données
def _dossiers_visibles(desk):
    """Dossiers exportables : visibles de la personne (``load_matters`` filtre les dossiers masqués), jamais réservés."""
    from .common import load_matters
    from .membres5650 import load
    reserves = set((load(desk.c['state_dir']).get('reserves') or {}).keys())
    tous = {str(m['id']) for m in load_matters(desk.c, unfiltered=True)}
    visibles = [m for m in load_matters(desk.c) if str(m['id']) not in reserves]
    return visibles, tous - {str(m['id']) for m in visibles}


def _registre5697(desk):
    if not _existe(desk.db, 'dossiers5697'):
        return {}
    return {r[0]: r for r in desk.db.execute('SELECT id, ref, titre, client, nature, statut, responsable, juridiction, rg, cree_le '
                                             'FROM dossiers5697')}


def _intitule(m):
    try:
        from .common import matter_display
        return matter_display(m)
    except Exception:   # noqa: BLE001 — nom affiché indisponible : identifiant
        return str(m.get('name') or m.get('id') or '')


def lignes_export(desk, domaine):
    """Lignes du CSV générique d'un domaine (dict par colonne), lues dans les tables existantes, dossiers réservés exclus."""
    if domaine not in DOMAINES:
        raise Stop('domaine_inconnu')
    visibles, caches = _dossiers_visibles(desk)
    reg = _registre5697(desk)
    refs = {str(m['id']): (reg[str(m['id'])][1] if str(m['id']) in reg else str(m['id'])) for m in visibles}
    db = desk.db
    out = []
    if domaine == 'dossiers':
        for m in visibles:
            r = reg.get(str(m['id']))
            out.append({'reference': refs[str(m['id'])], 'intitule': r[2] if r else _intitule(m), 'client': r[3] if r else m.get('client', ''),
                        'nature': r[4] if r else '', 'statut': r[5] if r else '', 'responsable': r[6] if r else '',
                        'juridiction': r[7] if r else '', 'rg': r[8] if r else '', 'ouvert_le': (r[9] or '')[:10] if r else ''})
    elif domaine == 'contacts' and _existe(db, 'contacts5636'):
        exclus = set()
        if _existe(db, 'contact_links5636'):
            exclus = {r[0] for r in db.execute('SELECT contact, matter FROM contact_links5636') if str(r[1]) in caches}
        for r in db.execute('SELECT id, kind, category, name, first_name, company, function, email, phone, address, siren, barreau, notes '
                            'FROM contacts5636 WHERE archived=0 ORDER BY name, first_name'):
            if r[0] in exclus:
                continue
            out.append(dict(zip(('type', 'categorie', 'nom', 'prenom', 'societe', 'fonction', 'courriel', 'telephone', 'adresse', 'siren',
                                 'barreau', 'notes'), r[1:])))
    elif domaine == 'temps' and _existe(db, 'time500_entries'):
        cols = {c[1] for c in db.execute('PRAGMA table_info(time500_entries)')}
        auteur = 'author' if 'author' in cols else "''"
        for r in db.execute('SELECT matter, day, minutes, rate_cents, amount_cents, label, %s, origin FROM time500_entries '
                            'ORDER BY matter, day' % auteur):
            if str(r[0]) in refs:
                out.append({'dossier': refs[str(r[0])], 'date': r[1], 'minutes': r[2], 'taux_horaire_ht': _euros(r[3]),
                            'montant_ht': _euros(r[4]), 'libelle': r[5], 'personne': r[6], 'origine': r[7]})
    elif domaine == 'factures':
        if _existe(db, 'fees500_invoices'):
            for r in db.execute('SELECT matter, number, day, amount_cents, origin FROM fees500_invoices ORDER BY matter, day'):
                if str(r[0]) in refs:
                    out.append({'dossier': refs[str(r[0])], 'numero': r[1], 'date': r[2], 'montant_ht': _euros(r[3]), 'montant_ttc': '',
                                'etat': 'enregistree', 'origine': r[4]})
        if _existe(db, 'b53_documents'):
            for r in db.execute("SELECT matter, number, issue_date, snapshot_json, state, kind FROM b53_documents "
                                "WHERE number IS NOT NULL AND number<>'' AND kind IN ('facture','avoir') ORDER BY matter, issue_date"):
                if str(r[0]) not in refs:
                    continue
                try:
                    t = (json.loads(r[3] or '{}').get('totaux') or {})
                except (TypeError, ValueError):
                    t = {}
                out.append({'dossier': refs[str(r[0])], 'numero': r[1], 'date': (r[2] or '')[:10],
                            'montant_ht': _euros(t.get('ht_cents')) if t.get('ht_cents') is not None else '',
                            'montant_ttc': _euros(t.get('ttc_cents')) if t.get('ttc_cents') is not None else '',
                            'etat': r[4], 'origine': 'facturation' + (' (avoir)' if r[5] == 'avoir' else '')})
    return out


def _euros(cents):
    if cents in (None, ''):
        return ''
    c = int(cents)
    return '%s%d,%02d' % ('-' if c < 0 else '', abs(c) // 100, abs(c) % 100)


def _cellule(v):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return str(v)
    s = str(v if v is not None else '').replace('\r\n', '\n').replace('\r', '\n')
    if s[:1] in ('=', '+', '-', '@', '\t') and not re.fullmatch(r'-?\d+(?:,\d+)?', s):
        s = "'" + s
    return s


def csv_domaine(lignes, domaine):
    """CSV générique (``FORMAT_CSV``) en octets : UTF-8 avec BOM, point-virgule, CRLF."""
    cols = [c for c, _ in COLONNES[domaine]]
    tampon = io.StringIO()
    w = csv.writer(tampon, delimiter=';', lineterminator='\r\n', quoting=csv.QUOTE_MINIMAL)
    w.writerow(cols)
    for l in lignes:
        w.writerow([_cellule(l.get(c, '')) for c in cols])
    return tampon.getvalue().encode('utf-8-sig')


def lisezmoi(logiciel):
    L = LOGICIELS[logiciel]
    lignes = ['Export AxiorHub vers « %s » — format CSV générique' % L['nom'], '',
              'Aucun format de reprise n’est publié par l’éditeur à la date du %s : ces fichiers suivent le CSV générique d’AxiorHub, '
              'à adapter au modèle d’import que l’éditeur vous remettra %s.' % (LU_LE, A_VERIFIER) if logiciel != 'generique' else
              'Format CSV générique d’AxiorHub, à adapter au modèle d’import du logiciel destinataire.', '', 'Format :']
    lignes += ['- %s : %s' % (k, v) for k, v in FORMAT_CSV.items()]
    for d in DOMAINES:
        lignes += ['', '%s.csv :' % d] + ['- %s : %s' % (c, t) for c, t in COLONNES[d]]
    lignes += ['', 'Dossiers réservés exclus, ainsi que les contacts reliés à un dossier masqué ou réservé. Fichier non chiffré : '
               'conservez-le dans un endroit sûr et supprimez-le après la reprise.', '', 'Constats sur l’éditeur (lus le %s) :' % LU_LE]
    lignes += ['- %s%s' % (libelle(c), (' — ' + c['source']) if c['confirme'] else '') for c in L['constats']]
    return '\r\n'.join(lignes).encode('utf-8-sig')


def exporter(desk, par, logiciel, domaine='tout'):
    """Export d'un domaine (CSV) ou de tous (ZIP avec LISEZMOI et manifeste d'empreintes). Journalisé sans contenu."""
    if logiciel not in LOGICIELS:
        raise Stop('logiciel_inconnu')
    if domaine != 'tout' and domaine not in DOMAINES:
        raise Stop('domaine_inconnu')
    jour = _maintenant().strftime('%Y-%m-%d')
    if domaine != 'tout':
        lignes = lignes_export(desk, domaine)
        _journal(desk, par, 'export', logiciel, {'domaine': domaine, 'lignes': len(lignes)})
        return '%s-%s-%s.csv' % (domaine, logiciel, jour), csv_domaine(lignes, domaine), 'text/csv; charset=utf-8'
    fichiers, compte = {}, {}
    for d in DOMAINES:
        lignes = lignes_export(desk, d)
        compte[d] = len(lignes)
        fichiers[d + '.csv'] = csv_domaine(lignes, d)
    fichiers['LISEZMOI.txt'] = lisezmoi(logiciel)
    manifeste = {'format': 'axiorhub-integrations56129-csv-1', 'logiciel': logiciel, 'cree_le': jour,
                 'fichiers': {n: {'octets': len(b), 'sha256': hashlib.sha256(b).hexdigest()} for n, b in sorted(fichiers.items())}}
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        for n, b in sorted(fichiers.items()):
            z.writestr(n, b)
        z.writestr('MANIFEST.json', json.dumps(manifeste, ensure_ascii=False, indent=2))
    _journal(desk, par, 'export', logiciel, {'domaine': 'tout', 'lignes': compte})
    return 'export-%s-%s.zip' % (logiciel, jour), tampon.getvalue(), 'application/zip'


def modele(domaine):
    """Modèle vide (ligne d'en-tête seulement) du CSV générique d'un domaine."""
    if domaine not in DOMAINES:
        raise Stop('domaine_inconnu')
    return csv_domaine([], domaine)


# ===================================================================================================== IN1 : import
def decoder(brut):
    """Octets → texte : UTF-8 (avec ou sans BOM), sinon Windows-1252 (exports Excel français)."""
    if isinstance(brut, str):
        return brut.lstrip('\ufeff')
    try:
        return brut.decode('utf-8-sig')
    except UnicodeDecodeError:
        return brut.decode('cp1252', errors='replace')


def lire_csv(texte, domaine):
    """Texte CSV → (colonnes reconnues {clé: en-tête d'origine}, lignes [(numéro, {clé: valeur})], colonnes ignorées)."""
    if domaine not in DOMAINES:
        raise Stop('domaine_inconnu')
    texte = str(texte or '').lstrip('\ufeff')
    if not texte.strip():
        raise Stop('fichier_vide')
    if len(texte) > MAX_FICHIER:
        raise Stop('fichier_trop_long')
    premiere = texte.split('\n', 1)[0]
    sep = max((';', ',', '\t'), key=premiere.count)
    lecteur = csv.reader(io.StringIO(texte, newline=''), delimiter=sep)
    try:
        entetes = next(lecteur)
    except (StopIteration, csv.Error):
        raise Stop('fichier_illisible') from None
    alias = {a: cle for cle, noms in ALIAS[domaine].items() for a in noms}
    reconnues, ignorees, index = {}, [], {}
    for i, h in enumerate(entetes):
        cle = alias.get(_plier(h))
        if cle and cle not in reconnues:
            reconnues[cle] = h
            index[i] = cle
        elif str(h).strip():
            ignorees.append(str(h).strip()[:60])
    if not reconnues:
        raise Stop('entetes_inconnus')
    lignes = []
    try:
        for n, row in enumerate(lecteur, start=2):
            if not any(str(x).strip() for x in row):
                continue
            if len(lignes) >= MAX_LIGNES:
                raise Stop('fichier_trop_long')
            lignes.append((n, {cle: str(row[i]).strip() for i, cle in index.items() if i < len(row)}))
    except csv.Error:
        raise Stop('fichier_illisible') from None
    return reconnues, lignes, ignorees


def _jour(v):
    v = str(v or '').strip()
    m = re.fullmatch(r'(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})', v)
    if m:
        v = '%04d-%02d-%02d' % (int(m.group(3)), int(m.group(2)), int(m.group(1)))
    v = v[:10]
    try:
        datetime.strptime(v, '%Y-%m-%d')
    except ValueError:
        return None
    return v


def _centimes(v):
    t = re.sub(r'[\s\u00a0\u202f€]|EUR', '', str(v or ''), flags=re.I)
    if not t:
        return None
    if t.count(',') + t.count('.') > 1:
        k = max(t.rfind(','), t.rfind('.'))
        t = t[:k].replace(',', '').replace('.', '') + '.' + t[k + 1:]
    t = t.replace(',', '.')
    if not re.fullmatch(r'\d{1,9}(?:\.\d{1,2})?', t):
        return None
    return int(round(float(t) * 100))


def _minutes(v):
    if str(v.get('minutes') or '').strip():
        t = str(v['minutes']).strip()
        return int(t) if re.fullmatch(r'\d{1,4}', t) else None
    h = str(v.get('heures') or '').strip()
    m = re.fullmatch(r'(\d{1,2})[:h](\d{2})', h)
    if m:
        return int(m.group(1)) * 60 + int(m.group(2))
    c = _centimes(h)
    return None if c is None else int(round(c * 60 / 100))


def _index_dossiers(desk):
    """Référence (pliée) → identifiant, pour les dossiers visibles et non réservés (ids du registre et références de ``dossiers5697``)."""
    visibles, _ = _dossiers_visibles(desk)
    out = {_plier(m['id']): str(m['id']) for m in visibles}
    reg = _registre5697(desk)
    for m in visibles:
        r = reg.get(str(m['id']))
        if r:
            out[_plier(r[1])] = str(m['id'])
    return out


def _titres_existants(desk):
    """Référence (pliée) → intitulé (plié), pour TOUS les dossiers (y compris masqués : un doublon de référence reste un conflit)."""
    from .common import load_matters
    out = {_plier(m['id']): _plier(_intitule(m)) for m in load_matters(desk.c, unfiltered=True)}
    for r in _registre5697(desk).values():
        out[_plier(r[1])] = _plier(r[2])
    return out


def _analyser(desk, domaine, v, ctx):
    """Une ligne → (statut, motif, valeurs normalisées). Statuts : nouveau, doublon, conflit, refuse. Aucune écriture."""
    manque = [c for c in REQUIS[domaine] if not str(v.get(c) or '').strip()]
    if domaine == 'temps' and not (str(v.get('minutes') or '').strip() or str(v.get('heures') or '').strip()):
        manque.append('minutes')
    if manque:
        return 'refuse', 'Colonne(s) vide(s) : %s.' % ', '.join(manque), {}
    db, vus = desk.db, ctx['vus']
    if domaine == 'dossiers':
        ref = _plier(v['reference'])
        n = {'reference': v['reference'][:40], 'titre': v['intitule'][:160], 'client': v.get('client', '')[:160],
             'nature': _plier(v.get('nature')) if _plier(v.get('nature')) in ('conseil', 'contentieux') else 'a_qualifier',
             'juridiction': v.get('juridiction', '')[:160], 'rg': v.get('rg', '')[:40]}
        cle = ('dossier', ref)
        if cle in vus:
            return 'doublon', 'Déjà présent plus haut dans le fichier.', n
        vus.add(cle)
        existant = _titres(ctx).get(ref)
        if existant is not None:
            return (('doublon', 'Dossier déjà présent (même référence, même intitulé).', n) if existant == _plier(n['titre']) else
                    ('conflit', 'Référence déjà utilisée par un autre dossier : rien n’est écrit.', n))
        return 'nouveau', '', n
    if domaine == 'contacts':
        n = {'kind': 'societe' if _plier(v.get('type')) in ('societe', 'organisme', 'personne_morale') else
             ('personne' if v.get('type') else ''), 'category': _plier(v.get('categorie')) or 'autre', 'name': v['nom'][:200],
             'first_name': v.get('prenom', '')[:200], 'company': v.get('societe', '')[:200], 'function': v.get('fonction', '')[:200],
             'email': v.get('courriel', '').lower()[:200], 'phone': v.get('telephone', '')[:200], 'address': v.get('adresse', '')[:2000],
             'siren': re.sub(r'\s', '', v.get('siren', ''))[:14], 'barreau': v.get('barreau', '')[:200], 'notes': v.get('notes', '')[:2000]}
        if n['email'] and not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,24}', n['email']):
            return 'refuse', 'Adresse électronique invalide.', n
        nom = _plier(n['name']) + '|' + _plier(n['first_name'])
        emails = ctx.setdefault('emails', {})
        if n['email'] and n['email'] in emails:
            return (('doublon', 'Déjà présent plus haut dans le fichier.', n) if emails[n['email']] == nom else
                    ('conflit', 'Même adresse électronique qu’un autre contact plus haut dans le fichier : rien n’est fusionné.', n))
        cle = ('contact', n['email'] or nom)
        if cle in vus:
            return 'doublon', 'Déjà présent plus haut dans le fichier.', n
        vus.add(cle)
        if n['email']:
            emails[n['email']] = nom
        if _existe(db, 'contacts5636'):
            if n['email']:
                r = db.execute('SELECT name, first_name FROM contacts5636 WHERE email=?', (n['email'],)).fetchone()
                if r is not None:
                    meme = _plier(r[0]) == _plier(n['name']) and _plier(r[1]) == _plier(n['first_name'])
                    return (('doublon', 'Contact déjà présent (même adresse électronique).', n) if meme else
                            ('conflit', 'Adresse électronique déjà portée par un autre contact : rien n’est fusionné.', n))
            else:
                for r in db.execute('SELECT name, first_name FROM contacts5636 WHERE lower(name)=lower(?)', (n['name'],)):
                    if _plier(r[1]) == _plier(n['first_name']):
                        return 'doublon', 'Contact homonyme déjà présent (sans adresse électronique) : rien n’est fusionné.', n
        return 'nouveau', '', n
    dossiers = _index(ctx)
    mid = dossiers.get(_plier(v['dossier']))
    if mid is None:
        return 'refuse', 'Dossier inconnu, masqué ou réservé : créez ou importez d’abord le dossier.', {}
    jour = _jour(v.get('date'))
    if jour is None:
        return 'refuse', 'Date invalide (AAAA-MM-JJ ou JJ/MM/AAAA).', {}
    if domaine == 'temps':
        minutes = _minutes(v)
        if minutes is None or not 1 <= minutes <= 1440:
            return 'refuse', 'Durée invalide (1 à 1440 minutes).', {}
        taux = _centimes(v.get('taux_horaire_ht')) if str(v.get('taux_horaire_ht') or '').strip() else None
        if str(v.get('taux_horaire_ht') or '').strip() and taux is None:
            return 'refuse', 'Taux horaire invalide.', {}
        n = {'matter': mid, 'day': jour, 'minutes': minutes, 'rate_cents': taux, 'label': (v.get('libelle') or 'Temps importé')[:200],
             'author': v.get('personne', '')[:80]}
        cle = ('temps', mid, jour, minutes, _plier(n['label']))
        if cle in vus:
            return 'doublon', 'Déjà présent plus haut dans le fichier.', n
        vus.add(cle)
        if _existe(db, 'time500_entries') and db.execute('SELECT 1 FROM time500_entries WHERE matter=? AND day=? AND minutes=? AND label=?',
                                                          (mid, jour, minutes, n['label'])).fetchone():
            return 'doublon', 'Temps déjà enregistré (même dossier, date, durée et libellé).', n
        return 'nouveau', '', n
    montant = _centimes(v.get('montant_ht'))
    if montant is None or montant <= 0:
        return 'refuse', 'Montant HT invalide.', {}
    n = {'matter': mid, 'number': re.sub(r'\s+', ' ', v['numero']).strip()[:60], 'day': jour, 'amount_cents': montant,
         'note': v.get('note', '')[:200]}
    cle = ('facture', mid, _plier(n['number']))
    if cle in vus:
        return 'doublon', 'Déjà présent plus haut dans le fichier.', n
    vus.add(cle)
    connus = []
    if _existe(db, 'fees500_invoices'):
        connus += [r[0] for r in db.execute('SELECT amount_cents FROM fees500_invoices WHERE matter=? AND number=?', (mid, n['number']))]
    if _existe(db, 'b53_documents'):
        for r in db.execute('SELECT snapshot_json FROM b53_documents WHERE matter=? AND number=?', (mid, n['number'])):
            try:
                connus.append((json.loads(r[0] or '{}').get('totaux') or {}).get('ht_cents'))
            except (TypeError, ValueError):
                connus.append(None)
    if connus:
        return (('doublon', 'Facture déjà enregistrée (même numéro, même montant HT).', n) if montant in connus else
                ('conflit', 'Numéro déjà enregistré avec un autre montant : rien n’est écrit.', n))
    return 'nouveau', '', n


def _contexte(desk):
    """Mémoire d'un aperçu : clés déjà vues dans le fichier ; index des dossiers et références existantes, lus une seule fois."""
    return {'vus': set(), 'index': None, 'titres': None, 'desk': desk}


def _index(ctx):
    if ctx['index'] is None:
        ctx['index'] = _index_dossiers(ctx['desk'])
    return ctx['index']


def _titres(ctx):
    if ctx['titres'] is None:
        ctx['titres'] = _titres_existants(ctx['desk'])
    return ctx['titres']


def _source(desk, data):
    """Texte à importer : ``contenu`` (collé ou lu par le formulaire) ou ``fichier`` déposé dans le dossier imports56129 de l'état."""
    nom = str(data.get('fichier') or '').strip()
    if nom:
        if not FICHIER.fullmatch(nom):
            raise Stop('fichier_absent')
        base = Path(desk.c['state_dir']) / DOSSIER_DEPOT
        chemin = base / nom
        if chemin.resolve().parent != base.resolve() or not chemin.is_file():
            raise Stop('fichier_absent')
        if chemin.stat().st_size > MAX_FICHIER:
            raise Stop('fichier_trop_long')
        return decoder(chemin.read_bytes())
    texte = data.get('contenu')
    if not isinstance(texte, str) or not texte.strip():
        raise Stop('fichier_vide')
    if len(texte) > MAX_CONTENU:
        raise Stop('fichier_trop_long')
    return texte


def apercu(desk, par, logiciel, domaine, texte, journaliser=True):
    """Aperçu SANS écriture des données : lignes reconnues (nouvelles), doublons, conflits, refus ; empreinte de l'aperçu."""
    if logiciel not in LOGICIELS:
        raise Stop('logiciel_inconnu')
    reconnues, lignes, ignorees = lire_csv(texte, domaine)
    ctx, detail, compte, valeurs = _contexte(desk), [], {'nouveau': 0, 'doublon': 0, 'conflit': 0, 'refuse': 0}, []
    for n, v in lignes:
        statut, motif, norm = _analyser(desk, domaine, v, ctx)
        compte[statut] += 1
        valeurs.append([n, statut, norm])
        if len(detail) < DETAIL_MAX and statut != 'nouveau':
            detail.append({'ligne': n, 'statut': statut, 'motif': motif})
    empreinte = _sha({'logiciel': logiciel, 'domaine': domaine, 'lignes': valeurs})
    out = {'logiciel': logiciel, 'domaine': domaine, 'colonnes_reconnues': sorted(reconnues), 'colonnes_ignorees': ignorees,
           'lignes': len(lignes), 'compte': compte, 'details': detail, 'empreinte': empreinte, 'remplacement_caracteres': '\ufffd' in texte}
    out['message'] = ('Aperçu : %d ligne(s) — %d à ajouter, %d doublon(s), %d conflit(s), %d refusée(s). Rien n’a été écrit ; doublons et '
                      'conflits ne seront jamais écrits.' % (len(lignes), compte['nouveau'], compte['doublon'], compte['conflit'],
                                                             compte['refuse']))
    if out['remplacement_caracteres']:
        out['message'] += ' Caractères illisibles détectés : enregistrez le fichier en UTF-8 puis recommencez.'
    out['text'] = rapport_texte(out)
    out['noreload'] = True
    if journaliser:
        _journal(desk, par, 'apercu', logiciel, {'domaine': domaine, 'empreinte': empreinte, 'compte': compte})
    out['_valeurs'] = valeurs
    return out


def rapport_texte(a):
    lignes = [a['message'], 'Colonnes reconnues : %s.' % ', '.join(a['colonnes_reconnues'])]
    if a['colonnes_ignorees']:
        lignes.append('Colonnes ignorées : %s.' % ', '.join(a['colonnes_ignorees']))
    lignes += ['Ligne %d — %s : %s' % (d['ligne'], d['statut'], d['motif']) for d in a['details']]
    return '\n'.join(lignes)


def _apercu_vu(desk, par, logiciel, domaine, empreinte):
    """Vrai si la même personne a vu cet aperçu (même empreinte) depuis moins de 30 minutes, sans l'avoir déjà importé."""
    ensure_schema(desk)
    limite = (_maintenant() - APERCU_VALIDE).isoformat(timespec='seconds')
    vu = consomme = None
    for le, action, details in desk.db.execute("SELECT le, action, details FROM integrations56129_journal WHERE par=? AND cible=? AND "
                                               "action IN ('apercu','import') ORDER BY id", (str(par)[:80], logiciel)):
        try:
            d = json.loads(details)
        except ValueError:
            continue
        if d.get('empreinte') != empreinte or d.get('domaine') != domaine:
            continue
        if action == 'apercu':
            vu, consomme = le, None
        else:
            consomme = le
    return bool(vu and vu >= limite and not consomme)


def _acteur(par, role):
    from .acces5697 import Acteur
    return Acteur(str(par), str(role))


def _ecrire_dossier(desk, par, role, logiciel, n, cle):
    from . import dossiers5697 as D
    return D.creer(desk, _acteur(par, role), {'titre': n['titre'], 'client': n['client'], 'nature': n['nature'], 'reference': n['reference'],
                                              'juridiction': n['juridiction'], 'rg': n['rg'], 'provenance': 'connecteur'}, cle)


def _ecrire_contact(desk, par, role, logiciel, n, cle):
    from . import crm5636
    return crm5636.save(desk, n, owner=par, source='import_' + logiciel)


def _ecrire_temps(desk, par, role, logiciel, n, cle):
    from . import time500
    taux = None if n['rate_cents'] is None else '%d.%02d' % divmod(n['rate_cents'], 100)
    return time500.add_manual(desk, n['matter'], n['day'], n['minutes'], n['label'], taux, n['author'])


def _ecrire_facture(desk, par, role, logiciel, n, cle):
    from . import time500
    return time500.add_invoice(desk, n['matter'], n['number'], n['day'], '%d.%02d' % divmod(n['amount_cents'], 100), n['note'],
                               origin='import_' + logiciel)


ECRIVAINS = {'dossiers': _ecrire_dossier, 'contacts': _ecrire_contact, 'temps': _ecrire_temps, 'factures': _ecrire_facture}


def importer(desk, par, role, logiciel, domaine, texte):
    """Écrit les seules lignes « nouveau » d'un aperçu déjà vu, identique. Rien n'est supprimé ni remplacé ; chaque ligne passe par la
    fonction d'écriture existante du domaine et ses contrôles ; une ligne refusée par ces contrôles est rapportée, les autres restent."""
    a = apercu(desk, par, logiciel, domaine, texte, journaliser=False)
    if not _apercu_vu(desk, par, logiciel, domaine, a['empreinte']):
        _journal(desk, par, 'import_refuse', logiciel, {'domaine': domaine, 'empreinte': a['empreinte']})
        raise Stop('apercu_requis' if not _deja_vu(desk, par, logiciel, domaine) else 'apercu_change')
    ecrire = ECRIVAINS[domaine]
    ajoutes, refus = 0, []
    for n, statut, norm in a['_valeurs']:
        if statut != 'nouveau':
            continue
        try:
            ecrire(desk, par, role, logiciel, norm, 'integrations56129:%s:%s' % (a['empreinte'][:24], n))
            ajoutes += 1
        except Stop as ex:
            refus.append({'ligne': n, 'motif': _motif(str(ex))})
    compte = dict(a['compte'], ajoutes=ajoutes, refuses_a_l_ecriture=len(refus))
    _journal(desk, par, 'import', logiciel, {'domaine': domaine, 'empreinte': a['empreinte'], 'compte': compte})
    return {'compte': compte, 'refus': refus[:DETAIL_MAX], 'noreload': True,
            'message': 'Import terminé : %d ligne(s) ajoutée(s) ; %d doublon(s) et %d conflit(s) laissés de côté ; %d refusée(s). Rien n’a '
                       'été supprimé ni remplacé.' % (ajoutes, a['compte']['doublon'], a['compte']['conflit'], a['compte']['refuse'] + len(refus))}


def _deja_vu(desk, par, logiciel, domaine):
    for (details,) in desk.db.execute("SELECT details FROM integrations56129_journal WHERE par=? AND cible=? AND action='apercu'",
                                      (str(par)[:80], logiciel)):
        try:
            if json.loads(details).get('domaine') == domaine:
                return True
        except ValueError:
            continue
    return False


def _motif(code):
    code = code.split(':')[0]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001 — message générique
        return 'Ligne refusée par les contrôles du domaine (%s).' % code


# ===================================================================================================== IN2 : accords service par service
def empreinte_conditions(service):
    s = SERVICES[service]
    return _sha({'service': service, 'mode': s['mode'], 'conditions': s['conditions']})


def activable(service):
    """(activable, raison). Activable seulement : conditions lues et non exclusives, et un mode d'accès réellement branché (navigateur)."""
    s = SERVICES[service]
    c = s['conditions']
    if not c.get('url') or c.get('statut') == 'introuvable':
        return False, STATUTS_CONDITIONS['introuvable']
    if c['statut'] == 'interdit':
        if s['mode'] == 'connecteur':
            return False, STATUTS_CONDITIONS['interdit'] + ' Connecteur officiel documenté : branchement à réaliser (clé saisie par ' \
                          'l’administrateur) ' + A_VERIFIER + '.'
        return False, STATUTS_CONDITIONS['interdit']
    if s['mode'] != 'navigateur':
        return False, 'Aucun mode d’accès branché pour ce service.'
    return True, STATUTS_CONDITIONS['muet']


def _dernier_accord(desk, service):
    ensure_schema(desk)
    return desk.db.execute('SELECT action, empreinte, par, le, version_conditions FROM integrations56129_accords WHERE service=? '
                           'ORDER BY id DESC LIMIT 1', (service,)).fetchone()


def autorise(desk, service):
    """Vrai seulement si le service est activable ET si le dernier geste est un accord donné sur le résumé ACTUEL des conditions."""
    if service not in SERVICES or not activable(service)[0]:
        return False
    r = _dernier_accord(desk, service)
    return bool(r and r[0] == 'accord' and r[1] == empreinte_conditions(service))


def etat_service(desk, service):
    s = SERVICES[service]
    ok, raison = activable(service)
    r = _dernier_accord(desk, service)
    accord = None
    if r and r[0] == 'accord':
        accord = {'par': r[2], 'le': r[3], 'version': r[4], 'a_jour': r[1] == empreinte_conditions(service)}
    return {'service': service, 'nom': s['nom'], 'editeur': s['editeur'], 'site': s['site'], 'mode': s['mode'], 'activable': ok,
            'raison': raison, 'actif': autorise(desk, service), 'accord': accord, 'empreinte': empreinte_conditions(service),
            'conditions': {'url': s['conditions']['url'], 'version': s['conditions']['version'], 'statut': s['conditions']['statut'],
                           'lu_le': LU_LE, 'resume': [p['texte'] + ('' if p['explicite'] else ' (le texte est muet)') for p in
                                                       s['conditions']['resume']]},
            'connecteur': libelle(s['connecteur']) + ((' — ' + s['connecteur']['source']) if s['connecteur']['confirme'] else '')}


def accepter(desk, par, role, service, empreinte, lu):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if service not in SERVICES:
        raise Stop('service_inconnu')
    if not activable(service)[0]:
        raise Stop('non_activable')
    if lu is not True:
        raise Stop('lecture_requise')
    if str(empreinte or '') != empreinte_conditions(service):
        raise Stop('conditions_changees')
    ensure_schema(desk)
    desk.db.execute('INSERT INTO integrations56129_accords(service,mode,action,empreinte,version_conditions,par,le) VALUES(?,?,?,?,?,?,?)',
                    (service, SERVICES[service]['mode'], 'accord', empreinte, SERVICES[service]['conditions']['version'][:200],
                     str(par)[:80], _maintenant().isoformat(timespec='seconds')))
    desk.db.commit()
    _journal(desk, par, 'accord', service, {'empreinte': empreinte})
    out = etat_service(desk, service)
    out['message'] = 'Accord enregistré pour %s : service activé (navigateur supervisé, connexion par vous-même).' % SERVICES[service]['nom']
    return out


def retirer(desk, par, role, service):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if service not in SERVICES:
        raise Stop('service_inconnu')
    ensure_schema(desk)
    desk.db.execute('INSERT INTO integrations56129_accords(service,mode,action,par,le) VALUES(?,?,?,?,?)',
                    (service, SERVICES[service]['mode'], 'retrait', str(par)[:80], _maintenant().isoformat(timespec='seconds')))
    desk.db.commit()
    _journal(desk, par, 'retrait', service)
    out = etat_service(desk, service)
    out['message'] = 'Accord retiré : %s est désactivé.' % SERVICES[service]['nom']
    return out


# ===================================================================================================== IN2 : préparer, rapporter
def arret_enclenche(desk):
    """Arrêt d'urgence du cabinet (``pilotage56124``) ; illisible → considéré comme enclenché (échec fermé)."""
    try:
        from .pilotage56124 import arret
        return arret(desk) is not None
    except Exception:   # noqa: BLE001
        return True


def controle_dossier(desk, par, role, dossier):
    """Dossier visible par la personne et jamais réservé (service externe)."""
    if not dossier:
        return ''
    from .acces5697 import masques
    from .common import load_matters
    from .membres5650 import load
    if str(dossier) in masques(desk, (par, role)) or not any(str(m['id']) == str(dossier) for m in load_matters(desk.c, unfiltered=True)):
        raise Stop('dossier_absent')
    if str(dossier) in (load(desk.c['state_dir']).get('reserves') or {}):
        raise Stop('dossier_reserve')
    return str(dossier)


def pseudonymiser(desk, texte, dossier=''):
    from .model import pseudo_sources
    from .pseudo540 import preview
    pv = preview(pseudo_sources(desk.c), texte, dossier)
    return pv['sent'], [{'jeton': r['token'], 'original': r['original']} for r in pv['replacements']]


def preparer(desk, par, role, service, question, dossier=''):
    """Prépare une demande à un service activé : texte pseudonymisé (obligatoire), consignes de séance, adresse d'origine. Rien n'est
    envoyé ici : la séance est ouverte par le navigateur supervisé (``ordalie56113`` pour Ordalie), après « Autoriser »."""
    if role not in ROLES_IA:
        raise Stop('role_insuffisant')
    if service not in SERVICES:
        raise Stop('service_inconnu')
    if not autorise(desk, service):
        raise Stop('service_inactif')
    if arret_enclenche(desk):
        raise Stop('arret_urgence')
    question = str(question or '').strip()
    if not 3 <= len(question) <= MAX_QUESTION:
        raise Stop('question_invalide')
    mid = controle_dossier(desk, par, role, dossier)
    try:
        texte, table = pseudonymiser(desk, question, mid)
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — jamais de texte en clair par défaut
        raise Stop('pseudonymisation_impossible') from None
    s = SERVICES[service]
    _journal(desk, par, 'preparer', service, {'dossier': mid, 'longueur': len(texte), 'remplacements': len(table)})
    return {'service': service, 'nom': s['nom'], 'origine': s['origine'], 'module': s.get('module', 'navigateur5673'), 'dossier': mid,
            'texte_envoye': texte, 'remplacements': table, 'consignes': list(CONSIGNES), 'etat': 'a_autoriser',
            'message': 'Demande préparée pour %s, pseudonymisée (%d remplacement(s)) : rien n’est parti. Ouvrez la séance supervisée et '
                       'connectez-vous vous-même.' % (s['nom'], len(table))}


def retablir(texte, remplacements):
    for r in sorted(remplacements or [], key=lambda x: -len(str(x.get('jeton') or ''))):
        if r.get('jeton'):
            texte = texte.replace(str(r['jeton']), str(r.get('original') or ''))
    return texte


def deposer_note(desk, par, role, titre, texte, dossier):
    from . import notes56113
    return notes56113.creer(desk, par, role, titre=titre, texte=texte, dossier=dossier, partage='dossier')


def rapporter(desk, par, role, service, dossier, reponse, remplacements=None):
    """Range la réponse rapportée du service dans le dossier (note « à relire »), noms rétablis à partir de la table de la préparation."""
    if role not in ROLES_IA:
        raise Stop('role_insuffisant')
    if service not in SERVICES:
        raise Stop('service_inconnu')
    if not autorise(desk, service):
        raise Stop('service_inactif')
    reponse = str(reponse or '').strip()
    if not 1 <= len(reponse) <= MAX_REPONSE:
        raise Stop('reponse_invalide')
    mid = controle_dossier(desk, par, role, dossier)
    if not mid:
        raise Stop('dossier_absent')
    s = SERVICES[service]
    texte = ('Réponse de %s (service externe, conditions acceptées par le cabinet) — à relire avant tout usage.\n\n%s'
             % (s['nom'], retablir(reponse, remplacements)))
    note = deposer_note(desk, par, role, 'Réponse de %s — à relire' % s['nom'], texte, mid)
    _journal(desk, par, 'rapporter', service, {'dossier': mid, 'longueur': len(reponse)})
    return {'note': note, 'message': 'Réponse rangée dans le dossier (note à relire).'}


# ===================================================================================================== écran (Paramètres)
def _lien(prefix, route):
    return e(prefix + '/api440/' + PREFIXE + route, quote=True)


def _constats_html(constats):
    return '<ul>%s</ul>' % ''.join('<li>%s%s</li>' % (e(libelle(c)), (' <span class="ax-muted">(source : %s)</span>' % e(c['source']))
                                                     if c['confirme'] else '') for c in constats)


def section_html(desk, prefix, role):
    """Section « Intégrations » : registre lisible (administrateur, avocat) ; export, import et accords : administrateur seulement."""
    if role not in ROLES_LECTURE:
        return ''
    admin = role == 'administrateur'
    api = PREFIXE
    blocs = []
    for cle, L in LOGICIELS.items():
        gestes = ''
        if admin:
            gestes = ('<p>Exporter (CSV générique) : <a href="%s">tout (ZIP)</a> · %s</p>' % (
                _lien(prefix, 'export?logiciel=%s&domaine=tout' % cle),
                ' · '.join('<a href="%s">%s</a>' % (_lien(prefix, 'export?logiciel=%s&domaine=%s' % (cle, d)), d) for d in DOMAINES)))
        blocs.append('<details class="in129-logiciel" data-logiciel="%s"><summary>%s%s</summary>%s%s</details>' % (
            e(cle, quote=True), e(L['nom']), (' <span class="ax-muted">— %s</span>' % e(L['editeur'])) if L['editeur'] else '',
            _constats_html(L['constats']), gestes))
    imp = ''
    if admin:
        opts_l = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v['nom'])) for k, v in LOGICIELS.items())
        opts_d = ''.join('<option value="%s">%s</option>' % (d, d) for d in DOMAINES)
        modeles = ' · '.join('<a href="%s">%s</a>' % (_lien(prefix, 'modele?domaine=%s' % d), d) for d in DOMAINES)
        imp = ('<h3>Importer</h3><p class="ax-muted">L’aperçu vient toujours d’abord : lignes reconnues, doublons, conflits. Seules les lignes '
               'nouvelles sont écrites, après confirmation ; rien n’est supprimé ni remplacé. Modèles vides : %s. Fichier de plus de 2 Mo : '
               'déposez-le dans le dossier « %s » de l’état et indiquez son nom.</p>'
               '<form class="m5-form" data-api="%sapercu" data-result="#in129-rapport" autocomplete="off"><label>Logiciel d’origine '
               '<select name="logiciel">%s</select></label> <label>Données <select name="domaine">%s</select></label> '
               '<label>Fichier CSV <input type="file" class="m5-file" accept=".csv,.txt,text/csv" data-target="contenu"></label>'
               '<textarea name="contenu" hidden aria-label="Contenu du fichier CSV"></textarea> <label>ou fichier déposé <input name="fichier" maxlength="120"></label> '
               '<button class="ax-btn" type="submit">Voir l’aperçu</button> <button class="ax-btn ghost" type="submit" data-api="%simporter">'
               'Importer les lignes nouvelles</button></form><textarea id="in129-rapport" readonly rows="8" aria-label="Aperçu de l’import">'
               '</textarea>') % (modeles, DOSSIER_DEPOT, e(api, quote=True), opts_l, opts_d, e(api, quote=True))
    services = []
    for cle in SERVICES:
        st = etat_service(desk, cle)
        res = ''.join('<li>%s</li>' % e(x) for x in st['conditions']['resume'])
        etat = ('<span class="ax-badge">activé</span>' if st['actif'] else
                '<span class="ax-badge">non activable</span>' if not st['activable'] else '<span class="ax-badge">inactif</span>')
        accord = ''
        if st['accord']:
            accord = '<p class="ax-muted">Accord donné par %s le %s%s.</p>' % (e(st['accord']['par']), e(st['accord']['le'][:10]),
                                                                              '' if st['accord']['a_jour'] else ' (résumé modifié depuis : à relire)')
        geste = ''
        if admin and st['activable'] and not st['actif']:
            geste = ('<form class="m5-form" data-api="%saccord" data-reload="1"><input type="hidden" name="service" value="%s"><input '
                     'type="hidden" name="empreinte" value="%s"><label><input type="checkbox" name="lu"> J’ai lu le résumé des conditions '
                     'd’utilisation de %s et j’accepte, pour le cabinet, de l’utiliser par le navigateur supervisé.</label> <button '
                     'class="ax-btn" type="submit">Activer</button></form>') % (e(api, quote=True), e(cle, quote=True),
                                                                               e(st['empreinte'], quote=True), e(st['nom']))
        elif admin and st['actif']:
            geste = ('<form class="m5-form m5-inline" data-api="%sretrait" data-reload="1"><input type="hidden" name="service" value="%s">'
                     '<button class="ax-btn ghost" type="submit">Retirer l’accord</button></form>') % (e(api, quote=True), e(cle, quote=True))
        if st['actif'] and cle in ('haiku', 'hector'):   # 5.6.130 (lot NS)
            geste = '<p><a href="%s">Préparer une demande</a></p>' % e(prefix + '/navigateur#seances56130', quote=True) + geste
        services.append('<details class="in129-service" data-service="%s"><summary>%s %s</summary><p>Connecteur officiel : %s</p>'
                        '<p>Conditions : <a href="%s" rel="noopener noreferrer" target="_blank">%s</a> — %s (lues le %s).</p><ul>%s</ul>'
                        '<p>%s</p>%s%s</details>' % (
                            e(cle, quote=True), e(st['nom']), etat, e(st['connecteur']), e(st['conditions']['url'], quote=True),
                            e(st['conditions']['url']), e(st['conditions']['version']), LU_LE, res, e(st['raison']), accord, geste))
    consignes = ''.join('<li>%s</li>' % e(c) for c in CONSIGNES)
    return ('<section class="ax-card" id="integrations56129"><h2>Intégrations</h2>'
            '<h3>Logiciels de gestion de cabinet</h3><p class="ax-muted">Jamais de migration imposée : exporter et importer sont des gestes '
            'de l’administrateur. Aucun éditeur ne publie de format de reprise : l’export suit le CSV générique d’AxiorHub, à adapter. Un '
            'constat suivi de « %s » n’a pas pu être confirmé sur une source officielle de l’éditeur.</p>%s%s'
            '<h3>IA juridiques du cabinet</h3><p class="ax-muted">Activées service par service, après lecture du résumé de leurs conditions '
            'd’utilisation (décision du cabinet du 22 décembre 2026). Résumés paraphrasés, sans valeur d’avis juridique : la page officielle '
            'fait foi.</p><ul>%s</ul>%s</section>') % (e(A_VERIFIER), ''.join(blocs), imp, consignes, ''.join(services))


# ===================================================================================================== route
LECTURES = ('etat',)
TELECHARGEMENTS = ('export', 'modele')
GESTES_ADMIN = ('apercu', 'importer', 'accord', 'retrait')
GESTES_IA = ('preparer', 'rapporter')


def _reste(api):
    reste = str(api or '').split('?', 1)[0]
    return reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''


def allowed(role, method, api):
    reste = _reste(api)
    if method in ('GET', 'HEAD'):
        return (reste in LECTURES and role in ROLES_LECTURE) or (reste in TELECHARGEMENTS and role == 'administrateur')
    if method != 'POST':
        return False
    return (reste in GESTES_ADMIN and role == 'administrateur') or (reste in GESTES_IA and role in ROLES_IA)


def _json(out, statut='200 OK'):
    return {'status': statut, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    par, role = actor(env)
    reste = _reste(name)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if reste == 'etat':
                return _json({'logiciels': {k: {'nom': v['nom'], 'editeur': v['editeur'], 'constats': [libelle(c) for c in v['constats']]}
                                            for k, v in LOGICIELS.items()}, 'format': FORMAT_CSV,
                              'colonnes': {d: [c for c, _ in COLONNES[d]] for d in DOMAINES},
                              'services': [etat_service(desk, s) for s in SERVICES]})
            from urllib.parse import quote
            if reste == 'modele':
                d = str(args.get('domaine') or '')
                nom, corps, kind = 'modele-%s.csv' % d, modele(d), 'text/csv; charset=utf-8'
            else:
                nom, corps, kind = exporter(desk, par, str(args.get('logiciel') or 'generique'), str(args.get('domaine') or 'tout'))
            return {'status': '200 OK', 'kind': kind, 'body': corps, 'headers': [
                ('Cache-Control', 'private, no-store'), ('Content-Disposition', "attachment; filename*=UTF-8''" + quote(nom))]}
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'apercu':
            out = apercu(desk, par, str(d.get('logiciel') or ''), str(d.get('domaine') or ''), _source(desk, d))
            out.pop('_valeurs', None)
        elif reste == 'importer':
            out = importer(desk, par, role, str(d.get('logiciel') or ''), str(d.get('domaine') or ''), _source(desk, d))
        elif reste == 'accord':
            out = accepter(desk, par, role, str(d.get('service') or ''), d.get('empreinte'), d.get('lu'))
        elif reste == 'retrait':
            out = retirer(desk, par, role, str(d.get('service') or ''))
        elif reste == 'preparer':
            out = preparer(desk, par, role, str(d.get('service') or ''), d.get('question'), str(d.get('dossier') or ''))
        elif reste == 'rapporter':
            out = rapporter(desk, par, role, str(d.get('service') or ''), str(d.get('dossier') or ''), d.get('reponse'),
                            d.get('remplacements') if isinstance(d.get('remplacements'), list) else None)
        else:
            raise Stop('introuvable')
        return _json(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = ('403 Forbidden' if code in ('role_insuffisant', 'origine_ou_csrf_refuse', 'dossier_reserve') else
                  '404 Not Found' if code in ('introuvable', 'fichier_absent', 'dossier_absent', 'service_inconnu', 'logiciel_inconnu') else
                  '409 Conflict' if code in ('apercu_requis', 'apercu_change', 'conditions_changees', 'service_inactif', 'arret_urgence',
                                             'non_activable') else '422 Unprocessable Entity')
        message = MESSAGES.get(code)
        if message is None:
            try:
                from .erreurs5634 import explain
                message = explain(code)
            except Exception:   # noqa: BLE001
                message = 'Demande refusée.'
        return _json({'error': code, 'message': message}, statut)

"""5.6.120 (lot EC) : espace client de la version serveur — prolongement du dossier, pas un second logiciel.

Le client comprend où en est son dossier et fait ce qui lui est demandé, sans appeler le cabinet. Chaque élément visible du client est un
objet du dossier, explicitement publié par une personne du cabinet. Aucun second registre :

- **versions exactes** : une publication désigne une version du registre commun des livrables (``livrables5689`` : identifiant de document,
  de version, empreinte SHA-256), relue et validée par le cabinet (``partage_client56109.version_registre``) ; les octets servis sont relus
  et recomparés à l'empreinte (``partage_client56109.octets_version``) : modifier le projet interne ne remplace JAMAIS la version publiée ;
  une nouvelle version publiée s'affiche comme telle et l'ancienne reste consultable avec sa date ;
- **pièces demandées** : celles du registre existant (``remises5697`` / ``parcours5657``) adressées à cette personne ; un fichier déposé va
  dans la QUARANTAINE commune (``partages_client_quarantaine56109`` : nom neutralisé, type réel lu dans les octets, empreinte) et n'est
  classé dans le dossier que par la décision d'un avocat (routes existantes ``m56109/partage/quarantaine/<id>/classer|refuser``) ;
- **double authentification** : celle des comptes du cabinet (``totp5688``), dans une base de comptes À PART
  (``<état>/espace_client56120/comptes.sqlite3``) : un compte client n'est jamais un compte du cabinet, son cookie (chemin
  ``/espace-client``) n'est jamais une session du cabinet ; le code est OBLIGATOIRE (aucune session sans lui) ;
- **signature** : le bouton « Signer » n'existe que si le document a été envoyé en signature par le circuit ``signature56117`` ;
- **honoraires** : lus dans l'outil de facturation de référence (projection ``fin_externes5697`` d'Invoice Ninja, ou registre AxiorHub
  ``honoraires5697._factures`` si AxiorHub est la référence) ; aucun montant recalculé ici ;
- **transcription** des messages vocaux : sur le serveur du cabinet (``dictee56110.transcrire``), jamais un service externe.

Sécurité : comptes nommés, rôle client CLOISONNÉ (aucune page ni API du cabinet : les routes du client sont servies ici, avant
l'authentification du cabinet, et n'acceptent que le cookie du client) ; chaque lecture et chaque action relit côté serveur le droit sur
l'objet précis (accès, dossier, personne, publication) ; « inexistant » et « interdit » donnent la même page neutre ; deux personnes d'une
même société ont des accès séparés, par personne et par dossier ; historique de chaque publication, lecture, téléchargement, accord et
révocation (``ec_journal56120``) ; sessions courtes ; tentatives limitées ; aucune donnée personnelle dans les adresses (identifiants opaques).

Ce que dit ou dépose le client garde son origine (« déclaré par le client, le … ») et n'entre jamais dans les faits établis sans décision de
l'avocat ; aucune réponse ne part au client sans le geste d'une personne du cabinet ; l'IA ne fait que des propositions internes (et tout
fonctionne IA en pause). Aucune purge ni suppression automatique.

Compléments de l'avocat (cahier Québec § 15.10 et § 15.3) : le client choisit la langue de son espace (français ou anglais : libellés
seulement, par le système de traduction existant ; rien n'est déduit de la langue ni de l'adresse, ni droit ni règle) ; chaque accès a
une QUALITÉ — client, représentant autorisé (autorisation écrite exigée) ou tiers concerné (jamais les honoraires, ni confirmation, ni
accord, ni commentaire de projet) — avec ses droits propres, par dossier ; factures, règlements de factures et AVANCES sont toujours
distingués (une avance n'est jamais affichée comme le règlement d'une facture) ; états procéduraux en mots simples, « soumis au greffe »
n'étant jamais présenté comme « accepté » (un dépôt du client reste « en cours de vérification » jusqu'à la décision d'un avocat) ; durée
de conservation des publications réglable par le cabinet (au-delà : masquée pour le client, jamais supprimée).
"""
import base64
from datetime import date, datetime, time as dtime, timedelta, timezone
from email import policy as _policy
from email.parser import BytesParser
import hashlib
import hmac
from html import escape as e
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
from urllib.parse import parse_qs, quote
import uuid

from .common import Stop, fold
from . import espace_client56121 as _ec121   # 5.6.121 (lot EC2) : accusés de réception, avancement, questionnaire d'accueil

PREFIXE = 'm56120/espace/'
RACINE = '/espace-client'
ICONES = {'/static/axiorhub-icon-192.png': 'axiorhub-icon-192.png', '/static/axiorhub-icon.png': 'axiorhub-icon.png'}
COOKIE = 'axh_client56120'
COOKIE_ETAPE = 'axh_client56120_etape'
DOSSIER_ETAT = 'espace_client56120'
DB_NAME = 'comptes.sqlite3'
REGLAGE = 'espace_client56120:reglages'
DEFAUTS = {'actif': True, 'code_courriel': False, 'paiement': False}   # 5.6.123 : activé par défaut (décision de l’avocat du 17 décembre 2026) (le serveur reste exigé)
CONSERVATION_DEFAUT = 0            # jours de visibilité d'une publication pour le client ; 0 : tant que l'accès est ouvert (rien n'est jamais supprimé)
LANGUES = {'fr': 'Français', 'en': 'English'}   # choisie par le client ; ne change QUE les libellés (aucune règle, aucun droit déduit)
QUALITES = {'client': 'Client', 'representant': 'Représentant autorisé du client', 'tiers': 'Tiers concerné'}
ETATS_PROCEDURE = {'prepare': 'Préparé par le cabinet', 'signe': 'Signé', 'signifie': 'Signifié ou notifié à l’autre partie',
                   'soumis': 'Envoyé au tribunal : en attente d’acceptation par le greffe', 'accepte': 'Accepté par le greffe',
                   'justificatif': 'Accepté par le greffe ; justificatif conservé'}   # « soumis » n'est jamais « accepté » (cahier Québec § 15.3)
SESSION_MINUTES = 120              # durée absolue d'une session du client
INACTIVITE_MINUTES = 30            # session fermée après 30 minutes sans action
ETAPE_MINUTES = 10                 # entre le mot de passe et le code
INVITATION_HEURES = 48             # lien d'activation : usage unique, durée courte
CODE_COURRIEL_MINUTES = 10
MIN_MDP = 12
ROLES = ('administrateur', 'avocat', 'assistant')
VALIDEURS = ('administrateur', 'avocat')
RUBRIQUES = {'accueil': 'Accueil', 'echanges': 'Échanges', 'documents': 'Documents', 'honoraires': 'Honoraires', 'rendezvous': 'Rendez-vous'}
CATEGORIES = {'a_lire': 'À lire', 'a_signer': 'À signer', 'a_completer': 'À compléter', 'remis': 'Remis', 'recus': 'Reçus de vous'}
NATURES = {'document': 'Document', 'compte_rendu': 'Compte rendu', 'convention': 'Convention d’honoraires', 'note_interne': 'Note interne',
           'correspondance_confreres': 'Correspondance entre confrères', 'penal': 'Pièce de procédure pénale'}
SENSIBLES = ('note_interne', 'correspondance_confreres', 'penal')
AVERTISSEMENT_SENSIBLE = ('Ce document n’est pas publiable par défaut (note interne, correspondance entre confrères ou pièce de procédure pénale, '
                          'dont celles dont la remise est encadrée). Le publier est votre décision : vérifiez le secret professionnel, la '
                          'confidentialité des correspondances entre avocats et les règles de remise des pièces pénales.')
MENTION_ACCORD = 'Votre accord porte sur cette version exacte ; ce n’est pas une signature.'
MENTION_DECLARE = 'Déclaré par le client, le %s'
NEUTRE = 'Élément introuvable, ou action non permise.'
MAX_FICHIER = 6 * 1024 * 1024
MAX_CORPS = MAX_FICHIER * 2 + 200_000
MAX_DEPOTS_JOUR = 20                # fichiers déposés par accès et par jour
MAX_MESSAGES_HEURE = 30
MAX_TEXTE = 4000
IDENT = re.compile(r'^[A-Za-z0-9_-]{1,80}$')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')
COURRIEL = re.compile(r'^[^@\s<>"]{1,120}@[^@\s<>"]{1,120}\.[^@\s<>"]{2,40}$')
ROLES_CONTACT_CLIENT = ('client',)   # décision du 2026-12-09 : correspondants « client » ; représentants et tiers : désignés par l'avocat (ec_designations56120)
ETATS_MESSAGE = {'recu': 'Reçu', 'transcription_en_cours': 'Transcription en cours', 'transcription_disponible': 'Transcription disponible',
                 'transcription_indisponible': 'Transcription indisponible : le cabinet écoutera l’enregistrement', 'repondu': 'Réponse du cabinet'}
ETATS_DEPOT = {'quarantaine': 'Reçu : en cours de vérification par le cabinet', 'refuse': 'Refusé par le cabinet', 'classe': 'Accepté et classé par le cabinet'}
GENRES_PROPOSITION = {'resume': 'Résumé', 'classement': 'Classement', 'faits': 'Faits nouveaux (déclarés par le client)', 'questions': 'Questions à poser',
                      'projet_reponse': 'Projet de réponse'}
WAV = (b'RIFF',)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS ec_personnes56120(id TEXT PRIMARY KEY, cabinet TEXT NOT NULL, courriel TEXT NOT NULL, nom TEXT NOT NULL DEFAULT '',
  societe TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL CHECK(etat IN ('invitee','active','fermee')), cree_par TEXT NOT NULL, cree_le TEXT NOT NULL,
  active_le TEXT NOT NULL DEFAULT '', ferme_par TEXT NOT NULL DEFAULT '', ferme_le TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  maj_le TEXT NOT NULL, langue TEXT NOT NULL DEFAULT 'fr', UNIQUE(cabinet, courriel));
CREATE TABLE IF NOT EXISTS ec_acces56120(id TEXT PRIMARY KEY, personne_id TEXT NOT NULL, matter_id TEXT NOT NULL, rubriques TEXT NOT NULL,
  etat TEXT NOT NULL CHECK(etat IN ('actif','revoque')), fin_le TEXT NOT NULL DEFAULT '', documents_jusqu_au TEXT NOT NULL DEFAULT '',
  cree_par TEXT NOT NULL, cree_le TEXT NOT NULL, revoque_par TEXT NOT NULL DEFAULT '', revoque_le TEXT NOT NULL DEFAULT '',
  motif TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, maj_le TEXT NOT NULL, qualite TEXT NOT NULL DEFAULT 'client',
  autorisation TEXT NOT NULL DEFAULT '', UNIQUE(personne_id, matter_id));
CREATE INDEX IF NOT EXISTS ec_acces56120_dossier ON ec_acces56120(matter_id);
CREATE TABLE IF NOT EXISTS ec_invitations56120(id TEXT PRIMARY KEY, personne_id TEXT NOT NULL, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL,
  objet TEXT NOT NULL, corps TEXT NOT NULL, etat TEXT NOT NULL CHECK(etat IN ('preparee','envoyee','utilisee','annulee')), canal TEXT NOT NULL DEFAULT '',
  expire_le TEXT NOT NULL DEFAULT '', prepare_par TEXT NOT NULL, prepare_le TEXT NOT NULL, envoye_par TEXT NOT NULL DEFAULT '',
  envoye_le TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS ec_publications56120(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, personne_id TEXT NOT NULL,
  categorie TEXT NOT NULL CHECK(categorie IN ('a_lire','a_signer','a_completer','remis')), nature TEXT NOT NULL, item_id TEXT NOT NULL,
  document_id TEXT NOT NULL, version_id TEXT NOT NULL, sha256 TEXT NOT NULL CHECK(length(sha256)=64), taille INTEGER NOT NULL DEFAULT 0,
  titre TEXT NOT NULL, mot TEXT NOT NULL DEFAULT '', telechargeable INTEGER NOT NULL DEFAULT 1, accord_demande INTEGER NOT NULL DEFAULT 0,
  echeance TEXT NOT NULL DEFAULT '', garder_apres_fin INTEGER NOT NULL DEFAULT 0, decision_sensible TEXT NOT NULL DEFAULT '',
  etat TEXT NOT NULL CHECK(etat IN ('publiee','revoquee')), publie_par TEXT NOT NULL, publie_le TEXT NOT NULL, revoque_par TEXT NOT NULL DEFAULT '',
  revoque_le TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, UNIQUE(acces_id, document_id, version_id));
CREATE INDEX IF NOT EXISTS ec_publications56120_acces ON ec_publications56120(acces_id, publie_le);
CREATE TABLE IF NOT EXISTS ec_etat_dossier56120(acces_id TEXT PRIMARY KEY, matter_id TEXT NOT NULL, etape TEXT NOT NULL DEFAULT '',
  prochaine TEXT NOT NULL DEFAULT '', redige_par TEXT NOT NULL, redige_le TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS ec_informations56120(acces_id TEXT PRIMARY KEY, matter_id TEXT NOT NULL, champs TEXT NOT NULL, empreinte TEXT NOT NULL,
  publie_par TEXT NOT NULL, publie_le TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS ec_actes56120(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, personne_id TEXT NOT NULL,
  genre TEXT NOT NULL CHECK(genre IN ('confirmation','correction','accord','commentaire')), publication_id TEXT NOT NULL DEFAULT '',
  document_id TEXT NOT NULL DEFAULT '', version_id TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', passage TEXT NOT NULL DEFAULT '',
  texte TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL DEFAULT 'client', quand TEXT NOT NULL,
  traite_par TEXT NOT NULL DEFAULT '', traite_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ec_messages56120(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, personne_id TEXT NOT NULL,
  sens TEXT NOT NULL CHECK(sens IN ('client','cabinet')), genre TEXT NOT NULL CHECK(genre IN ('texte','vocal')), texte TEXT NOT NULL DEFAULT '',
  fichier TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL DEFAULT '', taille INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL DEFAULT '',
  transcription TEXT NOT NULL DEFAULT '', transcrit_le TEXT NOT NULL DEFAULT '', en_reponse_a TEXT NOT NULL DEFAULT '',
  brouillon INTEGER NOT NULL DEFAULT 0, auteur TEXT NOT NULL, cree_le TEXT NOT NULL, envoye_par TEXT NOT NULL DEFAULT '', envoye_le TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS ec_messages56120_acces ON ec_messages56120(acces_id, cree_le);
CREATE TABLE IF NOT EXISTS ec_propositions56120(id TEXT PRIMARY KEY, matter_id TEXT NOT NULL, acces_id TEXT NOT NULL, source_genre TEXT NOT NULL,
  source_id TEXT NOT NULL, genre TEXT NOT NULL, contenu TEXT NOT NULL, etat TEXT NOT NULL CHECK(etat IN ('proposee','retenue','ecartee')),
  cree_le TEXT NOT NULL, decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ec_ia_attente56120(source_genre TEXT NOT NULL, source_id TEXT NOT NULL, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL,
  etat TEXT NOT NULL DEFAULT 'attente', essais INTEGER NOT NULL DEFAULT 0, cree_le TEXT NOT NULL, PRIMARY KEY(source_genre, source_id));
CREATE TABLE IF NOT EXISTS ec_creneaux56120(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL,
  mode TEXT NOT NULL DEFAULT 'cabinet', lieu TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL CHECK(etat IN ('ouvert','demande','confirme','annule')),
  ouvert_par TEXT NOT NULL, ouvert_le TEXT NOT NULL, demande_le TEXT NOT NULL DEFAULT '', confirme_par TEXT NOT NULL DEFAULT '',
  confirme_le TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS ec_visites56120(acces_id TEXT PRIMARY KEY, derniere TEXT NOT NULL, precedente TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS ec_journal56120(id INTEGER PRIMARY KEY AUTOINCREMENT, quand TEXT NOT NULL, matter_id TEXT NOT NULL DEFAULT '',
  acces_id TEXT NOT NULL DEFAULT '', personne_id TEXT NOT NULL DEFAULT '', acteur TEXT NOT NULL, evenement TEXT NOT NULL, objet TEXT NOT NULL DEFAULT '',
  details TEXT NOT NULL DEFAULT '{}');
CREATE INDEX IF NOT EXISTS ec_journal56120_dossier ON ec_journal56120(matter_id, quand);
CREATE TABLE IF NOT EXISTS ec_procedure56120(id TEXT PRIMARY KEY, acces_id TEXT NOT NULL, matter_id TEXT NOT NULL, libelle TEXT NOT NULL,
  etat TEXT NOT NULL CHECK(etat IN ('prepare','signe','signifie','soumis','accepte','justificatif')), jour TEXT NOT NULL DEFAULT '',
  maj_par TEXT NOT NULL, maj_le TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS ec_designations56120(id TEXT PRIMARY KEY, matter_id TEXT NOT NULL, courriel TEXT NOT NULL, nom TEXT NOT NULL DEFAULT '',
  qualite TEXT NOT NULL CHECK(qualite IN ('representant','tiers')), autorisation TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL CHECK(etat IN ('active','retiree')),
  designe_par TEXT NOT NULL, designe_le TEXT NOT NULL, retire_par TEXT NOT NULL DEFAULT '', retire_le TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1, UNIQUE(matter_id, courriel));
CREATE TABLE IF NOT EXISTS ec_recus56120(acteur TEXT NOT NULL, cle TEXT NOT NULL, nature TEXT NOT NULL, empreinte TEXT NOT NULL, etat TEXT NOT NULL,
  resultat TEXT NOT NULL DEFAULT '{}', cree_le TEXT NOT NULL, PRIMARY KEY(acteur, cle));
'''
TABLES = ('ec_designations56120', 'ec_procedure56120', 'ec_personnes56120', 'ec_acces56120', 'ec_invitations56120', 'ec_publications56120', 'ec_etat_dossier56120', 'ec_informations56120',
          'ec_actes56120', 'ec_messages56120', 'ec_propositions56120', 'ec_ia_attente56120', 'ec_creneaux56120', 'ec_visites56120',
          'ec_journal56120', 'ec_recus56120') + _ec121.TABLES   # 5.6.121 (lot EC2)
# Réversibilité (``export5688.MODULES_DECLARANTS``) : tout ce que le cabinet a publié, reçu, décidé, et l'historique ; aucun secret (les mots
# de passe, sessions, invitations et secrets de la double authentification sont dans la base de comptes à part, jamais exportée).
EXPORT = (('espace_client', 'personnes_de_l_espace_client', 'ec_personnes56120', 'desk.sqlite3', None),
          ('espace_client', 'acces_a_l_espace_client', 'ec_acces56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'invitations_espace_client', 'ec_invitations56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'publications_au_client', 'ec_publications56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'etat_du_dossier_pour_le_client', 'ec_etat_dossier56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'informations_a_confirmer', 'ec_informations56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'confirmations_accords_commentaires', 'ec_actes56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'echanges_avec_le_client', 'ec_messages56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'propositions_internes', 'ec_propositions56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'creneaux_de_rendez_vous', 'ec_creneaux56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'historique_espace_client', 'ec_journal56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'etats_procedure_pour_le_client', 'ec_procedure56120', 'desk.sqlite3', 'matter_id'),
          ('espace_client', 'representants_et_tiers_designes', 'ec_designations56120', 'desk.sqlite3', 'matter_id')) + _ec121.EXPORT   # 5.6.121 (lot EC2)
EXPORT_EXCLUES = (('ec_ia_attente56120', 'File technique des propositions internes à préparer (aucun contenu propre ; les propositions sont exportées).'),
                  ('ec_visites56120', 'Date de dernière visite du client (affichage « nouveau depuis votre dernière visite ») : technique.'),
                  ('ec_recus56120', 'Reçus d’idempotence (réponses déjà rendues), sans contenu propre.'),
                  ('identifiants', 'Base séparée des comptes clients (espace_client56120/comptes.sqlite3) : secrets d’authentification, jamais dans un export.'),
                  ('invitations', 'Base séparée des comptes clients (espace_client56120/comptes.sqlite3) : secrets d’authentification, jamais dans un export.'),
                  ('codes_courriel', 'Base séparée des comptes clients (espace_client56120/comptes.sqlite3) : secrets d’authentification, jamais dans un export.'),
                  ('etapes', 'Base séparée des comptes clients (espace_client56120/comptes.sqlite3) : secrets d’authentification, jamais dans un export.'),
                  ('sessions', 'Base séparée des comptes clients (espace_client56120/comptes.sqlite3) : secrets d’authentification, jamais dans un export.')) + _ec121.EXPORT_EXCLUES   # 5.6.120 : tables de la base des comptes clients ; 5.6.121 (lot EC2)

STATUTS = {'courriel_refuse': '409 Conflict', 'introuvable': '404 Not Found', 'route_inconnue': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'action_reservee_a_une_personne': '403 Forbidden', 'acteur_requis': '403 Forbidden', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'operation_en_cours': '409 Conflict', 'deja_publiee': '409 Conflict', 'invitation_deja_envoyee': '409 Conflict',
           'espace_client_desactive': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large', 'controle_acces_indisponible': '503 Service Unavailable',
           'registre_occupe': '503 Service Unavailable', 'envoi_courriel_non_configure': '503 Service Unavailable',
           'transcription_non_relancable': '409 Conflict', 'enregistrement_vocal_illisible': '409 Conflict'}   # 5.6.121 (B120-05)
MESSAGES = {
    'introuvable': NEUTRE,
    'route_inconnue': NEUTRE,
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'action_reservee_a_une_personne': 'Ce qui part vers le client est décidé par une personne du cabinet : un automatisme ou un modèle ne peut pas le déclencher.',
    'version_perimee': 'L’élément a changé depuis votre affichage : rechargez la page. Rien n’a été modifié.',
    'cle_reutilisee': 'Cette demande a déjà servi pour un autre contenu : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'operation_en_cours': 'La même demande est déjà en cours : patientez puis rechargez.',
    'espace_client_desactive': 'L’espace client n’est pas activé pour ce cabinet (Paramètres › Espace client).',
    'personne_hors_contacts': 'Choisissez la personne parmi les contacts du client de ce dossier (adresse électronique connue).',
    'courriel_invalide': 'Adresse électronique invalide.',
    'nom_requis': 'Indiquez le nom de la personne.',
    'rubrique_requise': 'Choisissez au moins une rubrique visible par le client.',
    'rubrique_inconnue': 'Rubrique inconnue.',
    'date_invalide': 'Date invalide.',
    'personne_fermee': 'Le compte de cette personne est fermé : rouvrez-le avant de l’inviter.',
    'invitation_deja_envoyee': 'Cette invitation est déjà envoyée : préparez-en une nouvelle si besoin.',
    'lien_absent_du_courriel': 'Le courriel doit contenir une fois « {lien} » : le lien d’activation y sera inséré à l’envoi.',
    'objet_requis': 'Indiquez l’objet du courriel.',
    'envoi_courriel_non_configure': 'L’envoi de courriels n’est pas configuré : choisissez « Afficher le lien à transmettre » ou configurez l’envoi.',
    'acces_revoque': 'Cet accès est révoqué.',
    'categorie_inconnue': 'Catégorie inconnue.',
    'nature_inconnue': 'Nature de document inconnue.',
    'decision_sensible_requise': AVERTISSEMENT_SENSIBLE + ' Cochez « Je décide de publier ce document » et indiquez la raison.',
    'justification_requise': 'Indiquez la raison de cette publication (10 caractères au moins).',
    'deja_publiee': 'Cette version est déjà publiée pour cette personne.',
    'version_non_approuvee': 'Seule une version relue et validée par le cabinet peut être publiée.',
    'version_sans_empreinte': 'Cette version n’a pas d’empreinte vérifiée : elle ne peut pas être publiée.',
    'version_hors_dossier': 'Cette version n’appartient pas à ce dossier.',
    'version_modifiee_depuis_l_approbation': 'Le fichier stocké ne correspond plus à la version publiée : il n’est pas servi.',
    'motif_requis': 'Indiquez le motif.',
    'conservation_invalide': 'Durée de conservation invalide : 0 (tant que l’accès est ouvert) à 3 650 jours.',
    'qualite_inconnue': 'Qualité inconnue : client, représentant autorisé ou tiers concerné.',
    'autorisation_requise': 'Indiquez l’autorisation du représentant (mandat, délégation, décision), 10 caractères au moins.',
    'action_reservee_au_client': 'Cette action est réservée au client ou à son représentant autorisé.',
    'langue_inconnue': 'Langue non proposée.',
    'qualite_non_designee': 'Cette personne n’a pas cette qualité sur le dossier : un représentant autorisé ou un tiers concerné se désigne d’abord sur le dossier.',
    'deja_contact_client': 'Cette adresse est déjà un correspondant « client » du dossier : elle s’invite comme client.',
    'designation_introuvable': NEUTRE,
    'courriel_refuse': 'La politique des données du cabinet refuse l’envoi de ce courriel : rien n’est parti. Vous pouvez choisir « Ne pas envoyer : afficher le lien à transmettre ».',
    'texte_requis': 'Écrivez votre message.',
    'texte_trop_long': 'Texte trop long.',
    'champ_invalide': 'Champ invalide.',
    'champs_requis': 'Indiquez au moins une information à faire confirmer.',
    'message_introuvable': NEUTRE,
    'deja_envoye': 'Ce message est déjà envoyé au client.',
    'deja_decide': 'Cet élément a déjà été traité.',
    'creneau_invalide': 'Créneau invalide : la fin doit suivre le début, dans l’avenir.',
    'requete_trop_longue': 'Requête trop longue.',
    'controle_acces_indisponible': 'Contrôle des droits indisponible : rien n’est affiché ni modifié.',
    'registre_occupe': 'Registre occupé : réessayez dans un instant.',
    # 5.6.121 (audit 5.6.120, B120-05) : « Réessayer la transcription »
    'transcription_non_relancable': 'Seul un message vocal dont la transcription est indisponible peut être relancé ; celui-ci est déjà en file ou transcrit. '
                                    'Rien n’a été modifié.',
    'enregistrement_vocal_illisible': 'L’enregistrement de ce message vocal est introuvable ou altéré : la transcription ne peut pas être relancée. '
                                      'Rien n’a été modifié.',
    # côté client (pages)
    'identifiants_incorrects': 'Adresse ou mot de passe incorrect.',
    'trop_de_tentatives': 'Trop de tentatives : réessayez dans 15 minutes.',
    'code_incorrect': 'Code incorrect, ou déjà utilisé : attendez le code suivant de votre application.',
    'code_double_authentification_incorrect': 'Code incorrect : vérifiez l’heure de votre téléphone et saisissez le code affiché.',
    'mot_de_passe_trop_court': 'Mot de passe trop court : 12 caractères au moins.',
    'mots_de_passe_differents': 'Les deux saisies du mot de passe sont différentes.',
    'mot_de_passe_trop_simple': 'Mot de passe trop simple : n’utilisez pas votre adresse électronique.',
    'lien_expire': 'Ce lien n’est plus valable : demandez au cabinet une nouvelle invitation.',
    'origine_refusee': 'Formulaire refusé : rouvrez la page depuis l’adresse de l’espace client.',
    'fichier_requis': 'Choisissez un fichier.',
    'fichier_invalide': 'Fichier illisible.',
    'fichier_trop_volumineux': 'Fichier trop volumineux (6 Mo au plus).',
    'type_fichier_refuse': 'Type de fichier refusé : PDF, image, document bureautique ou texte seulement (le contenu doit correspondre à l’extension).',
    'trop_de_fichiers': 'Trop de fichiers déposés aujourd’hui : réessayez demain ou contactez le cabinet.',
    'trop_de_messages': 'Trop de messages envoyés en une heure : réessayez plus tard.',
    'audio_invalide': 'Enregistrement illisible : réessayez (format WAV attendu).',
    'deja_fait': 'C’est déjà fait : merci.',
    'serveur_charge': 'Le serveur est très chargé : réessayez dans un instant.',
    'envoi_code_impossible': 'Le code par courriel n’a pas pu être envoyé : utilisez votre application d’authentification.',
}
MESSAGES.update(_ec121.MESSAGES)   # 5.6.121 (lot EC2)
STATUTS.update(_ec121.STATUTS)


# ================================================================================================ outils
_PRET = set()
_PRET_VERROU = threading.Lock()


def ensure_schema(desk):
    """Démarrage (``Desk._prepare``) et première requête : tables du lot ; sans changement, aucune écriture."""
    cle = (str(desk.c.get('state_dir')) if isinstance(getattr(desk, 'c', None), dict) else '', id(desk.db))
    if cle in _PRET:
        return
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)
        desk.db.commit()
    for table, colonne, definition in (('ec_personnes56120', 'langue', "TEXT NOT NULL DEFAULT 'fr'"), ('ec_acces56120', 'qualite', "TEXT NOT NULL DEFAULT 'client'"),
                                       ('ec_acces56120', 'autorisation', "TEXT NOT NULL DEFAULT ''")):
        if colonne not in {r[1] for r in desk.db.execute('PRAGMA table_info(%s)' % table)}:   # migration additive (rien de réécrit)
            try:
                desk.db.execute('ALTER TABLE %s ADD COLUMN %s %s' % (table, colonne, definition))
                desk.db.commit()
            except sqlite3.OperationalError:
                pass
    _ec121.ensure_schema(desk)   # 5.6.121 (lot EC2) : tables des compléments (migration additive)
    with _PRET_VERROU:
        if len(_PRET) > 256:
            _PRET.clear()
        _PRET.add(cle)


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _maintenant_dt():
    return datetime.now(timezone.utc)


def sha(*morceaux):
    return hashlib.sha256('|'.join(str(m) for m in morceaux).encode('utf-8')).hexdigest()


def canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _P():
    from . import partage_client56109
    return partage_client56109


def cabinet(desk):
    return _P().cabinet(desk)


def texte(valeur, maxi, code='champ_invalide'):
    v = str(valeur if valeur is not None else '').replace('\x00', '').replace('\r\n', '\n').strip()
    if len(v) > maxi:
        raise Stop('texte_trop_long' if code == 'champ_invalide' else code)
    if any(ord(c) < 32 and c not in '\t\n' for c in v):
        raise Stop(code)
    return v


def _jour(valeur, requis=False):
    v = str(valeur or '').strip()[:10]
    if not v:
        if requis:
            raise Stop('date_invalide')
        return ''
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        raise Stop('date_invalide') from None


def _aujourdhui(desk):
    return datetime.now(_P().tz(desk)).date()


def _date_lisible(desk, iso):
    """« 08/12/2026 à 14 h 05 » au fuseau du cabinet ; une date seule reste une date."""
    if not iso:
        return ''
    try:
        if len(iso) <= 10:
            return date.fromisoformat(iso).strftime('%d/%m/%Y')
        d = datetime.fromisoformat(iso).astimezone(_P().tz(desk))
        return d.strftime('%d/%m/%Y à %H h %M')
    except ValueError:
        return str(iso)[:16]


def reglages(desk):
    valeur = desk.settings(REGLAGE, {}) or {}
    out = dict(DEFAUTS)
    out.update({k: valeur[k] is True for k in DEFAUTS if k in valeur})
    try:
        out['conservation_jours'] = max(0, min(3650, int(valeur.get('conservation_jours') or CONSERVATION_DEFAUT)))
    except (TypeError, ValueError):
        out['conservation_jours'] = CONSERVATION_DEFAUT
    return out


def enregistrer_reglages(desk, acteur_, data):
    a = _acteur(acteur_)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    _personne(desk, a)
    out = reglages(desk)
    for k in DEFAUTS:
        if k in data:
            out[k] = data[k] is True
    if 'conservation_jours' in data:
        try:
            jours = int(str(data['conservation_jours'] or 0))
        except ValueError:
            raise Stop('conservation_invalide') from None
        if not 0 <= jours <= 3650:
            raise Stop('conservation_invalide')
        out['conservation_jours'] = jours
    complements = _ec121.enregistrer_reglages(desk, a, data)   # 5.6.121 (lot EC2) : questionnaire, accusés, avancement (clés du lot seulement)
    desk.setting(REGLAGE, out)
    _journal(desk, '', '', '', a.compte, 'reglages', '', {**out, **complements})
    return out


def enabled(auth):
    """Version serveur seulement : un poste seul ou l'application Nextcloud n'exposent rien."""
    from . import connexion5648
    return connexion5648.enabled(auth)


def _journal(desk, matter, acces, personne_, acteur, evenement, objet='', details=None, commit=True):
    desk.db.execute('INSERT INTO ec_journal56120(quand,matter_id,acces_id,personne_id,acteur,evenement,objet,details) VALUES(?,?,?,?,?,?,?,?)',
                    (maintenant(), str(matter or ''), str(acces or ''), str(personne_ or ''), str(acteur or '')[:160], evenement, str(objet or '')[:120],
                     canon(details or {})))
    if commit:
        desk.db.commit()


def _nouvel_id(prefixe):
    return prefixe + '-' + uuid.uuid4().hex[:24]


def _registre(desk, mid):
    from .gestion5697 import _registre as reg
    return reg(desk, str(mid))


def _titre_dossier(m):
    from .common import matter_display
    return matter_display(m) if m else ''


# ------------------------------------------------------------------------------------------------ acteurs du cabinet
def _acteur(acteur_):
    return _P().acteur(acteur_)


def _personne(desk, a):
    """Ce qui part vers le client est le geste d'une personne du cabinet."""
    _P().personne(desk, a)


def _valideur(a):
    if a.role not in VALIDEURS:
        raise Stop('role_insuffisant')


def _dossier_cabinet(desk, a, mid):
    return _P().dossier(desk, a, mid)


def _executer(desk, compte, cle, nature, parametres, fn):
    return _P().executer(desk, 'ec_recus56120', compte, cle, nature, parametres, fn)


def _version(row, attendue):
    try:
        attendue = int(str(attendue))
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != int(row['version']):
        raise Stop('version_perimee')


# ================================================================================================ base des comptes du client (à part)
def _base_comptes(state_dir):
    p = Path(state_dir) / DOSSIER_ETAT
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


COMPTES_SCHEMA = '''
CREATE TABLE IF NOT EXISTS identifiants(personne_id TEXT PRIMARY KEY, sel TEXT NOT NULL, empreinte TEXT NOT NULL, defini_le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, personne_id TEXT NOT NULL, csrf TEXT NOT NULL, mfa INTEGER NOT NULL DEFAULT 0,
  cree TEXT NOT NULL, expire TEXT NOT NULL, vu TEXT NOT NULL, client TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS sessions_personne ON sessions(personne_id);
CREATE TABLE IF NOT EXISTS invitations(token_hash TEXT PRIMARY KEY, personne_id TEXT NOT NULL, invitation_id TEXT NOT NULL, expire TEXT NOT NULL,
  utilise TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS etapes(token_hash TEXT PRIMARY KEY, personne_id TEXT NOT NULL, genre TEXT NOT NULL, csrf TEXT NOT NULL, expire TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS codes_courriel(personne_id TEXT PRIMARY KEY, sel TEXT NOT NULL, empreinte TEXT NOT NULL, expire TEXT NOT NULL);
'''


def comptes(state_dir):
    """Base des comptes du client : mots de passe (scrypt), sessions, invitations (jetons hachés), double authentification (``totp5688``)."""
    from . import totp5688
    path = _base_comptes(state_dir) / DB_NAME
    db = sqlite3.connect(str(path), timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript(COMPTES_SCHEMA + totp5688.SCHEMA)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return db


def _hash_mdp(mdp, sel):
    return hashlib.scrypt(str(mdp).encode('utf-8'), salt=bytes.fromhex(sel), n=16384, r=8, p=1).hex()


def _th(jeton):
    return hashlib.sha256(str(jeton).encode()).hexdigest()


def proprietaire(personne_id):
    """Propriétaire de la double authentification : jamais confondu avec un compte du cabinet (« : » interdit dans leurs identifiants)."""
    return 'client:' + str(personne_id)


def _limite(db, portee, genre):
    from . import connexion5648
    return connexion5648._limited(db, portee, genre)


def _essai(db, *portees):
    from . import connexion5648
    connexion5648._attempt(db, *portees)


def _succes(db, portee):
    from . import connexion5648
    connexion5648.noter_succes(db, portee)
    db.commit()


def definir_mot_de_passe(db, personne_id, courriel, mdp, encore, commit=True):
    """Mot de passe choisi (scrypt salé) ; sessions précédentes fermées. ``commit=False`` (5.6.121, B120-07) : écrit dans la transaction de
    l'appelant, qui valide ou annule avec la réservation du lien d'invitation."""
    if len(str(mdp or '')) < MIN_MDP:
        raise Stop('mot_de_passe_trop_court')
    if str(mdp) != str(encore):
        raise Stop('mots_de_passe_differents')
    if fold(str(mdp)).strip() == fold(str(courriel)).strip() or fold(str(courriel).split('@')[0]) in fold(str(mdp)) and len(str(courriel).split('@')[0]) >= 6:
        raise Stop('mot_de_passe_trop_simple')
    sel = secrets.token_hex(16)
    db.execute('INSERT INTO identifiants(personne_id,sel,empreinte,defini_le) VALUES(?,?,?,?) ON CONFLICT(personne_id) DO UPDATE SET '
               'sel=excluded.sel, empreinte=excluded.empreinte, defini_le=excluded.defini_le', (personne_id, sel, _hash_mdp(mdp, sel), maintenant()))
    db.execute('DELETE FROM sessions WHERE personne_id=?', (personne_id,))     # nouveau mot de passe : sessions précédentes fermées
    if commit:
        db.commit()


def verifier_mot_de_passe(desk, db, courriel, mdp, client='inconnu'):
    """Personne active reconnue (rend sa ligne) ou Stop. Même calcul que le compte existe ou non ; essais limités par adresse et par poste."""
    cle = str(courriel or '').strip().lower()[:200]
    portees = ('ident:' + cle, 'ip:' + str(client)[:64])
    if _limite(db, portees[0], 'ident') or _limite(db, portees[1], 'ip'):
        raise Stop('trop_de_tentatives')
    p = desk.db.execute("SELECT * FROM ec_personnes56120 WHERE cabinet=? AND courriel=?", (cabinet(desk), cle)).fetchone()
    ident = db.execute('SELECT * FROM identifiants WHERE personne_id=?', (p['id'],)).fetchone() if p else None
    calcule = _hash_mdp(mdp, ident['sel'] if ident else '00' * 16)
    ok = bool(p and ident and p['etat'] == 'active' and hmac.compare_digest(calcule, ident['empreinte']))
    if not ok:
        _essai(db, *portees)
        raise Stop('identifiants_incorrects')
    _succes(db, portees[0])
    return dict(p)


def ouvrir_etape(db, personne_id, genre):
    jeton = secrets.token_urlsafe(32)
    db.execute('INSERT INTO etapes(token_hash,personne_id,genre,csrf,expire) VALUES(?,?,?,?,?)',
               (_th(jeton), personne_id, genre, secrets.token_urlsafe(24), (_maintenant_dt() + timedelta(minutes=ETAPE_MINUTES)).isoformat()))
    db.commit()
    return jeton


def lire_etape(db, jeton):
    if not jeton or len(jeton) > 200:
        return None
    return db.execute('SELECT * FROM etapes WHERE token_hash=? AND expire>?', (_th(jeton), _maintenant_dt().isoformat())).fetchone()


def fermer_etape(db, jeton):
    db.execute('DELETE FROM etapes WHERE token_hash=?', (_th(jeton),))
    db.commit()


def ouvrir_session(db, personne_id, client=''):
    """Session du client, seulement APRÈS le code : génération courante de la double authentification enregistrée."""
    from . import totp5688
    jeton = secrets.token_urlsafe(32)
    now = _maintenant_dt()
    db.execute('INSERT INTO sessions(token_hash,personne_id,csrf,mfa,cree,expire,vu,client) VALUES(?,?,?,?,?,?,?,?)',
               (_th(jeton), personne_id, secrets.token_urlsafe(24), totp5688.generation(db, proprietaire(personne_id)), now.isoformat(),
                (now + timedelta(minutes=SESSION_MINUTES)).isoformat(), now.isoformat(), str(client)[:64]))
    db.commit()
    return jeton


def session_personne(desk, db, jeton):
    """Personne de la session, ou None : session inconnue, expirée, inactive depuis 30 minutes, double authentification non active ou
    réinitialisée depuis, personne fermée. Le dernier passage est noté (une fois par minute au plus)."""
    from . import totp5688
    if not jeton or len(jeton) > 200:
        return None
    now = _maintenant_dt()
    row = db.execute('SELECT * FROM sessions WHERE token_hash=? AND expire>?', (_th(jeton), now.isoformat())).fetchone()
    if not row:
        return None
    try:
        vu = datetime.fromisoformat(row['vu'])
    except ValueError:
        return None
    if vu < now - timedelta(minutes=INACTIVITE_MINUTES):
        return None
    owner = proprietaire(row['personne_id'])
    if not totp5688.active(db, owner) or int(row['mfa']) != totp5688.generation(db, owner):
        return None                                           # aucune session sans le code à la génération en cours
    p = desk.db.execute("SELECT * FROM ec_personnes56120 WHERE id=? AND etat='active' AND cabinet=?", (row['personne_id'], cabinet(desk))).fetchone()
    if not p:
        return None
    if vu < now - timedelta(minutes=1):
        db.execute('UPDATE sessions SET vu=? WHERE token_hash=?', (now.isoformat(), row['token_hash']))
        db.commit()
    out = dict(p)
    out['csrf'] = row['csrf']
    out['session'] = row['token_hash']
    return out


def fermer_sessions(state_dir, personne_id):
    db = comptes(state_dir)
    try:
        db.execute('DELETE FROM sessions WHERE personne_id=?', (str(personne_id),))
        db.execute('DELETE FROM etapes WHERE personne_id=?', (str(personne_id),))
        db.commit()
    finally:
        db.close()


# ================================================================================================ contrôle d'accès (relu à chaque lecture)
def phase_acces(row, aujourdhui):
    """« ouvert », « documents_seulement » (fin de mission passée, documents gardés par décision de l'avocat) ou « ferme »."""
    if row['etat'] != 'actif':
        return 'ferme'
    jour = aujourdhui.isoformat()
    if row['fin_le'] and jour > row['fin_le']:
        if row['documents_jusqu_au'] and jour <= row['documents_jusqu_au']:
            return 'documents_seulement'
        return 'ferme'
    return 'ouvert'


def acces_client(desk, personne_id, acces_id, rubrique=None):
    """Porte unique : accès de CETTE personne, actif, dans ses dates, rubrique accordée, dossier existant. Tout refus : ``introuvable``."""
    if not IDENT.fullmatch(str(acces_id or '')) or not IDENT.fullmatch(str(personne_id or '')):
        raise Stop('introuvable')
    row = desk.db.execute("SELECT a.*, p.etat AS p_etat, p.courriel AS p_courriel, p.nom AS p_nom FROM ec_acces56120 a JOIN ec_personnes56120 p "
                          "ON p.id=a.personne_id WHERE a.id=? AND a.personne_id=? AND p.cabinet=?", (str(acces_id), str(personne_id), cabinet(desk))).fetchone()
    if not row or row['p_etat'] != 'active':
        raise Stop('introuvable')
    phase = phase_acces(row, _aujourdhui(desk))
    if phase == 'ferme':
        raise Stop('introuvable')
    rub = json.loads(row['rubriques'] or '{}')
    if rubrique is not None:
        if rubrique not in RUBRIQUES or not rub.get(rubrique) or (rubrique == 'honoraires' and row['qualite'] == 'tiers'):
            raise Stop('introuvable')
        if phase == 'documents_seulement' and rubrique != 'documents':
            raise Stop('introuvable')
    m = _registre(desk, row['matter_id'])
    if not m:
        raise Stop('introuvable')
    out = dict(row)
    out['phase'] = phase
    out['qualite'] = row['qualite'] if row['qualite'] in QUALITES else 'client'
    out['rub'] = {k: bool(rub.get(k)) and (phase == 'ouvert' or k == 'documents') and not (k == 'honoraires' and out['qualite'] == 'tiers') for k in RUBRIQUES}
    out['dossier'] = m
    return out


def acces_de_la_personne(desk, personne_id):
    """Accès ouverts de la personne (rubriques et dates relues), dans l'ordre de création."""
    out = []
    for r in desk.db.execute('SELECT id FROM ec_acces56120 WHERE personne_id=? ORDER BY cree_le', (str(personne_id),)):
        try:
            out.append(acces_client(desk, personne_id, r['id']))
        except Stop:
            continue
    return out


def publication_client(desk, acces, pub_id):
    """Publication visible : de CET accès, de CETTE personne, de CE dossier, publiée ; après la fin de mission, seulement celles gardées."""
    if not IDENT.fullmatch(str(pub_id or '')):
        raise Stop('introuvable')
    row = desk.db.execute("SELECT * FROM ec_publications56120 WHERE id=? AND acces_id=? AND personne_id=? AND matter_id=? AND etat='publiee'",
                          (str(pub_id), acces['id'], acces['personne_id'], acces['matter_id'])).fetchone()
    if not row or (acces['phase'] == 'documents_seulement' and not row['garder_apres_fin']) or not _dans_conservation(desk, row):
        raise Stop('introuvable')
    return dict(row)


def _dans_conservation(desk, row):
    """Durée de conservation réglée par le cabinet : au-delà, la publication n'est plus montrée au client ; elle reste au dossier et à l'export."""
    jours = reglages(desk)['conservation_jours']
    return not jours or row['publie_le'] >= (_maintenant_dt() - timedelta(days=jours)).isoformat(timespec='seconds')


def publications_visibles(desk, acces):
    rows = [dict(r) for r in desk.db.execute("SELECT * FROM ec_publications56120 WHERE acces_id=? AND personne_id=? AND matter_id=? AND etat='publiee' "
                                             "ORDER BY publie_le DESC, rowid DESC", (acces['id'], acces['personne_id'], acces['matter_id']))]
    if acces['phase'] == 'documents_seulement':
        rows = [r for r in rows if r['garder_apres_fin']]
    rows = [r for r in rows if _dans_conservation(desk, r)]
    # versions : la plus récente publication d'un même document est « actuelle », les autres restent consultables avec leur date
    vus = {}
    for r in rows:
        if r['document_id'] in vus:
            r['remplacee_par'] = vus[r['document_id']]
        else:
            vus[r['document_id']] = {'id': r['id'], 'publie_le': r['publie_le']}
            r['remplacee_par'] = None
        r['versions_publiees'] = sum(1 for x in rows if x['document_id'] == r['document_id'])
    return rows


def signature_de(desk, pub):
    """État de signature d'une version publiée (circuit ``signature56117``), retrouvée par son empreinte dans le même dossier ; ou None."""
    try:
        from . import signature56117 as S
        S.ensure_schema(desk)
        row = desk.db.execute('SELECT f.*, d.prestataire, d.etat AS etat_demande, d.id AS did FROM signature56117_fichiers f JOIN signature56117 d ON d.id=f.demande '
                              "WHERE f.sha=? AND (f.dossier=? OR d.dossier=?) AND d.etat<>'annulee' ORDER BY d.cree_le DESC LIMIT 1",
                              (pub['sha256'], pub['matter_id'], pub['matter_id'])).fetchone()
        if not row:
            return None
        etat = S._etat_fichier(desk, {'etat': row['etat_demande'], 'prestataire': row['prestataire']}, dict(row))
        return {'etat': etat, 'libelle': S.ETATS.get(etat, etat), 'prestataire': S.LIBELLES.get(row['prestataire'], row['prestataire'])}
    except (sqlite3.Error, ImportError, AttributeError, Stop):
        return None


def pieces_demandees(desk, acces):
    """Pièces demandées à CETTE personne (registre ``parcours5657`` / ``remises5697`` : destinataire = son adresse), avec ses dépôts."""
    out = []
    try:
        from . import parcours5657
        parcours5657.ensure_schema(desk)
        rows = desk.db.execute('SELECT r.id FROM p57_requests r JOIN pieces_suivi5697 s ON s.request=r.id WHERE r.matter=? AND lower(s.destinataire)=? '
                               'ORDER BY r.created DESC LIMIT 20', (acces['matter_id'], acces['p_courriel'])).fetchall()
    except sqlite3.Error:
        return []
    for r in rows:
        try:
            req = parcours5657.request(desk, r['id'])
        except Stop:
            continue
        for it in req['items']:
            ref = 'p57:%s:%s' % (req['id'], it['item'])
            depots = [dict(q) for q in desk.db.execute('SELECT id,nom_neutralise,taille,etat,recu_le FROM partages_client_quarantaine56109 WHERE partage_id=? AND demande_id=? '
                                                       'ORDER BY recu_le', (acces['id'], ref))]
            etat = it['state']
            if etat == 'abandonnee':
                continue
            out.append({'ref': ref, 'demande': req['id'], 'item': it['item'], 'libelle': it['label'], 'depots': depots,
                        'fait': etat in ('rapprochee', 'recue'), 'accepte': etat == 'rapprochee'})
    return out


def depots_client(desk, acces):
    return [dict(q) for q in desk.db.execute('SELECT id,demande_id,nom_neutralise,type_reel,taille,sha256,etat,motif,recu_le FROM partages_client_quarantaine56109 '
                                             'WHERE partage_id=? AND matter_id=? ORDER BY recu_le DESC', (acces['id'], acces['matter_id']))]


def actes(desk, acces, genre=None):
    sql, args = 'SELECT * FROM ec_actes56120 WHERE acces_id=? AND personne_id=?', [acces['id'], acces['personne_id']]
    if genre:
        sql += ' AND genre=?'
        args.append(genre)
    return [dict(r) for r in desk.db.execute(sql + ' ORDER BY quand DESC', args)]


def accord_donne(desk, acces, pub):
    return desk.db.execute("SELECT quand FROM ec_actes56120 WHERE acces_id=? AND personne_id=? AND genre='accord' AND publication_id=? AND sha256=?",
                           (acces['id'], acces['personne_id'], pub['id'], pub['sha256'])).fetchone()


def informations(desk, acces):
    row = desk.db.execute('SELECT * FROM ec_informations56120 WHERE acces_id=?', (acces['id'],)).fetchone()
    if not row:
        return None
    out = dict(row)
    out['champs'] = json.loads(row['champs'] or '[]')
    conf = desk.db.execute("SELECT quand FROM ec_actes56120 WHERE acces_id=? AND personne_id=? AND genre='confirmation' AND empreinte=? ORDER BY quand DESC LIMIT 1",
                           (acces['id'], acces['personne_id'], row['empreinte'])).fetchone()
    out['confirme_le'] = conf['quand'] if conf else ''
    return out


def etat_dossier(desk, acces):
    row = desk.db.execute('SELECT * FROM ec_etat_dossier56120 WHERE acces_id=?', (acces['id'],)).fetchone()
    return dict(row) if row else None


def messages(desk, acces, brouillons=False):
    sql = 'SELECT * FROM ec_messages56120 WHERE acces_id=? AND personne_id=?' + ('' if brouillons else ' AND brouillon=0')
    return [dict(r) for r in desk.db.execute(sql + ' ORDER BY cree_le, rowid', (acces['id'], acces['personne_id']))]


def creneaux(desk, acces):
    return [dict(r) for r in desk.db.execute("SELECT * FROM ec_creneaux56120 WHERE acces_id=? AND etat<>'annule' ORDER BY debut", (acces['id'],))]


def factures(desk, acces):
    """Honoraires lus dans l'outil de référence, tels quels (aucun calcul ici). Rend ``{source, libelle, maj, factures, avertissement}``."""
    from . import honoraires5697 as hon
    try:
        etat = hon.etat_sources(desk)
    except (Stop, sqlite3.Error):
        return {'source': '', 'libelle': '', 'maj': '', 'factures': [], 'avances': [], 'reglements': [], 'avertissement': 'Honoraires momentanément indisponibles.'}
    mid = acces['matter_id']
    lignes, avances, reglements = [], [], []
    try:
        if etat['source'] == 'interne':
            hon._schemas(desk)
            types = {r['id']: r['subtype'] for r in desk.db.execute("SELECT id, COALESCE(json_extract(snapshot_json,'$.subtype'),'') AS subtype FROM b53_documents WHERE kind='facture' AND matter=?", (mid,))}
            for f in hon._factures(desk, [mid]):
                lignes.append({'numero': f['numero'], 'date': f['emise_le'], 'echeance': f['echeance'], 'montant': f['ttc_cents'], 'reste': f['solde_cents'], 'devise': f['devise'],
                               'genre': 'Facture de provision' if types.get(f['id']) == 'provision' else 'Facture'})
        else:
            numeros = {}
            for r in desk.db.execute("SELECT * FROM fin_externes5697 WHERE objet='facture' AND matter=? ORDER BY jour DESC", (mid,)):
                numeros[r['id_externe']] = r['numero']
                lignes.append({'numero': r['numero'], 'date': r['jour'], 'echeance': r['echeance'], 'montant': r['montant_cents'], 'reste': r['solde_cents'], 'devise': r['devise'],
                               'genre': 'Facture'})
            for r in desk.db.execute("SELECT * FROM fin_externes5697 WHERE objet='reglement' AND matter=? ORDER BY jour DESC", (mid,)):
                liens = json.loads(r['liens'] or '[]')
                if liens:
                    reglements.append({'numero': r['numero'], 'date': r['jour'], 'montant': r['montant_cents'], 'devise': r['devise'],
                                       'factures': ', '.join(numeros.get(str(x.get('facture')), str(x.get('facture'))) for x in liens)})
                else:                                           # avance (provision versée) : jamais présentée comme le règlement d'une facture
                    avances.append({'numero': r['numero'], 'date': r['jour'], 'montant': r['montant_cents'], 'devise': r['devise']})
    except (sqlite3.Error, ValueError):
        lignes, avances, reglements = [], [], []
    avert = ''
    if etat['source'] != 'interne' and not etat.get('verifiable'):
        avert = 'Montants tels que transmis par %s lors de la dernière mise à jour (%s) : le cabinet les vérifie.' % (
            etat.get('libelle') or etat['source'], _date_lisible(desk, etat.get('derniere_synchro') or '') or 'jamais')
    return {'source': etat['source'], 'libelle': etat.get('libelle') or '', 'maj': etat.get('derniere_synchro') or '', 'factures': lignes, 'avances': avances,
            'reglements': reglements, 'avertissement': avert}


def _montant(cents, devise='EUR'):
    """Affichage d'un montant reçu de l'outil (centimes) : mise en forme seulement, aucun calcul."""
    try:
        n = int(cents)
    except (TypeError, ValueError):
        return ''
    signe = '-' if n < 0 else ''
    n = abs(n)
    entier = '{:,}'.format(n // 100).replace(',', ' ')
    return '%s%s,%02d %s' % (signe, entier, n % 100, '€' if devise == 'EUR' else e(str(devise)))


def a_faire(desk, acces, pubs=None):
    """« Ce que je dois faire » : demandes ouvertes, avec échéance quand le cabinet en a donné une."""
    pubs = publications_visibles(desk, acces) if pubs is None else pubs
    out = []
    if acces['rub'].get('documents'):
        for p in pieces_demandees(desk, acces):
            if not p['fait'] and not any(d['etat'] == 'quarantaine' for d in p['depots']):
                out.append({'genre': 'piece', 'libelle': 'Transmettre : %s' % p['libelle'], 'echeance': '', 'cible': 'documents#pieces'})
        for p in pubs:
            if p['remplacee_par']:
                continue
            if p['accord_demande'] and acces['qualite'] != 'tiers' and not accord_donne(desk, acces, p):
                out.append({'genre': 'accord', 'libelle': 'Donner votre accord sur « %s »' % p['titre'], 'echeance': p['echeance'], 'cible': 'doc/' + p['id']})
            sig = signature_de(desk, p) if p['categorie'] == 'a_signer' else None
            if sig and sig['etat'] in ('en_cours', 'partiellement_signe'):
                out.append({'genre': 'signature', 'libelle': 'Signer « %s »' % p['titre'], 'echeance': p['echeance'], 'cible': 'doc/' + p['id']})
            if p['categorie'] == 'a_completer':
                out.append({'genre': 'completer', 'libelle': 'Compléter « %s »' % p['titre'], 'echeance': p['echeance'], 'cible': 'doc/' + p['id']})
        info = informations(desk, acces) if acces['qualite'] != 'tiers' else None
        if info and not info['confirme_le']:
            out.append({'genre': 'informations', 'libelle': 'Vérifier et confirmer vos informations', 'echeance': '', 'cible': 'documents#informations'})
    if acces['rub'].get('rendezvous') and any(c['etat'] == 'ouvert' for c in creneaux(desk, acces)):
        out.append({'genre': 'creneau', 'libelle': 'Choisir un créneau de rendez-vous', 'echeance': '', 'cible': 'rendezvous'})
    out += _ec121.a_faire(desk, acces)                           # 5.6.121 (lot EC2) : questionnaire d'accueil à remplir
    return out


def nouveautes(desk, acces, depuis, pubs=None):
    if not depuis:
        return []
    pubs = publications_visibles(desk, acces) if pubs is None else pubs
    out = [{'libelle': 'Nouveau document : %s' % p['titre'], 'quand': p['publie_le'], 'cible': 'doc/' + p['id']} for p in pubs if p['publie_le'] > depuis]
    if acces['rub'].get('echanges'):
        out += [{'libelle': 'Réponse du cabinet', 'quand': m['envoye_le'], 'cible': 'echanges'} for m in messages(desk, acces)
                if m['sens'] == 'cabinet' and m['envoye_le'] > depuis]
    if acces['rub'].get('rendezvous'):
        out += [{'libelle': 'Rendez-vous confirmé', 'quand': c['confirme_le'], 'cible': 'rendezvous'} for c in creneaux(desk, acces)
                if c['etat'] == 'confirme' and c['confirme_le'] > depuis]
    return sorted(out, key=lambda x: x['quand'], reverse=True)[:12]


def _visite_lecture(desk, acces):
    """Ce que verrait le client à sa prochaine ouverture de l'Accueil, sans rien écrire (aperçu du cabinet)."""
    row = desk.db.execute('SELECT * FROM ec_visites56120 WHERE acces_id=?', (acces['id'],)).fetchone()
    if not row:
        return ''
    if row['derniere'] < (_maintenant_dt() - timedelta(minutes=30)).isoformat(timespec='seconds'):
        return row['derniere']
    return row['precedente']


def _visite(desk, acces):
    """Dernière visite du client (Accueil) : la précédente sert à « nouveau depuis votre dernière visite » ; l'aperçu du cabinet n'y touche pas."""
    row = desk.db.execute('SELECT * FROM ec_visites56120 WHERE acces_id=?', (acces['id'],)).fetchone()
    now = maintenant()
    if not row:
        desk.db.execute('INSERT INTO ec_visites56120(acces_id,derniere,precedente) VALUES(?,?,?)', (acces['id'], now, ''))
        desk.db.commit()
        return ''
    if row['derniere'] < (_maintenant_dt() - timedelta(minutes=30)).isoformat(timespec='seconds'):
        desk.db.execute('UPDATE ec_visites56120 SET precedente=derniere, derniere=? WHERE acces_id=?', (now, acces['id']))
        desk.db.commit()
        return row['derniere']
    return row['precedente']


# ================================================================================================ actions du client
def _controle_client(desk, personne_, acces_id, rubrique, reserve=False):
    a = acces_client(desk, personne_['id'], acces_id, rubrique)
    if a['phase'] != 'ouvert':
        raise Stop('introuvable')                              # après la fin de mission : lecture des documents gardés seulement
    if reserve and a['qualite'] == 'tiers':
        raise Stop('action_reservee_au_client')                # confirmer, donner un accord, commenter un projet : client ou représentant autorisé
    return a


def mention(qualite, quand_lisible):
    """Origine d'un apport : « déclaré par le client » ou par son représentant autorisé, ou par un tiers concerné, le …"""
    return {'representant': 'Déclaré par le représentant autorisé du client, le %s', 'tiers': 'Déclaré par un tiers concerné, le %s'}.get(qualite, MENTION_DECLARE) % quand_lisible


def deposer(desk, personne_, acces_id, ref, nom, raw):
    """Dépôt d'un fichier pour une pièce demandée (ou libre) : contrôles (taille, nombre, type réel, nom neutralisé), puis QUARANTAINE
    commune ; rien n'entre dans le dossier sans la décision d'un avocat."""
    P = _P()
    a = _controle_client(desk, personne_, acces_id, 'documents')
    ref = str(ref or '')
    if ref:
        if not any(p['ref'] == ref and not p['accepte'] for p in pieces_demandees(desk, a)):
            raise Stop('introuvable')
    debut = (_maintenant_dt() - timedelta(days=1)).isoformat(timespec='seconds')
    n = desk.db.execute('SELECT COUNT(*) FROM partages_client_quarantaine56109 WHERE partage_id=? AND recu_le>?', (a['id'], debut)).fetchone()[0]
    if n >= MAX_DEPOTS_JOUR:
        raise Stop('trop_de_fichiers')
    if len(raw) > MAX_FICHIER:
        raise Stop('fichier_trop_volumineux')
    propre, ext, type_reel = P.controler_fichier(nom, raw)
    empreinte = hashlib.sha256(raw).hexdigest()
    deja = desk.db.execute('SELECT id FROM partages_client_quarantaine56109 WHERE partage_id=? AND sha256=?', (a['id'], empreinte)).fetchone()
    if deja:
        _ec121.apres_depot(desk, deja['id'])                     # 5.6.121 (lot EC2) : même fichier, même accusé (créé s'il manque)
        return deja['id']
    qid = 'pq-' + uuid.uuid4().hex[:24]
    fichier = qid + '.bin'
    P.ecrire_exclusif(P.zone_quarantaine(desk) / fichier, raw)
    provenance = {'source': 'espace_client56120', 'personne': a['personne_id'], 'acces': a['id'], 'declare_par_client': True, 'qualite': a['qualite'],
                  'mention': mention(a['qualite'], _date_lisible(desk, maintenant()))}
    desk.db.execute('INSERT INTO partages_client_quarantaine56109(id,partage_id,matter_id,demande_id,nom_origine,nom_neutralise,extension,type_reel,taille,sha256,'
                    'fichier,etat,provenance,recu_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (qid, a['id'], a['matter_id'], ref, str(nom)[:300], propre, ext, type_reel, len(raw), empreinte, fichier, 'quarantaine', canon(provenance), maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'depot', qid, {'sha256': empreinte, 'taille': len(raw), 'demande': ref}, commit=False)
    _attente_ia(desk, 'depot', qid, a, commit=False)
    desk.db.commit()
    _ec121.apres_depot(desk, qid)                                # 5.6.121 (lot EC2) : accusé de réception horodaté (heure du serveur, SHA-256)
    return qid


def ecrire_message(desk, personne_, acces_id, texte_):
    a = _controle_client(desk, personne_, acces_id, 'echanges')
    t = texte(texte_, MAX_TEXTE)
    if not t:
        raise Stop('texte_requis')
    _borne_messages(desk, a)
    mid = _nouvel_id('ecm')
    desk.db.execute('INSERT INTO ec_messages56120(id,acces_id,matter_id,personne_id,sens,genre,texte,etat,auteur,cree_le,envoye_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (mid, a['id'], a['matter_id'], a['personne_id'], 'client', 'texte', t, 'recu', 'client', maintenant(), maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'message', mid, {'longueur': len(t)}, commit=False)
    _attente_ia(desk, 'message', mid, a, commit=False)
    desk.db.commit()
    return mid


def _borne_messages(desk, a):
    debut = (_maintenant_dt() - timedelta(hours=1)).isoformat(timespec='seconds')
    if desk.db.execute("SELECT COUNT(*) FROM ec_messages56120 WHERE acces_id=? AND sens='client' AND cree_le>?", (a['id'], debut)).fetchone()[0] >= MAX_MESSAGES_HEURE:
        raise Stop('trop_de_messages')


def zone_vocaux(desk):
    p = _base_comptes(desk.c['state_dir']).parent / DOSSIER_ETAT / 'vocaux'
    p.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(p, 0o700)
    except OSError:
        pass
    return p


def deposer_vocal(desk, personne_, acces_id, raw):
    """Message vocal : WAV contrôlé (signature RIFF/WAVE, taille), gardé dans la zone privée du serveur ; transcription sur le serveur."""
    a = _controle_client(desk, personne_, acces_id, 'echanges')
    if not raw:
        raise Stop('fichier_requis')
    if len(raw) > MAX_FICHIER:
        raise Stop('fichier_trop_volumineux')
    if not (raw[:4] == b'RIFF' and raw[8:12] == b'WAVE'):
        raise Stop('audio_invalide')
    _borne_messages(desk, a)
    mid = _nouvel_id('ecm')
    empreinte = hashlib.sha256(raw).hexdigest()
    _P().ecrire_exclusif(zone_vocaux(desk) / (mid + '.wav'), raw)
    desk.db.execute('INSERT INTO ec_messages56120(id,acces_id,matter_id,personne_id,sens,genre,fichier,sha256,taille,etat,auteur,cree_le,envoye_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (mid, a['id'], a['matter_id'], a['personne_id'], 'client', 'vocal', mid + '.wav', empreinte, len(raw),
                                                         'recu', 'client', maintenant(), maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'message_vocal', mid, {'sha256': empreinte, 'taille': len(raw)}, commit=False)
    desk.db.commit()
    return mid


def octets_vocal(desk, msg):
    raw = (zone_vocaux(desk) / msg['fichier']).read_bytes()
    if hashlib.sha256(raw).hexdigest() != msg['sha256']:
        raise Stop('introuvable')
    return raw


# 5.6.121 (audit 5.6.120, B120-05) : bail d'une transcription en cours. Le moteur local (``dictee56110``) s'arrête au plus tard après 3 600 s ;
# une réservation plus ancienne que ce bail est celle d'une exécution abandonnée (arrêt brutal du serveur) et redevient « reçu ».
BAIL_TRANSCRIPTION_SECONDES = 3660


def _blocage_transcription(desk, matter):
    """5.6.121 (B120-06) : contrôle central de la pause (``pause5629.blocked_for_config`` : pause globale, pause du dossier, horaires de
    l'IA), relu à chaque message ; ``''`` si la transcription automatique peut partir. Contrôle impossible : le message attend."""
    from .pause5629 import blocked_for_config
    try:
        return str(blocked_for_config(desk.c, matter) or '')
    except (Stop, sqlite3.Error, ValueError, TypeError, OSError):
        return 'controle_pause_indisponible'


def transcrire_en_attente(desk, limite=5, transcrire=None):
    """Transcription locale des messages vocaux reçus (``dictee56110.transcrire`` sur le serveur du cabinet, aucun service externe) :
    Reçu → Transcription en cours → Transcription disponible (ou indisponible : le cabinet écoutera). Signalée comme automatique.

    5.6.121 (audit 5.6.120) :
    - B120-06 : la pause de l'IA (globale, du dossier, horaires) est relue avant la réservation PUIS juste avant le lancement du moteur ; un
      message d'un dossier en pause reste « reçu » et ne prend pas la place des autres dans le lot ; pause globale : rien ne part.
    - B120-05 : moteur momentanément occupé (``transcription_en_cours``) : le message redevient « reçu » et le lot s'arrête (reprise au passage
      suivant, sans boucle serrée) ; aucun échec définitif.
    - Réemploi TEMPORAIRE de ``transcrit_le`` comme bail, sans changement de schéma : tant que ``etat = 'transcription_en_cours'``, la colonne
      contient l'heure (UTC, ISO 8601) de la réservation par le travailleur qui transcrit ; une réservation plus ancienne que
      ``BAIL_TRANSCRIPTION_SECONDES`` (ou vide, état laissé par la 5.6.120) est reprise. Le résultat n'est publié que si le bail est toujours
      le sien (sinon rien n'est écrit). Dans tout autre état, ``transcrit_le`` est la date du résultat (ou vide : jamais transcrit).
    - Un message « transcription indisponible » n'est jamais relancé automatiquement : action « Réessayer la transcription » (``retranscrire``)."""
    from . import dictee56110
    seuil = (_maintenant_dt() - timedelta(seconds=BAIL_TRANSCRIPTION_SECONDES)).isoformat()
    desk.db.execute("UPDATE ec_messages56120 SET etat='recu', transcrit_le='' WHERE genre='vocal' AND sens='client' "
                    "AND etat='transcription_en_cours' AND (transcrit_le='' OR transcrit_le<?)", (seuil,))
    desk.db.commit()
    fait = 0
    for r in desk.db.execute("SELECT * FROM ec_messages56120 WHERE genre='vocal' AND sens='client' AND etat='recu' ORDER BY cree_le").fetchall():
        if fait >= max(0, int(limite)):
            break
        blocage = _blocage_transcription(desk, r['matter_id'])
        if blocage == 'automatismes_en_pause':
            break                               # pause globale : aucun message ne part
        if blocage:
            continue                            # dossier en pause, hors horaires ou contrôle indisponible : le message attend
        bail = _maintenant_dt().isoformat()
        n = desk.db.execute("UPDATE ec_messages56120 SET etat='transcription_en_cours', transcrit_le=? WHERE id=? AND etat='recu'", (bail, r['id'])).rowcount
        desk.db.commit()
        if n != 1:
            continue
        texte_, etat = '', 'transcription_indisponible'
        try:
            if _blocage_transcription(desk, r['matter_id']):   # pause posée depuis la réservation : rendu à « reçu », moteur non lancé
                desk.db.execute("UPDATE ec_messages56120 SET etat='recu', transcrit_le='' WHERE id=? AND etat='transcription_en_cours' AND transcrit_le=?", (r['id'], bail))
                desk.db.commit()
                continue
            moteur = transcrire or (dictee56110.transcrire if dictee56110.active(desk.c) else None)
            if moteur:
                texte_ = str(moteur(desk.c, octets_vocal(desk, dict(r))) or '')[:MAX_TEXTE * 2]
                etat = 'transcription_disponible' if texte_.strip() else 'transcription_indisponible'
        except Stop as erreur:
            if str(erreur).split(':')[0] == 'transcription_en_cours':
                # Le verrou du moteur est temporairement occupé : aucun échec définitif.
                desk.db.execute("UPDATE ec_messages56120 SET etat='recu', transcrit_le='' WHERE id=? AND etat='transcription_en_cours' AND transcrit_le=?", (r['id'], bail))
                desk.db.commit()
                break
            texte_, etat = '', 'transcription_indisponible'
        except (OSError, ValueError):
            texte_, etat = '', 'transcription_indisponible'
        n = desk.db.execute("UPDATE ec_messages56120 SET etat=?, transcription=?, transcrit_le=? WHERE id=? AND etat='transcription_en_cours' AND transcrit_le=?",
                            (etat, texte_, maintenant(), r['id'], bail)).rowcount
        if n != 1:
            desk.db.rollback()
            continue                            # bail repris depuis : le résultat d'un autre travailleur n'est jamais écrasé
        _journal(desk, r['matter_id'], r['acces_id'], r['personne_id'], 'serveur', 'transcription', r['id'], {'etat': etat}, commit=False)
        if etat == 'transcription_disponible':
            _attente_ia(desk, 'message', r['id'], {'id': r['acces_id'], 'matter_id': r['matter_id']}, commit=False)
        desk.db.commit()
        fait += 1
    return fait


def confirmer_informations(desk, personne_, acces_id, empreinte):
    """« Confirmer mes informations » : exactitude des données de la personne, sur la version exacte affichée (empreinte). Pas un accord, pas une signature."""
    a = _controle_client(desk, personne_, acces_id, 'documents', reserve=True)
    info = informations(desk, a)
    if not info or not hmac.compare_digest(str(empreinte or ''), info['empreinte']):
        raise Stop('version_perimee')
    if info['confirme_le']:
        raise Stop('deja_fait')
    aid = _nouvel_id('eca')
    desk.db.execute('INSERT INTO ec_actes56120(origine,id,acces_id,matter_id,personne_id,genre,texte,empreinte,quand) VALUES(?,?,?,?,?,?,?,?,?)',
                    (a['qualite'], aid, a['id'], a['matter_id'], a['personne_id'], 'confirmation', canon(info['champs']), info['empreinte'], maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'confirmation_informations', aid, {'empreinte': info['empreinte']})
    return aid


def corriger_informations(desk, personne_, acces_id, texte_):
    a = _controle_client(desk, personne_, acces_id, 'documents', reserve=True)
    if not informations(desk, a):
        raise Stop('introuvable')
    t = texte(texte_, MAX_TEXTE)
    if not t:
        raise Stop('texte_requis')
    aid = _nouvel_id('eca')
    desk.db.execute('INSERT INTO ec_actes56120(origine,id,acces_id,matter_id,personne_id,genre,texte,quand) VALUES(?,?,?,?,?,?,?,?)',
                    (a['qualite'], aid, a['id'], a['matter_id'], a['personne_id'], 'correction', t, maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'correction_informations', aid, {'longueur': len(t)}, commit=False)
    _attente_ia(desk, 'acte', aid, a, commit=False)
    desk.db.commit()
    return aid


def donner_accord(desk, personne_, acces_id, pub_id, sha256_affiche):
    """« Donner mon accord sur ce projet » : accord horodaté sur une version EXACTE (document, version, empreinte affichée) ; pas une signature."""
    a = _controle_client(desk, personne_, acces_id, 'documents', reserve=True)
    p = publication_client(desk, a, pub_id)
    if not p['accord_demande']:
        raise Stop('introuvable')
    if not hmac.compare_digest(str(sha256_affiche or ''), p['sha256']):
        raise Stop('version_perimee')
    if accord_donne(desk, a, p):
        raise Stop('deja_fait')
    aid = _nouvel_id('eca')
    desk.db.execute('INSERT INTO ec_actes56120(origine,id,acces_id,matter_id,personne_id,genre,publication_id,document_id,version_id,sha256,texte,quand) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (a['qualite'], aid, a['id'], a['matter_id'], a['personne_id'], 'accord', p['id'], p['document_id'], p['version_id'],
                                                     p['sha256'], MENTION_ACCORD, maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'accord', p['id'], {'document': p['document_id'], 'version': p['version_id'], 'sha256': p['sha256']})
    return aid


def commenter(desk, personne_, acces_id, pub_id, passage, texte_):
    """Commentaire sur un projet publié, rattaché au passage indiqué ; déclaré par le client, à traiter par le cabinet."""
    a = _controle_client(desk, personne_, acces_id, 'documents', reserve=True)
    p = publication_client(desk, a, pub_id)
    t = texte(texte_, MAX_TEXTE)
    if not t:
        raise Stop('texte_requis')
    aid = _nouvel_id('eca')
    desk.db.execute('INSERT INTO ec_actes56120(origine,id,acces_id,matter_id,personne_id,genre,publication_id,document_id,version_id,sha256,passage,texte,quand) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (a['qualite'], aid, a['id'], a['matter_id'], a['personne_id'], 'commentaire', p['id'], p['document_id'], p['version_id'],
                                                       p['sha256'], texte(passage, 300), t, maintenant()))
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'commentaire', p['id'], {'longueur': len(t)}, commit=False)
    _attente_ia(desk, 'acte', aid, a, commit=False)
    desk.db.commit()
    return aid


def demander_creneau(desk, personne_, acces_id, creneau_id):
    a = _controle_client(desk, personne_, acces_id, 'rendezvous')
    if not IDENT.fullmatch(str(creneau_id or '')):
        raise Stop('introuvable')
    n = desk.db.execute("UPDATE ec_creneaux56120 SET etat='demande', demande_le=?, version=version+1 WHERE id=? AND acces_id=? AND etat='ouvert'",
                        (maintenant(), str(creneau_id), a['id'])).rowcount
    if n != 1:
        raise Stop('introuvable')
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'creneau_demande', str(creneau_id))
    return creneau_id


def lire_publication(desk, personne_, acces_id, pub_id, mode='telecharger'):
    """Octets EXACTS de la version publiée (empreinte recomparée) ; lecture et téléchargement inscrits à l'historique."""
    P = _P()
    a = acces_client(desk, personne_['id'], acces_id, 'documents')
    p = publication_client(desk, a, pub_id)
    if mode == 'telecharger' and not p['telechargeable']:
        raise Stop('introuvable')
    item = desk.db.execute('SELECT * FROM prepared_items5689 WHERE id=?', (p['item_id'],)).fetchone()
    if not item or item['matter_id'] != a['matter_id']:
        raise Stop('introuvable')
    raw, nom = P.octets_version(desk, dict(item), None, p['sha256'])
    _journal(desk, a['matter_id'], a['id'], a['personne_id'], 'client', 'telechargement' if mode == 'telecharger' else 'lecture', p['id'], {'sha256': p['sha256']})
    return raw, nom


# ================================================================================================ propositions internes de l'IA
def _attente_ia(desk, genre, source_id, a, commit=True):
    desk.db.execute('INSERT OR IGNORE INTO ec_ia_attente56120(source_genre,source_id,acces_id,matter_id,cree_le) VALUES(?,?,?,?,?)',
                    (genre, str(source_id), a['id'], a['matter_id'], maintenant()))
    if commit:
        desk.db.commit()


def _texte_source(desk, genre, sid):
    if genre == 'message':
        r = desk.db.execute('SELECT texte, transcription, genre FROM ec_messages56120 WHERE id=?', (sid,)).fetchone()
        return (r['texte'] or ('[Transcription automatique] ' + r['transcription'])) if r else ''
    if genre == 'acte':
        r = desk.db.execute('SELECT genre, passage, texte FROM ec_actes56120 WHERE id=?', (sid,)).fetchone()
        return ('%s%s : %s' % (r['genre'], (' (passage : %s)' % r['passage']) if r['passage'] else '', r['texte'])) if r else ''
    if genre == 'depot':
        r = desk.db.execute('SELECT nom_neutralise, type_reel, taille FROM partages_client_quarantaine56109 WHERE id=?', (sid,)).fetchone()
        return ('Fichier déposé : %s (%s, %d octets) — contenu en quarantaine, non lu.' % (r['nom_neutralise'], r['type_reel'], r['taille'])) if r else ''
    return ''


CONSIGNE_IA = ('Tu aides un avocat. Voici un apport de son client reçu dans l’espace client. Réponds en JSON strict avec les clés : resume (une '
               'phrase), classement (un mot : question, information, piece, reclamation, autre), faits (liste de faits nouveaux DÉCLARÉS par le client, '
               'jamais présentés comme établis), questions (liste de questions à poser au client), projet_reponse (texte court, poli, que l’avocat '
               'relira ; ne promets rien). N’invente rien.')


def proposer_en_attente(desk, limite=5, modele=None):
    """Propositions INTERNES (résumé, classement, faits déclarés, questions, projet de réponse) pour les apports du client. Rien ne part au
    client. IA en pause : rien n'est fait, la file attend (et tout le reste de l'espace fonctionne)."""
    from . import pause5629
    if desk.settings(pause5629.PAUSE_IA, False):
        return 0
    fait = 0
    for r in desk.db.execute("SELECT * FROM ec_ia_attente56120 WHERE etat='attente' AND essais<3 ORDER BY cree_le LIMIT ?", (int(limite),)).fetchall():
        if pause5629.is_paused(desk, r['matter_id']):
            continue
        source = _texte_source(desk, r['source_genre'], r['source_id'])
        if not source:
            desk.db.execute("UPDATE ec_ia_attente56120 SET etat='sans_objet' WHERE source_genre=? AND source_id=?", (r['source_genre'], r['source_id']))
            desk.db.commit()
            continue
        try:
            if modele is None:
                from .model import Model, routed_config
                brut = Model(routed_config(desk.c, 'assistant')).complete(
                    [{'role': 'system', 'content': CONSIGNE_IA}, {'role': 'user', 'content': source[:8000]}], temperature=0, max_tokens=1200)
            else:
                brut = modele(source)
            debut, fin = str(brut).find('{'), str(brut).rfind('}')
            data = json.loads(str(brut)[debut:fin + 1]) if debut >= 0 else {}
        except Exception:   # noqa: BLE001 — modèle indisponible ou réponse illisible : nouvel essai plus tard, rien d'inventé
            desk.db.execute('UPDATE ec_ia_attente56120 SET essais=essais+1 WHERE source_genre=? AND source_id=?', (r['source_genre'], r['source_id']))
            desk.db.commit()
            continue
        quand = maintenant()
        for genre in GENRES_PROPOSITION:
            valeur = data.get(genre) if isinstance(data, dict) else None
            if isinstance(valeur, list):
                valeur = '\n'.join('• ' + str(x)[:500] for x in valeur[:10] if str(x).strip())
            valeur = str(valeur or '').strip()[:4000]
            if valeur and genre in ('resume', 'faits', 'projet_reponse'):   # 5.6.135 (LOI-4) : rien que le client n'ait dit, aucune règle sans texte lu
                from . import fiabilite135 as F135
                if genre == 'projet_reponse':
                    relu = F135.ecrit(desk, valeur, 'Rédige une réponse au client.', [{'titre': 'Apport du client', 'texte': source}], matter=r['matter_id'])
                    valeur = relu['texte'].strip() if relu['word'] else ''
                else:
                    valeur = F135.interne(desk, valeur, [source], r['matter_id'])
            if valeur:
                desk.db.execute('INSERT INTO ec_propositions56120(id,matter_id,acces_id,source_genre,source_id,genre,contenu,etat,cree_le) VALUES(?,?,?,?,?,?,?,?,?)',
                                (_nouvel_id('ecp'), r['matter_id'], r['acces_id'], r['source_genre'], r['source_id'], genre, valeur, 'proposee', quand))
        desk.db.execute("UPDATE ec_ia_attente56120 SET etat='fait' WHERE source_genre=? AND source_id=?", (r['source_genre'], r['source_id']))
        desk.db.commit()
        fait += 1
    return fait


def traiter_en_attente(desk):
    """Tâche périodique (boucle des automatismes) : transcriptions locales, puis propositions internes si l'IA n'est pas en pause."""
    ensure_schema(desk)
    out = {'transcriptions': transcrire_en_attente(desk), 'propositions': proposer_en_attente(desk)}
    out.update(_ec121.traiter(desk))   # 5.6.121 (lot EC2) : projets d'avancement (jamais envoyés seuls), horodatages qualifiés en option
    return out


# ================================================================================================ cabinet : inviter, publier, révoquer
def contacts_dossier(desk, m):
    """Contacts du client de ce dossier ayant une adresse : correspondants du registre et parties du registre unique (rôles côté client)."""
    out = {}
    for c in m.get('correspondents') or []:
        mail = str(c.get('email') or '').strip().lower()
        if COURRIEL.match(mail) and str(c.get('role') or 'client') in ROLES_CONTACT_CLIENT:
            out.setdefault(mail, {'courriel': mail, 'nom': str(c.get('name') or c.get('nom') or '')[:160]})
    try:
        for r in desk.db.execute('SELECT nom, courriel, role FROM dossier_parties5697 WHERE dossier_id=? AND courriel LIKE ?', (str(m['id']), '%@%')):
            mail = str(r['courriel']).strip().lower()
            if COURRIEL.match(mail) and r['role'] in ROLES_CONTACT_CLIENT:
                out.setdefault(mail, {'courriel': mail, 'nom': str(r['nom'] or '')[:160]})
                if not out[mail]['nom']:
                    out[mail]['nom'] = str(r['nom'] or '')[:160]
    except sqlite3.Error:
        pass
    for c in out.values():
        c.update(qualite='client', autorisation='')
    for r in desk.db.execute("SELECT * FROM ec_designations56120 WHERE matter_id=? AND etat='active'", (str(m['id']),)):
        if r['courriel'] not in out:                              # un correspondant « client » reste client
            out[r['courriel']] = {'courriel': r['courriel'], 'nom': r['nom'], 'qualite': r['qualite'], 'autorisation': r['autorisation'], 'designation': r['id']}
    return sorted(out.values(), key=lambda x: (x['qualite'] != 'client', x['courriel']))


def designations(desk, mid):
    return [dict(r) for r in desk.db.execute('SELECT * FROM ec_designations56120 WHERE matter_id=? ORDER BY designe_le DESC', (str(mid),))]


def designer(desk, acteur_, mid, data, cle):
    """L'avocat désigne explicitement, sur le dossier, un représentant autorisé du client (autorisation écrite) ou un tiers concerné : seules
    ces personnes, avec les correspondants « client », peuvent être invitées ; la qualité est enregistrée."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    m = _dossier_cabinet(desk, a, mid)
    courriel = texte(data.get('courriel'), 200).lower()
    if not COURRIEL.match(courriel):
        raise Stop('courriel_invalide')
    qualite = str(data.get('qualite') or '')
    if qualite not in ('representant', 'tiers'):
        raise Stop('qualite_inconnue')
    nom = texte(data.get('nom'), 160)
    if not nom:
        raise Stop('nom_requis')
    autorisation = texte(data.get('autorisation'), 500)
    if qualite == 'representant' and len(autorisation) < 10:
        raise Stop('autorisation_requise')
    if any(c['courriel'] == courriel and c['qualite'] == 'client' for c in contacts_dossier(desk, m)):
        raise Stop('deja_contact_client')

    def faire():
        quand = maintenant()
        old = desk.db.execute('SELECT * FROM ec_designations56120 WHERE matter_id=? AND courriel=?', (m['id'], courriel)).fetchone()
        if old:
            did = old['id']
            desk.db.execute("UPDATE ec_designations56120 SET nom=?, qualite=?, autorisation=?, etat='active', designe_par=?, designe_le=?, retire_par='', retire_le='', "
                            "motif='', version=version+1 WHERE id=?", (nom, qualite, autorisation, a.compte, quand, did))
        else:
            did = _nouvel_id('ecdes')
            desk.db.execute('INSERT INTO ec_designations56120(id,matter_id,courriel,nom,qualite,autorisation,etat,designe_par,designe_le) VALUES(?,?,?,?,?,?,?,?,?)',
                            (did, m['id'], courriel, nom, qualite, autorisation, 'active', a.compte, quand))
        _journal(desk, m['id'], '', '', a.compte, 'designation', did, {'qualite': qualite})
        return {'id': did}

    out = _executer(desk, a.compte, cle, 'designer', {'mid': m['id'], 'c': courriel, 'q': qualite, 'n': nom, 'a': autorisation}, faire)
    return {'id': out['id'], 'message': '%s désigné(e) sur le dossier : la personne peut maintenant être invitée.' % QUALITES[qualite]}


def retirer_designation(desk, acteur_, did, data):
    """Retrait d'une désignation : l'accès éventuel de cette personne à ce dossier est révoqué dans le même geste."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(did or '')):
        raise Stop('introuvable')
    d = desk.db.execute('SELECT * FROM ec_designations56120 WHERE id=?', (str(did),)).fetchone()
    if not d:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, d['matter_id'])
    motif = texte(data.get('motif'), 300)
    if len(motif) < 3:
        raise Stop('motif_requis')
    if d['etat'] == 'retiree':
        return {'id': d['id'], 'message': 'Désignation déjà retirée.'}
    _version(d, data.get('version'))
    quand = maintenant()
    desk.db.execute("UPDATE ec_designations56120 SET etat='retiree', retire_par=?, retire_le=?, motif=?, version=version+1 WHERE id=?", (a.compte, quand, motif, d['id']))
    for ac in desk.db.execute("SELECT a.id FROM ec_acces56120 a JOIN ec_personnes56120 p ON p.id=a.personne_id WHERE a.matter_id=? AND p.courriel=? AND a.etat='actif' "
                              "AND a.qualite=?", (d['matter_id'], d['courriel'], d['qualite'])).fetchall():
        desk.db.execute("UPDATE ec_acces56120 SET etat='revoque', revoque_par=?, revoque_le=?, motif=?, version=version+1, maj_le=? WHERE id=?",
                        (a.compte, quand, 'Désignation retirée : ' + motif, quand, ac['id']))
        _journal(desk, d['matter_id'], ac['id'], '', a.compte, 'acces_revoque', ac['id'], {'motif': 'designation_retiree'}, commit=False)
    _journal(desk, d['matter_id'], '', '', a.compte, 'designation_retiree', d['id'], {'motif': motif})
    return {'id': d['id'], 'message': 'Désignation retirée ; l’accès éventuel de cette personne à ce dossier est révoqué.'}


def _rubriques(valeur):
    if isinstance(valeur, dict):
        inconnues = [k for k in valeur if k not in RUBRIQUES]
        choisies = {k for k, v in valeur.items() if v is True}
    else:
        choisies = {str(x) for x in (valeur or [])}
        inconnues = [k for k in choisies if k not in RUBRIQUES]
    if inconnues:
        raise Stop('rubrique_inconnue')
    if not choisies:
        raise Stop('rubrique_requise')
    return {k: k in choisies for k in RUBRIQUES}


def _nom_cabinet(desk):
    cab = desk.c.get('cabinet') if isinstance(desk.c.get('cabinet'), dict) else {}
    return str(cab.get('nom') or (desk.c.get('mail') or {}).get('from_name') or 'Le cabinet')


def inviter(desk, acteur_, mid, data, cle):
    """« Inviter le client » : personne choisie parmi les contacts du dossier, droits par rubrique, fin de mission facultative. Prépare le
    courriel d'invitation À RELIRE ; rien ne part ici. Une personne déjà invitée garde son compte (un accès de plus)."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not reglages(desk)['actif']:
        raise Stop('espace_client_desactive')
    m = _dossier_cabinet(desk, a, mid)
    courriel = texte(data.get('courriel'), 200).lower()
    if not COURRIEL.match(courriel):
        raise Stop('courriel_invalide')
    contacts = {c['courriel']: c for c in contacts_dossier(desk, m)}
    if courriel not in contacts:
        raise Stop('personne_hors_contacts')
    nom = texte(data.get('nom') or contacts[courriel]['nom'] or m.get('client_name') or '', 160)
    if not nom:
        raise Stop('nom_requis')
    societe = texte(data.get('societe'), 160)
    rub = _rubriques(data.get('rubriques'))
    fin = _jour(data.get('fin_le'))
    qualite = contacts[courriel]['qualite']                     # qualité enregistrée sur le dossier (correspondant client ou désignation de l'avocat)
    if data.get('qualite') and str(data.get('qualite')) != qualite:
        raise Stop('qualite_non_designee')
    autorisation = contacts[courriel].get('autorisation') or ''
    # 5.6.121 (lot EC2) : questionnaire d'accueil joint à l'invitation (client ou représentant autorisé ; réglage du cabinet par défaut)
    questionnaire_ = qualite != 'tiers' and (data['questionnaire_accueil'] is True if 'questionnaire_accueil' in data else _ec121.reglages(desk)['questionnaire_defaut'])
    if qualite == 'tiers':
        rub['honoraires'] = False                               # un tiers concerné ne voit jamais les honoraires du client
        rub['echanges'] = False                                 # décision du 2026-12-09 : Échanges fermés par défaut ; l'avocat les ouvre accès par accès
        if not any(rub.values()):
            rub['documents'] = True
    parametres = {'mid': m['id'], 'courriel': courriel, 'nom': nom, 'societe': societe, 'rub': rub, 'fin': fin, 'q': qualite, 'aut': autorisation}
    if questionnaire_:
        parametres['qa'] = True

    def faire():
        quand = maintenant()
        desk.db.execute('BEGIN IMMEDIATE')
        try:
            p = desk.db.execute('SELECT * FROM ec_personnes56120 WHERE cabinet=? AND courriel=?', (cabinet(desk), courriel)).fetchone()
            if p and p['etat'] == 'fermee':
                raise Stop('personne_fermee')
            if not p:
                pid = _nouvel_id('ecper')
                desk.db.execute('INSERT INTO ec_personnes56120(id,cabinet,courriel,nom,societe,etat,cree_par,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?)',
                                (pid, cabinet(desk), courriel, nom, societe, 'invitee', a.compte, quand, quand))
            else:
                pid = p['id']
            ac = desk.db.execute('SELECT * FROM ec_acces56120 WHERE personne_id=? AND matter_id=?', (pid, m['id'])).fetchone()
            if ac:
                acid = ac['id']
                desk.db.execute("UPDATE ec_acces56120 SET rubriques=?, fin_le=?, etat='actif', revoque_par='', revoque_le='', motif='', qualite=?, autorisation=?, "
                                "version=version+1, maj_le=? WHERE id=?", (canon(rub), fin, qualite, autorisation, quand, acid))
            else:
                acid = _nouvel_id('ecacc')
                desk.db.execute('INSERT INTO ec_acces56120(id,personne_id,matter_id,rubriques,etat,fin_le,qualite,autorisation,cree_par,cree_le,maj_le) '
                                'VALUES(?,?,?,?,?,?,?,?,?,?,?)', (acid, pid, m['id'], canon(rub), 'actif', fin, qualite, autorisation, a.compte, quand, quand))
            desk.db.execute("UPDATE ec_invitations56120 SET etat='annulee', version=version+1 WHERE personne_id=? AND etat='preparee'", (pid,))
            iid = _nouvel_id('ecinv')
            objet = 'Votre espace client — %s' % _nom_cabinet(desk)
            corps = ('Bonjour %s,\n\nLe cabinet vous ouvre un espace client sécurisé pour suivre votre dossier « %s » : où il en est, ce que nous '
                     'attendons de vous, les documents à lire et vos échanges avec le cabinet.\n\nPour l’activer, ouvrez ce lien dans les %d heures '
                     '(il ne sert qu’une fois) :\n{lien}\n\nVous choisirez un mot de passe, puis vous associerez une application d’authentification '
                     '(code à six chiffres) : ce code sera demandé à chaque connexion.\n\nSi vous n’attendiez pas ce message, ignorez-le et prévenez '
                     'le cabinet.\n\n%s\n') % (nom, _titre_dossier(m), INVITATION_HEURES, _nom_cabinet(desk))
            if questionnaire_:
                corps = corps.replace('\n\nPour l’activer,', '\n\n' + _ec121.PARAGRAPHE_INVITATION + '\n\nPour l’activer,', 1)
            desk.db.execute('INSERT INTO ec_invitations56120(id,personne_id,acces_id,matter_id,objet,corps,etat,prepare_par,prepare_le) VALUES(?,?,?,?,?,?,?,?,?)',
                            (iid, pid, acid, m['id'], objet, corps, 'preparee', a.compte, quand))
            _journal(desk, m['id'], acid, pid, a.compte, 'invitation_preparee', iid, {'rubriques': rub, 'fin_le': fin, 'qualite': qualite}, commit=False)
            if questionnaire_:
                _ec121.joindre_questionnaire(desk, acid, m['id'], pid, iid, a.compte, commit=False)
            desk.db.commit()
        except BaseException:
            desk.db.rollback()
            raise
        return {'invitation': iid, 'acces': acid, 'personne': pid}

    out = _executer(desk, a.compte, cle, 'inviter', parametres, faire)
    msg = 'Invitation préparée : relisez le courriel, puis envoyez-le. Rien n’est parti.'
    if qualite == 'tiers':
        msg += ' Tiers concerné : Échanges et Honoraires fermés (Échanges peut être ouvert dans « Droits et fin de mission »).'
    return dict(invitation_vue(desk, out['invitation']), rejoue=out['rejoue'], message=msg)


def invitation_vue(desk, iid):
    r = desk.db.execute('SELECT * FROM ec_invitations56120 WHERE id=?', (str(iid),)).fetchone()
    if not r:
        raise Stop('introuvable')
    p = desk.db.execute('SELECT courriel, nom FROM ec_personnes56120 WHERE id=?', (r['personne_id'],)).fetchone()
    return {k: r[k] for k in r.keys()} | {'courriel': p['courriel'] if p else '', 'nom': p['nom'] if p else ''}


def envoyer_invitation(desk, acteur_, iid, data, auth, prefix):
    """Envoi du courriel RELU par une personne du cabinet (droit « envoyer ») : jeton à usage unique créé maintenant (seule son empreinte est
    gardée), lien calculé depuis la configuration (jamais l'en-tête Host) ; ou lien affiché UNE fois pour un canal choisi par le cabinet."""
    from . import gestion5697 as g
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(iid or '')):
        raise Stop('introuvable')
    r = desk.db.execute('SELECT * FROM ec_invitations56120 WHERE id=?', (str(iid),)).fetchone()
    if not r:
        raise Stop('introuvable')
    m = _dossier_cabinet(desk, a, r['matter_id'])
    g.droit(desk, a, 'envoyer')
    if r['etat'] != 'preparee':
        raise Stop('invitation_deja_envoyee')
    _version(r, data.get('version'))
    objet = texte(data.get('objet') if data.get('objet') is not None else r['objet'], 200)
    corps = texte(data.get('corps') if data.get('corps') is not None else r['corps'], 6000)
    if not objet:
        raise Stop('objet_requis')
    if corps.count('{lien}') != 1:
        raise Stop('lien_absent_du_courriel')
    canal = 'lien' if data.get('canal') == 'lien' else 'courriel'
    p = desk.db.execute('SELECT * FROM ec_personnes56120 WHERE id=?', (r['personne_id'],)).fetchone()
    if not p or p['etat'] == 'fermee':
        raise Stop('personne_fermee')
    jeton = secrets.token_urlsafe(32)
    lien = str(auth.get('origin') or '').rstrip('/') + str(prefix or '') + RACINE + '/activer?j=' + quote(jeton)
    expire = (_maintenant_dt() + timedelta(hours=INVITATION_HEURES)).isoformat(timespec='seconds')
    if canal == 'courriel':
        from . import data_policy5689
        from .connexion5648 import send_mail
        try:   # décision du 2026-12-09 : le courriel d'invitation est soumis à la politique des données du cabinet (outil « courriel »)
            data_policy5689.exiger(desk.c, 'courriel', 'messagerie_cabinet', finalite='invitation_espace_client', dossiers=(m['id'],), labels=('dossier',),
                                   acteur=a.compte, role=a.role)
        except Stop as ex:
            _journal(desk, m['id'], r['acces_id'], p['id'], a.compte, 'invitation_refusee_politique', r['id'], {'motif': str(ex).split(':')[0]})
            raise Stop('courriel_refuse:' + str(ex).split(':')[0]) from None
        try:
            envoye = send_mail(desk.c, p['courriel'], objet, corps.replace('{lien}', lien))
        except Exception:   # noqa: BLE001 — l'échec d'envoi est dit sans détail du serveur
            envoye = False
        if not envoye:
            raise Stop('envoi_courriel_non_configure')
    db = comptes(desk.c['state_dir'])
    try:
        db.execute("UPDATE invitations SET utilise='remplacee' WHERE personne_id=? AND utilise=''", (p['id'],))
        db.execute('INSERT INTO invitations(token_hash,personne_id,invitation_id,expire) VALUES(?,?,?,?)', (_th(jeton), p['id'], r['id'], expire))
        db.commit()
    finally:
        db.close()
    quand = maintenant()
    desk.db.execute("UPDATE ec_invitations56120 SET etat='envoyee', objet=?, corps=?, canal=?, expire_le=?, envoye_par=?, envoye_le=?, version=version+1 WHERE id=?",
                    (objet, corps, canal, expire, a.compte, quand, r['id']))
    _journal(desk, m['id'], r['acces_id'], p['id'], a.compte, 'invitation_envoyee', r['id'], {'canal': canal, 'expire_le': expire})
    out = {'id': r['id'], 'etat': 'envoyee', 'expire_le': expire}
    if canal == 'lien':
        out.update(lien_unique=lien, noreload=True,
                   message='Lien d’activation (affiché une seule fois, valable %d heures) : transmettez-le à %s par un canal sûr.' % (INVITATION_HEURES, p['courriel']))
    else:
        out['message'] = 'Invitation envoyée à %s (lien valable %d heures, à usage unique).' % (p['courriel'], INVITATION_HEURES)
    return out


def _acces_cabinet(desk, a, acid):
    if not IDENT.fullmatch(str(acid or '')):
        raise Stop('introuvable')
    r = desk.db.execute('SELECT a.*, p.courriel AS p_courriel, p.nom AS p_nom, p.etat AS p_etat FROM ec_acces56120 a JOIN ec_personnes56120 p ON p.id=a.personne_id '
                        'WHERE a.id=? AND p.cabinet=?', (str(acid), cabinet(desk))).fetchone()
    if not r:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, r['matter_id'])
    return dict(r)


def revoquer_acces(desk, acteur_, acid, data):
    """Révocation immédiate et relue : l'accès est fermé dès la requête suivante du client ; l'historique reste."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    motif = texte(data.get('motif'), 300)
    if len(motif) < 3:
        raise Stop('motif_requis')
    if r['etat'] == 'revoque':
        return {'id': r['id'], 'etat': 'revoque', 'message': 'Accès déjà révoqué.'}
    _version(r, data.get('version'))
    quand = maintenant()
    n = desk.db.execute("UPDATE ec_acces56120 SET etat='revoque', revoque_par=?, revoque_le=?, motif=?, version=version+1, maj_le=? WHERE id=? AND version=?",
                        (a.compte, quand, motif, quand, r['id'], r['version'])).rowcount
    if n != 1:
        raise Stop('version_perimee')
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'acces_revoque', r['id'], {'motif': motif})
    relu = desk.db.execute('SELECT etat FROM ec_acces56120 WHERE id=?', (r['id'],)).fetchone()
    if not relu or relu['etat'] != 'revoque':
        raise Stop('version_perimee')
    return {'id': r['id'], 'etat': 'revoque', 'message': 'Accès révoqué : la personne ne voit plus rien de ce dossier, dès maintenant.'}


def regler_acces(desk, acteur_, acid, data):
    """Droits par rubrique et fin de mission (accès fermé à la date choisie ; documents gardés jusqu'à une date décidée par l'avocat)."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    if r['etat'] != 'actif':
        raise Stop('acces_revoque')
    _version(r, data.get('version'))
    rub = _rubriques(data.get('rubriques')) if data.get('rubriques') is not None else json.loads(r['rubriques'])
    if r['qualite'] == 'tiers':
        rub['honoraires'] = False
    fin = _jour(data.get('fin_le')) if 'fin_le' in data else r['fin_le']
    garde = _jour(data.get('documents_jusqu_au')) if 'documents_jusqu_au' in data else r['documents_jusqu_au']
    if garde and (not fin or garde < fin or date.fromisoformat(garde) > date.fromisoformat(fin) + timedelta(days=365)):
        raise Stop('date_invalide')
    quand = maintenant()
    desk.db.execute('UPDATE ec_acces56120 SET rubriques=?, fin_le=?, documents_jusqu_au=?, version=version+1, maj_le=? WHERE id=?',
                    (canon(rub), fin, garde, quand, r['id']))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'acces_regle', r['id'], {'rubriques': rub, 'fin_le': fin, 'documents_jusqu_au': garde})
    return {'id': r['id'], 'message': 'Droits de l’accès enregistrés.'}


def nature_detectee(desk, mid, row):
    """Nature sensible reconnue sur le serveur (le doute retient) : correspondance confidentielle entre avocats, note interne, pièce pénale."""
    from pathlib import PurePosixPath
    from .confidentiel5664 import is_confidential
    from .remises5697 import DOSSIERS_INTERNES
    path = str(row.get('path') or '')
    titre = str(row.get('title') or '')
    kind = fold(str(row.get('kind') or ''))
    parties = [fold(x) for x in PurePosixPath(path).parts[:-1]] if path else []
    if is_confidential(path or titre, subject=titre) or 'confrere' in kind or any('confrere' in x for x in parties):
        return 'correspondance_confreres'
    if path:
        try:
            from .contentieux_pieces5689 import est_interne
            if est_interne(desk, str(mid), path):
                return 'note_interne'
        except Exception:   # noqa: BLE001 — catégorie illisible : le dossier des notes reste contrôlé ci-dessous
            pass
    if kind in ('note_interne', 'note interne', 'memo', 'note_ia') or any(x in DOSSIERS_INTERNES for x in parties):   # « note » seul : genre des livrables structurés, pas une note interne
        return 'note_interne'
    if 'penal' in kind or any(re.search(r'\bpenal|instruction|garde a vue|\bpv\b', x) for x in parties) or re.search(r'\bpenal', fold(titre)):
        return 'penal'
    return ''


def publier(desk, acteur_, acid, data, cle):
    """Publication d'une version EXACTE (approuvée, empreinte) pour UNE personne d'un dossier. Notes internes, correspondances entre confrères
    et pièces pénales : refus par défaut ; seule une décision explicite de l'avocat (case, raison) les publie, avec l'avertissement."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    if r['etat'] != 'actif':
        raise Stop('acces_revoque')
    categorie = str(data.get('categorie') or 'a_lire')
    if categorie not in CATEGORIES or categorie == 'recus':
        raise Stop('categorie_inconnue')
    declaree = str(data.get('nature') or 'document')
    if declaree not in NATURES:
        raise Stop('nature_inconnue')
    v = _P().version_registre(desk, a, r['matter_id'], data.get('document_id'), data.get('version_id'))
    from .collab56121 import exiger_validation   # 5.6.121 (lot CO) : version exacte validée au dernier niveau du circuit (inactif sans circuit)
    exiger_validation(desk, 'espace_client', r['matter_id'], [v['sha256']], a.compte)
    _controle_publication(desk, r, v)   # 5.6.122 (HV7) : version exacte vérifiée avant d'être visible du client
    detectee = nature_detectee(desk, r['matter_id'], v['row'])
    nature = declaree if declaree in SENSIBLES or not detectee else detectee
    decision = ''
    if nature in SENSIBLES:
        if data.get('decision_sensible') is not True:
            raise Stop('decision_sensible_requise')
        justification = texte(data.get('justification'), 500)
        if len(justification) < 10:
            raise Stop('justification_requise')
        decision = canon({'par': a.compte, 'le': maintenant(), 'nature': nature, 'raison': justification, 'avertissement': AVERTISSEMENT_SENSIBLE})
    mot = texte(data.get('mot'), 1000)
    echeance = _jour(data.get('echeance'))
    accord = data.get('accord_demande') is True
    telechargeable = data.get('telechargeable') is not False
    garder = data.get('garder_apres_fin') is True
    parametres = {'acces': r['id'], 'doc': v['document_id'], 'ver': v['version_id'], 'sha': v['sha256'], 'cat': categorie, 'nat': nature, 'mot': mot,
                  'ech': echeance, 'acc': accord, 'tel': telechargeable, 'gar': garder, 'dec': bool(decision)}

    def faire():
        if desk.db.execute('SELECT 1 FROM ec_publications56120 WHERE acces_id=? AND document_id=? AND version_id=?', (r['id'], v['document_id'], v['version_id'])).fetchone():
            raise Stop('deja_publiee')
        pid = _nouvel_id('ecpub')
        desk.db.execute('INSERT INTO ec_publications56120(id,acces_id,matter_id,personne_id,categorie,nature,item_id,document_id,version_id,sha256,taille,titre,mot,'
                        'telechargeable,accord_demande,echeance,garder_apres_fin,decision_sensible,etat,publie_par,publie_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (pid, r['id'], r['matter_id'], r['personne_id'], categorie, nature, v['item_id'], v['document_id'], v['version_id'], v['sha256'], v['taille'],
                         v['titre'][:300], mot, int(telechargeable), int(accord), echeance, int(garder), decision, 'publiee', a.compte, maintenant()))
        _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'publication', pid,
                 {'document': v['document_id'], 'version': v['version_id'], 'sha256': v['sha256'], 'categorie': categorie, 'nature': nature, 'sensible': bool(decision)})
        return {'id': pid}

    out = _executer(desk, a.compte, cle, 'publier', parametres, faire)
    msg = 'Version publiée pour %s : elle restera celle-ci, même si le projet interne change.' % r['p_courriel']
    if decision:
        msg = AVERTISSEMENT_SENSIBLE + ' Publication faite sur votre décision. ' + msg
    return {'id': out['id'], 'rejoue': out['rejoue'], 'message': msg}


def _manifeste_publication(desk, r, v):
    from .controle_envoi56122 import manifeste_fichiers
    item = desk.db.execute('SELECT * FROM prepared_items5689 WHERE id=?', (v['item_id'],)).fetchone()
    if not item or item['matter_id'] != r['matter_id']:
        raise Stop('introuvable')
    raw, nom = _P().octets_version(desk, dict(item), None, v['sha256'])
    m = manifeste_fichiers([{'nom': nom, 'octets': raw}], 'espace_client', [r['p_courriel']], 'Publication dans l’espace client', '')
    return m, r['matter_id'], 'ecpub:%s:%s' % (r['id'], v['sha256'])


def _controle_publication(desk, r, v):
    from . import controle_envoi56122 as hv7
    if hv7.actif(desk):
        hv7.exiger(desk, *_manifeste_publication(desk, r, v))


def manifeste_controle(desk, acteur_, data):
    """5.6.122 (HV7) : ce que le client verra, pour le panneau « Vérifier avant remise » — publication (octets EXACTS de la version
    approuvée choisie) ou réponse du cabinet (texte exact du brouillon). Rend ``(manifeste, dossier, référence)``."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if isinstance(data.get('publication'), dict):
        d = data['publication']
        r = _acces_cabinet(desk, a, str(d.get('acces') or ''))
        doc, ver = d.get('document_id'), d.get('version_id')
        if d.get('version_choisie') and not doc:
            doc, _, ver = str(d['version_choisie']).partition('|')
        v = _P().version_registre(desk, a, r['matter_id'], doc, ver)
        return _manifeste_publication(desk, r, v)
    msg_id = str(data.get('reponse_client') or '')
    if not IDENT.fullmatch(msg_id):
        raise Stop('introuvable')
    m = desk.db.execute("SELECT * FROM ec_messages56120 WHERE id=? AND sens='cabinet'", (msg_id,)).fetchone()
    if not m:
        raise Stop('introuvable')
    r = _acces_cabinet(desk, a, m['acces_id'])
    return _manifeste_reponse(r, m)


def _manifeste_reponse(r, m):
    from .controle_envoi56122 import manifeste_fichiers
    return (manifeste_fichiers([], 'espace_client', [r['p_courriel']], 'Réponse dans l’espace client', m['texte']), r['matter_id'],
            'ecm:%s' % m['id'])


def revoquer_publication(desk, acteur_, pub_id, data):
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(pub_id or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec_publications56120 WHERE id=?', (str(pub_id),)).fetchone()
    if not p:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, p['matter_id'])
    motif = texte(data.get('motif'), 300)
    if len(motif) < 3:
        raise Stop('motif_requis')
    if p['etat'] == 'revoquee':
        return {'id': p['id'], 'message': 'Publication déjà retirée.'}
    _version(p, data.get('version'))
    quand = maintenant()
    desk.db.execute("UPDATE ec_publications56120 SET etat='revoquee', revoque_par=?, revoque_le=?, motif=?, version=version+1 WHERE id=? AND version=?",
                    (a.compte, quand, motif, p['id'], p['version']))
    _journal(desk, p['matter_id'], p['acces_id'], p['personne_id'], a.compte, 'publication_revoquee', p['id'], {'motif': motif})
    return {'id': p['id'], 'message': 'Publication retirée : le client ne la voit plus. Une copie déjà téléchargée ne peut pas être reprise à distance.'}


def regler_publication(desk, acteur_, pub_id, data):
    """Après publication, l'avocat peut seulement décider de ce qui reste téléchargeable et gardé après la fin de mission (la version ne change jamais)."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(pub_id or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec_publications56120 WHERE id=?', (str(pub_id),)).fetchone()
    if not p:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, p['matter_id'])
    _version(p, data.get('version'))
    tel = int(data.get('telechargeable') is True) if 'telechargeable' in data else p['telechargeable']
    gar = int(data.get('garder_apres_fin') is True) if 'garder_apres_fin' in data else p['garder_apres_fin']
    desk.db.execute('UPDATE ec_publications56120 SET telechargeable=?, garder_apres_fin=?, version=version+1 WHERE id=?', (tel, gar, p['id']))
    _journal(desk, p['matter_id'], p['acces_id'], p['personne_id'], a.compte, 'publication_reglee', p['id'], {'telechargeable': bool(tel), 'garder_apres_fin': bool(gar)})
    return {'id': p['id'], 'message': 'Réglage de la publication enregistré.'}


def rediger_etat(desk, acteur_, acid, data):
    """Accueil du client : « où en est mon dossier » et « prochaine étape côté cabinet », rédigés ou validés par le cabinet, en mots simples."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    etape, prochaine = texte(data.get('etape'), 1500), texte(data.get('prochaine'), 1000)
    old = desk.db.execute('SELECT * FROM ec_etat_dossier56120 WHERE acces_id=?', (r['id'],)).fetchone()
    if old:
        _version(old, data.get('version'))
        desk.db.execute('UPDATE ec_etat_dossier56120 SET etape=?, prochaine=?, redige_par=?, redige_le=?, version=version+1 WHERE acces_id=?',
                        (etape, prochaine, a.compte, maintenant(), r['id']))
    else:
        desk.db.execute('INSERT INTO ec_etat_dossier56120(acces_id,matter_id,etape,prochaine,redige_par,redige_le) VALUES(?,?,?,?,?,?)',
                        (r['id'], r['matter_id'], etape, prochaine, a.compte, maintenant()))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'etat_dossier_publie', r['id'], {})
    return {'id': r['id'], 'message': 'État du dossier publié pour le client.'}


def etat_procedure(desk, acteur_, acid, data):
    """État d'un acte de procédure montré au client en mots simples : préparé → signé → signifié → soumis au greffe → accepté → justificatif.
    « Soumis » n'est jamais présenté comme « accepté » : l'état est choisi par l'avocat, sur pièce."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    etat = str(data.get('etat') or '')
    if etat not in ETATS_PROCEDURE:
        raise Stop('champ_invalide')
    libelle = texte(data.get('libelle'), 200)
    if not libelle:
        raise Stop('texte_requis')
    jour = _jour(data.get('jour'))
    pid = str(data.get('id') or '')
    if pid:
        old = desk.db.execute('SELECT * FROM ec_procedure56120 WHERE id=? AND acces_id=?', (pid, r['id'])).fetchone()
        if not old:
            raise Stop('introuvable')
        _version(old, data.get('version'))
        desk.db.execute('UPDATE ec_procedure56120 SET libelle=?, etat=?, jour=?, maj_par=?, maj_le=?, version=version+1 WHERE id=?',
                        (libelle, etat, jour, a.compte, maintenant(), pid))
    else:
        pid = _nouvel_id('ecpr')
        desk.db.execute('INSERT INTO ec_procedure56120(id,acces_id,matter_id,libelle,etat,jour,maj_par,maj_le) VALUES(?,?,?,?,?,?,?,?)',
                        (pid, r['id'], r['matter_id'], libelle, etat, jour, a.compte, maintenant()))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'etat_procedure', pid, {'etat': etat})
    return {'id': pid, 'message': 'État de l’acte publié pour le client : %s.' % ETATS_PROCEDURE[etat]}


def procedure(desk, acces):
    return [dict(x) for x in desk.db.execute('SELECT * FROM ec_procedure56120 WHERE acces_id=? ORDER BY maj_le DESC', (acces['id'],))]


def publier_informations(desk, acteur_, acid, data):
    """Questionnaire prérempli à vérifier : lignes « Libellé : valeur » publiées ; le client les confirme (version exacte) ou signale une correction."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    lignes = [x for x in str(data.get('champs') or '').replace('\r\n', '\n').split('\n') if x.strip()][:40]
    champs = []
    for x in lignes:
        lib, _, val = x.partition(':')
        champs.append({'libelle': texte(lib, 120), 'valeur': texte(val, 400)})
    if not champs:
        raise Stop('champs_requis')
    from .collab56121 import exiger_validation, empreinte_texte   # 5.6.121 (lot CO) : texte exact des informations validé au dernier niveau (inactif sans circuit)
    exiger_validation(desk, 'espace_client', r['matter_id'], [empreinte_texte('\n'.join(lignes))], a.compte, objet='informations_publiees')
    empreinte = sha(canon(champs), maintenant())
    old = desk.db.execute('SELECT * FROM ec_informations56120 WHERE acces_id=?', (r['id'],)).fetchone()
    if old:
        _version(old, data.get('version'))
        desk.db.execute('UPDATE ec_informations56120 SET champs=?, empreinte=?, publie_par=?, publie_le=?, version=version+1 WHERE acces_id=?',
                        (canon(champs), empreinte, a.compte, maintenant(), r['id']))
    else:
        desk.db.execute('INSERT INTO ec_informations56120(acces_id,matter_id,champs,empreinte,publie_par,publie_le) VALUES(?,?,?,?,?,?)',
                        (r['id'], r['matter_id'], canon(champs), empreinte, a.compte, maintenant()))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'informations_publiees', r['id'], {'champs': len(champs)})
    return {'id': r['id'], 'message': 'Informations publiées : le client peut les confirmer ou signaler une correction.'}


def repondre(desk, acteur_, acid, data, cle):
    """Réponse du cabinet : enregistrée en BROUILLON (trois rôles) ; elle ne part qu'au geste « Envoyer au client » d'un avocat."""
    a = _acteur(acteur_)
    r = _acces_cabinet(desk, a, acid)
    t = texte(data.get('texte'), MAX_TEXTE)
    if not t:
        raise Stop('texte_requis')
    en_reponse = str(data.get('en_reponse_a') or '')
    if en_reponse and not desk.db.execute('SELECT 1 FROM ec_messages56120 WHERE id=? AND acces_id=?', (en_reponse, r['id'])).fetchone():
        raise Stop('introuvable')

    def faire():
        mid = _nouvel_id('ecm')
        desk.db.execute('INSERT INTO ec_messages56120(id,acces_id,matter_id,personne_id,sens,genre,texte,etat,en_reponse_a,brouillon,auteur,cree_le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)', (mid, r['id'], r['matter_id'], r['personne_id'], 'cabinet', 'texte', t, '', en_reponse, 1, a.compte, maintenant()))
        _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'reponse_brouillon', mid, {})
        return {'id': mid}

    out = _executer(desk, a.compte, cle, 'repondre', {'acces': r['id'], 't': t, 'r': en_reponse}, faire)
    return {'id': out['id'], 'message': 'Réponse enregistrée en brouillon : rien n’est parti. Un avocat l’envoie au client.'}


def envoyer_reponse(desk, acteur_, msg_id, data):
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(msg_id or '')):
        raise Stop('introuvable')
    m = desk.db.execute("SELECT * FROM ec_messages56120 WHERE id=? AND sens='cabinet'", (str(msg_id),)).fetchone()
    if not m:
        raise Stop('introuvable')
    r = _acces_cabinet(desk, a, m['acces_id'])
    if not m['brouillon']:
        raise Stop('deja_envoye')
    _version(m, data.get('version'))
    if r['etat'] != 'actif':
        raise Stop('acces_revoque')
    from .collab56121 import exiger_validation, empreinte_texte   # 5.6.121 (lot CO) : texte exact validé au dernier niveau (inactif sans circuit)
    exiger_validation(desk, 'espace_client', r['matter_id'], [empreinte_texte(m['texte'])], a.compte)
    from . import controle_envoi56122 as hv7   # 5.6.122 (HV7) : texte exact vérifié avant d'être visible du client
    if hv7.actif(desk):
        hv7.exiger(desk, *_manifeste_reponse(r, m))
    quand = maintenant()
    desk.db.execute('UPDATE ec_messages56120 SET brouillon=0, envoye_par=?, envoye_le=?, version=version+1 WHERE id=? AND brouillon=1', (a.compte, quand, m['id']))
    if m['en_reponse_a']:
        desk.db.execute("UPDATE ec_messages56120 SET etat='repondu' WHERE id=? AND sens='client'", (m['en_reponse_a'],))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'reponse_envoyee', m['id'], {})
    return {'id': m['id'], 'message': 'Réponse envoyée dans l’espace du client.'}


def retranscrire(desk, acteur_, msg_id, data):
    """5.6.121 (audit 5.6.120, B120-05) : « Réessayer la transcription » d'un message vocal marqué « transcription indisponible » (par exemple
    après une ancienne contention du moteur, que l'on ne peut pas distinguer d'un enregistrement inutilisable). Geste d'un administrateur, après
    contrôle, jamais automatique : l'enregistrement est conservé tel quel (empreinte relue, rien n'est effacé), le message redevient « reçu »
    et repasse par la file locale (pause de l'IA respectée) ; le geste est journalisé."""
    a = _acteur(acteur_)
    _personne(desk, a)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    if not IDENT.fullmatch(str(msg_id or '')):
        raise Stop('introuvable')
    m = desk.db.execute("SELECT * FROM ec_messages56120 WHERE id=? AND sens='client' AND genre='vocal'", (str(msg_id),)).fetchone()
    if not m:
        raise Stop('introuvable')
    r = _acces_cabinet(desk, a, m['acces_id'])
    _version(m, data.get('version'))
    if m['etat'] != 'transcription_indisponible':
        raise Stop('transcription_non_relancable')
    try:
        octets_vocal(desk, dict(m))
    except (Stop, OSError):
        raise Stop('enregistrement_vocal_illisible') from None
    n = desk.db.execute("UPDATE ec_messages56120 SET etat='recu', transcription='', transcrit_le='', version=version+1 "
                        "WHERE id=? AND etat='transcription_indisponible' AND version=?", (m['id'], m['version'])).rowcount
    if n != 1:
        desk.db.rollback()
        raise Stop('version_perimee')
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'transcription_relancee', m['id'], {'etat_precedent': 'transcription_indisponible'},
             commit=False)
    desk.db.commit()
    _lancer_transcription(desk.c)
    return {'id': m['id'], 'message': 'Transcription relancée : le message vocal est de nouveau dans la file de transcription locale. L’enregistrement est conservé.'}


def decider_proposition(desk, acteur_, prop_id, data):
    a = _acteur(acteur_)
    if not IDENT.fullmatch(str(prop_id or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec_propositions56120 WHERE id=?', (str(prop_id),)).fetchone()
    if not p:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, p['matter_id'])
    decision = str(data.get('decision') or '')
    if decision not in ('retenue', 'ecartee'):
        raise Stop('champ_invalide')
    if p['etat'] != 'proposee':
        raise Stop('deja_decide')
    desk.db.execute("UPDATE ec_propositions56120 SET etat=?, decide_par=?, decide_le=? WHERE id=? AND etat='proposee'", (decision, a.compte, maintenant(), p['id']))
    _journal(desk, p['matter_id'], p['acces_id'], '', a.compte, 'proposition_' + decision, p['id'], {'genre': p['genre']})
    return {'id': p['id'], 'message': 'Proposition %s. Rien n’est parti vers le client.' % ('retenue' if decision == 'retenue' else 'écartée')}


def traiter_acte(desk, acteur_, acte_id):
    a = _acteur(acteur_)
    if not IDENT.fullmatch(str(acte_id or '')):
        raise Stop('introuvable')
    r = desk.db.execute('SELECT * FROM ec_actes56120 WHERE id=?', (str(acte_id),)).fetchone()
    if not r:
        raise Stop('introuvable')
    _dossier_cabinet(desk, a, r['matter_id'])
    desk.db.execute("UPDATE ec_actes56120 SET traite_par=?, traite_le=? WHERE id=? AND traite_le=''", (a.compte, maintenant(), r['id']))
    desk.db.commit()
    return {'id': r['id'], 'message': 'Marqué comme traité (rien n’entre dans les faits du dossier sans votre décision).'}


def ouvrir_creneau(desk, acteur_, acid, data):
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    r = _acces_cabinet(desk, a, acid)
    try:
        debut = datetime.fromisoformat(str(data.get('debut') or '')).replace(tzinfo=None)
        fin = datetime.fromisoformat(str(data.get('fin') or '')).replace(tzinfo=None)
    except ValueError:
        raise Stop('creneau_invalide') from None
    tzc = _P().tz(desk)
    debut_u, fin_u = debut.replace(tzinfo=tzc).astimezone(timezone.utc), fin.replace(tzinfo=tzc).astimezone(timezone.utc)
    if fin_u <= debut_u or debut_u <= _maintenant_dt() or fin_u - debut_u > timedelta(hours=8):
        raise Stop('creneau_invalide')
    mode = str(data.get('mode') or 'cabinet')
    if mode not in ('cabinet', 'visio', 'telephone'):
        raise Stop('champ_invalide')
    lieu = texte(data.get('lieu'), 300)
    if mode == 'visio' and lieu and not lieu.startswith('https://'):
        raise Stop('champ_invalide')
    cid = _nouvel_id('eccr')
    desk.db.execute('INSERT INTO ec_creneaux56120(id,acces_id,matter_id,debut,fin,mode,lieu,etat,ouvert_par,ouvert_le) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (cid, r['id'], r['matter_id'], debut_u.isoformat(timespec='seconds'), fin_u.isoformat(timespec='seconds'), mode, lieu, 'ouvert', a.compte, maintenant()))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'creneau_ouvert', cid, {})
    return {'id': cid, 'message': 'Créneau proposé au client.'}


def confirmer_creneau(desk, acteur_, cid, data):
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(cid or '')):
        raise Stop('introuvable')
    c = desk.db.execute('SELECT * FROM ec_creneaux56120 WHERE id=?', (str(cid),)).fetchone()
    if not c:
        raise Stop('introuvable')
    r = _acces_cabinet(desk, a, c['acces_id'])
    decision = 'annule' if data.get('decision') == 'annuler' else 'confirme'
    if c['etat'] not in ('ouvert', 'demande') or (decision == 'confirme' and c['etat'] != 'demande'):
        raise Stop('deja_decide')
    _version(c, data.get('version'))
    desk.db.execute('UPDATE ec_creneaux56120 SET etat=?, confirme_par=?, confirme_le=?, version=version+1 WHERE id=?', (decision, a.compte, maintenant(), c['id']))
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'creneau_' + decision, c['id'], {})
    return {'id': c['id'], 'message': 'Rendez-vous confirmé dans l’espace du client.' if decision == 'confirme' else 'Créneau retiré.'}


def fermer_personne(desk, acteur_, personne_id, data):
    """Fermer le compte d'une personne (tous ses accès) : sessions fermées tout de suite ; l'historique et les publications restent."""
    a = _acteur(acteur_)
    _personne(desk, a)
    _valideur(a)
    if not IDENT.fullmatch(str(personne_id or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec_personnes56120 WHERE id=? AND cabinet=?', (str(personne_id), cabinet(desk))).fetchone()
    if not p:
        raise Stop('introuvable')
    visibles = [r['matter_id'] for r in desk.db.execute('SELECT matter_id FROM ec_acces56120 WHERE personne_id=?', (p['id'],))]
    if not visibles:
        raise Stop('introuvable')
    for mid in visibles:                                       # la personne n'est fermée que par quelqu'un qui voit tous ses dossiers
        _dossier_cabinet(desk, a, mid)
    _version(p, data.get('version'))
    desk.db.execute("UPDATE ec_personnes56120 SET etat='fermee', ferme_par=?, ferme_le=?, version=version+1, maj_le=? WHERE id=?",
                    (a.compte, maintenant(), maintenant(), p['id']))
    _journal(desk, '', '', p['id'], a.compte, 'personne_fermee', p['id'], {})
    fermer_sessions(desk.c['state_dir'], p['id'])
    return {'id': p['id'], 'message': 'Compte fermé : la personne ne peut plus se connecter.'}


def reinitialiser_2fa(desk, acteur_, personne_id, data):
    """Téléphone perdu : l'administrateur réinitialise la double authentification ; une nouvelle invitation sera nécessaire."""
    from . import totp5688
    a = _acteur(acteur_)
    _personne(desk, a)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    if not IDENT.fullmatch(str(personne_id or '')):
        raise Stop('introuvable')
    p = desk.db.execute('SELECT * FROM ec_personnes56120 WHERE id=? AND cabinet=?', (str(personne_id), cabinet(desk))).fetchone()
    if not p:
        raise Stop('introuvable')
    db = comptes(desk.c['state_dir'])
    try:
        totp5688.reset(db, proprietaire(p['id']))
        db.execute('DELETE FROM sessions WHERE personne_id=?', (p['id'],))
        db.commit()
    finally:
        db.close()
    desk.db.execute("UPDATE ec_personnes56120 SET etat='invitee', version=version+1, maj_le=? WHERE id=? AND etat='active'", (maintenant(), p['id']))
    _journal(desk, '', '', p['id'], a.compte, 'double_authentification_reinitialisee', p['id'], {})
    return {'id': p['id'], 'message': 'Double authentification réinitialisée : envoyez une nouvelle invitation à la personne.'}


# ------------------------------------------------------------------------------------------------ vues du cabinet
def vue_dossier(desk, acteur_, mid):
    a = _acteur(acteur_)
    m = _dossier_cabinet(desk, a, mid)
    out = []
    for r in desk.db.execute('SELECT a.*, p.courriel, p.nom, p.societe, p.etat AS p_etat, p.version AS p_version FROM ec_acces56120 a JOIN ec_personnes56120 p '
                             'ON p.id=a.personne_id WHERE a.matter_id=? AND p.cabinet=? ORDER BY a.cree_le', (m['id'], cabinet(desk))):
        d = dict(r)
        d['rubriques'] = json.loads(r['rubriques'] or '{}')
        d['phase'] = phase_acces(r, _aujourdhui(desk)) if r['p_etat'] == 'active' else ('ferme' if r['p_etat'] == 'fermee' else 'en_attente')
        d['publications'] = [dict(x) for x in desk.db.execute('SELECT * FROM ec_publications56120 WHERE acces_id=? ORDER BY publie_le DESC', (r['id'],))]
        d['invitations'] = [dict(x) for x in desk.db.execute('SELECT * FROM ec_invitations56120 WHERE acces_id=? ORDER BY prepare_le DESC LIMIT 3', (r['id'],))]
        d['messages'] = [dict(x) for x in desk.db.execute('SELECT * FROM ec_messages56120 WHERE acces_id=? ORDER BY cree_le DESC LIMIT 30', (r['id'],))]
        d['actes'] = [dict(x) for x in desk.db.execute('SELECT * FROM ec_actes56120 WHERE acces_id=? ORDER BY quand DESC LIMIT 30', (r['id'],))]
        d['depots'] = [dict(x) for x in desk.db.execute('SELECT id,demande_id,nom_neutralise,type_reel,taille,sha256,etat,motif,recu_le,version FROM partages_client_quarantaine56109 '
                                                        'WHERE partage_id=? ORDER BY recu_le DESC LIMIT 30', (r['id'],))]
        d['propositions'] = [dict(x) for x in desk.db.execute("SELECT * FROM ec_propositions56120 WHERE acces_id=? ORDER BY cree_le DESC LIMIT 30", (r['id'],))]
        d['creneaux'] = [dict(x) for x in desk.db.execute("SELECT * FROM ec_creneaux56120 WHERE acces_id=? ORDER BY debut DESC LIMIT 20", (r['id'],))]
        d['etat_dossier'] = etat_dossier(desk, {'id': r['id']})
        info = desk.db.execute('SELECT * FROM ec_informations56120 WHERE acces_id=?', (r['id'],)).fetchone()
        d['informations'] = dict(info) if info else None
        out.append(d)
    journal = [dict(r) for r in desk.db.execute('SELECT * FROM ec_journal56120 WHERE matter_id=? ORDER BY id DESC LIMIT 60', (m['id'],))]
    return {'dossier': m['id'], 'acces': out, 'journal': journal, 'contacts': contacts_dossier(desk, m), 'reglages': reglages(desk)}


def apercu(desk, acteur_, acid, rubrique='accueil', prefix=''):
    """« Voir comme ce client » : la page EXACTE que voit cette personne (mêmes contrôles, mêmes fonctions de rendu), en lecture seule,
    sans ouvrir de session à sa place, sans compter de visite ni de lecture ; l'aperçu est inscrit à l'historique."""
    a = _acteur(acteur_)
    r = _acces_cabinet(desk, a, acid)
    if rubrique not in RUBRIQUES:
        rubrique = 'accueil'
    ctx = {'prefix': prefix, 'apercu': True, 'csrf': '', 'personne': {'id': r['personne_id'], 'nom': r['p_nom'], 'courriel': r['p_courriel']}}
    try:
        acces = acces_client(desk, r['personne_id'], r['id'], None)
        acces['_precedente'] = _visite_lecture(desk, acces)
        if not acces['rub'].get(rubrique):
            rubrique = next((k for k in RUBRIQUES if acces['rub'].get(k)), '')
        corps = rendre_rubrique(desk, ctx, acces, rubrique) if rubrique else _neutre_html()
        nav = _nav(ctx, acces, rubrique, acces_de_la_personne(desk, r['personne_id']))
    except Stop:
        corps, nav = _neutre_html(), ''
    _journal(desk, r['matter_id'], r['id'], r['personne_id'], a.compte, 'apercu', rubrique, {})
    return '<div class="ec120-apercu" inert><p class="ec120-bandeau">Aperçu de ce que voit %s — lecture seule, aucune session ouverte</p>%s%s</div>' % (
        e(r['p_nom'] or r['p_courriel']), nav, corps)


# ================================================================================================ rendu (client et aperçu)
def _url(ctx, chemin=''):
    return e(str(ctx['prefix']) + RACINE + chemin, quote=True)


def _lien(ctx, chemin, libelle, cls=''):
    if ctx.get('apercu'):
        return '<span class="ec120-lien-apercu%s">%s</span>' % ((' ' + cls) if cls else '', e(libelle))
    return '<a href="%s"%s>%s</a>' % (_url(ctx, chemin), (' class="%s"' % cls) if cls else '', e(libelle))


def _formulaire(ctx, action, contenu, bouton, cls='ec120-btn', multipart=False, confirmer=''):
    if ctx.get('apercu'):
        return '<div class="ec120-form ec120-form-apercu">%s<button class="%s" type="button" disabled>%s</button></div>' % (contenu, cls, e(bouton))
    return ('<form class="ec120-form" method="post" action="%s"%s%s><input type="hidden" name="jeton" value="%s">%s<button class="%s" type="submit">%s</button></form>') % (
        _url(ctx, action), ' enctype="multipart/form-data"' if multipart else '', (' data-ec120-confirmer="%s"' % e(confirmer, quote=True)) if confirmer else '',
        e(ctx.get('csrf') or '', quote=True), contenu, cls, e(bouton))


def _neutre_html():
    return '<section class="ec120-carte"><h1>Page introuvable</h1><p>%s</p></section>' % e(NEUTRE)


def _nav(ctx, acces, rubrique, tous):
    base = '/a/%s/' % acces['id']
    items = ''.join('<li><span aria-current="page" class="ec120-onglet ec120-actif">%s</span></li>' % e(lib) if k == rubrique else
                    '<li>%s</li>' % _lien(ctx, base + k, lib, 'ec120-onglet') for k, lib in RUBRIQUES.items() if acces['rub'].get(k))
    autres = ''
    if len(tous) > 1:
        autres = '<p class="ec120-autres">Vos autres dossiers : %s</p>' % ' · '.join(
            _lien(ctx, '/a/%s/accueil' % x['id'], _titre_dossier(x['dossier'])) for x in tous if x['id'] != acces['id'])
    fin = ''
    if acces['phase'] == 'documents_seulement':
        fin = '<p class="ec120-info" role="status">La mission est terminée : seuls les documents gardés par le cabinet restent disponibles, jusqu’au %s.</p>' % e(
            _date_lisible(None, acces['documents_jusqu_au']))
    elif acces['fin_le']:
        fin = '<p class="ec120-muted">Accès ouvert jusqu’au %s.</p>' % e(_date_lisible(None, acces['fin_le']))
    return ('<nav class="ec120-nav" aria-label="Rubriques"><p class="ec120-dossier">%s</p><ul>%s</ul>%s%s</nav>') % (
        e(_titre_dossier(acces['dossier'])), items, autres, fin)


def rendre_rubrique(desk, ctx, acces, rubrique, detail=None):
    if rubrique == 'accueil':
        return _accueil(desk, ctx, acces)
    if rubrique == 'documents':
        return _documents(desk, ctx, acces)
    if rubrique == 'echanges':
        return _echanges(desk, ctx, acces)
    if rubrique == 'honoraires':
        return _honoraires(desk, ctx, acces)
    if rubrique == 'rendezvous':
        return _rendezvous(desk, ctx, acces)
    return _neutre_html()


def _accueil(desk, ctx, acces):
    pubs = publications_visibles(desk, acces)
    depuis = acces.get('_precedente', '')
    et = etat_dossier(desk, acces)
    taches = a_faire(desk, acces, pubs)
    nouv = nouveautes(desk, acces, depuis, pubs)
    base = '/a/%s/' % acces['id']
    liste_taches = ''.join('<li>%s%s</li>' % (_lien(ctx, base + t['cible'], t['libelle']), (' <span class="ec120-echeance">avant le %s</span>' % e(_date_lisible(desk, t['echeance'])))
                                               if t['echeance'] else '') for t in taches) or '<li class="ec120-muted">Rien à faire pour l’instant.</li>'
    liste_nouv = ''.join('<li>%s <span class="ec120-muted">%s</span></li>' % (_lien(ctx, base + n['cible'], n['libelle']), e(_date_lisible(desk, n['quand'])))
                         for n in nouv) or ('<li class="ec120-muted">Rien de nouveau depuis votre dernière visite.</li>' if depuis else
                                            '<li class="ec120-muted">Première visite : bienvenue.</li>')
    actes_proc = ''.join('<li><strong>%s</strong> — %s%s</li>' % (e(x['libelle']), e(ETATS_PROCEDURE.get(x['etat'], '')),
                                                               (' <span class="ec120-muted">(%s)</span>' % e(_date_lisible(desk, x['jour']))) if x['jour'] else '')
                         for x in procedure(desk, acces))
    return ('<section class="ec120-grille" aria-label="Accueil">'
            '<article class="ec120-carte"><h2>Où en est mon dossier</h2><p>%s</p>%s' + ('<h3>Actes de procédure</h3><ul class="ec120-liste" data-ec120="procedure">%s</ul>' % actes_proc
                                                                                      if actes_proc else '') + '</article>'
            '<article class="ec120-carte ec120-accent"><h2>Ce que je dois faire</h2><ul class="ec120-liste">%s</ul></article>'
            '<article class="ec120-carte"><h2>La prochaine étape côté cabinet</h2><p>%s</p></article>'
            '<article class="ec120-carte"><h2>Nouveau depuis ma dernière visite</h2><ul class="ec120-liste">%s</ul></article></section>') % (
        e(et['etape']) if et and et['etape'] else '<span class="ec120-muted">Le cabinet n’a pas encore rédigé l’état de votre dossier.</span>',
        ('<p class="ec120-muted">Mis à jour le %s.</p>' % e(_date_lisible(desk, et['redige_le']))) if et and et['etape'] else '',
        liste_taches,
        e(et['prochaine']) if et and et['prochaine'] else '<span class="ec120-muted">Non précisée pour l’instant.</span>',
        liste_nouv)


def _carte_publication(desk, ctx, acces, p):
    base = '/a/%s/doc/%s' % (acces['id'], p['id'])
    badge = ''
    if p['remplacee_par']:
        badge = '<span class="ec120-badge ec120-ancien">Version du %s, remplacée</span>' % e(_date_lisible(desk, p['publie_le']))
    elif p['versions_publiees'] > 1:
        badge = '<span class="ec120-badge ec120-nouveau">Nouvelle version</span>'
    return '<li class="ec120-doc">%s %s <span class="ec120-muted">publié le %s</span></li>' % (_lien(ctx, base, p['titre']), badge, e(_date_lisible(desk, p['publie_le'])))


def _documents(desk, ctx, acces):
    pubs = publications_visibles(desk, acces)
    blocs = ''
    for cat in ('a_lire', 'a_signer', 'a_completer', 'remis'):
        lignes = [p for p in pubs if p['categorie'] == cat]
        contenu = ''.join(_carte_publication(desk, ctx, acces, p) for p in lignes) or '<li class="ec120-muted">Aucun document.</li>'
        blocs += '<section class="ec120-carte" aria-labelledby="ec120-cat-%s"><h2 id="ec120-cat-%s">%s</h2><ul class="ec120-liste">%s</ul></section>' % (
            cat, cat, e(CATEGORIES[cat]), contenu)
    if acces['phase'] == 'ouvert':
        blocs += _bloc_informations(desk, ctx, acces)
        blocs += _bloc_pieces(desk, ctx, acces)
    deps = depots_client(desk, acces)
    accuses = _ec121.accuses_acces(desk, acces['id'])           # 5.6.121 (lot EC2) : accusé de réception de chaque dépôt
    contenu = ''.join('<li>%s <span class="ec120-muted">%s · %s</span> — %s%s</li>' % (
        e(d['nom_neutralise']), e(_taille(d['taille'])), e(mention(acces['qualite'], _date_lisible(desk, d['recu_le']))), e(ETATS_DEPOT.get(d['etat'], d['etat'])),
        _ec121.accuse_ligne_html(desk, ctx, acces, d, accuses))
        for d in deps) or '<li class="ec120-muted">Vous n’avez encore rien déposé.</li>'
    blocs += '<section class="ec120-carte" id="recus" aria-labelledby="ec120-cat-recus"><h2 id="ec120-cat-recus">%s</h2><ul class="ec120-liste">%s</ul></section>' % (
        e(CATEGORIES['recus']), contenu)
    return '<div class="ec120-grille">%s</div>' % blocs


def _taille(n):
    n = int(n or 0)
    return '%d octets' % n if n < 1024 else ('%.0f Ko' % (n / 1024) if n < 1024 * 1024 else '%.1f Mo' % (n / 1024 / 1024))


def _bloc_informations(desk, ctx, acces):
    info = informations(desk, acces) if acces['qualite'] != 'tiers' else None
    if not info:
        return ''
    lignes = ''.join('<div class="ec120-ligne"><dt>%s</dt><dd>%s</dd></div>' % (e(c['libelle']), e(c['valeur'])) for c in info['champs'])
    if info['confirme_le']:
        action = '<p class="ec120-ok" role="status">Vous avez confirmé ces informations le %s.</p>' % e(_date_lisible(desk, info['confirme_le']))
    else:
        action = _formulaire(ctx, '/a/%s/informations/confirmer' % acces['id'], '<input type="hidden" name="empreinte" value="%s">' % e(info['empreinte'], quote=True),
                             'Confirmer mes informations', 'ec120-btn ec120-principal')
    correction = _formulaire(ctx, '/a/%s/informations/corriger' % acces['id'],
                             '<label for="ec120-corr">Une information est inexacte ? Indiquez la correction</label><textarea id="ec120-corr" name="texte" maxlength="4000" required></textarea>',
                             'Signaler une correction', 'ec120-btn ec120-secondaire')
    return ('<section class="ec120-carte" id="informations" aria-labelledby="ec120-info-t"><h2 id="ec120-info-t">Mes informations</h2>'
            '<p class="ec120-muted">Vérifiez les informations vous concernant. Confirmer atteste leur exactitude ; ce n’est ni un accord sur un document, ni une signature.</p>'
            '<dl class="ec120-champs">%s</dl>%s%s</section>') % (lignes, action, correction)


def _bloc_pieces(desk, ctx, acces):
    pieces = pieces_demandees(desk, acces)
    lignes = ''
    for p in pieces:
        etat = 'Acceptée par le cabinet' if p['accepte'] else ('Transmise : en attente d’acceptation par le cabinet' if p['fait'] else '')   # transmis ≠ accepté
        deps = ''.join('<li class="ec120-muted">%s — %s</li>' % (e(d['nom_neutralise']), e(ETATS_DEPOT.get(d['etat'], d['etat']))) for d in p['depots'])
        action = ''
        if not p['accepte']:
            ident = 'ec120-f-' + hashlib.sha256(p['ref'].encode()).hexdigest()[:10]
            action = _formulaire(ctx, '/a/%s/deposer' % acces['id'],
                                 '<input type="hidden" name="ref" value="%s"><label for="%s">Fichier pour « %s »</label>'
                                 '<input id="%s" type="file" name="fichier" required accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.docx,.odt,.xlsx,.ods,.doc,.xls,.rtf,.txt,.csv">' % (
                                     e(p['ref'], quote=True), ident, e(p['libelle']), ident), 'Déposer', 'ec120-btn', multipart=True)
        lignes += '<li class="ec120-piece"><p><strong>%s</strong>%s</p><ul>%s</ul>%s</li>' % (e(p['libelle']), (' — ' + e(etat)) if etat else '', deps, action)
    libre = _formulaire(ctx, '/a/%s/deposer' % acces['id'],
                        '<label for="ec120-libre">Autre document à transmettre au cabinet</label><input id="ec120-libre" type="file" name="fichier" required>',
                        'Déposer', 'ec120-btn ec120-secondaire', multipart=True)
    return ('<section class="ec120-carte" id="pieces" aria-labelledby="ec120-pieces-t"><h2 id="ec120-pieces-t">Pièces demandées</h2>'
            '<p class="ec120-muted">6 Mo au plus par fichier ; PDF, images, documents bureautiques ou texte. Chaque fichier est vérifié par le cabinet avant d’entrer dans votre dossier.</p>'
            '<ul class="ec120-liste">%s</ul>%s</section>') % (lignes or '<li class="ec120-muted">Aucune pièce demandée.</li>', libre)


def rendre_document(desk, ctx, acces, pub):
    base = '/a/%s/doc/%s' % (acces['id'], pub['id'])
    pubs = publications_visibles(desk, acces)
    autres = [p for p in pubs if p['document_id'] == pub['document_id'] and p['id'] != pub['id']]
    actuelle = next((p for p in pubs if p['id'] == pub['id']), pub)
    versions = ''
    if actuelle.get('remplacee_par'):
        versions = '<p class="ec120-info" role="status">Cette version du %s a été remplacée par une %s.</p>' % (
            e(_date_lisible(desk, pub['publie_le'])), _lien(ctx, '/a/%s/doc/%s' % (acces['id'], actuelle['remplacee_par']['id']), 'nouvelle version'))
    if autres:
        versions += '<p class="ec120-muted">Autres versions publiées : %s</p>' % ', '.join(
            _lien(ctx, '/a/%s/doc/%s' % (acces['id'], p['id']), 'version du ' + _date_lisible(desk, p['publie_le'])) for p in autres)
    fichiers = _lien(ctx, base + '/fichier?mode=lire', 'Ouvrir', 'ec120-btn ec120-secondaire')
    if pub['telechargeable']:
        fichiers += ' ' + _lien(ctx, base + '/fichier?mode=telecharger', 'Télécharger', 'ec120-btn ec120-secondaire')
    actions = ''
    if acces['phase'] == 'ouvert' and acces['qualite'] != 'tiers':
        if pub['accord_demande']:
            fait = accord_donne(desk, acces, pub)
            if fait:
                actions += '<p class="ec120-ok" role="status">Vous avez donné votre accord sur cette version le %s. %s</p>' % (
                    e(_date_lisible(desk, fait['quand'])), e(MENTION_ACCORD))
            elif not actuelle.get('remplacee_par'):
                actions += ('<section class="ec120-action" aria-labelledby="ec120-accord-t"><h2 id="ec120-accord-t">Accord sur ce projet</h2><p>%s</p>%s</section>') % (
                    e(MENTION_ACCORD), _formulaire(ctx, base + '/accord', '<input type="hidden" name="sha256" value="%s">' % e(pub['sha256'], quote=True),
                                                    'Donner mon accord sur ce projet', 'ec120-btn ec120-principal',
                                                    confirmer='Donner votre accord sur cette version exacte ? Ce n’est pas une signature.'))
        sig = signature_de(desk, pub)
        if sig:
            if sig['etat'] in ('en_cours', 'partiellement_signe'):
                actions += ('<section class="ec120-action" aria-labelledby="ec120-sig-t"><h2 id="ec120-sig-t">Signer</h2><p>Le cabinet vous a envoyé ce document en '
                            'signature électronique par %s. Ouvrez le lien reçu de %s pour signer.</p><p class="ec120-muted">État : %s</p></section>') % (
                    e(sig['prestataire']), e(sig['prestataire']), e(sig['libelle']))
            else:
                actions += '<p class="ec120-muted">Signature : %s.</p>' % e(sig['libelle'])
    if acces['phase'] == 'ouvert' and acces['qualite'] != 'tiers':
        actions += ('<section class="ec120-action" aria-labelledby="ec120-com-t"><h2 id="ec120-com-t">Commenter</h2>%s</section>') % _formulaire(
            ctx, base + '/commentaire',
            '<label for="ec120-passage">Passage concerné (page, paragraphe ou citation)</label><input id="ec120-passage" name="passage" maxlength="300">'
            '<label for="ec120-com">Votre commentaire</label><textarea id="ec120-com" name="texte" maxlength="4000" required></textarea>',
            'Envoyer mon commentaire', 'ec120-btn ec120-secondaire')
        mes = [x for x in actes(desk, acces, 'commentaire') if x['publication_id'] == pub['id']]
        if mes:
            actions += '<ul class="ec120-liste">%s</ul>' % ''.join('<li>%s%s <span class="ec120-muted">%s</span></li>' % (
                ('« %s » : ' % e(x['passage'])) if x['passage'] else '', e(x['texte']), e(mention(x['origine'], _date_lisible(desk, x['quand'])))) for x in mes)
    return ('<article class="ec120-carte ec120-document"><p>%s</p><h1>%s</h1><p class="ec120-muted">%s · publié le %s · %s</p>%s%s<p class="ec120-fichiers">%s</p>'
            '<p class="ec120-empreinte">Empreinte de cette version : <code>%s</code></p>%s</article>') % (
        _lien(ctx, '/a/%s/documents' % acces['id'], '← Documents'), e(pub['titre']), e(CATEGORIES.get(pub['categorie'], '')), e(_date_lisible(desk, pub['publie_le'])),
        e(_taille(pub['taille'])), ('<p class="ec120-mot">%s</p>' % e(pub['mot'])) if pub['mot'] else '', versions, fichiers, e(pub['sha256'][:16] + '…'), actions)


def _echanges(desk, ctx, acces):
    fil = ''
    for m in messages(desk, acces):
        if m['sens'] == 'client':
            if m['genre'] == 'vocal':
                contenu = ('<p>Message vocal</p>%s' % ('' if ctx.get('apercu') else '<audio controls preload="none" src="%s"></audio>' % _url(ctx, '/a/%s/vocal/%s' % (acces['id'], m['id']))))
                if m['etat'] == 'transcription_disponible' or (m['etat'] == 'repondu' and m['transcription']):
                    contenu += '<p class="ec120-transcription"><span class="ec120-badge">Transcription automatique</span> %s</p>' % e(m['transcription'])
            else:
                contenu = '<p>%s</p>' % e(m['texte'])
            fil += '<li class="ec120-msg ec120-moi"><p class="ec120-muted">Vous, le %s — %s</p>%s</li>' % (
                e(_date_lisible(desk, m['cree_le'])), e(ETATS_MESSAGE.get(m['etat'], m['etat'])), contenu)
        else:
            fil += '<li class="ec120-msg ec120-cabinet"><p class="ec120-muted">Le cabinet, le %s</p><p>%s</p></li>' % (e(_date_lisible(desk, m['envoye_le'])), e(m['texte']))
    ecrire = _formulaire(ctx, '/a/%s/message' % acces['id'],
                         '<label for="ec120-msg">Votre message au cabinet</label><textarea id="ec120-msg" name="texte" maxlength="4000" required></textarea>',
                         'Envoyer', 'ec120-btn ec120-principal')
    vocal = _formulaire(ctx, '/a/%s/vocal' % acces['id'],
                        '<div class="ec120-vocal" data-ec120-vocal><button type="button" class="ec120-btn ec120-secondaire" data-ec120-enregistrer>Enregistrer un message vocal</button>'
                        '<span class="ec120-muted" data-ec120-etat role="status"></span></div>'
                        '<label for="ec120-audio">Ou choisissez un enregistrement (WAV)</label><input id="ec120-audio" type="file" name="audio" accept=".wav,audio/wav" required>',
                        'Envoyer le message vocal', 'ec120-btn ec120-secondaire', multipart=True)
    return ('<div class="ec120-grille"><section class="ec120-carte ec120-large" aria-labelledby="ec120-ech-t"><h2 id="ec120-ech-t">Échanges avec le cabinet</h2>'
            '<ol class="ec120-fil">%s</ol></section><section class="ec120-carte" aria-label="Écrire">%s</section>'
            '<section class="ec120-carte" aria-label="Message vocal"><p class="ec120-muted">La voix est transcrite sur le serveur du cabinet, sans service extérieur ; '
            'la transcription est automatique et le cabinet écoute l’enregistrement si besoin.</p>%s</section></div>') % (
        fil or '<li class="ec120-muted">Aucun échange pour l’instant.</li>', ecrire, vocal)


def _honoraires(desk, ctx, acces):
    """Convention, factures, avances et règlements lus dans l'outil de référence. Une avance (provision versée, non affectée) n'est JAMAIS
    affichée comme le règlement d'une facture ; aucun total n'est calculé ici."""
    h = factures(desk, acces)
    pubs = [p for p in publications_visibles(desk, acces) if p['nature'] == 'convention']
    conv = ''.join(_carte_publication(desk, ctx, acces, p) for p in pubs) or '<li class="ec120-muted">Aucune convention publiée.</li>'
    source = e(h['libelle'] or 'l’outil de facturation du cabinet')
    lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
        e(f['numero']), e(f.get('genre') or 'Facture'), e(_date_lisible(desk, f['date'])), e(_date_lisible(desk, f['echeance'])), _montant(f['montant'], f['devise']),
        _montant(f['reste'], f['devise'])) for f in h['factures'])
    tableau = ('<div class="ec120-tableau"><table data-ec120="factures"><caption>Factures (selon %s)</caption><thead><tr><th scope="col">Numéro</th><th scope="col">Nature</th>'
               '<th scope="col">Date</th><th scope="col">Échéance</th><th scope="col">Montant</th><th scope="col">Reste dû</th></tr></thead><tbody>%s</tbody></table></div>') % (
        source, lignes) if lignes else '<p class="ec120-muted">Aucune facture pour ce dossier.</p>'
    av = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (e(x['numero'] or '—'), e(_date_lisible(desk, x['date'])), _montant(x['montant'], x['devise']))
                 for x in h.get('avances') or [])
    avances = ('<div class="ec120-tableau"><table data-ec120="avances"><caption>Avances versées (provisions non affectées à une facture)</caption><thead><tr>'
               '<th scope="col">Référence</th><th scope="col">Date</th><th scope="col">Montant</th></tr></thead><tbody>%s</tbody></table></div>'
               '<p class="ec120-muted">Une avance n’est pas le règlement d’une facture : le cabinet l’affecte, puis la facture l’indique.</p>') % av if av else         '<p class="ec120-muted">Aucune avance enregistrée.</p>'
    rg = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td></tr>' % (e(x['numero'] or '—'), e(_date_lisible(desk, x['date'])), e(x['factures']),
                                                                                      _montant(x['montant'], x['devise'])) for x in h.get('reglements') or [])
    reglements = ('<div class="ec120-tableau"><table data-ec120="reglements"><caption>Règlements de factures</caption><thead><tr><th scope="col">Référence</th>'
                  '<th scope="col">Date</th><th scope="col">Facture(s)</th><th scope="col">Montant</th></tr></thead><tbody>%s</tbody></table></div>') % rg if rg else ''
    paiement = '' if reglages(desk)['paiement'] else '<p class="ec120-muted">Le paiement en ligne n’est pas proposé par le cabinet.</p>'
    return ('<div class="ec120-grille"><section class="ec120-carte"><h2>Convention d’honoraires</h2><ul class="ec120-liste">%s</ul></section>'
            '<section class="ec120-carte ec120-large"><h2>Factures</h2>%s%s%s%s<p class="ec120-muted">Montants lus dans l’outil de facturation du cabinet, sans calcul dans cet espace.</p></section>'
            '<section class="ec120-carte ec120-large"><h2>Avances</h2>%s</section></div>') % (
        conv, ('<p class="ec120-info" role="status">%s</p>' % e(h['avertissement'])) if h['avertissement'] else '', tableau, reglements, paiement, avances)


def _rendezvous(desk, ctx, acces):
    crs = creneaux(desk, acces)
    maintenant_ = maintenant()
    confirmes = [c for c in crs if c['etat'] == 'confirme' and c['fin'] >= maintenant_]
    ouverts = [c for c in crs if c['etat'] == 'ouvert' and c['debut'] > maintenant_]
    demandes = [c for c in crs if c['etat'] == 'demande']
    modes = {'cabinet': 'Au cabinet', 'visio': 'En visioconférence', 'telephone': 'Par téléphone'}

    def quand(c):
        return '%s → %s' % (_date_lisible(desk, c['debut']), _date_lisible(desk, c['fin'])[-7:])
    prochains = ''.join('<li><strong>%s</strong> — %s%s</li>' % (e(quand(c)), e(modes.get(c['mode'], '')), (
        ' — <a href="%s" rel="noopener noreferrer" target="_blank">Rejoindre la visioconférence</a>' % e(c['lieu'], quote=True)) if c['mode'] == 'visio' and c['lieu'] and not ctx.get('apercu')
        else ((' — ' + e(c['lieu'])) if c['lieu'] else '')) for c in confirmes) or '<li class="ec120-muted">Aucun rendez-vous prévu.</li>'
    choix = ''.join('<li>%s — %s %s</li>' % (e(quand(c)), e(modes.get(c['mode'], '')), _formulaire(ctx, '/a/%s/creneau/%s' % (acces['id'], c['id']), '', 'Demander ce créneau',
                                                                                             'ec120-btn ec120-secondaire')) for c in ouverts)
    attente = ''.join('<li>%s — demandé, en attente de confirmation du cabinet</li>' % e(quand(c)) for c in demandes)
    comptes_rendus = ''.join(_carte_publication(desk, ctx, acces, p) for p in publications_visibles(desk, acces) if p['nature'] == 'compte_rendu')
    return ('<div class="ec120-grille"><section class="ec120-carte"><h2>Prochains rendez-vous</h2><ul class="ec120-liste">%s</ul></section>'
            '<section class="ec120-carte"><h2>Demander un créneau</h2><ul class="ec120-liste">%s%s</ul></section>'
            '<section class="ec120-carte"><h2>Comptes rendus</h2><ul class="ec120-liste">%s</ul></section></div>') % (
        prochains, choix or ('' if attente else '<li class="ec120-muted">Le cabinet n’a pas ouvert de créneau.</li>'), attente,
        comptes_rendus or '<li class="ec120-muted">Aucun compte rendu publié.</li>')


# ================================================================================================ pages du client (HTTP)
CSS = Path(__file__).parent / 'static' / 'v56120-espace-client.css'
JS = Path(__file__).parent / 'static' / 'v56120-espace-client.js'
STATIQUE = Path(__file__).parent / 'static'
CSP = ("default-src 'none'; style-src 'self'; script-src 'self'; img-src 'self' data:; media-src 'self' blob:; connect-src 'self'; form-action 'self'; "
       "frame-ancestors 'none'; base-uri 'none'")


def _page(prefix, titre, corps, personne_=None, csrf=''):
    p = e(prefix, quote=True)
    try:
        from .i18n5631 import current
        lang = current() if current() in ('fr', 'en', 'de', 'es', 'fi') else 'fr'
    except Exception:   # noqa: BLE001
        lang = 'fr'
    entete = ''
    if personne_:
        choix = ''.join('<button class="ec120-btn ec120-lien" type="submit" name="langue" value="%s" lang="%s"%s>%s</button>' % (
            k, k, ' aria-current="true"' if (personne_.get('langue') or 'fr') == k else '', v) for k, v in LANGUES.items())
        entete = ('<div class="ec120-moi"><span>%s</span><form method="post" action="%s%s/langue" class="ec120-langue" aria-label="Langue de votre espace">'
                  '<input type="hidden" name="jeton" value="%s">%s</form><form method="post" action="%s%s/deconnexion"><input type="hidden" name="jeton" value="%s">'
                  '<button class="ec120-btn ec120-lien" type="submit">Se déconnecter</button></form></div>') % (
            e(personne_.get('nom') or personne_.get('courriel') or ''), p, RACINE, e(csrf, quote=True), choix, p, RACINE, e(csrf, quote=True))
    else:
        entete = '<div class="ec120-moi">%s</div>' % ' · '.join('<a href="%s%s/connexion?lang=%s" lang="%s" hreflang="%s">%s</a>' % (p, RACINE, k, k, k, v) for k, v in LANGUES.items())
    return ('<!doctype html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="color-scheme" content="light dark"><meta name="robots" content="noindex"><title>%s · Espace client</title>'
            '<link rel="stylesheet" href="%s%s/static/v56120-espace-client.css"><script src="%s%s/static/v56120-espace-client.js" defer></script>' + _icone120(p + RACINE).replace('%', '%%') + '</head>'
            '<body class="ec120"><header class="ec120-entete"><a class="ec120-marque" href="%s%s">Espace client</a>%s</header>'
            '<main class="ec120-corps" id="contenu">%s</main><footer class="ec120-pied">Espace sécurisé du cabinet · double authentification · '
            'vos documents restent sur le serveur du cabinet</footer></body></html>') % (
        lang, e(titre), p, RACINE, p, RACINE, p, RACINE, entete, corps)


def _html(corps, status='200 OK', headers=()):
    return {'status': status, 'kind': 'text/html; charset=utf-8', 'body': corps, 'csp': CSP,
            'headers': [('Cache-Control', 'no-store'), ('X-Robots-Tag', 'noindex')] + list(headers)}


def _redirect(location, headers=()):
    return {'status': '303 See Other', 'kind': 'text/html; charset=utf-8', 'body': '', 'csp': CSP,
            'headers': [('Location', location), ('Cache-Control', 'no-store')] + list(headers)}


def _notice(code=None, texte_='', genre='erreur'):
    msg = texte_ or MESSAGES.get(code or '', '')
    if not msg:
        return ''
    return '<p class="ec120-message ec120-%s" role="%s">%s</p>' % (genre, 'alert' if genre == 'erreur' else 'status', e(msg))


def _neutre(prefix, personne_=None, csrf=''):
    return _html(_page(prefix, 'Page introuvable', _neutre_html(), personne_, csrf), '404 Not Found')


def _cookie(prefix, nom, valeur, secure, age=None, chemin=RACINE):
    if valeur is None:
        return 'Set-Cookie', '%s=; Path=%s%s; Max-Age=0; HttpOnly; SameSite=Strict%s' % (nom, prefix or '', chemin, '; Secure' if secure else '')
    return 'Set-Cookie', '%s=%s; Path=%s%s;%s HttpOnly; SameSite=Strict%s' % (nom, valeur, prefix or '', chemin, (' Max-Age=%d;' % age) if age else '',
                                                                          '; Secure' if secure else '')


def _form(env, limite=20000):
    from .connexion5648 import _form_data
    return _form_data(env, limite)


def _multipart(env, limite=MAX_CORPS):
    """Formulaire ``multipart/form-data`` borné : ``({champ: texte}, {champ: (nom, octets)})``."""
    try:
        longueur = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        raise Stop('requete_trop_longue') from None
    if not 0 < longueur <= limite:
        raise Stop('fichier_trop_volumineux' if longueur > limite else 'fichier_requis')
    ctype = str(env.get('CONTENT_TYPE') or '')
    if not ctype.startswith('multipart/form-data') or 'boundary=' not in ctype:
        raise Stop('fichier_invalide')
    brut = env['wsgi.input'].read(longueur)
    msg = BytesParser(policy=_policy.HTTP).parsebytes(b'Content-Type: ' + ctype.encode('latin-1') + b'\r\n\r\n' + brut)
    champs, fichiers = {}, {}
    if not msg.is_multipart():
        raise Stop('fichier_invalide')
    for partie in list(msg.iter_parts())[:12]:
        nom = partie.get_param('name', header='content-disposition')
        if not nom:
            continue
        donnees = partie.get_payload(decode=True) or b''
        fichier = partie.get_filename()
        if fichier is not None:
            if donnees:
                fichiers[str(nom)] = (str(fichier), donnees)
        else:
            champs[str(nom)] = donnees.decode('utf-8', 'replace')[:20000]
    return champs, fichiers


def _client_ip(env):
    from .connexion5648 import _client
    return _client(env)


def _meme_origine(env, auth):
    origin = str(env.get('HTTP_ORIGIN') or '').rstrip('/')
    return bool(origin) and origin == str(auth.get('origin') or '').rstrip('/')


def handle(env, auth, cfg, prefix, path, desk):
    """Routes de l'espace client (préfixe retiré) ; None si le chemin n'en est pas une. Servies AVANT l'authentification du cabinet :
    seul le cookie du client compte ici, et il ne vaut rien ailleurs."""
    if not (path == RACINE or path.startswith(RACINE + '/')):
        return None
    methode = env.get('REQUEST_METHOD', 'GET')
    sous = path[len(RACINE):] or '/'
    if sous in ICONES and methode in ('GET', 'HEAD'):   # icône de l'application, servie ici : /static du cabinet exige sa session (401 pour le client)
        corps = (STATIQUE / ICONES[sous]).read_bytes()
        return {'status': '200 OK', 'kind': 'image/png', 'body': corps if methode == 'GET' else b'', 'csp': "default-src 'none'",
                'headers': [('Cache-Control', 'public, max-age=86400')]}
    if sous in ('/static/v56120-espace-client.css', '/static/v56120-espace-client.js') and methode in ('GET', 'HEAD'):
        f = CSS if sous.endswith('.css') else JS
        return {'status': '200 OK', 'kind': ('text/css' if sous.endswith('.css') else 'text/javascript') + '; charset=utf-8',
                'body': f.read_text(encoding='utf-8') if methode == 'GET' else '', 'csp': "default-src 'none'", 'headers': [('Cache-Control', 'public, max-age=3600')]}
    ensure_schema(desk)
    if not reglages(desk)['actif']:
        return _neutre(prefix)
    secure = str(auth.get('origin') or '').startswith('https://')
    if methode == 'POST' and not _meme_origine(env, auth):
        return _html(_page(prefix, 'Espace client', _notice('origine_refusee')), '403 Forbidden')
    db = None
    try:
        db = comptes(cfg['state_dir'])
        out = _routes(env, auth, cfg, prefix, sous, methode, desk, db, secure)
        lang = (parse_qs(env.get('QUERY_STRING') or '').get('lang') or [''])[0]
        if lang in LANGUES and isinstance(out, dict):
            from .i18n5631 import cookie_header
            nom, valeur = cookie_header(lang, (prefix or '') + RACINE)
            out['headers'] = list(out.get('headers') or []) + [(nom, valeur if secure else valeur.replace('; Secure', ''))]
        return out
    except sqlite3.OperationalError as ex:
        from .connexion5648 import busy
        if not busy(ex):
            raise
        return _html(_page(prefix, 'Espace client', _notice('serveur_charge')), '503 Service Unavailable', [('Retry-After', '5')])
    finally:
        if db is not None:
            db.close()


E_ACTEUR = 'client'


def _langue(code):
    try:
        from .i18n5631 import set_lang
        set_lang(code if code in LANGUES else 'fr')
    except Exception:   # noqa: BLE001 — français par défaut
        pass


def _routes(env, auth, cfg, prefix, sous, methode, desk, db, secure):
    from .connexion5648 import cookie_value
    query = parse_qs(env.get('QUERY_STRING') or '')
    if (query.get('lang') or [''])[0] in LANGUES:               # page de connexion : choix de la langue pour cette visite
        _langue(query['lang'][0])
    if sous == '/connexion':
        return _connexion(env, prefix, desk, db, secure)
    if sous == '/activer':
        return _activer(env, prefix, desk, db, secure, query)
    if sous == '/activation':
        return _activation(env, prefix, desk, db, secure)
    if sous == '/code':
        return _code(env, prefix, desk, db, secure, cfg)
    jeton = cookie_value(env, COOKIE)
    moi = session_personne(desk, db, jeton)
    if moi:
        _langue(moi.get('langue'))                                # langue choisie par le client : libellés seulement, rien n'en est déduit
    if sous == '/langue' and methode == 'POST':
        form = _form(env)
        if moi and hmac.compare_digest(str(form.get('jeton') or ''), moi['csrf']) and form.get('langue') in LANGUES:
            desk.db.execute('UPDATE ec_personnes56120 SET langue=?, maj_le=? WHERE id=?', (form['langue'], maintenant(), moi['id']))
            _journal(desk, '', '', moi['id'], E_ACTEUR, 'langue', form['langue'], {})
        return _redirect(prefix + RACINE + '/')
    if sous == '/deconnexion':
        if methode == 'POST' and moi and hmac.compare_digest(str(_form(env).get('jeton') or ''), moi['csrf']):
            db.execute('DELETE FROM sessions WHERE token_hash=?', (moi['session'],))
            db.commit()
        return _redirect(prefix + RACINE + '/connexion?sortie=1', [_cookie(prefix, COOKIE, None, secure)])
    if not moi:
        return _redirect(prefix + RACINE + '/connexion', [_cookie(prefix, COOKIE, None, secure)] if jeton else [])
    ctx = {'prefix': prefix, 'apercu': False, 'csrf': moi['csrf'], 'personne': moi}
    tous = acces_de_la_personne(desk, moi['id'])
    if sous == '/':
        if len(tous) == 1:
            return _redirect(prefix + RACINE + '/a/%s/accueil' % tous[0]['id'])
        liste = ''.join('<li>%s</li>' % _lien(ctx, '/a/%s/accueil' % x['id'], _titre_dossier(x['dossier'])) for x in tous) or '<li class="ec120-muted">Aucun dossier ouvert pour vous.</li>'
        return _html(_page(prefix, 'Mes dossiers', '<section class="ec120-carte"><h1>Mes dossiers</h1><ul class="ec120-liste">%s</ul></section>' % liste, moi, moi['csrf']))
    parts = [x for x in sous.split('/') if x]
    if len(parts) < 3 or parts[0] != 'a':
        return _neutre(prefix, moi, moi['csrf'])
    acid, action = parts[1], parts[2:]
    try:
        if methode == 'POST':
            return _action(env, prefix, desk, moi, ctx, acid, action)
        return _lecture(env, prefix, desk, db, moi, ctx, acid, action, tous, query)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('introuvable', 'route_inconnue', 'acteur_requis', 'controle_acces_indisponible', 'version_modifiee_depuis_l_approbation'):
            return _neutre(prefix, moi, moi['csrf'])           # un fichier changé depuis la publication n'est jamais servi à sa place
        raise


def _lecture(env, prefix, desk, db, moi, ctx, acid, action, tous, query):
    if action[0] in RUBRIQUES and len(action) == 1:
        acces = acces_client(desk, moi['id'], acid, action[0])
        if action[0] == 'accueil':
            acces['_precedente'] = _visite(desk, acces)
        info = {'ok': 'C’est enregistré : merci.', 'depose': 'Fichier reçu : le cabinet le vérifie avant de le classer dans votre dossier.',
                'envoye': 'Message envoyé au cabinet.', 'accord': 'Votre accord est enregistré sur cette version exacte (ce n’est pas une signature).'}.get(
            (query.get('fait') or [''])[0], '')
        info = info or {'questionnaire': 'Vos réponses au questionnaire d’accueil sont envoyées au cabinet : merci.'}.get((query.get('fait') or [''])[0], '')
        erreur = MESSAGES.get((query.get('erreur') or [''])[0], '') if (query.get('erreur') or [''])[0] in MESSAGES else ''
        accuse = _ec121.accuse_notice_html(desk, ctx, acces, (query.get('accuse') or [''])[0]) if action[0] == 'documents' and query.get('accuse') else ''
        corps = _nav(ctx, acces, action[0], tous) + (_notice(texte_=info, genre='ok') if info else '') + (_notice(texte_=erreur) if erreur else '') + accuse + rendre_rubrique(desk, ctx, acces, action[0])
        return _html(_page(prefix, RUBRIQUES[action[0]], corps, moi, moi['csrf']))
    if action == ['questionnaire']:                             # 5.6.121 (lot EC2) : questionnaire d'accueil
        acces = acces_client(desk, moi['id'], acid, None)
        erreur = MESSAGES.get((query.get('erreur') or [''])[0], '') if (query.get('erreur') or [''])[0] in MESSAGES else ''
        corps = _nav(ctx, acces, '', tous) + (_notice(texte_=erreur) if erreur else '') + _ec121.questionnaire_html(desk, ctx, acces)
        return _html(_page(prefix, 'Questionnaire d’accueil', corps, moi, moi['csrf']))
    if action[0] == 'accuse' and len(action) == 2:              # 5.6.121 (lot EC2) : accusé de réception (texte)
        acces = acces_client(desk, moi['id'], acid, 'documents')
        acc = _ec121.accuse_client(desk, acces, action[1])
        _journal(desk, acces['matter_id'], acces['id'], acces['personne_id'], 'client', 'accuse_telecharge', acc['id'], {})
        return _fichier(_ec121.texte_accuse(desk, acc).encode('utf-8'), 'accuse-%s.txt' % acc['numero'], 'telecharger')
    if action[0] == 'doc' and len(action) >= 2:
        acces = acces_client(desk, moi['id'], acid, 'documents')
        pub = publication_client(desk, acces, action[1])
        if len(action) == 2:
            _journal(desk, acces['matter_id'], acces['id'], acces['personne_id'], 'client', 'consultation', pub['id'], {'sha256': pub['sha256']})
            info = {'accord': 'Votre accord est enregistré sur cette version exacte (ce n’est pas une signature).', 'ok': 'Commentaire transmis au cabinet.'}.get(
                (query.get('fait') or [''])[0], '')
            erreur = MESSAGES.get((query.get('erreur') or [''])[0], '') if (query.get('erreur') or [''])[0] in MESSAGES else ''
            corps = _nav(ctx, acces, 'documents', tous) + (_notice(texte_=info, genre='ok') if info else '') + (_notice(texte_=erreur) if erreur else '') + rendre_document(desk, ctx, acces, pub)
            return _html(_page(prefix, pub['titre'], corps, moi, moi['csrf']))
        if len(action) == 3 and action[2] == 'fichier':
            mode = 'telecharger' if (query.get('mode') or [''])[0] == 'telecharger' else 'lire'
            raw, nom = lire_publication(desk, moi, acid, pub['id'], mode)
            return _fichier(raw, nom, mode)
    if action[0] == 'vocal' and len(action) == 2:
        acces = acces_client(desk, moi['id'], acid, 'echanges')
        m = desk.db.execute("SELECT * FROM ec_messages56120 WHERE id=? AND acces_id=? AND personne_id=? AND genre='vocal'", (action[1], acces['id'], moi['id'])).fetchone()
        if not m:
            raise Stop('introuvable')
        return {'status': '200 OK', 'kind': 'audio/wav', 'body': octets_vocal(desk, dict(m)), 'csp': "default-src 'none'",
                'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'inline; filename="message.wav"')]}
    raise Stop('introuvable')


TYPES_LECTURE = {'.pdf': 'application/pdf', '.png': 'image/png', '.jpg': 'image/jpeg', '.jpeg': 'image/jpeg', '.txt': 'text/plain; charset=utf-8'}


def _fichier(raw, nom, mode):
    ext = os.path.splitext(nom)[1].lower()
    inline = mode == 'lire' and ext in TYPES_LECTURE
    kind = TYPES_LECTURE[ext] if inline else 'application/octet-stream'
    nom_ascii = re.sub(r'[^A-Za-z0-9._ -]', '_', nom)[:120] or 'document'
    dispo = '%s; filename="%s"; filename*=UTF-8\'\'%s' % ('inline' if inline else 'attachment', nom_ascii, quote(nom))
    return {'status': '200 OK', 'kind': kind, 'body': raw, 'csp': "default-src 'none'; sandbox; frame-ancestors 'none'",
            'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', dispo)]}


def _action(env, prefix, desk, moi, ctx, acid, action):
    """Actions du client : jeton du formulaire lié à la session, même origine (contrôlée avant), droit relu sur l'objet précis."""
    base = prefix + RACINE + '/a/%s/' % acid
    multipart = str(env.get('CONTENT_TYPE') or '').startswith('multipart/form-data')
    try:
        champs, fichiers = _multipart(env) if multipart else (_form(env, 160000 if action == ['questionnaire'] else 40000), {})   # 5.6.121 (lot EC2) : six réponses
    except Stop as ex:
        cible = 'echanges' if action[0] == 'vocal' else ('questionnaire' if action == ['questionnaire'] else 'documents')
        return _redirect(base + cible + '?erreur=' + str(ex).split(':')[0])
    if not hmac.compare_digest(str(champs.get('jeton') or ''), moi['csrf']):
        return _html(_page(prefix, 'Espace client', _notice('origine_refusee'), moi, moi['csrf']), '403 Forbidden')
    retour = 'documents'
    try:
        if action == ['deposer']:
            nom, raw = fichiers.get('fichier') or ('', b'')
            if not raw:
                raise Stop('fichier_requis')
            qid = deposer(desk, moi, acid, champs.get('ref') or '', nom, raw)
            acc = _ec121.accuse_de(desk, qid)                    # 5.6.121 (lot EC2) : l'accusé s'affiche aussitôt
            return _redirect(base + ('documents?fait=depose&accuse=%s#accuse' % acc['id'] if acc else 'documents?fait=depose#pieces'))
        if action == ['questionnaire']:                         # 5.6.121 (lot EC2) : questionnaire d'accueil
            retour = 'questionnaire'
            _ec121.repondre_questionnaire(desk, moi, acid, champs)
            return _redirect(base + 'accueil?fait=questionnaire')
        if action == ['message']:
            retour = 'echanges'
            ecrire_message(desk, moi, acid, champs.get('texte'))
            return _redirect(base + 'echanges?fait=envoye')
        if action == ['vocal']:
            retour = 'echanges'
            _, raw = fichiers.get('audio') or ('', b'')
            deposer_vocal(desk, moi, acid, raw)
            _lancer_transcription(desk.c)
            return _redirect(base + 'echanges?fait=envoye')
        if action == ['informations', 'confirmer']:
            confirmer_informations(desk, moi, acid, champs.get('empreinte'))
            return _redirect(base + 'documents?fait=ok#informations')
        if action == ['informations', 'corriger']:
            corriger_informations(desk, moi, acid, champs.get('texte'))
            return _redirect(base + 'documents?fait=ok#informations')
        if len(action) == 3 and action[0] == 'doc' and action[2] == 'accord':
            retour = 'doc/' + action[1]
            donner_accord(desk, moi, acid, action[1], champs.get('sha256'))
            return _redirect(base + 'doc/%s?fait=accord' % action[1])
        if len(action) == 3 and action[0] == 'doc' and action[2] == 'commentaire':
            retour = 'doc/' + action[1]
            commenter(desk, moi, acid, action[1], champs.get('passage'), champs.get('texte'))
            return _redirect(base + 'doc/%s?fait=ok' % action[1])
        if len(action) == 2 and action[0] == 'creneau':
            retour = 'rendezvous'
            demander_creneau(desk, moi, acid, action[1])
            return _redirect(base + 'rendezvous?fait=ok')
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('introuvable', 'route_inconnue', 'acteur_requis', 'controle_acces_indisponible'):
            raise
        return _redirect(base + retour + '?erreur=' + code)
    raise Stop('introuvable')


def _lancer_transcription(cfg):
    """Transcription locale en arrière-plan (le client n'attend pas) ; sans moteur local : « le cabinet écoutera l'enregistrement »."""
    def tache():
        try:
            from .desk import Desk
            d = Desk(cfg)
            try:
                transcrire_en_attente(d)
            finally:
                d.db.close()
        except Exception:   # noqa: BLE001 — la tâche périodique reprendra
            pass
    threading.Thread(target=tache, daemon=True, name='ec120-transcription').start()


# ------------------------------------------------------------------------------------------------ connexion, activation, code
def _connexion(env, prefix, desk, db, secure):
    erreur, ident = '', ''
    query = parse_qs(env.get('QUERY_STRING') or '')
    if env.get('REQUEST_METHOD') == 'POST':
        from . import totp5688
        form = _form(env)
        ident = str(form.get('ident') or '')[:200]
        try:
            p = verifier_mot_de_passe(desk, db, ident, str(form.get('password') or ''), _client_ip(env))
        except Stop as ex:
            erreur = str(ex)
        else:
            genre = 'code' if totp5688.active(db, proprietaire(p['id'])) else 'activation'
            etape = ouvrir_etape(db, p['id'], genre)
            return _redirect(prefix + RACINE + ('/code' if genre == 'code' else '/activation'), [_cookie(prefix, COOKIE_ETAPE, etape, secure, 600)])
    status = '429 Too Many Requests' if erreur == 'trop_de_tentatives' else ('401 Unauthorized' if erreur else '200 OK')
    info = _notice(texte_='Vous êtes déconnecté(e).', genre='ok') if query.get('sortie') else ''
    corps = ('<section class="ec120-carte ec120-etroit"><h1>Connexion à votre espace client</h1>%s%s'
             '<form method="post" action="%s%s/connexion" class="ec120-form" autocomplete="on">'
             '<label for="ec120-ident">Adresse électronique</label><input id="ec120-ident" name="ident" type="email" value="%s" autocomplete="username" required autofocus maxlength="200">'
             '<label for="ec120-pass">Mot de passe</label><input id="ec120-pass" name="password" type="password" autocomplete="current-password" required>'
             '<button class="ec120-btn ec120-principal" type="submit">Continuer</button></form>'
             '<p class="ec120-muted">Un code de votre application d’authentification vous sera demandé ensuite. Mot de passe oublié ou téléphone perdu : '
             'demandez au cabinet une nouvelle invitation.</p></section>') % (_notice(erreur), info, e(prefix, quote=True), RACINE, e(ident, quote=True))
    return _html(_page(prefix, 'Connexion', corps), status)


def _activer(env, prefix, desk, db, secure, query):
    """Lien d'invitation (usage unique, 48 heures) : choix du mot de passe ; la session ne s'ouvrira qu'après la double authentification."""
    jeton = str((query.get('j') or [''])[0])[:200]
    if env.get('REQUEST_METHOD') == 'POST':
        jeton = str(_form(env).get('j') or '')[:200] if not jeton else jeton
    inv = db.execute("SELECT * FROM invitations WHERE token_hash=? AND utilise='' AND expire>?", (_th(jeton), _maintenant_dt().isoformat())).fetchone() if jeton else None
    p = desk.db.execute("SELECT * FROM ec_personnes56120 WHERE id=? AND etat<>'fermee' AND cabinet=?", (inv['personne_id'], cabinet(desk))).fetchone() if inv else None
    acces_ok = p and desk.db.execute("SELECT 1 FROM ec_acces56120 WHERE personne_id=? AND etat='actif'", (p['id'],)).fetchone()
    if not inv or not p or not acces_ok:
        return _html(_page(prefix, 'Activation', '<section class="ec120-carte ec120-etroit"><h1>Activation</h1>%s</section>' % _notice('lien_expire')), '404 Not Found')
    erreur = ''
    if env.get('REQUEST_METHOD') == 'POST':
        form = _form(env)
        if _limite(db, 'ip:' + _client_ip(env), 'ip'):
            erreur = 'trop_de_tentatives'
        else:
            try:
                # 5.6.121 (audit 5.6.120, B120-07) : réserver le lien (usage unique, expiration relue) et changer le mot de passe dans la
                # MÊME transaction : une activation perdante ne change jamais le mot de passe avant de voir le refus.
                if db.in_transaction:
                    db.commit()
                db.execute('BEGIN IMMEDIATE')
                n = db.execute("UPDATE invitations SET utilise=? WHERE token_hash=? AND utilise='' AND expire>?",
                               (maintenant(), inv['token_hash'], _maintenant_dt().isoformat())).rowcount
                if n != 1:
                    db.rollback()
                    return _html(_page(prefix, 'Activation', _notice('lien_expire')), '404 Not Found')
                definir_mot_de_passe(db, p['id'], p['courriel'], form.get('password'), form.get('again'), commit=False)
                db.commit()
            except Stop as ex:
                db.rollback()
                erreur = str(ex)
            except BaseException:
                db.rollback()
                raise
            else:
                desk.db.execute("UPDATE ec_invitations56120 SET etat='utilisee', version=version+1 WHERE id=? AND etat='envoyee'", (inv['invitation_id'],))
                _journal(desk, '', '', p['id'], 'client', 'mot_de_passe_choisi', inv['invitation_id'], {})
                etape = ouvrir_etape(db, p['id'], 'activation')
                return _redirect(prefix + RACINE + '/activation', [_cookie(prefix, COOKIE_ETAPE, etape, secure, 600)])
    corps = ('<section class="ec120-carte ec120-etroit"><h1>Activer votre espace client</h1><p>Bonjour %s. Choisissez votre mot de passe (12 caractères au moins).</p>%s'
             '<form method="post" action="%s%s/activer?j=%s" class="ec120-form" autocomplete="off">'
             '<p class="ec120-muted">Identifiant : %s</p>'
             '<label for="ec120-p1">Mot de passe</label><input id="ec120-p1" name="password" type="password" minlength="12" autocomplete="new-password" required>'
             '<label for="ec120-p2">Confirmez le mot de passe</label><input id="ec120-p2" name="again" type="password" minlength="12" autocomplete="new-password" required>'
             '<button class="ec120-btn ec120-principal" type="submit">Continuer</button></form>'
             '<p class="ec120-muted">Étape suivante : associer une application d’authentification (code à six chiffres).</p></section>') % (
        e(p['nom'] or ''), _notice(erreur), e(prefix, quote=True), RACINE, e(quote(jeton), quote=True), e(p['courriel']))
    return _html(_page(prefix, 'Activation', corps), '401 Unauthorized' if erreur else '200 OK')


def _activation(env, prefix, desk, db, secure):
    """Double authentification OBLIGATOIRE : QR code (dans la page, jamais servi par une adresse), premier code confirmé, codes de secours
    montrés une fois ; la session s'ouvre alors."""
    from . import totp5688
    from .connexion5648 import cookie_value
    jeton = cookie_value(env, COOKIE_ETAPE)
    et = lire_etape(db, jeton)
    p = desk.db.execute("SELECT * FROM ec_personnes56120 WHERE id=? AND etat<>'fermee' AND cabinet=?", (et['personne_id'], cabinet(desk))).fetchone() if et else None
    if not et or et['genre'] != 'activation' or not p:
        return _redirect(prefix + RACINE + '/connexion', [_cookie(prefix, COOKIE_ETAPE, None, secure)])
    owner = proprietaire(p['id'])
    if totp5688.active(db, owner):
        fermer_etape(db, jeton)
        return _redirect(prefix + RACINE + '/connexion', [_cookie(prefix, COOKIE_ETAPE, None, secure)])
    erreur = ''
    if env.get('REQUEST_METHOD') == 'POST':
        form = _form(env)
        if not hmac.compare_digest(str(form.get('jeton') or ''), et['csrf']):
            erreur = 'origine_refusee'
        else:
            try:
                codes, _ = totp5688.confirm_limited(db, owner, str(form.get('code') or ''), _client_ip(env))
                db.commit()
            except Stop as ex:
                erreur = str(ex)
            else:
                fermer_etape(db, jeton)
                session = ouvrir_session(db, p['id'], _client_ip(env))
                desk.db.execute("UPDATE ec_personnes56120 SET etat='active', active_le=?, version=version+1, maj_le=? WHERE id=?", (maintenant(), maintenant(), p['id']))
                _journal(desk, '', '', p['id'], 'client', 'double_authentification_activee', '', {})
                liste = ''.join('<li><code>%s</code></li>' % e(c) for c in codes)
                corps = ('<section class="ec120-carte ec120-etroit"><h1>Votre espace est prêt</h1>%s<p>Gardez ces codes de secours en lieu sûr : chacun ne sert '
                         'qu’une fois, si votre téléphone est indisponible. Ils ne seront plus affichés.</p><ul class="ec120-codes">%s</ul>'
                         '<p><a class="ec120-btn ec120-principal" href="%s%s">Accéder à mon espace</a></p></section>') % (
                    _notice(texte_='Double authentification activée.', genre='ok'), liste, e(prefix, quote=True), RACINE)
                return _html(_page(prefix, 'Espace prêt', corps), '200 OK', [_cookie(prefix, COOKIE, session, secure), _cookie(prefix, COOKIE_ETAPE, None, secure)])
    inscription = totp5688.begin(db, owner, p['courriel'])
    corps = ('<section class="ec120-carte ec120-etroit"><h1>Double authentification</h1>%s<p>Elle est obligatoire pour protéger votre dossier. Avec une '
             'application d’authentification (par exemple celle de votre téléphone), scannez ce code, puis saisissez le code à six chiffres affiché.</p>'
             '<div class="ec120-qr">%s</div><p class="ec120-muted">Sans appareil photo, saisissez cette clé dans l’application : <code>%s</code></p>'
             '<form method="post" action="%s%s/activation" class="ec120-form" autocomplete="off"><input type="hidden" name="jeton" value="%s">'
             '<label for="ec120-code">Code à six chiffres</label><input id="ec120-code" name="code" inputmode="numeric" maxlength="8" autocomplete="one-time-code" required autofocus>'
             '<button class="ec120-btn ec120-principal" type="submit">Activer</button></form></section>') % (
        _notice(erreur), inscription['svg'], e(inscription['secret']), e(prefix, quote=True), RACINE, e(et['csrf'], quote=True))
    return _html(_page(prefix, 'Double authentification', corps), '401 Unauthorized' if erreur else '200 OK')


def _code(env, prefix, desk, db, secure, cfg):
    """Deuxième étape à chaque connexion : code de l'application (ou de secours) ; code par courriel seulement si le cabinet l'autorise."""
    from . import totp5688
    from .connexion5648 import cookie_value
    jeton = cookie_value(env, COOKIE_ETAPE)
    et = lire_etape(db, jeton)
    p = desk.db.execute("SELECT * FROM ec_personnes56120 WHERE id=? AND etat='active' AND cabinet=?", (et['personne_id'], cabinet(desk))).fetchone() if et else None
    if not et or et['genre'] != 'code' or not p or not totp5688.active(db, proprietaire(p['id'])):
        return _redirect(prefix + RACINE + '/connexion', [_cookie(prefix, COOKIE_ETAPE, None, secure)])
    owner = proprietaire(p['id'])
    erreur, info = '', ''
    courriel_permis = reglages(desk)['code_courriel']
    if env.get('REQUEST_METHOD') == 'POST':
        form = _form(env)
        if not hmac.compare_digest(str(form.get('jeton') or ''), et['csrf']):
            erreur = 'origine_refusee'
        elif form.get('envoyer_code') == '1' and courriel_permis:
            info = _envoyer_code_courriel(desk, db, p) or ''
            if not info:
                erreur = 'envoi_code_impossible'
        else:
            code = str(form.get('code') or '')
            try:
                genre = totp5688.attempt(db, owner, code, _client_ip(env))
                if not genre and courriel_permis:
                    genre = _verifier_code_courriel(db, p['id'], code)
            except Stop as ex:
                erreur = str(ex)
            else:
                if genre:
                    fermer_etape(db, jeton)
                    session = ouvrir_session(db, p['id'], _client_ip(env))
                    _journal(desk, '', '', p['id'], 'client', 'connexion', '', {'moyen': genre})
                    return _redirect(prefix + RACINE + '/', [_cookie(prefix, COOKIE, session, secure), _cookie(prefix, COOKIE_ETAPE, None, secure)])
                erreur = 'code_incorrect'
    secours = ''
    if courriel_permis:
        secours = ('<form method="post" action="%s%s/code" class="ec120-form"><input type="hidden" name="jeton" value="%s"><input type="hidden" name="envoyer_code" value="1">'
                   '<button class="ec120-btn ec120-lien" type="submit">Recevoir un code par courriel (secours)</button></form>') % (
            e(prefix, quote=True), RACINE, e(et['csrf'], quote=True))
    corps = ('<section class="ec120-carte ec120-etroit"><h1>Code de vérification</h1>%s%s<form method="post" action="%s%s/code" class="ec120-form" autocomplete="off">'
             '<input type="hidden" name="jeton" value="%s"><label for="ec120-code">Code à six chiffres de votre application</label>'
             '<input id="ec120-code" name="code" inputmode="numeric" maxlength="24" autocomplete="one-time-code" required autofocus>'
             '<button class="ec120-btn ec120-principal" type="submit">Valider</button></form>%s'
             '<p class="ec120-muted">Téléphone indisponible : saisissez un de vos codes de secours (chacun ne sert qu’une fois).</p></section>') % (
        _notice(erreur), _notice(texte_=info, genre='ok') if info else '', e(prefix, quote=True), RACINE, e(et['csrf'], quote=True), secours)
    status = '429 Too Many Requests' if erreur == 'trop_de_tentatives' else ('401 Unauthorized' if erreur else '200 OK')
    return _html(_page(prefix, 'Code', corps), status)


def _envoyer_code_courriel(desk, db, p):
    from .connexion5648 import send_mail
    if _limite(db, 'courriel:' + p['id'], 'reset'):
        return ''
    _essai(db, 'courriel:' + p['id'])
    code = '%06d' % secrets.randbelow(1_000_000)
    sel = secrets.token_hex(16)
    db.execute('INSERT OR REPLACE INTO codes_courriel(personne_id,sel,empreinte,expire) VALUES(?,?,?,?)',
               (p['id'], sel, _hash_mdp(code, sel), (_maintenant_dt() + timedelta(minutes=CODE_COURRIEL_MINUTES)).isoformat()))
    db.commit()
    try:
        ok = send_mail(desk.c, p['courriel'], 'Code de connexion à votre espace client',
                       'Votre code de connexion (valable %d minutes) : %s\n\nSi vous n’êtes pas à l’origine de cette demande, prévenez le cabinet.\n' % (CODE_COURRIEL_MINUTES, code))
    except Exception:   # noqa: BLE001
        ok = False
    return 'Code envoyé à votre adresse électronique (valable %d minutes).' % CODE_COURRIEL_MINUTES if ok else ''


def _verifier_code_courriel(db, personne_id, code):
    row = db.execute('SELECT * FROM codes_courriel WHERE personne_id=? AND expire>?', (personne_id, _maintenant_dt().isoformat())).fetchone()
    if not row or not re.fullmatch(r'\d{6}', str(code).strip()) or not hmac.compare_digest(_hash_mdp(str(code).strip(), row['sel']), row['empreinte']):
        return ''
    n = db.execute('DELETE FROM codes_courriel WHERE personne_id=? AND empreinte=?', (personne_id, row['empreinte'])).rowcount
    db.commit()
    return 'courriel' if n == 1 else ''


# ================================================================================================ bloc du dossier (onglet Correspondances)
def _cle():
    return uuid.uuid4().hex


def _form_cabinet(route, champs, bouton, cls='ax-btn ghost', confirmer='', extra='', reload_=True, hv7=None):
    """``hv7`` : source du panneau « Vérifier avant remise » (5.6.122), ouvert si l'envoi est retenu ; « @champ » = valeur du champ."""
    caches = ''.join('<input type="hidden" name="%s" value="%s">' % (e(k, quote=True), e(str(v), quote=True)) for k, v in champs.items())
    return ('<form class="m5-form ec120-cform" data-api="%s"%s%s%s>%s<input type="hidden" name="cle" value="%s">%s<button class="%s" type="submit">%s</button></form>') % (
        e(PREFIXE + route, quote=True), ' data-reload' if reload_ else '', (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '',
        (' data-hv7="%s"' % e(json.dumps(hv7), quote=True)) if hv7 else '', caches, _cle(), extra, cls, e(bouton))


def _cases_rubriques(choisies=None):
    choisies = choisies or {'accueil': True, 'echanges': True, 'documents': True, 'rendezvous': True}
    return ''.join('<label class="ec120-case"><input type="checkbox" name="rubriques.%s"%s> %s</label>' % (k, ' checked' if choisies.get(k) else '', e(v))
                   for k, v in RUBRIQUES.items())


def bloc_dossier(desk, prefix, m, acteur_=None):
    """Bloc « Espace client » de la fiche du dossier : personnes invitées et leurs droits, « Inviter le client », publications (versions
    exactes), « Voir comme ce client », apports du client à traiter (déclarés par le client), propositions internes, historique."""
    from .membres5650 import current_author, viewer_role
    try:
        a = _acteur(acteur_ or (current_author() or 'cabinet', viewer_role()))
        ensure_schema(desk)
        reg = reglages(desk)
        if _ec121.est_poste():   # 5.6.121 (lot EC2) : poste Windows ou macOS sans serveur — pas de BitTorrent ; les alternatives sont expliquées
            return '<section class="ec120-section" aria-labelledby="ec120-t"><h2 id="ec120-t">Espace client</h2>%s</section>' % _ec121.poste_html()
        if not reg['actif']:
            return ('<section class="ec120-section" aria-labelledby="ec120-t"><h2 id="ec120-t">Espace client</h2><p class="ax-muted">L’espace client n’est pas activé '
                    '(Paramètres › Espace client, administrateur ; version serveur seulement).</p></section>')
        v = vue_dossier(desk, a, m['id'])
        choix = _P().versions_partageables(desk, a, m['id']) if a.role in VALIDEURS else []
    except Stop as ex:
        return '<p class="d79-warn" role="alert">%s</p>' % e(MESSAGES.get(str(ex).split(':')[0], 'Espace client indisponible.'))
    peut = a.role in VALIDEURS
    options = ''.join('<option value="%s|%s">%s — version %s (%s)</option>' % (e(x['document_id'], quote=True), e(x['version_id'], quote=True), e(x['titre']),
                                                                            e(x['version_id'][:20]), e(x['sha256'][:12])) for x in choix)
    cartes = ''.join(_carte_acces(desk, prefix, a, x, options, peut) for x in v['acces'])
    invit = ''
    if peut:
        contacts = ''.join('<option value="%s">%s%s — %s</option>' % (e(c['courriel'], quote=True), e(c['courriel']), (' — ' + e(c['nom'])) if c['nom'] else '',
                                                                      e(QUALITES[c['qualite']])) for c in v['contacts'])
        invit = ('<details class="ec120-panneau"><summary class="ax-btn">Inviter le client</summary>%s</details>') % (
            _form_cabinet('dossier/%s/inviter' % m['id'], {}, 'Préparer l’invitation', 'ax-btn', extra=(
                '<label>Personne (contacts du client de ce dossier) <select name="courriel" required>%s</select></label>'
                '<label>Nom affiché <input name="nom" maxlength="160"></label><label>Société <input name="societe" maxlength="160"></label>'

                '<fieldset><legend>Rubriques visibles par cette personne</legend>%s</fieldset>'
                '<label>Fin de mission (accès fermé après cette date) <input type="date" name="fin_le"></label>'
                '<label class="ec120-case"><input type="checkbox" name="questionnaire_accueil"%s> Joindre le questionnaire d’accueil (avant le premier rendez-vous)</label>'
                '<p class="ax-muted">Préparer n’envoie rien : le courriel d’invitation s’affiche pour relecture.</p>') % (
                contacts or '<option value="">Aucun contact du client avec une adresse</option>', _cases_rubriques(),
                ' checked' if _ec121.reglages(desk)['questionnaire_defaut'] else '')))   # 5.6.121 (lot EC2)
        invit += _ec121.bloc_dossier_html(desk, m, peut)   # 5.6.121 (lot EC2) : projets d'avancement depuis les missions guidées
        des = ''.join('<li>%s — %s · %s%s%s</li>' % (e(d['nom']), e(d['courriel']), e(QUALITES[d['qualite']]), (' · autorisation : %s' % e(d['autorisation'])) if d['autorisation'] else '',
                                                    _form_cabinet('designation/%s/retirer' % d['id'], {'version': d['version']}, 'Retirer la désignation', 'ax-btn ghost',
                                                                  'Retirer cette désignation ? Son accès éventuel à ce dossier sera révoqué.',
                                                                  extra='<label>Motif <input name="motif" required maxlength="300"></label>') if d['etat'] == 'active'
                                                    else ' <span class="ax-muted">retirée le %s</span>' % e(_date_lisible(desk, d['retire_le'])))
                      for d in designations(desk, m['id']))
        invit += ('<details class="ec120-panneau"><summary class="ax-btn ghost">Désigner un représentant autorisé ou un tiers concerné</summary>%s</details>%s') % (
            _form_cabinet('dossier/%s/designer' % m['id'], {}, 'Désigner', 'ax-btn', extra=(
                '<label>Adresse électronique <input type="email" name="courriel" required maxlength="200"></label><label>Nom <input name="nom" required maxlength="160"></label>'
                '<label>Qualité <select name="qualite"><option value="representant">%s</option><option value="tiers">%s</option></select></label>'
                '<label>Autorisation (mandat, délégation, décision ; obligatoire pour un représentant) <input name="autorisation" maxlength="500"></label>') % (
                e(QUALITES['representant']), e(QUALITES['tiers']))), ('<ul class="ec120-designations">%s</ul>' % des) if des else '')
    journal = ''.join('<li><span class="ax-muted">%s</span> %s — %s %s</li>' % (e(_date_lisible(desk, j['quand'])), e(j['acteur']), e(j['evenement'].replace('_', ' ')),
                                                                              e(j['objet'][:24])) for j in v['journal'][:40])
    return ('<section class="ec120-section" aria-labelledby="ec120-t"><h2 id="ec120-t">Espace client</h2>'
            '<p class="ax-muted">Seul ce que vous publiez est visible ; chaque personne a ses propres droits, par dossier. Ce que dit ou dépose le client reste '
            '« déclaré par le client » tant que vous ne l’avez pas repris.</p>%s<ul class="ec120-cartes">%s</ul>'
            '<details class="d79-fold"><summary>Historique de l’espace client</summary><ul>%s</ul></details></section>') % (
        invit, cartes or '<li class="ax-muted">Aucune personne invitée pour ce dossier.</li>', journal or '<li class="ax-muted">Aucun événement.</li>')


def _carte_acces(desk, prefix, a, x, options, peut):
    etats = {'ouvert': 'Accès ouvert', 'documents_seulement': 'Mission terminée : documents gardés', 'ferme': 'Accès fermé', 'en_attente': 'Invitation en attente d’activation'}
    etat = 'Accès révoqué' if x['etat'] == 'revoque' else etats.get(x['phase'], x['phase'])
    rub = ', '.join(RUBRIQUES[k] for k in RUBRIQUES if x['rubriques'].get(k))
    out = '<li class="ec120-ccarte"><p><strong>%s</strong> — %s%s · %s · %s</p><p class="ax-muted">Rubriques : %s%s%s</p>' % (
        e(x['nom'] or x['courriel']), e(x['courriel']), (' · ' + e(x['societe'])) if x['societe'] else '', e(QUALITES.get(x.get('qualite') or 'client', '')), e(etat), e(rub),
        (' · fin de mission le %s' % e(x['fin_le'])) if x['fin_le'] else '', (' · autorisation : %s' % e(x['autorisation'])) if x.get('autorisation') else '')
    for inv in x['invitations'][:1]:
        if inv['etat'] == 'preparee' and peut:
            out += ('<div class="ec120-relire"><p><strong>Courriel d’invitation à relire</strong> (le lien sera inséré à la place de « {lien} »)</p>%s</div>') % _form_cabinet(
                'invitation/%s/envoyer' % inv['id'], {'version': inv['version']}, 'Envoyer l’invitation', 'ax-btn',
                'Envoyer ce courriel d’invitation ?', extra=('<label>Objet <input name="objet" maxlength="200" value="%s"></label>'
                                                             '<label>Courriel <textarea name="corps" rows="9" maxlength="6000">%s</textarea></label>'
                                                             '<label class="ec120-case"><input type="checkbox" name="canal_lien"> Ne pas envoyer : afficher le lien à transmettre moi-même</label>') % (
                    e(inv['objet'], quote=True), e(inv['corps'])))
        elif inv['etat'] in ('envoyee', 'utilisee'):
            out += '<p class="ax-muted">Invitation %s le %s par %s.</p>' % ('envoyée' if inv['etat'] == 'envoyee' else 'utilisée', e(_date_lisible(desk, inv['envoye_le'])), e(inv['envoye_par']))
    if x['etat'] == 'actif' and peut:
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">Publier une version</summary>%s</details>' % _form_cabinet(
            'acces/%s/publier' % x['id'], {}, 'Publier pour cette personne', 'ax-btn', hv7={'publication': {'acces': x['id'], 'version_choisie': '@version_choisie'}}, extra=(
                '<label>Version approuvée <select name="version_choisie" required>%s</select></label>'
                '<label>Catégorie <select name="categorie">%s</select></label><label>Nature <select name="nature">%s</select></label>'
                '<label>Mot du cabinet (facultatif) <textarea name="mot" maxlength="1000"></textarea></label>'
                '<label class="ec120-case"><input type="checkbox" name="accord_demande"> Demander son accord sur cette version</label>'
                '<label>Échéance (facultative) <input type="date" name="echeance"></label>'
                '<label class="ec120-case"><input type="checkbox" name="telechargeable" checked> Téléchargeable</label>'
                '<label class="ec120-case"><input type="checkbox" name="garder_apres_fin"> Garder après la fin de mission</label>'
                '<fieldset class="ec120-sensible"><legend>Document non publiable par défaut</legend><p class="ax-muted">%s</p>'
                '<label class="ec120-case"><input type="checkbox" name="decision_sensible"> Je décide de publier ce document</label>'
                '<label>Raison <input name="justification" maxlength="500"></label></fieldset>') % (
                options or '<option value="">Aucune version relue et validée</option>',
                ''.join('<option value="%s">%s</option>' % (k, e(lib)) for k, lib in CATEGORIES.items() if k != 'recus'),
                ''.join('<option value="%s">%s</option>' % (k, e(lib)) for k, lib in NATURES.items()), e(AVERTISSEMENT_SENSIBLE)))
        et = x['etat_dossier'] or {}
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">Accueil du client : état du dossier</summary>%s</details>' % _form_cabinet(
            'acces/%s/etat' % x['id'], {'version': et.get('version', 1)}, 'Publier l’état', 'ax-btn', extra=(
                '<label>Où en est le dossier (mots simples) <textarea name="etape" maxlength="1500">%s</textarea></label>'
                '<label>Prochaine étape côté cabinet <textarea name="prochaine" maxlength="1000">%s</textarea></label>') % (e(et.get('etape', '')), e(et.get('prochaine', ''))))
        info = x['informations'] or {}
        champs = '\n'.join('%s : %s' % (c['libelle'], c['valeur']) for c in json.loads(info.get('champs') or '[]'))
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">Informations à faire confirmer</summary>%s</details>' % _form_cabinet(
            'acces/%s/informations' % x['id'], {'version': info.get('version', 1)}, 'Publier les informations', 'ax-btn', extra=(
                '<label>Une ligne par information, « Libellé : valeur » <textarea name="champs" rows="5" maxlength="12000">%s</textarea></label>') % e(champs))
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">Droits et fin de mission</summary>%s</details>' % _form_cabinet(
            'acces/%s/regler' % x['id'], {'version': x['version']}, 'Enregistrer', 'ax-btn', extra=(
                '<fieldset><legend>Rubriques</legend>%s</fieldset><label>Fin de mission <input type="date" name="fin_le" value="%s"></label>'
                '<label>Documents gardés jusqu’au <input type="date" name="documents_jusqu_au" value="%s"></label>') % (
                _cases_rubriques(x['rubriques']), e(x['fin_le'], quote=True), e(x['documents_jusqu_au'], quote=True)))
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">État d’un acte de procédure</summary>%s</details>' % _form_cabinet(
            'acces/%s/procedure' % x['id'], {}, 'Publier l’état', 'ax-btn', extra=(
                '<label>Acte (mots simples) <input name="libelle" maxlength="200" required></label><label>État <select name="etat">%s</select></label>'
                '<label>Date <input type="date" name="jour"></label><p class="ax-muted">« Soumis » n’est jamais « accepté » : choisissez « accepté » seulement '
                'au vu de l’acceptation du greffe.</p>') % ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in ETATS_PROCEDURE.items()))
        out += '<details class="ec120-panneau"><summary class="ax-btn ghost">Proposer un créneau</summary>%s</details>' % _form_cabinet(
            'acces/%s/creneau' % x['id'], {}, 'Proposer', 'ax-btn', extra=(
                '<label>Début <input type="datetime-local" name="debut" required></label><label>Fin <input type="datetime-local" name="fin" required></label>'
                '<label>Mode <select name="mode"><option value="cabinet">Au cabinet</option><option value="visio">Visioconférence</option>'
                '<option value="telephone">Téléphone</option></select></label><label>Lieu ou lien de visioconférence (https) <input name="lieu" maxlength="300"></label>'))
        out += _form_cabinet('acces/%s/revoquer' % x['id'], {'version': x['version']}, 'Révoquer cet accès', 'ax-btn ghost', 'Révoquer cet accès dès maintenant ?',
                             extra='<label>Motif <input name="motif" required maxlength="300"></label>')
    # publications
    pubs = ''
    for p in x['publications']:
        actions = ''
        if peut and p['etat'] == 'publiee':
            actions = _form_cabinet('publication/%s/revoquer' % p['id'], {'version': p['version']}, 'Retirer', 'ax-btn ghost', 'Retirer cette publication ?',
                                    extra='<label>Motif <input name="motif" required maxlength="300"></label>')
        pubs += '<li>%s — %s · %s · version %s · empreinte %s · %s%s%s</li>' % (
            e(p['titre']), e(CATEGORIES.get(p['categorie'], '')), e(NATURES.get(p['nature'], '')), e(p['version_id'][:16]), e(p['sha256'][:12]),
            'publiée le %s' % e(_date_lisible(desk, p['publie_le'])) if p['etat'] == 'publiee' else 'retirée le %s' % e(_date_lisible(desk, p['revoque_le'])),
            ' · <strong>décision expresse (document sensible)</strong>' if p['decision_sensible'] else '', actions)
    if pubs:
        out += '<details class="d79-fold"><summary>Publications (%d)</summary><ul>%s</ul></details>' % (len(x['publications']), pubs)
    # apports du client à traiter
    apports = ''
    for ac in x['actes']:
        lib = {'confirmation': 'A confirmé ses informations', 'correction': 'Correction signalée', 'accord': 'Accord sur une version (pas une signature)',
               'commentaire': 'Commentaire sur un projet'}[ac['genre']]
        detail = (' « %s »' % e(ac['passage'])) if ac['passage'] else ''
        corps = '' if ac['genre'] in ('confirmation', 'accord') else ' : ' + e(ac['texte'][:400])
        traite = ' <span class="ax-muted">traité par %s</span>' % e(ac['traite_par']) if ac['traite_le'] else (
            _form_cabinet('acte/%s/traiter' % ac['id'], {}, 'Marquer traité', 'ax-btn ghost') if ac['genre'] in ('correction', 'commentaire') else '')
        apports += '<li>%s%s%s <span class="ax-muted">— %s%s</span>%s</li>' % (e(lib), detail, corps, e(mention(ac['origine'], _date_lisible(desk, ac['quand']))),
                                                                        (' · empreinte %s' % e(ac['sha256'][:12])) if ac['sha256'] else '', traite)
    for d in x['depots']:
        actions = ''
        if peut and d['etat'] == 'quarantaine':
            actions = ('<form class="m5-form ec120-cform" data-api="m56109/partage/quarantaine/%s/classer" data-reload><input type="hidden" name="cle" value="%s">'
                       '<input type="hidden" name="version" value="%d"><input type="hidden" name="destination" value="nos_pieces">'
                       '<button class="ax-btn ghost" type="submit">Classer dans « Nos pièces »</button></form>'
                       '<form class="m5-form ec120-cform" data-api="m56109/partage/quarantaine/%s/refuser" data-reload><input type="hidden" name="cle" value="%s">'
                       '<input type="hidden" name="version" value="%d"><label>Motif <input name="motif" required maxlength="300"></label>'
                       '<button class="ax-btn ghost" type="submit">Refuser</button></form>') % (e(d['id'], quote=True), _cle(), d['version'], e(d['id'], quote=True), _cle(), d['version'])
        apports += '<li>Fichier déposé : %s <span class="ax-muted">(%s, %s, empreinte %s) — %s — %s</span>%s</li>' % (
            e(d['nom_neutralise']), e(d['type_reel']), e(_taille(d['taille'])), e(d['sha256'][:12]), e(mention(x.get('qualite', 'client'), _date_lisible(desk, d['recu_le']))),
            e(ETATS_DEPOT.get(d['etat'], d['etat'])), actions)
    if apports:
        out += '<details class="d79-fold" open><summary>Apports du client</summary><ul>%s</ul></details>' % apports
    # échanges
    fil = ''
    for msg in reversed(x['messages']):
        if msg['sens'] == 'client':
            contenu = e(msg['texte']) if msg['genre'] == 'texte' else ('Message vocal — %s%s' % (e(ETATS_MESSAGE.get(msg['etat'], msg['etat'])), (
                ' : <em>[transcription automatique]</em> ' + e(msg['transcription'][:600])) if msg['transcription'] else ''))
            if msg['genre'] == 'vocal' and msg['etat'] == 'transcription_indisponible' and a.role == 'administrateur':   # 5.6.121 (B120-05)
                contenu += _form_cabinet('message/%s/retranscrire' % msg['id'], {'version': msg['version']}, 'Réessayer la transcription', 'ax-btn ghost',
                                         'Relancer la transcription locale de ce message vocal ? L’enregistrement est conservé.')
            fil += '<li><strong>Client</strong> <span class="ax-muted">%s</span> : %s%s</li>' % (e(_date_lisible(desk, msg['cree_le'])), contenu, _form_cabinet(
                'acces/%s/repondre' % x['id'], {'en_reponse_a': msg['id']}, 'Préparer la réponse', 'ax-btn ghost',
                extra='<label>Réponse <textarea name="texte" maxlength="4000" required></textarea></label>') if x['etat'] == 'actif' and msg['etat'] != 'repondu' else '')
        else:
            envoi = ''
            if msg['brouillon'] and peut and x['etat'] == 'actif':
                envoi = _form_cabinet('message/%s/envoyer' % msg['id'], {'version': msg['version']}, 'Envoyer au client', 'ax-btn', 'Envoyer cette réponse au client ?',
                                      hv7={'reponse_client': msg['id']})
            fil += '<li><strong>Cabinet</strong> <span class="ax-muted">%s</span> : %s%s</li>' % (
                e('brouillon de %s' % msg['auteur'] if msg['brouillon'] else 'envoyé le %s par %s' % (_date_lisible(desk, msg['envoye_le']), msg['envoye_par'])), e(msg['texte']), envoi)
    if fil:
        out += '<details class="d79-fold"><summary>Échanges</summary><ul>%s</ul></details>' % fil
    props = ''
    for pr in x['propositions']:
        act = ''
        if pr['etat'] == 'proposee':
            act = _form_cabinet('proposition/%s/decider' % pr['id'], {'decision': 'retenue'}, 'Retenir', 'ax-btn ghost') + _form_cabinet(
                'proposition/%s/decider' % pr['id'], {'decision': 'ecartee'}, 'Écarter', 'ax-btn ghost')
        props += '<li><strong>%s</strong> <span class="ax-muted">proposition interne de l’IA, %s</span><pre class="ec120-pre">%s</pre>%s</li>' % (
            e(GENRES_PROPOSITION.get(pr['genre'], pr['genre'])), e({'proposee': 'à relire', 'retenue': 'retenue', 'ecartee': 'écartée'}[pr['etat']]), e(pr['contenu']), act)
    if props:
        out += '<details class="d79-fold"><summary>Propositions internes (rien ne part au client)</summary><ul>%s</ul></details>' % props
    crs = ''
    for c in x['creneaux']:
        act = ''
        if peut and c['etat'] == 'demande':
            act = _form_cabinet('creneau/%s/confirmer' % c['id'], {'version': c['version']}, 'Confirmer le rendez-vous', 'ax-btn')
        if peut and c['etat'] in ('ouvert', 'demande'):
            act += _form_cabinet('creneau/%s/confirmer' % c['id'], {'version': c['version'], 'decision': 'annuler'}, 'Retirer', 'ax-btn ghost')
        crs += '<li>%s → %s — %s%s</li>' % (e(_date_lisible(desk, c['debut'])), e(_date_lisible(desk, c['fin'])), e(c['etat']), act)
    if crs:
        out += '<details class="d79-fold"><summary>Créneaux</summary><ul>%s</ul></details>' % crs
    out += _ec121.bloc_acces_html(desk, a, x, peut)   # 5.6.121 (lot EC2) : accusés de réception, projets d'avancement, questionnaire d'accueil
    if x['phase'] != 'en_attente' and x['etat'] == 'actif':
        out += '<details class="ec120-voir"><summary class="ax-btn ghost">Voir comme ce client</summary>%s</details>' % apercu(desk, a, x['id'], 'accueil', prefix)
    return out + '</li>'


# ================================================================================================ routes du cabinet ``m56120/espace/``
def route(api_, prefixe=PREFIXE):
    r = str(api_ or '').split('?', 1)[0]
    if not r.startswith(prefixe):
        return None
    return [p for p in r[len(prefixe):].split('/') if p]


ECRITURES = {('dossier', 'inviter'): VALIDEURS, ('invitation', 'envoyer'): VALIDEURS, ('acces', 'publier'): VALIDEURS, ('acces', 'revoquer'): VALIDEURS,
             ('acces', 'regler'): VALIDEURS, ('acces', 'etat'): VALIDEURS, ('acces', 'informations'): VALIDEURS, ('acces', 'repondre'): ROLES,
             ('acces', 'creneau'): VALIDEURS, ('acces', 'procedure'): VALIDEURS, ('publication', 'revoquer'): VALIDEURS, ('publication', 'regler'): VALIDEURS, ('message', 'envoyer'): VALIDEURS, ('message', 'retranscrire'): ('administrateur',),
             ('proposition', 'decider'): ROLES, ('acte', 'traiter'): ROLES, ('creneau', 'confirmer'): VALIDEURS, ('personne', 'fermer'): VALIDEURS,
             ('personne', 'reinitialiser'): ('administrateur',),
             ('dossier', 'designer'): VALIDEURS, ('designation', 'retirer'): VALIDEURS}
ECRITURES.update(_ec121.ECRITURES)   # 5.6.121 (lot EC2) : notification/<id>/valider|ecarter, fiche/<id>/accepter|ecarter, dossier/<id>/avancement, acces/<id>/questionnaire


def allowed(role, method, api_):
    """Contrôle de rôle sans état (``standalone_auth`` / ``web440``) : lectures pour les trois rôles du cabinet ; écritures selon ``ECRITURES`` ;
    réglages : administrateur. Le rôle « client » n'existe pas ici : le client n'a aucune route du cabinet. Le service relit tout."""
    parts = route(api_)
    if role not in ROLES or parts is None:
        return False
    if method in ('GET', 'HEAD'):
        return (len(parts) == 2 and parts[0] == 'dossier') or (len(parts) == 3 and parts[0] == 'acces' and parts[2] == 'apercu') or parts == ['reglages']
    if method != 'POST':
        return False
    if parts == ['reglages']:
        return role == 'administrateur'
    if len(parts) == 3 and (parts[0], parts[2]) in ECRITURES:
        return role in ECRITURES[(parts[0], parts[2])]
    return False


def sortie(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def erreur(ex):
    code = str(ex).split(':')[0]
    from . import partage_client56109 as P
    statut = STATUTS.get(code) or P.STATUTS.get(code) or '422 Unprocessable Entity'
    message = MESSAGES.get(code) or P.MESSAGES.get(code) or code.replace('_', ' ')
    if code.startswith('controle_envoi_'):   # 5.6.122 (HV7)
        from .controle_envoi56122 import MESSAGES as _m7, STATUTS as _s7
        message, statut = _m7.get(code, message), _s7.get(code, statut)
    if code.startswith('collab56121_'):   # 5.6.121 (lot CO) : envoi au client refusé avant le dernier niveau de validation
        from .collab56121 import MESSAGES as _m121co, STATUTS as _s121co
        message, statut = _m121co.get(code, message), _s121co.get(code, statut)
    if code == 'courriel_refuse':
        from .data_policy5689 import MOTIFS
        motif = str(ex).split(':', 1)[1] if ':' in str(ex) else ''
        message += ' Motif : %s' % (MOTIFS.get(motif) or motif.replace('_', ' '))
    return sortie({'error': code, 'message': message}, statut)


def api(env, desk, auth, prefix, name, args, method):
    try:
        ensure_schema(desk)
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as ex:
        return erreur(ex)
    except sqlite3.OperationalError:
        return sortie({'error': 'registre_occupe', 'message': MESSAGES['registre_occupe']}, '503 Service Unavailable')


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    a = actor(env)
    parts = route(name)
    if not parts:
        raise Stop('route_inconnue')
    if not allowed(a[1], method, name):
        if a[1] not in ROLES or method == 'POST':
            raise Stop('role_insuffisant')
        raise Stop('route_inconnue')
    if method in ('GET', 'HEAD'):
        if parts == ['reglages']:
            return sortie(reglages(desk))
        if parts[0] == 'dossier':
            return sortie(vue_dossier(desk, a, parts[1]))
        rub = str((args or {}).get('rubrique') or 'accueil')
        return sortie({'html': apercu(desk, a, parts[1], rub, prefix)})
    from .web440 import check_post
    data = dict(check_post(env, auth))
    if parts == ['reglages']:
        return sortie({**enregistrer_reglages(desk, a, data), 'message': 'Réglages de l’espace client enregistrés.'})
    if any(k.startswith('rubriques.') for k in data):
        data['rubriques'] = {k: data.get('rubriques.' + k) is True for k in RUBRIQUES}
    genre, ident, verbe = parts
    if (genre, verbe) in _ec121.ECRITURES:                       # 5.6.121 (lot EC2)
        return sortie(_ec121.api(desk, a, parts, data))
    if (genre, verbe) == ('dossier', 'designer'):
        return sortie(designer(desk, a, ident, data, data.get('cle')))
    if genre == 'designation':
        return sortie(retirer_designation(desk, a, ident, data))
    if (genre, verbe) == ('dossier', 'inviter'):
        return sortie(inviter(desk, a, ident, data, data.get('cle')))
    if (genre, verbe) == ('invitation', 'envoyer'):
        if data.get('canal_lien') is True:
            data['canal'] = 'lien'
        return sortie(envoyer_invitation(desk, a, ident, data, auth, prefix))
    if genre == 'acces':
        if verbe == 'publier':
            if data.get('version_choisie') and not data.get('document_id'):
                data['document_id'], _, data['version_id'] = str(data['version_choisie']).partition('|')
            return sortie(publier(desk, a, ident, data, data.get('cle')))
        fn = {'revoquer': revoquer_acces, 'regler': regler_acces, 'etat': rediger_etat, 'informations': publier_informations, 'creneau': ouvrir_creneau, 'procedure': etat_procedure}.get(verbe)
        if verbe == 'repondre':
            return sortie(repondre(desk, a, ident, data, data.get('cle')))
        return sortie(fn(desk, a, ident, data))
    if genre == 'publication':
        return sortie(revoquer_publication(desk, a, ident, data) if verbe == 'revoquer' else regler_publication(desk, a, ident, data))
    if genre == 'message':
        return sortie(retranscrire(desk, a, ident, data) if verbe == 'retranscrire' else envoyer_reponse(desk, a, ident, data))
    if genre == 'proposition':
        return sortie(decider_proposition(desk, a, ident, data))
    if genre == 'acte':
        return sortie(traiter_acte(desk, a, ident))
    if genre == 'creneau':
        return sortie(confirmer_creneau(desk, a, ident, data))
    if genre == 'personne':
        return sortie(fermer_personne(desk, a, ident, data) if verbe == 'fermer' else reinitialiser_2fa(desk, a, ident, data))
    raise Stop('route_inconnue')


# ------------------------------------------------------------------------------------------------ Paramètres › Espace client
def _icone120(prefix):
    """Icône de l'application (déclarée par toute page autonome, 5.6.114 B2) ; jamais bloquante."""
    try:
        from .ui_helpers import icone_html
        return icone_html(prefix)
    except Exception:   # noqa: BLE001
        return ''


def reglages_html(desk, owner, role):
    """Section de Paramètres (administrateur) : activer l'espace (désactivé par défaut), code par courriel en secours, paiement en ligne."""
    if role != 'administrateur':
        return ''
    ensure_schema(desk)
    r = reglages(desk)
    cases = ''.join('<label class="ec120-case"><input type="checkbox" name="%s"%s> %s</label>' % (k, ' checked' if r[k] else '', e(lib)) for k, lib in (
        ('actif', 'Activer l’espace client (version serveur)'), ('code_courriel', 'Autoriser le code par courriel en secours (sinon : application seulement)'),
        ('paiement', 'Proposer le lien de paiement de l’outil de facturation'))) + (
        '<label>Durée de conservation des publications pour le client (jours ; 0 : tant que l’accès est ouvert) <input type="number" name="conservation_jours" '
        'min="0" max="3650" value="%d"></label><p class="ax-muted">Au-delà, la publication n’est plus montrée au client ; elle reste au dossier (rien n’est supprimé).</p>'
        % r['conservation_jours']) + _ec121.reglages_html(desk)   # 5.6.121 (lot EC2)
    poste = _ec121.poste_html() if _ec121.est_poste() else ''   # 5.6.121 (lot EC2) : poste sans serveur — pas de BitTorrent, alternatives expliquées
    return ('<section id="espace-client56120" class="ec120-section"><h3>Espace client</h3>%s<p class="ax-muted">Les clients invités se connectent avec un mot de passe '
            'et un code à six chiffres (obligatoire). Ils ne voient que ce que vous publiez.</p>%s</section>') % (poste, _form_cabinet('reglages', {}, 'Enregistrer', 'ax-btn', extra=cases))

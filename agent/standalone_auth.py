"""Connexion, comptes et rôles du cabinet pour la distribution autonome (Docker / VPS) — AxiorHub 5.6.0.

Un serveur = un cabinet. Les comptes sont ceux des membres du cabinet ; il n'existe aucun partage de données entre deux installations.

Rôles :
- administrateur : tout, y compris l'assistant d'installation, les paramètres, l'IA, les mises à jour et les comptes ;
- avocat : tout le travail (instructions à l'agent, relecture et validation, documents, style), sans les réglages techniques ;
- assistant : consultation, instructions à l'agent, agenda et tâches, préparation de bordereaux ; ne valide ni n'écarte une production,
  ne dépose rien dans la messagerie et ne modifie aucun réglage.

Le premier compte créé est administrateur ; les inscriptions publiques sont ensuite fermées (AXIORHUB_ALLOW_SIGNUP=true les rouvre, mais
un compte ainsi créé reste inactif jusqu'à son activation par un administrateur).
"""
from datetime import datetime, timezone, timedelta
import base64
import hashlib
import hmac
from html import escape
from io import BytesIO
import re
import time
import json
import os
from pathlib import Path
import secrets
import smtplib
import sqlite3
import threading
from email.message import EmailMessage
from urllib.parse import parse_qs

ROLES = {'administrateur': 'Administrateur (associé)', 'avocat': 'Avocat', 'assistant': 'Assistant(e)'}
ADMIN_PATHS = ('/parametres', '/ia-externe', '/routage-hybride', '/administration', '/mcp', '/atelier/reglages', '/extensions', '/regles', '/guide-installation',
               '/envois-externes', '/donnees-personne',   # 5.6.113 (RGPD)
               '/packs-de-droit')   # 5.6.121 (lot PK) : packs de droit (administrateur)
ADMIN_API = ('m5689/gestion/reglages/', 'm5689/gestion/restauration/', 'm5689/routage/', 'm5689/accueil/reglage/', 'm5689/voix/reglages','m5689/voix/piper/','m5689/ui/drapeaux', 'm5689/capacites/pertinence', 'm5689/politique/enregistrer', 'm5689/politique/prestataire', 'm5689/politique/flux', 'm5689/budget/', 'm5688cloud/', 'rev5688/', 'm5682/', 'm5681/', 'm5634/modeles/profil', 'm5634/modeles/restaurer', 'm5634/modeles/adopter', 'settings/', 'send/settings', 'send/options', 'sources/settings', 'autonomy/set', 'autonomy/prudent', 'templates/save',
             'm568/test/', 'm567/config/', 'm567/reception/settings', 'm540/', 'm520/queue/', 'm530/nextcloud', 'm550/settings', 'm510/profile', 'm510/template/', 'm500/time/bareme', 'm5631/guide/', 'm5632/admin/')
ADMIN_ACTIONS = {'save_ai_provider', 'test_ai_provider', 'save_ai_route', 'save_hybrid_policy400', 'automation_setting', 'save_update_policy420',
                 'save_live430', 'save_local_model', 'save_external_url', 'set_lawve_extension', 'test_lawve_extension', 'save_routines520',
                 'set_agenda_personal_edit', 'save_reminders520',
                 # 5.6.3 : réglages du cabinet qui manquaient (autonomie, services, extensions, profil du cabinet, correspondance des dossiers)
                 'set_automation_level370', 'save_ecosystem_service380', 'register_lawve_extension', 'test_openrouter393',
                 'save_cabinet_profile', 'save_workspace_mapping'}
# Ce qu'un(e) assistant(e) peut faire en écriture ; tout autre envoi de formulaire lui est refusé.
ASSISTANT_API = ('m530/ask', 'm530/task', 'm530/event/', 'm5625/agenda/', 'm5634/agenda/', 'm530/routine', 'm530/stop', 'm530/clear', 'm510/scan', 'm510/table', 'm510/check', 'm510/plan', 'm510/case', 'm520/check/')
ASSISTANT_ACTIONS = {'create_agenda_event', 'edit_agenda_event', 'update_work_task', 'edit_work_task', 'schedule_work_task', 'confirm_task',
                     'create_local_task', 'sync_caldav_tasks', 'assistant_ask', 'edit_personal_event', 'edit_personal_task'}
ASSISTANT_PATHS = ('/assistant/attachment',)
# 5.6.3 : seuls ces chemins sont servis sans connexion (feuilles de style, scripts, icônes ; page « À propos »).
PUBLIC_PATH = re.compile(r'^/static/[A-Za-z0-9][A-Za-z0-9._-]{0,80}$')
SESSION_HOURS = 12
LOGIN_LIMITS = {'email': (5, 900), 'ip': (20, 900), 'reset': (3, 3600)}     # échecs permis par fenêtre (secondes)
MFA_COOKIE = 'axiorhub_mfa'   # 5.6.88 : étape du code de la double authentification, entre le mot de passe et la session


def _b64(raw): return base64.urlsafe_b64encode(raw).decode().rstrip('=')
def _unb64(raw): return base64.urlsafe_b64decode(raw + '=' * ((-len(raw)) % 4))
def _now(): return datetime.now(timezone.utc)


def allowed(role, method, path, action=''):
    """Contrôle des droits d'un rôle sur une requête (sans état, testable)."""
    if role not in ROLES:
        return False
    if role == 'administrateur':
        return True
    path = normalize(path)
    if path is None:
        return False
    path = path.rstrip('/') or '/'
    if path.startswith('/api/') and method not in ('GET', 'HEAD'):
        return False                       # 5.6.3 : API d'intégration en écriture réservée à l'administrateur
    if path == '/api/v1/cabinet/audit':    # 5.6.88 : journal d'audit réservé à l'administrateur, comme sa page
        return False
    api = path[len('/api440/'):] if path.startswith('/api440/') else ''
    if path not in ('/parametres/assistant','/parametres/proactivite','/parametres/agents','/parametres/agendas') and (any(path == p or path.startswith(p + '/') or path.startswith(p + '?') for p in ADMIN_PATHS) or path in ('/installation', '/comptes')):
        return False
    if method in ('GET', 'HEAD'):
        return True
    if api.startswith('m57/dossiers'):   # 5.6.97 (lot dossiers) : écritures du registre des affaires, PATCH compris, déclarées par route
        from .dossiers_web5697 import allowed as allowed5697d
        return allowed5697d(role, method, api[len('m57/'):])
    if method != 'POST':
        return False
    if api == 'm5689/budget/mission':   # 5.6.89 : coût d'une mission, lecture ouverte à ceux qui voient la mission
        return True
    if api.startswith(ADMIN_API) or action in ADMIN_ACTIONS:
        return False
    if api == 'm5631/langue':
        return True
    if api in ('m5674/inviter', 'm5674/retirer'):   # 5.6.74 : ses propres téléphones, tous les rôles
        return True
    if api.startswith('m56102/accord/'):   # 5.6.102 (lot K) : valider, écarter, déposer un projet, réglage (avocat et administrateur ; objet, droits et version relus par le service)
        from .accord56102 import allowed as allowed56102k
        return allowed56102k(role, method, api)
    if api.startswith('m56102/pilote/'):   # 5.6.102 (lot M) : Pilote dans la messagerie (tous les rôles ; réglage : administrateur ; fil et droits relus par le service)
        from .pilote_messagerie56102 import allowed as allowed56102m
        return allowed56102m(role, method, api)
    if api.startswith('m56108/questionnaire/'):   # 5.6.108 (lot Q) : questionnaire de l'acte (tous les rôles ; publier : avocat ; propriétaire, dossier et révision relus par le service)
        from .questionnaires56108 import allowed as allowed56108q
        return allowed56108q(role, method, api)
    if api.startswith('m56108/signaturepdf/'):   # 5.6.108 (lot Z) : SignaturePDF (réglages et test : administrateur ; dépôt, récupération, clôture : avocat ; dossier, droit « envoyer » et version relus par le service)
        from .signaturepdf56108 import allowed as allowed56108z
        return allowed56108z(role, method, api)
    if api.startswith('m56108/conseil/'):   # 5.6.108 (lot K) : conseil de modèles (lancer : avocat ; réglages : administrateur ; mission, dossier et version relus par le service)
        from .conseil56108 import allowed as allowed56108k
        return allowed56108k(role, method, api)
    if api.startswith('m56108/ia-locale/'):   # 5.6.108 (lot L) : « Configurer l'IA locale » (administrateur seulement ; le service refait le contrôle, GET compris)
        from .ia_locale56108 import allowed as allowed56108l
        return allowed56108l(role, method, api)
    if api.startswith('m56109/fiche/'):   # 5.6.109 (lot D, F04) : fiche du dossier (les trois rôles du cabinet ; dossier, version, clé et droit « réglages » du modèle de fiche relus par le service)
        from .projection56109 import allowed as allowed56109d
        return allowed56109d(role, method, api)
    if api.startswith('m56109/honoraires/'):   # 5.6.109 (lot D, F05) : catalogue de prestations (droits « voir_honoraires », « facturation », « réglages » relus par le service ; publier : jamais un assistant)
        from .catalogue56109 import allowed as allowed56109h
        return allowed56109h(role, method, api)
    if api.startswith('m56109/reanalyse/'):   # 5.6.109 (lot A, F03) : lancer, arrêter une analyse, décider d'une proposition (avocat et administrateur ; dossier, droits et version relus par le service)
        from .reanalyse56109 import allowed as allowed56109a
        return allowed56109a(role, method, api)
    if api.startswith('m56109/conso/'):   # 5.6.109 (lot M, F18) : relevé « Consommation et coûts » — lecture seule : aucune écriture, pour aucun rôle hors administrateur (le service refuse aussi la sienne)
        return False
    if api.startswith('m56109/sources/'):   # 5.6.109 (lot S, F11) : « Revérifier » une source publique (administrateur seulement)
        from .sources_publiques56109 import allowed as allowed56109s
        return allowed56109s(role, method, api)
    if api.startswith('m56109/international/'):   # 5.6.109 (lot S, G18-G19) : identifier une société étrangère, collecter ses documents publics (avocat et administrateur ; dossier relu par le service)
        from .international56109 import allowed as allowed56109i
        return allowed56109i(role, method, api)
    if api.startswith('m56109/historique/'):   # 5.6.109 (lot H, F09) : brouillon (trois rôles) ; attribution d'anciennes discussions (administrateur ; preuve écrite, trace)
        from .historique56109 import allowed as allowed56109h
        return allowed56109h(role, method, api)
    if api.startswith('m56109/discussions/'):   # 5.6.109 (lot H, F09) : actions sur les discussions (trois rôles ; propriété, ACL, politique, droit « supprimer » et révision relus par le service) ; politique : administrateur
        from .discussions56109 import allowed as allowed56109di
        return allowed56109di(role, method, api)
    if api.startswith('m56109/apparence/'):   # 5.6.109 (lot H, F10) : préférence d'apparence du compte connecté (trois rôles ; jamais celle d'un autre compte)
        from .apparence56109 import allowed as allowed56109ap
        return allowed56109ap(role, method, api)
    if api.startswith('m56109/choix-modele/'):   # 5.6.109 (lot T) : modèle fixé et contexte transmis par fonction (administrateur seulement)
        from .choix_modele56109 import allowed as allowed56109cm
        return allowed56109cm(role, method, api)
    if api.startswith('m56109/navigateur/'):   # 5.6.109 (lot O, G13 et G24) : modèle du navigateur (administrateur) ; prise et reprise de main (trois rôles ; titulaire de la séance relu par le service)
        from .navigateur56109 import allowed as allowed56109nav
        return allowed56109nav(role, method, api)
    if api.startswith('m56109/livrables/'):   # 5.6.109 (lot V, F08) : livrables structurés (créer, enregistrer : trois rôles ; plan des sous-agents : avocat ; document, dossier, sources et révision relus par le service)
        from .artefacts56109 import allowed as allowed56109v
        return allowed56109v(role, method, api)
    if api.startswith('m56109/modeles/'):   # 5.6.109 (lot V, F08) : modèles Word du cabinet (importer : avocat ; valider : avocat ayant le droit « valider un modèle » ; produire : trois rôles)
        from .modele_docx56109 import allowed as allowed56109m
        return allowed56109m(role, method, api)
    if api.startswith('m56109/editeurs/'):   # 5.6.109 (lot V, F16) : éditeurs Craft facultatifs (séances : trois rôles ; installer, activer : administrateur ; séance et droits relus par le service)
        from .craft56109 import allowed as allowed56109c
        return allowed56109c(role, method, api)
    if api.startswith('m56109/poste/'):   # 5.6.109 (lot O, F12 et G13) : autorisations de mission, pause, révocation, appairage (trois rôles ; mission, dossiers et propriétaire relus par le service)
        from .poste56109 import allowed as allowed56109poste
        return allowed56109poste(role, method, api)
    if api.startswith('m56109/bland/'):   # 5.6.109 (lot B) : téléphonie par IA — clé, test, activation (administrateur) ; confirmer, annuler, constater, rappels, agents (avocat et administrateur) ; préparer (trois rôles, jamais confirmer)
        from .bland56109 import allowed as allowed56109bland
        return allowed56109bland(role, method, api)
    if api.startswith('m56109/decision/'):   # 5.6.109 (lot K, F07) : réglage de l'organisation locale (administrateur) ; réponse à une question ciblée (trois rôles ; propriétaire, dossier et version relus par le service)
        from .decision56109 import allowed as allowed56109dec
        return allowed56109dec(role, method, api)
    if api.startswith('m56109/simulation/'):   # 5.6.109 (lot N, F14) : simulation de décision — cadrage, simuler, annuler, corriger, conserver (avocat et administrateur ; dossier, révision, simulation et clé relus par le service)
        from .simulation56109 import allowed as allowed56109sim
        return allowed56109sim(role, method, api)
    if api.startswith('m56109/fonds/'):   # 5.6.109 (lot Q, G23) : fonds juridique local — import, mise à jour, suspension, index (administrateur seulement)
        from .fonds_juridique56109 import allowed as allowed56109fonds
        return allowed56109fonds(role, method, api)
    if api.startswith('m56109/fichiers-locaux/'):   # 5.6.109 (lot Q, F13) : emplacements du poste (trois rôles ; ajout : avocat et administrateur ; propriétaire, poste et révision relus par le service)
        from .contexte56109 import allowed as allowed56109local
        return allowed56109local(role, method, api)
    if api.startswith('m56109/gemini/'):   # 5.6.109 (lot E, F15) : connexion Google Gemini (tester, enregistrer, activer : administrateur seulement)
        from .gemini56109 import allowed as allowed56109gemini
        return allowed56109gemini(role, method, api)
    if api.startswith('m56109/gestion/'):   # 5.6.109 (lot G1) : préfacturation, assistance régulière, fonds/frais/débours (trois rôles ; droits « facturation » et « voir_honoraires » relus par le service ; clôturer, qualifier, vérifier une coordonnée bancaire : avocat et administrateur)
        from .gestion56109 import allowed as allowed56109gestion
        return allowed56109gestion(role, method, api)
    if api.startswith('m56109/operations/'):   # 5.6.109 (lot G3) : closing, suites, formalités (trois rôles ; autoriser un effet, décision qualifiée, confirmer une obligation, constater : avocat et administrateur ; opération, dossier, version et clé relus par le service)
        from .closing56109 import allowed as allowed56109g3
        return allowed56109g3(role, method, api)
    if api.startswith(('m56109/partage/', 'm56109/appels/', 'm56109/remplacements/', 'm56109/kit/')):   # 5.6.109 (lot G2) : partage client, remplacements (écritures : avocat et administrateur) ; appels, kit d'audience, retour du client en quarantaine (trois rôles) ; dossier, version, clé relus par le service
        from . import appels56109, kit_audience56109, partage_client56109, remplacements56109
        module = {'partage': partage_client56109, 'appels': appels56109, 'remplacements': remplacements56109, 'kit': kit_audience56109}[api.split('/')[1]]
        return module.allowed(role, method, api)
    if api.startswith('m56109/parcours/'):   # 5.6.109 (lot G4) : offre (trois rôles, droit « facturation » relu) ; collecte, dépôt des brouillons, routine, Pappers (avocat et administrateur) ; profils de portail et politique Pappers (administrateur)
        from .parcours56109 import allowed as allowed56109g4
        return allowed56109g4(role, method, api)
    if api.startswith('m56106/redaction/'):   # 5.6.106 (lot R) : modèles de réponse (avocat, administrateur ; auteur et version relus par le service)
        from .redaction56106 import allowed as allowed56106r
        return allowed56106r(role, method, api)
    if api.startswith('m56106/envoi/'):   # 5.6.106 (lot E) : file d'envoi (avocat, administrateur ; propriétaire, version et droit « envoyer » relus par le service)
        from .envoi56106 import allowed as allowed56106e
        return allowed56106e(role, method, api)
    if api.startswith(('m56106/identite/', 'm56106/densite', 'm56106/details')):   # 5.6.106 (lot D) : logo du cabinet (administrateur) ; densité d'affichage (chacun pour son compte)
        from .identite56106 import allowed as allowed56106d
        return allowed56106d(role, method, api)
    if api.startswith('m56106/boite/'):   # 5.6.106 (lot L) : actions groupées et dossiers IMAP (avocat, administrateur ; droits et UIDVALIDITY relus par le service)
        from .boite56106 import allowed as allowed56106l
        return allowed56106l(role, method, api)
    if api.startswith('m56106/ocr/'):   # 5.6.106 (lot W) : langues de lecture des scans (administrateur seulement)
        from .outils_ocr56106 import allowed as allowed56106w
        return allowed56106w(role, method, api)
    if api.startswith('m56110/dictee/'):   # 5.6.110 (lot D) : dictée sur ce poste (état : tous ; écritures : administrateur seulement)
        from .dictee56110 import allowed as allowed56110d
        return allowed56110d(role, method, api)
    if api.startswith('m56114/openwebui-poste/'):   # 5.6.114 (lot L4) : Open WebUI sur ce poste (administrateur seulement ; poste relu par le service)
        from .openwebui_poste56114 import allowed as allowed56114p
        return allowed56114p(role, method, api)
    if api.startswith('m56110/documents/'):   # 5.6.110 (lot S) : serveur de documents sur ce poste (administrateur seulement ; poste relu par le service)
        from .documents56110 import allowed as allowed56110s
        return allowed56110s(role, method, api)
    if api.startswith('m56111/conversation/'):   # 5.6.111 (lot F) : Conversation IA du dossier (instruction, arrêt : trois rôles ; recherche : avocat et administrateur ; dossier, fil et droits relus par le service)
        from .conversation56111 import allowed as allowed56111f
        return allowed56111f(role, method, api)
    if api.startswith('m56111/portail/'):   # 5.6.111 (lot P) : envoi préparé sur un portail (préparer, nouveau code, annuler : trois rôles ; confirmer, transmis, accusé, ouvrir : avocat et administrateur ; capacité : administrateur ; dossier, envoi et droits relus par le service)
        from .envoi_portail56111 import allowed as allowed56111p
        return allowed56111p(role, method, api)
    if api.startswith('m56129/deontologie/'):   # 5.6.129 (lot DE2) : contrat de sous-traitance (administrateur)
        from .deontologie56129 import allowed as allowed56129d
        return allowed56129d(role, method, api)
    if api.startswith('m56129/integrations/'):   # 5.6.129 (lot IN) : intégrations
        from .integrations56129 import allowed as allowed56129i
        return allowed56129i(role, method, api)
    if api.startswith('m56130/seances/'):   # 5.6.130 (lot NS) : Haiku et Hector AI (administrateur, avocat)
        from .seances56130 import allowed as allowed56130s
        return allowed56130s(role, method, api)
    if api.startswith('m56129/reseaux/'):   # 5.6.129 (lot CS) : réseaux du cabinet
        from .reseaux56129 import allowed as allowed56129r
        return allowed56129r(role, method, api)
    if api.startswith('m56129/avis/'):   # 5.6.129 (PR4) : avis anonymes
        from .avis56129 import allowed as allowed56129a
        return allowed56129a(role, method, api)
    if api.startswith('m56129/postes/'):   # 5.6.129 (lot PO) : postes reliés (administrateur)
        from .postes56129 import allowed as allowed56129po
        return allowed56129po(role, method, api)
    if api.startswith('m56129/preflight/'):   # 5.6.129 (lot SV2) : rapport du contrôle préalable (administrateur, lecture)
        from .preflight56129 import allowed as allowed56129pf
        return allowed56129pf(role, method, api)
    if api.startswith('m56129/pgp/'):   # 5.6.129 (lot B, étape 5) : clés OpenPGP (importer, valider : avocat et administrateur ; clé privée : administrateur)
        from .pgp56129 import allowed as allowed56129p
        return allowed56129p(role, method, api)
    if api.startswith('m56129/comptes/'):   # 5.6.129 (lot B, étape 1) : migration des comptes (administrateur) ; préférences de rédaction (trois rôles)
        from .comptes56129 import allowed as allowed56129c
        return allowed56129c(role, method, api)
    if api.startswith('m56128/configuration/'):   # 5.6.128 (lot A) : configuration intelligente (avocat, administrateur)
        from .configuration56128 import allowed as allowed56128c
        return allowed56128c(role, method, api)
    if api.startswith('m56128/blagues/'):   # 5.6.128 (P15) : page Détente (avocat, administrateur, assistant)
        from .blagues56128 import allowed as allowed56128b
        return allowed56128b(role, method, api)
    if api.startswith('m56128/lecture-fine/'):   # 5.6.128 (P11) : lecture fine des tableaux (administrateur)
        from .lecture_fine56128 import allowed as allowed56128l
        return allowed56128l(role, method, api)
    if api.startswith('m56128/registres/'):   # 5.6.128 (P19) : registres publics (avocat, administrateur, assistant)
        from .registres56128 import allowed as allowed56128r
        return allowed56128r(role, method, api)
    if api.startswith('m56128/style/'):   # 5.6.128 (P13) : mise en forme du cabinet (avocat et administrateur)
        from .style56128 import allowed as allowed56128s
        return allowed56128s(role, method, api)
    if api.startswith('m56128/donnees/'):   # 5.6.128 (P14) : import des données et réglages (administrateur seulement)
        from .donnees56128 import allowed as allowed56128d
        return allowed56128d(role, method, api)
    if api.startswith('m56128/voix/'):   # 5.6.128 (P12) : installer la voix (administrateur) ; état (tous)
        from .voix56128 import allowed as allowed56128v
        return allowed56128v(role, method, api)
    if api.startswith('m56128/journal/'):   # 5.6.128 (P6) : export du journal d'un dossier (avocat et administrateur)
        from .sceau56128 import allowed as allowed56128j
        return allowed56128j(role, method, api)
    if api.startswith('m56128/preuve/'):   # 5.6.128 (P3) : grille de preuve (lectures : tous ; écritures : avocat et administrateur ; dossier relu par le service)
        from .preuve56128 import allowed as allowed56128p
        return allowed56128p(role, method, api)
    if api.startswith('m56117/revue/'):   # 5.6.117 (lot B, B3) : revue des documents (lectures : tous ; écritures : avocat et administrateur ; dossier relu par le service)
        from .revue56117 import allowed as allowed56117r
        return allowed56117r(role, method, api)
    if api.startswith('m56117/questionnaire/'):   # 5.6.117 (lot C, C1) : questionnaire de mission (lecture : tous ; écritures : avocat et administrateur ; dossier relu par le service)
        from .questionnaire56117 import allowed as allowed56117q
        return allowed56117q(role, method, api)
    if api.startswith('m56118/accord/'):   # 5.6.118 (lot I, I1) : accord de mission (trois rôles ; mission, propriétaire et empreinte relus par le service)
        from .accord56118 import allowed as allowed56118a
        return allowed56118a(role, method, api)
    if api == 'm56118/profils' or api.startswith('m56118/profils/'):   # 5.6.118 (lot K1) : profils de sites (lecture seule, trois rôles)
        from .profils_web56118 import allowed as allowed56118k
        return allowed56118k(role, method, api)
    if api.startswith('m56119/citations/'):   # 5.6.119 (lot C, C1) : seuil de proximité (réglage : administrateur)
        from .citations56119 import allowed as allowed56119c
        return allowed56119c(role, method, api)
    if api.startswith('m56119/fonoster/'):   # 5.6.119 (lot D1) : accueil Fonoster — état, appel d'essai simulé (administrateur seulement)
        from .fonoster56119 import allowed as allowed56119f
        return allowed56119f(role, method, api)
    if api == 'm56119/enregistrement' or api.startswith('m56119/enregistrement/'):   # 5.6.119 (lot A4) : enregistrer un parcours (administrateur seulement)
        from .enregistrement56119 import allowed as allowed56119e
        return allowed56119e(role, method, api)
    if api.startswith('m56119/versions/'):   # 5.6.119 (lot C, C2) : comparaison d'un article à deux dates (trois rôles)
        from .versions_texte56119 import allowed as allowed56119v
        return allowed56119v(role, method, api)
    if api.startswith('m56119/creneaux/'):   # 5.6.119 (C8.1) : « Placer mes tâches » (trois rôles ; droit « agenda » relu par le module pour réserver)
        from .creneaux56119 import allowed as allowed56119cr
        return allowed56119cr(role, method, api)
    if api.startswith('m56119/carte/'):   # 5.6.119 (C8.2) : carte mentale (trois rôles ; dossier et droit « Exporter » relus par le module)
        from .carte_mentale56119 import allowed as allowed56119k
        return allowed56119k(role, method, api)
    if api.startswith('m56119/impot/'):   # 5.6.119 (C8.3) : impôt latent (trois rôles ; dossier et droit « Exporter » relus par le module)
        from .impot_latent56119 import allowed as allowed56119i
        return allowed56119i(role, method, api)
    if api.startswith('m56119/selection/'):   # 5.6.119 (lot C, C6) : choix des sources (réglages : administrateur)
        from .selection_sources5697 import allowed as allowed56119s
        return allowed56119s(role, method, api)
    if api.startswith('m56118/moteur/'):   # 5.6.118 (lot E) : moteur local (réglages : administrateur ; « Refuser » d'une conversation : trois rôles, fil et dossier relus par le service)
        from .moteur56118 import allowed as allowed56118e
        return allowed56118e(role, method, api)
    if api.startswith('m56118/qualification/'):   # 5.6.118 (lot J1) : qualification des modèles par tâche (administrateur seulement)
        from .qualification56118 import allowed as allowed56118j
        return allowed56118j(role, method, api)
    if api.startswith('m56118/essai/'):   # 5.6.118 (lot J2) : essai guidé avec un dossier fictif (administrateur, comme le guide de démarrage)
        from .essai56118 import allowed as allowed56118g
        return allowed56118g(role, method, api)
    if api.startswith('m56118/conversions/'):   # 5.6.118 (lot P1) : conversions (état : trois rôles ; Pandoc : administrateur)
        from .conversion56118 import allowed as allowed56118p
        return allowed56118p(role, method, api)
    if api.startswith('m56118/archives/'):   # 5.6.118 (lot P2) : archives ZIP analysées (trois rôles ; droits relus par le service)
        from .archives56118 import allowed as allowed56118z
        return allowed56118z(role, method, api)
    if api.startswith('m56118/factures/'):   # 5.6.118 (lot D) : devis et factures en brouillon (trois rôles ; fiche, propriétaire et droit « facturation » relus par le service)
        from .factures56118 import allowed as allowed56118f
        return allowed56118f(role, method, api)
    if api.startswith('m56118/resultat/'):   # 5.6.118 (lot O) : carte « Résultat à valider » (lecture, réponses, correction : trois rôles ; validation de l'ensemble : avocat et administrateur ; mission relue par le service)
        from .resultat56118 import allowed as allowed56118o
        return allowed56118o(role, method, api)
    if api.startswith('m56118/completer/'):   # 5.6.118 (lot H, H1) : carte « Informations à compléter » (trois rôles ; dossier, question et droits relus par le service, rôle du module propriétaire)
        from .completer56118 import allowed as allowed56118c
        return allowed56118c(role, method, api)
    if api.startswith('m56117/docassemble/'):   # 5.6.117 (lot C, C2) : Docassemble (approbation : administrateur ; sessions : avocat et administrateur)
        from .docassemble56117 import allowed as allowed56117d
        return allowed56117d(role, method, api)
    if api.startswith('m56117/courriels/'):   # 5.6.117 (lot G) : classement automatique des courriels et suivi (avocat et administrateur ; thèmes : administrateur, relu par le service)
        from .classement56117 import allowed as allowed56117g
        return allowed56117g(role, method, api)
    if api.startswith('m56117/citations/'):   # 5.6.117 (lot B, B1) : passage cité, relecture (tous) ; validation de l'argument (avocat et administrateur)
        from .citations56117 import allowed as allowed56117c
        return allowed56117c(role, method, api)
    if api.startswith('m56117/signature/'):   # 5.6.117 (lot F, F4) : signature des PDF (trois rôles ; fichiers, dossier, droit « envoyer » relus par le service)
        from .signature56117 import allowed as allowed56117s
        return allowed56117s(role, method, api)
    if api.startswith('m56117/us/'):   # 5.6.117 (lot D) : sources américaines et Harvey (lecture : trois rôles ; écritures : avocat et administrateur, réglages réservés à l'administrateur par le service)
        from .sources_us56117 import allowed as allowed56117us
        return allowed56117us(role, method, api)
    if api.startswith('m56117/pieces/'):   # 5.6.117 (lot H) : pièces au soutien d'un acte (trois rôles du cabinet ; dossier, fichiers et droits relus par le service)
        from .pieces56117 import allowed as allowed56117h
        return allowed56117h(role, method, api)
    if api.startswith('m56117/parties/'):   # 5.6.117 (lot A, A2) : « Vérifier les parties » (trois rôles du cabinet ; dossier, parties et droits relus par le service)
        from .parties56117 import allowed as allowed56117p
        return allowed56117p(role, method, api)
    if api.startswith('m56116/creneaux/'):   # 5.6.116 (C2) : horaires des rendez-vous proposés par l'IA (avocat et administrateur)
        from .creneaux56116 import allowed as allowed56116c
        return allowed56116c(role, method, api)
    if api.startswith('m56113/valeurs/'):   # 5.6.113 (lot 11) : socle de valeurs de l'IA (administrateur seulement)
        from .valeurs56113 import allowed as allowed56113v
        return allowed56113v(role, method, api)
    if api.startswith('m56113/traduction/'):   # 5.6.113 (lot 10) : traduction en direct (phrase, ranger, effacer : trois rôles ; réglage, tester : administrateur ; activation relue par le service)
        from .traduction56113 import allowed as allowed56113t
        return allowed56113t(role, method, api)
    if api.startswith('m56113/donnees/'):   # 5.6.113 (RGPD) : données et conservation (administrateur seulement)
        from .conservation56113 import allowed as allowed56113d
        return allowed56113d(role, method, api)
    if api.startswith('m56121/masquer/'):   # 5.6.121 (lot MP) : « Masquer une pièce » (trois rôles ; listes du cabinet : avocat et administrateur ; dossier relu par le service)
        from .masquer56121 import allowed as allowed56121m
        return allowed56121m(role, method, api)
    if api.startswith('m56113/reunions/'):   # 5.6.113 (lot 9) : réunions (trois rôles ; propriétaire, dossier, révision et clé relus par le service)
        from .reunions56113 import allowed as allowed56113r
        return allowed56113r(role, method, api)
    if api.startswith('m56113/personnes/'):   # 5.6.113 (RGPD) : données d'une personne (administrateur seulement)
        from .personnes56113 import allowed as allowed56113p
        return allowed56113p(role, method, api)
    if api.startswith('m56113/sorties/'):   # 5.6.113 (RGPD) : journal des envois vers l'extérieur (administrateur seulement)
        from .sorties56113 import allowed as allowed56113s
        return allowed56113s(role, method, api)
    if api.startswith('m56113/openwebui/'):   # 5.6.113 (lots 2 et 3) : comptes et réglages d'Open WebUI (administrateur seulement)
        from .openwebui_comptes56113 import allowed as allowed56113o
        return allowed56113o(role, method, api)
    if api.startswith('m56112/conversations/'):   # 5.6.112 : Conversations IA (trois rôles ; dossier relu par le service)
        from .conversations56112 import allowed as allowed56112c
        return allowed56112c(role, method, api)
    if api.startswith('m56111/precontrole/'):   # 5.6.111 (lot U, B6) : précontrôle du poste (état : trois rôles ; vérifier : administrateur)
        from .precontrole56111 import allowed as allowed56111u
        return allowed56111u(role, method, api)
    if api.startswith('m56106/vision/'):   # 5.6.106 (lot I) : aperçu et lecture d'une page (tous les rôles ; dossier et droits relus par le service) ; réglages : administrateur
        from .vision56106 import allowed as allowed56106i
        return allowed56106i(role, method, api)
    if api.startswith('m56106/lecteur/'):   # 5.6.106 (lot V) : préférence d'affichage, résumé par l'IA, note, tâche, événement (avocat, administrateur ; droits relus par le service)
        from .lecteur56106 import allowed as allowed56106v
        return allowed56106v(role, method, api)
    if api.startswith('m56107/demo/'):   # 5.6.107 (lot M) : mode Démo (état : tous ; recommencer, quitter, lancer : administrateur)
        from .demo56107 import allowed as allowed56107m
        return allowed56107m(role, method, api)
    if api.startswith('m56106/fraude/'):   # 5.6.106 (lot F) : alerte anti-fraude (avocat, administrateur ; droits et UIDVALIDITY relus par le service) ; réglages : administrateur
        from .fraude56106 import allowed as allowed56106f
        return allowed56106f(role, method, api)
    if api.startswith('m56106/routine/'):   # 5.6.106 (lot O) : routines sur message (avocat, administrateur ; auteur, droits et version relus par le service)
        from .routine_message56106 import allowed as allowed56106o
        return allowed56106o(role, method, api)
    if api.startswith('m56120/autoconfig/'):   # 5.6.120 (lot M) : messagerie par adresse et mot de passe (administrateur seulement)
        from .autoconfig56120 import allowed as allowed56120a
        return allowed56120a(role, method, api)
    if api.startswith('m56120/connexions/'):   # 5.6.120 (lot CX) : agenda Nextcloud (chacun pour soi), assistants Google / Microsoft et mode accompagné (administrateur)
        from .connexions_web56120 import allowed as allowed56120c
        return allowed56120c(role, method, api)
    if api.startswith('m56120/situation/'):   # 5.6.120 (lot AB) : lecture (trois rôles, filtrée par compte) ; écritures : avocat, administrateur (relais, absence, droits et révision relus par le service)
        from .situation_web56120 import allowed as allowed56120ab
        return allowed56120ab(role, method, api)
    if api.startswith('m56120/produire/'):   # 5.6.120 (lot PR) : questions en cartes (tous les rôles du cabinet ; questionnaire, dossier réservé et droits relus par le service)
        from .produire56120 import allowed as allowed56120p
        return allowed56120p(role, method, api)
    if api.startswith('m56120/methodes/'):   # 5.6.120 (lots PV3, PV6) : méthodes du cabinet (administrateur, avocat ; importer, appliquer, abandonner : administrateur ; relecture d’un paquet : droit relu par le service)
        from .methodes56120 import allowed as allowed56120pv
        return allowed56120pv(role, method, api)
    if api.startswith('m56120/mm/'):   # 5.6.120 (lot MM) : missions guidées (trois rôles ; « valider » : avocat et administrateur ; mission, dossier et révision relus par le service)
        from .modeles_mission56120 import allowed as allowed56120mm
        return allowed56120mm(role, method, api)
    if api.startswith('m56121/signature/'):   # 5.6.121 (lot SG) : page « Signature électronique » (trois rôles ; DocuSeal : administrateur ; e-acte : avocat ; droits relus par le service)
        from .signature_page56121 import allowed as allowed56121sg
        return allowed56121sg(role, method, api)
    if api.startswith('m56121/packs/'):   # 5.6.121 (lot PK) : packs de droit (administrateur seulement ; le service refait le contrôle)
        from .packs56121 import allowed as allowed56121pk
        return allowed56121pk(role, method, api)
    if api.startswith('m56121/pi/'):   # 5.6.121 (lot PI) : aperçu et recherche (trois rôles) ; rattacher et échéance (avocat, administrateur ; dossier relu par le service)
        from .pi56121 import allowed as allowed56121pi
        return allowed56121pi(role, method, api)
    if api.startswith('m56121/outils/'):   # 5.6.121 (lots OT et AG) : lecture, plan et propositions (trois rôles ; outils filtrés par les droits) ; confirmer et agents : avocat, administrateur
        from .outils_web56121 import allowed as allowed56121ot
        return allowed56121ot(role, method, api)
    if api.startswith('m56121/osint/'):   # 5.6.121 (lot OS) : recherches ouvertes (aperçu et recherche : trois rôles ; rattacher : avocat, administrateur ; réglages : administrateur ; dossier relu par le service)
        from .recherches_ouvertes56121 import allowed as allowed56121os
        return allowed56121os(role, method, api)
    if api.startswith('m56121/rgpd/'):   # 5.6.121 (lot RG) : avocat et administrateur ; exporter, decider, execution : administrateur (relu par le service)
        from .registre_rgpd56121 import allowed as allowed56121rg
        return allowed56121rg(role, method, api)
    if api.startswith('m56121/vieprivee/'):   # 5.6.121 (lot QL) : chercher (avocat, administrateur) ; reglage, actualiser (administrateur)
        from .vieprivee_ca56121 import allowed as allowed56121ql
        return allowed56121ql(role, method, api)
    if api.startswith('m56121/collab/'):   # 5.6.121 (lot CO) : collaboration interne (trois rôles ; decider, reaffecter : avocat et administrateur ; circuit, reglages : administrateur ; droits, associé, dossiers relus par le service)
        from .collab56121 import allowed as allowed56121co
        return allowed56121co(role, method, api)
    if api.startswith('m56121/cadrage/'):   # 5.6.121 (lot CJ, CJ3) : cadrage de l'IA (administrateur seulement)
        from .cadrage56121 import allowed as allowed56121cj
        return allowed56121cj(role, method, api)
    if api.startswith('m56121/premier/'):   # 5.6.121 (lot PL) : premier écran (lecture et travail fictif : trois rôles ; dossier local, installation, choix du fournisseur : administrateur)
        from .premier56121 import allowed as allowed56121pl
        return allowed56121pl(role, method, api)
    if api.startswith('m56121/moteur-serveur/'):   # 5.6.121 (lot P12, PL6) : réglage de l'IA du serveur pour les postes (administrateur seulement)
        from .moteur_serveur56121 import allowed as allowed56121ms
        return allowed56121ms(role, method, api)
    if api.startswith('m56122/reglages/'):   # 5.6.122 (lot PT3) : recherche de réglages (lecture seule)
        from .reglages56122 import allowed as allowed56122rg
        return allowed56122rg(role, method, api)
    if api.startswith('m56122/droit/'):   # 5.6.122 (lots PT1 et PT4) : aperçu (avocat, administrateur) ; écritures (administrateur)
        from .droit56122 import allowed as allowed56122dr
        return allowed56122dr(role, method, api)
    if api.startswith('m56122/scinde/'):   # 5.6.122 (lot RW2) : vue scindée (trois rôles ; session de son auteur, dossier relus par le service)
        from .vue_scindee56122 import allowed as allowed56122vs
        return allowed56122vs(role, method, api)
    if api.startswith('m56122/distant/'):   # 5.6.122 (AD2) : accès à distance (administrateur)
        from .acces_distance56122 import allowed as allowed56122ad
        return allowed56122ad(role, method, api)
    if api.startswith('m56123/desactivees/'):   # 5.6.123 : « Fonctions désactivées » (administrateur, ou chacun pour ses réglages)
        from .desactivees56123 import allowed as allowed56123des
        return allowed56123des(role, method, api)
    if api.startswith('m56122/socle/'):   # 5.6.122 (AD6) : socle et fonctions activées (administrateur)
        from .socle56122 import allowed as allowed56122soc
        return allowed56122soc(role, method, api)
    if api.startswith('m56124/'):   # 5.6.124 (lots 1 et 2) : chacun ses appels et son pilotage ; arrêt d'urgence (tous) ; levée (administrateur, relu)
        from .assistant_web56124 import allowed as allowed56124as
        return allowed56124as(role, method, api)
    if api.startswith('m56123/chatterbox/'):   # 5.6.123 : serveur Chatterbox de « Ma voix » (administrateur ; démarrer, arrêter : avocat aussi)
        from .chatterbox_poste56123 import allowed as allowed56123cbx
        return allowed56123cbx(role, method, api)
    if api.startswith('m56122/unsloth/'):   # 5.6.122 (lot US) : Unsloth Studio sur le poste (administrateur, POST)
        from .unsloth_poste56122 import allowed as allowed56122us
        return allowed56122us(role, method, api[len('m56122/unsloth/'):])
    if api.startswith('m56122/confidentialite/'):   # 5.6.122 (lot IE) : dérogation sous la responsabilité de l'avocat (avocat et administrateur, POST)
        from .confidentialite56122 import allowed as allowed56122ie
        return allowed56122ie(role, method, api)
    if api.startswith('m56122/apprentissage/'):   # 5.6.122 (HV13) : apprentissage du cabinet (avocat et administrateur, POST)
        from .apprentissage56122 import allowed as allowed56122ap
        return allowed56122ap(role, method, api)
    if api.startswith('m56122/suivi/'):   # 5.6.122 (HV12) : suivi après signature ou jugement (trois rôles, POST ; événement : avocat et administrateur)
        from .suivi56122 import allowed as allowed56122sv
        return allowed56122sv(role, method, api)
    if api.startswith('m56122/conduite/'):   # 5.6.122 (lot HN) : conduite vérifiée (trois rôles, POST ; moteur : administrateur)
        from .conduite56122 import allowed as allowed56122hn
        return allowed56122hn(role, method, api)
    if api.startswith('m56122/negociation/'):   # 5.6.122 (HV11) : mémoire des négociations (trois rôles, POST ; la limite : avocat et administrateur)
        from .negociation56122 import allowed as allowed56122ng
        return allowed56122ng(role, method, api)
    if api.startswith('m56122/continuite/'):   # 5.6.122 (HV10) : reprendre un travail interrompu (trois rôles, POST)
        from .continuite56122 import allowed as allowed56122co
        return allowed56122co(role, method, api)
    if api.startswith('m56122/raisonnement/'):   # 5.6.122 (HV9) : sources contraires examinées (avocat et administrateur, POST)
        from .raisonnement56122 import allowed as allowed56122rz
        return allowed56122rz(role, method, api)
    if api.startswith('m56122/strategie/'):   # 5.6.122 (HV8) : objectif et mandat, demande de pièce (trois rôles, POST ; la limite : avocat et administrateur)
        from .strategie56122 import allowed as allowed56122st
        return allowed56122st(role, method, api)
    if api.startswith('m56122/controle/'):   # 5.6.122 (HV7) : vérifier avant remise (trois rôles, POST)
        from .controle_envoi56122 import allowed as allowed56122ce
        return allowed56122ce(role, method, api)
    if api.startswith('m56135/dictee/'):   # 5.6.135 : mots du dossier pour la dictée (lecture ; dossier relu par le service)
        from .tinyasr135 import allowed as allowed135d
        return allowed135d(role, method, api)
    if api.startswith('m56135/maintien/'):   # 5.6.135 : décision sur une règle grave (avocat et administrateur)
        from .maintien135 import allowed as allowed135m
        return allowed135m(role, method, api)
    if api.startswith('m56134/equipe/'):   # 5.6.134 (lot EQ) : équipe d'agents (trois rôles ; proposer au cabinet : administrateur)
        from .equipe_web134 import allowed as allowed134eq
        return allowed134eq(role, method, api)
    if api.startswith('m56134/mcp/'):   # 5.6.134 (lot MCP) : connecteurs personnels (trois rôles ; proposer au cabinet et réglage : administrateur)
        from .mcp_perso_web134 import allowed as allowed134mcp
        return allowed134mcp(role, method, api)
    if api.startswith('m56134/conduite/'):   # 5.6.134 (lot AZ) : conduite des dossiers (préparer et organiser : trois rôles ; décider : avocat et administrateur ; base : administrateur)
        from .conduite_web134 import allowed as allowed134az
        return allowed134az(role, method, api)
    if api.startswith('m56122/reprise/'):   # 5.6.122 (HV2) : reprise après une nouvelle pièce (trois rôles ; vue en GET, le reste en POST)
        from .reprise56122 import allowed as allowed56122rp
        return allowed56122rp(role, method, api)
    if api.startswith('m56122/adverse/'):   # 5.6.122 (HV1) : relire comme le confrère adverse (trois rôles ; vue en GET, le reste en POST)
        from .relecture_adverse56122 import allowed as allowed56122ra
        return allowed56122ra(role, method, api)
    if api.startswith('m56122/controles/'):   # 5.6.122 (lot CJ5) : contrôles du dossier sans IA (trois rôles, POST ; dossier relu par le service)
        from .controles56122 import allowed as allowed56122c
        return allowed56122c(role, method, api)
    if api.startswith('m56122/actes/'):   # 5.6.122 (lot MT5) : acte sur le modèle validé du cabinet (trois rôles, POST ; aucun effet ; dossier relu par le service)
        from .actes56122 import allowed as allowed56122mt
        return allowed56122mt(role, method, api)
    if api.startswith('m56122/agenda-ia/'):   # 5.6.122 (lot AGD) : proposition d'événement depuis le panneau (trois rôles, POST ; aucun effet ; dossier relu par le service)
        from .agenda_ia56122 import allowed as allowed56122ag
        return allowed56122ag(role, method, api)
    if api.startswith('m56121/rapide/'):   # 5.6.121 (lot RR) : réponse rapide du panneau de l'assistant (trois rôles ; session et dossier relus par le service)
        from .reponse_rapide56121 import allowed as allowed56121rr
        return allowed56121rr(role, method, api)
    if api.startswith('m56121/mc/'):   # 5.6.121 (lot MC) : modèles du cabinet comme cadre de l'IA (lectures : trois rôles ; import et décision : avocat et administrateur, droit « Valider un modèle » relu par le service)
        from .modeles_cadre56121 import allowed as allowed56121mc
        return allowed56121mc(role, method, api)
    if api.startswith('m56121/pec/'):   # 5.6.121 (lot PC) : « Prendre en charge » (trois rôles ; cible, travail, dossier et droit « déposer » relus par le service)
        from .prise_en_charge56121 import allowed as allowed56121pc
        return allowed56121pc(role, method, api)
    if api.startswith('m56121/redaction/'):   # 5.6.121 (lot RD) : rédaction en direct (avocat et administrateur ; session du compte relue par le service)
        from .redaction56121 import allowed as allowed56121rd
        return allowed56121rd(role, method, api)
    if api.startswith('m56120/espace/'):   # 5.6.120 (lot EC) : espace client (lectures : trois rôles ; publier, inviter, envoyer, révoquer : avocat et administrateur ; réglages : administrateur ; aucun rôle client ici)
        from .espace_client56120 import allowed as allowed56120ec
        return allowed56120ec(role, method, api)
    if api.startswith('m56120/messagerie/'):   # 5.6.120 (lot S2) : messagerie Microsoft sans mot de passe (administrateur seulement)
        from .messagerie_microsoft_web56120 import allowed as allowed56120m
        return allowed56120m(role, method, api)
    if api.startswith('m56120/qb/'):   # 5.6.120 (lot QB) : lectures (trois rôles) ; confirmer une date, retirer une ordonnance, revenir en arrière, conflits, cloisonnement, informations sensibles : avocat et administrateur
        from .quebec_web56120 import allowed as allowed56120qb
        return allowed56120qb(role, method, api)
    if api.startswith('m56120/loi25/'):   # 5.6.120 (lot QD, Q7) : Loi 25 (lectures : avocat, administrateur ; évaluation : avocat, administrateur ; registres : administrateur)
        from .loi25_56120 import allowed as allowed56120l25
        return allowed56120l25(role, method, api)
    if api.startswith('m56120/sources-qc/'):   # 5.6.120 (lot QD, Q5) : sources du Québec et du Canada (état et références : trois rôles ; clé CanLII : administrateur)
        from .sources_qc56120 import allowed as allowed56120sqc
        return allowed56120sqc(role, method, api)
    if api.startswith('m56120/registres-qc/'):   # 5.6.120 (lot QD, Q6) : registres des entreprises (lecture : trois rôles ; constat : avocat, administrateur)
        from .registres_qc56120 import allowed as allowed56120rqc
        return allowed56120rqc(role, method, api)
    if api.startswith('m56120/standard/'):   # 5.6.120 (lot ST) : standard — lecture (trois rôles) ; fiches et appels programmés (trois rôles) ; décisions, simulateur (avocat, administrateur) ; conservation et réglages (administrateur)
        from .standard_web56120 import allowed as allowed56120st
        return allowed56120st(role, method, api)
    if api.startswith('m56120/juridiction/'):   # 5.6.120 (lot QA) : droit applicable — profil (trois rôles), aperçu et cabinet (administrateur), dossier (avocat, administrateur)
        from .juridiction56120 import allowed as allowed56120j
        return allowed56120j(role, method, api)
    if api.startswith('m56106/avocatfr/'):   # 5.6.106 (lot P) : adresse @avocat.fr (tester, enregistrer ; administrateur seulement)
        from .avocatfr56106 import allowed as allowed56106p
        return allowed56106p(role, method, api)
    if api.startswith('m56103/assistant/'):   # 5.6.103 (lot G) : passer / reprendre ses propres étapes facultatives (tous les rôles)
        from .assistant56103 import allowed as allowed56103a
        return allowed56103a(role, method, api)
    if api.startswith('m56113/ordalie/'):   # 5.6.113 (lot 12) : Ordalie (trois rôles ; réglages : administrateur ; dossier et demande relus par le service)
        from .ordalie56113 import allowed as allowed56113o
        return allowed56113o(role, method, api)
    if api.startswith('m56113/notes/'):   # 5.6.113 (lot 8) : notes d'Aujourd'hui (trois rôles ; note, dossier et droits relus par le service)
        from .notes56113 import allowed as allowed56113n
        return allowed56113n(role, method, api)
    if api.startswith('m56103/tableau/'):   # 5.6.103 (lot T) : tableau blanc de la messagerie (tous les rôles ; discussion et droits relus par le service)
        from .tableau56103 import allowed as allowed56103t
        return allowed56103t(role, method, api)
    if api.startswith('m56127/wab/'):   # 5.6.127 (lot WA, voie 2) : lecture (administrateur, avocat, assistant), envoi (administrateur, avocat)
        from .whatsapp_business56127 import allowed as allowed56127wab
        return allowed56127wab(role, method, api)
    if api.startswith(('m56127/smime/', 'm56127/sieve/', 'm56127/chrono/')):   # 5.6.127 (lot MC) : S/MIME et Sieve (administrateur, avocat), chronomètre (+ assistant)
        from . import smime56127, sieve56127, chrono_diligences56127
        module = smime56127 if api.startswith('m56127/smime/') else sieve56127 if api.startswith('m56127/sieve/') else chrono_diligences56127
        return module.allowed(role, method, api)
    if api.startswith('m56127/objectifs/'):   # 5.6.127 (lot MO) : mesures sur des dossiers fictifs (administrateur, avocat)
        from .objectifs56127 import allowed as allowed56127mo
        return allowed56127mo(role, method, api)
    if api.startswith('m56127/qualification/'):   # 5.6.127 (lot QF) : résultat d'un essai réel (administrateur seulement)
        from .qualification_reelle56127 import allowed as allowed56127qf
        return allowed56127qf(role, method, api)
    if api.startswith('m56127/rattachement/'):   # 5.6.127 (lot RC) : rattacher un courriel à son dossier (administrateur, avocat, assistant ; droits relus par le registre)
        from .rattachement56127 import allowed as allowed56127rc
        return allowed56127rc(role, method, api)
    if api.startswith('m56127/fiche-condensee/'):   # 5.6.127 (lot FC) : corrections de la fiche condensée (administrateur, avocat ; dossier relu par le service)
        from .fiche_condensee56127 import allowed as allowed56127fc
        return allowed56127fc(role, method, api)
    if api.startswith('m56134/intelligence/'):   # 5.6.134 (J134-14) : mode de travail de l'IA (administrateur)
        from .intelligence134 import allowed as allowed134i
        return allowed134i(role, method, api)
    if api.startswith('m56127/repartiteur/'):   # 5.6.127 (lot RP) : « Ce que fait l'IA » (lecture : administrateur, avocat, assistant ; réglages : administrateur)
        from .repartiteur56127 import allowed as allowed56127rp
        return allowed56127rp(role, method, api)
    if api.startswith('m56127/whatsapp/'):   # 5.6.127 (lot WA) : import WhatsApp (administrateur, avocat, assistant ; dossier et droits relus par le service)
        from .whatsapp_import56127 import allowed as allowed56127w
        return allowed56127w(role, method, api)
    if api.startswith('m56108/fichiers-dossier/'):   # 5.6.108 (lot F) : onglet Fichiers du dossier (administrateur, avocat, assistant ; dossier, fichier et version relus par le service)
        from .pdf_formulaire56108 import allowed as allowed56108f
        return allowed56108f(role, method, api)
    if api.startswith('m56108/editeur/'):   # 5.6.108 (lot W) : éditeur intégré et Word du poste (administrateur, avocat, assistant ; réglage : administrateur ; séance et droits relus par le service)
        from .wordcraft56108 import allowed as allowed56108w
        return allowed56108w(role, method, api)
    if api.startswith('m56103/fichiers/'):   # 5.6.103 (lot F) : page « Fichiers » (tous les rôles ; réglages du poste : administrateur et avocat ; droits et chemins relus par le service)
        from .fichiers_web56103 import allowed as allowed56103f
        return allowed56103f(role, method, api)
    if api.startswith('m56108/sync/'):   # 5.6.108 (lot S) : synchronisation des postes (état : tous ; parcours et réglages : administrateur ; partage et conflits : avocat)
        from .sync56108_web import allowed as allowed56108s
        return allowed56108s(role, method, api)
    if api.startswith('m56103/liaison/'):   # 5.6.103 (lot L) : liaison entre postes (présence et pièce jointe : tous ; le reste : administrateur)
        from .liaison_web56103 import allowed as allowed56103l
        return allowed56103l(role, method, api)
    if api.startswith('m56103/gmail/'):   # 5.6.103 (lot G) : Gmail simple, réglage du cabinet (administrateur seulement : refusé ici aux autres)
        from .gmail_simple56103 import allowed as allowed56103g
        return allowed56103g(role, method, api)
    if api.startswith('m56103/microsoft/'):   # 5.6.103 (lot M) : son propre compte Microsoft et ses brouillons Outlook (tous les rôles ; objet et version relus par le service)
        from .microsoft_web56103 import allowed as allowed56103m
        return allowed56103m(role, method, api)
    if api.startswith('m56100/relecture'):   # 5.6.100 (lot B) : décisions de relecture (liste fermée ; droit « déposer » et objet contrôlés par le service)
        from .relecture56100 import autoriser_route as allowed56100b
        return allowed56100b(role, method, api)
    if api.startswith('m56100/ia/'):   # 5.6.100 (lot G) : décision sur une note IA (valideurs ; le service relit droits, révision et clé)
        from .delta56100 import allowed as allowed56100g
        return allowed56100g(role, method, api[len('m56100/'):])
    if api.startswith('m56101/securite/'):   # 5.6.101 (lot S) : veille de sécurité du serveur (administrateur seulement, liste fermée)
        from .securite_web56101 import allowed as allowed56101s
        return allowed56101s(role, method, api)
    if api.startswith('m56101/chrono/'):   # 5.6.101 (lot M) : mesure du temps (réglage, mesure, suppression), chaque compte pour lui seul
        from .chrono56101 import allowed as allowed56101m
        return allowed56101m(role, api[len('m56101/chrono/'):])
    if api == 'm56101/usage' or api.startswith('m56101/usage/'):   # 5.6.101 (lot F, F05) : ouverture d'une fonction (tous) ; réglage et effacement du compteur (administrateur)
        from .usage56101 import autoriser_route as allowed56101f
        return allowed56101f(role, method, api)
    if api.startswith('m56100f/'):   # 5.6.100 (lot F) : présentation de l'interface (cabinet : administrateur ; son compte : tous)
        from .reactivite56100 import allowed as allowed56100f
        return allowed56100f(role, api[len('m56100f/'):])
    if api.startswith('m5688s/'):   # 5.6.88 : son propre compte (tous) ; journal, réglages et réinitialisations (administrateur)
        from .securite5688 import allowed as allowed5688s
        return allowed5688s(role, api[len('m5688s/'):])
    if api.startswith('m5689/'):   # 5.6.89 : chaque domaine décide de ses routes, inconnu refusé
        from .web5689 import allowed as allowed5689
        return allowed5689(role, api[len('m5689/'):])
    if api.startswith('m5688/'):   # 5.6.88 : fiche, veille, page personnelle, note commune, mémoire (tous) ; réglage de la mémoire (administrateur)
        from .web5688 import allowed as allowed5688
        return allowed5688(role, api[len('m5688/'):])
    if api.startswith('m5676/'):   # 5.6.76 : opportunités (tous) ; « Gagné » et réglage de la détection contrôlés par le service
        return True
    if api.startswith('m5675/'):   # 5.6.75 : ses propres connexions Claude (tous) ; réglages du connecteur (administrateur)
        return api in ('m5675/retirer', 'm5675/pseudonymiser')
    if api.startswith('m5673/'):   # 5.6.73 : navigateur supervisé (avocat, assistant) ; sites autorisés (avocat)
        from .web5673 import allowed as allowed5673
        return allowed5673(role, api[len('m5673/'):])
    if api == 'm5672/ia/tester':   # 5.6.72 : test du modèle local (lecture de sa version), tous les rôles
        return True
    if api.startswith('m5671/'):   # 5.6.71 : réponses préparées (tous) ; réglage « sans dossier » (administrateur)
        from .web5671 import allowed as allowed5671
        return allowed5671(role, api[len('m5671/'):])
    if api.startswith('m5670/'):   # 5.6.70 : traitement par lot, visio (tous) ; facturation électronique (avocat, administrateur) ; sécurité (administrateur)
        from .web5670 import allowed as allowed5670
        return allowed5670(role, api[len('m5670/'):])
    if api.startswith('m5668/'):   # 5.6.68 : exclure un dossier (avocat, administrateur) ; plafond IA (administrateur)
        from .web5668 import allowed as allowed5668
        return allowed5668(role, api[len('m5668/'):])
    if api.startswith('m5667/'):   # 5.6.67 : corrections (avocat, administrateur) ; modèles et banc (administrateur)
        from .web5667 import allowed as allowed5667
        return allowed5667(role, api[len('m5667/'):])
    if api.startswith('m5662/'):   # 5.6.62 : connexion ChatGPT (administrateur)
        from .web5662 import allowed as allowed5662
        return allowed5662(role, api[len('m5662/'):])
    if api.startswith('m5661/'):   # 5.6.61 : mise à jour signée (administrateur)
        from .web5661 import allowed as allowed5661
        return allowed5661(role, api[len('m5661/'):])
    if api.startswith('m5660/'):   # 5.6.60 : actions du diagnostic de la file
        from .web5660 import allowed as allowed5660
        return allowed5660(role, api[len('m5660/'):])
    if api.startswith('m5659/'):   # 5.6.59 : savoir-faire du cabinet et sécurité de l'IA
        from .web5659 import allowed as allowed5659
        return allowed5659(role, api[len('m5659/'):])
    if api.startswith('m5657/'):   # 5.6.57 : parcours (brouillons automatiques, contacts, préparations, pièces, suivi, diligences)
        from .web5657 import allowed as allowed5657
        return allowed5657(role, api[len('m5657/'):])
    if api.startswith('m5653/'):   # 5.6.53 : facturation et honoraires (lecture : tous ; écritures : avocat, administrateur ou droit « facturation »)
        from .web5653 import allowed as allowed5653
        return allowed5653(role, api[len('m5653/'):])
    if api.startswith('m5652/'):   # 5.6.52 : routines (création et modification : avocat, administrateur) ; connexions API
        from .web5652 import allowed as allowed5652
        return allowed5652(role, api[len('m5652/'):])
    if api.startswith('m5651/'):   # 5.6.51 : page Dossier refondue (classement pour tous ; décisions pour avocat et administrateur)
        from .web5651 import allowed as allowed5651
        return allowed5651(role, api[len('m5651/'):])
    if api.startswith('m5650/'):   # 5.6.50 : messagerie interne (tous) ; droits et dossiers réservés (administrateur)
        from .web5650 import allowed as allowed5650
        return allowed5650(role, api[len('m5650/'):])
    if api.startswith('m5644/'):   # 5.6.44 : corrections de l'avocat dans la page du dossier
        from .web5644 import allowed as allowed5644
        return allowed5644(role, api[len('m5644/'):])
    if api.startswith('m5643/'):   # 5.6.43 : conservation des courriels et des pièces jointes
        from .web5643 import allowed as allowed5643
        return allowed5643(role, api[len('m5643/'):])
    if api.startswith('m5636/'):   # 5.6.36 : contacts, initiatives, pièces, outils IA, corporate, relances, complément Word
        from .web5636 import allowed as allowed5636
        return allowed5636(role, api[len('m5636/'):])
    if role == 'avocat' and api.startswith('m5632/'):
        from .web5632 import LAWYER_ROUTES   # 5.6.32 : travail de l'avocat (contrôle, veille personnelle, compétences, procédure)
        return 'm5632/' + api[len('m5632/'):] in LAWYER_ROUTES                        # 5.6.31 (LG01, GI36) : chaque membre choisit la langue de SON interface
    if role == 'avocat':
        from .permissions567 import WORK_API, WORK_ACTIONS
        if api:
            return api in WORK_API or api == 'm567/speech'
        if path == '/action':
            return action in WORK_ACTIONS and not action.startswith(('save_update_', 'save_live', 'save_external_', 'save_local_'))
        return path in ('/assistant/attachment', '/dictation', '/documents/edit')
    if role == 'assistant':
        if api:
            from .permissions567 import WORK_API
            return (api in WORK_API and api.startswith(ASSISTANT_API)) or api in ('m567/mission/create', 'm567/mission/control', 'm567/profile', 'm567/speech', 'm567/auto', 'm568/voice/turn', 'm568/speech', 'm568/speech/preview', 'm567/forcages/automatique')   # 5.6.115 (C3) : m567/auto ; 5.6.119 (lot E3) : « Revenir au choix automatique »
        if path == '/action':
            return action in ASSISTANT_ACTIONS
        return path in ASSISTANT_PATHS
    return False


def normalize(path):
    """Chemin sans « // » (barre finale conservée) ; None pour un chemin ambigu (« .. », « . », antislash, caractères de contrôle)."""
    path = str(path or '/')
    if '\\' in path or any(ord(c) < 32 for c in path):
        return None
    parts = [p for p in path.split('/') if p]
    if any(p in ('.', '..') for p in parts):
        return None
    return '/' + '/'.join(parts) + ('/' if parts and path.endswith('/') else '')


# 5.6.37 (audit F01) : seuls en-têtes X-AxiorHub-* transmis depuis l'extérieur, et seulement vers /integration/v1/ (signés).
SIGNED_TRANSPORT = ('HTTP_X_AXIORHUB_CONTEXT', 'HTTP_X_AXIORHUB_KEY')

class _Passthrough:
    """Réponse transmise au fil de l'eau (flux SSE, fichiers) : jamais mise en mémoire, fermée proprement."""

    def __init__(self, first, rest, result):
        self.first, self.rest, self.result = first, rest, result

    def __iter__(self):
        if self.first:
            yield self.first
        for chunk in self.rest:
            yield chunk

    def close(self):
        close = getattr(self.result, 'close', None)
        if close:
            close()


class StandaloneAuth:
    @property
    def db(self):
        """Une connexion par thread WSGI : aucune transaction partagée entre deux comptes."""
        if not hasattr(self._connections, 'db'):
            self._connections.db = sqlite3.connect(self.state / 'users.sqlite3', timeout=15)
            self._connections.db.row_factory = sqlite3.Row
        return self._connections.db

    def __init__(self, app, state_dir, public_url):
        self.app = app
        self.state = Path(state_dir)
        self.public_url = public_url.rstrip('/')
        self.state.mkdir(parents=True, exist_ok=True, mode=0o700)
        self._connections = threading.local()
        self.db.executescript('''CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,
          password_hash TEXT,salt TEXT,active INTEGER,created TEXT);
          CREATE TABLE IF NOT EXISTS reset_tokens(token_hash TEXT PRIMARY KEY,user_id INTEGER,expires TEXT,used INTEGER);''')
        cols = {r[1] for r in self.db.execute('PRAGMA table_info(users)')}
        from .totp5688 import SCHEMA as _mfa_schema
        from .jetons5688 import SCHEMA as _jetons_schema
        self.db.executescript(_mfa_schema + _jetons_schema)   # 5.6.88 : double authentification et jetons d'API, dans la base des comptes
        for name, sql in (('authz', 'ALTER TABLE users ADD COLUMN authz INTEGER NOT NULL DEFAULT 1'),   # 5.6.37 (audit F02)
                          ('role', "ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'avocat'"),
                          ('name', "ALTER TABLE users ADD COLUMN name TEXT NOT NULL DEFAULT ''"),
                          ('last_login', "ALTER TABLE users ADD COLUMN last_login TEXT NOT NULL DEFAULT ''"),
                          ('must_change', 'ALTER TABLE users ADD COLUMN must_change INTEGER NOT NULL DEFAULT 0')):
            if name not in cols:
                self.db.execute(sql)
        # Installations antérieures : le premier compte devient administrateur s'il n'y en a aucun.
        if not self.db.execute("SELECT 1 FROM users WHERE role='administrateur' AND active=1").fetchone():
            first = self.db.execute('SELECT id FROM users WHERE active=1 ORDER BY id LIMIT 1').fetchone()
            if first:
                self.db.execute("UPDATE users SET role='administrateur' WHERE id=?", (first['id'],))
        self.db.execute('CREATE TABLE IF NOT EXISTS account_log(id INTEGER PRIMARY KEY, at TEXT, actor TEXT, event TEXT, target TEXT)')
        # 5.6.3 : sessions enregistrées sur le serveur (déconnexion et révocation réelles) ; tentatives de connexion limitées.
        self.db.executescript('''CREATE TABLE IF NOT EXISTS sessions(token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL, created TEXT NOT NULL,
            expires TEXT NOT NULL);
          CREATE INDEX IF NOT EXISTS sessions_user ON sessions(user_id);
          CREATE TABLE IF NOT EXISTS login_attempts(id INTEGER PRIMARY KEY, scope TEXT NOT NULL, at REAL NOT NULL);
          CREATE INDEX IF NOT EXISTS login_attempts_scope ON login_attempts(scope, at);''')
        if 'mfa' not in {r[1] for r in self.db.execute('PRAGMA table_info(sessions)')}:   # 5.6.88 : génération à laquelle le code a été donné
            self.db.execute('ALTER TABLE sessions ADD COLUMN mfa INTEGER NOT NULL DEFAULT 0')
        self.db.commit()
        for target, mode in ((self.state, 0o700), (self.state / 'users.sqlite3', 0o600)):
            try:
                os.chmod(target, mode)
            except OSError:
                pass
        key = self.state / 'session.key'
        try:
            with key.open('xb') as stream:
                os.chmod(key, 0o600)
                stream.write(secrets.token_bytes(32))
        except FileExistsError:
            pass
        self.key = key.read_bytes()
        self.bootstrap = self.state / 'bootstrap-token'
        if not self.db.execute('SELECT 1 FROM users').fetchone():
            try:
                with self.bootstrap.open('x') as stream:
                    os.chmod(self.bootstrap, 0o600)
                    stream.write(secrets.token_urlsafe(32))
            except FileExistsError:
                pass

    # ------------------------------------------------------------------ outils
    def _hash(self, password, salt):
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

    def _session(self, user_id, mfa=0):
        """Nouvelle session : jeton aléatoire remis au navigateur, seule son empreinte est conservée (révocable à tout moment).
        5.6.88 : ``mfa`` : génération de la double authentification à laquelle le code vient d'être donné."""
        token = secrets.token_urlsafe(32)
        now = _now()
        self.db.execute('DELETE FROM sessions WHERE expires<?', (now.isoformat(),))
        self.db.execute('INSERT INTO sessions(token_hash,user_id,created,expires,mfa) VALUES (?,?,?,?,?)',
                        (hashlib.sha256(token.encode()).hexdigest(), int(user_id), now.isoformat(), (now + timedelta(hours=SESSION_HOURS)).isoformat(), int(mfa or 0)))
        self.db.commit()
        return token

    def _revoke(self, user_id, keep=''):
        self.db.execute('DELETE FROM sessions WHERE user_id=? AND token_hash<>?', (int(user_id), keep or ''))
        self.db.commit()

    @staticmethod
    def _cookie(env):
        for part in env.get('HTTP_COOKIE', '').split(';'):
            if '=' in part:
                k, v = part.strip().split('=', 1)
                if k == 'axiorhub_session':
                    return v
        return ''

    def _csrf(self, user):
        # Lié à la session : un jeton de formulaire ne survit pas à la déconnexion.
        return hmac.new(self.key, ('csrf-comptes:%s:%s' % (user['id'], user.get('session', ''))).encode(), hashlib.sha256).hexdigest()[:40]

    def _user(self, env):
        token = self._cookie(env)
        if not token or len(token) > 200:
            return None
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = self.db.execute('SELECT u.*, s.mfa AS session_mfa FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.active=1',
                              (token_hash, _now().isoformat())).fetchone()
        if not row:
            return None
        from . import totp5688   # 5.6.88 : session ouverte sans le code à la génération en cours : fermée
        state = totp5688.verdict(self.db, row['email'], row['session_mfa'])
        if state == 'refus':
            return None
        user = dict(row)
        user['session'] = token_hash
        user['activation_2fa'] = state == 'activation'
        return user

    def _client(self, env):
        from .garde5670 import client_ip   # 5.6.70 : adresse réelle derrière le proxy (X-Forwarded-For d'un proxy de confiance)
        return client_ip(env)

    def _garde(self):
        """5.6.70 : garde des accès (une par thread, comme la base des comptes)."""
        if getattr(self._connections, 'garde', None) is None or self._connections.garde.db is not self.db:
            from .garde5670 import Garde
            self._connections.garde = Garde(self.db, self.state)
        return self._connections.garde

    def _limited(self, scope, kind):
        count, window = LOGIN_LIMITS[kind]
        since = time.time() - window
        self.db.execute('DELETE FROM login_attempts WHERE at<?', (time.time() - 86400,))
        return self.db.execute('SELECT COUNT(*) FROM login_attempts WHERE scope=? AND at>=?', (scope, since)).fetchone()[0] >= count

    def _attempt(self, *scopes):
        for scope in scopes:
            self.db.execute('INSERT INTO login_attempts(scope, at) VALUES (?,?)', (scope, time.time()))
        self.db.commit()

    def _form(self, env, limit=20000):
        length = int(env.get('CONTENT_LENGTH', '0') or 0)
        if not 0 < length <= limit:
            return {}
        return {k: v[0] for k, v in parse_qs(env['wsgi.input'].read(length).decode(), max_num_fields=60).items()}

    def _page(self, title, body, wide=False):
        return ('<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'
                + escape(title) + ' · AxiorHub Pilote</title><link rel="icon" type="image/png" href="/static/axiorhub-icon.png"><style>'
                'body{margin:0;background:#f3f5f8;color:#151922;font:16px system-ui,sans-serif;display:grid;place-items:center;min-height:100vh}'
                '.box{width:min(%s,calc(100%% - 32px));background:#fff;border:1px solid #dbe4f0;border-radius:18px;padding:28px;box-shadow:0 18px 50px #0f172a1a;margin:24px 0}'
                '.brand{display:flex;align-items:center;gap:12px;font-size:1.4rem;font-weight:800}.brand img{width:44px;height:44px}'
                'label{display:block;margin:14px 0 6px;font-weight:650}input,select{box-sizing:border-box;width:100%%;padding:11px;border:1px solid #b8c7dc;border-radius:10px;font:inherit;background:#fff}'
                'button,.btn{display:inline-block;margin-top:16px;padding:11px 16px;border:0;border-radius:10px;background:#1d4ed8;color:#fff;font-weight:700;font:inherit;cursor:pointer;text-decoration:none}'
                '.ghost{background:#fff;color:#1d4ed8;border:1px solid #1d4ed8}a{color:#1d4ed8}.links{display:flex;justify-content:space-between;margin-top:18px;font-size:.9rem}'
                '.notice{background:#eff6ff;padding:11px;border-radius:10px}.warn{background:#fff7ed;padding:11px;border-radius:10px}.ok{background:#ecfdf3;padding:11px;border-radius:10px}'
                'table{width:100%%;border-collapse:collapse;font-size:.92rem}th,td{text-align:left;border-bottom:1px solid #e5e9f0;padding:8px 6px;vertical-align:top}'
                'fieldset{border:1px solid #dbe4f0;border-radius:12px;margin:16px 0;padding:12px 16px}legend{font-weight:750;padding:0 6px}'
                '.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:0 16px}.inline{display:flex;gap:8px;flex-wrap:wrap;align-items:end}'
                '.inline select,.inline input{width:auto}.muted{color:#556070;font-size:.9rem}footer{margin-top:20px;font-size:.8rem;color:#556070}</style></head>'
                '<body><main class="box"><div class="brand"><img src="/static/axiorhub-icon.png" alt=""><span>AxiorHub Pilote</span></div><h1>%s</h1>%s'
                '<footer>AxiorHub Pilote — logiciel libre (AGPL-3.0) créé par Timo RAINIO. <a href="/a-propos">À propos</a></footer></main></body></html>') % (
            '980px' if wide else '440px', escape(title), body)

    def _respond(self, start, status, body, headers=None, kind='text/html; charset=utf-8'):
        raw = body.encode()
        start(status, [('Content-Type', kind), ('Content-Length', str(len(raw))), ('Cache-Control', 'no-store'), ('X-Content-Type-Options', 'nosniff'),
                       ('Referrer-Policy', 'no-referrer'), ('X-Frame-Options', 'DENY'),
                       ('Content-Security-Policy', "default-src 'none'; img-src 'self'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'")]
              + (headers or []))
        return [raw]

    def _log(self, actor, event, target=''):
        self.db.execute('INSERT INTO account_log(at,actor,event,target) VALUES(?,?,?,?)', (_now().isoformat(), actor, event, target))
        self.db.commit()

    def _send_reset(self, email, token):
        from .common import read_secret
        try:
            complet=json.loads(Path(self.app.config_path).read_text(encoding='utf-8'))
            cfg=complet.get('smtp',{})
        except (OSError,AttributeError,ValueError):complet,cfg={},{}
        configured=bool(cfg.get('enabled'))
        host = cfg.get('host','') if configured else os.environ.get('AXIORHUB_SMTP_HOST', '')
        if not host:
            return False
        message = EmailMessage()
        message['Subject'] = 'Réinitialisation de votre accès AxiorHub'
        message['From'] = cfg.get('from_address') if configured else os.environ.get('AXIORHUB_SMTP_FROM', 'no-reply@example.com')
        message['To'] = email
        message.set_content('Ouvrez ce lien pendant 30 minutes : ' + self.public_url + '/reset-password?token=' + token)
        secure=cfg.get('security','starttls') if configured else ('starttls' if os.environ.get('AXIORHUB_SMTP_STARTTLS','true').lower()=='true' else 'ssl')
        smtp_class=smtplib.SMTP_SSL if secure=='ssl' else smtplib.SMTP
        with smtp_class(host, int(cfg.get('port',587) if configured else os.environ.get('AXIORHUB_SMTP_PORT', '587')), timeout=20) as smtp:
            if secure=='starttls':
                smtp.starttls()
            username=cfg.get('username','') if configured else os.environ.get('AXIORHUB_SMTP_USERNAME','')
            from .messagerie_microsoft56120 import mode_auth as _mode120, boite as _boite120, authentifier_smtp as _auth120
            if configured and _mode120(complet.get('mail')) == 'microsoft':   # 5.6.120 (lot S2) : jeton Microsoft de la boîte (XOAUTH2), aucun mot de passe
                _auth120(smtp, {**cfg, 'authentification': 'microsoft', '_state_dir': str(complet.get('state_dir') or ''), '_boite': _boite120(complet)})
            elif username:
                password=read_secret(cfg['password_file']) if configured else os.environ.get('AXIORHUB_SMTP_PASSWORD','')
                smtp.login(username,password)
            smtp.send_message(message)
        return True

    def _same_origin(self, env):
        origin = env.get('HTTP_ORIGIN', '')
        return not origin or origin.rstrip('/') == self.public_url

    def _installed(self):
        try:
            cfg = json.loads(Path(self.app.config_path).read_text(encoding='utf-8'))
            return bool((cfg.get('installation') or {}).get('done'))
        except (OSError, ValueError, AttributeError):
            return True                       # configuration illisible : ne bloque pas l'accès (diagnostic possible)

    # ------------------------------------------------------------------ comptes
    def accounts_page(self, env, start, user):
        msg = ''
        if env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            if not self._same_origin(env) or not hmac.compare_digest(form.get('csrf', ''), self._csrf(user)):
                return self._respond(start, '400 Bad Request', self._page('Comptes', '<p class="warn">Formulaire expiré : rechargez la page.</p>'))
            msg = self._account_action(user, form)
        rows = self.db.execute('SELECT * FROM users ORDER BY active DESC, role, email').fetchall()
        csrf = escape(self._csrf(user), quote=True)
        role_options = lambda current: ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == current else '', escape(v)) for k, v in ROLES.items())
        lines = ''
        for r in rows:
            me = r['id'] == user['id']
            lines += ('<tr><td><strong>%s</strong><br><span class="muted">%s</span></td><td>%s</td><td>%s</td><td>%s</td><td>'
                      '<form method="post" class="inline"><input type="hidden" name="csrf" value="%s"><input type="hidden" name="id" value="%d">'
                      '<select name="role" aria-label="Rôle">%s</select><button name="op" value="role" class="ghost">Changer le rôle</button>'
                      '<button name="op" value="%s" class="ghost">%s</button><button name="op" value="reset" class="ghost">Nouveau mot de passe</button></form></td></tr>') % (
                escape(r['name'] or '—'), escape(r['email']), escape(ROLES.get(r['role'], r['role'])), 'actif' if r['active'] else '<strong>inactif</strong>',
                escape((r['last_login'] or '')[:16].replace('T', ' ') or 'jamais'), csrf, r['id'], role_options(r['role']),
                'disable' if r['active'] else 'enable', 'Désactiver' if r['active'] else 'Activer') if not me else (
                '<tr><td><strong>%s</strong><br><span class="muted">%s</span></td><td>%s</td><td>actif</td><td>%s</td><td class="muted">votre compte</td></tr>') % (
                escape(r['name'] or '—'), escape(r['email']), escape(ROLES.get(r['role'], r['role'])), escape((r['last_login'] or '')[:16].replace('T', ' ')))
        body = (msg + '<p class="muted">Un serveur = un cabinet. Chaque membre a son propre compte ; les données ne sont partagées avec aucune autre installation.</p>'
                '<table><thead><tr><th>Personne</th><th>Rôle</th><th>État</th><th>Dernière connexion</th><th>Actions</th></tr></thead><tbody>%s</tbody></table>'
                '<fieldset><legend>Ajouter un membre du cabinet</legend><form method="post"><input type="hidden" name="csrf" value="%s"><div class="grid">'
                '<label>Nom<input name="name" maxlength="80" required></label><label>Adresse électronique<input name="email" type="email" required></label>'
                '<label>Rôle<select name="role">%s</select></label></div><button name="op" value="create">Créer le compte</button></form>'
                '<p class="muted">Un mot de passe provisoire est affiché une seule fois ; la personne le change à sa première connexion.</p></fieldset>'
                '<ul class="muted"><li><strong>Administrateur</strong> : tout, y compris installation, paramètres, IA et comptes.</li>'
                '<li><strong>Avocat</strong> : tout le travail (instructions, relecture et validation, documents, style), sans les réglages techniques.</li>'
                '<li><strong>Assistant(e)</strong> : consultation, instructions à l’agent, agenda et tâches, bordereaux ; ne valide ni ne dépose rien.</li></ul>'
                '<p><a href="/">← Retour</a> · <a href="/logout">Se déconnecter</a></p>') % (lines, csrf, role_options('avocat'))
        return self._respond(start, '200 OK', self._page('Comptes du cabinet', body, wide=True))

    def access_page(self, env, start, user):
        """5.6.70 : « Sécurité des accès » — adresses bloquées, indices des dernières 24 heures, adresses de confiance."""
        from .garde5670 import REASONS, when
        import ipaddress
        garde, msg = self._garde(), ''
        if env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            if not self._same_origin(env) or not hmac.compare_digest(form.get('csrf', ''), self._csrf(user)):
                return self._respond(start, '400 Bad Request', self._page('Sécurité des accès', '<p class="warn">Formulaire expiré : rechargez la page.</p>'))
            ip, op = form.get('ip', '').strip()[:64], form.get('op', '')
            try:
                ipaddress.ip_address(ip)
            except ValueError:
                msg = '<p class="warn">Adresse invalide.</p>'
            else:
                if op == 'lever':
                    garde.lift(ip, user['email'])
                    msg = '<p class="ok">Blocage levé pour %s.</p>' % escape(ip)
                elif op == 'confiance':
                    garde.allow(ip, form.get('note', ''), user['email'])
                    msg = '<p class="ok">%s ajoutée aux adresses de confiance (jamais bloquée).</p>' % escape(ip)
                elif op == 'retirer':
                    garde.disallow(ip)
                    msg = '<p class="ok">%s retirée des adresses de confiance.</p>' % escape(ip)
                elif op == 'bloquer':
                    garde.ban(ip, 'manuel', user['email'], seconds=86400)
                    msg = '<p class="ok">%s bloquée 24 heures.</p>' % escape(ip)
                self._log(user['email'], 'securite_acces_' + op, ip)
        csrf = escape(self._csrf(user), quote=True)
        mk = lambda ip, op, label: ('<form method="post" class="inline"><input type="hidden" name="csrf" value="%s"><input type="hidden" name="ip" value="%s">'
                                    '<button name="op" value="%s" class="ghost">%s</button></form>') % (csrf, escape(ip, quote=True), op, label)
        bans = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            escape(b['ip']), escape(REASONS.get(b['reason'], b['reason'])), when(b['since']), when(b['until']), mk(b['ip'], 'lever', 'Lever le blocage'))
            for b in garde.active())
        recent = ''.join('<tr><td>%s</td><td>%s</td><td>%d</td><td>%s</td><td>%s</td></tr>' % (
            escape(r['ip']), 'Sondes' if r['kind'] == 'sonde' else 'Échecs de connexion', r['n'], when(r['last']), mk(r['ip'], 'bloquer', 'Bloquer 24 h'))
            for r in garde.recent())
        allowed = ''.join('<tr><td>%s</td><td>%s</td><td>%s</td></tr>' % (escape(a['ip']), escape(a['note'] or '—'), mk(a['ip'], 'retirer', 'Retirer'))
                          for a in garde.allowed_list())
        body = (msg + '<p class="muted">Une adresse qui sonde des failles connues (5 fois en 10 minutes) ou échoue 10 fois à se connecter est bloquée '
                '15 minutes, puis 1 heure, puis 24 heures en cas de récidive. Les blocages sont aussi écrits dans « securite-acces.log » pour le '
                'pare-feu du serveur (fail2ban). Votre adresse actuelle : <strong>%s</strong>.</p>'
                '<h2>Adresses bloquées</h2><table><thead><tr><th>Adresse</th><th>Motif</th><th>Depuis</th><th>Jusqu’au</th><th></th></tr></thead><tbody>%s</tbody></table>'
                '<h2>Indices des dernières 24 heures</h2><table><thead><tr><th>Adresse</th><th>Nature</th><th>Nombre</th><th>Dernier</th><th></th></tr></thead><tbody>%s</tbody></table>'
                '<h2>Adresses de confiance</h2><table><thead><tr><th>Adresse</th><th>Note</th><th></th></tr></thead><tbody>%s</tbody></table>'
                '<fieldset><legend>Ajouter une adresse de confiance</legend><form method="post"><input type="hidden" name="csrf" value="%s"><div class="grid">'
                '<label>Adresse IP<input name="ip" maxlength="64" required></label><label>Note<input name="note" maxlength="120"></label></div>'
                '<button name="op" value="confiance">Ajouter</button></form></fieldset><p><a href="/">← Retour</a> · <a href="/comptes">Comptes</a></p>') % (
            escape(self._client(env)), bans or '<tr><td colspan="5" class="muted">Aucune adresse bloquée.</td></tr>',
            recent or '<tr><td colspan="5" class="muted">Aucun indice.</td></tr>', allowed or '<tr><td colspan="3" class="muted">Aucune.</td></tr>', csrf)
        return self._respond(start, '200 OK', self._page('Sécurité des accès', body, wide=True))

    def _open_webui(self, owner, password=None):
        """5.6.113 (lot 2) : même changement dans Open WebUI, par un travail en file ; le mot de passe saisi y est recopié (gardé chiffré d'ici
        là, jamais en file ni au journal). Jamais d'échec : le compte d'AxiorHub est déjà enregistré."""
        try:
            from .common import load_config
            from .openwebui_comptes56113 import signaler_hors_requete
            signaler_hors_requete(load_config(self.app.config_path), str(owner or '').strip().lower(), password)
        except Exception:   # noqa: BLE001 — application interne sans configuration (essais), Open WebUI absent
            pass

    def _account_action(self, user, form):
        op = form.get('op', '')
        if (user['role'] or 'avocat') != 'administrateur':   # 5.6.88 : droit « gérer les comptes » : jamais un administrateur
            target = self.db.execute('SELECT role FROM users WHERE id=?', (int(form.get('id', '0') or 0),)).fetchone() if str(form.get('id', '0')).isdigit() else None
            if form.get('role') == 'administrateur' or (target and target['role'] == 'administrateur'):
                return '<p class="warn">Réservé à un administrateur.</p>'
        admins = lambda: self.db.execute("SELECT COUNT(*) FROM users WHERE role='administrateur' AND active=1").fetchone()[0]
        if op == 'create':
            email = form.get('email', '').strip().lower()
            name = form.get('name', '').strip()[:80]
            role = form.get('role', 'avocat')
            if '@' not in email or role not in ROLES:
                return '<p class="warn">Adresse ou rôle invalide.</p>'
            temp = secrets.token_urlsafe(12)
            salt = secrets.token_bytes(16).hex()
            try:
                self.db.execute('INSERT INTO users(email,password_hash,salt,active,created,role,name,must_change) VALUES (?,?,?,?,?,?,?,1)',
                                (email, self._hash(temp, salt), salt, 1, _now().isoformat(), role, name))
                self.db.commit()
            except sqlite3.IntegrityError:
                return '<p class="warn">Ce compte existe déjà.</p>'
            self._log(user['email'], 'creation', email + ' (' + role + ')')
            self._open_webui(email, temp)
            return ('<p class="ok">Compte créé pour %s. Mot de passe provisoire, à transmettre de vive voix ou par un canal sûr (affiché une seule fois) : '
                    '<strong><code>%s</code></strong></p>') % (escape(email), escape(temp))
        try:
            target = self.db.execute('SELECT * FROM users WHERE id=?', (int(form.get('id', '0')),)).fetchone()
        except ValueError:
            target = None
        if not target or target['id'] == user['id']:
            return '<p class="warn">Compte introuvable (ou votre propre compte).</p>'
        last_admin = target['role'] == 'administrateur' and target['active'] and admins() <= 1
        if op == 'role':
            role = form.get('role', '')
            if role not in ROLES:
                return '<p class="warn">Rôle invalide.</p>'
            if last_admin and role != 'administrateur':
                return '<p class="warn">Il doit rester au moins un administrateur.</p>'
            self.db.execute('UPDATE users SET role=?, authz=authz+1 WHERE id=?', (role, target['id']))   # 5.6.37 (F02) : clés à revoir
            self.db.commit()
            self._log(user['email'], 'role', target['email'] + ' → ' + role)
            self._open_webui(target['email'])
            return '<p class="ok">Rôle modifié.</p>'
        if op in ('disable', 'enable'):
            if op == 'disable' and last_admin:
                return '<p class="warn">Il doit rester au moins un administrateur actif.</p>'
            # 5.6.37 (audit F02) : la désactivation invalide les clés personnelles ; une réactivation ne les ressuscite pas
            self.db.execute('UPDATE users SET active=?, authz=authz+? WHERE id=?', (1 if op == 'enable' else 0, 1 if op == 'disable' else 0, target['id']))
            self._log(user['email'], op, target['email'])
            self.db.commit()
            if op == 'disable':
                self._revoke(target['id'])
            self._open_webui(target['email'])
            return '<p class="ok">Compte %s.</p>' % ('activé' if op == 'enable' else 'désactivé')
        if op == 'reset':
            temp = secrets.token_urlsafe(12)
            salt = secrets.token_bytes(16).hex()
            self.db.execute('UPDATE users SET password_hash=?,salt=?,must_change=1,authz=authz+1 WHERE id=?', (self._hash(temp, salt), salt, target['id']))
            self._log(user['email'], 'mot_de_passe', target['email'])
            self.db.commit()
            self._revoke(target['id'])
            self._open_webui(target['email'], temp)
            return '<p class="ok">Nouveau mot de passe provisoire pour %s (affiché une seule fois) : <strong><code>%s</code></strong></p>' % (escape(target['email']), escape(temp))
        return '<p class="warn">Action inconnue.</p>'

    def change_password_page(self, env, start, user):
        error = ''
        if env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            if not hmac.compare_digest(form.get('csrf', ''), self._csrf(user)):
                error = 'Formulaire expiré.'
            elif len(form.get('password', '')) < 12 or form.get('password') != form.get('confirm'):
                error = 'Mot de passe de 12 caractères minimum, saisi deux fois à l’identique.'
            else:
                salt = secrets.token_bytes(16).hex()
                self.db.execute('UPDATE users SET password_hash=?,salt=?,must_change=0 WHERE id=?', (self._hash(form['password'], salt), salt, user['id']))
                self.db.commit()
                self._revoke(user['id'], keep=user['session'])          # les autres appareils sont déconnectés
                self._log(user['email'], 'mot_de_passe_change', user['email'])
                self._open_webui(user['email'], form['password'])
                return self._respond(start, '303 See Other', '', [('Location', '/')])
        body = (('<p class="warn">%s</p>' % escape(error)) if error else '<p class="notice">Choisissez votre mot de passe personnel.</p>') + (
            '<form method="post"><input type="hidden" name="csrf" value="%s"><label>Nouveau mot de passe<input name="password" type="password" minlength="12" required '
            'autocomplete="new-password"></label><label>Confirmation<input name="confirm" type="password" minlength="12" required autocomplete="new-password"></label>'
            '<button>Enregistrer</button></form>') % escape(self._csrf(user), quote=True)
        return self._respond(start, '200 OK', self._page('Mot de passe', body))

    # ------------------------------------------------------------------ requêtes
    def __call__(self, env, start):
        # En-têtes réservés à l'application interne : jamais acceptés du navigateur. 5.6.37 (audit F01) : les deux en-têtes de TRANSPORT du
        # contrat signé (contexte et identifiant de clé) sont conservés pour /integration/v1/ seulement ; le moteur vérifie leur signature.
        # Les en-têtes d'identité (USER, ROLE…) restent toujours supprimés.
        signed = normalize(env.get('PATH_INFO', '/')) or ''
        keep = {k: env[k] for k in SIGNED_TRANSPORT if k in env} if signed.startswith('/integration/v1/') else {}
        for key in [k for k in env if k.startswith('HTTP_X_AXIORHUB_')]:
            del env[key]
        env.update(keep)
        path = normalize(env.get('PATH_INFO', '/'))
        if path is None:
            return self._respond(start, '400 Bad Request', self._page('Adresse refusée', '<p class="warn">Adresse invalide.</p>'))
        env['PATH_INFO'] = path
        if path not in ('/healthz', '/readyz'):   # 5.6.70 : adresse bloquée ou sonde de faille connue — refus avant tout traitement
            from .garde5670 import is_probe
            ip, garde = self._client(env), self._garde()
            if garde.banned(ip):
                return self._respond(start, '403 Forbidden', 'Accès temporairement bloqué.', [('Retry-After', '900')], kind='text/plain; charset=utf-8')
            if is_probe(path):
                garde.record(ip, 'sonde', path[:120])
                return self._respond(start, '404 Not Found', 'Introuvable.', kind='text/plain; charset=utf-8')
        # Le backend valide lui-même Bearer et JWT OnlyOffice. Ne remplacer
        # aucun jeton de service par le privilège de l'interface.
        if path.startswith('/api/') and env.get('HTTP_AUTHORIZATION', '').startswith('Bearer '):
            return self._proxy(env, start, None, preserve_authorization=True)
        if re.fullmatch(r'/office/(file|callback)/[A-Za-z0-9._-]{16,2048}', path) or re.fullmatch(r'/office/(plugin|bridge)/[A-Za-z0-9._/-]{1,120}', path):   # 5.6.84 : plugin, jeton court
            return self._proxy(env, start, None, preserve_authorization=True)
        if path in ('/reception567/twilio','/reception567/whatsapp'):
            return self._proxy(env,start,None,preserve_authorization=True)
        if path == '/reception56119/fonoster' and env.get('REQUEST_METHOD') == 'POST':   # 5.6.119 (lot D1) : pont Fonoster (signature et adresse locale vérifiées par le service)
            return self._proxy(env, start, None, preserve_authorization=True)
        if path in ('/liaison-ia/v1/reclamer', '/liaison-ia/v1/etat', '/liaison-ia/v1/recevoir') and env.get('REQUEST_METHOD') == 'POST':
            # 5.6.97 (A05) : appels natifs d'AxiorHub Poste (preuve dans l'en-tête Bearer) ; la session de l'administrateur qui a créé la
            # liaison est relue ICI, dans la base des comptes, à chaque appel (déconnexion = liaison close).
            env['axiorhub.sessions_actives'] = self._session_admin_active
            return self._proxy(env, start, None, preserve_authorization=True)
        if path.startswith('/integration/v1/'):   # 5.6.36 : contrat signé avec l'application Nextcloud (aucune session navigateur)
            if path == '/integration/v1/pair' and env.get('REQUEST_METHOD') == 'POST':
                return self._pair5636(env, start)
            return self._proxy(env, start, None, preserve_authorization=True)
        if path in ('/healthz','/readyz'):
            from .health567 import check
            result=check(getattr(self.app,'config_path',''),readiness=path=='/readyz')
            raw=json.dumps(result).encode()
            start('200 OK' if result['ok'] else '503 Service Unavailable', [('Content-Type', 'application/json'), ('Content-Length',str(len(raw))),('Cache-Control','no-store')])
            return [raw]
        if path == '/service-worker.js':
            # Remplace un service worker resté d'une autre application qui occupait le même nom de domaine.
            raw = ("self.addEventListener('install',()=>self.skipWaiting());"
                   "self.addEventListener('activate',e=>e.waitUntil(self.registration.unregister().then(()=>clients.claim())));").encode()
            start('200 OK', [('Content-Type', 'application/javascript; charset=utf-8'), ('Content-Length', str(len(raw))),
                             ('Cache-Control', 'no-store, max-age=0'), ('Service-Worker-Allowed', '/')])
            return [raw]
        if (PUBLIC_PATH.match(path) or path == '/a-propos') and env.get('REQUEST_METHOD', 'GET') in ('GET', 'HEAD'):
            return self._proxy(env, start, None)
        user = self._user(env)
        if path == '/double-authentification':   # 5.6.88 : le code, entre le mot de passe et la session
            return self._second_factor(env, start)
        if path == '/logout':
            if user:
                self.db.execute('DELETE FROM sessions WHERE token_hash=?', (user['session'],))
                self.db.commit()
            return self._respond(start, '303 See Other', '', [('Location', '/login'), ('Set-Cookie', 'axiorhub_session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax')])
        if path == '/signup':
            return self._signup(env, start)
        if path == '/forgot-password':
            return self._forgot(env, start)
        if path == '/reset-password':
            return self._reset(env, start)
        if not user and path.startswith(('/api', '/live/')):
            raw = b'{"error":"authentification_requise"}'
            start('401 Unauthorized', [('Content-Type', 'application/json'), ('Content-Length', str(len(raw)))])
            return [raw]
        if path == '/login' or not user:
            return self._login(env, start, path)
        if user['must_change'] and path != '/mot-de-passe':
            return self._respond(start, '303 See Other', '', [('Location', '/mot-de-passe')])
        if path == '/mot-de-passe':
            return self.change_password_page(env, start, user)
        role = user['role'] or 'avocat'
        if user.get('activation_2fa'):   # 5.6.88 : exigée par le cabinet : seule l'activation est ouverte à cette session
            from .securite5688 import activation_gate
            denied = activation_gate(env.get('REQUEST_METHOD', 'GET'), '', path)
            if denied is not None:
                return self._respond(start, denied['status'], denied['body'], denied.get('headers'), kind=denied['kind'])
        if path.rstrip('/') in ('/comptes', '/installation') and path != path.rstrip('/'):
            path = env['PATH_INFO'] = path.rstrip('/')
        if path == '/comptes':
            if role != 'administrateur' and not self._delegue5688(user):   # 5.6.88 : droit « gérer les comptes », hors administrateurs
                return self._forbidden(start)
            return self.accounts_page(env, start, user)
        if path == '/securite-acces':   # 5.6.70 : blocages automatiques, levée, adresses de confiance
            if role != 'administrateur':
                return self._forbidden(start)
            return self.access_page(env, start, user)
        if path.startswith('/installation'):
            if role != 'administrateur':
                return self._forbidden(start)
            from . import setup560
            return setup560.handle(self, env, start, user)
        # Flux d'activité, API et instantanés ne sont jamais redirigés vers l'assistant (5.6.3 : le flux restait vide pendant l'installation).
        setup_settings=role=='administrateur' and path in ('/parametres','/parametres/connexions','/ia-externe','/routage-hybride','/guide-installation','/guide-utilisation')
        if not self._installed() and env.get('REQUEST_METHOD', 'GET') == 'GET' and not (path.startswith(('/api', '/live/')) or setup_settings):
            if role == 'administrateur':
                return self._respond(start, '303 See Other', '', [('Location', '/installation')])
            return self._respond(start, '200 OK', self._page('Installation en cours', '<p class="notice">L’administrateur du cabinet termine l’installation. '
                                                             'Revenez dans quelques minutes.</p><p><a href="/logout">Se déconnecter</a></p>'))
        action = ''
        if env.get('REQUEST_METHOD') == 'POST' and path == '/action':
            length = int(env.get('CONTENT_LENGTH', '0') or 0)
            raw = env['wsgi.input'].read(length) if 0 < length <= 30_000_000 else b''
            env['wsgi.input'] = BytesIO(raw)
            try:
                action = parse_qs(raw.decode('utf-8', 'replace'), max_num_fields=400).get('action', [''])[0]
            except ValueError:
                action = ''
        from .membres5650 import allowed as allowed5650   # 5.6.50 : droits accordés ou retirés à ce compte
        state5650 = self.app._state_dir5642() if hasattr(self.app, '_state_dir5642') else ''
        if not allowed5650(state5650, user['email'], role, env.get('REQUEST_METHOD', 'GET'), path, action):
            from .membres5650 import refus_neutre as _neutre120   # 5.6.120 (lot AB) : confrère désigné — refus identique à une route inexistante
            _n120 = _neutre120(env, state5650, user['email'], role, '', path)
            if _n120 is not None:
                raw = _n120['body'].encode('utf-8') if isinstance(_n120['body'], str) else _n120['body']
                start(_n120['status'], [('Content-Type', _n120['kind']), ('Content-Length', str(len(raw)))] + list(_n120.get('headers', [])))
                return [raw]
            return self._forbidden(start, json_api=path.startswith('/api'))
        return self._proxy(env, start, user)

    def _state5688(self):
        return self.app._state_dir5642() if hasattr(self.app, '_state_dir5642') else ''

    def _delegue5688(self, user):
        from .membres5650 import can_manage_accounts
        state = self._state5688()
        return bool(state) and can_manage_accounts(state, user['email'], user['role'] or 'avocat')

    def _second_factor(self, env, start):
        """5.6.88 : deuxième étape de la connexion : la session ne s'ouvre qu'après un code juste."""
        from . import totp5688
        from .common import Stop
        token = next((p.strip().split('=', 1)[1] for p in env.get('HTTP_COOKIE', '').split(';') if p.strip().startswith(MFA_COOKIE + '=')), '')
        row = totp5688.pending_get(self.db, token)
        found = self.db.execute('SELECT * FROM users WHERE id=? AND active=1', (row['user_id'],)).fetchone() if row else None
        drop = ('Set-Cookie', MFA_COOKIE + '=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax')
        if not found or not totp5688.active(self.db, row['owner']):
            return self._respond(start, '303 See Other', '', [('Location', '/login'), drop])
        error = ''
        if env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            if not self._same_origin(env):
                error = 'Formulaire refusé : rouvrez la page de connexion.'
            else:
                try:
                    kind = totp5688.attempt(self.db, row['owner'], form.get('code', ''), self._client(env))
                except Stop:
                    self._log(row['owner'], 'double_auth_bloquee', self._client(env))
                    return self._respond(start, '429 Too Many Requests', self._page('Double authentification', '<p class="warn">Trop de tentatives. Réessayez dans '
                                                                                    '15 minutes, ou demandez à l’administrateur de réinitialiser cette protection.</p>'),
                                         [('Retry-After', '900')])
                if kind:
                    totp5688.pending_close(self.db, token)
                    self._log(row['owner'], 'double_auth_' + kind, self._client(env))
                    self.db.execute('UPDATE users SET last_login=? WHERE id=?', (_now().isoformat(), found['id']))
                    self.db.commit()
                    session = self._session(found['id'], totp5688.generation(self.db, row['owner']))
                    return self._respond(start, '303 See Other', '', [('Location', '/'), drop, ('Set-Cookie', 'axiorhub_session=' + session + '; Path=/; Max-Age=%d; HttpOnly; '
                                                                                                'Secure; SameSite=Lax' % (SESSION_HOURS * 3600))])
                self._log(row['owner'], 'double_auth_refusee', self._client(env))
                error = 'Code incorrect, ou déjà utilisé : attendez le code suivant de votre application.'
        body = (('<p class="warn">%s</p>' % escape(error)) if error else '') + (
            '<form method="post" action="/double-authentification" autocomplete="off"><label>Code à six chiffres de votre application d’authentification'
            '<input name="code" required autofocus maxlength="24" autocomplete="one-time-code"></label><button>Valider</button></form>'
            '<p class="muted">Téléphone perdu ? Saisissez un de vos codes de secours : chacun ne sert qu’une fois. Sans code de secours, demandez à '
            'l’administrateur du cabinet de réinitialiser cette protection.</p>')
        return self._respond(start, '401 Unauthorized' if error else '200 OK', self._page('Double authentification', body))

    def _pair5636(self, env, start):
        """5.6.36 : appairage d'un compte Nextcloud : adresse et mot de passe vérifiés ici (comptes du cabinet), puis transmis au moteur
        comme compte vérifié ; en cas d'échec, le moteur compte la tentative (limitation des essais)."""
        try:
            length = min(int(env.get('CONTENT_LENGTH') or 0), 20000)
        except ValueError:
            length = 0
        raw = env['wsgi.input'].read(length) if length else b''
        try:
            data = json.loads(raw.decode('utf-8') or '{}')
        except (ValueError, UnicodeError):
            data = {}
        email = str(data.get('login') or '').strip().lower()[:200] if isinstance(data, dict) else ''
        row = self.db.execute('SELECT * FROM users WHERE email=? AND active=1', (email,)).fetchone() if email else None
        computed = self._hash(str(data.get('password') or '') if isinstance(data, dict) else '', row['salt'] if row else '00' * 16)
        from . import totp5688
        from .common import Stop
        if row and hmac.compare_digest(row['password_hash'], computed) and totp5688.need(self.db, row['email']):
            # 5.6.88 : relier Nextcloud ne franchit pas la double authentification : le code accompagne le mot de passe
            kind = ''
            try:
                kind = totp5688.attempt(self.db, row['email'], str(data.get('code') or ''), self._client(env))
            except Stop:
                pass
            if not kind:
                row = None
        if row and hmac.compare_digest(row['password_hash'], computed):
            env['HTTP_X_AXIORHUB_USER'] = row['email']
            env['HTTP_X_AXIORHUB_ROLE'] = row['role']
            env['axiorhub.pair_verified'] = '1'
            env['axiorhub.account_id'] = str(row['id'])                       # 5.6.37 (F02) : identité stable du compte
            env['axiorhub.account_authz'] = str(row['authz'] if 'authz' in row.keys() else 1)
            self._log(row['email'], 'appairage_nextcloud', self._client(env))
        env['wsgi.input'] = BytesIO(raw)
        env['CONTENT_LENGTH'] = str(len(raw))
        return self._proxy(env, start, None, preserve_authorization=True)

    def _session_admin_active(self, token_hash):
        """5.6.97 (A05) : session d'administrateur toujours ouverte (non expirée, compte actif) ; double authentification respectée."""
        row = self.db.execute("SELECT u.email, s.mfa FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token_hash=? AND s.expires>? AND u.active=1 "
                              "AND u.role='administrateur'", (str(token_hash or ''), _now().isoformat())).fetchone()
        if not row:
            return False
        from . import totp5688
        return totp5688.verdict(self.db, row['email'], row['mfa']) != 'refus'

    def _forbidden(self, start, json_api=False):
        if json_api:
            raw = json.dumps({'error': 'role_insuffisant', 'message': 'Action réservée à un autre rôle du cabinet.'}).encode()
            start('403 Forbidden', [('Content-Type', 'application/json'), ('Content-Length', str(len(raw)))])
            return [raw]
        return self._respond(start, '403 Forbidden', self._page('Accès réservé', '<p class="warn">Cette page ou cette action est réservée à un autre rôle du cabinet '
                                                                 '(administrateur ou avocat).</p><p><a href="/">← Retour</a></p>'))

    def _proxy(self, env, start, user, preserve_authorization=False):
        # L'application interne est authentifiée par son jeton privé ; l'identité du membre est transmise pour l'affichage.
        if not preserve_authorization:
            env['HTTP_AUTHORIZATION'] = 'Bearer ' + os.environ.get('AXIORHUB_INTERNAL_API_TOKEN', '')
            for cle in ('HTTP_X_OWUI_CHAT_ID', 'HTTP_X_OWUI_USER_EMAIL', 'HTTP_X_OWUI_TOOL'):   # 5.6.113 : jamais crus pour une session
                env.pop(cle, None)
        env['HTTP_HOST'] = self.public_url.split('://', 1)[-1].split('/', 1)[0]
        env['HTTP_X_FORWARDED_PROTO'] = 'https' if self.public_url.startswith('https://') else 'http'
        if user is None:
            return self.app(env, start)
        env['HTTP_X_AXIORHUB_USER'] = user['email']
        env['HTTP_X_AXIORHUB_ROLE'] = user['role'] or 'avocat'
        env['axiorhub.session_empreinte'] = user.get('session', '')   # 5.6.97 (A04, A05) : tentative et liaison liées à CETTE session
        captured = {}

        def capture(status, headers, exc_info=None):
            captured['status'], captured['headers'] = status, headers
            return lambda data: None
        result = self.app(env, capture)
        rest = iter(result)
        try:
            first = next(rest) if 'status' not in captured else b''
        except StopIteration:
            first = b''
        headers = captured.get('headers', [])
        kind = dict((k.lower(), v) for k, v in headers).get('content-type', '')
        if not kind.startswith('text/html'):
            # 5.6.3 : flux SSE et fichiers transmis au fil de l'eau (avant, la réponse entière était attendue : le flux d'activité
            # n'arrivait qu'à sa fermeture et occupait un fil d'exécution pendant ce temps).
            start(captured.get('status', '500 Internal Server Error'), headers)
            return _Passthrough(first, rest, result)
        try:
            body = first + b''.join(rest)
        finally:
            close = getattr(result, 'close', None)
            if close:
                close()
        if b'</aside>' in body:
            bar = ('<div class="ws-user"><span>%s</span><small>%s</small><span class="ws-user-links"><a href="/mon-compte">Mon compte</a> · %s<a href="/logout">Se déconnecter</a></span></div>' % (
                escape(user['name'] or user['email']), escape(ROLES.get(user['role'], user['role'])),
                '<a href="/comptes">Comptes</a> · ' if user['role'] == 'administrateur' else '')).encode()
            body = body.replace(b'</aside>', bar + b'</aside>', 1)
            headers = [(k, v) for k, v in headers if k.lower() != 'content-length'] + [('Content-Length', str(len(body)))]
        start(captured.get('status', '500 Internal Server Error'), headers)
        return [body]

    # ------------------------------------------------------------------ connexion, inscription, mot de passe oublié
    def _login(self, env, start, path):
        error = ''
        if path == '/login' and env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            email = form.get('email', '').strip().lower()[:200]
            scopes = ('email:' + email, 'ip:' + self._client(env))
            if self._limited(scopes[0], 'email') or self._limited(scopes[1], 'ip'):
                self._log(email or '?', 'connexion_bloquee', self._client(env))
                return self._respond(start, '429 Too Many Requests', self._page('Connexion', '<p class="warn">Trop de tentatives. Réessayez dans '
                                                                                '15 minutes, ou demandez un nouveau mot de passe à l’administrateur.</p>'),
                                     [('Retry-After', '900')])
            row = self.db.execute('SELECT * FROM users WHERE email=? AND active=1', (email,)).fetchone()
            # Même calcul que le compte existe ou non : la durée de réponse ne révèle pas les adresses enregistrées.
            computed = self._hash(form.get('password', ''), row['salt'] if row else '00' * 16)
            if row and hmac.compare_digest(row['password_hash'], computed):
                from . import totp5688
                self.db.execute('DELETE FROM login_attempts WHERE scope=?', (scopes[0],))
                self.db.commit()
                if totp5688.need(self.db, email) == 'code':   # 5.6.88 : le mot de passe seul n'ouvre aucune session
                    pending = totp5688.pending_open(self.db, email, row['id'], False, '/', self._client(env))
                    return self._respond(start, '303 See Other', '', [('Location', '/double-authentification'),
                                                                      ('Set-Cookie', MFA_COOKIE + '=' + pending + '; Path=/; Max-Age=600; HttpOnly; Secure; SameSite=Lax')])
                self.db.execute('UPDATE users SET last_login=? WHERE id=?', (_now().isoformat(), row['id']))
                self.db.commit()
                return self._respond(start, '303 See Other', '', [('Location', '/'), ('Set-Cookie', 'axiorhub_session=' + self._session(row['id'], totp5688.generation(self.db, email))
                                                                                         + '; Path=/; Max-Age=%d; HttpOnly; Secure; SameSite=Lax' % (SESSION_HOURS * 3600))])
            self._attempt(*scopes)
            self._garde().record(self._client(env), 'echec_connexion', email[:80])   # 5.6.70 : blocage au-delà de 10 échecs en 10 minutes
            error = 'Identifiants incorrects.'
        count = self.db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        body = (('<p class="notice">' + escape(error) + '</p>') if error else '') + (
            '<form method="post" action="/login"><label>Adresse électronique<input name="email" type="email" autocomplete="username" required></label>'
            '<label>Mot de passe<input name="password" type="password" autocomplete="current-password" required></label><button>Se connecter</button></form>'
            '<div class="links">%s<a href="/forgot-password">Mot de passe oublié</a></div>') % (
            '<a href="/signup">Créer le compte administrateur</a>' if count == 0 else (
                '<a href="/signup">Demander un accès</a>' if os.environ.get('AXIORHUB_ALLOW_SIGNUP', 'false').lower() == 'true' else '<span></span>'))
        return self._respond(start, '200 OK', self._page('Connexion', body))

    def _signup(self, env, start):
        count = self.db.execute('SELECT COUNT(*) FROM users').fetchone()[0]
        open_signup = os.environ.get('AXIORHUB_ALLOW_SIGNUP', 'false').lower() == 'true'
        allowed_now = count == 0 or open_signup
        error = ''
        if env.get('REQUEST_METHOD') == 'POST' and allowed_now:
            form = self._form(env)
            email = form.get('email', '').strip().lower()
            password = form.get('password', '')
            name = form.get('name', '').strip()[:80]
            if '@' not in email or len(password) < 12:
                error = 'Adresse valide et mot de passe de 12 caractères minimum requis.'
            else:
                salt = secrets.token_bytes(16).hex()
                try:
                    self.db.execute('BEGIN IMMEDIATE')
                    first = self.db.execute('SELECT COUNT(*) FROM users').fetchone()[0] == 0
                    if first:
                        expected = self.bootstrap.read_text(encoding='utf-8').strip() if self.bootstrap.exists() else ''
                        if not expected or not hmac.compare_digest(form.get('bootstrap_token', ''), expected):
                            self.db.rollback()
                            error = 'Le code d’installation privé est requis pour le premier compte.'
                    elif not open_signup:
                        self.db.rollback()
                        error = 'Les inscriptions sont fermées.'
                    if error:
                        raise ValueError(error)
                    self.db.execute('INSERT INTO users(email,password_hash,salt,active,created,role,name) VALUES (?,?,?,?,?,?,?)',
                                    (email, self._hash(password, salt), salt, 1 if first else 0, _now().isoformat(),
                                     'administrateur' if first else 'assistant', name))
                    self.db.commit()
                except sqlite3.IntegrityError:
                    self.db.rollback()
                    error = 'Ce compte existe déjà.'
                except ValueError:
                    self.db.rollback()
                else:
                    if first:
                        self.bootstrap.unlink(missing_ok=True)
                    self._log(email, 'inscription', 'administrateur' if first else 'en attente')
                    if first:
                        return self._respond(start, '303 See Other', '', [('Location', '/login')])
                    return self._respond(start, '200 OK', self._page('Demande enregistrée', '<p class="ok">Votre demande est enregistrée : un administrateur du '
                                                                     'cabinet doit activer votre compte.</p><p><a href="/login">Connexion</a></p>'))
        intro = ('<p class="notice">Premier compte : il sera <strong>administrateur</strong> du cabinet. Un code privé du serveur est nécessaire '
                 '(fichier auth/bootstrap-token dans le volume de données). Les autres membres seront créés ensuite '
                 'depuis la page « Comptes ».</p>') if count == 0 else '<p class="notice">Le compte restera inactif jusqu’à son activation par un administrateur.</p>'
        bootstrap_field = '<label>Code d’installation privé<input name="bootstrap_token" type="password" required autocomplete="off"></label>' if count == 0 else ''
        body = (('<p class="warn">' + escape(error) + '</p>') if error else '') + ((intro + '<form method="post">' + bootstrap_field + '<label>Nom<input name="name" maxlength="80" required></label>'
                '<label>Adresse électronique<input name="email" type="email" required></label><label>Mot de passe (12 caractères minimum)'
                '<input name="password" type="password" minlength="12" required autocomplete="new-password"></label><button>Créer le compte</button></form>')
               if allowed_now else '<p>Les inscriptions sont fermées : demandez un accès à l’administrateur du cabinet.</p>') + '<div class="links"><a href="/login">Connexion</a></div>'
        return self._respond(start, '200 OK', self._page('Créer un compte', body))

    def _forgot(self, env, start):
        if env.get('REQUEST_METHOD') == 'POST':
            form = self._form(env)
            email = form.get('email', '').strip().lower()[:200]
            row = self.db.execute('SELECT * FROM users WHERE email=? AND active=1', (email,)).fetchone()
            if row and not self._limited('reset:' + email, 'reset') and not self._limited('ip:' + self._client(env), 'ip'):
                self._attempt('reset:' + email)
                token = secrets.token_urlsafe(32)
                self.db.execute('INSERT INTO reset_tokens VALUES (?,?,?,0)', (hashlib.sha256(token.encode()).hexdigest(), row['id'], (_now() + timedelta(minutes=30)).isoformat()))
                self.db.commit()
                try:
                    self._send_reset(row['email'], token)
                except Exception:
                    pass
            return self._respond(start, '200 OK', self._page('Mot de passe oublié', '<p class="notice">Si le compte existe et que le serveur d’envoi est configuré, '
                                                             'un lien a été envoyé. Sinon, demandez un nouveau mot de passe à l’administrateur du cabinet.</p><a href="/login">Retour</a>'))
        return self._respond(start, '200 OK', self._page('Mot de passe oublié', '<form method="post"><label>Adresse électronique<input name="email" type="email" required>'
                                                         '</label><button>Envoyer le lien</button></form><div class="links"><a href="/login">Retour</a></div>'))

    def _reset(self, env, start):
        token = parse_qs(env.get('QUERY_STRING', '')).get('token', [''])[0]
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        row = self.db.execute('SELECT t.* FROM reset_tokens t JOIN users u ON u.id=t.user_id WHERE t.token_hash=? AND t.used=0 AND u.active=1',
                              (token_hash,)).fetchone() if token else None
        valid = bool(row) and datetime.fromisoformat(row['expires']) > _now()
        if env.get('REQUEST_METHOD') == 'POST' and valid:
            form = self._form(env)
            password = form.get('password', '')
            if len(password) >= 12:
                salt = secrets.token_bytes(16).hex()
                self.db.execute('UPDATE users SET password_hash=?,salt=?,must_change=0 WHERE id=?', (self._hash(password, salt), salt, row['user_id']))
                self.db.execute('UPDATE reset_tokens SET used=1 WHERE user_id=?', (row['user_id'],))     # tous les liens en cours
                self.db.commit()
                self._revoke(row['user_id'])
                self._log('lien', 'mot_de_passe_reinitialise', str(row['user_id']))
                cible = self.db.execute('SELECT email FROM users WHERE id=?', (row['user_id'],)).fetchone()
                if cible:
                    self._open_webui(cible['email'], password)
                return self._respond(start, '303 See Other', '', [('Location', '/login')])
        body = '<p>Lien invalide ou expiré.</p>' if not valid else (
            '<form method="post" action="/reset-password?token=' + escape(token, quote=True) + '"><label>Nouveau mot de passe<input name="password" type="password" '
            'minlength="12" required></label><button>Enregistrer</button></form>')
        return self._respond(start, '200 OK', self._page('Nouveau mot de passe', body))

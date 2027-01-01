"""5.6.121 (lot PL) : premier lancement — un premier document juridique en moins de dix minutes, sans rien connaître de la technique.

Principe directeur (cahier § 10.00) : l'avocat **confie un travail**, il ne choisit pas une fonction. Le premier écran parle de travaux et
de résultats ; le technique reste derrière « Configurer » et dans des détails repliés.

- **PL2. Premier écran unique** (``/premiers-pas``, poste et serveur) : un champ « Confiez un travail » et trois cartes — « Essayer sur un
  dossier fictif », « Ouvrir un dossier », « Configurer » (le guide détaillé reste derrière). Le poste l'ouvre au premier lancement
  (``poste.chemin_ouverture``) ; sur le serveur, l'accueil (``/``) y mène tant que le cabinet est neuf (aucun stockage réglé, aucun dossier,
  écran pas encore quitté). Ensuite l'écran reste joignable par un lien discret (Paramètres, guide d'installation).
- **PL3. Dossier fictif « en vrai »** : AxiorHub prépare la réponse au courriel de M. DURAND (dossier fictif DOS-001 de la démo
  ``demo56107`` : courriel, résumé, chronologie et quatre pièces), dans un espace séparé (``<dossier d'état>/premier56121/``), avec l'IA de
  l'avocat si elle répond : un vrai projet de lettre, mis en Word, que l'avocat relit, corrige ou valide. Si l'IA n'est pas prête :
  un exemple préparé à l'avance, présenté comme tel (« aucune IA n'a rédigé ce texte »), et la démo complète du cabinet fictif sur le poste.
  Étapes visibles et rapides ; à la fin, « Et pour votre cabinet ? » : chaque réglage présenté par ce qu'il apporte, un clic pour y aller.
  La base du cabinet n'est jamais écrite par le travail fictif (seule une ligne d'audit dit qui l'a lancé).
- **PL5. Rien d'exigé pour commencer** : ni messagerie, ni Nextcloud, ni modèles Word. « Ouvrir un dossier » crée d'office un dossier de
  travail local quand aucun stockage n'est réglé (``assurer_dossier_local``) ; ``docrequest520`` fait de même au premier document
  (``stockage_premier_usage``). Un cabinet déjà configuré n'est jamais touché.
- **PL4. Poste trop faible** : message clair et des choix explicites — l'adresse de l'IA du cabinet (réglage existant, Paramètres › IA) ou
  un fournisseur nommé (case de consentement, envois pseudonymisés, ``data_policy5689.exiger``). Jamais de bascule silencieuse.
  5.6.121 (lot P12, PL6) : troisième choix, en tête quand le poste est relié au serveur du cabinet — « Utiliser l'IA du serveur du cabinet »
  (``moteur_serveur56121`` : modèle LOCAL du serveur par la liaison chiffrée du compagnon, droits du compte, politique des données et journal
  inchangés, file et plafonds par poste côté serveur).
- **PL1. Préparer ce poste** : mesure de la machine (``ia_locale56108``), mode recommandé, installation du moteur en un clic après
  récapitulatif (taille, durée : ``installation_moteur56118``), essai court automatique (fin du travail d'installation) et résultat en clair.

5.6.121 (lot QA, QA2) : **France ou Québec**. Le premier écran montre un choix visible « Vous exercez en France / au Québec », présélectionné
selon le droit du cabinet (``juridiction56120``). Choisir l'autre droit ne change que le dossier fictif (variante québécoise : Cour du Québec,
montants en $ avec TPS et TVQ, mandat, demande introductive d'instance, pièces cotées P-1…) ; le droit du cabinet ne change qu'après l'écran
« ce qui change » de Paramètres › Cabinet › Droit applicable et sa confirmation (lien proposé à l'administrateur). La consigne du modèle ne
nomme plus aucun droit : le cadrage du droit du dossier fictif (``cadrage56121``, lot CJ) est ajouté avant tout envoi, sur les trois chemins
(local, fournisseur nommé, serveur du cabinet). « Et pour votre cabinet ? » commence par la carte « Droit applicable ».

5.6.121 (lot PE, § 15) : **droits sans module national** (États-Unis « cadrage seulement » ; droits ouverts depuis la 5.6.132, règles tirées des textes officiels). Le choix « Vous
exercez » propose aussi le droit du cabinet quand c'en est un ; le dossier fictif est alors NEUTRE (``premiere_impression56121`` : dans la
langue du droit, devise du profil, dates AAAA-MM-JJ, aucune juridiction ni institution nommée, aucun article cité), l'exemple préparé
à l'avance aussi, et le bandeau « assistance générale, aucun module vérifié pour ce droit » est posé en tête de l'écran.

Point d'appel du lot PC : ``brancher_prise_en_charge(fonction)`` — si la fonction commune ``prendre_en_charge(desk, acteur, intention,
cible)`` est branchée, le travail fictif l'appelle d'abord (intention ``reponse``, cible ``{'type': 'courriel_fictif', ...}``) ; sans résultat
utilisable, la rédaction propre au premier écran prend le relais.
"""
from datetime import timedelta
from html import escape as e
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from .common import HTTP, Stop

PREFIXE = 'm56121/premier/'
PAGE = '/premiers-pas'
NOM_ESPACE = 'premier56121'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_GET = ('etat', 'suivre', 'document')
ROUTES_POST = ('travail', 'corriger', 'valider', 'ouvrir_word', 'dossier_local', 'installer', 'choix', 'vu')
ROUTES_ADMIN = ('dossier_local', 'installer', 'choix')
CLE_CHOIX = 'premier56121:choix'
MARQUE_VU = 'vu.json'
DOSSIER_FICTIF = 'DOS-001'
COURRIEL_FICTIF = '39-durand-amiable.eml.txt'
DOCX = 'Projet-reponse-DURAND-DOS-001.docx'
MAX_POST = 24_000
TEXTE_MAX = 20_000
CONSIGNE_MAX = 600
MAX_TRAVAUX = 64
PAUSE_ETAPE = 0.35            # secondes entre deux étapes sans IA (lisibles à l'écran) ; 0 dans les essais automatiques
DELAI_SONDE = 3               # secondes : l'IA répond-elle ?
DELAI_GENERATION = 300        # secondes : rédaction par l'IA locale
MAX_JETONS = 1400
RAM_MIN_GO = 8.0              # en deçà, sans carte graphique d'au moins VRAM_MIN_GO : poste trop faible pour l'IA locale
VRAM_MIN_GO = 6.0
SONDE = None                  # sonde de machine (``ia_locale56108.Sonde``) ; remplacée par une sonde fictive dans les essais
ETAPES = (('courriel', 'Lire le courriel de M. DURAND'), ('pieces', 'Rassembler les pièces du dossier DOS-001'),
          ('redaction', 'Rédiger le projet de réponse'), ('word', 'Mettre le projet en forme dans Word'),
          ('controle', 'Relire : pièces citées, points à compléter'))
REGLAGES = (
    ('droit', 'Droit applicable', 'France ou Québec (droit québécois et canadien) : délais, sources, modèles, devise et taxes suivent ce choix ; un '
     'dossier peut relever d’un autre droit.', '/parametres?rubrique=cabinet#juridiction56120'),   # 5.6.121 (lot QA, QA2)
    ('activite', 'Votre activité', 'Vos domaines et votre façon d’écrire : les brouillons prennent le ton et les références de votre cabinet.',
     '/parametres?rubrique=cabinet'),
    ('honoraires', 'Votre barème d’honoraires', 'Le temps passé et les diligences deviennent des propositions de facture prêtes à relire.',
     '/parametres?rubrique=cabinet'),
    ('agenda', 'Votre agenda (Nextcloud, Microsoft ou Google)', 'Les échéances repérées dans les courriers et les actes arrivent dans votre agenda, à confirmer.',
     '/parametres?rubrique=agenda'),
    ('messagerie', 'Votre messagerie', 'Les courriels de vos clients sont triés, rattachés au bon dossier, et leur réponse est préparée.',
     '/parametres?rubrique=messagerie'),
    ('signature', 'La signature électronique (DocuSeal)', 'Faire signer une lettre de mission ou un protocole en quelques clics.',
     '/signature-electronique'),
    ('modeles', 'Vos modèles Word', 'Les documents sortent sur votre papier à en-tête, avec vos trames.', '/parametres?rubrique=documents'),
)
MESSAGES = {
    'route_inconnue': 'Introuvable.',
    'role_insuffisant': 'Réservé à l’administrateur du cabinet.',
    'origine_ou_csrf_refuse': 'Demande refusée (origine ou jeton de sécurité) : rechargez la page.',
    'requete_trop_longue': 'Demande trop longue.',
    'travail_introuvable': 'Ce travail n’existe plus : relancez-le depuis le premier écran.',
    'travail_en_cours': 'Le travail n’est pas encore terminé.',
    'document_absent': 'Le document n’est pas encore prêt.',
    'texte_vide': 'Le texte corrigé est vide.',
    'texte_trop_long': 'Le texte corrigé est trop long.',
    'ouverture_poste_seulement': 'L’ouverture directe dans Word n’existe que sur un poste : téléchargez le document.',
    'ouverture_impossible': 'Word n’a pas pu être ouvert sur ce poste : téléchargez le document.',
    'stockage_deja_regle': 'Un stockage est déjà réglé pour vos dossiers : rien n’a été changé.',
    'configuration_introuvable': 'Configuration introuvable : choisissez votre dossier de travail dans Paramètres › Stockage.',
    'dossier_local_impossible': 'Le dossier de travail n’a pas pu être créé : choisissez-en un dans Paramètres › Stockage.',
    'choix_invalide': 'Choix invalide.',
    'consentement_requis': 'Cochez la case d’autorisation pour confier les textes à ce fournisseur.',
    'fournisseur_non_pret': 'Ce fournisseur n’est pas prêt : activez-le, indiquez son modèle et cochez « J’autorise l’envoi… » dans Paramètres › IA.',
    'externe_interdit_local_strict': 'Mode local strict : aucun fournisseur externe ne peut recevoir de texte.',
    'modele_non_propose': 'Aucune installation n’est proposée pour cette machine.',
    'serveur_non_pret': 'Le serveur du cabinet ne peut pas encore rédiger pour ce poste : voir le message sous « Utiliser l’IA du serveur du cabinet ».',
    'droit_invalide': 'Choisissez la France ou le Québec.',
}
STATUTS = {'route_inconnue': '404 Not Found', 'travail_introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'requete_trop_longue': '413 Payload Too Large', 'travail_en_cours': '409 Conflict',
           'document_absent': '409 Conflict', 'stockage_deja_regle': '409 Conflict'}
PHRASES_IA = {'locale': 'Votre IA est prête sur ce poste : elle rédigera les brouillons de vos travaux.',
              'cabinet': 'L’IA du cabinet est prête : elle rédigera les brouillons de vos travaux, sans que rien ne sorte du cabinet.',
              'externe': 'Vos travaux seront rédigés par le fournisseur que vous avez choisi, textes pseudonymisés : chaque travail le dira.',
              'serveur': 'L’IA du serveur du cabinet rédigera vos brouillons, par la liaison chiffrée de ce poste : rien ne sort du cabinet.'}
TRAVAUX = {}
_VERROU = threading.Lock()
_SONDE_IA = {}
_PRISE_EN_CHARGE = {'fonction': None}
EXEMPLE = (
    'Objet : proposition de règlement amiable de MARTIN Immobilier — dossier DURAND c. MARTIN (RG 24/01234)\n\n'
    'Monsieur,\n\n'
    'Vous me demandez s’il faut accepter un paiement immédiat de 40 000 € si MARTIN Immobilier le propose.\n\n'
    'Notre demande porte sur 48 600 € TTC, solde de la facture des travaux de l’immeuble de la rue des Tanneurs (pièce n° 1). '
    'Le procès-verbal de réception a été signé par les deux parties, avec deux réserves mineures (pièce n° 2) : c’est l’élément central '
    'du dossier, car MARTIN Immobilier soutient dans ses conclusions que la réception n’a pas été prononcée et demande une expertise (pièce n° 4).\n\n'
    'Accepter 40 000 € reviendrait à renoncer à 8 600 €, soit environ 18 % de la créance, en échange d’un paiement immédiat et de la fin '
    'du procès : pas d’expertise, pas d’attente de la décision ni de son exécution. Refuser, c’est viser la totalité, intérêts et '
    'frais en sus, mais avec le délai d’une expertise si le tribunal l’ordonne.\n\n'
    'Je vous recommande de ne pas refuser d’emblée : une contre-proposition autour de [À COMPLÉTER : montant que vous jugez acceptable], '
    'payable sous huit jours, avec un protocole transactionnel qui règle aussi le sort des deux réserves, me paraît le meilleur équilibre.\n\n'
    'Je vous propose d’en parler [À COMPLÉTER : date du rendez-vous]. Aucune réponse ne sera adressée à MARTIN Immobilier sans votre accord.\n\n'
    'Je vous prie d’agréer, Monsieur, l’expression de mes salutations distinguées.\n\n'
    'Me [Votre nom]\n[Votre cabinet]')

# 5.6.121 (lot QA, QA2) : variante québécoise du dossier fictif (mêmes noms fictifs ; aucun article de loi cité ; montants : 40 000,00 $ + TPS
# 5 % (2 000,00 $) + TVQ 9,975 % (3 990,00 $) = 45 990,00 $)
DROITS_PREMIER = ('FR', 'CA-QC')
DOSSIER_QC = {
    'id': DOSSIER_FICTIF, 'titre': 'DURAND Construction inc. c. MARTIN Immobilier inc.', 'client': 'DURAND Construction inc. (NEQ 1100000000)',
    'juridiction': 'Cour du Québec, chambre civile, district de Montréal', 'rg': '',
    'resume': ('Mandat : recouvrement du solde impayé de travaux de rénovation (45 990,00 $, TPS et TVQ incluses) ; MARTIN Immobilier inc. conteste '
               'la réception de l’ouvrage. Demande introductive d’instance déposée à la Cour du Québec (chambre civile) ; instance en cours.'),
    'adverses': ['MARTIN Immobilier inc.'],
    'chronologie': [(-120, 'Fin des travaux de rénovation de l’immeuble de la rue des Tanneurs, à Montréal.'),
                    (-95, 'Facture finale de 45 990,00 $ (40 000,00 $ plus TPS 2 000,00 $ et TVQ 3 990,00 $) transmise.'),
                    (-60, 'Mise en demeure transmise à MARTIN Immobilier inc., restée sans réponse.'),
                    (-30, 'Demande introductive d’instance déposée à la Cour du Québec (chambre civile) et signifiée.'),
                    (-7, 'Défense de MARTIN Immobilier inc. reçue : contestation de la réception de l’ouvrage, demande d’expertise.')],
    'pieces': [('P-1 - Contrat d’entreprise.pdf', 'Contrat d’entreprise', ['Entre DURAND Construction inc. et MARTIN Immobilier inc.',
                                                                        'Objet : rénovation de l’immeuble de la rue des Tanneurs, à Montréal.',
                                                                        'Prix forfaitaire : 135 000,00 $ avant taxes, payable selon l’avancement des travaux.',
                                                                        'Réception de l’ouvrage : procès-verbal signé par les deux parties, réserves éventuelles listées.']),
               ('P-2 - Proces-verbal de reception.pdf', 'Procès-verbal de réception de l’ouvrage', [
                   'Ouvrage reçu avec deux réserves mineures (peinture du hall, réglage d’une porte).', 'Signé par les deux parties.']),
               ('P-3 - Mise en demeure.pdf', 'Mise en demeure', ['Nous vous mettons en demeure de payer la somme de 45 990,00 $ dans les dix jours.',
                                                                 'À défaut, notre cliente s’adressera à la Cour du Québec sans autre avis.']),
               ('Defense - MARTIN Immobilier.pdf', 'Défense de MARTIN Immobilier inc. (acte de procédure reçu)', [
                   'MARTIN Immobilier inc. soutient que l’ouvrage n’a pas été reçu.', 'Elle demande une expertise et le rejet de la demande.'])],
}
CABINET_QC = {'nom': '[Votre cabinet]', 'avocate': 'Me [Votre nom]', 'adresse': '000, rue des Tanneurs, Montréal (Québec) H0H 0H0',
              'telephone': '514 555-0100'}
COURRIEL_QC = {'de': 'Jean DURAND <direction@durand-construction.example.test>', 'objet': 'DURAND c. MARTIN — entente à l’amiable ?',
               'texte': 'Maître,\n\nSi MARTIN Immobilier propose de payer 38 000 $ tout de suite, faut-il accepter ? J’aimerais en discuter avec vous.\n\nJean DURAND'}
EXEMPLE_QC = (
    'Objet : proposition de règlement de MARTIN Immobilier inc. — DURAND Construction inc. c. MARTIN Immobilier inc. (Cour du Québec, chambre civile)\n\n'
    'Monsieur,\n\n'
    'Vous me demandez s’il faut accepter un paiement immédiat de 38 000 $ si MARTIN Immobilier inc. le propose.\n\n'
    'Notre demande porte sur 45 990,00 $, soit le solde des travaux de l’immeuble de la rue des Tanneurs : 40 000,00 $, plus la TPS (2 000,00 $) '
    'et la TVQ (3 990,00 $), selon le contrat d’entreprise (pièce P-1). Le procès-verbal de réception de l’ouvrage a été signé par les deux parties, '
    'avec deux réserves mineures (pièce P-2) : c’est l’élément central du dossier, car MARTIN Immobilier inc. soutient dans sa défense que '
    'l’ouvrage n’a pas été reçu et demande une expertise.\n\n'
    'Accepter 38 000 $ reviendrait à renoncer à 7 990 $, soit environ 17 % de la réclamation, en échange d’un paiement immédiat et de la fin du '
    'litige : pas d’expertise, pas d’attente du jugement ni de son exécution. Refuser, c’est viser la totalité, avec les intérêts et les frais de '
    'justice, mais avec le délai d’une expertise si elle a lieu.\n\n'
    'Je vous recommande de ne pas refuser d’emblée : une contre-proposition autour de [À COMPLÉTER : montant que vous jugez acceptable], payable '
    'dans les huit jours, avec une transaction qui règle aussi le sort des deux réserves, me paraît le meilleur équilibre.\n\n'
    'Je vous propose d’en discuter [À COMPLÉTER : date du rendez-vous]. Aucune réponse ne sera transmise à MARTIN Immobilier inc. sans votre accord.\n\n'
    'Veuillez agréer, Monsieur, l’expression de mes salutations distinguées.\n\n'
    'Me [Votre nom]\n[Votre cabinet]')


def droit_premier(desk, demande=None):
    """Droit du dossier fictif : celui demandé (France, Québec, ou un droit « cadrage seulement »), sinon celui du cabinet ; jamais une
    écriture."""
    from . import premiere_impression56121 as PE
    demande = PE.code_premier(demande)
    if demande in DROITS_PREMIER or PE.autre_droit(demande):
        return demande
    try:
        from .juridiction56120 import droit_cabinet
        code = droit_cabinet(desk)
    except Exception:   # noqa: BLE001
        code = 'FR'
    return code if (code in DROITS_PREMIER or PE.autre_droit(code)) else 'FR'


def droit_valide(demande):
    """5.6.121 (lot PE) : droit accepté pour le dossier fictif (France, Québec, ou un droit « cadrage seulement »)."""
    from . import premiere_impression56121 as PE
    code = PE.code_premier(demande)
    return code in DROITS_PREMIER or PE.autre_droit(code)


def message(code):
    return MESSAGES.get(str(code).split(':')[0]) or 'Action refusée.'


def brancher_prise_en_charge(fonction):
    """Point d'appel du lot PC (raccordé à la réunion) : ``fonction(desk, acteur, intention, cible)`` → dict avec ``texte``."""
    _PRISE_EN_CHARGE['fonction'] = fonction if callable(fonction) else None


# ================================================================================================ premier lancement
def stockage_configure(config):
    """Même règle que ``poste.first_run`` et l'encadré de Paramètres : un dossier local, un stockage en ligne ou un Nextcloud réel."""
    nc = (config or {}).get('nextcloud') or {}
    return bool(nc.get('local_path') or nc.get('stockage_cloud') or nc.get('webdav_url')) or 'example.com' not in str(nc.get('url', 'example.com'))


def _nombre_dossiers(config):
    try:
        from .common import load_matters
        return len(load_matters(config))
    except Exception:   # noqa: BLE001 — registre illisible : compté vide
        return 0


def espace(config):
    state = str((config or {}).get('state_dir') or '')
    if not state:
        raise Stop('configuration_introuvable')
    return Path(state) / NOM_ESPACE


def deja_vu(config):
    try:
        return (espace(config) / MARQUE_VU).is_file()
    except Stop:
        return True


def marquer_vu(config, owner=''):
    rac = espace(config)
    rac.mkdir(parents=True, exist_ok=True)
    p = rac / MARQUE_VU
    if not p.exists():
        p.write_text(json.dumps({'le': time.strftime('%Y-%m-%dT%H:%M:%S'), 'par': str(owner)[:80]}, ensure_ascii=False), encoding='utf-8')


def a_montrer(config):
    """Cabinet neuf : aucun stockage réglé, aucun dossier, premier écran jamais quitté."""
    return not stockage_configure(config) and not _nombre_dossiers(config) and not deja_vu(config)


def redirection(config, prefix, path, args):
    """``/`` sans paramètre d'un cabinet neuf → premier écran (raccord de ``web440.route``) ; sinon None."""
    if path != '/' or args or not a_montrer(config):
        return None
    try:   # 5.6.122 (AD6) : un cabinet neuf démarre sur le socle (messagerie, dossiers, rédaction, agenda et délais)
        from .socle56122 import initialiser
        initialiser(config)
    except Exception:   # noqa: BLE001 — le premier écran passe avant ce réglage
        pass
    return prefix + PAGE


# ================================================================================================ PL5 : dossier de travail local
def _poste_actif():
    try:
        return bool(json.loads(Path(os.environ.get('AXIORHUB_AUTH_FILE') or '').read_text(encoding='utf-8')).get('poste'))
    except (OSError, ValueError, TypeError):
        return False


def dossier_par_defaut(config, poste=False):
    """Poste : « Documents/AxiorHub - Dossiers » de la personne ; serveur : à côté du dossier d'état, dans les données d'AxiorHub."""
    if poste:
        home = Path(os.environ.get('AXIORHUB_POSTE_HOME') or Path.home()).expanduser().absolute()
        documents = home / 'Documents'
        return (documents if documents.is_dir() or sys.platform in ('win32', 'darwin') else home) / 'AxiorHub - Dossiers'
    return espace(config).parent.parent / 'dossiers-du-cabinet'


def trouver_config(config):
    """Fichier de configuration de ce cabinet, sans l'environnement d'une requête : candidat dont ``state_dir`` est celui du cabinet."""
    state = str((config or {}).get('state_dir') or '')
    if not state:
        return None
    s = Path(state)
    for p in (s.parent / 'config.json', s / 'configuration567' / 'config.json'):
        try:
            if p.is_file() and Path(str(json.loads(p.read_text(encoding='utf-8')).get('state_dir') or '')).resolve() == s.resolve():
                return p
        except (OSError, ValueError):
            continue
    return None


def assurer_dossier_local(desk, env, poste=False, owner='cabinet'):
    """Aucun stockage réglé : crée le dossier de travail local (et ses racines) et l'enregistre ; sinon rien. Rend ``{'cree', 'chemin'}``."""
    if stockage_configure(desk.c):
        nc = desk.c.get('nextcloud') or {}
        return {'cree': False, 'chemin': str(nc.get('local_path') or '')}
    if not isinstance(env, dict) or not env.get('axiorhub.config_path'):
        raise Stop('configuration_introuvable')
    chemin = dossier_par_defaut(desk.c, poste)
    racines = [str(r) for r in ((desk.c.get('nextcloud') or {}).get('roots') or ['/Dossiers'])]
    try:
        chemin.mkdir(parents=True, exist_ok=True)
        for r in racines:
            parties = [x for x in r.split('/') if x and x not in ('.', '..')]
            if parties:
                chemin.joinpath(*parties).mkdir(parents=True, exist_ok=True)
    except OSError:
        raise Stop('dossier_local_impossible') from None
    from .config567 import save, _path, _read_text
    revision = int(json.loads(_read_text(_path(env))).get('config_revision567', 0))
    save(desk, {'revision': revision, 'values': {'nextcloud.local_path': str(chemin)}}, env)
    desk.c['nextcloud'] = {**(desk.c.get('nextcloud') or {}), 'local_path': str(chemin)}
    desk.audit('premier56121_dossier_local_cree', {'par': str(owner)[:80]})
    return {'cree': True, 'chemin': str(chemin)}


def stockage_premier_usage(desk):
    """Appelé par ``docrequest520.run`` avant le premier dépôt : seulement quand AUCUN stockage n'est réglé (installation neuve) ; un
    cabinet configuré n'est jamais touché. Sans fichier de configuration retrouvé, rien n'est fait (le message habituel reste)."""
    if stockage_configure(desk.c):
        return None
    chemin = trouver_config(desk.c)
    if chemin is None:
        return None
    try:
        return assurer_dossier_local(desk, {'axiorhub.config_path': str(chemin)}, _poste_actif(), 'premier_document')
    except Stop:
        return None


# ================================================================================================ IA disponible (PL3, PL4)
def _choix(desk):
    brut = desk.settings(CLE_CHOIX, {}) or {}
    return brut if isinstance(brut, dict) else {}


def _hote_local(url):
    hote = (urlsplit(str(url or '')).hostname or '').lower()
    if hote in ('localhost', '127.0.0.1', '::1'):
        return True
    try:
        return ipaddress.ip_address(hote).is_loopback
    except ValueError:
        return False


def _candidats_locaux(config):
    out = []
    try:
        from .redaction56121 import config_locale
        out.append(config_locale(config))
    except Exception:   # noqa: BLE001 — aucun modèle local réglé
        pass
    try:
        from . import moteur56118 as M
        f = M.fournisseur(config)
        if f and f.get('enabled', True) and f.get('model') and M.est_local({**f, 'provider_type': M.TYPE}):
            out.append({**f, 'provider_id': M.ID, 'provider_type': M.TYPE})
    except Exception:   # noqa: BLE001
        pass
    return out


def _sonder(cfg):
    """Le modèle répond-il à la liste des modèles ? (aucun texte envoyé, délai court, mémoire de 15 secondes)."""
    genre = str(cfg.get('provider_type') or cfg.get('type') or 'ollama')
    cle = (genre, str(cfg.get('url')), str(cfg.get('model')))
    vu = _SONDE_IA.get(cle)
    if vu and time.monotonic() - vu[0] < 15:
        return vu[1]
    ok = False
    try:
        if genre == 'openai_local':
            from . import moteur56118 as M
            d = M.client(cfg, DELAI_SONDE).json('GET', '/v1/models')
            noms = [str(x.get('id') or '') for x in (d.get('data') or []) if isinstance(x, dict)]
        else:
            d = HTTP(cfg['url'], local_only=True, timeout=DELAI_SONDE, local_hosts=tuple(cfg.get('local_hosts') or ())).json('GET', '/api/tags')
            noms = [str(x.get('name') or x.get('model') or '') for x in (d.get('models') or []) if isinstance(x, dict)]
        modele = str(cfg.get('model') or '')
        ok = bool(modele) and any(n == modele or n == modele + ':latest' or n.split(':')[0] == modele for n in noms)
    except Exception:   # noqa: BLE001 — injoignable, refusé ou réponse invalide : pas prête
        ok = False
    if len(_SONDE_IA) > 32:
        _SONDE_IA.clear()
    _SONDE_IA[cle] = (time.monotonic(), ok)
    return ok


def ia_prete(desk):
    """{'prete', 'source' (locale | cabinet | externe | ''), 'libelle', 'cfg'} — jamais un fournisseur externe sans choix explicite."""
    choix = _choix(desk)
    if choix.get('mode') == 'serveur':   # 5.6.121 (lot P12, PL6) : moteur du serveur du cabinet, choisi explicitement
        from . import moteur_serveur56121 as MS
        if MS.etat_poste(desk).get('disponible'):
            return {'prete': True, 'source': MS.SOURCE, 'libelle': MS.LIBELLE, 'cfg': None}
    if choix.get('mode') == 'fournisseur' and choix.get('fournisseur') and choix.get('consentement'):
        from .redaction56121 import fournisseurs_externes
        if choix['fournisseur'] in {x[0] for x in fournisseurs_externes(desk.c)}:
            return {'prete': True, 'source': 'externe', 'fournisseur': choix['fournisseur'],
                    'libelle': 'Le fournisseur que vous avez choisi (%s), textes pseudonymisés' % choix['fournisseur'], 'cfg': None}
    for cfg in _candidats_locaux(desk.c):
        if _sonder(cfg):
            local = _hote_local(cfg.get('url'))
            return {'prete': True, 'source': 'locale' if local else 'cabinet',
                    'libelle': 'Votre IA, sur ce poste' if local else 'L’IA du cabinet, sur votre réseau', 'cfg': cfg}
    return {'prete': False, 'source': '', 'libelle': '', 'cfg': None}


# ================================================================================================ PL1, PL4 : préparer ce poste
def _go(x):
    try:
        return ('%.1f' % float(x)).rstrip('0').rstrip('.').replace('.', ',') + ' Go'
    except (TypeError, ValueError):
        return '?'


# 5.6.122 (AD15) : ce que ce poste permet, écrit noir sur blanc (même texte que docs/CHOIX-MODELE-IA.md) ; un service externe n'est
# jamais activé d'ici : il se relie dans Paramètres › IA, avec l'accord du cabinet
_EXTERNE = ('Pour la rédaction longue et l’analyse fine, si cela ne suffit pas, reliez un abonnement (ChatGPT, Mistral) ou une clé d’API '
            '(Claude, OpenRouter) dans Paramètres › IA, en choisissant l’option de non-conservation des données quand le fournisseur la propose ; '
            'les textes envoyés sont pseudonymisés.')
CONSEILS = {
    'legere': 'Ce poste fait tourner un modèle d’environ 9 milliards de paramètres : bien pour les courriels, les résumés, le tri et les '
              'brouillons courts. ' + _EXTERNE,
    'moyenne': 'Ce poste fait tourner un modèle jusqu’à 14 milliards de paramètres : bien pour la plupart des courriers, notes et projets. ' + _EXTERNE,
    'forte': 'Ce poste fait tourner les grands modèles locaux (24 à 35 milliards de paramètres) : rédaction longue et analyse fine sur le '
             'poste, sans rien envoyer à l’extérieur.',
    'trop_faible': 'Ce poste n’a pas assez de mémoire pour un modèle local utile : utilisez l’IA du serveur du cabinet, ou reliez un abonnement '
                   '(ChatGPT, Mistral) ou une clé d’API (Claude, OpenRouter) avec l’option de non-conservation des données.',
    'inconnue': 'Machine non mesurée : « Configurer l’IA locale » mesure la mémoire et propose le bon modèle.',
}


def mesurer(desk):
    """Mesure de la machine (sans réseau), mode recommandé et installation proposée. Jamais d'exception."""
    from . import ia_locale56108 as L
    try:
        m = L.evaluer_machine('', True, sonde=SONDE)
    except Exception:   # noqa: BLE001
        m = {'classe': 'inconnue', 'ram_go': None, 'vram_go': None, 'disque_libre_go': None, 'cartes': [], 'explication': ''}
    ram, vram = float(m.get('ram_go') or 0), float(m.get('vram_go') or 0)
    classe = m.get('classe') or 'inconnue'
    trop_faible = classe != 'inconnue' and ram < RAM_MIN_GO and vram < VRAM_MIN_GO
    mode = 'trop_faible' if trop_faible else classe
    libelles = {'legere': 'IA locale légère', 'moyenne': 'IA locale moyenne', 'forte': 'IA locale forte',
                'trop_faible': 'Poste trop faible pour l’IA locale', 'inconnue': 'Machine non mesurée'}
    out = {'classe': classe, 'mode': mode, 'mode_libelle': libelles.get(mode, mode), 'trop_faible': trop_faible,
           'ram': _go(ram) if ram else '', 'vram': _go(vram) if vram else '', 'disque': _go(m.get('disque_libre_go')) if m.get('disque_libre_go') else '',
           'cartes': [str(c.get('nom') or '')[:80] for c in (m.get('cartes') or []) if isinstance(c, dict)][:4], 'explication': str(m.get('explication') or ''),
           'installation': None, 'conseil': CONSEILS.get(mode, '')}
    if trop_faible:
        return out
    try:
        from . import moteur56118 as M
        from . import installation_moteur56118 as I
        proposes = M.modeles_proposes(M.version_installation(desk.c), classe, max(ram, vram), carte=bool(I.carte_graphique(desk.c)[0]), cumul=m.get('vram_cumul_go'))
        cle = next((k for k, d in proposes if d), proposes[0][0] if proposes else '')
        if cle:
            r = I.recapitulatif(desk, cle)
            out['installation'] = {'modele': cle, 'nom': r['nom'], 'taille': _go(r['reste'] / 1e9), 'libre': _go(r['libre'] / 1e9),
                                   'durees': ['environ %d min à %s' % (minutes, debit) for debit, minutes in r['durees']],
                                   'peut': r['peut'], 'motifs': [I.message(x) for x in r['motifs']], 'deja': r['reste'] == 0}
    except Exception:   # noqa: BLE001 — installation non proposée ici (plateforme, serveur) : le message général reste
        out['installation'] = None
    return out


def suivi_installation(desk):
    """Progression de l'installation demandée et résultat de l'essai court, en clair."""
    try:
        from . import installation_moteur56118 as I
        from . import moteur56118 as M
        e_ = I.etat(desk)
    except Exception:   # noqa: BLE001
        return None
    t = e_.get('travail') or {}
    if not t:
        return None
    out = {'etat': t.get('etat', ''), 'pourcent': e_.get('pourcent', 0), 'message': e_.get('message', ''), 'essai': ''}
    if t.get('etat') == 'termine':
        essai = ((M.fournisseur(desk.c) or {}).get('essai') or {})
        if (essai.get('fonctions') or {}).get('conversation'):
            ms = essai.get('duree_conversation_ms') or 0
            out['essai'] = 'Essai réussi : votre IA a répondu en %s secondes. Elle rédigera vos brouillons sur ce poste.' % (
                ('%.1f' % (ms / 1000)).replace('.', ','))
        else:
            out['essai'] = 'Installation terminée, mais l’essai court n’a pas abouti : ouvrez Paramètres › IA pour voir le détail.'
    elif t.get('etat') in ('echec', 'annule'):
        out['message'] = I.message(t.get('erreur') or '') if t.get('erreur') else 'Installation interrompue.'
    return out


def installer(desk, owner, role):
    """« Installer » après le récapitulatif : travail d'installation existant (téléchargement, contrôle, démarrage, essai court)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    m = mesurer(desk)
    inst = m.get('installation')
    if not inst or not inst.get('modele'):
        raise Stop('modele_non_propose')
    from . import unsloth_poste56122 as U
    if U.moteur_par_defaut(desk) == 'unsloth':              # 5.6.127 : Unsloth Studio et le modèle choisi d'après la machine, en un clic
        return U.installer_en_un_clic(desk, owner, role)
    from . import installation_moteur56118 as I
    return I.demander(desk, owner, role, {'modele': inst['modele'], 'confirme': '1'})


def fournisseurs(desk):
    try:
        from .redaction56121 import fournisseurs_externes
        return [{'id': pid, 'libelle': lib} for pid, lib in fournisseurs_externes(desk.c)]
    except Exception:   # noqa: BLE001
        return []


def enregistrer_choix(desk, owner, role, data):
    """PL4 : « IA du cabinet » (réglage existant) ou fournisseur nommé avec consentement explicite ; « aucun » efface le choix."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    mode = str(data.get('mode') or '')
    if mode not in ('fournisseur', 'aucun', 'serveur'):
        raise Stop('choix_invalide')
    if mode == 'serveur':   # 5.6.121 (lot P12, PL6) : le serveur du cabinet doit répondre maintenant (poste relié, moteur prêt)
        from . import moteur_serveur56121 as MS
        e_ = MS.etat_poste(desk, frais=True)
        if not e_.get('relie'):
            raise Stop('poste_non_relie')
        if not e_.get('disponible'):
            raise Stop(e_.get('motif') or 'serveur_non_pret')
        desk.setting(CLE_CHOIX, {'mode': 'serveur', 'le': time.strftime('%Y-%m-%dT%H:%M:%S'), 'par': str(owner)[:80]})
        desk.audit('premier56121_choix', {'mode': 'serveur', 'par': str(owner)[:80]})
        return {'ok': True, 'message': 'Choix enregistré : l’IA du serveur du cabinet rédigera pour ce poste, par sa liaison chiffrée.'}
    if mode == 'aucun':
        desk.setting(CLE_CHOIX, {})
        desk.audit('premier56121_choix', {'mode': 'aucun', 'par': str(owner)[:80]})
        return {'ok': True, 'message': 'Choix retiré : aucun texte ne part hors du cabinet.'}
    from .redaction56121 import _mode_politique
    if _mode_politique(desk.c) == 'local_strict':
        raise Stop('externe_interdit_local_strict')
    pid = str(data.get('fournisseur') or '')
    if pid not in {f['id'] for f in fournisseurs(desk)}:
        raise Stop('fournisseur_non_pret')
    if data.get('consentement') not in (True, '1', 'oui', 'on', 'yes'):
        raise Stop('consentement_requis')
    desk.setting(CLE_CHOIX, {'mode': 'fournisseur', 'fournisseur': pid, 'consentement': True, 'le': time.strftime('%Y-%m-%dT%H:%M:%S'),
                             'par': str(owner)[:80]})
    desk.audit('premier56121_choix', {'mode': 'fournisseur', 'fournisseur': pid, 'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Choix enregistré : les textes partiront chez %s, pseudonymisés, et ce sera dit à chaque travail.' % pid}


# ================================================================================================ PL3 : dossier fictif
def donnees_fictives(droit='FR'):
    """Courriel, dossier DOS-001 et pièces fictifs de la démo (``demo56107_donnees``), lus tels quels ; 5.6.121 (lot QA, QA2) : variante
    québécoise (``droit='CA-QC'``) avec les mêmes noms fictifs. ``droit`` et ``reference`` de chaque pièce (« Pièce n° 2 », « Pièce P-2 »)."""
    from . import demo56107
    from . import premiere_impression56121 as PE
    if PE.autre_droit(droit):   # 5.6.121 (lot PE) : dossier fictif neutre, dans la langue du droit
        return PE.donnees_neutres(droit, demo56107.aujourdhui(), DOSSIER_FICTIF)
    if droit == 'CA-QC':
        jour = demo56107.aujourdhui()
        d = DOSSIER_QC
        chrono = [((jour + timedelta(days=int(j))).strftime('%Y-%m-%d'), str(t)) for j, t in d['chronologie']]
        pieces = [{'numero': n, 'fichier': p[0], 'titre': p[1], 'texte': ' '.join(p[2]),
                   'reference': ('Pièce P-%d' % n) if p[0].startswith('P-') else 'Acte de procédure reçu'} for n, p in enumerate(d['pieces'], 1)]
        return {'droit': 'CA-QC', 'cabinet': dict(CABINET_QC),
                'dossier': {'id': d['id'], 'titre': d['titre'], 'client': d['client'], 'juridiction': d['juridiction'], 'rg': '', 'resume': d['resume'],
                            'chronologie': chrono, 'adverses': list(d['adverses'])},
                'courriel': dict(COURRIEL_QC), 'pieces': pieces, 'autres': []}
    cab = json.loads((demo56107.DONNEES / 'cabinet.json').read_text(encoding='utf-8'))
    # premier essai : le brouillon est signé par l'avocat lui-même (emplacements), jamais par le cabinet fictif de la démo, dont le nom
    # rejoint celui du client DURAND et prêterait à confusion
    cab.update({'avocate': 'Me [Votre nom]', 'nom': '[Votre cabinet]'})
    dossier = next(d for d in cab['dossiers'] if d['id'] == DOSSIER_FICTIF)
    brut = (demo56107.DONNEES / 'courriels' / COURRIEL_FICTIF).read_text(encoding='utf-8').replace('\r\n', '\n')
    tete, _sep, texte = brut.partition('\n\n')
    msg = {k.strip(): v.strip() for k, _s, v in (ligne.partition(':') for ligne in tete.split('\n')) if _s}
    texte = texte.strip()
    jour = demo56107.aujourdhui()
    chrono = [((jour + timedelta(days=int(j))).strftime('%d/%m/%Y'), str(t)) for j, t in dossier.get('chronologie') or []]
    pieces = [{'numero': n, 'fichier': p[0], 'titre': p[1], 'texte': ' '.join(p[2]), 'reference': 'Pièce n° %d' % n}
              for n, p in enumerate(dossier.get('pieces') or [], 1)]
    autres = [d['titre'] for d in cab['dossiers'] if d['id'] != DOSSIER_FICTIF and re.search('ZORVAL|KERVILAC', d['titre'])][:3]
    return {'droit': 'FR', 'cabinet': cab['cabinet'], 'dossier': {'id': dossier['id'], 'titre': dossier['titre'], 'client': dossier['client'],
                                                   'juridiction': dossier.get('juridiction', ''), 'rg': dossier.get('rg', ''),
                                                   'resume': dossier.get('resume', ''), 'chronologie': chrono, 'adverses': dossier.get('adverses', [])},
            'courriel': {'de': msg.get('From', ''), 'objet': msg.get('Subject', ''), 'texte': texte}, 'pieces': pieces, 'autres': autres}


def messages_modele(d, consigne=''):
    """Consigne de l'étape (sans aucun droit nommé : le cadrage du droit du dossier fictif s'y ajoute, ``cadrer``) et demande."""
    quebec = d.get('droit') == 'CA-QC'
    pieces = '\n'.join('%s — %s : %s' % (p.get('reference') or 'Pièce n° %d' % p['numero'], p['titre'], p['texte']) for p in d['pieces'])
    chrono = '\n'.join('- %s : %s' % x for x in d['dossier']['chronologie'])
    if d.get('neutre'):   # 5.6.121 (lot PE) : droit « cadrage seulement » — lettre dans la langue du droit, aucune institution ni article
        from . import premiere_impression56121 as PE
        langue = PE.langue_consigne(d['droit'])
        systeme = ('Vous préparez, pour un avocat, un PROJET de lettre qu’il relira avant tout envoi. Règles : ne rien inventer en dehors du '
                   'dossier fourni ; aucune juridiction, aucune institution ni aucun article de loi qui n’y figure pas ; citer les pièces par leur '
                   'référence (« %s ») ; écrire %s : …] quand une information manque ; aucune promesse de résultat ; lettre rédigée en %s juridique '
                   'sobre et clair, avec la devise du dossier ; texte brut, sans Markdown, sans titre de section en majuscules.') % (
            d['pieces'][0]['reference'] if d['pieces'] else '', PE.marque_completer(d['droit']), langue)
        demande = ('Travail confié : préparer la réponse de %s au courriel ci-dessous.\n\nCourriel reçu de %s — objet : %s\n%s\n\n'
                   'Dossier %s — %s (%s). Client : %s. Partie adverse : %s.\nRésumé : %s\nChronologie :\n%s\n\nPièces du dossier :\n%s\n\n'
                   'Rédigez, en %s, la lettre de réponse au client : une ligne d’objet, la formule d’appel, l’analyse de la proposition au regard du '
                   'dossier (montant réclamé, réception des travaux, défense de la partie adverse), les avantages et les risques d’accepter, une '
                   'recommandation, la prochaine étape, la formule de politesse et la signature (%s, %s).') % (
            d['cabinet'].get('avocate', ''), d['courriel']['de'], d['courriel']['objet'], d['courriel']['texte'], d['dossier']['id'],
            d['dossier']['titre'], d['dossier']['juridiction'], d['dossier']['client'], ', '.join(d['dossier']['adverses']), d['dossier']['resume'],
            chrono, pieces, langue, d['cabinet'].get('avocate', ''), d['cabinet'].get('nom', ''))
        if consigne:
            demande += '\n\nConsigne de l’avocat pour ce travail : ' + consigne
        return [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': demande}]
    systeme = ('Vous préparez, pour un avocat, un PROJET de lettre qu’il relira avant tout envoi. Règles : ne rien inventer en dehors '
               'du dossier fourni ; citer les pièces par %s ; écrire [À COMPLÉTER : …] quand une information manque ; '
               'aucune promesse de résultat ; français juridique sobre et clair ; texte brut, sans Markdown, sans titre de section en majuscules.') % (
        'leur cote (« pièce P-2 »)' if quebec else 'leur numéro (« pièce n° 2 »)')
    if quebec:
        demande = ('Travail confié : préparer la réponse de %s au courriel ci-dessous.\n\nCourriel reçu de %s — objet : %s\n%s\n\n'
                   'Dossier (mandat) %s — %s (%s). Cliente : %s. Partie adverse : %s.\nRésumé : %s\nChronologie :\n%s\n\nPièces du dossier :\n%s\n\n'
                   'Rédigez la lettre de réponse à la cliente : une ligne « Objet : … », la formule d’appel, l’analyse de la proposition au regard du '
                   'dossier (montant réclamé, taxes comprises, réception de l’ouvrage, défense de la partie adverse), les avantages et les risques '
                   'd’accepter, une recommandation, la prochaine étape, la formule de politesse et la signature (%s, %s).') % (
            d['cabinet'].get('avocate', ''), d['courriel']['de'], d['courriel']['objet'], d['courriel']['texte'], d['dossier']['id'],
            d['dossier']['titre'], d['dossier']['juridiction'], d['dossier']['client'], ', '.join(d['dossier']['adverses']).rstrip('.'),
            d['dossier']['resume'], chrono, pieces, d['cabinet'].get('avocate', ''), d['cabinet'].get('nom', ''))
    else:
        demande = ('Travail confié : préparer la réponse de %s au courriel ci-dessous.\n\nCourriel reçu de %s — objet : %s\n%s\n\n'
                   'Dossier %s — %s (%s, RG %s). Client : %s. Partie adverse : %s.\nRésumé : %s\nChronologie :\n%s\n\nPièces du dossier :\n%s\n\n'
                   'Rédigez la lettre de réponse au client : une ligne « Objet : … », la formule d’appel, l’analyse de la proposition au regard du '
                   'dossier (montant réclamé, réception des travaux, conclusions adverses), les avantages et les risques d’accepter, une '
                   'recommandation, la prochaine étape, la formule de politesse et la signature (%s, %s).') % (
            d['cabinet'].get('avocate', ''), d['courriel']['de'], d['courriel']['objet'], d['courriel']['texte'], d['dossier']['id'],
            d['dossier']['titre'], d['dossier']['juridiction'], d['dossier']['rg'], d['dossier']['client'], ', '.join(d['dossier']['adverses']),
            d['dossier']['resume'], chrono, pieces, d['cabinet'].get('avocate', ''), d['cabinet'].get('nom', ''))
    if consigne:
        demande += '\n\nConsigne de l’avocat pour ce travail : ' + consigne
    return [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': demande}]


def cadrer(config, d, messages):
    """5.6.121 (lot CJ) : cadrage du droit du dossier FICTIF (France ou Québec, même si le cabinet relève de l'autre) et de la nature
    « correspondance », posé avant l'envoi sur les trois chemins (le passage central ne le repose pas : marque déjà présente)."""
    from . import cadrage56121 as C
    return C.injecter(messages, C.cadre_de_config(config, None, 'correspondance', 'reponse', d.get('droit') or 'FR'))


def _nettoyer(texte):
    texte = re.sub(r'(?s)<think>.*?</think>', '', str(texte or ''))
    texte = re.sub(r'(?m)^\s*#{1,6}\s*', '', texte)
    texte = re.sub(r'\*\*(.+?)\*\*|__(.+?)__', lambda m: m.group(1) or m.group(2), texte)
    texte = re.sub(r'\n{3,}', '\n\n', texte.replace('\r\n', '\n'))
    return texte.strip()[:TEXTE_MAX]


def _rediger_local(cfg, messages, etape='premier_essai_reponse', longueur=MAX_JETONS, temperature=0.3, delai=DELAI_GENERATION):
    # Mêmes étapes que Model._feuille avant le modèle local (politique, bouclier, valeurs), comme la rédaction en direct (lot RD) ;
    # 5.6.121 (lot P12, PL6) : aussi le transport du moteur du serveur pour les postes (``moteur_serveur56121``), avec son étape
    from .redaction56121 import preparer_messages
    messages = preparer_messages(cfg, messages, etape)
    genre = str(cfg.get('provider_type') or cfg.get('type') or 'ollama')
    if genre == 'openai_local':
        from . import moteur56118 as M
        req = {'model': cfg['model'], 'messages': messages, 'max_tokens': longueur, 'temperature': temperature, 'stream': False}
        try:
            M._reflexion(cfg, req)
        except Exception:   # noqa: BLE001 — réglage de réflexion absent : requête simple
            pass
        d = M.client(cfg, delai).json('POST', '/v1/chat/completions', req)
        return str(((d.get('choices') or [{}])[0].get('message') or {}).get('content') or '')
    http = HTTP(cfg['url'], local_only=True, timeout=delai, local_hosts=tuple(cfg.get('local_hosts') or ()))
    d = http.json('POST', '/api/chat', {'model': cfg['model'], 'messages': messages, 'stream': False, 'think': False, 'keep_alive': '30m',
                                        'options': {'temperature': temperature, 'num_predict': longueur, 'num_ctx': 8192}})
    return str((d.get('message') or {}).get('content') or '')


def _rediger_externe(config, pid, messages, acteur):
    from .data_policy5689 import exiger
    from .model import Model
    from .redaction56121 import config_externe
    exiger(config, 'llm', pid, finalite='mail_drafting', acteur=acteur[0], role=acteur[1])
    m = Model(config_externe(config, pid))
    m.stage5689 = 'premier56121'
    return str(m.complete(messages, 0.3, MAX_JETONS) or '')


def _rediger_serveur(config, messages, acteur):
    """5.6.121 (lot P12, PL6) : rédaction confiée au moteur du serveur du cabinet (liaison chiffrée du compagnon, file du serveur)."""
    from .desk import Desk
    from .moteur_serveur56121 import rediger
    desk = Desk(config)
    try:
        return rediger(desk, messages, 'premier_essai_reponse', acteur, longueur=MAX_JETONS, temperature=0.3)
    finally:
        desk.db.close()


def construire_docx(texte, d, mode):
    from . import bibliotheque5639
    if d.get('neutre'):   # 5.6.121 (lot PE) : document dans la langue du droit du dossier fictif neutre
        from . import premiere_impression56121 as PE
        note_reel, note_simule, titre = PE.notes_docx(d['droit'])
        objet, langue = PE.debut_objet(d['droit']), d.get('langue') or 'en'
    else:
        note_reel, note_simule, titre = ('Projet préparé par AxiorHub sur un dossier fictif, à relire avant tout usage.',
                                         'Exemple préparé à l’avance pour le dossier fictif : aucune IA n’a rédigé ce texte.', 'dossier fictif')
        objet, langue = ('objet',), 'fr'
    paras = [('%s — %s' % (d['cabinet'].get('nom', ''), titre + ' ' + d['dossier']['id']), 'titre')]
    for bloc in [b.strip() for b in texte.split('\n\n') if b.strip()]:
        for ligne in bloc.split('\n'):
            if ligne.strip():
                paras.append((ligne.strip(), 'article' if ligne.strip().lower().startswith(objet) else 'texte'))
    paras.append((note_reel if mode == 'reel' else note_simule, 'note'))
    return bibliotheque5639.build_docx(paras, langue, notice=False)


class Travail:
    def __init__(self, ident, owner, rac, droit='FR'):
        self.id, self.owner, self.rac, self.droit = ident, owner, rac, droit
        self.etapes = [{'cle': c, 'libelle': l, 'etat': 'a_faire', 'detail': ''} for c, l in ETAPES]
        self.etat, self.mode, self.origine, self.texte, self.erreur, self.note = 'en_cours', '', '', '', '', ''
        self.debut, self.fin, self.valide, self.corrige, self.version = time.monotonic(), None, False, False, 0
        self.pieces, self.a_completer = [], 0

    def poser(self, cle, etat, detail=''):
        for x in self.etapes:
            if x['cle'] == cle:
                x['etat'], x['detail'] = etat, detail

    def public(self):
        return {'id': self.id, 'droit': self.droit, 'etat': self.etat, 'etapes': self.etapes, 'mode': self.mode, 'origine': self.origine, 'note': self.note,
                'texte': self.texte if self.etat == 'termine' else '', 'erreur': self.erreur, 'valide': self.valide, 'corrige': self.corrige,
                'pieces': self.pieces, 'a_completer': self.a_completer, 'document': self.etat == 'termine',
                'duree_s': round((self.fin or time.monotonic()) - self.debut, 1)}


def _pause():
    if PAUSE_ETAPE:
        time.sleep(PAUSE_ETAPE)


def _executer(t, config, ia, acteur, consigne):
    from . import premiere_impression56121 as PE
    try:
        d = donnees_fictives(t.droit)
        t.poser('courriel', 'en_cours')
        _pause()
        t.poser('courriel', 'fait', '« %s » — %s' % (d['courriel']['objet'], d['courriel']['de']))
        t.poser('pieces', 'en_cours')
        _pause()
        t.pieces = ['%s — %s' % (p['reference'], p['titre']) for p in d['pieces']]
        t.poser('pieces', 'fait', '%d pièces, résumé et chronologie du dossier %s' % (len(d['pieces']), d['dossier']['titre']))
        t.poser('redaction', 'en_cours', ia['libelle'] if ia['prete'] else 'Exemple préparé à l’avance')
        texte, mode = '', 'simule'
        messages = cadrer(config, d, messages_modele(d, consigne))
        if _PRISE_EN_CHARGE['fonction'] is not None and ia['prete']:
            try:
                r = _PRISE_EN_CHARGE['fonction'](None, acteur, 'reponse', {'type': 'courriel_fictif', 'courriel': d['courriel'], 'dossier': d['dossier'],
                                                                           'pieces': d['pieces'], 'consigne': consigne, 'espace': str(t.rac),
                                                                           'droit': d['droit']})
                texte = _nettoyer((r or {}).get('texte') if isinstance(r, dict) else '')
                mode = 'reel' if texte else mode
            except Exception:   # noqa: BLE001 — prise en charge indisponible : rédaction propre au premier écran
                texte = ''
        if not texte and ia['prete']:
            try:
                if ia['source'] == 'serveur':   # 5.6.121 (lot P12, PL6)
                    brut = _rediger_serveur(config, messages, acteur)
                else:
                    brut = (_rediger_externe(config, ia['fournisseur'], messages, acteur) if ia['source'] == 'externe'
                            else _rediger_local(ia['cfg'], messages))
                texte = _nettoyer(brut)
                from .fiabilite135 import passer   # 5.6.135 (LOI-4) : le premier essai n'échappe pas au verrou
                texte = passer(texte, 'Rédige un courriel. ' + str(consigne), [], [])['texte']
                mode = 'reel' if len(texte) >= 40 else 'simule'
            except Stop as ex:
                if ia['source'] == 'serveur':
                    from .moteur_serveur56121 import message as _message_serveur
                    t.note = _message_serveur(str(ex)) + ' Voici l’exemple préparé à l’avance.'
                else:
                    t.note = ('Votre IA n’a pas pu rédiger ce projet (%s) : voici l’exemple préparé à l’avance.' % _motif(str(ex)))
                texte = ''
            except Exception:   # noqa: BLE001
                t.note = 'Votre IA n’a pas pu rédiger ce projet : voici l’exemple préparé à l’avance.'
                texte = ''
        if mode != 'reel' or not texte:
            mode, texte = 'simule', (PE.exemple(d['droit']) if d.get('neutre') else EXEMPLE_QC if d['droit'] == 'CA-QC' else EXEMPLE)
            _pause()
        t.mode = mode
        t.origine = (('Rédigé par ' + ia['libelle'][0].lower() + ia['libelle'][1:]) if mode == 'reel'
                     else 'Exemple préparé à l’avance : aucune IA n’a rédigé ce texte')
        t.poser('redaction', 'fait', t.origine)
        t.poser('word', 'en_cours')
        raw = construire_docx(texte, d, mode)
        (t.rac / DOCX).write_bytes(raw)
        _pause()
        t.poser('word', 'fait', DOCX)
        t.poser('controle', 'en_cours')
        motif = PE.motif_piece(d['droit']) if d.get('neutre') else r'pi[eè]ce\s+P-(\d+)' if d['droit'] == 'CA-QC' else r'pi[eè]ce n°\s*(\d+)'
        cites = sorted({int(n) for n in re.findall(motif, texte, re.I) if 0 < int(n) <= len(d['pieces'])})
        t.a_completer = len(re.findall(re.escape(PE.marque_completer(d['droit'])) if d.get('neutre') else r'\[À COMPLÉTER', texte))
        _pause()
        t.poser('controle', 'fait', '%s ; %s' % (
            (('pièces citées : ' + ', '.join('P-%d' % n for n in cites)) if d['droit'] == 'CA-QC' else
             ('pièces citées : ' + ', '.join(str(n) for n in cites)) if d.get('neutre') else ('pièces citées : n° ' + ', '.join(str(n) for n in cites)))
            if cites else 'aucune pièce citée : à vérifier',
            ('%d point(s) à compléter' % t.a_completer) if t.a_completer else 'aucun point laissé à compléter'))
        t.texte, t.etat = texte, 'termine'
    except Exception as ex:   # noqa: BLE001 — le travail fictif ne fait jamais tomber la page
        t.etat, t.erreur = 'echec', 'Le travail fictif s’est interrompu (%s).' % type(ex).__name__
    finally:
        t.fin = time.monotonic()
        try:
            (t.rac / 'travail.json').write_text(json.dumps({k: v for k, v in t.public().items() if k != 'texte'}, ensure_ascii=False, indent=1),
                                                encoding='utf-8')
        except OSError:
            pass


def _motif(code):
    code = code.split(':')[0]
    return {'modele_local_injoignable': 'IA injoignable', 'connexion_http_indisponible': 'IA injoignable', 'delai_http_depasse': 'délai dépassé',
            'http_404': 'modèle absent'}.get(code, code.replace('_', ' '))


def lancer_travail(desk, owner, role, data):
    consigne = re.sub(r'\s+', ' ', str(data.get('consigne') or '')).strip()[:CONSIGNE_MAX]
    demande = str(data.get('droit') or '')
    if demande and not droit_valide(demande):   # 5.6.121 (lot PE) : France, Québec ou droit « cadrage seulement »
        raise Stop('droit_invalide')
    droit = droit_premier(desk, demande)   # 5.6.121 (lot QA, QA2) : dossier fictif seulement ; le droit du cabinet n'est jamais écrit ici
    ia = ia_prete(desk)
    ident = secrets.token_hex(12)
    rac = espace(desk.c) / ident
    rac.mkdir(parents=True, exist_ok=True)
    t = Travail(ident, owner, rac, droit)
    with _VERROU:
        if len(TRAVAUX) >= MAX_TRAVAUX:
            for k in sorted(TRAVAUX, key=lambda k: TRAVAUX[k].debut)[:MAX_TRAVAUX // 2]:
                TRAVAUX.pop(k, None)
        TRAVAUX[ident] = t
    marquer_vu(desk.c, owner)
    desk.audit('premier56121_travail_fictif', {'par': str(owner)[:80], 'ia': ia['source'] or 'exemple', 'droit': droit})
    config = dict(desk.c)
    threading.Thread(target=_executer, args=(t, config, ia, (owner, role), consigne), daemon=True, name='premier56121-travail').start()
    return {'id': ident, 'ia': {'prete': ia['prete'], 'libelle': ia['libelle']}, 'travail': t.public()}


def travail(ident, owner):
    t = TRAVAUX.get(str(ident or ''))
    if t is None or t.owner != owner:
        raise Stop('travail_introuvable')
    return t


def corriger(t, data):
    if t.etat != 'termine':
        raise Stop('travail_en_cours')
    texte = str(data.get('texte') or '').replace('\r\n', '\n').strip()
    if not texte:
        raise Stop('texte_vide')
    if len(texte) > TEXTE_MAX:
        raise Stop('texte_trop_long')
    d = donnees_fictives(t.droit)
    (t.rac / DOCX).write_bytes(construire_docx(texte, d, t.mode))
    t.texte, t.corrige, t.version = texte, True, t.version + 1
    if d.get('neutre'):   # 5.6.121 (lot PE) : marque « à compléter » de la langue du dossier fictif neutre
        from .premiere_impression56121 import marque_completer
        t.a_completer = len(re.findall(re.escape(marque_completer(d['droit'])), texte))
    else:
        t.a_completer = len(re.findall(r'\[À COMPLÉTER', texte))
    return {'ok': True, 'message': 'Vos corrections sont dans le document Word.', 'travail': t.public()}


def ouvrir_fichier(chemin):
    """Ouvre le document avec l'application du poste (Word, LibreOffice…) ; remplacée dans les essais automatiques."""
    if sys.platform == 'win32':
        os.startfile(str(chemin))   # noqa: S606 — fichier écrit par AxiorHub dans son espace, jamais un chemin reçu
    elif sys.platform == 'darwin':
        subprocess.Popen(['open', str(chemin)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        subprocess.Popen(['xdg-open', str(chemin)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


# ================================================================================================ état et routes
def etat(desk, owner, role, poste=False):
    ia = ia_prete(desk)
    admin = role == 'administrateur'
    out = {'premier': a_montrer(desk.c), 'stockage': stockage_configure(desk.c), 'dossiers': _nombre_dossiers(desk.c), 'admin': admin,
           'droit_cabinet': droit_premier(desk),
           'poste': bool(poste), 'ia': {'prete': ia['prete'], 'source': ia['source'], 'libelle': ia['libelle'], 'phrase': PHRASES_IA.get(ia['source'], '')}}
    if admin:
        out['machine'] = mesurer(desk) if not ia['prete'] else None
        out['installation_suivi'] = suivi_installation(desk)
        out['fournisseurs'] = fournisseurs(desk)
        c = _choix(desk)
        out['choix'] = {'mode': c.get('mode', ''), 'fournisseur': c.get('fournisseur', '')}
        if poste and (not ia['prete'] or ia['source'] == 'serveur'):   # 5.6.121 (lot P12, PL6) : le serveur du cabinet peut-il rédiger ?
            try:
                from .moteur_serveur56121 import etat_poste
                out['serveur'] = etat_poste(desk)
            except Exception:   # noqa: BLE001 — l'écran reste utilisable sans cette information
                out['serveur'] = None
    return out


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return route in ROUTES_GET
    if method != 'POST' or route not in ROUTES_POST:
        return False
    return role == 'administrateur' or route not in ROUTES_ADMIN


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
    poste = bool((auth or {}).get('poste'))
    try:
        if route not in ROUTES_GET + ROUTES_POST:
            raise Stop('route_inconnue')
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if role in ROLES and method == 'POST' else 'route_inconnue')
        if method in ('GET', 'HEAD'):
            if route == 'etat':
                return _out(etat(desk, owner, role, poste))
            t = travail((args or {}).get('id'), owner)
            if route == 'suivre':
                return _out({'travail': t.public()})
            p = t.rac / DOCX
            if t.etat != 'termine' or not p.is_file():
                raise Stop('document_absent')
            return {'status': '200 OK', 'kind': 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', 'body': p.read_bytes(),
                    'headers': [('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff'),
                                ('Content-Disposition', 'attachment; filename="%s"' % DOCX)]}
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'travail':
            return _out(lancer_travail(desk, owner, role, data))
        if route == 'vu':
            marquer_vu(desk.c, owner)
            return _out({'ok': True})
        if route == 'dossier_local':
            marquer_vu(desk.c, owner)
            r = assurer_dossier_local(desk, env, poste, owner)
            return _out({**r, 'suite': prefix + '/dossiers', 'message': ('Dossier de travail créé sur ce poste : %s' % r['chemin']) if r['cree']
                         else 'Vos dossiers sont déjà rangés : rien n’a été changé.'})
        if route == 'installer':
            return _out(installer(desk, owner, role))
        if route == 'choix':
            return _out(enregistrer_choix(desk, owner, role, data))
        t = travail(data.get('id'), owner)
        if route == 'corriger':
            return _out(corriger(t, data))
        if route == 'valider':
            if t.etat != 'termine':
                raise Stop('travail_en_cours')
            t.valide = True
            return _out({'ok': True, 'message': 'Brouillon validé. Il reste dans l’espace d’essai : rien n’a été envoyé.', 'travail': t.public()})
        if not poste:
            raise Stop('ouverture_poste_seulement')
        if t.etat != 'termine':
            raise Stop('travail_en_cours')
        try:
            ouvrir_fichier(t.rac / DOCX)
        except OSError:
            raise Stop('ouverture_impossible') from None
        return _out({'ok': True, 'message': 'Le document s’ouvre dans votre traitement de texte.'})
    except Stop as ex:
        code = str(ex).split(':')[0]
        texte = MESSAGES.get(code)
        if texte is None:
            for module in ('installation_moteur56118', 'config567', 'moteur_serveur56121'):
                try:
                    texte = getattr(__import__('agent.' + module, fromlist=['MESSAGES']), 'MESSAGES', {}).get(code)
                except Exception:   # noqa: BLE001
                    texte = None
                if texte:
                    break
        return _out({'error': code, 'message': texte or message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


# ================================================================================================ page
def _carte(cle, titre, texte, bouton, attrs):
    return ('<article class="pl121-carte" data-pl121-carte="%s"><h2>%s</h2><p>%s</p>%s</article>' % (e(cle), e(titre), e(texte), bouton % attrs))


def _choix_droit_html(desk, prefix, admin, droit):
    """5.6.121 (lot QA, QA2) : « Vous exercez en France / au Québec » ; le droit du cabinet n'est changé qu'après « ce qui change »."""
    from .juridiction56120 import droit_cabinet, libelle_affiche
    from . import premiere_impression56121 as PE
    cabinet = droit_cabinet(desk)
    options = (('FR', 'en France'), ('CA-QC', 'au Québec'))
    if PE.autre_droit(cabinet):   # 5.6.121 (lot PE) : le droit du cabinet d'abord, puis France et Québec
        options = ((cabinet, PE.LIEU[cabinet]),) + options
    elif PE.autre_droit(droit):
        options = options + ((droit, PE.LIEU[droit]),)
    radios = ''.join('<label class="pl121-droit-choix"><input type="radio" name="droit" value="%s"%s> <span>%s</span></label>' % (
        code, ' checked' if code == droit else '', e(lib)) for code, lib in options)
    note = ''
    if droit != cabinet:
        note = ('<p class="pl121-muet" data-pl121-droit-note><span>Seul le dossier fictif suit ce choix. Droit applicable de votre cabinet :</span> '
                '<strong>%s</strong>.</p>') % e(libelle_affiche(cabinet))
        if admin:
            note += ('<p><a class="ax-btn ghost" data-pl121-droit-cabinet href="%s">Régler aussi le cabinet : %s (voir ce qui change, puis confirmer)</a></p>') % (
                e(prefix + '/parametres?rubrique=cabinet&droit56120=%s#juridiction56120' % droit, quote=True), e(libelle_affiche(droit)))
        else:
            note += '<p class="pl121-muet">Seul l’administrateur peut changer le droit applicable du cabinet.</p>'
    return ('<form class="pl121-droit" method="get" action="%s" data-pl121-droit-form><fieldset><legend>Vous exercez</legend>%s'
            '<button type="submit" class="ax-btn ghost pl121-droit-ok">Afficher</button></fieldset>%s</form>') % (
        e(prefix + PAGE, quote=True), radios, note)


def _droit_cabinet_premier(desk):
    try:
        from .juridiction56120 import droit_cabinet
        return droit_cabinet(desk)
    except Exception:   # noqa: BLE001
        return 'FR'


def _bandeau_premier(desk, droit):
    """5.6.121 (lot PE) : bandeau honnête si le dossier fictif ou le cabinet relève d'un droit « cadrage seulement »."""
    from . import premiere_impression56121 as PE
    cabinet = _droit_cabinet_premier(desk)
    code = droit if PE.autre_droit(droit) else cabinet
    return PE.bandeau_html(desk, 'premier', code=code)


def page_html(desk, prefix, owner, role, poste=False, droit=None):
    admin = role == 'administrateur'
    droit = droit_premier(desk, droit)
    if a_montrer(desk.c):   # 5.6.121 (lot PM3) : cabinet neuf → aucun courriel lu par l'assistant tant que le périmètre n'est pas choisi
        try:
            from .preferences56121 import marquer_nouveau
            marquer_nouveau(desk)
        except Exception:   # noqa: BLE001 — le premier écran s'affiche toujours
            pass
    p = e(prefix, quote=True)
    configurer = prefix + ('/guide-installation' if admin else '/parametres')
    d = donnees_fictives(droit)
    cartes = (
        _carte('fictif', 'Essayer sur un dossier fictif',
               'AxiorHub prépare la réponse au courriel de M. DURAND (dossier fictif %s) : vous relisez le brouillon, vous le corrigez ou vous le validez.' % DOSSIER_FICTIF,
               '<button type="button" class="ax-btn pl121-principal" data-pl121-fictif%s>Confier ce travail</button>', '')
        + _carte('dossier', 'Ouvrir un dossier',
                 'Vos propres dossiers. Pour commencer, il ne faut ni messagerie, ni Nextcloud, ni modèles Word : un dossier de travail est créé sur ce poste s’il n’existe pas.',
                 ('<button type="button" class="ax-btn ghost" data-pl121-dossier%s>Ouvrir un dossier</button>' if admin else
                  '<a class="ax-btn ghost" href="' + p + '/dossiers"%s>Ouvrir un dossier</a>'), '')
        + _carte('configurer', 'Configurer', 'Votre activité, vos honoraires, votre agenda, votre messagerie : le guide pas à pas, quand vous le souhaitez.',
                 '<a class="ax-btn ghost" href="%s" data-pl121-configurer>Configurer</a>', e(configurer, quote=True)))
    from . import premiere_impression56121 as PE
    cabinet = _droit_cabinet_premier(desk)
    cadrage = PE.autre_droit(droit) or PE.autre_droit(cabinet)
    apport_droit = PE.apport_droit(cabinet if PE.autre_droit(cabinet) else droit)
    reglages = ''.join('<li class="pl121-reglage"><a href="%s"><strong>%s</strong><span>%s</span></a></li>' % (
        e(prefix + lien, quote=True), e(titre), e(apport_droit if (cadrage and c == 'droit') else apport)) for c, titre, apport, lien in REGLAGES)
    etapes = ''.join('<li data-pl121-etape="%s" data-etat="a_faire"><span class="pl121-puce" aria-hidden="true"></span><span class="pl121-lib">%s</span>'
                     '<span class="pl121-detail"></span></li>' % (e(c), e(l)) for c, l in ETAPES)
    autres = ('<p class="pl121-muet">Autres dossiers fictifs de la démonstration : %s.</p>' % e(' · '.join(d['autres']))) if d['autres'] else ''
    contexte = ('<details class="pl121-contexte" data-pl121-fictif-droit="%s"><summary>Le dossier fictif</summary><p><strong>%s</strong> — %s</p>'
                '<p data-pl121-juridiction>%s</p><p>%s</p>'
                '<p class="pl121-courriel"><span>Courriel reçu : « %s »</span><q>%s</q></p>%s'
                '</details>') % (e(d['droit'], quote=True), e(d['dossier']['titre']), e(d['dossier']['client']), e(d['dossier']['juridiction']),
                                 e(d['dossier']['resume']), e(d['courriel']['objet']), e(d['courriel']['texte']), autres)
    return (
        '<div class="pl121" id="pl121" data-pl121 data-admin="%s" data-poste="%s" data-guide="%s" data-droit="%s">'
        '<header class="pl121-tete"><h1>Bienvenue dans AxiorHub</h1><p class="pl121-lead">Confiez-lui un travail : il vous rend un brouillon à relire. '
        'Rien n’est envoyé sans vous.</p>%s%s'
        '<form class="pl121-confier" data-pl121-confier><label for="pl121-consigne">Confiez un travail</label><div class="pl121-ligne">'
        '<input id="pl121-consigne" name="consigne" maxlength="%d" autocomplete="off" placeholder="Préparer la réponse au courriel de M. DURAND (dossier fictif)">'
        '<button type="submit" class="ax-btn">Confier</button></div>'
        '<p class="pl121-muet">Pour ce premier essai, le travail porte sur le dossier fictif : précisez au besoin le ton ou un point à traiter.</p></form></header>'
        '<section class="pl121-cartes" aria-label="Pour commencer">%s</section>'
        '<p class="pl121-statut" role="status" aria-live="polite" data-pl121-statut></p>'
        '<section class="pl121-poste" data-pl121-poste hidden aria-label="Préparer ce poste"></section>'
        '<section class="pl121-travail" data-pl121-travail hidden aria-labelledby="pl121-titre-travail">'
        '<h2 id="pl121-titre-travail">AxiorHub prépare la réponse au courriel de M. DURAND</h2>%s'
        '<ol class="pl121-etapes" data-pl121-etapes>%s</ol>'
        '<div class="pl121-resultat" data-pl121-resultat hidden><h2 tabindex="-1" data-pl121-titre-resultat>Voici le brouillon : à vous de le relire</h2>'
        '<p class="pl121-origine" data-pl121-origine></p><p class="pl121-note" data-pl121-note hidden></p>'
        '<p class="pl121-temps" data-pl121-temps></p>'
        '<label class="pl121-etiquette" for="pl121-texte">Projet de réponse (vous pouvez le corriger ici)</label>'
        '<textarea id="pl121-texte" class="pl121-texte" rows="16" data-pl121-texte></textarea>'
        '<div class="pl121-actions">'
        '%s<a class="ax-btn ghost" data-pl121-telecharger href="#" download="%s">Télécharger le Word</a>'
        '<button type="button" class="ax-btn ghost" data-pl121-corriger>Enregistrer mes corrections</button>'
        '<button type="button" class="ax-btn" data-pl121-valider>Valider ce brouillon</button></div>'
        '<details class="pl121-pieces"><summary>Pièces utilisées</summary><ul data-pl121-pieces></ul></details></div>'
        '<div class="pl121-simule" data-pl121-simule hidden><p>Pour voir AxiorHub rédiger avec votre IA, préparez ce poste ci-dessus ; '
        'vous pouvez aussi parcourir le cabinet fictif complet (courriels, agenda, dossiers), dans une fenêtre séparée.</p>%s</div>'
        '</section>'
        '<section class="pl121-fin" data-pl121-fin hidden aria-labelledby="pl121-titre-fin"><h2 id="pl121-titre-fin" tabindex="-1">Et pour votre cabinet ?</h2>'
        '<p>Chaque réglage ajoute un travail qu’AxiorHub peut prendre en charge. Un clic pour y aller ; vous pourrez revenir ici ensuite.</p>'
        '<ul class="pl121-reglages">%s</ul><p><a href="%s/aujourdhui" class="ax-btn ghost">Aller à Aujourd’hui</a></p></section>'
        '<p class="pl121-plus-tard"><a href="%s/aujourdhui" data-pl121-plus-tard>Plus tard : aller à Aujourd’hui</a></p></div>'
    ) % ('1' if admin else '0', '1' if poste else '0', e(configurer, quote=True), e(droit, quote=True), _bandeau_premier(desk, droit),
         _choix_droit_html(desk, prefix, admin, droit),
         CONSIGNE_MAX, cartes, contexte, etapes,
         '<button type="button" class="ax-btn" data-pl121-ouvrir>Ouvrir dans Word</button>' if poste else '', DOCX,
         ('<button type="button" class="ax-btn ghost" data-pl121-demo>Parcourir le cabinet fictif</button>' if (poste and admin) else ''),
         reglages, p, p)


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .shell501 import BUNDLE
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        demande = (args or {}).get('droit') if isinstance(args, dict) else None
        corps = page_html(desk, prefix, owner, role, bool((auth or {}).get('poste')), demande if droit_valide(demande) else None)
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/v56121-premier.js"></script>' % e(prefix, quote=True)
    if 'v56121-premier.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/v56121-premier.css">' % e(prefix, quote=True)
    out = page_out(shell('Premiers pas', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


def lien_html(prefix):
    """Lien discret vers le premier écran (Paramètres, guide d'installation)."""
    return '<p class="pl121-lien"><a href="%s">Revenir au premier écran (dossier fictif, premiers pas)</a></p>' % e(prefix + PAGE, quote=True)

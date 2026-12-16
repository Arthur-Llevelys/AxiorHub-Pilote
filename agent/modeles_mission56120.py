"""5.6.120 (lot MM, MM1 et MM2) : modèles de mission — un format déclaratif, un registre unique, trois parcours de base reliés aux briques
existantes (cahier 5.6.120, § 4 octies ; ``parcours-metier-5.6.120.md`` ; audit 5.6.119, § 4 A2 à A5 et § 5).

**Principe** : relier les briques existantes, sans nouvelle page, sans seconde bibliothèque ni second registre de livrables. Un modèle de mission
DÉCLARE ce qui est attendu ; le moteur enchaîne des **actions** du registre ``ACTIONS``, chacune adossée à un producteur existant :
questionnaire de mission (``questionnaire56117``), modèle Word du cabinet (``modele_docx56109`` : zones remplies dans une copie, styles,
numérotation, en-têtes et pieds conservés, contrôle après écriture et réouverture), barème (``honoraires5653``), devis en brouillon
(``factures56118``), dates sourcées (``procedure568.source_events``), comparaison phrase à phrase (``corrections56119.differences``),
bordereau (``pieces56117``), préfacturation (``gestion56109``), registre commun des livrables (``livrables5689``), carte « Résultat à
valider » (``resultat56118``) et lecteur commun (``/livrables/<document>``).

**Format** (``FORMAT`` = ``axiorhub-modele-mission-1``, validé par ``valider_modele`` : clés fermées, identifiants uniques, ordre des étapes,
références existantes) : identifiant, version, libellé, statut (``qualifie`` ou ``experimental``), famille, objectif, rôle de l'avocat,
périmètre autorisé et opérations interdites, déclencheurs (mots reconnus par le code), documents d'entrée, questionnaire au format
``axiorhub-questionnaire-1`` (``questionnaires56108.valider_schema`` : questions conditionnelles ``actif_si``), étapes (action du registre,
compétence, champs requis, étapes préalables, livrables produits, geste de l'avocat, IA facultative, paramètres), livrables (rôle de la
carte commune, indispensable ou non), contrôles de fin, prochaine action et suivi. Un nouveau modèle se déclare sans toucher au moteur
(MM3 : les vingt modèles métier sont déclarés dans ``modeles_metier56120``, importé à la fin de ce module ; tous « expérimentaux »).

**Interface à quatre éléments** (carte de mission, même objet partout : identifiant ``mm120-…`` relu par ``m567/mission``, listé dans
Missions, ouvert depuis Aujourd'hui, Courriels, Produire et le dossier par ``/missions#mission-mm120-…``) : Objectif ; Ce qui manque
(questionnaire regroupé, prérempli de valeurs SOURCÉES, jamais retenues sans geste ; les branches indépendantes continuent) ; Travaux prêts
(livrables ouvrables dans le lecteur commun, même référence « Réf. » partout) ; Prochaine action (une décision, détails repliés).

**Garanties** : aucune étape « faite » si un livrable indispensable manque ; une étape partielle garde ses reçus et ne refait JAMAIS une
écriture distante à l'aveugle (dépôt d'un brouillon : intention notée, puis recherche du même identifiant avant tout nouveau dépôt ; un dépôt
incertain attend la vérification de l'avocat) ; aucun envoi (brouillons seulement) ; identités, montants, calculs et délais contrôlés par le
code ; aucune étape de base n'appelle un modèle de langage : tout fonctionne IA en pause (une étape marquée ``ia`` attend la reprise, les
autres continuent). Petits modèles : faits, questions juridiques, plan puis sections, successivement (``petits_modeles`` d'une étape).
Données fictives dans les essais.
"""
from datetime import date, datetime, timedelta, timezone
import difflib
from html import escape as e
import hashlib
import io
import json
from pathlib import PurePosixPath
import re
import secrets
import sqlite3
from urllib.parse import urlencode
import zipfile

from .common import Stop, fold, load_matters, matter_display

FORMAT = 'axiorhub-modele-mission-1'
KIND = 'modele_mission56120'
PREFIXE_ID = 'mm120-'
PREFIXE = 'm56120/mm/'
SERVICE = 'modeles_mission56120'
ROUTES_GET = ('carte', 'modeles')
ROUTES_POST = ('lancer', 'repondre', 'avancer', 'verifier', 'remise', 'valider', 'gestion')   # 5.6.120 (PV5) : « gestion »
ROLES = ('administrateur', 'avocat', 'assistant')
VALIDEURS = ('administrateur', 'avocat')
CLE = re.compile(r'^[A-Za-z0-9-]{16,80}$')
CLE_GESTE = re.compile(r'^[A-Za-z0-9_.:-]{8,80}$')
MAX_POST = 60_000
MAX_DOCUMENTS = 10
SOUS_DOSSIER = '20_Actes_et_conclusions/90_AxiorHub_Brouillons'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
PDF = 'application/pdf'
STATUTS_MODELE = {'qualifie': 'Qualifié', 'experimental': 'Expérimental'}
FAMILLES = {'cabinet': 'Courriers et cabinet', 'contrats': 'Contrats', 'contentieux': 'Contentieux', 'societes': 'Sociétés et fonds de commerce',
            # 5.6.120 (MM3) : familles des vingt modèles métier
            'immobilier': 'Immobilier, baux et rural', 'personnes': 'Famille et personnes', 'public': 'Droit public',
            'propriete_intellectuelle': 'Propriété intellectuelle', 'conformite': 'Conformité et consommation', 'fiscal_social': 'Fiscal et social',
            'travail': 'Travail'}
COMPETENCES = {'assistant_juridique': 'Assistant juridique', 'controle_code': 'Contrôle par le code', 'redaction_cabinet': 'Rédaction sur le modèle du cabinet',
               'messagerie': 'Messagerie (brouillon seulement)', 'facturation': 'Honoraires et facturation', 'procedure': 'Procédure et délais'}
ETATS_ETAPE = {'en_attente': 'En attente d’une étape précédente', 'a_completer': 'Informations à compléter', 'pret': 'Prête', 'fait': 'Faite',
               'partiel': 'Partielle : à reprendre', 'bloque': 'Bloquée', 'geste': 'Votre geste est attendu', 'ia_en_pause': 'IA en pause : reprendra seule',
               'sans_objet': 'Sans objet'}
ETATS_MISSION = {'a_completer': 'Ce qui manque est à compléter', 'en_cours': 'Travaux en préparation', 'geste': 'Votre geste est attendu',
                 'partielle': 'Partielle : une étape est à reprendre', 'a_valider': 'Travaux prêts : à valider', 'validee': 'Validée par l’avocat (rien n’est envoyé)'}
PANNEAU = {'a_completer': ('choix_requis', 'Ce qui manque : à compléter'), 'en_cours': ('en_cours', 'Travaux en préparation'),
           'geste': ('choix_requis', 'Votre geste est attendu'), 'partielle': ('interrompue', 'Partielle : une étape est à reprendre'),
           'a_valider': ('projet_a_relire', 'Travaux prêts : à valider'), 'validee': ('projet_a_relire', 'Validée par l’avocat')}
ORIGINES = {'dossier': 'Fiche du dossier', 'produire': 'Produire', 'instruction': 'Instruction libre', 'courriel': 'Courriels', 'aujourdhui': 'Aujourd’hui'}
INTERDITS = {'envoyer_courriel': 'Aucun envoi de courriel', 'emettre_facture': 'Aucune facture émise', 'signer_document': 'Aucune signature',
             'deposer_juridiction': 'Aucun dépôt auprès d’une juridiction', 'supprimer': 'Aucune suppression'}
CONTROLES = {'livrables_indispensables': 'Chaque livrable indispensable est présent et relu',
             'fichiers_identiques': 'Fichiers relus dans le stockage : empreintes identiques',
             'pdf_lisible': 'Le PDF produit se rouvre et son texte se lit (sinon rien n’est joint)',   # 5.6.122 (CJ6, R38) : trois contrôles distincts
             'destinataire_controle': 'Le destinataire du brouillon est celui prévu pour le dossier',
             'piece_jointe_identique': 'La pièce jointe du brouillon est le PDF contrôlé (même empreinte)',
             'brouillon_retrouve': 'Brouillon retrouvé dans « Brouillons », jamais envoyé',
             'corrections_conservees': 'Corrections de l’avocat conservées dans la nouvelle version',
             'styles_conserves': 'Styles, numérotation, en-têtes et pieds du modèle conservés',
             'aucun_envoi': 'Rien n’a été envoyé, déposé ni signé par AxiorHub'}
NOTE = 'Rien n’est envoyé, déposé ni signé par AxiorHub : vous relisez et validez, puis vous envoyez vous-même depuis vos Brouillons.'
MESSAGES = {
    # 5.6.121 (audit 5.6.120, B120-04) : messagerie injoignable pendant le contrôle d'un brouillon — jamais un contrôle réussi
    'verification_brouillon_indisponible': 'Le brouillon n’a pas pu être vérifié dans la messagerie : rien n’a été validé ni modifié, la mission reste à valider. '
                                           'Réessayez après le rétablissement de la messagerie. Aucun document n’a été supprimé ni renvoyé.',
    'modele_inconnu': 'Ce modèle de mission n’existe pas, ou plus.',
    'modele_autre_droit': 'Ce modèle de mission relève d’un autre droit que celui de ce dossier : il n’est ni proposé ni lancé ici.',
    'mission_absente': 'Mission introuvable, ou vous n’y avez pas accès.',
    'dossier_requis': 'Choisissez le dossier de cette mission : les documents, les parties et les livrables sont ceux d’un dossier.',
    'dossier_absent': 'Dossier introuvable, ou vous n’y avez pas accès.',
    'identifiant_requete_invalide': 'Demande mal formée : rechargez la page puis recommencez.',
    'requete_reutilisee_avec_autres_donnees': 'Cette demande a déjà été enregistrée avec d’autres données : rechargez la page.',
    'cle_requise': 'Demande mal formée : rechargez la carte puis recommencez.',
    'version_perimee': 'La mission a changé depuis l’affichage : rechargez la carte (vos réponses déjà enregistrées sont conservées).',
    'champ_inconnu': 'Cette question n’existe pas dans ce modèle de mission.',
    'reponse_invalide': 'Une réponse est mal formée : vérifiez la valeur saisie.',
    'aucune_reponse': 'Aucune réponse à enregistrer.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action : demandez à l’avocat du dossier.',
    'livrable_inconnu': 'Ce travail n’existe pas dans cette mission.',
    'livrable_absent': 'Ce travail n’est pas encore prêt : il ne peut pas être déclaré remis.',
    'empreinte_perimee': 'Les travaux ont changé depuis l’affichage : relisez la nouvelle version avant de valider.',
    'validation_non_demandee': 'Les travaux ne sont pas encore prêts à valider.',
    'source_mission_autre_dossier': 'Un document choisi n’appartient pas à ce dossier : retirez-le ou choisissez son dossier.',
    'documents_trop_nombreux': 'Dix documents au plus par mission.',
    'preuve_trop_longue': 'La preuve de remise est trop longue (500 caractères au plus).',
    'etape_inconnue': 'Cette étape n’existe pas dans ce modèle de mission.',
    'requete_trop_longue': 'Demande trop volumineuse.',
    'base_occupee': 'Mission en cours d’écriture : nouvel essai dans un instant.',
    'modele_ambigu': 'Plusieurs missions guidées correspondent à cette demande : précisez laquelle dans votre instruction, ou lancez-la depuis Produire › '
                     'Missions guidées ou depuis la fiche du dossier.',
}
STATUTS_HTTP = {'mission_absente': '404 Not Found', 'dossier_absent': '404 Not Found', 'modele_inconnu': '404 Not Found', 'route_inconnue': '404 Not Found',
                'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict',
                'empreinte_perimee': '409 Conflict', 'requete_reutilisee_avec_autres_donnees': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large',
                'verification_brouillon_indisponible': '503 Service Unavailable'}   # 5.6.121 (B120-04) : messagerie injoignable, rien de conclu
SCHEMA = '''
CREATE TABLE IF NOT EXISTS modeles_mission56120(id TEXT PRIMARY KEY, auteur TEXT NOT NULL, cle TEXT NOT NULL, modele TEXT NOT NULL,
  modele_version INTEGER NOT NULL DEFAULT 1, dossier TEXT NOT NULL DEFAULT '', origine TEXT NOT NULL DEFAULT '', instruction TEXT NOT NULL DEFAULT '',
  entrees_json TEXT NOT NULL DEFAULT '{}', reponses_json TEXT NOT NULL DEFAULT '{}', propositions_json TEXT NOT NULL DEFAULT '{}',
  etapes_json TEXT NOT NULL DEFAULT '{}', livrables_json TEXT NOT NULL DEFAULT '{}', prochaine_json TEXT NOT NULL DEFAULT '{}',
  validation_json TEXT NOT NULL DEFAULT '{}', etat TEXT NOT NULL DEFAULT 'en_cours', revision INTEGER NOT NULL DEFAULT 1,
  cree_le TEXT NOT NULL, maj_le TEXT NOT NULL, UNIQUE(auteur, cle));
CREATE INDEX IF NOT EXISTS modeles_mission56120_dossier ON modeles_mission56120(dossier, maj_le);
CREATE TABLE IF NOT EXISTS modeles_mission56120_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, mission TEXT NOT NULL, etape TEXT NOT NULL DEFAULT '',
  evenement TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '{}', auteur TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS modeles_mission56120_journal_m ON modeles_mission56120_journal(mission, id);
'''
# Réversibilité (``export5688.MODULES_DECLARANTS``) : missions guidées rangées par dossier ; le journal suit la mission.
EXPORT = (('missions', 'missions_guidees', 'modeles_mission56120', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = (('modeles_mission56120_journal', 'Journal technique des étapes d’une mission guidée (reçus et motifs), exporté avec la mission.'),)
BOITE = None          # essais : fabrique de la fausse messagerie (cfg → boîte) ; production : ``mailbox.Mailbox``
_PRET = set()


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(valeur):
    return hashlib.sha256(valeur if isinstance(valeur, (bytes, bytearray)) else str(valeur).encode('utf-8')).hexdigest()


def _canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def ensure_schema(desk):
    """Migration additive et rejouable (aucune table réécrite ni supprimée) ; une clé par connexion ouverte, jamais ``st_ctime``."""
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


def _table_presente(desk):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='modeles_mission56120'").fetchone())
    except sqlite3.Error:
        return False


def message(code):
    code = str(code or '').split(':')[0]
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


# ======================================================================================== registre des actions
ACTIONS = {}


def action(nom, distante=False, libelle='', recalculable=False):
    """Inscrit une action du moteur. ``distante`` : l'action écrit hors de la base (stockage, messagerie) ; ``pause5629.checkpoint`` avant.
    ``recalculable`` (5.6.120, MM3) : action sans effet hors du dossier (fichier neuf, jamais d'envoi ni d'écrasement) rejouée quand les réponses
    ou les documents de la mission changent (hypothèses modifiables) ; l'ancien fichier reste, la validation est à renouveler."""
    def inscrire(fonction):
        ACTIONS[nom] = {'fonction': fonction, 'distante': distante, 'libelle': libelle or nom, 'recalculable': bool(recalculable)}
        return fonction
    return inscrire


# ======================================================================================== format déclaratif et registre des modèles
CLES_MODELE = frozenset(('format', 'id', 'version', 'libelle', 'statut', 'famille', 'objectif', 'role_avocat', 'perimetre', 'interdits', 'declencheurs',
                         'documents_entree', 'questionnaire', 'etapes', 'livrables', 'controles_fin', 'prochaine_action', 'sources_officielles', 'resultat',
                         'droit'))
DROITS = {'FR': 'Droit français', 'QC': 'Droit québécois'}   # 5.6.120 (MM3) : droit du modèle (``FR`` par défaut ; les modèles québécois relèvent d'un autre lot)
CLES_ETAPE = frozenset(('id', 'libelle', 'action', 'competence', 'requiert', 'apres', 'livrables', 'geste', 'ia', 'facultative', 'parametres',
                        'petits_modeles', 'actif_si'))
CLES_LIVRABLE = frozenset(('id', 'role', 'libelle', 'indispensable', 'preuves'))
CLES_ENTREE = frozenset(('id', 'libelle', 'genre', 'indispensable'))
GENRES_ENTREE = ('courriel', 'document', 'dossier')
PETITS_MODELES = ('faits', 'questions_juridiques', 'plan', 'sections')
IDENT = re.compile(r'^[a-z][a-z0-9_]{1,39}$')
MODELES = {}


class ModeleInvalide(ValueError):
    pass


def valider_modele(brut):
    """Déclaration d'un modèle → copie normalisée, ou ``ModeleInvalide`` lisible. Aucune expression exécutable : seulement des noms du registre
    ``ACTIONS``, des identifiants et des textes ; les conditions sont celles du questionnaire (égalité, appartenance, présence)."""
    from . import questionnaires56108 as QS
    from .resultat56118 import ROLES_ELEMENT
    if not isinstance(brut, dict) or set(brut) - CLES_MODELE:
        raise ModeleInvalide('clés admises : ' + ', '.join(sorted(CLES_MODELE)))
    if brut.get('format') != FORMAT:
        raise ModeleInvalide('format attendu : ' + FORMAT)
    ident = brut.get('id')
    if not isinstance(ident, str) or not IDENT.fullmatch(ident):
        raise ModeleInvalide('identifiant invalide')
    for cle in ('libelle', 'objectif', 'role_avocat'):
        if not isinstance(brut.get(cle), str) or not brut[cle].strip() or len(brut[cle]) > 600:
            raise ModeleInvalide('%s : texte requis (%s)' % (ident, cle))
    if brut.get('statut') not in STATUTS_MODELE or brut.get('famille') not in FAMILLES:
        raise ModeleInvalide('%s : statut ou famille inconnus' % ident)
    if brut.get('droit', 'FR') not in DROITS:
        raise ModeleInvalide('%s : droit inconnu' % ident)
    if type(brut.get('version')) is not int or brut['version'] < 1:
        raise ModeleInvalide('%s : version entière requise' % ident)
    if any(x not in INTERDITS for x in brut.get('interdits') or ()):
        raise ModeleInvalide('%s : opération interdite inconnue' % ident)
    try:
        schema = QS.valider_schema({**brut['questionnaire'], 'modele_id': ident, 'modele_version': brut['version']})
    except Exception as ex:   # noqa: BLE001 — erreur qualifiée du questionnaire : redite lisible
        raise ModeleInvalide('%s : questionnaire invalide (%s)' % (ident, getattr(ex, 'precision', '') or ex)) from None
    champs = {c['id'] for c in schema['champs']}
    entrees = []
    for x in brut.get('documents_entree') or ():
        if not isinstance(x, dict) or set(x) - CLES_ENTREE or not IDENT.fullmatch(str(x.get('id') or '')) or x.get('genre') not in GENRES_ENTREE:
            raise ModeleInvalide('%s : document d’entrée mal formé' % ident)
        entrees.append({'id': x['id'], 'libelle': str(x.get('libelle') or x['id'])[:200], 'genre': x['genre'], 'indispensable': bool(x.get('indispensable'))})
    livrables, vus_l = [], set()
    for x in brut.get('livrables') or ():
        if not isinstance(x, dict) or set(x) - CLES_LIVRABLE or not IDENT.fullmatch(str(x.get('id') or '')) or x['id'] in vus_l:
            raise ModeleInvalide('%s : livrable mal formé ou en double' % ident)
        if x.get('role') not in ROLES_ELEMENT:
            raise ModeleInvalide('%s : rôle de livrable inconnu (%s)' % (ident, x.get('role')))
        vus_l.add(x['id'])
        livrables.append({'id': x['id'], 'role': x['role'], 'libelle': str(x.get('libelle') or x['id'])[:200], 'indispensable': bool(x.get('indispensable')),
                          'preuves': [str(p)[:40] for p in x.get('preuves') or ()][:8]})
    etapes, vues = [], set()
    for x in brut.get('etapes') or ():
        if not isinstance(x, dict) or set(x) - CLES_ETAPE or not IDENT.fullmatch(str(x.get('id') or '')) or x['id'] in vues:
            raise ModeleInvalide('%s : étape mal formée ou en double' % ident)
        if x.get('action') not in ACTIONS:
            raise ModeleInvalide('%s : action inconnue pour l’étape %s' % (ident, x['id']))
        if x.get('competence', 'assistant_juridique') not in COMPETENCES:
            raise ModeleInvalide('%s : compétence inconnue pour l’étape %s' % (ident, x['id']))
        if any(a not in vues for a in x.get('apres') or ()):
            raise ModeleInvalide('%s : l’étape %s dépend d’une étape absente ou placée après elle' % (ident, x['id']))
        if any(c not in champs for c in x.get('requiert') or ()):
            raise ModeleInvalide('%s : l’étape %s requiert une question absente' % (ident, x['id']))
        if any(l not in vus_l for l in x.get('livrables') or ()):
            raise ModeleInvalide('%s : l’étape %s produit un livrable non déclaré' % (ident, x['id']))
        if any(p not in PETITS_MODELES for p in x.get('petits_modeles') or ()):
            raise ModeleInvalide('%s : découpage inconnu pour l’étape %s' % (ident, x['id']))
        condition = x.get('actif_si')
        if condition is not None and not (isinstance(condition, dict) and condition.get('champ') in champs and set(condition) <= {'champ', 'egal', 'dans'}):
            raise ModeleInvalide('%s : condition de l’étape %s invalide' % (ident, x['id']))
        params = x.get('parametres') or {}
        if not isinstance(params, dict) or len(_canon(params)) > 8000:
            raise ModeleInvalide('%s : paramètres de l’étape %s invalides' % (ident, x['id']))
        vues.add(x['id'])
        etapes.append({'id': x['id'], 'libelle': str(x.get('libelle') or x['id'])[:200], 'action': x['action'], 'competence': x.get('competence', 'assistant_juridique'),
                       'requiert': list(x.get('requiert') or ()), 'apres': list(x.get('apres') or ()), 'livrables': list(x.get('livrables') or ()),
                       'geste': str(x.get('geste') or '')[:200], 'ia': bool(x.get('ia')), 'facultative': bool(x.get('facultative')), 'parametres': params,
                       'petits_modeles': list(x.get('petits_modeles') or ()), 'actif_si': condition})
    if not etapes:
        raise ModeleInvalide('%s : au moins une étape' % ident)
    produits = {l for x in etapes for l in x['livrables']}
    if any(l['indispensable'] and l['id'] not in produits for l in livrables):
        raise ModeleInvalide('%s : un livrable indispensable n’est produit par aucune étape' % ident)
    if any(c not in CONTROLES for c in brut.get('controles_fin') or ()):
        raise ModeleInvalide('%s : contrôle de fin inconnu' % ident)
    decl = brut.get('declencheurs') or {}
    if not isinstance(decl, dict) or set(decl) - {'groupes', 'exclus'}:
        raise ModeleInvalide('%s : déclencheurs mal formés' % ident)
    groupes = [[fold(m) for m in g] for g in decl.get('groupes') or ()]
    prochaine = brut.get('prochaine_action') or {}
    if not isinstance(prochaine, dict) or not str(prochaine.get('libelle') or '').strip():
        raise ModeleInvalide('%s : prochaine action requise' % ident)
    return {'format': FORMAT, 'id': ident, 'version': brut['version'], 'libelle': brut['libelle'].strip(), 'statut': brut['statut'], 'famille': brut['famille'],
            'objectif': brut['objectif'].strip(), 'role_avocat': brut['role_avocat'].strip(), 'perimetre': [str(x)[:300] for x in brut.get('perimetre') or ()][:12],
            'interdits': list(brut.get('interdits') or ()), 'declencheurs': {'groupes': groupes, 'exclus': [fold(m) for m in decl.get('exclus') or ()]},
            'documents_entree': entrees, 'questionnaire': schema, 'etapes': etapes, 'livrables': livrables, 'controles_fin': _controles_distincts(brut.get('controles_fin') or ()),
            'prochaine_action': {'libelle': str(prochaine['libelle'])[:300], 'detail': str(prochaine.get('detail') or '')[:600],
                                 'suivi_jours': int(prochaine.get('suivi_jours') or 0), 'suivi': str(prochaine.get('suivi') or '')[:300]},
            'sources_officielles': [str(x)[:300] for x in brut.get('sources_officielles') or ()][:12], 'resultat': str(brut.get('resultat') or '')[:400],
            'droit': brut.get('droit', 'FR')}


def declarer(brut):
    """Inscrit un modèle au registre unique (validé ; une version plus ancienne n'écrase jamais une plus récente)."""
    m = valider_modele(brut)
    ancien = MODELES.get(m['id'])
    if ancien and ancien['version'] > m['version']:
        raise ModeleInvalide('%s : version plus ancienne que celle du registre' % m['id'])
    MODELES[m['id']] = m
    return m


def _cabinet(desk):
    """5.6.120 (lots PV3, PV6) : modèles de mission du cabinet (paquets de parcours relus par un avocat, méthodes importées), déclarés au registre
    unique avant toute lecture du catalogue, au statut « expérimental » ; aucun effet s'il n'y en a pas. Une lecture impossible laisse le
    registre tel quel (les modèles fournis restent proposés)."""
    if desk is None:
        return
    try:
        from .methodes56120 import charger_modeles
        charger_modeles(desk)
    except Exception:   # noqa: BLE001 — registre du cabinet illisible : les modèles fournis restent seuls
        pass


# 5.6.121 (lot QB, QB4) : un modèle n'est proposé ni lancé que pour SON droit (droit du dossier, sinon du cabinet : ``juridiction56120``).
# Un modèle « FR » (les vingt modèles métier, les trois parcours de base) seulement si le droit est 'FR' ; un modèle « QC » seulement si
# le droit est 'CA-QC' ; pour un autre droit (cadrage seulement), aucun de ces modèles.
DROITS_JURIDICTION = {'FR': 'FR', 'QC': 'CA-QC'}


def droit_modele(m):
    code = str((m or {}).get('droit') or 'FR')
    return DROITS_JURIDICTION.get(code, code)


def droit_applicable(desk, dossier=''):
    """Droit qui filtre les modèles : celui du dossier, sinon celui du cabinet (``'FR'`` si illisible)."""
    from .trames_defaut56121 import droit_de
    return droit_de(desk, str(dossier or '') or None)


def compatible(m, droit):
    return droit_modele(m) == droit


def modele(ident):
    m = MODELES.get(str(ident or ''))
    if not m:
        raise Stop('modele_inconnu')
    return m


def catalogue(droit=None):
    """Modèles du registre (ordre de déclaration), pour la fiche du dossier, Produire et l'assistant ; ``droit`` donné : seulement les modèles
    de ce droit (5.6.121, lot QB, QB4)."""
    return [{'id': m['id'], 'libelle': m['libelle'], 'statut': m['statut'], 'statut_libelle': STATUTS_MODELE[m['statut']], 'famille': m['famille'],
             'famille_libelle': FAMILLES[m['famille']], 'droit': m.get('droit', 'FR'),
             'objectif': m['objectif'], 'resultat': m['resultat'], 'etapes': [x['libelle'] for x in m['etapes']],
             'livrables': [x['libelle'] for x in m['livrables'] if x['indispensable']]} for m in MODELES.values() if droit is None or compatible(m, droit)]


# ======================================================================================== instruction libre : intention reconnue par le code
def candidats(texte, droit=None):
    """Identifiants de TOUS les modèles visés par une instruction libre (ordre du registre) : tous les mots d'un des groupes du modèle, aucun
    de ses mots exclus. Le code décide, jamais un modèle de langage. ``droit`` donné : seulement les modèles de ce droit."""
    t = ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or '')[:4000])) + ' '
    if len(t.strip()) < 8:
        return []
    out = []
    for m in MODELES.values():
        if droit is not None and not compatible(m, droit):
            continue
        d = m['declencheurs']
        if any(' %s ' % x.strip() in t for x in d['exclus'] if x.strip()):
            continue
        for groupe in d['groupes']:
            if groupe and all(any(' %s ' % alt.strip() in t for alt in mot.split('|')) for mot in groupe):
                out.append(m['id'])
                break
    return out


def detecter(texte, droit=None):
    """Identifiant du modèle visé par une instruction libre, ou '' : un seul modèle doit correspondre (5.6.120, MM3 : plusieurs modèles
    proches visés à la fois → aucune mission lancée, une question est posée par ``depuis_assistant``). Une demande ordinaire (question, devis
    seul, pièces) n'est pas prise."""
    trouves = candidats(texte, droit)
    return trouves[0] if len(trouves) == 1 else ''


# ======================================================================================== instances : lecture, écriture, journal
def _row(desk, ident):
    ident = str(ident or '')
    if ident.startswith(PREFIXE_ID):
        ident = ident[len(PREFIXE_ID):]
    if not re.fullmatch(r'[0-9a-f]{24}', ident) or not _table_presente(desk):
        return None
    r = desk.db.execute('SELECT * FROM modeles_mission56120 WHERE id=?', (ident,)).fetchone()
    return dict(r) if r else None


def _charger(row):
    out = dict(row)
    for k in ('entrees', 'reponses', 'propositions', 'etapes', 'livrables', 'prochaine', 'validation'):
        out[k] = json.loads(row[k + '_json'] or '{}')
    return out


def _acces(desk, owner, role, ident):
    """Mission de l'auteur (ou de tout le cabinet pour l'administrateur) dans un dossier visible ; sinon le même 404 neutre."""
    row = _row(desk, ident)
    if row is None or (row['auteur'] != owner and role != 'administrateur'):
        raise Stop('mission_absente')
    if row['dossier']:
        from .membres5650 import hidden_for
        if row['dossier'] in hidden_for(desk.c['state_dir'], owner, role):
            raise Stop('mission_absente')
    return _charger(row)


def _journal(desk, mission, etape, evenement, detail=None, auteur=''):
    desk.db.execute('INSERT INTO modeles_mission56120_journal(mission,etape,evenement,detail,auteur,le) VALUES(?,?,?,?,?,?)',
                    (mission, etape, evenement, _canon(detail or {})[:8000], str(auteur)[:160], _maintenant()))


def _ecrire(desk, m, revision_lue, **champs):
    """Écriture sous révision attendue (``BEGIN IMMEDIATE`` puis ``UPDATE … WHERE revision=?``) : rien n'est écrasé sans avoir été lu."""
    valeurs = {}
    for k, v in champs.items():
        valeurs[k + '_json' if k in ('entrees', 'reponses', 'propositions', 'etapes', 'livrables', 'prochaine', 'validation') else k] = (
            _canon(v) if k in ('entrees', 'reponses', 'propositions', 'etapes', 'livrables', 'prochaine', 'validation') else v)
    valeurs['maj_le'] = _maintenant()
    if desk.db.in_transaction:
        desk.db.commit()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        cur = desk.db.execute('UPDATE modeles_mission56120 SET %s, revision=revision+1 WHERE id=? AND revision=?' % ', '.join(k + '=?' for k in valeurs),
                              tuple(valeurs.values()) + (m['id'], int(revision_lue)))
        if not cur.rowcount:
            raise Stop('version_perimee')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    nouveau = _charger(dict(desk.db.execute('SELECT * FROM modeles_mission56120 WHERE id=?', (m['id'],)).fetchone()))
    return nouveau


# ======================================================================================== lancement (fiche du dossier, Produire, instruction libre, courriel)
def _dossiers_visibles(desk, owner, role):
    from .membres5650 import hidden_for
    caches = hidden_for(desk.c['state_dir'], owner, role)
    return {str(m['id']): m for m in load_matters(desk.c) if str(m['id']) not in caches}


def _documents_choisis(dossier, documents):
    from .common import clean_path, under
    if not isinstance(documents, list) or len(documents) > MAX_DOCUMENTS:
        raise Stop('documents_trop_nombreux')
    out = []
    for p in documents:
        chemin = clean_path(str(p or ''))
        if not chemin:
            continue
        if not dossier or not under(chemin, dossier['path']):
            raise Stop('source_mission_autre_dossier')
        if chemin not in out:
            out.append(chemin)
    return out


def lancer(desk, owner, role, data):
    """Crée (ou retrouve, même clé) la mission du modèle choisi, puis avance tout ce qui peut l'être. Idempotent par (auteur, clé)."""
    ensure_schema(desk)
    _cabinet(desk)
    m = modele(data.get('modele'))
    cle = str(data.get('request_key') or data.get('cle') or '')
    if not CLE.fullmatch(cle):
        raise Stop('identifiant_requete_invalide')
    dossiers = _dossiers_visibles(desk, owner, role)
    dossier = str(data.get('dossier') or data.get('matter') or '')
    if dossier and dossier not in dossiers:
        raise Stop('dossier_absent')
    if not dossier:
        raise Stop('dossier_requis')
    if not compatible(m, droit_applicable(desk, dossier)):   # 5.6.121 (lot QB, QB4) : un modèle d'un autre droit n'est jamais lancé
        raise Stop('modele_autre_droit')
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    documents = _documents_choisis(dossiers[dossier], list(ctx.get('selected_documents') or data.get('documents') or []))
    mail_key = str(ctx.get('mail_key') or data.get('mail_key') or '')
    entrees = {'documents': documents, 'mail_key': mail_key if re.fullmatch(r'[0-9a-f]{64}', mail_key) else ''}
    origine = str(data.get('origine') or 'instruction')
    origine = origine if origine in ORIGINES else 'instruction'
    instruction = re.sub(r'\s+', ' ', str(data.get('instruction') or '')).strip()[:4000]
    empreinte = _sha(_canon({'m': m['id'], 'd': dossier, 'e': entrees, 'i': instruction}))
    deja = desk.db.execute('SELECT * FROM modeles_mission56120 WHERE auteur=? AND cle=?', (owner, cle)).fetchone()
    if deja is not None:
        d = _charger(dict(deja))
        if d['entrees'].get('_empreinte') != empreinte:
            raise Stop('requete_reutilisee_avec_autres_donnees')
        return carte(desk, d, owner, role)
    ident = secrets.token_hex(12)
    quand = _maintenant()
    entrees['_empreinte'] = empreinte
    etapes = {x['id']: {'etat': 'en_attente', 'message': '', 'recus': {}, 'le': ''} for x in m['etapes']}
    desk.db.execute('INSERT INTO modeles_mission56120(id,auteur,cle,modele,modele_version,dossier,origine,instruction,entrees_json,etapes_json,etat,cree_le,maj_le) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, owner, cle, m['id'], m['version'], dossier, origine, instruction, _canon(entrees), _canon(etapes),
                                                          'en_cours', quand, quand))
    _journal(desk, ident, '', 'lancement', {'modele': m['id'], 'version': m['version'], 'origine': origine, 'documents': len(documents)}, owner)
    desk.db.commit()
    desk.audit('modele_mission56120_lancee', {'mission': ident, 'modele': m['id'], 'dossier': dossier, 'origine': origine})
    row = _charger(dict(desk.db.execute('SELECT * FROM modeles_mission56120 WHERE id=?', (ident,)).fetchone()))
    row = _avancer(desk, owner, role, row)
    return carte(desk, row, owner, role)


def depuis_assistant(desk, data, owner, role=None):
    """Instruction libre (volet de l'assistant, page Missions, Courriels) : le modèle est reconnu par le code ; sans dossier, une carte dans le fil
    demande de le choisir. ``None`` si aucun modèle n'est visé (la demande suit son chemin habituel)."""
    from .missions567 import carte_fil, _role
    texte = str(data.get('instruction') or '').strip()
    _cabinet(desk)
    trouves = candidats(texte)
    if not trouves:
        return None
    dossier = str(data.get('matter') or '')
    if not dossier:
        from .docrequest520 import rattachement
        trouve = rattachement(desk, texte)
        dossier = trouve['dossier']['id'] if trouve.get('dossier') else ''
    # 5.6.121 (lot QB, QB4) : seuls les modèles du droit du dossier (sinon du cabinet) sont retenus ; aucun autre n'est déclenché
    droit = droit_applicable(desk, dossier)
    trouves = [i for i in trouves if compatible(MODELES[i], droit)]
    if len(trouves) > 1:   # 5.6.120 (MM3) : modèles proches visés à la fois (bail commercial ou rural…) : une question, aucune mission lancée
        noms = '\n'.join('– %s' % MODELES[i]['libelle'] for i in trouves[:6])
        return carte_fil(texte, MESSAGES['modele_ambigu'] + '\n' + noms, data, perimetre='dossier')
    ident = trouves[0] if trouves else ''
    if not ident:
        return None
    role = role or _role(desk, owner)
    if not dossier:
        return carte_fil(texte, MESSAGES['dossier_requis'], data, perimetre='dossier')
    ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    origine = 'courriel' if ctx.get('mail_key') else 'instruction'
    return lancer(desk, owner, role, {'modele': ident, 'request_key': data.get('request_key'), 'dossier': dossier, 'context': ctx, 'instruction': texte,
                                      'origine': origine})


# ======================================================================================== questionnaire : réponses de l'avocat
def _plan(m, row):
    from . import questionnaires56108 as QS
    return QS.planifier(m['questionnaire'], row['propositions'], row['reponses'])


def repondre(desk, owner, role, ident, revision, reponses, cle=''):
    """Réponses regroupées (« Ce qui manque ») : chaque valeur contrôlée par son type ; « Retenir » une valeur sourcée garde sa source ;
    « Je ne sais pas » et « Plus tard » restent des absences. Écriture sous révision attendue ; les branches indépendantes reprennent aussitôt."""
    from . import questionnaires56108 as QS
    row = _acces(desk, owner, role, ident)
    m = modele(row['modele'])
    if not isinstance(reponses, dict) or not reponses:
        raise Stop('aucune_reponse')
    try:
        revision = int(revision)
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if revision != row['revision']:
        raise Stop('version_perimee')
    champs = {c['id']: c for c in m['questionnaire']['champs']}
    nouvelles = json.loads(_canon(row['reponses']))
    plan = _plan(m, row)
    for champ, brut in list(reponses.items())[:60]:
        if champ not in champs:
            raise Stop('champ_inconnu')
        statut, valeur, retenue = 'confirme', brut, False
        if isinstance(brut, dict):
            statut = str(brut.get('statut') or 'confirme')
            valeur = brut.get('valeur')
            retenue = bool(brut.get('retenir'))
        if statut == 'confirme' and champs[champ]['type'] == 'booleen' and isinstance(valeur, str):
            valeur = {'oui': True, 'non': False, 'true': True, 'false': False}.get(valeur.strip().lower(), valeur)
        sources = {}
        nature = 'choix_avocat' if champs[champ]['type'] in ('choix', 'booleen') else 'fait_confirme'
        if retenue:   # « Retenir cette valeur » : la proposition sourcée exactement (ou l'une des valeurs sourcées, si elles diffèrent), avec ses sources
            q = next((q for q in plan['questions'] if q['champ'] == champ), None)
            choisie = valeur if valeur not in (None, '') else (q or {}).get('proposition')
            if q is None or choisie is None or not any(s['valeur'] == choisie for s in q['sources']):
                raise Stop('reponse_invalide')
            valeur = choisie
            sources = {s['id']: s['version'] for s in q['sources'] if s['valeur'] == valeur}
        if statut == 'confirme' and (valeur is None or (isinstance(valeur, str) and not valeur.strip())):
            continue
        try:
            _r, nouvelles = QS.appliquer_reponse(m['questionnaire'], nouvelles, revision=1, revision_attendue=1, champ_id=champ, statut=statut, valeur=valeur,
                                                 sources_actuelles=sources, nature=nature)
        except ValueError:
            raise Stop('reponse_invalide') from None
        nouvelles[champ]['par'] = owner
        nouvelles[champ]['le'] = _maintenant()
    if nouvelles == row['reponses']:
        raise Stop('aucune_reponse')
    avant = row['reponses']
    row = _ecrire(desk, row, revision, reponses=nouvelles)
    _journal(desk, row['id'], '', 'reponses', {'champs': sorted(k for k in nouvelles if nouvelles[k] != avant.get(k))[:40]}, owner)
    desk.db.commit()
    row = _avancer(desk, owner, role, row)
    return carte(desk, row, owner, role)


# ======================================================================================== moteur : avancer ce qui peut l'être
class Contexte:
    """Ce qu'une action voit : la mission, son modèle, les valeurs retenues, le dossier, le stockage ; une action ne lit pas d'autre mission."""

    def __init__(self, desk, owner, role, m, row, plan, etape):
        self.desk, self.owner, self.role, self.modele, self.row, self.plan, self.etape = desk, owner, role, m, row, plan, etape
        self.valeurs = plan['valeurs']
        self.recus = dict((row['etapes'].get(etape['id']) or {}).get('recus') or {})
        self.livrables = row['livrables']
        self.parametres = etape.get('parametres') or {}
        self._client = None
        self._dossier = None

    @property
    def ident(self):
        return self.row['id']

    def valeur(self, champ, defaut=None):
        return self.valeurs.get(champ, defaut)

    def dossier(self):
        if self._dossier is None:
            self._dossier = next((x for x in load_matters(self.desk.c) if str(x['id']) == self.row['dossier']), None)
            if self._dossier is None:
                raise Stop('dossier_absent')
        return self._dossier

    def client(self):
        if self._client is None:
            self._client = _client(self.desk)
        return self._client

    def acteur(self):
        return (self.owner, self.role)


def _client(desk):
    from .modele_docx56109 import _client as client_documents   # même stockage (et même double d'essai) que les modèles Word du cabinet
    return client_documents(desk)


def _active(condition, valeurs):
    if not condition:
        return True
    champ = condition['champ']
    if champ not in valeurs:
        return None
    if 'egal' in condition:
        return valeurs[champ] == condition['egal']
    return valeurs[champ] in (condition.get('dans') or ())


def _ia_en_pause(desk):
    try:
        from .pause5629 import PAUSE_IA
        return bool(desk.settings(PAUSE_IA, False))
    except Exception:   # noqa: BLE001 — réglage illisible : la pause n'est pas présumée
        return False


def _indispensables_manquants(m, etape, livrables):
    """Livrables indispensables de l'étape absents ou non prouvés : l'étape ne peut pas être « faite »."""
    out = []
    for lid in etape['livrables']:
        spec = next(x for x in m['livrables'] if x['id'] == lid)
        if not spec['indispensable']:
            continue
        l = livrables.get(lid) or {}
        prouve = l.get('etat') == 'pret' and (l.get('sha256') or (l.get('preuve') or {}).get('message_id'))
        if not prouve:
            out.append(spec['libelle'])
    return out


def _avancer(desk, owner, role, row, gestes=None):
    """Passe en revue les étapes dans l'ordre déclaré, jusqu'à ce que plus rien ne change : une étape prête est exécutée ; une étape dont une
    étape préalable ou une information manque attend, les autres branches continuent ; une étape partielle n'est reprise que par son action
    (rapprochement), jamais par une écriture aveugle. Chaque étape est enregistrée dès qu'elle change (une coupure ne perd rien)."""
    m = modele(row['modele'])
    gestes = gestes or {}
    for _tour in range(len(m['etapes']) + 2):
        change = False
        plan = _plan(m, row)
        for spec in m['etapes']:
            courant = dict(row['etapes'].get(spec['id']) or {'etat': 'en_attente', 'recus': {}})
            actif = _active(spec.get('actif_si'), plan['valeurs'])
            if courant.get('etat') in ('fait', 'sans_objet') and spec['id'] not in gestes and not _a_reprendre(spec, courant, actif, row, plan):
                continue
            nouveau = None
            if actif is False:
                nouveau = {'etat': 'sans_objet', 'message': '', 'recus': courant.get('recus') or {}}
            elif actif is None and courant.get('etat') not in ('partiel', 'bloque') and \
                    all((row['etapes'].get(a) or {}).get('etat') in ('fait', 'sans_objet') for a in spec['apres']):
                # 5.6.120 (MM3) : la réponse qui décide si l'étape a lieu manque : « Ce qui manque », jamais un « en cours » muet
                libelles = {c['id']: c['libelle'] for c in m['questionnaire']['champs']}
                nouveau = {**courant, 'etat': 'a_completer', 'message': 'À compléter : ' + libelles.get(spec['actif_si']['champ'], spec['actif_si']['champ'])}
            elif actif is None or any((row['etapes'].get(a) or {}).get('etat') not in ('fait', 'sans_objet') for a in spec['apres']):
                nouveau = {**courant, 'etat': 'en_attente' if courant.get('etat') not in ('partiel', 'bloque') else courant['etat'],
                           'message': courant.get('message', '') if courant.get('etat') in ('partiel', 'bloque') else ''}
            else:
                manque = [c for c in spec['requiert'] if c not in plan['valeurs'] and c not in plan['inactifs']]
                if manque:
                    libelles = {c['id']: c['libelle'] for c in m['questionnaire']['champs']}
                    nouveau = {**courant, 'etat': 'a_completer', 'message': 'À compléter : ' + ', '.join(libelles[c] for c in manque)}
                elif spec['ia'] and _ia_en_pause(desk):
                    nouveau = {**courant, 'etat': 'ia_en_pause', 'message': 'IA en pause : cette étape reprendra à la reprise ; les autres continuent.'}
                elif courant.get('etat') in ('bloque',) and spec['id'] not in gestes and courant.get('cle_essai') == _cle_essai(row, spec, plan):
                    continue   # même blocage, mêmes données : rien à refaire tant que l'avocat n'a rien changé
                else:
                    nouveau = _executer_etape(desk, owner, role, m, row, plan, spec, courant, gestes.get(spec['id']))
            if nouveau is None:
                continue
            nouveau.setdefault('recus', courant.get('recus') or {})
            champs = {}
            for cle_speciale, colonne in (('_livrables_maj', 'livrables'), ('_propositions', 'propositions'), ('_prochaine', 'prochaine')):
                if cle_speciale in nouveau:
                    champs[colonne] = nouveau.pop(cle_speciale)
            if champs or _canon({k: v for k, v in nouveau.items() if k != 'le'}) != _canon({k: v for k, v in courant.items() if k != 'le'}):
                nouveau['le'] = _maintenant()
                etapes = dict(row['etapes'])
                etapes[spec['id']] = nouveau
                champs['etapes'] = etapes
                row = _ecrire(desk, row, row['revision'], **champs)
                _journal(desk, row['id'], spec['id'], nouveau['etat'], {'message': nouveau.get('message', ''), 'recus': sorted(nouveau.get('recus') or {})}, owner)
                desk.db.commit()
                change = True
                plan = _plan(m, row)
        gestes = {}
        if not change:
            break
    etat = _etat_mission(m, row, _plan(m, row))
    if etat != row['etat']:
        row = _ecrire(desk, row, row['revision'], etat=etat)
        _journal(desk, row['id'], '', 'etat', {'etat': etat}, owner)
        desk.db.commit()
    return row


def _cle_valeurs(row, plan):
    """Empreinte des réponses retenues et des documents d'entrée : une action recalculable est rejouée quand elle change."""
    return _sha(_canon({'v': plan['valeurs'], 'e': row['entrees'].get('documents')}))[:24]


def _a_reprendre(spec, courant, actif, row, plan):
    """5.6.120 (MM3) : une étape « sans objet » redevient active si sa condition l'est maintenant (réponse modifiée) ; une étape « faite » d'une
    action recalculable est rejouée quand les réponses ou les documents ont changé depuis son exécution (hypothèses modifiables)."""
    if courant.get('etat') == 'sans_objet':
        return actif is True and bool(spec.get('actif_si'))
    return bool(ACTIONS.get(spec['action'], {}).get('recalculable') and courant.get('cle_valeurs') and actif is not False
                and courant['cle_valeurs'] != _cle_valeurs(row, plan))


def _cle_essai(row, spec, plan):
    return _sha(_canon({'v': {c: plan['valeurs'].get(c) for c in spec['requiert']}, 'l': {k: (v or {}).get('sha256') for k, v in row['livrables'].items()},
                        'e': row['entrees'].get('documents')}))[:24]


def _executer_etape(desk, owner, role, m, row, plan, spec, courant, geste):
    """Exécute l'action d'une étape et contrôle son résultat : une étape « faite » sans ses livrables indispensables devient « partielle »."""
    act = ACTIONS[spec['action']]
    ctx = Contexte(desk, owner, role, m, row, plan, spec)
    ctx.geste = geste
    try:
        if act['distante']:
            from .pause5629 import checkpoint
            checkpoint(desk)
        res = act['fonction'](ctx) or {}
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {**courant, 'etat': 'bloque', 'message': message(code), 'code': code, 'cle_essai': _cle_essai(row, spec, plan)}
    etat = res.get('etat') or 'fait'
    recus = {**(courant.get('recus') or {}), **(res.get('recus') or {})}
    livrables = dict(row['livrables'])
    for lid, l in (res.get('livrables') or {}).items():
        livrables[lid] = {**(livrables.get(lid) or {}), **l}
    out = {'etat': etat, 'message': str(res.get('message') or '')[:600], 'recus': recus, 'reste': [str(x)[:300] for x in res.get('reste') or ()][:12]}
    if etat == 'fait':
        manquants = _indispensables_manquants(m, spec, livrables)
        if manquants:
            out.update(etat='partiel', message='Livrable indispensable manquant : ' + ', '.join(manquants) + '.')
    if res.get('livrables'):
        out['_livrables_maj'] = livrables
    if 'propositions' in res:
        props = dict(row['propositions'])
        for champ, cands in res['propositions'].items():
            props[champ] = [c for c in props.get(champ) or () if c.get('etape') != spec['id']] + [{**c, 'etape': spec['id']} for c in cands]
        out['_propositions'] = props
    if 'prochaine' in res:
        out['_prochaine'] = res['prochaine']
    if etat == 'bloque':
        out['cle_essai'] = _cle_essai(row, spec, plan)
    if act.get('recalculable') and out['etat'] == 'fait':
        out['cle_valeurs'] = _cle_valeurs(row, plan)
    return out


def _etat_mission(m, row, plan):
    etats = {x['id']: (row['etapes'].get(x['id']) or {}).get('etat', 'en_attente') for x in m['etapes']}
    obligatoires = [x for x in m['etapes'] if not x['facultative']]
    if any(etats[x['id']] in ('bloque', 'partiel') for x in m['etapes']):
        return 'partielle'
    if all(etats[x['id']] in ('fait', 'sans_objet') for x in obligatoires):
        if any(l['indispensable'] and (row['livrables'].get(l['id']) or {}).get('etat') != 'pret' and _livrable_attendu(m, row, l['id']) for l in m['livrables']):
            return 'partielle'
        v = row['validation'] or {}
        if v.get('empreinte') and v.get('empreinte') == empreinte_travaux(m, row):
            return 'validee'
        return 'a_valider'
    if any(etats[x['id']] == 'a_completer' for x in m['etapes']):
        return 'a_completer'
    if any(etats[x['id']] == 'geste' for x in m['etapes']):
        return 'geste'
    return 'en_cours'


def _livrable_attendu(m, row, lid):
    """Un livrable n'est attendu que si l'étape qui le produit est active (une branche « sans objet » ne le produit pas)."""
    for x in m['etapes']:
        if lid in x['livrables'] and (row['etapes'].get(x['id']) or {}).get('etat') != 'sans_objet':
            return True
    return False


def avancer(desk, owner, role, ident, revision=None, geste=None):
    """« Préparer les travaux » / « Reprendre » : relance le moteur. ``geste`` : {etape: {...}} décision explicite de l'avocat (par exemple
    « Redéposer après vérification » d'un dépôt incertain)."""
    row = _acces(desk, owner, role, ident)
    if revision is not None and str(revision) != str(row['revision']):
        raise Stop('version_perimee')
    m = modele(row['modele'])
    gestes = {}
    for etape, g in (geste or {}).items():
        if etape not in {x['id'] for x in m['etapes']}:
            raise Stop('etape_inconnue')
        gestes[etape] = g if isinstance(g, dict) else {}
    row = _avancer(desk, owner, role, row, gestes)
    return carte(desk, row, owner, role)


# ======================================================================================== contrôles de fin et relecture
def verifier(desk, owner, role, ident):
    """Relit chaque livrable à sa source réelle (fichier : stockage et empreinte ; brouillon : « Brouillons », même pièce jointe). Un écart rend
    l'étape qui l'a produit « partielle » : rien n'est recréé ni redéposé ici (lecture seulement)."""
    row = _acces(desk, owner, role, ident)
    m = modele(row['modele'])
    indisponibles = []
    ecarts = controler_livrables(desk, m, row, indisponibles)
    if indisponibles and not ecarts:   # 5.6.121 (B120-04) : rien de constaté, rien de conclu : la mission reste en l'état
        raise Stop('verification_brouillon_indisponible')
    if ecarts:
        etapes = dict(row['etapes'])
        for lid, motif in ecarts.items():
            for x in m['etapes']:
                if lid in x['livrables'] and (etapes.get(x['id']) or {}).get('etat') == 'fait':
                    etapes[x['id']] = {**etapes[x['id']], 'etat': 'partiel', 'message': motif, 'le': _maintenant()}
        livrables = {k: ({**v, 'etat': 'a_verifier', 'motif': ecarts[k]} if k in ecarts else v) for k, v in row['livrables'].items()}
        row = _ecrire(desk, row, row['revision'], etapes=etapes, livrables=livrables)
        _journal(desk, row['id'], '', 'verification_ecarts', ecarts, owner)
        desk.db.commit()
    row = _avancer(desk, owner, role, row)
    out = carte(desk, row, owner, role)
    out['modele120']['verification'] = {'ecarts': ecarts, 'le': _maintenant()}
    if indisponibles:   # écarts réels enregistrés ; les brouillons non relus restent à vérifier (ni écart ni succès)
        out['modele120']['verification'].update({'non_verifies': indisponibles, 'message': MESSAGES['verification_brouillon_indisponible']})
    return out


def controler_livrables(desk, m, row, indisponibles=None):
    """{livrable: motif} des écarts constatés (lecture seule).

    5.6.121 (audit 5.6.120, B120-04) : un brouillon qui n'a pas pu être relu (messagerie injoignable) n'est ni un écart ni un succès. Sans
    liste ``indisponibles``, le contrôle s'arrête sur ``verification_brouillon_indisponible`` (une validation ne se fait jamais sur un contrôle
    incomplet) ; avec une liste, le livrable y est ajouté et le contrôle des autres continue."""
    ecarts = {}
    client = None
    for lid, l in row['livrables'].items():
        if l.get('etat') != 'pret':
            continue
        if l.get('chemin') and l.get('sha256'):
            client = client or _client(desk)
            try:
                info = client.stat(l['chemin'])
                raw = client.download({**info, 'path': l['chemin']})
            except Stop:
                ecarts[lid] = 'Fichier introuvable dans le dossier : %s.' % (l.get('nom') or l['chemin'])
                continue
            if _sha(raw) != l['sha256']:
                ecarts[lid] = 'Fichier modifié depuis le contrôle : %s.' % (l.get('nom') or l['chemin'])
        preuve = l.get('preuve') or {}
        if preuve.get('mode') == 'imap' and preuve.get('message_id'):
            try:
                trouves = _brouillons(desk, preuve['message_id'])
            except Stop:
                # Indisponibilité ≠ contrôle réussi, ni preuve de disparition du brouillon : états et corrections conservés.
                if indisponibles is None:
                    raise Stop('verification_brouillon_indisponible') from None
                indisponibles.append(lid)
                continue
            if len(trouves) != 1:
                ecarts[lid] = 'Brouillon non retrouvé dans « Brouillons ».' if not trouves else 'Plusieurs brouillons portent le même identifiant.'
            elif preuve.get('piece_sha256') and [_sha(p.get_payload(decode=True) or b'') for p in _pieces(trouves[0].msg)] != [preuve['piece_sha256']]:
                ecarts[lid] = 'La pièce jointe du brouillon n’est plus le PDF contrôlé.'
    return ecarts


def empreinte_travaux(m, row):
    """Ce que l'avocat valide : rôles, chemins, empreintes, preuves et états de tous les livrables."""
    corps = {lid: [l.get('etat'), l.get('chemin'), l.get('sha256'), (l.get('preuve') or {}).get('message_id'), (l.get('preuve') or {}).get('uid')]
             for lid, l in sorted(row['livrables'].items())}
    return _sha(_canon({'m': m['id'], 'v': m['version'], 'l': corps}))


def valider(desk, owner, role, ident, empreinte, revision=None):
    """L'avocat valide l'ensemble (empreinte affichée) ; chaque fichier est relu avant. Rien n'est envoyé : l'envoi reste son geste."""
    if role not in VALIDEURS:
        raise Stop('role_insuffisant')
    row = _acces(desk, owner, role, ident)
    m = modele(row['modele'])
    if row['etat'] not in ('a_valider', 'validee'):
        raise Stop('validation_non_demandee')
    if str(empreinte or '') != empreinte_travaux(m, row):
        raise Stop('empreinte_perimee')
    ecarts = controler_livrables(desk, m, row)
    if ecarts:
        return verifier(desk, owner, role, ident)
    validation = {'empreinte': str(empreinte), 'par': owner, 'le': _maintenant(), 'envoye': False}
    row = _ecrire(desk, row, row['revision'], validation=validation, etat='validee')
    _journal(desk, row['id'], '', 'validation', validation, owner)
    desk.db.commit()
    desk.audit('modele_mission56120_validee', {'mission': row['id'], 'modele': m['id'], 'dossier': row['dossier'], 'envoi': False})
    return carte(desk, row, owner, role)


# ======================================================================================== carte : les quatre éléments
def _lien_livrable(desk, l, prefix=''):
    """Lien du lecteur commun (``/livrables/<document>``) et référence courte, la même sur chaque écran."""
    from .interface56119 import document_par_chemin, reference
    doc = str(l.get('document_id') or '')
    if not doc and l.get('chemin'):
        try:
            doc = document_par_chemin(desk, l['chemin'], l.get('sha256') or '')
        except sqlite3.Error:
            doc = ''
    if not doc:
        return '', ''
    q = {'version': l['version_id']} if l.get('version_id') else {}
    return prefix + '/livrables/' + doc + (('?' + urlencode(q)) if q else ''), reference(doc)


def _questions(m, row, plan):
    """« Ce qui manque » : les questions ouvertes, regroupées, avec la proposition sourcée (« Retenir ») et l'étape qui l'attend."""
    from . import questionnaires56108 as QS
    pour = {}
    for x in m['etapes']:
        for c in x['requiert']:
            pour.setdefault(c, []).append(x['libelle'])
    champs = {c['id']: c for c in m['questionnaire']['champs']}
    out = []
    for q in plan['questions']:
        c = champs[q['champ']]
        out.append({'champ': q['champ'], 'libelle': q['libelle'], 'type': q['type'], 'groupe': QS.LIBELLES_GROUPES.get(q['groupe'], q['groupe']),
                    'aide': c.get('aide', ''), 'options': c.get('options') or [], 'multiligne': bool(c.get('multiligne')), 'devise': c.get('devise', ''),
                    'motif': QS.MOTIFS.get(q['motif'], q['motif']), 'proposition': q['proposition'],
                    'proposition_affichee': QS.affichage(c, q['proposition']) if q['proposition'] is not None else '',
                    'sources': [{'titre': s['titre'], 'emplacement': s['emplacement'], 'extrait': s['extrait']} for s in q['sources']][:3],
                    'indispensable': q['champ'] in pour, 'pour': pour.get(q['champ'], [])[:3], 'statut': q['statut']})
    out.sort(key=lambda q: (not q['indispensable'],))
    return out


def arbitrages(m, questions, n=3):
    """5.6.122 (CJ6, R21) : les trois arbitrages prioritaires de « Ce qui manque », chacun avec sa SOURCE (où la valeur a été trouvée, ou
    « aucune source » : à décider), son EFFET (les travaux qu'il débloque) et le CHOIX proposé (valeur sourcée à retenir, options, ou saisie).
    Priorité : indispensable d'abord, puis le nombre de travaux bloqués, puis l'ordre du questionnaire. Lecture seule ; rien n'est retenu
    sans geste ; deux valeurs différentes restent un choix de l'avocat (jamais départagées par le code)."""
    bloques = {}
    for x in m['etapes']:
        for c in x['requiert']:
            bloques[c] = bloques.get(c, 0) + 1
    rang = sorted(enumerate(questions), key=lambda iq: (not iq[1]['indispensable'], -bloques.get(iq[1]['champ'], 0), iq[0]))
    out = []
    for _, q in rang[:n]:
        sources = q.get('sources') or []
        if q.get('proposition') is not None and len(sources) <= 1:
            choix = {'nature': 'retenir', 'libelle': 'Retenir « %s » ou saisir une autre valeur' % (q.get('proposition_affichee') or q['proposition'])}
        elif len(sources) > 1:
            choix = {'nature': 'departager', 'libelle': 'Deux valeurs trouvées : choisir laquelle retenir'}
        elif q.get('options'):
            choix = {'nature': 'options', 'libelle': 'Choisir parmi : %s' % ', '.join(str(o.get('libelle', o) if isinstance(o, dict) else o) for o in q['options'][:4])}
        else:
            choix = {'nature': 'saisir', 'libelle': 'Saisir la réponse'}
        src = sources[0] if sources else None
        out.append({'champ': q['champ'], 'libelle': q['libelle'],
                    'source': (' — '.join(x for x in (src.get('titre'), src.get('emplacement')) if x) if src else ''),
                    'effet': ('Débloque : %s' % ', '.join(q['pour'])) if q.get('pour') else 'Précise le travail ; rien n’en dépend directement',
                    'bloques': bloques.get(q['champ'], 0), 'choix': choix})
    return out


def _controles_distincts(liste):
    """5.6.122 (CJ6, R38) : un résultat envoyé en brouillon avec un PDF se prouve par TROIS contrôles distincts, jamais confondus : PDF lisible,
    bon destinataire, pièce jointe retrouvée dans le brouillon (même empreinte). Ajoutés d'office avant « piece_jointe_identique »."""
    out = []
    for c in liste:
        if c == 'piece_jointe_identique':
            out += [x for x in ('pdf_lisible', 'destinataire_controle') if x not in liste and x not in out]
        out.append(c)
    return out


def _prochaine(m, row, plan, questions):
    etat = row['etat']
    etapes = row['etapes']
    if etat == 'a_completer':
        n = len([q for q in questions if q['indispensable']]) or len(questions)
        return {'code': 'completer', 'libelle': 'Répondez %s dans « Ce qui manque » : les travaux qui n’en dépendent pas continuent.' % (
            'à la question' if n == 1 else 'aux %d questions' % n), 'bouton': 'Enregistrer les réponses'}
    if etat == 'partielle':
        x = next((x for x in m['etapes'] if (etapes.get(x['id']) or {}).get('etat') in ('partiel', 'bloque')), None)
        if x is None:
            l = next((l for l in row['livrables'].values() if l.get('etat') != 'pret' and l.get('motif')), None)
            return {'code': 'verifier', 'libelle': (l or {}).get('motif') or 'Un travail indispensable n’est pas prouvé : vérifiez-le.', 'bouton': 'Vérifier'}
        detail = (etapes.get(x['id']) or {}).get('message', '') if x else ''
        partiel = x is not None and (etapes.get(x['id']) or {}).get('etat') == 'partiel' and (etapes[x['id']].get('recus') or {}).get('depot') == 'incertain'
        return {'code': 'reprendre', 'libelle': 'Reprendre l’étape « %s » : %s' % (x['libelle'], detail) if x else 'Reprendre la mission.',
                'bouton': 'Reprendre', 'etape': x['id'] if x else '', 'redeposer': partiel}
    if etat == 'geste':
        x = next(x for x in m['etapes'] if (etapes.get(x['id']) or {}).get('etat') == 'geste')
        return {'code': 'geste', 'libelle': x['geste'] or (etapes[x['id']].get('message') or x['libelle']), 'etape': x['id'],
                'livrable': (etapes[x['id']].get('recus') or {}).get('livrable_attendu', '')}
    if etat == 'a_valider':
        return {'code': 'valider', 'libelle': m['prochaine_action']['libelle'], 'bouton': 'Valider l’ensemble', 'detail': m['prochaine_action']['detail']}
    if etat == 'validee':
        p = row['prochaine'] or {}
        suivi = p.get('suivi') or m['prochaine_action']['suivi']
        return {'code': 'suivi', 'libelle': (suivi + (' — le %s' % p['echeance'] if p.get('echeance') else '')) if suivi else m['prochaine_action']['libelle'],
                'detail': m['prochaine_action']['detail']}
    return {'code': 'preparer', 'libelle': 'Préparer les travaux : les étapes prêtes s’exécutent, les autres attendent leurs informations.',
            'bouton': 'Préparer les travaux'}


def vue(desk, row, owner='', role='', prefix=''):
    """Données des quatre éléments (lecture seule : aucune écriture, aucun appel distant)."""
    from . import resultat56118 as R
    m = modele(row['modele'])
    plan = _plan(m, row)
    dossiers = {str(x['id']): x for x in load_matters(desk.c)}
    d = dossiers.get(row['dossier'])
    client_nom = plan['valeurs'].get('client_nom') or ''
    elements, travaux = [], []
    for spec in m['livrables']:
        l = row['livrables'].get(spec['id'])
        if not l:
            if spec['indispensable'] and _livrable_attendu(m, row, spec['id']):
                travaux.append({'id': spec['id'], 'libelle': spec['libelle'], 'etat': 'manquant', 'etat_libelle': R.ETATS_ELEMENT['manquant'],
                                'indispensable': True, 'href': '', 'reference': ''})
            continue
        href, ref = _lien_livrable(desk, l, prefix)
        etat = l.get('etat') if l.get('etat') in R.ETATS_ELEMENT else 'a_verifier'
        elements.append(R.element(spec['role'], l.get('libelle') or spec['libelle'], l.get('etape', ''), l.get('chemin', ''), l.get('sha256', ''),
                                  l.get('taille', 0), l.get('pages', 0), l.get('apercu', ''), etat, l.get('motif', ''), origine=SERVICE,
                                  role_libelle=spec['libelle']))
        preuve = l.get('preuve') or {}
        travaux.append({'id': spec['id'], 'libelle': l.get('libelle') or spec['libelle'], 'etat': etat, 'etat_libelle': R.ETATS_ELEMENT[etat],
                        'indispensable': spec['indispensable'], 'href': href, 'reference': ref, 'nom': l.get('nom') or '', 'motif': l.get('motif', ''),
                        'apercu': R.apercu_texte(l.get('apercu', ''), 400), 'preuve': {k: preuve.get(k) for k in ('mode', 'dossier', 'destinataire', 'piece', 'uid')
                                                                                    if preuve.get(k)},
                        'remis': l.get('remis') or None, 'tableau': l.get('tableau') or None})
    reste = []
    for x in m['etapes']:
        reste += (row['etapes'].get(x['id']) or {}).get('reste') or []
    questions = _questions(m, row, plan)
    carte_commune = R.carte(m['libelle'], elements, reste, (), (), 'a_valider' if row['etat'] in ('a_valider', 'validee') else 'en_preparation',
                            row['validation'] or None, source=KIND, objet=row['id'])
    etapes = []
    for x in m['etapes']:
        s = row['etapes'].get(x['id']) or {'etat': 'en_attente'}
        recus = s.get('recus') or {}
        etapes.append({'id': x['id'], 'libelle': x['libelle'], 'etat': s.get('etat', 'en_attente'), 'etat_libelle': ETATS_ETAPE.get(s.get('etat', 'en_attente'), ''),
                       'message': s.get('message', ''), 'competence': COMPETENCES[x['competence']], 'ia': x['ia'], 'facultative': x['facultative'],
                       'recus': {k: v for k, v in recus.items() if isinstance(v, (str, int, float)) and not str(k).startswith('_')}, 'le': s.get('le', ''),
                       'petits_modeles': x['petits_modeles']})
    return {'id': row['id'], 'revision': row['revision'], 'etat': row['etat'], 'etat_libelle': ETATS_MISSION.get(row['etat'], row['etat']),
            'modele': statut_effectif(desk, m),
            'objectif': {'texte': m['objectif'], 'client': str(client_nom), 'dossier': matter_display(d) if d else row['dossier'], 'role_avocat': m['role_avocat'],
                         'perimetre': m['perimetre'], 'interdits': [INTERDITS[x] for x in m['interdits']], 'resultat': m['resultat'],
                         'origine': ORIGINES.get(row['origine'], ''), 'instruction': row['instruction'][:600]},
            'manque': {'questions': questions, 'arbitrages': arbitrages(m, questions), 'continuent': [x['libelle'] for x in m['etapes'] if (row['etapes'].get(x['id']) or {}).get('etat') == 'fait']},
            'travaux': travaux, 'reste_a_verifier': carte_commune['reste_a_verifier'],
            'prochaine': _prochaine(m, row, plan, questions), 'etapes': etapes, 'empreinte': empreinte_travaux(m, row),
            'controles': [CONTROLES[c] for c in m['controles_fin']], 'note': NOTE, 'validation': row['validation'] or None,
            'envoye': False, 'sources_officielles': m['sources_officielles'],
            'continuite': _continuite_sure(desk, row, m, owner, role, prefix)}


def _continuite_sure(desk, row, m, owner, role, prefix):
    """5.6.120 (PV5) : la suite de la mission ne ferme jamais la carte : un registre illisible donne une suite vide, dite."""
    if not row['dossier']:
        return None
    try:
        return continuite(desk, row, m, owner, role, prefix)
    except (Stop, sqlite3.Error, KeyError, TypeError, ValueError):
        return {'etapes': [], 'geste': None, 'engagements': [], 'note': 'La suite de gestion n’a pas pu être lue pour l’instant.'}


def statut_effectif(desk, m):
    """5.6.120 (PV4) : statut du modèle affiché dans la carte. Un modèle déclaré « qualifié » que le banc de missions voit échouer
    régulièrement (au-delà du seuil réglable) redevient « expérimental », avec le motif du banc ; sans passage, ou faute d'effectif, le statut
    déclaré reste."""
    out = {'id': m['id'], 'version': m['version'], 'libelle': m['libelle'], 'statut': m['statut'], 'statut_libelle': STATUTS_MODELE[m['statut']]}
    if m['statut'] != 'qualifie':
        return out
    try:
        from .banc_missions56120 import statut_modele
        banc = statut_modele(desk, m['id'])
    except Exception:   # noqa: BLE001 — banc illisible : le statut déclaré reste
        banc = None
    if banc and banc['statut'] == 'experimentale' and banc['taux_echec_pct'] > banc['reglages']['seuil_echec_pct'] and banc['passages'] >= banc['reglages']['effectif_minimal']:
        out.update(statut='experimental', statut_libelle='Expérimental (banc de missions)', banc={'motif': banc['motif'], 'passages': banc['passages']})
    return out


def carte(desk, row, owner='', role='', prefix=''):
    """Carte de mission (même forme que les autres cartes du volet et de la page Missions) portant ``modele120`` (les quatre éléments)."""
    m = modele(row['modele'])
    v = vue(desk, row, owner, role, prefix)
    code, libelle = PANNEAU.get(row['etat'], ('en_cours', ETATS_MISSION.get(row['etat'], '')))
    titre = row['instruction'] or m['libelle']
    out = {'id': PREFIXE_ID + row['id'], 'kind': KIND, 'state': 'prepared' if row['etat'] in ('a_valider', 'validee') else 'decision',
           'label': m['libelle'], 'title': titre, 'instruction': titre, 'matter': row['dossier'], 'matter_label': v['objectif']['dossier'],
           'request_key': row['cle'], 'created': row['cree_le'], 'updated': row['maj_le'],
           'panneau': {'code': code, 'libelle': libelle},
           'lignes': {'demande': 'Mission guidée : %s — %s' % (m['libelle'], STATUTS_MODELE[m['statut']].lower()), 'prepare': '', 'depot': '', 'echec': ''},
           'plan': {'deliverable': m['libelle'], 'steps': [x['libelle'] for x in m['etapes']], 'restrictions': [INTERDITS[x] for x in m['interdits']]},
           'exceptions': [], 'context': {}, 'result': {'message': v['etat_libelle']}, 'modele120': v}
    from .missions567 import ligne_liste
    out['ligne115'] = ligne_liste(out)
    return out


def carte_mission(desk, ident, owner, role='avocat', prefix=''):
    """``m567/mission?id=mm120-…`` : la carte telle qu'elle est maintenant (lecture seule)."""
    if not str(ident or '').startswith(PREFIXE_ID):
        raise Stop('mission_absente')
    _cabinet(desk)
    return carte(desk, _acces(desk, owner, role, ident), owner, role, prefix)


def listing(desk, owner, admin=False, limite=40):
    """Missions guidées pour la liste de la page Missions (même objet, même identifiant) ; table absente : aucune (lecture seule)."""
    if not _table_presente(desk):
        return []
    _cabinet(desk)
    rows = desk.db.execute('SELECT * FROM modeles_mission56120' + ('' if admin else ' WHERE auteur=?') + ' ORDER BY cree_le DESC LIMIT ?',
                           ((int(limite),) if admin else (owner, int(limite)))).fetchall()
    out = []
    for r in rows:
        try:
            out.append(carte(desk, _charger(dict(r)), owner, 'administrateur' if admin else 'avocat'))
        except Stop:
            continue
    return out


def du_dossier(desk, dossier, owner, role):
    if not _table_presente(desk):
        return []
    rows = desk.db.execute('SELECT * FROM modeles_mission56120 WHERE dossier=?' + ('' if role == 'administrateur' else ' AND auteur=?') +
                           ' ORDER BY cree_le DESC LIMIT 20', (dossier,) if role == 'administrateur' else (dossier, owner)).fetchall()
    return [_charger(dict(r)) for r in rows]


# ======================================================================================== outils communs des actions
def _texte_docx(raw):
    """Paragraphes d'un DOCX (texte seulement), dans l'ordre."""
    import xml.etree.ElementTree as ET
    W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        racine = ET.fromstring(z.read('word/document.xml'))
    return [''.join(t.text or '' for t in p.iter(W + 't')) for p in racine.iter(W + 'p')]


def texte_fichier(raw, nom):
    """Texte d'un document (paragraphes) : DOCX, PDF (lecteur PDF du produit), texte ; ``Stop`` pour un format non lu."""
    ext = PurePosixPath(str(nom)).suffix.lower()
    if ext == '.docx':
        try:
            return [p for p in _texte_docx(raw)]
        except (zipfile.BadZipFile, KeyError, Exception):   # noqa: BLE001 — paquet illisible
            raise Stop('document_illisible') from None
    if ext == '.pdf':
        from .offre56109 import texte_pdf
        t = texte_pdf(bytes(raw))
        if t is None:
            raise Stop('document_illisible')
        return t.split('\n')
    if ext in ('.txt', '.md'):
        try:
            return raw.decode('utf-8-sig').split('\n')
        except UnicodeDecodeError:
            return raw.decode('cp1252', errors='replace').split('\n')
    raise Stop('format_document_non_lu')


def _lire_fichier(ctx, chemin):
    client = ctx.client()
    info = client.stat(chemin)
    raw = client.download({**info, 'path': chemin})
    return raw, info


def _registre(desk, chemin, sha):
    """(document_id, version_id) du livrable inscrit au registre commun pour ce fichier (lecture seule)."""
    try:
        r = desk.db.execute('SELECT document_id, version_id FROM prepared_items5689 WHERE path=? AND sha256=? ORDER BY version_number DESC LIMIT 1',
                            (chemin, sha)).fetchone()
    except sqlite3.Error:
        return '', ''
    return (r['document_id'], r['version_id']) if r else ('', '')


def _ecrire_livrable(ctx, chemin_voulu, raw, mime, kind, titre, objet):
    """Écrit un NOUVEAU fichier dans le dossier (nom libre, jamais d'écrasement), le relit, l'inscrit au registre commun. Même objet déjà écrit
    avec le même contenu (reprise) : rien n'est réécrit, le fichier déjà inscrit est repris."""
    from . import livrables5689 as liv
    from .questionnaire56117 import _chemin_libre
    desk, client = ctx.desk, ctx.client()
    sha = _sha(raw)
    deja = ctx.recus.get('fichier_' + objet)
    if deja and deja.get('sha256') == sha:
        try:
            info = client.stat(deja['chemin'])
            if _sha(client.download({**info, 'path': deja['chemin']})) == sha:
                doc, ver = _registre(desk, deja['chemin'], sha)
                return {**deja, 'document_id': doc, 'version_id': ver}
        except Stop:
            pass
    dossier = ctx.dossier()
    from .common import clean_path
    repertoire = clean_path(dossier['path'] + '/' + SOUS_DOSSIER)
    try:
        client.ensure_folder(repertoire, dossier['path'])
    except Stop:
        pass
    cible = _chemin_libre(client, clean_path(repertoire + '/' + chemin_voulu))
    sortie = liv.Sortie(desk, SERVICE, '%s:%s' % (ctx.ident, objet), sha, matter=ctx.row['dossier'], kind=kind, title=titre, path=cible, mime=mime, sha256=sha,
                        provenance={'producteur': SERVICE, 'mission': PREFIXE_ID + ctx.ident, 'modele': ctx.modele['id'], 'etape': ctx.etape['id']},
                        owner=ctx.owner, label='%s (mission guidée)' % titre[:120])
    client.put_file(cible, raw, mime)
    info = client.stat(cible)
    relu = client.download({**info, 'path': cible})
    if _sha(relu) != sha:
        raise Stop('fichier_ecrit_different')
    sortie.constater(client, cible, relu)
    desk.db.commit()
    doc, ver = _registre(desk, cible, sha)
    return {'chemin': cible, 'nom': PurePosixPath(cible).name, 'sha256': sha, 'taille': len(raw), 'document_id': doc, 'version_id': ver}


def _candidat(valeur, source_id, version, titre, emplacement='', extrait='', fait_valide=False):
    return {'accessible': True, 'source_verifiee': True, 'source_id': str(source_id)[:200], 'source_version': str(version)[:80], 'valeur': valeur,
            'titre': str(titre)[:200], 'emplacement': str(emplacement)[:200], 'extrait': str(extrait)[:300], 'fait_valide': bool(fait_valide)}


def _jour_cabinet(desk):
    from .catalogue56109 import jour_cabinet
    j = jour_cabinet(desk)
    return date.fromisoformat(j) if isinstance(j, str) else j


def _date_fr(jour):
    from .questionnaire56117 import date_fr
    return date_fr(jour.isoformat() if isinstance(jour, date) else str(jour))


def _boite(desk):
    if BOITE is not None:
        return BOITE(desk.c['mail'])
    from .mailbox import Mailbox
    return Mailbox(desk.c['mail'])


def _messagerie(desk):
    cfg = desk.c.get('mail') or {}
    return BOITE is not None or bool(cfg.get('enabled') and cfg.get('host') and (cfg.get('password_file') or cfg.get('authentification')))


def _brouillons(desk, message_id):
    from .maildraft5613 import find_existing
    box = _boite(desk)
    try:
        return find_existing(box, desk.c['mail'].get('drafts') or 'Drafts', message_id)
    finally:
        try:
            box.close()
        except Exception:   # noqa: BLE001
            pass


def _pieces(msg):
    return [p for p in msg.iter_attachments()]


def _message(desk, owner, ctx, destinataire, objet, corps, pieces, reponse_a=''):
    """Projet de courriel (jamais envoyé) : identifiant déterministe (mission + étape + empreinte des pièces) : la reprise retrouve le même."""
    from email import policy
    from email.message import EmailMessage
    from email.utils import formataddr, format_datetime
    from .sens5643 import check_recipients
    from .signature56102 import effective, poser, de_configuration
    cfg = desk.c.get('mail') or {}
    if not cfg.get('from_address') or '\r' in str(cfg.get('from_name', '')) or '\n' in str(cfg.get('from_name', '')):
        raise Stop('identite_messagerie_absente')
    check_recipients(destinataire, (), cfg)
    cle = _sha('mm120|%s|%s|%s' % (ctx.ident, ctx.etape['id'], '|'.join(_sha(p[1]) for p in pieces)))
    msg = EmailMessage(policy=policy.SMTP)
    msg['From'] = formataddr((str(cfg.get('from_name') or 'Cabinet'), cfg['from_address']))
    msg['To'] = destinataire
    msg['Subject'] = objet[:200]
    msg['Date'] = format_datetime(datetime.now(timezone.utc))
    msg['Message-ID'] = '<axiorhub-mm120-%s@mail-agent.local>' % cle[:48]
    msg['X-AxiorHub-Draft-Key'] = 'mm120:' + cle
    if reponse_a and re.fullmatch(r'<[^<>\s]{3,300}>', reponse_a):
        msg['In-Reply-To'] = reponse_a
        msg['References'] = reponse_a
    try:
        sig = effective(desk, owner)
    except Exception:   # noqa: BLE001 — signature illisible : celle de la configuration
        sig = None
    poser(msg, corps, sig if sig is not None else de_configuration(cfg), list(pieces))
    return msg


def deposer_brouillon(ctx, destinataire, objet, corps, pieces, reponse_a=''):
    """Dépôt UNIQUE dans « Brouillons » (aucun envoi), relu ensuite ; reçus durables. L'intention (identifiant du message) est notée AVANT le
    dépôt : à la reprise, le même identifiant est recherché ; absent après un dépôt incertain, l'étape reste partielle jusqu'au geste de
    l'avocat (« Redéposer après vérification »). Sans messagerie configurée : projet .eml non envoyé, signalé."""
    from email import policy
    desk = ctx.desk
    msg = _message(desk, ctx.owner, ctx, destinataire, objet, corps, pieces, reponse_a)
    mid = str(msg['Message-ID'])
    shas = [_sha(p[1]) for p in pieces]
    base = {'message_id': mid, 'destinataire': destinataire, 'objet': objet[:200], 'pieces_sha256': shas, 'piece_sha256': shas[0] if len(shas) == 1 else '',
            'piece': pieces[0][0] if pieces else '', 'envoye': False}
    if not _messagerie(desk):
        msg['X-Unsent'] = '1'
        brut = msg.as_bytes(policy=policy.SMTP)
        return {'etat': 'fait', 'mode': 'eml', 'eml': brut, **base}
    recu = ctx.recus.get('depot_' + ctx.etape['id']) or {}
    if recu.get('message_id') and recu['message_id'] != mid:
        recu = {}   # autre contenu (nouvelle pièce, nouvelle version) : autre brouillon, l'ancien reste dans Brouillons
    dossier = desk.c['mail'].get('drafts') or 'Drafts'
    trouves = _brouillons(desk, mid)
    if not trouves:
        if recu.get('etat') == 'en_cours' and not (ctx.geste or {}).get('redeposer'):
            return {'etat': 'incertain', **base}
        from .pause5629 import checkpoint
        checkpoint(desk)
        ctx.noter_intention({'etat': 'en_cours', 'message_id': mid, 'le': _maintenant()})
        box = _boite(desk)
        try:
            box.append_draft(msg)
        except Exception:   # noqa: BLE001 — réponse perdue : jamais de second dépôt aveugle, on relit
            pass
        finally:
            try:
                box.close()
            except Exception:   # noqa: BLE001
                pass
        trouves = _brouillons(desk, mid)
        if not trouves:
            return {'etat': 'incertain', **base}
    if len(trouves) != 1:
        raise Stop('plusieurs_brouillons_meme_identifiant')
    saved = trouves[0]
    from .mailbox import addresses
    ecarts = []
    if '\\Draft' not in (getattr(saved, 'flags', None) or ()):
        ecarts.append('drapeau_brouillon')
    if addresses(str(saved.msg.get('To', ''))) != addresses(destinataire):
        ecarts.append('destinataire')
    if [_sha(p.get_payload(decode=True) or b'') for p in _pieces(saved.msg)] != shas:
        ecarts.append('piece_jointe')
    if ecarts:
        raise Stop('projet_courriel_non_conforme:' + ','.join(ecarts))
    return {'etat': 'fait', 'mode': 'imap', 'dossier': dossier, 'uid': str(saved.uid), 'uidvalidity': str(getattr(saved, 'uidvalidity', '') or ''),
            'verifie_le': _maintenant(), **base}


def _noter_intention(ctx, recu):
    """Note l'intention de dépôt (identifiant du message) dans la mission AVANT l'effet : une coupure ne fait jamais oublier le dépôt."""
    row = _charger(dict(ctx.desk.db.execute('SELECT * FROM modeles_mission56120 WHERE id=?', (ctx.ident,)).fetchone()))
    etapes = dict(row['etapes'])
    s = dict(etapes.get(ctx.etape['id']) or {})
    s['recus'] = {**(s.get('recus') or {}), 'depot_' + ctx.etape['id']: recu, 'depot': 'en_cours'}
    s['etat'] = 'partiel'
    s['message'] = 'Dépôt du brouillon en cours.'
    etapes[ctx.etape['id']] = s
    nouveau = _ecrire(ctx.desk, row, row['revision'], etapes=etapes)
    _journal(ctx.desk, ctx.ident, ctx.etape['id'], 'intention_depot', {'message_id': recu.get('message_id')}, ctx.owner)
    ctx.desk.db.commit()
    ctx.row.update(nouveau)
    ctx.recus = dict(s['recus'])


Contexte.noter_intention = _noter_intention


def _resultat_depot(ctx, out, lid, libelle):
    """Reçus et livrable « projet de courriel » d'un dépôt ; incertain : étape partielle, reçus gardés, aucun nouveau dépôt automatique."""
    from . import livrables5689 as liv
    recu = {k: v for k, v in out.items() if k not in ('eml', 'etat')}
    if out['etat'] == 'incertain':
        return {'etat': 'partiel', 'message': 'Dépôt incertain : vérifiez « Brouillons » dans votre messagerie avant de redéposer (aucun second dépôt '
                                              'automatique).', 'recus': {'depot_' + ctx.etape['id']: {**recu, 'etat': 'en_cours'}, 'depot': 'incertain'}}
    livrable = {'etat': 'pret', 'libelle': libelle, 'etape': ctx.etape['id'], 'preuve': recu, 'apercu': out.get('objet', '')}
    if out['mode'] == 'eml':
        fichier = _ecrire_livrable(ctx, 'Projet de courriel - %s.eml' % re.sub(r'[^A-Za-z0-9 _-]+', '-', libelle)[:60], out['eml'], 'message/rfc822', 'courriel',
                                   libelle, lid)
        livrable.update(fichier)
        livrable['etat'] = 'a_verifier'
        livrable['motif'] = 'Messagerie non configurée : projet .eml conservé dans le dossier, à ouvrir dans votre messagerie (rien n’est envoyé).'
        return {'etat': 'fait', 'recus': {'depot_' + ctx.etape['id']: {**recu, 'etat': 'eml'}, 'depot': 'eml', 'fichier_' + lid: fichier},
                'livrables': {lid: livrable}, 'reste': [livrable['motif']]}
    try:
        liv.ensure_schema(ctx.desk)
        liv.observe(ctx.desk, {'service': SERVICE, 'object': '%s:%s' % (ctx.ident, lid), 'version': out['message_id'], 'matter': ctx.row['dossier'],
                               'kind': 'courriel', 'title': out.get('objet') or libelle, 'owner': ctx.owner, 'state': 'verified',
                               'deposit_state': 'imap_verified', 'deposit_ref': '%s:%s' % (out.get('uidvalidity', ''), out.get('uid', '')),
                               'provenance': {'producteur': SERVICE, 'mission': PREFIXE_ID + ctx.ident, 'message_id': out['message_id'],
                                              'piece_sha256': out.get('piece_sha256', '')}})
        ctx.desk.db.commit()
    except (sqlite3.Error, Stop, KeyError, ValueError):
        pass   # le registre se reconstitue ; la preuve du dépôt est dans la mission
    return {'etat': 'fait', 'message': 'Brouillon déposé dans « %s » et relu ; rien n’est envoyé.' % out.get('dossier', 'Brouillons'),
            'recus': {'depot_' + ctx.etape['id']: {**recu, 'etat': 'depose'}, 'depot': 'depose'}, 'livrables': {lid: livrable}}


# ======================================================================================== actions communes
@action('courriel.lire_demande', libelle='Lire la demande reçue')
def a_lire_demande(ctx):
    """Courriel de la demande (relevé du collecteur : expéditeur, objet, identifiant du message) et fiche du dossier → propositions SOURCÉES
    (adresse, nom, objet) ; aucune valeur n'est retenue sans geste de l'avocat."""
    from .factures56118 import _source_courriel
    cle = ctx.row['entrees'].get('mail_key') or ''
    src = _source_courriel(ctx.desk, cle) if cle else {}
    props, recus = {}, {}
    if src.get('expediteur'):
        try:
            import pathlib
            rapport = json.loads((pathlib.Path(ctx.desk.c['state_dir']) / 'reports' / (cle + '.json')).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            rapport = {}
        titre = 'Courriel reçu « %s »' % (src.get('objet') or 'sans objet')
        props['client_courriel'] = [_candidat(src['expediteur'], 'courriel:' + cle, cle[:16], titre, 'expéditeur')]
        if src.get('objet'):
            props['objet_mission'] = [_candidat(re.sub(r'^(?:re|tr|fwd?)\s*:\s*', '', src['objet'], flags=re.I).strip()[:400], 'courriel:' + cle, cle[:16], titre, 'objet')]
        nom = str(rapport.get('sender_name') or '').strip()
        if nom:
            props['client_nom'] = [_candidat(nom[:200], 'courriel:' + cle, cle[:16], titre, 'expéditeur')]
        recus.update(courriel=cle, expediteur=src['expediteur'], objet=src.get('objet', ''), message_id=str(rapport.get('message_id') or '')[:300])
    d = ctx.dossier()   # la fiche du dossier ne sert qu'à défaut du courriel : la demande reçue reste la source de l'adresse
    if 'client_courriel' not in props:
        for c in d.get('correspondents') or []:
            if c.get('role') == 'client' and c.get('email'):
                props.setdefault('client_courriel', []).append(_candidat(str(c['email'])[:200], 'dossier:' + str(d['id']), 'fiche', 'Fiche du dossier',
                                                                         'correspondant client'))
    if d.get('client_name') and 'client_nom' not in props:
        props['client_nom'] = [_candidat(str(d['client_name'])[:200], 'dossier:' + str(d['id']), 'fiche', 'Fiche du dossier', 'client')]
    if not recus:
        recus['courriel'] = ''
    return {'etat': 'fait', 'recus': recus, 'propositions': props,
            'message': 'Demande lue : %s.' % (src.get('objet') or 'sans courriel source (adresse à confirmer)')}


def _modele_bareme(ctx):
    p = ctx.parametres
    if p.get('bareme'):
        return p['bareme']
    champ = p.get('bareme_depuis')
    if champ:
        valeur = ctx.valeur(champ)
        return (p.get('correspondance') or {}).get(valeur, valeur)
    return ''


@action('honoraires.bareme', libelle='Proposer les honoraires depuis le barème')
def a_bareme(ctx):
    """Proposition d'honoraires CALCULÉE par le code (``honoraires5653.estimate`` : diligences du modèle de la bibliothèque, niveau, taux du
    cabinet) ; montant PROPOSÉ, jamais retenu sans l'avocat ; explication et référence du calcul gardées."""
    from . import honoraires5653 as H
    nom = _modele_bareme(ctx)
    niveau = {'Simple': 'simple', 'Standard': 'standard', 'Complexe': 'complex', 'Très complexe': 'veryComplex'}.get(ctx.valeur('niveau') or 'Standard', 'standard')
    try:
        lignes = H.diligences_for(ctx.desk, nom, niveau)
    except Stop:
        return {'etat': 'bloque', 'message': 'Prestation absente du barème du cabinet : « %s ». Choisissez une autre prestation.' % nom}
    est = H.estimate(ctx.desk, {'mode': 'forfait', 'diligences': lignes})
    montant = '%d.%02d' % divmod(int(est['propose_ht_cents']), 100)
    champ = ctx.parametres.get('champ_montant', 'honoraires_ht')
    inclus = [l['libelle_client'] for l in est['lignes'] if l['statut'] == 'inclus']
    props = {champ: [_candidat(montant, 'bareme:' + est['reference_calcul'], H.ENGINE_VERSION[:40], 'Barème du cabinet : %s (%s)' % (nom, H.LEVEL_LABELS[niveau]),
                               'forfait proposé', ' '.join(est['explication'])[:300])]}
    if ctx.parametres.get('champ_perimetre'):
        props[ctx.parametres['champ_perimetre']] = [_candidat('\n'.join(inclus)[:3900], 'bareme:' + est['reference_calcul'], H.ENGINE_VERSION[:40],
                                                              'Barème du cabinet : %s' % nom, 'diligences incluses')]
    return {'etat': 'fait', 'propositions': props, 'recus': {'bareme': nom, 'niveau': niveau, 'reference_calcul': est['reference_calcul'],
                                                             'propose_ht_cents': int(est['propose_ht_cents']), 'explication': ' '.join(est['explication'])[:600]},
            'message': 'Forfait proposé par le barème : %s HT (à confirmer).' % H.fmt(int(est['propose_ht_cents'])),
            'reste': list(est['avertissements'])[:4]}


@action('suivi.prochaine', libelle='Enregistrer la prochaine action et le suivi')
def a_suivi(ctx):
    """Prochaine action enregistrée avec son échéance (jour du cabinet + délai du modèle) ; aucune tâche n'est envoyée à un tiers."""
    p = ctx.modele['prochaine_action']
    jour = _jour_cabinet(ctx.desk)
    echeance = (jour + timedelta(days=p['suivi_jours'])).isoformat() if p['suivi_jours'] else ''
    prochaine = {'libelle': p['libelle'], 'suivi': p['suivi'], 'echeance': echeance, 'echeance_fr': _date_fr(echeance) if echeance else '', 'le': _maintenant()}
    return {'etat': 'fait', 'prochaine': prochaine, 'recus': {'prochaine': p['libelle'][:200], 'echeance': echeance},
            'message': 'Prochaine action enregistrée%s.' % ((' ; suivi le ' + prochaine['echeance_fr']) if echeance else '')}


# ======================================================================================== parcours Prospect
@action('lettre.produire', distante=True, libelle='Lettre de mission sur le modèle du cabinet, PDF rouvert')
def a_lettre(ctx):
    """Lettre de mission par le questionnaire de mission du dossier (``questionnaire56117`` : modèle Word VALIDÉ du cabinet, contrôle après
    écriture et réouverture, PDF rouvert et contrôlé, registre commun). Les réponses de la mission y sont reportées (portée « mission »).
    Sans LibreOffice : PDF du texte du Word par le générateur intégré (mise en page simplifiée, dit tel quel), rouvert et contrôlé."""
    from . import questionnaire56117 as Q
    acteur = ctx.acteur()
    if ctx.role not in Q.ROLES_ACTION:
        raise Stop('role_insuffisant')
    mods = Q.modeles(ctx.desk)
    defaut = not mods['lettre_mission']['valide']   # 5.6.121 (lot PM, PM2) : sans modèle validé, trame par défaut (dite), jamais de blocage
    et = Q.etat(ctx.desk, acteur, ctx.row['dossier'])
    par = {v['cle']: v for v in et['champs']}
    from .honoraires5653 import fmt
    ht = int(round(float(ctx.valeur('honoraires_ht')) * 100))
    voulues = {'client_nom': ctx.valeur('client_nom'), 'client_adresse': ctx.valeur('client_adresse'), 'client_courriel': ctx.valeur('client_courriel'),
               'objet_mission': ctx.valeur('objet_mission'), 'avocat_nom': ctx.valeur('avocat_nom'), 'cabinet_nom': ctx.valeur('cabinet_nom'),
               'honoraires_mode': 'Forfait', 'honoraires_montant': '%s HT' % fmt(ht)}
    perimetre = ctx.valeur('perimetre') or ''
    if perimetre:
        voulues['perimetre'] = perimetre
    a_ecrire = {k: v for k, v in voulues.items() if v not in (None, '') and k in par and Q.norme(par[k]['valeur'], k) != Q.norme(v, k)}
    if a_ecrire:
        Q.repondre(ctx.desk, acteur, ctx.row['dossier'], a_ecrire, {k: v for k, v in a_ecrire.items()}, et['revision'],
                   ('mm120-%s-q%s' % (ctx.ident[:12], _sha(_canon(a_ecrire))[:10]))[:64], meta={'portee': 'mission', 'mission': PREFIXE_ID + ctx.ident,
                                                                                               'source': 'mission guidée'})
        et = Q.etat(ctx.desk, acteur, ctx.row['dossier'])
    if not et['complet']:
        libelles = {c['cle']: c['libelle'] for c in Q.CHAMPS}
        return {'etat': 'bloque', 'message': 'Questionnaire de mission incomplet : %s (fiche du dossier › Gestion › Convention et lettre de mission).'
                                              % ', '.join(libelles.get(k, k) for k in et['manquants_requis'])}
    if defaut:
        return _lettre_trame_defaut(ctx, Q, et)
    cle = ('mm120-%s-l%d' % (ctx.ident[:16], et['revision']))[:64]
    res = Q.produire(ctx.desk, acteur, ctx.row['dossier'], ['lettre_mission'], et['revision'], cle, ctx.client())
    p = next(x for x in res['productions'] if x['type_acte'] == 'lettre_mission')
    if p['etat_docx'] != 'pret' or not p['docx_chemin']:
        return {'etat': 'partiel', 'message': 'Lettre de mission écrite mais non confirmée (%s) : la même demande relit le même fichier.' % p['etat_docx'],
                'recus': {'production': p['id'], 'cle_production': cle}}
    ligne = ctx.desk.db.execute('SELECT docx_sha256, pdf_sha256, valeurs FROM questionnaire56117_productions WHERE id=?', (p['id'],)).fetchone()
    raw_docx, _ = _lire_fichier(ctx, p['docx_chemin'])
    sha_docx = _sha(raw_docx)
    if ligne['docx_sha256'] and sha_docx != ligne['docx_sha256']:
        return {'etat': 'partiel', 'message': 'La lettre de mission a été modifiée dans le dossier depuis son contrôle : relisez-la (rien n’est remplacé).',
                'recus': {'production': p['id']}}
    doc, ver = _registre(ctx.desk, p['docx_chemin'], sha_docx)
    livrables = {'lettre_word': {'etat': 'pret', 'libelle': 'Lettre de mission (Word, modèle du cabinet)', 'etape': ctx.etape['id'], 'chemin': p['docx_chemin'],
                                 'nom': p['docx_nom'], 'sha256': sha_docx, 'taille': len(raw_docx), 'document_id': doc, 'version_id': ver,
                                 'apercu': ' '.join(x for x in _texte_docx(raw_docx) if x.strip())[:400]}}
    reste = []
    zones = json.loads(ligne['valeurs'] or '{}')
    if p['etat_pdf'] in ('verifie', 'a_relire') and p['pdf_chemin']:
        raw_pdf, _ = _lire_fichier(ctx, p['pdf_chemin'])
        pdf = {'chemin': p['pdf_chemin'], 'nom': p['pdf_nom'], 'sha256': ligne['pdf_sha256'] or _sha(raw_pdf), 'taille': len(raw_pdf), 'pages': p['pdf_pages'],
               'mode': 'libreoffice'}
        if p['etat_pdf'] == 'a_relire':
            reste.append('PDF produit : certaines valeurs n’ont pas été retrouvées à la relecture du PDF, à relire.')
    else:
        pdf = ctx.recus.get('fichier_lettre_pdf')
        controle = None
        if not pdf or pdf.get('docx_sha256') != sha_docx:
            from .pieces56117 import pdf_texte
            paragraphes = [x for x in _texte_docx(raw_docx) if x.strip()]
            raw_pdf = pdf_texte([(i == 0, 13.0 if i == 0 else 10.5, x) for i, x in enumerate(paragraphes)], 'Lettre de mission')
            controle = Q.verifier_pdf(raw_pdf, zones)
            if not controle['lisible']:
                return {'etat': 'partiel', 'message': 'PDF illisible à la relecture : rien n’est joint.', 'recus': {'production': p['id']}, 'livrables': livrables}
            nom = (PurePosixPath(p['docx_chemin']).stem + '.pdf')
            pdf = _ecrire_livrable(ctx, nom, raw_pdf, PDF, 'convention', 'Lettre de mission (PDF)', 'lettre_pdf')
            pdf.update(pages=controle['pages'], mode='integre', docx_sha256=sha_docx, manquants=controle['manquants'])
        if pdf.get('manquants'):
            reste.append('PDF : valeurs non retrouvées à la relecture (%s), à relire.' % ', '.join(pdf['manquants'])[:200])
        reste.append('PDF produit sans LibreOffice (mise en page simplifiée du texte du Word) : relisez-le avant l’envoi.')
    raw_pdf_relu, _ = _lire_fichier(ctx, pdf['chemin'])
    if _sha(raw_pdf_relu) != pdf['sha256'] or not raw_pdf_relu.startswith(b'%PDF-'):
        return {'etat': 'partiel', 'message': 'Le PDF a été modifié dans le dossier depuis son contrôle : rien n’est joint ni remplacé ; relisez-le.',
                'recus': {'production': p['id']}, 'livrables': livrables}
    doc, ver = _registre(ctx.desk, pdf['chemin'], pdf['sha256'])
    livrables['lettre_pdf'] = {'etat': 'pret', 'libelle': 'Lettre de mission (PDF rouvert et contrôlé)', 'etape': ctx.etape['id'], 'chemin': pdf['chemin'],
                               'nom': pdf['nom'], 'sha256': pdf['sha256'], 'taille': pdf['taille'], 'pages': pdf.get('pages', 0), 'document_id': doc,
                               'version_id': ver, 'mode': pdf.get('mode', '')}
    recus = {'production': p['id'], 'cle_production': cle, 'modele_version': p['modele_version']}
    if pdf.get('mode') == 'integre':
        recus['fichier_lettre_pdf'] = pdf
    return {'etat': 'fait', 'livrables': livrables, 'recus': recus, 'reste': reste,
            'message': 'Lettre de mission produite sur le modèle du cabinet (Word contrôlé et rouvert, PDF contrôlé).'}


def _lettre_trame_defaut(ctx, Q, et):
    """5.6.121 (lot PM, PM2) : lettre de mission sur la TRAME PAR DÉFAUT quand aucun modèle « Lettre de mission » du cabinet n'est validé :
    zones remplies avec les valeurs du questionnaire de mission (jamais une valeur d'exemple), Word contrôlé, écrit, relu et inscrit ; PDF du
    texte du Word par le générateur intégré, rouvert et contrôlé. Le résultat dit « trame par défaut »."""
    from . import trames_defaut56121 as TD
    from .pieces56117 import pdf_texte
    valeurs = Q.valeurs_zones(ctx.desk, et)
    droit = droit_applicable(ctx.desk, ctx.row['dossier'])   # 5.6.121 (lot QB, QB3)
    raw, _controle, nom_trame = TD.remplir_defaut('lettre_mission', valeurs, droit)
    client_nom = next((v['affichage'] for v in et['champs'] if v['cle'] == 'client_nom'), '') or 'client'
    titre = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', 'Lettre de mission %s (trame par défaut)' % client_nom).strip()[:150]
    w = _ecrire_livrable(ctx, titre + '.docx', raw, DOCX, 'convention', 'Lettre de mission (trame par défaut)', 'lettre_word_defaut')
    livrables = {'lettre_word': {'etat': 'pret', 'libelle': 'Lettre de mission (Word, trame par défaut)', 'etape': ctx.etape['id'], 'chemin': w['chemin'],
                                 'nom': w['nom'], 'sha256': w['sha256'], 'taille': w['taille'], 'document_id': w['document_id'], 'version_id': w['version_id'],
                                 'apercu': ' '.join(x for x in _texte_docx(raw) if x.strip())[:400], 'trame_defaut': True}}
    paragraphes = [x for x in _texte_docx(raw) if x.strip()]
    raw_pdf = pdf_texte([(i == 0, 13.0 if i == 0 else 10.5, x) for i, x in enumerate(paragraphes)], 'Lettre de mission')
    presentes = set(TD.zones(TD.trame('lettre_mission', droit)[1]))
    zones_pdf = {k: v for k, v in valeurs.items() if k in presentes and str(v or '').strip()}
    controle = Q.verifier_pdf(raw_pdf, zones_pdf)
    if not controle['lisible']:
        return {'etat': 'partiel', 'message': 'PDF illisible à la relecture : rien n’est joint.', 'livrables': livrables}
    pdf = _ecrire_livrable(ctx, titre + '.pdf', raw_pdf, PDF, 'convention', 'Lettre de mission (PDF, trame par défaut)', 'lettre_pdf')
    pdf.update(pages=controle['pages'], mode='integre', docx_sha256=w['sha256'], manquants=controle['manquants'])
    livrables['lettre_pdf'] = {'etat': 'pret', 'libelle': 'Lettre de mission (PDF rouvert et contrôlé, trame par défaut)', 'etape': ctx.etape['id'],
                               'chemin': pdf['chemin'], 'nom': pdf['nom'], 'sha256': pdf['sha256'], 'taille': pdf['taille'], 'pages': pdf.get('pages', 0),
                               'document_id': pdf['document_id'], 'version_id': pdf['version_id'], 'mode': 'integre'}
    reste = ['Trame par défaut d’AxiorHub utilisée : aucun modèle « Lettre de mission » du cabinet n’est encore validé (Produire › Modèles).',
             'PDF produit sans LibreOffice (mise en page simplifiée du texte du Word) : relisez-le avant l’envoi.']
    if pdf.get('manquants'):
        reste.append('PDF : valeurs non retrouvées à la relecture (%s), à relire.' % ', '.join(pdf['manquants'])[:200])
    return {'etat': 'fait', 'livrables': livrables, 'recus': {'trame': 'defaut', 'trame_nom': nom_trame, 'fichier_lettre_pdf': pdf}, 'reste': reste,
            'message': 'Lettre de mission préparée sur la trame par défaut d’AxiorHub (aucun modèle du cabinet validé) : Word et PDF contrôlés, à relire.'}


@action('devis.factures', libelle='Devis en brouillon (Honoraires et facturation)')
def a_devis(ctx):
    """Devis : la carte existante « devis ou facture en brouillon » (``factures56118``) est créée UNE fois (même clé) avec la demande, le
    montant retenu et le courriel ; elle porte la fiche, le brouillon dans l'outil, le PDF rouvert et le projet de courriel avec CE PDF. La
    mission relit son résultat : fait seulement quand le PDF et le brouillon de courriel sont prouvés."""
    from . import factures56118 as F
    fid = ctx.recus.get('facture')
    if not fid:
        from .honoraires5653 import fmt
        ht = int(round(float(ctx.valeur('honoraires_ht')) * 100))
        texte = 'Prépare un devis de %s à %s HT pour %s, à adresser à %s' % (str(ctx.valeur('objet_mission'))[:200], fmt(ht).replace(' ', ' '),
                                                                          ctx.valeur('client_nom'), ctx.valeur('client_courriel'))
        data = {'instruction': texte, 'request_key': ('mm120-' + ctx.ident + '-devis')[:80], 'matter': ctx.row['dossier']}
        if ctx.row['entrees'].get('mail_key'):
            data['context'] = {'mail_key': ctx.row['entrees']['mail_key']}
        c = F.depuis_assistant(ctx.desk, data, ctx.owner, ctx.role)
        fid = (c.get('facture') or {}).get('id') or str(c.get('id') or '').replace('f118-', '')
    v = F.vue(ctx.desk, ctx.acteur(), fid)
    r = v.get('resultat') or {}
    pdf, courriel = r.get('pdf') or {}, r.get('courriel') or {}
    if v.get('etat') in ('a_valider', 'valide') and pdf.get('sha256') and courriel.get('message_id'):
        return {'etat': 'fait', 'recus': {'facture': fid},
                'livrables': {'devis_pdf': {'etat': 'pret', 'libelle': 'Devis (PDF rouvert)', 'etape': ctx.etape['id'], 'sha256': pdf['sha256'],
                                            'nom': pdf.get('nom', ''), 'taille': pdf.get('taille', 0)},
                              'courriel': {'etat': 'pret', 'libelle': 'Projet de courriel avec le devis', 'etape': ctx.etape['id'],
                                           'preuve': {'mode': courriel.get('mode', ''), 'message_id': courriel['message_id'], 'uid': courriel.get('uid', ''),
                                                      'destinataire': courriel.get('destinataire', ''), 'piece_sha256': courriel.get('piece_sha256', '')}}},
                'message': 'Devis préparé dans la carte « devis en brouillon » ; PDF et projet de courriel prouvés.'}
    return {'etat': 'geste', 'recus': {'facture': fid}, 'message': 'Complétez et validez la fiche du devis (carte « devis en brouillon ») : la mission '
                                                                    'reprendra son résultat.'}


@action('courriel.brouillon_pdf', distante=True, libelle='Brouillon au client avec le PDF exact en pièce jointe')
def a_brouillon_pdf(ctx):
    """Projet de courriel au client avec LE PDF contrôlé (octets relus dans le stockage, empreinte identique à celle de l'étape précédente),
    déposé dans « Brouillons » et relu ; jamais envoyé ; aucun doublon au rejeu."""
    lid = ctx.parametres.get('piece', 'lettre_pdf')
    l = ctx.livrables.get(lid) or {}
    if l.get('etat') != 'pret' or not l.get('chemin'):
        return {'etat': 'en_attente', 'message': 'Le PDF n’est pas encore prêt.'}
    raw, _ = _lire_fichier(ctx, l['chemin'])
    if _sha(raw) != l['sha256']:
        raise Stop('pdf_modifie_depuis_verification')
    dest = str(ctx.valeur('client_courriel') or '')
    objet = (ctx.parametres.get('objet') or 'Lettre de mission — %s') % str(ctx.valeur('objet_mission') or '')[:120]
    from .honoraires5653 import fmt
    ht = int(round(float(ctx.valeur('honoraires_ht') or 0) * 100))
    corps = ('Bonjour,\n\nNous vous remercions de votre demande. Vous trouverez ci-joint, au format PDF, notre lettre de mission pour : %s.\n\n'
             'Les honoraires sont proposés au forfait de %s HT ; le périmètre et les exclusions sont précisés dans la lettre.\n\n'
             'Si elle vous convient, il vous suffit de nous la retourner signée. Nous restons à votre disposition pour toute question.'
             % (str(ctx.valeur('objet_mission') or '')[:300], fmt(ht)))
    out = deposer_brouillon(ctx, dest, objet, corps, [(l['nom'], raw, PDF)], ctx.recus.get('message_id_source') or
                            ((ctx.row['etapes'].get('demande') or {}).get('recus') or {}).get('message_id', ''))
    return _resultat_depot(ctx, out, ctx.parametres.get('livrable', 'courriel'), 'Projet de courriel au client avec la lettre de mission en PDF')


# ======================================================================================== parcours Conseil
def _documents_par(ctx, mots):
    """Documents choisis dont le nom contient l'un des mots (ordre de choix)."""
    out = []
    for p in ctx.row['entrees'].get('documents') or []:
        n = fold(PurePosixPath(p).name)
        if not mots or any(m in n for m in mots):
            out.append(p)
    return out


@action('document.lire', libelle='Lire le document d’entrée')
def a_document(ctx):
    """Document d'entrée lu en entier dans le stockage (empreinte et version gardées) ; propositions sourcées tirées du texte (type, droit
    applicable). Le document reste une source : rien de ce qu'il contient n'est exécuté."""
    docs = ctx.row['entrees'].get('documents') or []
    if not docs:
        return {'etat': 'bloque', 'message': 'Choisissez le document d’entrée (contrat du client) dans la liste des documents du dossier, puis relancez.'}
    chemin = docs[0]
    raw, info = _lire_fichier(ctx, chemin)
    paragraphes = [x for x in texte_fichier(raw, chemin) if x.strip()]
    sha = _sha(raw)
    plat = fold(' '.join(paragraphes))
    props = {}
    titre = 'Document « %s »' % PurePosixPath(chemin).name
    for valeur, motifs in (('Conditions générales de vente', ('conditions generales de vente', ' cgv ')), ('Contrat de prestation de services', ('prestation de services',)),
                           ('Contrat commercial divers', ('contrat',))):
        if any(x in ' ' + plat + ' ' for x in motifs):
            props['type_document'] = [_candidat(valeur, 'fichier:' + chemin, sha[:16], titre, 'texte du document')]
            break
    if 'droit francais' in plat:
        props['droit_applicable'] = [_candidat('Droit français', 'fichier:' + chemin, sha[:16], titre, 'clause de droit applicable')]
    return {'etat': 'fait', 'propositions': props, 'recus': {'document': chemin, 'sha256': sha, 'paragraphes': len(paragraphes), 'etag': str(info.get('etag') or '')},
            'message': 'Document lu en entier : %d paragraphes.' % len(paragraphes)}


TRAME_CONTRAT_NOM = 'Projet de contrat — trame d’exemple (pas un acte conforme)'


def trame_contrat():
    """Trame d'exemple d'un projet de contrat (zones « axh:… », styles, numérotation, en-tête et pied) : à remplacer par celle du cabinet."""
    from . import trames56117 as T
    corps = [T._p('Projet', 'Titre'), T._zone('titre', 'Intitulé du contrat', 'Titre'), T._p('Dossier :'), T._zone('dossier_reference', 'Référence du dossier'),
             T._p('Parties', 'Article'), T._zone('parties', 'Parties au contrat', 'Partie'),
             T._p('Stipulations', 'Article'), T._zone('clauses', 'Clauses du contrat'),
             T._p('Points à arbitrer', 'Article'), T._zone('points_a_arbitrer', 'Points à arbitrer avec le client'),
             T._p('Droit applicable', 'Article'), T._zone('droit_applicable', 'Droit applicable')]
    return TRAME_CONTRAT_NOM, T.paquet(T._document(corps))


def importer_trame_contrat(desk, acteur, role, cle):
    """Trame d'exemple du projet de contrat importée comme modèle « à valider » (type « Contrat ») : jamais validée d'office."""
    from . import modele_docx56109 as M
    nom, raw = trame_contrat()
    return M.importer(desk, acteur, role, raw, nom, 'contrat', 'FR', '', 'exemple', str(cle or ''), exemple=True)


def _modele_valide(desk, type_acte, droit='FR'):
    """Modèle Word validé du cabinet pour ce type d'acte ET ce droit (5.6.121, lot QB, QB3 : ``trames_defaut56121.modele_cabinet``)."""
    from . import trames_defaut56121 as TD
    return TD.modele_cabinet(desk, type_acte, droit)


@action('projet.trame', distante=True, libelle='Projet sur la trame du cabinet (styles conservés)')
def a_projet(ctx):
    """Projet sur le MODÈLE WORD VALIDÉ du cabinet (``modele_docx56109.produire`` : zones remplies dans une copie, contrôle avant écriture,
    création exclusive, relecture et second contrôle) ; base : le texte du contrat du client, ses clauses une par paragraphe, puis les points
    à arbitrer. Le texte produit est gardé pour comparer ensuite la version que l'avocat validera (``corrections56119.garder_version``)."""
    from . import modele_docx56109 as M
    from .membres5650 import viewer_hidden
    type_acte = ctx.parametres.get('type_acte', 'contrat')
    droit = droit_applicable(ctx.desk, ctx.row['dossier'])   # 5.6.121 (lot QB, QB3) : trame du droit du dossier
    mod = _modele_valide(ctx.desk, type_acte, droit)
    from . import trames_defaut56121 as TD   # 5.6.121 (lot PM, PM2) : sans trame validée du cabinet, la trame par défaut sert (et le résultat le dit)
    if not mod and type_acte not in TD.TRAMES:
        return {'etat': 'bloque', 'message': 'Aucun modèle Word « %s » validé : importez la trame du cabinet (ou la trame d’exemple), puis validez-la '
                                              '(Produire › Modèles). La mission reprendra ensuite.' % M.TYPES_ACTE.get(type_acte, type_acte)}
    lecture = (ctx.row['etapes'].get(ctx.parametres.get('etape_document', 'lecture')) or {}).get('recus') or {}
    raw, _ = _lire_fichier(ctx, lecture['document'])
    if _sha(raw) != lecture.get('sha256'):
        return {'etat': 'bloque', 'message': 'Le document d’entrée a changé depuis sa lecture : relancez la lecture.'}
    clauses = [x.strip() for x in texte_fichier(raw, lecture['document']) if x.strip()]
    d = ctx.dossier()
    valeurs = {'titre': '%s — %s' % (ctx.valeur('type_document'), ctx.valeur('client_nom') or matter_display(d)),
               'dossier_reference': str(d.get('id')), 'parties': '%s (%s)' % (ctx.valeur('client_nom') or matter_display(d), ctx.valeur('position_client')),
               'clauses': '\n'.join(clauses)[:60000], 'points_a_arbitrer': str(ctx.valeur('points_prioritaires') or 'Aucun point signalé.'),
               'droit_applicable': str(ctx.valeur('droit_applicable') or '')}
    if not mod:
        return _projet_trame_defaut(ctx, type_acte, valeurs, droit)
    public = M._public(M.modele(ctx.desk, mod['id']))
    zones = public['champs']
    valeurs = {k: v for k, v in valeurs.items() if k in zones}
    # 5.6.122 (lot MT) : un modèle du cabinet importé porte SES questions (dénomination, capital…) : celles que la mission ne connaît pas
    # sont préremplies à partir de ses réponses et de son instruction (valeurs écrites, jamais inventées), sinon laissées vides et dites
    a_completer = [z for z in zones if z not in valeurs]
    if a_completer:
        try:
            from .actes56122 import par_regles
            source = '\n'.join(str(x) for x in (ctx.row.get('instruction') or '', ctx.valeur('client_nom') or '', ctx.valeur('points_prioritaires') or '') if x)
            libelles = public.get('libelles') or {}
            trouve = par_regles(source, [{'nom': z, 'libelle': libelles.get(z) or z.replace('_', ' '), 'type': 'texte'} for z in a_completer])
        except Exception:   # noqa: BLE001 — préremplissage d'appoint
            trouve = {}
        for z in a_completer:
            valeurs[z] = trouve.get(z, '')
        a_completer = [z for z in a_completer if not valeurs[z]]
    cle = ('mm120-%s-p%s' % (ctx.ident[:16], _sha(_canon(valeurs))[:10]))[:80]
    res = M.produire(ctx.desk, ctx.owner, ctx.role, viewer_hidden() or frozenset(), mod['id'], ctx.row['dossier'], valeurs,
                     ('%s %s' % (ctx.valeur('type_document'), ctx.valeur('client_nom') or ''))[:160], cle, ctx.client())
    if not res.get('pret'):
        return {'etat': 'partiel', 'message': res.get('etat_label') or 'Projet écrit mais non confirmé.', 'recus': {'production': res.get('production_id', '')}}
    prod = ctx.desk.db.execute('SELECT chemin, sha256 FROM modeles_productions56109 WHERE id=?', (res['production_id'],)).fetchone()
    relu, _ = _lire_fichier(ctx, prod['chemin'])
    if _sha(relu) != prod['sha256']:
        raise Stop('fichier_ecrit_different')
    controle = M.controler(M.octets_modele(ctx.desk, M.modele(ctx.desk, mod['id'])), relu, valeurs)   # styles conservés : contrôle sur le fichier ROUVERT
    if not controle['ok']:
        return {'etat': 'partiel', 'message': 'Le projet relu n’est pas conforme au modèle du cabinet : pas prêt.', 'recus': {'production': res['production_id']}}
    texte = '\n'.join(_texte_docx(relu))
    try:
        from . import corrections56119
        corrections56119.garder_version(ctx.desk, res.get('document_id', ''), res.get('version_id', ''), texte)
    except (sqlite3.Error, Stop):
        pass
    return {'etat': 'fait', 'recus': {'production': res['production_id'], 'modele': mod['id'], 'modele_version': mod['version'], 'texte_sha256': _sha(texte)},
            'livrables': {ctx.parametres.get('livrable', 'projet_word'): {
                'etat': 'pret', 'libelle': 'Projet sur le modèle du cabinet (Word)', 'etape': ctx.etape['id'], 'chemin': prod['chemin'],
                'nom': PurePosixPath(prod['chemin']).name, 'sha256': prod['sha256'], 'taille': len(relu), 'document_id': res.get('document_id', ''),
                'version_id': res.get('version_id', ''), 'apercu': texte[:400], 'controle_styles': True}},
            'message': 'Projet produit sur le modèle du cabinet : styles, numérotation, en-têtes et pieds conservés (contrôle après réouverture).' + (
                ' À compléter dans le document : %s.' % ', '.join((public.get('libelles') or {}).get(z) or z for z in a_completer[:12]) if a_completer else '')}


def _projet_trame_defaut(ctx, type_acte, valeurs, droit='FR'):
    """5.6.121 (lot PM, PM2) : projet sur la TRAME PAR DÉFAUT d'AxiorHub quand le cabinet n'a pas encore validé la sienne (premier usage : la
    mission ne bloque plus). Copie remplie et contrôlée (``modele_docx56109.remplir`` / ``controler``), écrite, relue et inscrite au registre ;
    le livrable et le message disent « trame par défaut ». La trame du cabinet, dès qu'elle est validée, prime (``_modele_valide``)."""
    from . import trames_defaut56121 as TD
    raw, _controle, nom_trame = TD.remplir_defaut(type_acte, valeurs, droit)
    titre = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', '%s (trame par défaut)' % (ctx.valeur('type_document') or nom_trame)).strip()[:150]
    f = _ecrire_livrable(ctx, titre + '.docx', raw, DOCX, 'contrat' if type_acte == 'contrat' else 'autre_document', '%s (trame par défaut)' % nom_trame, 'projet_trame_defaut')
    texte = '\n'.join(_texte_docx(raw))
    try:
        from . import corrections56119
        corrections56119.garder_version(ctx.desk, f.get('document_id', ''), f.get('version_id', ''), texte)
    except (sqlite3.Error, Stop):
        pass
    return {'etat': 'fait', 'recus': {'trame': 'defaut', 'trame_nom': nom_trame, 'texte_sha256': _sha(texte)},
            'livrables': {ctx.parametres.get('livrable', 'projet_word'): {
                'etat': 'pret', 'libelle': 'Projet sur la trame par défaut (Word)', 'etape': ctx.etape['id'], 'chemin': f['chemin'], 'nom': f['nom'],
                'sha256': f['sha256'], 'taille': f['taille'], 'document_id': f['document_id'], 'version_id': f['version_id'], 'apercu': texte[:400],
                'controle_styles': True, 'trame_defaut': True}},
            'reste': ['Trame par défaut d’AxiorHub utilisée : aucune trame du cabinet n’est encore validée pour ce document (Produire › Modèles).'],
            'message': 'Projet préparé sur la trame par défaut d’AxiorHub (aucune trame du cabinet validée) : à relire ; la vôtre primera dès qu’elle sera validée.'}


def comparer(avant, apres):
    """Comparaison paragraphe par paragraphe (code) : ajouts, retraits, modifications avec les remplacements courts de ``corrections56119``."""
    from .corrections56119 import differences, normaliser
    a = [x for x in avant if str(x).strip()]
    b = [x for x in apres if str(x).strip()]
    sm = difflib.SequenceMatcher(a=[normaliser(x) for x in a], b=[normaliser(x) for x in b], autojunk=False)
    out = []
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op == 'equal':
            continue
        if op == 'insert':
            out += [{'genre': 'ajout', 'apres': b[j], 'position': j + 1} for j in range(j1, j2)]
        elif op == 'delete':
            out += [{'genre': 'retrait', 'avant': a[i], 'position': i + 1} for i in range(i1, i2)]
        else:
            for k in range(max(i2 - i1, j2 - j1)):
                x = a[i1 + k] if i1 + k < i2 else ''
                y = b[j1 + k] if j1 + k < j2 else ''
                out.append({'genre': 'modification' if x and y else ('ajout' if y else 'retrait'), 'avant': x, 'apres': y, 'position': j1 + k + 1,
                            'remplacements': differences(x, y) if x and y else []})
    return out


def _md_comparaison(titre, source, cible, ecarts):
    lignes = ['# %s' % titre, '', 'Comparaison faite par le code (aucun modèle de langage) entre :', '- %s' % source, '- %s' % cible, '']
    if not ecarts:
        lignes.append('Aucune modification.')
    for x in ecarts[:400]:
        if x['genre'] == 'ajout':
            lignes += ['## Ajout (paragraphe %d)' % x['position'], '', '> ' + x['apres'], '']
        elif x['genre'] == 'retrait':
            lignes += ['## Retrait (paragraphe %d)' % x['position'], '', '> ~~%s~~' % x['avant'], '']
        else:
            lignes += ['## Modification (paragraphe %d)' % x['position'], '', 'Avant : ' + x['avant'], '', 'Après : ' + x['apres'], '']
            lignes += ['- « %s » → « %s »' % (r[0], r[1]) for r in x.get('remplacements') or []] + ['']
    return '\n'.join(lignes)


@action('comparaison.versions', distante=True, libelle='Comparer les modifications')
def a_comparaison(ctx):
    """Tableau des modifications (Markdown, lecteur commun) entre le document d'entrée et la version ACTUELLE du projet dans le dossier : si
    l'avocat a corrigé le projet, ses corrections y figurent. Le fichier du projet n'est jamais modifié ici."""
    p = ctx.parametres
    lecture = (ctx.row['etapes'].get(p.get('etape_document', 'lecture')) or {}).get('recus') or {}
    projet = ctx.livrables.get(p.get('projet', 'projet_word')) or {}
    if not projet.get('chemin'):
        return {'etat': 'en_attente', 'message': 'Le projet n’est pas encore prêt.'}
    raw_a, _ = _lire_fichier(ctx, lecture['document'])
    raw_b, _ = _lire_fichier(ctx, projet['chemin'])
    a = texte_fichier(raw_a, lecture['document'])
    b = _texte_docx(raw_b)
    ecarts = comparer(a, b)
    md = _md_comparaison('Comparaison des modifications', 'Document d’entrée : ' + PurePosixPath(lecture['document']).name,
                         'Projet actuel : ' + PurePosixPath(projet['chemin']).name, ecarts).encode('utf-8')
    f = _ecrire_livrable(ctx, 'Comparaison des modifications - %s.md' % ctx.ident[:8], md, 'text/markdown', 'note', 'Comparaison des modifications',
                         'comparaison:' + _sha(md)[:12])
    modifie = _sha(raw_b) != projet.get('sha256')
    livrables = {p.get('livrable', 'comparaison'): {'etat': 'pret', 'libelle': 'Comparaison des modifications', 'etape': ctx.etape['id'], **f,
                                                    'apercu': '%d modification(s) relevée(s).' % len(ecarts)}}
    if modifie:   # le projet a été corrigé par l'avocat : sa version devient la version de référence (rien n'est réécrit)
        doc, ver = _registre(ctx.desk, projet['chemin'], _sha(raw_b))
        livrables[p.get('projet', 'projet_word')] = {**projet, 'sha256': _sha(raw_b), 'taille': len(raw_b), 'version_id': ver or projet.get('version_id', ''),
                                                     'version_avocat': True, 'apercu': ' '.join(x for x in b if x.strip())[:400]}
    return {'etat': 'fait', 'recus': {'ecarts': len(ecarts), 'projet_sha256': _sha(raw_b), 'projet_modifie_par_avocat': 'oui' if modifie else 'non'},
            'livrables': livrables,
            'message': '%d modification(s) relevée(s) entre le document d’entrée et le projet actuel.' % len(ecarts)}


@action('remise.version', distante=True, libelle='Conserver la version remise et sa preuve')
def a_remise(ctx):
    """Geste de l'avocat (« Déclarer la version remise ») : la version ACTUELLE du livrable est copiée telle quelle sous un nom libre (« version
    remise du … »), relue, inscrite au registre ; la preuve déclarée (accusé, référence) est gardée. Sans geste : l'étape attend."""
    p = ctx.parametres
    lid = p.get('livrable_source', 'projet_word')
    geste = ctx.geste or {}
    deja = ctx.livrables.get(p.get('livrable', 'version_remise'))
    if deja and deja.get('etat') == 'pret' and not geste:
        return {'etat': 'fait', 'recus': ctx.recus}
    if not geste.get('remise'):
        return {'etat': 'geste', 'message': 'Déclarez la version remise (au client ou à la juridiction) et sa preuve.', 'recus': {'livrable_attendu': lid}}
    source = ctx.livrables.get(lid) or {}
    if not source.get('chemin'):
        raise Stop('livrable_absent')
    raw, _ = _lire_fichier(ctx, source['chemin'])
    jour = _jour_cabinet(ctx.desk)
    tige = PurePosixPath(source['chemin']).stem
    ext = PurePosixPath(source['chemin']).suffix or '.docx'
    f = _ecrire_livrable(ctx, '%s (version remise du %s)%s' % (tige[:80], jour.strftime('%d-%m-%Y'), ext), raw, DOCX if ext == '.docx' else PDF,
                         p.get('nature', 'contrat'), 'Version remise — %s' % (source.get('libelle') or tige)[:120], 'remise:' + _sha(raw)[:12])
    preuve = str(geste.get('preuve') or '')[:500]
    remis = {'le': _maintenant(), 'jour': jour.isoformat(), 'par': ctx.owner, 'destinataire': str(geste.get('destinataire') or '')[:200], 'preuve': preuve,
             'source_sha256': _sha(raw), 'source': source['chemin']}
    registre, motif = _inscrire_remise(ctx, f, geste, preuve)     # 5.6.120 (PV5) : même version au registre des remises du dossier
    if registre:
        remis['registre'] = registre
    reste = [] if preuve else ['Preuve de remise non indiquée (accusé, référence d’envoi) : ajoutez-la si vous l’avez.']
    if motif:
        reste.append(motif)
    return {'etat': 'fait', 'recus': {'remise': remis['jour'], 'preuve': preuve[:200], 'sha256': f['sha256'], 'remise5697': (registre or {}).get('id', '')},
            'livrables': {p.get('livrable', 'version_remise'): {'etat': 'pret', 'libelle': 'Version remise (conservée telle quelle)', 'etape': ctx.etape['id'],
                                                                **f, 'remis': remis, 'apercu': 'Remise le %s%s.' % (_date_fr(jour), (' — preuve : ' + preuve) if preuve else '')}},
            'message': 'Version remise conservée telle quelle%s%s.' % (' avec sa preuve' if preuve else ' (preuve à joindre)',
                                                                      ' ; inscrite au registre des remises du dossier' if registre else ''),
            'reste': reste}


def _inscrire_remise(ctx, fichier, geste, preuve):
    """5.6.120 (PV5, rupture R2) : la version remise d'une mission guidée est aussi inscrite au registre des remises du dossier
    (``remises5697`` : copie de remise relue, destinataire vérifié, transmission déclarée avec sa preuve), celui que lisent la fiche du dossier,
    la clôture et l'export. Destinataire : celui que l'avocat a indiqué, sinon le correspondant client du dossier ; aucun envoi, aucun partage.
    Un refus n'annule pas la version conservée : il est dit (« Reste à vérifier »)."""
    from . import remises5697 as RM
    dest = str(geste.get('destinataire') or '').strip()
    if not dest:
        try:
            dest = next((str(c.get('email')) for c in ctx.dossier().get('correspondents') or [] if c.get('role') == 'client' and c.get('email')), '')
        except Stop:
            dest = ''
    if not dest:
        return None, 'Destinataire de la remise non indiqué : la version n’est pas inscrite au registre des remises du dossier.'
    genre = 'courriel' if '@' in dest else 'personne'
    data = {'cle': ('mm120-%s-remise-%s' % (ctx.ident, fichier['sha256'][:12]))[:80], 'canal': 'courriel' if genre == 'courriel' else 'main_propre',
            'destinataire': {'type': genre, 'id': dest}, 'identite_verifiee': bool(geste.get('identite_verifiee')),
            'fichiers': [{'path': fichier['chemin'], 'nature': 'document'}]}
    try:
        r = RM.remettre(ctx.desk, ctx.acteur(), ctx.row['dossier'], data, client=ctx.client())
        if len(preuve.strip()) >= 3 and r.get('etat') == 'copie_prete':
            r = RM.declarer_transmission(ctx.desk, ctx.acteur(), r['id'], {'version': r['revision'], 'preuve': preuve})
    except Stop as ex:
        return None, 'Version non inscrite au registre des remises du dossier : %s' % message(str(ex).split(':')[0])
    return {'id': r['id'], 'etat': r['etat'], 'etat_libelle': r.get('etat_libelle', ''), 'destinataire': r.get('destinataire', ''),
            'copie': r.get('copie_dossier', '')}, ''


@action('facturation.diligence', libelle='Diligence pour la facturation')
def a_diligence(ctx):
    """Diligence inscrite à la préfacturation existante (``gestion56109.signaler_trace`` : une diligence par source, durée inconnue laissée
    à compléter — jamais zéro, jamais déduite) ; rien n'est facturé ici."""
    from . import gestion56109 as G
    deja = ctx.recus.get('diligence')
    if deja:
        return {'etat': 'fait', 'recus': ctx.recus}
    libelle = (ctx.parametres.get('libelle') or 'Mission guidée : %s') % ctx.modele['libelle']
    try:
        out = G.signaler_trace(ctx.desk, ctx.acteur(), {'nature': 'travail', 'source': 'mm120:' + ctx.ident, 'jour': _jour_cabinet(ctx.desk).isoformat(),
                                                        'libelle': libelle[:200], 'dossier': ctx.row['dossier']})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'etat': 'bloque', 'message': 'Diligence non inscrite : %s' % message(code)}
    forfait = ctx.valeur(ctx.parametres.get('champ_forfait', 'forfait_ht'))
    recus = {'diligence': out['diligence'], 'forfait_retenu': str(forfait or '')}
    message_jalon, reste = '', []
    if forfait not in (None, ''):
        # 5.6.120 (PV5, rupture R3) : un forfait retenu devient un jalon forfaitaire PRÉVU du dossier (``honoraires5697``) : il ne devient
        # facturable que sur la décision de l'avocat ; la durée de la diligence reste une information (aucune double facturation).
        from . import honoraires5697 as HON
        try:
            jalon = HON.ajouter_jalon(ctx.desk, ctx.acteur(), ctx.row['dossier'], {'cle': ('mm120-%s-jalon' % ctx.ident)[:80], 'montant_ht': str(forfait),
                                                                                    'libelle': ('Forfait — %s' % ctx.modele['libelle'])[:200]})
            recus['jalon'] = jalon['id']
            message_jalon = ' ; forfait inscrit en jalon prévu (facturable sur votre décision)'
        except Stop as ex:
            reste.append('Forfait non inscrit en jalon : %s' % message(str(ex).split(':')[0]))
    return {'etat': 'fait', 'recus': recus, 'reste': reste,
            'message': 'Diligence inscrite à la préfacturation (durée à compléter)%s ; rien n’est facturé.' % message_jalon}


# ======================================================================================== parcours Contentieux
_ADVERSE = ('adverse', 'adverses', 'intime', 'defendeur', 'partie adverse', 'contraire')
_NOTRE = ('projet', 'nos conclusions', 'notre', 'axiorhub')


def _classer(ctx):
    """Documents choisis → (adverses dans l'ordre, projet) par le nom et l'emplacement : jamais deviné quand c'est ambigu (question)."""
    adverses, notres = [], []
    for p in ctx.row['entrees'].get('documents') or []:
        n = fold(PurePosixPath(p).name) + ' ' + fold(p)
        if any(m in n for m in _NOTRE) or '90_axiorhub_brouillons' in fold(p):
            notres.append(p)
        elif any(m in n for m in _ADVERSE):
            adverses.append(p)
    return adverses, notres


@action('contentieux.classer', libelle='Classer l’acte reçu et les versions connues')
def a_classer(ctx):
    """Écritures adverses (nouvelle et précédente) et projet de conclusions identifiés par le CODE (nom, emplacement) ; une seule candidate par
    rôle : retenue avec sa source ; plusieurs : question « laquelle retenir ? »."""
    adverses, notres = _classer(ctx)
    props = {}
    cles = [_ordre_document(p) for p in adverses]
    sur = len(adverses) <= 1 or len(set(cles)) == len(cles)          # l'ordre se lit dans les noms (date ou numéro) : sinon, l'avocat confirme
    adverses = [p for _k, p in sorted(zip(cles, adverses), key=lambda x: x[0])] if sur else adverses
    if adverses:
        props['doc_adverse_nouveau'] = [_candidat(adverses[-1], 'choix:' + ctx.ident, '1', 'Documents choisis pour la mission', 'écriture adverse la plus récente',
                                                  fait_valide=sur)]
        if len(adverses) > 1:
            props['doc_adverse_precedent'] = [_candidat(adverses[-2], 'choix:' + ctx.ident, '1', 'Documents choisis pour la mission', 'version précédente',
                                                        fait_valide=sur)]
    if len(notres) == 1:
        props['doc_projet'] = [_candidat(notres[0], 'choix:' + ctx.ident, '1', 'Documents choisis pour la mission', 'notre projet de conclusions', fait_valide=True)]
    elif notres:
        props['doc_projet'] = [_candidat(x, 'choix:%s:%d' % (ctx.ident, i), '1', 'Documents choisis pour la mission', 'projet possible') for i, x in enumerate(notres)]
    return {'etat': 'fait', 'propositions': props, 'recus': {'adverses': len(adverses), 'projets': len(notres)},
            'message': 'Écritures classées : %d adverse(s), %d projet(s) de conclusions.' % (len(adverses), len(notres))}


_MOIS_NOMS = ('janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre')


def _ordre_document(chemin):
    """Clé d'ordre lue dans le nom : date (« du 12 mars 2026 », 12-03-2026, 2026-03-12), sinon numéro (« n2 », « n° 3 ») ; '' sinon."""
    n = fold(PurePosixPath(chemin).stem)
    m = re.search(r'(\d{4})-(\d{2})-(\d{2})', n)
    if m:
        return 'd%s%s%s' % m.groups()
    m = re.search(r'(\d{1,2})[-./](\d{1,2})[-./](\d{4})', n)
    if m:
        return 'd%s%02d%02d' % (m.group(3), int(m.group(2)), int(m.group(1)))
    m = re.search(r'(\d{1,2})(?:er)? (%s) (\d{4})' % '|'.join(_MOIS_NOMS), n)
    if m:
        return 'd%s%02d%02d' % (m.group(3), _MOIS_NOMS.index(m.group(2)) + 1, int(m.group(1)))
    m = re.search(r'(?:^|[^a-z0-9])n\s*[°o]?\s*(\d{1,3})(?!\d)|(\d{1,3})\s*$', n)
    if m:
        return 'n%04d' % int(m.group(1) or m.group(2))
    return ''


_PIECE = re.compile(r'\bpi[eè]ces?\s*(?:adverses?\s*)?n[°o]?\s*(\d{1,3})', re.I)


def nouveautes(ancien, nouveau, chemin):
    """Paragraphes nouveaux ou modifiés de la nouvelle écriture par rapport à la version connue, chacun avec son passage source (n° de
    paragraphe, extrait), sa nature (demande du dispositif, moyen, pièce) et les pièces qu'il cite. Code seulement."""
    from .corrections56119 import normaliser
    a = [x.strip() for x in ancien if x.strip()]
    b = [x.strip() for x in nouveau if x.strip()]
    connus = {normaliser(x) for x in a}
    dispositif = next((i for i, x in enumerate(b) if re.match(r'^\s*par ces motifs', fold(x))), len(b))
    out = []
    for i, x in enumerate(b):
        if normaliser(x) in connus or len(normaliser(x)) < 12:
            continue
        proche = max((difflib.SequenceMatcher(a=normaliser(x), b=normaliser(y), autojunk=False).ratio() for y in a), default=0.0)
        nature = 'demande' if i > dispositif else ('piece' if _PIECE.search(x) and len(x) < 200 else 'moyen')
        out.append({'n': i + 1, 'texte': x[:1200], 'nature': nature, 'genre': 'modifie' if proche >= 0.6 else 'nouveau', 'source': chemin,
                    'pieces': sorted(set(_PIECE.findall(x)), key=int)})
    return out


NATURES_NOUVEAUTE = {'demande': 'Demande (dispositif)', 'moyen': 'Moyen ou argument', 'piece': 'Pièce'}


@action('contentieux.nouveautes', distante=True, libelle='Relever les nouveautés sourcées')
def a_nouveautes(ctx):
    """Nouveautés de la nouvelle écriture par rapport à la version connue (code), chacune avec son passage : note en Markdown (lecteur commun)."""
    nouv = ctx.valeur('doc_adverse_nouveau')
    prec = ctx.valeur('doc_adverse_precedent')
    raw_n, _ = _lire_fichier(ctx, nouv)
    texte_n = texte_fichier(raw_n, nouv)
    texte_p = []
    sha_p = ''
    if prec:
        raw_p, _ = _lire_fichier(ctx, prec)
        texte_p = texte_fichier(raw_p, prec)
        sha_p = _sha(raw_p)
    liste = nouveautes(texte_p, texte_n, nouv)
    lignes = ['# Nouveautés des conclusions adverses', '', 'Écriture reçue : %s' % PurePosixPath(nouv).name,
              'Version connue : %s' % (PurePosixPath(prec).name if prec else 'aucune (toute l’écriture est nouvelle)'), '',
              'Relevé fait par le code : chaque nouveauté renvoie à son paragraphe dans l’écriture reçue.', '']
    for x in liste:
        lignes += ['## %s — paragraphe %d (%s)' % (NATURES_NOUVEAUTE[x['nature']], x['n'], 'modifié' if x['genre'] == 'modifie' else 'nouveau'), '',
                   '> ' + x['texte'], ''] + (['Pièces citées : ' + ', '.join('n° ' + p for p in x['pieces']), ''] if x['pieces'] else [])
    md = '\n'.join(lignes).encode('utf-8')
    f = _ecrire_livrable(ctx, 'Nouveautés des conclusions adverses - %s.md' % ctx.ident[:8], md, 'text/markdown', 'note', 'Nouveautés des conclusions adverses',
                         'nouveautes:' + _sha(md)[:12])
    return {'etat': 'fait', 'recus': {'nouveau_sha256': _sha(raw_n), 'precedent_sha256': sha_p, 'nombre': len(liste), '_liste': liste[:80]},
            'livrables': {'nouveautes': {'etat': 'pret', 'libelle': 'Nouveautés sourcées', 'etape': ctx.etape['id'], **f,
                                         'apercu': '%d nouveauté(s) : %s' % (len(liste), ' ; '.join(x['texte'][:80] for x in liste[:3])),
                                         'tableau': [{'n': x['n'], 'nature': NATURES_NOUVEAUTE[x['nature']], 'texte': x['texte'][:300], 'pieces': x['pieces']}
                                                     for x in liste[:40]]}},
            'message': '%d nouveauté(s) relevée(s), chacune avec son paragraphe source.' % len(liste)}


@action('contentieux.dates', libelle='Dates à vérifier (moteur de règles)')
def a_dates(ctx):
    """Dates explicites et délais dérivés par le moteur de règles existant (``procedure568.source_events``, sans rien inscrire ni proposer
    ailleurs : ``persist=False``) ; chacune avec son passage et sa règle, à vérifier par l'avocat (Contentieux › Délais). Jamais par un modèle."""
    from . import procedure568
    nouv = ctx.valeur('doc_adverse_nouveau')
    raw, _ = _lire_fichier(ctx, nouv)
    texte = '\n'.join(texte_fichier(raw, nouv))
    try:
        evenements, avertissements = procedure568.source_events(ctx.desk, [{'text': texte, 'label': 'écriture reçue'}], ctx.dossier(), nouv, _sha(raw), persist=False)
    except Stop as ex:
        return {'etat': 'bloque', 'message': 'Dates non relevées : %s' % message(str(ex))}
    dates = [{'date': x['date'], 'titre': x['title'][:200], 'passage': str(x.get('quote') or '')[:300], 'calculee': bool(x.get('derived')),
              'regle': (x.get('calculation') or {}).get('label', '')} for x in evenements]
    tableau = [{'n': i + 1, 'nature': 'Échéance calculée' if d['calculee'] else 'Date du document', 'texte': '%s — %s' % (_date_fr(d['date']), d['titre']),
                'pieces': [], 'passage': d['passage']} for i, d in enumerate(dates)]
    return {'etat': 'fait', 'recus': {'dates': len(dates)},
            'livrables': {'dates': {'etat': 'pret', 'libelle': 'Dates à vérifier', 'etape': ctx.etape['id'], 'sha256': _sha(_canon(dates)),
                                    'apercu': ('%d date(s) à vérifier dans Contentieux › Délais' % len(dates)) if dates else 'Aucune date relevée.',
                                    'tableau': tableau}},
            'reste': ['Dates relevées à vérifier par vous (Contentieux › Délais) : aucune n’est inscrite d’office.'] + list(avertissements)[:4] if dates else
            list(avertissements)[:4], 'message': '%d date(s) à vérifier.' % len(dates)}


@action('contentieux.arguments', distante=True, libelle='Arguments et preuves')
def a_arguments(ctx):
    """Tableau « nouveauté — réponse à apporter — preuve » (code) : chaque nouveauté avec les pièces qu'elle cite et la case de la réponse,
    laissée à l'avocat (ou à une rédaction assistée, étape facultative). Aucune réponse inventée."""
    liste = ((ctx.row['etapes'].get('nouveautes') or {}).get('recus') or {}).get('_liste') or []
    lignes = ['# Arguments et preuves', '', 'Une ligne par nouveauté de l’écriture adverse : la réponse est à rédiger par l’avocat.', '',
              '| § adverse | Nature | Nouveauté | Pièces citées | Réponse à apporter | Preuve à rapprocher |', '|---|---|---|---|---|---|']
    for x in liste:
        lignes.append('| %d | %s | %s | %s | À rédiger | %s |' % (x['n'], NATURES_NOUVEAUTE[x['nature']], x['texte'][:160].replace('|', '/'),
                                                               ', '.join('n° ' + p for p in x['pieces']) or '—', 'À rapprocher des pièces du dossier'))
    md = '\n'.join(lignes).encode('utf-8')
    f = _ecrire_livrable(ctx, 'Arguments et preuves - %s.md' % ctx.ident[:8], md, 'text/markdown', 'note', 'Arguments et preuves', 'arguments:' + _sha(md)[:12])
    return {'etat': 'fait', 'recus': {'lignes': len(liste)},
            'livrables': {'arguments': {'etat': 'pret', 'libelle': 'Arguments et preuves', 'etape': ctx.etape['id'], **f,
                                        'apercu': '%d ligne(s) à compléter.' % len(liste)}},
            'message': 'Tableau des arguments et preuves préparé (%d ligne(s)).' % len(liste)}


def _paragraphe_xml(texte, ppr=''):
    from xml.sax.saxutils import escape
    return '<w:p>%s<w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (ppr, escape(str(texte)))


def ajouter_section(raw, titre, paragraphes):
    """Copie du DOCX de l'avocat avec une section AJOUTÉE avant la fin du corps : toutes les autres parties du paquet et tout le corps existant
    restent octet pour octet (aucune correction de l'avocat n'est réécrite) ; la section reprend le style de titre et de corps du document."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        noms = z.namelist()
        parts = {n: z.read(n) for n in noms}
        infos = {n: z.getinfo(n) for n in noms}
    doc = parts['word/document.xml'].decode('utf-8')
    styles = re.findall(r'<w:pStyle w:val="([^"]+)"/>', doc)
    titre_style = next((s for s in styles if re.search(r'(?i)titre|heading|article', s) and not re.search(r'(?i)^titre$|^title$', s)), '')
    corps_style = next((s for s in styles if re.search(r'(?i)corps|body|normal|texte', s)), '')
    ppr_t = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % titre_style if titre_style else '<w:pPr><w:keepNext/></w:pPr>'
    ppr_c = '<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % corps_style if corps_style else ''
    ajout = _paragraphe_xml(titre, ppr_t) + ''.join(_paragraphe_xml(p, ppr_c) for p in paragraphes)
    point = None
    for motif in (r'^\s*par ces motifs', r'^\s*bordereau'):   # avant le dispositif, sinon avant le bordereau, sinon à la fin du corps
        for x in re.finditer(r'<w:p[ >].*?</w:p>', doc, re.S):
            if re.match(motif, fold(re.sub(r'<[^>]+>', '', x.group(0)))):
                point = x.start()
                break
        if point is not None:
            break
    if point is None:
        fin = doc.rfind('<w:sectPr')
        point = fin if fin != -1 and fin > doc.rfind('</w:p>') else doc.rfind('</w:body>')
    nouveau = doc[:point] + ajout + doc[point:]
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for n in noms:
            info = zipfile.ZipInfo(n, infos[n].date_time)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, nouveau.encode('utf-8') if n == 'word/document.xml' else parts[n])
    return out.getvalue()


def controler_mise_a_jour(raw_avant, raw_apres, propose=''):
    """Contrôle de la nouvelle version : paquet intègre, parties autres que le corps identiques (styles, numérotation, en-têtes, pieds), chaque
    paragraphe de la version de l'avocat présent dans le même ordre, et chaque correction de l'avocat (différences entre la version proposée
    par AxiorHub et la sienne) toujours présente. Rend ``{ok, motifs, corrections}``."""
    from .corrections56119 import differences
    motifs = []
    try:
        with zipfile.ZipFile(io.BytesIO(raw_avant)) as a, zipfile.ZipFile(io.BytesIO(raw_apres)) as b:
            if b.testzip() is not None:
                motifs.append('paquet_abime')
            for n in a.namelist():
                if n != 'word/document.xml' and (n not in b.namelist() or a.read(n) != b.read(n)):
                    motifs.append('partie_modifiee:' + n)
    except zipfile.BadZipFile:
        return {'ok': False, 'motifs': ['paquet_illisible'], 'corrections': []}
    pa = [x for x in _texte_docx(raw_avant) if x.strip()]
    pb = [x for x in _texte_docx(raw_apres) if x.strip()]
    it = iter(pb)
    if not all(any(x == y for y in it) for x in pa):   # chaque paragraphe de l'avocat, dans le même ordre (la section s'insère entre eux)
        motifs.append('texte_de_l_avocat_modifie')
    corrections = differences(propose, '\n'.join(pa)) if propose else []
    texte_b = '\n'.join(pb)
    perdues = [c for c in corrections if c[1] not in texte_b]
    if perdues:
        motifs.append('corrections_perdues')
    return {'ok': not motifs, 'motifs': motifs, 'corrections': corrections, 'perdues': perdues}


def _texte_propose(desk, chemin):
    """Dernier texte PROPOSÉ par AxiorHub pour ce document (gardé par ``corrections56119.garder_version``) ; '' sinon."""
    try:
        r = desk.db.execute('SELECT t.texte FROM corrections56119_textes t JOIN prepared_items5689 i ON i.document_id=t.document_id '
                            'WHERE i.path=? ORDER BY t.le DESC LIMIT 1', (chemin,)).fetchone()
    except sqlite3.Error:
        return ''
    return r['texte'] if r else ''


@action('contentieux.mise_a_jour', distante=True, libelle='Mettre à jour le projet de conclusions (corrections de l’avocat conservées)')
def a_mise_a_jour(ctx):
    """Nouvelle version du projet de conclusions = la version ACTUELLE de l'avocat (ses corrections comprises, octet pour octet) + une section
    « Réponse aux nouveaux moyens adverses » (un paragraphe « à rédiger » par nouveauté, avec son passage source). Écrite sous un nom libre
    (jamais d'écrasement), relue et contrôlée (``controler_mise_a_jour``) ; le texte proposé est gardé pour l'apprentissage des corrections."""
    chemin = ctx.valeur('doc_projet')
    raw, _ = _lire_fichier(ctx, chemin)
    if PurePosixPath(chemin).suffix.lower() != '.docx':
        return {'etat': 'bloque', 'message': 'Le projet de conclusions doit être un fichier Word (.docx) pour être mis à jour sans perte de style.'}
    liste = ((ctx.row['etapes'].get('nouveautes') or {}).get('recus') or {}).get('_liste') or []
    jour = _jour_cabinet(ctx.desk)
    titre = 'Réponse aux nouveaux moyens adverses (mise à jour du %s)' % _date_fr(jour)
    paragraphes = ['[À rédiger] En réponse à : « %s » (conclusions adverses, § %d%s).' % (
        x['texte'][:400], x['n'], (', pièces n° ' + ', '.join(x['pieces'])) if x['pieces'] else '') for x in liste] or ['[À rédiger] Aucune nouveauté relevée.']
    nouveau = ajouter_section(raw, titre, paragraphes)
    propose = _texte_propose(ctx.desk, chemin)
    controle = controler_mise_a_jour(raw, nouveau, propose)
    if not controle['ok']:
        return {'etat': 'bloque', 'message': 'Mise à jour refusée par le contrôle (%s) : rien n’est écrit.' % ', '.join(controle['motifs'])}
    tige = PurePosixPath(chemin).stem
    f = _ecrire_livrable(ctx, '%s (mise à jour du %s).docx' % (re.sub(r'\s*\(mise à jour du [^)]*\)', '', tige)[:90], jour.strftime('%d-%m-%Y')), nouveau, DOCX,
                         'conclusions', 'Projet de conclusions mis à jour', 'projet_maj:' + _sha(nouveau)[:12])
    relu, _ = _lire_fichier(ctx, f['chemin'])
    second = controler_mise_a_jour(raw, relu, propose)
    if not second['ok']:
        return {'etat': 'partiel', 'message': 'Version écrite mais non conforme à la relecture : pas prête.'}
    try:
        from . import corrections56119
        corrections56119.garder_version(ctx.desk, f['document_id'], f['version_id'], '\n'.join(_texte_docx(relu)))
    except (sqlite3.Error, Stop):
        pass
    return {'etat': 'fait', 'recus': {'base_sha256': _sha(raw), 'corrections_conservees': len(second['corrections']), 'nouveautes_inserees': len(liste)},
            'livrables': {'projet_maj': {'etat': 'pret', 'libelle': 'Projet de conclusions mis à jour (Word)', 'etape': ctx.etape['id'], **f,
                                         'apercu': '%s — %d correction(s) de l’avocat conservée(s), %d paragraphe(s) à rédiger.' % (
                                             titre, len(second['corrections']), len(paragraphes))}},
            'message': 'Projet mis à jour à partir de votre version : %d correction(s) conservée(s), styles du document conservés.' % len(second['corrections'])}


@action('contentieux.bordereau', distante=True, libelle='Bordereau de communication de pièces')
def a_bordereau(ctx):
    """Bordereau (Word et PDF) depuis la liste des pièces du projet mis à jour (``pieces56117.lire_bordereau`` ; PDF par LibreOffice ou le
    générateur intégré) ; rien n'est communiqué."""
    from . import pieces56117 as P
    projet = ctx.livrables.get('projet_maj') or {}
    raw, _ = _lire_fichier(ctx, projet['chemin'])
    lu = P.lire_bordereau('\n'.join(_texte_docx(raw)))
    lignes = lu['lignes']
    reste = []
    if not lignes:
        reste.append('Aucune pièce lue dans le projet : le bordereau est vide, à compléter.')
    d = ctx.dossier()
    entete = ['Affaire : %s' % matter_display(d), 'Au soutien de : Conclusions (mise à jour)']
    docx = P.bordereau_docx(entete, lignes)
    pdf, moteur = P.bordereau_pdf(docx, entete, lignes)
    fw = _ecrire_livrable(ctx, 'Bordereau de communication de pièces - %s.docx' % ctx.ident[:8], docx, DOCX, 'conclusions', 'Bordereau de communication de pièces',
                          'bordereau_word:' + _sha(docx)[:12])
    fp = _ecrire_livrable(ctx, 'Bordereau de communication de pièces - %s.pdf' % ctx.ident[:8], pdf, PDF, 'conclusions', 'Bordereau de communication de pièces (PDF)',
                          'bordereau_pdf:' + _sha(pdf)[:12])
    if moteur != 'libreoffice':
        reste.append('PDF du bordereau produit sans LibreOffice (texte simple) : relisez-le.')
    return {'etat': 'fait', 'recus': {'pieces': len(lignes), 'pdf': moteur}, 'reste': reste,
            'livrables': {'bordereau_word': {'etat': 'pret', 'libelle': 'Bordereau de communication de pièces (Word)', 'etape': ctx.etape['id'], **fw,
                                             'apercu': '%d pièce(s).' % len(lignes)},
                          'bordereau_pdf': {'etat': 'pret', 'libelle': 'Bordereau de communication de pièces (PDF)', 'etape': ctx.etape['id'], **fp}},
            'message': 'Bordereau préparé : %d pièce(s).' % len(lignes)}


def _client_du_dossier(ctx):
    d = ctx.dossier()
    for c in d.get('correspondents') or []:
        if c.get('role') == 'client' and c.get('email'):
            return str(c['email'])
    try:
        r = ctx.desk.db.execute("SELECT courriel FROM dossier_parties5697 WHERE dossier_id=? AND role='client' AND courriel<>'' LIMIT 1", (ctx.row['dossier'],)).fetchone()
        return r['courriel'] if r else ''
    except sqlite3.Error:
        return ''


@action('courriel.compte_rendu', distante=True, libelle='Compte rendu au client (brouillon)')
def a_compte_rendu(ctx):
    """Compte rendu au client rédigé par le CODE (nouveautés, dates à vérifier, version remise, suite) : brouillon déposé et relu, jamais envoyé."""
    dest = _client_du_dossier(ctx)
    if not dest:
        return {'etat': 'bloque', 'message': 'Adresse du client absente de la fiche du dossier (onglet Parties) : ajoutez-la, puis reprenez.'}
    liste = ((ctx.row['etapes'].get('nouveautes') or {}).get('recus') or {}).get('_liste') or []
    dates = (ctx.livrables.get('dates') or {}).get('tableau') or []
    remis = (ctx.livrables.get('version_remise') or {}).get('remis') or {}
    d = ctx.dossier()
    lignes = ['Bonjour,', '', 'Nous avons reçu de nouvelles conclusions de la partie adverse dans le dossier %s.' % matter_display(d), '']
    if liste:
        lignes.append('Les principaux points nouveaux sont les suivants :')
        lignes += ['- %s' % x['texte'][:220] for x in liste[:6]]
        lignes.append('')
    if dates:
        lignes.append('Dates relevées, en cours de vérification au cabinet :')
        lignes += ['- %s' % x['texte'][:200] for x in dates[:6]]
        lignes.append('')
    if remis.get('jour'):
        lignes += ['Nos conclusions en réponse ont été remises le %s.' % _date_fr(remis['jour']), '']
    lignes += ['Nous revenons vers vous pour la suite de la procédure. Nous restons à votre disposition pour en parler.']
    objet = 'Dossier %s — nouvelles conclusions adverses' % (d.get('references') or [d['id']])[0]
    out = deposer_brouillon(ctx, dest, objet, '\n'.join(lignes), [])
    return _resultat_depot(ctx, out, 'compte_rendu', 'Compte rendu au client')


# ======================================================================================== tableau de pilotage (« prêt / manquant / à décider / réalisé avec preuve »)
@action('tableau.suivi', distante=True, libelle='Tableau « prêt / manquant / à décider / réalisé avec preuve »')
def a_tableau_suivi(ctx):
    """Tableau de pilotage calculé par le code à partir des réponses et des documents choisis (aucun modèle) ; renvoie aux cessions existantes."""
    p = ctx.parametres
    lignes = ['# %s' % p.get('titre', 'Tableau de suivi'), '', '| Élément | État | Source |', '|---|---|---|']
    docs = [fold(PurePosixPath(x).name) for x in ctx.row['entrees'].get('documents') or []]
    for el in p.get('elements') or []:
        if el.get('document'):
            etat = 'Prêt' if any(m in d for d in docs for m in el['document']) else 'Manquant'
            source = 'Documents choisis'
        else:
            v = ctx.valeur(el.get('champ', ''))
            etat = ('À décider' if v in (None, '') else 'Prêt') if not el.get('preuve') else ('Réalisé avec preuve' if v else 'À décider')
            source = 'Questionnaire de la mission'
        lignes.append('| %s | %s | %s |' % (el['libelle'], etat, source))
    md = '\n'.join(lignes).encode('utf-8')
    f = _ecrire_livrable(ctx, '%s - %s.md' % (p.get('titre', 'Tableau de suivi'), ctx.ident[:8]), md, 'text/markdown', 'note', p.get('titre', 'Tableau de suivi'),
                         'tableau:' + _sha(md)[:12])
    return {'etat': 'fait', 'livrables': {p.get('livrable', 'tableau'): {'etat': 'pret', 'libelle': p.get('titre', 'Tableau de suivi'), 'etape': ctx.etape['id'], **f,
                                                                         'apercu': '%d élément(s) suivis.' % len(p.get('elements') or [])}},
            'message': 'Tableau de suivi préparé (expérimental).', 'reste': ['Modèle expérimental : relisez chaque ligne sur les sources officielles.']}


# ======================================================================================== déclarations des modèles (registre unique)
BAREME_PROSPECT = ('Analyse de contrat ou de document juridique', 'Consultation juridique', 'Conditions générales de vente', 'Contrat de prestation de services',
                   'Contrat commercial divers', 'Lettre de mise en demeure', 'Recouvrement de créance', 'Création de société SAS', 'Création de société SARL / EURL',
                   'Bail commercial', 'Conclusions dossier simple', 'Assignation au fond devant le tribunal de commerce / tribunal des activités économiques dossier simple')
NIVEAUX = ['Simple', 'Standard', 'Complexe', 'Très complexe']

PROSPECT = {
    'format': FORMAT, 'id': 'prospect', 'version': 1, 'statut': 'qualifie', 'famille': 'cabinet',
    'libelle': 'Prospect : de la demande à la lettre de mission',
    'objectif': 'Répondre à la demande d’un prospect par une proposition d’honoraires issue du barème et une lettre de mission (ou un devis) en PDF, '
                'jointe à un brouillon de réponse.',
    'role_avocat': 'Conseil du futur client : qualification de la demande et proposition d’honoraires',
    'perimetre': ['Lire la demande et le dossier', 'Calculer une proposition depuis le barème du cabinet', 'Produire la lettre de mission sur le modèle du cabinet',
                  'Préparer un brouillon de réponse avec le PDF'],
    'interdits': ['envoyer_courriel', 'emettre_facture', 'signer_document'],
    'declencheurs': {'groupes': [['prospect|nouveau client|futur client', 'lettre de mission|proposition d honoraires'],
                                 ['mission guidee|parcours', 'prospect']], 'exclus': ['facture']},
    'documents_entree': [{'id': 'courriel', 'libelle': 'Courriel de demande du prospect', 'genre': 'courriel', 'indispensable': False},
                         {'id': 'dossier', 'libelle': 'Dossier du prospect', 'genre': 'dossier', 'indispensable': True}],
    'questionnaire': {'format': 'axiorhub-questionnaire-1', 'champs': [
        {'id': 'client_nom', 'libelle': 'Nom ou dénomination du prospect', 'type': 'texte', 'groupe': 'parties', 'confirmation_requise': True},
        {'id': 'client_courriel', 'libelle': 'Adresse de courriel du prospect', 'type': 'texte', 'groupe': 'parties', 'confirmation_requise': True,
         'aide': 'Le brouillon de réponse lui sera adressé (rien n’est envoyé).'},
        {'id': 'objet_mission', 'libelle': 'Objet de la mission', 'type': 'texte', 'groupe': 'operation', 'multiligne': True, 'confirmation_requise': True},
        {'id': 'prestation', 'libelle': 'Prestation du barème', 'type': 'choix', 'groupe': 'economie', 'options': list(BAREME_PROSPECT)},
        {'id': 'niveau', 'libelle': 'Niveau de complexité', 'type': 'choix', 'groupe': 'economie', 'options': NIVEAUX},
        {'id': 'honoraires_ht', 'libelle': 'Honoraires retenus (forfait HT)', 'type': 'montant', 'groupe': 'economie', 'devise': 'EUR', 'confirmation_requise': True,
         'aide': 'Proposés par le barème du cabinet ; à confirmer ou corriger.'},
        {'id': 'perimetre', 'libelle': 'Diligences comprises', 'type': 'texte', 'groupe': 'operation', 'multiligne': True, 'confirmation_requise': True},
        {'id': 'document', 'libelle': 'Document à préparer', 'type': 'choix', 'groupe': 'redaction', 'options': ['Lettre de mission', 'Devis'],
         'defaut_redaction': 'Lettre de mission'},
        {'id': 'client_adresse', 'libelle': 'Adresse du prospect', 'type': 'texte', 'groupe': 'parties', 'actif_si': {'champ': 'document', 'egal': 'Lettre de mission'}},
        {'id': 'avocat_nom', 'libelle': 'Avocat en charge de la mission', 'type': 'texte', 'groupe': 'pouvoirs',
         'actif_si': {'champ': 'document', 'egal': 'Lettre de mission'}},
        {'id': 'cabinet_nom', 'libelle': 'Nom du cabinet', 'type': 'texte', 'groupe': 'pouvoirs', 'actif_si': {'champ': 'document', 'egal': 'Lettre de mission'}}]},
    'etapes': [
        {'id': 'demande', 'libelle': 'Lire la demande reçue', 'action': 'courriel.lire_demande', 'competence': 'controle_code'},
        {'id': 'honoraires', 'libelle': 'Proposition d’honoraires depuis le barème', 'action': 'honoraires.bareme', 'competence': 'facturation',
         'requiert': ['prestation', 'niveau'], 'parametres': {'bareme_depuis': 'prestation', 'champ_montant': 'honoraires_ht', 'champ_perimetre': 'perimetre'}},
        {'id': 'lettre', 'libelle': 'Lettre de mission sur le modèle du cabinet, PDF rouvert', 'action': 'lettre.produire', 'competence': 'redaction_cabinet',
         'requiert': ['client_nom', 'client_courriel', 'client_adresse', 'objet_mission', 'honoraires_ht', 'perimetre', 'avocat_nom', 'cabinet_nom'],
         'apres': ['demande', 'honoraires'], 'livrables': ['lettre_word', 'lettre_pdf'], 'actif_si': {'champ': 'document', 'egal': 'Lettre de mission'}},
        {'id': 'devis', 'libelle': 'Devis en brouillon (Honoraires et facturation)', 'action': 'devis.factures', 'competence': 'facturation',
         'requiert': ['client_nom', 'client_courriel', 'objet_mission', 'honoraires_ht'], 'apres': ['demande', 'honoraires'], 'livrables': ['devis_pdf'],
         'actif_si': {'champ': 'document', 'egal': 'Devis'}},
        {'id': 'brouillon', 'libelle': 'Brouillon de réponse avec le PDF exact en pièce jointe', 'action': 'courriel.brouillon_pdf', 'competence': 'messagerie',
         'requiert': ['client_courriel'], 'apres': ['lettre'], 'livrables': ['courriel'], 'actif_si': {'champ': 'document', 'egal': 'Lettre de mission'},
         'parametres': {'piece': 'lettre_pdf', 'livrable': 'courriel'}},
        {'id': 'suivi', 'libelle': 'Prochaine action et relance', 'action': 'suivi.prochaine', 'competence': 'controle_code', 'apres': ['honoraires']}],
    'livrables': [
        {'id': 'lettre_word', 'role': 'acte_word', 'libelle': 'Lettre de mission (Word)', 'indispensable': True, 'preuves': ['registre', 'sha256', 'rouvert']},
        {'id': 'lettre_pdf', 'role': 'acte_pdf', 'libelle': 'Lettre de mission (PDF)', 'indispensable': True, 'preuves': ['registre', 'sha256', 'pdf_rouvert']},
        {'id': 'devis_pdf', 'role': 'pdf_facture', 'libelle': 'Devis (PDF)', 'indispensable': True, 'preuves': ['sha256']},
        {'id': 'courriel', 'role': 'projet_courriel', 'libelle': 'Brouillon de réponse avec le PDF', 'indispensable': True,
         'preuves': ['message_id', 'uidvalidity', 'uid', 'destinataire_controle', 'piece_jointe_sha256']}],
    'controles_fin': ['livrables_indispensables', 'fichiers_identiques', 'piece_jointe_identique', 'brouillon_retrouve', 'styles_conserves', 'aucun_envoi'],
    'prochaine_action': {'libelle': 'Relisez la lettre et le brouillon, puis envoyez-le vous-même depuis vos Brouillons.',
                         'detail': 'Après l’envoi, la lettre signée en retour se range dans le dossier ; la convention d’honoraires se prépare depuis Gestion.',
                         'suivi_jours': 8, 'suivi': 'Relancer le prospect si la lettre n’est pas revenue signée'},
    'resultat': 'Lettre de mission en Word et en PDF, brouillon de réponse avec CE PDF, relance programmée.'}

CONSEIL = {
    'format': FORMAT, 'id': 'conseil', 'version': 1, 'statut': 'qualifie', 'famille': 'contrats',
    'libelle': 'Conseil : du contrat du client au projet remis',
    'objectif': 'Préparer, sur la trame du cabinet, le projet demandé à partir du contrat et des instructions du client, comparer les modifications, '
                'conserver la version remise et inscrire la diligence pour la facturation.',
    'role_avocat': 'Conseil du client : rédaction et révision contractuelle',
    'perimetre': ['Lire le contrat du client', 'Poser les questions ciblées', 'Produire le projet sur le modèle Word du cabinet', 'Comparer les modifications',
                  'Conserver la version remise', 'Inscrire la diligence à la préfacturation'],
    'interdits': ['envoyer_courriel', 'emettre_facture', 'signer_document'],
    'declencheurs': {'groupes': [['projet', 'cgv|contrat|conditions generales', 'trame du cabinet|modele du cabinet'], ['mission guidee|parcours', 'conseil']],
                     'exclus': ['facture', 'devis']},
    'documents_entree': [{'id': 'contrat', 'libelle': 'Contrat ou document du client', 'genre': 'document', 'indispensable': True},
                         {'id': 'instructions', 'libelle': 'Instructions du client', 'genre': 'courriel', 'indispensable': False}],
    'questionnaire': {'format': 'axiorhub-questionnaire-1', 'champs': [
        {'id': 'type_document', 'libelle': 'Document à préparer', 'type': 'choix', 'groupe': 'operation',
         'options': ['Conditions générales de vente', 'Contrat de prestation de services', 'Contrat commercial divers']},
        {'id': 'client_nom', 'libelle': 'Client', 'type': 'texte', 'groupe': 'parties'},
        {'id': 'position_client', 'libelle': 'Position du client', 'type': 'choix', 'groupe': 'parties', 'options': ['Vendeur ou prestataire', 'Acheteur ou client']},
        {'id': 'droit_applicable', 'libelle': 'Droit applicable', 'type': 'texte', 'groupe': 'litiges', 'confirmation_requise': True},
        {'id': 'points_prioritaires', 'libelle': 'Points prioritaires du client', 'type': 'texte', 'groupe': 'obligations', 'multiligne': True},
        {'id': 'niveau', 'libelle': 'Niveau de complexité', 'type': 'choix', 'groupe': 'economie', 'options': NIVEAUX},
        {'id': 'forfait_ht', 'libelle': 'Forfait retenu (HT)', 'type': 'montant', 'groupe': 'economie', 'devise': 'EUR', 'confirmation_requise': True}]},
    'etapes': [
        {'id': 'lecture', 'libelle': 'Lire le contrat et les instructions', 'action': 'document.lire', 'competence': 'assistant_juridique',
         'petits_modeles': ['faits']},
        {'id': 'honoraires', 'libelle': 'Forfait depuis le barème', 'action': 'honoraires.bareme', 'competence': 'facturation', 'requiert': ['type_document', 'niveau'],
         'parametres': {'bareme_depuis': 'type_document', 'champ_montant': 'forfait_ht'}},
        {'id': 'projet', 'libelle': 'Projet sur la trame du cabinet (styles conservés)', 'action': 'projet.trame', 'competence': 'redaction_cabinet',
         'requiert': ['type_document', 'client_nom', 'position_client', 'droit_applicable'], 'apres': ['lecture'], 'livrables': ['projet_word'],
         'petits_modeles': ['questions_juridiques', 'plan', 'sections'], 'parametres': {'type_acte': 'contrat', 'livrable': 'projet_word'}},
        {'id': 'comparaison', 'libelle': 'Comparer les modifications', 'action': 'comparaison.versions', 'competence': 'controle_code', 'apres': ['projet'],
         'livrables': ['comparaison'], 'parametres': {'projet': 'projet_word', 'livrable': 'comparaison'}},
        {'id': 'remise', 'libelle': 'Conserver la version remise', 'action': 'remise.version', 'competence': 'controle_code', 'apres': ['comparaison'],
         'livrables': ['version_remise'], 'geste': 'Déclarez la version remise au client (et sa preuve) : elle sera conservée telle quelle.',
         'parametres': {'livrable_source': 'projet_word', 'livrable': 'version_remise', 'nature': 'contrat'}},
        {'id': 'facturation', 'libelle': 'Diligence pour la facturation', 'action': 'facturation.diligence', 'competence': 'facturation', 'apres': ['remise'],
         'parametres': {'champ_forfait': 'forfait_ht', 'libelle': 'Projet remis au client — %s'}},
        {'id': 'suivi', 'libelle': 'Prochaine action', 'action': 'suivi.prochaine', 'competence': 'controle_code', 'apres': ['remise']}],
    'livrables': [
        {'id': 'projet_word', 'role': 'acte_word', 'libelle': 'Projet (Word, modèle du cabinet)', 'indispensable': True, 'preuves': ['registre', 'sha256', 'styles']},
        {'id': 'comparaison', 'role': 'document', 'libelle': 'Comparaison des modifications', 'indispensable': True, 'preuves': ['registre', 'sha256']},
        {'id': 'version_remise', 'role': 'document', 'libelle': 'Version remise conservée', 'indispensable': True, 'preuves': ['registre', 'sha256', 'preuve']}],
    'controles_fin': ['livrables_indispensables', 'fichiers_identiques', 'styles_conserves', 'aucun_envoi'],
    'prochaine_action': {'libelle': 'Relisez le projet et la comparaison, puis validez l’ensemble.', 'suivi_jours': 15,
                         'detail': 'La diligence attend sa durée dans Temps et honoraires › Préfacturation ; rien n’est facturé d’office.',
                         'suivi': 'Faire le point avec le client sur le projet remis'},
    'resultat': 'Projet sur la trame du cabinet, comparaison des modifications, version remise conservée, diligence à facturer.'}

CONTENTIEUX = {
    'format': FORMAT, 'id': 'contentieux', 'version': 1, 'statut': 'qualifie', 'famille': 'contentieux',
    'libelle': 'Contentieux : de nouvelles conclusions adverses au compte rendu client',
    'objectif': 'À réception de nouvelles conclusions adverses : relever les nouveautés sourcées, les dates à vérifier, préparer arguments et preuves, mettre '
                'à jour notre projet en conservant les corrections de l’avocat, préparer le bordereau, conserver la version remise et rendre compte au client.',
    'role_avocat': 'Avocat du client dans l’instance',
    'perimetre': ['Lire les écritures du dossier', 'Relever les nouveautés et les dates (code)', 'Mettre à jour le projet sans réécrire les corrections',
                  'Préparer le bordereau', 'Préparer le compte rendu au client'],
    'interdits': ['envoyer_courriel', 'deposer_juridiction', 'signer_document', 'supprimer'],
    'declencheurs': {'groupes': [['nouvelles conclusions', 'adverse|adverses', 'mets a jour|mettre a jour|mise a jour|actualise'],
                                 ['mission guidee|parcours', 'contentieux']], 'exclus': []},
    'documents_entree': [{'id': 'conclusions_adverses', 'libelle': 'Nouvelles conclusions adverses', 'genre': 'document', 'indispensable': True},
                         {'id': 'version_precedente', 'libelle': 'Version adverse précédente', 'genre': 'document', 'indispensable': False},
                         {'id': 'projet', 'libelle': 'Notre projet de conclusions (Word)', 'genre': 'document', 'indispensable': True}],
    'questionnaire': {'format': 'axiorhub-questionnaire-1', 'champs': [
        {'id': 'doc_adverse_nouveau', 'libelle': 'Nouvelles conclusions adverses (document du dossier)', 'type': 'texte', 'groupe': 'conditions'},
        {'id': 'doc_adverse_precedent', 'libelle': 'Version adverse précédente (facultatif)', 'type': 'texte', 'groupe': 'conditions'},
        {'id': 'doc_projet', 'libelle': 'Notre projet de conclusions (Word)', 'type': 'texte', 'groupe': 'conditions'}]},
    'etapes': [
        {'id': 'classement', 'libelle': 'Classer l’acte reçu et les versions connues', 'action': 'contentieux.classer', 'competence': 'controle_code'},
        {'id': 'nouveautes', 'libelle': 'Nouveautés sourcées', 'action': 'contentieux.nouveautes', 'competence': 'controle_code', 'apres': ['classement'],
         'requiert': ['doc_adverse_nouveau'], 'livrables': ['nouveautes'], 'petits_modeles': ['faits']},
        {'id': 'dates', 'libelle': 'Dates à vérifier (moteur de règles)', 'action': 'contentieux.dates', 'competence': 'procedure', 'apres': ['classement'],
         'requiert': ['doc_adverse_nouveau'], 'livrables': ['dates']},
        {'id': 'arguments', 'libelle': 'Arguments et preuves', 'action': 'contentieux.arguments', 'competence': 'assistant_juridique', 'apres': ['nouveautes'],
         'livrables': ['arguments'], 'petits_modeles': ['questions_juridiques', 'plan']},
        {'id': 'mise_a_jour', 'libelle': 'Projet mis à jour (corrections de l’avocat conservées)', 'action': 'contentieux.mise_a_jour',
         'competence': 'redaction_cabinet', 'apres': ['nouveautes'], 'requiert': ['doc_projet'], 'livrables': ['projet_maj'], 'petits_modeles': ['sections']},
        {'id': 'bordereau', 'libelle': 'Bordereau de communication de pièces', 'action': 'contentieux.bordereau', 'competence': 'controle_code',
         'apres': ['mise_a_jour'], 'livrables': ['bordereau_word', 'bordereau_pdf']},
        {'id': 'remise', 'libelle': 'Version remise et sa preuve', 'action': 'remise.version', 'competence': 'controle_code', 'apres': ['bordereau'],
         'livrables': ['version_remise'], 'geste': 'Déclarez la version remise (ou déposée) et sa preuve : elle sera conservée telle quelle.',
         'parametres': {'livrable_source': 'projet_maj', 'livrable': 'version_remise', 'nature': 'conclusions'}},
        {'id': 'compte_rendu', 'libelle': 'Compte rendu au client (brouillon)', 'action': 'courriel.compte_rendu', 'competence': 'messagerie', 'apres': ['remise', 'dates'],
         'livrables': ['compte_rendu']},
        {'id': 'suivi', 'libelle': 'Prochaine action', 'action': 'suivi.prochaine', 'competence': 'controle_code', 'apres': ['compte_rendu']}],
    'livrables': [
        {'id': 'nouveautes', 'role': 'note_synthese', 'libelle': 'Nouveautés sourcées', 'indispensable': True},
        {'id': 'dates', 'role': 'document', 'libelle': 'Dates à vérifier', 'indispensable': False},
        {'id': 'arguments', 'role': 'document', 'libelle': 'Arguments et preuves', 'indispensable': True},
        {'id': 'projet_maj', 'role': 'acte_word', 'libelle': 'Projet de conclusions mis à jour', 'indispensable': True, 'preuves': ['sha256', 'corrections_conservees']},
        {'id': 'bordereau_word', 'role': 'bordereau_word', 'libelle': 'Bordereau (Word)', 'indispensable': True},
        {'id': 'bordereau_pdf', 'role': 'bordereau_pdf', 'libelle': 'Bordereau (PDF)', 'indispensable': False},
        {'id': 'version_remise', 'role': 'acte_word', 'libelle': 'Version remise conservée', 'indispensable': True, 'preuves': ['sha256', 'preuve']},
        {'id': 'compte_rendu', 'role': 'projet_courriel', 'libelle': 'Compte rendu au client (brouillon)', 'indispensable': True, 'preuves': ['message_id', 'uid']}],
    'controles_fin': ['livrables_indispensables', 'fichiers_identiques', 'corrections_conservees', 'brouillon_retrouve', 'aucun_envoi'],
    'prochaine_action': {'libelle': 'Relisez le projet mis à jour et le compte rendu, puis envoyez-le vous-même depuis vos Brouillons.', 'suivi_jours': 7,
                         'detail': 'Les dates relevées restent à vérifier dans Contentieux › Délais ; rien n’est inscrit d’office.',
                         'suivi': 'Vérifier les dates relevées et programmer la suite'},
    'resultat': 'Nouveautés sourcées, dates à vérifier, arguments et preuves, projet mis à jour, bordereau, version remise et compte rendu au client.'}

for _m in (PROSPECT, CONSEIL, CONTENTIEUX):
    declarer(_m)


# ======================================================================================== fiche du dossier et Produire (lancement, même objet)
def documents_du_dossier(desk, mid, limite=40):
    """Documents connus du dossier (index des documents du dossier, puis livrables du registre commun), du plus récent au plus ancien, pour
    choisir les documents d'entrée d'une mission ; lecture seule (tables absentes : aucun)."""
    out, vus = [], set()
    for table, sql in (('d51_documents', 'SELECT path, name, nature FROM d51_documents WHERE matter=? ORDER BY updated DESC, name LIMIT ?'),
                       ('prepared_items5689', "SELECT path, title AS name, kind AS nature FROM prepared_items5689 WHERE matter_id=? AND lifecycle='current' "
                                              "AND path<>'' ORDER BY updated DESC LIMIT ?")):
        try:
            if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                continue
            for r in desk.db.execute(sql, (mid, int(limite))):
                if r['path'] and r['path'] not in vus and PurePosixPath(r['path']).suffix.lower() in ('.docx', '.pdf', '.txt', '.md'):
                    vus.add(r['path'])
                    out.append({'chemin': r['path'], 'nom': PurePosixPath(r['path']).name})
        except sqlite3.Error:
            continue
    return out[:limite]


def bloc_dossier(desk, prefix, m, owner='cabinet', role='avocat'):
    """Bloc « Missions guidées » de la fiche du dossier : un bouton par modèle (avec le choix des documents d'entrée quand le modèle en lit),
    et les missions déjà lancées (même carte dans Missions)."""
    _cabinet(desk)
    docs = documents_du_dossier(desk, str(m['id']))
    lignes = []
    for x in du_dossier(desk, str(m['id']), owner, role)[:8]:
        mod = MODELES.get(x['modele'])
        if not mod:
            continue
        lignes.append('<li><a href="%s">%s</a> <span class="mm120-etat">%s</span></li>' % (
            e(prefix + '/missions#mission-' + PREFIXE_ID + x['id'], quote=True), e(mod['libelle']), e(ETATS_MISSION.get(x['etat'], x['etat']))))
    def choix_documents(x):
        if not docs or not any(d['genre'] == 'document' for d in MODELES[x['id']]['documents_entree']):
            return ''
        attendus = ', '.join(d['libelle'] for d in MODELES[x['id']]['documents_entree'] if d['genre'] == 'document')
        cases = ''.join('<li><label><input type="checkbox" data-mm120-document="%s"> %s</label></li>' % (e(d['chemin'], quote=True), e(d['nom'])) for d in docs)
        return ('<details class="mm120-plis"><summary>Documents d’entrée : %s</summary><ul class="mm120-documents">%s</ul></details>' % (e(attendus), cases))
    def bouton(x):
        return ('<li class="mm120-modele" data-modele="%s"><button type="button" class="ax-btn ghost" data-mm120-lancer="%s" data-dossier="%s">%s</button>%s'
                '<span class="ax-muted"> %s</span>%s</li>' % (e(x['id'], quote=True), e(x['id'], quote=True), e(str(m['id']), quote=True), e(x['libelle']),
                                                              (' <span class="mm120-badge">%s</span>' % e(x['statut_libelle'])) if x['statut'] == 'experimental' else '',
                                                              e(x['resultat'] or x['objectif']), choix_documents(x)))
    droit = droit_applicable(desk, str(m['id']))   # 5.6.121 (lot QB, QB4) : modèles du droit du dossier seulement
    tous = catalogue(droit)
    boutons = ''.join(bouton(x) for x in tous if x['statut'] != 'experimental')
    if not tous:
        boutons = '<li class="mm120-aucun" data-mm120-droit="%s">%s</li>' % (e(droit, quote=True), e(
            'Aucune mission guidée pour le droit de ce dossier : les modèles de mission fournis relèvent du droit français.'))
    experimentaux = [x for x in tous if x['statut'] == 'experimental']
    if experimentaux:   # 5.6.120 (MM3) : modèles métier repliés, regroupés par famille ; chacun porte son badge « Expérimental »
        familles = {}
        for x in experimentaux:
            familles.setdefault(x['famille'], []).append(x)
        boutons += ('<li class="mm120-experimentaux"><details class="mm120-plis"><summary>Modèles expérimentaux (%d) — à relire par l’avocat avant usage'
                    '</summary>%s</details></li>') % (len(experimentaux), ''.join(
                        '<h4 class="mm120-famille-titre">%s</h4><ul class="mm120-modeles">%s</ul>' % (e(FAMILLES.get(f, f)), ''.join(bouton(x) for x in liste))
                        for f, liste in familles.items()))
    return ('<section class="m5-card mm120-dossier" aria-labelledby="mm120-t-%s"><h3 id="mm120-t-%s">Missions guidées</h3>'
            '<p class="ax-muted">Un résultat complet à valider : ce qui manque est demandé en une fois, les travaux prêts s’ouvrent dans le lecteur. '
            'Rien n’est envoyé.</p><ul class="mm120-modeles">%s</ul>%s<p class="mm120-statut" role="status" aria-live="polite"></p></section>'
            '<script defer src="%s/static/v56120-modeles-mission.js"></script>') % (
        e(str(m['id']), quote=True), e(str(m['id']), quote=True), boutons,
        ('<h4>Missions de ce dossier</h4><ul class="mm120-missions">%s</ul>' % ''.join(lignes)) if lignes else '', e(prefix, quote=True))


def section_produire(prefix, dossier='', desk=None, nouvelle_carte=''):
    """Famille « Missions guidées » de la page Produire (cartes du lot PR) : même bouton « Commencer », même mission que depuis le dossier.
    5.6.120 (lot PV6) : ``desk`` donné, les modèles du cabinet relus (expérimentaux) sont proposés aussi. 5.6.122 : ``nouvelle_carte`` (carte
    « + Nouvelle carte » rendue par Produire) en dernier."""
    _cabinet(desk)
    droit = droit_applicable(desk, dossier) if desk is not None else None   # 5.6.121 (lot QB, QB4)
    # 5.6.122 : les cartes créées par le cabinet (``carte_…``) sont rangées dans leur catégorie, pas ici ; une carte qui exige un dossier le dit
    cartes = ''.join(
        '<li class="p120-carte mm120-carte" data-carte="mm-%s" data-parcours="modele_mission" data-dossier-requis="1" data-mots="%s"><h4 id="mm120-c-%s">%s</h4>'
        '<p class="p120-obtenu">%s</p>%s<p class="p120-requis" data-p120-requis hidden>Cette carte se rédige dans un dossier : choisissez-le ou créez-le en haut de la page.</p>'
        '<div class="p120-action"><button type="button" class="ax-btn p120-commencer" data-mm120-lancer="%s" data-dossier="%s" '
        'aria-describedby="mm120-c-%s">Commencer</button></div></li>' % (
            e(x['id'], quote=True), e(fold(' '.join((x['libelle'], x['objectif'], 'mission guidee parcours'))), quote=True), e(x['id'], quote=True),
            e(x['libelle']), e(x['resultat'] or x['objectif']),
            ('<p class="p120-meta"><span class="p120-badge mm120-badge">%s</span></p>' % e(x['statut_libelle'])) if x['statut'] == 'experimental' else '',
            e(x['id'], quote=True), e(dossier, quote=True), e(x['id'], quote=True)) for x in catalogue(droit) if not est_carte_cabinet(x['id']))
    return ('<section class="p120-famille mm120-famille" data-famille="missions" aria-labelledby="p120-f-missions"><h3 id="p120-f-missions">Missions guidées</h3>'
            '<ul class="p120-cartes">%s%s</ul></section><script defer src="%s/static/v56120-modeles-mission.js"></script>') % (
        cartes, nouvelle_carte, e(prefix, quote=True))


# ======================================================================================== 5.6.120 (PV5) : de la demande au règlement
# Continuité du travail juridique à la gestion (cahier 5.6.120, § 4 nonies, PV5 ; audit A7) : la carte de la mission montre, en lisant les
# registres EXISTANTS (aucun nouveau registre), la chaîne demande → mission → documents → transmission → version remise conservée → accord
# d'honoraires → facturation selon l'accord et les diligences → règlement → engagements restants, avec UN geste pour l'étape suivante.
# Tout est utilisable à la main, IA en pause (aucun appel de modèle) ; l'émission et l'encaissement restent des actes de l'avocat dans
# Honoraires et facturation (lien), jamais faits d'office ici.
ETAPES_CONTINUITE = (('demande', 'Demande'), ('mission', 'Mission'), ('documents', 'Documents'), ('transmission', 'Transmission'),
                     ('remise', 'Version remise conservée'), ('accord', 'Accord d’honoraires'), ('facturation', 'Facturation selon l’accord et les diligences'),
                     ('reglement', 'Règlement'), ('engagements', 'Engagements restants'))
ETATS_CONTINUITE = {'fait': 'Fait', 'en_cours': 'En cours', 'a_faire': 'À faire', 'sans_objet': 'Sans objet'}
GESTES_GESTION = {'accord': 'Inscrire l’accord d’honoraires', 'signature': 'Enregistrer la signature de l’accord', 'jalon': 'Inscrire le forfait en jalon',
                  'jalon_atteint': 'Rendre le forfait facturable', 'facture': 'Préparer la facture'}
MESSAGES.update({
    'geste_gestion_inconnu': 'Ce geste n’existe pas dans la suite de la mission.',
    'montant_accord_inconnu': 'Aucun montant d’honoraires retenu dans cette mission : préparez l’accord depuis Honoraires et facturation.',
    'accord_absent': 'Aucun accord d’honoraires approuvé pour ce dossier : inscrivez-le d’abord.',
    'jalon_absent': 'Aucun forfait à rendre facturable dans ce dossier.',
    'preuve_signature_requise': 'Indiquez la preuve de la signature (document signé, courriel d’accord) : trois caractères au moins.',
})


def _cents(valeur):
    from decimal import Decimal, InvalidOperation
    try:
        d = Decimal(str(valeur).replace(' ', '').replace(' ', '').replace(',', '.'))
    except (InvalidOperation, ValueError):
        return None
    return int((d * 100).to_integral_value()) if d > 0 else None


def _euros_txt(cents):
    from .honoraires5653 import fmt
    return fmt(int(cents))


def _lignes(desk, sql, args=()):
    try:
        return [dict(r) for r in desk.db.execute(sql, args)]
    except sqlite3.Error:            # registre pas encore créé sur ce poste : rien à lire
        return []


def _montant_mission(m, row):
    v = _plan(m, row)['valeurs']
    return _cents(v.get('honoraires_ht') or v.get('forfait_ht') or '')


def _voit_finances(desk, owner, role):
    from . import gestion5697 as G
    try:
        G.droit(desk, (owner, role), 'facturation')
        return True
    except Stop:
        return False


def _accord(desk, mid):
    """Accord d'honoraires du dossier au registre de facturation (lettre de mission ou convention), le plus récent encore en vigueur."""
    rows = _lignes(desk, "SELECT id FROM b53_documents WHERE matter=? AND kind IN ('lettre_mission','convention') AND state NOT IN "
                         "('remplace','resilie','abandonne','refuse','expire') ORDER BY CASE state WHEN 'signe' THEN 0 ELSE 1 END, updated DESC LIMIT 1", (str(mid),))
    if not rows:
        return None
    from . import facturation5653 as F
    d = F.get(desk, rows[0]['id'])
    q = F.convention_qualifiee(desk, d['id'])
    return {**q, 'document': d}


def _jalons(desk, mid):
    return _lignes(desk, 'SELECT * FROM jalons5697 WHERE matter=? ORDER BY created', (str(mid),))


def _facture_du_jalon(desk, jalon_id):
    rows = _lignes(desk, "SELECT d.id, d.state, d.number, d.payment_state FROM b53_allocations a JOIN b53_documents d ON d.id=a.document "
                         "WHERE a.source_kind='jalon' AND a.source_id=? AND d.kind='facture' ORDER BY d.created DESC LIMIT 1", (str(jalon_id),))
    return rows[0] if rows else None


def _jalon_de_la_mission(desk, row):
    recu = ((row['etapes'].get('facturation') or {}).get('recus') or {}).get('jalon')
    jalons = _jalons(desk, row['dossier'])
    return next((j for j in jalons if j['id'] == recu), None) or next((j for j in jalons if j['etat'] in ('prevu', 'facturable')), None) or \
        (jalons[-1] if jalons else None)


def continuite(desk, row, m, owner='', role='', prefix=''):
    """Chaîne de la demande au règlement, lue dans les registres existants (lecture seule, aucun appel distant)."""
    from . import facturation5653 as F
    mid = row['dossier']
    finances = _voit_finances(desk, owner, role) if owner else False
    etapes, geste = [], None

    def ajouter(code, etat, detail, href='', action=None, saisie='', libelle_action=''):
        nonlocal geste
        libelle = dict(ETAPES_CONTINUITE)[code]
        x = {'code': code, 'libelle': libelle, 'etat': etat, 'etat_libelle': ETATS_CONTINUITE[etat], 'detail': detail, 'href': href}
        if action and geste is None:
            x['action'] = {'code': action, 'libelle': libelle_action or GESTES_GESTION[action], 'saisie': saisie}
            geste = x['action']
        etapes.append(x)

    # demande et mission
    source = 'courriel reçu' if row['entrees'].get('mail_key') else (ORIGINES.get(row['origine'], '') or 'instruction').lower()
    ajouter('demande', 'fait', 'Demande enregistrée (%s)%s.' % (source, (' : « %s »' % row['instruction'][:120]) if row['instruction'] else ''))
    ajouter('mission', 'fait' if row['etat'] in ('a_valider', 'validee') else 'en_cours', ETATS_MISSION.get(row['etat'], row['etat']) + ' — ' + m['libelle'] + '.')
    # documents
    attendus = [x for x in m['livrables'] if x['indispensable'] and _livrable_attendu(m, row, x['id'])]
    prets = [x for x in attendus if (row['livrables'].get(x['id']) or {}).get('etat') == 'pret']
    ajouter('documents', 'fait' if attendus and len(prets) == len(attendus) else ('en_cours' if prets else 'a_faire'),
            '%d travail(aux) indispensable(s) prêt(s) sur %d.' % (len(prets), len(attendus)))
    # transmission : brouillon déposé (jamais envoyé) ou remise déclarée
    brouillon = next((l for l in row['livrables'].values() if l.get('etat') == 'pret' and (l.get('preuve') or {}).get('message_id')), None)
    remise = row['livrables'].get('version_remise') or {}
    if brouillon:
        ajouter('transmission', 'fait', 'Brouillon déposé dans vos Brouillons pour %s : rien n’est envoyé par AxiorHub.' % ((brouillon.get('preuve') or {}).get('destinataire') or 'le client'))
    elif remise.get('remis'):
        ajouter('transmission', 'fait', 'Remise déclarée%s.' % ((' — preuve : ' + remise['remis']['preuve']) if remise['remis'].get('preuve') else ''))
    else:
        ajouter('transmission', 'a_faire', 'Rien n’est encore transmis.')
    # version remise conservée
    a_remise = any(x['action'] == 'remise.version' for x in m['etapes'])
    if remise.get('sha256'):
        reg = (remise.get('remis') or {}).get('registre') or {}
        ajouter('remise', 'fait', 'Version remise conservée telle quelle (empreinte %s)%s.' % (remise['sha256'][:12], (' ; registre des remises du dossier : %s' % reg.get('etat_libelle', reg.get('etat', ''))) if reg else ''),
                _lien_livrable(desk, remise, prefix)[0])
    else:
        ajouter('remise', 'a_faire' if a_remise else 'sans_objet', 'Déclarez la version remise depuis « Prochaine action ».' if a_remise else 'Cette mission ne remet pas de version au client.')
    # accord d'honoraires
    accord = _accord(desk, mid)
    montant = _montant_mission(m, row)
    if accord is None:
        if montant:
            ajouter('accord', 'a_faire', 'Aucun accord au registre de facturation : honoraires retenus dans la mission %s.' % (_euros_txt(montant) + ' HT' if finances else ''), '',
                    'accord')
        else:
            ajouter('accord', 'a_faire', 'Aucun accord d’honoraires au registre de facturation pour ce dossier.', '/facturation?vue=documents&q=' + mid)
    else:
        doc = accord['document']
        href = '/facturation?document=' + doc['id']
        texte = '%s %s — %s%s.' % ('Lettre de mission' if doc['kind'] == 'lettre_mission' else 'Convention', accord['numero'] or '(brouillon)', accord['libelle'],
                                   (', %s HT' % _euros_txt(accord['montant_ht_cents'])) if finances and accord.get('montant_ht_cents') else '')
        if accord['etat'] == 'signee':
            ajouter('accord', 'fait', texte + ' Signée (preuve : %s).' % accord['preuve'][:120], href)
        elif doc['state'] in ('approuve', 'envoye', 'en_signature'):
            ajouter('accord', 'en_cours', texte + ' Signature à enregistrer avec sa preuve.', href, 'signature', 'Preuve de la signature (document signé, courriel d’accord)')
        else:
            try:
                bloquants = F._report(desk, doc)['bloquants']   # noqa: SLF001 — mêmes contrôles que l'écran, en lecture seule
            except (Stop, sqlite3.Error, KeyError, TypeError, ValueError):
                bloquants = []
            if bloquants:
                ajouter('accord', 'en_cours', texte + ' À compléter dans Honoraires et facturation — %s.' % bloquants[0].rstrip('.'), href)
            else:
                ajouter('accord', 'en_cours', texte + ' Complet : à approuver.', href, 'accord' if montant else None, libelle_action='Approuver l’accord d’honoraires')
    # facturation selon l'accord et les diligences
    jalon = _jalon_de_la_mission(desk, row)
    dil = _lignes(desk, "SELECT statut, minutes FROM prefact_diligences56109 WHERE source_id=? OR source_id=?", ('mm120:' + row['id'], row['id']))
    dil_txt = (' Diligence de la mission : %s.' % GESTION_DILIGENCE.get(dil[0]['statut'], dil[0]['statut'])) if dil else ''
    facture = _facture_du_jalon(desk, jalon['id']) if jalon else None
    if not jalon:
        base = montant or (accord or {}).get('montant_ht_cents')
        ajouter('facturation', 'a_faire', 'Aucun forfait inscrit pour ce dossier.' + dil_txt, '', 'jalon' if base else None)
    elif facture is None and jalon['etat'] == 'prevu':
        ajouter('facturation', 'a_faire', 'Forfait « %s »%s prévu : il devient facturable sur votre décision.%s' % (
            jalon['libelle'], (' de %s HT' % _euros_txt(jalon['montant_ht_cents'])) if finances else '', dil_txt), '', 'jalon_atteint')
    elif facture is None:
        ajouter('facturation', 'a_faire', 'Forfait facturable : préparez la facture (brouillon, rien n’est émis).' + dil_txt, '', 'facture')
    elif facture['state'] in ('brouillon', 'a_controler', 'approuve'):
        ajouter('facturation', 'en_cours', 'Facture en brouillon : à approuver puis émettre dans Honoraires et facturation (acte de l’avocat).' + dil_txt,
                '/facturation?document=' + facture['id'])
    else:
        ajouter('facturation', 'fait', 'Facture %s émise.%s' % (facture['number'] or '', dil_txt), '/facturation?document=' + facture['id'])
    # règlement
    if facture and facture['number']:
        try:
            reste_du = int(F.invoice_balance(desk, facture['id']))
        except (Stop, sqlite3.Error, KeyError, TypeError, ValueError):
            reste_du = None
        if facture['payment_state'] == 'reglee' or reste_du == 0:
            ajouter('reglement', 'fait', 'Facture %s réglée.' % facture['number'], '/facturation?document=' + facture['id'])
        else:
            ajouter('reglement', 'a_faire', 'Facture %s %s%s : le règlement s’enregistre dans Honoraires et facturation.' % (
                facture['number'], F.PAYMENT_STATES.get(facture['payment_state'] or 'impayee', 'non réglée').lower(),
                (' (reste dû %s TTC)' % _euros_txt(reste_du)) if finances and reste_du else ''), '/facturation?document=' + facture['id'])
    else:
        ajouter('reglement', 'a_faire' if jalon or accord else 'sans_objet', 'Aucune facture émise : rien à encaisser pour l’instant.')
    # engagements restants
    engagements = engagements_restants(desk, row, m, accord, finances)
    ajouter('engagements', 'a_faire' if engagements else 'fait', ('%d engagement(s) à suivre.' % len(engagements)) if engagements else 'Aucun engagement restant.')
    return {'etapes': etapes, 'geste': geste, 'engagements': engagements, 'note': 'Émission et encaissement restent vos actes, dans Honoraires et facturation.'}


GESTION_DILIGENCE = {'a_completer': 'durée à compléter', 'estimation_a_confirmer': 'estimation à confirmer', 'a_valider': 'à valider', 'valide': 'validée',
                     'chevauchement_a_verifier': 'chevauchement à vérifier', 'ecarte': 'écartée', 'fusionnee': 'fusionnée', 'deja_saisie': 'déjà saisie'}


def engagements_restants(desk, row, m, accord=None, finances=False):
    """Ce qui reste dû ou à faire, lu dans les registres : forfait restant à facturer, factures non réglées, forfaits prévus, diligences sans
    durée, prochaine action et dates à vérifier de la mission. Une liste de phrases, la plus engageante d'abord."""
    mid = row['dossier']
    out = []
    if accord and accord.get('montant_ht_cents'):
        facture_ht = sum(r['ht'] or 0 for r in _lignes(desk, "SELECT json_extract(snapshot_json,'$.totaux.ht_cents') AS ht FROM b53_documents WHERE matter=? AND kind='facture' "
                                                                 "AND number IS NOT NULL AND state NOT IN ('abandonne')", (str(mid),)))
        reste = accord['montant_ht_cents'] - facture_ht
        if reste > 0:
            out.append('Reste à facturer sur l’accord%s.' % ((' : %s HT' % _euros_txt(reste)) if finances else ''))
    for f in _lignes(desk, "SELECT id, number, payment_state FROM b53_documents WHERE matter=? AND kind='facture' AND number IS NOT NULL "
                           "AND COALESCE(payment_state,'') <> 'reglee'", (str(mid),)):
        out.append('Facture %s non réglée.' % f['number'])
    for j in _jalons(desk, mid):
        if j['etat'] == 'prevu':
            out.append('Forfait prévu à rendre facturable : %s.' % j['libelle'])
    n = len(_lignes(desk, "SELECT 1 FROM prefact_diligences56109 WHERE matter=? AND statut IN ('a_completer','estimation_a_confirmer','a_valider')", (str(mid),)))
    if n:
        out.append('%d diligence(s) de préfacturation à compléter ou valider.' % n)
    p = row['prochaine'] or {}
    if p.get('suivi'):
        out.append('%s%s.' % (p['suivi'], (' — le %s' % p['echeance_fr']) if p.get('echeance_fr') else ''))
    if (row['livrables'].get('dates') or {}).get('etat') == 'pret':
        out.append('Dates relevées à vérifier dans Contentieux › Délais (rien n’est inscrit d’office).')
    return out


def gestion(desk, owner, role, ident, action, data=None):
    """Un geste de la suite de la mission, par les services existants (``facturation5653``, ``honoraires5697``) ; clés dérivées de la mission :
    un geste rejoué ne crée rien de plus. Rien n'est émis, envoyé ni encaissé ici."""
    from . import facturation5653 as F, honoraires5697 as HON
    data = data or {}
    if action not in GESTES_GESTION:
        raise Stop('geste_gestion_inconnu')
    row = _acces(desk, owner, role, ident)
    m = modele(row['modele'])
    mid = row['dossier']
    acteur = (owner, role)
    detail = {}
    if action == 'accord':
        montant = _montant_mission(m, row)
        if not montant:
            raise Stop('montant_accord_inconnu')
        v = _plan(m, row)['valeurs']
        objet = str(v.get('objet_mission') or v.get('type_document') or m['libelle'])[:300]
        pdf = row['livrables'].get('lettre_pdf') or {}
        d = F.prepare(desk, owner, role, 'lettre_mission', mid, {
            'mission': objet, 'perimetre_inclus': str(v.get('perimetre') or '')[:3900],
            'livrables': ('Lettre de mission préparée par la mission guidée : %s (empreinte %s)' % (pdf.get('chemin', ''), pdf.get('sha256', '')[:16])) if pdf else '',
            'lignes': [{'nature': 'honoraires', 'libelle': ('Honoraires forfaitaires — %s' % objet)[:200], 'quantite': '1', 'unite': 'forfait', 'prix_unitaire_ht_cents': montant}]},
            ('mm120-%s-accord' % row['id'])[:80])
        if d['state'] in ('brouillon', 'a_controler'):
            # ce que la mission sait déjà (prix calculé par le serveur, objet) ; le reste de la lettre du registre reste à l'avocat (jamais inventé)
            t = d['snapshot']['totaux']
            textes = {'mode_et_montant_honoraires': 'Forfait de %s HT : %s.' % (_euros_txt(t['ht_cents']), objet[:200]), 'objectif_client': objet}
            if (d['snapshot'].get('fiscal') or {}).get('regime') == 'normal':
                textes['mentions_tva_et_ttc'] = 'TVA %s ; total %s TTC.' % (_euros_txt(t['tva_cents']), _euros_txt(t['ttc_cents']))
            if any((d['snapshot'].get('textes') or {}).get(k) != val for k, val in textes.items()):
                d = F.update(desk, owner, role, d['id'], {'textes': textes}, d['version'])
            try:
                d = F.approve(desk, owner, role, d['id'], d['version'])
            except Stop as ex:
                detail['a_completer'] = str(ex).split(':')[0]
        detail.update(document=d['id'], etat=d['state'])
    elif action == 'signature':
        preuve = str(data.get('preuve') or '').strip()[:300]
        if len(preuve) < 3:
            raise Stop('preuve_signature_requise')
        accord = _accord(desk, mid)
        if not accord or accord['document']['state'] not in ('approuve', 'envoye', 'en_signature', 'signe'):
            raise Stop('accord_absent')
        if accord['etat'] != 'signee':
            F.mark_engagement(desk, owner, role, accord['id'], 'signe', accord['document']['version'], preuve)
        detail.update(document=accord['id'])
    elif action == 'jalon':
        accord = _accord(desk, mid)
        montant = _montant_mission(m, row) or (accord or {}).get('montant_ht_cents')
        if not montant:
            raise Stop('montant_accord_inconnu')
        j = HON.ajouter_jalon(desk, acteur, mid, {'cle': ('mm120-%s-jalon' % row['id'])[:80], 'montant_ht': '%d.%02d' % divmod(montant, 100),
                                                   'libelle': ('Forfait — %s' % m['libelle'])[:200]})
        detail.update(jalon=j['id'])
    elif action == 'jalon_atteint':
        j = _jalon_de_la_mission(desk, row)
        if not j or j['etat'] not in ('prevu', 'facturable'):
            raise Stop('jalon_absent')
        if j['etat'] == 'prevu':
            j = HON.jalon_atteint(desk, acteur, j['id'], j['revision'])
        detail.update(jalon=j['id'])
    else:
        j = _jalon_de_la_mission(desk, row)
        if not j or j['etat'] != 'facturable':
            raise Stop('jalon_absent')
        deja = _facture_du_jalon(desk, j['id'])
        if deja is None:
            cle = 'mm120-' + _sha(row['id'] + '|facture|' + j['id'])[:32]
            deja = HON.preparer_brouillon(desk, acteur, mid, {'cle': cle, 'elements': [j['id']]})
        detail.update(facture=deja['id'])
    _journal(desk, row['id'], '', 'gestion:' + action, detail, owner)
    desk.db.commit()
    return carte_mission(desk, PREFIXE_ID + row['id'], owner, role)


# ======================================================================================== 5.6.122 : cartes créées par le cabinet
# « + Nouvelle carte » (Produire › Rédiger, dans chaque catégorie) : un modèle de mission du cabinet (``methodes56120.creer_carte`` : même table,
# même relecture par un avocat ayant le droit « Valider un modèle », statut « expérimental » imposé) dont l'identifiant commence par ``carte_``.
# Deux étapes : la note de travail (code seul : instructions du cabinet et réponses, écrite dans le dossier) puis la rédaction demandée à l'IA
# (mission d'assistance existante ``missions567`` : résultat à valider, rien n'est envoyé ; IA en pause : l'étape attend la reprise).
PREFIXE_CARTE = 'carte_'
NOTE_CARTE = 'Carte du cabinet : la mission se fait dans un dossier ; le résultat est à valider, rien n’est envoyé.'


def est_carte_cabinet(ident):
    return str(ident or '').startswith(PREFIXE_CARTE)


def cartes_cabinet(desk, famille, droit=None):
    """Cartes créées par le cabinet pour une catégorie de Produire (modèles relus et actifs déclarés au registre)."""
    _cabinet(desk)
    return [x for x in catalogue(droit) if est_carte_cabinet(x['id']) and x['famille'] == famille]


def _reponses_texte(ctx):
    lignes = []
    for c in ctx.modele['questionnaire']['champs']:
        v = ctx.valeur(c['id'])
        lignes.append('- %s : %s' % (c['libelle'], '' if v in (None, '') else str(v)[:2000]))
    return lignes


@action('consigne.note', distante=True, libelle='Note de travail : instructions du cabinet et réponses')
def a_consigne_note(ctx):
    """Note de travail en Markdown (code seul) : titre de la carte, instructions du cabinet, réponses retenues. Aucune valeur inventée."""
    m = ctx.modele
    lignes = ['# %s' % m['libelle'], '', m['objectif'], '', '## Instructions du cabinet', '', str(ctx.parametres.get('instructions') or '').strip(), '',
              '## Réponses', ''] + _reponses_texte(ctx) + ['', NOTE]
    md = '\n'.join(lignes).encode('utf-8')
    titre = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', m['libelle']).strip()[:100] or 'Carte du cabinet'
    f = _ecrire_livrable(ctx, 'Note de travail - %s - %s.md' % (titre, ctx.ident[:8]), md, 'text/markdown', 'note', 'Note de travail — ' + m['libelle'],
                         'consigne:' + _sha(md)[:12])
    return {'etat': 'fait', 'recus': {'questions': len(m['questionnaire']['champs'])},
            'livrables': {ctx.parametres.get('livrable', 'note_travail'): {'etat': 'pret', 'libelle': 'Note de travail (instructions et réponses)',
                                                                          'etape': ctx.etape['id'], **f, 'apercu': md.decode('utf-8')[:400]}},
            'message': 'Note de travail préparée : instructions du cabinet et réponses.'}


@action('consigne.redaction', libelle='Rédaction demandée à l’IA (résultat à valider)')
def a_consigne_redaction(ctx):
    """Rédaction en arrière-plan par la mission d'assistance existante (``missions567``), une seule fois par jeu de réponses : instruction =
    instructions du cabinet + réponses. Le résultat se valide dans Missions ; rien n'est envoyé. Échec : étape bloquée, message lisible."""
    from . import missions567
    instruction = '\n'.join(['Rédiger « %s » selon les instructions du cabinet.' % ctx.modele['libelle'], '', 'Instructions du cabinet :',
                             str(ctx.parametres.get('instructions') or '').strip(), '', 'Réponses de l’avocat :'] + _reponses_texte(ctx))[:8000]
    cle = 'mm120c-' + _sha(ctx.ident + '|' + instruction)[:32]
    if ctx.recus.get('cle') == cle and ctx.recus.get('mission_ia'):
        return {'etat': 'fait', 'recus': ctx.recus, 'message': 'Rédaction déjà demandée à l’IA : résultat à valider dans Missions.'}
    proprietaire = missions567.owner_for(ctx.owner)
    mission = missions567.create(ctx.desk, {'instruction': instruction, 'matter': ctx.row['dossier'], 'intent': 'question', 'autonomy': 'suggest',
                                            'request_key': cle, 'context': {'page': '/production'}}, proprietaire)
    if mission.get('state') != 'decision':
        try:
            missions567.control(ctx.desk, {'id': mission['id'], 'action': 'resume'}, proprietaire)
        except Stop as ex:
            if str(ex) != 'preparation_suspendue':
                raise
    return {'etat': 'fait', 'recus': {'mission_ia': str(mission['id']), 'cle': cle},
            'message': 'Rédaction demandée à l’IA : le résultat sera à valider dans Missions (rien n’est envoyé).'}


def carte_cabinet_html(x, dossier=''):
    """Carte d'une catégorie de Produire pour un modèle créé par le cabinet : même bouton « Commencer » que les missions guidées."""
    return ('<li class="p120-carte mm120-carte p122-carte-cabinet" data-carte="mm-%s" data-parcours="modele_mission" data-dossier-requis="1" data-mots="%s">'
            '<h4 id="mm120-c-%s">%s</h4><p class="p120-obtenu">%s</p><p class="p120-meta"><span class="p120-badge">Carte du cabinet</span></p>'
            '<p class="p120-requis" data-p120-requis hidden>Cette carte se rédige dans un dossier : choisissez-le ou créez-le en haut de la page.</p>'
            '<div class="p120-action"><button type="button" class="ax-btn p120-commencer" data-mm120-lancer="%s" data-dossier="%s" aria-describedby="mm120-c-%s">'
            'Commencer</button></div></li>') % (
        e(x['id'], quote=True), e(fold(' '.join((x['libelle'], x['objectif'], 'carte du cabinet'))), quote=True), e(x['id'], quote=True), e(x['libelle']),
        e(x['resultat'] or x['objectif']), e(x['id'], quote=True), e(dossier, quote=True), e(x['id'], quote=True))


# ======================================================================================== routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return False
    route = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return route in ROUTES_GET and role in ROLES
    if method == 'POST':
        return route in ROUTES_POST and (role in VALIDEURS if route == 'valider' else role in ROLES)
    return False


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    _cabinet(desk)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if str(name).split('?', 1)[0].startswith(PREFIXE) and str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
                       in ROUTES_GET + ROUTES_POST else 'route_inconnue')
        route = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if method in ('GET', 'HEAD'):
            if route == 'modeles':
                return _out({'modeles': catalogue()})
            return _out(carte_mission(desk, str((args or {}).get('id') or ''), owner, role, prefix))
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > MAX_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        ident = str(data.get('id') or '')
        if route == 'lancer':
            return _out(lancer(desk, owner, role, data))
        if route == 'repondre':
            return _out(repondre(desk, owner, role, ident, data.get('revision'), data.get('reponses'), str(data.get('cle') or '')))
        if route == 'avancer':
            return _out(avancer(desk, owner, role, ident, data.get('revision'), data.get('geste') if isinstance(data.get('geste'), dict) else None))
        if route == 'verifier':
            return _out(verifier(desk, owner, role, ident))
        if route == 'remise':
            preuve = str(data.get('preuve') or '')
            if len(preuve) > 500:
                raise Stop('preuve_trop_longue')
            row = _acces(desk, owner, role, ident)
            m = modele(row['modele'])
            etape = next((x['id'] for x in m['etapes'] if x['action'] == 'remise.version'), '')
            if not etape:
                raise Stop('etape_inconnue')
            return _out(avancer(desk, owner, role, ident, data.get('revision'), {etape: {'remise': True, 'preuve': preuve,
                                                                                        'destinataire': str(data.get('destinataire') or '')[:200]}}))
        if route == 'gestion':
            return _out(gestion(desk, owner, role, ident, str(data.get('action') or ''), data))
        return _out(valider(desk, owner, role, ident, str(data.get('empreinte') or ''), data.get('revision')))
    except sqlite3.OperationalError:
        return _out({'error': 'base_occupee', 'message': MESSAGES['base_occupee']}, '503 Service Unavailable')
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS_HTTP.get(code, '422 Unprocessable Entity'))


def statiques():
    return {'/static/v56120-modeles-mission.js': 'text/javascript', '/static/v56120-modeles-mission.css': 'text/css'}


# 5.6.120 (MM3) : les vingt modèles métier (droit français, expérimentaux) se déclarent au registre unique au chargement du moteur.
from . import modeles_metier56120  # noqa: E402,F401 — import placé après le registre, les actions et les trois parcours de base

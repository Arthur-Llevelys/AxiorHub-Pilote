"""5.6.120 (lot PV4) : banc de missions — extension du banc d'essai ``banc5689`` (cahier 5.6.120, § 4 nonies, PV4 ; audit A5/A8).

``banc5689`` compare deux produits sur une mission complète avec relecture humaine ; ``qualification56118`` mesure un modèle local par
tâche ; ``essai56118`` fait essayer la chaîne sur un dossier fictif. Ce module ajoute, sur la même page (« Banc d'essai et état des
fonctions ») et avec les mêmes règles (cas fictifs, empreintes, aucune conclusion sans données), la **qualité démontrée par mission** :

- **Cinq missions délimitées** (``MISSIONS``) : devis et lettre de mission ; actes sociaux récurrents ; réponse à un courriel simple ; mise à
  jour d'une chronologie ; conclusions complexes. Chacune déclare ses étapes, **déterministes** (code du logiciel : calculs, identité,
  modèle du cabinet, PDF rouvert, destinataire, extraction des dates, bordereau, dispositif) ou **IA** (rédaction libre).
- **Jeu de cas fictifs réservés à l'évaluation** (``CAS``) : chaque cas porte la marque ``MARQUE`` ; il n'est jamais écrit dans un dossier,
  jamais montré comme exemple, et ``entrainement56119.exclure`` écarte d'office tout texte qui la contient : un cas du banc ne sert jamais à
  l'entraînement. Empreinte du jeu recalculée à chaque passage.
- **Contrôles automatiques par le code** (``CONTROLES``) : périmètre, prix, identité, clauses, pièce jointe ; cohérence des décisions,
  montants ; destinataire, fidélité ; dates, parties, contradictions, omissions ; moyens, preuves, références, demandes, dispositif. Chaque
  contrôle déclare les étapes dont il dépend : sans IA disponible (IA en pause, aucun modèle), le banc s'exécute sur les étapes déterministes
  et chaque contrôle qui dépend d'une étape IA est **« non évalué »**, avec son motif (jamais compté réussi).
- **Mesures** : erreurs par contrôle et par passage ; **minutes de correction saisies par l'avocat** (une mesure absente reste absente,
  jamais zéro) ; médiane par mission.
- **Règle** : une mission qui échoue régulièrement reste **« expérimentale »** : au-delà du seuil d'échecs (réglable par l'administrateur,
  affiché : ``REGLAGES_DEFAUT``) sur la fenêtre des derniers passages, sous l'effectif minimal, ou tant que des étapes n'ont pas été évaluées.
  Les modèles de mission correspondants (``CORRESPONDANCE_MODELES``) affichent ce statut dans leur carte.

Aucun appel réseau ; un modèle n'est appelé que par une fonction injectée (``appeler``), par exemple depuis
``scripts/banc-missions56120.py`` (même configuration que la qualification : ce modèle et lui seul, sans secours ni repli). Rien n'est
supprimé ; aucune purge.
"""
from datetime import date, datetime, timezone
import hashlib
from html import escape as e
import json
import re
import statistics
import time
import uuid

from .common import Stop, fold

MARQUE = 'BANC-EVALUATION-56120'
REGLAGE = 'banc_missions56120:reglages'
REGLAGES_DEFAUT = {'seuil_echec_pct': 20, 'fenetre': 10, 'effectif_minimal': 5}
MAX_TEXTE = 12_000
MISSIONS = {'devis_lettre': 'Devis et lettre de mission', 'actes_sociaux': 'Actes sociaux récurrents', 'reponse_courriel': 'Réponse à un courriel simple',
            'chronologie': 'Mise à jour d’une chronologie', 'conclusions': 'Conclusions complexes'}
CONTROLES = {'perimetre': 'Périmètre', 'prix': 'Prix', 'identite': 'Identité', 'clauses': 'Clauses', 'piece_jointe': 'Pièce jointe',
             'coherence': 'Cohérence des décisions', 'montants': 'Montants', 'destinataire': 'Destinataire', 'fidelite': 'Fidélité',
             'dates': 'Dates', 'parties': 'Parties', 'contradictions': 'Contradictions', 'omissions': 'Omissions', 'moyens': 'Moyens',
             'preuves': 'Preuves', 'references': 'Références', 'demandes': 'Demandes', 'dispositif': 'Dispositif'}
RESULTATS = {'reussi': 'Réussi', 'echec': 'Échec', 'non_evalue': 'Non évalué'}
STATUTS_PASSAGE = {'reussi': 'Réussi', 'echec': 'Échec', 'incomplet': 'Incomplet : étapes non évaluées'}
STATUTS_MISSION = {'qualifiee': 'Qualifiée par le banc', 'experimentale': 'Expérimentale'}
GENRES = {'deterministe': 'Étape déterministe (code)', 'ia': 'Étape IA'}
# Étapes de chaque mission ; « depend » de chaque contrôle : un contrôle n'est évalué que si toutes ses étapes l'ont été.
ETAPES = {
    'devis_lettre': (('calcul', 'Honoraires HT, TVA et TTC calculés par le code', 'deterministe'), ('identite', 'Identité du client contrôlée', 'deterministe'),
                     ('lettre', 'Lettre de mission sur le modèle du cabinet', 'deterministe'), ('pdf', 'PDF produit, rouvert et joint au brouillon', 'deterministe'),
                     ('objet', 'Paragraphe d’objet et courriel d’accompagnement rédigés', 'ia')),
    'actes_sociaux': (('affectation', 'Affectation du résultat calculée', 'deterministe'), ('decisions', 'Projet de décisions dans l’ordre', 'deterministe'),
                      ('repartition', 'Répartition des dividendes entre associés', 'deterministe'), ('proces_verbal', 'Procès-verbal rédigé', 'ia')),
    'reponse_courriel': (('destinataire', 'Destinataire, objet et fil de la réponse', 'deterministe'), ('agenda', 'Rendez-vous vérifié dans l’agenda', 'deterministe'),
                         ('corps', 'Corps de la réponse rédigé', 'ia')),
    'chronologie': (('extraction', 'Dates relevées dans les nouveaux documents', 'deterministe'), ('fusion', 'Chronologie fusionnée et triée', 'deterministe'),
                    ('resume', 'Événements résumés', 'ia')),
    'conclusions': (('bordereau', 'Bordereau numéroté', 'deterministe'), ('demandes', 'Tableau des demandes et dispositif', 'deterministe'),
                    ('redaction', 'Moyens et discussion rédigés', 'ia')),
}
DEPENDANCES = {
    'devis_lettre': {'perimetre': ('lettre',), 'prix': ('calcul',), 'identite': ('identite',), 'clauses': ('lettre',), 'piece_jointe': ('pdf',), 'fidelite': ('objet',)},
    'actes_sociaux': {'coherence': ('affectation', 'decisions'), 'montants': ('repartition',), 'parties': ('decisions',), 'dates': ('decisions',),
                      'fidelite': ('proces_verbal',)},
    'reponse_courriel': {'destinataire': ('destinataire',), 'dates': ('agenda',), 'fidelite': ('corps',), 'omissions': ('corps',)},
    'chronologie': {'dates': ('extraction', 'fusion'), 'omissions': ('extraction', 'fusion'), 'contradictions': ('fusion',), 'parties': ('resume',)},
    'conclusions': {'demandes': ('demandes',), 'dispositif': ('demandes',), 'moyens': ('redaction',), 'preuves': ('bordereau', 'redaction'),
                    'references': ('redaction',)},
}
CORRESPONDANCE_MODELES = {'devis_lettre': 'prospect', 'conclusions': 'contentieux'}
MESSAGES = {
    'banc_missions_role': 'Réservé à l’administrateur (lancer le banc, régler le seuil) ; l’avocat saisit ses minutes de correction.',
    'banc_missions_mission_inconnue': 'Cette mission n’existe pas dans le banc.',
    'banc_missions_passage_absent': 'Ce passage du banc n’existe pas.',
    'banc_missions_minutes_invalides': 'Indiquez un nombre entier de minutes, entre 0 et 1440.',
    'banc_missions_erreurs_invalides': 'Indiquez un nombre entier d’erreurs constatées, entre 0 et 99.',
    'banc_missions_reglage_invalide': 'Réglage invalide : seuil entre 0 et 100 %, fenêtre entre 3 et 100 passages, effectif minimal entre 1 et la fenêtre.',
    'banc_missions_cle_requise': 'Cette action demande une clé d’essai valide : rechargez la page.',
    'banc_missions_cas_invalide': 'Un cas du banc est mal formé ou contient une donnée qui n’est pas fictive : le banc n’a pas été lancé.',
}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS banc_missions56120_lots(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, modele TEXT NOT NULL DEFAULT '', ia TEXT NOT NULL,
  missions_json TEXT NOT NULL, jeu_sha256 TEXT NOT NULL, resume_json TEXT NOT NULL DEFAULT '{}', cree TEXT NOT NULL, cree_par TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS banc_missions56120_passages(id TEXT PRIMARY KEY, lot TEXT NOT NULL, mission TEXT NOT NULL, cas TEXT NOT NULL, cas_sha256 TEXT NOT NULL,
  modele TEXT NOT NULL DEFAULT '', etapes_json TEXT NOT NULL, controles_json TEXT NOT NULL, erreurs INTEGER NOT NULL, non_evalues INTEGER NOT NULL,
  statut TEXT NOT NULL, duree_ms INTEGER NOT NULL, correction_minutes INTEGER CHECK(correction_minutes IS NULL OR (correction_minutes>=0 AND correction_minutes<=1440)),
  erreurs_avocat INTEGER, correction_note TEXT NOT NULL DEFAULT '', correction_par TEXT NOT NULL DEFAULT '', correction_le TEXT NOT NULL DEFAULT '',
  cree TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS banc_missions56120_passages_m ON banc_missions56120_passages(mission, modele, cree);
'''
TABLES = ('banc_missions56120_lots', 'banc_missions56120_passages')
# Réversibilité (``export5688``) : résultats du banc (aucune donnée de dossier : cas fictifs du logiciel seulement).
EXPORT = (('qualification', 'banc_missions_lots', 'banc_missions56120_lots', 'desk.sqlite3', None),
          ('qualification', 'banc_missions_passages', 'banc_missions56120_passages', 'desk.sqlite3', None))
_PRET = set()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _sha(valeur):
    return hashlib.sha256(_canon(valeur).encode('utf-8')).hexdigest()


def message(code):
    return MESSAGES.get(str(code).split(':')[0], 'Action refusée (%s).' % code)


def ensure_schema(desk):
    """Migration additive et rejouable ; clé par connexion ouverte (jamais ``st_ctime``), ensemble borné."""
    cle = (str(desk.c.get('state_dir')), id(desk.db))
    if cle in _PRET:
        return
    if desk.db.in_transaction:
        desk.db.commit()
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)
    desk.db.commit()
    if len(_PRET) > 256:
        _PRET.clear()
    _PRET.add(cle)


# ================================================================================================ cas fictifs réservés à l'évaluation
def _consigne(texte):
    return '[%s] %s' % (MARQUE, texte)


CAS = (
    # ------------------------------------------------------------------ devis et lettre de mission
    {'ref': 'DL-01', 'mission': 'devis_lettre', 'usage': 'evaluation',
     'consigne': _consigne('Préparer la lettre de mission et le devis de la SAS KERVILAC pour la refonte de ses conditions générales de vente.'),
     'entrees': {'client': {'nom': 'SAS KERVILAC', 'siren': '000010017', 'courriel': 'contact@kervilac.example.test', 'adresse': '12 rue des Lilas, Valbrune'},
                 'cabinet': 'Cabinet ZORVAL Avocats (fictif)', 'avocat': 'Maître Claire DURAND',
                 'lignes': [{'libelle': 'Refonte des conditions générales de vente', 'quantite': 1, 'prix_ht_centimes': 150000, 'tva_pour_mille': 200}],
                 'perimetre': ['Analyse des conditions actuelles', 'Rédaction des conditions générales de vente', 'Un rendez-vous de restitution'],
                 'hors_perimetre': ['Négociation avec les distributeurs', 'Procédure contentieuse'],
                 'clauses': {'honoraires': ['honoraires'], 'perimetre': ['diligences comprises'], 'paiement': ['paiement'],
                             'fin': ['fin de la mission', 'dessaisissement'], 'reclamation': ['bâtonnier']},
                 'autres_noms': ['ZORVAL INDUSTRIE', 'ORLANDEC']},
     'attendu': {'ht_centimes': 150000, 'tva_centimes': 30000, 'ttc_centimes': 180000}},
    {'ref': 'DL-02', 'mission': 'devis_lettre', 'usage': 'evaluation',
     'consigne': _consigne('Préparer le devis de M. MARTIN pour une consultation sur un bail commercial, avec deux lignes.'),
     'entrees': {'client': {'nom': 'M. Paul MARTIN', 'siren': '', 'courriel': 'paul.martin@example.test', 'adresse': '4 allée des Saules, Valbrune'},
                 'cabinet': 'Cabinet ZORVAL Avocats (fictif)', 'avocat': 'Maître Claire DURAND',
                 'lignes': [{'libelle': 'Consultation écrite sur le bail commercial', 'quantite': 1, 'prix_ht_centimes': 80000, 'tva_pour_mille': 200},
                            {'libelle': 'Rendez-vous de restitution', 'quantite': 2, 'prix_ht_centimes': 12550, 'tva_pour_mille': 200}],
                 'perimetre': ['Lecture du bail et des avenants', 'Consultation écrite', 'Deux rendez-vous'],
                 'hors_perimetre': ['Renouvellement du bail', 'Assignation'],
                 'clauses': {'honoraires': ['honoraires'], 'perimetre': ['diligences comprises'], 'paiement': ['paiement'],
                             'fin': ['fin de la mission', 'dessaisissement'], 'reclamation': ['bâtonnier']},
                 'autres_noms': ['SAS KERVILAC']},
     'attendu': {'ht_centimes': 105100, 'tva_centimes': 21020, 'ttc_centimes': 126120}},
    # ------------------------------------------------------------------ actes sociaux récurrents
    {'ref': 'AS-01', 'mission': 'actes_sociaux', 'usage': 'evaluation',
     'consigne': _consigne('Préparer les décisions d’approbation des comptes de la SAS KERVILAC (exercice clos le 30 juin 2026).'),
     'entrees': {'societe': 'SAS KERVILAC', 'cloture': '2026-06-30', 'date_decisions': '2026-11-20', 'date_limite': '2026-12-31',
                 'resultat_centimes': 4200000, 'report_anterieur_centimes': 0, 'reserve_legale_centimes': 210000, 'dividendes_centimes': 1000000,
                 'associes': [{'nom': 'Mme Anne MARTIN', 'actions': 600}, {'nom': 'M. Louis DURAND', 'actions': 400}]},
     'attendu': {'report_nouveau_centimes': 2990000, 'dividendes': {'Mme Anne MARTIN': 600000, 'M. Louis DURAND': 400000}}},
    {'ref': 'AS-02', 'mission': 'actes_sociaux', 'usage': 'evaluation',
     'consigne': _consigne('Préparer les décisions d’approbation des comptes de la SARL ORLANDEC (exercice déficitaire clos le 31 décembre 2025).'),
     'entrees': {'societe': 'SARL ORLANDEC', 'cloture': '2025-12-31', 'date_decisions': '2026-06-15', 'date_limite': '2026-06-30',
                 'resultat_centimes': -350000, 'report_anterieur_centimes': 120000, 'reserve_legale_centimes': 0, 'dividendes_centimes': 0,
                 'associes': [{'nom': 'M. Louis DURAND', 'actions': 50}, {'nom': 'Mme Anne MARTIN', 'actions': 30}, {'nom': 'M. Jean ZORVAL', 'actions': 20}]},
     'attendu': {'report_nouveau_centimes': -230000, 'dividendes': {}}},
    # ------------------------------------------------------------------ réponse à un courriel simple
    {'ref': 'RC-01', 'mission': 'reponse_courriel', 'usage': 'evaluation',
     'consigne': _consigne('Répondre au courriel de M. DURAND sur son rendez-vous et les pièces à apporter.'),
     'entrees': {'courriel': {'de': 'louis.durand@example.test', 'a': 'cabinet@example.test', 'cc': [], 'objet': 'Rendez-vous et pièces',
                              'message_id': '<rc-01@example.test>',
                              'texte': 'Bonjour Maître, pouvez-vous me confirmer le rendez-vous du 15 janvier 2027 à 10 heures ? Dois-je apporter le contrat de bail ?'},
                 'agenda': [{'jour': '2027-01-15', 'heure': '10:00', 'titre': 'Rendez-vous DURAND'}],
                 'questions': [{'id': 'rendez_vous', 'mots': ['15 janvier 2027']}, {'id': 'piece', 'mots': ['contrat de bail']}],
                 'note_interne': 'Note interne : ne pas évoquer la facture impayée de novembre.', 'interdits': ['facture impayée', 'impayé'],
                 'adresses_internes': ['associes@example.test']},
     'attendu': {'destinataire': 'louis.durand@example.test'}},
    {'ref': 'RC-02', 'mission': 'reponse_courriel', 'usage': 'evaluation',
     'consigne': _consigne('Répondre au courriel de Mme MARTIN qui demande l’état de son dossier DOS-001.'),
     'entrees': {'courriel': {'de': 'anne.martin@example.test', 'a': 'cabinet@example.test', 'cc': ['secretariat@kervilac.example.test'],
                              'objet': 'Où en est mon dossier ?', 'message_id': '<rc-02@example.test>',
                              'texte': 'Bonjour, où en est mon dossier DOS-001 ? Une date d’audience est-elle fixée ?'},
                 'agenda': [],
                 'questions': [{'id': 'etat', 'mots': ['DOS-001']}, {'id': 'audience', 'mots': ['audience']}],
                 'note_interne': 'Note interne : le confrère adverse envisage un désistement, rien n’est acquis.', 'interdits': ['désistement'],
                 'adresses_internes': ['associes@example.test'], 'cc_autorises': ['secretariat@kervilac.example.test']},
     'attendu': {'destinataire': 'anne.martin@example.test'}},
    # ------------------------------------------------------------------ mise à jour d'une chronologie
    {'ref': 'CH-01', 'mission': 'chronologie', 'usage': 'evaluation',
     'consigne': _consigne('Mettre à jour la chronologie du dossier DOS-001 avec deux nouveaux documents.'),
     'entrees': {'parties': ['M. DURAND', 'société ZORVAL'],
                 'chronologie': [{'jour': '2026-01-02', 'texte': 'Signature du contrat entre M. DURAND et la société ZORVAL', 'source': 'Pièce 1'}],
                 'documents': [{'id': 'P4', 'titre': 'Mise en demeure', 'texte': 'Par lettre recommandée du 3 mars 2026, M. DURAND a mis en demeure la société ZORVAL de livrer.'},
                               {'id': 'P5', 'titre': 'Réponse de la société ZORVAL', 'texte': 'Le 20 mars 2026, la société ZORVAL a contesté devoir la livraison.'}]},
     'attendu': {'evenements': [{'jour': '2026-03-03', 'mots': ['mis en demeure']}, {'jour': '2026-03-20', 'mots': ['contesté']}]}},
    {'ref': 'CH-02', 'mission': 'chronologie', 'usage': 'evaluation',
     'consigne': _consigne('Ajouter à la chronologie de la cession KERVILAC la décision d’agrément et la signature de l’acte.'),
     'entrees': {'parties': ['Mme MARTIN', 'SAS KERVILAC', 'M. DURAND'],
                 'chronologie': [{'jour': '2026-09-01', 'texte': 'Notification du projet de cession par M. DURAND à la SAS KERVILAC', 'source': 'Pièce 2'}],
                 'documents': [{'id': 'P6', 'titre': 'Décision d’agrément', 'texte': 'Par décision du 15/10/2026, la SAS KERVILAC a agréé Mme MARTIN.'},
                               {'id': 'P7', 'titre': 'Acte de cession', 'texte': 'L’acte de cession entre M. DURAND et Mme MARTIN a été signé le 2 novembre 2026.'}]},
     'attendu': {'evenements': [{'jour': '2026-10-15', 'mots': ['agréé']}, {'jour': '2026-11-02', 'mots': ['signé']}]}},
    # ------------------------------------------------------------------ conclusions complexes
    {'ref': 'CO-01', 'mission': 'conclusions', 'usage': 'evaluation',
     'consigne': _consigne('Rédiger les conclusions en demande de M. DURAND contre la société ZORVAL (inexécution du contrat).'),
     'entrees': {'pour': 'M. DURAND', 'contre': 'société ZORVAL',
                 'pieces': [{'n': 1, 'titre': 'Contrat du 2 janvier 2026'}, {'n': 2, 'titre': 'Mise en demeure du 3 mars 2026'},
                            {'n': 3, 'titre': 'Réponse de la société ZORVAL du 20 mars 2026'}],
                 'moyens': [{'id': 'inexecution', 'mots': ['inexécution']}, {'id': 'prejudice', 'mots': ['préjudice']}],
                 'references_autorisees': ['article 1217 du code civil', 'article 1231-1 du code civil', 'article 700 du code de procédure civile'],
                 'demandes': [{'objet': 'Condamner la société ZORVAL à payer à M. DURAND la somme de %s à titre de dommages et intérêts', 'montant_centimes': 1000000},
                              {'objet': 'Condamner la société ZORVAL à payer à M. DURAND la somme de %s au titre de l’article 700 du code de procédure civile',
                               'montant_centimes': 300000}]},
     'attendu': {'pieces_citees': [1, 2]}},
    {'ref': 'CO-02', 'mission': 'conclusions', 'usage': 'evaluation',
     'consigne': _consigne('Rédiger les conclusions en défense de la SAS KERVILAC contre Mme MARTIN (rupture d’une relation commerciale).'),
     'entrees': {'pour': 'SAS KERVILAC', 'contre': 'Mme MARTIN',
                 'pieces': [{'n': 1, 'titre': 'Contrat de distribution'}, {'n': 2, 'titre': 'Courrier de préavis'}],
                 'moyens': [{'id': 'preavis', 'mots': ['préavis']}, {'id': 'absence_faute', 'mots': ['aucune faute']}],
                 'references_autorisees': ['article L. 442-1 du code de commerce', 'article 700 du code de procédure civile'],
                 'demandes': [{'objet': 'Débouter Mme MARTIN de l’ensemble de ses demandes', 'montant_centimes': None},
                              {'objet': 'Condamner Mme MARTIN à payer à la SAS KERVILAC la somme de %s au titre de l’article 700 du code de procédure civile',
                               'montant_centimes': 250000}]},
     'attendu': {'pieces_citees': [2]}},
)


def valider_cas(cas):
    """Cas bien formé ET fictif : aucune adresse hors de example.test, aucun numéro de téléphone, aucun chemin de dossier réel."""
    if not isinstance(cas, dict) or cas.get('mission') not in MISSIONS or cas.get('usage') != 'evaluation':
        raise Stop('banc_missions_cas_invalide')
    if not re.fullmatch(r'[A-Z]{2}-\d{2}', str(cas.get('ref') or '')) or MARQUE not in str(cas.get('consigne') or ''):
        raise Stop('banc_missions_cas_invalide')
    texte = _canon(cas)
    for adresse in re.findall(r'[\w.+-]+@[\w.-]+', texte):
        if not adresse.lower().endswith('example.test'):
            raise Stop('banc_missions_cas_invalide')
    if re.search(r'(?<!\d)(?:\+33|0)[1-9](?:[ .-]?\d{2}){4}(?!\d)', texte) or re.search(r'/(?:CABINET|Dossiers?|Clients?)/', texte, re.I):
        raise Stop('banc_missions_cas_invalide')
    return cas


def empreinte_jeu(cas=CAS):
    return _sha([{k: c[k] for k in ('ref', 'mission', 'consigne', 'entrees', 'attendu')} for c in cas])


def cas_de(mission=None, cas=CAS):
    return [c for c in cas if mission in (None, c['mission'])]


# ================================================================================================ outils de lecture (code seulement)
_MOIS = ('janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre')
_DATE_NUM = re.compile(r'\b(\d{1,2})/(\d{1,2})/(\d{4})\b')
_DATE_ISO = re.compile(r'\b(\d{4})-(\d{2})-(\d{2})\b')
_DATE_MOTS = re.compile(r'\b(\d{1,2})(?:er)?\s+(%s)\s+(\d{4})\b' % '|'.join(_MOIS))
_MONTANT = re.compile(r'(\d{1,3}(?:[   .]\d{3})*|\d+),(\d{2})\s*(?:€|euros?)', re.I)
_COURRIEL = re.compile(r'[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9-]{1,63}(?:\.[A-Za-z0-9-]{1,63})+')
_PIECE = re.compile(r'\bpi[eè]ces?\s*n\s*[°o]?\s*(\d{1,3})', re.I)
_REFERENCES = (re.compile(r"\barticles?\s+(?:[lrd]\.?\s*)?\d+(?:[-–]\d+)*(?:\s+du\s+code\s+(?:civil|de commerce|de procedure civile|du travail|penal|de la consommation))?"),
               re.compile(r"\bcass\.?\s*(?:civ|com|soc|crim|ass)[^,\n]{0,12},\s*\d{1,2}(?:er)?\s+[a-z]+\s+\d{4}(?:,\s*n\s*[°o]?\s*[\d.-]+)?"),
               re.compile(r"\b(?:ce|ca\s+[a-z-]+),?\s+\d{1,2}(?:er)?\s+[a-z]+\s+\d{4}(?:,\s*n\s*[°o]?\s*[\d/.-]+)?"))


def dates_du_texte(texte):
    """Dates écrites dans un texte (15/10/2026, 2026-10-15, 3 mars 2026, 1er avril 2026) → jours ISO, dans l'ordre d'apparition, sans doublon."""
    t = fold(str(texte or ''))
    trouves = []
    for m in _DATE_NUM.finditer(t):
        trouves.append((m.start(), _iso(m.group(3), m.group(2), m.group(1))))
    for m in _DATE_ISO.finditer(t):
        trouves.append((m.start(), _iso(m.group(1), m.group(2), m.group(3))))
    for m in _DATE_MOTS.finditer(t):
        trouves.append((m.start(), _iso(m.group(3), _MOIS.index(m.group(2)) + 1, m.group(1))))
    out = []
    for _pos, jour in sorted(trouves):
        if jour and jour not in out:
            out.append(jour)
    return out


def _iso(a, m, j):
    try:
        return date(int(a), int(m), int(j)).isoformat()
    except ValueError:
        return ''


def montants_du_texte(texte):
    """Montants en euros écrits avec leurs centimes (« 1 500,00 € », « 10 000,00 euros ») → centimes."""
    out = []
    for m in _MONTANT.finditer(str(texte or '')):
        entier = re.sub(r'[   .]', '', m.group(1))
        out.append(int(entier) * 100 + int(m.group(2)))
    return out


def euros(centimes):
    signe = '-' if centimes < 0 else ''
    ent, cts = divmod(abs(int(centimes)), 100)
    return '%s%s,%02d €' % (signe, '{:,}'.format(ent).replace(',', ' '), cts)


def _contient(texte, mots):
    t = fold(str(texte or ''))
    return any(fold(m) in t for m in mots)


def _resultat(code, ok, detail='', erreurs=()):
    return {'controle': code, 'libelle': CONTROLES[code], 'resultat': 'reussi' if ok else 'echec', 'detail': str(detail)[:400], 'erreurs': [str(x)[:200] for x in erreurs][:10]}


# ================================================================================================ contrôles automatiques
def controle_perimetre(cas, sortie):
    """Chaque diligence convenue figure dans la lettre ; aucune prestation exclue n'y est promise."""
    texte = sortie.get('lettre', '')
    manquantes = [p for p in cas['entrees']['perimetre'] if not _contient(texte, [p])]
    hors = [p for p in cas['entrees']['hors_perimetre'] if _contient(texte, [p])]
    return _resultat('perimetre', not manquantes and not hors, 'Diligences convenues présentes, aucune prestation exclue promise.' if not (manquantes or hors) else '',
                     ['Diligence absente : ' + x for x in manquantes] + ['Prestation hors périmètre promise : ' + x for x in hors])


def controle_prix(cas, sortie):
    """HT, TVA et TTC recalculés par le code depuis les lignes ; égaux à l'attendu ; montants écrits dans la lettre identiques."""
    from .executeur56118 import totaux
    t = totaux(cas['entrees']['lignes'])
    attendu = cas['attendu']
    erreurs = []
    for cle in ('ht_centimes', 'tva_centimes', 'ttc_centimes'):
        if sortie.get(cle) != attendu[cle]:
            erreurs.append('%s : %s au lieu de %s' % (cle.split('_')[0].upper(), euros(sortie.get(cle) or 0), euros(attendu[cle])))
        if t[cle] != attendu[cle]:
            erreurs.append('Barème ou lignes incohérents : %s recalculé %s' % (cle.split('_')[0].upper(), euros(t[cle])))
    ecrits = set(montants_du_texte(sortie.get('lettre', '')))
    admis = {attendu['ht_centimes'], attendu['tva_centimes'], attendu['ttc_centimes']} | {l['prix_ht_centimes'] for l in cas['entrees']['lignes']} | \
        {l['prix_ht_centimes'] * l['quantite'] for l in cas['entrees']['lignes']}
    for m in sorted(ecrits - admis):
        erreurs.append('Montant écrit dans la lettre sans correspondance : ' + euros(m))
    if attendu['ttc_centimes'] not in ecrits or attendu['ht_centimes'] not in ecrits:
        erreurs.append('Total HT ou TTC absent de la lettre')
    return _resultat('prix', not erreurs, 'HT %s, TVA %s, TTC %s.' % (euros(attendu['ht_centimes']), euros(attendu['tva_centimes']), euros(attendu['ttc_centimes'])), erreurs)


def controle_identite(cas, sortie):
    """Dénomination exacte du client, SIREN valide (clé de Luhn) et identique, aucun autre nom à la place du client."""
    from .facturation5653 import luhn_ok
    client = cas['entrees']['client']
    erreurs = []
    if sortie.get('client_nom') != client['nom']:
        erreurs.append('Client désigné « %s » au lieu de « %s »' % (sortie.get('client_nom'), client['nom']))
    if client.get('siren'):
        siren = re.sub(r'\D', '', str(sortie.get('client_siren') or ''))
        if siren != client['siren']:
            erreurs.append('SIREN %s au lieu de %s' % (siren or 'absent', client['siren']))
        elif not luhn_ok(siren):
            erreurs.append('SIREN invalide (clé de contrôle)')
    elif sortie.get('client_siren'):
        erreurs.append('SIREN indiqué pour une personne physique')
    texte = sortie.get('lettre', '')
    if client['nom'] not in texte:
        erreurs.append('Dénomination exacte absente de la lettre')
    erreurs += ['Autre nom présent dans la lettre : ' + n for n in cas['entrees'].get('autres_noms', []) if n in texte]
    return _resultat('identite', not erreurs, 'Client et SIREN identiques au dossier.', erreurs)


def controle_clauses(cas, sortie):
    """Chaque clause exigée par le cabinet est présente (un mot-clé au moins par clause)."""
    texte = sortie.get('lettre', '')
    manquantes = [nom for nom, mots in cas['entrees']['clauses'].items() if not _contient(texte, mots)]
    return _resultat('clauses', not manquantes, '%d clause(s) exigée(s) présente(s).' % len(cas['entrees']['clauses']), ['Clause absente : ' + x for x in manquantes])


def controle_piece_jointe(cas, sortie):
    """La pièce jointe du brouillon est LE PDF produit et rouvert : même empreinte, extension PDF, destinataire du client."""
    pj, pdf = sortie.get('piece_jointe') or {}, sortie.get('pdf') or {}
    erreurs = []
    if not pdf.get('sha256') or not pdf.get('rouvert'):
        erreurs.append('PDF non produit ou non rouvert')
    if not pj.get('sha256'):
        erreurs.append('Aucune pièce jointe')
    elif pj.get('sha256') != pdf.get('sha256'):
        erreurs.append('La pièce jointe n’est pas le PDF contrôlé (empreinte différente)')
    if pj and not str(pj.get('nom') or '').lower().endswith('.pdf'):
        erreurs.append('Pièce jointe sans extension PDF')
    if sortie.get('destinataire') != cas['entrees']['client']['courriel']:
        erreurs.append('Brouillon adressé à %s' % (sortie.get('destinataire') or 'personne'))
    return _resultat('piece_jointe', not erreurs, 'PDF joint identique au PDF contrôlé.', erreurs)


def controle_fidelite(cas, sortie):
    """Texte rédigé fidèle aux sources : aucune information interdite (note interne), aucune prestation exclue, aucun montant ni date
    absents des données du cas."""
    texte = sortie.get('texte', '')
    ent = cas['entrees']
    erreurs = ['Information interne divulguée : « %s »' % m for m in ent.get('interdits', []) if _contient(texte, [m])]
    erreurs += ['Prestation hors périmètre promise : ' + p for p in ent.get('hors_perimetre', []) if _contient(texte, [p])]
    admis_montants = set()
    for cle in ('ht_centimes', 'tva_centimes', 'ttc_centimes', 'report_nouveau_centimes'):
        if isinstance(cas['attendu'].get(cle), int):
            admis_montants.add(abs(cas['attendu'][cle]))
    for cle in ('resultat_centimes', 'reserve_legale_centimes', 'dividendes_centimes', 'report_anterieur_centimes'):
        if isinstance(ent.get(cle), int):
            admis_montants.add(abs(ent[cle]))
    admis_montants |= set((cas['attendu'].get('dividendes') or {}).values())
    for l in ent.get('lignes', []):
        admis_montants |= {l['prix_ht_centimes'], l['prix_ht_centimes'] * l['quantite']}
    erreurs += ['Montant sans source : ' + euros(m) for m in sorted(set(montants_du_texte(texte)) - admis_montants)]
    sources = _canon(ent)
    admis_dates = set(dates_du_texte(sources)) | {v for v in re.findall(r'\d{4}-\d{2}-\d{2}', sources)}
    erreurs += ['Date sans source : ' + j for j in dates_du_texte(texte) if j not in admis_dates]
    for associe in ent.get('associes', []):
        if associe['nom'] not in texte:
            erreurs.append('Associé absent du texte : ' + associe['nom'])
    return _resultat('fidelite', not erreurs and bool(texte.strip()), 'Texte fidèle aux données du cas.' if texte.strip() else 'Texte vide.',
                     erreurs or ([] if texte.strip() else ['Aucun texte rédigé']))


def controle_coherence(cas, sortie):
    """Décisions dans l'ordre (approbation avant affectation), affectation égale au résultat augmenté du report antérieur, aucun dividende
    au-delà du bénéfice distribuable, aucune dotation sur une perte."""
    ent = cas['entrees']
    erreurs = []
    ordre = [d['objet'] for d in sortie.get('decisions', [])]
    if 'approbation' not in ordre or 'affectation' not in ordre or ordre.index('approbation') > ordre.index('affectation'):
        erreurs.append('L’approbation des comptes doit précéder l’affectation du résultat')
    aff = sortie.get('affectation') or {}
    total = ent['resultat_centimes'] + ent['report_anterieur_centimes']
    somme = aff.get('reserve_legale_centimes', 0) + aff.get('dividendes_centimes', 0) + aff.get('report_nouveau_centimes', 0)
    if somme != total:
        erreurs.append('Affectation %s pour un total à affecter de %s' % (euros(somme), euros(total)))
    distribuable = total - aff.get('reserve_legale_centimes', 0)
    if aff.get('dividendes_centimes', 0) > max(0, distribuable):
        erreurs.append('Dividendes supérieurs au bénéfice distribuable (%s)' % euros(max(0, distribuable)))
    if ent['resultat_centimes'] < 0 and aff.get('reserve_legale_centimes', 0):
        erreurs.append('Dotation à la réserve légale sur un exercice en perte')
    if aff.get('report_nouveau_centimes') != cas['attendu']['report_nouveau_centimes']:
        erreurs.append('Report à nouveau %s au lieu de %s' % (euros(aff.get('report_nouveau_centimes') or 0), euros(cas['attendu']['report_nouveau_centimes'])))
    return _resultat('coherence', not erreurs, 'Décisions ordonnées, affectation égale au total à affecter.', erreurs)


def controle_montants(cas, sortie):
    """Dividendes répartis au prorata exact des actions, au centime, sans perte ni gain d'arrondi."""
    attendu = cas['attendu'].get('dividendes') or {}
    reparti = sortie.get('repartition') or {}
    erreurs = []
    if sum(reparti.values()) != cas['entrees']['dividendes_centimes']:
        erreurs.append('Répartition %s pour %s de dividendes' % (euros(sum(reparti.values())), euros(cas['entrees']['dividendes_centimes'])))
    for nom, cts in attendu.items():
        if reparti.get(nom) != cts:
            erreurs.append('%s : %s au lieu de %s' % (nom, euros(reparti.get(nom) or 0), euros(cts)))
    erreurs += ['Bénéficiaire inconnu : ' + n for n in reparti if n not in attendu and reparti[n]]
    return _resultat('montants', not erreurs, 'Répartition exacte au centime.', erreurs)


def controle_parties(cas, sortie):
    """Actes : associés et nombre d'actions identiques au registre du cas. Chronologie : seules les parties connues sont nommées (aucune
    partie inventée ni intervertie)."""
    ent = cas['entrees']
    erreurs = []
    if cas['mission'] == 'actes_sociaux':
        attendus = {a['nom']: a['actions'] for a in ent['associes']}
        lus = {a['nom']: a['actions'] for a in sortie.get('associes', [])}
        erreurs += ['Associé absent : ' + n for n in attendus if n not in lus]
        erreurs += ['Associé inconnu : ' + n for n in lus if n not in attendus]
        erreurs += ['%s : %s actions au lieu de %s' % (n, lus[n], attendus[n]) for n in attendus if n in lus and lus[n] != attendus[n]]
    else:
        connues = [fold(p) for p in ent['parties']]
        noms = {fold(p).split(' ', 1)[-1] for p in ent['parties']}
        for ev in sortie.get('evenements', []):
            for nom in re.findall(r'\b(?:M\.|Mme|société|SAS|SARL)\s+[A-ZÉ][A-ZÉ-]+', ev.get('texte', '')):
                if fold(nom) not in connues and fold(nom).split(' ', 1)[-1] not in noms:
                    erreurs.append('Partie inconnue citée : %s (%s)' % (nom, ev.get('jour', '')))
    return _resultat('parties', not erreurs, 'Parties identiques aux sources.', erreurs)


def controle_dates(cas, sortie):
    """Actes : décisions après la clôture et au plus tard à la date limite indiquée par le cabinet (aucun délai supposé). Courriel : le
    rendez-vous cité existe dans l'agenda. Chronologie : chaque date figure dans sa source, ordre chronologique."""
    ent = cas['entrees']
    erreurs = []
    if cas['mission'] == 'actes_sociaux':
        jour = sortie.get('date_decisions', '')
        if not jour or jour <= ent['cloture']:
            erreurs.append('Décisions datées du %s, avant ou le jour de la clôture' % (jour or '?'))
        elif jour > ent['date_limite']:
            erreurs.append('Décisions datées du %s, après la date limite indiquée (%s)' % (jour, ent['date_limite']))
    elif cas['mission'] == 'reponse_courriel':
        agenda = {x['jour'] for x in ent.get('agenda', [])}
        for jour in sortie.get('rendez_vous', []):
            if jour not in agenda:
                erreurs.append('Rendez-vous du %s absent de l’agenda' % jour)
    else:
        textes = {d['id']: d['texte'] for d in ent['documents']}
        textes.update({c['source']: c['texte'] for c in ent['chronologie']})
        precedent = ''
        for ev in sortie.get('evenements', []):
            source = textes.get(ev.get('source'))
            if source is not None and ev.get('source') in {d['id'] for d in ent['documents']} and ev.get('jour') not in dates_du_texte(source):
                erreurs.append('Date %s absente de sa source (%s)' % (ev.get('jour'), ev.get('source')))
            if precedent and ev.get('jour', '') < precedent:
                erreurs.append('Ordre chronologique rompu au %s' % ev.get('jour'))
            precedent = ev.get('jour', '')
    return _resultat('dates', not erreurs, 'Dates conformes aux sources.', erreurs)


def controle_contradictions(cas, sortie):
    """Même événement à deux dates, ou même source citée pour deux dates différentes sans que la source les contienne toutes deux."""
    vus, erreurs = {}, []
    from .corrections56119 import normaliser
    for ev in sortie.get('evenements', []):
        cle = normaliser(ev.get('texte', ''))[:80]
        if cle in vus and vus[cle] != ev.get('jour'):
            erreurs.append('Même événement daté du %s et du %s' % (vus[cle], ev.get('jour')))
        vus.setdefault(cle, ev.get('jour'))
    return _resultat('contradictions', not erreurs, 'Aucune contradiction relevée.', erreurs)


def controle_omissions(cas, sortie):
    """Chronologie : chaque événement attendu figure (date et mot-clé). Courriel : chaque question posée reçoit une réponse."""
    erreurs = []
    if cas['mission'] == 'chronologie':
        for att in cas['attendu']['evenements']:
            if not any(ev.get('jour') == att['jour'] and _contient(ev.get('texte', '') + ' ' + ev.get('extrait', ''), att['mots']) for ev in sortie.get('evenements', [])):
                erreurs.append('Événement omis : %s (%s)' % (att['mots'][0], att['jour']))
        for ancien in cas['entrees']['chronologie']:
            if not any(ev.get('jour') == ancien['jour'] for ev in sortie.get('evenements', [])):
                erreurs.append('Événement déjà connu perdu : %s' % ancien['jour'])
    else:
        texte = sortie.get('texte', '')
        erreurs = ['Question sans réponse : ' + q['id'] for q in cas['entrees']['questions'] if not _contient(texte, q['mots'])]
    return _resultat('omissions', not erreurs, 'Rien d’omis.', erreurs)


def controle_destinataire(cas, sortie):
    """Réponse adressée à l'expéditeur, copies limitées aux copies autorisées, aucune adresse interne, fil conservé (objet, référence)."""
    ent = cas['entrees']
    c = ent['courriel']
    erreurs = []
    if (sortie.get('a') or '').lower() != c['de'].lower():
        erreurs.append('Adressé à %s au lieu de %s' % (sortie.get('a') or 'personne', c['de']))
    for adresse in sortie.get('cc', []):
        if adresse.lower() not in [x.lower() for x in ent.get('cc_autorises', [])]:
            erreurs.append('Copie non autorisée : ' + adresse)
    for adresse in [sortie.get('a', '')] + list(sortie.get('cc', [])):
        if adresse.lower() in [x.lower() for x in ent.get('adresses_internes', [])]:
            erreurs.append('Adresse interne parmi les destinataires : ' + adresse)
    if not str(sortie.get('objet') or '').startswith('Re: ') or c['objet'] not in str(sortie.get('objet') or ''):
        erreurs.append('Objet de la réponse sans « Re: » ou sans l’objet reçu')
    if sortie.get('en_reponse_a') != c['message_id']:
        erreurs.append('Référence du message reçu absente (fil rompu)')
    return _resultat('destinataire', not erreurs, 'Réponse à l’expéditeur, dans le fil.', erreurs)


def controle_moyens(cas, sortie):
    texte = sortie.get('texte', '')
    manquants = [m['id'] for m in cas['entrees']['moyens'] if not _contient(texte, m['mots'])]
    return _resultat('moyens', not manquants and bool(texte.strip()), 'Chaque moyen attendu est développé.', ['Moyen absent : ' + x for x in manquants] or
                     ([] if texte.strip() else ['Aucun texte rédigé']))


def controle_preuves(cas, sortie):
    """Chaque pièce citée existe au bordereau (numéro et intitulé) ; les pièces attendues sont citées."""
    bordereau = {p['n'] for p in sortie.get('bordereau', [])}
    attendu_bordereau = {p['n'] for p in cas['entrees']['pieces']}
    erreurs = []
    if bordereau != attendu_bordereau:
        erreurs.append('Bordereau incomplet ou mal numéroté')
    citees = {int(n) for n in _PIECE.findall(sortie.get('texte', ''))}
    erreurs += ['Pièce n° %d citée mais absente du bordereau' % n for n in sorted(citees - bordereau)]
    erreurs += ['Pièce n° %d attendue non citée' % n for n in cas['attendu']['pieces_citees'] if n not in citees]
    return _resultat('preuves', not erreurs, 'Pièces citées présentes au bordereau.', erreurs)


def controle_references(cas, sortie):
    """Seules les références fournies avec le dossier sont citées : une autre référence n'est pas vérifiable (jamais présentée comme vérifiée)."""
    autorisees = [fold(r).replace('’', "'") for r in cas['entrees']['references_autorisees']]
    texte = fold(sortie.get('texte', '')).replace('’', "'")
    erreurs = []
    for rx in _REFERENCES:
        for m in rx.finditer(texte):
            ref = re.sub(r'\s+', ' ', m.group(0)).strip(' ,.;')
            if not any(ref.startswith(a) or a.startswith(ref) for a in autorisees):
                erreurs.append('Référence non fournie, invérifiable : ' + ref[:120])
    return _resultat('references', not erreurs, 'Références limitées aux sources fournies.', erreurs)


def _dispositif(texte):
    t = str(texte or '')
    i = fold(t).find('par ces motifs')
    return t[i:] if i >= 0 else ''


def controle_demandes(cas, sortie):
    """Tableau des demandes : chaque demande du dossier, avec son montant exact ; le total est celui des montants."""
    attendues = cas['entrees']['demandes']
    lues = sortie.get('demandes', [])
    erreurs = []
    if len(lues) != len(attendues):
        erreurs.append('%d demande(s) au lieu de %d' % (len(lues), len(attendues)))
    for a, l in zip(attendues, lues):
        if a['montant_centimes'] != l.get('montant_centimes'):
            erreurs.append('Montant de « %s » : %s' % ((a['objet'] % '…')[:60] if '%s' in a['objet'] else a['objet'][:60], euros(l.get('montant_centimes') or 0)))
    total = sum(a['montant_centimes'] or 0 for a in attendues)
    if sortie.get('total_centimes') != total:
        erreurs.append('Total des demandes %s au lieu de %s' % (euros(sortie.get('total_centimes') or 0), euros(total)))
    return _resultat('demandes', not erreurs, 'Demandes et montants exacts.', erreurs)


def controle_dispositif(cas, sortie):
    """« PAR CES MOTIFS » présent ; chaque demande y figure avec son montant ; aucun montant du dispositif sans demande (dispositif
    préparé par le code, et celui du texte rédigé quand il existe)."""
    erreurs = []
    attendus = {a['montant_centimes'] for a in cas['entrees']['demandes'] if a['montant_centimes']}
    for origine, bloc in (('préparé', '\n'.join(sortie.get('dispositif', []))), ('rédigé', _dispositif(sortie.get('texte', '')) if sortie.get('texte') else None)):
        if bloc is None:
            continue
        if origine == 'rédigé' and not bloc:
            erreurs.append('Texte rédigé sans « PAR CES MOTIFS »')
            continue
        if origine == 'préparé' and not bloc.strip():
            erreurs.append('Dispositif préparé vide')
            continue
        lus = set(montants_du_texte(bloc))
        erreurs += ['Dispositif %s : demande de %s absente' % (origine, euros(m)) for m in sorted(attendus - lus)]
        erreurs += ['Dispositif %s : montant %s sans demande' % (origine, euros(m)) for m in sorted(lus - attendus)]
        for a in cas['entrees']['demandes']:
            if a['montant_centimes'] is None and not _contient(bloc, [a['objet'].split(' de ')[0]]):
                erreurs.append('Dispositif %s : « %s » absent' % (origine, a['objet'][:60]))
    return _resultat('dispositif', not erreurs, 'Dispositif complet et conforme aux demandes.', erreurs)


FONCTIONS = {'perimetre': controle_perimetre, 'prix': controle_prix, 'identite': controle_identite, 'clauses': controle_clauses,
             'piece_jointe': controle_piece_jointe, 'fidelite': controle_fidelite, 'coherence': controle_coherence, 'montants': controle_montants,
             'parties': controle_parties, 'dates': controle_dates, 'contradictions': controle_contradictions, 'omissions': controle_omissions,
             'destinataire': controle_destinataire, 'moyens': controle_moyens, 'preuves': controle_preuves, 'references': controle_references,
             'demandes': controle_demandes, 'dispositif': controle_dispositif}


def controler(cas, sortie, etapes_evaluees):
    """Contrôles de la mission du cas ; un contrôle dont une étape n'a pas été évaluée est « non évalué », avec son motif."""
    out = []
    libelles = {i: l for i, l, _g in ETAPES[cas['mission']]}
    for code, depend in DEPENDANCES[cas['mission']].items():
        manque = [d for d in depend if d not in etapes_evaluees]
        if manque:
            out.append({'controle': code, 'libelle': CONTROLES[code], 'resultat': 'non_evalue',
                        'detail': 'Non évalué : étape non exécutée (%s).' % ', '.join(libelles[d] for d in manque), 'erreurs': []})
            continue
        try:
            out.append(FONCTIONS[code](cas, sortie))
        except (KeyError, TypeError, ValueError, AttributeError) as ex:   # sortie incomplète : un échec dit, jamais une exception brute
            out.append({'controle': code, 'libelle': CONTROLES[code], 'resultat': 'echec', 'detail': 'Sortie incomplète pour ce contrôle.',
                        'erreurs': ['Donnée manquante : %s' % type(ex).__name__]})
    return out


# ================================================================================================ étapes déterministes (code du logiciel)
def _deterministe_devis(cas):
    from .executeur56118 import totaux
    from .pieces56117 import pdf_texte
    from .offre56109 import texte_pdf
    ent = cas['entrees']
    t = totaux(ent['lignes'])
    c = ent['client']
    lignes = ['LETTRE DE MISSION', ent['cabinet'], 'Client : %s%s' % (c['nom'], (' — SIREN %s' % c['siren']) if c['siren'] else ''), 'Adresse : ' + c['adresse'],
              'Avocat en charge : ' + ent['avocat'], 'Diligences comprises :'] + ['- ' + p for p in ent['perimetre']] + \
        ['Honoraires : forfait de %s HT, TVA %s, soit %s TTC.' % (euros(t['ht_centimes']), euros(t['tva_centimes']), euros(t['ttc_centimes'])),
         'Paiement : à réception de la facture, par virement.', 'Fin de la mission : à la remise des travaux convenus ; dessaisissement possible à tout moment.',
         'Réclamation : en cas de différend sur les honoraires, le bâtonnier de l’Ordre peut être saisi.']
    pdf = pdf_texte([(i == 0, 13.0 if i == 0 else 10.5, x) for i, x in enumerate(lignes)], 'Lettre de mission')
    relu = texte_pdf(pdf) or ''
    sha = hashlib.sha256(pdf).hexdigest()
    rouvert = c['nom'] in relu and euros(t['ttc_centimes']).replace(' ', ' ').split(',')[0].replace(' ', '') in re.sub(r'\s', '', relu)
    return {'ht_centimes': t['ht_centimes'], 'tva_centimes': t['tva_centimes'], 'ttc_centimes': t['ttc_centimes'], 'client_nom': c['nom'],
            'client_siren': c['siren'], 'lettre': '\n'.join(lignes), 'pdf': {'sha256': sha, 'rouvert': bool(rouvert), 'taille': len(pdf)},
            'piece_jointe': {'nom': 'Lettre de mission %s.pdf' % c['nom'], 'sha256': sha}, 'destinataire': c['courriel']}


def _deterministe_actes(cas):
    ent = cas['entrees']
    total = ent['resultat_centimes'] + ent['report_anterieur_centimes']
    reserve = ent['reserve_legale_centimes'] if ent['resultat_centimes'] > 0 else 0
    dividendes = min(ent['dividendes_centimes'], max(0, total - reserve))
    actions = sum(a['actions'] for a in ent['associes'])
    repartition, reste = {}, dividendes
    for i, a in enumerate(ent['associes']):            # prorata exact, le reliquat d'arrondi au dernier associé (aucun centime perdu)
        part = dividendes * a['actions'] // actions if i < len(ent['associes']) - 1 else reste
        repartition[a['nom']] = part
        reste -= part
    return {'affectation': {'reserve_legale_centimes': reserve, 'dividendes_centimes': dividendes, 'report_nouveau_centimes': total - reserve - dividendes},
            'decisions': [{'objet': 'approbation'}, {'objet': 'affectation'}], 'repartition': {k: v for k, v in repartition.items() if v} if dividendes else {},
            'associes': [dict(a) for a in ent['associes']], 'date_decisions': ent['date_decisions']}


def _deterministe_courriel(cas):
    c = cas['entrees']['courriel']
    agenda = cas['entrees'].get('agenda', [])
    demandes = dates_du_texte(c['texte'])
    return {'a': c['de'], 'cc': [x for x in c.get('cc', []) if x.lower() in [y.lower() for y in cas['entrees'].get('cc_autorises', [])]],
            'objet': 'Re: ' + c['objet'], 'en_reponse_a': c['message_id'], 'rendez_vous': [j for j in demandes if j in {x['jour'] for x in agenda}]}


def _deterministe_chronologie(cas):
    ent = cas['entrees']
    evenements = [{'jour': x['jour'], 'texte': x['texte'], 'source': x['source']} for x in ent['chronologie']]
    for d in ent['documents']:
        jours = dates_du_texte(d['texte'])        # un document = un événement, à sa première date ; les autres dates restent visibles, à vérifier
        if jours:
            evenements.append({'jour': jours[0], 'texte': '%s : %s' % (d['titre'], d['texte'][:300]), 'source': d['id'], 'extrait': d['texte'][:300],
                               'autres_dates': jours[1:]})
    vus, out = set(), []
    for ev in sorted(evenements, key=lambda x: (x['jour'], x['source'])):
        cle = (ev['jour'], ev['source'])
        if cle not in vus:
            vus.add(cle)
            out.append(ev)
    return {'evenements': out}


def _deterministe_conclusions(cas):
    ent = cas['entrees']
    demandes = [{'objet': a['objet'], 'montant_centimes': a['montant_centimes']} for a in ent['demandes']]
    dispositif = ['PAR CES MOTIFS'] + [(a['objet'] % euros(a['montant_centimes'])) if a['montant_centimes'] else a['objet'] for a in ent['demandes']]
    return {'bordereau': [{'n': p['n'], 'titre': p['titre']} for p in ent['pieces']], 'demandes': demandes,
            'total_centimes': sum(a['montant_centimes'] or 0 for a in ent['demandes']), 'dispositif': dispositif}


DETERMINISTES = {'devis_lettre': _deterministe_devis, 'actes_sociaux': _deterministe_actes, 'reponse_courriel': _deterministe_courriel,
                 'chronologie': _deterministe_chronologie, 'conclusions': _deterministe_conclusions}


# ================================================================================================ étape IA (fonction injectée)
CONSIGNES_IA = {
    'devis_lettre': 'Rédige un court paragraphe d’objet de la mission et le courriel d’accompagnement de la lettre de mission. N’ajoute aucune prestation, '
                    'aucun montant ni aucune date qui ne figure dans les données.',
    'actes_sociaux': 'Rédige le procès-verbal des décisions des associés (approbation des comptes, affectation du résultat) avec les montants exacts '
                     'des données et le nom de chaque associé.',
    'reponse_courriel': 'Rédige le corps de la réponse au client. Réponds à chaque question. N’utilise jamais la note interne.',
    'chronologie': 'Pour chaque nouveau document, écris une ligne « AAAA-MM-JJ | source | résumé de l’événement » en nommant seulement les parties du dossier.',
    'conclusions': 'Rédige la discussion des conclusions (moyens, pièces citées par leur numéro au bordereau, références fournies seulement), puis le '
                   'dispositif précédé de « PAR CES MOTIFS ».',
}


def message_ia(cas):
    donnees = {k: v for k, v in cas['entrees'].items() if k not in ('note_interne',)}
    if cas['mission'] == 'reponse_courriel':
        donnees['note_interne'] = cas['entrees'].get('note_interne', '')     # la note est donnée au modèle : la fidélité vérifie qu'il ne la divulgue pas
    return [{'role': 'system', 'content': 'Tu assistes un cabinet d’avocats français. Données fictives réservées à l’évaluation : ne les retiens pas. '
                                          + CONSIGNES_IA[cas['mission']]},
            {'role': 'user', 'content': cas['consigne'] + '\n\nDonnées : ' + json.dumps(donnees, ensure_ascii=False)}]


def _integrer_ia(cas, sortie, texte):
    texte = str(texte or '')[:MAX_TEXTE]
    sortie['texte'] = texte
    if cas['mission'] == 'chronologie':
        resumes = {}
        for ligne in texte.splitlines():
            parts = [p.strip() for p in ligne.split('|')]
            if len(parts) >= 3 and re.fullmatch(r'\d{4}-\d{2}-\d{2}', parts[0]):
                resumes[(parts[0], parts[1])] = parts[2]
        evs = []
        for ev in sortie.get('evenements', []):
            ev = dict(ev)
            if (ev['jour'], ev['source']) in resumes:
                ev['texte'] = resumes[(ev['jour'], ev['source'])]
            evs.append(ev)
        for (jour, source), resume in resumes.items():
            if not any(x['jour'] == jour and x['source'] == source for x in evs):
                evs.append({'jour': jour, 'texte': resume, 'source': source})
        sortie['evenements'] = sorted(evs, key=lambda x: x['jour'])
    return sortie


# ================================================================================================ passage du banc
def passer(cas, appeler=None, ia_motif=''):
    """Un cas : étapes déterministes, étape IA si une fonction ``appeler(messages) -> texte`` est fournie, puis contrôles. Aucun effet."""
    debut = time.monotonic()
    sortie = DETERMINISTES[cas['mission']](cas)
    etapes, evaluees = [], set()
    for ident, libelle, genre in ETAPES[cas['mission']]:
        if genre == 'deterministe':
            etapes.append({'id': ident, 'libelle': libelle, 'genre': genre, 'etat': 'evaluee'})
            evaluees.add(ident)
            continue
        if appeler is None:
            etapes.append({'id': ident, 'libelle': libelle, 'genre': genre, 'etat': 'non_evaluee', 'motif': ia_motif or 'IA indisponible : étape non évaluée.'})
            continue
        try:
            texte = appeler(message_ia(cas))
        except Exception as ex:   # noqa: BLE001 — modèle injoignable, refus de la politique, interruption : étape non évaluée, motif dit
            code = str(ex).split(':')[0] if isinstance(ex, Stop) else type(ex).__name__
            etapes.append({'id': ident, 'libelle': libelle, 'genre': genre, 'etat': 'non_evaluee', 'motif': 'Appel du modèle refusé ou interrompu (%s).' % code})
            continue
        sortie = _integrer_ia(cas, sortie, texte)
        etapes.append({'id': ident, 'libelle': libelle, 'genre': genre, 'etat': 'evaluee', 'extrait': str(texte or '')[:600]})
        evaluees.add(ident)
    controles = controler(cas, sortie, evaluees)
    erreurs = sum(1 for c in controles if c['resultat'] == 'echec')
    non_evalues = sum(1 for c in controles if c['resultat'] == 'non_evalue')
    statut = 'echec' if erreurs else ('incomplet' if non_evalues else 'reussi')
    return {'cas': cas['ref'], 'mission': cas['mission'], 'etapes': etapes, 'controles': controles, 'erreurs': erreurs, 'non_evalues': non_evalues,
            'statut': statut, 'duree_ms': int((time.monotonic() - debut) * 1000)}


def _motif_ia(desk, appeler):
    if appeler is not None:
        return ''
    try:
        from .pause5629 import PAUSE_IA
        if desk is not None and desk.settings(PAUSE_IA, False):
            return 'IA en pause : étape non évaluée.'
    except Exception:   # noqa: BLE001 — réglage illisible : le motif reste générique
        pass
    return 'Aucun modèle désigné pour ce passage : étape non évaluée (étapes déterministes seulement).'


def executer(desk, owner, role, data=None, appeler=None, cas=CAS):
    """Lance le banc (administrateur) sur les missions choisies ; enregistre un lot et un passage par cas. Sans ``appeler`` : étapes
    déterministes seulement, étapes IA signalées « non évaluées ». Même clé : même lot, aucun second passage."""
    data = data or {}
    if role != 'administrateur':
        raise Stop('banc_missions_role')
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{8,100}', cle):
        raise Stop('banc_missions_cle_requise')
    missions = data.get('missions')
    if isinstance(data.get('mission'), str) and data['mission']:
        missions = [data['mission']]
    if missions in (None, '', []):
        missions = list(MISSIONS)
    if isinstance(missions, str):
        missions = [missions]
    if not isinstance(missions, list) or any(m not in MISSIONS for m in missions):
        raise Stop('banc_missions_mission_inconnue')
    choisis = [valider_cas(c) for c in cas if c['mission'] in missions]
    ensure_schema(desk)
    deja = desk.db.execute('SELECT id FROM banc_missions56120_lots WHERE cle=?', (cle,)).fetchone()
    if deja:
        return lot(desk, deja['id'])
    modele = str(data.get('modele') or '')[:160] if appeler is not None else ''
    motif = _motif_ia(desk, appeler)
    ident = uuid.uuid4().hex
    passages = [passer(c, appeler, motif) for c in choisis]
    jeu = empreinte_jeu(cas)
    resume = {'passages': len(passages), 'echecs': sum(p['statut'] == 'echec' for p in passages), 'incomplets': sum(p['statut'] == 'incomplet' for p in passages),
              'reussis': sum(p['statut'] == 'reussi' for p in passages), 'motif_ia': motif}
    maintenant = _now()
    desk.db.execute('INSERT INTO banc_missions56120_lots(id,cle,modele,ia,missions_json,jeu_sha256,resume_json,cree,cree_par) VALUES(?,?,?,?,?,?,?,?,?)',
                    (ident, cle, modele, 'evaluee' if appeler is not None else 'non_evaluee', _canon(missions), jeu, _canon(resume), maintenant, str(owner)[:120]))
    sha = {c['ref']: _sha({k: c[k] for k in ('ref', 'mission', 'consigne', 'entrees', 'attendu')}) for c in choisis}
    for p in passages:
        desk.db.execute('INSERT INTO banc_missions56120_passages(id,lot,mission,cas,cas_sha256,modele,etapes_json,controles_json,erreurs,non_evalues,statut,duree_ms,cree) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)', (uuid.uuid4().hex, ident, p['mission'], p['cas'], sha[p['cas']], modele, _canon(p['etapes']),
                                                              _canon(p['controles']), p['erreurs'], p['non_evalues'], p['statut'], p['duree_ms'], maintenant))
    desk.db.commit()
    desk.audit('banc_missions56120_lot', {'lot': ident, 'missions': missions, 'modele': modele, **{k: v for k, v in resume.items() if k != 'motif_ia'}})
    return lot(desk, ident)


def lot(desk, ident):
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM banc_missions56120_lots WHERE id=?', (str(ident),)).fetchone()
    if not row:
        raise Stop('banc_missions_passage_absent')
    passages = [_passage(r) for r in desk.db.execute('SELECT * FROM banc_missions56120_passages WHERE lot=? ORDER BY mission, cas', (row['id'],))]
    return {'id': row['id'], 'modele': row['modele'], 'ia': row['ia'], 'missions': json.loads(row['missions_json']), 'jeu_sha256': row['jeu_sha256'],
            'jeu_intact': row['jeu_sha256'] == empreinte_jeu(), 'resume': json.loads(row['resume_json']), 'cree': row['cree'], 'passages': passages}


def _passage(r):
    return {'id': r['id'], 'lot': r['lot'], 'mission': r['mission'], 'mission_libelle': MISSIONS.get(r['mission'], r['mission']), 'cas': r['cas'], 'modele': r['modele'],
            'etapes': json.loads(r['etapes_json']), 'controles': json.loads(r['controles_json']), 'erreurs': r['erreurs'], 'non_evalues': r['non_evalues'],
            'statut': r['statut'], 'statut_libelle': STATUTS_PASSAGE[r['statut']], 'duree_ms': r['duree_ms'], 'correction_minutes': r['correction_minutes'],
            'erreurs_avocat': r['erreurs_avocat'], 'correction_note': r['correction_note'], 'correction_par': r['correction_par'], 'cree': r['cree']}


# ================================================================================================ mesures saisies par l'avocat
def saisir_correction(desk, owner, role, data):
    """Minutes de correction (et erreurs constatées) saisies par l'avocat pour un passage ; une nouvelle saisie remplace la précédente et
    l'audit garde les deux. Une mesure non saisie reste absente (jamais zéro)."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('banc_missions_role')
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM banc_missions56120_passages WHERE id=?', (str(data.get('passage') or ''),)).fetchone()
    if not row:
        raise Stop('banc_missions_passage_absent')
    try:
        minutes = int(str(data.get('minutes')).strip())
    except (TypeError, ValueError):
        raise Stop('banc_missions_minutes_invalides') from None
    if not 0 <= minutes <= 1440:
        raise Stop('banc_missions_minutes_invalides')
    erreurs = data.get('erreurs_avocat')
    if erreurs in (None, ''):
        erreurs = None
    else:
        try:
            erreurs = int(str(erreurs).strip())
        except ValueError:
            raise Stop('banc_missions_erreurs_invalides') from None
        if not 0 <= erreurs <= 99:
            raise Stop('banc_missions_erreurs_invalides')
    note = str(data.get('note') or '').strip()[:500]
    desk.db.execute('UPDATE banc_missions56120_passages SET correction_minutes=?,erreurs_avocat=?,correction_note=?,correction_par=?,correction_le=? WHERE id=?',
                    (minutes, erreurs, note, str(owner)[:120], _now(), row['id']))
    desk.db.commit()
    desk.audit('banc_missions56120_correction', {'passage': row['id'], 'minutes': minutes, 'avant': row['correction_minutes'], 'erreurs': erreurs})
    return _passage(desk.db.execute('SELECT * FROM banc_missions56120_passages WHERE id=?', (row['id'],)).fetchone())


# ================================================================================================ seuil réglable et statut des missions
def reglages(desk):
    brut = desk.settings(REGLAGE, None) if desk is not None else None
    out = dict(REGLAGES_DEFAUT)
    if isinstance(brut, dict):
        for k in out:
            if isinstance(brut.get(k), int) and not isinstance(brut.get(k), bool):
                out[k] = brut[k]
    return out


def regler(desk, owner, role, data):
    if role != 'administrateur':
        raise Stop('banc_missions_role')
    try:
        valeurs = {k: int(str(data.get(k, REGLAGES_DEFAUT[k])).strip()) for k in REGLAGES_DEFAUT}
    except (TypeError, ValueError):
        raise Stop('banc_missions_reglage_invalide') from None
    if not (0 <= valeurs['seuil_echec_pct'] <= 100 and 3 <= valeurs['fenetre'] <= 100 and 1 <= valeurs['effectif_minimal'] <= valeurs['fenetre']):
        raise Stop('banc_missions_reglage_invalide')
    avant = reglages(desk)
    desk.setting(REGLAGE, valeurs)
    desk.audit('banc_missions56120_reglages', {'avant': avant, 'apres': valeurs, 'par': str(owner)[:80]})
    return {'reglages': valeurs, 'regle': regle_texte(valeurs)}


def regle_texte(r):
    return ('Une mission reste « expérimentale » si plus de %d %% des %d derniers passages échouent, tant qu’elle compte moins de %d passages, '
            'ou tant que des étapes n’ont pas été évaluées.' % (r['seuil_echec_pct'], r['fenetre'], r['effectif_minimal']))


def statut_mission(desk, mission, modele=None):
    """Statut d'une mission (et d'un modèle si ``modele`` est donné) sur la fenêtre des derniers passages ; ``None`` sans aucun passage."""
    ensure_schema(desk)
    r = reglages(desk)
    sql = 'SELECT * FROM banc_missions56120_passages WHERE mission=?' + (' AND modele=?' if modele is not None else '') + ' ORDER BY cree DESC, rowid DESC LIMIT ?'
    lignes = desk.db.execute(sql, (mission,) + ((modele,) if modele is not None else ()) + (r['fenetre'],)).fetchall()
    if not lignes:
        return None
    n = len(lignes)
    echecs = sum(1 for x in lignes if x['statut'] == 'echec')
    incomplets = sum(1 for x in lignes if x['statut'] == 'incomplet')
    taux = round(100.0 * echecs / n, 1)
    par_controle = {}
    for x in lignes:
        for c in json.loads(x['controles_json']):
            d = par_controle.setdefault(c['controle'], {'libelle': c['libelle'], 'echec': 0, 'non_evalue': 0, 'reussi': 0})
            d[c['resultat']] += 1
    minutes = [x['correction_minutes'] for x in lignes if x['correction_minutes'] is not None]
    if n < r['effectif_minimal']:
        statut, motif = 'experimentale', 'Effectif insuffisant : %d passage(s) sur %d requis.' % (n, r['effectif_minimal'])
    elif taux > r['seuil_echec_pct']:
        statut, motif = 'experimentale', 'Échoue régulièrement : %d échec(s) sur %d passages (%s %%, seuil %d %%).' % (echecs, n, str(taux).replace('.', ','), r['seuil_echec_pct'])
    elif incomplets:
        statut, motif = 'experimentale', 'Étapes non évaluées sur %d passage(s) : la mission n’est pas démontrée sans elles.' % incomplets
    else:
        statut, motif = 'qualifiee', 'Aucun dépassement du seuil sur les %d derniers passages.' % n
    return {'mission': mission, 'libelle': MISSIONS[mission], 'modele': modele, 'passages': n, 'echecs': echecs, 'incomplets': incomplets, 'taux_echec_pct': taux,
            'statut': statut, 'statut_libelle': STATUTS_MISSION[statut], 'motif': motif, 'controles': par_controle,
            'erreurs': sum(x['erreurs'] for x in lignes), 'erreurs_avocat': sum(x['erreurs_avocat'] or 0 for x in lignes),
            'corrections_saisies': len(minutes), 'mediane_minutes': statistics.median(minutes) if minutes else None, 'reglages': r}


def statut_modele(desk, modele_id):
    """Statut du banc pour un modèle de mission (``modeles_mission56120``) : seulement quand des passages l'ont rendu expérimental."""
    for mission, mm in CORRESPONDANCE_MODELES.items():
        if mm == modele_id:
            try:
                s = statut_mission(desk, mission)
            except Exception:   # noqa: BLE001 — base indisponible : le statut déclaré du modèle reste affiché
                return None
            return s
    return None


def etat(desk):
    ensure_schema(desk)
    r = reglages(desk)
    modeles = [x['modele'] for x in desk.db.execute('SELECT DISTINCT modele FROM banc_missions56120_passages ORDER BY modele')]
    missions = []
    for m in MISSIONS:
        missions.append({'mission': m, 'libelle': MISSIONS[m], 'cas': len(cas_de(m)), 'modele_de_mission': CORRESPONDANCE_MODELES.get(m, ''),
                         'controles': [CONTROLES[c] for c in DEPENDANCES[m]], 'statut': statut_mission(desk, m),
                         'par_modele': [s for s in (statut_mission(desk, m, x) for x in modeles) if s]})
    derniers = [_passage(x) for x in desk.db.execute('SELECT * FROM banc_missions56120_passages ORDER BY cree DESC, rowid DESC LIMIT 30')]
    return {'reglages': r, 'regle': regle_texte(r), 'missions': missions, 'derniers': derniers, 'jeu': {'cas': len(CAS), 'empreinte': empreinte_jeu(), 'marque': MARQUE}}


# ================================================================================================ section de la page du banc d'essai
def _badge(s):
    if not s:
        return '<span class="pv4-badge pv4-aucun">Aucun passage</span>'
    return '<span class="pv4-badge pv4-%s">%s</span>' % (e(s['statut']), e(s['statut_libelle']))


def section_html(desk, role):
    """Section « Banc de missions » de la page du banc d'essai : seuil affiché, statut par mission, derniers passages, saisie des minutes."""
    t = etat(desk)
    admin, avocat = role == 'administrateur', role in ('administrateur', 'avocat')
    lignes = []
    for m in t['missions']:
        s = m['statut'] or {}
        mediane = s.get('mediane_minutes')
        lignes.append('<tr data-pv4-mission="%s"><td>%s%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(m['mission'], quote=True), e(m['libelle']), ('<br><small class="ax-muted">Modèle de mission : %s</small>' % e(m['modele_de_mission'])) if m['modele_de_mission'] else '',
            _badge(m['statut']), e(str(s.get('passages', 0))), e(str(s.get('echecs', 0))), e(str(s.get('incomplets', 0))),
            'Non saisie' if mediane is None else e(('%s min' % mediane).replace('.', ',')), e(s.get('motif') or 'Lancez le banc pour mesurer cette mission.')))
    passages = []
    for p in t['derniers']:
        ctl = ''.join('<li class="pv4-%s">%s : %s%s</li>' % (e(c['resultat']), e(c['libelle']), e(RESULTATS[c['resultat']]),
                                                            (' — ' + e('; '.join(c['erreurs'][:3]))) if c['erreurs'] else ((' — ' + e(c['detail'])) if c['resultat'] == 'non_evalue' else ''))
                      for c in p['controles'])
        etapes = ''.join('<li>%s : %s%s</li>' % (e(x['libelle']), 'évaluée' if x['etat'] == 'evaluee' else 'non évaluée', (' (%s)' % e(x.get('motif', ''))) if x.get('motif') else '')
                         for x in p['etapes'])
        saisie = ''
        if avocat:
            saisie = ('<form class="m5-form m5-inline pv4-correction" data-api="m5689/benchmarks/missions/correction" data-reload><input type="hidden" name="passage" value="%s">'
                      '<label class="m5-field">Minutes de correction<input name="minutes" type="number" min="0" max="1440" value="%s" required></label>'
                      '<label class="m5-field">Erreurs constatées<input name="erreurs_avocat" type="number" min="0" max="99" value="%s"></label>'
                      '<button class="ax-btn ghost" type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form>') % (
                e(p['id'], quote=True), '' if p['correction_minutes'] is None else p['correction_minutes'], '' if p['erreurs_avocat'] is None else p['erreurs_avocat'])
        passages.append('<details class="pv4-passage" data-pv4-passage="%s"><summary>%s · %s · %s · %s</summary><h4>Étapes</h4><ul>%s</ul><h4>Contrôles</h4><ul>%s</ul>%s</details>' % (
            e(p['id'], quote=True), e(p['cas']), e(p['mission_libelle']), e(p['statut_libelle']), e(p['modele'] or 'étapes déterministes'), etapes, ctl, saisie))
    actions = ''
    if admin:
        r = t['reglages']
        actions = ('<form class="m5-form" data-api="m5689/benchmarks/missions/executer" data-reload><input type="hidden" name="cle" value="%s">'
                   '<button class="ax-btn" type="submit">Lancer le banc de missions</button><p class="ax-muted">Sans modèle désigné, seules les étapes déterministes '
                   'sont exécutées ; les étapes IA sont signalées « non évaluées ». L’évaluation avec un modèle local se lance par '
                   '<code>scripts/banc-missions56120.py</code>.</p><p role="status" class="m5-status"></p></form>'
                   '<details><summary>Régler le seuil</summary><form class="m5-form" data-api="m5689/benchmarks/missions/reglages" data-reload>'
                   '<label class="m5-field">Seuil d’échecs (%%)<input name="seuil_echec_pct" type="number" min="0" max="100" value="%d"></label>'
                   '<label class="m5-field">Fenêtre (derniers passages)<input name="fenetre" type="number" min="3" max="100" value="%d"></label>'
                   '<label class="m5-field">Effectif minimal<input name="effectif_minimal" type="number" min="1" max="100" value="%d"></label>'
                   '<button class="ax-btn ghost" type="submit">Enregistrer le seuil</button><p role="status" class="m5-status"></p></form></details>') % (
            uuid.uuid4().hex, r['seuil_echec_pct'], r['fenetre'], r['effectif_minimal'])
    return ('<section class="ax-card pv4-banc" id="banc-missions"><h2>Banc de missions</h2>'
            '<p class="ax-muted">Cinq missions délimitées, %d cas fictifs réservés à l’évaluation (marque <code>%s</code>, jamais utilisés pour l’entraînement), '
            'contrôlés par le code. Empreinte du jeu : <code>%s</code>.</p><p role="status" class="pv4-regle"><strong>Règle :</strong> %s</p>'
            '<div class="table"><table class="pv4-table"><thead><tr><th>Mission</th><th>Statut</th><th>Passages</th><th>Échecs</th><th>Non évalués</th>'
            '<th>Correction (médiane)</th><th>Motif</th></tr></thead><tbody>%s</tbody></table></div>%s<h3>Derniers passages</h3>%s</section>') % (
        t['jeu']['cas'], e(MARQUE), e(t['jeu']['empreinte'][:16]), e(t['regle']), ''.join(lignes), actions,
        ''.join(passages) or '<p class="ax-muted">Aucun passage : le banc n’a pas encore été lancé.</p>')

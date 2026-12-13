"""5.6.120 (lot QD, Q7 ; cahier Québec § 9, § 13.5, § 13.6, § 15.7, § 15.9) : renseignements personnels au Québec (Loi sur la protection des
renseignements personnels dans le secteur privé, RLRQ c P-39.1, modifiée par la Loi 25).

Profil québécois choisi par ``juridiction56120.droit_cabinet`` : ces règles s'appliquent à un cabinet dont le droit applicable est le droit
québécois. Elles s'AJOUTENT à ce qui existe pour le RGPD (``rgpd56113`` documents, ``conservation56113`` durées, ``personnes56113`` accès,
rectification et export, ``sorties56113`` journal des envois) : rien n'est retiré, les obligations européennes restent applicables à une
activité transfrontalière.

Registres (tables additives de ``desk.sqlite3``, déclarées à l'export ; aucune suppression, ni automatique ni manuelle : une évaluation se
révoque ou se remplace, un incident se clôt, une demande reçoit sa suite) :

- **gouvernance** (réglage ``loi25_56120:gouvernance``) : responsable de la protection des renseignements personnels (art. 3.1 ; délégation
  écrite, publication du titre et des coordonnées), politiques (art. 3.2), lieu d'hébergement du serveur ;
- **EFVP** (évaluation des facteurs relatifs à la vie privée, art. 3.3 et 17) : guide pas à pas en cinq étapes (projet et fournisseur ;
  hébergement, sous-traitants et régime juridique de l'État destinataire ; données envoyées ; mesures, dont le masquage ; conclusion signée et
  datée par l'avocat). Une évaluation signée est figée (empreinte SHA-256 de son contenu) ; la réviser crée une nouvelle évaluation ;
- **ententes écrites** (art. 17 pour une communication hors du Québec ; art. 18.3 pour un mandat de sous-traitance) : référence du document,
  date de signature, clauses ;
- **flux examinés** : un fournisseur et un usage (IA, OCR, transcription, recherche, messagerie, sauvegarde…), avec l'évaluation liée et,
  hors du Québec (ailleurs au Canada compris), l'entente écrite. **Un flux non examiné reste fermé** : ``motif_sortie`` est appelé par
  ``data_policy5689.evaluer`` (aucun second mécanisme) ;
- **incidents de confidentialité** (art. 3.5 à 3.8) : registre ; un incident à risque de préjudice sérieux ne se clôt pas sans la date de
  l'avis à la Commission d'accès à l'information et aux personnes concernées ;
- **demandes d'accès et de rectification** (art. 27 à 32 ; Code de déontologie des avocats, art. 55) : échéance de 30 jours calculée,
  retard signalé ; la recherche et l'export passent par « Données d'une personne » (``personnes56113``).

IA externe : interdite par défaut pour un cabinet québécois ; ``exiger_activation`` (appelé par ``ai_gateway.save_provider`` et
``chatgpt5662.save_provider``) refuse l'activation d'un fournisseur externe sans EFVP signée et favorable pour ce fournisseur.

Paramètres › Confidentialité (``section_html``) : où sont stockées et traitées les données, fournisseurs, flux examinés et autorisés (avec
l'évaluation), restrictions appliquées aux IA, à l'OCR, à la transcription et aux sauvegardes. Routes ``/api440/m56120/loi25/<action>``.

Aide à l'organisation du cabinet, à faire valider par un professionnel québécois : les questions de l'EFVP, les durées et les textes cités
ne remplacent pas l'analyse du responsable de la protection des renseignements personnels.
"""
from datetime import date, datetime, timedelta, timezone
import hashlib
from html import escape as e
import json
import re
import secrets
import sqlite3
from pathlib import Path
from urllib.parse import quote

from .common import Stop

PREFIXE = 'm56120/loi25/'
SETTING_GOUV = 'loi25_56120:gouvernance'
DROIT_QC = 'CA-QC'
DELAI_DEMANDE_JOURS = 30
GARDE_INCIDENTS_ANS = 5   # [À revérifier] durée de conservation du registre des incidents (règlement sur les incidents de confidentialité)

SCHEMA = '''
CREATE TABLE IF NOT EXISTS loi25_efvp56120(id TEXT PRIMARY KEY, fournisseur TEXT NOT NULL, donnees_json TEXT NOT NULL DEFAULT '{}',
  statut TEXT NOT NULL DEFAULT 'brouillon', conclusion TEXT NOT NULL DEFAULT '', lieu TEXT NOT NULL DEFAULT '', signe_par TEXT NOT NULL DEFAULT '',
  signe_compte TEXT NOT NULL DEFAULT '', signe_le TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL DEFAULT '', remplace TEXT NOT NULL DEFAULT '',
  motif_revocation TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, cree_par TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL DEFAULT '',
  modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS loi25_ententes56120(id TEXT PRIMARY KEY, fournisseur TEXT NOT NULL, efvp TEXT NOT NULL DEFAULT '', objet TEXT NOT NULL,
  reference TEXT NOT NULL DEFAULT '', signee_le TEXT NOT NULL DEFAULT '', echeance TEXT NOT NULL DEFAULT '', clauses_json TEXT NOT NULL DEFAULT '[]',
  statut TEXT NOT NULL DEFAULT 'active', version INTEGER NOT NULL DEFAULT 1, saisi_par TEXT NOT NULL DEFAULT '', saisi_le TEXT NOT NULL DEFAULT '',
  cle TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS loi25_flux56120(id TEXT PRIMARY KEY, fournisseur TEXT NOT NULL, usage TEXT NOT NULL, lieu TEXT NOT NULL DEFAULT '',
  efvp TEXT NOT NULL DEFAULT '', entente TEXT NOT NULL DEFAULT '', statut TEXT NOT NULL DEFAULT 'ferme', motif TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1, decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS loi25_incidents56120(id TEXT PRIMARY KEY, numero TEXT NOT NULL, donnees_json TEXT NOT NULL DEFAULT '{}',
  risque TEXT NOT NULL DEFAULT 'a_evaluer', statut TEXT NOT NULL DEFAULT 'ouvert', connu_le TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1,
  saisi_par TEXT NOT NULL DEFAULT '', saisi_le TEXT NOT NULL DEFAULT '', modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS loi25_demandes56120(id TEXT PRIMARY KEY, numero TEXT NOT NULL, type TEXT NOT NULL, recue_le TEXT NOT NULL,
  echeance TEXT NOT NULL, reference TEXT NOT NULL DEFAULT '', statut TEXT NOT NULL DEFAULT 'a_traiter', repondue_le TEXT NOT NULL DEFAULT '',
  suite TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 1, saisi_par TEXT NOT NULL DEFAULT '', saisi_le TEXT NOT NULL DEFAULT '',
  modifie_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
'''
TABLES = ('loi25_efvp56120', 'loi25_ententes56120', 'loi25_flux56120', 'loi25_incidents56120', 'loi25_demandes56120')
# Réversibilité (``export5688.MODULES_DECLARANTS``) : registres du cabinet, sans aucun secret (aucune clé ni jeton n'y est jamais écrit).
EXPORT = (('cabinet', 'loi25_evaluations_vie_privee', 'loi25_efvp56120', 'desk.sqlite3', None),
          ('cabinet', 'loi25_ententes_ecrites', 'loi25_ententes56120', 'desk.sqlite3', None),
          ('cabinet', 'loi25_flux_examines', 'loi25_flux56120', 'desk.sqlite3', None),
          ('cabinet', 'loi25_registre_des_incidents', 'loi25_incidents56120', 'desk.sqlite3', None),
          ('cabinet', 'loi25_demandes_acces_rectification', 'loi25_demandes56120', 'desk.sqlite3', None))

LIEUX = {'serveur_cabinet': 'Serveur du cabinet', 'quebec': 'Au Québec', 'canada': 'Ailleurs au Canada (hors du Québec)',
         'hors_canada': 'Hors du Canada', 'inconnu': 'Lieu inconnu'}
LIEUX_CHOIX = ('quebec', 'canada', 'hors_canada', 'inconnu')
USAGES = {'ia': 'Modèle d’IA (rédaction, analyse, classement, index sémantique)', 'ocr': 'Lecture de scans (OCR)',
          'transcription': 'Voix et transcription', 'recherche': 'Recherche juridique ou web', 'messagerie': 'Messagerie (envoi de courriels)',
          'connexion': 'Connexion d’un compte (Google, Microsoft, Nextcloud)', 'partage': 'Signature ou lien de partage',
          'support': 'Journaux, télémétrie et support', 'stockage': 'Stockage des documents', 'sauvegarde': 'Sauvegarde distante', 'autre': 'Autre usage'}
# Outil de ``data_policy5689`` → usage examiné. Les sauvegardes et le stockage ne passent pas par ``evaluer`` : affichés, examinés, non bloqués ici.
USAGE_OUTIL = {'llm': 'ia', 'embeddings': 'ia', 'classement': 'ia', 'connecteur_claude': 'ia', 'ocr': 'ocr', 'voix': 'transcription',
               'recherche_web': 'recherche', 'outil_mcp': 'recherche', 'courriel': 'messagerie', 'connexion_compte': 'connexion',
               'signature_lien': 'partage', 'partage_lien': 'partage', 'journaux': 'support', 'telemetrie': 'support', 'support': 'support'}
USAGE_OUTIL['horodatage'] = 'partage'   # 5.6.121 (lot SG, SG2) : empreinte envoyée au prestataire d'horodatage (preuve de signature)
# Flux qui ne portent aucun renseignement personnel par nature : mise à jour signée du logiciel, prévisions météo (position et unités).
SANS_RENSEIGNEMENT = frozenset(('mise_a_jour', 'meteo'))
RECHERCHE = frozenset(('recherche_web', 'outil_mcp'))
DONNEES = {'extraits_dossiers': 'Extraits de dossiers (pseudonymisés)', 'noms_parties': 'Noms des parties ou des clients',
           'pieces': 'Pièces jointes et documents', 'courriels': 'Courriels', 'voix': 'Voix ou enregistrements', 'identite': 'Pièces d’identité',
           'financier': 'Renseignements financiers', 'sante': 'Renseignements de santé', 'mineurs': 'Renseignements sur des mineurs',
           'comptes': 'Identifiants de connexion des comptes', 'aucune': 'Aucun renseignement personnel'}
SENSIBLES = ('identite', 'financier', 'sante', 'mineurs')
SENSIBILITES = {'faible': 'Faible', 'moyenne': 'Moyenne', 'elevee': 'Élevée'}
ENTRAINEMENT = {'non': 'Non (engagement écrit du fournisseur)', 'oui': 'Oui', 'inconnu': 'Inconnu'}
MESURES = {'pseudonymisation': 'Masquage des noms, adresses et numéros avant l’envoi (pseudonymisation)', 'apercu': 'Aperçu de ce qui part, avant l’envoi',
           'reserves_exclus': 'Dossiers réservés et correspondances confidentielles exclus', 'chiffrement': 'Chiffrement en transit (HTTPS) et au repos',
           'non_conservation': 'Non-conservation chez le fournisseur (aucune rétention)', 'acces_limite': 'Accès limité aux personnes habilitées',
           'entente_ecrite': 'Entente écrite (art. 17) ou mandat écrit (art. 18.3)', 'journal': 'Journal des envois (sans contenu)'}
CONCLUSIONS = {'adequate': 'Protection adéquate : la communication peut avoir lieu', 'adequate_conditions': 'Protection adéquate sous conditions',
               'inadequate': 'Protection inadéquate : la communication n’a pas lieu'}
FAVORABLES = ('adequate', 'adequate_conditions')
OBJETS_ENTENTE = {'communication_hors_quebec': 'Communication hors du Québec (art. 17)', 'sous_traitance': 'Mandat de sous-traitance (art. 18.3)'}
CLAUSES = {'confidentialite': 'Confidentialité des renseignements', 'usage_limite': 'Usage limité aux fins du mandat', 'non_conservation':
           'Aucune conservation après la fin du contrat', 'sous_traitants': 'Sous-traitants ultérieurs soumis aux mêmes obligations',
           'avis_incident': 'Avis sans délai de tout incident de confidentialité', 'destruction': 'Destruction ou restitution en fin de contrat'}
RISQUES = {'a_evaluer': 'À évaluer', 'faible': 'Risque de préjudice faible', 'serieux': 'Risque de préjudice sérieux'}
TYPES_DEMANDE = {'acces': 'Accès', 'rectification': 'Rectification', 'portabilite': 'Communication dans un format technologique (art. 27)',
                 'retrait_consentement': 'Retrait du consentement', 'cessation_diffusion': 'Cessation de diffusion ou désindexation (art. 28.1)',
                 'autre': 'Autre demande'}
STATUTS_DEMANDE = {'a_traiter': 'À traiter', 'repondue': 'Répondue', 'refusee': 'Refusée (motif écrit)'}

# Guide de l'EFVP : (étape, titre, [(champ, question, aide)]). Les questions suivent l'art. 17 (sensibilité, finalité, mesures de protection,
# régime juridique de l'État destinataire) et l'art. 3.3 ; elles sont à adapter par le cabinet.
GUIDE = (
    (1, 'Projet et fournisseur', (
        ('fournisseur', 'Quel fournisseur ou quel service est évalué ?', 'Le même identifiant que dans le registre des prestataires ou des fournisseurs d’IA.'),
        ('fournisseur_nom', 'Nom lisible du fournisseur', ''),
        ('finalite', 'Pour quelle finalité le cabinet veut-il lui communiquer des renseignements ?', 'Décrivez l’usage réel (par exemple : rédaction de projets d’actes à partir d’extraits pseudonymisés).'),
        ('usages', 'Quels usages sont concernés ?', 'Un flux ne s’ouvre que pour un usage couvert par une évaluation signée.'))),
    (2, 'Hébergement, sous-traitants et régime juridique', (
        ('pays_traitement', 'Dans quel pays les renseignements sont-ils traités (inférence) ?', 'Tel qu’écrit dans le contrat du fournisseur ; « inconnu » si le contrat ne le dit pas.'),
        ('pays_stockage', 'Dans quel pays sont-ils stockés, y compris les sauvegardes du fournisseur ?', ''),
        ('lieu', 'Où a lieu le traitement par rapport au Québec ?', 'Ailleurs au Canada est aussi une communication hors du Québec (art. 17).'),
        ('sous_traitants', 'Quels sous-traitants du fournisseur interviennent, et dans quels pays ?', 'Un par ligne ; écrivez « aucun » si le contrat l’affirme.'),
        ('regime_juridique', 'Quel est le régime juridique de l’État destinataire, et protège-t-il les renseignements de façon adéquate ?', 'Exigé hors du Québec : lois d’accès des autorités, recours possibles, principes reconnus.'))),
    (3, 'Données envoyées', (
        ('donnees', 'Quels renseignements partiraient ?', ''),
        ('sensibilite', 'Quelle est leur sensibilité ?', 'Les renseignements de santé, financiers, d’identité ou sur des mineurs sont sensibles.'),
        ('conservation_fournisseur', 'Combien de temps le fournisseur les garde-t-il ?', ''),
        ('entrainement', 'Le fournisseur s’en sert-il pour entraîner ses modèles ?', ''))),
    (4, 'Mesures de protection', (
        ('mesures', 'Quelles mesures réduisent le risque ?', 'Le masquage avant l’envoi est appliqué par AxiorHub ; il n’est pas une anonymisation certaine.'),
        ('mesures_autres', 'Autres mesures', ''))),
    (5, 'Conclusion signée et datée', (
        ('conclusion', 'Conclusion de l’évaluation', 'Une protection inadéquate laisse le flux fermé.'),
        ('conditions', 'Conditions ou réserves', ''),
        ('signataire', 'Avocat qui signe l’évaluation', 'Nom et fonction ; la signature est datée et gardée au registre.'))),
)

MESSAGES = {
    'loi25_role_insuffisant': 'Votre rôle ne permet pas cette action (registres de la Loi 25 : administrateur ; évaluation : avocat ou administrateur).',
    'loi25_profil_non_quebecois': 'Ces registres s’appliquent à un cabinet de droit québécois : réglez d’abord le droit applicable du cabinet.',
    'loi25_introuvable': 'Élément introuvable dans les registres de la Loi 25.',
    'loi25_version_perimee': 'Le registre a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'loi25_cle_requise': 'Demande incomplète : rechargez la page.',
    'loi25_champs_invalides': 'Certains champs sont à corriger : voyez les messages sous les champs. Rien n’a été enregistré.',
    'loi25_efvp_signee_figee': 'Cette évaluation est signée : elle ne se modifie plus. Réviser crée une nouvelle évaluation, la signée reste au registre.',
    'loi25_efvp_requise': 'Cabinet québécois : ce fournisseur d’IA externe ne s’active qu’après une évaluation des facteurs relatifs à la vie privée '
                          '(EFVP) signée et favorable pour ce fournisseur (Paramètres › Cabinet › Confidentialité).',
    'loi25_efvp_non_signee': 'L’évaluation liée n’est pas signée, ou elle conclut à une protection inadéquate : le flux reste fermé.',
    'loi25_usage_non_couvert': 'Cet usage n’est pas couvert par l’évaluation liée : complétez-la ou faites-en une nouvelle.',
    'loi25_entente_requise': 'Hors du Québec (ailleurs au Canada compris), une entente écrite active avec ce fournisseur est exigée (art. 17).',
    'loi25_lieu_inconnu': 'Lieu de traitement inconnu : l’évaluation ne peut pas conclure à une protection adéquate.',
    'loi25_flux_non_examine': 'Cabinet québécois : ce flux vers l’extérieur n’a pas été examiné et autorisé (évaluation et, hors du Québec, entente écrite) : '
                              'il reste fermé.',
    'loi25_avis_requis': 'Risque de préjudice sérieux : indiquez la date de l’avis à la Commission d’accès à l’information et aux personnes concernées '
                         'avant de clore l’incident.',
    'loi25_requete_trop_longue': 'Demande trop longue.',
    'loi25_enregistre': 'Enregistré au registre.',
}
STATUTS_HTTP = {'loi25_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'loi25_introuvable': '404 Not Found',
                'loi25_version_perimee': '409 Conflict', 'loi25_requete_trop_longue': '413 Payload Too Large'}

_PRETS = set()


class Invalide(Stop):
    """Refus avec un message par champ (formulaires)."""

    def __init__(self, champs):
        super().__init__('loi25_champs_invalides')
        self.champs = champs


# ------------------------------------------------------------------------------------------------ schéma
def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _aujourdhui():
    return date.today().isoformat()


def _cle_ok(cle):
    return bool(re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')))


def _texte(v, maxi=400):
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', '', str(v or '')).strip()[:maxi]


def _jour(v):
    v = str(v or '').strip()
    if not v:
        return ''
    try:
        return date.fromisoformat(v).isoformat()
    except ValueError:
        return None


def _coches(v, permis):
    if isinstance(v, dict):
        v = [k for k, x in v.items() if x is True or str(x).lower() in ('1', 'true', 'on', 'oui')]
    elif isinstance(v, str):
        v = [x.strip() for x in v.split(',') if x.strip()]
    if not isinstance(v, (list, tuple)):
        return []
    return [k for k in permis if k in v]


def _ident(v):
    v = str(v or '').strip().lower()
    return v if re.fullmatch(r'[a-z0-9][a-z0-9_.:-]{0,79}', v) else ''


def _oui(v):
    return v is True or str(v).lower() in ('1', 'true', 'oui', 'on')


# ------------------------------------------------------------------------------------------------ profil
def droit_cabinet(desk):
    try:
        from .juridiction56120 import droit_cabinet as dc
        return dc(desk)
    except Exception:   # noqa: BLE001
        return 'FR'


def quebecois(desk):
    return droit_cabinet(desk) == DROIT_QC


def gouvernance(desk):
    brut = desk.settings(SETTING_GOUV, None)
    brut = brut if isinstance(brut, dict) else {}
    out = {k: str(brut.get(k) or '') for k in ('responsable_nom', 'responsable_titre', 'responsable_courriel', 'delegation_le', 'politique_reference',
                                                'politique_le', 'hebergement_lieu', 'hebergeur', 'modifie_par', 'modifie_le', 'cle')}
    out['delegation_ecrite'] = brut.get('delegation_ecrite') is True
    out['publie_site'] = brut.get('publie_site') is True
    out['version'] = int(brut.get('version') or 0) if str(brut.get('version') or '0').isdigit() else 0
    return out


def _acteur_peut(role, action):
    if action == 'efvp':
        return role in ('administrateur', 'avocat')
    return role == 'administrateur'


# ------------------------------------------------------------------------------------------------ lectures
def _lignes(desk, table, ordre='rowid DESC', ou='', args=()):
    ensure_schema(desk)
    cur = desk.db.execute('SELECT * FROM %s %s ORDER BY %s' % (table, ('WHERE ' + ou) if ou else '', ordre), args)
    noms = [d[0] for d in cur.description]
    return [dict(zip(noms, r)) for r in cur.fetchall()]


def _une(desk, table, ident):
    rows = _lignes(desk, table, ou='id=?', args=(str(ident or ''),))
    return rows[0] if rows else None


def efvp(desk, ident):
    r = _une(desk, 'loi25_efvp56120', ident)
    if r is None:
        return None
    r['donnees'] = json.loads(r.pop('donnees_json') or '{}')
    return r


def evaluations(desk):
    out = []
    for r in _lignes(desk, 'loi25_efvp56120'):
        r['donnees'] = json.loads(r.pop('donnees_json') or '{}')
        out.append(r)
    return out


def efvp_favorable(desk, fournisseur, usage=None):
    """Évaluation signée, favorable, non révoquée ni remplacée, pour ce fournisseur (et cet usage s'il est donné) ; ``None`` sinon."""
    for r in evaluations(desk):
        if r['fournisseur'] == fournisseur and r['statut'] == 'signee' and r['conclusion'] in FAVORABLES and (
                usage is None or usage in (r['donnees'].get('usages') or [])):
            return r
    return None


def ententes(desk):
    out = []
    for r in _lignes(desk, 'loi25_ententes56120'):
        r['clauses'] = json.loads(r.pop('clauses_json') or '[]')
        out.append(r)
    return out


def _entente_active(r, aujourdhui=None):
    return bool(r) and r.get('statut') == 'active' and (not r.get('echeance') or r['echeance'] >= (aujourdhui or _aujourdhui()))


def flux(desk):
    return _lignes(desk, 'loi25_flux56120', ordre='fournisseur, usage')


def incidents(desk):
    out = []
    for r in _lignes(desk, 'loi25_incidents56120'):
        r['donnees'] = json.loads(r.pop('donnees_json') or '{}')
        out.append(r)
    return out


def demandes(desk):
    out = []
    for r in _lignes(desk, 'loi25_demandes56120'):
        r['en_retard'] = r['statut'] == 'a_traiter' and r['echeance'] < _aujourdhui()
        out.append(r)
    return out


def etat_flux(desk, fournisseur, usage, aujourdhui=None):
    """``(ouvert, motif)`` d'un flux d'après les registres (lecture par le bureau ; la même règle que ``motif_sortie``)."""
    ligne = _une(desk, 'loi25_flux56120', '%s:%s' % (fournisseur, usage))
    return _regle_flux(ligne, efvp(desk, ligne['efvp']) if ligne and ligne['efvp'] else None,
                       _une(desk, 'loi25_ententes56120', ligne['entente']) if ligne and ligne['entente'] else None, aujourdhui)


def _regle_flux(ligne, ev, entente, aujourdhui=None):
    if not ligne or ligne.get('statut') != 'autorise':
        return False, 'loi25_flux_non_examine'
    if not ev or ev.get('statut') != 'signee' or ev.get('conclusion') not in FAVORABLES or ev.get('fournisseur', ligne.get('fournisseur')) != ligne.get('fournisseur'):
        return False, 'loi25_efvp_non_signee'
    usages = (ev.get('donnees') or {}).get('usages') or []
    if ligne.get('usage') not in usages:
        return False, 'loi25_usage_non_couvert'
    if ligne.get('lieu') != 'quebec' and not (_entente_active(entente, aujourdhui) and entente.get('fournisseur') == ligne.get('fournisseur')):
        return False, 'loi25_entente_requise'
    return True, ''


# ------------------------------------------------------------------------------------------------ contrôle des sorties (data_policy5689)
def _lire_ro(state_dir):
    chemin = Path(str(state_dir or '')) / 'desk.sqlite3'
    if not state_dir or not chemin.is_file():
        return None
    return sqlite3.connect(chemin.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)


def _droit_depuis(db):
    rows = dict(db.execute('SELECT key, value FROM settings WHERE key IN (?,?)', ('juridiction56120:cabinet', 'bibliotheque5640:droit')).fetchall())
    try:
        brut = json.loads(rows.get('juridiction56120:cabinet') or 'null')
    except ValueError:
        brut = None
    if isinstance(brut, dict) and brut.get('droit'):
        return str(brut['droit'])
    try:
        ancien = json.loads(rows.get('bibliotheque5640:droit') or '""')
    except ValueError:
        ancien = ''
    from .juridiction56120 import _migrer, DROITS_PRIS_EN_CHARGE, DROIT_PAR_DEFAUT
    ancien = _migrer(ancien)
    return ancien if ancien in DROITS_PRIS_EN_CHARGE else DROIT_PAR_DEFAUT


def motif_sortie(state_dir, outil, destination, public_sans_donnee=False):
    """Point appelé par ``data_policy5689.evaluer`` pour toute destination NON locale : ``None`` si la sortie est permise au regard de la
    Loi 25, sinon le motif (``loi25_flux_non_examine``, ``loi25_efvp_non_signee``, ``loi25_usage_non_couvert``, ``loi25_entente_requise``).

    Cabinet d'un autre droit : ``None`` (rien ne change). Flux sans renseignement personnel par nature (mise à jour, météo) : ``None``.
    Recherche publique sans aucune donnée de dossier vers une source publique admise : ``None`` (aucune communication de renseignement).
    Réglage du droit illisible : ``None`` ici (la politique des données, relue juste avant, bloque déjà une base illisible)."""
    if outil in SANS_RENSEIGNEMENT:
        return None
    try:
        db = _lire_ro(state_dir)
    except sqlite3.Error:
        return None
    if db is None:
        return None
    try:
        try:
            droit = _droit_depuis(db)
        except sqlite3.Error:
            return None
        if droit != DROIT_QC:
            return None
        if public_sans_donnee and outil in RECHERCHE:
            return None
        usage = USAGE_OUTIL.get(outil, 'autre')
        try:
            ligne = db.execute('SELECT * FROM loi25_flux56120 WHERE id=?', ('%s:%s' % (destination, usage),)).fetchone()
            noms = [d[0] for d in db.execute('SELECT * FROM loi25_flux56120 LIMIT 0').description]
        except sqlite3.OperationalError:
            return 'loi25_flux_non_examine'          # registre jamais créé : aucun flux examiné
        if ligne is None:
            return 'loi25_flux_non_examine'
        ligne = dict(zip(noms, ligne))
        ev = entente = None
        if ligne['efvp']:
            r = db.execute('SELECT statut, conclusion, donnees_json, fournisseur FROM loi25_efvp56120 WHERE id=?', (ligne['efvp'],)).fetchone()
            if r:
                ev = {'statut': r[0], 'conclusion': r[1], 'donnees': json.loads(r[2] or '{}'), 'fournisseur': r[3]}
                if ev['fournisseur'] != ligne['fournisseur']:
                    ev = None
        if ligne['entente']:
            r = db.execute('SELECT statut, echeance, fournisseur FROM loi25_ententes56120 WHERE id=?', (ligne['entente'],)).fetchone()
            if r:
                entente = {'statut': r[0], 'echeance': r[1], 'fournisseur': r[2]}
        ouvert, motif = _regle_flux(ligne, ev, entente)
        return None if ouvert else motif
    except (sqlite3.Error, ValueError):
        return 'loi25_flux_non_examine'               # registre illisible pour un cabinet québécois : fermé
    finally:
        db.close()


def exiger_activation(desk, provider_id, cfg=None):
    """Activation d'un fournisseur d'IA externe : pour un cabinet québécois, EFVP signée et favorable pour ce fournisseur (usage « ia »)."""
    if not quebecois(desk):
        return None
    try:
        from .moteur56118 import est_local
        if est_local(cfg or {}):
            return None
    except Exception:   # noqa: BLE001
        pass
    if efvp_favorable(desk, str(provider_id or ''), 'ia') is None:
        raise Stop('loi25_efvp_requise')
    return True


# ------------------------------------------------------------------------------------------------ écritures (communes)
def _ecrire(desk, owner, table, ident, data, valeurs, audit, creer=True):
    """Écriture versionnée : ``version`` attendue (409), ``cle`` d'idempotence, point de contrôle de la pause, journal d'audit sans contenu.
    ``valeurs`` : colonnes → valeur (sans ``version``, ``cle``)."""
    ensure_schema(desk)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('loi25_cle_requise')
    actuel = _une(desk, table, ident) if ident else None
    if actuel and actuel.get('cle') == cle:
        return actuel, False
    if ident and actuel is None and not creer:
        raise Stop('loi25_introuvable')
    version = int(actuel['version']) if actuel else 0
    try:
        attendue = int(data.get('version', version) if data.get('version') not in (None, '') else 0)
    except (TypeError, ValueError):
        raise Stop('loi25_version_perimee') from None
    if attendue != version:
        raise Stop('loi25_version_perimee')
    from .pause5629 import checkpoint
    checkpoint(desk)
    valeurs = dict(valeurs, version=version + 1, cle=cle)
    if actuel:
        desk.db.execute('UPDATE %s SET %s WHERE id=?' % (table, ', '.join('%s=?' % k for k in valeurs)), list(valeurs.values()) + [ident])
    else:
        valeurs = dict(valeurs, id=ident)
        desk.db.execute('INSERT INTO %s(%s) VALUES(%s)' % (table, ', '.join(valeurs), ', '.join('?' for _ in valeurs)), list(valeurs.values()))
    desk.db.commit()
    desk.audit(audit[0], dict(audit[1], version=version + 1, owner=str(owner or '')[:120]))
    return _une(desk, table, ident), True


def _numero(desk, table, prefixe):
    annee = date.today().year
    n = desk.db.execute('SELECT COUNT(*) FROM %s WHERE numero LIKE ?' % table, ('%s-%d-%%' % (prefixe, annee),)).fetchone()[0]
    return '%s-%d-%03d' % (prefixe, annee, n + 1)


def _exiger_qc(desk):
    if not quebecois(desk):
        raise Stop('loi25_profil_non_quebecois')


# ------------------------------------------------------------------------------------------------ gouvernance
def enregistrer_gouvernance(desk, owner, role, data):
    if not _acteur_peut(role, 'gouvernance'):
        raise Stop('loi25_role_insuffisant')
    actuel = gouvernance(desk)
    cle = str(data.get('cle') or '')
    if not _cle_ok(cle):
        raise Stop('loi25_cle_requise')
    if actuel['cle'] == cle:
        return {**actuel, 'message': MESSAGES['loi25_enregistre']}
    try:
        attendue = int(data.get('version') or 0)
    except (TypeError, ValueError):
        raise Stop('loi25_version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('loi25_version_perimee')
    err = {}
    nom = _texte(data.get('responsable_nom'), 120)
    if not nom:
        err['responsable_nom'] = 'Indiquez le responsable de la protection des renseignements personnels (art. 3.1).'
    courriel = _texte(data.get('responsable_courriel'), 160)
    if courriel and not re.fullmatch(r'[^@\s]{1,64}@[^@\s]{1,120}\.[A-Za-z]{2,24}', courriel):
        err['responsable_courriel'] = 'Adresse de courriel invalide.'
    delegation_le, politique_le = _jour(data.get('delegation_le')), _jour(data.get('politique_le'))
    if delegation_le is None:
        err['delegation_le'] = 'Date au format AAAA-MM-JJ.'
    if politique_le is None:
        err['politique_le'] = 'Date au format AAAA-MM-JJ.'
    lieu = str(data.get('hebergement_lieu') or '')
    if lieu and lieu not in LIEUX_CHOIX:
        err['hebergement_lieu'] = 'Choisissez un lieu dans la liste.'
    if _oui(data.get('delegation_ecrite')) and not delegation_le:
        err['delegation_le'] = 'Indiquez la date de la délégation écrite.'
    if err:
        raise Invalide(err)
    from .pause5629 import checkpoint
    checkpoint(desk)
    nouveau = {'responsable_nom': nom, 'responsable_titre': _texte(data.get('responsable_titre'), 120), 'responsable_courriel': courriel,
               'delegation_ecrite': _oui(data.get('delegation_ecrite')), 'delegation_le': delegation_le or '', 'publie_site': _oui(data.get('publie_site')),
               'politique_reference': _texte(data.get('politique_reference'), 300), 'politique_le': politique_le or '', 'hebergement_lieu': lieu,
               'hebergeur': _texte(data.get('hebergeur'), 160), 'version': actuel['version'] + 1, 'cle': cle, 'modifie_par': str(owner or '')[:120],
               'modifie_le': _maintenant()}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING_GOUV, json.dumps(nouveau, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('loi25_56120_gouvernance', {'version': nouveau['version'], 'owner': str(owner or '')[:120],
                                           'rubriques': sorted(k for k in nouveau if nouveau[k] != actuel.get(k) and k not in ('version', 'cle', 'modifie_le', 'modifie_par'))})
    return {**gouvernance(desk), 'message': 'Gouvernance enregistrée.'}


# ------------------------------------------------------------------------------------------------ EFVP
def _lire_efvp(data):
    d = {'fournisseur': _ident(data.get('fournisseur')), 'fournisseur_nom': _texte(data.get('fournisseur_nom'), 120),
         'finalite': _texte(data.get('finalite'), 800), 'usages': _coches(data.get('usages'), USAGES),
         'pays_traitement': _texte(data.get('pays_traitement'), 80), 'pays_stockage': _texte(data.get('pays_stockage'), 80),
         'lieu': str(data.get('lieu') or '') if str(data.get('lieu') or '') in LIEUX_CHOIX else '',
         'sous_traitants': _texte(data.get('sous_traitants'), 1200), 'regime_juridique': _texte(data.get('regime_juridique'), 2000),
         'donnees': _coches(data.get('donnees'), DONNEES), 'sensibilite': str(data.get('sensibilite') or '') if str(data.get('sensibilite') or '') in SENSIBILITES else '',
         'conservation_fournisseur': _texte(data.get('conservation_fournisseur'), 300),
         'entrainement': str(data.get('entrainement') or '') if str(data.get('entrainement') or '') in ENTRAINEMENT else '',
         'mesures': _coches(data.get('mesures'), MESURES), 'mesures_autres': _texte(data.get('mesures_autres'), 800),
         'conclusion': str(data.get('conclusion') or '') if str(data.get('conclusion') or '') in CONCLUSIONS else '',
         'conditions': _texte(data.get('conditions'), 1200), 'signataire': _texte(data.get('signataire'), 160)}
    return d


def manquants_signature(d):
    """Champs qui empêchent la signature : {champ: message}. Une évaluation incomplète reste un brouillon."""
    err = {}
    for champ, msg in (('fournisseur', 'Indiquez le fournisseur évalué.'), ('finalite', 'Décrivez la finalité.'),
                       ('pays_traitement', 'Indiquez le pays de traitement (« inconnu » si le contrat ne le dit pas).'),
                       ('lieu', 'Situez le traitement par rapport au Québec.'), ('sous_traitants', 'Indiquez les sous-traitants (ou « aucun »).'),
                       ('sensibilite', 'Indiquez la sensibilité.'), ('entrainement', 'Répondez à la question de l’entraînement.'),
                       ('conclusion', 'Choisissez la conclusion.'), ('signataire', 'Indiquez l’avocat qui signe.')):
        if not d.get(champ):
            err[champ] = msg
    if not d['usages']:
        err['usages'] = 'Cochez au moins un usage.'
    if not d['donnees']:
        err['donnees'] = 'Cochez les renseignements qui partiraient (ou « aucun »).'
    if not d['mesures'] and not d['mesures_autres']:
        err['mesures'] = 'Indiquez au moins une mesure de protection.'
    if d['lieu'] and d['lieu'] != 'quebec' and not d['regime_juridique']:
        err['regime_juridique'] = 'Hors du Québec, appréciez le régime juridique de l’État destinataire (art. 17).'
    if d['lieu'] == 'inconnu' and d['conclusion'] in FAVORABLES:
        err['conclusion'] = MESSAGES['loi25_lieu_inconnu']
    if set(d['donnees']) & set(SENSIBLES) and d['sensibilite'] == 'faible':
        err['sensibilite'] = 'Des renseignements sensibles sont cochés : la sensibilité ne peut pas être « faible ».'
    return err


def _empreinte(d):
    return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


def enregistrer_efvp(desk, owner, role, data):
    """Brouillon (création ou mise à jour) ou signature (``signer`` coché). ``remplace`` : évaluation signée qu'une révision remplace."""
    if not _acteur_peut(role, 'efvp'):
        raise Stop('loi25_role_insuffisant')
    _exiger_qc(desk)
    ensure_schema(desk)
    ident = _ident(data.get('id')) or ''
    actuel = efvp(desk, ident) if ident else None
    if ident and actuel is None:
        raise Stop('loi25_introuvable')
    if actuel and actuel['statut'] != 'brouillon' and actuel.get('cle') != str(data.get('cle') or ''):
        raise Stop('loi25_efvp_signee_figee')
    d = _lire_efvp(data)
    if not d['fournisseur']:
        raise Invalide({'fournisseur': 'Indiquez le fournisseur évalué (lettres, chiffres, tirets).'})
    signer = _oui(data.get('signer'))
    if signer:
        err = manquants_signature(d)
        if err:
            raise Invalide(err)
    remplace = _ident(data.get('remplace')) if not actuel else actuel['remplace']
    if remplace:
        ancienne = efvp(desk, remplace)
        if ancienne is None or ancienne['fournisseur'] != d['fournisseur']:
            raise Invalide({'fournisseur': 'Une révision porte sur le même fournisseur que l’évaluation remplacée.'})
    ident = ident or 'efvp-' + secrets.token_hex(8)
    maintenant = _maintenant()
    valeurs = {'fournisseur': d['fournisseur'], 'donnees_json': json.dumps(d, ensure_ascii=False), 'conclusion': d['conclusion'], 'lieu': d['lieu'],
               'remplace': remplace or '', 'modifie_le': maintenant}
    if not actuel:
        valeurs.update(cree_par=str(owner or '')[:120], cree_le=maintenant)
    if signer:
        valeurs.update(statut='signee', signe_par=d['signataire'], signe_compte=str(owner or '')[:120], signe_le=maintenant, empreinte=_empreinte(d))
    ligne, ecrit = _ecrire(desk, owner, 'loi25_efvp56120', ident, data, valeurs,
                           ('loi25_56120_efvp', {'id': ident, 'fournisseur': d['fournisseur'], 'signee': signer, 'conclusion': d['conclusion']}))
    if ecrit and signer and remplace:
        desk.db.execute("UPDATE loi25_efvp56120 SET statut='remplacee', modifie_le=? WHERE id=? AND statut='signee'", (maintenant, remplace))
        desk.db.execute('UPDATE loi25_flux56120 SET efvp=? WHERE efvp=?', (ident, remplace))   # les flux suivent la révision signée, revérifiés à chaque sortie
        desk.db.commit()
        desk.audit('loi25_56120_efvp_remplacee', {'id': remplace, 'par': ident})
    out = efvp(desk, ident)
    out['message'] = ('Évaluation signée le %s par %s et gardée au registre.' % (out['signe_le'][:10], out['signe_par']) if out['statut'] == 'signee'
                      else 'Brouillon de l’évaluation enregistré (non signé : aucun flux ne s’ouvre).')
    out['manquants'] = manquants_signature(out['donnees'])
    return out


def revoquer_efvp(desk, owner, role, data):
    if not _acteur_peut(role, 'gouvernance'):
        raise Stop('loi25_role_insuffisant')
    ident = _ident(data.get('id'))
    actuel = efvp(desk, ident)
    if actuel is None:
        raise Stop('loi25_introuvable')
    motif = _texte(data.get('motif'), 400)
    if not motif:
        raise Invalide({'motif': 'Indiquez le motif de la révocation.'})
    if actuel['statut'] == 'revoquee':
        return {**actuel, 'message': 'Évaluation déjà révoquée.'}
    # Révocation : mesure restrictive, toujours sur la version en cours (aucun conflit ne peut rouvrir un flux).
    _ecrire(desk, owner, 'loi25_efvp56120', ident, dict(data, version=actuel['version']), {'statut': 'revoquee', 'motif_revocation': motif, 'modifie_le': _maintenant()},
            ('loi25_56120_efvp_revoquee', {'id': ident, 'fournisseur': actuel['fournisseur']}), creer=False)
    return {**efvp(desk, ident), 'message': 'Évaluation révoquée : les flux qui en dépendent sont fermés.'}


# ------------------------------------------------------------------------------------------------ ententes
def enregistrer_entente(desk, owner, role, data):
    if not _acteur_peut(role, 'entente'):
        raise Stop('loi25_role_insuffisant')
    _exiger_qc(desk)
    ensure_schema(desk)
    err = {}
    fournisseur = _ident(data.get('fournisseur'))
    if not fournisseur:
        err['fournisseur'] = 'Indiquez le fournisseur.'
    objet = str(data.get('objet') or '')
    if objet not in OBJETS_ENTENTE:
        err['objet'] = 'Choisissez l’objet de l’entente.'
    reference = _texte(data.get('reference'), 300)
    if not reference:
        err['reference'] = 'Indiquez où l’entente signée est gardée (référence du document).'
    signee_le, echeance = _jour(data.get('signee_le')), _jour(data.get('echeance'))
    if not signee_le:
        err['signee_le'] = 'Date de signature au format AAAA-MM-JJ.'
    if echeance is None:
        err['echeance'] = 'Date au format AAAA-MM-JJ.'
    ev_id = _ident(data.get('efvp'))
    if ev_id:
        ev = efvp(desk, ev_id)
        if ev is None or ev['fournisseur'] != fournisseur:
            err['efvp'] = 'Évaluation inconnue ou d’un autre fournisseur.'
    statut = str(data.get('statut') or 'active')
    if statut not in ('active', 'terminee'):
        err['statut'] = 'État inconnu.'
    if err:
        raise Invalide(err)
    ident = _ident(data.get('id')) or 'ent-' + secrets.token_hex(8)
    valeurs = {'fournisseur': fournisseur, 'efvp': ev_id, 'objet': objet, 'reference': reference, 'signee_le': signee_le, 'echeance': echeance or '',
               'clauses_json': json.dumps(_coches(data.get('clauses'), CLAUSES)), 'statut': statut, 'saisi_par': str(owner or '')[:120], 'saisi_le': _maintenant()}
    _ecrire(desk, owner, 'loi25_ententes56120', ident, data, valeurs, ('loi25_56120_entente', {'id': ident, 'fournisseur': fournisseur, 'objet': objet,
                                                                                            'statut': statut}))
    r = _une(desk, 'loi25_ententes56120', ident)
    return {**r, 'message': 'Entente écrite enregistrée au registre.'}


# ------------------------------------------------------------------------------------------------ flux
def decider_flux(desk, owner, role, data):
    """Autoriser (évaluation signée favorable couvrant l'usage ; hors du Québec : entente active) ou fermer un flux. Fermer est toujours possible."""
    if not _acteur_peut(role, 'flux'):
        raise Stop('loi25_role_insuffisant')
    _exiger_qc(desk)
    ensure_schema(desk)
    fournisseur, usage = _ident(data.get('fournisseur')), str(data.get('usage') or '')
    err = {}
    if not fournisseur:
        err['fournisseur'] = 'Indiquez le fournisseur.'
    if usage not in USAGES:
        err['usage'] = 'Choisissez l’usage.'
    decision = str(data.get('decision') or '')
    if decision not in ('autorise', 'ferme'):
        err['decision'] = 'Choisissez « autoriser » ou « fermer ».'
    if err:
        raise Invalide(err)
    ident = '%s:%s' % (fournisseur, usage)
    ev_id, ent_id, lieu = _ident(data.get('efvp')), _ident(data.get('entente')), ''
    if decision == 'autorise':
        ev = efvp(desk, ev_id) if ev_id else efvp_favorable(desk, fournisseur, usage)
        if ev is None or ev['fournisseur'] != fournisseur or ev['statut'] != 'signee' or ev['conclusion'] not in FAVORABLES:
            raise Invalide({'efvp': MESSAGES['loi25_efvp_non_signee']})
        if usage not in (ev['donnees'].get('usages') or []):
            raise Invalide({'efvp': MESSAGES['loi25_usage_non_couvert']})
        ev_id, lieu = ev['id'], ev['lieu']
        if lieu != 'quebec':
            ent = _une(desk, 'loi25_ententes56120', ent_id) if ent_id else next(
                (x for x in ententes(desk) if x['fournisseur'] == fournisseur and _entente_active(x)), None)
            if not _entente_active(ent) or ent['fournisseur'] != fournisseur:
                raise Invalide({'entente': MESSAGES['loi25_entente_requise']})
            ent_id = ent['id']
    valeurs = {'fournisseur': fournisseur, 'usage': usage, 'lieu': lieu, 'efvp': ev_id if decision == 'autorise' else (ev_id or ''),
               'entente': ent_id if decision == 'autorise' else (ent_id or ''), 'statut': decision, 'motif': _texte(data.get('motif'), 400),
               'decide_par': str(owner or '')[:120], 'decide_le': _maintenant()}
    existant = _une(desk, 'loi25_flux56120', ident)
    # Décision revérifiée entièrement ci-dessus (évaluation, usage, entente) : elle s'applique sur la version en cours du flux.
    _ecrire(desk, owner, 'loi25_flux56120', ident, dict(data, version=existant['version'] if existant else 0), valeurs, ('loi25_56120_flux', {'id': ident, 'decision': decision, 'lieu': lieu}))
    ouvert, motif = etat_flux(desk, fournisseur, usage)
    return {**_une(desk, 'loi25_flux56120', ident), 'ouvert': ouvert, 'motif_ferme': motif,
            'message': ('Flux autorisé : %s, %s.' % (fournisseur, USAGES[usage].lower())) if ouvert else 'Flux fermé.'}


# ------------------------------------------------------------------------------------------------ incidents
def enregistrer_incident(desk, owner, role, data):
    if not _acteur_peut(role, 'incident'):
        raise Stop('loi25_role_insuffisant')
    _exiger_qc(desk)
    ensure_schema(desk)
    err = {}
    connu_le, survenu_le = _jour(data.get('connu_le')), _jour(data.get('survenu_le'))
    avis_cai, avis_personnes = _jour(data.get('avis_cai_le')), _jour(data.get('avis_personnes_le'))
    for champ, v in (('connu_le', connu_le), ('survenu_le', survenu_le), ('avis_cai_le', avis_cai), ('avis_personnes_le', avis_personnes)):
        if v is None:
            err[champ] = 'Date au format AAAA-MM-JJ.'
    if not connu_le and 'connu_le' not in err:
        err['connu_le'] = 'Indiquez la date à laquelle le cabinet a eu connaissance de l’incident.'
    description = _texte(data.get('description'), 1500)
    if not description:
        err['description'] = 'Décrivez l’incident (sans recopier les renseignements eux-mêmes).'
    personnes = str(data.get('personnes') or '').strip()
    if personnes and not personnes.isdigit():
        err['personnes'] = 'Nombre de personnes (laissez vide s’il est inconnu).'
    risque = str(data.get('risque') or 'a_evaluer')
    if risque not in RISQUES:
        err['risque'] = 'Choisissez l’évaluation du risque.'
    statut = str(data.get('statut') or 'ouvert')
    if statut not in ('ouvert', 'clos'):
        err['statut'] = 'État inconnu.'
    if statut == 'clos' and risque == 'a_evaluer':
        err['risque'] = 'Évaluez le risque de préjudice avant de clore l’incident.'
    if statut == 'clos' and risque == 'serieux' and not (avis_cai and avis_personnes):
        err['avis_cai_le'] = MESSAGES['loi25_avis_requis']
    if err:
        raise Invalide(err)
    ident = _ident(data.get('id'))
    actuel = _une(desk, 'loi25_incidents56120', ident) if ident else None
    if ident and actuel is None:
        raise Stop('loi25_introuvable')
    donnees = {'survenu_le': survenu_le or '', 'description': description, 'renseignements': _texte(data.get('renseignements'), 800),
               'personnes': personnes, 'circonstances': _texte(data.get('circonstances'), 1200), 'evaluation': _texte(data.get('evaluation'), 1500),
               'mesures': _texte(data.get('mesures'), 1500), 'responsable_consulte': _oui(data.get('responsable_consulte')),
               'avis_cai_le': avis_cai or '', 'avis_personnes_le': avis_personnes or ''}
    ident = ident or 'inc-' + secrets.token_hex(8)
    valeurs = {'numero': actuel['numero'] if actuel else _numero(desk, 'loi25_incidents56120', 'INC'), 'donnees_json': json.dumps(donnees, ensure_ascii=False),
               'risque': risque, 'statut': statut, 'connu_le': connu_le, 'modifie_le': _maintenant()}
    if not actuel:
        valeurs.update(saisi_par=str(owner or '')[:120], saisi_le=_maintenant())
    _ecrire(desk, owner, 'loi25_incidents56120', ident, data, valeurs, ('loi25_56120_incident', {'id': ident, 'risque': risque, 'statut': statut}))
    r = next(x for x in incidents(desk) if x['id'] == ident)
    alerte = risque == 'serieux' and not avis_cai
    return {**r, 'alerte_avis': alerte, 'message': 'Incident %s inscrit au registre.%s' % (
        r['numero'], ' Risque de préjudice sérieux : avisez la Commission d’accès à l’information et les personnes concernées avec diligence.' if alerte else '')}


# ------------------------------------------------------------------------------------------------ demandes
def enregistrer_demande(desk, owner, role, data):
    if not _acteur_peut(role, 'demande'):
        raise Stop('loi25_role_insuffisant')
    _exiger_qc(desk)
    ensure_schema(desk)
    err = {}
    type_ = str(data.get('type') or '')
    if type_ not in TYPES_DEMANDE:
        err['type'] = 'Choisissez le type de demande.'
    recue_le, repondue_le = _jour(data.get('recue_le')), _jour(data.get('repondue_le'))
    if not recue_le:
        err['recue_le'] = 'Date de réception au format AAAA-MM-JJ.'
    if repondue_le is None:
        err['repondue_le'] = 'Date au format AAAA-MM-JJ.'
    statut = str(data.get('statut') or 'a_traiter')
    if statut not in STATUTS_DEMANDE:
        err['statut'] = 'État inconnu.'
    if statut != 'a_traiter' and not repondue_le and 'repondue_le' not in err:
        err['repondue_le'] = 'Indiquez la date de la réponse.'
    reference = _texte(data.get('reference'), 160)
    if not reference:
        err['reference'] = 'Indiquez une référence interne (évitez le nom complet de la personne).'
    if err:
        raise Invalide(err)
    ident = _ident(data.get('id'))
    actuel = _une(desk, 'loi25_demandes56120', ident) if ident else None
    if ident and actuel is None:
        raise Stop('loi25_introuvable')
    ident = ident or 'dem-' + secrets.token_hex(8)
    echeance = (date.fromisoformat(recue_le) + timedelta(days=DELAI_DEMANDE_JOURS)).isoformat()
    valeurs = {'numero': actuel['numero'] if actuel else _numero(desk, 'loi25_demandes56120', 'DEM'), 'type': type_, 'recue_le': recue_le,
               'echeance': echeance, 'reference': reference, 'statut': statut, 'repondue_le': repondue_le or '', 'suite': _texte(data.get('suite'), 800),
               'modifie_le': _maintenant()}
    if not actuel:
        valeurs.update(saisi_par=str(owner or '')[:120], saisi_le=_maintenant())
    _ecrire(desk, owner, 'loi25_demandes56120', ident, data, valeurs, ('loi25_56120_demande', {'id': ident, 'type': type_, 'statut': statut}))
    r = next(x for x in demandes(desk) if x['id'] == ident)
    return {**r, 'message': 'Demande %s inscrite : réponse attendue au plus tard le %s.' % (r['numero'], r['echeance'])}


# ------------------------------------------------------------------------------------------------ vue « où vont les données »
def _prestataires(desk):
    try:
        from .data_policy5689 import _ouvrir, lisible
        db = _ouvrir(desk.c['state_dir'])
        try:
            return {r['id']: lisible(r) for r in db.execute('SELECT * FROM prestataires5689 ORDER BY id')}
        finally:
            db.close()
    except Exception:   # noqa: BLE001 — registre indisponible : la vue le dit, rien n'est inventé
        return {}


def _fournisseurs_ia(desk):
    out = {}
    try:
        from .ai_gateway import provider_registry
        from .moteur56118 import est_local
        for pid, cfg in sorted(provider_registry(desk.c).items()):
            if est_local(cfg):
                continue
            out[pid] = {'id': pid, 'type': str(cfg.get('type') or ''), 'actif': bool(cfg.get('enabled', True)),
                        'donnees_externes': bool(cfg.get('external_data_allowed'))}
    except Exception:   # noqa: BLE001
        pass
    return out


def vue(desk):
    """Paramètres › Confidentialité : lieux, fournisseurs, flux, restrictions. Lecture seule, aucune valeur inventée."""
    from . import data_policy5689 as dp
    try:
        politique = dp.etat_public(desk)
    except Exception:   # noqa: BLE001
        politique = {'lisible': False}
    g = gouvernance(desk)
    qc = quebecois(desk)
    prest = _prestataires(desk)
    ia = _fournisseurs_ia(desk)
    lignes_flux = []
    for f in flux(desk):
        ouvert, motif = etat_flux(desk, f['fournisseur'], f['usage'])
        lignes_flux.append({**f, 'ouvert': ouvert, 'motif_ferme': motif})
    lieux = [{'quoi': 'Base et documents d’AxiorHub', 'ou': LIEUX.get(g['hebergement_lieu'], 'Non renseigné') + ((' — ' + g['hebergeur']) if g['hebergeur'] else ''),
              'note': 'Serveur du cabinet ; lieu déclaré par l’administrateur (Gouvernance).'}]
    try:
        from .rgpd56113 import services
        for s in services(desk):
            lieux.append({'quoi': s['nom'], 'ou': s['lieu'], 'note': s['usage']})
    except Exception:   # noqa: BLE001
        pass
    for pid, p in prest.items():
        if p.get('admis') or pid in ia:
            lieux.append({'quoi': p.get('nom') or pid, 'ou': 'Traitement : %s ; stockage : %s ; sauvegardes : %s' % (
                p['region_inference_affichage'], p['region_stockage_affichage'], p['region_sauvegarde_affichage']), 'note': 'Registre des prestataires'})
    mode = politique.get('mode') if politique.get('lisible') else 'illisible'

    def restriction(usage, libelle):
        ouverts = [f for f in lignes_flux if f['usage'] == usage and f['ouvert']]
        if mode in ('local_strict', 'illisible'):
            texte = 'Local seulement : la politique des données (%s) interdit tout envoi externe.' % ('mode local strict' if mode == 'local_strict' else 'illisible')
        elif qc and not ouverts:
            texte = 'Local seulement : aucun flux externe examiné et autorisé (Loi 25) ; tout envoi externe est refusé.'
        elif qc:
            texte = 'Flux autorisés : %s.' % ', '.join('%s (%s, évaluation du %s)' % (f['fournisseur'], LIEUX.get(f['lieu'], f['lieu']).lower(),
                                                                                         (efvp(desk, f['efvp']) or {}).get('signe_le', '')[:10]) for f in ouverts)
        else:
            texte = 'Selon la politique des données du cabinet (prestataires admis au registre).'
        return {'usage': usage, 'libelle': libelle, 'texte': texte}
    restrictions = [restriction('ia', 'IA'), restriction('ocr', 'OCR'), restriction('transcription', 'Transcription')]
    try:
        from .sauvegarde5688 import config as _cfg_sauvegarde
        cfg = _cfg_sauvegarde(desk) or {}
        distant = bool((cfg.get('distant') or {}).get('type'))
    except Exception:   # noqa: BLE001
        distant = False
    sv = [f for f in lignes_flux if f['usage'] == 'sauvegarde' and f['ouvert']]
    restrictions.append({'usage': 'sauvegarde', 'libelle': 'Sauvegardes', 'texte': (
        'Archives chiffrées sur le serveur avant tout dépôt (clé du cabinet). ' + (
            ('Dépôt distant : flux examiné (%s).' % ', '.join(f['fournisseur'] for f in sv)) if sv else
            ('Dépôt distant configuré : flux à examiner (Loi 25, art. 17) ; la sauvegarde n’est pas interrompue pour ne pas perdre de données.'
             if distant else 'Aucun dépôt distant déclaré.')))})
    return {'quebecois': qc, 'droit': droit_cabinet(desk), 'politique': politique, 'gouvernance': g, 'lieux': lieux, 'prestataires': prest, 'ia': ia,
            'flux': lignes_flux, 'restrictions': restrictions, 'evaluations': evaluations(desk), 'ententes': ententes(desk),
            'incidents': incidents(desk), 'demandes': demandes(desk)}


def a_faire(desk):
    """Points à traiter (pour la carte et un rappel) : demandes en retard, incidents graves sans avis, responsable non désigné."""
    if not quebecois(desk):
        return []
    out = []
    if not gouvernance(desk)['responsable_nom']:
        out.append('Responsable de la protection des renseignements personnels non désigné (art. 3.1).')
    for d in demandes(desk):
        if d['en_retard']:
            out.append('Demande %s : échéance du %s dépassée.' % (d['numero'], d['echeance']))
    for i in incidents(desk):
        if i['risque'] == 'serieux' and not i['donnees'].get('avis_cai_le'):
            out.append('Incident %s : risque de préjudice sérieux, avis à la Commission non indiqué.' % i['numero'])
    for ev in evaluations(desk):
        if ev['statut'] == 'brouillon':
            out.append('Évaluation de %s : brouillon non signé.' % (ev['donnees'].get('fournisseur_nom') or ev['fournisseur']))
    return out


# ------------------------------------------------------------------------------------------------ export d'une évaluation
def efvp_markdown(desk, ident):
    ev = efvp(desk, ident)
    if ev is None:
        raise Stop('loi25_introuvable')
    d = ev['donnees']

    def liste(cles, ref):
        return ', '.join(ref[k] for k in cles if k in ref) or '—'
    lignes = ['# Évaluation des facteurs relatifs à la vie privée — %s' % (d.get('fournisseur_nom') or ev['fournisseur']), '',
              '> Aide à adapter et à valider par le cabinet (responsable de la protection des renseignements personnels). Loi sur la protection '
              'des renseignements personnels dans le secteur privé (RLRQ c P-39.1), art. 3.3 et 17.', '',
              '- État : %s' % {'brouillon': 'brouillon (non signé)', 'signee': 'signée', 'remplacee': 'remplacée par une révision', 'revoquee': 'révoquée'}.get(ev['statut'], ev['statut']),
              '- Identifiant : %s' % ev['id']]
    for etape, titre, questions in GUIDE:
        lignes += ['', '## Étape %d — %s' % (etape, titre)]
        for champ, question, _ in questions:
            v = d.get(champ)
            if champ == 'usages':
                v = liste(v or [], USAGES)
            elif champ == 'donnees':
                v = liste(v or [], DONNEES)
            elif champ == 'mesures':
                v = liste(v or [], MESURES)
            elif champ == 'lieu':
                v = LIEUX.get(v, '—')
            elif champ == 'sensibilite':
                v = SENSIBILITES.get(v, '—')
            elif champ == 'entrainement':
                v = ENTRAINEMENT.get(v, '—')
            elif champ == 'conclusion':
                v = CONCLUSIONS.get(v, '—')
            lignes.append('- **%s** %s' % (question, v or '—'))
    if ev['statut'] in ('signee', 'remplacee', 'revoquee') and ev['signe_le']:
        lignes += ['', 'Signée par %s le %s (compte %s). Empreinte du contenu : %s.' % (ev['signe_par'], ev['signe_le'][:10], ev['signe_compte'], ev['empreinte'])]
    if ev['motif_revocation']:
        lignes.append('Révoquée : %s' % ev['motif_revocation'])
    return '\n'.join(lignes) + '\n'


# ------------------------------------------------------------------------------------------------ écrans
def _opt(valeurs, actuel, vide=None):
    out = '<option value="">%s</option>' % e(vide) if vide is not None else ''
    return out + ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in valeurs.items())


def _cases(nom, valeurs, coches):
    return ''.join('<label class="l25-case"><input type="checkbox" name="%s.%s"%s> <span>%s</span></label>' % (
        e(nom, quote=True), e(k, quote=True), ' checked' if k in (coches or ()) else '', e(v)) for k, v in valeurs.items())


def _champ(lib, nom, valeur='', aide='', type_='text', maxi=300, zone=False):
    aide_html = '<span class="l25-aide">%s</span>' % e(aide) if aide else ''
    if zone:
        controle = '<textarea name="%s" maxlength="%d" rows="3">%s</textarea>' % (e(nom, quote=True), maxi, e(valeur))
    else:
        controle = '<input type="%s" name="%s" value="%s" maxlength="%d"%s>' % (type_, e(nom, quote=True), e(valeur, quote=True), maxi,
                                                                              ' placeholder="AAAA-MM-JJ" pattern="\\d{4}-\\d{2}-\\d{2}"' if type_ == 'date-texte' else '')
        controle = controle.replace('type="date-texte"', 'type="text" inputmode="numeric"')
    return ('<label class="d98-champ l25-champ">%s%s%s<span class="d97-erreur" data-erreur="%s" role="alert"></span></label>' % (
        e(lib), aide_html, controle, e(nom, quote=True)))


def _select(lib, nom, valeurs, actuel, vide='Choisir…', aide=''):
    aide_html = '<span class="l25-aide">%s</span>' % e(aide) if aide else ''
    return ('<label class="d98-champ l25-champ">%s%s<select name="%s">%s</select><span class="d97-erreur" data-erreur="%s" role="alert"></span></label>' % (
        e(lib), aide_html, e(nom, quote=True), _opt(valeurs, actuel, vide), e(nom, quote=True)))


def _form(action, corps, bouton, version=0, cle_extra='', classe=''):
    return ('<form class="d97-form d98-form l25-form %s" data-d97-api="%s%s" data-d97-apres="recharger" novalidate>'
            '<input type="hidden" name="cle" value="%s"><input type="hidden" name="version" value="%d">%s%s'
            '<div class="d98-actions"><button class="ax-btn" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
        e(classe, quote=True), e(PREFIXE, quote=True), e(action, quote=True), secrets.token_hex(12), version, cle_extra, corps, e(bouton))


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def _guide_html(desk, donnees=None, ev_id='', version=0, remplace=''):
    d = donnees or {}
    fige = bool(ev_id or remplace)
    prest = _prestataires(desk)
    ia = _fournisseurs_ia(desk)
    connus = sorted(set(prest) | set(ia))
    liste = '<datalist id="l25-fournisseurs">%s</datalist>' % ''.join('<option value="%s">' % e(x, quote=True) for x in connus)
    etapes = []
    for etape, titre, questions in GUIDE:
        champs = ''
        for champ, question, aide in questions:
            v = d.get(champ, '')
            if champ == 'usages':
                champs += '<fieldset class="l25-groupe"><legend>%s</legend>%s<span class="d97-erreur" data-erreur="usages" role="alert"></span></fieldset>' % (
                    e(question), _cases('usages', USAGES, v or []))
            elif champ == 'donnees':
                champs += '<fieldset class="l25-groupe"><legend>%s</legend>%s<span class="d97-erreur" data-erreur="donnees" role="alert"></span></fieldset>' % (
                    e(question), _cases('donnees', DONNEES, v or []))
            elif champ == 'mesures':
                champs += ('<fieldset class="l25-groupe"><legend>%s</legend><span class="l25-aide">%s</span>%s<span class="d97-erreur" data-erreur="mesures" '
                           'role="alert"></span></fieldset>') % (e(question), e(aide), _cases('mesures', MESURES, v or []))
            elif champ == 'lieu':
                champs += _select(question, 'lieu', {k: LIEUX[k] for k in LIEUX_CHOIX}, v, aide=aide)
            elif champ == 'sensibilite':
                champs += _select(question, 'sensibilite', SENSIBILITES, v, aide=aide)
            elif champ == 'entrainement':
                champs += _select(question, 'entrainement', ENTRAINEMENT, v, aide=aide)
            elif champ == 'conclusion':
                champs += _select(question, 'conclusion', CONCLUSIONS, v, aide=aide)
            elif champ == 'fournisseur':
                champs += ('<label class="d98-champ l25-champ">%s<span class="l25-aide">%s</span><input type="text" name="fournisseur" list="l25-fournisseurs" '
                           'value="%s" maxlength="80"%s><span class="d97-erreur" data-erreur="fournisseur" role="alert"></span></label>') % (
                    e(question), e(aide), e(v, quote=True), ' readonly' if fige else '')
            elif champ in ('finalite', 'sous_traitants', 'regime_juridique', 'mesures_autres', 'conditions'):
                champs += _champ(question, champ, v, aide, zone=True, maxi=2000)
            else:
                champs += _champ(question, champ, v, aide, maxi=160)
        etapes.append('<fieldset class="l25-etape" data-l25-etape="%d"><legend>Étape %d sur %d : %s</legend>%s</fieldset>' % (
            etape, etape, len(GUIDE), e(titre), champs))
    signer = ('<label class="l25-case l25-signer"><input type="checkbox" name="signer"> <span>Je signe et date cette évaluation : elle sera figée et '
              'gardée au registre.</span></label>')
    extra = (_cache('id', ev_id) if ev_id else '') + (_cache('remplace', remplace) if remplace else '')
    return liste + _form('efvp', ''.join(etapes) + signer, 'Enregistrer', version, extra, 'l25-guide')


def _table(entetes, lignes, legende):
    if not lignes:
        return ''
    return ('<div class="l25-table-zone"><table class="vf-table l25-table"><caption>%s</caption><thead><tr>%s</tr></thead><tbody>%s</tbody></table></div>' % (
        e(legende), ''.join('<th scope="col">%s</th>' % e(h) for h in entetes), ''.join(
            '<tr>%s</tr>' % ''.join(('<th scope="row">%s</th>' if i == 0 else '<td>%s</td>') % c for i, c in enumerate(l)) for l in lignes)))


def section_html(desk, prefix, role, args=None):
    """Paramètres › Cabinet › Confidentialité (Loi 25 pour un cabinet québécois ; vue des données pour tous). Formulaires : administrateur ;
    évaluation : avocat ou administrateur ; lecture pour les autres rôles."""
    args = args or {}
    v = vue(desk)
    admin = role == 'administrateur'
    peut_efvp = role in ('administrateur', 'avocat')
    pol = v['politique']
    entete = ('<p class="ax-muted">Où sont stockées et traitées les données, quels fournisseurs interviennent, quels flux ont été examinés et autorisés, '
              'et les restrictions appliquées. Politique des données : <strong>%s</strong>.</p>') % e(pol.get('libelle') or ('illisible : tout est bloqué' if not pol.get('lisible') else ''))
    if v['quebecois']:
        entete += ('<p class="l25-bandeau" role="note" data-l25-profil="CA-QC">Cabinet de droit québécois : la Loi sur la protection des renseignements '
                   'personnels dans le secteur privé (Loi 25) s’applique. Un flux vers l’extérieur reste fermé tant qu’il n’a pas été examiné '
                   '(évaluation des facteurs relatifs à la vie privée et, hors du Québec — ailleurs au Canada compris —, entente écrite). Les obligations '
                   'européennes restent applicables à une activité transfrontalière (rubrique Données et conservation).</p>')
    elif v['droit'] == 'FR':
        entete += ('<p class="ax-muted" data-l25-profil="%s">Profil du cabinet : %s. Les registres de la Loi 25 s’affichent pour un cabinet de droit '
                   'québécois ; le RGPD se gère dans Données et conservation.</p>') % (e(v['droit'], quote=True), e(v['droit']))
    else:                                                      # 5.6.121 (lot PF, M3) : libellé du droit, aucune mention de la Loi 25 hors du Québec
        from .juridiction56120 import libelle_affiche, profil_du_droit
        entete += ('<p class="ax-muted" data-l25-profil="%s">Droit du cabinet : %s. Données personnelles : %s ; leur registre se tient dans Données et '
                   'conservation.</p>') % (e(v['droit'], quote=True), e(libelle_affiche(v['droit'])),
                                          e(profil_du_droit(v['droit']).get('donnees_personnelles') or 'à vérifier pour ce droit'))
    lieux = _table(('Données ou service', 'Lieu de stockage et de traitement', 'Précision'),
                   [(e(l['quoi']), e(l['ou']), e(l['note'])) for l in v['lieux']], 'Où sont les données')
    restrictions = '<ul class="l25-restrictions">%s</ul>' % ''.join('<li data-l25-restriction="%s"><strong>%s</strong> : %s</li>' % (
        e(r['usage'], quote=True), e(r['libelle']), e(r['texte'])) for r in v['restrictions'])
    fournisseurs = _table(('Fournisseur', 'Admis au registre', 'Traitement', 'Conservation'), [
        (e(p.get('nom') or k), 'oui' if p.get('admis') else 'non', e(p['region_inference_affichage']), e(p['conservation_affichage']))
        for k, p in v['prestataires'].items()] + [(e(k), 'fournisseur d’IA ' + ('activé' if x['actif'] else 'non activé'), 'à renseigner dans une évaluation', '—')
                                                  for k, x in v['ia'].items() if k not in v['prestataires']], 'Fournisseurs')
    lignes_flux = []
    for f in v['flux']:
        ev = efvp(desk, f['efvp']) if f['efvp'] else None
        lien = ('<a href="%s">Évaluation du %s</a>' % (e(prefix + '/api440/' + PREFIXE + 'efvp-export?id=' + quote(f['efvp']), quote=True),
                                                       e((ev or {}).get('signe_le', '')[:10] or 'brouillon'))) if ev else '—'
        lignes_flux.append((e(f['fournisseur']), e(USAGES.get(f['usage'], f['usage'])), e(LIEUX.get(f['lieu'], '—')), lien,
                            e(f['entente'] or ('non requise' if f['lieu'] == 'quebec' else '—')),
                            '<span data-l25-flux="%s" data-ouvert="%s">%s</span>' % (e(f['id'], quote=True), '1' if f['ouvert'] else '0',
                                                                                      'autorisé' if f['ouvert'] else 'fermé (%s)' % e(MESSAGES.get(f['motif_ferme'], f['motif_ferme'])))))
    tab_flux = _table(('Fournisseur', 'Usage', 'Lieu', 'Évaluation', 'Entente', 'État'), lignes_flux, 'Flux examinés') or \
        '<p class="ax-muted" data-l25-aucun-flux>Aucun flux examiné : aucun envoi externe n’est permis%s.</p>' % (' (Loi 25)' if v['quebecois'] else '')
    corps = ('<h3>Où sont les données</h3>%s<h3>Restrictions appliquées</h3>%s<h3>Fournisseurs</h3>%s<h3>Flux examinés et autorisés</h3>%s') % (
        lieux, restrictions, fournisseurs or '<p class="ax-muted">Aucun fournisseur au registre.</p>', tab_flux)
    if v['quebecois']:
        corps += _registres_html(desk, prefix, v, admin, peut_efvp, args)
    return ('<section class="ax-card l25" id="confidentialite56120" aria-labelledby="l25-titre"><h2 id="l25-titre">Confidentialité : où vont les données</h2>'
            '%s%s</section>') % (entete, corps)


def _registres_html(desk, prefix, v, admin, peut_efvp, args):
    out = ''
    rappels = a_faire(desk)
    if rappels:
        out += '<div class="l25-rappels" role="status" data-l25-a-faire="%d"><h3>À traiter</h3><ul>%s</ul></div>' % (
            len(rappels), ''.join('<li>%s</li>' % e(x) for x in rappels))
    g = v['gouvernance']
    gouv = ('<dl class="l25-resume"><div><dt>Responsable</dt><dd data-l25-responsable>%s</dd></div><div><dt>Délégation écrite</dt><dd>%s</dd></div>'
            '<div><dt>Publié sur le site</dt><dd>%s</dd></div><div><dt>Politique</dt><dd>%s</dd></div></dl>') % (
        e(g['responsable_nom'] or 'non désigné') + (e(' — ' + g['responsable_titre']) if g['responsable_titre'] else ''),
        e(('oui, le ' + g['delegation_le']) if g['delegation_ecrite'] else 'non'), 'oui' if g['publie_site'] else 'non',
        e((g['politique_reference'] or 'non renseignée') + ((' (' + g['politique_le'] + ')') if g['politique_le'] else '')))
    if admin:
        gouv += _form('gouvernance', _champ('Responsable de la protection des renseignements personnels', 'responsable_nom', g['responsable_nom'],
                                            'Par défaut la personne ayant la plus haute autorité ; délégation possible par écrit (art. 3.1).', maxi=120)
                      + _champ('Titre', 'responsable_titre', g['responsable_titre'], maxi=120)
                      + _champ('Courriel de contact publié', 'responsable_courriel', g['responsable_courriel'], type_='email', maxi=160)
                      + '<label class="l25-case"><input type="checkbox" name="delegation_ecrite"%s> <span>Délégation écrite</span></label>' % (' checked' if g['delegation_ecrite'] else '')
                      + _champ('Date de la délégation', 'delegation_le', g['delegation_le'], type_='date-texte', maxi=10)
                      + '<label class="l25-case"><input type="checkbox" name="publie_site"%s> <span>Titre et coordonnées publiés sur le site du cabinet</span></label>' % (' checked' if g['publie_site'] else '')
                      + _champ('Politiques de gouvernance (référence ou adresse)', 'politique_reference', g['politique_reference'], 'Conservation, destruction, rôles, plaintes (art. 3.2).')
                      + _champ('Date de la politique', 'politique_le', g['politique_le'], type_='date-texte', maxi=10)
                      + _select('Lieu d’hébergement du serveur AxiorHub', 'hebergement_lieu', {k: LIEUX[k] for k in LIEUX_CHOIX}, g['hebergement_lieu'],
                                aide='Un serveur au Québec est recommandé ; ailleurs au Canada aussi demande une évaluation et une entente (art. 17).')
                      + _champ('Hébergeur', 'hebergeur', g['hebergeur'], maxi=160), 'Enregistrer la gouvernance', g['version'])
    out += '<details class="l25-bloc" id="l25-gouvernance"><summary>Responsable et politiques</summary>%s</details>' % gouv
    try:   # 5.6.121 (lot QL) : liste de contrôle de la source publique movahedi.ca, à côté de la gouvernance (chaque point relié à son écran)
        from .vieprivee_ca56121 import bloc_loi25_html as _vpca121
        out += _vpca121(desk, prefix, 'administrateur' if admin else ('avocat' if peut_efvp else 'assistant'))
    except Exception:   # noqa: BLE001 — la source est facultative : son absence n'empêche pas les registres
        pass
    # ---- évaluations
    lignes = []
    for ev in v['evaluations']:
        lien = '<a href="%s">Exporter</a>' % e(prefix + '/api440/' + PREFIXE + 'efvp-export?id=' + quote(ev['id']), quote=True)
        actions = lien
        if peut_efvp and ev['statut'] == 'brouillon':
            actions += ' · <a href="%s">Continuer</a>' % e(prefix + '/parametres?rubrique=cabinet&efvp=' + quote(ev['id']) + '#l25-guide', quote=True)
        if peut_efvp and ev['statut'] == 'signee':
            actions += ' · <a href="%s">Réviser</a>' % e(prefix + '/parametres?rubrique=cabinet&reviser=' + quote(ev['id']) + '#l25-guide', quote=True)
        lignes.append((e(ev['donnees'].get('fournisseur_nom') or ev['fournisseur']),
                       '<span data-l25-efvp="%s" data-statut="%s">%s</span>' % (e(ev['id'], quote=True), e(ev['statut'], quote=True), e(
                           {'brouillon': 'brouillon', 'signee': 'signée', 'remplacee': 'remplacée', 'revoquee': 'révoquée'}.get(ev['statut'], ev['statut']))),
                       e(CONCLUSIONS.get(ev['conclusion'], '—')), e(LIEUX.get(ev['lieu'], '—')),
                       e(('%s, %s' % (ev['signe_par'], ev['signe_le'][:10])) if ev['signe_le'] else '—'), actions))
    evals = _table(('Fournisseur', 'État', 'Conclusion', 'Lieu', 'Signée par', 'Actions'), lignes, 'Évaluations des facteurs relatifs à la vie privée') or \
        '<p class="ax-muted">Aucune évaluation au registre.</p>'
    guide = ''
    if peut_efvp:
        courant = efvp(desk, _ident(args.get('efvp'))) if args.get('efvp') else None
        a_reviser = efvp(desk, _ident(args.get('reviser'))) if args.get('reviser') else None
        if courant and courant['statut'] != 'brouillon':
            courant = None
        if a_reviser and a_reviser['statut'] == 'signee':
            copie = {k: x for k, x in a_reviser['donnees'].items() if k != 'signataire'}
            guide = ('<p class="ax-muted" data-l25-revision>Révision de l’évaluation signée le %s : la signée reste au registre jusqu’à la signature de '
                     'la révision.</p>' % e(a_reviser['signe_le'][:10])) + _guide_html(desk, copie, remplace=a_reviser['id'])
        elif courant:
            guide = _guide_html(desk, courant['donnees'], ev_id=courant['id'], version=courant['version'])
        else:
            fournisseur = _ident(args.get('fournisseur'))
            guide = _guide_html(desk, {'fournisseur': fournisseur} if fournisseur else {})
        guide = ('<details class="l25-bloc" id="l25-guide"%s><summary>Guide de l’évaluation (pas à pas)</summary><p class="ax-muted">Cinq étapes ; '
                 'enregistrez un brouillon à tout moment. Une évaluation signée est figée ; seule une évaluation signée et favorable permet d’activer un '
                 'fournisseur d’IA externe ou d’ouvrir un flux.</p>%s</details>') % (' open' if (courant or a_reviser or args.get('fournisseur')) else '', guide)
    revoquer = ''
    if admin and any(ev['statut'] == 'signee' for ev in v['evaluations']):
        revoquer = _form('efvp-revoquer', _select('Évaluation à révoquer', 'id', {ev['id']: '%s — %s' % (ev['donnees'].get('fournisseur_nom') or ev['fournisseur'], ev['signe_le'][:10])
                                                                                for ev in v['evaluations'] if ev['statut'] == 'signee'}, '')
                         + _champ('Motif', 'motif', '', maxi=400), 'Révoquer', 0, '', 'l25-revoquer')
        revoquer = '<details class="l25-sous"><summary>Révoquer une évaluation</summary>%s</details>' % revoquer
    out += '<details class="l25-bloc" id="l25-evaluations" open><summary>Évaluations des facteurs relatifs à la vie privée</summary>%s%s%s</details>' % (
        evals, guide, revoquer)
    # ---- ententes et flux
    ent_lignes = [(e(x['fournisseur']), e(OBJETS_ENTENTE.get(x['objet'], x['objet'])), e(x['reference']), e(x['signee_le']), e(x['echeance'] or '—'),
                   e('active' if _entente_active(x) else 'terminée ou échue')) for x in v['ententes']]
    ent = _table(('Fournisseur', 'Objet', 'Référence', 'Signée le', 'Échéance', 'État'), ent_lignes, 'Ententes écrites') or '<p class="ax-muted">Aucune entente au registre.</p>'
    if admin:
        signees = {ev['id']: '%s — %s' % (ev['fournisseur'], ev['signe_le'][:10]) for ev in v['evaluations'] if ev['statut'] == 'signee'}
        ent += _form('entente', _champ('Fournisseur', 'fournisseur', '', maxi=80) + _select('Objet', 'objet', OBJETS_ENTENTE, '')
                     + _select('Évaluation liée', 'efvp', signees, '', vide='Aucune')
                     + _champ('Référence du document signé', 'reference', '', 'Où l’entente est gardée (dossier, nom du fichier) ; le document lui-même n’est pas copié ici.')
                     + _champ('Signée le', 'signee_le', '', type_='date-texte', maxi=10) + _champ('Échéance (facultative)', 'echeance', '', type_='date-texte', maxi=10)
                     + '<fieldset class="l25-groupe"><legend>Clauses</legend>%s</fieldset>' % _cases('clauses', CLAUSES, []), 'Enregistrer l’entente', 0, '', 'l25-entente')
        flux_form = _form('flux', _champ('Fournisseur', 'fournisseur', '', maxi=80) + _select('Usage', 'usage', USAGES, '')
                          + _select('Décision', 'decision', {'autorise': 'Autoriser (après examen)', 'ferme': 'Fermer'}, '')
                          + _champ('Motif ou précision', 'motif', '', maxi=400)
                          + '<span class="d97-erreur" data-erreur="efvp" role="alert"></span><span class="d97-erreur" data-erreur="entente" role="alert"></span>',
                          'Enregistrer la décision', 0, '', 'l25-flux')
    else:
        flux_form = ''
    out += ('<details class="l25-bloc" id="l25-ententes"><summary>Ententes écrites (art. 17 et 18.3)</summary>%s</details>'
            '<details class="l25-bloc" id="l25-flux-decider"><summary>Examiner un flux</summary><p class="ax-muted">Un flux s’autorise seulement avec une '
            'évaluation signée et favorable qui couvre l’usage ; hors du Québec, une entente écrite active est aussi exigée. La règle est revérifiée à '
            'chaque envoi.</p>%s</details>') % (ent, flux_form or '<p class="ax-muted">Réservé à l’administrateur.</p>')
    # ---- incidents
    inc_lignes = [(e(i['numero']), e(i['connu_le']), e(RISQUES.get(i['risque'], i['risque'])), e(i['statut']),
                   e(i['donnees'].get('avis_cai_le') or ('à faire' if i['risque'] == 'serieux' else '—'))) for i in v['incidents']]
    inc = _table(('Numéro', 'Connu le', 'Risque', 'État', 'Avis à la Commission'), inc_lignes, 'Registre des incidents de confidentialité') or \
        '<p class="ax-muted" data-l25-aucun-incident>Aucun incident inscrit.</p>'
    if admin:
        inc += _form('incident', _champ('Connu le', 'connu_le', _aujourdhui(), type_='date-texte', maxi=10) + _champ('Survenu le (si connu)', 'survenu_le', '', type_='date-texte', maxi=10)
                     + _champ('Description', 'description', '', 'Sans recopier les renseignements eux-mêmes.', zone=True, maxi=1500)
                     + _champ('Renseignements visés (nature)', 'renseignements', '', zone=True, maxi=800) + _champ('Nombre de personnes (si connu)', 'personnes', '', maxi=9)
                     + _champ('Circonstances', 'circonstances', '', zone=True, maxi=1200)
                     + _select('Risque de préjudice', 'risque', RISQUES, 'a_evaluer', vide=None)
                     + _champ('Évaluation du risque', 'evaluation', '', 'Sensibilité, conséquences appréhendées, probabilité d’utilisation à mauvais escient.', zone=True, maxi=1500)
                     + _champ('Mesures prises pour réduire le risque', 'mesures', '', zone=True, maxi=1500)
                     + '<label class="l25-case"><input type="checkbox" name="responsable_consulte"> <span>Responsable de la protection consulté</span></label>'
                     + _champ('Avis à la Commission d’accès à l’information le', 'avis_cai_le', '', type_='date-texte', maxi=10)
                     + _champ('Avis aux personnes concernées le', 'avis_personnes_le', '', type_='date-texte', maxi=10)
                     + _select('État', 'statut', {'ouvert': 'Ouvert', 'clos': 'Clos'}, 'ouvert', vide=None), 'Inscrire l’incident', 0, '', 'l25-incident')
    try:   # 5.6.121 (lot QL) : règle de notification selon la source publique (la décision reste à l'avocat)
        from .vieprivee_ca56121 import rappel_incident_html as _vpca121i
        inc = _vpca121i(desk) + inc
    except Exception:   # noqa: BLE001
        pass
    out += '<details class="l25-bloc" id="l25-incidents"><summary>Registre des incidents de confidentialité</summary>%s</details>' % inc
    # ---- demandes
    dem_lignes = [(e(d['numero']), e(TYPES_DEMANDE.get(d['type'], d['type'])), e(d['recue_le']),
                   '<span data-l25-echeance="%s"%s>%s</span>' % (e(d['echeance'], quote=True), ' class="l25-retard"' if d['en_retard'] else '',
                                                                  e(d['echeance'] + (' — en retard' if d['en_retard'] else ''))),
                   e(STATUTS_DEMANDE.get(d['statut'], d['statut']))) for d in v['demandes']]
    dem = _table(('Numéro', 'Type', 'Reçue le', 'Réponse au plus tard', 'État'), dem_lignes, 'Demandes d’accès et de rectification') or \
        '<p class="ax-muted">Aucune demande inscrite.</p>'
    dem += ('<p class="ax-muted">Recherche, export (format structuré, art. 27), rectification : <a href="%s">Données d’une personne</a>. Délai de réponse : '
            '30 jours après la réception.</p>') % e(prefix + '/donnees-personne', quote=True)
    if admin:
        dem += _form('demande', _select('Type', 'type', TYPES_DEMANDE, '') + _champ('Reçue le', 'recue_le', _aujourdhui(), type_='date-texte', maxi=10)
                     + _champ('Référence interne', 'reference', '', 'Évitez le nom complet ; la personne se retrouve par « Données d’une personne ».', maxi=160)
                     + _select('État', 'statut', STATUTS_DEMANDE, 'a_traiter', vide=None) + _champ('Répondue le', 'repondue_le', '', type_='date-texte', maxi=10)
                     + _champ('Suite donnée', 'suite', '', zone=True, maxi=800), 'Inscrire la demande', 0, '', 'l25-demande')
    out += '<details class="l25-bloc" id="l25-demandes"><summary>Demandes d’accès et de rectification</summary>%s</details>' % dem
    out += ('<p class="ax-muted l25-conservation">Conservation au Québec : dossiers au moins 7 ans après la fermeture (règlement B-1, r. 5, art. 18), '
            'registres comptables 7 ans (art. 31 et 32) ; durées réglées dans <a href="%s">Données et conservation</a>, sans aucune purge automatique par défaut.</p>') % (
        e(prefix + '/parametres?rubrique=donnees', quote=True))
    return out


# ------------------------------------------------------------------------------------------------ routes
def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in ('etat', 'guide', 'efvp-export') and role in ('administrateur', 'avocat')
    if method != 'POST':
        return False
    if action == 'efvp':
        return role in ('administrateur', 'avocat')
    return action in ('gouvernance', 'efvp-revoquer', 'entente', 'flux', 'incident', 'demande') and role == 'administrateur'


ACTIONS = {'gouvernance': enregistrer_gouvernance, 'efvp': enregistrer_efvp, 'efvp-revoquer': revoquer_efvp, 'entente': enregistrer_entente,
           'flux': decider_flux, 'incident': enregistrer_incident, 'demande': enregistrer_demande}


def api(env, desk, auth, prefix, name, args, method):
    """Routes ``/api440/m56120/loi25/<action>`` : ``etat``, ``guide``, ``efvp-export?id=`` (GET, avocat ou administrateur) ; ``efvp`` (POST, avocat
    ou administrateur) ; ``gouvernance``, ``efvp-revoquer``, ``entente``, ``flux``, ``incident``, ``demande`` (POST, administrateur). CSRF, 409,
    clé d'idempotence, no-store ; chaque refus a un message lisible."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('etat', 'guide', 'efvp-export') + tuple(ACTIONS):
            raise Stop('loi25_introuvable')
        if not allowed(role, method, name):
            raise Stop('loi25_role_insuffisant')
        args = args or {}
        if method in ('GET', 'HEAD'):
            if action == 'guide':
                return out({'etapes': [{'etape': n, 'titre': t, 'questions': [{'champ': c, 'question': q, 'aide': a} for c, q, a in qs]} for n, t, qs in GUIDE],
                            'usages': USAGES, 'lieux': LIEUX, 'donnees': DONNEES, 'mesures': MESURES, 'conclusions': CONCLUSIONS})
            if action == 'efvp-export':
                texte = efvp_markdown(desk, _ident(args.get('id')))
                desk.audit('loi25_56120_efvp_export', {'id': _ident(args.get('id')), 'owner': str(owner or '')[:120]})
                return {'status': '200 OK', 'kind': 'text/markdown; charset=utf-8', 'body': texte.encode('utf-8'),
                        'headers': [('Cache-Control', 'private, no-store'),
                                    ('Content-Disposition', "attachment; filename*=UTF-8''" + quote('evaluation-vie-privee-%s.md' % _ident(args.get('id'))))]}
            v = vue(desk)
            return out({k: v[k] for k in ('quebecois', 'droit', 'gouvernance', 'flux', 'restrictions', 'evaluations', 'ententes', 'incidents', 'demandes')}
                       | {'a_faire': a_faire(desk)})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 24000:
            raise Stop('loi25_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        return out(ACTIONS[action](desk, owner, role, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if isinstance(getattr(ex, 'champs', None), dict) and ex.champs:
            corps['champs'] = ex.champs
        return out(corps, STATUTS_HTTP.get(code, '422 Unprocessable Entity'))

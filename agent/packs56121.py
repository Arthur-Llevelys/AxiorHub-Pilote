"""5.6.121 (lot PK, cahier § 17) : packs de droit — chargeur commun, adaptation par le cabinet, import signé, page « Packs de droit ».

Un pack décrit un droit SANS code : ``agent/data/packs/<DOSSIER>/`` (FR, CA-QC, DE, ES, GB-EAW, US). Pièces :

- ``pack.json`` : en-tête (``schema`` 1, ``piece`` « pack », ``code`` = nom du dossier, ``version`` entière), libellés, niveau (« modules »,
  « ouvert » : règles tirées des textes officiels, non relues par un avocat du pays, ou « cadrage »), relecture (« non relu » par défaut ; « relu » exige un relecteur, une date et la liste des pièces relues), empreintes SHA-256
  de chaque autre pièce, trames déclarées, renvois vers les trames de la bibliothèque ; signature facultative ``pack.sig`` (SSHSIG de
  ``pack.json``, espace de noms des versions, clé de ``signature5661``) ;
- ``profil.json`` et ``cadrage.json`` : écrits par le lot CJ (lus ici seulement ; validés par ``cadrage56121.VALIDATEURS`` s'il est présent) ;
- ``metier.json`` : jours fériés (règles de calcul), taxes et facture, registres (liens guidés), monnaie, délais de procédure (source
  officielle obligatoire pour chacun, relecteur facultatif : sans relecteur, la règle est affichée « à vérifier »), fonctions masquées ou montrées, renvois vers les modules existants (FR, CA-QC) ;
- ``playbook.json`` et ``trames/*.txt`` (format de ``bibliotheque5639`` : ``{{variable}}``, ``[[si …]]`` … ``[[fin]]``, « ## »).

Règles : validation stricte par pièce (types, clés connues, tailles bornées) ; AUCUN code exécuté (JSON et texte seulement) ; aucun chemin
hors du dossier du pack (liens refusés) ; pièce invalide écartée avec un message lisible ; empreintes vérifiées. Une pièce écartée n'empêche
pas les autres de servir ; ``pack.json`` invalide écarte tout le pack (repli : règles par défaut, fonctions françaises masquées hors FR).

Interface : ``charger(code)`` (pack livré), ``etat(desk, code)`` (origine retenue, adaptations, mises à jour proposées), ``piece(desk, code,
nom)`` (version du cabinet si elle existe, sinon l'origine ; ``None`` si absente ou écartée), ``trames(desk, code)``,
``fonction_disponible(desk, fid, matter_id=None)``, ``feries(code, annee, desk=None)``, ``dossier_du_code(code)`` (UK-EAW → GB-EAW).

Adaptation par le cabinet (``packs56121_adaptations``, additive) : chaque enregistrement garde la version d'origine sur laquelle il porte ;
« Rétablir l'origine » ajoute une ligne ; à une mise à jour du logiciel ou à un import, une pièce adaptée n'est JAMAIS écrasée : la nouvelle
origine est « proposée » (garder ma version, ou rétablir l'origine). Import d'un pack nouveau ou mis à jour (``packs56121_imports``) : par un
fichier signé ou par le catalogue signé (même vérification SSHSIG que les versions et le catalogue d'Open WebUI) ; rien n'est appliqué sans
l'accord explicite de l'administrateur. Le profil et le cadrage se règlent dans « Cadrage de l'IA (avancé) » (lot CJ), pas ici.
"""
from datetime import date, datetime, timedelta, timezone
import difflib
from html import escape as e
import hashlib
import io
import json
from pathlib import Path
import re
import sqlite3
import uuid
import zipfile

from .common import Stop

RACINE = Path(__file__).resolve().parent / 'data' / 'packs'
PAGE = '/packs-de-droit'
PREFIXE = 'm56121/packs/'
CODES = ('FR', 'CA-QC', 'DE', 'ES', 'GB-EAW', 'US', 'FI', 'BE', 'CH', 'CA-ON', 'CA-FED')
ALIAS = {'UK-EAW': 'GB-EAW', 'EN': 'GB-EAW', 'GB': 'GB-EAW', 'QC': 'CA-QC'}   # code du droit (juridiction56120, droits56108) → dossier du pack
CODE_INTERNE = {'GB-EAW': 'UK-EAW'}
CODE_RX = re.compile(r'^[A-Z]{2}(?:-[A-Z]{2,3})?$')
TRAME_RX = re.compile(r'^trames/[a-z0-9][a-z0-9_-]{0,60}\.txt$')
EMPREINTE_RX = re.compile(r'^sha256:[0-9a-f]{64}$')
DATE_RX = re.compile(r'^\d{4}-\d{2}-\d{2}$')
URL_RX = re.compile(r'^https://[A-Za-z0-9.-]+(?::\d{1,5})?(?:/[^\s<>"\'@]*)?$')
IDENT_RX = re.compile(r'^[a-z0-9][a-z0-9_]{0,60}$')
MODULE_RX = re.compile(r'^[a-z][a-z0-9_]{1,60}$')
JSON_PIECES = ('pack.json', 'profil.json', 'cadrage.json', 'metier.json', 'playbook.json')
CJ = ('profil.json', 'cadrage.json')
ADAPTABLES = ('metier.json', 'playbook.json')          # plus les trames ; profil et cadrage : « Cadrage de l'IA (avancé) » (lot CJ)
SIGNATURE = 'pack.sig'
MAX_FICHIER = 262_144
MAX_TRAME = 65_536
MAX_TRAMES = 20
MAX_CHAINE = 4000
MAX_LISTE = 200
MAX_CLES = 64
MAX_PROFONDEUR = 8
MAX_ARCHIVE = 2_000_000
MAX_DECOMPRESSE = 4_000_000
MAX_CATALOGUE = 200_000
NATURES = ('acte_juridique', 'acte_procedure', 'consultation', 'correspondance', 'note_interne')
A_FOURNIR = 'à fournir par un relecteur du pays'
CATALOGUE_URL = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/packs-de-droit/packs-catalogue.json'
CATALOGUE_BASE = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/packs-de-droit/'
REGLAGE_CATALOGUE = 'packs56121:catalogue'
# Fonctions logiques (hors du registre « Toutes les fonctions ») que les modules peuvent interroger par ``fonction_disponible``.
LOGIQUES = {
    'rpva_ebarreau': 'RPVA et e-Barreau', 'acte_avocat_electronique': 'Acte d’avocat électronique',
    'controles_siren_tva': 'Contrôles SIREN, SIRET et TVA intracommunautaire', 'modeles_metier_fr': 'Modèles métier français',
    'delais_fr': 'Délais de procédure français', 'carpa': 'CARPA (fonds des clients)', 'registres_fr': 'Registres français (BODACC, INPI, Infogreffe)',
    'delais_qc': 'Délais du Code de procédure civile du Québec', 'taxes_tps_tvq': 'TPS et TVQ', 'fideicommis': 'Compte en fidéicommis',
    'loi25': 'Loi 25 (renseignements personnels)', 'registres_qc': 'Registraire des entreprises du Québec et Corporations Canada',
    # 5.6.121 (lot PF) : prestataires et plateformes françaises (registre des prestataires, facturation)
    'lre_fr': 'Lettres recommandées électroniques françaises (AR24, Maileva, La Poste)',
    'efacture_fr': 'Facturation électronique française (Chorus Pro, SuperPDP, B2Brouter)',
}
FONCTIONS_FRANCAISES = ('rpva_ebarreau', 'acte_avocat_electronique', 'controles_siren_tva', 'modeles_metier_fr', 'delais_fr', 'carpa', 'registres_fr',
                        'formulaires', 'cessions', 'corporate', 'lre_fr', 'efacture_fr')
FONCTIONS_QUEBECOISES = ('delais_qc', 'taxes_tps_tvq', 'fideicommis', 'loi25', 'registres_qc')
# Sources officielles reconnues par le banc d'essai (une autre adresse est signalée, jamais refusée au chargement).
SOURCES_OFFICIELLES = ('gesetze-im-internet.de', 'bmi.bund.de', 'handelsregister.de', 'unternehmensregister.de', 'boe.es', 'rmc.es', 'gov.uk',
                       'service.gov.uk', 'bankofengland.co.uk', 'opm.gov', 'sba.gov', 'sec.gov', 'uscurrency.gov', 'europa.eu', 'legifrance.gouv.fr',
                       'legisquebec.gouv.qc.ca', 'justice.gc.ca', 'bankofcanada.ca', 'snb.ch', 'bj.admin.ch', 'nbb.be', 'economie.fgov.be',
                       'finlex.fi', 'vero.fi', 'prh.fi', 'ytj.fi',   # 5.6.122 (lot FI)
                       # 5.6.132 : Belgique, Suisse (Confédération, cantons, recueil intercantonal LexFind), Canada et Ontario, Länder
                       'fgov.be', 'admin.ch', 'be.ch', 'ge.ch', 'vd.ch', 'vs.ch', 'ne.ch', 'fr.ch', 'jura.ch', 'lexfind.ch', 'canada.ca', 'ontario.ca',
                       'landesrecht-bw.de', 'gesetze-bayern.de', 'berlin.de', 'brandenburg.de', 'bremen.de', 'landesrecht-hamburg.de', 'hessen.de',
                       'landesrecht-mv.de', 'niedersachsen.de', 'nrw.de', 'rlp.de', 'saarland.de', 'sachsen.de', 'sachsen-anhalt.de', 'juris.de',
                       'thueringen.de')

MESSAGES = {
    'role_insuffisant': 'Les packs de droit se règlent par l’administrateur du cabinet.',
    'pack_inconnu': 'Pack de droit inconnu.',
    'piece_inconnue': 'Pièce inconnue pour ce pack.',
    'piece_non_adaptable': 'Cette pièce ne s’adapte pas ici : le profil et le cadrage se règlent dans « Cadrage de l’IA (avancé) ».',
    'piece_invalide': 'Version refusée : la pièce ne respecte pas le schéma du pack. Rien n’a été enregistré.',
    'piece_trop_longue': 'Pièce trop longue : rien n’a été enregistré.',
    'origine_ecartee': 'La pièce d’origine est écartée : corrigez le pack avant de l’adapter.',
    'version_perimee': 'La pièce a changé depuis l’affichage : rechargez la page. Rien n’a été modifié.',
    'rien_a_retablir': 'Aucune version du cabinet à retirer : la pièce suit déjà l’origine.',
    'aucune_mise_a_jour': 'Aucune mise à jour proposée pour cette pièce.',
    'signature_absente': 'Pack non signé : import refusé.',
    'signature_invalide': 'Signature du pack invalide : import refusé.',
    'cle_de_signature_absente': 'Clé de signature des versions absente : import refusé.',
    'archive_invalide': 'Archive du pack illisible ou mal formée : import refusé.',
    'archive_trop_volumineuse': 'Archive du pack trop volumineuse : import refusé.',
    'pack_invalide': 'Le pack importé est invalide (pack.json écarté) : import refusé.',
    'pack_pas_plus_recent': 'Ce pack n’est pas plus récent que celui en service : import refusé.',
    'import_introuvable': 'Import introuvable ou déjà décidé.',
    'accord_requis': 'Cochez « J’ai vérifié le contenu et j’accepte l’import » pour appliquer le pack.',
    'mode_local_strict': 'Mode local strict : le catalogue signé n’est pas consulté.',
    'catalogue_absent': 'Aucun catalogue signé de packs publié pour le moment.',
    'catalogue_non_signe': 'Catalogue des packs publié sans signature : ignoré.',
    'catalogue_signature_invalide': 'Signature du catalogue des packs invalide : catalogue ignoré.',
    'catalogue_altere': 'Catalogue des packs altéré ou mal formé : ignoré.',
    'catalogue_plus_ancien': 'Catalogue des packs plus ancien que celui déjà consulté : ignoré.',
    'catalogue_injoignable': 'Catalogue des packs non joint : réessayez plus tard.',
    'pack_absent_du_catalogue': 'Ce pack ne figure pas dans le catalogue signé.',
    'empreinte_archive_fausse': 'L’archive téléchargée ne correspond pas à l’empreinte du catalogue signé : import refusé.',
    'route_inconnue': 'Action inconnue.',
    'requete_invalide': 'Demande incomplète : rechargez la page.',
    'origine_ou_csrf_refuse': 'Demande refusée : rechargez la page.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'pack_inconnu': '404 Not Found', 'piece_inconnue': '404 Not Found',
           'import_introuvable': '404 Not Found', 'version_perimee': '409 Conflict', 'mode_local_strict': '409 Conflict', 'route_inconnue': '404 Not Found'}
# Messages des pièces écartées (affichés dans la page et par le banc d'essai)
ECARTS = {
    'illisible': 'fichier illisible (UTF-8 ou JSON invalide)',
    'trop_long': 'fichier trop long',
    'lien': 'lien ou fichier hors du dossier du pack refusé',
    'empreinte_absente': 'empreinte absente de pack.json',
    'empreinte_fausse': 'empreinte différente de celle de pack.json (fichier modifié ou corrompu)',
    'non_declaree': 'trame non déclarée dans pack.json',
    'pack_invalide': 'pack.json invalide : pièce non chargée',
    'signature_invalide': 'signature du pack invalide : pièce non chargée',
}

EXPORT = (('cabinet', 'adaptations_des_packs_de_droit', 'packs56121_adaptations', 'desk.sqlite3', None),
          ('cabinet', 'packs_de_droit_importes', 'packs56121_imports', 'desk.sqlite3', None))
SCHEMA = '''CREATE TABLE IF NOT EXISTS packs56121_adaptations(id TEXT PRIMARY KEY, code TEXT NOT NULL, piece TEXT NOT NULL, numero INTEGER NOT NULL,
  nature TEXT NOT NULL, contenu TEXT NOT NULL DEFAULT '', empreinte_origine TEXT NOT NULL DEFAULT '', version_origine INTEGER NOT NULL DEFAULT 0,
  auteur TEXT NOT NULL DEFAULT '', le TEXT NOT NULL DEFAULT '', motif TEXT NOT NULL DEFAULT '', UNIQUE(code, piece, numero));
CREATE INDEX IF NOT EXISTS packs56121_adaptations_piece ON packs56121_adaptations(code, piece, numero);
CREATE TABLE IF NOT EXISTS packs56121_imports(id TEXT PRIMARY KEY, code TEXT NOT NULL, version INTEGER NOT NULL, empreinte TEXT NOT NULL,
  source TEXT NOT NULL, fichiers TEXT NOT NULL, etat TEXT NOT NULL, propose_par TEXT NOT NULL DEFAULT '', propose_le TEXT NOT NULL DEFAULT '',
  decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '', resume TEXT NOT NULL DEFAULT '');'''
_PRETS = set()
_CACHE = {}


def message(code):
    code = str(code or '').split(':')[0]
    return MESSAGES.get(code, MESSAGES['requete_invalide'])


def _maintenant():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _sha(octets):
    return 'sha256:' + hashlib.sha256(octets).hexdigest()


def empreinte_piece(contenu):
    """Empreinte d'une pièce : SHA-256 du contenu, fins de ligne ramenées à LF (une copie extraite sous Windows reste reconnue)."""
    return _sha(bytes(contenu).replace(b'\r\n', b'\n'))


def dossier_du_code(code):
    """Code du droit (``juridiction56120``, ``droits56108`` : UK-EAW…) → nom du dossier du pack (GB-EAW…) ; ``''`` si le code est mal formé."""
    c = str(code or '').strip().upper()
    c = ALIAS.get(c, c)
    return c if CODE_RX.fullmatch(c) else ''


# ================================================================================================ validation
def _borne(v, chemin, erreurs, prof=0):
    """Types JSON simples seulement, tailles bornées (aucune valeur ne peut faire exécuter quoi que ce soit)."""
    if prof > MAX_PROFONDEUR:
        erreurs.append('%s : imbrication trop profonde' % chemin)
    elif isinstance(v, bool) or v is None or isinstance(v, int):
        if isinstance(v, int) and not isinstance(v, bool) and abs(v) > 10 ** 9:
            erreurs.append('%s : nombre hors bornes' % chemin)
    elif isinstance(v, float):
        erreurs.append('%s : nombre décimal non admis (écrire une chaîne)' % chemin)
    elif isinstance(v, str):
        if len(v) > MAX_CHAINE:
            erreurs.append('%s : texte trop long' % chemin)
    elif isinstance(v, list):
        if len(v) > MAX_LISTE:
            erreurs.append('%s : liste trop longue' % chemin)
        for i, x in enumerate(v[:MAX_LISTE]):
            _borne(x, '%s[%d]' % (chemin, i), erreurs, prof + 1)
    elif isinstance(v, dict):
        if len(v) > MAX_CLES:
            erreurs.append('%s : trop de clés' % chemin)
        for k, x in list(v.items())[:MAX_CLES]:
            if not isinstance(k, str) or len(k) > 120:
                erreurs.append('%s : clé invalide' % chemin)
            else:
                _borne(x, '%s.%s' % (chemin, k), erreurs, prof + 1)
    else:
        erreurs.append('%s : type non admis' % chemin)


def _cles(d, connues, obligatoires, chemin, erreurs):
    if not isinstance(d, dict):
        erreurs.append('%s : objet attendu' % chemin)
        return False
    inconnues = sorted(set(d) - set(connues))
    if inconnues:
        erreurs.append('%s : clé inconnue « %s »' % (chemin, inconnues[0]))
    manquantes = [k for k in obligatoires if k not in d]
    if manquantes:
        erreurs.append('%s : clé « %s » manquante' % (chemin, manquantes[0]))
    return True


def _texte(v, maxi=MAX_CHAINE, vide=True):
    return isinstance(v, str) and len(v) <= maxi and (vide or bool(v.strip()))


def _url(v, vide=True):
    return isinstance(v, str) and ((vide and v == '') or (len(v) <= 400 and bool(URL_RX.fullmatch(v))))


def _entete(d, piece, code, erreurs):
    if d.get('schema') != 1 or d.get('piece') != piece or d.get('code') != code:
        erreurs.append('en-tête (schema 1, piece « %s », code %s) attendu' % (piece.split('.')[0], code))
    if not isinstance(d.get('version'), int) or isinstance(d.get('version'), bool) or not 1 <= d['version'] <= 1_000_000:
        erreurs.append('version entière (1 à 1 000 000) attendue')


def valider_pack(d, code):
    erreurs = []
    _borne(d, 'pack', erreurs)
    if not _cles(d, ('schema', 'piece', 'code', 'version', 'libelles', 'langue', 'niveau', 'relecture', 'description', 'renvois_trames', 'trames',
                     'empreintes', 'signature', 'code_interne'),
                 ('schema', 'piece', 'code', 'version', 'libelles', 'niveau', 'relecture', 'empreintes'), 'pack', erreurs):
        return erreurs
    _entete(d, 'pack', code, erreurs)
    lib = d.get('libelles')
    if not isinstance(lib, dict) or not _texte(lib.get('fr'), 160, vide=False) or not all(k in ('fr', 'en', 'de', 'es', 'fi', 'sv') and _texte(v, 160) for k, v in lib.items()):
        erreurs.append('libellés (fr obligatoire ; en, de, es) attendus')
    if 'langue' in d and not (isinstance(d['langue'], str) and re.fullmatch(r'[a-z]{2}', d['langue'])):
        erreurs.append('langue (code à deux lettres) attendue')
    if d.get('niveau') not in NIVEAUX:
        erreurs.append('niveau « modules », « ouvert » ou « cadrage » attendu')
    rel = d.get('relecture')
    if _cles(rel, ('statut', 'par', 'le', 'pieces'), ('statut',), 'relecture', erreurs):
        if rel.get('statut') not in ('non relu', 'relu'):
            erreurs.append('relecture : statut « non relu » ou « relu » attendu')
        elif rel['statut'] == 'relu':   # jamais « relu par » sans relecteur réel nommé, datée et sur des pièces nommées
            if not _texte(rel.get('par'), 160, vide=False) or not (isinstance(rel.get('le'), str) and DATE_RX.fullmatch(rel['le'])) \
                    or not isinstance(rel.get('pieces'), list) or not rel['pieces'] or \
                    not all(isinstance(p, str) and (p in JSON_PIECES or TRAME_RX.fullmatch(p)) for p in rel['pieces']):
                erreurs.append('relecture « relu » : relecteur, date (AAAA-MM-JJ) et pièces relues obligatoires')
        elif any(k in rel for k in ('par', 'le')):
            erreurs.append('relecture « non relu » : aucun relecteur ni date')
    if 'description' in d and not _texte(d['description'], 800):
        erreurs.append('description trop longue')
    emp = d.get('empreintes')
    if not isinstance(emp, dict) or len(emp) > MAX_TRAMES + 6 or not all(
            (k in JSON_PIECES[1:] or TRAME_RX.fullmatch(k)) and isinstance(v, str) and EMPREINTE_RX.fullmatch(v) for k, v in emp.items()):
        erreurs.append('empreintes (pièce → « sha256:… ») attendues')
    rt = d.get('renvois_trames', [])
    if not isinstance(rt, list) or len(rt) > 40 or not all(isinstance(x, str) and IDENT_RX.fullmatch(x) for x in rt):
        erreurs.append('renvois_trames : identifiants de la bibliothèque attendus')
    tr = d.get('trames', {})
    if not isinstance(tr, dict) or len(tr) > MAX_TRAMES:
        erreurs.append('trames : objet attendu')
    else:
        for nom, meta in tr.items():
            if not TRAME_RX.fullmatch(nom):
                erreurs.append('trames : nom « %s » invalide' % nom[:60])
            elif _cles(meta, ('titre', 'langue', 'nature', 'statut_relecture'), ('titre', 'langue', 'nature', 'statut_relecture'), nom, erreurs):
                if not _texte(meta.get('titre'), 160, vide=False) or meta.get('nature') not in NATURES or meta.get('statut_relecture') not in ('non relu', 'relu') \
                        or not (isinstance(meta.get('langue'), str) and re.fullmatch(r'[a-z]{2}', meta['langue'])):
                    erreurs.append('%s : titre, langue, nature (%s) et statut de relecture attendus' % (nom, ', '.join(NATURES)))
                elif meta['statut_relecture'] == 'relu' and nom not in ((rel or {}).get('pieces') or []):
                    erreurs.append('%s : « relu » sans relecture du pack qui la nomme' % nom)
    if 'signature' in d and d['signature'] not in ('', SIGNATURE):
        erreurs.append('signature : « pack.sig » ou vide attendu')
    if 'code_interne' in d and not (isinstance(d['code_interne'], str) and CODE_RX.fullmatch(d['code_interne'])):
        erreurs.append('code_interne invalide')
    return erreurs


def _ids_fonctions():
    try:
        from .fonctions5631 import FUNCTIONS
        return set(LOGIQUES) | {r[0] for r in FUNCTIONS}
    except Exception:   # noqa: BLE001
        return set(LOGIQUES)


def _regle_ferie(r, chemin, erreurs):
    if not _cles(r, ('nom', 'type', 'mois', 'jour', 'decalage', 'jour_semaine', 'rang', 'note', 'observe', 'seulement_jour'), ('nom', 'type'), chemin, erreurs):
        return
    if r.get('observe', 'aucun') not in OBSERVATIONS:   # 5.6.132 : report propre à un jour (droit fédéral canadien)
        erreurs.append('%s : observe (%s) attendu' % (chemin, ', '.join(OBSERVATIONS)))
    if 'seulement_jour' in r and (type(r['seulement_jour']) is not int or not 0 <= r['seulement_jour'] <= 6):   # jour chômé ce jour de semaine seulement
        erreurs.append('%s : seulement_jour (0 à 6) attendu' % chemin)
    if not _texte(r.get('nom'), 120, vide=False):
        erreurs.append('%s : nom attendu' % chemin)
    t = r.get('type')
    entier = lambda k, a, b: isinstance(r.get(k), int) and not isinstance(r.get(k), bool) and a <= r[k] <= b   # noqa: E731
    if t == 'fixe':
        ok = entier('mois', 1, 12) and entier('jour', 1, 31)
        if ok:
            try:
                date(2023, r['mois'], r['jour'])  # règle annuelle valide aussi les années communes
            except ValueError:
                ok = False
    elif t == 'paques':
        ok = entier('decalage', -60, 70)
    elif t == 'rang':
        ok = entier('mois', 1, 12) and entier('jour_semaine', 0, 6) and r.get('rang') in (1, 2, 3, 4, -1)
    elif t == 'a_partir_du':   # 5.6.122 (lot FI) : premier jour de la semaine donné à partir d'une date (Saint-Jean et Toussaint finlandaises)
        ok = entier('mois', 1, 12) and entier('jour', 1, 31) and entier('jour_semaine', 0, 6)
        if ok:
            try:
                date(2023, r['mois'], r['jour'])
            except ValueError:
                ok = False
    else:
        ok = False
    if not ok:
        erreurs.append('%s : règle de calcul invalide (fixe, paques, rang ou a_partir_du)' % chemin)


REPORTS = ('aucun', 'us_federal', 'jour_ouvre_suivant', 'lundi_si_dimanche_selon_communaute', 'selon_regle')
OBSERVATIONS = ('aucun', 'lundi', 'noel_canada')   # 5.6.132 : report « selon_regle », jour par jour
REGION_RX = re.compile(r'^[A-Z]{2,3}$')


def _valider_regions(regions, erreurs):
    """5.6.132 : fêtes propres à un Land ou à un canton, ajoutées aux fêtes nationales ; chaque région cite sa source officielle."""
    if not isinstance(regions, dict) or len(regions) > 40:
        erreurs.append('feries.regions : objet attendu')
        return
    for cle, v in regions.items():
        chemin = 'feries.regions.%s' % str(cle)[:20]
        if not REGION_RX.fullmatch(str(cle)):
            erreurs.append('%s : code de région invalide' % chemin)
        if not _cles(v, ('nom', 'source', 'regles', 'note'), ('nom', 'source', 'regles'), chemin, erreurs):
            continue
        if not _texte(v.get('nom'), 120, vide=False) or not _url(v.get('source'), vide=False) or not _texte(v.get('note', ''), 600):
            erreurs.append('%s : nom et source officielle (https) attendus' % chemin)
        if not isinstance(v.get('regles'), list) or len(v['regles']) > 20:
            erreurs.append('%s.regles : liste attendue' % chemin)
            continue
        for i, r in enumerate(v['regles']):
            _regle_ferie(r, '%s.regles[%d]' % (chemin, i), erreurs)


def valider_metier(d, code):
    erreurs = []
    _borne(d, 'metier', erreurs)
    if not _cles(d, ('schema', 'piece', 'code', 'version', 'verifie_le', 'niveau', 'renvois', 'feries', 'taxes', 'facture', 'registres', 'monnaie',
                     'delais_procedure', 'fonctions', 'a_fournir'),
                 ('schema', 'piece', 'code', 'version', 'niveau', 'feries', 'taxes', 'registres', 'delais_procedure', 'fonctions'), 'metier', erreurs):
        return erreurs
    _entete(d, 'metier', code, erreurs)
    if 'verifie_le' in d and not (isinstance(d['verifie_le'], str) and DATE_RX.fullmatch(d['verifie_le'])):
        erreurs.append('verifie_le : date AAAA-MM-JJ attendue')
    if d.get('niveau') not in NIVEAUX:
        erreurs.append('niveau « modules », « ouvert » ou « cadrage » attendu')
    for i, r in enumerate(d.get('renvois') or []):
        if _cles(r, ('objet', 'module', 'fonction', 'libelle'), ('objet', 'module', 'libelle'), 'renvois[%d]' % i, erreurs):
            if not (isinstance(r.get('module'), str) and MODULE_RX.fullmatch(r['module'])) or not _texte(r.get('libelle'), 200, vide=False) \
                    or not (r.get('fonction', '') == '' or (isinstance(r['fonction'], str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,60}', r['fonction']))):
                erreurs.append('renvois[%d] : module, fonction et libellé attendus' % i)
    if not isinstance(d.get('renvois', []), list):
        erreurs.append('renvois : liste attendue')
    fe = d.get('feries')
    if _cles(fe, ('renvoi', 'portee', 'report', 'source', 'source_annuelle', 'regles', 'regions', 'note'), ('regles',), 'feries', erreurs):
        _valider_regions(fe.get('regions', {}), erreurs)
        regles = fe.get('regles')
        if not isinstance(regles, list) or len(regles) > 40:
            erreurs.append('feries.regles : liste attendue')
        else:
            for i, r in enumerate(regles):
                _regle_ferie(r, 'feries.regles[%d]' % i, erreurs)
            if regles and not _url(fe.get('source'), vide=False):   # rien d'inventé : une règle sans source officielle n'est pas admise
                erreurs.append('feries : source officielle (https) obligatoire dès qu’une règle est donnée')
            if regles and fe.get('report', 'aucun') not in REPORTS:
                erreurs.append('feries.report : %s attendu' % ', '.join(REPORTS))
        if 'renvoi' in fe and not (isinstance(fe['renvoi'], str) and re.fullmatch(r'[a-z][a-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*', fe['renvoi'])):
            erreurs.append('feries.renvoi : « module.fonction » attendu')
        if 'source_annuelle' in fe and not _url(fe['source_annuelle']):
            erreurs.append('feries.source_annuelle : adresse https attendue')
    tx = d.get('taxes')
    if _cles(tx, ('renvoi', 'nom', 'taux_standard', 'taux_reduits', 'source', 'note'), ('taux_standard',), 'taxes', erreurs):
        reduits = tx.get('taux_reduits', [])   # 5.6.132 : taux réduits, chacun avec sa source (pour information, jamais appliqués d'office)
        if not isinstance(reduits, list) or len(reduits) > 10:
            erreurs.append('taxes.taux_reduits : liste attendue')
        else:
            for i, x in enumerate(reduits):
                if _cles(x, ('taux', 'objet', 'source'), ('taux', 'source'), 'taxes.taux_reduits[%d]' % i, erreurs) and not (
                        isinstance(x.get('taux'), str) and re.fullmatch(r'\d{1,2}(?:\.\d{1,3})?', x['taux']) and _url(x.get('source'), vide=False)
                        and _texte(x.get('objet', ''), 300)):
                    erreurs.append('taxes.taux_reduits[%d] : taux (chaîne décimale) et source (https) attendus' % i)
        taux = tx.get('taux_standard')
        if not isinstance(taux, str) or (taux and not re.fullmatch(r'\d{1,2}(?:\.\d{1,3})?', taux)):
            erreurs.append('taxes.taux_standard : chaîne décimale (« 19 », « 9.975 ») ou vide attendue')
        elif taux and not _url(tx.get('source'), vide=False):
            erreurs.append('taxes : source officielle (https) obligatoire pour un taux')
        elif not _url(tx.get('source', '')):
            erreurs.append('taxes.source : adresse https attendue')
    fa = d.get('facture', {})
    if _cles(fa, ('renvoi', 'monnaie', 'mentions', 'statut', 'reference_controle', 'note'), (), 'facture', erreurs):
        if not isinstance(fa.get('mentions', []), list) or not all(_texte(m, 600, vide=False) for m in fa.get('mentions', [])):
            erreurs.append('facture.mentions : liste de textes attendue')
        elif fa.get('mentions') and not _url(fa.get('reference_controle'), vide=False):   # 5.6.132 : sans attendre une relecture ; la source est due
            erreurs.append('facture.mentions : source officielle (https) obligatoire dans reference_controle')
        if not _url(fa.get('reference_controle', '')):
            erreurs.append('facture.reference_controle : adresse https attendue')
    regs = d.get('registres')
    if not isinstance(regs, list) or len(regs) > 20:
        erreurs.append('registres : liste attendue')
    else:
        for i, r in enumerate(regs):
            if _cles(r, ('nom', 'url', 'objet', 'source'), ('nom', 'url', 'source'), 'registres[%d]' % i, erreurs):
                if not _texte(r.get('nom'), 160, vide=False) or not _url(r.get('url'), vide=False) or not _url(r.get('source'), vide=False):
                    erreurs.append('registres[%d] : nom, lien et source (https) attendus' % i)
    mo = d.get('monnaie', {})
    if _cles(mo, ('renvoi', 'code', 'symbole', 'source'), (), 'monnaie', erreurs):
        if 'code' in mo and not (isinstance(mo['code'], str) and re.fullmatch(r'[A-Z]{3}', mo['code']) and _url(mo.get('source'), vide=False)):
            erreurs.append('monnaie : code ISO à trois lettres et source (https) attendus')
    de = d.get('delais_procedure')
    if _cles(de, ('statut', 'regles', 'note', 'renvoi'), ('statut', 'regles'), 'delais_procedure', erreurs):
        if not isinstance(de.get('regles'), list):
            erreurs.append('delais_procedure.regles : liste attendue')
        elif de['regles']:
            for i, r in enumerate(de['regles']):
                if not isinstance(r, dict) or not _url(r.get('source'), vide=False):   # 5.6.132 : la relecture est une mention, pas une condition
                    erreurs.append('delais_procedure.regles[%d] : un délai exige sa source officielle (https) ; relecteur facultatif' % i)
        elif de.get('statut') not in (A_FOURNIR, 'renvoi'):
            erreurs.append('delais_procedure : vides, ils sont annoncés « %s »' % A_FOURNIR)
    fo = d.get('fonctions')
    if _cles(fo, ('masquees', 'montrees'), ('masquees', 'montrees'), 'fonctions', erreurs):
        connues = _ids_fonctions()
        for cle in ('masquees', 'montrees'):
            v = fo.get(cle)
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                erreurs.append('fonctions.%s : liste attendue' % cle)
                continue
            for x in v:
                if x not in connues:
                    erreurs.append('fonctions.%s : fonction inconnue « %s »' % (cle, x[:60]))
                    break
        if isinstance(fo.get('masquees'), list) and isinstance(fo.get('montrees'), list) and set(fo['masquees']) & set(fo['montrees']):
            erreurs.append('fonctions : une fonction ne peut être à la fois masquée et montrée')
        if code != 'FR' and isinstance(fo.get('montrees'), list) and set(fo['montrees']) & set(FONCTIONS_FRANCAISES):
            erreurs.append('fonctions : une fonction propre au droit français ne peut être montrée hors du droit français')
    if not isinstance(d.get('a_fournir', []), list) or not all(_texte(x, 200, vide=False) for x in d.get('a_fournir', [])):
        erreurs.append('a_fournir : liste de textes attendue')
    return erreurs


def valider_playbook(d, code):
    erreurs = []
    _borne(d, 'playbook', erreurs)
    if not _cles(d, ('schema', 'piece', 'code', 'version', 'langue', 'statut_relecture', 'domaine', 'mention', 'renvoi', 'regles'),
                 ('schema', 'piece', 'code', 'version', 'langue', 'statut_relecture', 'regles'), 'playbook', erreurs):
        return erreurs
    _entete(d, 'playbook', code, erreurs)
    if d.get('statut_relecture') not in ('non relu', 'relu'):
        erreurs.append('statut_relecture « non relu » ou « relu » attendu')
    if 'renvoi' in d and not (d['renvoi'] == '' or (isinstance(d['renvoi'], str) and re.fullmatch(r'[a-z0-9_]{1,80}\.json', d['renvoi']))):
        erreurs.append('renvoi : nom de fichier du playbook par défaut attendu')
    regles = d.get('regles')
    if not isinstance(regles, list) or len(regles) > 60:
        erreurs.append('regles : liste attendue')
        return erreurs
    vues = set()
    for i, r in enumerate(regles):
        if _cles(r, ('cle', 'mots', 'clause_type', 'titre', 'position', 'acceptable', 'repli', 'motif', 'risque', 'seuil', 'a_adapter'),
                 ('cle', 'titre', 'position', 'risque'), 'regles[%d]' % i, erreurs):
            if not (isinstance(r.get('cle'), str) and IDENT_RX.fullmatch(r['cle'])) or r['cle'] in vues:
                erreurs.append('regles[%d] : clé unique attendue' % i)
            vues.add(r.get('cle'))
            if r.get('risque') not in ('faible', 'moyen', 'eleve') or not _texte(r.get('titre'), 200, vide=False) or not _texte(r.get('position'), 1200, vide=False):
                erreurs.append('regles[%d] : titre, position et risque (faible, moyen, eleve) attendus' % i)
    if not regles and not d.get('renvoi'):
        erreurs.append('playbook vide sans renvoi au playbook par défaut')
    return erreurs


def _cles_cj():
    try:
        from . import cadrage56121
        return getattr(cadrage56121, 'VALIDATEURS', None)
    except Exception:   # noqa: BLE001 — lot CJ pas encore réuni : contrôle borné ci-dessous
        return None


def valider_cj(d, code, nom):
    """Profil et cadrage (lot CJ) : validateurs de ``cadrage56121`` s'il est présent, sinon en-tête, clés connues et bornes."""
    erreurs = []
    _borne(d, nom.split('.')[0], erreurs)
    vals = _cles_cj()
    piece = nom.split('.')[0]
    if vals and piece in vals:
        return erreurs + list(vals[piece](d, code))
    if piece == 'profil':
        _cles(d, ('schema', 'piece', 'code', 'version', 'libelles', 'langues', 'locale', 'fuseau', 'devise', 'pays', 'donnees_personnelles', 'formats',
                  'sources', 'vocabulaire', 'institutions', 'code_interne'), ('schema', 'piece', 'code', 'version', 'devise'), 'profil', erreurs)
        if not (isinstance(d.get('devise'), str) and re.fullmatch(r'[A-Z]{3}', d['devise'])):
            erreurs.append('devise (code ISO) attendue')
    else:
        _cles(d, ('schema', 'piece', 'code', 'version', 'droit', 'natures'), ('schema', 'piece', 'code', 'version', 'droit', 'natures'), 'cadrage', erreurs)
        if not isinstance(d.get('natures'), dict) or set(d['natures']) != set(NATURES):
            erreurs.append('cinq natures d’acte attendues')
    _entete(d, piece, code, erreurs)
    return erreurs


_INTERDITS = re.compile(r'\{%|<\s*script|<\?|\$\{|\{\{(?!\s*\w+\s*\}\})', re.I)


def valider_trame(texte):
    """Trame au format de la bibliothèque : texte seul (aucun gabarit exécutable), structure des clauses équilibrée, titre en tête."""
    erreurs = []
    lignes = texte.split('\n')
    if len(lignes) > 2000 or any(len(x) > MAX_CHAINE for x in lignes):
        erreurs.append('trame trop longue')
    if not lignes or not lignes[0].startswith('# '):
        erreurs.append('la trame commence par son titre (« # … »)')
    m = _INTERDITS.search(texte)
    if m:
        erreurs.append('balise non admise « %s »' % m.group(0)[:12])
    for x in re.findall(r'\[\[([^\]]*)\]\]', texte):
        if not (x in ('fin', 'sinon') or re.fullmatch(r'si !?\w+', x)):
            erreurs.append('condition « [[%s]] » invalide' % x[:30])
            break
    try:
        from . import bibliotheque_word5640 as W5
        err = W5.validate(lignes)
        if err:
            erreurs.append('clauses déséquilibrées : ' + W5.describe(err, 'Ligne'))
    except ImportError:
        pass
    return erreurs


def valider_piece(nom, contenu, code):
    """(valeur, erreurs) : ``contenu`` en octets. JSON pour les pièces ``.json``, texte pour les trames ; jamais exécuté."""
    limite = MAX_TRAME if nom.startswith('trames/') else MAX_FICHIER
    if len(contenu) > limite:
        return None, [ECARTS['trop_long']]
    try:
        texte = contenu.decode('utf-8')
    except UnicodeDecodeError:
        return None, [ECARTS['illisible']]
    if texte.startswith('﻿'):
        texte = texte[1:]
    if nom.startswith('trames/'):
        texte = texte.replace('\r\n', '\n')
        err = valider_trame(texte)
        return (None if err else texte), err
    try:
        d = json.loads(texte, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (ValueError, RecursionError):
        return None, [ECARTS['illisible']]
    if not isinstance(d, dict):
        return None, ['objet JSON attendu']
    if nom == 'pack.json':
        err = valider_pack(d, code)
    elif nom == 'metier.json':
        err = valider_metier(d, code)
    elif nom == 'playbook.json':
        err = valider_playbook(d, code)
    else:
        err = valider_cj(d, code, nom)
    return (None if err else d), err


# ================================================================================================ chargement
def _lire_dossier(dossier):
    """{nom: octets} des pièces connues d'un dossier de pack ; liens, sous-dossiers inattendus et fichiers étrangers ignorés et signalés."""
    fichiers, ignores = {}, []
    if not dossier.is_dir() or dossier.is_symlink():
        return fichiers, ignores
    base = dossier.resolve()
    for p in sorted(dossier.iterdir()):
        if p.name == 'trames' and p.is_dir() and not p.is_symlink():
            for t in sorted(p.iterdir())[:MAX_TRAMES * 2]:
                nom = 'trames/' + t.name
                if t.is_symlink() or not t.is_file() or base not in t.resolve().parents or not TRAME_RX.fullmatch(nom):
                    ignores.append((nom, ECARTS['lien'] if t.is_symlink() else 'fichier inattendu ignoré'))
                    continue
                fichiers[nom] = t.read_bytes()[:MAX_TRAME + 1]
            continue
        if p.is_symlink() or not p.is_file() or p.resolve().parent != base:
            ignores.append((p.name, ECARTS['lien'] if p.is_symlink() else 'élément inattendu ignoré'))
            continue
        if p.name in JSON_PIECES or p.name == SIGNATURE:
            fichiers[p.name] = p.read_bytes()[:MAX_FICHIER + 1]
        else:
            ignores.append((p.name, 'fichier inattendu ignoré'))
    return fichiers, ignores


def _signature_valide(corps, signature, signataires=None):
    from . import signature5661 as S
    cles = S.trusted_keys(signataires)
    if not cles:
        raise Stop('cle_de_signature_absente')
    try:
        if S.verify_bytes(corps, signature, cles) is not True:
            raise Stop('signature_invalide')
    except S.SignatureError:
        raise Stop('signature_invalide') from None


def analyser(code, fichiers, source='livre', ignores=(), signataires=None):
    """Analyse d'un pack : ``fichiers`` {nom: octets}. Rend un dict (jamais d'exception) : pièces valides, écartées, absentes, messages."""
    out = {'code': code, 'source': source, 'version': 0, 'pack': None, 'valide': False, 'pieces': {}, 'erreurs': [], 'ignores': list(ignores),
           'signature': 'absente', 'octets': {}}
    if not CODE_RX.fullmatch(code or ''):
        out['erreurs'].append('Code de pack invalide.')
        return out
    brut = fichiers.get('pack.json')
    if brut is None:
        out['erreurs'].append('pack.json absent : pack écarté.')
        return out
    pack, err = valider_piece('pack.json', brut, code)
    if err:
        out['erreurs'].append('pack.json écarté : %s.' % ' ; '.join(err[:4]))
        for nom in fichiers:
            if nom not in ('pack.json', SIGNATURE):
                out['pieces'][nom] = {'etat': 'ecartee', 'message': ECARTS['pack_invalide']}
        return out
    if SIGNATURE in fichiers:
        try:
            _signature_valide(brut, fichiers[SIGNATURE], signataires)
            out['signature'] = 'verifiee'
        except Stop as ex:
            out['signature'] = 'invalide'
            out['erreurs'].append('Signature du pack : %s' % message(ex))
            for nom in fichiers:
                if nom not in ('pack.json', SIGNATURE):
                    out['pieces'][nom] = {'etat': 'ecartee', 'message': ECARTS['signature_invalide']}
            return out
    out.update(pack=pack, version=pack['version'], valide=True)
    emp = pack.get('empreintes') or {}
    declarees = set((pack.get('trames') or {}))
    noms = [n for n in JSON_PIECES[1:]] + sorted(set([n for n in fichiers if n.startswith('trames/')] + [n for n in emp if n.startswith('trames/')]))
    for nom in noms:
        if nom not in fichiers:
            if nom in emp or nom in declarees:
                out['pieces'][nom] = {'etat': 'absente', 'message': 'pièce annoncée par pack.json mais absente'}
            else:
                out['pieces'][nom] = {'etat': 'absente', 'message': 'pièce non fournie' + (' (lot CJ)' if nom in CJ else '')}
            continue
        contenu = fichiers[nom]
        empreinte = empreinte_piece(contenu)
        info = {'empreinte': empreinte, 'avertissements': []}
        if nom.startswith('trames/') and nom not in declarees:
            out['pieces'][nom] = dict(info, etat='ecartee', message=ECARTS['non_declaree'])
            continue
        if nom not in emp:
            if source == 'livre' and nom in CJ:
                # pièces du lot CJ livrées avant le calcul des empreintes : servies, signalées (``scripts/banc-packs.py --empreintes``)
                info['avertissements'].append(ECARTS['empreinte_absente'] + ' : à inscrire')
            else:
                out['pieces'][nom] = dict(info, etat='ecartee', message=ECARTS['empreinte_absente'])
                continue
        elif emp[nom] != empreinte:
            out['pieces'][nom] = dict(info, etat='ecartee', message=ECARTS['empreinte_fausse'])
            continue
        valeur, err = valider_piece(nom, contenu, code)
        if err:
            out['pieces'][nom] = dict(info, etat='ecartee', message='; '.join(err[:4]))
            continue
        out['pieces'][nom] = dict(info, etat='valide', message='', valeur=valeur)
        out['octets'][nom] = contenu
    return out


def charger(code, racine=None, signataires=None):
    """Pack LIVRÉ (dossier du logiciel) du droit ``code`` ; gardé en mémoire tant que les fichiers ne changent pas."""
    dossier_code = dossier_du_code(code)
    dossier = Path(racine or RACINE) / dossier_code if dossier_code else None
    if not dossier or not dossier.is_dir():
        return analyser(dossier_code or str(code), {}, 'livre')
    try:
        marque = tuple(sorted((str(p.relative_to(dossier)), p.stat().st_mtime_ns, p.stat().st_size) for p in dossier.rglob('*')))
    except OSError:
        marque = None
    cle = (str(dossier), str(signataires or ''))
    if marque is not None and cle in _CACHE and _CACHE[cle][0] == marque:
        return _CACHE[cle][1]
    fichiers, ignores = _lire_dossier(dossier)
    res = analyser(dossier_code, fichiers, 'livre', ignores, signataires)
    if len(_CACHE) > 64:
        _CACHE.clear()
    _CACHE[cle] = (marque, res)
    return res


def codes_livres(racine=None):
    r = Path(racine or RACINE)
    autres = sorted(p.name for p in r.iterdir() if p.is_dir() and CODE_RX.fullmatch(p.name) and p.name not in CODES) if r.is_dir() else []
    return list(CODES) + autres


# ================================================================================================ base (adaptations, imports)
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


def _requete(desk, sql, args=()):
    """Lecture tolérante : base du bureau, sinon base de l'état en lecture seule (registre des fonctions, sans bureau ouvert)."""
    if desk is None:
        return []
    db = getattr(desk, 'db', None)
    if db is not None:
        try:
            return [tuple(r) for r in db.execute(sql, args).fetchall()]
        except sqlite3.Error:
            return []
    chemin = Path(str(((getattr(desk, 'c', None) or {}).get('state_dir')) or '.')) / 'desk.sqlite3'
    if not chemin.is_file():
        return []
    con, propre = None, False
    try:
        from .affichage5696 import lecture_partagee
        con = lecture_partagee(chemin)
    except Exception:   # noqa: BLE001
        con = None
    try:
        if con is None:
            con, propre = sqlite3.connect('file:%s?mode=ro' % chemin.as_posix(), uri=True, timeout=2), True
        return [tuple(r) for r in con.execute(sql, args).fetchall()]
    except sqlite3.Error:
        return []
    finally:
        if propre and con is not None:
            con.close()


def _import_retenu(desk, code):
    rows = _requete(desk, "SELECT id, version, fichiers, source FROM packs56121_imports WHERE code=? AND etat='accepte' ORDER BY version DESC, decide_le DESC LIMIT 1",
                    (code,))
    return rows[0] if rows else None


def origine(desk, code, signataires=None):
    """Pack d'ORIGINE retenu : le pack livré, ou un pack importé (accepté par l'administrateur) plus récent."""
    dossier_code = dossier_du_code(code)
    livre = charger(dossier_code, signataires=signataires)
    imp = _import_retenu(desk, dossier_code) if desk is not None else None
    if imp and (not livre['valide'] or int(imp[1]) > livre['version']):
        try:
            fichiers = {k: v.encode('utf-8') for k, v in json.loads(imp[2]).items()}
        except (ValueError, AttributeError):
            return livre
        res = analyser(dossier_code, fichiers, 'importe')
        if res['valide']:
            res['import'] = imp[0]
            return res
    return livre


def _adaptations(desk, code, nom=None):
    sql = 'SELECT id, code, piece, numero, nature, contenu, empreinte_origine, version_origine, auteur, le, motif FROM packs56121_adaptations WHERE code=?'
    args = [code]
    if nom:
        sql += ' AND piece=?'
        args.append(nom)
    rows = _requete(desk, sql + ' ORDER BY piece, numero', tuple(args))
    cles = ('id', 'code', 'piece', 'numero', 'nature', 'contenu', 'empreinte_origine', 'version_origine', 'auteur', 'le', 'motif')
    return [dict(zip(cles, r)) for r in rows]


def _derniere(desk, code, nom):
    lignes = _adaptations(desk, code, nom)
    return lignes[-1] if lignes else None


def _etat_piece(desk, org, nom):
    """État d'une pièce pour le cabinet : origine, adaptée, mise à jour proposée, écartée, absente."""
    p = org['pieces'].get(nom) or {'etat': 'absente', 'message': 'pièce non fournie'}
    out = {'nom': nom, 'etat_origine': p['etat'], 'message': p.get('message', ''), 'empreinte_origine': p.get('empreinte', ''),
           'avertissements': list(p.get('avertissements') or []), 'adaptable': nom in ADAPTABLES or nom.startswith('trames/'), 'cabinet': None,
           'etat': p['etat'] if p['etat'] != 'valide' else 'origine'}
    der = _derniere(desk, org['code'], nom) if desk is not None else None
    if der and der['nature'] in ('adaptation', 'maintien'):
        valeur, err = valider_piece(nom, der['contenu'].encode('utf-8'), org['code'])
        out['cabinet'] = {'numero': der['numero'], 'auteur': der['auteur'], 'le': der['le'], 'valeur': valeur, 'erreurs': err,
                          'empreinte_origine': der['empreinte_origine']}
        if err:
            out['etat'] = 'adaptation_invalide'
        elif p.get('empreinte') and der['empreinte_origine'] != p.get('empreinte'):
            out['etat'] = 'mise_a_jour_proposee'
        else:
            out['etat'] = 'adaptee'
    out['numero'] = der['numero'] if der else 0
    return out


def etat(desk, code, signataires=None):
    """Vue d'un pack pour le cabinet : origine retenue, chaque pièce avec son état, mises à jour proposées, imports en attente."""
    org = origine(desk, code, signataires)
    noms = list(JSON_PIECES[1:]) + sorted(n for n in org['pieces'] if n.startswith('trames/'))
    pieces = [_etat_piece(desk, org, n) for n in noms]
    return {'code': org['code'], 'source': org['source'], 'version': org['version'], 'valide': org['valide'], 'pack': org['pack'],
            'signature': org['signature'], 'erreurs': org['erreurs'], 'ignores': org['ignores'], 'pieces': pieces,
            'valides': sum(1 for p in pieces if p['etat_origine'] == 'valide'), 'ecartees': sum(1 for p in pieces if p['etat_origine'] == 'ecartee'),
            'absentes': sum(1 for p in pieces if p['etat_origine'] == 'absente'),
            'adaptees': sum(1 for p in pieces if p['cabinet']), 'mises_a_jour': sum(1 for p in pieces if p['etat'] == 'mise_a_jour_proposee')}


def piece(desk, code, nom, signataires=None):
    """Lecteur commun : version du cabinet si elle existe et reste valide, sinon l'origine ; ``None`` si absente ou écartée. Dict pour une
    pièce JSON, texte pour une trame. Une mise à jour proposée n'est jamais appliquée d'office : la version du cabinet continue de servir."""
    dossier_code = dossier_du_code(code)
    if not dossier_code:
        return None
    org = origine(desk, dossier_code, signataires)
    if desk is not None and (nom in ADAPTABLES or nom.startswith('trames/')):
        der = _derniere(desk, dossier_code, nom)
        if der and der['nature'] in ('adaptation', 'maintien'):
            valeur, err = valider_piece(nom, der['contenu'].encode('utf-8'), dossier_code)
            if not err:
                return valeur
    p = org['pieces'].get(nom)
    return json.loads(json.dumps(p['valeur'])) if p and p['etat'] == 'valide' else None


def trames(desk, code):
    """Trames du pack (format de la bibliothèque) : dicts {id, titre, langue, nature, statut_relecture, texte (lignes), variables, clauses}."""
    dossier_code = dossier_du_code(code)
    org = origine(desk, dossier_code)
    out = []
    for nom, meta in sorted(((org['pack'] or {}).get('trames') or {}).items()):
        texte = piece(desk, dossier_code, nom)
        if not texte:
            continue
        variables = list(dict.fromkeys(re.findall(r'\{\{\s*(\w+)\s*\}\}', texte)))
        clauses = list(dict.fromkeys(re.findall(r'\[\[si !?(\w+)\]\]', texte)))
        out.append({'id': 'pack:%s:%s' % (dossier_code, nom[7:-4]), 'droit': CODE_INTERNE.get(dossier_code, dossier_code), 'titre': meta['titre'],
                    'langue': meta['langue'], 'nature': meta['nature'], 'statut_relecture': meta['statut_relecture'], 'texte': texte.split('\n'),
                    'variables': [(v, v.replace('_', ' '), '') for v in variables], 'clauses': [(c, c.replace('_', ' '), False, '') for c in clauses],
                    'fixes': {}, 'formes': ()})
    return out


# ================================================================================================ fonctions montrées ou masquées
def droit_retenu(desk, matter_id=None):
    """Droit du dossier, sinon du cabinet (``juridiction56120.droit``), en nom de dossier de pack ; ne lève jamais (panne : FR)."""
    if desk is None:
        return 'FR'
    try:
        from .juridiction56120 import droit
        return dossier_du_code(droit(desk, str(matter_id or '') or None)) or 'FR'
    except Exception:   # noqa: BLE001
        return 'FR'


def masquees(desk, code):
    """Fonctions masquées pour le droit ``code`` (metier.json du cabinet ou d'origine) ; repli prudent si la pièce manque ou est écartée :
    fonctions françaises masquées hors FR, fonctions québécoises masquées hors CA-QC."""
    dossier_code = dossier_du_code(code) or 'FR'
    m = piece(desk, dossier_code, 'metier.json')
    if m:
        return frozenset(m['fonctions']['masquees'])
    out = set()
    if dossier_code != 'FR':
        out.update(FONCTIONS_FRANCAISES)
    if dossier_code != 'CA-QC':
        out.update(FONCTIONS_QUEBECOISES)
    return frozenset(out)


def fonction_disponible(desk, fid, matter_id=None, code=None):
    """Vrai si la fonction ``fid`` (identifiant de « Toutes les fonctions » ou fonction logique de ``LOGIQUES``) est proposée pour le droit
    retenu (dossier, sinon cabinet). Ne lève jamais : en cas de panne, rien n'est masqué pour le droit français, et les fonctions
    françaises restent masquées pour un autre droit."""
    try:
        return str(fid) not in masquees(desk, code or droit_retenu(desk, matter_id))
    except Exception:   # noqa: BLE001
        return not (code and dossier_du_code(code) != 'FR' and fid in FONCTIONS_FRANCAISES)


def droit_contexte():
    """5.6.121 (lot PF) : dossier de pack du droit du cabinet de la requête en cours (``FR`` hors requête ou en cas de panne), calculé une fois
    par affichage de page — pour les descriptions et l'aide de « Toutes les fonctions »."""
    try:
        from .shell501 import _Desk53, context
        cfg = context()
        if not cfg or not cfg.get('state_dir'):
            return 'FR'
        memo = None
        try:
            from .affichage5696 import _chrono
            memo = getattr(_chrono, 'memo', None)
        except Exception:   # noqa: BLE001
            memo = None
        cle = ('packs56121:droit', str(cfg.get('state_dir')))
        if memo is not None and cle in memo:
            return memo[cle]
        code = droit_retenu(_Desk53(cfg))
        if memo is not None:
            memo[cle] = code
        return code
    except Exception:   # noqa: BLE001
        return 'FR'


def permise_contexte(fid):
    """Pour le registre « Toutes les fonctions » (``fonctions5631.visible``) : droit du cabinet de la requête en cours, ensemble calculé une
    fois par affichage de page. Sans requête (essais, outils) : rien n'est masqué."""
    try:
        from .shell501 import _Desk53, context
        cfg = context()
        if not cfg or not cfg.get('state_dir'):
            return True
        memo = None
        try:
            from .affichage5696 import _chrono
            memo = getattr(_chrono, 'memo', None)
        except Exception:   # noqa: BLE001
            memo = None
        cle = ('packs56121', str(cfg.get('state_dir')))
        if memo is not None and cle in memo:
            caches = memo[cle]
        else:
            desk = _Desk53(cfg)
            caches = masquees(desk, droit_retenu(desk))
            if memo is not None:
                memo[cle] = caches
        return fid not in caches
    except Exception:   # noqa: BLE001
        return True


# ================================================================================================ jours fériés
def _rang(annee, mois, js, rang):
    if rang > 0:
        d = date(annee, mois, 1)
        d += timedelta(days=(js - d.weekday()) % 7)
        return d + timedelta(weeks=rang - 1)
    d = (date(annee + (mois == 12), mois % 12 + 1, 1)) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - js) % 7)


CALENDRIER_ES = Path(__file__).resolve().parent / 'data' / 'calendrier_es132.json'


def _calendrier_es():
    """Relations annuelles publiées au BOE : {année: {communauté: [dates]}} ; vide si le fichier manque."""
    try:
        return json.loads(CALENDRIER_ES.read_bytes())
    except (OSError, ValueError):
        return {}


def regions(code, desk=None):
    """5.6.132 : régions dont les fêtes sont connues (Land, canton, communauté autonome) : {code: {nom, source, note}} ; vide sinon."""
    dossier_code = dossier_du_code(code)
    if dossier_code == 'ES':
        return {z: {'nom': z, 'source': 'https://www.boe.es/', 'note': ''} for an in _calendrier_es().values() for z in an}
    m = piece(desk, dossier_code, 'metier.json') if dossier_code else None
    return {k: {'nom': v['nom'], 'source': v['source'], 'note': v.get('note', '')} for k, v in (((m or {}).get('feries') or {}).get('regions') or {}).items()}


def _observe_canada(d, mode):
    """Jours chômés à la place de ``d`` : « lundi » (samedi ou dimanche → lundi) ; « noel_canada » (samedi ou dimanche → lundi et mardi ;
    vendredi → le lundi suivant en plus)."""
    if d.weekday() >= 5 and mode in ('lundi', 'noel_canada'):
        lundi = d + timedelta(days=7 - d.weekday())
        return [lundi] + ([lundi + timedelta(days=1)] if mode == 'noel_canada' else [])
    if d.weekday() == 4 and mode == 'noel_canada':
        return [d, d + timedelta(days=3)]
    return [d]


def feries(code, annee, desk=None, region=''):
    """Jours fériés du droit ``code`` pour ``annee`` : liste triée de {date, nom, observe, a_verifier}. FR et CA-QC : renvoi aux modules
    existants (``deadlines450.holidays``, ``delais_qc56120.feries``) ; autres droits : règles de ``metier.json`` (sources dans la pièce).
    ``region`` (5.6.132) : ajoute les fêtes du Land, du canton ou de la communauté ; région inconnue : fêtes nationales seules."""
    dossier_code = dossier_du_code(code)
    m = piece(desk, dossier_code, 'metier.json') if dossier_code else None
    if not m:
        return []
    fe = m['feries']
    renvoi = fe.get('renvoi') or ''
    if renvoi:
        mod, fn = renvoi.split('.', 1)
        if (mod, fn) not in (('deadlines450', 'holidays'), ('delais_qc56120', 'feries')):   # renvois admis : modules vérifiés seulement
            return []
        import importlib
        jours = getattr(importlib.import_module('.' + mod, __package__), fn)(annee)
        return [{'date': d.isoformat(), 'nom': n, 'observe': d.isoformat(), 'a_verifier': False} for d, n in sorted(jours.items())]
    from .deadlines450 import easter
    paques = easter(annee)
    legaux = []
    region = str(region or '')
    if dossier_code == 'ES' and region:
        publies = _calendrier_es().get(str(annee), {}).get(region)
        if publies:   # la relation annuelle du BOE fait foi : ses dates, avec le nom national quand il existe
            noms = {x['date']: x['nom'] for x in feries(code, annee, desk)}
            return [{'date': x, 'nom': noms.get(x, 'Fête publiée au BOE · ' + region), 'observe': x, 'a_verifier': False} for x in sorted(publies)]
    observations = {}
    for r in list(fe['regles']) + list(((fe.get('regions') or {}).get(region) or {}).get('regles') or []):
        if r['type'] == 'fixe':
            d = date(annee, r['mois'], r['jour'])
        elif r['type'] == 'paques':
            d = paques + timedelta(days=r['decalage'])
        elif r['type'] == 'a_partir_du':
            d = date(annee, r['mois'], r['jour'])
            d += timedelta(days=(r['jour_semaine'] - d.weekday()) % 7)
        else:
            d = _rang(annee, r['mois'], r['jour_semaine'], r['rang'])
        if 'seulement_jour' in r and d.weekday() != r['seulement_jour']:
            continue
        observations[(d, r['nom'])] = r.get('observe', 'aucun')
        legaux.append((d, r['nom']))
    legaux.sort()
    report = fe.get('report', 'aucun')
    pris = {d for d, _ in legaux if d.weekday() < 5}
    out = []
    for d, nom in legaux:
        obs, a_verifier = d, False
        if report == 'us_federal' and d.weekday() in (5, 6):
            obs = d - timedelta(days=1) if d.weekday() == 5 else d + timedelta(days=1)
        elif report == 'jour_ouvre_suivant' and d.weekday() in (5, 6):
            obs = d + timedelta(days=1)
            while obs.weekday() >= 5 or obs in pris:
                obs += timedelta(days=1)
            pris.add(obs)
        elif report == 'lundi_si_dimanche_selon_communaute' and d.weekday() == 6:
            obs, a_verifier = None, True
        elif report == 'selon_regle':
            jours = _observe_canada(d, observations[(d, nom)])
            out += [{'date': d.isoformat(), 'nom': nom, 'observe': j.isoformat(), 'a_verifier': False} for j in jours]
            continue
        out.append({'date': d.isoformat(), 'nom': nom, 'observe': obs.isoformat() if obs else '', 'a_verifier': a_verifier})
    return out


# ================================================================================================ adaptation par le cabinet
def _acteur(acteur):
    compte, role = (acteur[0], acteur[1]) if isinstance(acteur, (tuple, list)) else (getattr(acteur, 'compte', ''), getattr(acteur, 'role', ''))
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    return str(compte or 'cabinet')[:120]


def _verifier_piece_adaptable(code, nom):
    dossier_code = dossier_du_code(code)
    if not dossier_code:
        raise Stop('pack_inconnu')
    if nom in CJ:
        raise Stop('piece_non_adaptable')
    if nom not in ADAPTABLES and not TRAME_RX.fullmatch(str(nom or '')):
        raise Stop('piece_inconnue')
    return dossier_code


def _numero_attendu(der, attendu):
    actuel = der['numero'] if der else 0
    try:
        if int(attendu) != actuel:
            raise Stop('version_perimee')
    except (TypeError, ValueError):
        raise Stop('requete_invalide') from None
    return actuel


def _ajouter(desk, code, nom, numero, nature, contenu, org_piece, version, auteur, motif=''):
    desk.db.execute('INSERT INTO packs56121_adaptations(id,code,piece,numero,nature,contenu,empreinte_origine,version_origine,auteur,le,motif) '
                    'VALUES(?,?,?,?,?,?,?,?,?,?,?)', ('pk-' + uuid.uuid4().hex, code, nom, numero, nature, contenu, org_piece.get('empreinte', ''),
                                                       int(version or 0), auteur, _maintenant(), str(motif or '')[:300]))
    try:
        desk.audit('packs56121_' + nature, {'code': code, 'piece': nom, 'numero': numero, 'par': auteur})
    except Exception:   # noqa: BLE001 — bureau d'essai sans journal
        pass
    desk.db.commit()


def adapter(desk, acteur, code, nom, contenu, attendu, motif=''):
    """Version du cabinet d'une pièce : validée par le même schéma que l'origine, ajoutée (jamais rien de réécrit)."""
    auteur = _acteur(acteur)
    dossier_code = _verifier_piece_adaptable(code, nom)
    ensure_schema(desk)
    texte = str(contenu or '')
    if len(texte.encode('utf-8')) > (MAX_TRAME if nom.startswith('trames/') else MAX_FICHIER):
        raise Stop('piece_trop_longue')
    org = origine(desk, dossier_code)
    p = org['pieces'].get(nom)
    if not org['valide'] or not p or p['etat'] != 'valide':
        raise Stop('origine_ecartee')
    der = _derniere(desk, dossier_code, nom)
    n = _numero_attendu(der, attendu) + 1
    valeur, err = valider_piece(nom, texte.encode('utf-8'), dossier_code)
    if err:
        from .erreurs5634 import Qualified
        raise Qualified('piece_invalide', precision='; '.join(err[:3]))
    if not nom.startswith('trames/'):
        texte = json.dumps(valeur, ensure_ascii=False, indent=1) + '\n'
    _ajouter(desk, dossier_code, nom, n, 'adaptation', texte, p, org['version'], auteur, motif)
    return {'message': 'Version du cabinet enregistrée (n° %d).' % n, 'numero': n}


def retablir(desk, acteur, code, nom, attendu):
    """« Rétablir l'origine » : ajoute une ligne de retour ; les versions du cabinet restent dans l'historique."""
    auteur = _acteur(acteur)
    dossier_code = _verifier_piece_adaptable(code, nom)
    ensure_schema(desk)
    der = _derniere(desk, dossier_code, nom)
    if not der or der['nature'] == 'retablissement':
        raise Stop('rien_a_retablir')
    n = _numero_attendu(der, attendu) + 1
    org = origine(desk, dossier_code)
    _ajouter(desk, dossier_code, nom, n, 'retablissement', '', org['pieces'].get(nom) or {}, org['version'], auteur)
    return {'message': 'Origine rétablie : la pièce suit de nouveau la version livrée (n° %d).' % n, 'numero': n}


def garder(desk, acteur, code, nom, attendu):
    """Mise à jour proposée : « Garder ma version » — la version du cabinet est reconduite sur la nouvelle origine (rien n'est écrasé)."""
    auteur = _acteur(acteur)
    dossier_code = _verifier_piece_adaptable(code, nom)
    ensure_schema(desk)
    org = origine(desk, dossier_code)
    st = _etat_piece(desk, org, nom)
    if st['etat'] != 'mise_a_jour_proposee':
        raise Stop('aucune_mise_a_jour')
    der = _derniere(desk, dossier_code, nom)
    n = _numero_attendu(der, attendu) + 1
    _ajouter(desk, dossier_code, nom, n, 'maintien', der['contenu'], org['pieces'].get(nom) or {}, org['version'], auteur,
             'version du cabinet gardée sur la version d’origine %d' % org['version'])
    return {'message': 'Votre version est gardée ; la nouvelle version d’origine reste consultable (n° %d).' % n, 'numero': n}


def _texte_origine(org, nom):
    b = org.get('octets', {}).get(nom)
    return b.decode('utf-8') if b is not None else ''


def versions(desk, code, nom):
    dossier_code = dossier_du_code(code)
    return [{k: v for k, v in r.items() if k != 'contenu'} for r in _adaptations(desk, dossier_code, nom)]


def comparer(desk, code, nom, a='origine', b='cabinet'):
    """Différences ligne à ligne entre deux états d'une pièce : « origine », « cabinet » (version en service) ou un numéro de version."""
    dossier_code = dossier_du_code(code)
    if not dossier_code:
        raise Stop('pack_inconnu')
    if nom not in JSON_PIECES[1:] and not TRAME_RX.fullmatch(str(nom or '')):
        raise Stop('piece_inconnue')
    org = origine(desk, dossier_code)
    lignes = {r['numero']: r for r in _adaptations(desk, dossier_code, nom)} if desk is not None else {}

    def texte(x):
        if x == 'origine':
            return _texte_origine(org, nom), 'Origine (version %d)' % org['version']
        if x == 'cabinet':
            der = max(lignes.values(), key=lambda r: r['numero']) if lignes else None
            if der and der['nature'] in ('adaptation', 'maintien'):
                return der['contenu'], 'Version du cabinet (n° %d)' % der['numero']
            return _texte_origine(org, nom), 'Version en service (origine)'
        try:
            r = lignes[int(x)]
        except (KeyError, TypeError, ValueError):
            raise Stop('requete_invalide') from None
        return r['contenu'], 'Version n° %d (%s)' % (r['numero'], r['nature'])
    ta, la = texte(a)
    tb, lb = texte(b)
    diff = list(difflib.unified_diff(ta.splitlines(), tb.splitlines(), la, lb, lineterm='', n=2))[:2000]
    return {'a': la, 'b': lb, 'identiques': ta == tb, 'lignes': diff}


# ================================================================================================ import signé
def lire_archive(octets):
    """{nom: octets} d'une archive ZIP de pack : noms connus seulement, aucun chemin absolu ni « .. », tailles bornées (archive piégée)."""
    if not isinstance(octets, (bytes, bytearray)) or not octets:
        raise Stop('archive_invalide')
    if len(octets) > MAX_ARCHIVE:
        raise Stop('archive_trop_volumineuse')
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(octets)))
        infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, OSError):
        raise Stop('archive_invalide') from None
    if len(infos) > MAX_TRAMES + 8:
        raise Stop('archive_invalide')
    total, out = 0, {}
    for i in infos:
        nom = i.filename
        if i.is_dir():
            if nom.rstrip('/') == 'trames':
                continue
            raise Stop('archive_invalide')
        if nom.startswith('/') or '\\' in nom or '..' in nom.split('/') or not (nom in JSON_PIECES or TRAME_RX.fullmatch(nom)) or nom in out:
            raise Stop('archive_invalide')
        total += i.file_size
        if i.file_size > MAX_FICHIER or total > MAX_DECOMPRESSE:
            raise Stop('archive_trop_volumineuse')
        try:
            out[nom] = z.read(i)
        except (zipfile.BadZipFile, OSError, RuntimeError):
            raise Stop('archive_invalide') from None
    if 'pack.json' not in out:
        raise Stop('archive_invalide')
    return out


def _complet(res):
    """Une mise à jour est indivisible. Le mode de récupération à la lecture reste distinct."""
    if not res['valide']:
        return False
    requis = set(JSON_PIECES[1:]) | set(res['pack'].get('trames', {}))
    return (requis == set(res['pieces']) == set(res['pack']['empreintes']) and
            all(res['pieces'][n]['etat'] == 'valide' for n in requis))


def codes_installes(desk):
    rows = _requete(desk, "SELECT DISTINCT code FROM packs56121_imports WHERE etat='accepte'")
    return codes_livres() + sorted({r[0] for r in rows} - set(codes_livres()))


def proposer_import(desk, acteur, archive, signature, source='fichier', signataires=None):
    """Vérifie la signature de l'archive (SSHSIG, clé des versions), analyse le pack, puis l'enregistre « proposé » : RIEN n'est appliqué
    avant l'accord de l'administrateur (``decider_import``)."""
    auteur = _acteur(acteur)
    ensure_schema(desk)
    if not signature:
        raise Stop('signature_absente')
    if len(archive or b'') > MAX_ARCHIVE:
        raise Stop('archive_trop_volumineuse')
    _signature_valide(bytes(archive), signature, signataires)
    fichiers = lire_archive(archive)
    try:
        code = str(json.loads(fichiers['pack.json'].decode('utf-8')).get('code') or '')
    except (ValueError, UnicodeDecodeError, AttributeError):
        raise Stop('pack_invalide') from None
    code = dossier_du_code(code)
    res = analyser(code, fichiers, 'importe')
    if not _complet(res):
        if res['valide']:
            raise Stop('pack_invalide')
        from .erreurs5634 import Qualified
        raise Qualified('pack_invalide', precision='; '.join(res['erreurs'][:2]))
    actuel = origine(desk, code)
    if actuel['valide'] and res['version'] <= actuel['version']:
        raise Stop('pack_pas_plus_recent')
    resume = _resume_import(desk, actuel, res)
    ident = 'pki-' + uuid.uuid4().hex
    contenu = {k: v.decode('utf-8') for k, v in fichiers.items()}
    desk.db.execute('INSERT INTO packs56121_imports(id,code,version,empreinte,source,fichiers,etat,propose_par,propose_le,resume) VALUES(?,?,?,?,?,?,?,?,?,?)',
                    (ident, code, res['version'], _sha(bytes(archive)), source, json.dumps(contenu, ensure_ascii=False), 'propose', auteur, _maintenant(),
                     json.dumps(resume, ensure_ascii=False)))
    try:
        desk.audit('packs56121_import_propose', {'code': code, 'version': res['version'], 'source': source, 'par': auteur})
    except Exception:   # noqa: BLE001
        pass
    desk.db.commit()
    return {'id': ident, 'code': code, 'version': res['version'], 'resume': resume,
            'message': 'Pack vérifié (signature valide) et proposé : relisez-le puis acceptez-le pour l’appliquer. Rien n’est encore appliqué.'}


def _resume_import(desk, actuel, neuf):
    """Ce qui change, pièce par pièce ; une pièce adaptée par le cabinet ne sera pas écrasée (mise à jour proposée)."""
    out = []
    for nom, p in sorted(neuf['pieces'].items()):
        ancienne = actuel['pieces'].get(nom) or {}
        if p['etat'] != 'valide':
            out.append({'piece': nom, 'changement': 'écartée', 'message': p.get('message', '')})
            continue
        if ancienne.get('empreinte') == p.get('empreinte'):
            continue
        der = _derniere(desk, neuf['code'], nom) if desk is not None else None
        adaptee = bool(der and der['nature'] in ('adaptation', 'maintien'))
        out.append({'piece': nom, 'changement': 'nouvelle' if not ancienne.get('empreinte') else 'modifiée',
                    'message': 'adaptée par le cabinet : votre version reste en service, la nouvelle version sera proposée' if adaptee else ''})
    return out


def imports(desk, etat_=None):
    sql = 'SELECT id, code, version, source, etat, propose_par, propose_le, decide_par, decide_le, resume, empreinte FROM packs56121_imports'
    rows = _requete(desk, sql + (' WHERE etat=?' if etat_ else '') + ' ORDER BY propose_le DESC LIMIT 50', (etat_,) if etat_ else ())
    cles = ('id', 'code', 'version', 'source', 'etat', 'propose_par', 'propose_le', 'decide_par', 'decide_le', 'resume', 'empreinte')
    out = []
    for r in rows:
        d = dict(zip(cles, r))
        try:
            d['resume'] = json.loads(d['resume'] or '[]')
        except ValueError:
            d['resume'] = []
        out.append(d)
    return out


def decider_import(desk, acteur, ident, accepter, confirme=False):
    """Accord EXPLICITE de l'administrateur (``confirme``) avant toute application ; le contenu enregistré est revérifié."""
    auteur = _acteur(acteur)
    ensure_schema(desk)
    row = desk.db.execute("SELECT id, code, version, fichiers FROM packs56121_imports WHERE id=? AND etat='propose'", (str(ident or ''),)).fetchone()
    if not row:
        raise Stop('import_introuvable')
    if accepter:
        if confirme is not True:
            raise Stop('accord_requis')
        fichiers = {k: v.encode('utf-8') for k, v in json.loads(row[3]).items()}
        res = analyser(row[1], fichiers, 'importe')
        if not _complet(res) or res['version'] != row[2]:
            raise Stop('pack_invalide')
        actuel = origine(desk, row[1])
        if actuel['valide'] and res['version'] <= actuel['version']:
            raise Stop('pack_pas_plus_recent')
    etat_ = 'accepte' if accepter else 'refuse'
    desk.db.execute('UPDATE packs56121_imports SET etat=?, decide_par=?, decide_le=? WHERE id=? AND etat=?', (etat_, auteur, _maintenant(), row[0], 'propose'))
    try:
        desk.audit('packs56121_import_' + etat_, {'code': row[1], 'version': row[2], 'par': auteur})
    except Exception:   # noqa: BLE001
        pass
    desk.db.commit()
    return {'etat': etat_, 'message': ('Pack %s version %d appliqué. Les pièces adaptées par le cabinet ne sont pas écrasées : la nouvelle version est proposée.'
                                       % (row[1], row[2])) if accepter else 'Import refusé : rien n’a été appliqué.'}


# ------------------------------------------------------------------------------------------------ catalogue signé (même mécanisme qu'Open WebUI)
def _local_strict(desk):
    from .data_policy5689 import PolitiqueIllisible, charger as charger_politique
    try:
        return charger_politique(desk.c.get('state_dir'))['mode'] == 'local_strict'
    except PolitiqueIllisible:
        return True


def verifier_catalogue(corps, signature, signataires=None):
    """Catalogue signé des packs : signature (SSHSIG, clé des versions) puis forme ; rend (révision, entrées)."""
    if not signature:
        raise Stop('catalogue_non_signe')
    try:
        _signature_valide(corps, signature, signataires)
    except Stop as ex:
        raise Stop('catalogue_signature_invalide' if str(ex) == 'signature_invalide' else str(ex)) from None
    try:
        data = json.loads(corps.decode('utf-8'))
    except (ValueError, UnicodeDecodeError):
        raise Stop('catalogue_altere') from None
    if not isinstance(data, dict) or data.get('format') != 'axiorhub-packs-1' or not isinstance(data.get('revision'), int) or not isinstance(data.get('packs'), list):
        raise Stop('catalogue_altere')
    entrees = []
    for x in data['packs'][:50]:
        if not isinstance(x, dict) or not dossier_du_code(x.get('code')) or not isinstance(x.get('version'), int) \
                or not re.fullmatch(r'[A-Za-z0-9._-]{1,80}\.zip', str(x.get('fichier') or '')) or not EMPREINTE_RX.fullmatch(str(x.get('empreinte') or '')):
            raise Stop('catalogue_altere')
        entrees.append({'code': dossier_du_code(x['code']), 'version': x['version'], 'fichier': x['fichier'], 'empreinte': x['empreinte']})
    return data['revision'], entrees


def rechercher_catalogue(desk, acteur, telecharger=None, signataires=None):
    """« Chercher dans le catalogue signé » (administrateur, sur demande) : packs nouveaux ou plus récents que ceux en service. Mode local
    strict : aucune tentative ; politique des données exigée ; registre des prestataires (source visible)."""
    _acteur(acteur)
    if _local_strict(desk):
        raise Stop('mode_local_strict')
    from . import openwebui_qualif56121 as OW
    OW._inscrire_prestataire(desk)
    from .data_policy5689 import exiger
    exiger(desk.c, 'mise_a_jour', OW.PRESTATAIRE, finalite='catalogue_packs_de_droit', acteur='serveur')
    telecharger = telecharger or OW._telecharger
    precedent = desk.settings(REGLAGE_CATALOGUE, {}) or {}
    try:
        corps = telecharger(CATALOGUE_URL)
        if corps is None:
            raise Stop('catalogue_absent')
        revision, entrees = verifier_catalogue(corps, telecharger(CATALOGUE_URL + '.sig'), signataires)
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — réseau : rien n'est retenu
        raise Stop('catalogue_injoignable') from None
    if revision < int(precedent.get('revision') or 0):
        raise Stop('catalogue_plus_ancien')
    desk.setting(REGLAGE_CATALOGUE, {'revision': revision, 'le': _maintenant(), 'entrees': entrees})
    offres = []
    for x in entrees:
        actuel = origine(desk, x['code'])
        if not actuel['valide'] or x['version'] > actuel['version']:
            offres.append(dict(x, version_actuelle=actuel['version'] if actuel['valide'] else 0))
    return {'revision': revision, 'offres': offres, 'message': ('%d pack(s) nouveau(x) ou plus récent(s) disponible(s).' % len(offres)) if offres
            else 'Aucun pack plus récent dans le catalogue signé.'}


def recuperer_du_catalogue(desk, acteur, code, telecharger=None, signataires=None):
    """Télécharge l'archive d'un pack du catalogue retenu, vérifie son empreinte et sa signature, puis la PROPOSE (accord requis ensuite)."""
    _acteur(acteur)
    if _local_strict(desk):
        raise Stop('mode_local_strict')
    dossier_code = dossier_du_code(code)
    retenu = desk.settings(REGLAGE_CATALOGUE, {}) or {}
    entree = next((x for x in retenu.get('entrees') or [] if x.get('code') == dossier_code), None)
    if not entree:
        raise Stop('pack_absent_du_catalogue')
    from . import openwebui_qualif56121 as OW
    from .data_policy5689 import exiger
    exiger(desk.c, 'mise_a_jour', OW.PRESTATAIRE, finalite='catalogue_packs_de_droit', acteur='serveur')
    telecharger = telecharger or (lambda url: OW._telecharger(url, MAX_ARCHIVE))
    try:
        archive = telecharger(CATALOGUE_BASE + entree['fichier'])
        signature = telecharger(CATALOGUE_BASE + entree['fichier'] + '.sig')
    except Exception:   # noqa: BLE001
        raise Stop('catalogue_injoignable') from None
    if not archive or _sha(archive) != entree['empreinte']:
        raise Stop('empreinte_archive_fausse')
    return proposer_import(desk, acteur, archive, signature, 'catalogue', signataires)


# ================================================================================================ page « Packs de droit »
ETATS = {'origine': 'Origine', 'adaptee': 'Adaptée par le cabinet', 'mise_a_jour_proposee': 'Mise à jour proposée', 'adaptation_invalide': 'Version du cabinet invalide',
         'ecartee': 'Écartée', 'absente': 'Absente'}
NIVEAUX = {'modules': 'Modules métier vérifiés', 'ouvert': 'Règles tirées des textes officiels, non relues par un avocat du pays : à vérifier',   # 5.6.132
           'cadrage': 'Cadrage seulement : assistance générale, aucun module vérifié pour ce droit'}
PIECES_LIB = {'profil.json': 'Profil (langue, devise, formats, sources)', 'cadrage.json': 'Cadrage de l’IA', 'metier.json': 'Métier (fériés, taxes, registres, fonctions)',
              'playbook.json': 'Playbook'}


def _libelle(org):
    p = org.get('pack') or {}
    return ((p.get('libelles') or {}).get('fr')) or org['code']


def _relecture(org):
    r = (org.get('pack') or {}).get('relecture') or {}
    if r.get('statut') == 'relu':
        return 'Relu par %s le %s' % (r.get('par'), r.get('le'))
    return 'Non relu'


def lien_html(prefix, texte='Packs de droit'):
    """Lien depuis Paramètres › Cabinet › Droit applicable et depuis « Cadrage de l'IA (avancé) » (administrateur)."""
    return '<a class="pk121-lien" href="%s%s">%s</a>' % (e(prefix, quote=True), PAGE, e(texte))


def _url_page(prefix, **args):
    from urllib.parse import urlencode
    return e(prefix + PAGE + ('?' + urlencode(args) if args else ''), quote=True)


def _liste_html(desk, prefix):
    lignes = []
    for code in codes_installes(desk):
        st = etat(desk, code)
        lignes.append('<tr data-pk121-code="%s"><th scope="row"><a href="%s">%s</a><br><small>%s</small></th><td>%s%s</td><td>%s</td><td>%d / %d%s</td>'
                      '<td>%d</td><td>%s</td></tr>' % (
                          e(code, quote=True), _url_page(prefix, code=code), e(_libelle(st)), e(NIVEAUX.get((st['pack'] or {}).get('niveau'), 'Pack écarté')),
                          e(str(st['version']) if st['valide'] else '—'), ' (importé)' if st['source'] == 'importe' else '', e(_relecture(st)),
                          st['valides'], st['valides'] + st['ecartees'], (' · %d écartée(s)' % st['ecartees']) if st['ecartees'] else '', st['adaptees'],
                          ('<strong class="pk121-maj">%d</strong>' % st['mises_a_jour']) if st['mises_a_jour'] else '0'))
    return ('<table class="pk121-table"><caption>Packs de droit</caption><thead><tr><th scope="col">Droit</th><th scope="col">Version</th><th scope="col">Relecture</th>'
            '<th scope="col">Pièces valides</th><th scope="col">Adaptations du cabinet</th><th scope="col">Mises à jour proposées</th></tr></thead><tbody>%s'
            '</tbody></table>' % ''.join(lignes))


def _detail_html(desk, prefix, code):
    st = etat(desk, code)
    pack = st['pack'] or {}
    tete = ('<h2>%s</h2><p>%s · version %s%s · %s · signature : %s</p>' % (
        e(_libelle(st)), e(NIVEAUX.get(pack.get('niveau'), 'Pack écarté')), e(str(st['version']) if st['valide'] else '—'),
        ' (importé)' if st['source'] == 'importe' else '', e(_relecture(st)), e({'verifiee': 'vérifiée', 'invalide': 'invalide'}.get(st['signature'], 'absente'))))
    if pack.get('niveau') == 'cadrage':
        tete += '<p class="ax-alert" role="note">Assistance générale, aucun module vérifié pour ce droit. Délais de procédure : %s.</p>' % e(A_FOURNIR)
    elif pack.get('niveau') == 'ouvert':   # 5.6.132 : droit ouvert ; mention visible, rien n'est bloqué
        tete += ('<p class="pk121-note" role="note">Jours fériés, taxes, mentions de facture et registres : tirés des textes officiels, à vérifier. '
                 '<a href="%s/modele-cabinet?vue=cabinet132&amp;section=pays">Délais de procédure</a></p>' % e(prefix, quote=True))
    for err in st['erreurs']:
        tete += '<p class="ax-alert" role="alert">%s</p>' % e(err)
    lignes = []
    for p in st['pieces']:
        nom = p['nom']
        actions = ['<a href="%s">Voir</a>' % _url_page(prefix, code=code, piece=nom)]
        if p['cabinet'] or p['etat'] == 'mise_a_jour_proposee':
            actions.append('<a href="%s">Comparer</a>' % _url_page(prefix, code=code, piece=nom, comparer='1'))
        msg = p['message'] or '; '.join(p['avertissements'])
        lignes.append('<tr data-pk121-piece="%s"><th scope="row">%s<br><small>%s</small></th><td class="pk121-etat-%s">%s</td><td>%s</td><td>%s</td></tr>' % (
            e(nom, quote=True), e(PIECES_LIB.get(nom, 'Trame')), e(nom), e(p['etat'], quote=True), e(ETATS.get(p['etat'], p['etat'])), e(msg), ' · '.join(actions)))
    regles = ((piece(desk, code, 'metier.json') or {}).get('delais_procedure') or {}).get('regles') or []
    if regles:   # 5.6.132 : sans relecteur, un délai du pack reste affiché, avec sa source et « à vérifier »
        tete += '<h3>Délais fournis par le pack</h3><ul class="pk121-delais">%s</ul>' % ''.join(
            '<li><span>%s</span> · <a href="%s" rel="noopener noreferrer" target="_blank">Source officielle</a> · <span>%s</span></li>' % (
                e(str(r.get('nom') or 'Délai')), e(str(r['source']), quote=True),
                e('Relu par %s' % r['relecteur']) if r.get('relecteur') else 'non relu par un avocat du pays : à vérifier') for r in regles)
    renvois = pack.get('renvois_trames') or []
    pied = ('<p>Trames de la bibliothèque reprises par renvoi : %s.</p>' % e(', '.join(renvois))) if renvois else ''
    pied += ('<p class="pk121-note">Le profil et le cadrage de l’IA se règlent dans Paramètres › IA › « Cadrage de l’IA (avancé) ».</p>')
    for nom, x in sorted(st['ignores']):
        pied += '<p class="pk121-note">%s : %s.</p>' % (e(nom), e(x))
    return ('<section class="pk121-detail" data-pk121-detail="%s">%s<table class="pk121-table"><caption>Pièces</caption><thead><tr><th scope="col">Pièce</th>'
            '<th scope="col">État</th><th scope="col">Message</th><th scope="col">Actions</th></tr></thead><tbody>%s</tbody></table>%s'
            '<p><a href="%s">Retour à la liste</a></p></section>' % (e(code, quote=True), tete, ''.join(lignes), pied, _url_page(prefix)))


def _piece_html(desk, prefix, code, nom, avec_comparaison=False):
    st = etat(desk, code)
    p = next((x for x in st['pieces'] if x['nom'] == nom), None)
    if not p:
        raise Stop('piece_inconnue')
    org = origine(desk, code)
    texte_origine = _texte_origine(org, nom)
    en_service = piece(desk, code, nom)
    if isinstance(en_service, dict):
        en_service = json.dumps(en_service, ensure_ascii=False, indent=1) + '\n'
    out = ['<section class="pk121-piece" data-pk121-code="%s" data-pk121-nom="%s" data-pk121-numero="%d"><h2>%s — %s</h2><p>État : <strong>%s</strong>%s</p>' % (
        e(code, quote=True), e(nom, quote=True), p['numero'], e(_libelle(st)), e(nom), e(ETATS.get(p['etat'], p['etat'])),
        (' · %s' % e(p['message'])) if p['message'] else '')]
    if p['etat'] == 'mise_a_jour_proposee':
        out.append('<p class="ax-alert" role="status">Mise à jour proposée : la version d’origine a changé depuis votre adaptation. Votre version reste en service '
                   'tant que vous ne choisissez pas.</p><p><button type="button" class="ax-btn" data-pk121-action="garder">Garder ma version</button> '
                   '<button type="button" class="ax-btn ghost" data-pk121-action="retablir">Rétablir l’origine</button></p>')
    elif p['cabinet']:
        out.append('<p><button type="button" class="ax-btn ghost" data-pk121-action="retablir">Rétablir l’origine</button></p>')
    if avec_comparaison or p['etat'] == 'mise_a_jour_proposee':
        cmp_ = comparer(desk, code, nom, 'origine', 'cabinet')
        out.append('<h3>Comparer : %s / %s</h3>%s' % (e(cmp_['a']), e(cmp_['b']), '<p>Aucune différence.</p>' if cmp_['identiques'] else
                                                       '<pre class="pk121-diff">%s</pre>' % e('\n'.join(cmp_['lignes']))))
    out.append('<h3>Version en service</h3><pre class="pk121-contenu">%s</pre>' % e(en_service or '(pièce absente ou écartée)'))
    if p['cabinet'] and texte_origine:
        out.append('<details><summary>Version d’origine</summary><pre class="pk121-contenu">%s</pre></details>' % e(texte_origine))
    if p['adaptable'] and p['etat_origine'] == 'valide':
        out.append('<form class="pk121-adapter" data-pk121-adapter><h3>Adapter pour le cabinet</h3><label>Contenu de la version du cabinet'
                   '<textarea name="contenu" rows="18" spellcheck="false">%s</textarea></label><label>Motif (facultatif)<input name="motif" maxlength="300"></label>'
                   '<p><button type="submit" class="ax-btn">Enregistrer la version du cabinet</button></p></form>' % e(en_service or texte_origine))
    elif nom in CJ:
        out.append('<p class="pk121-note">Se règle dans Paramètres › IA › « Cadrage de l’IA (avancé) ».</p>')
    if p['cabinet'] and p['etat_origine'] == 'valide':
        from .propositions_packs56123 import form_html
        out.append(form_html(nom))
    vs = versions(desk, code, nom)
    if vs:
        out.append('<h3>Versions</h3><ol class="pk121-versions">%s</ol>' % ''.join(
            '<li>n° %d — %s — %s — %s%s · <a href="%s">Comparer à l’origine</a></li>' % (
                v['numero'], e({'adaptation': 'adaptation', 'retablissement': 'retour à l’origine', 'maintien': 'version gardée'}.get(v['nature'], v['nature'])),
                e(v['auteur']), e(v['le']), (' — ' + e(v['motif'])) if v['motif'] else '', _url_page(prefix, code=code, piece=nom, comparer=str(v['numero'])))
            for v in vs))
    out.append('<p class="pk121-sortie" role="status" aria-live="polite"></p><p><a href="%s">Retour au pack</a></p></section>' % _url_page(prefix, code=code))
    return ''.join(out)


def _imports_html(desk, prefix):
    props = imports(desk, 'propose')
    items = []
    for i in props:
        resume = ''.join('<li>%s : %s%s</li>' % (e(r['piece']), e(r['changement']), (' — ' + e(r['message'])) if r.get('message') else '') for r in i['resume'])
        items.append('<li data-pk121-import="%s"><strong>%s, version %d</strong> (%s, proposé par %s le %s)<ul>%s</ul>'
                     '<label><input type="checkbox" data-pk121-confirme> J’ai vérifié le contenu et j’accepte l’import</label> '
                     '<button type="button" class="ax-btn" data-pk121-decider="accepter">Accepter l’import</button> '
                     '<button type="button" class="ax-btn ghost" data-pk121-decider="refuser">Refuser</button></li>' % (
                         e(i['id'], quote=True), e(i['code']), i['version'], e({'fichier': 'fichier signé', 'catalogue': 'catalogue signé'}.get(i['source'], i['source'])),
                         e(i['propose_par']), e(i['propose_le']), resume or '<li>Aucune pièce modifiée.</li>'))
    return ('<section class="pk121-imports"><h2>Importer un pack signé</h2><p>Un pack nouveau ou mis à jour n’est importé qu’après vérification de sa signature '
            'puis votre accord explicite. Les pièces adaptées par le cabinet ne sont jamais écrasées.</p>'
            '<form data-pk121-importer><label>Archive du pack (.zip)<input type="file" name="archive" accept=".zip" required></label>'
            '<label>Signature (.sig)<input type="file" name="signature" accept=".sig" required></label>'
            '<p><button type="submit" class="ax-btn">Vérifier et proposer</button></p></form>'
            '<p><button type="button" class="ax-btn ghost" data-pk121-catalogue>Chercher dans le catalogue signé sur GitHub</button></p><ul class="pk121-offres"></ul>'
            '<h3>Imports en attente de votre accord</h3>%s<p class="pk121-sortie" role="status" aria-live="polite"></p></section>' % (
                '<ul>%s</ul>' % ''.join(items) if items else '<p>Aucun import en attente.</p>'))


def page_html(desk, prefix, args, owner, role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    code = dossier_du_code(args.get('code')) if args.get('code') else ''
    nom = str(args.get('piece') or '')
    try:
        from .juridiction56120 import droit_cabinet
        cab = dossier_du_code(droit_cabinet(desk))
    except Exception:   # noqa: BLE001
        cab = 'FR'
    entete = ('<h1>Packs de droit</h1><p class="pk121-intro">Un pack décrit un droit sans code : profil, cadrage de l’IA, jours fériés, taxes, registres, '
              'fonctions proposées, trames et playbook. Rien de juridique n’y est inventé : chaque valeur renvoie à sa source officielle ou reste vide, '
              '« à fournir par un relecteur du pays ». Droit du cabinet : <strong>%s</strong>.</p>' % e(_libelle(origine(desk, cab))))
    if code and nom:
        corps = _piece_html(desk, prefix, code, nom, bool(args.get('comparer')))
    elif code:
        corps = _detail_html(desk, prefix, code)
    else:
        from .propositions_packs56123 import nouveau_pack_html
        corps = _liste_html(desk, prefix) + nouveau_pack_html() + _imports_html(desk, prefix)
        opts = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(_libelle(origine(desk, k)))) for k in codes_installes(desk))
        corps += ('<section><h2>Tester le choix des ressources</h2><p>Essai sur une instruction fictive. Aucune IA et aucun appel sortant.</p>'
                  '<label>Droit <select data-ax-law>%s</select></label> <label>État US ou FED <input maxlength="3" data-ax-state></label> '
                  '<label>Canton ou FED <input maxlength="3" data-ax-canton></label>'
                  '<p><label>Instruction fictive <textarea data-ax-task maxlength="12000">Rédige une assignation en référé-expertise devant le président du tribunal judiciaire.</textarea></label></p>'
                  '<button type="button" class="ax-btn" data-ax-test>Voir les ressources retenues</button>'
                  '<p role="status" data-ax-result></p></section>') % opts
    return '<section class="pk121" data-pk121-page>%s%s</section>' % (entete, corps)


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        try:
            corps = page_html(desk, prefix, args, owner, role)
        except Stop as ex:
            corps = '<section class="pk121"><h1>Packs de droit</h1><p class="ax-alert" role="status">%s</p></section>' % e(message(ex))
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/v56121-packs.js"></script>' % e(prefix, quote=True)
    try:
        from .shell501 import BUNDLE
        if 'v56121-packs.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
            head += '<link rel="stylesheet" href="%s/static/v56121-packs.css">' % e(prefix, quote=True)
    except ImportError:
        pass
    out = page_out(shell('Packs de droit', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


LECTURES = ('liste', 'etat', 'piece', 'comparer', 'versions', 'imports', 'feries')
ECRITURES = ('simuler', 'adapter', 'retablir', 'garder', 'importer', 'decider', 'catalogue/rechercher', 'catalogue/recuperer',
             'proposer')   # 5.6.123 : « Proposer une modification » (propositions_packs56123)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role != 'administrateur':
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    return method == 'POST' and action in ECRITURES


def _sortie(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _sans_valeurs(st):
    st = dict(st)
    st['pieces'] = [{k: v for k, v in p.items() if k != 'cabinet'} | {'adaptee': bool(p['cabinet'])} for p in st['pieces']]
    return st


def api(env, desk, auth, prefix, name, args, method):
    import base64
    import binascii
    from .web567 import actor
    acteur = actor(env)
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        ensure_schema(desk)
        route = name[len(PREFIXE):].split('?', 1)[0].strip('/')
        if method in ('GET', 'HEAD'):
            code = str(args.get('code') or '')
            if route == 'liste':
                return _sortie({'packs': [{k: v for k, v in etat(desk, c).items() if k in ('code', 'version', 'valide', 'source', 'valides', 'ecartees',
                                                                                           'absentes', 'adaptees', 'mises_a_jour')} for c in codes_installes(desk)]})
            if route == 'etat':
                return _sortie(_sans_valeurs(etat(desk, code)))
            if route == 'piece':
                return _sortie({'valeur': piece(desk, code, str(args.get('nom') or ''))})
            if route == 'comparer':
                return _sortie(comparer(desk, code, str(args.get('nom') or ''), str(args.get('a') or 'origine'), str(args.get('b') or 'cabinet')))
            if route == 'versions':
                return _sortie({'versions': versions(desk, code, str(args.get('nom') or ''))})
            if route == 'imports':
                return _sortie({'imports': imports(desk)})
            if route == 'feries':
                try:
                    annee = int(args.get('annee') or 0)
                except ValueError:
                    annee = 0
                region = str(args.get('region') or '')[:40]   # 5.6.132 : Land, canton, communauté autonome
                return _sortie({'feries': feries(code, annee if 1900 < annee < 2200 else date.today().year, desk, region), 'regions': regions(code, desk)})
            raise Stop('route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        code, nom = str(data.get('code') or ''), str(data.get('nom') or '')
        if route == 'simuler':
            from .routage56122 import plan, catalogue
            c = dossier_du_code(code)
            info = catalogue().get(c, {})
            org = origine(desk, c)
            if not _complet(org) or org['version'] != info.get('version'):
                return _sortie({'message': 'Installer la version correspondante du pack de droit.'})
            choix = plan(str(data.get('instruction') or ''), cabinet=code, state=str(data.get('etat') or '').upper(),
                         canton=str(data.get('canton') or '').upper(), strict=True, installed=codes_installes(desk))
            return _sortie({'message': choix['reason'], 'choix': choix})
        if route == 'adapter':
            return _sortie(adapter(desk, acteur, code, nom, data.get('contenu'), data.get('numero'), data.get('motif') or ''))
        if route == 'retablir':
            return _sortie(retablir(desk, acteur, code, nom, data.get('numero')))
        if route == 'garder':
            return _sortie(garder(desk, acteur, code, nom, data.get('numero')))
        if route == 'importer':
            try:
                archive = base64.b64decode(str(data.get('archive') or ''), validate=True)
                signature = base64.b64decode(str(data.get('signature') or ''), validate=True)
            except (binascii.Error, ValueError):
                raise Stop('archive_invalide') from None
            return _sortie(proposer_import(desk, acteur, archive, signature, 'fichier'))
        if route == 'decider':
            return _sortie(decider_import(desk, acteur, data.get('id'), data.get('decision') == 'accepter', data.get('confirme') is True))
        if route == 'catalogue/rechercher':
            return _sortie(rechercher_catalogue(desk, acteur))
        if route == 'catalogue/recuperer':
            return _sortie(recuperer_du_catalogue(desk, acteur, code))
        if route == 'proposer':
            from . import propositions_packs56123 as PR
            return _sortie(PR.preparer(desk, acteur, code, nom, data.get('motif'), data.get('sources'), data.get('signature')))
        raise Stop('route_inconnue')
    except Stop as ex:
        code_ = str(ex).split(':')[0]
        if code_.startswith('proposition_'):
            from .propositions_packs56123 import message as message_proposition
            corps = {'error': code_, 'message': message_proposition(code_)}
        else:
            corps = {'error': code_, 'message': message(code_)}
        precision = (getattr(ex, 'detail', None) or {}).get('precision')
        if precision:
            corps['precision'] = str(precision)[:400]
        return _sortie(corps, STATUTS.get(code_, '422 Unprocessable Entity'))

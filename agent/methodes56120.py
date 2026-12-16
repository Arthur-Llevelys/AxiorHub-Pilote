"""5.6.120 (lots PV3 et PV6) : méthodes du cabinet exportables, et paquets de parcours partagés (cahier 5.6.120, § 4 nonies).

Orientation de l'avocat : « un cabinet numérique libre, utilisable sur vos propres postes, qui conserve vos méthodes et prépare des missions
vérifiables avec l'IA de votre choix ». Les méthodes du cabinet ne dépendent d'aucun fournisseur d'IA : elles sortent dans des fichiers
lisibles (JSON, texte, CSV, DOCX, archives de compétences), décrits par un LISEZMOI et un manifeste à empreintes, et reviennent sur une autre
installation par un APERÇU d'abord. Format documenté dans ``docs/format-methodes-56120.md``.

**PV3 — « Exporter mes méthodes »** (format ``axiorhub-methodes-1``, schéma versionné ``SCHEMA_VERSION``) : modèles de mission du cabinet
(paquets relus), trames de la bibliothèque (texte en service, questionnaire écrit par le cabinet, état de validation), modèles Word du cabinet
(``modele_docx56109``), positions de négociation (``playbook5689``), consignes du cabinet (règles métier ``learning410`` de portée cabinet ou
type de dossier), corrections apprises retenues en règles de style (``apprentissage5651``, portée « Mon style »), compétences du cabinet
(``competences5632`` / ``competences5683`` : paquet déclaré et empreintes, aucun script) et barème d'honoraires (``honoraires5653``). Les
questionnaires (``axiorhub-questionnaire-1``) voyagent avec le modèle de mission ou la trame qui les porte.
L'export réutilise le mécanisme de ``export5688`` : écriture du ZIP comptée et hachée (``Paquet``), nettoyage des secrets (``Nettoyage`` :
clés secrètes retirées, valeurs reconnaissables remplacées), manifeste au même format, vérifié par ``export5688.verifier_manifeste``.
Confidentialité : même règle que l'export de réversibilité, en plus strict — aucun secret, AUCUN dossier client : rien de ce qui est rangé
par dossier n'est lu ; un élément dont le texte mentionne un dossier, un client ou une partie connue de l'installation est écarté (le
rapport ne dit que le nombre et la rubrique).

**PV3 — « Importer des méthodes (aperçu) »** : l'archive est contrôlée (taille, nombre de fichiers, chemins, liens, chiffrement, extensions,
taux de compression, manifeste et empreintes, JSON borné) puis comparée à l'installation : chaque élément est « nouveau », « identique »,
« différent » (conflit) ou « refusé » (motif lisible). Rien n'est écrit avant « Appliquer » ; un conflit garde la version locale tant que
l'administrateur n'a pas choisi ; rien n'est écrasé : une trame, un modèle Word, une position, une compétence arrivent en NOUVELLE version à
relire (brouillon, à valider par l'avocat), l'actuelle reste en service ; un modèle de mission reste « expérimental » ; un barème remplacé est
gardé au journal (ancienne valeur) et la bibliothèque des diligences précédente est copiée à côté.

**PV6 — paquets de parcours** (format ``axiorhub-parcours-1``) : un modèle de mission (ou quelques-uns), ses questionnaires, conditions
d'utilisation, sources et date de relecture, auteur et relecteurs, licence, version, contrôles automatiques, limites connues ; signature
Ed25519 facultative de l'auteur (clé du coffre de l'installation, ``vault567``), vérifiée à l'import, et empreinte du manifeste toujours
affichée. Import en QUARANTAINE : schéma fermé (champ inattendu refusé), ``modeles_mission56120.valider_modele`` (action inconnue refusée),
calculs connus seulement, aucun script, aucune adresse web hors des sources (jamais appelée), aucun code exécuté. Le paquet n'est jamais
activé seul : un avocat du cabinet le relit (droit « Valider un modèle »), puis ses modèles entrent au registre avec le statut
« expérimental », imposé. Aucun téléversement vers un site : l'export reste un fichier local (la bibliothèque commune est hors de ce lot).

Données fictives dans les essais ; aucune sortie réseau dans ce module.
"""
import base64
import copy
from datetime import date, datetime, timezone
import hashlib
from html import escape as e
import io
import json
from pathlib import Path, PurePosixPath
import re
import sqlite3
import unicodedata
import uuid
import zipfile

from .common import Stop, fold

FORMAT_METHODES = 'axiorhub-methodes-1'
FORMAT_PARCOURS = 'axiorhub-parcours-1'
FORMAT_SIGNATURE = 'axiorhub-signature-1'
SCHEMA_VERSION = 1
PREFIXE = 'm56120/methodes/'
SERVICE = 'methodes56120'
ROUTES_GET = ('etat',)
ROUTES_POST = ('exporter', 'importer', 'appliquer', 'abandonner', 'parcours/exporter', 'parcours/importer', 'parcours/relire', 'parcours/retirer',
               'carte')   # 5.6.122 : « + Nouvelle carte » de Produire › Rédiger (avocat ayant le droit « Valider un modèle »)
ROUTES_ADMIN = ('importer', 'appliquer', 'abandonner')
ROLES = ('administrateur', 'avocat')
DOSSIER = 'methodes56120'
LIMITES = {'methodes': {'archive': 20_000_000, 'total': 60_000_000, 'fichier': 20_000_000, 'entrees': 2000,
                        'extensions': ('.json', '.txt', '.csv', '.md', '.docx', '.zip')},
           'parcours': {'archive': 1_000_000, 'total': 4_000_000, 'fichier': 1_000_000, 'entrees': 64, 'extensions': ('.json', '.txt', '.md')}}
TAUX_MAX = 100                       # taux de compression au-delà duquel un fichier de plus d'un mégaoctet est une archive piégée
PROFONDEUR_MAX = 40
MAX_JSON_POST = 200_000
MAX_MODELES_PAQUET = 10
CHEMIN = re.compile(r'^[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}(?:/[A-Za-z0-9_][A-Za-z0-9_.\-]{0,99}){0,5}$')
IDENT = re.compile(r'^[a-z][a-z0-9_]{1,39}$')
ID_IMPORT = re.compile(r'^[0-9a-f]{32}$')
DATE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
URL = re.compile(r'(?i)\b(?:https?|ftps?|sftp|file|wss?|smb|ldap|gopher)://|\b(?:javascript|vbscript|data):(?=\S)')
SCRIPT = re.compile(r'(?i)<\s*script|javascript\s*:|vbscript\s*:|<\?php|^#!|\bon(?:load|error|click)\s*=')
LICENCES = {'CC-BY-4.0': 'Creative Commons Attribution 4.0', 'CC-BY-SA-4.0': 'Creative Commons Attribution, partage dans les mêmes conditions 4.0',
            'CC0-1.0': 'Domaine public (CC0 1.0)', 'AGPL-3.0-or-later': 'GNU AGPL 3.0 ou ultérieure', 'cabinet': 'Usage interne du cabinet (aucune diffusion)'}
SECTIONS = (('modeles_mission', 'Modèles de mission du cabinet', 'Déclarations « axiorhub-modele-mission-1 » des modèles relus par le cabinet, '
             'questionnaires compris ; statut « expérimental » conservé.'),
            ('trames', 'Trames de la bibliothèque', 'Texte en service de chaque trame personnalisée ou ajoutée, questionnaire écrit par le cabinet, sources '
             'et état de validation ; une copie lisible en texte.'),
            ('modeles_word', 'Modèles Word du cabinet', 'Fichiers DOCX à zones balisées, avec leur fiche (type d’acte, droit, juridiction, variante, état).'),
            ('positions', 'Positions de négociation', 'Playbooks par domaine, juridiction et côté : position, acceptable, repli, motif, risque, seuil.'),
            ('consignes', 'Consignes du cabinet', 'Règles métier de portée « cabinet » ou « type de dossier » (jamais celles d’un dossier ou d’un client).'),
            ('corrections', 'Corrections apprises', 'Règles de style retenues à partir des corrections de l’avocat (portée « Mon style »), expurgées.'),
            ('competences', 'Compétences du cabinet', 'Paquets déclarés (SKILL.md, fiches, manifeste, empreintes) ; aucun script exécuté ni transmis.'),
            ('bareme', 'Barème et tarifs', 'Réglages d’honoraires du cabinet et bibliothèque des diligences importée, s’il y en a une.'))
LIBELLES_SECTIONS = {s: l for s, l, _d in SECTIONS}
STATUTS = {'nouveau': 'Nouveau', 'identique': 'Identique', 'different': 'Différent', 'refuse': 'Refusé'}
DECISIONS = {'importer': 'Importer', 'ignorer': 'Ne pas importer', 'garder_local': 'Garder la version de cette installation',
             'nouvelle_version': 'Importer comme nouvelle version à relire (l’actuelle reste en service)',
             'remplacer': 'Remplacer (l’ancien réglage est gardé au journal)', 'copie': 'Importer comme copie (autre identifiant)'}
ETATS_IMPORT = {'apercu': 'Aperçu à décider', 'applique': 'Appliqué', 'abandonne': 'Abandonné', 'quarantaine': 'En quarantaine : à relire par un avocat',
                'active': 'Relu et activé (expérimental)', 'refuse': 'Refusé à l’import', 'refuse_relecture': 'Refusé à la relecture', 'retire': 'Retiré'}
CONFIDENTIALITE = ('Aucun secret (mots de passe, jetons, clés, coffre) ni aucune donnée de dossier : rien de ce qui est rangé par dossier n’est lu, et '
                   'un élément qui mentionne un dossier, un client ou une partie connue de l’installation est écarté.')
MESSAGES = {
    'role_insuffisant': 'Votre rôle ne permet pas cette action : demandez à l’administrateur ou à l’avocat du cabinet.',
    'validation_avocat_requise': 'La relecture d’un paquet de parcours est réservée à un avocat du cabinet (droit « Valider un modèle »).',
    'route_inconnue': 'Action inconnue.',
    'archive_illisible': 'Ce fichier n’est pas une archive ZIP lisible.',
    'archive_trop_volumineuse': 'Archive trop volumineuse pour être importée.',
    'archive_trop_de_fichiers': 'Archive refusée : elle contient trop de fichiers.',
    'archive_piegee': 'Archive refusée : un fichier y est déguisé (lien, doublon, compression anormale ou taille annoncée fausse).',
    'archive_chiffree': 'Archive refusée : un fichier y est chiffré.',
    'chemin_hors_dossier': 'Archive refusée : un chemin sort du dossier de l’archive ou porte des caractères non admis.',
    'fichier_interdit': 'Archive refusée : elle contient un fichier d’un type non admis (script, programme, page web…).',
    'manifeste_absent': 'Archive refusée : le manifeste (MANIFEST.json) est absent.',
    'manifeste_illisible': 'Archive refusée : le manifeste est illisible ou n’est pas du format attendu.',
    'manifeste_incorrect': 'Archive refusée : un fichier ne correspond pas au manifeste (empreinte, taille, fichier manquant ou en trop).',
    'format_inconnu': 'Ce fichier n’est pas du format attendu (méthodes du cabinet ou paquet de parcours).',
    'schema_trop_recent': 'Ce fichier vient d’une version plus récente d’AxiorHub : mettez à jour avant de l’importer.',
    'json_illisible': 'Un fichier JSON de l’archive est illisible ou trop imbriqué.',
    'champ_inattendu': 'Champ inattendu dans le paquet',
    'champ_requis': 'Champ requis absent ou mal formé dans le paquet',
    'licence_inconnue': 'Licence non reconnue : choisissez une licence de la liste.',
    'modele_invalide': 'Modèle de mission refusé',
    'calcul_inconnu': 'Modèle de mission refusé : il demande un calcul qui n’existe pas dans AxiorHub.',
    'script_interdit': 'Refusé : un texte contient un script ou une instruction exécutable.',
    'adresse_web_interdite': 'Refusé : une adresse web figure hors des sources (aucune adresse n’est appelée à l’import).',
    'trop_de_modeles': 'Un paquet contient dix modèles de mission au plus.',
    'signature_invalide': 'Paquet refusé : la signature de l’auteur ne correspond pas au contenu (paquet modifié après signature).',
    'signature_illisible': 'Paquet refusé : la signature est mal formée.',
    'chiffrement_indisponible': 'Signature impossible sur ce poste : la bibliothèque de chiffrement est absente.',
    'import_absent': 'Import introuvable, ou déjà traité.',
    'version_perimee': 'L’aperçu a changé depuis l’affichage : rechargez la page.',
    'empreinte_perimee': 'Le paquet affiché n’est plus celui en quarantaine : rechargez la page.',
    'decision_invalide': 'Une décision n’est pas admise pour cet élément.',
    'archive_modifiee': 'Le fichier gardé pour l’aperçu a changé : recommencez l’import.',
    'modele_inconnu': 'Ce modèle de mission n’existe pas, ou plus.',
    'requete_trop_longue': 'Demande trop volumineuse.',
    'type_contenu_invalide': 'Envoyez l’archive telle quelle (fichier ZIP).',
    'auteur_requis': 'Indiquez l’auteur du parcours.',
    'date_invalide': 'Date attendue au format AAAA-MM-JJ.',
    'confirmation_relecture_requise': 'Cochez « J’ai relu ce parcours sur ses sources » avant de l’activer.',
    'deja_traite': 'Ce paquet a déjà été relu.',
    'base_occupee': 'Base occupée : nouvel essai dans un instant.',
    'mention_dossier': 'Écarté : le texte mentionne un dossier, un client ou une partie de l’installation.',
    'secret_present': 'Écarté : le texte contient une valeur de nature secrète.',
    'element_illisible': 'Élément illisible dans l’archive.',
    'trame_inconnue': 'Trame de la bibliothèque inconnue sur cette installation.',
    'fourni_par_axiorhub': 'Modèle fourni avec AxiorHub sous le même identifiant : importez-le comme copie.',
    # 5.6.122 : « + Nouvelle carte » (Produire › Rédiger)
    'carte_titre_requis': 'Indiquez le titre de la carte (3 à 120 caractères).',
    'carte_instructions_requises': 'Indiquez les instructions de rédaction (10 à 4 000 caractères).',
    'carte_description_trop_longue': 'La description courte tient en 300 caractères au plus.',
    'carte_categorie_inconnue': 'Choisissez une catégorie de la page Rédiger.',
    'carte_questions_invalides': 'Douze questions au plus, de 200 caractères chacune au plus (une par ligne).',
    'carte_creation_reservee': 'La création d’une carte est réservée à un avocat du cabinet (droit « Valider un modèle »).',
}
STATUTS_HTTP = {'role_insuffisant': '403 Forbidden', 'validation_avocat_requise': '403 Forbidden', 'carte_creation_reservee': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
                'route_inconnue': '404 Not Found', 'import_absent': '404 Not Found', 'modele_inconnu': '404 Not Found',
                'version_perimee': '409 Conflict', 'empreinte_perimee': '409 Conflict', 'deja_traite': '409 Conflict',
                'requete_trop_longue': '413 Payload Too Large', 'archive_trop_volumineuse': '413 Payload Too Large'}
SCHEMA = '''
CREATE TABLE IF NOT EXISTS methodes56120_imports(id TEXT PRIMARY KEY, genre TEXT NOT NULL, par TEXT NOT NULL, role TEXT NOT NULL DEFAULT '',
  le TEXT NOT NULL, nom TEXT NOT NULL DEFAULT '', sha256 TEXT NOT NULL, taille INTEGER NOT NULL DEFAULT 0, etat TEXT NOT NULL,
  revision INTEGER NOT NULL DEFAULT 1, analyse_json TEXT NOT NULL DEFAULT '{}', decisions_json TEXT NOT NULL DEFAULT '{}',
  resultat_json TEXT NOT NULL DEFAULT '{}', decide_par TEXT NOT NULL DEFAULT '', decide_le TEXT NOT NULL DEFAULT '', maj_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS methodes56120_imports_etat ON methodes56120_imports(genre, etat, le);
CREATE TABLE IF NOT EXISTS methodes56120_modeles(id TEXT NOT NULL, version INTEGER NOT NULL, paquet TEXT NOT NULL DEFAULT '',
  origine TEXT NOT NULL, declaration_json TEXT NOT NULL, empreinte TEXT NOT NULL, statut TEXT NOT NULL DEFAULT 'experimental',
  etat TEXT NOT NULL DEFAULT 'actif', relu_par TEXT NOT NULL DEFAULT '', relu_le TEXT NOT NULL DEFAULT '', licence TEXT NOT NULL DEFAULT '',
  auteur TEXT NOT NULL DEFAULT '', note TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, PRIMARY KEY(id, version));
CREATE TABLE IF NOT EXISTS methodes56120_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, import_id TEXT NOT NULL DEFAULT '', evenement TEXT NOT NULL,
  detail TEXT NOT NULL DEFAULT '{}', par TEXT NOT NULL DEFAULT '', le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS methodes56120_journal_i ON methodes56120_journal(import_id, id);
'''
# Réversibilité (``export5688.MODULES_DECLARANTS``) : modèles de mission du cabinet et journal des imports (décisions, anciennes valeurs du barème).
EXPORT = (('modeles', 'modeles_de_mission_du_cabinet', 'methodes56120_modeles', 'desk.sqlite3', None),
          ('modeles', 'journal_des_methodes', 'methodes56120_journal', 'desk.sqlite3', None))
EXPORT_EXCLUES = (('methodes56120_imports', 'Aperçus et quarantaines d’import (états transitoires, analyse recalculable depuis l’archive) ; les '
                   'décisions et leurs effets sont dans le journal des méthodes, exporté.'),)
_PRET = set()
_DECLARES = {}        # identifiant de modèle → (dossier d'état, version, empreinte) : modèles du cabinet déclarés au registre par ce processus


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(valeur):
    return hashlib.sha256(valeur if isinstance(valeur, (bytes, bytearray)) else str(valeur).encode('utf-8')).hexdigest()


def _canon(valeur):
    return json.dumps(valeur, ensure_ascii=False, sort_keys=True, separators=(',', ':'), default=str)


def _jbytes(valeur):
    return (json.dumps(valeur, ensure_ascii=False, indent=1, sort_keys=True, default=str) + '\n').encode('utf-8')


def ensure_schema(desk):
    """Migration additive et rejouable ; une clé par connexion ouverte (jamais ``st_ctime``), ensemble borné."""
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


def message(code, precision=''):
    code = str(code or '').split(':')[0]
    texte = MESSAGES.get(code)
    if texte is None:
        from .erreurs5634 import explain
        texte = explain(code)
    return texte + (' : %s.' % precision if precision and not texte.endswith('.') else (' (%s)' % precision if precision else ''))


class Refus(Stop):
    """Refus qualifié : code de la table ``MESSAGES`` et précision lisible (champ, fichier, étape)."""

    def __init__(self, code, precision=''):
        super().__init__(code)
        self.code, self.precision = code, str(precision or '')[:300]


def _journal(desk, import_id, evenement, detail=None, par=''):
    desk.db.execute('INSERT INTO methodes56120_journal(import_id,evenement,detail,par,le) VALUES(?,?,?,?,?)',
                    (str(import_id or ''), evenement, _canon(detail or {}), str(par)[:160], _maintenant()))


def _racine(desk):
    p = Path(desk.c['state_dir']) / DOSSIER
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    return p


def _table(desk, nom):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    except sqlite3.Error:
        return False


def _nom_fichier(texte, empreinte=''):
    base = re.sub(r'[^a-z0-9_-]+', '_', fold(str(texte or ''))).strip('_')[:60] or 'element'
    return base + ('-' + empreinte[:8] if empreinte else '')


# ======================================================================================== garde : aucun dossier, aucun secret
class Garde:
    """Noms des dossiers, clients, alias, références et parties connus de l'installation (registre complet, parties du dossier) : un élément
    dont le texte en mentionne un est écarté de l'export. Comparaison sans casse ni accents, sur des mots entiers ; noms de moins de quatre
    lettres ignorés (trop de faux positifs)."""

    def __init__(self, desk):
        from .common import load_matters
        noms = set()
        try:
            matters = load_matters(desk.c, unfiltered=True)
        except Exception:   # noqa: BLE001 — registre illisible : aucune garde possible, l'export s'arrête (jamais supposé vide)
            raise Stop('registre_dossiers_illisible') from None
        for m in matters:
            for v in [m.get('id'), m.get('client_name'), m.get('name'), m.get('title')] + list(m.get('aliases') or []) + list(m.get('references') or []):
                if v:
                    noms.add(str(v))
        if _table(desk, 'd51_parties'):
            for (nom,) in desk.db.execute('SELECT display_name FROM d51_parties'):
                if nom:
                    noms.add(str(nom))
        propres = set()
        for n in noms:
            t = ' '.join(re.sub(r'[^a-z0-9]+', ' ', fold(n)).split())
            if len(t.replace(' ', '')) >= 4:
                propres.add(t)
        self.noms = sorted(propres, key=len, reverse=True)

    def mentionne(self, texte):
        t = ' ' + ' '.join(re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or ''))).split()) + ' '
        return any(' %s ' % n in t for n in self.noms)


class Nettoyeur:
    """Secrets retirés avec les déclarations de ``export5688`` (``_secrete`` pour les clés, ``VALEUR_SECRETE`` pour les valeurs) ; à la
    différence de ``export5688.Nettoyage``, un texte n'est jamais relu comme du JSON (le texte d'une trame reste octet pour octet)."""

    def __init__(self):
        self.retires = 0

    def valeur(self, v):
        from .export5688 import RETIRE, VALEUR_SECRETE, _secrete
        if isinstance(v, dict):
            out = {}
            for k, x in v.items():
                if _secrete(k):
                    self.retires += 1
                    continue
                out[k] = self.valeur(x)
            return out
        if isinstance(v, (list, tuple)):
            return [self.valeur(x) for x in v]
        if isinstance(v, str):
            propre, n = VALEUR_SECRETE.subn(RETIRE, v)
            self.retires += n
            return propre
        return v


def _secret_present(texte):
    from .export5688 import VALEUR_SECRETE
    return bool(VALEUR_SECRETE.search(str(texte or '')))


# ======================================================================================== lecture des méthodes d'une installation
def _el(section, cle, libelle, empreinte, fichiers, meta=None, texte=''):
    """Élément d'une rubrique : clé de rapprochement, libellé, empreinte du contenu, fichiers (chemin → octets), métadonnées de l'index."""
    return {'section': section, 'cle': str(cle), 'libelle': str(libelle or cle)[:200], 'empreinte': empreinte, 'fichiers': fichiers,
            'meta': meta or {}, 'texte': texte}


def _empreinte_modele(decl):
    d = {k: v for k, v in decl.items() if k != 'statut'}
    return _sha(_canon(d))


def _lire_modeles(desk):
    ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT m.* FROM methodes56120_modeles m WHERE m.etat='actif' AND m.version=(SELECT MAX(version) FROM methodes56120_modeles x "
                             "WHERE x.id=m.id AND x.etat='actif') ORDER BY m.id"):
        decl = json.loads(r['declaration_json'])
        decl['statut'] = 'experimental'
        nom = 'modeles_mission/%s.json' % r['id']
        out.append(_el('modeles_mission', r['id'], decl.get('libelle'), _empreinte_modele(decl), {nom: _jbytes(decl)},
                       {'version': r['version'], 'statut': 'experimental', 'relu_par': r['relu_par'], 'relu_le': r['relu_le'], 'licence': r['licence'],
                        'auteur': r['auteur'], 'origine': r['origine']}, _canon(decl)))
    return out


def _cle_trame(row, builtin):
    return str(row['id']) if builtin else 'cab:' + ' '.join(re.sub(r'[^a-z0-9]+', ' ', fold(row['titre'] or '')).split())


def _lire_trames(desk):
    from . import bibliotheque5639 as lib, modeles5684
    lib.schema(desk)
    modeles5684.schema(desk)
    out = []
    for row in desk.db.execute('SELECT * FROM bibliotheque5639 ORDER BY id').fetchall():
        texte = str(row['texte'] or '')
        if not texte.strip():
            continue                     # modèle Word seul : il voyage dans la rubrique « Modèles Word » s'il y est enregistré
        builtin = row['id'] in lib.BUILTIN
        v = desk.db.execute('SELECT * FROM template_versions5684 WHERE template_id=? ORDER BY version DESC LIMIT 1', (row['id'],)).fetchone()
        v = dict(v) if v else {}
        questionnaire = None
        try:
            q = json.loads(v.get('questionnaire') or '{}')
            if q.get('origine') == 'cabinet':
                questionnaire = q
        except ValueError:
            pass
        try:
            sources = json.loads(v.get('legal_sources') or '[]')
        except ValueError:
            sources = []
        data = {'format': 'axiorhub-trame-1', 'id': row['id'], 'fournie_par_axiorhub': builtin, 'titre': row['titre'] or '', 'langue': row['langue'],
                'droit': row['droit'], 'categorie': row['categorie'], 'texte': texte, 'type_acte': v.get('document_type') or '',
                'etat': v.get('state') or '', 'valide_par': v.get('validated_by') or '', 'valide_le': v.get('review_date') or '',
                'reexamen_le': v.get('reexamen_le') or '', 'sources': sources, 'questionnaire': questionnaire}
        emp = _sha(texte)
        base = 'trames/%s' % _nom_fichier(row['id'] if builtin else row['titre'], emp)
        out.append(_el('trames', _cle_trame(row, builtin), row['titre'] or row['id'], emp,
                       {base + '.json': _jbytes(data), base + '.txt': (texte + '\n').encode('utf-8')},
                       {'id': row['id'], 'etat': data['etat'], 'valide_par': data['valide_par'], 'valide_le': data['valide_le'],
                        'questionnaire': bool(questionnaire), 'fournie_par_axiorhub': builtin}, texte + ' ' + _canon(questionnaire or {})))
    return out


def _cle_word(r):
    return '|'.join(str((r[k] if k in r.keys() else '') or '') for k in ('type_acte', 'droit', 'juridiction', 'variante', 'nom'))


def _lire_word(desk):
    from . import modele_docx56109 as M, modeles_mission56120 as MM
    M.ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM modeles_actes56109 WHERE etat IN ('valide','brouillon') AND exemple=0 ORDER BY type_acte, nom, version").fetchall():
        try:
            raw = M.octets_modele(desk, dict(r))
        except (Stop, OSError):
            continue                     # copie privée absente ou modifiée : jamais exportée (le rapport du manifeste le dit par le compte)
        meta = {k: r[k] for k in ('nom', 'type_acte', 'droit', 'juridiction', 'variante', 'version', 'etat', 'sha256', 'valide_par', 'valide_le')}
        nom = 'modeles_word/%s.docx' % _nom_fichier(r['nom'], r['sha256'])
        try:
            texte = ' '.join(MM._texte_docx(raw))
        except (zipfile.BadZipFile, KeyError, ValueError, SyntaxError):
            texte = ''
        out.append(_el('modeles_word', _cle_word(r), r['nom'], r['sha256'], {nom: raw}, meta, texte + ' ' + r['nom']))
    return out


def _lire_positions(desk):
    from . import playbook5689 as P
    P.schema(desk)
    choisis = {}
    for r in desk.db.execute("SELECT * FROM playbooks5689 WHERE etat IN ('publie','brouillon') ORDER BY version").fetchall():
        k = (r['domaine'], r['juridiction'], r['cote'])
        if k not in choisis or r['etat'] == 'publie' or choisis[k]['etat'] != 'publie':
            choisis[k] = dict(r)
    out = []
    for k, r in sorted(choisis.items()):
        regles = P.regles_de(desk, r['id'])
        data = {'format': 'axiorhub-positions-1', 'domaine': r['domaine'], 'juridiction': r['juridiction'], 'cote': r['cote'], 'titre': r['titre'],
                'modele_ref': r['modele_ref'], 'etat': r['etat'], 'version': r['version'], 'publie_par': r['publie_par'], 'publie_le': r['publie_le'],
                'regles': regles}
        emp = _sha(_canon({'titre': r['titre'], 'modele_ref': r['modele_ref'], 'regles': regles}))
        nom = 'positions/%s.json' % _nom_fichier('%s-%s-%s' % k, emp)
        out.append(_el('positions', '|'.join(k), '%s — %s (%s)' % k, emp, {nom: _jbytes(data)},
                       {'etat': r['etat'], 'version': r['version'], 'regles': len(regles)}, _canon(data)))
    return out


def _lire_consignes(desk):
    from . import learning410
    learning410.ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM business_rules_v410 WHERE scope IN ('cabinet','matter_type') AND status IN ('active','paused') ORDER BY id").fetchall():
        data = {k: r[k] for k in ('scope', 'scope_value', 'purpose', 'rule_type', 'instruction', 'status', 'version')}
        emp = _sha(_canon([r['scope'], r['scope_value'], r['purpose'], r['rule_type'], r['instruction']]))
        out.append(_el('consignes', '%s|%s|%s|%s|%s' % (r['scope'], r['scope_value'], r['purpose'], r['rule_type'], emp[:16]), r['instruction'][:120], emp,
                       {}, data, r['instruction'] + ' ' + r['scope_value']))
    return out


def _lire_corrections(desk):
    from . import apprentissage5651 as AP
    AP.ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM d51_learned WHERE scope='style' AND status='active' ORDER BY created").fetchall():
        data = {k: r[k] for k in ('owner', 'category', 'before', 'after', 'instruction', 'version')}
        emp = _sha(_canon([r['owner'], r['category'], r['before'], r['after'], r['instruction']]))
        out.append(_el('corrections', '%s|%s|%s' % (r['owner'], r['category'], emp[:16]), r['instruction'][:120], emp, {}, data,
                       ' '.join((r['before'], r['after'], r['instruction']))))
    return out


def _slug(texte):
    return re.sub(r'[^a-z0-9]+', '-', fold(str(texte or ''))).strip('-')[:60] or 'competence'


def _lire_competences(desk):
    from . import competences5632 as C, competences5683 as C83
    C.schema(desk)
    C83.schema(desk)
    out = []
    for st in desk.db.execute("SELECT * FROM skill_state5632 WHERE scope='cabinet' ORDER BY id").fetchall():
        r = desk.db.execute('SELECT * FROM skills5632 WHERE id=? AND version=?', (st['id'], st['active_version'])).fetchone()
        if not r or r['origin'] == 'builtin':
            continue
        raw = C83.export_package(desk, dict(r))
        nom = 'competences/%s.zip' % _nom_fichier(r['name'], r['sha256'])
        out.append(_el('competences', _slug(r['name']), r['name'], r['sha256'], {nom: raw},
                       {'version': r['version'], 'origine': r['origin'], 'active': bool(st['enabled'])}, r['instructions'] + ' ' + r['description']))
    return out


def _lire_bareme(desk):
    from . import honoraires5653 as H
    out = []
    reglages = desk.settings(H.SETTING, None)
    if isinstance(reglages, dict) and reglages:
        out.append(_el('bareme', 'reglages', 'Réglages d’honoraires du cabinet', _sha(_canon(reglages)), {'bareme/reglages.json': _jbytes(reglages)},
                       {'taux_horaire': str(reglages.get('taux_horaire') or '')}, _canon(reglages)))
    fichier = Path(desk.c['state_dir']) / 'honoraires5653' / 'bibliotheque.json'
    if fichier.is_file():
        raw = fichier.read_bytes()
        out.append(_el('bareme', 'bibliotheque', 'Bibliothèque des diligences', _sha(raw), {'bareme/bibliotheque.json': raw}, {}, raw.decode('utf-8', 'replace')))
    return out


LECTEURS = {'modeles_mission': _lire_modeles, 'trames': _lire_trames, 'modeles_word': _lire_word, 'positions': _lire_positions,
            'consignes': _lire_consignes, 'corrections': _lire_corrections, 'competences': _lire_competences, 'bareme': _lire_bareme}


def lire_methodes(desk):
    """{rubrique: [éléments]} des méthodes de l'installation (rubrique illisible : vide, signalée par ``erreurs``)."""
    out, erreurs = {}, {}
    for section, _l, _d in SECTIONS:
        try:
            out[section] = LECTEURS[section](desk)
        except (Stop, sqlite3.Error, ValueError, OSError) as ex:
            out[section], erreurs[section] = [], str(ex).split(':')[0]
    return out, erreurs


COMPTES = {'modeles_mission': "SELECT COUNT(DISTINCT id) FROM methodes56120_modeles WHERE etat='actif'",
           'trames': "SELECT COUNT(*) FROM bibliotheque5639 WHERE texte<>''",
           'modeles_word': "SELECT COUNT(*) FROM modeles_actes56109 WHERE etat IN ('valide','brouillon') AND exemple=0",
           'positions': "SELECT COUNT(DISTINCT domaine||'|'||juridiction||'|'||cote) FROM playbooks5689 WHERE etat IN ('publie','brouillon')",
           'consignes': "SELECT COUNT(*) FROM business_rules_v410 WHERE scope IN ('cabinet','matter_type') AND status IN ('active','paused')",
           'corrections': "SELECT COUNT(*) FROM d51_learned WHERE scope='style' AND status='active'",
           'competences': "SELECT COUNT(*) FROM skill_state5632 s JOIN skills5632 k ON k.id=s.id AND k.version=s.active_version WHERE s.scope='cabinet' "
                          "AND k.origin<>'builtin'",
           'bareme': None}


def compter_methodes(desk):
    """Nombre d'éléments par rubrique, par des comptes SQL (affichage des Paramètres : aucune lecture des fichiers) ; table absente : 0."""
    from . import honoraires5653 as H
    out = {}
    for section, sql in COMPTES.items():
        try:
            if section == 'bareme':
                out[section] = int(bool(desk.settings(H.SETTING, None))) + int((Path(desk.c['state_dir']) / 'honoraires5653' / 'bibliotheque.json').is_file())
            else:
                out[section] = int(desk.db.execute(sql).fetchone()[0])
        except (sqlite3.Error, OSError, TypeError):
            out[section] = 0
    return out


# ======================================================================================== PV3 : export
def _lisezmoi_methodes(meta):
    lignes = ['Méthodes du cabinet — AxiorHub Pilote', '=' * 38, '',
              'Créé le %s avec la version %s (format %s, schéma %d).' % (meta['cree'], meta['version'], FORMAT_METHODES, SCHEMA_VERSION), '',
              'Ce dossier contient les méthodes de travail du cabinet dans des formats ouverts, lisibles sans AxiorHub et sans aucun fournisseur d’IA :',
              '- fichiers .json : valeurs exactes (UTF-8) ; chaque rubrique a un index.json (une ligne par élément : clé, libellé, empreinte, fichiers) ;',
              '- fichiers .txt : copie lisible du texte d’une trame ; .csv : mêmes consignes et règles pour un tableur ;',
              '- fichiers .docx : modèles Word du cabinet ; fichiers .zip de competences/ : paquets déclarés (SKILL.md, fiches), sans script ;',
              '- MANIFEST.json : taille et empreinte SHA-256 de chaque fichier (contrôle d’intégrité à l’import).', '', 'Rubriques :']
    for section, libelle, description in SECTIONS:
        s = meta['sections'].get(section) or {}
        lignes.append('- %s/ : %s — %d élément(s). %s' % (section, libelle, int(s.get('elements') or 0), description))
        if s.get('ecartes'):
            lignes.append('  %d élément(s) écarté(s) (mention d’un dossier, d’un client ou d’une partie, ou valeur secrète).' % s['ecartes'])
    lignes += ['', 'Confidentialité : ' + CONFIDENTIALITE, '',
               'Réimport sur une autre installation : Paramètres › Méthodes du cabinet › « Importer des méthodes (aperçu) ». Un aperçu montre chaque',
               'élément nouveau, identique, différent ou refusé ; rien n’est écrit avant votre décision, rien n’est écrasé. Description du format :',
               'docs/format-methodes-56120.md dans le dépôt d’AxiorHub.', '']
    return '\n'.join(lignes).encode('utf-8')


def _csv(colonnes, lignes):
    import csv
    from .export5688 import cellule
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=';')
    w.writerow(colonnes)
    for ligne in lignes:
        w.writerow([cellule(ligne.get(c)) for c in colonnes])
    return ('﻿' + buf.getvalue()).encode('utf-8')


def _ecrire_zip(desk, contenus, manifeste, signature=None):
    """Écrit le ZIP avec ``export5688.Paquet`` (chaque fichier compté et haché), puis le manifeste ; rend les octets. Fichier temporaire privé,
    retiré aussitôt (aucun export laissé sur le disque)."""
    from .export5688 import Paquet, _info
    tmp = _racine(desk) / ('export-%s.zip.part' % uuid.uuid4().hex)
    paquet = Paquet(tmp)
    try:
        for chemin, (section, raw) in contenus.items():
            with paquet.fichier(chemin, **({'domaine': section} if section else {})) as sortie:
                sortie.write(raw)
        octets_manifeste = json.dumps({**manifeste, 'fichiers': paquet.fichiers}, ensure_ascii=False, indent=1).encode('utf-8')
        with paquet.zip.open(_info('MANIFEST.json'), 'w') as sortie:
            sortie.write(octets_manifeste)
        if signature is not None:
            with paquet.zip.open(_info('SIGNATURE.json'), 'w') as sortie:
                sortie.write(_jbytes(signature(octets_manifeste)))
        paquet.close()
        return tmp.read_bytes(), octets_manifeste
    finally:
        try:
            paquet.close()
        except Exception:   # noqa: BLE001 — déjà fermé
            pass
        tmp.unlink(missing_ok=True)


def exporter_methodes(desk, owner, role):
    """« Exporter mes méthodes » : rend (octets du ZIP, nom de fichier, résumé). Aucun fichier conservé sur le serveur ; export tracé."""
    from . import __version__
    if role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    garde = Garde(desk)
    net = Nettoyeur()
    methodes, erreurs = lire_methodes(desk)
    contenus, sections = {}, {}
    for section, libelle, _d in SECTIONS:
        index, ecartes, tableau = [], 0, []
        for el in methodes.get(section, []):
            if garde.mentionne(el['texte'] + ' ' + el['libelle']):
                ecartes += 1
                continue
            if _secret_present(el['texte']):
                ecartes += 1
                continue
            fichiers = []
            for chemin, raw in el['fichiers'].items():
                if chemin.endswith('.json'):
                    raw = _jbytes(net.valeur(json.loads(raw.decode('utf-8'))))
                contenus[chemin] = (section, raw)
                fichiers.append(chemin)
            entree = {'cle': el['cle'], 'libelle': el['libelle'], 'empreinte': el['empreinte'], 'fichiers': fichiers, **net.valeur(el['meta'])}
            index.append(entree)
            if section in ('consignes', 'corrections'):
                tableau.append(entree)
        if section in ('consignes', 'corrections') and tableau:
            colonnes = list(dict.fromkeys(k for x in tableau for k in x if k != 'fichiers'))
            contenus['%s/%s.csv' % (section, section)] = (section, _csv(colonnes, tableau))
        contenus['%s/index.json' % section] = (section, _jbytes(index))
        sections[section] = {'libelle': libelle, 'elements': len(index), 'ecartes': ecartes, 'erreur': erreurs.get(section, '')}
    meta = {'format': FORMAT_METHODES, 'schema': SCHEMA_VERSION, 'cree': desk.now(), 'version': __version__,
            'description': 'Méthodes du cabinet (modèles de mission, trames, modèles Word, positions, consignes, corrections apprises, compétences, '
                           'barème) dans des fichiers lisibles ; indépendant de tout fournisseur d’IA.',
            'confidentialite': CONFIDENTIALITE, 'sections': sections, 'secrets_retires': net.retires}
    contenus = {'LISEZMOI.txt': ('', _lisezmoi_methodes(meta)), **contenus}
    raw, _m = _ecrire_zip(desk, contenus, meta)
    nom = 'axiorhub-methodes-%s.zip' % date.today().isoformat()
    total = sum(s['elements'] for s in sections.values())
    desk.audit('methodes56120_export', {'par': str(owner)[:120], 'elements': total, 'sha256': _sha(raw), 'ecartes': sum(s['ecartes'] for s in sections.values())})
    return raw, nom, {'elements': total, 'sections': sections, 'sha256': _sha(raw), 'taille': len(raw)}


# ======================================================================================== contrôle d'une archive reçue (méthodes ou paquet)
def _chemin_sur(nom):
    if not isinstance(nom, str) or '\\' in nom or '\x00' in nom or unicodedata.normalize('NFC', nom) != nom:
        raise Refus('chemin_hors_dossier', str(nom)[:120])
    p = PurePosixPath(nom)
    if p.is_absolute() or '..' in p.parts or not CHEMIN.fullmatch(nom):
        raise Refus('chemin_hors_dossier', nom[:120])
    return nom


def _json(raw, nom=''):
    try:
        texte = raw.decode('utf-8')

        def interdit(_v):
            raise ValueError('constante')
        valeur = json.loads(texte, parse_constant=interdit)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise Refus('json_illisible', nom) from None

    def profondeur(v, n=0):
        if n > PROFONDEUR_MAX:
            raise Refus('json_illisible', nom)
        if isinstance(v, dict):
            for x in v.values():
                profondeur(x, n + 1)
        elif isinstance(v, list):
            for x in v:
                profondeur(x, n + 1)
    profondeur(valeur)
    return valeur


class Archive:
    """Archive reçue, contrôlée AVANT toute lecture de contenu : taille, nombre de fichiers, chemins (aucun chemin absolu ni « .. »), liens
    symboliques, doublons, chiffrement, méthode de compression, extensions admises, taux de compression ; puis manifeste et empreintes
    (``export5688.verifier_manifeste``). Les lectures sont bornées à la taille annoncée. Rien n'est extrait sur le disque."""

    def __init__(self, raw, genre):
        from .export5688 import verifier_manifeste
        lim = LIMITES[genre]
        if not isinstance(raw, (bytes, bytearray)) or not raw:
            raise Refus('archive_illisible')
        if len(raw) > lim['archive']:
            raise Refus('archive_trop_volumineuse')
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(bytes(raw)))
            infos = self.zip.infolist()
        except (zipfile.BadZipFile, ValueError, OSError, EOFError):
            raise Refus('archive_illisible') from None
        if len(infos) > lim['entrees']:
            raise Refus('archive_trop_de_fichiers')
        self.infos, total, vus = {}, 0, set()
        for i in infos:
            if i.filename.endswith('/'):
                _chemin_sur(i.filename.rstrip('/'))
                continue
            nom = _chemin_sur(i.filename)
            if nom.casefold() in vus:
                raise Refus('archive_piegee', nom)
            vus.add(nom.casefold())
            if (i.external_attr >> 16) & 0o170000 == 0o120000:
                raise Refus('archive_piegee', nom)
            if i.flag_bits & 0x1:
                raise Refus('archive_chiffree', nom)
            if i.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                raise Refus('archive_piegee', nom)
            if PurePosixPath(nom).suffix.lower() not in lim['extensions']:
                raise Refus('fichier_interdit', nom)
            if PurePosixPath(nom).suffix.lower() == '.zip' and not nom.startswith('competences/'):
                raise Refus('fichier_interdit', nom)
            if i.file_size > lim['fichier']:
                raise Refus('archive_trop_volumineuse', nom)
            if i.file_size > (1 << 20) and i.file_size > TAUX_MAX * max(i.compress_size, 1):
                raise Refus('archive_piegee', nom)
            total += i.file_size
            if total > lim['total']:
                raise Refus('archive_trop_volumineuse')
            self.infos[nom] = i
        if 'MANIFEST.json' not in self.infos:
            raise Refus('manifeste_absent')
        self.manifeste = _json(self.lire('MANIFEST.json'), 'MANIFEST.json')
        if not isinstance(self.manifeste, dict) or self.manifeste.get('format') not in (FORMAT_METHODES, FORMAT_PARCOURS):
            raise Refus('format_inconnu')
        attendu = FORMAT_METHODES if genre == 'methodes' else FORMAT_PARCOURS
        if self.manifeste['format'] != attendu:
            raise Refus('format_inconnu')
        if not isinstance(self.manifeste.get('schema'), int) or self.manifeste['schema'] < 1:
            raise Refus('manifeste_illisible')
        if self.manifeste['schema'] > SCHEMA_VERSION:
            raise Refus('schema_trop_recent')
        try:
            controle = verifier_manifeste(io.BytesIO(bytes(raw)), formats=(attendu,), hors_manifeste=('SIGNATURE.json',) if genre == 'parcours' else ())
        except Stop as ex:
            raise Refus('manifeste_illisible', str(ex).split(':')[0]) from None
        if not controle['ok']:
            premiere = (controle.get('anomalies') or [{}])[0]
            raise Refus('manifeste_incorrect', '%s — %s' % (premiere.get('fichier', ''), premiere.get('motif', '')))
        self.octets_manifeste = self.lire('MANIFEST.json')
        self.empreinte = _sha(self.octets_manifeste)

    def lire(self, nom):
        info = self.infos.get(nom)
        if info is None:
            raise Refus('element_illisible', nom)
        try:
            with self.zip.open(info) as flux:
                data = flux.read(info.file_size + 1)
        except (zipfile.BadZipFile, OSError, EOFError, ValueError, RuntimeError):
            raise Refus('archive_piegee', nom) from None
        if len(data) != info.file_size:
            raise Refus('archive_piegee', nom)
        return data

    def json(self, nom):
        return _json(self.lire(nom), nom)


def _textes(valeur, chemin=''):
    """(chemin, texte) de toutes les chaînes d'une valeur JSON (clés comprises)."""
    if isinstance(valeur, dict):
        for k, v in valeur.items():
            yield chemin + '/' + str(k), str(k)
            yield from _textes(v, chemin + '/' + str(k))
    elif isinstance(valeur, list):
        for n, v in enumerate(valeur):
            yield from _textes(v, '%s[%d]' % (chemin, n))
    elif isinstance(valeur, str):
        yield chemin, valeur


def controler_textes(valeur, sources=('/sources_officielles', '/sources')):
    """Aucun script ni instruction exécutable dans aucun texte ; aucune adresse web hors des rubriques de sources (jamais appelée)."""
    for chemin, texte in _textes(valeur):
        if SCRIPT.search(texte):
            raise Refus('script_interdit', chemin.lstrip('/'))
        if URL.search(texte) and not any(chemin.startswith(s) for s in sources):
            raise Refus('adresse_web_interdite', chemin.lstrip('/'))


def controler_declaration(brut):
    """Déclaration d'un modèle de mission venue d'ailleurs → copie normalisée au statut « expérimental » imposé, ou ``Refus`` lisible :
    textes contrôlés, ``valider_modele`` (clés fermées, actions du registre seulement), calculs du registre ``CALCULS`` seulement."""
    from . import modeles_mission56120 as MM, modeles_metier56120 as MT
    if not isinstance(brut, dict):
        raise Refus('modele_invalide', 'objet attendu')
    controler_textes(brut)
    d = copy.deepcopy(brut)
    d['statut'] = 'experimental'
    try:
        m = MM.valider_modele(d)
    except MM.ModeleInvalide as ex:
        raise Refus('modele_invalide', str(ex)) from None
    for x in m['etapes']:
        if x['action'] == 'calcul.tableau' and x['parametres'].get('calcul') not in MT.CALCULS:
            raise Refus('calcul_inconnu', '%s, étape %s' % (m['id'], x['id']))
    return m


# ======================================================================================== PV3 : aperçu de l'import
def _fournis():
    from . import modeles_mission56120 as MM
    return {i for i in MM.MODELES if i not in _DECLARES}


def _decisions_pour(section, statut, cle=''):
    if statut == 'nouveau':
        return ['importer', 'ignorer'], 'importer'
    if statut == 'different':
        if section == 'bareme':
            return ['garder_local', 'remplacer'], 'garder_local'
        if section == 'modeles_mission':
            return ['garder_local', 'nouvelle_version', 'copie'], 'garder_local'
        return ['garder_local', 'nouvelle_version'], 'garder_local'
    if statut == 'fourni':
        return ['ignorer', 'copie'], 'ignorer'
    return [], ''


def _contenu_element(arch, section, entree):
    """Contenu d'un élément de l'archive (selon sa rubrique) et texte à contrôler."""
    fichiers = [f for f in entree.get('fichiers') or [] if isinstance(f, str)]
    for f in fichiers:
        if not f.startswith(section + '/') or f not in arch.infos:
            raise Refus('element_illisible', f)
    if section in ('modeles_mission', 'positions'):
        return arch.json(fichiers[0])
    if section == 'trames':
        return arch.json(next(f for f in fichiers if f.endswith('.json')))
    if section in ('modeles_word', 'competences'):
        return arch.lire(fichiers[0])
    if section == 'bareme':
        raw = arch.lire(fichiers[0])
        return _json(raw, fichiers[0]) if entree.get('cle') == 'reglages' else raw
    return {k: v for k, v in entree.items() if k not in ('cle', 'libelle', 'empreinte', 'fichiers')}


def _analyser_element(arch, section, entree, locaux):
    """Statut d'un élément reçu par rapport à l'installation : nouveau, identique, différent (conflit), fourni (même identifiant qu'un modèle
    livré avec AxiorHub) ou refusé (motif). L'empreinte annoncée est RECALCULÉE depuis le contenu."""
    from . import competences5683 as C83, modele_docx56109 as M
    cle, libelle = str(entree.get('cle') or ''), str(entree.get('libelle') or entree.get('cle') or '')[:200]
    base = {'section': section, 'cle': cle, 'libelle': libelle, 'fichiers': [f for f in entree.get('fichiers') or [] if isinstance(f, str)][:4],
            'meta': {k: entree[k] for k in ('version', 'etat', 'statut', 'valide_par', 'valide_le', 'relu_par', 'relu_le', 'questionnaire', 'regles',
                                             'active', 'status', 'scope', 'purpose', 'rule_type', 'category', 'owner') if k in entree}}
    try:
        if not cle or len(cle) > 400:
            raise Refus('element_illisible', 'clé')
        contenu = _contenu_element(arch, section, entree)
        if section == 'modeles_mission':
            decl = controler_declaration(contenu)
            emp, libelle = _empreinte_modele(decl), decl['libelle']
            cle = decl['id']
        elif section == 'trames':
            if not isinstance(contenu, dict) or not isinstance(contenu.get('texte'), str) or not contenu['texte'].strip():
                raise Refus('element_illisible', cle)
            controler_textes({k: v for k, v in contenu.items() if k != 'texte'}, sources=('/sources',))
            if SCRIPT.search(contenu['texte']):
                raise Refus('script_interdit', 'texte')
            if contenu.get('questionnaire'):
                from . import questionnaires56108 as QS
                try:
                    QS.valider_schema(contenu['questionnaire'])
                except Exception as ex:   # noqa: BLE001 — erreur qualifiée du questionnaire
                    raise Refus('modele_invalide', 'questionnaire : %s' % (getattr(ex, 'precision', '') or ex)) from None
            from . import bibliotheque5639 as lib
            if contenu.get('fournie_par_axiorhub') and contenu.get('id') not in lib.BUILTIN:
                raise Refus('trame_inconnue', contenu.get('id', ''))
            emp = _sha(contenu['texte'])
            cle = _cle_trame({'id': str(contenu.get('id') or ''), 'titre': str(contenu.get('titre') or '')}, bool(contenu.get('fournie_par_axiorhub')))
        elif section == 'modeles_word':
            M.inspecter(contenu)          # macros, OLE, liens externes, DOCTYPE… : refus qualifié, rien n'est écrit
            emp = _sha(contenu)
            cle = _cle_word(entree)
        elif section == 'competences':
            paquet = C83.inspect(contenu)
            if paquet['scripts'] or paquet['blocked']:
                raise Refus('fichier_interdit', ', '.join((paquet['scripts'] + paquet['blocked'])[:3]))
            skill = next((f for f in paquet['files'] if f['path'].lower() == 'skill.md'), None)
            if skill is None:
                raise Refus('element_illisible', 'SKILL.md')
            texte = skill['data'].decode('utf-8', 'replace')
            if SCRIPT.search(texte):
                raise Refus('script_interdit', 'SKILL.md')
            emp = _sha(texte)
            cle = _slug(libelle)
        elif section == 'positions':
            if not isinstance(contenu, dict) or not isinstance(contenu.get('regles'), list):
                raise Refus('element_illisible', cle)
            controler_textes(contenu)
            emp = _sha(_canon({'titre': contenu.get('titre', ''), 'modele_ref': contenu.get('modele_ref', ''), 'regles': contenu['regles']}))
            cle = '|'.join(str(contenu.get(k) or '') for k in ('domaine', 'juridiction', 'cote'))
        elif section == 'consignes':
            controler_textes(contenu)
            emp = _sha(_canon([contenu.get('scope'), contenu.get('scope_value'), contenu.get('purpose'), contenu.get('rule_type'), contenu.get('instruction')]))
            if contenu.get('scope') not in ('cabinet', 'matter_type'):
                raise Refus('element_illisible', 'portée')
            cle = '%s|%s|%s|%s|%s' % (contenu.get('scope'), contenu.get('scope_value'), contenu.get('purpose'), contenu.get('rule_type'), emp[:16])
        elif section == 'corrections':
            controler_textes(contenu)
            emp = _sha(_canon([contenu.get('owner'), contenu.get('category'), contenu.get('before'), contenu.get('after'), contenu.get('instruction')]))
            cle = '%s|%s|%s' % (contenu.get('owner'), contenu.get('category'), emp[:16])
        elif section == 'bareme':
            if cle == 'reglages':
                if not isinstance(contenu, dict):
                    raise Refus('element_illisible', cle)
                controler_textes(contenu)
                emp = _sha(_canon(contenu))
            elif cle == 'bibliotheque':
                donnees = _json(contenu, 'bareme/bibliotheque.json')
                controler_textes(donnees)
                emp = _sha(contenu)
            else:
                raise Refus('element_illisible', cle)
        else:
            raise Refus('element_illisible', section)
    except Refus as ex:
        return {**base, 'statut': 'refuse', 'motif': message(ex.code, ex.precision), 'decisions': [], 'defaut': ''}
    except Stop as ex:
        return {**base, 'statut': 'refuse', 'motif': message(str(ex)), 'decisions': [], 'defaut': ''}
    base.update(cle=cle, libelle=libelle, empreinte=emp)
    local = locaux.get((section, cle))
    if section == 'modeles_mission' and cle in _fournis():
        statut = 'fourni'
    elif local is None:
        statut = 'nouveau'
    elif local['empreinte'] == emp:
        statut = 'identique'
    else:
        statut = 'different'
    if section == 'modeles_word' and statut == 'nouveau' and any(x['empreinte'] == emp for (s, _c), x in locaux.items() if s == section):
        statut = 'identique'
    decisions, defaut = _decisions_pour(section, statut, cle)
    out = {**base, 'statut': 'different' if statut == 'fourni' else statut, 'decisions': decisions, 'defaut': defaut,
           'motif': message('fourni_par_axiorhub') if statut == 'fourni' else ''}
    if local is not None:
        out['local'] = {'libelle': local['libelle'], **{k: local['meta'].get(k) for k in ('id', 'version', 'etat', 'statut', 'active') if k in local['meta']}}
    return out


def analyser_methodes(desk, arch):
    """Aperçu complet : éléments par rubrique avec leur statut et les décisions admises. Aucune écriture."""
    locaux = {}
    methodes, _err = lire_methodes(desk)
    for section, liste in methodes.items():
        for el in liste:
            locaux[(section, el['cle'])] = el
    elements = []
    sections_connues = {s for s, _l, _d in SECTIONS}
    for section in (arch.manifeste.get('sections') or {}):
        if section not in sections_connues:
            elements.append({'section': section, 'cle': section, 'libelle': section, 'statut': 'refuse', 'motif': message('champ_inattendu', section),
                             'decisions': [], 'defaut': '', 'fichiers': [], 'meta': {}})
    for section, _l, _d in SECTIONS:
        nom = '%s/index.json' % section
        if nom not in arch.infos:
            continue
        index = arch.json(nom)
        if not isinstance(index, list):
            raise Refus('json_illisible', nom)
        for n, entree in enumerate(index[:2000]):
            if not isinstance(entree, dict):
                elements.append({'section': section, 'cle': '?', 'libelle': '?', 'statut': 'refuse', 'motif': message('element_illisible'),
                                 'decisions': [], 'defaut': '', 'fichiers': [], 'meta': {}, 'idx': n})
                continue
            elements.append({**_analyser_element(arch, section, entree, locaux), 'idx': n})
    for n, x in enumerate(elements):
        x['eid'] = 'e%d' % n
    compte = {s: sum(1 for x in elements if x['statut'] == s) for s in STATUTS}
    return {'format': FORMAT_METHODES, 'cree': arch.manifeste.get('cree', ''), 'version': arch.manifeste.get('version', ''),
            'empreinte_manifeste': arch.empreinte, 'elements': elements, 'compte': compte}


def _peut_importer(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def importer_methodes(desk, owner, role, raw, nom=''):
    """« Importer des méthodes (aperçu) » : contrôle de l'archive, aperçu enregistré (archive gardée dans le dossier privé de l'état jusqu'à
    « Appliquer » ou « Abandonner ») ; rien n'est écrit dans les méthodes du cabinet."""
    _peut_importer(role)
    ensure_schema(desk)
    sha = _sha(raw or b'')
    try:
        arch = Archive(raw, 'methodes')
        analyse = analyser_methodes(desk, arch)
    except Refus as ex:
        desk.audit('methodes56120_import_refuse', {'par': str(owner)[:120], 'sha256': sha, 'motif': ex.code})
        raise
    ident = uuid.uuid4().hex
    chemin = _racine(desk) / (ident + '.zip')
    chemin.write_bytes(bytes(raw))
    maintenant = _maintenant()
    desk.db.execute('INSERT INTO methodes56120_imports(id,genre,par,role,le,nom,sha256,taille,etat,analyse_json,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, 'methodes', str(owner)[:160], role, maintenant, str(nom or '')[:200], sha, len(raw), 'apercu', _canon(analyse), maintenant))
    _journal(desk, ident, 'apercu', {'compte': analyse['compte'], 'sha256': sha}, owner)
    desk.db.commit()
    desk.audit('methodes56120_apercu', {'id': ident, 'par': str(owner)[:120], 'sha256': sha, **analyse['compte']})
    return {'ok': True, 'id': ident, 'revision': 1, 'compte': analyse['compte'],
            'message': 'Aperçu prêt : %d nouveau(x), %d identique(s), %d différent(s), %d refusé(s). Rien n’est encore importé.' % tuple(
                analyse['compte'][s] for s in ('nouveau', 'identique', 'different', 'refuse'))}


def _import(desk, ident, genre=None, etats=None):
    ensure_schema(desk)
    if not ID_IMPORT.fullmatch(str(ident or '')):
        raise Stop('import_absent')
    row = desk.db.execute('SELECT * FROM methodes56120_imports WHERE id=?', (ident,)).fetchone()
    if not row or (genre and row['genre'] != genre) or (etats and row['etat'] not in etats):
        raise Stop('import_absent')
    return dict(row)


def _archive_gardee(desk, row, genre):
    chemin = _racine(desk) / (row['id'] + '.zip')
    try:
        raw = chemin.read_bytes()
    except OSError:
        raise Stop('archive_modifiee') from None
    if _sha(raw) != row['sha256']:
        raise Stop('archive_modifiee')
    return Archive(raw, genre)


# ======================================================================================== PV3 : application des décisions
def _ecrire_modele(desk, owner, decl, origine, decision, paquet='', meta=None):
    """Modèle de mission du cabinet : nouvelle ligne (jamais de réécriture), statut « expérimental », déclaré au registre unique."""
    from . import modeles_mission56120 as MM
    meta = meta or {}
    m = controler_declaration(decl)
    ident = m['id']
    if decision == 'copie':
        racine, n = ident[:34], 1
        pris = set(MM.MODELES) | {r[0] for r in desk.db.execute('SELECT DISTINCT id FROM methodes56120_modeles')}
        while '%s_c%d' % (racine, n) in pris:
            n += 1
        ident = '%s_c%d' % (racine, n)
        m = controler_declaration({**decl, 'id': ident, 'libelle': (decl.get('libelle') or ident) + ' (copie)'})
    derniere = desk.db.execute('SELECT MAX(version) FROM methodes56120_modeles WHERE id=?', (ident,)).fetchone()[0] or 0
    version = max(int(m['version']), derniere + 1)
    if version != m['version']:
        m = controler_declaration({**m, 'version': version})
    desk.db.execute('INSERT INTO methodes56120_modeles(id,version,paquet,origine,declaration_json,empreinte,statut,etat,relu_par,relu_le,licence,auteur,'
                    "note,cree_le) VALUES(?,?,?,?,?,?,'experimental','actif',?,?,?,?,?,?)",
                    (ident, version, paquet, origine, _canon(m), _empreinte_modele(m), str(meta.get('relu_par') or '')[:160],
                     str(meta.get('relu_le') or '')[:40], str(meta.get('licence') or '')[:80], str(meta.get('auteur') or '')[:200],
                     str(meta.get('note') or '')[:500], _maintenant()))
    return ident, version


def _ecrire_trame(desk, owner, contenu, decision, local_id=''):
    from . import bibliotheque5639 as lib, modeles5684, questionnaires56108 as QS
    texte = contenu['texte']
    origine = ''
    if contenu.get('etat') == 'validated' and contenu.get('valide_par'):
        origine = ' — validée à l’origine par %s le %s' % (str(contenu['valide_par'])[:80], str(contenu.get('valide_le') or '')[:20])
    commentaire = 'Importée depuis les méthodes du cabinet%s : à relire avant validation' % origine
    champs = ','.join(sorted(set(modeles5684.TAG.findall(texte))))
    if contenu.get('fournie_par_axiorhub') or local_id:
        ident = local_id or contenu['id']
        modeles5684.publish(desk, {'modele': ident, 'texte': texte, 'commentaire': commentaire, 'nouveaux_champs': champs}, owner)
    else:
        donnees = {'titre': contenu.get('titre'), 'categorie': contenu.get('categorie'), 'droit': contenu.get('droit'), 'langue': contenu.get('langue'),
                   'type_acte': contenu.get('type_acte') or '', 'texte': texte}
        ident = lib.add(desk, donnees, owner)['id']
        modeles5684.current(desk, ident)
        desk.db.execute('UPDATE template_versions5684 SET comment=? WHERE template_id=? AND version=(SELECT MAX(version) FROM template_versions5684 '
                        'WHERE template_id=?)', (commentaire[:300], ident, ident))
    if contenu.get('questionnaire'):
        schema = QS.valider_schema(contenu['questionnaire'])
        desk.db.execute('UPDATE template_versions5684 SET questionnaire=?, questionnaire_sha=? WHERE template_id=? AND version=(SELECT MAX(version) '
                        'FROM template_versions5684 WHERE template_id=?)', (_canon(schema), QS.empreinte(schema), ident, ident))
    desk.db.commit()
    return ident


def _ecrire_word(desk, owner, role, raw, entree):
    from . import modele_docx56109 as M
    out = M.importer(desk, owner, role, raw, entree.get('nom') or entree.get('libelle'), str(entree.get('type_acte') or ''), entree.get('droit') or '',
                     entree.get('juridiction') or '', entree.get('variante') or '', 'pv3-' + _sha(raw)[:40])
    return out['id']


def _ecrire_positions(desk, owner, role, contenu):
    from . import playbook5689 as P
    cle = 'pv3-' + _sha(_canon(contenu))[:40]
    out = P.creer(desk, {'domaine': contenu.get('domaine'), 'juridiction': contenu.get('juridiction'), 'cote': contenu.get('cote'),
                         'titre': contenu.get('titre') or '', 'modele_ref': contenu.get('modele_ref') or '', 'regles': contenu.get('regles') or [],
                         'cle': cle}, owner, role, origine='import')
    return out['id']


def _ecrire_consigne(desk, contenu, import_id):
    from . import learning410
    out = learning410.save_rule(desk, contenu.get('scope'), contenu.get('scope_value'), contenu.get('purpose'), contenu.get('rule_type'),
                                contenu.get('instruction'), origin='methodes56120', origin_ref=import_id)
    if contenu.get('status') == 'paused':
        learning410.set_rule_status(desk, out['id'], 'paused')
    return out['id']


def _ecrire_correction(desk, contenu):
    from . import apprentissage5651 as AP
    out = AP.learn(desk, str(contenu.get('owner') or 'cabinet')[:160], {'portee': 'style', 'categorie': contenu.get('category'),
                                                                       'avant': contenu.get('before') or '', 'apres': contenu.get('after') or '',
                                                                       'consigne': contenu.get('instruction') or ''})
    return out['id']


def _ecrire_competence(desk, owner, raw, cle):
    from . import competences5632 as C
    try:
        return C.import_skill(desk, owner, raw, _slug(cle) + '.zip', scope='cabinet')['id']
    except Stop as ex:
        if str(ex).split(':')[0] == 'competence_deja_importee':
            return 'deja'
        raise


def _ecrire_bareme(desk, owner, cle, contenu, import_id):
    from . import honoraires5653 as H
    if cle == 'reglages':
        avant = desk.settings(H.SETTING, None)
        donnees = {'taux_horaire': contenu.get('taux_horaire')}
        donnees.update({k: v for k, v in (contenu.get('economie') or {}).items() if k in ('charges_structure', 'revenu_net', 'cotisations',
                                                                                         'heures_facturables', 'majoration_pct')})
        par_type = contenu.get('taux_par_type') or {}
        for t in H.DILIGENCE_TYPES:
            donnees['taux_type_' + t] = par_type.get(t) or '0'
        for k in ('provision_pct', 'arrondi_provision'):
            if contenu.get(k) is not None:
                donnees[k] = contenu[k]
        ia = contenu.get('ia') or {}
        if 'actif' in ia:
            donnees['ia_actif'] = 'true' if ia['actif'] in (True, 'true', 'on', '1') else 'false'
        if ia.get('part_gain_client_pct') is not None:
            donnees['part_gain_client_pct'] = ia['part_gain_client_pct']
        if avant is not None:
            desk.setting(H.SETTING, {})                     # remplacement complet : les taux propres à l'ancienne valeur ne restent pas
        try:
            H.save_settings(desk, donnees)
        except Stop:
            desk.setting(H.SETTING, avant) if avant is not None else None
            raise
        _journal(desk, import_id, 'bareme_remplace', {'ancienne_valeur': avant}, owner)
        return 'reglages'
    cible = Path(desk.c['state_dir']) / 'honoraires5653' / 'bibliotheque.json'
    if cible.is_file():
        copie = cible.with_name('bibliotheque.avant-%s.json' % datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S'))
        copie.write_bytes(cible.read_bytes())
        _journal(desk, import_id, 'bibliotheque_copiee', {'copie': copie.name}, owner)
    H.import_library(desk, contenu)
    return 'bibliotheque'


def _appliquer_element(desk, owner, role, arch, x, decision, import_id):
    section = x['section']
    index = arch.json('%s/index.json' % section)
    n = x.get('idx')
    if not isinstance(index, list) or not isinstance(n, int) or not 0 <= n < len(index) or not isinstance(index[n], dict):
        raise Refus('element_illisible', x['cle'])
    entree = index[n]
    contenu = _contenu_element(arch, section, entree)
    if section == 'modeles_mission':
        ident, version = _ecrire_modele(desk, owner, contenu, 'methodes', decision, meta=entree)
        _declarer(desk, ident)
        return '%s (version %d, expérimental)' % (ident, version)
    if section == 'trames':
        return _ecrire_trame(desk, owner, contenu, decision, (x.get('local') or {}).get('id') if decision == 'nouvelle_version' else '')
    if section == 'modeles_word':
        return _ecrire_word(desk, owner, role, contenu, entree)
    if section == 'positions':
        return _ecrire_positions(desk, owner, role, contenu)
    if section == 'consignes':
        return _ecrire_consigne(desk, contenu, import_id)
    if section == 'corrections':
        return _ecrire_correction(desk, contenu)
    if section == 'competences':
        return _ecrire_competence(desk, owner, contenu, x['cle'])
    if section == 'bareme':
        return _ecrire_bareme(desk, owner, x['cle'], contenu, import_id)
    raise Refus('element_illisible', section)


RESULTATS = {'nouveau': 'Importé', 'nouvelle_version': 'Importé en nouvelle version à relire', 'copie': 'Importé comme copie', 'remplacer': 'Remplacé',
             'ignore': 'Non importé', 'identique': 'Déjà présent, identique', 'refuse': 'Refusé', 'erreur': 'Non importé (erreur)'}


def appliquer(desk, owner, role, ident, revision, decisions):
    """Applique les décisions de l'aperçu (élément par élément ; un échec n'arrête pas les autres). Défaut : nouveau → importer ; conflit →
    garder la version locale. Rien n'est écrasé ; chaque effet est journalisé."""
    _peut_importer(role)
    row = _import(desk, ident, 'methodes', ('apercu',))
    if revision is not None and str(revision) != str(row['revision']):
        raise Stop('version_perimee')
    decisions = decisions if isinstance(decisions, dict) else {}
    analyse = json.loads(row['analyse_json'])
    arch = _archive_gardee(desk, row, 'methodes')
    for eid, d in decisions.items():
        x = next((y for y in analyse['elements'] if y.get('eid') == eid), None)
        if x is None or d not in x.get('decisions', []):
            raise Stop('decision_invalide')
    resultats, compte = [], {}
    for x in analyse['elements']:
        d = decisions.get(x['eid'], x.get('defaut') or '')
        if x['statut'] in ('identique', 'refuse') or d in ('', 'ignorer', 'garder_local'):
            etat = {'identique': 'identique', 'refuse': 'refuse'}.get(x['statut'], 'ignore')
            resultats.append({'eid': x['eid'], 'etat': etat, 'message': RESULTATS[etat]})
        else:
            try:
                ref = _appliquer_element(desk, owner, role, arch, x, d, ident)
                etat = 'nouveau' if d == 'importer' else d
                resultats.append({'eid': x['eid'], 'etat': etat, 'message': RESULTATS[etat], 'reference': str(ref)[:120]})
            except Refus as ex:
                desk.db.rollback()
                resultats.append({'eid': x['eid'], 'etat': 'erreur', 'message': message(ex.code, ex.precision)})
            except Stop as ex:
                desk.db.rollback()
                resultats.append({'eid': x['eid'], 'etat': 'erreur', 'message': message(str(ex))})
            except (sqlite3.Error, ValueError, OSError, KeyError, TypeError) as ex:
                desk.db.rollback()
                resultats.append({'eid': x['eid'], 'etat': 'erreur', 'message': RESULTATS['erreur'] + ' : ' + type(ex).__name__})
        compte[resultats[-1]['etat']] = compte.get(resultats[-1]['etat'], 0) + 1
    maintenant = _maintenant()
    desk.db.execute("UPDATE methodes56120_imports SET etat='applique', revision=revision+1, decisions_json=?, resultat_json=?, decide_par=?, decide_le=?, "
                    'maj_le=? WHERE id=?', (_canon(decisions), _canon({'resultats': resultats, 'compte': compte}), str(owner)[:160], maintenant,
                                            maintenant, ident))
    _journal(desk, ident, 'applique', {'compte': compte, 'resultats': [{k: r[k] for k in ('eid', 'etat')} for r in resultats]}, owner)
    desk.db.commit()
    (_racine(desk) / (ident + '.zip')).unlink(missing_ok=True)
    desk.audit('methodes56120_applique', {'id': ident, 'par': str(owner)[:120], **compte})
    importes = sum(v for k, v in compte.items() if k in ('nouveau', 'nouvelle_version', 'copie', 'remplacer'))
    return {'ok': True, 'id': ident, 'compte': compte, 'resultats': resultats,
            'message': '%d élément(s) importé(s) ; les trames, modèles Word, positions et compétences importés sont à relire avant usage.' % importes}


def abandonner(desk, owner, role, ident):
    row = _import(desk, ident, None, ('apercu', 'quarantaine'))
    if row['genre'] == 'methodes':
        _peut_importer(role)
    elif role not in ROLES:
        raise Stop('role_insuffisant')
    etat = 'abandonne' if row['genre'] == 'methodes' else 'refuse_relecture'
    desk.db.execute('UPDATE methodes56120_imports SET etat=?, revision=revision+1, decide_par=?, decide_le=?, maj_le=? WHERE id=?',
                    (etat, str(owner)[:160], _maintenant(), _maintenant(), ident))
    _journal(desk, ident, etat, {}, owner)
    desk.db.commit()
    (_racine(desk) / (ident + '.zip')).unlink(missing_ok=True)
    return {'ok': True, 'message': 'Import abandonné : rien n’a été importé.' if etat == 'abandonne' else 'Paquet refusé : il ne sera pas activé.'}


# ======================================================================================== PV6 : modèles du cabinet au registre unique
def _declarer(desk, ident):
    from . import modeles_mission56120 as MM
    r = desk.db.execute("SELECT * FROM methodes56120_modeles WHERE id=? AND etat='actif' ORDER BY version DESC LIMIT 1", (ident,)).fetchone()
    if not r:
        return
    try:
        if ident in MM.MODELES and ident not in _DECLARES:
            return                       # jamais d'ombre sur un modèle fourni avec AxiorHub
        if ident in MM.MODELES and MM.MODELES[ident]['version'] > r['version']:
            MM.MODELES.pop(ident)        # autre installation dans le même processus (essais) : la ligne de cette base fait foi
        MM.declarer({**json.loads(r['declaration_json']), 'statut': 'experimental'})
        _DECLARES[ident] = (str(desk.c.get('state_dir')), r['version'], r['empreinte'])
    except (MM.ModeleInvalide, ValueError):
        pass


def charger_modeles(desk):
    """Déclare au registre unique les modèles de mission du cabinet relus et actifs de cette installation, et retire ceux qui ne le sont plus.
    Appelé par le moteur avant toute lecture du catalogue ; sans table : aucun effet."""
    from . import modeles_mission56120 as MM
    if not _table(desk, 'methodes56120_modeles'):
        return
    etat = str(desk.c.get('state_dir'))
    actifs = {}
    for r in desk.db.execute("SELECT id, MAX(version) AS v, empreinte FROM methodes56120_modeles WHERE etat='actif' GROUP BY id"):
        actifs[r['id']] = (r['v'], r['empreinte'])
    for ident, (dossier, version, _emp) in list(_DECLARES.items()):
        if dossier == etat and (ident not in actifs or actifs[ident][0] != version):
            MM.MODELES.pop(ident, None)
            _DECLARES.pop(ident, None)
        elif dossier != etat:
            MM.MODELES.pop(ident, None)   # modèle d'une autre installation (essais dans un même processus) : jamais montré ici
            _DECLARES.pop(ident, None)
    for ident in actifs:
        if ident not in _DECLARES:
            _declarer(desk, ident)


# ======================================================================================== 5.6.122 : « + Nouvelle carte »
CATEGORIES_CARTE = ('contentieux', 'contrats', 'societes', 'conformite', 'cabinet')   # catégories de Produire › Rédiger (``produire56120.FAMILLES``)
TYPES_QUESTION = {'(date)': 'date', '(montant)': 'montant'}
MAX_QUESTIONS_CARTE = 12


def _questions_carte(brut):
    """Questions de la carte : une par ligne (liste ou texte) ; « (date) » ou « (montant) » en fin de ligne donne le type. Aucune question : une
    question ouverte sur le dossier (la rédaction attend toujours au moins une réponse de l'avocat)."""
    lignes = brut.splitlines() if isinstance(brut, str) else list(brut or [])
    lignes = [re.sub(r'\s+', ' ', str(x)).strip() for x in lignes if isinstance(x, str) and str(x).strip()]
    if len(lignes) > MAX_QUESTIONS_CARTE or any(len(x) > 200 for x in lignes):
        raise Refus('carte_questions_invalides')
    champs = []
    for n, ligne in enumerate(lignes, 1):
        genre = 'texte'
        for marque, t in TYPES_QUESTION.items():
            if ligne.lower().endswith(marque):
                genre, ligne = t, ligne[:-len(marque)].strip()
        if not ligne:
            raise Refus('carte_questions_invalides')
        champ = {'id': 'q%d' % n, 'libelle': ligne, 'type': genre, 'groupe': 'operation'}
        if genre == 'texte':
            champ.update(multiligne=True, longueur_max=2000)
        champs.append(champ)
    if not champs:
        champs = [{'id': 'precisions', 'libelle': 'Ce qu’il faut savoir sur ce dossier pour cette rédaction', 'type': 'texte', 'groupe': 'operation',
                   'multiligne': True, 'longueur_max': 2000, 'aide': 'Faits, demandes du client, points d’attention (« rien de particulier » convient).'}]
    return champs


def declaration_carte(ident, titre, description, instructions, categorie, questions):
    """Modèle de mission d'une carte du cabinet (format ``axiorhub-modele-mission-1``) : note de travail (code), puis rédaction par l'IA."""
    from . import modeles_mission56120 as MM
    champs = _questions_carte(questions)
    requis = [c['id'] for c in champs]
    return {'format': MM.FORMAT, 'id': ident, 'version': 1, 'libelle': titre, 'statut': 'experimental', 'famille': categorie,
            'objectif': description or titre, 'role_avocat': 'Répond aux questions, relit et valide le travail préparé ; envoie lui-même.',
            'interdits': ['envoyer_courriel', 'signer_document', 'deposer_juridiction', 'supprimer'],
            'questionnaire': {'format': 'axiorhub-questionnaire-1', 'systeme_juridique': 'FR', 'langue': 'fr', 'champs': champs, 'origine': 'cabinet'},
            'etapes': [{'id': 'note', 'libelle': 'Note de travail (instructions et réponses)', 'action': 'consigne.note', 'competence': 'redaction_cabinet',
                        'requiert': requis, 'livrables': ['note_travail'], 'parametres': {'instructions': instructions}},
                       {'id': 'redaction', 'libelle': 'Rédaction par l’IA (résultat à valider)', 'action': 'consigne.redaction', 'competence': 'redaction_cabinet',
                        'requiert': requis, 'apres': ['note'], 'ia': True, 'facultative': True, 'parametres': {'instructions': instructions}}],
            'livrables': [{'id': 'note_travail', 'role': 'document', 'libelle': 'Note de travail (instructions et réponses)', 'indispensable': True}],
            'controles_fin': ['livrables_indispensables', 'aucun_envoi'],
            'prochaine_action': {'libelle': 'Relire la note de travail et le projet rédigé, puis valider.'},
            'resultat': (description or 'Projet rédigé selon les instructions du cabinet, à valider.')[:400]}


def creer_carte(desk, owner, role, data):
    """« + Nouvelle carte » : modèle de mission du cabinet rangé dans une catégorie de Produire › Rédiger. Mêmes règles que la relecture d'un
    paquet de parcours (avocat du cabinet, droit « Valider un modèle ») ; textes contrôlés (aucun script, aucune adresse web) ; nouvelle ligne
    de ``methodes56120_modeles`` au statut « expérimental » imposé, déclarée au registre unique, puis proposée dans sa catégorie."""
    from . import modeles_mission56120 as MM
    try:
        _peut_relire(desk, owner, role)
    except Stop:
        raise Refus('carte_creation_reservee') from None
    ensure_schema(desk)
    titre = re.sub(r'\s+', ' ', str(data.get('titre') or '')).strip()
    description = re.sub(r'\s+', ' ', str(data.get('description') or '')).strip()
    instructions = str(data.get('instructions') or '').replace('\r\n', '\n').strip()
    categorie = str(data.get('categorie') or '')
    if not 3 <= len(titre) <= 120:
        raise Refus('carte_titre_requis')
    if len(description) > 300:
        raise Refus('carte_description_trop_longue')
    if not 10 <= len(instructions) <= 4000:
        raise Refus('carte_instructions_requises')
    if categorie not in CATEGORIES_CARTE:
        raise Refus('carte_categorie_inconnue')
    racine = MM.PREFIXE_CARTE + (_slug(titre).replace('-', '_')[:24].strip('_') or 'carte')
    pris = set(MM.MODELES) | {r[0] for r in desk.db.execute('SELECT DISTINCT id FROM methodes56120_modeles')}
    ident = racine
    while ident in pris:
        ident = '%s_%s' % (racine, secrets_hex(3))
    decl = declaration_carte(ident, titre, description, instructions, categorie, data.get('questions'))
    maintenant = _maintenant()
    ident, version = _ecrire_modele(desk, owner, decl, 'carte', 'nouveau', meta={'relu_par': owner, 'relu_le': maintenant, 'auteur': owner,
                                                                              'note': 'Carte créée dans Produire › Rédiger'})
    _journal(desk, '', 'carte_creee', {'id': ident, 'version': version, 'categorie': categorie}, owner)
    desk.db.commit()
    desk.audit('methodes56120_carte', {'id': ident, 'categorie': categorie, 'par': str(owner)[:80]})
    charger_modeles(desk)
    return {'id': ident, 'version': version, 'categorie': categorie, 'libelle': titre,
            'message': 'Carte « %s » créée dans sa catégorie (expérimentale) : « Commencer » la lance dans le dossier choisi.' % titre}


def secrets_hex(n):
    import secrets
    return secrets.token_hex(n)


# ======================================================================================== PV6 : export d'un parcours
CLES_PARCOURS = frozenset(('format', 'schema', 'id', 'version', 'titre', 'resume', 'droit', 'langue', 'licence', 'auteur', 'relecteurs', 'date_relecture',
                           'sources', 'conditions_utilisation', 'limites_connues', 'controles_automatiques', 'exemples_fictifs', 'resultats_tests',
                           'contributeurs', 'modeles', 'cree'))
CLES_AUTEUR = frozenset(('nom', 'organisation', 'empreinte_cle'))
CLES_RELECTEUR = frozenset(('nom', 'qualite', 'date'))
CLES_SOURCE = frozenset(('titre', 'reference', 'consultee_le'))
CLES_TEST = frozenset(('modele_ia', 'resultat', 'date'))
CLES_SIGNATURE = frozenset(('format', 'algorithme', 'cle_publique', 'empreinte_cle', 'signature'))


def _texte(v, n, requis=False, champ=''):
    if v is None or v == '':
        if requis:
            raise Refus('champ_requis', champ)
        return ''
    if not isinstance(v, str) or len(v) > n or '\x00' in v:
        raise Refus('champ_requis', champ)
    return v.strip()


def _liste(v, n_max, champ, fonction):
    if v is None:
        return []
    if not isinstance(v, list) or len(v) > n_max:
        raise Refus('champ_requis', champ)
    return [fonction(x, '%s[%d]' % (champ, i)) for i, x in enumerate(v)]


def _objet(v, cles, champ):
    if not isinstance(v, dict):
        raise Refus('champ_requis', champ)
    inattendus = set(v) - cles
    if inattendus:
        raise Refus('champ_inattendu', '%s.%s' % (champ, sorted(inattendus)[0]))
    return v


def _date(v, champ, requis=False):
    v = _texte(v, 10, requis, champ)
    if v and not DATE.fullmatch(v):
        raise Refus('date_invalide', champ)
    if v:
        try:
            date.fromisoformat(v)
        except ValueError:
            raise Refus('date_invalide', champ) from None
    return v


def valider_parcours(brut):
    """PARCOURS.json → copie normalisée ou ``Refus`` (schéma fermé : un champ inattendu est refusé ; textes bornés ; aucune adresse web hors
    des sources ; aucun script)."""
    if not isinstance(brut, dict):
        raise Refus('champ_requis', 'PARCOURS.json')
    inattendus = set(brut) - CLES_PARCOURS
    if inattendus:
        raise Refus('champ_inattendu', sorted(inattendus)[0])
    if brut.get('format') != FORMAT_PARCOURS:
        raise Refus('format_inconnu')
    if not isinstance(brut.get('schema'), int) or brut['schema'] < 1:
        raise Refus('champ_requis', 'schema')
    if brut['schema'] > SCHEMA_VERSION:
        raise Refus('schema_trop_recent')
    controler_textes(brut, sources=('/sources',))
    ident = brut.get('id')
    if not isinstance(ident, str) or not IDENT.fullmatch(ident):
        raise Refus('champ_requis', 'id')
    if type(brut.get('version')) is not int or brut['version'] < 1:
        raise Refus('champ_requis', 'version')
    if brut.get('licence') not in LICENCES:
        raise Refus('licence_inconnue')
    auteur = _objet(brut.get('auteur'), CLES_AUTEUR, 'auteur')
    out = {'format': FORMAT_PARCOURS, 'schema': brut['schema'], 'id': ident, 'version': brut['version'], 'titre': _texte(brut.get('titre'), 200, True, 'titre'),
           'resume': _texte(brut.get('resume'), 2000, False, 'resume'), 'droit': brut.get('droit') or 'FR', 'langue': brut.get('langue') or 'fr',
           'licence': brut['licence'],
           'auteur': {'nom': _texte(auteur.get('nom'), 200, True, 'auteur.nom'), 'organisation': _texte(auteur.get('organisation'), 200, False, 'auteur.organisation'),
                      'empreinte_cle': _texte(auteur.get('empreinte_cle'), 80, False, 'auteur.empreinte_cle')},
           'relecteurs': _liste(brut.get('relecteurs'), 10, 'relecteurs', lambda x, c: {
               k: (_date(v, c + '.date') if k == 'date' else _texte(v, 200, k == 'nom', c + '.' + k)) for k, v in _objet(x, CLES_RELECTEUR, c).items()}),
           'date_relecture': _date(brut.get('date_relecture'), 'date_relecture', True),
           'sources': _liste(brut.get('sources'), 40, 'sources', lambda x, c: {
               k: (_date(v, c + '.' + k) if k == 'consultee_le' else _texte(v, 600, k == 'titre', c + '.' + k)) for k, v in _objet(x, CLES_SOURCE, c).items()}),
           'conditions_utilisation': _texte(brut.get('conditions_utilisation'), 4000, True, 'conditions_utilisation'),
           'limites_connues': _liste(brut.get('limites_connues'), 40, 'limites_connues', lambda x, c: _texte(x, 600, True, c)),
           'controles_automatiques': _liste(brut.get('controles_automatiques'), 20, 'controles_automatiques', lambda x, c: _texte(x, 60, True, c)),
           'exemples_fictifs': _liste(brut.get('exemples_fictifs'), 20, 'exemples_fictifs', lambda x, c: _texte(x, 2000, True, c)),
           'resultats_tests': _liste(brut.get('resultats_tests'), 20, 'resultats_tests', lambda x, c: {
               k: (_date(v, c + '.date') if k == 'date' else _texte(v, 600, False, c + '.' + k)) for k, v in _objet(x, CLES_TEST, c).items()}),
           'contributeurs': _liste(brut.get('contributeurs'), 20, 'contributeurs', lambda x, c: _texte(x, 200, True, c)),
           'modeles': _liste(brut.get('modeles'), MAX_MODELES_PAQUET, 'modeles', lambda x, c: _texte(x, 120, True, c)),
           'cree': _texte(brut.get('cree'), 40, False, 'cree')}
    from . import modeles_mission56120 as MM
    if out['droit'] not in MM.DROITS or out['langue'] not in ('fr', 'en', 'de', 'es'):
        raise Refus('champ_requis', 'droit')
    if not out['modeles']:
        raise Refus('champ_requis', 'modeles')
    for c in out['controles_automatiques']:
        if c not in MM.CONTROLES:
            raise Refus('champ_requis', 'controles_automatiques')
    for f in out['modeles']:
        _chemin_sur(f)
        if not (f.startswith('modeles/') and f.endswith('.json')):
            raise Refus('chemin_hors_dossier', f)
    return out


def _cle_auteur(desk, creer=True):
    from .common import read_secret
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives import serialization
    except ImportError:
        raise Stop('chiffrement_indisponible') from None
    chemin = Path(desk.c['state_dir']) / 'vault' / 'methodes56120' / 'auteur.secret'
    if not chemin.is_file():
        if not creer:
            raise Stop('chiffrement_indisponible')
        from .vault567 import write
        cle = Ed25519PrivateKey.generate()
        brut = cle.private_bytes(serialization.Encoding.Raw, serialization.PrivateFormat.Raw, serialization.NoEncryption())
        write(chemin, 'v1:' + base64.b64encode(brut).decode())
    valeur = read_secret(str(chemin))
    if not valeur.startswith('v1:'):
        raise Stop('signature_illisible')
    return Ed25519PrivateKey.from_private_bytes(base64.b64decode(valeur[3:]))


def _empreinte_cle(publique):
    h = hashlib.sha256(b'axiorhub-parcours-56120 auteur' + publique).hexdigest()[:32]
    return ' '.join(h[i:i + 4] for i in range(0, 32, 4))


def _publique(cle):
    from cryptography.hazmat.primitives import serialization
    return cle.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def verifier_signature(signature, octets_manifeste):
    """SIGNATURE.json → {'signe': True, 'empreinte_cle'} si la signature Ed25519 du manifeste est valide ; ``Refus`` sinon."""
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
    except ImportError:
        raise Refus('chiffrement_indisponible') from None
    if not isinstance(signature, dict) or set(signature) - CLES_SIGNATURE or signature.get('format') != FORMAT_SIGNATURE \
            or signature.get('algorithme') != 'ed25519':
        raise Refus('signature_illisible')
    try:
        publique = base64.b64decode(str(signature.get('cle_publique') or ''), validate=True)
        sig = base64.b64decode(str(signature.get('signature') or ''), validate=True)
        Ed25519PublicKey.from_public_bytes(publique).verify(sig, octets_manifeste)
    except InvalidSignature:
        raise Refus('signature_invalide') from None
    except (ValueError, TypeError):
        raise Refus('signature_illisible') from None
    return {'signe': True, 'empreinte_cle': _empreinte_cle(publique)}


def _lisezmoi_parcours(meta, modeles):
    lignes = ['Paquet de parcours — AxiorHub Pilote', '=' * 36, '', '%s (version %d)' % (meta['titre'], meta['version']), '',
              'Format %s, schéma %d. Licence : %s. Auteur : %s.' % (FORMAT_PARCOURS, SCHEMA_VERSION, LICENCES.get(meta['licence'], meta['licence']),
                                                                      meta['auteur']['nom']),
              'Relecture : %s.' % (', '.join('%s (%s)' % (r.get('nom', ''), r.get('date', '')) for r in meta['relecteurs']) or 'aucune déclarée'),
              'Date de relecture des sources : %s.' % meta['date_relecture'], '', 'Modèles de mission :']
    lignes += ['- %s : %s' % (m['id'], m['libelle']) for m in modeles]
    lignes += ['', 'Conditions d’utilisation :', meta['conditions_utilisation'], '', 'Limites connues :'] + ['- ' + x for x in meta['limites_connues'] or ['aucune déclarée']]
    lignes += ['', 'Sources :'] + ['- %s%s' % (s.get('titre', ''), (' — ' + s['reference']) if s.get('reference') else '') for s in meta['sources'] or []]
    lignes += ['', 'À l’import, AxiorHub contrôle le paquet (schéma, actions connues, aucun script, aucune adresse appelée) et le met en QUARANTAINE ;',
               'il n’est activé qu’après la relecture d’un avocat du cabinet, avec le statut « expérimental ». MANIFEST.json donne l’empreinte de chaque',
               'fichier ; SIGNATURE.json, s’il est présent, la signature Ed25519 de l’auteur sur le manifeste.', '']
    return '\n'.join(lignes).encode('utf-8')


def exporter_parcours(desk, owner, role, data):
    """« Exporter un parcours » : paquet local (aucun téléversement), statut « expérimental » imposé, signature facultative. Rend (octets, nom)."""
    from . import modeles_mission56120 as MM
    from . import __version__
    if role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    charger_modeles(desk)
    m = MM.modele(str(data.get('modele') or ''))
    decl = controler_declaration(copy.deepcopy(m))
    garde = Garde(desk)
    if garde.mentionne(_canon(decl)):
        raise Refus('mention_dossier')
    auteur = _texte(data.get('auteur'), 200, False, 'auteur')
    if not auteur:
        raise Stop('auteur_requis')
    date_relecture = _date(data.get('date_relecture') or date.today().isoformat(), 'date_relecture', True)
    relecteur = _texte(data.get('relecteur'), 200, False, 'relecteur')
    licence = str(data.get('licence') or 'cabinet')
    if licence not in LICENCES:
        raise Stop('licence_inconnue')
    try:
        version = int(data.get('version') or 1)
    except (TypeError, ValueError):
        version = 0
    if not 1 <= version <= 10_000:
        raise Refus('champ_requis', 'version')
    lignes = lambda v, n: [x.strip()[:600] for x in str(v or '').splitlines() if x.strip()][:n]   # noqa: E731
    sources = [{'titre': x} for x in lignes(data.get('sources'), 40)] or [{'titre': x} for x in decl.get('sources_officielles') or []]
    meta = {'format': FORMAT_PARCOURS, 'schema': SCHEMA_VERSION, 'id': decl['id'], 'version': version,
            'titre': _texte(data.get('titre'), 200, False, 'titre') or decl['libelle'], 'resume': decl['objectif'], 'droit': decl.get('droit', 'FR'),
            'langue': 'fr', 'licence': licence, 'auteur': {'nom': auteur}, 'relecteurs': [{'nom': relecteur, 'date': date_relecture}] if relecteur else [],
            'date_relecture': date_relecture, 'sources': sources,
            'conditions_utilisation': _texte(data.get('conditions'), 4000, False, 'conditions') or
            'Modèle expérimental : à relire par un avocat du cabinet sur les sources officielles avant tout usage. Rien n’est envoyé, déposé ni signé.',
            'limites_connues': lignes(data.get('limites'), 40), 'controles_automatiques': list(decl.get('controles_fin') or []),
            'exemples_fictifs': lignes(data.get('exemples'), 20), 'resultats_tests': [], 'contributeurs': [auteur],
            'modeles': ['modeles/%s.json' % decl['id']], 'cree': _maintenant()}
    signer = data.get('signer') in (True, 'on', '1', 'true')
    cle = _cle_auteur(desk) if signer else None
    if cle is not None:
        meta['auteur']['empreinte_cle'] = _empreinte_cle(_publique(cle))
    net = Nettoyeur()
    meta = net.valeur(meta)
    valider_parcours(meta)
    contenus = {'LISEZMOI.txt': ('', _lisezmoi_parcours(meta, [decl])), 'PARCOURS.json': ('', _jbytes(meta)),
                'modeles/%s.json' % decl['id']: ('modeles', _jbytes(net.valeur(decl)))}
    manifeste = {'format': FORMAT_PARCOURS, 'schema': SCHEMA_VERSION, 'cree': meta['cree'], 'version': __version__,
                 'description': 'Paquet de parcours : modèle de mission, questionnaire, conditions, sources, auteur, licence.', 'parcours': decl['id']}

    def signature(octets):
        publique = _publique(cle)
        return {'format': FORMAT_SIGNATURE, 'algorithme': 'ed25519', 'cle_publique': base64.b64encode(publique).decode(),
                'empreinte_cle': _empreinte_cle(publique), 'signature': base64.b64encode(cle.sign(octets)).decode()}
    raw, octets_manifeste = _ecrire_zip(desk, contenus, manifeste, signature if cle is not None else None)
    nom = 'parcours-%s-v%d.zip' % (decl['id'], version)
    desk.audit('methodes56120_parcours_export', {'par': str(owner)[:120], 'modele': decl['id'], 'version': version, 'signe': cle is not None,
                                                 'sha256': _sha(raw)})
    return raw, nom, {'empreinte_manifeste': _sha(octets_manifeste), 'signe': cle is not None}


# ======================================================================================== PV6 : import en quarantaine, relecture
def lire_parcours(raw):
    """Contrôle complet d'un paquet reçu (archive, manifeste, PARCOURS.json, chaque modèle, signature) → contenu normalisé, ou ``Refus``.
    Aucune écriture, aucun code exécuté, aucune adresse appelée."""
    arch = Archive(raw, 'parcours')
    if 'PARCOURS.json' not in arch.infos:
        raise Refus('champ_requis', 'PARCOURS.json')
    meta = valider_parcours(arch.json('PARCOURS.json'))
    attendus = set(meta['modeles']) | {'PARCOURS.json', 'MANIFEST.json', 'LISEZMOI.txt', 'SIGNATURE.json'}
    for nom in arch.infos:
        if nom not in attendus:
            raise Refus('champ_inattendu', nom)
    modeles = []
    for f in meta['modeles']:
        if f not in arch.infos:
            raise Refus('champ_requis', f)
        brut = arch.json(f)
        declare = isinstance(brut, dict) and brut.get('statut') == 'qualifie'
        m = controler_declaration(brut)
        modeles.append({'declaration': m, 'fichier': f, 'statut_declare_qualifie': declare})
    if len({m['declaration']['id'] for m in modeles}) != len(modeles):
        raise Refus('modele_invalide', 'identifiant en double')
    signature = {'signe': False, 'empreinte_cle': ''}
    if 'SIGNATURE.json' in arch.infos:
        signature = verifier_signature(arch.json('SIGNATURE.json'), arch.octets_manifeste)
        if meta['auteur'].get('empreinte_cle') and meta['auteur']['empreinte_cle'] != signature['empreinte_cle']:
            raise Refus('signature_invalide')
    return {'meta': meta, 'modeles': modeles, 'signature': signature, 'empreinte_manifeste': arch.empreinte}


def _cible(desk, paquet_id, decl):
    """Identifiant d'enregistrement d'un modèle du paquet : le sien, sauf s'il est fourni avec AxiorHub ou déjà pris par un autre paquet (copie)."""
    ident = decl['id']
    autre = desk.db.execute('SELECT paquet FROM methodes56120_modeles WHERE id=? ORDER BY version DESC LIMIT 1', (ident,)).fetchone()
    if ident in _fournis() or (autre and autre['paquet'] != paquet_id):
        return ident, 'copie'
    return ident, ''


def importer_parcours(desk, owner, role, raw, nom=''):
    """« Importer un paquet (quarantaine) » : refus qualifié (journalisé) ou quarantaine ; jamais activé seul."""
    if role not in ROLES:
        raise Stop('role_insuffisant')
    ensure_schema(desk)
    sha = _sha(raw or b'')
    maintenant = _maintenant()
    ident = uuid.uuid4().hex
    try:
        contenu = lire_parcours(raw)
    except Refus as ex:
        desk.db.execute('INSERT INTO methodes56120_imports(id,genre,par,role,le,nom,sha256,taille,etat,analyse_json,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                        (ident, 'parcours', str(owner)[:160], role, maintenant, str(nom or '')[:200], sha, len(raw or b''), 'refuse',
                         _canon({'motif': message(ex.code, ex.precision), 'code': ex.code}), maintenant))
        _journal(desk, ident, 'refuse', {'code': ex.code}, owner)
        desk.db.commit()
        desk.audit('methodes56120_paquet_refuse', {'par': str(owner)[:120], 'sha256': sha, 'motif': ex.code})
        raise
    deja = desk.db.execute("SELECT id, etat FROM methodes56120_imports WHERE genre='parcours' AND sha256=? AND etat IN ('quarantaine','active')", (sha,)).fetchone()
    if deja:
        return {'ok': True, 'id': deja['id'], 'etat': deja['etat'], 'message': 'Ce paquet est déjà connu (%s).' % ETATS_IMPORT[deja['etat']].lower()}
    meta = contenu['meta']
    modeles = []
    for x in contenu['modeles']:
        d = x['declaration']
        cible, mode = _cible(desk, meta['id'], d)
        modeles.append({'id': d['id'], 'libelle': d['libelle'], 'version': d['version'], 'famille': d['famille'], 'objectif': d['objectif'],
                        'etapes': [{'libelle': s['libelle'], 'action': s['action'], 'ia': s['ia']} for s in d['etapes']],
                        'livrables': [l['libelle'] for l in d['livrables']], 'mode': mode,
                        'statut_declare_qualifie': x['statut_declare_qualifie'], 'empreinte': _empreinte_modele(d)})
    connue = bool(contenu['signature']['empreinte_cle'] and desk.db.execute(
        "SELECT 1 FROM methodes56120_imports WHERE genre='parcours' AND etat='active' AND json_extract(analyse_json,'$.signature.empreinte_cle')=? LIMIT 1",
        (contenu['signature']['empreinte_cle'],)).fetchone())
    analyse = {'meta': meta, 'modeles': modeles, 'signature': {**contenu['signature'], 'auteur_connu': connue},
               'empreinte_manifeste': contenu['empreinte_manifeste']}
    (_racine(desk) / (ident + '.zip')).write_bytes(bytes(raw))
    desk.db.execute('INSERT INTO methodes56120_imports(id,genre,par,role,le,nom,sha256,taille,etat,analyse_json,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, 'parcours', str(owner)[:160], role, maintenant, str(nom or '')[:200], sha, len(raw), 'quarantaine', _canon(analyse), maintenant))
    _journal(desk, ident, 'quarantaine', {'paquet': meta['id'], 'version': meta['version'], 'signe': contenu['signature']['signe']}, owner)
    desk.db.commit()
    desk.audit('methodes56120_paquet_quarantaine', {'id': ident, 'par': str(owner)[:120], 'paquet': meta['id'], 'sha256': sha})
    return {'ok': True, 'id': ident, 'etat': 'quarantaine',
            'message': 'Paquet « %s » en quarantaine : il ne sera activé qu’après la relecture d’un avocat du cabinet.' % meta['titre']}


def _peut_relire(desk, owner, role):
    from .membres5650 import effective_rights
    if role not in ROLES or not effective_rights(desk.c['state_dir'], owner, role).get('valider_modele'):
        raise Stop('validation_avocat_requise')


def relire(desk, owner, role, ident, empreinte, confirme=False, note=''):
    """Relecture d'un paquet en quarantaine par un avocat : contrôles REFAITS sur l'archive gardée, puis modèles enregistrés au statut
    « expérimental » (imposé) et déclarés au registre unique. Une version déjà relue du même paquet est remplacée par une version supérieure."""
    _peut_relire(desk, owner, role)
    row = _import(desk, ident, 'parcours')
    if row['etat'] != 'quarantaine':
        raise Stop('deja_traite' if row['etat'] in ('active', 'refuse_relecture', 'retire') else 'import_absent')
    if str(empreinte or '') != row['sha256']:
        raise Stop('empreinte_perimee')
    if confirme not in (True, 'on', '1', 'true'):
        raise Stop('confirmation_relecture_requise')
    chemin = _racine(desk) / (row['id'] + '.zip')
    try:
        raw = chemin.read_bytes()
    except OSError:
        raise Stop('archive_modifiee') from None
    if _sha(raw) != row['sha256']:
        raise Stop('archive_modifiee')
    contenu = lire_parcours(raw)
    meta = contenu['meta']
    maintenant = _maintenant()
    actives = []
    for x in contenu['modeles']:
        d = x['declaration']
        _cid, mode = _cible(desk, meta['id'], d)
        ident_m, version = _ecrire_modele(desk, owner, d, 'parcours', mode or 'importer', paquet=meta['id'],
                                          meta={'relu_par': owner, 'relu_le': maintenant, 'licence': meta['licence'], 'auteur': meta['auteur']['nom'],
                                                'note': note})
        actives.append({'id': ident_m, 'version': version})
    desk.db.execute("UPDATE methodes56120_imports SET etat='active', revision=revision+1, resultat_json=?, decide_par=?, decide_le=?, maj_le=? WHERE id=?",
                    (_canon({'modeles': actives, 'note': str(note or '')[:500]}), str(owner)[:160], maintenant, maintenant, ident))
    _journal(desk, ident, 'relu_active', {'modeles': actives, 'paquet': meta['id'], 'version': meta['version']}, owner)
    desk.db.commit()
    for a in actives:
        _declarer(desk, a['id'])
    desk.audit('methodes56120_paquet_active', {'id': ident, 'par': str(owner)[:120], 'modeles': [a['id'] for a in actives]})
    return {'ok': True, 'modeles': actives,
            'message': 'Parcours relu et activé : %s, au statut « expérimental » (Produire › Missions guidées, fiche du dossier).' % ', '.join(
                a['id'] for a in actives)}


def retirer(desk, owner, role, ident):
    """Retire les modèles d'un paquet activé (lignes gardées, état « retiré ») ; ils disparaissent du catalogue."""
    from . import modeles_mission56120 as MM
    _peut_relire(desk, owner, role)
    row = _import(desk, ident, 'parcours', ('active',))
    res = json.loads(row['resultat_json'] or '{}')
    for a in res.get('modeles') or []:
        desk.db.execute("UPDATE methodes56120_modeles SET etat='retire' WHERE id=? AND version=?", (a['id'], a['version']))
        if a['id'] in _DECLARES:
            MM.MODELES.pop(a['id'], None)
            _DECLARES.pop(a['id'], None)
    desk.db.execute("UPDATE methodes56120_imports SET etat='retire', revision=revision+1, maj_le=? WHERE id=?", (_maintenant(), ident))
    _journal(desk, ident, 'retire', {}, owner)
    desk.db.commit()
    charger_modeles(desk)
    return {'ok': True, 'message': 'Parcours retiré : ses modèles ne sont plus proposés (les missions déjà lancées restent dans leur dossier).'}


# ======================================================================================== écran (Paramètres › Méthodes du cabinet)
def _bouton(texte, attrs, classe='ax-btn'):
    return '<button type="button" class="%s" %s>%s</button>' % (classe, ' '.join('%s="%s"' % (k, e(str(v), quote=True)) for k, v in attrs.items()), e(texte))


def _apercu_html(row):
    analyse = json.loads(row['analyse_json'] or '{}')
    compte = analyse.get('compte') or {}
    lignes = []
    for x in analyse.get('elements') or []:
        choix = ''
        if x.get('decisions'):
            choix = '<fieldset class="m120pv-choix"><legend class="m120pv-sr">Décision : %s</legend>%s</fieldset>' % (e(x['libelle']), ''.join(
                '<label><input type="radio" name="d-%s" value="%s" data-m120pv-decision="%s"%s> %s</label>' % (
                    e(x['eid'], quote=True), e(d, quote=True), e(x['eid'], quote=True), ' checked' if d == x.get('defaut') else '', e(DECISIONS[d]))
                for d in x['decisions']))
        local = x.get('local') or {}
        detail = []
        if x.get('motif'):
            detail.append(x['motif'])
        meta = x.get('meta') or {}
        if meta.get('etat') or meta.get('statut'):
            detail.append('Origine : %s' % (meta.get('statut') or meta.get('etat')))
        if meta.get('valide_par'):
            detail.append('validé à l’origine par %s' % meta['valide_par'])
        if local:
            detail.append('Ici : %s%s' % (local.get('libelle', ''), (' (version %s)' % local['version']) if local.get('version') else ''))
        lignes.append('<tr data-eid="%s" data-statut="%s"><td>%s</td><td>%s</td><td><span class="m120pv-statut m120pv-%s">%s</span></td><td>%s%s</td></tr>' % (
            e(x['eid'], quote=True), e(x['statut'], quote=True), e(LIBELLES_SECTIONS.get(x['section'], x['section'])), e(x['libelle']),
            e(x['statut'], quote=True), e(STATUTS.get(x['statut'], x['statut'])), ('<p class="ax-muted">%s</p>' % e(' · '.join(detail))) if detail else '', choix))
    return ('<section class="m120pv-apercu" data-m120pv-apercu="%s" data-revision="%d" aria-labelledby="m120pv-t-apercu-%s">'
            '<h4 id="m120pv-t-apercu-%s">Aperçu de l’import « %s »</h4><p>%d nouveau(x), %d identique(s), %d différent(s), %d refusé(s). '
            'Rien n’est importé avant « Appliquer » ; un conflit garde la version de cette installation si vous ne choisissez rien.</p>'
            '<div class="m120pv-table"><table><thead><tr><th scope="col">Rubrique</th><th scope="col">Élément</th><th scope="col">Statut</th>'
            '<th scope="col">Détail et décision</th></tr></thead><tbody>%s</tbody></table></div><p class="m120pv-actions">%s %s</p></section>') % (
        e(row['id'], quote=True), row['revision'], e(row['id'], quote=True), e(row['id'], quote=True), e(row['nom'] or row['id'][:8]),
        compte.get('nouveau', 0), compte.get('identique', 0), compte.get('different', 0), compte.get('refuse', 0), ''.join(lignes),
        _bouton('Appliquer les décisions', {'data-m120pv-appliquer': row['id']}),
        _bouton('Abandonner cet import', {'data-m120pv-abandonner': row['id']}, 'ax-btn ghost'))


def _paquet_html(row, peut_relire):
    a = json.loads(row['analyse_json'] or '{}')
    meta, sig = a.get('meta') or {}, a.get('signature') or {}
    modeles = ''.join('<li><strong>%s</strong> <span class="mm120-badge">Expérimental</span>%s<br><span class="ax-muted">%s</span><ul class="m120pv-etapes">%s</ul></li>' % (
        e(m['libelle']), (' <span class="ax-muted">(enregistré comme copie : un modèle porte déjà cet identifiant)</span>' if m.get('mode') == 'copie' else '') +
        (' <span class="ax-muted">(statut « qualifié » déclaré par l’auteur, ramené à « expérimental »)</span>' if m.get('statut_declare_qualifie') else ''),
        e(m['objectif']), ''.join('<li>%s <code>%s</code>%s</li>' % (e(s['libelle']), e(s['action']), ' (IA)' if s.get('ia') else '') for s in m['etapes']))
        for m in a.get('modeles') or [])
    if sig.get('signe'):
        signature = 'Signé par l’auteur — empreinte de la clé : %s%s' % (sig['empreinte_cle'], ' (clé déjà vue sur un paquet relu)' if sig.get('auteur_connu') else '')
    else:
        signature = 'Non signé — comparez l’empreinte du paquet avec celle publiée par l’auteur'
    sources = ''.join('<li>%s%s</li>' % (e(s.get('titre', '')), (' — ' + e(s['reference'])) if s.get('reference') else '') for s in meta.get('sources') or [])
    relecteurs = ', '.join('%s%s' % (r.get('nom', ''), (' (%s)' % r['date']) if r.get('date') else '') for r in meta.get('relecteurs') or []) or 'aucun déclaré'
    action = ''
    if row['etat'] == 'quarantaine' and peut_relire:
        action = ('<div class="m120pv-relire"><label><input type="checkbox" data-m120pv-confirme="%s"> J’ai relu ce parcours sur ses sources</label>'
                  '<label class="m120pv-note">Note de relecture (facultative)<input type="text" maxlength="500" data-m120pv-note="%s"></label>%s %s</div>') % (
            e(row['id'], quote=True), e(row['id'], quote=True), _bouton('Relire et activer (expérimental)', {'data-m120pv-relire': row['id'], 'data-empreinte': row['sha256']}),
            _bouton('Refuser ce paquet', {'data-m120pv-abandonner': row['id']}, 'ax-btn ghost'))
    elif row['etat'] == 'quarantaine':
        action = '<p class="ax-muted">À relire par un avocat du cabinet (droit « Valider un modèle »).</p>'
    elif row['etat'] == 'active' and peut_relire:
        action = _bouton('Retirer ce parcours', {'data-m120pv-retirer': row['id']}, 'ax-btn ghost')
    return ('<article class="m120pv-paquet" data-m120pv-paquet="%s" data-etat="%s"><h4>%s <span class="ax-muted">version %s</span></h4>'
            '<p><span class="m120pv-statut m120pv-%s">%s</span></p><dl class="m120pv-fiche"><dt>Auteur</dt><dd>%s</dd><dt>Licence</dt><dd>%s</dd>'
            '<dt>Relecteurs</dt><dd>%s</dd><dt>Date de relecture</dt><dd>%s</dd><dt>Signature</dt><dd>%s</dd><dt>Empreinte du paquet</dt><dd><code>%s</code></dd>'
            '<dt>Conditions d’utilisation</dt><dd>%s</dd><dt>Limites connues</dt><dd>%s</dd></dl><details><summary>Sources (%d)</summary><ul>%s</ul></details>'
            '<ul class="m120pv-modeles">%s</ul>%s</article>') % (
        e(row['id'], quote=True), e(row['etat'], quote=True), e(meta.get('titre', '')), e(str(meta.get('version', ''))), e(row['etat'], quote=True),
        e(ETATS_IMPORT.get(row['etat'], row['etat'])), e((meta.get('auteur') or {}).get('nom', '')), e(LICENCES.get(meta.get('licence'), meta.get('licence', ''))),
        e(relecteurs), e(meta.get('date_relecture', '')), e(signature), e(row['sha256'][:32]), e(meta.get('conditions_utilisation', '')),
        e(' ; '.join(meta.get('limites_connues') or []) or 'aucune déclarée'), len(meta.get('sources') or []), sources, modeles, action)


def section_html(desk, prefix, owner, role):
    """Section « Méthodes du cabinet » des Paramètres (administrateur, avocat) : exporter mes méthodes, importer des méthodes (aperçu),
    exporter un parcours, importer un paquet (quarantaine) ; aperçus en attente, paquets en quarantaine et relus."""
    from . import modeles_mission56120 as MM
    from .membres5650 import effective_rights
    if role not in ROLES:
        return ''
    ensure_schema(desk)
    charger_modeles(desk)
    try:
        peut_relire = bool(effective_rights(desk.c['state_dir'], owner, role).get('valider_modele'))
    except Exception:   # noqa: BLE001 — droits illisibles : aucune relecture proposée
        peut_relire = False
    admin = role == 'administrateur'
    nombres = compter_methodes(desk)
    comptes = ''.join('<li>%s : %d</li>' % (e(l), nombres.get(s, 0)) for s, l, _d in SECTIONS)
    options = ''.join('<option value="%s">%s%s</option>' % (e(m['id'], quote=True), e(m['libelle']), ' — expérimental' if m['statut'] == 'experimental' else '')
                      for m in MM.catalogue())
    licences = ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == 'cabinet' else '', e(v)) for k, v in LICENCES.items())
    apercus = [dict(r) for r in desk.db.execute("SELECT * FROM methodes56120_imports WHERE genre='methodes' AND etat='apercu' ORDER BY le DESC LIMIT 3")] if admin else []
    paquets = [dict(r) for r in desk.db.execute("SELECT * FROM methodes56120_imports WHERE genre='parcours' AND etat IN ('quarantaine','active') ORDER BY le DESC LIMIT 20")]
    recents = [dict(r) for r in desk.db.execute("SELECT * FROM methodes56120_imports WHERE etat NOT IN ('apercu','quarantaine','active') ORDER BY maj_le DESC LIMIT 6")]
    def recent(r):
        res = json.loads(r['resultat_json'] or '{}').get('compte') or {}
        motif = json.loads(r['analyse_json'] or '{}').get('motif', '') if r['etat'] == 'refuse' else ''
        return '<li>%s — %s — %s%s</li>' % (e(r['le'][:16].replace('T', ' ')), e('Méthodes' if r['genre'] == 'methodes' else 'Paquet de parcours'),
                                            e(ETATS_IMPORT.get(r['etat'], r['etat'])), e(' : ' + motif if motif else (' (%s)' % ', '.join('%s %d' % (RESULTATS.get(k, k), v) for k, v in res.items()) if res else '')))
    importer = ('<article class="m120pv-carte"><h3>Importer des méthodes (aperçu)</h3><p>Archive « axiorhub-methodes-1 » d’une autre installation : '
                'chaque élément est montré nouveau, identique, différent ou refusé ; rien n’est écrit avant votre décision, rien n’est écrasé.</p>'
                '<label class="m120pv-fichier">Archive des méthodes (.zip)<input type="file" accept=".zip,application/zip" data-m120pv-fichier="methodes"></label>'
                '%s</article>') % _bouton('Voir l’aperçu', {'data-m120pv-importer': 'methodes'}) if admin else (
        '<article class="m120pv-carte"><h3>Importer des méthodes (aperçu)</h3><p class="ax-muted">Réservé à l’administrateur du cabinet.</p></article>')
    return ('<section class="m120pv" id="methodes120" aria-labelledby="m120pv-titre"><h2 id="m120pv-titre">Méthodes du cabinet</h2>'
            '<p>Vos méthodes de travail restent les vôtres : elles sortent dans des fichiers lisibles (format documenté, empreintes), sans dépendre '
            'd’aucun fournisseur d’IA, et reviennent sur une autre installation après un aperçu. Aucun secret, aucun dossier client.</p>'
            '<div class="m120pv-cartes">'
            '<article class="m120pv-carte"><h3>Exporter mes méthodes</h3><p>Modèles de mission, trames et questionnaires, modèles Word, positions, '
            'consignes, corrections apprises, compétences et barème.</p><ul class="m120pv-comptes">%s</ul>%s</article>%s'
            '<article class="m120pv-carte"><h3>Exporter un parcours</h3><p>Un modèle de mission en paquet partageable (fichier local, statut '
            '« expérimental » imposé ; rien n’est publié).</p><form class="m120pv-form" data-m120pv-form="parcours" data-no-dictation novalidate>'
            '<label>Modèle de mission<select name="modele" required>%s</select></label><label>Titre du parcours<input name="titre" maxlength="200"></label>'
            '<label>Version<input name="version" type="number" min="1" max="10000" value="1"></label><label>Licence<select name="licence">%s</select></label>'
            '<label>Auteur<input name="auteur" maxlength="200" required></label><label>Relecteur<input name="relecteur" maxlength="200"></label>'
            '<label>Date de relecture<input name="date_relecture" type="date" value="%s"></label>'
            '<label>Sources (une par ligne)<textarea name="sources" rows="3"></textarea></label>'
            '<label>Conditions d’utilisation<textarea name="conditions" rows="2"></textarea></label>'
            '<label>Limites connues (une par ligne)<textarea name="limites" rows="2"></textarea></label>'
            '<label class="m120pv-case"><input type="checkbox" name="signer"> Signer le paquet avec la clé de cette installation</label>%s</form></article>'
            '<article class="m120pv-carte"><h3>Importer un paquet (quarantaine)</h3><p>Paquet « axiorhub-parcours-1 » : contrôlé (schéma, actions connues, aucun '
            'script, aucune adresse appelée), mis en quarantaine, activé seulement après la relecture d’un avocat du cabinet.</p>'
            '<label class="m120pv-fichier">Paquet de parcours (.zip)<input type="file" accept=".zip,application/zip" data-m120pv-fichier="parcours"></label>%s</article>'
            '</div><p class="m120pv-message" role="status" aria-live="polite" data-m120pv-message></p>%s%s%s</section>'
            '<script defer src="%s/static/v56120-methodes.js"></script>') % (
        comptes, _bouton('Exporter mes méthodes', {'data-m120pv-exporter': 'methodes'}), importer, options, licences, date.today().isoformat(),
        _bouton('Exporter un parcours', {'data-m120pv-exporter': 'parcours'}), _bouton('Mettre en quarantaine', {'data-m120pv-importer': 'parcours'}),
        ''.join(_apercu_html(r) for r in apercus),
        ('<section class="m120pv-paquets" aria-labelledby="m120pv-t-paquets"><h3 id="m120pv-t-paquets">Paquets de parcours</h3>%s</section>' % ''.join(
            _paquet_html(r, peut_relire) for r in paquets)) if paquets else '',
        ('<details class="m120pv-recents"><summary>Imports récents</summary><ul>%s</ul></details>' % ''.join(recent(r) for r in recents)) if recents else '',
        e(prefix, quote=True))


# ======================================================================================== routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return False
    route = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return route in ROUTES_GET and role in ROLES
    if method == 'POST':
        return route in ROUTES_POST and (role == 'administrateur' if route in ROUTES_ADMIN else role in ROLES)
    return False


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _fichier(raw, nom, extra=None):
    return {'status': '200 OK', 'kind': 'application/zip', 'body': raw,
            'headers': [('Content-Disposition', 'attachment; filename="%s"' % re.sub(r'[^A-Za-z0-9_.-]', '_', nom)), ('Cache-Control', 'private, no-store')] + [('X-AxiorHub-' + k, str(v)) for k, v in (extra or {}).items()]}


def _corps_zip(env, auth, genre):
    import hmac
    if env.get('HTTP_ORIGIN') != auth['origin'] or not hmac.compare_digest(env.get('HTTP_X_CSRF_TOKEN', ''), auth['csrf']):
        raise Stop('origine_ou_csrf_refuse')
    try:
        longueur = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        raise Stop('requete_trop_longue') from None
    if longueur <= 0:
        raise Refus('archive_illisible')
    if longueur > LIMITES[genre]['archive']:
        raise Refus('archive_trop_volumineuse')
    if env.get('CONTENT_TYPE', '').split(';')[0] not in ('application/octet-stream', 'application/zip'):
        raise Stop('type_contenu_invalide')
    return env['wsgi.input'].read(longueur)


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant' if str(name).split('?', 1)[0][len(PREFIXE):].strip('/') in ROUTES_GET + ROUTES_POST else 'route_inconnue')
        route = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        args = args or {}
        if method in ('GET', 'HEAD'):
            ensure_schema(desk)
            return _out({'apercus': [r['id'] for r in desk.db.execute("SELECT id FROM methodes56120_imports WHERE etat IN ('apercu','quarantaine')")]})
        if route in ('importer', 'parcours/importer'):
            genre = 'methodes' if route == 'importer' else 'parcours'
            raw = _corps_zip(env, auth, genre)
            nom = str(args.get('nom') or '')[:200]
            return _out(importer_methodes(desk, owner, role, raw, nom) if genre == 'methodes' else importer_parcours(desk, owner, role, raw, nom))
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > MAX_JSON_POST:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'exporter':
            raw, nom, resume = exporter_methodes(desk, owner, role)
            return _fichier(raw, nom, {'Elements': resume['elements'], 'Sha256': resume['sha256']})
        if route == 'parcours/exporter':
            raw, nom, resume = exporter_parcours(desk, owner, role, data)
            return _fichier(raw, nom, {'Empreinte': resume['empreinte_manifeste'], 'Signe': '1' if resume['signe'] else '0'})
        if route == 'appliquer':
            return _out(appliquer(desk, owner, role, str(data.get('id') or ''), data.get('revision'), data.get('decisions')))
        if route == 'abandonner':
            return _out(abandonner(desk, owner, role, str(data.get('id') or '')))
        if route == 'carte':
            return _out(creer_carte(desk, owner, role, data))
        if route == 'parcours/relire':
            return _out(relire(desk, owner, role, str(data.get('id') or ''), data.get('empreinte'), data.get('confirme'), str(data.get('note') or '')[:500]))
        return _out(retirer(desk, owner, role, str(data.get('id') or '')))
    except sqlite3.OperationalError:
        return _out({'error': 'base_occupee', 'message': MESSAGES['base_occupee']}, '503 Service Unavailable')
    except Refus as ex:
        return _out({'error': ex.code, 'message': message(ex.code, ex.precision)}, STATUTS_HTTP.get(ex.code, '422 Unprocessable Entity'))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS_HTTP.get(code, '422 Unprocessable Entity'))


def statiques():
    return {'/static/v56120-methodes.js': 'text/javascript', '/static/v56120-methodes.css': 'text/css'}

"""5.6.121 (lot SVB, cahier § 11 : SV4 et SV5) : boucle d'apprentissage automatique et transparente, et mesure de la qualité des brouillons.

**Événements** (fonctions tolérantes : elles ne lèvent jamais d'erreur et ne bloquent jamais le travail qui les appelle) :

- ``brouillon_pret`` — un brouillon est prêt : réponse de « Prendre en charge » (``prise_en_charge56121``), réponse en direct
  (``redaction56121``), livrable déposé par un producteur d'AxiorHub (contrat relu, point du dossier, mission : ``livrable_pret``). Idempotent
  (même source et même référence : un seul brouillon, la première heure gardée).
- ``brouillon_utilise`` — le brouillon est réellement utilisé : déposé dans la messagerie, déposé au dossier, ou validé (``apres_validation``,
  crochet de ``livrables5689``). La version finale est comparée au brouillon : délai entre « prêt » et « utilisé », **distance d'édition
  normalisée** (mots et ponctuation, 0 = inchangé, 1 = tout réécrit), puis les écarts sont relevés.

**SV4 — écarts récurrents → préférences** : quatre natures d'écarts, chacune avec une clé normalisée qui permet de reconnaître la même
correction d'un brouillon à l'autre (« concordante ») :

- ``formule`` : remplacements courts phrase à phrase (découpage et remplacements de ``corrections56119``, en plus strict : phrases très
  proches, deux remplacements au plus par phrase, aucun nom en capitales ni donnée expurgée ; expurgés par ``apprentissage5651.redact`` en mode
  strict), formule d'ouverture et de clôture (``style550.analyse``) ;
- ``structure`` : numérotation des parties, liste des points, prochaines étapes annoncées, intitulé du dispositif ;
- ``ton`` : phrases nettement raccourcies, texte nettement plus concis ;
- ``pieces`` : pièces citées par leur numéro, format des citations de jurisprudence.

Au moins ``seuil`` brouillons distincts (3 par défaut, réglable de 2 à 20) avec la même clé font une préférence. Portée : « tout le cabinet »
si deux personnes ou plus ont fait la même correction, « ce dossier » si toutes les occurrences viennent du même dossier, sinon « vous
seulement ». Mode ``automatique`` (défaut, § 11 SV1 : pas de validation pour ce qui n'engage pas vis-à-vis de l'extérieur) : la préférence
s'applique tout de suite ET s'affiche dans « Ce que le logiciel a retenu de vous », où elle se corrige, change de portée ou se retire ; mode
``sur_accord`` : elle y attend « Appliquer ». Une préférence n'est appliquée que par les mécanismes existants, qui sont ceux que la page
montre : règle du cabinet ou du dossier (``learning410``, origine ``qualite56121``), style personnel (``apprentissage5651``). Une préférence
retirée n'est reproposée que si ``seuil`` nouvelles occurrences arrivent après le retrait. Une correction déjà traitée par les corrections
répétées (``corrections56119`` : proposée, retenue ou écartée) n'est pas apprise deux fois.

**Exemples** (``exemples_pour``) : les prochains brouillons s'appuient d'abord sur les écrits validés du cabinet — versions finales des
brouillons utilisés —, sélectionnés localement (même travail, même dossier, mots communs avec la demande), au plus ``MAX_EXEMPLES``, sans
entraînement. Droits et cloisonnement : jamais un dossier masqué pour la personne, réservé ou exclu par la politique du cabinet, jamais une
correspondance confidentielle, rien si la mémoire est coupée ; un exemple venu d'un autre dossier est expurgé (parties, nombres, dates,
adresses) ou écarté si l'expurgation ne peut pas se faire.

**Entraînement** (``proposition_entrainement``) : un modèle adapté (Unsloth, ``entrainement56119``) n'est PROPOSÉ qu'à partir de
``seuil_entrainement`` exemples validés ; rien n'est lancé ici.

**SV5 — mesures** (``mesures``, ``progres``) : par travail (« Préparer ma réponse », « Relire ce contrat », « Faire le point », réponse en direct,
missions) : brouillons prêts, utilisés, taux d'utilisation réelle, délai médian, correction médiane. Indicateur discret pour l'avocat :
« Vos corrections ont baissé de … % depuis le … », calculé en local, affiché seulement avec assez de données (``progres_min`` brouillons au
début et à la fin, sur au moins une semaine) et seulement quand il y a une baisse. Le banc de missions est dans ``banc_qualite56121``.

Aucun appel de modèle, aucune sortie réseau, aucune suppression : tout reste dans la base du poste.
"""
from datetime import datetime, timedelta, timezone
import difflib
import hashlib
import json
import re
import sqlite3
import statistics

from .common import Stop, fold

# 5.6.121 (lot SVB) : export de réversibilité (le dossier sert de filtre : dossiers réservés exclus)
EXPORT = (('relecture', 'mesures_des_brouillons', 'qualite56121_brouillons', 'desk.sqlite3', 'dossier'),
          ('relecture', 'ecarts_des_brouillons', 'qualite56121_ecarts', 'desk.sqlite3', 'dossier'),
          ('relecture', 'preferences_apprises', 'qualite56121_preferences', 'desk.sqlite3', 'dossier'),
          ('relecture', 'corrections_de_fond', 'qualite56122_fond', 'desk.sqlite3', None))   # 5.6.122 (HV0.3) : nombres seulement
EXPORT_EXCLUES = (('qualite56121_textes', 'Copies de travail du brouillon proposé et de sa version finale, gardées pour mesurer la correction et '
                   'servir d’exemples ; les écrits eux-mêmes sont exportés avec la messagerie et les dossiers.'),)

REGLAGE = 'qualite56121:reglages'
REGLAGES_DEFAUT = {'seuil': 3, 'application': 'automatique', 'seuil_entrainement': 200, 'progres_min': 5}
APPLICATIONS = {'automatique': 'Appliquées tout de suite, visibles et retirables ici', 'sur_accord': 'Appliquées après votre accord'}
TRAVAUX = {'reponse': 'Préparer ma réponse', 'contrat': 'Relire ce contrat', 'point': 'Faire le point', 'reponse_directe': 'Réponse en direct',
           'mission': 'Missions'}
PRINCIPAUX = ('reponse', 'contrat', 'point')
GESTES = {'messagerie': 'Déposé dans la messagerie', 'dossier': 'Déposé au dossier', 'valide': 'Validé'}
NATURES = {'formule': 'Formule', 'structure': 'Structure', 'ton': 'Ton', 'pieces': 'Pièces citées'}
PORTEES = ('cabinet', 'dossier', 'personne')
ETATS = {'active': 'Appliquée', 'proposee': 'Proposée', 'retiree': 'Retirée', 'ecartee': 'Écartée'}
MAX_EXEMPLES = 5
EXEMPLE_CARACTERES = 1500
MAX_TEXTE = 400_000
MAX_JETONS = 8000
EN_ATTENTE_HEURES = 24        # un brouillon prêt depuis moins longtemps n'entre pas encore dans le taux d'utilisation
PROGRES_JOURS = 7
SERVICES_HUMAINS = frozenset(('documents5697', 'synchronisation', 'propositions5689', 'livrables_apercu5689', 'copie_travail5689'))

MESSAGES = {
    'q121_role': 'Seul l’administrateur du cabinet règle l’apprentissage.',
    'q121_seuil': 'Le nombre d’occurrences concordantes doit être compris entre 2 et 20.',
    'q121_application': 'Choisissez « appliquées tout de suite » ou « après votre accord ».',
    'q121_seuil_entrainement': 'Le seuil d’exemples pour proposer un entraînement doit être compris entre 20 et 10 000.',
    'q121_proposition_absente': 'Préférence proposée introuvable ou déjà décidée.',
    'q121_action': 'Action inconnue.',
    'q121_droit': 'Vous ne pouvez pas décider de cette préférence (elle appartient à une autre personne ou exige le droit de valider).',
    'q121_suspendu': 'L’apprentissage est suspendu (réglage de la mémoire ou politique du cabinet illisible) : rien n’a été appliqué.',
}
STATUTS = {'q121_role': '403 Forbidden', 'q121_droit': '403 Forbidden', 'q121_proposition_absente': '404 Not Found'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS qualite56121_brouillons(id TEXT PRIMARY KEY, travail TEXT NOT NULL, source TEXT NOT NULL, ref TEXT NOT NULL, cle TEXT NOT NULL DEFAULT '',
  dossier TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '', pret_le TEXT NOT NULL, utilise_le TEXT NOT NULL DEFAULT '', geste TEXT NOT NULL DEFAULT '',
  delai_s INTEGER, distance REAL, mots_pret INTEGER NOT NULL DEFAULT 0, mots_final INTEGER NOT NULL DEFAULT 0, ecarts INTEGER NOT NULL DEFAULT 0,
  etat TEXT NOT NULL DEFAULT 'pret', banc INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS qualite56121_brouillons_etat ON qualite56121_brouillons(etat, source, owner, pret_le);
CREATE INDEX IF NOT EXISTS qualite56121_brouillons_travail ON qualite56121_brouillons(travail, utilise_le);
CREATE TABLE IF NOT EXISTS qualite56122_fond(id TEXT PRIMARY KEY, total INTEGER NOT NULL, detail TEXT NOT NULL, le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qualite56121_textes(id TEXT PRIMARY KEY, texte_pret TEXT NOT NULL DEFAULT '', texte_final TEXT NOT NULL DEFAULT '',
  exemple INTEGER NOT NULL DEFAULT 0, le TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS qualite56121_ecarts(id INTEGER PRIMARY KEY AUTOINCREMENT, brouillon TEXT NOT NULL, nature TEXT NOT NULL, cle TEXT NOT NULL,
  avant TEXT NOT NULL DEFAULT '', apres TEXT NOT NULL DEFAULT '', libelle TEXT NOT NULL, dossier TEXT NOT NULL DEFAULT '', owner TEXT NOT NULL DEFAULT '',
  travail TEXT NOT NULL DEFAULT '', cree_le TEXT NOT NULL, UNIQUE(brouillon, nature, cle));
CREATE INDEX IF NOT EXISTS qualite56121_ecarts_cle ON qualite56121_ecarts(nature, cle, cree_le);
CREATE TABLE IF NOT EXISTS qualite56121_preferences(id TEXT PRIMARY KEY, nature TEXT NOT NULL, cle TEXT NOT NULL, texte TEXT NOT NULL, portee TEXT NOT NULL,
  owner TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', travaux TEXT NOT NULL DEFAULT '[]', occurrences INTEGER NOT NULL DEFAULT 0,
  etat TEXT NOT NULL DEFAULT 'proposee', regle TEXT NOT NULL DEFAULT '', propose_le TEXT NOT NULL, decide_le TEXT NOT NULL DEFAULT '',
  version INTEGER NOT NULL DEFAULT 1);
CREATE INDEX IF NOT EXISTS qualite56121_preferences_cle ON qualite56121_preferences(nature, cle, propose_le);
CREATE INDEX IF NOT EXISTS qualite56121_preferences_regle ON qualite56121_preferences(regle);
'''
_PRET = set()                # bases déjà préparées par ce processus (``desk._schema_key``, jamais st_ctime) ; borné à 256


def _maintenant():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _instant():
    """Horodatage des écarts et des décisions, à la microseconde : « après le retrait » se compare sans ambiguïté."""
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def _date(valeur):
    try:
        d = datetime.fromisoformat(str(valeur))
    except (TypeError, ValueError):
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _cle_schema(desk):
    try:
        from .desk import _schema_key
        return _schema_key(desk.c)
    except Exception:   # noqa: BLE001 — objet sans configuration (essais) : la préparation est simplement refaite
        return None


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle is not None and cle in _PRET:
        return
    if desk.db.in_transaction:        # dans la transaction de l'appelant : instructions une à une, sans validation implicite
        for instruction in SCHEMA.split(';'):
            if instruction.strip():
                desk.db.execute(instruction)
    else:
        desk.db.executescript(SCHEMA)
    if cle is not None:
        if len(_PRET) >= 256:
            _PRET.clear()
        _PRET.add(cle)


def _audit(desk, action, data):
    try:
        desk.audit(action, data)
    except Exception:   # noqa: BLE001 — le journal ne change pas la mesure
        pass


# ================================================================================================ réglages
def reglages(desk):
    try:
        brut = desk.settings(REGLAGE, {}) or {}
    except Exception:   # noqa: BLE001 — réglage illisible : valeurs par défaut (les plus prudentes ne changent rien ici)
        brut = {}
    out = dict(REGLAGES_DEFAUT)
    if isinstance(brut, dict):
        for k, bornes in (('seuil', (2, 20)), ('seuil_entrainement', (20, 10000)), ('progres_min', (3, 50))):
            try:
                v = int(brut.get(k, out[k]))
            except (TypeError, ValueError):
                continue
            if bornes[0] <= v <= bornes[1]:
                out[k] = v
        if brut.get('application') in APPLICATIONS:
            out['application'] = brut['application']
    return out


def regler(desk, owner, role, data):
    """Administrateur : ``seuil`` (2 à 20), ``application`` (automatique, sur_accord), ``seuil_entrainement`` (20 à 10 000). Journalisé."""
    if role != 'administrateur':
        raise Stop('q121_role')
    actuel = reglages(desk)
    nouveau = dict(actuel)
    if 'seuil' in data:
        try:
            v = int(data.get('seuil'))
        except (TypeError, ValueError):
            raise Stop('q121_seuil') from None
        if not 2 <= v <= 20:
            raise Stop('q121_seuil')
        nouveau['seuil'] = v
    if 'application' in data:
        if data.get('application') not in APPLICATIONS:
            raise Stop('q121_application')
        nouveau['application'] = data['application']
    if 'seuil_entrainement' in data:
        try:
            v = int(data.get('seuil_entrainement'))
        except (TypeError, ValueError):
            raise Stop('q121_seuil_entrainement') from None
        if not 20 <= v <= 10000:
            raise Stop('q121_seuil_entrainement')
        nouveau['seuil_entrainement'] = v
    desk.setting(REGLAGE, nouveau)
    _audit(desk, 'qualite56121_reglages', {'avant': actuel, 'apres': nouveau, 'par': str(owner or '')[:120]})
    return {'ok': True, 'reglages': nouveau, 'message': 'Réglages de l’apprentissage enregistrés.'}


# ================================================================================================ mesures élémentaires
_JETON = re.compile(r'\w+|[^\w\s]')


def jetons(texte):
    return _JETON.findall(str(texte or ''))


def distance(propose, final):
    """Distance d'édition normalisée, au mot (ponctuation comprise) : opérations d'insertion, de suppression et de remplacement rapportées
    à la longueur la plus grande ; 0 = inchangé, 1 = entièrement réécrit. Bornée à ``MAX_JETONS`` jetons de chaque côté."""
    a, b = jetons(propose)[:MAX_JETONS], jetons(final)[:MAX_JETONS]
    if not a and not b:
        return 0.0
    if not a or not b:
        return 1.0
    ops = 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op != 'equal':
            ops += max(i2 - i1, j2 - j1)
    return round(min(1.0, ops / max(len(a), len(b))), 4)


def _mots(texte):
    return len(re.findall(r'\w+', str(texte or '')))


def _ident(source, ref):
    return hashlib.sha256(('%s|%s' % (source, ref)).encode('utf-8')).hexdigest()[:32]


# ================================================================================================ événements
def brouillon_pret(desk, travail, source, ref, owner='', texte='', dossier='', cle='', quand=None, banc=False):
    """Un brouillon est prêt. Rend son identifiant, ou ``None`` (jamais d'erreur). Idempotent : la première heure et le premier texte sont gardés
    (un texte vide est complété plus tard)."""
    try:
        if travail not in TRAVAUX or not str(source or '') or not str(ref or ''):
            return None
        ensure_schema(desk)
        ident = _ident(source, ref)
        le = quand or _maintenant()
        desk.db.execute('INSERT OR IGNORE INTO qualite56121_brouillons(id,travail,source,ref,cle,dossier,owner,pret_le,mots_pret,banc) VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (ident, travail, str(source)[:60], str(ref)[:200], str(cle or '')[:300], str(dossier or '')[:80], str(owner or '')[:160], le,
                         _mots(texte), 1 if banc else 0))
        texte = str(texte or '')[:MAX_TEXTE]
        desk.db.execute('INSERT OR IGNORE INTO qualite56121_textes(id,texte_pret,le) VALUES(?,?,?)', (ident, texte, le))
        if texte.strip():
            desk.db.execute("UPDATE qualite56121_textes SET texte_pret=? WHERE id=? AND texte_pret=''", (texte, ident))
            desk.db.execute('UPDATE qualite56121_brouillons SET mots_pret=? WHERE id=? AND mots_pret=0', (_mots(texte), ident))
        desk.db.commit()
        return ident
    except Exception:   # noqa: BLE001 — la mesure ne gêne jamais le travail qui l'appelle
        _audit(desk, 'qualite56121_mesure_ignoree', {'evenement': 'pret', 'source': str(source)[:40]})
        return None


def _en_attente(desk, source, owner='', ref='', cle='', heures=72):
    if ref:
        r = desk.db.execute("SELECT * FROM qualite56121_brouillons WHERE id=? AND etat='pret'", (_ident(source, ref),)).fetchone()
        return r
    depuis = (datetime.now(timezone.utc) - timedelta(hours=heures)).isoformat(timespec='seconds')
    sql = "SELECT * FROM qualite56121_brouillons WHERE etat='pret' AND source=? AND owner=? AND pret_le>=?"
    params = [source, str(owner or ''), depuis]
    if cle:
        sql += ' AND cle=?'
        params.append(str(cle))
    return desk.db.execute(sql + ' ORDER BY pret_le DESC, rowid DESC LIMIT 1', params).fetchone()


def brouillon_utilise(desk, source, owner, texte_final, geste, ref='', cle='', quand=None, titre=''):
    """Le brouillon est réellement utilisé (``geste`` : messagerie, dossier, valide). Le brouillon en attente est retrouvé par sa référence, sinon
    par la personne (et la clé du courriel si elle est connue) : le plus récent des dernières 72 heures. Rend les mesures, ou ``None`` (jamais
    d'erreur). Mesures toujours ; textes gardés et écarts appris seulement si l'apprentissage est permis (``corrections56119.motif_exclusion``)."""
    try:
        ensure_schema(desk)
        if geste not in GESTES:
            return None
        row = _en_attente(desk, source, owner, ref, cle)
        if row is None:
            return None
        row = dict(row)
        le = quand or _maintenant()
        t = desk.db.execute('SELECT texte_pret FROM qualite56121_textes WHERE id=?', (row['id'],)).fetchone()
        propose = str(t['texte_pret'] if t else '')
        final = str(texte_final or '')[:MAX_TEXTE]
        debut, fin = _date(row['pret_le']), _date(le)
        delai = max(0, int((fin - debut).total_seconds())) if debut and fin else None
        dist = distance(propose, final) if propose.strip() else None
        cur = desk.db.execute("UPDATE qualite56121_brouillons SET etat='utilise', utilise_le=?, geste=?, delai_s=?, distance=?, mots_final=? WHERE id=? AND etat='pret'",
                              (le, geste, delai, dist, _mots(final), row['id']))
        if not cur.rowcount:
            desk.db.commit()
            return None
        motif = 'banc' if row['banc'] else _motif(desk, row['dossier'], titre, final)
        if not motif and final.strip():
            desk.db.execute('UPDATE qualite56121_textes SET texte_final=?, exemple=1 WHERE id=?', (final, row['id']))
        desk.db.commit()
        mesures_ = {'id': row['id'], 'travail': row['travail'], 'delai_s': delai, 'distance': dist, 'ecarts': 0, 'preferences': [], 'exclu': motif}
        if propose.strip() and final.strip():   # 5.6.122 (HV0.3) : corrections de fond comptées (nombres seulement), apprentissage permis ou non
            fond = noter_fond(desk, row['id'], propose, final)
            mesures_['fond'] = fond['total'] if fond else None
        if not motif and propose.strip() and final.strip() and dist:
            appris = apprendre(desk, row, propose, final)
            mesures_.update(ecarts=appris['ecarts'], preferences=appris['preferences'])
        return mesures_
    except Exception:   # noqa: BLE001
        _audit(desk, 'qualite56121_mesure_ignoree', {'evenement': 'utilise', 'source': str(source)[:40]})
        return None


def _motif(desk, dossier, titre, texte):
    """Motif d'exclusion de l'apprentissage (``''`` si permis) ; un contrôle impossible exclut."""
    try:
        from .corrections56119 import motif_exclusion
        return motif_exclusion(desk, dossier or '', titre or '', texte or '')
    except Exception:   # noqa: BLE001
        return 'contrôle indisponible'


# ------------------------------------------------------------------------------------------------ livrables (contrat, point, missions)
def _travail_livrable(row):
    service = str(row.get('source_service') or '')
    objet = str(row.get('source_object_id') or '')
    if service == 'prise_en_charge56121':
        fin = objet.rsplit(':', 1)[-1]
        if fin == 'point':
            return 'point'
        return 'contrat'
    return 'mission'


def livrable_pret(desk, row, texte=''):
    """Crochet de ``livrables5689._garder_texte_produit`` : version déposée par un producteur d'AxiorHub (contrat relu, point du dossier,
    livrable de mission). Jamais bloquant ; versions écrites par une personne ignorées."""
    try:
        row = dict(row)
        if row.get('source_service') in SERVICES_HUMAINS or not row.get('document_id'):
            return None
        prov = {}
        try:
            prov = json.loads(row.get('provenance') or '{}')
        except ValueError:
            pass
        return brouillon_pret(desk, _travail_livrable(row), 'livrables5689', '%s|%s' % (row['document_id'], row.get('version_id') or ''),
                              owner=str(prov.get('auteur') or row.get('owner') or ''), texte=texte, dossier=row.get('matter_id') or '',
                              cle=row['document_id'], quand=row.get('created') or None)
    except Exception:   # noqa: BLE001
        return None


def apres_validation(desk, row, owner, decision='valide', scope='cabinet', lire=None):
    """Crochet de ``livrables5689._inscrire_relecture`` : un livrable vient d'être relu ou validé par le cabinet. La dernière version produite
    par AxiorHub (jusqu'à celle-ci) est le brouillon ; la version validée est la version finale. Jamais bloquant ; ``lire(desk, row)`` (essais)."""
    try:
        if scope != 'cabinet' or decision not in ('relu', 'valide'):
            return None
        row = dict(row)
        versions = desk.db.execute('SELECT * FROM prepared_items5689 WHERE document_id=? AND version_number<=? ORDER BY version_number DESC',
                                   (row['document_id'], int(row['version_number']))).fetchall()
        proposee = next((dict(r) for r in versions if r['source_service'] not in SERVICES_HUMAINS), None)
        if proposee is None:
            return None
        if lire is None:
            from .corrections56119 import _texte as lire
        texte_pret, texte_final = lire(desk, proposee), (lire(desk, row) if row['id'] != proposee['id'] else None)
        texte_final = texte_pret if texte_final is None else texte_final
        ref = '%s|%s' % (proposee['document_id'], proposee.get('version_id') or '')
        prov = {}
        try:
            prov = json.loads(proposee.get('provenance') or '{}')
        except ValueError:
            pass
        auteur = str(prov.get('auteur') or proposee.get('owner') or owner or '')
        brouillon_pret(desk, _travail_livrable(proposee), 'livrables5689', ref, owner=auteur, texte=texte_pret, dossier=proposee.get('matter_id') or '',
                       cle=proposee['document_id'], quand=proposee.get('created') or None)
        return brouillon_utilise(desk, 'livrables5689', auteur, texte_final, 'valide', ref=ref,
                                 titre='%s %s' % (row.get('title') or '', row.get('path') or ''))
    except Exception:   # noqa: BLE001
        _audit(desk, 'qualite56121_mesure_ignoree', {'evenement': 'validation'})
        return None


# ================================================================================================ SV4 : écarts
PIECE = re.compile(r'\bpi[eè]ces?\s*(?:n\s*[°o]\.?|num[ée]ro)\s*\d+', re.I)


def _analyse(texte):
    try:
        from .style550 import analyse
        return analyse(texte)
    except Exception:   # noqa: BLE001 — analyse impossible : aucun écart de forme relevé
        return None


def _cle_texte(texte):
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\[\]]+', ' ', fold(str(texte or '')))).strip()[:160]


RAPPORT_SUR = 0.75            # phrases appariées : au-delà de cet écart, c'est une réécriture, pas une correction de forme
MAX_PAR_PHRASE = 2
NOM_PROPRE = re.compile(r'\b[A-ZÀ-Ý]{3,}\b')


def remplacements_surs(propose, final):
    """Remplacements courts SÛRS entre deux versions (``corrections56119`` : mêmes phrases, même découpage), plus stricts parce qu'une
    préférence apprise ici s'applique sans validation : phrases très proches (``RAPPORT_SUR``), au plus ``MAX_PAR_PHRASE`` remplacements dans la
    phrase (sinon c'est une réécriture), aucun nom en capitales ni repère d'expurgation dans le fragment."""
    from . import corrections56119 as C
    pa, pb = C.phrases(propose), C.phrases(final)
    out = []
    sm = difflib.SequenceMatcher(a=[C.normaliser(x) for x in pa], b=[C.normaliser(x) for x in pb], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != 'replace':
            continue
        libres = list(range(j1, j2))
        for i in range(i1, i2):
            meilleur, rapport = None, 0.0
            for j in libres:
                r = difflib.SequenceMatcher(a=C.normaliser(pa[i]), b=C.normaliser(pb[j]), autojunk=False).ratio()
                if r > rapport:
                    meilleur, rapport = j, r
            if meilleur is None or rapport < RAPPORT_SUR:
                continue
            libres.remove(meilleur)
            reps = C._remplacements(pa[i], pb[meilleur])
            if 0 < len(reps) <= MAX_PAR_PHRASE:
                out += [(a, b) for a, b in reps if not NOM_PROPRE.search(a) and not NOM_PROPRE.search(b)]
            if len(out) >= C.MAX_PAR_LIVRABLE:
                return out[:C.MAX_PAR_LIVRABLE]
    return out


def ecarts(desk, dossier, propose, final):
    """Écarts entre un brouillon et sa version finale : [(nature, clé, libellé de la préférence, avant, après)], textes expurgés. ``None`` si
    l'expurgation ne peut pas se faire (rien n'est alors appris)."""
    from . import corrections56119 as C
    out = []
    for avant, apres in remplacements_surs(propose, final):
        a, b = C._expurger(desk, dossier, avant), C._expurger(desk, dossier, apres)
        if a is None or b is None:
            return None
        a, b = a[:C.MAX_COTE], b[:C.MAX_COTE]
        if '[' in a + b or C.normaliser(a) == C.normaliser(b) or max(C._lettres(a), C._lettres(b)) < 3:
            continue                  # une donnée du dossier (expurgée) n'est jamais une formule du cabinet
        out.append(('formule', C.empreinte(a, b), C.regle_texte(a, b), a, b))
    fa, fb = _analyse(propose), _analyse(final)
    if fa and fb:
        for champ, prefixe, libelle in (('opening', 'ouverture', 'Commencer par « %s »'), ('closing', 'cloture', 'Terminer par « %s »')):
            va, vb = str(fa.get(champ) or ''), str(fb.get(champ) or '')
            if vb and _cle_texte(va) != _cle_texte(vb):
                va2, vb2 = C._expurger(desk, dossier, va), C._expurger(desk, dossier, vb)
                if va2 is None or vb2 is None:
                    return None
                # la même correction relevée mot à mot dans cette formule n'est pas apprise deux fois : la formule entière suffit
                out = [x for x in out if not (x[0] == 'formule' and C.normaliser(x[3]) in C.normaliser(va2) and C.normaliser(x[4]) in C.normaliser(vb2))]
                out.append(('formule', '%s:%s' % (prefixe, _cle_texte(vb2)), libelle % vb2[:200], va2[:200], vb2[:200]))
        if fb.get('numbering') and fb.get('numbering') != fa.get('numbering'):
            out.append(('structure', 'numerotation:' + fb['numbering'],
                        'Numéroter les parties en %s' % ('chiffres romains (I., II., III.)' if fb['numbering'] == 'romains' else 'chiffres arabes (1., 2., 3.)'),
                        fa.get('numbering') or '', fb['numbering']))
        if fb.get('bullets') and not fa.get('bullets'):
            out.append(('structure', 'listes', 'Présenter les points à traiter sous forme de liste', '', ''))
        if fb.get('steps') and not fa.get('steps'):
            out.append(('structure', 'etapes', 'Terminer en annonçant les prochaines étapes ou un délai', '', ''))
        if fb.get('dispositif') and fb.get('dispositif') != fa.get('dispositif'):
            out.append(('structure', 'dispositif:' + _cle_texte(fb['dispositif']), 'Introduire le dispositif par « %s »' % fb['dispositif'],
                        fa.get('dispositif') or '', fb['dispositif']))
        sa, sb = float(fa.get('sentence_avg') or 0), float(fb.get('sentence_avg') or 0)
        if sa >= 14 and 0 < sb <= sa * 0.8 and int(fa.get('words') or 0) >= 60:      # un texte d'une ou deux phrases ne dit rien du ton
            out.append(('ton', 'phrases_courtes', 'Écrire des phrases plus courtes (environ %d mots)' % max(8, int(round(sb / 2.0)) * 2), '', ''))
        wa, wb = int(fa.get('words') or 0), int(fb.get('words') or 0)
        if wa >= 60 and 0 < wb <= wa * 0.75:
            out.append(('ton', 'concision', 'Aller à l’essentiel : des projets plus concis', '', ''))
        if fb.get('citation_style') and fb.get('citation_style') != fa.get('citation_style'):
            out.append(('pieces', 'jurisprudence:' + _cle_texte(fb['citation_style']),
                        'Citer la jurisprudence au format « %s, [date], n° [pourvoi] »' % fb['citation_style'], fa.get('citation_style') or '', fb['citation_style']))
    if PIECE.search(final) and not PIECE.search(propose):
        out.append(('pieces', 'numero', 'Citer les pièces par leur numéro (« pièce n° … »)', '', ''))
    vus, uniques = set(), []
    for x in out:
        if (x[0], x[1]) not in vus:
            vus.add((x[0], x[1]))
            uniques.append(x)
    return uniques


def apprendre(desk, row, propose, final):
    """Relève les écarts d'un brouillon utilisé, puis évalue chaque clé touchée. Rend ``{'ecarts', 'preferences'}``."""
    ensure_schema(desk)
    trouves = ecarts(desk, row['dossier'], propose, final)
    if trouves is None:
        _audit(desk, 'qualite56121_ecarts_ignores', {'motif': 'expurgation_indisponible'})
        return {'ecarts': 0, 'preferences': []}
    maintenant = _instant()
    touchees = []
    for nature, cle, libelle, avant, apres in trouves:
        n = desk.db.execute('INSERT OR IGNORE INTO qualite56121_ecarts(brouillon,nature,cle,avant,apres,libelle,dossier,owner,travail,cree_le) '
                            'VALUES(?,?,?,?,?,?,?,?,?,?)', (row['id'], nature, cle[:200], avant[:400], apres[:400], libelle[:600], row['dossier'], row['owner'],
                                                           row['travail'], maintenant)).rowcount
        if n:
            touchees.append((nature, cle[:200]))
    desk.db.execute('UPDATE qualite56121_brouillons SET ecarts=? WHERE id=?', (len(touchees), row['id']))
    desk.db.commit()
    prefs = [p for p in (evaluer(desk, nature, cle) for nature, cle in touchees) if p]
    return {'ecarts': len(touchees), 'preferences': prefs}


# ------------------------------------------------------------------------------------------------ préférences
def _regle_vivante(desk, ref):
    """État de la règle qui porte une préférence : ``'active'``, ``'retiree'`` ou ``'absente'``."""
    try:
        if ref.startswith('r:'):
            r = desk.db.execute('SELECT status FROM business_rules_v410 WHERE id=?', (int(ref[2:]),)).fetchone()
            return 'absente' if r is None else ('active' if r['status'] == 'active' else 'retiree')
        if ref.startswith('s:'):
            r = desk.db.execute('SELECT status FROM d51_learned WHERE id=?', (ref[2:],)).fetchone()
            return 'absente' if r is None else ('active' if r['status'] == 'active' else 'retiree')
    except Exception:   # noqa: BLE001 — table absente : règle absente
        return 'absente'
    return 'absente'


def _synchroniser(desk, pref):
    """Une préférence appliquée dont la règle a été retirée ailleurs (Règles métier, page) devient « retirée » (date du constat)."""
    if pref['etat'] == 'active' and _regle_vivante(desk, pref['regle']) != 'active':
        maintenant = _instant()
        desk.db.execute("UPDATE qualite56121_preferences SET etat='retiree', decide_le=?, version=version+1 WHERE id=?", (maintenant, pref['id']))
        desk.db.commit()
        pref = dict(pref, etat='retiree', decide_le=maintenant)
    return pref


def derniere_preference(desk, nature, cle):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM qualite56121_preferences WHERE nature=? AND cle=? ORDER BY propose_le DESC, rowid DESC LIMIT 1', (nature, cle)).fetchone()
    return _synchroniser(desk, dict(r)) if r else None


def _deja_traitee(desk, nature, cle):
    """Correction déjà prise en charge par les corrections répétées (``corrections56119`` : proposée, retenue ou écartée)."""
    if nature != 'formule' or not re.fullmatch(r'[0-9a-f]{32}', cle):
        return False
    try:
        from .corrections56119 import derniere_regle
        regle = derniere_regle(desk, cle)
    except Exception:   # noqa: BLE001
        return False
    return bool(regle and regle['etat'] in ('proposee', 'retenue', 'ecartee'))


def evaluer(desk, nature, cle):
    """Crée une préférence quand ``seuil`` brouillons distincts portent la même correction ; rend la préférence (dict) ou ``None``."""
    ensure_schema(desk)
    pref = derniere_preference(desk, nature, cle)
    if pref and pref['etat'] in ('active', 'proposee'):
        n = desk.db.execute('SELECT COUNT(DISTINCT brouillon) FROM qualite56121_ecarts WHERE nature=? AND cle=?', (nature, cle)).fetchone()[0]
        desk.db.execute('UPDATE qualite56121_preferences SET occurrences=? WHERE id=?', (n, pref['id']))
        desk.db.commit()
        return None
    if _deja_traitee(desk, nature, cle):
        return None
    rows = [dict(r) for r in desk.db.execute('SELECT * FROM qualite56121_ecarts WHERE nature=? AND cle=? ORDER BY cree_le, id', (nature, cle))]
    if pref and pref['etat'] in ('retiree', 'ecartee'):
        rows = [r for r in rows if r['cree_le'] > pref['decide_le']]
    reg = reglages(desk)
    brouillons = {r['brouillon'] for r in rows}
    if len(brouillons) < reg['seuil']:
        return None
    owners = sorted({r['owner'] for r in rows if r['owner']})
    dossiers = {r['dossier'] for r in rows}
    if len(owners) >= 2:
        portee, owner, dossier = 'cabinet', 'cabinet', ''
    elif len(dossiers) == 1 and next(iter(dossiers)):
        portee, owner, dossier = 'dossier', owners[0] if owners else 'cabinet', next(iter(dossiers))
    else:
        portee, owner, dossier = 'personne', owners[0] if owners else 'cabinet', ''
    dernier = rows[-1]
    maintenant = _instant()
    ident = hashlib.sha256(('%s|%s|%s' % (nature, cle, maintenant)).encode('utf-8')).hexdigest()[:24]
    travaux = sorted({r['travail'] for r in rows})
    desk.db.execute('INSERT INTO qualite56121_preferences(id,nature,cle,texte,portee,owner,dossier,travaux,occurrences,etat,propose_le) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, nature, cle, dernier['libelle'], portee, owner, dossier, json.dumps(travaux), len(brouillons), 'proposee', maintenant))
    desk.db.commit()
    _audit(desk, 'qualite56121_preference', {'id': ident, 'nature': nature, 'portee': portee, 'occurrences': len(brouillons)})
    pref = dict(desk.db.execute('SELECT * FROM qualite56121_preferences WHERE id=?', (ident,)).fetchone())
    if reg['application'] == 'automatique':
        try:
            pref = materialiser(desk, pref, owner)
        except Stop:
            pass                       # apprentissage suspendu : la préférence reste proposée, visible sur la page
    return pref


def _purpose(travaux):
    courriel = {'reponse', 'reponse_directe'}
    if set(travaux) <= courriel:
        return 'mail_drafting'
    if not set(travaux) & courriel:
        return 'document_drafting'
    return 'all'


def materialiser(desk, pref, auteur=''):
    """Applique une préférence par le mécanisme que la page montre : règle du cabinet ou du dossier (``learning410``), style personnel
    (``apprentissage5651``). Rend la préférence à jour."""
    texte, travaux = pref['texte'], json.loads(pref['travaux'] or '[]')
    if pref['portee'] == 'personne':
        from .apprentissage5651 import learn, set_status
        categorie = 'style' if pref['nature'] in ('formule', 'ton') else 'mise_en_forme'
        deja = desk.db.execute("SELECT * FROM d51_learned WHERE scope='style' AND scope_value=? AND instruction=? ORDER BY updated DESC LIMIT 1",
                               (pref['owner'], texte)).fetchone() if _table(desk, 'd51_learned') else None
        if deja is not None:          # même consigne déjà apprise (puis retirée) : elle est rétablie, versionnée, plutôt que dupliquée
            if deja['status'] != 'active':
                set_status(desk, deja['id'], pref['owner'], 'active', False, None, deja['version'])
            ref = 's:' + deja['id']
        else:
            try:
                neuve = learn(desk, pref['owner'], {'portee': 'style', 'categorie': categorie, 'consigne': texte, 'matter': '', 'contexte': 'qualite56121'})
            except Stop as ex:
                if str(ex) == 'apprentissage_suspendu':
                    raise Stop('q121_suspendu') from None
                raise
            ref = 's:' + neuve['id']
    else:
        from .learning410 import save_rule
        rtype = {'formule': 'style', 'ton': 'style', 'structure': 'structure', 'pieces': 'other'}[pref['nature']]
        neuve = save_rule(desk, 'cabinet' if pref['portee'] == 'cabinet' else 'matter', pref['dossier'], _purpose(travaux), rtype, texte, 'qualite56121', pref['id'])
        ref = 'r:%d' % neuve['id']
    maintenant = _instant()
    desk.db.execute("UPDATE qualite56121_preferences SET etat='active', regle=?, decide_le=?, version=version+1 WHERE id=?", (ref, maintenant, pref['id']))
    desk.db.commit()
    _audit(desk, 'qualite56121_appliquee', {'id': pref['id'], 'regle': ref, 'portee': pref['portee'], 'par': str(auteur or '')[:120]})
    return dict(desk.db.execute('SELECT * FROM qualite56121_preferences WHERE id=?', (pref['id'],)).fetchone())


def _table(desk, nom):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())
    except Exception:   # noqa: BLE001
        return False


def apres_modification(desk, ancien, action, nouveau=''):
    """Crochet de ``preferences56121.modifier`` : une préférence apprise vient d'être corrigée, déplacée (nouvelle règle), retirée ou
    rétablie sur la page. Jamais bloquant."""
    try:
        ensure_schema(desk)
        pref = desk.db.execute('SELECT * FROM qualite56121_preferences WHERE regle=? ORDER BY propose_le DESC LIMIT 1', (str(ancien or ''),)).fetchone()
        if pref is None:
            return None
        maintenant = _instant()
        if action == 'retirer':
            desk.db.execute("UPDATE qualite56121_preferences SET etat='retiree', decide_le=?, version=version+1 WHERE id=?", (maintenant, pref['id']))
        elif action == 'retablir':
            desk.db.execute("UPDATE qualite56121_preferences SET etat='active', decide_le=?, version=version+1 WHERE id=?", (maintenant, pref['id']))
        elif action in ('corriger', 'portee') and nouveau:
            desk.db.execute("UPDATE qualite56121_preferences SET etat='active', regle=?, decide_le=?, version=version+1 WHERE id=?",
                            (str(nouveau), maintenant, pref['id']))
        desk.db.commit()
        return pref['id']
    except Exception:   # noqa: BLE001
        return None


def appris(desk):
    """``{référence de règle: préférence}`` des préférences appliquées (pour annoter la page)."""
    try:
        ensure_schema(desk)
        return {r['regle']: dict(r) for r in desk.db.execute("SELECT * FROM qualite56121_preferences WHERE etat='active' AND regle<>''")}
    except Exception:   # noqa: BLE001
        return {}


def _droits_valider(desk, owner, role):
    if role == 'administrateur':
        return True
    try:
        from .membres5650 import effective_rights
        return bool(effective_rights(desk.c['state_dir'], owner, role).get('valider'))
    except Exception:   # noqa: BLE001
        return False


def proposees(desk, owner, role, hidden=frozenset()):
    """Préférences proposées (mode « après votre accord ») visibles par cette personne : les siennes, celles du cabinet, celles des dossiers
    qu'elle voit."""
    ensure_schema(desk)
    out = []
    for r in desk.db.execute("SELECT * FROM qualite56121_preferences WHERE etat='proposee' ORDER BY propose_le DESC LIMIT 100"):
        r = dict(r)
        if r['portee'] == 'personne' and r['owner'] != owner:
            continue
        if r['portee'] == 'dossier' and r['dossier'] in hidden:
            continue
        r['modifiable'] = r['owner'] == owner if r['portee'] == 'personne' else _droits_valider(desk, owner, role)
        out.append(r)
    return out


def decider(desk, owner, role, ident, action, data, hidden=frozenset()):
    """Préférence proposée : ``appliquer`` (texte et portée éventuellement corrigés), ``retirer`` (écartée : reproposée seulement après
    ``seuil`` nouvelles occurrences), ``corriger`` (texte), ``portee`` (personne, cabinet, dossier). Versionné ; rien n'est effacé."""
    ensure_schema(desk)
    r = desk.db.execute("SELECT * FROM qualite56121_preferences WHERE id=? AND etat='proposee'", (str(ident or ''),)).fetchone()
    if r is None or (r['portee'] == 'dossier' and r['dossier'] in hidden) or (r['portee'] == 'personne' and r['owner'] != owner and role != 'administrateur'):
        raise Stop('q121_proposition_absente')
    r = dict(r)
    if not (r['owner'] == owner if r['portee'] == 'personne' else _droits_valider(desk, owner, role)):
        raise Stop('q121_droit')
    attendue = data.get('version')
    if attendue not in (None, '') and str(attendue) != str(r['version']):
        raise Stop('pm56121_version')
    maintenant = _instant()
    if action == 'retirer':
        desk.db.execute("UPDATE qualite56121_preferences SET etat='ecartee', decide_le=?, version=version+1 WHERE id=?", (maintenant, r['id']))
        desk.db.commit()
        _audit(desk, 'qualite56121_ecartee', {'id': r['id']})
        return {'ok': True, 'message': 'Préférence écartée : elle ne s’applique pas.'}
    if action in ('corriger', 'appliquer') and data.get('texte') not in (None, ''):
        texte = re.sub(r'\s+', ' ', str(data.get('texte') or '')).strip()
        if not 3 <= len(texte) <= 1000:
            raise Stop('pm56121_texte')
        r['texte'] = texte
    if action == 'portee' or (action == 'appliquer' and data.get('portee')):
        cible = str(data.get('portee') or '')
        if cible not in PORTEES:
            raise Stop('pm56121_portee')
        if cible == 'dossier':
            from .common import load_matters
            dossier = str(data.get('dossier') or r['dossier'] or '')
            if dossier in hidden or dossier not in {str(m['id']) for m in load_matters(desk.c)}:
                raise Stop('pm56121_dossier')
            r['dossier'] = dossier
        elif cible == 'personne':
            r['owner'], r['dossier'] = owner, ''
        else:
            r['dossier'] = ''
            if not _droits_valider(desk, owner, role):
                raise Stop('q121_droit')
        r['portee'] = cible
    if action not in ('appliquer', 'corriger', 'portee'):
        raise Stop('q121_action')
    desk.db.execute('UPDATE qualite56121_preferences SET texte=?, portee=?, owner=?, dossier=?, version=version+1 WHERE id=?',
                    (r['texte'], r['portee'], r['owner'], r['dossier'], r['id']))
    desk.db.commit()
    if action != 'appliquer':
        return {'ok': True, 'message': 'Préférence corrigée.' if action == 'corriger' else 'Portée changée.'}
    materialiser(desk, dict(desk.db.execute('SELECT * FROM qualite56121_preferences WHERE id=?', (r['id'],)).fetchone()), owner)
    return {'ok': True, 'message': 'Préférence appliquée : elle s’applique désormais aux prochains brouillons.'}


# ================================================================================================ exemples (écrits validés du cabinet)
def _memoire_active(desk):
    try:
        from .corrections56119 import _memoire_active as m
        return m(desk)
    except Exception:   # noqa: BLE001
        return None


def _mots_cles(texte):
    return {w for w in re.findall(r'[a-z]{4,}', fold(str(texte or '')))}


def exemples_pour(desk, owner='', dossier='', travail='', demande='', limite=3, hidden=None):
    """Écrits validés les plus proches : même travail, même dossier, mots communs avec la demande ; au plus ``limite`` (borné à
    ``MAX_EXEMPLES``), ``EXEMPLE_CARACTERES`` caractères chacun. Rien si la mémoire est coupée ou si un contrôle ne peut pas se faire."""
    try:
        ensure_schema(desk)
        if _memoire_active(desk) is not True:
            return []
        from .corrections56119 import _exclus_politique, _reserves
        if hidden is None:
            from .membres5650 import viewer_hidden
            hidden = viewer_hidden() or frozenset()
        hidden = set(hidden)
        reserves, exclus = _reserves(desk), _exclus_politique(desk)
        if reserves is None or exclus is None:
            return []
        limite = max(1, min(int(limite or 3), MAX_EXEMPLES))
        demande_mots = _mots_cles(demande)
        candidats = []
        for i, r in enumerate(desk.db.execute("SELECT b.id, b.travail, b.dossier, b.utilise_le, t.texte_final FROM qualite56121_brouillons b "
                                              "JOIN qualite56121_textes t ON t.id=b.id WHERE b.etat='utilise' AND b.banc=0 AND t.exemple=1 "
                                              "AND t.texte_final<>'' ORDER BY b.utilise_le DESC, b.rowid DESC LIMIT 300")):
            if r['dossier'] in hidden:
                continue
            meme = bool(dossier) and r['dossier'] == dossier
            if not meme and r['dossier'] and (r['dossier'] in reserves or r['dossier'] in exclus):
                continue
            score = (0.5 if travail and r['travail'] == travail else 0.0) + (0.3 if meme else 0.0)
            if demande_mots:
                mots = _mots_cles(r['texte_final'][:6000])
                score += 0.2 * len(demande_mots & mots) / max(1, len(demande_mots | mots)) * 4
            score -= i * 0.0001                       # à score égal, le plus récent
            candidats.append((score, dict(r), meme))
        candidats.sort(key=lambda x: x[0], reverse=True)
        out = []
        for score, r, meme in candidats:
            texte = r['texte_final']
            if not meme:
                try:
                    from .apprentissage5651 import redact
                    texte = redact(desk, r['dossier'], texte, strict=True)
                except Exception:   # noqa: BLE001 — expurgation impossible : exemple écarté (jamais un nom en clair hors de son dossier)
                    continue
            texte = texte.strip()
            if len(texte) > EXEMPLE_CARACTERES:
                texte = texte[:EXEMPLE_CARACTERES - 1] + '…'
            out.append({'travail': TRAVAUX.get(r['travail'], r['travail']), 'texte': texte, 'meme_dossier': meme, 'valide_le': str(r['utilise_le'])[:10]})
            if len(out) >= limite:
                break
        return out
    except Exception:   # noqa: BLE001
        return []


CONSIGNE_EXEMPLES = ('Écrits déjà validés par le cabinet : t’en inspirer d’abord pour la forme (formules, plan, ton, manière de citer les pièces), '
                     'jamais pour les faits, les noms ni les montants, qui viennent seulement du dossier et de la demande.')


def contexte_redaction(desk, owner='', dossier='', travail='reponse', demande='', hidden=None, limite=3):
    """Ce qu'un brouillon reçoit de l'apprentissage : préférences actives qui s'appliquent (règles du cabinet et du dossier, style personnel)
    et exemples validés. Sert à la réponse en direct (raccord), au banc de qualité, et à toute rédaction qui n'a pas déjà ces règles."""
    regles = []
    try:
        from .learning410 import applicable_context
        purpose = _purpose([travail]) if travail in TRAVAUX else 'all'
        regles += [r['instruction'] for r in applicable_context(desk, dossier, purpose, record=False)['rules']]
    except Exception:   # noqa: BLE001
        pass
    try:
        from .apprentissage5651 import rules_for
        regles += [r['consigne'] for r in rules_for(desk, dossier, owner) if r['consigne'] not in regles]
    except Exception:   # noqa: BLE001
        pass
    exemples = exemples_pour(desk, owner, dossier, travail, demande, limite, hidden)
    out = {'regles': regles[:40], 'exemples': exemples}
    if exemples:
        out['consigne_exemples'] = CONSIGNE_EXEMPLES
    return out


def ligne_appliquees(desk, owner='', dossier='', travail='reponse'):
    """Une ligne pour le résultat d'un brouillon (« 2 préférences apprises appliquées ») ; ``''`` s'il n'y en a aucune."""
    try:
        ensure_schema(desk)
        n = 0
        for r in desk.db.execute("SELECT * FROM qualite56121_preferences WHERE etat='active'"):
            if r['portee'] == 'personne' and r['owner'] != owner:
                continue
            if r['portee'] == 'dossier' and r['dossier'] != dossier:
                continue
            if travail and travail not in json.loads(r['travaux'] or '[]') and _purpose(json.loads(r['travaux'] or '[]')) != _purpose([travail]):
                continue
            n += 1
        if not n:
            return ''
        return ('1 préférence apprise de vos corrections appliquée' if n == 1 else '%d préférences apprises de vos corrections appliquées' % n)
    except Exception:   # noqa: BLE001
        return ''


# ================================================================================================ entraînement : seulement proposé
def proposition_entrainement(desk):
    """``{'exemples', 'seuil', 'proposer'}`` : exemples validés disponibles (brouillons utilisés gardés comme exemples, et paires des
    corrections répétées) ; ``proposer`` vrai à partir du seuil. Rien n'est lancé."""
    try:
        ensure_schema(desk)
        n = desk.db.execute("SELECT COUNT(*) FROM qualite56121_brouillons b JOIN qualite56121_textes t ON t.id=b.id WHERE b.etat='utilise' AND b.banc=0 "
                            "AND t.exemple=1").fetchone()[0]
        try:
            n += desk.db.execute('SELECT COUNT(DISTINCT empreinte) FROM corrections56119').fetchone()[0]
        except Exception:   # noqa: BLE001 — table absente : aucune correction répétée
            pass
    except Exception:   # noqa: BLE001
        n = 0
    seuil = reglages(desk)['seuil_entrainement']
    return {'exemples': int(n), 'seuil': seuil, 'proposer': n >= seuil}


# ================================================================================================ SV5 : mesures
def _mediane(valeurs):
    valeurs = [v for v in valeurs if v is not None]
    return statistics.median(valeurs) if valeurs else None


def mesures(desk, owner=None, jours=90, maintenant=None):
    """Par travail : ``prets`` (hors brouillons de moins de 24 h encore en attente), ``utilises``, ``taux`` (0 à 1), ``delai_median_s``,
    ``distance_mediane``. ``owner`` : seulement ses brouillons ; ``None`` : tout le cabinet."""
    ensure_schema(desk)
    maintenant = maintenant or datetime.now(timezone.utc)
    depuis = (maintenant - timedelta(days=max(1, int(jours)))).isoformat(timespec='seconds')
    recent = (maintenant - timedelta(hours=EN_ATTENTE_HEURES)).isoformat(timespec='seconds')
    sql = 'SELECT * FROM qualite56121_brouillons WHERE banc=0 AND pret_le>=?'
    params = [depuis]
    if owner is not None:
        sql += ' AND owner=?'
        params.append(str(owner))
    par = {t: [] for t in TRAVAUX}
    for r in desk.db.execute(sql, params):
        if r['travail'] in par:
            par[r['travail']].append(dict(r))
    out = []
    for t, rows in par.items():
        if not rows and t not in PRINCIPAUX:
            continue
        utilises = [r for r in rows if r['etat'] == 'utilise']
        prets = [r for r in rows if r['etat'] == 'utilise' or r['pret_le'] < recent]
        out.append({'travail': t, 'libelle': TRAVAUX[t], 'prets': len(prets), 'utilises': len(utilises),
                    'taux': round(len(utilises) / len(prets), 3) if prets else None,
                    'delai_median_s': _mediane([r['delai_s'] for r in utilises]), 'distance_mediane': _mediane([r['distance'] for r in utilises])})
    return out


def delai_lisible(secondes):
    if secondes is None:
        return '—'
    s = int(secondes)
    if s < 3600:
        return '%d min' % max(1, round(s / 60))
    if s < 86400:
        return '%d h' % round(s / 3600)
    return '%d j' % round(s / 86400)


def progres(desk, owner, maintenant=None):
    """Tendance des corrections de la personne : médiane de la distance des ``progres_min`` premiers brouillons utilisés, comparée à celle des
    ``progres_min`` derniers ; au moins deux fois ``progres_min`` mesures sur ``PROGRES_JOURS`` jours ou plus. ``None`` sans assez de données.
    5.6.122 (HV0.3) : les trois tendances sont rendues (``tendance`` : baisse, hausse, stable), pas seulement la baisse ; ``baisse_pct``
    reste présent pour une baisse, ``hausse_pct`` pour une hausse."""
    try:
        ensure_schema(desk)
        k = reglages(desk)['progres_min']
        rows = [dict(r) for r in desk.db.execute("SELECT distance, utilise_le FROM qualite56121_brouillons WHERE banc=0 AND etat='utilise' AND owner=? "
                                                 "AND distance IS NOT NULL ORDER BY utilise_le, rowid", (str(owner or ''),))]
        if len(rows) < 2 * k:
            return None
        debut, fin = _date(rows[0]['utilise_le']), _date(rows[-1]['utilise_le'])
        if not debut or not fin or (fin - debut).days < PROGRES_JOURS:
            return None
        avant, apres = statistics.median(r['distance'] for r in rows[:k]), statistics.median(r['distance'] for r in rows[-k:])
        sens = tendance(avant, apres)
        base = {'tendance': sens, 'depuis': debut.date().isoformat(), 'mesures': len(rows), 'avant': avant, 'apres': apres}
        jour = debut.strftime('%d/%m/%Y')
        if sens == 'baisse':
            baisse = int(round(100 * (avant - apres) / avant))
            return dict(base, baisse_pct=baisse, texte='Vos corrections ont baissé de %d %% depuis le %s.' % (baisse, jour))
        if sens == 'hausse':
            hausse = int(round(100 * (apres - avant) / avant)) if avant > 0 else None
            texte = ('Vos corrections ont augmenté de %d %% depuis le %s.' % (hausse, jour)) if hausse is not None else (
                'Vos corrections ont augmenté depuis le %s.' % jour)
            return dict(base, hausse_pct=hausse, texte=texte)
        return dict(base, texte='Vos corrections sont stables depuis le %s.' % jour)
    except Exception:   # noqa: BLE001
        return None


def nouvelles_depuis(desk, owner, depuis):
    """Nombre de préférences appliquées depuis ``depuis`` (ISO) visibles par la personne (une ligne sur la page)."""
    try:
        ensure_schema(desk)
        return desk.db.execute("SELECT COUNT(*) FROM qualite56121_preferences WHERE etat='active' AND decide_le>? AND (portee<>'personne' OR owner=?)",
                               (str(depuis or ''), str(owner or ''))).fetchone()[0]
    except Exception:   # noqa: BLE001
        return 0


# ================================================================================================ 5.6.122 (lot HV, HV0.3) : gravité et tendances
# Constat de l'avocat (document « Harvey », 2026-12-14) : la distance de réécriture mesure une quantité de texte corrigé ; une retouche
# minime peut corriger une erreur majeure (un montant, une date, un article, une négation). On compte donc à part, sans modèle, les
# corrections DE FOND : éléments de ces quatre familles présents dans le brouillon et absents du texte final, ou l'inverse. Seuls les
# nombres sont gardés (jamais le texte). Et ``progres`` signale les trois tendances (baisse, hausse, stabilité), pas seulement la baisse.
FAMILLES_FOND = {'montants': 'Montants', 'dates': 'Dates et délais', 'references': 'Références juridiques', 'negations': 'Négations'}
_MONTANT_RX = re.compile(r'(?<![\w.,])\d{1,3}(?:[   .]\d{3})*(?:,\d+)?\s?(?:€|euros?|EUR|%)|(?<![\w.,])\d+(?:,\d+)?\s?(?:€|euros?|EUR|%)', re.I)
_DATE_RX = re.compile(r'\b\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}\b|\b(?:1er|\d{1,2})\s+(?:janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|'
                      r'novembre|décembre)\s+\d{4}\b|\b\d+\s+(?:jours?|mois|ans?|semaines?)\b', re.I)
_REF_RX = re.compile(r'\b(?:art(?:icle)?\.?\s*[LRD]?\.?\s?\d[\d\-.]*|n°\s?RG\s?[\w/\-]+|pourvoi\s+n°\s?[\w.\-]+|[LRD]\.\s?\d[\d\-.]*)', re.I)
_NEG_RX = re.compile(r"\b(?:ne|n')\b[^.;:!?]{0,40}?\b(?:pas|plus|jamais|aucun(?:e)?|rien|nullement)\b|\b(?:sans|aucun(?:e)?|non)\b", re.I)


def _elements(rx, texte):
    from collections import Counter
    return Counter(re.sub(r'[\s  ]+', ' ', m.group(0).lower()).strip() for m in rx.finditer(str(texte or '')))


def corrections_de_fond(propose, final):
    """{famille: nombre d'éléments modifiés} entre le brouillon et le texte final (ajoutés + retirés), et ``total``. Aucun texte rendu."""
    out = {}
    for famille, rx in (('montants', _MONTANT_RX), ('dates', _DATE_RX), ('references', _REF_RX), ('negations', _NEG_RX)):
        a, b = _elements(rx, propose), _elements(rx, final)
        out[famille] = sum(((a - b) + (b - a)).values())
    out['total'] = sum(out.values())
    return out


def noter_fond(desk, ident, propose, final):
    """Mesure de fond d'un brouillon utilisé (table compagne ``qualite56122_fond`` : nombres seulement). Jamais d'erreur."""
    try:
        f = corrections_de_fond(propose, final)
        desk.db.execute('INSERT OR REPLACE INTO qualite56122_fond(id, total, detail, le) VALUES(?,?,?,?)',
                        (str(ident), f['total'], json.dumps({k: v for k, v in f.items() if k != 'total'}), _maintenant()))
        desk.db.commit()
        return f
    except Exception:   # noqa: BLE001
        return None


def _fond_de(desk, ids):
    try:
        if not ids:
            return {}
        rows = desk.db.execute('SELECT id, total FROM qualite56122_fond WHERE id IN (%s)' % ','.join('?' * len(ids)), list(ids)).fetchall()
        return {r['id']: r['total'] for r in rows}
    except sqlite3.Error:
        return {}


def tendance(avant, apres):
    """'baisse' | 'hausse' | 'stable' (écart relatif de moins de 5 %, ou de moins de 2 points si le départ est nul)."""
    if avant is None or apres is None:
        return None
    if avant <= 0:
        return 'hausse' if apres >= 0.02 else 'stable'
    rel = (apres - avant) / avant
    if rel <= -0.05:
        return 'baisse'
    if rel >= 0.05:
        return 'hausse'
    return 'stable'


def tendances(desk, owner=None, maintenant=None):
    """Par type de travail : effectif, médianes des ``progres_min`` premiers et derniers brouillons utilisés, tendance, corrections de fond
    (début, fin), brouillons non utilisés. ``owner`` : ses brouillons ; ``None`` : le cabinet. Les trois tendances sont rendues."""
    ensure_schema(desk)
    k = reglages(desk)['progres_min']
    sql = "SELECT id, travail, distance, etat, pret_le, utilise_le FROM qualite56121_brouillons WHERE banc=0"
    params = []
    if owner is not None:
        sql += ' AND owner=?'
        params.append(str(owner))
    par = {}
    for r in desk.db.execute(sql + ' ORDER BY utilise_le, rowid', params):
        par.setdefault(r['travail'], []).append(dict(r))
    recent = ((maintenant or datetime.now(timezone.utc)) - timedelta(hours=EN_ATTENTE_HEURES)).isoformat(timespec='seconds')
    out = []
    for t in TRAVAUX:
        rows = par.get(t) or []
        utilises = [r for r in rows if r['etat'] == 'utilise' and r['distance'] is not None]
        non_utilises = sum(1 for r in rows if r['etat'] != 'utilise' and r['pret_le'] < recent)
        if not rows:
            continue
        ligne = {'travail': t, 'libelle': TRAVAUX[t], 'mesures': len(utilises), 'non_utilises': non_utilises, 'tendance': None,
                 'avant': None, 'apres': None, 'fond_avant': None, 'fond_apres': None}
        fond = _fond_de(desk, [r['id'] for r in utilises])
        if fond:
            debut = [fond[r['id']] for r in utilises[:k] if r['id'] in fond]
            fin = [fond[r['id']] for r in utilises[-k:] if r['id'] in fond]
            ligne['fond_avant'] = sum(debut) if debut else None
            ligne['fond_apres'] = sum(fin) if fin else None
        if len(utilises) >= 2 * k:
            ligne['avant'] = statistics.median(r['distance'] for r in utilises[:k])
            ligne['apres'] = statistics.median(r['distance'] for r in utilises[-k:])
            ligne['tendance'] = tendance(ligne['avant'], ligne['apres'])
        out.append(ligne)
    return out

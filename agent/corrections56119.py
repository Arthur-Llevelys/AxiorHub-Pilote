"""5.6.119 (lot B, B1) : règles du cabinet proposées à partir des corrections répétées (idée tirée de l'étude d'Agent Beacon, réécrite).

Quand un avocat valide un livrable qu'il a modifié, la version proposée (dernière version produite par AxiorHub) et la version validée sont
comparées phrase par phrase (``difflib``). Les remplacements courts (au plus 200 caractères de chaque côté) sont gardés, expurgés des données
du dossier (parties et alias, nombres, dates, adresses électroniques : ``apprentissage5651.redact``), puis agrégés par empreinte normalisée
(casse, accents, espaces et ponctuation ignorés).

- **Seuils** (décision 5 du 2026-12-07) : une règle est proposée dès **3 occurrences dans au moins 2 dossiers** (une occurrence par livrable
  validé). Portée proposée : « Vous seulement » ; « Cabinet » seulement si **deux personnes** ont fait la même correction.
- **Proposition** : dans la carte « À retenir ? » existante (``memoire5688``, nature ``regle_redaction``), avec « Voir les exemples » (avant /
  après). Rien n'entre dans le contexte de l'IA avant la décision : retenue, une règle personnelle devient une règle « Mon style »
  (``apprentissage5651``), une règle du cabinet une règle métier (``learning410``, réversible dans Règles métier).
- **Exclus** : dossiers réservés, dossiers exclus des envois par la politique du cabinet, mémoire coupée par le réglage du cabinet,
  correspondance entre avocats et pièces confidentielles (``confidentiel5664``), livrable lui-même réservé.
- **Écart** : une règle écartée garde son empreinte ; elle n'est reproposée que si 3 nouvelles occurrences arrivent après la date d'écart.
- **Entraînement** (lot F, F6.3) : ``paires_pour_entrainement`` rend les paires avant / après (hors règles écartées et dossiers exclus).

5.6.120 (lot AU, audit 5.6.119, B119-02) : l'apprentissage est SUSPENDU (aucune correction inscrite) quand un contrôle ne peut pas se faire :
réglage de mémoire illisible (jamais supposé actif), liste des dossiers exclus par la politique illisible (jamais supposée vide), filtre
d'expurgation indisponible (aucun secours qui ne retirerait que les nombres et les adresses : les noms resteraient en clair). Toutes les
paires d'un livrable sont expurgées AVANT la première insertion. La validation du livrable n'est jamais bloquée (seule la mémoire est
ignorée) ; les corrections déjà mémorisées ne sont ni reprises ni effacées : elles restent à relire dans les paramètres.

Aucun appel de modèle, aucune sortie réseau : tout reste dans la base du poste. Les dossiers ne sont gardés que sous forme d'empreinte salée
propre à l'installation (``dossier_pseudo``) ; aucune ligne n'est supprimée automatiquement.
"""
from datetime import datetime, timezone
import difflib
import hashlib
import hmac
from html import escape as e
import re
import secrets

from .common import Stop, fold

# 5.6.119 (B1) : export de réversibilité (dossiers réservés jamais collectés ; le dossier n'y figure que par une empreinte salée)
EXPORT = (('relecture', 'corrections_apprises', 'corrections56119', 'desk.sqlite3', None),
          ('relecture', 'regles_proposees_des_corrections', 'corrections56119_regles', 'desk.sqlite3', None))
EXPORT_EXCLUES = (('corrections56119_textes', 'Copie de travail du texte d’une version proposée, gardée seulement pour la comparaison avec la version '
                   'validée ; les documents eux-mêmes sont exportés avec leur dossier.'),)

MESSAGES = {
    'regle_absente': 'Cette règle proposée est introuvable.',
    'texte_indisponible': 'Le texte de la version proposée n’est plus disponible : la correction n’a pas pu être comparée.',
}
SEUIL_OCCURRENCES = 3
SEUIL_DOSSIERS = 2
SEUIL_AUTEURS_CABINET = 2
MAX_COTE = 200
MAX_PAR_LIVRABLE = 40
MAX_PAR_PHRASE = 3
RAPPORT_MIN = 0.5            # deux phrases plus différentes que cela : réécriture, pas une correction
SEL = 'corrections56119:sel'
# Versions écrites par une personne (éditeur d'AxiorHub, fichier modifié dans le stockage, proposition acceptée, aperçu) : jamais la « proposée »
SERVICES_HUMAINS = frozenset(('documents5697', 'synchronisation', 'propositions5689', 'livrables_apercu5689', 'copie_travail5689'))
SCHEMA = '''
CREATE TABLE IF NOT EXISTS corrections56119(id INTEGER PRIMARY KEY AUTOINCREMENT, auteur TEXT NOT NULL, dossier_pseudo TEXT NOT NULL, type_document TEXT NOT NULL DEFAULT '',
  avant TEXT NOT NULL, apres TEXT NOT NULL, empreinte TEXT NOT NULL, cree_le TEXT NOT NULL, source TEXT NOT NULL DEFAULT '', UNIQUE(source, empreinte));
CREATE INDEX IF NOT EXISTS corrections56119_empreinte ON corrections56119(empreinte, cree_le);
CREATE TABLE IF NOT EXISTS corrections56119_regles(proposition TEXT PRIMARY KEY, empreinte TEXT NOT NULL, portee TEXT NOT NULL, owner TEXT NOT NULL,
  etat TEXT NOT NULL DEFAULT 'proposee', propose_le TEXT NOT NULL, decide_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS corrections56119_regles_empreinte ON corrections56119_regles(empreinte, propose_le);
CREATE TABLE IF NOT EXISTS corrections56119_textes(document_id TEXT NOT NULL, version_id TEXT NOT NULL, texte TEXT NOT NULL, le TEXT NOT NULL,
  PRIMARY KEY(document_id, version_id));
'''
_PRET = set()               # bases déjà préparées par ce processus (clé de la base, jamais st_ctime)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _cle(desk):
    """Même clé que ``Desk`` (chemin et identité du fichier de la base : une base recréée est préparée de nouveau)."""
    try:
        from .desk import _schema_key
        return _schema_key(desk.c)
    except Exception:   # noqa: BLE001 — objet sans configuration (essais) : la préparation est simplement refaite
        return None


def ensure_schema(desk):
    cle = _cle(desk)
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


# ------------------------------------------------------------------------------------------------ normalisation et différences
def normaliser(texte):
    """Casse, accents, espaces et ponctuation ignorés (les marques d'expurgation restent distinctes)."""
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\[\]]+', ' ', fold(str(texte or '')))).strip()


def empreinte(avant, apres):
    return hashlib.sha256(('%s→%s' % (normaliser(avant), normaliser(apres))).encode('utf-8')).hexdigest()[:32]


def phrases(texte):
    out = []
    for bloc in re.split(r'\n+', str(texte or '')):
        out += [p.strip() for p in re.split(r'(?<=[.!?;])\s+', bloc) if p.strip()]
    return out


_JETON = re.compile(r"[\w’'\-]+|[^\w\s]")


def _jetons(phrase):
    return [(m.group(0), m.start(), m.end()) for m in _JETON.finditer(phrase)]


def _lettres(texte):
    return len(re.sub(r'[^a-z]', '', normaliser(texte)))


def _remplacements(a, b):
    """Remplacements courts entre deux phrases appariées ; un ajout ou un retrait est ancré sur le mot voisin (sinon il n'a pas de sens)."""
    ja, jb = _jetons(a), _jetons(b)
    out = []
    ops = [o for o in difflib.SequenceMatcher(a=[fold(t[0]) for t in ja], b=[fold(t[0]) for t in jb], autojunk=False).get_opcodes() if o[0] != 'equal']
    for op, i1, i2, j1, j2 in ops:
        if i1 == i2 or j1 == j2:          # ajout ou retrait : le mot qui précède (ou qui suit) sert d'ancre des deux côtés
            avant_ok, apres_ok = i1 > 0 and j1 > 0, i2 < len(ja) and j2 < len(jb)
            if avant_ok and apres_ok:     # le mot le plus parlant des deux voisins (« Monsieur MARTIN » plutôt que « de Monsieur »)
                avant_ok = _lettres(ja[i1 - 1][0]) >= _lettres(ja[i2][0])
                apres_ok = not avant_ok
            if avant_ok:
                i1, j1 = i1 - 1, j1 - 1
            elif apres_ok:
                i2, j2 = i2 + 1, j2 + 1
            else:
                continue
        avant = a[ja[i1][1]:ja[i2 - 1][2]].strip()
        apres = b[jb[j1][1]:jb[j2 - 1][2]].strip()
        if not avant or not apres or len(avant) > MAX_COTE or len(apres) > MAX_COTE:
            continue
        if normaliser(avant) == normaliser(apres) or max(_lettres(avant), _lettres(apres)) < 3:
            continue                     # casse, ponctuation ou simple accord : pas une règle de rédaction
        out.append((avant, apres))
    return out if len(out) <= MAX_PAR_PHRASE else []


def differences(propose, valide):
    """[(avant, après)] : remplacements courts entre la version proposée et la version validée, phrase par phrase."""
    pa, pb = phrases(propose), phrases(valide)
    out = []
    sm = difflib.SequenceMatcher(a=[normaliser(x) for x in pa], b=[normaliser(x) for x in pb], autojunk=False)
    for op, i1, i2, j1, j2 in sm.get_opcodes():
        if op != 'replace':
            continue                     # phrase ajoutée ou retirée entière : un changement de fond, pas une correction de forme
        libres = list(range(j1, j2))
        for i in range(i1, i2):
            meilleur, rapport = None, 0.0
            for j in libres:
                r = difflib.SequenceMatcher(a=normaliser(pa[i]), b=normaliser(pb[j]), autojunk=False).ratio()
                if r > rapport:
                    meilleur, rapport = j, r
            if meilleur is None or rapport < RAPPORT_MIN:
                continue
            libres.remove(meilleur)
            out += _remplacements(pa[i], pb[meilleur])
            if len(out) >= MAX_PAR_LIVRABLE:
                return out[:MAX_PAR_LIVRABLE]
    return out


# ------------------------------------------------------------------------------------------------ dossier pseudonymisé et exclusions
def _sel(desk):
    sel = str(desk.settings(SEL, '') or '')
    if not re.fullmatch(r'[0-9a-f]{64}', sel):
        sel = secrets.token_hex(32)
        desk.setting(SEL, sel)
    return sel


def dossier_pseudo(desk, matter):
    if not matter:
        return ''
    return hmac.new(_sel(desk).encode('ascii'), str(matter).encode('utf-8'), hashlib.sha256).hexdigest()[:16]


def _reserves(desk):
    try:
        from .membres5650 import load
        return {m for m, comptes in (load(desk.c['state_dir']).get('reserves') or {}).items() if comptes}
    except Exception:   # noqa: BLE001 — registre illisible : prudence, aucun dossier n'est sûr
        return None


def _exclus_politique(desk):
    """Dossiers exclus des envois par la politique du cabinet ; ``None`` si la politique est illisible (jamais un ensemble vide supposé)."""
    try:
        from .data_policy5689 import _exclus
        return set(_exclus(desk.c))
    except Exception:   # noqa: BLE001 — politique illisible : ne pas apprendre
        return None


def _memoire_active(desk):
    """Réglage « mémoire » du cabinet : ``True``, ``False``, ou ``None`` s'il est illisible (jamais supposé actif)."""
    try:
        from .memoire5688 import reglages
        return bool(reglages(desk)['actif'])
    except Exception:   # noqa: BLE001 — réglage illisible : ne pas supposer la mémoire active
        return None


def motif_exclusion(desk, matter='', titre='', texte='', reserve=False):
    """Motif d'exclusion (texte court, interne) ou ``''`` si la correction peut être apprise. Un contrôle impossible exclut (B119-02)."""
    active = _memoire_active(desk)
    if active is None:
        return 'réglage de mémoire illisible : apprentissage suspendu'
    if not active:
        return 'mémoire coupée par le réglage du cabinet'
    reserves = _reserves(desk)
    if reserve or reserves is None or (matter and matter in reserves):
        return 'dossier réservé'
    exclus = _exclus_politique(desk)
    if exclus is None:
        return 'politique du cabinet illisible : apprentissage suspendu'
    if matter and matter in exclus:
        return 'dossier exclu par la politique du cabinet'
    try:
        from .confidentiel5664 import is_confidential
        if is_confidential(titre, texte):
            return 'correspondance entre avocats ou pièce confidentielle'
    except Exception:   # noqa: BLE001 — doute : exclu
        return 'correspondance entre avocats ou pièce confidentielle'
    return ''


def _expurger(desk, matter, texte):
    """Texte expurgé par le filtre du dossier (``apprentissage5651.redact`` en mode strict : parties et alias, nombres, dates, adresses) ;
    ``None`` si le filtre ne peut pas garantir son passage (registre des parties ou des dossiers illisible, erreur) : aucun secours partiel
    qui laisserait des noms en clair."""
    try:
        from .apprentissage5651 import redact
        sortie = redact(desk, matter, texte, strict=True)
    except Exception:   # noqa: BLE001 — le livrable reste validé ; seule la mémoire est ignorée
        return None
    return sortie if isinstance(sortie, str) else None


# ------------------------------------------------------------------------------------------------ enregistrement
def enregistrer(desk, auteur, matter, type_document, propose, valide, source=''):
    """Compare deux textes et inscrit les corrections ; rend les empreintes touchées (sans doublon pour une même source)."""
    ensure_schema(desk)
    paires = differences(propose, valide)
    if not paires:
        return []
    nettoyees = []                  # B119-02 : toutes les paires expurgées AVANT la première insertion (jamais un lot partiel non filtré)
    for avant, apres in paires:
        a, b = _expurger(desk, matter, avant), _expurger(desk, matter, apres)
        if a is None or b is None:
            desk.audit('corrections56119_ignorees', {'motif': 'expurgation_indisponible'})   # motif technique seul, jamais le texte
            return []
        nettoyees.append((a[:MAX_COTE], b[:MAX_COTE]))
    pseudo = dossier_pseudo(desk, matter)
    source = source or hashlib.sha256(('%s|%s|%s' % (matter, propose[:2000], valide[:2000])).encode('utf-8')).hexdigest()[:32]
    vues, maintenant = [], _now()
    for avant, apres in nettoyees:
        if normaliser(avant) == normaliser(apres) or max(_lettres(avant), _lettres(apres)) < 3:
            continue
        emp = empreinte(avant, apres)
        if emp in vues:
            continue
        n = desk.db.execute('INSERT OR IGNORE INTO corrections56119(auteur,dossier_pseudo,type_document,avant,apres,empreinte,cree_le,source) VALUES(?,?,?,?,?,?,?,?)',
                            (str(auteur or 'cabinet')[:160], pseudo, str(type_document or '')[:40], avant, apres, emp, maintenant, source)).rowcount
        if n:
            vues.append(emp)
    desk.db.commit()
    return vues


def apprendre(desk, auteur, matter, type_document, propose, valide, titre='', source='', reserve=False):
    """Point d'entrée commun : exclusions, enregistrement, puis propositions de règles éventuelles."""
    motif = motif_exclusion(desk, matter, titre, valide, reserve)
    if motif:
        return {'corrections': 0, 'exclu': motif, 'propositions': []}
    vues = enregistrer(desk, auteur, matter, type_document, propose, valide, source)
    props = [p for p in (evaluer(desk, emp) for emp in vues) if p]
    return {'corrections': len(vues), 'exclu': '', 'propositions': props}


def garder_version(desk, document_id, version_id, texte):
    """Texte d'une version produite par AxiorHub, gardé pour la comparer à la version que l'avocat validera (le fichier peut être réécrit au
    même chemin entre-temps). Appelé par les producteurs qui connaissent le texte ; rien n'est supprimé."""
    ensure_schema(desk)
    if not document_id or not version_id or not str(texte or '').strip():
        return False
    desk.db.execute('INSERT OR IGNORE INTO corrections56119_textes(document_id,version_id,texte,le) VALUES(?,?,?,?)',
                    (str(document_id), str(version_id), str(texte)[:400_000], _now()))
    desk.db.commit()
    return True


def _texte(desk, row):
    r = desk.db.execute('SELECT texte FROM corrections56119_textes WHERE document_id=? AND version_id=?', (row['document_id'], row['version_id'])).fetchone()
    if r:
        return r['texte']
    from .produire56100 import _texte_version
    return '\n'.join(_texte_version(desk, dict(row)))


def apres_validation(desk, row, auteur, decision='valide', scope='cabinet', lire=None):
    """Crochet de ``livrables5689._inscrire_relecture`` : un livrable modifié par l'avocat vient d'être validé (décision du cabinet).

    La version validée est comparée à la dernière version produite par AxiorHub avant elle. Jamais bloquant : l'appelant ignore toute
    erreur. ``lire(desk, row)`` (essais) rend le texte d'une version."""
    if scope != 'cabinet' or decision not in ('relu', 'valide'):
        return {'corrections': 0, 'exclu': 'pas une validation', 'propositions': []}
    ensure_schema(desk)
    row = dict(row)
    anterieures = desk.db.execute('SELECT * FROM prepared_items5689 WHERE document_id=? AND version_number<? ORDER BY version_number DESC',
                                  (row['document_id'], int(row['version_number']))).fetchall()
    proposee = next((dict(r) for r in anterieures if r['source_service'] not in SERVICES_HUMAINS), None)
    if not proposee or (proposee['sha256'] and proposee['sha256'] == row['sha256']):
        return {'corrections': 0, 'exclu': 'aucune modification', 'propositions': []}
    lire = lire or _texte
    try:
        avant, apres = lire(desk, proposee), lire(desk, row)
    except Stop:
        desk.audit('corrections56119_texte_indisponible', {'document': str(row['document_id'])[:40]})
        return {'corrections': 0, 'exclu': 'texte_indisponible', 'propositions': []}
    prov = {}
    try:
        import json
        prov = json.loads(row.get('provenance') or '{}')
    except ValueError:
        pass
    qui = str(prov.get('auteur') or auteur or 'cabinet')
    return apprendre(desk, qui, row.get('matter_id') or '', row.get('kind') or '', avant, apres, '%s %s' % (row.get('title') or '', row.get('path') or ''),
                     source=hashlib.sha256(('%s|%s' % (row['document_id'], row['version_id'])).encode('utf-8')).hexdigest()[:32],
                     reserve=bool(row.get('reserve')))


# ------------------------------------------------------------------------------------------------ règles proposées
def _synchroniser(desk, regle):
    """État de la proposition relu dans ``memoire5688`` (décidée, ou retirée par la rétention des propositions non décidées)."""
    m = desk.db.execute('SELECT etat, decide_le FROM memoire5688 WHERE id=?', (regle['proposition'],)).fetchone()
    etat = {'retenue': 'retenue', 'ecartee': 'ecartee', 'proposee': 'proposee'}.get(m['etat'], m['etat']) if m else 'expiree'
    if etat != regle['etat']:
        decide = (m['decide_le'] if m and m['decide_le'] else _now()) if etat != 'proposee' else ''
        desk.db.execute('UPDATE corrections56119_regles SET etat=?, decide_le=? WHERE proposition=?', (etat, decide, regle['proposition']))
        desk.db.commit()
        regle = dict(regle, etat=etat, decide_le=decide)
    return regle


def derniere_regle(desk, emp):
    ensure_schema(desk)
    from .memoire5688 import ensure_schema as m_schema
    m_schema(desk)
    r = desk.db.execute('SELECT * FROM corrections56119_regles WHERE empreinte=? ORDER BY propose_le DESC, rowid DESC LIMIT 1', (emp,)).fetchone()
    return _synchroniser(desk, dict(r)) if r else None


def regle_texte(avant, apres):
    coupe = lambda x: x if len(x) <= 180 else x[:179] + '…'
    return 'Écrire « %s » plutôt que « %s ».' % (coupe(apres), coupe(avant))


def evaluer(desk, emp):
    """Propose une règle si les seuils sont atteints ; rend la proposition (dict) ou ``None``."""
    regle = derniere_regle(desk, emp)
    if regle and regle['etat'] in ('proposee', 'retenue'):
        return None
    rows = [dict(r) for r in desk.db.execute('SELECT * FROM corrections56119 WHERE empreinte=? ORDER BY cree_le, id', (emp,))]
    nouvelles = [r for r in rows if r['cree_le'] > regle['decide_le']] if regle and regle['etat'] == 'ecartee' else rows
    dossiers = {r['dossier_pseudo'] for r in rows if r['dossier_pseudo']}
    if len(nouvelles) < SEUIL_OCCURRENCES or len(dossiers) < SEUIL_DOSSIERS:
        return None
    auteurs = sorted({r['auteur'] for r in rows})
    portee = 'cabinet' if len(auteurs) >= SEUIL_AUTEURS_CABINET else 'personne'
    owner = auteurs[0] if portee == 'personne' else 'cabinet'
    dernier = rows[-1]
    texte = regle_texte(dernier['avant'], dernier['apres'])
    from .memoire5688 import proposer_regle
    maintenant = _now()
    rang = desk.db.execute('SELECT COUNT(*) FROM corrections56119_regles WHERE empreinte=?', (emp,)).fetchone()[0]      # n-ième proposition
    ident = proposer_regle(desk, owner, portee, texte, 'corrections56119:' + emp, '%s|%d' % (emp, rang))
    if not ident:
        return None
    desk.db.execute('INSERT OR REPLACE INTO corrections56119_regles(proposition,empreinte,portee,owner,etat,propose_le) VALUES(?,?,?,?,?,?)',
                    (ident, emp, portee, owner, 'proposee', maintenant))
    desk.db.commit()
    desk.audit('corrections56119_proposition', {'empreinte': emp[:16], 'portee': portee, 'occurrences': len(rows), 'dossiers': len(dossiers)})
    return {'proposition': ident, 'empreinte': emp, 'portee': portee, 'owner': owner, 'texte': texte, 'occurrences': len(rows), 'dossiers': len(dossiers)}


def exemples(desk, emp, limite=5):
    """Exemples avant / après d'une empreinte (déjà expurgés), du plus récent au plus ancien, sans doublon de forme."""
    ensure_schema(desk)
    vus, out = set(), []
    for r in desk.db.execute('SELECT avant, apres, type_document, cree_le FROM corrections56119 WHERE empreinte=? ORDER BY cree_le DESC, id DESC LIMIT 50', (emp,)):
        cle = (r['avant'], r['apres'])
        if cle in vus:
            continue
        vus.add(cle)
        out.append(dict(r))
        if len(out) >= limite:
            break
    return out


def resume(desk, emp):
    ensure_schema(desk)
    r = desk.db.execute('SELECT COUNT(*) n, COUNT(DISTINCT dossier_pseudo) d, COUNT(DISTINCT auteur) a FROM corrections56119 WHERE empreinte=?', (emp,)).fetchone()
    return {'occurrences': r['n'], 'dossiers': r['d'], 'auteurs': r['a']}


def exemples_html(desk, fil):
    """Bloc « Voir les exemples » de la carte « À retenir ? » (texte échappé, aucun script)."""
    emp = str(fil or '').split(':', 1)[-1]
    if not re.fullmatch(r'[0-9a-f]{32}', emp):
        return ''
    ex = exemples(desk, emp)
    if not ex:
        return ''
    s = resume(desk, emp)
    lignes = ''.join('<li><span class="c119-avant"><span class="ax-muted">Avant :</span> %s</span><br><span class="c119-apres"><span class="ax-muted">Après :</span> %s</span></li>'
                     % (e(x['avant']), e(x['apres'])) for x in ex)
    return ('<details class="c119-exemples"><summary>Voir les exemples</summary><p class="ax-muted">Corrigé %d fois dans %d dossiers, par %d personne(s).</p>'
            '<ul>%s</ul></details>') % (s['occurrences'], s['dossiers'], s['auteurs'], lignes)


# ------------------------------------------------------------------------------------------------ lot F (F6.3) : paires pour l'entraînement
def paires_pour_entrainement(desk, limite=5000):
    """Paires « avant / après » des corrections apprises, pour le jeu d'entraînement (``entrainement56119.collecter_corrections``).

    [{'id', 'dossier', 'avant', 'apres', 'type_document'}] : une paire par forme distincte, hors règles écartées (l'avocat n'en veut pas),
    hors dossiers aujourd'hui réservés ou exclus, et rien si la mémoire est coupée. ``dossier`` est l'empreinte salée du dossier (jamais
    son identifiant) ; le jeu est encore pseudonymisé et contrôlé par ``entrainement56119.preparer``."""
    ensure_schema(desk)
    if not _memoire_active(desk):         # coupée ou réglage illisible (B119-02) : rien
        return []
    reserves = _reserves(desk)
    exclus = _exclus_politique(desk)
    if reserves is None or exclus is None:   # registre ou politique illisible : rien (jamais un dossier exclu donné à l'entraînement)
        return []
    caches = {dossier_pseudo(desk, m) for m in reserves | exclus}
    ecartees = set()
    for r in desk.db.execute('SELECT DISTINCT empreinte FROM corrections56119_regles'):
        regle = derniere_regle(desk, r['empreinte'])
        if regle and regle['etat'] == 'ecartee':
            ecartees.add(r['empreinte'])
    out, vus = [], set()
    for r in desk.db.execute('SELECT id, dossier_pseudo, type_document, avant, apres, empreinte FROM corrections56119 ORDER BY id DESC LIMIT ?', (int(limite) * 4,)):
        if r['empreinte'] in ecartees or (r['dossier_pseudo'] and r['dossier_pseudo'] in caches) or (r['avant'], r['apres']) in vus:
            continue
        vus.add((r['avant'], r['apres']))
        out.append({'id': r['id'], 'dossier': r['dossier_pseudo'], 'avant': r['avant'], 'apres': r['apres'], 'type_document': r['type_document']})
        if len(out) >= limite:
            break
    return out

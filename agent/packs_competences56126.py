"""5.6.126 : packs de compétences fournis (MikeOSS, licence MIT) — activation par pack, revues tabulaires.

Les compétences de ``resources/skills/mike`` (``scripts/importer-competences-mike.py``) sont installées désactivées comme toute compétence
fournie (``competences5632.ensure_builtin``). L'avocat active un PACK entier depuis la page Compétences : chaque compétence du pack passe par
l'approbation habituelle (``competences56109.approuver`` : contrôle de qualité non bloquant, version épinglée) ; désactiver le pack les
désactive toutes. Les packs de droits étrangers ne sont jamais proposés d'office ; une compétence d'un autre droit reste écartée des dossiers
français (``competences5632.compatible_droit``). Les revues tabulaires d'un pack activé deviennent des jeux de questions de la « Revue »
(``revue56117``), avec leurs colonnes d'origine.

Lot AS (choix automatique) : chaque compétence d'un pack porte des situations d'emploi et des mots-clés (français et langue d'origine) et
son action (revue, rédaction, autre), tirés d'une table relue (``scripts/importer-competences-mike-fr.json``). ``choisir`` retient AU PLUS UNE
compétence de pack, seulement parmi les compétences activées et compatibles avec le droit du dossier, et seulement quand aucune compétence du
cabinet ne prend la place (``competences5632.resolve`` les range après celles du cabinet ; ``competences5643.select`` après les méthodes et
compléments du cabinet, jamais quand le cabinet a deux compétences à égalité). Une demande de rédaction n'appelle jamais une compétence de
revue, ni l'inverse ; deux compétences de pack à égalité : aucune n'est choisie d'office.
"""
import json
from pathlib import Path
import re

from .common import Stop, fold

RACINE = Path(__file__).resolve().parents[1] / 'resources' / 'skills'
INDEX = RACINE / 'mike' / 'INDEX.json'
ROLES = ('administrateur', 'avocat')
PREFIXE_ID = 'builtin.mike.'
# verbes de la consigne (sans accents) : ce que l'avocat demande de faire du document
VERBES_REVUE = ('relis', 'relire', 'relisez', 'relecture', 'revue', 'revois', 'revoir', 'analyse', 'analyser', 'analysez', 'examine', 'examiner',
                'examinez', 'verifie', 'verifier', 'verifiez', 'controle', 'controler', 'controlez', 'commente', 'commenter', 'audit', 'auditer',
                'review', 'check', 'risques', 'points d attention')
MOTS_TABLEAU = ('tableau', 'tableaux', 'tabulaire', 'grille', 'table', 'tabular')   # une revue tabulaire n'est choisie que si l'avocat en demande une
VERBES_REDACTION = ('redige', 'rediger', 'redigez', 'redaction', 'prepare', 'preparer', 'preparez', 'etablis', 'etablir', 'ecris', 'ecrire',
                    'cree', 'creer', 'dresse', 'dresser', 'projet de', 'trame', 'draft', 'drafting', 'genere', 'generer')
PREFIXE_JEU = 'mike.'
MAX_COLONNES = 24
_cache = {}


def index():
    """Contenu de ``INDEX.json`` (relu si le fichier change) ; aucun pack si l'index est absent ou illisible."""
    try:
        cle = INDEX.stat().st_mtime_ns
    except OSError:
        return {'packs': []}
    if 'data' not in _cache or _cache.get('cle') != cle:
        try:
            data = json.loads(INDEX.read_text(encoding='utf-8'))
            packs = [p for p in data.get('packs') or [] if isinstance(p, dict) and p.get('cle') and isinstance(p.get('dossiers'), list)]
        except (OSError, ValueError):
            packs = []
        _cache.update(cle=cle, data={'packs': packs, 'source': data.get('source') if packs else {}})
    return _cache['data']


def dossiers():
    """Dossiers des compétences de tous les packs (ajoutés aux compétences fournies)."""
    return tuple(d for p in index()['packs'] for d in p['dossiers'] if isinstance(d, str) and d.startswith('mike/') and '..' not in d)


def _manifeste(dossier):
    try:
        return json.loads((RACINE / dossier / 'manifest.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None


def pack(cle):
    for p in index()['packs']:
        if p['cle'] == cle:
            return p
    raise Stop('pack_inconnu')


def ids_du_pack(cle):
    return [m['id'] for m in (_manifeste(d) for d in pack(cle)['dossiers']) if m and m.get('id')]


def etats(desk):
    """Par pack : nombre de compétences, nombre activées (installation du cabinet)."""
    from . import competences5632 as c
    c.ensure_builtin(desk)
    actives = {r['id'] for r in desk.db.execute('SELECT id FROM skill_state5632 WHERE enabled=1 AND id LIKE ?', ('builtin.mike.%',))}
    out = []
    for p in index()['packs']:
        ids = ids_du_pack(p['cle'])
        out.append(dict(p, total=len(ids), actives=sum(1 for i in ids if i in actives)))
    return out


def activer(desk, owner, role, cle, actif):
    """Active (approbation de chaque compétence) ou désactive tout un pack. Rôles : administrateur, avocat."""
    if role not in ROLES:
        raise Stop('role_insuffisant')
    from . import competences5632 as c
    from .competences56109 import approuver
    c.ensure_builtin(desk)
    ids = ids_du_pack(cle)
    if not ids:
        raise Stop('pack_vide')
    faits, avertissements = 0, 0
    for sid in ids:
        if actif:
            res = approuver(desk, owner, sid)
            avertissements += len(res.get('avertissements') or [])
        else:
            c.set_enabled(desk, owner, sid, False)
        faits += 1
    desk.audit('packs56126_' + ('activation' if actif else 'desactivation'), {'pack': cle, 'competences': faits})
    titre = pack(cle)['titre']
    if actif:
        message = '« %s » activé : %d compétence(s) approuvée(s), version épinglée.' % (titre, faits)
        if avertissements:
            message += ' %d remarque(s) de qualité à lire sur les fiches.' % avertissements
    else:
        message = '« %s » désactivé : %d compétence(s).' % (titre, faits)
    return {'pack': cle, 'competences': faits, 'actif': bool(actif), 'message': message}


# ================================================================================================ lot AS : choix automatique
def est_du_pack(sid):
    return str(sid or '').startswith(PREFIXE_ID)


def _norme(texte):
    return ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(str(texte or ''))).strip() + ' '


def _contient(hay, mots):
    return any(' %s ' % m in hay for m in mots)


def declencheurs(manifest):
    """Mots-clés normalisés d'une compétence de pack (au moins 3 caractères, sans doublon)."""
    out = []
    for t in manifest.get('auto_select_tags') or []:
        n = _norme(t).strip()
        if len(n) >= 3 and n not in out:
            out.append(n)
    return out


def choisir(desk, texte, lignes, droit):
    """Compétence de pack retenue pour la demande ``texte`` parmi ``lignes`` (compétences activées, déjà filtrées par le registre), ou ``None``.

    Score : accord de l'action avec la consigne, puis forme demandée (revue tabulaire seulement si un tableau est demandé), puis compétence
    propre au droit du dossier (devant une méthode générique), puis longueur de l'expression reconnue la plus précise, puis nombre
    d'expressions reconnues. Action contraire à la consigne (rédaction demandée, compétence de revue) : écartée. Égalité entre les deux premières :
    aucune (l'avocat choisit à la main)."""
    from . import competences5632 as c
    hay = _norme(texte)
    if len(hay.strip()) < 3:
        return None
    revue, redaction = _contient(hay, VERBES_REVUE), _contient(hay, VERBES_REDACTION)
    tableau = _contient(hay, MOTS_TABLEAU)
    notes = []
    for s in lignes:
        if not est_du_pack(s['id']):
            continue
        try:
            m = json.loads(c._row(desk, s['id'], s['version'])['manifest'])
        except (Stop, TypeError, ValueError):
            continue
        if not c.compatible_droit(m, droit):
            continue
        vus = [t for t in declencheurs(m) if ' %s ' % t in hay]
        if not vus:
            continue
        tabulaire = (m.get('mike') or {}).get('type') == 'tabular'
        if tabulaire and not tableau:
            continue
        action = str((m.get('mike') or {}).get('action') or 'autre')
        if (action == 'revue' and redaction and not revue) or (action == 'redaction' and revue and not redaction):
            continue
        accord = int((action == 'revue' and revue) or (action == 'redaction' and redaction))
        propre = int(bool(m.get('jurisdictions')))     # compatible ET propre au droit du dossier : passe devant une méthode générique
        note = (accord, int(tabulaire == tableau), propre, max(len(t.split()) for t in vus), len(vus))
        notes.append((note, s['id'], s, m, vus))
    if not notes:
        return None
    notes.sort(key=lambda x: (tuple(-v for v in x[0]), x[1]))
    if len(notes) >= 2 and notes[0][0] == notes[1][0]:
        return None
    _, _, s, m, vus = notes[0]
    titre = ''
    try:
        titre = pack((m.get('pack') or {}).get('cle'))['titre']
    except Stop:
        pass
    return {'id': s['id'], 'version': s['version'], 'mode': 'automatique',
            'reason': 'Compétence fournie%s, mots-clés reconnus : %s' % (' (%s)' % titre if titre else '', ', '.join(vus[:5]))}


def revue_pour(desk, texte, droit, owner='cabinet'):
    """5.6.126 (lot WR) : compétence de REVUE d'un pack activé pour un document (« Relire ce contrat » sans playbook publié du cabinet) :
    ``(sélection, nom, instructions)`` ou ``None``. Seules les compétences dont l'action est la revue sont candidates."""
    from . import competences5632 as c
    try:
        lignes = [s for s in c.listing(desk, owner) if s['enabled'] and not s['missing'] and est_du_pack(s['id'])]
        lignes = [s for s in lignes if (json.loads(c._row(desk, s['id'], s['version'])['manifest']).get('mike') or {}).get('action') == 'revue']
        choix = choisir(desk, 'Relire ' + str(texte or ''), lignes, droit)
        if not choix:
            return None
        nom = c._row(desk, choix['id'], choix['version'])['name']
        return choix, nom, c.instructions_for(desk, [choix], budget=6000, query=str(texte or ''), phase='analyse')
    except (Stop, ValueError, TypeError, KeyError):
        return None


# ================================================================================================ revues tabulaires
def jeux_revue(desk):
    """Jeux de questions de la Revue issus des revues tabulaires ACTIVÉES : ``{jeu: (titre, ((id, libellé, consigne), ...))}``."""
    try:
        actives = {r['id'] for r in desk.db.execute('SELECT id FROM skill_state5632 WHERE enabled=1 AND id LIKE ?', ('builtin.mike.%',))}
    except Exception:   # noqa: BLE001 — registre pas encore créé : aucun jeu
        return {}
    out = {}
    for d in dossiers():
        m = _manifeste(d)
        if not m or m.get('id') not in actives or not m.get('revue'):
            continue
        try:
            colonnes = json.loads((RACINE / d / str(m['revue'])).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        questions, vus = [], set()
        for i, col in enumerate(colonnes[:MAX_COLONNES]):
            ident = 'c%02d' % i
            if ident in vus or not col.get('libelle') or not col.get('consigne'):
                continue
            vus.add(ident)
            questions.append((ident, str(col['libelle'])[:120], str(col['consigne'])[:1200]))
        if questions:
            out[PREFIXE_JEU + m['id'][len('builtin.mike.'):]] = (str(m.get('name') or m['id']), tuple(questions))
    return out


# ================================================================================================ page Compétences
def section_html(desk, role, formulaire):
    """Encart « Packs de compétences fournis » de la page Compétences ; ``formulaire(route, champs, bouton)`` est celui de la page."""
    from html import escape as e
    packs = etats(desk)
    if not packs:
        return ''
    src = index().get('source') or {}
    cartes = ''
    for p in packs:
        etat = ('toutes activées' if p['actives'] == p['total'] else '%d sur %d activée(s)' % (p['actives'], p['total'])) if p['actives'] else 'désactivé'
        bouton = ''
        if role in ROLES:
            actif = p['actives'] < p['total']
            bouton = formulaire('skills/pack', '<input type="hidden" name="pack" value="%s"><input type="hidden" name="on" value="%s">' % (
                e(p['cle'], quote=True), '1' if actif else '0'), 'Activer le pack' if actif else 'Désactiver le pack')
        droit = ('Droit : %s. ' % e(p['juridiction'])) if p.get('juridiction') else ''
        cartes += ('<article class="k5632-card k56126-pack" data-pack="%s" data-actives="%d"><h3>%s <small>%d compétence(s) · %s</small></h3>'
                   '<p>%s</p><p class="f5632-hint">%sÉditeur : %s · licence %s · titre d’origine « %s »%s</p>%s</article>') % (
            e(p['cle'], quote=True), p['actives'], e(p['titre']), p['total'], etat, e(p['description']), droit, e(p['editeur']),
            e(p['licence']), e(p['titre_origine']), ' · proposé à l’activation' if p.get('suggere') else '', bouton)
    return ('<section class="k56126-packs"><h2>Packs de compétences fournis</h2><p class="f5632-hint">Compétences de MikeOSS (logiciel '
            'libre, licence MIT, révision %s), textes d’origine conservés, titres en français. Activer un pack approuve chacune de ses '
            'compétences (version épinglée) ; ses revues tabulaires s’ajoutent aux questions de la Revue des dossiers. Une compétence d’un autre '
            'droit n’est jamais proposée pour un dossier français.</p><div class="k5632-grid">%s</div></section>') % (
        e(str(src.get('revision') or '')[:12]), cartes)

"""5.6.124 (lot 8) : « Quelle IA a travaillé ? » et « Relancer avec une autre IA » sur toute instruction et toute mission.

Ce qui est dit, sans détail technique : le modèle réellement utilisé à chaque étape (journal ``trace_calls480``, écrit à chaque appel),
la connexion (locale ou externe), le mode de confidentialité en vigueur, la pseudonymisation appliquée, le niveau d'effort et la raison du
choix (choix automatique, IA fixée par l'administrateur, IA choisie par l'utilisateur, repli). Rien n'est déduit d'un nom de modèle.

La relance repart de la MÊME consigne et des MÊMES pièces dans une NOUVELLE mission : l'ancien résultat est gardé tel quel pour comparer
(aucun écrasement). Les modèles proposés sont ceux réellement connectés et permis pour ce dossier (``forcages56119.modeles`` : local strict
ou dossier confidentiel, mêmes règles qu'à l'envoi) ; jamais une liste figée de noms. Le choix est revalidé à l'envoi (``forcages56119.valider``).
"""
import json
import secrets
import sqlite3
from pathlib import Path

from .common import Stop

# niveaux d'effort proposés selon le fournisseur (paramètre propre à chacun) : Claude et ChatGPT reçoivent un effort ; un modèle local reçoit
# la réflexion approfondie (« Réfléchir », 5.6.122) ; les autres n'ont pas de réglage (aucun choix proposé)
EFFORTS = {'moyen': 'Moyen', 'eleve': 'Élevé'}
EFFORT_FOURNISSEUR = {'moyen': 'medium', 'eleve': 'high'}
TYPES_EFFORT = ('anthropic', 'chatgpt')
TYPES_REFLEXION = ('ollama', 'openai_local')
LIBELLE_REFLEXION = {'moyen': 'Normal', 'eleve': 'Réflexion approfondie (plus lent)'}
KINDS_RELANCABLES = ('question', 'document', 'mail')
INTENTIONS = ('question', 'analysis', 'document', 'mail')

MESSAGES = {
    'relance124_non_disponible': 'Cette demande ne peut pas être relancée d’ici : relancez-la depuis sa carte d’origine.',
    'relance124_mission_active': 'La préparation est encore en cours : attendez son résultat avant de relancer.',
    'relance124_modele_requis': 'Choisissez l’IA à utiliser pour la relance.',
    'relance124_effort_invalide': 'Ce niveau d’effort n’est pas disponible pour l’IA choisie.',
}


def message(code):
    return MESSAGES.get(code, code)


def _etat_dir(desk):
    return str((getattr(desk, 'c', None) or {}).get('state_dir') or '')


def _lignes_trace(state_dir, job_id):
    if not state_dir or not job_id:
        return []
    path = Path(state_dir) / 'desk.sqlite3'
    if not path.is_file():
        return []
    try:
        db = sqlite3.connect('file:%s?mode=ro' % path.as_posix(), uri=True, timeout=5)
        try:
            return db.execute('SELECT stage,purpose,provider,model,external,notes,status FROM trace_calls480 WHERE job_id=? ORDER BY id LIMIT 80',
                              (str(job_id),)).fetchall()
        finally:
            db.close()
    except sqlite3.Error:   # journal absent (aucun appel) : rien à dire
        return []


def _lignes_traces(state_dir, job_ids):
    """Appels de plusieurs travaux en UNE lecture (mission complexe relue souvent : jamais une ouverture de base par sous-tâche)."""
    ids = [str(j) for j in job_ids if j][:200]
    out = {j: [] for j in ids}
    if not state_dir or not ids:
        return out
    path = Path(state_dir) / 'desk.sqlite3'
    if not path.is_file():
        return out
    try:
        db = sqlite3.connect('file:%s?mode=ro' % path.as_posix(), uri=True, timeout=5)
        try:
            rows = db.execute('SELECT job_id,stage,purpose,provider,model,external,notes,status FROM trace_calls480 WHERE job_id IN (%s) ORDER BY id LIMIT 2000'
                              % ','.join('?' * len(ids)), ids).fetchall()
        finally:
            db.close()
    except sqlite3.Error:
        return out
    for row in rows:
        if len(out.get(str(row[0]), ())) < 80:
            out.setdefault(str(row[0]), []).append(tuple(row[1:]))
    return out


def _libelle_fonction(purpose, stage):
    try:
        from .ai_gateway import PURPOSES
        if purpose in PURPOSES:
            return str(PURPOSES[purpose][0])
    except Exception:   # noqa: BLE001 — le libellé brut suffit
        pass
    texte = str(purpose or stage or 'Étape').replace('_', ' ').strip()
    return texte[:1].upper() + texte[1:]


def _libelle_connexion(desk, pid, memo=None):
    if memo is not None and pid in memo:
        return memo[pid]
    v = _libelle_connexion_brut(desk, pid)
    if memo is not None:
        memo[pid] = v
    return v


def _libelle_connexion_brut(desk, pid):
    try:
        from .ai_gateway import provider_registry
        from .forcages56119 import libelle_connexion
        return libelle_connexion(pid, provider_registry(desk.c).get(pid))
    except Exception:   # noqa: BLE001
        return str(pid or '')


def etapes(desk, job_id, lignes=None, memo=None):
    """Une ligne par étape (appels consécutifs identiques regroupés) : ``{fonction, connexion, modele, acces, appels, erreurs}``.
    ``job_id`` : un travail, ou une liste de travaux (sous-tâches d'une mission complexe, dans l'ordre) ; ``lignes`` : appels déjà lus."""
    out = []
    if lignes is None:
        lu = _lignes_traces(_etat_dir(desk), job_id if isinstance(job_id, (list, tuple)) else [job_id])
        lignes = [x for j in (job_id if isinstance(job_id, (list, tuple)) else [job_id]) for x in lu.get(str(j), [])]
    memo = {} if memo is None else memo
    for stage, purpose, provider, model, external, _notes, status in lignes:
        ligne = {'fonction': _libelle_fonction(purpose, stage), 'connexion': _libelle_connexion(desk, provider, memo), 'modele': str(model or ''),
                 'acces': 'externe' if external else 'locale'}
        if out and all(out[-1][k] == ligne[k] for k in ligne):
            out[-1]['appels'] += 1
            out[-1]['erreurs'] += 1 if status != 'ok' else 0
            continue
        ligne.update(appels=1, erreurs=1 if status != 'ok' else 0)
        out.append(ligne)
    return out


def _raison(desk, job_id, forcages):
    """Raison du choix, dans l'ordre : choix de l'utilisateur, IA fixée par l'administrateur, décision du routage, mode général."""
    if forcages and forcages.get('modele'):
        return 'IA choisie par l’utilisateur pour cette demande.'
    fixee = False
    for _stage, _purpose, _provider, _model, _external, notes, _status in _lignes_trace(_etat_dir(desk), job_id):
        try:
            n = json.loads(notes or '{}')
        except ValueError:
            continue
        c = n.get('choix56109') if isinstance(n.get('choix56109'), dict) else None
        if c and c.get('applique'):
            fixee = True
    if fixee:
        return 'IA fixée par l’administrateur pour cette fonction (Paramètres › Intelligence artificielle).'
    try:
        from .routage5682 import for_job
        d = for_job(_etat_dir(desk), job_id)
    except Exception:   # noqa: BLE001
        d = None
    if d and d.get('raison'):
        return 'Choix automatique : %s' % d['raison']
    return 'Choix automatique selon la fonction et le mode de confidentialité du cabinet.'


def _effort(desk, job_id, forcages):
    if forcages and forcages.get('effort') in EFFORTS:
        return 'Effort demandé : %s.' % EFFORTS[forcages['effort']].lower()
    if forcages and forcages.get('reflexion'):
        return 'Réflexion approfondie demandée.'
    try:
        from .routage5682 import for_job
        d = for_job(_etat_dir(desk), job_id)
    except Exception:   # noqa: BLE001
        d = None
    if d and d.get('effort') and d['effort'] != 'non réglable':
        return 'Effort : %s (choix automatique).' % d['effort']
    return 'Effort normal (aucun réglage particulier).'


def confidentialite(desk):
    """Mode de confidentialité et mode de l'IA en vigueur, en une phrase chacun."""
    lignes = []
    try:
        from .data_policy5689 import LIBELLES_MODE, charger
        mode = charger(_etat_dir(desk))['mode']
        lignes.append(str(LIBELLES_MODE.get(mode, mode)))
    except Exception:   # noqa: BLE001 — politique illisible : rien d'affirmé
        pass
    try:
        from .politique5682 import LABELS, current
        regle = current(desk.c)
        if regle and regle.get('mode') in LABELS:
            lignes.append('IA : ' + LABELS[regle['mode']])
    except Exception:   # noqa: BLE001
        pass
    return ' · '.join(lignes) or 'Mode de confidentialité non lu.'


def pour_mission(desk, mission):
    """Bloc « Quelle IA a travaillé ? » d'une mission (``missions567.get``) ; ``None`` tant qu'aucun appel au modèle n'a eu lieu."""
    job_id = str(mission.get('job_id') or '')
    if not job_id:
        return None
    from . import forcages56119
    return pour_travaux(desk, job_id, forcages56119.lire_mission(desk, mission.get('id'), tous=True))


def pour_taches(desk, job_ids):
    """Mission complexe : ``(bloc de la mission entière, {travail: bloc})`` en UNE lecture du journal ; confidentialité, effort et raison
    lus une fois (ceux du dernier travail) pour tous les blocs."""
    ids = [str(j) for j in job_ids if j]
    if not ids:
        return None, {}
    lu = _lignes_traces(_etat_dir(desk), ids)
    memo, communs = {}, {}
    tous = [x for j in ids for x in lu.get(j, [])]
    if not tous:
        return None, {}
    communs = {'confidentialite': confidentialite(desk), 'effort': _effort(desk, ids[-1], None), 'raison': _raison(desk, ids[-1], None)}
    par = {}
    for j in ids:
        if lu.get(j):
            par[j] = pour_travaux(desk, j, None, etapes(desk, j, lu[j], memo), communs)
    return pour_travaux(desk, ids, None, etapes(desk, ids, tous, memo), communs), par


def pour_travaux(desk, job_id, f=None, lignes=None, communs=None):
    """Même bloc pour un travail ou une liste de travaux (mission complexe : toutes ses sous-tâches, ou une seule)."""
    lignes = etapes(desk, job_id) if lignes is None else lignes
    if not lignes:
        return None
    job_id = job_id[-1] if isinstance(job_id, (list, tuple)) else job_id
    communs = communs or {}
    externes = any(x['acces'] == 'externe' for x in lignes)
    locales = any(x['acces'] == 'locale' for x in lignes)
    modeles = []
    for x in lignes:
        nom = '%s (%s)' % (x['modele'] or x['connexion'], 'locale' if x['acces'] == 'locale' else 'externe')
        if nom not in modeles:
            modeles.append(nom)
    return {
        'titre': 'Quelle IA a travaillé ?', 'modeles': modeles,
        'resume': 'Modèle%s utilisé%s : %s.' % ('s' if len(modeles) > 1 else '', 's' if len(modeles) > 1 else '', ', '.join(modeles)),
        'connexion': 'Locale et externe' if externes and locales else ('Externe' if externes else 'Locale (rien n’est sorti du cabinet)'),
        'confidentialite': communs.get('confidentialite') or confidentialite(desk),
        'pseudonymisation': ('Appliquée aux envois externes : noms, montants, IBAN et autres identifiants remplacés par des marqueurs.'
                             if externes else 'Sans objet : aucun envoi hors du cabinet.'),
        'effort': communs.get('effort') or _effort(desk, job_id, f),
        'raison': communs.get('raison') or _raison(desk, job_id, f),
        'etapes': [{'texte': '%s : %s%s · %s%s' % (x['fonction'], x['connexion'] + ' · ' if x['connexion'] and x['connexion'] != x['modele'] else '',
                                                   x['modele'] or '—', x['acces'], ' · %d appels' % x['appels'] if x['appels'] > 1 else '')}
                   for x in lignes],
    }


# ================================================================================================ relance
def efforts_pour(ptype):
    """Niveaux d'effort proposés pour un type de connexion (liste vide : pas de réglage chez ce fournisseur)."""
    if ptype in TYPES_EFFORT:
        return [{'code': k, 'libelle': v} for k, v in EFFORTS.items()]
    if ptype in TYPES_REFLEXION:
        return [{'code': k, 'libelle': v} for k, v in LIBELLE_REFLEXION.items()]
    return []


def _relancable(mission):
    plan = mission.get('plan') if isinstance(mission.get('plan'), dict) else {}
    return mission.get('kind') in KINDS_RELANCABLES and plan.get('intent') in INTENTIONS and bool(str(mission.get('instruction') or '').strip())


def options_relance(desk, owner, role, mission):
    """Modèles réellement connectés et permis pour le dossier de la mission, et efforts possibles pour chacun. Rien n'est écrit."""
    if not _relancable(mission):
        return {'possible': False, 'motif': message('relance124_non_disponible'), 'groupes': [], 'notes': []}
    from . import forcages56119
    opts = forcages56119.options(desk, owner, role, str(mission.get('matter') or ''))
    if not opts['actif']:
        return {'possible': False, 'motif': opts['message'], 'groupes': [], 'notes': []}
    groupes = []
    for g in opts['groupes']:
        groupes.append({'connexion': g['connexion'], 'libelle': g['libelle'], 'acces': g['acces'], 'efforts': efforts_pour(g.get('type')),
                        'modeles': [{'valeur': '%s|%s' % (g['connexion'], m['modele']), 'libelle': m['libelle'],
                                     'non_qualifie': bool(m.get('non_qualifie'))} for m in g['modeles']]})
    notes = list(opts['notes'])
    if opts['local_strict']:
        notes.append('Mode local strict : une IA externe choisie ici reçoit le texte pseudonymisé, avec confirmation au-dessus du niveau prévu.')
    if opts['dossier_confidentiel']:
        notes.append('Dossier confidentiel : seules les IA locales sont proposées.')
    return {'possible': bool(groupes), 'motif': '' if groupes else 'Aucune autre IA n’est connectée pour le moment.', 'groupes': groupes, 'notes': notes}


def _donnees_relance(mission, modele, effort):
    ctx = mission.get('context') if isinstance(mission.get('context'), dict) else {}
    plan = mission.get('plan') if isinstance(mission.get('plan'), dict) else {}
    forcages = {'modele': modele, 'portee': 'demande'}
    if effort:
        forcages['effort'] = effort
    return {'request_key': 'relance124-' + secrets.token_hex(12), 'instruction': str(mission.get('instruction') or ''),
            'matter': str(mission.get('matter') or ''), 'intent': plan.get('intent') or 'auto',
            **({'analysis_only': True} if plan.get('intent') == 'analysis' else {}),
            'autonomy': plan.get('autonomy') if plan.get('autonomy') in ('prepare', 'suggest') else 'prepare',
            'attachments': list(ctx.get('attachments') or []), 'channel': 'text', 'due': str(ctx.get('due') or ''),
            'context': {'page': str(ctx.get('page') or '/'), 'selected_documents': list(ctx.get('selected_documents') or []),
                        'mail_key': str(ctx.get('mail_key') or '')},
            'forcages': forcages}


def relancer(desk, mission, data, owner, role, admin=False):
    """Nouvelle mission : même consigne, mêmes pièces, IA et effort choisis ; l'ancienne reste telle quelle. Rend la nouvelle mission."""
    from . import missions567
    if not _relancable(mission):
        raise Stop('relance124_non_disponible')
    if mission.get('state') in missions567.ACTIVE:
        raise Stop('relance124_mission_active')
    modele = str(data.get('modele') or '').strip()
    if not modele or '|' not in modele:
        raise Stop('relance124_modele_requis')
    effort = str(data.get('effort') or '').strip()
    if effort:
        from .ai_gateway import provider_registry
        prov = provider_registry(desk.c).get(modele.partition('|')[0]) or {}
        if effort not in {x['code'] for x in efforts_pour(str(prov.get('type') or 'ollama'))}:
            raise Stop('relance124_effort_invalide')
    nouvelle = missions567.create(desk, _donnees_relance(mission, modele, effort), owner, role)
    nid = str(nouvelle.get('id') or '')
    if nid and nid != mission.get('id'):
        missions567._event(desk, mission['id'], 'relancee124', {'mission': nid, 'modele': modele, 'effort': effort})
        missions567._event(desk, nid, 'relance_de124', {'mission': mission['id']})
        nouvelle = missions567.get(desk, nid, owner, admin)
    return nouvelle


def liens(desk, mission_id):
    """Relances de cette mission et mission d'origine (événements ``relancee124`` / ``relance_de124``), pour comparer les résultats."""
    out = {'relance_de': '', 'relances': []}
    try:
        rows = desk.db.execute("SELECT kind,detail FROM mission_events_v567 WHERE mission=? AND kind IN ('relancee124','relance_de124') ORDER BY id",
                               (str(mission_id),)).fetchall()
    except sqlite3.Error:
        return out
    for kind, detail in rows:
        try:
            d = json.loads(detail or '{}')
        except ValueError:
            continue
        if kind == 'relance_de124':
            out['relance_de'] = str(d.get('mission') or '')
        elif d.get('mission'):
            out['relances'].append(str(d['mission']))
    return out


def pour_comparer(mission):
    """Résultat d'origine, réduit à ce qui se compare : état, IA, texte (ou message et emplacement)."""
    r = mission.get('result') if isinstance(mission.get('result'), dict) else {}
    q = mission.get('quelle_ia124') or {}
    return {'id': mission.get('id'), 'etat': mission.get('label') or '', 'ia': q.get('resume') or '',
            'texte': str(r.get('text') or r.get('message') or '')[:6000], 'emplacement': str(r.get('location') or ''),
            'ouvrir': str(r.get('open_url') or '')}

"""5.6.122 (lot CJ3) : routage commun branché (cahier 5.6.122, § 37 et § 42 « Branchement de l'application »).

Un seul plan, construit côté serveur par ``routage56122.prepare``, décide de la compétence, de la trame et des sources d'un travail, à sa
création puis à sa reprise, avec un accès au dossier vérifié, la pause de l'IA et la politique des données lues côté serveur. Les parcours
raccordés (``redaction56121`` : rédaction directe ; ``prise_en_charge56121`` : « Relire ce contrat » ; ``assistant56121`` : plan d'outils)
n'opèrent ensuite AUCUN deuxième choix automatique de compétence ou de source : la méthode transmise au modèle est celle du plan
(``imposer``), la compétence du cabinet restant prioritaire (``routage56122.skill_cabinet`` : méthode privée de l'avocat, jamais copiée
dans le logiciel).

**Périmètre** : le routage ne s'applique que si ``routage56122.classify`` reconnaît la nature du travail (une dizaine de natures d'actes) ET
qu'un dossier est désigné ; sinon ``plan_travail`` rend ``None`` et le parcours garde strictement son comportement antérieur (l'usage
courant n'est jamais bloqué). Tâche reconnue mais plan à préciser : la question (raison et points à vérifier) est affichée au lieu
d'appeler le modèle ; seules les opérations indépendantes du modèle restent permises.

**Trace sans texte client** (``routage56122_journal``) : parcours, moment, travail (identifiant interne), dossier, droit, tâche, statut,
raison (texte fixe du routeur), compétence (identifiant, préfixe « cabinet: » pour la méthode du cabinet), trame (identifiant), empreinte
des informations utilisées (``preview_hash``) et empreinte SHA-256 de l'instruction ; jamais l'instruction ni le texte de la méthode.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json

from .common import Stop

PARCOURS = ('redaction', 'prise_en_charge', 'assistant')
MOMENTS = ('creation', 'reprise')
SCHEMA = ('CREATE TABLE IF NOT EXISTS routage56122_journal(id INTEGER PRIMARY KEY AUTOINCREMENT, parcours TEXT NOT NULL, moment TEXT NOT NULL, '
          "travail TEXT NOT NULL DEFAULT '', dossier TEXT NOT NULL DEFAULT '', code TEXT NOT NULL DEFAULT '', tache TEXT NOT NULL DEFAULT '', "
          "statut TEXT NOT NULL, raison TEXT NOT NULL DEFAULT '', competence TEXT NOT NULL DEFAULT '', trame TEXT NOT NULL DEFAULT '', "
          "preview_hash TEXT NOT NULL DEFAULT '', empreinte TEXT NOT NULL DEFAULT '', le TEXT NOT NULL)")
# export de réversibilité : la trace (sans texte client) suit son dossier
EXPORT = (('gouvernance', 'routage_des_travaux', 'routage56122_journal', 'desk.sqlite3', 'dossier'),)
EXPORT_EXCLUES = ()
RETENU = 'projet_a_relire'
MESSAGES = {
    'routage_a_preciser': 'À préciser avant de lancer ce travail.',
    'ia_en_pause': 'L’IA est en pause : ce travail reprendra quand elle sera relancée.',
}
INTRO = 'À préciser avant de lancer ce travail : '
POINTS = 'Points à vérifier : '


class APreciser(Stop):
    """Plan à préciser : ``question`` (texte affiché à l'avocat) et ``routage`` (résumé sans texte client)."""

    def __init__(self, routage):
        super().__init__('routage_a_preciser')
        self.question = routage.get('question') or MESSAGES['routage_a_preciser']
        self.routage = resume(routage)


def _iso():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def empreinte(texte):
    return hashlib.sha256(str(texte or '').encode('utf-8')).hexdigest()


def tache_reconnue(instruction):
    """Nature d'acte reconnue par le routeur (``''`` : non reconnue, le routage ne s'applique pas)."""
    from . import routage56122 as R
    try:
        return R.classify(str(instruction or '')) or ''
    except Exception:   # noqa: BLE001 — classification impossible : comportement antérieur
        return ''


def acces(acteur):
    """Contrôle d'accès passé à ``prepare`` : dossier existant et visible pour cet acteur (registre relu à chaque appel)."""
    def verifier(desk, matter):
        try:
            from .acces5697 import acteur_de, peut_lire_dossier
            from .common import load_matters
            if not peut_lire_dossier(desk, acteur_de(acteur), matter):
                return False
            return any(str(m.get('id')) == str(matter) for m in load_matters(desk.c))
        except Exception:   # noqa: BLE001 — registre illisible : accès refusé
            return False
    return verifier


def reglages(desk):
    """Réglages d'autorité lus côté serveur : pause de l'IA (pause manuelle, plage horaire), politique des données. Aucun connecteur réseau
    n'est qualifié pour le routage dans cette version (``connected=False``) ; le modèle reste local (le choix final du fournisseur se fait
    plus tard, sur catalogue qualifié)."""
    state_dir = (getattr(desk, 'c', None) or {}).get('state_dir')
    try:
        from .arret5643 import reason_to_stop
        paused = bool(reason_to_stop(state_dir, job={}))
    except Exception:   # noqa: BLE001 — état illisible : prudence, aucun modèle
        paused = True
    try:
        from .data_policy5689 import charger
        strict = str((charger(state_dir) or {}).get('mode') or '') == 'local_strict'
    except Exception:   # noqa: BLE001 — politique illisible : mode strict
        strict = True
    return {'paused': paused, 'strict': strict, 'connected': False, 'model_policy': 'local'}


def _schema(desk):
    desk.db.execute(SCHEMA)


def journaliser(desk, parcours, moment, travail, dossier, r):
    """Trace sans texte client. Une panne d'écriture n'empêche jamais le travail."""
    try:
        _schema(desk)
        desk.db.execute('INSERT INTO routage56122_journal(parcours,moment,travail,dossier,code,tache,statut,raison,competence,trame,preview_hash,empreinte,le) '
                        'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)',
                        (parcours, moment, str(travail or '')[:80], str(dossier or '')[:120], '+'.join(r['droits']) if r.get('droits') else r.get('code', ''),
                         r.get('tache', ''), r.get('statut', ''),
                         str(r.get('raison') or '')[:300], r.get('competence_id', ''), r.get('trame_id', ''), r.get('preview_hash', ''), r.get('empreinte', ''),
                         _iso()))
        desk.db.commit()
    except Exception:   # noqa: BLE001
        pass


def _question(raison, points):
    raison = str(raison or '').strip()
    if raison and not raison.endswith(('.', '?', '!')):
        raison += '.'
    texte = INTRO + (raison or MESSAGES['routage_a_preciser'])
    if points:
        texte += ' ' + POINTS + ' ; '.join(points) + '.'
    return texte


def plan_travail(desk, acteur, parcours, matter, instruction, moment='creation', travail='', tache=''):
    """Plan du routage commun pour un travail, ou ``None`` si le routage ne s'applique pas (nature non reconnue ou aucun dossier).

    Rend un dict : ``statut`` (``projet_a_relire`` : plan retenu ; ``manuel`` : aucun modèle, IA en pause ; autre : à préciser),
    ``tache``, ``code``, ``raison``, ``question`` et ``points`` (plan à préciser), ``competence`` / ``trame`` / ``connaissances`` (textes du
    plan retenu, jamais journalisés), leurs identifiants, ``sources`` et ``providers`` admis, ``preview_hash`` et ``empreinte``."""
    from . import routage56122 as R
    matter = str(matter or '').strip()
    instruction = str(instruction or '').strip()
    reconnue = tache or tache_reconnue(instruction)
    if not matter or not instruction or not reconnue:
        return None
    r = {'parcours': parcours, 'tache': reconnue, 'empreinte': empreinte(instruction), 'code': '', 'statut': '', 'raison': '', 'question': '',
         'points': [], 'competence': '', 'competence_id': '', 'trame': '', 'trame_id': '', 'connaissances': '', 'sources': [], 'providers': [],
         'preview_hash': ''}
    try:
        x = R.prepare(desk, matter, instruction, access=acces(acteur), **reglages(desk))
    except Exception:   # noqa: BLE001 — routeur en panne : rien n'est choisi à sa place, la question est posée
        x = R.block('Impossible de vérifier le plan de ce travail')
    r.update(statut=str(x.get('status') or 'a_preciser'), raison=str(x.get('reason') or ''), code=str(x.get('code') or ''))
    if x.get('task'):
        r['tache'] = x['task']
    code = r['code']
    if not code:
        try:
            from .juridiction56120 import droit
            code = droit(desk, matter)
        except Exception:   # noqa: BLE001
            code = ''
    if r['statut'] in (RETENU, 'manuel') and x.get('preview'):
        p = x['preview']
        tache_cat = (R.catalogue().get(r['code']) or {}).get('tasks', {}).get(r['tache']) or {}
        ident = (x.get('skills') or [''])[0]
        cabinet = bool(tache_cat.get('skill_cabinet')) and p.get('skill') != tache_cat.get('skill')
        r.update(competence=str(p.get('skill') or ''), competence_id=('cabinet:' + str(tache_cat.get('skill_cabinet'))) if cabinet else ident,
                 trame=str(p.get('template') or ''), trame_id=(x.get('templates') or [''])[0], connaissances=str(p.get('knowledge') or ''),
                 sources=[str(s.get('nom') or '') for s in x.get('sources') or [] if isinstance(s, dict)], providers=list(x.get('providers') or []),
                 preview_hash=str(x.get('preview_hash') or ''), points=list(x.get('checks') or []), version=x.get('version'))
        if r['statut'] == 'manuel':
            r['question'] = MESSAGES['ia_en_pause']
        if x.get('analyses'):   # 5.6.122 (lot DM, DM3) : une analyse par droit, puis une synthèse
            r['droits'] = [a['code'] for a in x['analyses']]
            r['analyses'] = [{'code': a['code'], 'competence': str(a['preview'].get('skill') or ''), 'trame': str(a['preview'].get('template') or ''),
                              'trame_id': (a.get('templates') or [''])[0], 'connaissances': str(a['preview'].get('knowledge') or ''),
                              'sources': [str(z.get('nom') or '') for z in a.get('sources') or [] if isinstance(z, dict)]} for a in x['analyses']]
            r['synthese'] = x.get('synthese') or {}
            vus = list(r['sources'])
            for a in r['analyses'][1:]:
                vus += [z for z in a['sources'] if z not in vus]
            vus += [str(z.get('nom') or '') for z in r['synthese'].get('sources_communes') or [] if str(z.get('nom') or '') not in vus]
            r['sources'] = vus
        if r['tache'] in TEXTES_DATES:   # 5.6.122 (lot CJ4) : textes à la date utile et liste unique des points (cahier § 38)
            _textes_dates(desk, r, instruction)
    else:
        if r['statut'] in (RETENU, 'manuel'):   # plan sans aperçu vérifié : jamais retenu
            r['statut'], r['raison'] = 'a_preciser', 'Trame manquante ou écartée'
        r['points'] = R.points(code, r['tache'])
        r['question'] = _question(r['raison'], r['points'])
    journaliser(desk, parcours, moment, travail, matter, r)
    return r


TEXTES_DATES = ('expertise', 'received')


def _textes_dates(desk, r, instruction):
    """Date utile (écrite dans la demande, sinon aujourd'hui au fuseau du cabinet), source de contrôle des versions (OpenLegi seulement
    s'il est retenu par le routage, donc qualifié), et, pour l'assignation en référé-expertise, liste UNIQUE des points à vérifier."""
    from . import textes_dates56122 as T
    jour = T.date_de_la_demande(instruction)
    explicite = jour is not None
    if jour is None:
        from datetime import datetime
        try:
            from .juridiction56120 import zone
            jour = datetime.now(zone(desk)).date()
        except Exception:   # noqa: BLE001
            jour = datetime.now().date()
    r['date_utile'] = jour.isoformat()
    r['verification'] = 'openlegi' if 'openlegi' in (r.get('providers') or []) else 'manuelle'
    if r['tache'] == 'expertise':
        r['points'] = T.liste_unique(r.get('points'), T.controles(jour, r['verification'], explicite))


def retenu(r):
    return bool(r) and r.get('statut') == RETENU


def resume(r):
    """Résumé public du plan (aucun texte de méthode, de trame ni d'instruction)."""
    if not r:
        return None
    out = {k: r.get(k) for k in ('statut', 'tache', 'code', 'raison', 'question', 'points', 'competence_id', 'trame_id', 'sources', 'preview_hash', 'date_utile', 'verification')}
    if r.get('droits'):   # 5.6.122 (lot DM)
        out['droits'] = list(r['droits'])
        out['trames'] = [a.get('trame_id') for a in r.get('analyses') or []]
    return out


def methode(r):
    """Bloc de méthode transmis au modèle pour un plan retenu : compétence (celle du cabinet d'abord), points de méthode, trame."""
    if not retenu(r):
        return ''
    nom = r['competence_id'].split(':', 1)[-1] or r['tache']
    morceaux = ['COMPÉTENCE « %s » (retenue par le routage commun du cabinet, droit %s)\n%s' % (nom, r['code'], r['competence'].strip())]
    if r.get('connaissances'):
        morceaux.append('Points de méthode :\n' + r['connaissances'].strip())
    if r.get('trame'):
        morceaux.append('Trame retenue « %s » : structure à suivre ; ce qui manque s’écrit [À COMPLÉTER : …].\n%s' % (r['trame_id'], r['trame'].strip()))
    if r.get('tache') in TEXTES_DATES and r.get('date_utile'):   # 5.6.122 (lot CJ4)
        from .textes_dates56122 import bloc_methode
        morceaux.append(bloc_methode(r['date_utile'], r.get('verification') or 'manuelle'))
    if len(r.get('analyses') or []) > 1:   # 5.6.122 (lot DM, DM3) : deux droits — une analyse par droit, puis la synthèse
        return methode_multi(r, morceaux)
    return '\n\n'.join(morceaux)


def methode_multi(r, communs):
    from .juridiction56120 import libelle
    blocs = ['PLUSIEURS DROITS APPLICABLES (%s). Faites une analyse DISTINCTE pour chaque droit, avec ses seules sources et sa trame ; ne '
             'transposez aucune règle d’un droit à l’autre. Terminez par une SYNTHÈSE.' % ' et '.join(libelle(c) for c in r['droits'])]
    for i, a in enumerate(r['analyses'], 1):
        bloc = ['ANALYSE %d — %s' % (i, libelle(a['code']))]
        if i == 1:
            bloc.append(communs[0])
        elif a.get('competence'):
            bloc.append('COMPÉTENCE (droit %s)\n%s' % (a['code'], a['competence'].strip()))
        if a.get('connaissances') and i > 1:
            bloc.append('Points de méthode :\n' + a['connaissances'].strip())
        if i == 1:
            bloc.extend(communs[1:])
        elif a.get('trame'):
            bloc.append('Trame retenue « %s » :\n%s' % (a['trame_id'], a['trame'].strip()))
        if a.get('sources'):
            bloc.append('Sources de ce droit : ' + ', '.join(a['sources']))
        blocs.append('\n\n'.join(bloc))
    sy = r.get('synthese') or {}
    lignes = ['SYNTHÈSE — distinguez, point par point, ce qui relève de chaque droit, puis signalez les points de conflit :']
    lignes += ['- ' + p.split(' : ', 1)[-1] for p in sy.get('points') or [] if p.startswith('conflit')]
    lignes.append('- langue des actes et traductions')
    if sy.get('sources_communes'):
        lignes.append('Sources communes (Union européenne) : ' + ', '.join(z['nom'] for z in sy['sources_communes']))
    lignes.append('Une question que les pièces ne tranchent pas reste [À COMPLÉTER : …] ; ne choisissez pas un droit à la place de l’avocat.')
    blocs.append('\n'.join(lignes))
    return '\n\n'.join(blocs)


@contextmanager
def imposer(r):
    """La méthode du plan remplace toute sélection automatique de compétences pour les appels faits dans ce bloc (fil courant)."""
    from . import competences5632 as C
    ctx = C._ctx
    avant = (getattr(ctx, 'selection', []), getattr(ctx, 'text', ''), getattr(ctx, 'plan', None))
    ctx.selection, ctx.text, ctx.plan = [], methode(r), None
    try:
        yield
    finally:
        ctx.selection, ctx.text, ctx.plan = avant


@contextmanager
def sans_extensions(modele):
    """Les extensions historiques rattachées à la fonction (``skill_instructions``) ne s'ajoutent pas à la méthode du plan."""
    cfg = getattr(modele, 'cfg', None)
    if not isinstance(cfg, dict):
        yield
        return
    avant = cfg.get('skill_instructions', None)
    cfg['skill_instructions'] = ''
    try:
        yield
    finally:
        if avant is None:
            cfg.pop('skill_instructions', None)
        else:
            cfg['skill_instructions'] = avant


def appeler(desk, etape, systeme, charge, matter, r, modele=None, purpose='legal_analysis', max_tokens=4000, schema=None, owner='cabinet',
            role='avocat', budget='', temperature=0, labels=('dossier',)):
    """Même ordre que ``chaine5689.appeler`` (autorité, pause, politique des données, appel, relecture), mais la méthode transmise est celle
    du plan retenu, sans nouvelle sélection (``competences5632.pour_etape`` n'est pas appelé). Plan non retenu : ``APreciser``."""
    if not retenu(r):
        if r and r.get('statut') == 'manuel':
            raise Stop('ia_en_pause')
        raise APreciser(r or {})
    from . import chaine5689, data_policy5689 as dp, missions567, pause5629
    missions567.check_authority(desk, {})
    pause5629.checkpoint(desk)
    modele = modele or chaine5689.modele_pour(desk, matter, purpose, budget)
    cible, local = chaine5689.destination(modele)
    dp.exiger(desk.c, 'llm', cible, finalite=etape, dossiers=(matter,) if matter else (), labels=labels if matter else (), acteur=owner, role=role,
              local=local, mission=str(budget or ''))
    messages = [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': json.dumps(charge, ensure_ascii=False)}]
    with imposer(r), sans_extensions(modele):
        reponse = modele.complete(messages, temperature=temperature, max_tokens=max_tokens, json_schema=schema)
    data = chaine5689.extraire_json(reponse)
    missions567.check_authority(desk, {})
    pause5629.checkpoint(desk)
    return data

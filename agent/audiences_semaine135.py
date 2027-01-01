"""5.6.135 : routine « Audiences de la semaine prochaine », livrée avec le logiciel (Aujourd'hui › Mes routines | Mes agents IA).

Chaque vendredi, sans question ni fenêtre : elle relit les agendas reliés, réunit la même audience écrite dans deux agendas et dit leurs différences, retrouve le dossier sans le deviner,
fait l'état des pièces par le programme, puis prépare avec l'IA les audiences qui se plaident. Une note Word « preparation-audience-AAAA-MM-JJ » est rangée dans chaque dossier, sans remplacer
aucun fichier ; une synthèse désigne chaque affaire par sa date, sa juridiction et son RG, jamais par un nom ni par un code d'accès lu dans l'agenda.

Rien n'est envoyé, déposé ni modifié dans un agenda. L'IA est celle du cabinet ; une IA externe garde ses règles habituelles (plafond de dépense, notes internes et confidences gardées ici)."""
from datetime import date, datetime, timedelta, timezone
import json
from pathlib import PurePosixPath
import re
import sqlite3

from .common import Stop, fold, load_matters
from .navigation133 import tr

TACHE, IDENT = 'audiences', 'r135-audiences'
TITRE, OBJECTIF = 'Audiences de la semaine prochaine', 'Chaque audience de la semaine à venir : état du dossier, note Word, ce qui manque'
CALENDRIER = {'freq': 'hebdomadaire', 'days': '5', 'time': '14:00'}
RATTRAPAGE = 60                                   # heures : poste éteint le vendredi, la routine passe encore le dimanche
POSEE = 'audiences135:posee'
SUIVI = 'audiences135:fait:'
NEUTRES = 'Préparation d’audience'
COURTES = ('mise_en_etat', 'delibere', 'renvoi')      # rien à plaider : état du dossier et diligences seulement
_SUR = re.compile(r'\b(?:audiences?|plaidoiries?|plaider|plaid\.?|comparution|referes?|mise en etat|mee|delibere|jex|juge de l.execution|bco|bureau de conciliation|orientation|deferement)\b')
_PEUT_ETRE = re.compile(r'\b(?:renvoi|conference|conciliation)\b')
_JURIDICTION = re.compile(r"\b(?:t\.?j|t\.?com|tae|tac|cph|t\.?a|caa|c\.?a|ca|tribunal|cour|conseil de prud.?hommes|prud.?hommes|chambre|president|juge)\b")
_PAS_UNE = re.compile(r'\A\s*(?:echeance|rappel|preparer|preparation|delai|tache|facture|rdv|rendez-vous|visio\w*)\b')
_CODE = re.compile(r'(?i)\b(?:digi)?codes?\b.{0,40}|\b(?:mot de passe|pin|interphone|acc[èe]s)\b.{0,40}')
_RG = re.compile(r'(?<![\d/])(\d{2}/\d{3,6})(?![\d/])')
_SIGLES = (('TJ', 'Tribunal judiciaire'), ('TAE', 'Tribunal des activités économiques'), ('T.COM', 'Tribunal de commerce'), ('TCOM', 'Tribunal de commerce'), ('CPH', 'Conseil de prud’hommes'),
           ('CAA', 'Cour administrative d’appel'), ('CA', 'Cour d’appel'), ('TA', 'Tribunal administratif'))
CONSIGNE = ('Prépare la note de travail interne pour l’audience du %s (%s%s). Elle aide l’avocat du cabinet à plaider : ce n’est ni un acte ni une lettre.\n'
            'Plan : 1. Où en est la procédure. 2. Faits et actes utiles, par date, avec leur pièce. 3. Nos demandes et nos moyens de droit, chacun avec sa pièce et son texte de loi. '
            '4. Position de l’autre partie et nos réponses. 5. Points faibles de notre dossier, sans les atténuer. 6. Questions probables du juge et réponses proposées. '
            '7. Décisions rendues depuis le %s sur les questions débattues : juridiction, date, numéro, apport, effet favorable ou défavorable ; s’il n’y en a pas dans les textes lus, écris-le. '
            '8. Ce qui manque pour être prêt.\n'
            'Sépare les faits de l’analyse. Associe chaque affirmation à sa pièce ou à son texte. Pour chaque point d’analyse, indique un niveau de confiance : élevé, moyen ou faible. '
            'Si deux pièces se contredisent, cite-les toutes deux. Le trajet et l’organisation matérielle sont hors sujet.')


# ------------------------------------------------------------------------------------------------ installation
def installer(desk):
    """Posée une seule fois, active, pour le cabinet. Supprimée ou mise en pause par l'avocat, elle ne revient pas."""
    from . import routines5652 as rt
    if desk.settings(POSEE, ''):
        return False
    return poser(desk, rt, IDENT, TITRE, OBJECTIF, TACHE, CALENDRIER, RATTRAPAGE, POSEE)


def poser(desk, rt, ident, titre, objectif, tache, calendrier, rattrapage, marque):
    now = rt._iso()
    desk.db.execute('INSERT OR IGNORE INTO routines5652(id,owner,scope,title,objective,task_type,schedule_json,timezone,catchup_hours,max_matters,enabled,version,permissions_json,active_since,'
                    'created_at,updated_at,updated_by) VALUES(?,?,?,?,?,?,?,?,?,20,1,1,?,?,?,?,?)',
                    (ident, 'cabinet', 'cabinet', titre, objectif, tache, json.dumps(rt.normalize_schedule(calendrier), sort_keys=True), str(rt.cabinet_tz(desk)), rattrapage,
                     json.dumps({'mode': 'preparation', 'effets_externes': False}), now, now, now, 'installation'))
    rt._log_version(desk, desk.db.execute('SELECT * FROM routines5652 WHERE id=?', (ident,)).fetchone(), 'installation', 'creation')
    desk.db.commit()
    desk.setting(marque, now)
    return True


# ------------------------------------------------------------------------------------------------ 1. agendas
def semaine(jour):
    """(lundi, lundi suivant) de la semaine qui suit ``jour``."""
    lundi = jour - timedelta(days=jour.weekday()) + timedelta(days=7)
    return lundi, lundi + timedelta(days=7)


def est_audience(titre):
    t = fold(titre)
    return not _PAS_UNE.match(t) and bool(_SUR.search(t) or _PEUT_ETRE.search(t) and (_JURIDICTION.search(t) or _RG.search(t)))


def genre_audience(titre, connu=''):
    from .audiences5688 import _type_from
    t = fold(titre)
    if re.search(r'\brenvoi\b', t):
        return 'renvoi'
    return connu if connu and connu != 'autre' else _type_from(titre) or 'autre'


def juridiction_lue(texte):
    from .entete5679 import _COURT, _SINGLE
    m = _COURT.search(texte) or _SINGLE.search(texte)
    if m:
        return ' '.join(m.group(0).split())[:80]
    for sigle, nom in _SIGLES:
        m = re.search(r'\b%s\b\.?(?:\s+(?:de\s+)?([A-ZÀ-Ý][\w’\'-]{2,25}))?' % re.escape(sigle), texte)
        if m:
            return nom + (' de ' + m.group(1).capitalize() if m.group(1) and fold(m.group(1)) not in ('chambre', 'audience', 'refere', 'plaidoirie', 'salle', 'jex') else '')
    return 'Juge de l’exécution' if re.search(r'\bJEX\b', texte) else ''


def relire_agendas(desk, comptes, debut, fin):
    """Actualise le cache des agendas en ligne, en lecture seule. Rend ([noms des agendas lus], [pannes dites])."""
    from . import workplan
    lus, pannes = {}, []
    if workplan._calendar_urls(desk):
        try:
            workplan.calendar_events(desk, debut.isoformat(), fin.isoformat())
        except Exception as ex:   # noqa: BLE001 — agenda injoignable : le dernier relevé sert, et la panne est dite
            pannes.append(tr('Agenda du cabinet non actualisé (%s) : dernier relevé utilisé.') % (str(ex).split(':')[0] or type(ex).__name__))
    from . import calendriers5697 as C
    for compte in comptes:
        try:
            sources = C.sources(desk, compte)
        except Exception as ex:   # noqa: BLE001
            pannes.append(tr('Agendas en ligne non lus (%s).') % type(ex).__name__)
            continue
        for s in sources:
            if s['id'] == 'en_ligne' or not s['lecture']:
                continue
            if s['id'] == 'local':
                lus['local:agenda'] = s['libelle']
                continue
            try:
                _, etat = C.lire_cible(desk, (compte, 'administrateur'), s['id'], debut, fin)
                if (etat or {}).get('erreur'):
                    pannes.append('%s : %s' % (s['libelle'], etat['erreur']))
            except Exception as ex:   # noqa: BLE001
                pannes.append('%s : %s' % (s['libelle'], str(ex).split(':')[0] or type(ex).__name__))
            lus['agenda5697:' + s['id']] = s['libelle']
    return lus, pannes


def _evenements(desk, debut, fin, noms, tz):
    """Audiences du cache, chacune avec son agenda. Le titre reste ici : il peut nommer un client."""
    ecartees = {}
    try:
        for r in desk.db.execute('SELECT * FROM audiences5688'):
            r = dict(r)
            for cle in (r['cal_key'], r['event_uid']):
                if cle:
                    ecartees[cle] = r
    except sqlite3.OperationalError:
        pass
    out = []
    for r in desk.db.execute('SELECT * FROM calendar_cache WHERE starts>=? AND starts<? ORDER BY starts', (debut.astimezone(timezone.utc).isoformat(), fin.astimezone(timezone.utc).isoformat())):
        r = dict(r)
        if r['calendar_url'].startswith('agenda5697:') and r['calendar_url'] not in noms:
            continue                                         # agenda personnel d'un autre compte
        fiche = ecartees.get('%s|%s' % (r['uid'], r['recurrence_id'])) or ecartees.get(r['uid']) or {}
        if fiche.get('statut') in ('ecartee', 'annulee') or not (est_audience(r['title']) or fiche):
            continue
        quand = datetime.fromisoformat(r['starts'].replace('Z', '+00:00')).astimezone(tz)
        texte = _CODE.sub(' ', '%s\n%s\n%s' % (r['title'], r['location'], r['description']))
        out.append({'uid': r['uid'], 'agenda': noms.get(r['calendar_url']) or tr('Agenda du cabinet'), 'quand': quand, 'titre': r['title'], 'texte': texte, 'dossier': fiche.get('matter') or r['matter'],
                    'rg': fiche.get('rg') or next(iter(_RG.findall('%s\n%s' % (r['title'], r['description']))), ''), 'genre': genre_audience(r['title'], fiche.get('type_audience') or ''),
                    'juridiction': fiche.get('juridiction') or juridiction_lue(texte), 'avocat': fiche.get('avocat_libre') or ''})
    return out


def _mots(titre):
    return {m for m in re.findall(r'[a-z0-9]{4,}', fold(titre)) if not _SUR.search(m) and m not in ('chambre', 'lyon', 'tribunal', 'cour', 'judiciaire')}


def _meme(a, b):
    if a['uid'] and a['uid'] == b['uid'] and a['quand'] == b['quand']:
        return True
    if a['agenda'] == b['agenda']:
        return False
    if a['rg'] and b['rg']:
        return a['rg'] == b['rg']
    if a['dossier'] and b['dossier']:
        return a['dossier'] == b['dossier'] and (a['genre'] == b['genre'] or a['quand'].date() == b['quand'].date())
    x, y = _mots(a['titre']), _mots(b['titre'])
    return a['quand'].date() == b['quand'].date() and (a['quand'] == b['quand'] and (not x or not y or bool(x & y)) or bool(x and y) and len(x & y) * 2 >= min(len(x), len(y)))


def reunir(evenements, debut, fin, agendas):
    """Une audience par affaire ; ``ecarts`` : ce qui diffère d'un agenda à l'autre. ``agendas`` : noms des agendas lus."""
    groupes = []
    for ev in evenements:
        g = next((g for g in groupes if any(_meme(ev, x) for x in g) and all(x['agenda'] != ev['agenda'] or x['uid'] == ev['uid'] for x in g)), None)
        groupes.append([ev]) if g is None else g.append(ev)
    out = []
    for g in groupes:
        dedans = [x for x in g if debut <= x['quand'] < fin]
        if not dedans:
            continue
        a = {**dedans[0], 'ecarts': []}
        for champ in ('rg', 'juridiction', 'dossier', 'avocat'):
            a[champ] = next((x[champ] for x in g if x[champ]), '')
        a['genre'] = next((x['genre'] for x in g if x['genre'] != 'autre'), a['genre'])
        a['texte'] = '\n'.join(x['texte'] for x in g)
        dates = {x['quand'].strftime('%d/%m/%Y %H:%M') for x in g}
        if len(dates) > 1:
            a['ecarts'].append(tr('Date ou heure différente : %s. À vérifier.') % ' ; '.join('%s (%s)' % (x['quand'].strftime('%d/%m/%Y %H:%M'), x['agenda']) for x in g))
        vus = {x['agenda'] for x in g}
        if len(agendas) > 1 and len(vus) == 1:
            a['ecarts'].append(tr('Présente dans un seul agenda : %s.') % next(iter(vus)))
        out.append(a)
    return sorted(out, key=lambda a: a['quand'])


# ------------------------------------------------------------------------------------------------ 2. dossier
def rg_connus(desk):
    """{dossier: {RG}} d'après la fiche du dossier et ses procédures."""
    out = {}
    for sql in ("SELECT id,rg FROM dossiers5697 WHERE rg<>''", "SELECT matter,rg FROM d51_procedures WHERE rg<>''"):
        try:
            for mid, rg in desk.db.execute(sql):
                out.setdefault(mid, set()).update(_RG.findall(rg or ''))
        except sqlite3.OperationalError:
            continue
    return out


def trouver_dossier(desk, a, dossiers):
    """Le dossier désigné par l'agenda, le RG ou l'intitulé ; '' s'il n'y en a pas un seul certain."""
    connus = {m['id'] for m in dossiers}
    if a['dossier'] in connus:
        return a['dossier']
    if a['rg']:
        ids = {m for m, rgs in rg_connus(desk).items() if a['rg'] in rgs} & connus
        if len(ids) == 1:
            return ids.pop()
    from .workplan import _matter_candidates
    trouves = [x for x in _matter_candidates(dossiers, a['texte']) if x in connus]
    return trouves[0] if len(trouves) == 1 else ''


def _adverses(nom):
    return bool(re.search(r'advers|recues?\b|en reponse de', fold(nom)))


def etat_du_dossier(desk, mid, jour):
    """Relevé du programme, sans IA : dernières écritures, bordereau comparé aux fichiers, pièces illisibles, tâches. ``manque`` : ce qu'il faut pour être prêt."""
    from .audience5613 import sheet
    from .pieces520 import compare_adverse
    from .pieces56117 import dates_du_texte, lire_bordereau
    from .synthese5632 import inventory
    lignes, manque = [], []
    fiche = sheet(desk, mid)
    pieces = inventory(desk, mid)
    textes = {p['path']: p['text'] for p in pieces}

    def depuis(c):
        return next(iter(dates_du_texte(c['name'])), '') or str(c['modified'])[:10]
    for c in fiche['conclusions']:
        if c['side'] == 'à qualifier':
            c['side'] = 'adverse' if _adverses(c['name']) else 'présumées nôtres'
    nos = next((c for c in fiche['conclusions'] if c['side'] in ('nôtres', 'présumées nôtres')), None)
    eux = next((c for c in fiche['conclusions'] if c['side'] == 'adverse'), None)
    lignes.append(tr('%d pièce(s) dans le dossier.') % len(pieces))
    if nos:
        lignes.append(tr('Nos dernières conclusions : %s (%s)%s.') % (nos['name'], _jour(depuis(nos)), '' if nos['side'] == 'nôtres' else tr(', d’après le nom du fichier : à confirmer')))
    else:
        manque.append(tr('Aucune de nos conclusions n’a été trouvée dans le dossier.'))
    if eux:
        lignes.append(tr('Dernières conclusions de l’autre partie : %s (%s).') % (eux['name'], _jour(depuis(eux))))
    else:
        manque.append(tr('Aucunes conclusions de l’autre partie trouvées.'))
    if nos and eux and depuis(eux) > depuis(nos):
        manque.append(tr('Les conclusions de l’autre partie sont plus récentes que les nôtres : réponse à prévoir ?'))
    if nos:
        bordereau = [{'number': int(x['numero']), 'title': x['intitule']} for x in lire_bordereau(textes.get(nos['path'], ''))['lignes'] if str(x['numero']).isdigit()]
        if bordereau:
            ecrits = {c['path'] for c in fiche['conclusions']}
            r = compare_adverse(bordereau, [p for p in pieces if p['path'] not in ecrits])
            lignes.append(tr('Bordereau : %d pièce(s) annoncée(s), %d retrouvée(s).') % (len(bordereau), len(r['matched'])))
            if r['missing']:
                manque.append(tr('Pièces du bordereau non retrouvées : %s.') % ' ; '.join('n° %s, %s' % (x['number'], x['title'][:80]) for x in r['missing'][:12]))
        else:
            manque.append(tr('Aucun bordereau lisible dans nos dernières conclusions : numérotation des pièces à contrôler.'))
    illisibles = [PurePosixPath(p['path']).name for p in pieces if p['state'] != 'extrait']
    if illisibles:
        manque.append(tr('Pièces non lues : %s.') % ' ; '.join(illisibles[:10]))
    for p in fiche['missing_pieces']:
        manque.append(tr('Pièce attendue : %s.') % p['title'].rstrip('.'))
    for t in fiche['tasks']:
        if t['due'] and t['due'] <= jour.isoformat():
            manque.append(tr('À faire avant le %s : %s.') % (_jour(t['due']), t['title'].rstrip('.')))
    return {'lignes': lignes, 'manque': manque, 'depuis': depuis(nos) if nos else '', 'pieces': len(pieces)}


def _jour(iso):
    try:
        return date.fromisoformat(str(iso)[:10]).strftime('%d/%m/%Y')
    except ValueError:
        return tr('date inconnue')


# ------------------------------------------------------------------------------------------------ 3. note de l'IA
def analyser(desk, mid, question, pieces=()):
    """(texte, limites, sources) du travail complet sur ce dossier (``pieces`` : sources hors du dossier, lues en premier) ; texte vide et motif quand il n'a pas pu être fait."""
    from . import approfondi133 as A, externe135 as E, membres5650, modeles134 as M
    from .dav import DAV
    from .ia_travaux134 import config
    from .model import Model
    from .workspace import chat
    if not desk.c.get('ollama') and not desk.c.get('ai_providers'):
        return '', [tr('Aucune IA réglée : état du dossier seulement.')], []
    cfg = {**E.sans_relais(config(desk, 'assistant')), 'external_context': {'matter': mid}}
    if E.externe(cfg):
        lancer, dire = E.avant(desk, cfg, question, min(A.place(cfg), A._caracteres(desk, mid)), M.plan(cfg.get('model'), A.fenetre(cfg), M.mode(desk)))
        if not lancer:
            return '', [dire or tr(E.MESSAGES['sans_plafond_fin'])], []
    try:
        with E.cadre(desk, cfg, 'audiences135:%s' % mid, []):
            r = chat(desk, {'matter': mid, 'key': '', 'question': question, 'rapide': True, 'purpose': 'assistant', A.TRAVAIL: True, 'pieces135': list(pieces)}, DAV(desk.c['nextcloud']), Model(cfg), None, return_result=True)
    except Stop as ex:
        from .arret5643 import STOP_CODES
        if str(ex).split(':')[0] in STOP_CODES:
            raise
        return '', [tr('La note n’a pas pu être rédigée (%s) : état du dossier seulement.') % str(ex).split(':')[0]], []
    finally:
        membres5650.clear()
    if not r.get('travail133'):
        return '', [tr('Aucune pièce lisible : la note n’a pas été rédigée.')], []
    return str(r['answer']), [x for x in [r.get('statut134')] if x] + list(r.get('limits') or []), r.get('sources') or []


def decisions_depuis(sources, depuis):
    """Décisions lues pour cette note et rendues depuis nos dernières écritures."""
    from .pieces56117 import dates_du_texte
    out = []
    for s in sources:
        titre = str(s.get('title') or s.get('path') or s.get('id') or '')
        if re.search(r'\b(?:cass|cour|tribunal|conseil d.etat|arret|jugement)\b', fold(titre)) and any(d >= depuis for d in dates_du_texte(titre)):
            out.append(titre)
    return out


def _note(desk, a, mid, etat, texte, limites):
    """Word rangé dans le dossier, sous un nom neutre ; un fichier existant n'est jamais remplacé."""
    from . import approfondi133 as A, navigation133 as N, ordalie56113 as O
    nom = 'preparation-audience-%s' % a['quand'].date().isoformat()
    parties = ['# ' + tr('Préparation de l’audience du %s') % a['quand'].strftime('%d/%m/%Y à %H:%M'), designation(a), '## ' + tr('Ce qui manque pour être prêt'),
               *['- ' + x for x in etat['manque'] or [tr('Rien de signalé par le programme.')]], *['- ' + x for x in a['ecarts']], '## ' + tr('État du dossier'), *['- ' + x for x in etat['lignes']]]
    if texte:
        parties += ['## ' + tr('Note de préparation (projet à relire)'), re.sub(r'(?m)^(#{1,3}) ', r'#\1 ', texte)]
    if limites:
        parties += ['## ' + tr('À vérifier'), *['- ' + x for x in limites]]
    raw, _ = N.word(desk, N.blocs_de_texte('\n'.join(parties)), NEUTRES)
    return O.ranger_fichier(desk, {'id': 0, 'dossier': mid, 'dossier_local': ''}, nom + '.docx', raw, 'cabinet', sous_dossier=A.SOUS_DOSSIER, producteur='audiences135')['nom']


# ------------------------------------------------------------------------------------------------ 4. conduite
def designation(a):
    from .audiences5688 import TYPES
    return ' — '.join(x for x in (tr('Renvoi') if a['genre'] == 'renvoi' else tr(TYPES.get(a['genre'], 'Autre')) if a['genre'] != 'autre' else tr('Audience'), a['juridiction'] or tr('juridiction non précisée'),
                                  'RG ' + a['rg'] if a['rg'] else tr('RG non précisé')) if x)


def _comptes(desk, snap):
    if snap['scope'] == 'personnel':
        return [snap['owner']]
    from .audiences5688 import members
    seuls = [x for x in members(desk) if x != 'cabinet']
    return ['cabinet'] + (seuls if len(seuls) == 1 else [])      # avocat seul : son agenda est celui du cabinet ; à plusieurs, l'agenda personnel de chacun reste à lui


def _reserves(desk, snap, caches):
    if snap['scope'] == 'personnel':
        return frozenset(caches)
    from .membres5650 import load
    return frozenset(load(desk.c['state_dir'])['reserves'])      # compte rendu lu par tout le cabinet : un dossier réservé n'y figure pas


def executer(desk, oid, snap, result, caches=frozenset(), jour=None):
    from . import routines5652 as rt, routines520
    from .pause5629 import is_paused
    tz = rt.cabinet_tz(desk)
    if jour is None:
        occ = desk.db.execute('SELECT scheduled_utc,manual FROM routines5652_occ WHERE id=?', (oid,)).fetchone()
        jour = (datetime.fromisoformat(occ['scheduled_utc']) if occ and not occ['manual'] else datetime.now(timezone.utc)).astimezone(tz).date()
    lundi, fin = semaine(jour)
    bornes = [datetime(x.year, x.month, x.day, tzinfo=tz) for x in (lundi, fin)]
    large = (bornes[0] - timedelta(days=7), bornes[1] + timedelta(days=28))      # une audience reportée dans un seul agenda se voit hors de la semaine
    noms, pannes = relire_agendas(desk, _comptes(desk, snap), *large)
    result['impossible'] += pannes
    evenements = _evenements(desk, *large, noms, tz)
    lus = set(noms.values()) - {noms.get('local:agenda')} | {x['agenda'] for x in evenements}
    audiences = reunir(evenements, *bornes, lus)
    dossiers = load_matters(desk.c, unfiltered=True)
    choisis, reserves = set(json.loads(snap.get('matters_json') or '[]')), _reserves(desk, snap, caches)
    for a in audiences:
        a['dossier'] = trouver_dossier(desk, a, dossiers)
    tues = [a for a in audiences if a['dossier'] in reserves]
    audiences = [a for a in audiences if a['dossier'] not in reserves and (not choisis or a['dossier'] in choisis)]
    titre = '# ' + tr('Audiences du %s au %s') % (lundi.strftime('%d/%m/%Y'), (fin - timedelta(days=1)).strftime('%d/%m/%Y'))
    if tues:
        result['impossible'].append(tr('%d audience(s) dans un dossier réservé : à préparer par une routine personnelle.') % len(tues))
    if not audiences:
        ligne = tr('Aucune audience la semaine prochaine.') if not tues and not pannes else tr('Aucune audience trouvée la semaine prochaine.')
        result['produit'].append(ligne)
        return routines520._store(desk, 'r52:' + snap['id'], lundi.isoformat(), titre + '\n\n' + ligne, {'routine': snap['id'], 'audiences': 0}, result['impossible'])
    fait = dict(desk.settings(SUIVI + oid, {}) or {}) if oid else {}
    fiches, reste = [], []
    for a in audiences:
        rt.checkpoint(desk, oid)
        cle = '%s|%s|%s' % (a['quand'].isoformat(), a['rg'], a['dossier'] or a['uid'])
        if cle not in fait:
            fait[cle] = _preparer(desk, a, snap, is_paused)
            if oid:
                desk.setting(SUIVI + oid, fait)      # poste redémarré : les notes déjà rangées ne sont pas refaites
        f = fait[cle]
        nom = '%s, %s' % (a['quand'].strftime('%d/%m à %H:%M'), designation(a))
        fiches += ['', '## ' + nom, *['- ' + x for x in f['lignes'] + a['ecarts']]]
        reste += ['- **%s** : %s' % (nom, ' '.join(f['manque']) or tr('rien de signalé par le programme.'))]
        if f['note']:
            result['a_decider'].append({'dossier': a['dossier'], 'action': tr('Relire la note d’audience du %s') % a['quand'].strftime('%d/%m/%Y'), 'proposition': ''})
        else:
            result['impossible'].append('%s : %s' % (nom, f['lignes'][0]))
    result['produit'].append(tr('%d audience(s), %d note(s) Word rangée(s).') % (len(audiences), sum(bool(f['note']) for f in fait.values())))
    texte = '\n'.join([titre, '', tr('%d audience(s). Rien n’a été envoyé, déposé ni modifié dans vos agendas.') % len(audiences), '', *['- ' + tr(x) for x in pannes], *fiches, '',
                       '## ' + tr('Ce qui manque pour être prêt'), *reste])
    ref = routines520._store(desk, 'r52:' + snap['id'], lundi.isoformat(), texte, {'routine': snap['id'], 'audiences': len(audiences)}, result['impossible'])
    if oid:
        desk.setting(SUIVI + oid, {})
    return ref


def _preparer(desk, a, snap, is_paused):
    mid = a['dossier']
    if not mid:
        return {'note': '', 'lignes': [tr('Dossier à désigner : aucun dossier certain d’après l’agenda.')], 'manque': [tr('Rattacher cette audience à son dossier (page Audiences).')]}
    if is_paused(desk, mid):
        return {'note': '', 'lignes': [tr('IA en pause sur ce dossier : audience non préparée.')], 'manque': []}
    try:
        etat = etat_du_dossier(desk, mid, a['quand'].date())
    except Stop as ex:
        return {'note': '', 'lignes': [tr('Pièces du dossier non lues (%s).') % str(ex).split(':')[0]], 'manque': [tr('État des pièces à contrôler vous-même.')]}
    lignes, texte, limites = list(etat['lignes']), '', []
    if a['avocat']:
        lignes.append(tr('Avocat à l’audience : %s.') % a['avocat'])
    if a['genre'] in COURTES:
        lignes.append(tr('Audience sans plaidoirie : état du dossier et diligences seulement.'))
    else:
        depuis = etat['depuis'] or (a['quand'].date() - timedelta(days=183)).isoformat()
        if not etat['depuis']:
            lignes.append(tr('Date de nos dernières conclusions inconnue : décisions cherchées sur les six derniers mois.'))
        question = CONSIGNE % (a['quand'].strftime('%d/%m/%Y'), 'audience' if a['genre'] == 'autre' else a['genre'].replace('_', ' '), ', ' + a['juridiction'] if a['juridiction'] else '', _jour(depuis))
        if snap.get('instruction'):
            question += '\nConsigne du cabinet : ' + snap['instruction']
        texte, limites, sources = analyser(desk, mid, question)
        if texte:
            neuves = decisions_depuis(sources, depuis)
            lignes.append(tr('Décisions lues, rendues depuis le %s : %s.') % (_jour(depuis), ' ; '.join(neuves[:5])) if neuves else
                          tr('Aucune décision rendue depuis le %s parmi celles lues : la recherche automatique n’est pas complète.') % _jour(depuis))
        else:
            lignes += limites
    try:
        note = _note(desk, a, mid, etat, texte, limites)
        lignes.append(tr('Note Word rangée dans le dossier : %s.') % note)
    except Exception as ex:   # noqa: BLE001 — dossier inaccessible : la synthèse reste, et le dit
        desk.audit('audiences135_word_echec', {'dossier': mid, 'motif': type(ex).__name__})
        note = ''
        lignes.insert(0, tr('La note Word n’a pas pu être rangée dans le dossier.'))
    return {'note': note, 'lignes': lignes, 'manque': etat['manque']}

"""5.6.122 (lot HV, HV10) : « Continuité du travail » — retrouver et reprendre ce qui a été interrompu, sans double production.

Les mécanismes existent déjà, chacun à sa place : reprise au redémarrage des travaux rejouables (``queue567.recover``), travaux suspendus
par une pause et repris à sa levée (``arret5643``), envois retenus ou incertains jamais renvoyés automatiquement (``envoi56106``), reprise
après une nouvelle pièce (HV2, ``reprise56122``), corrections en cours dans la vue scindée, corrections retenues dans la relecture adverse.
HV10 les RELIE en une seule liste « Travail à reprendre », en tête de « Reprendre là où j'en étais » (Aujourd'hui) :
- chaque élément dit ce qui a été interrompu, pourquoi, ce qui est conservé et ce qui reste bloqué, avec UNE action ;
- **reprise automatique** : la mesure d'une nouvelle pièce (HV2) et la relecture approfondie (HV1) rejoignent les travaux rejouables
  (``queue567.REPLAY_SAFE``) : relancées seules au redémarrage (au plus trois tentatives), sans doublon (objections dédupliquées, mesure
  recalculée) ;
- **reprise d'un clic** pour un travail demandé par l'avocat et interrompu par un redémarrage ou par l'absence de moteur d'IA : le même
  travail est remis en file une seule fois (un second clic rend le travail déjà relancé : ``hv10_reprises``) ; rien n'est relancé sans ce
  clic quand le travail peut avoir eu un effet extérieur ;
- **envoi incertain** : jamais relancé, jamais présenté comme « non parti » : « vérifiez vos éléments envoyés » ;
- sans moteur d'IA : le travail est conservé ; l'élément le dit et renvoie aux réglages de l'IA.

Lecture seule hors du clic « Reprendre » (POST, CSRF, trois rôles). Dossiers réservés exclus (liste des dossiers visibles) ; éléments
personnels (vue scindée, relecture, envois) limités à leur auteur. Aucun appel à un modèle.
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
from pathlib import PurePosixPath
from urllib.parse import urlencode

from .common import Stop

PREFIXE = 'm56122/continuite/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_POST = ('reprendre',)
JOURS = 14
LIMITE = 8
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hv10_reprises(job INTEGER PRIMARY KEY, nouveau INTEGER NOT NULL, acteur TEXT NOT NULL, le TEXT NOT NULL);
'''
EXPORT_EXCLUES = (('hv10_reprises', 'Suivi technique du logiciel (lien entre un travail interrompu et sa reprise), sans contenu propre au cabinet.'),)
INTERROMPU = 'service_redemarre_verifier_avant_relance'
SANS_IA = frozenset({'modele_ollama_absent', 'moteur_ollama_injoignable', 'modele_ou_route_fournisseur_absent', 'moteur_absent',
                     'modele_local_injoignable', 'modele_absent', 'modele_local_absent', 'modele_absent_du_catalogue', 'moteur_serveur_indisponible',
                     'ollama_injoignable', 'ia_indisponible'})
GENRES = {'reexamen': 'Règle à réexaminer', 'interrompu': 'Interrompu', 'sans_ia': 'Bloqué : IA indisponible', 'suspendu': 'Suspendu', 'envoi': 'Envoi à vérifier',
          'piece': 'Nouvelle pièce', 'document': 'Document en cours', 'relecture': 'Corrections à écrire'}
MESSAGES = {'continuite_travail_invalide': 'Ce travail ne peut pas être repris d’ici : ouvrez-le depuis son écran.',
            'continuite_deja_reprise': 'Ce travail a déjà été relancé.'}


def schema(desk):
    desk.db.executescript(SCHEMA)


def _depuis(jours=JOURS):
    return (datetime.now(timezone.utc) - timedelta(days=jours)).isoformat()


def _dossiers_visibles(desk):
    from .common import load_matters, matter_display
    return {str(m['id']): matter_display(m) for m in load_matters(desk.c)}


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def _libelle_travail(kind):
    try:
        from .web import JOB_LABELS
        return JOB_LABELS.get(kind, kind)
    except Exception:   # noqa: BLE001
        return kind


def _matter_of(args):
    try:
        a = json.loads(args or '{}')
        return str(a.get('matter') or a.get('matter_id') or '')
    except (ValueError, TypeError, AttributeError):
        return ''


# ---------------------------------------------------------------------------------------------------- sources
def _travaux(desk, visibles, prefix):
    from .desk import JOBS
    from . import queue521
    schema(desk)
    repris = {r['job'] for r in desk.db.execute('SELECT job FROM hv10_reprises')}
    out = []
    for r in desk.db.execute("SELECT id,kind,args,status,priority,result,finished,created FROM jobs WHERE status IN ('error','suspended') "
                             "AND COALESCE(finished,created)>=? ORDER BY id DESC LIMIT 200", (_depuis(),)):
        if r['id'] in repris or r['kind'] not in JOBS:
            continue
        try:
            resultat = json.loads(r['result'] or '{}') or {}
        except ValueError:
            resultat = {}
        code = str(resultat.get('erreur') or '')
        matter = _matter_of(r['args'])
        if matter and matter not in visibles:
            continue
        if r['status'] == 'suspended':
            genre, explication, action = 'suspendu', str(resultat.get('message') or 'Suspendu par une pause : repris automatiquement à sa levée.'), None
        elif code == INTERROMPU and not queue521.automatic(r['kind'], r['priority']):
            genre = 'interrompu'
            explication = 'Interrompu par un redémarrage. Ce qui avait été produit est conservé ; la reprise relance le même travail une fois.'
            action = {'libelle': 'Reprendre', 'route': 'reprendre', 'job': r['id']}
        elif code in SANS_IA:
            genre = 'sans_ia'
            explication = 'Aucun moteur d’IA joignable : le travail est conservé sur ce poste. Reprenez-le quand l’IA est de nouveau disponible.'
            action = {'libelle': 'Reprendre', 'route': 'reprendre', 'job': r['id'], 'lien_secondaire': prefix + '/parametres?tab=ia'}
        else:
            continue
        out.append({'genre': genre, 'titre': _libelle_travail(r['kind']), 'dossier': visibles.get(matter, ''), 'quand': r['finished'] or r['created'] or '',
                    'explication': explication, 'action': action, 'ref': 'job:%d' % r['id']})
    return out


def _envois(desk, owner, visibles, prefix):
    from . import envoi56106 as E
    if not _table(desk, 'envoi_file56106'):
        return []
    out = []
    for r in desk.db.execute("SELECT id,matter,etat,motif,apercu,maj FROM envoi_file56106 WHERE owner=? AND masque=0 AND etat IN ('a_verifier','retenu','echec','suspendu') "
                             "ORDER BY maj DESC LIMIT 20", (str(owner),)):
        if r['matter'] and r['matter'] not in visibles:
            continue
        try:
            objet = str((json.loads(r['apercu'] or '{}') or {}).get('objet') or '')
        except ValueError:
            objet = ''
        if r['etat'] == 'a_verifier' or r['motif'] in E.INCERTAINS:
            explication = 'Résultat incertain : le message est peut-être parti. Il ne sera jamais renvoyé automatiquement ; vérifiez vos éléments envoyés.'
        else:
            explication = E.ETATS.get(r['etat'], r['etat']) + ' : rien n’est parti. Décidez dans « Envois programmés ».'
        quand = datetime.fromtimestamp(float(r['maj']), timezone.utc).isoformat(timespec='seconds') if r['maj'] else ''
        out.append({'genre': 'envoi', 'titre': objet or 'Message sans objet', 'dossier': visibles.get(r['matter'], ''), 'quand': quand,
                    'explication': explication, 'ref': 'envoi:' + r['id'],
                    'action': {'libelle': 'Ouvrir les envois programmés', 'url': prefix + '/courriels?vue=boite#envois-programmes'}})
    return out


def _pieces(desk, visibles, prefix):
    if not _table(desk, 'rp56122_reprises'):
        return []
    from .reprise56122 import lien
    out = []
    for r in desk.db.execute("SELECT id,dossier,titre,etat,updated FROM rp56122_reprises WHERE etat='a_decider' ORDER BY updated DESC LIMIT 20"):
        if r['dossier'] not in visibles:
            continue
        out.append({'genre': 'piece', 'titre': r['titre'] or 'Pièce reçue', 'dossier': visibles[r['dossier']], 'quand': r['updated'],
                    'explication': 'Une nouvelle pièce touche des documents du cabinet : l’effet est mesuré, la décision vous revient.',
                    'ref': 'piece:' + r['id'], 'action': {'libelle': 'Ouvrir la reprise', 'url': lien(prefix, r['id'])}})
    return out


def _documents(desk, owner, visibles, prefix):
    if not _table(desk, 'vs56122_propositions'):
        return []
    out = []
    for r in desk.db.execute("""SELECT s.id,s.path,s.matter,MAX(p.updated) AS quand,COUNT(*) AS n FROM vs56122_sessions s JOIN vs56122_propositions p ON p.session=s.id
            WHERE s.owner=? AND p.etat='proposee' AND p.updated>=? GROUP BY s.id ORDER BY quand DESC LIMIT 20""", (str(owner), _depuis())):
        if r['matter'] and r['matter'] not in visibles:
            continue
        url = prefix + '/documents/edit?' + urlencode({'vue': 'scindee', 'path': r['path'], 'matter': r['matter'], 'session': r['id']})
        out.append({'genre': 'document', 'titre': PurePosixPath(r['path']).name, 'dossier': visibles.get(r['matter'], ''), 'quand': r['quand'],
                    'explication': '%d proposition(s) à décider : le document n’est pas modifié tant que vous ne les appliquez pas.' % r['n'],
                    'ref': 'document:' + r['id'], 'action': {'libelle': 'Reprendre le document', 'url': url}})
    return out


def _relectures(desk, owner, visibles, prefix):
    if not _table(desk, 'ra56122_decisions'):
        return []
    from .relecture_adverse56122 import lien
    out = []
    for r in desk.db.execute("""SELECT r.id,r.path,r.matter,MAX(d.created) AS quand,COUNT(*) AS n FROM ra56122_relectures r JOIN ra56122_decisions d ON d.relecture=r.id
            WHERE r.owner=? AND d.decision='modifier' AND d.etat='retenue' AND d.created>=? GROUP BY r.id ORDER BY quand DESC LIMIT 20""", (str(owner), _depuis())):
        if r['matter'] and r['matter'] not in visibles:
            continue
        out.append({'genre': 'relecture', 'titre': PurePosixPath(r['path']).name, 'dossier': visibles.get(r['matter'], ''), 'quand': r['quand'],
                    'explication': '%d correction(s) retenue(s) dans la relecture adverse, pas encore écrite(s) dans Word.' % r['n'],
                    'ref': 'relecture:' + r['id'], 'action': {'libelle': 'Reprendre la relecture', 'url': lien(prefix, r['path'], r['matter'])}})
    return out


def _prises_en_charge(desk, owner, visibles, prefix):
    """5.6.122 (HV14) : travaux confiés par « Prendre en charge » interrompus (redémarrage, arrêt, IA indisponible) : rouvrir pour relancer."""
    if not _table(desk, 'pec56121_travaux'):
        return []
    from .prise_en_charge56121 import INTENTIONS, PAGE
    out = []
    for r in desk.db.execute("SELECT id, intention, dossier, message, maj FROM pec56121_travaux WHERE compte=? AND etat='interrompu' AND maj>=? "
                             "ORDER BY maj DESC LIMIT 20", (str(owner), _depuis())):
        if r['dossier'] and r['dossier'] not in visibles:
            continue
        out.append({'genre': 'interrompu', 'titre': INTENTIONS.get(r['intention'], r['intention']), 'dossier': visibles.get(r['dossier'], ''),
                    'quand': r['maj'], 'explication': r['message'] or 'Le travail a été interrompu : rouvrez-le pour le relancer.', 'ref': 'pec:' + r['id'],
                    'action': {'libelle': 'Rouvrir le travail', 'url': prefix + PAGE + '?' + urlencode({'travail': r['id']})}})
    return out


def _reexamens(desk, prefix):
    from .apprentissage56122 import dus
    return [{'genre': 'reexamen', 'titre': ' '.join(str(r['instruction']).split())[:180], 'dossier': '', 'quand': r['reexamen'],
             'explication': 'Date de réexamen passée (%s) : prolongez, corrigez ou retirez cette règle du cabinet.' % r['champ'], 'ref': 'regle:' + r['ref'],
             'action': {'libelle': 'Réexaminer', 'url': prefix + '/ce-que-je-retiens'}} for r in dus(desk)]


def elements(desk, owner, prefix='', limite=LIMITE):
    """Liste unique, du plus récent au plus ancien ; une source illisible n'empêche jamais les autres."""
    visibles = _dossiers_visibles(desk)
    out = []
    for source in (lambda: _envois(desk, owner, visibles, prefix), lambda: _travaux(desk, visibles, prefix), lambda: _pieces(desk, visibles, prefix),
                   lambda: _documents(desk, owner, visibles, prefix), lambda: _relectures(desk, owner, visibles, prefix), lambda: _reexamens(desk, prefix),
                   lambda: _prises_en_charge(desk, owner, visibles, prefix)):
        try:
            out += source()
        except Exception:   # noqa: BLE001 — table absente ou illisible : les autres éléments restent affichés
            if desk.db.in_transaction:
                desk.db.rollback()
    out.sort(key=lambda x: str(x['quand'] or ''), reverse=True)
    out.sort(key=lambda x: 0 if x['genre'] == 'envoi' else 1)   # un envoi incertain passe devant : attendre peut tromper un tiers
    for x in out:
        x['genre_libelle'] = GENRES[x['genre']]
    return out[:limite], max(0, len(out) - limite)


# ---------------------------------------------------------------------------------------------------- reprise d'un clic
def reprendre(desk, acteur, job):
    """Remet en file, une seule fois, le travail interrompu ``job`` (même type, mêmes paramètres, origine « user »)."""
    from .desk import JOBS
    owner, _role = acteur
    schema(desk)
    try:
        jid = int(job)
    except (TypeError, ValueError):
        raise Stop('continuite_travail_invalide') from None
    deja = desk.db.execute('SELECT nouveau FROM hv10_reprises WHERE job=?', (jid,)).fetchone()
    if deja:
        return {'message': 'Déjà relancé (travail n° %d).' % deja['nouveau'], 'job': deja['nouveau']}
    row = desk.db.execute("SELECT kind,args,result FROM jobs WHERE id=? AND status='error'", (jid,)).fetchone()
    if not row or row['kind'] not in JOBS:
        raise Stop('continuite_travail_invalide')
    try:
        code = str((json.loads(row['result'] or '{}') or {}).get('erreur') or '')
    except ValueError:
        code = ''
    if code != INTERROMPU and code not in SANS_IA:
        raise Stop('continuite_travail_invalide')
    matter = _matter_of(row['args'])
    if matter and matter not in _dossiers_visibles(desk):
        raise Stop('introuvable')
    nouveau = desk.enqueue(row['kind'], json.loads(row['args'] or '{}'), origin='user')
    desk.db.execute('INSERT OR IGNORE INTO hv10_reprises(job,nouveau,acteur,le) VALUES(?,?,?,?)',
                    (jid, int(nouveau), str(owner), datetime.now(timezone.utc).isoformat(timespec='seconds')))
    desk.db.commit()
    desk.audit('continuite56122_reprise', {'job': jid, 'nouveau': int(nouveau), 'kind': row['kind']})
    return {'message': 'Relancé (travail n° %d). Ce qui avait déjà été produit reste conservé.' % int(nouveau), 'job': int(nouveau)}


# ---------------------------------------------------------------------------------------------------- écran
def _quand(iso):
    return str(iso or '')[:16].replace('T', ' ')


def bloc_html(desk, owner, prefix):
    """Section « Travail à reprendre » de la carte « Reprendre là où j'en étais » ; vide s'il n'y a rien à reprendre."""
    items, autres = elements(desk, owner, prefix)
    if not items:
        return ''
    lignes = []
    for x in items:
        a = x['action'] or {}
        if a.get('route'):
            bouton = ('<button type="button" class="ax-btn ghost c530-small" data-hv10-reprendre="%d">%s</button>' % (a['job'], e(a['libelle'])))
            if a.get('lien_secondaire'):
                bouton += ' <a href="%s">Réglages de l’IA</a>' % e(a['lien_secondaire'], quote=True)
        elif a.get('url'):
            bouton = '<a class="ax-btn ghost c530-small" href="%s">%s</a>' % (e(a['url'], quote=True), e(a['libelle']))
        else:
            bouton = ''
        lignes.append(('<li class="hv10-item hv10-%s" data-hv10-ref="%s"><p class="hv10-tete"><span class="hv10-genre">%s</span> <strong class="notranslate">%s</strong>'
                       '%s <span class="ax-muted">%s</span></p><p class="hv10-explication">%s</p><div class="hv10-actions">%s</div></li>') % (
            x['genre'], e(x['ref'], quote=True), e(x['genre_libelle']), e(x['titre']), (' <span class="ax-muted notranslate">· %s</span>' % e(x['dossier'])) if x['dossier'] else '',
            e(_quand(x['quand'])), e(x['explication']), bouton))
    return ('<div class="hv10" data-hv10><h3 class="hv10-titre">Travail à reprendre <span class="ax-muted">(%d)</span></h3><ul class="hv10-liste">%s</ul>%s'
            '<p class="ax-muted hv10-statut" role="status" aria-live="polite" data-hv10-statut></p></div>'
            '<script defer src="%s/static/v56122-continuite.js"></script>') % (
        len(items) + autres, ''.join(lignes), ('<p class="ax-muted">%d autre(s) élément(s) plus ancien(s).</p>' % autres) if autres else '', e(prefix, quote=True))


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        return out(reprendre(desk, (owner, role), data.get('job')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': MESSAGES.get(code) or explain(code)},
                   {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found',
                    'introuvable': '404 Not Found'}.get(code, '422 Unprocessable Entity'))

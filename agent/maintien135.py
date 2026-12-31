"""5.6.135 — « je maintiens » : une règle grave établie suspend le document Word jusqu'à la décision explicite de l'avocat.

Le projet reste lisible et modifiable. Sous la réponse, l'avocat voit la règle, les faits retenus et les conditions, puis choisit :
- suivre la règle : le Word est créé si le projet la suit déjà, sinon le travail est refait ;
- maintenir : récapitulatif, motif écrit et confirmation. L'alerte reste en rouge, la décision est gardée au dossier, et le statut dit
  « maintien malgré alerte », jamais « conforme ». Rien de tout cela n'est écrit dans l'acte.

Un maintien ne vaut que pour les règles montrées ce jour-là : une autre règle grave suspend de nouveau. Écrire « je maintiens » dans une demande ne lève rien."""
import json
import re
import uuid

from . import client135
from .common import Stop
from .navigation133 import tr

PREFIXE = 'm56135/maintien/'
DECIDEURS = ('administrateur', 'avocat')
LECTEURS = DECIDEURS + ('assistant',)
MOTIF_MIN, MOTIF_MAX = 10, 2000
SCHEMA = (
    '''CREATE TABLE IF NOT EXISTS decisions135(id TEXT PRIMARY KEY, owner TEXT NOT NULL, dossier TEXT NOT NULL, fil TEXT NOT NULL, demande INTEGER NOT NULL,
       reponse INTEGER NOT NULL, question TEXT NOT NULL, texte TEXT NOT NULL, alertes TEXT NOT NULL, travail TEXT NOT NULL, etat TEXT NOT NULL, pret INTEGER NOT NULL DEFAULT 0,
       motif TEXT NOT NULL DEFAULT '', par TEXT NOT NULL DEFAULT '', le TEXT NOT NULL DEFAULT '', suite TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL)''',
    'CREATE UNIQUE INDEX IF NOT EXISTS decisions135_reponse ON decisions135(reponse)',
)
EXPORT = (('conversations', 'decisions_malgre_alerte', 'decisions135', 'desk.sqlite3', 'dossier'),)
MESSAGES = {
    'maintien135_introuvable': 'Cette décision est introuvable. Rechargez la page.',
    'maintien135_deja': 'Cette décision est déjà prise. Rechargez la page.',
    'maintien135_role': 'Seul un avocat du cabinet peut prendre cette décision.',
    'maintien135_motif': 'Écrivez votre motif : dix caractères au moins.',
    'maintien135_lu': 'Cochez la case pour confirmer que vous avez lu l’alerte.',
    'maintien135_choix': 'Choix inconnu. Rechargez la page.',
    'maintien135_word': 'Le document Word n’a pas pu être créé. Votre décision n’est pas enregistrée : réessayez.',
    'relance': 'Décision enregistrée. Je réécris le document selon votre instruction ; l’alerte reste affichée.',
    'refait': 'Décision enregistrée. Je refais le document en suivant la règle.',
    'fait': 'Décision enregistrée.',
    'autres': 'Décision enregistrée. Le document Word reste suspendu pour les autres points signalés dans la réponse.',
    'ici': 'Votre décision se prend sous la réponse suspendue : choisissez « Maintenir malgré l’alerte » ou « Suivre la règle ».',
    'maintenu': 'Maintien malgré alerte, sans validation juridique : %s',
}
_BREVE = re.compile(r"\A\W*(?:je maintiens|je passe outre|je confirme)\b", re.I)


def message(code):
    return MESSAGES.get(code)


def ensure_schema(desk):
    for ordre in SCHEMA:
        desk.db.execute(ordre)
    desk.db.commit()


def _existe(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='decisions135'").fetchone())


def _ligne(desk, ident):
    return desk.db.execute('SELECT * FROM decisions135 WHERE id=?', (str(ident or ''),)).fetchone() if _existe(desk) else None


# ------------------------------------------------------------------------------------------------ le travail de fond
def regles_maintenues(desk, args):
    """Règles que l'avocat a décidé de ne pas suivre pour ce travail ; vide sans décision enregistrée."""
    r = _ligne(desk, args.get('maintien135'))
    return frozenset(a['id'] for a in json.loads(r['alertes'])) if r and r['etat'] == 'maintenue' and r['fil'] == str(args.get('fil133') or '') else frozenset()


def retenir(desk, args, fil, demande, reponse, question, texte, resultat, pret=True):
    """Après la réponse : une décision attendue, ou le maintien déjà décidé, reste attachée à ce message. Rend son état, ou ''.
    ``pret`` : rien d'autre que cette règle n'empêche le document Word ; sinon la décision ne le crée pas."""
    alertes = [a for a in resultat.get('alje135') or () if a.get('bloque') or a.get('maintenu')]
    avant = _ligne(desk, args.get('maintien135'))
    if avant and avant['etat'] == 'maintenue':      # la règle écartée n'est pas revenue dans ce passage : l'alerte reste quand même
        vues = {a['id'] for a in alertes}
        alertes += [{**a, 'bloque': False, 'maintenu': True} for a in json.loads(avant['alertes']) if a['id'] not in vues]
    if not alertes:
        return ''
    ensure_schema(desk)
    attente = any(a['bloque'] for a in alertes)
    owner = str(args.get('auteur') or args.get('demandeur') or '')
    garde = {k: v for k, v in args.items() if k not in ('maintien135', 'travail134')}
    desk.db.execute('INSERT INTO decisions135(id,owner,dossier,fil,demande,reponse,question,texte,alertes,travail,etat,pret,motif,par,le,cree) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (
        uuid.uuid4().hex, owner, str(args.get('matter') or ''), fil, int(demande), int(reponse), question, texte, json.dumps(alertes, ensure_ascii=False),
        json.dumps(garde, ensure_ascii=False), 'attente' if attente else 'maintenue', int(bool(pret and (resultat.get('verrou135') or {}).get('autres_ok', True))), *(('', '', '') if attente or not avant or avant['etat'] != 'maintenue' else (avant['motif'], avant['par'], avant['le'])), desk.now()))
    desk.db.commit()
    return 'attente' if attente else 'maintenue'


def reponse_breve(desk, fil, question):
    """« Je maintiens » écrit seul dans la discussion : l'assistant montre où se prend la décision, sans rien lever."""
    if not _BREVE.match(str(question or '')) or len(question) > 200 or not _existe(desk):
        return None
    return tr(MESSAGES['ici']) if desk.db.execute("SELECT 1 FROM decisions135 WHERE fil=? AND etat='attente'", (fil,)).fetchone() else None


# ------------------------------------------------------------------------------------------------ la décision
def decider(desk, compte, role, data):
    choix, r = str(data.get('choix') or ''), _ligne(desk, data.get('id'))
    if r is None or r['owner'] != compte or r['dossier'] != str(data.get('dossier') or ''):
        raise Stop('maintien135_introuvable')
    if role not in DECIDEURS:
        raise Stop('maintien135_role')
    if r['etat'] != 'attente':
        raise Stop('maintien135_deja')
    if choix not in ('suivre', 'maintenir'):
        raise Stop('maintien135_choix')
    motif, alertes = ' '.join(str(data.get('motif') or '').split())[:MOTIF_MAX], json.loads(r['alertes'])
    if choix == 'maintenir':
        if len(motif) < MOTIF_MIN:
            raise Stop('maintien135_motif')
        if data.get('lu') is not True:
            raise Stop('maintien135_lu')
    suivi = all(a['suivie'] for a in alertes if a['bloque'])            # le projet suit déjà toutes les règles que la demande heurte
    contredit = any(a['suivie'] for a in alertes if a['bloque'])       # le projet suit au moins une règle que l'avocat écarte : il faut réécrire
    refaire = contredit if choix == 'maintenir' else not suivi
    etat = 'maintenue' if choix == 'maintenir' else 'suivie'
    # la prise de décision est exclusive : deux clics, ou deux onglets, ne créent ni deux documents ni deux travaux
    if desk.db.execute("UPDATE decisions135 SET etat=?,motif=?,par=?,le=?,suite=? WHERE id=? AND etat='attente'",
                       (etat, motif if etat == 'maintenue' else '', compte, desk.now(), 'refait' if refaire else 'word', r['id'])).rowcount != 1:
        desk.db.rollback()
        raise Stop('maintien135_deja')
    if refaire:
        from .approfondi133 import TRAVAIL
        travail = {**json.loads(r['travail']), 'maintien135': r['id']}
        try:
            numero = desk.enqueue(TRAVAIL, travail, transactional=True)
            desk.db.commit()
        except BaseException:      # sans travail, pas de décision : tout est rendu à l'avocat
            desk.db.rollback()
            raise
        desk.notify_queued(numero, travail)
    else:
        desk.db.commit()
        if r['pret']:
            _creer_word(desk, r, compte, alertes, etat)
    desk.audit('maintien135', {'decision': r['id'], 'dossier': r['dossier'], 'etat': etat, 'regles': [a['id'] for a in alertes], 'refait': refaire})
    return {'message': tr(MESSAGES[('fait' if r['pret'] else 'autres') if not refaire else 'relance' if etat == 'maintenue' else 'refait']), 'maintien': vue(_ligne(desk, r['id']), compte, role)}


def _creer_word(desk, r, compte, alertes, etat):
    from . import approfondi133 as A
    doc = A._word(desk, {'id': r['demande'], 'dossier': r['dossier']}, r['question'], r['texte'], compte)      # noqa: SLF001
    if doc == tr(A.MESSAGES['word_echec']):
        desk.db.execute("UPDATE decisions135 SET etat='attente',motif='',par='',le='',suite='' WHERE id=?", (r['id'],))
        desk.db.commit()
        raise Stop('maintien135_word')
    dit = tr(MESSAGES['maintenu']) % ' ; '.join(a['titre'] for a in alertes) if etat == 'maintenue' else ''
    if doc or dit:
        A._dire(desk, r['fil'], '\n\n'.join(x for x in (doc, dit) if x))      # noqa: SLF001


# ------------------------------------------------------------------------------------------------ l'écran
def vue(r, compte='', role=''):
    """Ce que l'écran montre : les faits et les conditions restent consultables après la décision."""
    alertes = [{**{k: a.get(k) or '' for k in ('titre', 'niveau', 'regle', 'source', 'probleme', 'passage', 'a_confirmer')}, 'conditions': a.get('conditions') or [], 'maintenu': bool(a.get('maintenu')), 'bloque': bool(a.get('bloque'))}
               for a in json.loads(r['alertes'])]
    for a, b in zip(alertes, json.loads(r['alertes'])):
        if client135.est(b):      # nos propres phrases, donc traduites ; les faits et le passage restent tels quels
            a.update(titre=tr(a['titre']), regle=tr(a['regle']), conditions=[tr(x) for x in a['conditions']])
    bloquees = [a for a in json.loads(r['alertes']) if a['bloque']]
    return {'id': r['id'], 'dossier': r['dossier'], 'etat': r['etat'], 'alertes': alertes, 'motif': r['motif'], 'par': r['par'], 'le': r['le'],
            'suivi': all(a['suivie'] for a in bloquees), 'pret': bool(r['pret']), 'decider': r['etat'] == 'attente' and role in DECIDEURS and r['owner'] == compte}


def completer(desk, items, compte, role):
    """``historique56109.messages`` : la décision attendue ou prise, sous la réponse lisible."""
    ids = [m['id'] for m in items if m['role'] == 'assistant' and not m['masque']]
    if not ids or not _existe(desk):
        return
    trouves = {r['reponse']: r for r in desk.db.execute('SELECT * FROM decisions135 WHERE reponse IN (%s)' % ','.join('?' * len(ids)), ids)}
    for m in items:
        if m['id'] in trouves and not m['masque']:
            m['maintien'] = vue(trouves[m['id']], compte, role)


def oublier(desk, fil):
    """Discussion effacée pour de bon : le texte et les faits partent avec elle ; restent la règle, le motif, l'auteur et la date, au dossier."""
    if not _existe(desk):
        return
    desk.db.execute("DELETE FROM decisions135 WHERE fil=? AND etat<>'maintenue'", (fil,))
    for r in desk.db.execute('SELECT id,alertes FROM decisions135 WHERE fil=?', (fil,)).fetchall():
        courtes = [{k: a.get(k) for k in ('id', 'titre', 'niveau', 'regle', 'source', 'bloque', 'maintenu', 'suivie')} for a in json.loads(r['alertes'])]
        desk.db.execute("UPDATE decisions135 SET question='',texte='',travail='{}',alertes=? WHERE id=?", (json.dumps(courtes, ensure_ascii=False), r['id']))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    return role in DECIDEURS and method == 'POST' and route == PREFIXE + 'decider'


def api(env, desk, auth, prefix, name, args, method):
    from .equipe_web134 import _dossier, _out
    from .web440 import check_post
    from .web567 import actor
    try:
        compte, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('maintien135_role')
        data = check_post(env, auth)
        _dossier(desk, compte, role, prefix, data)      # un dossier fermé depuis ne se décide plus d'ici
        return _out(decider(desk, compte, role, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'maintien135_introuvable': '404 Not Found', 'dossier_introuvable_ou_non_accessible': '404 Not Found', 'maintien135_deja': '409 Conflict', 'maintien135_role': '403 Forbidden',
                  'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '400 Bad Request')
        dit = {'origine_ou_csrf_refuse': 'Votre session a changé. Rechargez la page.', 'dossier_introuvable_ou_non_accessible': 'Ce dossier est introuvable.'}
        return _out({'error': code, 'message': tr(dit.get(code) or message(code) or 'Action impossible. Rechargez la page et recommencez.')}, statut)

"""5.6.133 (lot HV) : « Travail complet » demandé dans la discussion d'un dossier.

« Rédige la mise en demeure », « résume le rapport », « peut-il imposer cette mutation, et la date est-elle tenable ? » : la demande part en
travail de fond. L'IA locale lit les pièces utiles en entier, analyse, rédige, puis contrôle (``travail133``) ; les délais et les
montants sont calculés par le programme. Le résultat revient dans la même discussion, avec ce qui reste à vérifier et, pour un acte demandé, un
document Word rangé « à relire » dans le dossier. Une question simple garde la réponse immédiate.

Les pièces sont choisies par ``workspace.chat`` (droits, dossiers réservés, catégories fermées à l'IA, connecteurs) : ce module n'élargit rien, il
remplace seulement un extrait par le texte entier de la MÊME pièce. IA externe : le parcours habituel reste en un seul appel (coût)."""
import json
import re

from .common import Stop
from .navigation133 import tr

TRAVAIL = 'travail133'
ACTIF = 'approfondi133:actif'
SOUS_DOSSIER = 'Projets AxiorHub'
JETONS_REPONSE = 4500
_VERBE = re.compile(r"\b(?:r[ée]dige(?:[rz]|s)?|pr[ée]pare(?:[rz])?|[ée]cri(?:s|re|vez)|[ée]tabli(?:s|r|ssez)|dresse[rz]?|r[ée]sume[rz]?|synth[ée]tise[rz]?|reli(?:s|re|sez)|"
                    r"r[ée]vise[rz]?|analyse[rz]?|compare[rz]?|fai(?:s|re|tes)(?:[- ]moi)?\s+(?:une?|le|la|les)\s+(?:note|synth[èe]se|chronologie|r[ée]sum[ée]|analyse|"
                    r"consultation|tableau|point|fiche|projet))\b", re.I)
_VITE = re.compile(r"\b(?:r[ée]ponse\s+rapide|rapidement|vite|en\s+(?:deux|quelques)\s+mots|en\s+une\s+phrase)\b", re.I)
_COMPLET = re.compile(r"\b(?:travail\s+(?:complet|approfondi)|analyse\s+(?:compl[èe]te|approfondie)|en\s+profondeur|prends\s+(?:ton|le)\s+temps)\b", re.I)
# Autres parcours, déjà servis ailleurs : agenda, envois, appels, factures, courriels.
_AILLEURS = re.compile(r"\b(?:rendez[- ]vous\s+(?:le|avec|pour)|agenda|t[âa]che|rappel|relance[rz]?|factur\w+|envoie|envoyez|appelle|appeler|sms|whatsapp|"
                       r"(?:mail|e-?mail|courriel)s?\s+(?:[àa]|au|aux|pour|de\s+r[ée]ponse))\b|\br[ée]ponds?\b.{0,30}\b(?:mail|e-?mail|courriel)", re.I)
MESSAGES = {
    'debut': 'Je prépare ce travail à partir des pièces du dossier : lecture, analyse, rédaction, puis contrôle point par point. Comptez quelques minutes ; '
             'le résultat arrivera ici. Pour une réponse immédiate, ajoutez « réponse rapide ».',
    'cadre': 'Ce que je retiens avant de commencer (corrigez et relancez si un point est faux) :',
    'calculs': 'Calculs faits par AxiorHub :',
    'a_verifier': 'À vérifier avant usage :',
    'echec': 'Ce travail n’a pas pu être terminé : l’IA locale n’a pas répondu. Relancez la demande, ou ajoutez « réponse rapide ».',
    'retiree': 'Une pièce utilisée a été retirée du dossier pendant ce travail : le résultat n’est pas affiché. Relancez la demande.',
    'word': 'Document Word à relire : %s',
    'word_echec': 'Le document Word n’a pas pu être créé.',
}


def demande(question):
    """La consigne appelle un travail complet : un document ou une étude à produire, ou une question à plusieurs branches."""
    q = ' '.join(str(question or '').split())
    if not q or _VITE.search(q) or (_AILLEURS.search(q) and not _COMPLET.search(q)):
        return False
    if _COMPLET.search(q):
        return True
    m = _VERBE.search(q)
    if m and not re.search(r"\b(?:ne|n[’'])\s*$", q[:m.start()], re.I) and len(q) >= 25:
        return True
    return len(q) >= 140 and '?' in q


def actif(desk):
    return bool(desk.settings(ACTIF, True))


def depuis_l_agent(desk, args, route, matter, fil, message, question):
    """Texte d'attente si le travail est mis en file, sinon None (réponse habituelle)."""
    from .moteur56118 import est_local
    from .rapide5680 import is_voice
    if not matter or args.get('key') or is_voice(args.get('purpose')) or not actif(desk) or not est_local(route) or not demande(question):
        return None
    if place(route) < 9000 or not desk.db.execute('SELECT 1 FROM assistant_threads WHERE id=?', (fil,)).fetchone():
        return None
    if not _pieces_lues(desk, matter) and not args.get('attachment_ids') and not (args.get('page_context') or {}).get('selected_documents'):
        return None
    garde = {k: args[k] for k in ('matter', 'attachment_id', 'attachment_ids', 'page_context', 'purpose', 'auteur', 'demandeur', 'masques', 'vue_ia') if k in args}
    desk.enqueue(TRAVAIL, {**garde, 'fil133': fil, 'message133': message})
    points = cadre(desk, matter, question) + conseil_ia(desk, route, question)
    return tr(MESSAGES['debut']) + ('\n\n' + tr(MESSAGES['cadre']) + '\n' + '\n'.join('- ' + x for x in points) if points else '')


_DESTINATAIRE = re.compile(r"\b(?:destin[ée]e?s?|adress[ée]e?s?|envoyer|adresser|[ée]crire|transmettre)\s+((?:à|au|aux)\s+[^.,;:?!\n]{2,60})", re.I)


def parties(desk, matter):
    """(client et sa qualité, procédure) tels que le dossier les connaît ; '' si rien n'est enregistré, jamais deviné."""
    client = procedure = ''
    try:
        from .personnes5689 import projection
        client = ' ; '.join(p['nom'] + (' (%s)' % ', '.join(p['roles']) if p['roles'] else '') for p in projection(desk, matter) if p['client'])
        if not client:
            from .common import load_matters
            client = next((str(m.get('client_name') or '') for m in load_matters(desk.c) if str(m['id']) == str(matter)), '')
    except Exception:   # noqa: BLE001 — le cadre aide, il n'empêche pas le travail
        pass
    try:
        from .fiche_condensee56127 import _procedure
        procedure = ' ; '.join(x['texte'] for x in _procedure(desk, matter))
    except Exception:   # noqa: BLE001
        pass
    return client[:240], procedure[:240]


def cadre(desk, matter, question):
    """5.6.133 (DOC-01) : client et qualité, procédure, destinataire, demande, pièces. Ce qui manque est dit."""
    from .navigation133 import type_document
    client, procedure = parties(desk, matter)
    inconnu, genre, vers = tr('à préciser'), type_document(question), _DESTINATAIRE.search(question)
    demande_ = ' '.join(question.split())
    return [tr('Client et qualité : %s') % (client or inconnu), tr('Procédure : %s') % (procedure or inconnu), tr('Destinataire : %s') % (vers.group(1).strip() if vers else inconnu),
            tr('Demande : %s') % ((genre[0] + ' — ' if genre else '') + demande_[:200] + ('…' if len(demande_) > 200 else '')),
            tr('Pièces : les plus utiles des pièces lues (%d) ; leur liste sera jointe au résultat.') % _pieces_lues(desk, matter)]


def conseil_ia(desk, route, question):
    """HV-3 : une autre IA installée ici réussit nettement mieux ce travail dans nos mesures ; proposé, jamais imposé."""
    try:
        from .ia_locale56108 import modeles_installes
        from .mesures133 import conseil, mesure
        if not mesure(route.get('model')):
            return []
        r = conseil(route.get('model'), [m['nom'] for m in modeles_installes(route['url']) if m['local'] and not m['embedding']], question)
    except Exception:   # noqa: BLE001 — un conseil manquant n'arrête pas le travail
        return []
    return [tr('IA : %s fait mieux que %s pour ce type de travail dans nos mesures ; elle se choisit dans Paramètres › IA.') % (r[0], route['model'])] if r else []


def _pieces_lues(desk, matter):
    from .index import DocumentIndex
    try:
        index = DocumentIndex(desk.c['state_dir'], desk.c.get('rag'), desk.c.get('ollama'))
        return int(index.db.execute("SELECT COUNT(*) FROM docs WHERE matter=? AND text<>''", (matter,)).fetchone()[0])
    except Exception:   # noqa: BLE001 — index absent : réponse habituelle
        return 0


def place(cfg):
    """Caractères disponibles pour les pièces : fenêtre du modèle, moins la réponse, l'analyse, les listes et les consignes."""
    from .profil5634 import context_window
    try:
        n = int(context_window({'context_mode': cfg.get('context_mode', 'fixe'), 'num_ctx': cfg.get('num_ctx', 32768)}, None) or 32768)
    except (TypeError, ValueError):
        n = 32768
    return min(90_000, (n - 256 - JETONS_REPONSE) * 3 - (36_000 if n >= 24_576 else 26_000))      # notes, listes, premier jet et phrases oubliées


def pieces(sources, texte_entier, budget):
    """[{'id','titre','texte'}] dans l'ordre de pertinence. Une pièce trop longue garde ses extraits ; rien n'est coupé sans le dire."""
    out, reste = [], budget
    for s in sources:
        extrait = str(s.get('excerpt') or '').strip()
        if not extrait and not s.get('path'):
            continue
        entier = str(texte_entier(s) or '').strip() if s.get('kind') == 'document' and s.get('path') else ''
        titre = str(s.get('title') or s.get('subject') or s.get('path') or s.get('reference') or s.get('kind') or 'Source').rsplit('/', 1)[-1]
        if entier and len(entier) <= max(reste - 2500 * (len(sources) - len(out) - 1), reste // 2):
            texte = entier
        else:
            texte = extrait[:max(0, reste)]
            titre += ' (extraits)' if entier or s.get('partial') else ''
        if len(texte) < 20:
            continue
        reste -= len(texte)
        out.append({'id': 'P%d' % (len(out) + 1), 'titre': titre[:160], 'texte': texte, 'source': s['id']})
        if reste < 500:
            break
    return out


def rediger(desk, modele, question, sources, index, matter):
    """Appelé par ``workspace.chat`` à la place de la réponse en un seul appel ; même forme de résultat."""
    from . import travail133 as T

    def texte_entier(s):
        ligne = index.db.execute('SELECT text FROM docs WHERE matter=? AND path=?', (matter['id'], s['path'])).fetchone() if index is not None else None
        return ligne[0] if ligne else ''
    lues = pieces(sources, texte_entier, place(modele.cfg))
    if not lues:
        return None

    def appeler(systeme, utilisateur, schema):
        from . import pause5629
        pause5629.checkpoint(desk)
        return modele.complete([{'role': 'system', 'content': systeme}, {'role': 'user', 'content': utilisateur}], temperature=0, max_tokens=JETONS_REPONSE, json_schema=schema)
    client, procedure = parties(desk, matter['id'])       # de quel côté l'on écrit : le dossier le sait, les pièces ne le disent pas toujours
    connu = ''.join('\n%s : %s' % x for x in (('Client du cabinet', client), ('Procédure', procedure)) if x[1])
    r = T.rediger(appeler, question + ('\n\nDonnées du dossier :' + connu if connu else ''), lues)
    if not r['texte']:
        return None
    from .recherche5695 import pieces_ecartees      # IDX-06 : une pièce retirée pendant le travail ne revient pas par la réponse
    if {s.get('path') for s in sources if s['id'] in {p['source'] for p in lues}} & pieces_ecartees(desk, matter['id']):
        raise Stop('piece_retiree133')
    noms = {p['id']: p['titre'] for p in lues}
    return {'answer': r['texte'], 'source_ids': [p['source'] for p in lues], 'limits': points_a_verifier(r) + [tr('Pièces lues :') + ' ' + ' ; '.join('%s = %s' % x for x in noms.items()) + '.'],
            'proposed_actions': [], 'calculs133': r['calculs']}


def points_a_verifier(r):
    out = [tr('Calcul refait par AxiorHub : « %s » remplacé par « %s ».') % x for x in r.get('refaits') or ()]
    for sorte, valeur, juste in ((x + ('',))[:3] for x in map(tuple, r['a_verifier'])):
        out.append(tr('« %s » : le calcul donne %s.') % (valeur, juste) if juste else tr('%s « %s » : introuvable dans les pièces lues.') % (tr({'date': 'Date', 'montant': 'Montant', 'article': 'Article'}[sorte]), valeur))
    for i, (etat, correction) in r['controle'].items():
        if etat in ('absent', 'incomplet', 'faux') and correction:
            out.append(correction)
        elif etat != 'present':      # signalé sans phrase proposée : le point attendu est montré, jamais passé sous silence
            out.append(r['exigences'][i - 1]['point'])
    return [x[:300] for x in out[:8]]


def executer(desk, args):
    """Travail de fond : mêmes droits et mêmes masques que la question, résultat ajouté à la discussion."""
    from . import membres5650
    from .dav import DAV
    from .model import Model, routed_config
    from .workspace import chat
    fil, message = str(args.get('fil133') or ''), int(args.get('message133') or 0)
    ligne = desk.db.execute("SELECT content FROM assistant_messages WHERE id=? AND thread_id=? AND role='user'", (message, fil)).fetchone()
    if not ligne:                                          # discussion supprimée entre-temps
        return {'status': 'abstention', 'message': 'Discussion supprimée : travail abandonné.'}
    question, matter = ligne['content'], str(args.get('matter') or '')
    membres5650.set_viewer(args.get('masques') or ())
    membres5650.set_ai_denied(args.get('vue_ia') or ())
    try:
        modele = Model(routed_config(desk.c, args.get('purpose') or 'assistant'))
        r = chat(desk, {**{k: args.get(k) for k in ('matter', 'attachment_id', 'attachment_ids', 'page_context', 'auteur') if args.get(k)}, 'key': '', 'question': question,
                        'rapide': True, 'purpose': args.get('purpose') or 'assistant', 'fil113': fil, TRAVAIL: True}, DAV(desk.c['nextcloud']), modele, None, return_result=True)
    except Stop as ex:
        from .arret5643 import STOP_CODES
        code = str(ex).split(':')[0]
        if code not in STOP_CODES and code != 'preparation_suspendue':
            message = tr(MESSAGES['retiree' if code == 'piece_retiree133' else 'echec'])
            _dire(desk, fil, message)
            desk.audit('approfondi133_echec', {'dossier': matter, 'motif': code})
            return {'status': 'echec', 'motif': code, 'message': message}
        raise
    finally:
        membres5650.clear()
    texte, suite = str(r['answer']), []
    if r.get('calculs133'):      # la preuve des dates et des montants : ce que le programme a calculé, pas l'IA
        suite.append(tr(MESSAGES['calculs']) + '\n' + '\n'.join('- ' + str(x)[:300] for x in r['calculs133'][:10]))
    if r.get('limits'):
        suite.append(tr(MESSAGES['a_verifier']) + '\n' + '\n'.join('- ' + x for x in r['limits']))
    if r.get('travail133'):
        doc = _word(desk, {'id': message, 'dossier': matter}, question, texte, str(args.get('auteur') or args.get('demandeur') or ''))
        if doc:
            suite.insert(0, doc)
    _dire(desk, fil, '\n\n'.join([texte] + suite), r.get('sources') or [])
    desk.audit('approfondi133_rendu', {'dossier': matter, 'sources': len(r.get('sources') or []), 'complet': bool(r.get('travail133'))})
    return {'status': 'done', 'thread_id': fil, 'message': tr('Travail prêt dans la discussion.')}


def _word(desk, row, question, texte, owner):
    from . import navigation133 as N, ordalie56113 as O
    genre = N.type_document(question)
    if not genre:
        return ''
    try:
        raw, _ = N.word(desk, N.cadrer(N.blocs_de_texte(texte)), genre[0])
        d = O.ranger_fichier(desk, {**row, 'dossier_local': ''}, '%s (projet).docx' % genre[0], raw, owner, sous_dossier=SOUS_DOSSIER, producteur='approfondi133')
        return tr(MESSAGES['word']) % d['chemin']
    except Exception as ex:   # noqa: BLE001 — le texte complet reste dans la discussion
        desk.audit('approfondi133_word_echec', {'motif': type(ex).__name__})
        return tr(MESSAGES['word_echec'])


def _dire(desk, fil, texte, sources=()):
    now = desk.now()
    try:
        desk.db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,job_id,created,updated) VALUES(?,'assistant',?,'done',?,NULL,?,?)",
                        (fil, texte, json.dumps(list(sources), ensure_ascii=False), now, now))
        desk.db.execute('UPDATE assistant_threads SET updated=? WHERE id=?', (now, fil))
        desk.db.commit()
    except BaseException:
        if desk.db.in_transaction:
            desk.db.rollback()
        raise

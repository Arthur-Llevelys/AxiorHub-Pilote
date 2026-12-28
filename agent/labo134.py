"""5.6.134 (lot ALRE) : « Laboratoire de recherche » : essayer une recherche sur un dossier sans lancer de rédaction, et comprendre ce qui s'est passé.

L'essai suit exactement le chemin d'une vraie question, sous les droits de la personne qui le demande. Il montre les passages, leur rang avant et après la relecture par
l'IA locale, ce qu'AxiorHub a cherché en plus, le temps de chaque étape et ce que l'IA dit manquer. Une pièce attendue mais absente : l'écran dit à quelle étape elle
s'est perdue. L'essai se fait en tâche de fond ; seul le dernier de chaque personne est montré, à elle seule, et tant que le dossier lui est ouvert."""
import json
import re
import time

from .common import Stop

JOB = 'labo134'
MONTRES = 10
EXTRAIT = 320
PAGE = re.compile(r'\[Page \d+\]')       # repère interne de l'index : la page est déjà dite à côté
ACTIFS = ('pending', 'running', 'suspended', 'cancel_requested')


def lancer(desk, owner, role, mid, question, mode, attendue=''):
    from .pieces131 import autorises
    from .reglages134 import MODES
    question = ' '.join(str(question or '').split())[:600]
    if mid not in autorises(desk, owner) or len(question) < 5:
        raise Stop('question')
    if (dernier(desk, owner) or {}).get('statut') in ACTIFS:
        raise Stop('essai_en_cours')
    return desk.enqueue(JOB, {'matter': mid, 'question': question, 'mode': mode if mode in MODES else 'auto', 'attendue': ' '.join(str(attendue or '').split())[:200],
                              'owner': owner, 'role': role}, priority=0)


def dernier(desk, owner):
    """{'statut', 'demande', 'resultat'} du dernier essai de cette personne, ou None. Dossier fermé depuis : rien n'est rendu."""
    from .pieces131 import autorises
    r = desk.db.execute("SELECT id,status,args,result FROM jobs WHERE kind=? AND json_extract(args,'$.owner')=? ORDER BY id DESC LIMIT 1", (JOB, owner)).fetchone()
    if not r:
        return None
    demande = json.loads(r[2] or '{}')
    if demande.get('matter') not in autorises(desk, owner):
        return None
    try:
        resultat = json.loads(r[3] or '{}')
    except ValueError:
        resultat = {}
    return {'id': r[0], 'statut': r[1], 'demande': demande, 'resultat': resultat if isinstance(resultat, dict) else {}}


def job(desk, args):
    """Une recherche, avec la trace de chaque étape."""
    from . import recherche5695 as R
    from .alre134 import cle
    from .index import DocumentIndex
    from .index134 import actif, avancement
    from .model import Model, routed_config
    from .pieces131 import autorises
    from .reglages134 import plan
    mid, question, owner, role = args['matter'], args['question'], args['owner'], args.get('role')
    if mid not in autorises(desk, owner):
        raise Stop('acces_refuse')
    try:
        modele = Model(routed_config(desk.c, 'assistant'))
    except Stop:
        modele = None
    trace, debut = {}, time.monotonic()
    p = {**plan(desk, modele, True, args.get('mode')), 'trace': trace}
    index = DocumentIndex(desk.c['state_dir'], desk.c.get('rag'), desk.c.get('ollama'))
    try:
        gardes, etat = R._reunis(desk, index, mid, question, modele, None, False, None, R.CANDIDATS, None, owner, role, relire=p)
        avant = {c: n for n, c in reversed(list(enumerate(trace.get('avant') or [], 1)))}
        mots, passages = R._mots(question), []
        for n, g in enumerate(gardes[:MONTRES], 1):
            ligne, meta = g[0], R._meta132(g[0][8])
            passages.append({'rang': n, 'avant': avant.get(cle(g)), 'document': ligne[2], 'page': meta.get('page'),
                             'extrait': ' '.join(PAGE.sub(' ', ligne[7] if g[2] == 'fenetre' else R._extrait(ligne[7], mots)).split())[:EXTRAIT]})
        attendue = _perdue(desk, index, mid, args.get('attendue'), gardes, trace.get('avant') or [])
    finally:
        index.db.close()
    prets, total, longues = avancement(desk, actif(desk.c))
    bilan = trace.get('bilan') or {}
    return {'mode': p['mode'], 'passages': passages, 'trouves': len(gardes), 'reformulations': trace.get('reformulations') or [], 'elements': trace.get('elements') or [],
            'cherches': bilan.get('cherches') or [], 'manque': bilan.get('manque') or [], 'tours': bilan.get('tours', 0), 'relire': bool(p['relire']),
            'entieres': (trace.get('entieres') or {}).get('pieces') or [], 'proches': trace.get('proches', 0), 'proches_restants': trace.get('proches_restants', 0),
            'relecteur': str((getattr(p.get('lecteur'), 'cfg', None) or {}).get('model') or '') if p['relire'] else '',
            'temps': {'recherche': trace.get('recherche_s', 0), 'liste': trace.get('liste_s'), 'relecture': trace.get('relecture_s'), 'entieres': trace.get('entieres_s'), 'proches': trace.get('proches_s') if trace.get('proches') else None, 'total': round(time.monotonic() - debut, 1)},
            'sens': not etat.get('erreur_semantique'), 'index': [prets, total, longues], 'attendue': attendue}


def _perdue(desk, index, mid, nom, gardes, avant):
    """Où est la pièce attendue ? [(nom, étape, rang)] ; étape : devant, derriere, relecture, dossier, retiree, lecture, absente."""
    from .common import fold
    from .recherche5695 import pieces_ecartees
    vise = fold(str(nom or ''))
    if len(vise) < 2:
        return []
    ecartees, court = pieces_ecartees(desk, mid), lambda c: str(c).rsplit('/', 1)[-1]
    connues = {c: s for s, c in index.db.execute('SELECT DISTINCT source_id,path FROM knowledge_chunks WHERE matter=?', (mid,))}
    out = []
    for chemin in sorted(c for c in connues if vise in fold(court(c)))[:3]:
        rang = next((n for n, g in enumerate(gardes, 1) if g[0][1] == connues[chemin]), 0)
        if chemin in ecartees:
            out.append((court(chemin), 'retiree', 0))
        elif rang:
            out.append((court(chemin), 'devant' if rang <= MONTRES else 'derriere', rang))
        else:
            out.append((court(chemin), 'relecture' if any(c[0] == connues[chemin] for c in avant) else 'dossier', 0))
    if not out:
        from .etatdoc56117 import etats_dossier
        etats = etats_dossier(desk, mid, index, avec_signalements=False)
        out = [(court(c), 'lecture', 0) for c in sorted(etats) if vise in fold(court(c))][:3] or [(str(nom), 'absente', 0)]
    return out


ETAPES = {'devant': 'Trouvée. Rang :', 'derriere': 'Trouvée, mais loin derrière. Essayez « Haute fiabilité » ou les mots exacts de la pièce. Rang :',
          'relecture': 'Trouvée par la recherche, puis écartée par la relecture. Précisez la question.',
          'dossier': 'La pièce est dans l’index, mais aucun de ses passages n’a été retenu. Essayez avec les mots de la pièce.',
          'retiree': 'Vous avez retiré cette pièce des recherches.', 'lecture': 'La pièce est connue, mais son texte n’a pas été lu. Vérifiez sa lecture.',
          'absente': 'Aucune pièce de ce nom dans l’index du dossier.'}


def constats(r):
    """Ce qui a pu faire échouer la recherche, du plus important au moins important. Constats seulement : rien n'est deviné."""
    prets, total, longues = r.get('index') or (0, 0, 0)
    out = []
    if not total:
        out.append('Aucune pièce n’est dans l’index. Lancez la lecture du dossier.')
    if not r.get('sens'):
        out.append('La recherche par le sens n’a pas répondu : seuls les mots ont servi. Vérifiez qu’Ollama est ouvert.')
    if total and prets < total or longues:
        out.append('L’index n’est pas terminé : des passages ne sont pas encore cherchés par le sens.')
    if r.get('mode') in ('equilibre', 'fiable') and not r.get('relire'):
        out.append('Aucune IA locale n’est disponible pour relire : les passages sont dans l’ordre de la recherche.')
    elif r.get('relire') and not r.get('tours') and r.get('trouves', 0) > 1:
        out.append('L’IA locale n’a pas répondu : les passages sont dans l’ordre de la recherche.')
    if not r.get('passages'):
        out.append('Aucun passage trouvé. Essayez avec les mots de la pièce.')
    return out


def html(desk, owner, prefix, essai):
    """Résultat du dernier essai ; ``data-labo134=attente`` tant qu'il tourne (la page se met à jour seule)."""
    from .atelier129 import e
    from .lecture132 import lien_lecture
    from .reglages134 import MODES
    if not essai:
        return '<div id="labo134"></div>'
    d, r, statut = essai['demande'], essai['resultat'], essai['statut']
    tete = '<h3>Dernier essai</h3><p><span>Question :</span> <b translate="no">%s</b></p>' % e(d.get('question', ''))
    if statut in ACTIFS:
        pause = statut == 'suspended'
        return '<div id="labo134" data-labo134="attente">%s<p role="status">%s</p></div>' % (tete, 'L’IA est en pause : l’essai reprendra avec elle.' if pause else 'Recherche en cours. Cette page se met à jour seule.')
    if statut != 'done' or 'passages' not in r:
        return '<div id="labo134">%s<p role="alert">L’essai n’a pas abouti. Vérifiez que l’IA locale est ouverte, puis recommencez.</p></div>' % tete
    out = tete + '<p><span>Mode :</span> %s</p>' % e(MODES.get(r.get('mode'), ''))
    out += ''.join('<p role="status">%s</p>' % x for x in constats(r))
    for nom, etape, rang in r.get('attendue') or ():
        out += '<p class="attendue134"><b translate="no">%s</b> · <span>%s</span>%s</p>' % (e(nom), ETAPES.get(etape, ''), ' %d' % rang if rang else '')
    if r['passages']:
        def ligne(x):
            avant = ('<span>Avant relecture :</span> %d' % x['avant'] if x.get('avant') else '<span>Ajouté par l’IA</span>') if r.get('tours') else ''
            return ('<li><a translate="no" href="%s">%s</a>%s%s<q translate="no">%s</q></li>' % (
                e(lien_lecture(prefix, d['matter'], x['document'], x.get('page'))), e(str(x['document']).rsplit('/', 1)[-1]), ' · <span>page</span> %d' % x['page'] if x.get('page') else '',
                '<small>%s</small>' % avant if avant else '', e(x['extrait'])))
        out += '<h3>Passages trouvés</h3><ol class="passages134">%s</ol>' % ''.join(map(ligne, r['passages']))
    cherches = [*r.get('elements', []), *r.get('cherches', [])]
    if cherches or r.get('reformulations'):
        out += '<h3>Recherches ajoutées</h3><p>Phrases imaginées par l’IA pour chercher. Ce ne sont pas des faits.</p><ul translate="no">%s</ul>' % ''.join(
            '<li>%s</li>' % e(x) for x in dict.fromkeys([*r.get('reformulations', []), *cherches]))
    if r.get('manque'):
        out += '<h3>Ce qui manque peut-être</h3><p>L’IA n’a pas trouvé ces éléments. À vérifier dans le dossier.</p><ul translate="no">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in r['manque'])
    if r.get('proches'):
        out += '<p>ColBERT a proposé <b>%d</b> passages à l’IA.%s</p>' % (r['proches'], ' Le dossier n’est pas encore entièrement préparé : le travail suivant continuera.' if r.get('proches_restants') else '')
    if r.get('entieres'):
        out += '<h3>Pièces lues en entier</h3><ul translate="no">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in r['entieres'])
    t = r.get('temps') or {}
    temps = [(l, t[k]) for k, l in (('recherche', 'Recherche'), ('liste', 'Liste des pièces'), ('relecture', 'Relecture'), ('entieres', 'Lecture entière'), ('proches', 'Comparaison mot à mot'), ('total', 'Total')) if t.get(k) is not None]
    out += '<h3>Temps</h3><ul class="temps134">%s</ul>' % ''.join('<li><span>%s</span> <b>%s s</b></li>' % (l, ('%.1f' % s).replace('.', ',')) for l, s in temps)
    if r.get('relecteur'):
        out += '<p><span>IA qui a relu :</span> <b translate="no">%s</b> · <span>tours :</span> %d</p>' % (e(r['relecteur']), r.get('tours', 0))
    return '<div id="labo134">%s</div>' % out

"""5.6.134 (lot EQ) : mettre à jour un travail déjà rendu par l'équipe, sans tout recommencer.

Une pièce arrive, un montant change : le Rédacteur relit les pièces, nouvelles d'abord, et ne corrige que les phrases touchées. Les délais et les sommes sont recalculés par le programme.
Le document rendu ne bouge jamais : la mise à jour est un nouveau message, avec la liste de ce qui a changé."""
import copy
import difflib
import json
import re
import uuid

from . import equipe134 as Q
from .common import Stop
from .navigation133 import tr

MAX_PRECISION = 1000


def empreintes(desk, index, matter):
    """{chemin: version} des pièces lisibles du dossier, sans nos propres projets ni les pièces retirées."""
    if index is None:
        return {}
    from .passerelle134 import produit_par_axiorhub
    from .recherche5695 import pieces_ecartees
    hors = pieces_ecartees(desk, matter)
    return {p: str(v) for p, v in index.db.execute("SELECT path,etag FROM docs WHERE matter=? AND text<>''", (matter,)) if p not in hors and not produit_par_axiorhub(p)}


def base(contenu, equipe):
    """Ce qu'il faut garder d'un travail rendu pour pouvoir le mettre à jour ; effacé avec la discussion."""
    rendu = contenu.get('rendu')
    if not rendu or not equipe.get('tache'):
        return None
    return {'rendu': rendu, 'droit': contenu.get('droit') or [], 'reperes': contenu.get('reperes') or {}, 'connues': contenu.get('connues') or {},
            'tache': {k: v for k, v in equipe['tache'].items() if k != 'reprise134'}}


def arrivees(connues, actuelles):
    return sorted(p for p, v in actuelles.items() if connues.get(p) != v)


def _index(desk):
    from .index import DocumentIndex
    return DocumentIndex(desk.c['state_dir'])


def _en_cours(desk, ident):
    return desk.db.execute("SELECT 1 FROM equipes134_travaux WHERE reponse IS NULL AND etat IN ('prevu','en_cours','suspendu') AND json_extract(equipe,'$.maj.de')=?", (ident,)).fetchone()


def a_mettre_a_jour(desk, owner, matter):
    """Travaux rendus de cette personne dont le dossier a changé depuis : [{'id','equipe','etat','nouvelles'}]. Aucun nom de pièce."""
    from .recherche5695 import dossiers_masques
    if matter in dossiers_masques(desk):
        return []
    lignes = [r for r in desk.db.execute("SELECT id,equipe,contenu FROM equipes134_travaux WHERE owner=? AND dossier=? AND etat='fait' AND json_type(contenu,'$.base')='object' ORDER BY cree DESC LIMIT 3",
                                         (owner, matter)) if not _en_cours(desk, r['id'])]
    if not lignes:
        return []
    index = _index(desk)
    try:
        actuelles = empreintes(desk, index, matter)
    finally:
        index.db.close()
    out = [{'id': r['id'], 'equipe': json.loads(r['equipe'])['nom'], 'etat': 'nouvelles', 'nouvelles': len(arrivees(json.loads(r['contenu'])['base']['connues'], actuelles))} for r in lignes]
    return [x for x in out if x['nouvelles']]


def _demande(desk, tache):
    from .fils134 import fils
    m = fils(desk).execute("SELECT content FROM assistant_messages WHERE id=? AND thread_id=? AND role='user'", (int(tache.get('message133') or 0), str(tache.get('fil133') or ''))).fetchone()
    if not m:
        raise Stop('equipe134_maj_absente')
    return (Q.lire_demande(m['content']) or ('', m['content']))[1]


def lancer(desk, owner, matter, ident, precision=''):
    """Une tâche neuve, avec les droits d'aujourd'hui ; dite dans la discussion d'origine."""
    from .fils134 import dire
    from .membres5650 import ai_denied, viewer_hidden
    Q.ensure_schema(desk)
    r = desk.db.execute("SELECT * FROM equipes134_travaux WHERE id=? AND owner=? AND dossier=? AND etat='fait'", (str(ident), owner, matter)).fetchone()
    garde = json.loads(r['contenu'] or '{}').get('base') if r else None
    if not garde:
        raise Stop('equipe134_maj_absente')
    if _en_cours(desk, r['id']):
        raise Stop('equipe134_maj_en_cours')
    demande = _demande(desk, garde['tache'])
    index, precision = _index(desk), ' '.join(str(precision or '').split())[:MAX_PRECISION]
    try:
        neuves = arrivees(garde['connues'], empreintes(desk, index, matter))
    finally:
        index.db.close()
    if not neuves and len(precision) < 8:
        raise Stop('equipe134_maj_rien')
    eq = json.loads(r['equipe'])
    agents = [a for a in eq['agents'] if a['role'] == 'redacteur'] + [a for a in eq['agents'] if a['role'] == 'citations'][:1]
    neuf, quand = 'et-' + uuid.uuid4().hex[:16], desk.now()
    tache = {**garde['tache'], 'travail134': neuf, 'masques': sorted(viewer_hidden()), 'vue_ia': sorted(ai_denied())}
    lignes = [tr('Je mets à jour ce travail. Seules les phrases concernées changeront.')]
    if neuves:
        lignes.append(tr('Pièces arrivées ou modifiées : %s.') % (' ; '.join(p.rsplit('/', 1)[-1] for p in neuves[:8]) + (' ; … (%d)' % len(neuves) if len(neuves) > 8 else '')))
    if precision:
        lignes.append(tr('Votre précision : « %s »') % precision)
    message = dire(desk, r['fil'], '\n\n'.join(lignes))
    maj = {'de': r['id'], 'demande': demande, 'arrivees': neuves, 'precision': precision, 'base': {k: garde[k] for k in ('rendu', 'droit', 'reperes')}}
    desk.db.execute('INSERT INTO equipes134_travaux(id,owner,fil,message,dossier,equipe,etat,cree,modifie) VALUES(?,?,?,?,?,?,?,?,?)',
                    (neuf, owner, r['fil'], message, matter, json.dumps({'nom': eq['nom'], 'agents': agents, 'tache': tache, 'maj': maj}, ensure_ascii=False), 'prevu', quand, quand))
    desk.db.commit()
    desk.enqueue(Q.TRAVAIL, tache)
    desk.audit('equipe134_mise_a_jour', {'travail': neuf, 'de': r['id'], 'pieces': len(neuves), 'par': owner})
    return neuf


def question(maj, demande):
    """La demande d'origine, avec ce qui a changé : les pièces nouvelles sont nommées, donc retrouvées."""
    if not maj:
        return demande
    out = [demande]
    if maj['arrivees']:
        out.append('Pièces arrivées ou modifiées depuis : %s.' % ' ; '.join(p.rsplit('/', 1)[-1] for p in maj['arrivees'][:12]))
    if maj['precision']:
        out.append('Précision de l’avocat : %s' % maj['precision'])
    return '\n\n'.join(out)


def _phrases(texte):
    return [p.strip() for p in re.split(r'(?<=[.;!?])\s+|\n+', str(texte)) if p.strip()]


def changements(avant, apres):
    """[(phrase d'avant, phrase d'après)] : constaté sur les deux textes, jamais demandé à l'IA."""
    a, b, out = _phrases(avant), _phrases(apres), []
    for geste, i, j, k, m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if geste != 'equal':
            out.append((' '.join(a[i:j]), ' '.join(b[k:m])))
    return out


def corriger(t, a, v):
    """À la place de la rédaction : les pièces relues, un relevé neuf des sommes et des délais, puis des retouches, contrôlées comme toutes les autres."""
    from . import travail133 as T, verifs134 as V
    maj, r = t.maj, Q._relu(copy.deepcopy(t.maj['base']['rendu']))      # noqa: SLF001
    avant = r['texte']
    t.rendu = r
    try:
        Q._projet_permis(t, v)      # noqa: SLF001 — 5.6.135 : un projet écrit ici avec les notes internes ne part pas chez une IA externe s'il en livre une
    except Stop:
        t.rendu = None
        raise
    lues = t.pieces(v, len(avant) + sum(len(d['texte']) + len(d['titre']) for d in t.droit))
    if not lues:
        raise Stop('equipe134_sans_piece')
    chemins = {s['id']: s.get('path') for s in t.sources}
    neuves = [p for p in lues if chemins.get(p['source']) in maj['arrivees']]
    non_lues = [p.rsplit('/', 1)[-1] for p in maj['arrivees'] if p not in {chemins.get(x['source']) for x in neuves}]
    if not neuves and not maj['precision']:
        raise Stop('equipe134_maj_non_lue')
    pieces = lues + Q._comme_pieces(t.droit)      # noqa: SLF001
    reference = t.consigne + '\n' + '\n'.join(p['titre'] + '\n' + p['texte'] for p in pieces)
    releve = v(*T.invite_releve(t.consigne, pieces, ''), T.SCHEMA_RELEVE)
    calculs = T.completer_calculs(T.lire_calculs(releve, reference), '', reference)
    calculs = [c for c in calculs if not V.operandes_inconnus([c], reference)]
    anciens = [c for c in dict.fromkeys([*r.get('calculs_equipe', []), *r['calculs']]) if c not in calculs and not V.operandes_inconnus([c], reference)]      # une somme changée n'est plus tenue pour juste
    r.update(exigences=T.lire_exigences(releve), calculs=calculs + anciens, calculs_equipe=[], controle={}, contradictions=[], contradicteur=None, relecture=[], refaits=[], ecartes=[], repris=False,
             reserve=len(avant), vu=sorted(Q._sources(lues)), lues=[[p['id'], p['titre'], p['source']] for p in lues], rapide=not v.plan['controle'])      # noqa: SLF001
    t.rendu, t._corpus = r, lues      # noqa: SLF001
    relire, controler, _ = t.relecture()
    r.update(relire(avant))
    demandes = ['La pièce %s « %s » est arrivée ou a changé depuis ce travail. Corrige les phrases du projet qu’elle rend fausses ou incomplètes : le fait lui-même, puis chaque date, somme ou total qui en '
                'dépend. Ne touche à aucune autre phrase.' % (p['id'], p['titre']) for p in neuves]
    if maj['precision']:
        demandes.append('L’avocat précise : « %s ». Corrige les phrases du projet que cela change, avec les sommes, dates et totaux qui en dépendent. Ne touche à aucune autre phrase.' % maj['precision'])
    for tour in range(Q.MAX_RETOURS):
        posees = t.poser(v(*T.invite_reprise(t.consigne, t.corpus(), r['exigences'], r['texte'], r['controle'], r['a_verifier'], r['calculs'], r['constats'], demandes), T.SCHEMA_REPRISE))
        if v.plan['controle'] and r['exigences']:
            r['controle'] = controler(r)
        if not posees or tour + 1 == Q.MAX_RETOURS or not (r['a_verifier'] or any(e in T.A_CORRIGER for e, _ in r['controle'].values())):
            break
        demandes = []
    faits = changements(avant, r['texte'])
    t.inchange = not faits
    lignes = [tr('Phrases changées : %d.') % len(faits)] + ['« %s » → « %s »' % (x[:220], y[:260]) for x, y in faits[:12]]
    if non_lues:
        lignes.append(tr('Pièces nouvelles non lues : %s.') % ' ; '.join(non_lues[:8]))
    return {'lignes': lignes, 'vu': r['vu']}

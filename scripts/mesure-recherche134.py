"""5.6.134 : la recherche rend-elle le bon passage, et TOUS les passages indispensables ?

    python scripts/mesure-recherche134.py [--jeu 134] [--code DOSSIER] [--ia qwen3:8b] [--relire gemma4:26b] [--lus 40] [--cache f.sqlite] [--json f.json]

Quatre dossiers fictifs de cent pièces, jamais employés pour régler : se regarde une seule fois, à la fin. ``--code`` mesure une autre version
d'AxiorHub (dossier de ses sources) avec les mêmes questions. Ollama du poste seulement. Mesures : bon passage dans les 3, 10, 40 et 60 premiers,
rang réciproque moyen (MRR), gain cumulé normalisé dans les 10 premiers (nDCG), tous les passages indispensables réunis, et durées.
"""
import argparse
import importlib.util
import json
import math
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time
from urllib.parse import urlsplit

ICI = Path(__file__).resolve().parent
RANGS = (1, 3, 5, 10, 20, 40, 60)


def module(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, str(fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def bilan(lignes, cle):
    """``cle`` : 'recherche', 'reunie' ou 'relue'. Chaque ligne porte, pour chaque passage attendu, son rang (0 : absent)."""
    un = [x[cle][0] for x in lignes if x['genre'] != 'plusieurs']
    tous = [x[cle] for x in lignes if x['genre'] == 'plusieurs']
    gain = lambda r: 1 / math.log2(r + 1) if 0 < r <= 10 else 0   # noqa: E731
    ideal = lambda n: sum(1 / math.log2(i + 1) for i in range(1, n + 1))   # noqa: E731
    out = {'questions': len(lignes)}
    if un:
        out['un_passage'] = {'n': len(un), **{'dans_%d' % k: sum(0 < r <= k for r in un) for k in RANGS}, 'mrr': round(statistics.mean(1 / r if r else 0 for r in un), 3)}
    if tous:
        out['indispensables'] = {'n': len(tous), **{'tous_dans_%d' % k: sum(all(0 < r <= k for r in rs) for rs in tous) for k in RANGS},
                                 'passages': sum(map(len, tous)), **{'passages_dans_%d' % k: sum(0 < r <= k for rs in tous for r in rs) for k in RANGS}}
    if lignes:
        out['ndcg_10'] = round(statistics.mean(sum(gain(r) for r in x[cle]) / ideal(len(x[cle])) for x in lignes), 3)
    return out


def main():   # noqa: C901
    p = argparse.ArgumentParser()
    p.add_argument('--jeu', default='134', help='132, 133, 134, 134b, ou le chemin d’un jeu gardé hors du dépôt')
    p.add_argument('--moitie', default='jugement')
    p.add_argument('--code', default=str(ICI.parent))
    p.add_argument('--embeddings', default='qwen3-embedding:0.6b')
    p.add_argument('--ia', default='', help='reformulation de la question')
    p.add_argument('--relire', default='', help='IA qui relit les passages')
    p.add_argument('--lus', type=int, default=0)
    p.add_argument('--pieces', default='', help='IA qui lit la liste des pièces et dit lesquelles ouvrir (pieces134)')
    p.add_argument('--questions', default='', help='identifiants séparés par des virgules : essai court')
    p.add_argument('--tours', type=int, default=1, help='recherches au plus : une seule relecture (1) ou plusieurs tours (3 dans le logiciel)')
    p.add_argument('--etapes', action='store_true', help='mesure aussi la relecture sans la liste des pièces, puis avec un seul tour')
    p.add_argument('--entieres', type=int, default=0, help='longues pièces lues en entier après la relecture (entiere134)')
    p.add_argument('--mots', default='', help='dossier du modèle ColBERT déjà préparé (colbert134) : mesure la chaîne avec et sans ses passages ; ses empreintes y restent')
    p.add_argument('--fenetre', type=int, default=32768)
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--dossiers', default='')
    p.add_argument('--cache', default=':memory:')
    p.add_argument('--json', default='')
    p.add_argument('--preparer', action='store_true', help='calculer les empreintes, sans poser aucune question')
    a = p.parse_args()
    if urlsplit(a.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('Ollama du poste seulement.')
    sys.path.insert(0, a.code)
    P, banc = module('mesure133', ICI / 'mesure-passages133.py'), module('banc5695', ICI / 'mesure-recherche.py')
    sys.path[:] = [a.code] + [x for x in sys.path if x not in (a.code, str(ICI.parent))]
    jeu = module('jeu', Path(a.jeu) if a.jeu.endswith('.py') else ICI / ('jeu_essai%s.py' % a.jeu)).generer()
    from agent import passages133, recherche5695 as R, reformule132
    from agent.model import Model
    if a.mots:
        from agent import colbert134
        colbert134.base = lambda _etat: Path(a.mots)
    assert Path(R.__file__).resolve().parent.parent == Path(a.code).resolve()
    reformule132.LENTEUR, reformule132.GARDEES = 1e9, 10 ** 6
    plat = lambda t: ' '.join(str(t or '').split())   # noqa: E731
    dossiers = [x for x in a.dossiers.split(',') if x]
    questions = [q for q in jeu['questions'] if q['moitie'] == a.moitie and (not dossiers or q['dossier'] in dossiers) and (not a.questions or q['id'] in a.questions.split(','))]
    lignes, vides = [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        if dossiers:
            jeu = {**jeu, 'documents': [d for d in jeu['documents'] if d['dossier'] in dossiers], 'dossiers': [d for d in jeu['dossiers'] if d['id'] in dossiers]}
        desk, index, _ = banc.charger(tmp, jeu)
        index.ollama, index.rag = {'url': a.url}, {'enabled': True, 'embedding_model': a.embeddings, 'query_timeout_seconds': 60}
        desk.c['rag'] = index.rag
        memoire, t = P.Memoire(index.embedder(), a.cache), time.perf_counter()
        for d in jeu['dossiers']:
            while (r := index.ensure_embeddings(d['id'], 500)).get('pending'):
                if r.get('error'):                       # sans cela, une panne tournerait sans fin
                    raise SystemExit('Empreintes : ' + r['error'])
            while passages133.completer(index, d['id'], 60)['restantes']:
                pass
        print('empreintes neuves', memoire.neufs, 'en %.0f s' % (time.perf_counter() - t), flush=True)
        if a.mots:                                       # empreintes de ColBERT complètes avant la première question, comme les autres
            t = time.perf_counter()
            for d in jeu['dossiers']:
                b = {'restants': 1}
                while b.get('restants'):
                    colbert134.proches(index, d['id'], 'Préparation du dossier avant la mesure', bilan=b)
                    if b.get('panne') or 'tranches' not in b:
                        raise SystemExit('ColBERT : ' + str(b))
            print('empreintes ColBERT en %.0f s' % (time.perf_counter() - t), flush=True)
        ia = lambda nom, ctx: Model({**desk.c.get('ollama', {}), 'provider_type': 'ollama', 'url': a.url, 'model': nom, 'num_ctx': ctx, 'state_dir': str(Path(tmp) / 'ia'),   # noqa: E731
                                     'local_hosts': ['127.0.0.1']}) if nom else None
        modele, relecteur, garde = ia(a.ia, 8192), ia(a.relire, a.fenetre), sqlite3.connect(a.cache)
        garde.execute('CREATE TABLE IF NOT EXISTS reformulations(cle TEXT PRIMARY KEY, textes TEXT)')
        if modele and not a.preparer:                        # la même reformulation pour toutes les versions comparées
            for q in questions:
                cle = a.ia + '|' + q['question']
                r = garde.execute('SELECT textes FROM reformulations WHERE cle=?', (cle,)).fetchone()
                if r is None:
                    r = (json.dumps(reformule132.variantes(modele, q['question']), ensure_ascii=False),)
                    garde.execute('INSERT INTO reformulations VALUES (?,?)', (cle, r[0]))
                    garde.commit()
                reformule132._MEMOIRE[(a.url, a.ia, q['question'])] = json.loads(r[0])
        vus = []
        montrer = lambda q, g: (g[0][2], R._meta132(g[0][8]).get('page'), g[0][7] if g[2] == 'fenetre' else R._extrait(g[0][7], R._mots(q['question'])))   # noqa: E731
        for q in ([] if a.preparer else questions):
            R._CACHE.clear()
            t = time.perf_counter()
            gardes, _ = R._reunis(desk, index, q['dossier'], q['question'], modele, None, False, None, 40, None, None, None)
            ms = (time.perf_counter() - t) * 1000
            montres = [montrer(q, g) for g in gardes]
            vus.append((q, ms, montres, gardes))
        ouvreur = ia(a.pieces, a.fenetre)
        for q, ms, montres, gardes in vus:                           # l'IA qui relit passe ensuite : un seul grand modèle à la fois
            attendus = q.get('indispensables') or [{'document': d, 'passage': q['passage']} for d in q['attendus'][:1]]
            chemins = [set(q['attendus'])] if not q.get('indispensables') else [{x.get('document') or x.get('chemin') or x.get('piece')} for x in attendus]
            rangs = lambda L: [next((i for i, (d, _p, t) in enumerate(L, 1) if d in c and plat(x['passage']) in plat(t)), 0) for x, c in zip(attendus, chemins)]   # noqa: B023, E731
            x = {'id': q['id'], 'dossier': q['dossier'], 'genre': q['genre'], 'langue': q.get('langue', 'fr'), 'cas': q.get('nature_cas', ''), 'ms': round(ms), 'candidats': len(montres)}
            demandees = []
            if ouvreur:
                from agent import pieces134
                t = time.perf_counter()
                gardes, x['elements'] = pieces134.reunir(index, q['dossier'], ouvreur, q['question'], gardes, ouvertes=demandees)
                x['pieces_s'], avant, montres = round(time.perf_counter() - t, 1), montres, [montrer(q, g) for g in gardes]
            if relecteur:
                from agent import relecture134 as L
                L.LUS = a.lus or L.LUS
                t = time.perf_counter()
                nom = lambda m: (str(m[0]).rsplit('/', 1)[-1], *m[1:])   # noqa: E731
                une = lambda L_: [L_[i] for i in L.relire(relecteur, q['question'], [nom(m) for m in L_])]   # noqa: B023, E731
                seules, premier = (une(avant) if a.etapes and ouvreur else None), (une(montres) if a.etapes and a.tours > 1 else None)
                t = time.perf_counter()
                if a.tours > 1:                          # même enchaînement que ``recherche5695._reunis``
                    from agent import alre134

                    def chercher(phrase, q=q):
                        return passages133.approfondir(index, q['dossier'], R._candidats(desk, index, q['dossier'], phrase, None, False, None, 12, acteur=None, role=None, pieces=None)[0], phrase)
                    classes, bilan_ = alre134.conduire(relecteur, q['question'], gardes, chercher, lambda g, q=q: nom(montrer(q, g)), a.tours)
                    relus, x['tours'], x['manque'] = [montrer(q, g) for g in classes], bilan_['tours'], bilan_['manque']
                else:
                    relus = une(montres)
                x['relecture_s'] = round(time.perf_counter() - t, 1)
                if a.entieres:
                    from agent import entiere134
                    t = time.perf_counter()
                    classes = [gardes[i] for i in dict.fromkeys(montres.index(m) for m in relus)] if a.tours == 1 else classes
                    neufs, x['entieres'] = entiere134.trouver(index, q['dossier'], relecteur, q['question'], classes, demandees, a.entieres)
                    comparer = lambda *ajouts: [montrer(q, g) for g in entiere134.comparer(relecteur, q['question'], classes, lambda g: nom(montrer(q, g)), *ajouts)]   # noqa: B023, E731
                    entiers = comparer(neufs)
                    x['entieres_s'] = round(time.perf_counter() - t, 1)
                    if a.mots:                           # une seule lecture des pièces, trois classements : la différence ne vient que de ColBERT
                        t = time.perf_counter()
                        voisins = colbert134.proches(index, q['dossier'], q['question'], dabord=[g[0][1] for g in classes], bilan=x.setdefault('bilan_mots', {}))
                        x['mots_s'] = round(time.perf_counter() - t, 1)
                        ajoutes, tout = comparer(voisins), comparer(neufs, voisins)
            if not q['attendus']:
                vides.append(x)
                continue
            x['recherche'] = rangs(avant if ouvreur else montres)
            if a.mots and not relecteur:
                x['mots_seuls'] = rangs([montrer(q, g) for g in colbert134.proches(index, q['dossier'], q['question'], dabord=[g[0][1] for g in gardes], bilan=x.setdefault('bilan_mots', {}))])
            if ouvreur:
                x['reunie'] = rangs(montres)
            if relecteur:
                x['relue'] = rangs(relus)
                if a.entieres:
                    x['entiere'] = rangs(entiers)
                    if a.mots:
                        x['mots'], x['entiere_mots'] = rangs(ajoutes), rangs(tout)
                x.update({k: rangs(v) for k, v in (('relue_sans_liste', seules), ('relue_un_tour', premier)) if v is not None})
            print(json.dumps(x, ensure_ascii=False), flush=True)
            lignes.append(x)
        garde.close()
        memoire.db.close()
        index.db.close()
        desk.db.close()
    resume = {}
    for cle in ('recherche', 'reunie', 'relue_sans_liste', 'relue_un_tour', 'relue', 'mots_seuls', 'mots', 'entiere', 'entiere_mots'):
        if lignes and cle in lignes[0]:
            resume[cle] = {'ensemble': bilan(lignes, cle), **{'%s:%s' % (c, v): bilan([x for x in lignes if x[c] == v], cle) for c in ('genre', 'langue') for v in sorted({x[c] for x in lignes})}}
            print(cle, json.dumps(resume[cle]['ensemble'], ensure_ascii=False), flush=True)
    if lignes:
        d = [x['ms'] for x in lignes]
        resume['durees'] = {'recherche_mediane_ms': statistics.median(d), 'recherche_95_ms': sorted(d)[int(.95 * (len(d) - 1))]}
        if 'pieces_s' in lignes[0]:
            resume['durees']['pieces_mediane_s'] = statistics.median(x['pieces_s'] for x in lignes)
        if 'relecture_s' in lignes[0]:
            resume['durees']['relecture_mediane_s'] = statistics.median(x['relecture_s'] for x in lignes)
        if 'entieres_s' in lignes[0]:
            resume['durees']['entieres_mediane_s'] = statistics.median(x['entieres_s'] for x in lignes)
        print(resume['durees'], flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps({'reglages': vars(a), 'resume': resume, 'lignes': lignes, 'sans_reponse': vides}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()

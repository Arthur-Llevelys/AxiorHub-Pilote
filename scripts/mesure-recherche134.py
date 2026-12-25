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
    """``cle`` : 'recherche' ou 'relue'. Chaque ligne porte, pour chaque passage attendu, son rang (0 : absent)."""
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
    p.add_argument('--jeu', default='134', choices=('132', '133', '134'))
    p.add_argument('--moitie', default='jugement')
    p.add_argument('--code', default=str(ICI.parent))
    p.add_argument('--embeddings', default='qwen3-embedding:0.6b')
    p.add_argument('--ia', default='', help='reformulation de la question')
    p.add_argument('--relire', default='', help='IA qui relit les passages')
    p.add_argument('--lus', type=int, default=0)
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
    jeu = module('jeu', ICI / ('jeu_essai%s.py' % a.jeu)).generer()
    from agent import passages133, recherche5695 as R, reformule132
    from agent.model import Model
    assert Path(R.__file__).resolve().parent.parent == Path(a.code).resolve()
    reformule132.LENTEUR, reformule132.GARDEES = 1e9, 10 ** 6
    plat = lambda t: ' '.join(str(t or '').split())   # noqa: E731
    dossiers = [x for x in a.dossiers.split(',') if x]
    questions = [q for q in jeu['questions'] if q['moitie'] == a.moitie and (not dossiers or q['dossier'] in dossiers)]
    lignes, vides = [], []
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        if dossiers:
            jeu = {**jeu, 'documents': [d for d in jeu['documents'] if d['dossier'] in dossiers], 'dossiers': [d for d in jeu['dossiers'] if d['id'] in dossiers]}
        desk, index, _ = banc.charger(tmp, jeu)
        index.ollama, index.rag = {'url': a.url}, {'enabled': True, 'embedding_model': a.embeddings, 'query_timeout_seconds': 60}
        desk.c['rag'] = index.rag
        memoire, t = P.Memoire(index.embedder(), a.cache), time.perf_counter()
        for d in jeu['dossiers']:
            while index.ensure_embeddings(d['id'], 500).get('pending'):
                pass
            while passages133.completer(index, d['id'], 60)['restantes']:
                pass
        print('empreintes neuves', memoire.neufs, 'en %.0f s' % (time.perf_counter() - t), flush=True)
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
        for q in ([] if a.preparer else questions):
            R._CACHE.clear()
            t = time.perf_counter()
            gardes, _ = R._reunis(desk, index, q['dossier'], q['question'], modele, None, False, None, 40, None, None, None)
            ms = (time.perf_counter() - t) * 1000
            montres = []
            for l, _n, prov in gardes:
                texte = l[7] if prov == 'fenetre' else R._extrait(l[7], R._mots(q['question']))
                montres.append((l[2], R._meta132(l[8]).get('page'), texte))
            vus.append((q, ms, montres))
        for q, ms, montres in vus:                           # l'IA qui relit passe ensuite : un seul grand modèle à la fois
            attendus = q.get('indispensables') or [{'document': d, 'passage': q['passage']} for d in q['attendus'][:1]]
            chemins = [set(q['attendus'])] if not q.get('indispensables') else [{x.get('document') or x.get('chemin') or x.get('piece')} for x in attendus]
            rangs = lambda L: [next((i for i, (d, _p, t) in enumerate(L, 1) if d in c and plat(x['passage']) in plat(t)), 0) for x, c in zip(attendus, chemins)]   # noqa: B023, E731
            x = {'id': q['id'], 'dossier': q['dossier'], 'genre': q['genre'], 'langue': q.get('langue', 'fr'), 'cas': q.get('nature_cas', ''), 'ms': round(ms), 'candidats': len(montres)}
            if relecteur:
                from agent import relecture134 as L
                L.LUS = a.lus or L.LUS
                t = time.perf_counter()
                ordre = L.relire(relecteur, q['question'], [(str(d).rsplit('/', 1)[-1], pg, tx) for d, pg, tx in montres])
                x['relecture_s'] = round(time.perf_counter() - t, 1)
            if not q['attendus']:
                vides.append(x)
                continue
            x['recherche'] = rangs(montres)
            if relecteur:
                x['relue'] = rangs([montres[i] for i in ordre])
            lignes.append(x)
        garde.close()
        memoire.db.close()
        index.db.close()
        desk.db.close()
    resume = {}
    for cle in ('recherche', 'relue'):
        if lignes and cle in lignes[0]:
            resume[cle] = {'ensemble': bilan(lignes, cle), **{'%s:%s' % (c, v): bilan([x for x in lignes if x[c] == v], cle) for c in ('genre', 'langue') for v in sorted({x[c] for x in lignes})}}
            print(cle, json.dumps(resume[cle]['ensemble'], ensure_ascii=False), flush=True)
    if lignes:
        d = [x['ms'] for x in lignes]
        resume['durees'] = {'recherche_mediane_ms': statistics.median(d), 'recherche_95_ms': sorted(d)[int(.95 * (len(d) - 1))]}
        if 'relecture_s' in lignes[0]:
            resume['durees']['relecture_mediane_s'] = statistics.median(x['relecture_s'] for x in lignes)
        print(resume['durees'], flush=True)
    if a.json:
        Path(a.json).write_text(json.dumps({'reglages': vars(a), 'resume': resume, 'lignes': lignes, 'sans_reponse': vides}, ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()

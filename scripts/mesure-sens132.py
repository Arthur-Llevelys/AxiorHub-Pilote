"""5.6.132 : ce que la recherche par le sens (empreintes calculées sur le poste) ajoute à la recherche par mots.

    python scripts/mesure-sens132.py [--modele qwen3-embedding:0.6b] [--ia qwen3:8b] [--url http://127.0.0.1:11434] [--moitie reglage|jugement]
                                     [--cache fichier.sqlite] [--json fichier]

Questions et pièces fictives. Ollama du poste seulement (adresse de bouclage exigée). ``--cache`` garde les empreintes d'une mesure à l'autre ;
``--ia`` ajoute la question reformulée. La moitié « jugement » se regarde une fois, à la fin.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import sqlite3
import statistics
import sys
import tempfile
import time
from urllib.parse import urlsplit

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--modele', default='qwen3-embedding:0.6b')
    p.add_argument('--ia', default='')
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--moitie', default='reglage', choices=('reglage', 'jugement'))
    p.add_argument('--cache', default=':memory:')
    p.add_argument('--json', default='')
    a = p.parse_args()
    if urlsplit(a.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('Ollama du poste seulement.')
    spec = importlib.util.spec_from_file_location('mesure132', str(ICI / 'mesure-recherche132.py'))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    banc, jeu = M.module('banc5695', ICI / 'mesure-recherche.py'), M.module('jeu132', ICI / 'jeu_essai132.py').generer()
    from agent import recherche5695, reformule132
    from agent.index import _labelled
    from agent.model import Model
    reformule132.LENTEUR = 1e9   # mesure : aucune question n'est sautée
    questions = [q for q in jeu['questions'] if q['moitie'] == a.moitie and q['attendus']]
    garde = sqlite3.connect(a.cache)
    garde.execute('CREATE TABLE IF NOT EXISTS empreintes(cle TEXT PRIMARY KEY, vecteur TEXT)')
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        desk, index, _ = banc.charger(tmp, jeu)
        index.ollama = {'url': a.url}
        rag = {'enabled': True, 'embedding_model': a.modele, 'query_timeout_seconds': 30}
        index.rag = rag
        lignes = index.db.execute('SELECT matter,source_id,chunk_no,text,path,kind FROM knowledge_chunks').fetchall()
        cle = lambda t: sha256((a.modele + '\0' + t).encode('utf-8')).hexdigest()   # noqa: E731
        textes = {cle(t): t for t in (_labelled(r[3], r[4], r[5]) for r in lignes)}
        connus = dict(garde.execute('SELECT cle,vecteur FROM empreintes'))
        neufs = [k for k in textes if k not in connus]
        depart = time.perf_counter()
        for i in range(0, len(neufs), 64):
            lot = neufs[i:i + 64]
            for k, v in zip(lot, index.embedder().embed([textes[k] for k in lot])):
                connus[k] = json.dumps(v, separators=(',', ':'))
                garde.execute('INSERT OR REPLACE INTO empreintes VALUES (?,?)', (k, connus[k]))
            garde.commit()
        duree = time.perf_counter() - depart
        print('passages', len(lignes), '| empreintes calculées', len(neufs), 'en %.0f s' % duree, flush=True)
        index.db.executemany('INSERT OR REPLACE INTO knowledge_embeddings VALUES (?,?,?,?,?)',
                             [(r[0], r[1], r[2], a.modele, connus[cle(_labelled(r[3], r[4], r[5]))]) for r in lignes])
        index.db.commit()
        modele = None
        if a.ia:
            cfg = {**desk.c.get('ollama', {}), 'provider_type': 'ollama', 'url': a.url, 'model': a.ia, 'num_ctx': 8192, 'state_dir': str(Path(tmp) / 'ia'), 'local_hosts': ['127.0.0.1']}
            modele = Model(cfg)
            with ThreadPoolExecutor(2) as ex:
                list(ex.map(lambda q: reformule132.variantes(modele, q['question']), questions))
        essais = [('mots', {}, None), ('mots+sens', rag, None)] + ([('mots+ia', {}, modele), ('tout', rag, modele)] if modele else [])
        rows, temps, erreurs = [], {n: [] for n, _, _ in essais}, 0
        for q in questions:
            x = {'id': q['id'], 'genre': q['genre'], 'question': q['question']}
            for nom, reglage, m in essais:
                index.rag = reglage
                t = time.perf_counter()
                trouves, erreur = recherche5695.classeur(desk, modele=m)(index, {'id': q['dossier']}, [q['question']], limit=10)
                temps[nom].append(time.perf_counter() - t)
                erreurs += bool(erreur)
                docs = list(dict.fromkeys(r[2] for r, _s in trouves))
                x[nom] = [any(d in q['attendus'] for d in docs[:n]) for n in (1, 3, 5)] + [any(r[2] in q['attendus'] and M.plat(q['passage']) in M.plat(r[7]) for r, _s in trouves)]
            rows.append(x)
        index.db.close()
        desk.db.close()
    sortie = {}
    for genre in ['ensemble', *sorted({x['genre'] for x in rows})]:
        g = [x for x in rows if genre in ('ensemble', x['genre'])]
        sortie[genre] = {n: [round(statistics.mean(x[n][i] for x in g), 3) for i in range(4)] for n, _, _ in essais}
        print('%-12s n=%-3d' % (genre, len(g)), ' | '.join('%s 1er %.2f 5 %.2f passage %.2f' % (n, v[0], v[2], v[3]) for n, v in sortie[genre].items()))
    print('erreurs', erreurs, '| médiane', {n: round(statistics.median(t), 3) for n, t in temps.items()}, 's')
    if a.json:
        Path(a.json).write_text(json.dumps({'resume': sortie, 'lignes': rows}, ensure_ascii=False, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()

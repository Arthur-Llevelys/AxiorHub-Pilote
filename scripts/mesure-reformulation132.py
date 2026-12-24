"""5.6.132 : ce que la reformulation par l'IA locale (agent/reformule132.py) change aux pièces remises à l'assistant.

    python scripts/mesure-reformulation132.py --ia qwen3:8b [--url http://127.0.0.1:11434] [--moitie reglage|jugement] [--json fichier]

Questions et pièces fictives. Ollama du poste seulement (adresse de bouclage exigée). Compter trois secondes par question.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import importlib.util
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time
from urllib.parse import urlsplit

ICI = Path(__file__).resolve().parent
sys.path.insert(0, str(ICI.parent))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--ia', required=True)
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--moitie', default='reglage', choices=('reglage', 'jugement'))
    p.add_argument('--json', default='')
    a = p.parse_args()
    if urlsplit(a.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('Ollama du poste seulement.')
    spec = importlib.util.spec_from_file_location('mesure132', str(ICI / 'mesure-recherche132.py'))
    M = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(M)
    banc, jeu = M.module('banc5695', ICI / 'mesure-recherche.py'), M.module('jeu132', ICI / 'jeu_essai132.py').generer()
    from agent import recherche5695, reformule132
    from agent.model import Model
    reformule132.LENTEUR = 1e9   # mesure : aucune question n'est sautée
    questions = [q for q in jeu['questions'] if q['moitie'] == a.moitie and q['attendus']]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        desk, index, _ = banc.charger(tmp, jeu)
        cfg = {**desk.c.get('ollama', {}), 'provider_type': 'ollama', 'url': a.url, 'model': a.ia, 'num_ctx': 8192, 'state_dir': str(Path(tmp) / 'ia'), 'local_hosts': ['127.0.0.1']}
        modele = Model(cfg)
        reformule132.variantes(modele, 'Une première question pour charger le modèle en mémoire ?')

        def demander(q):
            t = time.perf_counter()
            return len(reformule132.variantes(modele, q['question'])), time.perf_counter() - t
        with ThreadPoolExecutor(2) as ex:
            faits = list(ex.map(demander, questions))
        lignes = []
        for q, (nombre, duree) in zip(questions, faits):
            x = {'id': q['id'], 'genre': q['genre'], 'textes': nombre, 's': round(duree, 2)}
            for nom, m in (('avant', None), ('apres', modele)):
                rows, _ = recherche5695.classeur(desk, modele=m)(index, {'id': q['dossier']}, [q['question']], limit=10)
                docs = list(dict.fromkeys(r[2] for r, _s in rows))
                x[nom] = [any(d in q['attendus'] for d in docs[:n]) for n in (1, 3, 5)] + [any(r[2] in q['attendus'] and M.plat(q['passage']) in M.plat(r[7]) for r, _s in rows)]
            lignes.append(x)
        index.db.close()
        desk.db.close()
    sortie = {}
    for genre in ['ensemble', *sorted({x['genre'] for x in lignes})]:
        g = [x for x in lignes if genre in ('ensemble', x['genre'])]
        sortie[genre] = {'questions': len(g), **{nom: dict(zip(('premier', 'trois', 'cinq', 'passage'), (round(statistics.mean(x[nom][i] for x in g), 3) for i in range(4)))) for nom in ('avant', 'apres')}}
        print(genre, json.dumps(sortie[genre]))
    durees = sorted(x['s'] for x in lignes)
    print('sans reformulation :', sum(not x['textes'] for x in lignes), '| médiane', durees[len(durees) // 2], 's | max', durees[-1], 's (deux questions à la fois)')
    if a.json:
        Path(a.json).write_text(json.dumps({'resume': sortie, 'lignes': lignes}, ensure_ascii=False, indent=1), encoding='utf8')


if __name__ == '__main__':
    main()

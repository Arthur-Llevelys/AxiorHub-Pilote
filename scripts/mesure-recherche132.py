"""5.6.132 (lot RE) : la recherche sur de longs dossiers fictifs (900 pièces, 162 questions), genre par genre.

    python scripts/mesure-recherche132.py [--racine DOSSIER] [--moitie reglage|jugement] [--json fichier] [--details]

``--racine`` : code à mesurer (une version précédente, par exemple). La moitié « reglage » sert à régler ; « jugement » se regarde une fois, à la fin.
Aucun modèle, aucun réseau : la recherche par mots seule, celle de tous les ordinateurs du cabinet.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import re
import statistics
import sys
import tempfile
import time

ICI = Path(__file__).resolve().parent


def module(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, str(fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def plat(texte):
    return re.sub(r'\s+', ' ', str(texte or '')).strip()


def mesurer(racine, moitie='reglage', limite=10):
    banc, jeu = module('banc5695', ICI / 'mesure-recherche.py'), module('jeu132', ICI / 'jeu_essai132.py').generer()
    racine = Path(racine).resolve()
    sys.path.insert(0, str(racine))      # après le banc, qui place son propre dépôt en tête
    import agent
    if Path(agent.__file__).resolve().parents[1] != racine:
        raise SystemExit('Code mesuré : %s, et non %s' % (agent.__file__, racine))
    questions = [q for q in jeu['questions'] if moitie in ('', q['moitie'])]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        depart = time.perf_counter()
        desk, index, _ = banc.charger(tmp, jeu)
        chargement = time.perf_counter() - depart
        from agent import recherche5695
        lignes = []
        for q in questions:
            t = time.perf_counter()
            trouves, _etat = recherche5695.chercher(desk, q['dossier'], q['question'], limite, index=index)
            ms = (time.perf_counter() - t) * 1000
            documents = list(dict.fromkeys(p['document'] for p in trouves))
            x = {'id': q['id'], 'genre': q['genre'], 'question': q['question'], 'ms': ms, 'premiers': documents[:3], 'rendus': len(trouves)}
            if q['attendus']:
                rang = next((i + 1 for i, d in enumerate(documents) if d in q['attendus']), 0)
                bons = [p for p in trouves if p['document'] in q['attendus'] and plat(q['passage']) in plat(p['extrait'])]
                x.update(attendus=q['attendus'], passage=q['passage'], page_attendue=q.get('page'), rang=rang, rappel5=0 < rang <= 5, premier=rang == 1, rr=1 / rang if rang else 0, extrait=bool(bons),
                         page=any(p.get('page') == q['page'] for p in bons) if q.get('page') else None)
            lignes.append(x)
        index.db.close()
        desk.db.close()
    m = lambda cle, rows: round(statistics.mean(float(r[cle]) for r in rows), 3) if rows else None   # noqa: E731
    genres = {}
    for g in ['ensemble'] + sorted({x['genre'] for x in lignes if 'rang' in x}):
        rows = [x for x in lignes if 'rang' in x and g in ('ensemble', x['genre'])]
        genres[g] = {'n': len(rows), 'rappel_5': m('rappel5', rows), 'premier': m('premier', rows), 'mrr': m('rr', rows), 'extrait': m('extrait', rows), 'page': m('page', [x for x in rows if x['page'] is not None])}
    temps = sorted(x['ms'] for x in lignes)
    return {'racine': Path(racine).name, 'moitie': moitie or 'toutes', 'genres': genres, 'temps_median_ms': round(statistics.median(temps), 1), 'temps_p95_ms': round(temps[int(len(temps) * .95)], 1),
            'chargement_s': round(chargement, 1), 'lignes': lignes}


if __name__ == '__main__':
    a = argparse.ArgumentParser()
    a.add_argument('--racine', default=str(ICI.parent))
    a.add_argument('--moitie', default='reglage', choices=('reglage', 'jugement', ''))
    a.add_argument('--json')
    a.add_argument('--details', action='store_true')
    a = a.parse_args()
    r = mesurer(a.racine, a.moitie)
    if a.json:
        Path(a.json).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
    print(r['racine'], r['moitie'], 'médiane %s ms, p95 %s ms, chargement %s s' % (r['temps_median_ms'], r['temps_p95_ms'], r['chargement_s']))
    for g, v in r['genres'].items():
        print('%-12s' % g, ' '.join('%s=%s' % kv for kv in v.items()))
    if a.details:
        for x in r['lignes']:
            if 'rang' in x and (x['rang'] != 1 or not x['extrait']):
                print(x['id'], x['genre'], 'rang', x['rang'], 'extrait', x['extrait'], '|', x['question'], '|', x['passage'])

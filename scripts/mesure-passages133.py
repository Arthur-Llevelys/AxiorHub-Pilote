"""5.6.133 (lot RAG) : le bon passage d'un long document est-il rendu, et à quel rang ?

    python scripts/mesure-passages133.py [--jeu 132|133] [--moitie reglage|jugement] [--ia qwen3:8b] [--sans-fenetres] [--cache fichier.sqlite] [--json fichier]

Questions et pièces fictives ; Ollama du poste seulement. « 132 reglage » sert à régler ; « 133 jugement » se regarde une fois, à la fin.
Deux sorties mesurées : ``chercher`` (extrait montré à l'avocat) et ``classeur`` (passages joints à la réponse de l'assistant).
"""
import argparse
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


def module(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, str(fichier))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Memoire:
    """Garde les empreintes d'une mesure à l'autre : le modèle n'est sollicité qu'une fois par texte."""

    def __init__(self, embedder, chemin):
        self.e, self.db = embedder, sqlite3.connect(chemin)
        self.db.execute('CREATE TABLE IF NOT EXISTS empreintes(cle TEXT PRIMARY KEY, vecteur TEXT)')
        self.connus, self.neufs, self.reel = dict(self.db.execute('SELECT cle,vecteur FROM empreintes')), 0, embedder.embed
        embedder.embed = self.embed

    def embed(self, textes):
        cle = lambda t: sha256((self.e.model + '\0' + t).encode('utf-8')).hexdigest()   # noqa: E731
        manque = [t for t in dict.fromkeys(textes) if cle(t) not in self.connus]
        for i in range(0, len(manque), 64):
            for t, v in zip(manque[i:i + 64], self.reel(manque[i:i + 64])):
                self.connus[cle(t)] = json.dumps(v, separators=(',', ':'))
                self.db.execute('INSERT OR REPLACE INTO empreintes VALUES (?,?)', (cle(t), self.connus[cle(t)]))
                self.neufs += 1
            self.db.commit()
        return [json.loads(self.connus[cle(t)]) for t in textes]


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--jeu', default='132', choices=('132', '133'))
    p.add_argument('--moitie', default='reglage', choices=('reglage', 'jugement'))
    p.add_argument('--modele', default='qwen3-embedding:0.6b')
    p.add_argument('--ia', default='')
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--sans-fenetres', action='store_true')
    p.add_argument('--mots', action='store_true', help='recherche par les mots seuls')
    p.add_argument('--joints', type=int, default=6, help='passages demandés pour une réponse (réglage habituel : 6)')
    p.add_argument('--cache', default=':memory:')
    p.add_argument('--json', default='')
    p.add_argument('--dossiers', default='', help='mesurer ces dossiers seulement')
    p.add_argument('--regler', default='', help='essais : NOM=valeur,… (constantes de passages133)')
    a = p.parse_args()
    if urlsplit(a.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('Ollama du poste seulement.')
    M = module('mesure132', ICI / 'mesure-recherche132.py')
    banc, jeu = module('banc5695', ICI / 'mesure-recherche.py'), module('jeu', ICI / ('jeu_essai%s.py' % a.jeu)).generer()
    from agent import passages133, recherche5695, reformule132
    from agent.model import Model
    reformule132.LENTEUR, reformule132.GARDEES = 1e9, 10 ** 6
    for r in filter(None, a.regler.split(',')):
        nom, _, v = r.partition('=')
        setattr(passages133, nom, type(getattr(passages133, nom))(v))
    questions = [q for q in jeu['questions'] if q['moitie'] == a.moitie and (not a.dossiers or q['dossier'] in a.dossiers.split(','))]
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        desk, index, _ = banc.charger(tmp, jeu)
        index.ollama, index.rag, modele = {'url': a.url}, {'enabled': not a.mots, 'embedding_model': a.modele, 'query_timeout_seconds': 60}, None
        desk.c['rag'] = index.rag
        if not a.mots:
            memoire = Memoire(index.embedder(), a.cache)
            t = time.perf_counter()
            for d in jeu['dossiers']:
                while index.ensure_embeddings(d['id'], 500).get('pending'):
                    pass
                while not a.sans_fenetres and passages133.completer(index, d['id'], 60)['restantes']:
                    pass
            print('empreintes neuves', memoire.neufs, 'en %.0f s' % (time.perf_counter() - t), 'fenêtres', index.db.execute('SELECT COUNT(*) FROM fenetres133').fetchone()[0], flush=True)
        if a.ia:
            modele = Model({**desk.c.get('ollama', {}), 'provider_type': 'ollama', 'url': a.url, 'model': a.ia, 'num_ctx': 8192, 'state_dir': str(Path(tmp) / 'ia'),
                            'local_hosts': ['127.0.0.1']})
            deja = sqlite3.connect(a.cache)
            deja.execute('CREATE TABLE IF NOT EXISTS reformulations(cle TEXT PRIMARY KEY, textes TEXT)')
            for q in questions:   # une reformulation par question, gardée d'une mesure à l'autre
                cle, memoire_ = a.ia + '|' + q['question'], (a.url, a.ia, q['question'])
                r = deja.execute('SELECT textes FROM reformulations WHERE cle=?', (cle,)).fetchone()
                if r:
                    reformule132._MEMOIRE[memoire_] = json.loads(r[0])
                else:
                    deja.execute('INSERT INTO reformulations VALUES (?,?)', (cle, json.dumps(reformule132.variantes(modele, q['question']), ensure_ascii=False)))
                    deja.commit()
        lignes = []
        for q in questions:
            recherche5695._CACHE.clear()
            t = time.perf_counter()
            vus, _etat = recherche5695.chercher(desk, q['dossier'], q['question'], 10, index=index, modele=modele)
            ms = (time.perf_counter() - t) * 1000
            joints, _ = recherche5695.classeur(desk, modele=modele)(index, {'id': q['dossier']}, [q['question']], limit=a.joints)
            x = {'id': q['id'], 'genre': q['genre'], 'langue': q.get('langue', 'fr'), 'cas': q.get('nature_cas', ''), 'question': q['question'], 'ms': ms, 'rendus': len(vus)}
            if q['attendus']:
                bon = lambda doc, t: doc in q['attendus'] and M.plat(q['passage']) in M.plat(t)   # noqa: E731
                docs = list(dict.fromkeys(v['document'] for v in vus))
                rang = next((i for i, v in enumerate(vus, 1) if bon(v['document'], v['extrait'])), 0)
                x.update(piece5=any(d in q['attendus'] for d in docs[:5]), rang=rang, trois=0 < rang <= 3, dix=0 < rang <= 10,
                         page=(vus[rang - 1].get('page') == q['page']) if rang and q.get('page') else None,
                         joint=any(bon(r[2], r[7]) for r, _s in joints), joint3=any(bon(r[2], r[7]) for r, _s in joints[:3]))
            lignes.append(x)
        index.db.close()
        desk.db.close()
    resume = {}
    pos = [x for x in lignes if 'rang' in x]
    groupes = [('ensemble', pos)] + [(c + ':' + v, [x for x in pos if x[c] == v]) for c in ('genre', 'langue', 'cas') for v in sorted({x[c] for x in pos}) if v]
    for nom, g in groupes:
        pages = [x['page'] for x in g if x['page'] is not None]
        resume[nom] = {'n': len(g), **{k: sum(bool(x[k]) for x in g) for k in ('piece5', 'trois', 'dix', 'joint3', 'joint')}, 'page': '%d/%d' % (sum(pages), len(pages))}
        print('%-22s' % nom, ' '.join('%s=%s' % kv for kv in resume[nom].items()))
    temps = sorted(x['ms'] for x in lignes)
    print('temps médian %.0f ms, 95 %% %.0f ms' % (statistics.median(temps), temps[int(len(temps) * .95)]))
    if a.json:
        Path(a.json).write_text(json.dumps({'reglages': vars(a), 'resume': resume, 'temps': [statistics.median(temps), temps[int(len(temps) * .95)]], 'lignes': lignes},
                                           ensure_ascii=False, indent=1), encoding='utf-8')


if __name__ == '__main__':
    main()

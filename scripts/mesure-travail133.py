"""5.6.133 : compare « rédaction directe » et « rédaction avec exigences et contrôle » sur le banc français, avec une IA locale.

    python scripts/mesure-travail133.py --modele qwen3:14b --juge cogito:14b --sortie DOSSIER [--moitie reglage] [--methodes directe,controlee]

Cas fictifs, moteur Ollama de ce poste seulement (127.0.0.1). Chaque réponse est écrite aussitôt : une mesure interrompue reprend où elle en était.
Le juge est une IA locale : ses verdicts orientent, ils ne valent pas la relecture d'un avocat."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import time
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import banc_travaux56133 as B, travail133 as T   # noqa: E402

HOTE = 'http://127.0.0.1:11434'


class Local:
    def __init__(self, cache, contexte, reflexion=False):
        self.cache, self.contexte, self.reflexion, self.appels, self.secondes = cache, contexte, reflexion, 0, 0.0
        cache.mkdir(parents=True, exist_ok=True)

    def demander(self, modele, systeme, utilisateur, schema=None, jetons=0, penser=False):
        corps = {'model': modele, 'stream': False, 'options': {'temperature': 0, 'seed': 133, 'num_ctx': self.contexte, 'num_predict': jetons or (9000 if penser else 4500)},
                 'messages': [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': utilisateur}], 'keep_alive': '10m'}
        if modele.startswith(('qwen3', 'gemma4')):
            corps['think'] = penser and not schema      # un formulaire imposé coupe la réflexion
        if schema:
            corps['format'] = schema
        cle = hashlib.sha256(json.dumps(corps, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32]
        fichier = self.cache / (cle + '.json')
        if fichier.exists():
            return json.loads(fichier.read_text(encoding='utf-8'))['texte']
        debut = time.monotonic()
        requete = urllib.request.Request(HOTE + '/api/chat', json.dumps(corps).encode(), {'Content-Type': 'application/json'})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(requete, timeout=900) as r:
            rendu = json.loads(r.read())
            texte = rendu['message']['content']
        self.appels += 1
        self.secondes += time.monotonic() - debut
        fichier.write_text(json.dumps({'texte': texte, 'jetons': rendu.get('eval_count'), 'fin': rendu.get('done_reason'), 'secondes': round(time.monotonic() - debut)}, ensure_ascii=False), encoding='utf-8')
        return texte


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--juge', required=True)
    a.add_argument('--sortie', required=True)
    a.add_argument('--moitie', default='reglage', choices=B.MOITIES)
    a.add_argument('--methodes', default='directe,controlee')
    a.add_argument('--travaux', default='')
    a.add_argument('--contexte', type=int, default=12288)
    a.add_argument('--reflexion', action='store_true')
    a.add_argument('--sans-juge', action='store_true')
    x = a.parse_args()
    sortie = Path(x.sortie)
    ia = Local(sortie / 'cache', x.contexte, x.reflexion)
    travaux = [t for t in B.charger(x.moitie) if not x.travaux or t['id'] in x.travaux.split(',')]
    rendus = {}
    for methode in x.methodes.split(','):           # un seul modèle en mémoire à la fois : tout rédiger, puis tout juger
        for t in travaux:
            if methode == 'directe':
                i = B.invite_travail(t)
                rendus[methode, t['id']] = T._propre(ia.demander(x.modele, i['systeme'], i['utilisateur'], penser=x.reflexion))
                (sortie / ('%s-%s.json' % (t['id'], methode))).write_text(json.dumps({'texte': rendus[methode, t['id']]}, ensure_ascii=False, indent=1), encoding='utf-8')
            else:
                def appeler(s, u, f):
                    return ia.demander(x.modele, s, u, f)
                r = T.rediger(appeler, t['consigne'], t['pieces'])
                rendus[methode, t['id']] = r['texte']
                (sortie / ('%s-%s.json' % (t['id'], methode))).write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
            print(methode, t['id'], 'rédigé', round(ia.secondes), 's', flush=True)
    if x.sans_juge:
        return print('FIN', ia.appels, 'appels', round(ia.secondes), 's')
    for methode in x.methodes.split(','):
        resultats = []
        for t in travaux:
            texte = rendus[methode, t['id']]
            auto = {c['id']: c['statut'] for c in B.noter_auto(t, texte)['criteres']}
            verdicts = {}
            for c in t['criteres']:
                if auto[c['id']] == 'a_juger':
                    verdicts[c['id']] = B.lire_verdict(ia.demander(x.juge, 'Tu réponds en JSON.', B.invite_juge(t, texte, c), jetons=500))
            r = B.resultat(t, texte, verdicts)
            resultats.append(r)
            print(methode, t['id'], json.dumps({k: r[k] for k in r if k not in ('criteres', 'texte')}, ensure_ascii=False)[:400], flush=True)
        b = B.bilan(resultats)
        (sortie / ('bilan-%s.json' % methode)).write_text(json.dumps({'bilan': b, 'resultats': resultats}, ensure_ascii=False, indent=1), encoding='utf-8')
        print('BILAN', methode, json.dumps(b, ensure_ascii=False)[:1500], flush=True)
    print('FIN', ia.appels, 'appels', round(ia.secondes), 's')


if __name__ == '__main__':
    main()

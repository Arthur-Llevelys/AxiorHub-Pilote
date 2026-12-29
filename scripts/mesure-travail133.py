"""5.6.133 : compare « rédaction directe » et « rédaction avec exigences et contrôle » sur le banc français, avec une IA locale.

    python scripts/mesure-travail133.py --modele qwen3:14b --juge cogito:14b --sortie DOSSIER [--moitie reglage] [--methodes directe,controlee]

5.6.134 : ``--moteur openai --adresse http://HOTE:PORT`` joue les mêmes cas sur Unsloth Studio ou llama-server ; la clé, s'il en faut une, est lue dans la variable
AXIORHUB_BANC_CLE (jamais sur la ligne de commande, jamais écrite). Méthodes : directe, regles (directe avec les règles de vérification), reflexion (une rédaction
réfléchie, puis relevé, contrôle et reprises), controlee (les étapes de la 5.6.133), produit (les étapes de l'application), pense (les mêmes, avec une analyse réfléchie). ``--controleur MODELE`` : une autre IA du même moteur tient le contrôle.
Le modèle réellement utilisé, tel que le moteur le nomme, est inscrit avec chaque réponse.
``--banc 134`` : les 120 cas « intelligence juridique » ; ``--moitie independant`` ne se joue qu'une fois, à la mesure finale. La note se donne ensuite, à l'aveugle.

Cas fictifs, moteur de ce poste ou du réseau du cabinet seulement. Chaque réponse est écrite aussitôt : une mesure interrompue reprend où elle en était.
Le juge est une IA locale : ses verdicts orientent, ils ne valent pas la relecture d'un avocat."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from agent import banc134, banc_travaux56133 as B, mesures133, modeles134 as M, travail133 as T   # noqa: E402

HOTE = 'http://127.0.0.1:11434'


def adresse_locale(adresse):
    """Poste ou réseau privé seulement : les cas sont fictifs, mais le banc n'est pas fait pour un service extérieur."""
    hote = urlsplit(adresse).hostname or ''
    try:
        ip = ipaddress.ip_address(hote)
        return ip.is_loopback or ip.is_private
    except ValueError:
        return hote == 'localhost' or '.' not in hote or hote.endswith(('.local', '.lan', '.home.arpa', '.test'))


class Local:
    def __init__(self, cache, contexte, reflexion=False, moteur='ollama', adresse=HOTE):
        if not adresse_locale(adresse):
            raise SystemExit('Adresse refusée : le banc parle seulement à un moteur de ce poste ou du réseau du cabinet.')
        self.cache, self.contexte, self.reflexion, self.appels, self.secondes = cache, contexte, reflexion, 0, 0.0
        self.moteur, self.adresse, self.reel, self.jetons, self.fins = moteur, adresse.rstrip('/'), set(), 0, []
        cache.mkdir(parents=True, exist_ok=True)

    def corps(self, modele, systeme, utilisateur, schema, jetons, penser, reglage):
        messages = [{'role': 'system', 'content': systeme}, {'role': 'user', 'content': utilisateur}]
        penser = bool(penser and not schema)      # un formulaire imposé coupe la réflexion
        budget = (jetons or 4500) + ((reglage or {}).get('reserve') or 4500 if penser else 0)
        temperature = (reglage or {}).get('temperature') or 0 if penser else 0
        if self.moteur == 'openai':
            c = {'model': modele, 'stream': False, 'messages': messages, 'temperature': temperature, 'seed': 133, 'max_tokens': budget,
                 'enable_tools': False, 'enable_thinking': penser, 'chat_template_kwargs': {'enable_thinking': penser}}
            if penser and (reglage or {}).get('effort'):
                c['reasoning_effort'] = reglage['effort']
            if schema:
                c['response_format'] = {'type': 'json_schema', 'json_schema': {'name': 'axiorhub_result', 'schema': schema}}
            return c
        c = {'model': modele, 'stream': False, 'options': {'temperature': temperature, 'seed': 133, 'num_ctx': self.contexte, 'num_predict': budget}, 'messages': messages, 'keep_alive': '10m'}
        if modele.startswith(('qwen3', 'gemma4', 'muse-glimmer', 'qwen4')):
            c['think'] = ((reglage or {}).get('effort') or True) if penser else False
        if schema:
            c['format'] = schema
        return c

    def demander(self, modele, systeme, utilisateur, schema=None, jetons=0, penser=False, reglage=None):
        corps = self.corps(modele, systeme, utilisateur, schema, jetons, penser, reglage)
        cle = hashlib.sha256(json.dumps(corps, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32]
        fichier = self.cache / (cle + '.json')
        if fichier.exists():
            garde = json.loads(fichier.read_text(encoding='utf-8'))
        else:
            debut, entetes = time.monotonic(), {'Content-Type': 'application/json'}
            if self.moteur == 'openai' and os.environ.get('AXIORHUB_BANC_CLE'):
                entetes['Authorization'] = 'Bearer ' + os.environ['AXIORHUB_BANC_CLE']
            requete = urllib.request.Request(self.adresse + ('/v1/chat/completions' if self.moteur == 'openai' else '/api/chat'), json.dumps(corps).encode(), entetes)
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(requete, timeout=3600) as r:
                rendu = json.loads(r.read())
            if self.moteur == 'openai':
                choix = rendu['choices'][0]
                garde = {'texte': choix['message'].get('content') or '', 'jetons': (rendu.get('usage') or {}).get('completion_tokens'), 'fin': choix.get('finish_reason')}
            else:
                garde = {'texte': rendu['message']['content'], 'jetons': rendu.get('eval_count'), 'fin': rendu.get('done_reason')}
            garde.update(modele=rendu.get('model') or modele, secondes=round(time.monotonic() - debut, 1))
            self.appels += 1
            self.secondes += time.monotonic() - debut
            fichier.write_text(json.dumps(garde, ensure_ascii=False), encoding='utf-8')
        self.reel.add(garde.get('modele') or modele)
        self.jetons += garde.get('jetons') or 0
        self.fins.append(garde.get('fin'))
        if garde.get('fin') == 'length' and not schema:      # un texte coupé n'est jamais rendu comme complet
            return ''
        return garde['texte']


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--juge', required=True)
    a.add_argument('--sortie', required=True)
    a.add_argument('--moitie', default='reglage', choices=(*B.MOITIES, 'independant', 'second'))
    a.add_argument('--banc', default='133', choices=('133', '134'))
    a.add_argument('--methodes', default='directe,controlee')
    a.add_argument('--travaux', default='')
    a.add_argument('--contexte', type=int, default=12288)
    a.add_argument('--reflexion', action='store_true')
    a.add_argument('--sans-juge', action='store_true')
    a.add_argument('--moteur', default='ollama', choices=('ollama', 'openai'))
    a.add_argument('--adresse', default=HOTE)
    a.add_argument('--controleur', default='')
    a.add_argument('--regard', type=int, default=0, help='5.6.134 : second regard, avec cette réserve de réflexion en jetons ; 0 : aucun')
    a.add_argument('--jeu', default='', help='fichier JSON de cas, à la place du banc ; se note à l’aveugle')
    x = a.parse_args()
    if (x.banc == '134' or x.jeu) and not x.sans_juge:
        a.error('Le banc 134 se note à l’aveugle, après la rédaction : ajoutez --sans-juge.')
    sortie = Path(x.sortie)
    ia = Local(sortie / 'cache', x.contexte, x.reflexion, x.moteur, x.adresse)
    reglage = M.profil(x.modele)
    cas = json.loads(Path(x.jeu).read_text(encoding='utf-8')) if x.jeu else banc134.charger(x.moitie, mesure_finale=x.moitie != 'reglage') if x.banc == '134' else B.charger(x.moitie)
    travaux = [t for t in cas if not x.travaux or t['id'] in x.travaux.split(',')]
    rendus = {}
    for methode in x.methodes.split(','):           # un seul modèle en mémoire à la fois : tout rédiger, puis tout juger
        for t in travaux:
            debut, genre, avant, ia.fins = time.monotonic(), mesures133.genre(t['consigne']), ia.jetons, []
            if methode in ('directe', 'regles'):
                i = B.invite_travail(t)
                texte = T._propre(ia.demander(x.modele, i['systeme'], i['utilisateur'] + (T.regles(genre) if methode == 'regles' else ''), penser=x.reflexion, reglage=reglage))
                r = {'texte': texte}
            else:
                def appeler(s, u, f):
                    return ia.demander(x.modele, s, u, f, penser=x.reflexion and methode == 'reflexion', reglage=reglage)

                def regard(s, u):
                    return ia.demander(x.modele, s, u, penser=True, reglage={**reglage, 'reserve': x.regard, 'temperature': 1.0})

                def controler(s, u, f):
                    return ia.demander(x.controleur, s, u, f)
                r = T.rediger(appeler, t['consigne'], t['pieces'], methode='reflexion' if methode == 'reflexion' else 'etapes', genre=genre if methode in ('reflexion', 'produit', 'pense') else None, analyse_reflechie=methode == 'pense',      # « produit » : par étapes, avec les consignes, comme l'application
                              controler=controler if x.controleur else None, reflechir=regard if x.regard else None)      # « avant_regard » garde le texte d'avant la seconde lecture : un seul essai compare les deux
            rendus[methode, t['id']] = r['texte']
            (sortie / ('%s-%s.json' % (t['id'], methode))).write_text(json.dumps({**r, 'genre134': genre, 'modeles': sorted(ia.reel), 'fins': ia.fins, 'jetons': ia.jetons - avant,
                                                                                'secondes': round(time.monotonic() - debut)}, ensure_ascii=False, indent=1, default=str), encoding='utf-8')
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

"""5.6.134 : des dossiers entiers fictifs, conduits par le vrai parcours et une vraie IA de ce poste.
Rien ne sort du poste. Les textes de loi viennent du fichier des dossiers, pas d'une recherche : la mesure porte sur l'analyse et l'acte.
Un dossier déjà conduit (fichier présent dans la sortie) n'est pas refait.

    python scripts/mesure-dossier134.py --modele gemma4:26b --sortie DOSSIER [--dossiers D134-01,D134-02]

``--moteur openai --adresse http://HOTE:PORT`` : la même conduite avec l'IA d'un serveur du cabinet (Unsloth Studio, llama-server), par le vrai transport du logiciel. La clé
est lue dans AXIORHUB_BANC_CLE : jamais sur la ligne de commande, jamais écrite. Chaque réponse reçue est gardée dans ``cache`` : interrompue, la mesure reprend où elle en était.
"""
import argparse
from contextlib import nullcontext
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch
from urllib.parse import urlsplit

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / 'tests'), str(RACINE / 'scripts')]
HOTE = 'http://127.0.0.1:11434'
ATTENTES = (20, 60, 180)      # secondes avant un nouvel essai quand le serveur ne répond plus


class Coupure(Exception):
    """Le serveur n'a pas répondu : le dossier n'est pas noté comme conduit, la même commande le reprendra."""


class Serveur:
    """L'IA d'un serveur du cabinet, par ``moteur56118`` : mêmes requêtes que le logiciel, réponses gardées sur ce poste."""

    def __init__(self, adresse, modele, contexte, cache):
        from agent import moteur56118 as M
        hote = (urlsplit(adresse).hostname or '').lower()
        if not M.adresse_locale(adresse, (hote,)):
            raise SystemExit('Adresse refusée : la mesure parle seulement à un moteur de ce poste ou du réseau du cabinet.')
        self.cfg = {'provider_type': M.TYPE, 'provider_id': M.ID, 'url': adresse, 'model': modele, 'famille': 'unsloth', 'timeout_seconds': 3600, 'hotes_declares': (hote,), 'essai': {'contexte': contexte}}
        self.cache, self.ouvrir, self.appels, self.coupe = cache, M.client, 0, ''
        cache.mkdir(parents=True, exist_ok=True)

    def client(self, cfg, timeout=None):
        http = self.ouvrir(cfg, timeout)
        if os.environ.get('AXIORHUB_BANC_CLE'):
            http.headers['Authorization'] = 'Bearer ' + os.environ['AXIORHUB_BANC_CLE']
        vrai = http.json

        def appeler(methode, chemin, corps=None):
            if methode != 'POST':
                return vrai(methode, chemin, corps)
            fichier = self.cache / (hashlib.sha256(json.dumps([chemin, corps], ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:32] + '.json')
            if fichier.exists():
                return json.loads(fichier.read_text(encoding='utf-8'))
            debut = time.monotonic()
            rendu = self.insister(lambda: vrai(methode, chemin, corps))
            secondes = round(time.monotonic() - debut)
            fichier.write_text(json.dumps({**rendu, 'secondes134': secondes}, ensure_ascii=False), encoding='utf-8')
            self.appels += 1
            print('   réponse %d reçue : %d s, %s jetons' % (self.appels, secondes, (rendu.get('usage') or {}).get('completion_tokens')), flush=True)
            return rendu
        http.json = appeler
        return http

    def insister(self, appel):
        from agent.common import Stop
        for attente in (*ATTENTES, None):
            try:
                return appel()
            except Stop as ex:
                code = str(ex).split(':')[0]
                if code not in ('connexion_http_indisponible', 'delai_http_depasse', 'json_http_invalide', 'http_401', 'http_403') and not code.startswith('http_5'):
                    raise
                if attente is None or code in ('http_401', 'http_403'):
                    self.coupe = code
                    raise
                print('   le serveur ne répond pas (%s) ; nouvel essai dans %d s' % (code, attente), flush=True)
                time.sleep(attente)


def conduire(cas, droit, modele, contexte, sortie, serveur=None):
    import test_v56134_az_parcours as P
    from agent import approfondi133, az134 as A, base134 as B, moteur56118, producteurs134 as X
    from agent.model import Model

    class Banc(P.Parcours):
        def runTest(self):
            pass

        def debut(self):
            P.t48.Base.setUp(self)
            self.f.c['ollama'] = {**(self.f.c.get('ollama') or {}), 'url': HOTE, 'model': modele, 'context_mode': 'fixe', 'num_ctx': contexte, 'timeout': 3600}
            self.d = P.Desk(self.f.c)
            self.addCleanup(self.d.db.close)
            B.noter_choix(self.d, {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'essai'})
            self.cookie = self.admin_cookie()

    from banc_textes134 import textes as lire_textes
    textes = lire_textes(cas, droit)
    jour = date.fromisoformat(cas['jour'])
    b = Banc()
    out = {'id': cas['id'], 'modele': modele, 'etapes': {}}
    try:
        b.debut()
        with patch.object(approfondi133, 'textes_de_loi', lambda *a, **k: (textes, [], [])), \
                patch.object(approfondi133, 'textes_cites', lambda *a, **k: []), \
                (patch.object(moteur56118, 'client', serveur.client) if serveur else nullcontext()), \
                (patch.object(X, 'modele', lambda desk: Model({**serveur.cfg, 'state_dir': desk.c['state_dir']})) if serveur else nullcontext()), \
                patch.object(X, 'date', type('Jour', (date,), {'today': classmethod(lambda cls: jour)})):
            mid = b.creer(cas['titre'], client=cas['client'], nature=cas['nature'])
            for nom, t in cas['pieces'].items():
                b.piece(mid, nom, t)
            b.tourner(mid)
            if b.ligne(mid)['profil'] == 'impaye' and not cas['voie']:      # l'intitulé parle d'impayé, l'auteur du jeu y voit un contentieux : l'avocat corrige le type d'un geste
                b.geste(mid, 'profil', profil='contentieux')
                b.tourner(mid)
                out['type_corrige'] = True
            if b.ligne(mid)['mode'] != 'preparation':
                b.geste(mid, 'mode', mode='preparation')
                b.tourner(mid)
                b.tourner(mid)
            r = b.ligne(mid)
            out['profil'] = r['profil']
            for m in r['plan']['compte']:
                b.geste(mid, 'montant', montant=m['id'], garder='1')
            b.tourner(mid)
            r = b.ligne(mid)
            out['solde'] = A.solde(r['plan'])
            for ident in ('ouverture', 'pieces', 'synthese', 'delais', 'analyse'):
                if b.etats(mid).get(ident) == 'a_decider':
                    b.geste(mid, 'valider', ident)
            if b.etats(mid).get('strategie') == 'a_decider':
                b.geste(mid, 'valider', 'strategie', **({'voie': cas['voie']} if cas['voie'] else {}))
            b.tourner(mid)
            r = b.ligne(mid)
            for e in r['plan']['etapes']:
                p = r['projets'].get(e['id'])
                out['etapes'][e['id']] = {'titre': e['titre'], 'etat': e['etat'], 'texte': p['texte'] if p else '', 'a_verifier': (p['donnees'].get('a_verifier') or []) if p else [], 'motif': e.get('motif') or ''}
            out['travaux'] = {k: {c: v.get(c) for c in ('etat', 'motif', 'erreur')} for k, v in r['travaux'].items()}
    finally:
        b.doCleanups()
    if serveur and serveur.coupe:
        raise Coupure(serveur.coupe)
    (sortie / (cas['id'] + '.json')).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--sortie', required=True)
    a.add_argument('--dossiers', default='')
    a.add_argument('--fichier', default=str(RACINE / 'bench' / 'public56134' / 'dossiers.json'), help='autres dossiers, par exemple un jeu qui ne sert qu’à juger une fois')
    a.add_argument('--contexte', type=int, default=24576)
    a.add_argument('--moteur', default='ollama', choices=('ollama', 'openai'))
    a.add_argument('--adresse', default='http://localhost:8890')
    o = a.parse_args()
    banc = json.loads(Path(o.fichier).read_text(encoding='utf-8'))
    sortie = Path(o.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    serveur = Serveur(o.adresse, o.modele, o.contexte, sortie / 'cache') if o.moteur == 'openai' else None
    for cas in banc['dossiers']:
        if (o.dossiers and cas['id'] not in o.dossiers.split(',')) or (sortie / (cas['id'] + '.json')).exists():
            continue
        debut = time.monotonic()
        print(cas['id'], 'commencé', flush=True)
        try:
            r = conduire(cas, banc['droit'], o.modele, o.contexte, sortie, serveur)
        except Coupure as ex:
            cause = 'la clé est refusée' if str(ex) in ('http_401', 'http_403') else 'le serveur ne répond plus (%s)' % ex
            print('Mesure interrompue sur %s : %s. Relancez la même commande, elle reprendra ici.' % (cas['id'], cause), flush=True)
            raise SystemExit(2) from None
        print(cas['id'], 'profil', r['profil'], '|', ', '.join('%s %s' % (k, v['etat']) for k, v in r['etapes'].items()), '|', round(time.monotonic() - debut), 's', flush=True)


if __name__ == '__main__':
    main()

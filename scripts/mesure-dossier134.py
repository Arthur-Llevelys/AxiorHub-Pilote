"""5.6.134 : des dossiers entiers fictifs, conduits par le vrai parcours et une vraie IA de ce poste.
Rien ne sort du poste. Les textes de loi viennent du fichier des dossiers, pas d'une recherche : la mesure porte sur l'analyse et l'acte.
Un dossier déjà conduit (fichier présent dans la sortie) n'est pas refait.

    python scripts/mesure-dossier134.py --modele gemma4:26b --sortie DOSSIER [--dossiers D134-01,D134-02]
"""
import argparse
from datetime import date
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / 'tests'), str(RACINE / 'scripts')]
HOTE = 'http://127.0.0.1:11434'


def conduire(cas, droit, modele, contexte, sortie):
    import test_v56134_az_parcours as P
    from agent import approfondi133, az134 as A, base134 as B, producteurs134 as X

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
    (sortie / (cas['id'] + '.json')).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--sortie', required=True)
    a.add_argument('--dossiers', default='')
    a.add_argument('--fichier', default=str(RACINE / 'bench' / 'public56134' / 'dossiers.json'), help='autres dossiers, par exemple un jeu qui ne sert qu’à juger une fois')
    a.add_argument('--contexte', type=int, default=24576)
    o = a.parse_args()
    banc = json.loads(Path(o.fichier).read_text(encoding='utf-8'))
    sortie = Path(o.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    for cas in banc['dossiers']:
        if (o.dossiers and cas['id'] not in o.dossiers.split(',')) or (sortie / (cas['id'] + '.json')).exists():
            continue
        debut = time.monotonic()
        r = conduire(cas, banc['droit'], o.modele, o.contexte, sortie)
        print(cas['id'], 'profil', r['profil'], '|', ', '.join('%s %s' % (k, v['etat']) for k, v in r['etapes'].items()), '|', round(time.monotonic() - debut), 's', flush=True)


if __name__ == '__main__':
    main()

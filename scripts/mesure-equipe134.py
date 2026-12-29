"""5.6.134 : une vraie IA de ce poste, seule puis en équipe, sur les mêmes dossiers fictifs et la même demande. Rien ne sort du poste.

    python scripts/mesure-equipe134.py --modele gemma4:26b --sortie DOSSIER [--bras directe,methode,equipe,complete] [--dossiers D134-03]

directe : les pièces et la demande, un seul appel. methode : la méthode d'AxiorHub, une seule IA. equipe : les agents actifs d'origine. complete : tous les agents.
Les textes de loi viennent du fichier des dossiers. Un résultat déjà présent dans la sortie n'est pas refait."""
import argparse
from contextlib import closing
from datetime import date
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
import uuid

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / 'tests'), str(RACINE / 'scripts')]
HOTE = 'http://127.0.0.1:11434'
DEMANDES = {
    'D134-01': 'Rédige la mise en demeure adressée au débiteur : les faits prouvés, la réponse à ses contestations, chaque somme due avec son calcul, le délai de paiement.',
    'D134-02': 'Rédige la déclaration de créance adressée au mandataire judiciaire : le créancier, le débiteur, le jugement, chaque facture avec son solde, le total, les pièces jointes.',
    'D134-03': 'Rédige la lettre à l’employeur qui conteste le licenciement : les faits prouvés, les irrégularités, et chaque somme réclamée avec son calcul et son fondement.'}
BRAS = ('directe', 'methode', 'equipe', 'complete')


def preparer(cas, modele, contexte):
    import test_v56134_az_parcours as P
    from agent import base134 as B
    from agent.workspace import load_matters

    class Banc(P.Parcours):
        def runTest(self):
            pass
    b = Banc()
    P.t48.Base.setUp(b)
    b.f.c['ollama'] = {**(b.f.c.get('ollama') or {}), 'url': HOTE, 'model': modele, 'context_mode': 'fixe', 'num_ctx': contexte, 'timeout': 3600}
    b.d = P.Desk(b.f.c)
    b.addCleanup(b.d.db.close)
    B.noter_choix(b.d, {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'essai'})
    mid = b.creer(cas['titre'], client=cas['client'], nature=cas['nature'])
    for nom, t in cas['pieces'].items():
        b.piece(mid, nom, t)
    return b, mid, next(m for m in load_matters(b.d.c, unfiltered=True) if str(m['id']) == str(mid))


def un(cas, droit, bras, o):
    from agent import approfondi133 as A, equipe134 as Q
    from agent.index import DocumentIndex
    from agent.model import Model, routed_config
    b, mid, dossier = preparer(cas, o.modele, o.contexte)
    from banc_textes134 import textes as lire_textes
    textes = lire_textes(cas, droit)
    question, appels = DEMANDES.get(cas['id']) or cas['demande'], []
    out = {'id': cas['id'], 'bras': bras, 'modele': o.modele, 'demande': question}
    try:
        modele = Model(routed_config(b.d.c, 'assistant'))
        vrai = type(modele).complete

        def compter(self, *a, **k):
            t = time.monotonic()
            try:
                return vrai(self, *a, **k)
            finally:
                appels.append(round(time.monotonic() - t, 1))
        with patch.object(A, 'textes_de_loi', lambda *a, **k: ([dict(x) for x in textes], [], [])), patch.object(A, 'textes_cites', lambda *a, **k: []), patch.object(type(modele), 'complete', compter):
            index = DocumentIndex(b.d.c['state_dir'])
            with closing(index.db):
                sources = (index.fast_sources(dossier, [question], {**(b.d.c.get('documents') or {}), 'max_documents_per_mail': 30, 'toutes134': True}) or [[]])[0]
                debut = time.monotonic()
                if bras == 'directe':
                    corps = '\n\n'.join('[%s]\n%s' % x for x in [*cas['pieces'].items(), *((d['titre'], d['texte']) for d in textes)])
                    r = {'answer': modele.complete([{'role': 'system', 'content': 'Tu es avocat en France. Réponds en français.'}, {'role': 'user', 'content': corps + '\n\n' + question}], temperature=0, max_tokens=6000), 'limits': []}
                elif bras == 'methode':
                    r = A.rediger(b.d, modele, question, sources, index, dossier)
                else:
                    Q.ensure_schema(b.d)
                    agents = [{**a, 'actif': True} if bras == 'complete' else a for a in Q.origine()]
                    ident = 'et-' + uuid.uuid4().hex[:16]
                    b.d.db.execute('INSERT INTO equipes134_travaux(id,owner,fil,message,dossier,equipe,etat,cree,modifie) VALUES(?,?,?,?,?,?,?,?,?)',
                                   (ident, 'cabinet', 'essai', 1, mid, json.dumps({'nom': 'Essai', 'agents': [a for a in agents if a['actif']]}, ensure_ascii=False), 'prevu', b.d.now(), b.d.now()))
                    b.d.db.commit()
                    try:
                        r = Q.rediger(b.d, modele, question, sources, index, dossier, ident)
                    finally:
                        contenu = json.loads(b.d.db.execute('SELECT contenu FROM equipes134_travaux WHERE id=?', (ident,)).fetchone()[0])
                        out['agents'] = contenu.get('resultats')
                out.update(texte=r['answer'], a_verifier=r['limits'], statut=r.get('statut134'), contre=r.get('contradicteur134') or [], calculs=r.get('calculs133') or [], secondes=round(time.monotonic() - debut))
    except Exception as ex:   # noqa: BLE001 — un bras en échec est un résultat, pas une panne de la mesure
        out['erreur'] = '%s: %s' % (type(ex).__name__, str(ex)[:300])
    finally:
        b.doCleanups()
    out['appels'] = appels
    return out


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--modele', required=True)
    a.add_argument('--sortie', required=True)
    a.add_argument('--contexte', type=int, default=24576)
    a.add_argument('--bras', default=','.join(BRAS))
    a.add_argument('--dossiers', default='')
    a.add_argument('--fichier', default=str(RACINE / 'bench' / 'public56134' / 'dossiers.json'))
    o = a.parse_args()
    sortie = Path(o.sortie)
    sortie.mkdir(parents=True, exist_ok=True)
    banc = json.loads(Path(o.fichier).read_text(encoding='utf-8'))
    voulus = [x for x in o.dossiers.split(',') if x]
    cas = sorted((x for x in banc['dossiers'] if not voulus or x['id'] in voulus), key=lambda x: voulus.index(x['id']) if voulus else 0)
    for x in cas:
        for bras in o.bras.split(','):
            f = sortie / ('%s-%s.json' % (x['id'], bras))
            if f.is_file():
                continue
            r = un(x, banc['droit'], bras, o)
            f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')
            print(x['id'], bras, r.get('erreur') or '%d s, %d appels, %d signes, %d points à vérifier' % (r['secondes'], len(r['appels']), len(r['texte']), len(r['a_verifier'])), flush=True)


if __name__ == '__main__':
    main()

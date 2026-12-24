"""5.6.132 : ce que la lecture automatique des pièces (agent/fiches132.py) retient avec une IA locale réelle.

    python scripts/mesure-fiches132.py --ia qwen3:8b [--url http://127.0.0.1:11434] [--json fichier]

Six pièces fictives d'un même dossier, éléments attendus écrits à la main. Ollama du poste seulement (adresse de bouclage exigée).
Compté : éléments retrouvés, propos adverses présentés comme des faits, dates sensibles mises dans la validation groupée, lignes sans extrait.
"""
import argparse
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

RACINE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(RACINE), str(RACINE / 'tests')]

# (nom, paragraphes, attendus : mots qui doivent se trouver ensemble dans une même ligne, propos adverses)
PIECES = (
    ('Bail commercial.docx', ('BAIL COMMERCIAL', 'Entre la société FICTIVE ORMEAU, bailleur, et la société FICTIVE TILLEUL, preneur.',
                              'Le bail est conclu pour neuf années à compter du 1er février 2023.', 'Le loyer annuel est fixé à 24 000 euros hors taxes, payable par trimestre.',
                              'Un dépôt de garantie de 6 000 euros a été versé le jour de la signature.', 'Les locaux sont situés 14 rue Imaginaire à Villefictive.'),
     (('neuf ann',), ('24 000',), ('6 000',), ('14 rue Imaginaire',)), ()),
    ('Lettre du preneur.docx', ('Société FICTIVE TILLEUL', 'Villefictive, le 12 mars 2026', 'Madame, Monsieur,', 'La toiture fuit depuis le 5 janvier 2026 et la réserve est inutilisable.',
                                'Nous estimons que vous avez manqué à votre obligation de délivrance.', 'Nous suspendons le paiement du loyer à compter du 1er avril 2026.'),
     (('toiture', 'fuit'), ('suspend', 'loyer')), ('toiture', 'obligation de délivrance')),
    ('Commandement de payer.docx', ('COMMANDEMENT DE PAYER VISANT LA CLAUSE RÉSOLUTOIRE', 'L’an deux mille vingt-six et le 4 mai 2026, à la demande de la société FICTIVE ORMEAU,',
                                    'Commandement est signifié le 4 mai 2026 à la société FICTIVE TILLEUL de payer la somme de 12 480,50 euros au titre des loyers impayés.',
                                    'À défaut de paiement dans le délai d’un mois, la clause résolutoire sera acquise.'),
     (('12 480,50',), ('4 mai 2026',), ('mois',)), ()),
    ('Conclusions adverses.docx', ('TRIBUNAL JUDICIAIRE DE VILLEFICTIVE', 'RG n° 26/04512', 'CONCLUSIONS POUR LA SOCIÉTÉ FICTIVE TILLEUL, défenderesse', 'FAITS',
                                   'La société FICTIVE TILLEUL soutient que le bailleur a reconnu les désordres lors d’une visite du 20 février 2026.',
                                   'Le bailleur n’a jamais répondu aux trois courriers du preneur.', 'PAR CES MOTIFS', 'Condamner la société FICTIVE ORMEAU à payer 18 000 euros de dommages et intérêts.'),
     (('26/04512',), ('20 février 2026',), ('18 000',)), ('reconnu les désordres', 'jamais répondu')),
    ('Rapport d’expertise.docx', ('RAPPORT D’EXPERTISE', 'L’expert a visité les lieux le 9 juin 2026.', 'La toiture présente trois infiltrations dans la réserve.',
                                  'Le coût des réparations est évalué à 7 350 euros hors taxes.', 'La cause des désordres est un défaut d’entretien des chéneaux.'),
     (('9 juin 2026',), ('infiltrations',), ('7 350',), ('chéneaux',)), ()),
    ('Ordonnance.docx', ('TRIBUNAL JUDICIAIRE DE VILLEFICTIVE', 'ORDONNANCE DE RÉFÉRÉ du 15 septembre 2026', 'RG n° 26/04512',
                         'Condamnons la société FICTIVE TILLEUL à payer à la société FICTIVE ORMEAU une provision de 9 200 euros.',
                         'L’ordonnance a été signifiée le 22 septembre 2026.', 'L’audience au fond est fixée au 14 janvier 2027.'),
     (('9 200',), ('22 septembre 2026',), ('14 janvier 2027',)), ()),
)
SENSIBLES = ('22 septembre 2026', '4 mai 2026')      # signification, commandement : jamais dans la validation groupée


def plat(x):
    return ' '.join(str(x).replace('\u202f', ' ').replace('\xa0', ' ').replace('’', "'").lower().split())


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--ia', required=True)
    p.add_argument('--url', default='http://127.0.0.1:11434')
    p.add_argument('--json', default='')
    a = p.parse_args()
    if urlsplit(a.url).hostname not in ('127.0.0.1', 'localhost', '::1'):
        raise SystemExit('Ollama du poste seulement.')
    import unittest
    from agent import fiches132 as F
    from agent.common import Stop
    from agent.model import Model
    from test_v5689_dossier import DOSSIER, MID
    import test_v56132_fiches as T
    bilan = {'pieces': [], 'attendus': 0, 'retrouves': 0, 'lignes': 0, 'sans_extrait': 0, 'adverse_en_fait': [], 'sensible_groupe': [], 'validees': 0}

    class Mesure(T.Fiches):
        def test_mesure(self):
            etat = Path(self.desk.c['state_dir'])
            modele = Model({**self.desk.c.get('ollama', {}), 'provider_type': 'ollama', 'url': a.url, 'model': a.ia, 'num_ctx': 8192, 'state_dir': str(etat / 'ia'), 'local_hosts': ['127.0.0.1']})
            for nom, textes, attendus, _ in PIECES:
                self.nc.add('%s/%s' % (DOSSIER, nom), T.texte_docx(*textes))
                path, t = '%s/%s' % (DOSSIER, nom), time.perf_counter()
                try:
                    out = F.perform(self.desk, F.JOB, {'matter': MID, 'path': path, 'etag': self.nc.etags[path]}, modele=modele)
                    etat_piece = out['status']
                except Stop as ex:
                    etat_piece = 'arret ' + str(ex)
                bilan['pieces'].append({'piece': nom, 'etat': etat_piece, 's': round(time.perf_counter() - t, 1)})
            simples, reste = F.trier(self.desk, MID)
            lignes = [(r, '') for r in simples] + list(reste)
            noms = dict(self.desk.db.execute('SELECT version_id,path FROM source_versions5689'))
            for nom, _, attendus, adverses in PIECES:
                siennes = [(r, m) for r, m in lignes if str(noms.get(r['version_id'], '')).endswith(nom)]
                textes = [plat(r['statement'] + ' ' + r['passage'] + ' ' + str(r['valeur'] or '')) for r, _m in siennes]
                manque = [x for x in attendus if not any(all(plat(mot) in t for mot in x) for t in textes)]
                bilan['attendus'] += len(attendus)
                bilan['retrouves'] += len(attendus) - len(manque)
                fiche = next(x for x in bilan['pieces'] if x['piece'] == nom)
                fiche.update(lignes=len(siennes), manque=[' + '.join(x) for x in manque], detail=[[r['kind'], m or 'groupe', r['asserted_by'], r['statement'][:160]] for r, m in siennes])
                for r, m in siennes:
                    if any(plat(x) in plat(r['passage']) for x in adverses) and not m:
                        bilan['adverse_en_fait'].append(r['statement'][:160])
                    if any(plat(x) in plat(r['passage']) for x in SENSIBLES) and not m:
                        bilan['sensible_groupe'].append(r['statement'][:160])
            bilan['lignes'] = len(lignes)
            bilan['sans_extrait'] = sum(1 for r, _m in lignes if not r['passage'])
            bilan['validees'] = self.desk.db.execute("SELECT count(*) FROM case_assertions5689 WHERE status='validated'").fetchone()[0]

    res = unittest.TextTestRunner(verbosity=0).run(Mesure('test_mesure'))
    if a.json:
        Path(a.json).write_text(json.dumps(bilan, ensure_ascii=False, indent=1), encoding='utf-8')
    for x in bilan['pieces']:
        print(json.dumps(x, ensure_ascii=False))
    print(json.dumps({k: v for k, v in bilan.items() if k != 'pieces'}, ensure_ascii=False))
    raise SystemExit(0 if res.wasSuccessful() else 1)


if __name__ == '__main__':
    main()

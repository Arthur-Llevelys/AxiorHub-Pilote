"""5.6.128 (P4) : « Relire ce contrat » plus complète — couverture des clauses, risques combinés, niveau de risque calculé par le code.

Calculs du code (``couverture56128``) seuls, puis relecture réelle du contrat fictif du lot PC (``faux_pec56121.CLAUSES``) avec le faux
modèle LOCAL de bouclage : une clause oubliée relancée une fois, une combinaison dangereuse (prix révisable par l'autre partie + résiliation
sans préavis), une clause donnée pour réputée non écrite. Aucun réseau réel ; données fictives (KERVILAC, MARTIN, DOS-001).
"""
import json
import unittest

from agent import couverture56128 as CV, prise_en_charge56121 as PC, trames_defaut56121 as TD
from faux_pec56121 import CLAUSES, docx_paragraphes, reponse_modele
from test_v56121_prise_en_charge import ADMIN, Base, CONTRAT

CL = [{'id': 'preambule', 'titre': 'Préambule'}, {'id': 'a1', 'titre': 'Article 1 — Objet'}, {'id': 'a2', 'titre': 'Article 2 — Prix'},
      {'id': 'a3', 'titre': 'Article 3 — Responsabilité'}, {'id': 'a4', 'titre': 'Article 4 — Résiliation'}]


class Calculs(unittest.TestCase):
    def test_P4_niveau_compte_par_le_code_avec_explication(self):
        n = CV.niveau(3, 3)
        self.assertEqual((n['score'], n['niveau']), (9, 'eleve'))
        self.assertIn('gravité 3 × probabilité 3 = 9', n['explication'])
        self.assertEqual(CV.niveau(1, 2)['niveau'], 'faible')
        self.assertEqual(CV.niveau(2, 2)['niveau'], 'moyen')
        n = CV.niveau(2, 3, combine=['Article 4 — Résiliation'])
        self.assertEqual((n['score'], n['niveau']), (10, 'eleve'))                    # majoration du risque combiné
        self.assertIn('risque combiné avec Article 4', n['explication'])
        n = CV.niveau(4, 4, non_ecrite=True, fondement='article 1170 du Code civil')
        self.assertEqual((n['score'], n['niveau']), (8, 'eleve'))                     # minoration, jamais ignorée
        self.assertIn('à vérifier', n['explication'])
        self.assertEqual(CV.niveau(4, 4, non_ecrite=True)['score'], 16)               # sans fondement : aucune minoration
        self.assertEqual(CV.niveau('x', 9)['score'], 8)                                # valeurs bornées (2 par défaut, 4 au plus)

    def test_P4_examen_et_combinaisons_relus(self):
        data = {'examinees': [{'clause': 'a2', 'avis': 'a_negocier', 'gravite': 3, 'probabilite': 3},
                              {'clause': 'inconnue', 'avis': 'conforme'}, {'clause': 'a3', 'avis': 'bizarre', 'non_ecrite': True}],
                'combinaisons': [{'clauses': ['a2', 'a4'], 'risque': 'Prix et sortie à la main de MARTIN.', 'gravite': 3, 'probabilite': 2},
                                 {'clauses': ['a4', 'a2'], 'risque': 'Doublon.'}, {'clauses': ['a2'], 'risque': 'Une seule clause.'},
                                 {'clauses': ['a2', 'zz'], 'risque': 'Clause inventée.'}]}
        ex = CV.examen(data, CL)
        self.assertEqual(set(ex), {'a2', 'a3'})
        self.assertEqual(ex['a3']['avis'], 'a_verifier')
        self.assertFalse(ex['a3']['non_ecrite'])                                        # « non écrite » sans fondement : non retenue
        self.assertEqual(CV.manquantes(CL, ex, {'a1'}), ['a4'])
        combos = CV.combinaisons(data, CL)
        self.assertEqual(len(combos), 1)
        self.assertEqual((combos[0]['score'], combos[0]['niveau']), (10, 'eleve'))
        cov = CV.couverture(CL, ex, {'a1'}, combos, relancees=['a4'])
        self.assertEqual((cov['examinees'], cov['total'], cov['non_examinees']), (3, 4, ['Article 4 — Résiliation']))
        prix = next(l for l in cov['lignes'] if l['clause'] == 'a2')
        self.assertEqual(prix['niveau'], 'bloquant')                                    # 3 × 3 + 4 (risque combiné) = 13
        self.assertIn('tableau', [b[0] for b in CV.blocs(cov, combos)])


class RelectureComplete(Base):
    def setUp(self):
        super().setUp()
        (self.stockage / CONTRAT.lstrip('/')).write_bytes(docx_paragraphes(CLAUSES))
        self.charges = []

    def repondre(self, oublier_apres_relance=False):
        def reponse(corps):
            charge = json.loads(str((corps.get('messages') or [{}])[-1].get('content') or '{}'))
            if not (isinstance(charge, dict) and 'clauses' in charge and 'playbook' in charge):
                return reponse_modele(corps)
            self.charges.append(charge)
            if charge.get('consigne_relance'):
                if oublier_apres_relance:
                    return json.dumps({'propositions': [], 'examinees': []})
                return json.dumps({'propositions': [], 'examinees': [{'clause': c['id'], 'avis': 'conforme', 'gravite': 1, 'probabilite': 1}
                                                                     for c in charge['clauses']]})
            base = json.loads(reponse_modele(corps))
            par_type = {c['type']: c['id'] for c in charge['clauses']}
            prix, resp, resil = par_type['prix'], par_type['responsabilite'], par_type['resiliation']
            base['examinees'] = [{'clause': prix, 'avis': 'a_negocier', 'gravite': 3, 'probabilite': 3},
                                 {'clause': resp, 'avis': 'a_verifier', 'gravite': 4, 'probabilite': 4, 'non_ecrite': True,
                                  'fondement': 'article 1170 du Code civil (obligation essentielle privée de sa substance)'},
                                 {'clause': resil, 'avis': 'a_negocier', 'gravite': 3, 'probabilite': 2}]   # « Objet » oublié
            base['combinaisons'] = [{'clauses': [prix, resil], 'risque': 'MARTIN révise seule le prix et peut sortir sans préavis.',
                                     'gravite': 3, 'probabilite': 3}]
            return json.dumps(base)
        self.faux.reponse = reponse

    def lancer(self):
        v = PC.prendre_en_charge(self.desk, ADMIN, 'contrat', {'type': 'document', 'dossier': 'DOS-001', 'chemin': CONTRAT}, lancer=False)
        PC.executer(self.desk, v['id'])
        return PC.vue(self.desk, ADMIN, v['id'])

    def tableau(self, r):
        return ' '.join(TD.texte_docx((self.stockage / r['fichiers'][-1]['chemin'].lstrip('/')).read_bytes()))

    def test_P4_clause_oubliee_relancee_combinaison_et_non_ecrite(self):
        self.repondre()
        r = self.lancer()['resultat']
        self.assertEqual(len(self.charges), 2)                                          # une relance, une seule
        self.assertEqual([c['titre'] for c in self.charges[1]['clauses']], ['Article 1 — Objet'])
        cov = r['couverture']
        self.assertEqual((cov['examinees'], cov['total'], cov['non_examinees']), (4, 4, []))
        objet = next(l for l in cov['lignes'] if l['titre'] == 'Article 1 — Objet')
        self.assertTrue(objet['relancee'])
        resp = next(l for l in cov['lignes'] if l['titre'] == 'Article 3 — Responsabilité')
        self.assertTrue(resp['non_ecrite'])
        self.assertEqual(resp['niveau'], 'eleve')                                       # 16 ÷ 2 = 8 : minorée, jamais ignorée
        self.assertEqual(len(r['combinaisons']), 1)
        self.assertEqual(r['combinaisons'][0]['niveau'], 'bloquant')                    # 3 × 3 + 4 = 13
        tableau = self.tableau(r)
        for attendu in ('Couverture des clauses', '4 clause(s) sur 4 examinée(s)', 'oui (après relance)', 'Risques combinés',
                        'MARTIN révise seule le prix', 'gravité 3 × probabilité 3 = 9', 'Niveaux de risque calculés par le logiciel'):
            self.assertIn(attendu, tableau)
        self.rien_envoye()

    def test_P4_clause_toujours_oubliee_signalee(self):
        self.repondre(oublier_apres_relance=True)
        r = self.lancer()['resultat']
        self.assertEqual(len(self.charges), 2)
        self.assertEqual(r['couverture']['non_examinees'], ['Article 1 — Objet'])
        self.assertTrue(any('non examinée' in x for x in r['a_verifier'] + r.get('remarques', [])), r)
        self.assertIn('NON — à relire', self.tableau(r))


if __name__ == '__main__':
    unittest.main()

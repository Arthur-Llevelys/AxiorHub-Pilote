"""5.6.126 (lot BQ) : banc de qualité noté (décision D4 : premier jeu de cas rédigé ici, relu par l'avocat).

- La grille donne 20/20 aux réponses de référence du jeu (contrôle de cohérence) et pénalise ce qu'il faut : référence inconnue, point
  attendu manquant, forme absente, montant ou date inventés, lenteur.
- Recul d'une version à l'autre (même modèle) signalé ; un modèle externe n'est jamais utilisé sans demande expresse.
- Page « Banc d'essai » : section du banc noté ; lancement réservé à l'avocat et à l'administrateur ; travail de fond enregistré.
Données fictives, aucun modèle réel, aucun réseau.
"""
import copy
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from agent import banc_note56126 as B
from agent.common import Stop

REFERENCE = Path(__file__).resolve().parents[1] / 'scripts' / 'banc-note-reference.json'


def cas(ident):
    return next(c for c in B.jeu()['cas'] if c['id'] == ident)


class Grille(unittest.TestCase):
    def test_jeu_complet_six_types(self):
        d = B.jeu()
        self.assertEqual(sorted(c['type'] for c in d['cas']), ['assignation', 'conclusions', 'consultation', 'contrat', 'reponse', 'revue'])
        self.assertEqual(sum(d['bareme'].values()), 20)
        self.assertIn('à relire par l’avocat', d['statut'])

    def test_reponses_de_reference_vingt_sur_vingt(self):
        r = B.executer(B.ModeleReference(), 'reference-du-jeu', 'essai')
        self.assertEqual([c['note'] for c in r['cas']], [20.0] * 6)
        self.assertEqual(r['moyenne'], 20.0)

    def test_production_fautive_penalisee(self):
        c = cas('assignation-refere-provision')
        fautive = ('ASSIGNATION\nLa société BELCASTE doit 25 000 euros depuis le 3 janvier 2025. Vu l’article 1382 du code civil et l’article '
                   '9999 du code de procédure civile.\nPAR CES MOTIFS\nCondamner BELCASTE.')
        r = B.noter(c, fautive, 1000, B.jeu()['bareme'])
        self.assertLess(r['note'], 8)
        self.assertEqual(r['details']['temps'], 0.0)
        self.assertIn('Code civil:1382', r['references_inconnues'])
        self.assertIn('25000', r['inventions'])
        self.assertIn('fondement du référé-provision', r['manques'])
        self.assertLess(r['details']['forme'], 3)

    def test_montant_de_l_article_700_n_est_pas_une_invention(self):
        c = cas('assignation-refere-provision')
        r = B.noter(c, c['reference'] + '\nCondamner aussi à 2 400 euros au titre des frais irrépétibles.', 10, B.jeu()['bareme'])
        self.assertEqual(r['inventions'], [])

    def test_texte_attendu_absent_moitie_des_points(self):
        c = cas('conclusions-licenciement')
        sans = c['reference'].replace('L. 1234-1', 'du').replace('L. 1234-5', 'du')
        r = B.noter(c, sans, 10, B.jeu()['bareme'])
        self.assertEqual(r['details']['exactitude'], 3.0)


class Comparaison(unittest.TestCase):
    def setUp(self):
        self.ref = B.executer(B.ModeleReference(), 'reference-du-jeu', 'essai')

    def test_recul_signale(self):
        moins = copy.deepcopy(self.ref)
        moins['cas'][0]['note'] = 15.0
        moins['moyenne'] = 19.2
        ecart = B.comparer(moins, self.ref)
        self.assertTrue(ecart['recul'])
        self.assertEqual(len(ecart['motifs']), 2)
        self.assertFalse(B.comparer(self.ref, self.ref)['recul'])

    def test_autre_modele_non_compare(self):
        autre = dict(copy.deepcopy(self.ref), modele='autre', moyenne=1.0)
        self.assertFalse(B.comparer(autre, self.ref)['recul'])

    def test_reference_enregistree_a_jour(self):
        refs = json.loads(REFERENCE.read_text(encoding='utf-8'))
        self.assertFalse(B.comparer(self.ref, refs['reference-du-jeu'])['recul'])

    def test_modele_externe_refuse_sans_demande(self):
        class Externe:
            cfg = {'provider_type': 'mistral', 'model': 'grand-distant'}

            def complete(self, *a, **k):
                raise AssertionError('jamais appelé')
        with self.assertRaises(Stop) as ex:
            B.executer(Externe(), 'grand-distant', 'essai')
        self.assertEqual(str(ex.exception), 'banc_externe_non_autorise')

    def test_echec_d_un_cas_compte_zero_et_continue(self):
        class Fragile(B.ModeleReference):
            def complete(self, messages, temperature=None, max_tokens=0):
                if 'TALMONT' in messages[-1]['content']:
                    raise TimeoutError()
                return super().complete(messages, temperature, max_tokens)
        r = B.executer(Fragile(), 'fragile', 'essai')
        c = next(x for x in r['cas'] if x['id'] == 'conclusions-licenciement')
        self.assertEqual(c['erreur'], 'TimeoutError')
        self.assertEqual(c['note'], 0.0)
        self.assertEqual(len(r['cas']), 6)


class Page(unittest.TestCase):
    def setUp(self):
        class Bureau:
            def __init__(self):
                self.r, self.files, self.journal = {}, [], []

            def settings(self, k, d=None):
                return self.r.get(k, d)

            def setting(self, k, v):
                self.r[k] = v

            def enqueue(self, kind, args, priority=0, origin=''):
                self.files.append((kind, args))
                return 7

            def audit(self, *a):
                self.journal.append(a)
        self.d = Bureau()

    def test_section_et_lancement(self):
        self.assertIn('Pas encore de résultat', B.section_html(self.d, 'avocat'))
        self.assertIn('Lancer le banc noté', B.section_html(self.d, 'avocat'))
        self.assertNotIn('Lancer le banc noté', B.section_html(self.d, 'assistant'))
        with self.assertRaises(Stop):
            B.lancer(self.d, 'x', 'assistant')
        self.assertEqual(B.lancer(self.d, 'avocate', 'avocat')['job'], 7)
        self.assertEqual(self.d.files, [(B.JOB, {'owner': 'avocate'})])
        with patch('agent.chaine5689.modele_pour', return_value=B.ModeleReference()):
            out = B.job(self.d, {'owner': 'avocate'})
        self.assertEqual(out['moyenne'], 20.0)
        html = B.section_html(self.d, 'avocat')
        self.assertIn('moyenne <strong>20.0 / 20</strong>', html)


if __name__ == '__main__':
    unittest.main()

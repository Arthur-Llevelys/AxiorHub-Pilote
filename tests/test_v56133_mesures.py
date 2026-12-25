"""5.6.133 (HV-3) : conseil d'IA fondé sur les mesures ; rien n'est conseillé sans mesure ni pour un écart faible."""
import unittest
from unittest.mock import patch

from agent import mesures133 as M

DONNEES = {'modeles': [{'nom': 'gemma4:26b', 'total': [80, 100], 'genres': {'question': [9, 10], 'acte': [8, 10]}, 'duree_s': 95},
                       {'nom': 'qwen3.5:9b', 'total': [70, 100], 'genres': {'question': [9, 10], 'acte': [6, 10]}, 'duree_s': 150}]}


class Mesures(unittest.TestCase):
    def test_genres(self):
        for q, g in (('Établis la chronologie des faits', 'chronologie'), ('Relis ce contrat et propose des corrections', 'revision'), ('Résume le dossier en une page', 'resume'),
                     ('Rédige une mise en demeure', 'acte'), ('Le bailleur peut-il refuser ?', 'question'), ('Relève les dates et montants', 'extraction')):
            self.assertEqual(M.genre(q), g, q)

    def test_conseil_seulement_si_l_ecart_est_net(self):
        with patch.object(M, 'donnees', return_value=DONNEES):
            installes = ['qwen3.5:9b', 'gemma4:26b-it-q4_K_M', 'inconnu:7b']
            self.assertEqual(M.conseil('qwen3.5:9b', installes, 'Rédige une mise en demeure')[0], 'gemma4:26b-it-q4_K_M')
            self.assertIsNone(M.conseil('qwen3.5:9b', installes, 'Le bailleur peut-il refuser ?'))       # égalité
            self.assertIsNone(M.conseil('gemma4:26b', installes, 'Rédige une mise en demeure'))
            self.assertIsNone(M.conseil('inconnu:7b', installes, 'Rédige une mise en demeure'))          # non mesuré : rien n'est affirmé
            self.assertIsNone(M.conseil('qwen3.5:9b', ['qwen3.5:9b'], 'Rédige une mise en demeure'))     # l'autre n'est pas installé

    def test_tableau(self):
        with patch.object(M, 'donnees', return_value=DONNEES):
            h = M.tableau_html()
        self.assertIn('<strong>80 %</strong>', h)
        self.assertIn('1 min 35 s', h)
        self.assertIn('Le résultat reste à relire.', h)
        with patch.object(M, 'donnees', return_value={}):
            self.assertEqual(M.tableau_html(), '')


if __name__ == '__main__':
    unittest.main()

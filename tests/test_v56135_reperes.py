"""5.6.135 : une réponse nomme l'article ou la pièce, jamais nos repères (« L1 », « doc-… »)."""
import unittest

from agent.noms_internes134 import nommer_sources

SOURCES = [
    {'id': 'L1', 'kind': 'droit', 'title': 'Article L221-18 (en vigueur)', 'reference': 'Article L221-18, Code de la consommation', 'excerpt': ''},
    {'id': 'L2', 'kind': 'droit', 'title': 'Article L221-20 (en vigueur)', 'reference': 'Article L221-20, Code de la consommation', 'excerpt': ''},
    {'id': 'L3', 'kind': 'droit', 'title': 'Article 24', 'reference': 'Article 24, Loi n° 89-462 du 6 juillet 1989', 'excerpt': ''},
    {'id': 'doc-0000000000000002', 'kind': 'document', 'title': 'Avis de livraison.pdf', 'path': 'Dossier/Avis de livraison.pdf'},
]


class Reperes(unittest.TestCase):
    def dire(self, t):
        return nommer_sources(t, SOURCES)

    def test_article_nomme(self):
        self.assertEqual(self.dire('Le délai court à compter du dernier bien (L1).'), 'Le délai court à compter du dernier bien (article L221-18 du Code de la consommation).')
        self.assertEqual(self.dire('Le délai court [L1, L3].'), 'Le délai court (article L221-18 du Code de la consommation ; article 24 de la loi n° 89-462 du 6 juillet 1989).')

    def test_article_deja_ecrit(self):
        self.assertEqual(self.dire('Au titre de l’article L221-20 (L2), rien.'), 'Au titre de l’article L221-20 du Code de la consommation, rien.')
        self.assertEqual(self.dire('Selon l’article L. 221-18 du Code de la consommation, quatorze jours [L1].'), 'Selon l’article L. 221-18 du Code de la consommation, quatorze jours.')
        self.assertEqual(self.dire('(article L. 221-18 du Code de la consommation, source L1)'), '(article L. 221-18 du Code de la consommation)')

    def test_piece_nommee(self):
        self.assertEqual(self.dire('Remis le 26 décembre 2026 (doc-0000000000000002).'), 'Remis le 26 décembre 2026 (« Avis de livraison »).')

    def test_le_reste_est_intact(self):
        for t in ('Le lot L1 du bâtiment.', 'Voir (L9).', 'Le bail (L. 145-1) court.', '', 'Appartement (L10) au rez-de-chaussée.'):
            self.assertEqual(self.dire(t), t)

    def test_la_citation_est_alors_reconnue(self):
        from agent.citations56119 import controler_reponse
        t = self.dire('Le délai court à compter du dernier bien (L1).')
        self.assertEqual(controler_reponse(t, SOURCES)['non_verifie'], [])


if __name__ == '__main__':
    unittest.main()

"""5.6.126 (lot AT) : alerte quand un texte cité dans un acte validé change.

Recette : un acte fictif cite deux articles vérifiés et un article sans code ; à la validation, seuls les articles vérifiés sont mémorisés
avec leur version ; la nuit, une nouvelle rédaction et une abrogation deviennent des alertes de « Cette nuit », une seule fois par
changement ; sans connecteur, rien n'est mémorisé. Connecteur fictif, aucun réseau.
"""
from datetime import date
import sqlite3
import unittest
from types import SimpleNamespace

from agent import revue_nuit56126 as RN, textes_cites56126 as TC


class Connecteur:
    def __init__(self, versions):
        self.versions = versions

    def article(self, q):
        v = self.versions.get((q['code'], q['num']))
        if v is None:
            return None
        return {'legiarti': v[0], 'date_debut': v[1], 'date_fin': v[2], 'etat': v[3], 'source_url': 'https://exemple.test/' + v[0]}

    def decision(self, _q):
        return None


class TextesCites(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        self.d = SimpleNamespace(db=db)
        self.item = {'id': 'it1', 'matter_id': 'D1', 'title': 'Conclusions récapitulatives'}
        self.texte = 'Au visa de l’article 1240 du Code civil et de l’article L1221-1 du Code du travail, ainsi que de l’article 12.'
        self.avant = Connecteur({('Code civil', '1240'): ('LEGIARTI000032041571', '2016-10-01', '2999-01-01', 'VIGUEUR'),
                                 ('Code du travail', 'L1221-1'): ('LEGIARTI000006900839', '2008-05-01', '2999-01-01', 'VIGUEUR')})

    def test_memorise_les_articles_verifies(self):
        self.assertEqual(TC.noter(self.d, self.item, self.texte, self.avant, date(2026, 12, 18)), 2)
        self.assertEqual(TC.noter(self.d, self.item, self.texte, None), 0)
        rows = {(r['code'], r['numero']): r['version'] for r in self.d.db.execute('SELECT * FROM textes_cites56126')}
        self.assertEqual(rows[('Code civil', '1240')], 'LEGIARTI000032041571')

    def test_alerte_une_seule_fois(self):
        TC.noter(self.d, self.item, self.texte, self.avant, date(2026, 12, 18))
        self.assertEqual(TC.surveiller(self.d, self.avant, '2026-12-19', date(2026, 12, 19)), 0)   # rien n'a changé
        apres = Connecteur({('Code civil', '1240'): ('LEGIARTI000099999999', '2027-01-01', '2999-01-01', 'VIGUEUR'),
                            ('Code du travail', 'L1221-1'): ('LEGIARTI000006900839', '2008-05-01', '2027-01-01', 'ABROGE')})
        self.assertEqual(TC.surveiller(self.d, apres, '2027-01-02', date(2027, 1, 2)), 2)
        self.assertEqual(TC.surveiller(self.d, apres, '2027-01-03', date(2027, 1, 3)), 0)       # une seule alerte par changement
        cr = RN.compte_rendu(self.d, nuit='2027-01-02')
        constats = ' '.join(x['constat'] for x in cr['lignes'])
        self.assertIn('nouvelle rédaction en vigueur depuis le 2027-01-01', constats)
        self.assertIn('abrogé le 2027-01-01', constats)
        self.assertIn('Conclusions récapitulatives', constats)
        self.assertTrue(all(x['etat'] == 'alerte' and x['genre'] == 'texte' for x in cr['lignes']))

    def test_source_indisponible(self):
        TC.noter(self.d, self.item, self.texte, self.avant, date(2026, 12, 18))

        class Panne(Connecteur):
            def article(self, q):
                raise RuntimeError('panne')
        self.assertEqual(TC.surveiller(self.d, Panne({}), '2027-01-02', date(2027, 1, 2)), 0)


if __name__ == '__main__':
    unittest.main()

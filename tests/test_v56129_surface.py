"""5.6.129 (lot RC) : recentrer la surface — chaque fonction du cœur a ses parcours navigateur et ses mesures ; la liste des fonctions peu
utilisées ou fragiles est seulement PROPOSÉE (rien n'est retiré) ; la décision du 17 décembre (5.6.123) est gardée."""
from pathlib import Path
import re
import unittest

from agent import fonctions5631 as reg, socle56122 as soc, surface56129 as R
from agent.desk import Desk
import test_agent as fx

RACINE = Path(__file__).resolve().parent.parent


class Coeur(unittest.TestCase):
    def test_chaque_fonction_du_coeur_a_parcours_et_mesure(self):
        parcours = {p.name: p.read_text(encoding='utf-8') for p in (RACINE / 'scripts').glob('parcours_*.py')}
        essais = {p.name: p.read_text(encoding='utf-8', errors='replace') for p in (RACINE / 'tests').glob('test_*.py')}
        for cle, _libelle, fids in R.COEUR:
            routes = [reg.INDEX[f][2].split('?')[0] for f in fids]
            motif = re.compile('|'.join(re.escape(r) + r'(?![\w-])' for r in routes))
            self.assertTrue(any(motif.search(t) for t in parcours.values()), cle)       # au moins un parcours navigateur
            self.assertTrue(any(motif.search(t) for t in essais.values()), cle)         # au moins une mesure (essai automatique)
            for f in fids:
                self.assertIn(f, soc.SOCLE)                                              # le cœur est toujours dans le menu

    def test_decision_du_17_decembre_gardee(self):
        for f in ('navigateur', 'signature_electronique', 'reunions', 'agents', 'mcp', 'routage', 'complement_word', 'mobile'):
            self.assertIn(f, soc.SOCLE)                                                  # expérimentales, toujours activées par défaut
            self.assertEqual(soc.maturite(f), 'experimental')


class Proposition(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def test_liste_proposee_sans_le_coeur_et_sans_ecriture(self):
        avant = self.d.db.total_changes
        lignes = R.proposition(self.d)
        self.assertEqual(self.d.db.total_changes, avant)                                 # lecture seule
        ids = {x['id'] for x in lignes}
        self.assertFalse(ids & set(R.fonctions_du_coeur()))
        self.assertIn('navigateur', ids)
        self.assertTrue(all(x['raisons'] and x['suggestion'] for x in lignes))
        html = R.section_html(self.d, '', 'administrateur')
        self.assertIn('rien n’est retiré sans votre geste', html)
        self.assertNotIn('<script', html)
        self.assertEqual(R.section_html(self.d, '', 'assistant'), '')


if __name__ == '__main__':
    unittest.main()

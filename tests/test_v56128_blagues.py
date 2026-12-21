"""5.6.128 (P15) : page cachée « Détente » — blagues d'avocats par l'IA, curseur 0 à 10, garde-fous constants.

Base temporaire réelle ; modèle simulé (aucun réseau, aucun modèle réel). Données fictives (DURAND c. MARTIN).
"""
import json
import unittest
from unittest.mock import patch

from agent import blagues56128 as B
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx


class Blagues(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def test_P15_garde_fous_identiques_a_tous_les_crans(self):
        for cran in (0, 5, 10):
            s = B.systeme(cran, 'procedure')
            self.assertIn(B.GARDE_FOUS, s)
            self.assertIn('cran %d sur 10' % cran, s)
        self.assertIn('amibe', B.systeme(0, 'profession'))
        self.assertIn('Docteur Victor von Doom', B.systeme(10, 'profession'))

    def test_P15_blague_generee_bornee_et_rien_au_journal(self):
        vus = []
        out = B.generer(self.d, 42, 'inconnu', appel=lambda m: vus.append(m) or 'Un avocat fictif plaide si bien que même le délai de forclusion recule.')
        self.assertEqual((out['cran'], out['theme']), (10, 'profession'))            # cran borné, sujet par défaut
        self.assertEqual(vus[0][0]['role'], 'system')
        self.assertNotIn('DOS-', json.dumps(vus, ensure_ascii=False))                # aucune donnée de dossier envoyée
        journal = json.dumps([dict(r) for r in self.d.db.execute("SELECT * FROM audit WHERE action='blague56128'")], ensure_ascii=False)
        self.assertNotIn('forclusion', journal)                                         # jamais le texte de la blague

    def test_P15_nom_de_partie_ecarte(self):
        with patch.object(B, '_noms_des_dossiers', lambda desk: {'durand'}):
            with self.assertRaisesRegex(Stop, 'blague_ecartee'):
                B.generer(self.d, 5, appel=lambda m: 'Maître Durand arrive en retard à l’audience.')
            self.assertTrue(B.generer(self.d, 5, appel=lambda m: 'Maître Dupont-Fictif arrive en retard.')['blague'])
        with self.assertRaisesRegex(Stop, 'blague_vide'):
            B.generer(self.d, 5, appel=lambda m: '   ')

    def test_P15_page_cachee_lien_discret_et_routes(self):
        from pathlib import Path
        from agent import about560, web440
        from agent.standalone_auth import allowed
        html = B.page(self.d, '/p', lambda titre, corps, prefix, csrf, actif: corps, 'c')
        for attendu in ('Détente', 'data-bl128-cran', 'Lire à voix haute', 'v56128-blagues.js', 'IA locale (par défaut)'):
            self.assertIn(attendu, html)
        self.assertNotIn('<script>', html)
        apropos = about560.page('/p', lambda titre, corps, prefix, csrf, actif: corps, 'c')
        self.assertIn('href="/p/detente"', apropos)
        self.assertEqual(web440.STATIC['/static/v56128-blagues.js'], 'text/javascript')
        self.assertTrue(allowed('avocat', 'POST', '/api440/' + B.PREFIXE + 'generer'))
        menu = (Path(__file__).resolve().parents[1] / 'agent' / 'fonctions5631.py').read_text(encoding='utf-8')
        self.assertNotIn('/detente', menu)                                              # jamais dans le menu


if __name__ == '__main__':
    unittest.main()

"""5.6.124 (constats de l'avocat) : voix naturelle choisie pour l'assistant (elle restait « Brindille ») ; Chatterbox qui répond mais dont
le modèle n'a pas pu se charger (filigrane : setuptools ≥ 81 sans pkg_resources) — dit, réparable, setuptools figé. Aucun réseau réel."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import chatterbox_poste56123 as C
from agent import voix_avatar56118 as VA


class Bureau:
    def __init__(self, state_dir, fournisseur='brindille'):
        self.c = {'state_dir': state_dir, 'speech568': {'provider': fournisseur}}


class VoixNaturelle(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.desk = Bureau(self.tmp.name)
        self.base = {'avatar': 'icone', 'voix_genre': 'auto'}

    def tearDown(self):
        self.tmp.cleanup()

    def test_voix_choisie_prime_sur_brindille_dans_sa_langue(self):
        with patch('agent.piper56118.installee', return_value=True):
            p = VA.plan(self.desk, 'x', 'fr', {**self.base, 'voix_naturelle': 'fr-homme'})
            self.assertEqual((p['provider'], p['voice'], p['genre']), ('piper', 'fr-homme', 'homme'))
            autre = VA.plan(self.desk, 'x', 'en', {**self.base, 'voix_naturelle': 'fr-homme'})
            self.assertNotEqual(autre['voice'], 'fr-homme')                          # voix choisie selon l'avatar, en anglais
            self.assertIn('français', autre['note'])
        self.assertEqual(VA.plan(self.desk, 'x', 'fr', self.base)['provider'], 'brindille')   # rien de choisi : comportement d'avant

    def test_voix_choisie_absente_dite(self):
        with patch('agent.piper56118.installee', return_value=False):
            p = VA.plan(self.desk, 'x', 'fr', {**self.base, 'voix_naturelle': 'fr-homme'})
        self.assertEqual(p['provider'], 'brindille')
        self.assertIn('plus installée', p['note'])

    def test_reglage_du_profil(self):
        from agent import assistant567 as A
        self.assertIn('voix_naturelle', A.PERSONNELLES)
        self.assertIn('fr-homme', A._voix_naturelles())
        self.assertEqual(A._voix_naturelles()[0], '')


class Chatterbox(unittest.TestCase):
    def test_setuptools_fige_a_l_installation_et_a_la_reparation(self):
        import tomllib
        with tempfile.TemporaryDirectory() as d:
            pp = Path(d) / 'pyproject.toml'
            pp.write_text('[project]\ndependencies = [\n    "fastapi",\n    %s\n]\n' % C.DEPENDANCE_GIT, encoding='utf-8')
            C.raccorder_projet(Path(d), Path(d) / 'moteur', False)
            self.assertIn('setuptools>=69,<81', tomllib.loads(pp.read_text(encoding='utf-8'))['project']['dependencies'])
            pp.write_text('[project]\ndependencies = [\n    "chatterbox-tts",\n]\n', encoding='utf-8')
            self.assertTrue(C.ajouter_setuptools(Path(d)))
            self.assertFalse(C.ajouter_setuptools(Path(d)))                       # une seule fois
            self.assertEqual(tomllib.loads(pp.read_text(encoding='utf-8'))['project']['dependencies'], ['chatterbox-tts', 'setuptools>=69,<81'])

    def test_sante_du_modele(self):
        class Reponse:
            def __init__(self, d):
                self.d = json.dumps(d).encode()

            def read(self, n):
                return self.d

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        class Ouvreur:
            def __init__(self, d):
                self.d = d

            def open(self, url, timeout):
                return Reponse(self.d)
        erreur = {'status': 'error', 'model_loaded': False, 'initialization_state': 'error', 'initialization_error': "'NoneType' object is not callable"}
        with tempfile.TemporaryDirectory() as d, patch('urllib.request.build_opener', return_value=Ouvreur(erreur)):
            s = C.sante(d)
        self.assertEqual((s['charge'], s['etat']), (False, 'error'))
        self.assertIn('NoneType', s['erreur'])
        with tempfile.TemporaryDirectory() as d, patch('urllib.request.build_opener', side_effect=OSError):
            self.assertIsNone(C.sante(d)['charge'])

    def test_reparer_propose_quand_le_modele_n_est_pas_charge(self):
        class Desk:
            c = {'state_dir': tempfile.gettempdir()}
        etat = {'installe': True, 'voulu': True, 'en_marche': True, 'port': 4123, 'gpu': False, 'travail': {}, 'recapitulatif': {},
                'plateforme': next(iter(C.UV))}
        with patch.object(C, 'etat', return_value=etat), patch.object(C, 'sante', return_value={'charge': False, 'etat': 'error', 'erreur': 'x'}):
            admin = C.section_html(Desk(), '/p', 'administrateur')
            avocat = C.section_html(Desk(), '/p', 'avocat')
        self.assertIn('data-v123-cbx="reparer"', admin)
        self.assertIn('n’a pas pu se charger', admin)
        self.assertNotIn('data-v123-cbx="reparer"', avocat)
        self.assertTrue(C.allowed('administrateur', 'POST', C.PREFIXE + 'reparer'))
        self.assertFalse(C.allowed('avocat', 'POST', C.PREFIXE + 'reparer'))


if __name__ == '__main__':
    unittest.main()

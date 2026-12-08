"""5.6.119 (lot 0) : outillage des essais — concurrence et tranches dans le workflow, découpage déterministe des tests et des parcours,
parcours touchés par un changement, outils absents simulés seulement en essai, facteur des délais, lecture de la sortie parallèle par
ci-annotate, liste figée des tests qui lisent le code source. Aucun réseau, aucun navigateur lancé.
"""
import importlib.util
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / 'scripts'


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


TP = charger('tests_paralleles_119', SCRIPTS / 'tests-paralleles.py')

# Tests qui lisent le code source au 2026-12-07 (nombre d'appels par fichier). Toute hausse échoue : tester le comportement.
GETSOURCE_AUTORISES = {
    'test_v56102_accord.py': 2, 'test_v56108_office.py': 1, 'test_v56109_bland.py': 1, 'test_v56109_pseudo.py': 3,
    'test_v56118_audit.py': 2, 'test_v56118_moteur.py': 1, 'test_v56118_navigateur.py': 4, 'test_v5685.py': 1, 'test_v5686.py': 3,
    'test_v5687.py': 1, 'test_v5688_agenda.py': 1, 'test_v5688_facturation.py': 4, 'test_v5688_reversibilite.py': 3,
    'test_v5689_gouvernance.py': 1, 'test_v5694_traces.py': 2, 'test_v5696_courriels.py': 1,
}


class Workflow(unittest.TestCase):
    def setUp(self):
        self.yml = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')

    def test_groupe_de_concurrence(self):
        self.assertIn('concurrency:', self.yml)
        self.assertIn('group: ${{ github.workflow }}-${{ github.ref }}', self.yml)
        self.assertIn("cancel-in-progress: ${{ github.ref != 'refs/heads/main' }}", self.yml)

    def test_suites_en_parallele_et_en_tranches(self):
        self.assertEqual(self.yml.count('python3 scripts/tests-paralleles.py -j 4 --tranche ${{ matrix.tranche }}/2'), 2)
        self.assertNotIn("python3 -m unittest discover -s tests -p 'test_*.py'", self.yml)

    def test_navigateur_complet_en_tranches(self):
        self.assertIn('--navigateur chromium -j 3 --tranche ${{ matrix.tranche }}/2', self.yml)
        self.assertIn("AXIORHUB_FACTEUR_DELAI: '2'", self.yml)


class TranchesTests(unittest.TestCase):
    def test_chaque_tache_dans_une_seule_tranche(self):
        taches = ['test_a', 'test_b', 'test_c.Un', 'test_c.Deux', 'test_d', 'test_e', 'test_f']
        durees = {'test_a': 300, 'test_c.Un': 120, 'test_c.Deux': 90, 'test_d': 5}
        for total in (1, 2, 3):
            tranches = TP.repartir_tranches(taches, total, durees)
            union = [t for tr in tranches for t in tr]
            self.assertEqual(sorted(union), sorted(taches))
            self.assertEqual(len(union), len(set(union)))

    def test_decoupage_deterministe(self):
        taches = ['m%02d' % i for i in range(40)]
        durees = {t: (i * 7) % 13 + 1 for i, t in enumerate(taches)}
        self.assertEqual(TP.repartir_tranches(taches, 2, durees), TP.repartir_tranches(list(reversed(taches)), 2, durees))

    def test_tranches_equilibrees(self):
        taches = ['m%02d' % i for i in range(30)]
        durees = {t: 10 + i for i, t in enumerate(taches)}
        charges = [sum(durees[t] for t in tr) for tr in TP.repartir_tranches(taches, 2, durees)]
        self.assertLess(abs(charges[0] - charges[1]), max(durees.values()))

    def test_lecture_de_la_tranche(self):
        self.assertEqual(TP.lire_tranche('2/3'), (2, 3))
        for faux in ('0/2', '3/2', 'deux', ''):
            with self.assertRaises(ValueError):
                TP.lire_tranche(faux)

    def test_sans_reference_meme_decoupage_partout(self):
        """Dépôt public et archive : pas de référence des durées ; toutes les machines calculent alors le même découpage complet."""
        with patch.object(TP, 'DUREES_REFERENCE', ROOT / 'absent-reference.json'):
            self.assertEqual(TP._charger_durees(reference=True), {})
        taches = ['test_v%03d' % i for i in range(50)] + ['test_v999.Classe%d' % i for i in range(4)]
        a = TP.repartir_tranches(taches, 2, {})
        self.assertEqual(a, TP.repartir_tranches(list(reversed(taches)), 2, {}))
        self.assertEqual(sorted(a[0] + a[1]), sorted(taches))
        self.assertLessEqual(abs(len(a[0]) - len(a[1])), 4)

    def test_reference_versionnee(self):
        ref = SCRIPTS / 'durees-tests-reference.json'
        if not ref.is_file():
            self.skipTest('référence des durées absente (dépôt public, archive livrée)')
        with patch.object(TP, 'DUREES', ROOT / 'absent-durees.json'):
            self.assertTrue(TP._charger_durees())
        self.assertEqual(TP._charger_durees(reference=True), TP._charger_durees.__globals__['json'].loads(ref.read_text(encoding='utf-8')))


class SortieParallele(unittest.TestCase):
    def test_nom_au_format_unittest(self):
        self.assertEqual(TP.nom_unittest('test_v1.Classe.test_x'), 'test_x (test_v1.Classe.test_x)')
        self.assertEqual(TP.nom_unittest('test_v1'), 'test_v1')

    def test_ci_annotate_lit_la_sortie_parallele(self):
        recette = charger('recette_119', ROOT / 'recette.py')
        sortie = '\n'.join(['=' * 70, 'FAIL: %s' % TP.nom_unittest('test_v1.Classe.test_x'), '-' * 70, 'Traceback (most recent call last):',
                            'AssertionError: 1 != 2', '-' * 70, 'Ran 12 tests in 3.200s', '', 'FAILED (failures=1, skipped=2)'])
        statut, resume, echecs = recette.parse(sortie)
        self.assertEqual(statut, 'echec')
        self.assertIn('12 test(s)', resume)
        self.assertEqual(echecs, ['test_x (test_v1.Classe.test_x)'])
        self.assertEqual(recette.reasons(sortie)['test_x (test_v1.Classe.test_x)'], 'AssertionError: 1 != 2')

    def test_resume_github(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            chemin = Path(d) / 'resume.md'
            with patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': str(chemin)}):
                TP.resume_github([{'erreurs': [], 'echecs': [('test_v1.C.test_x', 'Traceback\nAssertionError: écart')]}], 12, 90.0)
            texte = chemin.read_text(encoding='utf-8')
        self.assertIn('12 tests', texte)
        self.assertIn('`test_v1.C.test_x` : AssertionError: écart', texte)


class Parcours(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        sys.path[:0] = [str(SCRIPTS), str(ROOT)]
        cls.P = charger('parcours_navigateur_119', SCRIPTS / 'parcours-navigateur.py')

    def ids(self):
        return [i for i, _, _ in self.P.PARCOURS]

    def test_socle_et_parcours_touches(self):
        choisis = self.P.parcours_touches(['agent/factures56118.py'])
        for socle in self.P.SOCLE_PARCOURS:
            self.assertIn(socle, choisis)
        self.assertIn('P118d', choisis)
        self.assertLess(len(choisis), len(self.ids()) // 4)

    def test_fichier_de_parcours_modifie(self):
        self.assertIn('P118u', self.P.parcours_touches(['scripts/parcours_p118u.py']))

    def test_fichier_central_rejoue_tout(self):
        self.assertEqual(self.P.parcours_touches(['agent/web.py']), self.ids())

    def test_tranches_des_parcours(self):
        tranches = self.P.repartir_tranches(self.ids(), 2)
        self.assertEqual(sorted(tranches[0] + tranches[1]), sorted(self.ids()))
        self.assertFalse(set(tranches[0]) & set(tranches[1]))

    def test_facteur_des_delais(self):
        import parcours_delai
        with patch.dict(os.environ, {'AXIORHUB_FACTEUR_DELAI': '2'}):
            self.assertEqual(parcours_delai.facteur(), 2.0)
        with patch.dict(os.environ, {'AXIORHUB_FACTEUR_DELAI': 'n'}):
            self.assertEqual(parcours_delai.facteur(), 1.0)
        with patch.dict(os.environ, {'AXIORHUB_FACTEUR_DELAI': '50'}):
            self.assertEqual(parcours_delai.facteur(), 5.0)

    def test_attentes_multipliees(self):
        source = (SCRIPTS / 'parcours-navigateur.py').read_text(encoding='utf-8')
        self.assertIn('time.monotonic() + delai * _facteur_delai()', source)
        self.assertIn('set_default_timeout(30000 * _facteur_delai())', source)


class OutilsAbsents(unittest.TestCase):
    def test_ignore_sans_mode_essai(self):
        from agent import portable
        with patch.dict(os.environ, {'AXIORHUB_SANS_OUTILS': 'python,libreoffice'}, clear=False):
            os.environ.pop('AXIORHUB_ESSAIS', None)
            self.assertFalse(portable._sans_outil('libreoffice'))

    def test_honore_en_essai(self):
        from agent import portable
        with patch.dict(os.environ, {'AXIORHUB_SANS_OUTILS': 'libreoffice,pandoc', 'AXIORHUB_ESSAIS': '1'}):
            self.assertTrue(portable._sans_outil('libreoffice'))
            self.assertTrue(portable._sans_outil('soffice'))
            self.assertIsNone(portable.which('soffice'))
            self.assertFalse(portable._sans_outil('tesseract'))

    def test_pandoc_suit_la_simulation(self):
        from agent import pandoc56118
        with patch.dict(os.environ, {'AXIORHUB_SANS_OUTILS': 'pandoc', 'AXIORHUB_ESSAIS': '1'}), \
                patch.object(pandoc56118, 'COMMANDE_ESSAI', ''):
            self.assertIsNone(pandoc56118.executable(None))


class TestsFragiles(unittest.TestCase):
    def test_pas_de_nouveau_getsource(self):
        trouves = {}
        for f in sorted((ROOT / 'tests').glob('test_*.py')):
            if f.name == Path(__file__).name:
                continue
            n = len(re.findall(r'getsource\(', f.read_text(encoding='utf-8', errors='replace')))
            if n:
                trouves[f.name] = n
        nouveaux = {k: v for k, v in trouves.items() if v > GETSOURCE_AUTORISES.get(k, 0)}
        self.assertEqual(nouveaux, {}, 'tester le comportement, pas le texte du code')


if __name__ == '__main__':
    unittest.main()

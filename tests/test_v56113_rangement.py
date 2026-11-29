"""5.6.113 (lot 0.1) : rangement de la racine du dépôt.

- la racine ne garde que la validation de la version courante (la plus récente) ; les autres VALIDATION-*.json, les CONFORMITE-* et les
  recettes, installations et journaux datés sont dans docs/historique/ ; les diagnostics ponctuels diagnostic-v*.py et les vestiges de la
  passerelle vocale sont retirés ;
- ``fonctions_etat5689`` trouve la validation à la racine, puis dans docs/historique/validations/ ;
- l'application Windows n'embarque pas docs/historique ;
- RELEASE-FILES.json reste la liste exacte que reconstruit scripts/build-release.py depuis l'index Git.
"""
import importlib.util
import json
from pathlib import Path
import re
import shutil
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
HISTORIQUE = ROOT / 'docs' / 'historique'
VESTIGES = ('activate-local-dictation.py', 'install-vocal-bridge.py', 'test-vocal-bridge.py', 'diagnostic-vocal.py')


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, ROOT / 'scripts' / fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def version_de(nom):
    return tuple(int(x) for x in re.fullmatch(r'VALIDATION-(\d+(?:\.\d+)*)\.json', nom).group(1).split('.'))


class Racine(unittest.TestCase):
    def test_R01_une_seule_validation_a_la_racine_la_plus_recente(self):
        from agent import __version__
        racine = sorted(p.name for p in ROOT.glob('VALIDATION-*.json'))
        self.assertLessEqual(len(racine), 1, racine)
        historique = [p.name for p in (HISTORIQUE / 'validations').glob('VALIDATION-*.json')]
        self.assertGreater(len(historique), 100)
        if racine:
            courante = version_de(racine[0])
            # version courante = dernière validée : jamais au-delà de la version publiée, jamais plus ancienne que l'historique
            self.assertLessEqual(courante, tuple(int(x) for x in __version__.split('.')))
            self.assertFalse([n for n in historique if version_de(n) >= courante])
        self.assertFalse(set(racine) & set(historique))
        self.assertEqual(list(ROOT.glob('VALIDATION-*.md')), [])

    def test_R02_ni_conformite_ni_diagnostic_ponctuel_ni_vestige_vocal(self):
        self.assertEqual(list(ROOT.glob('CONFORMITE-*')), [])
        self.assertEqual(list(ROOT.glob('diagnostic-v*')), [])
        for nom in VESTIGES:
            self.assertFalse((ROOT / nom).exists(), nom)
        self.assertEqual(len(list((HISTORIQUE / 'conformite').glob('CONFORMITE-*.md'))), 19)

    def test_R03_recettes_installations_et_journaux_dates_dans_l_historique(self):
        for nom in ('RECETTE-5.6.7.md', 'RECETTE-5.6.8.md', 'RECETTE-5.6.9.md', 'INSTALLATION-5.6.7.md', 'INSTALLATION-5.6.8.md',
                    'INSTALLATION-5.6.9.md', 'CHANGELOG-5.6.8.md', 'CHANGELOG-5.6.9.md'):
            self.assertFalse((ROOT / nom).exists(), nom)
            self.assertTrue((HISTORIQUE / nom).is_file(), nom)
        for nom in ('RECETTE-5.6.82.md', 'RECETTE-5.6.83.md', 'MISE-A-JOUR-5.6.109.md', 'DEPLOIEMENT-BUDGET-5.6.89.md', 'EXPLOITATION-5.6.89.md'):
            self.assertFalse((ROOT / 'docs' / nom).exists(), nom)
            self.assertTrue((HISTORIQUE / nom).is_file(), nom)
        # renvoi d'un document vivant vers un document rangé : chemin à jour
        self.assertIn('docs/historique/EXPLOITATION-5.6.89.md', (ROOT / 'docs' / 'REVERSIBILITE-5.6.88.md').read_text(encoding='utf-8'))
        # ce qui reste à la racine parce que le code ou les paquets le citent
        for nom in ('exapp.py', 'docker-compose.voice568.yml', 'NOTICE-row-bot', 'recette.py', 'installer.py', 'install-interface.py', 'poste.py',
                    'CHANGELOG.md', 'RELEASE-FILES.json'):
            self.assertTrue((ROOT / nom).exists(), nom)


class PreuveDePublication(unittest.TestCase):
    def setUp(self):
        from agent import __version__
        from agent import fonctions_etat5689 as etat
        self.version, self.etat = __version__, etat
        self.dossier = Path(tempfile.mkdtemp(prefix='axh-rangement-'))
        self.addCleanup(shutil.rmtree, self.dossier, True)

    def ecrire(self, rel, date):
        fichier = self.dossier / rel / ('VALIDATION-%s.json' % self.version)
        fichier.parent.mkdir(parents=True, exist_ok=True)
        fichier.write_text(json.dumps({'version': self.version, 'date_utc': date}), encoding='utf-8')

    def test_P01_validation_trouvee_dans_l_historique(self):
        self.ecrire('docs/historique/validations', '2026-01-02T00:00:00+00:00')
        self.assertEqual(self.etat._preuve_de_publication(self.dossier), (self.version, '2026-01-02'))

    def test_P02_la_racine_prime_sur_l_historique(self):
        self.ecrire('docs/historique/validations', '2026-01-02T00:00:00+00:00')
        self.ecrire('', '2026-03-04T00:00:00+00:00')
        self.assertEqual(self.etat._preuve_de_publication(self.dossier), (self.version, '2026-03-04'))

    def test_P03_aucune_validation_date_vide(self):
        self.assertEqual(self.etat._preuve_de_publication(self.dossier), (self.version, ''))
        (self.dossier / ('VALIDATION-%s.json' % self.version)).write_text('[]', encoding='utf-8')     # contenu inattendu : pas d'exception
        self.assertEqual(self.etat._preuve_de_publication(self.dossier), (self.version, ''))

    def test_P04_depot_reel_la_validation_de_la_version_publiee_est_trouvee_ou_absente(self):
        fichier = self.etat._fichier_validation(self.version)
        if fichier is not None:
            self.assertIn(fichier.parent, (ROOT, HISTORIQUE / 'validations'))
            self.assertTrue(self.etat.DATE_PREUVE)


class ApplicationWindows(unittest.TestCase):
    def test_W01_zip_windows_sans_historique(self):
        build = charger('build_windows_56113', 'build-windows.py')
        self.assertIn('docs/historique', build.DATA_EXCLUDED)
        cibles = {Path(src).resolve().relative_to(ROOT).as_posix() for src, _ in build.datas()}
        self.assertTrue(any(HISTORIQUE.rglob('*.md')))                       # l'historique existe : l'exclusion est réellement exercée
        self.assertFalse([c for c in cibles if c.startswith('docs/historique/') or c == 'docs/historique'])
        self.assertIn('docs/GUIDE-POSTE-10-MINUTES.md', cibles)              # le reste de docs/ est toujours embarqué
        self.assertTrue(build.exclu(ROOT / 'docs' / 'historique' / 'validations' / 'VALIDATION-5.6.1.json'))
        self.assertFalse(build.exclu(ROOT / 'docs' / 'historique-bis.md'))


class ListeDeLivraison(unittest.TestCase):
    def test_L01_release_files_identique_a_la_reconstruction_depuis_git(self):
        if not (ROOT / '.git').exists() or not shutil.which('git'):
            self.skipTest('copie sans index Git : la liste ne peut pas être reconstruite')
        attendu = json.loads(charger('build_release_56113', 'build-release.py').files()['RELEASE-FILES.json'])
        liste = json.loads((ROOT / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        self.assertEqual(liste, attendu)
        self.assertFalse([n for n in liste if '/' not in n and (n.startswith('CONFORMITE-') or n.startswith('diagnostic-v') or n in VESTIGES)])
        self.assertLessEqual(len([n for n in liste if '/' not in n and n.startswith('VALIDATION-')]), 1)
        self.assertIn('tests/test_v56113_rangement.py', liste)


if __name__ == '__main__':
    unittest.main()

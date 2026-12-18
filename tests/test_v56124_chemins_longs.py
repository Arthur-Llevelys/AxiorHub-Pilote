"""5.6.124 (correctif) : installation Windows et lecture des modèles fournis au-delà de 260 caractères.

Avec un nom de compte Windows long, le chemin d'un modèle fourni (« Formalités (annonce, attestation, déclaration, pouvoir) — modèle
(2).docx ») dépassait 260 caractères pendant la copie : Windows sans chemins longs activés (réglage par défaut) refusait le fichier et
l'installation s'arrêtait (« [Errno 2] No such file or directory »). L'installation et la lecture des modèles passent désormais par la forme
étendue ``\\\\?\\`` des chemins. Données fictives, aucun service contacté, aucune installation réelle touchée (dossiers redirigés)."""
import os
from pathlib import Path
import shutil
import sys
import unittest
from unittest.mock import patch
import zipfile

from sqlite_cleanup import TempDir

ROOT = Path(__file__).resolve().parents[1]
# nom de dossier et de fichier longs, accentués, comme ceux des modèles fournis (moins de 255 octets par élément)
DOSSIER = 'Formalités (annonce, attestation, déclaration, pouvoir) — dossier fictif de démonstration'
FICHIER = 'Formalités (annonce, attestation, déclaration, pouvoir) — modèle fictif pour essai de chemin long (2).docx'
PROFOND = '/'.join(['_internal', 'agent', 'data', 'modeles_fournis56122', DOSSIER, DOSSIER, FICHIER])


class CheminLong(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT))
        from windows import deploiement
        self.d = deploiement

    @unittest.skipUnless(os.name == 'nt', 'forme étendue propre à Windows')
    def test_formes(self):
        self.assertEqual(str(self.d.chemin_long('C:\\A\\b')), '\\\\?\\C:\\A\\b')
        self.assertEqual(str(self.d.chemin_long('\\\\serveur\\partage\\x')), '\\\\?\\UNC\\serveur\\partage\\x')
        deja = self.d.chemin_long('C:\\A')
        self.assertEqual(self.d.chemin_long(deja), deja)                      # jamais deux préfixes

    @unittest.skipIf(os.name == 'nt', 'hors Windows seulement')
    def test_hors_windows_inchange(self):
        self.assertEqual(self.d.chemin_long('/tmp/x'), Path('/tmp/x'))


class InstallationProfonde(unittest.TestCase):
    def setUp(self):
        sys.path.insert(0, str(ROOT))
        from windows import deploiement
        self.d = deploiement
        self.tmp = TempDir(); self.addCleanup(self.tmp.cleanup)
        base = Path(self.tmp.name)
        # racine délibérément longue, comme sous un nom de compte long : le modèle dépasse 260 caractères une fois installé
        racine = base / ('local-' + 'compte-fictif-tres-long-' * 3) / 'Programs' / 'AxiorHub Pilote'
        self.addCleanup(lambda: shutil.rmtree(self.d.chemin_long(base), ignore_errors=True))   # avant TempDir (ordre inverse)
        self.env = patch.dict(os.environ, {'AXIORHUB_WIN_LOCALAPPDATA': str(base / 'local'), 'AXIORHUB_WIN_RACINE': str(racine),
                                           'AXIORHUB_WIN_MENU': str(base / 'menu'), 'AXIORHUB_WIN_BUREAU': str(base / 'bureau'),
                                           'AXIORHUB_WIN_DEMARRAGE': str(base / 'demarrage')})
        self.env.start(); self.addCleanup(self.env.stop)
        self.archive = base / 'app.zip'
        with zipfile.ZipFile(self.archive, 'w') as z:
            z.writestr('AxiorHub Pilote/AxiorHub Pilote.exe', b'MZ factice')
            z.writestr('AxiorHub Pilote/' + PROFOND, b'PK modele fictif')
        self.root = self.d.install_root()

    def test_installation_mise_a_jour_desinstallation(self):
        cibles = []
        vraie = zipfile.ZipFile.extractall

        def extraire(z, path=None, *a, **k):
            cibles.append(str(path))
            return vraie(z, path, *a, **k)
        reste = self.d.chemin_long(self.root / '.installation-interrompue' / Path(PROFOND).parent)   # reste d'un essai interrompu
        os.makedirs(reste)
        (reste / FICHIER).write_bytes(b'partiel')
        with patch.object(zipfile.ZipFile, 'extractall', extraire):
            exe = self.d.install(self.archive, '9.9.0', shortcuts=False, registry=False)
        self.assertEqual(exe, self.root / 'app-9.9.0' / 'AxiorHub Pilote.exe')   # chemin ordinaire pour raccourcis et registre
        if os.name == 'nt':
            self.assertTrue(cibles and cibles[0].startswith('\\\\?\\'), cibles)    # copie en forme étendue
        modele = self.root / 'app-9.9.0' / PROFOND
        self.assertGreater(len(str(modele)), 260)
        self.assertEqual(self.d.chemin_long(modele).read_bytes(), b'PK modele fictif')
        self.assertEqual(list(self.root.glob('.installation-*')), [])          # dossier temporaire retiré
        self.d.install(self.archive, '9.9.1', shortcuts=False, registry=False)    # mise à jour : l'ancienne version profonde est retirée
        self.assertFalse(self.d.chemin_long(self.root / 'app-9.9.0').exists())
        self.assertTrue(self.d.chemin_long(self.root / 'app-9.9.1' / PROFOND).is_file())
        self.d.uninstall(shortcuts=False, registry=False, detach=False)
        self.assertFalse(self.d.chemin_long(self.root).exists())


class ModelesFournisProfonds(unittest.TestCase):
    def test_lecture_au_dela_de_260(self):
        sys.path.insert(0, str(ROOT))
        from agent import dossier_modeles56122 as DM
        tmp = TempDir(); self.addCleanup(tmp.cleanup)
        base = Path(tmp.name) / ('modeles-' + 'cabinet-fictif-' * 6)
        self.addCleanup(lambda: shutil.rmtree(DM._chemin_long(base), ignore_errors=True))
        dossier = DM._chemin_long(base / DOSSIER / DOSSIER)
        os.makedirs(dossier)
        (dossier / FICHIER).write_bytes(b'PK modele fictif')
        self.assertGreater(len(str(base / DOSSIER / DOSSIER / FICHIER)), 260)
        liste = DM.fichiers(str(base))
        self.assertEqual([(p.name, sous) for p, sous in liste], [(FICHIER, DOSSIER)])
        self.assertEqual(liste[0][0].read_bytes(), b'PK modele fictif')        # plus « illisible »


if __name__ == '__main__':
    unittest.main()

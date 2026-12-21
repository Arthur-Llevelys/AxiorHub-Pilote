"""5.6.128 : signature des éditeurs (Apple : Developer ID, exécution renforcée, notarisation de l'application ; Windows : Authenticode).

Rien ne s'active sans identité fournie par l'auteur (secrets du dépôt, variables d'environnement) ; aucune identité ni clé dans le code.
Tout est vérifié sans Mac ni certificat : seules les commandes préparées sont examinées, rien n'est lancé.
"""
import hashlib
import importlib.util
from pathlib import Path
import plistlib
import re
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, ROOT / chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


IDENTITE = {'APPLE_DEVELOPER_ID': 'Developer ID Application: Cabinet Fictif (ABCDE12345)'}
CLE_API = {'APPLE_API_KEY_PATH': '/tmp/cle.p8', 'APPLE_API_KEY_ID': 'CLEFICTIVE', 'APPLE_API_ISSUER': '00000000-0000-0000-0000-000000000000'}


class Apple(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.B = charger('build_macos_56128', 'scripts/build-macos.py')

    def test_S01_autorisations_minimales(self):
        with open(ROOT / 'macos' / 'axiorhub.entitlements', 'rb') as f:
            autorisations = plistlib.load(f)
        self.assertEqual(autorisations, {'com.apple.security.cs.allow-unsigned-executable-memory': True,
                                         'com.apple.security.cs.disable-library-validation': True})
        for interdite in ('com.apple.security.get-task-allow', 'com.apple.security.cs.allow-dyld-environment-variables'):
            self.assertNotIn(interdite, autorisations)

    def test_S02_signature_avec_execution_renforcee_et_autorisations(self):
        self.assertEqual(self.B.commandes_signature('/x/A.app', env={}), [])
        signe = self.B.commandes_signature('/x/A.app', env=IDENTITE)[0]
        self.assertEqual(signe[signe.index('--options') + 1], 'runtime')
        self.assertTrue(Path(signe[signe.index('--entitlements') + 1]).is_file())
        self.assertIn('--timestamp', signe)
        self.assertEqual(signe[-2:], [IDENTITE['APPLE_DEVELOPER_ID'], '/x/A.app'])

    def test_S03_essai_ad_hoc_dans_les_memes_conditions(self):
        essai = self.B.commandes_essai_runtime('/x/A.app')
        signe = self.B.commandes_signature('/x/A.app', env=IDENTITE)[0]
        self.assertEqual(essai[0][essai[0].index('--sign') + 1], '-')               # ad hoc : aucune identité
        self.assertEqual(essai[0][essai[0].index('--entitlements') + 1], signe[signe.index('--entitlements') + 1])
        self.assertIn('runtime', essai[0])
        self.assertEqual(essai[1][:2], ['codesign', '--verify'])

    def test_S04_notarisation_de_l_application_puis_agrafage(self):
        self.assertEqual(self.B.commandes_notarisation_app('/t/n.zip', '/x/A.app', env={}), [])
        self.assertEqual(self.B.commandes_notarisation_app('/t/n.zip', '/x/A.app', env=IDENTITE), [])   # sans identifiants
        cmds = self.B.commandes_notarisation_app('/t/n.zip', '/x/A.app', env={**IDENTITE, **CLE_API})
        self.assertEqual([c[0] for c in cmds], ['ditto', 'xcrun', 'xcrun'])
        self.assertEqual(cmds[0][-2:], ['/x/A.app', '/t/n.zip'])
        self.assertEqual(cmds[1][:3], ['xcrun', 'notarytool', 'submit'])
        self.assertEqual(cmds[1][3], '/t/n.zip')
        self.assertIn('--wait', cmds[1])
        self.assertEqual(cmds[2], ['xcrun', 'stapler', 'staple', '/x/A.app'])
        for cmd in cmds + self.B.commandes_notarisation('/x/A.dmg', env={**IDENTITE, **CLE_API}):
            self.assertFalse([a for a in cmd if a in ('--password', '-p')])        # aucun mot de passe sur une ligne de commande

    def test_S05_image_disque_inchangee(self):
        dmg = self.B.commandes_notarisation('/x/A.dmg', env={**IDENTITE, 'APPLE_NOTARY_PROFILE': 'axiorhub'})
        self.assertEqual([c[:3] for c in dmg], [['codesign', '--force', '--timestamp'], ['xcrun', 'notarytool', 'submit'],
                                                ['xcrun', 'stapler', 'staple']])
        self.assertEqual(len(self.B.commandes_notarisation('/x/A.dmg', env=IDENTITE)), 1)   # signée, non notarisée

    def test_S06_essai_runtime_refuse_hors_mac(self):
        with patch.object(self.B.sys, 'platform', 'linux'), patch.object(self.B, '_run') as lancer:
            self.assertEqual(self.B.main(['--essai-runtime', '/x/A.app']), 2)
        lancer.assert_not_called()

    def test_S07_aucune_identite_dans_le_code(self):
        for chemin in ('scripts/build-macos.py', '.github/workflows/tests.yml', 'docs/SIGNATURE-EDITEURS.md'):
            texte = (ROOT / chemin).read_text(encoding='utf-8')
            self.assertNotRegex(texte, r'Developer ID Application: [A-Z][a-z]+ [A-Z]', chemin)
            self.assertNotRegex(texte, r'-----BEGIN', chemin)


class IntegrationContinue(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.yml = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
        debut = cls.yml.index('\n  macos:\n')
        fin = cls.yml.index('\n  navigateur:\n')
        cls.macos = cls.yml[debut:fin]

    def test_S08_secrets_seulement_par_le_depot(self):
        for secret in ('APPLE_CERTIFICAT_P12', 'APPLE_CERTIFICAT_MOT_DE_PASSE', 'APPLE_IDENTITE', 'APPLE_API_CLE_P8',
                       'APPLE_API_CLE_ID', 'APPLE_API_EMETTEUR'):
            self.assertIn('${{ secrets.%s }}' % secret, self.macos)
            self.assertIn(secret, (ROOT / 'docs' / 'SIGNATURE-EDITEURS.md').read_text(encoding='utf-8'))
        self.assertNotRegex(self.macos, r'echo "\$(CERTIFICAT|MOT_DE_PASSE|CLE_API)')   # jamais affichés

    def test_S09_etapes_dans_l_ordre(self):
        ordre = ['Identité Apple', 'Application et image disque (construction)', 'Essai de démarrage (sans fenêtre',
                 "Essai de démarrage avec l'exécution renforcée", 'Signature Apple et notarisation contrôlées',
                 'Trousseau temporaire et clé d\'API retirés']
        positions = [self.macos.index(e) for e in ordre]
        self.assertEqual(positions, sorted(positions))
        retrait = self.macos[self.macos.index("Trousseau temporaire"):]
        self.assertIn('if: always()', retrait.split('- name:')[0])
        self.assertIn('--essai-runtime', self.macos)
        self.assertIn("if: env.APPLE_DEVELOPER_ID != ''", self.macos)


class Windows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.W = charger('build_windows_56128', 'scripts/build-windows.py')

    def test_S10_rien_sans_certificat(self):
        self.assertEqual(self.W.commandes_signature_windows(['a.exe'], env={}), [])
        with patch.object(self.W, 'subprocess') as sp:
            self.assertEqual(self.W.signer_windows(['a.exe']), 'non signé')
        sp.run.assert_not_called()

    def test_S11_certificat_du_magasin(self):
        env = {'AXIORHUB_WIN_CERT_SHA1': 'AB CD EF 01 23'}
        cmds = self.W.commandes_signature_windows(['a.exe', 'b.exe'], env=env, signtool='st')
        self.assertEqual(cmds[0], ['st', 'sign', '/sha1', 'ABCDEF0123', '/fd', 'SHA256', '/tr', self.W.HORODATAGE_DEFAUT, '/td', 'SHA256',
                                   'a.exe', 'b.exe'])
        self.assertEqual(cmds[1], ['st', 'verify', '/pa', 'a.exe', 'b.exe'])
        cmds = self.W.commandes_signature_windows(['a.exe'], env={**env, 'AXIORHUB_WIN_HORODATAGE': 'http://tsa.exemple'})
        self.assertEqual(cmds[0][cmds[0].index('/tr') + 1], 'http://tsa.exemple')

    def test_S12_artifact_signing(self):
        env = {'AXIORHUB_WIN_ARTIFACT_DLIB': r'C:\outils\Azure.CodeSigning.Dlib.dll', 'AXIORHUB_WIN_ARTIFACT_JSON': r'C:\outils\meta.json',
               'AXIORHUB_WIN_CERT_SHA1': 'ABCDEF'}
        signe = self.W.commandes_signature_windows(['a.exe'], env=env, signtool='st')[0]
        self.assertEqual(signe[signe.index('/dlib') + 1], env['AXIORHUB_WIN_ARTIFACT_DLIB'])
        self.assertEqual(signe[signe.index('/dmdf') + 1], env['AXIORHUB_WIN_ARTIFACT_JSON'])
        self.assertEqual(signe[signe.index('/tr') + 1], self.W.HORODATAGE_MICROSOFT)
        self.assertNotIn('/sha1', signe)                                            # Artifact Signing a la priorité

    def test_S13_par_lots(self):
        fichiers = ['f%03d.dll' % i for i in range(self.W.PAR_LOT * 2 + 5)]
        cmds = self.W.commandes_signature_windows(fichiers, env={'AXIORHUB_WIN_CERT_SHA1': 'AB'}, signtool='st')
        signes = [c for c in cmds if c[1] == 'sign']
        verifs = [c for c in cmds if c[1] == 'verify']
        self.assertEqual((len(signes), len(verifs)), (3, 3))
        self.assertEqual(sum(len([a for a in c if a.endswith('.dll')]) for c in signes), len(fichiers))
        self.assertTrue(all(c[1] == 'sign' for c in cmds[:3]))                     # toutes les signatures avant les vérifications

    def test_S14_fichiers_a_signer(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            for nom in ('AxiorHub Pilote.exe', 'axiorhub-service.exe', '_internal/python312.dll', '_internal/x.pyd', 'docs/a.md'):
                (d / nom).parent.mkdir(parents=True, exist_ok=True)
                (d / nom).write_bytes(b'x')
            self.assertEqual([f.name for f in self.W.fichiers_a_signer(d, env={})], ['AxiorHub Pilote.exe', 'axiorhub-service.exe'])
            tout = [f.relative_to(d).as_posix() for f in self.W.fichiers_a_signer(d, env={'AXIORHUB_WIN_SIGNER_TOUT': '1'})]
            self.assertEqual(sorted(tout), ['AxiorHub Pilote.exe', '_internal/python312.dll', '_internal/x.pyd', 'axiorhub-service.exe'])

    def test_S15_signtool(self):
        self.assertEqual(self.W.signtool_windows(env={'AXIORHUB_SIGNTOOL': r'C:\kit\signtool.exe'}), r'C:\kit\signtool.exe')
        self.assertTrue(self.W.signtool_windows(env={}).lower().endswith('signtool') or
                        self.W.signtool_windows(env={}).lower().endswith('signtool.exe'))

    def test_S16_signature_executee_et_verifiee(self):
        appels = []
        with patch.dict(self.W.os.environ, {'AXIORHUB_WIN_CERT_SHA1': 'AB12'}, clear=False), \
                patch.object(self.W.subprocess, 'run', side_effect=lambda cmd, check: appels.append(cmd)), \
                patch.object(self.W, 'signtool_windows', return_value='st'):
            mode = self.W.signer_windows(['a.exe'])
        self.assertEqual([c[1] for c in appels], ['sign', 'verify'])
        self.assertEqual(mode, 'certificat AB12')


def sortie(r):
    """Sortie de PowerShell (page de codes de la console : décodée sans échec)."""
    return (r.stdout + r.stderr).decode('cp850', errors='replace')


class SignerVersion(unittest.TestCase):
    """D1 : la signature de code de l'installateur se fait sur le poste de l'avocat, dans signer-version.ps1, avant les .sig."""

    @classmethod
    def setUpClass(cls):
        cls.texte = (ROOT / 'scripts' / 'signer-version.ps1').read_text(encoding='utf-8-sig')

    def test_S18_parametres_et_ordre(self):
        for param in ('$CertificatWindows = $env:AXIORHUB_WIN_CERT_SHA1', '[string]$Horodatage', '$Signtool = $env:AXIORHUB_SIGNTOOL'):
            self.assertIn(param, self.texte)
        authenticode = self.texte.index('sign /sha1 $empreinte')
        self.assertLess(authenticode, self.texte.index('Get-FileHash'))                # empreinte refaite après la signature de code
        self.assertLess(self.texte.index('Get-FileHash'), self.texte.index('ssh-keygen -Y sign'))   # .sig sur l'installateur signé
        self.assertIn('verify /pa $setup', self.texte)
        self.assertNotIn('Read-Host', self.texte)                                      # le code de la carte n'est jamais demandé ici
        self.assertNotRegex(self.texte, r'/p\s|/f\s.*\.pfx')                          # ni mot de passe ni fichier de clé

    @unittest.skipUnless(sys.platform == 'win32', 'PowerShell de Windows')
    def test_S19_signature_de_code_avec_un_faux_signtool(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            setup = d / 'AxiorHub-Pilote-Setup-9.9.9.exe'
            setup.write_bytes(b'MZ installateur fictif')
            (d / 'cle').write_text('pas une cle', encoding='ascii')                    # fausse clé : ssh-keygen refusera ensuite
            (d / 'cle.pub').write_text('ssh-ed25519 AAAAfictif essai', encoding='ascii')
            journal = d / 'signtool.log'
            faux = d / 'signtool.cmd'
            faux.write_text('@echo %* >> "' + str(journal) + '"\r\n@exit /b 0\r\n', encoding='ascii')
            empreinte = 'AB' * 20
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                str(ROOT / 'scripts' / 'signer-version.ps1'), '-Version', '9.9.9', '-Dossier', str(d), '-Cle', str(d / 'cle'),
                                '-CertificatWindows', empreinte, '-Signtool', str(faux)],
                               capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
            appels = journal.read_text(encoding='ascii', errors='replace').splitlines()
            self.assertEqual([a.split()[0] for a in appels], ['sign', 'verify'], sortie(r))
            self.assertIn('/sha1 ' + empreinte, appels[0])
            self.assertIn('/tr http://timestamp.digicert.com', appels[0])
            somme = hashlib.sha256(setup.read_bytes()).hexdigest()
            self.assertEqual((d / (setup.name + '.sha256')).read_bytes(), ('%s *%s\n' % (somme, setup.name)).encode('ascii'))

    @unittest.skipUnless(sys.platform == 'win32', 'PowerShell de Windows')
    def test_S20_empreinte_invalide_refusee(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / 'cle').write_text('x', encoding='ascii')
            (d / 'cle.pub').write_text('ssh-ed25519 AAAA x', encoding='ascii')
            r = subprocess.run(['powershell', '-NoProfile', '-NonInteractive', '-ExecutionPolicy', 'Bypass', '-File',
                                str(ROOT / 'scripts' / 'signer-version.ps1'), '-Version', '9.9.9', '-Dossier', str(d), '-Cle', str(d / 'cle'),
                                '-CertificatWindows', 'pas-une-empreinte'],
                               capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn('Empreinte de certificat invalide', sortie(r))


class Documentation(unittest.TestCase):
    def test_S17_guide_et_renvois(self):
        guide = (ROOT / 'docs' / 'SIGNATURE-EDITEURS.md').read_text(encoding='utf-8')
        for variable in ('AXIORHUB_WIN_CERT_SHA1', 'AXIORHUB_WIN_ARTIFACT_DLIB', 'AXIORHUB_WIN_ARTIFACT_JSON', 'AXIORHUB_WIN_HORODATAGE',
                         'AXIORHUB_SIGNTOOL', 'AXIORHUB_WIN_SIGNER_TOUT'):
            self.assertIn(variable, guide)
            self.assertIn(variable, (ROOT / 'scripts' / 'build-windows.py').read_text(encoding='utf-8'))
        self.assertIn('RPVA', guide)
        self.assertIn('MSIX', guide)
        for doc in ('INSTALLATION-MACOS.md', 'INSTALLATION-WINDOWS.md'):
            self.assertIn('docs/SIGNATURE-EDITEURS.md', (ROOT / 'docs' / doc).read_text(encoding='utf-8'))
        self.assertFalse(re.search(r'[\w.+-]+@[\w-]+\.[a-z]{2,}', guide))         # aucune adresse


if __name__ == '__main__':
    unittest.main()

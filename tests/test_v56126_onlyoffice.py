"""5.6.126 (lot OO) : panneau AxiorHub pour ONLYOFFICE et Euro-Office — paquet publié (identique d'un appel à l'autre, GUID, marque
d'adresse), adresse écrite à l'installation, installation d'un clic dans un dossier sdkjs-plugins FICTIF (dossier nommé d'après le GUID),
retrait limité au dossier posé par AxiorHub, droits, page avec les procédures Euro-Office et serveur. Aucun réseau (paquet fourni).
"""
import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from agent import onlyoffice56126 as OO
from agent.common import Stop


class Desk(SimpleNamespace):
    def settings(self, k, d=None):
        return self.s.get(k, d)

    def setting(self, k, v):
        self.s[k] = v

    def audit(self, *a, **k):
        pass


class Panneau(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.desk = Desk(s={}, c={'state_dir': self.tmp.name})

    def test_paquet(self):
        a, b = OO.construire_paquet('5.6.126'), OO.construire_paquet('5.6.126')
        self.assertEqual(hashlib.sha256(a).hexdigest(), hashlib.sha256(b).hexdigest())
        z = zipfile.ZipFile(io.BytesIO(a))
        self.assertEqual(sorted(z.namelist()), ['LISEZMOI.txt', 'code.js', 'config.json', 'icon.png', 'index.html'])
        cfg = json.loads(z.read('config.json'))
        self.assertEqual(cfg['guid'], OO.GUID)
        self.assertTrue(cfg['variations'][0]['isVisual'])
        self.assertIn(OO.MARQUE, z.read('index.html').decode())
        self.assertIn('PasteText', z.read('code.js').decode())

    def test_adresse(self):
        f = OO.remplir(OO.lire_paquet(OO.construire_paquet('5.6.126')), 'http://127.0.0.1:8770/')
        self.assertIn(b'src="http://127.0.0.1:8770/mobile"', f['index.html'])
        with self.assertRaises(Stop):
            OO.remplir(f, 'javascript:alert(1)')
        with self.assertRaises(Stop):
            OO.lire_paquet(b'pas un zip')

    def test_installation_et_retrait(self):
        paquet = OO.construire_paquet('5.6.126')
        cible = Path(self.tmp.name) / 'sdkjs-plugins'
        with patch('agent.maj5661.installed_version', return_value='5.6.126'), patch('agent.office5636.base_office', return_value='http://127.0.0.1:8770'), \
                patch('agent.complement_word56126.telecharger_paquet', return_value=paquet) as tel:
            with self.assertRaises(Stop):
                OO.installer(self.desk, 'a1', 'assistant', {}, '', cible=cible)
            out = OO.installer(self.desk, 'a1', 'avocat', {}, '', cible=cible)
        self.assertEqual(tel.call_args.kwargs['nom'], 'axiorhub-plugin-onlyoffice-5.6.126.plugin')
        dossier = cible / OO.DOSSIER_GUID
        self.assertTrue((dossier / 'config.json').exists())
        self.assertIn('8770/mobile', (dossier / 'index.html').read_text(encoding='utf-8'))
        self.assertTrue(out['ok'])
        autre = cible / 'autre-plugin'
        autre.mkdir()
        OO.retirer(self.desk, 'a1', 'avocat')
        self.assertFalse(dossier.exists())
        self.assertTrue(autre.exists())                       # seul le dossier posé par AxiorHub est retiré

    def test_dossiers_utilisateur(self):
        self.assertEqual(OO.dossier_utilisateur('win32', {'LOCALAPPDATA': r'C:\Users\x\AppData\Local'}),
                         Path(r'C:\Users\x\AppData\Local') / 'ONLYOFFICE' / 'DesktopEditors' / 'data' / 'sdkjs-plugins')
        self.assertIn('asc.onlyoffice.ONLYOFFICE', str(OO.dossier_utilisateur('darwin', {})))
        self.assertIn('desktopeditors', str(OO.dossier_utilisateur('linux', {})))

    def test_page(self):
        with patch('agent.office5636.base_office', return_value='https://axiorhub.cabinet.test'):
            html = OO.page_html(self.desk, '/p', {}, 'avocat')
        self.assertIn('Euro-Office', html)
        self.assertIn('Program Files', html)
        self.assertIn('installer-dans-onlyoffice', html)
        with patch('agent.office5636.base_office', return_value='https://axiorhub.cabinet.test'):
            self.assertNotIn('installer-dans-onlyoffice', OO.page_html(self.desk, '/p', {}, 'assistant'))


if __name__ == '__main__':
    unittest.main()

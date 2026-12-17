"""5.6.123 : l'installateur Windows n'omet plus le moteur des voix Piper sans le dire (5.6.121 et 5.6.122 construites sans lui)."""
import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def charger():
    s = importlib.util.spec_from_file_location('build_windows_56123', ROOT / 'scripts' / 'build-windows.py')
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    return m


class Piper(unittest.TestCase):
    def test_moteurs_absents_et_construction_refusee(self):
        try:
            b = charger()
        except ImportError as ex:   # PyInstaller absent de cet environnement
            self.skipTest(str(ex))
        vrai = importlib.util.find_spec
        with patch('importlib.util.find_spec', side_effect=lambda n, *a: None if n == 'piper_tts' else (object() if n == 'onnxruntime' else vrai(n, *a))):
            self.assertEqual(b.moteurs_absents(), ['piper_tts'])
            with patch.object(b.sys, 'platform', 'win32'), patch.dict('os.environ', {'AXIORHUB_SANS_PIPER': ''}):
                with self.assertRaisesRegex(SystemExit, 'Moteur des voix absent'):
                    b.main([str(ROOT / 'dist-essai-inexistant')])
        self.assertIn('piper-tts==', (ROOT / 'scripts' / 'windows-requirements.txt').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

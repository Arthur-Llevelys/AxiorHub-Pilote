"""5.6.122 : private_json — écritures simultanées du même fichier sans mélange (essai 3, P108l : « Extra data » dans le registre)."""
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

from agent.common import private_json


class EcrituresSimultanees(unittest.TestCase):
    def test_contenus_de_tailles_differentes_jamais_melanges(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / 'matters.json'
            private_json(cible, [])
            long = [{'id': 'DOS-%03d' % i, 'client_name': 'DURAND'} for i in range(200)]
            court = [{'id': 'DOS-001', 'client_name': 'MARTIN'}]
            erreurs, depart = [], threading.Barrier(8)

            def ecrire(valeur):
                try:
                    depart.wait(5)
                    for _ in range(25):
                        private_json(cible, valeur)
                except BaseException as ex:   # noqa: BLE001
                    erreurs.append(ex)

            def lire():
                try:
                    depart.wait(5)
                    for _ in range(200):
                        try:
                            texte = cible.read_text(encoding='utf-8')
                        except PermissionError:   # Windows : cible remplacée pendant la lecture
                            continue
                        self.assertIn(json.loads(texte), (long, court, []))
                except BaseException as ex:   # noqa: BLE001
                    erreurs.append(ex)
            fils = [threading.Thread(target=ecrire, args=(long if i % 2 else court,)) for i in range(6)] + [threading.Thread(target=lire) for _ in range(2)]
            [f.start() for f in fils]
            [f.join(60) for f in fils]
            self.assertEqual([e for e in erreurs if not isinstance(e, PermissionError)], [])
            self.assertIn(json.loads(cible.read_text(encoding='utf-8')), (long, court))
            self.assertEqual(sorted(p.name for p in Path(tmp).iterdir()), ['matters.json'])   # aucun fichier temporaire laissé

    def test_echec_d_ecriture_ne_laisse_pas_de_temporaire(self):
        with tempfile.TemporaryDirectory() as tmp:
            cible = Path(tmp) / 'config.json'
            with self.assertRaises(TypeError):
                private_json(cible, {'x': object()})
            self.assertEqual(list(Path(tmp).iterdir()), [])
            if os.name != 'nt':
                private_json(cible, {'a': 1})
                self.assertEqual(cible.stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()

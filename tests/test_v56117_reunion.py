"""5.6.117 : raccords faits à la réunion des lots (explorateur ↔ signature)."""
from pathlib import Path
import sys
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from agent import explorateur56117 as X  # noqa: E402
from agent import signature56117 as S  # noqa: E402


class _Source:
    ident = 'local'


class BadgeSignature(unittest.TestCase):
    def _lister(self, etats):
        entrees = [{'chemin': '/DOS-001/Convention DURAND.pdf', 'nom': 'Convention DURAND.pdf', 'dossier': False},
                   {'chemin': '/DOS-001/Notes.docx', 'nom': 'Notes.docx', 'dossier': False},
                   {'chemin': '/DOS-001/Pièces', 'nom': 'Pièces', 'dossier': True}]
        with mock.patch.object(X, '_source', return_value=(_Source(), [])), \
                mock.patch.object(X.F, 'lister', return_value={'source': 'local', 'chemin': '/DOS-001', 'entrees': entrees}), \
                mock.patch.object(X, 'genre', return_value='local'), \
                mock.patch.object(S, 'etats', side_effect=etats) as appel:
            return X.lister(None, None, ('MARTIN', 'avocat'), 'local', '/DOS-001'), appel

    def test_etat_de_signature_pose_sur_les_seuls_pdf(self):
        out, appel = self._lister(lambda desk, source, chemins: {c: {'etat': 'en_cours', 'libelle': 'En cours'} for c in chemins})
        appel.assert_called_once()
        self.assertEqual(appel.call_args.args[1], 'local')
        self.assertEqual(appel.call_args.args[2], ['/DOS-001/Convention DURAND.pdf'])
        par = {x['nom']: x for x in out['entrees']}
        self.assertEqual(par['Convention DURAND.pdf']['signature']['etat'], 'en_cours')
        self.assertNotIn('signature', par['Notes.docx'])
        self.assertNotIn('signature', par['Pièces'])

    def test_suivi_illisible_n_empeche_pas_la_liste(self):
        def panne(*_):
            raise RuntimeError('suivi indisponible')
        out, _ = self._lister(panne)
        self.assertEqual(len(out['entrees']), 3)
        self.assertTrue(all('signature' not in x for x in out['entrees']))


if __name__ == '__main__':
    unittest.main()

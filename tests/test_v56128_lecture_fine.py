"""5.6.128 (P11) : lecture fine des tableaux des PDF reçus par docling (facultatif), repli sur la lecture actuelle.

docling est simulé (module fictif) : aucun téléchargement, aucun modèle. Données fictives (décompte DURAND).
"""
import importlib.machinery
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import documents, lecture_fine56128 as LF
from agent.common import Stop

TABLEAU = '| Poste | Montant |\n|---|---|\n| Honoraires | 1 200,00 € |\n| Débours | 35,00 € |'


def faux_docling(tables=(TABLEAU,), erreur=None):
    class Table:
        def __init__(self, md):
            self.md = md

        def export_to_markdown(self, doc=None):
            return self.md

    class Converter:
        def convert(self, chemin):
            if erreur:
                raise erreur
            return types.SimpleNamespace(document=types.SimpleNamespace(tables=[Table(t) for t in tables]))
    racine = types.ModuleType('docling')
    racine.__spec__ = importlib.machinery.ModuleSpec('docling', None)
    sous = types.ModuleType('docling.document_converter')
    sous.__spec__ = importlib.machinery.ModuleSpec('docling.document_converter', None)
    sous.DocumentConverter = Converter
    return {'docling': racine, 'docling.document_converter': sous}


class LectureFine(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.cfg = {'state_dir': self.td.name}
        p = patch.object(LF, 'poste', lambda: {'ram': 32.0, 'coeurs': 12, 'vram': 0.0})
        p.start()
        self.addCleanup(p.stop)

    def test_P11_tableau_ajoute_quand_active(self):
        with patch.dict(sys.modules, faux_docling()):
            LF.regler(self.cfg, True, 'cabinet')
            texte = LF.completer(b'%PDF-1.4 fictif', 'Décompte DURAND.pdf', 'Texte natif du décompte.', self.cfg)
        self.assertTrue(texte.startswith('Texte natif du décompte.'))                  # la lecture actuelle reste en tête
        self.assertIn('[Tableaux (lecture fine, docling)]', texte)
        self.assertIn('| Honoraires | 1 200,00 € |', texte)

    def test_P11_repli_sans_docling_sans_activation_ou_en_erreur(self):
        self.assertFalse(LF.docling_present())
        self.assertEqual(LF.completer(b'%PDF', 'a.pdf', 'Texte.', self.cfg), 'Texte.')   # poste sans docling : lecture actuelle
        with patch.dict(sys.modules, faux_docling()):
            self.assertEqual(LF.completer(b'%PDF', 'a.pdf', 'Texte.', self.cfg), 'Texte.')   # non activée
            LF.regler(self.cfg, True, 'cabinet')
            self.assertEqual(LF.completer(b'PK', 'a.docx', 'Texte.', self.cfg), 'Texte.')   # seulement les PDF
        with patch.dict(sys.modules, faux_docling(erreur=RuntimeError('modèle absent'))):
            self.assertEqual(LF.completer(b'%PDF', 'a.pdf', 'Texte.', self.cfg), 'Texte.')   # erreur : lecture actuelle, sans échec

    def test_P11_activation_refusee_sans_docling_ou_poste_insuffisant(self):
        with self.assertRaisesRegex(Stop, 'docling_absent'):
            LF.regler(self.cfg, True, 'cabinet')
        with patch.dict(sys.modules, faux_docling()), patch.object(LF, 'poste', lambda: {'ram': 8.0, 'coeurs': 4, 'vram': 0.0}):
            with self.assertRaisesRegex(Stop, 'poste_insuffisant'):
                LF.regler(self.cfg, True, 'cabinet')
        self.assertFalse(LF.active(self.cfg))

    def test_P11_branche_sur_la_lecture_des_pieces(self):
        with patch.dict(sys.modules, faux_docling()), patch.object(documents, '_extraire', lambda raw, name, cfg: 'Texte natif.'):
            LF.regler(self.cfg, True, 'cabinet')
            texte = documents.extract(b'%PDF-1.4', 'Bordereau.pdf', self.cfg)
        self.assertIn('| Débours | 35,00 € |', texte)

    def test_P11_droits_et_ecran(self):
        from agent.standalone_auth import allowed
        self.assertTrue(allowed('administrateur', 'POST', '/api440/' + LF.PREFIXE + 'regler'))
        self.assertFalse(allowed('avocat', 'POST', '/api440/' + LF.PREFIXE + 'regler'))
        desk = types.SimpleNamespace(c=self.cfg)
        html = LF.section_html(desk, '/p', 'administrateur')
        self.assertIn('docling non installé', html)
        self.assertNotIn('Activer la lecture fine', html)                              # rien à activer sans docling
        with patch.dict(sys.modules, faux_docling()):
            self.assertIn('Activer la lecture fine des tableaux', LF.section_html(desk, '/p', 'administrateur'))
            self.assertNotIn('Activer la lecture fine', LF.section_html(desk, '/p', 'avocat'))


if __name__ == '__main__':
    unittest.main()

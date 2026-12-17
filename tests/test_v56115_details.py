"""5.6.115 (E1) : mode simple par défaut, détails techniques sur demande.

- Réglage par personne « Afficher les détails techniques » (Mon compte), désactivé par défaut ; posé en ``<body data-details-techniques>``.
- Contrat commun : sans cet attribut, tout élément ``.ax-technique`` est masqué (``static/v56115-details.css``).
Données fictives uniquement.
"""
from pathlib import Path
import re

from agent import identite56106 as idt
import test_v56106_densite as t106

ROOT = Path(__file__).resolve().parents[1]
CSS = (ROOT / 'agent' / 'static' / 'v56115-details.css').read_text(encoding='utf-8')


class Contrat(t106.unittest.TestCase):
    def test_regle_commune_masque_le_technique_sans_reglage(self):
        self.assertRegex(CSS, r'body:not\(\[data-details-techniques\]\)\s*\.ax-technique\s*\{\s*display:\s*none\s*!important')

    def test_marquage_sans_base_reste_simple(self):
        page = idt.marquer_densite('<html><body class="x"><p>ok</p></body></html>', {'state_dir': ''}, 'avocat-1')
        self.assertRegex(page, r'<body data-densite="compacte" class="x">')
        self.assertNotIn('data-details-techniques', page)
        self.assertEqual(idt.marquer_densite(page, {'state_dir': ''}, 'avocat-1'), page)          # une seule fois
        self.assertEqual(idt.marquer_densite('sans corps', {}, 'x'), 'sans corps')


class Pages(t106.Pages):
    def test_simple_par_defaut_puis_detaille_pour_la_personne_seule(self):
        self.assertRegex(self.body('/aujourdhui'), r'<body[^>]*\sdata-details-techniques')   # 5.6.123 : affichés par défaut
        statut, out = self.poster('details', {'cle': 'cle-details-000a', 'details': False})
        self.assertTrue(statut.startswith('200'), out)
        page = self.body('/aujourdhui')
        self.assertNotRegex(page, r'<body[^>]*\sdata-details-techniques')
        compte = self.body('/mon-compte')
        self.assertIn('id="d115-details"', compte)
        self.assertIn('data-api="m56106/details"', compte)
        self.assertNotRegex(compte, r'name="details" value="1" checked')
        statut, out = self.poster('details', {'cle': 'cle-details-0001', 'details': '1'})
        self.assertTrue(statut.startswith('200'), out)
        self.assertTrue(out['details'])
        for chemin in ('/aujourdhui', '/dossiers', '/mon-compte'):
            page = self.body(chemin)
            self.assertRegex(page, r'<body[^>]*\sdata-details-techniques', chemin)
            self.assertEqual(len(re.findall(r'data-details-techniques', page[:page.index('>', page.index('<body')) + 1])), 1, chemin)
        self.assertRegex(self.body('/mon-compte'), r'name="details" value="1" checked')
        same = self.poster('details', {'cle': 'cle-details-0002', 'details': True})
        self.assertTrue(same[1].get('inchange'))
        statut, out = self.poster('details', {'cle': 'cle-details-0003'})                       # case décochée : champ absent
        self.assertTrue(statut.startswith('200'), out)
        self.assertFalse(out['details'])
        self.assertNotRegex(self.body('/aujourdhui'), r'<body[^>]*\sdata-details-techniques')
        self.assertEqual(len(self.desk.db.execute("SELECT 1 FROM audit WHERE action='details56115_reglage'").fetchall()), 3)   # 5.6.123 : + masquage initial


class Paquet(t106.unittest.TestCase):
    def test_feuille_dans_le_paquet(self):
        from agent.shell501 import BUNDLE
        self.assertIn('v56115-details.css', BUNDLE)
        paquet = (ROOT / 'agent' / 'static' / 'app520.css').read_text(encoding='utf-8')
        self.assertIn('/* ==== v56115-details.css ==== */\n' + CSS.rstrip(), paquet)

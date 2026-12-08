"""5.6.119 (lot V) : rangée d'envoi du volet de l'assistant en icônes, libellés complets dans aria-label et title.

Le comportement (réponse visible, ligne d'actions, « Réessayer », une ligne à 390 px, contrastes du mode sombre) est vérifié dans un vrai
navigateur par le parcours P119w."""
import re
import unittest

from agent import ui_helpers


class RangeeEnvoi(unittest.TestCase):
    def setUp(self):
        self.html = ui_helpers.assistant_dock('/p', 'csrf', [], '/dossiers', True)
        self.rangee = re.search(r'<div class="ws-ai-sendrow[^"]*">(.*?)</div>', self.html, re.S).group(1)

    def test_boutons_icones_avec_libelles_complets(self):
        for ident, libelle in (('ws-ai-file', 'Joindre des documents (20 au plus)'), ('ws-ai-talk', 'Conversation vocale'),
                               ('ws-ai-general', 'Question générale (sans dossier)'), ('ws-ai-send', 'Envoyer l’instruction')):
            balise = re.search(r'<(?:button|input)[^>]*id="%s"[^>]*>' % ident, self.rangee).group(0)
            self.assertIn('aria-label="%s"' % libelle, balise, ident)
        self.assertIn('title="Joindre des documents (20 au plus)"', self.rangee)
        self.assertIn('title="Envoyer l’instruction (Ctrl+Entrée)"', self.rangee)
        self.assertNotIn('Documents (20 max.)', self.html)

    def test_envoyer_fleche_sans_texte_visible(self):
        bouton = re.search(r'<button[^>]*id="ws-ai-send"[^>]*>(.*?)</button>', self.rangee, re.S).group(1)
        self.assertIn('<svg', bouton)
        self.assertEqual(re.sub(r'<[^>]+>', '', bouton).strip(), '')

    def test_icones_en_ligne_sans_dependance(self):
        self.assertNotIn('<img', self.rangee)
        self.assertNotIn('http', self.rangee.replace('http://www.w3.org', ''))
        self.assertGreaterEqual(self.rangee.count('stroke="currentColor"') + self.rangee.count('fill="currentColor"'), 3)
        self.assertLess(self.html.index('id="ws-ai-send"'), self.html.index('Options de la mission'))


if __name__ == '__main__':
    unittest.main()

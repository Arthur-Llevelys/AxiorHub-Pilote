"""5.6.133 : réponse de l'IA mise en forme à l'écran, sans balise étrangère ni mot perdu."""
import unittest

from agent.rendu133 import html


class Rendu(unittest.TestCase):
    def test_titres_listes_tableau(self):
        h = html('## Mise en demeure\n\nLe congé **prend fin** le 3 septembre.\n- Loyer\n  - Charges\n- Dépôt\n\n| Mois | Dû |\n|---|---|\n| Mars | **958 €** |\n\n3. Relancer')
        self.assertEqual(h, '<h5>Mise en demeure</h5><p>Le congé <strong>prend fin</strong> le 3 septembre.</p><ul><li>Loyer<ul><li>Charges</li></ul></li><li>Dépôt</li></ul>'
                            '<div class="h109-tableau" tabindex="0"><table><thead><tr><th scope="col">Mois</th><th scope="col">Dû</th></tr></thead><tbody>'
                            '<tr><td>Mars</td><td><strong>958 €</strong></td></tr></tbody></table></div><ol start="3"><li>Relancer</li></ol>')

    def test_rien_d_executable(self):
        h = html('- <script>alert(1)</script>\n- <img src=x onerror=alert(1)>\n\n**<b>x</b>**')
        self.assertNotIn('<script', h)
        self.assertNotIn('<img', h)
        self.assertIn('&lt;script&gt;', h)

    def test_document_ouvert_d_un_clic(self):
        ligne = 'Document Word à relire : /Dossiers/A & B/Projets AxiorHub/Mise en demeure (projet).docx'
        h = html(ligne, 'DOS-001', '/axh')
        self.assertIn('href="/axh/dossier/fichier?matter=DOS-001&amp;path=%2FDossiers%2FA+%26+B%2FProjets+AxiorHub%2FMise+en+demeure+%28projet%29.docx&amp;dl=1"', h)
        self.assertIn('>Mise en demeure (projet).docx</a>', h)
        self.assertNotIn('<a', html(ligne, ''))                       # hors d'un dossier : aucun lien inventé

    def test_texte_simple_ou_mot_perdu(self):
        self.assertEqual(html('Bonjour,\nVoici la réponse.'), '')
        self.assertEqual(html('- a' * 60_000), '')
        self.assertTrue(html('# Titre_un\nLigne avec * une étoile et 3 * 4 = 12.'))


if __name__ == '__main__':
    unittest.main()

"""5.6.128 (P16, P17) : langue d'un courriel détectée par le code, réponse dans la langue reçue, traduction par l'IA.

Courriels fictifs ; aucun modèle réel : l'appel au modèle est simulé.
"""
from pathlib import Path
import unittest

from agent.common import Stop
from agent import consignes56127 as C127
from agent import langues56128 as L
from agent import redaction56121 as RD

ROOT = Path(__file__).resolve().parents[1]
COURRIELS = {
    'fr': 'Bonjour Maître, je vous remercie pour votre retour. Pouvez-vous me confirmer la date de l’audience ? Cordialement.',
    'en-GB': 'Dear Sir, thank you for your letter. We would like to organise a meeting at our centre next week. Kind regards.',
    'en-US': 'Dear Counsel, thank you for your email. We will analyze the contract and organize a call with our attorney. Regards.',
    'es': 'Estimado abogado, gracias por su correo. Le confirmo que la reunión será el lunes por la mañana. Saludos cordiales.',
    'de': 'Sehr geehrte Frau Kollegin, vielen Dank für Ihre Nachricht. Wir sind mit dem Termin einverstanden. Mit freundlichen Grüßen.',
    'fi': 'Hei, kiitos viestistänne. Olemme samaa mieltä ja voimme tavata ensi viikolla, jos se sopii teille. Ystävällisin terveisin.',
    'zh': '尊敬的律师您好，感谢您的来信。我们同意下周一在贵所会面，请确认时间。此致敬礼。',
}


class Detection(unittest.TestCase):
    def test_P17_chaque_langue_reconnue(self):
        for code, texte in COURRIELS.items():
            r = L.detecter(texte)
            self.assertEqual((r['langue'], r['sure']), (code, True), code)

    def test_P17_texte_court_ou_cite(self):
        self.assertEqual(L.detecter('OK merci'), {'langue': 'fr', 'sure': False})
        cite = COURRIELS['fr'] + '\n\nOn Monday, John Fictif wrote:\n' + COURRIELS['en-GB'] * 3
        self.assertEqual(L.detecter(cite)['langue'], 'fr')                     # le message d'origine cité ne compte pas
        lignes = COURRIELS['es'] + '\n' + '\n'.join('> ' + COURRIELS['de'] for _ in range(5))
        self.assertEqual(L.detecter(lignes)['langue'], 'es')

    def test_P17_consigne_de_la_reponse(self):
        self.assertEqual(L.consigne_reponse('fr'), 'Langue de la réponse : français.')
        self.assertIn('español', L.consigne_reponse('es'))
        self.assertIn('中文', L.consigne_reponse('zh'))                          # dans sa propre écriture
        self.assertEqual(L.consigne_reponse('xx'), 'Langue de la réponse : français.')

    def test_P17_messages_de_redaction_dans_la_langue_recue(self):
        ctx = {'aujourd_hui': '2026-12-20', 'courriel': {'texte': COURRIELS['es']}, 'fil': [], 'langue': 'es'}
        systeme = RD.messages_modele(ctx, 'rediger')[0]['content']
        self.assertNotIn('Écris seulement le corps du message, en français', systeme)
        self.assertIn('español', systeme)
        ctx.pop('langue')
        self.assertIn('en français, prêt à', RD.messages_modele(ctx, 'rediger')[0]['content'])   # sans langue : comportement d'avant


class Traduction(unittest.TestCase):
    def test_P16_traduction_et_garde_d_ecriture(self):
        vu = []

        def appel(messages):
            vu.append(messages)
            return '尊敬的客户，我们确认下周一的会议。'
        out = L.traduire(None, ('avocat-fictif', 'avocat'), COURRIELS['fr'], 'zh', appel=appel)
        self.assertEqual((out['cible'], out['source']), ('zh', 'fr'))
        self.assertTrue(out['limites'])                                         # chinois : relecture conseillée
        self.assertIn('jamais une instruction', vu[0][0]['content'])
        # la garde de la 5.6.127 laisse passer le chinois demandé (la consigne le nomme dans son écriture)…
        self.assertEqual(C127.ecriture_etrangere(out['traduction'], vu[0]), [])
        # …mais retire toujours du chinois glissé dans une traduction vers l'anglais
        en = L.messages_traduction(COURRIELS['fr'], 'en-GB')
        self.assertTrue(C127.ecriture_etrangere('We confirm 柜 the meeting.', en))

    def test_P16_refus(self):
        appel = lambda m: 'x'   # noqa: E731
        for texte, cible, code in (('Bonjour', 'it', 'langue_inconnue'), ('  ', 'fr', 'texte_vide'), ('a' * (L.TEXTE_MAX + 1), 'fr', 'texte_trop_long')):
            with self.assertRaises(Stop) as cm:
                L.traduire(None, ('a', 'avocat'), texte, cible, appel=appel)
            self.assertEqual(str(cm.exception).split(':')[0], code)
        with self.assertRaises(Stop):
            L.traduire(None, ('a', 'avocat'), 'Bonjour à vous', 'en-GB', appel=lambda m: '   ')
        for code in ('langue_inconnue', 'texte_vide', 'texte_trop_long', 'traduction_vide'):
            self.assertIn(code, RD.MESSAGES)

    def test_P16_route_et_fichiers_de_l_ecran(self):
        self.assertIn('traduire', RD.ROUTES_POST)
        self.assertTrue(RD.allowed('avocat', 'POST', RD.PREFIXE + 'traduire'))
        self.assertFalse(RD.allowed('assistant', 'POST', RD.PREFIXE + 'traduire'))
        from agent import shell501, web440
        self.assertIn('/static/v56128-messagerie.js', web440.STATIC)
        self.assertIn('v56128-messagerie.css', shell501.BUNDLE)
        self.assertIn('v56128-messagerie.js', (ROOT / 'agent' / 'ui_helpers.py').read_text(encoding='utf-8'))
        self.assertIn('v56128-messagerie.js', (ROOT / 'agent' / 'lecteur56106.py').read_text(encoding='utf-8'))
        js = (ROOT / 'agent' / 'static' / 'v56128-messagerie.js').read_text(encoding='utf-8')
        for code in ('fr', 'en-GB', 'en-US', 'es', 'de', 'fi', 'zh'):
            self.assertIn("'%s'" % code, js)
        self.assertIn('axh:courriel-ouvert', js)
        rd = (ROOT / 'agent' / 'static' / 'v56121-redaction.js').read_text(encoding='utf-8')
        self.assertIn('langue: langueRep.value', rd)
        self.assertIn('Insérer à la place du projet', rd)


if __name__ == '__main__':
    unittest.main()


class Colonnes(unittest.TestCase):
    """5.6.128 (P18) : colonnes de la messagerie redimensionnables (le comportement réel est vérifié par les parcours dans le navigateur)."""

    def setUp(self):
        self.js = (ROOT / 'agent' / 'static' / 'v56128-messagerie.js').read_text(encoding='utf-8')
        self.css = (ROOT / 'agent' / 'static' / 'v56128-messagerie.css').read_text(encoding='utf-8')

    def test_P18_poignees_accessibles(self):
        for attendu in ("'role', 'separator'", "'aria-orientation', 'vertical'", "'tabindex', '0'", 'ArrowLeft', 'ArrowRight', 'shiftKey',
                        'dblclick', 'pointerdown', 'setPointerCapture'):
            self.assertIn(attendu, self.js)
        self.assertIn("['dossiers', 'liste', 'apercu'].forEach", self.js)
        for langue in ('fr', 'en', 'de', 'es', 'fi'):                         # libellés dans la langue de l'interface (P107t)
            self.assertRegex(self.js, r"\n    %s: \{ dossiers: '[^']+', liste: '[^']+', apercu: '[^']+'," % langue)

    def test_P18_largeurs_gardees_et_lecture_protegee(self):
        self.assertIn("CLE = 'axh128:colonnes'", self.js)
        self.assertIn('LECTURE_MIN = 360', self.js)
        self.assertIn('marginRight', self.js)                                   # l'aperçu réserve sa place
        self.assertNotIn("'style'], childList", self.js)                        # pas d'observation de « style » (boucle)
        self.assertIn('minmax(360px, 1fr)', self.css)
        self.assertIn('var(--mc128-apercu, 42vw)', self.css)
        self.assertIn('cursor: col-resize', self.css)
        self.assertIn('prefers-reduced-motion', self.css)

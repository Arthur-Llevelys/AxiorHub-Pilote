"""5.6.123 : demandes d'interface de l'avocat (16-17 décembre 2026).

- « Discussions IA » épinglée par défaut, juste sous « Messagerie instantanée », icône monochrome de la même famille que les autres ;
  une préférence enregistrée avant la 5.6.123 (schéma 2, case jamais cochée) est lue épinglée ; un retrait exprès depuis est respecté.
- « Conversations IA » renommée « Open WebUI » dans le menu (cinq langues).
- « Enregistrement… » posé sur le bouton d'envoi seulement (il recouvrait le bouton du micro).
- Discussions IA : la réponse s'affiche d'elle-même (plus de « Voir le résultat » à cliquer).
- Agenda : glisser-déplacer un événement (suivi 1:1, seuil, Échap, version relue, « moins d'animations »).
Comptes fictifs (DURAND, MARTIN).
"""
import json
from pathlib import Path
import re
import unittest

from agent import apparence56109 as A, shell501
from test_v56109_historique import Base, DURAND, MARTIN, PREFIX

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / 'agent' / 'static'


class Menu(Base):
    def setUp(self):
        super().setUp()
        from agent import i18n5631
        shell501.set_context(self.d.c, {}, '/aujourdhui')
        self.addCleanup(setattr, i18n5631._ctx, 'owner', '')
        self.i18n = i18n5631

    def menu(self, compte):
        self.i18n._ctx.owner = compte
        return shell501.sidebar_html(PREFIX, '/aujourdhui')

    def test_discussions_ia_sous_la_messagerie_icone_monochrome(self):
        html = self.menu(MARTIN[0])
        liens = re.findall(r'<a href="%s([^"]+)"' % re.escape(PREFIX), html)
        i = liens.index('/messagerie')
        self.assertEqual(liens[i + 1], '/assistant?vue=historique')
        bloc = html[html.index('/assistant?vue=historique'):]
        bloc = bloc[:bloc.index('</a>')]
        self.assertNotIn('🕘', bloc)
        if '<svg' in html:                                                    # thème Carbon : icône SVG monochrome
            self.assertIn('<svg class="ui89-icone"', bloc)
            self.assertIn('fill="currentColor"', bloc)

    def test_epingle_par_defaut_et_retrait_respecte(self):
        self.assertTrue(A.DEFAUT['pin_ai_history'])
        self.d.setting(A._cle(DURAND[0]), {'schema': 2, 'mode': 'system', 'pin_ai_history': False, 'revision': 3})   # avant la 5.6.123
        self.assertTrue(A.lire(self.d, DURAND[0])['pin_ai_history'])
        self.d.setting(A._cle(DURAND[0]), {'schema': 3, 'mode': 'system', 'pin_ai_history': False, 'revision': 4})   # retrait exprès
        self.assertFalse(A.lire(self.d, DURAND[0])['pin_ai_history'])
        self.assertNotIn('/assistant?vue=historique', self.menu(DURAND[0]))

    def test_open_webui_dans_le_menu(self):
        for langue in ('fr', 'en', 'de', 'es', 'fi'):
            libelles = json.loads((ROOT / 'agent' / 'locales' / (langue + '.json')).read_text(encoding='utf-8'))
            self.assertEqual(libelles['fn.conversations_ia.label'], 'Open WebUI', langue)
        self.assertIn('>Open WebUI</span>', self.menu(MARTIN[0]))


class Scripts(unittest.TestCase):
    def test_enregistrement_sur_le_bouton_d_envoi_seulement(self):
        js = (STATIC / 'v430.js').read_text(encoding='utf-8')
        debut = js.index("addEventListener('htmx:beforeRequest'")
        self.assertIn("form.querySelector('button[type=\"submit\"],button:not([type])')", js[debut:debut + 400])
        self.assertNotIn("const button=form.querySelector('button');", js)

    def test_reponse_affichee_d_elle_meme(self):
        js = (STATIC / 'v56109-discussions.js').read_text(encoding='utf-8')
        for present in ("addEventListener('live-action'", "'/live/snapshot?after=0'", 'L’assistant rédige sa réponse…', "j.status === 'done'",
                        'suivre(travailDe(location.href))', "location.replace(sansTravail(location.href))"):
            self.assertIn(present, js)
        self.assertNotIn('innerHTML', js)

    def test_glisser_deplacer_agenda(self):
        js = (STATIC / 'v56123-agenda-glisser.js').read_text(encoding='utf-8')
        for present in ('setPointerCapture', "'/evenements/modifier'", 'version: d.version', "ev.key === 'Escape'", 'prefers-reduced-motion',
                        "getAttribute('data-modifiable') === 'oui'", 'SEUIL = 6', "addEventListener('click', function (ev) { if (justeGlisse)"):
            self.assertIn(present, js)
        self.assertNotIn('innerHTML', js)
        css = (STATIC / 'v56123-agenda.css').read_text(encoding='utf-8')
        self.assertIn('@media (prefers-reduced-motion: reduce)', css)
        self.assertIn('v56123-agenda.css', shell501.BUNDLE)
        self.assertIn('v56123-agenda-glisser.js', (ROOT / 'agent' / 'grille5697.py').read_text(encoding='utf-8'))
        from agent import web440
        self.assertIn('/static/v56123-agenda-glisser.js', web440.STATIC)


if __name__ == '__main__':
    unittest.main()

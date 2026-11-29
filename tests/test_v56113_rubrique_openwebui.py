"""5.6.113 : rubrique « Paramètres › Open WebUI » (défaut de la 5.6.112 : la carte « Open WebUI du cabinet » n'était branchée que dans
l'ancienne page Paramètres du poste, introuvable sur un serveur) ; quatre sections de Paramètres › Connexions repliées par défaut.

Services réels : routage ``web440.route`` (comme le serveur et le poste rendent ``/parametres``), ``parametres5621`` (qui assemble
``web567.connections_page``), ``standalone_auth.allowed``, ``workstation32_ui.settings_page`` (ancienne page du poste), traduction des écrans
``ecrans5632``. Aucun réseau. Données fictives (DURAND, BERNARD, DOS-001, example.test).
"""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from agent import conversations56112 as CV, ecrans5632, parametres5621 as P, standalone_auth, web440
from agent.common import private_json
import test_v56112_conversations as T
from test_v56112_conversations import ADMIN, BERNARD, DURAND, JETON, ORIGINE, OWUI, PREFIX, setUpModule, tearDownModule   # noqa: F401 — aucun réseau

ROOT = Path(__file__).resolve().parent.parent
REPLIEES = ('Compte Microsoft (Outlook, agenda, OneDrive)', 'Météo d’Aujourd’hui (OpenWeather)', 'Nextcloud Talk', 'Agenda Microsoft 365 (Outlook)')


class Base(T.Base):
    def setUp(self):
        super().setUp()
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        p = patch('agent.common.HTTP.request', side_effect=AssertionError('réseau'))
        p.start()
        self.addCleanup(p.stop)

    def parametres(self, rubrique, qui=ADMIN, entetes=True):
        """``/parametres?rubrique=…`` tel que le serveur le rend (``web440.route``) ; sans en-têtes d'identité : le poste (administrateur)."""
        env = {'axiorhub.config_path': str(self.config), 'QUERY_STRING': 'rubrique=' + rubrique, 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'cabinet.example.test'}
        if entetes:
            env.update(HTTP_X_AXIORHUB_USER=qui[0], HTTP_X_AXIORHUB_ROLE=qui[1])
        out = web440.route(env, self.f.c, {'origin': ORIGINE, 'csrf': JETON}, PREFIX, '/parametres', {'rubrique': rubrique}, 'GET')
        return out['status'][:3], out['body']


class Rubrique(Base):
    def test_rubrique_dans_le_menu_et_carte_complete_sur_le_serveur(self):
        self.regler()
        code, html = self.parametres('openwebui')
        self.assertEqual(code, '200')
        menu = html.split('data-p5660-nav')[1].split('</nav>')[0]
        self.assertIn('href="/agent-courriel/parametres?rubrique=openwebui" aria-current="page"', menu)   # dans la liste des rubriques
        famille = next(f for f, cles in P.FAMILIES if 'openwebui' in cles)
        self.assertEqual(famille, 'IA et automatisations')
        for attendu in ('id="cv112-openwebui"', 'Open WebUI du cabinet', 'href="%s/"' % OWUI,                       # état et liaison
                        'data-api="m56112/conversations/tester"',                                                       # tester l'affichage
                        'id="cv113-adresse"', 'name="action" value="save_external_url"', 'name="back" value="openwebui"'):   # adresse
            self.assertIn(attendu, html, attendu)
        self.assertIn(CV.carte_admin_html(self.d, PREFIX).split('<p>')[0], html)   # la carte même, entière (synchronisation, comptes,
        self.assertNotIn('Rubrique réservée', html)                                # copie des instructions, mise à jour, mot de passe…)

    def test_carte_complete_avec_toutes_ses_parties(self):
        self.regler()
        from agent.vault567 import write
        write(CV._chemin_cle_admin(self.d), 'cle-fictive-administrateur-0123', limit=512)
        carte = CV.carte_admin_html(self.d, PREFIX)
        _code, html = self.parametres('openwebui')
        for partie in ('cv112-openwebui', 'Synchroniser', 'Comptes Open WebUI', 'data-cv113-parametres', 'install-openwebui.py'):
            self.assertEqual(partie in carte, partie in html, partie)
        self.assertIn('Synchroniser', html)

    def test_poste_meme_rubrique(self):
        self.regler()
        code, html = self.parametres('openwebui', entetes=False)                   # poste : administrateur par défaut
        self.assertEqual(code, '200')
        self.assertIn('id="cv112-openwebui"', html)
        self.assertIn('rubrique=openwebui', html.split('data-p5660-nav')[1].split('</nav>')[0])

    def test_ancienne_page_du_poste_onglet_open_webui(self):
        from agent import workstation32_ui
        self.regler()

        def form(action, label, fields=None, extra=''):
            return '<form data-action="%s">%s%s<button>%s</button></form>' % (action, ''.join('<input name="%s" value="%s">' % kv for kv in (fields or {}).items()), extra, label)

        def link(p, label, **kw):
            return '<a href="%s%s%s">%s</a>' % (PREFIX, p, ('?' + '&'.join('%s=%s' % kv for kv in kw.items())) if kw else '', label)
        onglet = workstation32_ui.settings_page(self.d, {'tab': 'openwebui'}, form, link)
        self.assertIn('id="cv112-openwebui"', onglet)
        self.assertIn('data-action="save_external_url"', onglet)
        self.assertIn('>Open WebUI</a>', onglet.split('ws-tabs')[1].split('</nav>')[0])
        connexions = workstation32_ui.settings_page(self.d, {'tab': 'connexions'}, form, link)
        self.assertNotIn('id="cv112-openwebui"', connexions)                       # renvoi court seulement
        self.assertIn('id="renvoi-openwebui"', connexions)

    def test_renvoi_court_depuis_connexions(self):
        _code, html = self.parametres('connexions')
        self.assertIn('id="renvoi-openwebui"', html)
        self.assertIn('href="/agent-courriel/parametres?rubrique=openwebui">Paramètres › Open WebUI</a>', html)
        self.assertNotIn('id="cv112-openwebui"', html)

    def test_non_administrateur_ni_rubrique_ni_acces(self):
        self.regler()
        for qui in (DURAND, BERNARD):
            code, html = self.parametres('openwebui', qui)
            self.assertEqual(code, '403', qui)
            self.assertNotIn('cv112-openwebui', html)
            self.assertIn('réservée à l’administrateur', html)
            self.assertFalse(standalone_auth.allowed(qui[1], 'GET', '/parametres?rubrique=openwebui'))
            code, html = self.parametres('apparence', qui)                         # rubrique personnelle : menu sans Open WebUI
            self.assertEqual(code, '200')
            self.assertNotIn('rubrique=openwebui', html)
        self.assertTrue(standalone_auth.allowed('administrateur', 'GET', '/parametres?rubrique=openwebui'))

    def test_lien_reglages_de_conversations_ia_mene_a_la_carte(self):
        self.regler()
        page = self.page(ADMIN)
        lien = re.search(r'<a class="ax-btn ghost" href="([^"]+)">Réglages</a>', page).group(1)
        self.assertEqual(lien, PREFIX + '/parametres?rubrique=openwebui')
        rubrique = lien.split('rubrique=')[1]
        code, html = self.parametres(rubrique)
        self.assertEqual(code, '200')
        self.assertIn('id="cv112-openwebui"', html)
        self.assertEqual(CV.REGLAGE, '/parametres?rubrique=openwebui')
        self.d.setting('workstation:url:openwebui', '')
        self.assertIn('href="/agent-courriel/parametres?rubrique=openwebui">Paramètres › Open WebUI</a>', self.page(ADMIN))   # adresse à régler

    def test_adresse_enregistree_revient_a_la_rubrique(self):
        source = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        self.assertIn("'/parametres?rubrique=openwebui' if form.get('back')=='openwebui'", source)
        self.f.c['interfaces'] = {'openwebui': OWUI + '/'}                       # adresse posée par la configuration du serveur
        html = CV.adresse_html(self.d, PREFIX, lambda *a, **k: '<form>', 'openwebui')
        self.assertIn('Réglée par la configuration du serveur', html)
        self.assertNotIn('<form>', html)

    def test_libelles_traduits(self):
        self.regler()
        _code, html = self.parametres('openwebui')
        _code, cx = self.parametres('connexions')
        phrases = ['Paramètres › Open WebUI', 'Adresse d’Open WebUI', 'Enregistrer l’adresse', 'Adresse d’Open WebUI — URL HTTPS',
                   'Open WebUI du cabinet (adresse et liaison, comptes, réglages, copie des instructions, mise à jour) :',
                   dict((k, d) for k, _l, d in P.RUBRIQUES)['openwebui'], 'Cette rubrique est réservée à l’administrateur du cabinet.',
                   'L’adresse d’Open WebUI n’est pas réglée (Paramètres › Open WebUI).']
        for langue in ('en', 'de', 'es'):
            table = json.loads((ROOT / 'agent' / 'locales' / ('ecrans_%s.json' % langue)).read_text(encoding='utf-8'))
            for phrase in phrases:
                self.assertTrue(table.get(phrase), (langue, phrase))
            traduit = ecrans5632.translate_html(cx, langue)
            self.assertNotIn('>Paramètres › Open WebUI<', traduit, langue)
            self.assertIn('Open WebUI</a>', traduit)


class Repliees(Base):
    def test_quatre_sections_repliees_par_defaut(self):
        _code, html = self.parametres('connexions')
        for titre in REPLIEES:
            m = re.search(r'<details([^>]*)><summary>' + re.escape(titre) + '</summary>', html)
            self.assertTrue(m, titre)
            self.assertNotRegex(m.group(1), r'(^|\s)open(\s|=|$)', titre)          # fermée ; ouverte seulement si on la déplie
            self.assertIn('p5660-sec', m.group(1), titre)
        self.assertEqual(len(re.findall(r'<details open class="p5621-section', html)), 1)   # seule la première section, comme avant
        for ancre in ('id="microsoft56103"', 'id="f96-reglage"', 'id="talk5643"', 'id="microsoft5636"'):   # contenu et ancres intacts
            self.assertIn(ancre, html)
        self.assertNotIn(' style="', re.sub(r'<script.*?</script>', '', html, flags=re.S).split('id="microsoft56103"')[1].split('</details>')[0])

    def test_lien_vers_une_section_l_ouvre(self):
        script = (ROOT / 'agent' / 'static' / 'v5660.js').read_text(encoding='utf-8')
        self.assertIn("if (node.tagName === 'DETAILS') { node.open = true; }", script)   # ancre visée : ses <details> ouverts
        self.assertIn("window.addEventListener('hashchange', openTarget)", script)
        source = (ROOT / 'agent' / 'microsoft5636.py').read_text(encoding='utf-8')
        self.assertIn('<a href="#microsoft56103">section « Compte Microsoft » ci-dessus</a>', source)
        for css in ('app520.css', 'v5651.css'):                                   # titre d'origine masqué sous l'intitulé (h2 comme h3)
            self.assertIn('.p5660-body .p5660-h+h3', (ROOT / 'agent' / 'static' / css).read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

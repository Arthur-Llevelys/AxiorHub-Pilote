"""5.6.115 (lot L3) : Aujourd'hui ne bouge pas seule et tient dans un écran ; Conversations IA contrôle l'affichage à l'ouverture.

- C3 : outil commun ``static/v56115-stable.js`` (remplacement seulement si le contenu change, jamais pendant une saisie, volets et position
  conservés, rechargement avec position rétablie) employé par les scripts d'Aujourd'hui ; ``preventScroll`` sur les mises au point.
- E3 : grille à hauteur de fenêtre (``static/v56115-aujourdhui.css``), veille et « Reprendre » dans la colonne de droite, pied replié.
- E1 : compteurs techniques de l'en-tête et du bloc « Ce que fait l'agent », mode de calcul d'« Actuellement » en ``ax-technique``.
- C5 : contrôle de l'affichage d'Open WebUI fait par le serveur à l'ouverture de « Conversations IA », gardé quelques minutes ; refus
  certain : explication et « Ouvrir dans un nouvel onglet » à la place du cadre ; doute : cadre gardé. Open WebUI est un faux
  (``http.client.HTTPSConnection`` remplacé), aucun réseau. Données fictives (DURAND, BERNARD, example.test).
Le comportement dans un vrai navigateur est vérifié par les parcours P115q à P115u (``scripts/parcours_p115l3.py``).
"""
import json
from pathlib import Path
import re
import unittest
from unittest.mock import patch

from agent import cockpit530, conversations56112 as CV
import test_v56106_densite as t106
from test_v56112_conversations import ADMIN, BERNARD, Base as BaseCV, FauxOpenWebUI, OWUI, PREFIX, setUpModule, tearDownModule   # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'


def lire(nom):
    return (STATIC / nom).read_text(encoding='utf-8')


# ================================================================================================ C3 : la page ne bouge pas seule
class Stable(unittest.TestCase):
    def test_outil_commun(self):
        js = lire('v56115-stable.js')
        for fonction in ('remplacer: remplacer', 'sansBouger: sansBouger', 'saisieEnCours: saisieEnCours', 'recharger: recharger'):
            self.assertIn(fonction, js)
        self.assertIn("zone.__ax115 === texte || zone.innerHTML === texte", js)       # rien si le contenu est identique
        self.assertIn('rendreDetails(zone, avant.details)', js)                         # volets ouverts ou fermés gardés
        self.assertIn('racine.scrollTo(avant.x, Math.max(0, y))', js)                   # position de la fenêtre rétablie
        self.assertIn("sessionStorage.setItem(CLE", js)                                 # rechargement : position rétablie ensuite
        self.assertNotRegex(js, r'\.style\.\w+\s*=|setAttribute\(\s*[\'"]style')        # CSP : CSSOM seulement (setProperty)

    def test_scripts_d_aujourdhui_passent_par_l_outil(self):
        v530 = lire('v530.js')
        self.assertIn('window.AX115stable.remplacer(el, d.html, { auto: !!auto })', v530)
        self.assertIn("part('header', '#c530-header', true)", v530)                    # relecture périodique : attend la fin d'une saisie
        self.assertIn('window.AX115stable.recharger(600)', v530)
        self.assertEqual(re.findall(r'\.focus\(\)', v530), [], 'focus() sans preventScroll')      # 5.6.115 : preventScroll partout
        nav = lire('v5689-navigation.js')
        self.assertIn('root.AX115stable.saisieEnCours(zone)', nav)
        self.assertIn("root.AX115stable.remplacer(zone, p.html, { auto: true })", nav)
        auj = lire('v5695-aujourdhui.js')
        self.assertIn('window.AX115stable.sansBouger(zone, remplacer)', auj)
        self.assertIn('window.AX115stable?.saisieEnCours(zone)', auj)
        acc = lire('v5696-accueil.js')
        self.assertIn("fenetre.querySelector('.f96-fenetre-fermer').focus({ preventScroll: true })", acc)
        self.assertEqual(len(re.findall(r'racine\.location\.reload\(\)', acc)), len(re.findall(r'AX115stable\.recharger', acc)))   # repli seulement

    def test_v56108_accueil_inchange(self):
        """Fichier du lot L1 : l'encadré « Actuellement » est protégé autour de l'appel (v5695-aujourdhui.js), pas dans ce fichier.
        (Le lot L1 y lit l'ancre de Missions par AX115missions ; aucun appel à AX115stable ici.)"""
        self.assertNotIn('AX115stable', lire('v56108-accueil.js'))


# ================================================================================================ E3 / E1 : Aujourd'hui
class Feuille(unittest.TestCase):
    def test_grille_a_hauteur_de_fenetre(self):
        css = lire('v56115-aujourdhui.css')
        self.assertIn('@media screen and (min-width: 75rem) and (min-height: 40rem)', css)
        self.assertIn('height: calc(100dvh - var(--a115-dessus, 4.5rem))', css)
        self.assertNotIn('display: contents', css)                                        # les rangées gardent leur boîte (ordre mesurable)
        self.assertIn('grid-template-rows: minmax(0, 1fr)', css)
        self.assertIn('overflow-y: auto; overscroll-behavior: contain; position: relative', css)
        self.assertIn('details.f5631-all:not([open]) > .f5631-panel { display: none; }', css)
        self.assertNotRegex(re.sub(r'/\*.*?\*/', '', css, flags=re.S), r'#[0-9a-fA-F]{3,6}\b(?![-\w])(?=[^{]*;)')   # aucune couleur en dur

    def test_feuilles_dans_le_paquet(self):
        from agent.shell501 import BUNDLE
        paquet = lire('app520.css')
        for nom in ('v56115-aujourdhui.css', 'v56115-conversations.css'):
            self.assertIn(nom, BUNDLE)
            self.assertIn('/* ==== %s ==== */\n%s' % (nom, lire(nom).rstrip()), paquet)
        self.assertLess(BUNDLE.index('v56115-aujourdhui.css'), BUNDLE.index('v56113-epure.css'))   # l'Épuré reste la dernière feuille

    def test_compteurs_dits_simplement(self):
        f = cockpit530.phrase_compteurs
        self.assertEqual(f({'en_cours': 0, 'attente_calcul': 0, 'suspendu': 0}), 'Aucun travail en cours')
        self.assertEqual(f({'en_cours': 1, 'attente_calcul': 2, 'suspendu': 1}), '1 en cours · 2 en file d’attente · 1 en pause')
        self.assertEqual(f({'en_cours': 0, 'attente_calcul': 3, 'suspendu': 0}), '0 en cours · 3 en file d’attente')


class Page(t106.Pages):
    def test_page_un_ecran_et_details_techniques(self):
        page = self.body('/aujourdhui')
        self.assertIn('/static/v56115-stable.js', page)
        self.assertLess(page.index('/static/v56115-stable.js'), page.index('/static/v530.js'))
        self.assertIn('<div class="a115-pied">', page)
        pied = page.split('<div class="a115-pied">', 1)[1]
        self.assertIn('id="t88-panel"', pied)                                         # Personnaliser cette page, replié en bas
        self.assertIn('class="a89-acces"', pied)
        self.assertNotRegex(pied.split('id="t88-panel"', 1)[0], r'<details[^>]*\sopen')
        cote = page.split('class="a89-cote"', 1)[1].split('<div class="a115-pied">', 1)[0]
        self.assertIn('data-bloc="veille"', cote)                                      # veille dans la colonne de droite
        self.assertIn('<span class="a115-simple">Aucun travail en cours</span><span class="ax-technique" title="0 en cours · 0 en attente de calcul">0 en cours · 0 en attente de calcul', page)   # 5.6.123 : infobulle
        self.assertIn('<p class="ax95-pied ax-technique">', page)
        self.assertIn('class="f96-options"', page)
        self.assertNotRegex(page, r'<details class="f96-options"[^>]*\sopen')           # options d'accueil repliées


# ================================================================================================ C5 : Conversations IA
REFUS = [('X-Frame-Options', 'DENY'), ('Content-Security-Policy', "frame-ancestors 'self' http://127.0.0.1:8769")]
ENV = {'HTTP_HOST': 'cabinet.example.test', 'HTTP_X_FORWARDED_PROTO': 'https', 'wsgi.url_scheme': 'http'}


class Conversations(BaseCV):
    def setUp(self):
        super().setUp()
        CV.oublier_controles()
        self.addCleanup(CV.oublier_controles)
        self.regler()

    def ouvrir_page(self, qui=ADMIN, args=None):
        from agent import i18n5631
        i18n5631.begin({}, self.d.c, qui[0], qui[1])
        env = dict(ENV, HTTP_X_AXIORHUB_USER=qui[0], HTTP_X_AXIORHUB_ROLE=qui[1])
        with self.requete(qui):
            return CV.page_html(self.d, self.auth, PREFIX, env, args or {})

    def lectures(self):
        return [r for r in FauxOpenWebUI.requetes if r[:2] == ('GET', '/')]

    def test_refus_certain_explication_et_onglet_sans_clic(self):
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, REFUS)
        html = self.ouvrir_page()
        self.assertNotIn('<iframe', html)
        self.assertIn('data-cv115-refus', html)
        self.assertIn('Open WebUI refuse de s’afficher dans cette page', html)
        self.assertRegex(html, r'<a class="ax-btn cv115-ouvrir" data-cv112-onglet href="%s/" target="_blank"' % re.escape(OWUI))
        self.assertIn('<code>CONTENT_SECURITY_POLICY=&quot;frame-ancestors &#x27;self&#x27; https://cabinet.example.test', html)   # règle à coller
        self.assertIn('collez la ligne ci-dessous telle quelle', html)
        self.assertIn('class="cv115-detail ax-technique"', html)
        self.assertIn('Tester l’affichage', html)                                       # le test reste disponible
        self.assertIsNone(self.lectures()[-1][2].get('Authorization'))                 # aucun identifiant envoyé
        self.assertIn('l’administrateur du cabinet doit coller', self.ouvrir_page(BERNARD))

    def test_resultat_garde_quelques_minutes_puis_relu(self):
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, REFUS)
        self.ouvrir_page()
        self.ouvrir_page(BERNARD)
        self.ouvrir_page(args={'dossier': 'DOS-001'})
        self.assertEqual(len(self.lectures()), 1)                                         # pas d'appel réseau à chaque affichage
        with patch.object(CV.time, 'monotonic', return_value=CV.time.monotonic() + CV.CONTROLE_S + 1):
            self.ouvrir_page()
        self.assertEqual(len(self.lectures()), 2)

    def test_tester_l_affichage_rafraichit_le_controle(self):
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, REFUS)
        self.assertIn('data-cv115-refus', self.ouvrir_page())
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, [('Content-Security-Policy', "frame-ancestors 'self' https://cabinet.example.test")])
        self.assertFalse(self.api_cv('tester', ADMIN)['json']['bloque'])                 # réglage fait dans Open WebUI, puis testé
        html = self.ouvrir_page()
        self.assertIn('<iframe class="cv112-cadre"', html)
        self.assertNotIn('data-cv115-refus', html)

    def test_doute_cadre_garde(self):
        FauxOpenWebUI.panne = True                                                        # injoignable : on ne sait pas
        html = self.ouvrir_page()
        self.assertIn('<iframe class="cv112-cadre"', html)
        self.assertIn('S’il reste vide, cliquez sur « Tester l’affichage ».', html)
        self.assertNotIn('data-cv115-refus', html)
        self.assertIn('data-cv133-panne', html)                                            # 5.6.133 (ACC-02) : la panne est dite, trois issues
        self.assertIn('Open WebUI ne répond pas à AxiorHub.', html)
        self.assertIn('/assistant?vue=historique', html)
        FauxOpenWebUI.panne = False
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, REFUS)
        self.assertIn('<iframe', self.page(ADMIN))                                         # adresse d'AxiorHub inconnue : doute aussi

    def test_autorise_cadre(self):
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, [('Content-Security-Policy', "frame-ancestors 'self' https://cabinet.example.test")])
        html = self.ouvrir_page()
        self.assertIn('<iframe class="cv112-cadre"', html)
        self.assertNotIn('data-cv133-panne', html)

    def test_page_du_dossier_bouton_mis_a_jour_par_le_script(self):
        FauxOpenWebUI.reponses[('GET', '/')] = (200, None, REFUS)
        html = self.ouvrir_page(args={'dossier': 'DOS-001'})
        self.assertIn('data-cv112-dossier="DOS-001"', html)
        self.assertNotIn('<iframe', html)
        self.assertIn('data-cv115-refus', html)
        js = lire('v56112-conversations.js')
        self.assertIn("zone.querySelectorAll('[data-cv112-onglet]')", js)

    def test_open_webui_du_poste(self):
        resultat = {'statut': 'joignable', 'bloque': True, 'conseil': '', 'poste': True, 'message': 'refus du poste (faux)'}
        with patch.object(CV, '_poste114', side_effect=lambda nom, desk, *a: 'http://127.0.0.1:8770' if nom in ('adresse_locale', 'adresse') else None), \
                patch('agent.openwebui_poste56114.tester', return_value=resultat) as test_poste, \
                patch.object(CV, 'adresse', return_value='http://127.0.0.1:8770/'):
            html = self.ouvrir_page()
            self.ouvrir_page()
        self.assertEqual(test_poste.call_count, 1)                                        # gardé de même
        self.assertNotIn('<iframe', html)
        self.assertIn('Redémarrez AxiorHub sur ce poste', html)
        self.assertNotIn('<code>', html)


class Traductions(unittest.TestCase):
    def test_nouvelles_phrases_traduites(self):
        phrases = ('Aucun travail en cours', '# en file d’attente', '# en pause', 'Open WebUI refuse de s’afficher dans cette page',
                   'Vous pouvez travailler tout de suite dans un nouvel onglet : vos conversations y sont les mêmes.', 'Détail du contrôle',
                   CV.REMPLACE.strip())
        for lang in ('en', 'de', 'es'):
            table = json.loads((ROOT / 'agent' / 'locales' / ('ecrans_%s.json' % lang)).read_text(encoding='utf-8'))
            for p in phrases:
                self.assertIn(p, table, (lang, p))


if __name__ == '__main__':
    unittest.main()

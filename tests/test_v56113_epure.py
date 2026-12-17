"""5.6.113, lot 7 : style « Épuré » (inspiré d'Open WebUI : Inter, gris neutres, boutons noir et blanc), par défaut pour tout le cabinet ;
chacun peut revenir à « Classique » dans ses paramètres personnels (Mon compte, Paramètres › Apparence), le cabinet règle le défaut.

- Jetons épurés (clair et sombre) : texte 4,5:1 au moins, contrôles, bords des champs et focus 3:1 au moins.
- Préférence : Épuré sans réglage ; Classique sans AUCUN attribut (HTML de la 5.6.112) ; choix personnel > cabinet ; révision (409) ;
  clé d'idempotence ; défaut du cabinet réservé à l'administrateur ; le formulaire des couleurs ne touche pas au style.
- Police Inter servie localement, adresse versionnée par le contenu, licence et empreinte déclarées ; aucune police externe.
- Feuille ``v56113-epure.css`` : dernière du paquet, toutes ses règles sous ``:root[data-style=epure]``, aucun style en ligne.
- Couleurs écrites en dur des écrans les plus vus : ``var(--ep-RRGGBB, #RRGGBB)`` ; sans les enveloppes, chaque feuille est identique
  octet pour octet à celle de la 5.6.112 (rendu Classique inchangé) ; en Épuré, gris de même luminance (contraste conservé).
Données fictives (DURAND, MARTIN, example.test) ; aucun réseau.
"""
from hashlib import sha256
import importlib.util
import io
import json
from pathlib import Path
import re
import unittest

from agent import apparence56109 as A, shell501, ui_tokens5689 as T
from agent.common import Stop
from test_v56109_historique import ADMIN, Base, BERNARD, DURAND, MARTIN, PREFIX

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
INTER_SHA256 = '693b77d4f32ee9b8bfc995589b5fad5e99adf2832738661f5402f9978429a8e3'   # Inter 4.1, web/InterVariable.woff2 (rsms/inter)
# Empreintes (24 premiers caractères du sha256) des feuilles de la 5.6.112 : retirer les enveloppes var(--ep-…) doit redonner exactement ces octets.
ORIGINAUX_56112 = {
    'v320.css': '8f4d98a2217a2334b24f0b74',
    'v520.css': 'fbc065aa4248bf98a1224e48',
    'v530.css': 'af893be6a33dc5121565eb77',
    'v5625.css': '2e2b55941d3db5e10f85a96f',
    'v5628.css': '4f9782cb097349a1c21cd423',
    'v5631.css': '54400ecbfdcc0649ae64477a',
    'v5651.css': '2c4f9037b34e1b660d5c7c88',   # 5.6.113 : titres h3 des sections repliées masqués comme les h2 (Paramètres › Connexions)
    'v5653.css': '1513850bd5c2254089d9d9b3',
    'v5695-aujourdhui.css': '71e3479551907d45429dd641',
    'v5696-accueil.css': '08bba64e6b38d236653c3ca2',
    'v5696-courriels.css': 'ac44e104840aa22107717b8d',
    'v5696-affichage.css': 'bbb678fda180ee02b62c1585',
    'v5697-dossiers.css': '660cc00f294916097d927d65',
    'v5697-agenda.css': 'bf21f0291456c64e9cbd748f',
    'v56100-accueil.css': 'd314378ff224a37374c0c9ee',
    'v56100-dossiers.css': '8747bb32560bca4a3b4cb901',
    'v56100-produire.css': 'a2c91c8a259edc7b774f19c6',
    'v56101-aujourdhui.css': 'ff278663e913c971fea520a8',
    'v56101-familles.css': '6932da053f0b63626e5b9c67',
    'v56101-volet.css': 'e07becde8b9a3d778260fe66',
    'v56102-navigation.css': '0b03196dea8c19ef5869e5c1',
    'v56106-liste.css': 'e04c68b64e1fc044db566a65',
    'v56106-lecteur.css': '50e67d258ba6f4509fb93bef',
    'v56108-accueil.css': '4be3e55760d0e21058b77d6f',
    'v56108-agenda.css': 'edf18cc8fffb548556d27a2e',
    'v56109-produire.css': '9030fb08b5ccc381c31a2460',
    'v56109-historique.css': 'df7786df2f433213af07f8d7',
}


def outil():
    spec = importlib.util.spec_from_file_location('epure_couleurs', ROOT / 'scripts' / 'epure-couleurs.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


PAGE = '<!doctype html><html lang="fr"><head><title>x</title></head><body><main id="ws-main">x</main></body></html>'


# ------------------------------------------------------------------------------------------------ jetons et contrastes
class Jetons(unittest.TestCase):
    PAIRES_TEXTE = (('text-primary', 'background'), ('text-secondary', 'background'), ('text-primary', 'layer-01'), ('text-secondary', 'layer-01'),
                    ('text-primary', 'layer-02'), ('text-secondary', 'layer-02'), ('text-secondary', 'layer-hover-01'), ('ui-nav-texte', 'ui-nav'),
                    ('ui-nav-texte', 'ui-nav-actif'), ('ui-sur-action', 'interactive'), ('ui-sur-action', 'link-primary-hover'), ('link-primary', 'background'),
                    ('link-primary', 'layer-01'), ('text-error', 'background'), ('support-success', 'background'), ('ui-attention-texte', 'ui-attention-doux'),
                    ('text-primary', 'field-02'), ('text-primary', 'ui-action-doux'))
    PAIRES_CONTROLE = (('border-strong-01', 'background'), ('border-strong-01', 'field-02'), ('focus', 'background'), ('focus', 'ui-nav'),
                       ('interactive', 'background'), ('ui-nav-accent', 'ui-nav-actif'))

    def test_contrastes_des_jetons_epures_clair_et_sombre(self):
        for theme in (T.CLAIR, T.SOMBRE):
            j = T.jetons_epure(theme)
            for a, b in self.PAIRES_TEXTE:
                self.assertGreaterEqual(T.contraste(j[a], j[b]), 4.5, (theme, a, b, j[a], j[b]))
            for a, b in self.PAIRES_CONTROLE:
                self.assertGreaterEqual(T.contraste(j[a], j[b]), 3, (theme, a, b, j[a], j[b]))
        # le gris-500 d'Open WebUI sur blanc ne passe pas : le texte secondaire est en gris-600
        self.assertLess(T.contraste(T.GRIS['500'], '#ffffff'), 4.5)
        self.assertEqual(T.jetons_epure(T.CLAIR)['text-secondary'], T.GRIS['600'])

    def test_valeurs_open_webui_fond_et_boutons_noir_et_blanc(self):
        clair, sombre = T.jetons_epure(T.CLAIR), T.jetons_epure(T.SOMBRE)
        self.assertEqual((clair['background'], sombre['background']), ('#ffffff', '#171717'))
        self.assertEqual((clair['interactive'], clair['ui-sur-action']), (T.GRIS['900'], '#ffffff'))       # bouton principal noir, texte blanc
        self.assertEqual((sombre['interactive'], sombre['ui-sur-action']), (T.GRIS['50'], T.GRIS['900']))  # inversé en sombre
        self.assertEqual((clair['ui-nav'], sombre['ui-nav']), (T.GRIS['50'], T.GRIS['950']))               # barre latérale
        for table in (clair, sombre):                                                                     # plus aucun bleu d'action
            for cle in ('interactive', 'link-primary', 'focus', 'ui-nav-accent', 'button-primary'):
                self.assertFalse(T.bleutee(table[cle]), (cle, table[cle]))

    def test_feuille_des_jetons_sous_l_attribut_seulement(self):
        feuille = (STATIC / 'v5689-carbon-jetons.css').read_text(encoding='utf-8')
        self.assertEqual(feuille, T.feuille())
        epure = [l for l in feuille.splitlines() if 'epure' in l]
        self.assertTrue(epure)
        for ligne in epure:
            self.assertRegex(ligne, r'^(@media \(prefers-color-scheme:dark\)\{)?:root\[data-style=epure\]')
        self.assertIn('--ui-police:"Inter", ', feuille)
        # les choix personnels (police Plex ou système, accent) passent après le bloc « Épuré »
        self.assertLess(feuille.index(':root[data-style=epure] body[data-carbon]{'), feuille.index(':root[data-police=plex]'))


# ------------------------------------------------------------------------------------------------ couleurs écrites en dur
class CouleursEnDur(unittest.TestCase):
    def test_classique_identique_a_la_5_6_112_sans_les_enveloppes(self):
        retirer = outil().retirer
        self.assertEqual(set(ORIGINAUX_56112), set(T.FEUILLES_EPUREES))
        total = 0
        for nom in T.FEUILLES_EPUREES:
            texte = (STATIC / nom).read_text(encoding='utf-8')
            self.assertEqual(sha256(retirer(texte).encode('utf-8')).hexdigest()[:24], ORIGINAUX_56112[nom], nom)
            total += len(re.findall(r'var\(--ep-', texte))
        self.assertGreater(total, 250)

    def test_enveloppes_bien_formees_et_definies_en_epure_seulement(self):
        feuille = T.feuille()
        definies = dict(re.findall(r'--ep-([0-9a-f]{6}):(#[0-9a-f]{6})', feuille))
        self.assertTrue(re.search(r'^:root\[data-style=epure\]\{--ep-', feuille, re.M))
        for nom in T.FEUILLES_EPUREES:
            texte = (STATIC / nom).read_text(encoding='utf-8')
            for h, origine in re.findall(r'var\(--ep-([0-9a-f]{6}), (#[0-9a-fA-F]{3,6})\)', texte):
                self.assertEqual(outil().six(origine.lstrip('#')), h, nom)              # la variable porte la couleur d'origine
                self.assertIn(h, definies)
        bundle = (STATIC / 'app520.css').read_text(encoding='utf-8')
        self.assertEqual(len(re.findall(r'(?<![\w-])--ep-[0-9a-f]{6}\s*:', bundle)), len(definies))   # définies une seule fois, dans les jetons

    def test_gris_de_meme_luminance_contraste_conserve(self):
        for h, gris in re.findall(r'--ep-([0-9a-f]{6}):(#[0-9a-f]{6})', T.feuille()):
            for voisin in ('#ffffff', '#000000', '#171717', '#f8f8f8'):
                self.assertAlmostEqual(T.contraste('#' + h, voisin) / T.contraste(gris, voisin), 1, delta=.03, msg=(h, gris, voisin))
            self.assertEqual(len({gris[1:3], gris[3:5], gris[5:7]}), 1)        # gris neutre
        for semantique in ('#da1e28', '#b42318', '#198038', '#f1c21b', '#6929c4', '#fcf4d6'):
            self.assertFalse(T.bleutee(semantique), semantique)                       # erreur, succès, attention, IA : inchangés

    def test_outil_idempotent_et_hors_selecteurs(self):
        ep = outil()
        css = ('#ws-main .x:hover{color:#0f62fe;background:#fff url(#abcdef)}@media (max-width:50rem){.y{border:1px solid #1f4e9c}}'
               '#add-cafe{fill:#da1e28;--z:#2d5fa8}')
        une = ep.epurer(css)
        self.assertEqual(ep.epurer(une), une)
        self.assertEqual(ep.retirer(une), css)
        self.assertIn('#ws-main .x:hover{color:var(--ep-0f62fe, #0f62fe)', une)
        self.assertIn('url(#abcdef)', une)                                              # rien dans les url(...)
        self.assertIn('#add-cafe{fill:#da1e28', une)                                    # sélecteur et rouge intacts
        self.assertIn('--z:var(--ep-2d5fa8, #2d5fa8)', une)


# ------------------------------------------------------------------------------------------------ feuille, paquet, police
class Feuilles(unittest.TestCase):
    def test_feuille_epuree_derniere_du_paquet_et_paquet_a_jour(self):
        self.assertEqual(shell501.BUNDLE[-2:], ('v56113-epure.css', 'v56123-apple.css'))   # 5.6.123 : « Façon Apple » la complète, en dernier
        spec = importlib.util.spec_from_file_location('build_css', ROOT / 'scripts' / 'build-css.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        self.assertEqual((STATIC / 'app520.css').read_text(encoding='utf-8'), module.build())

    def test_toutes_les_regles_sous_data_style_epure(self):
        css = re.sub(r'/\*.*?\*/', '', (STATIC / 'v56113-epure.css').read_text(encoding='utf-8'), flags=re.S)
        selecteurs = []
        for m in re.finditer(r'([^{}]+)\{', css):
            tete = m.group(1).strip()
            if tete.startswith('@'):
                continue
            selecteurs.extend(s.strip() for s in re.split(r',(?![^()]*\))', tete) if s.strip())   # virgules hors :is(…)
        self.assertGreater(len(selecteurs), 40)
        for s in selecteurs:
            self.assertTrue(s.startswith(':root[data-style=epure]'), s)
        self.assertNotRegex(css, r'#[0-9a-fA-F]{3,8}\b(?![\w-])(?=[^{]*;)')       # aucune couleur en dur (ombres en rgba seulement)
        self.assertNotIn('@import', css)
        self.assertNotIn('url(', css)

    def test_police_inter_locale_versionnee_et_declaree(self):
        octets = (STATIC / 'inter-variable.woff2').read_bytes()
        self.assertEqual(octets[:4], b'wOF2')
        self.assertEqual(sha256(octets).hexdigest(), INTER_SHA256)
        feuille = T.feuille()
        self.assertIn('@font-face{font-family:"Inter";font-style:normal;font-weight:100 900;font-display:swap;src:url(inter-variable.woff2?v=%s) format("woff2")}'
                      % INTER_SHA256[:12], feuille)
        self.assertNotRegex(feuille + (STATIC / 'v56113-epure.css').read_text(encoding='utf-8'), r'https?://|fonts\.googleapis|fonts\.gstatic|@import')
        web = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        self.assertIn("'/static/inter-variable.woff2'", web)
        self.assertIn('SIL Open Font License', (ROOT / 'LICENSES' / 'OFL-1.1-Inter.txt').read_text(encoding='utf-8'))
        notices = (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8')
        ligne = next(l for l in notices.splitlines() if 'inter-variable.woff2' in l)
        self.assertIn(INTER_SHA256, ligne)
        self.assertIn('OFL-1.1-Inter.txt', ligne)
        sbom = json.loads((ROOT / 'SBOM.cdx.json').read_text(encoding='utf-8'))
        inter = next(c for c in sbom['components'] if c.get('name') == 'Inter')
        self.assertEqual((inter['version'], inter['hashes'][0]['content'], inter['licenses'][0]['license']['id']), ('4.1', INTER_SHA256, 'OFL-1.1'))
        fichiers = json.loads((ROOT / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        liste = fichiers if isinstance(fichiers, list) else fichiers.get('files', fichiers)
        for nom in ('agent/static/inter-variable.woff2', 'agent/static/v56113-epure.css', 'LICENSES/OFL-1.1-Inter.txt'):
            self.assertIn(nom, json.dumps(liste), nom)


# ------------------------------------------------------------------------------------------------ préférence
class Preference(Base):
    def setUp(self):
        super().setUp()
        A.oublier_style()
        self.addCleanup(A.oublier_style)
        self.n = 0

    def cle(self):
        self.n += 1
        return 'cle-s113-essai-%04d' % self.n

    def marquer(self, compte):
        return A.marquer_style(PAGE, self.d.c, compte)

    def test_epure_par_defaut_sans_reglage(self):
        self.assertIsNone(self.d.settings(A.CLE_STYLE_CABINET, None))
        self.assertEqual(A.style_effectif(self.d.c, DURAND[0]), 'epure')
        self.assertTrue(self.marquer(DURAND[0]).startswith('<!doctype html><html lang="fr" data-style="epure">'))
        # base absente ou illisible : le défaut, jamais une erreur
        self.assertEqual(A.style_effectif({'state_dir': str(Path(self.state) / 'absent')}, 'cabinet'), 'epure')

    def test_classique_sans_aucun_attribut(self):
        A.regler_style(self.d, DURAND, 'classique', 0, self.cle())
        self.assertEqual(self.marquer(DURAND[0]), PAGE)                          # HTML strictement identique (5.6.112)
        self.assertEqual(A.marquer_style(PAGE, self.d.c, MARTIN[0], carbon=False), PAGE)   # thème Carbon éteint : rien
        self.assertNotIn('data-style', self.marquer(DURAND[0]))

    def test_choix_personnel_l_emporte_sur_le_cabinet(self):
        A.regler_style_cabinet(self.d, ADMIN, 'classique', 0, self.cle())
        self.assertEqual(A.style_effectif(self.d.c, MARTIN[0]), 'classique')        # suit le cabinet
        A.regler_style(self.d, DURAND, 'epure', 0, self.cle())
        self.assertEqual(A.style_effectif(self.d.c, DURAND[0]), 'epure')            # choix personnel
        A.regler_style_cabinet(self.d, ADMIN, 'epure', 1, self.cle())
        A.regler_style(self.d, MARTIN, 'classique', 0, self.cle())
        self.assertEqual(A.style_effectif(self.d.c, MARTIN[0]), 'classique')
        out = A.regler_style(self.d, MARTIN, 'cabinet', 1, self.cle())             # « Comme le cabinet »
        self.assertEqual((out['style'], out['effectif']), (None, 'epure'))
        self.assertEqual(A.style_effectif(self.d.c, MARTIN[0]), 'epure')
        audits = [r[0] for r in self.d.db.execute("SELECT data FROM audit WHERE action='style56113_reglage'")]
        self.assertEqual(len(audits), 5)
        self.assertFalse(any('martin' in a or 'durand' in a for a in audits))         # portée et choix seulement

    def test_revision_perimee_409_et_idempotence(self):
        A.regler_style(self.d, DURAND, 'classique', 0, self.cle())
        with self.assertRaisesRegex(Stop, 'conflit_de_revision'):                     # second onglet, ancienne révision
            A.regler_style(self.d, DURAND, 'epure', 0, self.cle())
        self.assertEqual(A.style_effectif(self.d.c, DURAND[0]), 'classique')
        donnees = {'choix': 'epure', 'revision': '1', 'cle': 'cle-s113-fixe-0001'}   # le formulaire commun envoie du texte
        a, b = self.post('style', donnees), self.post('style', donnees)
        self.assertEqual(a['status'], '200 OK')
        self.assertTrue(b['json'].get('rejoue'))                                       # même clé, même effet, rien de réécrit
        self.assertEqual(A.lire(self.d, DURAND[0])['revision'], 2)
        perime = self.post('style', {'choix': 'classique', 'revision': '1', 'cle': 'cle-s113-fixe-0002'})
        self.assertEqual(perime['status'], '409 Conflict')
        self.assertEqual(self.post('style', {'choix': 'rose', 'revision': '2', 'cle': 'cle-s113-fixe-0003'})['status'], '422 Unprocessable Entity')
        self.assertEqual(self.post('style', {'choix': 'epure', 'revision': '2', 'cle': 'cle-s113-fixe-0004'}, csrf='mauvais')['status'], '403 Forbidden')
        self.assertEqual(dict(a['headers'])['Cache-Control'], 'private, no-store')

    def test_defaut_du_cabinet_reserve_a_l_administrateur(self):
        self.assertFalse(A.allowed('avocat', 'POST', A.PREFIXE + 'style-cabinet'))
        self.assertTrue(A.allowed('administrateur', 'POST', A.PREFIXE + 'style-cabinet'))
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(A.allowed(role, 'POST', A.PREFIXE + 'style'))
        self.assertFalse(A.allowed('lecteur', 'POST', A.PREFIXE + 'style'))
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            A.regler_style_cabinet(self.d, DURAND, 'classique', 0, self.cle())
        self.assertEqual(self.post('style-cabinet', {'choix': 'classique', 'revision': '0', 'cle': self.cle()}, qui=BERNARD)['status'], '403 Forbidden')
        self.assertEqual(A.style_cabinet(self.d)['style'], 'epure')
        out = self.post('style-cabinet', {'choix': 'classique', 'revision': '0', 'cle': self.cle()}, qui=ADMIN)
        self.assertEqual((out['status'], A.style_cabinet(self.d)), ('200 OK', {'style': 'classique', 'revision': 1}))
        self.assertEqual(self.post('style-cabinet', {'choix': 'epure', 'revision': '0', 'cle': self.cle()}, qui=ADMIN)['status'], '409 Conflict')

    def test_couleurs_et_retablir_gardent_le_style(self):
        A.regler_style(self.d, DURAND, 'classique', 0, self.cle())
        A.enregistrer(self.d, DURAND, {'mode': 'dark', 'sidebar': {'same_for_both': True, 'light': '#183153'}}, 1, self.cle())
        self.assertEqual(A.lire(self.d, DURAND[0])['style'], 'classique')
        A.reinitialiser(self.d, DURAND, 2, self.cle())
        self.assertEqual(A.lire(self.d, DURAND[0])['style'], 'classique')
        self.d.setting(A._cle(DURAND[0]), {'mode': 'system', 'style': 'violet', 'revision': 7})     # valeur abîmée : rendu du produit
        self.assertEqual(A.lire(self.d, DURAND[0])['style'], None)

    def test_encadres_mon_compte_et_parametres(self):
        html = A.section_style_compte(self.d, DURAND[0])
        for libelle in ('Style d’affichage', 'Comme le cabinet', 'actuellement : Épuré', 'Épuré', 'Classique', 'data-api="m56109/apparence/style"', 'data-reload'):
            self.assertIn(libelle, html)
        self.assertNotIn('style=', html.replace('data-api="m56109/apparence/style"', ''))   # aucun style en ligne (CSP)
        self.assertNotIn('<script', html)
        self.assertIn('data-api="m56109/apparence/style-cabinet"', A.section_style_cabinet(self.d, 'administrateur'))
        self.assertNotIn('<form', A.section_style_cabinet(self.d, 'avocat'))
        from agent import securite5688
        self.assertIn('section_style_compte', (ROOT / 'agent' / 'securite5688.py').read_text(encoding='utf-8'))
        self.assertTrue(callable(securite5688._style113))
        self.assertIn('s113-style', securite5688._style113(self.d, DURAND[0]))

    def post(self, route, data, qui=DURAND, csrf='test-csrf'):
        raw = json.dumps(data).encode()
        env = {'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        out = A.api(env, self.d, self.auth, PREFIX, A.PREFIXE + route, {}, 'POST')
        out['json'] = json.loads(out['body'])
        return out


# ------------------------------------------------------------------------------------------------ pages réelles
try:
    import test_v530 as t530
except Exception:   # noqa: BLE001
    t530 = None


@unittest.skipIf(t530 is None, 'banc des pages indisponible')
class Pages(t530.Base if t530 else unittest.TestCase):
    def setUp(self):
        super().setUp()
        A.oublier_style()
        self.addCleanup(A.oublier_style)

    def test_page_epuree_par_defaut_puis_classique_identique(self):
        page = self.request('/dossiers')['body']
        self.assertRegex(page[:300], r'<html [^>]*data-style="epure">')
        self.assertNotRegex(page, r'<[a-z][^>]*\sstyle="')                              # aucun style en ligne
        self.desk.setting(A.CLE_STYLE_CABINET, {'style': 'classique', 'revision': 1})
        A.oublier_style()
        classique = self.request('/dossiers')['body']
        self.assertNotIn('data-style', classique)
        self.assertEqual(re.sub(r' data-style="epure"', '', page, count=1)[:400], classique[:400])
        compte = self.request('/mon-compte')['body']
        self.assertIn('Style d’affichage', compte)

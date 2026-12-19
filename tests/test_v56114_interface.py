"""5.6.114, lot interface : B1 (adresse avec ?p=…), B2 (icône), B8 (Talk sur un poste), B10 (dictée non configurée), B11 (marqueurs du
connecteur Claude attribués sous verrou), B12 (base endommagée), B13 (l'outil Open WebUI ne bloque plus l'interface).

Données fictives (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test). Aucun service réel n'est contacté.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import struct
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zipfile

import test_v440_web as tw
from agent import charge56114, claude5675, erreurs_pages5639, secours56109, talk5643
from agent.common import Stop, private_json

ROOT = Path(__file__).resolve().parents[1]
WINDOWS = os.name == 'nt'


class Web(unittest.TestCase):
    setUp = tw.WebWorkshopTests.setUp
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def texte(self, r):
        return r['body'].decode('utf-8', 'replace')


# ================================================================================================ B1
class B1AdresseAvecP(Web):
    def test_B1_pages_de_l_en_tete_commun_avec_p_et_label(self):
        source = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        bloc = source[source.index("title={'/':'Messagerie'"):source.index("if not title:raise Stop('page_absente')")]
        pages = sorted(set(re.findall(r"'(/[a-z\-]*)':'", bloc)))
        self.assertGreater(len(pages), 30)
        for page in pages:
            r = self.call(page, query='p=2&label=x&title=y&kw=z')
            self.assertFalse(r['status'].startswith('500'), (page, r['status']))
            self.assertNotIn('Interface indisponible', self.texte(r), page)

    def test_B1_dossiers_page_suivante(self):
        r = self.call('/dossiers', query='p=2&label=x')
        self.assertTrue(r['status'].startswith('200'), r['status'])

    def test_B1_aucune_fonction_de_lien_ne_prend_p_par_son_nom(self):
        """Contre-exemple : l'ancienne signature ``link(p,label,**kw)`` refusait ``**{'p': …}``."""
        def ancien(p, label, **kw):
            return p
        with self.assertRaises(TypeError):
            ancien('/dossiers', 'Actualiser', **{'p': '2'})
        for fichier, motif in (('agent/web.py', 'def link(p,label,/,**kw)'), ('agent/web.py', 'url=lambda p,/,**kw'),
                               ('agent/parametres5621.py', 'def link(p, label, /, **kw)'), ('agent/dossiers_ui5697.py', 'def _lien(prefix, chemin, /, **params)')):
            self.assertIn(motif, (ROOT / fichier).read_text(encoding='utf-8'), fichier)


# ================================================================================================ B2
PAGES_SANS_ICONE = {   # pages qui ne sont jamais une fenêtre : cadres, exports, page d'Apache (moteur arrêté), démo publique
    'craft56109.py', 'wordcraft56108.py', 'lecteur56106.py', 'livrables_apercu5689.py', 'volet56101.py', 'office5636.py', 'nextcloud5637.py',
    'exapp5642.py', 'export56108.py', 'demo_hote56107.py', 'web.py',
    'conversion56118.py', 'export_actes56122.py', 'onlyoffice56126.py'}   # onlyoffice56126 : page du panneau, dans l'éditeur (paquet du plugin), jamais une page de l'application   # conversion56118 : document HTML produit par une conversion (fichier exporté, jamais une page de l'application)   # export_actes56122 : sommaire des actes rangé dans l'archive d'export   # web.py : page enrichie par ui_helpers.enhance (icône ajoutée là)


class B2Icone(Web):
    def test_B2_page_d_erreur_porte_l_icone(self):
        html = erreurs_pages5639.internal({'PATH_INFO': '/agent-courriel/dossiers', 'REQUEST_METHOD': 'GET'})
        self.assertIn('rel="icon"', html)
        self.assertIn('/agent-courriel/static/axiorhub-icon-192.png', html)
        for fn in (erreurs_pages5639.unauthorized, erreurs_pages5639.method_refused, erreurs_pages5639.busy):
            self.assertIn('rel="icon"', fn({'PATH_INFO': '/agent-courriel/x'}))

    def test_B2_pages_autonomes_declarent_l_icone(self):
        for f in sorted((ROOT / 'agent').glob('*.py')):
            src = f.read_text(encoding='utf-8')
            if '<head>' not in src or f.name in PAGES_SANS_ICONE:
                continue
            self.assertTrue('rel="icon"' in src or 'icone_html' in src or '_icone(' in src, f.name)

    def test_B2_une_seule_declaration_dans_une_page_enrichie(self):
        r = self.call('/dossiers')
        self.assertEqual(self.texte(r).count('rel="icon" type="image/png" sizes="192x192"'), 1)
        r = self.call('/parametres')
        self.assertIn('rel="icon"', self.texte(r))

    def test_B2_icone_ico_construite_depuis_les_png(self):
        from windows import marque
        png = (ROOT / 'agent' / 'static' / 'axiorhub-icon-192.png').read_bytes()
        ico = marque.ico_from_pngs([png, (ROOT / 'agent' / 'static' / 'axiorhub-icon.png').read_bytes()])
        reserve, genre, n = struct.unpack('<HHH', ico[:6])
        self.assertEqual((reserve, genre, n), (0, 1, 2))
        largeur, _, _, _, _, _, taille, decalage = struct.unpack('<BBBBHHII', ico[6:22])
        self.assertEqual((largeur, taille), (192, len(png)))
        self.assertEqual(ico[decalage:decalage + 8], marque.PNG_SIGNATURE)
        with self.assertRaises(ValueError):
            marque.ico_from_pngs([(ROOT / 'agent' / 'static' / 'axiorhub-icon-512.png').read_bytes()])

    def test_B2_epingles_d_un_ancien_dossier_de_version_seulement(self):
        from windows import deploiement as d
        racine = r'C:\Users\fictif\AppData\Local\Programs\AxiorHub Pilote'
        self.assertTrue(d._inside_versions(racine + r'\app-5.6.112\AxiorHub Pilote.exe', racine))
        self.assertTrue(d._inside_versions(racine.lower() + r'\APP-5.6.113\axiorhub pilote.exe', racine))
        self.assertFalse(d._inside_versions(r'C:\Program Files\Autre\AxiorHub Pilote.exe', racine))
        self.assertFalse(d._inside_versions(racine + r'\app-5.6.112\autre.exe', racine))
        self.assertFalse(d._inside_versions('', racine))
        with patch.dict(os.environ, {'AXIORHUB_WIN_LOCALAPPDATA': 'x'}, clear=False):
            os.environ.pop('AXIORHUB_WIN_EPINGLES', None)
            self.assertIsNone(d.taskbar_pins_dir())          # essai à blanc : jamais les épingles réelles de la session
        with patch.dict(os.environ, {'AXIORHUB_WIN_EPINGLES': 'epingles'}):
            self.assertEqual(d.taskbar_pins_dir(), Path('epingles'))

    def test_B2_fenetre_icone_reposee_et_icone_de_relance_stable(self):
        src = (ROOT / 'windows' / 'marque.py').read_text(encoding='utf-8')
        for motif in ('def keep_identity', 'WM_GETICON', "'%s,0' % (icon or exe)", 'stable_icon(exe)'):
            self.assertIn(motif, src)
        build = (ROOT / 'scripts' / 'build-windows.py').read_text(encoding='utf-8')
        self.assertIn("app_dir / 'axiorhub.ico'", build)

    @unittest.skipUnless(WINDOWS, 'raccourcis Windows (.lnk) réels')
    def test_B2_mise_a_jour_repare_l_epingle_de_l_ancienne_version(self):
        from windows import deploiement as d, marque
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            env = {'AXIORHUB_WIN_LOCALAPPDATA': str(base / 'local'), 'AXIORHUB_WIN_MENU': str(base / 'menu'),
                   'AXIORHUB_WIN_BUREAU': str(base / 'bureau'), 'AXIORHUB_WIN_DEMARRAGE': str(base / 'demarrage'),
                   'AXIORHUB_WIN_EPINGLES': str(base / 'epingles')}
            with patch.dict(os.environ, env):
                archive = base / 'app.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    z.writestr('AxiorHub Pilote/AxiorHub Pilote.exe', b'MZ factice')
                    z.writestr('AxiorHub Pilote/_internal/agent/static/axiorhub-icon-192.png',
                               (ROOT / 'agent' / 'static' / 'axiorhub-icon-192.png').read_bytes())
                racine = d.install_root()
                ancien = racine / 'app-5.6.112' / 'AxiorHub Pilote.exe'
                (base / 'epingles').mkdir()
                epingle = base / 'epingles' / 'AxiorHub Pilote.lnk'
                autre = base / 'epingles' / 'Autre.lnk'
                d.make_shortcut(epingle, ancien, '', ancien.parent, 'épinglé sous la 5.6.112')   # cible déjà retirée
                d.make_shortcut(autre, Path(os.environ.get('SystemRoot', r'C:\Windows')) / 'notepad.exe')
                avant_autre = marque.shortcut_info(autre)
                exe = d.install(archive, '5.6.114', desktop=False, startup=False, registry=False)
                icone = racine / 'AxiorHub Pilote.ico'
                self.assertTrue(icone.is_file())
                info = marque.shortcut_info(epingle)
                self.assertEqual(Path(info['target']), exe)
                self.assertEqual(Path(info['icon']), icone)
                self.assertEqual(info['app_id'], marque.APP_ID)
                self.assertEqual(marque.shortcut_info(autre), avant_autre)                 # aucun autre raccourci touché
                menu = marque.shortcut_info(base / 'menu' / d.SHORTCUTS['menu'])
                self.assertEqual((Path(menu['icon']), menu['app_id']), (icone, marque.APP_ID))
                self.assertFalse((racine / 'app-5.6.112').exists())


# ================================================================================================ B8
class B8Talk(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        reglages = {'talk5643:cabinet': {'enabled': True, 'talk_url': 'https://cloud.example.test/index.php/apps/spreed/', 'version': 1}}
        self.desk = SimpleNamespace(c={'nextcloud': {'url': 'https://cloud.example.test/remote.php/dav'}, 'state_dir': str(Path(self.tmp.name) / 'state')},
                                    settings=lambda cle, defaut=None: reglages.get(cle, defaut))
        self.poste = {'poste': True, 'origin': 'http://127.0.0.1:8769'}

    def test_B8_sur_un_poste_ni_cadre_vide_ni_onglet_mais_une_fenetre(self):
        html = talk5643.page_html(self.desk, 'cabinet', '/agent-courriel', poste=True)
        self.assertNotIn('<iframe', html)
        self.assertIn('data-api="m5636/talk/fenetre"', html)
        self.assertIn('Ouvrir Talk', html)
        self.assertIn('<iframe', talk5643.page_html(self.desk, 'cabinet', '/agent-courriel'))     # serveur : cadre inchangé

    def test_B8_fenetre_d_application_avec_profil_propre(self):
        lance = []
        with patch.object(talk5643, '_navigateur_application', return_value='navigateur-fictif'):
            out = talk5643.ouvrir_fenetre(self.desk, 'cabinet', self.poste, lancer=lance.append)
        self.assertIn('propre fenêtre', out['message'])
        commande = lance[0]
        self.assertEqual(commande[0], 'navigateur-fictif')
        self.assertIn('--app=https://cloud.example.test/index.php/apps/spreed/', commande)
        self.assertTrue(any(a.startswith('--user-data-dir=') and a.endswith('fenetre-talk') for a in commande))
        with self.assertRaises(Stop) as ctx:
            talk5643.ouvrir_fenetre(self.desk, 'cabinet', {'origin': 'https://axiorhub.example.test'}, lancer=lance.append)
        self.assertEqual(str(ctx.exception), 'talk_fenetre_poste_seulement')
        self.assertEqual(len(lance), 1)

    def test_B8_politique_citee_une_fois_et_ligne_nextcloud(self):
        politique = "default-src 'none'; frame-ancestors 'self'; base-uri 'self'"
        entetes = [('Content-Security-Policy', politique), ('Content-Security-Policy', politique), ('X-Frame-Options', 'SAMEORIGIN')]
        with patch.object(talk5643, 'premiere_reponse', return_value=(entetes, 'joignable')):
            r = talk5643.test(self.desk, {}, {'HTTP_ORIGIN': 'http://127.0.0.1:8769'}, self.poste)
        self.assertTrue(r['blocked'])
        self.assertEqual(r['message'].count("frame-ancestors 'self'"), 3)   # politique une fois, puis la ligne (avant / après)
        self.assertEqual(r['message'].count('Header always edit'), 1)
        self.assertIn('''Header always edit Content-Security-Policy "frame-ancestors 'self'" "frame-ancestors 'self' http://127.0.0.1:8769"''', r['message'])
        self.assertIn('propre fenêtre', r['message'])
        self.assertEqual(talk5643.ligne_nextcloud("frame-ancestors 'self'", 'javascript:alert(1)'), '')


# ================================================================================================ B10
class B10Dictee(Web):
    def test_B10_passerelle_activee_sans_jeton(self):
        from agent.audio import dictate
        for audio in ({'enabled': True}, {'enabled': True, 'bridge_token_file': ''},
                      {'enabled': True, 'bridge_token_file': str(Path(self.f.base) / 'absent.token')}):
            with self.assertRaises(Stop) as ctx:
                dictate({'audio': audio, 'state_dir': self.f.c['state_dir']}, b'x' * 100, 'audio/webm')
            self.assertEqual(str(ctx.exception), 'dictee_non_configuree_poste')

    def test_B10_route_repond_un_message_et_non_500(self):
        self.f.c['audio'] = {'enabled': True}
        private_json(self.config, self.f.c)
        from agent.web import App
        self.app = App(str(self.config), str(self.auth))
        r = self.call('/dictation', 'POST', None, extra={'CONTENT_TYPE': 'audio/webm', 'CONTENT_LENGTH': '100',
                                                          'wsgi.input': __import__('io').BytesIO(b'x' * 100)})
        self.assertFalse(r['status'].startswith('500'), r['status'])
        data = json.loads(r['body'])
        self.assertEqual(data['error'], 'dictee_non_configuree_poste')
        self.assertIn('Dictée sur ce poste', data['message'])


# ================================================================================================ B11
class B11Marqueurs(unittest.TestCase):
    TEXTES = ['M. Paul DURAND écrit à Mme Claire KERVILAC.', 'M. Guy ZORVAL répond à M. Paul DURAND.', 'Mme Anne MARTIN et M. Luc ORLANDEC.',
              'M. Jean FERRAND, Mme Lise KERVILAC et M. Guy ZORVAL.', 'Mme Julie BRESSAN avec M. Marc DORVEL.', 'M. Paul DURAND seul.']

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.etat = self.tmp.name
        db = self.connexion()
        db.execute(claude5675.MASKS)
        db.commit()
        db.close()

    def connexion(self):
        return sqlite3.connect(str(Path(self.etat) / 'desk.sqlite3'), timeout=30, check_same_thread=False)

    def desk(self):
        return SimpleNamespace(c={'state_dir': self.etat}, db=self.connexion())

    def table(self):
        db = self.connexion()
        try:
            return db.execute('SELECT marqueur, original FROM claude5675_masques WHERE compte=?', ('u:1',)).fetchall()
        finally:
            db.close()

    def verifier(self, sorties):
        """Une étiquette, une valeur ; une valeur, une étiquette ; chaque réponse partie avec les étiquettes de la table."""
        lignes = self.table()
        self.assertEqual(len({m for m, _ in lignes}), len(lignes))
        self.assertEqual(len({o for _, o in lignes}), len(lignes))
        table = dict(lignes)
        for back, sortie in sorties:
            for tok in re.findall(r'\[PERSONNE_\d+\]', sortie):
                self.assertEqual(table[tok], back[tok], (tok, sortie))

    def test_B11_deux_demandes_ouvertes_ensemble(self):
        """Contre-exemple de la 5.6.113 : deux masques chargés en même temps numérotaient chacun [PERSONNE_1]."""
        a, b = claude5675.Masque(self.desk(), 'u:1', True), claude5675.Masque(self.desk(), 'u:1', True)
        sa = a.out_saved({'t': self.TEXTES[0]})
        sb = b.out_saved({'t': self.TEXTES[1]})
        self.assertEqual(sb['t'], 'M. [PERSONNE_3] répond à M. [PERSONNE_1].')
        self.verifier([(a.ps.back, sa['t']), (b.ps.back, sb['t'])])
        a.desk.db.close()
        b.desk.db.close()

    def _fils(self, verrou):
        depart = threading.Barrier(len(self.TEXTES) * 2)
        sorties, erreurs = [], []

        def un(texte):
            masque = claude5675.Masque(self.desk(), 'u:1', True)
            depart.wait()
            try:
                if verrou:
                    with claude5675._lock('u:1'):
                        masque.refresh()
                        sortie = masque.out_saved({'t': texte})
                else:   # processus distincts : pas de verrou commun, seule la transaction protège
                    sortie = masque.out_saved({'t': texte})
                sorties.append((dict(masque.ps.back), sortie['t']))
            except Stop as ex:
                erreurs.append(str(ex))
            finally:
                masque.desk.db.close()
        fils = [threading.Thread(target=un, args=(t,)) for t in self.TEXTES * 2]
        for f in fils:
            f.start()
        for f in fils:
            f.join(60)
        return sorties, erreurs

    def test_B11_fils_simultanes_sous_le_verrou_du_compte(self):
        sorties, erreurs = self._fils(True)
        self.assertEqual(erreurs, [])
        self.assertEqual(len(sorties), len(self.TEXTES) * 2)
        self.verifier(sorties)
        self.assertEqual(len(self.table()), 9)                                 # neuf personnes distinctes

    def test_B11_sans_verrou_commun_jamais_deux_valeurs_pour_une_etiquette(self):
        sorties, erreurs = self._fils(False)
        self.assertTrue(set(erreurs) <= {'marqueurs_occupes_reessayer'}, erreurs)
        self.verifier(sorties)


# ================================================================================================ B12
class B12Integrite(Web):
    def test_B12_controle_en_lecture_seule_et_section_de_l_etat_du_systeme(self):
        self.desk.db.commit()
        r = secours56109.controle_integrite(self.f.c['state_dir'], forcer=True)
        desk = [b for b in r['bases'] if b['base'] == 'desk.sqlite3'][0]
        self.assertEqual(desk['etat'], 'ok')
        page = self.texte(self.call('/etat-systeme', query='integrite=1'))
        self.assertIn('Contrôle d’intégrité des bases', page)
        self.assertIn('desk.sqlite3', page)
        self.assertIn('Requêtes en cours', page)

    def test_B12_base_abimee_signalee_sans_rien_toucher(self):
        with tempfile.TemporaryDirectory() as tmp:
            chemin = Path(tmp) / 'essai.sqlite3'
            db = sqlite3.connect(str(chemin))
            db.execute('CREATE TABLE t(x TEXT)')
            db.executemany('INSERT INTO t VALUES(?)', [('DURAND %d' % i * 20,) for i in range(3000)])
            db.commit()
            db.close()
            with open(chemin, 'r+b') as f:   # base fictive du test, hors service : abîmée au milieu
                f.seek(chemin.stat().st_size // 2)
                f.write(b'\xff' * 8192)
            avant = chemin.read_bytes()
            r = secours56109.controle_integrite(tmp, forcer=True)
            self.assertEqual(r['bases'][0]['etat'], 'endommagee')
            self.assertEqual(chemin.read_bytes(), avant)
            html = secours56109.integrite_html(tmp)
            self.assertIn('Base endommagée : essai.sqlite3', html)
            self.assertIn('Rien n’a été réparé ni supprimé', html)

    def test_B12_page_d_arret_donne_les_trois_gestes(self):
        html = secours56109.page_arret({'PATH_INFO': '/agent-courriel/dossiers'})
        for texte in ('1. Sauvegarde', '2. Contrôle d’intégrité', '3. Restauration de la dernière sauvegarde', 'python3 -m agent.secours56109 diagnostic'):
            self.assertIn(texte, html)

    def test_B12_alerte_impossible_a_ecrire_page_d_arret_quand_meme(self):
        with patch.object(secours56109, 'noter', side_effect=OSError('disque plein')):
            r = secours56109.reponse_web({'PATH_INFO': '/agent-courriel/'}, 'text/html', str(self.config), None,
                                         sqlite3.DatabaseError('database disk image is malformed'))
        self.assertTrue(r[0].startswith('503'))


# ================================================================================================ B13
class B13Outil(Web):
    JETON = 'jeton-service-fictif-0123456789'

    def setUp(self):
        super().setUp()
        auth = json.loads(Path(self.auth).read_text(encoding='utf-8'))
        auth['api_token_sha256'] = hashlib.sha256(self.JETON.encode()).hexdigest()
        private_json(self.auth, auth)
        from agent.web import App
        self.app = App(str(self.config), str(self.auth))
        for k, v in charge56114._COMPTEURS.items():
            charge56114._COMPTEURS[k] = 0 if isinstance(v, (int, float)) else ''

    def outil(self, path='/api/v1/dashboard'):
        return self.call(path, auth=False, origin=False, csrf=False, extra={'HTTP_AUTHORIZATION': 'Bearer ' + self.JETON})

    def test_B13_reconnaissance_des_appels_de_l_outil(self):
        self.assertTrue(charge56114.appel_outil({'HTTP_AUTHORIZATION': 'Bearer x', 'PATH_INFO': '/agent-courriel/api/v1/portfolio'}))
        for env in ({'HTTP_AUTHORIZATION': 'Bearer axh5688_x', 'PATH_INFO': '/api/v1/portfolio'},
                    {'HTTP_AUTHORIZATION': 'Bearer axh5675_x', 'PATH_INFO': '/api/v1/portfolio'},
                    {'HTTP_AUTHORIZATION': 'Basic eA==', 'PATH_INFO': '/api/v1/portfolio'},
                    {'HTTP_AUTHORIZATION': 'Bearer x', 'PATH_INFO': '/agent-courriel/dossiers'}):
            self.assertFalse(charge56114.appel_outil(env), env)

    def test_B13_appel_normal_inchange(self):
        r = self.outil()
        self.assertTrue(r['status'].startswith('200'), (r['status'], r['body'][:200]))
        self.assertIn('Content-Type', r['headers'])

    def test_B13_essai_de_charge_les_pages_restent_servies(self):
        """Trente appels simultanés de l'outil, lents : quatre traités, les autres refusés tout de suite (429) ; une page répond pendant ce temps."""
        def lent(*a, **k):
            time.sleep(2.5)
            return {'ok': True}
        resultats, pages = [], []
        with patch.dict(os.environ, {'AXIORHUB_OUTIL_SIMULTANES': '4', 'AXIORHUB_OUTIL_DELAI': '20'}), patch('agent.api.dispatch', lent):
            fils = [threading.Thread(target=lambda: resultats.append(self.outil()['status'])) for _ in range(30)]
            debut = time.monotonic()
            for f in fils:
                f.start()
            time.sleep(0.8)
            etat = charge56114.etat()
            t0 = time.monotonic()
            page = self.call('/dossiers')
            pages.append(time.monotonic() - t0)
            for f in fils:
                f.join(60)
            duree = time.monotonic() - debut
        self.assertTrue(page['status'].startswith('200'), page['status'])
        self.assertLess(pages[0], 2.4)                                         # servie pendant que l'outil sature
        self.assertEqual(sum(s.startswith('200') for s in resultats), 4, resultats)
        self.assertEqual(sum(s.startswith('429') for s in resultats), 26, resultats)
        self.assertLess(duree, 10)
        self.assertLessEqual(etat['outil_en_cours'], 4)
        self.assertEqual(charge56114.etat()['refus_429'], 26)
        self.assertIn('26 refus', charge56114.section_html())

    def test_B13_delai_maximal_puis_place_rendue(self):
        def tres_lent(*a, **k):
            time.sleep(3)
            return {'ok': True}
        with patch.dict(os.environ, {'AXIORHUB_OUTIL_SIMULTANES': '1', 'AXIORHUB_OUTIL_DELAI': '2'}), patch('agent.api.dispatch', tres_lent):
            t0 = time.monotonic()
            r = self.outil()
            self.assertLess(time.monotonic() - t0, 2.9)
            self.assertTrue(r['status'].startswith('503'), r['status'])
            self.assertEqual(json.loads(r['body'])['error'], 'delai_api_depasse')
            self.assertTrue(self.outil()['status'].startswith('429'))          # le traitement dépassé garde sa place jusqu'à sa fin
            time.sleep(1.5)
        r = self.outil()
        self.assertTrue(r['status'].startswith('200'), r['status'])

    def test_B13_requete_lente_au_journal_sans_parametre(self):
        with patch.object(charge56114, 'LENTE', 0.0):
            self.call('/dossiers', query='q=DURAND')
        journal = (Path(self.f.c['state_dir']) / 'requetes-lentes.log').read_text(encoding='utf-8')
        self.assertIn('requete_lente', journal)
        self.assertIn('/agent-courriel/dossiers', journal)
        self.assertNotIn('DURAND', journal)


if __name__ == '__main__':
    unittest.main()

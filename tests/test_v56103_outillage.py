"""5.6.103 (lot 0) : outils de test en parallèle (suite unitaire et parcours navigateur)."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def charger(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, ROOT / 'scripts' / fichier)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SuiteParallele(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tp = charger('tests_paralleles56103', 'tests-paralleles.py')

    def test_O01_un_module_entier_sans_objet_est_compte_ignore_comme_discover(self):
        if __import__('os').name != 'nt':
            self.skipTest('test_installer ne se déclare sans objet que sous Windows')
        with tempfile.TemporaryDirectory() as d:
            sortie = Path(d) / 'r.json'
            self.tp._executer('test_installer', str(sortie))
            r = json.loads(sortie.read_text(encoding='utf-8'))
        self.assertEqual((r['tests'], r['ignores'], r['erreurs'], r['echecs']), (1, 1, [], []))

    def test_O02_un_module_introuvable_est_une_erreur_pas_un_succes(self):
        with tempfile.TemporaryDirectory() as d:
            sortie = Path(d) / 'r.json'
            self.tp._executer('test_module_qui_n_existe_pas_56103', str(sortie))
            r = json.loads(sortie.read_text(encoding='utf-8'))
        self.assertTrue(r['erreurs'])

    def test_O03_les_taches_longues_partent_en_premier(self):
        taches = self.tp._taches(['test_a', 'test_b', 'test_c'], {'test_a': 5, 'test_b': 50, 'test_c': 20}, 1e9, Path(tempfile.gettempdir()), 60)
        self.assertEqual(taches, ['test_b', 'test_c', 'test_a'])

    def test_O04_les_durees_ne_sont_jamais_publiees(self):
        ignores = (ROOT / '.gitignore').read_text(encoding='utf-8')
        self.assertIn('.durees-tests.json', ignores)
        self.assertIn('.durees-parcours.json', ignores)
        liste = json.loads((ROOT / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        self.assertIn('scripts/tests-paralleles.py', liste)
        self.assertFalse([n for n in liste if 'durees-' in n])


class ParcoursParallele(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        src = (ROOT / 'scripts' / 'parcours-navigateur.py').read_text(encoding='utf-8')
        cls.src = src

    def _fonctions(self):
        """Fonctions pures du banc, sans importer Playwright ni les parcours."""
        ns = {'json': json, 'Path': Path, 'ROOT': ROOT / 'nexistepas', '_facteur_delai': lambda: 1.0}   # 5.6.119 (lot 0) : facteur des délais
        debut = self.src.index('def _tranche(ident):')
        fin = self.src.index('def lancer_parallele(')
        exec(compile(self.src[debut:fin], 'banc', 'exec'), ns)
        return ns

    def test_O05_tranches_du_tour_du_menu(self):
        ns = self._fonctions()
        self.assertEqual(ns['_tranche']('P02g@2/4'), ('P02g', (2, 4)))
        self.assertEqual(ns['_tranche']('P96c'), ('P96c', (1, 1)))
        with self.assertRaises(ValueError):
            ns['_tranche']('P02g@5/4')

    def test_O06_repartition_equilibree_et_complete(self):
        ns = self._fonctions()
        durees = {'P02g': 2700, 'P101f': 370, 'P101v': 230, 'P02a': 60, 'P02b': 60}
        groupes = ns['repartir'](['P02a', 'P02b', 'P02g', 'P101f', 'P101v'], 4, durees)
        taches = sorted(t for g in groupes for t in g)
        self.assertEqual(taches, sorted(['P02a', 'P02b', 'P101f', 'P101v'] + ['P02g@%d/4' % i for i in range(1, 5)]))
        charges = [sum(durees.get(t, durees.get(t.split('@')[0], 0) / (4 if '@' in t else 1)) for t in g) for g in groupes]
        self.assertLess(max(charges), 2700 / 2)          # le tour du menu n'impose plus sa durée à tout le banc
        self.assertEqual(ns['repartir'](['P02g', 'P02a'], 1, durees), [['P02g', 'P02a']])   # un seul navigateur : pas de tranche

    def test_O07_un_groupe_va_au_bout_apres_un_echec(self):
        self.assertIn("'--continuer'", self.src)
        self.assertIn('if not continuer:\n                    break', self.src)   # 5.6.127 (lot BN) : boucle réécrite (seconde tentative)


# ====================================================================================== 5.6.113 (lot 0.2) : tests et parcours plus rapides
def _sources_parcours():
    return {p.name: p.read_text(encoding='utf-8') for p in [ROOT / 'scripts' / 'parcours-navigateur.py'] + sorted((ROOT / 'scripts').glob('parcours_p*.py'))}


class ParcoursRapides(unittest.TestCase):
    """L'attente « networkidle » de Playwright attendait la fin du flux d'activité (/live/events, ouvert 25 s) à chaque page, et
    l'interception de toutes les requêtes coupait le cache HTTP. Le relevé des requêtes externes reste une cause d'échec."""

    def test_O08_plus_aucune_attente_networkidle_dans_les_parcours(self):
        motif = __import__('re').compile(r"""wait_for_load_state\(\s*['"]networkidle|wait_until\s*=\s*['"]networkidle""")
        fautifs = {nom: len(motif.findall(src)) for nom, src in _sources_parcours().items() if motif.search(src)}
        self.assertEqual(fautifs, {})
        src = _sources_parcours()['parcours-navigateur.py']
        self.assertIn("FLUX_PERMANENTS = ('/live/events',)", src)
        self.assertIn('attendre_calme(self.page)', src)               # Session.aller
        for nom, texte in _sources_parcours().items():                 # les modules passent par la fonction commune du banc
            if nom != 'parcours-navigateur.py' and 'attendre_calme(' in texte:
                self.assertIn('_nav().attendre_calme(', texte, nom)

    def test_O09_blocage_au_lancement_et_releve_des_requetes_externes_conserve(self):
        src = _sources_parcours()['parcours-navigateur.py']
        self.assertFalse(__import__('re').search(r"context\.route\('\*\*/\*',", src))   # plus d'interception globale (cache HTTP actif)
        self.assertIn("args=['--host-resolver-rules=' + regles_resolution()]", src)
        self.assertIn("context.on('request', relever)", src)
        self.assertIn("verifier(not externes, '%s : requête vers une autre adresse que le banc", src)
        debut, fin = src.index('def regles_resolution('), src.index('class _Reseau:')
        from urllib.parse import urlsplit
        import os
        ns = {'urlsplit': urlsplit, 'os': os}
        exec(compile(src[debut:fin], 'banc', 'exec'), ns)
        from unittest.mock import patch
        with patch.dict(os.environ, {'AXIORHUB_ESSAI_OPENWEBUI': ''}):
            self.assertEqual(ns['regles_resolution'](), 'MAP * ~NOTFOUND, EXCLUDE 127.0.0.1, EXCLUDE localhost')
        with patch.dict(os.environ, {'AXIORHUB_ESSAI_OPENWEBUI': 'https://owui.example.test:3000/'}):
            self.assertTrue(ns['regles_resolution']().endswith(', EXCLUDE owui.example.test'))

    def _attente(self):
        import time
        src = _sources_parcours()['parcours-navigateur.py']
        import sys
        from urllib.parse import urlsplit
        ns = {'time': time, 'sys': sys, 'urlsplit': urlsplit, 'FLUX_PERMANENTS': ('/live/events',), '_facteur_delai': lambda: 1.0}   # 5.6.119 (lot 0) : facteur des délais
        exec(compile(src[src.index('class _Reseau:'):src.index('def verifier(')], 'banc', 'exec'), ns)

        class Requete:
            def __init__(self, url):
                self.url = url

        class Page:
            """Page simulée : les événements du réseau partent pendant ``wait_for_timeout`` (comme dans Playwright synchrone)."""
            def __init__(self, plan):
                self.ecoutes, self.plan, self.ms = {}, list(plan), 0

            def on(self, evenement, fonction):
                self.ecoutes.setdefault(evenement, []).append(fonction)

            def wait_for_load_state(self, etat):
                pass

            def wait_for_timeout(self, ms):
                time.sleep(ms / 1000.0)
                self.ms += ms
                for quand, evenement, requete in [x for x in self.plan if x[0] <= self.ms]:
                    self.plan.remove((quand, evenement, requete))
                    for f in self.ecoutes.get(evenement, []):
                        f(requete)
        return ns, Requete, Page

    def test_O10_attendre_calme_ignore_le_flux_d_activite_mais_attend_les_autres_requetes(self):
        ns, Requete, Page = self._attente()
        flux, page_r = Requete('http://127.0.0.1:1/agent-courriel/live/events?after=0'), Requete('http://127.0.0.1:1/agent-courriel/api')
        page = Page([(0, 'request', flux), (0, 'request', page_r), (300, 'requestfinished', page_r)])
        ns['attendre_calme'](page, calme=200, maximum=5000)
        self.assertGreaterEqual(page.ms, 300 + 200)                     # la requête ordinaire est attendue, puis 200 ms de calme
        self.assertLess(page.ms, 2000)                                  # le flux d'activité, jamais terminé, n'est pas attendu
        bloquee = Page([(0, 'request', Requete('http://127.0.0.1:1/agent-courriel/lent'))])
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            ns['attendre_calme'](bloquee, calme=100, maximum=400)       # activité continue : arrêt au délai maximum, sans erreur
        self.assertGreaterEqual(bloquee.ms, 350)

    def test_O10c_requete_servie_par_une_route_du_parcours_n_est_pas_une_sortie(self):
        """Même sémantique qu'en 5.6.112 : une requête traitée par une route du parcours (réponse simulée ou abandon) n'est pas une sortie ;
        toute autre requête vers une autre adresse que le banc en est une (P101v, P97c échouaient)."""
        src = _sources_parcours()['parcours-navigateur.py']
        ns = {}
        exec(compile(src[src.index('def routes_suivies('):src.index('def suivre_reseau(')], 'banc', 'exec'), ns)

        class Requete:
            def __init__(self, url):
                self.url = url

        class Route:
            def __init__(self, requete):
                self.request = requete

        class Cible:
            def __init__(self):
                self.routes = []

            def route(self, url, handler, **options):
                self.routes.append((url, handler))

            def unroute(self, url, handler=None):
                self.routes = [(u, h) for u, h in self.routes if not (u == url and (handler is None or h is handler))]
        traitees, cible = set(), Cible()
        ns['routes_suivies'](cible, traitees)
        servies = []

        def faux_office(route):                                   # un seul argument
            servies.append(route.request.url)
            return 'fulfill'

        def faux_openai(route, requete):                          # deux arguments
            return requete.url
        cible.route('https://office.example.test/**', faux_office)
        cible.route('https://auth.example.test/**', faux_openai)
        simulee, autre, sortie = Requete('https://office.example.test/api.js'), Requete('https://auth.example.test/authorize'), Requete('https://cdn.example.test/x.js')
        self.assertEqual(cible.routes[0][1](Route(simulee)), 'fulfill')
        self.assertEqual(cible.routes[1][1](Route(autre)), 'https://auth.example.test/authorize')
        self.assertEqual(servies, ['https://office.example.test/api.js'])
        self.assertEqual(traitees, {simulee, autre})
        self.assertNotIn(sortie, traitees)                        # jamais servie par le parcours : reste une sortie
        cible.unroute('https://office.example.test/**', faux_office)   # l'enveloppe est retrouvée pour le retrait
        self.assertEqual([u for u, _ in cible.routes], ['https://auth.example.test/**'])
        self.assertIn('if r not in self._traitees and r.url not in servies]', src)   # 5.6.126 : adresse déjà servie, redemandée
        self.assertIn("context.on('page', lambda page: routes_suivies(page, self._traitees))", src)

    def test_O10b_calme_compte_depuis_l_appel_et_avertissement_au_maximum(self):
        import contextlib
        import io
        import time
        ns, Requete, Page = self._attente()
        page = Page([])
        ns['suivre_reseau'](page).dernier = time.monotonic() - 10       # dernière requête finie bien avant (page précédente)
        ns['attendre_calme'](page, calme=300, maximum=5000)
        self.assertGreaterEqual(page.ms, 300)                           # le calme n'est pas acquis d'avance
        bloquee = Page([(0, 'request', Requete('http://127.0.0.1:1/agent-courriel/lent'))])
        erreurs = io.StringIO()
        with contextlib.redirect_stderr(erreurs):
            ns['attendre_calme'](bloquee, calme=100, maximum=300)
        self.assertIn('réseau jamais calme après 300 ms', erreurs.getvalue())
        self.assertIn('/agent-courriel/lent', erreurs.getvalue())       # la requête qui bloque est nommée


def _paralleles():
    return charger('tests_paralleles56113', 'tests-paralleles.py')


class TestsCibles(unittest.TestCase):
    """``scripts/tests-paralleles.py --cibles REF`` : carte « fonction → modules de test » relevée par sys.monitoring."""

    @classmethod
    def setUpClass(cls):
        cls.tp = _paralleles()

    def test_O11_la_carte_n_est_jamais_livree_ni_versionnee(self):
        self.assertIn('\n.carte-tests.json\n', (ROOT / '.gitignore').read_text(encoding='utf-8') + '\n')
        liste = json.loads((ROOT / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        self.assertFalse([n for n in liste if 'carte-tests' in n])
        self.assertEqual(self.tp.CARTE.name, '.carte-tests.json')

    def test_O12_noms_qualifies_comme_co_qualname(self):
        source = ('X = 1\n'                         # 1
                  'class A:\n'                      # 2
                  '    y = 2\n'                     # 3
                  '    def m(self):\n'              # 4
                  '        def f():\n'              # 5
                  '            return 1\n'          # 6
                  '        return f\n'              # 7
                  'async def g():\n'                # 8
                  '    pass\n')                     # 9
        iv = self.tp.fonctions_du_source(source)
        self.assertEqual([self.tp.nom_de_ligne(iv, n) for n in range(1, 10)],
                         ['<module>', '<module>', '<module>', 'A.m', 'A.m.<locals>.f', 'A.m.<locals>.f', 'A.m', 'g', 'g'])
        noms, pile = set(), [compile(source, 'x.py', 'exec')]               # mêmes noms que ceux que sys.monitoring relève
        while pile:
            code = pile.pop()
            noms.add(code.co_qualname)
            pile.extend(k for k in code.co_consts if hasattr(k, 'co_qualname'))
        self.assertEqual({n for _, _, n in iv}, noms - {'<module>', 'A'})

    def _carte(self, complete=True):
        releves = {'test_a': [('agent/x.py', 'f'), ('agent/x.py', '<module>')],
                   'test_b': [('agent/x.py', '<module>'), ('agent/y.py', 'g')]}
        return self.tp.fusionner_carte(None, releves, complete, 'abc123')

    def test_O13_selection_par_fonction_citation_test_modifie_et_socle(self):
        tp, carte = self.tp, self._carte()
        sources = {'test_a': '', 'test_b': "feuille = ROOT / 'agent/static/z56113.css'", 'test_c': '', 'test_v56103_outillage': ''}
        socle = ('test_v56103_outillage', 'test_absent.Classe')

        def choix(modifies):
            taches, motif = tp.selectionner(carte, modifies, sources, socle)
            self.assertIsNotNone(taches, motif)
            self.assertEqual(taches[-1], 'test_v56103_outillage')       # le socle est toujours là (un module absent est écarté)
            return set(taches[:-1])
        self.assertEqual(choix({'agent/x.py': {'f'}}), {'test_a'})
        self.assertEqual(choix({'agent/y.py': {'g'}}), {'test_b'})
        self.assertEqual(choix({'agent/x.py': {'<module>'}}), {'test_a', 'test_b'})
        self.assertEqual(choix({'agent/x.py': {'h'}}), {'test_a', 'test_b'})          # fonction inconnue de la carte : tout le fichier
        self.assertEqual(choix({'agent/x.py': None}), {'test_a', 'test_b'})           # fichier entier (supprimé, illisible)
        self.assertEqual(choix({'agent/static/z56113.css': None}), {'test_b'})        # fichier statique cité par un test
        self.assertEqual(choix({'tests/test_c.py': {'T.test'}}), {'test_c'})          # test modifié
        self.assertEqual(choix({'docs/AUCUN56113.md': None}), set())
        self.assertEqual(tp.selectionner(carte, {'agent/x.py': {'f'}}, sources)[0][0], 'test_a')

    def test_O13b_donnees_lues_et_scripts_en_sous_processus(self):
        tp, carte = self.tp, self._carte()
        sources = {'test_a': '', 'test_b': '', 'test_c': "subprocess.run([sys.executable, 'scripts/outil56113.py'])", 'test_v56103_outillage': ''}
        produits = {'agent/y.py': "CATALOGUES = ROOT / 'locales'\nsubprocess.run([sys.executable, str(RACINE / 'scripts' / 'lance56113.py')])",
                    'agent/x.py': "VERSIONS = RACINE / 'openwebui-versions.json'",
                    'scripts/construire56113.py': "ICONES = RACINE / 'scripts' / 'carbon56113'"}
        sources['test_d'] = "subprocess.run([sys.executable, 'scripts/construire56113.py'])"

        def choix(modifies):
            taches, motif = tp.selectionner(carte, modifies, sources, ('test_v56103_outillage',), produits)
            return None if taches is None else set(taches[:-1])
        self.assertEqual(choix({'agent/locales/en.json': None}), {'test_b'})               # catalogue : tests qui exécutent son lecteur
        self.assertEqual(choix({'openwebui-versions.json': None}), {'test_a', 'test_b'})  # donnée à la racine, lue par agent/x.py
        self.assertEqual(choix({'scripts/outil56113.py': None}), {'test_c'})               # script lancé par un test, qui le cite
        self.assertEqual(choix({'scripts/lance56113.py': None}), {'test_b'})               # script lancé par le produit : tests du lanceur
        self.assertIsNone(choix({'scripts/inconnu56113.py': None}))                        # ni test ni lanceur : suite complète
        self.assertEqual(choix({'scripts/carbon56113/icones.json': None}), {'test_d'})     # lue par un script lancé en sous-processus
        self.assertIsNone(choix({'scripts/inconnu56113/icones.json': None}))               # donnée sans lecteur connu : suite complète
        self.assertEqual(choix({'docs/historique/x56113.json': None}), set())              # documentation : rien n'est lancé
        self.assertIsNone(tp.selectionner(carte, {'agent/locales/en.json': None}, sources, ('test_v56103_outillage',))[0])   # lecteurs inconnus

    def test_O13c_comparaison_depuis_la_base_commune_de_la_carte_et_de_la_reference(self):
        tp, appels, bases = self.tp, [], []

        def git(*args):
            appels.append(args)
            return {'merge-base': 'base0000' + chr(10), 'ls-files': ''}.get(args[0], '')
        carte = dict(self._carte(), commit='carte000')
        with patch.object(tp, '_git', git), patch.object(tp, 'lire_carte', return_value=carte), \
                patch.object(tp, 'changements', side_effect=lambda ref: bases.append(ref) or {'agent/x.py': {'f'}}):
            taches, _ = tp.cibler('origin/dev')
        self.assertIn(('merge-base', 'carte000', 'origin/dev'), appels)
        self.assertEqual(bases, ['base0000'])                                            # pas seulement depuis REF
        self.assertIsNotNone(taches)
        self.assertEqual(tp.base_de_comparaison(None, 'origin/dev'), 'origin/dev')

    def test_O14_repli_sur_la_suite_complete(self):
        tp, sources = self.tp, {'test_a': ''}
        for central in tp.CENTRAUX + ('agent/migrations/0099_essai.sql', 'agent/_vendor/x/y.py'):
            self.assertIsNone(tp.selectionner(self._carte(), {central: None, 'agent/x.py': {'f'}}, sources)[0], central)
        self.assertIn('agent/desk.py', tp.CENTRAUX)
        self.assertIsNone(tp.selectionner(None, {'agent/x.py': {'f'}}, sources)[0])                    # carte absente
        self.assertIsNone(tp.selectionner(self._carte(complete=False), {'agent/x.py': {'f'}}, sources)[0])   # carte partielle
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / 'c.json').write_text('{"version": 999}', encoding='utf-8')
            self.assertIsNone(tp.lire_carte(Path(d) / 'c.json'))                                          # autre format
        for socle in ('test_v56103_outillage', 'test_v560.PublicRepository', 'test_v56107_langues.Cles', 'test_v56109_secours.Garde'):
            self.assertIn(socle, tp.SOCLE)

    def test_O15_fusion_partielle_remplace_les_modules_releves_et_garde_le_commit(self):
        tp = self.tp
        neuve = tp.fusionner_carte(self._carte(), {'test_a': [('agent/z.py', 'k')]}, False, 'def456')
        self.assertEqual((neuve['commit'], neuve['complete']), ('abc123', True))
        self.assertNotIn('f', neuve['fonctions'].get('agent/x.py', {}))              # test_a n'exécute plus x.f
        self.assertEqual(neuve['fonctions']['agent/z.py']['k'], format(1 << neuve['modules'].index('test_a'), 'x'))
        self.assertEqual(neuve['fonctions']['agent/y.py']['g'], format(1 << neuve['modules'].index('test_b'), 'x'))
        complete = tp.fusionner_carte(neuve, {'test_c': [('agent/w.py', 'z')]}, True, 'fed789')
        self.assertEqual((complete['commit'], complete['modules'], list(complete['fonctions'])), ('fed789', ['test_c'], ['agent/w.py']))

    def test_O16_enregistreur_releve_les_fonctions_du_produit_executees(self):
        import sys
        if not hasattr(sys, 'monitoring'):
            self.skipTest('sys.monitoring : Python 3.12 et plus')
        from agent import desk
        arreter = self.tp._enregistreur()
        self.assertIsNotNone(arreter)
        try:
            desk.job_priority('index')
            desk.job_priority('index')
        finally:
            releve = arreter()
        self.assertIn(('agent/desk.py', 'job_priority'), releve)
        self.assertFalse([f for f, _ in releve if f.startswith('tests/')])           # les tests eux-mêmes ne sont pas cartographiés


class PreparationRapide(unittest.TestCase):
    """La préparation du schéma (une centaine de validations) tourne en synchronous=NORMAL, sûr en WAL ; la connexion revient
    ensuite à FULL. La base d'état des courriels (state.py) reste FULL."""

    def test_O17_preparation_en_normal_puis_retour_a_full_et_state_toujours_full(self):
        import sqlite3
        from sqlite_cleanup import close_sqlite_under
        from agent.common import private_json
        from agent.desk import Desk
        from agent.state import State
        self.assertIn("self.db.execute('PRAGMA synchronous=FULL')", (ROOT / 'agent' / 'state.py').read_text(encoding='utf-8'))
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.addCleanup(close_sqlite_under, d.name)
        base = Path(d.name)
        (base / 'state').mkdir()
        private_json(base / 'matters.json', [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DOS-001', 'references': ['DOS-001'],
                                              'aliases': ['DURAND'], 'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]}])
        c = {'mode': 'drafts', 'state_dir': str(base / 'state'), 'matters_file': str(base / 'matters.json'),
             'mail': {'host': 'mail.example.test', 'username': 'cabinet@example.test', 'own_addresses': ['cabinet@example.test'],
                      'inbox': 'INBOX', 'sent': 'Sent', 'drafts': 'Drafts', 'from_name': 'Maître MARTIN', 'from_address': 'cabinet@example.test'},
             'nextcloud': {'roots': ['/Dossiers']}, 'documents': {}, 'ollama': {'model': 'test-local'}}
        vu = []
        vrai = Desk._prepare

        def espion(desk_):
            vu.append(desk_.db.execute('PRAGMA synchronous').fetchone()[0])
            vrai(desk_)
        from unittest.mock import patch
        with patch.object(Desk, '_prepare', espion):
            desk = Desk(c)
        self.addCleanup(desk.db.close)
        self.assertEqual(vu, [1])                                                      # NORMAL pendant la préparation
        self.assertEqual(desk.db.execute('PRAGMA synchronous').fetchone()[0], 2)       # FULL ensuite, pour toute la vie de la connexion
        self.assertEqual(desk.db.execute('PRAGMA journal_mode').fetchone()[0].lower(), 'wal')
        self.assertFalse(desk.db.in_transaction)
        state = State(base / 'state')
        self.addCleanup(state.db.close)
        self.assertEqual(state.db.execute('PRAGMA synchronous').fetchone()[0], 2)
        self.assertIsInstance(state.db, sqlite3.Connection)


if __name__ == '__main__':
    unittest.main()

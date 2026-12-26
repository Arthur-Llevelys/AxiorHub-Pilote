"""5.6.134 (lot ALRE) : index préparé à côté, choix et retour ; recherche en plusieurs tours. Données fictives, aucun modèle appelé."""
import json
import re
import sqlite3
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import alre134 as A, ecran_alre134 as E, index134 as X, labo134 as L, pieces134 as P, recherche5695 as S, reglages134 as R
from agent.common import Stop
from agent.index import DocumentIndex
from agent.rag import Embedder, modele_effectif
import test_v56133_versions as V

MID = V.MID
INSTALLES = ['bge-m3:latest', 'qwen3-embedding:0.6b']


class Faux:
    """Empreintes déterministes, différentes selon le modèle."""
    query_timeout = 8
    http = types.SimpleNamespace(timeout=9)
    vus = []

    def __init__(self, modele):
        self.model = modele

    def embed(self, textes):
        Faux.vus.append(self.model)
        return [[float((hash((self.model, t)) >> (4 * k)) % 16 + 1) for k in range(8)] for t in textes]

    def embed_query(self, t):
        return self.embed([t])[0]


class Socle(V.Base):
    def setUp(self):
        super().setUp()
        self.base = Path(self.desk.c['state_dir']) / 'desk.sqlite3'
        db = sqlite3.connect(self.base)
        db.execute('CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT)')
        db.commit()
        db.close()
        self.file, self.ecrits = [], []
        self.desk.setting = self.poser
        self.desk.settings = lambda k, d=None: self.lire(k, d)
        self.desk.enqueue = lambda kind, args=None, priority=None: self.file.append((kind, args))
        self.desk.c['rag'] = {'enabled': True, 'embedding_model': 'qwen3-embedding:0.6b'}
        self.desk.c['ollama'] = {'url': 'http://127.0.0.1:1'}
        Faux.vus = []
        for p in (patch.object(DocumentIndex, 'embedder', lambda i: Faux(i.modele_embeddings())), patch.object(X, '_dossiers', lambda d: {MID})):
            p.start()
            self.addCleanup(p.stop)
        i = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        for n in range(3):
            i.put_source({'id': MID, 'path': '/Dossiers/DEMO', 'name': 'Demo'}, '/Dossiers/DEMO/p%d.txt' % n, 'Le loyer numéro %d est payable chaque mois.' % n, 'v1', '2026-01-01', 'document', {})
        i.db.commit()
        i.ensure_embeddings(MID)
        i.db.close()

    def poser(self, cle, valeur):
        db = sqlite3.connect(self.base)
        db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (cle, json.dumps(valeur)))
        db.commit()
        db.close()

    def lire(self, cle, defaut):
        db = sqlite3.connect(self.base)
        r = db.execute('SELECT value FROM settings WHERE key=?', (cle,)).fetchone()
        db.close()
        return json.loads(r[0]) if r else defaut

    def ecrire(self, modele):
        self.ecrits.append(modele)
        self.desk.c['rag']['embedding_model'] = modele

    def compte(self):
        db = sqlite3.connect(Path(self.desk.c['state_dir']) / 'documents.sqlite3')
        r = dict(db.execute('SELECT model,COUNT(*) FROM knowledge_embeddings GROUP BY model'))
        db.close()
        return r


class Index(Socle):
    def test_nouveau_modele_a_cote_puis_choix_puis_retour(self):
        self.assertEqual(X.preparer(self.desk, 'claire', 'bge-m3', INSTALLES), 'bge-m3:latest')
        self.assertEqual(self.file, [('index', {'matter': MID})])
        self.assertEqual(X.actif(self.desk.c), 'qwen3-embedding:0.6b')          # rien ne change pour les recherches
        self.assertEqual(X.avancement(self.desk, 'bge-m3:latest'), (0, 3, 0))
        r = X.avancer(self.desk, {'id': MID})
        self.assertEqual((r['calcules'], r['reste'], X.avancement(self.desk, 'bge-m3:latest')), (3, False, (3, 3, 0)))
        self.assertEqual(self.compte(), {'qwen3-embedding:0.6b': 3, 'bge-m3:latest': 3})
        X.adopter(self.desk, 'claire', self.ecrire)
        self.assertEqual((X.actif(self.desk.c), self.ecrits), ('bge-m3:latest', ['bge-m3:latest']))
        self.assertIsNone(X.avancer(self.desk, {'id': MID}))
        X.revenir(self.desk, 'claire', self.ecrire)
        self.assertEqual(X.actif(self.desk.c), 'qwen3-embedding:0.6b')
        self.assertEqual(self.compte(), {'qwen3-embedding:0.6b': 3, 'bge-m3:latest': 3})     # aucune empreinte supprimée

    def test_refaire_avec_le_meme_modele(self):
        self.assertEqual(X.preparer(self.desk, 'claire', 'qwen3-embedding:0.6b', INSTALLES), 'qwen3-embedding:0.6b#2')
        X.avancer(self.desk, {'id': MID})
        X.adopter(self.desk, 'claire', self.ecrire)
        self.assertEqual((X.actif(self.desk.c), self.ecrits), ('qwen3-embedding:0.6b#2', []))
        self.assertEqual(X.lisible(X.actif(self.desk.c)), 'qwen3-embedding:0.6b (index refait n° 1)')
        X.revenir(self.desk, 'claire', self.ecrire)
        self.assertEqual(X.actif(self.desk.c), 'qwen3-embedding:0.6b')
        self.assertEqual(X.preparer(self.desk, 'claire', 'qwen3-embedding:0.6b', INSTALLES), 'qwen3-embedding:0.6b#3')   # l'index refait n'est pas écrasé

    def test_ollama_recoit_le_nom_sans_numero(self):
        appels = []

        def json_(_, methode, chemin, corps=None, *a, **k):
            appels.append((chemin, corps['model']))
            return {'embeddings': [[1.0] * 8]} if chemin == '/api/embed' else {}
        with patch('agent.rag.HTTP.json', json_), patch('agent.data_policy5689.exiger'), patch('agent.arret5643.before_model_call'):
            e = Embedder(self.desk.c['ollama'], {'modele134': 'essai-nom#2'}, self.desk.c['state_dir'])
            e.embed(['texte'])
        self.assertEqual((e.model, appels), ('essai-nom#2', [('/api/show', 'essai-nom'), ('/api/embed', 'essai-nom')]))

    def test_pause_panne_et_abandon(self):
        X.preparer(self.desk, 'claire', 'bge-m3', INSTALLES)
        self.poser('index133:pause:' + MID, True)
        self.assertEqual(X.avancer(self.desk, {'id': MID}), {'calcules': 0, 'reste': False, 'erreur': ''})
        self.poser('index133:pause:' + MID, False)
        with patch.object(Faux, 'embed', side_effect=Stop('moteur_ollama_injoignable')):
            r = X.avancer(self.desk, {'id': MID})
        self.assertEqual((r['reste'], r['erreur']), (False, 'moteur_ollama_injoignable'))       # pas de travail relancé sans fin
        X.abandonner(self.desk, 'claire')
        self.assertEqual((X.reglage(self.desk.c['state_dir'])['prepare'], X.actif(self.desk.c)), ('', 'qwen3-embedding:0.6b'))

    def test_refus(self):
        for modele, code in (('absent', 'modele_absent'),):
            with self.assertRaisesRegex(Stop, code):
                X.preparer(self.desk, 'claire', modele, INSTALLES)
        for geste in (X.adopter, X.revenir):
            with self.assertRaisesRegex(Stop, 'rien'):
                geste(self.desk, 'claire', self.ecrire)
        with patch.object(X, 'sur_moteur_local', return_value=True), self.assertRaisesRegex(Stop, 'moteur_local'):
            X.preparer(self.desk, 'claire', 'bge-m3', INSTALLES)
        self.poser(X.CLE, {'prepare': '../../x y', 'tours': {'a': 'b', 'c': 1}, 'version': 3})
        self.assertEqual(X.reglage(self.desk.c['state_dir']), {'prepare': '', 'ancien': '', 'version': 3, 'tours': {}})
        self.assertEqual(modele_effectif({}, ''), 'qwen3-embedding:0.6b')

    def test_ecran(self):
        with patch.object(X, 'installes', return_value=(INSTALLES, ['gemma4:26b', 'qwen3.5:9b'])), patch('agent.pieces131.autorises', return_value={MID: 'Dossier <Démo>'}):
            def voir(role='administrateur', post=False, **data):
                return E.page(self.desk, 'claire', role, '', 'j', {'onglet': 'index', **data}, post, self.ecrire)[1]
            html = voir()
            for attendu in (A.NOM, 'qwen3-embedding:0.6b', 'Refaire l’index actuel', '3 / 3', 'Recherche locale et confidentielle'):
                self.assertIn(attendu, html)
            self.assertNotIn('Comparer les deux index', html)
            self.assertIn('Seul un administrateur', voir('collaborateur', True, geste='preparer', modele='bge-m3'))
            html = voir(post=True, geste='preparer', modele='bge-m3:latest')
            self.assertIn('Calcul en cours', html)
            self.assertNotIn('Utiliser le nouvel index', html)
            X.avancer(self.desk, {'id': MID})
            self.assertIn('Utiliser le nouvel index', voir())
            with patch.object(X, 'comparer', return_value=[('bge-m3:latest', [('Bail.pdf', 2, 'Le <loyer>')], False), ('autre', [], True)]):
                html = voir(post=True, geste='comparer', affaire=MID, question='Quel est le loyer ?')
            for attendu in ('Le &lt;loyer&gt;', 'Aucun passage trouvé.', 'cette liste vient des mots', 'Dossier &lt;Démo&gt;'):
                self.assertIn(attendu, html)
            self.assertIn('L’ancien est gardé', voir(post=True, geste='adopter'))
            self.assertIn('Revenir à l’index précédent', voir())
            self.assertIn('Choisissez un dossier', voir(post=True, geste='comparer', affaire='AUTRE', question='Quel est le loyer ?'))

    def test_configuration(self):
        def voir(role='administrateur', post=False, **data):
            return E.page(self.desk, 'claire', role, '', 'j', data, post, self.ecrire)[1]
        with patch.object(X, 'installes', return_value=(['qwen3-embedding:0.6b'], ['gemma4:26b'])), patch('agent.pieces131.autorises', return_value={}):
            html = voir()
            self.assertRegex(html, r'value="auto" checked')                     # « Automatique » d'origine, rien à régler
            self.assertRegex(html, r'<details class="avance134">')              # paramètres avancés repliés
            self.assertIn('Installer BGE-M3', html)
            self.assertIn('Choisissez un des quatre modes', voir(post=True, geste='regler', mode='turbo'))
            self.assertIn('pas installé', voir(post=True, geste='regler', mode='fiable', relecteur='inconnu:1b'))
            html = voir(post=True, geste='regler', mode='fiable', relecteur='gemma4:26b', tours='2', lus='20', liste='non')
            self.assertIn('Réglages enregistrés', html)
            self.assertEqual(R.lire(self.desk), {'mode': 'fiable', 'relecteur': 'gemma4:26b', 'tours': 2, 'lus': 20, 'liste': 'non'})
            html = voir('collaborateur')
            self.assertNotIn('Enregistrer</button>', html)
            self.assertRegex(html, r'value="fiable" checked disabled')
            self.assertIn('Seul un administrateur', voir('collaborateur', True, geste='regler', mode='rapide'))
        with patch.object(X, 'installes', return_value=(None, None)), patch('agent.pieces131.autorises', return_value={}):
            html = voir()
            self.assertIn('Ollama ne répond pas', html)
            self.assertIn('gemma4:26b', html)                                   # le choix fait reste affiché


class Modes(Socle):
    LOCAL = types.SimpleNamespace(cfg={'model': 'gemma4:26b', 'url': 'http://127.0.0.1:1'})
    EXTERNE = types.SimpleNamespace(cfg={'model': 'grand', 'provider_type': 'anthropic', 'url': 'https://ia.test'})

    def plan(self, travail=False, modele=None, **reglage):
        self.poser(R.CLE, reglage)
        p = R.plan(self.desk, modele or self.LOCAL, travail)
        return p['reformuler'], p['relire'], p['liste'], p['tours']

    def test_quatre_modes(self):
        self.assertEqual(self.plan(), (True, False, False, 0))                              # question courte : comme avant
        self.assertEqual(self.plan(True), (True, True, True, 1))
        for travail in (False, True):
            self.assertEqual(self.plan(travail, mode='rapide'), (False, False, False, 0))
            self.assertEqual(self.plan(travail, mode='equilibre'), (True, True, False, 2))
            self.assertEqual(self.plan(travail, mode='fiable'), (True, True, True, 3))
        self.poser('intelligence134:mode', 'rapide')
        self.assertEqual(self.plan(True), (True, False, False, 0))                          # travail demandé en mode rapide : pas d'attente
        self.assertEqual(self.plan(True, mode='fiable'), (True, True, True, 3))             # sauf choix exprès

    def test_les_bases_juridiques_suivent_le_mode(self):
        from agent.recherche134 import _tours
        for mode, attendu in (('auto', 1), ('rapide', 1), ('equilibre', 2), ('fiable', 3)):
            self.poser(R.CLE, {'mode': mode})
            self.assertEqual(_tours(self.desk, self.LOCAL), attendu, mode)

    def test_parametres_avances(self):
        self.assertEqual(self.plan(mode='fiable', tours=1, liste='non'), (True, True, False, 1))
        self.assertEqual(self.plan(mode='equilibre', liste='oui'), (True, True, True, 2))
        self.assertEqual(self.plan(mode='rapide', tours=3, liste='oui'), (False, False, False, 0))
        self.assertEqual(R._propre({'mode': 7, 'tours': True, 'lus': 5000, 'liste': [], 'relecteur': 'a b;c'}), R.DEFAUT)

    def test_une_ia_externe_ne_relit_jamais(self):
        self.assertEqual(self.plan(True, self.EXTERNE, mode='fiable')[1], False)
        self.poser(R.CLE, {'mode': 'fiable', 'relecteur': 'qwen3.5:9b'})
        with patch('agent.model.Model', lambda cfg: types.SimpleNamespace(cfg=cfg)):
            p = R.plan(self.desk, self.EXTERNE, True)                                      # un modèle local choisi relit à sa place
        self.assertEqual((p['relire'], p['lecteur'].cfg['model']), (True, 'qwen3.5:9b'))
        self.assertFalse(R.plan(self.desk, self.EXTERNE, True)['relire'])                  # Ollama fermé : personne ne relit, rien ne sort
        self.assertIs(R.plan(self.desk, self.LOCAL, True)['lecteur'], self.LOCAL)          # l'IA locale qui rédige relit à la place du modèle absent
        self.desk.c['ollama'] = {'url': 'https://ia.test', 'provider_type': 'openai'}
        self.assertFalse(R.plan(self.desk, self.EXTERNE, True)['relire'])

    def test_rapide_n_appelle_aucune_ia(self):
        class Interdite:
            cfg = {}

            def complete(self, *a, **k):
                raise AssertionError('appel interdit')
        i = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        try:
            with patch('agent.reformule132.variantes', side_effect=AssertionError('reformulation interdite')), patch('agent.recherche5695.pieces_ecartees', return_value=set()):
                p = R.plan(self.desk, Interdite(), True, 'rapide')
                gardes, _ = S._reunis(self.desk, i, MID, 'Quel est le loyer ?', Interdite(), None, False, None, 10, None, None, None, relire=p)
            self.assertTrue(gardes)
        finally:
            i.db.close()


class Laboratoire(Socle):
    def setUp(self):
        super().setUp()
        self.desk.db.execute('CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,kind TEXT,args TEXT,status TEXT,result TEXT)')
        self.noms = {MID: 'Démo'}

        def enqueue(kind, args=None, priority=None):
            self.desk.db.execute("INSERT INTO jobs(kind,args,status) VALUES(?,?,'pending')", (kind, json.dumps(args)))
        self.desk.enqueue = enqueue
        for p in (patch('agent.pieces131.autorises', lambda d, o: self.noms), patch.object(S, 'pieces_ecartees', return_value={'/Dossiers/DEMO/p2.txt'})):
            p.start()
            self.addCleanup(p.stop)

    def essayer(self, ia, mode='fiable', attendue=''):
        L.lancer(self.desk, 'claire', 'avocat', MID, 'Quel est le loyer mensuel ?', mode, attendue)
        args = json.loads(self.desk.db.execute('SELECT args FROM jobs ORDER BY id DESC').fetchone()[0])
        with patch('agent.model.routed_config', return_value={}), patch('agent.model.Model', return_value=ia), patch('agent.reformule132.variantes', return_value=['loyer dû au bailleur']):
            r = L.job(self.desk, args)
        self.desk.db.execute("UPDATE jobs SET status='done',result=?", (json.dumps(r),))
        return r, L.html(self.desk, 'claire', '', L.dernier(self.desk, 'claire'))

    def test_essai_complet(self):
        class Lit:
            cfg = {}

            def complete(self, messages, **k):
                forme = k.get('json_schema', {}).get('properties', {})
                if 'elements' in forme:
                    return json.dumps({'elements': [{'phrase': 'Le loyer est payable <chaque> mois', 'pieces': [2]}]})
                return json.dumps({'numeros': [2, 1], 'manque': ['un avenant qui change le loyer']})
        r, html = self.essayer(Lit(), attendue='p1')
        self.assertEqual({p['document'] for p in r['passages']}, {'/Dossiers/DEMO/p0.txt', '/Dossiers/DEMO/p1.txt'})     # la pièce retirée ne revient pas
        self.assertEqual((r['elements'], r['attendue'][0][:2]), (['Le loyer est payable <chaque> mois'], ('p1.txt', 'devant')))
        self.assertTrue(r['relire'] and r['tours'] and r['temps']['total'] >= 0)
        for attendu in ('Passages trouvés', 'Avant relecture', 'Recherches ajoutées', 'loyer dû au bailleur', '&lt;chaque&gt;', 'Ce qui manque peut-être', 'vue=pages133', 'Temps'):
            self.assertIn(attendu, html)
        self.assertNotIn('data-labo134="attente"', html)

    def test_diagnostic_des_echecs(self):
        class Muette:
            cfg = {}

            def complete(self, *a, **k):
                raise Stop('moteur_ollama_injoignable')
        r, html = self.essayer(Muette(), attendue='p2')
        self.assertEqual(r['attendue'], [('p2.txt', 'retiree', 0)])
        self.assertIn('L’IA locale n’a pas répondu', html)
        self.assertIn('Vous avez retiré cette pièce', html)
        with patch('agent.etatdoc56117.etats_dossier', return_value={'/x/Avenant.pdf': {}}):
            self.assertEqual(self.essayer(Muette(), attendue='avenant')[0]['attendue'], [('Avenant.pdf', 'lecture', 0)])
            self.assertEqual(self.essayer(Muette(), attendue='constat')[0]['attendue'], [('constat', 'absente', 0)])
        with patch.object(Faux, 'embed', side_effect=Stop('moteur_ollama_injoignable')):
            self.assertIn('La recherche par le sens n’a pas répondu', self.essayer(Muette())[1])
        self.assertIn('Aucune pièce n’est dans l’index', L.constats({'index': [0, 0, 0], 'sens': True})[0])

    def test_droits_et_file(self):
        L.lancer(self.desk, 'claire', 'avocat', MID, 'Quel est le loyer ?', 'fiable')
        with self.assertRaisesRegex(Stop, 'essai_en_cours'):
            L.lancer(self.desk, 'claire', 'avocat', MID, 'Quel est le loyer ?', 'fiable')
        self.assertIn('data-labo134="attente"', L.html(self.desk, 'claire', '', L.dernier(self.desk, 'claire')))
        self.assertIsNone(L.dernier(self.desk, 'paul'))                                    # l'essai d'un autre ne se voit pas
        self.noms = {}
        self.assertIsNone(L.dernier(self.desk, 'claire'))                                  # dossier fermé depuis
        with self.assertRaisesRegex(Stop, 'question'):
            L.lancer(self.desk, 'paul', 'avocat', MID, 'Quel est le loyer ?', 'fiable')
        with self.assertRaisesRegex(Stop, 'acces_refuse'):
            L.job(self.desk, {'matter': MID, 'question': 'Quel est le loyer ?', 'owner': 'paul'})


class Pieces(Socle):
    """ALRE-3 : l'IA lit la liste des pièces ; AxiorHub cherche les éléments dans ces pièces et partout, sans rien perdre ni élargir les droits."""
    TEXTES = {'Bail.txt': 'Le loyer annuel est fixé à 24 000 euros.', 'Avenant.txt': 'Le loyer est porté à 26 000 euros.', 'Note.txt': 'Compte rendu de la réunion.',
              'Retiree.txt': 'Le loyer secret, pièce retirée.'}

    def setUp(self):
        super().setUp()
        self.i = DocumentIndex(self.desk.c['state_dir'], rag=self.desk.c['rag'])
        self.addCleanup(self.i.db.close)
        self.i.db.execute('DELETE FROM knowledge_chunks')
        for nom, texte in self.TEXTES.items():
            self.i.put_source({'id': MID, 'path': '/D', 'name': 'Demo'}, '/D/' + nom, texte, 'v1', '2026-01-01', 'document', {})
        self.i.db.commit()
        while self.i.ensure_embeddings(MID)['pending']:
            pass
        self.gardes = [(self.i.db.execute("SELECT * FROM knowledge_chunks WHERE path='/D/Note.txt'").fetchone(), 1.0, 'index')]

    def reunir(self, reponse, question='Quel est le loyer actuel ?', **options):
        vus = []

        class Lit:
            def complete(self, messages, **k):
                vus.append(messages[1]['content'])
                if isinstance(reponse, Exception):
                    raise reponse
                return reponse(messages[1]['content']) if callable(reponse) else reponse
        gardes, phrases = P.reunir(self.i, MID, Lit(), question, self.gardes, **options)
        return [g[0][2].rsplit('/', 1)[-1] for g in gardes], phrases, vus

    def choisir(self, nom):
        return lambda texte: json.dumps({'elements': [{'phrase': 'Le loyer est porté à', 'pieces': [int(re.search(r'(\d+)\. ' + nom, texte).group(1)), 99]}]})

    def test_la_piece_choisie_arrive_en_tete_sans_retirer_les_autres(self):
        noms, phrases, vus = self.reunir(self.choisir('Avenant.txt'), ecartees={'/D/Retiree.txt'})
        self.assertEqual((noms[:2], sorted(noms), phrases), (['Note.txt', 'Avenant.txt'], ['Avenant.txt', 'Bail.txt', 'Note.txt'], ['Le loyer est porté à']))
        self.assertIn('Bail.txt : Le loyer annuel', vus[0])
        self.assertNotIn('Retiree', vus[0])                         # une pièce retirée n'est ni montrée à l'IA, ni rendue

    def test_panne_ou_reponse_illisible(self):
        for reponse in ('', '[]', '{"elements": [{"phrase": "un"}]}', '{"elements": [3]}', Stop('moteur_ollama_injoignable')):
            self.assertEqual(self.reunir(reponse)[:2], (['Note.txt'], []), reponse)
        with patch('agent.references56108.controle', return_value=True), self.assertRaises(Stop):
            self.reunir(Stop('annule'))
        self.assertEqual(self.reunir('x', 'Facture F-2026-0042')[2], [])      # une référence exacte se cherche telle quelle
        with patch.object(P, '_vecteurs', return_value=[]):
            self.assertEqual(self.reunir('x')[2], [])                   # moteur de recherche muet : l'IA n'est pas dérangée

    def test_dossier_trop_grand(self):
        with patch.object(P, 'LISTEES', 2):
            self.assertEqual(self.reunir('{}')[2][0].count(' : '), 3)   # deux pièces et la question
        u = P.Unites(self.i, MID)
        self.assertEqual(P.montrees(u, u.notes([1.0] * 8)), list(u.pieces))

        class Etroite:
            vus = []

            def complete(self, messages, **k):
                self.vus.append(messages[1]['content'].count('. p'))
                if self.vus[-1] > 30:
                    raise Stop('contexte_ia_insuffisant')
                return '{"elements": [{"phrase": "une phrase à chercher", "pieces": [1]}]}'
        u.pieces = {'s%d' % n: ('/D/p%d.txt' % n, 'début') for n in range(100)}
        self.assertEqual((P.elements(Etroite(), 'q', u, u.pieces), Etroite.vus), ([('une phrase à chercher', ['s0'])], [100, 50, 25]))

    def test_melange_sans_repeter(self):
        def fenetre(a, b):
            return (MID, 'bail', '/D/bail', 'v', '', 'document', 0, 'x' * (b - a), json.dumps({'fenetre133': [a, b]}), ''), .5, 'fenetre'
        f, g, h = fenetre(0, 1000), fenetre(300, 1300), fenetre(900, 1900)
        self.assertEqual(P.melanger([[f], [g, h], []]), [f, h])


def passage(nom, fenetre=''):
    return ((MID, nom, '/D/' + nom, 'v', '', 'document', 0, fenetre or nom, '{}', ''), 0.5, 'fenetre' if fenetre else 'fragment')


class IA:
    """Rend, à chaque tour, la réponse prévue : (pièces choisies par leur nom, ce qui manque)."""
    def __init__(self, *tours):
        self.tours, self.vus = list(tours), []

    def complete(self, messages, **k):
        texte = messages[1]['content']
        self.vus.append(texte)
        choix, manque = self.tours.pop(0)
        rang = {n: int(i) for i, n in re.findall(r'\[(\d+)\] (\S+)', texte)}
        return json.dumps({'numeros': [rang[c] for c in choix], 'manque': manque})


class Tours(unittest.TestCase):
    def conduire(self, ia, base=('bail', 'lettre', 'note'), ailleurs=None, **options):
        self.cherches = []

        def chercher(phrase):
            self.cherches.append(phrase)
            return [passage(n) for n in (ailleurs or {}).get(phrase, ())]
        classes, bilan = A.conduire(ia, 'Quel loyer ?', [passage(n) for n in base], chercher, lambda g: (g[0][1], None, g[0][7]), **options)
        return [g[0][1] for g in classes], bilan

    def test_ce_qui_manque_est_cherche_puis_ajoute(self):
        ia = IA((['note'], ['le loyer est porté à']), (['avenant', 'note'], []))
        ordre, bilan = self.conduire(ia, ailleurs={'le loyer est porté à': ['bail', 'avenant']})
        self.assertEqual((ordre, bilan), (['avenant', 'note', 'bail', 'lettre'], {'tours': 2, 'manque': [], 'ajoutes': 1, 'cherches': ['le loyer est porté à']}))
        self.assertNotIn('bail', ia.vus[1].split('avenant')[-1])          # un passage déjà lu n'est pas relu

    def test_trois_tours_au_plus_et_le_manque_est_dit(self):
        suite = {'phrase de tour %d' % n: ['p%d' % n] for n in range(6)}
        ia = IA((['bail'], ['phrase de tour 0']), (['bail', 'p0'], ['phrase de tour 1']), (['bail', 'p0', 'p1'], ['phrase de tour 2']))
        ordre, bilan = self.conduire(ia, ailleurs=suite)
        self.assertEqual((ordre[:3], bilan), (['bail', 'p0', 'p1'], {'tours': 3, 'manque': ['phrase de tour 2'], 'ajoutes': 2, 'cherches': ['phrase de tour 0', 'phrase de tour 1']}))

    def test_un_tour_sans_apport_arrete(self):
        ia = IA((['bail'], ['une phrase introuvable']))
        ordre, bilan = self.conduire(ia)
        self.assertEqual((ordre, bilan['tours'], bilan['manque']), (['bail', 'lettre', 'note'], 1, ['une phrase introuvable']))
        ia = IA((['bail'], ['une phrase inutile']), (['bail'], ['encore une autre phrase']))
        ordre, bilan = self.conduire(ia, ailleurs={'une phrase inutile': ['hors-sujet']})
        self.assertEqual((ordre, len(self.cherches)), (['bail', 'lettre', 'note'], 1))

    def test_un_tour_ne_perd_rien(self):
        ia = IA((['note', 'bail'], ['le loyer est porté à']), (['avenant'], []))
        self.assertEqual(self.conduire(ia, ailleurs={'le loyer est porté à': ['avenant']})[0], ['avenant', 'note', 'bail', 'lettre'])

    def test_un_seul_tour_ou_pas_d_ia(self):
        self.assertEqual(self.conduire(None)[1]['tours'], 0)
        ia = IA((['note'], ['jamais demandé ici']))
        self.assertEqual((self.conduire(ia, tours=1)[0], self.cherches), (['note', 'bail', 'lettre'], []))
        self.assertNotIn('manque', ia.vus[0])

        class Muette:
            def complete(self, *a, **k):
                raise Stop('moteur_ollama_injoignable')
        self.assertEqual(self.conduire(Muette()), (['bail', 'lettre', 'note'], {'tours': 0, 'manque': [], 'ajoutes': 0, 'cherches': []}))


if __name__ == '__main__':
    unittest.main()

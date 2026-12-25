"""5.6.133 (lot DIF) : anciennes versions gardées, écran « Voir les changements », décisions ligne par ligne. Données fictives."""
import re
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import index as I, versions133 as V
from agent.common import Stop
from agent.index import DocumentIndex

MID = 'DOS-001'
CHEMIN = '/Dossiers/DEMO/Contrat.txt'
A = 'Article 1. Le contrat couvre les locaux de Villeneuve.\n\nArticle 2. La garantie est de 100 000 € par sinistre.\n\nArticle 3. L’assuré déclare tout sinistre dans un délai de cinq jours.'
B = 'Article 3. L’assuré déclare tout sinistre dans un délai de cinq jours.\n\nArticle 2. La garantie est de 50 000 € par année.\n\nArticle 1. Le contrat couvre les locaux de Villeneuve.'


class Dav:
    def __init__(self, page=False):
        self.f = {}
        if page:
            self.inventory_page = lambda path, cursor, budget: (self.inventory(path), None, True)

    def poser(self, path, texte, etag, jour):
        self.f[path] = (texte, etag, '2026-%s-01' % jour)

    def inventory(self, path):
        return [{'path': p, 'etag': v[1], 'modified': v[2], 'size': 1} for p, v in self.f.items()]

    def download(self, item):
        t = self.f[item['path']][0]
        if t is None:
            raise Stop('pdf_illisible')
        return t


class Desk:
    def __init__(self, dossier):
        self.c = {'state_dir': dossier, 'rag': {'enabled': False}}
        self.db = sqlite3.connect(':memory:')
        self.db.row_factory = sqlite3.Row
        self.traces, self.reglages = [], {}

    def audit(self, action, data):
        self.traces.append((action, data))

    def settings(self, cle, defaut=None):
        return self.reglages.get(cle, defaut)


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.desk = Desk(d.name)
        self.addCleanup(self.desk.db.close)
        self.noms = {MID: 'Dossier fictif'}
        self.ecartees = set()
        for cible, val in (('agent.pieces131.autorises', lambda desk, owner: dict(self.noms)), ('agent.recherche5695.pieces_ecartees', lambda desk, mid: set(self.ecartees)),
                           ('agent.index.extract', lambda octets, path, longs=None: octets)):
            p = patch(cible, val)
            p.start()
            self.addCleanup(p.stop)

    def lire(self, *etapes, page=False):
        dav = Dav(page)
        for etape in etapes:
            dav.f = {}
            for p, t, e, j in etape:
                dav.poser(p, t, e, j)
            i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
            try:
                (i.sync_page if page else i.sync)(dav, {'id': MID, 'path': '/Dossiers/DEMO', 'name': 'Demo'}, {})
            finally:
                i.db.close()

    def gardees(self):
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        try:
            return i.db.execute('SELECT path,etag,text FROM versions133 ORDER BY remplacee_le').fetchall()
        finally:
            i.db.close()

    def deux(self):
        self.lire([(CHEMIN, A, 'v1', '03')], [(CHEMIN, B, 'v2', '06')])

    def ecran(self, **k):
        return V.page(self.desk, 'cabinet', '', 'csrf', dict(affaire=MID, **k))


class Conservation(Base):
    def test_ancien_texte_garde_dans_les_deux_modes_de_lecture(self):
        for page in (False, True):
            self.lire([(CHEMIN, A, 'v1', '03')], [(CHEMIN, B, 'v2-%s' % page, '06')], page=page)
            self.assertEqual([tuple(x) for x in self.gardees()][-1][2], A)

    def test_meme_contenu_non_garde_et_lecture_impossible_gardee(self):
        self.lire([(CHEMIN, A, 'v1', '03')], [(CHEMIN, A, 'v2', '04')])
        self.assertEqual(self.gardees(), [])
        self.lire([(CHEMIN, None, 'v3', '05')])
        self.assertEqual(len(self.gardees()), 1)

    def test_cinq_versions_au_plus_et_piece_retiree_oubliee(self):
        self.lire(*[[(CHEMIN, A + ' Avenant %d.' % n, 'v%d' % n, '03')] for n in range(9)])
        self.assertEqual([x[1] for x in self.gardees()], ['v3', 'v4', 'v5', 'v6', 'v7'])
        self.lire([('/Dossiers/DEMO/Autre.txt', 'Autre pièce du dossier.', 'v1', '03')])
        self.assertEqual(self.gardees(), [])


class Ecran(Base):
    def test_liste_puis_changements_importants_d_abord(self):
        self.deux()
        statut, html = self.ecran()
        self.assertIn('Contrat.txt', html)
        self.assertIn('document=%2FDossiers%2FDEMO%2FContrat.txt', html)
        statut, html = self.ecran(document=CHEMIN)
        self.assertEqual(statut, '200 OK')
        self.assertIn('01/03/2026', html)
        self.assertIn('01/06/2026', html)
        premier = html[html.index('À vérifier d’abord'):html.index('Ce que l’ancien passage fondait')]
        self.assertEqual(premier.count('<article'), 1)
        self.assertIn('Montant', premier)
        self.assertIn('<del>', premier)
        self.assertIn('<ins>', premier)
        self.assertIn('Déplacé', html.split('Autres écarts de rédaction')[1])

    def test_autre_piece_meme_contenu_et_entrees_refusees(self):
        self.lire([(CHEMIN, A, 'v1', '03'), ('/Dossiers/DEMO/Contrat v2.txt', B, 'v1', '06'), ('/Dossiers/DEMO/Copie.txt', A.replace('\n\n', '\n'), 'v1', '06')])
        self.assertIn('<ins>50\xa0000 </ins>', self.ecran(document='/Dossiers/DEMO/Contrat v2.txt', autre=CHEMIN)[1])
        self.assertIn('Même contenu.', self.ecran(document='/Dossiers/DEMO/Copie.txt', autre=CHEMIN)[1])
        self.assertTrue(self.ecran(document=CHEMIN)[0].startswith('422'))             # aucune ancienne version
        self.assertTrue(self.ecran(document='/Autre/x.txt')[0].startswith('422'))
        self.ecartees = {CHEMIN}
        self.assertTrue(self.ecran(document='/Dossiers/DEMO/Contrat v2.txt', autre=CHEMIN)[0].startswith('422'))
        self.assertNotIn('>Contrat.txt<', self.ecran()[1])
        self.noms = {}
        self.assertTrue(self.ecran()[0].startswith('422'))

    def test_texte_de_piece_echappe(self):
        self.lire([(CHEMIN, 'Le prix est de 10 euros <script>x</script> pour le lot.', 'v1', '03')], [(CHEMIN, 'Le prix est de 20 euros <script>x</script> pour le lot.', 'v2', '06')])
        self.assertNotIn('<script>', self.ecran(document=CHEMIN)[1])


class Suites(Base):
    def setUp(self):
        super().setUp()
        from agent import assertions5689 as As
        self.As = As
        self.desk.db.executescript(As.SCHEMA)
        for nom in ('ensure_schema', 'acces', 'indexer', '_cabinet'):
            p = patch.object(As, nom, lambda *a, **k: 'cab')
            p.start()
            self.addCleanup(p.stop)
        self.desk.db.execute("INSERT INTO source_versions5689(version_id,cabinet_id,matter,source_id,path,sha256,importe_le) VALUES('ver1','cab',?,'src1',?,'h','2026-03-01')", (MID, CHEMIN))
        for ident, texte, statut in (('f1', 'La garantie est de 100 000 € par sinistre.', 'validated'), ('f2', 'Le contrat couvre les locaux de Villeneuve.', 'validated'),
                                     ('f3', 'La garantie est de 100 000 € par sinistre.', 'rejected')):
            self.desk.db.execute("INSERT INTO case_assertions5689(id,cabinet_id,matter,kind,statement,asserted_by,status,source_id,version_id,passage,created,updated) VALUES(?,'cab',?,'fact',?,'Assureur',?,'src1','ver1',?,'2026','2026')",
                                 (ident, MID, texte, statut, texte))
        self.desk.db.commit()
        self.deux()

    def comparaison(self):
        return V.comparer(self.desk, 'cabinet', MID, CHEMIN)

    def test_seul_le_fait_touche_est_montre(self):
        x = V.suites(self.desk, 'cabinet', MID, self.comparaison())
        self.assertEqual([y['objet'] for y in x], ['f1'])      # le passage déplacé et le fait rejeté ne remontent pas
        self.assertIn('Préparer une correction', self.ecran(document=CHEMIN)[1])

    def test_sans_incidence_et_plus_tard_gardes(self):
        r = self.comparaison()
        ident = V.suites(self.desk, 'cabinet', MID, r)[0]['id']
        self.assertIn('Décision enregistrée.', self.ecran(document=CHEMIN, suite=ident, choix='plus_tard')[1])
        self.assertEqual(V.suites(self.desk, 'cabinet', MID, r)[0]['decision'], 'plus_tard')
        html = self.ecran(document=CHEMIN, suite=ident, choix='sans_incidence')[1]
        self.assertNotIn('>Préparer une correction<', html)
        self.assertEqual(len(self.desk.traces), 2)
        self.assertTrue(self.ecran(document=CHEMIN, suite='faux', choix='plus_tard')[0].startswith('422'))
        self.assertTrue(self.ecran(document=CHEMIN, suite=ident, choix='effacer')[0].startswith('422'))

    def test_correction_proposee_ancien_fait_intact(self):
        r = self.comparaison()
        ident = V.suites(self.desk, 'cabinet', MID, r)[0]['id']
        appels = []
        with patch.object(self.As, 'ajouter', lambda desk, mid, data, acteur, role: appels.append(data)):
            for _ in range(2):      # un double clic ne crée pas deux propositions
                V.decider(self.desk, 'cabinet', MID, r, ident, 'correction')
        self.assertEqual(len(appels), 1)
        self.assertIn('50 000 € par année', appels[0]['statement'])
        self.assertEqual(self.desk.db.execute("SELECT status,revision FROM case_assertions5689 WHERE id='f1'").fetchone()[:], ('validated', 1))

    def test_une_nouvelle_version_rouvre_la_question(self):
        ident = V.suites(self.desk, 'cabinet', MID, self.comparaison())[0]['id']
        V.decider(self.desk, 'cabinet', MID, self.comparaison(), ident, 'sans_incidence')
        self.lire([(CHEMIN, B.replace('50 000', '40 000'), 'v3', '07')])
        cle = V.empreinte(A)
        r = V.comparer(self.desk, 'cabinet', MID, CHEMIN, cle)
        self.assertEqual(V.suites(self.desk, 'cabinet', MID, r)[0]['decision'], '')


if __name__ == '__main__':
    unittest.main()

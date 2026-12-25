"""5.6.133 (IDX-05) : pause, reprise, estimation et dernière page lue de la mise à jour de l'index. Données fictives."""
import types
from unittest.mock import patch

from agent import index133 as X, passages133
from agent.common import Stop
from agent.index import DocumentIndex
import test_v56133_versions as V

MID = V.MID
TEXTE = '[Page 1]\nLe bail est conclu pour neuf ans.\n[Page 2]\nLe dépôt de garantie est de 3 000 €.\n'


class Index(V.Base):
    def setUp(self):
        super().setUp()
        self.reglages, self.file = {}, []
        self.desk.settings = lambda k, d=None: self.reglages.get(k, d)
        self.desk.setting = self.reglages.__setitem__
        self.desk.enqueue = lambda kind, args=None, priority=None: self.file.append((kind, args))

    def passe(self, dav, arret=None):
        i = DocumentIndex(self.desk.c['state_dir'], rag={'enabled': False})
        try:
            i.sync_page(dav, {'id': MID, 'path': '/Dossiers/DEMO', 'name': 'Demo'}, {}, arret=arret)
            return i.last_page_state, [r[0] for r in i.db.execute('SELECT path FROM docs ORDER BY path')]
        finally:
            i.db.close()

    def test_pause_entre_deux_pieces_puis_reprise(self):
        dav = V.Dav(page=True)
        for n in range(3):
            dav.poser('/Dossiers/DEMO/p%d.txt' % n, TEXTE, 'v1', '01')
        coups = []
        etat, lus = self.passe(dav, lambda: coups.append(1) or len(coups) > 1)
        self.assertEqual((etat['complete'], len(lus)), (False, 1))        # arrêt après la première pièce, aucune pièce retirée
        etat, lus = self.passe(dav)
        self.assertEqual((etat['complete'], len(lus)), (True, 3))

    def test_basculer_droits_et_reprise(self):
        X.basculer(self.desk, 'claire', MID, True)
        self.assertTrue(X.en_pause(self.desk, MID))
        self.assertEqual(self.file, [])
        X.basculer(self.desk, 'claire', MID, False)
        self.assertFalse(X.en_pause(self.desk, MID))
        self.assertEqual(self.file, [('index', {'matter': MID})])
        with self.assertRaises(Stop):
            X.basculer(self.desk, 'claire', 'AUTRE', True)

    def test_travail_suspendu_ne_lit_rien(self):
        from agent.desk import Desk
        self.reglages[X.PAUSE + MID] = True
        faux = types.SimpleNamespace(c=self.desk.c, settings=self.desk.settings)
        with patch('agent.desk.load_matters', return_value=[{'id': MID}]), patch('agent.desk.DAV', side_effect=AssertionError('Nextcloud ouvert')):
            self.assertEqual(self.executer(Desk, faux), {'suspendu': True})

    def executer(self, Desk, faux):
        nom = next(n for n, f in vars(Desk).items() if callable(f) and getattr(f, '__code__', None) and 'index133' in f.__code__.co_names + f.__code__.co_varnames + f.__code__.co_cellvars)
        return getattr(Desk, nom)(faux, 'index', {'matter': MID})

    def test_etat_derniere_page_et_estimation(self):
        dav = V.Dav(page=True)
        dav.poser('/Dossiers/DEMO/Bail.txt', TEXTE, 'v1', '01')
        self.passe(dav)
        r = X.etat(self.desk, MID)
        self.assertEqual((r['derniere'], r['secondes'], r['pause']), (('Bail.txt', 2), None, False))
        self.assertEqual(r['passages'][0], r['passages'][1])
        X.noter(self.desk, 10, 5)
        self.assertNotIn(X.DEBIT, self.reglages)          # mesure trop courte
        X.noter(self.desk, 100, 10)
        self.assertEqual(self.reglages[X.DEBIT], 10)
        with patch.object(DocumentIndex, '_semantique', return_value=True), patch.object(DocumentIndex, 'modele_embeddings', return_value='m'), \
                patch.object(passages133, 'avancement', return_value=(0, 1)):
            r = X.etat(self.desk, MID)
        self.assertEqual((r['passages'][0], r['longues']), (0, (0, 1)))
        self.assertEqual(r['secondes'], round(r['passages'][1] / 10))

    def test_panneau(self):
        from html import escape
        from agent.atelier129 import bouton, hidden
        rendu = X.panneau(self.desk, MID, '/x', 'jeton', lambda x: escape(str(x)), bouton, hidden)
        self.assertIn('suspendre_index', rendu)
        self.reglages[X.PAUSE + MID] = True
        rendu = X.panneau(self.desk, MID, '/x', 'jeton', lambda x: escape(str(x)), bouton, hidden)
        self.assertIn('reprendre_index', rendu)
        self.assertIn('une pièce récente peut manquer', rendu)


if __name__ == '__main__':
    import unittest
    unittest.main()

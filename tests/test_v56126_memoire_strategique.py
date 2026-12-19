"""5.6.126 (lot MS) : mémoire stratégique du cabinet — confrère adverse, juridiction et chambre, tirés des seuls dossiers lisibles.

Recette : trois dossiers fictifs avec le même confrère adverse (dont un réservé), écritures reçues et analysées, audiences d'une même
chambre ; aucun texte d'une analyse n'apparaît (genres et comptes seulement) ; le dossier réservé n'est ni compté ni lié.
"""
from datetime import datetime, timezone
import json
import sqlite3
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from agent import memoire_strategique56126 as MS
from agent.acces5697 import Acteur


def ts(j):
    return int(datetime.fromisoformat(j).replace(tzinfo=timezone.utc).timestamp())


class Memoire(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(':memory:')
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        db.executescript("""
            CREATE TABLE dossiers5697(id TEXT, titre TEXT, statut TEXT);
            CREATE TABLE dossier_parties5697(dossier_id TEXT, nom TEXT, role TEXT);
            CREATE TABLE delta56100_events(dossier TEXT, created INTEGER, etat TEXT);
            CREATE TABLE delta56100_resultats(dossier TEXT, etat TEXT, points TEXT);
            CREATE TABLE audiences5688(matter TEXT, juridiction TEXT, chambre TEXT, starts TEXT);""")
        for i, t in (('D1', 'Dossier courant'), ('D2', 'Litige fournisseur'), ('D3', 'Dossier réservé')):
            db.execute('INSERT INTO dossiers5697 VALUES(?,?,?)', (i, t, 'actif'))
            db.execute("INSERT INTO dossier_parties5697 VALUES(?,?,'conseil_adverse')", (i, 'Maître Confrère Fictif' if i != 'D2' else 'MAITRE CONFRERE FICTIF'))
        for j in ('2026-01-10', '2026-03-11'):
            db.execute("INSERT INTO delta56100_events VALUES('D2',?,'a_relire')", (ts(j),))
        db.execute("INSERT INTO delta56100_events VALUES('D3',?,'a_relire')", (ts('2026-02-01'),))
        db.execute("INSERT INTO delta56100_resultats VALUES('D2','retenu',?)", (json.dumps([{'type': 'contradiction', 'texte': 'SECRET du client D2'},
                                                                                              {'type': 'piece_manquante', 'texte': 'autre secret'}]),))
        for m, j in (('D1', '2026-12-01'), ('D2', '2026-01-15'), ('D2', '2026-04-15'), ('D3', '2026-02-01')):
            db.execute("INSERT INTO audiences5688 VALUES(?,'Tribunal de commerce fictif','2e chambre',?)", (m, j))
        db.commit()
        self.d = SimpleNamespace(db=db)
        self.acteur = Acteur('avocat1', 'avocat')

    def lire(self):
        return patch('agent.acces5697.peut_lire_dossier', side_effect=lambda _d, _a, m: m != 'D3')

    def test_confrere(self):
        with self.lire():
            c = MS.par_confrere(self.d, self.acteur, 'Maître Confrère Fictif', sauf='D1')
        self.assertEqual([x['id'] for x in c['dossiers']], ['D2'])          # nom comparé après pliage ; D3 réservé exclu
        self.assertEqual(c['ecritures'], 2)
        self.assertEqual(c['intervalle_jours'], 60)
        self.assertEqual(c['genres'], {'contradiction': 1, 'piece_manquante': 1})

    def test_juridiction(self):
        with self.lire():
            s = MS.par_juridiction(self.d, self.acteur, 'Tribunal de commerce fictif', '2e chambre')
        self.assertEqual((s['dossiers'], s['audiences'], s['renvois'], s['intervalle_jours']), (2, 3, 1, 90))

    def test_aucun_fait_d_un_autre_dossier(self):
        with self.lire():
            html = MS.section_html(self.d, '/p', self.acteur, 'D1')
        self.assertIn('Ce que le cabinet sait déjà', html)
        self.assertIn('Litige fournisseur', html)
        self.assertNotIn('SECRET', html)
        self.assertNotIn('Dossier réservé', html)
        self.assertIn('non structurées', html)


if __name__ == '__main__':
    unittest.main()

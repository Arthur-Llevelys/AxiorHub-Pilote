"""5.6.135 : temps restant estimé d'un travail de l'IA."""
import json
import tempfile
import unittest
from pathlib import Path

from agent import duree135 as D


class Horloge:
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t


def cours(debut=0, etape='', depuis=0, prevu=None):
    return {'cle': 'k', 'debut': debut, 'prevu': prevu, 'etape': etape, 'depuis': depuis, 'faites': {}}


PASSEES = [{'total': 600, 'etapes': {'lecture': 60, 'pieges': 120, 'redaction': 300, 'controle': 120}}] * 3


class Estimation(unittest.TestCase):
    def test_premiere_fois_sans_duree_prevue_rien_n_est_annonce(self):
        r = D.estimer(cours(), [], 90)
        self.assertEqual((90, None, False, False), (r['passe'], r['reste'], r['depasse'], r['mesure']))

    def test_premiere_fois_la_duree_prevue_est_dite_non_mesuree(self):
        r = D.estimer(cours(prevu=480), [], 90)
        self.assertEqual((390, False), (r['reste'], r['mesure']))

    def test_les_durees_observees_l_emportent_sur_la_duree_prevue(self):
        r = D.estimer(cours(prevu=100), PASSEES, 100)
        self.assertEqual((500, True), (r['reste'], r['mesure']))

    def test_une_etape_longue_repousse_la_fin(self):
        # la lecture a pris 400 s au lieu de 60 : il reste la rédaction et les contrôles, pas « 100 secondes »
        r = D.estimer(cours(etape='redaction', depuis=500), PASSEES, 500)
        self.assertEqual((420, 3, 4), (r['reste'], r['rang'], r['sur']))

    def test_le_depassement_est_dit_jamais_un_temps_negatif(self):
        r = D.estimer(cours(etape='controle', depuis=500), PASSEES, 900)
        self.assertEqual((0, True), (r['reste'], r['depasse']))

    def test_un_travail_exceptionnel_ne_deplace_pas_la_mediane(self):
        self.assertEqual(600, D.estimer(cours(), [*PASSEES, {'total': 90000, 'etapes': {}}], 0)['reste'])

    def test_un_historique_abime_n_arrete_rien(self):
        self.assertIsNone(D.estimer(cours(), ['x', {'total': 'abc'}, None], 5)['reste'])


class Etat(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.etat, self.h = d.name, Horloge()

    def historique(self):
        return json.loads((Path(self.etat) / 'duree135' / 'historique.json').read_text(encoding='utf-8')) if (Path(self.etat) / 'duree135' / 'historique.json').exists() else {}


class Mesure(Etat):
    def test_un_travail_abouti_est_retenu_etape_par_etape(self):
        with D.compter(self.etat, 7, 'k', self.h):
            D.preciser('travail|muse', 300)
            D.etape('lecture')
            self.h.t += 10
            D.etape('redaction')
            self.h.t += 50
            D.etape('lecture')      # une reprise relit : l'étape annoncée ne recule pas
            self.assertTrue((Path(self.etat) / 'duree135' / 'travail-7.json').exists())
        self.assertEqual({'travail|muse': [{'total': 60.0, 'etapes': {'lecture': 10.0, 'redaction': 50.0}}]}, self.historique())
        self.assertFalse((Path(self.etat) / 'duree135' / 'travail-7.json').exists())

    def test_un_echec_et_une_reponse_sans_ia_ne_comptent_pas(self):
        with self.assertRaises(ValueError), D.compter(self.etat, 7, 'k', self.h):
            self.h.t += 60
            raise ValueError
        with D.compter(self.etat, 8, 'k', self.h):
            D.sans_mesure()
            self.h.t += 60
        self.assertEqual({}, self.historique())
        self.assertEqual([], [p.name for p in (Path(self.etat) / 'duree135').glob('travail-*')])

    def test_seules_les_dernieres_durees_sont_gardees(self):
        for i in range(D.GARDEES + 5):
            with D.compter(self.etat, i, 'k', self.h):
                self.h.t += 10 + i
        self.assertEqual((D.GARDEES, 10.0 + D.GARDEES + 4), (len(self.historique()['k']), self.historique()['k'][-1]['total']))

    def test_hors_d_un_travail_rien_ne_se_passe(self):
        D.etape('lecture'); D.preciser('x', 3); D.sans_mesure()
        self.assertEqual({}, self.historique())


class Affichage(unittest.TestCase):
    def setUp(self):
        import sqlite3
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.execute('CREATE TABLE jobs(id INTEGER PRIMARY KEY,kind TEXT,args TEXT,status TEXT)')
        self.desk = type('B', (), {'c': {'state_dir': d.name}, 'db': db})()

    def test_le_travail_de_fond_d_une_discussion(self):
        self.assertIsNone(D.du_fil(self.desk, 'f1'))
        self.desk.db.execute("INSERT INTO jobs VALUES(4,'travail133',?,'pending')", (json.dumps({'fil133': 'f1'}),))
        self.assertEqual({'etat': 'attente'}, D.du_fil(self.desk, 'f1'))
        self.assertIsNone(D.du_fil(self.desk, 'f2'))
        self.desk.db.execute("UPDATE jobs SET status='running'")
        self.assertIsNone(D.du_fil(self.desk, 'f1'))      # pas encore de chronomètre : rien d'inventé
        with D.compter(self.desk.c['state_dir'], 4, 'k'):
            self.assertEqual('en_cours', D.du_fil(self.desk, 'f1')['etat'])

    def test_la_cle_ne_contient_rien_du_dossier(self):
        self.desk.c['ollama'] = {'model': 'muse'}
        self.assertEqual('mission567|mail|muse', D.cle_travail(self.desk, {'kind': 'mission567'}, {'kind': 'mail', 'matter': 'Untel', 'question': 'secret'}))



class TravailComplet(Etat):
    def test_un_vrai_travail_annonce_ses_etapes(self):
        from agent import travail133 as T
        vues = []

        def appeler(systeme, utilisateur, schema):
            self.h.t += 5
            vues.append(D._local.compte.d['etape'])      # noqa: SLF001
            return '{}' if schema else 'Le constat date du 27 juin 2026.'
        with D.compter(self.etat, 3, 'k', self.h):
            D.etape('lecture')
            T.rediger(appeler, 'Rédige une note sur le constat.', [{'id': 'P1', 'titre': 'Constat', 'texte': 'Constat du 27 juin 2026.'}])
        self.assertIn('redaction', vues)
        self.assertEqual(['lecture', 'pieges', 'redaction', 'controle'], list(self.historique()['k'][0]['etapes']))


if __name__ == '__main__':
    unittest.main()

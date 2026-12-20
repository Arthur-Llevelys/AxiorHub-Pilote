"""5.6.127 (lot MC, point 6) : chronomètre des diligences sur les courriels.

Recette (faux serveur IMAP du classement 5.6.117, données fictives) : une mesure sur un courriel rattaché devient une diligence « mesurée »
du dossier, à valider ; deux mesures le même jour s'additionnent sur une seule diligence ; une diligence validée n'est jamais retouchée (la
mesure suivante en ouvre une autre) ; un envoi répété n'est compté qu'une fois ; un courriel sans dossier attend « à rattacher » puis
rejoint le dossier choisi, ou est écarté ; mesures hors bornes refusées ; réglages par personne (automatique désactivé par défaut).
"""
import unittest
from unittest.mock import patch

from agent import chrono_diligences56127 as C
from agent.common import Stop
from test_v56117_classement import Base, ADMIN

AV = ('maitre', 'avocat')


class Chrono(Base):
    def setUp(self):
        super().setUp()
        from agent import gestion56109
        gestion56109.ensure_schema(self.desk)
        for cible in ('agent.gestion56109._droit', 'agent.gestion56109._dossier'):
            p = patch(cible, side_effect=(lambda desk, acteur, x=None: x) if cible.endswith('_dossier') else (lambda *a, **k: True))
            p.start()
            self.addCleanup(p.stop)

    def mesure(self, cle, secondes=125, courriel='correspondant', acteur=AV):
        return C.mesurer(self.desk, acteur, {'uid': self.u[courriel], 'dossier': '', 'uidvalidity': self.validite, 'secondes': secondes, 'cle': cle})

    def diligences(self):
        return [dict(r) for r in self.desk.db.execute('SELECT id, matter, minutes, origine_duree, statut, libelle FROM prefact_diligences56109 ORDER BY cree_le')]

    def test_inscription_et_cumul(self):
        with patch('agent.dossiers5697.dossier_du_message', return_value='DOS-001'):
            r = self.mesure('ch127-essai-0001', 125)
            self.assertEqual((r['etat'], r['minutes']), ('inscrite', 3))
            self.mesure('ch127-essai-0002', 60)
            self.assertTrue(self.mesure('ch127-essai-0002', 60)['deja'])          # même clé : comptée une fois
        d = self.diligences()
        self.assertEqual(len(d), 1)
        self.assertEqual((d[0]['matter'], d[0]['minutes'], d[0]['origine_duree']), ('DOS-001', 4, 'mesuree'))
        self.assertTrue(d[0]['libelle'].startswith('Lecture et réponse au courriel de Durand'))
        self.assertNotIn(d[0]['statut'], ('valide',))                             # jamais validée d'office
        self.desk.db.execute("UPDATE prefact_diligences56109 SET statut='valide'")
        self.desk.db.commit()
        with patch('agent.dossiers5697.dossier_du_message', return_value='DOS-001'):
            self.mesure('ch127-essai-0003', 30)
        d = self.diligences()
        self.assertEqual([x['minutes'] for x in d], [4, 1])                       # la validée est intacte, une nouvelle est ouverte

    def test_a_rattacher(self):
        with patch('agent.dossiers5697.dossier_du_message', return_value=''):
            r = self.mesure('ch127-essai-0010', 300, courriel='rien')
        self.assertEqual(r['etat'], 'a_rattacher')
        self.assertEqual(self.diligences(), [])
        attente = C.a_rattacher(self.desk, AV)
        self.assertEqual(len(attente), 1)
        self.assertEqual(C.a_rattacher(self.desk, ADMIN), [])                     # la liste est propre à chaque personne
        C.rattacher(self.desk, AV, attente[0]['id'], 'DOS-002')
        self.assertEqual([(x['matter'], x['minutes']) for x in self.diligences()], [('DOS-002', 5)])
        with self.assertRaises(Stop):
            C.rattacher(self.desk, AV, attente[0]['id'], 'DOS-002')               # déjà rattachée
        with patch('agent.dossiers5697.dossier_du_message', return_value=''):
            self.mesure('ch127-essai-0011', 60, courriel='rien')
        C.ecarter(self.desk, AV, C.a_rattacher(self.desk, AV)[0]['id'])
        self.assertEqual(C.a_rattacher(self.desk, AV), [])

    def test_refus_et_reglages(self):
        for secondes, cle in ((2, 'ch127-essai-0020'), (5 * 3600, 'ch127-essai-0021'), (60, 'x')):
            with self.assertRaises(Stop):
                self.mesure(cle, secondes)
        with self.assertRaises(Stop):
            self.mesure('ch127-essai-0022', 60, acteur=('ext', 'collaborateur_externe'))
        self.assertEqual(C.reglages(self.desk, 'maitre'), {'auto': False, 'inactivite_min': 5})
        C.regler(self.desk, AV, {'auto': 'on', 'inactivite_min': 10})
        self.assertEqual(C.reglages(self.desk, 'maitre'), {'auto': True, 'inactivite_min': 10})
        self.assertEqual(C.reglages(self.desk, 'cabinet'), {'auto': False, 'inactivite_min': 5})
        with self.assertRaises(Stop):
            C.regler(self.desk, AV, {'inactivite_min': 0})
        self.assertTrue(C.allowed('assistant', 'POST', 'm56127/chrono/mesure'))
        self.assertFalse(C.allowed('avocat', 'GET', 'm56127/chrono/mesure'))


if __name__ == '__main__':
    unittest.main()

"""5.6.127 (lot QF) : maturité des fonctions — qualification en conditions réelles.

Recette : les neuf fonctions du cahier sont « à qualifier » ; seul un administrateur enregistre un résultat ; « qualifiée » exige ce qui a
été réellement essayé, « retirée » un motif ; l'historique garde la décision précédente ; la section est lisible par tous, le formulaire
réservé à l'administrateur. Aucun essai n'est lancé, rien n'est configuré.
"""
import socket
import unittest
from unittest.mock import patch

from agent import qualification_reelle56127 as Q
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


class Qualification(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def test_registre_initial(self):
        r = Q.registre(self.d)
        self.assertEqual(set(r), {'onlyoffice', 'euro_office', 'bunker_legi', 'pilotage_ubuntu', 'pilotage_macos', 'polytalk', 'speakr', 'fonoster', 'exapp',
                                  'conduite', 'postgresql'})
        self.assertTrue(all(x['etat'] == 'a_qualifier' for x in r.values()))

    def test_enregistrement(self):
        with self.assertRaises(Stop):
            Q.enregistrer(self.d, ('maitre', 'avocat'), {'fonction': 'fonoster', 'etat': 'qualifiee', 'essaye': 'Appel réel sur la ligne du cabinet.'})
        with self.assertRaises(Stop):
            Q.enregistrer(self.d, ('admin', 'administrateur'), {'fonction': 'fonoster', 'etat': 'qualifiee', 'essaye': 'ok'})
        with self.assertRaises(Stop):
            Q.enregistrer(self.d, ('admin', 'administrateur'), {'fonction': 'inconnue', 'etat': 'qualifiee', 'essaye': 'x' * 20})
        Q.enregistrer(self.d, ('admin', 'administrateur'), {'fonction': 'fonoster', 'etat': 'qualifiee', 'essaye': 'Appel réel sur la ligne du cabinet.'})
        Q.enregistrer(self.d, ('admin', 'administrateur'), {'fonction': 'fonoster', 'etat': 'retiree', 'essaye': 'Ligne résiliée'})
        x = Q.registre(self.d)['fonoster']
        self.assertEqual((x['etat'], x['par'], x['essaye']), ('retiree', 'admin', 'Ligne résiliée'))
        self.assertEqual(x['historique'][-1]['etat'], 'qualifiee')

    def test_section_et_routes(self):
        self.assertIn('data-qf127', Q.section_html(self.d, '', 'administrateur'))
        avocat = Q.section_html(self.d, '', 'avocat')
        self.assertIn('Maturité des fonctions', avocat)
        self.assertNotIn('data-qf127 ', avocat)
        self.assertTrue(Q.allowed('administrateur', 'POST', 'm56127/qualification/enregistrer'))
        self.assertFalse(Q.allowed('avocat', 'POST', 'm56127/qualification/enregistrer'))


if __name__ == '__main__':
    unittest.main()

"""5.6.127 (lot MO) : les trois objectifs, mesurés sur des dossiers fictifs, jamais affirmés.

Recette : rien de mesuré → « Pas encore mesuré » partout (aucun chiffre inventé) ; deux dossiers fictifs, dont un pris en charge en une
instruction ; instructions comptées dans la file des travaux quand elles ne sont pas saisies ; décisions avec preuves ; gain de temps ; une
erreur critique écarte le résultat de l'objectif 3 ; saisies incohérentes refusées ; rôles ; mention des 50 cas.
"""
import socket
import unittest
from unittest.mock import patch

from agent import objectifs56127 as O
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

AV = ('maitre', 'avocat')


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


class Objectifs(unittest.TestCase):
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

    def test_rien_n_est_invente(self):
        b = O.bilan(self.d)
        self.assertEqual((b['o1'], b['o2'], b['o3']), (None, None, None))
        html = O.section_html(self.d, '', 'avocat')
        self.assertEqual(html.count('Pas encore mesuré'), 3)
        self.assertIn('50 cas', html)
        self.assertEqual(O.section_html(self.d, '', 'assistant'), '')

    def test_mesures_et_bilan(self):
        O.enregistrer(self.d, AV, {'dossier': 'Kit A', 'instructions': 1, 'decisions': 3, 'decisions_preuves': 3, 'minutes_actives': 60, 'minutes_reference': 100})
        O.enregistrer(self.d, AV, {'dossier': 'Kit B', 'instructions': 2, 'decisions': 2, 'decisions_preuves': 1, 'minutes_actives': 90, 'minutes_reference': 100})
        b = O.bilan(self.d)
        self.assertEqual(b['o1'], {'atteint': 1, 'sur': 2})
        self.assertEqual(b['o2'], {'atteint': 4, 'sur': 5})
        self.assertAlmostEqual(b['o3']['gain'], 0.25)
        self.assertTrue(b['o3']['atteint'])
        O.enregistrer(self.d, AV, {'dossier': 'Kit B', 'etape': 'conclusions', 'erreurs': 1, 'erreurs_critiques': 1})
        b = O.bilan(self.d)
        self.assertFalse(b['o3']['atteint'])                          # une erreur critique écarte le résultat
        self.assertIn('résultat écarté', O.section_html(self.d, '', 'avocat'))

    def test_instructions_comptees_dans_la_file(self):
        debut = '2000-01-01'
        for question in ('Première question fictive', 'Seconde question fictive'):   # deux demandes distinctes (une demande identique est fusionnée)
            self.d.enqueue('assistant_answer', {'matter': 'FICTIF-1', 'question': question}, priority=0, origin='user')
        self.d.enqueue('health', {'matter': 'FICTIF-1'}, priority=60, origin='automatic')
        self.d.db.execute("UPDATE jobs SET matter_ref='FICTIF-1' WHERE json_extract(args,'$.matter')='FICTIF-1'")
        self.d.db.commit()
        self.assertEqual(O.compter(self.d, 'FICTIF-1', debut), 2)
        O.enregistrer(self.d, AV, {'dossier': 'Kit C', 'matter': 'FICTIF-1', 'debut': debut})
        self.assertEqual(O.bilan(self.d)['lignes'][0]['instructions'], 2)

    def test_refus(self):
        for mauvais in ({'dossier': ''}, {'dossier': 'X', 'decisions': 1, 'decisions_preuves': 2}, {'dossier': 'X', 'erreurs': 0, 'erreurs_critiques': 1},
                        {'dossier': 'X', 'minutes_actives': -3}, {'dossier': 'X', 'instructions': 'beaucoup'}):
            with self.assertRaises(Stop):
                O.enregistrer(self.d, AV, mauvais)
        with self.assertRaises(Stop):
            O.enregistrer(self.d, ('a', 'assistant'), {'dossier': 'X'})
        self.assertTrue(O.allowed('avocat', 'POST', 'm56127/objectifs/enregistrer'))
        self.assertFalse(O.allowed('assistant', 'POST', 'm56127/objectifs/enregistrer'))


if __name__ == '__main__':
    unittest.main()

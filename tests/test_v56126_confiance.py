"""5.6.126 (lot AC) : une autonomie qui grandit avec la confiance — mesurée sur les brouillons réellement utilisés, proposée après une
série sans retouche, acceptée d'un clic par l'avocat seulement, retirée d'office après des retouches importantes ; la revue nocturne
respecte le niveau (« sur demande » : une question, rien n'est lancé). Données fictives, aucun modèle ni réseau.
"""
import socket
import unittest
import uuid
from unittest.mock import patch

from agent import confiance56126 as AC, qualite56121, revue_nuit56126 as RN
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


class Confiance(unittest.TestCase):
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
        qualite56121.schema(self.d) if hasattr(qualite56121, 'schema') else qualite56121.ensure_schema(self.d)
        self.n = 0

    def brouillon(self, travail, distance):
        self.n += 1
        self.d.db.execute("INSERT INTO qualite56121_brouillons(id, travail, source, ref, pret_le, utilise_le, distance, etat) VALUES(?,?,?,?,?,?,?,'utilise')",
                          (uuid.uuid4().hex, travail, 's', 'r%d' % self.n, '2026-12-01', '2026-12-%02dT10:00:00' % min(self.n, 28), distance))
        self.d.db.commit()

    def test_mesures_et_serie(self):
        for x in (0.4, 0.0, 0.01, 0.03):
            self.brouillon('reponse', x)
        m = AC.mesures(self.d)['reponse']
        self.assertEqual((m['utilises'], m['sans_retouche'], m['serie'], m['substantielles_5']), (4, 3, 3, 1))

    def test_proposition_jamais_montee_automatique(self):
        AC.regler(self.d, 'avocat1', 'avocat', 'reponse', 'sur_demande')
        for _ in range(10):
            self.brouillon('reponse', 0.0)
        self.assertEqual([p['travail'] for p in AC.propositions(self.d)], ['reponse'])
        self.assertEqual(AC.niveau(self.d, 'reponse'), 'sur_demande')          # proposé, pas décidé
        AC.reevaluer(self.d)
        self.assertEqual(AC.niveau(self.d, 'reponse'), 'sur_demande')
        AC.regler(self.d, 'avocat1', 'avocat', 'reponse', 'd_office')
        self.assertEqual(AC.niveau(self.d, 'reponse'), 'd_office')
        self.assertEqual(AC.propositions(self.d), [])

    def test_retouches_font_redescendre(self):
        self.assertEqual(AC.niveau(self.d, 'mission'), 'd_office')            # demande de l'avocat : la revue nocturne prépare
        for x in (0.0, 0.0, 0.5, 0.0, 0.6):
            self.brouillon('mission', x)
        self.assertEqual(AC.reevaluer(self.d), ['mission'])
        self.assertEqual(AC.niveau(self.d, 'mission'), 'sur_demande')
        self.assertIn('retouches substantielles', AC.journal(self.d)[0]['motif'])

    def test_droits(self):
        with self.assertRaises(Stop):
            AC.regler(self.d, 'assistant1', 'assistant', 'reponse', 'sur_demande')
        with self.assertRaises(Stop):
            AC.regler(self.d, 'avocat1', 'avocat', 'envoi_courriel', 'd_office')   # ce qui sort du cabinet n'est jamais réglable

    def test_revue_nocturne_sur_demande_pose_une_question(self):
        AC.regler(self.d, 'avocat1', 'avocat', 'mission', 'sur_demande')
        c = {'dossier': 'D1', 'genre': 'echeance', 'cle': 'echeance:x', 'constat': 'Échéance du 2026-12-28 sans acte préparé.',
             'preparer': 'Prépare l’acte.'}
        etat, _motif, _job, _mission, question = RN.preparer(self.d, c, confier=lambda *a, **k: self.fail('rien ne doit être lancé'))
        self.assertEqual(etat, 'question')
        self.assertEqual([x[0] for x in question['choix']], ['preparer', 'ecarter'])

    def test_page(self):
        html = AC.section_html(self.d, '/p', 'avocat')
        self.assertIn('Ce que je ne fais jamais', html)
        self.assertIn('Envoyer un courriel', html)
        self.assertIn('confiance/regler', html)
        self.assertNotIn('confiance/regler', AC.section_html(self.d, '/p', 'assistant'))


if __name__ == '__main__':
    unittest.main()

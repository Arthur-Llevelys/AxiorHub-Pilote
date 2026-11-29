"""5.6.113, lot 0.3 : un seul client de l'API d'Open WebUI (``openwebui_reglage56112.Client``), qui garde la passerelle des sorties.

Faux Open WebUI (``transport``) sur https://ia.example.test ; aucun réseau (tout appel de socket échoue). Données fictives.
"""
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import common, conversations56112 as CV, openwebui_reglage56112 as R
from agent.common import Stop

ROOT = Path(__file__).resolve().parent.parent
OWUI = 'https://ia.example.test'
CLE = 'cle-fictive-openwebui-0123456789'


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def setUpModule():
    global _p1, _p2
    _p1 = patch.object(socket.socket, 'connect', _reseau_interdit)
    _p2 = patch.object(socket, 'create_connection', _reseau_interdit)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


class Faux:
    recoit_cle = True

    def __init__(self):
        self.vus = []

    def __call__(self, methode, chemin, corps, cle):
        self.vus.append((methode, chemin, corps, cle))
        return 200, {'ok': True}


class ClientUnique(unittest.TestCase):
    def setUp(self):
        self.faux = Faux()
        p = patch.object(R.Client, 'TRANSPORT', self.faux)
        p.start()
        self.addCleanup(p.stop)

    def test_conversations_passe_par_le_client_unique(self):
        self.assertEqual(CV._appel(OWUI + '/', CLE, 'GET', '/api/v1/chats/?page=1'), (200, {'ok': True}))
        self.assertEqual(self.faux.vus, [('GET', '/api/v1/chats/?page=1', None, CLE)])
        self.assertIsInstance(CV.client(OWUI, CLE), R.Client)
        self.assertEqual(CV.client(OWUI, CLE).delai, CV.DELAI)
        source = (ROOT / 'agent' / 'conversations56112.py').read_text(encoding='utf-8')
        for interdit in ('HTTPSConnection', 'http.client', '_ClientService', 'EGRESS_GUARD'):
            self.assertNotIn(interdit, source, interdit)                           # plus de second client HTTP

    def test_passerelle_consultee_avant_tout_envoi_sans_cle_ni_corps(self):
        vus = []

        def garde(client, methode, url, corps=None):
            vus.append((methode, url, corps))
        with patch.object(common, 'EGRESS_GUARD', garde):
            R.Client(OWUI + '/sous', CLE).appel('POST', '/api/v1/auths/add?x=1', {'password': 'mot-fictif-secret-1'})
        self.assertEqual(vus, [('POST', OWUI + '/sous/api/v1/auths/add', '[corps JSON non transmis à la passerelle]')])
        self.assertNotIn('mot-fictif-secret-1', repr(vus))
        self.assertNotIn(CLE, repr(vus))

    def test_refus_de_la_passerelle_code_public_et_rien_ne_part(self):
        def garde(client, methode, url, corps=None):
            raise Stop('destination_non_autorisee')
        with patch.object(common, 'EGRESS_GUARD', garde):
            with self.assertRaises(R.ErreurOpenWebUI) as ctx:
                CV._appel(OWUI, CLE, 'GET', '/api/v1/chats/?page=1')
        self.assertEqual(str(ctx.exception), 'destination_non_autorisee')
        self.assertIsInstance(ctx.exception, Stop)                                  # les pages d'AxiorHub la traitent comme leurs refus
        self.assertEqual(self.faux.vus, [])

    def test_transport_a_trois_arguments_toujours_accepte(self):
        vus = []
        c = R.Client(OWUI, CLE, transport=lambda m, ch, corps: vus.append((m, ch)) or (204, None))
        self.assertEqual(c.appel('GET', '/api/models'), (204, None))
        self.assertEqual(vus, [('GET', '/api/models')])

    def test_adresse_http_hors_bouclage_refusee(self):
        with self.assertRaises(Stop):
            CV._appel('http://ia.example.test', CLE, 'GET', '/api/models')
        self.assertEqual(self.faux.vus, [])

    def test_panne_reseau_code_public(self):
        p = patch.object(R.Client, 'TRANSPORT', None)
        p.start()
        self.addCleanup(p.stop)

        class Panne:
            def __init__(self, *a, **k):
                pass

            def request(self, *a, **k):
                raise OSError('refus fictif')

            def close(self):
                pass
        with patch('http.client.HTTPSConnection', Panne):
            with self.assertRaisesRegex(Stop, '^openwebui_injoignable$'):
                CV._appel(OWUI, CLE, 'GET', '/api/models')


if __name__ == '__main__':
    unittest.main()

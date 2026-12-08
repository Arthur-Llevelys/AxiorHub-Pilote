"""5.6.119 (correction R1) : moteur local sur un serveur installé par paquet (sans Docker).

Marche « paquet » contre marche « conteneur » dans ``installation_moteur56118.serveur_html`` (et la section du moteur local), adresse proposée
``http://127.0.0.1:<port>`` sur le serveur installé par paquet, documentation ``docs/MOTEUR-LOCAL-SERVEUR.md``, aucun appel réseau à
l'affichage. Données fictives.
"""
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

import test_agent as fixtures
from agent import installation_moteur56118 as I
from agent import moteur56118 as M
from agent import unsloth_serveur56119 as U
from agent.common import load_config, private_json
from agent.desk import Desk

ROOT = Path(__file__).resolve().parents[1]


class Base(unittest.TestCase):
    installation = 'paquet'

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        c = dict(self.f.c)
        c.update(moteur56118_version='serveur', moteur56118_installation=self.installation, moteur56119_racine=str(self.f.base / 'vide'))
        self.config = self.f.base / 'config.json'
        private_json(self.config, c)
        self.desk = Desk(load_config(str(self.config)))
        self.addCleanup(lambda: self.desk.db.close())
        rustine = patch.object(M, '_memoire_machine', return_value=('moyenne', 16.0, {}))
        rustine.start()
        self.addCleanup(rustine.stop)

    def section(self):
        def interdit(*a, **k):
            raise AssertionError('appel réseau à l’affichage')
        with patch.object(socket, 'create_connection', interdit), patch.object(socket.socket, 'connect', interdit):
            return M.section_html(self.desk, '/p', 'administrateur')


class TypeInstallation(unittest.TestCase):
    def test_indices_et_reglage(self):
        self.assertEqual(U.type_installation({'moteur56118_installation': 'paquet'}), 'paquet')
        self.assertEqual(U.type_installation({'moteur56118_installation': 'conteneur'}), 'conteneur')
        with patch.object(Path, 'exists', lambda self: str(self).replace('\\', '/') in (
                '/opt/axiorhub-mail-agent/current', '/etc/systemd/system/axiorhub-mail-ui.service')):
            self.assertEqual(U.type_installation({}), 'paquet')
        with patch.object(Path, 'exists', lambda self: False):
            self.assertEqual(U.type_installation({}), 'conteneur')

    def test_adresse_proposee(self):
        self.assertEqual(U.adresse_proposee({'moteur56118_installation': 'paquet'}), 'http://127.0.0.1:8890')
        self.assertEqual(U.adresse_proposee({'moteur56118_installation': 'paquet'}, {'port': 8893}), 'http://127.0.0.1:8893')
        self.assertEqual(U.adresse_proposee({'moteur56118_installation': 'conteneur'}), 'http://172.17.0.1:8888')


class Paquet(Base):
    def test_marche_paquet_et_adresse(self):
        html = self.section()
        self.assertIn('data-m119u-type="paquet"', html)
        self.assertNotIn('AxiorHub tourne en conteneur', html)
        self.assertIn('Installation à la main (secours)', html)
        for morceau in ('/opt/unsloth/studio/bin/unsloth', 'ss -ltnp', '-H 127.0.0.1 -p &lt;port&gt;', '--disable-tools',
                        'UNSLOTH_LLAMA_CPP_BACKEND=vulkan', 'docs/MOTEUR-LOCAL-SERVEUR.md', 'http://127.0.0.1:8890'):
            self.assertIn(morceau, html)
        self.assertIn('value="http://127.0.0.1:8890" placeholder="http://127.0.0.1:8890"', html)   # champ « Adresse »
        self.assertNotIn('172.17.0.1', html)
        self.assertNotIn('ghcr.io/ggml-org/llama.cpp', html)

    def test_port_choisi_par_le_lanceur(self):
        d = U.dossier(self.desk)
        d.mkdir(parents=True)
        (d / 'etat.json').write_text('{"installe": true, "port": 8891, "service": "actif"}', encoding='utf-8')
        self.assertIn('value="http://127.0.0.1:8891"', self.section())

    def test_guide_et_message(self):
        texte = I.carte_guide(self.desk, {}, '/p', admin=True)
        self.assertIn('installé par paquet', texte)
        self.assertEqual(I.etat_api(self.desk)['version'], 'serveur')


class Conteneur(Base):
    installation = 'conteneur'

    def test_marche_conteneur_inchangee(self):
        html = self.section()
        self.assertIn('data-m119u-type="conteneur"', html)
        self.assertIn('data-m118-etat="serveur"', html)
        self.assertIn('AxiorHub tourne en conteneur', html)
        self.assertIn('ghcr.io/ggml-org/llama.cpp:server-b13004@sha256:6b0fd6310fcc703a1a28159848a4c34f4342b739c0bbe3d6ad681ed9b561faca', html)
        self.assertNotIn('Unsloth Studio sur ce serveur', html)
        self.assertIn('value="http://172.17.0.1:8888"', html)


class Documentation(unittest.TestCase):
    def test_marche_du_serveur_installe_par_paquet(self):
        doc = (ROOT / 'docs' / 'MOTEUR-LOCAL-SERVEUR.md').read_text(encoding='utf-8')
        for morceau in ('useradd --system', 'unsloth.ai/install.sh', '/opt/unsloth/studio/bin/unsloth', 'ne modifie pas le `PATH`',
                        '-H 127.0.0.1 -p <port>', '--disable-tools', 'AppArmor', 'bubblewrap', 'ss -ltnp', 'ssh -L', 'Unsloth sépare la recherche web',
                        'UNSLOTH_LLAMA_CPP_BACKEND=vulkan', 'render', 'http://127.0.0.1:<port>', '.bootstrap_password'):
            self.assertIn(morceau, doc)
        self.assertNotIn(b'\r', (ROOT / 'docs' / 'MOTEUR-LOCAL-SERVEUR.md').read_bytes())


if __name__ == '__main__':
    unittest.main()

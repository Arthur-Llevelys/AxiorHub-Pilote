"""5.6.123 : serveur Chatterbox de « Ma voix » installé par boutons sur le poste (Préparer, Installer, Démarrer, Arrêter).

Aucun téléchargement ni programme réel : ``OUVRIR``, ``EXECUTER`` et ``LANCER`` remplacés ; archives fictives construites ici, leurs
empreintes substituées aux versions figées. Aucune résolution de nom hors de la machine. Données fictives.
"""
import hashlib
import io
import json
from pathlib import Path
import socket
import tarfile
import unittest
from unittest.mock import patch
import zipfile

from agent import chatterbox_poste56123 as C, ma_voix56122 as V
from agent.common import Stop
from test_v5695_aujourdhui import Cabinet

_vrai_getaddrinfo = socket.getaddrinfo
PYPROJECT = ('[project]\nname = "chatterbox-tts-api"\nrequires-python = ">=3.11, <3.12"\ndependencies = [\n  ' + C.DEPENDANCE_GIT +
             '\n  "torch>=2.0.0,<2.7.0",\n]\n')


def _local_seulement(hote, *a, **k):
    if hote not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution de nom interdite pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *a, **k)


def _zip(racine, fichiers):
    b = io.BytesIO()
    with zipfile.ZipFile(b, 'w') as z:
        for nom, contenu in fichiers.items():
            z.writestr(racine + '/' + nom, contenu)
    return b.getvalue()


def _tgz(nom, contenu):
    b = io.BytesIO()
    with tarfile.open(fileobj=b, mode='w:gz') as t:
        info = tarfile.TarInfo('uv-x86_64-unknown-linux-gnu/' + nom)
        info.size = len(contenu)
        t.addfile(info, io.BytesIO(contenu))
    return b.getvalue()


class Processus:
    def __init__(self):
        self.vivant, self.pid = True, 4242

    def poll(self):
        return None if self.vivant else 0

    def terminate(self):
        self.vivant = False

    def wait(self, _delai=None):
        return 0

    def kill(self):
        self.vivant = False


class Base(Cabinet):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', side_effect=_local_seulement)
        p.start()
        self.addCleanup(p.stop)
        self.d.c['moteur56118_version'] = 'poste'
        for nom in ('OUVRIR', 'EXECUTER', 'LANCER', 'UV', 'SERVEUR', 'MOTEUR'):
            self.addCleanup(setattr, C, nom, getattr(C, nom))
        self.addCleanup(C._PROCESSUS.clear)
        self.addCleanup(C._DEMANDES.clear)
        uv = _tgz('uv', b'#!/bin/sh\n# uv fictif\n')
        serveur = _zip('chatterbox-tts-api-' + C.SERVEUR_REVISION, {'pyproject.toml': PYPROJECT, 'uv.lock': 'verrou', 'app/main.py': '# fictif'})
        moteur = _zip('chatterbox-multilingual-' + C.MOTEUR_REVISION, {'pyproject.toml': '[project]\nname = "chatterbox-tts"\n'})
        self.archives = {}
        C.UV = {'linux-x64': ('uv-x86_64-unknown-linux-gnu.tar.gz', len(uv), hashlib.sha256(uv).hexdigest(), 'uv')}
        self.archives[C.UV_URL % 'uv-x86_64-unknown-linux-gnu.tar.gz'] = uv
        C.SERVEUR = (C.SERVEUR[0], len(serveur), hashlib.sha256(serveur).hexdigest())
        C.MOTEUR = (C.MOTEUR[0], len(moteur), hashlib.sha256(moteur).hexdigest())
        self.archives[C.SERVEUR[0]] = serveur
        self.archives[C.MOTEUR[0]] = moteur
        self.telecharges = []

        def ouvrir(url):
            self.telecharges.append(url)
            return self.archives[url]
        C.OUVRIR = ouvrir
        self.commandes = []

        def executer(argv, env=None, cwd=None, delai=0):
            self.commandes.append((list(argv), dict(env or {}), cwd))
            return 0, 'Installed 120 packages'
        C.EXECUTER = executer
        self.lances = []

        def lancer(argv, env=None, cwd=None, journal=None):
            proc = Processus()
            self.lances.append((list(argv), dict(env or {}), cwd, proc))
            return proc
        C.LANCER = lancer
        for nom, f in (('sortie_permise', lambda desk: (True, '')), ('plateforme', lambda: 'linux-x64'), ('nvidia', lambda: False),
                       ('_espace_libre', lambda chemin: 50_000_000_000), ('port_libre', lambda port: True)):
            p = patch.object(C, nom, side_effect=f)
            p.start()
            self.addCleanup(p.stop)
        self.config = Path(self.t.name) / 'config-essai.json'
        self.config.write_text(json.dumps({'state_dir': self.d.c['state_dir']}), encoding='utf-8')

    def installer(self, gpu=False):
        with patch.object(C, 'nvidia', side_effect=lambda: gpu):
            prep = C.preparer(self.d, 'admin@example.test', 'administrateur')
        C.demander(self.d, 'admin@example.test', 'administrateur', {'jeton': prep['recapitulatif']['jeton']})
        return C.job(self.d, {'plateforme': 'linux-x64', 'gpu': gpu})


class Preparer(Base):
    def test_administrateur_seulement_poste_seulement_rien_telecharge(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            C.preparer(self.d, 'avocat@example.test', 'avocat')
        self.d.c['moteur56118_version'] = 'serveur'
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_seulement_poste'):
            C.preparer(self.d, 'admin@example.test', 'administrateur')
        self.d.c['moteur56118_version'] = 'poste'
        r = C.preparer(self.d, 'admin@example.test', 'administrateur')['recapitulatif']
        self.assertEqual((r['plateforme'], r['gpu'], r['espace_requis']), ('linux-x64', False, C.ESPACE_CPU))
        self.assertEqual(self.telecharges, [])

    def test_installer_exige_le_jeton_du_recapitulatif_et_l_espace(self):
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_preparer_dabord'):
            C.demander(self.d, 'admin@example.test', 'administrateur', {})
        C.preparer(self.d, 'admin@example.test', 'administrateur')
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_recapitulatif_perime'):
            C.demander(self.d, 'admin@example.test', 'administrateur', {'jeton': 'autre'})
        with patch.object(C, '_espace_libre', side_effect=lambda chemin: 1000):
            jeton = C.preparer(self.d, 'admin@example.test', 'administrateur')['recapitulatif']['jeton']
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_espace'):
            C.demander(self.d, 'admin@example.test', 'administrateur', {'jeton': jeton})

    def test_plateforme_non_prise_en_charge(self):
        with patch.object(C, 'plateforme', side_effect=lambda: ''):
            with self.assertRaisesRegex(Stop, 'chatterbox_poste_plateforme'):
                C.preparer(self.d, 'admin@example.test', 'administrateur')


class Installer(Base):
    def test_archives_verifiees_projet_raccorde_sans_git_puis_uv_sync(self):
        r = self.installer()
        self.assertTrue(r['ok'])
        self.assertEqual(len(self.telecharges), 3)
        projet = C._projet(self.d.c['state_dir'])
        texte = (projet / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertNotIn('git+', texte)
        self.assertIn('[tool.uv.sources]', texte)
        self.assertIn('chatterbox-tts = { path =', texte)
        self.assertNotIn('pytorch-cu124', texte)
        self.assertFalse((projet / 'uv.lock').exists())
        argv, env, cwd = self.commandes[0]
        self.assertEqual(argv[1:], ['sync', '--python', '3.11', '--no-dev'])
        racine = str(C.racine(self.d.c['state_dir']).resolve())
        self.assertTrue(env['UV_CACHE_DIR'].startswith(racine) and env['UV_PYTHON_INSTALL_DIR'].startswith(racine))
        self.assertEqual(env['UV_PYTHON_PREFERENCE'], 'only-managed')
        self.assertTrue(C.installe(self.d.c['state_dir']))
        self.assertEqual(C.url_locale(self.d.c['state_dir']), 'http://127.0.0.1:4123')

    def test_carte_nvidia_pytorch_cuda(self):
        self.installer(gpu=True)
        texte = (C._projet(self.d.c['state_dir']) / 'pyproject.toml').read_text(encoding='utf-8')
        self.assertIn(C.TORCH_CUDA, texte)
        self.assertIn('torch = { index = "pytorch-cu124" }', texte)

    def test_empreinte_differente_rien_installe(self):
        C.MOTEUR = (C.MOTEUR[0], C.MOTEUR[1], '0' * 64)
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_empreinte'):
            self.installer()
        self.assertEqual(self.commandes, [])
        self.assertFalse(C.installe(self.d.c['state_dir']))
        self.assertEqual(C.reglage(self.d)['travail']['erreur'], 'chatterbox_poste_empreinte')

    def test_hote_https_github_seulement(self):
        for url in ('http://codeload.github.com/x', 'https://exemple.example.test/uv.zip', 'https://github.com.example.test/uv.zip'):
            with self.assertRaisesRegex(Stop, 'chatterbox_poste_hote_refuse'):
                C.telecharger(url, 1, '0' * 64)

    def test_archive_qui_sort_de_son_dossier_refusee(self):
        mauvais = _zip('chatterbox-tts-api-' + C.SERVEUR_REVISION, {'../dehors.txt': 'x'})
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_archive'):
            C._extraire_zip(mauvais, Path(self.t.name) / 'cible', 'chatterbox-tts-api-' + C.SERVEUR_REVISION)
        self.assertFalse((Path(self.t.name) / 'dehors.txt').exists())

    def test_echec_de_uv_sync_dit_et_rien_n_est_marque_installe(self):
        C.EXECUTER = lambda argv, env=None, cwd=None, delai=0: (1, 'error: resolution failed')
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_sync'):
            self.installer()
        self.assertFalse(C.installe(self.d.c['state_dir']))
        self.assertIn('resolution failed', C.journal(self.d.c['state_dir']))


class Marche(Base):
    def test_surveillance_seul_lanceur_bouclage_et_arret(self):
        self.installer()
        C.surveiller(str(self.config))
        self.assertEqual(len(self.lances), 1)
        argv, env, cwd, proc = self.lances[0]
        self.assertIn('--host', argv)
        self.assertEqual(argv[argv.index('--host') + 1], '127.0.0.1')
        self.assertEqual((env['HOST'], env['USE_MULTILINGUAL_MODEL']), ('127.0.0.1', 'true'))
        C.surveiller(str(self.config))
        self.assertEqual(len(self.lances), 1)   # vivant : pas de second lancement
        C.arreter(self.d, 'avocat@example.test', 'avocat')
        C.surveiller(str(self.config))
        self.assertFalse(proc.vivant)
        C.surveiller(str(self.config))
        self.assertEqual(len(self.lances), 1)   # plus voulu : rien n'est relancé

    def test_relances_bornees_puis_nouvelle_demande(self):
        self.installer()
        for _ in range(C.RELANCES_MAX + 3):
            C.surveiller(str(self.config))
            self.lances[-1][3].vivant = False   # plantage
        self.assertEqual(len(self.lances), C.RELANCES_MAX)
        C.demarrer(self.d, 'avocat@example.test', 'avocat')
        C.surveiller(str(self.config))
        self.assertEqual(len(self.lances), C.RELANCES_MAX + 1)

    def test_rien_sans_installation(self):
        C.surveiller(str(self.config))
        self.assertEqual(self.lances, [])
        with self.assertRaisesRegex(Stop, 'chatterbox_poste_non_installe'):
            C.demarrer(self.d, 'avocat@example.test', 'avocat')

    def test_droits(self):
        self.assertTrue(C.allowed('administrateur', 'POST', C.PREFIXE + 'installer'))
        self.assertFalse(C.allowed('avocat', 'POST', C.PREFIXE + 'installer'))
        self.assertTrue(C.allowed('avocat', 'POST', C.PREFIXE + 'demarrer'))
        self.assertFalse(C.allowed('collaborateur', 'POST', C.PREFIXE + 'demarrer'))
        self.assertFalse(C.allowed('administrateur', 'GET', C.PREFIXE + 'installer'))


class Page(Base):
    def test_ma_voix_utilise_le_serveur_installe_sauf_adresse_reglee(self):
        self.assertEqual(V.url(self.d), V.URL_DEFAUT)
        self.installer()
        etat = C._lire_etat(self.d.c['state_dir'])
        C._ecrire_etat(self.d.c['state_dir'], port=4125)
        self.assertEqual(V.url(self.d), 'http://127.0.0.1:4125')
        self.d.c['speech568'] = {'ma_voix_url': 'http://192.168.1.20:4123'}
        self.assertEqual(V.url(self.d), 'http://192.168.1.20:4123')
        self.assertTrue(etat['installe'])

    def test_boutons_selon_le_role_et_l_etat(self):
        html = C.section_html(self.d, '/p', 'administrateur')
        self.assertIn('data-v123-cbx="preparer"', html)
        self.assertNotIn('data-v123-cbx="', C.section_html(self.d, '/p', 'avocat'))
        C.preparer(self.d, 'admin@example.test', 'administrateur')
        html = C.section_html(self.d, '/p', 'administrateur')
        self.assertIn('data-v123-cbx="installer"', html)
        self.assertIn('Pas de carte graphique NVIDIA', html)
        self.installer()
        html = C.section_html(self.d, '/p', 'avocat')
        self.assertIn('data-v123-cbx="arreter"', html)
        page = V.section_html(self.d, '/p', 'admin@example.test', 'administrateur')
        self.assertIn('Installer Chatterbox sur ce poste', page)
        self.assertIn('docker.com', page)
        self.assertNotIn('n’installe et ne lance rien', page)


if __name__ == '__main__':
    unittest.main()

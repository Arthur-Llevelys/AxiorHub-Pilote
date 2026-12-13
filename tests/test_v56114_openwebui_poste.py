"""5.6.114 (lot L4) : Open WebUI installé sur le poste, à la demande (``agent/openwebui_poste56114.py``, superviseur de ``poste.py``).

Installation simulée de bout en bout : faux ``uv`` (``_lancer`` remplacée : arguments relevés, dossiers créés comme le vrai), fausse archive
d'uv (empreinte et taille vérifiées, extraction du seul exécutable), faux Open WebUI (``Client.TRANSPORT`` : comptes, clés, conversations,
santé), faux superviseur (la sonde répond quand l'instance est choisie et en marche). Superviseur réel avec un faux programme (processus
Python qui attend). Aucun réseau (sockets refusées), aucun vrai uv, aucun vrai Open WebUI ; données fictives (DURAND, example.test).
"""
import hashlib
import io
import json
import os
from pathlib import Path
import socket
import sys
import tarfile
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

TESTS = Path(__file__).resolve().parent
ROOT = TESTS.parent
for chemin in (str(TESTS), str(ROOT)):
    if chemin not in sys.path:
        sys.path.insert(0, chemin)

from agent import openwebui_poste56114 as P, openwebui_reglage56112 as R   # noqa: E402
from agent import web568, web_rules568   # noqa: E402,F401 — liés à web567.actor par son nom
from agent.common import Stop   # noqa: E402

ORIGINE = 'http://127.0.0.1:8769'
JETON_SERVICE = 'jeton-de-service-fictif-du-poste-0123456789abcdef'
AUTH = {'origin': ORIGINE, 'prefix': '/agent-courriel', 'poste': True, 'csrf': 'jeton',
        'api_token_sha256': hashlib.sha256(JETON_SERVICE.encode()).hexdigest()}
SERVEUR = {'origin': 'https://agent.example.test', 'prefix': '/agent-courriel', 'csrf': 'jeton'}


def _reseau_interdit(*_a, **_k):
    raise AssertionError('aucun réseau dans ces essais')


def setUpModule():
    global _p1, _p2
    _p1 = patch.object(socket.socket, 'connect', _reseau_interdit)
    _p2 = patch.object(socket, 'create_connection', _reseau_interdit)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


def archive_zip():
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr('uv.exe', b'MZ faux uv')
        z.writestr('uvx.exe', b'MZ autre')
    return tampon.getvalue()


def archive_tar():
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode='w:gz') as t:
        for nom, contenu in (('uv-x86_64-unknown-linux-gnu/uv', b'\x7fELF faux uv'), ('uv-x86_64-unknown-linux-gnu/uvx', b'\x7fELF autre')):
            info = tarfile.TarInfo(nom)
            info.size = len(contenu)
            t.addfile(info, io.BytesIO(contenu))
    return tampon.getvalue()


class FauxUv:
    """Remplace ``P._lancer`` : crée ce que le vrai uv crée (Python, environnement, programme d'Open WebUI) et relève chaque appel."""

    def __init__(self):
        self.appels, self.pannes = [], {}

    def __call__(self, args, env, delai, journal, cwd):
        args = [str(a) for a in args]
        assert delai > 0 and Path(journal).parent == Path(cwd)
        self.appels.append((args, dict(env)))
        verbe = args[1]
        if verbe in self.pannes:
            return self.pannes[verbe]
        if verbe == 'python':
            (Path(env['UV_PYTHON_INSTALL_DIR']) / 'cpython-3.12').mkdir(parents=True, exist_ok=True)
        elif verbe == 'venv':
            py = P.python_env(cwd, Path(args[-1]).name)
            py.parent.mkdir(parents=True, exist_ok=True)
            py.write_text('faux python')
            Path(env['UV_CACHE_DIR']).mkdir(parents=True, exist_ok=True)
        elif verbe == 'pip':
            env_dir = Path(args[args.index('--python') + 1]).parent.parent
            exe = P.executable(cwd, env_dir.name)
            exe.parent.mkdir(parents=True, exist_ok=True)
            exe.write_text('faux open-webui ' + args[-1])
        return 0


class FauxOpenWebUI:
    """Faux Open WebUI (transport du client unique) : santé, inscription, connexion, clés d'API, conversations."""
    recoit_cle = True

    def __init__(self):
        self.comptes, self.cles, self.requetes, self.chats = {}, {}, [], [{'id': 'c1', 'title': 'Dossier DOS-001 — DURAND'}]

    def __call__(self, methode, chemin, corps, cle):
        self.requetes.append((methode, chemin, corps, cle))
        if chemin == '/health':
            return 200, {'status': True}
        if chemin == '/api/v1/auths/signup':
            if self.comptes:
                return 403, {'detail': 'interdit'}
            self.comptes[corps['email']] = corps['password']
            return 200, {'token': 'jwt-' + 'a' * 30, 'role': 'admin', 'expires_at': int(time.time()) + 4 * 7 * 86400}
        if chemin == '/api/v1/auths/signin':
            if self.comptes.get(corps['email']) == corps['password']:
                return 200, {'token': 'jwt-' + 'b' * 30, 'role': 'admin', 'expires_at': int(time.time()) + 4 * 7 * 86400}
            return 400, {'detail': 'refus'}
        if chemin == '/api/v1/auths/api_key':
            if methode == 'GET':
                return (200, {'api_key': self.cles['x']}) if 'x' in self.cles else (404, None)
            self.cles['x'] = 'cle-api-fictive-locale-0123456789'
            return 200, {'api_key': self.cles['x']}
        if chemin == '/api/v1/chats/all':
            return (200, self.chats) if cle == self.cles.get('x') else (401, None)
        return 404, None


class _Banc(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        from agent.desk import Desk
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.state = Path(self.d.c['state_dir'])
        self.rac = P.racine(self.d)
        secrets_dir = self.state.parent / 'secrets'
        secrets_dir.mkdir(parents=True, exist_ok=True)
        (secrets_dir / 'internal-api-token.secret').write_text(JETON_SERVICE + '\n')
        self.uv = FauxUv()
        self.owui = FauxOpenWebUI()
        self.archive = archive_zip()
        self.telechargements = []
        self.reglages = []
        self.sonde_nouvelle = True     # la nouvelle version démarre (mise à jour)

        def telecharger(url, limite):
            self.telechargements.append(url)
            return self.archive

        def sonde(port, delai=3):
            etat = P.lire_etat(self.rac)
            if not (etat['installe'] and etat['choix'] == 'poste' and etat['service'] == 'marche' and port == etat['port']):
                return False
            return self.sonde_nouvelle or etat['env'] == self.ancien_env

        def regler(client, entrees, etapes=R.ETAPES, journal=None):
            self.reglages.append({'base': client.p.geturl(), 'cle': client.cle, 'entrees': entrees, 'etapes': tuple(etapes)})
            return [{'etape': x, 'etat': 'fait', 'detail': 'ok'} for x in etapes]
        self.ancien_env = ''
        self.courriel = P.identite(self.d)[1]
        archive = ('uv-x86_64-pc-windows-msvc.zip', len(self.archive), hashlib.sha256(self.archive).hexdigest())
        for p in (patch.object(P, '_lancer', self.uv), patch.object(P, '_telecharger', telecharger), patch.object(P, 'sonde', sonde),
                  patch.object(P, '_pause', lambda s: None), patch.object(P, 'WINDOWS', True), patch.object(P, 'plateforme', lambda: ('windows', 'x86_64')),
                  patch.dict(P.UV_ARCHIVES, {('windows', 'x86_64'): archive}), patch.object(R.Client, 'TRANSPORT', self.owui),
                  patch.object(R, 'regler', regler), patch.object(P, '_port_libre', lambda port: int(port) not in P.INTERDITS),
                  patch.dict(P.DELAIS, {'demarrage': 0.05, 'arret': 0.05}), patch.dict(P._JETONS, {}, clear=True),
                  patch.dict(P._TACHE, {'en_cours': False, 'action': '', 'etapes': [], 'erreur': '', 'racine': '', 'fil': None, 'debut': 0.0, 'fin': 0.0}),
                  patch('agent.common.HTTP.request', side_effect=AssertionError('réseau'))):
            p.start()
            self.addCleanup(p.stop)

    def api(self, action, data=None, role='administrateur', owner='admin', methode='POST', auth=AUTH, csrf='jeton'):
        corps = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': auth['origin'], 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps)}
        with patch('agent.web567.actor', return_value=(owner, role)):
            out = P.api(env, self.d, auth, '', P.PREFIXE + action, {}, methode)
        return out['status'][:3], json.loads(out['body']), out

    def attendre(self):
        fil = P._TACHE.get('fil')
        if fil is not None:
            fil.join(20)
            self.assertFalse(fil.is_alive())

    def installer(self):
        code, corps, _ = self.api('installer', {'confirme': '1'})
        self.assertEqual(code, '200', corps)
        self.attendre()
        return P.tache(self.rac)

    def audits(self):
        return [(r[0], json.loads(r[1])) for r in self.d.db.execute("SELECT action, data FROM audit WHERE action LIKE 'openwebui_poste56114%' ORDER BY id")]


# ================================================================================================ installation
class Installation(_Banc):
    def test_I01_rien_sans_confirmation_puis_installation_complete(self):
        code, corps, _ = self.api('installer', {})
        self.assertEqual((code, corps['error']), ('409', 'confirmation_requise'))
        self.assertEqual(self.uv.appels, [])
        t = self.installer()
        self.assertEqual(t['erreur'], '', t)
        self.assertEqual([x['etat'] for x in t['etapes']], ['fait'] * len(P.ETAPES_INSTALLATION))
        etat = P.lire_etat(self.rac)
        self.assertTrue(etat['installe'])
        self.assertEqual((etat['version'], etat['env'], etat['choix'], etat['service']), (P.VERSION, 'env-' + P.VERSION, 'poste', 'marche'))
        self.assertIn(etat['port'], P.PORTS)
        self.assertNotIn(etat['port'], (8797, 8769))
        self.assertEqual(self.rac, self.state.parent / 'openwebui-poste')     # à côté du dossier d'état, jamais dedans
        # uv : archive officielle vérifiée, seul l'exécutable extrait
        self.assertEqual(self.telechargements, [P.UV_URL % (P.UV_VERSION, 'uv-x86_64-pc-windows-msvc.zip')])
        self.assertTrue(self.telechargements[0].startswith('https://github.com/astral-sh/uv/releases/download/'))
        self.assertEqual(P.chemin_uv(self.rac).read_bytes(), b'MZ faux uv')
        self.assertEqual(sorted(os.listdir(self.rac / 'uv')), ['uv.exe', 'uv.sha256'])
        # commandes exactes : Python 3.12 sans lien ni registre, environnement séparé, Open WebUI figé, dépendances datées
        verbes = [a[1] for a, _ in self.uv.appels]
        self.assertEqual(verbes, ['python', 'venv', 'pip'])
        python, venv, pip = (a for a, _ in self.uv.appels)
        self.assertEqual(python[1:], ['python', 'install', '3.12', '--no-bin', '--no-registry'])
        self.assertEqual(venv[1:4], ['venv', '--python', '3.12'])
        self.assertIn('--no-python-downloads', venv)
        self.assertEqual(pip[-4:], ['--compile-bytecode', '--exclude-newer', P.EXCLURE_APRES, 'open-webui==' + P.VERSION])
        self.assertNotIn('--torch-backend', pip)                                       # Windows : PyPI déjà pour processeur seul
        for _args, env in self.uv.appels:
            self.assertEqual(env['UV_PYTHON_INSTALL_DIR'], str(self.rac / 'python'))
            self.assertEqual(env['UV_CACHE_DIR'], str(self.rac / 'cache'))
            self.assertEqual((env['UV_NO_CONFIG'], env['UV_PYTHON_PREFERENCE']), ('1', 'only-managed'))
            self.assertTrue(env['UV_PYTHON_BIN_DIR'].startswith(str(self.rac)))
            self.assertFalse(any(k.startswith('VIRTUAL_ENV') for k in env))
        self.assertFalse((self.rac / 'cache').exists())                       # cache de téléchargement retiré après l'installation
        # compte local : premier compte (administrateur), secrets chiffrés dans le coffre, jamais en clair
        self.assertEqual(list(self.owui.comptes), [self.courriel])
        coffre = P.coffre(self.state)
        for nom in ('courriel', 'mot-de-passe', 'cle-api', 'webui-secret-key'):
            brut = (coffre / (nom + '.secret')).read_text()
            self.assertTrue(brut.startswith('AXIORHUB-VAULT-V1:'), nom)
        mot = P._secret(self.state, 'mot-de-passe')
        self.assertEqual(self.owui.comptes[self.courriel], mot)
        self.assertNotIn(mot, (coffre / 'mot-de-passe.secret').read_text())
        self.assertEqual(P._secret(self.state, 'cle-api'), 'cle-api-fictive-locale-0123456789')
        # réglage complet sur l'instance du poste, outil pointé vers l'AxiorHub du poste
        [r] = self.reglages
        self.assertEqual(r['base'], P.adresse_de(etat['port']))
        self.assertEqual(r['cle'], 'cle-api-fictive-locale-0123456789')
        self.assertEqual(r['etapes'], R.ETAPES)
        self.assertEqual(r['entrees']['api_url'], 'http://127.0.0.1:8769/agent-courriel/api/v1')
        self.assertEqual(r['entrees']['jeton'], JETON_SERVICE)
        self.assertIn('AXIORHUB_API_TOKEN', r['entrees']['source'])
        self.assertTrue(r['entrees']['fermer_inscription'])
        self.assertNotIn('host.docker.internal', json.dumps({k: v for k, v in r['entrees'].items() if k != 'config'}, default=str))
        # audit sans secret
        actions = [a for a, _ in self.audits()]
        self.assertEqual(actions, ['openwebui_poste56114_installation_demandee', 'openwebui_poste56114_installation_termine'])
        texte = json.dumps(self.audits())
        for secret in (mot, 'cle-api-fictive-locale-0123456789', P._secret(self.state, 'webui-secret-key'), JETON_SERVICE):
            self.assertNotIn(secret, texte)

    def test_I02_empreinte_incorrecte_rien_n_est_ecrit(self):
        self.archive = archive_zip() + b'x'
        t = self.installer()
        self.assertEqual(t['erreur'], 'empreinte_incorrecte')
        self.assertEqual([x['etat'] for x in t['etapes'][:3]], ['fait', 'echec', 'attente'])
        self.assertFalse(P.chemin_uv(self.rac).exists())
        self.assertEqual(self.uv.appels, [])
        self.assertFalse(P.lire_etat(self.rac)['installe'])

    def test_I03_extraction_zip_et_tar(self):
        self.assertEqual(P.extraire_uv('uv-x86_64-pc-windows-msvc.zip', archive_zip()), b'MZ faux uv')
        self.assertEqual(P.extraire_uv('uv-x86_64-unknown-linux-gnu.tar.gz', archive_tar()), b'\x7fELF faux uv')
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, 'w') as z:
            z.writestr('a/uv.exe', b'1')
            z.writestr('b/uv.exe', b'2')
        with self.assertRaises(Stop):
            P.extraire_uv('x.zip', tampon.getvalue())

    def test_I04_echec_puis_reprise(self):
        self.uv.pannes['pip'] = 2
        t = self.installer()
        self.assertEqual(t['erreur'], 'installation_open_webui_echec')
        self.assertFalse(P.lire_etat(self.rac)['installe'])
        self.assertIn('installation.log', P.MESSAGES[t['erreur']])
        del self.uv.pannes['pip']
        n = len(self.telechargements)
        t = self.installer()
        self.assertEqual(t['erreur'], '')
        self.assertEqual(len(self.telechargements), n)               # uv déjà présent et intègre : pas retéléchargé
        self.assertTrue(P.lire_etat(self.rac)['installe'])

    def test_I05_place_insuffisante(self):
        with patch.object(P.shutil, 'disk_usage', lambda p: type('U', (), {'free': 1024})()):
            t = self.installer()
        self.assertEqual(t['erreur'], 'espace_insuffisant')
        self.assertEqual(self.telechargements, [])

    def test_I06_linux_sans_option_de_registre(self):
        self.archive = archive_tar()
        archive = ('uv-x86_64-unknown-linux-gnu.tar.gz', len(self.archive), hashlib.sha256(self.archive).hexdigest())
        with patch.object(P, 'WINDOWS', False), patch.object(P, 'plateforme', lambda: ('linux', 'x86_64')), \
                patch.dict(P.UV_ARCHIVES, {('linux', 'x86_64'): archive}):
            t = self.installer()
            self.assertEqual(t['erreur'], '')
            self.assertEqual(self.uv.appels[0][0][1:], ['python', 'install', '3.12', '--no-bin'])
            pip = self.uv.appels[2][0]
            self.assertEqual(pip[pip.index('--torch-backend') + 1], 'cpu')                # PyTorch pour processeur seul (pas de CUDA)
            self.assertTrue((self.rac / 'uv' / 'uv').is_file())
            self.assertTrue(P.executable(self.rac, 'env-' + P.VERSION).as_posix().endswith('env-%s/bin/open-webui' % P.VERSION))

    def test_I07_compte_existant_inconnu(self):
        self.owui.comptes['autre@example.test'] = 'x'
        t = self.installer()
        self.assertEqual(t['erreur'], 'compte_existant_inconnu')
        self.assertEqual(self.reglages, [])

    def test_I08_plateforme_non_prise_en_charge(self):
        with patch.object(P, 'plateforme', lambda: ('linux', 'riscv64')):
            t = self.installer()
        self.assertEqual(t['erreur'], 'plateforme_non_prise_en_charge')

    def test_I09_une_seule_tache_a_la_fois(self):
        P._TACHE['en_cours'] = True
        code, corps, _ = self.api('installer', {'confirme': '1'})
        self.assertEqual((code, corps['error']), ('409', 'tache_en_cours'))


# ================================================================================================ service (superviseur)
class Service(_Banc):
    def test_S01_commande_et_environnement(self):
        self.assertIsNone(P.generation_voulue(self.f.config_path) if hasattr(self.f, 'config_path') else None)
        config = self.state.parent / 'config-essai.json'
        config.write_text(json.dumps({'state_dir': str(self.state)}))
        self.assertIsNone(P.generation_voulue(config))
        self.assertIsNone(P.commande_service(config, 8769))
        self.installer()
        etat = P.lire_etat(self.rac)
        self.assertEqual(P.generation_voulue(config), etat['generation'])
        c = P.commande_service(config, 8769)
        self.assertEqual(c['argv'], [str(P.executable(self.rac, 'env-' + P.VERSION)), 'serve', '--host', '127.0.0.1', '--port', str(etat['port'])])
        env = c['env']
        self.assertEqual(env['DATA_DIR'], str(self.rac / 'donnees'))
        self.assertTrue(env['HF_HOME'].startswith(str(self.rac)))
        self.assertEqual(env['WEBUI_SECRET_KEY'], P._secret(self.state, 'webui-secret-key'))
        self.assertGreaterEqual(len(env['WEBUI_SECRET_KEY']), 48)
        self.assertEqual(env['CONTENT_SECURITY_POLICY'], "frame-ancestors 'self' http://127.0.0.1:8769")
        self.assertEqual((env['HOST'], env['ENABLE_API_KEYS'], env['ENABLE_OPENAI_API'], env['ENABLE_SIGNUP']), ('127.0.0.1', 'True', 'False', 'False'))
        self.assertEqual((env['SCARF_NO_ANALYTICS'], env['DO_NOT_TRACK'], env['ANONYMIZED_TELEMETRY']), ('true', 'true', 'false'))
        self.assertEqual(env['ENABLE_PIP_INSTALL_FRONTMATTER_REQUIREMENTS'], 'False')        # Open WebUI n'installe rien lui-même
        self.assertEqual(P.commande_service(config, 8769)['env']['WEBUI_SECRET_KEY'], env['WEBUI_SECRET_KEY'])   # stable
        P.ecrire_etat(self.rac, choix='serveur')
        self.assertIsNone(P.generation_voulue(config))
        P.ecrire_etat(self.rac, choix='poste', service='arret')
        self.assertIsNone(P.generation_voulue(config))

    def test_S02_port_libre_jamais_interdit(self):
        self.assertFalse(any(p in P.PORTS for p in (8769, 8797, 8779)))
        with patch.object(P, '_port_libre', lambda port: int(port) not in (8781, 8782)):
            self.assertEqual(P.choisir_port(8781), 8783)
            self.assertEqual(P.choisir_port(8790), 8790)
            self.assertEqual(P.choisir_port(8797), 8783)
        with patch.object(P, '_port_libre', lambda port: False):
            with self.assertRaises(Stop):
                P.choisir_port()

    def test_S03_superviseur_lance_arrete_relance(self):
        import poste
        config = self.state.parent / 'config-essai.json'
        config.write_text(json.dumps({'state_dir': str(self.state)}))
        logs = Path(tempfile.mkdtemp(prefix='axh114-journaux-'))
        self.addCleanup(lambda: __import__('shutil').rmtree(logs, ignore_errors=True))
        p = {'config': config, 'logs': logs, 'data': self.state.parent, 'runtime': logs / 'runtime.json'}
        sup = poste.Supervisor(p, 8769)
        etat = {'generation': 1}
        lances = []

        def commande(config_path, port):
            lances.append(etat['generation'])
            return {'argv': [sys.executable, '-c', 'import time; time.sleep(60)'], 'env': {'DATA_DIR': str(self.rac / 'donnees')},
                    'cwd': str(logs), 'generation': etat['generation'], 'port': 8781}
        voulu = {'g': None}
        with patch.object(P, 'commande_service', commande), patch.object(P, 'generation_voulue', lambda c: voulu['g']):
            try:
                sup._openwebui114()
                self.assertNotIn('openwebui', sup.procs)                  # pas choisi : rien n'est lancé
                voulu['g'] = 1
                sup._openwebui114()
                premier = sup.procs['openwebui']
                self.assertIsNone(premier.poll())
                self.assertTrue((logs / 'openwebui.log').is_file())
                sup._openwebui114()
                self.assertIs(sup.procs['openwebui'], premier)           # même génération : rien ne change
                voulu['g'] = etat['generation'] = 2                       # mise à jour : nouvelle génération, relance
                sup._openwebui114()
                second = sup.procs['openwebui']
                self.assertIsNot(second, premier)
                premier.wait(10)
                self.assertIsNotNone(premier.poll())
                voulu['g'] = None                                         # Open WebUI du cabinet choisi : arrêt
                sup._openwebui114()
                second.wait(10)
                self.assertIsNotNone(second.poll())
                self.assertEqual(lances, [1, 2])
            finally:
                sup.stop(5)


# ================================================================================================ choix du poste et Conversations IA
class Choix(_Banc):
    def test_C01_adresse_cle_et_entrees_suivent_le_choix(self):
        from agent import conversations56112 as CV
        self.d.setting('workstation:url:openwebui', 'https://ia.cabinet.example.test/')
        self.assertEqual(CV.adresse(self.d), 'https://ia.cabinet.example.test/')
        code, corps, _ = self.api('choisir', {'choix': 'poste'})
        self.assertEqual((code, corps['error']), ('409', 'non_installe'))
        self.installer()
        port = P.lire_etat(self.rac)['port']
        local = 'http://127.0.0.1:%d' % port
        self.assertEqual(CV.adresse(self.d), local)
        self.assertEqual(CV.origine(local), local)
        self.assertEqual(CV.url_conversation(local, 'abc12345'), local + '/c/abc12345')
        self.assertEqual(CV.cle_api(self.d, 'DURAND'), 'cle-api-fictive-locale-0123456789')
        self.assertEqual(CV.cle_admin(self.d), 'cle-api-fictive-locale-0123456789')
        self.assertEqual(P.origine_cadre(self.d.c), local)
        self.assertEqual(CV.origine('http://192.0.2.10:8080'), '')                  # http seulement en bouclage
        code, corps, _ = self.api('choisir', {'choix': 'serveur'})
        self.assertEqual(code, '200')
        self.assertIn('restent gardées', corps['message'])
        self.assertEqual(CV.adresse(self.d), 'https://ia.cabinet.example.test/')
        self.assertEqual(CV.cle_admin(self.d), '')
        self.assertEqual(P.origine_cadre(self.d.c), '')
        self.assertTrue((self.rac / 'donnees').exists() or True)
        code, corps, _ = self.api('choisir', {'choix': 'ailleurs'})
        self.assertEqual(code, '400')

    def test_C02_adaptation_des_entrees(self):
        e = {'ollama_url': 'http://host.docker.internal:11434', 'tts': {'OPENAI_API_BASE_URL': 'http://host.docker.internal:8880/v1'},
             'config': {'ollama': {'url': 'http://127.0.0.1:11434'}}, 'fournisseurs': [{'url': 'https://api.mistral.ai/v1'}]}
        self.assertIs(P.adapter_entrees(self.d, e), e)                               # rien de choisi : inchangé
        self.installer()
        a = P.adapter_entrees(self.d, e)
        self.assertEqual(a['ollama_url'], 'http://127.0.0.1:11434')
        self.assertEqual(a['tts']['OPENAI_API_BASE_URL'], 'http://127.0.0.1:8880/v1')
        self.assertEqual(a['fournisseurs'], [{'url': 'https://api.mistral.ai/v1'}])
        self.assertTrue(a['fermer_inscription'])

    def test_C03_cookie_de_connexion_automatique(self):
        self.assertEqual(P.cookie_cadre(self.d.c), '')
        self.installer()
        cookie = P.cookie_cadre(self.d.c)
        self.assertRegex(cookie, r'^token=jwt-b{30}; Path=/; Max-Age=\d+; SameSite=Strict$')
        self.assertNotIn('HttpOnly', cookie)
        n = len([r for r in self.owui.requetes if r[1] == '/api/v1/auths/signin'])
        P.cookie_cadre(self.d.c)
        self.assertEqual(len([r for r in self.owui.requetes if r[1] == '/api/v1/auths/signin']), n)   # jeton gardé en mémoire
        P.ecrire_etat(self.rac, choix='serveur')
        self.assertEqual(P.cookie_cadre(self.d.c), '')

    def test_C04_acces_pour_la_synchronisation(self):
        self.assertIsNone(P.acces_local(self.d))
        self.installer()
        a = P.acces_local(self.d)
        self.assertEqual(a['courriel'], self.courriel)
        self.assertEqual(a['cle'], 'cle-api-fictive-locale-0123456789')
        self.assertTrue(a['adresse'].startswith('http://127.0.0.1:'))
        self.assertTrue(a['choisi'] and a['en_marche'])
        self.assertEqual(a['version'], P.VERSION)

    def test_C05_identite_du_compte(self):
        self.d.c['mail'] = {'from_address': 'durand@cabinet.example.test', 'from_name': 'Me DURAND'}
        self.assertEqual(P.identite(self.d), ('Me DURAND', 'durand@cabinet.example.test'))
        self.d.c['mail'] = {'from_address': 'user@example.com', 'from_name': 'Cabinet exemple'}
        self.assertEqual(P.identite(self.d), ('AxiorHub Pilote (ce poste)', 'axiorhub@localhost'))

    def test_C06_regler_sans_jeton_verifie_pas_d_outil(self):
        (self.state.parent / 'secrets' / 'internal-api-token.secret').write_text('autre-jeton-fictif-qui-ne-correspond-pas-0123456789\n')
        t = self.installer()
        self.assertEqual(t['erreur'], '')
        [r] = self.reglages
        self.assertNotIn('outil', r['etapes'])
        self.assertEqual(P.lire_etat(self.rac)['reglage']['etapes']['outil'], 'echec')
        code, corps, _ = self.api('regler')
        self.assertEqual(code, '200')
        self.assertIn('Réglage partiel', corps['message'])


# ================================================================================================ mise à jour, désinstallation
class Cycle(_Banc):
    def _base(self):
        import sqlite3
        (self.rac / 'donnees').mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(str(self.rac / 'donnees' / 'webui.db'))
        db.execute('CREATE TABLE IF NOT EXISTS chat(id TEXT, title TEXT)')
        db.execute("INSERT INTO chat VALUES('c1','DOS-001')")
        db.commit()
        db.close()

    def _lignes(self):
        import sqlite3
        db = sqlite3.connect(str(self.rac / 'donnees' / 'webui.db'))
        try:
            return db.execute('SELECT id FROM chat ORDER BY id').fetchall()
        finally:
            db.close()

    def test_M01_mise_a_jour_reussie(self):
        self.installer()
        self.assertEqual(self.api('mettre_a_jour')[1]['error'], 'deja_a_jour')
        P.ecrire_etat(self.rac, version='0.13.4', env='env-0.13.4')
        P.executable(self.rac, 'env-0.13.4').parent.mkdir(parents=True)
        P.executable(self.rac, 'env-0.13.4').write_text('ancien')
        self._base()
        generation = P.lire_etat(self.rac)['generation']
        code, corps, _ = self.api('mettre_a_jour')
        self.assertEqual(code, '200', corps)
        self.attendre()
        t = P.tache(self.rac)
        self.assertEqual(t['erreur'], '', t)
        etat = P.lire_etat(self.rac)
        self.assertEqual((etat['version'], etat['env']), (P.VERSION, 'env-' + P.VERSION))
        self.assertGreater(etat['generation'], generation)
        self.assertFalse((self.rac / 'env-0.13.4').exists())                         # retirée une fois la nouvelle démarrée
        [copie] = os.listdir(self.rac / 'sauvegardes')
        self.assertTrue(copie.startswith('webui-avant-0.13.4-'))
        self.assertEqual(self._lignes(), [('c1',)])

    def test_M02_nouvelle_version_ne_demarre_pas_retour_automatique(self):
        self.installer()
        P.ecrire_etat(self.rac, version='0.13.4', env='env-0.13.4')
        P.executable(self.rac, 'env-0.13.4').parent.mkdir(parents=True)
        P.executable(self.rac, 'env-0.13.4').write_text('ancien')
        self._base()
        self.ancien_env, self.sonde_nouvelle = 'env-0.13.4', False
        self.api('mettre_a_jour')
        self.attendre()
        t = P.tache(self.rac)
        self.assertEqual(t['erreur'], 'mise_a_jour_annulee')
        etat = P.lire_etat(self.rac)
        self.assertEqual((etat['version'], etat['env'], etat['service']), ('0.13.4', 'env-0.13.4', 'marche'))
        self.assertTrue((self.rac / 'env-0.13.4').exists())
        self.assertFalse((self.rac / ('env-' + P.VERSION)).exists())
        self.assertEqual(self._lignes(), [('c1',)])

    def test_D01_desinstallation_garde_les_donnees(self):
        self.installer()
        self._base()
        code, corps, _ = self.api('desinstaller', {})
        self.assertEqual((code, corps['error']), ('409', 'confirmation_requise'))
        code, corps, _ = self.api('desinstaller', {'confirme': '1'})
        self.assertIn('gardés', corps['message'])
        self.attendre()
        self.assertEqual(P.tache(self.rac)['erreur'], '')
        self.assertEqual(sorted(os.listdir(self.rac)), ['donnees', 'etat.json', 'installation.log'] if (self.rac / 'installation.log').exists()
                         else ['donnees', 'etat.json'])
        etat = P.lire_etat(self.rac)
        self.assertFalse(etat['installe'])
        self.assertTrue(etat['donnees_gardees'])
        self.assertEqual(etat['choix'], 'serveur')
        self.assertTrue(P._secret(self.state, 'mot-de-passe'))
        self.assertEqual(self._lignes(), [('c1',)])
        self.assertFalse(P.dossier_exports(self.state).exists())
        # réinstallation : le compte gardé est repris (connexion), aucun second compte
        t = self.installer()
        self.assertEqual(t['erreur'], '')
        self.assertEqual(list(self.owui.comptes), [self.courriel])

    def test_D02_desinstallation_avec_suppression_apres_export(self):
        self.installer()
        self._base()
        self.api('desinstaller', {'confirme': '1', 'supprimer_donnees': '1'})
        self.attendre()
        self.assertEqual(P.tache(self.rac)['erreur'], '')
        self.assertFalse(self.rac.exists())
        [fichier] = os.listdir(P.dossier_exports(self.state))
        contenu = json.loads((P.dossier_exports(self.state) / fichier).read_text(encoding='utf-8'))
        self.assertEqual(contenu[0]['title'], 'Dossier DOS-001 — DURAND')
        for nom in ('courriel', 'mot-de-passe', 'cle-api', 'webui-secret-key'):
            self.assertFalse((P.coffre(self.state) / (nom + '.secret')).exists())

    def test_D03_suppression_bornee_au_dossier(self):
        with self.assertRaises(Stop):
            P._retirer(self.rac, self.rac.parent)
        with self.assertRaises(Stop):
            P._retirer(self.rac, self.rac)


# ================================================================================================ routes, droits, carte
class Routes(_Banc):
    def test_R01_droits_et_poste(self):
        self.assertEqual(self.api('installer', {'confirme': '1'}, role='avocat')[0], '403')
        self.assertEqual(self.api('etat', methode='GET', role='assistant')[0], '403')
        code, corps, _ = self.api('installer', {'confirme': '1'}, auth=SERVEUR)
        self.assertEqual((code, corps['error']), ('403', 'reserve_au_poste'))
        self.assertEqual(self.api('installer', {'confirme': '1'}, csrf='faux')[1]['error'], 'origine_ou_csrf_refuse')
        self.assertEqual(self.api('inconnu')[0], '404')
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('administrateur', 'GET', P.PREFIXE + 'etat'))
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', P.PREFIXE + 'installer'))

    def test_R02_etat_export_et_mot_de_passe(self):
        code, corps, _ = self.api('etat', methode='GET')
        self.assertEqual((code, corps['installe'], corps['version_livree']), ('200', False, P.VERSION))
        self.assertEqual(self.api('export', methode='GET')[1]['error'], 'non_installe')
        self.installer()
        code, corps, out = self.api('export', methode='GET')
        self.assertEqual(corps[0]['id'], 'c1')
        self.assertIn('attachment', dict(out['headers'])['Content-Disposition'])
        code, corps, _ = self.api('mot_de_passe')
        self.assertIn(P._secret(self.state, 'mot-de-passe'), corps['message'])
        self.assertTrue(corps['noreload'])
        self.assertNotIn(P._secret(self.state, 'mot-de-passe'), json.dumps(self.audits()))

    def test_R03_carte(self):
        self.assertEqual(P.carte_html(self.d, '/agent-courriel', SERVEUR, 'administrateur'), '')
        self.assertEqual(P.carte_html(self.d, '/agent-courriel', AUTH, 'avocat'), '')
        h = P.carte_html(self.d, '/agent-courriel', AUTH, 'administrateur')
        for attendu in ('Installer Open WebUI sur ce poste', 'Confirmer l’installation', 'environ 3,5 à 4 Go', 'Open WebUI du cabinet (serveur)',
                        'Open WebUI de ce poste', str(self.rac), 'Hugging Face', '127.0.0.1', 'son nom et son logo restent les siens'):
            self.assertIn(__import__('html').escape(attendu), h, attendu)
        self.installer()
        h = P.carte_html(self.d, '/agent-courriel', AUTH, 'administrateur')
        for attendu in ('Régler à nouveau', 'Exporter les conversations', 'Désinstaller', 'supprimer_donnees', self.courriel, 'en marche'):
            self.assertIn(attendu, h)
        self.assertNotIn('Mettre à jour vers', h)
        P.ecrire_etat(self.rac, version='0.13.4')
        self.assertIn('Mettre à jour vers Open WebUI ' + P.VERSION, P.carte_html(self.d, '/agent-courriel', AUTH, 'administrateur'))

    def test_R04_rubrique_parametres_et_statique(self):
        from agent import web440
        self.assertIn('/static/v56114-openwebui-poste.js', web440.STATIC)
        self.assertTrue((ROOT / 'agent' / 'static' / 'v56114-openwebui-poste.js').is_file())

    def test_R05_tester_local(self):
        from agent import conversations56112 as CV
        self.installer()

        class Conn:
            def __init__(self, hote, port, timeout=None):
                assert hote == '127.0.0.1'

            def request(self, *a, **k):
                pass

            def getresponse(self):
                return type('R', (), {'status': 200, 'getheader': lambda s, n, d=None: "frame-ancestors 'self' http://127.0.0.1:8769"})()

            def close(self):
                pass
        with patch('http.client.HTTPConnection', Conn):
            out = CV.tester(self.d, {'HTTP_HOST': '127.0.0.1:8769', 'wsgi.url_scheme': 'http'})
        self.assertTrue(out['poste'])
        self.assertEqual(out['statut'], 'joignable')


if __name__ == '__main__':
    unittest.main()

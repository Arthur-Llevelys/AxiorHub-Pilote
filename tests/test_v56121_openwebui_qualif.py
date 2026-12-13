"""5.6.121, lot OW : qualification d'Open WebUI 0.14.0 et mises à jour suivantes.

Faux Open WebUI 0.13.5 et 0.14.0 servis en HTTP sur 127.0.0.1 (``faux_openwebui56121``) ; toute résolution de nom hors de 127.0.0.1,
localhost et ::1 est refusée pendant ces essais. Lanceur root réel avec Docker simulé (``test_v56113_maj.DockerSimule``) ; catalogue signé
avec une clé d'ESSAI fabriquée ici (jamais la vraie clé privée). Aucun téléchargement, aucun service réel. Données fictives (example.test).
"""
import asyncio
import base64
import hashlib
import importlib.util
import inspect
import io
import json
import os
from pathlib import Path
import socket
import struct
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import openwebui_maj56113 as MAJ, openwebui_qualif56121 as Q, web440
from agent.common import Stop
from agent.desk import Desk
import faux_openwebui56121 as FX
import test_agent as fx
import test_v56113_maj as T113

try:   # recette Linux minimale (conteneur, GitHub) : pydantic simulé s'il n'est pas installé, comme test_v56111_correctifs_audit
    import pydantic  # noqa: F401
except ImportError:
    import sys as _sys, types as _types
    if 'pydantic' not in _sys.modules:
        _f = _types.ModuleType('pydantic'); _f.BaseModel = type('BaseModel', (), {}); _f.Field = lambda default=None, **kw: default
        _sys.modules['pydantic'] = _f

ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
DEPOT = 'ghcr.io/open-webui/open-webui'
EMPREINTE_0140 = 'sha256:91698f9fdb11b70a07db780f95a1d4dd06ffdfa36a0830424bb0ff4312e12c10'
_vrai_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_local(hote, *args, **kwargs):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('résolution refusée pendant les essais : %s' % hote)
    return _vrai_getaddrinfo(hote, *args, **kwargs)


def setUpModule():
    global _p
    _p = patch('socket.getaddrinfo', _getaddrinfo_local)
    _p.start()


def tearDownModule():
    _p.stop()


def _module(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, ROOT / fichier)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# ------------------------------------------------------------------------------------------------ signature d'essai (SSHSIG, Ed25519)
def _chaine(b):
    return struct.pack('>I', len(b)) + b


class CleEssai:
    """Clé Ed25519 fabriquée pour l'essai ; signatures au format SSHSIG (celui de ``ssh-keygen -Y sign``)."""

    def __init__(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
        self.privee = Ed25519PrivateKey.generate()
        self.brute = self.privee.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        self.blob = _chaine(b'ssh-ed25519') + _chaine(self.brute)

    def signataires(self, dossier):
        p = Path(dossier) / 'signataires-essai'
        p.write_text('# clé d’essai\naxiorhub-pilote namespaces="axiorhub-release" ssh-ed25519 %s essai\n' % base64.b64encode(self.blob).decode(),
                     encoding='utf-8')
        return p

    def signer(self, message, espace=b'axiorhub-release'):
        a_signer = b'SSHSIG' + _chaine(espace) + _chaine(b'') + _chaine(b'sha512') + _chaine(hashlib.sha512(message).digest())
        sig = _chaine(b'ssh-ed25519') + _chaine(self.privee.sign(a_signer))
        blob = b'SSHSIG' + struct.pack('>I', 1) + _chaine(self.blob) + _chaine(espace) + _chaine(b'') + _chaine(b'sha512') + _chaine(sig)
        b64 = base64.b64encode(blob).decode()
        return ('-----BEGIN SSH SIGNATURE-----\n' + '\n'.join(b64[i:i + 70] for i in range(0, len(b64), 70)) +
                '\n-----END SSH SIGNATURE-----\n').encode()


def catalogue_json(revision=2, versions=None):
    versions = versions if versions is not None else [
        {'version': '0.13.5', 'empreinte': 'sha256:e0dc5a8bf5c71cadf339d1e7b9408b357da75fb2854f82cad57a1609fadf2a22', 'essai': 'reel'},
        {'version': '0.14.0', 'empreinte': EMPREINTE_0140, 'essai': 'reel', 'essayee_avec': '5.6.121'},
        {'version': '0.14.1', 'empreinte': 'sha256:' + '1' * 64, 'essai': 'reel', 'essayee_avec': '5.6.122'}]
    return json.dumps({'depot': DEPOT, 'revision': revision, 'versions': versions}).encode()


# ------------------------------------------------------------------------------------------------ OW1 / OW6 : routes et qualification
class Qualification(unittest.TestCase):
    def setUp(self):
        self.q = _module('qualifier_openwebui_essai', 'scripts/qualifier-openwebui.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def jouer(self, version, casse=(), outil=None):
        faux = FX.FauxOpenWebUI(version, casse)
        url = faux.demarrer()
        self.addCleanup(faux.arreter)
        sortie, resume = Path(self.tmp.name) / ('q-%s.json' % version), Path(self.tmp.name) / ('q-%s.md' % version)
        args = ['--url', url, '--sortie', str(sortie), '--resume', str(resume)]
        if outil is not None:
            f = Path(self.tmp.name) / 'outil.py'
            f.write_text(outil, encoding='utf-8')
            args += ['--outil', str(f)]
        with patch('sys.stdout', io.StringIO()):
            code = self.q.main(args)
        return code, json.loads(sortie.read_text(encoding='utf-8')), resume.read_text(encoding='utf-8'), faux

    def test_0_13_5_toutes_les_routes(self):
        code, r, md, faux = self.jouer('0.13.5')
        self.assertEqual((code, r['resultat'], r['ecarts']), (0, 'reussi', 0), md)
        self.assertEqual(r['infos']['cle_relue'], 'entiere')
        self.assertEqual(r['infos']['doublons_presents'], ['ENABLE_AUTOMATIONS', 'ENABLE_AUTOMATION_WEBHOOKS'])
        groupes = {x['groupe'] for x in r['lignes']}
        for g in ('comptes', 'cles_api', 'conversations', 'dossiers', 'reglages_admin', 'voix', 'liens', 'miroir', 'connexions', 'outils'):
            self.assertIn(g, groupes)
        self.assertGreaterEqual(r['routes'], 60)
        self.assertIn('**Résultat : réussi**', md)
        self.assertFalse(faux.admin['ENABLE_AUTOMATIONS'])                       # fonctions qui doublent AxiorHub éteintes

    def test_0_14_0_cle_en_indice_doublons_et_outil_async(self):
        code, r, md, faux = self.jouer('0.14.0')
        self.assertEqual((code, r['ecarts']), (0, 0), md)
        self.assertEqual(r['infos']['cle_relue'], 'indice')
        self.assertEqual(r['infos']['doublons_presents'], list(Q.DOUBLONS[i][0] for i in range(5)))
        self.assertTrue(all(faux.admin[k] is False for k, _ in Q.DOUBLONS))
        self.assertIn('axiorhub', faux.tools)                                     # outil réel chargé (fonctions réécrites en async)

    def test_0_14_0_ancien_outil_refuse_ecart_lisible(self):
        source = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        ancien = source.replace('if inspect.iscoroutinefunction(fn):', 'if False:')
        code, r, md, _faux = self.jouer('0.14.0', outil=ancien)
        self.assertEqual(code, 1)
        ecart = [x for x in r['lignes'] if x['resultat'] == 'ecart']
        self.assertEqual([(x['methode'], x['route']) for x in ecart][:1], [('POST', '/api/v1/tools/create')])
        self.assertIn('**écart**', md)

    def test_route_retiree_ecart_et_code_1(self):
        code, r, md, _faux = self.jouer('0.14.0', casse=('/api/v1/folders',))
        self.assertEqual((code, r['resultat']), (1, 'ecarts'))
        self.assertTrue(any(x['route'] == '/api/v1/folders/' and x['statut'] == 404 for x in r['lignes']))
        self.assertIn('routes en écart', md)

    def test_adresse_non_locale_refusee_et_instance_absente(self):
        with self.assertRaises(SystemExit):
            self.q.Client('https://ia.example.test')
        with patch('sys.stdout', io.StringIO()):
            self.assertEqual(self.q.main(['--url', 'http://127.0.0.1:9', '--attendre', '0']), 2)


class OutilAsync(unittest.TestCase):
    def charger(self, version):
        source = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        return FX.charger_outil(source, tuple(int(x) for x in version.split('.')))

    def test_0_14_0_fonctions_coroutines_et_contexte(self):
        tools = self.charger('0.14.0')
        self.assertTrue(inspect.iscoroutinefunction(tools.version_de_l_outil))
        r = asyncio.run(tools.version_de_l_outil(__user__={'email': 'durand@example.test'}, __metadata__={'chat_id': 'abcdef12-0000'}))
        self.assertEqual(r['serveur_version'], 'inconnue')                         # sans jeton : aucun appel, réponse compactée
        self.assertIn('outil_version', r)
        self.assertIn('__user__', inspect.signature(tools.version_de_l_outil).parameters)

    def test_0_13_5_fonctions_ordinaires_inchangees(self):
        tools = self.charger('0.13.5')
        self.assertFalse(inspect.iscoroutinefunction(tools.version_de_l_outil))
        self.assertEqual(tools.version_de_l_outil()['serveur_version'], 'inconnue')


class ClesEtReglages(unittest.TestCase):
    """OW1 (clé d'API en indice), OW3 (fonctions qui doublent AxiorHub) sur les faux 0.13.5 et 0.14.0, par les vrais modules."""

    def serveur(self, version):
        faux = FX.FauxOpenWebUI(version)
        url = faux.demarrer()
        self.addCleanup(faux.arreter)
        st, admin = faux('POST', '/api/v1/auths/signup', {'name': 'Admin', 'email': 'admin@example.test', 'password': 'mot-fictif-1'})
        return faux, url, admin

    def test_configure_cle_existante_en_indice_jamais_remplacee(self):
        cfg = _module('configure_openwebui_essai', 'configure-openwebui.py')
        for version, attendu in (('0.13.5', 'cle'), ('0.14.0', 'refus')):
            faux, url, admin = self.serveur(version)
            _s, k = faux('POST', '/api/v1/auths/api_key', None, admin['token'])
            sortie = []
            if attendu == 'cle':
                self.assertEqual(cfg.cle_par_connexion(url, 'admin@example.test', 'mot-fictif-1', sortie.append), k['api_key'])
            else:
                with self.assertRaisesRegex(RuntimeError, 'ne montre plus'):
                    cfg.cle_par_connexion(url, 'admin@example.test', 'mot-fictif-1', sortie.append)
                self.assertIn(k['api_key'], faux.cles)                            # l'ancienne clé reste valable
            faux2, url2, _a = self.serveur(version)                               # aucune clé : créée
            self.assertTrue(cfg.cle_par_connexion(url2, 'admin@example.test', 'mot-fictif-1', sortie.append).startswith('sk-'))

    def test_administration_eteint_les_doublons_sauf_choix_du_cabinet(self):
        from agent import openwebui_reglage56112 as R
        faux, url, admin = self.serveur('0.14.0')
        _s, k = faux('POST', '/api/v1/auths/api_key', None, admin['token'])
        c = R.Client(url, k['api_key'])
        r = R.administration(c, choix_cabinet={'ENABLE_TASKS': True})
        self.assertEqual(r['etat'], 'fait')
        self.assertIn('ENABLE_CALENDAR_CALDAV', r['detail'])
        self.assertEqual([faux.admin[k] for k in ('ENABLE_CALENDAR_CALDAV', 'ENABLE_AUTOMATIONS', 'ENABLE_AUTOMATION_WEBHOOKS', 'ENABLE_TEAMS')],
                         [False] * 4)
        self.assertFalse(faux.admin['ENABLE_TASKS'])                              # déjà éteinte par défaut, jamais touchée (choix du cabinet)
        faux.admin['ENABLE_TASKS'] = True
        self.assertEqual(R.administration(c, choix_cabinet={'ENABLE_TASKS': True})['etat'], 'a_jour')
        self.assertTrue(faux.admin['ENABLE_TASKS'])
        self.assertTrue(faux.admin['ENABLE_CALENDAR_SUBSCRIPTIONS'])            # rien d'autre n'est changé
        # 0.13.5 : seules les fonctions qu'elle a sont éteintes
        faux2, url2, admin2 = self.serveur('0.13.5')
        _s, k2 = faux2('POST', '/api/v1/auths/api_key', None, admin2['token'])
        R.administration(R.Client(url2, k2['api_key']))
        self.assertNotIn('ENABLE_TEAMS', faux2.admin)
        self.assertEqual((faux2.admin['ENABLE_AUTOMATIONS'], faux2.admin['ENABLE_CALENDAR']), (False, True))


class Parametres(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)

    def client(self, version):
        from agent import openwebui_reglage56112 as R
        faux = FX.FauxOpenWebUI(version)
        url = faux.demarrer()
        self.addCleanup(faux.arreter)
        _s, admin = faux('POST', '/api/v1/auths/signup', {'name': 'Admin', 'email': 'admin@example.test', 'password': 'mot-fictif-1'})
        _s, k = faux('POST', '/api/v1/auths/api_key', None, admin['token'])
        return faux, R.Client(url, k['api_key'])

    def test_rallumer_une_fonction_est_le_choix_explicite(self):
        from agent import openwebui_parametres56113 as P
        faux, c = self.client('0.14.0')
        faux.admin['ENABLE_TASKS'] = False
        lignes = {x['reglage']: x for x in P.lire(self.d, c)['reglages']}
        self.assertEqual(lignes['ENABLE_TASKS']['valeur'], False)
        self.assertIn('ENABLE_CALENDAR_CALDAV', lignes)
        out = P.appliquer(self.d, ('cabinet', 'administrateur'), {'cle': 'cle-ow3-essai-01', 'reglage': 'ENABLE_TASKS', 'valeur': True,
                                                                  'attendu': 'false', 'revision': 0}, c=c)
        self.assertEqual(out['valeur'], True)
        self.assertTrue(faux.admin['ENABLE_TASKS'])
        self.assertEqual(P.choix_cabinet(self.d), {'ENABLE_TASKS': True})        # la synchronisation ne la rééteindra pas
        faux2, c2 = self.client('0.13.5')
        lignes2 = {x['reglage'] for x in P.lire(self.d, c2)['reglages']}
        self.assertNotIn('ENABLE_TEAMS', lignes2)                                 # absente de cette version : rien à proposer
        self.assertIn('ENABLE_AUTOMATIONS', lignes2)
        with self.assertRaisesRegex(Stop, 'reglage_absent_version'):
            P.appliquer(self.d, ('cabinet', 'administrateur'), {'cle': 'cle-ow3-essai-02', 'reglage': 'ENABLE_TEAMS', 'valeur': True,
                                                                'revision': 1, 'forcer': True}, c=c2)
        self.assertNotIn('ENABLE_TEAMS', faux2.admin)

    def test_poste_cle_en_indice_nouvelle_cle_creee(self):
        from agent import openwebui_poste56114 as P
        faux = FX.FauxOpenWebUI('0.14.0')
        url = faux.demarrer()
        self.addCleanup(faux.arreter)
        state = self.d.c['state_dir']
        compte = P.creer_compte(self.d, url)
        premiere = P._secret(state, 'cle-api')
        self.assertTrue(premiere.startswith('sk-') and '…' not in premiere)
        self.assertEqual(faux.cles.get(premiere), next(iter(faux.users)))
        # données gardées d'une installation précédente : reconnexion, la clé relue n'est qu'un indice → nouvelle clé, gardée
        P.creer_compte(self.d, url)
        seconde = P._secret(state, 'cle-api')
        self.assertNotEqual(seconde, premiere)
        self.assertIn(seconde, faux.cles)
        self.assertNotIn('…', seconde)
        self.assertEqual(compte['courriel'], P._secret(state, 'courriel'))


# ------------------------------------------------------------------------------------------------ OW7 / OW8 : lanceur root
class LanceurQualif(unittest.TestCase):
    """Mise à jour 0.13.5 → 0.14.0 puis retour automatique, catalogue signé, routes de contrôle (lanceur root réel, Docker simulé ; banc
    de ``test_v56113_maj.Lanceur``, sans en rejouer les essais)."""
    demander, etat_public, prive = T113.Lanceur.demander, T113.Lanceur.etat_public, T113.Lanceur.prive

    def setUp(self):
        T113.Lanceur.setUp(self)
        self.cat = {'0.13.5': self.ins.EMPREINTE, '0.14.0': EMPREINTE_0140}
        self.env_initial = self.ins.ENV.read_text(encoding='utf-8')

    def test_echec_du_controle_retour_automatique_et_etat_pour_la_carte(self):
        self.controle = (False, ['/api/v1/folders/ : statut 404'])
        (self.dossier / 'demande.json').write_text(json.dumps({'action': 'mettre_a_jour', 'version': '0.14.0'}), encoding='utf-8')
        r = self.root.appliquer_demande(self.dossier, self.ins, lambda port: self.controle, self.cat, verrou_chemin=Path(self.tmp.name) / 'verrou')
        self.assertEqual((r['etat'], r['motif']), ('echec', 'controle_echoue_retour_effectue'), r)
        self.assertEqual(r['routes_en_ecart'], ['/api/v1/folders/ : statut 404'])
        self.assertEqual(self.prive()['version'], '0.13.5')                       # version précédente remise
        self.assertTrue(any('tar xzf' in ' '.join(c) for c in self.docker.cmds))   # et sa sauvegarde restaurée
        self.assertIn(['docker', 'start', 'ancien'], self.docker.cmds)
        pub = self.etat_public()
        self.assertEqual(pub['retour_automatique']['version_essayee'], '0.14.0')
        self.assertEqual(pub['retour_automatique']['version_remise'], '0.13.5')
        self.assertEqual(pub['retour_automatique']['routes_en_ecart'], ['/api/v1/folders/ : statut 404'])
        self.assertEqual(self.ins.ENV.read_text(encoding='utf-8'), self.env_initial)   # environnement remis tel quel
        self.assertTrue(any('Écart : /api/v1/folders/' in x for x in pub['derniere_action']['etapes']))
        # réussite ensuite : 0.14.0 installée, retour automatique effacé, fonctions qui doublent AxiorHub éteintes par l'environnement
        self.controle = (True, [])
        r = self.demander(action='mettre_a_jour', version='0.14.0')
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertEqual(self.prive()['image'], DEPOT + '@' + EMPREINTE_0140)
        self.assertNotIn('retour_automatique', self.etat_public())
        env = self.ins.ENV.read_text(encoding='utf-8').splitlines()
        for ligne in ('ENABLE_CALENDAR_CALDAV=false', 'ENABLE_TASKS=false', 'ENABLE_TEAMS=false', 'ENABLE_AUTOMATIONS=false'):
            self.assertIn(ligne, env)
        self.assertIn('WEBUI_SECRET_KEY=' + 's' * 64, env)

    def test_variable_posee_par_l_administrateur_jamais_changee(self):
        self.ins.ENV.write_text(self.env_initial + 'ENABLE_TASKS=true\n', encoding='utf-8')
        self.controle = (True, [])
        self.assertEqual(self.demander(action='mettre_a_jour', version='0.14.0')['etat'], 'reussie')
        env = self.ins.ENV.read_text(encoding='utf-8').splitlines()
        self.assertIn('ENABLE_TASKS=true', env)
        self.assertNotIn('ENABLE_TASKS=false', env)

    def test_routes_de_controle_sur_faux_0_14_0_et_route_retiree(self):
        for casse, bon in (((), True), (('/api/v1/folders',), False)):
            faux = FX.FauxOpenWebUI('0.14.0', casse)
            url = faux.demarrer()
            self.addCleanup(faux.arreter)
            _s, admin = faux('POST', '/api/v1/auths/signup', {'name': 'Admin', 'email': 'admin@example.test', 'password': 'mot-fictif-1'})
            _s, k = faux('POST', '/api/v1/auths/api_key', None, admin['token'])
            port = int(url.rsplit(':', 1)[1])
            avant = len(faux.journal)
            ok, ecarts = self.root.controler_routes(lambda chemin: self.root._http_local(port, chemin, k['api_key']))
            self.assertEqual(ok, bon, ecarts)
            if not bon:
                self.assertEqual(ecarts, ['/api/v1/folders/ : statut 404'])
            self.assertTrue(all(m == 'GET' for m, _c in faux.journal[avant:]))          # lectures seules : rien n'est écrit

    def _deposer(self, corps, sig=None):
        (self.dossier / 'catalogue-signe.json').write_bytes(corps)
        if sig is not None:
            (self.dossier / 'catalogue-signe.json.sig').write_bytes(sig)

    def test_catalogue_signe_valide_altere_non_signe(self):
        from agent import signature5661 as S
        cle = CleEssai()
        signataires = cle.signataires(self.tmp.name)
        livre = {'0.13.5': 'sha256:e0dc5a8bf5c71cadf339d1e7b9408b357da75fb2854f82cad57a1609fadf2a22'}
        corps = catalogue_json()
        self._deposer(corps, cle.signer(corps))
        rev, versions = self.root.catalogue_signe(self.dossier, signataires=signataires, livre=livre, signature=S)
        self.assertEqual((rev, sorted(versions)), (2, ['0.13.5', '0.14.0', '0.14.1']))
        cas = {'catalogue_signature_invalide': (corps.replace(b'"revision": 2', b'"revision": 3'), cle.signer(corps)),
               'catalogue_non_signe': (corps, None),
               'catalogue_altere': (catalogue_json(versions=[{'version': '0.13.5', 'empreinte': 'sha256:' + '9' * 64}]), True),
               }
        for motif, (c2, s2) in cas.items():
            (self.dossier / 'catalogue-signe.json.sig').unlink(missing_ok=True)
            self._deposer(c2, cle.signer(c2) if s2 is True else s2)
            with self.assertRaisesRegex(self.root.Refus, motif):
                self.root.catalogue_signe(self.dossier, signataires=signataires, livre=livre, signature=S)
        autre = CleEssai()                                                          # clé inconnue, ou mauvais espace de noms
        for sig in (autre.signer(corps), cle.signer(corps, b'autre-espace')):
            self._deposer(corps, sig)
            with self.assertRaisesRegex(self.root.Refus, 'catalogue_signature_invalide'):
                self.root.catalogue_signe(self.dossier, signataires=signataires, livre=livre, signature=S)
        self._deposer(corps, cle.signer(corps))
        with self.assertRaisesRegex(self.root.Refus, 'catalogue_plus_ancien'):
            self.root.catalogue_signe(self.dossier, signataires=signataires, livre=livre, revision_min=3, signature=S)
        for mauvais in ({'depot': 'docker.io/autre/open-webui', 'revision': 2, 'versions': [{'version': '0.14.1', 'empreinte': 'sha256:' + '1' * 64}]},
                        {'depot': DEPOT, 'revision': '2', 'versions': [{'version': '0.14.1', 'empreinte': 'sha256:' + '1' * 64}]},
                        {'depot': DEPOT, 'revision': 2, 'versions': [{'version': 'latest', 'empreinte': 'sha256:' + '1' * 64}]},
                        {'depot': DEPOT, 'revision': 2, 'versions': [{'version': '0.14.1', 'empreinte': 'md5:abc'}]}):
            c3 = json.dumps(mauvais).encode()
            self._deposer(c3, cle.signer(c3))
            with self.assertRaisesRegex(self.root.Refus, 'catalogue_altere'):
                self.root.catalogue_signe(self.dossier, signataires=signataires, livre=livre, signature=S)

    def test_version_du_catalogue_signe_installee_par_son_empreinte(self):
        from agent import signature5661 as S
        cle = CleEssai()
        signataires = cle.signataires(self.tmp.name)
        corps = catalogue_json()
        for nom, val in (('BASE', ROOT), ('_module_signature', lambda base=None: S)):
            p = patch.object(self.root, nom, val)
            p.start()
            self.addCleanup(p.stop)
        for nom, val in (('SHIPPED', signataires), ('SERVER', Path(self.tmp.name) / 'absent')):
            p = patch.object(S, nom, val)
            p.start()
            self.addCleanup(p.stop)
        # catalogue altéré : ignoré, la version inconnue exige alors la confirmation (rien n'est téléchargé)
        self._deposer(corps, cle.signer(corps + b' '))
        (self.dossier / 'demande.json').write_text(json.dumps({'action': 'mettre_a_jour', 'version': '0.14.1'}), encoding='utf-8')
        r = self.root.appliquer_demande(self.dossier, self.ins, lambda port: (True, []), None, verrou_chemin=Path(self.tmp.name) / 'verrou')
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'confirmation_requise'))
        self.assertEqual(self.etat_public()['catalogue_signe']['etat'], 'ecarte')
        self.assertFalse([c for c in self.docker.cmds if c[:2] == ['docker', 'pull']])
        # catalogue signé valide : 0.14.1 installée par l'empreinte du catalogue, sans confirmation
        self._deposer(corps, cle.signer(corps))
        (self.dossier / 'demande.json').write_text(json.dumps({'action': 'mettre_a_jour', 'version': '0.14.1', 'empreinte': 'sha256:' + 'f' * 64}),
                                                   encoding='utf-8')
        r = self.root.appliquer_demande(self.dossier, self.ins, lambda port: (True, []), None, verrou_chemin=Path(self.tmp.name) / 'verrou')
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertEqual(self.prive()['image'], DEPOT + '@sha256:' + '1' * 64)
        self.assertEqual(self.prive()['catalogue_signe']['revision_acceptee'], 2)
        self.assertNotIn('f' * 64, self.docker.texte())


# ------------------------------------------------------------------------------------------------ OW5 / OW7 côté interface, OW2 carte
RELEASES = json.dumps([
    {'tag_name': 'v0.15.0', 'published_at': '2026-12-20T10:00:00Z', 'prerelease': True, 'draft': False, 'body': 'Préversion fictive.'},
    {'tag_name': 'v0.14.2', 'published_at': '2026-12-18T10:00:00Z', 'prerelease': False, 'draft': False, 'body': '### Fixed\n- Corrections fictives.',
     'html_url': 'https://github.com/open-webui/open-webui/releases/tag/v0.14.2'},
    {'tag_name': 'v0.14.1', 'published_at': '2026-12-15T10:00:00Z', 'prerelease': False, 'draft': False,
     'body': '### Fixed\n- General improvements to enhance performance, stability, and security.',
     'html_url': 'https://github.com/open-webui/open-webui/releases/tag/v0.14.1'},
    {'tag_name': 'v0.14.0', 'published_at': '2026-12-07T23:23:39Z', 'prerelease': False, 'draft': False,
     'body': '- **Security Advisory**: This release contains **security fixes**.', 'html_url': 'https://github.com/open-webui/open-webui/releases/tag/v0.14.0'},
    {'tag_name': 'v0.13.5', 'published_at': '2026-11-25T09:37:55Z', 'prerelease': False, 'draft': False, 'body': 'Notes.'},
    {'tag_name': 'nightly', 'published_at': '2026-12-01T00:00:00Z', 'prerelease': False, 'draft': False, 'body': ''}]).encode()


class Veille(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.dossier = MAJ.dossier(self.d)
        self.dossier.mkdir()
        (self.dossier / 'etat.json').write_text(json.dumps({'version': '0.13.5', 'precedente': '', 'reglages': {}}), encoding='utf-8')
        self.cle = CleEssai()
        self.signataires = self.cle.signataires(self.f.c['state_dir'])
        from agent import signature5661 as S
        for nom, val in (('SHIPPED', self.signataires), ('SERVER', Path(self.f.c['state_dir']) / 'absent')):
            p = patch.object(S, nom, val)
            p.start()
            self.addCleanup(p.stop)
        self.lectures = []
        corps = catalogue_json()
        self.fichiers = {Q.CATALOGUE_URL: corps, Q.CATALOGUE_URL + '.sig': self.cle.signer(corps)}

    def lire(self):
        self.lectures.append('releases')
        return RELEASES

    def telecharger(self, url):
        self.lectures.append(url)
        return self.fichiers.get(url)

    def appel(self, route, data=None, qui=('cabinet', 'administrateur')):
        return T113.Interface.appel(self, route, data, qui)

    def test_veille_coupee_aucun_appel(self):
        self.d.setting(Q.VEILLE_ACTIVE, False)
        Q.tick(self.d, lire_releases=self.lire, telecharger=self.telecharger)
        with self.assertRaisesRegex(Stop, 'veille_coupee'):
            Q.verifier(self.d, lire_releases=self.lire, telecharger=self.telecharger, force=True)
        self.assertEqual(self.lectures, [])
        with patch.object(Q, '_lire_releases', side_effect=AssertionError('aucun appel')), \
                patch.object(Q, '_telecharger', side_effect=AssertionError('aucun appel')):
            Q.tick(self.d)
        self.assertIn('Veille coupée', MAJ.carte_html(self.d))
        self.assertIn('Rallumer la veille des versions', MAJ.carte_html(self.d))

    def test_mode_local_strict_aucune_tentative(self):
        self.d.setting('politique5689', {'mode': 'local_strict', 'revision': 1, 'perimetre': 'Serveur du cabinet'})
        with self.assertRaisesRegex(Stop, 'mode_local_strict'):
            Q.verifier(self.d, lire_releases=self.lire, telecharger=self.telecharger, force=True)
        Q.tick(self.d, lire_releases=self.lire, telecharger=self.telecharger)
        self.assertEqual(self.lectures, [])

    def test_veille_hebdomadaire_versions_securite_et_catalogue_signe(self):
        r = Q.verifier(self.d, lire_releases=self.lire, telecharger=self.telecharger)
        self.assertEqual([x['version'] for x in r['publiees']], ['0.14.2', '0.14.1', '0.14.0', '0.13.5'])   # ni préversion, ni étiquette hors forme
        securite = {x['version']: x['securite'] for x in r['publiees']}
        self.assertEqual((securite['0.14.0'], securite['0.14.1']), (True, False))   # la phrase générique ne suffit pas
        self.assertEqual(r['catalogue']['etat'], 'retenu')
        self.assertTrue((self.dossier / 'catalogue-signe.json').is_file() and (self.dossier / 'catalogue-signe.json.sig').is_file())
        n = len(self.lectures)
        Q.tick(self.d, lire_releases=self.lire, telecharger=self.telecharger)       # moins d'une semaine : aucune lecture
        self.assertEqual(len(self.lectures), n)
        # registre des prestataires, journal des décisions et audit
        ligne = self.d.db.execute("SELECT hote, admis FROM prestataires5689 WHERE id='github_versions'").fetchone()
        self.assertEqual((ligne[0], ligne[1]), ('api.github.com', 0))
        self.assertTrue(self.d.db.execute("SELECT 1 FROM policy_decisions5689 WHERE outil='mise_a_jour' AND destination='github_versions'").fetchone())
        self.assertTrue(self.d.db.execute("SELECT 1 FROM audit WHERE action='openwebui56121_veille'").fetchone())
        html = MAJ.carte_html(self.d)
        self.assertIn('correctif de sécurité', html)
        self.assertIn('non encore essayée avec AxiorHub', html)
        self.assertIn('data-version="0.14.1"', html)
        self.assertIn('<code>0.14.1</code> — <span>essayée avec AxiorHub</span>', html)
        self.assertIn('Rien n’est installé automatiquement', html)
        self.assertIn('Fonctions d’Open WebUI qui doublent AxiorHub', html)
        self.assertIn('value="0.14.1"', html)                                       # proposée par le catalogue signé retenu
        cat = {v['version']: v for v in MAJ.catalogue(self.d)}
        self.assertEqual((cat['0.14.0']['origine'], cat['0.14.0']['essai']), ('livre', 'banc'))
        self.assertEqual((cat['0.14.1']['origine'], cat['0.14.1']['essai']), ('signe', 'reel'))

    def test_catalogue_non_signe_altere_ou_absent_ignore_avec_message(self):
        corps = catalogue_json()
        for fichiers, etat, texte in (({Q.CATALOGUE_URL: corps}, 'ignore', 'sans signature'),
                                      ({Q.CATALOGUE_URL: corps + b'\n', Q.CATALOGUE_URL + '.sig': self.cle.signer(corps)}, 'ignore', 'invalide'),
                                      ({}, 'absent', 'Aucun catalogue signé')):
            self.fichiers = fichiers
            r = Q.verifier(self.d, lire_releases=self.lire, telecharger=self.telecharger, force=True)
            self.assertEqual(r['catalogue']['etat'], etat)
            self.assertIn(texte, r['catalogue']['message'])
            self.assertFalse((self.dossier / 'catalogue-signe.json').exists())
            self.assertIn(r['catalogue']['message'], MAJ.carte_html(self.d).replace('&#x27;', "'"))
        self.assertEqual([v['version'] for v in MAJ.catalogue(self.d)], ['0.13.5', '0.14.0'])

    def test_routes_veille_administrateur_seulement(self):
        out = self.appel('veille', {'cle': 'cle-veille-01', 'active': '0'})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertFalse(Q.veille_active(self.d))
        out = self.appel('verifier-versions', {'cle': 'cle-veille-02'})
        self.assertEqual((out['code'], out['json']['error']), ('409', 'veille_coupee'))
        self.assertEqual(self.appel('veille', {'cle': 'cle-veille-03', 'active': '1'}, ('durand@example.test', 'avocat'))['code'], '403')
        self.assertFalse(Q.veille_active(self.d))
        self.assertEqual(self.appel('veille', {'cle': 'cle-veille-04', 'active': '1'})['code'], '200')
        with patch.object(Q, '_lire_releases', self.lire), patch.object(Q, '_telecharger', self.telecharger):
            out = self.appel('verifier-versions', {'cle': 'cle-veille-05'})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('Liste des versions lue', out['json']['message'])
        etat = self.appel('etat')
        self.assertTrue(etat['json']['veille_active'])

    def test_carte_version_au_banc_avertissement_et_retour_automatique(self):
        (self.dossier / 'etat.json').write_text(json.dumps({'version': '0.13.5', 'precedente': '', 'retour_automatique': {
            'version_essayee': '0.14.0', 'version_remise': '0.13.5', 'routes_en_ecart': ['/api/v1/folders/ : statut 404']}}), encoding='utf-8')
        html = MAJ.carte_html(self.d)
        self.assertIn('Retour automatique effectué', html)
        self.assertIn('/api/v1/folders/ : statut 404', html)
        self.assertIn('essayée au banc avec AxiorHub 5.6.121', html)
        out = self.appel('demander', {'cle': 'cle-banc-01', 'action': 'mettre_a_jour', 'version': '0.14.0'})
        self.assertEqual(out['json'].get('error'), 'confirmation_requise')
        out = self.appel('demander', {'cle': 'cle-banc-02', 'action': 'mettre_a_jour', 'version': '0.14.0', 'confirmation_non_essayee': 'on'})
        self.assertEqual(out['code'], '200', out['body'])
        demande = json.loads((self.dossier / 'demande.json').read_text(encoding='utf-8'))
        self.assertEqual((demande['version'], demande['confirmation_non_essayee']), ('0.14.0', True))


class CatalogueLivre(unittest.TestCase):
    def test_0_14_0_empreinte_relevee_et_forme_signable(self):
        data = json.loads((ROOT / 'openwebui-versions.json').read_text(encoding='utf-8'))
        root = _module('openwebui_root_cat', 'openwebui-root.py')
        rev, versions = root.valider_catalogue(data)
        self.assertEqual(versions['0.14.0'], EMPREINTE_0140)
        self.assertEqual(rev, 1)
        v = {x['version']: x for x in data['versions']}
        self.assertEqual((v['0.13.5']['essai'], v['0.14.0']['essai']), ('reel', 'banc'))
        ins = _module('install_openwebui_cat', 'install-openwebui.py')
        self.assertEqual(ins.EMPREINTE, v['0.13.5']['empreinte'])                  # installation neuve : toujours la 0.13.5 essayée
        self.assertEqual(tuple(ins.ENV_DOUBLONS), tuple(root.ENV_DOUBLONS))

    def test_poste_version_et_date_des_dependances(self):
        from agent import openwebui_poste56114 as P
        # 5.6.121 (lot P12, OW9) : la 0.14.0 est livrée sur les postes après un essai d'installation réel (Linux et Windows, qualification
        # complète) ; dépendances telles qu'au lendemain de sa publication sur PyPI (07/12/2026 à 23:30 UTC), à 0 h UTC
        self.assertEqual(P.VERSION, '0.14.0')
        self.assertEqual(P.EXCLURE_APRES, '2026-12-08T00:00:00Z')


if __name__ == '__main__':
    unittest.main()

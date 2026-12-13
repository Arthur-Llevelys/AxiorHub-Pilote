"""5.6.121 (lot P12) : OW9 (Open WebUI 0.14.0 sur les postes, après essai réel), PL6 (moteur du serveur pour les postes trop faibles),
SG6 (pyHanko sur le serveur Linux, environnement séparé).

Données fictives (DURAND, KERVILAC, DOS-001, example.test). Aucun service réel : le transport HTTPS du poste est remplacé par un appel
direct de la route ``/compagnon56118/`` du serveur ; le modèle du serveur est un faux Ollama sur l'adresse de bouclage ; toute résolution de
nom hors de 127.0.0.1, localhost et ::1 lève une erreur ; roues et Python de l'environnement séparé simulés (aucune installation réelle).
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import patch
import zipfile

import test_v56118_delegation as t118
from faux_moteur56118 import FauxOllama
from agent import delegation56118 as D
from agent import horodatage56121 as H
from agent import moteur_serveur56121 as M
from agent import openwebui_poste56114 as OWP
from agent import poste56109 as P
from agent import premier56121 as PR
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]
OWNER = t118.OWNER
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_GETADDRINFO = socket.getaddrinfo
LETTRE = ('Objet : proposition amiable de MARTIN Immobilier — DURAND c. MARTIN\n\nMonsieur,\n\nLa créance de 48 600 € (pièce n° 1) et le '
          'procès-verbal de réception (pièce n° 2) appellent une contre-proposition [À COMPLÉTER : montant].\n\nMe [Votre nom]')


def _resolution_locale(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise OSError('résolution refusée pendant les essais : %s' % hote)
    return _GETADDRINFO(hote, *a, **k)


def _module(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, str(ROOT / chemin))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class _Ollama(FauxOllama):
    def get(self, h):
        if h.path == '/api/tags':
            return h._json({'models': [{'name': m, 'size': 1} for m in self.modeles]})
        return super().get(h)


# ============================================================================================ OW9
class OpenWebUI014(unittest.TestCase):
    def test_version_livree_et_date_des_dependances(self):
        self.assertEqual(OWP.VERSION, '0.14.0')
        self.assertEqual(OWP.EXCLURE_APRES, '2026-12-08T00:00:00Z')     # lendemain de la publication sur PyPI (07/12/2026, 23:30 UTC), à 0 h UTC
        self.assertEqual(OWP.nom_env(OWP.VERSION), 'env-0.14.0')
        self.assertIn('Open WebUI 0.14.0', OWP.LIBELLES_ETAPES['open_webui'])
        self.assertEqual(OWP.PYTHON, '3.12')                              # open-webui 0.14.0 : Python >=3.11,<3.13

    def test_port_d_essai_dans_la_plage_et_hors_des_ports_reserves(self):
        self.assertIn(8791, OWP.PORTS)
        for reserve in (8769, 8797, 8888):                                   # interface du poste, réservés
            self.assertNotIn(reserve, OWP.PORTS)


# ============================================================================================ SG6
def _roue(dossier, nom, contenu=b''):
    p = Path(dossier) / nom
    with zipfile.ZipFile(p, 'w') as z:
        z.writestr(nom.split('-')[0] + '/__init__.py', contenu or ('# roue fictive %s\n' % nom).encode())
    return p, hashlib.sha256(p.read_bytes()).hexdigest()


class PyHankoServeur(unittest.TestCase):
    def setUp(self):
        self.I = _module('installer_pyhanko_essai', 'deploy/pyhanko/installer-pyhanko.py')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__('shutil').rmtree(self.tmp, ignore_errors=True))
        self.roues = self.tmp / 'roues'
        self.roues.mkdir()
        self.lignes = {}
        for nom in ('pyhanko-0.34.1-py3-none-any.whl', 'cryptography-44.0.0-cp39-abi3-manylinux_2_28_x86_64.whl',
                    'cryptography-44.0.0-cp39-abi3-manylinux_2_28_aarch64.whl', 'pyyaml-6.0.3-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl'):
            _p, sha = _roue(self.roues, nom)
            self.lignes.setdefault(nom.split('-')[0], []).append(sha)
        self.exigences = self.tmp / 'exigences.txt'
        self.exigences.write_text(
            '# fictif\npyhanko==0.34.1 --hash=sha256:%s\npyyaml==6.0.3 \\\n    --hash=sha256:%s \\\n    --hash=sha256:%s\n'
            'lxml==6.2.1 ; sys_platform == "darwin" and platform_machine == "x86_64" --hash=sha256:%s\n'
            'cryptography==44.0.0 ; sys_platform == "linux" \\\n    --hash=sha256:%s \\\n    --hash=sha256:%s\n' % (
                self.lignes['pyhanko'][0], 'a' * 64, self.lignes['pyyaml'][0], 'b' * 64, *self.lignes['cryptography']), encoding='utf-8')
        self.commandes = []

    def executer(self, versions=None, echec=()):
        versions = versions or {'pyhanko': '0.34.1', 'cryptography': '44.0.0', 'certvalidator': '0.30.2', 'python': '3.12.3'}

        def fn(args, delai):
            self.commandes.append(args)
            if args[1:3] == ['-m', 'venv']:
                Path(args[-1], 'bin').mkdir(parents=True, exist_ok=True)
                Path(args[-1], 'bin', 'python').write_text('', encoding='utf-8')
            for motif in echec:
                if motif in args:
                    return 1, '', 'refus simulé'
            if args[-1] == '--versions':
                return 0, json.dumps(versions), ''
            return 0, '', ''
        return fn

    def installer(self, **k):
        return self.I.installer(self.tmp / 'racine', self.roues, self.exigences, python='python3', architecture=k.pop('architecture', 'x86_64'),
                                version=k.pop('version', (3, 12)), executer=k.pop('executer', self.executer()), aide='aide.py')

    def test_fichier_reel_des_empreintes_lignes_linux(self):
        texte = (ROOT / 'scripts' / 'pyhanko-requirements.txt').read_text(encoding='utf-8')
        tout = self.I.lire_exigences(texte)
        linux = {x['nom']: x for x in self.I.pour_linux(tout)}
        for nom in ('pyhanko', 'pyhanko-certvalidator', 'asn1crypto', 'oscrypto', 'uritools', 'tzlocal', 'pyyaml', 'lxml', 'requests', 'idna',
                    'urllib3', 'certifi', 'charset-normalizer', 'cryptography', 'cffi', 'pycparser'):
            self.assertIn(nom, linux)
            self.assertTrue(all(len(h) == 64 for h in linux[nom]['empreintes']))
        self.assertEqual((linux['pyhanko']['version'], linux['cryptography']['version']), ('0.34.1', '44.0.0'))
        self.assertTrue(all(x['empreintes'] for x in tout))                     # chaque ligne figée par version ET empreinte

    def test_installation_hors_ligne_puis_deja_faite(self):
        r = self.installer()
        self.assertEqual(r['etat'], 'installe', r)
        venv, pip, controle = self.commandes
        self.assertEqual(venv[:4], ['python3', '-m', 'venv', '--clear'])
        for option in ('--no-index', '--no-deps', '--require-hashes', '--only-binary=:all:', '--no-cache-dir'):
            self.assertIn(option, pip)
        self.assertEqual(pip[pip.index('--find-links') + 1], str(self.roues))
        self.assertNotIn('--index-url', pip)
        self.assertEqual(controle[-3:], ['-B', 'aide.py', '--versions'])
        dest = self.tmp / 'racine' / self.I.DEST
        actuel = json.loads((dest / 'actuel.json').read_text(encoding='utf-8'))
        self.assertEqual(actuel['versions']['pyhanko'], '0.34.1')
        self.assertTrue(Path(actuel['python']).is_file())
        self.assertEqual([p.name for p in dest.iterdir() if p.name.startswith('.')], [])     # aucun dossier temporaire laissé
        self.commandes.clear()
        self.assertEqual(self.installer()['etat'], 'deja')
        self.assertEqual(len(self.commandes), 1)                                           # contrôle seul, rien de réinstallé

    def test_roue_alteree_absente_ou_autre_processeur_rien_installe(self):
        (self.roues / 'pyhanko-0.34.1-py3-none-any.whl').write_bytes(b'altere')
        r = self.installer()
        self.assertEqual((r['etat'], r['manquantes']), ('saute', ['pyhanko==0.34.1']))
        self.assertEqual(self.commandes, [])
        self.assertFalse((self.tmp / 'racine' / self.I.DEST).exists())
        self.assertEqual(self.installer(architecture='riscv64')['etat'], 'saute')
        self.assertEqual(self.installer(version=(3, 10))['etat'], 'saute')

    def test_echec_de_pip_ou_du_controle_aucune_bascule(self):
        r = self.installer(executer=self.executer(echec=('--require-hashes',)))
        self.assertEqual(r['etat'], 'echec')
        dest = self.tmp / 'racine' / self.I.DEST
        self.assertFalse((dest / 'actuel.json').exists())
        self.assertEqual(list(dest.iterdir()), [])                                         # environnement temporaire retiré
        r = self.installer(executer=self.executer(versions={'erreur': 'ImportError'}))
        self.assertEqual(r['etat'], 'echec')
        self.assertFalse((dest / 'actuel.json').exists())

    def test_paquet_debian_roues_verifiees(self):
        b = _module('build_deb_essai', 'scripts/build-deb.py')
        manifeste = {'roues': {p.name: {'octets': p.stat().st_size, 'sha256': hashlib.sha256(p.read_bytes()).hexdigest()}
                               for p in self.roues.iterdir()}}
        (self.roues / b.PYHANKO_MANIFESTE).write_text(json.dumps(manifeste), encoding='utf-8')
        fichiers = b.pyhanko_files(self.roues, self.exigences)
        noms = sorted(n for n, _d, _m in fichiers)
        self.assertTrue(all(n.startswith('./usr/share/axiorhub-pilote/pyhanko-roues/') for n in noms))
        self.assertEqual(len(noms), 5)
        self.assertTrue(all(m == 0o644 for _n, _d, m in fichiers))
        (self.roues / 'intrus.whl').write_bytes(b'x')
        with self.assertRaises(RuntimeError):
            b.pyhanko_files(self.roues, self.exigences)                                    # fichier hors manifeste
        (self.roues / 'intrus.whl').unlink()
        _p, _sha = _roue(self.roues, 'pyhanko-0.34.1-py3-none-any.whl', b'autre contenu')
        with self.assertRaises(RuntimeError):
            b.pyhanko_files(self.roues, self.exigences)                                    # roue modifiée

    def test_preparation_refuse_une_empreinte_non_listee_et_un_hote_etranger(self):
        prep = _module('preparer_pyhanko_essai', 'scripts/preparer-pyhanko.py')

        def lire(url, limite):
            if url.startswith('https://pypi.org/pypi/'):
                return json.dumps({'urls': [{'filename': 'pyhanko-0.34.1-py3-none-any.whl', 'digests': {'sha256': 'c' * 64}, 'size': 3,
                                             'url': 'https://files.pythonhosted.org/fictif.whl'}]}).encode()
            raise AssertionError('aucun téléchargement attendu : %s' % url)
        with self.assertRaises(SystemExit):
            prep.preparer(self.tmp / 'sortie', ('x86_64',), lire=lire)
        with self.assertRaises(SystemExit):
            prep._lire('https://pypi.example.test/pypi/pyhanko/json', 10)
        self.assertEqual([p for p in (self.tmp / 'sortie').iterdir() if p.suffix == '.whl'], [])

    def test_horodatage_par_l_environnement_separe(self):
        env = self.tmp / 'pyhanko56121'
        python = env / 'env-0123456789abcdef' / 'bin' / 'python'
        python.parent.mkdir(parents=True)
        python.write_text('', encoding='utf-8')
        (env / 'actuel.json').write_text(json.dumps({'python': str(python)}), encoding='utf-8')
        posix = types.SimpleNamespace(name='posix')
        with patch.object(H, 'ENV_SEPARE', env), patch.object(H, 'os', posix):
            self.assertEqual(H.env_separe(), python)
            (env / 'actuel.json').write_text(json.dumps({'python': str(self.tmp / 'ailleurs' / 'bin' / 'python')}), encoding='utf-8')
            self.assertIsNone(H.env_separe())                                              # Python hors du dossier de l'environnement : ignoré
        with patch.object(H, 'env_separe', lambda: python), patch.object(H, '_dans_le_processus', lambda: False), patch.object(H, '_poste', lambda: False):
            self.assertTrue(H.pyhanko_disponible())
            self.assertIn('pyHanko installé dans un environnement séparé', H.section_html(self.desk_html(), False))
        with patch.object(H, 'env_separe', lambda: None), patch.object(H, '_dans_le_processus', lambda: False), patch.object(H, '_poste', lambda: False):
            self.assertIn('Serveur Linux : la vérification se fait sans pyHanko', H.section_html(self.desk_html(), False))
            self.assertEqual(H.verifier_pyhanko(b'0', b'1' * 32), {'disponible': False})

    def desk_html(self):
        class _Desk:
            c = {'state_dir': str(self.tmp)}

            def settings(self, *a, **k):
                return {}
        return _Desk()

    def test_aide_isolee_appelee_par_un_processus_separe(self):
        """L'aide est lancée en mode isolé avec le Python désigné (ici celui des essais, sans pyHanko) : verdict « erreur », jamais d'exception."""
        with patch.object(H, 'env_separe', lambda: Path(sys.executable)), patch.object(H, '_dans_le_processus', lambda: False):
            if importlib.util.find_spec('pyhanko') is not None:
                self.skipTest('pyHanko présent dans le Python des essais')
            out = H.verifier_pyhanko(b'\x30\x00', hashlib.sha256(b'DOS-001').digest(), [b'\x30\x00'])
        self.assertEqual((out['disponible'], out['moteur']), (True, 'environnement_separe'))
        self.assertIn('erreur', out)


# ============================================================================================ PL6
class MoteurServeur(t118.Base):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', _resolution_locale)
        p.start()
        self.addCleanup(p.stop)
        self.ollama = _Ollama(modeles=('qwen3:8b',), repondre=lambda corps: LETTRE)
        self.addCleanup(self.ollama.arreter)
        self.desk.c['ollama'] = {'url': self.ollama.url, 'model': 'qwen3:8b', 'context_mode': 'fixe', 'num_ctx': 32768}
        self.desk.c['model_routing'] = {'fast_model': 'qwen3:8b', 'complex_model': 'qwen3:8b', 'control_model': 'qwen3:8b'}
        from agent.membres5650 import SCHEMA
        self.desk.db.execute(SCHEMA)
        self.desk.db.execute("INSERT OR REPLACE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,?,?)",
                             (OWNER, 'Me DURAND', 'avocat', '2026-01-01', '2026-01-01'))
        self.desk.db.commit()
        M.FILE = M._File()
        M._ETAT.clear()
        PR._SONDE_IA.clear()
        for cible, valeur in ((M, 'pause'), (PR, 'PAUSE_ETAPE')):
            p = patch.object(cible, valeur, (lambda s: time.sleep(0.01)) if valeur == 'pause' else 0)
            p.start()
            self.addCleanup(p.stop)

    def transport_fil(self, url, corps):
        """Comme ``transport``, depuis un autre fil (travail du premier écran) : la base du serveur est ouverte dans CE fil, comme le fait
        le serveur web à chaque requête."""
        from urllib.parse import urlsplit
        from agent.desk import Desk
        serveur = Desk(self.desk.c)
        try:
            env = {'REQUEST_METHOD': 'POST', 'wsgi.url_scheme': 'https', 'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/json',
                   'wsgi.input': io.BytesIO(corps), 'REMOTE_ADDR': '203.0.113.7'}
            out = D.route_compagnon(serveur, env, urlsplit(url).path, urlsplit(t118.SERVEUR))
        finally:
            serveur.db.close()
        return int(out['status'][:3]), json.loads(out['body'])

    def messages(self, texte='Préparer la réponse au courriel de M. DURAND (dossier fictif DOS-001).'):
        return [{'role': 'system', 'content': 'Projet de lettre à relire.'}, {'role': 'user', 'content': texte}]

    def poste_row(self, d):
        return dict(self.desk.db.execute('SELECT * FROM poste56109_postes WHERE id=?', (D.lien(d)['poste'],)).fetchone())

    def test_redaction_confiee_au_modele_local_du_serveur(self):
        d = self.relier()
        e_ = M.etat_poste(d, transport=self.transport)
        self.assertEqual((e_['relie'], e_['disponible'], e_['modele']), (True, True, 'qwen3:8b'))
        texte = M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(texte, LETTRE)
        [req] = self.ollama.requetes_chat()                                                     # le modèle LOCAL du serveur a rédigé
        self.assertIn('DOS-001', json.dumps(req, ensure_ascii=False))
        audit = json.dumps([dict(r) for r in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False, default=str)
        self.assertIn('moteur_serveur56121_demande', audit)
        self.assertNotIn('Préparer la réponse', audit)                                           # journal sans contenu
        self.assertNotIn('Objet : proposition', audit)
        audit_poste = json.dumps([dict(r) for r in d.db.execute('SELECT * FROM audit')], ensure_ascii=False, default=str)
        self.assertIn('moteur_serveur56121_recu', audit_poste)
        self.assertNotIn('Objet : proposition', audit_poste)
        self.assertEqual(M.FILE.tickets, {})                                                    # texte rendu puis oublié

    def test_file_pleine_plafond_du_poste_et_par_heure(self):
        M.enregistrer_reglages(self.desk, (OWNER, 'administrateur'), {'file_max': 2, 'par_poste': 1, 'par_heure': 2})
        bloque, libere = threading.Event(), threading.Event()

        def lent(cfg, messages, etape, longueur, temperature):
            bloque.set()
            libere.wait(10)
            return LETTRE
        with patch.dict(M.GENERATEUR, {'fn': lent}):
            d1, d2, d3 = self.relier('Poste A'), self.relier('Poste B'), self.relier('Poste C')
            for d in (d1, d2, d3):
                self.tirer(d)
            a = M.soumettre(self.desk, self.poste_row(d1), {'messages': self.messages()})
            self.assertTrue(bloque.wait(5))
            with self.assertRaises(Stop) as ex:
                M.soumettre(self.desk, self.poste_row(d1), {'messages': self.messages()})
            self.assertEqual(str(ex.exception), 'plafond_poste')
            M.soumettre(self.desk, self.poste_row(d2), {'messages': self.messages()})
            with self.assertRaises(Stop) as ex:                                                  # au poste : un refus lisible, sans attente
                M.rediger(d3, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
            self.assertEqual(str(ex.exception), 'serveur_plein')
            self.assertIn('Le serveur du cabinet est occupé', M.message(str(ex.exception)))
            statut, rep = self.transport(t118.SERVEUR + '/compagnon56118/ia_demande',
                                         json.dumps(D._enveloppe(d3, D.lien(d3), 'ia_demande', {'messages': self.messages()})).encode())
            self.assertEqual((statut, rep['error']), (503, 'serveur_plein'))
            libere.set()
            fin = time.monotonic() + 10
            while M.FILE.actifs() and time.monotonic() < fin:
                time.sleep(0.02)
            self.assertEqual(M.resultat(self.poste_row(d1), {'ticket': a['ticket']})['texte'], LETTRE)
            with self.assertRaises(Stop) as ex:                                                  # autre poste : son ticket n'est pas lisible
                M.resultat(self.poste_row(d2), {'ticket': a['ticket']})
            self.assertEqual(str(ex.exception), 'ticket_introuvable')
            M.soumettre(self.desk, self.poste_row(d1), {'messages': self.messages()})
            fin = time.monotonic() + 10
            while M.FILE.actifs() and time.monotonic() < fin:
                time.sleep(0.02)
            with self.assertRaises(Stop) as ex:
                M.soumettre(self.desk, self.poste_row(d1), {'messages': self.messages()})
            self.assertEqual(str(ex.exception), 'plafond_poste_heure')

    def test_droits_du_compte_et_postes_non_approuves_ou_revoques(self):
        d = self.relier()
        self.desk.db.execute("UPDATE membres5650 SET role='client' WHERE owner=?", (OWNER,))
        self.desk.db.commit()
        with self.assertRaises(Stop) as ex:
            M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(str(ex.exception), 'compte_sans_droit')
        self.assertEqual(self.ollama.requetes_chat(), [])
        attente = self.relier('Poste en attente', approuver=False)
        with self.assertRaises(Stop) as ex:
            M.rediger(attente, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(str(ex.exception), 'poste_a_approuver')
        P.revoquer_poste(self.desk, self.acteur, D.lien(d)['poste'])
        with self.assertRaises(Stop) as ex:
            M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(str(ex.exception), 'poste_revoque')
        with self.assertRaises(Stop) as ex:                                                     # révoqué : plus aucun appel
            M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(str(ex.exception), 'poste_revoque')
        self.assertEqual(self.ollama.requetes_chat(), [])

    def test_politique_des_donnees_des_deux_cotes(self):
        d = self.relier()
        from agent import data_policy5689 as dp
        vrai = dp.exiger
        appels = []

        def espion(config, outil, destination, **options):
            appels.append((destination, options.get('local'), options.get('acteur'), options.get('role')))
            return vrai(config, outil, destination, **options)
        with patch.object(dp, 'exiger', espion):
            M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertIn(('serveur_cabinet', True, OWNER, 'avocat'), appels)                         # poste, avant l'envoi
        self.assertIn(('ollama', True, OWNER, 'avocat'), appels)                                  # serveur, au nom du compte du poste

        def refus(config, outil, destination, **options):
            if destination == 'ollama' and options.get('acteur') == OWNER:
                raise Stop('dossier_reserve')
            return vrai(config, outil, destination, **options)
        with patch.object(dp, 'exiger', refus):
            with self.assertRaises(Stop) as ex:
                M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
        self.assertEqual(str(ex.exception), 'dossier_reserve')
        self.assertIn('réservé', M.message('dossier_reserve'))

    def test_jamais_un_service_externe(self):
        d = self.relier()
        externe = {'provider_type': 'openai_local', 'url': 'https://ia.example.test/v1', 'model': 'modele-fictif'}
        with self.assertRaises(Stop) as ex:
            M._generer_local(externe, self.messages(), 'premier_essai_reponse', 200, 0.3)
        self.assertEqual(str(ex.exception), 'moteur_serveur_indisponible')
        with patch.object(M, 'config_moteur', lambda config: None):
            self.assertEqual(M.etat_poste(d, transport=self.transport, frais=True)['disponible'], False)
            with self.assertRaises(Stop) as ex:
                M.rediger(d, self.messages(), 'premier_essai_reponse', (OWNER, 'avocat'), transport=self.transport)
            self.assertEqual(str(ex.exception), 'moteur_serveur_indisponible')
        M.enregistrer_reglages(self.desk, (OWNER, 'administrateur'), {'actif': False})
        e_ = M.etat_poste(d, transport=self.transport, frais=True)
        self.assertEqual((e_['disponible'], e_['message']), (False, M.MESSAGES['moteur_serveur_desactive']))

    def test_premier_ecran_poste_trop_faible_choix_du_serveur(self):
        d = self.relier()
        self.tirer(d)
        from faux_ollama56108 import FausseSonde
        with patch.object(PR, 'SONDE', FausseSonde(plateforme='windows', ram=4.0, coeurs=2, disque=40.0)), \
                patch.dict(D.TRANSPORT, {'fn': self.transport_fil}), patch.object(PR, '_candidats_locaux', lambda config: []):
            e_ = PR.etat(d, OWNER, 'administrateur', poste=True)
            self.assertTrue(e_['machine']['trop_faible'])
            self.assertEqual((e_['serveur']['relie'], e_['serveur']['disponible']), (True, True))
            with self.assertRaises(Stop):
                PR.enregistrer_choix(d, OWNER, 'avocat', {'mode': 'serveur'})                  # administrateur seulement
            out = PR.enregistrer_choix(d, OWNER, 'administrateur', {'mode': 'serveur'})
            self.assertIn('IA du serveur du cabinet', out['message'])
            ia = PR.ia_prete(d)
            self.assertEqual((ia['prete'], ia['source']), (True, 'serveur'))
            r = PR.lancer_travail(d, OWNER, 'administrateur', {})
            t = PR.TRAVAUX[r['id']]
            fin = time.monotonic() + 20
            while t.etat not in ('termine', 'echec') and time.monotonic() < fin:
                time.sleep(0.05)
            self.assertEqual((t.etat, t.mode), ('termine', 'reel'), (getattr(t, 'erreur', ''), getattr(t, 'note', '')))
            self.assertIn('serveur du cabinet', t.origine)
            self.assertIn('pièce n° 1', t.texte)
            M.enregistrer_reglages(self.desk, (OWNER, 'administrateur'), {'file_max': 1})
            with patch.dict(M.GENERATEUR, {'fn': lambda *a: (time.sleep(1.0), LETTRE)[1]}):
                M.soumettre(self.desk, self.poste_row(self.relier('Poste occupant')), {'messages': self.messages()})
                M._ETAT.clear()
                r = PR.lancer_travail(d, OWNER, 'administrateur', {})
                t = PR.TRAVAUX[r['id']]
                fin = time.monotonic() + 20
                while t.etat not in ('termine', 'echec') and time.monotonic() < fin:
                    time.sleep(0.05)
            self.assertEqual(t.mode, 'simule')                                                    # file pleine : exemple préparé, dit tel quel
            self.assertIn('Le serveur du cabinet est occupé', t.note)

    def test_poste_non_relie_rien_n_est_propose_ni_appele(self):
        f = t118.fixtures.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        from agent.desk import Desk
        d = Desk(f.c)
        self.addCleanup(d.db.close)

        def interdit(url, corps):
            raise AssertionError('aucun appel sans lien')
        e_ = M.etat_poste(d, transport=interdit)
        self.assertEqual((e_['relie'], e_['disponible']), (False, False))
        with self.assertRaises(Stop) as ex:
            PR.enregistrer_choix(d, OWNER, 'administrateur', {'mode': 'serveur'})
        self.assertEqual(str(ex.exception), 'poste_non_relie')

    def test_reglages_et_section_administrateur(self):
        self.assertFalse(M.allowed('avocat', 'POST', M.PREFIXE + 'regler'))
        self.assertTrue(M.allowed('administrateur', 'GET', M.PREFIXE + 'etat'))
        with self.assertRaises(Stop):
            M.enregistrer_reglages(self.desk, (OWNER, 'avocat'), {'actif': False})
        with self.assertRaises(Stop):
            M.enregistrer_reglages(self.desk, (OWNER, 'administrateur'), {'file_max': 0})
        r = M.enregistrer_reglages(self.desk, (OWNER, 'administrateur'), {'actif': False, 'par_poste': 3})
        self.assertEqual((r['actif'], r['par_poste'], r['simultanes']), (False, 3, 1))
        with patch('agent.chatgpt5697.est_poste', lambda: False):
            html = M.section_html(self.desk, '/p', 'administrateur')
            self.assertIn('data-api="m56121/moteur-serveur/regler"', html)
            self.assertIn('Le serveur ne rédige pas pour les postes.', html)
            self.assertNotIn('<form', M.section_html(self.desk, '/p', 'avocat'))
        with patch('agent.chatgpt5697.est_poste', lambda: True):
            self.assertEqual(M.section_html(self.desk, '/p', 'administrateur'), '')          # un poste n'a rien à partager


if __name__ == '__main__':
    unittest.main()

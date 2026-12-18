"""5.6.124, lot 5 : PolyTalk (traduction en direct, AGPL-3.0) installé « par boutons » sur le serveur installé par paquet.

Lanceur root ``configure-polytalk-serveur.py`` exercé sur une machine SIMULÉE (racine de fichiers temporaire, faux ``docker`` et
``docker compose``, faux ``ss``, fausse Ollama et fausse santé de PolyTalk, archive fictive construite ici) : rien n'est téléchargé, construit
ni installé, aucun service réel n'est contacté (toute résolution de nom hors de la boucle locale lève une erreur ; ``subprocess.run`` réel
interdit). Interface (``polytalk_serveur56124`` par les routes ``m56113/traduction/installation/*``) : liste fermée, récapitulatif exigé et
non périmé, mode local strict, « Bientôt disponible » tant que le lanceur n'est pas qualifié, poste sans Docker Desktop (lien), « Tester une
phrase » sur une fausse PolyTalk (rien n'est gardé). Données fictives seulement (example.test, modèles « modele-essai »).
"""
import base64
from datetime import datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import tarfile
import tempfile
import unittest
from unittest.mock import patch

from agent import data_policy5689 as dp, polytalk_serveur56124 as S, traduction56113 as T
from agent.common import Stop
from test_v56109_historique import ADMIN, DURAND
import test_v56113_traduction as t113

R = S.racine()
ROOT = Path(__file__).resolve().parents[1]
_VRAI_GETADDRINFO = socket.getaddrinfo


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *a, **k)


def archive_fictive(extra=None):
    """Archive .tar.gz fictive ayant la forme de celle de GitHub (dossier de premier niveau, fichiers exigés) ; aucun code de PolyTalk."""
    fichiers = {'docker-compose.yml': 'services:\n  polytalk:\n    build: .\n', 'Dockerfile': 'FROM exemple-fictif\n',
                'app/main.py': '# fictif\n', 'config/config.yaml.example': 'media:\n  save_media: true\n', 'stt/Dockerfile': 'FROM exemple-fictif\n'}
    tampon = io.BytesIO()
    with tarfile.open(fileobj=tampon, mode='w:gz') as t:
        racine = tarfile.TarInfo('polytalk-0.4.0-ce')
        racine.type = tarfile.DIRTYPE
        t.addfile(racine)
        for nom, texte in fichiers.items():
            donnees = texte.encode('utf-8')
            info = tarfile.TarInfo('polytalk-0.4.0-ce/' + nom)
            info.size = len(donnees)
            t.addfile(info, io.BytesIO(donnees))
        for info in extra or ():
            t.addfile(info, io.BytesIO(b'') if info.isfile() else None)
    return tampon.getvalue()


ARCHIVE = archive_fictive()
EMPREINTE = hashlib.sha256(ARCHIVE).hexdigest()


class _Reponse:
    def __init__(self, corps, status=200):
        self.status, self._corps = status, corps

    def read(self, n=-1):
        return self._corps

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class FausseMachine:
    """Serveur simulé : faux ``docker`` / ``docker compose`` / ``ss`` / ``nvidia-smi``, fausse Ollama, fausse santé de PolyTalk."""

    def __init__(self, racine):
        self.racine = Path(racine)
        self.racine.mkdir(parents=True, exist_ok=True)
        self.commandes, self.telechargements = [], []
        self.sans_docker, self.compose_version, self.ollama, self.repond, self.en_marche = False, '2.29.1', True, True, False
        self.archive = ARCHIVE
        config = self.racine / 'etc' / 'axiorhub-mail-agent' / 'config.json'
        config.parent.mkdir(parents=True, exist_ok=True)
        config.write_text(json.dumps({'ollama': {'model': 'modele-essai:8b'}}), encoding='utf-8')

    def systeme(self):
        return R.Systeme(self.racine, executer=self.executer, telecharger=self.telecharger, ouvrir=self.ouvrir, delai_sante=0.2, pause_sante=0)

    def fichier(self, p):
        return self.racine / str(p).replace('\\', '/').lstrip('/')

    def telecharger(self, url, cible):
        self.telechargements.append(url)
        cible.parent.mkdir(parents=True, exist_ok=True)
        cible.write_bytes(self.archive)
        return hashlib.sha256(self.archive).hexdigest()

    def ouvrir(self, url, timeout=10):
        if url.endswith('/api/tags'):
            if not self.ollama:
                raise OSError('Ollama arrêtée (simulée)')
            return _Reponse(json.dumps({'models': [{'name': 'modele-essai:8b'}, {'name': 'autre-modele:3b'}]}).encode())
        if url.endswith('/api/health') and self.en_marche and self.repond:
            return _Reponse(json.dumps({'status': 'healthy', 'version': '0.4.0'}).encode())
        raise OSError('PolyTalk ne répond pas (simulée)')

    def executer(self, args, cwd=None):
        self.commandes.append(list(args))
        if args[:2] == ['docker', 'version']:
            return (1, '') if self.sans_docker else (0, '27.3.1\n')
        if args[:4] == ['docker', 'compose', 'version', '--short']:
            return (1, '') if self.sans_docker else (0, self.compose_version + '\n')
        if args[:2] == ['ss', '-Hltn']:
            return 0, 'LISTEN 0 128 0.0.0.0:443 0.0.0.0:*\nLISTEN 0 128 127.0.0.1:9100 0.0.0.0:*\nLISTEN 0 128 127.0.0.1:9104 0.0.0.0:*\n'
        if args[:2] == ['docker', 'compose']:
            if 'up' in args or 'start' in args:
                self.en_marche = True
            elif 'down' in args or 'stop' in args:
                self.en_marche = False
            elif 'ps' in args:
                return 0, ('a1b2c3\n' if self.en_marche else '')
            return 0, ''
        return 127, ''

    def compose(self, verbe):
        return [c for c in self.commandes if c[:2] == ['docker', 'compose'] and verbe in c]


class Garde(unittest.TestCase):
    def garder(self):
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local), patch.object(R, 'disque_libre', return_value=60 * 1024 ** 3),
                  patch('subprocess.run', side_effect=AssertionError('aucune commande réelle dans les essais'))):
            p.start()
            self.addCleanup(p.stop)

    def qualifier(self):
        for p in (patch.object(R, 'QUALIFIE', True), patch.object(R, 'EMPREINTE_ARCHIVE', EMPREINTE)):
            p.start()
            self.addCleanup(p.stop)


# ------------------------------------------------------------------------------------------------ lanceur root (machine simulée)
class Lanceur(Garde):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='pt124-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.machine = FausseMachine(self.tmp / 'racine')
        self.dossier = self.tmp / 'demandes'
        self.dossier.mkdir()
        self.garder()

    def demander(self, **data):
        (self.dossier / 'demande.json').write_text(json.dumps(data), encoding='utf-8')
        return R.appliquer_demande(self.dossier, self.machine.systeme(), verrou_chemin=str(self.tmp / 'sans' / 'verrou'))

    def etat(self):
        return json.loads((self.dossier / 'etat.json').read_text(encoding='utf-8'))

    def prive(self):
        return json.loads(self.machine.fichier(R.ETAT_PRIVE).read_text(encoding='utf-8'))

    def installer(self):
        self.assertEqual(self.demander(action='preparer')['etat'], 'reussie')
        r = self.demander(action='installer', empreinte=self.etat()['recapitulatif']['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        return r

    def test_PT1_liste_fermee_version_figee_et_non_qualifie_a_la_livraison(self):
        self.assertEqual(R.valider_demande({'action': 'preparer', 'commande': 'sh', 'source': '/tmp/x', 'image': 'autre:latest'}),
                         {'action': 'preparer', 'id': '', 'par': ''})
        self.assertEqual(R.valider_demande({'action': 'configurer', 'modele': 'modele-essai:8b', 'port': 9105})['port'], 9105)
        for data, code in (({'action': 'executer'}, 'action_inconnue'), ({'action': 'installer'}, 'parametre_manquant'),
                           ({'action': 'installer', 'empreinte': 'ABC'}, 'valeur_invalide'), ({'action': 'configurer', 'port': 80}, 'valeur_invalide'),
                           ({'action': 'configurer', 'port': '9105'}, 'valeur_invalide'), ({'action': 'configurer', 'modele': 'x; rm -rf /'}, 'valeur_invalide'),
                           ({'action': 'desinstaller', 'supprimer_donnees': 'oui'}, 'valeur_invalide'), ('texte', 'demande_refusee')):
            with self.assertRaises(R.Refus) as ctx:
                R.valider_demande(data)
            self.assertEqual(str(ctx.exception), code)
        self.assertEqual(R.VERSION_POLYTALK, 'v0.4.0-ce')
        self.assertRegex(R.REVISION, r'^[0-9a-f]{40}$')
        self.assertEqual(R.ARCHIVE_URL, 'https://github.com/PolyTalkIO/polytalk/archive/refs/tags/v0.4.0-ce.tar.gz')
        self.assertFalse(R.QUALIFIE)                                    # livré non qualifié…
        self.assertEqual(R.EMPREINTE_ARCHIVE, '')                       # …et empreinte à relever à la qualification
        self.assertEqual(R.ports_proposes(), tuple(range(9100, 9120)))  # ports de la commande d'administration, repris
        r = self.demander(action='preparer')                           # non qualifié : refus, rien n'est lancé
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'polytalk_non_qualifie'))
        self.assertEqual(self.machine.commandes, [])

    def test_PT2_recapitulatif_sans_rien_telecharger_puis_installation_fermee(self):
        self.qualifier()
        r = self.demander(action='preparer')
        self.assertEqual(r['etat'], 'reussie', r)
        recap = self.etat()['recapitulatif']
        self.assertEqual((recap['version'], recap['revision'], recap['empreinte'], recap['port']), (R.VERSION_POLYTALK, R.REVISION, EMPREINTE, 9101))
        self.assertEqual((recap['modele'], recap['modele_present'], recap['ollama'], recap['compose']), ('modele-essai:8b', True, True, '2.29.1'))
        self.assertTrue(recap['empreinte_figee'] and recap['disque_suffisant'] and recap['premiere_preparation'])
        self.assertEqual(recap['images_de_base'], list(R.IMAGES_DE_BASE))
        self.assertEqual(self.machine.telechargements, [])                                  # rien téléchargé au récapitulatif
        self.assertEqual(self.machine.compose('up'), [])
        r = self.demander(action='installer', empreinte='0' * 64)                          # autre empreinte : rien n'est fait
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'empreinte_differente_du_recapitulatif'))
        self.assertEqual(self.machine.telechargements, [])
        r = self.demander(action='installer', empreinte=EMPREINTE)
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertEqual(self.machine.telechargements, [R.ARCHIVE_URL])
        ups = self.machine.compose('up')
        self.assertEqual(len(ups), 2)                                                       # préparation (modèles), puis réseaux fermés
        self.assertIn('--force-recreate', ups[1])
        self.assertEqual(len(self.machine.compose('down')), 1)
        self.assertTrue(all('axiorhub-polytalk' in c for c in self.machine.compose('up')))
        PI = R.PI()
        surcharge = self.machine.fichier(PI.SURCHARGE).read_text(encoding='utf-8')
        for morceau in ('"127.0.0.1:9101:8000"', '  polytalk-network:\n    internal: true', 'enable_ip_masquerade: "false"', 'type: tmpfs',
                        'TRANSLATION_MODEL: "modele-essai:8b"', 'VISUAL_CONTEXT_ENABLED: "false"', 'WHISPER_API_KEY: ""'):
            self.assertIn(morceau, surcharge)
        self.assertNotIn('0.0.0.0', surcharge)
        source = self.machine.fichier(R.HOME / 'polytalk-0.4.0-ce')
        self.assertIn('save_media: false', (source / 'config' / 'config.yaml').read_text(encoding='utf-8'))
        inst = json.loads(self.machine.fichier(PI.ETAT).read_text(encoding='utf-8'))
        self.assertEqual((inst['port'], inst['revision'], inst['modele'], inst['version'], inst['par']), (9101, R.REVISION, 'modele-essai:8b', 'v0.4.0-ce', 'boutons'))
        with patch.dict(os.environ, {'AXIORHUB_POLYTALK_ETAT': str(self.machine.fichier(PI.ETAT))}):
            self.assertEqual((T.installation()['port'], T.installation()['modele']), (9101, 'modele-essai:8b'))   # lu tel quel par AxiorHub
        etat = self.etat()
        self.assertEqual((etat['installe'], etat['service'], etat['port'], etat['derniere_action']['etat']), (True, 'actif', 9101, 'reussie'))

    def test_PT3_recapitulatif_requis_et_perime(self):
        self.qualifier()
        r = self.demander(action='installer', empreinte=EMPREINTE)
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'recapitulatif_requis'))
        self.demander(action='preparer')
        prive = self.prive()
        prive['recapitulatif']['le'] = (datetime.now(timezone.utc) - timedelta(hours=30)).replace(microsecond=0).isoformat()
        self.machine.fichier(R.ETAT_PRIVE).write_text(json.dumps(prive), encoding='utf-8')
        r = self.demander(action='installer', empreinte=EMPREINTE)
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'recapitulatif_perime'))
        self.assertEqual(self.machine.telechargements, [])
        recap = dict(prive['recapitulatif'], le=R.maintenant())
        self.assertEqual(R.recapitulatif_valide(recap), '')
        self.assertEqual(R.recapitulatif_valide(dict(recap, version='v0.3.0-ce')), 'recapitulatif_perime')
        self.assertEqual(R.recapitulatif_valide(dict(recap, empreinte='a' * 64)), 'recapitulatif_perime')
        self.assertEqual(R.recapitulatif_valide({}), 'recapitulatif_requis')

    def test_PT4_archive_controlee_empreinte_non_figee_et_contenu_refuse(self):
        self.qualifier()
        self.demander(action='preparer')
        self.machine.archive = archive_fictive() + b'autre'                               # contenu reçu différent de l'empreinte figée
        r = self.demander(action='installer', empreinte=EMPREINTE)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'empreinte_archive_differente'))
        self.assertEqual(self.machine.compose('up'), [])
        self.assertFalse(self.machine.fichier(R.CACHE / 'polytalk-v0.4.0-ce.tar.gz').exists())
        with patch.object(R, 'EMPREINTE_ARCHIVE', ''):                                     # empreinte non relevée : installation refusée
            self.demander(action='preparer')
            self.assertFalse(self.etat()['recapitulatif']['empreinte_figee'])
            r = self.demander(action='installer', empreinte='b' * 64)
            self.assertEqual((r['etat'], r['motif']), ('refusee', 'empreinte_non_figee'))
        lien = tarfile.TarInfo('polytalk-0.4.0-ce/lien')
        lien.type, lien.linkname = tarfile.SYMTYPE, '/etc/shadow'
        sortant = tarfile.TarInfo('polytalk-0.4.0-ce/../../etc/cron.d/x')
        for extra in ([lien], [sortant]):
            chemin = self.tmp / 'archive-refusee.tar.gz'
            chemin.write_bytes(archive_fictive(extra))
            with self.assertRaises(R.Refus) as ctx:
                R.membres_archive(chemin)
            self.assertEqual(str(ctx.exception), 'archive_inattendue')

    def test_PT5_configurer_arreter_demarrer_desinstaller(self):
        self.qualifier()
        self.installer()
        PI = R.PI()
        r = self.demander(action='configurer', modele='autre-modele:3b', port=9106)
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertIn('"127.0.0.1:9106:8000"', self.machine.fichier(PI.SURCHARGE).read_text(encoding='utf-8'))
        inst = json.loads(self.machine.fichier(PI.ETAT).read_text(encoding='utf-8'))
        self.assertEqual((inst['port'], inst['modele']), (9106, 'autre-modele:3b'))
        self.assertFalse(any('--build' in c for c in self.machine.compose('up')[2:]))      # reconfiguration : ni construction ni téléchargement
        r = self.demander(action='configurer', port=9104)                                  # port déjà pris
        self.assertEqual((r['etat'], r['motif']), ('echec', 'port_pris'))
        self.assertEqual(self.demander(action='arreter')['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'arrete')
        self.assertEqual(self.demander(action='demarrer')['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'actif')
        self.assertEqual(self.demander(action='desinstaller')['etat'], 'reussie')
        self.assertFalse(self.machine.fichier(PI.ETAT).exists() or self.machine.fichier(PI.SURCHARGE).exists())
        source = self.machine.fichier(R.HOME / 'polytalk-0.4.0-ce')
        self.assertTrue(source.is_dir())                                                    # sources et modèles gardés sans demande expresse
        self.assertNotIn('--volumes', self.machine.compose('down')[-1])
        self.assertEqual(self.etat()['service'], 'absent')
        self.installer()                                                                    # modèles déjà préparés : une seule montée
        self.assertEqual(self.demander(action='desinstaller', supprimer_donnees=True)['etat'], 'reussie')
        self.assertIn('--volumes', self.machine.compose('down')[-1])
        self.assertIn('--rmi', self.machine.compose('down')[-1])
        self.assertFalse(source.exists())

    def test_PT6_docker_compose_ollama_annulation(self):
        self.qualifier()
        self.machine.compose_version = '2.20.2'
        self.assertEqual(self.demander(action='preparer')['motif'], 'docker_compose_trop_ancien')
        self.machine.compose_version = '2.29.1'
        self.machine.ollama = False
        self.assertEqual(self.demander(action='preparer')['motif'], 'ollama_injoignable')
        self.machine.sans_docker = True
        self.assertEqual(self.demander(action='preparer')['motif'], 'docker_absent')
        self.machine.sans_docker, self.machine.ollama = False, True
        (self.dossier / 'annulation').write_text('', encoding='utf-8')
        r = self.demander(action='preparer')
        self.assertEqual((r['etat'], r['motif']), ('annulee', 'operation_annulee'))
        self.assertFalse((self.dossier / 'annulation').exists())
        self.demander(action='preparer')
        self.machine.repond = False                                                         # construite mais muette : échec dit, rien d'écrit pour AxiorHub
        r = self.demander(action='installer', empreinte=EMPREINTE)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'preparation_inachevee'))
        self.assertFalse(self.machine.fichier(R.PI().ETAT).exists())

    def test_PT7_pilotage_installe_par_la_mise_a_jour_et_droits_du_code(self):
        systemd = self.tmp / 'systemd'
        systemd.mkdir()
        appels = []
        out = R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'polytalk-serveur',
                                   executer=appels.append, sortie=lambda *_: None)
        self.assertEqual(sorted(p.name for p in systemd.iterdir()), sorted(R.UNITES_DEMANDE))
        self.assertEqual(sorted(p.name for p in (self.tmp / 'lanceurs').iterdir()), sorted(R.FICHIERS_LANCEUR))
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-polytalk-demande.path'], appels)
        self.assertEqual(len(out['ecrits']), 4)
        texte = (systemd / 'axiorhub-polytalk-demande.service').read_text(encoding='utf-8')
        self.assertIn('/usr/bin/python3 -I -B /usr/local/lib/axiorhub-mail-agent/configure-polytalk-serveur.py --appliquer-demande', texte)
        self.assertIn('PathExists=/var/lib/axiorhub-mail-agent/polytalk-serveur/demande.json', (systemd / 'axiorhub-polytalk-demande.path').read_text(encoding='utf-8'))
        self.assertEqual(R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'polytalk-serveur',
                                              executer=appels.append, sortie=lambda *_: None)['ecrits'], [])   # relancer : aucun doublon

        class St:
            def __init__(self, uid, mode):
                self.st_uid, self.st_mode = uid, mode
        self.assertEqual(R.droits_du_code(lambda p: St(0, 0o100755), exiger_root=True), [])
        self.assertEqual(len(R.droits_du_code(lambda p: St(1000, 0o100755), exiger_root=True)), 2)
        self.assertEqual(len(R.droits_du_code(lambda p: St(0, 0o100777), exiger_root=True)), 2)
        for f in ('configure-polytalk-serveur.py', 'deploy/axiorhub-polytalk-demande.path', 'deploy/axiorhub-polytalk-demande.service'):
            self.assertNotIn(b'\r\n', (ROOT / f).read_bytes(), f)


# ------------------------------------------------------------------------------------------------ interface (Paramètres)
class Interface(t113.Commun, Garde):
    def setUp(self):
        super().setUp()
        self.d.c[S.CLE_TYPE] = 'paquet'
        S.dossier(self.d).mkdir(parents=True, exist_ok=True)
        self.garder()
        self.machine = FausseMachine(Path(self.d.c['state_dir']).parent / 'machine-pt124')
        p = patch.dict(os.environ, {'AXIORHUB_POLYTALK_ETAT': str(self.machine.fichier(R.PI().ETAT))})
        p.start()
        self.addCleanup(p.stop)

    def lanceur(self):
        """Joue ``axiorhub-polytalk-demande.path`` : la demande déposée par l'interface est traitée sur la machine simulée."""
        return R.appliquer_demande(S.dossier(self.d), self.machine.systeme(), verrou_chemin=str(Path(self.d.c['state_dir']) / 'sans' / 'v'))

    def route(self, route, data, qui=ADMIN):
        out = self.post(route, data, qui=qui)
        return out['status'], out['json']

    def test_PI1_bientot_disponible_sans_bouton_tant_que_non_qualifie(self):
        html = S.section_html(self.d)
        self.assertIn('Bientôt disponible', html)
        self.assertIn('data-p124-installation="bientot"', html)
        self.assertNotIn('<form', html)
        self.assertNotIn('<button', html)
        for raison in R.RESTE_A_QUALIFIER:
            self.assertIn(raison.split(' ')[1], html)
        self.assertIn('Bientôt disponible', T.reglage_html(self.d, 'administrateur'))
        self.assertNotIn('Bientôt disponible', T.reglage_html(self.d, 'avocat'))         # rien pour les autres rôles
        status, d = self.route('installation/demander', {'action': 'preparer'})
        self.assertEqual((d['error'], d['message']), ('polytalk_non_qualifie', S.MESSAGES['polytalk_non_qualifie']))
        self.assertFalse((S.dossier(self.d) / 'demande.json').exists())
        self.assertEqual(self.post('installation/demander', {'action': 'preparer'}, qui=DURAND)['status'], '403 Forbidden')
        self.assertFalse(T.allowed('avocat', 'POST', T.PREFIXE + 'installation/demander'))
        self.assertFalse(T.allowed('administrateur', 'GET', T.PREFIXE + 'installation/etat'))

    def test_PI2_poste_sans_docker_desktop_montre_le_lien(self):
        self.d.c[S.CLE_TYPE] = 'poste'
        with patch('agent.documents56110.executable', return_value=None):
            html = S.section_html(self.d)
        self.assertIn('data-p124-docker="absent"', html)
        self.assertIn('href="%s"' % S.LIEN_DOCKER_DESKTOP, html)
        self.assertNotIn('<form', html)
        with patch('agent.documents56110.executable', return_value='C:/Program Files/Docker/Docker/resources/bin/docker.exe'):
            html = S.section_html(self.d)
        self.assertIn('Docker Desktop est présent', html)
        self.assertNotIn(S.LIEN_DOCKER_DESKTOP, html)
        with self.assertRaisesRegex(Stop, 'installation_poste'):
            S.demander(self.d, ADMIN[0], {'action': 'preparer'})
        self.d.c[S.CLE_TYPE] = 'conteneur'
        with patch.object(R, 'QUALIFIE', True):
            self.assertIn(S.MESSAGES['installation_conteneur'], S.section_html(self.d))

    def test_PI3_parcours_complet_par_les_boutons(self):
        self.qualifier()
        html = S.section_html(self.d)
        self.assertIn('Préparer l’installation', html)
        self.assertNotIn('name="empreinte"', html)
        status, d = self.route('installation/demander', {'action': 'preparer', 'modele': 'modele-essai:8b', 'commande': 'rm -rf /', 'source': '/tmp'})
        self.assertEqual(status, '200 OK', d)
        demande = json.loads((S.dossier(self.d) / 'demande.json').read_text(encoding='utf-8'))
        self.assertEqual((demande['action'], demande['modele']), ('preparer', 'modele-essai:8b'))
        self.assertNotIn('commande', demande)
        self.assertNotIn('source', demande)
        status, d = self.route('installation/demander', {'action': 'demarrer'})
        self.assertEqual((status, d['error']), ('409 Conflict', 'demande_en_cours'))
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        html = S.section_html(self.d)
        for morceau in ('Récapitulatif (rien n’a encore été téléchargé ni installé', R.VERSION_POLYTALK, EMPREINTE, 'http://127.0.0.1:9101',
                        'non figées par empreinte', 'huggingface.co', 'name="empreinte" value="%s"' % EMPREINTE, '>Installer<'):
            self.assertIn(morceau, html)
        status, d = self.route('installation/demander', {'action': 'installer', 'empreinte': '1' * 64})
        self.assertEqual((status, d['error']), ('409 Conflict', 'recapitulatif_perime'))
        status, d = self.route('installation/demander', {'action': 'installer', 'empreinte': EMPREINTE, 'modele': 'modele-essai:8b'})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        fiche = dp._fiche(self.d.c['state_dir'], 'huggingface_co')
        self.assertEqual((fiche['hote'], fiche['admis']), ('huggingface.co', 0))           # inscrit au registre, non admis
        self.assertEqual(T.installation()['port'], 9101)
        html = T.reglage_html(self.d, 'administrateur', '/agent-courriel')
        for morceau in ('En marche', 'Appliquer la configuration', 'Désinstaller', 'Je confirme la désinstallation', 'polytalk.json présent',
                        'Tester une phrase', '/agent-courriel/static/v56124-polytalk.js', 'Dernière opération : Installer — réussie'):
            self.assertIn(morceau, html)
        self.assertTrue((ROOT / 'agent' / 'static' / 'v56124-polytalk.js').is_file())
        status, d = self.route('installation/demander', {'action': 'configurer', 'modele': 'autre-modele:3b', 'port': '9107'})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(json.loads((S.dossier(self.d) / 'demande.json').read_text(encoding='utf-8'))['port'], 9107)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        self.assertEqual((T.installation()['port'], T.installation()['modele']), (9107, 'autre-modele:3b'))
        status, d = self.route('installation/demander', {'action': 'desinstaller'})
        self.assertEqual(d['error'], 'confirmation_requise')
        status, d = self.route('installation/demander', {'action': 'desinstaller', 'confirmer': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        self.assertIsNone(T.installation())
        self.assertFalse(T.active(self.d))                                                  # page fermée d'elle-même
        status, d = self.route('installation/etat', {})
        self.assertIn('Désinstaller, réussie', d['message'])

    def test_PI4_mode_local_strict_et_recapitulatif_a_l_interface(self):
        self.qualifier()
        status, d = self.route('installation/demander', {'action': 'installer', 'empreinte': EMPREINTE})
        self.assertEqual(d['error'], 'recapitulatif_requis')
        self.route('installation/demander', {'action': 'preparer'})
        self.lanceur()
        etat = json.loads((S.dossier(self.d) / 'etat.json').read_text(encoding='utf-8'))
        etat['recapitulatif']['le'] = '2026-01-01T00:00:00+00:00'
        (S.dossier(self.d) / 'etat.json').write_text(json.dumps(etat), encoding='utf-8')
        status, d = self.route('installation/demander', {'action': 'installer', 'empreinte': EMPREINTE})
        self.assertEqual((status, d['error']), ('409 Conflict', 'recapitulatif_perime'))
        self.assertIn(S.MESSAGES['recapitulatif_perime'], S.section_html(self.d))
        self.assertNotIn('name="empreinte"', S.section_html(self.d))
        self.route('installation/demander', {'action': 'preparer'})
        self.lanceur()
        dp.enregistrer(self.d, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': (self.d.settings(dp.KEY, {}) or {}).get('revision', 0)}, ADMIN[0])
        status, d = self.route('installation/demander', {'action': 'installer', 'empreinte': EMPREINTE})
        self.assertEqual((d['error'], d['message']), ('telechargement_local_strict', S.MESSAGES['telechargement_local_strict']))
        self.assertFalse((S.dossier(self.d) / 'demande.json').exists())
        self.assertEqual(self.machine.telechargements, [])
        status, d = self.route('installation/demander', {'action': 'preparer'})            # préparer ne télécharge rien : permis
        self.assertEqual(status, '200 OK', d)

    def test_PI5_tester_une_phrase_rien_n_est_garde(self):
        chemin = self.machine.fichier(R.PI().ETAT)                                          # installée (état fictif), pas forcément activée
        chemin.parent.mkdir(parents=True, exist_ok=True)
        chemin.write_text(json.dumps({'port': 9108, 'revision': R.REVISION, 'modele': 'modele-essai:8b'}), encoding='utf-8')
        self.d.setting(T.CLE_REGLAGE, {'actif': False, 'revision': 1})
        faux = t113.FauxPolyTalk()
        wav = base64.b64encode(t113.wav()).decode()
        out = T.tester_phrase(self.d, ADMIN, wav, 'fr', 'en', connecter=faux.connecter)
        self.assertEqual((out['ok'], out['texte'], out['traduction']), (True, 'Bonjour Maître DURAND', 'Hello Counsel DURAND'))
        self.assertIn('target_language=en', faux.requete)
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM traduction56113_lignes').fetchone()[0], 0)
        lignes = [json.dumps(list(r), ensure_ascii=False) for r in self.d.db.execute('SELECT * FROM audit')]
        traces = [x for x in lignes if 'traduction56113_test_phrase' in x]
        self.assertEqual(len(traces), 1)
        self.assertNotIn('Bonjour', traces[0])                                             # ni texte ni traduction au journal
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            T.tester_phrase(self.d, DURAND, wav)
        with self.assertRaisesRegex(Stop, 'langues_identiques'):
            T.tester_phrase(self.d, ADMIN, wav, 'fr', 'fr')
        with self.assertRaisesRegex(Stop, 'phrase_invalide'):
            T.tester_phrase(self.d, ADMIN, 'pas-du-wav')
        self.assertEqual(self.post('tester', {'donnees': wav}, qui=DURAND)['status'], '403 Forbidden')

    def test_PI6_messages_lisibles(self):
        for code in R.REFUS_DEMANDE + ('docker_absent', 'docker_compose_trop_ancien', 'ollama_injoignable', 'empreinte_archive_differente',
                                       'archive_inattendue', 'preparation_inachevee', 'polytalk_ne_repond_pas', 'port_pris', 'modele_absent',
                                       'code_modifiable_par_un_autre_compte', 'operation_annulee', 'surcharge_refusee', 'construction_echouee'):
            self.assertIn(code, S.MESSAGES, code)
        self.assertNotIn('install-polytalk', (ROOT / 'agent' / 'polytalk_serveur56124.py').read_text(encoding='utf-8'))
        for nom in ('subprocess', 'urlopen', 'socket'):
            self.assertNotIn(nom, (ROOT / 'agent' / 'polytalk_serveur56124.py').read_text(encoding='utf-8'), nom)


if __name__ == '__main__':
    unittest.main()

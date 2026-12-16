"""5.6.113, lot 6 : mise à jour d'Open WebUI par un bouton, retour à la version précédente, réglages par l'environnement.

Lanceur root ``openwebui-root.py`` et ``install-openwebui.py`` réels, Docker simulé (``lancer`` remplacée, comme dans
``test_v56112_openwebui.Installation``) ; interface ``agent/openwebui_maj56113.py`` par ses routes réelles (``web440.api``). Aucun Docker,
aucun réseau, aucun service réel. Données fictives (example.test).
"""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent import openwebui_maj56113 as MAJ, web440
from agent.desk import Desk
import test_agent as fx
import test_v56112_openwebui as T56112

ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
EMPREINTE_CAT = 'sha256:' + 'c' * 64
EMPREINTE_FORGEE = 'sha256:' + 'f' * 64
DEPOT = 'ghcr.io/open-webui/open-webui'


def _module(nom, fichier):
    spec = importlib.util.spec_from_file_location(nom, ROOT / fichier)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class DockerSimule:
    def __init__(self, ins, d):
        self.ins, self.cmds, self.images = ins, [], {ins.IMAGE}
        self.digests = {}
        self.conteneur = {'Id': 'ancien', 'Config': {'Labels': {'axiorhub': 'openwebui'}, 'Image': ins.IMAGE}, 'Image': 'sha256:' + 'a' * 64,
                          'HostConfig': {'PortBindings': {'8080/tcp': [{'HostPort': '3001'}]}}, 'State': {'Running': True}}

    def __call__(self, args, delai=600, verifier=True):
        self.cmds.append(list(args))

        class R:
            returncode, stdout, stderr = 0, '', ''
        r = R()
        if args[:3] == ['docker', 'container', 'inspect']:
            r.stdout = json.dumps([self.conteneur])
        elif args[:3] == ['docker', 'image', 'inspect']:
            if '{{json .RepoDigests}}' in args:
                r.stdout = json.dumps(self.digests.get(args[-1], []))
            else:
                r.returncode = 0 if args[3] in self.images else 1
                r.stdout = 'sha256:' + 'b' * 64
        elif args[:2] == ['docker', 'pull']:
            self.images.add(args[2])
        elif args[:2] == ['docker', 'run'] and '--name' in args:
            self.conteneur = {'Id': 'nouveau', 'Config': {'Labels': {'axiorhub': 'openwebui'}, 'Image': args[-1]}, 'Image': 'sha256:' + 'd' * 64,
                              'HostConfig': {'PortBindings': {'8080/tcp': [{'HostPort': '3001'}]}}, 'State': {'Running': True}}
        return r

    def texte(self):
        return json.dumps(self.cmds)


class Lanceur(unittest.TestCase):
    def setUp(self):
        self.root = _module('openwebui_root_essai', 'openwebui-root.py')
        # Le lanceur déployé utilise fcntl sous Linux. Pour les seuls essais du Docker
        # simulé sous Windows, prendre un véritable verrou non bloquant sur le fichier temporaire.
        if os.name == 'nt':
            from contextlib import contextmanager
            import errno
            import msvcrt

            @contextmanager
            def verrou_nt(chemin=None):
                with open(chemin, 'a+b') as fichier:
                    fichier.seek(0)
                    try:
                        msvcrt.locking(fichier.fileno(), msvcrt.LK_NBLCK, 1)
                    except OSError as ex:
                        if ex.errno not in (errno.EACCES,errno.EAGAIN,errno.EDEADLK):
                            raise
                        raise self.root.Refus('autre_operation_en_cours') from ex
                    try:
                        yield
                    finally:
                        fichier.seek(0)
                        msvcrt.locking(fichier.fileno(), msvcrt.LK_UNLCK, 1)
            self.root.verrou = verrou_nt
        self.ins = _module('install_openwebui_lot6', 'install-openwebui.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.dossier = d / 'openwebui'
        self.dossier.mkdir()
        (d / 'sauvegardes').mkdir()
        for nom, val in (('ENV', d / 'openwebui.env'), ('ETAT', d / 'openwebui.json'), ('SAUVEGARDES', d / 'sauvegardes')):
            p = patch.object(self.ins, nom, val)
            p.start()
            self.addCleanup(p.stop)
        self.ins.ENV.write_text("WEBUI_SECRET_KEY=%s\nCONTENT_SECURITY_POLICY=frame-ancestors 'self' https://cabinet.example.test\n"
                                "DEFAULT_LOCALE=fr-FR\nENABLE_API_KEYS=true\n" % ('s' * 64), encoding='utf-8')
        self.ins.ETAT.write_text(json.dumps({'version': '0.13.5', 'image': self.ins.IMAGE, 'port': 3001}), encoding='utf-8')
        self.docker = DockerSimule(self.ins, d)
        for nom, val in (('lancer', self.docker), ('sain', lambda port, **k: True)):
            p = patch.object(self.ins, nom, val)
            p.start()
            self.addCleanup(p.stop)
        self.cat = {'0.13.5': self.ins.EMPREINTE, '0.13.6': EMPREINTE_CAT}
        self.controle = True

    def demander(self, **demande):
        (self.dossier / 'demande.json').write_text(json.dumps(demande), encoding='utf-8')
        return self.root.appliquer_demande(self.dossier, self.ins, lambda port: self.controle, self.cat, verrou_chemin=Path(self.tmp.name) / 'verrou')

    def etat_public(self):
        return json.loads((self.dossier / 'etat.json').read_text(encoding='utf-8'))

    def prive(self):
        return json.loads(self.ins.ETAT.read_text(encoding='utf-8'))

    def test_empreinte_forgee_dans_la_demande_ignoree(self):
        r = self.demander(action='mettre_a_jour', version='0.13.6', empreinte=EMPREINTE_FORGEE, image='docker.io/autre/image:latest')
        self.assertEqual(r['etat'], 'reussie', r)
        run = next(c for c in self.docker.cmds if c[:2] == ['docker', 'run'] and '--name' in c)
        self.assertEqual(run[-1], DEPOT + '@' + EMPREINTE_CAT)                    # image du catalogue, toujours
        self.assertNotIn(EMPREINTE_FORGEE, self.docker.texte())
        self.assertNotIn('autre/image', self.docker.texte())
        self.assertEqual((self.prive()['version'], self.prive()['precedent']['version']), ('0.13.6', '0.13.5'))
        self.assertTrue(any('czf' in c for c in self.docker.cmds))                 # sauvegarde du volume avant
        self.assertFalse(self.root.os.path.lexists(self.dossier / 'demande.json'))
        pub = self.etat_public()
        self.assertEqual((pub['version'], pub['precedente'], pub['derniere_action']['etat']), ('0.13.6', '0.13.5', 'reussie'))
        self.assertNotIn('s' * 64, json.dumps(pub))                                # jamais le secret de session

    def test_version_non_essayee_etiquette_officielle_et_empreinte_relevee(self):
        self.docker.digests[DEPOT + ':v0.14.0'] = [DEPOT + '@sha256:' + 'e' * 64]
        self.assertEqual(self.demander(action='mettre_a_jour', version='0.14.0')['motif'], 'confirmation_requise')
        self.assertFalse([c for c in self.docker.cmds if c[:2] == ['docker', 'pull']])
        r = self.demander(action='mettre_a_jour', version='0.14.0', confirmation_non_essayee=True)
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertIn(['docker', 'pull', DEPOT + ':v0.14.0'], self.docker.cmds)
        self.assertEqual(self.prive()['image'], DEPOT + '@sha256:' + 'e' * 64)
        self.assertFalse(self.prive()['essayee'])

    def test_image_d_un_autre_depot_refusee(self):
        self.docker.digests[DEPOT + ':v0.14.0'] = ['docker.io/autre/open-webui@sha256:' + 'e' * 64]
        r = self.demander(action='mettre_a_jour', version='0.14.0', confirmation_non_essayee=True)
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'image_hors_depot_officiel'))
        self.assertFalse([c for c in self.docker.cmds if c[:2] in (['docker', 'stop'], ['docker', 'run'])])

    def test_version_plus_ancienne_hors_revenir_refusee(self):
        for version in ('0.13.5', '0.12.0'):
            r = self.demander(action='mettre_a_jour', version=version, confirmation_non_essayee=True)
            self.assertEqual(r['motif'], 'version_plus_ancienne_ou_identique', version)
        self.assertEqual(self.docker.cmds, [])

    def test_echec_du_controle_volume_restaure_et_ancien_remis(self):
        self.controle = False
        r = self.demander(action='mettre_a_jour', version='0.13.6')
        self.assertEqual((r['etat'], r['motif']), ('echec', 'controle_echoue_retour_effectue'))
        restauration = [c for c in self.docker.cmds if c[:2] == ['docker', 'run'] and any('tar xzf' in x for x in c)]
        self.assertEqual(len(restauration), 1)
        self.assertIn('axiorhub-openwebui:/donnees', restauration[0])
        self.assertIn('sha256:' + 'a' * 64, restauration[0])                       # outil : l'image de l'ancienne version
        i = self.docker.cmds.index(restauration[0])
        self.assertEqual(self.docker.cmds[i + 1:], [['docker', 'rename', 'ancien', 'axiorhub-openwebui'], ['docker', 'start', 'ancien']])
        self.assertEqual(self.prive()['version'], '0.13.5')                         # rien d'enregistré

    def test_restauration_en_echec_l_ancien_conteneur_repart_quand_meme(self):   # seconde relecture, point F
        self.controle = False

        def echoue(*a, **k):
            raise RuntimeError('tar en échec (essai)')
        with patch.object(self.ins, 'restaurer', echoue):
            r = self.demander(action='mettre_a_jour', version='0.13.6')
        self.assertEqual((r['etat'], r['motif']), ('echec', 'restauration_echouee'))
        self.assertEqual(self.docker.cmds[-2:], [['docker', 'rename', 'ancien', 'axiorhub-openwebui'], ['docker', 'start', 'ancien']])

    def test_revenir_restaure_la_sauvegarde_de_la_version_precedente(self):
        self.assertEqual(self.demander(action='revenir')['motif'], 'aucune_version_precedente')
        self.demander(action='mettre_a_jour', version='0.13.6')
        sauvegarde = Path(self.prive()['precedent']['sauvegarde'])
        sauvegarde.write_bytes(b'archive fictive')
        self.docker.cmds.clear()
        r = self.demander(action='revenir')
        self.assertEqual(r['etat'], 'reussie', r)
        restauration = next(c for c in self.docker.cmds if any('tar xzf /sauvegarde/' + sauvegarde.name in x for x in c))
        self.assertIn(self.ins.IMAGE, restauration)
        run = [c for c in self.docker.cmds if c[:2] == ['docker', 'run'] and '--name' in c]
        self.assertEqual(run[-1][-1], self.ins.IMAGE)
        self.assertEqual((self.prive()['version'], self.prive()['precedent']), ('0.13.5', {}))

    def test_demande_en_lien_symbolique_refusee(self):
        cible = Path(self.tmp.name) / 'ailleurs.json'
        cible.write_text(json.dumps({'action': 'redemarrer'}), encoding='utf-8')
        try:
            os.symlink(cible, self.dossier / 'demande.json')
        except (OSError, NotImplementedError):
            self.skipTest('liens symboliques non permis sur ce poste')
        r = self.root.appliquer_demande(self.dossier, self.ins, lambda port: True, self.cat, verrou_chemin=Path(self.tmp.name) / 'verrou')
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'demande_refusee'))
        self.assertEqual(self.docker.cmds, [])
        self.assertTrue(cible.exists())

    def test_reglages_d_environnement_liste_blanche(self):
        for reglages in ({'WEBUI_SECRET_KEY': 'x' * 64}, {'ENABLE_SIGNUP': True}, {'CONTENT_SECURITY_POLICY': "frame-ancestors *"},
                         {'DEFAULT_LOCALE': 'xx-XX'}, {'MEMOIRE_MO': 10}, {'WEBUI_URL': 'http://ia.example.test'}, {'OFFLINE_MODE': 'true'}):
            r = self.demander(action='appliquer_reglages', reglages=reglages)
            self.assertEqual(r['etat'], 'refusee', reglages)
            self.assertIn(r['motif'], ('reglage_inconnu', 'valeur_invalide'))
        self.assertEqual(self.docker.cmds, [])
        r = self.demander(action='appliquer_reglages', reglages={'ENABLE_ADMIN_CHAT_ACCESS': True, 'OFFLINE_MODE': True, 'TZ': 'Europe/Paris',
                                                                  'WEBUI_URL': 'https://ia.example.test', 'MEMOIRE_MO': 4096})
        self.assertEqual(r['etat'], 'reussie', r)
        env = self.ins.ENV.read_text(encoding='utf-8')
        for ligne in ('WEBUI_SECRET_KEY=' + 's' * 64, "CONTENT_SECURITY_POLICY=frame-ancestors 'self' https://cabinet.example.test", 'ENABLE_API_KEYS=true',
                      'ENABLE_ADMIN_CHAT_ACCESS=true', 'OFFLINE_MODE=true', 'TZ=Europe/Paris', 'WEBUI_URL=https://ia.example.test'):
            self.assertIn(ligne, env.splitlines())
        run = next(c for c in self.docker.cmds if c[:2] == ['docker', 'run'] and '--name' in c)
        self.assertEqual(run[run.index('--memory') + 1], '4096m')
        self.assertEqual(self.etat_public()['reglages']['TZ'], 'Europe/Paris')
        self.demander(action='appliquer_reglages', reglages={'REGENERER_SECRET': True})
        self.assertNotIn('WEBUI_SECRET_KEY=' + 's' * 64, self.ins.ENV.read_text(encoding='utf-8'))   # « régénérer » : tout le monde déconnecté

    def test_fin_de_ligne_jamais_acceptee(self):   # relecture de sécurité, point 7 : « $ » acceptait un saut de ligne final
        nl = chr(10)
        for reglages in ({'WEBUI_URL': 'https://ia.example.test' + nl}, {'TZ': 'Europe/Paris' + nl}, {'TZ': 'UTC' + nl + 'X=1'}):
            with self.assertRaises(self.root.Refus, msg=repr(reglages)):
                self.root.valider_reglages(reglages)
        (self.dossier / 'demande.json').write_text(json.dumps({'action': 'mettre_a_jour', 'version': '0.13.6' + nl}), encoding='utf-8')
        with self.assertRaisesRegex(self.root.Refus, 'version_invalide'):
            self.root.lire_demande(self.dossier)
        self.assertEqual(self.root.version_tuple('0.13.6' + nl), (0, 0, 0))

    def test_reglages_echec_retour_a_l_ancien_fichier(self):
        avant = self.ins.ENV.read_text(encoding='utf-8')
        with patch.object(self.ins, 'sain', lambda port, **k: False):
            r = self.demander(action='appliquer_reglages', reglages={'OFFLINE_MODE': True})
        self.assertEqual(r['etat'], 'echec')
        self.assertEqual(self.ins.ENV.read_text(encoding='utf-8'), avant)

    def test_verrou_concurrent_et_liberation(self):
        chemin = Path(self.tmp.name) / 'verrou-simule'
        with self.root.verrou(chemin):
            with self.assertRaisesRegex(self.root.Refus,'autre_operation_en_cours'):
                with self.root.verrou(chemin):
                    self.fail('La seconde opération doit attendre.')
        with self.root.verrou(chemin):
            pass

    def test_verrou_partage_avec_la_mise_a_jour_d_axiorhub(self):
        maj = _module('miseajour_lot6', 'miseajour.py')
        self.assertEqual(maj.VERROU, self.root.VERROU)


class LiensSymboliques(unittest.TestCase):
    """Relecture de sécurité 5.6.113 : root ne suit jamais un lien ni un remplacement préparé par le compte du service (demandes, état,
    dossier des demandes, dossier de la mise à jour d'AxiorHub)."""

    def setUp(self):
        self.root = _module('openwebui_root_liens', 'openwebui-root.py')
        self.ins = _module('install_openwebui_liens', 'install-openwebui.py')
        self.maj = _module('miseajour_liens', 'miseajour.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def lien(self, cible, nom, dossier=False):
        try:
            os.symlink(cible, nom, target_is_directory=dossier)
        except (OSError, NotImplementedError):
            self.skipTest('liens symboliques non permis sur ce poste')

    def test_demande_qui_est_un_dossier_ecartee_sans_boucle(self):
        dossier = self.d / 'openwebui'
        (dossier / 'demande.json').mkdir(parents=True)
        with self.assertRaisesRegex(self.root.Refus, 'demande_refusee'):
            self.root.lire_demande(dossier)
        self.assertFalse((dossier / 'demande.json').exists())                      # l'unité .path ne reboucle plus
        self.assertEqual(len(list(dossier.glob('.demande-refusee-*'))), 1)
        self.assertIsNone(self.root.lire_demande(dossier))

    def test_dossier_des_demandes_remplace_par_un_fichier_refuse(self):
        demandes = self.d / 'demandes'
        demandes.write_text('pas un dossier', encoding='utf-8')
        (self.d / 'systemd').mkdir()
        with patch.object(self.ins, 'lancer', lambda *a, **k: None), self.assertRaises(PermissionError):
            self.ins.installer_pilotage(ROOT, self.d / 'lib' / 'openwebui-root.py', self.d / 'systemd', demandes, sortie=lambda s: None)
        self.assertEqual(demandes.read_text(encoding='utf-8'), 'pas un dossier')
        with self.assertRaises(self.root.Refus):
            self.root.lire_demande(demandes)

    def test_dossier_en_lien_symbolique_jamais_suivi(self):
        ailleurs = self.d / 'ailleurs'
        ailleurs.mkdir()
        (ailleurs / 'demande.json').write_text(json.dumps({'action': 'redemarrer'}), encoding='utf-8')
        self.lien(ailleurs, self.d / 'openwebui', dossier=True)
        with self.assertRaises(self.root.Refus):
            self.root.lire_demande(self.d / 'openwebui')
        self.assertTrue((ailleurs / 'demande.json').exists())
        with self.assertRaises(OSError):
            self.root.ecrire_etat(self.d / 'openwebui', {'version': 'x'})
        self.assertFalse((ailleurs / 'etat.json').exists())
        (self.d / 'systemd').mkdir()
        with patch.object(self.ins, 'lancer', lambda *a, **k: None), self.assertRaises(PermissionError):
            self.ins.installer_pilotage(ROOT, self.d / 'lib' / 'openwebui-root.py', self.d / 'systemd', self.d / 'openwebui', sortie=lambda s: None)

    def test_etat_temporaire_en_lien_retire_jamais_suivi(self):
        dossier = self.d / 'openwebui'
        dossier.mkdir()
        victime = self.d / 'victime.txt'
        victime.write_text('intact', encoding='utf-8')
        self.lien(victime, dossier / '.etat.tmp')
        self.root.ecrire_etat(dossier, {'version': '0.13.5'})
        self.assertEqual(victime.read_text(encoding='utf-8'), 'intact')
        self.assertEqual(json.loads((dossier / 'etat.json').read_text(encoding='utf-8')), {'version': '0.13.5'})

    @unittest.skipUnless(hasattr(os, 'mkfifo'), 'tubes nommés : Linux')
    def test_tube_nomme_a_la_place_de_la_demande_refuse_sans_blocage(self):
        dossier = self.d / 'openwebui'
        dossier.mkdir()
        os.mkfifo(dossier / 'demande.json')
        with self.assertRaises(self.root.Refus):
            self.root.lire_demande(dossier)
        self.assertFalse(os.path.lexists(dossier / 'demande.json'))

    @unittest.skipUnless(os.name != 'nt' and hasattr(os, 'fchown'), 'descripteurs de dossier : Linux')
    def test_droits_regles_sur_le_descripteur_jamais_par_le_chemin(self):
        def interdit(*a, **k):
            raise AssertionError('chown/chmod par chemin : un lien serait suivi')
        appels = []
        with patch.object(os, 'chown', interdit), patch.object(os, 'chmod', interdit), \
                patch.object(os, 'fchown', lambda fd, u, g: appels.append(('fchown', u, g))), \
                patch.object(os, 'fchmod', lambda fd, m: appels.append(('fchmod', m))):
            fd = self.root.ouvrir_dossier(self.d / 'demandes', creer=True, uid=0, gid=123, mode=0o1770)
            os.close(fd)
            self.maj.ouvrir_dossier(self.d / 'maj', creer=True, uid=1, gid=2, mode=0o750) and None
        self.assertIn(('fchown', 0, 123), appels)
        self.assertIn(('fchmod', 0o1770), appels)

    def test_mise_a_jour_d_axiorhub_resultat_sans_suivre_de_lien(self):
        demandes = self.d / 'maj'
        demandes.mkdir()
        with patch.object(self.maj, 'REQUEST_DIR', demandes), patch.object(self.maj, 'RESULT', demandes / 'resultat.json'):
            self.maj.write_result({'etat': 'essai'})
        self.assertEqual(json.loads((demandes / 'resultat.json').read_text(encoding='utf-8')), {'etat': 'essai'})
        source = (ROOT / 'miseajour.py').read_text(encoding='utf-8')
        self.assertNotIn('os.chown(REQUEST_DIR', source)
        self.assertNotIn('os.chmod(REQUEST_DIR', source)


class CodeExecuteParRoot(unittest.TestCase):
    """Relecture de sécurité 5.6.113 (point 6) : root n'exécute ni n'importe du code modifiable par un autre compte ; n'importe pas ``agent`` ;
    lit la clé d'administrateur sans suivre de lien."""

    def setUp(self):
        self.root = _module('openwebui_root_code', 'openwebui-root.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.version = Path(self.tmp.name) / 'releases' / '5.6.113'
        (self.version / 'agent').mkdir(parents=True)
        for f in ('install-openwebui.py', 'configure-openwebui.py', 'agent/common.py'):
            (self.version / f).write_text('# code fictif\n', encoding='utf-8')

    def faux_lstat(self, modifiable=(), etranger=()):
        vrai = os.lstat

        class St:
            def __init__(self, uid, mode):
                self.st_uid, self.st_mode = uid, mode

        def lstat(p):
            r = vrai(p)
            mode = (0o40755 if os.path.isdir(p) else 0o100644)
            if any(str(p).endswith(x) for x in modifiable):
                mode |= 0o020
            return St(1000 if any(str(p).endswith(x) for x in etranger) else 0, mode)
        return lstat

    def test_tout_le_code_et_ses_parents_a_root(self):
        self.assertEqual(self.root.droits_du_code(self.version, self.faux_lstat(), exiger_root=True), [])
        for args in ({'modifiable': ('agent' + os.sep + 'common.py',)}, {'etranger': ('configure-openwebui.py',)},
                     {'modifiable': ('releases',)}):
            self.assertTrue(self.root.droits_du_code(self.version, self.faux_lstat(**args), exiger_root=True), args)

    def test_install_refuse_si_le_code_est_modifiable(self):
        with patch.object(self.root, 'droits_du_code', lambda base=None, **k: ['agent/common.py : droits 664']):
            with self.assertRaisesRegex(self.root.Refus, 'code_modifiable_par_un_autre_compte'):
                self.root.charger_install(self.version)

    def test_root_n_importe_pas_agent(self):
        source = (ROOT / 'openwebui-root.py').read_text(encoding='utf-8')
        self.assertNotIn('from agent', source)
        self.assertNotIn('import agent', source)
        self.assertNotIn('cle_admin_gardee', source)

    @unittest.skipUnless(os.name != 'nt' and hasattr(os, 'O_DIRECTORY'), 'lecture sans lien : Linux')
    def test_cle_administrateur_jamais_lue_a_travers_un_lien(self):
        etat = Path(self.tmp.name) / 'etat'
        vrai = Path(self.tmp.name) / 'ailleurs'
        vrai.mkdir()
        (vrai / 'administrateur.secret').write_text('cle-fictive-administrateur-0123', encoding='utf-8')
        (etat / 'secrets').mkdir(parents=True)
        os.symlink(vrai, etat / 'secrets' / 'openwebui56112')
        self.assertEqual(self.root.lire_secret_sans_lien(etat / 'secrets' / 'openwebui56112' / 'administrateur.secret', etat), '')
        os.unlink(etat / 'secrets' / 'openwebui56112')
        (etat / 'secrets' / 'openwebui56112').mkdir()
        (etat / 'secrets' / 'openwebui56112' / 'administrateur.secret').write_text('cle-fictive-administrateur-0123', encoding='utf-8')
        self.assertEqual(self.root.lire_secret_sans_lien(etat / 'secrets' / 'openwebui56112' / 'administrateur.secret', etat),
                         'cle-fictive-administrateur-0123')


class VerrouPartage(unittest.TestCase):
    """Seconde relecture 5.6.113 (B, G) : le verrou partagé ne fait jamais tuer la mise à jour d'AxiorHub par systemd, et upgrade.py ne réécrit
    pas le pilotage d'Open WebUI pendant une action root."""

    def setUp(self):
        self.maj = _module('miseajour_verrou', 'miseajour.py')
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)

    def faux_fcntl(self, libre):
        import types
        return types.SimpleNamespace(LOCK_EX=2, LOCK_NB=4, flock=(lambda f, op: None) if libre else
                                     (lambda f, op: (_ for _ in ()).throw(BlockingIOError())))

    def test_mise_a_jour_attente_bornee_puis_refus_visible_sans_rien_faire(self):
        import sys
        (self.d / 'maj').mkdir()
        demande = self.d / 'maj' / 'demande.json'
        demande.write_text('{"version": "5.6.114"}', encoding='utf-8')
        faits = []
        with patch.dict(sys.modules, {'fcntl': self.faux_fcntl(False)}), patch.object(self.maj, 'VERROU', self.d / 'verrou'), \
                patch.object(self.maj, 'REQUEST', demande), patch.object(self.maj, 'REQUEST_DIR', self.d / 'maj'), \
                patch.object(self.maj, 'RESULT', self.d / 'maj' / 'resultat.json'), patch.object(self.maj, '_execute', lambda: faits.append(1)), \
                patch.object(self.maj.time, 'sleep', lambda s: None):
            self.assertEqual(self.maj.execute(attente=0), 1)
        self.assertEqual(faits, [])                                                # aucune opération commencée
        self.assertFalse(demande.exists())
        self.assertEqual(json.loads((self.d / 'maj' / 'resultat.json').read_text(encoding='utf-8'))['motif'], 'autre_operation_en_cours')
        self.assertLess(self.maj.ATTENTE_VERROU, 50 * 60)                          # bien en deçà du TimeoutStartSec de l'unité
        self.assertIn('TimeoutStartSec=50min', (ROOT / 'deploy' / 'axiorhub-mail-agent-maj.service').read_text(encoding='utf-8'))

    def test_verrou_tenu_transmis_a_upgrade(self):
        import sys
        vus = []
        with patch.dict(sys.modules, {'fcntl': self.faux_fcntl(True)}), patch.object(self.maj, 'VERROU', self.d / 'verrou'), \
                patch.object(self.maj, '_execute', lambda: vus.append(os.environ.get(self.maj.TENU)) or 0):
            self.maj.execute()
        self.assertEqual(vus, ['1'])
        self.assertIsNone(os.environ.get(self.maj.TENU))

    def test_upgrade_reporte_le_pilotage_si_le_verrou_est_occupe(self):
        import sys
        import upgrade
        with patch.dict(sys.modules, {'fcntl': self.faux_fcntl(False)}):
            with upgrade.openwebui_lock(self.d / 'verrou', wait=0, pause=0) as tenu:
                self.assertFalse(tenu)
            with patch.dict(os.environ, {'AXIORHUB_VERROU_MAJ_TENU': '1'}):
                with upgrade.openwebui_lock(self.d / 'verrou', wait=0) as tenu:
                    self.assertTrue(tenu)                                          # lancé par la mise à jour depuis l'interface
        source = (ROOT / 'upgrade.py').read_text(encoding='utf-8')
        self.assertIn("receipt['openwebui_control']={'reporte':'verrou_occupe'}", source)


class Interface(unittest.TestCase):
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

    def appel(self, route, data=None, qui=('cabinet', 'administrateur')):
        methode = 'GET' if data is None else 'POST'
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        out = web440.api(env, self.d, self.auth, PREFIX, 'm56113/openwebui/maj/' + route, {}, methode)
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out

    def test_administrateur_seulement(self):
        from agent import standalone_auth
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56113/openwebui/maj/demander'))
        for route, data in (('etat', None), ('demander', {'cle': 'cle-essai-maj-01', 'action': 'redemarrer'})):
            self.assertEqual(self.appel(route, data, ('durand@example.test', 'avocat'))['code'], '403', route)
        self.assertFalse((self.dossier / 'demande.json').exists())

    def test_double_clic_une_seule_demande_puis_409(self):
        data = {'cle': 'cle-essai-maj-02', 'action': 'mettre_a_jour', 'version': '0.13.6', 'confirmation_non_essayee': True,
                'empreinte': 'sha256:' + 'f' * 64}
        premier = self.appel('demander', data)
        self.assertEqual(premier['code'], '200', premier['body'])
        self.assertIn('conversations en cours', premier['json']['message'])
        second = self.appel('demander', data)
        self.assertTrue(second['json'].get('rejoue'))
        demande = json.loads((self.dossier / 'demande.json').read_text(encoding='utf-8'))
        self.assertEqual((demande['action'], demande['version'], demande['confirmation_non_essayee']), ('mettre_a_jour', '0.13.6', True))
        self.assertNotIn('empreinte', demande)                                     # jamais transmise au lanceur root
        autre = self.appel('demander', {'cle': 'cle-essai-maj-03', 'action': 'redemarrer'})
        self.assertEqual((autre['code'], autre['json']['error']), ('409', 'demande_en_cours'))

    def test_controles_avant_depot(self):
        for data, code in (({'action': 'mettre_a_jour', 'version': '0.13.5'}, 'version_plus_ancienne_ou_identique'),
                           ({'action': 'mettre_a_jour', 'version': '0.99.0'}, 'confirmation_requise'),
                           ({'action': 'mettre_a_jour', 'version': 'latest'}, 'version_invalide'),
                           ({'action': 'revenir'}, 'aucune_version_precedente'),
                           ({'action': 'docker_exec'}, 'action_inconnue'),
                           ({'action': 'appliquer_reglages', 'reglages': {'WEBUI_SECRET_KEY': 'x' * 40}}, 'reglage_inconnu'),
                           ({'action': 'appliquer_reglages', 'TZ': 'Europe/Paris; rm -rf /'}, 'valeur_invalide')):
            out = self.appel('demander', dict(data, cle='cle-essai-ctl-%02d' % len(code)))
            self.assertEqual(out['json'].get('error'), code, data)
        self.assertFalse((self.dossier / 'demande.json').exists())
        out = self.appel('demander', {'cle': 'cle-essai-reglages', 'action': 'appliquer_reglages', 'TZ': 'Europe/Paris', 'MEMOIRE_MO': '4096',
                                      'OFFLINE_MODE': False, 'WEBUI_URL': ''})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(json.loads((self.dossier / 'demande.json').read_text(encoding='utf-8'))['reglages'],
                         {'TZ': 'Europe/Paris', 'MEMOIRE_MO': 4096, 'OFFLINE_MODE': False})

    def test_etat_illisible_message_neutre_et_pilotage_absent(self):
        (self.dossier / 'etat.json').write_text('{pas du json', encoding='utf-8')
        out = self.appel('etat')
        self.assertEqual((out['code'], out['json']['error']), ('503', 'etat_illisible'))
        self.assertNotIn('json', out['json']['message'].lower())
        self.assertIn(MAJ.MESSAGES['etat_illisible'], MAJ.carte_html(self.d))
        (self.dossier / 'etat.json').unlink()
        self.dossier.rmdir()
        out = self.appel('demander', {'cle': 'cle-essai-maj-04', 'action': 'verifier'})
        self.assertEqual((out['code'], out['json']['error']), ('409', 'pilotage_non_installe'))

    def test_carte_versions_retour_et_avertissement_sans_style(self):
        with patch.object(MAJ, 'catalogue', lambda desk=None: [{'version': '0.13.5', 'essayee_avec': '5.6.112', 'notes': ''},
                                                      {'version': '0.13.6', 'essayee_avec': '5.6.113', 'notes': ''}]):
            (self.dossier / 'etat.json').write_text(json.dumps({'version': '0.13.5', 'precedente': '0.13.4'}), encoding='utf-8')
            html = MAJ.carte_html(self.d)
        self.assertIn('value="0.13.6"', html)
        self.assertNotIn('<input type="hidden" name="version" value="0.13.5"', html)  # jamais l'actuelle ni une plus ancienne
        self.assertIn('Revenir à la version précédente', html)
        self.assertIn('non essayée avec AxiorHub', html)
        self.assertIn('conversations en cours', html)
        self.assertNotIn(' style=', html)
        self.assertNotIn('WEBUI_SECRET_KEY', html)


class Paquets(unittest.TestCase):
    def test_lanceur_unites_catalogue_livres(self):
        liste = json.loads((ROOT / 'RELEASE-FILES.json').read_text(encoding='utf-8'))
        for nom in ('openwebui-root.py', 'openwebui-versions.json', 'deploy/axiorhub-openwebui-demande.path',
                    'deploy/axiorhub-openwebui-demande.service', 'agent/openwebui_maj56113.py'):
            self.assertIn(nom, liste)                                              # archive tar.gz, donc paquet .deb du serveur
        service = (ROOT / 'deploy' / 'axiorhub-openwebui-demande.service').read_text(encoding='utf-8')
        for attendu in ('User=root', 'NoNewPrivileges=yes', 'PrivateTmp=yes', 'ProtectHome=yes', 'TimeoutStartSec=60min',
                        '/usr/local/lib/axiorhub-mail-agent/openwebui-root.py --appliquer-demande'):
            self.assertIn(attendu, service)
        self.assertIn('PathExists=/var/lib/axiorhub-mail-agent/openwebui/demande.json', (ROOT / 'deploy' / 'axiorhub-openwebui-demande.path').read_text(encoding='utf-8'))
        installer = (ROOT / 'installer.py').read_text(encoding='utf-8')
        self.assertNotIn('axiorhub-openwebui-demande', installer.split('CORE_UNITS = (')[1].split(')')[0])   # installées par install-openwebui.py
        self.assertIn('axiorhub-openwebui-demande.path', (ROOT / 'deploy' / 'debian' / 'prerm').read_text(encoding='utf-8'))
        cat = json.loads((ROOT / 'openwebui-versions.json').read_text(encoding='utf-8'))
        ins = _module('install_openwebui_cat', 'install-openwebui.py')
        self.assertIn({'version': ins.VERSION_OPENWEBUI, 'empreinte': ins.EMPREINTE}, [{k: v[k] for k in ('version', 'empreinte')} for v in cat['versions']])

    def test_refresh_units_et_lanceur_reecrits_s_ils_sont_presents(self):
        import upgrade
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            systemd, sauvegardes, lanceur = d / 'systemd', d / 'sauvegardes', d / 'lib' / 'openwebui-root.py'
            for x in (systemd, sauvegardes, lanceur.parent):
                x.mkdir(parents=True)
            (systemd / 'axiorhub-openwebui-demande.service').write_text('[Service]\nancien\n', encoding='utf-8')
            faits = upgrade.refresh_units(ROOT, systemd, sauvegardes)
            self.assertEqual([f['unit'] for f in faits], ['axiorhub-openwebui-demande.service'])
            self.assertFalse((systemd / 'axiorhub-openwebui-demande.path').exists())   # jamais ajoutée
            self.assertIsNone(upgrade.refresh_openwebui_launcher(ROOT, lanceur, sauvegardes))   # absent : rien
            lanceur.write_text('# ancien\n', encoding='utf-8')
            # 5.6.118 (lot G) : la machine GitHub n'est pas root ; le changement de propriétaire (root) y est simulé
            sans_root = hasattr(os, 'geteuid') and hasattr(os, 'fchown') and os.geteuid() != 0   # (sous Windows, os.fchown n'existe pas)
            with patch.object(upgrade.os, 'fchown', lambda *a: None) if sans_root else contextlib.nullcontext():
                self.assertTrue(upgrade.refresh_openwebui_launcher(ROOT, lanceur, sauvegardes))
            self.assertEqual(lanceur.read_bytes(), (ROOT / 'openwebui-root.py').read_bytes())

    def test_installation_du_pilotage(self):
        ins = _module('install_openwebui_pilotage', 'install-openwebui.py')
        lances = []
        with tempfile.TemporaryDirectory() as d, patch.object(ins, 'lancer', lambda args, **k: lances.append(args)):
            d = Path(d)
            (d / 'systemd').mkdir()
            self.assertTrue(ins.installer_pilotage(ROOT, d / 'lib' / 'openwebui-root.py', d / 'systemd', d / 'demandes', sortie=lambda s: None))
            self.assertEqual((d / 'lib' / 'openwebui-root.py').read_bytes(), (ROOT / 'openwebui-root.py').read_bytes())
            for u in ins.UNITES:
                self.assertEqual((d / 'systemd' / u).read_bytes(), (ROOT / 'deploy' / u).read_bytes())
            self.assertTrue((d / 'demandes').is_dir())
            self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-openwebui-demande.path'], lances)
            self.assertFalse(ins.installer_pilotage(ROOT, d / 'x', d / 'absent', d / 'y', sortie=lambda s: None))   # sans systemd : rien


class CleEnMain(unittest.TestCase):
    """Mise à jour d'AxiorHub (``upgrade.py``, aussi appelé par le postinst du paquet Debian) : un Open WebUI installé par AxiorHub reçoit le
    pilotage depuis les Paramètres sans commande à taper. systemctl simulé, aucun Docker."""

    def setUp(self):
        import upgrade
        self.upgrade = upgrade
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.systemd, self.lanceur, self.demandes, self.sauvegardes = d / 'systemd', d / 'lib' / 'openwebui-root.py', d / 'demandes', d / 'sauvegardes'
        self.systemd.mkdir()
        self.etat = d / 'openwebui.json'
        self.lances = []

    def installer(self, etiquete=True):
        return self.upgrade.install_openwebui_control(ROOT, self.systemd, self.lanceur, self.demandes, self.sauvegardes, state=self.etat,
                                                      inspect=lambda: etiquete, run=lambda args: self.lances.append(args))

    def test_instance_installee_par_axiorhub_pilotage_installe_et_active(self):
        self.etat.write_text(json.dumps({'version': '0.13.5'}), encoding='utf-8')
        recu = self.installer()
        self.assertEqual(self.lanceur.read_bytes(), (ROOT / 'openwebui-root.py').read_bytes())
        for u in ('axiorhub-openwebui-demande.path', 'axiorhub-openwebui-demande.service'):
            self.assertEqual((self.systemd / u).read_bytes(), (ROOT / 'deploy' / u).read_bytes())
        self.assertTrue(self.demandes.is_dir())
        self.assertEqual(self.lances, [['systemctl', 'daemon-reload'], ['systemctl', 'enable', '--now', 'axiorhub-openwebui-demande.path']])
        self.assertEqual(sorted(recu['ecrits']), sorted([str(self.lanceur), str(self.systemd / 'axiorhub-openwebui-demande.path'),
                                                        str(self.systemd / 'axiorhub-openwebui-demande.service')]))   # ce que dit le reçu
        self.assertTrue(recu['active'])
        json.dumps(recu)                                                           # reçu de mise à jour : sérialisable
        # idempotence : rien de réécrit, aucune copie
        again = self.installer()
        self.assertEqual((again['ecrits'], again['sauvegardes']), ([], []))
        # une unité modifiée à la main : copiée avant d'être remplacée ; refresh_units la réécrit aussi ensuite
        (self.systemd / 'axiorhub-openwebui-demande.service').write_text('[Service]\nmodifie\n', encoding='utf-8')
        recu = self.installer()
        self.assertEqual(len(recu['sauvegardes']), 1)
        self.assertEqual(Path(recu['sauvegardes'][0]).read_text(encoding='utf-8'), '[Service]\nmodifie\n')
        (self.systemd / 'axiorhub-openwebui-demande.path').write_text('[Path]\nancien\n', encoding='utf-8')
        faits = self.upgrade.refresh_units(ROOT, self.systemd, self.sauvegardes)
        self.assertEqual([f['unit'] for f in faits], ['axiorhub-openwebui-demande.path'])

    def test_sans_open_webui_installe_par_axiorhub_rien(self):
        self.assertIsNone(self.installer())                                        # pas d'état
        self.etat.write_text('{}', encoding='utf-8')
        self.assertIsNone(self.installer(etiquete=False))                          # conteneur absent ou sans l'étiquette
        self.assertIsNone(self.upgrade.install_openwebui_control(ROOT, None, self.lanceur, self.demandes, self.sauvegardes, state=self.etat,
                                                                 inspect=lambda: True, run=self.lances.append))   # hors installation de production
        self.assertFalse(self.lanceur.exists())
        self.assertEqual(list(self.systemd.iterdir()), [])
        self.assertEqual(self.lances, [])

    def test_conteneur_etiquete_lu_par_docker(self):
        class R:
            def __init__(self, code, sortie):
                self.returncode, self.stdout = code, sortie
        ok = json.dumps([{'Config': {'Labels': {'axiorhub': 'openwebui'}}}])
        etranger = json.dumps([{'Config': {'Labels': {}}}])
        self.assertTrue(self.upgrade.openwebui_axiorhub(lambda a: R(0, ok)))
        self.assertFalse(self.upgrade.openwebui_axiorhub(lambda a: R(0, etranger)))
        self.assertFalse(self.upgrade.openwebui_axiorhub(lambda a: R(1, '')))

        def absent(a):
            raise FileNotFoundError('docker')
        self.assertFalse(self.upgrade.openwebui_axiorhub(absent))

    def test_paquet_debian_passe_par_la_meme_mise_a_jour(self):
        postinst = (ROOT / 'deploy' / 'debian' / 'postinst').read_text(encoding='utf-8')
        self.assertIn('upgrade.upgrade(source, BASE,', postinst)
        source = (ROOT / 'upgrade.py').read_text(encoding='utf-8')
        self.assertIn("receipt['openwebui_control']=install_openwebui_control(", source)


class InstallationCorrigee(unittest.TestCase):
    """Défauts corrigés de ``install-openwebui.py --mettre-a-jour`` : volume restauré au retour ; jamais vers une version plus ancienne."""
    setUp = T56112.Installation.setUp

    def ancien(self):
        self.etat['image'] = True
        self.etat['conteneur'] = {'Id': 'ancien', 'Config': {'Labels': {'axiorhub': 'openwebui'}, 'Image': DEPOT + '@sha256:' + 'a' * 64},
                                  'HostConfig': {'PortBindings': {'8080/tcp': [{'HostPort': '3005'}]}}, 'State': {'Running': True}}

    def test_retour_restaure_le_volume(self):
        self.ancien()
        self.etat['sain'] = False
        with self.assertRaisesRegex(RuntimeError, 'ancienne est remise'):
            self.ins.main(['--mettre-a-jour'], sortie=lambda s: None, racine=0)
        restauration = [c for c in self.cmds if any('tar xzf' in str(x) for x in c)]
        self.assertEqual(len(restauration), 1)
        i = self.cmds.index(restauration[0])
        self.assertEqual(self.cmds[i + 1], ['docker', 'rename', 'ancien', 'axiorhub-openwebui'])

    def test_restauration_en_echec_ancien_conteneur_relance(self):   # seconde relecture, point F
        self.ancien()
        self.etat['sain'] = False

        def echoue(*a, **k):
            raise RuntimeError('tar en échec (essai)')
        with patch.object(self.ins, 'restaurer', echoue), self.assertRaisesRegex(RuntimeError, 'Restauration des données impossible'):
            self.ins.main(['--mettre-a-jour'], sortie=lambda s: None, racine=0)
        self.assertEqual(self.cmds[-2:], [['docker', 'rename', 'ancien', 'axiorhub-openwebui'], ['docker', 'start', 'ancien']])

    def test_version_installee_plus_recente_refusee(self):
        self.ancien()
        Path(self.ins.ETAT).write_text(json.dumps({'version': '0.14.0'}), encoding='utf-8')
        with self.assertRaisesRegex(RuntimeError, 'plus récent'):
            self.ins.main(['--mettre-a-jour'], sortie=lambda s: None, racine=0)
        self.assertFalse([c for c in self.cmds if c[:2] in (['docker', 'stop'], ['docker', 'run'])])


if __name__ == '__main__':
    unittest.main()

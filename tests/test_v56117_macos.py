"""5.6.117 (lot M) : poste macOS — essais exécutables SOUS WINDOWS ET LINUX (macOS simulé : ``sys.platform`` remplacé, faux outils
``security`` / ``launchctl`` / ``open`` / ``ditto`` passés comme sous-processus simulés), plus un essai du vrai trousseau sur un Mac.

M01 emplacements (Application Support, Logs, démo à côté, diagnostic) ; M02 LaunchAgent (plist lu par ``plistlib``, ``launchctl
bootstrap``/``bootout``) ; M03 trousseau (aucune valeur dans les arguments, lecture, effacement, refus) et coffre (clé dans le trousseau,
référence seule dans le fichier, repli sur fichier) ; M04 ouverture (``open``, ``open -a``, ``open -R``) ; M05 détection des outils
(Homebrew, paquets .app, Ollama) ; M06 mise à jour signée (archive macOS de l'architecture, programme détaché) ; M07 lanceur et
déploiement (racines du paquet, image disque, Corbeille, mise à jour du paquet) ; M08 préparation du paquet (Info.plist, icône .icns,
spec PyInstaller, arrêt propre hors Mac, signature Apple désactivée sans identité) ; M09 intégration continue, banc WebKit, documentation.
"""
import importlib.util
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from agent import macos56117 as M

ROOT = Path(__file__).resolve().parents[1]
MAC = sys.platform == 'darwin'
TROUSSEAU = M.Trousseau      # classe d'origine, gardée avant tout remplacement


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, ROOT / chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fait(argv, code=0, sortie='', erreur=''):
    return subprocess.CompletedProcess(argv, code, sortie, erreur)


class FauxSecurity:
    """``/usr/bin/security`` simulé : éléments génériques en mémoire, commandes interactives lues sur l'entrée standard."""

    def __init__(self, refuser=False):
        self.elements, self.argvs, self.entrees, self.refuser = {}, [], [], refuser

    def __call__(self, argv, input=None, **_):
        self.argvs.append(list(argv))
        if argv[1:] == ['-i']:
            self.entrees.append(input)
            m = re.match(r'^add-generic-password -U -a "([^"]+)" -s "([^"]+)" -l "[^"]+" -X ([0-9a-f]+)\n$', input or '')
            if self.refuser or not m:
                return fait(argv, 0, '', 'SecKeychainItemCreateFromContent: User interaction is not allowed.')   # échec muet du mode -i
            self.elements[(m.group(1), m.group(2))] = bytes.fromhex(m.group(3)).decode('ascii')
            return fait(argv)
        cle = (argv[argv.index('-a') + 1], argv[argv.index('-s') + 1])
        if argv[1] == 'find-generic-password':
            return fait(argv, 0, self.elements[cle] + '\n') if cle in self.elements else fait(argv, 44, '', 'introuvable')
        if argv[1] == 'delete-generic-password':
            return fait(argv, 0) if self.elements.pop(cle, None) is not None else fait(argv, 44)
        return fait(argv, 1)


class Enregistreur:
    def __init__(self, code=0):
        self.appels, self.code = [], code

    def __call__(self, argv, **kw):
        self.appels.append(list(argv))
        return fait(argv, self.code)


class Dossier(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='axh-macos-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)


# ================================================================================================== M01 emplacements
class Emplacements(Dossier):
    def test_M01_01_dossiers_du_mac(self):
        d = M.dossiers(self.tmp)
        self.assertEqual(d['donnees'], self.tmp / 'Library' / 'Application Support' / 'AxiorHub Pilote' / 'donnees')
        self.assertEqual(d['journaux'], self.tmp / 'Library' / 'Logs' / 'AxiorHub Pilote')
        self.assertEqual(d['demo'].parent, d['donnees'].parent)                 # démo à côté des données réelles, jamais dedans
        self.assertEqual(M.chemin_launchagent(self.tmp), self.tmp / 'Library' / 'LaunchAgents' / 'com.axiorhub.pilote.plist')

    def test_M01_02_poste_demo_et_plateforme_sous_macos_simule(self):
        poste = charger('poste_56117m', 'poste.py')
        from agent import demo56107
        with patch.object(sys, 'platform', 'darwin'):
            self.assertEqual(M.plateforme_poste(), 'macos')
            p = poste.paths(self.tmp)
            demo = demo56107.dossier_poste(self.tmp)
            reels = demo56107.dossiers_reels(self.tmp)
        self.assertEqual(p['data'], self.tmp.absolute() / 'Library' / 'Application Support' / 'AxiorHub Pilote' / 'donnees')
        self.assertEqual(p['logs'], self.tmp.absolute() / 'Library' / 'Logs' / 'AxiorHub Pilote')
        self.assertEqual(p['runtime'], p['logs'] / 'runtime.json')
        self.assertEqual(demo, p['data'].parent / 'demo')
        self.assertIn(p['data'].resolve(), reels)
        self.assertNotIn(p['data'], demo.parents)
        self.assertEqual(poste.DEFAULT_PORT, 8769)                              # port du poste, distinct du serveur et de la démo
        self.assertNotEqual(poste.DEMO_PORT, poste.DEFAULT_PORT)

    def test_M01_03_jeton_de_lancement_et_programme_des_services(self):
        poste = charger('poste_56117m2', 'poste.py')
        with patch.object(sys, 'platform', 'darwin'), patch('agent.poste_session.new_launch_token', lambda auth: 'jeton-fictif'):
            url = poste.local_url({'auth': self.tmp / 'ui-auth.json'}, 8769, '/')
        self.assertIn('/poste-session?jeton=jeton-fictif', url)                  # aucun mot de passe à saisir sous macOS non plus
        macos_dir = self.tmp / 'AxiorHub Pilote.app' / 'Contents' / 'MacOS'
        macos_dir.mkdir(parents=True)
        (macos_dir / 'axiorhub-service').write_text('')
        with patch.object(sys, 'frozen', True, create=True), patch.object(sys, 'executable', str(macos_dir / 'AxiorHub Pilote')):
            self.assertEqual(poste.service_python(), str(macos_dir / 'axiorhub-service'))

    def test_M01_05_fenetre_navigateur_d_application_ou_navigateur_par_defaut(self):
        poste = charger('poste_56117m3', 'poste.py')
        p = {'data': self.tmp / 'donnees'}
        lances = []
        url = 'http://127.0.0.1:8769/agent-courriel/poste-session?jeton=x'
        with patch.dict(sys.modules, {'tkinter': None}), patch.object(M, 'lancer', lambda argv, **kw: lances.append(argv)):
            with patch.object(M, 'executable_navigateur', lambda *a, **k: None):
                self.assertFalse(poste.open_window_macos(url, p))               # sans Tk : l'appelant garde les services
            with patch.object(M, 'executable_navigateur', lambda *a, **k: '/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge'):
                poste.open_window_macos(url, p)
        self.assertEqual(lances[0], ['/usr/bin/open', url])                      # Safari ou navigateur par défaut
        self.assertEqual(lances[1][:2], ['/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge', '--app=' + url])
        self.assertIn('--user-data-dir=' + str(self.tmp / 'donnees' / 'fenetre-navigateur'), lances[1])   # profil dédié

    def test_M01_04_diagnostic_poste_unix_et_consigne_du_mac(self):
        from agent import diagnostic5634 as D
        donnees = self.tmp / 'Library' / 'Application Support' / 'AxiorHub Pilote' / 'donnees'
        with patch.object(sys, 'platform', 'darwin'), patch.object(D.portable, 'WINDOWS', False):
            self.assertEqual(D.install_mode({'_path': str(donnees / 'config.json')}), 'poste_linux')   # jamais « serveur » (systemctl)
            self.assertEqual(D._runtime_path({'_path': str(donnees / 'config.json')}), self.tmp / 'Library' / 'Logs' / 'AxiorHub Pilote' / 'runtime.json')
            consigne = D.relaunch_hint({'_path': str(donnees / 'config.json')})
        self.assertIn('Cmd-Q', consigne)
        self.assertNotIn('systemctl', consigne)


# ================================================================================================== M02 LaunchAgent
class LaunchAgent(Dossier):
    def test_M02_01_plist_lu_par_plistlib(self):
        exe = '/Applications/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote'
        d = plistlib.loads(M.plist_octets(M.plist_launchagent(exe, self.tmp)))
        self.assertEqual(d['Label'], 'com.axiorhub.pilote')
        self.assertEqual(d['ProgramArguments'], [exe, '--no-window'])
        self.assertIs(d['RunAtLoad'], True)
        self.assertEqual(d['KeepAlive'], {'SuccessfulExit': False})            # « Arrêter » reste arrêté, une panne est relancée
        self.assertEqual(d['LimitLoadToSessionType'], 'Aqua')
        self.assertEqual(Path(d['StandardOutPath']).parent, self.tmp / 'Library' / 'Logs' / 'AxiorHub Pilote')
        self.assertNotIn('UserName', d)                                          # jamais d'autre compte, jamais root

    def test_M02_02_installation_puis_retrait_par_launchctl(self):
        faux = Enregistreur()
        r = M.installer_launchagent('/Applications/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote', self.tmp, runner=faux, uid=501)
        chemin = M.chemin_launchagent(self.tmp)
        self.assertTrue(r['charge'] and chemin.is_file() and M.launchagent_installe(self.tmp))
        self.assertEqual(faux.appels, [['/bin/launchctl', 'bootout', 'gui/501/com.axiorhub.pilote'],
                                       ['/bin/launchctl', 'bootstrap', 'gui/501', str(chemin)]])
        if os.name != 'nt':
            self.assertEqual(chemin.stat().st_mode & 0o777, 0o644)
        self.assertFalse(list(chemin.parent.glob('.*.tmp')))
        r = M.retirer_launchagent(self.tmp, runner=faux, uid=501)
        self.assertTrue(r['retire'])
        self.assertEqual(faux.appels[-1], ['/bin/launchctl', 'bootout', 'gui/501/com.axiorhub.pilote'])
        self.assertFalse(chemin.exists() or M.launchagent_installe(self.tmp))

    def test_M02_03_session_sans_interface_reglage_garde(self):
        r = M.installer_launchagent('/x/AxiorHub Pilote', self.tmp, runner=Enregistreur(code=5), uid=501)
        self.assertFalse(r['charge'])
        self.assertIn('prochaine ouverture de session', r['message'])
        self.assertTrue(M.launchagent_installe(self.tmp))

    def test_M02_04_outil_absent_echec_ordinaire(self):
        def absent(argv, **kw):
            raise FileNotFoundError(argv[0])
        r = M.installer_launchagent('/x/AxiorHub Pilote', self.tmp, runner=absent, uid=501)
        self.assertFalse(r['charge'])


# ================================================================================================== M03 trousseau et coffre
class Trousseau(unittest.TestCase):
    def test_M03_01_ecrire_lire_effacer_sans_valeur_dans_les_arguments(self):
        faux = FauxSecurity()
        t = M.Trousseau(runner=faux)
        valeur = 'clé-fictive-DOS-001 « é » 0123456789'
        self.assertTrue(t.ecrire('coffre-essai', valeur))
        self.assertEqual(t.lire('coffre-essai'), valeur)
        vus = ' '.join(' '.join(a) for a in faux.argvs)
        self.assertNotIn(valeur, vus)
        self.assertNotIn(valeur.encode('utf-8').hex(), vus)
        self.assertNotIn('-w', faux.argvs[0])                                    # écriture : commande lue sur l'entrée standard
        self.assertEqual(faux.argvs[0], ['/usr/bin/security', '-i'])
        self.assertNotIn(valeur, faux.entrees[0])                                # même l'entrée standard ne porte que l'hexadécimal
        self.assertTrue(t.effacer('coffre-essai'))
        self.assertIsNone(t.lire('coffre-essai'))
        self.assertFalse(t.effacer('coffre-essai'))

    def test_M03_02_refus_et_echec_muet(self):
        t = M.Trousseau(runner=FauxSecurity())
        for compte in ('a"b', 'a\nb', '', 'x' * 200):
            with self.assertRaises(M.TrousseauErreur):
                t.ecrire(compte, 'v')
        for valeur in ('', 'a\nb', 'a\0b'):
            with self.assertRaises(M.TrousseauErreur):
                t.ecrire('compte', valeur)
        with self.assertRaises(M.TrousseauErreur):                              # « security -i » rend 0 même en échec : relu
            M.Trousseau(runner=FauxSecurity(refuser=True)).ecrire('compte', 'v')
        with self.assertRaises(M.TrousseauErreur):
            M.Trousseau(service='a"b')

    def test_M03_03_coffre_cle_dans_le_trousseau_reference_seule_dans_le_fichier(self):
        from agent import vault567
        faux = FauxSecurity()
        vault567._CLES_TROUSSEAU.clear()
        self.addCleanup(vault567._CLES_TROUSSEAU.clear)
        with tempfile.TemporaryDirectory() as tmp, patch.object(M, 'trousseau_actif', lambda: True), \
                patch.object(M, 'Trousseau', lambda *a, **k: TROUSSEAU(runner=faux)):
            chemin = Path(tmp) / 'secrets' / 'imap.secret'
            vault567.write(chemin, 'mot-de-passe-fictif-DURAND')
            cle = (chemin.parent / '.master.key').read_text(encoding='ascii').strip()
            self.assertTrue(cle.startswith('AXIORHUB-TROUSSEAU-V1:coffre-'))
            self.assertIn((cle.split(':', 1)[1], 'AxiorHub Pilote'), faux.elements)
            vraie = TROUSSEAU(runner=faux).lire(cle.split(':', 1)[1])
            self.assertEqual(len(vraie), 44)                                     # clé Fernet rangée dans le trousseau
            self.assertNotIn(vraie, (chemin.parent / '.master.key').read_text(encoding='ascii'))
            texte = chemin.read_text(encoding='utf-8').strip()
            self.assertEqual(vault567.decrypt(chemin, texte), 'mot-de-passe-fictif-DURAND')
            self.assertEqual(vault567.contenu_cle(chemin.parent / '.master.key'), vraie.encode('ascii'))   # sauvegarde : la vraie clé
            vault567._CLES_TROUSSEAU.clear()
            faux.elements.clear()                                                # élément retiré du trousseau : refus clair
            from agent.common import Stop
            with self.assertRaises(Stop):
                vault567.contenu_cle(chemin.parent / '.master.key')

    def test_M03_04_trousseau_refuse_cle_dans_le_fichier(self):
        from agent import vault567
        with tempfile.TemporaryDirectory() as tmp, patch.object(M, 'trousseau_actif', lambda: True), \
                patch.object(M, 'Trousseau', lambda *a, **k: TROUSSEAU(runner=FauxSecurity(refuser=True))):
            chemin = Path(tmp) / 'secrets' / 'imap.secret'
            vault567.write(chemin, 'valeur-fictive')
            brut = (chemin.parent / '.master.key').read_bytes()
            self.assertFalse(brut.startswith(b'AXIORHUB-TROUSSEAU'))
            self.assertEqual(len(brut.strip()), 44)                              # clé Fernet ordinaire
            self.assertEqual(vault567.decrypt(chemin, chemin.read_text(encoding='utf-8').strip()), 'valeur-fictive')

    def test_M03_05_hors_mac_coffre_inchange(self):
        from agent import vault567
        with tempfile.TemporaryDirectory() as tmp, patch.object(sys, 'platform', 'linux'):
            self.assertFalse(M.trousseau_actif())
            chemin = Path(tmp) / 'secrets' / 'x.secret'
            vault567.write(chemin, 'v')
            self.assertEqual(len((chemin.parent / '.master.key').read_bytes().strip()), 44)

    @unittest.skipUnless(MAC and shutil.which('security'), 'vrai trousseau : Mac seulement (tâche macos de l’intégration continue)')
    def test_M03_06_vrai_trousseau_du_mac(self):
        import secrets
        t = M.Trousseau(service='AxiorHub Pilote essai %s' % secrets.token_hex(4))
        compte = 'essai-' + secrets.token_hex(4)
        valeur = 'valeur-fictive-' + secrets.token_hex(8)
        try:
            t.ecrire(compte, valeur)
        except M.TrousseauErreur:
            if os.environ.get('GITHUB_ACTIONS'):   # intégration continue : l'échec doit se voir (écriture par « security -i »)
                raise
            self.skipTest('trousseau de session verrouillé sur cette machine')
        try:
            self.assertEqual(t.lire(compte), valeur)
            t.ecrire(compte, valeur + '-2')                                      # -U : remplacement
            self.assertEqual(t.lire(compte), valeur + '-2')
        finally:
            self.assertTrue(t.effacer(compte))
        self.assertIsNone(t.lire(compte))


# ================================================================================================== M04 ouverture
class Ouverture(Dossier):
    def test_M04_01_commandes_open(self):
        self.assertEqual(M.commande_ouvrir('/x/a.pdf'), ['/usr/bin/open', '/x/a.pdf'])
        self.assertEqual(M.commande_ouvrir('/x/a.docx', 'Microsoft Word'), ['/usr/bin/open', '-a', 'Microsoft Word', '/x/a.docx'])
        self.assertEqual(M.commande_reveler('/x/a.pdf'), ['/usr/bin/open', '-R', '/x/a.pdf'])
        vus = []
        M.lancer(['/usr/bin/open', '/x'], popen=lambda argv, **kw: vus.append((argv, kw)))
        self.assertTrue(vus[0][1]['start_new_session'] and vus[0][1]['close_fds'])
        self.assertNotIn('shell', vus[0][1])

    def test_M04_02_word_puis_libreoffice_puis_application_par_defaut(self):
        from agent import ouvrir_word56108 as O
        lances = []
        for presentes, attendu in ((('word', 'libreoffice'), 'Microsoft Word'), (('libreoffice',), 'LibreOffice'), ((), None)):
            with patch.object(sys, 'platform', 'darwin'), \
                    patch.object(M, 'application', lambda cle, *a, **k: Path('/Applications/x.app') if cle in presentes else None):
                info = O.traitement('docx')
                pdf = O.traitement('pdf')
            if attendu is None:
                self.assertIsNone(info)                                          # aucun traitement de texte : message clair (inchangé)
                continue
            self.assertEqual((info['systeme'], info['nom'], info['application']), ('macos', attendu, attendu))
            with patch.object(M, 'lancer', lambda argv, **kw: lances.append(argv)):
                O._lancer(self.tmp / 'copie.docx', info)
                O._lancer(self.tmp / 'copie.pdf', pdf)
            self.assertEqual(lances[-2], ['/usr/bin/open', '-a', attendu, str(self.tmp / 'copie.docx')])
            self.assertEqual(lances[-1], ['/usr/bin/open', str(self.tmp / 'copie.pdf')])
        self.assertEqual(pdf['systeme'], 'macos')

    def test_M04_03_document_et_finder(self):
        from agent import ordalie56113
        lances = []
        with patch.object(sys, 'platform', 'darwin'), patch.object(M, 'lancer', lambda argv, **kw: lances.append(argv)):
            ordalie56113._ouvrir_sur_le_poste(self.tmp / 'rapport.pdf', 'document')
            ordalie56113._ouvrir_sur_le_poste(self.tmp / 'rapport.pdf', 'dossier')
        self.assertEqual(lances, [['/usr/bin/open', str(self.tmp / 'rapport.pdf')], ['/usr/bin/open', '-R', str(self.tmp / 'rapport.pdf')]])

    def test_M04_04_navigateur_d_application(self):
        mac = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
        self.assertEqual(M.executable_navigateur(self.tmp, isfile=lambda p: Path(p) == Path(mac)), str(Path(mac)))
        self.assertIsNone(M.executable_navigateur(self.tmp, isfile=lambda p: False))
        from agent import cdp5673, talk5643
        with patch.object(sys, 'platform', 'darwin'), patch.object(cdp5673.os, 'name', 'posix'), patch.object(talk5643.os, 'name', 'posix'), \
                patch('shutil.which', lambda n: None), patch.object(M, 'executable_navigateur', lambda *a, **k: mac):
            self.assertEqual(cdp5673.find_browser({}), mac)
            self.assertEqual(talk5643._navigateur_application(), mac)


# ================================================================================================== M05 outils
class Outils(Dossier):
    def test_M05_01_homebrew_apple_silicon_puis_intel(self):
        self.assertEqual(M.trouver_outil('tesseract', which=lambda n: None, isfile=lambda p: p == '/opt/homebrew/bin/tesseract'),
                         '/opt/homebrew/bin/tesseract')
        self.assertEqual(M.trouver_outil('pdftoppm', which=lambda n: None, isfile=lambda p: p == '/usr/local/bin/pdftoppm'),
                         '/usr/local/bin/pdftoppm')
        self.assertEqual(M.trouver_outil('tesseract', which=lambda n: '/chemin/du/path/tesseract', isfile=lambda p: True),
                         '/chemin/du/path/tesseract')
        self.assertIsNone(M.trouver_outil('tesseract', which=lambda n: None, isfile=lambda p: False))

    def test_M05_02_libreoffice_et_ollama_dans_les_paquets(self):
        soffice = Path('/Applications/LibreOffice.app/Contents/MacOS/soffice')
        self.assertEqual(Path(M.trouver_outil('libreoffice', which=lambda n: None, isfile=lambda p: Path(p) == soffice)), soffice)
        ollama = self.tmp / 'Applications' / 'Ollama.app' / 'Contents' / 'Resources' / 'ollama'
        self.assertEqual(Path(M.trouver_outil('ollama', home=self.tmp, which=lambda n: None, isfile=lambda p: Path(p) == ollama)), ollama)

    def test_M05_03_portable_which_et_environnement_des_outils(self):
        from agent import portable
        outil = self.tmp / 'tesseract'
        outil.write_text('')
        with patch.object(sys, 'platform', 'darwin'), patch.object(portable, 'WINDOWS', False), patch('shutil.which', lambda n: None), \
                patch.object(M, 'candidats_outil', lambda nom, home=None: [str(outil)]):
            self.assertEqual(portable.which('tesseract'), str(outil))
            env = portable.tool_env(OMP_THREAD_LIMIT=1)
        self.assertTrue(env['PATH'].startswith('/opt/homebrew/bin:/usr/local/bin:'))
        self.assertEqual(env['OMP_THREAD_LIMIT'], '1')

    def test_M05_04_ollama_sur_un_mac(self):
        from agent import ia_locale56108 as L
        sys.path.insert(0, str(ROOT / 'tests'))
        from faux_ollama56108 import FausseSonde
        with patch.object(M, 'trouver_outil', lambda nom, **k: '/opt/homebrew/bin/ollama' if nom == 'ollama' else None), \
                patch.object(M, 'application', lambda nom, *a, **k: None):
            self.assertEqual(L.Sonde(plateforme='macos').executable(), {'trouve': True, 'chemin': '/opt/homebrew/bin/ollama', 'service': False})
        with patch.object(M, 'plateforme_poste', lambda: 'macos'):
            self.assertEqual(L.Sonde().plateforme, 'macos')
        bureau = types.SimpleNamespace(c={'ollama': {'url': 'http://127.0.0.1:9'}})
        with patch.object(L, 'CANDIDATS', ()):
            absent = L.detecter(bureau, sonde=FausseSonde(plateforme='macos', trouve=False))
            arrete = L.detecter(bureau, sonde=FausseSonde(plateforme='macos', trouve=True))
        self.assertEqual(absent['etat'], 'absent')
        self.assertIn('ce Mac', absent['message'])
        self.assertEqual([a['type'] for a in absent['actions']], ['lien'])     # aucune commande Ubuntu sur un Mac
        self.assertEqual(arrete['etat'], 'arrete')
        self.assertIn('ouvrez l’application Ollama', arrete['message'])
        self.assertEqual(arrete['actions'], [])

    def test_M05_05_open_webui_du_poste_sans_equivalent(self):
        from agent import openwebui_poste56114 as P
        from agent.common import Stop
        with patch.object(M, 'plateforme_poste', lambda: 'macos'):
            self.assertEqual(P.plateforme()[0], 'macos')
            with self.assertRaises(Stop):
                P.archive_uv()
        self.assertIn('macOS', P.MESSAGES['plateforme_non_prise_en_charge'])
        self.assertIn('pas encore proposé sous macOS', M.message_sans_equivalent('openwebui_poste'))
        self.assertIn('macOS', M.message_sans_equivalent('fonction-inconnue'))

    def test_M05_07_choix_du_dossier_de_travail(self):
        from agent import config567
        for dossier in ('/System', '/Library', '/private'):
            self.assertIn(dossier, config567.SYSTEM_DIRS)                       # dossiers système de macOS refusés
        self.assertIn("'/Volumes'", (ROOT / 'agent' / 'config567.py').read_text(encoding='utf-8'))   # disques externes et partages

    def test_M05_06_limites_de_ressources_tolerees_sous_macos(self):
        from agent import documents
        faux = types.SimpleNamespace(RLIMIT_CPU=0, RLIMIT_AS=9, RLIMIT_FSIZE=1, RLIMIT_NOFILE=7, poses=[])

        def setrlimit(cle, valeurs):
            if cle == 9:
                raise ValueError('current limit exceeds maximum limit')
            faux.poses.append(cle)
        faux.setrlimit = setrlimit
        with patch.object(documents, 'resource', faux), patch.object(sys, 'platform', 'darwin'):
            documents.limits()
        self.assertEqual(faux.poses, [0, 1, 7])                                 # les autres limites restent posées
        faux.poses.clear()
        with patch.object(documents, 'resource', faux), patch.object(sys, 'platform', 'linux'), self.assertRaises(ValueError):
            documents.limits()                                                  # sous Linux, inchangé : une erreur reste une erreur


# ================================================================================================== M06 mise à jour signée
class MiseAJour(unittest.TestCase):
    def test_M06_01_plateforme_et_nom_de_l_archive(self):
        from agent import maj5661
        with patch.object(sys, 'platform', 'darwin'), patch.object(sys, 'frozen', True, create=True), patch.object(maj5661.os, 'name', 'posix'):
            self.assertEqual(maj5661.platform(), 'macos')
        with patch('platform.machine', lambda: 'arm64'):
            self.assertEqual(maj5661.architecture_macos(), 'arm64')
        with patch('platform.machine', lambda: 'x86_64'):
            self.assertEqual(maj5661.architecture_macos(), 'x86_64')
        self.assertEqual(maj5661.ASSETS['macos'].format(v='9.9.9', a='arm64'), 'AxiorHub-Pilote-9.9.9-macos-arm64.zip')
        with patch.object(sys, 'executable', '/Applications/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote'):
            cmd = maj5661.macos_command('/tmp/a.zip', '9.9.9')
        self.assertEqual(cmd[1:], ['--mettre-a-jour', '/tmp/a.zip', '9.9.9'])
        from agent import chatgpt5697, web5662
        with patch.object(maj5661, 'platform', lambda: 'macos'):
            self.assertTrue(chatgpt5697.est_poste())
            self.assertTrue(web5662.local_browser({'REMOTE_ADDR': '127.0.0.1'}))


class MiseAJourSignee(unittest.TestCase):
    """Même vérification que Windows et Ubuntu (empreinte, puis signature SSHSIG), sur l'archive macOS de l'architecture du Mac."""

    def setUp(self):
        import test_v5652 as base
        self.base = base.Base(methodName='run')
        self.base.setUp()
        self.addCleanup(self.base.doCleanups)
        self.desk = self.base.desk
        from agent import maj5661, signature5661
        self.keygen = shutil.which('ssh-keygen')
        if not self.keygen:
            self.skipTest('ssh-keygen absent')
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.key = self.tmp / 'k'
        subprocess.run([self.keygen, '-q', '-t', 'ed25519', '-N', '', '-f', str(self.key), '-C', 'essai'], check=True, stdin=subprocess.DEVNULL, timeout=60)
        signers = self.tmp / 'signers'
        signers.write_text('axiorhub-pilote namespaces="axiorhub-release" %s\n' % self.key.with_suffix('.pub').read_text().strip())
        for name, value in (('SHIPPED', signers), ('SERVER', self.tmp / 'absent')):
            p = patch.object(signature5661, name, value)
            p.start()
            self.addCleanup(p.stop)
        import test_v5661
        maj5661.check(self.desk, fetch=lambda url: test_v5661.FEED.encode(), force=True)

    def _signes(self, contenu):
        import hashlib
        f = self.tmp / 'app.zip'
        f.write_bytes(contenu)
        subprocess.run([self.keygen, '-Y', 'sign', '-f', str(self.key), '-n', 'axiorhub-release', str(f)], check=True, capture_output=True,
                       stdin=subprocess.DEVNULL, timeout=60)
        return {'': contenu, '.sha256': (hashlib.sha256(contenu).hexdigest() + '  app\n').encode(), '.sig': (self.tmp / 'app.zip.sig').read_bytes()}

    def _fetch(self, fichiers, vus):
        def fetch(url, dest):
            vus.append(url)
            suffixe = next((s for s in ('.sha256', '.sig') if url.endswith(s)), '')
            Path(dest).write_bytes(fichiers[suffixe])
            return dest
        return fetch

    def test_M06_02_archive_verifiee_puis_programme_detache(self):
        from agent import maj5661
        vus, lances = [], []
        runner = types.SimpleNamespace(Popen=lambda cmd, **k: lances.append((cmd, k)), run=None)
        with patch.object(maj5661, 'architecture_macos', lambda: 'x86_64'), \
                patch.object(sys, 'executable', '/Applications/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote'):
            out = maj5661.local_update(self.desk, {'version': '9.9.9', 'plateforme': 'macos'},
                                       fetch=self._fetch(self._signes(b'PK archive fictive'), vus), runner=runner)
        self.assertEqual(out['etat'], 'lancee')
        self.assertTrue(vus[0].endswith('/releases/download/v9.9.9/AxiorHub-Pilote-9.9.9-macos-x86_64.zip'), vus)
        cmd, options = lances[0]
        self.assertEqual(cmd[1], '--mettre-a-jour')
        self.assertTrue(cmd[2].endswith('AxiorHub-Pilote-9.9.9-macos-x86_64.zip') and cmd[3] == '9.9.9')
        self.assertTrue(options['start_new_session'])                           # survit à l'arrêt des services
        self.assertNotIn('shell', options)

    def test_M06_03_archive_modifiee_jamais_installee(self):
        from agent import maj5661
        from agent.common import Stop
        import hashlib
        fichiers = self._signes(b'PK archive fictive')
        fichiers[''] = b'PK archive piegee'
        fichiers['.sha256'] = (hashlib.sha256(fichiers['']).hexdigest() + '  app\n').encode()
        lances = []
        runner = types.SimpleNamespace(Popen=lambda cmd, **k: lances.append(cmd), run=lambda *a, **k: lances.append(a))
        with self.assertRaises(Stop):
            maj5661.local_update(self.desk, {'version': '9.9.9', 'plateforme': 'macos'}, fetch=self._fetch(fichiers, []), runner=runner)
        self.assertEqual(lances, [])
        self.assertEqual(maj5661.last_result(self.desk)['motif'], 'signature_invalide')


# ================================================================================================== M07 lanceur et déploiement
class Lanceur(Dossier):
    def setUp(self):
        super().setUp()
        self.L = charger('lanceur_macos_56117', 'macos/lanceur.py')

    def test_M07_01_racines_du_paquet_et_scripts_refuses(self):
        contents = self.tmp / 'AxiorHub Pilote.app' / 'Contents'
        (contents / 'Frameworks').mkdir(parents=True)
        (contents / 'Resources').mkdir()
        (contents / 'Resources' / 'essai.py').write_text('import sys\nsys.modules[__name__].RESULTAT = 1\n', encoding='utf-8')
        (self.tmp / 'dehors.py').write_text('raise SystemExit(9)\n', encoding='utf-8')
        racines = self.L.racines(contents / 'Frameworks')
        self.assertEqual(racines, [(contents / 'Frameworks').resolve(), (contents / 'Resources').resolve()])
        self.assertEqual(self.L.run_script(contents / 'Frameworks', [str(contents / 'Resources' / 'essai.py')]), 0)
        self.assertEqual(self.L.run_script(contents / 'Frameworks', [str(self.tmp / 'dehors.py')]), 2)
        self.assertEqual(self.L.run_script(contents / 'Frameworks', [str(contents / 'Resources' / 'absent.py')]), 2)
        self.assertEqual(self.L.racines(self.tmp), [self.tmp.resolve()])         # hors paquet : la racine seule

    def test_M07_02_lien_axiorhub_et_options(self):
        vus = []
        with patch.object(self.L, 'liaison', lambda root, rest: vus.append(('liaison', rest)) or 0), \
                patch.object(self.L, 'run_script', lambda root, argv: vus.append(('script', argv)) or 0):
            self.L.main(['axiorhub://chatgpt/liaison?id=abc'])
            self.L.main(['-psn_0_12345'])
            self.L.main(['--no-window'])
        self.assertEqual(vus, [('liaison', ['axiorhub://chatgpt/liaison?id=abc']), ('script', ['poste.py']), ('script', ['poste.py', '--no-window'])])
        self.assertEqual(self.L.main(['--mettre-a-jour', 'seul']), 2)
        self.assertEqual(self.L.main(['--demarrage-session', 'peut-etre']), 2)


class Deploiement(Dossier):
    def setUp(self):
        super().setUp()
        from macos import deploiement as D
        self.D = D
        self.home = self.tmp / 'home'
        self.apps = self.tmp / 'Applications'
        for cle, valeur in (('AXIORHUB_MAC_HOME', str(self.home)), ('AXIORHUB_MAC_APPLICATIONS', str(self.apps))):
            p = patch.dict(os.environ, {cle: valeur})
            p.start()
            self.addCleanup(p.stop)

    def paquet(self, dossier, version):
        app = Path(dossier) / 'AxiorHub Pilote.app'
        (app / 'Contents' / 'MacOS').mkdir(parents=True)
        (app / 'Contents' / 'MacOS' / 'AxiorHub Pilote').write_text(version)
        (app / 'Contents' / 'Info.plist').write_bytes(plistlib.dumps({'CFBundleShortVersionString': version}))
        return app

    def ditto(self, appels, source=None):
        """``ditto`` simulé : copie d'un paquet, ou « extraction » d'une archive (dossier ``source`` copié)."""
        def run(argv, **kw):
            appels.append(list(argv))
            if argv[1] == '-x':
                shutil.copytree(source, Path(argv[-1]) / 'AxiorHub Pilote.app')
            else:
                shutil.copytree(argv[1], argv[2])
            return fait(argv)
        return run

    def test_M07_03_isole_et_cible(self):
        self.assertTrue(self.D.isole(Path('/Volumes/AxiorHub Pilote 5.6.117/AxiorHub Pilote.app')))
        self.assertTrue(self.D.isole(Path('/private/var/folders/x/AppTranslocation/ABC/d/AxiorHub Pilote.app')))
        self.assertFalse(self.D.isole(Path('/Applications/AxiorHub Pilote.app')))
        self.assertEqual(self.D.cible_installation(), self.apps)
        with patch.dict(os.environ, {'AXIORHUB_MAC_APPLICATIONS': ''}):
            self.assertEqual(self.D.cible_installation(ecrivable=lambda p, m: True), Path('/Applications'))
            self.assertEqual(self.D.cible_installation(ecrivable=lambda p, m: False), self.home / 'Applications')
        self.assertEqual(self.D.paquet_courant('/Applications/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote').name, 'AxiorHub Pilote.app')

    def test_M07_04_installation_depuis_l_image_disque_ancienne_a_la_corbeille(self):
        source = self.paquet(self.tmp / 'volume', '5.6.117')
        self.paquet(self.apps, '5.6.116')
        appels = []
        final = self.D.installer(source=source, runner=self.ditto(appels))
        self.assertEqual(appels[0][0], '/usr/bin/ditto')
        self.assertEqual(self.D.version_paquet(final), '5.6.117')
        self.assertEqual(self.D.version_paquet(self.home / '.Trash' / 'AxiorHub Pilote 5.6.116.app'), '5.6.116')   # jamais effacée
        self.assertFalse([p for p in self.apps.iterdir() if p.name.startswith('.')])

    def test_M07_05_mise_a_jour_du_paquet(self):
        app = self.paquet(self.apps, '5.6.117')
        nouveau = self.paquet(self.tmp / 'archive', '5.6.118')
        appels, ouverts = [], []
        with patch.object(self.D, 'arreter_instance', lambda: True), patch.object(M, 'lancer', lambda argv, **kw: ouverts.append(argv)):
            self.D.mettre_a_jour(self.tmp / 'archive.zip', '5.6.118', paquet=app, runner=self.ditto(appels, nouveau))
        self.assertEqual(appels[0][:3], ['/usr/bin/ditto', '-x', '-k'])
        self.assertEqual(self.D.version_paquet(app), '5.6.118')
        self.assertEqual(self.D.version_paquet(self.home / '.Trash' / 'AxiorHub Pilote 5.6.117.app'), '5.6.117')
        self.assertEqual(ouverts, [['/usr/bin/open', str(app)]])
        self.assertFalse([p for p in self.apps.iterdir() if p.name.startswith('.')])

    def test_M07_06_version_inattendue_rien_ne_change(self):
        app = self.paquet(self.apps, '5.6.117')
        autre = self.paquet(self.tmp / 'archive', '5.6.200')
        arrets = []
        with patch.object(self.D, 'arreter_instance', lambda: arrets.append(1)), self.assertRaises(ValueError):
            self.D.mettre_a_jour(self.tmp / 'a.zip', '5.6.118', paquet=app, runner=self.ditto([], autre), ouvrir=False)
        self.assertEqual(self.D.version_paquet(app), '5.6.117')
        self.assertEqual(arrets, [])                                             # services jamais arrêtés pour rien

    def test_M07_07_desinstallation_donnees_gardees_puis_corbeille(self):
        app = self.paquet(self.apps, '5.6.117')
        donnees = M.dossiers(self.home)['donnees']
        donnees.mkdir(parents=True)
        (donnees / 'config.json').write_text('{}')
        faux = Enregistreur()
        with patch.object(self.D, 'arreter_instance', lambda: True), patch.object(M, '_uid', lambda: 501):
            M.installer_launchagent('/x', self.home, runner=faux, uid=501)
            faits = self.D.desinstaller(paquet=app, runner=faux)
        self.assertFalse(app.exists() or M.launchagent_installe(self.home))
        self.assertTrue((donnees / 'config.json').is_file())                     # données conservées par défaut
        self.assertEqual(len(faits), 1)
        app = self.paquet(self.apps, '5.6.117')
        with patch.object(self.D, 'arreter_instance', lambda: True):
            faits = self.D.desinstaller(purge_data=True, paquet=app, runner=faux)
        self.assertFalse(donnees.exists())
        self.assertTrue(any((p / 'donnees' / 'config.json').is_file() for p in (self.home / '.Trash').iterdir()))   # à la Corbeille

    def test_M07_08_arret_du_superviseur(self):
        journaux = M.dossiers(self.home)['journaux']
        journaux.mkdir(parents=True)
        (journaux / 'runtime.json').write_text(json.dumps({'pid': 424242, 'processes': {'interface': 424243}}))
        signaux = []
        self.assertTrue(self.D.arreter_instance(attente=0, kill=lambda pid, sig: signaux.append((pid, sig)), alive=lambda pid: False))
        import signal
        self.assertEqual(signaux, [(424242, signal.SIGTERM)])


# ================================================================================================== M08 préparation du paquet
class Paquet(Dossier):
    def setUp(self):
        super().setUp()
        self.B = charger('build_macos_56117', 'scripts/build-macos.py')

    def test_M08_01_preparation_testable_hors_mac(self):
        faits = self.B.preparer(self.tmp / 'prep', '5.6.117', 'arm64')
        info = plistlib.loads(faits['info_plist'].read_bytes())
        self.assertEqual(info['CFBundleIdentifier'], 'com.axiorhub.pilote')
        self.assertEqual((info['CFBundleShortVersionString'], info['CFBundleVersion']), ('5.6.117', '5.6.117'))
        self.assertEqual(info['CFBundleExecutable'], 'AxiorHub Pilote')
        self.assertEqual(info['CFBundleIconFile'], 'axiorhub.icns')
        self.assertEqual(info['LSMinimumSystemVersion'], '12.0')
        self.assertEqual(info['CFBundleURLTypes'][0]['CFBundleURLSchemes'], ['axiorhub'])
        self.assertEqual(info['LSArchitecturePriority'], ['arm64'])
        agent = plistlib.loads(faits['launchagent'].read_bytes())
        self.assertEqual(agent['ProgramArguments'][1:], ['--no-window'])
        from macos import marque
        types_icns = marque.lire_icns(faits['icns'].read_bytes())
        self.assertIn(('ic09', 512), types_icns)                                # 512 px au moins, quel que soit Pillow
        spec = faits['spec'].read_text(encoding='utf-8')
        for attendu in ("BUNDLE(", "target_arch='arm64'", "bundle_identifier='com.axiorhub.pilote'", "name='axiorhub-service'",
                        "collect_submodules('macos')", 'argv_emulation=True', 'macos', 'lanceur.py'):
            self.assertIn(attendu, spec)
        self.assertNotIn("collect_submodules('windows')", spec)
        cibles = {Path(src).resolve().relative_to(ROOT).as_posix() for src, _ in self.B.datas()}
        self.assertFalse([c for c in cibles if c.startswith(('windows/', 'docs/historique/'))])
        self.assertIn('macos/lanceur.py', cibles)
        self.assertIn('poste.py', cibles)
        self.assertTrue((faits['image'] / 'LISEZMOI.txt').is_file())

    def test_M08_02_icone_icns_complete_avec_pillow(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest('Pillow absent')
        from macos import marque
        donnees = marque.icns_depuis_pngs(marque.pngs_pour_icns())
        lus = dict(marque.lire_icns(donnees))
        self.assertEqual(lus, {'icp4': 16, 'icp5': 32, 'ic11': 32, 'icp6': 64, 'ic12': 64, 'ic07': 128, 'ic08': 256, 'ic13': 256,
                               'ic09': 512, 'ic14': 512})
        with self.assertRaises(ValueError):
            marque.icns_depuis_pngs({16: b'pas un png'})

    def test_M08_03_construction_hors_mac_arret_propre(self):
        if MAC:
            self.skipTest('sur un Mac, la construction réelle est faite par la tâche macos')
        import io
        from contextlib import redirect_stdout
        tampon = io.StringIO()
        with redirect_stdout(tampon):
            code = self.B.main([str(self.tmp / 'sortie')])
        self.assertEqual(code, 2)
        self.assertIn('à lancer sur un Mac', tampon.getvalue())
        self.assertFalse((self.tmp / 'sortie').exists())

    def test_M08_04_signature_apple_desactivee_sans_identite(self):
        self.assertEqual(self.B.commandes_signature('/x/A.app', env={}), [])
        self.assertEqual(self.B.commandes_notarisation('/x/A.dmg', env={}), [])
        env = {'APPLE_DEVELOPER_ID': 'Developer ID Application: Cabinet Fictif (ABCDE12345)'}
        signe = self.B.commandes_signature('/x/A.app', env=env)
        self.assertEqual(signe[0][:2], ['codesign', '--force'])
        self.assertIn('runtime', signe[0])
        self.assertEqual([c[:2] for c in self.B.commandes_notarisation('/x/A.dmg', env=env)], [['codesign', '--force']])   # signée, non notarisée
        notar = self.B.commandes_notarisation('/x/A.dmg', env={**env, 'APPLE_NOTARY_PROFILE': 'axiorhub'})
        self.assertEqual([c[:3] for c in notar[1:]], [['xcrun', 'notarytool', 'submit'], ['xcrun', 'stapler', 'staple']])
        self.assertIn('--keychain-profile', notar[1])
        for cmd in notar:                                                       # aucun mot de passe sur une ligne de commande
            self.assertFalse([a for a in cmd if a in ('--password', '-p')])
        texte = (ROOT / 'scripts' / 'build-macos.py').read_text(encoding='utf-8')
        self.assertNotRegex(texte, r'Developer ID Application: [A-Z]')        # aucune identité dans le code

    def test_M08_05_noms_et_architectures(self):
        self.assertEqual(self.B.noms('5.6.117', 'arm64')['dmg'], 'AxiorHub-Pilote-5.6.117-macos-arm64.dmg')
        self.assertEqual(self.B.noms('5.6.117', 'x86_64')['zip'], 'AxiorHub-Pilote-5.6.117-macos-x86_64.zip')
        self.assertEqual(self.B.architecture('aarch64'), 'arm64')
        self.assertEqual(self.B.architecture('AMD64'), 'x86_64')
        with self.assertRaises(SystemExit):
            self.B.preparer(self.tmp / 'p', '5.6.117', 'ppc')
        req = (ROOT / 'scripts' / 'macos-requirements.txt').read_text(encoding='utf-8')
        win = (ROOT / 'scripts' / 'windows-requirements.txt').read_text(encoding='utf-8')
        for ligne in (l for l in win.splitlines() if l and not l.startswith('#')):
            self.assertIn(ligne, req)                                           # mêmes versions que le poste Windows


# ================================================================================================== M09 intégration continue, banc, documentation
class Integration(unittest.TestCase):
    def test_M09_01_tache_macos(self):
        texte = (ROOT / '.github' / 'workflows' / 'tests.yml').read_text(encoding='utf-8')
        try:
            import yaml
        except ImportError:
            yaml = None
        if yaml is not None:
            tache = yaml.safe_load(texte)['jobs']['macos']
            self.assertEqual({(x['runner'], x['arch']) for x in tache['strategy']['matrix']['include']},
                             {('macos-15', 'arm64'), ('macos-15-intel', 'x86_64')})
            etapes = '\n'.join(str(e.get('run', '')) for e in tache['steps'])
        else:
            etapes = texte.split('\n  macos:', 1)[1].split('\n  navigateur:', 1)[0]
        for attendu in ('test_v56117_macos.py', 'scripts/build-macos.py', 'scripts/essai-demarrage-poste.py', '--navigateur webkit',
                        '--navigateur chromium', 'playwright install webkit chromium', 'hdiutil attach'):
            self.assertIn(attendu, etapes)
        self.assertIn('axiorhub-pilote-macos-${{ matrix.arch }}', texte)

    def test_M09_02_banc_webkit(self):
        sys.path.insert(0, str(ROOT / 'scripts'))
        nav = charger('parcours_navigateur_56117m', 'scripts/parcours-navigateur.py')
        self.assertFalse(nav.hors_banc('http://127.0.0.1:8123/agent-courriel/'))
        self.assertFalse(nav.hors_banc('data:image/png;base64,AAAA'))
        self.assertTrue(nav.hors_banc('https://cdn.example.test/x.js'))
        self.assertIn('P117Ma', {i for i, _, _ in nav.PARCOURS})
        routes = []
        nav.bloquer_hors_banc(types.SimpleNamespace(route=lambda motif, gestion: routes.append((motif, gestion))))
        self.assertTrue(routes and routes[0][0]('https://example.test/'))
        self.assertIn("'webkit'", (ROOT / 'scripts' / 'parcours-navigateur.py').read_text(encoding='utf-8'))

    def test_M09_03_documentation(self):
        doc = (ROOT / 'docs' / 'INSTALLATION-MACOS.md').read_text(encoding='utf-8')
        win = (ROOT / 'docs' / 'INSTALLATION-WINDOWS.md').read_text(encoding='utf-8')
        rubriques = [l for l in win.splitlines() if l.startswith('## ')]
        for r in rubriques:
            self.assertIn(r.replace('l\'installateur', 'l\'application'), doc)   # mêmes rubriques que Windows
        for attendu in ('Ouvrir quand même', 'Confidentialité et sécurité', '~/Library/Application Support/AxiorHub Pilote',
                        '~/Library/Logs/AxiorHub Pilote', 'com.axiorhub.pilote.plist', 'APPLE_DEVELOPER_ID', 'trousseau'):
            self.assertIn(attendu, doc)
        for nom in ('README.md', 'README.en.md', 'README.de.md', 'README.es.md'):
            texte = (ROOT / nom).read_text(encoding='utf-8')
            self.assertGreaterEqual(texte.count('docs/INSTALLATION-MACOS.md'), 2, nom)   # lien d'en-tête et tableau des versions


if __name__ == '__main__':
    unittest.main()

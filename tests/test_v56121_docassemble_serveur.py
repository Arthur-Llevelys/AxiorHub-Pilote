"""5.6.121, lot DA (§ 9.14) : réglage de Docassemble retrouvable (DA1) et installation FACULTATIVE par boutons sur le serveur (DA2).

Lanceur root ``configure-docassemble-serveur.py`` exercé sur une machine SIMULÉE (racine de fichiers temporaire, faux ``systemctl``,
``docker``, ``ss``, ``uname``, ``/proc/meminfo``, faux Docassemble en mémoire) : rien n'est téléchargé ni installé, aucun service réel n'est
contacté (toute résolution de nom hors de la boucle locale lève une erreur ; ``subprocess.run`` réel interdit). Interface
(``docassemble_serveur56121``) : présentation avant tout bouton, récapitulatif mesuré exigé, case « J'ai pris connaissance », mode local
strict, « Relier » (fiche « Docassemble » renseignée, clé au coffre, test sur un faux Docassemble HTTP local), activation laissée à
l'administrateur, désinstallation confirmée, écran sur poste et en conteneur. Données fictives seulement (example.test)."""
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import unittest
from unittest.mock import patch

import faux_docassemble56121 as FD
import test_agent
from agent import connexions5652 as CX, data_policy5689 as dp, docassemble56117 as DA, docassemble_serveur56121 as S, web5632
from agent.desk import Desk

R = S.racine()
ROOT = Path(__file__).resolve().parents[1]
ADMIN = 'cabinet'
_VRAI_GETADDRINFO = socket.getaddrinfo
GO = 1000 ** 3


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *a, **k)


class Garde(unittest.TestCase):
    def garder(self, libre=50 * GO):
        self.libre = libre
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local), patch.object(R, 'disque_libre', side_effect=lambda *_a: self.libre),
                  patch('subprocess.run', side_effect=AssertionError('aucune commande réelle dans les essais'))):
            p.start()
            self.addCleanup(p.stop)


# ------------------------------------------------------------------------------------------------ lanceur root (machine simulée)
class Lanceur(Garde):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='da121-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.machine = FD.FausseMachine(self.tmp / 'racine')
        self.dossier = self.tmp / 'demandes'
        self.dossier.mkdir()
        self.garder()

    def demander(self, **data):
        (self.dossier / 'demande.json').write_text(json.dumps(data), encoding='utf-8')
        return R.appliquer_demande(self.dossier, self.machine.systeme(), verrou_chemin=str(self.tmp / 'sans' / 'verrou'))

    def etat(self):
        return json.loads((self.dossier / 'etat.json').read_text(encoding='utf-8'))

    def livraison(self):
        p = self.dossier / R.LIVRAISON
        return json.loads(p.read_text(encoding='utf-8')) if p.exists() else None

    def installer(self):
        self.assertEqual(self.demander(action='preparer')['etat'], 'reussie')
        r = self.demander(action='installer', empreinte=self.etat()['recapitulatif']['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        return r

    def test_DAS1_liste_fermee_version_figee_valeurs_relevees(self):
        self.assertEqual(R.valider_demande({'action': 'preparer', 'image': 'autre:latest', 'commande': 'sh', 'port': 80}), {'action': 'preparer', 'id': '', 'par': ''})
        for data, code in (({'action': 'executer'}, 'action_inconnue'), ({'action': 'installer'}, 'parametre_manquant'),
                           ({'action': 'installer', 'empreinte': 'ABC'}, 'valeur_invalide'), ({'action': 'desinstaller', 'supprimer_donnees': 'oui'}, 'valeur_invalide'),
                           ('texte', 'demande_refusee')):
            with self.assertRaises(R.Refus) as ctx:
                R.valider_demande(data)
            self.assertEqual(str(ctx.exception), code)
        self.assertRegex(R.EMPREINTE_IMAGE, r'^[0-9a-f]{64}$')
        self.assertRegex(R.VERSION_DOCASSEMBLE, r'^\d+\.\d+\.\d+$')
        self.assertEqual(R.ETIQUETTE_DEPOT, 'v' + R.VERSION_DOCASSEMBLE)
        self.assertEqual(R.reference_image(), 'docker.io/jhpyle/docassemble:%s@sha256:%s' % (R.VERSION_DOCASSEMBLE, R.EMPREINTE_IMAGE))
        self.assertEqual(sorted(R.TAILLES_TELECHARGEMENT), ['amd64', 'arm64'])
        self.assertTrue(all(isinstance(t, int) and 3 * GO < t < 6 * GO for t in R.TAILLES_TELECHARGEMENT.values()))   # valeurs relevées, environ 4 Go
        self.assertTrue(R.LICENCE.startswith('MIT'))
        self.assertEqual(R.MEMOIRE_RECOMMANDEE, 4 * 1024 ** 3)
        self.assertEqual(len(R.nouvelle_cle()), 32)                                # format exigé par Docassemble
        self.assertRegex(R.nouvelle_cle(), r'^[A-Z0-9]{32}$')
        for mauvais in (("Axh-x'; rm -rf /", 'A' * 32), (R.nouveau_mot_de_passe(), 'abc')):
            with self.assertRaises(R.Refus):
                R.contenu_initial(*mauvais)

    def test_DAS2_recapitulatif_mesure_sans_rien_installer_puis_installation(self):
        r = self.demander(action='preparer')
        self.assertEqual(r['etat'], 'reussie', r)
        recap = self.etat()['recapitulatif']
        self.assertEqual((recap['version'], recap['empreinte'], recap['architecture']), (R.VERSION_DOCASSEMBLE, R.EMPREINTE_IMAGE, 'amd64'))
        self.assertEqual(recap['taille_telechargement'], R.TAILLES_TELECHARGEMENT['amd64'])
        self.assertEqual((recap['disque_libre'], recap['disque_suffisant']), (50 * GO, True))
        self.assertEqual((recap['memoire_totale'], recap['memoire_suffisante']), (8 * 1024 ** 3, True))   # mesurée dans /proc/meminfo
        self.assertEqual(recap['port'], 8781)                                       # 8780 déjà pris
        self.assertTrue(recap['licence'].startswith('MIT'))
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))   # rien téléchargé au récapitulatif
        self.assertFalse(self.machine.fichier(R.UNITE).exists())
        r = self.demander(action='installer', empreinte='0' * 64)                  # autre empreinte : rien n'est installé
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'empreinte_differente_du_recapitulatif'))
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))
        r = self.demander(action='installer', empreinte=recap['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertIn(['docker', 'pull', R.reference_image()], self.machine.commandes)
        unite = self.machine.fichier(R.UNITE).read_text(encoding='utf-8')
        for morceau in ('--publish 127.0.0.1:8781:80 ', '--log-driver none', '--pull never', 'no-new-privileges:true', '@sha256:' + R.EMPREINTE_IMAGE,
                        '--volume %s:/usr/share/docassemble/backup' % R.VOLUME, '--volume %s:/configdata' % R.CONFIGDATA, '--stop-timeout 600'):
            self.assertIn(morceau, unite)
        self.assertNotIn('0.0.0.0', unite)
        # identifiants : root seulement, transmis une fois au conteneur (qui efface le fichier), jamais dans l'état ni le journal
        ident = json.loads(self.machine.fichier(R.IDENTIFIANTS).read_text(encoding='utf-8'))
        self.assertRegex(ident['cle_amorce'], r'^[A-Z0-9]{32}$')
        if os.name != 'nt':
            self.assertEqual(self.machine.fichier(R.IDENTIFIANTS).stat().st_mode & 0o777, 0o600)
        self.assertEqual(len(self.machine.credentials_lus), 1)
        self.assertIn("DA_ADMIN_API_KEY='%s'" % ident['cle_amorce'], self.machine.credentials_lus[0])
        self.assertFalse(self.machine.fichier(R.FICHIER_INITIAL).exists())
        # clé dédiée créée par l'API de l'instance avec la clé d'amorçage, remise à l'interface (fichier 0600)
        cree = self.machine.faux.creees
        self.assertEqual(len(cree), 1)
        self.assertTrue(cree[0]['nom'].startswith('AxiorHub '))
        appel = [q for q in self.machine.faux.requetes if q['chemin'] == '/api/user/api'][0]
        self.assertEqual((appel['methode'], appel['cle']), ('POST', ident['cle_amorce']))
        livraison = self.livraison()
        self.assertEqual((livraison['cle'], livraison['adresse']), (cree[0]['cle'], 'http://127.0.0.1:8781'))
        self.assertEqual(livraison['mot_de_passe_admin'], ident['mot_de_passe'])
        if os.name != 'nt':
            self.assertEqual((self.dossier / R.LIVRAISON).stat().st_mode & 0o777, 0o600)
        etat = self.etat()
        self.assertEqual((etat['installe'], etat['service'], etat['adresse']), (True, 'actif', 'http://127.0.0.1:8781'))
        for secret in (ident['cle_amorce'], ident['mot_de_passe'], cree[0]['cle']):
            for texte in (json.dumps(etat), json.dumps(r), unite):
                self.assertNotIn(secret, texte)

    def test_DAS3_disque_insuffisant_bloque_memoire_faible_signalee_architecture(self):
        self.libre = 12 * GO
        self.machine.regler_memoire(2 * 1024 * 1024)
        self.demander(action='preparer')
        recap = self.etat()['recapitulatif']
        self.assertEqual((recap['disque_suffisant'], recap['memoire_suffisante']), (False, False))
        r = self.demander(action='installer', empreinte=recap['empreinte'])
        self.assertEqual((r['etat'], r['motif']), ('echec', 'disque_insuffisant'))
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))
        self.libre = 30 * GO                                                       # mémoire faible : signalée, pas bloquante
        self.assertEqual(self.demander(action='installer', empreinte=recap['empreinte'])['etat'], 'reussie')
        self.machine.arch = 'riscv64'
        self.assertEqual(self.demander(action='preparer')['motif'], 'architecture_non_prise_en_charge')

    def test_DAS4_entretien_cle_mise_a_jour_desinstallation_donnees_gardees(self):
        self.installer()
        premiere = self.livraison()['cle']
        self.assertEqual(self.demander(action='arreter')['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'arrete')
        self.assertEqual(self.demander(action='creer_cle')['motif'], 'docassemble_arrete')
        self.assertEqual(self.demander(action='demarrer')['etat'], 'reussie')
        self.assertEqual(self.demander(action='creer_cle')['etat'], 'reussie')
        self.assertNotEqual(self.livraison()['cle'], premiere)
        self.assertEqual(len(self.machine.faux.creees), 2)
        ancienne, version_avant = R.reference_image(), R.VERSION_DOCASSEMBLE
        with patch.object(R, 'VERSION_DOCASSEMBLE', '1.10.21'), patch.object(R, 'EMPREINTE_IMAGE', 'a' * 64):
            self.assertEqual(self.demander(action='preparer')['etat'], 'reussie')
            self.assertTrue(self.etat()['recapitulatif']['mise_a_jour'])
            r = self.demander(action='mettre_a_jour', empreinte='a' * 64)
            self.assertEqual(r['etat'], 'reussie', r)
            self.assertIn('1.10.21@sha256:' + 'a' * 64, self.machine.fichier(R.UNITE).read_text(encoding='utf-8'))
            self.assertEqual(self.etat()['version_precedente'], version_avant)
        self.assertIn(ancienne, self.machine.images)                              # ancienne image gardée
        ident = self.machine.fichier(R.IDENTIFIANTS).read_text(encoding='utf-8')
        r = self.demander(action='desinstaller')
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertFalse(self.machine.fichier(R.UNITE).exists())
        self.assertIn(R.VOLUME, self.machine.volumes)                              # données gardées sans demande expresse
        self.assertEqual(self.machine.fichier(R.IDENTIFIANTS).read_text(encoding='utf-8'), ident)
        self.assertFalse(any(c[:3] in (['docker', 'image', 'rm'], ['docker', 'volume', 'rm']) for c in self.machine.commandes))
        self.assertEqual((self.etat()['service'], self.etat()['donnees_gardees']), ('absent', True))
        self.installer()                                                           # réinstallation : identifiants et données repris
        self.assertEqual(len(self.machine.credentials_lus), 1)
        self.assertEqual(self.machine.fichier(R.IDENTIFIANTS).read_text(encoding='utf-8'), ident)
        r = self.demander(action='desinstaller', supprimer_donnees=True)
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertNotIn(R.VOLUME, self.machine.volumes)
        self.assertFalse(self.machine.fichier(R.IDENTIFIANTS).exists())
        self.assertTrue(any(c[:3] == ['docker', 'image', 'rm'] for c in self.machine.commandes))

    def test_DAS5_empreinte_recue_ecoute_publique_docker_absent_instance_muette_cle_refusee(self):
        self.machine.empreinte_recue = 'b' * 64
        self.demander(action='preparer')
        empreinte = self.etat()['recapitulatif']['empreinte']
        r = self.demander(action='installer', empreinte=empreinte)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'empreinte_image_differente'))
        self.assertFalse(self.machine.fichier(R.UNITE).exists())
        self.machine.empreinte_recue = None
        self.machine.ecoute_publique = True
        r = self.demander(action='installer', empreinte=empreinte)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'ecoute_non_locale'))
        self.assertEqual(self.machine.unites[R.NOM_UNITE], 'inactive')            # arrêté par sécurité
        self.machine.ecoute_publique = False
        self.machine.faux.pret = False
        with patch.object(R, 'DELAI_SANTE', -1):
            r = self.demander(action='installer', empreinte=empreinte)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'docassemble_ne_repond_pas'))
        self.assertEqual(self.machine.unites[R.NOM_UNITE], 'inactive')            # rien ne reste démarré à moitié
        self.machine.faux.pret = True
        self.machine.faux.refuser_creation = True
        r = self.demander(action='installer', empreinte=empreinte)
        self.assertEqual((r['etat'], r['motif']), ('echec', 'creation_cle_echouee'))
        self.assertIsNone(self.livraison())
        self.assertEqual((self.etat()['installe'], self.etat()['service']), (True, 'actif'))   # instance gardée ; la clé se recrée à part
        self.machine.faux.refuser_creation = False
        self.assertEqual(self.demander(action='creer_cle')['etat'], 'reussie')
        self.assertIsNotNone(self.livraison())
        self.machine.sans_docker = True
        self.assertEqual(self.demander(action='preparer')['motif'], 'docker_absent')
        (self.dossier / 'annulation').write_text('', encoding='utf-8')
        self.machine.sans_docker = False
        r = self.demander(action='preparer')
        self.assertEqual((r['etat'], r['motif']), ('annulee', 'operation_annulee'))

    def test_DAS6_pilotage_installe_par_la_mise_a_jour(self):
        systemd = self.tmp / 'systemd'
        systemd.mkdir()
        appels = []
        out = R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'docassemble-serveur',
                                   executer=appels.append, sortie=lambda *_: None)
        self.assertEqual(sorted(p.name for p in systemd.iterdir()), sorted(R.UNITES_DEMANDE))
        self.assertTrue((self.tmp / 'lanceurs' / 'configure-docassemble-serveur.py').is_file())
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-docassemble-demande.path'], appels)
        self.assertEqual(len(out['ecrits']), 3)
        texte = (systemd / 'axiorhub-docassemble-demande.service').read_text(encoding='utf-8')
        self.assertIn('/usr/local/lib/axiorhub-mail-agent/configure-docassemble-serveur.py --appliquer-demande', texte)
        self.assertIn('PathExists=/var/lib/axiorhub-mail-agent/docassemble-serveur/demande.json', (systemd / 'axiorhub-docassemble-demande.path').read_text(encoding='utf-8'))
        self.assertEqual(R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'docassemble-serveur',
                                              executer=appels.append, sortie=lambda *_: None)['ecrits'], [])   # relancer : aucun doublon
        prerm = (ROOT / 'deploy' / 'debian' / 'prerm').read_text(encoding='utf-8')
        self.assertIn('axiorhub-docassemble-demande.path', prerm)
        self.assertIn('axiorhub-docassemble.service', prerm)


# ------------------------------------------------------------------------------------------------ interface (Paramètres › Connexions)
class Interface(Garde):
    def setUp(self):
        self.f = test_agent.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        DA.ensure_schema(self.desk)
        self.desk.c['docassemble56121_installation'] = 'paquet'
        S.dossier(self.desk).mkdir(parents=True, exist_ok=True)
        self.garder()
        self.faux = FD.FauxDocassemble()
        self.addCleanup(self.faux.arreter)
        self.machine = FD.FausseMachine(Path(self.desk.c['state_dir']).parent / 'machine-da121', faux=self.faux)
        p = patch.object(R, 'PORT_DEBUT', self.faux.port)          # l'instance simulée écoute là où le faux Docassemble répond
        p.start()
        self.addCleanup(p.stop)

    def lanceur(self):
        """Joue ``axiorhub-docassemble-demande.path`` : la demande déposée par l'interface est traitée sur la machine simulée."""
        return R.appliquer_demande(S.dossier(self.desk), self.machine.systeme(), verrou_chemin=str(Path(self.desk.c['state_dir']) / 'sans' / 'v'))

    def api(self, route, data):
        r = web5632._da121_api(self.desk, route, data, ADMIN)
        self.assertIn(('Cache-Control', 'private, no-store'), r['headers'])
        return r['status'], json.loads(r['body'])

    def installer(self):
        self.assertEqual(self.api('admin/docassemble_serveur/demander', {'action': 'preparer'})[0], '200 OK')
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE, 'compris': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')

    def test_DAI1_DA1_bouton_vers_la_fiche_et_texte_corrige(self):
        html = DA.section_html(self.desk, '/p', ADMIN, 'administrateur')
        self.assertNotIn('ci-dessus', html)
        self.assertIn('réglez la fiche « Docassemble » (Paramètres › Connexions API, famille « Questionnaires »)', html)
        self.assertIn('id="da121-regler-fiche" href="/p/parametres?rubrique=connexions&amp;famille=questionnaires#cx52-docassemble"', html)
        self.assertIn('Régler la connexion Docassemble', html)
        fiche = CX.settings_html(self.desk, '/p', ADMIN, 'administrateur', {'famille': 'questionnaires'})
        self.assertIn('id="cx52-docassemble"', fiche)                              # l'ancre visée existe dans la famille visée
        self.assertNotIn('AxiorHub n’installe pas Docassemble', html + fiche)
        self.assertIn('Docassemble sur ce serveur (installation facultative)', html)
        self.assertNotIn('da121-serveur', DA.section_html(self.desk, '/p', 'avocate@example.test', 'avocat'))   # installation : administrateur seulement

    def test_DAI2_poste_conteneur_pilotage_non_installe(self):
        self.desk.c['docassemble56121_installation'] = 'poste'
        html = S.section_html(self.desk, '/p')
        self.assertIn('Sur un poste Windows ou macOS, l’installation de Docassemble n’est pas proposée', html)
        self.assertIn('Le formulaire natif d’AxiorHub suffit', html)
        self.assertNotIn('<button', html)
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'preparer'})
        self.assertEqual((status, d['error']), ('400 Bad Request', 'installation_poste'))
        self.desk.c['docassemble56121_installation'] = 'conteneur'
        self.assertIn(S.MESSAGES['installation_conteneur'], S.section_html(self.desk, '/p'))
        self.desk.c['docassemble56121_installation'] = 'paquet'
        shutil.rmtree(S.dossier(self.desk))
        self.assertIn(S.MESSAGES['pilotage_non_installe'], S.section_html(self.desk, '/p'))
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'preparer'})
        self.assertEqual((status, d['message']), ('400 Bad Request', S.MESSAGES['pilotage_non_installe']))

    def test_DAI3_informe_avant_puis_installe_relie_et_active_par_geste(self):
        html = S.section_html(self.desk, '/p')
        avant_bouton = html.split('<button', 1)[0]
        for morceau in ('Facultatif.', 'Le formulaire natif d’AxiorHub (questionnaire de mission) suffit sans Docassemble', 'questionnaires longs à embranchements',
                        'entretiens guidés avec le client', 'amd64 : 4,3 Go', 'arm64 : 4,1 Go', 'environ 4 Go (documentation officielle)',
                        'environ 10 Go de disque', 'au moins 40 Go de disque et 20 Go toujours libres', 'au moins 4 Go recommandés', 'Licence : MIT'):
            self.assertIn(morceau, avant_bouton)                                   # informé AVANT tout bouton
        self.assertNotIn('da121-installer', html)
        self.assertEqual(self.machine.commandes, [])                               # rien n'est lancé avant un clic
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'preparer', 'commande': 'rm -rf /'})
        self.assertEqual(status, '200 OK', d)
        demande = json.loads((S.dossier(self.desk) / 'demande.json').read_text(encoding='utf-8'))
        self.assertNotIn('commande', demande)
        self.assertEqual(self.api('admin/docassemble_serveur/demander', {'action': 'demarrer'})[1]['error'], 'demande_en_cours')
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        html = S.section_html(self.desk, '/p')
        for morceau in ('Récapitulatif (rien n’a encore été installé)', 'sha256:' + R.EMPREINTE_IMAGE, '4,3 Go (architecture amd64', 'Espace disque libre (mesuré)',
                        '50,0 Go', 'Mémoire du serveur (mesurée)', '8,6 Go', 'http://127.0.0.1:%d (boucle locale seulement' % self.faux.port, 'Licence',
                        'J’ai pris connaissance de la taille et des ressources demandées'):
            self.assertIn(morceau, html)
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE})
        self.assertEqual((status, d['error']), ('400 Bad Request', 'lecture_requise'))
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': '1' * 64, 'compris': True})
        self.assertEqual((status, d['error']), ('409 Conflict', 'recapitulatif_perime'))
        self.assertFalse((S.dossier(self.desk) / 'demande.json').exists())
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE, 'compris': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        fiche = dp._fiche(self.desk.c['state_dir'], 'docker_hub')
        self.assertEqual((fiche['hote'], fiche['admis']), ('registry-1.docker.io', 0))
        self.assertTrue(S.livraison_presente(self.desk))
        html = S.section_html(self.desk, '/p')
        for morceau in ('En marche', 'Une clé API dédiée à AxiorHub attend d’être reliée.', 'Relier AxiorHub à cette instance', 'Désinstaller',
                        'Je confirme la désinstallation', 'Dernière opération : Installer — réussie'):
            self.assertIn(morceau, html)
        cle = self.faux.creees[0]['cle']
        self.assertNotIn(cle, html)
        # « Relier » : fiche renseignée, clé au coffre (jamais dans les paramètres), fichier de remise effacé, test réel sur le faux local
        status, d = self.api('admin/docassemble_serveur/relier', {})
        self.assertEqual(status, '200 OK', d)
        self.assertIn('Fiche « Docassemble » renseignée : http://127.0.0.1:%d' % self.faux.port, d['message'])
        self.assertIn('Test réussi', d['message'])
        self.assertNotIn(cle, json.dumps(d))
        self.assertFalse(S.livraison_presente(self.desk))
        row = DA.connexion(self.desk)
        self.assertEqual(json.loads(row['params_json'])['base_url'], 'http://127.0.0.1:%d' % self.faux.port)
        self.assertNotIn(cle, row['params_json'] + row['secrets_json'] + row['identity_json'])
        self.assertEqual([q['cle'] for q in self.faux.requetes if q['chemin'] == '/api/user'], [cle])   # clé en en-tête, celle créée pour AxiorHub
        self.assertTrue(DA.configure(self.desk, 'questionnaire.read'))
        self.assertFalse(DA.configure(self.desk))                                  # questionnaires : pas activés sans geste
        status, d = self.api('admin/docassemble_serveur/relier', {'activer': True})
        self.assertEqual(status, '200 OK', d)
        self.assertTrue(DA.configure(self.desk))
        self.assertIn('Les questionnaires sont activés pour les dossiers.', d['message'])
        status, d = self.api('admin/docassemble_serveur/identifiants', {})
        self.assertEqual(status, '200 OK', d)
        mot_de_passe = json.loads(self.machine.fichier(R.IDENTIFIANTS).read_text(encoding='utf-8'))['mot_de_passe']
        self.assertIn(mot_de_passe, d['message'])
        self.assertNotIn(mot_de_passe, S.section_html(self.desk, '/p') + DA.section_html(self.desk, '/p', ADMIN, 'administrateur'))

    def test_DAI4_mode_local_strict_et_recapitulatif_exige(self):
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE, 'compris': True})
        self.assertEqual(d['error'], 'recapitulatif_requis')
        self.api('admin/docassemble_serveur/demander', {'action': 'preparer'})
        self.lanceur()
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': (self.desk.settings(dp.KEY, {}) or {}).get('revision', 0)}, ADMIN)
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE, 'compris': True})
        self.assertEqual((d['error'], d['message']), ('telechargement_local_strict', S.MESSAGES['telechargement_local_strict']))
        self.assertFalse((S.dossier(self.desk) / 'demande.json').exists())
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))

    def test_DAI5_fiche_d_une_autre_instance_et_cle_a_creer(self):
        vue = CX.save(self.desk, ADMIN, 'administrateur', {'provider': DA.PROVIDER, 'portee': 'cabinet', 'base_url': 'https://questionnaires.example.test',
                                                           'api_key': 'cle-fictive-autre-instance-0001'})
        self.installer()
        status, d = self.api('admin/docassemble_serveur/relier', {})
        self.assertEqual((status, d['error']), ('409 Conflict', 'fiche_autre_instance'))
        self.assertEqual(json.loads(DA.connexion(self.desk)['params_json'])['base_url'], 'https://questionnaires.example.test')   # rien changé
        status, d = self.api('admin/docassemble_serveur/relier', {'remplacer': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(DA.connexion(self.desk)['id'], vue['id'])
        self.assertIn('Test réussi', d['message'])
        status, d = self.api('admin/docassemble_serveur/relier', {})                # même instance, clé déjà au coffre : nouveau test
        self.assertEqual(status, '200 OK', d)
        # clé jamais livrée : « Créer une clé API pour AxiorHub » d'abord
        CX.save(self.desk, ADMIN, 'administrateur', {'provider': DA.PROVIDER, 'id': vue['id'], 'base_url': 'https://questionnaires.example.test'})
        status, d = self.api('admin/docassemble_serveur/relier', {'remplacer': True})
        self.assertEqual(d['error'], 'cle_a_creer')
        self.api('admin/docassemble_serveur/demander', {'action': 'creer_cle'})
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        self.assertEqual(self.api('admin/docassemble_serveur/relier', {'remplacer': True})[0], '200 OK')

    def test_DAI6_desinstallation_confirmee_puis_capacite_retiree_au_geste_suivant(self):
        self.installer()
        self.api('admin/docassemble_serveur/relier', {'activer': True})
        self.assertTrue(DA.configure(self.desk))
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'desinstaller'})
        self.assertEqual(d['error'], 'confirmation_requise')
        status, d = self.api('admin/docassemble_serveur/demander', {'action': 'desinstaller', 'confirmer': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        self.assertIn(R.VOLUME, self.machine.volumes)                              # données gardées
        S.section_html(self.desk, '/p')                                             # aucune écriture pendant une lecture
        self.assertTrue(DA.capacite_active(DA.connexion(self.desk), 'questionnaire.session'))
        html = S.section_html(self.desk, '/p')
        self.assertIn('gardées (volume Docker %s)' % R.VOLUME, html)
        status, d = self.api('admin/docassemble_serveur/etat', {})
        self.assertEqual(status, '200 OK')
        self.assertIn('Désinstaller, réussie', d['message'])
        self.assertFalse(DA.capacite_active(DA.connexion(self.desk), 'questionnaire.session'))
        self.assertIsNotNone(DA.connexion(self.desk))                              # la fiche reste (aucune suppression)

    def test_DAI7_messages_lisibles(self):
        for code in R.REFUS_DEMANDE + ('docker_absent', 'disque_insuffisant', 'empreinte_image_differente', 'ecoute_non_locale', 'operation_annulee',
                                       'code_modifiable_par_un_autre_compte', 'creation_cle_echouee', 'cle_amorce_refusee', 'docassemble_ne_repond_pas',
                                       'architecture_non_prise_en_charge', 'identifiants_absents', 'secret_invalide'):
            self.assertIn(code, S.MESSAGES)
        status, d = self.api('admin/docassemble_serveur/inconnue', {})
        self.assertEqual((status, d['message']), ('400 Bad Request', 'Action inconnue.'))
        status, d = self.api('admin/docassemble_serveur/identifiants', {})
        self.assertEqual(d['message'], S.MESSAGES['identifiants_absents'])


if __name__ == '__main__':
    unittest.main()

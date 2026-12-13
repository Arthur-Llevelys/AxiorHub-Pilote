"""5.6.121, lot SX (§ 8) : SearXNG installé en quelques clics sur le serveur installé par paquet.

Lanceur root ``configure-searxng-serveur.py`` exercé sur une machine SIMULÉE (racine de fichiers temporaire, faux ``systemctl``, faux
``docker``, faux ``ss``, sonde locale simulée) : rien n'est téléchargé ni installé, aucun service réel n'est contacté (toute résolution de nom
hors de la boucle locale lève une erreur ; ``subprocess.run`` réel interdit). Interface (``searxng_serveur56121``) : dépôt d'une demande de la
liste fermée, récapitulatif exigé, mode local strict, « Relier » (adresse renseignée, registre, test sur un faux SearXNG), désactivation après
désinstallation, écran sur poste et en conteneur."""
import json
import os
from pathlib import Path
import shutil
import socket
import tempfile
import unittest
from unittest.mock import patch

import faux_searxng56121 as FS
import test_v56106_searxng as ts
from agent import data_policy5689 as dp, searxng56106 as sx, searxng_serveur56121 as S, web5632

R = S.racine()
ROOT = Path(__file__).resolve().parents[1]
ADMIN = ts.ADMIN
_VRAI_GETADDRINFO = socket.getaddrinfo


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _VRAI_GETADDRINFO(host, *a, **k)


class Garde(unittest.TestCase):
    def garder(self):
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local), patch.object(R, 'disque_libre', return_value=50 * 1024 ** 3),
                  patch('subprocess.run', side_effect=AssertionError('aucune commande réelle dans les essais'))):
            p.start()
            self.addCleanup(p.stop)


# ------------------------------------------------------------------------------------------------ lanceur root (machine simulée)
class Lanceur(Garde):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix='sx121-'))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.machine = FS.FausseMachine(self.tmp / 'racine')
        self.dossier = self.tmp / 'demandes'
        self.dossier.mkdir()
        self.garder()

    def demander(self, **data):
        (self.dossier / 'demande.json').write_text(json.dumps(data), encoding='utf-8')
        return R.appliquer_demande(self.dossier, self.machine.systeme(), verrou_chemin=str(self.tmp / 'sans' / 'verrou'))

    def etat(self):
        return json.loads((self.dossier / 'etat.json').read_text(encoding='utf-8'))

    def fichier(self, p):
        return self.machine.racine / str(p).lstrip('/')

    def installer(self, moteurs=None):
        self.assertEqual(self.demander(action='preparer', **({'moteurs': moteurs} if moteurs else {}))['etat'], 'reussie')
        r = self.demander(action='installer', empreinte=self.etat()['recapitulatif']['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        return r

    def test_SXS1_liste_fermee_et_version_figee(self):
        self.assertEqual(R.valider_demande({'action': 'preparer', 'image': 'autre:latest', 'commande': 'sh'}), {'action': 'preparer', 'id': '', 'par': ''})
        for data, code in (({'action': 'executer'}, 'action_inconnue'), ({'action': 'installer'}, 'parametre_manquant'),
                           ({'action': 'installer', 'empreinte': 'ABC'}, 'valeur_invalide'), ({'action': 'regler', 'moteurs': ['google-faux']}, 'valeur_invalide'),
                           ({'action': 'regler', 'moteurs': []}, 'valeur_invalide'), ({'action': 'desinstaller', 'supprimer_donnees': 'oui'}, 'valeur_invalide'),
                           ('texte', 'demande_refusee')):
            with self.assertRaises(R.Refus) as ctx:
                R.valider_demande(data)
            self.assertEqual(str(ctx.exception), code)
        self.assertRegex(R.EMPREINTE_IMAGE, r'^[0-9a-f]{64}$')
        self.assertRegex(R.VERSION_SEARXNG, r'^\d{4}\.\d{1,2}\.\d{1,2}-[0-9a-f]{7,12}$')
        self.assertTrue(R.VERSION_SEARXNG.endswith(R.REVISION))
        self.assertEqual(R.reference_image(), 'docker.io/searxng/searxng:%s@sha256:%s' % (R.VERSION_SEARXNG, R.EMPREINTE_IMAGE))

    def test_SXS2_recapitulatif_sans_rien_installer_puis_installation(self):
        r = self.demander(action='preparer', moteurs=['wikidata', 'wikipedia', 'qwant'])
        self.assertEqual(r['etat'], 'reussie', r)
        recap = self.etat()['recapitulatif']
        self.assertEqual((recap['version'], recap['revision'], recap['empreinte']), (R.VERSION_SEARXNG, R.REVISION, R.EMPREINTE_IMAGE))
        self.assertEqual(recap['port'], 8741)                                       # 8740 déjà pris
        self.assertEqual(recap['moteurs'], ['wikipedia', 'wikidata', 'qwant'])
        self.assertEqual(recap['moteurs_pages'], ['qwant'])
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))   # rien téléchargé au récapitulatif
        self.assertFalse(self.fichier(R.UNITE).exists())
        r = self.demander(action='installer', empreinte='0' * 64)                  # autre empreinte : rien n'est installé
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'empreinte_differente_du_recapitulatif'))
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))
        r = self.demander(action='installer', empreinte=recap['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertIn(['docker', 'pull', R.reference_image()], self.machine.commandes)
        unite = self.fichier(R.UNITE).read_text(encoding='utf-8')
        for morceau in ('--publish 127.0.0.1:8741:8080', '--log-driver none', '--pull never', '--cap-drop ALL', 'no-new-privileges:true',
                        '@sha256:' + R.EMPREINTE_IMAGE, 'EnvironmentFile=' + str(R.ENV), '--env SEARXNG_SECRET '):
            self.assertIn(morceau, unite)
        self.assertNotIn('0.0.0.0', unite)
        reglages = self.fichier(R.FICHIER_REGLAGES).read_text(encoding='utf-8')
        for morceau in ('keep_only:\n      - wikipedia\n      - wikidata\n      - qwant\n', '    - json\n', 'enable_metrics: false', 'debug: false',
                        'limiter: false', 'query_in_title: false', 'ban_time_on_fail'):
            self.assertIn(morceau, reglages)
        env = self.fichier(R.ENV)
        secret = env.read_text(encoding='utf-8').split('SEARXNG_SECRET=')[1].strip()
        self.assertRegex(secret, r'^[0-9a-f]{64}$')
        if os.name != 'nt':
            self.assertEqual(env.stat().st_mode & 0o777, 0o600)
        etat = self.etat()
        self.assertEqual((etat['installe'], etat['service'], etat['adresse']), (True, 'actif', 'http://127.0.0.1:8741'))
        for texte in (json.dumps(etat), json.dumps(r), reglages, unite):
            self.assertNotIn(secret, texte)

    def test_SXS3_entretien_moteurs_arret_mise_a_jour_desinstallation(self):
        self.installer()
        self.assertEqual(self.demander(action='regler', moteurs=['wikipedia', 'mojeek'])['etat'], 'reussie')
        self.assertIn('      - mojeek\n', self.fichier(R.FICHIER_REGLAGES).read_text(encoding='utf-8'))
        self.assertIn(['systemctl', 'restart', R.NOM_UNITE], self.machine.commandes)
        self.assertEqual(self.etat()['moteurs'], ['wikipedia', 'mojeek'])
        self.assertEqual(self.demander(action='arreter')['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'arrete')
        self.assertEqual(self.demander(action='demarrer')['etat'], 'reussie')
        self.assertEqual(self.etat()['service'], 'actif')
        ancienne, version_avant = R.reference_image(), R.VERSION_SEARXNG
        with patch.object(R, 'VERSION_SEARXNG', '2027.1.5-abcdef123'), patch.object(R, 'REVISION', 'abcdef123'), patch.object(R, 'EMPREINTE_IMAGE', 'a' * 64):
            self.assertEqual(self.demander(action='preparer')['etat'], 'reussie')
            self.assertTrue(self.etat()['recapitulatif']['mise_a_jour'])
            r = self.demander(action='mettre_a_jour', empreinte='a' * 64)
            self.assertEqual(r['etat'], 'reussie', r)
            self.assertIn('2027.1.5-abcdef123@sha256:' + 'a' * 64, self.fichier(R.UNITE).read_text(encoding='utf-8'))
            self.assertEqual(self.etat()['version_precedente'], version_avant)
        self.assertIn(ancienne, self.machine.images)                              # ancienne image gardée
        r = self.demander(action='desinstaller')
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertFalse(self.fichier(R.UNITE).exists())
        self.assertTrue(self.fichier(R.FICHIER_REGLAGES).exists() and self.fichier(R.ENV).exists())   # gardés sans demande expresse
        self.assertFalse(any(c[:3] == ['docker', 'image', 'rm'] for c in self.machine.commandes))
        self.assertEqual(self.etat()['service'], 'absent')
        self.installer()
        r = self.demander(action='desinstaller', supprimer_donnees=True)
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertFalse(self.fichier(R.FICHIER_REGLAGES).exists() or self.fichier(R.ENV).exists())
        self.assertTrue(any(c[:3] == ['docker', 'image', 'rm'] for c in self.machine.commandes))

    def test_SXS4_empreinte_recue_differente_ecoute_publique_docker_absent(self):
        self.machine.empreinte_recue = 'b' * 64
        self.demander(action='preparer')
        r = self.demander(action='installer', empreinte=self.etat()['recapitulatif']['empreinte'])
        self.assertEqual((r['etat'], r['motif']), ('echec', 'empreinte_image_differente'))
        self.assertFalse(self.fichier(R.UNITE).exists())
        self.machine.empreinte_recue = None
        self.machine.ecoute_publique = True
        r = self.demander(action='installer', empreinte=self.etat()['recapitulatif']['empreinte'])
        self.assertEqual((r['etat'], r['motif']), ('echec', 'ecoute_non_locale'))
        self.assertEqual(self.machine.unites[R.NOM_UNITE], 'inactive')            # arrêté par sécurité
        self.machine.sans_docker = True
        self.assertEqual(self.demander(action='preparer')['motif'], 'docker_absent')

    def test_SXS4_annulation_entre_deux_etapes(self):
        (self.dossier / 'annulation').write_text('', encoding='utf-8')
        r = self.demander(action='preparer')
        self.assertEqual((r['etat'], r['motif']), ('annulee', 'operation_annulee'))
        self.assertFalse((self.dossier / 'annulation').exists())

    def test_SXS5_pilotage_installe_par_la_mise_a_jour(self):
        systemd = self.tmp / 'systemd'
        systemd.mkdir()
        appels = []
        out = R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'searxng-serveur',
                                   executer=appels.append, sortie=lambda *_: None)
        self.assertEqual(sorted(p.name for p in systemd.iterdir()), sorted(R.UNITES_DEMANDE))
        self.assertTrue((self.tmp / 'lanceurs' / 'configure-searxng-serveur.py').is_file())
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-searxng-demande.path'], appels)
        self.assertEqual(len(out['ecrits']), 3)
        texte = (systemd / 'axiorhub-searxng-demande.service').read_text(encoding='utf-8')
        self.assertIn('/usr/local/lib/axiorhub-mail-agent/configure-searxng-serveur.py --appliquer-demande', texte)
        self.assertEqual(R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'searxng-serveur',
                                              executer=appels.append, sortie=lambda *_: None)['ecrits'], [])   # relancer : aucun doublon
        self.assertIn('axiorhub-searxng-demande.path', (ROOT / 'deploy' / 'debian' / 'prerm').read_text(encoding='utf-8'))


# ------------------------------------------------------------------------------------------------ interface (Paramètres)
class Interface(ts.Base):
    def setUp(self):
        super().setUp()
        self.desk.c['searxng56121_installation'] = 'paquet'
        S.dossier(self.desk).mkdir(parents=True, exist_ok=True)
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local), patch('subprocess.run', side_effect=AssertionError('aucune commande réelle'))):
            p.start()
            self.addCleanup(p.stop)
        self.machine = FS.FausseMachine(Path(self.desk.c['state_dir']).parent / 'machine-sx121')
        p = patch.object(R, 'disque_libre', return_value=50 * 1024 ** 3)
        p.start()
        self.addCleanup(p.stop)

    def lanceur(self):
        """Joue ``axiorhub-searxng-demande.path`` : la demande déposée par l'interface est traitée sur la machine simulée."""
        return R.appliquer_demande(S.dossier(self.desk), self.machine.systeme(), verrou_chemin=str(Path(self.desk.c['state_dir']) / 'sans' / 'v'))

    def api(self, route, data):
        r = web5632._sx121_api(self.desk, route, data, ADMIN[0])
        return r['status'], json.loads(r['body'])

    def test_SXI1_ecran_poste_conteneur_pilotage(self):
        self.desk.c['searxng56121_installation'] = 'poste'
        html = S.section_html(self.desk)
        self.assertIn('Sur un poste Windows ou macOS, SearXNG n’est pas installé', html)
        self.assertNotIn('<button', html)
        self.desk.c['searxng56121_installation'] = 'conteneur'
        self.assertIn(S.MESSAGES['installation_conteneur'], S.section_html(self.desk))
        self.desk.c['searxng56121_installation'] = 'paquet'
        shutil.rmtree(S.dossier(self.desk))
        self.assertIn(S.MESSAGES['pilotage_non_installe'], S.section_html(self.desk))
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'preparer'})
        self.assertEqual((status, d['error'], d['message']), ('400 Bad Request', 'pilotage_non_installe', S.MESSAGES['pilotage_non_installe']))

    def test_SXI2_parcours_complet_par_les_boutons(self):
        html = S.section_html(self.desk)
        self.assertIn('Préparer l’installation', html)
        self.assertNotIn('sx121-installer', html)
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'preparer', 'moteurs': ['wikipedia', 'wikidata'], 'commande': 'rm -rf /'})
        self.assertEqual(status, '200 OK', d)
        demande = json.loads((S.dossier(self.desk) / 'demande.json').read_text(encoding='utf-8'))
        self.assertEqual((demande['action'], demande['moteurs']), ('preparer', ['wikipedia', 'wikidata']))
        self.assertNotIn('commande', demande)
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'demarrer'})
        self.assertEqual((status, d['error']), ('409 Conflict', 'demande_en_cours'))
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        html = S.section_html(self.desk)
        for morceau in ('Récapitulatif (rien n’a encore été installé)', R.VERSION_SEARXNG, 'sha256:' + R.EMPREINTE_IMAGE, 'http://127.0.0.1:8741', 'Installer'):
            self.assertIn(morceau, html)
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'installer', 'empreinte': '1' * 64, 'moteurs': 'wikipedia,wikidata'})
        self.assertEqual((status, d['error']), ('409 Conflict', 'recapitulatif_perime'))
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE, 'moteurs': 'wikipedia,wikidata'})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        fiche = dp._fiche(self.desk.c['state_dir'], 'docker_hub')
        self.assertEqual((fiche['hote'], fiche['admis']), ('registry-1.docker.io', 0))
        html = S.section_html(self.desk)
        for morceau in ('En marche', 'Relier AxiorHub à cette instance', 'Changer les moteurs', 'Désinstaller', 'Je confirme la désinstallation',
                        'Dernière opération : Installer — réussie'):
            self.assertIn(morceau, html)
        # « Relier » : adresse renseignée, registre « auto-hébergé » admis, test neutre sur un faux SearXNG ; activation laissée à l'administrateur
        fake = self.searx(ts.FakeSearx([ts.sx_row('https://actualite.example.test/a')]))
        status, d = self.api('admin/searxng_serveur/relier', {})
        self.assertEqual(status, '200 OK', d)
        self.assertIn('Adresse renseignée : http://127.0.0.1:8741', d['message'])
        self.assertIn('SearXNG répond : 1 résultat(s)', d['message'])
        self.assertEqual((sx.reglages(self.desk)['url'], sx.reglages(self.desk)['enabled']), ('http://127.0.0.1:8741', False))
        self.assertEqual((sx.fiche_registre(self.desk)['nature'], sx.fiche_registre(self.desk)['admis']), ('auto_heberge', True))
        self.assertTrue(fake.urls[0].startswith('http://127.0.0.1:8741/search?q=test&format=json'))
        status, d = self.api('admin/searxng_serveur/relier', {'activer': True})
        self.assertTrue(sx.reglages(self.desk)['enabled'])
        # désinstaller : case de confirmation exigée ; ensuite l'adresse renseignée automatiquement est désactivée au geste suivant
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'desinstaller'})
        self.assertEqual(d['error'], 'confirmation_requise')
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'desinstaller', 'confirmer': True})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.lanceur()['etat'], 'reussie')
        self.assertTrue(sx.reglages(self.desk)['enabled'])                       # aucune écriture pendant une lecture
        S.section_html(self.desk)
        self.assertTrue(sx.reglages(self.desk)['enabled'])
        status, d = self.api('admin/searxng_serveur/etat', {})
        self.assertEqual(status, '200 OK')
        self.assertIn('Désinstaller, réussie', d['message'])
        self.assertFalse(sx.reglages(self.desk)['enabled'])

    def test_SXI3_installation_refusee_en_mode_local_strict_et_sans_recapitulatif(self):
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE})
        self.assertEqual(d['error'], 'recapitulatif_requis')
        self.api('admin/searxng_serveur/demander', {'action': 'preparer'})
        self.lanceur()
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': (self.desk.settings(dp.KEY, {}) or {}).get('revision', 0)}, ADMIN[0])
        status, d = self.api('admin/searxng_serveur/demander', {'action': 'installer', 'empreinte': R.EMPREINTE_IMAGE})
        self.assertEqual((d['error'], d['message']), ('telechargement_local_strict', S.MESSAGES['telechargement_local_strict']))
        self.assertFalse((S.dossier(self.desk) / 'demande.json').exists())
        self.assertFalse(any(c[:2] == ['docker', 'pull'] for c in self.machine.commandes))

    def test_SXI4_section_dans_la_page_recherche_et_messages_lisibles(self):
        html = S.section_html(self.desk)
        self.assertIn('SearXNG sur ce serveur (installation en quelques clics)', html)
        for code in ('docker_absent', 'empreinte_image_differente', 'ecoute_non_locale', 'operation_annulee', 'code_modifiable_par_un_autre_compte'):
            self.assertNotEqual(S.message(code), code.replace('_', ' '))
        for code in R.REFUS_DEMANDE:
            self.assertIn(code, S.MESSAGES)


if __name__ == '__main__':
    unittest.main()

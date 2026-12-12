"""5.6.120 (lot FO) : carte « Accueil téléphonique » (``agent/telephonie56120.py``), installation du pont et de Fonoster
(``agent/fonoster_serveur56120.py``, lanceur root ``configure-fonoster-serveur.py`` sous faux systemd) et noyau du pont
(``deploy/fonoster/pont/pont_axiorhub.py``).

Données fictives (example.test, numéros de la tranche fictive +33 1 00 00 00 xx, identifiants manifestement fictifs) ; aucun service
réel contacté : toute résolution de nom hors de la boucle locale lève une erreur, le HTTP sortant d'AxiorHub est interdit, le pont parle
à AxiorHub en mémoire (``fonoster56119.webhook``), le lanceur root tourne sur une machine simulée (faux ``systemctl``, faux ``docker``,
fausse archive) et n'est jamais exécuté en root.
"""
import importlib.util
import io
import json
import logging
import os
from pathlib import Path
import re
import socket
import tarfile
import time
import unittest
from unittest.mock import patch

from agent import config567, fonoster56119 as F, fonoster_serveur56120 as S, telephonie56120 as T, vault567
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

ROOT = Path(__file__).resolve().parents[1]
SIP_ID = 'identifiant-sip-fictif-fo'
SIP_MDP = 'motdepasse-sip-fictif-fo'
CSRF = 'csrf-fictif-fo'
ORIGINE = 'https://cabinet.example.test'
_vrai_getaddrinfo = socket.getaddrinfo


def _getaddrinfo_local(host, *a, **k):
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution interdite dans les essais : %s' % host)
    return _vrai_getaddrinfo(host, *a, **k)


def charger(nom, chemin):
    spec = importlib.util.spec_from_file_location(nom, str(chemin))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


R = charger('configure_fonoster_serveur_essai', ROOT / 'configure-fonoster-serveur.py')
P = charger('pont_axiorhub_essai', ROOT / 'deploy' / 'fonoster' / 'pont' / 'pont_axiorhub.py')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        self.env_cfg = {'axiorhub.config_path': str(self.config)}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        for p in (patch('socket.getaddrinfo', side_effect=_getaddrinfo_local),
                  patch('agent.common.HTTP.request', side_effect=AssertionError('réseau interdit'))):
            p.start()
            self.addCleanup(p.stop)
        F._VUS.clear()

    # ------------------------------------------------------------------ outils
    def cfg(self):
        return json.loads(self.config.read_text(encoding='utf-8'))

    def recharger(self):
        """Configuration relue comme le ferait la requête suivante du serveur."""
        self.desk.c['reception'] = self.cfg().get('reception') or {}

    def rev(self):
        return int(self.cfg().get('config_revision567', 0))

    def appeler(self, route, corps, role='administrateur'):
        brut = json.dumps(corps).encode('utf-8')
        env = dict(self.env_cfg, REQUEST_METHOD='POST', CONTENT_TYPE='application/json', CONTENT_LENGTH=str(len(brut)),
                   HTTP_ORIGIN=ORIGINE, HTTP_X_CSRF_TOKEN=CSRF, HTTP_X_AXIORHUB_ROLE=role, HTTP_X_AXIORHUB_USER='admin@example.test')
        env['wsgi.input'] = io.BytesIO(brut)
        rep = F.api(env, self.desk, {'origin': ORIGINE, 'csrf': CSRF}, '/p', 'm56119/fonoster/' + route, {}, 'POST')
        return rep['status'], json.loads(rep['body'])

    def carte(self, role='administrateur', contexte='parametres'):
        return T.carte_html(self.desk, '/p', role, contexte, self.env_cfg)

    def journal(self):
        return ' '.join(str(r[0]) for r in self.desk.db.execute('SELECT data FROM audit'))


def bloc(html, pour):
    """Attributs d'ouverture des blocs ``data-t120-pour`` du moteur donné (pour savoir s'ils sont masqués)."""
    return re.findall(r'<(?:div|tr)[^>]*data-t120-pour="%s"[^>]*>' % pour, html)


# ====================================================================================================== carte
class Carte(Base):
    def test_etapes_et_visibilite_selon_le_moteur(self):
        html = self.carte()
        for morceau in ('id="telephonie56120"', '<h2>Accueil téléphonique</h2>', '1. Moteur téléphonique', 'data-t120-moteur="twilio"',
                        'data-t120-moteur="fonoster"', '2. Ligne SIP', '3. Jeton de liaison', 'Générer le jeton de liaison', '5. Vérifier',
                        'data-f119="etat"', 'data-f119="essai"', '6. Pont et Fonoster sur le serveur', F.TEXTE_ECRAN, 'Où trouver ces valeurs chez OVH',
                        '/p/static/v56119-fonoster.js'):
            self.assertIn(morceau, html)
        self.assertIn('aria-pressed="true">Twilio Voice', html)
        self.assertTrue(bloc(html, 'fonoster') and all(' hidden' in b for b in bloc(html, 'fonoster')))     # Twilio : Fonoster masqué
        self.assertTrue(bloc(html, 'twilio') and not any(' hidden' in b for b in bloc(html, 'twilio')))
        self.assertIn('data-t120="reception.twilio_callback_url"', html)
        status, d = self.appeler('moteur', {'revision': self.rev(), 'moteur': 'fonoster'})
        self.assertEqual(status, '200 OK', d)
        self.recharger()
        html = self.carte()
        self.assertIn('aria-pressed="true">Fonoster', html)
        self.assertTrue(all(' hidden' not in b for b in bloc(html, 'fonoster')))
        self.assertTrue(all(' hidden' in b for b in bloc(html, 'twilio')))
        self.assertIn('4. Voix et reconnaissance', html)

    def test_champs_sip_masques_et_secrets_jamais_reaffiches(self):
        html = self.carte()
        for cle in ('reception.sip_identifiant_file', 'reception.sip_mot_de_passe_file', 'reception.twilio_auth_token_file'):
            balise = re.search(r'<input[^>]*data-t120="%s"[^>]*>' % re.escape(cle), html).group(0)
            self.assertIn('type="password"', balise)
            self.assertIn('autocomplete="new-password"', balise)
            self.assertNotIn('value=', balise)
        self.assertNotIn('data-t120="reception.fonoster_jeton_file"', html)       # le jeton se génère, il ne se saisit pas
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {
            'reception.sip_domaine': 'sip.example.test', 'reception.sip_identifiant_file': SIP_ID, 'reception.sip_mot_de_passe_file': SIP_MDP}})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(d['secrets'], ['reception.sip_identifiant_file', 'reception.sip_mot_de_passe_file'])
        brut = self.config.read_text(encoding='utf-8')
        self.assertNotIn(SIP_MDP, brut)
        self.assertNotIn(SIP_ID, brut)
        rec = self.cfg()['reception']
        self.assertEqual(vault567.decrypt(rec['sip_mot_de_passe_file'], Path(rec['sip_mot_de_passe_file']).read_text(encoding='utf-8')), SIP_MDP)
        self.recharger()
        html = self.carte()
        for secret in (SIP_ID, SIP_MDP):
            self.assertNotIn(secret, html)
            self.assertNotIn(secret, self.journal())
            self.assertNotIn(secret, json.dumps(d))
        self.assertIn('Enregistré (jamais réaffiché).', html)
        # un champ secret vide conserve le secret
        avant = self.cfg()['reception']['sip_mot_de_passe_file']
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {'reception.sip_mot_de_passe_file': '', 'reception.sip_proxy': ''}})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(self.cfg()['reception']['sip_mot_de_passe_file'], avant)

    def test_valeurs_controlees_et_reglages_hors_carte_refuses(self):
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {'reception.sip_domaine': 'sip:sip.example.test:5060'}})
        self.assertEqual(status, '422 Unprocessable Entity')
        self.assertEqual(d['message'], F.MESSAGES['hote_sip_invalide'])
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {'reception.fonoster_jeton_file': 'a' * 64}})
        self.assertEqual((status, d['error']), ('422 Unprocessable Entity', 'reglage_inconnu'))
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {'mail.host': 'mail.example.test'}})
        self.assertEqual(d['error'], 'reglage_inconnu')
        status, d = self.appeler('enregistrer', {'revision': self.rev(), 'valeurs': {'reception.fonoster_adresse': 'http://fonoster.example.test:3000'}})
        self.assertEqual(d['message'], F.MESSAGES['adresse_fonoster_non_locale'])
        status, d = self.appeler('moteur', {'revision': self.rev() - 1, 'moteur': 'fonoster'})
        self.assertEqual(status, '409 Conflict')
        status, d = self.appeler('moteur', {'revision': self.rev(), 'moteur': 'asterisk'})
        self.assertEqual(d['message'], F.MESSAGES['moteur_reception_invalide'])

    def test_administrateur_seulement(self):
        self.assertIn('Réservé à l’administrateur', self.carte(role='avocat'))
        self.assertNotIn('data-t120=', self.carte(role='avocat'))
        status, d = self.appeler('jeton', {'revision': self.rev()}, role='avocat')
        self.assertEqual(status, '403 Forbidden')
        self.assertTrue(F.allowed('administrateur', 'POST', 'm56119/fonoster/jeton'))
        self.assertFalse(F.allowed('administrateur', 'GET', 'm56119/fonoster/jeton'))
        self.assertFalse(F.allowed('avocat', 'POST', 'm56119/fonoster/enregistrer'))
        self.assertNotIn('fonoster_jeton_file', json.dumps(self.cfg().get('reception') or {}))

    def test_aide_ovh_et_liens_officiels(self):
        html = self.carte()
        for morceau in ('« Web Cloud » › « Téléphonie »', '« Paramètres de ligne »', '« Informations SIP »', '« Domain / Registrar »',
                        '« Modifier le mot de passe »', 'ligne SIP sans téléphone', '« Ajouter une restriction IP »'):
            self.assertIn(morceau, html)
        for lien in (T.LIEN_OVH, T.LIEN_OVH_MDP, T.LIEN_OVH_IP):
            self.assertTrue(lien.startswith('https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/'))
            self.assertIn('href="%s" target="_blank" rel="noopener noreferrer"' % lien, html)


# ====================================================================================================== jeton de liaison
class Jeton(Base):
    def test_jeton_genere_range_au_coffre_jamais_affiche_ni_journalise(self):
        with self.assertLogs(level='DEBUG') as journaux:
            logging.getLogger('axiorhub').debug('début de l’essai')
            status, d = self.appeler('jeton', {'revision': self.rev()})
        self.assertEqual(status, '200 OK', d)
        self.assertEqual(d['jeton'], 'enregistré')
        chemin = self.cfg()['reception']['fonoster_jeton_file']
        self.assertTrue(Path(chemin).is_file())
        brut = Path(chemin).read_text(encoding='utf-8')
        self.assertTrue(brut.startswith(vault567.MAGIC))                      # chiffré au coffre
        jeton = vault567.decrypt(chemin, brut)
        self.assertRegex(jeton, r'^[0-9a-f]{64}$')
        self.assertNotIn(jeton, json.dumps(d))
        self.assertNotIn(jeton, self.config.read_text(encoding='utf-8'))
        self.assertNotIn(jeton, self.journal())
        self.assertNotIn(jeton, '\n'.join(journaux.output))
        self.recharger()
        html = self.carte()
        self.assertNotIn(jeton, html)
        self.assertIn('Jeton enregistré au coffre.', html)
        self.assertIn('Générer un nouveau jeton de liaison', html)
        # remplacer demande une confirmation expresse
        status, d = self.appeler('jeton', {'revision': self.rev()})
        self.assertEqual((status, d['error']), ('409 Conflict', 'jeton_deja_present'))
        status, d = self.appeler('jeton', {'revision': self.rev(), 'remplacer': True})
        self.assertEqual(status, '200 OK')
        self.assertTrue(d['remplace'])
        nouveau = self.cfg()['reception']['fonoster_jeton_file']
        self.assertNotEqual(vault567.decrypt(nouveau, Path(nouveau).read_text(encoding='utf-8')), jeton)

    def test_jeton_utilise_par_la_voie_signee(self):
        self.appeler('jeton', {'revision': self.rev()})
        self.recharger()
        chemin = self.desk.c['reception']['fonoster_jeton_file']
        jeton = vault567.decrypt(chemin, Path(chemin).read_text(encoding='utf-8'))
        self.assertEqual(F._secret(self.desk.c['reception'], 'fonoster_jeton_file'), jeton)

    def test_reference_du_jeton_deposee_pour_le_lanceur_sans_secret(self):
        S.dossier(self.desk).mkdir(parents=True)
        self.appeler('jeton', {'revision': self.rev()})
        ref = json.loads((S.dossier(self.desk) / 'jeton-coffre.json').read_text(encoding='utf-8'))
        self.assertEqual(set(ref), {'chemin'})
        self.assertEqual(ref['chemin'], self.cfg()['reception']['fonoster_jeton_file'])


# ====================================================================================================== Paramètres, guide, accueil
class Raccords(Base):
    def test_plus_de_champ_en_double_dans_la_section_repliee(self):
        from agent import web567
        pages = []
        html = web567.connections_page(self.desk, {'csrf': CSRF}, '/p', dict(self.env_cfg),
                                       shell=lambda titre, corps, *a, **k: pages.append(corps) or corps)
        for cle in T.CLES:
            self.assertNotIn('data-config567="%s"' % cle, html)
        self.assertIn('data-config567="reception.whatsapp_enabled"', html)        # WhatsApp reste dans son groupe
        self.assertIn('href="/p/parametres?rubrique=connexions#telephonie56120"', html)
        self.assertNotIn('ci-dessus', F.section_html(self.desk, '/p', 'administrateur'))

    def test_guide_etape_telephonie_choix_twilio_fonoster(self):
        from agent import guide5631
        html = guide5631._cartes_etape(self.desk, dict(self.env_cfg), '/p', 'telephonie', {'id': 'g'}, 'admin@example.test', True)
        self.assertIn('id="telephonie56120"', html)
        self.assertIn('data-contexte="guide"', html)
        self.assertIn('data-t120-moteur="fonoster"', html)
        self.assertIn('2. Ligne SIP', html)
        self.assertNotIn('data-t120="reception.twilio_callback_url"', html)    # champs Twilio : ceux du formulaire du guide
        self.assertEqual([f[1] for f in guide5631.FIELDS['telephonie']], ['reception.twilio_callback_url', 'reception.twilio_auth_token_file'])
        self.assertEqual(guide5631.REGLAGES['telephonie'], '/parametres?rubrique=connexions#telephonie56120')
        self.assertIn('Réservé à l’administrateur', guide5631._cartes_etape(self.desk, dict(self.env_cfg), '/p', 'telephonie', {'id': 'g'}, 'x', False))

    def test_page_accueil_administratif_section_reglages(self):
        from agent import web567
        with patch('agent.web440.shell', side_effect=lambda titre, corps, *a, **k: corps):
            # 5.6.120 (lot ST) : la page est devenue le standard (quatre rubriques) ; la carte est dans la rubrique « Réglages »
            admin = web567.reception_page(self.desk, {'csrf': CSRF}, '/p', dict(self.env_cfg, HTTP_X_AXIORHUB_ROLE='administrateur', QUERY_STRING='vue=reglages'))
            avocat = web567.reception_page(self.desk, {'csrf': CSRF}, '/p', dict(self.env_cfg, HTTP_X_AXIORHUB_ROLE='avocat', QUERY_STRING='vue=reglages'))
        self.assertIn('<h2>Réglages</h2>', admin)
        self.assertIn('id="telephonie56120"', admin)
        self.assertIn('data-contexte="accueil"', admin)
        self.assertNotIn('telephonie56120', avocat)
        self.assertIn('Réservé à l’administrateur.', avocat)


# ====================================================================================================== installation (interface)
class InstallationInterface(Base):
    def test_bientot_disponible_sans_bouton_tant_que_non_qualifie(self):
        self.assertFalse(R.QUALIFIE)
        html = self.carte()
        self.assertIn('Bientôt disponible', html)
        self.assertIn('data-t120-installation="bientot"', html)
        self.assertNotIn('data-t120-installer=', html)
        for raison in R.RESTE_A_QUALIFIER:
            self.assertIn(raison.split(' ')[0], html)
        status, d = self.appeler('installation/demander', {'action': 'preparer'})
        self.assertEqual(d['error'], 'fonoster_non_qualifie')
        self.assertFalse(os.path.lexists(S.dossier(self.desk) / 'demande.json'))

    def test_proposee_une_fois_qualifiee_sur_un_serveur_installe_par_paquet(self):
        S.dossier(self.desk).mkdir(parents=True)
        with patch.object(R, 'QUALIFIE', True), patch.object(S, 'racine', return_value=R), \
                patch.object(S, 'type_installation', return_value='paquet'), patch.object(S, 'sortie_permise', return_value=(True, '')):
            html = self.carte()
            self.assertIn('data-t120-installer="preparer"', html)
            self.assertIn('data-t120-installer="installer"', html)
            status, d = self.appeler('installation/demander', {'action': 'installer', 'empreinte': 'a' * 64})
            self.assertEqual(d['error'], 'recapitulatif_requis')
            status, d = self.appeler('installation/demander', {'action': 'preparer', 'commande': 'rm -rf /'})
            self.assertEqual(status, '200 OK', d)
            demande = json.loads((S.dossier(self.desk) / 'demande.json').read_text(encoding='utf-8'))
            self.assertEqual(demande['action'], 'preparer')
            self.assertNotIn('commande', demande)
            status, d = self.appeler('installation/demander', {'action': 'demarrer'})
            self.assertEqual(d['error'], 'demande_en_cours')
        with patch.object(S, 'racine', return_value=R), patch.object(R, 'QUALIFIE', True), patch.object(S, 'type_installation', return_value='conteneur'):
            self.assertIn(S.MESSAGES['installation_conteneur'], self.carte())


# ====================================================================================================== lanceur root (faux systemd)
class FauxServeur:
    """Machine simulée : racine des fichiers temporaire, faux ``systemctl``, ``docker``, ``ss``, ``id``, ``useradd``, ``sh init.sh``."""

    def __init__(self, racine, avec_lien=False):
        self.racine = Path(racine)
        self.commandes, self.unites, self.compose = [], {}, 'absent'
        self.compte = False
        self.avec_lien = avec_lien
        code = self.racine / 'opt/axiorhub-mail-agent/current/deploy/fonoster'
        (code / 'pont').mkdir(parents=True)
        (code / 'pont' / 'pont_axiorhub.py').write_bytes((ROOT / 'deploy/fonoster/pont/pont_axiorhub.py').read_bytes())
        (code / R.NOM_UNITE).write_bytes((ROOT / 'deploy/fonoster' / R.NOM_UNITE).read_bytes())
        (self.racine / 'proc').mkdir()
        (self.racine / 'proc/meminfo').write_text('MemTotal:       16000000 kB\n', encoding='ascii')

    def archive(self, cible):
        donnees = io.BytesIO()
        with tarfile.open(fileobj=donnees, mode='w:gz') as t:
            for nom, contenu in (('fonoster-0.68.0/README.md', b'fictif'), ('fonoster-0.68.0/ops/bundle/compose.yaml', b'services: {}\n'),
                                 ('fonoster-0.68.0/ops/bundle/init.sh', b'#!/bin/sh\n# fictif\n'),
                                 ('fonoster-0.68.0/ops/bundle/config/routr.yaml', b'# fictif\n')):
                info = tarfile.TarInfo(nom)
                info.size = len(contenu)
                t.addfile(info, io.BytesIO(contenu))
            if self.avec_lien:
                info = tarfile.TarInfo('fonoster-0.68.0/ops/bundle/lien')
                info.type, info.linkname = tarfile.SYMTYPE, '/etc/shadow'
                t.addfile(info)
        Path(cible).parent.mkdir(parents=True, exist_ok=True)
        Path(cible).write_bytes(donnees.getvalue())
        import hashlib
        return hashlib.sha256(donnees.getvalue()).hexdigest()

    def executer(self, args, cwd=None):
        self.commandes.append(list(args))
        if args[:2] == ['ss', '-Hltn']:
            return 0, 'LISTEN 0 128 0.0.0.0:443 0.0.0.0:*\nLISTEN 0 128 127.0.0.1:8450 0.0.0.0:*\n'
        if args[:2] == ['ss', '-Hlun']:
            return 0, ''
        if args[:2] == ['docker', 'version']:
            return 0, '27.3.1\n'
        if args[:3] == ['docker', 'compose', 'version']:
            return 0, '2.29.7\n'
        if args[:2] == ['id', '-u']:
            return (0, '999\n') if self.compte else (1, '')
        if args[0] == 'useradd':
            self.compte = True
            return 0, ''
        if args == ['sh', 'init.sh']:
            (Path(cwd) / '.env').write_text('POSTGRES_PASSWORD=secret-fictif-fonoster\nHTTPS_PORT=443\nFONOSTER_VERSION=latest\n', encoding='utf-8')
            return 0, ''
        if args[:2] == ['docker', 'compose']:
            verbe = args[8]
            if verbe in ('up', 'start'):
                self.compose = 'actif'
            elif verbe in ('stop',):
                self.compose = 'arrete'
            elif verbe == 'down':
                self.compose = 'absent'
            elif verbe == 'ps':
                return 0, ('id-fictif\n' if self.compose == 'actif' else '')
            return 0, ''
        if args[0] == 'systemctl':
            if args[1] in ('enable', 'start', 'restart'):
                self.unites[args[-1]] = 'active'
            elif args[1] in ('stop', 'disable'):
                self.unites[args[-1]] = 'inactive'
            elif args[1] == 'is-active':
                return 0, self.unites.get(args[-1], 'inactive') + '\n'
            return 0, ''
        return 127, ''


class Lanceur(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.tmp = Path(tempfile.mkdtemp(prefix='fo-lanceur-'))
        self.addCleanup(__import__('shutil').rmtree, self.tmp, True)
        self.machine = FauxServeur(self.tmp / 'racine')
        self.dossier = self.tmp / 'demandes'
        self.dossier.mkdir()
        self.systeme = R.Systeme(self.machine.racine, executer=self.machine.executer, telecharger=lambda url, cible: self.machine.archive(cible))
        self.jeton = 'f' * 8 + '0123456789abcdef' * 3 + 'e' * 8
        for p in (patch.object(R, 'QUALIFIE', True), patch('socket.getaddrinfo', side_effect=_getaddrinfo_local),
                  patch.object(R, 'disque_libre', return_value=50 * 1024 ** 3)):
            p.start()
            self.addCleanup(p.stop)

    def demander(self, **data):
        (self.dossier / 'demande.json').write_text(json.dumps(data), encoding='utf-8')
        return R.appliquer_demande(self.dossier, self.systeme, verrou_chemin=str(self.tmp / 'sans' / 'verrou'), jeton_lu=self.jeton)

    def etat(self):
        return json.loads((self.dossier / 'etat.json').read_text(encoding='utf-8'))

    def test_liste_fermee(self):
        self.assertEqual(R.valider_demande({'action': 'preparer', 'image': 'autre:latest', 'commande': 'sh'}), {'action': 'preparer', 'id': '', 'par': ''})
        for data, code in (({'action': 'executer'}, 'action_inconnue'), ({'action': 'installer'}, 'parametre_manquant'),
                           ({'action': 'installer', 'empreinte': 'ABC'}, 'valeur_invalide'),
                           ({'action': 'desinstaller', 'supprimer_donnees': 'oui'}, 'valeur_invalide'), ('texte', 'demande_refusee')):
            with self.assertRaises(R.Refus) as ctx:
                R.valider_demande(data)
            self.assertEqual(str(ctx.exception), code)

    def test_non_qualifie_tout_refuse(self):
        with patch.object(R, 'QUALIFIE', False):
            r = self.demander(action='preparer')
        self.assertEqual((r['etat'], r['motif']), ('refusee', 'fonoster_non_qualifie'))
        self.assertEqual(self.machine.commandes, [])

    def test_recapitulatif_puis_installation_puis_entretien(self):
        r = self.demander(action='preparer')
        self.assertEqual(r['etat'], 'reussie', r)
        recap = self.etat()['recapitulatif']
        self.assertEqual(recap['version'], 'v0.68.0')
        self.assertRegex(recap['empreinte'], r'^[0-9a-f]{64}$')
        self.assertEqual(recap['port_https'], 8451)                     # 8450 pris : 8451 et 8452 libres (HTTPS et redirection)
        self.assertNotIn(['useradd'], [c[:1] for c in self.machine.commandes])   # rien installé au récapitulatif
        self.assertFalse(self.systeme.chemin(R.UNITE).exists())
        # empreinte différente : rien n'est installé
        r = self.demander(action='installer', empreinte='0' * 64)
        self.assertEqual(r['motif'], 'empreinte_differente_du_recapitulatif')
        r = self.demander(action='installer', empreinte=recap['empreinte'])
        self.assertEqual(r['etat'], 'reussie', r)
        etat = self.etat()
        self.assertEqual((etat['installe'], etat['fonoster'], etat['pont']), (True, 'actif', 'actif'))
        env_pont = self.systeme.chemin(R.ENV_PONT)
        self.assertIn('AXIORHUB_PONT_JETON=' + self.jeton, env_pont.read_text(encoding='utf-8'))
        if os.name != 'nt':
            self.assertEqual(env_pont.stat().st_mode & 0o777, 0o600)
        dossier = self.systeme.chemin(R.HOME / 'fonoster-0.68.0')
        self.assertTrue((dossier / 'compose.yaml').is_file() and (dossier / 'config' / 'routr.yaml').is_file())
        self.assertFalse((dossier / 'README.md').exists())               # seul ops/bundle est extrait
        env_fon = (dossier / '.env').read_text(encoding='utf-8')
        for ligne in ('FONOSTER_VERSION=0.68.0', 'HTTPS_BIND=127.0.0.1', 'HTTPS_PORT=8451', 'HTTPS_REDIRECT_PORT=8452', 'POSTGRES_PASSWORD=secret-fictif-fonoster'):
            self.assertIn(ligne, env_fon)
        self.assertNotIn('latest', env_fon)
        self.assertIn('User=axiorhub-fonoster', self.systeme.chemin(R.UNITE).read_text(encoding='utf-8'))
        self.assertIn(['systemctl', 'enable', '--now', R.NOM_UNITE], self.machine.commandes)
        for texte in (json.dumps(etat), json.dumps(r)):
            self.assertNotIn(self.jeton, texte)
            self.assertNotIn('secret-fictif-fonoster', texte)
        # arrêter, démarrer, transmettre un nouveau jeton
        self.assertEqual(self.demander(action='arreter')['etat'], 'reussie')
        self.assertEqual((self.etat()['fonoster'], self.etat()['pont']), ('arrete', 'arrete'))
        self.assertEqual(self.demander(action='demarrer')['etat'], 'reussie')
        self.jeton = '1' * 64
        self.assertEqual(self.demander(action='transmettre_jeton')['etat'], 'reussie')
        self.assertIn('AXIORHUB_PONT_JETON=' + '1' * 64, env_pont.read_text(encoding='utf-8'))
        self.assertIn(['systemctl', 'restart', R.NOM_UNITE], self.machine.commandes)
        # désinstaller : données gardées par défaut
        r = self.demander(action='desinstaller')
        self.assertEqual(r['etat'], 'reussie', r)
        self.assertFalse(self.systeme.chemin(R.UNITE).exists())
        self.assertFalse(env_pont.exists())
        self.assertTrue((dossier / '.env').is_file())
        self.assertNotIn('--volumes', sum(self.machine.commandes, []))
        self.assertEqual(self.etat()['dossier_garde'], str(R.HOME / 'fonoster-0.68.0'))

    def test_jeton_absent_rien_n_est_installe(self):
        self.demander(action='preparer')
        recap = self.etat()['recapitulatif']
        self.jeton = ''
        r = self.demander(action='installer', empreinte=recap['empreinte'])
        self.assertEqual(r['motif'], 'jeton_absent')
        self.assertFalse(self.systeme.chemin(R.UNITE).exists())

    def test_archive_avec_lien_refusee(self):
        self.machine.avec_lien = True
        r = self.demander(action='preparer')
        self.assertEqual((r['etat'], r['motif']), ('echec', 'archive_inattendue'))

    def test_env_regle_et_contenu_env_pont(self):
        self.assertEqual(R.regler_env('A=1\n# note\nB=2', {'B': '3', 'C': '4'}), 'A=1\n# note\nB=3\nC=4\n')
        with self.assertRaises(R.Refus):
            R.contenu_env_pont('court')

    def test_pilotage_installe_par_la_mise_a_jour(self):
        systemd = self.tmp / 'systemd'
        systemd.mkdir()
        appels = []
        out = R.installer_pilotage(ROOT, lanceurs=self.tmp / 'lanceurs', systemd=systemd, dossier=self.tmp / 'var' / 'fonoster-serveur',
                                   executer=appels.append, sortie=lambda *_: None)
        self.assertEqual(sorted(p.name for p in systemd.iterdir()), sorted(R.UNITES_DEMANDE))
        self.assertTrue((self.tmp / 'lanceurs' / 'configure-fonoster-serveur.py').is_file())
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-fonoster-demande.path'], appels)
        self.assertEqual(len(out['ecrits']), 3)
        texte = (systemd / 'axiorhub-fonoster-demande.service').read_text(encoding='utf-8')
        self.assertIn('/usr/local/lib/axiorhub-mail-agent/configure-fonoster-serveur.py --appliquer-demande', texte)

    @unittest.skipIf(os.name == 'nt', 'lecture sans lien : Linux')
    def test_jeton_lu_au_coffre_sans_lien(self):
        racine = self.tmp / 'etat'
        coffre = racine / 'vault' / 'connectors567'
        chemin = vault567.write(coffre / 'jeton.secret', self.jeton)
        self.assertEqual(R.lire_secret_sans_lien(chemin, racine), self.jeton)
        lien = coffre / 'lien.secret'
        os.symlink(chemin, lien)
        self.assertEqual(R.lire_secret_sans_lien(str(lien), racine), '')


# ====================================================================================================== noyau du pont
class SessionFictive(P.Session):
    def __init__(self, reponses):
        self.reponses, self.joue, self.dit, self.ecoutes, self.raccroche = list(reponses), [], [], [], 0

    def dire_texte(self, texte):
        self.dit.append(texte)

    def jouer_audio(self, wav):
        self.joue.append(wav)

    def ecouter(self, source, chiffres, delai, duree_max, invite):
        invite()
        self.ecoutes.append(source)
        return self.reponses.pop(0) if self.reponses else {}

    def raccrocher(self):
        self.raccroche += 1


class Pont(Base):
    JETON = '0123456789abcdef' * 4

    def setUp(self):
        super().setUp()
        racine = Path(self.f.base) / 'coffre-pont'
        self.desk.c['reception'] = {'fonoster_jeton_file': vault567.write(racine / 'j.secret', self.JETON), 'telephone_enabled': True,
                                    'administrative_scope_approved': True, 'telephone_speech_enabled': True, 'moteur': 'fonoster'}
        self.recus = []
        for p in (patch.object(F, '_voix_locale', return_value='fr-femme'), patch.object(F, '_dictee_locale', return_value=True),
                  patch('agent.audio.dictate', return_value={'text': 'un rappel'}),
                  patch('agent.piper56118.synthetiser', side_effect=lambda desk, texte, cle: b'RIFF' + texte.encode('utf-8')[:20])):
            p.start()
            self.addCleanup(p.stop)

    def ouvrir(self, url, corps, entetes):
        """AxiorHub en mémoire : la vraie route signée ``fonoster56119.webhook`` (adresse locale), aucun réseau."""
        self.assertTrue(url.startswith('http://127.0.0.1:8769/reception56119/fonoster'))
        self.recus.append(json.loads(corps.decode('utf-8')))
        env = {'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': entetes['Content-Type'], 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps),
               'REMOTE_ADDR': '127.0.0.1', 'HTTP_X_AXIORHUB_HORODATAGE': entetes['X-AxiorHub-Horodatage'],
               'HTTP_X_AXIORHUB_SIGNATURE': entetes['X-AxiorHub-Signature']}
        rep = F.webhook(self.desk, env)
        h = dict(rep.get('headers') or [])
        h['Content-Type'] = rep['kind']
        corps_rep = rep['body'] if isinstance(rep['body'], bytes) else rep['body'].encode('utf-8')
        return int(rep['status'].split()[0]), h, corps_rep

    def client(self, jeton=None):
        return P.ClientAxiorHub('http://127.0.0.1:8769', jeton or self.JETON, ouvrir=self.ouvrir)

    def test_appel_complet_touche_zero_puis_un(self):
        session = SessionFictive([{'chiffres': '0'}, {'chiffres': '1'}])
        P.Appel(self.client(), session, 'appel-fictif-fo-0001', '+33100000042').derouler()
        genres = [r['type'] for r in self.recus]
        self.assertEqual(genres[0], 'appel')
        self.assertEqual(genres[-1], 'fin')
        self.assertIn('son', genres)                                     # voix locale : audio demandé à AxiorHub
        self.assertTrue(session.joue and all(w.startswith(b'RIFF') for w in session.joue))
        self.assertEqual(session.ecoutes, ['parole_et_touches', 'touches'])
        self.assertEqual(session.raccroche, 1)
        self.assertTrue(all(r['capacites'] == ['consignes'] and r['version'] == 1 for r in self.recus))
        self.assertFalse(any('audio' in r or 'enregistrement' in r for r in self.recus))

    def test_parole_locale_envoyee_en_audio(self):
        session = SessionFictive([{'audio': b'RIFF' + b'\x00' * 40}, {'audio': b'RIFF' + b'\x00' * 40}])
        P.Appel(self.client(), session, 'appel-fictif-fo-0002', '+33100000043').derouler()
        saisies = [r for r in self.recus if r['type'] == 'saisie']
        self.assertTrue(saisies and all('audio' in s and 'parole' not in s for s in saisies))
        self.assertEqual(session.raccroche, 1)

    def test_reponse_falsifiee_ou_jeton_errone_refuses(self):
        with self.assertRaises(P.Refus) as ctx:
            self.client('e' * 64).evenement('appel', 'appel-fictif-fo-0003', '+33100000044')
        self.assertEqual(str(ctx.exception), 'axiorhub_signature_fonoster_refusee')

        def falsifier(url, corps, entetes):
            statut, h, brut = self.ouvrir(url, corps, entetes)
            return statut, h, brut.replace(b'"raccrocher"', b'"enregistrer"')
        client = P.ClientAxiorHub('http://127.0.0.1:8769', self.JETON, ouvrir=falsifier)
        with self.assertRaises(P.Refus) as ctx:
            client.evenement('appel', 'appel-fictif-fo-0004', '+33100000045')
        self.assertEqual(str(ctx.exception), 'signature_reponse_invalide')
        with self.assertRaises(P.Refus):
            P.verifier(self.JETON, {'X-AxiorHub-Horodatage': str(int(time.time()) - 3600), 'X-AxiorHub-Signature': 'v1=00'}, b'{}')

    def test_consigne_inconnue_et_adresse_non_locale(self):
        appel = P.Appel(self.client(), SessionFictive([]), 'appel-fictif-fo-0005', '+33100000046')
        with self.assertRaises(P.Refus) as ctx:
            appel.executer({'enregistrement': False, 'actions': [{'action': 'enregistrer'}]})
        self.assertEqual(str(ctx.exception), 'consigne_inconnue')
        self.assertEqual(sorted(P.ACTIONS), ['dire', 'ecouter', 'raccrocher'])
        self.assertEqual(P.CAPACITES, {'consignes': True, 'flux_audio': False, 'messages': False})
        for url in ('http://axiorhub.example.test', 'https://127.0.0.1:8769', 'http://10.0.0.5:8769'):
            with self.assertRaises(P.Refus):
                P.ClientAxiorHub(url, self.JETON)

    def test_service_sans_adaptateur_s_arrete_proprement(self):
        self.assertEqual(P.main(['--service'], {'AXIORHUB_PONT_JETON': self.JETON, 'AXIORHUB_URL': 'http://127.0.0.1:8769'}), 78)
        self.assertEqual(P.main(['--service'], {}), 78)
        self.assertEqual(P.main([], {}), 2)


if __name__ == '__main__':
    unittest.main()

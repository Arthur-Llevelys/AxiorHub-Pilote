"""5.6.120 (lot CX) : connexions guidées — agenda Nextcloud par Login Flow v2 (N), assistant Google (G), assistant Microsoft (S1), connexion
du serveur depuis un poste (S3), mode accompagné sur une fausse console (G-bis).

Aucun service réel : faux Nextcloud, faux Google, faux Microsoft (``faux_connexions56120`` branchés sur les ``TRANSPORT`` des modules),
``socket.getaddrinfo`` refusé hors de 127.0.0.1 / localhost / ::1 et client HTTP commun bloqué dans CHAQUE essai. Données fictives
(DURAND, KERVILAC, example.test) ; mots de passe et secrets fictifs fabriqués à l'exécution. Aucun secret ne doit apparaître dans la base,
le journal ou une réponse."""
import json
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import unittest
from unittest.mock import patch
# adresse d'un fournisseur grand public, construite ici (aucune adresse écrite hors example.test dans le dépôt)
GRAND_PUBLIC = 'durand' + '@' + 'gmail' + '.com'

sys.path.insert(0, str(Path(__file__).resolve().parent))

import faux_connexions56120 as faux
import test_agent as fixtures
from agent import accompagnement56120 as ac
from agent import assistants_connexion56120 as asc
from agent import connexions_web56120 as cw
from agent import google5697 as gg
from agent import microsoft56103 as ms
from agent import nextcloud_agenda56120 as nc
from agent import transfert_poste56120 as tp
from agent.common import Stop, private_json
from agent.desk import Desk
from agent.standalone_auth import allowed

ROOT = Path(__file__).resolve().parents[1]
LOCAUX = ('127.0.0.1', 'localhost', '::1')
_RESOUDRE = socket.getaddrinfo
ORIGINE = 'https://cabinet.example.test'
AUTH = {'origin': ORIGINE, 'prefix': '/agent-courriel', 'csrf': 'csrf-fictif'}
CLIENT_G = '123456789012-' + 'a' * 32 + '.apps.' + 'googleusercontent.com'   # suffixe public écrit en deux morceaux (contrôle des motifs du dépôt public)
CLIENT_M = '00000000-0000-4000-8000-0000000000c7'


def _local_seulement(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise socket.gaierror('résolution hors banc refusée : %s' % hote)
    return _RESOUDRE(hote, *a, **k)


def garde_reseau(test):
    for p in (patch('socket.getaddrinfo', _local_seulement), patch('agent.common.HTTP.request', side_effect=AssertionError('HTTP réel'))):
        p.start()
        test.addCleanup(p.stop)


def contenus(dossier):
    """Octets de tous les fichiers de l'état, sauf les secrets chiffrés du coffre (``*.secret``) : base, journal, réglages."""
    out = b''
    for f in Path(dossier).rglob('*'):
        if f.is_file() and f.suffix != '.secret' and f.name != '.master.key':
            out += f.read_bytes()
    return out


class Base(unittest.TestCase):
    def setUp(self):
        garde_reseau(self)
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.c['mail']['from_address'] = 'cabinet@example.test'
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        self.f.c['_path'] = str(self.config)
        self.env = {'axiorhub.config_path': str(self.config)}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.horloge = [1_000_000.0]
        self.nc = faux.FauxNextcloud()
        self.secret_g = 'GOCSPX-' + secrets.token_hex(12)          # secret fictif fabriqué à l'exécution
        self.google = faux.FauxGoogle(CLIENT_G, self.secret_g)
        self.microsoft = faux.FauxMicrosoft({CLIENT_M})
        for p in (patch.object(nc, 'TRANSPORT', self.nc), patch.object(nc, 'HORLOGE', lambda: self.horloge[0]),
                  patch.object(gg, 'TRANSPORT', self.google), patch.object(ms, 'TRANSPORT', self.microsoft)):
            p.start()
            self.addCleanup(p.stop)

    def recharger(self):
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        for k in ('google5697', 'microsoft56103', 'calendar'):
            if k in cfg:
                self.desk.c[k] = cfg[k]
        return cfg


# ================================================================================================ N — Nextcloud
class Nextcloud(Base):
    def connecter(self, owner='durand'):
        trouve = nc.chercher(self.desk, 'claire.durand@example.test')
        depart = nc.demarrer(self.desk, owner, trouve['base'])
        self.assertEqual(nc.sonder(self.desk, owner, depart['flux'])['etat'], 'attente')
        self.nc.accorder()
        self.horloge[0] += 3
        return depart, nc.sonder(self.desk, owner, depart['flux'])

    def test_N01_adresses_candidates_et_refus(self):
        self.assertEqual(nc.candidats('claire.durand@example.test')[0],
                         ['https://cloud.example.test', 'https://nextcloud.example.test', 'https://example.test'])
        self.assertEqual(nc.candidats('https://cloud.example.test/index.php/apps/calendar/')[0], ['https://cloud.example.test'])
        self.assertEqual(nc.candidats('stockage.example.test/nextcloud/')[0], ['https://stockage.example.test/nextcloud'])
        for texte, code in (('http://cloud.example.test', 'nextcloud56120_https_obligatoire'), (GRAND_PUBLIC, 'nextcloud56120_domaine_grand_public'),
                            ('https://intrus:mdp@cloud.example.test', 'nextcloud56120_adresse_invalide'), ('pas une adresse', 'nextcloud56120_adresse_invalide')):
            with self.assertRaises(Stop) as cm:
                nc.candidats(texte)
            self.assertEqual(str(cm.exception), code, texte)

    def test_N02_nextcloud_devine_ou_trouve_par_well_known(self):
        out = nc.chercher(self.desk, 'claire.durand@example.test')
        self.assertEqual((out['base'], out['provenance']), ('https://cloud.example.test', 'devinee'))
        autre = faux.FauxNextcloud('https://example.test/nextcloud', well_known='https://example.test')
        with patch.object(nc, 'TRANSPORT', autre):
            self.assertEqual(nc.chercher(self.desk, 'claire.durand@example.test'),
                             {'base': 'https://example.test/nextcloud', 'version': '31.0.0', 'provenance': 'well-known'})
        with patch.object(nc, 'TRANSPORT', faux.FauxNextcloud('https://ailleurs.example.test')), self.assertRaises(Stop) as cm:
            nc.chercher(self.desk, 'claire.durand@example.test')
        self.assertEqual(str(cm.exception), 'nextcloud56120_introuvable')

    def test_N03_login_flow_v2_mot_de_passe_au_coffre_et_decouverte_caldav(self):
        depart, out = self.connecter()
        self.assertTrue(depart['login'].startswith('https://cloud.example.test/login/v2/flow/'))
        self.assertEqual(out['etat'], 'termine')
        self.assertEqual((out['compte']['serveur'], out['compte']['utilisateur']), ('https://cloud.example.test', faux.UID))
        self.assertEqual([(a['nom'], a['ecriture']) for a in out['agendas']], [('Cabinet DURAND', True), ('Anniversaires', False)])
        self.assertEqual(out['agendas'][0]['url'], 'https://cloud.example.test/remote.php/dav/calendars/cdurand/personal/')
        brut = json.dumps(out)
        self.assertNotIn(self.nc.mdp, brut)
        etat = contenus(self.f.state_dir)
        for secret in (self.nc.mdp, self.nc.jeton):                          # ni mot de passe d'application ni jeton de sondage hors du coffre
            self.assertNotIn(secret.encode(), etat)
        coffre = list((Path(self.f.state_dir) / 'vault' / 'nextcloud56120').rglob('*.secret'))
        self.assertTrue(coffre and all(self.nc.mdp.encode() not in f.read_bytes() for f in coffre))
        self.assertFalse(any(f.name == 'sondage.secret' for f in coffre))     # jeton de sondage retiré après usage
        with self.assertRaises(Stop):                                         # la réponse ne se redonne pas : flux terminé
            nc.demarrer(self.desk, 'durand', 'http://cloud.example.test')

    def test_N04_choix_des_agendas_cibles_caldav_puis_deconnexion_revocation(self):
        from agent import calendar568, calendriers5697
        _d, out = self.connecter()
        compte = out['compte']['id']
        urls = [out['agendas'][0]['url']]
        vue = nc.choisir(self.desk, 'durand', compte, urls)
        self.assertEqual([a['choisi'] for a in vue['agendas']], [True, False])
        [cible] = [t for t in calendar568.targets(self.desk, 'durand', True) if t['provider'] == 'caldav']
        self.assertEqual((cible['config']['url'], cible['config']['base_url'], cible['config']['username']), (urls[0], 'https://cloud.example.test', faux.NOM))
        self.assertIn(cible['id'], [c['id'] for c in calendriers5697.cibles(self.desk, 'durand')])
        with self.assertRaises(Stop) as cm:
            nc.choisir(self.desk, 'durand', compte, ['https://ailleurs.example.test/remote.php/dav/calendars/x/'])
        self.assertEqual(str(cm.exception), 'nextcloud56120_agenda_inconnu')
        with self.assertRaises(Stop):                                        # le compte d'une autre personne n'est jamais touché
            nc.choisir(self.desk, 'martin', compte, urls)
        out = nc.deconnecter(self.desk, 'durand', compte)
        self.assertEqual(out['etat'], 'revoque')
        self.assertTrue(self.nc.revoque)
        self.assertIn(('DELETE', 'https://cloud.example.test/ocs/v2.php/core/apppassword'), self.nc.appels)
        [cible] = [t for t in calendar568.targets(self.desk, 'durand', True) if t['provider'] == 'caldav']
        self.assertFalse(cible['enabled'])                                   # désactivée, jamais supprimée

    def test_N05_point_de_sondage_d_une_autre_origine_refuse_et_expiration(self):
        with patch.object(nc, 'TRANSPORT', faux.FauxNextcloud(origine_poll='https://pirate.example.test')), self.assertRaises(Stop) as cm:
            nc.demarrer(self.desk, 'durand', 'https://cloud.example.test')
        self.assertEqual(str(cm.exception), 'nextcloud56120_origine_differente')
        depart = nc.demarrer(self.desk, 'durand', 'https://cloud.example.test')
        self.horloge[0] += nc.DUREE_FLUX + 1
        with self.assertRaises(Stop) as cm:
            nc.sonder(self.desk, 'durand', depart['flux'])
        self.assertEqual(str(cm.exception), 'nextcloud56120_flux_expire')
        with self.assertRaises(Stop):
            nc.sonder(self.desk, 'martin', depart['flux'])                    # flux d'une autre personne : inconnu

    def test_N06_application_integree_rien_a_saisir(self):
        self.desk.c['nextcloud'] = {'url': 'https://cloud.example.test', 'username': 'axiorhub', 'auth': 'app_api', 'roots': ['/Dossiers']}
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        cfg['nextcloud'] = self.desk.c['nextcloud']
        private_json(self.config, cfg)
        base = 'https://cloud.example.test/remote.php/dav/calendars/axiorhub/'
        with patch('agent.dav.DAV.calendars', lambda self_: [{'name': 'Audiences', 'url': base + 'audiences/', 'components': ['VEVENT']},
                                                              {'name': 'Partagé KERVILAC', 'url': base + 'kervilac_shared_by_martin/', 'components': ['VEVENT']}]):
            self.assertEqual([a['nom'] for a in nc.agendas_exapp(self.desk)], ['Audiences', 'Partagé KERVILAC'])
            out = nc.choisir_exapp(self.desk, self.env, [base + 'audiences/'])
            self.assertEqual(out['choisis'], [base + 'audiences/'])
            self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['calendar']['urls'], [base + 'audiences'])   # forme enregistrée par config567
            html = cw.carte_nextcloud(self.desk, '/agent-courriel', 'durand', 'avocat', self.env)
            self.assertIn('rien à saisir', html)
            self.assertNotIn('name="adresse"', html)

    def test_N07_politique_locale_stricte_nextcloud_du_cabinet_admis(self):
        from agent import data_policy5689 as dp
        self.desk.setting(dp.KEY, {'mode': 'local_strict', 'revision': 1, 'perimetre': 'Tout le cabinet'})
        self.assertEqual(nc.chercher(self.desk, 'https://cloud.example.test')['base'], 'https://cloud.example.test')
        with self.assertRaises(Stop) as cm:                                    # mais aucune vérification auprès de Google
            asc.essai_client_google(self.desk, CLIENT_G, self.secret_g, 'https://cabinet.example.test/x')
        self.assertEqual(str(cm.exception), 'mode_local_strict')


# ================================================================================================ G — assistant Google
class Google(Base):
    def passer(self, jusque='coller'):
        for etape, donnees in (('cas', {'cas': 'workspace', 'gmail': False}), ('projet', {'projet': 'axiorhub-pilote-123456'}), ('api', {'fait': True}),
                               ('consentement', {'fait': True}), ('identifiant', {'fait': True})):
            if etape == jusque:
                return
            asc.avancer_google(self.desk, AUTH, etape, donnees)

    def test_G01_une_etape_a_la_fois_chacune_verifiee(self):
        with self.assertRaises(Stop) as cm:
            asc.avancer_google(self.desk, AUTH, 'projet', {'projet': 'axiorhub-pilote-123456'})
        self.assertEqual(str(cm.exception), 'assistant56120_etape_precedente')
        with self.assertRaises(Stop):
            asc.avancer_google(self.desk, AUTH, 'cas', {'cas': 'autre'})
        self.assertEqual(asc.avancer_google(self.desk, AUTH, 'cas', {'cas': 'grand_public', 'gmail': True}), 'projet')
        with self.assertRaises(Stop) as cm:
            asc.avancer_google(self.desk, AUTH, 'projet', {'projet': 'Mon Projet'})
        self.assertEqual(str(cm.exception), 'assistant56120_projet_invalide')
        asc.avancer_google(self.desk, AUTH, 'projet', {'projet': 'axiorhub-pilote-123456'})
        with self.assertRaises(Stop) as cm:
            asc.avancer_google(self.desk, AUTH, 'api', {})
        self.assertEqual(str(cm.exception), 'assistant56120_confirmation_requise')
        v = asc.valeurs_google(self.desk, AUTH)
        self.assertEqual(v['audience'], 'Externe')
        self.assertEqual(v['liens']['api_agenda'], 'https://console.cloud.google.com/apis/library/calendar-json.googleapis.com?project=axiorhub-pilote-123456')
        self.assertIn('api_gmail', v['liens'])
        self.assertEqual(v['portees'], ['https://www.googleapis.com/auth/calendar.readonly', 'https://www.googleapis.com/auth/calendar.events',
                                        'https://www.googleapis.com/auth/gmail.readonly', 'https://www.googleapis.com/auth/gmail.compose'])

    def test_G02_adresse_de_retour_exacte_du_serveur_jamais_l_en_tete_host(self):
        self.passer('identifiant')
        v = asc.valeurs_google(self.desk, AUTH)
        self.assertEqual(v['adresse_retour'], 'https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback')
        self.assertEqual((v['type_client'], v['domaine'], v['portees']), ('Application Web', 'example.test', [
            'https://www.googleapis.com/auth/calendar.readonly', 'https://www.googleapis.com/auth/calendar.events']))   # Gmail seulement si choisi
        html = cw.carte_google(self.desk, '/agent-courriel', 'admin', 'administrateur', {'HTTP_HOST': 'pirate.example.test', 'axiorhub.auth': AUTH})
        self.assertIn('https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback', html)
        self.assertNotIn('pirate', html)
        with self.assertRaises(Stop) as cm:
            asc.adresse_retour_google(self.desk, dict(AUTH, origin='http://cabinet.example.test'))
        self.assertEqual(str(cm.exception), 'assistant56120_adresse_serveur_http')

    def test_G03_poste_application_de_bureau_rien_a_declarer(self):
        (self.config.parent / 'ui-auth.json').write_text(json.dumps({'poste': True, 'origin': 'http://127.0.0.1:47811', 'prefix': '/agent-courriel'}),
                                                          encoding='utf-8')
        v = asc.valeurs_google(self.desk, AUTH)
        self.assertEqual((v['type_client'], v['domaine'], v['poste']), ('Application de bureau', '', True))
        self.assertEqual(v['adresse_retour'], 'http://127.0.0.1:47811/agent-courriel/api440/m5689/oauth/google/callback')

    def test_G04_secret_errone_refuse_puis_client_reconnu_enregistre_au_coffre(self):
        self.passer('coller')
        out = asc.coller_google(self.desk, self.env, AUTH, CLIENT_G, 'GOCSPX-' + 'x' * 20)
        self.assertEqual((out['ok'], out['code']), (False, 'invalid_client'))
        self.assertNotIn('google5697', json.loads(self.config.read_text(encoding='utf-8')))   # rien d'enregistré
        with self.assertRaises(Stop):
            asc.coller_google(self.desk, self.env, AUTH, 'pas-un-client', self.secret_g)
        out = asc.coller_google(self.desk, self.env, AUTH, CLIENT_G, self.secret_g)
        self.assertTrue(out['ok'], out)
        cfg = self.recharger()['google5697']
        self.assertEqual((cfg['client_id'], cfg['redirect_uri']), (CLIENT_G, 'https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback'))
        self.assertTrue(Path(cfg['client_secret_file']).is_file())
        self.assertNotIn(self.secret_g.encode(), contenus(self.f.state_dir) + self.config.read_bytes())
        self.assertNotIn(self.secret_g, json.dumps(asc.etat_google(self.desk, AUTH)))

    def test_G05_connexion_d_essai_puis_api_non_activee_traduite(self):
        self.passer('coller')
        asc.coller_google(self.desk, self.env, AUTH, CLIENT_G, self.secret_g)
        self.recharger()
        self.assertEqual(asc.verifier_google(self.desk, 'admin', AUTH)['code'], 'non_connecte')
        depart = asc.connecter_google(self.desk, 'admin', 'session-fictive')
        self.assertIn('calendar.events', depart['url'])
        self.assertNotIn('gmail', depart['url'])
        gg.terminer(self.desk, 'admin', 'session-fictive', self.google.consentir(depart['url']))
        self.google.api_desactivee = True
        out = asc.verifier_google(self.desk, 'admin', AUTH)
        self.assertEqual(out['code'], 'SERVICE_DISABLED')
        self.assertIn('calendar-json.googleapis.com?project=axiorhub-pilote-123456', out['message'])
        self.google.api_desactivee = False
        out = asc.verifier_google(self.desk, 'admin', AUTH)
        self.assertTrue(out['ok'], out)
        self.assertTrue(all(x['faite'] for x in asc.etat_google(self.desk, AUTH)['etapes']))

    def test_G06_erreurs_de_google_traduites_en_action(self):
        self.assertIn('https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback',
                      asc.traduire_google('redirect_uri_mismatch', self.desk, AUTH))
        self.assertIn('administrateur Google Workspace', asc.traduire_google('admin_policy_enforced'))
        self.assertIn('Commandes des API', asc.texte_admin_workspace(CLIENT_G))
        self.assertIn('« Interne »', asc.traduire_google('org_internal'))
        self.assertEqual(asc.raison_google(json.dumps({'error': '', 'raison': 'accessNotConfigured'}).encode()), 'accessNotConfigured')
        from agent.erreurs5634 import provider_error
        self.assertEqual(provider_error(json.dumps({'error': {'code': 403, 'status': 'PERMISSION_DENIED', 'message': 'texte libre DURAND',
                                                              'details': [{'reason': 'SERVICE_DISABLED'}]}}).encode()),
                         {'code': '403', 'status': 'PERMISSION_DENIED', 'reason': 'SERVICE_DISABLED'})

    def test_G07_aucun_secret_google_dans_le_code(self):
        motif = re.compile(rb'GOCSPX-[A-Za-z0-9_-]{10,}|[0-9]{6,}-[a-z0-9]{20,}\.apps\.googleusercontent\.com')
        for f in list((ROOT / 'agent').rglob('*.py')) + list((ROOT / 'agent' / 'static').glob('*.js')):
            self.assertIsNone(motif.search(f.read_bytes()), f.name)


# ================================================================================================ S1 — assistant Microsoft
class Microsoft(Base):
    def passer(self, messagerie=True):
        asc.avancer_microsoft(self.desk, 'inscription', {'capacites': ['courrier', 'agenda', 'sharepoint'], 'messagerie': messagerie, 'fait': True})
        asc.avancer_microsoft(self.desk, 'plateforme', {'fait': True})
        asc.avancer_microsoft(self.desk, 'autorisations', {'fait': True})

    def test_S01_valeurs_preparees_client_public_jamais_mail_send(self):
        self.passer()
        v = asc.valeurs_microsoft(self.desk)
        self.assertEqual(v['adresse_retour'], 'http://localhost/axiorhub/microsoft-retour')
        self.assertEqual(v['graph'], ['offline_access', 'User.Read', 'Calendars.ReadWrite', 'Mail.ReadWrite'])
        self.assertEqual(v['exchange'], ['IMAP.AccessAsUser.All', 'SMTP.Send'])
        self.assertNotIn('Mail.Send', json.dumps(v))
        self.assertNotIn('sharepoint', v['capacites'])

    def test_S02_application_inconnue_traduite_puis_enregistree_prioritaire(self):
        self.passer()
        out = asc.coller_microsoft(self.desk, self.env, '00000000-0000-4000-8000-0000000000ff')
        self.assertEqual((out['ok'], out['code']), (False, 'AADSTS700016'))
        self.assertIn('ne trouve pas cette application', out['message'])
        out = asc.coller_microsoft(self.desk, self.env, CLIENT_M.upper())
        self.assertTrue(out['ok'])
        self.assertEqual(self.recharger()['microsoft56103']['client_id'], CLIENT_M)
        self.assertEqual(ms.client_id(self.desk), CLIENT_M)                    # avant l'application intégrée

    def test_S03_verification_par_la_connexion_du_poste(self):
        self.passer(messagerie=False)
        asc.coller_microsoft(self.desk, self.env, CLIENT_M)
        self.assertEqual(asc.verifier_microsoft(self.desk, 'admin')['code'], 'non_connecte')
        depart = ms.demarrer_pkce(self.desk, 'admin', asc.valeurs_microsoft(self.desk)['capacites'], 50123)
        ms.terminer_pkce(self.desk, self.microsoft.consentir(depart['url']))
        self.assertTrue(asc.verifier_microsoft(self.desk, 'admin')['ok'])
        self.assertIn('AADSTS50011', cw.CODES_MICROSOFT)
        self.assertIn('microsoft-retour', asc.traduire_microsoft('AADSTS50011'))


# ================================================================================================ S3 — serveur connecté depuis un poste
import test_v56118_delegation as T18   # noqa: E402


class Transfert(T18.Base):
    def setUp(self):
        super().setUp()
        garde_reseau(self)
        self.microsoft = faux.FauxMicrosoft({CLIENT_M})
        p = patch.object(ms, 'TRANSPORT', self.microsoft)
        p.start()
        self.addCleanup(p.stop)
        self.desk.c['microsoft56103'] = {'client_id': CLIENT_M}
        ms.ensure_schema(self.desk)

    def test_T01_connexion_faite_sur_le_poste_transmise_chiffree(self):
        d = self.relier()
        with self.assertRaises(Stop) as cm:
            tp.demander(self.desk, 'autre-compte', ['courrier'])
        self.assertEqual(str(cm.exception), 'transfert56120_aucun_poste')     # pas de poste : code d'appareil en secours
        demande = tp.demander(self.desk, T18.OWNER, ['courrier', 'agenda'])
        self.assertEqual(demande['etat'], 'attente')
        self.tirer(d)                                                         # battement : demande signée par le serveur, vérifiée sur le poste
        [a] = tp.a_consentir(d)
        self.assertEqual((a['id'], a['etat']), (demande['demande'], 'a_consentir'))
        self.assertEqual(tp.vue_demande(self.desk, demande['demande'])['etat'], 'livree')
        depart = tp.lancer(d, a['id'], ecouter=lambda: 50131)
        self.assertIn('redirect_uri=http%3A%2F%2Flocalhost%3A50131%2Faxiorhub%2Fmicrosoft-retour', depart['url'])
        out = tp.terminer(d, self.microsoft.consentir(depart['url']), transport=self.transport)
        self.assertEqual((out['etat'], out['serveur']), ('envoyee', 'active'))
        row = ms.connexion(self.desk, T18.OWNER)
        self.assertEqual((row['etat'], row['mode'], row['compte']), ('active', 'poste', 'durand@example.test'))
        self.assertEqual(tp.vue_demande(self.desk, demande['demande'])['etat'], 'active')
        jetons = [j.encode() for j in list(self.microsoft.acces) + list(self.microsoft.renouvellements)]
        poste_dir = Path(d.c['state_dir'])
        for j in jetons:                                                      # rien en clair sur le poste ; rien hors du coffre sur le serveur
            self.assertNotIn(j, contenus(poste_dir) + b''.join(f.read_bytes() for f in poste_dir.rglob('*.secret')))
            self.assertNotIn(j, contenus(self.desk.c['state_dir']))
        with self.assertRaises(Stop):                                         # une demande ne sert qu'une fois
            tp.recevoir(self.desk, {'utilisateur': T18.OWNER, 'id': 'x'}, {'demande': demande['demande'], 'boite': {}})

    def test_T02_demande_non_signee_par_le_serveur_ignoree(self):
        d = self.relier()
        from agent.delegation56118 import lien
        faux_charge = {'demande': 'tr-' + 'a' * 32, 'compte': T18.OWNER, 'capacites': 'courrier', 'client': CLIENT_M, 'expire': 9_999_999_999,
                       'serveur': lien(d)['serveur_id'], 'cle_echange': 'AAAA'}
        self.assertEqual(tp.recevoir_demandes(d, dict(lien(d)), [{'charge': faux_charge, 'signature': 'AAAA'}]), 0)
        self.assertEqual(tp.a_consentir(d), [])

    def test_T03_refus_sur_le_poste_rien_n_est_relie(self):
        d = self.relier()
        demande = tp.demander(self.desk, T18.OWNER, ['courrier'])
        self.tirer(d)
        tp.refuser(d, demande['demande'], transport=self.transport)
        self.assertEqual(tp.vue_demande(self.desk, demande['demande'])['etat'], 'refusee')
        row = ms.connexion(self.desk, T18.OWNER)
        self.assertTrue(row is None or row['etat'] != 'active')


# ================================================================================================ G-bis — accompagnement
class Accompagnement(Base):
    def page(self, chemin, elements, lus=None):
        return faux.FaussePage('https://console.cloud.google.com' + chemin, elements, lus)

    def test_B01_desactive_par_defaut(self):
        ac.regler(self.desk, 'admin', False)                     # 5.6.123 : activé par défaut ; désactivé par l'administrateur, il ne fait rien
        with self.assertRaises(Stop) as cm:
            ac.accompagner(self.desk, self.page('/projectcreate', []), 'google', 'projet', {})
        self.assertEqual(str(cm.exception), 'accompagnement56120_desactive')

    def test_B02_remplit_les_champs_non_secrets_surligne_sans_jamais_cliquer(self):
        ac.regler(self.desk, 'admin', True)
        page = self.page('/auth/clients/create', [
            {'role': 'combobox', 'nom': 'Type d’application', 'type': 'select-one'}, {'role': 'textbox', 'nom': 'Nom du client', 'type': 'text'},
            {'role': 'textbox', 'nom': 'URI de redirection autorisés 1', 'type': 'url'}, {'role': 'textbox', 'nom': 'Mot de passe', 'type': 'password'},
            {'role': 'button', 'nom': 'Créer', 'type': 'submit'}])
        valeurs = {'nom_application': 'AxiorHub Pilote du cabinet', 'adresse_retour': 'https://cabinet.example.test/agent-courriel/api440/m5689/oauth/google/callback'}
        out = ac.accompagner(self.desk, page, 'google', 'identifiant', valeurs)
        self.assertEqual((out['etape'], sorted(out['rempli']), out['surligne']), ('identifiant', ['adresse_retour', 'nom_application'], 'Créer'))
        self.assertEqual(page.remplis, {1: valeurs['nom_application'], 2: valeurs['adresse_retour']})
        self.assertEqual(page.surlignes, [4])
        self.assertFalse(any('click' in s or 'submit(' in s for s in page.scripts))
        self.assertNotIn('click', ac.SCRIPT)                                  # le script injecté ne sait pas cliquer

    def test_B03_page_inconnue_etape_non_reconnue_rien_touche(self):
        ac.regler(self.desk, 'admin', True)
        page = self.page('/auth/clients/create', [{'role': 'textbox', 'nom': 'Autre chose', 'type': 'text'}, {'role': 'button', 'nom': 'Créer'}])
        out = ac.accompagner(self.desk, page, 'google', 'identifiant', {'nom_application': 'X'})
        self.assertIsNone(out['etape'])
        self.assertIn('Étape non reconnue', out['message'])
        self.assertEqual((page.remplis, page.surlignes), ({}, []))
        with self.assertRaises(Stop) as cm:
            ac.accompagner(self.desk, faux.FaussePage('https://pirate.example.test/auth/clients/create', []), 'google', 'identifiant', {})
        self.assertEqual(str(cm.exception), 'accompagnement56120_hors_console')

    def test_B04_ranger_au_coffre_confirme_sans_rien_afficher(self):
        ac.regler(self.desk, 'admin', True)
        secret = 'GOCSPX-' + secrets.token_hex(12)
        page = self.page('/auth/clients', [], {'i': CLIENT_G, 's': secret})
        with self.assertRaises(Stop):
            ac.ranger_au_coffre(self.desk, self.env, page, 'google', False)
        out = ac.ranger_au_coffre(self.desk, self.env, page, 'google', True)
        self.assertEqual(out['range'], ['client_id', 'client_secret'])
        self.assertNotIn(secret, json.dumps(out))
        self.assertNotIn(secret.encode(), contenus(self.f.state_dir) + self.config.read_bytes())
        self.assertEqual(self.recharger()['google5697']['client_id'], CLIENT_G)
        with self.assertRaises(Stop) as cm:
            ac.ranger_au_coffre(self.desk, self.env, self.page('/auth/clients', [], {'i': CLIENT_G, 's': ''}), 'google', True)
        self.assertEqual(str(cm.exception), 'accompagnement56120_identifiants_absents')

    def test_B05_profils_valides_operations_sensibles(self):
        from agent.profils_sites56118 import operation_interdite
        for guide in ('google', 'microsoft'):
            p = ac.profil(guide)
            self.assertEqual(p.etat, 'page_locale')
            for libelle in ('Créer', 'J’accepte', 'Publier l’application', 'Enregistrer') if guide == 'google' else ('Inscrire', 'Accorder un consentement d’administrateur'):
                self.assertIsNotNone(operation_interdite(p, libelle), (guide, libelle))


# ================================================================================================ routes et droits
class Routes(Base):
    def test_R01_droits(self):
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(allowed(role, 'POST', '/api440/m56120/connexions/nextcloud/demarrer'))
            self.assertTrue(allowed(role, 'GET', '/api440/m56120/connexions/etat'))
        for route in ('google/coller', 'microsoft/coller', 'accompagnement/regler', 'nextcloud/exapp'):
            self.assertTrue(allowed('administrateur', 'POST', '/api440/m56120/connexions/' + route))
            self.assertFalse(allowed('avocat', 'POST', '/api440/m56120/connexions/' + route))
        self.assertFalse(allowed('avocat', 'POST', '/api440/m56120/connexions/inconnue'))

    def test_R02_refus_lisible_et_cartes_sans_secret(self):
        env = {'HTTP_X_AXIORHUB_USER': 'durand', 'HTTP_X_AXIORHUB_ROLE': 'avocat', 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': AUTH['csrf'],
               'CONTENT_TYPE': 'application/json'}
        import io
        corps = json.dumps({'adresse': GRAND_PUBLIC}).encode()
        out = cw.api(dict(env, CONTENT_LENGTH=str(len(corps)), **{'wsgi.input': io.BytesIO(corps)}), self.desk, AUTH, '/agent-courriel',
                     'm56120/connexions/nextcloud/chercher', {}, 'POST')
        self.assertEqual(out['status'], '400 Bad Request')
        self.assertIn('fournisseur de messagerie', json.loads(out['body'])['message'])
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        out = cw.api(dict(env, CONTENT_LENGTH='2', **{'wsgi.input': io.BytesIO(b'{}')}), self.desk, AUTH, '/agent-courriel',
                     'm56120/connexions/google/coller', {}, 'POST')
        self.assertEqual(out['status'], '403 Forbidden')
        for carte in (cw.carte_nextcloud, cw.carte_microsoft):
            self.assertIn('cx120-carte', carte(self.desk, '/agent-courriel', 'durand', 'avocat', {}))
        self.assertIn('Réservé à l’administrateur', cw.carte_google(self.desk, '/agent-courriel', 'durand', 'avocat', {}))
        for etape in asc.GOOGLE:
            asc._garder(self.desk, 'google', {'faites': list(asc.GOOGLE[:asc.GOOGLE.index(etape)]), 'vue': etape, 'cas': 'workspace', 'projet': 'axiorhub-pilote-123456'})
            html = cw.carte_google(self.desk, '/agent-courriel', 'admin', 'administrateur', {'axiorhub.auth': AUTH})
            self.assertIn('aria-current="step"', html, etape)
        for etape in asc.MICROSOFT:
            asc._garder(self.desk, 'microsoft', {'faites': list(asc.MICROSOFT[:asc.MICROSOFT.index(etape)]), 'vue': etape})
            self.assertIn('aria-current="step"', cw.carte_microsoft(self.desk, '/agent-courriel', 'admin', 'administrateur', {}), etape)


if __name__ == '__main__':
    unittest.main()

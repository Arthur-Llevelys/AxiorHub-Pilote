"""5.6.120, lot M : messagerie réglée par l'adresse et le mot de passe — découverte (table, fichier du domaine, DNS SRV puis MX, Mozilla,
noms usuels), test réel avant enregistrement, motifs d'échec, renvoi vers la connexion Microsoft (lot S2), écrans.

Aucun service réel : faux résolveur DNS, faux lecteur HTTPS, faux serveurs IMAP et SMTP sur 127.0.0.1 (TLS d'une autorité de test, noms
fictifs en example.test servis par ``autoconfig56120.REDIRECTIONS``), faux serveur DNS UDP local. ``socket.getaddrinfo`` refuse tout hôte
autre que 127.0.0.1 / localhost / ::1 et ``socket.sendto`` toute adresse non locale, dans CHAQUE test. Données fictives (DURAND, example.test).
"""
import importlib.util
import io
import json
from pathlib import Path
import socket
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from agent import autoconfig56120 as ac
from agent.common import Stop, private_json, read_secret
from agent.desk import Desk
from agent.standalone_auth import allowed
import faux_messagerie56120 as faux
import test_agent as fixtures

ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
ADRESSE = 'claire.durand@example.test'
MDP = 'Fictif-Mot-de-passe-0042-Valbrune'
A = '@'                                   # adresses de fournisseurs réels assemblées à l'exécution (aucune adresse littérale)
LOCAUX = ('127.0.0.1', 'localhost', '::1')
CRYPTO = importlib.util.find_spec('cryptography') is not None
_RESOUDRE, _SENDTO = socket.getaddrinfo, socket.socket.sendto


def _local_seulement(hote, *a, **k):
    if str(hote) not in LOCAUX:
        raise socket.gaierror('résolution hors banc refusée : %s' % hote)
    return _RESOUDRE(hote, *a, **k)


def _envoi_local(self, donnees, *args):
    adresse = args[-1]
    if not isinstance(adresse, tuple) or str(adresse[0]) not in LOCAUX:
        raise OSError('envoi UDP hors banc refusé')
    return _SENDTO(self, donnees, *args)


class Base(unittest.TestCase):
    """Bureau fictif ; réseau limité à la machine ; injections d'``autoconfig56120`` remises à zéro à la fin."""

    def setUp(self):
        for p in (patch('socket.getaddrinfo', _local_seulement), patch.object(socket.socket, 'sendto', _envoi_local),
                  patch.object(ac, 'serveurs_dns_systeme', lambda: []), patch('agent.common.HTTP.request', side_effect=AssertionError('HTTP réel'))):
            p.start()
            self.addCleanup(p.stop)
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        self.env = {'axiorhub.config_path': str(self.config)}
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.resolveur, self.lecteur = faux.FauxResolveur(), faux.FauxLecteur()
        sauves = (ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS, dict(ac.REDIRECTIONS))
        ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS = self.resolveur, self.lecteur, None
        ac.REDIRECTIONS.clear()

        def remettre():
            ac.RESOLVEUR, ac.LECTEUR_HTTPS, ac.CONTEXTE_TLS = sauves[:3]
            ac.REDIRECTIONS.clear()
            ac.REDIRECTIONS.update(sauves[3])
        self.addCleanup(remettre)

    def revision(self):
        return json.loads(self.config.read_text(encoding='utf-8')).get('config_revision567', 0)

    def appel(self, route, corps, role='administrateur'):
        brut = json.dumps(corps).encode()
        env = {**self.env, 'HTTP_X_AXIORHUB_USER': 'admin@example.test', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
        out = ac.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', ac.PREFIXE + route, {}, 'POST')
        return out['status'], json.loads(out['body']), out

    def tout_le_stockage(self):
        textes = [self.config.read_text(encoding='utf-8'), '\n'.join(self.desk.db.iterdump())]
        for chemin in Path(self.desk.c['state_dir']).rglob('*'):
            if chemin.is_file() and chemin.suffix in ('.json', '.log', '.jsonl', '.txt'):
                textes.append(chemin.read_text(encoding='utf-8', errors='replace'))
        return '\n'.join(textes)


# ------------------------------------------------------------------------------------------------ découverte : ordre et provenance
class Decouverte(Base):
    def test_table_sans_aucune_requete(self):
        for adresse, hote, nom in (('jeanne.durand' + A + 'avocat.fr', 'imaps.avocat.fr', 'avocat.fr (CNB)'), ('durand.essai' + A + 'gmail.com', 'imap.gmail.com', 'Gmail (Google)'),
                                   ('durand.essai' + A + 'orange.fr', 'imap.orange.fr', 'Orange'), ('durand.essai' + A + 'free.fr', 'imap.free.fr', 'Free')):
            d = ac.decouvrir(self.desk, adresse)
            self.assertEqual(d['imap'][0]['host'], hote)
            self.assertEqual(d['imap'][0]['provenance'], 'table')
            self.assertEqual(d['nom'], nom)
        self.assertEqual(self.resolveur.questions, [])
        self.assertEqual(self.lecteur.demandes, [])

    def test_icloud_identifiant_partie_locale_puis_adresse(self):
        d = ac.decouvrir(self.desk, 'durand.essai' + A + 'icloud.com')
        self.assertEqual([ac.identifiant(m, 'durand.essai' + A + 'icloud.com') for m in d['imap'][0]['identifiants']], ['durand.essai', 'durand.essai' + A + 'icloud.com'])
        self.assertEqual(ac.identifiant(d['smtp'][0]['identifiants'][0], 'durand.essai' + A + 'icloud.com'), 'durand.essai' + A + 'icloud.com')

    def test_fichier_du_domaine_avant_le_dns(self):
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test')
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual((d['imap'][0]['host'], d['imap'][0]['provenance']), ('imap.example.test', 'domaine'))
        self.assertEqual(d['smtp'][0]['host'], 'smtp.example.test')
        self.assertEqual(self.resolveur.questions, [], 'DNS interrogé alors que le domaine publie sa configuration')
        self.assertTrue(all(u.startswith('https://') for u in self.lecteur.demandes))
        self.assertTrue(all('@' not in u and 'durand' not in u for u in self.lecteur.demandes), 'adresse envoyée')

    def test_well_known_en_second(self):
        url = 'https://example.test/.well-known/autoconfig/mail/config-v1.1.xml'
        self.lecteur.pages[url] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test')
        ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual(self.lecteur.demandes, ['https://autoconfig.example.test/mail/config-v1.1.xml', url])

    def test_xml_avec_dtd_ou_entite_refuse(self):
        malin = (b'<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]><clientConfig><emailProvider id="x"><incomingServer type="imap">'
                 b'<hostname>imap.example.test</hostname><port>993</port><socketType>SSL</socketType></incomingServer></emailProvider></clientConfig>')
        self.assertEqual(ac.analyser_autoconfig(malin, ADRESSE, 'domaine'), ([], []))
        self.assertEqual(ac.analyser_autoconfig(b'x' * (ac.TAILLE_MAX + 1), ADRESSE, 'domaine'), ([], []))
        self.assertEqual(ac.analyser_autoconfig(b'<clientConfig><pas-ferme>', ADRESSE, 'domaine'), ([], []))

    def test_serveur_en_clair_ignore_et_oauth_marque(self):
        imap, smtp = ac.analyser_autoconfig(faux.xml_autoconfig('imap.example.test', 'smtp.example.test', socket_imap='plain', socket_smtp='STARTTLS',
                                                                port_smtp=587), ADRESSE, 'domaine')
        self.assertEqual(imap, [])
        self.assertEqual((smtp[0]['security'], smtp[0]['port']), ('starttls', 587))
        imap, _ = ac.analyser_autoconfig(faux.xml_autoconfig('imap.example.test', 'smtp.example.test', auth='OAuth2'), ADRESSE, 'domaine')
        self.assertTrue(imap[0]['oauth'])

    def test_srv_avant_mx_puis_arret(self):
        self.resolveur.srv_table = {'_imaps._tcp.example.test': [(0, 1, 993, 'imap.example.test.')],
                                    '_submissions._tcp.example.test': [(0, 1, 465, 'smtp.example.test.')]}
        self.resolveur.mx_table = {'example.test': [(1, 'mx0.mail.ovh.net')]}
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual((d['imap'][0]['host'], d['imap'][0]['provenance']), ('imap.example.test', 'dns'))
        self.assertNotIn(('MX', 'example.test'), self.resolveur.questions)
        self.assertTrue(d['imap'][0]['confiance'])

    def test_srv_cible_point_ignoree(self):
        self.resolveur.srv_table = {'_imaps._tcp.example.test': [(0, 0, 0, '.')]}
        imap, smtp = ac.chercher_srv(self.resolveur, 'example.test')
        self.assertEqual((imap, smtp), ([], []))

    def test_mx_ovh_designe_le_fournisseur(self):
        self.resolveur.mx_table = {'example.test': [(5, 'mx1.mail.ovh.net.'), (1, 'mx0.mail.ovh.net.')]}
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual(d['fournisseur'], 'ovh')
        self.assertEqual((d['imap'][0]['host'], d['imap'][0]['provenance']), ('ssl0.ovh.net', 'dns'))

    def test_mx_google_et_microsoft(self):
        self.resolveur.mx_table = {'example.test': [(1, 'smtp.google.com')]}
        self.assertEqual(ac.decouvrir(self.desk, ADRESSE)['genre'], 'google')
        self.resolveur.mx_table = {'example.test': [(0, 'example-test.mail.protection.outlook.com')]}
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual((d['fournisseur'], d['genre']), ('microsoft365', 'microsoft'))

    def sorties(self):
        import sqlite3
        db = sqlite3.connect(Path(self.desk.c['state_dir']) / 'desk.sqlite3')
        try:
            return db.execute("SELECT service, hote, fonction, decision, volume FROM sorties56113 WHERE service='dns_messagerie' ORDER BY id").fetchall()
        except sqlite3.OperationalError:
            return []
        finally:
            db.close()

    def test_chaque_requete_dns_au_journal_des_sorties(self):
        self.resolveur.mx_table = {'example.test': [(5, 'mx1.mail.ovh.net.'), (1, 'mx0.mail.ovh.net.')]}
        ac.decouvrir(self.desk, ADRESSE)
        lignes = self.sorties()
        self.assertEqual([h for _, h, _, _, _ in lignes], ['_imaps._tcp.example.test', '_imap._tcp.example.test', '_submissions._tcp.example.test',
                                                         '_submission._tcp.example.test', 'example.test'])
        self.assertEqual({d for *_, d, _ in lignes}, {'admis'})
        self.assertIn('DNS MX', lignes[-1][2])
        self.assertIn('2 réponse(s)', lignes[-1][2])
        self.assertIn('aucune réponse', lignes[0][2])
        self.assertTrue(all(v > 0 for *_, v in lignes))
        self.assertFalse(any('@' in str(x) or 'claire' in str(x) for l in lignes for x in l), 'adresse complète au journal')
        from agent import sorties56113
        self.assertEqual(sorties56113.INDEX['dns_messagerie'][0], 'dns_messagerie')

    def test_requete_dns_non_envoyee_notee_refusee(self):
        ac.RESOLVEUR = ac.ResolveurUDP([])
        ac.decouvrir(self.desk, ADRESSE)
        lignes = self.sorties()
        self.assertEqual(len(lignes), 1)
        self.assertEqual((lignes[0][3], lignes[0][4]), ('refus', 0))
        self.assertIn('resolveur_absent', lignes[0][2])

    def test_erreur_dns_notee(self):
        class Panne(faux.FauxResolveur):
            def srv(self, nom):
                raise OSError('délai')
        ac.RESOLVEUR = Panne()
        ac.decouvrir(self.desk, ADRESSE)
        self.assertTrue(all('erreur' in l[2] for l in self.sorties()[:4]))

    def test_mozilla_domaine_seul_apres_le_dns(self):
        self.lecteur.pages[ac.ISPDB + 'example.test'] = faux.xml_autoconfig('imap.mozilla-essai.example.test', 'smtp.mozilla-essai.example.test')
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual(d['imap'][0]['provenance'], 'mozilla')
        self.assertEqual(self.lecteur.demandes[-1], 'https://autoconfig.thunderbird.net/v1.1/example.test')
        self.assertIn(('MX', 'example.test'), self.resolveur.questions)

    def test_noms_usuels_en_dernier(self):
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual([c['host'] for c in d['imap']], ['imap.example.test', 'imap.example.test', 'mail.example.test', 'mail.example.test'])
        self.assertEqual({c['provenance'] for c in d['imap'] + d['smtp']}, {'devine'})
        self.assertEqual([e for e, _ in d['etapes']], ['table', 'domaine', 'srv', 'mx', 'mozilla', 'devine'])

    def test_mode_local_strict_aucune_requete_mozilla(self):
        self.desk.setting('ai:politique', {'mode': 'local'})      # « IA locale uniquement » d'origine → local strict hérité
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertNotIn(ac.ISPDB + 'example.test', self.lecteur.demandes)
        self.assertTrue(all('thunderbird' not in u for u in self.lecteur.demandes))
        self.assertIn('mode local strict', dict(d['etapes'])['mozilla'])

    def test_mozilla_refuse_si_non_admis_en_mode_cloud_expres(self):
        from agent import data_policy5689 as dp
        self.desk.setting(dp.KEY, {'mode': 'cloud', 'revision': 1})
        self.assertEqual(ac.mozilla_refus(self.desk), 'prestataire_non_admis')
        self.assertIn('mozilla_ispdb', [r['id'] for r in dp.synchroniser(self.desk)])


# ------------------------------------------------------------------------------------------------ client DNS minimal (faux serveur UDP local)
class ClientDNS(Base):
    def test_srv_et_mx_avec_compression(self):
        serveur = faux.FauxDNS({('SRV', '_imaps._tcp.example.test'): [(0, 5, 993, 'imap.example.test')], ('MX', 'example.test'): [(10, 'mx0.mail.ovh.net')]})
        self.addCleanup(serveur.arreter)
        r = ac.ResolveurUDP([('127.0.0.1', serveur.port)], delai=2)
        self.assertEqual(r.srv('_imaps._tcp.example.test'), [(0, 5, 993, 'imap.example.test')])
        self.assertEqual(r.mx('example.test'), [(10, 'mx0.mail.ovh.net')])
        self.assertEqual(r.srv('_submission._tcp.example.test'), [])     # NXDOMAIN
        self.assertEqual(serveur.questions[0], ('SRV', '_imaps._tcp.example.test'))

    def test_reponse_d_un_autre_identifiant_ignoree(self):
        q = ac.requete_dns('example.test', 'MX', 1234)
        with self.assertRaises(ValueError):
            ac.analyser_dns(b'\x00\x01' + q[2:], 1234, 'MX')

    def test_sans_serveur_dns_etape_non_tentee(self):
        ac.RESOLVEUR = ac.ResolveurUDP([])
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertIn('aucun serveur DNS', dict(d['etapes'])['srv'])


# ------------------------------------------------------------------------------------------------ test réel (faux IMAP / SMTP en TLS)
@unittest.skipUnless(CRYPTO, 'bibliothèque cryptography absente')
class Test(Base):
    def setUp(self):
        super().setUp()
        self.pem, self.certs, _ = faux.autorite(['imap.example.test', 'smtp.example.test', 'autre.example.test', 'mail.example.test'])
        ac.CONTEXTE_TLS = faux.contexte_client(self.pem)

    def serveurs(self, imap_cert='imap.example.test', smtp_cert='smtp.example.test', **kw):
        imap = faux.FauxIMAP(self.certs[imap_cert], True, ADRESSE, kw.get('mdp_imap', MDP), **kw.get('imap', {}))
        smtp = faux.FauxSMTP(self.certs[smtp_cert], True, kw.get('mdp_smtp', MDP), **kw.get('smtp', {}))
        self.addCleanup(imap.arreter)
        self.addCleanup(smtp.arreter)
        ac.REDIRECTIONS[('imap.example.test', 993)] = ('127.0.0.1', imap.port)
        ac.REDIRECTIONS[('smtp.example.test', 465)] = ('127.0.0.1', smtp.port)
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test')
        return imap, smtp

    def test_trouver_tester_puis_enregistrer(self):
        imap, smtp = self.serveurs()
        statut, out, brut = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(statut, '200 OK', out)
        self.assertTrue(out['ok'], out)
        self.assertEqual((out['imap']['host'], out['imap']['origine']), ('imap.example.test', 'publié par votre domaine'))
        self.assertEqual(out['smtp']['host'], 'smtp.example.test')
        self.assertNotIn(MDP, brut['body'])
        self.assertTrue(imap.identifiants and all(chiffre for _, _, chiffre in imap.identifiants + smtp.identifiants))
        self.assertFalse({'MAIL', 'RCPT', 'DATA'} & set(smtp.journal), 'message envoyé pendant le test')
        self.assertEqual(self.desk.c['mail']['host'], 'mail.example.test', 'configuration modifiée avant « Enregistrer »')
        statut, sortie, brut = self.appel('enregistrer', {'essai': out['essai'], 'mot_de_passe': MDP, 'revision': self.revision(), 'remplacer': True,
                                                          'cle': 'cle-enregistrer-0001'})
        self.assertEqual(statut, '200 OK', sortie)
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual((cfg['mail']['host'], cfg['mail']['port'], cfg['mail']['security'], cfg['mail']['username']), ('imap.example.test', 993, 'ssl', ADRESSE))
        self.assertEqual((cfg['smtp']['host'], cfg['smtp']['port']), ('smtp.example.test', 465))
        self.assertEqual(cfg['mail']['drafts'], 'Drafts')
        self.assertEqual(cfg['mail'].get('authentification', 'mot_de_passe'), 'mot_de_passe')
        self.assertEqual(read_secret(cfg['mail']['password_file']), MDP)
        self.assertNotIn(MDP, self.tout_le_stockage().replace(Path(cfg['mail']['password_file']).read_text(encoding='utf-8'), ''))
        self.assertNotIn(MDP, brut['body'])
        # révision périmée : 409, rien de réécrit
        statut2, sortie2, _ = self.appel('enregistrer', {'essai': out['essai'], 'mot_de_passe': MDP, 'revision': self.revision() - 1, 'remplacer': True,
                                                         'cle': 'cle-enregistrer-0002'})
        self.assertEqual(statut2, '409 Conflict', sortie2)

    def test_enregistrer_sans_test_reussi_refuse(self):
        self.serveurs(mdp_imap='autre-mot-de-passe')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_mot_de_passe_refuse')
        statut, sortie, _ = self.appel('enregistrer', {'essai': out['essai'], 'mot_de_passe': MDP, 'revision': self.revision(), 'remplacer': True,
                                                       'cle': 'cle-enregistrer-0003'})
        self.assertEqual(sortie['error'], 'autoconfig_essai_non_reussi')
        self.assertEqual(json.loads(self.config.read_text(encoding='utf-8'))['mail']['host'], 'mail.example.test')

    def test_mot_de_passe_refuse_arrete_avant_l_envoi(self):
        imap, smtp = self.serveurs(mdp_imap='autre-mot-de-passe')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual((out['error'], out['etape']), ('autoconfig_mot_de_passe_refuse', 'imap'))
        self.assertEqual(smtp.connexions, 0, 'mot de passe envoyé à un autre serveur après un refus')
        self.assertIn('manuel', out)
        self.assertEqual(out['manuel']['mail.host'], 'imap.example.test')
        self.assertNotIn('password', json.dumps(out['manuel']))

    def test_certificat_invalide_aucun_mot_de_passe(self):
        imap, smtp = self.serveurs(imap_cert='autre.example.test')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_certificat_invalide')
        self.assertEqual(imap.identifiants, [])
        self.assertNotIn('LOGIN', imap.journal)

    def test_autorite_inconnue_refusee(self):
        imap, _ = self.serveurs()
        ac.CONTEXTE_TLS = faux.contexte_client(faux.autorite(['imap.example.test'])[0])   # autre autorité : certificat non reconnu
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_certificat_invalide')
        self.assertEqual(imap.identifiants, [])

    def test_starttls_absent_jamais_de_mot_de_passe_en_clair(self):
        imap = faux.FauxIMAP(None, False, ADRESSE, MDP)
        self.addCleanup(imap.arreter)
        ac.REDIRECTIONS[('imap.example.test', 143)] = ('127.0.0.1', imap.port)
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig(
            'imap.example.test', 'smtp.example.test', socket_imap='STARTTLS', port_imap=143)
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_chiffrement_absent')
        self.assertEqual(imap.identifiants, [])

    def test_starttls_reussi(self):
        imap = faux.FauxIMAP(self.certs['imap.example.test'], False, ADRESSE, MDP)
        smtp = faux.FauxSMTP(self.certs['smtp.example.test'], False, MDP)
        for s in (imap, smtp):
            self.addCleanup(s.arreter)
        ac.REDIRECTIONS.update({('imap.example.test', 143): ('127.0.0.1', imap.port), ('smtp.example.test', 587): ('127.0.0.1', smtp.port)})
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig(
            'imap.example.test', 'smtp.example.test', socket_imap='STARTTLS', port_imap=143, socket_smtp='STARTTLS', port_smtp=587)
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertTrue(out['ok'], out)
        self.assertEqual(out['imap']['securite'], 'STARTTLS')
        self.assertTrue(all(c for _, _, c in imap.identifiants + smtp.identifiants))
        self.assertLess(imap.journal.index('STARTTLS'), imap.journal.index('LOGIN'))

    def test_mot_de_passe_d_application_exige(self):
        self.serveurs(mdp_imap='autre', imap={'refus': '[ALERT] Application-specific password required: https://support.example.test'})
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_mot_de_passe_application')

    def test_connexion_par_mot_de_passe_desactivee(self):
        self.serveurs(imap={'logindisabled': True})
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_mot_de_passe_desactive')
        self.serveurs(mdp_smtp='autre', smtp={'refus': '535 5.7.139 Authentication unsuccessful, SmtpClientAuthentication is disabled for the Tenant.'})
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual((out['error'], out['etape']), ('autoconfig_mot_de_passe_desactive', 'smtp'))

    def test_serveur_injoignable(self):
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})   # aucun faux serveur : nom non résolu (réseau bloqué)
        self.assertEqual(out['error'], 'autoconfig_serveur_injoignable')

    def test_gmail_renvoie_vers_le_mot_de_passe_d_application(self):
        imap = faux.FauxIMAP(self.certs['imap.example.test'], True, ADRESSE, 'autre', refus='[AUTHENTICATIONFAILED] Invalid credentials (Failure)')
        self.addCleanup(imap.arreter)
        self.resolveur.mx_table = {'example.test': [(1, 'smtp.google.com')]}
        d = ac.decouvrir(self.desk, ADRESSE)
        self.assertEqual(d['genre'], 'google')
        d['imap'] = [ac.candidat('imap.example.test', 993, 'ssl', 'dns')]
        ac.REDIRECTIONS[('imap.example.test', 993)] = ('127.0.0.1', imap.port)
        with self.assertRaises(Stop) as ctx:
            ac.tester(d, ADRESSE, MDP)
        self.assertEqual(str(ctx.exception), 'autoconfig_mot_de_passe_application')
        liens = ac._liens('/p', d, 'autoconfig_mot_de_passe_application')
        self.assertIn('/p/parametres?rubrique=connexions#gmail56103', [l['href'] for l in liens])

    def test_cible_srv_hors_domaine_confirmation_avant_tout_envoi(self):
        imap = faux.FauxIMAP(self.certs['mail.example.test'], True, ADRESSE, MDP)
        smtp = faux.FauxSMTP(self.certs['mail.example.test'], True, MDP)
        for s in (imap, smtp):
            self.addCleanup(s.arreter)
        ac.REDIRECTIONS.update({('mail.example.test', 993): ('127.0.0.1', imap.port), ('mail.example.test', 465): ('127.0.0.1', smtp.port)})
        self.resolveur.srv_table = {'_imaps._tcp.cabinet-durand.example.test': [(0, 1, 993, 'mail.example.test')],
                                    '_submissions._tcp.cabinet-durand.example.test': [(0, 1, 465, 'mail.example.test')]}
        adresse = 'claire@cabinet-durand.example.test'
        imap.utilisateur = adresse
        _, out, _ = self.appel('trouver', {'adresse': adresse, 'mot_de_passe': MDP})
        self.assertEqual((out['resultat'], out['hotes']), ('a_confirmer', ['mail.example.test']))
        self.assertEqual((imap.connexions, smtp.connexions), (0, 0))
        _, out, _ = self.appel('trouver', {'adresse': adresse, 'mot_de_passe': MDP, 'confirmer': ['mail.example.test']})
        self.assertTrue(out['ok'], out)
        self.assertEqual(out['imap']['origine'], 'DNS')

    def test_jeton_seulement_jamais_de_mot_de_passe(self):
        imap, _ = self.serveurs()
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test', auth='OAuth2')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['error'], 'autoconfig_mot_de_passe_desactive')
        self.assertEqual(imap.connexions, 0)


# ------------------------------------------------------------------------------------------------ Microsoft : renvoi vers la connexion Microsoft (S2)
class Microsoft(Base):
    def test_outlook_com_aucun_mot_de_passe_essaye(self):
        with patch.object(ac, 'essayer_imap', side_effect=AssertionError('connexion IMAP')), patch.object(ac, 'essayer_smtp', side_effect=AssertionError('SMTP')):
            statut, out, brut = self.appel('trouver', {'adresse': 'durand.essai' + A + 'outlook.com', 'mot_de_passe': MDP})
        self.assertEqual((statut, out['resultat'], out['error']), ('200 OK', 'microsoft', 'autoconfig_microsoft'))
        self.assertEqual(out['microsoft'], '/p/parametres?rubrique=connexions#messagerie56120')
        self.assertEqual((out['imap']['host'], out['smtp']['host']), ('outlook.office365.com', 'smtp-mail.outlook.com'))
        self.assertNotIn(MDP, brut['body'])

    def test_microsoft_365_par_mx_puis_preparer(self):
        self.resolveur.mx_table = {'example.test': [(0, 'example-test.mail.protection.outlook.com')]}
        with patch.object(ac, 'essayer_imap', side_effect=AssertionError('connexion IMAP')):
            _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': ''})
        self.assertEqual(out['resultat'], 'microsoft')
        avant = json.loads(self.config.read_text(encoding='utf-8'))['mail'].get('password_file')
        statut, sortie, _ = self.appel('preparer-microsoft', {'essai': out['essai'], 'revision': self.revision(), 'remplacer': True, 'cle': 'cle-microsoft-001'})
        self.assertEqual(statut, '200 OK', sortie)
        self.assertEqual(sortie['aller'], '/parametres?rubrique=connexions#messagerie56120')
        cfg = json.loads(self.config.read_text(encoding='utf-8'))
        self.assertEqual((cfg['mail']['host'], cfg['mail']['username'], cfg['mail']['authentification']), ('outlook.office365.com', ADRESSE, 'microsoft'))
        self.assertEqual((cfg['smtp']['host'], cfg['smtp']['security']), ('smtp.office365.com', 'starttls'))
        self.assertEqual(cfg['mail'].get('password_file'), avant, 'secret touché')
        from agent import messagerie_microsoft56120 as mm
        self.assertEqual(mm.boite(self.desk.c), ADRESSE)
        self.assertEqual(mm.avertissements(self.desk.c), [])

    def test_preparer_microsoft_refuse_un_essai_ordinaire(self):
        ident = ac._noter(self.desk, ADRESSE, {'domaine': 'example.test', 'etapes': []}, 'ok', {'imap': {}, 'smtp': {}})
        _, sortie, _ = self.appel('preparer-microsoft', {'essai': ident, 'revision': self.revision(), 'remplacer': True, 'cle': 'cle-microsoft-002'})
        self.assertEqual(sortie['error'], 'autoconfig_essai_non_microsoft')

    def test_remplacer_exige(self):
        _, out, _ = self.appel('trouver', {'adresse': 'durand.essai' + A + 'outlook.com'})
        statut, sortie, _ = self.appel('preparer-microsoft', {'essai': out['essai'], 'revision': self.revision(), 'cle': 'cle-microsoft-003'})
        self.assertEqual(sortie['error'], 'messagerie_existante_remplacer')


# ------------------------------------------------------------------------------------------------ routes, droits, écrans
class Routes(Base):
    def test_droits(self):
        for route in ac.ROUTES_POST:
            self.assertTrue(allowed('administrateur', 'POST', '/api440/' + ac.PREFIXE + route))
            self.assertFalse(allowed('avocat', 'POST', '/api440/' + ac.PREFIXE + route))
            self.assertFalse(allowed('assistant', 'POST', '/api440/' + ac.PREFIXE + route))
            self.assertTrue(ac.allowed('administrateur', 'POST', ac.PREFIXE + route))
            self.assertFalse(ac.allowed('administrateur', 'GET', ac.PREFIXE + route))
        statut, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP}, role='avocat')
        self.assertEqual((statut, out['error']), ('403 Forbidden', 'role_insuffisant'))
        env = {**self.env, 'HTTP_X_AXIORHUB_USER': 'avocat@example.test', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}
        out = ac.api(env, self.desk, {'origin': ORIGINE, 'csrf': JETON}, '/p', ac.PREFIXE + 'trouver', {}, 'GET')
        self.assertEqual(out['status'], '404 Not Found')

    def test_refus_lisibles(self):
        for corps, code in (({'adresse': 'pas-une-adresse'}, 'autoconfig_adresse_invalide'), ({'adresse': 'x' + A + '127.0.0.1'}, 'autoconfig_adresse_invalide'),
                            ({'adresse': 'x' + A + 'localhost'}, 'autoconfig_adresse_invalide')):
            statut, out, _ = self.appel('trouver', corps)
            self.assertEqual(out['error'], code)
            self.assertTrue(out['message'] and '_' not in out['message'])
        _, out, _ = self.appel('enregistrer', {'essai': 'inconnu', 'mot_de_passe': MDP, 'revision': 0})
        self.assertEqual(out['error'], 'cle_idempotence_requise')
        statut, out, _ = self.appel('enregistrer', {'essai': 'inconnu', 'mot_de_passe': MDP, 'revision': 0, 'cle': 'cle-inconnue-0001'})
        self.assertEqual((statut, out['error']), ('404 Not Found', 'autoconfig_essai_inconnu'))
        for code in ac.MESSAGES:
            self.assertTrue(ac.message(code))

    def test_mot_de_passe_requis_hors_microsoft(self):
        self.lecteur.pages['https://autoconfig.example.test/mail/config-v1.1.xml'] = faux.xml_autoconfig('imap.example.test', 'smtp.example.test')
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE})
        self.assertEqual(out['error'], 'autoconfig_mot_de_passe_requis')

    def test_essai_sans_secret(self):
        _, out, _ = self.appel('trouver', {'adresse': ADRESSE, 'mot_de_passe': MDP})
        self.assertEqual(out['resultat'], 'echec')
        self.assertNotIn(MDP, '\n'.join(self.desk.db.iterdump()))

    def test_section_administrateur_et_avocat(self):
        html = ac.section_html(self.desk, '/p', 'admin@example.test', 'administrateur', self.env)
        for morceau in ('id="autoconfig56120"', 'Trouver et tester', 'name="mot_de_passe"', '/p/static/v56120-autoconfig.js', 'Mozilla'):
            self.assertIn(morceau, html)
        self.assertNotIn('value="%s"' % MDP, html)
        self.assertIn('Remplacer la messagerie actuelle', html)
        html = ac.section_html(self.desk, '/p', 'avocat@example.test', 'avocat', self.env)
        self.assertNotIn('<form', html)
        self.assertIn('réservé', html.replace('Réglage du cabinet : demandez à l’administrateur de le faire.', 'réservé'))

    def test_carte_du_guide(self):
        from agent import guide5631
        self.assertTrue(guide5631._carte_disponible('autoconfig'))
        html = guide5631._carte('autoconfig', self.desk, self.env, '/p', True, 'admin@example.test')
        self.assertIn('id="autoconfig56120"', html)
        self.assertIn('data-ac120-guide="1"', html)

    def test_table_complete_et_sources(self):
        for f in ac.FOURNISSEURS:
            self.assertIn(f['id'], ac.SOURCES)
            for h, p, s in f['imap'] + f['smtp']:
                self.assertTrue(ac.HOTE.fullmatch(h) and s in ac.SECURITES and p in (993, 465, 587))
        noms = {f['id'] for f in ac.FOURNISSEURS}
        self.assertTrue({'avocatfr', 'gmail', 'microsoft365', 'outlookcom', 'ovh', 'orange', 'free', 'infomaniak', 'gandi', 'icloud', 'yahoo', 'gmx'} <= noms)


if __name__ == '__main__':
    unittest.main()

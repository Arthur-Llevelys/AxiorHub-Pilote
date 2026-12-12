"""5.6.120 (lot S2) : messagerie Microsoft 365 / Outlook.com sans mot de passe — IMAP et SMTP par jeton (SASL XOAUTH2).

Faux Microsoft (point de jeton) et faux serveurs SMTP / IMAP qui exigent XOAUTH2 (``faux_xoauth2_56120`` : vrais échanges sur 127.0.0.1).
Tout autre appel réseau fait échouer le test. Données fictives (example.test) ; identifiant client fictif."""
import io
import json
import logging
from email.message import EmailMessage
from pathlib import Path
import socket
import time
import types
import unittest
from unittest.mock import patch

from agent import messagerie_microsoft56120 as mm, messagerie_microsoft_web56120 as mw, microsoft56103 as ms, send490
from agent.common import Stop
from agent.desk import Desk
from agent.mailbox import Mailbox
import faux_xoauth2_56120 as faux
import test_agent as fixtures

CLIENT = '00000000-0000-4000-8000-0000000000b2'
BOITE = 'cabinet@example.test'
AUTRE = 'durand@example.test'


class Base(unittest.TestCase):
    mode = 'microsoft'

    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.horloge = [time.time()]
        self.idp = faux.FauxIdentite(lambda: self.horloge[0])
        self.smtp = faux.FauxSMTP(self.idp)
        self.addCleanup(self.smtp.arreter)
        self.imap = faux.FauxIMAP(self.idp)
        self.addCleanup(self.imap.arreter)
        c = self.f.c
        c['microsoft56103'] = {'client_id': CLIENT}
        c['mail'].update({'host': 'outlook.office365.com', 'port': 993, 'username': BOITE, 'authentification': self.mode,
                          '_state_dir': c['state_dir'], 'smtp': {'host': 'smtp.office365.com', 'port': 587, 'security': 'starttls', 'enabled': True}})
        self.desk = Desk(c)
        self.addCleanup(self.desk.db.close)
        send490.ensure_schema(self.desk)
        bloque = AssertionError('appel réseau non simulé')
        fabrique = self.smtp.fabrique()
        resoudre = socket.getaddrinfo

        def local_seulement(hote, *a, **k):   # aucune connexion hors de la machine, quel que soit le chemin (smtplib, imaplib, HTTP)
            if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
                raise AssertionError('connexion réseau hors banc refusée : %s' % hote)
            return resoudre(hote, *a, **k)
        for p in (patch.object(ms, 'TRANSPORT', self.idp), patch.object(ms, 'HORLOGE', lambda: self.horloge[0]),
                  patch('agent.mailbox.imaplib.IMAP4_SSL', self.imap.classe()), patch.object(send490, 'smtp_factory', fabrique),
                  patch.object(mm, 'FABRIQUE_SMTP', fabrique), patch('socket.getaddrinfo', local_seulement),
                  patch('agent.common.HTTP.request', side_effect=bloque), patch('agent.cloud5688.CloudHTTP.call', side_effect=bloque)):
            p.start()
            self.addCleanup(p.stop)

    def relier(self, compte=BOITE, caps=('lecture', 'envoi')):
        depart = mm.demarrer_pkce(self.desk, 'admin', list(caps), 50123)
        return mm.terminer_pkce(self.desk, self.idp.consentir(depart['url'], compte))

    def courriel(self):
        msg = EmailMessage()
        msg['From'] = 'Maître Exemple <%s>' % BOITE
        msg['To'] = 'client@example.test'
        msg['Subject'] = 'DOS-001 — point sur la procédure'
        msg.set_content('Bonjour, message fictif du dossier DOS-001 (DURAND).')
        return types.SimpleNamespace(msg=msg, uid='5', uidvalidity='7')

    def envoyer(self):
        return send490._deliver(self.desk, self.courriel(), 'DOS-001', ['client@example.test'], 'empreinte-%d' % len(self.smtp.messages))

    def jetons_emis(self):
        return [j for j in list(self.idp.acces) + list(self.idp.renouvellements)]


# ------------------------------------------------------------------------------------------------ connexion
class Connexion(Base):
    def test_S01_portees_exchange_seules_et_compte_de_la_boite(self):
        depart = mm.demarrer_pkce(self.desk, 'admin', ['lecture', 'envoi'], 50123)
        from urllib.parse import parse_qs, urlsplit
        q = {k: v[0] for k, v in parse_qs(urlsplit(depart['url']).query).items()}
        portees = q['scope'].split()
        self.assertIn(faux.SMTP_SEND, portees)
        self.assertIn(faux.IMAP_ALL, portees)
        self.assertFalse([p for p in portees if p.lower() in ('user.read', 'mail.readwrite', 'mail.send') or 'graph.microsoft.com' in p])
        self.assertEqual(q['login_hint'], BOITE)
        self.assertEqual(q['code_challenge_method'], 'S256')
        out = mm.terminer_pkce(self.desk, self.idp.consentir(depart['url'], BOITE))
        self.assertEqual(out['connexion']['etat'], 'active')
        self.assertEqual(sorted(out['capacites']), ['envoi', 'lecture'])
        self.assertEqual(self.idp.demandes[-1][0], 'authorization_code')
        self.assertEqual(len(faux.ressources(self.idp.demandes[-1][1])), 1)   # échange du code : une seule ressource

    def test_S02_compte_relie_different_refuse(self):
        with self.assertRaises(Stop) as ctx:
            self.relier(compte=AUTRE)
        self.assertEqual(str(ctx.exception), 'messagerie56120_compte_different')
        self.assertIn('boîte réglée', mm.MESSAGES['messagerie56120_compte_different'])
        row = mm.connexion(self.desk, BOITE)
        self.assertNotEqual(row['etat'], 'active')
        self.assertFalse(mm._vault(self.desk, row['id'], 'access').exists())
        self.assertFalse(mm._vault(self.desk, row['id'], 'refresh').exists())

    def test_S03_portee_interdite_accordee_refusee(self):
        for en_plus in ('https://outlook.office.com/Mail.Send', 'https://outlook.office.com/EWS.AccessAsUser.All', 'Mail.Send'):
            self.idp.portees_en_plus = [en_plus]
            with self.assertRaises(Stop) as ctx:
                self.relier()
            self.assertEqual(str(ctx.exception), 'messagerie56120_portee_interdite_accordee')
        self.assertNotEqual(mm.connexion(self.desk, BOITE)['etat'], 'active')

    def test_S04_mail_send_toujours_refuse(self):
        self.assertIn('mail.send', mm.INTERDITES)
        self.assertIn('mail.send', ms.INTERDITES)
        self.assertNotIn('smtp.send', mm.INTERDITES)
        self.assertIn('smtp.send', ms.INTERDITES)
        for caps in (['courrier'], ['envoi_graph'], []):
            with self.assertRaises(Stop):
                mm.portees(caps)
        with self.assertRaises(Stop):
            mm._controler_accordees('https://outlook.office.com/SMTP.Send https://graph.microsoft.com/Mail.Send')

    def test_S05_connexion_graph_refuse_les_portees_exchange(self):
        """Une connexion Graph ordinaire (microsoft56103) refuse SMTP.Send et IMAP.AccessAsUser.All, nues ou préfixées."""
        import test_v56103_microsoft as t103
        graphe = t103.FauxMicrosoft()
        with patch.object(ms, 'TRANSPORT', graphe):
            for en_plus in (faux.SMTP_SEND, faux.IMAP_ALL, 'SMTP.Send'):
                graphe.portees_en_plus = [en_plus]
                depart = ms.demarrer_pkce(self.desk, 'claire@example.test', ['courrier'], 50124)
                with self.assertRaises(Stop) as ctx:
                    ms.terminer_pkce(self.desk, graphe.consentir(depart['url'], 'claire.durand@example.test'))
                self.assertEqual(str(ctx.exception), 'microsoft56103_portee_interdite_accordee')
        self.assertEqual(ms.interdites([faux.SMTP_SEND, faux.IMAP_ALL, 'Mail.ReadWrite']), {'smtp.send', 'imap.accessasuser.all'})

    def test_S06_code_appareil_serveur(self):
        depart = mm.demarrer_appareil(self.desk, 'admin', ['envoi'])
        self.assertEqual(depart['mode'], 'appareil')
        portees = self.idp.demandes[-1][1]
        self.assertIn(faux.SMTP_SEND, portees)
        self.assertNotIn(faux.IMAP_ALL, portees)
        code = [k for k in self.idp.appareils][-1]
        self.idp.appareils[code]['reponses'] = ['authorization_pending', 'ok:' + BOITE]
        self.horloge[0] += 6
        self.assertEqual(mm.sonder_appareil(self.desk, depart['flux'])['etat'], 'en_attente')
        self.horloge[0] += 6
        out = mm.sonder_appareil(self.desk, depart['flux'])
        self.assertEqual(out['etat'], 'accepte')
        self.assertEqual(mm.capacites(mm.connexion(self.desk, BOITE)), ['envoi'])

    def test_S07_retour_rejoue_refuse(self):
        depart = mm.demarrer_pkce(self.desk, 'admin', ['lecture'], 50123)
        args = self.idp.consentir(depart['url'], BOITE)
        mm.terminer_pkce(self.desk, args)
        with self.assertRaises(Stop) as ctx:
            mm.terminer_pkce(self.desk, args)
        self.assertEqual(str(ctx.exception), 'messagerie56120_etat_invalide')


# ------------------------------------------------------------------------------------------------ envoi et lecture par jeton
class Envoi(Base):
    def test_S10_envoi_complet_par_jeton(self):
        self.relier()
        out = self.envoyer()
        self.assertTrue(out['sent'])
        self.assertTrue(out['copy_saved'])
        self.assertEqual(len(self.smtp.messages), 1)
        self.assertEqual(self.smtp.messages[0]['compte'], BOITE)
        self.assertIn('AUTH XOAUTH2', self.smtp.journal)
        self.assertNotIn('AUTH LOGIN', self.smtp.journal)
        self.assertNotIn('AUTH PLAIN', self.smtp.journal)
        self.assertEqual(self.smtp.hotes, ['smtp.office365.com'])
        self.assertTrue(self.imap.ajouts and self.imap.ajouts[0]['boite'] == 'Sent')       # copie dans Envoyés, par XOAUTH2 aussi
        self.assertNotIn('LOGIN', self.imap.journal)
        statut = self.desk.db.execute('SELECT status FROM send_log490 ORDER BY id DESC LIMIT 1').fetchone()[0]
        self.assertEqual(statut, 'envoye')

    def test_S11_jeton_expire_renouvele_avant_envoi_sans_portee_graph(self):
        self.relier()
        self.horloge[0] += 3600 + 10                     # jeton d'accès expiré (chez Microsoft aussi)
        avant = len(self.idp.demandes)
        self.envoyer()
        renouv = [d for d in self.idp.demandes[avant:] if d[0] == 'refresh_token']
        self.assertEqual(len(renouv), 1)
        portees = renouv[0][1]
        self.assertEqual(sorted(portees), sorted(['offline_access', faux.IMAP_ALL, faux.SMTP_SEND]))
        self.assertFalse([p for p in portees if 'graph' in p.lower() or p.lower() in ('user.read', 'openid')])
        self.assertEqual(self.smtp.essais[0][0], True)    # premier essai d'authentification réussi : renouvelé AVANT l'envoi
        self.assertEqual(len(self.smtp.messages), 1)

    def test_S12_invalid_grant_a_reconnecter_zero_envoi(self):
        for erreur in ('invalid_grant', 'interaction_required'):
            with self.subTest(erreur=erreur):
                self.relier()
                self.horloge[0] += 3600 + 10
                self.idp.erreur_renouvellement = erreur
                connexions = self.smtp.connexions
                with self.assertRaises(Stop) as ctx:
                    self.envoyer()
                self.assertEqual(str(ctx.exception), 'messagerie56120_reconnexion_requise')
                self.assertEqual(self.smtp.connexions, connexions)   # aucune connexion au serveur d'envoi
                self.assertEqual(self.smtp.messages, [])
                self.assertEqual(mm.connexion(self.desk, BOITE)['etat'], 'a_reconnecter')
                statut = self.desk.db.execute('SELECT status FROM send_log490 ORDER BY id DESC LIMIT 1').fetchone()[0]
                self.assertEqual(statut, 'echec')                   # jamais « à vérifier » : rien n'est parti
                with self.assertRaises(Stop) as ctx2:
                    Mailbox(self.desk.c['mail'])
                self.assertEqual(str(ctx2.exception), 'messagerie56120_reconnexion_requise')
                self.idp.erreur_renouvellement = ''
                mm.deconnecter(self.desk)

    def test_S13_refus_smtp_jamais_incertain(self):
        self.relier()
        self.idp.revoquer_tout()                     # jetons refusés par le serveur, renouvellement possible
        self.idp.erreur_renouvellement = 'invalid_grant'
        with self.assertRaises(Stop) as ctx:
            self.envoyer()
        self.assertEqual(str(ctx.exception), 'messagerie56120_reconnexion_requise')
        self.assertEqual(self.smtp.messages, [])
        self.assertNotIn('MAIL', self.smtp.journal)
        self.idp.erreur_renouvellement = ''
        mm.deconnecter(self.desk)
        self.relier()
        self.smtp.auth_desactive = True
        with self.assertRaises(Stop) as ctx:
            self.envoyer()
        self.assertEqual(str(ctx.exception), 'messagerie56120_smtp_auth_desactive')
        statuts = [r[0] for r in self.desk.db.execute('SELECT status FROM send_log490')]
        self.assertNotIn('a_verifier', statuts)
        self.assertEqual(self.smtp.messages, [])

    def test_S14_refus_puis_jeton_neuf_une_seule_fois(self):
        self.relier()
        self.idp.revoquer_tout()                     # le serveur refuse le jeton en cache ; un jeton neuf passe
        self.envoyer()
        self.assertEqual([ok for ok, _ in self.smtp.essais], [False, True])
        self.assertEqual(len(self.smtp.messages), 1)

    def test_S15_lecture_imap_par_jeton(self):
        self.relier(caps=('lecture',))
        box = Mailbox(self.desk.c['mail'])
        try:
            statut, dossiers = box.conn.list()
        finally:
            box.close()
        self.assertEqual(statut, 'OK')
        self.assertIn('AUTHENTICATE', self.imap.journal)
        self.assertNotIn('LOGIN', self.imap.journal)
        self.assertEqual(self.imap.essais, [(True, BOITE)])
        with self.assertRaises(Stop) as ctx:          # envoi non accordé
            self.envoyer()
        self.assertEqual(str(ctx.exception), 'messagerie56120_capacite_non_accordee')

    def test_S16_jeton_jamais_remis_a_un_autre_serveur(self):
        self.relier()
        self.desk.c['mail']['smtp']['host'] = 'smtp.example.test'
        with self.assertRaises(Stop) as ctx:
            self.envoyer()
        self.assertEqual(str(ctx.exception), 'messagerie56120_hote_non_microsoft')
        self.assertEqual(self.smtp.connexions, 0)
        cfg = {**self.desk.c['mail'], 'host': 'imap.example.test'}
        with self.assertRaises(Stop) as ctx:
            Mailbox(cfg)
        self.assertEqual(str(ctx.exception), 'messagerie56120_hote_non_microsoft')
        self.assertEqual(self.imap.essais, [])

    def test_S17_tests_depuis_parametres_sans_envoi(self):
        self.relier()
        lecture = mm.tester_lecture(self.desk)
        self.assertTrue(lecture['ok'])
        envoi = mm.tester_envoi(self.desk)
        self.assertEqual(envoi['messages_envoyes'], 0)
        for cmd in ('MAIL', 'RCPT', 'DATA'):
            self.assertNotIn(cmd, self.smtp.journal)
        self.assertIn('AUTH XOAUTH2', self.smtp.journal)
        self.assertEqual(self.smtp.messages, [])

    def test_S18_aucun_jeton_dans_base_journal_ou_erreur(self):
        flux = io.StringIO()
        gestion = logging.StreamHandler(flux)
        racine = logging.getLogger()
        racine.addHandler(gestion)
        ancien = racine.level
        racine.setLevel(logging.DEBUG)
        self.addCleanup(lambda: (racine.removeHandler(gestion), racine.setLevel(ancien)))
        self.relier()
        self.envoyer()
        self.horloge[0] += 3700
        self.envoyer()
        erreurs = []
        self.idp.erreur_renouvellement = 'invalid_grant'
        self.horloge[0] += 3700
        try:
            self.envoyer()
        except Stop as ex:
            erreurs.append(str(ex) + ' ' + mm.MESSAGES.get(str(ex), ''))
        self.desk.db.commit()
        base = '\n'.join(self.desk.db.iterdump())
        jetons = self.jetons_emis()
        self.assertTrue(jetons)
        for j in jetons:
            self.assertNotIn(j, base)
            self.assertNotIn(j, flux.getvalue())
            self.assertNotIn(j, ' '.join(erreurs))
        audit = [r[0] for r in self.desk.db.execute('SELECT data FROM audit')]
        for j in jetons:
            self.assertFalse(any(j in a for a in audit))
        # le coffre est chiffré : aucun jeton en clair dans ses fichiers
        for fichier in Path(self.desk.c['state_dir'], 'vault', 'messagerie56120').rglob('*'):
            if fichier.is_file():
                contenu = fichier.read_text(encoding='utf-8', errors='replace')
                self.assertFalse(any(j in contenu for j in jetons))


# ------------------------------------------------------------------------------------------------ avertissement et écran
class Avertissement(Base):
    mode = 'mot_de_passe'

    def test_S20_avertissement_smtp_office365_par_mot_de_passe(self):
        liste = mm.avertissements(self.desk.c)
        self.assertEqual([a['cle'] for a in liste], ['smtp', 'imap'])
        self.assertIn('Microsoft coupe cet envoi par mot de passe fin décembre 2026 : passer à la connexion Microsoft', liste[0]['texte'])
        html = mm.avertissement_html(self.desk, '/p')
        self.assertIn('Se connecter avec Microsoft pour la messagerie', html)
        self.assertIn('SmtpClientAuthenticationDisabled $false', html)
        self.assertIn('/p/parametres?rubrique=connexions#messagerie56120', html)
        self.desk.c['mail']['smtp']['host'] = 'smtp-mail.outlook.com'
        self.assertIn('smtp', [a['cle'] for a in mm.avertissements(self.desk.c)])

    def test_S21_aucun_avertissement_pour_un_autre_hote_ou_en_mode_microsoft(self):
        self.desk.c['mail']['smtp']['host'] = 'smtp.example.test'
        self.desk.c['mail']['host'] = 'imap.example.test'
        self.assertEqual(mm.avertissements(self.desk.c), [])
        self.assertEqual(mm.avertissement_html(self.desk, '/p'), '')
        self.desk.c['mail'].update({'host': 'outlook.office365.com', 'authentification': 'microsoft'})
        self.desk.c['mail']['smtp']['host'] = 'smtp.office365.com'
        self.assertEqual(mm.avertissements(self.desk.c), [])

    def test_S22_mode_mot_de_passe_inchange(self):
        """Mode par défaut : le mot de passe est lu comme avant ; aucun appel à Microsoft."""
        secret = Path(self.f.base) / 'smtp.pw'
        secret.write_text('x')
        secret.chmod(0o600)
        self.desk.c['mail'].pop('authentification')
        self.desk.c['mail']['smtp'].update({'host': 'smtp.example.test', 'password_file': str(secret)})
        cfg = send490.smtp_config(self.desk)
        self.assertEqual(cfg['authentification'], 'mot_de_passe')
        self.assertNotIn('_state_dir', cfg)
        with self.assertRaises(Stop):           # le faux serveur refuse AUTH LOGIN (authentification de base) : échec franc, jamais incertain
            self.envoyer()
        self.assertIn('AUTH LOGIN', self.smtp.journal)
        self.assertEqual(self.idp.appels, [])

    def test_S23_reglage_valide(self):
        self.assertEqual(mm.valider_reglage('microsoft'), 'microsoft')
        self.assertEqual(mm.valider_reglage(''), 'mot_de_passe')
        with self.assertRaises(Stop):
            mm.valider_reglage('basique')


class Ecran(Base):
    def test_S30_section_et_routes(self):
        html = mw.section_html(self.desk, '/p', 'admin', 'administrateur', {'REMOTE_ADDR': '127.0.0.1'})
        self.assertIn('id="messagerie56120"', html)
        self.assertIn('Se connecter avec Microsoft pour la messagerie', html)
        self.assertNotIn('Tester l’envoi', html)            # pas encore reliée
        self.relier()
        html = mw.section_html(self.desk, '/p', 'admin', 'administrateur', {'REMOTE_ADDR': '127.0.0.1'})
        self.assertIn('Tester la lecture', html)
        self.assertIn('Tester l’envoi', html)
        self.assertIn('data-mm120-etat="active"', html)
        self.assertIn('réservé à l’administrateur', mw.section_html(self.desk, '/p', 'avocat', 'avocat'))
        self.assertTrue(mw.allowed('administrateur', 'POST', 'm56120/messagerie/tester/envoi'))
        self.assertFalse(mw.allowed('avocat', 'POST', 'm56120/messagerie/tester/envoi'))
        self.assertFalse(mw.allowed('administrateur', 'GET', 'm56120/messagerie/connexion'))
        with patch('agent.web567.actor', return_value=('admin', 'administrateur')):
            out = mw.api({}, self.desk, {}, '/p', 'm56120/messagerie/etat', {}, 'GET')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        corps = json.loads(out['body'])
        self.assertEqual(corps['connexion']['etat'], 'active')
        for j in self.jetons_emis():
            self.assertNotIn(j, out['body'])

    def test_S31_mode_microsoft_exige_une_connexion_complete(self):
        with self.assertRaises(Stop) as ctx:
            mw.changer_mode(self.desk, {}, 'microsoft')
        self.assertEqual(str(ctx.exception), 'messagerie56120_mode_non_pret')
        self.relier(caps=('lecture',))                 # l'envoi est réglé chez Microsoft mais non accordé
        self.assertFalse(mm.pret_pour_microsoft(self.desk))
        mm.deconnecter(self.desk)
        self.relier()
        self.assertTrue(mm.pret_pour_microsoft(self.desk))
        with self.assertRaises(Stop):
            mw.changer_mode(self.desk, {}, 'autre')

    def test_S32_deconnexion_efface_les_jetons_locaux(self):
        self.relier()
        row = mm.connexion(self.desk, BOITE)
        self.assertTrue(mm._vault(self.desk, row['id'], 'refresh').exists())
        out = mm.deconnecter(self.desk)
        self.assertEqual(out['connexion']['etat'], 'deconnectee')
        self.assertFalse(mm._vault(self.desk, row['id'], 'refresh').exists())
        self.assertFalse(mm._vault(self.desk, row['id'], 'access').exists())
        with self.assertRaises(Stop) as ctx:
            self.envoyer()
        self.assertEqual(str(ctx.exception), 'messagerie56120_non_connecte')


if __name__ == '__main__':
    unittest.main()

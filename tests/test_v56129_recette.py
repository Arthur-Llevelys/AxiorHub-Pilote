"""5.6.129 (lot B, étape 6) : recette de bout en bout de la messagerie multicomptes, par les routes de l'écran (``web440.api``).

Un parcours complet par matrice du dossier technique (§ 11.2) : B1 trois comptes, mêmes numéros, panne isolée ; B2 répondre depuis le compte
qui a reçu, bonne identité, aucune fuite de copie cachée ; B3 réglages de plein écran indépendants ; B4 Sieve existant préservé ; B5 clé
absente : rien ne part ; B6 IA désactivée : aucun appel ; B7 résultat SMTP ambigu : jamais de second envoi ; M1 migration répétée sans
perte ni doublon. Les détails de chaque point sont éprouvés dans test_v56129_comptes, _envoi, _interface et _etape5 ; ici, le chemin
entier tel que l'écran l'emprunte. Faux IMAP, faux SMTP, faux ManageSieve ; adresses fictives en .test ; aucun réseau extérieur.
"""
from email import policy
from email.message import EmailMessage
import time
import unittest
from unittest.mock import patch

from agent import comptes56129 as CP, envoi56106 as E, sieve56127 as V, web440
from fake_imap440 import FakeIMAP
from faux_sieve56127 import FauxSieve
from test_v490 import FakeSMTP
from test_v56106_envoi import Base as FileBase
from test_v56129_envoi import ADRESSE, COMPTE, SmtpCoupe, SmtpNote, Prepa
from test_v56129_interface import AUTH, corps, env

CLIENT = 'client@exemple-client.test'


def recu(to=ADRESSE, cc='', sujet='Calendrier de procédure', mid='<recu-recette@example.test>'):
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'], m['Message-ID'] = 'Client <%s>' % CLIENT, to, sujet, mid
    if cc:
        m['Cc'] = cc
    m['Date'] = 'Fri, 02 Oct 2026 08:00:00 +0200'
    m.set_content('Bonjour Maître, pouvez-vous confirmer le calendrier ?')
    return m.as_bytes()


class Recette(Prepa, FileBase):
    def setUp(self):
        super().setUp()
        self.ident = self.preparer_compte()
        self.hist = CP.compte_historique(self.f.c)

    def appel(self, nom, args=None, donnees=None, role='avocat'):
        methode = 'GET' if donnees is None else 'POST'
        return corps(web440.api(env(role, donnees), self.desk, AUTH, '', nom, dict(args or {}), methode))

    def repondre_et_envoyer(self, uid, compte, **extra):
        """Le chemin de l'écran : modèle de réponse, puis « Envoyer » (aperçu)."""
        t = self.appel('m5628/modele', {'compte': compte, 'mode': 'repondre', 'uid': uid, 'dossier': 'INBOX',
                                        'uidvalidity': str(FakeIMAP.validity['INBOX'])})
        donnees = {'mode': 'repondre', 'source_uid': t['source_uid'], 'source_uidvalidity': t['source_uidvalidity'], 'source_folder': 'INBOX',
                   'to': t['to'], 'cc': t.get('cc', ''), 'subject': t['subject'], 'html': '<p>Je vous confirme le calendrier.</p>',
                   'identite': t.get('identite', '')}
        donnees.update(extra)
        return t, self.appel('m5628/envoyer', {'compte': compte}, donnees)

    def partir(self, apercu):
        """Confirmation (file d'envoi, comme « m56106/envoi/confirmer ») puis départ par le travailleur."""
        now = time.time() + 2
        out = E.mettre_en_file(self.desk, 'durand', 'avocat', apercu['token'], now=now)
        return out, E.tick(self.desk, 'recette', now + 11)

    def test_B1_trois_comptes_memes_numeros_panne_isolee(self):
        second = CP.ajouter(self.desk, 'admin', dict(COMPTE, libelle='Second', adresse='second@exemple-cabinet.test',
                                                    hote_imap='imap2.exemple-cabinet.test', hote_smtp='smtp2.exemple-cabinet.test'))['compte']
        self.assertEqual(len(self.appel('m56129/comptes/liste')['comptes']), 3)
        d = self.appel('m5625/boite/liste', {'compte': '*'})
        self.assertEqual({x['compte'] for x in d['items']}, {self.hist, self.ident, second})   # le même message 1 dans les trois comptes
        self.assertEqual(len({x['uid'] for x in d['items']}), 1)
        reel = CP.boite_unifiee

        def en_panne(desk, ids, *a, **k):
            from agent import boite5625

            def lister(v, *aa, **kk):
                if CP.compte_de_vue(v) == second:
                    raise OSError('serveur injoignable')
                return boite5625.listing(v, *aa, **kk)
            return reel(desk, ids, *a, lister=lister, **k)
        with patch.object(CP, 'boite_unifiee', en_panne):
            d = self.appel('m5625/boite/liste', {'compte': '*'})
        self.assertEqual({x['compte'] for x in d['items']}, {self.hist, self.ident})          # les autres comptes restent lisibles
        self.assertEqual([p['compte'] for p in d['pannes']], [second])

    def test_B2_repondre_depuis_le_compte_qui_a_recu(self):
        uid = FakeIMAP.add('INBOX', recu())
        lu = self.appel('m5625/boite/courriel', {'compte': self.ident, 'uid': uid})
        self.assertEqual(lu['subject'], 'Calendrier de procédure')
        t, apercu = self.repondre_et_envoyer(uid, self.ident, bcc='discret@example.test')
        self.assertEqual((t['compte'], t['identite']), (self.ident, ADRESSE))
        self.assertEqual((apercu['compte'], apercu['expediteur']), (self.ident, ADRESSE))
        out, depart = self.partir(apercu)
        self.assertEqual(depart, [(out['id'], 'parti')])
        envoi = FakeSMTP.sent[-1]
        self.assertEqual(envoi['from'], ADRESSE)
        self.assertEqual(SmtpNote.serveurs[-1], ('smtp.exemple-cabinet.test', ADRESSE))      # serveur d'envoi du compte
        self.assertIsNone(envoi['message']['Bcc'])                                           # aucune fuite de la copie cachée
        self.assertIn('discret@example.test', envoi['to'])
        self.assertEqual(len(FakeIMAP.folders['Envoyes']), 1)
        self.assertEqual(len(FakeIMAP.folders['Sent']), 0)

    def test_B2_compte_du_cabinet_inchange(self):
        uid = FakeIMAP.add('INBOX', recu(to='cabinet@example.test', mid='<recu-cabinet@example.test>'))
        _t, apercu = self.repondre_et_envoyer(uid, '')
        self.assertEqual(apercu['compte'], '')
        _out, depart = self.partir(apercu)
        self.assertEqual(depart[0][1], 'parti')
        self.assertEqual(FakeSMTP.sent[-1]['from'], 'cabinet@example.test')
        self.assertEqual(SmtpNote.serveurs[-1][0], 'smtp.test')
        self.assertEqual(len(FakeIMAP.folders['Envoyes']), 0)

    def test_B2_plusieurs_adresses_ont_recu_choix_exige(self):
        CP.ajouter_identite(self.desk, 'admin', self.ident, 'contentieux@exemple-cabinet.test')
        r = self.appel(CP.PREFIXE + 'identite/confirmer', None, {'compte': self.ident, 'adresse': 'contentieux@exemple-cabinet.test'}, role='administrateur')
        self.assertIn('confirmée', r['message'])
        uid = FakeIMAP.add('INBOX', recu(cc='contentieux@exemple-cabinet.test', mid='<recu-deux@example.test>'))
        t, apercu = self.repondre_et_envoyer(uid, self.ident)
        self.assertTrue(t['identite_a_choisir'])
        self.assertEqual(apercu['error'], 'identite_a_choisir')                               # rien ne part sans le choix de l'avocat
        _t, apercu = self.repondre_et_envoyer(uid, self.ident, identite='contentieux@exemple-cabinet.test')
        self.assertEqual(apercu['expediteur'], 'contentieux@exemple-cabinet.test')

    def test_B3_reglages_de_plein_ecran_independants(self):
        for nouveau in (False, True):
            for reponse in (False, True):
                r = self.appel(CP.PREFIXE + 'preferences', None, {'new_fullscreen': nouveau, 'reply_fullscreen': reponse})
                self.assertEqual(r['preferences'], {'new_fullscreen': nouveau, 'reply_fullscreen': reponse})
                self.assertEqual(self.appel('m56129/comptes/liste')['preferences'], r['preferences'])   # relu au rechargement
                self.assertEqual(CP.mode_redaction(r['preferences'], 'new'), 'plein_ecran' if nouveau else 'volet')
                self.assertEqual(CP.mode_redaction(r['preferences'], 'reply'), 'plein_ecran' if reponse else 'volet')

    def test_B4_sieve_du_compte_script_existant_preserve(self):
        existant = 'require ["fileinto"];\r\nif header :contains "subject" "facture" {\r\n  fileinto "Comptabilité";\r\n}\r\n'
        s = FauxSieve(scripts={'perso': existant}, actif='perso')
        self.addCleanup(s.fermer)
        ouvrir = lambda desk, *a, **k: V.Client('127.0.0.1', s.port, contexte_tls=s.contexte_client()).connecter('cabinet', 'mdp-fictif')   # noqa: E731
        regle = {'champ': 'expediteur', 'contient': 'greffe', 'action': 'ranger', 'cible': 'Juridictions'}
        with patch.object(V, 'ouvrir', ouvrir):
            a = self.appel('m56127/sieve/apercu', {'compte': self.ident}, regle)
            self.assertNotIn('PUTSCRIPT', s.journal)
            r = self.appel('m56127/sieve/regle', {'compte': self.ident}, dict(regle, empreinte=a['empreinte']))
        self.assertTrue(r['ok'])
        self.assertIn('Comptabilité', s.scripts['perso'])
        self.assertIn('greffe', s.scripts['perso'])
        self.assertEqual(V._regles(self.desk), [])                                              # règles du compte ajouté seulement

    def test_B5_chiffrement_impossible_rien_ne_part(self):
        uid = FakeIMAP.add('INBOX', recu(mid='<recu-pgp@example.test>'))
        with patch('agent.pgp56129.binaire', return_value=''):
            _t, apercu = self.repondre_et_envoyer(uid, self.ident, pgp='chiffrer')
        self.assertEqual((apercu['token'], apercu['reason']), ('', 'pgp_indisponible'))      # enregistré dans Brouillons, rien ne part
        self.assertIn('GnuPG', apercu['message'])
        self.assertEqual(FakeSMTP.sent, [])

    def test_B6_ia_desactivee_aucun_appel(self):
        r = self.appel(CP.PREFIXE + 'ia', None, {'compte': self.ident, 'ia': False}, role='administrateur')
        self.assertIn('désactivée', r['message'])
        uid = FakeIMAP.add('INBOX', recu(mid='<recu-ia@example.test>'))
        r = self.appel('m5625/boite/repondre', {'compte': self.ident}, {'uid': uid, 'dossier': 'INBOX', 'uidvalidity': str(FakeIMAP.validity['INBOX']),
                                                                          'sans_dossier': 'oui'})
        self.assertEqual(r['error'], 'ia_desactivee_pour_ce_compte')
        self.assertFalse(self.desk.db.execute("SELECT 1 FROM jobs WHERE kind='prepare_reply'").fetchone())
        r = self.appel('m56106/lecteur/resume', {'compte': self.ident, 'uid': uid})
        self.assertEqual(r['error'], 'compte_ajoute_non_pris_en_charge')                       # rien n'est lu dans la boîte du cabinet

    def test_B7_resultat_ambigu_jamais_de_second_envoi(self):
        uid = FakeIMAP.add('INBOX', recu(mid='<recu-coupe@example.test>'))
        _t, apercu = self.repondre_et_envoyer(uid, self.ident)
        with patch('agent.send490.smtp_factory', SmtpCoupe):
            _out, depart = self.partir(apercu)
        self.assertNotEqual(depart[0][1], 'parti')
        avant = len(FakeSMTP.sent)
        E.tick(self.desk, 'recette', time.time() + 600)
        self.assertEqual(len(FakeSMTP.sent), avant)                                             # aucun renvoi automatique

    def test_M1_migration_repetee_sans_perte_ni_doublon(self):
        avant = self.desk.db.execute('SELECT COUNT(*) FROM comptes56129').fetchone()[0]
        CP.migrer(self.desk, 'admin')
        CP.migrer(self.desk, 'admin')
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM comptes56129').fetchone()[0], avant)
        self.assertEqual(len(self.appel('m5625/boite/liste', {'compte': '*'})['items']), 2)


if __name__ == '__main__':
    unittest.main()

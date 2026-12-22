"""5.6.129 (lot B, étape 3) : envoi depuis le compte qui a reçu — matrice du dossier technique B2 (répondre, alias, signature, CC/CCI :
bonne identité, aucune fuite de CCI) et B7 (résultat SMTP ambigu, copie dans Envoyés en échec : jamais de second envoi).

Faux IMAP (``fake_imap440``, un seul serveur simulé : les dossiers Brouillons / Envoyes sont ceux du compte ajouté, Drafts / Sent ceux du
compte historique), faux SMTP qui note le serveur et l'enveloppe. Adresses fictives en .test ; aucun réseau.
"""
from datetime import datetime, timezone
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
import time
import unittest
from unittest.mock import patch

from agent import comptes56129 as CP, envoi56106 as E, send490
from agent.common import Stop
from agent.mailbox import Mail, make_draft
from fake_imap440 import FakeIMAP
from test_v440_drafts import raw_inbound
from test_v490 import FakeSMTP, SendBase
from test_v56106_envoi import Base as FileBase
from test_v56129_comptes import FORMULAIRE

COMPTE = dict(FORMULAIRE, envoyes='Envoyes')
ADRESSE = 'admin@exemple-cabinet.test'


class SmtpNote(FakeSMTP):
    """Faux SMTP qui note le serveur et l'identifiant utilisés."""
    serveurs = []

    def __init__(self, cfg):
        super().__init__(cfg)
        SmtpNote.serveurs.append((cfg.get('host'), cfg.get('username')))


class SmtpCoupe(SmtpNote):
    """Connexion rompue pendant la transmission : résultat inconnu (B7)."""

    def send_message(self, message, from_addr=None, to_addrs=None):
        raise OSError('connexion rompue après DATA')


def brouillon(de=ADRESSE, cci=''):
    src = BytesParser(policy=policy.default).parsebytes(raw_inbound())
    recu = Mail('1', '7', 'INBOX', set(), datetime.now(timezone.utc), src)
    d = make_draft(recu, {'from_name': 'Secrétariat', 'from_address': de, 'signature': 'Secrétariat'}, 'Cher Confrère,\n\nBien reçu.', 'a' * 64)
    if cci:
        d['Bcc'] = cci
    return d.as_bytes(policy=policy.SMTP)


class Prepa:
    def preparer_compte(self, **autres):
        for nom in ('Brouillons', 'Envoyes'):
            FakeIMAP.folders[nom], FakeIMAP.validity[nom], FakeIMAP.next_uid[nom] = {}, '9', 1
        SmtpNote.serveurs = []
        p = patch.object(send490, 'smtp_factory', SmtpNote)
        p.start()
        self.addCleanup(p.stop)
        return CP.ajouter(self.desk, 'admin', dict(COMPTE, **autres))['compte']

    def deposer(self, **kw):
        return FakeIMAP.add('Brouillons', brouillon(**kw), ['\\Draft'])


class EnvoiParCompte(Prepa, SendBase):
    def setUp(self):
        super().setUp()
        self.enable()
        self.ident = self.preparer_compte()

    def envoyer(self, uid, compte=None, delai=2.0):
        p = send490.prepare(self.desk, uid, '9' if compte is None else '7', compte=self.ident if compte is None else compte)
        return p, send490.confirm(self.desk, p['token'], now=time.time() + delai)

    def test_B2_part_par_le_serveur_l_identite_et_les_envoyes_du_compte(self):
        uid = self.deposer(cci='discret@example.test')
        p, r = self.envoyer(uid)
        self.assertEqual((p['compte'], p['expediteur']), (self.ident, ADRESSE))
        self.assertTrue(r['sent'] and r['copy_saved'])
        self.assertEqual(SmtpNote.serveurs, [('smtp.exemple-cabinet.test', ADRESSE)])     # serveur d'envoi du compte, jamais celui du cabinet
        envoi = FakeSMTP.sent[-1]
        self.assertEqual(envoi['from'], ADRESSE)                                            # enveloppe = identité du compte
        self.assertIn('discret@example.test', envoi['to'])
        self.assertIsNone(envoi['message']['Bcc'])                                          # B2 : aucune fuite de la CCI
        self.assertIn(ADRESSE, str(envoi['message']['From']))
        self.assertTrue(str(envoi['message']['Message-ID']).endswith('@exemple-cabinet.test>'))
        self.assertEqual(len(FakeIMAP.folders['Envoyes']), 1)                               # copie dans les Envoyés du compte
        self.assertEqual(FakeIMAP.folders['Sent'], {})                                      # rien dans ceux du compte historique
        self.assertEqual(tuple(self.desk.db.execute('SELECT compte, status FROM send_log490').fetchall()[-1]), (self.ident, 'envoye'))

    def test_B2_compte_historique_inchange(self):
        p, r = self.envoyer(self.uid, compte='')
        self.assertEqual((p['compte'], p['expediteur']), ('', 'cabinet@example.test'))
        self.assertEqual(SmtpNote.serveurs, [('smtp.test', 'u')])
        self.assertEqual(FakeSMTP.sent[-1]['from'], 'cabinet@example.test')
        self.assertEqual(len(FakeIMAP.folders['Sent']), 1)
        self.assertEqual(FakeIMAP.folders['Envoyes'], {})
        self.assertIs(CP.vue(self.desk, CP.compte_historique(self.f.c)), self.desk)       # identifiant historique : le bureau lui-même

    def test_B2_alias_a_confirmer_puis_confirme(self):
        CP.ajouter_identite(self.desk, 'admin', self.ident, 'contentieux@exemple-cabinet.test', 'Pôle contentieux')
        uid = self.deposer(de='contentieux@exemple-cabinet.test')
        with self.assertRaisesRegex(Stop, 'identite_a_confirmer'):
            send490.prepare(self.desk, uid, '9', compte=self.ident)
        CP.confirmer_identite(self.desk, 'admin', self.ident, 'contentieux@exemple-cabinet.test')
        p, r = self.envoyer(uid)
        self.assertEqual(p['expediteur'], 'contentieux@exemple-cabinet.test')
        self.assertEqual(FakeSMTP.sent[-1]['from'], 'contentieux@exemple-cabinet.test')    # From et enveloppe cohérents
        with self.assertRaisesRegex(Stop, 'identite_d_un_autre_compte'):                    # un alias n'appartient qu'à un compte
            CP.ajouter_identite(self.desk, 'admin', CP.compte_historique(self.f.c), 'contentieux@exemple-cabinet.test')

    def test_B2_identites_incompatibles_refusees(self):
        uid = self.deposer(de='cabinet@example.test')                                       # adresse du compte historique
        with self.assertRaisesRegex(Stop, 'identite_d_un_autre_compte'):
            send490.prepare(self.desk, uid, '9', compte=self.ident)
        uid = self.deposer(de='inconnu@ailleurs.test')
        with self.assertRaisesRegex(Stop, 'identite_hors_compte'):
            send490.prepare(self.desk, uid, '9', compte=self.ident)
        FakeIMAP.add('Drafts', brouillon(de=ADRESSE), ['\\Draft'])                          # brouillon du compte historique signé du compte ajouté
        uid = max(FakeIMAP.folders['Drafts'])
        with self.assertRaisesRegex(Stop, 'identite_d_un_autre_compte'):
            send490.prepare(self.desk, uid, '7')
        self.assertEqual(FakeSMTP.sent, [])

    def test_B2_compte_sans_serveur_d_envoi_ne_prend_jamais_celui_du_cabinet(self):
        autre = CP.ajouter(self.desk, 'admin', dict(COMPTE, adresse='sanssmtp@autre.test', hote_imap='imap.autre.test', hote_smtp=''))['compte']
        self.assertNotIn('smtp', CP.config_pour(self.desk, autre))
        FakeIMAP.add('Brouillons', brouillon(de='sanssmtp@autre.test'), ['\\Draft'])
        with self.assertRaisesRegex(Stop, 'smtp_non_configure'):
            send490.prepare(self.desk, max(FakeIMAP.folders['Brouillons']), '9', compte=autre)
        self.assertEqual(SmtpNote.serveurs, [])

    def test_B2_compte_suspendu_ou_inconnu_rien_ne_part(self):
        uid = self.deposer()
        p = send490.prepare(self.desk, uid, '9', compte=self.ident)
        CP.suspendre(self.desk, 'admin', self.ident, False)
        with self.assertRaisesRegex(Stop, 'compte_suspendu'):
            send490.confirm(self.desk, p['token'], now=time.time() + 2)
        self.assertIsInstance(CP.vue(self.desk, self.ident, lecture=True), CP.VueCompte)   # le rapprochement peut encore lire Envoyés
        with self.assertRaisesRegex(Stop, 'compte_inconnu'):
            send490.prepare(self.desk, uid, '9', compte='personne@nulle-part.test@imap.nulle-part.test')
        self.assertEqual(FakeSMTP.sent, [])

    def test_B2_jeton_lie_au_compte_de_l_apercu(self):
        uid = self.deposer()
        p = send490.prepare(self.desk, uid, '9', compte=self.ident)
        self.assertEqual(send490.brouillon_du_jeton(self.desk, p['token']), {'uid': str(uid), 'uidvalidity': '9', 'compte': self.ident})

    def test_B7_resultat_smtp_inconnu_jamais_renvoye(self):
        uid = self.deposer()
        with patch.object(send490, 'smtp_factory', SmtpCoupe):
            with self.assertRaisesRegex(Stop, 'smtp_envoi_incertain'):
                self.envoyer(uid)
        self.assertEqual(tuple(self.desk.db.execute('SELECT compte, status FROM send_log490').fetchall()[-1]), (self.ident, 'a_verifier'))
        with self.assertRaisesRegex(Stop, 'envoi_incertain_verifiez_les_envoyes'):          # même contenu : rapprochement d'abord
            self.envoyer(uid)
        self.assertEqual(FakeSMTP.sent, [])

    def test_B7_copie_dans_envoyes_en_echec_sans_second_envoi(self):
        uid = self.deposer()
        with patch.object(send490, '_copy_to_sent', side_effect=OSError('APPEND refusé')), patch('agent.drafts440.discard_draft'):
            p, r = self.envoyer(uid)
        self.assertTrue(r['sent'])
        self.assertFalse(r['copy_saved'])
        self.assertEqual(self.desk.db.execute('SELECT status FROM send_log490').fetchall()[-1][0], 'envoye_copie_manquante')
        with self.assertRaisesRegex(Stop, 'deja_envoye'):                                     # le brouillon resté là ne repart pas
            self.envoyer(uid)
        self.assertEqual(len(FakeSMTP.sent), 1)


class FileParCompte(Prepa, FileBase):
    def setUp(self):
        super().setUp()
        self.ident = self.preparer_compte()

    def mettre_en_file(self, uid):
        p = send490.prepare(self.desk, uid, '9', compte=self.ident)
        now = time.time() + 2
        return E.mettre_en_file(self.desk, 'durand', 'avocat', p['token'], now=now), now

    def test_file_d_envoi_part_par_le_compte_confirme(self):
        out, now = self.mettre_en_file(self.deposer())
        self.assertEqual(self.ligne(out['id'])['compte'], self.ident)
        self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'parti')])
        self.assertEqual(FakeSMTP.sent[-1]['from'], ADRESSE)
        self.assertEqual(SmtpNote.serveurs[-1][0], 'smtp.exemple-cabinet.test')
        self.assertEqual(len(FakeIMAP.folders['Envoyes']), 1)

    def test_file_d_envoi_compte_suspendu_retenu(self):
        out, now = self.mettre_en_file(self.deposer())
        CP.suspendre(self.desk, 'admin', self.ident, False)
        self.assertEqual(E.tick(self.desk, 'b1', now + 11), [(out['id'], 'retenu')])
        self.assertEqual(self.ligne(out['id'])['motif'], 'compte_suspendu')
        self.assertEqual(FakeSMTP.sent, [])

    def test_depart_refuse_si_le_compte_ne_correspond_pas_a_la_file(self):
        from agent import web490
        out, now = self.mettre_en_file(self.deposer())
        row = self.ligne(out['id'])
        self.desk.db.execute("UPDATE envoi_file56106 SET etat='en_cours', message_id='<x@exemple-cabinet.test>' WHERE id=?", (out['id'],))
        self.desk.db.commit()
        with self.assertRaisesRegex(Stop, 'envoi_non_confirme'):                              # même brouillon, autre compte : rien ne part
            web490.file_depart(self.desk, row['uid'], row['validity'], row['fingerprint'], row['matter'], '<x@exemple-cabinet.test>', compte='')
        self.assertEqual(FakeSMTP.sent, [])


class IdentiteDeReponse(Prepa, SendBase):
    def setUp(self):
        super().setUp()
        self.ident = self.preparer_compte()
        CP.ajouter_identite(self.desk, 'admin', self.ident, 'contentieux@exemple-cabinet.test')
        CP.confirmer_identite(self.desk, 'admin', self.ident, 'contentieux@exemple-cabinet.test')
        CP.ajouter_identite(self.desk, 'admin', self.ident, 'brouillon-alias@exemple-cabinet.test')   # jamais confirmée

    def recu(self, **entetes):
        m = EmailMessage()
        for k, v in entetes.items():
            m[k.replace('_', '-')] = v
        return m

    def test_B2_adresse_de_reception_unique(self):
        i = CP.identite_pour_reponse(self.desk, self.ident, self.recu(To='Pôle <contentieux@exemple-cabinet.test>'))
        self.assertEqual(i['adresse'], 'contentieux@exemple-cabinet.test')
        i = CP.identite_pour_reponse(self.desk, self.ident, self.recu(To='x@ailleurs.test', Delivered_To='contentieux@exemple-cabinet.test'))
        self.assertEqual(i['adresse'], 'contentieux@exemple-cabinet.test')

    def test_B2_plusieurs_candidates_l_avocat_choisit(self):
        recu = self.recu(To=ADRESSE, Cc='contentieux@exemple-cabinet.test')
        with self.assertRaises(CP.IdentiteAChoisir) as ctx:
            CP.identite_pour_reponse(self.desk, self.ident, recu)
        self.assertEqual(sorted(i['adresse'] for i in ctx.exception.candidates), [ADRESSE, 'contentieux@exemple-cabinet.test'])
        self.assertEqual(CP.identite_pour_reponse(self.desk, self.ident, recu, choix=ADRESSE)['adresse'], ADRESSE)
        with self.assertRaisesRegex(Stop, 'identite_inconnue'):                               # une adresse non confirmée n'est jamais choisie
            CP.identite_pour_reponse(self.desk, self.ident, recu, choix='brouillon-alias@exemple-cabinet.test')

    def test_B2_aucune_adresse_connue_identite_par_defaut(self):
        recu = self.recu(To='liste@diffusion.test', Cc='brouillon-alias@exemple-cabinet.test')
        self.assertEqual(CP.identite_pour_reponse(self.desk, self.ident, recu)['adresse'], ADRESSE)

    def test_routes_identites_reservees_a_l_administrateur(self):
        for route in ('identite/ajouter', 'identite/confirmer'):
            self.assertTrue(CP.allowed('administrateur', 'POST', CP.PREFIXE + route))
            self.assertFalse(CP.allowed('avocat', 'POST', CP.PREFIXE + route))
            self.assertFalse(CP.allowed('administrateur', 'GET', CP.PREFIXE + route))


if __name__ == '__main__':
    unittest.main()

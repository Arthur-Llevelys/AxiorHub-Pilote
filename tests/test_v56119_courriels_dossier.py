"""5.6.119 (retour de l'avocat) : « quel est le dernier courriel reçu dans le dossier … ? » ne relit plus toute la boîte de réception.

Les courriels déjà classés dans le dossier (index local) désignent les jours à relire ; les en-têtes sont lus par lots ; « le dernier courriel »
s'arrête au premier qui convient. Faux serveur IMAP de ``test_v5696_courriels`` (vrai ``Mailbox`` exercé, aucun réseau, aucun modèle) ;
données fictives seulement (DURAND, MARTIN, KERVILAC, DOS-001, example.test)."""
from datetime import timedelta
import time
from unittest.mock import patch

from agent import acces5683, mailbox
from agent.common import digest
from test_v5696_courriels import Base

MID = 'DOS-001'
QUESTION = 'quel est le dernier email que j’ai reçu dans le dossier ?'


class CourrielsDuDossier(Base):
    def setUp(self):
        super().setUp()
        from agent.boite5625 import _account
        self.compte = _account(self.desk.c['mail'])

    def classer(self, uid, quand, matter=MID, dossier='INBOX'):
        """Rattache un courriel du faux serveur au dossier, comme le fait la collecte (clé = compte, boîte, UIDVALIDITY, UID)."""
        cle = digest('|'.join([self.compte, dossier, self.serveur.validite[dossier], str(uid)]))
        self.desk.db.execute('INSERT INTO work_items(mail_key,state,matter,subject,sender,received,updated) VALUES(?,?,?,?,?,?,?)',
                             (cle, 'drafted', matter, 'local', 'local', quand.isoformat(), quand.isoformat()))
        self.desk.db.commit()
        return cle

    def bruit(self, nombre, jours=0):
        for n in range(nombre):
            self.serveur.ajouter('INBOX', 'Tiers %d <tiers%d@example.test>' % (n, n), 'Sans rapport %d' % n, self.a(jours, 8, 0) + timedelta(minutes=n))

    def recherches(self):
        return [c for c in self.serveur.commandes if c[:2] == ('UID', 'SEARCH')]

    def lectures_entetes(self):
        return [c for c in self.serveur.commandes if c[:2] == ('UID', 'FETCH') and 'HEADER' in c[3]]

    def test_dernier_courriel_du_dossier_classe_il_y_a_vingt_jours(self):
        quand = self.a(-20, 14, 5)
        uid = self.serveur.ajouter('INBOX', 'Claire DURAND <claire.durand@example.test>', 'Pièces KERVILAC', quand)
        self.classer(uid, quand)
        self.bruit(250)                                            # boîte chargée : 250 courriels du jour, aucun du dossier
        result = self.liste(QUESTION, matter=MID)
        self.assertEqual(result['statut'], 'complet')
        self.assertIn('Dernier courriel reçu', result['answer'])
        self.assertIn('Pièces KERVILAC', result['answer'])
        self.assertNotIn('délai dépassé', result['answer'])
        self.assertFalse(result['reessayer'])
        self.assertEqual(self.objets(result), ['Pièces KERVILAC'])
        # seul le jour du courriel classé est relu (fenêtre de trois jours), jamais les sept derniers jours de la boîte
        self.assertEqual(len(self.recherches()), 1)
        self.assertLessEqual(len(self.lectures_entetes()), 1)
        self.assert_lecture_seule()

    def test_dossier_sans_courriel_classe_aucune_connexion(self):
        self.bruit(5)
        result = self.liste(QUESTION, matter=MID)
        self.assertEqual(result['statut'], 'vide_verifie')
        self.assertIn('Aucun courriel n’est encore classé dans ce dossier', result['answer'])
        self.assertNotIn('boîte consultée en entier', result['answer'])
        self.assertEqual(self.serveur.commandes, [])

    def test_courriel_classe_puis_supprime_de_la_boite(self):
        quand = self.a(-2, 9, 0)
        garde = self.serveur.ajouter('INBOX', 'Camille MARTIN <camille.martin@example.test>', 'Conclusions MARTIN', quand)
        self.classer(garde, quand)
        self.classer('999', self.a(-1, 9, 0))                    # classé, mais plus dans la boîte
        result = self.liste('liste les courriels reçus dans le dossier', matter=MID)
        self.assertEqual(self.objets(result), ['Conclusions MARTIN'])
        self.assertIn('1 courriel(s) classé(s) dans ce dossier ne sont plus dans la boîte de réception', result['answer'])
        self.assertEqual(result['statut'], 'complet')

    def test_dossier_autre_que_celui_demande_ignore(self):
        quand = self.a(-1, 9, 0)
        uid = self.serveur.ajouter('INBOX', 'Greffe <greffe@example.test>', 'Avis ZORVAL', quand)
        self.classer(uid, quand, matter='DOS-AUTRE')
        result = self.liste(QUESTION, matter=MID)
        self.assertEqual(result['statut'], 'vide_verifie')
        self.assertEqual(self.objets(result), [])

    def test_entetes_lus_par_lots(self):
        self.serveur.ajouter('INBOX', 'Claire DURAND <claire.durand@example.test>', 'Relance', self.a(0, 7, 0))
        self.bruit(150)
        _, state = self.lecture('liste les courriels de DURAND reçus aujourd’hui')
        self.assertEqual([l['objet'] for l in state['lignes']], ['Relance'])
        self.assertEqual(state['entetes_lus'], 151)
        self.assertEqual(len(self.lectures_entetes()), 2)        # deux commandes de 100 au plus, au lieu de 302 allers-retours
        self.assertEqual(state['statut'], 'complet')

    def test_le_dernier_courriel_sans_dossier_s_arrete_au_premier(self):
        self.bruit(150)
        _, state = self.lecture('quel est mon dernier courriel ?')
        self.assertEqual([l['objet'] for l in state['lignes']], ['Sans rapport 149'])
        self.assertEqual(state['statut'], 'complet')
        self.assertFalse(state['limite_atteinte'])

    def test_lot_refuse_par_le_serveur_relu_message_par_message(self):
        self.bruit(3)
        with patch.object(mailbox.Mailbox, 'entetes', side_effect=mailbox.Stop('lecture_imap_echouee')):
            _, state = self.lecture('liste les courriels reçus aujourd’hui')
        self.assertEqual(state['entetes_lus'], 3)
        self.assertEqual(state['statut'], 'complet')

    def test_delai_depasse_reste_partiel_avec_reessayer(self):
        self.bruit(3)
        depart = time.monotonic()
        with patch('agent.acces5683.time.monotonic', side_effect=[depart] + [depart + 999] * 50):
            sources, state = self.lecture('liste les courriels reçus aujourd’hui')
        self.assertEqual(state['statut'], 'partiel')
        self.assertTrue(state['delai_depasse'])
        self.assertTrue(acces5683.liste_answer(sources, state)['reessayer'])

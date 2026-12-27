"""5.6.134 : « quels courriels sont urgents entre le 19 et le 26 décembre ? » : période entière, messagerie ouverte, tri fait par le programme.

Faux serveur IMAP de ``test_v5696_courriels`` ; aucun réseau, données fictives (DURAND, MARTIN, KERVILAC, example.test)."""
from datetime import date, timedelta
import unittest

from agent import acces5683, docrequest520, tri_courriels134, workspace
from test_v5696_courriels import Base

JOUR = date(2026, 12, 26)


class Periodes(unittest.TestCase):
    def verifier(self, question, debut, fin, today=JOUR, forward=False):
        start, end, _, precise = acces5683.period(question, today, forward)
        self.assertEqual((start, end, precise), (debut, fin, True), question)

    def test_deux_dates(self):
        attendu = (date(2026, 12, 19), date(2026, 12, 26))
        for q in ('liste-moi les mails reçus entre le 19 décembre 2026 et le 26 décembre 2026', 'mes courriels du 19 au 26 décembre',
                  'courriels du 19/12/2026 au 26/12/2026', 'courriels du 19/12/26 au 26/12/26', 'quels mails depuis le 19 décembre 2026 jusqu’au 26 décembre 2026 ?',
                  'mes mails depuis le 19 décembre', 'mes mails du 19 décembre à aujourd’hui', 'les mails entre samedi 19 et samedi 26 décembre',
                  'mes courriels entre le 26 décembre et le 19 décembre'):
            self.verifier(q, *attendu)

    def test_annee_et_durees(self):
        self.verifier('courriels du 28 décembre au 3 janvier', date(2026, 12, 28), date(2027, 1, 3), date(2027, 1, 5))
        self.verifier('courriels depuis le 20 décembre', date(2026, 12, 20), date(2027, 1, 5), date(2027, 1, 5))
        self.verifier('mes mails depuis 3 jours', date(2026, 12, 23), JOUR)
        self.verifier('mes mails depuis deux semaines', date(2026, 12, 12), JOUR)
        self.verifier('mes mails depuis hier', date(2026, 12, 25), JOUR)
        self.verifier('mes rendez-vous du 4 au 8 janvier 2027', date(2027, 1, 4), date(2027, 1, 8), forward=True)

    def test_une_seule_date_et_faux_intervalles(self):
        self.verifier('courriels du 24 décembre 2026', date(2026, 12, 24), date(2026, 12, 24))
        self.verifier('mes mails d’hier', date(2026, 12, 25), date(2026, 12, 25))
        self.assertIsNone(acces5683.intervalle('résume les articles 2 à 5 du contrat', JOUR))
        self.assertIsNone(acces5683.intervalle('courriels du 31 au 32 décembre', JOUR))

    def test_date_jamais_prise_pour_un_expediteur(self):
        self.assertEqual(acces5683.mail_filter('courriels du 24 décembre au 26 décembre'), ('', ''))
        self.assertEqual(acces5683.mail_filter('courriels de DURAND')[1], 'durand')


class Intention(unittest.TestCase):
    def test_question_a_trier_lit_la_messagerie(self):
        for q in ('Ok, quels sont les emails importants auxquels je dois impérativement répondre depuis le 19 décembre 2026 ?', 'quels mails sont urgents ?',
                  'liste les courriels sans réponse', 'à quels courriels dois-je répondre ?', 'montre-moi les mails à répondre en priorité'):
            self.assertTrue(acces5683.a_trier(q), q)
            self.assertTrue(acces5683.wants_mail(q), q)
            self.assertFalse(acces5683.liste_simple(q), q)

    def test_redaction_reste_une_redaction(self):
        for q in ('rédige un mail urgent à Claire DURAND', 'prépare un courriel important pour demander quels documents manquent', 'réponds au courriel de MARTIN en urgence'):
            self.assertFalse(acces5683.a_trier(q), q)
            self.assertFalse(acces5683.wants_mail(q), q)

    def test_mot_courant_ne_propose_pas_un_dossier(self):
        self.assertIn('plus', docrequest520.GENERIC_WORDS)


class Modele:
    """IA factice : garde ce qu'elle reçoit et ne parle que du premier courriel."""
    cfg = {}

    def __init__(self):
        self.recu = None

    def ask(self, stage, data):
        self.recu = data
        return {'answer': 'À traiter en priorité : Mise en demeure KERVILAC, à répondre avant vendredi.', 'source_ids': ['courriels-liste'], 'limits': [], 'proposed_actions': []}


class Tri(Base):
    QUESTION = 'quels sont les emails importants auxquels je dois répondre depuis 7 jours ?'

    def poser(self):
        s = self.serveur
        s.ajouter('INBOX', 'Claire DURAND <claire.durand@example.test>', 'Mise en demeure KERVILAC', self.a(-6, 9, 0), corps='Merci de répondre avant vendredi.')
        s.ajouter('INBOX', 'Greffe <greffe@example.test>', 'Convocation à l’audience', self.a(-4, 9, 0), corps='Audience le 12 janvier.')
        self.repondu = s.ajouter('INBOX', 'Camille MARTIN <camille.martin@example.test>', 'Question MARTIN', self.a(-3, 9, 0))
        for n in range(30):
            s.ajouter('INBOX', 'Lettre <newsletter@example.test>', 'Promotion %d' % n, self.a(0, 8, 0) + timedelta(minutes=n))

    def demander(self, modele):
        return workspace.chat(self.desk, {'matter': '', 'key': '', 'question': self.QUESTION, 'rapide': True, 'purpose': 'assistant', 'auteur': 'cabinet'},
                              None, modele, None, return_result=True)

    def test_textes_utiles_lus_et_oubli_rappele(self):
        self.poser()
        modele = Modele()
        r = self.demander(modele)
        corps = [x for x in modele.recu['sources'] if x.get('kind') == 'courriel']
        self.assertEqual({x['subject'] for x in corps}, {'Mise en demeure KERVILAC', 'Convocation à l’audience', 'Question MARTIN'})
        self.assertIn('avant vendredi', ' '.join(x['excerpt'] for x in corps))
        self.assertIn('consigne_tri', modele.recu)
        self.assertIn('À voir aussi', r['answer'])                      # la convocation, passée sous silence par l'IA
        self.assertIn('Convocation à l’audience', r['answer'])
        self.assertNotIn('Promotion', r['answer'])
        self.assertIn('33 trouvé(s), 3 lu(s)', r['answer'])

    def test_sans_courriel_ni_ia(self):
        class Jamais:
            cfg = {}

            def ask(self, *a):
                raise AssertionError('IA appelée sans courriel à trier')
        self.assertIn('Aucun courriel sur cette période', self.demander(Jamais())['answer'])

    def test_ia_occupee_le_tri_du_programme(self):
        self.poser()

        class Occupee:
            cfg = {}

            def ask(self, *a):
                raise workspace.Stop(sorted(__import__('agent.rapide5680', fromlist=['x']).BUSY_CODES)[0])
        r = self.demander(Occupee())
        self.assertTrue(r['repli'])
        self.assertLess(r['answer'].index('À traiter en priorité'), r['answer'].index('À parcourir'))
        self.assertIn('Mise en demeure KERVILAC', r['answer'])
        self.assertIn('30 autre(s) courriel(s) sans réponse attendue', r['answer'])

    def test_periode_longue_entiere(self):
        for n in range(90):
            self.serveur.ajouter('INBOX', 'Tiers <tiers@example.test>', 'Message %d' % n, self.a(-2, 8, 0) + timedelta(minutes=n))
        r = self.liste('liste les courriels reçus depuis 5 jours')
        self.assertEqual(r['statut'], 'complet')
        self.assertEqual(r['compteurs']['affiches'], 90)

    def test_deja_repondu_et_automatique(self):
        base = {'objet': 'Question', 'de': 'X <x@example.test>', 'date': '2026-12-24T10:00', 'etat': '', 'dossier': '', 'copie': False}
        voir = tri_courriels134.classer([{**base, 'repondu': True}, {**base, 'automatique': True}, dict(base), {**base, 'objet': 'Audience', 'automatique': True}])
        self.assertEqual([x['objet'] for x in voir], ['Audience', 'Question'])


class Affichage(unittest.TestCase):
    """La réponse au premier plan : aucun nom interne, extrait sans marques, période entière."""

    def test_noms_internes(self):
        from agent.noms_internes134 import nettoyer
        for brut, attendu in (('Le champ `recent_results` est vide.', 'L’historique récent est vide.'),
                              ('Rien dans **recent_results**.', 'Rien dans l’historique récent.'),
                              ('La liste est vide (recent_results).', 'La liste est vide.'),
                              ('Je lis acces_cabinet et les pièces.', 'Je lis la consultation du cabinet et les pièces.'),
                              ('Voir mon_fichier_final.pdf.', 'Voir mon_fichier_final.pdf.')):
            self.assertEqual(nettoyer(brut), attendu)

    def test_periode_du_resume_des_courriels(self):
        from datetime import date
        from agent.maildigest562 import period
        jour = date(2026, 12, 27)
        for texte, attendu in (('résume les mails entre le 24 décembre 2026 et le 26 décembre 2026', (24, 26)), ('résume les mails du 24 décembre 2026', (24, 24)), ('résume les mails d’hier', (26, 26))):
            self.assertEqual(period(texte, jour)[:2], tuple(date(2026, 12, j) for j in attendu), texte)

    def test_extrait_sans_marques(self):
        from agent.historique56109 import _extrait
        self.assertEqual(_extrait('**Deux courriels.**\n\n## Suite\n| A | B |\n|---|---|\n| 1 | 2 |'), 'Deux courriels. Suite A B 1 2')

    def test_consigne_de_l_assistant(self):
        from agent.model import CHAT_PROMPT
        self.assertIn("N'écris jamais le nom d'un champ", CHAT_PROMPT)
        self.assertNotIn('Relancer si toujours non lu', CHAT_PROMPT)



if __name__ == '__main__':
    unittest.main()

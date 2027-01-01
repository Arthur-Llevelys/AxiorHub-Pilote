"""5.6.135 : le courriel du client quitte le bordereau même quand une explication est demandée ; un procès-verbal ne contredit pas son vote. Personnes et sociétés fictives."""
import unittest

from agent import actes135 as A, controles134 as R, sortie135 as S

PIECES = [{'id': 'P1', 'titre': 'Courriel de la cliente - 28 décembre 2026', 'texte': 'De : Aude Merival <a.merival@merival.test>\nÀ : cabinet@avocat-dossier.test\nDate : 28 décembre 2026\n\nMaître,\n\nIls ne paient plus.\n\nAude Merival'},
          {'id': 'P2', 'titre': 'Factures', 'texte': 'Facture F-1 du 8 septembre 2026, 1 000 euros.'}]
DEMANDE = 'Prépare la requête en injonction de payer pour la SARL Merival contre la SAS Tolvane. Dis-moi aussi ce qu’il faudra faire une fois l’ordonnance obtenue.'
ACTE = ('Requête\n\n**Bordereau des pièces jointes**\n\n1. Courriel de Mme Aude Merival du 28 décembre 2026\n2. Facture F-1\n3. Conditions de vente\n\n---\n\n### Une fois l’ordonnance obtenue\n\n'
        '1. Relire le courriel de Mme Aude Merival du 28 décembre 2026.\n2. Signifier l’ordonnance.\n')
PV = ('# Procès-verbal\n\n## Première résolution — Comptes\n\nL’assemblée, après examen des rapports, approuve les comptes de l’exercice.\n\nVote : 480 voix pour, 200 abstentions. La majorité de plus de la moitié des parts '
      'n’étant pas atteinte, la résolution n’est pas adoptée.\n\n## Deuxième résolution — Formalités\n\nPouvoirs sont donnés pour le dépôt des comptes dans le mois de l’approbation, soit le 18 janvier 2027.\n\nVote : 680 voix pour. La résolution est adoptée.\n')


class Bordereau(unittest.TestCase):
    def test_retire_meme_si_une_explication_est_demandee(self):
        self.assertTrue(R._NOTE_DEMANDEE.search(DEMANDE))
        texte, partis = S.controler(ACTE, PIECES, DEMANDE)
        self.assertEqual([p['raison'] for p in partis], [S.RAISONS['piece']])
        self.assertIn('1. Facture F-1\n2. Conditions de vente', texte)

    def test_l_explication_garde_ses_lignes_et_ses_numeros(self):
        texte, _ = S.controler(ACTE, PIECES, DEMANDE)
        self.assertIn('1. Relire le courriel de Mme Aude Merival du 28 décembre 2026.\n2. Signifier l’ordonnance.', texte)

    def test_ecrit_au_client(self):
        self.assertEqual(S.controler(ACTE, PIECES, 'Écris à ma cliente pour lui envoyer le bordereau. Dis-moi aussi ce qui manque.')[1], [])


class Vote(unittest.TestCase):
    def test_resolution_rejetee_mais_decidee(self):
        self.assertEqual([x[0] for x in A.votes_contredits(PV)], ['vote', 'depot'])
        self.assertIn('vote', [x[0] for x in R.relire(PV)])

    def test_resolution_rejetee_bien_ecrite(self):
        juste = PV.replace('L’assemblée, après examen des rapports, approuve les comptes', 'Il est proposé à l’assemblée d’approuver les comptes').split('## Deuxième')[0]
        self.assertEqual(A.votes_contredits(juste), [])

    def test_resolution_adoptee(self):
        adoptee = PV.replace('200 abstentions. La majorité de plus de la moitié des parts n’étant pas atteinte, la résolution n’est pas adoptée', 'aucune voix contre. La résolution est adoptée')
        self.assertEqual(A.votes_contredits(adoptee), [])

    def test_pluriel_et_rejet_d_une_autre_resolution(self):
        texte = '## Première résolution\n\nLes associés décident de nommer un gérant.\n\nLa résolution est rejetée.\n\n## Deuxième résolution\n\nLes associés décident de transférer le siège.\n\nLa résolution est adoptée.\n'
        self.assertEqual(A.votes_contredits(texte), [('vote', 'Première résolution', '')])

    def test_chaque_constat_a_ses_phrases(self):
        from agent.approfondi133 import CONSTATS
        from agent.travail133 import _dire_constats
        for sorte in ('vote', 'depot'):
            self.assertIn(sorte, CONSTATS)
            self.assertEqual(len(_dire_constats([(sorte, 'passage', '')])), 1)



class Heures(unittest.TestCase):
    def test_ecart_mal_compte(self):
        from agent.actes135 import heures_fausses as h
        self.assertEqual(h('L’interruption de 2 h 30 prévue, de 12 h 30 à 14 h, est trop longue.'), [('interruption de 2 h 30', '1 h 30')])
        self.assertEqual(h('9 h à 12 h 30 et 14 h à 17 h 30, soit une coupure de 2 h 30.'), [('coupure de 2 h 30', '1 h 30')])
        for juste in ('de 9 h à 12 h 30 et de 14 h à 17 h 30, avec une pause de 1 h 30.', 'de 9 h à 17 h, avec une pause de 1 h.', 'Une interruption ne peut dépasser 2 heures, de 12 h à 13 h.', 'une interruption supérieure à 2 heures'):
            self.assertEqual(h(juste), [], juste)

    def test_un_piege_fonde_sur_ce_chiffre_est_ecarte(self):
        from agent import alje135 as J
        p = {'extrait': '9 h à 12 h 30 et 14 h à 17 h 30', 'a_faire': ''}
        faux, vrai = {**p, 'probleme': 'Une interruption de 2 h 30 est prévue.'}, {**p, 'probleme': 'Une interruption de 1 h 30 est prévue.'}
        self.assertEqual(J.qualifier({'autres': [faux]}, [], [], lambda x: True), [])
        self.assertEqual(len(J.qualifier({'autres': [vrai]}, [], [], lambda x: True)), 1)


class TotalHorsTableau(unittest.TestCase):
    TABLEAU = '| Facture | Montant TTC |\n|---|---|\n| F-1 | 1 846,20 euros |\n| F-2 | 2 310,00 euros |\n| F-3 | 1 512,60 euros |\n\n'

    def test_total_et_total_general_corriges(self):
        from agent.verifs134 import refaire
        t = self.TABLEAU + 'Total du principal : 5 688,80 euros.\nPénalités : 114,92 euros. Indemnités : 120,00 euros.\nPayer 5 688,80 euros. Total réclamé : 5 923,72 euros.'
        neuf, faits = refaire(t, 'F-1 1 846,20 € F-2 2 310,00 € F-3 1 512,60 €')
        self.assertEqual(neuf.count('5 668,80'), 2)
        self.assertIn('5 903,72', neuf)
        self.assertEqual(len(faits), 2)

    def test_total_juste_connu_ou_sans_rapport_inchange(self):
        from agent.verifs134 import refaire
        for suite, pieces in (('Total du principal : 5 668,80 euros.', ''), ('Total du principal : 5 688,80 euros.', 'Solde dû : 5 688,80 €'), ('Total du marché : 9 000,00 euros.', '')):
            self.assertEqual(refaire(self.TABLEAU + suite, pieces), (self.TABLEAU + suite, []), suite)


if __name__ == '__main__':
    unittest.main()

"""5.6.133 (lot HV) : délais, écarts et montants calculés par le programme ; égalités fausses repérées."""
import unittest

from agent import calculs133 as C


def dit(**x):
    return C.calculer({'libelle': 'x', 'depart': '', 'arrivee': '', 'duree': 0, 'unite': 'jours', 'sens': 'apres', 'operation': '', **x})


class Calculs(unittest.TestCase):
    def test_dates(self):
        for attendu, x in (('28 mars 2025 (vendredi)', {'depart': '2025-02-14', 'duree': 6, 'unite': 'semaines'}),
                           ('29 février 2024 (jeudi)', {'depart': '31 janvier 2024', 'duree': 1, 'unite': 'mois'}),
                           ('30 juin 2026 (mardi)', {'depart': '31/12/2026', 'duree': 6, 'unite': 'mois', 'sens': 'avant'}),
                           ('28 février 2025 (vendredi)', {'depart': '2024-02-29', 'duree': 1, 'unite': 'annees'}),
                           ('1er janvier 2026 (jeudi)', {'depart': '2025-12-31', 'duree': 1, 'unite': 'jours'})):
            with self.subTest(attendu=attendu):
                self.assertTrue(dit(sorte='date', **x).endswith(' = ' + attendu), dit(sorte='date', **x))
        self.assertEqual(dit(sorte='ecart', depart='2026-01-05', arrivee='2026-02-16'), 'x : du 5 janvier 2026 au 16 février 2026 = 42 jours, soit 6 semaines')

    def test_montants(self):
        for operation, attendu in (('9 120 € / 4 × 2 × 50 %', '2 280'), ('(1.250,50 + 85,50) x 3', '4 008'), ('850 + 90 - 0,5', '939,50'), ('1 000 : 3', '333,33')):
            with self.subTest(operation=operation):
                self.assertTrue(dit(sorte='montant', operation=operation).endswith(' = ' + attendu), dit(sorte='montant', operation=operation))

    def test_demande_incomplete_ou_etrange_ignoree(self):
        for x in ({'sorte': 'montant', 'operation': '__import__("os")'}, {'sorte': 'montant', 'operation': '1/0'}, {'sorte': 'montant', 'operation': '9**99'},
                  {'sorte': 'montant', 'operation': '1 250 €'}, {'sorte': 'date', 'depart': '2026-02-30', 'duree': 3}, {'sorte': 'date', 'depart': '2026-02-03'},
                  {'sorte': 'date', 'depart': '2026-02-03', 'duree': 99999999}, {'sorte': 'date', 'depart': '2026-02-03', 'duree': 'x'}, {'sorte': 'ecart', 'depart': '2026-02-03'}):
            with self.subTest(x=x):
                self.assertEqual(dit(**x), '')
        self.assertEqual(C.calculer(None), '')

    def test_egalites(self):
        texte = ('soit 20 février + 42 jours = 12 avril 2025. 850 € + 90 € = 950 €, puis 850 + 90 = 940. 50 % de 9 120 €, soit 4 560 €. 10 % de 200 € soit 30 €. '
                 '3 × 940 € = 2 820 €. 14 février 2025 + 6 semaines = 28 mars 2025.')
        self.assertEqual(C.egalites_fausses(texte), [('850 € + 90 € = 950', '940'), ('10 % de 200 € soit 30 €', '20'), ('20 février + 42 jours = 12 avril 2025', '3 avril 2025')])

    def test_additions_refaites_par_le_programme(self):
        """Total d'un tableau, détail entre parenthèses, égalité : le résultat faux est remplacé partout ; un nombre des pièces ne change jamais."""
        tableau = '| Mois | Dû |\n| :--- | ---: |\n| Janvier | 15 € |\n| Février | 458 € |\n| Mars | 958 € |\n| Avril | 658 € |\n| **TOTAL** | **2 079 €** |\n'
        self.assertEqual(C.refaire(tableau + 'Total : **2 079 €**.'), (tableau.replace('2 079', '2 089') + 'Total : **2 089 €**.', [('2 079', '2 089')]))
        self.assertEqual(C.refaire('Dû : 2 079 € (Calcul : 15 + 458 + 958 + 658).')[0], 'Dû : 2 089 € (Calcul : 15 + 458 + 958 + 658).')
        self.assertEqual(C.refaire('850 € + 90 € = 950 €, soit 950 €')[0], '850 € + 90 € = 940 €, soit 940 €')
        for juste in (tableau.replace('2 079', '2 089'), '850 + 90 = 940', 'Il doit 950 € (deux mois).', '12 079 € et 2 079,50 €',
                      '| Poste | € |\n|---|---|\n| Facture | 1 000 |\n| Autre | 500 |\n| Avoir | 90 |\n| Total | 1 410 |', '| Poste | € |\n|---|---|\n| A | 1 |\n| B | 2 |\n| Total TTC | 900 |'):
            self.assertEqual(C.refaire(juste), (juste, []))
        self.assertEqual(C.refaire('850 + 90 = 950', 'Il réclame 950 €.')[1], [])
        self.assertEqual((C.refaire('35 % + 25 % = 60 %')[1], C.egalites_fausses('35 % + 25 % = 60 %'), C.egalites_fausses('35 % + 25 % = 70 %')[0][1]), ([], [], '60'))
        heures = 'Mars : 16 h (6 + 2 + 5 + 1).'
        self.assertEqual(C.refaire(heures, 'Total de mars : 16 h')[0], heures)                             # total d'une pièce : signalé, jamais changé
        self.assertEqual(C.egalites_fausses(heures), [('16 h (6 + 2 + 5 + 1)', '14')])
        self.assertEqual(C.egalites_fausses('14 h (6 h + 2 h + 5 h + 1 h), 3 mois (2 + 1), 12 jours (du 3 au 14)'), [])

    def test_jours_de_la_regle(self):
        self.assertEqual(C.jours_de_la_regle(5, 'moins de cinq jours ouvrables après la remise'), 'jours_ouvrables')
        self.assertEqual(C.jours_de_la_regle(5, 'dans les 5 (cinq) jours ouvrés'), 'jours_ouvres')
        self.assertEqual(C.jours_de_la_regle(5, 'cinq jours ouvrables ; réponse sous 5 jours'), 'jours')      # deux règles : rien n'est deviné
        self.assertEqual(C.jours_de_la_regle(8, 'cinq jours ouvrables'), 'jours')

    def test_jours_pleins(self):
        """« Moins de cinq jours ouvrables après » : remise un vendredi, le cinquième jour est le jeudi, l'entretien n'est possible que le vendredi."""
        from agent.travail133 import lire_calculs
        regle = 'L’entretien ne peut avoir lieu moins de cinq jours ouvrables après la remise de la lettre.'
        x = {'calculs': [{'libelle': 'Entretien', 'sorte': 'date', 'depart': '2026-10-16', 'duree': 5, 'unite': 'jours', 'sens': 'apres'}]}
        self.assertIn('= 22 octobre 2026 (jeudi ; jours fériés à vérifier ; ce jour compte encore dans le délai : l’acte est possible au plus tôt le vendredi 23 octobre 2026)', lire_calculs(x, regle)[0])
        self.assertNotIn('plus tôt', lire_calculs(x, 'Réponse dans les cinq jours ouvrables.')[0])
        self.assertNotIn('plus tôt', lire_calculs(x, 'Réponse moins de cinq jours ouvrables avant l’audience.')[0])

    def test_jours_ouvrables_et_ouvres(self):
        """Un jeudi : cinq jours ouvrables sautent le dimanche ; cinq jours ouvrés sautent aussi le samedi."""
        base = {'libelle': 'Convocation', 'sorte': 'date', 'depart': '2025-03-13', 'duree': 5, 'sens': 'apres'}
        self.assertEqual(C.calculer({**base, 'unite': 'jours_ouvrables'}), 'Convocation : 13 mars 2025 + 5 jours ouvrables = 19 mars 2025 (mercredi ; jours fériés à vérifier)')
        self.assertIn('= 20 mars 2025 (jeudi', C.calculer({**base, 'unite': 'jours_ouvres'}))
        self.assertIn('+ 5 jours ouvrables = 19 mars', C.calculer({**base, 'libelle': 'Délai de 5 jours ouvrables', 'unite': 'jours'}))
        self.assertEqual(C.delais_ecrits('Le 13 mars 2025 + 5 jours ouvrables.')[0].split(' = ')[1][:12], '19 mars 2025')
        self.assertEqual(C.egalites_fausses('13 mars 2025 + 5 jours ouvrables = 18 mars 2025')[0][1], '19 mars 2025')
        self.assertEqual(C.decaler(C.en_date('2025-03-17'), 1, 'jours_ouvrables', 'avant'), C.en_date('2025-03-15'))


class OperationLueEnEntier(unittest.TestCase):
    """5.6.135 (W06) : le programme changeait un résultat juste quand il ne lisait que la fin d'une opération, ou un résultat intermédiaire."""

    def test_un_resultat_juste_n_est_jamais_change(self):
        from agent.calculs133 import egalites_fausses, refaire
        for t in ('8,25 × 1/4 × 2 100 euros = 8,25 × 525 euros = 4 331,25 euros', 'Soit 8,25 années × 1/4 × 2 100 euros = 4 331,25 euros.', '50 × 2 jours = 100 jours × 3 euros = 300 euros'):
            self.assertEqual(refaire(t, ''), (t, []), t)
            self.assertEqual(egalites_fausses(t), [], t)

    def test_un_resultat_faux_est_toujours_refait(self):
        from agent.calculs133 import refaire
        for t in ('- 2 000 + 300 = 2 400 euros', 'Au 3 mai 2026\n- 2 000 + 300 = 2 400 euros', 'Au prix 2 000 + 300 = 2 400 euros', '(2 000 + 300 = 2 400 euros)', 'Point 2 : 2 000 + 300 = 2 400 euros'):
            self.assertEqual(refaire(t, '')[1], [('2 400', '2 300')], t)


if __name__ == '__main__':
    unittest.main()

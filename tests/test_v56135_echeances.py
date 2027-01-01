"""5.6.135 (CAL-2) : une date limite se recalcule, ou elle ne sort pas."""
import datetime as dt
import unittest

from agent import delais135 as E
from agent import fiabilite135 as F

PRESCRIPTION = {'id': 'L1', 'titre': 'Article 2224, Code civil', 'reference': 'Article 2224, Code civil', 'sur': True,
                'texte': 'Les actions personnelles ou mobilières se prescrivent par cinq ans à compter du jour où le titulaire d’un droit a connu ou aurait dû connaître les faits '
                         'lui permettant de l’exercer.'}
APPEL = {'id': 'L2', 'titre': 'Article 538, Code de procédure civile', 'reference': 'Article 538, Code de procédure civile', 'sur': True,
         'texte': 'Le délai de recours par une voie ordinaire est d’un mois en matière contentieuse ; il est de quinze jours en matière gracieuse.'}
PRET = 'Notre client a prêté 8 000 euros à un ami en 2019 avec un écrit, remboursement prévu le 15 mars 2021. Peut-il encore agir ?'


class Computation(unittest.TestCase):
    def terme(self, d, n, u):
        return next(iter(E.termes(dt.date.fromisoformat(d), {(n, u)}))).isoformat()

    def test_quantieme_fins_de_mois_et_annees_bissextiles(self):
        self.assertEqual(self.terme('2027-01-31', 1, 'mois'), '2027-02-28')
        self.assertEqual(self.terme('2028-01-31', 1, 'mois'), '2028-02-29')
        self.assertEqual(self.terme('2027-01-29', 1, 'mois'), '2027-02-28')
        self.assertEqual(self.terme('2027-01-30', 3, 'mois'), '2027-04-30')
        self.assertEqual(self.terme('2024-02-29', 60, 'mois'), '2029-02-28')
        self.assertEqual(self.terme('2026-12-20', 15, 'jour'), '2027-01-04')

    def test_report_du_terme(self):
        for d, juste in (('2026-12-05', '2026-12-07'), ('2027-01-01', '2027-01-04'), ('2027-05-06', '2027-05-07'), ('2027-03-29', '2027-03-30'), ('2026-12-08', '2026-12-08')):
            self.assertEqual(E.reporte(dt.date.fromisoformat(d)).isoformat(), juste, d)

    def test_dates_lues(self):
        self.assertEqual([d.isoformat() for d, _, _ in E.dates('le 1er avril 2018, le 05/11/2026, le 2026-12-30T09:30 et le 30 février 2026')], ['2018-04-01', '2026-11-05', '2026-12-30'])

    def test_durees_en_lettres(self):
        self.assertEqual(F.durees('neuf ans, dix-huit mois, quarante-cinq jours, vingt-quatre heures'), {(108, 'mois'), (18, 'mois'), (45, 'jour'), (24, 'heure')})


class Verrou(unittest.TestCase):
    def test_date_fausse_retiree(self):
        v = F.passer('L’action se prescrit par cinq ans (article 2224 du Code civil). Elle est donc prescrite depuis le 15 mars 2025.', PRET, [PRESCRIPTION])
        self.assertNotIn('15 mars 2025', v['texte'])
        self.assertIn('article 2224', v['texte'])
        self.assertEqual((v['retires'], v['etat'], v['word']), ([('15 mars 2025', 'date_non_calculee')], 'BLOQUE_GRAVE', False))

    def test_date_refaite_quand_tout_est_dans_la_phrase(self):
        v = F.passer('L’action se prescrit par cinq ans à compter du 15 mars 2021 (article 2224 du Code civil) : elle est prescrite depuis le 15 mars 2025.', PRET, [PRESCRIPTION])
        self.assertIn('prescrite depuis le 15 mars 2026', v['texte'])
        self.assertEqual(v['signales'], [('15 mars 2025 → 15 mars 2026', 'date_refaite')])

    def test_date_juste_gardee(self):
        for fin in ('15 mars 2026', '16 mars 2026'):      # dernier jour, ou premier jour où elle est acquise
            v = F.passer('L’action se prescrit par cinq ans à compter du 15 mars 2021 (article 2224 du Code civil) : elle est prescrite depuis le %s.' % fin, PRET, [PRESCRIPTION])
            self.assertEqual((v['retires'], v['signales']), ([], []))
            self.assertIn(fin, v['texte'])

    def test_fait_du_dossier_garde(self):
        pieces = [{'titre': 'Agenda', 'texte': 'Délai d’appel MARTIN : 2027-01-12'}, {'titre': 'Bail', 'texte': 'Bail conclu pour neuf ans à compter du 1er avril 2018'}]
        t = 'Le bail expire le 31 mars 2027. L’agenda porte un délai d’appel au 12 janvier 2027.'
        self.assertIn('31 mars 2027', F.passer(t, 'Quand finit le bail ?', [], pieces)['texte'])
        self.assertNotIn('31 mars 2028', F.passer(t.replace('mars 2027', 'mars 2028'), 'Quand finit le bail ?', [], pieces)['texte'])

    def test_date_d_un_evenement_jamais_changee_en_echeance(self):
        """Constaté le 31 décembre 2026 : « contrat reçu le 28 décembre 2026 » était devenu « le 7 janvier 2027 »."""
        regle = {'id': 'D1', 'titre': 'Article L330-3, Code de commerce', 'reference': 'Article L330-3, Code de commerce', 'sur': True,
                 'texte': 'Le document et le projet de contrat sont communiqués vingt jours minimum avant la signature du contrat.'}
        t = ('Le délai de vingt jours n’est pas respecté entre la réception du contrat le 28 décembre 2026 et la signature du 5 janvier 2027, car la présentation date du 18 décembre 2026 '
             '(article L330-3 du Code de commerce).')
        mail = {'titre': 'Courriel', 'texte': 'Date : 29 décembre 2026\nIl m’a envoyé la présentation le 18 décembre, puis le contrat hier 28 décembre. Signature le 5 janvier.'}
        v = F.passer(t, 'Le délai est-il respecté ?', [regle], [mail])
        self.assertIn('réception du contrat le 28 décembre 2026', v['texte'])
        self.assertEqual((v['retires'], v['signales']), ([], []))
        # la date ne figure nulle part : elle part ou elle est signalée, jamais remplacée par une autre
        absente = {'titre': 'Courriel', 'texte': 'Date : 29 décembre 2026\nIl m’a envoyé la présentation le 18 décembre. Signature le 5 janvier.'}
        self.assertNotIn('7 janvier 2027', F.passer(t, 'Le délai est-il respecté ?', [regle], [absente])['texte'])

    def test_annee_retrouvee(self):
        def lire(*t):
            return [d.isoformat() for d, _, _ in E.faits_dates(t)]
        self.assertEqual(lire('Date : 29 décembre 2026. Contrat reçu hier 28 décembre, signature le 5 janvier.'), ['2026-12-29', '2026-12-28', '2027-01-05'])
        self.assertEqual(lire('Le jugement du 20 octobre 2026 a été signifié le 5 novembre.'), ['2026-10-20', '2026-11-05'])
        self.assertEqual(lire('Information due avant le 31 mars de chaque année.', 'Le 30 février.'), [])


class Candidates(unittest.TestCase):
    def test_l_evenement_de_la_regle(self):
        regle = 'Le délai d’appel est d’un mois à compter de la signification du jugement (article 538 du Code de procédure civile).'
        self.assertEqual(E.candidates(regle, ['Le jugement du 20 octobre 2026 a été signifié le 5 novembre 2026.']),
                         ['Échéance possible, à confirmer : 5 décembre 2026 (1 mois après le 5 novembre 2026, la signification) ; délai de procédure : reportée au 7 décembre 2026.'])

    def test_plusieurs_evenements_plusieurs_echeances(self):
        regle = 'Le délai d’appel est d’un mois à compter de la signification du jugement (article 538 du Code de procédure civile).'
        out = E.candidates(regle, ['Signification à domicile le 5 novembre 2026.', 'Seconde signification, à personne, le 16 novembre 2026.'])
        self.assertEqual(len(out), 2)
        self.assertTrue(all(x.startswith('Échéance possible, à confirmer') for x in out))

    def test_evenement_absent_aucune_echeance(self):
        self.assertEqual(E.candidates('Le délai d’appel est d’un mois à compter de la signification du jugement.', ['Le jugement est du 20 octobre 2026.']), [])

    def test_prescription_sans_report(self):
        self.assertEqual(E.candidates('L’action se prescrit par cinq ans (article 2224 du Code civil).', [PRET]),
                         ['Échéance possible, à confirmer : 15 mars 2026 (5 ans après le 15 mars 2021, l’échéance de la somme due).'])


if __name__ == '__main__':
    unittest.main()

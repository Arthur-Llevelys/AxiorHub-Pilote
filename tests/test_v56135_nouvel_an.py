"""5.6.135 : dates sans année lues dans les premiers jours de janvier (« le 30 décembre » est passé, ce n'est pas la fin de l'année)."""
import unittest
from datetime import date, datetime, timedelta, timezone

from agent import creneaux56116 as C, lecteur56106 as L, maildigest562 as M, redaction56121 as RD, voice490 as V

NOUVEL_AN = date(2027, 1, 1)


class SansAnnee(unittest.TestCase):
    def _mention(self, texte, jour):
        return C.mentions(texte, jour)[0][2]

    def test_la_date_recente_appartient_a_l_annee_precedente(self):
        for jour, ecrit, attendu in ((NOUVEL_AN, '30 décembre', date(2026, 12, 30)), (NOUVEL_AN, '2 novembre', date(2026, 11, 2)),
                                     (date(2027, 2, 15), '20 décembre', date(2026, 12, 20))):
            with self.subTest(jour=jour, ecrit=ecrit):
                self.assertEqual(self._mention('le %s' % ecrit, jour), attendu)
                self.assertEqual(L._annee(attendu.day, attendu.month, None, jour), attendu)
                self.assertEqual(L.reperer_date('le %s' % ecrit, jour)['date'], '')   # date passée : aucune échéance proposée

    def test_les_autres_dates_ne_changent_pas(self):
        for jour, ecrit, attendu in ((NOUVEL_AN, '1er novembre', date(2027, 11, 1)), (NOUVEL_AN, '10 janvier', date(2027, 1, 10)),
                                     (date(2027, 3, 15), '30 décembre', date(2027, 12, 30)), (date(2026, 11, 20), '3 janvier', date(2027, 1, 3)),
                                     (date(2026, 12, 31), '30 décembre', date(2026, 12, 30)), (NOUVEL_AN, '30 décembre 2027', date(2027, 12, 30))):
            with self.subTest(jour=jour, ecrit=ecrit):
                self.assertEqual(self._mention('le %s' % ecrit, jour), attendu)
                self.assertEqual(L._annee(attendu.day, attendu.month, attendu.year if '2027' in ecrit else None, jour), attendu)

    def test_un_rappel_des_faits_n_est_pas_un_creneau_propose(self):
        maintenant = datetime(2027, 1, 1, 4, 0, tzinfo=timezone.utc)
        agenda = {'statut': 'injoignable', 'tz': timezone(timedelta(hours=1))}
        self.assertEqual(RD.controler_creneaux('Vous m’écriviez le mercredi 30 décembre à 9 h.', agenda, maintenant=maintenant), ([], [], []))

    def test_courriels_recus_un_jour_de_decembre(self):
        self.assertEqual(M.period('les courriels reçus le 30 décembre', NOUVEL_AN)[:2], (date(2026, 12, 30),) * 2)

    def test_dictee_jour_de_semaine_coherent(self):
        codes = lambda t: [x['code'] for x in V.date_warnings(t, NOUVEL_AN)]
        self.assertNotIn('jour_incoherent', codes('nous nous sommes vus mercredi 30 décembre'))
        self.assertIn('jour_incoherent', codes('nous nous sommes vus lundi 30 décembre'))


if __name__ == '__main__':
    unittest.main()

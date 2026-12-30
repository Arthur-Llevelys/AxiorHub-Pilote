"""5.6.135 : ni nom de famille déduit, ni date d'un fait réécrite par le programme."""
import unittest

from agent import delais135 as L, identites135 as I
from agent.fiabilite135 import passer

FICHE = 'Mme Odile Marvent, aide-soignante. En face : M. Paul Destrel. Enfants : Hugo, né le 12 février 2020, et Jade, née le 30 juin 2023.'


class NomDeduit(unittest.TestCase):
    def test_le_nom_d_un_parent_n_est_pas_donne_a_l_enfant(self):
        for nom in ('Marvent', 'Destrel', 'DESTREL'):
            texte, prenoms = I.controler('- Hugo %s, né le 12 février 2020 ;' % nom, [FICHE])
            self.assertEqual((texte, prenoms), ('- Hugo [À COMPLÉTER : nom de famille], né le 12 février 2020 ;', ['Hugo']))

    def test_ce_que_le_dossier_donne_reste(self):
        for texte, dossier in (('Mme Odile Marvent et M. Paul Destrel', FICHE), ('Hugo Destrel', FICHE + ' DESTREL Hugo est inscrit en CP.'), ('Hugo Destrel', FICHE + ' Hugo et Jade Destrel.'),
                               ('Maître Destrel', FICHE + ' Maître, bonjour.'), ('Hugo et Jade vivent avec leur mère.', FICHE), ('Tribunal Judiciaire de Lyon', FICHE),
                               ('la société Victor Destrel', FICHE + ' La société Victor, bailleur.')):
            self.assertEqual(I.controler(texte, [dossier]), (texte, []), texte)

    def test_l_avocat_le_lit(self):
        v = passer('Requête pour Mme Odile Marvent.\nEnfant : Hugo Marvent, né le 12 février 2020.', 'Rédige la requête au juge aux affaires familiales pour Mme Marvent', [], [{'titre': 'Fiche', 'texte': FICHE}])
        self.assertIn('Hugo [À COMPLÉTER : nom de famille]', v['texte'])
        self.assertIn(('Hugo', 'nom_deduit'), v['signales'])


class DateDUnFait(unittest.TestCase):
    def test_un_fait_accompli_garde_sa_date(self):
        for verbe in ('a licencié la salariée le', 'a été licenciée par lettre recommandée le', 'est décédé le', 'a reçu la lettre le'):
            t = 'Le fait est connu le 2 juin 2026 et on %s 18 juin 2026, soit dans le délai de deux mois.' % verbe
            self.assertNotIn('août', L.corriger(t, ['un délai de deux mois'], ['Connu le 2 juin 2026.'])[0], verbe)

    def test_une_echeance_fausse_est_refaite(self):
        for t in ('Signifié le 2 juin 2026, le délai de deux mois expire le 3 septembre 2026.', 'Signifié le 2 juin 2026, le délai de deux mois a expiré le 3 septembre 2026.'):
            self.assertIn('2 août 2026', L.corriger(t, ['un délai de deux mois'], ['Signifié le 2 juin 2026.'])[0])


if __name__ == '__main__':
    unittest.main()

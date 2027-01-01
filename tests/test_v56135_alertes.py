"""5.6.135 : fausses alertes relevées en rejouant d'anciens dossiers fictifs."""
import unittest

from agent import travaux135 as T


def manque(demande, piece=''):
    f = T.reconnaitre(demande)
    return ' | '.join(T.manquants(f, T._contexte(demande, [{'titre': 'Pièce', 'texte': piece}]), demande))


class DejaDit(unittest.TestCase):
    def test_la_partie_defendue(self):
        for x in ('Relis son contrat de franchise côté franchisée et donne-moi les points à négocier.', 'Relis l’annexe du contrat Kartelune pour l’Institut Merlovaux.',
                  'Relis ce contrat pour les Ateliers Pontbréhec.'):
            self.assertNotIn('que défend le cabinet', manque(x), x)
        self.assertIn('que défend le cabinet', manque('Relis ce contrat de franchise et donne-moi les points à négocier.'))
        self.assertIn('la partie défendue', manque('Rédige le contrat de licence de marque entre Orvelande et Clairmonde, trois ans.'))
        dit = manque('Rédige le bail dérogatoire de la SCI Quai Mordorelle, quinze mois. On est pour le bailleur.')
        self.assertNotIn('la partie défendue', dit)
        self.assertIn('l’identité complète', dit)      # elle, manque vraiment

    def test_la_forme_la_juridiction_la_cloture(self):
        self.assertNotIn('la forme de la société', manque('Rédige les statuts de la SCI Les Buis de Vaubrun.'))
        self.assertNotIn('la juridiction saisie', manque('Prépare la requête aux prud’hommes de Lyon pour Mme Tescovair.'))
        self.assertNotIn('l’audience', manque('Prépare la requête aux prud’hommes de Lyon pour Mme Tescovair.'))
        self.assertIn('l’audience', manque('Prépare l’assignation devant le tribunal judiciaire de Vienne contre le garage Tournebrède.'))
        self.assertNotIn('la date de clôture', manque('Prépare les décisions d’approbation des comptes de la SAS Hydropale au 30 septembre 2026.'))

    def test_une_livraison_n_a_ni_facture_ni_rib(self):
        self.assertNotIn('moyen de paiement', manque('Mise en demeure à Cuisines Crémaillac : la cuisine n’est toujours pas livrée. Quinze jours pour livrer.'))
        self.assertIn('moyen de paiement', manque('Mise en demeure : les travaux sont faits, la facture n’est pas payée.'))


if __name__ == '__main__':
    unittest.main()

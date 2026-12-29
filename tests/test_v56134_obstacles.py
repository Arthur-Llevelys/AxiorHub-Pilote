"""5.6.134 : ce qui change la voie d'un impayé — procédure collective du débiteur, prescription — vu dans les pièces, jamais inventé. Pièces fictives."""
from datetime import date
import unittest

from agent import az134 as A, producteurs134 as X
import test_v56134_az_parcours as P
from unittest.mock import patch

JUGEMENT = 'Courrier du 14 décembre 2026. Par jugement du 1er décembre 2026, le tribunal a ouvert le redressement judiciaire de BETA. Publication au BODACC le 10 décembre 2026.'


def piece(texte, nom='Courrier.pdf'):
    return {'nom': nom, 'chemin': '/D/' + nom, 'etag': 'e', 'texte': texte, 'erreur': ''}


class Lecture(unittest.TestCase):
    def test_procedure_vue(self):
        self.assertEqual([n for n, _ in X.procedure_collective([piece('Facture.'), piece(JUGEMENT, 'M.pdf')])], ['M.pdf'])
        self.assertEqual(X.limite_declaration([piece(JUGEMENT)]), ('2027-02-10', '2026-12-10'))

    def test_clause_ou_absence_ne_disent_rien(self):
        for t in ('En cas de redressement judiciaire du client, les sommes sont exigibles.', 'La société ne fait l’objet d’aucune liquidation judiciaire.',
                  'Le contrat est résilié si le client est en liquidation judiciaire.', 'Attestation : aucune procédure de sauvegarde en cours.', 'Le tribunal judiciaire de Lyon est compétent.'):
            self.assertEqual(X.procedure_collective([piece(t)]), [], t)

    def test_publication_absente_non_inventee(self):
        self.assertEqual(X.limite_declaration([piece('BETA a été placée en liquidation judiciaire le 1er décembre 2026.')]), ('', ''))
        self.assertEqual(X.limite_declaration([piece('Annonce au BODACC du 3 mai 2026 : dépôt des comptes.')]), ('', ''))

    def test_mois(self):
        self.assertEqual([X._plus_mois(*a) for a in (('2026-12-31', 2), ('2026-01-31', 1), ('2024-02-29', 60), ('2026-11-15', 1))], ['2027-02-28', '2026-02-28', '2029-02-28', '2026-12-15'])

    def test_acompte_annonce_n_est_pas_un_paiement(self):
        self.assertEqual(X.montants_du_texte('DEVIS du 12 mars 2026. Acompte de 30 % à la commande, soit 6 696,00 € TTC.', 'Devis.pdf'), [])
        self.assertEqual(X.montants_du_texte('Lettre du 2 juin 2026. Acompte de 6 696,00 € déjà déduit.', 'Lettre.pdf'), [])
        self.assertEqual([m['centimes'] for m in X.montants_du_texte('Relevé de compte.\n12 novembre 2026 virement reçu de BETA : 1 000,00 €', 'Relevé.pdf')], [100000])

    def test_plusieurs_factures_dans_un_fichier(self):
        une = 'FACTURE\nFacture n° K-%d du %s. Client : BETA.\nTotal HT : 100,00 €\nTotal TTC : %s €\nÉchéance : %s.\n'
        deux = une % (12, '4 mai 2026', '1 200,00', '3 juin 2026') + '\n' + une % (15, '9 mai 2026', '750,00', '20 juin 2026')
        self.assertEqual([(m['sorte'], m['centimes'], m['le'], m['reference'], m['source']) for m in X.montants_du_texte(deux, 'Factures K.pdf')],
                         [('creance', 120000, '2026-05-04', 'K-12', 'Factures K.pdf'), ('creance', 75000, '2026-05-09', 'K-15', 'Factures K.pdf')])
        self.assertEqual([X.exigible(x, le) for x, le in zip(X.factures_reunies(deux), ('2026-05-04', '2026-05-09'))], ['2026-06-03', '2026-06-20'])
        avec_avoir = une % (12, '4 mai 2026', '1 200,00', '3 juin 2026') + 'AVOIR n° A-31 du 6 juin 2026\nFacture n° K-12\nTotal TTC : 200,00 €'
        self.assertEqual([(m['sorte'], m['centimes'], m['reference']) for m in X.montants_du_texte(avec_avoir, 'Facture et avoir.pdf')], [('creance', 120000, 'K-12'), ('avoir', 20000, 'A-31')])
        page = une % (12, '4 mai 2026', '1 200,00', '3 juin 2026') + 'Facture n° K-12, page 2\nTotal TTC : 1 200,00 €'
        self.assertEqual((len(X.montants_du_texte(page, 'Facture K-12.pdf')), X.factures_melees(page), X.factures_melees(deux)), (1, False, False))
        self.assertTrue(X.factures_melees('FACTURE n° K-12 du 4 mai 2026 Total TTC : 1 200,00 € FACTURE n° K-15 du 9 mai 2026 Total TTC : 750,00 €'))

    def test_exigibilite(self):
        self.assertEqual([X.exigible(*a) for a in (('Payable à trente jours, soit le 5 juin 2026.', '2026-05-06'), ('Payable à 30 jours.', '2026-08-31'), ('Total TTC : 12 €', '2026-05-06'))],
                         ['2026-06-05', '2026-09-30', '2026-05-06'])

    def test_familles_de_pieces(self):
        v = X.trouvees([piece('Facture n° 4 du 1er juin 2026. Contrat du 3 mai.', 'P1.pdf'), piece('Rapport d’interventions, fiches signées. Facture à suivre.', 'P2.pdf'),
                        piece('Courriel de la société à son avocat. Envoyez une mise en demeure.', 'P3.pdf'), piece('Nous ne paierons le solde qu’avec une remise.', 'P4.pdf')])
        self.assertEqual(v, {'facture': ['P1.pdf'], 'livraison': ['P2.pdf'], 'reponse': ['P4.pdf']})


class ParcoursCollectif(P.Parcours):
    """Même harnais, IA simulée ; les essais du parcours ordinaire ne sont pas rejoués ici."""

    def test_declaration_proposee_puis_redigee(self):
        mid = self.creer()
        for nom, texte in {**P.PIECES, 'P5 Mandataire.pdf': JUGEMENT}.items():
            self.piece(mid, nom, texte)
        with patch.object(X, 'date', type('J', (date,), {'today': classmethod(lambda cls: date(2026, 12, 26))})):
            self.tourner(mid)
        r = self.ligne(mid)
        s, d = r['projets']['strategie'], r['projets']['delais']
        self.assertEqual(s['donnees']['voies'][0], 'declaration')
        for t in ('procédure collective', 'L. 622-21', '10 février 2027'):
            self.assertIn(t, s['texte'])
        self.assertIn('10 février 2027 — Déclarer la créance', d['texte'])
        self.assertTrue(any('exigible le 1er juillet 2026' in x and '1er juillet 2031' in x for x in d['donnees']['a_verifier']), d['donnees']['a_verifier'])
        self.assertIn('procédure collective', P.IA.analyses[-1][0])
        page = self.request('/conduite', cookie=self.cookie, query='id=' + mid)['body']
        self.assertIn('Déclarer la créance', page)
        self.geste(mid, 'valider', 'strategie', voie='declaration')
        self.tourner(mid)
        self.assertEqual(self.etats(mid)['acte-declaration'], 'a_decider')
        self.assertIn('déclaration de créance', P.IA.appels[-1][0])
        self.assertEqual(A.etape(self.ligne(mid)['plan'], 'acte-declaration')['titre'], 'Préparer la déclaration de créance')

    def test_sans_procedure_trois_voies(self):
        mid = self.creer()
        for nom, texte in P.PIECES.items():
            self.piece(mid, nom, texte)
        self.tourner(mid)
        self.assertIs(self.ligne(mid)['projets']['strategie']['donnees']['voies'], True)
        self.assertNotIn('Déclarer la créance', self.request('/conduite', cookie=self.cookie, query='id=' + mid)['body'])


for _n in [n for n in dir(P.Parcours) if n.startswith('test_')]:      # seuls les essais écrits ici
    setattr(ParcoursCollectif, _n, None)
del _n


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(loader.loadTestsFromTestCase(k) for k in (Lecture, ParcoursCollectif))


if __name__ == '__main__':
    unittest.main()

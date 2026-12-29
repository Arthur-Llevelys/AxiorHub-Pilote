"""5.6.135 (ERR-3) : un écrit qui part respecte les consignes du client et ne se trompe pas de débiteur."""
import unittest

from agent import fiabilite135 as F
from agent import mandat135 as M

NOTE = {'titre': 'Note du client', 'texte': 'Entre nous, je peux payer 3 000 euros au maximum. Je refuse la clause de non-concurrence. '
                                            'J’accepte un échéancier à condition que la pénalité de retard soit abandonnée.'}
FACTURE = {'titre': 'Facture F-1', 'texte': 'Facture F-1\nÉmetteur : Atelier Nord SARL\nClient : Boutique Sud SAS\nTotal TTC : 1 200 €'}
LETTRE = 'Rédige une lettre à la partie adverse.'


class Mandat(unittest.TestCase):
    def motifs(self, texte, *pieces):
        return [m for m, *_ in M.verifier(texte, list(pieces))]

    def test_plafond_refus_reserve(self):
        for texte, juste in (('Notre client propose de verser 4 500 euros pour solde de tout compte.', ['plafond']), ('Notre client propose de verser quatre mille cinq cents euros.', ['plafond']),
                             ('Notre client propose de verser 2 500 euros.', []), ('Notre client accepte la clause de non-concurrence.', ['refus']),
                             ('Notre client n’accepte pas la clause de non-concurrence.', []), ('Notre client accepte un échéancier.', ['reserve']),
                             ('Notre client accepte un échéancier, à condition que la pénalité soit abandonnée.', []), ('Vous proposez de verser 4 500 euros.', [])):
            self.assertEqual(self.motifs(texte, NOTE), juste, texte)

    def test_plancher(self):
        note = {'titre': 'Note du client', 'texte': 'J’accepte de transiger, mais au minimum 6 000 euros.'}
        self.assertEqual(self.motifs('Notre client accepte la somme de 4 000 euros.', note), ['plancher'])
        self.assertEqual(self.motifs('Notre client accepte la somme de 6 500 euros.', note), [])

    def test_engagement_non_demande(self):
        self.assertEqual(self.motifs('Notre cliente reconnaît sa responsabilité dans le retard.', NOTE), ['engagement'])
        self.assertEqual(self.motifs('Sans reconnaître sa responsabilité, notre cliente propose une réunion.', NOTE), [])
        self.assertEqual(self.motifs('Notre cliente reconnaît sa responsabilité dans le retard.'), [])      # aucune note : rien à comparer

    def test_parties_inversees(self):
        for texte, juste in (('Condamner la société Atelier Nord SARL à payer 1 200 euros.', ['parties']),
                             ('Condamner la société Boutique Sud SAS à payer à Atelier Nord SARL la somme de 1 200 euros.', []),
                             ('La société Atelier Nord SARL reste devoir à Boutique Sud SAS la somme de 1 200 euros.', ['parties']),
                             ('Boutique Sud SAS reste devoir la somme de 1 200 euros à Atelier Nord SARL.', [])):
            self.assertEqual(self.motifs(texte, FACTURE), juste, texte)

    def test_l_ecrit_ne_part_pas_et_l_avocat_voit_pourquoi(self):
        v = F.passer('Madame, notre client accepte la clause de non-concurrence. Il vous remercie de votre réponse.', LETTRE, [], [NOTE])
        self.assertEqual((v['etat'], v['word'], F.motif_arret(v)), ('BLOQUE_GRAVE', False, 'mandat_du_client_a_verifier'))
        lignes = F.presenter(v)[1]
        self.assertTrue(any('Je refuse la clause de non-concurrence' in x and 'Note du client' in x for x in lignes), lignes)
        self.assertNotIn('Je refuse', v['texte'])

    def test_un_travail_interne_n_est_pas_arrete(self):
        self.assertEqual(F.passer('Notre client accepte un échéancier.', 'Résume la note du client.', [], [NOTE])['mandat'], [])


if __name__ == '__main__':
    unittest.main()

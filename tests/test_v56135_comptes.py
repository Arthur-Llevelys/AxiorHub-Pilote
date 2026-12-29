"""5.6.135 (CAL-1) : compte des pièces fait par le programme. Entreprises et sommes fictives."""
import unittest

from agent import comptes135 as C


def facture(numero, total, le='3 mars 2025', genre='FACTURE', plus=''):
    return '%s n° %s\nDate : %s\n%s\nTotal TTC : %s €\n' % (genre, numero, le, plus, total)


def pieces(*textes):
    return [{'titre': t, 'texte': x} for t, x in textes]


class Compte(unittest.TestCase):
    def test_une_facture_presente_deux_fois_ne_compte_qu_une_fois(self):
        c = C.compte(pieces(('facture F-101.pdf', facture('F-101', '1 200,00')), ('annexe mise en demeure.pdf', facture('F-101', '1 200,00')), ('facture F-102.pdf', facture('F-102', '800,50', '5 avril 2025'))))
        self.assertEqual((c['total'], len(c['lignes']), c['doutes']), (200050, 2, []))
        self.assertEqual(c['lignes'][0]['pieces'], ['facture F-101.pdf', 'annexe mise en demeure.pdf'])

    def test_avoir_et_reglement_deduits_une_seule_fois(self):
        c = C.compte(pieces(('facture.pdf', facture('F-11', '3 000,00')), ('avoir.pdf', facture('A-1', '500,00', '10 mars 2025', 'AVOIR')),
                            ('releve.txt', 'Relevé de compte\nVirement reçu de 1 000,00 € le 20 mars 2025.'), ('courriel.txt', 'Nous confirmons le virement de 1 000,00 € le 20 mars 2025.')))
        self.assertEqual(c['total'], 150000)
        dit = C.dire(c)[0]
        for x in ('3 000', '500', '1 000', '1 500', 'facture.pdf', 'releve.txt', 'hors intérêts'):
            self.assertIn(x, dit.replace('\u202f', ' ').replace('\u00a0', ' '))

    def test_le_doute_ne_donne_aucun_total(self):
        cas = {
            'meme numero, deux montants': pieces(('a.pdf', facture('F-11', '1 200,00')), ('b.pdf', facture('F-11', '1 500,00'))),
            'numeros non lus': pieces(('a.pdf', facture('?', '1 200,00')), ('b.pdf', facture('?', '1 500,00'))),
            'deux monnaies': pieces(('a.pdf', facture('F-11', '1 200,00')), ('b.pdf', facture('F-12', '900,00', plus='soit 980 USD'))),
            'deux emetteurs': pieces(('a.pdf', facture('F-11', '1 200,00', plus='SIRET 111 111 111 00011')), ('b.pdf', facture('F-12', '900,00', plus='SIRET 222 222 222 00022'))),
            'meme versement, deux dates': pieces(('a.pdf', facture('F-11', '1 200,00')), ('b.txt', 'Virement reçu de 400,00 € le 20 mars 2025.'), ('c.txt', 'Virement reçu de 400,00 € le 22 mars 2025.')),
        }
        for nom, p in cas.items():
            c = C.compte(p)
            self.assertIsNone(c['total'], nom)
            self.assertTrue(c['doutes'], nom)
            self.assertIn('sans total', C.dire(c)[0], nom)

    def test_deux_versements_egaux_du_meme_releve_comptent_tous_les_deux(self):
        c = C.compte(pieces(('a.pdf', facture('F-11', '1 200,00')), ('b.txt', 'Virement reçu de 400,00 € le 20 mars 2025.\nVirement reçu de 400,00 € le 20 avril 2025.')))
        self.assertEqual(c['total'], 40000)

    def test_un_solde_faux_est_repere(self):
        c = C.compte(pieces(('a.pdf', facture('F-11', '3 000,00')), ('b.txt', 'Virement reçu de 1 000,00 € le 20 mars 2025.')))
        self.assertEqual([x for x, _ in C.ecarts('Il reste dû la somme de 1 000 €. Le solde dû s’élève à **2 500 €**.', c)], ['2 500'])
        for juste in ('Le solde dû est de 2 000 €.', 'Le principal de 3 000,00 € a été facturé.', 'Une indemnité de 40 € s’ajoute.'):
            self.assertEqual(C.ecarts(juste, c), [], juste)

    def test_rien_a_compter(self):
        for p in ([], pieces(('note.txt', 'Le client passera demain.')), pieces(('a.pdf', facture('F-11', '3 000,00')))):
            self.assertEqual(C.dire(C.compte(p)), [])

    def test_le_travail_complet_signale_le_solde_faux(self):
        from agent import travail133 as T
        p = pieces(('a.pdf', facture('F-11', '3 000,00')), ('b.txt', 'Virement reçu de 1 000,00 € le 20 mars 2025.'))
        reference = '\n'.join(x['texte'] for x in p) + ' 2 500 €'
        self.assertIn('calcul', [x[0] for x in T.verifier('Le solde dû s’élève à 2 500 €.', reference, (), C.compte(p))])
        self.assertNotIn('calcul', [x[0] for x in T.verifier('Le solde dû s’élève à 2 000 €.', reference, C.dire(C.compte(p)), C.compte(p))])


if __name__ == '__main__':
    unittest.main()

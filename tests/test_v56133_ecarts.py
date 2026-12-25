"""5.6.133 (lot DIF) : écarts entre deux versions d'une pièce. Textes fictifs."""
import unittest

from agent import ecarts133 as E

ARTICLES = ['Article 1. Le présent contrat couvre les locaux situés 4 rue des Essais à Villeneuve.',
            'Article 2. La garantie est de 100 000 € par sinistre.',
            'Article 3. L’assuré déclare tout sinistre dans un délai de cinq jours.',
            'Article 4. La prime annuelle est payable le 1er mars 2026.',
            'Article 5. Le contrat est conclu avec la société Zorval pour une durée d’un an.',
            'Article 6. L’assureur doit indemniser l’assuré si le dommage est prouvé.']


def texte(articles, page=2):
    return '\n'.join('[Page %d]\n%s' % (i // page + 1, '\n\n'.join(articles[i:i + page])) for i in range(0, len(articles), page))


class Ecarts(unittest.TestCase):
    def un(self, avant, apres, **k):
        r = E.comparer(avant, apres, **k)
        self.assertEqual(len(r['ecarts']), 1, r)
        return r['ecarts'][0]

    def test_recette_du_cahier_contrat_d_assurance(self):
        neuf = [ARTICLES[0], ARTICLES[5], 'Article 2. La garantie est de 50 000 € par année.', *ARTICLES[2:5]]
        r = E.comparer(texte(ARTICLES), texte(neuf))
        premier = r['ecarts'][0]
        self.assertEqual((premier['sorte'], premier['natures']), ('modifie', ['montant']))
        self.assertIn('100 000 € par sinistre', premier['avant'])
        self.assertIn('50 000 € par année', premier['apres'])
        self.assertEqual([x['sorte'] for x in r['ecarts'][1:]], ['deplace'])
        self.assertEqual((r['ecarts'][1]['page_avant'], r['ecarts'][1]['page_apres']), (3, 1))
        self.assertEqual((r['etat'], r['importants']), ('nouvelle', 1))

    def test_chaque_nature_est_reconnue(self):
        for avant, apres, nature in (
                ('Le vendeur garantit le chiffre remis.', 'Le vendeur ne garantit pas le chiffre remis.', 'negation'),
                ('La vente aura lieu le 1er mars 2026 à Lyon.', 'La vente aura lieu le 02/03/2026 à Lyon.', 'date'),
                ('Le préavis applicable est de trois mois.', 'Le préavis applicable est de six mois.', 'date'),
                ('Le bail est signé par la société Zorval et son bailleur.', 'Le bail est signé par la société Kervilac et son bailleur.', 'identite'),
                ('Le prêteur remet les fonds au client désigné.', 'Le prêteur remet les fonds au client désigné si les garanties sont prises.', 'condition'),
                ('Le locataire peut entretenir la chaudière chaque année.', 'Le locataire doit entretenir la chaudière chaque année.', 'obligation'),
                ('Le délai court selon l’article 1641 du code civil applicable.', 'Le délai court selon l’article 1648 du code civil applicable.', 'reference'),
                ('Le prix est de 1 200 euros HT pour ce lot.', 'Le prix est de 1 200 euros TTC pour ce lot.', 'montant'),
                ('Der Mieter zahlt 900 € und haftet voll.', 'Der Mieter zahlt 900 € und haftet nicht voll.', 'negation'),
                ('The seller shall deliver within two weeks of order.', 'The seller may deliver within two weeks of order.', 'obligation')):
            x = self.un('Phrase stable. ' + avant, 'Phrase stable. ' + apres)
            self.assertIn(nature, x['natures'], (avant, x))
            self.assertEqual(x['sorte'], 'modifie')

    def test_mise_en_page_et_typographie_ne_sont_pas_des_ecarts(self):
        a = 'Le vendeur remet « les clés » à l’acquéreur. Le prix est de 100 000 euros.'
        for b in ('Le vendeur remet\nles  clés à l\'acquéreur.\n[Page 2]\nLe prix est de 100\u00a0000 euros.', 'Le vendeur re-\nmet "les clés" à l’acquéreur. Le prix est de 100000 euros.'):
            self.assertEqual(E.comparer(a, b)['etat'], 'identique', b)

    def test_en_tete_repete_et_page_decalee(self):
        def doc(debut):
            return '\n'.join('[Page %d]\nCabinet Fictif page %d\n%s' % (n, n, a) for n, a in enumerate(ARTICLES, debut))
        self.assertEqual(E.comparer(doc(1), doc(4))['etat'], 'identique')

    def test_meilleure_lecture_d_un_scan(self):
        a, b = 'La somme de 1O 5OO euros est due au bailleur. Le loca taire est absent du logement.', 'La somme de 10 500 euros est due au bailleur. Le locataire est absent du logement.'
        self.assertEqual(E.comparer(a, b, scan=True)['etat'], 'lecture')
        self.assertEqual(E.comparer(a, a.replace('5OO', '6OO'), scan=True)['etat'], 'nouvelle')   # un montant différent n'est jamais « une lecture »

    def test_ajout_retrait_et_lecture_partielle(self):
        self.assertEqual(self.un(texte(ARTICLES[:5]), texte(ARTICLES))['sorte'], 'ajoute')
        self.assertEqual(self.un(texte(ARTICLES), texte(ARTICLES[:5]))['sorte'], 'retire')
        r = E.comparer(texte(ARTICLES), texte(ARTICLES[:5]), partielle=True)
        self.assertEqual((r['ecarts'][0]['sorte'], r['partiel']), ('non_relu', True))

    def test_deplacement_avec_changement_de_montant(self):
        a = ARTICLES
        b = [ARTICLES[4], ARTICLES[5], ARTICLES[0], ARTICLES[2], ARTICLES[3], 'Article 2. La garantie est de 80 000 € par sinistre.']
        sortes = {x['sorte']: x for x in E.comparer(texte(a), texte(b))['ecarts']}
        self.assertIn('montant', sortes['deplace_modifie']['natures'])
        self.assertNotIn('retire', sortes)

    def test_vides_et_abreviations(self):
        self.assertEqual(E.comparer('', 'Texte.')['etat'], 'illisible')
        self.assertEqual([p[0] for p in E.phrases('M. Durand et Me Petit sont venus. Voir art. 12 du code.')], ['M. Durand et Me Petit sont venus.', 'Voir art. 12 du code.'])

    def test_long_document_en_temps_raisonnable(self):
        import time
        a = ['Paragraphe %d : le lot numéro %d reste conforme au plan remis par le maître d’ouvrage.' % (i, i * 7) for i in range(3000)]
        b = list(a)
        b[1500] = 'Paragraphe 1500 : le lot numéro 10500 coûte désormais 4 200 euros au maître d’ouvrage.'
        t = time.monotonic()
        r = E.comparer(texte(a, 20), texte(b, 20))
        self.assertEqual(len(r['ecarts']), 1)
        self.assertLess(time.monotonic() - t, 30)


if __name__ == '__main__':
    unittest.main()

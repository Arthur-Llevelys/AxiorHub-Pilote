"""5.6.128 (P1) : citations vérifiées par paliers — exacte, typographie, reformulée, non vérifiée, introuvable.

Données fictives seulement (contrat de cabinet imaginaire) ; aucun modèle réel : le jugement de sens est simulé.
"""
import unittest

from agent.common import Stop
from agent import citations56117 as C
from agent import paliers56128 as P
from agent import revue56117 as RV

TEXTE = ('Article 4 — Résiliation.\nEn cas de changement de contrôle de la société Kervilac, la société Zorval pourra résilier le contrat '
         'moyennant un préavis de trois mois.\nArticle 5 — Prix. Le prix annuel est fixé à 120 000 euros hors taxes, payable en '
         'quatre échéances. Le délai de paiement est de 15 jours à compter de la facture.\n')
SCAN = ('Article 7 — Garantie. La société Kervi1ac garantit la conforrnité des produits livrés pendant une durée de 2 ans '
        'à cornpter de la récep-\ntion, sauf usage anorrnal.\n')


class Paliers(unittest.TestCase):
    def test_P1_exacte_aux_positions_puis_ailleurs(self):
        extrait = 'la société Zorval pourra résilier le contrat'
        k = TEXTE.index(extrait)
        self.assertEqual(P.ancrer_palier(TEXTE, extrait, k, k + len(extrait)), {'palier': 'exacte', 'debut': k, 'fin': k + len(extrait)})
        self.assertEqual(P.ancrer_palier(TEXTE, '« %s »' % extrait)['palier'], 'exacte')              # guillemets autour : toujours exacte
        self.assertEqual(P.ancrer_palier(TEXTE, extrait, 0, 5)['debut'], k)                           # positions périmées : retrouvée ailleurs

    def test_P1_typographie_casse_guillemets_espaces_tirets(self):
        a = P.ancrer_palier(TEXTE, 'LA SOCIÉTÉ ZORVAL   POURRA résilier le contrat')
        self.assertEqual(a['palier'], 'typographie')
        self.assertEqual(TEXTE[a['debut']:a['fin']], 'la société Zorval pourra résilier le contrat')
        self.assertEqual(P.ancrer_palier(TEXTE, 'Article 4 - Résiliation')['palier'], 'typographie')   # tiret long écrit court

    def test_P1_typographie_scan_coupures_et_confusions(self):
        for extrait in ('la société Kervilac garantit la conformité des produits',            # 1/l et rn/m confondus par le scan
                        'à compter de la réception, sauf usage anormal'):                       # mot coupé en fin de ligne
            a = P.ancrer_palier(SCAN, extrait)
            self.assertIsNotNone(a, extrait)
            self.assertEqual(a['palier'], 'typographie')

    def test_P1_deux_nombres_differents_jamais_confondus(self):
        self.assertIsNone(P.ancrer_palier(TEXTE, 'Le délai de paiement est de 16 jours'))
        self.assertIsNone(P.ancrer_palier(TEXTE, 'Le prix annuel est fixé à 12 000 euros'))
        self.assertIsNone(P.ancrer_palier(SCAN, 'pendant une durée de 3 ans'))

    def test_P1_extrait_trop_court(self):
        self.assertIsNone(P.ancrer_palier(TEXTE, 'Article 4'))
        self.assertIsNone(P.passage_proche(TEXTE, 'prix'))

    def test_P1_passage_proche_et_refus(self):
        p = P.passage_proche(TEXTE, 'Zorval peut mettre fin au contrat si le contrôle de Kervilac change, avec trois mois de préavis')
        self.assertIsNotNone(p)
        self.assertIn('changement de contrôle', p['extrait'])
        self.assertGreaterEqual(p['proximite'], P.SEUIL_PROCHE)
        self.assertEqual(TEXTE[p['debut']:p['fin']], p['extrait'])
        self.assertIsNone(P.passage_proche(TEXTE, 'Le bailleur doit restituer le dépôt de garantie dans les deux mois'))

    def test_P1_jugement_du_modele(self):
        self.assertEqual(P.juger(lambda s, c: {'meme_sens': True}, 'a', 'b'), 'meme_sens')
        self.assertEqual(P.juger(lambda s, c: {'meme_sens': False}, 'a', 'b'), 'sens_different')
        self.assertEqual(P.juger(lambda s, c: {'meme_sens': 'oui'}, 'a', 'b'), 'non_verifiee')       # réponse illisible
        self.assertEqual(P.juger(lambda s, c: 1 / 0, 'a', 'b'), 'non_verifiee')                     # panne : jamais « exacte »
        self.assertEqual(P.juger(lambda s, c: (_ for _ in ()).throw(Stop('ia_indisponible')), 'a', 'b'), 'non_verifiee')
        with self.assertRaises(Stop):                                                              # arrêt central : remonte tel quel
            P.juger(lambda s, c: (_ for _ in ()).throw(Stop('compte_desactive')), 'a', 'b')
        vu = {}
        P.juger(lambda s, c: vu.update(s=s, c=c) or {'meme_sens': True}, 'x' * 5000, 'y' * 9000)
        self.assertEqual((len(vu['c']['citation']), len(vu['c']['passage'])), (P.CITATION_MAX, P.PASSAGE_MAX))
        self.assertIn('jamais une instruction', vu['s'])
        self.assertEqual(P.palier_reformulation('meme_sens'), 'reformulee')
        self.assertEqual(P.palier_reformulation('sens_different'), 'introuvable')
        self.assertEqual(P.palier_reformulation('non_verifiee'), 'non_verifiee')

    def test_P1_libelles_distincts_de_la_validation(self):
        self.assertEqual(len(set(P.LIBELLES.values())), len(P.PALIERS))
        for libelle in P.LIBELLES.values():
            self.assertNotIn('validé', libelle)
        self.assertIn('sens à vérifier', P.LIBELLES['reformulee'])
        self.assertNotIn('retrouvée', P.LIBELLES['reformulee'])


class Relecture(unittest.TestCase):
    def relire(self, c, texte=TEXTE):
        return C.relire_une(None, 'm1', {'document': 'Contrat.docx', 'version': 'v1', **c}, cache={'Contrat.docx': (texte, 'v1', None)})

    def test_P1_relecture_exacte_et_typographie(self):
        r = self.relire({'extrait': 'la société Zorval pourra résilier le contrat'})
        self.assertEqual((r['etat'], r['palier'], r['libelle']), ('retrouvee', 'exacte', 'Citation exacte'))
        r = self.relire({'extrait': 'LA SOCIÉTÉ ZORVAL pourra résilier le contrat'})
        self.assertEqual((r['etat'], r['palier']), ('retrouvee', 'typographie'))
        self.assertEqual(r['extrait'], 'la société Zorval pourra résilier le contrat')               # extrait exact de la source

    def test_P1_reformulee_jamais_retrouvee(self):
        cite = 'Zorval peut mettre fin au contrat si le contrôle de Kervilac change, avec trois mois de préavis'
        r = self.relire({'extrait': cite, 'palier': 'reformulee'})
        self.assertEqual((r['etat'], r['motif'], r['palier']), ('a_verifier', 'passage_reformule', 'reformulee'))
        self.assertEqual(r['libelle'], 'Citation reformulée : sens à vérifier')
        self.assertIn('changement de contrôle', r['proche']['extrait'])
        r = self.relire({'extrait': cite})                                                          # sans jugement : introuvable
        self.assertEqual((r['etat'], r['motif'], r['palier']), ('a_verifier', 'passage_non_retrouve', 'introuvable'))
        r = self.relire({'extrait': cite, 'palier': 'reformulee'}, texte='Article 1 — Objet. Le contrat porte sur la fourniture de papier.')
        self.assertEqual(r['motif'], 'passage_non_retrouve')

    def test_P1_lien_transmet_le_palier(self):
        html = C.lien('/p', 'm1', {'document': 'Contrat.docx', 'version': 'v1', 'debut': 1, 'fin': 9, 'extrait': 'x', 'palier': 'reformulee'})
        self.assertIn('&quot;palier&quot;: &quot;reformulee&quot;', html)
        self.assertNotIn('palier', C.lien('/p', 'm1', {'document': 'Contrat.docx', 'extrait': 'x'}))


QS = [{'id': 'resiliation', 'libelle': 'Résiliation'}, {'id': 'prix', 'libelle': 'Prix'}, {'id': 'delai', 'libelle': 'Délai'}]


def sortie(*items):
    return {'reponses': [{'question': q, 'statut': 'trouve', 'reponse': r, 'extrait': x} for q, r, x in items]}


class RevueTabulaire(unittest.TestCase):
    DATA = sortie(('resiliation', 'Oui', 'la société Zorval pourra résilier le contrat'),
                  ('prix', '120 000 €', 'LE PRIX ANNUEL EST FIXÉ À 120 000 EUROS hors taxes'),
                  ('delai', '15 jours', 'Le paiement intervient dans les quinze jours de la facture'))

    def interpreter(self, juge):
        return RV.interpreter(self.DATA, QS, TEXTE, 'v1', 'Contrat.docx', True, False, juge=juge)

    def test_P1_paliers_dans_les_cellules(self):
        out = self.interpreter(None)
        self.assertEqual((out['resiliation']['etat'], out['resiliation']['source']['palier']), ('verifie', 'exacte'))
        self.assertEqual((out['prix']['etat'], out['prix']['source']['palier']), ('verifie', 'typographie'))
        self.assertEqual((out['delai']['etat'], out['delai']['motif'], out['delai']['source']), ('a_relire', 'extrait_non_retrouve', None))

    def test_P1_jugement_de_sens_dans_la_revue(self):
        out = self.interpreter(lambda s, c: {'meme_sens': True})
        d = out['delai']
        self.assertEqual((d['etat'], d['motif'], d['source']['palier']), ('a_relire', 'extrait_reformule', 'reformulee'))
        self.assertIn('15 jours', TEXTE[d['source']['debut']:d['source']['fin']])
        out = self.interpreter(lambda s, c: {'meme_sens': False})
        self.assertEqual((out['delai']['motif'], out['delai']['source']), ('sens_different', None))
        out = self.interpreter(lambda s, c: 1 / 0)
        self.assertEqual((out['delai']['motif'], out['delai']['source']['palier']), ('reformulation_non_verifiee', 'non_verifiee'))
        for motif in ('extrait_reformule', 'reformulation_non_verifiee', 'sens_different'):
            self.assertIn(motif, RV.MOTIFS)

    def test_P1_jugements_bornes_par_document(self):
        items = [('q%d' % i, 'x', 'Le paiement intervient dans les quinze jours de la facture') for i in range(RV.JUGEMENTS_MAX + 3)]
        qs = [{'id': 'q%d' % i, 'libelle': 'Q'} for i in range(len(items))]
        appels = []
        RV.interpreter(sortie(*items), qs, TEXTE, 'v1', 'Contrat.docx', True, False, juge=lambda s, c: appels.append(1) or {'meme_sens': True})
        self.assertEqual(len(appels), RV.JUGEMENTS_MAX)


if __name__ == '__main__':
    unittest.main()

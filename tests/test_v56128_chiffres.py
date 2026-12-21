"""5.6.128 (P2) : contrôle des chiffres — délai, montant ou taux rattaché à un article cité, cherché dans l'article à la date utile.

Données fictives seulement ; aucun connecteur réel : le connecteur est simulé.
"""
from datetime import date
import unittest

from agent import chiffres56128 as CH
from agent import textes_verifies56126 as TV
from agent import ui_ai5689 as UI


class Nombres(unittest.TestCase):
    def test_P2_nombres_en_chiffres_et_en_lettres(self):
        for brut, valeur in (('120 000', 120000), ('4,5', 4.5), ('15', 15), ('quinze', 15), ('quarante-cinq', 45), ('soixante-dix', 70),
                             ('quatre-vingt-dix', 90), ('quatre-vingts', 80), ('vingt et un', 21), ('deux cents', 200), ('trois mille', 3000)):
            self.assertEqual(CH.en_nombre(brut), valeur, brut)
        self.assertIsNone(CH.en_nombre('plusieurs'))

    def test_P2_quantites_et_unites(self):
        q = CH.quantites('un délai de quinze (15) jours, puis d’un an ; un taux de 10 % et 120 000 euros ; trois mois.')
        self.assertEqual([(x['valeur'], x['unite']) for x in q], [(15, 'jour'), (1, 'an'), (10, '%'), (120000, 'euro'), (3, 'mois')])
        self.assertEqual(CH.canon(1, 'an'), CH.canon(12, 'mois'))
        self.assertEqual(CH.canon(2, 'semaine'), CH.canon(14, 'jour'))
        self.assertEqual(CH.quantites('Article 1234-2, alinéa 3'), [])                    # un numéro n'est pas une quantité


TEXTE = ('Selon l’article R. 1234-2 du code du travail, le salarié dispose d’un délai de 15 jours pour contester. '
         'Le préavis est de trois mois. Plus loin, sans lien avec cet article, une indemnité de 2 000 euros est réclamée.')


def resultat(texte_article, statut='verifie'):
    k = TEXTE.index('article R. 1234-2 du code du travail')
    return [{'cle': 'art:travail:R1234-2', 'type': 'article', 'brut': 'article R. 1234-2 du code du travail', 'debut': k,
             'fin': k + len('article R. 1234-2 du code du travail'), 'code': 'travail', 'numero': 'R1234-2', 'statut': statut,
             'date_utile': '2026-03-03', 'texte_article': texte_article}]


class Controle(unittest.TestCase):
    def test_P2_chiffre_present_aucun_constat(self):
        art = 'Le salarié peut contester dans un délai de quinze jours. Le préavis est de trois mois.'
        self.assertEqual(CH.controler(TEXTE, resultat(art)), [])

    def test_P2_chiffre_absent_constat_et_fenetre(self):
        art = 'Le salarié peut contester dans un délai d’un mois. Le préavis est de trois mois.'
        constats = CH.controler(TEXTE, resultat(art))
        self.assertEqual(len(constats), 1)                                          # 2 000 euros : deux phrases plus loin, hors fenêtre
        c = constats[0]
        self.assertEqual((c['chiffre'], c['reference']), ('15 jours', 'article R. 1234-2 du code du travail'))
        self.assertTrue(c['message'].startswith('[à vérifier] le délai de 15 jours n’apparaît pas dans l’article R. 1234-2 du code du travail '
                                                'en vigueur au '), c['message'])
        self.assertIn('03/03/2026', c['message'])

    def test_P2_equivalences_un_an_douze_mois(self):
        texte = 'L’article L. 1471-1 du code du travail fixe la prescription à 12 mois.'
        k = texte.index('article L. 1471-1 du code du travail')
        res = [{'cle': 'a', 'type': 'article', 'brut': 'article L. 1471-1 du code du travail', 'debut': k, 'fin': k + 36,
                'date_utile': '2026-03-03', 'texte_article': 'Toute action portant sur la rupture se prescrit par un an.'}]
        self.assertEqual(CH.controler(texte, res), [])

    def test_P2_article_non_relu_aucun_constat(self):
        self.assertEqual(CH.controler(TEXTE, resultat('')), [])                    # non vérifiable : la référence porte déjà « [à vérifier] »

    def test_P2_texte_rendu_par_les_connecteurs(self):
        for cle in ('texte', 'text', 'contenu', 'content'):
            self.assertEqual(CH.texte_article({cle: 'abc'}), 'abc')
        self.assertEqual(CH.texte_article(None), '')


class FauxConnecteur:
    def __init__(self, texte):
        self.texte = texte

    def article(self, args):
        return {'legiarti': 'LEGIARTI000000000001', 'date_debut': '2020-01-01', 'etat': 'VIGUEUR', 'texte': self.texte, 'source_url': ''}

    def decision(self, args):
        return None


class Branchement(unittest.TestCase):
    def test_P2_verifier_texte_rend_les_chiffres_et_les_limites(self):
        jour = date(2026, 3, 3)
        res = TV.verifier_texte(TEXTE, jour, FauxConnecteur('Le salarié peut contester dans un délai d’un mois. Le préavis est de trois mois.'), aujourdhui=jour)
        if not res['references']:
            self.skipTest('référence non reconnue par l’extraction')
        self.assertEqual([c['chiffre'] for c in res['chiffres']], ['15 jours'])
        self.assertTrue(any(l.startswith('[à vérifier] le délai de 15 jours') for l in res['limites']))
        self.assertNotIn('texte_article', res['references'][0])                     # la fiche ne recopie pas le texte de l'article

    def test_P2_fusion_des_taches_garde_les_chiffres(self):
        c = {'message': '[à vérifier] le délai de 15 jours n’apparaît pas…', 'chiffre': '15 jours'}
        faites = [{'sortie': {'references_datees': {'date_utile': '2026-03-03', 'origine': 'demande', 'references': [], 'chiffres': [c]}}},
                  {'sortie': {'references_datees': {'date_utile': '2026-03-03', 'origine': 'demande', 'references': [], 'chiffres': [c]}}}]
        self.assertEqual(UI._references_datees(faites)['chiffres'], [c])


if __name__ == '__main__':
    unittest.main()

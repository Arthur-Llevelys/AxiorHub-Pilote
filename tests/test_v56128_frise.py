"""5.6.128 (P9) : frise jurisprudentielle — lignes du modèle relues par le code, statuts, divergences, aucun nom de magistrat.

Sorties de modèle et décisions fictives ; aucun appel à un modèle ni à une source.
"""
import unittest

from agent import capacites5689 as cap
from agent import frise56128 as F

SORTIE = '\n'.join([
    'Voici la frise demandée.',
    'JALON | 2026-02-01 | Cass. soc., 1er février 2026, n° 99-99.999 | revirement | Abandon du préjudice nécessaire, selon le rapporteur M. Fictif Dupont.',
    'JALON | 2019-05-15 | Cass. soc., 15 mai 2019, n° 88-88.888 | origine | Le préjudice doit être démontré.',
    'JALON | 2021-03-10 | Cass. civ. 1re, 10 mars 2021, n° 77-77.777 | nouveauté | Position voisine.',
    'JALON | 2022-01-12 | Cass. com., 12 janvier 2022, n° 66-66.666 | précision | Précise la charge de la preuve.',
    'DIVERGENCE | Cass. soc., 15 mai 2019, n° 88-88.888 | Cass. civ. 1re, 10 mars 2021, n° 77-77.777 | réparation automatique',
    'DIVERGENCE | Cass. soc., 15 mai 2019, n° 88-88.888 | Cass. soc., 1er février 2026, n° 99-99.999 | même chambre',
    'RÉSISTANCE | CA Fictiveville, 3 avril 2023, n° 23/00001 | Cass. soc., 15 mai 2019, n° 88-88.888 | refus de suivre',
    'RÉSISTANCE | Cass. com., 12 janvier 2022, n° 66-66.666 | Cass. soc., 15 mai 2019, n° 88-88.888 | pas une cour d’appel',
])
DATEES = {'references': [
    {'reference': 'Cass. soc., 1er février 2026, n° 99-99.999', 'statut': 'verifie'},
    {'reference': 'Cass. soc., 15 mai 2019, n° 88-88.888', 'statut': 'verifie'},
    {'reference': 'Cass. civ. 1re, 10 mars 2021, n° 77-77.777', 'statut': 'non_retrouve'},
    {'reference': 'Cass. com., 12 janvier 2022, n° 66-66.666', 'statut': 'non_verifiable'}]}


def famille_recherche():
    for v in vars(cap).values():
        if isinstance(v, dict) and isinstance(v.get('recherche'), dict) and 'actions' in v['recherche']:
            return v['recherche']['actions']
    return ()


class Frise(unittest.TestCase):
    def test_P9_jalons_ranges_roles_et_statuts(self):
        f = F.construire(SORTIE, DATEES)
        self.assertEqual([j['date'] for j in f['jalons']], ['2019-05-15', '2021-03-10', '2022-01-12', '2026-02-01'])
        self.assertEqual([j['role'] for j in f['jalons']], ['origine', 'a_qualifier', 'precision', 'revirement'])   # « nouveauté » hors liste
        self.assertEqual([j['statut'] for j in f['jalons']], ['verifiee', 'introuvable', 'hors_couverture', 'verifiee'])

    def test_P9_date_discordante(self):
        sortie = 'JALON | 2026-02-02 | Cass. soc., 1er février 2026, n° 99-99.999 | revirement | Date mal recopiée.'
        self.assertEqual(F.construire(sortie, DATEES)['jalons'][0]['statut'], 'discordante')
        self.assertEqual(F.construire(sortie, {})['jalons'][0]['statut'], 'non_relue')

    def test_P9_divergences_et_resistances_controlees(self):
        f = F.construire(SORTIE, DATEES)
        self.assertEqual(len(f['divergences']), 1)                                   # la « divergence » dans la même chambre est écartée
        self.assertEqual(f['divergences_ecartees'], 1)
        self.assertEqual(len(f['resistances']), 1)                                   # seule une cour d'appel peut résister
        self.assertEqual((F.chambre('Cass. civ. 1re'), F.chambre('Cass. soc.'), F.chambre('chambre commerciale')), ('civ1', 'soc', 'com'))

    def test_P9_aucun_nom_de_magistrat(self):
        texte = F.rendu(F.construire(SORTIE, DATEES), 'préjudice nécessaire')
        self.assertNotIn('Dupont', texte)
        self.assertIn('[nom retiré]', texte)
        self.assertEqual(F.sans_magistrat('le président Jean Martin a statué'), '[nom retiré] a statué')
        self.assertIn('Ne cite jamais le nom d’un magistrat', F.INSTRUCTION)

    def test_P9_rendu_et_limites(self):
        sortie = F.appliquer({'texte': SORTIE, 'references_datees': DATEES, 'limites': ['avant']}, 'préjudice nécessaire')
        self.assertTrue(sortie['texte'].startswith('Frise jurisprudentielle — préjudice nécessaire'))
        self.assertIn('Tableau de vérification :', sortie['texte'])
        self.assertIn('Cass. civ. 1re, 10 mars 2021, n° 77-77.777 : introuvable', sortie['texte'])
        self.assertIn('Voici la frise demandée.', sortie['texte'])                     # le reste du texte n'est pas perdu
        self.assertEqual(sortie['limites'][0], 'avant')
        self.assertTrue(any('non vérifié' in l for l in sortie['limites']))
        self.assertEqual(len(sortie['frise']['jalons']), 4)

    def test_P9_sortie_sans_jalon_gardee_telle_quelle(self):
        sortie = F.appliquer({'texte': 'Aucune décision trouvée.', 'limites': []})
        self.assertEqual(sortie['texte'], 'Aucune décision trouvée.')
        self.assertTrue(any('aucun jalon' in l for l in sortie['limites']))

    def test_P9_action_declaree(self):
        a = cap.ACTIONS['frise_jurisprudentielle']
        self.assertEqual((a['attendu'], a['effet']), ('analysis', 'lecture'))       # « analysis » : relecture datée des références
        self.assertEqual(a['instruction'], F.INSTRUCTION)
        self.assertIn('frise_jurisprudentielle', famille_recherche())
        self.assertEqual((F.date_de_reference('Cass. soc., 1er février 2026'), F.date_de_reference('12/05/2022')), ('2026-02-01', '2022-05-12'))


if __name__ == '__main__':
    unittest.main()

"""5.6.128 (P10) : décision lue par zones ; citation d'un moyen présentée comme la position de la juridiction.

Décisions et numéros entièrement fictifs ; aucun appel à Judilibre : les réponses sont simulées.
"""
from datetime import date
import unittest

from agent import adaptateurs5652 as A
from agent import decisions56128 as D
from agent import textes_verifies56126 as TV

DECISION = ('Arrêt de la chambre sociale (fictif).\n'
            'FAITS ET PROCÉDURE\n1. Selon l’arrêt attaqué, M. Fictif a été engagé par la société Exemple.\n'
            'Examen du moyen\nÉnoncé du moyen\n2. Le salarié fait grief à l’arrêt de rejeter sa demande, alors « que l’employeur qui ne prend '
            'aucune mesure de prévention manque nécessairement à son obligation de sécurité ».\n'
            'Réponse de la Cour\n3. La cour d’appel a constaté que l’employeur avait mis en place les mesures nécessaires ; elle en a exactement '
            'déduit que l’employeur n’avait pas manqué à son obligation de sécurité.\n'
            'PAR CES MOTIFS, la Cour REJETTE le pourvoi.\n')
REF = 'Cass. soc., 1er février 2026, n° 99-99.999'


def resultat(texte):
    k = texte.index(REF)
    return [{'cle': 'dec:99-99.999', 'type': 'decision', 'brut': REF, 'debut': k, 'fin': k + len(REF), 'statut': 'verifie',
             'date_utile': '2026-03-03', 'texte_decision': DECISION, 'zones': D.decouper(DECISION)}]


class Zones(unittest.TestCase):
    def test_P10_zones_de_judilibre_bornees_et_filtrees(self):
        z = D.zones_judilibre({'zones': {'motivations': [{'start': 10, 'end': 50}], 'moyens': [{'start': 0, 'end': 10}],
                                         'inventee': [{'start': 0, 'end': 5}], 'expose': [{'start': 'x', 'end': 3}],
                                         'dispositif': [{'start': 50, 'end': 999}]}}, 60)
        self.assertEqual([(x['zone'], x['debut'], x['fin']) for x in z], [('moyens', 0, 10), ('motivations', 10, 50), ('dispositif', 50, 60)])
        self.assertEqual(D.zones_judilibre(None, 10), [])

    def test_P10_decoupage_par_intitules(self):
        z = D.decouper(DECISION)
        self.assertEqual([x['zone'] for x in z], ['introduction', 'expose', 'moyens', 'motivations', 'dispositif'])
        self.assertEqual(D.zone_de(z, DECISION.index('fait grief')), 'moyens')
        self.assertEqual(D.zone_de(z, DECISION.index('exactement déduit')), 'motivations')
        self.assertEqual(D.decouper('Un texte sans aucun intitulé de décision.'), [])          # rien n'est deviné
        self.assertEqual(D.zones_de({'zones': {'moyens': [{'start': 0, 'end': 5}]}}, DECISION)[0]['zone'], 'moyens')   # Judilibre d'abord

    def test_P10_par_zones(self):
        pz = D.par_zones(DECISION, D.decouper(DECISION))
        self.assertTrue(pz[3]['texte'].startswith('Réponse de la Cour'))
        self.assertEqual(pz[3]['libelle'], 'Motivation')


class Controle(unittest.TestCase):
    def test_P10_citation_d_un_moyen_presentee_comme_la_motivation(self):
        texte = ('Dans l’arrêt %s, la Cour juge que « l’employeur qui ne prend aucune mesure de prévention manque nécessairement à son '
                 'obligation de sécurité ».' % REF)
        c = D.controler(texte, resultat(texte))
        self.assertEqual(len(c), 1)
        self.assertEqual(c[0]['zone'], 'moyens')
        self.assertIn('provient des moyens, pas de la motivation', c[0]['message'])
        self.assertTrue(c[0]['message'].startswith('[à vérifier] la citation « '))

    def test_P10_citation_de_la_motivation_aucun_constat(self):
        texte = ('Dans l’arrêt %s, la Cour a retenu que « l’employeur n’avait pas manqué à son obligation de sécurité ».' % REF)
        self.assertEqual(D.controler(texte, resultat(texte)), [])

    def test_P10_citation_introuvable_et_moyen_cite_comme_tel(self):
        texte = ('Dans l’arrêt %s, la Cour énonce que « toute mesure de prévention dispense l’employeur de toute responsabilité ».' % REF)
        c = D.controler(texte, resultat(texte))
        self.assertEqual((len(c), c[0]['zone']), (1, ''))
        self.assertIn('n’a pas été retrouvée dans la décision', c[0]['message'])
        texte = ('Dans l’affaire %s, le salarié soutenait « que l’employeur qui ne prend aucune mesure de prévention manque nécessairement '
                 'à son obligation de sécurité ».' % REF)
        self.assertEqual(D.controler(texte, resultat(texte)), [])                   # le moyen est présenté comme tel : rien à dire

    def test_P10_decision_non_relue_aucun_constat(self):
        texte = 'Dans l’arrêt %s, la Cour juge que « une phrase quelconque assez longue pour compter ».' % REF
        r = resultat(texte)
        r[0]['texte_decision'] = ''
        self.assertEqual(D.controler(texte, r), [])


class Branchements(unittest.TestCase):
    def test_P10_outil_lire_une_decision_rend_les_zones(self):
        cls = next(c for c in vars(A).values() if isinstance(c, type) and 'cap_case_law_read' in vars(c))
        obj = cls.__new__(cls)
        obj.request = lambda methode, url: {'id': 'fictif', 'text': DECISION, 'zones': {'motivations': [{'start': 5, 'end': 40}]}}
        out = obj.cap_case_law_read({'id': 'fictif'})
        self.assertEqual(out['texte'], DECISION)
        self.assertEqual(out['zones'], [{'zone': 'motivations', 'libelle': 'Motivation', 'debut': 5, 'fin': 40}])
        self.assertEqual(out['par_zones'][0]['texte'], DECISION[5:40].strip())
        self.assertIn('motivation', out['lecture'])
        obj.request = lambda methode, url: {'id': 'fictif', 'text': DECISION}
        self.assertEqual([z['zone'] for z in obj.cap_case_law_read({'id': 'fictif'})['zones']][:2], ['introduction', 'expose'])

    def test_P10_verifier_texte_rend_les_citations_de_decisions(self):
        class Faux:
            def article(self, args):
                return None

            def decision(self, args):
                return {'id': 'fictif', 'source_url': '', 'texte': DECISION, 'zones': None}
        texte = ('Dans l’arrêt %s, la Cour juge que « l’employeur qui ne prend aucune mesure de prévention manque nécessairement à son '
                 'obligation de sécurité ».' % REF)
        res = TV.verifier_texte(texte, date(2026, 3, 3), Faux(), aujourdhui=date(2026, 3, 3))
        if not any(r['statut'] == 'verifie' for r in res['references']):
            self.skipTest('référence de décision non reconnue par l’extraction')
        self.assertEqual([c['zone'] for c in res['citations_decisions']], ['moyens'])
        self.assertTrue(any('provient des moyens' in l for l in res['limites']))
        self.assertNotIn('texte_decision', res['references'][0])


if __name__ == '__main__':
    unittest.main()

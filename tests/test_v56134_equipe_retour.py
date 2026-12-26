"""5.6.134 (lot EQ) : le retour au Rédacteur — les phrases signalées, elles seules, deux fois au plus. IA simulée, dossier fictif."""
import json
import unittest

import test_v56134_equipe as base
from test_v56134_equipe import IA, PROJET

AVEU = 'Le bailleur reconnaît avoir répondu trop tard à votre demande.'
REMARQUE = '*(Note : le taux légal n’est pas précisé dans les pièces du dossier).*'


class Retour(base.Socle):
    confier, fil, tache, faire, parts = (getattr(base.Travailler, n) for n in ('confier', 'fil', 'tache', 'faire', 'parts'))

    def preparer(self, retouches):
        self.composer('redacteur', 'contradicteur')
        IA.gestes['redaction'] = PROJET + '\n\n' + AVEU + '\n\n' + REMARQUE
        IA.gestes['objections'] = {'objections': [], 'nuisibles': [{'passage': AVEU, 'raison': 'La phrase reconnaît un retard.'}]}
        IA.gestes['retouches'] = retouches
        fil = self.confier()
        self.assertEqual('done', self.faire()['status'])
        return self.fil(fil)[1], next((p for p in self.parts() if p['role'] == 'retour'), None)

    def reprises(self):
        return [t for s, _, _, t in IA.appels if s == 'retouches' and AVEU in t and 'peut servir l’autre partie' in t]

    def test_phrases_signalees_reprises(self):
        def corriger(texte):
            return json.dumps({'retouches': [{'geste': 'remplacer', 'passage': AVEU, 'texte': 'Votre demande a reçu une réponse complète.'}, {'geste': 'remplacer', 'passage': REMARQUE, 'texte': ''}]})
        rendu, part = self.preparer(corriger)
        self.assertNotIn(AVEU, rendu.split('Retour')[0])
        self.assertIn('Votre demande a reçu une réponse complète.', rendu)
        self.assertNotIn('Note : le taux', rendu)
        self.assertIn('Le loyer est de 1 250 € par mois.', rendu, 'le reste du texte ne bouge pas')
        self.assertIn('il en reste 0', part['lignes'][0])
        self.assertNotIn('peut aider l’autre partie', rendu, 'une phrase réécrite n’est plus reprochée')

    def test_jamais_une_boucle(self):
        _, part = self.preparer(lambda t: json.dumps({'retouches': []}))
        self.assertEqual(1, len(self.reprises()), 'rien n’a changé : on ne redemande pas la même chose')
        self.assertIn('il en reste 2', part['lignes'][0])

    def test_reste_dit_a_l_avocat(self):
        rendu, _ = self.preparer(lambda t: json.dumps({'retouches': []}))
        self.assertIn('Cette phrase peut aider l’autre partie', rendu)

    def test_une_retouche_qui_invente_est_ecartee(self):
        rendu, _ = self.preparer(lambda t: json.dumps({'retouches': [{'geste': 'remplacer', 'passage': AVEU, 'texte': 'Le bailleur vous a répondu le 12 avril 2026 par lettre recommandée.'}]}))
        self.assertNotIn('12 avril 2026', rendu)
        self.assertIn(AVEU, rendu)

    def test_deux_agents_en_desaccord_l_avocat_le_sait(self):
        self.composer('redacteur', 'forme')
        IA.gestes['retouches'] = lambda t: json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Le loyer est de 1 250 € par mois.', 'texte': x} for x in (
            'Le loyer mensuel s’élève à 1 250 €.', 'Le loyer de 1 250 € est annuel.')] if 'Tu es « Relecteur' in t else []})
        fil = self.confier()
        self.faire()
        rendu = self.fil(fil)[1]
        self.assertIn('Le loyer est de 1 250 € par mois.', rendu, 'le texte ne change pas tant que personne n’a tranché')
        self.assertIn('Deux corrections', rendu)

    def test_rien_a_reprendre_aucun_appel(self):
        self.composer('redacteur', 'contradicteur')
        self.confier()
        self.faire()
        self.assertEqual(['redacteur', 'contradicteur'], [p['role'] for p in self.parts()])


del base.Travailler, base.Composer, base.Ecran, base.Phrase      # leurs essais ont leur module


if __name__ == '__main__':
    unittest.main()

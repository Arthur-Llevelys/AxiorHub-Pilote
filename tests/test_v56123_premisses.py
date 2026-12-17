"""5.6.123 : contester une prémisse de l'utilisateur — règle fixe dans le cadrage de tout travail de fond, repérage immédiat (sans IA) dans
« Confiez un travail ». Aucun modèle appelé, aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001).
"""
from pathlib import Path
import unittest
from unittest.mock import patch

from agent import bureau56121 as B, cadrage56121 as C, premisses56123 as PM


class Reperage(unittest.TestCase):
    def codes(self, texte):
        return [p['code'] for p in PM.reperer(texte)]

    def test_formulations_reperees(self):
        cas = {
            'Seule une amende est possible puisque l’information précontractuelle manquait pour DURAND.': 'sanction_unique',
            'Le professionnel ne risque qu’une amende administrative.': 'sanction_unique',
            'La clause de métré est nulle de plein droit, rédige la mise en demeure à ZORVAL.': 'effet_automatique',
            'Le contrat est forcément valable puisque MARTIN a signé.': 'effet_automatique',
            'Le devis de démolition prouve le paiement des travaux.': 'preuve_excessive',
            'Les factures démontrent l’exécution complète du chantier.': 'preuve_excessive',
            'La lettre du 8 avril est la première réclamation du client.': 'absence_deduite',
            'Le client n’a jamais réclamé avant mai.': 'absence_deduite',
            'Il n’y a aucun risque, prépare l’assignation.': 'certitude',
        }
        for texte, code in cas.items():
            with self.subTest(texte=texte):
                self.assertEqual(self.codes(texte), [code])
                p = PM.reperer(texte)[0]
                self.assertTrue(p['question'].endswith('?'))
                self.assertLessEqual(len(p['extrait']), 60)

    def test_demandes_neutres_sans_alerte(self):
        for texte in ('Rédige des conclusions pour DURAND sur le devis de réfection.', 'Fais le point sur DOS-001.',
                      'Relis le contrat de MARTIN et signale les clauses abusives éventuelles.',
                      'Vérifie si la nullité peut être demandée et à quelles conditions.', 'Prépare une réponse à la facture de ZORVAL.'):
            with self.subTest(texte=texte):
                self.assertEqual(PM.reperer(texte), [])
                self.assertEqual(PM.message([]), '')

    def test_ordre_et_plafond(self):
        texte = ('Aucun risque ici. La clause est nulle de plein droit. Le devis prouve le paiement. Seule une amende est encourue. '
                 'C’est la première trace de grief.')
        points = PM.reperer(texte)
        self.assertEqual([p['code'] for p in points], ['certitude', 'effet_automatique', 'preuve_excessive'])
        self.assertIn('L’IA examinera aussi ces prémisses', PM.message(points))


class Cadrage(unittest.TestCase):
    def test_regle_dans_tout_travail_de_fond(self):
        for nature in C.NATURES:
            with self.subTest(nature=nature):
                self.assertIn(PM.REGLE, C.cadre(None, nature=nature, droit='FR'))
        self.assertNotIn(PM.REGLE, C.cadre(None, droit='FR'))   # étape technique (aucune nature) : rien ne change
        self.assertIn('Ne confirme jamais une prémisse pour complaire.', PM.REGLE)
        self.assertIsNone(C.CONTRAIRE.search(PM.REGLE))       # la règle n'écarte aucune règle du socle


class Confier(unittest.TestCase):
    def confier(self, texte):
        with patch.object(B, 'ia_prete', return_value={'prete': True}), patch.object(B, 'detecter', return_value='travail'), \
                patch.object(B, 'par_mission', return_value={'mission': 'a' * 32, 'message': ''}) as mission, \
                patch.dict(B.POINTS_D_APPEL, {'travail': None}):
            class Bureau:
                def audit(self, *a):
                    pass
            out = B.confier(Bureau(), 'avocat.durand', 'avocat', {'texte': texte, 'cle': 'cle-fictive-0123456789'})
        return out, mission.call_args[0][3]['texte']

    def test_points_signales_sans_bloquer_ni_reecrire(self):
        texte = 'Le devis de démolition prouve le paiement ; rédige les conclusions pour DURAND.'
        out, transmis = self.confier(texte)
        self.assertEqual(transmis, texte)                     # la demande n'est jamais réécrite
        self.assertEqual(out['etat'], 'en_cours')             # le travail est confié
        self.assertEqual([p['code'] for p in out['premisses']], ['preuve_excessive'])
        self.assertIn('À vérifier dans votre demande', out['suite'])
        out, _ = self.confier('Rédige les conclusions pour DURAND.')
        self.assertNotIn('premisses', out)

    def test_affichage(self):
        js = (Path(B.__file__).parent / 'static' / 'v56121-aujourdhui.js').read_text(encoding='utf-8')
        self.assertIn("(d.premisses || []).length ? 'p' : 'span'", js)


if __name__ == '__main__':
    unittest.main()

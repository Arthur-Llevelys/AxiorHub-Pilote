"""5.6.132 : question reformulée par l'IA locale. Aucun modèle réel, aucun réseau."""
import json
import unittest
from unittest.mock import patch

from agent import reformule132 as R
from agent.common import Stop
from agent.model import Model

Q = 'Le locataire a-t-il été prévenu de la fin du bail ?'
REPONSE = json.dumps({'phrases': ['Congé a été signifié au preneur.', 'Le bailleur a notifié le terme.'], 'mots': ['congé', 'preneur']})


def modele(**plus):
    m = Model.__new__(Model)      # le constructeur interroge Ollama : aucun réseau ici
    m.cfg = {'provider_type': 'ollama', 'url': 'http://127.0.0.1:11434', 'model': 'fictif', **plus}
    return m


def ligne(sid, n=0):
    return (('DOS-001', sid, '/x/%s.pdf' % sid, 'v1', '', 'document', n, 'texte', '{}'), 1.0, 'index')


class Reformulation(unittest.TestCase):
    def setUp(self):
        R._MEMOIRE.clear()
        R._LENT.clear()
        sans_reseau = patch.object(Model, '__init__', lambda self, cfg: setattr(self, 'cfg', cfg))
        sans_reseau.start()
        self.addCleanup(sans_reseau.stop)

    def test_ia_locale(self):
        with patch.object(Model, 'complete', return_value=REPONSE) as appel:
            self.assertEqual(R.variantes(modele(), Q), ['Congé a été signifié au preneur.', 'Le bailleur a notifié le terme.', 'congé preneur'])
            R.variantes(modele(), Q)
        self.assertEqual(appel.call_count, 1)      # gardée en mémoire vive

    def test_jamais_une_ia_exterieure(self):
        with patch.object(Model, 'complete') as appel:
            for m in (modele(model='axh-cabinet-fictif'), modele(provider_type='openai_local', url='https://exemple.test'), None, object(), modele(model='')):
                self.assertEqual(R.variantes(m, Q), [])
        appel.assert_not_called()

    def test_ni_secours_ni_routage(self):
        cfg = R._config_locale(modele(secours={'delay': 1}, hybrid_external=True, hybrid_config={}, routeur5682={}, skill_instructions='x'))
        self.assertFalse({'secours', 'hybrid_external', 'hybrid_config', 'routeur5682', 'skill_instructions'} & set(cfg))

    def test_reference_exacte_ou_question_vide(self):
        with patch.object(Model, 'complete') as appel:
            for q in ('Quel est le solde de la facture F2026-031 ?', 'bonjour', '', 'x' * 700):
                self.assertEqual(R.variantes(modele(), q), [])
        appel.assert_not_called()

    def test_panne_ou_reponse_illisible(self):
        for effet in (Stop('ia_indisponible'), ValueError('x')):
            with patch.object(Model, 'complete', side_effect=effet):
                self.assertEqual(R.variantes(modele(), Q), [])
        with patch.object(Model, 'complete', return_value='pas du json'):
            self.assertEqual(R.variantes(modele(), Q), [])

    def test_l_arret_demande_est_respecte(self):
        from agent.arret5643 import STOP_CODES
        with patch.object(Model, 'complete', side_effect=Stop(sorted(STOP_CODES)[0])):
            self.assertRaises(Stop, R.variantes, modele(), Q)

    def test_ordinateur_trop_lent(self):
        with patch.object(Model, 'complete', return_value=REPONSE) as appel, patch.object(R, 'LENTEUR', -1):
            R.variantes(modele(), Q)               # une seule fois : le modèle se chargeait peut-être
            R.variantes(modele(), Q + ' Deux')
            self.assertEqual(R.variantes(modele(), Q + ' Trois'), [])
        self.assertEqual(appel.call_count, 2)

    def test_les_deux_premiers_restent_en_tete(self):
        base, autre = [ligne('a'), ligne('b'), ligne('c')], [ligne('z'), ligne('c')]
        self.assertEqual([x[0][1] for x in R.reunir(base, [autre])], ['a', 'b', 'c', 'z'])
        self.assertEqual(R.reunir(base, []), base)
        self.assertEqual(R.reunir([], [autre]), autre)


if __name__ == '__main__':
    unittest.main()

"""5.6.122 (demande de l'avocat, 2026-12-13) : ArianeWeb (jurisprudence du Conseil d'État) activé par défaut pour le droit français.

Passage par le serveur MCP public de JusticeLibre, déjà qualifié, avec le fonds ArianeWeb imposé (``arguments_fixes``) ; aucun programme
tiers sur le poste. Aucun réseau ici : la session MCP est un double de test.
"""
import unittest

from agent import mcp5614, sources5632 as S, sources_publiques56109 as SP


class ArianeWeb(unittest.TestCase):
    def test_fiche_droit_francais_sans_compte_qualifiee(self):
        p = S.provider('arianeweb')
        self.assertEqual((p['category'], p['transport'], p['zone_guide']), ('droit', 'streamable_http', 'FR'))
        self.assertEqual(p['territories'], ('FR',))
        self.assertTrue(p['qualified'])
        self.assertEqual(p['default_auth'], 'none')
        self.assertEqual(p['endpoint'], S.provider('justicelibre')['endpoint'])          # même service public, mêmes conditions
        self.assertEqual(p['terms_url'], S.provider('justicelibre')['terms_url'])
        self.assertIn('Conseil d’État', p['coverage'])
        self.assertEqual(p['outils_revus']['decisions'], ('search_case_law', 'get_decision'))
        self.assertTrue(p['question_sonde'])

    def test_active_par_defaut(self):
        self.assertIn('arianeweb', SP.PRECONFIGUREES)

    def test_fonds_arianeweb_impose_quel_que_soit_l_appelant(self):
        appels = []

        def faux(item, methode, params):
            appels.append((methode, params))
            return {'content': [{'type': 'text', 'text': '{"decisions": []}'}]}
        s = mcp5614.CallSession({'provider': 'arianeweb'}, faux)
        s.call_tool('search_case_law', {'query': 'responsabilité', 'court': 'CASS'})       # un agent ne peut pas changer de fonds
        self.assertEqual(appels[-1][1]['arguments'], {'query': 'responsabilité', 'court': 'ARIANEWEB'})
        s.call_tool('get_decision', {'id': '/Ariane_Web/AW_DCE/|1'})                       # autres outils : inchangés
        self.assertEqual(appels[-1][1]['arguments'], {'id': '/Ariane_Web/AW_DCE/|1'})
        j = mcp5614.CallSession({'provider': 'justicelibre'}, faux)
        j.call_tool('search_case_law', {'query': 'x'})                                     # JusticeLibre lui-même : aucun filtre ajouté
        self.assertEqual(appels[-1][1]['arguments'], {'query': 'x'})

    def test_outils_du_compte_jamais_proposes(self):
        item = {'provider': 'arianeweb', 'preferred_tools': {'decisions': 'save_dossier'}}
        self.assertIsNone(S.tool_for(item, 'decisions', [{'name': 'save_dossier'}]))


if __name__ == '__main__':
    unittest.main()

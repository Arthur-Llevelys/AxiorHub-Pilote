"""5.6.123 : en mode local strict, les bases de droit public (Légifrance par OpenLegi, JusticeLibre, GoodLegal, ArianeWeb, EUR-Lex…) restent
consultables — requêtes génériques seulement — si la politique des données les admet (réglage ``bases_juridiques``, activé par défaut).

Rien d'autre ne sort : registres d'entreprises, données publiques non juridiques et sources inconnues restent bloqués ; une requête qui porte
un nom de partie ou une référence de dossier est refusée (``nom_de_partie_dans_la_requete``) ; décocher le réglage rétablit l'isolement
complet (changement « plus restrictif »). Aucun réseau : seules les décisions sont évaluées. Données fictives (Client DEMO, DOS-001).
"""
import unittest

import test_agent as fixtures
from agent import data_policy5689 as dp, gouvernance_web5689 as G, selection_sources5697 as S, sources_publiques56109 as SP
from agent.desk import Desk

ADMIN = 'cabinet'
GENERIQUE = 'article 1240 du code civil responsabilité du fait personnel'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def politique(self, bases=True, mode='local_strict'):
        version = dp.etat_public(self.desk)['revision']
        return dp.enregistrer(self.desk, {'mode': mode, 'perimetre': 'Poste du cabinet (fictif)', 'version': version, 'bases_juridiques': bases}, ADMIN)

    def decision(self, destination, requete=GENERIQUE, outil='outil_mcp'):
        return dp.evaluer(self.desk.c, outil, destination, finalite='recherche_juridique', requete=requete, journal=False)


class Politique(Base):
    def test_bases_de_droit_public_admises_par_defaut(self):
        self.politique()
        self.assertTrue(dp.etat_public(self.desk)['bases_juridiques'])
        for source in ('openlegi', 'justicelibre', 'goodlegal', 'librejustice', 'arianeweb', 'eulex'):
            with self.subTest(source=source):
                d = self.decision(source)
                self.assertTrue(d['allowed'], d['denial_reasons'])
        self.assertTrue(self.decision('sources_juridiques', outil='recherche_web')['allowed'])   # recherche avant réponse (service agrégé)

    def test_rien_d_autre_ne_sort(self):
        self.politique()
        for source in ('pappers_mcp', 'datagouv', 'contract_factory', 'service_inconnu'):
            with self.subTest(source=source):
                self.assertEqual(self.decision(source)['denial_reasons'], ['mode_local_strict'])
        self.assertIn('mode_local_strict', dp.evaluer(self.desk.c, 'llm', 'openai', journal=False)['denial_reasons'])   # le modèle reste local

    def test_requete_avec_donnee_de_dossier_refusee(self):
        self.politique()
        for requete in ('jurisprudence Client DEMO responsabilité', 'arrêts utiles pour DOS-001'):
            with self.subTest(requete=requete):
                self.assertEqual(self.decision('openlegi', requete)['denial_reasons'], ['nom_de_partie_dans_la_requete'])
                self.assertEqual(S.motif_juridique(self.desk, requete, 'openlegi'), 'nom_de_partie_dans_la_requete')

    def test_isolement_complet_si_le_cabinet_le_choisit(self):
        self.politique()
        out = self.politique(bases=False)
        self.assertTrue(out['restrictive'])
        self.assertFalse(dp.etat_public(self.desk)['bases_juridiques'])
        self.assertEqual(self.decision('openlegi')['denial_reasons'], ['mode_local_strict'])
        self.assertEqual(S.motif_juridique(self.desk, GENERIQUE, 'openlegi'), 'mode_local_strict')
        self.assertFalse(S.bases_juridiques_admises(self.desk))

    def test_fiche_du_cabinet_l_emporte(self):
        self.politique()
        dp.enregistrer_prestataire(self.desk, {'id': 'openlegi', 'nom': 'OpenLegi', 'admis': False, 'public': True}, ADMIN)
        self.assertEqual(self.decision('openlegi')['denial_reasons'], ['mode_local_strict'])   # non admise au registre : refusée

    def test_hors_local_strict_rien_ne_change(self):
        self.politique(mode='hybride')
        self.assertEqual(S.motif_juridique(self.desk, 'jurisprudence Client DEMO', 'pappers_mcp'), '')


class Ecrans(Base):
    def test_cartes_et_selection(self):
        self.politique()
        self.assertFalse(SP._local_strict(self.desk, 'openlegi'))                 # carte : plus « Bloquée par le mode local strict »
        self.assertFalse(SP._local_strict(self.desk, 'justicelibre'))
        self.assertTrue(SP._local_strict(self.desk, 'pappers_mcp'))
        self.assertTrue(SP._local_strict(self.desk))
        self.assertEqual(S.motif_juridique(self.desk, GENERIQUE, 'openlegi'), '')
        from agent import registre5634
        self.assertTrue(S.est_base_juridique(registre5634.catalog()['openlegi']))
        self.assertFalse(S.est_base_juridique(registre5634.catalog()['pappers_mcp']))

    def test_case_de_la_politique(self):
        self.politique()
        html = G._section_politique(self.desk)
        self.assertIn('name="bases_juridiques" class="m5-check" checked', html)
        self.assertIn('jamais un nom de partie ni une référence de dossier', html)
        self.politique(bases=False)
        self.assertIn('name="bases_juridiques" class="m5-check">', G._section_politique(self.desk))


if __name__ == '__main__':
    unittest.main()

"""5.6.124 — principe de l'avocat (17 décembre 2026) : l'IA externe n'est jamais empêchée.

En mode local strict, l'IA locale reste la règle, mais l'utilisateur peut CHOISIR une IA externe (roue crantée) : les noms, MONTANTS, IBAN et
numéros partent pseudonymisés ; une demande générale (niveaux 1-2) part sans clic ; au-delà, l'envoi attend la confirmation de
l'utilisateur (« Confier quand même », dérogation de la 5.6.122) — jamais un blocage sans choix. Les montants sont rétablis dans la réponse.
Le routage automatique reste local ; un modèle fixé par l'administrateur ne sort jamais du local en mode local strict.

Faux Ollama et faux Mistral (``test_v56109_choix_modele``) ; aucun réseau. Données fictives (DURAND, DOS-001)."""
import json
import unittest

import test_v56109_choix_modele as T
from agent import confidentialite56122 as K, data_policy5689 as dp, forcages56119 as F
from agent.common import Stop
from agent.model import Model, routed_config
from support567 import authorize_external

GENERALE = [{'role': 'system', 'content': 'Consigne fictive.'},
            {'role': 'user', 'content': 'Une clause pénale de 12 000 € pour un loyer annuel de 3 500,50 euros est-elle manifestement excessive ?'}]
STRATEGIQUE = [{'role': 'system', 'content': 'Consigne fictive.'},
               {'role': 'user', 'content': 'Dossier DURAND : notre plafond de concession est de 50 000 €, l’adversaire ignore notre faiblesse sur la preuve.'}]


class ExterneEnLocalStrict(T.Base):
    def setUp(self):
        super().setUp()
        self.en_service(mode=False)
        authorize_external(self.desk.c)
        etat = dp.etat_public(self.desk)
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Poste du cabinet (fictif)', 'version': etat['revision']}, T.ADMIN)

    def envoyer(self, messages):
        with F.un_modele('mistral', 'mistral-large-4'):
            cfg = routed_config(self.desk.c, 'assistant')
            return cfg, Model(cfg).complete(messages, 0, 200)

    def corps_envoyes(self):
        return json.dumps([c[3] for c in self.mistral.appels if c[0] == 'POST'], ensure_ascii=False)

    def test_demande_generale_part_sans_clic_et_montants_masques(self):
        cfg, _ = self.envoyer(GENERALE)
        self.assertEqual(cfg['provider_id'], 'mistral')
        envoye = self.corps_envoyes()
        self.assertIn('[MONTANT_1]', envoye)
        self.assertNotIn('12 000', envoye)
        self.assertNotIn('3 500,50', envoye)

    def test_au_dela_du_niveau_2_l_utilisateur_confirme(self):
        avant = len([c for c in self.mistral.appels if c[0] == 'POST'])
        with self.assertRaises(K.NiveauInsuffisant) as ctx:
            self.envoyer(STRATEGIQUE)
        self.assertEqual(ctx.exception.detail['plafond'], K.NIVEAU_LOCAL_STRICT)
        self.assertIn('Mode local strict', ctx.exception.detail['plafond_raison'])
        self.assertIn('choix', ctx.exception.detail)                               # les choix offerts, dont « Confier quand même »
        self.assertEqual(len([c for c in self.mistral.appels if c[0] == 'POST']), avant)   # rien n'est parti
        from agent import membres5650
        jeton = membres5650._author.set(T.ADMIN)                                   # la personne connectée
        self.addCleanup(membres5650._author.reset, jeton)
        K.deroger(self.desk, (T.ADMIN, 'administrateur'), 'mistral')                 # son clic « Confier quand même »
        self.envoyer(STRATEGIQUE)
        envoye = self.corps_envoyes()
        self.assertNotIn('50 000', envoye)
        self.assertNotIn('DURAND', envoye)

    def test_le_routage_automatique_reste_local(self):
        cfg = routed_config(self.desk.c, 'assistant')
        self.assertNotEqual(cfg.get('provider_id'), 'mistral')
        self.assertFalse(dp.evaluer(self.desk.c, 'llm', 'mistral', finalite='assistant', journal=False)['allowed'])
        self.assertTrue(dp.evaluer(self.desk.c, 'llm', 'mistral', finalite='assistant', journal=False, choix_externe=True)['allowed'])


if __name__ == '__main__':
    unittest.main()

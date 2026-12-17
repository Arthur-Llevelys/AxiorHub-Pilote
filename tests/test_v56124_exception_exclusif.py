"""5.6.124 (audit, « Respect absolu du mode ChatGPT only » ; décision de l'avocat du 17 décembre 2026 : « garder l'exception, visible »).

En mode à fournisseur exclusif (« Abonnement ChatGPT uniquement », « API Mistral uniquement »…), un modèle LOCAL fixé par
l'administrateur pour une fonction reste admis (rien ne quitte le cabinet) — mais c'est dit en clair dans Paramètres › IA : bandeau
en tête du tableau et mention sur la ligne. Sans modèle fixé, aucun bandeau ; les autres fonctions suivent le fournisseur exclusif.
Faux Ollama et faux Mistral (``test_v56109_choix_modele``) ; aucun réseau."""
import unittest

import test_v56109_choix_modele as T
from agent import choix_modele56109 as CM, politique5682


class ExceptionVisible(T.Base):
    def test_bandeau_et_ligne_quand_un_modele_local_est_fixe_en_mode_exclusif(self):
        self.en_service(mode=True)                                   # « API Mistral uniquement »
        self.assertNotIn('cm109-exceptions', CM.tableau_html(self.desk, '/p'))
        CM.enregistrer(self.desk, T.ADMIN, 'mail_triage', 'ollama', T.LOCAL2)
        html = CM.tableau_html(self.desk, '/p')
        self.assertIn('cm109-exceptions', html)
        self.assertIn('Mode « API Mistral uniquement » : 1 exception(s).', html)
        self.assertIn('Exception au mode « API Mistral uniquement » : ce modèle local travaille pour cette fonction', html)
        self.assertEqual(html.count('cm109-exception"'), 1)          # une seule ligne concernée

    def test_aucun_bandeau_hors_mode_exclusif(self):
        self.mixte()
        CM.enregistrer(self.desk, T.ADMIN, 'mail_triage', 'ollama', T.LOCAL2)
        politique5682.save(self.desk, {'mode': 'local'}, T.ADMIN)
        self.assertNotIn('cm109-exceptions', CM.tableau_html(self.desk, '/p'))


if __name__ == '__main__':
    unittest.main()

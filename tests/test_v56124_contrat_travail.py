"""5.6.124 (demande de l'avocat) : carte « Contrat de travail » de Produire — CDI, CDD, saisonnier, apprentissage, avenant, lettre ou
promesse d'embauche ; formulaire (listes de choix, clauses au choix) ; brouillon avec blancs signalés. Données fictives (KERVILAC SARL,
DURAND)."""
import unittest

from agent import bibliotheque5639 as lib
from agent import questionnaires56108 as Q
from agent import produire56120 as PR


def texte(drapeaux):
    return '\n'.join(lib.apply_conditions(lib.BUILTIN['fr_contrat_travail']['texte'], drapeaux))


class Carte(unittest.TestCase):
    def test_carte_dans_les_contrats(self):
        carte = next(c for c in PR.CATALOGUE if c['id'] == 'contrat_travail')
        self.assertEqual((carte['famille'], carte['trame'], carte['parcours']), ('contrats', 'fr_contrat_travail', 'questionnaire'))
        for mot in ('cdi', 'cdd', 'avenant', 'promesse'):
            self.assertIn(mot, carte['mots'])

    def test_questionnaire(self):
        champs = {c['id']: c for c in Q.deriver(lib.BUILTIN['fr_contrat_travail'])['champs']}
        self.assertEqual(champs['nature_contrat']['type'], 'choix')
        self.assertIn('Contrat à durée déterminée', champs['nature_contrat']['options'])
        self.assertIn('Promesse d’embauche', champs['nature_contrat']['options'])
        self.assertEqual(champs['statut']['options'], ['Cadre', 'Agent de maîtrise', 'Technicien', 'Employé', 'Ouvrier'])
        self.assertEqual(champs['temps_travail']['options'], ['Temps plein', 'Temps partiel'])
        self.assertEqual(champs['niveau_confidentialite']['options'], ['Simple', 'Renforcée'])
        for cle in ('employeur', 'salarie'):
            self.assertEqual((champs[cle]['groupe'], champs[cle]['type']), ('parties', 'partie'))
        for clause in ('non_concurrence', 'non_sollicitation', 'confidentialite', 'secret_professionnel', 'donnees_personnelles', 'teletravail',
                       'usage_ia', 'mutuelle', 'primes', 'mobilite', 'deplacements', 'materiel', 'temps_partiel', 'duree_determinee', 'apprentissage'):
            self.assertEqual((champs[clause]['type'], champs[clause]['groupe']), ('booleen', 'redaction'), clause)


class Texte(unittest.TestCase):
    def test_cdi_par_defaut_sans_clauses_facultatives(self):
        t = texte({'periode_essai_prevue': True})
        self.assertIn('durée indéterminée', t)
        self.assertIn('L. 1221-19', t)
        for absent in ('Non-concurrence', 'Télétravail', 'Mobilité', 'L. 1242-12'):
            self.assertNotIn(absent, t)

    def test_cdd_et_clauses_choisies(self):
        t = texte({'duree_determinee': True, 'periode_essai_prevue': True, 'non_concurrence': True, 'teletravail': True, 'usage_ia': True})
        self.assertIn('L. 1242-12', t)
        self.assertIn('L. 1242-10', t)
        self.assertNotIn('durée indéterminée', t)
        self.assertIn('contrepartie financière', t)
        self.assertIn('L. 1222-9', t)
        self.assertIn('intelligence artificielle', t)

    def test_avenant_et_promesse(self):
        self.assertIn('Objet de l’avenant', texte({'avenant': True}))
        self.assertIn('16-20.103', texte({'promesse_embauche': True}))

    def test_blancs_signales_avant_remise(self):
        from agent.blancs56122 import champs_non_completes
        self.assertTrue(champs_non_completes(texte({'non_concurrence': True})))


if __name__ == '__main__':
    unittest.main()

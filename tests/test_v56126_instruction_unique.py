"""5.6.126 (lot IU) : une seule zone d'instruction.

Recette du cahier : 30 instructions fictives variées → bon travail choisi (ou question pertinente, par le moteur des missions) ; « Ce que
j'ai fait et pourquoi » ; le même champ « Confiez un travail » depuis la page d'un dossier (dossier transmis : aucune question sur le
dossier) ; temps de routage mesuré (le premier brouillon dépend ensuite du modèle). Aucune fonction retirée. Données fictives, aucun
modèle ni réseau.
"""
import time
import unittest

from agent import bureau56121 as B
from agent.pilote5613 import resolve_intent

# (instruction, travail du champ, résultat attendu du moteur des missions)
RECETTE = (
    ('Réponds au courriel de Me Valmont sur le calendrier de procédure', 'reponse', 'mail'),
    ('Prépare ma réponse au client DORVAL', 'reponse', 'mail'),
    ('Relis ce contrat de prestation avant signature', 'contrat', 'analysis'),
    ('Relis le bail commercial et dis-moi ce qui pose problème', 'contrat', 'analysis'),
    ('Fais le point sur le dossier ORVALDE', 'point', 'analysis'),
    ('Où en est le dossier KERVILAC ?', 'point', 'question'),
    ('Rédige une assignation en référé-provision contre BELCASTE', 'travail', 'mission'),
    ('Prépare les conclusions en réponse pour ZORVAL', 'travail', 'mission'),
    ('Rédige une mise en demeure de payer 18 400 euros', 'travail', 'document'),
    ('Quel est le délai d’appel d’une ordonnance de référé ?', 'travail', 'question'),
    ('Résume les conclusions adverses', 'travail', 'analysis'),
    ('Dresse la chronologie du dossier ORVALDE', 'travail', 'question'),
    ('Prépare une facture pour le dossier DORVAL', 'travail', 'facturation'),
    ('Analyse la jurisprudence récente sur la rupture brutale', 'travail', 'analysis'),
    ('Rédige un accord de confidentialité pour NOVALIS', 'travail', 'mission'),
    ('Compare les deux versions du pacte d’associés', 'travail', 'analysis'),
    ('Prépare un courrier au confrère pour solliciter un renvoi', 'travail', 'document'),
    ('Négocie la clause de responsabilité du contrat', 'contrat', 'question'),
    ('Quelles pièces manquent pour l’audience du 22 janvier ?', 'travail', 'question'),
    ('Traduis ce courriel en anglais', 'travail', 'question'),
    ('Fais une note de synthèse sur le dossier PRISMEL', 'travail', 'document'),
    ('Envoie un mail au client pour lui donner la date d’audience', 'travail', 'mail'),
    ('Vérifie les échéances de la semaine', 'travail', 'analysis'),
    ('Explique-moi l’article 1240 du code civil', 'travail', 'question'),
    ('Prépare le bordereau de pièces', 'travail', 'mission'),
    ('Relis mes conclusions comme le ferait l’avocat adverse', 'travail', 'analysis'),
    ('Recherche les décisions sur la clause pénale excessive', 'travail', 'question'),
    ('Propose une réponse au message de l’huissier', 'reponse', 'mail'),
    ('Rédige une consultation sur le congé du bail commercial', 'travail', 'document'),
    ('Fais la revue des baux du dossier en tableau', 'travail', 'question'),
)


class Routage(unittest.TestCase):
    def test_trente_instructions(self):
        ecarts = []
        debut = time.monotonic()
        for texte, travail, resultat in RECETTE:
            obtenu = (B.detecter(texte), resolve_intent(texte, 'auto')['intent'])
            if obtenu != (travail, resultat):
                ecarts.append((texte, (travail, resultat), obtenu))
        duree = time.monotonic() - debut
        self.assertEqual(ecarts, [])
        self.assertLess(duree / len(RECETTE), 0.05)                     # routage instantané (moins de 50 ms par instruction)

    def test_acte_en_reponse_jamais_un_courriel(self):
        for t in ('Prépare les conclusions en réponse pour ZORVAL', 'Rédige le mémoire en réponse', 'Rédige les dires en réponse à l’expert'):
            self.assertNotEqual(B.detecter(t), 'reponse', t)


class Explication(unittest.TestCase):
    def test_ce_que_j_ai_fait_et_pourquoi(self):
        from test_v56126_choix_competences import Choix
        cas = Choix('test_pack_desactive_rien')
        cas.setUp()
        self.addCleanup(cas.doCleanups)
        from agent.instruction56126 import expliquer
        lignes = expliquer(cas.d, 'durand@example.test', 'avocat', 'Relis ce NDA reçu du partenaire avant signature', 'DOS-001')
        self.assertTrue(lignes[0].startswith('Travail retenu : '))
        self.assertTrue(any(x.startswith('Méthode : ') and 'accord de confidentialité' in x for x in lignes), lignes)
        self.assertTrue(any(x.startswith('Modèle : ') for x in lignes))
        self.assertTrue(any(x.startswith('Sources : ') and 'dossier' in x for x in lignes))
        self.assertLessEqual(len(lignes), 5)


class ChampDuDossier(unittest.TestCase):
    def test_champ_porte_le_dossier(self):
        from agent.aujourdhui56121 import confier_html

        class Bureau:
            c = {}

            def settings(self, k, d=None):
                return d
        html = confier_html(Bureau(), '/p', 'DOS-042')
        self.assertIn('data-dossier="DOS-042"', html)
        self.assertNotIn('data-dossier', confier_html(Bureau(), '/p'))


if __name__ == '__main__':
    unittest.main()

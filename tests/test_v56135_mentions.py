"""5.6.135 : liste de contrôle par type d'acte, vérifiée par le programme. Actes et noms fictifs."""
import json
import re
import unittest
from unittest.mock import patch

from agent import alje135 as J, mentions135 as M, travail133 as T

LONG = ' Le contrat est conclu entre les parties désignées en tête, qui en ont pris connaissance avant de signer.' * 6
PARTIEL = ('CONTRAT DE TRAVAIL À TEMPS PARTIEL\nLa salariée travaille 24 heures par semaine. Les heures se répartissent du lundi au jeudi.%s\nLes horaires de chaque journée sont remis par écrit le 25 du mois.\n'
           'Les heures complémentaires sont limitées au dixième de la durée prévue.' % LONG)
ASSIGNATION = ('ASSIGNATION\nÀ la demande de la SARL Orvel, représentée par son gérant.\nDevant le tribunal judiciaire de Valmont, le 3 mars 2027 à 9 heures.\nAyant pour avocat constitué Me Tarn.%s\n%s\n'
               'Faute de comparaître, le défendeur s’expose à un jugement rendu sur les seuls éléments de son adversaire, le cas échéant selon l’article 472, alinéa 3.\nPAR CES MOTIFS\nCondamner la SCI Belle à payer la somme de 18 400 euros.\nBordereau des pièces')


def noms(question, texte, pieces=()):
    return [m['id'] for m in M.manquantes(question, texte, pieces)]


class Donnees(unittest.TestCase):
    def test_chaque_mention_dit_son_texte_et_ce_qu_il_faut_ecrire(self):
        vus = set()
        for a in M.ACTES:
            self.assertTrue(a['travaux'] and a['mentions'], a['nom'])
            for m in a['mentions']:
                self.assertNotIn(m['id'], vus)
                vus.add(m['id'])
                self.assertEqual(len(m['article']), 2)
                self.assertGreater(len(m['extrait']), 14, m['id'])
                self.assertTrue(m['ecrire'].endswith(('.', '…', ')')), m['id'])
                self.assertTrue(m['present'], m['id'])
        self.assertGreaterEqual(len(vus), 70)

    def test_les_modeles_s_appliquent_au_texte_sans_accent(self):
        brut = json.loads(M.DONNEES.read_text(encoding='utf-8'))
        motifs = [x for a in brut['actes'] for m in a['mentions'] for x in [*m['present'], *(m.get(k) or '' for k in ('si', 'sauf', 'si_texte', 'sauf_texte', 'bloque_si'))]]
        self.assertFalse([x for x in motifs if re.search(r'[éèêàâçôîûÉÀ’]', x)])


class Manques(unittest.TestCase):
    def test_temps_partiel(self):
        q = 'Rédige le contrat de travail à temps partiel de Mme Darve'
        self.assertEqual(noms(q, PARTIEL), ['MEN-TPS-2'])
        self.assertEqual(noms(q, PARTIEL + ' Cette répartition peut être modifiée en cas d’absence d’un salarié.'), [])
        self.assertEqual(noms(q, PARTIEL + '\n[À COMPLÉTER : cas de modification de la répartition]'), [])

    def test_assignation_delai_pour_constituer_avocat(self):
        q = 'Prépare l’assignation de la SCI Belle devant le tribunal judiciaire'
        self.assertEqual(noms(q, ASSIGNATION % (LONG, 'Vous pouvez vous faire assister ou représenter.')), ['MEN-ASS-7'])
        self.assertEqual(noms(q, ASSIGNATION % (LONG, 'Vous devez constituer avocat dans les quinze jours de l’assignation.')), [])
        self.assertEqual(noms(q, (ASSIGNATION % (LONG, 'Vous pouvez vous faire assister ou représenter.')).replace('18 400', '4 000')), [])

    def test_accord_des_parents(self):
        q, texte = 'Rédige la convention parentale sur la résidence des enfants', 'CONVENTION PARENTALE\nLes parents conviennent de la résidence de leur enfant Lou.' + LONG
        p = [{'titre': 'Note', 'texte': 'Leur fille Lou a onze ans.'}]
        self.assertEqual(noms(q, texte, p), ['MEN-ENF-1'])
        self.assertEqual(noms(q, texte + ' Lou a été informée de son droit à être entendue.', p), ['MEN-ENF-1'])      # « enfant informé » ne suffit pas
        dit = ' Lou a été informée le 3 mars 2027 par sa mère de son droit à être entendue par le juge et à être assistée par un avocat.'
        self.assertEqual(noms(q, texte + dit, p), [])
        bloque = lambda t: [m['bloque'] for m in M.manquantes(q, t, p)]
        self.assertEqual(bloque(texte), [False])
        self.assertEqual(bloque(texte + ' Les parents demanderont l’homologation.'), [True])

    def test_seulement_pour_l_acte_demande(self):
        for q in ('Relis cette assignation', 'Résume l’assignation reçue', 'À quelle date le commandement de payer produit-il effet ?', 'Écris une mise en demeure avant d’assigner la société Belle'):
            self.assertEqual(noms(q, ASSIGNATION % (LONG, '')), [], q)
        self.assertEqual(noms('Prépare l’assignation', 'Je prépare l’assignation demain.'), [])

    def test_la_suite_annoncee_n_est_pas_l_acte_demande(self):
        for q in ('Mets la commune en demeure sous huit jours : intérêts et, à défaut, assignation devant le tribunal.', 'Rédige la mise en demeure de la société Belle, sous peine d’assignation.'):
            self.assertEqual(noms(q, ASSIGNATION % (LONG, '')), [], q)
        for q in ('Rédige l’assignation de la société Belle, à défaut de règlement amiable.', 'Rédige l’assignation : la mise en demeure est restée sans effet.'):
            self.assertTrue(noms(q, ASSIGNATION % (LONG, '')), q)

    def test_le_redacteur_les_recoit(self):
        dit = M.pour_rediger('Rédige le contrat de travail à temps partiel de Mme Darve', [])
        self.assertIn('heures complémentaires (L3123-6, Code du travail)', dit)
        self.assertEqual(M.pour_rediger('Quel est le délai pour agir ?', []), '')
        self.assertIn(('Code du travail', 'L3123-6'), M.references('Rédige le contrat de travail à temps partiel', []))


class AvisDeLAvocat(unittest.TestCase):
    """Les 40 avis du 31 décembre 2026 : chaque contrôle reste dans son champ."""

    def test_conclusions_selon_la_procedure(self):
        corps = 'CONCLUSIONS\nLe concluant expose les faits.' + LONG
        self.assertEqual(noms('Rédige nos conclusions devant le tribunal judiciaire', corps), ['MEN-CON-1', 'MEN-CON-2'])
        self.assertEqual(noms('Rédige nos conclusions d’appelant devant la cour d’appel', corps), ['MEN-CON-3', 'MEN-CON-4'])
        self.assertEqual(noms('Rédige nos conclusions devant le juge des contentieux de la protection', corps), [])

    def test_commandement_deux_mois_ou_six_semaines(self):
        q = 'Prépare le commandement de payer de M. Olt pour son logement'
        for delai in ('six semaines', 'deux mois'):
            self.assertNotIn('MEN-CMD-1', noms(q, 'COMMANDEMENT DE PAYER\nVous avez %s pour payer.' % delai + LONG))
        self.assertIn('MEN-CMD-1', noms(q, 'COMMANDEMENT DE PAYER\nVous devez payer.' + LONG))
        self.assertIn('MEN-CMD-4', noms(q, 'COMMANDEMENT DE PAYER\nVous risquez l’expulsion.' + LONG))

    def test_caution_devant_notaire_ou_avocat(self):
        q, corps = 'Rédige l’engagement de caution de M. Olt', 'ENGAGEMENT DE CAUTION\nM. Olt garantit le prêt.' + LONG
        self.assertEqual(noms(q, corps), ['MEN-CAU-1', 'MEN-CAU-2'])
        self.assertEqual(noms(q, corps + ' L’acte est contresigné par les avocats des parties.'), [])

    def test_conge_pour_vente_et_pour_reprise(self):
        q, p = 'Rédige le congé de M. Olt', [{'titre': 'Bail', 'texte': 'Logement loué vide.'}]
        vente = noms(q, 'CONGÉ POUR VENTE\nLe bailleur a décidé de vendre le logement, motif du présent congé.' + LONG, p)
        self.assertEqual(vente, ['MEN-CGL-3', 'MEN-CGL-4', 'MEN-CGL-5'])
        self.assertEqual(noms(q, 'CONGÉ POUR REPRISE\nLe motif est la décision de reprendre le logement.' + LONG, p), ['MEN-CGL-2', 'MEN-CGL-5'])

    def test_statuts_civils_et_commerciaux(self):
        q = 'Rédige les statuts'
        for forme, attendu in (('SARL', 'MEN-STA-2'), ('société civile immobilière', 'MEN-STA-10')):
            vus = noms(q, 'STATUTS\nArticle 1. La société est une %s.' % forme + LONG)
            self.assertIn(attendu, vus)
            self.assertEqual('MEN-STA-10' in vus and 'MEN-STA-2' in vus, False)

    def test_proces_verbal_de_consultation_ecrite(self):
        q, p = 'Prépare le procès-verbal d’approbation des comptes', [{'titre': 'Statuts', 'texte': 'SARL Orvel'}]
        vus = noms(q, 'PROCÈS-VERBAL\nLes associés ont été appelés à voter par consultation écrite. La résolution est adoptée.' + LONG, p)
        self.assertEqual(vus, ['MEN-PVS-6'])

    def test_cdd_les_deux_branches_du_terme(self):
        q, corps = 'Rédige le contrat à durée déterminée', 'CONTRAT À DURÉE DÉTERMINÉE\nMotif : accroissement temporaire d’activité.' + LONG
        self.assertIn('MEN-CDD-2', noms(q, corps + ' Le terme est à venir.'))
        self.assertNotIn('MEN-CDD-2', noms(q, corps + ' Il prend fin le 30 avril 2027.'))
        self.assertNotIn('MEN-CDD-2', noms(q, corps + ' La durée minimale est de six semaines.'))
        self.assertNotIn('MEN-CDD-7', noms(q, corps))

    def test_reconnaissance_de_dette_signalee_sans_suspendre(self):
        q = 'Rédige une reconnaissance de dette de M. Olt'
        m, = M.manquantes(q, 'M. Olt reconnaît devoir la somme.' + LONG, [])
        self.assertEqual((m['id'], m['bloque']), ('MEN-DET-1', False))

    def test_ce_que_le_programme_ne_verifie_pas_est_dit(self):
        dit = M.a_controler('Rédige la rupture conventionnelle de Mme Darve', 'RUPTURE CONVENTIONNELLE' + LONG)
        self.assertIn('minimum légal', dit[0])
        self.assertEqual(M.a_controler('Résume la rupture conventionnelle', 'RUPTURE CONVENTIONNELLE' + LONG), [])


class Suspension(unittest.TestCase):
    q = 'Rédige le contrat de travail à temps partiel de Mme Darve'

    def alertes(self, sur):
        with patch.object(M, 'en_vigueur', return_value=sur):
            return J.alertes(M.points({}, self.q, PARTIEL, []), self.q)

    def test_absente_et_texte_confirme_l_acte_est_suspendu(self):
        a = self.alertes(True)
        self.assertEqual([(x['id'], x['bloque'], x['niveau']) for x in a], [('MEN-TPS-2', True, 'critique')])
        self.assertIn('suspendu', J.lignes(a)[0])

    def test_texte_non_confirme_prevenu_sans_suspendre(self):
        for sur in (None, False):
            a = self.alertes(sur)
            self.assertFalse(a[0]['bloque'])
            self.assertEqual(a[0]['niveau'], 'a_verifier')

    def test_la_decision_motivee_leve_la_suspension(self):
        jeton = J.MAINTENUES.set(frozenset({'MEN-TPS-2'}))
        try:
            a = self.alertes(True)
        finally:
            J.MAINTENUES.reset(jeton)
        self.assertFalse(a[0]['bloque'])
        self.assertTrue(a[0]['maintenu'])

    def test_sans_copie_des_codes_rien_n_est_suspendu(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            self.assertIsNone(M.en_vigueur({'state_dir': d}, M.ACTES[0]['mentions'][0]))


class Reprise(unittest.TestCase):
    def test_corrigee_une_fois(self):
        rendu, vus = {'texte': PARTIEL, 'calculs': [], 'refaits': [], 'a_verifier': [], 'constats': []}, []

        def ia(systeme, demande, schema):
            vus.append(demande)
            return json.dumps({'retouches': [{'geste': 'ajouter_apres', 'passage': 'Les heures se répartissent du lundi au jeudi.', 'texte': 'Cette répartition peut être modifiée en cas d’absence d’un salarié, par déplacement d’une journée.'}]})
        T._oublis_apres(rendu, [], True, ia, Suspension.q, [], lambda t: {'texte': t, 'a_verifier': [], 'constats': [], 'refaits': []}, set())
        self.assertEqual(len(vus), 1)
        self.assertIn('L3123-6', vus[0])
        self.assertEqual(noms(Suspension.q, rendu['texte']), [])
        T._oublis_apres(rendu, [], True, lambda *a: self.fail('plus rien à corriger'), Suspension.q, [], None, set())


if __name__ == '__main__':
    unittest.main()

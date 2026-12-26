"""5.6.134 : règles relues dans les textes joints (délai minimal, départ des pénalités, barème du licenciement). Données fictives."""
import unittest

from agent import approfondi133 as A
from agent import controles134 as R
from agent import travail133 as T
from agent import verifs134 as V

L1232 = "L1232-2 L'entretien préalable ne peut avoir lieu moins de cinq jours ouvrables après la présentation de la lettre recommandée ou la remise en main propre."
L441 = "L441-10 Les pénalités de retard sont exigibles sans qu'un rappel soit nécessaire. Facture : Payable à trente jours, soit le 5 juin 2026."
L1235 = "L1235-3 Le juge octroie au salarié une indemnité comprise entre les montants minimaux et maximaux : 6 ans : 3 mois minimum, 7 mois maximum."


class Regles(unittest.TestCase):
    def test_entretien_trop_proche(self):
        t = "Entretien préalable : convocation remise le 16 octobre 2026, entretien le 20 octobre 2026. Régularité à vérifier."
        (passage, dit), = V.minimums(t, L1232)
        self.assertIn('vendredi 23 octobre 2026', dit)
        self.assertIn('16 octobre', passage)
        self.assertEqual([], V.minimums(t.replace('20 octobre', '23 octobre'), L1232), 'premier jour possible : régulier')
        self.assertEqual(1, len(V.minimums(t.replace('20 octobre', '22 octobre'), L1232)), 'le cinquième jour compte encore')
        self.assertEqual([], V.minimums(t + ' Le délai n’est pas respecté.', L1232), 'le texte le dit déjà')
        self.assertEqual([], V.minimums(t, 'aucune règle'))

    def test_penalites_le_lendemain(self):
        self.assertEqual([('depuis le 5 juin 2026', '6 juin 2026')], V.penalites_trop_tot('Le montant des pénalités, calculé depuis le 5 juin 2026, sera précisé.', L441))
        self.assertEqual([], V.penalites_trop_tot('Les pénalités courent à compter du 6 juin 2026.', L441))
        self.assertEqual([], V.penalites_trop_tot('La prescription court à compter du 5 juin 2026.', L441), 'la prescription, elle, part de l’échéance')

    def test_valeurs_calculees_sous_les_yeux_du_lecteur(self):
        pieces = 'Facture : 15 624,00 €. Avoir : 600,00 €. Indemnité : 40,00 €. Payable le 5 juin 2026.'
        t = 'Solde : 15 624,00 € - 600,00 € = 15 024,00 €. Soit un total de : 15 024,00 € (principal) + 40,00 € (indemnité), soit 15 064,00 €. Intérêts à compter du 6 juin 2026 (lendemain de l’échéance).'
        self.assertEqual([], T.verifier(t, pieces))
        self.assertIn(('montant', '15 084,00 €'), [x[:2] for x in T.verifier(t.replace('15 064', '15 084'), pieces)], 'un total faux reste signalé')
        self.assertIn(('montant', '15 054,00 €'), [x[:2] for x in T.verifier(t.replace('40,00', '30,00').replace('15 064', '15 054'), pieces)], 'un terme sans pièce ne justifie pas le total')
        self.assertIn(('date', '7 juin 2026'), T.verifier(t.replace('6 juin', '7 juin'), pieces), 'ce n’est pas le lendemain')

    def test_date_calculee_dite_avec_son_calcul(self):
        t = '* Prescription : exigibilité (05/06/2026) ; durée : 5 ans ; fin : 05/06/2031.'
        self.assertEqual('05/06/2026 + 5 ans', V.origine_date(t, '05/06/2031'))
        self.assertEqual('', V.origine_date(t.replace('2031', '2030'), '05/06/2030'), 'le compte est faux : aucune explication')
        r = {'a_verifier': [('date', '05/06/2031')], 'controle': {}, 'texte': t}
        self.assertEqual(['Date calculée : « 05/06/2031 » = 05/06/2026 + 5 ans. Vérifiez le point de départ et la durée.'], A.points_a_verifier(r))

    def test_jugement_du_dossier_n_est_pas_une_jurisprudence(self):
        from agent import citations134 as Q
        piece = [{'id': 'P7', 'titre': 'Lettre', 'texte': 'Jugement du Tribunal de commerce de Mâcon du 1er décembre 2026. L’adversaire cite Cass. com., 3 mars 2021, n° 19-12.345.'}]
        lire = lambda t: [x['etat'] for x in Q.controler(t, [], lambda *a: {}, '', lambda x: x, lambda *a: True, pieces=piece)]      # noqa: E731
        self.assertEqual([], lire('Redressement ouvert par jugement du Tribunal de commerce de Mâcon en date du 1er décembre 2026.'))
        self.assertEqual(['non_lue'], lire('Le redressement suit Cass. com., 3 mars 2021, n° 19-12.345.'), 'un arrêt recopié dans une pièce reste non lu')
        self.assertEqual(['non_lue'], lire('Voir en ce sens Tribunal de commerce de Mâcon, 1er décembre 2026.'), 'invoqué comme jurisprudence')
        self.assertEqual(['non_lue'], lire('Liquidation ouverte par jugement du Tribunal de commerce de Mâcon du 2 décembre 2026.'), 'autre date que la pièce')

    def test_un_passage_de_loi_une_seule_ligne(self):
        x = {'reference': 'art. L622-24', 'extrait': 'A partir de la publication du jugement, tous les créanciers adressent la déclaration', 'phrase': 'a', 'correction': 'b', 'etat': 'approximative'}
        lignes = A.lignes_citations({'citations': [x], 'citations_corrigees': [x, dict(x, phrase='c')]})
        self.assertEqual(1, len(lignes), lignes)
        self.assertIn('Phrase corrigée', lignes[0])
        self.assertEqual(1, len(A.lignes_citations({'citations': [dict(x, etat='contraire')]})), 'une phrase contraire au texte reste dite')

    def test_bareme_et_indemnite_de_licenciement(self):
        faux = '* **Indemnité de licenciement** : entre 6 300,00 € (3 mois × 2 100 €) et 14 700,00 € (7 mois × 2 100 €).'
        juste = '* **Indemnité pour licenciement sans cause réelle et sérieuse** : entre 6 300,00 € et 14 700,00 €, effectif à vérifier.'
        self.assertEqual(1, len(V.bareme_confondu(faux, L1235)))
        self.assertEqual([], V.bareme_confondu(juste, L1235))
        self.assertEqual([], V.bareme_confondu(faux, 'autre texte'))
        self.assertEqual(1, len(V.effectif_a_verifier(faux, L1235)))
        self.assertEqual([], V.effectif_a_verifier(juste, L1235))

    def test_constats_montres_et_dits_a_l_ia(self):
        texte = 'Entretien : convocation remise le 16 octobre 2026, entretien le 20 octobre 2026.\nIndemnité de licenciement : entre 6 300 € et 14 700 €.\nPénalités depuis le 5 juin 2026.'
        constats = R.relire(texte, [{'titre': 'Textes', 'texte': '%s\n%s\n%s' % (L1232, L441, L1235)}], 'Analyse le dossier')
        self.assertTrue({'minimum', 'penalite', 'bareme', 'effectif'} <= {s for s, _, _ in constats}, constats)
        lignes = A.points_a_verifier({'constats': constats, 'a_verifier': [], 'controle': {}, 'exigences': []})
        for attendu in ('vendredi 23 octobre 2026', '6 juin 2026', 'L. 1234-9', 'onze salariés'):
            self.assertIn(attendu, ' '.join(lignes))
        dits = ' '.join(T._dire_constats(constats))
        self.assertIn('6 juin 2026', dits)
        self.assertNotIn('onze', dits, 'l’effectif se vérifie, l’IA ne l’invente pas')

    def test_jours_ouvrables_refaits(self):
        faux = 'Convocation remise le vendredi 16 octobre 2026. L’entretien s’est tenu le mardi 20 octobre 2026, soit seulement 4 jours ouvrables après la remise (les 17, 18, 19 et 20 octobre). Délai non respecté.'
        texte, faits = V.refaire(faux)
        self.assertIn('soit seulement 2 jours ouvrables après la remise (le samedi 17 et le lundi 19 octobre 2026). Délai non respecté.', texte)
        self.assertEqual(1, len(faits))
        self.assertEqual((texte, []), V.refaire(texte), 'une seconde passe ne change rien')
        for juste in ('Remise le 16 octobre 2026, entretien le 20 octobre 2026, soit 3 jours ouvrables après la remise.',      # jour d'arrivée compté
                      'Remise le 16 octobre 2026, entretien le 20 octobre 2026 : le minimum est de 5 jours ouvrables après la remise.',      # la règle
                      'Remise le 16 octobre 2026, soit 4 jours ouvrables après la demande.',      # une seule date
                      'Remise le 16 octobre 2026, entretien le 20 octobre 2026, soit 4 jours après la remise.'):
            self.assertEqual((juste, []), V.refaire(juste))
        ferie = V.refaire('Remise le 9 novembre 2026, entretien le 13 novembre 2026, soit 3 jours ouvrables après la remise.')[0]
        self.assertIn('soit 3 jours', ferie, 'le 10, le 12 et le 13 : jour d’arrivée admis')
        self.assertIn('soit 2 jours', V.refaire('Remise le 9 novembre 2026, entretien le 13 novembre 2026, soit 4 jours ouvrables après la remise.')[0], 'le 11 novembre ne compte pas')

    def test_fourchette_renommee(self):
        faux = 'Sommes :\n* **Indemnité de licenciement** (cause : absence de faute grave) : entre 6 300,00 € (3 mois) et 14 700,00 € (7 mois).\n* Congés payés : à chiffrer.'
        texte, faits = V.refaire(faux, L1235)
        self.assertIn('* **Indemnité pour licenciement sans cause réelle et sérieuse** (cause : absence de cause réelle et sérieuse) : entre 6 300,00 €', texte)
        self.assertIn('* **Indemnité de licenciement** (article L. 1234-9 du code du travail) : [montant à chiffrer, somme distincte]', texte)
        self.assertEqual((1, [], (texte, [])), (len(faits), V.bareme_confondu(texte, L1235), V.refaire(texte, L1235)))
        self.assertEqual((faux, []), V.refaire(faux, 'autre texte'))
        deja = faux + '\n* Indemnité de licenciement (L. 1234-9) : 3 237,50 €'
        self.assertEqual(1, V.refaire(deja, L1235)[0].count('L. 1234-9'), 'la vraie ligne existe déjà')

    def test_sommes_de_l_analyse_reprises_dans_l_acte(self):
        from agent import producteurs134 as X
        note = ('**6. Les options**\n* Option 1.\n\n**Sommes réclamables :**\n* **Indemnité de préavis** (cause : L. 1234-1) : 4 200,00 € (calcul : 2 mois × 2 100,00 €).\n'
                '* **Indemnité pour licenciement sans cause réelle et sérieuse** : entre 6 300,00 € (3 mois × 2 100,00 €) et 14 700,00 €.\n* **Congés payés** : montant à chiffrer.\n\n**7. Ce qui manque**\n* Le registre.')
        sommes = X.sommes_de_l_analyse(note)
        self.assertEqual(['Indemnité de préavis', 'Indemnité pour licenciement sans cause réelle et sérieuse', 'Congés payés'], [n for n, _ in sommes])
        lettre = 'Nous réclamons 4 200 € de préavis, sur un salaire de 2 100,00 €, et les congés payés [montant à chiffrer].'
        self.assertEqual([sommes[1][1]], X.sommes_absentes(sommes, lettre), 'le salaire de base ne vaut pas demande')
        self.assertEqual([], X.sommes_absentes(sommes, lettre + ' Et entre 6 300 € et 14 700 €.'))
        self.assertEqual([], X.sommes_absentes([('Indemnités de congés payés', 'Indemnités de congés payés : à chiffrer')], 'Indemnité compensatrice de congés payés : [montant].'))
        self.assertEqual([], X.sommes_de_l_analyse('**1. L’essentiel**\n* Rien à chiffrer.'))

    def test_nos_reperes_deviennent_des_articles(self):
        from agent.citations134 import nommer_textes, sans_numeros_internes
        droit = [{'id': 'D3', 'reference': 'Art. L1234-1'}, {'id': 'D4', 'title': 'Code du travail, art. L1235-3'}, {'id': 'D5', 'reference': 'Cass. soc.'}]
        dire = lambda t: sans_numeros_internes(nommer_textes(t, droit))      # noqa: E731
        self.assertEqual('Préavis (cause : absence de faute grave, P3, art. L. 1234-1) : 2 mois.', dire('Préavis (cause : absence de faute grave, P3/D3) : 2 mois.'))
        self.assertEqual('Deux mois selon art. L. 1234-1.', dire('Deux mois selon D3.'))
        self.assertEqual('Selon l’article L. 1235-3, trois mois.', dire('Selon l’article L. 1235-3 (D4), trois mois.'))
        self.assertEqual('Article D. 1234-7 et D3441-2.', dire('Article D. 1234-7 et D3441-2.'))

    def test_autres_tournures_de_jours_ouvrables(self):
        t = 'Convocation remise le vendredi 16 octobre 2026 pour un entretien le mardi 20 octobre 2026. Le délai n’est que %s (le lundi 19 octobre), ce qui contrevient au délai de cinq jours ouvrables.'
        self.assertIn('n’est que de 2 jours ouvrables (le samedi 17 et le lundi 19 octobre 2026), ce qui', V.refaire(t % 'd’un jour ouvrable')[0], 'le samedi est ouvrable')
        juste = 'Remise le vendredi 16 octobre 2026, entretien le mardi 20 octobre 2026 : seuls trois jours ouvrables se sont écoulés (samedi 17, lundi 19, mardi 20).'
        self.assertEqual((juste, []), V.refaire(juste))

    def test_rubrique_renommee(self):
        t = '**1. Préavis**\nArticle L1234-1.\n\n**2. Indemnité de licenciement**\nL’article L1235-3 prévoit :\n* Minimum : 6 300 €.\n* Maximum : 14 700 €.\n\n**3. Congés**\nÀ chiffrer.'
        texte, faits = V.refaire(t)
        self.assertIn('**2. Indemnité pour licenciement sans cause réelle et sérieuse**', texte)
        self.assertEqual((texte, []), V.refaire(texte))
        self.assertEqual(1, len(faits))
        for garde in (t.replace('L1235-3', 'L1234-9'), t.replace('prévoit :', 'prévoit, à côté de l’article L. 1234-9 :')):
            self.assertEqual([], V.refaire(garde)[1])

    def test_premiere_date_possible(self):
        t = 'La lettre de convocation a été remise le vendredi 16 octobre 2026 pour un entretien le mardi 20 octobre 2026. Le délai n’a pas été respecté, l’entretien ne pouvait avoir lieu avant le %s 2026.'
        self.assertIn('vendredi 23 octobre 2026', V.minimums(t % 'jeudi 22 octobre', L1232)[0][1])
        self.assertEqual([], V.minimums(t % 'vendredi 23 octobre', L1232))
        tard = 'La convocation a été remise le vendredi 16 octobre 2026. Le délai expirait le vendredi suivant, fixant ainsi la date de l’entretien au plus tôt le lundi 26 octobre 2026.'
        self.assertIn('vendredi 23 octobre 2026', V.minimums(tard, L1232)[0][1], 'trop tard est faux aussi')
        self.assertEqual([], V.minimums(tard.replace('16 octobre', '30 octobre').replace('26 octobre', '9 novembre'), L1232), 'un jour férié entre les deux : rien n’est affirmé')
        self.assertEqual([], V.minimums(tard.replace('l’entretien', 'la notification'), L1232))

    def test_conseil_au_cabinet_reste_dans_l_ecrit(self):
        lu = 'Il convient d’informer le client qu’en application de l’article L. 622-21 du code de commerce, toute action est interdite.'
        self.assertEqual([lu], R.remarques('Maître,\n\n%s\n\nPièces jointes.' % lu))
        note = '*(Note : le montant de cette indemnité n’est pas précisé dans les pièces).*'
        self.assertEqual(['*(Note : le montant de cette indemnité n’est pas précisé dans les pièces)'], R.remarques('- L’indemnité forfaitaire de l’article L441-10. ' + note), 'la phrase juste reste')
        self.assertEqual(1, len(R.remarques('*Note : Les congés payés ne peuvent être déterminés à ce stade, faute de communication des documents de fin de contrat.*')))
        self.assertEqual(1, len(R.remarques('*Note relative à la cohérence des montants : Le taux de TVA n’est pas précisé dans les pièces du dossier.*')))
        self.assertEqual([], R.remarques('Le solde est dû (note : facture n° 12 du 3 mars 2026).'))
        self.assertEqual([], R.remarques('Nous vous demandons d’informer le client final de ce report.\nIl convient de payer notre cliente sous huit jours.'))

    def test_droits_abandonnes_sans_demande_du_client(self):
        consigne = 'Rédige la déclaration de créance adressée au mandataire judiciaire.'
        sortes = lambda t, ref='': [x[0] for x in R.relire(t, [{'titre': 'Courriel', 'texte': ref}], consigne) if x[0] == 'abandon']      # noqa: E731
        lues = ('Conformément à l’article L441-10 II, le créancier ne peut invoquer le bénéfice des indemnités forfaitaires pour frais de recouvrement.',
                'Le jugement emporte interdiction de payer ; aucune pénalité ou indemnité n’est réclamée, sous réserve de la compensation.',
                '*(Note : le bénéfice des indemnités forfaitaires et des pénalités de retard ne peut être invoqué en raison de la procédure).*',
                'L’indemnité forfaitaire de 40 € n’est pas réclamable car l’ouverture du redressement judiciaire interdit le paiement à l’échéance.',
                'En conséquence, l’indemnité forfaitaire pour frais de recouvrement de 40,00 € prévue par l’article D. 441-5 (Pièce D6) n’est pas réclamée.')
        for x in lues:
            self.assertEqual(['abandon'], sortes(x), x)
            self.assertEqual([], sortes(x, 'Je renonce aux pénalités, je veux seulement le principal.'))
        for x in ('Les pénalités de retard sont réclamées à compter du 1er octobre 2026, au taux prévu.', 'Aucune pénalité n’est due par notre cliente, qui a payé à l’échéance convenue.',
                  'Aucune indemnité n’a été versée à notre client malgré ses deux relances écrites.'):
            self.assertEqual([], sortes(x), x)

    def test_notre_delai_n_est_pas_dit_a_l_autre_partie(self):
        phrase = 'À défaut nous saisirons le juge, l’action étant recevable jusqu’au 5 novembre 2027 (prescription de douze mois).'
        sortes = lambda consigne, t: [x[0] for x in R.relire(t, [], consigne) if x[0] == 'notre_delai']      # noqa: E731
        self.assertEqual(['notre_delai'], sortes('Rédige la lettre à l’employeur qui conteste le licenciement.', phrase))
        self.assertEqual(['notre_delai'], sortes('Rédige la lettre à l’employeur.', 'L’action est recevable, la notification ayant eu lieu le 5 novembre 2026, soit jusqu’au 5 novembre 2027.'))
        self.assertEqual([], sortes('Rédige l’assignation en paiement.', phrase), 'devant un juge, c’est normal')
        self.assertEqual([], sortes('Rédige la lettre à l’employeur.', 'Votre action est prescrite depuis le 5 novembre 2027.'))

    def test_point_attendu_qui_revelerait_notre_delai(self):
        lettre = 'Rédige la lettre à l’employeur qui conteste le licenciement.'
        for x in ('Préciser que la prescription est de 12 mois à compter du 05/11/2026', 'Indiquer que l’action est recevable (notification le 05/11/2026)'):
            self.assertTrue(R.delai_a_taire(x, lettre), x)
            self.assertFalse(R.delai_a_taire(x, 'Rédige la note interne sur le dossier.'), x)
            self.assertFalse(R.delai_a_taire(x, 'Rédige l’assignation adressée au tribunal contre l’employeur.'), x)
        for x in ('Opposer la prescription de deux ans à la demande du fournisseur', 'Réclamer les deux mois de préavis', 'Dire que votre créance est prescrite'):
            self.assertFalse(R.delai_a_taire(x, lettre), x)

    def test_le_samedi_reste_un_jour_ouvrable(self):
        t = 'Le délai de cinq jours ouvrables (hors samedi et dimanche) n’expirait que le jeudi 22 octobre 2026.'
        texte, faits = V.refaire(t)
        self.assertIn('cinq jours ouvrables (hors dimanche et jours fériés) n’expirait', texte)
        self.assertEqual((1, []), (len(faits), V.refaire(texte)[1]))
        self.assertIn('En excluant le dimanche et les jours fériés, le délai', V.refaire('En excluant le samedi et le dimanche, le délai de cinq jours ouvrables expirait le 23 octobre 2026.')[0])
        self.assertEqual([], V.refaire(t.replace('ouvrables', 'ouvrés'))[1], 'pour des jours ouvrés, le samedi est bien exclu')

    def test_anciennete_en_annees_et_mois(self):
        from agent import calculs133 as K
        dit = lambda a, b: K.calculer({'libelle': 'Ancienneté', 'sorte': 'ecart', 'depart': a, 'arrivee': b})      # noqa: E731
        self.assertEqual('Ancienneté : du 1er septembre 2020 au 5 novembre 2026 = 6 ans, 2 mois et 4 jours (2256 jours)', dit('2020-09-01', '2026-11-05'))
        self.assertIn('= 2 ans (', dit('2024-03-01', '2026-03-01'))
        self.assertIn('= 1 an et 1 jour (', dit('2025-03-01', '2026-03-02'))
        self.assertIn('= 1 an, 11 mois et 30 jours (', dit('2024-01-31', '2026-01-30'))
        self.assertIn('42 jours, soit 6 semaines', dit('2026-01-05', '2026-02-16'))

    def test_remarque_du_redacteur_restee_dans_la_lettre(self):
        t = 'Vous devez 15 024 €.\n\n*Note : Le calcul des intérêts ne peut être arrêté, le taux n’étant pas précisé dans les pièces du dossier.*\n\nSous toutes réserves.'
        self.assertIn('note', [x[0] for x in R.relire(t, [], 'Rédige la mise en demeure à l’hôtel.')])
        for bon in ('Note : ce bordereau remplace celui du 3 mars 2026.', 'Vous devez 15 024 €, selon les pièces jointes.'):
            self.assertFalse(R.note_jointe(bon), bon)


if __name__ == '__main__':
    unittest.main()

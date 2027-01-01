"""5.6.135 — dernier contrôle d'un écrit destiné à un tiers : pièces confidentielles, vie des tiers, remarques à l'avocat. Données fictives."""
import unittest

from agent import cloison135 as N, delais135 as L, sortie135 as S
from agent.controles134 import destination
from agent.fiabilite135 import passer, presenter

ASSIGNER = "Prépare l'assignation devant le tribunal judiciaire contre le garage Dupuits pour Mme Lambert : 1 200 euros."
COURRIEL = {'id': 'P1', 'titre': 'Courriel de la cliente - 22 décembre 2026', 'texte': 'De : Rose Lambert <rose@courrier.test>\nÀ : cabinet@avocat.test\nDate : 22 décembre 2026\n\nMaître,\n\nJ’ai loué une voiture pour 200 euros. '
            'Je n’ai jamais tenté de conciliation.\n\nRose Lambert'}
FACTURE = {'id': 'P2', 'titre': 'Facture du 12 mai 2026', 'texte': 'Garage Dupuits. Réparation : 1 000 euros, payés le 12 mai 2026.'}
LETTRE = {'id': 'P3', 'titre': 'Lettre du cabinet au garage - 16 novembre 2026', 'texte': 'Maître pour Mme Lambert au garage Dupuits. Nous vous mettons en demeure de payer 1 200 euros.'}
DOSSIER = [COURRIEL, FACTURE, LETTRE]
ACTE = ('La réparation a été payée 1 000 euros (pièce n° 1). La location a coûté 200 euros (pièce n° 2). La mise en demeure est restée sans réponse (pièces n° 2 et 3).\n\n## Bordereau des pièces\n\n'
        'Pièce n° 1 — Facture du 12 mai 2026\n\nPièce n° 2 — Courriel de Mme Lambert du 22 décembre 2026\n\nPièce n° 3 — Lettre du cabinet du 16 novembre 2026')


class Confidentielle(unittest.TestCase):
    def test_message_du_client_a_son_avocat(self):
        self.assertEqual([S.confiee(p, ASSIGNER) for p in DOSSIER], [True, False, False])
        self.assertTrue(S.confiee({'titre': "Fiche d'entretien du 17 décembre 2026", 'texte': 'Mme Lambert souhaite divorcer.'}))
        self.assertTrue(S.confiee({'titre': 'Fiche de l’accord', 'texte': 'Notre cliente : SARL Vélos\nEn face : SAS Logis'}))

    def test_ce_que_l_autre_connait_n_est_pas_confidentiel(self):
        for p in ({'titre': 'Courriel du locataire', 'texte': 'À : cabinet@avocat.test\n\nMaître,\n\nVotre client refuse de réparer.'}, {'titre': 'Lettre de Me Roux, conseil adverse', 'texte': 'Maître,\n\nJe vous écris.'},
                  {'titre': 'Courriel de la salariée à son employeur - 2 juin 2026', 'texte': 'À : direction@societe.test\n\nBonjour Madame,\n\nJe suis arrêtée.'}, {'titre': "Fiche d'entretien annuel", 'texte': 'Objectifs atteints.'}):
            self.assertFalse(S.confiee(p), p['titre'])
        recu = {'titre': 'Courriel - 3 mars 2026', 'texte': 'De : Paul Verdier <p@x.test>\nÀ : cabinet@avocat.test\n\nMaître,\n\nJe paierai en mai.'}
        self.assertFalse(S.confiee(recu, 'Réponds à M. Verdier que sa proposition est refusée.'))

    def test_accord_trouve_avec_l_auteur(self):
        """« On s'est mis d'accord avec X » : le message de X vient d'en face ; sa somme convenue doit arriver au rédacteur."""
        m = {'titre': 'Accord résumé', 'texte': "De : Lise Ardoin <lise@ardoin.test>\nÀ : cabinet@avocat-dossier.test\n\nMaître,\n\nJ'accepte 5 200 euros pour solde de tout compte."}
        for q in ("On s'est mis d'accord avec la photographe Lise Ardoin. Rédige le protocole pour l'auberge.", 'Rédige la transaction avec Mme Ardoin.'):
            self.assertFalse(S.confiee(m, q), q)
            self.assertFalse(N.phrases([m], q), q)
        for q in ('Prépare le protocole pour Mme Ardoin.', "Rédige l'accord avec la SAS pour ma cliente Mme Ardoin.", "On est d'accord avec ma cliente Mme Ardoin, écris à la SAS."):
            self.assertTrue(S.confiee(m, q), q)

    def test_le_courriel_du_client_est_trie_avant_la_redaction(self):
        self.assertTrue(N.concerne(ASSIGNER, DOSSIER))
        liste = N.phrases(DOSSIER, ASSIGNER)
        self.assertTrue(all(x['tue'] for x in liste if x['texte'].startswith(('De :', 'À :', 'Date :'))))
        loue = next(x['numero'] for x in liste if 'loué' in x['texte'])
        visibles, classees, _ = N.separer({'communicables': [loue]}, DOSSIER, liste, ASSIGNER)
        lu = '\n'.join(p['titre'] + p['texte'] for p in visibles)
        self.assertIn('200 euros', lu)
        for tu in ('conciliation', '22 décembre', 'Courriel'):
            self.assertNotIn(tu, lu)
        self.assertIn('conciliation', '\n'.join(p['texte'] for p in classees if p.get('reservee')))


class ArticleConfidentialite(unittest.TestCase):
    def test_le_titre_reste_et_la_confidence_part(self):
        """Une note marquée « CONFIDENTIEL. » ne fait pas disparaître l'article « Confidentialité » d'un protocole."""
        from agent.fiabilite135 import retirer_confidences
        notes = [{'titre': "Note confidentielle de l'avocat - appel du client", 'texte': "CONFIDENTIEL. Le client a été prévenu par écrit par son agence et il a laissé faire. Il ne veut surtout pas que l'autre partie l'apprenne."}]
        for titre in ('## Article 5 — Confidentialité', '## Article 5 — Confidentialité et frais', '## Article 5 — Confidentialité des échanges'):
            texte = titre + '\n\nLe présent accord reste confidentiel.\n\nLe client a été prévenu par écrit par son agence.'
            propre, partis = retirer_confidences(texte, notes, 'Rédige le protocole transactionnel à envoyer à la partie adverse.')
            self.assertIn(titre, propre)
            self.assertIn('reste confidentiel', propre)
            self.assertNotIn('agence', propre)
            self.assertEqual(len(partis), 1, partis)


class Annee(unittest.TestCase):
    MESSAGE = {'titre': 'Courriel du client - 28 décembre 2026', 'texte': 'À : cabinet@avocat.test'}

    def test_annee_du_message(self):
        self.assertEqual(N._avec_annee('Il commence lundi 11 janvier.', self.MESSAGE), 'Il commence lundi 11 janvier 2027.')
        self.assertEqual(N._avec_annee('Reçu mardi 1er décembre.', self.MESSAGE), 'Reçu mardi 1er décembre 2026.')

    def test_jour_faux_ou_annee_dite(self):
        for t in ('Il commence mardi 11 janvier.', 'Il commence lundi 11 janvier 2027.', 'Il commence le 11 janvier.'):
            self.assertEqual(N._avec_annee(t, self.MESSAGE), t)


class Bordereau(unittest.TestCase):
    def test_piece_retiree_et_suivantes_renumerotees(self):
        t, partis = S.pieces(ACTE, DOSSIER, ASSIGNER)
        self.assertNotIn('Courriel', t)
        self.assertIn('Pièce n° 2 — Lettre du cabinet du 16 novembre 2026', t)
        self.assertNotIn('n° 3', t)
        self.assertIn('200 euros ([À COMPLÉTER : pièce à produire])', t)
        self.assertIn('sans réponse (pièces n° 2)', t)
        self.assertEqual([x['source'] for x in partis], [COURRIEL['titre']])

    def test_le_courriel_cite_dans_le_corps(self):
        t, partis = S.pieces('Par courriel du 22 décembre 2026, Mme Lambert dit avoir loué. La facture est de 1 000 euros.', DOSSIER, ASSIGNER)
        self.assertEqual((t.strip(), len(partis)), ('La facture est de 1 000 euros.', 1))

    def test_une_autre_piece_de_meme_date_reste(self):
        autre = {'titre': 'Courriel du garage du 22 décembre 2026', 'texte': 'À : rose@courrier.test\nNous refusons.'}
        doute = 'Le garage a refusé par courriel du 22 décembre 2026.'
        self.assertEqual(S.pieces(doute, [*DOSSIER, autre], ASSIGNER), (doute, []))
        self.assertEqual(len(S.pieces(ACTE, [*DOSSIER, autre], ASSIGNER)[1]), 1)      # ici, le nom de la cliente lève le doute

    def test_bordereau_en_tableau(self):
        t, partis = S.pieces('Voir pièce n° 3.\n\n## Bordereau des pièces\n\n| 1 | Facture du 12 mai 2026 |\n| 2 | Courriel de Mme Lambert du 22 décembre 2026 |\n| 3 | Lettre du cabinet du 16 novembre 2026 |', DOSSIER, ASSIGNER)
        self.assertEqual(len(partis), 1)
        self.assertIn('Voir pièce n° 2.', t)
        self.assertIn('| 2 | Lettre', t)

    def test_la_fiche_de_rendez_vous_du_cabinet_ne_se_produit_pas(self):
        fiche = {'titre': 'Fiche de rendez-vous, 17 novembre 2026', 'texte': 'Cliente : Mme Rose Lambert, infirmière.'}
        t, partis = S.pieces('Bordereau des pièces\n\n1. Fiche de rendez-vous du 17 novembre 2026 indiquant l’état civil.\n2. Copie du bail du 1er septembre 2025.', [fiche, {'titre': 'Bail du 1er septembre 2025', 'texte': 'Bail.'}], ASSIGNER)
        self.assertEqual(len(partis), 1)
        self.assertNotIn('Fiche', t)
        self.assertIn('1. Copie du bail', t)
        self.assertFalse(S.confiee({'titre': 'Fiche de rendez-vous médical du 3 mai 2026', 'texte': 'Service de radiologie.'}))

    def test_par_le_passage_obligatoire(self):
        v = passer(ACTE, ASSIGNER, [], DOSSIER)
        self.assertNotIn('Courriel de Mme Lambert', v['texte'])
        self.assertTrue(any('il ne se produit pas' in x['raison'] for x in v['confidences']))

    def test_ecrit_au_client_lui_meme(self):
        t = 'Madame, votre courriel du 22 décembre 2026 appelle cette réponse.'
        self.assertEqual(S.controler(t, DOSSIER, 'Rédige un courriel à la cliente pour lui répondre.'), (t, []))


class Tiers(unittest.TestCase):
    Q = 'Rédige le CDD de M. Moreau pour les Ateliers Blanchard : poseur, six mois.'

    def test_cdd_est_un_ecrit_remis_a_un_tiers(self):
        self.assertEqual(destination(self.Q), 'externe')
        self.assertNotEqual(destination('Fais une note sur le CDD'), 'externe')
        self.assertNotEqual(destination('Quelle durée pour le CDD ?'), 'externe')

    def test_le_licenciement_d_un_autre_ne_figure_pas_au_contrat(self):
        acte = ('Entre la SARL Blanchard, représentée par Mme Julie Blanchard, gérante, et M. Luc Moreau.\nL’employeur proposera d’abord le poste à M. Yves Garnier, licencié pour motif économique en octobre.\n'
                'Article 1. M. Moreau est engagé comme poseur. En cas de faute grave de M. Moreau, le contrat est rompu.')
        t, partis = S.personnes(acte, self.Q)
        self.assertNotIn('Garnier', t)
        self.assertIn('faute grave de M. Moreau', t)
        self.assertEqual(len(partis), 1)

    def test_salarie_remplace_et_actes_de_procedure(self):
        t = 'Article 1. M. Moreau est engagé en remplacement de M. Yves Garnier, en arrêt de travail.'
        self.assertEqual(S.personnes(t, self.Q)[1], [])
        t = 'M. Yves Garnier, licencié le même jour, atteste des faits.'
        self.assertEqual(S.personnes(t, 'Rédige les conclusions pour M. Moreau devant le conseil de prud’hommes.')[1], [])


class Remarques(unittest.TestCase):
    def test_blanc_apposition_et_phrase(self):
        t, _ = S.remarques('Condamner à payer [À COMPLÉTER : montant chiffré à demander à l’avocat et non à inventer] au titre des frais.')
        self.assertEqual(t, 'Condamner à payer [À COMPLÉTER : montant] au titre des frais.')
        t, partis = S.remarques('Condamner à une somme au titre de l’article 700, montant à demander à l’avocat et à justifier par la note jointe, et aux dépens.')
        self.assertIn('[À COMPLÉTER : montant]', t)
        self.assertIn('et aux dépens', t)
        self.assertEqual(len(partis), 1)
        t, _ = S.remarques('Une somme au titre de l’article 700, à chiffrer par l’avocat sans l’inventer, et aux dépens.')
        self.assertIn('[À COMPLÉTER : montant]', t)
        t, partis = S.remarques('Le contrat est rompu. Avant l’assignation, organiser et prouver une tentative de conciliation. Les sommes restent dues.')
        self.assertEqual((t, len(partis)), ('Le contrat est rompu. Les sommes restent dues.', 1))

    def test_un_argument_reste_sans_parler_de_notre_dossier(self):
        self.assertEqual(S.remarques('Il n’est pas établi dans les pièces que l’absence ait désorganisé le magasin.'), ('Il n’est pas établi que l’absence ait désorganisé le magasin.', []))

    def test_une_demande_ne_disparait_jamais(self):
        """W06 : toute la demande au titre de l'article 700 et des dépens partait avec la remarque."""
        q = "Rédige nos conclusions pour Mme Lambert"
        t, partis = S.remarques('- Condamner la société à payer la somme de [montant à chiffrer par l’avocat, à vérifier] euros au titre de l’article 700 du Code de procédure civile et aux dépens ;', q)
        self.assertEqual((t, partis), ('- Condamner la société à payer la somme de [À COMPLÉTER : montant] euros au titre de l’article 700 du Code de procédure civile et aux dépens ;', []))
        d = 'Condamner la société aux dépens, l’avocat devra le confirmer.'
        t, partis = S.remarques(d, q)
        self.assertEqual((t, partis[0]['reste']), (d, True))

    def test_ce_qui_est_retire_est_montre(self):
        v = passer('Le contrat est rompu. Avant l’assignation, organiser et prouver une tentative de conciliation. Les sommes restent dues.', ASSIGNER, [], DOSSIER)
        _, lignes = presenter(v)
        self.assertTrue(any(x.startswith('Retiré de l’écrit : « Avant l’assignation') for x in lignes), lignes)

    def test_ce_qui_est_de_l_acte_reste(self):
        for t in ('Avant l’audience, le défendeur a proposé un accord.', 'Avant toute signature, les parties ont échangé leurs documents.', 'L’avocat du demandeur a signifié ses conclusions.', 'Il reste [À COMPLÉTER : date de l’audience].'):
            self.assertEqual(S.remarques(t), (t, []))

    def test_l_etat_de_notre_dossier_n_est_pas_dans_l_acte(self):
        for x in ('Aucune convention collective plus favorable n’est signalée dans le dossier.', 'Aucune écriture de la défenderesse n’a été fournie au dossier.',
                  'Il n’est fait état d’aucun apport en nature dans les pièces fournies.'):
            t, partis = S.remarques('Le contrat est rompu. ' + x + ' Les sommes restent dues.')
            self.assertEqual((t, len(partis)), ('Le contrat est rompu. Les sommes restent dues.', 1), x)
        for x in ('Aucun décompte n’est fourni par le bailleur.', 'Aucune pièce versée au dossier par la société ne le prouve.', 'Aucun fait précis n’est mentionné dans la lettre de licenciement.'):
            self.assertEqual(S.remarques(x), (x, []))
        self.assertEqual(S.remarques('Soit [À COMPLÉTER : montant des congés payés, non chiffré dans les pièces].')[0], 'Soit [À COMPLÉTER : montant des congés payés].')

    def test_convention_d_honoraires(self):
        t = 'L’avocat devra informer le client de l’avancement.'
        self.assertEqual(S.remarques(t, 'Rédige la convention d’honoraires')[1], [])


class DateJuste(unittest.TestCase):
    """W06 : le correcteur remplaçait partout la vraie date du licenciement, écrite dans le seul titre de la pièce."""
    PHRASE = 'L’employeur a connu le fait le 2 juin 2026 et a licencié le 18 juin 2026, soit dans le délai de deux mois.'

    def test_seule_la_phrase_du_delai_change(self):
        t = 'Par lettre du 18 juin 2026, elle a été licenciée. ' + self.PHRASE
        neuf = L.corriger(t, ['Aucun fait ne se poursuit après un délai de deux mois.'], ['Connu le 2 juin 2026.'])[0]
        self.assertIn('Par lettre du 18 juin 2026', neuf)

    def test_la_marque_a_verifier_du_logiciel_garde_sa_donnee(self):
        from agent.sortie135 import remarques
        for dit in ('Dossier RG [À VÉRIFIER : 24/01234].', 'Audience du [À VÉRIFIER : 15 décembre 2026].'):
            self.assertEqual(remarques(dit), (dit, []))
        self.assertEqual(remarques('Payer [À VÉRIFIER : montant à confirmer par le client] euros.')[0], 'Payer [À COMPLÉTER : montant] euros.')

    def test_date_du_titre(self):
        v = passer('Mme Lambert a été licenciée. ' + self.PHRASE, 'Rédige nos conclusions pour Mme Lambert', [], [{'titre': 'Lettre de licenciement du 18 juin 2026', 'texte': 'Contrat rompu ce jour.'}, {'titre': 'Courriel', 'texte': 'Le 2 juin 2026.'}])
        self.assertNotIn('août 2026', v['texte'])


if __name__ == '__main__':
    unittest.main()

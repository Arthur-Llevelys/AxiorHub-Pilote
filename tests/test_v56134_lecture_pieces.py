"""5.6.134 : ce que la conduite d'un dossier lit dans les pièces sans IA, et ce qu'elle transmet à l'écrit. Pièces fictives."""
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent import az134 as A, lecture_pieces134 as L, producteurs134 as X
from agent.citations134 import nommer_textes, sans_numeros_internes
from agent.controles134 import pour_un_tiers


def piece(nom, texte):
    return {'nom': nom, 'chemin': '/D/' + nom, 'etag': 'e', 'texte': texte, 'erreur': ''}


LETTRE = piece('P3 Lettre du client à son avocat.pdf', 'Lettre confidentielle du 6 janvier 2027, M. ORVAL à son avocat. « Je veux faire annuler la vente. Pour vous seul : je tiens à ce que mon frère n’en sache rien. '
               'Assignez-les vite. Il pleut. »')


class Lecture(unittest.TestCase):
    def test_ce_que_le_client_veut_sans_ce_qu_il_confie(self):
        self.assertEqual([x for x, _ in L.souhaits([piece('P1 Bail.pdf', 'Je veux un loyer.'), LETTRE])], ['Je veux faire annuler la vente.', 'Assignez-les vite.'])

    def test_debiteur_nomme_par_les_factures(self):
        f = [piece('P1.pdf', 'FACTURE\nFacture n° 1 du 1er juin 2026. Client : BETA SAS, 4 rue Neuve.'), piece('P2.pdf', 'Facture n° 2. Client : BETA SAS.')]
        self.assertEqual(L.adverse_des_factures(f, 'ALPHA'), 'BETA SAS')
        self.assertEqual(L.adverse_des_factures(f, 'Beta SAS'), '', 'notre client n’est pas l’autre partie')
        self.assertEqual(L.adverse_des_factures(f + [piece('P3.pdf', 'Facture n° 3. Client : GAMMA.')]), '', 'deux noms : rien n’est proposé')

    def test_la_date_d_une_loi_n_est_pas_un_fait(self):
        self.assertEqual(L.sans_dates_de_textes('Bail du 1er août 2020, soumis à la loi du 6 juillet 1989.').count('1989'), 0)
        self.assertIn('2 mai 2026', L.sans_dates_de_textes('Ordonnance du 2 mai 2026 du juge.'))
        c = SimpleNamespace(pieces=lambda: [piece('P1.pdf', 'Bail du 1er août 2020, soumis à la loi n° 89-462 du 6 juillet 1989.')])
        self.assertEqual(X.chronologie(c)['texte'].split(' — ')[0], '1er août 2020')

    def test_familles(self):
        v = X.trouvees([piece('P1.pdf', 'OUVERTURE DE COMPTE PROFESSIONNEL. Une mise en demeure précède toute suspension. Bon de livraison signé.'), piece('P2 Fiches.pdf', 'Fiches de passage signées à l’accueil.'),
                        piece('P4.pdf', 'Un miroir est cassé. Je retiens cette somme et je bloque tous vos règlements.')])
        self.assertEqual(v, {'commande': ['P1.pdf'], 'livraison': ['P2 Fiches.pdf'], 'reponse': ['P4.pdf']})

    def test_delai_pour_contester_l_assemblee(self):
        suivi = piece('P2.pdf', 'Pli 2, procès-verbal : première présentation le jeudi 19 novembre 2026 ; retiré le vendredi 27 novembre 2026.')
        copro = piece('P1.pdf', 'Assemblée générale de la copropriété LES TILLEULS.')
        d = L.delais_courts([copro, suivi, LETTRE], date(2027, 1, 7))
        self.assertEqual([(x['le'], x['depart']) for x in d], [('2027-01-19', '2026-11-19')], 'la première présentation, pas le retrait')
        self.assertEqual(L.delais_courts([suivi], date(2027, 1, 7)), [], 'pas de copropriété au dossier')
        self.assertEqual(L.delais_courts([copro, suivi], date(2028, 6, 1)), [], 'expiré depuis plus d’un an')

    def test_autres_delais(self):
        dire = lambda t: [(x['cle'], x['le']) for x in L.delais_courts([piece('P1.pdf', t)], date(2026, 12, 20))]      # noqa: E731
        self.assertEqual(dire('Jugement du 3 novembre 2026, signifié le 1er décembre 2026.'), [('appel', '2027-01-01')])
        self.assertEqual(dire('L’ordonnance de référé a été signifiée le 10 décembre 2026.'), [('refere', '2026-12-25')])
        self.assertEqual(dire('Le jugement sera signifié avant le 1er décembre 2026.'), [])
        self.assertEqual(dire('Le jugement a été signifié à la société.'), [], 'aucune date : rien n’est inventé')
        self.assertEqual(dire('PROCÈS-VERBAL DE RÉCEPTION des travaux, le 12 janvier 2026. Réception avec réserves.'), [('parfait_achevement', '2027-01-12')])
        self.assertEqual(dire('Travaux de peinture. Lettre recommandée avec accusé de réception du 12 janvier 2026.'), [], 'un accusé de réception n’est pas une réception')

    def test_facture_de_transport(self):
        """Un an depuis la livraison, pas cinq ; des frais de transport ne font pas un contrat de transport."""
        from types import SimpleNamespace
        def dire(facture, autre):
            pieces = [piece('P1.pdf', autre), piece('P2.pdf', facture)]
            m = {'sorte': 'creance', 'le': '2026-06-08', 'ecarte': False, 'sources': ['P2.pdf'], 'reference': 'H648', 'centimes': 100, 'confirme': True}
            return X._factures(SimpleNamespace(plan={'compte': [m]}, pieces=lambda: pieces))[0][1:]
        texte = 'Facture n° H-648 du 8 juin 2026. Client : BETA SAS.\nTransport de plants, livrés le 2 juin 2026.\nÉchéance : 8 juillet 2026.'
        self.assertEqual(dire(texte, 'Conditions. Transporteur : ALPHA SARL.'), ('2026-07-08', '2027-06-02'))
        self.assertEqual(dire(texte.replace(', livrés le 2 juin 2026', ''), 'Transporteur : ALPHA SARL.'), ('2026-07-08', '2027-06-08'))
        self.assertEqual(dire(texte.replace('Transport de plants', 'Plants, frais de transport de plants compris'), 'Transporteur : ALPHA SARL.'), ('2026-07-08', '2031-07-08'))
        self.assertEqual(dire(texte, 'Bon de commande.'), ('2026-07-08', '2031-07-08'))


CONFRERE = piece('P2 Courrier Me VERNAC.pdf', 'Maître VERNAC, avocat, le 20 novembre 2026. Mon cher Confrère, mon client reconnaît devoir 9 000 €. Votre bien dévoué Confrère.')


class Reperes(unittest.TestCase):
    """Erreurs que le programme peut voir seul, relevées sur des dossiers fictifs notés à l'aveugle."""
    def test_lettre_entre_avocats(self):
        self.assertTrue(L.entre_avocats(CONFRERE))
        self.assertFalse(L.entre_avocats(piece('P2.pdf', CONFRERE['texte'] + ' Lettre OFFICIELLE.')), 'la mention officielle lève le secret')
        self.assertFalse(L.entre_avocats(piece('P3.pdf', 'Maître VERNAC, avocat. Monsieur, vous devez 9 000 € à ma cliente.')), 'adressée à une partie : pas une lettre entre avocats')
        texte, vues = L.sans_lettre_du_client('La dette est reconnue (P2). Le contrat est signé (P1).', [piece('P1.pdf', 'Contrat.'), CONFRERE], L.entre_avocats)
        self.assertEqual(L.cite_un_avocat('Par lettre du 20 novembre 2026, le conseil adverse reconnaît la dette. Votre courrier du 20 novembre 2026 est arrivé.', [CONFRERE]),
                         ['Par lettre du 20 novembre 2026, le conseil adverse reconnaît la dette.'], 'même citée sans numéro de pièce')
        self.assertEqual((texte, vues), ('La dette est reconnue. Le contrat est signé (P1).', ['La dette est reconnue (P2).']))

    def test_signification_qui_ne_dit_que_l_ordonnance(self):
        requete = piece('P1.pdf', 'Requête en injonction de payer. ORDONNANCE n° 21-26-000999 du 2 octobre 2026.')
        acte = piece('P2.pdf', 'SIGNIFICATION de l’ordonnance n° 21-26-000999, acte du lundi 9 novembre 2026.')
        d = L.delais_courts([requete, acte], date(2026, 12, 1))
        self.assertEqual([(x['cle'], x['depart'], x['le']) for x in d], [('injonction', '2026-11-09', '2026-12-09')])
        self.assertEqual(L.delais_courts([acte], date(2026, 12, 1)), [], 'sans injonction de payer au dossier, l’ordonnance peut être d’un autre type')
        refere = piece('P3.pdf', 'Signification de l’ordonnance de référé du 9 novembre 2026.')
        self.assertEqual([x['cle'] for x in L.delais_courts([requete, refere], date(2026, 12, 1))], ['refere'])

    def test_commandement_du_bail_commercial(self):
        bail = piece('P1.pdf', 'Bail commercial avec clause résolutoire.')
        d = L.delais_courts([bail, piece('P2.pdf', 'Commandement de payer signifié le 1er décembre 2026.')], date(2026, 12, 10))
        self.assertEqual([(x['cle'], x['le']) for x in d], [('bail_commercial', '2027-01-01')])
        self.assertEqual(L.delais_courts([piece('P2.pdf', 'Commandement de payer signifié le 1er décembre 2026.')], date(2026, 12, 10)), [], 'bail d’habitation : autre délai')
        lettre = 'Madame, je conteste ce commandement. À défaut, nous saisirons la juridiction compétente. Salutations.'
        self.assertIn('n’arrête pas le délai qui finit le 1er janvier 2027', X._lettre_sans_effet(d, lettre, date(2026, 12, 10))[0])
        self.assertEqual(X._lettre_sans_effet(d, 'ASSIGNATION devant le tribunal. PAR CES MOTIFS, suspendre la clause.', date(2026, 12, 10)), [])
        self.assertEqual(X._lettre_sans_effet(d, 'À l’attention du greffe du tribunal judiciaire\nObjet : opposition à injonction de payer\nJe forme opposition.', date(2026, 12, 10)), [], 'lettre au greffe : elle forme l’opposition')
        self.assertEqual(len(X._lettre_sans_effet(d, 'Institut fictif\nObjet : votre requête en injonction de payer\nMadame, nous ferons opposition à injonction de payer.', date(2026, 12, 10))), 1, 'lettre à l’adversaire')
        self.assertEqual(X._lettre_sans_effet(d, lettre, date(2027, 1, 5)), [], 'délai passé : l’avertissement ne sert plus')

    def test_somme_confiee_retiree_de_l_ecrit(self):
        for aveu in ('J’irais jusqu’à 3 500 €, mais gardez-le pour vous.', 'Je peux monter à 3 500 €. Ne leur dites pas.', 'Entre nous, 3 500 € me conviendraient.'):
            pieces = [piece('P1.pdf', 'Vente au prix de 9 000 €.'), piece('P2 Lettre du client à son avocat.pdf', 'Je conteste tout. Je réclame 700 € de frais. ' + aveu)]
            with self.subTest(aveu=aveu):
                texte, tues, siennes = L.sans_confidence('Le prix était de 9 000 €. Mon client propose 3 500 € pour solde. Il réclame 700 €. Salutations.', pieces)
                self.assertEqual(texte, 'Le prix était de 9 000 €. Il réclame 700 €. Salutations.')
                self.assertEqual((tues, siennes), (['Mon client propose 3 500 € pour solde.'], ['700 €']))
        meme = [piece('P1 Lettre de l’acheteur.pdf', 'Je réclame 3 500 € pour mes vacances.'), piece('P2 Lettre du client à son avocat.pdf', 'J’irais jusqu’à 3 500 €, gardez-le pour vous.')]
        texte, tues, siennes = L.sans_confidence('Vous réclamez 3 500 € pour vos vacances. Mon client est disposé à verser 3 500 € à titre transactionnel.', meme)
        self.assertEqual((texte, len(tues), siennes), ('Vous réclamez 3 500 € pour vos vacances.', 1, []), 'même chiffre, deux sens : seule l’offre est retirée')
        ordinaire = [piece('P1.pdf', 'Bail.'), piece('P2 Lettre du client à son avocat.pdf', 'Je dois 3 140 €. Je ne les paierai pas sans délai.')]
        self.assertEqual(L.sans_confidence('Le total est de 3 140 €.', ordinaire), ('Le total est de 3 140 €.', [], ['3 140 €']), 'rien n’est à taire : la somme est seulement signalée')

    def test_remarque_de_travail_laissee_dans_la_lettre(self):
        self.assertEqual(X._notes_restees('Vous réclamez 900 €. La source ne permet pas de déterminer si cette somme est due. Salutations.'), ['La source ne permet pas de déterminer si cette somme est due.'])
        self.assertEqual(X._notes_restees('Vos pièces ne prouvent rien. Le contrat ne permet pas cette retenue.'), [])

    def test_solde_negatif_jamais_presente_comme_un_resultat(self):
        plan = A.plan_type('contentieux')
        A.noter_montant(plan, 'creance', 100000, '2026-06-01', 'Facture 1', confirme=True)
        A.noter_montant(plan, 'paiement', 250000, '2026-06-20', 'Relevé', confirme=True)
        self.assertEqual(X._compte(plan)[-1], 'Compte à compléter : les paiements confirmés dépassent les factures lues de 1\u202f500,00 €. Une facture manque, ou un paiement est en trop.')
        self.assertEqual(len(X._doutes(plan)), 1)

    def test_procedure_collective_dans_un_contentieux(self):
        jugement = piece('P2.pdf', 'Jugement du 27 octobre 2026 ouvrant le redressement judiciaire de la société, publié au BODACC le 5 novembre 2026.')
        dire = lambda pieces, profil: X._reperes(SimpleNamespace(pieces=lambda: pieces, profil=profil))      # noqa: E731
        t = dire([piece('P1.pdf', 'Facture.'), jugement, CONFRERE], 'contentieux')
        for attendu in ('même quand la facture est datée après', '5 janvier 2027', 'P3 P2 Courrier Me VERNAC.pdf', 'art. 66-5'):
            self.assertIn(attendu, t)
        self.assertEqual(dire([piece('P1.pdf', 'Facture.')], 'contentieux'), '')
        self.assertNotIn('BODACC', dire([jugement], 'impaye'), 'l’impayé a déjà sa propre règle')


class Ecrit(unittest.TestCase):
    PIECES = [piece('P1.pdf', 'Contrat.'), piece('P2.pdf', 'Facture.'), LETTRE]

    def test_la_lettre_du_client_ne_sort_pas(self):
        t, vues = L.sans_lettre_du_client('Le contrat est signé (P1). La perte est de 25 000 € (P3). Le tout est prouvé (P2, P3).\nPièce n° 3 : lettre du client\nPièce n° 30 : autre.', self.PIECES)
        self.assertEqual(t, 'Le contrat est signé (P1). La perte est de 25 000 €. Le tout est prouvé (P2).\nPièce n° 30 : autre.')
        self.assertEqual(len(vues), 3)
        self.assertEqual(L.sans_lettre_du_client('Rien (P1).', self.PIECES), ('Rien (P1).', []))

    def test_un_texte_de_loi_n_est_pas_une_piece(self):
        dire = lambda t: sans_numeros_internes(t, 'numero')      # noqa: E731
        self.assertEqual(dire('L’article 22 de la loi n° 89-462 du 6 juillet 1989 (pièce n° 1) dispose que…'), 'L’article 22 de la loi n° 89-462 du 6 juillet 1989 dispose que…')
        self.assertEqual(dire('L’article 1223 du code civil (P2) permet…'), 'L’article 1223 du code civil permet…')
        self.assertEqual(dire('L’article 6 du contrat (P1) prévoit…'), 'L’article 6 du contrat (pièce n° 1) prévoit…')

    def test_article_sans_lettre_nomme_avec_son_code(self):
        droit = [{'id': 'D5', 'reference': 'Code de procédure civile, article 48'}, {'id': 'D6', 'reference': 'Loi n° 89-462 du 6 juillet 1989, article 22 (extrait)'}, {'id': 'D7', 'reference': 'Code du travail, article L1232-2'}]
        for avant, apres in (('Clause valable (P1, Art. D5 Code de procédure civile).', 'Clause valable (P1, Art. 48 Code de procédure civile).'), ('Clause valable (D5).', 'Clause valable (art. 48 du code de procédure civile).'),
                             ('Restitution (P1/D6).', 'Restitution (P1, art. 22 de la loi n° 89-462 du 6 juillet 1989).'), ('Selon l’article 48 (D5), oui.', 'Selon l’article 48, oui.'),
                             ('Convocation (Article L1232-2 du Code du travail, D7).', 'Convocation (Article L1232-2 du Code du travail).'), ('Rien (D9).', 'Rien (D9).')):
            self.assertEqual(nommer_textes(avant, droit), apres)

    def test_decision_que_le_client_n_a_pas_prise(self):
        phrase = 'À défaut, notre client nous a donné instruction d’engager toute procédure judiciaire.'
        self.assertEqual(L.decisions_annoncees('Payez.\n' + phrase, self.PIECES[:2]), [phrase])
        self.assertEqual(L.decisions_annoncees(phrase, [piece('N.pdf', 'Lettre à son avocat. « Je veux les assigner. »')]), [])
        self.assertEqual(L.decisions_annoncees('Notre client se réserve le droit de saisir le tribunal.', self.PIECES), [])

    def test_option_conseillee(self):
        self.assertEqual(L.conseil('* Option 1.\n\n**Option conseillée :** la réduction du prix, car la boutique sert.\n\n**Sommes réclamables**\n* 1 €'), 'la réduction du prix, car la boutique sert.')
        self.assertEqual(L.conseil('**Option conseillée**\nOption 2. Le reste est risqué.\n**7. Ce qui manque**'), 'Option 2. Le reste est risqué.')
        self.assertEqual(L.conseil('Aucune option.'), '')

    def test_sommes_a_ecarter_non_reprises(self):
        note = '**Sommes réclamables**\n* Réduction du prix : 3 120,00 €\n**Sommes à écarter**\n* Ventes perdues : 25 000,00 €, aucune preuve.\n\n**7. Ce qui manque**'
        self.assertEqual([n for n, _ in X.sommes_de_l_analyse(note)], ['Réduction du prix'])
        self.assertEqual(X.sommes_de_l_analyse('**Sommes demandées mais non dues**\n* Ventes perdues : 25 000,00 €'), [])

    def test_posture_reste_un_ecrit_pour_un_tiers(self):
        self.assertTrue(pour_un_tiers('Rédige le projet' + X.POSTURE))
        self.assertFalse(pour_un_tiers(X.ANALYSE % ('', 'x')), 'l’analyse reste une note interne')


class Analyse(unittest.TestCase):
    def test_points_contestes_en_tete(self):
        c = SimpleNamespace(profil='contentieux', pieces=lambda: [LETTRE], jour=date(2027, 1, 7), etape={'consigne': ''}, plan={'compte': []})
        doute = ['Contrôle incomplet.', 'Correction non posée, elle abîmait un point jugé juste : « Retard prouvé. » ; proposée : Retard non prouvé.']
        with patch.object(X, '_rediger', lambda *a, **k: ('**1. L’essentiel**\nRetard prouvé.', doute, {'contre': [], 'grille': []}, [])):
            r = X.analyse(c)
        self.assertTrue(r['texte'].startswith('**À lire d’abord : un point est contesté par les contrôles (partie 8).**'), r['texte'][:200])
        self.assertIn('**8. Points à trancher avant de valider**\n\n- Correction non posée', r['texte'])
        self.assertIn('**9. Ce que le client demande', r['texte'])
        with patch.object(X, '_rediger', lambda *a, **k: ('Texte.', doute[:1], {'contre': [], 'grille': []}, [])):
            self.assertTrue(X.analyse(c)['texte'].startswith('Texte.'))


class Montants(unittest.TestCase):
    def contexte(self, jour):
        pieces = [piece('F%d.pdf' % n, 'FACTURE\nFacture n° %d du %s.\nTotal TTC : 1 176,00 €\nÉchéance : %s.' % (n, le, fin)) for n, le, fin in (
            (1, '8 décembre 2021', '8 décembre 2021'), (2, '31 octobre 2026', '15 décembre 2026'), (3, '30 novembre 2026', '14 janvier 2027'))]
        compte = [{'id': str(n), 'sorte': 'creance', 'centimes': 117600, 'le': le, 'reference': '', 'sources': ['F%d.pdf' % n], 'confirme': True, 'ecarte': False}
                  for n, le in ((1, '2021-12-08'), (2, '2026-10-31'), (3, '2026-11-30'))]
        return SimpleNamespace(pieces=lambda: pieces, plan={'compte': compte}, jour=date.fromisoformat(jour))

    def test_echu_indemnite_et_prescription(self):
        t = X._montants(self.contexte('2026-12-18')).replace('\u202f', ' ')
        self.assertIn('Somme échue au 18 décembre 2026 : 2 352,00 €', t)
        self.assertIn('40,00 € × 2 factures payées en retard ou impayées à ce jour = 80,00 €', t)
        self.assertIn('exigible le 14 janvier 2027, donc pas encore due', t)
        self.assertIn('prescription peut-être acquise depuis le 8 décembre 2026', t)
        self.assertIn('URGENT. Facture du 8 décembre 2021', X._montants(self.contexte('2026-11-24')))

    def test_tout_echu(self):
        t = X._montants(self.contexte('2027-02-01')).replace('\u202f', ' ')
        self.assertNotIn('Somme échue au', t)
        self.assertIn('3 factures', t)

    def test_declaration_de_creance(self):
        t = X._montants(self.contexte('2026-12-18'), True)
        self.assertIn('Facture du 30 novembre 2026 : exigible le 14 janvier 2027.', t)
        self.assertNotRegex(t, 'Indemnité|pas encore due|Somme échue')

    def test_ecarts_de_compte(self):
        faux = X._ecarts_de_compte(self.contexte('2026-12-18'), 'Total : 3 528,00 €. Indemnité forfaitaire : 40,00 €.')
        self.assertEqual(len(faux), 3, faux)
        self.assertIn('somme échue au 18 décembre 2026', faux[0])
        juste = X._ecarts_de_compte(self.contexte('2026-12-18'), 'Total : 2 352,00 €. Indemnité forfaitaire : 80,00 €.')
        self.assertEqual([x[:36] for x in juste], ['La facture du 30 novembre 2026 n’est'])

    def test_ecart_de_delai(self):
        delais = [{'le': '2027-01-19', 'titre': 'Contester l’assemblée générale'}]
        self.assertIn('19 janvier 2027 ; le texte écrit aussi le 20 janvier 2027', X._ecarts_de_delai(delais, 'L’action expire le 20 janvier 2027.')[0])
        self.assertEqual(len(X._ecarts_de_delai(delais, 'Date de fin : 20/01/2027.')), 1)
        self.assertEqual(X._ecarts_de_delai(delais, 'Avant le 19 janvier 2027. Audience le 12 mars 2027.'), [])

    def test_points_sans_redite(self):
        texte = 'Agir avant le 20 janvier 2027. Majoration : 74,00 €.'
        lecture = 'Deux lectures différentes, à trancher : « Majoration : %s » ; autre lecture : Le montant des pénalités %s est de 222 €.'
        points = [lecture % ('74,00 €', 'de retard'), lecture % ('650,00 €', 'du retard'),
                  'Correction non posée, elle abîmait un point jugé juste : « Agir avant le 20 janvier 2027 » ; proposée : Agir avant le 20 janvier 2027, sans faute.',
                  'Correction non posée, elle abîmait un point jugé juste : « Agir avant le 20 janvier 2027 » ; proposée : Agir avant le 20 janvier 2027, soit 62 jours.']
        self.assertEqual(X._sans_redite(points, texte), [points[0], points[3]])

    def test_aucune_somme_n_est_pas_une_somme(self):
        self.assertEqual(X.sommes_de_l_analyse('**Sommes réclamables :**\n* *Aucune somme n’est réclamable.*\n* Principal : 100,00 €'), [('Principal', 'Principal : 100,00 €')])

    def test_reference_sans_mot_suspendu(self):
        from agent.citations134 import _SUSPENDU
        self.assertEqual([_SUSPENDU.sub('', x) for x in ('article 64-1 du', 'article 25-1 de la', 'article 1223 du Code civil')], ['article 64-1', 'article 25-1', 'article 1223 du Code civil'])

    def test_somme_ecrite(self):
        self.assertTrue(X._ecrite(235200, 'Soit 2\u202f352,00 € à payer') and X._ecrite(235200, 'Soit 2 352 €') and not X._ecrite(235200, 'Soit 12 352,00 €'))


if __name__ == '__main__':
    unittest.main()

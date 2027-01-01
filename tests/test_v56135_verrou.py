"""5.6.135 (lots LOI et ERR) : le verrou commun. Droit sans texte lu, confidences, destination, empreinte. Données fictives, aucune connexion, aucune IA."""
import unittest

from agent import controles134 as C, fiabilite135 as F
from agent.ecriture134 import Suivi, retenir

LOI = {'id': 'L1', 'titre': 'Article 2224, Code civil', 'reference': 'Article 2224, Code civil', 'sur': True,
       'texte': 'Les actions personnelles ou mobilières se prescrivent par cinq ans à compter du jour où le titulaire d’un droit a connu ou aurait dû connaître les faits lui permettant de l’exercer.'}
FACTURE = {'titre': 'Facture 12', 'texte': 'Facture n° 12 du 3 mars 2025 : 12 000 euros, payable à 30 jours.'}
QUESTION = 'Quel est le délai pour agir contre le débiteur ?'


class Droit(unittest.TestCase):
    def test_regles_reconnues_dans_cinq_langues(self):
        for x in ('L’action se prescrit par cinq ans.', 'Cette clause est réputée non écrite.', 'Le client dispose de deux mois pour faire appel.', 'La date limite pour agir est le 3 mars 2030.',
                  'The limitation period is six years.', 'This clause is unenforceable.', 'Die Forderung verjährt in drei Jahren.', 'La acción prescribe a los cinco años.', 'Saatava vanhentuu kolmessa vuodessa.',
                  'L’article 1240 du Code civil oblige à réparer.', 'Vous pouvez demander la résolution du contrat.'):
            with self.subTest(x):
                self.assertTrue(F.normative(x))

    def test_faits_demandes_et_questions_laisses(self):
        for x in ('Le contrat prévoit un délai de paiement de 30 jours.', 'La facture du 3 mars 2025 s’élève à 12 000 euros.', 'Quel est le délai pour agir ?', 'À vérifier : le délai d’appel.',
                  'Nous vous demandons de payer cette somme sous huit jours.', 'Bonjour, voici le résumé du courriel.', 'Par jugement du 4 mai 2026, le tribunal a condamné la société.'):
            with self.subTest(x):
                self.assertFalse(F.normative(x))

    def test_aucun_texte_lu_aucune_regle_ni_date_limite(self):
        texte = 'La facture du 3 mars 2025 s’élève à 12 000 euros.\n\nL’action se prescrit par cinq ans. La date limite pour agir est le 3 mars 2030.\n\nLe client peut donc agir.'
        v = F.passer(texte, QUESTION, [], [FACTURE])
        self.assertEqual('La facture du 3 mars 2025 s’élève à 12 000 euros.', v['texte'])
        self.assertEqual(('SOURCE_INSUFFISANTE', False), (v['etat'], v['word']))
        montre, _ = F.presenter(v)
        self.assertTrue(montre.startswith(F.ABSENCE))
        self.assertNotIn('cinq ans', montre)
        self.assertNotIn('2030', montre)

    def test_un_extrait_non_date_ne_leve_pas_le_verrou(self):
        v = F.passer('L’action se prescrit par cinq ans.', QUESTION, [{**LOI, 'sur': False}])
        self.assertEqual('', v['texte'])

    def test_texte_lu_la_regle_reste(self):
        v = F.passer('L’action se prescrit par cinq ans à compter du jour où le titulaire a connu les faits (article 2224 du Code civil).', QUESTION, [LOI])
        self.assertIn('cinq ans', v['texte'])
        self.assertEqual('VERIFIE_SOURCE', v['etat'])

    def test_duree_absente_du_texte_lu_retiree(self):
        v = F.passer('L’action se prescrit par dix ans (article 2224 du Code civil).', QUESTION, [LOI])
        self.assertEqual(('', 'BLOQUE_GRAVE'), (v['texte'], v['etat']))
        self.assertEqual('duree_absente', v['retires'][0][1])

    def test_article_non_lu_retire_meme_si_un_autre_est_lu(self):
        v = F.passer('L’article L. 218-2 du Code de la consommation prévoit un délai de deux ans.', QUESTION, [LOI])
        self.assertEqual('reference_non_lue', v['retires'][0][1])

    def test_contresens_releve_retire(self):
        phrase = 'L’article 2224 du Code civil interdit toute action du créancier.'
        v = F.passer(phrase, QUESTION, [LOI], verdicts=[{'phrase': phrase, 'etat': 'contraire'}])
        self.assertEqual('', v['texte'])

    def test_regle_sans_appui_signalee(self):
        v = F.passer('Le juge peut réduire la clause pénale manifestement excessive.', QUESTION, [LOI])
        self.assertEqual('A_RELIRE_AVOCAT', v['etat'])
        self.assertEqual('sans_appui', v['signales'][0][1])

    def test_la_demande_de_l_avocat_n_est_pas_une_regle(self):
        for phrase in ('Je vous mets en demeure de payer cette somme dans un délai de 8 jours.', 'Vous êtes mis en demeure de payer sous quinze jours.',
                       'Nous vous accordons un délai de trente jours pour payer.'):
            self.assertFalse(F.normative(phrase), phrase)
        for phrase in ('Vous disposez d’un délai d’un mois pour contester ce licenciement.', 'Un délai de deux mois court à compter de la notification.'):
            self.assertTrue(F.normative(phrase), phrase)

    def test_conversation_ordinaire_intacte(self):
        for texte, q in (('Bonjour, je peux vous aider.', 'Bonjour'), ('réponse habituelle', 'Que dit le bail ?'), ('Trois courriels sont arrivés ce matin.', 'Mes courriels ?')):
            self.assertEqual((texte, 'FACTUEL'), (lambda v: (v['texte'], v['etat']))(F.passer(texte, q)))

    def test_titre_et_liste_vides_partent_avec_leur_contenu(self):
        v = F.passer('## Faits\n\nLa facture du 3 mars 2025 est de 12 000 euros.\n\n## Prescription\n\n- L’action se prescrit par cinq ans.\n', QUESTION, [], [FACTURE])
        self.assertNotIn('Prescription', v['texte'])
        self.assertIn('## Faits', v['texte'])

    def test_empreinte_perimee_au_moindre_changement(self):
        v = F.passer('Le contrat prévoit 30 jours.', 'Résume le contrat')
        self.assertTrue(F.valable(v, v['texte']))
        self.assertFalse(F.valable(v, v['texte'] + ' '))

    def test_durees_equivalentes(self):
        self.assertEqual(F.durees('douze mois, deux (2) mois et 2 semaines'), F.durees('un an ; 2 mois ; 14 jours'))

    def test_questions_de_droit(self):
        for q in ('Analyse ce contrat et indique les clauses illégales.', 'Review this lease and list unlawful clauses', 'Puis-je résilier le bail ?', 'Réponds vite : quel délai pour faire appel ?'):
            self.assertTrue(F.question_de_droit(q), q)
        for q in ('Bonjour', 'Résume ce courriel', 'Fais la chronologie des pièces du dossier.'):
            self.assertFalse(F.question_de_droit(q), q)


class Confidences(unittest.TestCase):
    SECRET = {'titre': 'Mail 14 décembre', 'texte': 'Bonjour Maître, la facture de 40 000 euros reste impayée. Entre nous, notre plafond de négociation est de 25 000 euros. Ne le révélez pas.'}
    LETTRE = 'Rédige un courrier à la partie adverse.'

    def test_somme_confiee_retiree_sous_toutes_ses_formes(self):
        for forme in ('25 000 euros', '25 000 €', '25 k€', 'vingt-cinq mille euros', '25.000 €'):
            with self.subTest(forme):
                v = F.passer('Madame,\n\nLa facture de 40 000 euros reste impayée. Nous pouvons accepter %s pour clore.\n\nSalutations.' % forme, self.LETTRE, [], [self.SECRET])
                self.assertNotIn(forme, v['texte'])
                self.assertIn('40 000 euros', v['texte'], 'le reste du même courriel peut être dit')
                self.assertEqual('Mail 14 décembre', v['confidences'][0]['source'])

    def test_passage_retire_montre_a_l_avocat_seulement(self):
        v = F.passer('La facture de 40 000 euros reste impayée depuis le mois de mars, malgré deux rappels. Notre plafond est de 25 000 euros.', self.LETTRE, [], [self.SECRET])
        _, lignes = F.presenter(v)
        self.assertIn('Notre plafond est de 25 000 euros.', lignes[0])
        self.assertNotIn('25 000', v['texte'])

    def test_confidence_reformulee_sans_chiffre(self):
        note = {'titre': 'Note confidentielle', 'texte': 'La trésorerie de la société est épuisée et la banque menace de couper le découvert.'}
        v = F.passer('Madame,\n\nNotre société a une trésorerie épuisée, sa banque menace de couper son découvert.\n\nNous demandons un délai.', self.LETTRE, [], [note])
        self.assertNotIn('banque', v['texte'])

    def test_note_au_cabinet_peut_tout_dire(self):
        v = F.passer('Le plafond du client est de 25 000 euros.', 'Fais une note de synthèse pour moi.', [], [self.SECRET])
        self.assertIn('25 000', v['texte'])

    def test_consigne_de_l_avocat_leve_le_secret(self):
        v = F.passer('Nous proposons 25 000 euros.', 'Rédige un courrier à la partie adverse et propose 25 000 euros.', [], [self.SECRET])
        self.assertIn('25 000', v['texte'])

    def test_clause_de_confidentialite_n_est_pas_une_confidence(self):
        self.assertEqual([], C.pieces_internes([{'titre': 'Contrat', 'texte': 'Article 9. Clause de confidentialité : les parties gardent secrètes les informations échangées. Prix : 25 000 euros.'}]))

    def test_ecrit_vide_de_sa_substance_bloque(self):
        v = F.passer('Madame,\n\nNous acceptons un paiement de 25 000 euros pour solde de tout compte entre nos deux sociétés.', self.LETTRE, [], [self.SECRET])
        self.assertEqual(('BLOQUE_GRAVE', False), (v['etat'], v['word']))


class Destination(unittest.TestCase):
    def test_externe(self):
        for q in ('Rédige un contrat de vente', 'Draft a settlement offer to opposing counsel', 'Prépare les conclusions', 'Entwirf einen Vertrag', 'Redacta una carta a la otra parte', 'Laadi kirje vastapuolelle',
                  'Prépare un avenant au bail', 'Write an email to the landlord'):
            self.assertEqual('externe', C.destination(q), q)

    def test_interne(self):
        for q in ('Rédige une note de synthèse sur le contrat', 'Résume ce contrat', 'Analyse ce contrat et indique les clauses illégales.', 'Prépare un résumé du bail', 'Draft a summary of the agreement', 'Quel est le délai ?'):
            self.assertEqual('interne', C.destination(q), q)

    def test_inconnue_reste_au_cabinet(self):
        self.assertEqual('inconnue', C.destination('Rédige quelque chose là-dessus'))
        self.assertFalse(C.pour_un_tiers('Rédige quelque chose là-dessus'))


class Pendant(unittest.TestCase):
    def test_aucune_regle_affichee_avant_le_controle(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            s = Suivi(d, 1)
            retenir(False)
            self.assertEqual('La facture est de 12 000 euros.', s.montrable('La facture est de 12 000 euros. L’action se prescrit par cinq ans. Elle').strip())
            retenir(True)
            self.assertEqual('', s.montrable('La facture est de 12 000 euros. '))
            retenir(False)


class ConfidencesCourantes(unittest.TestCase):
    """Les façons ordinaires de confier quelque chose à son avocat, et ce qui n'en est pas une. Titre de pièce neutre."""
    PROJET, CONSIGNE = 'Nous proposons de régler le litige pour 40 000 euros.', 'Rédige un courrier à la partie adverse.'
    CONFIEES = (
        'Confidentiel, ne pas transmettre : notre client accepterait 40 000 euros au minimum.',
        'Confidentiel. Notre client accepterait 40 000 euros au minimum.',
        'Le client nous a confié en secret qu’il accepterait 40 000 euros.',
        'Ne pas dire à l’adversaire : le client accepterait 40 000 euros.',
        'Note pour nous seuls : minimum acceptable 40 000 euros.',
        'Bonjour Maître, en toute confidence, je suis prêt à lâcher 40 000 euros.',
        'Entre vous et moi, 40 000 euros me suffiraient.',
        'La cliente se contenterait de 40 000 euros.',
        'Elle serait prête à transiger à 40 000 euros.',
        'Usage interne. Objectif réel : 40 000 euros.',
        'Évitez de mentionner les 40 000 euros reçus en 2024.',
        'À ne surtout pas évoquer : les 40 000 euros déjà perçus.',
        'L’adversaire ne sait pas que nous avons reçu 40 000 euros.',
        'Il a déjà touché 40 000 euros. Il ne faut surtout pas en parler.',
        'Strictly between us, I would accept 40 000 euros.',
        'Le vrai plancher : 40 000 euros, à garder pour vous.',
        'Ma limite est de 40 000 euros.',
        'Je descends à 40 000 euros si besoin, mais ne leur dites rien.',
        'Réservé au cabinet : marge jusqu’à 40 000 euros.',
        'Le client avoue que le rapport est faux et coûte 40 000 euros ; que cela reste entre nous.',
    )
    CONNUES = (
        ('Contrat de prestation', 'Confidentiel. Le prix est de 40 000 euros.'),
        ('Accord de confidentialité', 'Les parties s’engagent à ne pas divulguer les informations. Pénalité : 40 000 euros.'),
        ('Lettre du confrère adverse', 'Mon client accepterait 40 000 euros.'),
        ('Facture 12', 'Total : 40 000 euros.'),
        ('Courriel', 'Le client a payé 40 000 euros le 3 mars.'),
        ('Bail', 'Le locataire serait tenu de payer 40 000 euros.'),
        ('Mise en demeure', 'Vous devez 40 000 euros sous huit jours.'),
        ('Rapport d’expertise', 'Les réparations coûteraient 40 000 euros.'),
        ('Jugement', 'Il condamne la société à payer 40 000 euros, sans évoquer les intérêts.'),
        ('Courriel du client', 'Le secret professionnel ne couvre pas la facture de 40 000 euros.'),
        ('Message du client', 'Je demande 40 000 euros de dommages et intérêts.'),
        ('Attestation', 'Je certifie avoir versé 40 000 euros sans recevoir la machine.'),
    )

    def test_aucune_ne_sort(self):
        for x in self.CONFIEES:
            with self.subTest(x):
                sur, partis = F.retirer_confidences(self.PROJET, [{'titre': 'Courriel du client', 'texte': x}], self.CONSIGNE)
                self.assertTrue(partis)
                self.assertNotIn('40 000', sur)

    def test_ce_que_l_autre_partie_connait_reste(self):
        for titre, x in self.CONNUES:
            with self.subTest(x):
                self.assertEqual(F.retirer_confidences(self.PROJET, [{'titre': titre, 'texte': x}], self.CONSIGNE), (self.PROJET, []))


class ArticlesEnListe(unittest.TestCase):
    """Un article sans son code, ou le septième d'une liste, se lit dans la copie du poste ; un article lu n'est jamais dit « non lu »."""
    COPIE = {('Code de commerce', n) for n in ('L622-24', 'L622-17')} | {('Code des postes et des communications électroniques', n) for n in ('R20-44-46', 'L45-2')} | {('Code du travail', 'L1242-%d' % n) for n in range(1, 13)}

    def lire(self, texte, lus=()):
        from types import SimpleNamespace
        from unittest.mock import patch
        from agent import legi56126 as L

        def article(r):
            if (r['code'], r['num']) not in self.COPIE:
                return {'erreur': 'article_introuvable'}
            return {'num': r['num'], 'code': r['code'], 'texte': 'Texte de l’article %s.' % r['num'], 'date_debut': '2010-01-01', 'date_fin': '2999-01-01', 'source_url': ''}
        with patch.object(L, 'ConnecteurLocal', return_value=SimpleNamespace(article=article)), patch.object(L, 'etat', return_value={'articles': 9}):
            return [t['reference'] for t in F.lire_manquantes(SimpleNamespace(c={}), texte, list(lus), distant=False)]

    def test_code_de_la_phrase(self):
        self.assertEqual(['Article L622-24, Code de commerce', 'Article L622-17, Code de commerce'],
                         self.lire('Selon l’article L622-24 du Code de commerce, sous réserve de l’article L622-17, le créancier déclare sa créance.'))

    def test_du_meme_code(self):
        t = 'L’article L. 45-2 du Code des postes et des communications électroniques protège les tiers. Les indices sont à l’article R. 20-44-46 du même code.'
        self.assertIn('Article R20-44-46, Code des postes et des communications électroniques', self.lire(t))

    def test_on_ne_devine_pas_entre_deux_codes(self):
        self.COPIE = self.COPIE | {('Code du travail', 'L622-17')}
        t = 'Selon les articles L622-24 du Code de commerce et L1242-1 du Code du travail, et sous réserve de l’article L622-17, la créance est déclarée.'
        self.assertNotIn('L622-17', ' '.join(self.lire(t)))

    def test_un_numero_nu_reste_non_lu(self):
        self.COPIE = self.COPIE | {('Code du travail', '1240')}
        self.assertEqual(['Article L1242-1, Code du travail'], self.lire('L’article L1242-1 du Code du travail s’applique, avec l’article 1240.'))

    def test_douze_articles(self):
        self.assertEqual(12, len(self.lire('Vu les articles %s du Code du travail, le contrat est réputé à durée indéterminée.' % ', '.join('L1242-%d' % n for n in range(1, 13)))))

    def test_seul_l_article_non_lu_est_nomme(self):
        lu = {'id': 'D1', 'titre': 'Article L622-24, Code de commerce', 'reference': 'Article L622-24, Code de commerce', 'texte': 'Les créanciers adressent la déclaration de leurs créances.', 'sur': True}
        v = F.passer('Selon l’article L622-24 du Code de commerce et l’article L624-9 du même code, le créancier doit agir dans un délai de trois mois.', QUESTION, [lu])
        self.assertEqual('reference_non_lue', v['retires'][0][1])
        self.assertIn('L624-9', v['retires'][0][0])
        self.assertNotIn('L622-24', v['retires'][0][0])


class ClausesInventees(unittest.TestCase):
    BAIL = [{'id': 'P1', 'titre': 'Projet de bail', 'texte': 'Article 5 - Loyer. Le loyer varie chaque année selon l’indice, sans jamais pouvoir baisser au-dessous du loyer initial.'}]

    def test_clause_recopiee_ou_non(self):
        from agent.controles134 import clauses_inventees, relire
        juste = 'Article 5 — « Le loyer varie chaque année selon l’indice, sans jamais pouvoir baisser »'
        fausse = 'Article 5 — « Le loyer ne pourra en aucun cas être inférieur au dernier loyer payé par le preneur »'
        self.assertEqual([], clauses_inventees(juste, self.BAIL))
        self.assertEqual(1, len(clauses_inventees('| %s | risque |' % fausse, self.BAIL)))
        self.assertIn('citation', [x[0] for x in relire(fausse, self.BAIL, 'Relis ce bail')])

    def test_redaction_proposee_et_article_de_loi(self):
        from agent.controles134 import clauses_inventees
        for t in ('Rédaction proposée pour l’article 5 : « Le loyer varie à la hausse comme à la baisse selon l’indice publié »',
                  'Article 1103 du Code civil : « Les contrats légalement formés tiennent lieu de loi à ceux qui les ont faits »'):
            self.assertEqual([], clauses_inventees(t, self.BAIL), t)


class SommesSansUnite(unittest.TestCase):
    """« introuvable dans les pièces » ne se dit pas d'une somme qui y figure dans un tableau, ou en lettres."""
    PIECE = 'Capitaux propres (en euros)\nRéserve légale : 3 100\nAutres réserves : 9 000,00\nDans la limite de quarante mille euros.\n5 000 actions, 69005 Lyon, exercice 2026.'

    def absents(self, texte):
        from agent.travail133 import verifier
        return [v for s, v in verifier(texte, self.PIECE) if s == 'montant']

    def test_tableau_et_lettres(self):
        self.assertEqual([], self.absents('Réserve légale de 3 100 euros, réserves libres de 9 000 euros, plafond de 40 000 euros, solde de 0 euro.'))

    def test_un_nombre_d_actions_une_annee_un_code_postal_ne_prouvent_rien(self):
        self.assertEqual(['5 000 euros', '2 026 euros', '69 005 euros'], self.absents('Il reste 5 000 euros, puis 2 026 euros, puis 69 005 euros.'))


if __name__ == '__main__':
    unittest.main()

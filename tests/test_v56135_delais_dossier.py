"""5.6.135 — échéances imposées par le dossier, matières, fausses alertes : cas fictifs, aucun réseau."""
import datetime as dt
import json
from pathlib import Path
import unittest

from agent import controles134 as C, echeances135 as E, fiabilite135 as F, travail133 as R, travaux135 as T, verifs134 as V

JOUR = dt.date(2026, 12, 29)


def lu(num, code, texte):
    return {'reference': 'Article %s du %s' % (num, code), 'titre': '', 'texte': texte, 'sur': True}


ART909 = lu('909', E.CPC, "L'intimé dispose d'un délai de trois mois à compter de la notification des conclusions de l'appelant.")
ART538 = lu('538', E.CPC, "Le délai de recours par une voie ordinaire est d'un mois en matière contentieuse.")


def piece(texte, titre=''):
    return {'titre': titre, 'texte': texte}


class Echeances(unittest.TestCase):
    INTIME = [piece("NOTIFICATION ENTRE AVOCATS\nDate et heure : 5 octobre 2026, 16 h 42\nObjet : conclusions d'appelante n° 1\nConstitution pour l'intimée le 28 juillet 2026.", 'Messages')]

    def test_conclusions_de_l_intime(self):
        r = E.calculer('Prépare nos conclusions d’intimée, je relis fin janvier', self.INTIME, [ART909], JOUR)
        self.assertEqual([x['date'] for x in r], [dt.date(2027, 1, 5)])
        self.assertIn('mardi 5 janvier 2027', E.lignes(r)[0])

    def test_rien_sans_le_texte_lu_ni_sa_duree(self):
        q = 'Prépare nos conclusions d’intimée'
        self.assertEqual(E.calculer(q, self.INTIME, [], JOUR), [])
        self.assertEqual(E.calculer(q, self.INTIME, [lu('909', E.CPC, "L'intimé dispose d'un délai de deux mois.")], JOUR), [])
        self.assertEqual(E.calculer(q, self.INTIME, [lu('909', 'Code civil', ART909['texte'])], JOUR), [])

    def test_signification_et_non_date_du_jugement(self):
        p = [piece('Signification du jugement du 8 décembre 2026 à M. Orvel Tasquin, remise à sa personne le 17 décembre 2026.')]
        x = E.calculer('Explique le jugement à mon client', p, [ART538], JOUR)[0]
        self.assertEqual((x['date'], x['report']), (dt.date(2027, 1, 17), dt.date(2027, 1, 18)))      # un dimanche

    def test_deja_en_appel_plus_d_echeance_d_appel(self):
        p = [piece('Signification du jugement remise le 17 décembre 2026. Déclaration d’appel du 20 décembre 2026.')]
        self.assertEqual(E.calculer('Où en est-on ?', p, [ART538], JOUR), [])

    def test_echeance_passee(self):
        p = [piece('Signification du jugement remise le 2 novembre 2026.')]
        r = E.calculer('Peut-on faire appel ?', p, [ART538], JOUR)
        self.assertTrue(r[0]['passee'])
        self.assertIn('dépassée', E.lignes(r)[0])

    def test_sans_date_rien(self):
        self.assertEqual(E.concernees('Peut-on faire appel ?', [piece('Le jugement sera signifié plus tard.')]), [])

    def test_jamais_donnee_a_l_adversaire(self):
        self.assertEqual(T.echeances_dites({'id': 'correspondance'}, 'Écris à l’avocat adverse', self.INTIME, [ART909]), [])
        self.assertEqual(T.echeances_dites({'id': 'consultation'}, 'Écris à l’avocat adverse', self.INTIME, [ART909]), [])


class Matieres(unittest.TestCase):
    def nums(self, travail, texte):
        return {n for _, n in T.matieres(travail, T._contexte(texte, []))}

    def test_selon_le_dossier(self):
        self.assertIn('L1235-3', self.nums('consultation', 'Mon client salarié conteste son licenciement sans cause réelle et sérieuse'))
        self.assertFalse(self.nums('mise_en_demeure', 'Bonjour'))

    def test_table_saine(self):
        d = json.loads((Path(T.__file__).parent / 'data' / 'travaux135.json').read_text(encoding='utf-8'))
        for m in d['matieres']:
            self.assertTrue(m['nom'] and m['si'] and m['articles'])
            for code, num in m['articles']:
                self.assertTrue(code and num, m['nom'])

    def test_interets_entre_professionnels_pas_au_salarie(self):
        f = next(x for x in T.TRAVAUX if x['id'] == 'mise_en_demeure') if hasattr(T, 'TRAVAUX') else T.reconnaitre('Rédige une mise en demeure')
        arts = T.articles(f, T._contexte('Mise en demeure à la société Ovarel de payer les salaires dus à son salarié', []))
        self.assertNotIn('L441-10', {n for _, n in arts})
        arts = T.articles(f, T._contexte('Mise en demeure à la société Ovarel de payer trois factures', []))
        self.assertIn('L441-10', {n for _, n in arts})


class Reconnaissance(unittest.TestCase):
    def test_contrat_nomme_avant_le_verbe(self):
        self.assertEqual(T.reconnaitre('Voici la promesse de vente de ma cliente. Relis-la et dis-moi les risques.')['id'], 'relecture_contrat')

    def test_partie_defendue_dite_dans_la_demande(self):
        q = 'Fais la mise en demeure pour Verrerie Oltramar, trois factures impayées'
        f = T.reconnaitre(q)
        self.assertNotIn('la partie que défend le cabinet', T.manquants(f, T._contexte(q, []), q))


class FaussesAlertes(unittest.TestCase):
    def test_theme(self):
        self.assertEqual(F.theme('Le tribunal prononce la nullité'), 'la nullité')
        self.assertEqual(F.theme('Le tribunal est compétent'), 'le tribunal compétent')

    def test_articles_du_document_lui_meme(self):
        texte = 'ARTICLE 1 – OBJET\nVente.\n\n### 5. Prix\nVoir l’article 1.'
        self.assertEqual(R.articles_internes(texte), {'1', '5'})
        self.assertFalse([x for x in R.faits_absents(texte, 'Vente') if x[0] == 'article'])

    def test_jour_abrege_dans_un_releve(self):
        self.assertFalse(R.faits_absents('Le virement du 16 novembre 2026 est déduit.', 'Relevé 2026\n16/11 virement reçu'))
        self.assertTrue(R.faits_absents('Le virement du 17 novembre 2026 est déduit.', 'Relevé 2026\n16/11 virement reçu'))

    def test_identite_du_client_dans_un_contrat_sauf_ordre_contraire(self):
        note = [{'titre': 'Note d’entretien', 'texte': 'Mme Ylda Corvesane habite 12 rue des Tilleuls, 69003 Lyon.'}]
        self.assertTrue(C.identites(note, 'Rédige le contrat de prestation'))
        self.assertFalse(C.identites(note, 'Réponds à l’avocat adverse'))

    def test_somme_repetee(self):
        self.assertTrue(V.origine_montant('4 600', ['2 150', '2 150', '300']))
        self.assertFalse(V.origine_montant('4 601', ['2 150', '2 150', '300']))


class DatesQuiNeSontPasDesDelais(unittest.TestCase):
    """Dossiers W02, W12 et W16 : une date de pièce, une date de loi ou un départ supposé ne font pas retirer la phrase."""

    def test_date_de_loi(self):
        from agent import delais135 as L
        self.assertEqual(L.fausses('À défaut de délai de paiement, vous vous exposez à la résiliation, selon l’article 24 de la loi n° 89-462 du 6 juillet 1989.', [], ['Bail du 1er mars 2024.']), [])
        self.assertEqual(len(L.fausses('Selon la loi du 6 juillet 1989, le délai expire le 12 mars 2027.', ['délai de deux mois'], ['Lettre du 3 décembre 2026.'])), 1)

    def test_depart_suppose(self):
        from agent import delais135 as L
        lu = ['Le délai de prévenance ne peut être inférieur à deux semaines après un mois de présence.', 'quatorze jours']
        self.assertEqual(L.fausses('Si vous remettez la lettre le 4 janvier 2027, le délai de 14 jours expire le 18 janvier 2027.', lu, ['Embauche du 5 octobre 2026.']), [])
        self.assertEqual(len(L.fausses('Si vous remettez la lettre le 4 janvier 2027, le délai de 14 jours expire le 25 janvier 2027.', lu, ['Embauche du 5 octobre 2026.'])), 1)

    def test_date_ecrite_dans_le_titre_d_une_piece(self):
        from agent import fiabilite135 as F
        lettre = 'Le délai de livraison du bon de commande du 4 septembre 2026 est dépassé.\n\nVous n’avez pas livré la cuisine commandée.'
        v = F.passer(lettre, 'Rédige la lettre au vendeur', [], [{'titre': 'Bon de commande du 4 septembre 2026', 'texte': 'Vendeur : société fictive. Prix 8 900 euros.'}], [], [], [])
        self.assertIn('4 septembre 2026', v['texte'])
        self.assertNotIn('date_non_calculee', [m for _, m in v['retires']])


if __name__ == '__main__':
    unittest.main()

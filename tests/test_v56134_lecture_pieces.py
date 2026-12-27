"""5.6.134 : ce que la conduite d'un dossier lit dans les pièces sans IA, et ce qu'elle transmet à l'écrit. Pièces fictives."""
from datetime import date
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent import lecture_pieces134 as L, producteurs134 as X
from agent.citations134 import sans_numeros_internes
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

    def test_somme_ecrite(self):
        self.assertTrue(X._ecrite(235200, 'Soit 2\u202f352,00 € à payer') and X._ecrite(235200, 'Soit 2 352 €') and not X._ecrite(235200, 'Soit 12 352,00 €'))


if __name__ == '__main__':
    unittest.main()

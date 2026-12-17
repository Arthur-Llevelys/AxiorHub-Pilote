"""Retour de négociation. Données fictives, aucune transmission, aucun modèle."""

import json
import unittest
from agent import negociation56122 as N


def evaluer(lignes, base=None, position=None, nature='concession', ajout=False):
    paragraphes = [
        {'index': i, 'texte': t, 'segments': [{'genre': 'ins' if ajout else 'normal', 'texte': t}]} for i, t in enumerate(lignes)
    ]
    memoire = [{'id': 'p', 'nature': nature, 'sujet': 'Révision', 'texte': position}] if position else []
    return N.comparer(paragraphes, base, memoire)['constats']


class RetourContrat(unittest.TestCase):
    def test_lettres_et_chiffres_comptent(self):
        ref = 'Le Client doit faire intervenir un expert sous 48 heures.'
        for texte in (
            ref.replace('48', '72'),
            ref.replace('48 heures', '48 jours'),
            ref.replace('doit', 'ne doit pas'),
            ref[:-1] + ' ou sur demande tardive.',
        ):
            with self.subTest(texte=texte):
                c = evaluer([texte], None, ref, ajout=True)[0]
                self.assertEqual(c['gravite'], 'important')
                self.assertNotEqual(c['titre'], 'Concession déjà accordée')

    def test_l_ordre_change_la_charge(self):
        a = 'Le Bailleur devra rembourser au Preneur les frais supplémentaires.'
        b = 'Le Preneur devra rembourser au Bailleur les frais supplémentaires.'
        c = evaluer([b], None, a, 'accord', True)[0]
        self.assertEqual((c['gravite'], c['avant'], c['apres']), ('important', a, b))

    def test_accord_exact_sur_tout_le_paragraphe(self):
        a = 'Un paiement en 3 fois est possible.'
        self.assertEqual(evaluer([a.replace('3 fois', '3\u00a0fois')], None, a, ajout=True)[0]['gravite'], 'info')
        p = {
            'index': 3,
            'texte': a + ' Sur décision du seul prêteur.',
            'segments': [{'texte': a, 'genre': 'ins'}, {'genre': 'normal', 'texte': ' Sur décision du seul prêteur.'}],
        }
        v = N.comparer([p], None, [dict(id='1', nature='accord', texte=a, sujet='Paiement')])
        self.assertEqual(v['compte']['info'], 0)
        self.assertEqual(v['compte']['important'], 1)

    def test_refus_maintenu_ou_negation(self):
        a = 'La société garantit tous les remboursements.'
        b = 'La société ne garantit pas tous les remboursements.'
        self.assertFalse(evaluer([b], [b], a, 'refus'))
        self.assertEqual(evaluer([a], [b], a, 'refus')[0]['gravite'], 'critique')
        self.assertFalse(any(c['gravite'] == 'critique' for c in evaluer([b], [a], a, 'refus')))

    def test_refus_a_cheval_sur_deux_paragraphes(self):
        a, b = 'Le locataire supporte les réparations', 'des installations aux frais du gérant.'
        c = evaluer([a, b], None, a + ' ' + b, 'refus')[0]
        self.assertEqual((c['bloc'], c['bloc_fin'], c['gravite']), ('b0', 'b1', 'critique'))
        self.assertFalse(evaluer([a, 'Article 7', b], None, a + ' ' + b, 'refus'))

    def test_annexe_manquante_ou_montant_isole(self):
        t = 'Le tarif figure en annexe 3.2.'
        for aff in ([t], [t, 'Annexe 3.2', '9 €'], [t, 'Annexe 3.1', '2 €']):
            v = evaluer(aff, [t, 'Annexe 3.2', '2 €'])
            self.assertEqual(v[0]['sujet'], 'Annexe 3.2')
            self.assertIn('2 €', v[0]['avant'])

    def test_definition_changee_ou_supprimee(self):
        clause = 'Le Prix est exigible à réception.'
        a = '« Prix » désigne 12 euros.'
        for b in [[], [a.replace('12', '15')]]:
            c = evaluer(b + ['Article 1', clause], [a, 'Article 1', clause])[0]
            self.assertEqual(c['code'], 'definition_modifiee')
            self.assertEqual(c['sujet'], 'Prix')
            self.assertEqual(c['extrait'], clause)

    def test_suppression_sans_marque(self):
        a = 'Le délégataire doit garantir les accès.'
        b = 'Une permanence sera assurée sous 2 heures.'
        c = evaluer([a], [a, b])
        self.assertEqual(len(c), 1)
        self.assertEqual((c[0]['bloc'], c[0]['avant']), ('r1', b))
        self.assertFalse(evaluer([b, a], [a, b]))

    def test_ancienne_formulation_supprimee(self):
        a = 'Le dirigeant accepte une caution personnelle.'
        p = {'index': 1, 'texte': '', 'segments': [dict(genre='del', texte=a)]}
        c = N.comparer([p], [a], [dict(nature='refus', texte=a, id='v', sujet='Caution')])
        self.assertEqual(c['compte'], {'critique': 0, 'important': 0, 'info': 1})
        self.assertIn('Suppression', c['constats'][0]['titre'])

    def test_le_mandat_ne_sort_pas(self):
        self.assertNotIn(
            'secret du comité',
            json.dumps(evaluer(['Un projet est soumis.'], None, 'secret du comité', 'limite', True), ensure_ascii=False),
        )

    def test_montrer_un_ecart_lointain(self):
        texte = 'Les dépenses suivantes sont mentionnées. ' * 28 + 'Garantie pendant 8 jours.'
        c = evaluer([texte.replace('8 jours', '9 jours')], [texte])[0]
        self.assertIn('8 jours', c['avant'])
        self.assertIn('9 jours', c['apres'])

    def test_sans_reference_explicite(self):
        v = N.comparer([], [], [])
        self.assertIn('Aucune version', v['limites'][0])
        self.assertFalse(v['constats'])

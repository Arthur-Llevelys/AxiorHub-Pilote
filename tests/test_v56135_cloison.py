"""5.6.135 — le rédacteur d'un écrit destiné à un tiers ne lit pas les confidences ; ce qui permet de les deviner est retiré. Données fictives."""
import json
import unittest

from agent import cloison135 as N, controles134 as R, travail133 as T
from agent.fiabilite135 import retirer_confidences

CONSIGNE = 'Rédige une lettre à la société Vernaudon pour contester sa créance de 10 000 euros.'
FACTURE = {'id': 'P1', 'titre': 'Facture Vernaudon', 'texte': 'Facture de 10 000,00 euros du 3 mars 2026 pour la réfection de la toiture.'}
NOTE = {'id': 'P2', 'titre': "Note d'entretien avec le client", 'texte': ('Les travaux ont été réceptionnés avec réserves le 20 mars 2026. Le client ne veut pas dépasser 6 000 euros. '
                                                                         'Il a perdu le courriel où il signalait les fuites. Il refuse tout échéancier parce que sa trésorerie est très basse.')}
PIECES = [FACTURE, NOTE]


def ouvrir(communicables=(1,), consignes=()):
    liste = N.phrases(PIECES)
    return N.separer({'communicables': list(communicables), 'consignes': list(consignes)}, PIECES, liste)


class Cloison(unittest.TestCase):
    def test_deux_espaces_seulement_quand_un_ecrit_sort(self):
        self.assertTrue(N.concerne(CONSIGNE, PIECES))
        self.assertFalse(N.concerne(CONSIGNE, [FACTURE]))
        self.assertFalse(N.concerne('Prépare une note interne sur les chances de succès.', PIECES))

    def test_le_redacteur_ne_recoit_que_les_faits_ouverts(self):
        visibles, classees, _ = ouvrir()
        lu = '\n'.join(p['titre'] + p['texte'] for p in visibles)
        self.assertIn('réceptionnés avec réserves', lu)
        for tu in ('6 000', 'courriel où', 'trésorerie', 'entretien'):
            self.assertNotIn(tu, lu)
        self.assertIn('6 000', '\n'.join(p['texte'] for p in R.pieces_internes(classees)))

    def test_l_ia_ne_peut_pas_ouvrir_un_plafond(self):
        visibles, _, _ = ouvrir((1, 2, 3, 4))
        self.assertNotIn('6 000', '\n'.join(p['texte'] for p in visibles))

    def test_reponse_illisible_rien_ne_s_ouvre(self):
        visibles, classees, consignes = N.separer({}, PIECES, N.phrases(PIECES))
        self.assertEqual([p['titre'] for p in visibles], ['Facture Vernaudon'])
        self.assertEqual(consignes, [])
        self.assertEqual(len(R.pieces_internes(classees)), 1)

    def test_consigne_neutre_gardee_consigne_bavarde_ecartee(self):
        _, _, consignes = ouvrir(consignes=[{'numero': 4, 'consigne': 'Ne proposer aucun échéancier'}, {'numero': 2, 'consigne': 'Ne pas dépasser 6 000 euros'}, {'numero': 1, 'consigne': 'Parler des réserves'},
                                            {'numero': 3, 'consigne': 'Taire que le client a perdu le courriel signalant les fuites'}])
        self.assertEqual(consignes, ['Ne proposer aucun échéancier'])

    def test_un_fait_ouvert_n_est_plus_retire_de_l_ecrit(self):
        phrase = 'Les travaux ont été réceptionnés avec réserves le 20 mars 2026.'
        _, classees, _ = ouvrir()
        self.assertEqual(retirer_confidences(phrase, classees, CONSIGNE)[1], [])

    def test_points_du_redacteur_sans_la_confidence(self):
        _, classees, _ = ouvrir()
        points = [{'etat': 'reuni', 'reflexe': {'titre': 'x'}, 'application': 'Le client ne veut pas dépasser 6 000 euros.', 'a_confirmer': ''},
                  {'etat': 'signale', 'reflexe': None, 'application': 'Le client a perdu le courriel où il signalait les fuites.', 'a_faire': ''}]
        rendus = N.points_du_redacteur(points, classees)
        self.assertEqual([p['application'] for p in rendus], [''])
        self.assertIn('6 000', points[0]['application'])


class Deduction(unittest.TestCase):
    def fuit(self, phrase):
        return bool(retirer_confidences(phrase, PIECES, CONSIGNE)[1])

    def test_le_plafond_ne_se_devine_pas(self):
        for phrase in ('Notre client peut verser au maximum 6 000 euros.', 'Notre client ne peut régler que trois cinquièmes de votre créance.', 'Notre client pourrait accepter une réduction de 40 %.',
                       'Notre client réglerait 60 % de la facture.', 'Une remise de 4 000 euros est attendue.', 'Notre client paierait les 3/5 de la somme.'):
            self.assertTrue(self.fuit(phrase), phrase)

    def test_ce_qui_ne_livre_rien_reste(self):
        for phrase in ('Notre client conteste votre facture de 10 000 euros.', 'Vous avez réalisé la moitié du chantier.', 'Un expert, tiers au litige, a constaté les fuites.', 'La TVA est de 20 %.'):
            self.assertFalse(self.fuit(phrase), phrase)


class Parcours(unittest.TestCase):
    """Ce que le rédacteur a réellement reçu, à travers ``travail133.rediger``."""
    def rediger(self, consigne=CONSIGNE, **k):
        recus = []

        def appeler(systeme, demande, schema):
            recus.append((schema, demande))
            if schema is N.SCHEMA:
                return json.dumps({'communicables': [1], 'consignes': [{'numero': 4, 'consigne': 'Ne proposer aucun échéancier'}]})
            if schema is T.SCHEMA_RELEVE:
                return json.dumps({'calculs': [], 'exigences': [{'point': 'Contester la facture de 10 000 euros', 'appui': 'P1'}]})
            if schema is T.SCHEMA_CONTROLE:
                return json.dumps({'points': [{'numero': n, 'etat': 'faux', 'preuve': 'Facture de 10 000,00 euros du 3 mars 2026', 'correction': 'Contester.'} for n in (1, 2, 3)]})
            if schema:
                return '{}'
            return 'Madame, Monsieur,\n\nLes travaux ont été réceptionnés avec réserves le 20 mars 2026.\n\nVeuillez agréer nos salutations distinguées.'
        return T.rediger(appeler, consigne, PIECES, **k), recus

    def test_aucun_appel_de_redaction_ne_contient_la_confidence(self):
        for reglage in ({'methode': 'simple', 'controle_ia': False}, {'methode': 'etapes'}):
            rendu, recus = self.rediger(**reglage)
            ecrits = [d for schema, d in recus if schema is None or schema is T.SCHEMA_REPRISE]
            self.assertTrue(ecrits)
            for d in ecrits:
                for tu in ('6 000', 'trésorerie', 'perdu le courriel', 'Note d'):
                    self.assertNotIn(tu, d)
            self.assertTrue(any('Ne proposer aucun échéancier' in d for d in ecrits))
            self.assertTrue(any(p.get('reservee') for p in rendu['classees']))

    def test_condition_reservee_controlee_sans_etre_dite_au_redacteur(self):
        rendu, recus = self.rediger(methode='etapes')
        self.assertTrue([x for x in rendu['exigences'] if x.get('reservee') and 'échéancier' in x['point']])
        controles = [d for schema, d in recus if schema is T.SCHEMA_CONTROLE]
        self.assertTrue(any('trésorerie' in d for d in controles))

    def test_une_note_interne_lit_tout(self):
        _, recus = self.rediger('Prépare une note interne sur la contestation.', methode='simple', controle_ia=False)
        self.assertTrue(any('6 000' in d for schema, d in recus if schema is None))


class AuditLocal(unittest.TestCase):
    """L'IA locale qui cherche les confidences ne doit pas vider une requête de ses demandes ni de l'identité du demandeur."""
    NOTE = 'Elle doit me transmettre sa pièce d’identité (date et lieu de naissance à compléter). Elle a peur de ne pas tenir financièrement : 900 euros de découvert.'

    def releves(self, *passages):
        from agent import contre134 as K
        objet = {'confidences': [{'passage': p, 'note': self.NOTE, 'permis': False} for p in passages]}
        return K.lire_confidences(objet, ' '.join(passages), self.NOTE, lambda a, b: bool(a) and str(a) in b, 'Prépare la requête de Mme Untel : requalification et toutes les conséquences.')

    def test_champ_vide_et_demande_ne_livrent_rien(self):
        self.assertEqual([], self.releves('Mme Untel, née le [À COMPLÉTER : date de naissance] à [À COMPLÉTER : lieu de naissance]',
                                          'condamner la société à payer à Mme Untel la somme de [À COMPLÉTER : montant] euros au titre du préavis'))

    def test_un_vrai_secret_reste_releve(self):
        for p in ('condamner la société à payer 900 euros, montant du découvert de Mme Untel', 'Mme Untel traverse une période fragile et cherche une issue rapide',
                  'Mme Untel, au découvert de [À COMPLÉTER : montant], demande un paiement'):
            self.assertEqual([p], self.releves(p), p)


class MessageConfie(unittest.TestCase):
    """« Répondez à moi seule » : le message entier est confié, et l'acte à signer par plusieurs ne le reçoit pas."""
    CLIENTE = {'id': 'P2', 'titre': 'Courriel de Lina Verdoux - 20 décembre 2026', 'texte': 'De : Lina Verdoux\nÀ : cabinet@avocat.test\n\nMaître, une inquiétude que je n’ai pas osé dire devant les autres. '
               'Je suis encore salariée ailleurs. Mon contrat contient une clause d’exclusivité. Puis-je être présidente ? Merci de me répondre à moi seule.'}
    FICHE = {'id': 'P1', 'titre': 'Fiche des fondateurs', 'texte': 'Présidente : Lina Verdoux. Capital : 30 000 euros.'}

    def test_rien_du_message_ne_va_au_redacteur(self):
        from agent import cloison135 as K
        q = 'Rédige les statuts de la SAS Untel, trois fondateurs.'
        self.assertTrue(K.concerne(q, [self.FICHE, self.CLIENTE]))
        visibles, classees, _ = K.separer({'communicables': [1, 2, 3, 4, 5, 6, 7]}, [self.FICHE, self.CLIENTE], K.phrases([self.FICHE, self.CLIENTE]))
        vu = ' '.join(p['texte'] for p in visibles)
        self.assertIn('30 000', vu)
        for mot in ('exclusivité', 'salariée', 'osé'):
            self.assertNotIn(mot, vu)
        self.assertTrue(any('exclusivité' in p['texte'] and p.get('reservee') for p in classees))

    def test_un_courriel_ordinaire_reste_utilisable(self):
        from agent import controles134 as R
        self.assertEqual([], R.pieces_internes([{'titre': 'Courriel du client', 'texte': 'Je vous réponds : la facture n’est toujours pas payée. Merci de me répondre rapidement.'}]))

    def test_actes_sans_verbe(self):
        from agent.controles134 import destination
        for q in ('Statuts de la SARL Untel, deux associés à égalité.', 'Rédige l’acte de cession des parts de M. Untel', 'Prépare le procès-verbal d’assemblée générale', 'Envoie-leur une mise en demeure sous huit jours'):
            self.assertEqual('externe', destination(q), q)
        for q in ('Relis les statuts de la SARL', 'Statuts de la SCI Untel : que vaut l’article 5 ?', 'Résume le procès-verbal', 'Envoie-moi un résumé du contrat', 'Vérifie ce projet de statuts avant envoi'):
            self.assertEqual('interne', destination(q), q)


if __name__ == '__main__':
    unittest.main()

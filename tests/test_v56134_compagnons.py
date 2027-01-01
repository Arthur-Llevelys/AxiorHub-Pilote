"""5.6.134 : textes compagnons lus à la source, sommes dues et oubliées."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

from agent import approfondi133 as A, compagnons134 as C, contre134 as K, controles134 as R, travail133 as T

sys.path.append(str(Path(__file__).resolve().parents[1] / 'scripts'))
from banc_textes134 import textes      # noqa: E402

BANC = json.loads((Path(__file__).resolve().parents[1] / 'bench' / 'public56134' / 'dossiers.json').read_text(encoding='utf-8'))
LETTRE = ('Par lettre recommandée présentée le 5 novembre 2026, vous avez notifié à ma cliente son licenciement pour faute grave, pour une absence du 12 au 14 octobre 2026.\n'
          'Je conteste ce licenciement et vous demande :\n1. Indemnité de préavis\nDeux mois de salaire (article L. 1234-1) : 2 100,00 € × 2 = 4 200,00 €%s.\n'
          '2. %s\nArticle L. 1235-3 du code du travail, 6 ans : de 6 300,00 € à 14 700,00 €.\n%s')


def reference(n):
    d = BANC['dossiers'][n]
    return '\n'.join([*d['pieces'].values(), *(x['titre'] + '\n' + x['texte'] for x in textes(d, BANC['droit']))])


class Compagnons(unittest.TestCase):
    def sortes(self, texte, ref):
        return [(s, x) for s, x, _ in C.oublis(texte, ref)]

    def test_un_article_qui_renvoie_a_un_autre_n_est_pas_lu_seul(self):
        droit = [{'id': 'D1', 'titre': 'Code du travail, article L1235-3', 'reference': 'article L. 1235-3 du code du travail', 'texte': 'x'}]
        self.assertEqual({'L1234-9', 'R1234-1', 'R1234-2', 'L1234-5'}, {r['numero'].replace('. ', '').replace('.', '') for r in C.manquants(droit)})
        self.assertEqual([], C.manquants([{'id': 'D1', 'titre': 'Code civil, article 1231-1', 'reference': 'article 1231-1 du code civil', 'texte': 'x'}]))
        self.assertEqual([], C.manquants([{'id': 'D1', 'titre': 'Code du travail, article L1235-3-1', 'reference': '', 'texte': 'x'}]), 'un autre article')
        appels = []

        def lire(refs, deja):
            appels.append(len(refs))
            return [{'id': 'D9', 'titre': 'Code du travail, article L1234-9', 'reference': '', 'texte': 'a' * 50}, {'id': 'D10', 'titre': 'Code du travail, article R1234-2', 'reference': '', 'texte': 'b' * 500}]
        out = C.completer(droit, lire, 100)
        self.assertEqual((['D1', 'D2'], [4]), ([d['id'] for d in out], appels), 'un texte trop long pour la place restante n’est pas coupé : il est laissé')
        self.assertEqual([4], [appels[0]] if C.completer([], lire, 100) == [] else None, 'rien de lu, rien à compléter')

    def test_la_recherche_lit_les_compagnons(self):
        class Desk:
            c = {}
            def audit(self, *a):
                pass
        source = {'reference': 'article L. 441-10 du code de commerce', 'titre': 'Code de commerce, article L441-10', 'version': '', 'texte': 'x', 'url': '', 'lu_en_entier': True, 'version_verifiee': True, 'sorte': 'article', 'message': ''}
        vus = []

        def preparer(desk, modele, question, pieces, matter=None, formulaire=None):
            if formulaire:
                vus.extend(x['article'] for x in formulaire['textes'])
                return {'sources': [{**source, 'reference': 'article D. 441-5 du code de commerce', 'titre': 'Code de commerce, article D441-5', 'texte': 'fixé à 40 euros'}], 'trace': {}}
            return {'sources': [dict(source)], 'trace': {'contraire': {'trouvee': True, 'message': ''}, 'permise': True, 'non_trouvees': []}}
        with patch('agent.recherche134.preparer', preparer):
            gardes, lignes, douteux = A.textes_de_loi(Desk(), None, 'q', [{'id': 'P1', 'titre': 't', 'texte': 'x'}], {'id': 'D'}, 40_000)
        self.assertEqual((['D1', 'D2'], 1, []), ([d['id'] for d in gardes], len(vus), douteux))
        self.assertIn('D441-5', ' '.join(lignes))

    def test_indemnite_de_licenciement_oubliee_et_chiffree(self):
        ref = reference(2)
        for nom in ('Indemnité pour licenciement sans cause réelle et sérieuse', 'Indemnité de licenciement'):      # la seconde est un faux nom des dommages-intérêts
            dits = self.sortes(LETTRE % ('', nom, ''), ref)
            self.assertEqual(['oubli', 'oubli'], [s for s, _ in dits], nom)
            self.assertIn('2 100 € × 6 / 4 + 2 100 € × 4 / 12 / 4 = 3 325 € pour une ancienneté de 6 ans et 4 mois', dits[0][1])
        complete = LETTRE % (', outre 420,00 € de congés payés sur préavis', 'Dommages-intérêts pour licenciement sans cause réelle et sérieuse', '3. Indemnité légale de licenciement : 3 325,00 €.')
        self.assertEqual([], self.sortes(complete, ref))
        self.assertEqual([], self.sortes(complete.replace('Indemnité légale de', 'Indemnité de'), ref), 'demandée sous son nom courant, avec son montant')

    @staticmethod
    def pieces(n, change=lambda t: t, droit=True):
        d = BANC['dossiers'][n]
        faits = [{'id': 'P%d' % i, 'titre': k, 'texte': change(v)} for i, (k, v) in enumerate(d['pieces'].items(), 1)]
        return faits + ([{**x, 'id': 'D%d' % i} for i, x in enumerate(textes(d, BANC['droit']), 1)] if droit else [])

    def test_factures_echues_avant_le_jugement(self):
        dit, = C.dus(self.pieces(1))
        self.assertTrue(dit.endswith('3 × 40 € = 120 €'), dit)
        self.assertIn('la facture 2026-10 échue le 30 novembre 2026 avant le jugement du 1er décembre 2026', dit)
        dit, = C.dus(self.pieces(1, lambda t: t.replace('jugement du 1er décembre', 'jugement du 15 novembre')))
        self.assertTrue(dit.endswith('2 × 40 € = 80 €') and '2026-10' not in dit, 'la troisième facture n’était pas échue : la procédure interdisait de la payer')
        dit, = C.dus(self.pieces(1, lambda t: t.replace('1 000,00 €, motif « acompte', '2 400,00 €, motif « acompte')))
        self.assertTrue(dit.endswith('2 × 40 € = 80 €') and '2026-08' not in dit, 'facture entièrement réglée : on ne sait pas si elle le fut à temps')
        self.assertEqual([], C.dus(self.pieces(1), 'Le client renonce aux pénalités et indemnités.'))
        self.assertEqual([], C.dus(self.pieces(1, droit=False)), 'texte de loi non lu')
        self.assertEqual([], C.dus(self.pieces(1, lambda t: t.replace('Payable à trente jours.', ''))), 'échéance inconnue')
        self.assertEqual([], C.dus(self.pieces(0)), 'aucune procédure collective')

    def test_sommes_du_licenciement_calculees_avant_d_ecrire(self):
        dits = C.dus(self.pieces(2))
        self.assertEqual(['2 100 € × 2 = 4 200 €', '4 200 € / 10 = 420 €', '2 100 € × 6 / 4 + 2 100 € × 4 / 12 / 4 = 3 325 €', '2 100 € × 3 = 6 300 €', '2 100 € × 7 = 14 700 €'], [x.rsplit(' : ', 1)[1] for x in dits])
        self.assertIn('si la faute grave ou lourde est écartée', dits[0])
        self.assertEqual([], C.dus(self.pieces(2, droit=False)))
        self.assertEqual([], C.dus(self.pieces(2, lambda t: t.replace('faute grave', 'motif personnel').replace('Ni préavis ni indemnité.', 'Préavis de deux mois exécuté.'))), 'préavis exécuté')
        self.assertEqual([], C.dus(self.pieces(2, lambda t: t.replace('1er septembre 2020', '1er juillet 2026'))), 'moins de six mois')
        dits = C.dus(self.pieces(2, lambda t: t.replace('1er septembre 2020', '1er septembre 2025')))
        self.assertIn('2 100 € × 1 = 2 100 €', dits[0], 'entre six mois et deux ans : un mois')
        self.assertEqual([], T.verifier('Je demande 3 325,00 € d’indemnité légale, 4 200,00 € de préavis et 420,00 € de congés payés.', reference(2), C.dus(self.pieces(2))), 'les sommes calculées ne sont pas dites introuvables')

    def test_bareme_lu_dans_l_article(self):
        tableau = 'Code du travail, article L1235-3\nAncienneté | minimale | maximale\n1 | 1 | 2\n2 | 3 | 3,5\n6 | 3 | 7\n30 et au-delà | 3 | 20\nmoins de onze salariés :\n6 | 1,5\n'
        self.assertEqual([(3, 7), (3, 3.5), (3, 20), None, None], [C.bareme(tableau, n) for n in (6, 2, 41, 5, 0)])
        self.assertIsNone(C.bareme(tableau.replace('L1235-3', 'L1235-2'), 6), 'un autre article')
        self.assertEqual([17, 17, 7, 40, 17, 0, 0], [C._effectif(x) for x in ('dix-sept', '17', 'sept', '40', 'quarante', 'les', 'vos')])
        for avant, apres, attendu in (('dix-sept salariés', 'sept salariés', ['maximum']), ('L\'entreprise emploie dix-sept salariés.', '', ['minimum', 'maximum'])):
            dits = [x for x in C.dus(self.pieces(2, lambda t: t.replace(avant, apres))) if '1235-3' in x]
            self.assertEqual(attendu, [m for x in dits for m in ('minimum', 'maximum') if m + ' pour' in x], apres)
        self.assertIn('moins de onze salariés', dits[0], 'effectif inconnu : la ligne le dit')

    def test_indemnite_legale_mal_calculee(self):
        lettre = LETTRE % (', outre 420,00 € de congés payés sur préavis', 'Dommages-intérêts pour licenciement sans cause réelle et sérieuse', '3. Indemnité légale de licenciement (article L. 1234-9) : %s €.')
        self.assertEqual(['legale'], [s for s, _ in self.sortes(lettre % '3 237,50', reference(2))], 'ancienneté arrêtée à la lettre de licenciement')
        self.assertEqual([], self.sortes(lettre % '3 325,00', reference(2)))
        self.assertEqual([], self.sortes(lettre % '3 900,00' + ' La convention collective donne plus.', reference(2)))
        self.assertIn('3 325 €', T._dire_constats(C.oublis(lettre % '3 237,50', reference(2)))[0])
        muette = lettre.replace('Dommages-intérêts pour licenciement sans cause réelle et sérieuse\nArticle L. 1235-3 du code du travail, 6 ans : de 6 300,00 € à 14 700,00 €.', 'Rappel de salaire') % '3 325,00'
        self.assertEqual(['oubli'], [s for s, _ in self.sortes(muette, reference(2))])
        self.assertIn('L. 1235-3', self.sortes(muette, reference(2))[0][1])

    def test_l_ia_recoit_les_sommes_dues(self):
        vus = []

        def appeler(systeme, demande, schema):
            vus.append(demande)
            return '{"calculs": [], "exigences": []}' if schema else 'Lettre.'
        T.rediger(appeler, 'Rédige la contestation du licenciement.', self.pieces(2), reprise=False, genre='acte')
        self.assertTrue(vus and all('= 3 325 €' in v and 'Résultats calculés par le programme' in v for v in vus[:4]), 'dès l’analyse : une somme tenue pour perdue à ce stade n’est plus réclamée ensuite')

    def test_le_second_regard_ne_renverse_pas_un_calcul_du_programme(self):
        surs = C.dus(self.pieces(2), 'Rédige la lettre à l’employeur.')
        lues = (('* Calcul pour 4 mois (prorata) : 2 100,00 € × 4 / 12 / 4 = 175,00 €.', 'Le calcul au prorata pour 2 mois est de 87,50 €.'),
                ('* Montant réclamé : 3 150,00 € + 175,00 € = 3 325,00 € brut.', 'Le montant de l’indemnité est de 3 237,50 €.'),
                ('soit jusqu’au 5 janvier 2027, totalisant 6 ans et 4 mois', 'L’ancienneté est de 6 ans et 2 mois.'))
        for passage, autre in lues:
            self.assertTrue(K.renverse(passage, autre, surs), passage)
        for passage, autre in (('Le salaire de 2 100 € donne une indemnité de 5 000 €', 'Elle est de 4 200 €'), ('Le salaire est de 2 100 €', 'Il est aussi versé en décembre'),
                               ('Le délai est de 3 mois', 'Le délai est de 2 mois')):
            self.assertFalse(K.renverse(passage, autre, surs), passage)
        x = {'passage': lues[1][0], 'autre_lecture': lues[1][1], 'piece': 'une phrase', 'raison': 'second_regard', 'correction': 'Montant réclamé : 3 237,50 €.'}
        self.assertEqual([1, 0], [len(K.lire_ecarts({'ecarts': [x]}, '', '', lambda a, b: True, s)) for s in ((), surs)])

    def test_indemnite_calculee_jamais_refusee_par_la_relecture(self):
        surs = C.dus(self.pieces(1), 'Rédige la déclaration de créance.')
        refus = 'L’indemnité forfaitaire de 40 € n’est pas réclamable car l’ouverture du redressement judiciaire interdit le paiement à l’échéance.'
        for passage, autre in (('Indemnité forfaitaire pour frais de recouvrement : 40,00 €.', refus), ('4. Indemnités forfaitaires de recouvrement. Montant : 120,00 €', 'Le montant des indemnités forfaitaires est de 0,00 €.'),
                               ('MONTANT TOTAL DE LA DÉCLARATION : 6 320,00 €.', 'Le montant total de la créance à déclarer est de 6 200,00 €.')):
            self.assertTrue(K.renverse(passage, autre, surs), autre)
            self.assertFalse(K.renverse(passage, autre, ()), autre)
        for passage, autre in (('TOTAL : 7 320,00 €', 'Le total est de 6 320,00 €, l’acompte de 1 000 € ayant été reçu.'), ('Le total est de 6 200,00 €.', 'Il manque les indemnités forfaitaires, 120,00 €.')):
            self.assertFalse(K.renverse(passage, autre, surs), autre)
        self.assertEqual([True, True, False], [K.nie(x, surs) for x in ('Préciser que l’indemnité forfaitaire est exclue car le redressement interdit le paiement', 'Mention de l’absence d’indemnité forfaitaire de recouvrement', 'Montant des indemnités forfaitaires : 120,00 €')])

    def test_abandon_la_somme_calculee_est_redemandee(self):
        lettre = 'Déclaration de créance. Total : 6 200,00 €. En conséquence, l’indemnité forfaitaire pour frais de recouvrement prévue par l’article D. 441-5 n’est pas réclamée.'
        dits = [(s, x) for s, x, _ in R.relire(lettre, self.pieces(1), 'Rédige la déclaration de créance adressée au mandataire judiciaire.') if s in ('abandon', 'oubli')]
        self.assertEqual(['abandon', 'oubli'], [s for s, _ in dits])
        self.assertTrue(dits[1][1].endswith('3 × 40 € = 120 €'))

    def test_sans_le_texte_ou_hors_sujet_rien_n_est_dit(self):
        lettre = LETTRE % ('', 'Dommages-intérêts', '')
        self.assertEqual([], self.sortes(lettre, '\n'.join(BANC['dossiers'][2]['pieces'].values())), 'texte de loi non lu')
        reponse = 'Vous contestez votre licenciement et réclamez un préavis de 4 200,00 €. Ce licenciement repose sur une faute grave établie.'
        self.assertEqual([], self.sortes(reponse, reference(2)), 'réponse de l’employeur')

    def test_donnee_douteuse_aucun_montant(self):
        ref = reference(2)
        self.assertIn('montant à calculer', self.sortes(LETTRE % ('', 'Dommages-intérêts', ''), ref + '\nSalaire brut mensuel : 2 300,00 €.')[0][1], 'deux salaires')
        self.assertIn('montant à calculer', self.sortes(LETTRE.replace('le 5 novembre 2026', 'récemment') % ('', 'Dommages-intérêts', ''), ref)[0][1], 'pas de date de rupture')
        long = ref.replace('1er septembre 2020', '1er septembre 2010')      # au-delà de dix ans, un tiers de mois
        self.assertIn('2 100 € × 10 / 4 + 2 100 € × 6 / 3 + 2 100 € × 4 / 12 / 3 = 9 683,33 €', self.sortes(LETTRE % ('', 'Dommages-intérêts', ''), long)[0][1])

    def test_forfait_de_quarante_euros(self):
        ref = reference(0)
        self.assertEqual(['forfait'], [s for s, _ in self.sortes('S’y ajoute l’indemnité forfaitaire pour frais de recouvrement, dont le montant reste à déterminer.', ref)])
        for juste in ('S’y ajoute l’indemnité forfaitaire de 40 € pour frais de recouvrement.', 'Indemnité forfaitaire : 40,00 euros.', 'Le solde est de 15 024,00 €.'):
            self.assertEqual([], self.sortes(juste, ref), juste)
        self.assertEqual(1, len(self.sortes('Indemnité forfaitaire comprise dans les 6 240 € dus.', ref)), '6 240 n’est pas 40')
        muette = 'Déclaration de créance : facture n° 2026-09 du 30 septembre 2026, 2 400,00 €.'
        self.assertEqual(['oubli'], [s for s, _ in self.sortes(muette, reference(1))])
        self.assertEqual([], self.sortes(muette + ' Pénalités de retard : pour mémoire.', reference(1)))
        self.assertEqual([], self.sortes(muette, reference(1) + '\nCourriel du client : réclamez le solde, sans pénalités.'), 'le client ne le veut pas')

    def test_le_constat_va_a_l_ia_puis_a_l_avocat(self):
        d, ref = BANC['dossiers'][2], reference(2)
        pieces = [{'id': 'P%d' % n, 'titre': k, 'texte': v} for n, (k, v) in enumerate(d['pieces'].items(), 1)] + textes(d, BANC['droit'])
        lettre = LETTRE % ('', 'Dommages-intérêts', '')
        constats = [x for x in R.relire(lettre, pieces, 'Rédige la lettre à l’employeur qui conteste le licenciement.') if x[0] == 'oubli']
        self.assertEqual(2, len(constats))
        self.assertIn('Somme oubliée', T._dire_constats(constats)[0])
        self.assertIn('convention collective', A.CONSTATS['oubli'])
        self.assertEqual([], [x for x in R.relire(lettre, pieces, 'Explique-moi ce que la cliente peut demander.') if x[0] == 'oubli'], 'une note interne n’est pas une demande')
        ecrite = lettre + '3. Indemnité légale de licenciement (article L. 1234-9) : 2 100 € × 6 / 4 + 2 100 € × 4 / 12 / 4 = 3 325 €.'
        self.assertEqual([], [x for x in T.verifier(ecrite, ref, []) if x[1].startswith('3 325')], 'un montant justifié par son calcul n’est pas « introuvable »')


class RuptureConventionnelle(unittest.TestCase):
    """5.6.135 : le minimum et le premier jour possible sont calculés par le programme, avec les articles lus."""
    TEXTES = ' '.join('article %s du Code du travail' % x for x in ('L1237-13', 'L1237-14', 'L1234-9', 'R1234-2'))
    PIECES = [{'id': 'P1', 'titre': 'Courriel', 'texte': 'Date : 3 décembre 2026\nIl partirait le 31 janvier 2027. Nous signons le 11 janvier.'},
              {'id': 'P2', 'titre': 'Fiche', 'texte': 'Contrat à durée indéterminée depuis le 1er septembre 2014.\nSalaire brut moyen des douze derniers mois : 2 400 euros par mois.\nSalaire brut moyen des trois derniers mois : 2 520 euros par mois.'}]

    def lignes(self, consigne='Rédige la rupture conventionnelle de M. Untel, départ au 31 janvier, signature le 11 janvier.', pieces=None, textes=None):
        return C._conventionnelle(pieces or self.PIECES, consigne, self.TEXTES if textes is None else textes)

    def test_calendrier_et_minimum(self):
        calendrier, minimum = self.lignes()
        self.assertIn('rétractation possible jusqu’au 26 janvier 2027', calendrier)
        self.assertIn('au plus tôt le 27 janvier 2027', calendrier)
        self.assertIn('rupture au plus tôt le 14 février 2027', calendrier)
        self.assertIn('Un départ le 31 janvier 2027 est impossible', calendrier)
        self.assertIn('12 ans et 5 mois', minimum)      # au 14 février 2027, sur le meilleur salaire
        self.assertIn('= 8 330 €', minimum)

    def test_rien_sans_texte_ni_donnee(self):
        self.assertEqual([], self.lignes(textes=''))
        self.assertEqual([], self.lignes(consigne='Rédige la lettre de licenciement de M. Untel, départ au 31 janvier.'))
        self.assertEqual(1, len(self.lignes(pieces=self.PIECES[:1])))      # sans salaire ni entrée : le calendrier seul
        self.assertEqual([], self.lignes(consigne='Rédige la rupture conventionnelle.', pieces=self.PIECES[1:]))


if __name__ == '__main__':
    unittest.main()

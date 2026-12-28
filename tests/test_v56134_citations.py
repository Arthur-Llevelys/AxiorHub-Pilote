"""5.6.134 (J134-22 et 23) : chaque référence comparée au texte lu ; lecture à la place de l'autre partie. IA simulée, cas fictifs."""
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent import approfondi133 as A, citations134 as Q, contradicteur134 as X, controles134 as R, travail133 as T
from agent.common import Stop

ARTICLE = {'id': 'D1', 'titre': 'Article L441-10 du code de commerce (en vigueur)', 'reference': 'Article L441-10 du code de commerce',
           'texte': 'Sauf disposition contraire, le délai de règlement des sommes dues ne peut dépasser trente jours après la date de réception des marchandises. '
                    'Tout professionnel en situation de retard de paiement est de plein droit débiteur d’une indemnité forfaitaire pour frais de recouvrement.'}
PIECES = [{'id': 'P1', 'titre': 'Facture.pdf', 'texte': 'Facture du 5 mai 2026 de 9 000 €. La société Tamaris a reçu le meuble le 7 mai 2026 et l’a gardé.'},
          {'id': 'P2', 'titre': 'Lettre de Tamaris.pdf', 'texte': 'Nous invoquons l’article 1231-5 du code civil. Le meuble est arrivé avec dix jours de retard.'}]
FAUSSE = 'L’article L. 441-10 du code de commerce impose un paiement dans les soixante jours de la facture.'
JUSTE = 'L’article L. 441-10 du code de commerce impose en principe un paiement dans les trente jours de la réception.'
PROJET = 'Madame,\n\nVous devez 9 000 €. %s\n\nCordialement.' % FAUSSE
EXTRAIT = 'le délai de règlement des sommes dues ne peut dépasser trente jours après la date de réception'
DEMANDE = 'Rédige la mise en demeure adressée à la société Tamaris.'


class IA:
    """Une réponse par schéma ; ``avis`` : verdicts successifs du citateur."""
    def __init__(self, avis=(), projet=PROJET, objections=(), nuisibles=()):
        self.avis, self.projet, self.objections, self.nuisibles, self.vus = list(avis), projet, list(objections), list(nuisibles), []

    def __call__(self, systeme, demande, schema):
        champs = (schema or {}).get('properties', {})
        self.vus.append((next(iter(champs), ''), demande))
        if 'citations' in champs:
            return json.dumps({'citations': self.avis.pop(0) if self.avis else []})
        if 'objections' in champs:
            return json.dumps({'objections': self.objections, 'nuisibles': self.nuisibles})
        if 'exigences' in champs:
            return json.dumps({'calculs': [], 'exigences': [{'point': 'Somme due : 9 000 €', 'appui': 'P1'}]})
        if 'points' in champs:
            return json.dumps({'points': [{'numero': 1, 'etat': 'present', 'preuve': 'Facture du 5 mai 2026 de 9 000 €', 'correction': ''}]})
        if 'retouches' in champs:
            return json.dumps({'retouches': []})
        return self.projet

    def combien(self, champ):
        return sum(c == champ for c, _ in self.vus)


def avis(avis_, extrait=EXTRAIT, correction='', numero=1):
    return {'numero': numero, 'extrait': extrait, 'avis': avis_, 'correction': correction}


def rendre(ia, textes=(ARTICLE,), **k):
    return T.rediger(ia, DEMANDE, [*PIECES, *[{c: d[c] for c in ('id', 'titre', 'texte')} for d in textes]], methode='directe', textes=list(textes), **k)


class Reperage(unittest.TestCase):
    def test_une_ligne_par_phrase(self):
        t = 'Selon l’art. L. 441-10 du code de commerce, trente jours. La Cour (Cass. com., 3 mars 2020, n° 18-21.123) le confirme. L’article 3 du contrat ne dit rien.'
        c = Q.citations(t)
        self.assertEqual([len(x['references']) for x in c], [1, 1])
        self.assertTrue(c[0]['phrase'].startswith('Selon') and c[0]['phrase'].endswith('trente jours.'))

    def test_un_texte_qui_cite_n_est_pas_le_texte_cite(self):
        ref = Q.citations('L’article 1231-5 du code civil modère la clause pénale.')[0]['references'][0]
        self.assertIsNone(Q.lu(ref, [{**ARTICLE, 'texte': 'Voir l’article 1231-5 du code civil.'}]))
        self.assertIsNotNone(Q.lu(ref, [{'id': 'D2', 'titre': '', 'reference': 'Article 1231-5 du code civil', 'texte': '…'}]))


class Citateur(unittest.TestCase):
    def test_reference_verifiee(self):
        r = rendre(IA([[avis('appuie')]]))
        self.assertEqual([(x['etat'], x['correction']) for x in r['citations']], [('verifiee', '')])
        self.assertNotIn('citations', r['statut']['motifs'])
        self.assertEqual(A.lignes_citations(r), [])

    def test_avis_sans_passage_exact_ne_vaut_rien(self):
        for extrait in ('', 'trente jours', 'le délai est de soixante jours fin de mois à compter de la facture'):
            r = rendre(IA([[avis('appuie', extrait)]]))
            self.assertEqual(r['citations'][0]['etat'], 'a_verifier', extrait)
            self.assertIn('citations', r['statut']['motifs'])

    def test_phrase_fausse_corrigee_puis_comparee_de_nouveau(self):
        ia = IA([[avis('dit_autre_chose', correction=JUSTE)], [avis('appuie')]])
        r = rendre(ia)
        self.assertIn(JUSTE, r['texte'])
        self.assertNotIn('soixante', r['texte'])
        self.assertEqual(([x['etat'] for x in r['citations']], len(r['citations_corrigees']), ia.combien('citations')), (['verifiee'], 1, 2))
        self.assertIn('Phrase corrigée', A.lignes_citations(r)[0])
        self.assertEqual(r['controle_de'], T.empreinte(r['texte']))

    def test_exception_de_la_loi_etrangere_a_l_affaire(self):
        phrase = 'Une indemnité forfaitaire est due (article L. 441-10 du code de commerce).'
        reserve = ', sous réserve que l’ouverture d’une procédure de sauvegarde, de redressement ou de liquidation judiciaire n’interdise pas le paiement'
        ajoutee = phrase[:-1] + reserve + '.'
        devis = [{'id': 'P1', 'titre': 'Devis', 'texte': 'En cas de redressement judiciaire du client, le solde devient exigible.'}]
        jugement = [{'id': 'P1', 'titre': 'Avis', 'texte': 'Jugement du 1er décembre 2026 ouvrant le redressement judiciaire.'}]
        self.assertEqual('', Q.sans_exception_etrangere(phrase, ajoutee, devis), 'rien d’autre à corriger')
        self.assertEqual(ajoutee, Q.sans_exception_etrangere(phrase, ajoutee, jugement), 'la procédure est ouverte : la réserve compte')
        juste = 'Une indemnité forfaitaire de 40 € est due de plein droit (article L. 441-10 du code de commerce).'
        self.assertEqual(juste, Q.sans_exception_etrangere(phrase, juste[:-1] + reserve + '.', devis), 'le reste de la correction est gardé')
        self.assertEqual(JUSTE, Q.sans_exception_etrangere(FAUSSE, JUSTE, devis))
        projet = PROJET.replace(FAUSSE, phrase)
        r = rendre(IA([[avis('en_partie', correction=ajoutee)]], projet))
        self.assertNotIn('redressement', r['texte'])
        self.assertEqual(['verifiee'], [x['etat'] for x in r['citations']])

    def test_correction_refusee_si_elle_invente(self):
        r = rendre(IA([[avis('dit_autre_chose', correction='L’article L. 441-10 du code de commerce impose 4 321 € de pénalité.')]]))
        self.assertIn(FAUSSE, r['texte'])
        self.assertEqual(r['citations'][0]['etat'], 'contraire')
        self.assertIn('ne dit pas cela', A.lignes_citations(r)[0])

    def test_texte_vu_dans_une_piece_adverse_n_est_pas_lu(self):
        r = rendre(IA(projet='Vous devez 9 000 €. L’article 1231-5 du code civil ne s’applique pas.'))
        self.assertEqual([x['etat'] for x in r['citations']], ['non_lue'])
        self.assertIn('non lu à la source', A.lignes_citations(r)[0])

    def test_texte_cite_lu_ensuite_une_seule_fois(self):
        appels = []

        def lire(refs):
            appels.append([x['cle'] for x in refs])
            return [ARTICLE]
        ia = IA([[avis('appuie')]])
        r = T.rediger(ia, DEMANDE, PIECES, methode='directe', textes=[], lire_textes=lire)
        self.assertEqual((appels, r['citations'][0]['etat']), ([['art:Code de commerce:L441-10']], 'verifiee'))
        self.assertNotIn('article', [x[0] for x in r['a_verifier']])
        appels.clear()
        T.rediger(IA(), DEMANDE, PIECES, methode='directe', textes=[], lire_textes=lambda refs: appels.append(1) or [])
        self.assertEqual(appels, [1])

    def test_sans_textes_rien_ne_change(self):
        ia = IA()
        r = T.rediger(ia, DEMANDE, PIECES, methode='directe')
        self.assertEqual((ia.combien('citations'), 'citations' in r), (0, False))

    def test_texte_trop_long_jamais_coupe(self):
        long_ = {**ARTICLE, 'texte': ARTICLE['texte'] + ' x' * Q.TAILLE_TEXTE}
        ia = IA([[avis('appuie')]])
        self.assertEqual((rendre(ia, (long_,))['citations'][0]['etat'], ia.combien('citations')), ('a_verifier', 0))


class Lecture(unittest.TestCase):
    """La lecture des textes cités ne part que si la recherche est permise ; une panne laisse la référence « non lue »."""
    REFS = [{'cle': 'art:Code de commerce:L441-10', 'type': 'article', 'code': 'Code de commerce', 'numero': 'L441-10'}, {'cle': 'rg:22/1', 'type': 'decision', 'code': '', 'numero': '22/1'}]

    def test_formulaire_et_panne(self):
        desk = SimpleNamespace(audit=lambda *a: None)
        vus = []

        def preparer(*a, formulaire=None, **k):
            vus.append(formulaire)
            return {'sources': [{'titre': 'T', 'reference': 'R', 'version': '', 'texte': 'x', 'url': '', 'lu_en_entier': True, 'version_verifiee': True, 'sorte': 'article', 'message': ''}]}
        with patch('agent.recherche134.preparer', preparer):
            self.assertEqual([d['id'] for d in A.textes_cites(desk, None, 'q', self.REFS, PIECES, {'id': 'D'}, 2)], ['D3'])
            self.assertEqual(A.textes_cites(desk, None, 'q', self.REFS[1:], PIECES, {'id': 'D'}, 0), [])      # un numéro de rôle ne sort jamais
        self.assertEqual((vus[0]['textes'], vus[0]['decisions'], vus[0]['questions'], len(vus)), ([{'code': 'Code de commerce', 'article': 'L441-10', 'date': 'contrat'}], [], [], 1))
        for erreur, remonte in ((ValueError('x'), False), (Stop('source_indisponible'), False), (Stop('preparation_suspendue'), True)):
            with patch('agent.recherche134.preparer', side_effect=erreur):
                if remonte:
                    with self.assertRaises(Stop):
                        A.textes_cites(desk, None, 'q', self.REFS, PIECES, {'id': 'D'}, 0)
                else:
                    self.assertEqual(A.textes_cites(desk, None, 'q', self.REFS, PIECES, {'id': 'D'}, 0), [])


def objection(**k):
    return {'objection': 'Le meuble est arrivé en retard.', 'appui': 'Le meuble est arrivé avec dix jours de retard.', 'deja_traitee': False, 'force': 'forte', 'reponse': 'Tamaris l’a gardé.', **k}


class Contradicteur(unittest.TestCase):
    def test_objection_a_l_avocat_jamais_dans_le_texte(self):
        r = rendre(IA([[avis('appuie')]], objections=[objection()], nuisibles=[{'passage': 'Vous devez 9 000 €.', 'raison': 'Aveu.'}]), reflechir=lambda s, u: 'Lecture.', contredire=True)
        self.assertEqual(r['texte'], PROJET)
        opposees, nuisibles = A.lignes_contradicteur(r)
        self.assertIn('dix jours de retard', opposees[0])
        self.assertIn('Vous devez', nuisibles[0])

    def test_tri(self):
        reference, texte = ' %s ' % T._simple(PIECES[1]['texte']), ' %s ' % T._simple(PROJET)
        def lire(*o, n=()):
            return X.lire({'objections': list(o), 'nuisibles': list(n)}, texte, reference, T._fondee)
        self.assertEqual(lire(objection(deja_traitee=True), objection(force='faible'), objection(appui='Le meuble est cassé depuis la livraison du matin.'))['objections'], [])
        self.assertEqual(len(lire(objection(), objection(objection='La même chose dite autrement.'))['objections']), 1)
        self.assertEqual([x['force'] for x in lire(objection(force='moyenne'), objection(appui='Nous invoquons l’article 1231-5 du code civil.'))['objections']], ['forte', 'moyenne'])
        self.assertEqual(lire(n=[{'passage': 'une phrase que le projet ne contient pas', 'raison': 'x'}])['nuisibles'], [])

    def test_lecture_vide_ou_non_demandee(self):
        ia = IA([[avis('appuie')]])
        self.assertIsNone(rendre(ia, reflechir=lambda s, u: '', contredire=True)['contradicteur'])
        self.assertEqual(ia.combien('objections'), 0)
        self.assertNotIn('contradicteur', rendre(IA([[avis('appuie')]]), contredire=False))
        self.assertEqual(A.lignes_contradicteur({'contradicteur': None}), ([], []))


class Numeros(unittest.TestCase):
    def test_numeros_de_l_inventaire(self):
        sources = [{'id': 's9', 'path': '/D/B.pdf'}, {'id': 's1', 'path': '/D/A.pdf'}, {'id': 'c', 'path': ''}]
        lues = [{'id': 'P1', 'source': 's9'}, {'id': 'P2', 'source': 's1'}, {'id': 'P3', 'source': 'c'}]
        self.assertEqual([p['id'] for p in A.numeroter([dict(p) for p in lues], sources, {'/D/A.pdf': 1, '/D/B.pdf': 2, '/D/C.pdf': 3})], ['P2', 'P1', 'P4'])
        self.assertEqual([p['id'] for p in A.numeroter([dict(p) for p in lues], sources, None)], ['P1', 'P2', 'P3'])

    def test_numeros_internes_absents_de_l_ecrit(self):
        t = 'Selon l’article L. 441-10 (Pièce D1), livré le 7 mai (P2), soit 9 000 € selon P1. Voir (article 1103 du code civil, D2) et (Pièces P1 et P2).'
        self.assertEqual(Q.sans_numeros_internes(t, 'numero'), 'Selon l’article L. 441-10, livré le 7 mai (pièce n° 2), soit 9 000 € selon la pièce n° 1. Voir (article 1103 du code civil) et (Pièce n° 1 et pièce n° 2).')
        self.assertNotRegex(Q.sans_numeros_internes(t, 'retirer'), r'\([Pp]i|\bP\d|\bD\d')
        self.assertIn('(P2)', Q.sans_numeros_internes(t))

    def test_ecrits_destines_a_un_tiers(self):
        from agent.producteurs134 import ANALYSE, POSTURE
        self.assertTrue(R.pour_un_tiers('Rédige le projet' + POSTURE))
        self.assertFalse(R.pour_un_tiers(ANALYSE % ('', 'x')))



class ClausesEtConsignes(unittest.TestCase):
    PIECES = [{'id': 'P1', 'titre': 'P1 Devis.pdf', 'texte': "Conditions : pénalités de retard au taux de trois fois l'intérêt légal, dues par le client."},
              {'id': 'P7', 'titre': 'P7 Courriel du gérant à son avocat.pdf', 'texte': "Courriel confidentiel du 18 décembre 2026, le gérant à son avocat. « Entre nous, le retard vient de notre atelier. Je peux descendre à 14 000 €, mais ne le dites pas. Avant toute assignation, appelez-moi. Il fait beau. »"}]

    def test_clause_detournee_corrigee_et_clause_juste_silencieuse(self):
        from agent import approfondi133 as A, controles134 as C
        fausse = 'Sur la livraison, le devis prévoit des « pénalités de retard au taux de trois fois l’intérêt légal ».'
        juste = 'Le client doit des « pénalités de retard au taux de trois fois l’intérêt légal ».'
        texte = fausse + '\n' + juste + '\nIl écrit « bonjour à tous les amis ».'
        self.assertEqual([p for p, _ in Q.clauses(texte, self.PIECES)], [fausse, juste])
        reponse = {'citations': [{'numero': 1, 'avis': 'dit_autre_chose', 'extrait': 'pénalités de retard au taux de trois fois', 'correction': 'Le devis ne prévoit rien pour un retard de livraison.'},
                                 {'numero': 2, 'avis': 'appuie', 'extrait': 'dues par le client', 'correction': ''}]}
        v = Q.controler(texte, [], lambda *_: reponse, '', lambda x: x, lambda e, t: True, pieces=self.PIECES)
        self.assertEqual([(x['etat'], x['piece']) for x in v], [('contraire', True), ('verifiee', True)])
        self.assertEqual(Q.reprises(v), [{'geste': 'remplacer', 'passage': fausse, 'texte': 'Le devis ne prévoit rien pour un retard de livraison.'}])
        self.assertEqual(len(A.lignes_citations({'citations': v + [{**v[1], 'etat': 'a_verifier'}]})), 1)      # une clause non tranchée n'est pas un texte de droit « à vérifier »

    def test_une_demande_ne_se_vide_pas(self):
        """Un contrôle ne remplace pas une ligne de demande par un commentaire sur la pièce, et n'en retire pas une somme."""
        demande = '- facture n° 12 du 8 juin 2026 : 3 540,00 € − 1 500,00 € = 2 040,00 € ;'
        for correction in ('Par virement, la société a versé 1 500,00 € ; le relevé fourni ne mentionne ni le montant, ni un reste dû.', '- facture n° 12 : 1 500,00 € versés.'):
            self.assertEqual(Q.reprises([{'phrase': demande, 'correction': correction}]), [], correction)
        juste = '- facture n° 12 du 8 juin 2026 : 3 540,00 € − 1 400,00 € = 2 140,00 € ;'
        self.assertEqual(len(Q.reprises([{'phrase': demande, 'correction': juste}])), 1)
        self.assertEqual(len(Q.reprises([{'phrase': 'Le devis prévoit 40 € par jour.', 'correction': 'Le devis ne prévoit rien.'}])), 1)

    def test_nos_numeros_ne_sont_pas_des_articles(self):
        lus = [{'id': 'D1', 'titre': 'Article L1232-2 du code du travail', 'reference': 'Article L1232-2 du code du travail', 'texte': 'Cinq jours ouvrables après la présentation de la lettre.'}]
        v = Q.controler('Le délai est de cinq jours ouvrables (Art. L1232-2, D1).', lus, lambda *_: {'citations': [{'numero': 1, 'avis': 'appuie', 'extrait': 'Cinq jours ouvrables après la présentation', 'correction': ''}]},
                        '', lambda x: x, lambda e, t: True)
        self.assertEqual([(x['reference'], x['etat']) for x in v], [('Art. L1232-2', 'verifiee')])      # « D1 » était pris pour un article non lu
        self.assertEqual(Q.sans_numeros_internes('Selon l’article L. 1235-3 du Code du travail (pièce n° 4), trois mois.'), 'Selon l’article L. 1235-3 du Code du travail, trois mois.')
        self.assertIn('(pièce n° 1)', Q.sans_numeros_internes('L’article 9 du bail (pièce n° 1) le dit.'))
        self.assertEqual(T._propre('3 $\\times$ 2 100,00 €'), '3 × 2 100,00 €')
        self.assertEqual(T._objet('{"texte": "3 $\\times$ 2 100,00 €"}'), {'texte': '3 × 2 100,00 €'})

    def test_consignes_mot_pour_mot(self):
        from agent import controles134 as C
        dites = C.consignes(self.PIECES)
        self.assertEqual({t for _, t in dites}, {'P7 Courriel du gérant à son avocat.pdf'})
        for attendu in ('14 000 €, mais ne le dites pas', 'Avant toute assignation, appelez-moi', 'Entre nous'):
            self.assertTrue(any(attendu in p for p, _ in dites), attendu)
        self.assertFalse(any('beau' in p or 'Courriel' in p or '«' in p for p, _ in dites))

    def test_defauts_vus_dans_un_dossier(self):
        from agent import contre134 as K, producteurs134 as P
        from agent.references56108 import extraire
        self.assertEqual(extraire('Publication au BODACC le 10/12/2026. À NICE, le 3 mai 2026.'), [])      # ni « CC » ni « CE »
        self.assertEqual(len(extraire('CC 10 décembre 2026')), 1)
        self.assertEqual(P.sans_marques('Bonjour. Les intérêts ne sont pas chiffrés (à vérifier).\nFin.'), ('Bonjour. Les intérêts ne sont pas chiffrés.\nFin.', ['Les intérêts ne sont pas chiffrés']))
        r = Q.reprises([{'phrase': '* **Indemnité** : due (art. L. 441-10).', 'correction': 'Indemnité** : non due.'}])
        self.assertEqual(r[0]['texte'], '* Indemnité : non due.')
        lire = lambda autre: K.lire_ecarts({'ecarts': [{'passage': 'Le délai expire le 10 février.', 'autre_lecture': autre, 'piece': '', 'raison': 'indecis', 'correction': ''}]},   # noqa: E731
                                           'Le délai expire le 10 février.', '', lambda a, b: a in b)
        self.assertEqual(lire('Le second regard ne mentionne pas ce délai mais ne contredit pas le projet.'), [])
        self.assertEqual(len(lire('Le délai expire le 12 février.')), 1)


if __name__ == '__main__':
    unittest.main()

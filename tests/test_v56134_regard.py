"""5.6.134 (J134-18 et 19) : échéances, sommes, confidences et second regard. IA simulée, cas fictifs."""
import json
import unittest

from agent import approfondi133 as A, contre134 as K, controles134 as R, travail133 as T, verifs134 as V
from agent.navigation133 import tr


class Echeances(unittest.TestCase):
    def test_jour_ferme_et_report(self):
        self.assertEqual(V.jours_fermes('Le délai expire le 10 janvier 2027.')[0], ('10 janvier 2027', 'dimanche ; premier jour ouvrable suivant : lundi 11 janvier 2027'))
        faux = V.jours_fermes('Le délai expire le dimanche 10 janvier 2027, reporté au premier jour ouvrable, soit le mardi 12 janvier 2027.')
        self.assertIn('et non mardi 12 janvier 2027', faux[0][1])
        self.assertIn('Noël', V.jours_fermes('Recours au plus tard le 25 décembre 2026.')[0][1])
        for juste in ('Le délai expire le dimanche 10 janvier 2027, reporté au lundi 11 janvier 2027.', 'Le délai expire le 11 janvier 2027.', 'Il est né le 10 janvier 1988.',
                      'La lettre du 10 janvier 2027 est arrivée.', 'Date limite : 10 janvier 2027. C’est un dimanche : le terme est à vérifier.'):
            self.assertEqual(V.jours_fermes(juste), [], juste)

    def test_fin_de_delai_recomptee(self):
        for faux, juste in (('Le contrat a pris effet le 1er avril 2023 pour une durée de 60 mois, jusqu’au 31 mars 2029.', '1er avril 2028'),
                            ('Le délai de deux ans à compter du 20 juin 2025 expire le 3 septembre 2027.', '20 juin 2027'),
                            ('Le terme est le 24 mars 2027, deux ans après le 20 mars 2025.', '20 mars 2027')):
            self.assertIn(juste, V.delais_faux(faux)[0][1], faux)
        for juste in ('Le bail de neuf ans commencé le 1er mars 2018 prend fin le 28 février 2027.', 'Un délai de deux mois à compter du 9 novembre 2026 expire le 11 janvier 2027.',
                      'Un préavis de trois mois avant le 31 mars 2027 doit partir le 31 décembre 2026 au plus tard.', 'Contrat de trois ans signé le 1er avril 2023 ; facture du 5 mai 2024.',
                      'Le délai de deux ans à compter du 20 juin 2025 expire le 20 juin 2027.'):
            self.assertEqual(V.delais_faux(juste), [], juste)


class Sommes(unittest.TestCase):
    def test_liste(self):
        liste = '- Voiture : 6 200 €\n- Toit : 7 450 €\n- Divers : 2 180 €\n- **Total : %s €**'
        self.assertEqual(V.totaux_listes(liste % '16 830')[0][0], '16 830')
        self.assertEqual(V.totaux_listes(liste % '15 830'), [])
        self.assertEqual(V.totaux_listes((liste % '11 450').replace('Divers', 'Acompte versé')), [])      # une déduction n'est pas une addition

    def test_deux_valeurs(self):
        self.assertEqual(V.totaux_doubles('Total des pénalités dues : 648 €\n\nTotal des pénalités dues = 576 €'), [('Total des pénalités dues', '648 € puis 576 €')])
        self.assertEqual(V.totaux_doubles('Total des pénalités dues : 576 €\nTotal des frais engagés : 648 €'), [])

    def test_somme_posee_sans_piece(self):
        calculs = ['Total : 1 200 + 3 500 = 4 700', 'Dix pour cent : 4 700 × 10 % = 470']
        self.assertEqual([x[0] for x in V.operandes_inconnus(calculs, 'Facture de 1 200 €.')], ['3 500'])
        self.assertIn(('montant', '3 500 €'), [x[:2] for x in T.verifier('Il doit 1 200 € et 3 500 €, soit 4 700 €.', 'Facture de 1 200 €.', calculs)])
        self.assertEqual(T.verifier('Il doit 1 200 € et 3 500 €, soit 4 700 €.', 'Factures de 1 200 € et 3 500 €.', calculs), [])

    def test_calcul_juste_ecrit_dans_le_texte(self):
        pieces = 'Nettoyage : 7 200 €. Part du locataire : 18 %.'
        self.assertEqual(T.verifier('| Nettoyage | 7 200,00 € | 1 296,00 € (7 200,00 € × 18 %) |', pieces), [])
        self.assertEqual(T.verifier('Il doit 7 200 € × 18 % = 1 296 €.', pieces), [])
        self.assertIn(('montant', '1 396 €'), T.verifier('Il doit 1 396 € (7 200 € × 18 %).', pieces))
        self.assertIn('8 200 €', [x[1] for x in T.verifier('Il doit 8 200 € × 18 % = 1 476 €.', pieces)])      # base prise nulle part


NOTE = {'id': 'P1', 'titre': 'Courriel de Mme Aubrac à son avocat', 'texte': 'Je peux descendre à 6 400 €, mais ne le dites pas. Mon atelier ferme le 3 mars 2027 et je suis à bout.'}
LETTRE = {'id': 'P2', 'titre': 'Lettre de la société Tamaris', 'texte': 'Nous réclamons 9 000 € pour la facture du 5 mai 2026.'}
DEMANDE = 'Rédige la réponse à la société Tamaris.'


class Confidences(unittest.TestCase):
    def test_note_du_client_a_son_avocat(self):
        self.assertEqual([p['id'] for p in R.pieces_internes([NOTE, LETTRE])], ['P1'])
        vus = [(s, a) for s, a, _ in R.relire('Ma cliente propose 6 400 € avant le 3 mars 2027, et conteste 9 000 €.', [NOTE, LETTRE], DEMANDE)]
        self.assertIn(('confidence', '6 400 €'), vus)
        self.assertIn(('confidence', '3 mars 2027'), vus)
        self.assertNotIn(('confidence', '9 000 €'), vus)

    def test_note_a_part_demandee(self):
        texte = 'Madame,\n\nMa cliente conteste la somme.\n\n**Points à vérifier par l’avocat**\n- Elle descendrait à 6 400 €.'
        self.assertNotIn('6 400', V.partie_externe(texte))
        self.assertEqual([x for x in R.relire(texte, [NOTE, LETTRE], DEMANDE + ' Dis-moi à part ce que je dois vérifier.') if x[0] in ('confidence', 'note')], [])
        self.assertIn('note', [x[0] for x in R.relire(texte, [NOTE, LETTRE], DEMANDE)])


PROJET = 'Madame, le délai de deux mois court depuis la livraison du 5 mai 2026. Ma cliente est à bout et ferme son atelier.'


class IA:
    def __init__(self, ecarts=(), confidences=(), retouches=()):
        self.ecarts, self.confidences, self.retouches, self.vus = list(ecarts), list(confidences), list(retouches), []

    def __call__(self, systeme, demande, schema):
        champs = set((schema or {}).get('properties', {}))
        nom = next((x for x in ('ecarts', 'confidences', 'retouches', 'exigences', 'points') if x in champs), 'texte')
        self.vus.append(nom)
        if nom in ('ecarts', 'confidences', 'retouches'):
            return json.dumps({nom: getattr(self, nom)})
        return json.dumps({'calculs': [], 'exigences': [{'point': 'Répondre', 'appui': ''}]} if nom == 'exigences' else {'points': [{'numero': i, 'etat': 'present', 'preuve': '', 'correction': ''} for i in range(1, 9)]}) if schema else PROJET


ECART = {'passage': 'le délai de deux mois court depuis la livraison du 5 mai 2026', 'autre_lecture': 'Le délai court depuis la facture.', 'piece': 'pour la facture du 5 mai 2026',
         'raison': 'second_regard', 'correction': 'Le délai de deux mois court depuis la facture du 5 mai 2026.'}


class SecondRegard(unittest.TestCase):
    def rendre(self, ia, regard='QUESTION : le départ ?'):
        demandes = []
        r = T.rediger(ia, DEMANDE, [NOTE, LETTRE], methode='reflexion', reflechir=lambda s, u: demandes.append(u) or regard)
        self.demandes = demandes
        return r

    def test_projet_jamais_montre_au_second_regard(self):
        self.rendre(IA())
        self.assertNotIn(PROJET, self.demandes[0])

    def test_ecart_corrige_et_toujours_dit(self):
        r = self.rendre(IA([ECART], retouches=[{'geste': 'remplacer', 'passage': 'Madame, le délai de deux mois court depuis la livraison du 5 mai 2026.', 'texte': 'Madame, le délai de deux mois court depuis la facture du 5 mai 2026.'}]))
        self.assertIn('depuis la facture', r['texte'])
        self.assertTrue(r['divergences'][0]['corrige'])
        self.assertIn('anomalies', r['statut']['motifs'])      # une divergence, même corrigée, n'est jamais dite « contrôlée »
        self.assertTrue(A.points_a_verifier(r)[0].startswith(tr(A.DIVERGENCES['corrige'])[:20]))

    def test_ecart_sans_piece_a_trancher(self):
        r = self.rendre(IA([{**ECART, 'piece': 'une phrase qui ne se trouve dans aucune pièce du dossier'}]))
        self.assertEqual((r['divergences'][0]['raison'], r['texte'], r['divergences'][0]['corrige']), ('indecis', PROJET, False))

    def test_passage_invente_ecarte(self):
        self.assertEqual(self.rendre(IA([{**ECART, 'passage': 'une phrase absente du projet rendu par cette IA'}]))['divergences'], [])

    def test_confidence_retiree(self):
        phrase = 'Ma cliente est à bout et ferme son atelier.'
        ia = IA(confidences=[{'passage': phrase, 'note': 'Mon atelier ferme le 3 mars 2027 et je suis à bout', 'permis': False}], retouches=[{'geste': 'remplacer', 'passage': phrase, 'texte': ''}])
        r = self.rendre(ia)
        self.assertNotIn('à bout', r['texte'])
        self.assertNotIn('confie', [x[0] for x in r['constats']])

    def test_confidence_gardee_dite(self):
        phrase = 'Ma cliente est à bout et ferme son atelier.'
        r = self.rendre(IA(confidences=[{'passage': phrase, 'note': 'Mon atelier ferme le 3 mars 2027 et je suis à bout', 'permis': False}]))
        self.assertIn(('confie', phrase, ''), r['constats'])
        self.assertIn('confidence', ' '.join(A.points_a_verifier(r)[:2]))

    def test_phrase_ordinaire_ne_disparait_pas(self):
        retrait = json.dumps({'retouches': [{'geste': 'remplacer', 'passage': 'Madame, le délai de deux mois court', 'texte': ''}]})
        self.assertEqual(T.retoucher(PROJET, retrait)[1], 0)

    def test_alerte_pour_l_avocat_seul(self):
        ia = IA()
        r = T.rediger(lambda s, d, f: ia(s, d, f) if f else 'Remise au plus tard le 15 mai 2027.', 'Fais le point ; remise le 15 mai 2027.', [LETTRE], methode='reflexion')
        self.assertEqual(([x[0] for x in r['constats']], 'retouches' in ia.vus), (['ferme'], False))      # le programme signale ; l'IA ne déplace pas la date

    def test_regard_vide(self):
        r = self.rendre(IA([ECART]), regard='')
        self.assertEqual((r['divergences'], r['texte']), ([], PROJET))
        self.assertIn('regard_absent', r['statut']['motifs'])

    def test_listes_fermees(self):
        for s in ('ferme', 'report', 'delai', 'liste', 'double', 'confidence', 'confie'):
            self.assertIn(s, A.CONSTATS)
        self.assertEqual(K.lire_ecarts({'ecarts': ['x', {'passage': 'a'}]}, 'a', 'a', lambda a, b: True), [])


class ToutesLesPieces(unittest.TestCase):
    def test_piece_sans_mot_commun_lue_quand_meme(self):
        import tempfile
        from agent.index import DocumentIndex
        d = self.enterContext(tempfile.TemporaryDirectory(ignore_cleanup_errors=True))
        idx = DocumentIndex(d)
        self.addCleanup(idx.db.close)
        for nom, texte in (('Contestation.pdf', 'Lettre : nous contestons la livraison des postes.'), ('Facture.pdf', 'Total TTC : 12 000,00 €. Échéance à trente jours.'), ('Retirée.pdf', 'Brouillon sans intérêt.')):
            idx.put_source('DEMO', '/D/' + nom, texte, 'e1')
        idx.db.commit()

        def lues(**cfg):
            return [s['path'].rsplit('/', 1)[-1] for s in idx.fast_sources({'id': 'DEMO'}, ['réponse à la contestation de livraison'], {'max_documents_per_mail': 30, **cfg})[0]]
        self.assertEqual(lues(), ['Contestation.pdf'])
        self.assertEqual(lues(toutes134=True, ecartees134={'/D/Retirée.pdf'}), ['Contestation.pdf', 'Facture.pdf'])      # la plus utile d'abord ; une pièce retirée ne revient pas
        self.assertEqual(lues(toutes134=True, max_documents_per_mail=1), ['Contestation.pdf'])

    def test_piece_non_lue_nommee(self):
        import sqlite3
        from types import SimpleNamespace
        from unittest.mock import patch
        from agent import approfondi133 as Ap
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        db.execute('CREATE TABLE docs(matter,path,etag,modified,text,error)')
        db.executemany("INSERT INTO docs VALUES('D',?,'','','texte','')", [('/D/A.pdf',), ('/D/B.pdf',), ('/D/R.pdf',)])
        sources = [{'id': 's1', 'path': '/D/A.pdf'}]
        with patch('agent.recherche5695.pieces_ecartees', lambda d, m: {'/D/R.pdf'}), patch('agent.recherche5695.dossiers_masques', lambda *a: set()):
            f = lambda lues: Ap.non_lues(None, SimpleNamespace(db=db), {'id': 'D'}, sources, lues)
            self.assertEqual(f([{'source': 's1'}]), ['Pièces du dossier non lues pour ce travail : B.pdf.'])
            self.assertEqual(f([{'source': 'courriel'}]), [])


if __name__ == '__main__':
    unittest.main()

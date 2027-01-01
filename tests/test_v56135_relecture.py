"""5.6.135 : la relecture contradictoire avant remise. IA simulée, cas fictifs."""
import json
import unittest
from unittest.mock import patch

from agent import controles134 as R, relecture135 as Z, travail133 as T

PIECES = [{'id': 'P1', 'titre': 'Projet de bail', 'texte': 'Logement meublé, résidence principale de la locataire. Loyer de 690 euros. Dépôt de garantie de trois mois de loyer.'},
          {'id': 'P2', 'titre': 'Courriel du client', 'texte': 'Je veux un contrat de trois ans. Entre nous, je peux aller jusqu’à 84 000 euros par an, ne le leur dites pas.'}]
ARTICLE = 'Lorsqu’un dépôt de garantie est prévu par le contrat de location, le montant du dépôt de garantie exigible par le bailleur est limité à deux mois de loyer en principal.'
LUS = {'25-6, Loi n° 89-462 du 6 juillet 1989': ARTICLE}
PROJET = 'Madame,\n\nLe dépôt de garantie reste fixé à trois mois de loyer, soit 2 070 euros.\n\nCordialement.'
LIGNE = 'REGLE | Le dépôt de garantie reste fixé à trois mois de loyer | Le dépôt dépasse le plafond d’un bail meublé | Dépôt de garantie de trois mois de loyer | loi du 6 juillet 1989 | le dépôt ne peut dépasser un plafond de loyer'
TRI = '1 | le montant du dépôt de garantie exigible par le bailleur est limité à deux mois de loyer en principal | 25-6, Loi n° 89-462 du 6 juillet 1989 | Loyer de 690 euros | CONTRAIRE | Limiter le dépôt à deux mois de loyer, soit 1 380 euros.'
CORPUS = ' %s ' % T._simple(' '.join(p['texte'] for p in PIECES))


def lire(ligne):
    return Z.lire(ligne, ' %s ' % T._simple(PROJET), CORPUS, T._fondee)


def trier(ligne, tri, lus=LUS):
    return Z.lire_tri(tri, lire(ligne), lus, CORPUS, T._simple, T._fondee)


class Tri(unittest.TestCase):
    def test_critique_etablie_par_l_article_recopie(self):
        o, = trier(LIGNE, TRI)
        self.assertEqual((o['sorte'], o['reference'], o['correction']), ('REGLE', '25-6, Loi n° 89-462 du 6 juillet 1989', 'Limiter le dépôt à deux mois de loyer, soit 1 380 euros.'))

    def test_critiques_non_etablies(self):
        for tri in (TRI.replace('CONTRAIRE', 'CONFORME'), TRI.replace('le montant du dépôt de garantie exigible par le bailleur est limité à deux mois de loyer en principal', 'le bailleur ne peut demander plus d’un mois de loyer hors charges au locataire'), TRI.replace('Limiter le dépôt à deux mois de loyer, soit 1 380 euros.', 'aucune'),
                    '1 | RETENUE', '', '7' + TRI[1:]):
            self.assertEqual(trier(LIGNE, tri), [], tri)
        self.assertEqual(trier(LIGNE, TRI, {}), [])      # aucun article lu : aucune règle de droit admise

    def test_consigne_du_client_et_note_interne(self):
        client = 'CLIENT | dix ans | Le client veut trois ans et non dix | Je veux un contrat de trois ans | aucun | aucun'
        self.assertEqual(len(trier(client, '1 | aucun | aucun | Je veux un contrat de trois ans | CONTRAIRE | Ramener la durée à trois ans.')), 1)
        faux = client.replace('Je veux un contrat de trois ans', 'Je veux un contrat de cinq ans ferme')
        self.assertEqual(trier(faux, '1 | aucun | aucun | le client veut cinq ans ferme | CONTRAIRE | Ramener la durée à cinq ans.'), [])
        note = 'INTERNE | %s | Cette note doit rester au cabinet | aucun | aucun | aucun'
        for passage, n in (('Le dépôt de garantie reste fixé à trois mois', 1), ('fiche de rendez-vous du 17 décembre', 0)):
            self.assertEqual(len(trier(note % passage, '1 | aucun | aucun | aucun | CONTRAIRE | Retirer cette pièce du bordereau.')), n)

    def test_lecture_bornee(self):
        self.assertEqual(lire('RIEN\nREGLE | aucun | aucun | aucun'), [])
        self.assertEqual(len(lire('\n'.join(LIGNE.replace('dépasse', 'dépasse %d fois' % i) for i in range(9)))), Z.MAX)
        self.assertEqual(len(lire(LIGNE + '\n' + LIGNE)), 1)


class Confidences(unittest.TestCase):
    def test_rien_de_reserve_ne_part_au_redacteur(self):
        visibles = PIECES[0]['texte']
        client = {'sorte': 'CLIENT', 'probleme': 'Le client veut trois ans', 'correction': 'Ramener à trois ans, sans dépasser 84 000 euros.'}
        self.assertFalse(Z.transmissible(client, visibles, LUS, False))
        self.assertTrue(Z.transmissible(client, visibles, LUS, True))
        droit = {'sorte': 'REGLE', 'probleme': 'Le plafond est dépassé', 'correction': 'Écrire le plafond légal.', 'articles': list(LUS)}
        self.assertTrue(Z.transmissible(droit, visibles, LUS, False))
        self.assertFalse(Z.transmissible({**droit, 'correction': 'Écrire 84 000 euros.'}, visibles, LUS, False))


class Chaine(unittest.TestCase):
    def rendre(self, retouche, tri=TRI, **k):
        vus = []

        def ia(systeme, demande, schema):
            vus.append(demande)
            champs = (schema or {}).get('properties', {})
            if 'retouches' in champs:
                return json.dumps({'retouches': [retouche] if retouche and 'Erreur établie à la relecture' in demande else []})
            if 'exigences' in champs:
                return json.dumps({'calculs': [], 'exigences': [{'point': 'Dépôt de garantie', 'appui': 'P1'}]})
            if 'points' in champs:
                return json.dumps({'points': [{'numero': 1, 'etat': 'present', 'preuve': 'Dépôt de garantie de trois mois de loyer', 'correction': ''}]})
            if champs:
                return '{}'
            return LIGNE if 'Ne réponds jamais que le document est bon' in demande else tri if 'Ne juge pas le relecteur' in demande else PROJET
        r = T.rediger(ia, 'Relis ce bail et écris à la locataire.', PIECES[:1], methode='directe', reflechir=lambda s, u: '', contredire=True, opposer=lambda critiques: LUS, **k)
        return r, vus

    def test_erreur_corrigee_et_dite(self):
        r, _ = self.rendre({'geste': 'remplacer', 'passage': 'Le dépôt de garantie reste fixé à trois mois de loyer, soit 2 070 euros.', 'texte': 'Le dépôt de garantie est ramené à deux mois de loyer, soit 1 380 euros.'})
        self.assertIn('1 380 euros', r['texte'])
        self.assertTrue(r['relecture'][0]['corrigee'])
        self.assertNotIn('relecture', r['statut']['motifs'])
        self.assertTrue(Z.lignes(r['relecture'])[0].startswith('Corrigé à la relecture'))
        self.assertNotIn('contradicteur', r)      # elle prend sa place : aucun appel de plus

    def test_erreur_non_corrigee_montree_en_tete(self):
        r, _ = self.rendre(None)
        self.assertEqual(r['texte'], PROJET)
        self.assertIn('relecture', r['statut']['motifs'])
        self.assertIn('1 380 euros', Z.lignes(r['relecture'])[0])
        self.assertIn('25-6', Z.lignes(r['relecture'])[0])

    def test_rien_d_etabli_rien_de_change(self):
        r, vus = self.rendre(None, tri='')
        self.assertEqual((r['texte'], r['relecture'], Z.lignes(r['relecture'])), (PROJET, [], []))
        self.assertFalse([x for x in vus if 'Erreur établie à la relecture' in x])
        self.assertNotIn('relecture', R.statut({'texte': 'x', 'relecture': []})['motifs'])


class DateCalculee(unittest.TestCase):
    def test_date_absente_du_dossier_jamais_transmise(self):
        connu = 'Bail du 1er mars 2018, congé pour le 31/08/2027.'
        for correction, neuve in (('Donner congé au plus tard le 1er mars 2027.', True), ('Écrire « 1er mars 2018 ».', False), ('Viser le 31 août 2027.', False), ('Retirer la clause.', False)):
            self.assertEqual(Z.date_neuve({'correction': correction}, connu), neuve, correction)

    def test_date_dite_a_recalculer(self):
        o = {'probleme': 'Le délai est faux', 'correction': 'Écrire le 1er mars 2027.', 'date_neuve': True}
        self.assertIn('refaites le calcul', Z.lignes([o])[0])


class Articles(unittest.TestCase):
    def test_sans_copie_officielle_rien_n_est_lu(self):
        with patch('agent.legi56126.etat', return_value={'articles': 0}):
            self.assertEqual(Z.articles({}, 'demande', lire(LIGNE)), {})

    def test_mots_de_la_demande_et_code_non_nomme(self):
        demandes = []
        a = {'num': '25-6', 'code': 'Loi', 'texte': ARTICLE}

        def chercher(config, q, jour, n):
            demandes.append(q)
            return [a]

        def candidats(config, questions, jour, par):
            demandes.append(questions[0][0])
            return [{'tous': [1]}], {1: a}
        o = lire(LIGNE)
        with patch('agent.legi56126.etat', return_value={'articles': 9}), patch('agent.droit135.chercher', chercher), patch('agent.questions135.candidats', candidats):
            self.assertEqual(Z.articles({}, 'Relis le bail meublé.', o), {'25-6, Loi': ARTICLE})
        self.assertTrue(demandes[0].startswith('Relis le bail meublé.'))
        self.assertEqual(demandes[1:], ['loi du 6 juillet 1989', ''])
        self.assertEqual(o[0]['articles'], ['25-6, Loi'])


if __name__ == '__main__':
    unittest.main()

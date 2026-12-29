"""5.6.134 (J134-20) : corrections contradictoires, retouche qui abîme, contrôle d'une version dépassée. IA simulée, cas fictifs."""
import json
import unittest

from agent import approfondi133 as A, controles134 as R, travail133 as T

PIECES = [{'id': 'P1', 'titre': 'Contrat', 'texte': 'Le contrat prend effet le 1er mars 2026. Le loyer est de 1 200 €. Le préavis est de trois mois. La caution est M. Louvet.'}]
CONSIGNE = 'Fais le point sur le contrat.'
PROJET = 'Le contrat prend effet le 1er avril 2026.\n\nLe loyer est de 1 200 €.\n\nLe préavis est de deux mois.\n\nLa caution est M. Louvet.'
POINTS = ['Date de prise d’effet du contrat', 'Montant du loyer', 'Durée du préavis applicable', 'Identité de la caution']


def remplacer(passage, texte):
    return {'geste': 'remplacer', 'passage': passage, 'texte': texte}


class IA:
    """``etats(texte)`` : verdict de chaque point selon le texte vraiment contrôlé. ``retouches`` : une réponse par reprise."""
    def __init__(self, etats, *retouches, ecarts=()):
        self.etats, self.retouches, self.ecarts, self.controles, self.reprises = etats, list(retouches), list(ecarts), [], []

    def __call__(self, systeme, demande, schema):
        champs = set((schema or {}).get('properties', {}))
        if 'retouches' in champs:
            self.reprises.append(demande)
            return json.dumps({'retouches': self.retouches.pop(0) if self.retouches else []})
        if 'ecarts' in champs:
            return json.dumps({'ecarts': self.ecarts})
        if 'points' in champs:
            texte = demande.rsplit('<<<', 1)[1].split('>>>', 1)[0].strip()
            self.controles.append(texte)
            return json.dumps({'points': [{'numero': i, 'etat': e, 'preuve': PIECES[0]['texte'], 'correction': '' if e == 'present' else 'Relire ce point.'} for i, e in enumerate(self.etats(texte), 1)]})
        if schema:
            return json.dumps({'calculs': [], 'exigences': [{'point': p, 'appui': ''} for p in POINTS]})
        return PROJET


def juste(texte):
    return ['present' if x in texte else 'faux' for x in ('1er mars 2026', '1 200 €', 'trois mois', 'M. Louvet')]


def rendre(ia, regard=None):
    return T.rediger(ia, CONSIGNE, PIECES, methode='reflexion', reflechir=(lambda s, u: regard) if regard is not None else None)


class Contradictions(unittest.TestCase):
    def test_deux_corrections_du_meme_passage(self):
        p = 'Le préavis est de deux mois.'
        ia = IA(juste, [remplacer(p, 'Le préavis est de trois mois.'), remplacer(p, 'Le préavis est de six mois.'), remplacer('Le contrat prend effet le 1er avril 2026.', 'Le contrat prend effet le 1er mars 2026.')],
                [remplacer(p, 'Le préavis est de trois mois.')])
        r = rendre(ia)
        self.assertIn('six mois', ia.reprises[1])                      # les deux versions sont remises en balance, aucune n'a été posée
        self.assertIn('se contredisent', ia.reprises[1])
        self.assertEqual((r['texte'].count('trois mois'), '1er mars 2026' in r['texte'], r['contradictions'], r['statut']['code']), (1, True, [], 'controle'))

    def test_contradiction_qui_dure_montree(self):
        p = 'Le préavis est de deux mois.'
        double = [remplacer(p, 'Le préavis est de trois mois.'), remplacer(p, 'Le préavis est de six mois.')]
        r = rendre(IA(juste, double, double, double))
        self.assertIn(p, r['texte'])
        self.assertEqual([x['sorte'] for x in r['contradictions']], ['corrections'])
        self.assertIn('contradictions', r['statut']['motifs'])
        dit = ' '.join(A.points_a_verifier(r))
        self.assertTrue('trois mois' in dit and 'six mois' in dit)

    def test_passages_emboites_et_doublon(self):
        a, b = remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.'), remplacer('préavis est de deux mois', 'préavis est de six mois')
        self.assertEqual(len(T.departager(PROJET, {'retouches': [a, b]})[1]), 1)
        self.assertEqual(T.departager(PROJET, {'retouches': [a, dict(a)]}), ([a], []))
        self.assertEqual(T.departager(PROJET, {'retouches': [a, {'geste': 'ajouter_apres', 'passage': a['passage'], 'texte': 'Il court dès la réception.'}]})[1], [])


class NonRegression(unittest.TestCase):
    def test_la_retouche_qui_abime_est_retiree_pas_les_autres(self):
        ia = IA(juste, [remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.'), remplacer('La caution est M. Louvet.', 'La caution est la société bailleresse.')])
        r = rendre(ia)
        self.assertIn('trois mois', r['texte'])
        self.assertIn('M. Louvet', r['texte'])
        self.assertEqual(r['controle'][4][0], 'present')
        self.assertIn(('retrait', 'La caution est M. Louvet.'), [(x['sorte'], x['passage']) for x in r['contradictions']])

    def test_un_gain_du_programme_ne_paie_pas_une_perte(self):
        """La date introuvable disparaît (un signal de moins), mais la même réponse efface la caution : seule la bonne retouche reste."""
        ia = IA(juste, [remplacer('Le contrat prend effet le 1er avril 2026.', 'Le contrat prend effet le 1er mars 2026.'), remplacer('La caution est M. Louvet.', 'La caution est la société bailleresse.')])
        r = rendre(ia)
        self.assertTrue('1er mars 2026' in r['texte'] and 'M. Louvet' in r['texte'])

    def test_anomalie_echangee_contre_une_autre(self):
        ia = IA(juste, [remplacer('Le contrat prend effet le 1er avril 2026.', 'Le contrat prend effet le 1er mai 2026.'), remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.')])
        r = rendre(ia)
        self.assertNotIn('1er mai 2026', r['texte'])
        self.assertIn('trois mois', r['texte'])

    def test_controle_qui_change_d_avis_seul(self):
        """Le point « caution » passe à faux alors qu'aucune retouche n'y touche : le texte corrigé reste, la contradiction est dite."""
        ia = IA(lambda t: juste(t)[:3] + ['faux' if 'trois mois' in t else 'present'], [remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.')])
        r = rendre(ia)
        self.assertIn('trois mois', r['texte'])
        self.assertIn(('controle', POINTS[3]), [(x['sorte'], x['passage']) for x in r['contradictions']])
        self.assertNotEqual(r['statut']['code'], 'controle')


ECART = {'passage': 'Le préavis est de deux mois.', 'autre_lecture': 'Le préavis est de trois mois.', 'piece': 'Le préavis est de trois mois.', 'raison': 'second_regard', 'correction': 'Le préavis est de trois mois.'}


class ControleDuTexteRendu(unittest.TestCase):
    def test_controle_refait_apres_le_second_regard(self):
        vu = lambda t: ['present', 'present', 'present' if 'deux mois' in t else 'incomplet', 'present']      # noqa: E731 - juge trompé : il approuve l'ancien texte
        ia = IA(vu, [], [remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.')], ecarts=[ECART])
        r = rendre(ia, 'QUESTION : le préavis ?')
        self.assertIn('trois mois', r['texte'])
        self.assertEqual(ia.controles[-1], r['texte'])                 # le dernier contrôle porte sur le texte rendu
        self.assertEqual(r['controle'][3][0], 'incomplet')             # et non sur l'avis donné à l'ancienne version
        self.assertTrue(r['divergences'][0]['corrige'])

    def test_second_regard_contredit_par_le_controle(self):
        vu = lambda t: ['present', 'present', 'present' if 'deux mois' in t else 'faux', 'present']      # noqa: E731
        ia = IA(vu, [], [remplacer('Le préavis est de deux mois.', 'Le préavis est de trois mois.')], ecarts=[ECART])
        r = rendre(ia, 'QUESTION : le préavis ?')
        self.assertIn('deux mois', r['texte'])                         # deux contrôles s'opposent : rien n'est changé en silence
        self.assertEqual((r['divergences'][0]['corrige'], r['contradictions'][0]['sorte']), (False, 'retrait'))
        dit = ' '.join(A.points_a_verifier(r)[:2])
        self.assertTrue('deux mois' in dit and 'trois mois' in dit)
        self.assertNotEqual(r['statut']['code'], 'controle')

    def test_statut_refuse_le_controle_d_une_autre_version(self):
        base = {'texte': 'A', 'exigences': [{'point': 'x'}], 'controle': {1: ('present', '')}, 'controle_de': T.empreinte('A')}
        self.assertEqual(R.statut(base)['code'], 'controle')
        s = R.statut({**base, 'texte': 'A modifié'})
        self.assertEqual((s['code'], s['motifs']), ('incomplet', ['controle_perime']))
        self.assertIn('a changé depuis le contrôle', A.phrase_statut(s))


if __name__ == '__main__':
    unittest.main()

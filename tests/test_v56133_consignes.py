"""5.6.133 (COR-01, COR-02) : consignes contraires repérées, question posée, préférence apprise jamais appliquée sans accord."""
import unittest

from agent import consignes133 as C
from agent import qualite56121 as Q


def pref(ident, texte, portee='cabinet', dossier='', modifiable=True):
    return {'id': ident, 'texte': texte, 'portee': portee, 'dossier': dossier, 'portee_libelle': portee, 'version': 2, 'modifiable': modifiable}


class Consignes(unittest.TestCase):
    def test_contraires(self):
        for a, b in (('Toujours citer le numéro de pièce', 'Ne jamais citer le numéro de pièce'),
                     ('Tutoyer les clients', 'Vouvoyer les clients'),
                     ('Terminer par « Bien à vous »', 'Terminer par « Votre bien dévoué »'),
                     ('Laisser un délai de 8 jours au débiteur', 'Laisser un délai de 15 jours au débiteur')):
            self.assertTrue(C.contraires(a, b), (a, b))
            self.assertTrue(C.contraires(b, a), (b, a))

    def test_non_contraires(self):
        for a, b in (('Toujours citer le numéro de pièce', 'Terminer par « Bien à vous »'),
                     ('Ne pas citer la doctrine', 'Citer le numéro de pièce'),
                     ('Commencer par « Cher Confrère »', 'Terminer par « Bien à vous »'),
                     ('Écrire court', 'Écrire court'),
                     ('Présenter les faits avant la procédure', 'Placer les pièces après la signature')):
            self.assertEqual(C.contraires(a, b), '', (a, b))

    def test_portees(self):
        a, b = 'Tutoyer les clients', 'Vouvoyer les clients'
        self.assertEqual(len(C.conflits([pref('r:1', a), pref('s:2', b, 'personne')])), 1)
        self.assertEqual(C.conflits([pref('r:1', a), pref('r:2', b, 'dossier', 'DOS-001')]), [])            # le dossier précise le cabinet
        self.assertEqual(C.conflits([pref('r:1', a, 'dossier', 'DOS-002'), pref('r:2', b, 'dossier', 'DOS-001')]), [])

    def test_ecran(self):
        h = C.html([pref('r:1', 'Tutoyer <b>les clients</b>'), pref('s:2', 'Vouvoyer les clients', 'personne')], '/p')
        self.assertIn('Laquelle suivre', h)
        self.assertIn('Tutoyer &lt;b&gt;les clients', h)
        self.assertEqual(h.count('Suivre celle-ci'), 2)
        self.assertLess(h.index('Tutoyer'), h.index('value="s:2"'))          # suivre la première retire la seconde
        self.assertLess(h.index('value="s:2"'), h.index('value="r:1"'))
        seule = C.html([pref('r:1', 'Tutoyer les clients', modifiable=False), pref('s:2', 'Vouvoyer les clients', 'personne')], '')
        self.assertEqual(seule.count('Suivre celle-ci'), 1)                  # rien ne retire la règle que la personne ne peut pas changer
        self.assertEqual(C.html([pref('r:1', 'Tutoyer les clients')], ''), '')

    def test_accord_par_defaut(self):
        self.assertEqual(Q.REGLAGES_DEFAUT['application'], 'sur_accord')


if __name__ == '__main__':
    unittest.main()

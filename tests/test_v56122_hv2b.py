"""5.6.122 (lot HV, HV2 suite) : projet de départ posé au dépôt relu d'un projet Word produit par AxiorHub.

Faux stockage de documents, aucun réseau, aucun modèle. Données fictives (DURAND, MARTIN).
- Dépôt relu d'un vrai Word : ses paragraphes deviennent le projet de départ du fichier ;
- jamais remplacé : un second dépôt au même chemin ne change pas le départ ;
- fichier illisible comme Word : le dépôt réussit, aucun départ n'est inventé.
"""
import hashlib
import unittest

import test_v510 as t510
import test_v567 as t567
from test_v56122_hv7 import docx_avec
from agent import deposits567, reprise56122 as R


class Depart(t567.Base):
    def deposer(self, raw, nom='Projet56122.docx'):
        from agent.docrequest520 import submit
        out = submit(self.desk, 'Prépare des conclusions fictives DURAND contre MARTIN.', 'DEMO', 'note')
        path = t510.DEMO['path'] + '/' + nom
        deposits567.stage(self.desk, out['request'], path, raw, {'sources': ['P1']})
        row = self.desk.db.execute('SELECT * FROM docreq520 WHERE id=?', (out['request'],)).fetchone()
        res = deposits567.finish(self.desk, row, self.client, {})
        self.assertEqual(res['verification']['readback_sha256'], hashlib.sha256(raw).hexdigest())
        return path

    def setUp(self):
        super().setUp()
        self.client = t510.FakeDocs({})

    def test_depot_relu_pose_le_depart(self):
        path = self.deposer(docx_avec())
        textes = R.depart(self.desk, path)
        self.assertEqual(textes, ['Le prix de cession est fixé à 980 000 €.', 'Les parties DURAND et MARTIN signent la présente.'])
        ligne = self.desk.db.execute('SELECT origine, sha256 FROM rp56122_departs WHERE path=?', (path,)).fetchone()
        self.assertEqual(ligne['origine'], 'depot_ia')

    def test_depart_jamais_remplace(self):
        path = self.deposer(docx_avec())
        R.enregistrer_depart(self.desk, path, ['Autre texte'], 'essai')
        self.assertEqual(R.depart(self.desk, path)[0], 'Le prix de cession est fixé à 980 000 €.')

    def test_fichier_non_word_aucun_depart(self):
        path = self.deposer(b'word-synthetic-complete', 'Projet-illisible.docx')
        self.assertIsNone(R.depart(self.desk, path))


if __name__ == '__main__':
    unittest.main()

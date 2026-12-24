import unittest
from agent.references132 import selection

Q = "Solde de la facture F2026-031 ?"


class References(unittest.TestCase):
    def lot(self, s, q=Q):
        return selection(q, [dict(extrait=s)])["preuves"]

    def test_exact(self):
        self.assertTrue(self.lot("Facture F2026-031."))

    def test_casse(self):
        self.assertTrue(self.lot("facture f2026-031"))

    def test_tiret(self):
        self.assertTrue(self.lot("F2026‑031"))

    def test_prefixe(self):
        self.assertFalse(self.lot("AV2026-031"))

    def test_numero(self):
        self.assertFalse(self.lot("F2026-044"))

    def test_zero(self):
        self.assertFalse(self.lot("F2026-31"))

    def test_melange(self):
        self.assertFalse(self.lot("F2026-031 et F2026-032"))

    def test_version(self):
        self.assertFalse(self.lot("F2026-031-revision"))

    def test_hors_format(self):
        self.assertFalse(self.lot("F2026-031", "Conseil"))

    def test_comparaison(self):
        self.assertFalse(self.lot("F2026-031", Q + " ou F2026-037 ?"))

    def test_vide(self):
        self.assertFalse(self.lot(""))

    def test_separateur(self):
        self.assertFalse(self.lot("F2026/031"))

    def test_allemand(self):
        self.assertTrue(self.lot("RE-2026/018", "Rechnung RE-2026/018"))

    def test_longueur(self):
        self.assertFalse(self.lot("F2026-0319"))

    def test_absence(self):
        self.assertEqual(
            selection("Facture F2026-099", [{"extrait": "F2026-031"}])["etat"],
            "aucune_preuve",
        )

    def test_numero_sans_prefixe(self):
        self.assertEqual(selection("Facture 2026-031", [])["etat"], "hors_format")


if __name__ == "__main__":
    unittest.main()

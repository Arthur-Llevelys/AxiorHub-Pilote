import unittest
from unittest.mock import patch
from agent import atelier129 as A, proces132 as P
from agent.common import Stop
import test_v5648 as F
import test_pieces131 as D


class Index(D.Pieces):
    def test_proces_unique(self):
        r = P.inventaire(self.desk, "cabinet", "A")
        self.assertEqual(len(r["docs"]), 1)
        self.assertIn("9 157", r["docs"][0]["texte"])
        self.assertNotIn("64 000", str(r))

    def test_proces_droits(self):
        with patch.object(P.P, "autorises", side_effect=[{"A": "A"}, {}]):
            with self.assertRaises(Stop):
                P.inventaire(self.desk, "cabinet", "A")

    def test_proces_exclusions(self):
        with patch.object(P.P.recherche, "pieces_ecartees", return_value={"1.pdf"}):
            self.assertFalse(P.inventaire(self.desk, "cabinet", "A")["docs"])

    def test_proces_long(self):
        self.ajout("A", "b.pdf", "alpha " * 9000)
        self.assertTrue(P.inventaire(self.desk, "cabinet", "A")["partiel"])


class Page(F.Base):
    def test_reserve_au_droit_americain(self):
        """5.6.133 (PEN) : contrôlé par le serveur, page, fichiers et formulaire compris ; ouvert par un droit pratiqué ou par un dossier."""
        c = self.admin_cookie()
        for v in ("proces132", "proces132js", "proces132css"):
            r = self.request(A.ROUTE, cookie=c, query="vue=" + v)
            self.assertIn("403", r["status"])
            self.assertNotIn("function audit", r["body"])
        self.assertIn("droit des États-Unis", r["body"])
        self.assertNotIn("vue=proces132", self.request(A.ROUTE, cookie=c, query="vue=cabinet132")["body"])
        with patch("agent.juridiction56120.droits_pratiques", return_value=["FR", "US"]):
            self.assertIn("vue=proces132", self.request(A.ROUTE, cookie=c, query="vue=cabinet132")["body"])
        with patch("agent.juridiction56120.droits_pratiques", return_value=["FR"]), patch.object(P.P, "autorises", return_value={"A": "A"}), patch(
            "agent.juridiction56120.droits", side_effect=lambda d, m: ["FR", "US"]
        ):
            self.assertTrue(P.ouvert(None, "cabinet"))

    def test_assets(self):
        ouvert = patch("agent.juridiction56120.droits_pratiques", return_value=["US"])
        ouvert.start()
        self.addCleanup(ouvert.stop)
        c = self.admin_cookie()
        for v, s in [
            ("proces132", "Préparer le procès"),
            ("proces132js", "function audit"),
            ("proces132css", "grid-template-columns"),
        ]:
            r = self.request(A.ROUTE, cookie=c, query="vue=" + v)
            self.assertIn("200", r["status"])
            self.assertIn(s, r["body"])
            self.assertIn("no-store", r["headers"]["Cache-Control"])
        self.assertIn(
            "403",
            self.request(
                A.ROUTE,
                "POST",
                dict(faire="proces132", csrf="x", affaire="A"),
                cookie=c,
            )["status"],
        )
        with patch.object(A, "actor", return_value=("x", "avocat")):
            self.assertIn(
                "403", self.request(A.ROUTE, cookie=c, query="vue=proces132")["status"]
            )


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        [
            *(
                Index(n)
                for n in loader.getTestCaseNames(Index)
                if n.startswith("test_proces")
            ),
            loader.loadTestsFromTestCase(Page),
        ]
    )

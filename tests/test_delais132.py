import unittest
import json
import re
import tempfile
from pathlib import Path
from agent import delais132 as D
from agent import atelier129 as A
import test_v5648 as F


class Modules(unittest.TestCase):
    def test_inventaire(self):
        inv, err = D.catalogue()
        self.assertEqual(err, [])
        self.assertTrue(
            {"FR", "GB-EAW", "FI", "CA-FED", "CA-QC", "US-FED", "DE", "ES", "CN"} <= {x.split("/")[0] for x in inv}
        )
        self.assertGreaterEqual(len(inv), 19)

    def test_branches(self):
        inv, _ = D.catalogue()
        for k, att in {
            "FR/contentieux": "2028-02-29",
            "FR/gracieux": "2028-02-15",
            "DE/appel": "2028-02-29",
            "DE/motifs": "2028-03-31",
            "ES/apelacion": "None",
            "CA-QC/appel": "2028-03-01",
            "CA-QC/saisie": "2028-02-10",
            "CA-QC/integrite": "2028-02-05",
            "CA-FED/interne": "2028-03-01",
            "CA-FED/externe": "2028-03-31",
            "GB-EAW/defence": "2028-02-14",
            "GB-EAW/ack": "2028-02-28",
            "FI/intention": "2028-02-07",
            "FI/appel": "2028-03-01",
            "CN/ordonnance": "2028-02-10",
            "CN/jugement": "2028-02-15",
            "CN/etranger": "2028-03-01",
            "US-FED/appel": "2028-03-01",
            "US-FED/federal": "2028-03-31",
        }.items():
            with self.subTest(k=k):
                self.assertEqual(str(D.brut(inv[k][1], "2028-01-31")), att)

    def test_extension(self):
        with tempfile.TemporaryDirectory() as t:
            path = Path(t) / "ZZ-TEST.json"
            m = json.loads((D.BASE / "FI.json").read_bytes())
            m["code"] = "ZZ-TEST"
            path.write_text(json.dumps(m))
            self.assertIn("ZZ-TEST/appel", D.catalogue(path.parent)[0])
            for bad in [
                dict(sources=[]),
                dict(statut="production"),
                dict(sources=["file:///tmp/1"]),
                dict(regles=m["regles"] * 2),
                dict(schema=5),
                dict(regles=[dict(m["regles"][0], nombre=0)]),
            ]:
                path.write_text(json.dumps(dict(m, **bad)))
                self.assertEqual(D.catalogue(path.parent), ({}, [path.name]))

    def test_date(self):
        for d in ("2027-02-29", "", "32/11/2026", "20290610"):
            with self.assertRaises(ValueError):
                D.brut({"unite": "jours", "nombre": 3}, d)


class Parcours(F.Base):
    def setUp(self):
        super().setUp()
        self.cookie = self.admin_cookie()
        body = self.request(A.ROUTE, cookie=self.cookie, query="vue=cabinet132&section=pays")["body"]
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', body)[1]

    def envoyer(self, k, **kwargs):
        return self.request(A.ROUTE, "POST", dict(csrf=self.csrf, faire="delai132", fiche=k, **kwargs), cookie=self.cookie)

    def test_formulaire(self):
        r = self.envoyer("FI/intention")
        self.assertIn("7 jours", r["body"])
        v = re.search(r'name="rev" value="([^"]+)"', r["body"])[1]
        for k, rev, ok in (
            ("FI/appel", v, "oui"),
            ("FI/intention", "ancien", "oui"),
        ):
            self.assertIn("422", self.envoyer(k, rev=rev, accord=ok, origine="2028-01-31")["status"])
        self.assertIn("2028-02-07", self.envoyer("FI/intention", rev=v, origine="2028-01-31")["body"])

    def test_fermeture(self):
        self.assertIn("422", self.envoyer("CA/appel")["status"])
        self.assertIn('name="origine"', self.envoyer("ES/apelacion")["body"])

    def test_espagne(self):
        r = self.envoyer("ES/apelacion")
        rev = re.search(r'name="rev" value="([^"]+)"', r["body"])[1]
        r = self.envoyer("ES/apelacion", rev=rev, origine="2026-12-23", zone="Com. Madrid")
        self.assertIn("2027-02-03", r["body"])
        self.assertIn("2027-01-06", r["body"])
        from datetime import date

        for origine, zone, plus, attendu in [
            ("2026-07-31", "", "", "2026-09-01"),
            ("2027-03-18", "Com. Madrid", "", "2027-03-22"),
            ("2027-03-18", "Cataluña", "", "2027-03-19"),
            ("2027-03-18", "Cataluña", "2027-03-19", "2027-03-22"),
        ]:
            self.assertEqual(D.ouvrables(date.fromisoformat(origine), 1, True, zone, plus)[0].isoformat(), attendu)
        self.assertEqual(D.ouvrables(date(2029, 2, 1), 1, True)[2], [2029])
        self.assertEqual(D.ouvrables(date(2026, 7, 31), 1, True, "", "", "2026-08-03")[0].isoformat(), "2026-08-03")
        with self.assertRaises(ValueError):
            D.ouvrables(date(2026, 7, 31), 1, True, "", "2026-08-03", "2026-08-03")

    def test_correction(self):
        k = "FI/intention"

        def cle():
            return re.search(r'name="rev" value="([^"]+)"', self.envoyer(k)["body"])[1]

        def post(**params):
            return self.request(A.ROUTE, "POST", dict(fiche=k, **params), cookie=self.cookie)

        d = dict(
            faire="modifier132",
            csrf=self.csrf,
            rev=cle(),
            nombre="9",
            unite="jours",
            acte="Correction <test>",
            texte="Essai",
            controle="Essai",
            depart="Test",
            sources="https://example.test",
            motif="Essai fictif",
        )
        for diff in (dict(csrf="x"), dict(nombre="-10"), dict(sources="file:///tmp"), dict(unite="temps")):
            self.assertIn("403" if "csrf" in diff else "422", post(**dict(d, **diff))["status"])
        self.assertIn("Correction &lt;test&gt;", post(**d)["body"])
        self.assertIn("422", post(**d)["status"])
        self.assertIn("2028-02-09", self.envoyer(k, rev=cle(), origine="2028-01-31")["body"])
        self.assertIn("30 jours", self.envoyer("FI/appel")["body"])
        self.assertIn("7 jours", post(faire="restaurer132", csrf=self.csrf, rev=cle(), retour="0")["body"])
        self.assertIn("9 jours calendaires</p>", post(faire="restaurer132", csrf=self.csrf, rev=cle(), retour="1")["body"])
        self.assertIn("2028-02-09", self.envoyer(k, rev=cle(), origine="2028-01-31")["body"])

    def test_calcul_garde_et_dossiers_touches(self):
        """5.6.132 : un calcul gardé dans un dossier est signalé quand la règle change ; rien n'est inscrit à l'agenda."""
        from agent import impact132 as I

        k = "FI/intention"

        def rev():
            return re.search(r'name="rev" value="([^"]+)"', self.envoyer(k)["body"])[1]

        def post(**params):
            return self.request(A.ROUTE, "POST", dict(fiche=k, csrf=self.csrf, **params), cookie=self.cookie)

        corps = self.envoyer(k, rev=rev(), origine="2028-01-31")["body"]
        self.assertIn("Garder ce calcul", corps)
        bloc = corps[corps.index('value="garder132"') :]
        mid = re.search(r'<select[^>]*name="affaire".*?<option value="([^"]+)"', bloc, re.S)[1]
        garde = dict(faire="garder132", origine="2028-01-31", affaire=mid)
        self.assertIn("422", post(**garde, rev=rev(), date="2028-02-08")["status"])  # la date affichée n'est plus celle de la règle
        self.assertTrue(post(**dict(garde, affaire="inconnu"), rev=rev(), date="2028-02-07")["status"].startswith("4"))
        self.assertIn("Calcul gardé dans le dossier", post(**garde, rev=rev(), date="2028-02-07")["body"])
        self.assertIn("Calculs gardés avec cette règle", self.envoyer(k)["body"])
        d = dict(faire="modifier132", nombre="9", unite="jours", acte="Essai", texte="Essai", controle="Essai", depart="Test", sources="https://example.test")
        simulation = post(**d, rev=rev(), simuler="1")["body"]
        for mot in ("Simulation : rien n’est enregistré", "Dossiers que ce changement toucherait", "07/02/2028", "09/02/2028"):
            self.assertIn(mot, simulation)
        self.assertIn("7 jours", self.envoyer(k)["body"])  # la règle n'a pas bougé
        change = post(**d, rev=rev())["body"]
        self.assertIn("Dossiers touchés par ce changement", change)
        self.assertIn("09/02/2028", change)
        ident = re.search(r'name="calcul" value="([^"]+)"', change)[1]
        self.assertIn("n’est plus suivi", post(faire="retirer132", calcul=ident)["body"])
        self.assertEqual(I.suivis(self.desk, k), [])
        self.assertEqual(self.desk.db.execute("SELECT count(*) FROM calculs132").fetchone()[0], 1)  # l'historique reste

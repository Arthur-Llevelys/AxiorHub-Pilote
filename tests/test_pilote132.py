"""Recette sans poids de modèle ni données clients."""

import re
import unittest
from unittest.mock import patch
from agent import atelier129 as A, parcours132 as P, lecture132 as L, aujourdhui56121 as J, rag, recherche5695 as R
from agent.common import Stop
import test_pieces131 as D
import test_v5648 as F
import test_v56119_unsloth_serveur as U


class Recherche(D.Pieces):
    def test_132_prefixe(self):
        self.ajout("A", "3.pdf", "Le solde exigible de la facture AV2026-031 est de 850 euros.")
        q = "Quel est le solde de la facture F2026-031 ?"
        refs = self.lire(q)
        self.assertEqual([x["document"] for x in refs], ["1.pdf"])
        with patch.object(R, "dossiers_masques", return_value=set()):
            for ref, nb in (("F2026-031", 1), ("F2026-099", 0), ("AV2026-031", 1)):
                rows, etat = R.chercher(
                    self.desk, "A", q.replace("F2026-031", ref), memoire=False, index=self.index, min_relative=0.35
                )
                self.assertEqual(len(rows), nb)
                self.assertEqual(etat["sans_reference_exacte"], not nb)

    def test_132_version_entre_deux(self):
        c = self.lire()
        self.assertTrue(c)
        self.index.db.execute("UPDATE docs SET etag='v2'")
        self.index.db.commit()
        self.assertEqual(L.controle(self.desk, "cabinet", "A", "solde", c), [])

    def test_132_incomplet(self):
        self.ajout("A", "illisible.pdf", "", erreur="ocr_desactive")
        r = L.bilan(self.desk, "cabinet", "A")
        self.assertEqual(r["etats"]["ocr_necessaire"], 1)
        self.assertIn("Lecture incomplète", L.couverture(self.desk, "cabinet", "A"))

    def test_132_invisible(self):
        with patch.object(P.pieces, "autorises", return_value={}):
            with self.assertRaises(Stop):
                L.bilan(self.desk, "cabinet", "A")


class Frontieres(unittest.TestCase):
    def test_clause(self):
        t = "X" * 75 + "\nArticle 10. Prix\n" + "Y" * 76
        blocs = rag.chunks(t, size=100, overlap=10)
        self.assertEqual(blocs[0], "X" * 75)
        self.assertIn("Article 10. Prix", blocs[1])
        self.assertTrue(all(len(x) <= 100 for x in blocs))

    def test_plafond(self):
        self.assertEqual(len(rag.chunks("texte " * 200, size=80, overlap=12, maximum=3)), 3)

    def test_page(self):
        t = "A" * 60 + "\n[Page 7]\n" + "x" * 120
        self.assertEqual(L.frontiere(t, 50, 100), 61)

    def test_general(self):
        passages = [dict(extrait="Récit A"), dict(extrait="Récit B")]
        self.assertEqual(L.filtrer("Synthèse du dossier", passages), (passages, {}))
        self.assertIsNone(L.identifiant("Factures FAC2026-123 ou FAC2026-456"))

    def test_vigilance(self):
        with patch.object(
            J, "actions", return_value=([dict(categorie="evenement", objet="<Audience>", href="/agenda")], True)
        ):
            av = J.surveillance132(None, "", "a", "avocat")
            self.assertIn("&lt;Audience&gt;", av)
            self.assertNotIn("cabinet132", av)
            self.assertIn("cabinet132", J.surveillance132(None, "", "a", "administrateur"))


class Preferences(U.Base):
    def setUp(self):
        super().setUp()
        P.qualite.ensure_schema(self.desk)
        self.desk.db.execute(
            """INSERT INTO qualite56121_preferences(id,nature,cle,texte,portee,owner,propose_le) VALUES(?,?,?,?,?,?,?)""",
            ("id1", "ton", "t", "Privilégier les phrases courtes en rédaction.", "personne", "cabinet", "2026-01-01"),
        )
        self.desk.db.commit()

    def action(self, **params):
        v = dict(faire="choix132", pref="id1", revision="1", acte="appliquer", confirme="oui", portee="personne")
        return P.corrections(self.desk, "cabinet", "", "c", dict(v, **params))

    def test_appliquer(self):
        self.assertIn("Décision enregistrée", self.action())
        self.assertFalse(P.qualite.proposees(self.desk, "cabinet", "administrateur"))

    def test_objet_perime(self):
        with self.assertRaises(Stop):
            self.action(revision="2")

    def test_non_confirme(self):
        with self.assertRaises(Stop):
            self.action(confirme="non")

    def test_refus_elargissement(self):
        with self.assertRaises(Stop):
            self.action(portee="cabinet")
        self.assertEqual(P.portees("dossier"), ["dossier"])

    def test_retirer(self):
        self.assertIn("Décision enregistrée", self.action(acte="retirer"))

    def test_mission(self):
        with patch.object(P.pieces, "autorises", return_value={"D": "Alpha"}):
            texte = P.mission(self.desk, "cabinet", "", "csrf", dict(faire="mission132", travail="reponse", affaire="D"))
            self.assertIn('name="affaire" value="D"', texte)
            self.assertIn("Contre-relecture", texte)

    def test_mission_refusee(self):
        with patch.object(P.pieces, "autorises", return_value={}):
            with self.assertRaises(Stop):
                P.mission(self.desk, "cabinet", "", "csrf", dict(faire="mission132", travail="reponse", affaire="D"))

    def test_packs(self):
        for code in ("FR", "CA-QC", "DE", "ES", "GB-EAW", "FI", "US"):
            r = P.pays(self.desk, "", "csrf", dict(faire="pays132", pays=code, langue="es", juridiction="<tribunal>"))
            self.assertIn("&lt;tribunal&gt;", r)
            self.assertNotIn("Pack indisponible", r)
            self.assertIn("non relu", r)

    def test_code_pays_hors_liste(self):
        with self.assertRaises(Stop):
            P.pays(self.desk, "", "csrf", dict(faire="pays132", pays="../", langue="es"))


class Ecran(F.Base):
    def setUp(self):
        super().setUp()
        self.admin = self.admin_cookie()
        body = self.req()["body"]
        self.csrf = re.search(r'name="csrf" value="([^"]+)"', body)[1]

    def req(self, section="depart", data=None):
        if data is not None:
            return self.request(A.ROUTE, "POST", data, cookie=self.admin)
        return self.request(A.ROUTE, cookie=self.admin, query="vue=cabinet132&section=" + section)

    def test_jour(self):
        for v in ("essentiel", "complet"):
            r = self.request("/aujourdhui", cookie=self.admin, query="affichage=" + v)
            self.assertIn("200", r["status"])
            html = r["body"]
            self.assertEqual(html.count("data-jour132"), 1, v)
            barre = html.split("data-jour132>", 1)[1].split("</nav>", 1)[0]
            for label in ("Briefing quotidien", "Tri des courriels", "Bilan hebdomadaire", "Routines | Agents IA"):
                self.assertIn(label, barre)
            self.assertNotIn("<form", barre)
            if v == "essentiel":
                self.assertLess(html.index("data-jour132"), html.index('id="u121-reste"'))

    def test_nav(self):
        for vue in P.ONGLETS:
            r = self.req(vue)
            self.assertIn("200", r["status"], vue)
            self.assertIn("no-store", r["headers"]["Cache-Control"])
            self.assertIn("cabinet132", r["body"])
        self.assertIn("cabinet132", self.request("/parametres", cookie=self.admin)["body"])

    def test_etapes(self):
        v = dict(faire="etape132", cle="ia", etat="oui", csrf=self.csrf)
        self.assertIn("Relu par vous", self.req(data=v)["body"])
        self.assertIn("Relu par vous", self.req()["body"])
        self.assertNotIn("Relu par vous", self.req(data=dict(v, etat="non"))["body"])
        self.assertIn("422", self.req(data=dict(v, cle="x"))["status"])

    def test_csrf_et_role(self):
        self.assertIn("403", self.req(data=dict(faire="etape132", csrf="erreur"))["status"])
        with patch.object(A, "actor", return_value=("x", "avocat")):
            self.assertIn("403", self.req()["status"])

    def test_recherche(self):
        r = self.req(data=dict(faire="chercher132", terme="signature", csrf=self.csrf))
        self.assertIn("200", r["status"])
        self.assertIn("champ=", r["body"])

    def test_pays(self):
        r = self.req(data=dict(faire="pays132", langue="de", pays="FR", csrf=self.csrf))
        self.assertIn("200", r["status"])
        self.assertIn("non relu", r["body"])


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        [
            unittest.TestSuite(Recherche(n) for n in loader.getTestCaseNames(Recherche) if n.startswith("test_132_")),
            *(loader.loadTestsFromTestCase(c) for c in (Frontieres, Preferences, Ecran)),
        ]
    )

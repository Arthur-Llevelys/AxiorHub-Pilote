"""Recette sur index SQLite réel, dossiers artificiels. Aucun modèle et aucune sortie réseau."""

from pathlib import Path
import re
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from agent import atelier129 as A, pieces131 as P
from agent.common import Stop
import test_v5648 as F
import test_v56119_unsloth_serveur as U


class Pieces(unittest.TestCase):
    def setUp(self):
        rep = tempfile.TemporaryDirectory()
        self.addCleanup(rep.cleanup)
        self.desk = SimpleNamespace(c={"state_dir": rep.name}, db=sqlite3.connect(":memory:"), settings=lambda cle, defaut=None: defaut)
        self.addCleanup(self.desk.db.close)
        self.index = P.DocumentIndex(rep.name)
        self.addCleanup(self.index.db.close)
        self.addCleanup(patch.stopall)
        patch.object(P.dossiers, "disponibles", return_value={"A": "Alpha", "B": "Beta"}).start()
        patch.object(P.droits, "masques", return_value=set()).start()
        self.texte = "[Page 1]\nOuverture de la négociation.\n[Page 7]\nLe solde exigible de la facture F2026-031 est de 9 157 euros."
        self.ajout("A", "1.pdf", self.texte)
        self.ajout("B", "2.pdf", "Le solde exigible de la facture F2026-031 est de 64 000 euros.")

    def ajout(self, mid, nom, texte, version="v1", erreur=""):
        self.index.db.execute("INSERT OR REPLACE INTO docs VALUES(?,?,?,?,?,?)", (mid, nom, version, "", texte, erreur))
        self.index.put_source(mid, nom, texte, version)
        self.index.db.commit()

    def lire(self, q="solde exigible", m="A"):
        return P.chercher(self.desk, "cabinet", m, q)

    def test_isolation_page(self):
        resultat = self.lire()
        self.assertEqual(len(resultat), 1)
        self.assertEqual(resultat[0]["page"], 7)
        self.assertIn("9 157", resultat[0]["extrait"])
        self.assertNotIn("64 000", str(resultat))
        self.assertIn("matter=A", P.ancre.lien("", "A", resultat[0]))

    def test_texte_sans_page(self):
        self.assertIsNone(self.lire(m="B")[0]["page"])

    def test_absence_et_reference(self):
        for q in ["subrogation impayée", "solde exigible F2026-044", "", "x" * 351]:
            self.assertEqual(self.lire(q), [], q)

    def test_exclusion(self):
        with patch.object(P.recherche, "pieces_ecartees", return_value={"1.pdf"}):
            self.assertEqual(self.lire(), [])
        with patch.object(P.DocumentIndex, "source_confidential", return_value=True):
            self.assertEqual(self.lire(), [])

    def test_version_perimee(self):
        self.index.db.execute("UPDATE docs SET etag='v2' WHERE matter='A'")
        self.index.db.commit()
        self.assertEqual(self.lire(), [])

    def test_document_illisible(self):
        self.ajout("A", "1.pdf", self.texte, erreur="extraction")
        self.assertEqual(self.lire(), [])

    def test_droit_retire(self):
        with patch.object(P.droits, "masques", side_effect=[set(), {"A"}]):
            with self.assertRaises(Stop):
                self.lire()
        with self.assertRaises(Stop):
            self.lire(m="Z")

    def test_montants(self):
        self.ajout("A", "3.pdf", "Le solde exigible de cette facture est de 750 euros.")
        resultats = self.lire()
        self.assertEqual(len(resultats), 2)
        self.assertTrue(P.divergences(resultats))
        self.assertFalse(P.divergences(resultats[:1]))

    def test_pas_de_page_inventee_ni_html_actif(self):
        self.ajout("A", "4.pdf", "Le solde exigible est indiqué dans <script>danger()</script> le bordereau.")
        _, html = P.page(self.desk, "cabinet", "", "csrf", dict(affaire="A", faire="pieces131", question="solde exigible"))
        self.assertIn("&lt;script&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertIn("p. 7", html)

    def test_hors_corpus_entrainement(self):
        self.lire()
        self.assertFalse((Path(self.desk.c["state_dir"]) / "atelier129").exists())


class Interface(F.Base):
    def test_ouverture(self):
        cookie = self.admin_cookie()
        body = self.request(A.ROUTE, cookie=cookie)["body"]
        self.assertIn("Apprendre mon style", body)
        self.assertIn("Vérifier dans les pièces", body)
        page = self.request(A.ROUTE, cookie=cookie, query="vue=pieces131")
        self.assertIn("Rechercher les passages", page["body"])
        self.assertIn("no-store", page["headers"]["Cache-Control"])
        refus = self.request(A.ROUTE, "POST", {"faire": "pieces131", "csrf": "faux"}, cookie=cookie)
        self.assertTrue(refus["status"].startswith("403"))

    def test_style(self):
        cookie = self.admin_cookie()
        body = self.request(A.ROUTE, cookie=cookie)["body"]
        csrf = re.search(r'name="csrf" value="([^"]+)"', body)[1]
        with patch("agent.corrections56119._memoire_active", return_value=True):
            pre = self.request(
                A.ROUTE, "POST", dict(faire="style131", csrf=csrf, source="dossiers", dossier="B"), cookie=cookie
            )
        self.assertEqual(pre["status"], "200 OK", pre["body"][-650:])
        choix = re.findall(r'name="source" value="([^"]+)"', pre["body"])
        self.assertEqual(choix, ["regles", "trames"])
        self.assertIn('name="masquer" value="oui"', pre["body"])
        self.assertIn('value="valider_style131"', pre["body"])

    def test_regles_style(self):
        self.assertEqual(P.sources_style({"avec_corrections": "oui"}), ["regles", "trames", "corrections"])
        data = dict(source=["regles", "trames"], masquer="oui")
        P.verifier_style(data)
        for autres in [dict(masquer="non"), dict(dossier=["ABC"]), dict(source=["courriels"])]:
            with self.assertRaises(Stop):
                P.verifier_style(dict(data, **autres))


class Entrainement(U.Base):
    def test_validation_et_relecture_style(self):
        from agent import learning410 as L
        from agent import corpus129 as C
        import json

        for terme in (
            "préavis",
            "protocole",
            "expertise",
            "délais",
            "recours",
            "statuts",
            "cession",
            "indemnité",
            "règlement",
            "conseil",
            "coût",
            "contrat",
            "litige",
            "prix",
        ):
            L.save_rule(
                self.desk,
                "cabinet",
                "",
                "document_drafting",
                "style",
                "Présenter la recommandation sur le thème du " + terme + " avant les motifs.",
            )
        sources = P.sources_style({})
        corpus, _ = C.fabrique(self.desk, sources, [], masquer=True)
        data = dict(
            faire="valider_style131",
            source=sources,
            accord="oui",
            masquer="oui",
            garder=list(corpus),
            empreinte=C.empreinte(corpus),
        )
        with self.assertRaisesRegex(Stop, "reserve"):
            A.sauvegarder(self.desk, "cabinet", dict(data, garder=list(corpus)[:2]))
        ident = A.sauvegarder(self.desk, "cabinet", data)
        d = A.version(self.desk, "cabinet", ident)
        A.revalider(self.desk, d)
        fiche = json.loads((d / "fiche.json").read_bytes())
        self.assertTrue(fiche["style131"] and fiche["masquer"])
        self.assertFalse(fiche["dossiers"])
        train = set((d / "train.jsonl").read_bytes().splitlines())
        test = set((d / "test.jsonl").read_bytes().splitlines())
        self.assertTrue(test and len(train) >= 10 and test.isdisjoint(train))

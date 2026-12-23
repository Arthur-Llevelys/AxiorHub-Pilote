"""Tests à réponses simulées. Aucun accès à un modèle réel ni aux dossiers d’un cabinet."""

import re
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import test_v5648 as F
from agent import atelier129 as A, penal130 as P
from agent.common import Stop

NOM = "libre:8b"
M = dict(name=NOM, digest="b" * 64, size=3_000_000_000)


class Penal(unittest.TestCase):
    def setUp(self):
        self.desk = SimpleNamespace(c={})
        self.modeles = [dict(M)]
        self.info = dict(details={"format": "gguf"}, capabilities=["completion"])
        self.appels = []
        self.affaires = {"a": "Alpha confidentiel", "b": "Beta confidentiel"}
        self.rep = {"message": {"content": "<script>test</script>"}, "done": True}
        self.start = dict(faire="penal_test", local="oui", llm=NOM, affaire="a")
        for p in (
            patch.object(P.D, "disponibles", return_value=self.affaires),
            patch.object(P, "api", side_effect=self.api),
            patch.object(P, "before_model_call"),
            patch.object(P, "exiger"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(P.JETONS.clear)

    def api(self, url, corps=None):
        if url == "/api/tags":
            return {"models": self.modeles}
        if url == "/api/show":
            return self.info
        assert url == "/api/chat"
        self.appels.append(corps)
        return self.rep

    def page(self, form, owner="cabinet"):
        return P.page(self.desk, owner, "", "c", form)

    def lancement(self):
        statut, html = self.page(self.start)
        self.assertIn("200", statut)
        self.assertNotIn("<script>", html)
        jeton = re.search(r'name="preuve" value="([^"]+)"', html)[1]
        return dict(
            faire="penal_lire",
            llm=NOM,
            affaire="a",
            accord="oui",
            extrait="Pièce 2. Déclaration de F1.",
            tache="chrono",
            preuve=jeton,
        )

    def test_usage_unique_et_extrait_seul(self):
        data = self.lancement()
        self.assertNotIn("Alpha", str(self.appels))
        self.assertEqual(self.appels[0]["messages"][-1]["content"], P.FICTIF)
        self.assertIn("200", self.page(data)[0])
        self.assertIn("422", self.page(data)[0])
        self.assertEqual(len(self.appels), 2)
        self.assertNotIn("Alpha", str(self.appels))
        self.assertIn(data["extrait"], str(self.appels[1]))
        self.assertEqual(P.exiger.call_args.kwargs["dossiers"], ("a",))

    def test_cloud_et_alias(self):
        self.modeles.extend(
            [
                dict(M, name="libre:cloud"),
                dict(M, name="alias:8b", remote_host="distant"),
                dict(M, name="axh-cabinet-x:latest"),
                dict(M, name="autre:8b", size=128),
            ]
        )
        self.assertEqual(P.catalogue(self.desk), {NOM: M["digest"]})
        self.info["remote_model"] = "autre"
        self.assertIn("422", self.page(self.start)[0])
        self.assertEqual(self.appels, [])

    def test_service_non_local(self):
        self.desk.c["ollama"] = {"url": "http://192.168.10.11:11434"}
        self.assertIn("422", self.page(self.start)[0])
        P.api.assert_not_called()

    def test_changement_dossier_utilisateur_modele(self):
        self.assertIn("422", self.page(dict(self.lancement(), affaire="b"))[0])
        self.assertIn("422", self.page(self.lancement(), "tiers")[0])
        data = self.lancement()
        self.modeles[0]["digest"] = "c" * 64
        self.assertIn("422", self.page(data)[0])
        self.assertEqual(len(self.appels), 3)

    def test_dossier_devenu_exclu(self):
        data = self.lancement()
        del self.affaires["a"]
        self.assertIn("422", self.page(data)[0])
        self.assertEqual(len(self.appels), 1)

    def test_pause_et_politique(self):
        P.before_model_call.side_effect = Stop("pause")
        self.assertIn("422", self.page(self.start)[0])
        P.before_model_call.side_effect = None
        P.exiger.side_effect = Stop("interdit")
        self.assertIn("422", self.page(self.start)[0])
        self.assertFalse(self.appels)

    def test_pas_de_repli(self):
        self.rep["done"] = False
        self.assertIn("422", self.page(self.start)[0])
        self.assertEqual(len(self.appels), 1)
        self.assertFalse(P.JETONS)

    def test_expiration(self):
        data = self.lancement()
        with patch.object(P.time, "monotonic", return_value=P.time.monotonic() + 901):
            self.assertIn("422", self.page(data)[0])
        self.assertEqual(len(self.appels), 1)

    def test_autorisation_obligatoire(self):
        self.assertIn("422", self.page(dict(self.start, local="non"))[0])
        self.assertEqual(self.appels, [])
        data = self.lancement()
        for champ in ({"accord": ""}, {"extrait": "x" * 2001}, {"tache": "autre"}, {"preuve": ""}):
            self.assertIn("422", self.page(dict(data, **champ))[0])
        self.assertEqual(len(self.appels), 1)


class Navigation(F.Base):
    def test_ouverture_et_csrf(self):
        admin = self.admin_cookie()
        with patch.object(P, "catalogue", return_value={NOM: M["digest"]}), patch.object(
            P.D, "disponibles", return_value={"a": "Alpha"}
        ), patch.object(P, "dialogue", return_value="Synthèse"):
            page = self.request(A.ROUTE, cookie=admin, query="vue=penal")
            self.assertIn("Tester sur le cas fictif", page["body"])
            csrf = re.search(r'name="csrf" value="([^"]+)"', page["body"])[1]
            data = dict(faire="penal_test", csrf="erreur", local="oui", llm=NOM, affaire="a")
            self.assertIn("403", self.request(A.ROUTE, "POST", data, cookie=admin)["status"])
            P.dialogue.assert_not_called()
            rep = self.request(A.ROUTE, "POST", dict(data, csrf=csrf), cookie=admin)
            self.assertIn("Analyser localement", rep["body"])
            preuve = re.search(r'name="preuve" value="([^"]+)"', rep["body"])[1]
            rep = self.request(
                A.ROUTE,
                "POST",
                dict(data, csrf=csrf, faire="penal_lire", preuve=preuve, tache="note", accord="oui", extrait="Fictif"),
                cookie=admin,
            )
            self.assertIn("Projet à vérifier", rep["body"])

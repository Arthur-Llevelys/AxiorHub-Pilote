"""Régressions 5.6.130. Données fictives, aucune installation, aucun contact externe."""

from pathlib import Path
import json
import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import test_v56130_monia as F
from agent import atelier129 as A, calcul129 as K, monia130 as S, dossiers130 as D, equipement130 as Q, corpus129 as C
from agent.common import Stop


class Recette(unittest.TestCase):
    def test_refus_ancien_succes(self):
        etat = dict(modele="q35-2", etape="echec", erreur="carte130", essais={"q35-2": {"ok": True, "conversion": True}})
        self.assertFalse(Q.pret(etat))

    def test_sans_convertisseur(self):
        self.assertFalse(Q.pret(dict(modele="q35-2", etape="pret", essais={"q35-2": {"ok": True, "conversion": False}})))

    def test_deux_foyers(self):
        with tempfile.TemporaryDirectory() as t:
            a, b = Path(t) / "a" / "studio", Path(t) / "b" / "studio"
            py = a / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            py.parent.mkdir(parents=True)
            py.touch()
            llama = b / "llama.cpp"
            llama.mkdir(parents=True)
            (llama / "convert_hf_to_gguf.py").touch()
            (llama / ("llama-quantize.exe" if os.name == "nt" else "llama-quantize")).touch()
            with patch.object(Q, "foyers", return_value=[a, b]), patch.object(Q, "_avec_torch", return_value=True):
                self.assertEqual(Q.chercher(t).get("AXH_LLAMA_CPP"), str(llama))

    def test_nvidia_huit_go_occupee(self):
        carte = dict(F.CARTE, pile="CUDA", total=8 * K.GIO, libre=5 * K.GIO)
        self.assertIsNone(Q.proposer([carte])[0])

    def test_nvidia_huit_go_libre(self):
        carte = dict(F.CARTE, pile="CUDA", total=8 * K.GIO, libre=int(7.5 * K.GIO))
        self.assertEqual(Q.proposer([carte])[0], "q35-2")

    def test_carte_choisie_et_carte_testee(self):
        g1 = dict(F.CARTE, nom="AMD", libre=8 * K.GIO, index=0)
        g2 = dict(F.CARTE, nom="NVIDIA", libre=13 * K.GIO, total=14 * K.GIO, index=1, pile="CUDA")
        self.assertEqual(Q.proposer([g1, g2])[1]["index"], 1)

    def test_signature_materiel(self):
        a, b = [dict(F.CARTE, index=i, identite="GPU-" + str(i)) for i in range(2)]
        self.assertNotEqual(Q.signature("q35-4", [a]), Q.signature("q35-4", [b]))

    def test_import_expire(self):
        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ, AXH_OLLAMA="ollama"), patch.object(
            K, "_api", return_value={"version": "0.30.0"}
        ), patch.object(K, "commande", side_effect=subprocess.TimeoutExpired("ollama", 10)):
            d = Path(t)
            (d / "cabinet.gguf").write_bytes(b"GGUF")
            try:
                K.ollama(d, None, {"base": "q35-4"}, lambda *a: None)
            except subprocess.TimeoutExpired:
                pass
            self.assertFalse((d / "Modelfile").exists())

    def test_import_reponse_erreur_nettoyage(self):
        def appel(d, exe, op, *args):
            if op == "rm":
                raise subprocess.CalledProcessError(1, "ollama")

        with tempfile.TemporaryDirectory() as t, patch.dict(os.environ, AXH_OLLAMA="ollama"), patch.object(
            K, "_api", side_effect=[{"version": "0.30.1"}, {"message": {"content": ""}}]
        ), patch.object(K, "commande", side_effect=appel):
            d = Path(t)
            (d / "cabinet.gguf").write_bytes(b"GGUF")
            try:
                K.ollama(d, None, {"base": "q35-4"}, lambda *a: None)
            except subprocess.CalledProcessError:
                pass
            self.assertFalse((d / "Modelfile").exists())

    def test_fin_du_texte(self):
        t = "I. Discussion\n" + ("La prestation a été livrée. " * 73) + "Le solde est de 915 euros."
        self.assertIn("915 euros", " ".join(x for _, x in D.decouper(t)))

    def test_questions_ambigues(self):
        with tempfile.TemporaryDirectory() as t, patch.object(D, "appellations", return_value={"a": ["Camille Dubois"], "b": ["Paul Dupont"]}), patch.object(D, "_lignes", return_value=[]):
            d = Path(t)
            K.ecrire(d / "fiche.json", dict(dossiers=["a", "b"]))
            self.assertFalse(S.dossier_reconnu(None, d, "Comparer Camille Dubois avec Paul Dupont"))
            self.assertFalse(S.dossier_reconnu(None, d, "Que réclame Camille Martin ?"))


class Dossiers(F.Dossiers):
    def preparer_lot(self, nb=16, retrait=False):
        self.texte = "\n".join(f"{i}. Discussion du point {i}\n" + F.PROSE.replace("clause", f"clause ALPHA{i:03}") for i in range(1, nb + 1))
        corpus, _, groupes = self.jeu()
        data = dict(dossier=[self.mid], empreinte=C.empreinte(corpus), groupe=list(groupes))
        if retrait:
            data["ecarter"] = [next(k for k in corpus if "ALPHA007" in corpus[k][2][1]["content"])]
        ident = S.constituer(self.desk, "cabinet", data)
        return A.version(self.desk, "cabinet", ident)

    def test_regression_temoin(self):
        d = self.preparer_lot()
        a, b = [
            {json.loads(x)["messages"][-1]["content"] for x in (d / (nom + ".jsonl")).read_bytes().splitlines()} for nom in ("train", "test")
        ]
        self.assertTrue(a and b)
        self.assertEqual(len(a & b), 0)

    def test_regression_retrait(self):
        d = self.preparer_lot(retrait=True)
        for nom in ("train", "test"):
            self.assertNotIn(b"ALPHA007", (d / (nom + ".jsonl")).read_bytes())

    def test_regression_source_retiree(self):
        d = self.preparer_lot()
        self.texte = ""
        with self.assertRaises(Stop):
            A.revalider(self.desk, d)

    def test_regression_relecture(self):
        self.preparer_lot()
        html = S._relecture(self.desk, (*self.jeu(), [self.mid]), lambda action, label, contenu: contenu)
        self.assertIn("ALPHA016", html)

    def test_regression_long(self):
        d = self.preparer_lot(85)
        contenu = (d / "train.jsonl").read_bytes() + (d / "test.jsonl").read_bytes()
        self.assertIn(b"ALPHA085", contenu)

    def test_regression_validation(self):
        d = self.preparer_lot()
        K.ecrire(d / "etat.json", dict(phase="termine", modele="axh-cabinet-" + d.name))
        K.ecrire(d / "scores.json", dict(avant=1.5, apres=1))

        def valider(oui):
            return S.repondre(self.desk, "cabinet", "", "c", d, dict(faire="utiliser", valide=oui), "POST")

        with patch.object(S, "_ollama") as client, patch("agent.data_policy5689.exiger"), patch(
            "agent.arret5643.before_model_call"
        ), patch.object(S, "utiliser") as activation, patch.object(S, "rendu", return_value=""):
            valider("oui")
            activation.assert_not_called()
            with self.assertRaises(Stop):
                S.essayer(self.desk, d, "Quel est le solde de ZZZ ?")
            client.assert_not_called()
            client.return_value.json.return_value = {"message": {"content": "Réponse test"}, "done": True}
            self.assertEqual(S.essayer(self.desk, d, "", "0")[-1], S.temoin(d, 0)[1])
            valider("non")
            activation.assert_not_called()
            valider("oui")
            activation.assert_called_once()
            client.return_value.json.return_value["done"] = False
            with self.assertRaises(Stop):
                S.essayer(self.desk, d, "", "0")
            valider("oui")
            activation.assert_called_once()

    def test_regression_lecture_obligatoire(self):
        with patch.object(S, "constituer") as creation, patch.object(S, "rendu", return_value=""):
            S.repondre(self.desk, "cabinet", "", "c", None, dict(faire="constituer"), "POST")
            creation.assert_not_called()


def load_tests(loader, tests, pattern):
    return unittest.TestSuite(
        [
            loader.loadTestsFromTestCase(Recette),
            unittest.TestSuite(Dossiers(n) for n in loader.getTestCaseNames(Dossiers) if n.startswith("test_regression")),
        ]
    )

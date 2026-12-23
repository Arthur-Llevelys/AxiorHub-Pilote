"""Régression sans poids de modèles et sans serveur externe."""

import json
import os
from pathlib import Path
import re
import tempfile
import time
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch, Mock
import test_v5648 as F
from agent import atelier129 as A, calcul129 as K, nuit129 as N, capacites130 as H, zero130 as Z
from agent.common import Stop

CLE = "q4-35@2:nvme"
ENV = {
    "AXH_ZERO3_PROFILES": CLE + ",q4-35@2:cpu,granite-3@1:cpu",
    "AXH_ZERO3_RELEASE": CLE,
    "AXH_TRAIN_QUALIFIED": "q35-4,q35-9",
    "AXH_SPLIT_QUALIFIED": "",
}


def machine():
    return dict(
        linux=True,
        revision="serveur-test",
        nvme=True,
        bases=K.BASES,
        ram=76 * K.GIO,
        disque=220 * K.GIO,
        essais={},
        cartes=[
            dict(
                nom=f"AMD {i}",
                index=i,
                pile="ROCm",
                total=16 * K.GIO,
                libre=14 * K.GIO,
                bf16=True,
                zero=True,
                versions={"torch": "test"},
            )
            for i in range(2)
        ],
    )


def valider(diag):
    cfg = H.candidats(diag, essai=True)[0][CLE]
    diag["essais"][CLE] = dict(
        ok=True,
        signature=cfg["signature"],
        empreinte="c" * 64,
        instant=time.time(),
        secondes=18,
        total=48,
        exemples=8,
        pics=[12 * K.GIO, 13 * K.GIO],
    )


@patch.dict(os.environ, ENV)
class Hybride(TestCase):
    def test_estimation(self):
        d = machine()
        valider(d)
        self.assertEqual(H.estimation(d["essais"][CLE], 80), 4)
        self.assertEqual(H.estimation(d["essais"][CLE], 1), 1)

    def test_sans_essai(self):
        d = machine()
        self.assertNotIn(CLE, N.plans(d))
        self.assertIn(CLE, H.candidats(d, essai=True)[0])
        self.assertNotIn("q4-35@2:cpu", H.candidats(d, essai=True)[0])
        self.assertIn("granite-3@1:cpu", H.candidats(d, essai=True)[0])
        valider(d)
        self.assertEqual(N.plans(d)[CLE]["empreinte_base"], "c" * 64)
        with patch.dict(os.environ, {"AXH_ZERO3_RELEASE": ""}):
            self.assertNotIn(CLE, N.plans(d))

    def test_echec_changement_peremption(self):
        for cle, val in (
            ("instant", 0),
            ("ok", False),
            ("empreinte", ""),
            ("signature", "obsolete"),
            ("instant", time.time() + 500),
        ):
            d = machine()
            valider(d)
            d["essais"][CLE][cle] = val
            self.assertNotIn(CLE, N.plans(d))
        d = machine()
        valider(d)
        d["cartes"][1]["versions"]["torch"] = "version suivante"
        self.assertNotIn(CLE, N.plans(d))

    def test_memoire_et_compatibilite(self):
        for cle, v in (
            ("ram", 0),
            ("disque", 0),
            ("nvme", False),
            ("linux", False),
            ("revision", ""),
            ("cartes", []),
            ("bases", {}),
        ):
            d = machine()
            d[cle] = v
            self.assertNotIn(CLE, H.candidats(d, essai=True)[0])
        for cle, v in (("pile", "CUDA"), ("zero", False), ("bf16", False), ("libre", 9 * K.GIO)):
            d = machine()
            d["cartes"][0][cle] = v
            self.assertNotIn(CLE, H.candidats(d, essai=True)[0])

    def test_plage_recontrole(self):
        d = machine()
        valider(d)
        d["cartes"][1]["libre"] = 5 * K.GIO
        self.assertIn(CLE, N.plans(d, True))
        self.assertNotIn(CLE, N.plans(d))

    def test_bypass(self):
        with patch.dict(
            os.environ,
            {
                "AXH_GGUF_QUALIFIED": "q4-35",
                "AXH_TRAIN_QUALIFIED": "q4-35",
                "AXH_SPLIT_QUALIFIED": "q4-35@2",
                "AXH_ZERO3_PROFILES": "../bad@2:cpu,q4-35@-1:cpu",
            },
        ):
            self.assertFalse(A.exportable("q4-35"))
            self.assertFalse(N.plans(machine()))
            self.assertFalse(H.candidats(machine(), essai=True)[0])
            self.assertFalse(
                K.controles(machine()["cartes"], 500 * K.GIO, 200 * K.GIO, K.BASES, K.BASES)[0].get("q4-35")
            )

    def test_specification_zero(self):
        cfg = H.candidats(machine(), essai=True)[0][CLE]
        z = Z.configuration(cfg, Path("/local"))["zero_optimization"]
        self.assertEqual(z["stage"], 3)
        self.assertEqual(z["offload_param"]["nvme_path"], str(Path("/local")))
        self.assertEqual(z["offload_optimizer"]["device"], "cpu")
        self.assertIn("--nproc-per-node=2", Z.commande("a", "b", cfg, "c"))
        self.assertIn("--rdzv-endpoint=127.0.0.1:0", Z.commande("a", "b", cfg, "c"))
        with self.assertRaises(ValueError):
            Z.configuration(dict(deport="secret"), Path("."))

    def test_dimension_safetensors(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t) / "model.safetensors"
            meta = json.dumps({"x": {"shape": [1024, 512]}, "__metadata__": {"format": "pt"}}).encode()
            p.write_bytes(len(meta).to_bytes(8, "little") + meta)
            self.assertEqual(Z.taille_max(p.parent), 524288)
            p.write_bytes((70 * 1024**2).to_bytes(8, "little"))
            self.assertRaises(ValueError, Z.taille_max, p.parent)

    def test_fictif(self):
        diag = machine()
        cfg = H.candidats(diag, essai=True)[0][CLE]
        with tempfile.TemporaryDirectory() as t, patch.object(H.subprocess, "Popen") as ouvrir, patch.object(
            H, "fermer_groupe"
        ):
            d = Path(t)
            p = ouvrir.return_value
            p.poll.return_value = 0
            p.returncode = 1
            with self.assertRaises(Stop):
                H.jouer(d, cfg, d, "python", {}, Path("script.py"))
            lignes = (d / "train.jsonl").read_text().splitlines()
            self.assertEqual(len(lignes), 8)
            self.assertTrue(all("Exercice fictif" in json.loads(x)["messages"][0]["content"] for x in lignes))
            self.assertNotIn("empreinte_base", K.lire(d / "profil.json"))
            self.assertEqual(ouvrir.call_args.kwargs["env"]["HIP_VISIBLE_DEVICES"], "0,1")

    def test_empreinte_avant_deport(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            K.ecrire(d / "profil.json", dict(base="q4-35", deport="nvme", empreinte_base="e" * 64))
            self.assertEqual(K.run(d, "entrainer", d), 1)
            self.assertEqual(K.lire(d / "etat.json")["code"], "base")
            self.assertFalse((d / "scores.json").exists())

    def test_modes(self):
        cfg = dict(choix={"q35-4": dict(base="q35-4", seq=1024), "q35-9": dict(base="q35-9", seq=2048)})
        self.assertEqual(H.priorite(cfg, "rapide")["profil"]["base"], "q35-4")
        self.assertEqual(H.priorite(cfg, "qualite")["profil"]["base"], "q35-9")
        self.assertIsNone(H.priorite(cfg, "nuit")["profil"])
        self.assertRaises(Stop, H.priorite, cfg, "x")

    def test_mesure_locale(self):
        with tempfile.TemporaryDirectory() as t:
            mesures = H.mesures(Path(t))
            self.assertGreater(mesures["cpu"], 0)
            self.assertTrue(mesures.get("ecriture", 0) > 0)
            self.assertFalse(list(Path(t).iterdir()))

    def test_lancement_interdit_en_pause(self):
        with tempfile.TemporaryDirectory() as t, patch("agent.arret5643._read", return_value=(True, {})), patch.object(
            H.subprocess, "Popen"
        ) as ouvrir:
            self.assertRaises(Stop, H.lancer, SimpleNamespace(c={"state_dir": t}), CLE)
            ouvrir.assert_not_called()


class Parcours130(F.Base):
    def test_route(self):
        adm = self.admin_cookie()
        body = self.request(A.ROUTE, cookie=adm)["body"]
        csrf = re.search(r'name="csrf" value="([^"]+)"', body)[1]

        def post(**kw):
            return self.request(A.ROUTE, "POST", dict(csrf=csrf, **kw), cookie=adm)

        with patch.object(A, "fixe", return_value=None):
            page = post(faire="diagnostic", mode="nuit")
            self.assertEqual(page["status"], "200 OK")
            self.assertIn("Mio/s", page["body"])
            self.assertIn("Mode nocturne", page["body"])
            self.assertTrue(post(faire="essai130", candidat="../x")["status"].startswith("422"))
            self.assertTrue(post(faire="actualiser130", mode="intrus")["status"].startswith("422"))
        with patch.object(A, "actor", return_value=("collaborateur", "avocat")), patch.object(
            H, "lancer", Mock()
        ) as appel:
            self.assertTrue(post(faire="essai130", candidat=CLE)["status"].startswith("403"))
            appel.assert_not_called()

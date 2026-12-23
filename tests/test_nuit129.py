from datetime import datetime
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import time
from unittest import TestCase
from unittest.mock import patch, Mock
from zoneinfo import ZoneInfo
from agent import atelier129 as A, calcul129 as K, nuit129 as N
from agent.common import Stop


def sim(*libres):
    cartes = [
        dict(nom=f"GPU {i}", pile="ROCm", bf16=True, libre=v * K.GIO, total=max(16, v) * K.GIO, index=i)
        for i, v in enumerate(libres)
    ]
    return dict(cartes=cartes, bases=K.BASES, ram=64 * K.GIO, disque=110 * K.GIO)


@patch.dict(os.environ, {"AXH_TRAIN_QUALIFIED": "q35-9,q35-4", "AXH_SPLIT_QUALIFIED": "q35-9@2,q35-9@3,granite-8@4"})
class Nuit(TestCase):
    def test_adaptation(self):
        self.assertEqual(N.plans(sim()), {})
        self.assertEqual(set(N.plans(sim(15))), {"q35-4"})
        self.assertIn("q35-9", N.plans(sim(30)))
        self.assertIn("q35-9@3", N.plans(sim(10, 11, 12)))
        self.assertIn("granite-8@4", N.plans(sim(10, 11, 12, 12)))
        self.assertNotIn("q35-9@2", N.plans(sim(10, 11, 12)))
        self.assertNotIn("q35-9", N.plans(sim(16, 16)))

    def test_occupation_variable(self):
        d = sim(5, 15)
        self.assertIn("q35-9@2", N.plans(d, True))
        self.assertNotIn("q35-9@2", N.plans(d))
        d["cartes"][0]["pile"] = "CUDA"
        self.assertNotIn("q35-9@2", N.plans(d, True))

    def test_groupes(self):
        d = sim(6, 14, 15)
        cfg = N.plans(d)["q35-9@2"]
        self.assertEqual(cfg["minimum"], 13)
        self.assertEqual(cfg["indices"], [2, 1])
        cfg["pile"] = "ROCm"
        env = {"HIP_VISIBLE_DEVICES": "1,3,7"}
        N.visibilite(env, cfg)
        self.assertEqual(env["HIP_VISIBLE_DEVICES"], "7,3")
        self.assertEqual(env["CUDA_VISIBLE_DEVICES"], "7,3")
        api = Mock()
        K.charger(Path("modele"), cfg, api, Mock())
        args = api.from_pretrained.call_args.kwargs
        self.assertEqual(args["device_map"], "balanced")
        self.assertEqual(args["max_memory"], {0: 12 * K.GIO, 1: 12 * K.GIO})

    def test_repartition(self):
        cfg = N.plans(sim(15, 15))["q35-9@2"]
        model = Mock(hf_device_map={"x": "cuda:0", "y": 1})
        model.parameters.return_value = [
            SimpleNamespace(device=SimpleNamespace(type="cuda", index=i)) for i in range(2)
        ]
        K.repartition(model, cfg)
        for valeur in ("cpu", "disk", 0):
            model.hf_device_map["y"] = valeur
            with self.assertRaises(RuntimeError):
                K.repartition(model, cfg)

    def test_creneau(self):
        z = ZoneInfo("Europe/Paris")
        for h in (1, 12, 23):
            now = datetime(2026, 12, 22, h, 30, tzinfo=z).timestamp()
            a, b, _ = N.plage(z, "23:00", "06:00", now)
            self.assertEqual(b - a, 7 * 3600)
            self.assertEqual(a <= now < b, h != 12)
        for a, b in (("25:10", "00:00"), ("02:00", "02:00"), ("23:00", "02:15")):
            with self.assertRaises(Stop):
                N.plage(z, a, b, datetime(2026, 3, 28, 12, tzinfo=z).timestamp())

    def test_pause(self):
        with patch.object(K, "lire", return_value=dict(par="cabinet", dossiers=[], sources=["corrections"])), patch(
            "agent.arret5643._read", return_value=(True, {})
        ):
            with self.assertRaisesRegex(Stop, "pause"):
                N.autorisation(SimpleNamespace(c={"state_dir": "exemple"}), Path("."))

    def test_planifier_annuler_et_expirer(self):
        with tempfile.TemporaryDirectory() as t, patch.object(A, "diagnostic", return_value=sim(6, 5)), patch.object(
            A, "revalider"
        ), patch("agent.juridiction56120.zone", return_value=ZoneInfo("Europe/Paris")):
            d = Path(t) / "atelier129" / ("a" * 24)
            d.mkdir(parents=True)
            K.ecrire(d / "etat.json", dict(phase="pret"))
            K.ecrire(d / "fiche.json", dict(tailles=dict(train=12, test=2)))
            desk = SimpleNamespace(c={"state_dir": t}, audit=Mock())
            data = dict(faire="programmer", debut="23:00", fin="06:00", plan="q35-9@2")
            with self.assertRaises(Stop):
                N.programmer(desk, d, dict(data, plan="q35-9@9"))
            N.programmer(desk, d, data)
            st = K.lire(d / "etat.json")
            self.assertEqual(st["phase"], "planifie")
            N.programmer(desk, d, dict(faire="deprogrammer"))
            with self.assertRaises(Stop):
                A.lancer(desk, d, "entrainer", st["plan"], nuit=st)
            K.ecrire(d / "etat.json", dict(st, debut=0, fin=1))
            N.tick(desk)
            self.assertEqual(K.lire(d / "etat.json")["phase"], "pret")
            self.assertFalse((d / "profil.json").exists())

    def test_depart_differe(self):
        import sys

        with tempfile.TemporaryDirectory() as t, patch.object(A, "diagnostic", return_value=sim(15, 14)), patch.object(
            A, "revalider"
        ), patch.object(N, "autorisation"), patch.object(A, "bases", return_value={"q35-9": Path(t)}), patch.dict(
            os.environ, {"AXH_TRAIN_PYTHON": sys.executable}
        ), patch.object(A.subprocess, "Popen") as ouvrir:
            d = Path(t) / "atelier129" / ("b" * 24)
            d.mkdir(parents=True)
            K.ecrire(
                d / "etat.json", dict(phase="planifie", plan="q35-9@2", debut=time.time() - 60, fin=time.time() + 3600)
            )
            K.ecrire(d / "fiche.json", dict(tailles=dict(train=12, test=2)))
            desk = SimpleNamespace(c={"state_dir": t}, audit=Mock())
            ouvrir.return_value.pid = 10
            ouvrir.return_value.wait.side_effect = lambda **kw: K.ecrire(d / "etat.json", dict(phase="termine"))
            N.tick(desk)
            for _ in range(200):
                if not (d.parent / "calcul.lock").exists():
                    break
                time.sleep(0.02)
            N.tick(desk)
            ouvrir.assert_called_once()
            self.assertEqual(ouvrir.call_args.kwargs["env"]["HIP_VISIBLE_DEVICES"], "0,1")
            self.assertEqual(K.lire(d / "etat.json")["phase"], "termine")

    def test_hors_creneau(self):
        with tempfile.TemporaryDirectory() as t, patch.object(K, "apprendre") as calcul:
            d = Path(t)
            K.ecrire(d / "profil.json", {"fin": time.time() - 10})
            K.run(d, "entrainer", d)
            calcul.assert_not_called()
            self.assertEqual(K.lire(d / "etat.json")["phase"], "annule")

"""Contrôles du sélecteur v2. Aucune dépendance ML ni donnée client."""

import os
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch, Mock
from types import SimpleNamespace
from agent import atelier129 as A, calcul129 as K
from agent.common import Stop


def simule(gios=(15, 15), bf=True, ram=48, disque=110, installes=K.BASES, permis=None):
    gpu = [dict(nom="carte", libre=x * K.GIO, index=i, bf16=bf) for i, x in enumerate(gios)]
    choix, refus = K.controles(
        gpu,
        disque * K.GIO,
        ram * K.GIO,
        installes,
        permis if permis is not None else set(K.CAT) - {"standard", "leger"},
    )
    return dict(choix=choix, refus=refus, profil=next(iter(choix.values()), None))


class Catalogue(TestCase):
    def test_deux_cartes(self):
        diag = simule()
        self.assertEqual(diag["profil"]["base"], "q35-4")
        self.assertEqual(set(diag["choix"]), {"q35-4", "q35-2", "ministral-3", "granite-3", "gemma-e2b"})
        for k in ("q35-9", "granite-8", "ministral-8"):
            self.assertIn("une carte", diag["refus"][k])

    def test_grande_carte(self):
        d = simule((10, 26))
        self.assertEqual(d["profil"]["base"], "q35-9")
        self.assertEqual(d["profil"]["gpu"], 1)
        self.assertIn("ministral-8", d["choix"])
        self.assertIn("granite-8", d["choix"])

    def test_cartes_mixtes(self):
        c, _ = K.controles(
            [dict(libre=30 * K.GIO, bf16=False, index=0, nom="A"), dict(libre=12 * K.GIO, bf16=True, index=1, nom="B")],
            100 * K.GIO,
            48 * K.GIO,
            K.BASES,
            ["q35-4", "q35-9"],
        )
        self.assertEqual(list(c), ["q35-4"])
        self.assertEqual(c["q35-4"]["gpu"], 1)

    def test_garde_fous(self):
        for d in [
            simule(()),
            simule(bf=False),
            simule(ram=5),
            simule(disque=4),
            simule(installes=[]),
            simule(permis=[]),
        ]:
            self.assertFalse(d["choix"])
            self.assertIsNone(d["profil"])

    def test_choix_manuel_recontrole(self):
        self.assertEqual(A.selection(simule(), "granite-3")["base"], "granite-3")
        for valeur in ("granite-3", "../base", "qwen4:35b-a3b", ""):
            with self.assertRaises(Stop):
                A.selection(simule((8, 8)), valeur)

    def test_ancien_sur_demande(self):
        self.assertFalse(simule(bf=False)["choix"])
        self.assertEqual(simule(bf=False, permis=["leger"])["profil"]["base"], "leger")

    def test_export_distinct(self):
        with patch.dict(os.environ, {"AXH_TRAIN_QUALIFIED": "q35-4, inconnu", "AXH_GGUF_QUALIFIED": "granite-3"}):
            self.assertFalse(A.exportable("q35-4"))
            self.assertTrue(A.exportable("granite-3"))
            self.assertEqual(A.autorises("AXH_TRAIN_QUALIFIED"), {"q35-4"})

    def test_affichage(self):
        d = simule()
        page = A.catalogue(d) + A.radios(d)
        self.assertEqual(page.count('name="attendu"'), 5)
        self.assertEqual(page.count(" checked"), 1)
        for nom in ("Ministral", "Granite", "Gemma", "Qwen3.5", "qwen4:35b-a3b", "mistral-small3.2:24b"):
            self.assertIn(nom, page)
        self.assertNotIn('value="q35-9"', page)

    def test_chargeur_bf16(self):
        for k in ("q35-2", "q35-4", "q35-9", "gemma-e2b", "ministral-3", "ministral-8"):
            api = Mock()
            cfg = simule((30,))["choix"][k]
            K.charger(Path("base"), cfg, api, SimpleNamespace(bfloat16="BF16"))
            kw = api.from_pretrained.call_args.kwargs
            self.assertFalse(kw["load_in_4bit"])
            self.assertTrue(kw["load_in_16bit"] and kw["local_files_only"])
            self.assertEqual(kw["dtype"], "BF16")
            self.assertFalse(kw["trust_remote_code"])
            K.adapter(None, cfg, api)
            if k.startswith(("ministral", "gemma")):
                self.assertFalse(api.get_peft_model.call_args.kwargs["finetune_vision_layers"])
        self.assertIsNone(K.chargeur(K.CAT["granite-3"]))

    def test_base_complete(self):
        with tempfile.TemporaryDirectory() as t:
            p = Path(t)
            m = K.CAT["granite-3"]
            K.ecrire(p / "config.json", dict(model_type="granite"))
            K.ecrire(p / "tokenizer_config.json", {})
            K.ecrire(p / "model.safetensors.index.json", {"weight_map": {"a": "x.safetensors", "b": "y.safetensors"}})
            (p / "x.safetensors").write_bytes(b"a")
            self.assertFalse(A.valide(p, m))
            (p / "y.safetensors").write_bytes(b"b")
            self.assertTrue(A.valide(p, m))
            self.assertFalse(A.valide(p, K.CAT["q35-2"]))
            h = K.empreinte_base(p)
            (p / "x.safetensors").write_bytes(b"c")
            self.assertNotEqual(h, K.empreinte_base(p))
            K.ecrire(p / "config.json", dict(model_type="granite", quantization_config={"bits": 4}))
            self.assertFalse(A.valide(p, m))

    def test_refus_base_modifiee(self):
        with tempfile.TemporaryDirectory() as t, patch.object(K, "ollama") as export:
            d = Path(t)
            K.ecrire(d / "profil.json", {"empreinte_base": "ancienne"})
            self.assertEqual(K.run(d, "ollama", d), 1)
            export.assert_not_called()
            self.assertEqual(K.lire(d / "etat.json")["phase"], "echec")

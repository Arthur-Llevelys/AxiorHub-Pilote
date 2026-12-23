"""Parcours WSGI réel et tests hors GPU. Aucun service externe."""

import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch
from agent import atelier129 as A, calcul129 as K, corpus129 as C
from agent.common import Stop
import test_v5648 as F
from test_v56119_unsloth_serveur import Base


class Parcours(F.Base):
    def test_parcours(self):
        admin = self.admin_cookie()

        def req(form=None, **kwargs):
            return self.request(A.ROUTE, "POST" if form else "GET", form, cookie=admin, **kwargs)

        page = req()
        self.assertEqual(page["status"], "200 OK", page["body"][:260])
        self.assertIn("Mon IA entraînée sur mes données", page["body"])
        self.assertIn("atelier129.css", page["body"])
        self.assertIn("no-store", page["headers"]["Cache-Control"])
        self.assertTrue(self.request(A.ROUTE)["status"].startswith("303"))
        self.assertTrue(self.request("/static/atelier129.css", cookie=admin)["status"].startswith("200"))
        csrf = re.search(r'name="csrf" value="([^"]+)"', page["body"])[1]
        post = {"csrf": csrf, "faire": "preparer", "source": "trames"}
        self.assertTrue(req(dict(post, csrf="autre"))["status"].startswith("403"))
        self.assertTrue(req(post, origin=False)["status"].startswith("403"))
        with patch.object(A, "actor", return_value=("collaborateur", "avocat")):
            self.assertTrue(req()["status"].startswith("403"))
        with patch.object(A, "fixe", return_value=None):
            self.assertIn("Unsloth Studio uniquement", req(dict(post, faire="diagnostic"))["body"])
        pre = req(post)
        self.assertEqual(pre["status"], "200 OK", pre["body"][:500])
        chosen = re.search(r'name="garder" value="([^"]+)"', pre["body"])[1]
        sha = re.search(r'name="empreinte" value="([^"]+)"', pre["body"])[1]
        validation = dict(post, faire="valider", empreinte=sha, garder=chosen, accord="oui")
        self.assertTrue(req(dict(validation, accord="non"))["status"].startswith("422"))
        self.assertTrue(req(dict(validation, empreinte="obsolete"))["status"].startswith("422"))
        ok = req(validation)
        self.assertEqual(ok["status"], "303 See Other", ok["body"][:400])
        ident = ok["headers"]["Location"].split("version=")[1]
        self.assertIn("Télécharger les exemples", req(query="version=" + ident)["body"])
        self.assertTrue(req(dict(post, faire="entrainer", version=ident))["status"].startswith("422"))
        export = req(dict(post, faire="studio", version=ident))
        self.assertEqual(export["status"], "200 OK", export["body"][:350])
        self.assertEqual(set(json.loads(export["body"])), {"messages"})
        self.assertIn("attachment", export["headers"]["Content-Disposition"])
        self.assertTrue(req(dict(post, faire="effacer", version=ident, accord="oui"))["status"].startswith("303"))
        self.assertTrue(req(query="version=" + ident)["status"].startswith("404"))

    def test_entree(self):
        admin = self.admin_cookie()
        page = self.request("/parametres", cookie=admin)
        self.assertEqual(page["status"], "200 OK")
        self.assertTrue("/modele-cabinet" in page["body"], "Lien absent dans Paramètres")


class Materiel(unittest.TestCase):
    def test_deux_petites_cartes(self):
        g = [dict(libre=8 * K.GIO, index=i, nom="carte") for i in range(2)]
        self.assertEqual(K.profil(g, 100 * K.GIO, K.BASES)["base"], "leger")
        self.assertIsNone(K.profil(g, 100 * K.GIO, {"standard"}))
        g[1]["libre"] = 15 * K.GIO
        self.assertEqual(K.profil(g, 100 * K.GIO, K.BASES)["gpu"], 1)
        self.assertIsNone(K.profil(g, 2 * K.GIO, K.BASES))
        self.assertIsNone(K.profil([], 100 * K.GIO, K.BASES))

    def test_masquage_perte(self):
        class Tokenizer:
            def apply_chat_template(self, rows, **kw):
                return "".join(x["content"] for x in rows)

            def __call__(self, text, **kw):
                return dict(input_ids=list(text))

        rows = [dict(content="question"), dict(content="ok")]
        self.assertEqual(K.exemple(Tokenizer(), rows, 10)["labels"], [-100] * 8 + ["o", "k"])
        self.assertIsNone(K.exemple(Tokenizer(), rows, 9))

    def test_temoin(self):
        c = {str(i): (str(i // 2), "test", [i]) for i in range(30)}
        jeu = C.partage(c, list(c))
        a, b = [{json.loads(row)["messages"][0] // 2 for row in jeu[k].splitlines()} for k in ("train", "test")]
        self.assertTrue(a and b and not a & b)

    def test_annulation(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "arreter").touch()
            self.assertEqual(K.run(d, "entrainer", d), 0)
            self.assertEqual(K.lire(d / "etat.json")["phase"], "annule")


class Jeux(Base):
    def test_reglages_et_filtrage(self):
        from agent import learning410 as L

        L.save_rule(
            self.desk, "cabinet", "", "document_drafting", "style", "Présenter la recommandation avant les motifs."
        )
        self.desk.setting("test_secret", "PAS_DANS_LE_CORPUS")
        c, _ = C.fabrique(self.desk, ["regles"], [])
        self.assertEqual(len(c), 1)
        self.assertNotIn("PAS_DANS_LE_CORPUS", str(c))
        self.desk.setting("memoire5688:actif", False)
        with self.assertRaises(Stop):
            C.fabrique(self.desk, ["regles"], [])

    def test_sources_et_droits(self):
        c, _ = C.fabrique(self.desk, ["trames"], [], masquer=False)
        data = {"source": ["trames"], "accord": "oui", "garder": list(c), "empreinte": C.empreinte(c)}
        ident = A.sauvegarder(self.desk, "a", data)
        with self.assertRaises(Stop):
            A.version(self.desk, "b", ident)
        d = A.version(self.desk, "a", ident)
        A.revalider(self.desk, d)
        (d / "train.jsonl").write_bytes(b"{}")
        with self.assertRaisesRegex(Stop, "change"):
            A.telecharger(self.desk, d, "studio")

    def test_document(self):
        d = self.desk
        root = self.f.base / "docs129"
        root.mkdir()
        d.c["nextcloud"] = {"local_path": str(root)}
        (root / "exemple.txt").write_text("La consultation commence par une synthèse.", encoding="utf8")
        db = d.db
        db.execute(
            """CREATE TEMP TABLE prepared_items5689(document_id TEXT,matter_id TEXT,kind TEXT,title TEXT,path TEXT,review_state TEXT,lifecycle TEXT)"""
        )
        for i, etat in enumerate(["reviewed", "draft", "reviewed"]):
            db.execute(
                "INSERT INTO prepared_items5689 VALUES(?,?,?,?,?,?,?)",
                (str(i), "D" + str(i), "note", "Exemple", "/exemple.txt", etat, "current"),
            )
        self.assertEqual(C.dossiers(d), ["D0", "D2"])
        self.assertEqual(len(C.fabrique(d, ["livrables"], ["D0"])[0]), 1)
        from agent.membres5650 import set_reserve

        set_reserve(d.c["state_dir"], "D0", ["cabinet"])
        with self.assertRaises(Stop):
            C.fabrique(d, ["livrables"], ["D0"])

    def test_secret_doublon(self):
        def row(n, text):
            return dict(
                type="corrections", source="c" + str(n), dossier="D", nom="note", instruction="Rédige.", sortie=text
            )

        rows = [row(1, "Texte simple."), row(2, "Texte simple."), row(3, "mot de passe fictif.")]
        with patch.dict(C.E.COLLECTEURS, {"corrections": lambda desk: rows}):
            corpus, counts = C.fabrique(self.desk, ["corrections"], [])
        self.assertEqual(len(corpus), 1)
        self.assertEqual(sum(counts.values()), 2)

    def test_cycle_simule(self):
        import time
        import sys
        import os
        from types import SimpleNamespace

        dsk = self.desk

        def ex(i):
            return dict(
                type="corrections",
                source=str(i),
                dossier="D" + str(i),
                nom="note",
                instruction="Rédige.",
                sortie="Texte de démonstration " + str(i) + ".",
            )

        with patch.dict(C.E.COLLECTEURS, {"corrections": lambda desk: [ex(i) for i in range(20)]}):
            corpus, _ = C.fabrique(dsk, ["corrections"], [])
            ident = A.sauvegarder(
                dsk, "a", dict(source=["corrections"], accord="oui", garder=list(corpus), empreinte=C.empreinte(corpus))
            )
            d = A.version(dsk, "a", ident)
            cfg = dict(base="leger", gpu=1, nom="simulation", seq=1024, rang=8, lot=1)
            diag = dict(profil=cfg, cartes=[dict(index=1, pile="ROCm")])

            def popen(args, **kw):
                self.assertEqual(kw["env"]["HIP_VISIBLE_DEVICES"], "1")
                self.assertNotIn("PRIVE_TEST", kw["env"])
                self.assertEqual(kw["env"]["HF_HUB_OFFLINE"], "1")

                def apprendre(path, base, config, etat):
                    self.assertEqual(config["gpu"], 0)
                    (path / "adaptateur.zip").write_bytes(b"simule")
                    return dict(avant=1.2, apres=1.1)

                with patch.object(K, "apprendre", side_effect=apprendre):
                    self.assertEqual(K.run(d, args[3], Path(args[5])), 0)
                return SimpleNamespace(pid=99, wait=lambda: 0)

            with patch.object(A, "diagnostic", return_value=diag), patch.object(
                A, "bases", return_value={"leger": d}
            ), patch.dict(os.environ, {"AXH_TRAIN_PYTHON": sys.executable, "PRIVE_TEST": "factice"}), patch.object(
                A.subprocess, "Popen", side_effect=popen
            ):
                lock = d.parent / "calcul.lock"
                lock.mkdir()
                with self.assertRaisesRegex(Stop, "occupe"):
                    A.lancer(dsk, d, "entrainer")
                lock.rmdir()
                A.lancer(dsk, d, "entrainer")
                for _ in range(200):
                    if not lock.exists():
                        break
                    time.sleep(0.025)
                self.assertFalse(lock.exists())
                self.assertEqual(K.lire(d / "etat.json")["phase"], "termine")
                self.assertTrue(A.gain(d))
                self.assertEqual(b"".join(A.telecharger(dsk, d, "lora")["stream"]), b"simule")
                K.ecrire(d / "scores.json", dict(avant=1, apres=2))
                self.assertFalse(A.gain(d))
                with self.assertRaisesRegex(Stop, "export"):
                    A.lancer(dsk, d, "ollama")

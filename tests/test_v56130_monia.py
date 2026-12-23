"""5.6.130 : « Mon IA entraînée sur mes données » — fond des dossiers, vraies données, parcours simple. Tout est fictif, aucun calcul réel."""

import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from agent import atelier129 as A, calcul129 as K, corpus129 as C, dossiers130 as D, equipement130 as Q, monia130 as S
from agent import lecture131 as L  # noqa: E402
from agent.common import Stop, private_json
import test_v5648 as F
from test_v56119_unsloth_serveur import Base

CARTE = dict(index=1, nom="Carte fictive", pile="ROCm", bf16=True, libre=15 * K.GIO, total=16 * K.GIO, versions={"torch": "x"}, zero=False)
PROSE = "La clause invoquée ne figure pas dans l\u2019exemplaire signé par Camille Fictif, demeurant 3 rue Imaginaire. " * 4


def essai_ok(cartes=(CARTE,), cle="q35-4"):
    return dict(ok=True, conversion=True, signature=Q.signature(cle, list(cartes)), carte="Carte fictive", secondes=1.5)


class Decoupe(unittest.TestCase):
    def test_titres_et_taille(self):
        texte = "CONCLUSIONS\n\nI. Rappel des faits\n%s\nII. Discussion\n%s\nPAR CES MOTIFS\n%s" % (PROSE, PROSE * 12, PROSE)
        blocs = D.decouper(texte)
        titres = [t for t, _ in blocs]
        self.assertEqual(titres[0], "I. Rappel des faits")
        self.assertIn("II. Discussion", titres)
        self.assertEqual(titres[-1], "PAR CES MOTIFS")
        self.assertGreater(titres.count("II. Discussion"), 1)
        self.assertTrue(all(120 <= len(x) <= D.REPONSE_MAX for _, x in blocs))
        # Rien n'est perdu ni répété.
        mots = " ".join(x for _, x in blocs).split()
        self.assertEqual(len(mots), len((PROSE * 14).split()))

    def test_noms_de_fichiers(self):
        for bon in ("Conclusions n° 2", "Assignation référé", "Mise en demeure", "Projet de bail"):
            self.assertTrue(D.ECRITS.search(bon) and not D.ADVERSE.search(bon), bon)
        for mauvais in ("Conclusions adverses", "Pièce n° 4 contrat", "Courrier confrère"):
            self.assertTrue(D.ADVERSE.search(mauvais), mauvais)


class Cartes(unittest.TestCase):
    def test_proposition(self):
        self.assertEqual(Q.proposer([CARTE])[0], "q35-4")
        self.assertEqual(Q.proposer([dict(CARTE, total=8 * K.GIO)])[0], "q35-2")
        self.assertIsNone(Q.proposer([dict(CARTE, total=4 * K.GIO)])[0])
        self.assertEqual(Q.proposer([]), (None, None))

    def test_essai_lie_au_materiel(self):
        with patch.dict(Q._COURANT, {"essais": {"q35-4": essai_ok()}}, clear=True):
            self.assertEqual(Q.qualifies([CARTE]), {"q35-4"})
            self.assertEqual(Q.qualifies([dict(CARTE, nom="Autre carte")]), set())
            self.assertEqual(Q.qualifies([dict(CARTE, versions={"torch": "y"})]), set())
            self.assertEqual(Q.qualifies([]), set())
            self.assertTrue(A.exportable("q35-4"))
            self.assertFalse(A.exportable("q35-9"))

    def test_modeles_figes(self):
        for cle, (revision, fichiers) in Q.MODELES.items():
            self.assertRegex(revision, "^[0-9a-f]{40}$")
            for nom, taille, somme in fichiers:
                self.assertGreater(taille, 0)
                self.assertRegex(somme, "^[0-9a-f]{64}$")
            self.assertTrue(all(x["url"].startswith("https://huggingface.co/Qwen/") for x in Q.elements(cle)))

    def test_installateur_prioritaire(self):
        with patch.dict(Q._COURANT, {"outils": {"AXH_MODELS": "trouve"}}, clear=True):
            with patch.dict(os.environ, {"AXH_MODELS": "pose"}):
                self.assertEqual(Q.valeur("AXH_MODELS"), "pose")
            with patch.dict(os.environ):
                os.environ.pop("AXH_MODELS", None)
                self.assertEqual(Q.valeur("AXH_MODELS"), "trouve")

    def test_unsloth_existant_repris(self):
        with tempfile.TemporaryDirectory() as t:
            foyer = Path(t) / "studio"
            py = foyer / "unsloth_studio" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            py.parent.mkdir(parents=True)
            py.touch()
            llama = Path(t) / "llama.cpp"
            (llama / "build/bin").mkdir(parents=True)
            (llama / "convert_hf_to_gguf.py").touch()
            (llama / "build/bin" / ("llama-quantize.exe" if os.name == "nt" else "llama-quantize")).touch()
            with patch.object(Q, "foyers", return_value=[foyer]):
                self.assertNotIn("AXH_TRAIN_PYTHON", Q.chercher(t))  # sans PyTorch : inutilisable
                torch = foyer / "unsloth_studio" / ("Lib/site-packages/torch" if os.name == "nt" else "lib/python3.13/site-packages/torch")
                torch.mkdir(parents=True)
                (torch / "version.py").touch()
                out = Q.chercher(t)
            self.assertEqual(out["AXH_TRAIN_PYTHON"], str(py))
            self.assertEqual(out["AXH_LLAMA_CPP"], str(llama))

    def test_sonde_isolee(self):
        """Une carte dont le processus s\u2019arrête n\u2019empêche pas de voir l\u2019autre."""
        import types

        faux = types.SimpleNamespace(
            cuda=types.SimpleNamespace(device_count=lambda: 2), version=types.SimpleNamespace(hip="7", cuda=None)
        )
        vus = []

        def lancer(argv, env=None, **kw):
            vus.append(env["HIP_VISIBLE_DEVICES"])
            sortie = b"" if argv[-1] == "0" else b"AXH129=" + json.dumps([dict(CARTE)]).encode()
            return types.SimpleNamespace(stdout=sortie)

        with patch.dict(sys.modules, {"torch": faux}), patch.object(K.subprocess, "run", side_effect=lancer), patch.dict(os.environ):
            for k in ("HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES"):
                os.environ.pop(k, None)
            self.assertEqual([g["index"] for g in K.sonde()], [1])
        self.assertEqual(sorted(vus), ["0", "1"])


class Environnement(unittest.TestCase):
    def test_nom_utilisateur_toujours_transmis(self):
        """Sans lui, PyTorch s'arrête et aucune carte n'est vue."""
        import getpass

        noms = ("USERNAME", "USER", "LOGNAME", "LNAME")
        with patch.dict(os.environ):
            for k in noms:
                os.environ.pop(k, None)
            env = A.environnement()
        with patch.dict(os.environ, env, clear=True):
            self.assertEqual(getpass.getuser(), "axiorhub")


    def test_rythme(self):
        """La mise en route de la carte ne fausse pas la durée annoncée."""
        self.assertEqual(K.rythme([0, 60, 90, 90.5, 91, 91.5, 92]), 0.5)
        self.assertEqual(K.rythme([0, 60, 90, 92, 94, 96, 98], 4), 0.5)
        self.assertEqual(K.rythme([5]), 0)


class TachesCourantes(unittest.TestCase):
    """Entraînée sur les seuls dossiers, l'IA répondait à une demande nouvelle avec les faits d'un autre dossier."""

    def test_reponse_tiree_des_seuls_elements(self):
        import re

        from agent import courant130 as T

        lot = T.exemples(150)
        self.assertEqual(lot, T.exemples(150))
        self.assertEqual(len({json.dumps(x, ensure_ascii=False) for x in lot}), 150)
        self.assertTrue(any(x["messages"][0]["role"] == "system" for x in lot))
        self.assertTrue(any(x["messages"][0]["role"] == "user" for x in lot))
        for x in lot:
            demande, reponse = x["messages"][-2]["content"], x["messages"][-1]["content"]
            self.assertEqual([m["role"] for m in x["messages"][-2:]], ["user", "assistant"])
            for valeur in re.findall(r"\d+ \w+ 20\d\d|\d+ \d{3}", reponse):
                self.assertIn(valeur, demande)
            for nom in T.SOCIETES + T.PERSONNES + T.VILLES:
                if nom in reponse:
                    self.assertIn(nom, demande)
            self.assertNotRegex(demande + reponse, r"[{}]\w[{}]")

    def test_consigne_avant_la_demande(self):
        """Seule la réponse est apprise : ni la consigne ni la demande."""

        class Tok:
            def apply_chat_template(self, msg, tokenize, add_generation_prompt, **k):
                return "".join("<%s>%s" % (m["role"], m["content"]) for m in msg) + ("<assistant>" if add_generation_prompt else "")

            def __call__(self, texte, add_special_tokens):
                return {"input_ids": [ord(c) for c in texte]}

        x = K.exemple(Tok(), [dict(role=r, content=c) for r, c in (("system", "C"), ("user", "D"), ("assistant", "OK"))], 100)
        self.assertEqual("".join(chr(n) for n in x["labels"] if n != -100), "OK")


class ImportOllama(unittest.TestCase):
    """Faux serveur Ollama : version, import, puis réponse réelle exigée avant d'annoncer l'IA prête."""

    def importer(self, version="0.34.2", reponse="Bonjour", creer=0):
        import subprocess

        appels = []

        def api(route, corps=None, delai=0):
            if route == "/api/version":
                return dict(version=version)
            if reponse is None:
                raise OSError("500")
            return dict(message=dict(content=reponse))

        def commande(d, *args):
            appels.append(args[1:3])
            if args[1] == "create" and creer:
                raise subprocess.CalledProcessError(1, "ollama")

        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "cabinet.gguf").write_bytes(b"GGUF")
            with patch.object(K, "_api", side_effect=api), patch.object(K, "commande", side_effect=commande), patch.dict(os.environ, AXH_OLLAMA="ollama"):
                out = K.ollama(d, None, dict(base="q35-4"), lambda *a: None)
            modelfile = (d / "Modelfile").read_text("utf8") if (d / "Modelfile").exists() else ""
        return out, appels, modelfile

    def test_import_verifie(self):
        out, appels, modelfile = self.importer()
        self.assertTrue(out["modele"].startswith("axh-cabinet-") and out["gguf"])
        self.assertIn("RENDERER qwen3.5\nPARSER qwen3.5", modelfile)
        self.assertEqual([a for a, _ in appels], ["create"])

    def test_version_trop_ancienne(self):
        out, appels, modelfile = self.importer(version="0.22.0")
        self.assertEqual((out, appels, modelfile), (dict(gguf=True, code="ollama_ancien130"), [], ""))

    def test_refus_puis_nouvel_essai_possible(self):
        for kw in (dict(reponse=None), dict(reponse=" "), dict(creer=1)):
            out, appels, modelfile = self.importer(**kw)
            self.assertEqual((out, modelfile), (dict(gguf=True, code="ollama_refus130"), ""))
            self.assertEqual("rm" in [a for a, _ in appels], not kw.get("creer"))
        for code in ("ollama_ancien130", "ollama_refus130"):
            self.assertIn(code, S.MSG)


class Dossiers(Base):
    def setUp(self):
        super().setUp()
        from agent.common import load_matters

        self.mid = load_matters(self.desk.c)[0]["id"]
        self.m = load_matters(self.desk.c)[0]
        racine = self.f.base / "cabinet130"
        dossier = racine / str(self.m["path"]).strip("/")
        dossier.mkdir(parents=True)
        self.desk.c["nextcloud"] = dict(self.desk.c["nextcloud"], local_path=str(racine))
        for nom in ("Conclusions n° 1.docx", "Conclusions adverses.docx", "Facture.docx"):
            (dossier / nom).write_bytes(b"fictif")
        self.texte = "I. Rappel des faits\n%s\nII. Sur la garantie\n%s" % (PROSE, PROSE.replace("clause", "garantie") * 6)
        p = patch.object(C.E, "texte_livrable", side_effect=lambda nom, brut: self.texte)
        p.start()
        self.addCleanup(p.stop)
        self.desk.db.executescript(
            """CREATE TABLE IF NOT EXISTS dossier_parties5697(id TEXT PRIMARY KEY, dossier_id TEXT, nom TEXT, nom_norm TEXT, role TEXT,
            courriel TEXT DEFAULT \'\', contact_id TEXT DEFAULT \'\', cree_le TEXT)"""
        )
        self.desk.db.execute(
            "INSERT INTO dossier_parties5697(id,dossier_id,nom,nom_norm,role,courriel,cree_le) VALUES(?,?,?,?,?,?,?)",
            ("p1", self.mid, "Camille Fictif", "camille fictif", "client", "camille@exemple.test", "2026-01-01"),
        )

    def jeu(self):
        return S.rassembler(self.desk, [self.mid])

    def test_fond_et_vraies_donnees(self):
        corpus, _, groupes = self.jeu()
        tout = json.dumps([x[2] for x in corpus.values()], ensure_ascii=False)
        self.assertIn("Camille Fictif", tout)
        self.assertIn("camille@exemple.test", tout)
        self.assertIn("II. Sur la garantie", tout)
        noms = {g["nom"] for g in groupes.values()}
        self.assertIn("Conclusions n° 1", noms)
        self.assertFalse(noms & {"Conclusions adverses", "Facture"})

    def test_mot_de_passe_jamais_appris(self):
        self.texte = "I. Accès\n%s\nMot de passe : Tournesol42\nII. Suite\n%s" % (PROSE, PROSE.replace("clause", "suite"))
        corpus, exclus, _ = self.jeu()
        self.assertNotIn("Tournesol42", str(corpus))
        self.assertGreaterEqual(sum(exclus.values()), 1)

    def test_faits_valides_seulement(self):
        with patch.object(D, "_lignes", side_effect=lambda desk, sql, args=(): self._memoire(sql)):
            faits = D.faits(self.desk, self.mid)
            fiche = D.fiche(self.desk, self.mid, "Affaire fictive")
        self.assertEqual(faits, ["Le 04/03/2025 : Livraison : douze chaises manquantes."])
        reponses = " ".join(x["sortie"] for x in fiche)
        self.assertIn("Motif : preuve faible", reponses)
        self.assertIn("écartés", " ".join(x["instruction"] for x in fiche))

    def _memoire(self, sql):
        if "legal_memory_records" in sql:
            self.assertIn("'validated','pinned'", sql)
            return [("Livraison", "douze chaises manquantes.", "2025-03-04")]
        if "d51_cabinet_decisions" in sql:
            self.assertIn("status='active'", sql)
            return [("argument_abandonne", "Nullité", "Ne pas soulever la nullité.", "preuve faible")]
        return []

    def test_constitution_et_controle(self):
        self.texte = "\n".join("%d. Moyen numéro %d\n%s" % (i, i, PROSE.replace("clause", "clause %d" % i)) for i in range(1, 15))
        corpus, _, groupes = self.jeu()
        with self.assertRaisesRegex(Stop, "selection"):
            S.constituer(self.desk, "cabinet", dict(dossier=[self.mid], empreinte=C.empreinte(corpus)))
        with self.assertRaisesRegex(Stop, "change"):
            S.constituer(self.desk, "cabinet", dict(dossier=[self.mid], empreinte="x", groupe=list(groupes)))
        ident = S.constituer(self.desk, "cabinet", dict(dossier=[self.mid], empreinte=C.empreinte(corpus), groupe=list(groupes)))
        d = A.version(self.desk, "cabinet", ident)
        fiche = K.lire(d / "fiche.json")
        self.assertEqual((fiche["simple"], fiche["masquer"], fiche["passes"]), (True, False, S.PASSES))
        train = set((d / "train.jsonl").read_bytes().splitlines())
        test = set((d / "test.jsonl").read_bytes().splitlines())
        self.assertTrue(test and train and test.isdisjoint(train))
        A.revalider(self.desk,d)
        # Un écrit modifié après la relecture ou devenu réservé bloque le calcul.
        avant = self.texte
        self.texte = "I. Autre\n" + PROSE
        with self.assertRaisesRegex(Stop, "change"):
            A.revalider(self.desk,d)
        self.texte = avant
        from agent.membres5650 import set_reserve

        set_reserve(self.desk.c["state_dir"], self.mid, ["cabinet"])
        with self.assertRaisesRegex(Stop, "change"):
            A.revalider(self.desk, d)

    def test_questions_variees(self):
        """Un même fait est demandé de plusieurs manières, chaque réponse nomme son dossier et rappelle l'essentiel."""
        noms = D.appellations(self.desk)[self.mid]
        fiche = D.fiche(self.desk, self.mid, noms[0])
        adverse = next(x for x in fiche if x["instruction"].endswith("Qui est le client ?"))
        self.assertTrue(adverse["sortie"].startswith("Dossier %s. Client : Camille Fictif" % noms[0]))
        self.assertIn("Camille Fictif", noms)
        demandes = D.questions(adverse["instruction"], noms)
        self.assertEqual((len(demandes), demandes[0]), (5, adverse["instruction"]))
        self.assertTrue(any("Camille Fictif" in x for x in demandes[1:]))
        self.assertEqual(D.questions("Rédige un courrier.", noms), ["Rédige un courrier."])

    def test_tables_par_bureau(self):
        """Deux bureaux ne partagent jamais la clé des tables déjà créées, même si Python réutilise l'adresse d'une connexion."""
        from agent.desk import _schema_key

        self.assertEqual(self.desk._schema_key, _schema_key(self.desk.c))
        self.assertIsNotNone(self.desk._schema_key)

    def test_question_sur_un_dossier_jamais_appris(self):
        """L'IA répond même sur un dossier inconnu : c'est AxiorHub qui avertit."""
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "fiche.json").write_text(json.dumps({"dossiers": [self.mid]}), "utf8")
            self.assertTrue(S.dossier_reconnu(self.desk, d, "Que demande Camille FICTIF ?"))
            for q in ("Contre qui plaide Wilfrid Ignoré ?", "Quel est le montant du dossier ?", ""):
                self.assertFalse(S.dossier_reconnu(self.desk, d, q), q)
            page = S._service(self.desk, d, dict(modele="axh-cabinet-x", gguf=True), ("Et Wilfrid Ignoré ?", "Il doit 3 euros."), lambda *a, **k: "")[1]
            self.assertIn("peut être entièrement inventée", page)

    def test_import_au_cabinet_seulement(self):
        """L'IA entraînée contient des données de clients : jamais envoyée à un Ollama situé sur internet."""
        with patch.object(A, "outils", return_value=True):
            for url, admis in (("", 1), ("http://127.0.0.1:11434", 1), ("http://192.168.1.20:11434", 1), ("https://ia.example.test", 0), ("http://8.8.8.8:11434", 0)):
                self.desk.c["ollama"] = dict(url=url)
                self.assertEqual(A.importable(self.desk), bool(admis), url)
            with self.assertRaisesRegex(Stop, "ollama_distant130"):
                A.adresse_ollama(self.desk)
            with tempfile.TemporaryDirectory() as t:
                page = S._service(self.desk, Path(t), dict(gguf=True), None, lambda *a, **k: "")[1]
        self.assertIn("hors du cabinet", page)

    def test_essai_arrete_pendant_une_pause(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "etat.json").write_text('{"phase": "termine", "modele": "axh-cabinet-x"}', "utf8")
            with patch("agent.arret5643.before_model_call", side_effect=Stop("ia_en_pause")), patch.object(S, "_ollama") as appel:
                with self.assertRaisesRegex(Stop, "ia_en_pause"):
                    S.essayer(self.desk, d, "Que demande Camille FICTIF ?")
            appel.assert_not_called()
        self.assertIn("pause", S.message("ia_en_pause"))
        self.assertEqual(S.message("code_inconnu_xyz"), A.MSG["illisible"])

    def test_fiche_a_lire(self):
        """5.6.131 : la fiche exacte part avec la question ; trop longue, elle garde les lignes utiles ; un témoin reste posé de mémoire."""
        nom = D.noms(self.desk)[self.mid]
        fiche = D.fiche_a_lire(self.desk, self.mid, nom)
        self.assertTrue(fiche.startswith("Fiche du dossier %s :" % nom))
        self.assertIn("Client : ", fiche)
        self.assertNotIn("dossier en bref", fiche)
        self.assertIn("Avocat de la partie adverse : non renseigné", fiche)
        courte = D.fiche_a_lire(self.desk, self.mid, nom, "Que demande le client ?", 280)
        self.assertIn("client", courte.casefold())
        self.assertLess(len(courte), 280 + len(nom) + 30)
        self.assertEqual(D.nommes(self.desk, "Que demande Camille FICTIF ?"), [self.mid])
        self.assertEqual(D.nommes(self.desk, "Que demande Camille FICTIF ?", {self.mid}), [])
        self.assertEqual(D.nommes(self.desk, "Quel est le délai du dossier ?"), [])
        recu = []
        with tempfile.TemporaryDirectory() as t:
            d = Path(t)
            (d / "etat.json").write_text('{"phase": "termine", "modele": "axh-cabinet-x"}', "utf8")
            (d / "fiche.json").write_text(json.dumps({"dossiers": [self.mid]}), "utf8")
            (d / "test.jsonl").write_text(json.dumps({"messages": [{"role": "user", "content": "Témoin ?"}, {"role": "assistant", "content": "R"}]}) + "\n", "utf8")
            with patch("agent.arret5643.before_model_call"), patch("agent.atelier129.revalider"), patch("agent.data_policy5689.exiger"), patch.object(S, "_ollama") as service:
                service.return_value.json.side_effect = lambda m, u, c: recu.append(c["messages"][0]["content"]) or dict(message=dict(content="Oui."), done=True)
                S.essayer(self.desk, d, "Que demande Camille FICTIF ?")
                S.essayer(self.desk, d, "", 0)
        self.assertTrue(recu[0].startswith("Fiche du dossier"))
        self.assertIn(L.CONSIGNE, recu[0])
        self.assertTrue(recu[0].endswith("Question : Que demande Camille FICTIF ?"))
        self.assertEqual(recu[1], "Témoin ?")

    def test_lectures_de_fiche(self):
        """5.6.131 : l'IA apprend à répondre d'après la fiche, ou à dire que la fiche ne le dit pas ; jamais avec un nom du cabinet."""
        lot = [x["messages"] for x in L.exemples(120)]
        self.assertEqual(len(lot), 120)
        self.assertEqual(lot, [x["messages"] for x in L.exemples(120)])
        absents = [m for m in lot if m[1]["content"] == L.ABSENT]
        self.assertEqual(len(absents), 24)
        for demande, reponse in ((m[0]["content"], m[1]["content"]) for m in lot):
            self.assertNotRegex(demande + reponse, r"\{\w\}")
            self.assertIn(L.CONSIGNE, demande)
            self.assertLess(len(reponse), 200)
            if reponse != L.ABSENT:                                          # la réponse est vraiment dans la fiche
                fiche = " ".join(re.findall(r"\w+", demande.split("\n\n")[0].casefold()))
                self.assertIn(" ".join(re.findall(r"\w+", reponse.replace(", partie adverse", "").casefold())[-2:]), fiche, reponse)
        self.assertNotIn("Courtemanchon", json.dumps(L.exemples(60, ["Dossier COURTEMANCHON - X"]), ensure_ascii=False))

    def test_nom_de_famille(self):
        for nom, court in (("Vasseline Ormeau", "Ormeau"), ("ORMEAU Vasseline", "ORMEAU"), ("société Tilleuls Bleus", ""), ("Ormeau", ""), ("SCI LAVOIR", "")):
            self.assertEqual(D.nom_famille(nom), court)

    def test_dossier_en_bref(self):
        ex = [(dict(sortie="Dossier X. A%d." % i), "A%d." % i) for i in range(3)]
        D._rappeler(ex)
        self.assertTrue(all(x["sortie"].endswith("Le dossier en bref :\n- A0.\n- A1.\n- A2.") for x, _ in ex))
        long = [(dict(sortie="x" * 1990), "y" * 200) for _ in range(9)]
        D._rappeler(long)
        self.assertTrue(all(len(x["sortie"]) <= D.REPONSE_MAX for x, _ in long))

    def test_dossiers_jamais_appris(self):
        out = S.ignorances(["Affaire TRESSAGUE"], 40)
        self.assertEqual(len(out), 40)
        textes = [x["messages"][0]["content"] for x in out]
        self.assertFalse([x for x in textes if "Tressague" in x])
        self.assertGreater(len({x.split()[0] for x in textes}), 2)
        self.assertGreater(len({x["messages"][1]["content"] for x in out}), 20)
        self.assertEqual(len(set(textes)), 40)
        poses = [x["messages"][0]["content"] for x in S.ignorances([], 90, {"Qui est la partie adverse ?", "Quels arguments le cabinet retient-il ?"})]
        self.assertGreater(sum("adversaire" in x or "partie adverse" in x for x in poses), 5)      # 5.6.131 : mêmes tournures que les vrais dossiers
        self.assertGreater(sum("plaide le cabinet" in x or "arguments" in x for x in poses), 3)
        self.assertTrue(all("pas appris" in x["messages"][1]["content"] for x in out))

    def test_limites(self):
        with self.assertRaisesRegex(Stop, "aucun130"):
            S.rassembler(self.desk, [])
        with self.assertRaisesRegex(Stop, "trop130"):
            S.rassembler(self.desk, [str(i) for i in range(S.DOSSIERS_MAX + 1)])
        with self.assertRaises(Stop):
            S.rassembler(self.desk, ["inconnu"])

    def test_service_et_retour(self):
        from agent import choix_modele56109 as X

        root = A.racine(self.desk)
        d = root / ("a" * 24)
        d.mkdir(parents=True)
        modele = "axh-cabinet-" + d.name
        private_json(d / "etat.json", dict(phase="termine", modele=modele))
        with patch.object(X, "_installes", return_value=[modele + ":latest"]):
            avant = X.lire(self.desk.c)["fonctions"]
            S.utiliser(self.desk, "cabinet", d)
            self.assertEqual(S.en_service(self.desk), modele)
            S.revenir(self.desk, "cabinet")
        self.assertEqual(S.en_service(self.desk), "")
        apres = X.lire(self.desk.c)["fonctions"]
        for p in S._fonctions(self.desk):
            self.assertEqual((apres.get(p) or {}).get("modele", ""), (avant.get(p) or {}).get("modele", ""))

    def test_enchainement(self):
        d = A.racine(self.desk) / ("b" * 24)
        d.mkdir(parents=True)
        private_json(d / "fiche.json", dict(simple=True))
        private_json(d / "etat.json", dict(phase="termine"))
        private_json(d / "scores.json", dict(avant=2.0, apres=0.5))
        with patch.object(A, "lancer") as lancer, patch.object(A, "outils", return_value=True):
            S.enchainer(self.desk.c, d)
            self.assertEqual(lancer.call_args.args[2], "ollama")
        with patch.object(A, "lancer") as lancer, patch.object(A, "outils", return_value=False):
            S.enchainer(self.desk.c, d)
            self.assertEqual(lancer.call_args.args[2], "convertir")
        private_json(d / "scores.json", dict(avant=1.0, apres=1.5))
        with patch.object(A, "lancer") as lancer:
            S.enchainer(self.desk.c, d)
            lancer.assert_not_called()
        self.assertEqual(K.lire(d / "etat.json")["code"], "gain130")


class Preparation(Base):
    def setUp(self):
        super().setUp()
        self.desk.c["moteur56118_version"] = "poste"
        p = patch("agent.pause5629.checkpoint")
        p.start()
        self.addCleanup(p.stop)

    def preparer(self, calcul=None, cartes=(CARTE,), ram=40):
        from agent import installation_moteur56118 as I

        etapes = []

        def calculer(d, mode, base, env, verifier):
            etapes.append((mode, len((d / "train.jsonl").read_bytes().splitlines()), env["HIP_VISIBLE_DEVICES"]))
            if calcul:
                raise Stop(calcul)
            return dict(phase="termine", secondes=48, pics=[9 * K.GIO])

        with patch.object(Q, "chercher", return_value={"AXH_TRAIN_PYTHON": sys.executable, "AXH_MODELS": str(self.f.base)}), patch.object(
            A, "diagnostic", return_value=dict(cartes=list(cartes))
        ), patch.object(Q, "_calculer", side_effect=calculer), patch.object(A, "convertisseur", return_value=True), patch.object(
            A, "disponible", return_value=ram * K.GIO
        ), patch.object(
            A, "bases", side_effect=lambda: {"q35-4": self.f.base} if telecharge else {}
        ), patch.object(I, "telecharger", side_effect=lambda rac, el, v, p: telecharge.append(el["nom"])), patch.object(
            I, "_espace_libre", return_value=500 * K.GIO
        ), patch.object(I, "telechargement_permis", return_value=(True, "")), patch.dict(os.environ):
            for k in ("HIP_VISIBLE_DEVICES", "CUDA_VISIBLE_DEVICES", "AXH_TRAIN_PYTHON"):
                os.environ.pop(k, None)
            telecharge = []
            try:
                return Q.job(self.desk, {}), etapes, telecharge
            finally:
                self.etapes = etapes

    def test_memoire_vive_insuffisante(self):
        """La conversion prend jusqu'à 16 Go : on le dit avant de saturer l'ordinateur."""
        with self.assertRaisesRegex(Stop, "^ram$"):
            self.preparer(ram=12)
        self.assertEqual([m for m, *_ in self.etapes], ["entrainer"])
        self.assertIn("Fermez les autres logiciels", S.message(Q.lire(self.desk.c["state_dir"])["erreur"]))

    def test_un_bouton(self):
        out, etapes, fichiers = self.preparer()
        self.assertTrue(out["pret"] and out["conversion"])
        self.assertEqual(etapes, [("entrainer", 12, "1"), ("convertir", 12, "1")])
        self.assertEqual(len(fichiers), len(Q.MODELES["q35-4"][1]))
        etat = Q.charger(self.desk.c["state_dir"])
        self.assertTrue(Q.pret(etat))
        self.assertEqual(Q.qualifies([CARTE]), {"q35-4"})
        self.assertEqual(list(A.racine(self.desk).glob("essai-*")), [])
        self.assertFalse((A.racine(self.desk) / "calcul.lock").exists())

    def test_echecs_expliques(self):
        for cartes, calcul, code in (((), None, "carte130"), ((dict(CARTE, total=4 * K.GIO),), None, "vram_total130"), ((CARTE,), "vram130", "vram130")):
            with self.assertRaisesRegex(Stop, code):
                self.preparer(calcul, cartes)
            etat = Q.lire(self.desk.c["state_dir"])
            self.assertEqual((etat["etape"], etat["erreur"]), ("echec", code))
            self.assertIn(code, S.MSG)
            self.assertFalse(Q.pret(etat))
        self.assertFalse((A.racine(self.desk) / "calcul.lock").exists())

    def test_calcul_arrete_explique(self):
        """Vu sur une vraie carte : la mémoire manque, ou le processus disparaît. Ni « exemples fictifs » ni pilote à changer."""
        for code, attendu in (
            ("MemoryError", "mémoire vive"),
            ("Processus interrompu", "s’est arrêté avant la fin"),
            ("OutOfMemoryError", "carte graphique est occupée"),
            ("RuntimeError", "s’est arrêté avant la fin"),
        ):
            etat, corps = S._entrainer(self.desk, {}, dict(passages=20), dict(phase="echec", mode="entrainer", code=code), lambda *a, **k: a[1])
            self.assertEqual(etat, "afaire")
            self.assertIn(attendu, corps)
            self.assertIn("Fermez les autres logiciels", corps)
            self.assertIn("Recommencer", corps)
            self.assertNotIn("exemples fictifs", corps)

    def test_demande_unique(self):
        Q.demander(self.desk, "cabinet")
        self.assertTrue(Q.en_cours(self.desk))
        with self.assertRaisesRegex(Stop, "occupe"):
            Q.demander(self.desk, "cabinet")
        self.desk.c["moteur56118_version"] = "serveur"
        with self.assertRaisesRegex(Stop, "serveur130"):
            Q.demander(self.desk, "cabinet")


class Page(F.Base):
    def test_parcours_simple(self):
        admin = self.admin_cookie()
        with patch("agent.moteur56118.version_installation", return_value="poste"):
            page = self.request(A.ROUTE, cookie=admin)
            corps = page["body"]
            self.assertEqual(page["status"], "200 OK", corps[:300])
            for x in ("Mon IA entraînée sur mes données", "Préparer mon ordinateur", "Choisir les dossiers", "Entraîner mon IA", "Réglages avancés"):
                self.assertIn(x, corps)
            for jargon in ("LoRA", "VRAM", "GGUF", "JSONL", "Gio"):
                self.assertNotIn(jargon, corps)
            csrf = re.search(r'name="csrf" value="([^"]+)"', corps)[1]
            vide = self.request(A.ROUTE, "POST", {"csrf": csrf, "faire": "rassembler"}, cookie=admin)
            self.assertTrue(vide["status"].startswith("422"))
            self.assertIn("Cochez au moins un dossier", vide["body"])
            self.assertTrue(self.request(A.ROUTE, "POST", {"csrf": "x", "faire": "equiper"}, cookie=admin)["status"].startswith("403"))
            with patch.object(Q, "demander") as demander:
                ok = self.request(A.ROUTE, "POST", {"csrf": csrf, "faire": "equiper"}, cookie=admin)
                self.assertTrue(ok["status"].startswith("303"))
                demander.assert_called_once()
        avance = self.request(A.ROUTE, cookie=admin, query="vue=avancee")["body"]
        self.assertIn("Tester les capacités", avance)
        self.assertIn("Masquer les noms", avance)
        self.assertIn("Revenir au parcours simple", avance)


class Traductions(Base):
    """Chaque état de la page simple, dans les quatre langues : aucune phrase ne reste en français."""

    def pages(self):
        d = A.racine(self.desk) / ("c" * 24)
        d.mkdir(parents=True)
        out = []

        def rendre(etape=None, version=None, **kw):
            if etape is not None:
                etat = dict(dict(etape="", erreur="", modele="q35-4", essais={}, recu=2e9, total=9e9), **etape)
                with patch.object(Q, "charger", return_value=etat), patch.object(Q, "en_cours", return_value=etat["etape"] in Q.ETAPES.keys() - {"pret"}):
                    out.append(S.rendu(self.desk, "cabinet", "", "c", version, **kw))
            else:
                out.append(S.rendu(self.desk, "cabinet", "", "c", version, **kw))

        rendre()  # version serveur
        self.desk.c["moteur56118_version"] = "poste"
        for etape in Q.ETAPES.keys() - {"pret"}:
            rendre(dict(etape=etape))
        pret = dict(etape="pret", essais={"q35-4": dict(essai_ok(), secondes=40)})
        rendre(pret)
        for code in S.MSG:
            rendre(dict(etape="echec", erreur=code))
        rendre(erreur=S.MSG["aucun130"])
        messages = [{"role": "user", "content": "Q"}, {"role": "assistant", "content": "R"}]
        groupes = {
            str(i): dict(dossier=mid, source=source, nom=nom, cles=["k", "k"][: 1 + i % 2])
            for i, (mid, source, nom) in enumerate(
                [("M", "parties:M", "Parties"), ("M", "faits:M", "Faits validés"), ("M", "decisions:M", "Décisions du cabinet"), ("M", "courriels", ""), ("", "regles", "")]
            )
        }
        with patch.object(D, "noms", return_value={"M": "MARTIN"}):
            rendre(revue=({"k": ("g", "dossiers", messages)}, {"x": 3}, groupes, ["M"]))
        fiche = dict(simple=True, passages=120, passes=4, tailles=dict(train=400, test=9), dossiers=[], date="2026-12-23T10:00:00", par="cabinet")
        private_json(d / "fiche.json", fiche)
        for st in (
            dict(phase="pret"),
            dict(phase="planifie", texte="23/12/2026 à 22 h 00"),
            dict(phase="echec", code="vram"),
            dict(phase="echec", code="essai"),
            dict(phase="annule"),
            *(dict(phase=x, total=10, pas=3, texte="23/12/2026") for x in A.PHASE if x not in A.END),
            dict(phase="termine"),
            dict(phase="termine", gguf=True),
            dict(phase="termine", modele="axh-cabinet-" + d.name),
            dict(phase="termine", code="gain130"),
            dict(phase="termine", code="ram"),
            dict(phase="termine", code="ollama_ancien130", gguf=True),
            dict(phase="termine", code="ollama_refus130", gguf=True),
        ):
            private_json(d / "etat.json", st)
            private_json(d / "scores.json", dict(avant=2.0, apres=0.5))
            for etape in (pret, dict()):
                rendre(etape, d, reponse=("Q", "R"))
            with patch.object(S, "en_service", return_value="axh-cabinet-" + d.name):
                rendre(pret, d)
        with patch.object(C, "dossiers", return_value=["D1"]):
            out.append(A.rendu(self.desk, "cabinet", "", "c"))
            for masquer in (True, False):
                out.append(A.rendu(self.desk, "cabinet", "", "c", preview=({"k": ("g", "dossiers", messages)}, {}, ["dossiers"], [], masquer)))
        out.append("<p>%s</p>" % A.e(A.MSG["limite_dossiers"]))
        return out

    def test_aucun_texte_en_francais(self):
        from agent import ecrans5632 as T

        reste = {}
        for page in self.pages():
            # Un bloc non traduit (code, extrait) coupe la phrase, comme dans la traduction réelle.
            for m in T.TEXT.finditer(T.SKIP.sub("<br>", page)):
                texte = " ".join(T._unescape(m[2]).split())
                if not re.search("[A-Za-zÀ-ÿ]{2}", texte) or texte.startswith(("axh-cabinet-", "Carte fictive", "MARTIN", "DEMO", "DOS-", "23/12")):
                    continue
                for langue in ("en", "de", "es", "fi"):
                    if T.phrase(texte, T.dictionary(langue)) is None:
                        reste.setdefault(texte, []).append(langue)
        self.assertEqual(reste, {})


if __name__ == "__main__":
    unittest.main()

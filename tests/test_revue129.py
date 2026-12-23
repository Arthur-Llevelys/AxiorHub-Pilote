"""Régressions sur données fictives, sans réseau ni GPU."""

import json
from unittest.mock import patch
import unittest
from agent import configuration56129 as A, entrainement56119 as E, membres5650 as M
from agent.common import Stop
from test_v56119_unsloth_serveur import Base


class Bareme(unittest.TestCase):
    def assertIgnore(self, line):
        self.assertEqual(A.releve_bareme("Devis\n" + line, "EUR"), [])

    def test_signe(self):
        self.assertIgnore("Taux horaire : -150 € HT")

    def test_montant_coupe(self):
        self.assertIgnore("Forfait 1200,001 € HT")

    def test_deux_bases(self):
        self.assertIgnore("Taux horaire TTC : 300 € (250 € HT)")

    def test_fourchette(self):
        self.assertIgnore("Forfait de 250 € HT à 500 € HT")

    def test_controler_les_formats_valides(self):
        for text, value in [
            ("1 200,50 € HT", "1200.50 EUR HT"),
            ("USD 1,250.00", "1250.00 USD HT"),
            ("1.500,00 EUR HT", "1500.00 EUR HT"),
            ("250 CAD TTC", "250.00 CAD TTC"),
        ]:
            self.assertEqual(A.releve_bareme("Devis\nTaux horaire : " + text, "EUR")[0][1], value)


class Filtrage(Base):
    def item(self):
        return dict(
            type="livrables",
            source="livrable:1",
            dossier="DOS-001",
            nom="Note",
            instruction="Rédige.",
            sortie="Texte de contrôle.",
        )

    def test_reserve_meme_si_visible(self):
        M.set_reserve(self.desk.c["state_dir"], "DOS-001", ["cabinet"])
        with patch("agent.membres5650.viewer_hidden", return_value=set()), patch(
            "agent.memoire5688.reglages", return_value={"actif": True}
        ):
            self.assertFalse(E.exclure(self.desk, [self.item()])[0])

    def test_politique_illisible(self):
        with patch("agent.data_policy5689._exclus", side_effect=OSError), patch(
            "agent.memoire5688.reglages", return_value={"actif": True}
        ):
            with self.assertRaises(Stop):
                E.exclure(self.desk, [self.item()])

    def test_memoire_illisible(self):
        with patch("agent.memoire5688.reglages", side_effect=ValueError):
            self.assertFalse(E.exclure(self.desk, [self.item()])[0])

    def test_iban_international(self):
        self.assertTrue(E.controle_final(self.desk, ["Compte DE89 3704 0044 " + "0532" + " 0130 00"], connus=[]))

    def test_brouillon_en_attente(self):
        data = {
            "decided_by": "cabinet",
            "matter": "DOS-001",
            "result": {"requires_decision": True, "body": "Texte modifié non accepté"},
        }
        self.desk.db.execute(
            "INSERT OR REPLACE INTO manual_drafts VALUES (?,?,?)", ("essai", json.dumps(data), self.desk.now())
        )
        self.assertFalse(E.collecter_reponses(self.desk))

    def test_progression_incomplete(self):
        with patch("agent.moteur56118.fournisseur", return_value={"id": "fictif"}):

            class Faux:
                def json(self, *a):
                    return {"etat": "en_cours", "etapes": "?", "etape": -3}

            self.assertIsNone(E.progression(self.desk, Faux()))

    def test_progression_bornee(self):
        with patch("agent.moteur56118.fournisseur", return_value={"id": "fictif"}):

            class Faux:
                def json(self, *a):
                    return {"etat": "en_cours", "etapes": 10, "etape": 14}

            self.assertLessEqual(E.progression(self.desk, Faux())["pourcent"], 100)

    def test_ancienne_comparaison_invalidee(self):
        v = {"comparaisons": {"1": {"validation_version": E.VALIDATION, "adoption_permise": True}}}
        E._poser(self.desk, v)
        mod = next(iter(E._U().racine().CATALOGUE))
        version = {"version": 1, "jeu": "a" * 32, "base": mod}
        with patch.object(E._U(), "_etat_sur", return_value={"versions_entrainees": [version]}):
            with self.assertRaises(Stop):
                E.comparer(self.desk, "cabinet", 1, evaluer=lambda *a: (_ for _ in ()).throw(Stop("indisponible")))
        self.assertFalse(E.etat(self.desk)["comparaisons"]["1"].get("adoption_permise"))

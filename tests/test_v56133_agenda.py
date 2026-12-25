"""5.6.133 (lot AGD) : une règle de délai change, l'agenda ne suit que si l'avocat le demande."""
from datetime import date
import re
import unittest

import test_v5648 as F
from agent import agenda133 as G, agenda5634, agenda5697, delais132 as D, impact132 as I, pieces131
from agent import atelier129 as A
from agent.common import Stop

CLE, AVANT = "FI/intention", date(2028, 1, 1)


class Agenda(F.Base):
    def setUp(self):
        super().setUp()
        self.noms = pieces131.autorises(self.desk, self.owner)
        self.mid = sorted(self.noms)[0]
        agenda5697.schema(self.desk)
        self.calcul = I.garder(self.desk, self.owner, self.mid, CLE, "2028-10-03", "", {}, "2028-10-10")
        self.echeance = self.creer("Déclaration d’appel", "2028-10-10T09:30")
        self.avertissement = self.creer("Préparer l’appel", "2028-10-08T09:30")

    owner = "cabinet"

    def creer(self, titre, debut, **k):
        row = agenda5634.create(self.desk, dict({"title": titre, "kind": "echeance", "matter": self.mid, "start": debut, "duration_minutes": 45}, **k), self.owner)
        return row["id"]

    def regle(self, jours):
        m, r, seq, base = D.en_vigueur(self.desk, CLE)
        D.garder(self.desk.db, CLE, seq, self.owner, "Essai", m, dict(r, nombre=jours), base)

    def jour(self, ident):
        return G._local(self.desk, G._evenement(self.desk, ident)["starts"]).strftime("%Y-%m-%d %H:%M")

    def decider(self, choix, attendu="2028-10-12"):
        return G.decider(self.desk, self.owner, self.calcul, choix, attendu, aujourdhui=AVANT)

    def touches(self):
        m, r, seq, _ = D.en_vigueur(self.desk, CLE)
        return I.touches(self.desk, self.owner, CLE, m, r, seq)[0]

    def test_sept_a_neuf_jours(self):
        """L'échéance va du 10 au 12, à la même heure ; ce qui est au 8 ne bouge pas ; puis on annule."""
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        self.regle(9)
        self.assertEqual(self.touches()[0]["nouvelle"], "2028-10-12")
        self.assertEqual(self.jour(self.echeance), "2028-10-10 09:30")   # rien sans geste
        ident = self.decider("deplacer")
        self.assertEqual(self.jour(self.echeance), "2028-10-12 09:30")
        self.assertEqual(self.jour(self.avertissement), "2028-10-08 09:30")
        self.assertEqual(self.touches(), [])
        with self.assertRaises(Stop):
            self.decider("deplacer")                                     # double clic
        G.annuler(self.desk, self.owner, ident)
        self.assertEqual(self.jour(self.echeance), "2028-10-10 09:30")
        self.assertEqual(self.touches()[0]["date"], "2028-10-10")
        with self.assertRaises(Stop):
            G.annuler(self.desk, self.owner, ident)
        self.decider("deplacer")                                         # le lien suit : on peut recommencer
        self.assertEqual(self.jour(self.echeance), "2028-10-12 09:30")

    def test_sans_lien_ni_date_exacte_rien_n_est_ecrit(self):
        self.regle(9)
        for choix, attendu in (("deplacer", "2028-10-12"), ("garder", "2028-10-11"), ("effacer", "2028-10-12")):
            with self.subTest(choix=choix), self.assertRaises(Stop):
                self.decider(choix, attendu)
        self.assertEqual(self.jour(self.echeance), "2028-10-10 09:30")
        self.assertEqual(G.recus(self.desk, self.owner, CLE), [])

    def test_toujours_a_revoir(self):
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        self.regle(9)
        ev, lien = G._evenement(self.desk, self.echeance), G.lien_de(self.desk, self.calcul)
        cas = {"serie": dict(recurrence_id="x"), "audience": dict(kind="audience"), "distant": dict(copy_policy="mirror"), "annule": dict(status="annule"),
               "deplace": dict(starts="2028-10-11T07:30:00+00:00")}
        for motif, change in cas.items():
            with self.subTest(motif=motif):
                self.assertEqual(G.obstacle(self.desk, dict(ev, **change), "2028-10-12", lien, AVANT), motif)
        self.assertEqual(G.obstacle(self.desk, ev, "2028-10-12", lien, date(2028, 10, 11)), "passe")
        self.assertEqual(G.obstacle(self.desk, None), "absent")
        self.assertEqual(G.obstacle(self.desk, ev, "2028-10-12", lien, AVANT), "")
        agenda5634.update(self.desk, {"id": self.echeance, "start": "2028-10-11T09:30"}, self.owner)   # déplacé à la main
        with self.assertRaises(Stop):
            self.decider("deplacer")
        self.assertEqual(self.jour(self.echeance), "2028-10-11 09:30")

    def test_annuler_refuse_si_l_evenement_a_ete_retouche(self):
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        self.regle(9)
        ident = self.decider("deplacer")
        agenda5634.update(self.desk, {"id": self.echeance, "title": "Titre corrigé"}, self.owner)
        with self.assertRaises(Stop):
            G.annuler(self.desk, self.owner, ident)
        self.assertEqual(self.jour(self.echeance), "2028-10-12 09:30")

    def juste_avant_le_verrou(self, geste):
        """Un autre poste écrit entre l'affichage et la décision."""
        vrai = G._schema

        def schema(desk):
            vrai(desk)
            G._schema = vrai
            geste()

        G._schema = schema
        self.addCleanup(setattr, G, "_schema", vrai)

    def test_une_decision_simultanee_n_est_pas_ecrasee(self):
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        self.regle(9)
        self.juste_avant_le_verrou(lambda: self.decider("deplacer"))
        with self.assertRaises(Stop):
            self.decider("deplacer")
        self.assertEqual(self.jour(self.echeance), "2028-10-12 09:30")
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM decisions133").fetchone()[0], 1)

    def test_une_regle_changee_au_meme_instant_ne_deplace_rien(self):
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        self.regle(9)
        self.juste_avant_le_verrou(lambda: self.regle(11))
        with self.assertRaises(Stop):
            self.decider("deplacer")
        self.assertEqual(self.jour(self.echeance), "2028-10-10 09:30")
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM decisions133").fetchone()[0], 0)
        self.assertFalse(self.desk.db.in_transaction)

    def test_garder_et_revoir(self):
        self.regle(9)
        m, r, seq, _ = D.en_vigueur(self.desk, CLE)

        def ecran():
            return I.touches_html(self.desk, self.owner, "", CLE, m, r, seq, csrf="x")
        self.assertIn("Garder la date", ecran())
        self.decider("revoir")
        self.assertIn("Noté : à revoir", ecran())
        self.decider("garder")
        self.assertIn("Aucun calcul gardé ne change de date", ecran())
        self.assertEqual(self.jour(self.echeance), "2028-10-10 09:30")
        self.regle(10)                                                   # la règle change encore : la question revient
        self.assertEqual(self.touches()[0]["nouvelle"], "2028-10-13")

    def test_changement_d_heure_garde_l_heure_locale(self):
        calcul = I.garder(self.desk, self.owner, self.mid, CLE, "2028-10-20", "", {}, "2028-10-27")
        ident = self.creer("Avant l’heure d’hiver", "2028-10-27T09:30")
        G.relier(self.desk, self.owner, calcul, ident)
        self.regle(9)
        G.decider(self.desk, self.owner, calcul, "deplacer", "2028-10-30", aujourdhui=AVANT)
        self.assertEqual(self.jour(ident), "2028-10-30 09:30")

    def test_un_evenement_d_un_autre_dossier_est_refuse(self):
        autre = agenda5634.create(self.desk, {"title": "Sans dossier", "kind": "echeance", "start": "2028-10-10T10:00", "duration_minutes": 30}, self.owner)["id"]
        for ident in (autre, "inconnu", ""):
            with self.subTest(ident=ident), self.assertRaises(Stop):
                G.relier(self.desk, self.owner, self.calcul, ident)
        second = I.garder(self.desk, self.owner, self.mid, CLE, "2028-10-03", "", {}, "2028-10-10")
        G.relier(self.desk, self.owner, self.calcul, self.echeance)
        with self.assertRaises(Stop):
            G.relier(self.desk, self.owner, second, self.echeance)       # un événement, un seul calcul
        I.retirer(self.desk, self.owner, self.calcul)
        G.relier(self.desk, self.owner, second, self.echeance)

    def test_aucun_plafond(self):
        self.desk.db.executemany("INSERT INTO calculs132(id,matter,cle,depart,date,par) VALUES(?,?,?,?,?,?)",
                                 [("c%05d" % i, self.mid, CLE, "2028-10-03", "2028-10-10", "essai") for i in range(2300)])
        self.desk.db.commit()
        self.assertEqual(len(I.suivis(self.desk, CLE)), 2301)
        self.assertEqual(len({x["id"] for x in I.suivis(self.desk, CLE)}), 2301)


class Ecran(F.Base):
    def test_boutons(self):
        """Les quatre choix, dans la page : relier, mettre à jour, annuler ; un double clic ne fait rien de plus."""
        cookie = self.admin_cookie()
        csrf = re.search(r'name="csrf" value="([^"]+)"', self.request(A.ROUTE, cookie=cookie, query="vue=cabinet132&section=pays")["body"])[1]

        def post(**d):
            return self.request(A.ROUTE, "POST", dict(csrf=csrf, fiche=CLE, **d), cookie=cookie)
        rev = lambda: re.search(r'name="rev" value="([^"]+)"', post(faire="delai132")["body"])[1]   # noqa: E731
        corps = post(faire="delai132", rev=rev(), origine="2028-10-03")["body"]
        mid = re.search(r'<select[^>]*name="affaire".*?<option value="([^"]+)"', corps[corps.index('value="garder132"'):], re.S)[1]
        ident = agenda5634.create(self.desk, {"title": "Appel <b>", "kind": "echeance", "matter": mid, "start": "2028-10-10T09:30", "duration_minutes": 30}, "cabinet")["id"]
        corps = post(faire="garder132", rev=rev(), origine="2028-10-03", affaire=mid, date="2028-10-10")["body"]
        self.assertIn("Relier à mon agenda", corps)
        self.assertIn("Appel &lt;b&gt;", corps)
        calcul = re.search(r'name="calcul" value="([^"]+)"', corps)[1]
        self.assertIn("Relié à l’agenda", post(faire="relier133", calcul=calcul, evenement=ident)["body"])
        change = post(faire="modifier132", nombre="9", unite="jours", acte="Essai", texte="Essai", controle="Essai", depart="Test", sources="https://example.test", rev=rev())["body"]
        self.assertIn("Mettre à jour cet événement", change)
        self.assertIn("Mettre à jour cet événement", post(faire="delai132")["body"])   # toujours là à la lecture suivante
        fait = post(faire="deplacer133", calcul=calcul, attendu="2028-10-12")["body"]
        self.assertIn("Événement mis à jour", fait)
        self.assertNotIn("Mettre à jour cet événement", fait)
        self.assertIn("422", post(faire="deplacer133", calcul=calcul, attendu="2028-10-12")["status"])
        decision = re.search(r'name="decision" value="([^"]+)"', fait)[1]
        self.assertIn("Décision annulée", post(faire="annuler133", decision=decision)["body"])
        self.assertTrue(G._evenement(self.desk, ident)["starts"].startswith("2028-10-10"))


if __name__ == "__main__":
    unittest.main()

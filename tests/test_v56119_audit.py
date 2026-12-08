"""5.6.119 : corrections de l'audit de la 5.6.118 (B118-01 à B118-07, T01). Services Invoice Ninja et IMAP simulés, annuaire fictif,
aucun compte ni service réel ; données fictives (SAS KERVILAC, example.test). Exécuter avec PYTHONPATH=<racine>:<racine>/tests.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import re
import sqlite3
import unittest
from unittest.mock import patch

import test_v56118_actualisation as TA
import test_v56118_factures as TF
from agent import comptes56108 as C
from agent import factures56118 as F
from agent import invoice_ninja56118 as N
from agent import membres5650 as M
from agent.common import Stop

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def annuaire(t, ident, owner='avocate-fictive@example.test', role='avocat'):
    """Annuaire de la version serveur avec un compte actif ; la fiche est attribuée à ce compte."""
    db = sqlite3.connect(Path(t.desk.c['state_dir']) / 'comptes5648.sqlite3')
    db.execute('CREATE TABLE IF NOT EXISTS users(ident TEXT PRIMARY KEY,role TEXT,active INTEGER)')
    db.execute('INSERT OR REPLACE INTO users VALUES(?,?,1)', (owner, role))
    db.commit()
    t.desk.db.execute('UPDATE factures56118 SET auteur=?,role=? WHERE id=?', (owner, role, ident))
    t.desk.db.commit()
    t.acteur = (owner, role)
    try:
        with patch.object(C, '_autonome', return_value=False):
            yield db
    finally:
        db.close()


class Base(TF.Base):
    def boite_vide(self):
        return not any(TF.FausseBoite.boites.values())

    def droits(self, owner, role, **droits):
        M.set_rights(self.desk.c['state_dir'], 'admin-fictif', owner, role, droits)


class B11801CompteActuel(Base):
    def test_compte_desactive_avant_le_depart_aucune_ecriture(self):
        ident = self.devis_pret()
        with annuaire(self, ident, 'admin-fictif@example.test', 'administrateur') as db:
            self.preparer(ident)
            db.execute('UPDATE users SET active=0')
            db.commit()
            self.desk.work_once(only=['facture56118'])
        self.assertEqual(self.ninja.ecritures(), [])
        self.assertEqual(self.boite_vide(), True)

    def test_compte_desactive_entre_client_et_devis(self):
        ident = self.devis_pret()
        with annuaire(self, ident, 'admin-fictif@example.test', 'administrateur') as db:
            self.preparer(ident)
            original = N.assurer_client

            def puis_desactiver(*a, **kw):
                sortie = original(*a, **kw)
                db.execute('UPDATE users SET active=0')
                db.commit()
                return sortie
            with patch.object(N, 'assurer_client', side_effect=puis_desactiver):
                self.desk.work_once(only=['facture56118'])
        self.assertEqual(len(self.ninja.objets['clients']), 1)      # client conservé, jamais supprimé
        self.assertFalse(self.ninja.objets['quotes'])                # devis arrêté

    def test_role_retire_avant_execution(self):
        ident = self.devis_pret()
        with annuaire(self, ident, 'admin-fictif@example.test', 'administrateur') as db:
            self.preparer(ident)
            db.execute("UPDATE users SET role='avocat'")
            db.commit()
            self.droits(self.acteur[0], 'avocat', facturation=False)
            self.desk.work_once(only=['facture56118'])
            self.assertEqual(self.ninja.ecritures(), [])
            self.assertEqual(self.vue(ident)['etat'], 'refusee')

    def test_compte_cabinet_garde_son_parcours(self):
        ident = self.devis_pret()
        self.preparer(ident)
        self.travailler()
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')


class B11802DroitsDistincts(Base):
    def test_facturation_sans_droit_de_depot(self):
        ident = self.devis_pret()
        with annuaire(self, ident):
            self.droits(self.acteur[0], 'avocat', facturation=True, deposer=False)
            self.preparer(ident)
            self.desk.work_once(only=['facture56118'])
        self.assertTrue(self.ninja.objets['quotes'])                 # la facturation reste permise
        self.assertTrue(self.boite_vide())                          # aucun dépôt IMAP interdit

    def test_droit_de_depot_retire_pendant_la_recherche(self):
        ident = self.devis_pret()
        with annuaire(self, ident):
            self.droits(self.acteur[0], 'avocat', facturation=True, deposer=True)
            self.preparer(ident)
            recherche = TF.FausseBoite.search

            def chercher_puis_retirer(boite, *a):
                sortie = recherche(boite, *a)
                self.droits(self.acteur[0], 'avocat', facturation=True, deposer=False)
                return sortie
            with patch.object(TF.FausseBoite, 'search', chercher_puis_retirer):
                self.desk.work_once(only=['facture56118'])
        self.assertTrue(self.boite_vide())

    def test_validation_refusee_sans_le_droit(self):
        ident = self.devis_pret()
        with annuaire(self, ident):
            self.droits(self.acteur[0], 'avocat', facturation=True, valider=False)
            self.preparer(ident)
            self.desk.work_once(only=['facture56118'])
            v = F.vue(self.desk, self.acteur, ident)
            self.assertEqual(v['etat'], 'a_valider')
            with self.assertRaises(Stop) as ex:
                F.valider(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': v['resultat']['carte']['empreinte']})
            self.assertEqual(str(ex.exception), 'droit_validation_retire')

    def test_messages_dans_la_table(self):
        for code in ('droit_depot_retire', 'droit_validation_retire', 'resultat_a_reverifier', 'client_identifiants_contradictoires'):
            self.assertIn(code, F.MESSAGES)
            self.assertEqual(F.message(code), F.MESSAGES[code])


class B11803Annulation(Base):
    def test_annulation_avant_depart_fiche_terminale(self):
        ident = self.devis_pret()
        ordre = self.preparer(ident)
        self.desk.cancel_job(ordre['job'])
        self.assertEqual(self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (ordre['job'],)).fetchone()[0], 'cancelled')
        self.assertEqual(self.vue(ident)['etat'], 'annulee')
        self.assertEqual(self.desk.db.execute('SELECT etat FROM factures56118 WHERE id=?', (ident,)).fetchone()[0], 'annulee')
        self.assertEqual(self.ninja.ecritures(), [])

    def test_reprise_explicite_nouveau_travail_sans_doublon(self):
        ident = self.devis_pret()
        ordre = self.preparer(ident)
        self.desk.cancel_job(ordre['job'])
        v = self.vue(ident)
        suite = F.rapprocher(self.desk, self.acteur, ident, {'version': v['version'], 'cle': 'reprise-annulation-0001'})
        self.assertNotEqual(suite['job'], ordre['job'])
        self.desk.work_once(only=['facture56118'])
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')
        self.assertEqual(len(self.ninja.objets['quotes']), 1)
        self.assertEqual(sum(map(len, TF.FausseBoite.boites.values())), 1)
        self.assertEqual(self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (ordre['job'],)).fetchone()[0], 'cancelled')

    def test_projection_sans_ecriture(self):
        ident = self.devis_pret()
        ordre = self.preparer(ident)
        self.desk.db.execute("UPDATE jobs SET status='error' WHERE id=?", (ordre['job'],))
        self.desk.db.commit()
        self.assertEqual(self.vue(ident)['etat'], 'partiel')        # lecture : état terminal affiché
        self.assertEqual(self.desk.db.execute('SELECT etat FROM factures56118 WHERE id=?', (ident,)).fetchone()[0], 'en_cours')


class B11804Identifiants(unittest.TestCase):
    class Clients:
        def __init__(self, fiches):
            self.fiches = fiches

        def list_all(self, *a):
            return self.fiches

    def test_tva_concordante_siren_contradictoire_refuse(self):
        c = self.Clients([{'id': 'autre', 'id_number': '987654329', 'vat_number': 'FR11123456782', 'name': 'SAS KERVILAC'}])
        with self.assertRaises(Stop) as ex:
            N.rechercher_client(c, {'siren': '123456782', 'tva': 'FR11123456782', 'denomination': 'SAS KERVILAC'})
        self.assertEqual(str(ex.exception), 'client_identifiants_contradictoires')

    def test_identifiants_concordants_retrouves(self):
        c = self.Clients([{'id': 'bon', 'id_number': '123456782', 'vat_number': 'FR11123456782', 'name': 'SAS KERVILAC'}])
        self.assertEqual(N.rechercher_client(c, {'siren': '123456782', 'tva': 'FR11123456782', 'denomination': 'SAS KERVILAC'})[0]['id'], 'bon')

    def test_champ_absent_n_est_pas_une_contradiction(self):
        c = self.Clients([{'id': 'bon', 'id_number': '', 'vat_number': 'FR11123456782', 'name': 'SAS KERVILAC'}])
        self.assertEqual(N.rechercher_client(c, {'siren': '123456782', 'tva': 'FR11123456782', 'denomination': 'SAS KERVILAC'})[0]['id'], 'bon')


class B11805FichiersRelus(Base):
    def _pret(self):
        ident = self.devis_pret()
        self.preparer(ident)
        self.travailler()
        return ident, self.vue(ident)

    def test_pdf_remplace_refuse(self):
        ident, v = self._pret()
        (F._dossier_fichiers(self.desk, ident) / v['resultat']['pdf']['nom']).write_bytes(b'PDF FICTIF REMPLACE')
        with self.assertRaises(Stop) as ex:
            F.valider(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': v['resultat']['carte']['empreinte']})
        self.assertEqual(str(ex.exception), 'resultat_a_reverifier')

    def test_pdf_supprime_refuse(self):
        ident, v = self._pret()
        (F._dossier_fichiers(self.desk, ident) / v['resultat']['pdf']['nom']).unlink()
        with self.assertRaises(Stop):
            F.valider(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': v['resultat']['carte']['empreinte']})
        self.assertEqual(self.vue(ident)['etat'], 'a_valider')     # rien n'est perdu : nouvelle relecture possible

    def test_resultat_intact_valide(self):
        ident, v = self._pret()
        F.valider(self.desk, self.acteur, ident, {'version': v['version'], 'empreinte': v['resultat']['carte']['empreinte']})
        self.assertEqual(self.vue(ident)['etat'], 'validee')


class B11806SourceIntrouvable(TA.Base):
    def test_source_disparue_signalee(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.desk.db.execute('DELETE FROM prepared_items5689 WHERE id=?', (a['id'],))
        self.desk.db.commit()
        etat = self.etat(doc)
        self.assertTrue(etat['a_actualiser'])
        self.assertIn('non_verifiable', json.dumps(etat, ensure_ascii=False))

    def test_source_courante_reste_a_jour(self):
        a, b = self.sources()
        doc = self.livrable(a, b)
        self.assertFalse(self.etat(doc)['a_actualiser'])


class B11807RepriseVisible(unittest.TestCase):
    def test_condition_de_la_carte(self):
        js = (ROOT / 'agent' / 'static' / 'v56118-factures.js').read_text(encoding='utf-8')
        m = re.search(r"if \(v\.etat === 'incertain' \|\|(.{0,260})\) \{", js, re.S)
        self.assertIsNotNone(m)
        for attendu in ("'partiel'", "'annulee'", "'invoice_ninja_api'", 'pdf.sha256'):
            self.assertIn(attendu, m.group(1))

    def test_serveur_accepte_partiel_et_annulee(self):
        src = (ROOT / 'agent' / 'factures56118.py').read_text(encoding='utf-8')
        self.assertIn("r['etat'] not in ('incertain', 'partiel', 'annulee')", src)


if __name__ == '__main__':
    unittest.main()

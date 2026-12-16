"""5.6.122 (CJ6) : six compléments natifs validés par l'avocat le 2026-12-15 (fiches R21, R11, R28, R38, R29, R30 du cahier joint § 41).

Conception indépendante, aucun code repris des dépôts étudiés, aucun service externe. Données fictives (DURAND, DOS-001, example.test).
"""
from pathlib import Path
import sqlite3
import unittest

from agent import banque56121 as B, export_actes56122 as XA, modeles_mission56120 as MM, parcours5657 as p57
import test_v5652 as base
import test_v5653 as t53
import test_v56121_facturation as fac
from test_v56108_export import Base as BaseExport, lire_zip

ROOT = Path(__file__).resolve().parents[1]
ACTOR, MID = t53.ACTOR, t53.MID


# ================================================================================ R21 : trois arbitrages prioritaires
class Arbitrages(unittest.TestCase):
    M = {'etapes': [{'libelle': 'Assignation', 'requiert': ['juridiction', 'montant']}, {'libelle': 'Bordereau', 'requiert': ['montant']},
                    {'libelle': 'Courriel', 'requiert': []}]}

    def q(self, champ, indispensable, pour=(), proposition=None, sources=(), options=()):
        return {'champ': champ, 'libelle': champ.capitalize(), 'indispensable': indispensable, 'pour': list(pour), 'proposition': proposition,
                'proposition_affichee': proposition or '', 'sources': [{'titre': t, 'emplacement': 'p. 2'} for t in sources], 'options': list(options)}

    def test_trois_au_plus_classes_par_effet_avec_source_effet_choix(self):
        qs = [self.q('ton', False), self.q('juridiction', True, ['Assignation'], options=['Tribunal judiciaire', 'Tribunal de commerce']),
              self.q('montant', True, ['Assignation', 'Bordereau'], proposition='12 000 €', sources=['Devis DURAND']),
              self.q('date', True, ['Assignation'], sources=['Courriel A', 'Courriel B'])]
        a = MM.arbitrages(self.M, qs)
        self.assertEqual([x['champ'] for x in a], ['montant', 'juridiction', 'date'])                 # deux travaux bloqués d'abord
        self.assertEqual(a[0]['source'], 'Devis DURAND — p. 2')
        self.assertEqual(a[0]['effet'], 'Débloque : Assignation, Bordereau')
        self.assertEqual(a[0]['choix']['nature'], 'retenir')
        self.assertEqual(a[1]['choix']['nature'], 'options')
        self.assertEqual(a[1]['source'], '')                                                          # « Aucune source : à décider » côté écran
        self.assertEqual(a[2]['choix']['nature'], 'departager')                                       # deux valeurs : jamais départagées par le code

    def test_ecran(self):
        js = (ROOT / 'agent' / 'static' / 'v56120-modeles-mission.js').read_text(encoding='utf-8')
        for attendu in ('mm122-arbitrages', 'Aucune source : à décider', "'#' + id + '-q-' + a.champ"):
            self.assertIn(attendu, js)


# ================================================================================ R11 : valeur source et ambiguïtés
class Releves(fac.Base):
    def test_valeurs_source_et_ambiguites(self):
        texte = 'Date;Libellé;Montant;Référence\n03/04/2026;VIR DURAND;1.250;00042\n05/06/2026;VIR MARTIN;1 250,50;00043\n'
        ops = B.lire_csv(texte)
        self.assertEqual([o['source'] for o in ops], [{'date': '03/04/2026', 'montant': '1.250'}, {'date': '05/06/2026', 'montant': '1 250,50'}])
        self.assertEqual(ops[0]['reference'], '00042')                                                # zéros initiaux conservés
        amb = B.ambiguites(ops)
        self.assertTrue(amb['dates'])                                                                 # aucun jour > 12 : convention non démontrée
        self.assertEqual(amb['montants'], [0])                                                        # « 1.250 » seulement
        out = B.importer(self.desk, fac.AVOCAT, {'contenu': texte, 'nom': 'releve.csv'})
        self.assertEqual(len(out['avertissements']), 2)
        self.assertIn('Dates ambiguës', out['message'])
        op = self.desk.db.execute("SELECT id FROM fa56121_operations WHERE reference='00042'").fetchone()[0]
        self.assertEqual(B.valeurs_source(self.desk, op), {'date': '03/04/2026', 'montant': '1.250', 'avertissements': ['date_ambigue', 'montant_ambigu']})

    def test_sans_ambiguite_aucun_avertissement(self):
        ops = B.lire_csv('Date;Libellé;Montant\n25/04/2026;VIR DURAND;1.250,00\n')
        self.assertEqual(B.ambiguites(ops)['messages'], [])


# ================================================================================ R28 : une seule attente par justificatif
class Attentes(base.Base):
    def test_justificatif_deja_demande_pas_de_seconde_attente(self):
        r1 = p57.prepare_request(self.desk, ACTOR, MID, [], 'Relevé bancaire\nAttestation URSSAF')
        r2 = p57.prepare_request(self.desk, ACTOR, MID, [], 'Attestation URSSAF\nKbis')
        self.assertNotEqual(r1['id'], r2['id'])
        self.assertEqual([i['label'] for i in r2['items']], ['Kbis'])                                 # seul le nouveau justificatif
        self.assertEqual(r2['deja_demandes'], ['Attestation URSSAF'])
        r3 = p57.prepare_request(self.desk, ACTOR, MID, [], 'Attestation URSSAF')                     # renvoi du même : rien de nouveau
        self.assertEqual(r3['id'], r1['id'])
        n = self.desk.db.execute("SELECT COUNT(*) FROM p57_request_items WHERE label='Attestation URSSAF'").fetchone()[0]
        self.assertEqual(n, 1)

    def test_apres_reception_rapprochee_une_nouvelle_demande_est_possible(self):
        r1 = p57.prepare_request(self.desk, ACTOR, MID, [], 'Attestation URSSAF')
        p57.set_item(self.desk, ACTOR, r1['id'], r1['items'][0]['item'], 'rapprochee')               # la bonne pièce reçue met fin à l'attente
        r2 = p57.prepare_request(self.desk, ACTOR, MID, [], 'Attestation URSSAF\nKbis')
        self.assertEqual(sorted(i['label'] for i in r2['items']), ['Attestation URSSAF', 'Kbis'])
        self.assertFalse(r2.get('deja_demandes'))


# ================================================================================ R38 : trois contrôles distincts
class Controles(unittest.TestCase):
    def test_pdf_destinataire_et_piece_jointe_distincts(self):
        c = MM._controles_distincts(['livrables_indispensables', 'piece_jointe_identique', 'brouillon_retrouve'])
        self.assertEqual(c, ['livrables_indispensables', 'pdf_lisible', 'destinataire_controle', 'piece_jointe_identique', 'brouillon_retrouve'])
        self.assertEqual(MM._controles_distincts(['aucun_envoi']), ['aucun_envoi'])
        for k in ('pdf_lisible', 'destinataire_controle'):
            self.assertIn(k, MM.CONTROLES)
        self.assertIn('verification_brouillon_indisponible', MM.MESSAGES)                              # messagerie muette : jamais un contrôle réussi


# ================================================================================ R29 : naviguer dans les pièces
class Navigation(unittest.TestCase):
    def test_volet(self):
        js = (ROOT / 'agent' / 'static' / 'v56117-explorateur.js').read_text(encoding='utf-8')
        for attendu in ('P.navigationPieces', 'Pièce suivante', "'#page=' + page", "CLE_PAGES = 'x122-pages'", 'contentieux/pieces/ajouter',
                        'Aperçu indisponible : passez à la pièce suivante.'):
            self.assertIn(attendu, js)


# ================================================================================ R30 : actes, versions et reçus hors ligne
class Actes(unittest.TestCase):
    def setUp(self):
        from agent import coffre_preuve56121, livrables5689
        self.db = sqlite3.connect(':memory:')
        self.addCleanup(self.db.close)
        self.db.executescript(livrables5689.SCHEMA)
        self.db.executescript(coffre_preuve56121.SCHEMA)
        for i, (doc, v, dossier, sha, le) in enumerate((('doc-1', 1, 'DOS-001', 'a' * 64, '2026-12-01T10:00:00'), ('doc-1', 2, 'DOS-001', 'b' * 64, '2026-12-03T10:00:00'),
                                                        ('doc-2', 1, 'DOS-RES', 'c' * 64, '2026-12-04T10:00:00'))):
            self.db.execute("INSERT INTO prepared_items5689(id,document_id,version_id,version_number,matter_id,kind,title,sha256,source_service,source_object_id,"
                            "source_version,production_state,review_state,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                            ('it-%d' % i, doc, 'v%d' % v, v, dossier, 'conclusions', 'Conclusions DURAND' if doc == 'doc-1' else 'Acte réservé', sha,
                             'essai', '%s-%d' % (doc, v), '1', 'ready', 'validated', le, le))
        self.db.execute("INSERT INTO prepared_reviews5689(id,item_id,document_id,version_id,decision,scope,author,at) VALUES('r1','it-1','doc-1','v2','validated','document','avocat@example.test','2026-12-03T11:00:00')")
        self.db.execute("INSERT INTO coffre_preuve56121(id,origine,origine_id,dossier,owner,titre,voie,etat,cree_le,maj_le) VALUES('cf','signature','s1','DOS-001','avocat@example.test','Signature des conclusions','simple','complet','2026-12-03','2026-12-03T12:00:00')")
        self.db.execute("INSERT INTO coffre_preuve56121_elements(coffre,rang,nature,nom,fichier,sha256,taille,ajoute_le) VALUES('cf',1,'document_signe','conclusions.pdf','x.pdf',?,10,'2026-12-03')", ('b' * 64,))
        self.db.commit()

    def test_dernier_acte_et_sa_preuve_dossier_reserve_exclu(self):
        actes = XA.lire(self.db, frozenset({'DOS-RES'}))
        self.assertEqual([a['document'] for a in actes], ['doc-1'])
        a, v = XA.dernier(actes)
        self.assertEqual((a['document'], v['numero'], v['recus'][0]['coffre']), ('doc-1', 2, 'Signature des conclusions'))
        self.assertEqual(v['decisions'][0]['decision'], 'validated')
        html = XA.page(actes, '2026-12-15').decode('utf-8')
        self.assertIn('Dernier acte et sa preuve', html)
        self.assertIn('Signature des conclusions', html)
        self.assertNotIn('Acte réservé', html)
        self.assertNotIn('<script', html)

    def test_base_sans_tables(self):
        db = sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        self.assertEqual(XA.lire(db), [])
        self.assertIn('Aucun acte produit', XA.page([]).decode('utf-8'))


class ExportComplet(BaseExport):
    def test_page_des_actes_dans_l_export(self):
        _dest, _meta, fichiers = self.exporter()
        self.assertIn('actes/sommaire_des_actes.html', fichiers)
        self.assertIn('actes/actes_versions_recus.json', fichiers)


if __name__ == '__main__':
    unittest.main()

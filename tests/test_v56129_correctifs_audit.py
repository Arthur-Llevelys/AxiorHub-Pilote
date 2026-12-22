"""5.6.129 : correctifs de l'audit de la 5.6.128 (import des données et réglages, journal scellé, citations et chiffres, arrêt central,
traduction du projet). Tests de régression hors ligne, données fictives ; la traduction du projet est rejouée par Node
(``tests/traduction56129.cjs``)."""
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import chiffres56128 as CH, citations56117 as C, paliers56128 as P, langues56128 as L
from agent import donnees56128 as DN, sceau56128 as S, prise_en_charge56121 as PC
from agent.common import Stop
import test_v56128_donnees as donnees
import test_v56121_prise_en_charge as pec


class Verification(unittest.TestCase):
    def test_fin_de_nombre(self):
        for suffixe in ('0', ',50', ' 000', '\u202f000'):
            cite = 'Le montant dû est de 1500'
            self.assertIsNone(P.ancrer_palier(cite + suffixe + ' euros', cite, 0, len(cite)))
            self.assertIsNone(C.ancrer_texte(cite + suffixe + ' euros', cite))

    def test_debut_de_nombre(self):
        for prefixe in ('1', '1 ', '1\u00a0', '1,'):
            self.assertIsNone(P.ancrer_palier(prefixe + '500 euros exigibles', '500 euros exigibles'))

    def test_scan_et_casse(self):
        self.assertIsNone(P.ancrer_palier('Le montant est de 12000', 'LE MONTANT EST DE 1200'))
        self.assertIsNone(P.ancrer_palier('Le rnontant est de 12000', 'Le montant est de 1200'))

    def test_seconde_occurrence_complete(self):
        cite = 'La somme due est de 500'
        texte = cite + '0 euros. ' + cite + ' euros.'
        self.assertEqual(P.ancrer_palier(texte, cite)['debut'], texte.rindex(cite))
        self.assertEqual(C.ancrer_texte(texte, cite)[0], texte.rindex(cite))

    def test_extrait_complet(self):
        for texte in ('Le montant est de 500.', 'Le montant est de 500 euros', 'Le montant est de 500, payable demain'):
            self.assertEqual(P.ancrer_palier(texte, 'Le montant est de 500')['palier'], 'exacte')

    def test_delai_contradictoire(self):
        ref = dict(type='article', debut=0, fin=9, cle='A', brut='article A', date_utile='2026-03-03', texte_article='Trente jours.')
        r = CH.controler('Article A prévoit quinze (30) jours.', [ref])
        self.assertEqual(len(r), 1)
        self.assertIn('contradictoire', r[0]['message'])
        self.assertEqual(CH.controler('Article A prévoit trente (30) jours.', [ref]), [])

    def test_deux_articles_successifs(self):
        t = 'Article A fixe 15 jours. Article B fixe 30 jours.'
        refs = [dict(type='article', debut=t.index(a), fin=t.index(a)+9, cle=a, brut=a, date_utile='2026-03-03',
                     texte_article=s) for a, s in [('Article A','quinze jours'), ('Article B','trente jours')]]
        self.assertEqual(CH.controler(t, refs), [])
        r = CH.controler(t.replace('30', '40'), refs)
        self.assertEqual([x['reference'] for x in r], ['Article B'])

    def test_traduction_invalide(self):
        for resultat in ({}, {'texte': None}, {'texte': []}, {'texte': ' '}, [], 123):
            with self.assertRaisesRegex(Stop, 'traduction_vide'):
                L.traduire(None, ('cabinet', 'avocat'), 'Un projet', 'es', appel=lambda _: resultat)


class Import(donnees.Base):
    def setUp(self):
        super().setUp()
        self.b = self.installation()
        self.nom = self.vers(self.b, self.exporter())

    def appliquer(self, mode='remplacer'):
        empreinte = DN.apercu(self.b, self.nom, donnees.PHRASE)['empreinte']
        return DN.importer(self.b, 'cabinet', self.nom, mode, donnees.PHRASE, True, empreinte)

    def test_journal_local(self):
        self.b.audit('evenement_local', {'matter': 'DOS-001'})
        self.assertEqual(S.verifier(self.b)['etat'], 'integre')
        self.appliquer()
        self.assertEqual(S.verifier(self.b)['etat'], 'integre')

    def test_export_sans_reglages(self):
        sortie = donnees.EX.demander(self.a, {}, 'cabinet')
        donnees.EX.executer(self.a, sortie['id'])
        nom = self.vers(self.b, donnees.EX._racine(self.a) / (sortie['id'] + '.zip'))
        a = DN.apercu(self.b, nom)
        self.assertIn('tasks', [t['table'] for t in a['tables']])
        DN.importer(self.b, 'cabinet', nom, 'fusionner', '', True, a['empreinte'])
        self.assertIsNotNone(self.b.db.execute("SELECT id FROM tasks WHERE id='t-p14'").fetchone())

    def test_sauvegarde_invalide(self):
        from agent.sauvegarde5688 import copie_sqlite
        def bilan_negatif(source, cible):
            copie_sqlite(source, cible)
            return False
        with patch('agent.sauvegarde5688.copie_sqlite', side_effect=bilan_negatif):
            with self.assertRaisesRegex(Stop, 'sauvegarde_import_invalide'):
                self.appliquer()
        self.assertFalse(self.b.db.execute("SELECT id FROM tasks WHERE id='t-p14'").fetchone())

    def test_deux_copies_distinctes(self):
        with patch.object(self.b, 'now', return_value='2026-12-21T11:23:00'):
            a = self.appliquer()['copie_de_securite']
            b = self.appliquer()['copie_de_securite']
        self.assertNotEqual(a, b)
        self.assertTrue(all((DN.dossier(self.b)/n).is_file() for n in (a, b)))

    def test_colonne_locale(self):
        db = self.b.db
        db.execute("ALTER TABLE tasks ADD COLUMN supplement TEXT DEFAULT ''")
        db.execute("INSERT INTO tasks(id, title, supplement) VALUES('t-p14','Avant','à conserver')")
        db.commit()
        self.appliquer()
        self.assertEqual(db.execute("SELECT supplement FROM tasks WHERE id='t-p14'").fetchone()[0], 'à conserver')

    def test_conflit_unique(self):
        db = self.b.db
        db.execute("CREATE UNIQUE INDEX test_titre_unique ON tasks(title)")
        db.execute("INSERT INTO tasks(id,title) VALUES('autre','Relancer le greffe (fictif)')")
        db.commit()
        with self.assertRaisesRegex(Stop, 'conflit_import'):
            self.appliquer('fusionner')
        self.assertIsNone(db.execute("SELECT key FROM notes WHERE key='note-p14'").fetchone())

    def test_coffre_en_echec_apres_commit(self):
        with patch('agent.vault567.write', side_effect=OSError('disque fictif indisponible')):
            bilan = self.appliquer()
        self.assertIn('Import partiel', bilan['message'])
        self.assertGreaterEqual(bilan['secrets']['echecs'], 1)
        self.assertNotIn('disque fictif', bilan['message'])
        self.assertIsNotNone(self.b.db.execute("SELECT id FROM tasks WHERE id='t-p14'").fetchone())

    def test_table_absente(self):
        self.b.db.execute("DROP TABLE tasks")  # base de destination temporaire et fictive
        self.b.db.commit()
        bilan = self.appliquer()
        self.assertIn('Import partiel', bilan['message'])
        self.assertEqual(bilan['tables_absentes']['tasks'], 1)

    def test_conflit_remplacement(self):
        db = self.b.db
        db.execute("CREATE UNIQUE INDEX test_titre_unique ON tasks(title)")
        db.execute("INSERT INTO tasks(id,title) VALUES('autre','Relancer le greffe (fictif)'),('t-p14','Avant')")
        db.commit()
        with self.assertRaisesRegex(Stop, 'conflit_import'):
            self.appliquer()
        self.assertEqual(db.execute("SELECT count(*) FROM tasks WHERE id IN ('t-p14','autre')").fetchone()[0], 2)


class Arret(pec.Base):
    def verifier_arret(self, etapes, mode='contrat'):
        cible = {'type':'dossier','dossier':'DOS-001'}
        if mode == 'contrat':
            cible.update(type='document', chemin=pec.CONTRAT)
            (self.stockage / pec.CONTRAT.lstrip('/')).write_bytes(pec.docx_paragraphes(pec.CLAUSES))
        v = PC.prendre_en_charge(self.desk, pec.ADMIN, mode, cible, lancer=False)
        with patch('agent.branchement56122.appeler', side_effect=etapes), patch('agent.chaine5689.appeler', side_effect=etapes):
            with self.assertRaisesRegex(Stop, str(etapes[-1])):
                PC.executer(self.desk, v['id'])
        self.assertEqual(PC.vue(self.desk, pec.ADMIN, v['id'])['etat'], 'interrompu')
        self.assertEqual(len(list(Path(self.stockage).rglob('*.docx'))), int(mode=='contrat'))

    def test_annulation(self):
        self.verifier_arret([Stop('operation_annulee')])

    def test_relance(self):
        self.verifier_arret([{'propositions': [], 'examinees': []}, Stop('operation_annulee')])

    def test_point(self):
        from agent import modele5651
        modele5651.ensure_schema(self.desk)
        modele5651._upsert_assertion(self.desk, 'DOS-001', 'fait', 'Relance fictive', 'document',
                                     [{'path':'/Dossiers/DEMO/Relance.pdf','page':1}], date='2026-03-01',
                                     precision='jour', review_state='enregistre')
        self.desk.db.commit()
        self.verifier_arret([Stop('operation_annulee')], 'point')


class TraductionDuProjet(unittest.TestCase):
    """Gestionnaire réel de « Traduire le projet » exécuté par Node : traduction périmée jamais insérée."""
    @unittest.skipUnless(shutil.which('node'), 'Node absent')
    def test_traduction_perimee(self):
        racine = Path(__file__).resolve().parents[1]
        r = subprocess.run([shutil.which('node'), '--test', str(racine / 'tests' / 'traduction56129.cjs')], cwd=racine,
                           capture_output=True, text=True, encoding='utf-8', timeout=120)
        self.assertEqual(r.returncode, 0, r.stdout[-2000:] + r.stderr[-2000:])

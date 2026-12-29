"""5.6.134 : volet de l'assistant (IA prévue, compétences et connecteurs employés, document à côté) et validations de documents dans leur propre table."""
import re
import unittest
from pathlib import Path

import test_v510 as t510
from agent import competences5683, pilote5613, taches5614, volet134

STATIC = Path(__file__).resolve().parents[1] / 'agent' / 'static'


class Validations(t510.Base):
    ANCIENNE = 'CREATE TABLE validations5614(item TEXT PRIMARY KEY, path TEXT NOT NULL, sha256 TEXT NOT NULL, decision TEXT NOT NULL, at TEXT NOT NULL)'

    def colonnes(self, table):
        return {r[1] for r in self.desk.db.execute('PRAGMA table_info(%s)' % table)}

    def repartir(self, ancienne):
        for t in ('validations5614', 'validations_documents5613'):
            if self.colonnes(t):
                self.desk.db.execute('ALTER TABLE %s RENAME TO garde_%s' % (t, t))
        if ancienne:
            self.desk.db.execute(self.ANCIENNE)
            self.desk.db.execute("INSERT INTO validations5614 VALUES('doc:a','/D/a.docx','abc','valide','2026-01-01')")
        self.desk.db.commit()

    def test_les_deux_ordres_marchent(self):
        for ordre in ((taches5614._ensure_schema, pilote5613._schema_validations), (pilote5613._schema_validations, taches5614._ensure_schema)):
            with self.subTest(premier=ordre[0].__name__):
                db = self.desk.db
                for t in ('validations5614', 'validations_documents5613'):
                    if self.colonnes(t):
                        db.execute('ALTER TABLE %s RENAME TO garde_%s_%s' % (t, t, ordre[0].__name__))
                db.commit()
                for f in ordre:
                    f(self.desk)
                pilote5613.record_validation(self.desk, 'doc:x', '/D/x.docx', 'aaa', 'valide')
                self.assertEqual(pilote5613.validation_record(self.desk, 'doc:x')['sha256'], 'aaa')
                self.assertIn('plan_revision', self.colonnes('validations5614'))

    def test_validations_anciennes_reprises_sans_perte(self):
        self.repartir(True)
        self.assertEqual(pilote5613.validation_record(self.desk, 'doc:a')['decision'], 'valide')
        taches5614._ensure_schema(self.desk)
        self.assertIn('plan_revision', self.colonnes('validations5614'))
        self.assertEqual(pilote5613.validation_record(self.desk, 'doc:a')['sha256'], 'abc')

    def test_retour_passager_a_une_version_anterieure(self):
        self.repartir(True)
        pilote5613.validation_record(self.desk, 'doc:a')
        self.desk.db.execute(self.ANCIENNE)
        self.desk.db.execute("INSERT INTO validations5614 VALUES('doc:a','/D/a.docx','neuf','ecarte','2026-02-01'),('doc:b','/D/b.docx','b','valide','2026-02-01')")
        self.desk.db.commit()
        self.assertEqual(pilote5613.validation_record(self.desk, 'doc:a')['sha256'], 'neuf')
        self.assertEqual(pilote5613.validation_record(self.desk, 'doc:b')['sha256'], 'b')
        self.assertEqual(self.desk.db.execute('SELECT count(*) FROM validations5614_reprises').fetchone()[0], 2)


class Employes(t510.Base):
    def test_rien_n_est_suppose(self):
        self.assertIsNone(volet134.employes(self.desk, {'job_id': None}))
        self.assertIsNone(volet134.employes(self.desk, {'job_id': 7, 'result': {'sources': [{'title': 'Pièce 1'}]}}))

    def test_competences_transmises_et_connecteurs_cites(self):
        competences5683.schema(self.desk)
        for i, nom in enumerate(('Assistant juridique', 'Assistant juridique', '')):
            self.desk.db.execute('INSERT INTO skill_envois56108(id,job_id,skill,version,forme,nom,at) VALUES(?,?,?,?,?,?,?)', ('e%d' % i, 7, 'code-fictif', '1', 'texte', nom, '2026-01-0%d' % (i + 1)))
        self.desk.db.commit()
        e = volet134.employes(self.desk, {'job_id': 7, 'quelle_ia124': {'modeles': ['fictif (locale)']},
                                          'result': {'sources': [{'connecteur': 'Légifrance'}, {'connecteur': 'Légifrance'}, {'kind': 'connecteur_externe', 'title': 'Connecteur « Base fictive »'}]}})
        self.assertEqual(e, {'ia': ['fictif (locale)'], 'competences': ['Assistant juridique', 'code-fictif'], 'connecteurs': ['Légifrance', 'Base fictive']})

    def test_ia_prevue(self):
        vu = volet134.modele_prevu(self.desk)
        self.assertEqual(set(vu), {'ia', 'acces', 'message'})
        self.assertTrue(vu['ia'] or vu['message'])


class Ecran(unittest.TestCase):
    def test_document_insere_par_le_serveur_seulement(self):
        js = (STATIC / 'v56134-volet.js').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'innerHTML = ([^;]+);', js), ['v.html'])      # HTML déjà échappé par apercu5679 ; aucun autre
        self.assertIn('lienSur(v.open_url)', js)

    def test_place_de_la_ligne(self):
        from agent.ui_helpers import assistant_dock
        page = assistant_dock('/p', 'jeton', [], '/aujourdhui', True, '')
        self.assertLess(page.index('id="ws-ai-forcer"'), page.index('id="ws-ai-employe"'))
        self.assertLess(page.index('id="ws-ai-employe"'), page.index('id="ws-ai-rapide"'))


if __name__ == '__main__':
    unittest.main()

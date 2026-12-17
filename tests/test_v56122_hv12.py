"""5.6.122 (lot HV, HV12) : « Suivi après signature ou jugement » — préparer les suites, conditions en attente, prochaine diligence.

Base locale, index des documents local, aucun réseau, aucun modèle. Actes FICTIFS (ZORVAL c/ MARTIN, DOS-001).
"""
import io
import json
import unittest
from uuid import uuid4

import test_agent as fixtures
from agent import suites56109, suivi56122 as S
from agent.common import Stop
from agent.desk import Desk
from agent.index import DocumentIndex

AVOCAT = ('avocate', 'avocat')
JUGEMENT = ('TRIBUNAL JUDICIAIRE — JUGEMENT DU 2 DÉCEMBRE 2026\nZORVAL c/ MARTIN\nMotifs : la facture n’a pas été réglée.\n'
            'PAR CES MOTIFS, le tribunal, statuant publiquement :\nCONDAMNE MARTIN à payer à la société ZORVAL la somme de 3 600 € ;\n'
            'ORDONNE la restitution du matériel dans le mois de la signification ;\nCONDAMNE MARTIN aux dépens.')
PROTOCOLE = ('PROTOCOLE TRANSACTIONNEL\nArticle 1. MARTIN versera à ZORVAL 2 000 € au plus tard le 31 janvier 2027.\n'
             'Article 2. ZORVAL se désiste de son instance.\nFait à Paris, en deux exemplaires.\nSignature des parties.')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        suites56109.ensure_schema(self.desk)

    def deposer(self, chemin, texte, etag='e1', matter='DOS-001', modifie=None):
        # 5.6.123 : date du fichier = aujourd'hui (pièce récente) ; Aujourd'hui ne propose plus un acte sans aucune date lisible
        from dates_relatives import aujourdhui_cabinet
        i = DocumentIndex(self.desk.c['state_dir'])
        i.db.execute('INSERT OR REPLACE INTO docs(matter,path,etag,modified,text,error) VALUES(?,?,?,?,?,?)',
                     (matter, chemin, etag, aujourdhui_cabinet().isoformat() if modifie is None else modifie, texte, ''))
        i.db.commit()
        i.db.close()

    def suite_confirmee(self, condition='', echeance='', source=''):
        sid = 'su-' + uuid4().hex[:8]
        n = self.desk.now()
        self.desk.db.execute("INSERT INTO suites56109(id,matter,source_kind,document,document_version,cree_par,cree_le,modifie_le) VALUES(?,?,?,?,?,?,?,?)",
                             (sid, 'DOS-001', 'accord', '/Dossiers/DEMO/Protocole %s.docx' % sid, 'v1', 'avocate', n, n))
        oid = 'ob-' + uuid4().hex[:8]
        self.desk.db.execute("INSERT INTO suites_obligations56109(id,suite,passage,passage_type,statut,origine,condition_depart,echeance,echeance_source,cree_le,modifie_le) "
                             "VALUES(?,?,?,?,?,?,?,?,?,?,?)", (oid, sid, 'MARTIN restitue le matériel dans le mois de la livraison.', 'clause', 'confirmee', 'avocat',
                                                              condition, echeance, source, n, n))
        self.desk.db.commit()
        return sid, oid


class Declenchement(Base):
    def test_nature_de_l_acte(self):
        self.assertEqual(S.nature_acte('/D/Jugement TJ 2 déc.pdf', 'texte'), 'decision')
        self.assertEqual(S.nature_acte('/D/Pièce 3.pdf', JUGEMENT), 'decision')                      # dispositif reconnu dans le texte
        self.assertEqual(S.nature_acte('/D/Protocole transactionnel.docx', PROTOCOLE), 'accord')      # signé : mention en fin d'acte
        self.assertIsNone(S.nature_acte('/D/Projet de protocole.docx', 'Article 1. Projet non signé à discuter.'))
        self.assertIsNone(S.nature_acte('/D/Note interne.docx', 'Point sur le dossier.'))

    def test_preparer_sans_rien_confirmer_ni_creer(self):
        self.deposer('/Dossiers/DEMO/Jugement fictif.pdf', JUGEMENT)
        self.deposer('/Dossiers/DEMO/Note.docx', 'Note interne sans portée.')
        c = S.candidats(self.desk, 'DOS-001')
        self.assertEqual([(x['nom'], x['kind']) for x in c], [('Jugement fictif.pdf', 'decision')])
        taches = self.desk.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0]
        r = S.preparer(self.desk, AVOCAT, 'DOS-001', '/Dossiers/DEMO/Jugement fictif.pdf')
        self.assertGreater(r['propositions'], 0)
        self.assertIn('vue=juridiction', r['url'])
        statuts = {o['statut'] for o in self.desk.db.execute('SELECT statut FROM suites_obligations56109 WHERE suite=?', (r['suite'],))}
        self.assertEqual(statuts, {'proposee'})                                                       # rien n'est confirmé
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM tasks').fetchone()[0], taches)   # aucune tâche créée
        self.assertEqual(S.candidats(self.desk, 'DOS-001'), [])
        with self.assertRaisesRegex(Stop, 'suivi_document_inconnu'):
            S.preparer(self.desk, AVOCAT, 'DOS-001', '/Dossiers/DEMO/Jugement fictif.pdf')
        self.deposer('/Dossiers/DEMO/Jugement fictif.pdf', JUGEMENT + '\nRectifié.', etag='e2')       # nouvelle version de l'acte
        self.assertTrue(S.candidats(self.desk, 'DOS-001')[0]['nouvelle_version'])

    def test_dossier_non_visible(self):
        self.deposer('/Dossiers/X/Jugement.pdf', JUGEMENT, matter='DOS-INCONNU')
        with self.assertRaisesRegex(Stop, 'introuvable'):
            S.preparer(self.desk, AVOCAT, 'DOS-INCONNU', '/Dossiers/X/Jugement.pdf')


class Conditions(Base):
    def test_condition_en_attente_puis_evenement(self):
        _sid, oid = self.suite_confirmee(condition='À compter de la livraison du matériel')
        self.assertEqual([o['id'] for o in S.en_attente(self.desk, 'DOS-001')], [oid])
        items, _ = S.prochaines(self.desk, AVOCAT)
        self.assertEqual([x['genre'] for x in items], ['condition'])
        self.assertIn('En attente de son événement', items[0]['detail'])
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            S.survenu(self.desk, ('assistante', 'assistant'), oid, '2026-12-10', 'PV de livraison')
        with self.assertRaisesRegex(Stop, 'suivi_evenement_requis'):
            S.survenu(self.desk, AVOCAT, oid, '10/12/2026', '')
        r = S.survenu(self.desk, AVOCAT, oid, '2026-12-10', 'Procès-verbal de livraison fictif')
        self.assertIn('aucune date n’est calculée', r['message'])
        o = self.desk.db.execute('SELECT fait_generateur, echeance FROM suites_obligations56109 WHERE id=?', (oid,)).fetchone()
        self.assertEqual((o['fait_generateur'], o['echeance']), ('2026-12-10 — Procès-verbal de livraison fictif', ''))   # rien de calculé
        items, _ = S.prochaines(self.desk, AVOCAT)
        self.assertTrue(items[0]['survenu'])
        audit = json.dumps([list(x) for x in self.desk.db.execute('SELECT * FROM audit')], ensure_ascii=False)
        self.assertNotIn('Procès-verbal', audit)


class Prochaines(Base):
    def test_retard_d_abord_puis_dates_puis_conditions_puis_a_preparer(self):
        self.suite_confirmee(echeance='2027-03-01', source='protocole, art. 1')
        self.suite_confirmee(echeance='2020-01-15', source='jugement, dispositif')
        self.suite_confirmee(condition='À compter de la signification')
        self.deposer('/Dossiers/DEMO/Protocole transactionnel signé.docx', PROTOCOLE)
        items, autres = S.prochaines(self.desk, AVOCAT, limite=10)
        self.assertEqual([x['genre'] for x in items], ['echeance', 'echeance', 'condition', 'preparer'])
        self.assertTrue(items[0]['retard'])
        self.assertEqual(items[0]['jour'], '2020-01-15')
        self.assertFalse(items[1]['retard'])
        self.assertEqual(autres, 0)
        h = S.bloc_html(self.desk, AVOCAT, '/p')
        self.assertIn('Prochaines diligences d’exécution', h)
        self.assertIn('En retard', h)
        self.assertIn('data-hv12-preparer=', h)
        self.assertIn('data-hv12-survenu=', h)
        from agent import cockpit530
        self.assertIn('data-hv12', cockpit530._hv10(self.desk, '/p', 'avocate'))

    def test_rien_a_afficher(self):
        self.assertEqual(S.bloc_html(self.desk, AVOCAT, '/p'), '')


class Routes(Base):
    def test_routes(self):
        import test_v56106_envoi as T
        self.deposer('/Dossiers/DEMO/Jugement fictif.pdf', JUGEMENT)

        def appel(route, corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = S.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', S.PREFIXE + route, {}, 'POST')
            return out['status'][:3], json.loads(out['body'])
        self.assertEqual(appel('preparer', {'dossier': 'DOS-001', 'document': '/Dossiers/DEMO/Jugement fictif.pdf'}, role='lecteur')[0], '403')
        self.assertEqual(appel('preparer', {'dossier': 'DOS-001', 'document': '/Dossiers/DEMO/Jugement fictif.pdf'}, csrf='faux')[0], '403')
        s, r = appel('preparer', {'dossier': 'DOS-001', 'document': '/Dossiers/DEMO/Jugement fictif.pdf'}, role='assistant')
        self.assertEqual(s, '200', r)
        self.assertTrue(r['url'].startswith('/p/dossier?'))
        self.assertEqual(appel('preparer', {'dossier': 'DOS-001', 'document': '/Dossiers/DEMO/Jugement fictif.pdf'})[0], '409')
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/suivi/preparer'))
        self.assertFalse(standalone_auth.allowed('lecteur', 'POST', '/api440/m56122/suivi/preparer'))


if __name__ == '__main__':
    unittest.main()

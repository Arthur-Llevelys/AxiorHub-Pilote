"""5.6.122 (lot HV, HV10) : « Continuité du travail » — une seule liste « Travail à reprendre », reprise d'un clic sans doublon.

Base locale de test, aucun réseau, aucun modèle. Données fictives (DOS-001, ZORVAL, example.test).
- Travail demandé par l'avocat et interrompu par un redémarrage : listé, repris UNE fois (second clic : même travail relancé).
- Sans moteur d'IA : travail conservé, listé avec le renvoi aux réglages ; travail automatique interrompu : non listé (relancé par sa cadence).
- Mesure d'une nouvelle pièce (HV2) et relecture approfondie (HV1) : reprises seules au redémarrage.
- Envoi incertain : listé en tête, jamais relancé ; document de la vue scindée et corrections retenues : listés pour leur auteur seul.
"""
import io
import json
import time
import unittest

import test_agent as fixtures
from agent import continuite56122 as C, queue567, reprise5657
from agent.common import Stop
from agent.desk import Desk

AVOCAT = ('avocate', 'avocat')


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)

    def travail(self, kind='relecture_adverse56122', erreur=C.INTERROMPU, status='error', args=None, origin='user'):
        jid = self.desk.enqueue(kind, args if args is not None else {'relecture': 'r1', 'matter': 'DOS-001'}, origin=origin)
        self.desk.db.execute('UPDATE jobs SET status=?, finished=?, result=? WHERE id=?',
                             (status, self.desk.now(), json.dumps({'erreur': erreur, 'message': 'Suspendu : IA en pause.'}), jid))
        self.desk.db.commit()
        return jid

    def genres(self, owner='avocate'):
        return [x['genre'] for x in C.elements(self.desk, owner)[0]]


class Travaux(Base):
    def test_interrompu_repris_une_seule_fois(self):
        jid = self.travail()
        items, _ = C.elements(self.desk, 'avocate')
        self.assertEqual([x['genre'] for x in items], ['interrompu'])
        self.assertEqual(items[0]['action']['job'], jid)
        self.assertEqual(items[0]['dossier'] != '', True)
        r = C.reprendre(self.desk, AVOCAT, jid)
        nouveau = r['job']
        self.assertEqual(self.desk.db.execute('SELECT status, kind FROM jobs WHERE id=?', (nouveau,)).fetchone()[:], ('pending', 'relecture_adverse56122'))
        self.assertEqual(C.reprendre(self.desk, AVOCAT, jid)['job'], nouveau)          # second clic : aucun doublon
        self.assertEqual(self.desk.db.execute("SELECT COUNT(*) FROM jobs WHERE kind='relecture_adverse56122' AND status='pending'").fetchone()[0], 1)
        self.assertEqual(self.genres(), [])                                              # l'élément disparaît
        self.assertIn('continuite56122_reprise', json.dumps([list(x) for x in self.desk.db.execute('SELECT action FROM audit')]))

    def test_sans_ia_suspendu_automatique_et_dossier_inconnu(self):
        self.travail(erreur='moteur_ollama_injoignable')
        self.travail(status='suspended', erreur='')
        self.travail(kind='orchestrator_mail_sweep', origin='automatic', args={})           # travail automatique : relancé par sa cadence
        self.travail(args={'relecture': 'r2', 'matter': 'DOS-INCONNU'})                   # dossier non visible
        items, _ = C.elements(self.desk, 'avocate')
        self.assertEqual(sorted(x['genre'] for x in items), ['sans_ia', 'suspendu'])
        sans_ia = next(x for x in items if x['genre'] == 'sans_ia')
        self.assertIn('conservé', sans_ia['explication'])
        self.assertIn('/parametres?tab=ia', sans_ia['action']['lien_secondaire'])
        self.assertIsNone(next(x for x in items if x['genre'] == 'suspendu')['action'])

    def test_refus(self):
        jid = self.travail(erreur='erreur_metier')
        with self.assertRaisesRegex(Stop, 'continuite_travail_invalide'):
            C.reprendre(self.desk, AVOCAT, jid)
        with self.assertRaisesRegex(Stop, 'continuite_travail_invalide'):
            C.reprendre(self.desk, AVOCAT, 'x')
        jid = self.travail(args={'relecture': 'r2', 'matter': 'DOS-INCONNU'})
        with self.assertRaisesRegex(Stop, 'introuvable'):
            C.reprendre(self.desk, AVOCAT, jid)

    def test_reprise_automatique_au_redemarrage(self):
        jids = []
        for kind, args in (('reprise56122', {'id': 'rp1'}), ('relecture_adverse56122', {'relecture': 'r1'})):
            jid = self.desk.enqueue(kind, args, origin='user')
            self.desk.db.execute("UPDATE jobs SET status='running', worker='1', attempts=1 WHERE id=?", (jid,))
            jids.append(jid)
        self.desk.db.commit()
        queue567.recover(self.desk, '1')
        etats = [self.desk.db.execute('SELECT status FROM jobs WHERE id=?', (j,)).fetchone()[0] for j in jids]
        self.assertEqual(etats, ['pending', 'pending'])


class Sources(Base):
    def test_envoi_incertain_en_tete_et_proprietaire(self):
        from agent import envoi56106 as E
        E.ensure_schema(self.desk)
        self.travail()
        maintenant = time.time()
        for ident, owner, etat, motif in (('e1', 'avocate', 'a_verifier', 'smtp_envoi_incertain'), ('e2', 'autre', 'retenu', '')):
            self.desk.db.execute('INSERT INTO envoi_file56106(id,owner,uid,validity,fingerprint,matter,genre,prevu,depart,apercu,etat,motif,cree,maj) '
                                 'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', (ident, owner, '1', '7', 'f', 'DOS-001', 'differe', maintenant, maintenant,
                                                                          json.dumps({'objet': 'Conclusions ZORVAL'}), etat, motif, maintenant, maintenant))
        self.desk.db.commit()
        items, _ = C.elements(self.desk, 'avocate')
        self.assertEqual([x['genre'] for x in items], ['envoi', 'interrompu'])
        self.assertIn('jamais renvoyé automatiquement', items[0]['explication'])
        self.assertNotIn('route', items[0]['action'])                                   # aucun bouton de relance pour un envoi
        self.assertEqual(self.genres('autre'), ['envoi', 'interrompu'])

    def test_document_et_relecture_pour_leur_auteur(self):
        from agent import relecture_adverse56122 as RA, vue_scindee56122 as V
        V.schema(self.desk) if hasattr(V, 'schema') else None
        RA.schema(self.desk)
        n = self.desk.now()
        self.desk.db.execute("INSERT INTO vs56122_sessions(id,owner,path,matter,source_sha,docx,created,updated) VALUES('s1','avocate','/Dossiers/DOS-001/Acte.docx','DOS-001','x',x'00',?,?)", (n, n))
        self.desk.db.execute("INSERT INTO vs56122_propositions(id,session,demande,operations,etat,created,updated) VALUES('p1','s1','d1','[]','proposee',?,?)", (n, n))
        self.desk.db.execute("INSERT INTO ra56122_relectures(id,owner,path,matter,source_sha,objections,created,updated) VALUES('r1','avocate','/Dossiers/DOS-001/Acte.docx','DOS-001','x','[]',?,?)", (n, n))
        self.desk.db.execute("INSERT INTO ra56122_decisions(relecture,objection,matter,decision,texte,motif_interne,etat,acteur,created) VALUES('r1','o1','DOS-001','modifier','t','','retenue','avocate',?)", (n,))
        self.desk.db.commit()
        items, _ = C.elements(self.desk, 'avocate')
        self.assertEqual(sorted(x['genre'] for x in items), ['document', 'relecture'])
        doc = next(x for x in items if x['genre'] == 'document')
        self.assertIn('session=s1', doc['action']['url'])
        self.assertIn('vue=adverse', next(x for x in items if x['genre'] == 'relecture')['action']['url'])
        self.assertEqual(self.genres('autre'), [])


class Ecran(Base):
    def test_bloc_en_tete_d_aujourd_hui(self):
        self.assertEqual(C.bloc_html(self.desk, 'avocate', '/p'), '')
        jid = self.travail()
        from agent import cockpit530
        h = cockpit530._hv10(self.desk, '/p', 'avocate')                                # en tête d'Aujourd'hui, jamais dans un pli
        self.assertIn('Travail à reprendre', h)
        self.assertNotIn('data-hv10', reprise5657.card_html(self.desk, 'avocate', '/p'))
        self.assertIn('data-hv10-reprendre="%d"' % jid, h)
        self.assertIn('/p/static/v56122-continuite.js', h)

    def test_route_csrf_et_role(self):
        import test_v56106_envoi as T
        jid = self.travail()

        def appel(corps, role='avocat', csrf='jeton'):
            brut = json.dumps(corps).encode()
            env = {'HTTP_X_AXIORHUB_USER': 'avocate', 'HTTP_X_AXIORHUB_ROLE': role, 'HTTP_ORIGIN': T.ORIGINE, 'HTTP_X_CSRF_TOKEN': csrf,
                   'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(brut)), 'wsgi.input': io.BytesIO(brut)}
            out = C.api(env, self.desk, {'origin': T.ORIGINE, 'csrf': 'jeton'}, '/p', C.PREFIXE + 'reprendre', {}, 'POST')
            return out['status'][:3], json.loads(out['body'])
        self.assertEqual(appel({'job': jid}, role='lecteur')[0], '403')
        self.assertEqual(appel({'job': jid}, csrf='faux')[0], '403')
        s, r = appel({'job': jid}, role='assistant')
        self.assertEqual(s, '200', r)
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('assistant', 'POST', '/api440/m56122/continuite/reprendre'))
        self.assertFalse(standalone_auth.allowed('lecteur', 'POST', '/api440/m56122/continuite/reprendre'))


if __name__ == '__main__':
    unittest.main()

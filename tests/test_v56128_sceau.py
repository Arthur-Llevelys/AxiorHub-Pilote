"""5.6.128 (P6) : journal scellé — sceau à clé locale du cabinet sur la chaîne d'audit.

Base temporaire réelle (``Desk``), journal réel (``desk.audit``). Les attaques recalculent la chaîne d'empreintes SHA-256 (ce que n'importe qui
peut faire) : seul le sceau à clé les révèle. Données fictives (DOS-001).
"""
import hashlib
import io
import json
import unittest

from agent import cabinet_pilot, sceau56128 as S
from agent.desk import Desk
import test_agent as fx


def recalculer(desk):
    """Recalcule toute la chaîne d'empreintes comme le ferait un tiers sans la clé."""
    precedent = ''
    for r in desk.db.execute('SELECT * FROM audit_chain_v290 ORDER BY seq').fetchall():
        ph = hashlib.sha256(str(r['payload']).encode()).hexdigest()
        eh = hashlib.sha256((precedent + '\n' + r['at'] + '\n' + r['action'] + '\n' + ph).encode()).hexdigest()
        desk.db.execute('UPDATE audit_chain_v290 SET payload_hash=?, previous_hash=?, event_hash=? WHERE seq=?', (ph, precedent, eh, r['seq']))
        precedent = eh
    desk.db.commit()


class Sceau(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        for i in range(4):
            self.d.audit('essai128_evenement', {'matter': 'DOS-001', 'n': i, 'auteur': 'durand@example.test'})

    def test_P6_journal_integre_et_cle_creee_une_fois(self):
        v = S.verifier(self.d)
        self.assertEqual(v['etat'], 'integre', v)
        self.assertGreaterEqual(v['compte'], 4)
        self.assertTrue(v['empreinte'])
        self.assertTrue(S._chemin_cle(self.d).is_file())
        cle = S._chemin_cle(self.d).read_bytes()
        self.d.audit('essai128_suivant', {})
        self.assertEqual(S._chemin_cle(self.d).read_bytes(), cle)                      # jamais régénérée
        self.assertIn('Journal intègre', S.ligne_html(self.d, '/p'))

    def test_P6_entree_modifiee_meme_chaine_recalculee(self):
        seq = self.d.db.execute("SELECT seq FROM audit_chain_v290 WHERE action='essai128_evenement' ORDER BY seq LIMIT 1 OFFSET 1").fetchone()[0]
        self.d.db.execute('UPDATE audit_chain_v290 SET payload=? WHERE seq=?', (json.dumps({'matter': 'DOS-001', 'n': 99}), seq))
        self.d.db.commit()
        self.assertEqual(S.verifier(self.d)['etat'], 'modifie')                       # chaîne d'empreintes rompue
        recalculer(self.d)
        self.assertTrue(cabinet_pilot.chain_check(self.d, 1)['valid'])                 # la chaîne seule ne voit plus rien…
        v = S.verifier(self.d)
        self.assertEqual((v['etat'], v['rompu_a']), ('modifie', seq))                  # …le sceau, si
        html = S.ligne_html(self.d, '/p')
        self.assertIn('Journal modifié après coup le', html)
        self.assertIn('ne réparez rien', html)
        self.assertEqual(S.verifier(self.d)['etat'], 'modifie')                       # aucune réparation silencieuse

    def test_P6_entree_supprimee(self):
        seq = self.d.db.execute("SELECT seq FROM audit_chain_v290 WHERE action='essai128_evenement' ORDER BY seq LIMIT 1 OFFSET 2").fetchone()[0]
        self.d.db.execute('DELETE FROM audit_chain_v290 WHERE seq=?', (seq,))
        self.d.db.commit()
        recalculer(self.d)
        v = S.verifier(self.d)
        self.assertEqual(v['etat'], 'modifie')
        self.d.db.execute('DELETE FROM journal_sceau56128 WHERE seq=?', (seq,))       # même en retirant aussi son sceau
        self.d.db.commit()
        self.assertEqual(S.verifier(self.d)['etat'], 'modifie')

    def test_P6_entree_inseree_sans_la_cle(self):
        self.d.db.execute("INSERT INTO audit_chain_v290(at,action,payload,payload_hash,previous_hash,event_hash) VALUES(?,?,?,?,?,?)",
                          (self.d.now(), 'ajout_frauduleux', '{}', '', '', ''))
        self.d.db.commit()
        recalculer(self.d)
        v = S.verifier(self.d)
        self.assertEqual(v['etat'], 'modifie')
        self.assertIn('sans sceau', v['message'])

    def test_P6_cle_absente_signalee_jamais_recreee(self):
        S._chemin_cle(self.d).unlink()
        v = S.verifier(self.d)
        self.assertEqual(v['etat'], 'cle_absente')
        self.d.audit('essai128_apres_perte', {})
        self.assertFalse(S._chemin_cle(self.d).is_file())                             # jamais recréée en silence
        self.assertIn('Clé du sceau absente', S.ligne_html(self.d, '/p'))
        tests = cabinet_pilot.run_business_tests(self.d)
        self.assertFalse(next(c for c in tests['checks'] if c['name'] == 'journal_scelle')['ok'])

    def test_P6_export_pdf_du_dossier_et_droits(self):
        from agent._vendor.pypdf import PdfReader
        raw = S.exporter_pdf(self.d, 'DOS-001')
        texte = '\n'.join(p.extract_text() for p in PdfReader(io.BytesIO(raw)).pages)
        self.assertIn('Journal du dossier DOS-001', texte)
        self.assertIn('Journal intègre', texte)
        self.assertIn(S.verifier(self.d)['empreinte'][:40], texte.replace('\n', ''))
        self.assertGreaterEqual(texte.count('essai128 evenement'), 4)
        self.assertTrue(S.allowed('avocat', 'GET', 'm56128/journal/pdf'))
        self.assertFalse(S.allowed('assistant', 'GET', 'm56128/journal/pdf'))
        from agent.standalone_auth import allowed
        self.assertTrue(allowed('avocat', 'GET', '/api440/m56128/journal/pdf'))
        env = {'REQUEST_METHOD': 'GET', 'HTTP_X_AXIORHUB_ROLE': 'assistant', 'HTTP_X_AXIORHUB_USER': 'martin@example.test'}
        r = S.api(env, self.d, {}, '/p', 'm56128/journal/pdf', {'d': 'DOS-001'}, 'GET')
        self.assertEqual(r['status'], '404 Not Found')                                 # refus neutre par le service (lecture réservée)
        env = dict(env, HTTP_X_AXIORHUB_ROLE='avocat', HTTP_X_AXIORHUB_USER='durand@example.test')
        r = S.api(env, self.d, {}, '/p', 'm56128/journal/pdf', {'d': 'DOS-001'}, 'GET')
        self.assertEqual((r['status'], r['kind']), ('200 OK', 'application/pdf'), r.get('body', b'')[:200])
        self.assertTrue(r['body'].startswith(b'%PDF'))

    def test_P6_branchements(self):
        from pathlib import Path
        racine = Path(__file__).resolve().parents[1] / 'agent'
        self.assertIn('sceau56128', __import__('agent.export5688', fromlist=['x']).MODULES_DECLARANTS)
        for fichier, attendu in (('web.py', 'au_demarrage(_config)'), ('web520.py', 'sceau56128.ligne_html'), ('securite5688.py', '_sceau128(desk, prefix)'),
                                 ('dossier5679.py', 'Exporter le journal (PDF)'), ('cabinet_pilot.py', 'sceller(desk,cur.lastrowid,event_hash)')):
            self.assertIn(attendu, (racine / fichier).read_text(encoding='utf-8'), fichier)


if __name__ == '__main__':
    unittest.main()

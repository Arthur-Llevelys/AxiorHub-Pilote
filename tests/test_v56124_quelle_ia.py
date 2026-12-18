"""5.6.124 (lot 8) : « Quelle IA a travaillé ? » et « Relancer avec une autre IA » (``agent/quelle_ia56124.py``).

Vérifié : le modèle réel de chaque étape relu du journal des appels (``trace_calls480``), connexion locale ou externe, pseudonymisation dite
seulement s'il y a eu un envoi externe, raison du choix (choisi par l'utilisateur) ; la relance crée une NOUVELLE mission avec la même
consigne, les mêmes pièces et le choix validé à l'envoi (effort compris), l'ancienne reste telle quelle et se montre à côté pour comparer ;
refus lisibles (mission en cours, IA absente, effort non géré). Données fictives (DOS-001) ; aucun service réel.
"""
import json
import sqlite3
import unittest
from pathlib import Path
from unittest.mock import patch

from agent import forcages56119 as F, missions567, quelle_ia56124 as Q, trace480
from agent.common import Stop
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
LOCAL, LOCAL2 = 'qwen3.5:9b', 'gemma3:4b'


class Base(unittest.TestCase):
    def setUp(self):
        import test_agent as fixtures
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.d.c['ollama'] = {**(self.d.c.get('ollama') or {}), 'url': 'http://127.0.0.1:11434', 'model': LOCAL}
        p = patch('agent.choix_modele56109._installes', return_value=[LOCAL, LOCAL2])
        p.start()
        self.addCleanup(p.stop)
        F.oublier()
        self.addCleanup(F.oublier)

    def creer(self, cle, forcages=None):
        return missions567.create(self.d, {'instruction': 'Quels sont les délais de procédure dans le dossier DOS-001 ?', 'matter': 'DOS-001',
                                           'intent': 'question', 'request_key': cle, 'forcages': forcages}, AVOCATE, 'avocat')

    def appel(self, job_id, modele, externe=False, provider='ollama', purpose='assistant'):
        db = sqlite3.connect(str(Path(self.d.c['state_dir']) / 'desk.sqlite3'))
        try:
            trace480.ensure_schema(db)
            db.execute('''INSERT INTO trace_calls480(at,job_id,job_kind,matter,stage,purpose,provider,model,destination,external,chars_sent,sha256,
                          fields,sources,notes,status,error,duration_ms) VALUES('2026-12-18T09:00:00',?,?,?,?,?,?,?,?,?,10,'x','[]','[]','{}','ok','',5)''',
                       (str(job_id), 'assistant_answer', 'DOS-001', 'answer', purpose, provider, modele, 'api.exemple.test' if externe else 'local',
                        1 if externe else 0))
            db.commit()
        finally:
            db.close()

    def terminer(self, mission):
        self.d.db.execute("UPDATE jobs SET status='done', result='{}' WHERE id=?", (mission['job_id'],))
        self.d.db.commit()


class QuelleIa(Base):
    def test_modele_reel_de_chaque_etape_et_connexion_locale(self):
        m = self.creer('cle-lot8-q-0000000001')
        self.assertIsNone(missions567.get(self.d, m['id'], AVOCATE)['quelle_ia124'])   # aucun appel encore : rien d'affirmé
        self.appel(m['job_id'], LOCAL)
        self.appel(m['job_id'], LOCAL)
        q = missions567.get(self.d, m['id'], AVOCATE)['quelle_ia124']
        self.assertIn(LOCAL, q['resume'])
        self.assertTrue(q['connexion'].startswith('Locale'))
        self.assertIn('Sans objet', q['pseudonymisation'])
        self.assertEqual(len(q['etapes']), 1)                      # deux appels identiques consécutifs : une étape, « 2 appels »
        self.assertIn('2 appels', q['etapes'][0]['texte'])
        self.assertIn('automatique', q['raison'].lower())

    def test_externe_dit_la_pseudonymisation(self):
        m = self.creer('cle-lot8-q-0000000002')
        self.appel(m['job_id'], LOCAL)
        self.appel(m['job_id'], 'modele-externe-fictif', externe=True, provider='mistral')
        q = Q.pour_mission(self.d, missions567.get(self.d, m['id'], AVOCATE))
        self.assertEqual(q['connexion'], 'Locale et externe')
        self.assertIn('marqueurs', q['pseudonymisation'])
        self.assertIn('modele-externe-fictif (externe)', q['resume'])
        self.assertTrue(q['confidentialite'])

    def test_raison_choix_de_l_utilisateur_et_effort(self):
        m = self.creer('cle-lot8-q-0000000003', {'modele': 'ollama|' + LOCAL2, 'effort': 'eleve'})
        self.appel(m['job_id'], LOCAL2)
        q = Q.pour_mission(self.d, missions567.get(self.d, m['id'], AVOCATE))
        self.assertIn('choisie par l’utilisateur', q['raison'])
        self.assertIn('élevé', q['effort'])


class MissionComplexe(Base):
    def test_sous_taches_et_mission_entiere(self):
        from agent.missions5614_ui import quelle_ia_html
        self.appel('9001', LOCAL)
        self.appel('9002', 'modele-externe-fictif', externe=True, provider='mistral')
        tout = Q.pour_travaux(self.d, ['9001', '9002'])
        self.assertEqual(tout['connexion'], 'Locale et externe')
        self.assertEqual(len(tout['etapes']), 2)
        self.assertIsNone(Q.pour_travaux(self.d, '9999'))
        html = quelle_ia_html(Q.pour_travaux(self.d, '9001'))
        self.assertIn('Quelle IA a travaillé ?', html)
        self.assertIn(LOCAL, html)
        self.assertEqual(quelle_ia_html(None), '')
        tout2, par = Q.pour_taches(self.d, ['9001', '9002', '9999'])     # une lecture pour toute la mission
        self.assertEqual(tout2['connexion'], 'Locale et externe')
        self.assertEqual(sorted(par), ['9001', '9002'])
        self.assertEqual(par['9001']['connexion'], 'Locale (rien n’est sorti du cabinet)')
        self.assertEqual(Q.pour_taches(self.d, []), (None, {}))


class Relance(Base):
    def test_nouvelle_mission_meme_consigne_ancienne_gardee(self):
        m = self.creer('cle-lot8-r-0000000001')
        with self.assertRaises(Stop) as e:                        # préparation en cours : pas de relance
            missions567.control(self.d, {'id': m['id'], 'action': 'relancer', 'modele': 'ollama|' + LOCAL2}, AVOCATE)
        self.assertEqual(str(e.exception), 'relance124_mission_active')
        self.terminer(m)
        avant = missions567.get(self.d, m['id'], AVOCATE)
        self.assertTrue(avant['relance124']['possible'])
        n = missions567.control(self.d, {'id': m['id'], 'action': 'relancer', 'modele': 'ollama|' + LOCAL2, 'effort': 'eleve'}, AVOCATE)
        self.assertNotEqual(n['id'], m['id'])
        self.assertEqual(n['instruction'], avant['instruction'])
        self.assertEqual(n['matter'], 'DOS-001')
        f = F.lire_mission(self.d, n['id'])
        self.assertEqual((f['modele']['modele'], f['effort'], f.get('reflexion')), (LOCAL2, 'eleve', True))
        self.assertEqual(n['relance124']['relance_de'], m['id'])
        self.assertEqual(n['relance124']['origine']['id'], m['id'])   # résultat d'origine montré à côté
        apres = missions567.get(self.d, m['id'], AVOCATE)
        self.assertEqual(apres['relance124']['relances'], [n['id']])
        self.assertEqual(apres['instruction'], avant['instruction'])  # rien d'écrasé
        self.assertIsNone(F.lire_mission(self.d, m['id']))           # l'original garde son choix automatique

    def test_refus_lisibles(self):
        from agent.erreurs5634 import explain
        m = self.creer('cle-lot8-r-0000000002')
        self.terminer(m)
        for donnees, code in (({}, 'relance124_modele_requis'), ({'modele': 'ollama|' + LOCAL2, 'effort': 'extreme'}, 'relance124_effort_invalide')):
            with self.assertRaises(Stop) as e:
                missions567.control(self.d, {'id': m['id'], 'action': 'relancer', **donnees}, AVOCATE)
            self.assertEqual(str(e.exception), code)
            self.assertEqual(explain(code), Q.MESSAGES[code])
        with self.assertRaisesRegex(Stop, 'forcage_modele_absent'):  # IA non installée : refusée à l'envoi, comme la roue crantée
            missions567.control(self.d, {'id': m['id'], 'action': 'relancer', 'modele': 'ollama|absent:1b'}, AVOCATE)

    def test_options_ia_connectees_et_efforts_par_fournisseur(self):
        m = self.creer('cle-lot8-r-0000000003')
        self.terminer(m)
        o = Q.options_relance(self.d, AVOCATE, 'avocat', missions567.get(self.d, m['id'], AVOCATE))
        self.assertTrue(o['possible'])
        ollama = next(g for g in o['groupes'] if g['connexion'] == 'ollama')
        self.assertEqual({x['valeur'] for x in ollama['modeles']}, {'ollama|' + LOCAL, 'ollama|' + LOCAL2})   # liste réelle, jamais figée
        self.assertEqual([x['code'] for x in ollama['efforts']], ['moyen', 'eleve'])
        self.assertEqual([x['code'] for x in Q.efforts_pour('anthropic')], ['moyen', 'eleve'])
        self.assertEqual(Q.efforts_pour('mistral'), [])           # pas de réglage chez ce fournisseur : aucun choix proposé
        self.assertFalse(Q.options_relance(self.d, AVOCATE, 'avocat', {'kind': 'conseil', 'plan': {}, 'instruction': 'x'})['possible'])


class Effort(unittest.TestCase):
    def test_normaliser_et_lignes(self):
        self.assertEqual(F.normaliser({'modele': 'ollama|' + LOCAL, 'effort': 'eleve'})['reflexion'], True)
        self.assertEqual(F.normaliser({'modele': 'ollama|' + LOCAL, 'effort': 'moyen'}).get('reflexion'), None)
        with self.assertRaisesRegex(Stop, 'forcages_invalides'):
            F.normaliser({'modele': 'ollama|' + LOCAL, 'effort': 'max'})
        self.assertIn('Effort demandé : élevé', F.lignes_carte({'effort': 'eleve', 'reflexion': True, 'libelles': {}}))

    def test_effort_sur_le_fil(self):
        self.assertEqual(F.effort_impose(), '')
        with F.un_effort('eleve'):
            self.assertEqual(F.effort_impose(), 'eleve')
        self.assertEqual(F.effort_impose(), '')

    def test_effort_transmis_a_claude_force(self):
        cfg = {'ollama': {'url': 'http://127.0.0.1:11434', 'model': LOCAL}, 'state_dir': '',
               'ai_providers': {'anthropic': {'type': 'anthropic', 'enabled': True, 'external_data_allowed': True, 'url': 'https://anthropic.example.test/v1',
                                              'model': 'modele-fictif', 'secret_file': ''}}}
        with patch('agent.forcages56119.controler_connexion', return_value=('anthropic', False)), \
                patch('agent.model.local_seul_actif', return_value=False), \
                F.un_modele('anthropic', 'modele-fictif'), F.un_effort('eleve'):
            base = F.config_forcee(cfg, 'assistant')
        self.assertEqual(base['effort5682'], 'high')


if __name__ == '__main__':
    unittest.main()

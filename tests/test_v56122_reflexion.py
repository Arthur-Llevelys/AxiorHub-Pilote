"""5.6.122 (lot assistant, rapidité) : bouton « Réfléchir », contrôle allégé, questions d'abord.

Comportement vérifié :
- bouton « Réfléchir » dans la rangée d'icônes du composeur (``aria-pressed`` éteint par défaut, libellé et explication) ; envoyé dans
  ``forcages.reflexion`` ; ``forcages56119.normaliser`` n'accepte qu'un booléen ; sans lui, la forme des choix est inchangée ;
  « Réfléchir » seul n'est pas refusé par le réglage ``aucun`` (il n'impose ni IA, ni compétence, ni connecteur) ; enregistré avec la
  mission et activé par ``au_travail`` (contexte du fil, comme ``un_modele``) ;
- requête Ollama : jamais ``think=False`` quand la réflexion est demandée, ``think=True`` si le modèle sait réfléchir, budget de sortie
  relevé dans la place de la fenêtre ; rien ne change sans elle, ni pour le contrôle ni pour le navigateur supervisé ; moteur local
  (``moteur56118``) : ``enable_thinking`` ; profil de tâche « approfondi » (effort plus élevé pour Claude et ChatGPT) ;
- contrôle « verify » allégé : le courriel reçu, le corps proposé et les seules sources citées ; le texte d'une source non citée n'est plus
  envoyé ; le dépôt dépend toujours du contrôle ;
- questions d'abord : une mission non interactive de l'avocat (origine « user ») cède le passage à une question en cours avant son
  prochain appel au modèle, avec la même borne ; une question (voie rapide) ne s'attend jamais elle-même.

Données fictives (DURAND, MARTIN, DOS-001, example.test) ; aucun service réel : modèles et messagerie simulés, seules les connexions au
bouclage sont admises.
"""
import json
import re
import socket
import unittest
from unittest.mock import patch

import test_agent as fixtures
import test_v5652 as base
import test_v5695_redaction as r95
from agent import forcages56119 as F, missions567, rapide5680 as rp, tache5682, ui_helpers
from agent.common import Stop
from agent.desk import Desk

AVOCATE = 'avocate@example.test'
LOCAL, LOCAL2 = 'qwen3.5:9b', 'gemma3:4b'
TEXTE_NON_CITE = 'Note interne MARTIN : plancher de négociation fixé à 12 000 euros, ne pas communiquer.'


def bouclage_seul(test):
    """Toute connexion hors du bouclage fait échouer le test (aucun service réel)."""
    vrai = socket.socket.connect

    def connect(sock, adresse):
        if str(adresse[0]) not in ('127.0.0.1', '::1', 'localhost'):
            raise AssertionError('connexion réseau tentée vers %r' % (adresse,))
        return vrai(sock, adresse)
    p = patch.object(socket.socket, 'connect', connect)
    p.start()
    test.addCleanup(p.stop)


# ================================================================================================ 1. bouton « Réfléchir »
class Composeur(unittest.TestCase):
    def setUp(self):
        self.html = ui_helpers.assistant_dock('/p', 'csrf', [], '/dossiers', True)
        self.rangee = re.search(r'<div class="ws-ai-sendrow[^"]*">(.*?)</div>', self.html, re.S).group(1)

    def test_bascule_dans_la_rangee_eteinte_par_defaut(self):
        balise = re.search(r'<button[^>]*id="ws-ai-reflechir"[^>]*>', self.rangee).group(0)
        self.assertIn('aria-pressed="false"', balise)
        self.assertIn('aria-label="Réfléchir"', balise)
        self.assertIn('title="Réflexion approfondie pour une instruction complexe : plus lent"', balise)
        self.assertIn('type="button"', balise)
        self.assertNotIn('style=', balise)
        ids = re.findall(r'<(?:button|input)[^>]*\sid="([^"]+)"', self.rangee)
        self.assertEqual(ids[-2:], ['ws-ai-rapide', 'ws-ai-send'])          # « Réponse rapide » puis « Envoyer » restent à droite
        self.assertLess(ids.index('ws-ai-general'), ids.index('ws-ai-reflechir'))
        self.assertRegex(self.html, r'</div>\s*<p class="ws-ai-hint">')     # l'aide suit directement la rangée

    def test_script_envoie_reflexion_seulement_quand_allumee(self):
        from pathlib import Path
        js = (Path(__file__).resolve().parents[1] / 'agent' / 'static' / 'v56119-forcages.js').read_text(encoding='utf-8')
        self.assertIn("#ws-ai-reflechir", js)
        self.assertIn('choix.reflexion = true', js)
        self.assertNotIn('innerHTML', js)
        self.assertIn("b.setAttribute('aria-pressed', 'false')", js)         # éteinte au reçu du serveur


class Normaliser(unittest.TestCase):
    def test_forme_inchangee_sans_reflexion(self):
        self.assertIsNone(F.normaliser({'portee': 'demande'}))
        self.assertIsNone(F.normaliser({'reflexion': False}))
        self.assertIsNone(F.normaliser({'reflexion': None}))
        f = F.normaliser({'modele': 'ollama|' + LOCAL})
        self.assertNotIn('reflexion', f)
        self.assertEqual(f, {'modele': {'connexion': 'ollama', 'modele': LOCAL}, 'competences': [], 'connecteurs': [], 'portee': 'demande'})

    def test_booleen_strict(self):
        self.assertEqual(F.normaliser({'reflexion': True}),
                         {'modele': None, 'competences': [], 'connecteurs': [], 'portee': 'demande', 'reflexion': True})
        for brut in ('oui', 1, 'true', [True]):
            with self.assertRaisesRegex(Stop, 'forcages_invalides'):
                F.normaliser({'reflexion': brut})
        self.assertTrue(F.seulement_reflexion(F.normaliser({'reflexion': True})))
        self.assertFalse(F.seulement_reflexion(F.normaliser({'reflexion': True, 'modele': 'ollama|' + LOCAL})))

    def test_contexte_du_fil(self):
        self.assertFalse(F.reflexion_imposee())
        with F.reflexion(True):
            self.assertTrue(F.reflexion_imposee())
            self.assertTrue(F.reflexion_imposee('mail_drafting'))
            self.assertFalse(F.reflexion_imposee('control'))               # jamais pour le contrôle indépendant
            self.assertFalse(F.reflexion_imposee('browser_navigation'))
            self.assertFalse(F.reflexion_imposee('mail_triage'))
        self.assertFalse(F.reflexion_imposee())
        self.assertEqual(F.reserve_reflexion(3500), 4096)
        self.assertEqual(F.reserve_reflexion(7000), 7000)
        self.assertEqual(F.reserve_reflexion(3500, 1000), 1000)
        self.assertEqual(F.reserve_reflexion(3500, -50), 0)                 # jamais au-delà de la fenêtre

    def test_profil_approfondi(self):
        normal = tache5682.profile('mail_drafting', 'manual_draft', {'sources': []})
        with F.reflexion(True):
            pense = tache5682.profile('mail_drafting', 'manual_draft', {'sources': []})
            controle = tache5682.profile('control', 'verify', {'sources': []})
        self.assertNotIn('preference_approfondie', normal['raisons'])
        self.assertIn('preference_approfondie', pense['raisons'])
        self.assertGreater(tache5682.EFFORTS.index(pense['effort']), tache5682.EFFORTS.index(normal['effort']) - 1)
        self.assertNotIn('preference_approfondie', controle['raisons'])
        self.assertEqual(tache5682.profile('mail_drafting', 'manual_draft', {'sources': []}), normal)   # sorti du contexte : comme avant


class Mission(unittest.TestCase):
    """Bout en bout dans ``missions567.create`` : « Réfléchir » enregistré avec la mission et relu par le travail."""

    def setUp(self):
        bouclage_seul(self)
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

    def creer(self, forcages, cle):
        return missions567.create(self.d, {'instruction': 'Quels sont les délais de procédure dans le dossier DOS-001 ?', 'matter': 'DOS-001',
                                           'intent': 'question', 'request_key': cle, 'forcages': forcages}, AVOCATE, 'avocat')

    def test_reflexion_enregistree_et_activee_par_le_travail(self):
        self.d.c['assistant'] = {'forcages': 'aucun'}                       # « Réfléchir » seul n'est pas un choix forcé de l'IA
        m = self.creer({'reflexion': True}, 'cle-lot-r-0000000001')
        f = F.lire_mission(self.d, m['id'])
        self.assertTrue(f['reflexion'])
        self.assertIn(F.LIGNE_REFLEXION, F.lignes_carte(f))
        job = self.d.db.execute("SELECT args FROM jobs WHERE kind='assistant_answer' ORDER BY id DESC LIMIT 1").fetchone()
        args = json.loads(job['args'])
        self.assertFalse(F.reflexion_imposee())
        with F.au_travail(self.d, None, args):
            self.assertTrue(F.reflexion_imposee())
            self.assertIsNone(F.modele_impose())                            # aucun modèle imposé
        self.assertFalse(F.reflexion_imposee())

    def test_sans_reflexion_rien_ne_change(self):
        m = self.creer(None, 'cle-lot-r-0000000002')
        self.assertIsNone(F.lire_mission(self.d, m['id']))
        with F.au_travail(self.d, None, {'mission_id': m['id']}) as f:
            self.assertIsNone(f)
            self.assertFalse(F.reflexion_imposee())

    def test_reflexion_avec_un_modele_reste_soumise_au_reglage(self):
        self.d.c['assistant'] = {'forcages': 'aucun'}
        with self.assertRaisesRegex(Stop, 'forcages_desactives'):
            self.creer({'reflexion': True, 'modele': 'ollama|' + LOCAL2}, 'cle-lot-r-0000000003')


# ================================================================================================ requête au modèle
class RequeteOllama(unittest.TestCase):
    def appeler(self, capacites, purpose='mail_drafting', reflexion=False, extra=None):
        from agent import model
        envoyes = []

        class FauxHTTP:
            def __init__(self, *a, **k):
                pass

            def json(self, method, path, data=None):
                if path == '/api/show':
                    return {'capabilities': capacites, 'model_info': {'qwen.context_length': 32768}}
                envoyes.append(data)
                return {'done': True, 'done_reason': 'stop', 'message': {'content': '{"ok": true}', 'thinking': 'raisonnement'},
                        'prompt_eval_count': 10, 'eval_count': 3}
        cfg = {'url': 'http://127.0.0.1:11434', 'model': 'm', 'provider_type': 'ollama', 'temperature': 0.2, 'context_mode': 'fixe',
               'num_ctx': 32768, 'purpose': purpose, **(extra or {})}
        with patch('agent.model.HTTP', FauxHTTP):
            m = model.Model(cfg)
            if reflexion:
                with F.reflexion(True):
                    sortie = m.complete([{'role': 'user', 'content': 'Question fictive (DURAND).'}], max_tokens=3500)
            else:
                sortie = m.complete([{'role': 'user', 'content': 'Question fictive (DURAND).'}], max_tokens=3500)
        self.assertEqual(sortie, '{"ok": true}')                            # la réflexion n'est jamais rendue comme réponse
        return envoyes[-1]

    def test_par_defaut_inchange(self):
        req = self.appeler(['completion', 'thinking'])
        self.assertIs(req['think'], False)
        self.assertEqual(req['options']['num_predict'], 3500)
        self.assertNotIn('think', self.appeler(['completion']))

    def test_reflexion_demandee(self):
        req = self.appeler(['completion', 'thinking'], reflexion=True)
        self.assertIs(req['think'], True)
        self.assertEqual(req['options']['num_predict'], 3500 + 4096)       # la réflexion consomme num_predict
        sans = self.appeler(['completion'], reflexion=True)
        self.assertNotIn('think', sans)                                     # jamais think=False ; rien si le modèle ne sait pas réfléchir

    def test_controle_et_navigateur_non_concernes(self):
        req = self.appeler(['completion', 'thinking'], purpose='control', reflexion=True)
        self.assertIs(req['think'], False)
        self.assertEqual(req['options']['num_predict'], 3500)

    def test_budget_borne_par_la_fenetre(self):
        req = self.appeler(['completion', 'thinking'], reflexion=True, extra={'num_ctx': 6000})
        self.assertLessEqual(req['options']['num_predict'], 6000 - 256)
        self.assertGreaterEqual(req['options']['num_predict'], 3500)

    def test_moteur_local(self):
        from agent import moteur56118 as M
        req = {}
        M._reflexion({'famille': 'unsloth'}, req)
        self.assertEqual((req['chat_template_kwargs'], req['enable_thinking']), ({'enable_thinking': False}, False))
        with F.reflexion(True):
            M._reflexion({'famille': 'unsloth', 'purpose': 'assistant'}, req, mission=True)
            self.assertEqual((req['chat_template_kwargs'], req['enable_thinking']), ({'enable_thinking': True}, True))
            M._reflexion({'famille': 'unsloth'}, req)                       # essai de la connexion : jamais
            self.assertFalse(req['enable_thinking'])
            M._reflexion({'purpose': 'control'}, req, mission=True)
            self.assertFalse(req['chat_template_kwargs']['enable_thinking'])


# ================================================================================================ 2. contrôle allégé
class ControleAllege(base.Base):
    def preparer(self, verdict):
        from agent import intelligence
        controles = []

        class Fabrique:
            def __init__(self, cfg):
                pass

            def ask(self, stage, payload):
                if stage == 'verify':
                    controles.append(json.loads(json.dumps(payload, ensure_ascii=False, default=str)))
                    return dict(verdict)
                return writer.ask(stage, payload)
        writer = r95.Writer({**r95.BON, 'body': 'Mon cher Confrère,\n\nLes pièces n° 4 à 6 vous seront adressées par RPVA.\n\nBien confraternellement,',
                             'variantes': [], 'requires_decision': False, 'limits': [], 'source_ids': ['incoming', 'doc-1']})
        mail = r95._incoming('kervilac@example.test', 'DURAND c/ ZORVAL — pièces', 'Pouvez-vous me communiquer les pièces 4 à 6 ?')
        docs = [{'id': 'doc-1', 'kind': 'document', 'path': 'Bordereau.pdf', 'excerpt': 'Pièces 4 à 6 communiquées par RPVA.'},
                {'id': 'doc-2', 'kind': 'document', 'path': 'Note MARTIN.pdf', 'excerpt': TEXTE_NON_CITE}]
        report = {'matter': r95.MID, 'reply_recipients': [mail.sender]}
        with patch.object(intelligence, 'Mailbox', return_value=r95.Box()), patch.object(intelligence, 'fetch_source', return_value=(report, mail)), \
                patch.object(intelligence, 'source_index', return_value=r95.Index(docs)), patch.object(intelligence, 'DAV'), \
                patch.object(intelligence, 'Model', Fabrique), patch('agent.integration.set_work_state'):
            prepared = intelligence.prepare_draft(self.desk, {'key': r95.KEY, 'mode_projet': 'a_completer'})
        redaction = [p for s, p in writer.calls if s == 'manual_draft'][0]
        return prepared, controles, redaction

    def test_source_non_citee_absente_du_controle(self):
        prepared, controles, redaction = self.preparer(r95.SAFE)
        self.assertIn(TEXTE_NON_CITE, json.dumps(redaction, ensure_ascii=False))          # la rédaction l'a reçue
        self.assertEqual(len(controles), 1)
        envoye = json.dumps(controles[0], ensure_ascii=False)
        self.assertNotIn(TEXTE_NON_CITE, envoye)                                           # le contrôle, non
        self.assertEqual({s['id'] for s in controles[0]['sources']}, {'incoming', 'doc-1'})
        for cle in ('incoming', 'proposed_body', 'referenced_sources', 'reply_recipients', 'intent', 'dossier'):
            self.assertIn(cle, controles[0], cle)
        self.assertIn('Pièces 4 à 6 communiquées par RPVA.', envoye)                       # la source citée, oui
        self.assertTrue(prepared['projet_prepare'])

    def test_depot_depend_toujours_du_controle(self):
        prepared, controles, _ = self.preparer({**r95.SAFE, 'requires_lawyer': False, 'grounded': False})
        self.assertEqual(len(controles), 1)
        self.assertFalse(prepared['depot_autorise'])
        data = json.loads(self.desk.db.execute('SELECT data FROM manual_drafts WHERE mail_key=?', (r95.KEY,)).fetchone()[0])
        self.assertTrue(data['result']['requires_decision'])
        self.assertIn('Contrôle de sécurité non satisfait : dépôt bloqué.', data['result']['limits'])

    def test_charge_du_controle(self):
        from agent.intelligence import control_payload_for
        charge = {'incoming': {'text': 'Demande de DURAND'}, 'sources': [{'id': 'incoming', 'content_ref': 'incoming'}, {'id': 'a', 'excerpt': 'A'},
                                                                        {'id': 'b', 'excerpt': 'B'}],
                  'exemples_du_cabinet': {'exemples': ['long']}, 'apprentissage_metier': ['x'], 'dossier_structure': {'objectifs_et_consignes': []},
                  'consignes_permanentes_du_dossier': 'Ne jamais proposer de date.'}
        out = control_payload_for(charge, ['a'])
        self.assertEqual([s['id'] for s in out['sources']], ['incoming', 'a'])
        self.assertNotIn('exemples_du_cabinet', out)
        self.assertNotIn('apprentissage_metier', out)
        self.assertIn('dossier_structure', out)                                            # décisions validées de l'avocat
        self.assertIn('consignes_permanentes_du_dossier', out)
        self.assertEqual(len(charge['sources']), 3)                                        # la charge de rédaction n'est pas modifiée


# ================================================================================================ 3. questions d'abord
class QuestionsDabord(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.etat = self.f.c['state_dir']
        self.addCleanup(rp.clear, self.etat)

    def travail(self, kind, origin, args=None):
        job = self.d.enqueue(kind, args or {}, origin=origin)
        return {'state_dir': self.etat, 'job_id': job, 'matter': '', 'automatic': origin == 'automatic'}

    def test_mission_de_l_avocat_cede_de_facon_bornee(self):
        mission = self.travail('refresh_brief', 'user', {'matter': 'DOS-001'})
        dormi = []
        self.assertEqual(rp.yield_to_questions(dict(mission), dormi.append), 0)              # aucune question : aucune attente
        rp.mark(self.etat)
        self.assertEqual(rp.yield_to_questions(dict(mission), dormi.append, max_seconds=3), 3)   # même borne que les travaux automatiques
        self.assertEqual(len(dormi), 3)

    def test_la_question_ne_s_attend_pas_elle_meme(self):
        question = self.travail('assistant_answer', 'user', {'message': '1', 'thread': 't'})
        rp.mark(self.etat)
        self.assertEqual(rp.yield_to_questions(question, lambda s: None, max_seconds=3), 0)

    def test_travail_inconnu_ou_controle_n_attend_pas(self):
        rp.mark(self.etat)
        self.assertEqual(rp.yield_to_questions({'state_dir': self.etat, 'job_id': 999999, 'automatic': False}, lambda s: None, max_seconds=3), 0)
        self.assertEqual(rp.yield_to_questions({'state_dir': self.etat, 'job_id': None, 'automatic': False}, lambda s: None, max_seconds=3), 0)

    def test_avant_chaque_appel_seulement(self):
        from agent import arret5643
        mission = self.travail('refresh_brief', 'user', {'matter': 'DOS-001'})
        rp.mark(self.etat)
        attentes = []
        with arret5643.job_context(self.etat, mission['job_id'], 'DOS-001', False), \
                patch('agent.rapide5680.yield_to_questions', side_effect=lambda job: attentes.append(dict(job)) or 0):
            arret5643.before_model_call({'state_dir': self.etat})
        self.assertEqual(len(attentes), 1)                                                   # avant l'appel, jamais pendant


if __name__ == '__main__':
    unittest.main()

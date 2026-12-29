"""5.6.134 (J134-25) : la réponse s'affiche pendant que l'IA l'écrit. Faux services de bouclage ; aucun modèle, aucun réseau."""
import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_v56109_historique as t109
from agent import ecriture134 as E, integration
from agent.common import HTTP, Stop

DURAND, MARTIN = t109.DURAND, t109.MARTIN
REPONSE = json.dumps({'answer': 'Bonjour [PERSONNE_1],\nle délai court jusqu’au « 11 janvier ». 😀', 'source_ids': [], 'limits': [], 'proposed_actions': []})


class Service:
    """Rend les lignes données, telles quelles, à tout POST."""

    def __init__(self, essai, lignes):
        faux = self
        self.recu = []

        class G(BaseHTTPRequestHandler):
            def log_message(self, *_a):
                pass

            def do_POST(self):
                faux.recu.append(json.loads(self.rfile.read(int(self.headers['Content-Length']))))
                self.send_response(200)
                self.end_headers()
                for x in lignes:
                    self.wfile.write((x + '\n').encode())

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), G)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        essai.addCleanup(self.serveur.server_close)
        essai.addCleanup(self.serveur.shutdown)
        self.http = HTTP('http://127.0.0.1:%d' % self.serveur.server_port, local_only=True, timeout=5)


def sse(evenements):
    return [x for ev in evenements for x in ('data: ' + (ev if isinstance(ev, str) else json.dumps(ev)), '')]


def morceaux(n=7):
    return [REPONSE[i:i + n] for i in range(0, len(REPONSE), n)]


class Partiel(unittest.TestCase):
    def test_json_ouvert_a_tout_endroit(self):
        entier = json.loads(REPONSE)['answer']
        for brut in (REPONSE, json.dumps(json.loads(REPONSE), ensure_ascii=False)):
            vus = [E.reponse_partielle(brut[:i]) for i in range(len(brut) + 1)]
            self.assertTrue(all(entier.startswith(v) for v in vus))      # jamais un caractère abîmé, jamais un texte qui recule
            self.assertEqual(vus[-1], entier)
        self.assertEqual(E.reponse_partielle('{"limits":["answer"]'), '')

    def test_fichier_prive_efface_et_noms_retablis(self):
        with TemporaryDirectory() as d, patch.object(E, 'PAS', 0):
            with E.suivre(d, 12) as suivi, E.etape('chat'):
                self.assertIs(E.courant(), suivi)
                suivi.retablir = lambda t: t.replace('[PERSONNE_1]', 'Mme \\"Zoé\\"')
                vus = []
                for m in morceaux(3):
                    suivi(m)
                    f = Path(d) / E.DOSSIER / '12.json'
                    if f.exists():
                        vus.append(json.loads(f.read_text(encoding='utf-8'))['texte'])
                self.assertFalse([v for v in vus if '[' in v])            # un marqueur incomplet n'est jamais montré
                self.assertIn('Mme "Zoé"', vus[-1])
                with E.etape('verify'):
                    self.assertIsNone(E.courant())                        # une relecture faite en chemin ne s'affiche pas
            self.assertEqual(list((Path(d) / E.DOSSIER).iterdir()), [])
            self.assertIsNone(E.courant())


class Transport(unittest.TestCase):
    def appeler(self, lignes, chemin):
        s, recu = Service(self, lignes), []
        s.http.suivi134 = recu.append
        return s.http.json('POST', chemin, {'stream': True}), recu, s

    def test_openai(self):
        evs = [{'id': 'x', 'choices': [{'delta': {'content': m}}]} for m in morceaux()] + [{'choices': [{'delta': {}, 'finish_reason': 'stop'}]}, {'choices': [], 'usage': {'prompt_tokens': 5, 'completion_tokens': 9}}, '[DONE]']
        r, recu, _ = self.appeler(sse(evs), '/v1/chat/completions')
        self.assertEqual((r['choices'][0]['message']['content'], r['choices'][0]['finish_reason'], r['usage']['completion_tokens']), (REPONSE, 'stop', 9))
        self.assertEqual(len(recu), len(morceaux()))

    def test_anthropic(self):
        evs = [{'type': 'message_start', 'message': {'usage': {'input_tokens': 5, 'output_tokens': 1}}}, {'type': 'content_block_start', 'index': 0, 'content_block': {'type': 'text', 'text': ''}}]
        evs += [{'type': 'content_block_delta', 'index': 0, 'delta': {'type': 'text_delta', 'text': m}} for m in morceaux()]
        evs += [{'type': 'message_delta', 'delta': {'stop_reason': 'end_turn'}, 'usage': {'output_tokens': 9}}, {'type': 'message_stop'}]
        r, _, _ = self.appeler(sse(evs), '/messages')
        self.assertEqual((r['content'][0]['text'], r['stop_reason'], r['usage']), (REPONSE, 'end_turn', {'input_tokens': 5, 'output_tokens': 9}))

    def test_flux_coupe_ou_en_erreur_jamais_un_succes(self):
        for lignes, chemin in ((sse([{'choices': [{'delta': {'content': 'moitié'}}]}]), '/v1/chat/completions'), (sse([{'type': 'message_start', 'message': {}}]), '/messages'),
                               (sse([{'error': {'message': 'panne'}}]), '/v1/chat/completions')):
            with self.assertRaisesRegex(Stop, 'generation_ia_incomplete'):
                self.appeler(lignes, chemin)

    def test_service_qui_repond_d_un_bloc(self):
        r, recu, _ = self.appeler([json.dumps({'choices': [{'message': {'content': REPONSE}, 'finish_reason': 'stop'}]})], '/v1/chat/completions')
        self.assertEqual((r['choices'][0]['message']['content'], recu), (REPONSE, []))

    def test_ollama(self):
        lignes = [json.dumps({'message': {'content': m}}) for m in morceaux()] + [json.dumps({'done': True, 'done_reason': 'stop', 'message': {}})]
        r, recu, _ = self.appeler(lignes, '/api/chat')
        self.assertEqual((r['message']['content'], ''.join(recu)), (REPONSE, REPONSE))

    def test_sans_personne_a_l_ecran_rien_ne_change(self):
        s = Service(self, [json.dumps({'choices': []})])
        self.assertEqual(s.http.json('POST', '/v1/chat/completions', {'stream': False}), {'choices': []})


class Ecran(t109.Base):
    def question(self):
        r = self.demander(DURAND)
        self.d.db.execute("UPDATE assistant_messages SET status='running' WHERE id=?", (r['message_id'],))
        self.d.db.commit()
        return r

    def test_proprietaire_seul(self):
        r = self.question()
        with patch.object(E, 'PAS', 0), E.suivre(self.state, r['message_id']) as suivi:
            suivi(REPONSE[:40])
            for args in ({'fil': r['thread_id']}, {'travail': str(r['job_id'])}):
                lu = self.api('ecriture', DURAND, args=args)['json']
                self.assertEqual(lu['etat'], 'running')
                self.assertTrue(lu['texte'].startswith('Bonjour'))
                self.assertNotEqual(self.api('ecriture', MARTIN, args=args)['status'], '200 OK')
        self.assertEqual(self.api('ecriture', DURAND, args={'fil': r['thread_id']})['json'], {'etat': 'running', 'texte': ''})
        for args in ({}, {'travail': '0'}, {'travail': '1 OR 1=1'}, {'fil': '../secret'}):
            self.assertNotEqual(self.api('ecriture', DURAND, args=args)['status'], '200 OK')

    def test_efface_apres_la_reponse_et_apres_une_panne(self):
        for echec in (False, True):
            r = self.demander(DURAND, 'Quel est le délai de recours contre ZORVAL, pièce par pièce ?')
            vus = []

            def chat(*_a, **_k):
                with E.etape('chat'):
                    s = E.courant()
                    s.debut()
                    s(REPONSE)
                    s.ecrire()
                vus.append(E.lire(self.d, DURAND, travail=str(r['job_id']))['texte'])
                if echec:
                    raise Stop('generation_ia_incomplete')
                return {'answer': 'Réponse contrôlée.', 'sources': [], 'proposed_actions': []}
            with patch('agent.workspace.chat', chat), patch('agent.dav.DAV'):
                try:
                    integration.answer_question(self.d, {'message': r['message_id'], 'thread': r['thread_id'], 'matter': 'DOS-001', 'auteur': DURAND[0]})
                except Stop as ex:
                    self.assertTrue(echec, ex)
            self.assertTrue(vus[0].startswith('Bonjour'))
            self.assertEqual(list((Path(self.state) / E.DOSSIER).iterdir()), [])


if __name__ == '__main__':
    unittest.main()

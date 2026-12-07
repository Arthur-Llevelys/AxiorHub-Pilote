"""5.6.118 (lot E) : faux serveurs de bouclage pour les essais du moteur local (tests ``test_v56118_moteur`` et parcours ``P118e``).

- ``FauxMoteur`` : serveur compatible OpenAI (``llama_server`` ou ``unsloth``) : ``GET /v1/models``, ``GET /props`` (llama-server seulement),
  ``POST /v1/chat/completions``, ``POST /v1/embeddings``. Clé « Bearer » exigée si ``cle`` est donnée (401 sinon). Vision et embeddings
  réglables. Pour Unsloth, si la requête active les outils (``enable_tools: true``) et que ``recherches`` est donné, la réponse rapporte
  des appels ``web_search`` déjà exécutés (format relu par ``moteur56118.recherches_de``).
- ``FauxOllama`` : ``/api/show`` et ``/api/chat`` (une ligne NDJSON) qui notent les messages reçus.

Chaque requête est notée (``journal`` : méthode, chemin, corps, en-tête d'autorisation présent ou non) ; la réponse du modèle est donnée par
``repondre(corps)`` (texte, ou dict sérialisé en JSON). Aucun vrai modèle, aucun réseau hors bouclage, données fictives.
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import threading

DEFAUT = 'Une mise en demeure est une interpellation fictive du débiteur.'


class _Base:
    def _demarrer(self, gestion):
        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), gestion)
        self.serveur.daemon_threads = True
        self.url = 'http://127.0.0.1:%d' % self.serveur.server_address[1]
        self.fil = threading.Thread(target=self.serveur.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()

    def corps(self, chemin):
        with self.verrou:
            return [c for m, p, c, _a in self.journal if p == chemin]


def _gestion(faux):
    class Gestion(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _json(self, valeur, code=200, ndjson=False):
            brut = json.dumps(valeur).encode() + (b'\n' if ndjson else b'')
            self.send_response(code)
            self.send_header('Content-Type', 'application/x-ndjson' if ndjson else 'application/json')
            self.send_header('Content-Length', str(len(brut)))
            self.end_headers()
            self.wfile.write(brut)

        def _noter(self, corps):
            with faux.verrou:
                faux.journal.append((self.command, self.path, corps, bool(self.headers.get('Authorization'))))

        def do_GET(self):
            self._noter(None)
            return faux.get(self)

        def do_POST(self):
            corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            self._noter(corps)
            return faux.post(self, corps)
    return Gestion


class FauxMoteur(_Base):
    def __init__(self, famille='llama_server', modeles=('Qwen3.5-9B-Q4_K_M',), cle='', vision=False, embeddings=True, json_ok=True,
                 repondre=None, recherches=(), contexte=32768, version='b9999-fictif'):
        self.famille, self.modeles, self.cle = famille, list(modeles), cle
        self.vision, self.embeddings, self.json_ok = vision, embeddings, json_ok
        self.repondre = repondre or (lambda corps: DEFAUT)
        self.recherches, self.contexte, self.version = list(recherches), contexte, version
        self.journal, self.verrou = [], threading.Lock()
        self._demarrer(_gestion(self))

    def _autorise(self, h):
        return not self.cle or h.headers.get('Authorization') == 'Bearer ' + self.cle

    def get(self, h):
        if not self._autorise(h):
            return h._json({'error': {'message': 'Invalid API Key', 'type': 'authentication_error'}}, 401)
        if h.path == '/v1/models':
            return h._json({'object': 'list', 'data': [{'id': m, 'object': 'model', 'owned_by': self.famille, 'meta': {'n_ctx_train': 262144}} for m in self.modeles]})
        if h.path == '/props' and self.famille == 'llama_server':
            return h._json({'build_info': self.version, 'model_path': 'C:/modeles/%s.gguf' % self.modeles[0],
                            'default_generation_settings': {'n_ctx': self.contexte}})
        return h._json({'error': 'introuvable'}, 404)

    def post(self, h, corps):
        if not self._autorise(h):
            return h._json({'error': {'message': 'Invalid API Key', 'type': 'authentication_error'}}, 401)
        if h.path == '/v1/embeddings':
            if not self.embeddings:
                return h._json({'error': {'message': 'embeddings not enabled'}}, 501)
            entrees = corps.get('input') if isinstance(corps.get('input'), list) else [corps.get('input')]   # une empreinte par entrée
            return h._json({'object': 'list', 'data': [{'object': 'embedding', 'index': n, 'embedding': [0.01 * (n + 1)] * 64}
                                                       for n in range(len(entrees))][::-1], 'model': corps.get('model')})
        if h.path != '/v1/chat/completions':
            return h._json({'error': 'introuvable'}, 404)
        if corps.get('model') not in self.modeles:
            return h._json({'error': {'message': 'model not found'}}, 404)
        image = any(isinstance(m.get('content'), list) and any(isinstance(x, dict) and x.get('type') == 'image_url' for x in m['content'])
                    for m in corps.get('messages') or [] if isinstance(m, dict))
        if image and not self.vision:
            return h._json({'error': {'message': 'image input is not supported by this model'}}, 500)
        if corps.get('response_format') and not self.json_ok:
            return h._json({'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': 'pas du JSON'}, 'finish_reason': 'stop'}]})
        texte = self.repondre(corps)
        if ((corps.get('response_format') or {}).get('json_schema') or {}).get('name') == 'essai':
            texte = {'reponse': DEFAUT}                                       # essai du moteur (moteur56118.essai)
        if corps.get('response_format') and isinstance(texte, str) and not texte.lstrip().startswith('{'):
            texte = json.dumps({'reponse': texte}, ensure_ascii=False)
        if isinstance(texte, (dict, list)):
            texte = json.dumps(texte, ensure_ascii=False)
        message = {'role': 'assistant', 'content': texte}
        if self.famille == 'unsloth' and corps.get('enable_tools') is True and self.recherches:
            message['tool_calls'] = [{'id': 'appel-%d' % n, 'type': 'function', 'function': {'name': 'web_search', 'arguments': json.dumps({'query': q})}}
                                     for n, q in enumerate(self.recherches)]
        return h._json({'id': 'fictif', 'object': 'chat.completion', 'model': corps.get('model'),
                        'choices': [{'index': 0, 'message': message, 'finish_reason': 'stop'}],
                        'usage': {'prompt_tokens': 120, 'completion_tokens': 40, 'total_tokens': 160}})

    def requetes_chat(self):
        return self.corps('/v1/chat/completions')


class FauxOllama(_Base):
    def __init__(self, modeles=('qwen3:8b',), repondre=None, contexte=32768):
        self.modeles, self.contexte = list(modeles), contexte
        self.repondre = repondre or (lambda corps: DEFAUT)
        self.journal, self.verrou = [], threading.Lock()
        self._demarrer(_gestion(self))

    def get(self, h):
        if h.path == '/api/version':
            return h._json({'version': '0.12.99'})
        return h._json({'error': 'introuvable'}, 404)

    def post(self, h, corps):
        if h.path == '/api/show':
            if corps.get('model') not in self.modeles:
                return h._json({'error': 'model not found'}, 404)
            return h._json({'capabilities': ['completion'], 'details': {'parameter_size': '8.2B', 'family': 'qwen3'},
                            'model_info': {'qwen3.context_length': self.contexte}})
        if h.path == '/api/chat':
            texte = self.repondre(corps)
            if isinstance(texte, (dict, list)):
                texte = json.dumps(texte, ensure_ascii=False)
            return h._json({'message': {'role': 'assistant', 'content': texte}, 'done': True, 'done_reason': 'stop',
                            'prompt_eval_count': 120, 'eval_count': 40}, ndjson=True)
        return h._json({'error': 'introuvable'}, 404)

    def requetes_chat(self):
        return self.corps('/api/chat')

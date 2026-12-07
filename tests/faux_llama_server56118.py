"""5.6.118 (lot E2, volet 2) : FAUX ``llama-server`` pour les essais du pilotage (aucun vrai binaire, aucun vrai modèle, bouclage seulement).

Lancé par ``pilote_moteur56118.demarrer`` à la place du programme extrait (``lanceur`` remplacé dans les essais). Il lit les options utiles
(``--port``, ``--alias``, ``--host``) et la clé dans ``LLAMA_API_KEY`` (jamais sur la ligne de commande), répond à ``/health`` (public, comme
llama.cpp), ``/v1/models``, ``/props``, ``/v1/chat/completions`` (clé « Bearer » exigée) et refuse ``/v1/embeddings`` (501, comme
llama-server lancé sans ``--embeddings`` ; avec ``--embeddings`` : empreintes fictives, et plus de conversation). ``AXH_FAUX_TRACE`` : fichier où il note sa ligne de commande et la PRÉSENCE de la clé (jamais la
clé). ``AXH_FAUX_ECHEC=1`` : s'arrête aussitôt avec un message d'erreur (essai de l'état « erreur » et des relances bornées).
"""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys


def option(nom, defaut=''):
    args = sys.argv[1:]
    return args[args.index(nom) + 1] if nom in args and args.index(nom) + 1 < len(args) else defaut


def main():
    cle = os.environ.get('LLAMA_API_KEY', '')
    trace = os.environ.get('AXH_FAUX_TRACE')
    if trace:
        with open(trace, 'a', encoding='utf-8') as f:
            f.write(json.dumps({'argv': sys.argv[1:], 'cle_presente': bool(cle), 'llama_env': sorted(k for k in os.environ if k.startswith('LLAMA_'))}) + '\n')
    if os.environ.get('AXH_FAUX_ECHEC') == '1':
        print('error: failed to load model (faux binaire)', flush=True)
        sys.exit(1)
    alias = option('--alias', 'modele-fictif')
    port = int(option('--port', '0'))
    host = option('--host', '127.0.0.1')

    class Gestion(BaseHTTPRequestHandler):
        def log_message(self, *_a):
            pass

        def _json(self, valeur, code=200):
            brut = json.dumps(valeur).encode()
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(brut)))
            self.end_headers()
            self.wfile.write(brut)

        def _autorise(self):
            return not cle or self.headers.get('Authorization') == 'Bearer ' + cle

        def do_GET(self):
            if self.path in ('/health', '/v1/health'):
                return self._json({'status': 'ok'})
            if not self._autorise():
                return self._json({'error': {'message': 'Invalid API Key'}}, 401)
            if self.path == '/v1/models':
                return self._json({'object': 'list', 'data': [{'id': alias, 'object': 'model', 'meta': {'n_ctx_train': 262144}}]})
            if self.path == '/props':
                return self._json({'build_info': 'b13023-fictif', 'model_path': option('-m'), 'default_generation_settings': {'n_ctx': int(option('-c', '0'))}})
            return self._json({'error': 'introuvable'}, 404)

        def do_POST(self):
            corps = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
            if not self._autorise():
                return self._json({'error': {'message': 'Invalid API Key'}}, 401)
            if self.path == '/v1/embeddings':
                if '--embeddings' in sys.argv:                  # seconde instance (index de recherche) : une empreinte fictive par entrée
                    entrees = corps.get('input') if isinstance(corps.get('input'), list) else [corps.get('input')]
                    return self._json({'object': 'list', 'model': alias, 'data': [{'object': 'embedding', 'index': n, 'embedding': [0.02] * 32}
                                                                                 for n in range(len(entrees))]})
                return self._json({'error': {'message': 'This server does not support embeddings. Start it with `--embeddings`'}}, 501)
            if '--embeddings' in sys.argv:
                return self._json({'error': {'message': 'This server does not support chat completions (embeddings only)'}}, 501)
            if self.path != '/v1/chat/completions':
                return self._json({'error': 'introuvable'}, 404)
            image = any(isinstance(m.get('content'), list) for m in corps.get('messages') or [] if isinstance(m, dict))
            if image and '--mmproj' not in sys.argv:
                return self._json({'error': {'message': 'image input is not supported'}}, 500)
            texte = 'Une mise en demeure est une interpellation fictive du débiteur.'
            if corps.get('response_format'):
                texte = json.dumps({'reponse': texte}, ensure_ascii=False)
            return self._json({'choices': [{'index': 0, 'message': {'role': 'assistant', 'content': texte}, 'finish_reason': 'stop'}],
                               'usage': {'prompt_tokens': 20, 'completion_tokens': 12}})

    serveur = ThreadingHTTPServer((host, port), Gestion)
    print('main: server is listening on http://%s:%d (faux binaire)' % (host, port), flush=True)
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()

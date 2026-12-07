"""5.6.118 (lot M) : faux Open WebUI 0.13.5 des essais du lot M (``test_v56118_openwebui``) et du parcours ``P118m``.

Celui de la 5.6.112 (``test_v56112_openwebui.FauxOpenWebUI`` : formes relevées sur la 0.13.5), complété : toutes les requêtes notées
(méthode, chemin, corps : M4 les relit toutes), modèles proposés par connexion compatible OpenAI active dont la clé est juste (moteur local),
``/api/version``, ``/api/v1/configs/tool_servers/verify``, connexion Ollama active. Aucun réseau ; données fictives.
"""
import json

from test_v56112_openwebui import FauxOpenWebUI


class FauxOWUI(FauxOpenWebUI):
    """Faux Open WebUI 0.13.5 : toutes les requêtes notées (méthode, chemin, corps) ; modèles proposés par connexion active."""

    def __init__(self, **k):
        super().__init__(**k)
        self.requetes = []
        self.par_connexion = {}       # adresse compatible OpenAI -> (clé attendue, modèles)
        self.version = '0.13.5'
        self.verify_statut = 200
        self.ollama = {'ENABLE_OLLAMA_API': True, 'OLLAMA_BASE_URLS': ['http://host.docker.internal:11434'], 'OLLAMA_API_CONFIGS': {}}

    def __call__(self, methode, chemin, corps):
        self.requetes.append((methode, chemin, json.loads(json.dumps(corps)) if corps is not None else None))
        if chemin == '/api/version':
            return 200, {'version': self.version}
        if chemin == '/api/v1/configs/tool_servers/verify':
            return self.verify_statut, {'ok': self.verify_statut == 200}
        if chemin == '/api/models':
            statut, data = super().__call__(methode, chemin, corps)
            urls, keys = self.openai['OPENAI_API_BASE_URLS'], self.openai['OPENAI_API_KEYS']
            for i, url in enumerate(urls):
                conf = (self.openai.get('OPENAI_API_CONFIGS') or {}).get(str(i)) or {}
                cle, modeles = self.par_connexion.get(url, ('', ()))
                if modeles and conf.get('enable', True) and (i < len(keys) and keys[i] == cle):
                    data['data'] += [{'id': m, 'owned_by': 'openai'} for m in modeles]
            return statut, data
        return super().__call__(methode, chemin, corps)

    def serveur(self, ident):
        return next((s for s in self.serveurs['TOOL_SERVER_CONNECTIONS'] if (s.get('info') or {}).get('id') == ident), None)

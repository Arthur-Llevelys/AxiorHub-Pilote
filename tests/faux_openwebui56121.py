"""5.6.121 (lot OW) : faux Open WebUI 0.13.5 et 0.14.0 servi en HTTP sur 127.0.0.1 (port libre), pour les essais du lot OW et le script
``scripts/qualifier-openwebui.py``. Aucune ligne d'Open WebUI : seules les formes relevées dans ses sources (étiquettes v0.13.5 et v0.14.0)
pour les routes employées par AxiorHub, et les écarts constatés entre les deux :

- 0.14.0 : ``GET /api/v1/auths/api_key`` rend un indice (« sk-…abcd »), plus la clé ; réglages d'administration ``ENABLE_TEAMS``,
  ``ENABLE_TASKS``, ``ENABLE_CALENDAR_SUBSCRIPTIONS``, ``ENABLE_CALENDAR_PUBLISHING``, ``ENABLE_CALENDAR_CALDAV`` en plus ; outils : les
  fonctions publiques ordinaires de la classe ``Tools`` sont réécrites en ``async def`` avant lecture, puis toute fonction publique qui
  n'est pas une coroutine est refusée (400) ; ``/api/v1/configs/connectors`` à côté de l'ancien ``/api/v1/configs/tool_servers``.
- 0.13.5 : clé rendue entière ; automatisations et agenda déjà présents (``ENABLE_AUTOMATIONS``, ``ENABLE_AUTOMATION_WEBHOOKS``,
  ``ENABLE_CALENDAR``) ; outils lus tels quels.
``casse`` : chemins (préfixes) qui répondent 404, pour simuler une version qui aurait retiré une route. Données fictives seulement.
"""
import ast
import inspect
import json
import threading
import time
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import uuid


class Ndjson(list):
    pass


def reecrire_en_async(source):
    """Fonctions publiques ordinaires de ``Tools`` (non appelées par ``self.``) passées en ``async def`` — comportement de la 0.14.0."""
    arbre = ast.parse(source)
    lignes = source.split('\n')
    for noeud in arbre.body:
        if isinstance(noeud, ast.ClassDef) and noeud.name == 'Tools':
            appelees = {n.attr for n in ast.walk(noeud) if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == 'self'}
            for f in noeud.body:
                if (isinstance(f, ast.FunctionDef) and not f.decorator_list and not f.name.startswith('_') and f.name not in appelees
                        and lignes[f.lineno - 1][f.col_offset:].startswith('def ')):
                    l = lignes[f.lineno - 1]
                    lignes[f.lineno - 1] = l[:f.col_offset] + 'async ' + l[f.col_offset:]
    return '\n'.join(lignes)


def charger_outil(source, version):
    """Lit l'outil comme le ferait cette version ; lève ``ValueError`` avec un message lisible sinon."""
    if version >= (0, 14, 0):
        source = reecrire_en_async(source)
    module = types.ModuleType('outil_faux_owui')
    exec(compile(source, 'outil.py', 'exec'), module.__dict__)
    tools = module.Tools()
    publiques = [getattr(tools, n) for n in dir(tools) if not n.startswith('_') and callable(getattr(tools, n))
                 and not inspect.isclass(getattr(tools, n))]
    if version >= (0, 14, 0):
        synchrones = [f.__name__ for f in publiques if not inspect.iscoroutinefunction(f)]
        if synchrones:
            raise ValueError('Methods must be defined with async def: ' + ', '.join(synchrones[:5]))
    return tools


class FauxOpenWebUI:
    def __init__(self, version='0.14.0', casse=()):
        self.version = version
        self.vt = tuple(int(x) for x in version.split('.'))
        self.casse = tuple(casse)
        self.users, self.sessions, self.cles = {}, {}, {}
        self.chats, self.folders, self.tools, self.valves, self.skills, self.prompts, self.models = {}, {}, {}, {}, {}, {}, {}
        self.journal = []
        self.admin = {'SHOW_ADMIN_DETAILS': True, 'WEBUI_URL': '', 'ENABLE_SIGNUP': True, 'ENABLE_API_KEYS': True,
                      'ENABLE_API_KEYS_ENDPOINT_RESTRICTIONS': False, 'API_KEYS_ALLOWED_ENDPOINTS': '', 'DEFAULT_USER_ROLE': 'pending',
                      'DEFAULT_GROUP_ID': '', 'JWT_EXPIRES_IN': '4w', 'ENABLE_COMMUNITY_SHARING': False, 'ENABLE_MESSAGE_RATING': True,
                      'ENABLE_FOLDERS': True, 'ENABLE_CHANNELS': False, 'ENABLE_CALENDAR': True, 'ENABLE_AUTOMATIONS': True,
                      'ENABLE_AUTOMATION_WEBHOOKS': True, 'ENABLE_MEMORIES': True, 'ENABLE_NOTES': True, 'ENABLE_MFA': False}
        if self.vt >= (0, 14, 0):
            self.admin.update({'ENABLE_TEAMS': False, 'ENABLE_TASKS': False, 'ENABLE_CALENDAR_SUBSCRIPTIONS': True,
                               'ENABLE_CALENDAR_PUBLISHING': True, 'ENABLE_CALENDAR_CALDAV': True})
        self.permissions = {'workspace': {'models': False}, 'sharing': {'public_chats': False}, 'chat': {'delete': True, 'export': True, 'temporary': True},
                            'features': {'api_keys': False, 'web_search': True, 'code_interpreter': True}, 'settings': {'interface': True}}
        self.configs_models = {'DEFAULT_MODELS': '', 'MODEL_ORDER_LIST': []}
        self.audio = {'tts': {'ENGINE': '', 'VOICE': 'alloy'}, 'stt': {'ENGINE': ''}}
        self.openai = {'ENABLE_OPENAI_API': True, 'OPENAI_API_BASE_URLS': [], 'OPENAI_API_KEYS': [], 'OPENAI_API_CONFIGS': {}}
        self.ollama = {'ENABLE_OLLAMA_API': False, 'OLLAMA_BASE_URLS': [], 'OLLAMA_API_CONFIGS': {}}
        self.tool_servers = {'TOOL_SERVER_CONNECTIONS': []}
        self.serveur = None

    # ------------------------------------------------------------------------------------------------ authentification
    def qui(self, cle):
        uid = self.sessions.get(cle) or self.cles.get(cle)
        return self.users.get(uid) if uid else None

    def _jeton(self, uid):
        t = 'jeton-session-' + uuid.uuid4().hex
        self.sessions[t] = uid
        return t

    def _utilisateur(self, nom, courriel, mot, role):
        uid = str(uuid.uuid4())
        self.users[uid] = {'id': uid, 'name': nom, 'email': courriel, 'role': role, 'password': mot, 'profile_image_url': '/user.png'}
        return uid

    def _public(self, u):
        return {k: u[k] for k in ('id', 'name', 'email', 'role', 'profile_image_url')}

    def _chat(self, c):
        return {'id': c['id'], 'user_id': c['user_id'], 'title': c['chat'].get('title', ''), 'chat': c['chat'], 'folder_id': c.get('folder_id'),
                'archived': c.get('archived', False), 'pinned': c.get('pinned', False), 'meta': c.get('meta', {}),
                'created_at': c['created_at'], 'updated_at': c['updated_at']}

    # ------------------------------------------------------------------------------------------------ routes
    def __call__(self, methode, chemin, corps=None, cle=''):
        self.journal.append((methode, chemin))
        p = urlsplit(chemin)
        q = {k: v[0] for k, v in parse_qs(p.query).items()}
        c = p.path
        if any(c.startswith(x) for x in self.casse):
            return 404, {'detail': 'Not Found'}
        if c == '/health':
            return 200, {'status': True}
        if c == '/api/version':
            return 200, {'version': self.version}
        if c == '/api/config':
            return 200, {'name': 'Open WebUI', 'version': self.version, 'features': {'enable_signup': self.admin['ENABLE_SIGNUP']}}
        if c == '/api/v1/auths/signup' and methode == 'POST':
            if self.users and not self.admin['ENABLE_SIGNUP']:
                return 403, {'detail': 'Access prohibited'}
            role = 'admin' if not self.users else 'pending'
            uid = self._utilisateur(corps.get('name'), corps.get('email'), corps.get('password'), role)
            return 200, dict(self._public(self.users[uid]), token=self._jeton(uid))
        if c == '/api/v1/auths/signin' and methode == 'POST':
            for u in self.users.values():
                if u['email'] == (corps or {}).get('email') and u['password'] == (corps or {}).get('password'):
                    return 200, dict(self._public(u), token=self._jeton(u['id']))
            return 400, {'detail': 'The email or password provided is incorrect.'}
        moi = self.qui(cle)
        if moi is None:
            return 401, {'detail': 'Not authenticated'}
        admin = moi['role'] == 'admin'
        if c == '/api/v1/auths/api_key':
            if methode == 'POST':
                if not admin and not self.permissions['features'].get('api_keys'):
                    return 403, {'detail': 'API key creation is not allowed.'}
                for k, uid in list(self.cles.items()):
                    if uid == moi['id']:
                        del self.cles[k]
                k = 'sk-' + uuid.uuid4().hex
                self.cles[k] = moi['id']
                return 200, {'api_key': k}
            k = next((k for k, uid in self.cles.items() if uid == moi['id']), '')
            if not k:
                return 404, {'detail': 'API key not found'}
            return 200, {'api_key': k if self.vt < (0, 14, 0) else k[:3] + '…' + k[-4:]}
        if c == '/api/models':
            return 200, {'data': [{'id': m, 'name': m, 'owned_by': 'openai'} for m in self.models]}
        if c == '/api/v1/chats/all':
            return 200, Ndjson(self._chat(x) for x in self.chats.values() if x['user_id'] == moi['id'])
        if c in ('/api/v1/chats/', '/api/v1/chats'):
            page = int(q.get('page') or 1)
            lignes = [{'id': x['id'], 'title': x['chat'].get('title', ''), 'updated_at': x['updated_at'], 'created_at': x['created_at']}
                      for x in self.chats.values() if x['user_id'] == moi['id']]
            return 200, lignes[(page - 1) * 60:page * 60]
        if c == '/api/v1/chats/new' and methode == 'POST':
            fid = corps.get('folder_id')
            if fid and fid not in self.folders:
                return 404, {'detail': 'Folder not found'}
            ident = str(uuid.uuid4())
            maintenant = int(time.time())
            self.chats[ident] = {'id': ident, 'user_id': moi['id'], 'chat': dict(corps.get('chat') or {}), 'folder_id': fid,
                                 'created_at': maintenant, 'updated_at': maintenant}
            return 200, self._chat(self.chats[ident])
        if c == '/api/v1/chats/import' and methode == 'POST':
            out = []
            for item in corps.get('chats') or []:
                ident = str(uuid.uuid4())
                self.chats[ident] = {'id': ident, 'user_id': moi['id'], 'chat': dict(item.get('chat') or {}), 'folder_id': item.get('folder_id'),
                                     'meta': item.get('meta') or {}, 'archived': bool(item.get('archived')), 'pinned': bool(item.get('pinned')),
                                     'created_at': item.get('created_at') or int(time.time()), 'updated_at': item.get('updated_at') or int(time.time())}
                out.append(self._chat(self.chats[ident]))
            return 200, out
        if c.startswith('/api/v1/chats/'):
            morceaux = c[len('/api/v1/chats/'):].split('/')
            x = self.chats.get(morceaux[0])
            if not x or x['user_id'] != moi['id']:
                return 401, {'detail': 'Not authenticated'}
            if len(morceaux) == 1:
                if methode == 'GET':
                    return 200, self._chat(x)
                if methode == 'DELETE':
                    del self.chats[x['id']]
                    return 200, True
                x['chat'].update(corps.get('chat') or {})
                x['updated_at'] = int(time.time())
                return 200, self._chat(x)
            if morceaux[1:] == ['folder'] and methode == 'POST':
                if corps.get('folder_id') and corps['folder_id'] not in self.folders:
                    return 404, {'detail': 'Folder not found'}
                x['folder_id'] = corps.get('folder_id')
                return 200, self._chat(x)
            if len(morceaux) == 3 and morceaux[1] == 'messages' and methode == 'DELETE':
                hist = (x['chat'].get('history') or {}).get('messages') or {}
                hist.pop(morceaux[2], None)
                x['chat']['messages'] = [m for m in x['chat'].get('messages') or [] if m.get('id') != morceaux[2]]
                return 200, True
            return 404, {'detail': 'Not Found'}
        if c in ('/api/v1/folders/', '/api/v1/folders'):
            if methode == 'GET':
                return 200, [dict(f) for f in self.folders.values() if f['user_id'] == moi['id']]
            ident = str(uuid.uuid4())
            self.folders[ident] = {'id': ident, 'user_id': moi['id'], 'name': corps.get('name'), 'data': {}, 'parent_id': None}
            return 200, dict(self.folders[ident])
        if c.startswith('/api/v1/folders/'):
            morceaux = c[len('/api/v1/folders/'):].split('/')
            f = self.folders.get(morceaux[0])
            if not f or f['user_id'] != moi['id']:
                return 404, {'detail': 'Folder not found'}
            if len(morceaux) == 1:
                return 200, dict(f)
            if morceaux[1:] == ['update'] and methode == 'POST':
                if 'name' in corps:
                    f['name'] = corps['name']
                if isinstance(corps.get('data'), dict):
                    f['data'] = dict(f['data'], **corps['data'])
                return 200, dict(f)
            return 404, {'detail': 'Not Found'}
        # ---- réservé aux administrateurs
        if not admin:
            return 401, {'detail': 'You do not have permission to access this resource.'}
        if c == '/api/v1/auths/admin/config':
            if methode == 'GET':
                return 200, dict(self.admin)
            if any(k == 'ENABLE_MFA' or k.startswith('MFA_') for k in corps) and cle in self.cles:
                return 403, {'detail': 'A human administrator session is required to change MFA settings'}
            self.admin.update({k: v for k, v in corps.items() if k in self.admin})
            return 200, dict(self.admin)
        if c == '/api/v1/auths/add' and methode == 'POST':
            uid = self._utilisateur(corps.get('name'), corps.get('email'), corps.get('password'), corps.get('role') or 'user')
            return 200, dict(self._public(self.users[uid]), token=self._jeton(uid))
        if c in ('/api/v1/users/', '/api/v1/users'):
            terme = str(q.get('query') or '').lower()
            liste = [self._public(u) for u in self.users.values() if terme in (u['email'] + ' ' + u['name']).lower()]
            return 200, {'users': liste, 'total': len(liste)}
        if c.startswith('/api/v1/users/') and c.endswith('/update') and methode == 'POST':
            u = self.users.get(c.split('/')[4])
            if not u:
                return 404, {'detail': 'User not found'}
            u.update({k: corps[k] for k in ('role', 'name', 'email', 'profile_image_url', 'password') if k in corps})
            return 200, self._public(u)
        if c == '/api/v1/users/default/permissions':
            if methode == 'POST':
                self.permissions = json.loads(json.dumps(corps))
            return 200, json.loads(json.dumps(self.permissions))
        if c == '/api/v1/configs/models':
            if methode == 'POST':
                self.configs_models = dict(corps)
            return 200, dict(self.configs_models)
        if c == '/api/v1/configs/tool_servers' or (c == '/api/v1/configs/connectors' and self.vt >= (0, 14, 0)):
            if methode == 'POST':
                self.tool_servers = dict(corps)
            return 200, dict(self.tool_servers)
        if c == '/api/v1/audio/config':
            return 200, json.loads(json.dumps(self.audio))
        if c == '/api/v1/audio/config/update' and methode == 'POST':
            self.audio = {'tts': corps.get('tts') or {}, 'stt': corps.get('stt') or {}}
            return 200, json.loads(json.dumps(self.audio))
        if c in ('/openai/config', '/ollama/config'):
            return 200, dict(self.openai if c.startswith('/openai') else self.ollama)
        if c in ('/openai/config/update', '/ollama/config/update') and methode == 'POST':
            cible = self.openai if c.startswith('/openai') else self.ollama
            cible.update(corps or {})
            return 200, dict(cible)
        if c in ('/api/v1/tools/', '/api/v1/tools'):
            return 200, [{'id': t['id'], 'name': t['name']} for t in self.tools.values()]
        if c == '/api/v1/tools/create' and methode == 'POST':
            try:
                charger_outil(corps.get('content') or '', self.vt)
            except Exception as ex:   # noqa: BLE001 — refus lisible, comme Open WebUI
                return 400, {'detail': str(ex)[:300]}
            self.tools[corps['id']] = dict(corps)
            return 200, dict(corps)
        if c.startswith('/api/v1/tools/id/'):
            morceaux = c[len('/api/v1/tools/id/'):].split('/')
            t = self.tools.get(morceaux[0])
            if not t:
                return 404, {'detail': 'Not Found'}
            suite = morceaux[1:]
            if not suite:
                return 200, dict(t)
            if suite == ['update'] and methode == 'POST':
                try:
                    charger_outil(corps.get('content') or '', self.vt)
                except Exception as ex:   # noqa: BLE001
                    return 400, {'detail': str(ex)[:300]}
                t.update(corps)
                return 200, dict(t)
            if suite == ['valves']:
                return 200, dict(self.valves.get(t['id']) or {})
            if suite == ['valves', 'update'] and methode == 'POST':
                self.valves[t['id']] = dict(corps)
                return 200, dict(corps)
            if suite == ['valves', 'spec']:
                try:
                    charger_outil(t.get('content') or '', self.vt)
                except Exception as ex:   # noqa: BLE001
                    return 400, {'detail': str(ex)[:300]}
                return 200, {'properties': {}}
            if suite == ['access', 'update'] and methode == 'POST':
                t['access_grants'] = corps.get('access_grants')
                return 200, dict(t)
            return 404, {'detail': 'Not Found'}
        if c == '/api/v1/skills/create' and methode == 'POST':
            self.skills[corps['id']] = dict(corps)
            return 200, dict(corps)
        if c.startswith('/api/v1/skills/id/'):
            morceaux = c[len('/api/v1/skills/id/'):].split('/')
            s = self.skills.get(morceaux[0])
            if not s:
                return 404, {'detail': 'Not Found'}
            if morceaux[1:] == ['update'] and methode == 'POST':
                s.update(corps)
            elif morceaux[1:] == ['access', 'update'] and methode == 'POST':
                s['access_grants'] = corps.get('access_grants')
            return 200, dict(s)
        if c in ('/api/v1/prompts/', '/api/v1/prompts'):
            return 200, [dict(x) for x in self.prompts.values()]
        if c == '/api/v1/prompts/create' and methode == 'POST':
            ident = str(uuid.uuid4())
            self.prompts[ident] = dict(corps, id=ident)
            return 200, dict(self.prompts[ident])
        if c.startswith('/api/v1/prompts/id/'):
            morceaux = c[len('/api/v1/prompts/id/'):].split('/')
            x = self.prompts.get(morceaux[0])
            if not x:
                return 404, {'detail': 'Not Found'}
            if morceaux[1:] == ['update']:
                x.update(corps)
            elif morceaux[1:] == ['access', 'update']:
                x['access_grants'] = corps.get('access_grants')
            return 200, dict(x)
        if c == '/api/v1/models/create' and methode == 'POST':
            if corps['id'] in self.models:
                return 401, {'detail': 'Model ID is already taken.'}
            self.models[corps['id']] = dict(corps)
            return 200, dict(corps)
        if c == '/api/v1/models/model':
            m = self.models.get(q.get('id'))
            return (200, dict(m)) if m else (404, {'detail': 'Not Found'})
        if c == '/api/v1/models/model/update' and methode == 'POST':
            m = self.models.get(q.get('id'))
            if not m:
                return 404, {'detail': 'Not Found'}
            m.update(corps)
            return 200, dict(m)
        if c == '/api/v1/models/model/access/update' and methode == 'POST':
            m = self.models.get(corps.get('id'))
            if not m:
                return 404, {'detail': 'Not Found'}
            m['access_grants'] = corps.get('access_grants')
            return 200, dict(m)
        return 404, {'detail': 'Not Found'}

    # ------------------------------------------------------------------------------------------------ serveur HTTP local
    def demarrer(self):
        faux = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _traiter(self):
                taille = int(self.headers.get('Content-Length') or 0)
                brut = self.rfile.read(taille) if taille else b''
                try:
                    corps = json.loads(brut.decode('utf-8')) if brut else None
                except ValueError:
                    corps = None
                auth = str(self.headers.get('Authorization') or '')
                cle = auth[7:] if auth.startswith('Bearer ') else ''
                statut, rep = faux(self.command, self.path, corps, cle)
                if isinstance(rep, Ndjson):
                    donnees, genre = ''.join(json.dumps(x) + '\n' for x in rep).encode('utf-8'), 'application/x-ndjson'
                else:
                    donnees, genre = json.dumps(rep).encode('utf-8'), 'application/json'
                self.send_response(statut)
                self.send_header('Content-Type', genre)
                self.send_header('Content-Length', str(len(donnees)))
                self.end_headers()
                self.wfile.write(donnees)
            do_GET = do_POST = do_DELETE = _traiter

        self.serveur = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()
        return 'http://127.0.0.1:%d' % self.serveur.server_address[1]

    def arreter(self):
        if self.serveur:
            self.serveur.shutdown()
            self.serveur.server_close()

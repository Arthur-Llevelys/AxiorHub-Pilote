#!/usr/bin/env python3
"""5.6.121 (lot OW6) : rejoue sur une instance Open WebUI d'ESSAI toutes les routes employées par AxiorHub Pilote, avec des données fictives.

Sert à la tâche GitHub Actions ``openwebui-qualif.yml`` (dernière image officielle démarrée dans un conteneur, chaque semaine et à la
demande) et aux essais du banc (faux Open WebUI local). N'importe rien d'AxiorHub ni d'Open WebUI ; bibliothèque standard seulement.

Groupes rejoués (mêmes méthodes, mêmes chemins, mêmes formes de corps qu'AxiorHub) : version et santé, comptes, clés d'API, réglages
d'administration (dont l'extinction des fonctions qui doublent AxiorHub), droits par défaut, conversations, dossiers, liens
(conversation rangée dans un dossier), miroir (copie, réécriture, retrait d'un message), voix, connexions, outils (l'outil AxiorHub
réel est chargé par Open WebUI), compétences, invites, modèle « AxiorHub Avocat ».

Garde-fous : seule une adresse locale est acceptée (127.0.0.1, localhost, ::1) ; comptes et contenus fictifs (domaine example.test) ;
aucun service extérieur n'est joint par ce script. Résultat lisible : JSON (``--sortie``) et tableau Markdown (``--resume``) ; code de
sortie 0 si toutes les routes répondent comme attendu, 1 s'il y a des routes en écart, 2 si l'instance n'a pas pu être jointe.

    python3 scripts/qualifier-openwebui.py --url http://127.0.0.1:3000 --attendre 600 --sortie qualif.json --resume qualif.md
"""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CLE_RX = re.compile(r'[A-Za-z0-9._\-]{8,512}')
DOUBLONS = ('ENABLE_CALENDAR_CALDAV', 'ENABLE_AUTOMATIONS', 'ENABLE_AUTOMATION_WEBHOOKS', 'ENABLE_TASKS', 'ENABLE_TEAMS')
PUBLIC = [{'principal_type': 'user', 'principal_id': '*', 'permission': 'read'}]
LOCAUX = ('127.0.0.1', 'localhost', '::1')


class Injoignable(Exception):
    pass


class _SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Client:
    def __init__(self, base, delai=60):
        p = urllib.parse.urlsplit(base)
        if p.scheme != 'http' or p.hostname not in LOCAUX or p.username or p.password or p.query:
            raise SystemExit('Adresse refusée : seule une instance locale d’essai (http://127.0.0.1:PORT) est qualifiée.')
        self.base, self.delai = base.rstrip('/'), delai
        self.ouvrir = urllib.request.build_opener(urllib.request.ProxyHandler({}), _SansRedirection()).open

    def appel(self, methode, chemin, corps=None, jeton='', brut=False):
        entetes = {'Accept': 'application/json'}
        donnees = None
        if corps is not None:
            entetes['Content-Type'] = 'application/json'
            donnees = json.dumps(corps).encode('utf-8')
        if jeton:
            entetes['Authorization'] = 'Bearer ' + jeton
        req = urllib.request.Request(self.base + chemin, data=donnees, method=methode, headers=entetes)
        try:
            with self.ouvrir(req, timeout=self.delai) as r:
                statut, contenu = r.status, r.read(20_000_000)
        except urllib.error.HTTPError as ex:
            statut, contenu = ex.code, ex.read(200_000)
        except (urllib.error.URLError, OSError) as ex:
            raise Injoignable(str(ex)) from None
        if brut:
            return statut, contenu.decode('utf-8', 'replace')
        try:
            return statut, json.loads(contenu.decode('utf-8')) if contenu else None
        except ValueError:
            return statut, None


class Qualification:
    def __init__(self, client, outil_source):
        self.c, self.outil_source = client, outil_source
        self.lignes, self.infos = [], {}

    def noter(self, groupe, methode, chemin, statut, ok, remarque=''):
        self.lignes.append({'groupe': groupe, 'methode': methode, 'route': re.sub(r'[0-9a-f]{8}-[0-9a-f-]{27,}', '{id}', chemin),
                            'statut': statut, 'resultat': 'ok' if ok else 'ecart', 'remarque': str(remarque)[:300]})
        return ok

    def verifier(self, groupe, methode, chemin, corps=None, jeton='', admis=(200,), forme=None, remarque='', brut=False):
        statut, rep = self.c.appel(methode, chemin, corps, jeton, brut=brut)
        ok = statut in admis and (forme is None or statut != 200 or forme(rep))
        self.noter(groupe, methode, chemin, statut, ok, remarque if ok else (remarque or 'réponse inattendue'))
        return statut, rep

    # ------------------------------------------------------------------------------------------------ déroulé
    def attendre(self, delai):
        fin = time.monotonic() + delai
        while True:
            try:
                statut, _ = self.c.appel('GET', '/health')
                if statut == 200:
                    return True
            except Injoignable:
                pass
            if time.monotonic() >= fin:
                return False
            time.sleep(3)

    def jouer(self):
        est_dict, est_liste = (lambda r: isinstance(r, dict)), (lambda r: isinstance(r, list))
        _s, version = self.verifier('version', 'GET', '/api/version', forme=lambda r: isinstance(r, dict) and bool(r.get('version')))
        self.infos['version'] = str((version or {}).get('version') or '')
        self.verifier('version', 'GET', '/api/config', forme=est_dict)
        # ---- comptes : premier administrateur (instance neuve), comme install-openwebui.py
        mot_admin = secrets.token_urlsafe(16)
        statut, admin = self.verifier('comptes', 'POST', '/api/v1/auths/signup',
                                      {'name': 'Administrateur essai', 'email': 'admin@example.test', 'password': mot_admin},
                                      forme=lambda r: isinstance(r, dict) and r.get('role') == 'admin' and bool(r.get('token')))
        if statut != 200 or not isinstance(admin, dict) or not admin.get('token'):
            return
        session = admin['token']
        self.verifier('comptes', 'POST', '/api/v1/auths/signin', {'email': 'admin@example.test', 'password': mot_admin},
                      forme=lambda r: isinstance(r, dict) and bool(r.get('token')))
        # ---- clés d'API : création, puis relecture (entière en 0.13.5, indice seulement en 0.14 : AxiorHub en crée alors une nouvelle)
        _s, cree = self.verifier('cles_api', 'POST', '/api/v1/auths/api_key', jeton=session,
                                 forme=lambda r: isinstance(r, dict) and bool(CLE_RX.fullmatch(str(r.get('api_key') or ''))))
        cle = str((cree or {}).get('api_key') or '')
        statut, relue = self.c.appel('GET', '/api/v1/auths/api_key', None, session)
        valeur = str((relue or {}).get('api_key') or '') if isinstance(relue, dict) else ''
        genre = 'entiere' if valeur == cle else ('indice' if valeur else 'absente')
        self.infos['cle_relue'] = genre
        self.noter('cles_api', 'GET', '/api/v1/auths/api_key', statut, statut == 200 and genre in ('entiere', 'indice'),
                   {'entiere': 'clé rendue entière', 'indice': 'indice seulement : AxiorHub crée une nouvelle clé (5.6.121)'}.get(genre, 'clé non relue'))
        if not CLE_RX.fullmatch(cle):
            return
        # ---- réglages d'administration (avec la clé, champs de double authentification jamais renvoyés)
        _s, conf = self.verifier('reglages_admin', 'GET', '/api/v1/auths/admin/config', jeton=cle,
                                 forme=lambda r: isinstance(r, dict) and 'ENABLE_API_KEYS' in r)
        if isinstance(conf, dict):
            presents = [k for k in DOUBLONS if k in conf]
            self.infos['doublons_presents'] = presents
            corps = {k: v for k, v in conf.items() if not (k == 'ENABLE_MFA' or str(k).startswith('MFA_') or k == 'sessions_revoked')}
            corps.update({'ENABLE_API_KEYS': True}, **{k: False for k in presents})
            self.verifier('reglages_admin', 'POST', '/api/v1/auths/admin/config', corps, cle, forme=est_dict)
            _s, relu = self.c.appel('GET', '/api/v1/auths/admin/config', None, cle)
            eteintes = isinstance(relu, dict) and all(relu.get(k) is False for k in presents)
            self.noter('reglages_admin', 'GET', '/api/v1/auths/admin/config', _s, _s == 200 and eteintes,
                       'fonctions qui doublent AxiorHub éteintes : ' + (', '.join(presents) or 'aucune dans cette version'))
        _s, perm = self.verifier('reglages_admin', 'GET', '/api/v1/users/default/permissions', jeton=cle, forme=est_dict)
        if isinstance(perm, dict):
            perm = json.loads(json.dumps(perm))
            perm.setdefault('features', {})['api_keys'] = True
            self.verifier('reglages_admin', 'POST', '/api/v1/users/default/permissions', perm, cle)
        _s, modeles_conf = self.verifier('reglages_admin', 'GET', '/api/v1/configs/models', jeton=cle, forme=est_dict)
        if isinstance(modeles_conf, dict):
            self.verifier('reglages_admin', 'POST', '/api/v1/configs/models', modeles_conf, cle, forme=est_dict)
        # ---- comptes créés par AxiorHub
        mot = secrets.token_urlsafe(16)
        _s, durand = self.verifier('comptes', 'POST', '/api/v1/auths/add',
                                   {'name': 'DURAND Essai', 'email': 'durand@example.test', 'password': mot, 'role': 'user'}, cle,
                                   forme=lambda r: isinstance(r, dict) and bool(r.get('id')))
        self.verifier('comptes', 'GET', '/api/v1/users/?query=' + urllib.parse.quote('durand@example.test', safe=''), jeton=cle,
                      forme=lambda r: 'durand@example.test' in json.dumps(r))
        if not isinstance(durand, dict) or not durand.get('id'):
            return
        uid = urllib.parse.quote(str(durand['id']), safe='')
        self.verifier('comptes', 'POST', '/api/v1/users/%s/update' % uid,
                      {'role': 'user', 'name': 'DURAND Essai', 'email': 'durand@example.test', 'profile_image_url': '/user.png'}, cle)
        _s, sd = self.verifier('comptes', 'POST', '/api/v1/auths/signin', {'email': 'durand@example.test', 'password': mot},
                               forme=lambda r: isinstance(r, dict) and bool(r.get('token')))
        jeton_d = str((sd or {}).get('token') or '') if isinstance(sd, dict) else ''
        _s, kd = self.verifier('cles_api', 'POST', '/api/v1/auths/api_key', jeton=jeton_d,
                               forme=lambda r: isinstance(r, dict) and bool(CLE_RX.fullmatch(str(r.get('api_key') or ''))))
        cle_d = str((kd or {}).get('api_key') or '') if isinstance(kd, dict) else ''
        if not CLE_RX.fullmatch(cle_d):
            return
        # ---- dossiers et conversations (avec la clé du compte, comme « Conversations IA »)
        self.verifier('dossiers', 'GET', '/api/v1/folders/', jeton=cle_d, forme=est_liste)
        _s, dossier = self.verifier('dossiers', 'POST', '/api/v1/folders/', {'name': 'DOS-001 KERVILAC'}, cle_d,
                                    forme=lambda r: isinstance(r, dict) and bool(r.get('id')))
        fid = str((dossier or {}).get('id') or '') if isinstance(dossier, dict) else ''
        if fid:
            q = urllib.parse.quote(fid, safe='')
            self.verifier('dossiers', 'GET', '/api/v1/folders/' + q, jeton=cle_d, forme=est_dict)
            self.verifier('dossiers', 'POST', '/api/v1/folders/%s/update' % q, {'data': {'system_prompt': 'Consignes fictives du dossier DOS-001.'}}, cle_d)
            self.verifier('dossiers', 'POST', '/api/v1/folders/%s/update' % q, {'name': 'DOS-001 KERVILAC c. ZORVAL'}, cle_d)
        conversation = {'title': 'DOS-001 — essai', 'models': [], 'messages': [], 'history': {'messages': {}, 'currentId': None}, 'tags': [],
                        'params': {}, 'files': [], 'timestamp': int(time.time() * 1000)}
        _s, chat = self.verifier('conversations', 'POST', '/api/v1/chats/new', {'chat': conversation, 'folder_id': None}, cle_d,
                                 forme=lambda r: isinstance(r, dict) and bool(r.get('id')))
        cid = str((chat or {}).get('id') or '') if isinstance(chat, dict) else ''
        self.verifier('conversations', 'GET', '/api/v1/chats/?page=1', jeton=cle_d, forme=est_liste)
        self.verifier('conversations', 'GET', '/api/v1/chats/?page=1&include_folders=true&status=all', jeton=cle_d, forme=est_liste)
        if cid:
            q = urllib.parse.quote(cid, safe='')
            m1, m2 = 'aaaaaaaa-0000-4000-8000-000000000001', 'aaaaaaaa-0000-4000-8000-000000000002'
            messages = {m1: {'id': m1, 'parentId': None, 'childrenIds': [m2], 'role': 'user', 'content': 'Question fictive (DURAND).',
                             'timestamp': int(time.time())},
                        m2: {'id': m2, 'parentId': m1, 'childrenIds': [], 'role': 'assistant', 'content': 'Réponse fictive.', 'timestamp': int(time.time())}}
            neuf = dict(conversation, messages=list(messages.values()), history={'messages': messages, 'currentId': m2})
            self.verifier('miroir', 'POST', '/api/v1/chats/' + q, {'chat': neuf}, cle_d, forme=est_dict)
            self.verifier('conversations', 'GET', '/api/v1/chats/' + q, jeton=cle_d,
                          forme=lambda r: isinstance(r, dict) and isinstance(r.get('chat'), dict))
            self.verifier('miroir', 'DELETE', '/api/v1/chats/%s/messages/%s' % (q, m2), jeton=cle_d, admis=(200,),
                          remarque='retrait d’une copie de message (0.13.5 et suivantes)')
            if fid:
                self.verifier('liens', 'POST', '/api/v1/chats/%s/folder' % q, {'folder_id': fid}, cle_d)
                _s, relue = self.c.appel('GET', '/api/v1/chats/' + q, None, cle_d)
                self.noter('liens', 'GET', '/api/v1/chats/' + q, _s, _s == 200 and isinstance(relue, dict) and relue.get('folder_id') == fid,
                           'conversation rangée dans le dossier')
                self.verifier('miroir', 'POST', '/api/v1/chats/new', {'chat': dict(conversation, title='DOS-001 — copie'), 'folder_id': fid}, cle_d,
                              forme=lambda r: isinstance(r, dict) and bool(r.get('id')))
        self.verifier('conversations', 'GET', '/api/v1/chats/all', jeton=cle_d, brut=True,
                      forme=lambda r: all(json.loads(x) is not None for x in str(r).splitlines() if x.strip()), remarque='export NDJSON')
        self.verifier('conversations', 'POST', '/api/v1/chats/import', {'chats': [{
            'chat': dict(conversation, title='DOS-001 — importée'), 'meta': {'axiorhub_sync': 'essai'}, 'folder_id': fid or None, 'pinned': False,
            'archived': False, 'created_at': int(time.time()), 'updated_at': int(time.time())}]}, cle_d,
            forme=lambda r: isinstance(r, list) and bool(r) and isinstance(r[0], dict) and bool(r[0].get('id')))
        # ---- voix (0.13.5 : 500 possible après enregistrement si Whisper ne peut se charger ; réglage relu)
        _s, voix = self.verifier('voix', 'GET', '/api/v1/audio/config', jeton=cle, forme=est_dict)
        if isinstance(voix, dict):
            statut, _r = self.c.appel('POST', '/api/v1/audio/config/update', {'tts': voix.get('tts') or {}, 'stt': voix.get('stt') or {}}, cle)
            _s2, relue = self.c.appel('GET', '/api/v1/audio/config', None, cle)
            self.noter('voix', 'POST', '/api/v1/audio/config/update', statut,
                       statut == 200 or (statut == 500 and isinstance(relue, dict) and relue.get('tts') == voix.get('tts')),
                       'réglage relu' if statut == 500 else '')
        # ---- connexions
        for lecture, ecriture in (('/openai/config', '/openai/config/update'), ('/ollama/config', '/ollama/config/update')):
            _s, conf_c = self.verifier('connexions', 'GET', lecture, jeton=cle, forme=est_dict)
            if isinstance(conf_c, dict):
                self.verifier('connexions', 'POST', ecriture, conf_c, cle, forme=est_dict)
        _s, serveurs = self.verifier('connexions', 'GET', '/api/v1/configs/tool_servers', jeton=cle, forme=est_dict,
                                     remarque='ancien chemin, gardé par la 0.14 (« Connectors »)')
        if isinstance(serveurs, dict):
            self.verifier('connexions', 'POST', '/api/v1/configs/tool_servers', serveurs, cle, forme=est_dict)
        self.verifier('connexions', 'GET', '/api/models', jeton=cle, forme=est_dict)
        # ---- outil AxiorHub (chargé par Open WebUI : la 0.14 exige des fonctions « async def »)
        if self.outil_source:
            forme_outil = {'id': 'axiorhub', 'name': 'AxiorHub Pilote', 'content': self.outil_source,
                           'meta': {'description': 'Outil fictif de qualification (AxiorHub Pilote)', 'manifest': {}}}
            statut, _r = self.verifier('outils', 'POST', '/api/v1/tools/create', forme_outil, cle, forme=est_dict,
                                       remarque='l’outil AxiorHub est chargé par Open WebUI')
            if statut == 200:
                self.verifier('outils', 'GET', '/api/v1/tools/id/axiorhub', jeton=cle, forme=est_dict)
                _s, valves = self.verifier('outils', 'GET', '/api/v1/tools/id/axiorhub/valves', jeton=cle)
                voulues = dict(valves) if isinstance(valves, dict) else {}
                voulues.update({'AXIORHUB_API_URL': 'https://cabinet.example.test/agent-courriel/api/v1', 'AXIORHUB_API_TOKEN': 'jeton-fictif-' + 'x' * 40})
                self.verifier('outils', 'POST', '/api/v1/tools/id/axiorhub/valves/update', voulues, cle)
                self.verifier('outils', 'GET', '/api/v1/tools/id/axiorhub/valves/spec', jeton=cle)
                self.verifier('outils', 'POST', '/api/v1/tools/id/axiorhub/access/update', {'access_grants': PUBLIC}, cle)
                self.verifier('outils', 'POST', '/api/v1/tools/id/axiorhub/update', forme_outil, cle)
        self.verifier('outils', 'GET', '/api/v1/tools/', jeton=cle, forme=est_liste)
        # ---- compétences, invites, modèle
        competence = {'id': 'axiorhub-essai', 'name': 'Compétence fictive', 'description': 'Compétence approuvée dans AxiorHub Pilote',
                      'content': 'Texte fictif de compétence.'}
        self.verifier('competences', 'POST', '/api/v1/skills/create', competence, cle)
        self.verifier('competences', 'GET', '/api/v1/skills/id/axiorhub-essai', jeton=cle, forme=est_dict)
        self.verifier('competences', 'POST', '/api/v1/skills/id/axiorhub-essai/update', dict(competence, content='Texte fictif modifié.'), cle)
        self.verifier('competences', 'POST', '/api/v1/skills/id/axiorhub-essai/access/update', {'access_grants': PUBLIC}, cle)
        self.verifier('invites', 'GET', '/api/v1/prompts/', jeton=cle, forme=est_liste)
        _s, invite = self.verifier('invites', 'POST', '/api/v1/prompts/create', {'command': 'essai-axiorhub', 'name': 'Invite fictive',
                                                                                 'content': 'Texte fictif.'}, cle, forme=est_dict)
        iid = str((invite or {}).get('id') or '') if isinstance(invite, dict) else ''
        if iid:
            q = urllib.parse.quote(iid, safe='')
            self.verifier('invites', 'POST', '/api/v1/prompts/id/%s/update' % q, {'command': 'essai-axiorhub', 'name': 'Invite fictive',
                                                                                   'content': 'Texte fictif modifié.'}, cle)
            self.verifier('invites', 'POST', '/api/v1/prompts/id/%s/access/update' % q, {'access_grants': PUBLIC}, cle)
        modele = {'id': 'axiorhub-avocat', 'base_model_id': None, 'name': 'AxiorHub Avocat',
                  'meta': {'description': 'Modèle fictif de qualification', 'toolIds': ['axiorhub'] if self.outil_source else [], 'skillIds': []},
                  'params': {'system': 'Consignes fictives.'}}
        self.verifier('modele', 'POST', '/api/v1/models/create', modele, cle)
        self.verifier('modele', 'GET', '/api/v1/models/model?id=axiorhub-avocat', jeton=cle, forme=est_dict)
        self.verifier('modele', 'POST', '/api/v1/models/model/update?id=axiorhub-avocat', dict(modele, params={'system': 'Consignes modifiées.'}), cle)
        self.verifier('modele', 'POST', '/api/v1/models/model/access/update', {'id': 'axiorhub-avocat', 'access_grants': PUBLIC}, cle)

    def rapport(self):
        ecarts = [x for x in self.lignes if x['resultat'] != 'ok']
        return {'version_open_webui': self.infos.get('version', ''), 'routes': len(self.lignes), 'ecarts': len(ecarts),
                'resultat': 'reussi' if self.lignes and not ecarts else 'ecarts', 'infos': self.infos, 'lignes': self.lignes}


def markdown(r, image=''):
    titre = '## Qualification d’Open WebUI %s pour AxiorHub Pilote' % (r.get('version_open_webui') or '?')
    tete = [titre, '', ('Image : `%s`' % image) if image else '', '',
            '**Résultat : %s** — %d appels, %d en écart.' % ('réussi' if r['resultat'] == 'reussi' else 'routes en écart', r['routes'], r['ecarts']), '']
    if r['infos'].get('cle_relue'):
        tete.append('- Clé d’API relue : %s' % r['infos']['cle_relue'])
    if 'doublons_presents' in r['infos']:
        tete.append('- Fonctions qui doublent AxiorHub présentes et éteintes : %s' % (', '.join(r['infos']['doublons_presents']) or 'aucune'))
    tete += ['', '| Groupe | Méthode | Route | Statut | Résultat | Remarque |', '|---|---|---|---|---|---|']
    for x in r['lignes']:
        tete.append('| %s | %s | `%s` | %s | %s | %s |' % (x['groupe'], x['methode'], x['route'], x['statut'],
                                                          'ok' if x['resultat'] == 'ok' else '**écart**', x['remarque'].replace('|', '/')))
    return '\n'.join(tete) + '\n'


def main(argv=None):
    p = argparse.ArgumentParser(description='Qualifier une instance locale d’essai d’Open WebUI pour AxiorHub Pilote (données fictives).')
    p.add_argument('--url', default='http://127.0.0.1:3000')
    p.add_argument('--attendre', type=int, default=0, help='secondes d’attente du démarrage (/health)')
    p.add_argument('--outil', default=str(ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py'), help='source de l’outil AxiorHub (vide : sans outil)')
    p.add_argument('--image', default='', help='image essayée (affichée dans le résumé)')
    p.add_argument('--sortie', default='')
    p.add_argument('--resume', default='')
    a = p.parse_args(argv)
    source = Path(a.outil).read_text(encoding='utf-8') if a.outil and Path(a.outil).is_file() else ''
    q = Qualification(Client(a.url), source)
    try:
        if not q.attendre(max(0, a.attendre)):
            print('Open WebUI ne répond pas sur %s.' % a.url)
            return 2
        q.jouer()
    except Injoignable as ex:
        q.noter('version', 'GET', '(instance)', 0, False, 'instance injoignable pendant la qualification : %s' % ex)
    r = q.rapport()
    texte = markdown(r, a.image)
    if a.sortie:
        Path(a.sortie).write_text(json.dumps(r, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    if a.resume:
        Path(a.resume).write_text(texte, encoding='utf-8')
    sys.stdout.write(texte)
    return 0 if r['resultat'] == 'reussi' else 1


if __name__ == '__main__':
    os.environ.setdefault('PYTHONIOENCODING', 'utf-8')
    sys.exit(main())

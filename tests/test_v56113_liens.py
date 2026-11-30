"""5.6.113, lot 4 : conversations Open WebUI rattachées au bon dossier (``agent/openwebui_liens56113.py``).

Services réels (``conversations56112.ouvrir``, routes ``web440.api``, ``conversation56111.dossier`` et droits ``membres5650``, ``Desk.work_once``,
outil ``integrations/openwebui/axiorhub_tool.py``) ; Open WebUI est un faux en mémoire (``transport``) sur https://ia.example.test, une clé par
personne. Aucun réseau. Données fictives (DURAND, MARTIN, ZORVAL, DOS-001, DOS-002, example.test).
"""
import importlib.util
import io
import json
from pathlib import Path
import re
import socket
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from agent import conversations56112 as CV, membres5650, openwebui_liens56113 as L, openwebui_reglage56112 as R, web440
from agent.common import Stop, private_json
from agent.desk import Desk
from agent.vault567 import write
import test_agent as fx

ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
OWUI = 'https://ia.example.test'
DURAND = ('durand@example.test', 'avocat')
MARTIN = ('martin@example.test', 'avocat')
CLES = {'cle-fictive-durand-0123456789': 'durand@example.test', 'cle-fictive-martin-0123456789': 'martin@example.test'}
ADMIN_CLE = 'cle-fictive-administrateur-0123'
DOS2 = {'id': 'DOS-002', 'client_name': 'ZORVAL', 'path': '/Dossiers/ZORVAL', 'references': ['DOS-002'], 'aliases': ['ZORVAL'], 'correspondents': []}


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def setUpModule():
    global _p1, _p2
    _p1 = patch.object(socket.socket, 'connect', _reseau_interdit)
    _p2 = patch.object(socket, 'create_connection', _reseau_interdit)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


class FauxOpenWebUI:
    """Conversations et dossiers d'Open WebUI 0.13.5, propres à chaque compte (formes relevées sur la vraie) ; pages de 2 conversations."""
    recoit_cle = True
    PAGE = 2

    def __init__(self):
        self.chats, self.dossiers, self.appels, self.n, self.t = {}, {}, [], 0, 1_000

    def conversation(self, qui, titre, message='', dossier=None):
        self.n += 1
        self.t += 10
        ident = 'conv-%04d-fictive' % self.n
        msgs = [{'id': 'm1', 'role': 'user', 'content': message}] if message else []
        self.chats[ident] = {'id': ident, 'user': qui, 'title': titre, 'folder_id': dossier, 'updated_at': self.t, 'created_at': self.t,
                             'chat': {'title': titre, 'messages': msgs, 'history': {'messages': {}, 'currentId': None}}}
        return ident

    def dossier(self, qui, nom):
        self.n += 1
        ident = 'dossier-%04d' % self.n
        self.dossiers[ident] = {'id': ident, 'user': qui, 'name': nom, 'parent_id': None}
        return ident

    def __call__(self, methode, chemin, corps, cle):
        self.appels.append((methode, chemin, corps, cle))
        qui = CLES.get(cle)
        if not qui:
            return 401, {'detail': 'Not authenticated'}
        p = urlsplit(chemin)
        if p.path == '/api/v1/chats/' and methode == 'GET':
            page = int(parse_qs(p.query).get('page', ['1'])[0])
            mes = sorted((c for c in self.chats.values() if c['user'] == qui), key=lambda c: -c['updated_at'])
            tranche = mes[(page - 1) * self.PAGE: page * self.PAGE]
            # 0.13.5 (essai réel du 28/11/2026) : la liste ne porte pas le dossier (ChatTitleIdResponse) ; seule la conversation le donne
            return 200, [{k: c[k] for k in ('id', 'title', 'updated_at', 'created_at')} for c in tranche]
        if p.path == '/api/v1/folders/':
            if methode == 'GET':
                return 200, [dict(d) for d in self.dossiers.values() if d['user'] == qui]
            if any(d['user'] == qui and d['name'] == corps['name'] for d in self.dossiers.values()):
                return 400, {'detail': 'Folder already exists'}
            return 200, dict(self.dossiers[self.dossier(qui, corps['name'])])
        if p.path == '/api/v1/chats/new':
            ident = self.conversation(qui, corps['chat']['title'], dossier=corps.get('folder_id'))
            return 200, {'id': ident}
        m = re.fullmatch(r'/api/v1/chats/([^/]+)(/folder)?', p.path)
        if m:
            c = self.chats.get(m.group(1))
            if not c or c['user'] != qui:
                return 401, {'detail': 'Not authenticated'}               # 0.13.5 : 401 pour une conversation absente ou d'autrui
            if m.group(2):
                d = self.dossiers.get(corps.get('folder_id'))
                if not d or d['user'] != qui:
                    return 404, {'detail': 'Not found'}
                c['folder_id'] = d['id']
                self.t += 10
                c['updated_at'] = self.t
                return 200, {'id': c['id']}
            return 200, json.loads(json.dumps(c))
        return 404, {'detail': 'Not Found'}

    def deplacements(self):
        return [(a[1].split('/')[4], a[2]['folder_id']) for a in self.appels if a[1].endswith('/folder')]


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        private_json(self.f.matter_file, self.f.matters + [DOS2])
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.addCleanup(membres5650.clear)
        self.state = self.f.c['state_dir']
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.d.db.execute(membres5650.SCHEMA)
        for compte, role in (DURAND, MARTIN):
            self.d.db.execute('INSERT OR REPLACE INTO membres5650(owner,name,role,first_seen,last_seen) VALUES(?,?,?,?,?)',
                              (compte, compte.split('@')[0].upper(), role, 'x', 'x'))
        self.d.db.commit()
        self.o = FauxOpenWebUI()
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        self.d.setting('workstation:url:openwebui', OWUI + '/')
        write(CV._chemin_cle_admin(self.d), ADMIN_CLE, limit=512)
        for cle, qui in CLES.items():
            write(CV._chemin_cle(self.d, qui), cle, limit=512)
        self.n = 0

    def balayer(self, qui=DURAND):
        return L.balayer(self.d, qui[0])

    def ligne(self, chat, qui=DURAND):
        return L._ligne(self.d, qui[0], OWUI, chat)

    def api(self, action, data, qui=DURAND):
        self.n += 1
        data = dict({'cle': 'cle-essai-%04d' % self.n}, **data)
        corps = json.dumps(data).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST',
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, self.auth, PREFIX, 'm56113/openwebui/liens/' + action, {}, 'POST')
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out


class Signaux(Base):
    def test_titre_seul_change_provenance_gardee(self):
        """Essai réel : la conversation du dossier, créée par AxiorHub puis vue rangée dans son dossier Open WebUI sous un autre titre,
        restait rattachée mais devenait « rangée dans le dossier Open WebUI » ; sa provenance est gardée, son titre mis à jour."""
        self.assertTrue(L.lier(self.d, DURAND[0], OWUI, 'conv-titre-fictive-1', 'DOS-001', 'axiorhub', 'confirme', 'Dossier DOS-001'))
        self.assertTrue(L.lier(self.d, DURAND[0], OWUI, 'conv-titre-fictive-1', 'DOS-001', 'dossier_owui', 'confirme', 'Dossier DEMO'))
        l = self.ligne('conv-titre-fictive-1')
        self.assertEqual((l['source'], l['etat'], l['titre']), ('axiorhub', 'confirme', 'Dossier DEMO'))

    def test_rangee_dans_le_dossier_open_webui_confirmee(self):
        c = R.Client(OWUI, 'cle-fictive-durand-0123456789')
        fid = L.dossier_owui(self.d, c, DURAND[0], OWUI, 'DOS-001', L.nom_dossier(self.f.matters[0]))
        chat = self.o.conversation(DURAND[0], 'Sans référence', dossier=fid)
        self.assertEqual(self.balayer()['etat'], 'fait')
        l = self.ligne(chat)
        self.assertEqual((l['matter'], l['source'], l['etat']), ('DOS-001', 'dossier_owui', 'confirme'))
        self.assertTrue(all(a[3] != ADMIN_CLE for a in self.o.appels))         # jamais la clé d'administrateur
        self.assertTrue(all(a[3] == 'cle-fictive-durand-0123456789' for a in self.o.appels))

    def test_reference_proposee_jamais_sur_un_nom_de_client(self):
        par_titre = self.o.conversation(DURAND[0], 'Délai de réponse DOS-002')
        par_message = self.o.conversation(DURAND[0], 'Nouvelle conversation', 'Peux-tu relire la clause du dossier dos-001 ?')
        par_nom = self.o.conversation(DURAND[0], 'Contrat ZORVAL et Client DEMO')
        self.balayer()
        self.assertEqual((self.ligne(par_titre)['matter'], self.ligne(par_titre)['etat'], self.ligne(par_titre)['source']), ('DOS-002', 'propose', 'reference'))
        self.assertEqual((self.ligne(par_message)['matter'], self.ligne(par_message)['etat']), ('DOS-001', 'propose'))
        self.assertEqual((self.ligne(par_nom)['matter'], self.ligne(par_nom)['etat']), ('', 'non_classe'))
        self.assertEqual({r['chat_id'] for r in L.non_classees(self.d, DURAND[0], OWUI)}, {par_titre, par_message, par_nom})

    def test_pagination_et_curseur_seules_les_nouvelles_conversations_relues(self):
        for i in range(5):
            self.o.conversation(DURAND[0], 'Conversation %d' % i)
        self.assertEqual(self.balayer()['lues'], 5)                               # trois pages de deux
        self.o.appels.clear()
        r = self.balayer()
        self.assertEqual(r['lues'], 0)
        self.assertFalse([a for a in self.o.appels if re.fullmatch(r'/api/v1/chats/conv-[^/?]+', a[1])])   # aucune conversation relue en détail
        nouveau = self.o.conversation(DURAND[0], 'Point DOS-001')
        self.assertEqual(self.balayer()['lues'], 1)
        self.assertEqual(self.ligne(nouveau)['etat'], 'propose')

    def test_conversation_supprimee_lien_retire(self):
        chat = self.o.conversation(DURAND[0], 'Point DOS-001')
        self.balayer()
        self.assertIsNotNone(self.ligne(chat))
        del self.o.chats[chat]
        self.assertEqual(self.balayer()['retirees'], 0)                          # relue au plus une fois par jour
        self.d.db.execute("UPDATE %s SET verifie='2000-01-01T00:00:00+00:00'" % L.TABLE)
        self.d.db.commit()
        self.assertEqual(self.balayer()['retirees'], 1)
        self.assertIsNone(self.ligne(chat))

    def test_dossier_interdit_ni_propose_ni_confirme(self):
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])
        chat = self.o.conversation(DURAND[0], 'Délai DOS-002')
        self.balayer()
        self.assertEqual(self.ligne(chat)['etat'], 'non_classe')

    def test_sans_cle_rien(self):
        CV._chemin_cle(self.d, DURAND[0]).unlink()
        self.assertEqual(self.balayer()['etat'], 'sans_cle')
        self.assertEqual(self.o.appels, [])


class Correction(Base):
    def test_rejet_jamais_repropose_et_range_dans_general(self):
        chat = self.o.conversation(DURAND[0], 'Délai DOS-002')
        self.balayer()
        out = self.api('rejeter', {'chat_id': chat, 'dossier': 'DOS-002'})
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual((self.ligne(chat)['etat'], self.ligne(chat)['matter']), ('non_classe', ''))
        general = [d for d in self.o.dossiers.values() if d['name'] == 'Général']
        self.assertEqual(len(general), 1)
        self.assertEqual(self.o.chats[chat]['folder_id'], general[0]['id'])
        self.o.chats[chat]['title'] = 'Délai DOS-002 (suite)'
        self.o.t += 10
        self.o.chats[chat]['updated_at'] = self.o.t
        self.balayer()
        self.assertEqual(self.ligne(chat)['etat'], 'non_classe')                 # jamais reproposé
        chat2 = self.o.conversation(DURAND[0], 'Autre DOS-002')
        self.balayer()
        self.assertEqual(self.api('rejeter', {'chat_id': chat2, 'dossier': 'DOS-002'})['code'], '200')
        self.assertEqual(len([d for d in self.o.dossiers.values() if d['name'] == 'Général']), 1)   # « Général » créé une fois

    def test_rattacher_a_un_dossier_accessible_et_range(self):
        chat = self.o.conversation(DURAND[0], 'Sans référence')
        self.balayer()
        out = self.api('rattacher', {'chat_id': chat, 'dossier': 'DOS-001'})
        self.assertEqual(out['code'], '200', out['body'])
        l = self.ligne(chat)
        self.assertEqual((l['matter'], l['source'], l['etat']), ('DOS-001', 'manuel', 'confirme'))
        dossier = next(d for d in self.o.dossiers.values() if d['name'] == 'DOS-001 - Client DEMO')
        self.assertEqual(self.o.chats[chat]['folder_id'], dossier['id'])
        self.assertTrue(self.d.db.execute("SELECT 1 FROM audit WHERE action='openwebui56113_lien_manuel'").fetchone())
        self.balayer()                                                            # rangé dans le dossier : reste manuel
        self.assertEqual(self.ligne(chat)['source'], 'manuel')

    def test_dossier_interdit_ou_absent_meme_404_neutre(self):
        chat = self.o.conversation(DURAND[0], 'Sans référence')
        self.balayer()
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])
        interdit = self.api('rattacher', {'chat_id': chat, 'dossier': 'DOS-002'})
        absent = self.api('rattacher', {'chat_id': chat, 'dossier': 'DOS-999'})
        self.assertEqual((interdit['code'], interdit['json']), (absent['code'], absent['json']))
        self.assertEqual(interdit['code'], '404')
        self.assertEqual(self.o.deplacements(), [])

    def test_conversation_d_autrui_inaccessible(self):
        chat = self.o.conversation(MARTIN[0], 'Point DOS-001')
        self.balayer(MARTIN)
        for action in ('rattacher', 'rejeter'):
            out = self.api(action, {'chat_id': chat, 'dossier': 'DOS-001'}, DURAND)
            self.assertEqual((out['code'], out['json']['error']), ('404', 'introuvable'), action)
        self.assertEqual(self.ligne(chat, MARTIN)['etat'], 'propose')
        self.assertEqual(self.o.deplacements(), [])

    def test_trois_roles_seulement_et_csrf(self):
        from agent import standalone_auth
        for role in ('administrateur', 'avocat', 'assistant'):
            self.assertTrue(standalone_auth.allowed(role, 'POST', '/api440/m56113/openwebui/liens/rattacher'), role)
        self.assertFalse(standalone_auth.allowed('invite', 'POST', '/api440/m56113/openwebui/liens/rattacher'))
        self.assertEqual(self.api('inconnue', {})['code'], '404')


class DossierOpenWebUI(Base):
    def test_creation_idempotente_et_dossier_existant_repris(self):
        c = R.Client(OWUI, 'cle-fictive-durand-0123456789')
        nom = L.nom_dossier(self.f.matters[0])
        self.assertEqual(nom, 'DOS-001 - Client DEMO')
        a = L.dossier_owui(self.d, c, DURAND[0], OWUI, 'DOS-001', nom)
        b = L.dossier_owui(self.d, c, DURAND[0], OWUI, 'DOS-001', nom)
        self.assertEqual(a, b)
        self.assertEqual(len([x for x in self.o.appels if x[0] == 'POST' and x[1] == '/api/v1/folders/']), 1)
        deja = self.o.dossier(DURAND[0], 'DOS-002 - ZORVAL')                     # créé à la main par la personne : repris
        self.assertEqual(L.dossier_owui(self.d, c, DURAND[0], OWUI, 'DOS-002', 'DOS-002 - ZORVAL'), deja)
        self.assertEqual(len([x for x in self.o.appels if x[0] == 'POST' and x[1] == '/api/v1/folders/']), 1)
        m = R.Client(OWUI, 'cle-fictive-martin-0123456789')                      # les dossiers sont propres à chaque personne
        self.assertNotEqual(L.dossier_owui(self.d, m, MARTIN[0], OWUI, 'DOS-001', nom), a)

    def test_conversation_du_dossier_creee_dans_son_dossier_et_rattachee(self):
        out = CV.ouvrir(self.d, DURAND[0], self.f.matters[0])
        self.assertEqual(out['mode'], 'conversation', out)
        chat = out['url'].rsplit('/', 1)[1]
        dossier = next(d for d in self.o.dossiers.values() if d['name'] == 'DOS-001 - Client DEMO')
        self.assertEqual(self.o.chats[chat]['folder_id'], dossier['id'])
        self.assertEqual((self.ligne(chat)['source'], self.ligne(chat)['etat']), ('axiorhub', 'confirme'))
        self.assertEqual([r['chat_id'] for r in L.conversations_du_dossier(self.d, DURAND[0], OWUI, 'DOS-001')], [chat])
        out = self.api('rejeter', {'chat_id': chat, 'dossier': 'DOS-001'})       # la conversation principale elle-même : « Pas ce dossier »
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(L.conversations_du_dossier(self.d, DURAND[0], OWUI, 'DOS-001'), [])


class Outil(Base):
    def env(self, qui, chat, service=True, methode='GET', outil=True):
        e = {'HTTP_AUTHORIZATION': 'Bearer jeton-fictif', 'HTTP_X_OWUI_CHAT_ID': chat, 'HTTP_X_OWUI_USER_EMAIL': qui, 'REQUEST_METHOD': methode}
        if outil:
            e['HTTP_X_OWUI_TOOL'] = '5.6.113'
        if service:
            e['axiorhub.jeton_service'] = True   # posé par web.App.authenticate quand le jeton de service est vérifié
        return e

    def reserver(self):
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])

    def test_outil_confirme_apres_controle_des_droits_et_refuse_sinon(self):
        chat = 'conv-outil-fictive-01'
        self.assertEqual(L.garde_outil(self.f.c, self.env(DURAND[0], chat), '/matters/DOS-001/exhibits', {}), {'owner': DURAND[0], 'role': 'avocat'})
        l = self.ligne(chat)
        self.assertEqual((l['matter'], l['source'], l['etat']), ('DOS-001', 'outil', 'confirme'))
        self.reserver()
        with self.assertRaisesRegex(Stop, 'introuvable'):
            L.garde_outil(self.f.c, self.env(DURAND[0], 'conv-outil-fictive-02'), '/assistance/x', {'matter': 'DOS-002'})
        self.assertIsNone(self.ligne('conv-outil-fictive-02'))


class GardeOutil(Base):
    """Relecture de sécurité 5.6.113 (point 4, A) : les droits de la personne s'appliquent à toute la requête de l'outil ; les en-têtes X-OWUI-*
    ne sont crus qu'avec le jeton de service vérifié."""

    env = Outil.env
    reserver = Outil.reserver

    def test_en_tetes_ignores_sans_le_jeton_de_service(self):
        e = self.env(DURAND[0], 'conv-outil-fictive-03', service=False)          # session, jeton personnel : jamais crus
        self.assertIsNone(L.garde_outil(self.f.c, e, '/matters/DOS-001', {}))
        self.assertFalse([k for k in e if k.startswith('HTTP_X_OWUI_')])
        L.ensure_schema(self.d)
        self.assertIsNone(self.ligne('conv-outil-fictive-03'))

    def test_jeton_de_service_injecte_par_un_frontal_pour_une_session_jamais_l_outil(self):
        e = self.env(MARTIN[0], 'conv-outil-fictive-09')
        e['HTTP_X_AXIORHUB_USER'] = DURAND[0]                                       # distribution autonome, application Nextcloud
        self.assertIsNone(L.garde_outil(self.f.c, e, '/matters/DOS-001', {}))
        self.assertFalse([k for k in e if k.startswith('HTTP_X_OWUI_')])
        for fichier in ('standalone_auth.py', 'exapp5642.py'):
            self.assertIn("'HTTP_X_OWUI_USER_EMAIL'", (ROOT / 'agent' / fichier).read_text(encoding='utf-8'), fichier)

    def test_personne_inconnue_ou_absente_refusee(self):
        with self.assertRaisesRegex(Stop, 'personne_inconnue'):
            L.garde_outil(self.f.c, self.env('inconnu@example.test', 'conv-outil-fictive-04'), '/dashboard', {})
        e = self.env('', '')
        del e['HTTP_X_OWUI_USER_EMAIL']
        with self.assertRaisesRegex(Stop, 'personne_requise'):                  # outil 5.6.113 sans la personne
            L.garde_outil(self.f.c, e, '/dashboard', {})
        autre = {'HTTP_AUTHORIZATION': 'Bearer jeton-fictif', 'axiorhub.jeton_service': True, 'REQUEST_METHOD': 'GET'}
        self.assertIsNone(L.garde_outil(self.f.c, autre, '/dashboard', {}))      # autre intégration au jeton du cabinet : inchangé

    def test_toutes_les_formes_de_designation_du_dossier(self):
        self.reserver()
        self.d.db.execute("INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES(?,?,?,?,?,?,?)",
                          ('a' * 32, 'matter:DOS-002', 'DOS-002', '', 'Fil fictif', 'x', 'x'))
        self.d.db.execute("INSERT INTO jobs(kind,args,status,created,priority,origin,matter_ref) VALUES('index','{}','done','x',50,'user','DOS-002')")
        jid = self.d.db.execute('SELECT max(id) FROM jobs').fetchone()[0]
        self.d.db.commit()
        for chemin, corps, query in (('/matters/DOS-002/memory', {}, {}), ('/autonomy/billing', {}, {'matter': 'DOS-002'}),
                                     ('/assistance/comparables/DOS-002', {}, {}), ('/threads/' + 'a' * 32, {}, {}), ('/jobs/%d' % jid, {}, {}),
                                     ('/legal-research', {'reference_dossier': 'DOS-002'}, {})):
            with self.assertRaisesRegex(Stop, 'introuvable', msg=chemin):
                L.garde_outil(self.f.c, self.env(DURAND[0], 'conv-outil-fictive-05'), chemin, corps, query)
        self.assertEqual(L.garde_outil(self.f.c, self.env(MARTIN[0], 'conv-outil-fictive-06'), '/threads/' + 'a' * 32, {}, {})['owner'], MARTIN[0])

    def test_role_et_dossiers_reserves_pour_toute_la_requete(self):
        self.d.db.execute("UPDATE membres5650 SET role='assistant' WHERE owner=?", (DURAND[0],))
        self.d.db.commit()
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            L.garde_outil(self.f.c, self.env(DURAND[0], 'conv-outil-fictive-07', methode='POST'), '/cabinet-decision-batches', {})
        self.assertTrue(L.garde_outil(self.f.c, self.env(DURAND[0], 'conv-outil-fictive-07', methode='POST'), '/assistant', {}))
        self.reserver()
        L.garde_outil(self.f.c, self.env(DURAND[0], 'conv-outil-fictive-08'), '/dashboard', {})
        self.assertIn('DOS-002', membres5650.viewer_hidden())                    # listes filtrées par la suite du traitement
        membres5650.clear()
        with self.assertRaisesRegex(Stop, 'introuvable'):
            L.controle_resultat(self.f.c, {'owner': DURAND[0], 'role': 'assistant'}, {'matter': 'DOS-002', 'facts': []})
        self.assertEqual(L.controle_resultat(self.f.c, None, {'matter': 'DOS-002'}), {'matter': 'DOS-002'})

    def test_marqueur_pose_seulement_par_le_jeton_de_service_verifie(self):
        import hashlib
        from agent import web
        app = web.App('config-fictive.json', 'auth-fictive.json')
        auth = {'hash': 'h', 'salt': '00', 'api_token_sha256': hashlib.sha256(b'jeton-de-service-fictif').hexdigest()}
        bon = {'HTTP_AUTHORIZATION': 'Bearer jeton-de-service-fictif', 'REMOTE_ADDR': '127.0.0.1'}
        self.assertTrue(app.authenticate(bon, auth))
        self.assertTrue(bon.get('axiorhub.jeton_service'))
        mauvais = {'HTTP_AUTHORIZATION': 'Bearer autre-jeton-fictif', 'REMOTE_ADDR': '127.0.0.1'}
        self.assertFalse(app.authenticate(mauvais, auth))
        self.assertNotIn('axiorhub.jeton_service', mauvais)
        source = (ROOT / 'agent' / 'web.py').read_text(encoding='utf-8')
        self.assertIn('_garde56113(cfg,env,api_path,payload,args)', source)
        self.assertIn('_resultat56113(cfg,_personne56113,result)', source)

    def test_version_de_l_outil_et_en_tete_toujours_envoye(self):
        texte = (ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py').read_text(encoding='utf-8')
        from agent import __version__   # 5.6.114 : la version de l'outil suit celle d'AxiorHub (écart signalé par version_de_l_outil)
        self.assertIn('version: ' + __version__ + '\n', texte)
        self.assertIn('"X-OWUI-Tool": OUTIL_VERSION', texte)

    def test_outil_transmet_conversation_et_personne(self):
        if 'pydantic' not in sys.modules:   # recette Linux minimale (GitHub) : pydantic simulé s'il n'est pas installé, comme test_v5693
            try:
                import pydantic  # noqa: F401
            except ImportError:
                import types
                fake = types.ModuleType('pydantic')
                fake.BaseModel = type('BaseModel', (), {})
                fake.Field = lambda default=None, **kw: default
                sys.modules['pydantic'] = fake
        spec = importlib.util.spec_from_file_location('axiorhub_tool_56113', ROOT / 'integrations' / 'openwebui' / 'axiorhub_tool.py')
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        outil = module.Tools()
        outil.valves.AXIORHUB_API_TOKEN = 'jeton-fictif-' + 'x' * 30
        import inspect
        self.assertIn('__metadata__', inspect.signature(outil.consulter_le_registre_des_pieces).parameters)
        vus = []

        class Rep:
            def read(self):
                return b'{}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def ouvrir(req, timeout=None):
            vus.append(dict(req.header_items()))
            return Rep()
        with patch.object(module, 'urlopen', ouvrir):
            outil.consulter_le_registre_des_pieces('DOS-001', __user__={'email': DURAND[0]}, __metadata__={'chat_id': 'conv-outil-fictive-01'})
            outil.consulter_le_registre_des_pieces('DOS-001')                     # appelée hors d'Open WebUI : aucun en-tête
        self.assertEqual((vus[0].get('X-owui-chat-id'), vus[0].get('X-owui-user-email')), ('conv-outil-fictive-01', DURAND[0]))
        self.assertNotIn('X-owui-chat-id', vus[1])


class Interface(Base):
    def test_onglet_et_non_classees_sans_style_ni_appel_reseau(self):
        chat = self.o.conversation(DURAND[0], 'Délai DOS-001')
        autre = self.o.conversation(DURAND[0], 'Sans référence')
        self.balayer()
        self.o.appels.clear()
        html = L.onglet_html(self.d, DURAND[0], 'avocat', self.f.matters[0])
        self.assertIn('Délai DOS-001', html)
        self.assertIn('Pas ce dossier', html)
        self.assertIn('data-api="m56113/openwebui/liens/rattacher"', html)
        self.assertIn('<datalist id="cv113-dossiers">', html)
        page = L.non_classees_html(self.d, DURAND[0], 'avocat')
        self.assertIn('Non classées', page)
        self.assertIn(autre, page)
        for h in (html, page):
            self.assertNotIn(' style=', h)
        self.assertFalse([a for a in self.o.appels if a[0] != 'GET' or '/chats/' in a[1] and 'page=' not in a[1]])   # l'affichage ne lit que la base
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        self.addCleanup(membres5650.set_reserve, self.state, 'DOS-002', [])
        self.assertNotIn('value="DOS-002"', L.onglet_html(self.d, DURAND[0], 'avocat', self.f.matters[0]))   # sélecteur : dossiers accessibles
        self.assertNotIn(chat, L.non_classees_html(self.d, MARTIN[0], 'avocat'))    # jamais les conversations d'autrui

    def test_balayage_mis_en_file_au_plus_une_fois_par_delai(self):
        self.assertTrue(L.planifier_balayage(self.d, DURAND[0]))
        self.assertFalse(L.planifier_balayage(self.d, DURAND[0]))
        self.assertTrue(self.d.work_once(only=[L.TRAVAIL]))
        self.assertFalse(L.planifier_balayage(self.d, 'sans-cle@example.test'))


if __name__ == '__main__':
    unittest.main()

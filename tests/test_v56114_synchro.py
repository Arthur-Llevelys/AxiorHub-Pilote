"""5.6.114 (lot L5, cahier § 2 point 8) : conversations de l'Open WebUI du poste recopiées dans l'Open WebUI du cabinet
(``agent/openwebui_synchro56114.py``).

Deux faux Open WebUI en mémoire (« poste » en bouclage, « cabinet » en HTTPS), aux routes et formes relevées sur Open WebUI 0.13.5 (essai
réel du 30/11/2026 : ``/chats/?include_folders=true``, ``/chats/{id}``, ``/chats/import``, ``/chats/all`` en NDJSON, fusion de l'historique
par identifiant de message, 401 pour une conversation absente). Services réels (bureau, droits, dossiers réservés ``membres5650``,
rattachements ``openwebui_liens56113``, routes ``web440.api``, file des travaux). Aucun réseau ; données fictives (DURAND, DOS-001, KERVILAC).
"""
import io
import json
import socket
import time
import unittest
import uuid
from unittest.mock import patch

from agent import common, conversations56112 as CV, membres5650, openwebui_liens56113 as L, openwebui_synchro56114 as S, sorties56113, web440
from agent.desk import Desk
from agent.openwebui_reglage56112 import Client, ErreurOpenWebUI
from agent.vault567 import write
import test_agent as fx

POSTE, CABINET = 'http://127.0.0.1:3010', 'https://ia.example.test'
DURAND = ('durand@example.test', 'avocat')
ADMIN = ('cabinet', 'administrateur')
CLE_POSTE, CLE_CABINET = 'cle-poste-fictive-0123456789', 'cle-cabinet-fictive-0123456789'
PREFIX, ORIGINE, JETON = '/agent-courriel', 'https://cabinet.example.test', 'jeton-csrf-fictif'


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


class FauxChats:
    """Conversations d'UNE personne dans un Open WebUI 0.13.5 (formes de l'essai réel)."""

    def __init__(self):
        self.chats, self.dossiers, self.ecritures, self.panne, self.horloge = {}, {}, [], False, 1_796_000_000

    def tic(self):
        self.horloge += 1
        return self.horloge

    def nouvelle(self, titre, n=2, folder=None, pieces=True):
        ident = str(uuid.uuid4())
        ids = ['m-%s-%d' % (ident[:6], i) for i in range(n)]
        msgs = {m: {'id': m, 'parentId': ids[i - 1] if i else None, 'childrenIds': [ids[i + 1]] if i + 1 < n else [], 'role': 'user' if i % 2 == 0
                    else 'assistant', 'content': 'Message fictif %d — %s' % (i, titre), **({'files': [{'id': 'fichier-fictif'}]} if pieces else {})}
                for i, m in enumerate(ids)}
        t = self.tic()
        self.chats[ident] = {'id': ident, 'title': titre, 'folder_id': folder, 'meta': {}, 'created_at': t, 'updated_at': t, 'pinned': False,
                             'archived': False, 'chat': {'title': titre, 'models': ['modele-fictif'], 'history': {'messages': msgs, 'currentId': ids[-1]},
                                                         'messages': list(msgs.values()), 'files': [{'id': 'fichier-fictif'}] if pieces else []}}
        return ident

    def ajouter(self, ident, texte):
        c = self.chats[ident]['chat']
        m = 'm-%s' % uuid.uuid4().hex[:8]
        c['history']['messages'][m] = {'id': m, 'parentId': c['history']['currentId'], 'childrenIds': [], 'role': 'user', 'content': texte}
        c['history']['currentId'] = m
        self.chats[ident]['updated_at'] = self.tic()

    def n_messages(self, ident):
        return len(self.chats[ident]['chat']['history']['messages'])

    def __call__(self, methode, chemin, corps):
        if self.panne:
            raise ErreurOpenWebUI('openwebui_injoignable')
        if methode != 'GET':
            self.ecritures.append((methode, chemin.split('?')[0]))
        base = chemin.split('?')[0]
        if base == '/api/v1/chats/' and methode == 'GET':
            page = int(chemin.split('page=')[1].split('&')[0])
            tous = sorted(self.chats.values(), key=lambda x: -x['updated_at'])
            return 200, [{'id': x['id'], 'title': x['title'], 'updated_at': x['updated_at'], 'created_at': x['created_at']}
                         for x in tous[(page - 1) * 60: page * 60]]
        if base == '/api/v1/chats/all':
            return 200, [json.loads(json.dumps(x)) for x in self.chats.values()]
        if base == '/api/v1/chats/import':
            out = []
            for f in corps['chats']:
                ident = str(uuid.uuid4())
                self.chats[ident] = {'id': ident, 'title': f['chat'].get('title'), 'folder_id': f.get('folder_id'), 'meta': f.get('meta') or {},
                                     'created_at': f.get('created_at'), 'updated_at': f.get('updated_at'), 'pinned': f.get('pinned'),
                                     'archived': f.get('archived'), 'chat': json.loads(json.dumps(f['chat']))}
                out.append(dict(self.chats[ident]))
            return 200, out
        if base == '/api/v1/folders/':
            if methode == 'POST':
                ident = 'dossier-%d' % (len(self.dossiers) + 1)
                self.dossiers[ident] = {'id': ident, 'name': corps['name'], 'parent_id': None}
                return 200, dict(self.dossiers[ident])
            return 200, list(self.dossiers.values())
        if base.startswith('/api/v1/chats/'):
            reste = base[len('/api/v1/chats/'):]
            ident = reste.split('/')[0]
            if ident not in self.chats:
                return 401, {'detail': 'Not found'}   # 0.13.5 : 401 aussi pour une conversation absente
            if reste.endswith('/folder'):
                self.chats[ident]['folder_id'] = corps.get('folder_id')
                return 200, dict(self.chats[ident])
            if methode == 'DELETE':
                del self.chats[ident]
                return 200, True
            if methode == 'POST':
                c = self.chats[ident]['chat']
                neuf = dict(corps['chat'])
                if 'history' in neuf:   # 0.13.5 : historique fusionné par identifiant de message
                    msgs = dict(c.get('history', {}).get('messages') or {})
                    msgs.update(neuf['history'].get('messages') or {})
                    neuf['history'] = {'messages': msgs, 'currentId': neuf['history'].get('currentId')}
                c.update(neuf)
                self.chats[ident]['title'] = c.get('title')
                self.chats[ident]['updated_at'] = self.tic()
                return 200, dict(self.chats[ident])
            return 200, json.loads(json.dumps(self.chats[ident]))
        return 404, {'detail': 'Not Found'}


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.f.matter_file.write_text(json.dumps(self.f.matters + [{'id': 'DOS-002', 'client_name': 'KERVILAC', 'path': '/Dossiers/KERVILAC',
                                                                    'references': ['DOS-002'], 'aliases': ['KERVILAC'], 'correspondents': []}]),
                                      encoding='utf-8')
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.poste, self.cabinet = FauxChats(), FauxChats()
        self.d.setting('workstation:url:openwebui', CABINET + '/')
        write(CV._chemin_cle(self.d, DURAND[0]), CLE_CABINET, limit=512)
        for p in (patch.object(Client, 'TRANSPORT', self.cabinet), patch.object(S, 'SOURCE', lambda desk, owner: (POSTE, CLE_POSTE) if owner == DURAND[0] else None)):
            p.start()
            self.addCleanup(p.stop)
        S._TICK['t'] = 0.0
        S._SONDES.clear()
        S._DECLENCHE.clear()

    def synchro(self):
        return S.synchroniser(self.d, DURAND[0], c_local=Client(POSTE, CLE_POSTE, transport=self.poste, local_seulement=True),
                              c_srv=Client(CABINET, CLE_CABINET, transport=self.cabinet))

    def copie(self, ident):
        return next((x for x in self.cabinet.chats.values() if (x['meta'].get('axiorhub_sync') or {}).get('chat_id') == ident), None)

    def appel(self, action, data=None, qui=DURAND):
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST',
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}, PREFIX, CV.PREFIXE + action, {}, 'POST')
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out


class Copie(Base):
    def test_creation_dossier_reserve_pieces_puis_mise_a_jour_sans_doublon(self):
        libre = self.poste.nouvelle('Question générale fictive')
        a = self.poste.nouvelle('Délai DOS-001', 3)
        b = self.poste.nouvelle('KERVILAC réservé')
        L.lier(self.d, DURAND[0], POSTE, a, 'DOS-001', 'manuel', 'confirme')
        L.lier(self.d, DURAND[0], POSTE, b, 'DOS-002', 'manuel', 'confirme')
        membres5650.set_reserve(self.d.c['state_dir'], 'DOS-002', ['autre@example.test'])
        r = self.synchro()
        self.assertEqual((r['etat'], r['copiees'], r['exclues']), ('fait', 2, 1))
        self.assertIsNone(self.copie(b))                                                         # dossier réservé : jamais recopié
        ca = self.copie(a)
        self.assertEqual(self.cabinet.dossiers[ca['folder_id']]['name'], 'DOS-001 - Client DEMO')
        self.assertIsNone(self.copie(libre)['folder_id'])
        self.assertEqual((ca['created_at'], ca['updated_at']), (self.poste.chats[a]['created_at'], self.poste.chats[a]['updated_at']))
        self.assertNotIn('"files"', json.dumps(ca['chat']))                                       # pièces jointes non recopiées
        self.assertEqual(ca['chat']['axiorhub_sync']['chat_id'], a)
        avant = list(self.cabinet.ecritures)
        self.assertEqual(self.synchro()['copiees'], 0)                                          # rien de neuf : aucune écriture
        self.assertEqual(self.cabinet.ecritures, avant)
        self.poste.ajouter(a, 'Nouveau message fictif')
        self.assertEqual(self.synchro()['copiees'], 1)
        self.assertEqual((len(self.cabinet.chats), self.cabinet.n_messages(ca['id'])), (2, 4))
        self.assertEqual(self.cabinet.ecritures[-1], ('POST', '/api/v1/chats/' + ca['id']))      # mise à jour, pas d'import
        e = S.etat(self.d, DURAND[0])
        self.assertEqual((e['copiees'], e['en_attente'], e['exclues'], e['etat']), (2, 0, 1, 'fait'))
        S.enregistrer(self.d, ADMIN, {'actif': True, 'reserves': True})                           # réglage exprès de l'administrateur
        self.assertEqual(self.synchro()['copiees'], 1)
        self.assertIsNotNone(self.copie(b))

    def test_coupure_du_cabinet_puis_reprise(self):
        a = self.poste.nouvelle('Avant coupure')
        self.synchro()
        self.cabinet.panne = True
        self.poste.ajouter(a, 'Écrit hors connexion')
        nouvelle = self.poste.nouvelle('Créée hors connexion')
        r = self.synchro()
        self.assertEqual((r['etat'], r['erreur'], r['en_attente']), ('erreur', 'openwebui_injoignable', 2))
        self.assertEqual(S.etat(self.d, DURAND[0])['en_attente'], 2)
        self.cabinet.panne = False
        r = self.synchro()
        self.assertEqual((r['etat'], r['copiees']), ('fait', 2))
        self.assertEqual(len(self.cabinet.chats), 2)
        self.assertEqual(self.cabinet.n_messages(self.copie(a)['id']), 3)
        self.assertIsNotNone(self.copie(nouvelle))
        self.assertEqual(S.etat(self.d, DURAND[0])['en_attente'], 0)

    def test_suppression_jamais_propagee_sans_la_case(self):
        a, b = self.poste.nouvelle('Gardée au cabinet'), self.poste.nouvelle('Supprimée partout')
        self.synchro()
        del self.poste.chats[a]
        r = self.synchro()
        self.assertEqual(r['supprimees'], 1)
        self.assertIsNotNone(self.copie(a))
        self.assertEqual(self.appel('synchro-personne', {'supprimer_copie': True})['code'], '200')
        del self.poste.chats[b]
        r = self.synchro()
        self.assertEqual(r['copies_supprimees'], 1)
        self.assertIsNone(self.copie(b))
        self.assertIsNotNone(self.copie(a))                                                       # déjà « supprimée sur le poste » : gardée
        self.assertEqual(self.synchro()['copies_supprimees'], 0)

    def test_table_perdue_ou_creation_interrompue_copie_retrouvee(self):
        a = self.poste.nouvelle('Avant la perte')
        self.synchro()
        self.d.db.execute('DELETE FROM %s' % S.TABLE)
        self.d.db.commit()
        self.poste.ajouter(a, 'Après la perte')
        self.assertEqual(self.synchro()['copiees'], 1)
        self.assertEqual((len(self.cabinet.chats), self.cabinet.n_messages(self.copie(a)['id'])), (1, 3))
        b = self.poste.nouvelle('Création interrompue')
        reel = self.cabinet.__call__

        def coupe_apres_import(methode, chemin, corps):   # copie créée au cabinet, réponse perdue (délai dépassé) : correspondance non écrite
            out = reel(methode, chemin, corps)
            if chemin == '/api/v1/chats/import':
                raise ErreurOpenWebUI('openwebui_injoignable')
            return out
        c_srv = Client(CABINET, CLE_CABINET, transport=coupe_apres_import)
        S.synchroniser(self.d, DURAND[0], c_local=Client(POSTE, CLE_POSTE, transport=self.poste, local_seulement=True), c_srv=c_srv)
        self.assertEqual(self.d.db.execute('SELECT etat FROM %s WHERE chat_id=?' % S.TABLE, (b,)).fetchone()[0], 'creation')
        self.assertEqual(self.synchro()['copiees'], 1)
        self.assertEqual(len(self.cabinet.chats), 2)                                              # aucune seconde copie

    def test_liste_des_reserves_illisible_rien_d_un_dossier(self):
        a = self.poste.nouvelle('DOS-001')
        L.lier(self.d, DURAND[0], POSTE, a, 'DOS-001', 'manuel', 'confirme')
        with patch.object(membres5650, 'load', side_effect=ValueError('illisible')):
            r = self.synchro()
        self.assertEqual((r['copiees'], r['exclues']), (0, 1))

    def test_journal_lectures_locales_hors_journal_ecritures_avec_dossier(self):
        a = self.poste.nouvelle('DOS-001 journal')
        L.lier(self.d, DURAND[0], POSTE, a, 'DOS-001', 'manuel', 'confirme')
        vus = []

        def garde(client, methode, url, corps):
            vus.append((url.split('/api')[0], methode, bool(getattr(client, 'local_only', False)), sorties56113._contexte_courant()['dossiers'],
                        getattr(client, 'volume56113', 0)))
        with patch.object(common, 'EGRESS_GUARD', garde):
            self.synchro()
        locales = [v for v in vus if v[0] == POSTE]
        cabinet = [v for v in vus if v[0] == CABINET]
        self.assertTrue(locales and all(v[2] for v in locales))                                  # bouclage : pas un envoi vers l'extérieur
        self.assertTrue(cabinet and not any(v[2] for v in cabinet))
        imports = [v for v in cabinet if v[1] == 'POST']
        self.assertTrue(imports and all(v[3] == ['DOS-001'] for v in imports))                    # dossier noté au journal, jamais le contenu
        self.assertTrue(all(v[4] > 0 for v in imports))

    def test_sans_source_sans_cle_ou_coupee(self):
        with patch.object(S, 'SOURCE', None):
            self.assertEqual(S.synchroniser(self.d, DURAND[0])['etat'], 'sans_source')
        self.assertEqual(S.synchroniser(self.d, 'martin@example.test')['etat'], 'sans_source')
        with patch.object(CV, 'cle_api_cabinet', lambda desk, owner: ''):
            self.assertEqual(S.synchroniser(self.d, DURAND[0])['etat'], 'sans_cle_serveur')
        S.enregistrer(self.d, ADMIN, {'actif': False, 'reserves': False})
        self.assertEqual(S.synchroniser(self.d, DURAND[0])['etat'], 'synchro_inactive')

    def test_un_seul_passage_a_la_fois(self):
        self.assertTrue(S._prendre(self.d, DURAND[0]))
        self.assertEqual(self.synchro()['etat'], 'synchro_en_cours')
        S._rendre(self.d, DURAND[0])
        self.assertEqual(self.synchro()['etat'], 'fait')


class Rythme(Base):
    def setUp(self):
        super().setUp()
        p = patch.object(S, '_sonde', lambda src: self.poste_max())
        p.start()
        self.addCleanup(p.stop)
        self.max = 0

    def poste_max(self):
        return self.max

    def en_file(self):
        return self.d.db.execute("SELECT COUNT(*) FROM jobs WHERE kind=? AND status='pending'", (S.TRAVAIL,)).fetchone()[0]

    def test_periode_fin_de_reponse_et_jamais_deux_en_file(self):
        S.noter_personne(self.d, DURAND[0])
        t = time.time()
        self.assertEqual(S.tick(self.d, t), [DURAND[0]])                                         # aucune synchronisation encore : passage
        self.assertEqual(S.tick(self.d, t + 31), [])                                             # déjà en file
        self.assertEqual(self.en_file(), 1)
        self.d.db.execute("UPDATE jobs SET status='done' WHERE kind=?", (S.TRAVAIL,))
        S._fin(self.d, DURAND[0], {'etat': 'fait'})
        self.assertEqual(S.tick(self.d, t + 62), [])                                             # rien de neuf, période non écoulée
        self.max = 1_796_000_100
        self.assertEqual(S.tick(self.d, t + 93), [])                                             # réponse en cours (première vue)
        self.assertEqual(S.tick(self.d, t + 124), [DURAND[0]])                                   # stable d'une sonde à l'autre : fin de réponse
        self.d.db.execute("UPDATE jobs SET status='done' WHERE kind=?", (S.TRAVAIL,))
        self.assertEqual(S.tick(self.d, t + 155), [])                                            # même réponse : pas de nouveau passage
        self.assertEqual(S.tick(self.d, time.time() + 400), [DURAND[0]])                         # 5 min : nouvel essai

    def test_travail_de_la_file(self):
        a = self.poste.nouvelle('Par la file')
        with patch.object(Client, 'TRANSPORT', None), patch.object(S, 'SOURCE', lambda desk, owner: (POSTE, CLE_POSTE)):
            orig = Client.__init__

            def init(c, base, cle, *a, **k):
                orig(c, base, cle, *a, **k)
                c.transport = self.poste if base.startswith(POSTE) else self.cabinet
            with patch.object(Client, '__init__', init):
                self.assertTrue(S.planifier(self.d, DURAND[0]))
                self.assertFalse(S.planifier(self.d, DURAND[0]))
                self.assertTrue(self.d.work_once())
        self.assertIsNotNone(self.copie(a))
        self.assertEqual(S.etat(self.d, DURAND[0])['etat'], 'fait')


class Parametres(Base):
    def test_carte_routes_et_droits(self):
        html = S.carte_html(self.d, DURAND[0], admin=True)
        for attendu in ('Synchronisation vers l’Open WebUI du cabinet', 'Synchroniser maintenant', 'Supprimer aussi la copie du cabinet',
                        'data-api="m56112/conversations/synchro"', 'Recopier aussi les conversations des dossiers réservés'):
            self.assertIn(attendu, html)
        self.assertNotIn('name="supprimer_copie" checked', html)                                 # décochée par défaut
        self.assertNotIn('data-api="m56112/conversations/synchro"', S.carte_html(self.d, DURAND[0], admin=False))
        out = self.appel('synchro-maintenant')
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('lancée', out['json']['message'])
        self.assertEqual(self.appel('synchro', {'actif': False}, qui=DURAND)['code'], '403')
        self.assertEqual(self.appel('synchro', {'actif': False, 'reserves': False}, qui=ADMIN)['code'], '200')
        out = self.appel('synchro-maintenant')
        self.assertEqual((out['code'], out['json']['error']), ('409', 'synchro_inactive'))
        self.assertIn('Synchronisation vers', CV.carte_admin_html(self.d, PREFIX))


if __name__ == '__main__':
    unittest.main()

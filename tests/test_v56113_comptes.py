"""5.6.113, lot 2 : comptes AxiorHub et Open WebUI liés (``agent/openwebui_comptes56113.py``).

Services réels (``connexion5648``, routes ``web440.api`` → ``web5636``, ``Desk.enqueue`` et ``Desk.work_once``, coffre ``vault567``,
``standalone_auth``) ; Open WebUI est un faux en mémoire (``transport``) sur https://ia.example.test, aux formes de la 0.13.5. Aucun
réseau (tout appel de socket échoue). Comptes fictifs seulement (durand@example.test, martin@example.test, example.test).
"""
import io
import json
import logging
from pathlib import Path
import re
import socket
import sqlite3
import unittest
from unittest.mock import patch
from urllib.parse import unquote, urlencode

from agent import connexion5648 as cx, conversations56112 as CV, openwebui_comptes56113 as OC, openwebui_reglage56112 as R, web440
from agent.desk import Desk
from agent.vault567 import write
import test_agent as fx

PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
OWUI = 'https://ia.example.test/'
ADMIN_CLE = 'cle-fictive-administrateur-0123'
ADMIN = ('cabinet', 'administrateur')
MDP_DURAND = 'Provisoire-Durand-2026'
MDP_MARTIN = 'Provisoire-Martin-2026'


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
    """Comptes d'une instance Open WebUI 0.13.5 (routes et formes relevées sur la vraie) ; ``panne`` : Open WebUI injoignable."""
    recoit_cle = True

    def __init__(self):
        self.comptes, self.appels, self.cles, self.n, self.panne = {}, [], {}, 0, False

    def ajouter(self, email, role='user', nom='Compte existant'):
        self.n += 1
        ident = 'u-%04d' % self.n
        self.comptes[ident] = {'id': ident, 'email': email, 'name': nom, 'role': role, 'profile_image_url': '/user.png', 'password': 'inconnu'}
        return ident

    def par_courriel(self, email):
        return next((u for u in self.comptes.values() if u['email'].lower() == email.lower()), None)

    def __call__(self, methode, chemin, corps, cle):
        if self.panne:
            raise R.ErreurOpenWebUI('openwebui_injoignable')
        self.appels.append((methode, chemin, corps, cle))
        admin = cle == ADMIN_CLE
        if chemin.startswith('/api/v1/users/?query='):
            if not admin:
                return 401, {'detail': 'admin'}
            q = unquote(chemin.split('=', 1)[1]).lower()
            trouves = [{k: v for k, v in u.items() if k != 'password'} for u in self.comptes.values() if q in u['email'].lower() or q in u['name'].lower()]
            return 200, {'users': trouves, 'total': len(trouves)}
        if chemin == '/api/v1/auths/add':
            if not admin:
                return 401, {'detail': 'admin'}
            if self.par_courriel(corps['email']):
                return 400, {'detail': 'Uh-oh! This email is already registered.'}
            ident = self.ajouter(corps['email'], corps['role'], corps['name'])
            self.comptes[ident]['password'] = corps['password']
            return 200, {'id': ident, 'email': corps['email'], 'name': corps['name'], 'role': corps['role'], 'token': 'jeton-session-' + ident,
                         'token_type': 'Bearer', 'profile_image_url': '/user.png'}
        if chemin == '/api/v1/auths/api_key':
            if not cle.startswith('jeton-session-'):
                return 401, {'detail': 'session'}
            self.cles[cle] = 'sk-fictive-' + cle[-6:] + '-0123456789'
            return 200, {'api_key': self.cles[cle]}
        m = re.fullmatch(r'/api/v1/users/([^/]+)/update', chemin)
        if m:
            if not admin:
                return 401, {'detail': 'admin'}
            u = self.comptes.get(m.group(1))
            if not u:
                return 404, {'detail': 'not found'}
            if set(corps) - {'role', 'name', 'email', 'profile_image_url', 'password'} or not {'role', 'name', 'email', 'profile_image_url'} <= set(corps):
                return 422, {'detail': 'formulaire incomplet'}
            u.update({k: v for k, v in corps.items() if k != 'password'})
            if corps.get('password'):
                u['password'] = corps['password']
            return 200, {k: v for k, v in u.items() if k != 'password'}
        return 404, {'detail': 'Not Found'}

    def ecritures(self, chemin):
        return [a for a in self.appels if a[0] == 'POST' and a[1] == chemin]


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.state = Path(self.f.c['state_dir'])
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.o = FauxOpenWebUI()
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        self.journal = []

        class Capture(logging.Handler):
            def emit(h, record):
                self.journal.append(record.getMessage())
        h = Capture(level=logging.DEBUG)
        racine = logging.getLogger()
        ancien = racine.level
        racine.addHandler(h)
        racine.setLevel(logging.DEBUG)
        self.addCleanup(racine.removeHandler, h)
        self.addCleanup(racine.setLevel, ancien)
        db = cx.connect(self.state)
        db.close()

    def relier(self):
        self.d.setting('workstation:url:openwebui', OWUI)
        write(CV._chemin_cle_admin(self.d), ADMIN_CLE, limit=512)

    def api(self, route, data, qui=ADMIN):
        corps = json.dumps(data).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': 'POST',
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, self.auth, PREFIX, route, {}, 'POST')
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out

    def ajouter(self, ident, role='avocat', password=MDP_DURAND, email=None):
        data = {'ident': ident, 'name': ident.split('@')[0].upper(), 'role': role, 'password': password}
        if email is not None:
            data['email'] = email
        out = self.api('m5636/comptes/ajouter', data)
        self.assertEqual(out['code'], '200', out['body'])
        return out

    def uid(self, ident):
        db = cx.connect(self.state)
        try:
            return db.execute('SELECT id FROM users WHERE ident=?', (ident,)).fetchone()[0]
        finally:
            db.close()

    def modifier(self, ident, action, **extra):
        out = self.api('m5636/comptes/modifier', dict({'id': self.uid(ident), 'action': action}, **extra))
        self.assertEqual(out['code'], '200', out['body'])
        return out

    def travaux(self):
        """Le travailleur réel traite les travaux de synchronisation prêts."""
        n = 0
        while self.d.work_once(only=[OC.TRAVAIL]):
            n += 1
        return n

    def en_file(self):
        return [dict(r) for r in self.d.db.execute("SELECT id,args,status,not_before,result FROM jobs WHERE kind=? ORDER BY id", (OC.TRAVAIL,))]

    def ligne(self, owner):
        return OC._ligne(self.d, 'https://ia.example.test', owner)

    def traces(self, *secrets):
        """Aucun secret dans les bases (bureau et comptes, toutes tables), les fichiers d'état en clair, le journal."""
        textes = list(self.journal)
        for chemin in (self.d.c['state_dir'] + '/' + Path(p).name for p in self.state.glob('*.sqlite3')):
            db = sqlite3.connect(chemin)
            try:
                for (table,) in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
                    textes.append(json.dumps([tuple(r) for r in db.execute('SELECT * FROM "%s"' % table).fetchall()], default=str))
            finally:
                db.close()
        for (table,) in self.d.db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            textes.append(json.dumps([tuple(r) for r in self.d.db.execute('SELECT * FROM "%s"' % table).fetchall()], default=str))
        fichiers = [p for p in self.state.rglob('*') if p.is_file() and not p.name.endswith(('-wal', '-shm'))]
        for s in secrets:
            for t in textes:
                self.assertNotIn(s, t)
            for p in fichiers:
                self.assertNotIn(s.encode('utf-8'), p.read_bytes(), str(p))


class Creation(Base):
    def setUp(self):
        super().setUp()
        self.relier()

    def test_creation_role_mot_de_passe_et_cle_puis_idempotente(self):
        self.ajouter('durand@example.test')
        file = self.en_file()
        self.assertEqual([json.loads(j['args']) for j in file], [{'compte': 'durand@example.test'}])   # ni mot de passe ni clé dans la file
        self.assertEqual(self.travaux(), 1)
        u = self.o.par_courriel('durand@example.test')
        self.assertEqual((u['role'], u['password'], u['name']), ('user', MDP_DURAND, 'DURAND'))
        l = self.ligne('durand@example.test')
        self.assertEqual((l['owui_user_id'], l['etat'], l['role_owui'], l['role_axh']), (u['id'], 'synchronise', 'user', 'avocat'))
        cle = [a for a in self.o.appels if a[1] == '/api/v1/auths/api_key'][0]
        self.assertEqual(cle[3], 'jeton-session-' + u['id'])                     # clé créée avec la session du compte créé
        self.assertEqual(CV.cle_api(self.d, 'durand@example.test'), self.o.cles[cle[3]])
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())   # mot de passe recopié puis effacé
        # réconciliation répétée : rien n'est recréé ni réécrit
        for _ in range(2):
            r = OC.reconcilier(self.d)['resume']
            self.assertEqual((r['cree'], r['modifie']), (0, 0))
        self.assertEqual(len(self.o.ecritures('/api/v1/auths/add')), 1)
        self.assertEqual(self.o.ecritures('/api/v1/users/%s/update' % u['id']), [])
        self.traces(MDP_DURAND, ADMIN_CLE, self.o.cles[cle[3]])

    def test_compte_open_webui_existant_jamais_repris_sans_un_administrateur(self):
        self.d.setting(OC.REGLAGE_MDP_ADMIN, {'recopier': True, 'revision': 0})
        ident = self.o.ajouter('martin@example.test', 'user', 'Me MARTIN')        # inscrit d'avance (inscription libre) : pas créé par AxiorHub
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.travaux()
        self.assertEqual(len(self.o.comptes), 1)
        u = self.o.comptes[ident]
        self.assertEqual((u['role'], u['password']), ('user', 'inconnu'))          # jamais promu, mot de passe jamais imposé
        l = self.ligne('martin@example.test')
        self.assertEqual((l['etat'], l['owui_user_id'], l['candidat']), ('compte_existant', '', ident))
        self.assertIn('Relier ce compte existant', CV.carte_admin_html(self.d, PREFIX))
        refus = self.api('m56113/openwebui/comptes/relier', {'cle': 'cle-essai-relier-1', 'compte': 'martin@example.test'}, ('durand@example.test', 'avocat'))
        self.assertEqual(refus['code'], '403')
        out = self.api('m56113/openwebui/comptes/relier', {'cle': 'cle-essai-relier-2', 'compte': 'martin@example.test'})
        self.assertEqual(out['code'], '200', out['body'])                         # décision explicite d'un administrateur d'AxiorHub
        self.assertEqual((u['role'], u['password'], u['name']), ('admin', MDP_MARTIN, 'Me MARTIN'))
        self.assertEqual((self.ligne('martin@example.test')['owui_user_id'], self.ligne('martin@example.test')['provenance']), (ident, 'relie'))

    def test_changement_de_role_desactivation_puis_reactivation(self):
        self.ajouter('durand@example.test')
        self.travaux()
        ident = self.o.par_courriel('durand@example.test')['id']
        self.modifier('durand@example.test', 'role', role='administrateur')
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['role'], 'admin')
        self.modifier('durand@example.test', 'role', role='assistant')
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['role'], 'admin')                 # jamais rétrogradé par le chemin automatique
        self.assertEqual(self.ligne('durand@example.test')['etat'], 'confirmation_requise')
        out = self.api('m56113/openwebui/comptes/appliquer', {'cle': 'cle-essai-appliquer-1', 'compte': 'durand@example.test'})
        self.assertEqual(out['code'], '200', out['body'])                         # « Appliquer », par un administrateur
        self.assertEqual(self.o.comptes[ident]['role'], 'user')
        self.modifier('durand@example.test', 'desactiver')
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['role'], 'pending')               # en attente : plus rien n'est ouvert, rien n'est supprimé
        self.assertEqual(self.ligne('durand@example.test')['etat'], 'desactive')
        self.assertFalse(any(a[0] == 'DELETE' for a in self.o.appels))
        self.modifier('durand@example.test', 'activer')
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['role'], 'user')                  # rôle d'origine
        self.assertEqual(len(self.o.comptes), 1)

    def test_mot_de_passe_provisoire_recopie_sans_trace(self):
        self.ajouter('durand@example.test')
        self.travaux()
        ident = self.o.par_courriel('durand@example.test')['id']
        nouveau = 'Nouveau-Provisoire-77'
        self.modifier('durand@example.test', 'provisoire', password=nouveau)
        self.assertTrue(OC._chemin_mdp(self.d, 'durand@example.test').exists())  # gardé chiffré pour le travail
        self.traces(nouveau)                                                       # ni en clair sur le disque, ni en base, ni en file, ni au journal
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['password'], nouveau)
        maj = self.o.ecritures('/api/v1/users/%s/update' % ident)[-1][2]
        self.assertEqual(set(maj), {'role', 'name', 'email', 'profile_image_url', 'password'})   # formulaire complet relu
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())
        self.modifier('durand@example.test', 'role', role='avocat')               # sans mot de passe saisi : rien n'est recopié
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())
        self.traces(nouveau, MDP_DURAND)

    def test_changement_par_la_personne_sur_la_page_de_connexion(self):
        self.ajouter('durand@example.test')
        self.travaux()
        ident = self.o.par_courriel('durand@example.test')['id']
        db = cx.connect(self.state)
        try:
            user = cx._user_dict(db.execute('SELECT * FROM users WHERE ident=?', ('durand@example.test',)).fetchone())
            jeton, _ = cx.open_session(db, {'origin': ORIGINE}, user)
        finally:
            db.close()
        personnel = 'Personnel-Durand-2026'
        corps = urlencode({'password': personnel, 'confirm': personnel}).encode()
        env = {'REQUEST_METHOD': 'POST', 'HTTP_COOKIE': '%s=%s' % (cx.COOKIE, jeton), 'HTTP_ORIGIN': ORIGINE, 'wsgi.input': io.BytesIO(corps),
               'CONTENT_LENGTH': str(len(corps)), 'CONTENT_TYPE': 'application/x-www-form-urlencoded', 'REMOTE_ADDR': '192.0.2.10'}
        out = cx.handle(env, {'origin': ORIGINE, 'hash': 'h', 'salt': '00'}, self.f.c, PREFIX, '/connexion/changer')
        self.assertEqual(out['status'][:3], '303', out.get('body'))
        self.traces(personnel)
        self.travaux()
        self.assertEqual(self.o.comptes[ident]['password'], personnel)
        self.traces(personnel)

    def test_nouveau_mot_de_passe_saisi_pendant_la_recopie_garde(self):   # seconde relecture, point E
        self.ajouter('durand@example.test')
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        vrai = self.o.__call__

        def pendant(methode, chemin, corps, cle):
            if chemin.endswith('/update') and corps.get('password') == 'Premier-Provisoire-1':
                OC._deposer_mdp(self.d, 'durand@example.test', 'Second-Provisoire-2')   # saisi pendant que le travail tourne
            return vrai(methode, chemin, corps, cle)
        pendant.recoit_cle = True
        OC._deposer_mdp(self.d, 'durand@example.test', 'Premier-Provisoire-1')
        OC.synchroniser_un(self.d, 'durand@example.test', R.Client(OWUI, ADMIN_CLE, transport=pendant))
        self.assertEqual(u['password'], 'Premier-Provisoire-1')
        self.assertEqual(OC._lire_mdp(self.d, 'durand@example.test'), 'Second-Provisoire-2')   # jamais effacé par le travail précédent
        OC.synchroniser_un(self.d, 'durand@example.test')
        self.assertEqual(u['password'], 'Second-Provisoire-2')
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())

    def test_mot_de_passe_trop_long_pour_open_webui_non_recopie(self):
        long_ = 'L' * 80
        self.ajouter('durand@example.test', password=long_)
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        self.assertNotEqual(u['password'], long_)                                  # bcrypt d'Open WebUI : 72 octets au plus
        self.traces(long_)


class Adresses(Base):
    def setUp(self):
        super().setUp()
        self.relier()

    def test_identifiant_sans_arobase_adresse_du_compte_ou_rien(self):
        self.ajouter('jdurand', email='durand@example.test')
        self.ajouter('sansadresse', 'assistant')
        self.travaux()
        self.assertEqual(self.o.par_courriel('durand@example.test')['role'], 'user')
        self.assertEqual(self.ligne('jdurand')['email'], 'durand@example.test')
        self.assertEqual(self.ligne('sansadresse')['etat'], 'sans_adresse')
        self.assertEqual(len(self.o.ecritures('/api/v1/auths/add')), 1)
        self.assertFalse(OC._chemin_mdp(self.d, 'sansadresse').exists())

    def test_administrateur_cabinet_avec_l_adresse_de_recuperation(self):
        r = OC.reconcilier(self.d)['resume']
        self.assertEqual(r['sans_adresse'], ['cabinet'])                          # pas d'adresse : rien n'est créé
        db = cx.connect(self.state)
        try:
            cx.set_admin_email(db, 'cabinet@example.test')
        finally:
            db.close()
        OC.reconcilier(self.d)
        self.assertEqual(self.o.par_courriel('cabinet@example.test')['role'], 'admin')
        self.assertEqual(self.ligne('cabinet')['etat'], 'synchronise')

    def test_adresse_changee_reportee_sur_le_meme_compte(self):
        self.ajouter('jdurand', email='durand@example.test')
        self.travaux()
        ident = self.o.par_courriel('durand@example.test')['id']
        db = cx.connect(self.state)
        try:
            db.execute("UPDATE users SET email='durand.nouveau@example.test' WHERE ident='jdurand'")
            db.commit()
        finally:
            db.close()
        OC.reconcilier(self.d)
        self.assertEqual(self.o.comptes[ident]['email'], 'durand.nouveau@example.test')
        self.assertEqual(len(self.o.comptes), 1)


class Panne(Base):
    def test_open_webui_en_panne_compte_cree_et_travail_rejoue(self):
        self.relier()
        self.o.panne = True
        self.ajouter('durand@example.test')                                       # le compte d'AxiorHub est créé quoi qu'il arrive
        self.assertTrue(self.uid('durand@example.test'))
        self.travaux()
        self.assertEqual(self.ligne('durand@example.test')['etat'], 'en_attente')
        file = self.en_file()
        essai = [j for j in file if j['status'] == 'pending']
        self.assertEqual([json.loads(j['args']) for j in essai], [{'compte': 'durand@example.test', 'essai': 1}])
        self.assertTrue(essai[0]['not_before'] > self.d.now())                   # nouvel essai espacé
        self.assertNotIn(MDP_DURAND, json.dumps(file))
        self.assertTrue(OC._chemin_mdp(self.d, 'durand@example.test').exists())  # mot de passe gardé chiffré pour le nouvel essai
        self.o.panne = False
        self.d.db.execute("UPDATE jobs SET not_before=NULL WHERE kind=? AND status='pending'", (OC.TRAVAIL,))
        self.d.db.commit()
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        self.assertEqual((u['role'], u['password']), ('user', MDP_DURAND))
        self.assertEqual(self.ligne('durand@example.test')['etat'], 'synchronise')
        self.traces(MDP_DURAND, ADMIN_CLE)

    def test_sans_open_webui_relie_rien_en_file_et_aucun_secret_garde(self):
        self.ajouter('durand@example.test')
        self.assertEqual(self.en_file(), [])
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())
        self.assertEqual(self.o.appels, [])

    def test_file_en_panne_le_compte_est_quand_meme_cree(self):
        self.relier()
        with patch.object(Desk, 'enqueue', side_effect=RuntimeError('file indisponible (essai)')):
            self.ajouter('durand@example.test')
        self.assertTrue(self.uid('durand@example.test'))

    def test_cle_administrateur_refusee_signalee(self):
        self.relier()
        write(CV._chemin_cle_admin(self.d), 'cle-fictive-revoquee-0000', limit=512)
        self.ajouter('durand@example.test')
        self.travaux()
        self.assertEqual((self.ligne('durand@example.test')['etat'], self.ligne('durand@example.test')['erreur']), ('erreur', 'cle_admin_refusee'))


class Bouton(Base):
    def test_synchroniser_les_comptes_reserve_a_l_administrateur_cle_et_carte(self):
        from agent import standalone_auth
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56113/openwebui/comptes/synchroniser'))
        for role in ('avocat', 'assistant'):
            self.assertFalse(standalone_auth.allowed(role, 'POST', '/api440/m56113/openwebui/comptes/synchroniser'))
        self.assertEqual(self.api('m56113/openwebui/comptes/synchroniser', {'cle': 'cle-essai-0001'}, ('durand@example.test', 'avocat'))['code'], '403')
        self.assertEqual(self.api('m56113/openwebui/comptes/synchroniser', {'cle': 'cle-essai-0001'})['json']['error'], 'openwebui_non_configure')
        self.relier()
        db = cx.connect(self.state)
        try:
            cx.add_user(db, 'cabinet', {'ident': 'durand@example.test', 'role': 'avocat', 'password': MDP_DURAND})   # créé avant le lot 2
        finally:
            db.close()
        self.assertEqual(self.api('m56113/openwebui/comptes/synchroniser', {})['code'], '400')                  # clé d'idempotence exigée
        self.o.panne = True
        out = self.api('m56113/openwebui/comptes/synchroniser', {'cle': 'cle-essai-0001'})
        self.assertEqual(out['code'], '503')
        self.o.panne = False
        out = self.api('m56113/openwebui/comptes/synchroniser', {'cle': 'cle-essai-0001'})   # même formulaire renvoyé après la panne
        self.assertEqual(out['code'], '200', out['body'])
        self.assertIn('1 créé(s)', out['json']['message'])
        self.assertIn('cabinet', out['json']['message'])                          # sans adresse : signalé
        self.assertEqual(self.o.par_courriel('durand@example.test')['role'], 'user')
        self.assertNotEqual(self.o.par_courriel('durand@example.test')['password'], MDP_DURAND)   # empreinte seulement : recopié au prochain changement
        again = self.api('m56113/openwebui/comptes/synchroniser', {'cle': 'cle-essai-0001'})
        self.assertTrue(again['json'].get('rejoue'))                              # double clic : même reçu
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('Synchroniser les comptes', html)
        self.assertIn('data-api="m56113/openwebui/comptes/synchroniser"', html)
        self.assertIn('durand@example.test', html)
        self.assertNotIn(' style=', html)
        self.traces(ADMIN_CLE)


class Securite(Base):
    """Relecture de sécurité 5.6.113 : prise de contrôle d'un compte Open WebUI par une adresse en double, inscription d'avance, rétrogradation."""

    def setUp(self):
        super().setUp()
        self.relier()
        self.d.setting(OC.REGLAGE_MDP_ADMIN, {'recopier': True, 'revision': 0})   # ces essais portent sur la reprise de compte, pas sur la recopie

    def test_adresse_unique_entre_comptes_et_avec_l_administrateur(self):
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        for data in ({'ident': 'pirate', 'email': 'martin@example.test'}, {'ident': 'pirate2', 'email': 'MARTIN@example.test'},
                     {'ident': 'MARTIN@example.test'}):
            out = self.api('m5636/comptes/ajouter', dict({'role': 'avocat', 'password': 'Provisoire-Pirate-1'}, **data))
            self.assertEqual(out['json'].get('error'), 'adresse_deja_utilisee', data)
        out = self.api('m5636/comptes/recuperation', {'email': 'martin@example.test'})
        self.assertEqual(out['json'].get('error'), 'adresse_deja_utilisee')
        self.api('m5636/comptes/recuperation', {'email': 'cabinet@example.test'})
        out = self.api('m5636/comptes/ajouter', {'ident': 'pirate3', 'email': 'cabinet@example.test', 'role': 'avocat', 'password': 'Provisoire-Pirate-1'})
        self.assertEqual(out['json'].get('error'), 'adresse_deja_utilisee')
        from agent import erreurs5634
        self.assertIn('adresse_deja_utilisee', erreurs5634.MESSAGES if hasattr(erreurs5634, 'MESSAGES') else
                      (Path(erreurs5634.__file__).read_text(encoding='utf-8')))

    def test_droit_delegue_ne_reprend_pas_le_compte_d_un_administrateur(self):
        from agent import membres5650
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.travaux()
        victime = self.o.par_courriel('martin@example.test')
        self.ajouter('durand@example.test', 'avocat')
        with patch.object(membres5650, 'can_manage_accounts', lambda *a, **k: True):
            out = self.api('m5636/comptes/ajouter', {'ident': 'pirate', 'email': 'martin@example.test', 'role': 'avocat', 'password': 'Choisi-Par-Pirate-1'},
                           ('durand@example.test', 'avocat'))
        self.assertEqual(out['json'].get('error'), 'adresse_deja_utilisee')
        self.travaux()
        self.assertEqual((victime['role'], victime['password']), ('admin', MDP_MARTIN))

    def test_adresse_en_double_dans_la_base_conflit_sans_rien_toucher(self):
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.travaux()
        victime = self.o.par_courriel('martin@example.test')
        db = cx.connect(self.state)
        try:   # doublon écrit avant le correctif (ou par un autre chemin) : la synchronisation refuse
            db.execute("INSERT INTO users(ident,email,name,role,salt,hash,active,must_change,created) VALUES('pirate','Martin@Example.test','P','avocat','00','x',1,1,'x')")
            db.commit()
        finally:
            db.close()
        OC._deposer_mdp(self.d, 'pirate', 'Choisi-Par-Pirate-1')
        r = {x['owner']: x for x in OC.reconcilier(self.d)['resultats']}
        self.assertEqual((r['pirate']['etat'], r['pirate']['erreur']), ('conflit_adresse', 'adresse_partagee'))
        self.assertEqual(r['martin@example.test']['etat'], 'conflit_adresse')
        self.assertEqual((victime['role'], victime['password']), ('admin', MDP_MARTIN))
        self.assertFalse(OC._chemin_mdp(self.d, 'pirate').exists())
        self.assertIn('adresse en conflit', CV.carte_admin_html(self.d, PREFIX))
        self.assertEqual(self.o.ecritures('/api/v1/users/%s/update' % victime['id']), [])

    def test_compte_relie_a_un_autre_jamais_repris(self):
        self.ajouter('jdurand', email='durand@example.test')
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        db = cx.connect(self.state)
        try:   # l'adresse de jdurand change ; un autre compte prend l'ancienne (aucun doublon à cet instant)
            db.execute("UPDATE users SET email='durand.nouveau@example.test' WHERE ident='jdurand'")
            db.execute("INSERT INTO users(ident,email,name,role,salt,hash,active,must_change,created) VALUES('pirate','durand@example.test','P','avocat','00','x',1,1,'x')")
            db.commit()
        finally:
            db.close()
        r = OC.synchroniser_un(self.d, 'pirate')
        self.assertEqual((r['etat'], r['erreur']), ('conflit_adresse', 'compte_lie_a_un_autre'))
        self.assertEqual(self.ligne('jdurand')['owui_user_id'], u['id'])

    def test_administrateur_cree_par_axiorhub_jamais_reecrit_automatiquement(self):
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.travaux()
        u = self.o.par_courriel('martin@example.test')
        self.modifier('martin@example.test', 'provisoire', password='Nouveau-Provisoire-99')
        self.travaux()
        self.assertEqual(u['password'], MDP_MARTIN)
        self.assertEqual(self.ligne('martin@example.test')['etat'], 'confirmation_requise')
        self.assertIn('Appliquer', CV.carte_admin_html(self.d, PREFIX))
        self.api('m56113/openwebui/comptes/appliquer', {'cle': 'cle-essai-appliquer-2', 'compte': 'martin@example.test'})
        self.assertEqual(u['password'], 'Nouveau-Provisoire-99')

    def test_membre_sans_compte_local_pas_de_compte_open_webui(self):
        self.assertIsNone(CV.compte_automatique(self.d, 'membre.nextcloud@example.test', OWUI))
        self.assertEqual(self.o.ecritures('/api/v1/auths/add'), [])

    def test_compte_automatique_ne_relie_jamais_un_compte_existant(self):
        ident = self.o.ajouter('durand@example.test', 'admin', 'Inscrit avant')
        self.ajouter('durand@example.test', 'avocat')
        CV._chemin_cle(self.d, 'durand@example.test').unlink() if CV._chemin_cle(self.d, 'durand@example.test').exists() else None
        self.assertEqual(CV.compte_automatique(self.d, 'durand@example.test', OWUI), {'existe': True})
        self.assertEqual(self.ligne('durand@example.test') and self.ligne('durand@example.test')['owui_user_id'], self.ligne('durand@example.test') and '')
        self.assertEqual(self.o.comptes[ident]['role'], 'admin')


class MotDePasseAdministrateurs(Base):
    """Décision de l'utilisateur : le mot de passe d'AxiorHub d'un administrateur n'est pas recopié dans Open WebUI par défaut (pas de second
    facteur dans Open WebUI) ; mot de passe propre montré une fois ; les collaborateurs gardent la recopie."""

    def setUp(self):
        super().setUp()
        self.relier()

    def appels_mot_de_passe(self, ident=None):
        return [a for a in self.o.appels if a[0] == 'POST' and (a[2] or {}).get('password') and (ident is None or ident in a[1])]

    def test_defaut_administrateur_non_recopie_avocat_recopie(self):
        self.assertFalse(OC.recopier_mot_de_passe_administrateurs(self.d))
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.ajouter('durand@example.test', 'avocat', MDP_DURAND)
        self.assertFalse(OC._chemin_mdp(self.d, 'martin@example.test').exists())
        self.travaux()
        m, d = self.o.par_courriel('martin@example.test'), self.o.par_courriel('durand@example.test')
        self.assertNotEqual(m['password'], MDP_MARTIN)                             # mot de passe propre
        self.assertEqual(d['password'], MDP_DURAND)
        self.traces(MDP_MARTIN)
        ancien = len(self.appels_mot_de_passe(m['id']))
        self.modifier('martin@example.test', 'provisoire', password='Nouveau-Provisoire-77')
        self.travaux()
        self.assertEqual(len(self.appels_mot_de_passe(m['id'])), ancien)          # aucun appel de mot de passe pour l'administrateur
        self.assertEqual(self.o.par_courriel('martin@example.test')['password'], m['password'])
        initial = OC.prendre_mot_de_passe_initial(self.d, 'martin@example.test')
        self.assertEqual(initial['mot_de_passe'], m['password'])                   # montré une fois à l'administrateur lui-même
        self.assertIsNone(OC.prendre_mot_de_passe_initial(self.d, 'martin@example.test'))

    def test_interrupteur_desactive_recopie_aussi_l_administrateur(self):
        out = self.api('m56113/openwebui/comptes/mot-de-passe-administrateurs', {'cle': 'cle-essai-mdp-1', 'revision': '0', 'recopier': True})
        self.assertEqual(out['code'], '200', out['body'])
        vieux = self.api('m56113/openwebui/comptes/mot-de-passe-administrateurs', {'cle': 'cle-essai-mdp-2', 'revision': '0', 'recopier': False})
        self.assertEqual((vieux['code'], vieux['json']['error']), ('409', 'conflit_de_revision'))
        refus = self.api('m56113/openwebui/comptes/mot-de-passe-administrateurs', {'cle': 'cle-essai-mdp-3', 'revision': '1', 'recopier': False},
                         ('durand@example.test', 'avocat'))
        self.assertEqual(refus['code'], '403')
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.travaux()
        self.assertEqual(self.o.par_courriel('martin@example.test')['password'], MDP_MARTIN)
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('Recopier aussi le mot de passe des administrateurs dans Open WebUI', html)
        self.assertNotIn(' style=', html)

    def test_nouveau_mot_de_passe_reserve_a_la_personne_et_montre_une_fois(self):
        self.d.setting(OC.REGLAGE_MDP_ADMIN, {'recopier': True, 'revision': 0})   # essais : mot de passe d'AxiorHub déjà recopié
        self.ajouter('martin@example.test', 'administrateur', MDP_MARTIN)
        self.ajouter('durand@example.test', 'avocat', MDP_DURAND)
        self.travaux()
        self.d.setting(OC.REGLAGE_MDP_ADMIN, {'recopier': False, 'revision': 1})
        self.assertEqual(self.o.par_courriel('martin@example.test')['password'], MDP_MARTIN)   # jamais changé automatiquement
        out = self.api('m56113/openwebui/comptes/nouveau-mot-de-passe', {'cle': 'cle-essai-np-1'}, ('martin@example.test', 'administrateur'))
        self.assertEqual(out['code'], '200', out['body'])
        nouveau = self.o.par_courriel('martin@example.test')['password']
        self.assertNotEqual(nouveau, MDP_MARTIN)
        self.assertNotIn(nouveau, out['body'])
        self.assertEqual(self.o.par_courriel('durand@example.test')['password'], MDP_DURAND)   # seulement son propre compte
        self.assertEqual(CV._compte_initial_html(self.d, 'durand@example.test'), '')
        self.assertIn(nouveau, CV._compte_initial_html(self.d, 'martin@example.test'))
        self.assertEqual(CV._compte_initial_html(self.d, 'martin@example.test'), '')    # une seule fois
        refus = self.api('m56113/openwebui/comptes/nouveau-mot-de-passe', {'cle': 'cle-essai-np-2'}, ('durand@example.test', 'avocat'))
        self.assertEqual(refus['code'], '403')
        from agent import i18n5631
        i18n5631._ctx.owner = 'martin@example.test'
        self.addCleanup(setattr, i18n5631._ctx, 'owner', '')
        self.assertIn('Nouveau mot de passe Open WebUI', CV.carte_admin_html(self.d, PREFIX))
        self.assertIn('pas de second facteur', CV.carte_admin_html(self.d, PREFIX))

    def test_changement_de_role(self):
        self.ajouter('durand@example.test', 'avocat', MDP_DURAND)
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        self.modifier('durand@example.test', 'role', role='administrateur')
        self.travaux()
        self.modifier('durand@example.test', 'provisoire', password='Promu-Provisoire-11')
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())   # promu : plus de recopie
        self.travaux()
        self.assertEqual(u['password'], MDP_DURAND)
        self.modifier('durand@example.test', 'role', role='avocat')
        self.travaux()
        self.api('m56113/openwebui/comptes/appliquer', {'cle': 'cle-essai-role-1', 'compte': 'durand@example.test'})   # rétrogradation : par un administrateur
        self.modifier('durand@example.test', 'provisoire', password='Retrograde-Provisoire-22')
        self.travaux()
        self.assertEqual(u['password'], 'Retrograde-Provisoire-22')                # rétrogradé : la recopie reprend
        OC._deposer_mdp(self.d, 'durand@example.test', 'Depose-Avant-Promotion-33')
        self.modifier('durand@example.test', 'role', role='administrateur')
        self.travaux()
        self.assertNotEqual(u['password'], 'Depose-Avant-Promotion-33')            # déposé avant la promotion : jamais recopié
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())


class MotDePasseInitial(Base):
    """Compte antérieur au lot 2 créé par la réconciliation : mot de passe initial montré UNE fois à la personne, puis remplacé par le vrai."""

    def setUp(self):
        super().setUp()
        self.relier()
        db = cx.connect(self.state)
        try:
            cx.add_user(db, 'cabinet', {'ident': 'durand@example.test', 'role': 'avocat', 'password': MDP_DURAND})
        finally:
            db.close()
        OC.reconcilier(self.d)
        self.u = self.o.par_courriel('durand@example.test')

    def test_montre_une_fois_dans_l_onglet_du_dossier(self):
        self.assertTrue(OC._chemin_initial(self.d, 'durand@example.test').exists())
        self.traces(self.u['password'])                                          # gardé chiffré, nulle part en clair
        m = self.f.matters[0]
        out = CV.ouvrir(self.d, 'durand@example.test', m)
        self.assertEqual(out['compte'], {'identifiant': 'durand@example.test', 'mot_de_passe': self.u['password']})
        self.assertIn(self.u['password'], out['message'])
        self.assertNotIn('compte', CV.ouvrir(self.d, 'durand@example.test', m))  # plus jamais
        self.assertNotIn(self.u['password'], json.dumps(CV.ouvrir(self.d, 'martin@example.test', m)))   # jamais à une autre personne

    def test_montre_une_fois_sur_la_page_conversations_ia(self):
        html = CV._compte_initial_html(self.d, 'durand@example.test')
        self.assertIn(self.u['password'], html)
        self.assertNotIn(' style=', html)
        self.assertEqual(CV._compte_initial_html(self.d, 'durand@example.test'), '')

    def test_remplace_par_le_vrai_mot_de_passe_au_prochain_changement(self):
        self.modifier('durand@example.test', 'provisoire', password='Nouveau-Provisoire-88')
        self.travaux()
        self.assertEqual(self.u['password'], 'Nouveau-Provisoire-88')
        self.assertFalse(OC._chemin_initial(self.d, 'durand@example.test').exists())
        self.assertNotIn('compte', CV.ouvrir(self.d, 'durand@example.test', self.f.matters[0]))


class UneFois(Base):
    def test_recu_retire_si_la_commande_echoue_garde_si_elle_reussit(self):
        from agent.common import Stop
        from agent.discussions56109 import Refus

        def panne():
            raise Stop('openwebui_injoignable')
        with self.assertRaises(Stop):
            OC.une_fois(self.d, 'cabinet', 'cle-essai-un-0001', 'essai', {'p': 1}, panne)
        self.assertIsNone(self.d.db.execute("SELECT 1 FROM assistant_ops109 WHERE acteur='cabinet' AND cle='cle-essai-un-0001'").fetchone())
        appels = []
        out = OC.une_fois(self.d, 'cabinet', 'cle-essai-un-0001', 'essai', {'p': 2}, lambda: appels.append(1) or {'ok': True})   # même clé, autres données
        self.assertEqual((out, appels), ({'ok': True}, [1]))
        again = OC.une_fois(self.d, 'cabinet', 'cle-essai-un-0001', 'essai', {'p': 2}, lambda: appels.append(2) or {'ok': True})
        self.assertTrue(again['rejoue'])
        self.assertEqual(appels, [1])                                             # un succès n'est jamais refait
        with self.assertRaisesRegex(Refus, 'cle_reutilisee'):
            OC.une_fois(self.d, 'cabinet', 'cle-essai-un-0001', 'essai', {'p': 3}, lambda: {'ok': True})
        self.assertIsNotNone(self.d.db.execute("SELECT 1 FROM assistant_ops109 WHERE acteur='cabinet' AND cle='cle-essai-un-0001' AND etat='fait'").fetchone())


class ConversationDuDossier(Base):
    """``compte_automatique`` (5.6.112) passe par ce module : rôle d'après le compte d'AxiorHub, correspondance gardée."""

    def test_compte_automatique_administrateur_et_correspondance(self):
        self.relier()
        db = cx.connect(self.state)
        try:
            cx.add_user(db, 'cabinet', {'ident': 'martin@example.test', 'role': 'administrateur', 'password': MDP_MARTIN})
        finally:
            db.close()
        out = CV.compte_automatique(self.d, 'martin@example.test', OWUI)
        u = self.o.par_courriel('martin@example.test')
        self.assertEqual(u['role'], 'admin')
        self.assertEqual(out['identifiant'], 'martin@example.test')
        self.assertEqual(out['mot_de_passe'], u['password'])                       # mot de passe initial montré une fois
        self.assertEqual(self.ligne('martin@example.test')['owui_user_id'], u['id'])
        self.assertEqual(CV.compte_automatique(self.d, 'martin@example.test', OWUI), {'existe': True})   # jamais doublé
        self.assertEqual(len(self.o.ecritures('/api/v1/auths/add')), 1)

    def test_compte_automatique_reprend_le_mot_de_passe_recopie_sans_le_montrer(self):
        self.relier()
        db = cx.connect(self.state)
        try:
            cx.add_user(db, 'cabinet', {'ident': 'durand@example.test', 'role': 'avocat', 'password': MDP_DURAND})
        finally:
            db.close()
        OC._deposer_mdp(self.d, 'durand@example.test', MDP_DURAND)
        out = CV.compte_automatique(self.d, 'durand@example.test', OWUI)
        self.assertNotIn('mot_de_passe', out)
        self.assertEqual(self.o.par_courriel('durand@example.test')['password'], MDP_DURAND)
        self.assertFalse(OC._chemin_mdp(self.d, 'durand@example.test').exists())


class Autonome(Base):
    """Distribution autonome : comptes de ``standalone_auth`` (base ``users.sqlite3``), même synchronisation."""

    def setUp(self):
        super().setUp()
        self.relier()
        self.racine = self.state / 'auth'
        cfg = self.state / 'config-essai.json'
        cfg.write_text(json.dumps(self.f.c), encoding='utf-8')
        from agent import standalone_auth

        class Interne:
            config_path = str(cfg)

            def __call__(self, env, start):
                return []
        self.sa = standalone_auth.StandaloneAuth(Interne(), self.racine, 'https://agent.example.test')
        for cible, valeur in (('agent.comptes5642.standalone', lambda: True), ('agent.missions567.auth_root', lambda: self.racine)):
            p = patch(cible, valeur)
            p.start()
            self.addCleanup(p.stop)

    def test_creation_mot_de_passe_provisoire_et_desactivation(self):
        admin = {'id': 0, 'email': 'cabinet@example.test', 'role': 'administrateur'}
        html = self.sa._account_action(admin, {'op': 'create', 'email': 'durand@example.test', 'name': 'DURAND', 'role': 'avocat'})
        provisoire = re.search(r'<code>([^<]+)</code>', html).group(1)
        self.travaux()
        u = self.o.par_courriel('durand@example.test')
        self.assertEqual((u['role'], u['password']), ('user', provisoire))
        uid = self.sa.db.execute("SELECT id FROM users WHERE email='durand@example.test'").fetchone()[0]
        self.sa._account_action(admin, {'op': 'disable', 'id': str(uid)})
        self.travaux()
        self.assertEqual(u['role'], 'pending')
        self.traces(provisoire)


if __name__ == '__main__':
    unittest.main()

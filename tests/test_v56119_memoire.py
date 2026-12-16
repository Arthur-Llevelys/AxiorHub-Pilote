"""5.6.119 (R2) : mémoire de l'interface et de la surveillance, connexion sur base occupée, purge des tentatives, mémoire des services.

Constat (serveur d'un cabinet, 5.6.116) : interface au-delà de ``MemoryHigh=450M`` après quatre jours, échange plein, pages de 30 à 38 s, puis
``database is locked`` dans ``connexion5648._limited`` (le ``DELETE FROM attempts`` du chemin de connexion) : connexion impossible.

- **Mémoire stable** : application réelle (WSGI, en processus) et planificateur de la surveillance, requêtes simulées des pages courantes ;
  ``tracemalloc`` après un échauffement (imports, premiers caches), puis croissance mesurée sur la suite. Le banc de deux heures du cahier
  est réduit ici : ``AXIORHUB_MEMOIRE_REQUETES`` (240 par défaut ; 2000 pour la mesure longue) et tolérances fixées ci-dessous.
- **Connexion sur base occupée** : verrou tenu par une autre connexion ; message « Le serveur est très chargé : réessayez dans un instant »
  (503), jamais d'exception ni de trace ; aucun ``DELETE`` dans le chemin de connexion ; un succès remet le décompte à zéro sans rien effacer.
- **Purge** des tentatives anciennes et des sessions expirées par la tâche de nettoyage (``manage.py cleanup``).
- **Page « Charge du serveur »** : mémoire de chaque service (cgroup v2 simulé dans un dossier temporaire), alerte à 80 % du plafond.

Données fictives (DURAND, MARTIN, DOS-001, DOS-002, example.test) ; aucun réseau. Exécuter avec PYTHONPATH=<racine>:<racine>/tests.
"""
import base64
import gc
import hashlib
import io
import json
import os
import re
from pathlib import Path
import sqlite3
import sys
import tempfile
import time
import tracemalloc
import unittest
from unittest.mock import patch
from urllib.parse import urlencode

from agent import charge_web5693 as cw
from agent import connexion5648 as cx
from agent import memoire_services56119 as M
from agent.common import Stop, private_json
import test_agent as fixtures
import test_v5648

ROOT = Path(__file__).resolve().parents[1]
REQUETES = int(os.environ.get('AXIORHUB_MEMOIRE_REQUETES') or 240)
TOURS = int(os.environ.get('AXIORHUB_MEMOIRE_TOURS') or 200)
TOLERANCE_INTERFACE = 512 * 1024    # octets suivis par tracemalloc, au-delà de l'échauffement (mesure locale : ~30 Kio pour 560 requêtes)
TOLERANCE_SURVEILLANCE = 128 * 1024  # mesure locale : ~15 Kio pour 320 tours
MATTERS = [{'id': 'DOS-001', 'client_name': 'DURAND', 'path': '/Dossiers/DURAND', 'references': ['DOS-001'], 'aliases': ['DURAND'],
            'correspondents': [{'email': 'durand@example.test', 'role': 'client'}]},
           {'id': 'DOS-002', 'client_name': 'MARTIN', 'path': '/Dossiers/MARTIN', 'references': ['DOS-002'], 'aliases': ['MARTIN'],
            'correspondents': [{'email': 'martin@example.test', 'role': 'client'}]}]
PAGES = ('/aujourdhui', '/dossiers', '/dossier?id=DOS-001', '/agenda', '/taches', '/parametres?rubrique=poste', '/live/snapshot', '/live/panel',
         '/rechercher?q=DURAND', '/production', '/connexion', '/static/v430.css')


def _connexions_vivantes():
    gc.collect()
    return sum(1 for o in gc.get_objects() if isinstance(o, sqlite3.Connection))


def _croissance(fonction, echauffement, total):
    """Octets suivis gagnés après l'échauffement ; (croissance, première moitié, seconde moitié)."""
    fonction(echauffement)
    # 5.6.122 : la table des chaînes internes de Python s'agrandit d'un coup (plusieurs Mo, une seule allocation) quand les modules chargés
    # à la demande y ajoutent leurs noms ; agrandie ici une fois pour toutes, elle ne fausse plus la mesure, qui ne porte que sur l'application.
    reserve = [sys.intern('axiorhub-reserve-%d' % i) for i in range(400000)]
    del reserve
    gc.collect()
    tracemalloc.start(1)
    try:
        debut = tracemalloc.get_traced_memory()[0]
        fonction(total // 2)
        gc.collect()
        milieu = tracemalloc.get_traced_memory()[0]
        fonction(total - total // 2)
        gc.collect()
        fin = tracemalloc.get_traced_memory()[0]
    finally:
        tracemalloc.stop()
    return fin - debut, milieu - debut, fin - milieu


# ================================================================================================ 1. mémoire stable
class MemoireStable(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        private_json(self.f.matter_file, MATTERS)
        self.config = self.f.base / 'config.json'
        c = dict(self.f.c)
        c['_path'] = str(self.config)
        private_json(self.config, c)
        self.auth = self.f.base / 'auth.json'
        salt = 'aa' * 16
        self.password = 'password-test-only-long'
        self.origin = 'https://cabinet.example.test'
        private_json(self.auth, {'username': 'admin', 'salt': salt, 'origin': self.origin, 'prefix': '/agent-courriel', 'csrf': 'test-csrf',
                                 'hash': hashlib.scrypt(self.password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()})
        from agent.web import App
        self.app = App(str(self.config), str(self.auth))
        self.cookie = ''
        self.statuts = {}

    def appel(self, chemin, methode='GET', corps=b'', basic=True):
        p, _, q = chemin.partition('?')
        env = {'REQUEST_METHOD': methode, 'PATH_INFO': '/agent-courriel' + p, 'QUERY_STRING': q, 'HTTP_HOST': 'cabinet.example.test',
               'HTTP_X_FORWARDED_PROTO': 'https', 'wsgi.url_scheme': 'http', 'wsgi.input': io.BytesIO(corps), 'CONTENT_LENGTH': str(len(corps)),
               'HTTP_ORIGIN': self.origin, 'REMOTE_ADDR': '192.0.2.20', 'HTTP_ACCEPT': 'text/html',
               'CONTENT_TYPE': 'application/x-www-form-urlencoded'}
        if basic:
            env['HTTP_AUTHORIZATION'] = 'Basic ' + base64.b64encode(('admin:' + self.password).encode()).decode()
        if self.cookie:
            env['HTTP_COOKIE'] = self.cookie
        out = {}

        def start(status, headers, exc=None):
            out.update(status=status, headers=headers)
        corps_reponse = self.app(env, start)
        try:
            for _ in corps_reponse:
                pass
        finally:
            if hasattr(corps_reponse, 'close'):
                corps_reponse.close()
        for nom, valeur in out.get('headers', []):
            if nom == 'Set-Cookie' and valeur.startswith(cx.COOKIE + '=') and 'Max-Age=0' not in valeur:
                self.cookie = valeur.split(';')[0]
        return out.get('status', '')

    def requetes(self, n):
        for i in range(n):
            if i % 60 == 0:   # connexion par la page (version serveur), comme un poste qui se reconnecte
                st = self.appel('/connexion', 'POST', urlencode({'ident': 'admin', 'password': self.password}).encode(), basic=False)
                self.statuts[('POST /connexion', st[:3])] = self.statuts.get(('POST /connexion', st[:3]), 0) + 1
            page = PAGES[i % len(PAGES)]
            st = self.appel(page)
            self.statuts[(page, st[:3])] = self.statuts.get((page, st[:3]), 0) + 1

    def test_R2_interface_memoire_stable_sur_requetes_simulees(self):
        avant = None

        def lot(n):
            self.requetes(n)
        lot(len(PAGES) * 2)
        avant = _connexions_vivantes()
        total, premiere, seconde = _croissance(lot, len(PAGES), REQUETES)
        self.assertEqual(_connexions_vivantes(), avant, 'connexion SQLite gardée après les requêtes')
        erreurs = {k: v for k, v in self.statuts.items() if k[1].startswith('5')}
        self.assertEqual(erreurs, {}, 'erreurs serveur pendant le banc')
        self.assertEqual(self.statuts.get(('/aujourdhui', '200'), 0) > 0, True, self.statuts)
        self.assertLess(total, TOLERANCE_INTERFACE, 'croissance %d o sur %d requêtes (%d puis %d)' % (total, REQUETES, premiere, seconde))
        print('\n[R2] interface : %d requêtes, +%d o (première moitié %d, seconde %d)' % (REQUETES, total, premiere, seconde), file=sys.stderr)

    def test_R2_surveillance_memoire_stable_sur_tours_simules(self):
        from agent.common import load_config
        from agent.desk import Desk
        from agent.watch430 import schedule
        horloge = [time.time()]

        def tours(n):
            for _ in range(n):
                horloge[0] += 15                       # un tour toutes les 15 s, comme ``watch430.watcher``
                d = Desk(load_config(str(self.config)))
                try:
                    schedule(d, horloge[0])
                except (Stop, sqlite3.Error):
                    pass
                finally:
                    d.db.close()
        tours(20)
        avant = _connexions_vivantes()
        total, premiere, seconde = _croissance(tours, 20, TOURS)
        self.assertEqual(_connexions_vivantes(), avant, 'connexion SQLite gardée par la surveillance')
        self.assertLess(total, TOLERANCE_SURVEILLANCE, 'croissance %d o sur %d tours (%d puis %d)' % (total, TOURS, premiere, seconde))
        print('\n[R2] surveillance : %d tours, +%d o (première moitié %d, seconde %d)' % (TOURS, total, premiere, seconde), file=sys.stderr)

    def test_R2_cle_du_schema_ignore_les_ecritures(self):
        """Linux : ``st_ctime`` change à chaque écriture ; la clé de « base déjà préparée » n'en dépend jamais (sinon préparation complète
        rejouée à chaque ouverture et ensemble sans fin). Windows ou macOS : la date de création compte."""
        from types import SimpleNamespace
        from agent import desk as desk_module
        avant = SimpleNamespace(st_ctime_ns=1_000, st_dev=7, st_ino=42)
        apres = SimpleNamespace(st_ctime_ns=9_000, st_dev=7, st_ino=42)
        with patch.object(desk_module.os, 'name', 'posix'):
            self.assertEqual(desk_module._naissance(avant), desk_module._naissance(apres))
        self.assertEqual(desk_module._naissance(SimpleNamespace(st_birthtime_ns=5, st_ctime_ns=9)), 5)
        self.assertNotEqual(desk_module._naissance(SimpleNamespace(st_birthtime=1.0)), desk_module._naissance(SimpleNamespace(st_birthtime=2.0)))

    def test_R2_base_deja_preparee_apres_une_ecriture(self):
        """Comportement : une écriture dans la base puis une nouvelle ouverture ne rejouent pas la préparation du schéma."""
        from agent import desk as desk_module
        from agent.desk import Desk
        d = Desk(self.f.c)
        d.setting('essai56119.cle', {'n': 1})
        d.db.commit()
        d.db.close()
        time.sleep(0.05)
        with patch.object(desk_module.Desk, '_prepare_waiting', side_effect=AssertionError('préparation rejouée')) as prep:
            for n in range(3):
                d = Desk(self.f.c)
                d.setting('essai56119.cle', {'n': n + 2})
                d.db.commit()
                d.db.close()
        self.assertEqual(prep.call_count, 0)

    def test_R2_ensembles_de_schema_bornes(self):
        """Une clé par connexion ouverte (``id(desk.db)``) : ensembles bornés, quel que soit le nombre de connexions."""
        from agent.desk import Desk
        import importlib
        modules = ('factures56118', 'sources_us56117', 'file5651', 'veille56117', 'archives56118', 'conversion56118', 'dossiers5697', 'fiche5698', 'infogreffe56117',
                   'intentions56118', 'parties56117', 'pieces56117', 'sauvegarde56118', 'signature56117')
        gardes = []
        for nom in modules:
            m = importlib.import_module('agent.' + nom)
            ensemble = next(v for k, v in vars(m).items() if k in ('_PRET', '_SCHEMA_PRET', '_COLONNES_PRETES') and isinstance(v, set))
            ensemble.clear()
            gardes.append((nom, ensemble))
        for _ in range(3):
            for nom, ensemble in gardes:
                for i in range(300):
                    ensemble.add(('etat-fictif', 10_000_000 + i))     # forme des clés réelles, sans ouvrir 300 connexions
        # appel réel : la préparation du schéma ajoute sa clé et vide l'ensemble au-delà de la borne
        from agent import factures56118 as F
        d = Desk(self.f.c)
        try:
            F.ensure_schema(d)
        finally:
            d.db.close()
        self.assertLessEqual(len(F._PRET), 257)
        # chaque module : 300 clés fictives puis une vraie préparation du schéma : l'ensemble redescend sous la borne
        d = Desk(self.f.c)
        try:
            for nom, ensemble in gardes:
                m = importlib.import_module('agent.' + nom)
                preparer = getattr(m, 'ensure_schema', None) or getattr(m, 'migrer')
                ensemble.update(('etat-fictif', 20_000_000 + i) for i in range(300))
                for cle in [k for k in ensemble if not (isinstance(k, tuple) and k[:1] == ('etat-fictif',))]:
                    ensemble.discard(cle)          # la vraie connexion n'est pas encore « prête » : la préparation va jusqu'à la borne
                preparer(d)
                self.assertLessEqual(len(ensemble), 257, nom + ' : ensemble des schémas préparés non borné')
        finally:
            d.db.close()


# ================================================================================================ 2. connexion et base occupée
class ConnexionBaseOccupee(test_v5648.Base):
    def verrou(self, mode='EXCLUSIVE'):
        db = sqlite3.connect(str(self.state / cx.DB_NAME), timeout=1, isolation_level=None)
        db.execute('BEGIN ' + mode)
        self.addCleanup(db.close)
        self.addCleanup(lambda: db.execute('ROLLBACK') if db.in_transaction else None)
        return db

    def setUp(self):
        super().setUp()
        p = patch.object(cx, 'DELAI_BASE', 0.2)
        p.start()
        self.addCleanup(p.stop)
        self.request('/connexion')                         # base des comptes créée

    def test_R2_chemin_de_connexion_sans_delete(self):
        """Requêtes réellement envoyées : échecs puis succès de connexion sans aucun DELETE ; seule la tâche de nettoyage efface."""
        requetes = []
        connect_reel = cx.connect

        def connect_trace(state_dir):
            db = connect_reel(state_dir)
            db.set_trace_callback(requetes.append)
            return db
        with patch.object(cx, 'connect', connect_trace):
            for _ in range(3):
                self.assertEqual(self.login(password='mauvais-mot-de-passe')['status'], '401 Unauthorized')
            self.assertEqual(self.login()['status'], '303 See Other')
            connexion = list(requetes)
            del requetes[:]
            cx.purger(self.state)
        self.assertTrue(any(r.lstrip().upper().startswith('INSERT') for r in connexion), connexion[:20])
        self.assertEqual([r for r in connexion if 'DELETE' in r.upper()], [])
        self.assertTrue(any(r.lstrip().upper().startswith('DELETE FROM ATTEMPTS') for r in requetes), requetes)

    def test_R2_base_verrouillee_message_lisible_503_sans_exception(self):
        self.verrou('EXCLUSIVE')
        r = self.login()
        self.assertEqual(r['status'], '503 Service Unavailable', r['body'][:400])
        self.assertIn('Le serveur est très chargé : réessayez dans un instant.', r['body'])
        self.assertNotIn('Traceback', r['body'])
        self.assertNotIn('OperationalError', r['body'])
        self.assertNotIn('locked', r['body'])
        self.assertEqual(r['headers'].get('Retry-After'), '5')

    def test_R2_ecriture_occupee_pendant_la_connexion(self):
        """Verrou d'écriture (une autre écriture en cours) : la lecture des tentatives passe, l'écriture attend puis échoue lisiblement."""
        self.verrou('IMMEDIATE')
        db = cx.connect(self.state)
        try:
            self.assertFalse(cx._limited(db, 'ident:admin', 'ident'))   # lecture seule : jamais bloquée par une écriture en cours
            with self.assertRaises(Stop) as ctx:
                cx.check_password(db, self.auth_data(), 'admin', self.password, '192.0.2.10')
            self.assertEqual(str(ctx.exception), 'serveur_charge')
            self.assertFalse(db.in_transaction)
        finally:
            db.close()
        r = self.login()
        self.assertEqual(r['status'], '503 Service Unavailable')
        self.assertIn(cx.MESSAGES['serveur_charge'], r['body'])

    def auth_data(self):
        return json.loads(Path(self.app.auth_path).read_text(encoding='utf-8'))

    def test_R2_succes_remet_le_decompte_a_zero_sans_effacer(self):
        for _ in range(4):
            self.assertEqual(self.login(password='mauvais-mot-de-passe')['status'], '401 Unauthorized')
        self.assertEqual(self.login()['status'], '303 See Other')
        db = cx.connect(self.state)
        try:
            echecs = db.execute("SELECT COUNT(*) FROM attempts WHERE scope='ident:admin'").fetchone()[0]
            succes = db.execute("SELECT COUNT(*) FROM attempts WHERE scope='ok:ident:admin'").fetchone()[0]
        finally:
            db.close()
        self.assertEqual((echecs, succes), (4, 1))                     # rien d'effacé : le succès est noté
        for _ in range(4):
            self.assertEqual(self.login(password='mauvais-mot-de-passe')['status'], '401 Unauthorized')
        self.assertEqual(self.login()['status'], '303 See Other')       # 4 échecs depuis le succès : pas de blocage
        for _ in range(5):
            self.login(password='mauvais-mot-de-passe')
        self.assertEqual(self.login()['status'], '429 Too Many Requests')   # 5 échecs depuis le dernier succès : blocage maintenu


# ================================================================================================ 3. purge par la tâche de nettoyage
class PurgeNettoyage(test_v5648.Base):
    def test_R2_purge_des_tentatives_et_sessions_par_cleanup(self):
        self.request('/connexion')
        maintenant = time.time()
        db = cx.connect(self.state)
        try:
            db.executemany('INSERT INTO attempts(scope,at) VALUES(?,?)', [('ident:durand', maintenant - 3 * 86400), ('ip:192.0.2.30', maintenant - 2 * 86400),
                                                                          ('ident:martin', maintenant - 60), ('ok:ident:martin', maintenant - 30)])
            db.execute("INSERT INTO sessions(token_hash,user_id,stamp,created,expires) VALUES('ancienne',0,'x','2026-01-01T00:00:00+00:00','2026-01-02T00:00:00+00:00')")
            db.execute("INSERT INTO sessions(token_hash,user_id,stamp,created,expires) VALUES('valable',0,'x','2026-01-01T00:00:00+00:00','2999-01-01T00:00:00+00:00')")
            db.execute("INSERT INTO attente5688 VALUES('etape-expiree','cabinet',0,0,'','192.0.2.30','2026-01-01T00:00:00+00:00')")
            db.execute("INSERT INTO attente5688 VALUES('etape-en-cours','cabinet',0,0,'','192.0.2.30','2999-01-01T00:00:00+00:00')")
            db.commit()
        finally:
            db.close()
        config = Path(self.f.base) / 'config-cleanup.json'
        private_json(config, self.f.c)
        import manage
        sortie = io.StringIO()
        with patch.object(sys, 'argv', ['manage.py', '--config', str(config), 'cleanup', '--days', '30']), patch('sys.stdout', sortie):
            self.assertEqual(manage.main(), 0)
        self.assertIn('2 tentative(s) de connexion de plus de 24 h et 1 session(s) expirée(s) purgées.', sortie.getvalue())
        db = cx.connect(self.state)
        try:
            restes = sorted(r[0] for r in db.execute('SELECT scope FROM attempts'))
            sessions = sorted(r[0] for r in db.execute('SELECT token_hash FROM sessions'))
            etapes = [r[0] for r in db.execute('SELECT token_hash FROM attente5688')]
        finally:
            db.close()
        self.assertEqual(restes, ['ident:martin', 'ok:ident:martin'])
        self.assertEqual(sessions, ['valable'])
        self.assertEqual(etapes, ['etape-en-cours'])
        self.assertEqual(cx.purger(self.state), {'tentatives': 0, 'sessions': 0})   # rejouable

    def test_R2_cleanup_sans_base_des_comptes_ne_la_cree_pas(self):
        config = Path(self.f.base) / 'config-poste.json'
        etat = Path(self.f.base) / 'etat-poste'
        etat.mkdir()
        private_json(config, dict(self.f.c, state_dir=str(etat)))
        import manage
        with patch.object(sys, 'argv', ['manage.py', '--config', str(config), 'cleanup']), patch('sys.stdout', io.StringIO()):
            manage.main()
        self.assertFalse((etat / cx.DB_NAME).exists())


# ================================================================================================ 4. page « Charge du serveur »
def _cgroup(racine, unite, actuel, haut='max', maxi='max', echange='0'):
    d = Path(racine) / 'system.slice' / (unite + '.service')
    d.mkdir(parents=True, exist_ok=True)
    for nom, valeur in (('memory.current', actuel), ('memory.high', haut), ('memory.max', maxi), ('memory.swap.current', echange), ('memory.swap.max', 'max')):
        (d / nom).write_text(str(valeur) + '\n', encoding='ascii')
    return d


MO = 1024 * 1024


class ChargeMemoire(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.racine = Path(self.t.name) / 'cgroup'
        self.proc = Path(self.t.name) / 'cgroup-du-processus'
        self.proc.write_text('0::/system.slice/axiorhub-mail-ui.service\n', encoding='utf-8')

    def test_R2_releve_par_service_plafond_de_freinage_et_alerte_a_80_pourcent(self):
        _cgroup(self.racine, 'axiorhub-mail-ui', 1300 * MO, 1536 * MO, 2048 * MO, 20 * MO)        # 84,6 % du freinage
        _cgroup(self.racine, 'axiorhub-mail-watch', 300 * MO, 'max', 1536 * MO)                  # 19,5 % de l'arrêt
        _cgroup(self.racine, 'axiorhub-mail-desk-worker@1', 500 * MO, 1536 * MO, 2048 * MO)
        _cgroup(self.racine, 'autre-service', 900 * MO)
        r = M.releve(self.racine, self.proc)
        self.assertTrue(r['disponible'])
        par = {s['unite']: s for s in r['services']}
        self.assertEqual(list(par), ['axiorhub-mail-ui', 'axiorhub-mail-watch', 'axiorhub-mail-desk-worker@1'])
        self.assertEqual((par['axiorhub-mail-ui']['plafond'], par['axiorhub-mail-ui']['plafond_genre']), (1536 * MO, 'MemoryHigh'))
        self.assertEqual((par['axiorhub-mail-watch']['plafond'], par['axiorhub-mail-watch']['plafond_genre']), (1536 * MO, 'MemoryMax'))
        self.assertTrue(par['axiorhub-mail-ui']['alerte'])
        self.assertFalse(par['axiorhub-mail-watch']['alerte'])
        self.assertFalse(par['axiorhub-mail-desk-worker@1']['alerte'])
        self.assertEqual(M.taille(1536 * MO), '1,5 Go')
        self.assertEqual(M.taille(2048 * MO), '2 Go')
        self.assertEqual(M.taille(365 * MO), '365 Mo')
        html = cw.memoire_html(r, administrateur=True)
        self.assertEqual(html.count('role="alert"'), 1)
        self.assertIn('Interface du cabinet utilise 85 % de son plafond (1,3 Go sur 1,5 Go).', html)
        self.assertIn('sudo systemctl restart axiorhub-mail-ui', html)
        self.assertIn('Travailleur des tâches de fond (1)', html)
        self.assertIn('(freinage)', html)
        self.assertIn('(arrêt)', html)
        html_avocat = cw.memoire_html(r, administrateur=False)
        self.assertNotIn('systemctl', html_avocat)
        self.assertIn('Prévenez l’administrateur du cabinet', html_avocat)

    def test_R2_seuil_exact_de_80_pourcent(self):
        _cgroup(self.racine, 'axiorhub-mail-watch', 1228 * MO, 'max', 1535 * MO)   # 80,0 %
        self.assertTrue(M.releve(self.racine, self.proc)['services'][0]['alerte'])
        _cgroup(self.racine, 'axiorhub-mail-watch', 1200 * MO, 'max', 1536 * MO)   # 78,1 %
        self.assertFalse(M.releve(self.racine, self.proc)['services'][0]['alerte'])

    def test_R2_sans_systemd_mesure_indisponible_jamais_un_faux_zero(self):
        r = M.releve(Path(self.t.name) / 'absent', Path(self.t.name) / 'absent-proc')
        self.assertFalse(r['disponible'])
        html = cw.memoire_html(r)
        self.assertIn('Mémoire par service non mesurée sur ce système', html)
        self.assertIsNone(re.search(r'(?<![0-9,])0 Mo', html), html)          # « 70 Mo » (ce processus, sous Linux) n'est pas un faux zéro
        status = Path(self.t.name) / 'status'
        status.write_text('Name:\tpython3\nVmRSS:\t  374784 kB\n', encoding='utf-8')
        self.assertEqual(M.processus(status), 374784 * 1024)
        self.assertIn('366 Mo', cw.memoire_html({'disponible': False, 'processus': M.processus(status)}))

    def test_R2_page_charge_du_serveur_affiche_la_memoire_et_ne_casse_jamais(self):
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        from agent.desk import Desk
        desk = Desk(f.c)
        self.addCleanup(desk.db.close)
        _cgroup(self.racine, 'axiorhub-mail-ui', 1400 * MO, 1536 * MO, 2048 * MO)
        with patch.object(M, 'RACINE', self.racine), patch.object(M, 'PROC_CGROUP', self.proc):
            html = cw.section_html(desk, '/p', 'cabinet', 'administrateur')
        self.assertIn('id="charge5693-memoire"', html)
        self.assertIn('role="alert"', html)
        self.assertLess(html.index('charge5693-memoire'), html.index('Fréquence de surveillance'))
        with patch.object(M, 'releve', side_effect=OSError('illisible')):
            html = cw.section_html(desk, '/p', 'cabinet', 'administrateur')
        self.assertIn('Mémoire par service non mesurée', html)

    def test_R2_signalement_au_fil_une_fois_par_jour(self):
        f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        from datetime import datetime, timezone
        from agent.desk import Desk
        desk = Desk(f.c)
        self.addCleanup(desk.db.close)
        _cgroup(self.racine, 'axiorhub-mail-watch', 1400 * MO, 'max', 1536 * MO)
        r = M.releve(self.racine, self.proc)
        jour = datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
        self.assertEqual(M.signaler(desk, r, jour), 1)
        self.assertEqual(M.signaler(desk, r, jour), 1)
        lignes = desk.db.execute("SELECT message FROM live_events_v430 WHERE dedupe LIKE 'memoire56119-%'").fetchall()
        self.assertEqual(len(lignes), 1)
        self.assertIn('Surveillance (courriels, agenda, documents) utilise 91 %', lignes[0][0])


# ================================================================================================ 5. unités systemd
class Unites(unittest.TestCase):
    def lire(self, nom):
        valeurs = {}
        for ligne in (ROOT / 'deploy' / nom).read_text(encoding='utf-8').splitlines():
            if '=' in ligne and not ligne.startswith('#'):
                k, _, v = ligne.partition('=')
                valeurs.setdefault(k.strip(), []).append(v.strip())
        return valeurs

    def test_R2_plafonds_des_unites(self):
        ui = self.lire('axiorhub-mail-ui.service')
        self.assertEqual((ui['MemoryHigh'], ui['MemoryMax'], ui['MemorySwapMax']), (['1536M'], ['2G'], ['512M']))
        self.assertEqual(self.lire('axiorhub-mail-watch.service')['MemoryMax'], ['1536M'])
        for nom in ('axiorhub-mail-ui.service', 'axiorhub-mail-watch.service'):
            self.assertIn('MALLOC_ARENA_MAX=2', self.lire(nom).get('Environment', []), nom)
            self.assertNotIn(b'\r', (ROOT / 'deploy' / nom).read_bytes(), nom)


if __name__ == '__main__':
    unittest.main()

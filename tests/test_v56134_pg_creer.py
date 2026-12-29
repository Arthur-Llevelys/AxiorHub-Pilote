"""5.6.134 : « Préparer PostgreSQL pour moi » et construction Windows propre. Le serveur est imité ; ``VraiServeur`` tourne sur GitHub."""
import importlib.util
import json
from pathlib import Path
import socket
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
import zipfile

from agent import base134 as B, base134_creer as C
from agent.common import Stop
import faux_pg134 as FP
import test_v56109_historique as t109

ROOT = Path(__file__).resolve().parents[1]
ADMIN = 'secret-admin-fictif'


class _Rien:
    def __init__(self, v=None):
        self.v = v

    def fetchone(self):
        return self.v


class FauxServeur:
    """Ce que ``creer`` demande à un serveur : rôles, bases, ordres reçus."""

    def __init__(self, roles=None, bases=None, chef=True):
        self.roles, self.bases, self.chef, self.ordres, self.parametres = roles or {}, bases or {}, chef, [], None
        self.pgconn = types.SimpleNamespace(encrypt_password=lambda mdp, nom, algo: b'SCRAM-SHA-256$fictif')

    def connecter(self, p, cabinet):
        self.parametres = p
        return B.Base(self, True, cabinet)

    def execute(self, sql, p=()):
        texte = sql if isinstance(sql, str) else sql.texte
        self.ordres.append(texte)
        if 'shobj_description' in texte:
            return _Rien(self.roles.get(p[0]))
        if 'pg_database' in texte:
            return _Rien(self.bases.get(p[0]))
        if 'current_user' in texte:
            return _Rien({'chef': self.chef})
        return _Rien()

    def transaction(self):
        from contextlib import nullcontext
        return nullcontext()

    def close(self):
        pass


class _Sql:
    def __init__(self, texte):
        self.texte = texte

    def format(self, *a):
        return _Sql(self.texte.format(*[x.texte for x in a]))


def faux_psycopg():
    m = types.ModuleType('psycopg')
    m.Error = type('Error', (Exception,), {'__module__': 'psycopg'})
    m.sql = types.ModuleType('psycopg.sql')
    m.sql.SQL, m.sql.Identifier, m.sql.Literal = _Sql, lambda n: _Sql('"%s"' % n), lambda v: _Sql("'%s'" % v)
    m.rows = types.ModuleType('psycopg.rows')
    m.rows.dict_row = None
    return m


class Creation(t109.Base):
    def creer(self, serveur, **data):
        m = faux_psycopg()
        with patch.dict(sys.modules, {'psycopg': m, 'psycopg.sql': m.sql, 'psycopg.rows': m.rows}), patch('agent.base134._connecter_pg', serveur.connecter):
            return C.creer(self.d, {'hote': '127.0.0.1', 'port': '5432', 'admin': 'postgres', 'admin_mot_de_passe': ADMIN, **data})

    def test_cree_l_utilisateur_et_la_base_sans_garder_le_mot_de_passe(self):
        s = FauxServeur()
        r = self.creer(s)
        n = C.nom(self.d)
        self.assertEqual((r['base'], r['utilisateur']), (n, n))
        self.assertGreaterEqual(len(r['mot_de_passe']), 40)
        self.assertEqual((s.parametres['user'], s.parametres['dbname'], s.parametres['password']), ('postgres', 'postgres', ADMIN))
        tout = '\n'.join(s.ordres)
        self.assertIn('CREATE ROLE "%s" LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE' % n, tout)
        self.assertIn('CREATE DATABASE "%s" OWNER "%s" ENCODING \'UTF8\'' % (n, n), tout)
        self.assertIn('REVOKE ALL ON DATABASE "%s" FROM PUBLIC' % n, tout)
        for secret in (ADMIN, r['mot_de_passe']):
            self.assertNotIn(secret, tout)                                          # le serveur peut journaliser les ordres
        self.assertNotIn(ADMIN, json.dumps(r))
        self.assertFalse(Path(self.d.c['state_dir']).joinpath(*B.SECRET).exists())
        self.assertFalse([o for o in s.ordres if o.startswith(('DROP', 'DELETE', 'TRUNCATE'))])

    def test_reprise_apres_coupure(self):
        n = C.nom(self.d)
        s = FauxServeur({n: {'marque': 'AxiorHub Pilote ' + n, 'chef': False}}, {n: {'maitre': n, 'codage': 'UTF8'}})
        self.creer(s)
        self.assertTrue(any(o.startswith('ALTER ROLE') for o in s.ordres))
        self.assertFalse(any(o.startswith('CREATE') for o in s.ordres))

    def test_ce_qui_n_est_pas_a_nous_n_est_pas_touche(self):
        n = C.nom(self.d)
        for s in (FauxServeur({n: {'marque': None, 'chef': False}}), FauxServeur({n: {'marque': 'AxiorHub Pilote ' + n, 'chef': True}}),
                  FauxServeur({n: {'marque': 'AxiorHub Pilote ' + n, 'chef': False}}, {n: {'maitre': 'autre', 'codage': 'UTF8'}})):
            with self.assertRaises(Stop) as r:
                self.creer(s)
            self.assertEqual(str(r.exception), 'base134_nom_pris')
            self.assertFalse(any('CREATE DATABASE' in o for o in s.ordres))

    def test_serveur_distant_certificat_exige(self):
        s = FauxServeur(chef=False)
        self.creer(s, hote='pg.cabinet.test')
        self.assertEqual(s.parametres['sslmode'], 'verify-full')
        self.assertTrue(any(o.startswith('GRANT') for o in s.ordres))

    def test_detecter(self):
        with socket.socket() as ecoute:
            ecoute.bind(('127.0.0.1', 0))
            ecoute.listen(1)
            port = ecoute.getsockname()[1]

            def repondre():
                c, _ = ecoute.accept()
                with c:
                    if c.recv(8) == b'\x00\x00\x00\x08\x04\xd2\x16\x2f':
                        c.sendall(b'N')
            t = threading.Thread(target=repondre, daemon=True)
            t.start()
            self.assertEqual(C.detecter((port,), 2), port)
            t.join(5)
        self.assertEqual(C.detecter((port,), .2), 0)


@unittest.skipUnless(FP.reel(), 'aucun serveur PostgreSQL d’essai (AXIORHUB_PG_ESSAI)')
class VraiServeur(t109.Base):
    def test_creation_essai_reprise(self):
        a = FP.reel()
        data = {'hote': a['hote'], 'port': a['port'], 'admin': a['utilisateur'], 'admin_mot_de_passe': a['mot_de_passe']}
        n = C.nom(self.d)

        def menage():
            import psycopg
            with psycopg.connect(host=a['hote'], port=a['port'], dbname='postgres', user=a['utilisateur'], password=a['mot_de_passe'], autocommit=True) as cn:
                cn.execute('DROP DATABASE IF EXISTS "%s" WITH (FORCE)' % n)
                cn.execute('DROP ROLE IF EXISTS "%s"' % n)
        menage()
        self.addCleanup(menage)
        for _ in range(2):                                                          # la seconde fois : reprise, nouveau mot de passe
            r = B.regler(self.d, C.creer(self.d, data))
            self.assertTrue(B.essayer(self.d, r)['ok'])
        b = B.ouvrir_postgresql(self.d, r)
        try:
            vu = b.un('SELECT rolsuper AS a, rolcreatedb AS b, rolcreaterole AS c FROM pg_roles WHERE rolname=current_user')
        finally:
            b.fermer()
        self.assertEqual((vu['a'], vu['b'], vu['c']), (False, False, False))
        with self.assertRaises(Stop) as faux:
            C.creer(self.d, {**data, 'admin_mot_de_passe': 'faux'})
        self.assertEqual(str(faux.exception), 'base134_acces_refuse')


class ConstructionWindows(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        s = importlib.util.spec_from_file_location('build_windows_creer134', ROOT / 'scripts' / 'build-windows.py')
        cls.W = importlib.util.module_from_spec(s)
        s.loader.exec_module(cls.W)

    def archive(self, dossier, noms):
        f = Path(dossier) / 'app.zip'
        with zipfile.ZipFile(f, 'w') as z:
            for n, t in noms.items():
                z.writestr(n, t)
        return f

    def test_versions_figees_exigees(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / 'r.txt'
            f.write_text('# x\npaquet-inexistant134==1.0  # note\ncryptography==0.0.1 ; sys_platform == "win32"\n', encoding='utf-8')
            e = self.W.ecarts_de_versions(f)
        self.assertEqual(len(e), 2)
        self.assertIn('paquet-inexistant134 absent', e[0])

    def test_archive_propre_seulement(self):
        with tempfile.TemporaryDirectory() as t:
            init = {'AxiorHub Pilote/_internal/agent/__init__.py': "__version__ = '9.9.9'\n"}
            self.assertTrue(self.W.depuis_archive(self.archive(t, init), Path(t) / 'a', '9.9.9').is_dir())
            for noms, motif in (({**init, 'AxiorHub Pilote/_internal/torch/x.py': ''}, 'sans rapport'), ({**init, 'AxiorHub Pilote/../../x': ''}, 'refusée'),
                                ({'AxiorHub Pilote/_internal/agent/__init__.py': "__version__ = '1'"}, 'version')):
                with self.assertRaisesRegex(SystemExit, motif):
                    self.W.depuis_archive(self.archive(t, noms), Path(t) / 'b', '9.9.9')


if __name__ == '__main__':
    unittest.main()

"""5.6.134 (lot AZ) : PostgreSQL dans les paquets, les conteneurs, l'installation du serveur et le contrôle des copies. Rien n'est téléchargé ni lancé."""
import importlib.util
import json
import os
from pathlib import Path
import re
import sqlite3
import tarfile
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent


def lire(nom):
    return (ROOT / nom).read_text(encoding='utf-8')


class Paquets(unittest.TestCase):
    def test_meme_version_du_pilote_partout(self):
        for nom in ('scripts/windows-requirements.txt', 'scripts/macos-requirements.txt', 'docker/Dockerfile', 'install-interface.py', '.github/workflows/tests.yml'):
            self.assertEqual(set(re.findall(r'psycopg(?:-binary)?==([\d.]+)', lire(nom))), {'3.3.11'}, nom)
        self.assertIn('psycopg_binary', lire('scripts/build-windows.py'))
        self.assertIn('psycopg_binary', lire('scripts/build-macos.py'))
        self.assertIn('LGPL-3.0-psycopg.txt', lire('THIRD_PARTY_NOTICES.md'))
        self.assertIn('GNU LESSER GENERAL PUBLIC LICENSE', lire('LICENSES/LGPL-3.0-psycopg.txt'))
        noms = {c['name'] for c in json.loads(lire('SBOM.cdx.json'))['components']}
        self.assertTrue({'psycopg', 'psycopg-binary', 'postgres'} <= noms)

    def test_conteneurs(self):
        for nom in ('docker-compose.yml', 'deploy/vps/docker-compose.yml'):
            texte = lire(nom)
            bloc = texte[texte.index('  conduite-db:\n    image'):]
            bloc = bloc[:re.search(r'\n(?=  [a-z][\w-]*:\n|volumes:)', bloc).start()]
            self.assertIn('profiles: ["conduite"]', bloc)                # une installation existante ne démarre pas ce service
            self.assertNotIn('ports:', bloc)
            self.assertIn('POSTGRES_PASSWORD_FILE', bloc)
            self.assertNotRegex(bloc, r'POSTGRES_PASSWORD:')
            self.assertIn('pg_isready', bloc)
            self.assertIn('conduite-secret:/run/conduite:ro', texte)
        for nom in ('.env.example', 'deploy/vps/env.example'):
            self.assertRegex(lire(nom), r'(?m)^COMPOSE_PROFILES=conduite$')
            self.assertRegex(lire(nom), r'(?m)^AXIORHUB_CONDUITE_PG_HOTE=conduite-db$')
        self.assertIn('COMPOSE_PROFILES=conduite,ollama', lire('deploy/vps/install-vps.sh'))
        self.assertIn('agent.migration134 copie', lire('deploy/vps/backup.sh'))


@unittest.skipUnless(os.name == 'posix', 'installateur du serveur : Linux seulement')
class Serveur(unittest.TestCase):
    def essai(self, reponses, prise=True, psql='/usr/bin/psql'):
        import installer
        appels = []

        def executer(cmd, **k):
            appels.append(cmd)
            code, sortie = next((v for c, v in reponses.items() if c in ' '.join(cmd)), (0, ''))
            return types.SimpleNamespace(returncode=code, stdout=sortie)
        with tempfile.TemporaryDirectory() as t, patch('installer.shutil.which', lambda n: psql):
            r = installer.preparer_postgresql(t, os.getuid(), os.getgid(), True, executer, t if prise else t + '/absent')
            f = Path(t) / 'conduite134.json'
            return r[0], appels, json.loads(f.read_text()) if f.is_file() else None, (f.stat().st_mode & 0o777) if f.is_file() else None

    def test_compte_et_base_crees_une_fois(self):
        fait, appels, reglage, droits = self.essai({})
        self.assertTrue(fait)
        self.assertEqual((reglage['base'], reglage['utilisateur'], droits), ('axiorhub_conduite', 'axiorhub-mail', 0o640))
        self.assertNotIn('mot_de_passe', reglage)
        self.assertTrue(any('createuser' in c and '--no-superuser' in c for c in appels) and any('createdb' in c for c in appels))
        fait, appels, _, _ = self.essai({'SELECT 1': (0, '1\n')})
        self.assertTrue(fait)
        self.assertFalse(any('createuser' in c or 'createdb' in c for c in appels))

    def test_echec_jamais_bloquant(self):
        for reponses, k in (({'apt-get': (100, '')}, {}), ({}, {'psql': None}), ({}, {'prise': False}), ({'SELECT 1': (2, '')}, {}), ({'createdb': (1, '')}, {})):
            fait, _, reglage, _ = self.essai(reponses, **k)
            self.assertEqual((fait, reglage), (False, None))


class Copies(unittest.TestCase):
    def verifier(self, choix, copie):
        spec = importlib.util.spec_from_file_location('verify134', ROOT / 'deploy/vps/verify-backup.py')
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as t:
            def base(nom, *sql):
                db = sqlite3.connect(Path(t) / nom)
                for s in sql:
                    db.execute(*s) if isinstance(s, tuple) else db.execute(s)
                db.commit()
                db.close()
            base('desk.sqlite3', 'CREATE TABLE settings(key TEXT PRIMARY KEY, value TEXT)', ('INSERT INTO settings VALUES(?,?)', ('base134:choix', json.dumps(choix))))
            noms = ['desk.sqlite3']
            if copie is not None:
                base('conduite134-copie.sqlite3', 'CREATE TABLE az134_schema(cle TEXT, valeur TEXT)', 'CREATE TABLE az134_plan(dossier TEXT)', "INSERT INTO az134_plan VALUES('D1')",
                     *([("INSERT INTO az134_schema VALUES('copie_du',?)", (copie,))] if copie else []))
                noms.append('conduite134-copie.sqlite3')
            archive = Path(t) / 'donnees.tar.gz'
            with tarfile.open(archive, 'w:gz') as tar:
                for n in noms:
                    tar.add(Path(t) / n, arcname='axiorhub/state/' + n)
            return m.verify(archive)

    def test_copie_exigee_seulement_avec_postgresql(self):
        pg = {'moteur': 'postgresql', 'etat': 'actif'}
        self.assertEqual(self.verifier({'moteur': 'sqlite', 'etat': 'actif'}, None)['conduite_postgresql'], [])
        self.assertEqual(self.verifier({'moteur': 'postgresql', 'etat': 'a_regler'}, None)['conduite_postgresql'], [])
        self.assertEqual(self.verifier(pg, '2026-12-25T02:00:00')['conduite_postgresql'], [{'copie_du': '2026-12-25T02:00:00', 'plans': 1}])
        for copie in (None, ''):
            with self.assertRaisesRegex(ValueError, 'snapshot_sans_copie_de_la_conduite'):
                self.verifier(pg, copie)


if __name__ == '__main__':
    unittest.main()

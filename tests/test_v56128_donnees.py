"""5.6.128 (P14) : exporter et importer toutes les données et réglages.

Deux installations fictives réelles (``Desk`` temporaires) : la première est exportée par le vrai travail d'export (``export5688``) avec
l'option « réglages » ; l'archive est importée dans la seconde, vide. Aucun réseau ; données fictives (DOS-001, example.test).
"""
import json
from pathlib import Path
import shutil
import unittest
import zipfile

from agent import donnees56128 as DN, export5688 as EX, vault567
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

PHRASE = 'phrase-fictive-du-cabinet-2026'
JETON = 'jeton-fictif-0123456789abcdef'


class Base(unittest.TestCase):
    def installation(self):
        f = fx.EngineTests('test_observation_has_no_mail_write')
        f.setUp()
        self.addCleanup(f.doCleanups)
        d = Desk(f.c)
        self.addCleanup(d.db.close)
        return d

    def setUp(self):
        self.a = self.installation()
        self.a.setting('affichage:theme_fictif', {'couleur': 'bleu'})
        self.a.setting('connexion:fictive', {'url': 'https://api.example.test', 'api_key': JETON})
        self.a.db.execute("INSERT INTO notes(key, data, updated) VALUES('note-p14', ?, '2026-12-20')", (json.dumps({'texte': 'Note fictive DOS-001'}),))
        self.a.db.execute("INSERT INTO tasks(id, matter, title, due, status, created) VALUES('t-p14', 'DOS-001', 'Relancer le greffe (fictif)', "
                          "'2026-12-30', 'open', '2026-12-20')")
        self.a.db.commit()
        vault567.write(Path(self.a.c['state_dir']) / 'vault' / 'essai128' / 'jeton.secret', JETON)
        self.a.audit('essai128_evenement', {'matter': 'DOS-001'})                   # crée la clé du sceau du journal (P6)

    def exporter(self, **extra):
        out = EX.demander(self.a, {'reglages': True, 'phrase_reglages': PHRASE, 'phrase_reglages_confirmation': PHRASE, **extra}, 'cabinet')
        EX.executer(self.a, out['id'])
        return EX._racine(self.a) / (out['id'] + '.zip')

    def vers(self, d, zip_):
        cible = DN.dossier(d) / zip_.name
        shutil.copy(zip_, cible)
        return cible.name


class Export(Base):
    def test_P14_reglages_et_secrets_chiffres_jamais_en_clair(self):
        z = self.exporter()
        with zipfile.ZipFile(z) as arch:
            noms = set(arch.namelist())
            for f in ('reglages/reglages.json', 'reglages/tables.json', 'reglages/secrets.chiffres', 'reglages/LISEZMOI-reglages.txt'):
                self.assertIn(f, noms)
            manifeste = json.loads(arch.read('MANIFEST.json'))
            tout = b''.join(arch.read(n) for n in noms)
            regl = json.loads(arch.read('reglages/reglages.json'))
        self.assertTrue(manifeste['reglages_inclus'])
        self.assertGreaterEqual(manifeste['secrets_chiffres'], 3)                      # réglage à secret, fichier du coffre, clé du sceau
        self.assertNotIn(JETON.encode(), tout)                                         # jamais en clair, nulle part dans l'archive
        self.assertNotIn(PHRASE.encode(), tout)
        self.assertNotIn('api_key', json.dumps(regl['connexion:fictive']))
        self.assertEqual(regl['affichage:theme_fictif'], {'couleur': 'bleu'})
        self.assertFalse(list(EX._racine(self.a).glob('reglages-*.json')))             # paquet temporaire effacé
        self.assertFalse(any(PHRASE in str(r[0]) for r in self.a.db.execute('SELECT args FROM jobs')))   # phrase jamais dans la file

    def test_P14_phrase_trop_courte_ou_differente(self):
        for p, c, code in (('court', 'court', 'phrase_trop_courte'), (PHRASE, PHRASE + 'x', 'phrase_differente')):
            with self.assertRaisesRegex(Stop, code):
                EX.demander(self.a, {'reglages': True, 'phrase_reglages': p, 'phrase_reglages_confirmation': c}, 'cabinet')


class Import(Base):
    def test_P14_aller_retour_vers_une_installation_vide(self):
        z = self.exporter()
        b = self.installation()
        nom = self.vers(b, z)
        a = DN.apercu(b, nom, PHRASE)
        notes = next(t for t in a['tables'] if t['table'] == 'notes')
        self.assertEqual(notes['ajouter'], 1)
        self.assertEqual(a['secrets']['etat'], 'dechiffres')
        self.assertIsNone(b.settings('connexion:fictive', None))                       # l'aperçu n'écrit rien
        rapport = DN.importer(b, 'cabinet', nom, 'fusionner', PHRASE, True, a['empreinte'])
        self.assertTrue((DN.dossier(b) / rapport['copie_de_securite']).is_file())      # copie de sécurité avant toute écriture
        self.assertEqual(b.settings('connexion:fictive', None)['api_key'], JETON)       # réglage complet, secret compris
        self.assertEqual(b.settings('affichage:theme_fictif', None), {'couleur': 'bleu'})
        self.assertEqual(json.loads(b.db.execute("SELECT data FROM notes WHERE key='note-p14'").fetchone()[0])['texte'], 'Note fictive DOS-001')
        self.assertEqual(b.db.execute("SELECT title FROM tasks WHERE id='t-p14'").fetchone()[0], 'Relancer le greffe (fictif)')
        p = Path(b.c['state_dir']) / 'vault' / 'essai128' / 'jeton.secret'
        self.assertEqual(vault567.decrypt(p, p.read_text(encoding='utf-8').strip()), JETON)
        self.assertTrue((Path(b.c['state_dir']) / 'journal-sceau56128.key').is_file())
        self.assertIn('Copie de sécurité', rapport['message'])

    def test_P14_archive_alteree_refusee(self):
        z = self.exporter()
        b = self.installation()
        alteree = DN.dossier(b) / 'alteree.zip'
        with zipfile.ZipFile(z) as src, zipfile.ZipFile(alteree, 'w') as dst:
            for info in src.infolist():
                data = src.read(info.filename)
                if info.filename == 'notes/notes.json':
                    data = data.replace(b'Note fictive', b'Note MODIFIEE')
                dst.writestr(info, data)
        with self.assertRaisesRegex(Stop, 'archive_alteree'):
            DN.apercu(b, 'alteree.zip', PHRASE)
        self.assertIsNone(b.db.execute("SELECT 1 FROM notes WHERE key='note-p14'").fetchone())

    def test_P14_sans_phrase_secrets_a_ressaisir_et_rien_d_ecrase(self):
        z = self.exporter()
        b = self.installation()
        b.setting('connexion:fictive', {'url': 'https://api.example.test', 'api_key': 'jeton-actuel-de-b'})
        nom = self.vers(b, z)
        a = DN.apercu(b, nom, '')
        self.assertEqual(a['secrets']['etat'], 'phrase_absente')
        DN.importer(b, 'cabinet', nom, 'remplacer', '', True, a['empreinte'])
        self.assertEqual(b.settings('connexion:fictive', None)['api_key'], 'jeton-actuel-de-b')   # jamais remplacé par la version sans secret
        self.assertFalse((Path(b.c['state_dir']) / 'vault' / 'essai128' / 'jeton.secret').exists())
        with self.assertRaisesRegex(Stop, 'phrase_incorrecte'):
            DN.apercu(b, nom, 'mauvaise-phrase-du-cabinet')

    def test_P14_fusionner_garde_remplacer_remplace_et_apercu_lie(self):
        z = self.exporter()
        b = self.installation()
        b.db.execute("INSERT INTO tasks(id, matter, title, due, status, created) VALUES('t-p14', 'DOS-001', 'Titre local', '2026-12-31', 'open', '2026-12-21')")
        b.db.commit()
        nom = self.vers(b, z)
        a = DN.apercu(b, nom, PHRASE)
        self.assertEqual(next(t for t in a['tables'] if t['table'] == 'tasks')['remplacer'], 1)
        with self.assertRaisesRegex(Stop, 'confirmation_requise'):
            DN.importer(b, 'cabinet', nom, 'fusionner', PHRASE, False, a['empreinte'])
        with self.assertRaisesRegex(Stop, 'apercu_perime'):
            DN.importer(b, 'cabinet', nom, 'fusionner', PHRASE, True, 'autre')
        DN.importer(b, 'cabinet', nom, 'fusionner', PHRASE, True, a['empreinte'])
        self.assertEqual(b.db.execute("SELECT title FROM tasks WHERE id='t-p14'").fetchone()[0], 'Titre local')
        DN.importer(b, 'cabinet', nom, 'remplacer', PHRASE, True, DN.apercu(b, nom, PHRASE)['empreinte'])
        self.assertEqual(b.db.execute("SELECT title FROM tasks WHERE id='t-p14'").fetchone()[0], 'Relancer le greffe (fictif)')

    def test_P14_routes_reservees_a_l_administrateur_et_ecran(self):
        from agent.standalone_auth import allowed
        for role in ('avocat', 'assistant'):
            self.assertFalse(allowed(role, 'POST', '/api440/' + DN.PREFIXE + 'importer'), role)
        self.assertTrue(allowed('administrateur', 'POST', '/api440/' + DN.PREFIXE + 'importer'))
        from agent import reversibilite5688 as RV
        html = ''.join(RV.sections(self.a, '/p'))
        for attendu in ('Importer des données et réglages', 'name="phrase_reglages"', 'v56128-donnees.js', 'Rien n’est supprimé'):
            self.assertIn(attendu, html)


if __name__ == '__main__':
    unittest.main()

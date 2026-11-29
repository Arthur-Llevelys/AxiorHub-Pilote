"""5.6.113 (RGPD) : « Données d'une personne » (``agent/personnes56113.py``) — accès, rectification, effacement, portabilité.

Services réels : tables réelles du bureau (contacts, parties d'un dossier, notes, conversations et mémoire de l'agent, mémoire juridique,
agenda, réunions, Open WebUI, Ordalie, journal d'audit), fichier de rapport d'analyse, routes ``web440.api`` et ``standalone_auth``.
Aucun réseau. Personne fictive : Jeanne DURAND, 06 12 34 56 78, jeanne.durand@example.test ; autre personne : Paul MARTIN.
"""
import io
import json
from pathlib import Path
import re
import sqlite3
import unittest
import zipfile

from agent import membres5650, personnes56113 as P, standalone_auth, web440
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fx

ORIGINE, JETON, PREFIX = 'https://cabinet.example.test', 'jeton-csrf-fictif', '/agent-courriel'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('martin@example.test', 'avocat')
NOM, TEL, MEL = 'Jeanne DURAND', '06 12 34 56 78', 'jeanne.durand@example.test'


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.addCleanup(membres5650.clear)
        from agent import openwebui_liens56113 as L, ordalie56113, reunions56113
        L.ensure_schema(self.d)
        ordalie56113.ensure_schema(self.d)
        reunions56113.ensure_schema(self.d)
        self.semer()

    def inserer(self, table, **valeurs):
        """Ligne réelle : les colonnes obligatoires sans valeur par défaut reçoivent une valeur neutre."""
        infos = self.d.db.execute('PRAGMA table_info("%s")' % table).fetchall()
        for i in infos:
            if i[3] and i[4] is None and not i[5] and i[1] not in valeurs:
                valeurs[i[1]] = 0 if 'INT' in (i[2] or '').upper() or 'REAL' in (i[2] or '').upper() else 'x'
        cols = list(valeurs)
        self.d.db.execute('INSERT INTO "%s"(%s) VALUES(%s)' % (table, ','.join('"%s"' % c for c in cols), ','.join('?' * len(cols))), [valeurs[c] for c in cols])
        self.d.db.commit()

    def semer(self):
        q = self.inserer
        q('contacts5636', id='c1', name='DURAND', first_name='Jeanne', email=MEL, phone=TEL, address='1 rue Fictive, Paris')
        q('contacts5636', id='c2', name='MARTIN', first_name='Paul', email='paul.martin@example.test')
        q('d51_parties', id='p1', matter='DOS-001', display_name=NOM, kind='personne')
        q('notes56113', auteur='cabinet', dossier='', titre='Appel', texte='Rappeler %s au %s' % (NOM, TEL), cree='2026-11-01', modifie='2026-11-01')
        q('assistant_threads', id='t1', scope='cabinet', title='Question', created='2026-11-01', updated='2026-11-01')
        q('assistant_messages', thread_id='t1', role='user', content='Que sait-on de %s ?' % NOM, status='done', created='2026-11-01', updated='2026-11-01')
        q('conversations', scope='cabinet', question='Courrier pour %s' % NOM, response='Brouillon', sources='[]', created='2026-11-01')
        q('legal_memory_records', id='m1', matter='DOS-001', record_type='fait', title='Témoignage', content='%s a vu la scène' % NOM, status='actif')
        q('agenda5634', id='a1', title='Rendez-vous %s' % NOM, starts='2026-12-01T10:00')
        q('reunions56113', id='r1', owner='cabinet', role='administrateur', titre='Réunion', source='x', etat='fini', compte_rendu='Présente : %s' % NOM,
          created='2026-11-01', updated='2026-11-01')
        q('openwebui_liens_v56113', owner='cabinet', origin='https://ia.example.test', chat_id='conv-fictive-01', matter='', source='manuel', etat='confirme',
          titre='Conversation sur %s' % NOM, updated='2026-11-01', verifie='2026-11-01')
        q('ordalie56113_demandes', owner='cabinet', role='administrateur', genre='question', question='Jurisprudence pour %s' % NOM, envoye='x', etat='fini')
        self.d.audit('contact_modifie', {'nom': NOM})
        rapports = Path(self.f.c['state_dir']) / 'reports'
        rapports.mkdir(exist_ok=True)
        (rapports / 'courriel-1.json').write_text(json.dumps({'from': MEL, 'resume': 'Courriel de %s' % NOM}, ensure_ascii=False), encoding='utf-8')

    def api(self, route, data=None, qui=ADMIN, methode='POST', args=None):
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode,
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, {'origin': ORIGINE, 'csrf': JETON}, PREFIX, 'm56113/personnes/' + route, args or {}, methode)
        if 'json' in out.get('kind', ''):
            out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out

    def compte(self, table, motif=NOM):
        return self.d.db.execute('SELECT count(*) FROM "%s" WHERE CAST(%s AS TEXT) LIKE ?' % (table, '||'.join(
            "coalesce(CAST(\"%s\" AS TEXT),'')" % c[1] for c in self.d.db.execute('PRAGMA table_info("%s")' % table))), ('%' + motif + '%',)).fetchone()[0]


class Recherche(Base):
    def test_trouve_dans_chaque_module(self):
        out = self.api('rechercher', {'termes': NOM + '\n' + TEL + '\n' + MEL})
        self.assertEqual(out['code'], '200', out['body'])
        mods = out['json']['modules']
        for m in ('contacts', 'dossiers', 'notes', 'agent', 'memoire_juridique', 'agenda', 'reunions', 'openwebui', 'ordalie', 'journaux', 'courriels'):
            self.assertIn(m, mods, m)
            self.assertGreater(mods[m]['nombre'], 0, m)
        tables = {x.get('table') for m in mods.values() for x in m['elements']}
        self.assertNotIn('c2', json.dumps(mods))                                 # l'autre personne n'est pas remontée
        self.assertIn('contacts5636', tables)
        self.assertTrue(any(x.get('chemin') == 'reports/courriel-1.json' for x in mods['courriels']['elements']))
        self.assertTrue(all(len(x['extrait']) <= P.EXTRAIT_LONG + 2 for m in mods.values() for x in m['elements']))
        self.assertTrue(out['json']['hors_axiorhub'])

    def test_telephone_sous_d_autres_ecritures(self):
        self.inserer('contacts5636', id='c3', name='X', phone='0612345678')
        out = self.api('rechercher', {'termes': TEL})
        extraits = [x['extrait'] for x in out['json']['modules']['contacts']['elements']]
        self.assertTrue(any('0612345678' in x for x in extraits))

    def test_termes_controles(self):
        self.assertEqual(self.api('rechercher', {'termes': 'ab'})['json']['error'], 'termes_requis')
        self.assertEqual(self.api('rechercher', {'termes': '\n'.join('terme%d' % i for i in range(6))})['json']['error'], 'trop_de_termes')

    def test_pagination_et_borne(self):
        for i in range(25):
            self.inserer('contacts5636', id='n%d' % i, name='DURAND', first_name='Jeanne', email='j%d@example.test' % i)
        out = self.api('rechercher', {'termes': NOM, 'module': 'contacts', 'page': 2})
        c = out['json']['modules']['contacts']
        self.assertEqual((c['page'], c['pages'], len(c['elements'])), (2, 3, P.EXTRAITS))
        ancien = P.PAR_TABLE
        P.PAR_TABLE = 5
        try:
            res = P.rechercher(self.d, [NOM])
            self.assertTrue(res['partiel'])
            with self.assertRaisesRegex(Stop, 'trop_de_resultats'):
                P.apercu(self.d, ADMIN, {'termes': NOM, 'modules': ['contacts'], 'action': 'anonymiser'})
        finally:
            P.PAR_TABLE = ancien

    def test_droits_et_dossier_reserve_journalise(self):
        self.assertEqual(self.api('rechercher', {'termes': NOM}, AVOCAT)['code'], '403')
        for route in ('rechercher', 'exporter', 'apercu', 'executer'):
            self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56113/personnes/' + route), route)
        self.assertFalse(standalone_auth.allowed('assistant', 'GET', '/donnees-personne'))
        membres5650.set_reserve(self.f.c['state_dir'], 'DOS-001', ['durand@example.test'])
        self.addCleanup(membres5650.set_reserve, self.f.c['state_dir'], 'DOS-001', [])
        out = self.api('rechercher', {'termes': NOM})
        reserves = [x for m in out['json']['modules'].values() for x in m['elements'] if x.get('reserve')]
        self.assertTrue(reserves)
        self.assertTrue(all(x['dossier'] == 'DOS-001' for x in reserves))
        acces = self.d.db.execute("SELECT data FROM audit WHERE action='personnes56113_acces_dossier_reserve'").fetchall()
        self.assertEqual(len(acces), 1)
        self.assertNotIn('DURAND', acces[0][0])


class Export(Base):
    def test_export_complet_lisible(self):
        out = self.api('exporter', {'termes': NOM + '\n' + MEL})
        self.assertEqual(out['code'], '200', out['body'])
        dl = self.api('telecharger', qui=ADMIN, methode='GET', args={'id': out['json']['id']})
        self.assertEqual((dl['code'], dl['kind']), ('200', 'application/zip'))
        z = zipfile.ZipFile(io.BytesIO(dl['body']))
        noms = z.namelist()
        manifeste = json.loads(z.read('manifeste.json'))
        for m in ('contacts', 'dossiers', 'notes', 'agent', 'memoire_juridique', 'agenda', 'reunions', 'openwebui', 'ordalie', 'journaux'):
            self.assertIn('modules/%s.json' % m, noms)
            self.assertIn(m, manifeste['modules'])
        contacts = json.loads(z.read('modules/contacts.json'))
        self.assertEqual(contacts[0]['valeurs']['email'], MEL)                  # la ligne entière, lisible
        self.assertIn('fichiers/courriels/reports/courriel-1.json', noms)
        self.assertTrue(manifeste['a_traiter_aussi'])
        self.assertEqual(self.api('telecharger', qui=AVOCAT, methode='GET', args={'id': out['json']['id']})['code'], '403')
        self.assertEqual(self.api('telecharger', methode='GET', args={'id': '../../desk'})['code'], '404')


class EffacementEtAnonymisation(Base):
    def apercu(self, action, modules, **extra):
        out = self.api('apercu', dict({'termes': NOM + '\n' + TEL + '\n' + MEL, 'modules': modules, 'action': action}, **extra))
        self.assertEqual(out['code'], '200', out['body'])
        return out['json']

    def executer(self, j, action, **extra):
        data = {'termes': NOM + '\n' + TEL + '\n' + MEL, 'action': action, 'jeton': j['jeton'], 'confirmation': P.CONFIRMATIONS[action],
                'irreversible': True, 'conservation_lue': True}
        data.update(extra)
        return self.api('executer', data)

    def test_rien_sans_apercu_ni_confirmation(self):
        avant = (self.compte('contacts5636'), self.compte('d51_parties'))
        out = self.api('executer', {'termes': NOM, 'action': 'effacer', 'jeton': 'x', 'confirmation': 'EFFACER', 'irreversible': True})
        self.assertEqual(out['json']['error'], 'apercu_requis')
        j = self.apercu('effacer', ['contacts', 'dossiers'])
        for manque in ({'confirmation': 'oui'}, {'irreversible': False}, {'conservation_lue': False}):
            self.assertEqual(self.executer(j, 'effacer', **manque)['json']['error'], 'confirmation_requise', manque)
        self.inserer('contacts5636', id='c9', name='DURAND', first_name='Jeanne')        # les données ont changé depuis l'aperçu
        self.assertEqual(self.executer(j, 'effacer')['json']['error'], 'plan_modifie')
        self.assertEqual(self.d.db.execute("SELECT count(*) FROM contacts5636 WHERE id IN ('c1','c9')").fetchone()[0], 2)   # rien n'a été modifié
        self.assertEqual(self.d.db.execute("SELECT display_name FROM d51_parties WHERE id='p1'").fetchone()[0], NOM)
        self.assertEqual(self.compte('d51_parties'), avant[1])
        self.assertEqual(self.api('apercu', {'termes': NOM, 'modules': [], 'action': 'effacer'})['json']['error'], 'modules_requis')

    def test_apercu_liste_precisement_puis_effacement(self):
        j = self.apercu('effacer', ['contacts', 'dossiers', 'journaux', 'notes'])
        self.assertEqual(self.compte('contacts5636', MEL), 1)                   # l'aperçu ne modifie rien
        ops = {(o['table'], o['mode']) for p in j['plan'] for o in p['operations']}
        self.assertIn(('contacts5636', 'supprime'), ops)
        self.assertIn(('d51_parties', 'anonymise'), ops)                         # élément d'un dossier : anonymisé par défaut
        self.assertIn(('audit', 'conserve'), ops)                                # journal d'audit : jamais modifié
        self.assertGreater(j['elements_de_dossier'], 0)
        self.assertIn('irréversible', j['avertissement'])
        self.assertIn('obligation de conservation', j['avertissement'])
        out = self.executer(j, 'effacer')
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(self.compte('contacts5636', MEL), 0)
        self.assertEqual(self.compte('contacts5636', 'paul.martin@example.test'), 1)   # l'autre personne intacte
        partie = self.d.db.execute("SELECT display_name FROM d51_parties WHERE id='p1'").fetchone()[0]
        self.assertEqual(partie, j['pseudonyme'])
        self.assertEqual(self.compte('audit'), 1)                                # audit inchangé
        self.assertEqual(self.d.db.execute('PRAGMA foreign_key_check').fetchall(), [])
        self.assertEqual(self.d.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(self.compte('notes56113'), 0)

    def test_effacer_aussi_les_elements_de_dossier_sur_choix_expres(self):
        j = self.apercu('effacer', ['dossiers'], inclure_dossiers=True)
        self.assertIn(('d51_parties', 'supprime'), {(o['table'], o['mode']) for p in j['plan'] for o in p['operations']})
        self.assertEqual(self.executer(j, 'effacer')['code'], '200')
        self.assertIsNone(self.d.db.execute("SELECT 1 FROM d51_parties WHERE id='p1'").fetchone())

    def test_anonymisation_stable_fichiers_et_integrite(self):
        j = self.apercu('anonymiser', ['contacts', 'courriels', 'agent', 'memoire_juridique'])
        pseudo = j['pseudonyme']
        self.assertRegex(pseudo, r'^Personne-[0-9A-F]{6}$')
        self.assertEqual(P.pseudonyme(self.d, [NOM]), pseudo)                    # stable
        self.assertNotEqual(P.pseudonyme(self.d, ['Paul MARTIN']), pseudo)
        self.assertEqual(self.executer(j, 'anonymiser')['code'], '200')
        ligne = self.d.db.execute("SELECT name, first_name, email, phone FROM contacts5636 WHERE id='c1'").fetchone()
        self.assertIn(pseudo, ''.join(str(x) for x in ligne))
        self.assertNotIn(MEL, ''.join(str(x) for x in ligne))
        self.assertNotIn(TEL, ''.join(str(x) for x in ligne))
        rapport = json.loads((Path(self.f.c['state_dir']) / 'reports' / 'courriel-1.json').read_text(encoding='utf-8'))   # JSON encore lisible
        self.assertEqual(rapport['from'], pseudo)
        self.assertEqual(self.compte('assistant_messages'), 0)
        self.assertEqual(self.d.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertFalse(P.chercher(self.d, ADMIN, {'termes': NOM})['modules'].get('contacts'))

    def test_journal_sans_contenu(self):
        self.api('rechercher', {'termes': NOM + '\n' + TEL + '\n' + MEL})
        self.api('exporter', {'termes': NOM})
        j = self.apercu('anonymiser', ['contacts'])
        self.executer(j, 'anonymiser')
        lignes = P.journal(self.d)
        self.assertEqual([l['type'] for l in lignes][::-1], ['recherche', 'export', 'apercu_anonymiser', 'anonymiser'])
        brut = json.dumps(lignes, ensure_ascii=False) + json.dumps([dict(r) for r in self.d.db.execute(
            "SELECT * FROM audit WHERE action LIKE 'personnes56113%'")], ensure_ascii=False, default=str)
        for interdit in ('DURAND', 'Jeanne', '06 12', '0612', 'jeanne.durand', 'Paris'):
            self.assertNotIn(interdit, brut)
        cles = self.d.db.execute("SELECT value FROM settings WHERE key LIKE 'personnes56113:apercu:%'").fetchall()
        self.assertTrue(all('DURAND' not in str(r[0]) for r in cles))


class Page(Base):
    def test_page_et_traductions(self):
        from agent import ecrans5632 as E
        from agent.web567 import actor   # noqa: F401
        config = self.f.base / 'config.json'
        private_json(config, self.f.c)
        env = {'axiorhub.config_path': str(config), 'QUERY_STRING': '', 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'cabinet.example.test',
               'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}
        out = web440.route(env, self.f.c, {'origin': ORIGINE, 'csrf': JETON}, PREFIX, '/donnees-personne', {}, 'GET')
        self.assertEqual(out['status'][:3], '200')
        self.assertIn('data-p113', out['body'])
        self.assertIn('/static/v56113-personnes.js', out['body'])
        self.assertEqual(web440.STATIC.get('/static/v56113-personnes.js'), 'text/javascript')
        html = re.sub(r'<(script|style)\b.*?</\1>', '', P.page_html(self.d, {}, PREFIX, env, {}), flags=re.S)
        textes = {re.sub(r'\s+', ' ', t).strip() for t in re.findall(r'>([^<>]+)<', html)} - {''}
        js = (Path(P.__file__).parent / 'static' / 'v56113-personnes.js').read_text(encoding='utf-8')
        phrases_js = {'Recherche en cours…', 'Préparation de l’export…', 'Choisissez au moins un module.', 'Préparation de l’aperçu…',
                      'Aperçu prêt : rien n’a encore été modifié.', 'Télécharger l’archive', 'Confirmer l’effacement', 'Confirmer l’anonymisation',
                      'Je comprends que cette opération est irréversible.', 'J’ai lu le rappel : l’avocat peut devoir conserver les éléments du dossier.'}
        for p in phrases_js:
            self.assertIn(p.replace('’', '’'), js)
        messages = set(P.MESSAGES.values()) | {b for _a, b in P.HORS_AXIORHUB} | {a for a, _b in P.HORS_AXIORHUB} | set(P.LIBELLES.values())
        for langue in ('en', 'de', 'es'):
            table = E.dictionary(langue)
            manquants = sorted(t for t in textes | phrases_js | messages if t not in table and re.sub(r'\d+', '#', t) not in table)
            self.assertEqual(manquants, [], langue)
        env['HTTP_X_AXIORHUB_ROLE'] = 'avocat'
        self.assertFalse(standalone_auth.allowed('avocat', 'GET', '/donnees-personne'))

    def test_point_d_extension(self):
        from agent import donnees_extensions56113 as X
        html = X.cartes_html(self.d, PREFIX, {'HTTP_X_AXIORHUB_ROLE': 'administrateur'})
        self.assertIn('id="p113-carte"', html)
        self.assertIn('id="s113-sorties"', html)
        self.assertEqual(X.cartes_html(self.d, PREFIX, {'HTTP_X_AXIORHUB_USER': 'x', 'HTTP_X_AXIORHUB_ROLE': 'avocat'}), '')
        self.assertEqual(X.CATEGORIES[0]['id'], 'traces_envois_externes')


if __name__ == '__main__':
    unittest.main()

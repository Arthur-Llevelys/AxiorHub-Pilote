"""5.6.134 (chantier PG) : discussions avec l'IA dans PostgreSQL.

Sans serveur, un faux pilote (``faux_pg134``) refuse ce que PostgreSQL refuserait et coupe la liaison où l'essai le demande. Avec
``AXIORHUB_PG_ESSAI`` (« hote:port:base:utilisateur:mot_de_passe »), les mêmes essais tournent sur un vrai serveur, sauf ceux qui exigent une coupure
choisie (``@faux``). Données fictives ; aucun modèle, aucun réseau."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import threading
import time
import unittest
from unittest.mock import patch
import uuid

from agent import base134 as B, discussions56109 as D, fils134 as F, historique56109 as H, integration, membres5650, migration_fils134 as MF
from agent.common import Stop
from agent.desk import Desk
import faux_pg134 as FP
import test_v56109_historique as t109

DURAND, MARTIN, ADMIN = t109.DURAND, t109.MARTIN, t109.ADMIN
faux = unittest.skipIf(FP.reel(), 'coupure choisie : faux pilote seulement')


def cle():
    return uuid.uuid4().hex


class Base(t109.Base):
    DISCUSSIONS = True

    def setUp(self):
        super().setUp()
        self.s = FP.brancher(self)
        self.d.r134 = None
        if self.DISCUSSIONS:
            FP.choisir(self.d)
        else:
            B.identite(self.d)
            B.noter_choix(self.d, {'moteur': 'sqlite', 'etat': 'actif', 'origine': 'existante'})

    def refus(self, code, f, *a, **k):
        with self.assertRaises(Stop) as r:
            f(*a, **k)
        self.assertEqual(str(r.exception).split(':')[0], code)

    def lignes(self, sql, *p):
        out = [tuple(r) for r in F.fils(self.d).execute(sql, p)]
        self.assertFalse(F.ouverte(self.d))
        return out

    def travaux(self):
        return [r[0] for r in self.d.db.execute("SELECT id FROM jobs WHERE kind='assistant_answer' ORDER BY id")]

    def answer(self, recu, texte='Réponse fictive à relire.', **plus):
        args = json.loads(self.d.db.execute('SELECT args FROM jobs WHERE id=?', (recu['job_id'],)).fetchone()[0])
        with patch('agent.workspace.chat', return_value={'answer': texte, 'sources': []}) as chat, patch('agent.dav.DAV'), patch('agent.model.Model'):
            out = integration.answer_question(self.d, {**args, **plus})
        return out, chat.call_count

    def contenu(self):
        db = F.fils(self.d)
        return MF.empreintes(db)


# ------------------------------------------------------------------------------------------------ réécriture des requêtes
class Traduction(unittest.TestCase):
    def test_requetes_types(self):
        t = F.traduire("SELECT * FROM assistant_messages WHERE thread_id=? AND content LIKE ? ESCAPE '\\' ORDER BY id DESC LIMIT 5")
        self.assertIn('ILIKE %s ESCAPE', t.sql)
        self.assertIn('WHERE cabinet = %s', t.sql)
        self.assertEqual(t.valeurs(('f', '%x%'), 'CAB'), ('CAB', 'f', '%x%'))
        t = F.traduire('INSERT OR IGNORE INTO assistant_thread_owners109(thread_id,cabinet_id,owner_id) VALUES(?,?,?)')
        self.assertTrue(t.sql.endswith('ON CONFLICT DO NOTHING'))
        self.assertEqual(t.valeurs(('f', 'c', 'o'), 'CAB'), ('CAB', 'f', 'c', 'o'))
        t = F.traduire('UPDATE assistant_threads SET updated=? WHERE id=? OR title=?')
        self.assertIn('. cabinet = %s AND ( id = %s OR title = %s )', t.sql)          # « OU » ne fait pas sortir du cabinet
        self.assertEqual(t.valeurs(('u', 'i', 't'), 'CAB'), ('u', 'CAB', 'i', 't'))
        self.assertTrue(F.traduire('DELETE FROM assistant_messages').sql.endswith('. cabinet = %s'))
        self.assertTrue(F.traduire('INSERT INTO assistant_messages(thread_id) VALUES(?)').numero)

    def test_tournures_inconnues_refusees(self):
        for sql in ('SELECT * FROM jobs', 'SELECT * FROM assistant_messages WHERE role="user"', 'SELECT IFNULL(title,1) FROM assistant_threads',
                    'SELECT 1 FROM assistant_threads t JOIN jobs j ON j.id=t.id', 'REPLACE INTO assistant_threads(id) VALUES(?)',
                    'SELECT * FROM assistant_threads, assistant_messages', 'UPDATE settings SET value=?', 'DROP TABLE assistant_threads',
                    'INSERT INTO assistant_threads(id) VALUES(?),(?)', "SELECT * FROM assistant_threads WHERE id IN (SELECT thread_id FROM jobs)",
                    'SELECT * FROM assistant_threads WHERE created>datetime("now")'):
            with self.assertRaises(sqlite3.ProgrammingError, msg=sql):
                F.traduire(sql)
        with self.assertRaises(sqlite3.ProgrammingError):
            F.traduire('SELECT * FROM assistant_threads WHERE id=?').valeurs((), 'CAB')

    @faux
    def test_le_faux_pilote_refuse_comme_postgresql(self):
        for sql, v in (('INSERT OR IGNORE INTO dis134_fil(id) VALUES(%s)', ('a',)), ('SELECT * FROM dis134_message WHERE role="user"', ()),
                       ('SELECT * FROM dis134_fil WHERE id=?', ()), ('SELECT id FROM dis134_fil WHERE matter=%s', (3,)), ("SELECT datetime('now')", ()),
                       ('SELECT thread_id, role, COUNT(*) AS n FROM dis134_message GROUP BY thread_id', ()), ('SELECT * FROM dis134_preference WHERE pinned AND hidden=0', ()),
                       ('INSERT INTO dis134_brouillon(cabinet,revision) VALUES(%s,1) ON CONFLICT(cabinet) DO UPDATE SET revision=revision+1', ('c',)),
                       ("SELECT * FROM dis134_message WHERE content LIKE 'a%%'", ()), ("SELECT * FROM dis134_message WHERE job_id=''", ())):
            with self.assertRaises(Exception, msg=sql) as r:
                FP.controler(sql, v)
            self.assertTrue(type(r.exception).__module__.startswith('psycopg'), sql)


# ------------------------------------------------------------------------------------------------ connexion
class Connexion(Base):
    def test_se_conduit_comme_la_base_integree(self):
        db = F.fils(self.d)
        self.assertIsNot(db, self.d.db)
        self.assertIs(db, F.fils(self.d))                                              # une liaison gardée par fil d'exécution
        db.execute("INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES('a','s','','','Titre 100 % « é »','1','1')")
        self.assertTrue(db.in_transaction)
        self.assertTrue(F.ouverte(self.d))
        cur = db.execute("INSERT INTO assistant_messages(thread_id,role,content,created) VALUES('a','user',?,'1')", ('un\0 deux',))
        self.assertIsInstance(cur.lastrowid, int)
        F.valider(self.d)
        self.assertFalse(db.in_transaction)
        r = db.execute('SELECT id, thread_id, content FROM assistant_messages WHERE id=?', (cur.lastrowid,)).fetchone()
        self.assertEqual((r[0], r['thread_id'], r['content'], r.keys(), len(r)), (cur.lastrowid, 'a', 'un deux', ['id', 'thread_id', 'content'], 3))
        self.assertEqual(dict(r)['content'], 'un deux')
        self.assertIsNone(db.execute("SELECT * FROM assistant_threads WHERE id='z'").fetchone())
        self.assertEqual(db.execute("UPDATE assistant_messages SET status='x' WHERE thread_id='a'").rowcount, 1)
        db.rollback()
        self.assertEqual(db.execute("SELECT COUNT(*) FROM assistant_messages WHERE status='x'").fetchone()[0], 0)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO assistant_threads(id) VALUES('a')")
        self.assertFalse(db.in_transaction)
        self.assertEqual(db.execute("INSERT OR IGNORE INTO assistant_threads(id) VALUES('a')").rowcount, 0)
        db.commit()

    def test_erreur_au_milieu_jamais_validee(self):
        db = F.fils(self.d)
        db.execute('BEGIN IMMEDIATE')
        db.execute("INSERT INTO assistant_threads(id) VALUES('b')")
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO assistant_threads(id) VALUES('b')")
        with self.assertRaises(RuntimeError):
            db.commit()
        self.assertFalse(db.in_transaction)
        self.assertEqual(self.lignes("SELECT id FROM assistant_threads WHERE id='b'"), [])

    def test_deux_cabinets_sur_le_meme_serveur(self):
        import tempfile
        t = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(t.cleanup)
        autre = Desk({**self.f.c, 'state_dir': t.name})
        self.addCleanup(autre.db.close)
        FP.choisir(autre)
        self.assertNotEqual(B.identite(autre), B.identite(self.d))
        for d, titre in ((self.d, 'à moi'), (autre, 'à eux')):
            f = F.fils(d)
            f.execute("INSERT INTO assistant_threads(id,title,updated) VALUES('meme',?,'1')", (titre,))
            f.commit()
        f = F.fils(autre)
        self.assertEqual([r['title'] for r in f.execute("SELECT title FROM assistant_threads WHERE id='meme' OR 1=1")], ['à eux'])
        f.execute('DELETE FROM assistant_threads')
        f.commit()
        self.assertEqual(self.lignes('SELECT title FROM assistant_threads'), [('à moi',)])

    def test_un_seul_ecrivain_deux_fils_d_execution(self):
        db = F.fils(self.d)
        db.execute("INSERT INTO assistant_threads(id,title) VALUES('compte','0')")
        db.commit()
        erreurs = []

        def ajouter():
            d = Desk(self.f.c)
            try:
                for _ in range(5):
                    f = F.fils(d)
                    f.execute('BEGIN IMMEDIATE')
                    n = int(f.execute("SELECT title FROM assistant_threads WHERE id='compte'").fetchone()[0])
                    f.execute("UPDATE assistant_threads SET title=? WHERE id='compte'", (str(n + 1),))
                    f.commit()
            except Exception as ex:   # noqa: BLE001
                erreurs.append(repr(ex))
            finally:
                F.fermer()
                d.db.close()
        fils = [threading.Thread(target=ajouter) for _ in range(3)]
        for f in fils:
            f.start()
        for f in fils:
            f.join(60)
        self.assertEqual(erreurs, [])
        self.assertEqual(self.lignes("SELECT title FROM assistant_threads WHERE id='compte'"), [('15',)])

    @faux
    def test_liaison_morte_lecture_reprise_ecriture_jamais_rejouee(self):
        db = F.fils(self.d)
        db.execute('SELECT 1 FROM assistant_threads').fetchone()
        self.s.couper(r'^SELECT 2 ')
        self.assertIsNone(db.execute('SELECT 2 FROM assistant_threads').fetchone())     # refaite une fois, sur une liaison neuve
        self.s.couper('^INSERT INTO dis134_fil', 'apres')
        self.refus('fils134_indisponible', db.execute, "INSERT INTO assistant_threads(id) VALUES('x')")
        self.assertFalse(db.in_transaction)
        self.assertEqual(self.lignes('SELECT id FROM assistant_threads'), [])
        self.s.couper('^BEGIN')                                                         # rien n'était écrit : une liaison neuve suffit
        db.execute("INSERT INTO assistant_threads(id) VALUES('y')")
        db.commit()
        self.assertEqual(self.lignes('SELECT id FROM assistant_threads'), [('y',)])

    @faux
    def test_coupure_pendant_la_validation(self):
        db = F.fils(self.d)
        db.execute("INSERT INTO assistant_threads(id) VALUES('validee')")
        self.s.couper('^COMMIT', 'apres')
        db.commit()                                                                     # PostgreSQL dit qu'elle a eu lieu
        db.execute("INSERT INTO assistant_threads(id) VALUES('perdue')")
        self.s.couper('^COMMIT', 'avant')
        self.refus('fils134_indisponible', db.commit)                                   # et ici qu'elle n'a pas eu lieu
        self.assertEqual(self.lignes('SELECT id FROM assistant_threads'), [('validee',)])
        db.execute("INSERT INTO assistant_threads(id) VALUES('inconnue')")
        self.s.couper('^COMMIT', 'apres', panne=True)
        with patch('agent.fils134.time.sleep'):
            self.refus('fils134_incertain', db.commit)                                  # plus de réponse : on ne devine pas

    @faux
    def test_injoignable_jamais_de_repli_silencieux(self):
        F.fils(self.d).execute('SELECT 1 FROM assistant_threads')
        self.s.panne = True
        self.refus('fils134_indisponible', self.demander, DURAND)
        ouvertes = self.s.ouvertes
        self.refus('fils134_indisponible', self.demander, DURAND)
        self.assertEqual(self.s.ouvertes, ouvertes)                                     # serveur muet : pas rappelé à chaque page
        self.assertEqual(self.travaux(), [])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_messages').fetchone()[0], 0)
        self.s.panne = False
        F.oublier_panne(self.d)
        self.assertTrue(self.demander(DURAND)['job_id'])


# ------------------------------------------------------------------------------------------------ une question, son travail, sa réponse
class Echange(Base):
    def test_question_travail_reponse(self):
        r = self.demander(DURAND)
        self.assertEqual(self.lignes('SELECT status, job_id FROM assistant_messages'), [('queued', r['job_id'])])
        out, _ = self.answer(r)
        self.assertEqual(out['status'], 'done')
        self.assertEqual(self.lignes('SELECT role, status, job_id FROM assistant_messages ORDER BY id'), [('user', 'done', r['job_id']), ('assistant', 'done', r['job_id'])])
        self.answer(r)
        self.assertEqual(self.lignes('SELECT COUNT(*) FROM assistant_messages'), [(2,)])
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_messages').fetchone()[0], 0)      # rien dans la base intégrée
        with self.requete(DURAND):
            self.assertEqual([m['role'] for m in integration.thread_messages(self.d, r['thread_id'])], ['user', 'assistant'])

    @faux
    def test_coupure_avant_la_question_rien_ne_part(self):
        self.lignes('SELECT id FROM assistant_threads')                                 # liaison déjà ouverte
        self.s.couper('^COMMIT', 'avant')
        self.refus('fils134_indisponible', self.demander, DURAND)
        self.assertEqual((self.lignes('SELECT id FROM assistant_threads'), self.travaux()), ([], []))
        self.assertFalse(F.ouverte(self.d))

    def test_coupure_entre_la_question_et_le_travail(self):
        with patch.object(F, 'lancer', side_effect=KeyboardInterrupt), patch.object(F.Fils, 'execute', autospec=True, side_effect=_arret_net(F.Fils.execute)):
            with self.assertRaises(KeyboardInterrupt):
                self.demander(DURAND)
        self.assertEqual(self.travaux(), [])
        self.assertEqual(self.lignes('SELECT status, job_id FROM assistant_messages'), [('queued', None)])
        self.assertEqual(F.reparer(self.d), 0)                                          # trop récente : peut-être encore en cours d'enregistrement
        self.assertEqual((F.reparer(self.d, 0), F.reparer(self.d, 0)), (1, 0))          # une seule fois
        travail, = self.travaux()
        self.assertEqual(self.lignes('SELECT job_id FROM assistant_messages'), [(travail,)])
        self.answer({'job_id': travail})
        self.assertEqual(self.lignes("SELECT COUNT(*) FROM assistant_messages WHERE role='assistant'"), [(1,)])

    def test_travail_refuse_la_question_est_retiree(self):
        with patch.object(Desk, 'enqueue', side_effect=Stop('file_pleine')):
            self.refus('file_pleine', self.demander, DURAND)
        self.assertEqual((self.lignes('SELECT id FROM assistant_messages'), self.lignes('SELECT id FROM assistant_threads'),
                          self.lignes('SELECT thread_id FROM assistant_thread_owners109')), ([], [], []))
        r = self.demander(DURAND)
        with patch.object(Desk, 'enqueue', side_effect=Stop('file_pleine')):
            self.refus('file_pleine', self.demander, DURAND, 'Suite', 'DOS-001', r['thread_id'])
        self.assertEqual(self.lignes('SELECT COUNT(*) FROM assistant_messages'), [(1,)])                      # le fil existant reste

    @faux
    def test_coupure_entre_le_travail_et_le_lien(self):
        self.s.couper(r'SET job_id=%s', 'avant')
        r = self.demander(DURAND)                                                       # la question et son travail existent : rien à redire à l'écran
        self.assertEqual(self.lignes('SELECT job_id FROM assistant_messages'), [(None,)])
        self.assertEqual(F.travail_lie(self.d, r['message_id'], None), r['job_id'])
        self.assertEqual((F.reparer(self.d, 0), self.travaux()), (1, [r['job_id']]))    # relié, pas relancé
        self.assertEqual(self.lignes('SELECT job_id FROM assistant_messages'), [(r['job_id'],)])

    @faux
    def test_reponse_sans_lien_porte_quand_meme_son_travail(self):
        self.s.couper(r'SET job_id=%s', 'avant')
        r = self.demander(DURAND)
        self.answer(r)
        self.assertEqual(self.lignes('SELECT role, job_id FROM assistant_messages ORDER BY id'), [('user', r['job_id']), ('assistant', r['job_id'])])

    def test_deux_reparations_ensemble_un_seul_travail(self):
        with patch.object(F, 'lancer', side_effect=KeyboardInterrupt), patch.object(F.Fils, 'execute', autospec=True, side_effect=_arret_net(F.Fils.execute)):
            with self.assertRaises(KeyboardInterrupt):
                self.demander(DURAND)
        erreurs = []

        def reparer():
            d = Desk(self.f.c)
            try:
                F.reparer(d, 0)
            except Exception as ex:   # noqa: BLE001
                erreurs.append(repr(ex))
            finally:
                F.fermer()
                d.db.close()
        fils = [threading.Thread(target=reparer) for _ in range(3)]
        for f in fils:
            f.start()
        for f in fils:
            f.join(60)
        self.assertEqual((erreurs, len(self.travaux())), ([], 1))

    @faux
    def test_reponse_coupee_puis_refaite_jamais_double(self):
        r = self.demander(DURAND)
        self.s.couper(r'INSERT INTO dis134_message', 'apres')
        self.refus('fils134_indisponible', self.answer, r)
        self.assertEqual(self.lignes("SELECT COUNT(*) FROM assistant_messages WHERE role='assistant'"), [(0,)])
        self.answer(r)
        self.s.couper(r'^SELECT', 'avant')
        self.answer(r)
        self.assertEqual(self.lignes("SELECT COUNT(*) FROM assistant_messages WHERE role='assistant'"), [(1,)])

    def test_reponse_deja_ecrite_retrouvee(self):
        r = self.demander(DURAND)
        self.answer(r)
        F.fils(self.d).execute("UPDATE assistant_messages SET status='running' WHERE id=?", (r['message_id'],))   # arrêt brutal, travail refait
        F.valider(self.d)
        self.answer(r, 'Autre rédaction.')
        self.assertEqual(self.lignes("SELECT content FROM assistant_messages WHERE role='assistant'"), [('Réponse fictive à relire.',)])

    @faux
    def test_travail_en_attente_pendant_la_panne(self):
        r = self.demander(DURAND)
        self.s.panne = True
        with patch('agent.workspace.chat', return_value={'answer': 'Réponse.', 'sources': []}), patch('agent.dav.DAV'), patch('agent.model.Model'):
            self.d.work_once(only=['assistant_answer'])
        t = self.d.db.execute('SELECT status, attempts, blocked_by, not_before FROM jobs WHERE id=?', (r['job_id'],)).fetchone()
        self.assertEqual((t['status'], t['attempts'], t['blocked_by']), ('pending', 0, 'fils134_indisponible'))
        self.s.panne = False
        F.oublier_panne(self.d)
        self.d.db.execute("UPDATE jobs SET not_before='' WHERE id=?", (r['job_id'],))
        self.d.db.commit()
        with patch('agent.workspace.chat', return_value={'answer': 'Réponse.', 'sources': []}), patch('agent.dav.DAV'), patch('agent.model.Model'):
            self.d.work_once(only=['assistant_answer'])
        self.assertEqual(self.lignes("SELECT status FROM assistant_messages ORDER BY id"), [('done',), ('done',)])

    def test_supervision_ne_reveille_rien_sans_postgresql(self):
        self.assertIsNotNone(F.superviser(self.f.c))
        self.d.setting(F.FILS, {'moteur': 'sqlite'})
        self.assertIsNone(F.superviser(self.f.c))


def _arret_net(vrai):
    """La machine s'éteint : même le retrait de la question n'a pas lieu."""
    def execute(self, sql, params=()):
        if sql.startswith('DELETE'):
            raise Stop('fils134_indisponible')
        return vrai(self, sql, params)
    return execute


# ------------------------------------------------------------------------------------------------ droits, recherche
class Droits(Base):
    def test_droits_et_dossiers_reserves_avant_toute_limite(self):
        a = self.demander(DURAND, 'Clause pénale ZORVAL', 'DOS-001')
        b = self.demander(DURAND, 'Clause pénale réservée', 'DOS-002')
        self.demander(MARTIN, 'Clause pénale de MARTIN', 'DOS-001')
        with self.requete(DURAND):
            self.assertEqual({x['id'] for x in H.recherche(self.d, DURAND, 'clause')['items']}, {a['thread_id'], b['thread_id']})
        with self.requete(MARTIN):
            self.refus('introuvable', H.messages, self.d, MARTIN, a['thread_id'])
            self.refus('conversation_absente', integration.thread_messages, self.d, a['thread_id'])
        chemin = Path(self.state) / 'membres5650.json'
        reserve = {**membres5650.load(self.state), 'reserves': {'DOS-002': [MARTIN[0]]}}
        with patch('agent.membres5650.load', return_value=reserve), self.requete(DURAND):
            trouves = H.recherche(self.d, DURAND, 'clause', 1)['items']                 # la plus récente est réservée : elle ne mange pas la seule place
            self.assertEqual([x['id'] for x in trouves], [a['thread_id']])
            self.assertEqual([x['id'] for x in H.fils(self.d, DURAND, limite=1)['items']], [a['thread_id']])
        self.assertFalse(chemin.is_file() and 'DOS-002' in chemin.read_text(encoding='utf-8'))

    def test_partager_corbeille_restaurer_purger(self):
        r = self.demander(DURAND)
        self.answer(r)
        tid = r['thread_id']
        self.d.db.execute("UPDATE jobs SET status='done'")
        self.d.db.commit()
        with self.requete(DURAND):
            rev = H.messages(self.d, DURAND, tid)['thread']['revision']
            D.supprimer(self.d, DURAND, tid, rev, 'supprimer_pour_tous', cle())
            self.assertEqual(H.fils(self.d, DURAND)['items'], [])
            c, = D.corbeille(self.d, DURAND)['items']
            D.restaurer(self.d, DURAND, tid, c['revision'], cle())
            rev = H.messages(self.d, DURAND, tid)['thread']['revision']
            D.supprimer(self.d, DURAND, tid, rev, 'supprimer_pour_tous', cle())
        self.d.db.execute("INSERT INTO assistant_threads(id,title) VALUES(?,'ancienne copie')", (tid,))
        self.d.db.commit()
        from datetime import datetime, timedelta, timezone
        D.purger_corbeille(self.d, datetime.now(timezone.utc) + timedelta(days=400))
        self.assertEqual((self.lignes('SELECT id FROM assistant_threads'), self.lignes('SELECT id FROM assistant_messages')), ([], []))
        self.assertEqual(self.d.db.execute('SELECT COUNT(*) FROM assistant_threads').fetchone()[0], 0)       # l'effacement demandé vaut aussi pour l'ancienne copie

    def test_une_commande_un_effet(self):
        k = cle()
        with self.requete(DURAND):
            a = D.creer(self.d, DURAND, 'Ma discussion', 'DOS-001', k)
            b = D.creer(self.d, DURAND, 'Ma discussion', 'DOS-001', k)
            self.refus('cle_reutilisee', D.creer, self.d, DURAND, 'Autre', 'DOS-001', k)
        self.assertTrue(b['rejoue'] and not a.get('rejoue'))
        self.assertEqual(self.lignes('SELECT COUNT(*) FROM assistant_threads'), [(1,)])


class Recherche(Base):
    TEXTES = ('Clause résolutoire du bail', 'préavis de six mois', 'L’article L.145-41 et la clause', 'remise de 10 % sur le loyer', 'CLAUSE pénale', 'a_b sous-ligné',
              'indemnité d’éviction : 12 500 €', 'rien à voir', 'inclausable', "l'assureur \\ garant")

    def semer(self, db):
        for i, texte in enumerate(self.TEXTES):
            tid, quand = '%032x' % (i + 1), '2026-0%d-01T00:00:00+00:00' % (i % 9 + 1)
            db.execute("INSERT INTO assistant_threads(id,scope,matter,mail_key,title,created,updated) VALUES(?,'cabinet','','',?,?,?)", (tid, 'Fil %d' % i, quand, quand))
            db.execute("INSERT INTO assistant_messages(thread_id,role,content,status,sources,created,updated) VALUES(?,'user',?,'done','[]',?,?)", (tid, texte, quand, quand))
            db.execute("INSERT INTO assistant_thread_owners109(thread_id,cabinet_id,owner_id,revision) VALUES(?,'cabinet',?,1)", (tid, DURAND[0]))
        db.commit()

    def test_meme_resultat_dans_les_deux_bases(self):
        self.semer(F.fils(self.d))
        self.semer(self.d.db)
        for q in ('clause', 'CLAUSE', 'lause', 'clause pénale', 'L.145-41', '10 %', 'a_b', '%', '\\', "l'assureur", 'préavis', 'six mois', '12 500', 'Fil 3', 'zzz', '€', "x' | 'y", 'bail'):
            for limite in (1, 2, 30):
                with self.requete(DURAND):
                    pg = H.recherche(self.d, DURAND, q, limite)['items']
                    with patch.object(F, 'reglage', return_value=None):
                        integree = H.recherche(self.d, DURAND, q, limite)['items']
                self.assertEqual([(x['id'], x['extrait']) for x in pg], [(x['id'], x['extrait']) for x in integree], (q, limite))

    def test_export_d_une_discussion(self):
        r = self.demander(DURAND)
        self.answer(r)
        with self.requete(DURAND):
            self.assertIn('Réponse fictive à relire.', str(H.exporter(self.d, DURAND, r['thread_id'])))


@unittest.skipUnless(FP.reel(), 'aucun serveur PostgreSQL d’essai (AXIORHUB_PG_ESSAI)')
class VraiServeur(Base):
    """Ce que le faux pilote ne peut pas prouver."""

    def test_liaison_coupee_par_le_serveur(self):
        db = F.fils(self.d)
        db.execute("INSERT INTO assistant_threads(id) VALUES('avant')")
        db.commit()

        def tuer():
            pid = db.pg_sql('SELECT pg_backend_pid() AS p').fetchone()[0]
            with closing(F.ouvrir(self.d)) as autre:
                autre.pg_sql('SELECT pg_terminate_backend(%s) AS v', pid)
            time.sleep(.3)
        tuer()
        self.assertEqual(self.lignes('SELECT id FROM assistant_threads'), [('avant',)])
        db.execute("INSERT INTO assistant_threads(id) VALUES('perdu')")
        tuer()
        self.refus('fils134_indisponible', db.commit)
        self.assertEqual(self.lignes('SELECT id FROM assistant_threads'), [('avant',)])

    def test_la_recherche_passe_par_l_index(self):
        db = F.fils(self.d)
        for i in range(3000):
            db.execute("INSERT INTO assistant_messages(thread_id,role,content) VALUES('f','user',?)", ('mot%d commun' % i,))
        db.commit()
        db.pg_sql('ANALYZE dis134_message')
        plan = ' '.join(r[0] for r in db.pg_sql("EXPLAIN SELECT thread_id FROM dis134_message WHERE cabinet=%s AND mots @@ to_tsquery('simple',%s)", db.cabinet, "'mot2999':*"))
        self.assertIn('dis134_message_mots', plan)

    def test_version_du_serveur(self):
        self.assertGreaterEqual(int(F.fils(self.d).pg_sql("SELECT current_setting('server_version_num') AS v").fetchone()[0]), 140000)


if __name__ == '__main__':
    unittest.main()

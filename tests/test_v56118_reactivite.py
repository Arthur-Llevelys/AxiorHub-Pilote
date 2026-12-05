"""5.6.118 (lot L3, U03) : ouverture d'Aujourd'hui et de Courriels sans attente évitable (mesures : ``scripts/mesure_ouverture56118.py``).

- connexion de lecture partagée par l'affichage d'une page (``affichage5696.lecture_partagee``) : mêmes données qu'une connexion neuve,
  aucune écriture possible, fermée avec la requête, jamais hors d'une requête d'affichage ;
- configuration chargée pendant une page avec une seule connexion (au lieu de trois), même résultat ;
- sonde d'Ollama des points de santé (en-tête d'Aujourd'hui) : dernière réponse connue, nouvel essai en arrière-plan, aucune attente ;
  sonde à l'instant hors de l'affichage, comme avant ;
- contexte TLS créé une fois par processus ;
- fichier statique servi sans ouvrir le bureau pour l'origine Open WebUI du cadre ; page : origine toujours lue ;
- sessions IMAP de lecture reprises (liste, dossiers) : une seule connexion pour deux lectures, mêmes résultats, aucune reprise après un
  changement de réglage, session coupée remplacée sans erreur, session fermée après une erreur métier, double d'essai jamais gardé ;
- préchauffage des modules des pages : tous les modules existent.
Exécuter avec PYTHONPATH=<racine AxiorHub>:<racine AxiorHub>/tests.
"""
import imaplib
import json
import socket
import sqlite3
import time
import unittest
from unittest.mock import patch

from agent import affichage5696, boite5625, boite56106, imap_lecture56118, mailbox, reliability393
from agent.common import HTTP, private_json, set_request_mode
from agent.desk import Desk
import test_agent as fixtures
import test_v56106_liste as liste


class Requete:
    """Affichage mesuré d'une page (GET), comme ``web.App._serve5656`` : ``demarrer`` puis mode lecture, ``terminer`` à la fin."""

    def __enter__(self):
        affichage5696.demarrer()
        set_request_mode('read')
        return self

    def __exit__(self, *_exc):
        affichage5696.terminer()
        set_request_mode('')
        return False


class LecturePartagee(unittest.TestCase):
    def setUp(self):
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.desk.setting('essai56118:cle', {'valeur': 1})
        self.db = self.f.state_dir / 'desk.sqlite3'

    def test_une_connexion_par_requete_meme_donnees_lecture_seule(self):
        vraies = sqlite3.connect
        ouvertes = []

        def compter(*a, **k):
            con = vraies(*a, **k)
            ouvertes.append(con)
            return con
        with Requete(), patch('sqlite3.connect', side_effect=compter):
            a = affichage5696.lecture_partagee(self.db)
            b = affichage5696.lecture_partagee(str(self.db))
            self.assertIsNotNone(a)
            self.assertEqual(len(ouvertes), 1)                                 # deux lectures, une seule connexion (schéma analysé une fois)
            self.assertEqual(json.loads(a.execute('SELECT value FROM settings WHERE key=?', ('essai56118:cle',)).fetchone()[0]), {'valeur': 1})
            self.desk.setting('essai56118:cle', {'valeur': 2})                 # écrit et validé par une autre connexion pendant la page
            self.assertEqual(json.loads(b.execute('SELECT value FROM settings WHERE key=?', ('essai56118:cle',)).fetchone()[0]), {'valeur': 2})
            with self.assertRaises(sqlite3.OperationalError):
                a.execute("UPDATE settings SET value='x' WHERE key='essai56118:cle'")
            a.row_factory = sqlite3.Row                                        # propre à cet appelant
            self.assertIsInstance(a.execute('SELECT 1 AS un').fetchone(), sqlite3.Row)
            self.assertIsInstance(b.execute('SELECT 1').fetchone(), tuple)
            a.close()                                                         # sans effet : la connexion appartient à la requête
            self.assertEqual(b.execute('SELECT 1').fetchone()[0], 1)
        with self.assertRaises(sqlite3.ProgrammingError):                     # fermée avec la requête
            ouvertes[0].execute('SELECT 1')
        self.assertEqual(json.loads(self.desk.db.execute("SELECT value FROM settings WHERE key='essai56118:cle'").fetchone()[0]), {'valeur': 2})

    def test_jamais_hors_affichage(self):
        self.assertIsNone(affichage5696.lecture_partagee(self.db))            # hors requête (travailleur, essai)
        affichage5696.demarrer()
        set_request_mode('write')
        try:
            self.assertIsNone(affichage5696.lecture_partagee(self.db))        # action (POST)
        finally:
            affichage5696.terminer()
            set_request_mode('')
        with Requete():
            self.assertIsNone(affichage5696.lecture_partagee(self.f.state_dir / 'absente.sqlite3'))

    def test_configuration_une_connexion_meme_resultat(self):
        from agent.common import load_config
        self.desk.setting('ai:provider:essai', {'type': 'ollama', 'url': 'http://127.0.0.1:11434'})
        self.desk.setting('lawve:item:essai', {'id': 'essai'})
        chemin = self.f.base / 'config-essai.json'
        cfg = dict(self.f.c)
        cfg['mail'] = dict(cfg['mail'], enabled=False)
        private_json(chemin, cfg)
        hors = load_config(str(chemin))
        vraies = sqlite3.connect
        ouvertes = []
        with Requete(), patch('sqlite3.connect', side_effect=lambda *a, **k: ouvertes.append(1) or vraies(*a, **k)):
            pendant = load_config(str(chemin))
        self.assertEqual(len(ouvertes), 1)                                     # au lieu de trois (IA, extensions, identités)
        for cle in ('ai_providers', 'model_routing', 'lawve_extensions'):
            self.assertEqual(pendant.get(cle), hors.get(cle))
        self.assertEqual(pendant['mail'].get('identites_confirmees'), hors['mail'].get('identites_confirmees'))
        self.assertIn('essai', pendant['ai_providers'])
        self.assertIn('essai', pendant['lawve_extensions'])

    def test_reglages_du_gabarit_par_la_connexion_partagee(self):
        from agent.shell501 import _Desk53
        lecteur = _Desk53(self.f.c)
        self.assertEqual(lecteur.settings('essai56118:cle'), {'valeur': 1})
        vraies = sqlite3.connect
        ouvertes = []
        with Requete(), patch('sqlite3.connect', side_effect=lambda *a, **k: ouvertes.append(1) or vraies(*a, **k)):
            for _ in range(5):
                self.assertEqual(lecteur.settings('essai56118:cle'), {'valeur': 1})
            self.assertEqual(lecteur.settings('absente', 'defaut'), 'defaut')
        self.assertEqual(len(ouvertes), 1)


class SondeOllama(unittest.TestCase):
    def setUp(self):
        reliability393._SONDES_OLLAMA.clear()
        self.addCleanup(reliability393._SONDES_OLLAMA.clear)
        with socket.socket() as s:
            s.bind(('127.0.0.1', 0))
            self.url = 'http://127.0.0.1:%d' % s.getsockname()[1]          # port fermé : Ollama arrêté

        class D:
            c = {'ollama': {'url': self.url}}
        self.desk = D()

    def attendre_sonde(self):
        fin = time.monotonic() + 15
        while time.monotonic() < fin and (reliability393._SONDES_OLLAMA.get(self.url) or {}).get('en_cours', True):
            time.sleep(0.05)

    def test_affichage_sans_attente_puis_derniere_reponse(self):
        with patch('agent.politique5682.local_required', return_value=True):
            debut = time.perf_counter()
            with affichage5696.sans_attente_reseau():
                self.assertIsNone(reliability393._ollama_answers(self.desk))  # aucune réponse connue : « vérification en cours »
            self.assertLess(time.perf_counter() - debut, 0.5)                 # le refus de connexion (≈2 s sous Windows) n'est pas attendu
            self.attendre_sonde()
            with affichage5696.sans_attente_reseau():
                self.assertIs(reliability393._ollama_answers(self.desk), False)   # réponse de la sonde d'arrière-plan
            self.assertFalse(reliability393._SONDES_OLLAMA[self.url]['en_cours'])

    def test_hors_affichage_sonde_a_l_instant(self):
        appels = []

        class Faux:
            def __init__(self, url, **k):
                appels.append(url)

            def json(self, *a):
                return {'models': []}
        with patch('agent.politique5682.local_required', return_value=True), patch('agent.reliability393.HTTP', Faux):
            self.assertIs(reliability393._ollama_answers(self.desk), True)
            self.assertIs(reliability393._ollama_answers(self.desk), True)
        self.assertEqual(appels, [self.url, self.url])                        # diagnostic, Paramètres : chaque appel interroge Ollama

    def test_service_health_poste_premiere_sonde_en_cours(self):
        with patch('agent.reliability393._ollama_answers', return_value=None), patch('agent.diagnostic5634.poste_services', return_value=[]), \
                patch('agent.reliability393._store_check', side_effect=lambda d, k, c, st, su, ev=None: {'status': st, 'summary': su}):
            r = reliability393.service_health(object(), mode='windows')
        ligne = [x for x in r['services'] if x['unit'] == 'ollama'][0]
        self.assertEqual(ligne['state'], 'vérification en cours')
        self.assertEqual(r['status'], 'verified')                              # pas de fausse alerte au premier affichage


class Divers(unittest.TestCase):
    def test_contexte_tls_partage(self):
        a, b = HTTP('https://cloud.example.test'), HTTP('http://127.0.0.1:9')
        contextes = [h._context for o in (a, b) for h in o.opener.handlers if hasattr(h, '_context')]
        self.assertEqual(len(contextes), 2)
        self.assertIs(contextes[0], contextes[1])
        self.assertTrue(contextes[0].check_hostname)                          # vérification du certificat et du nom inchangée

    def test_prechauffage_modules_existants(self):
        import importlib
        from agent import web
        for nom in web.PRECHAUFFAGE:
            self.assertIsNotNone(importlib.util.find_spec('agent.' + nom), nom)
        self.assertGreaterEqual(web.prechauffer(), 0.0)


class Statique(liste.Base):
    def test_fichier_statique_sans_bureau_meme_csp_que_les_pages(self):
        self.desk.setting('workstation:url:openwebui', 'https://ia.example.test/')
        vraie = Desk._open
        ouvertures = []
        with patch('agent.desk.Desk._open', autospec=True, side_effect=lambda d, c: ouvertures.append(1) or vraie(d, c)):
            statique = self.call('/static/v5696-affichage.js', query='v=1')
        self.assertTrue(statique['status'].startswith('200'), statique['status'])
        self.assertEqual(ouvertures, [])                                       # aucun bureau ouvert pour un script
        page = self.call('/aujourdhui')
        self.assertTrue(page['status'].startswith('200'), page['status'])
        self.assertIn('https://ia.example.test', statique['headers']['Content-Security-Policy'])
        self.assertEqual(statique['headers']['Content-Security-Policy'], page['headers']['Content-Security-Policy'])   # en-tête identique
        self.desk.setting('workstation:url:openwebui', 'https://autre-ia.example.test/')
        self.assertIn('https://autre-ia.example.test', self.call('/static/v5696-affichage.js', query='v=1')['headers']['Content-Security-Policy'])


class SessionsImap(liste.Base):
    def setUp(self):
        super().setUp()
        imap_lecture56118.vider()
        self.addCleanup(imap_lecture56118.vider)
        self.s.semer(30, debut=13)

    def connexions(self):
        return sum(1 for c in self.s.journal if c[0] == 'LOGIN')

    def test_deux_lectures_une_connexion_memes_resultats(self):
        a = boite5625.listing(self.desk, 1, '', acteur=('cabinet', 'administrateur'), options=boite56106.options_liste({}))
        b = boite5625.listing(self.desk, 1, '', acteur=('cabinet', 'administrateur'), options=boite56106.options_liste({}))
        d = boite56106.dossiers(self.desk)
        self.assertEqual(a, b)
        self.assertEqual(self.connexions(), 1)                                 # liste, liste, dossiers : une seule connexion
        self.assertEqual(len(a['items']), 25)
        self.assertIn('INBOX', [x['name'] for x in d['folders']])
        self.assertEqual([c[0] for c in self.s.journal].count('LOGOUT'), 0)    # gardée pour la lecture suivante
        self.assertEqual(sum(1 for c in self.s.journal if c[0] == 'EXAMINE'), 2)   # boîte resélectionnée à chaque lecture

    def test_nouveau_message_vu_a_la_reprise(self):
        a = boite5625.listing(self.desk, 1, '')
        self.s.semer(1, debut=500)
        b = boite5625.listing(self.desk, 1, '')
        self.assertEqual(b['total'], a['total'] + 1)
        self.assertEqual(self.connexions(), 1)

    def test_reglage_change_nouvelle_connexion(self):
        boite5625.folders(self.desk)
        self.desk.c['mail']['inbox_label'] = 'autre'                           # tout changement de réglage : autre clé
        boite5625.folders(self.desk)
        self.assertEqual(self.connexions(), 2)

    def test_session_coupee_remplacee_sans_erreur(self):
        boite5625.folders(self.desk)
        box = imap_lecture56118._libres[next(iter(imap_lecture56118._libres))][0][0]
        with patch.object(box.conn._conn, 'list', side_effect=imaplib.IMAP4.abort('coupée')):
            r = boite5625.folders(self.desk)
        self.assertIn('INBOX', [x['name'] for x in r['folders']])
        self.assertEqual(self.connexions(), 2)

    def test_erreur_metier_ferme_la_session(self):
        with self.assertRaises(Exception):
            boite5625.listing(self.desk, 1, '', folder='Inexistant')
        self.assertEqual(imap_lecture56118._libres, {})
        self.assertIn(('LOGOUT',), self.s.journal)

    def test_session_inactive_verifiee(self):
        boite5625.folders(self.desk)
        cle = next(iter(imap_lecture56118._libres))
        box, quand, connect, classe = imap_lecture56118._libres[cle][0]
        imap_lecture56118._libres[cle][0] = (box, quand - imap_lecture56118.VERIFIER_APRES_S - 1, connect, classe)
        with patch.object(box.conn._conn, 'noop', return_value=('NO', [b''])):
            boite5625.folders(self.desk)
        self.assertEqual(self.connexions(), 2)                                 # NOOP refusé : connexion neuve

    def test_double_d_essai_jamais_garde(self):
        class Faux(mailbox._MAILBOX_REELLE):
            pass
        with patch('agent.mailbox.Mailbox', Faux):
            boite5625.folders(self.desk)
            boite5625.folders(self.desk)
        self.assertEqual(imap_lecture56118._libres, {})
        self.assertEqual(self.connexions(), 2)


if __name__ == '__main__':
    unittest.main()

"""5.6.113 (RGPD) : sous-traitants, transferts hors UE et journal des envois vers l'extérieur (``agent/sorties56113.py``).

Services réels : ``common.HTTP``, ``passerelle5689`` (installée comme dans un processus de service), ``data_policy5689.exiger``, transports
qui se présentent à la passerelle, routes ``web440``. Le réseau est remplacé au plus bas (``OpenerDirector.open``, ``HTTPSConnection``,
``urlopen``) : aucun envoi réel. Données fictives (DURAND, DOS-001, example.test).
"""
import io
import json
from pathlib import Path
import re
import socket
import unittest
from unittest.mock import patch

from agent import common, passerelle5689 as PG, sorties56113 as S, web440
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fx

ROOT = Path(__file__).resolve().parent.parent
ORIGINE, JETON, PREFIX = 'https://cabinet.example.test', 'jeton-csrf-fictif', '/agent-courriel'
SECRET = 'Contenu confidentiel de DURAND'


def _reseau_interdit(*a, **k):
    raise AssertionError('appel réseau non simulé')


def setUpModule():
    global _p
    _p = [patch.object(socket.socket, 'connect', _reseau_interdit), patch.object(socket, 'create_connection', _reseau_interdit),
          patch.object(socket, 'getaddrinfo', lambda *a, **k: [(2, 1, 6, '', ('203.0.113.10', 443))])]
    for p in _p:
        p.start()


def tearDownModule():
    for p in _p:
        p.stop()


class _Reponse:
    status = 200

    def __init__(self, corps=b'{}'):
        self._corps = corps
        self.headers = {}

    def read(self, n=-1):
        return self._corps

    def geturl(self):
        return 'https://github.com/fictif'

    def getheaders(self):
        return []

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        PG.installer(self.f.c)
        self.addCleanup(PG.retirer)
        self.ouvertures = []

        def ouvrir(opener, req, *a, **k):
            self.ouvertures.append(req.full_url)
            return _Reponse()
        p = patch('urllib.request.OpenerDirector.open', ouvrir)
        p.start()
        self.addCleanup(p.stop)

    def journal(self):
        S.ensure_schema(self.d)
        return [dict(r) for r in self.d.db.execute('SELECT * FROM sorties56113 ORDER BY id')]

    def api(self, route, qui=('cabinet', 'administrateur'), args=None, methode='GET', data=None):
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode}
        return web440.api(env, self.d, {'origin': ORIGINE, 'csrf': JETON}, PREFIX, 'm56113/sorties/' + route, args or {}, methode)


class Journal(Base):
    def test_envoi_releve_sans_contenu(self):
        corps = json.dumps({'messages': SECRET}).encode()
        common.HTTP('https://api.mistral.ai').request('POST', 'https://api.mistral.ai/v1/chat/completions?cle=secret-fictif', data=corps)
        [l] = self.journal()
        self.assertEqual((l['service'], l['hote'], l['volume'], l['decision']), ('mistral', 'api.mistral.ai', len(corps), 'admis'))
        brut = json.dumps(l, ensure_ascii=False)
        for interdit in ('DURAND', 'confidentiel', 'chat/completions', 'secret-fictif', 'messages'):
            self.assertNotIn(interdit, brut)
        colonnes = [r[1] for r in self.d.db.execute('PRAGMA table_info(sorties56113)')]
        self.assertEqual(colonnes, ['id', 'at', 'service', 'hote', 'fonction', 'dossiers', 'volume', 'pseudonymise', 'decision'])

    def test_fonction_dossier_et_pseudonymisation(self):
        S.memoriser('llm', 'assistant', ['DOS-001'])
        with S.contexte(pseudonymise=True):
            common.HTTP('https://api.anthropic.com').request('POST', 'https://api.anthropic.com/v1/messages', data=b'{"a":1}')
        common.HTTP('https://api.openweathermap.org').request('GET', 'https://api.openweathermap.org/data/2.5/weather?q=Paris')
        a, b = self.journal()
        self.assertEqual((a['service'], a['fonction'], a['dossiers'], a['pseudonymise']), ('anthropic', 'Modèle d’IA — assistant', 'DOS-001', 1))
        self.assertEqual((b['service'], b['pseudonymise'], b['volume']), ('openweather', None, 0))
        self.assertNotIn('Paris', json.dumps(b))

    def test_exiger_pose_la_fonction_de_l_envoi(self):
        from agent import data_policy5689 as DP
        with patch.object(DP, 'evaluer', lambda *a, **k: {'allowed': True, 'denial_reasons': []}):
            DP.exiger({'state_dir': self.f.c['state_dir']}, 'recherche_web', 'tavily', finalite='recherche_publique', dossiers=['DOS-001'])
        common.HTTP('https://api.tavily.com').request('POST', 'https://api.tavily.com/search', data=b'{}')
        [l] = self.journal()
        self.assertEqual((l['service'], l['fonction'], l['dossiers']), ('tavily', 'Recherche web — recherche_publique', 'DOS-001'))

    def test_service_refuse_rien_ne_part(self):
        with patch('agent.data_policy5689.charger', lambda *a: {'mode': 'local_strict', 'explicite': True}):
            with self.assertRaisesRegex(Stop, 'destination_non_autorisee'):
                common.HTTP('https://api.openai.com').request('POST', 'https://api.openai.com/v1/responses', data=b'{"x":"' + SECRET.encode() + b'"}')
        self.assertEqual(self.ouvertures, [])                                   # rien n'est parti
        [l] = self.journal()
        self.assertEqual((l['service'], l['decision'], l['volume']), ('openai', 'refus', 0))

    def test_hote_local_jamais_releve(self):
        PG.presenter('GET', 'http://127.0.0.1:8080/healthcheck')
        PG.presenter('GET', 'http://192.168.1.20/x')
        self.assertEqual(self.journal(), [])

    def test_hors_processus_de_service_rien(self):
        PG.retirer()
        common.HTTP('https://api.mistral.ai').request('POST', 'https://api.mistral.ai/v1/x', data=b'{}')
        self.assertEqual(self.journal(), [])


class ChaqueSortie(Base):
    """Chaque transport qui sort sans ``common.HTTP`` se présente à la passerelle : une ligne au journal, à son hôte."""

    def releve(self, hote):
        return [l for l in self.journal() if l['hote'] == hote]

    def test_transports(self):
        from agent import chatgpt5662, claude5675, dictee56110, formulaires5683, mobile490, outils_ocr56106, signaturepdf56108, traces5694
        import urllib.request
        chatgpt5662.http('POST', 'https://auth.openai.com/oauth/token', b'{"input":"x"}')
        self.assertEqual(len(self.releve('auth.openai.com')), 1)
        traces5694._poster('https://traces.example.test/api', b'{"t":1}')
        self.assertEqual(self.releve('traces.example.test')[0]['volume'], 7)
        try:
            claude5675.fetch_client_document('https://claude.ai/oauth/client.json')
        except (Stop, ValueError):
            pass
        self.assertEqual(len(self.releve('claude.ai')), 1)
        mobile490._post('https://ntfy.example.test/sujet', {})
        self.assertEqual(len(self.releve('ntfy.example.test')), 1)
        hote = sorted(formulaires5683.HOSTS)[0]
        try:
            formulaires5683._get('https://%s/formulaire.pdf' % hote)
        except Stop:
            pass
        self.assertEqual(len(self.releve(hote)), 1)
        outils_ocr56106._ouvrir('https://github.com/outil-fictif.zip', 5)
        dictee56110._ouvrir('https://huggingface.co/modele-fictif.bin', 5)
        self.assertEqual((len(self.releve('github.com')), len(self.releve('huggingface.co'))), (1, 1))
        req = urllib.request.Request('https://signature.example.test/depot', data=b'%PDF-fictif', method='POST')
        try:
            signaturepdf56108._ouvrir(req, 1000)
        except Exception:   # noqa: BLE001 — réponse fictive : seule la présentation à la passerelle est essayée
            pass
        self.assertEqual(self.releve('signature.example.test')[0]['volume'], len(b'%PDF-fictif'))

    def test_talk_maj_et_open_webui(self):
        from agent import maj5661, openwebui_reglage56112 as R, talk5643

        class Conn:
            def __init__(self, *a, **k):
                pass

            def request(self, *a, **k):
                pass

            def getresponse(self):
                return _Reponse()

            def close(self):
                pass
        with patch('http.client.HTTPSConnection', Conn):
            talk5643.premiere_reponse('https://cloud.example.test/apps/spreed')
        self.assertEqual(len(self.releve('cloud.example.test')), 1)
        with patch('urllib.request.urlopen', lambda *a, **k: _Reponse(b'')):
            maj5661._download('https://github.com/Arthur-Llevelys/AxiorHub-Pilote/archive/v.zip', str(self.f.base / 'maj.zip'))
        self.assertEqual(len(self.releve('github.com')), 1)
        c = R.Client('https://ia.example.test', 'cle-fictive-administrateur-0123', transport=lambda m, ch, corps: (200, {}))
        c.appel('POST', '/api/v1/auths/admin/config', {'ENABLE_SIGNUP': False})
        [l] = self.releve('ia.example.test')
        self.assertEqual(l['volume'], len(json.dumps({'ENABLE_SIGNUP': False}).encode()))

    def test_aucun_transport_ne_contourne_la_passerelle(self):
        """Audit du code : toute primitive réseau est soit présentée à la passerelle, soit locale ou messagerie du cabinet (motif écrit)."""
        motifs = {
            'postes56129.py': 'vérification de la liaison entre postes (adresse privée ou réseau privé, connexion TCP sans envoi)',
            'cdp5673.py': 'navigateur supervisé local (adresse de bouclage)', 'diagnostic5634.py': 'sonde de port local', 'liaison56103.py': 'liaison poste-serveur du cabinet',
            'calcul129.py': 'import de l’IA entraînée dans l’Ollama du poste ou du réseau du cabinet (adresse contrôlée par atelier129.adresse_ollama)',   # 5.6.130
            'penal130.py': 'modèle du poste, adresse de bouclage fixe (127.0.0.1:11434), sans repli',   # 5.6.131
            'traduction56113.py': 'PolyTalk sur la machine (bouclage)', 'demo56107_imap.py': 'démonstration locale', 'demo56107.py': 'démonstration locale', 'demo_hote56107.py': 'démonstration locale',
            'avocatfr56106.py': 'messagerie du cabinet (IMAP, SMTP)', 'boite56106.py': 'messagerie du cabinet', 'connexion5648.py': 'messagerie du cabinet (SMTP)',
            'drafts440.py': 'messagerie du cabinet (IMAP)', 'envoi56106.py': 'messagerie du cabinet (IMAP)', 'fiabilite5694.py': 'messagerie du cabinet (IMAP)',
            'gmail_simple56103.py': 'messagerie du cabinet (IMAP)', 'guide5631.py': 'messagerie du cabinet (SMTP)', 'mailbox.py': 'messagerie du cabinet (IMAP)',
            'send490.py': 'messagerie du cabinet (SMTP)', 'standalone_auth.py': 'messagerie du cabinet (SMTP)', 'traces5694.py': 'messagerie du cabinet (IMAP) ; envois HTTP présentés',
            'watch430.py': 'messagerie du cabinet (IMAP)', 'webmail5628.py': 'messagerie du cabinet (IMAP)', 'ia_locale56108.py': 'modèle local (bouclage)',
            'lecteur56106.py': 'service local', 'classement56117.py': 'messagerie du cabinet (IMAP : courriel retrouvé après classement)',
            'unsloth_serveur56119.py': 'Unsloth Studio du serveur (bouclage : relais « Ouvrir Unsloth » de l’administrateur)',
            'messagerie_microsoft56120.py': 'messagerie du cabinet (SMTP : test d’authentification XOAUTH2 sans envoi ; jetons par la passerelle de microsoft56103)',   # 5.6.120 (lot S2)
            'freefall56123.py': 'serveur MCP Freefall local (bouclage 127.0.0.1)',   # 5.6.123
            'diagnostic_poste56126.py': 'sondes en lecture de « Vérifier ce poste » : moteur local et serveur du cabinet configurés, aucun envoi',   # 5.6.126 (lot DP)
            'base134_creer.py': 'sonde de cet ordinateur seulement (127.0.0.1) : PostgreSQL y répond-il ? aucun compte, aucune donnée',   # 5.6.134
            'autoconfig56120.py': 'messagerie du cabinet (IMAP, SMTP : test de connexion sans envoi) ; fichier du domaine et Mozilla par common.HTTP'}   # 5.6.120 (lot M)
        primitive = re.compile(r'urlopen\(|HTTPS?Connection\(|build_opener\(|smtplib\.SMTP|imaplib\.IMAP4|socket\.create_connection\(')
        fautes = []
        for f in sorted((ROOT / 'agent').glob('*.py')):
            texte = f.read_text(encoding='utf-8')
            if not primitive.search(texte):
                continue
            if 'presenter' in texte or 'EGRESS_GUARD' in texte or f.name in motifs or f.name == 'common.py':
                continue
            fautes.append(f.name)
        self.assertEqual(fautes, [], 'transport hors passerelle sans motif : %s' % fautes)


class Lecture(Base):
    def semer(self):
        for service, dossiers, pseudo, quand in (('mistral', 'DOS-001', 1, '2026-11-01T10:00:00+00:00'), ('openweather', '', None, '2026-11-02T10:00:00+00:00'),
                                                 ('mistral', 'DOS-002', 1, '2026-11-20T10:00:00+00:00'), ('google', 'DOS-001', 0, '2026-11-21T10:00:00+00:00')):
            S.ensure_schema(self.d)
            self.d.db.execute("INSERT INTO sorties56113(at,service,hote,fonction,dossiers,volume,pseudonymise,decision) VALUES(?,?,?,?,?,?,?,'admis')",
                              (quand, service, service + '.example.test', 'Modèle d’IA', dossiers, 10, pseudo))
        self.d.db.commit()

    def test_filtre(self):
        self.semer()
        self.assertEqual(S.lignes(self.d, {'service': 'mistral'})['total'], 2)
        self.assertEqual(S.lignes(self.d, {'dossier': 'DOS-001'})['total'], 2)
        self.assertEqual(S.lignes(self.d, {'pseudonymise': 'non'})['total'], 2)
        self.assertEqual(S.lignes(self.d, {'depuis': '2026-11-15', 'jusque': '2026-11-20'})['total'], 1)
        self.assertEqual(S.lignes(self.d, {'service': 'inconnu', 'dossier': "x' OR 1=1"})['filtre'], {})   # filtre invalide ignoré
        page = S.lignes(self.d, {}, page=2, taille=3)
        self.assertEqual((page['pages'], page['lignes'][0]['service'], page['lignes'][0]['at'][:10]), (2, 'mistral', '2026-11-01'))

    def test_export_csv_et_droits(self):
        self.semer()
        out = self.api('csv', args={'service': 'mistral'})
        self.assertEqual(out['status'][:3], '200')
        self.assertIn('text/csv', out['kind'])
        lignes = out['body'].lstrip('﻿').strip().splitlines()
        self.assertEqual(lignes[0], 'date;service;hote;fonction;dossiers;volume_octets;pseudonymise;decision')
        self.assertEqual(len(lignes), 3)
        self.assertEqual(self.api('csv', ('durand@example.test', 'avocat'))['status'][:3], '403')
        from agent import standalone_auth
        self.assertFalse(standalone_auth.allowed('avocat', 'POST', '/api440/m56113/sorties/purger'))
        self.assertFalse(standalone_auth.allowed('avocat', 'GET', '/envois-externes'))

    def test_duree_reglee_dans_donnees_et_conservation(self):
        """5.6.113 : la durée du journal se règle dans Paramètres › Données et conservation ; la rubrique montre les cartes RGPD."""
        from agent import conservation56113 as C
        self.semer()
        self.assertIn(S.CATEGORIE, C.PAR_CLE)
        self.assertEqual(S.duree_indicative(self.d), C.ANNEE)                    # durée par défaut de la catégorie
        self.d.setting(C.CLE, {'durees': {S.CATEGORIE: 1}, 'revision': 1})
        self.assertEqual(S.duree_indicative(self.d), 1)
        self.assertEqual(S.a_purger(self.d), 4)                                  # avertissement, rien de supprimé
        self.assertEqual(len(self.journal()), 4)                                 # rien n'est supprimé seul
        self.assertFalse(C.reglage(self.d)['auto'][S.CATEGORIE])                 # purge automatique décochée par défaut
        html = C.section_html(self.d, PREFIX, 'administrateur')
        self.assertIn('Journal des envois vers l’extérieur', html)
        self.assertLess(html.index('<script defer'), len(html))
        self.assertEqual(C.section_html(self.d, PREFIX, 'avocat'), '')

    def test_aucune_purge_automatique(self):
        self.semer()
        self.d.setting(S.REGLAGE_CONSERVATION, {S.CATEGORIE: {'jours': 1}})
        common.HTTP('https://api.mistral.ai').request('POST', 'https://api.mistral.ai/v1/x', data=b'{}')
        S.carte_html(self.d, PREFIX)
        S.lignes(self.d)
        self.assertEqual(len(self.journal()), 5)                                 # rien n'est supprimé seul
        self.assertEqual(S.a_purger(self.d), 4)                                  # avertissement seulement
        self.assertIn('Rien n’est supprimé automatiquement', S.carte_html(self.d, PREFIX))
        with self.assertRaisesRegex(Stop, 'confirmation_requise'):
            S.purger(self.d, ('cabinet', 'administrateur'), 1, '')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            S.purger(self.d, ('durand@example.test', 'avocat'), 1, 'SUPPRIMER')
        self.assertEqual(S.purger(self.d, ('cabinet', 'administrateur'), 1, 'SUPPRIMER')['supprimees'], 4)
        self.assertEqual(len(self.journal()), 1)

    def test_carte_services(self):
        self.f.c['ai_providers'] = {'mistral': {'type': 'mistral', 'url': 'https://api.mistral.ai/v1', 'enabled': True}}
        self.semer()
        etats = {s['id']: s for s in S.etat_services(self.d)}
        self.assertEqual(etats['mistral']['etat'], 'configure')
        self.assertEqual(etats['google']['etat'], 'utilise')                    # non configuré, mais un envoi relevé au journal
        self.assertEqual(etats['openai']['etat'], 'inactif')
        for ident in ('openai', 'anthropic', 'mistral', 'openrouter', 'google', 'microsoft', 'openweather', 'ordalie', 'nextcloud', 'openwebui', 'registres'):
            self.assertIn(ident, S.INDEX)
        for s in S.SERVICES:                                                     # un pays : fait public, sinon « à vérifier », jamais vide
            self.assertTrue(s[3], s[0])
            self.assertTrue(not s[6] or s[6].startswith('https://'), s[0])
        html = S.carte_html(self.d, PREFIX)
        self.assertIn('Activé dans ce cabinet', html)
        self.assertIn('href="/agent-courriel/api440/m56113/sorties/csv"', html)
        self.assertNotIn(' style="', html)

    def test_libelles_traduits(self):
        from agent import ecrans5632 as E
        self.semer()
        self.d.setting(S.REGLAGE_CONSERVATION, {S.CATEGORIE: {'jours': 1}})
        html = re.sub(r'<(script|style)\b.*?</\1>', '', S.carte_html(self.d, PREFIX, {'page': 1}), flags=re.S)
        textes = {re.sub(r'\s+', ' ', t).strip() for t in re.findall(r'>([^<>]+)<', html)}
        donnees = re.compile(r'^(?:[\d\s:./\-—–%o]+|DOS-\d+|[a-z]+\.example\.test|Modèle d’IA|\d+ o)$')
        statiques = sorted(t for t in textes if t and not donnees.match(t))
        messages = list(S.MESSAGES.values()) + list(S.ETATS.values()) + list(S.DECISIONS.values())
        for langue in ('en', 'de', 'es'):
            table = E.dictionary(langue)
            manquants = [t for t in statiques + messages if t not in table and re.sub(r'\d+', '#', t) not in table]
            self.assertEqual(manquants, [], langue)
            self.assertNotIn('Sous-traitants et envois', E.translate_html(html, langue))

    def test_page_administrateur(self):
        env = {'axiorhub.config_path': str(self.config), 'QUERY_STRING': '', 'REQUEST_METHOD': 'GET', 'HTTP_HOST': 'cabinet.example.test',
               'HTTP_X_AXIORHUB_USER': 'cabinet', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}
        out = web440.route(env, self.f.c, {'origin': ORIGINE, 'csrf': JETON}, PREFIX, '/envois-externes', {}, 'GET')
        self.assertEqual(out['status'][:3], '200')
        self.assertIn('id="s113-sorties"', out['body'])


if __name__ == '__main__':
    unittest.main()

"""5.6.113, lot 3 : réglages d'Open WebUI depuis les Paramètres, par son API (``agent/openwebui_parametres56113.py``).

Services réels (routage ``web440.api`` → ``openwebui_comptes56113.api``, ``standalone_auth.allowed``, réglages du bureau) ; Open WebUI est le
faux de la 5.6.112 (formes de la 0.13.5), posé comme ``transport`` sur https://ia.example.test. Aucun réseau. Données fictives.
"""
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch

from agent import conversations56112 as CV, openwebui_parametres56113 as P, openwebui_reglage56112 as R, standalone_auth, web440
from agent.desk import Desk
from agent.vault567 import write
import test_agent as fx
from test_v56112_openwebui import FauxOpenWebUI

ROOT = Path(__file__).resolve().parent.parent
PREFIX = '/agent-courriel'
ORIGINE, JETON = 'https://cabinet.example.test', 'jeton-csrf-fictif'
ADMIN = ('cabinet', 'administrateur')
AVOCAT = ('durand@example.test', 'avocat')
ADMIN_CLE = 'cle-fictive-administrateur-0123'
SECRET_VOIX = 'cle-voix-secrete-fictive-0001'
SECRET_FOURNISSEUR = 'cle-fournisseur-secrete-fictive-0002'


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


class Base(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.auth = {'origin': ORIGINE, 'csrf': JETON, 'prefix': PREFIX}
        self.o = FauxOpenWebUI()
        self.o.audio['tts'].update(API_KEY=SECRET_VOIX, OPENAI_API_KEY=SECRET_FOURNISSEUR, VOICE='alloy')
        self.o.admin_config['WEBHOOK_URL'] = 'https://crochet.example.test/secret-fictif'
        p = patch.object(R.Client, 'TRANSPORT', self.o)
        p.start()
        self.addCleanup(p.stop)
        self.d.setting('workstation:url:openwebui', 'https://ia.example.test/')
        write(CV._chemin_cle_admin(self.d), ADMIN_CLE, limit=512)
        self.n = 0

    def appel(self, route, data=None, qui=ADMIN, methode=None):
        methode = methode or ('GET' if data is None else 'POST')
        corps = json.dumps(data or {}).encode()
        env = {'HTTP_X_AXIORHUB_USER': qui[0], 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_ORIGIN': ORIGINE, 'HTTP_X_CSRF_TOKEN': JETON,
               'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(corps)), 'wsgi.input': io.BytesIO(corps), 'REQUEST_METHOD': methode,
               'HTTP_HOST': 'cabinet.example.test'}
        out = web440.api(env, self.d, self.auth, PREFIX, 'm56113/openwebui/' + route, {}, methode)
        out['json'] = json.loads(out['body'])
        out['code'] = out['status'][:3]
        return out

    def etat(self):
        out = self.appel('parametres')
        self.assertEqual(out['code'], '200', out['body'])
        return out['json']

    def ligne(self, reglage):
        return next(r for r in self.etat()['reglages'] if r['reglage'] == reglage)

    def appliquer(self, reglage, valeur, qui=ADMIN, **extra):
        etat = self.etat()
        r = next(x for x in etat['reglages'] if x['reglage'] == reglage)
        self.n += 1
        data = {'cle': 'cle-essai-%04d' % self.n, 'revision': str(etat['revision']), 'reglage': reglage, 'valeur': valeur,
                'attendu': json.dumps(r['valeur'])}
        data.update(extra)
        return self.appel('parametres/appliquer', data, qui)

    def ecritures(self):
        return [c for c, _ in self.o.ecritures]


class Lecture(Base):
    def test_etat_de_la_liste_fermee_sans_aucun_secret(self):
        out = self.appel('parametres')
        self.assertEqual(out['code'], '200')
        self.assertIn(('Cache-Control', 'private, no-store'), out['headers'])
        reglages = {r['reglage']: r for r in out['json']['reglages']}
        absents = {k for k in P.SEULEMENT_SI_PRESENT if k not in self.o.admin_config}   # 5.6.121 (lot OW3) : fonctions absentes de cette version : non proposées
        self.assertEqual(set(reglages), set(P.REGLAGES) - absents)
        self.assertEqual((reglages['ENABLE_SIGNUP']['valeur'], reglages['JWT_EXPIRES_IN']['valeur'], reglages['tts.VOICE']['valeur']), (True, '4w', 'alloy'))
        self.assertFalse(reglages['ENABLE_COMMUNITY_SHARING']['present'])
        self.assertEqual(reglages['DEFAULT_MODELS']['choix'], ['mistral-large-latest'])
        for secret in (SECRET_VOIX, SECRET_FOURNISSEUR, 'secret-fictif', ADMIN_CLE):
            self.assertNotIn(secret, out['body'])
        self.assertEqual(self.ecritures(), [])                                    # lire n'écrit rien

    def test_reserve_a_l_administrateur(self):
        self.assertTrue(standalone_auth.allowed('administrateur', 'POST', '/api440/m56113/openwebui/parametres/appliquer'))
        for role in ('avocat', 'assistant'):
            self.assertFalse(standalone_auth.allowed(role, 'POST', '/api440/m56113/openwebui/parametres/appliquer'), role)
            self.assertFalse(P.allowed(role, 'GET', 'parametres'), role)
        out = self.appel('parametres', qui=AVOCAT)                                 # lecture : le service refait le contrôle (GET compris)
        self.assertEqual((out['code'], out['json']['error']), ('403', 'role_insuffisant'))
        self.assertNotIn('alloy', out['body'])
        out = self.appel('parametres/appliquer', {'cle': 'cle-essai-x001', 'revision': '0', 'reglage': 'ENABLE_SIGNUP', 'valeur': False,
                                                  'attendu': 'true'}, AVOCAT)
        self.assertEqual(out['code'], '403')
        self.assertEqual(self.ecritures(), [])
        self.assertEqual(self.appel('parametres/inconnu', {})['code'], '404')
        self.assertEqual(self.appel('parametres', {}, methode='POST')['code'], '404')

    def test_open_webui_non_relie_ou_injoignable(self):
        self.d.setting('workstation:url:openwebui', '')
        self.assertEqual(self.appel('parametres')['json']['error'], 'openwebui_non_configure')
        self.d.setting('workstation:url:openwebui', 'https://ia.example.test/')

        def panne(m, c, corps):
            raise R.ErreurOpenWebUI('openwebui_injoignable')
        with patch.object(R.Client, 'TRANSPORT', panne):
            self.assertEqual(self.appel('parametres')['code'], '503')


class Ecriture(Base):
    def test_cle_inconnue_ou_type_invalide_refuses_avant_tout_envoi(self):
        for i, (reglage, valeur) in enumerate((('ENABLE_OAUTH_SIGNUP', True), ('WEBHOOK_URL', 'https://x.example.test'), ('ENABLE_SIGNUP', 'true'),
                                ('ENABLE_SIGNUP', 1), ('DEFAULT_USER_ROLE', 'admin'), ('JWT_EXPIRES_IN', '-1'), ('JWT_EXPIRES_IN', '4 semaines'),
                                ('JWT_EXPIRES_IN', 4), ('tts.VOICE', 'voix<script>'), ('permissions.chat.delete', None), ('DEFAULT_MODELS', 'a b'))):
            out = self.appel('parametres/appliquer', {'cle': 'cle-essai-%04d' % i, 'revision': '0', 'reglage': reglage,
                                                      'valeur': valeur, 'attendu': 'null'})
            self.assertEqual(out['code'], '400', (reglage, valeur, out['body']))
            self.assertIn(out['json']['error'], ('reglage_inconnu', 'valeur_invalide'))
        self.assertEqual(self.ecritures(), [])

    def test_seul_le_champ_change_objet_complet_relu(self):
        avant = json.loads(json.dumps(self.o.admin_config))
        out = self.appliquer('ENABLE_COMMUNITY_SHARING', True)
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(self.o.admin_config, dict(avant, ENABLE_COMMUNITY_SHARING=True))   # webhook, rôle, durée… gardés
        avant = json.loads(json.dumps(self.o.permissions))
        self.assertEqual(self.appliquer('permissions.chat.delete', False)['code'], '200')
        self.assertEqual(self.o.permissions, dict(avant, chat={'delete': False}))
        self.assertEqual(self.appliquer('permissions.features.web_search', False)['code'], '200')
        self.assertEqual(self.o.permissions['features'], {'api_keys': False, 'notes': True, 'web_search': False})
        avant = json.loads(json.dumps(self.o.config_modeles))
        self.assertEqual(self.appliquer('DEFAULT_MODELS', 'modele-absent')['json']['error'], 'modele_inconnu')
        self.assertEqual(self.appliquer('DEFAULT_MODELS', 'mistral-large-latest')['code'], '200')
        self.assertEqual(self.o.config_modeles, dict(avant, DEFAULT_MODELS='mistral-large-latest'))
        self.assertEqual(self.etat()['revision'], 4)

    def test_double_authentification_jamais_renvoyee(self):
        """Essai réel 0.13.5 (28/11/2026) : un champ ENABLE_MFA / MFA_* dans le corps, même inchangé, valait 403 à la clé d'API (« clé
        d'administrateur refusée ») pour tout réglage d'administration ; il n'est plus envoyé, et reste tel qu'Open WebUI le garde."""
        self.o.admin_config['ENABLE_MFA'] = True
        out = self.appliquer('ENABLE_MESSAGE_RATING', False)
        self.assertEqual(out['code'], '200', out['body'])
        corps = [c for chemin, c in self.o.ecritures if chemin == '/api/v1/auths/admin/config']
        self.assertEqual(len(corps), 1)
        self.assertFalse([k for k in corps[0] if 'MFA' in k])
        self.assertEqual((self.o.admin_config['ENABLE_MESSAGE_RATING'], self.o.admin_config['ENABLE_MFA']), (False, True))
        self.assertEqual(self.o.admin_config['WEBHOOK_URL'], 'https://crochet.example.test/secret-fictif')   # le reste est gardé

    def test_voix_secrets_gardes_et_jamais_rendus(self):
        out = self.appliquer('tts.VOICE', 'ff_siwis')
        self.assertEqual(out['code'], '200', out['body'])                         # 0.13.5 : 500 après enregistrement, réglage relu et conforme
        self.assertEqual(self.o.audio['tts']['VOICE'], 'ff_siwis')
        self.assertEqual((self.o.audio['tts']['API_KEY'], self.o.audio['tts']['OPENAI_API_KEY']), (SECRET_VOIX, SECRET_FOURNISSEUR))
        self.assertEqual(self.o.audio['stt']['WHISPER_MODEL'], 'base')
        html = CV.carte_admin_html(self.d, PREFIX)
        traces = [out['body'], html, json.dumps(self.d.settings(P.ETAT, {}))]
        traces += [r[0] for r in self.d.db.execute("SELECT data FROM audit WHERE action LIKE 'openwebui56113%'")]
        traces += [r[0] for r in self.d.db.execute('SELECT resultat FROM assistant_ops109')]
        for t in traces:
            for secret in (SECRET_VOIX, SECRET_FOURNISSEUR, ADMIN_CLE):
                self.assertNotIn(secret, t)

    def test_ecart_signale_au_lieu_d_ecraser(self):
        self.assertEqual(self.appliquer('JWT_EXPIRES_IN', '12h')['code'], '200')
        self.o.admin_config['JWT_EXPIRES_IN'] = '2w'                              # changé directement dans Open WebUI
        r = self.ligne('JWT_EXPIRES_IN')
        self.assertEqual((r['valeur'], r['appliquee'], r['ecart']), ('2w', '12h', True))
        n = len(self.ecritures())
        out = self.appliquer('JWT_EXPIRES_IN', '1d')
        self.assertEqual((out['code'], out['json']['error']), ('409', 'ecart_detecte'))
        self.assertEqual(self.o.admin_config['JWT_EXPIRES_IN'], '2w')             # rien d'écrasé
        self.assertEqual(len(self.ecritures()), n)
        out = self.appliquer('JWT_EXPIRES_IN', '1d', forcer=True)                 # « Remplacer la valeur d'Open WebUI » coché
        self.assertEqual(out['code'], '200', out['body'])
        self.assertEqual(self.o.admin_config['JWT_EXPIRES_IN'], '1d')
        self.assertFalse(self.ligne('JWT_EXPIRES_IN')['ecart'])

    def test_valeur_changee_depuis_l_affichage_refusee(self):
        etat = self.etat()
        self.o.admin_config['ENABLE_SIGNUP'] = False                              # changé pendant que la page était ouverte
        out = self.appel('parametres/appliquer', {'cle': 'cle-essai-0100', 'revision': str(etat['revision']), 'reglage': 'ENABLE_SIGNUP',
                                                  'valeur': True, 'attendu': 'true'})
        self.assertEqual((out['code'], out['json']['error']), ('409', 'ecart_detecte'))
        self.assertEqual(self.ecritures(), [])

    def test_revision_ancienne_refusee_et_double_clic_un_seul_effet(self):
        etat = self.etat()
        data = {'cle': 'cle-essai-0200', 'revision': str(etat['revision']), 'reglage': 'ENABLE_MESSAGE_RATING', 'valeur': True, 'attendu': 'null'}
        self.assertEqual(self.appel('parametres/appliquer', data)['code'], '200')
        again = self.appel('parametres/appliquer', data)
        self.assertTrue(again['json'].get('rejoue'))
        self.assertEqual(self.ecritures().count('/api/v1/auths/admin/config'), 1)
        vieux = dict(data, cle='cle-essai-0201', reglage='ENABLE_SIGNUP', valeur=False, attendu='true')   # vieil onglet : révision dépassée
        out = self.appel('parametres/appliquer', vieux)
        self.assertEqual((out['code'], out['json']['error']), ('409', 'conflit_de_revision'))
        self.assertTrue(self.o.admin_config['ENABLE_SIGNUP'])

    def test_synchronisation_automatique_ne_defait_pas_les_choix_du_cabinet(self):
        self.o.admin_config['ENABLE_API_KEYS'] = True
        self.assertEqual(self.appliquer('ENABLE_API_KEYS', False)['code'], '200')
        self.assertEqual(self.appliquer('tts.VOICE', 'voix-du-cabinet')['code'], '200')
        choix = P.choix_cabinet(self.d)
        c = R.Client('https://ia.example.test', ADMIN_CLE, transport=self.o)
        self.assertEqual(R.administration(c, True, choix)['etat'], 'fait')        # inscription fermée, clés d'API laissées au choix du cabinet
        self.assertEqual((self.o.admin_config['ENABLE_API_KEYS'], self.o.admin_config['ENABLE_SIGNUP']), (False, False))
        R.regler(c, {'tts': {'ENGINE': 'openai', 'VOICE': 'ff_siwis'}, 'stt': {'WHISPER_MODEL': 'base'}, 'choix_cabinet': choix}, etapes=('voix',))
        self.assertEqual((self.o.audio['tts']['VOICE'], self.o.audio['tts']['ENGINE']), ('voix-du-cabinet', 'openai'))
        self.assertIn('choix_cabinet', CV.entrees_service(self.d))


class Interface(Base):
    def test_carte_script_declare_sans_style_en_ligne(self):
        html = CV.carte_admin_html(self.d, PREFIX)
        self.assertIn('data-cv113-parametres', html)
        self.assertIn('<script defer src="/agent-courriel/static/v56113-openwebui.js"></script>', html)
        self.assertNotIn(' style=', html)
        self.assertEqual(web440.STATIC.get('/static/v56113-openwebui.js'), 'text/javascript')
        js = (ROOT / 'agent' / 'static' / 'v56113-openwebui.js').read_text(encoding='utf-8')
        self.assertIn("'m56113/openwebui/parametres/appliquer'", js)
        for interdit in ('innerHTML', 'insertAdjacentHTML', '.style', 'eval('):
            self.assertNotIn(interdit, js)
        self.d.setting('workstation:url:openwebui', '')
        self.assertNotIn('data-cv113-parametres', CV.carte_admin_html(self.d, PREFIX))   # pas relié : rien à régler

    def test_libelles_traduits(self):
        from agent import ecrans5632 as E
        textes = [v[4] for v in P.REGLAGES.values()] + list(P.MESSAGES.values()) + [
            'Réglages d’Open WebUI', 'Lecture des réglages d’Open WebUI…', 'Appliquer', 'Remplacer la valeur d’Open WebUI',
            'Changé dans Open WebUI depuis la dernière application par AxiorHub.', 'Valeur appliquée par AxiorHub :',
            'Réglage absent de cette version d’Open WebUI : il sera ajouté.', 'Réglage appliqué dans Open WebUI.',
            'Réglage déjà à cette valeur dans Open WebUI.', 'Open WebUI ne répond pas : rechargez la page plus tard.', '(aucun)']
        for lang in ('en', 'de', 'es'):
            table = E.dictionary(lang)
            self.assertEqual([t for t in textes if E.phrase(t, table) is None], [], lang)


if __name__ == '__main__':
    unittest.main()

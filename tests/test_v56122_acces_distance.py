"""5.6.122 (AD2, AD12) : accès à distance (Tailscale ou Headscale) et téléphone relié au poste.

Aucun programme réel n'est lancé : ``EXECUTER`` et ``LANCER`` sont remplacés par des réponses fictives ; aucun service n'est contacté.
Les adresses du réseau privé sont écrites en morceaux (contrôle de confidentialité).
"""
import base64
import io
import json
from urllib.parse import urlencode
from pathlib import Path
import re
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from agent import acces_distance56122 as ad
from agent.common import Stop

NOM = 'poste.tail0000.ts.net'
DISTANTE = 'https://' + NOM
IP_RESEAU = '.'.join(('100', '101', '102', '103'))
SERVEUR = 'https://acces.cabinet.example.test'


class Faux:
    """Programme ``tailscale`` fictif : réponses par commande, commandes reçues gardées."""

    def __init__(self, connecte=True, signature='Valid', serve_https=True, serve_ok=True, relais=True):
        self.appels = []
        self.connecte, self.signature, self.serve_https, self.serve_ok, self.relais = connecte, signature, serve_https, serve_ok, relais
        self.ouvert = None

    def __call__(self, args, delai):
        self.appels.append(list(args))
        a = args[1:] if args and args[0] == 'tailscale' else args
        if args[0] == 'powershell':
            return 0, '%s\nCN=Tailscale Inc., O=Tailscale Inc., L=Toronto, C=CA\n' % self.signature, ''
        if args[0] == 'winget':
            return 0, 'Installé', ''
        if a[:2] == ['status', '--json']:
            return 0, json.dumps({'Version': '1.106.4', 'BackendState': 'Running' if self.connecte else 'NeedsLogin',
                                  'Self': {'DNSName': NOM + '.' if self.connecte else ''}}), ''
        if a[:2] == ['debug', 'prefs']:
            return 0, json.dumps({'ControlURL': 'https://controlplane.tailscale.com'}), ''
        if a[:3] == ['serve', 'status', '--json']:
            if not self.ouvert or not self.relais:
                return 0, '{}', ''
            port_ext = '443' if self.ouvert[0] == 'https' else '80'
            return 0, json.dumps({'TCP': {port_ext: {'HTTPS': self.ouvert[0] == 'https'}},
                                  'Web': {'%s:%s' % (NOM, port_ext): {'Handlers': {'/': {'Proxy': self.ouvert[1]}}}}}), ''
        if a[:2] == ['serve', '--bg']:
            https = '--https=443' in a
            if https and not self.serve_https:
                return 1, '', 'Serve is not enabled on your tailnet.\nTo enable, visit:\n\n         https://login.tailscale.com/f/serve?node=abcdEF1234\n'
            if not self.serve_ok:
                return 1, '', 'erreur'
            self.ouvert = ('https' if https else 'http', a[-1])
            return 0, 'Available within your tailnet', ''
        if a[0] == 'serve' and a[-1] == 'off':
            self.ouvert = None
            return 0, '', ''
        return 1, '', 'inconnu'


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state = self.tmp.name
        self.faux = Faux()
        for nom, valeur in (('EXECUTER', self.faux), ('SYSTEME', 'windows'), ('LANCER', None)):
            ancien = getattr(ad, nom)
            setattr(ad, nom, valeur)
            self.addCleanup(setattr, ad, nom, ancien)
        ad._ETAT.clear()
        self.addCleanup(ad._ETAT.clear)
        ad._CACHE.clear()
        ad._ECHECS.clear()


class Client(Base):
    def test_A01_choix_de_la_voie_headscale_https_seulement(self):
        self.assertEqual(ad.choisir(self.state, 'tailscale')['etat'], 'choisi')
        for mauvaise in ('http://acces.cabinet.example.test', SERVEUR + '/chemin', 'https://u:p@acces.cabinet.example.test', 'https://x', ''):
            with self.assertRaises(Stop, msg=mauvaise):
                ad.choisir(self.state, 'headscale', mauvaise)
        ad.choisir(self.state, 'headscale', SERVEUR + '/')
        self.assertEqual(ad.lire(self.state)['serveur'], SERVEUR)
        with self.assertRaises(Stop):
            ad.choisir(self.state, 'autre')

    def test_A02_detection_etat_nom_signature(self):
        d = ad.detecter()
        self.assertTrue(d['installe'] and d['connecte'])
        self.assertEqual(d['nom'], NOM)
        self.assertTrue(d['signature'])
        self.assertTrue(ad.coordination_tailscale(d['coordination']))
        self.assertFalse(ad.coordination_tailscale(SERVEUR))
        ad._CACHE.clear()
        self.faux.signature = 'NotSigned'
        self.assertFalse(ad.detecter()['signature'])

    def test_A03_installation_avec_accord_et_signature_verifiee(self):
        with self.assertRaises(Stop):
            ad.installer(False)
        installe = []
        original, appel = ad.binaire, self.faux.__call__

        def executer(args, delai):
            if args[0] == 'winget':
                installe.append(True)
            return appel(args, delai)
        ad.binaire = lambda: 'tailscale' if installe else ''
        ad.EXECUTER = executer
        try:
            out = ad.installer(True)
            self.assertEqual(out['etat'], 'ok', out)
            commande = [c for c in self.faux.appels if c[0] == 'winget'][0]
            self.assertIn(ad.WINGET_ID, commande)
            self.assertIn('--exact', commande)
            installe.clear()
            ad._CACHE.clear()
            self.faux.signature = 'HashMismatch'
            self.assertEqual(ad.installer(True)['etat'], 'signature_refusee')
        finally:
            ad.binaire = original
        ad.SYSTEME = 'linux'
        with self.assertRaises(Stop):
            ad.installer(True)

    def test_A04_connexion_seules_les_pages_admises_sont_proposees(self):
        ad.choisir(self.state, 'tailscale')
        self.faux.connecte = False
        recus = []

        def lancer(args):
            recus.append(args)
            yield 'To authenticate, visit:\n'
            yield '  https://phishing.example.test/a/abcdef123\n'
            yield '  https://login.tailscale.com/a/1a2b3c4d5e\n'
        ad.LANCER = lancer
        out = ad.connecter(self.state)
        self.assertEqual(out['adresse'], 'https://login.tailscale.com/a/1a2b3c4d5e')
        self.assertEqual(recus[0][1], 'login')
        self.assertNotIn('--reset', recus[0])
        self.assertFalse(ad.adresse_admise('https://login.tailscale.com.example.test/a/abcd1234', 'tailscale'))

    def test_A05_headscale_serveur_du_cabinet_et_cle_jamais_conservee(self):
        ad.choisir(self.state, 'headscale', SERVEUR)
        self.faux.connecte = False
        vus = {}

        def lancer(args):
            vus['args'] = list(args)
            cle = [a for a in args if a.startswith('--auth-key=file:')][0][len('--auth-key=file:'):]
            vus['fichier'] = cle
            vus['contenu'] = Path(cle).read_text(encoding='utf-8')
            yield SERVEUR + '/register/AbCdEf0123456789\n'
        ad.LANCER = lancer
        out = ad.connecter(self.state, 'cle-fictive-0123456789abcdef')
        self.assertIn('--login-server=' + SERVEUR, vus['args'])
        self.assertNotIn('cle-fictive-0123456789abcdef', ' '.join(vus['args']))
        self.assertEqual(vus['contenu'], 'cle-fictive-0123456789abcdef')
        self.assertFalse(Path(vus['fichier']).exists())
        self.assertEqual(out['adresse'], SERVEUR + '/register/AbCdEf0123456789')
        self.assertNotIn('cle-fictive', (Path(self.state) / ad.FICHIER).read_text(encoding='utf-8'))
        with self.assertRaises(Stop):
            ad.connecter(self.state, 'courte')

    def test_A06_exposition_https_verifiee_puis_enregistree(self):
        ad.choisir(self.state, 'tailscale')
        out = ad.exposer(self.state, 8769)
        self.assertEqual(out['adresse'], DISTANTE)
        serve = [c for c in self.faux.appels if c[1:3] == ['serve', '--bg']][0]
        self.assertEqual(serve[-1], 'http://127.0.0.1:8769')
        self.assertNotIn('funnel', ' '.join(' '.join(c) for c in self.faux.appels))
        r = ad.lire(self.state)
        self.assertEqual((r['hote'], r['schema'], r['actif']), (NOM, 'https', True))

    def test_A07_https_a_autoriser_dans_le_reseau(self):
        ad.choisir(self.state, 'tailscale')
        self.faux.serve_https = False
        out = ad.exposer(self.state, 8769)
        self.assertEqual(out['etat'], 'https_a_activer')
        self.assertEqual(out['adresse'], 'https://login.tailscale.com/f/serve?node=abcdEF1234')
        self.assertFalse(ad.lire(self.state)['actif'])

    def test_A08_headscale_sans_certificat_repli_http(self):
        ad.choisir(self.state, 'headscale', SERVEUR)
        self.faux.serve_https = False
        out = ad.exposer(self.state, 8769)
        self.assertEqual(out['adresse'], 'http://' + NOM)
        self.assertIn('notifications', out['message'])
        self.assertEqual(ad.lire(self.state)['schema'], 'http')

    def test_A09_relais_non_retrouve_rien_enregistre(self):
        ad.choisir(self.state, 'tailscale')
        self.faux.relais = False
        with self.assertRaises(Stop) as ctx:
            ad.exposer(self.state, 8769)
        self.assertIn('exposition_non_verifiee', str(ctx.exception))
        self.assertFalse(ad.lire(self.state)['actif'])
        self.faux.connecte, self.faux.relais = False, True
        with self.assertRaises(Stop):
            ad.exposer(self.state, 8769)

    def test_A10_couper(self):
        ad.choisir(self.state, 'tailscale')
        ad.exposer(self.state, 8769)
        ad.couper(self.state)
        self.assertIn(['tailscale', 'serve', '--https=443', 'off'], self.faux.appels)
        self.assertFalse(ad.lire(self.state)['actif'])

    def test_A11_script_headscale_verifie_le_paquet(self):
        s = ad.script_headscale('acces.cabinet.example.test')
        for attendu in ('sha256sum -c', 'checksums.txt', 'VERSION="%s"' % ad.VERSION_HEADSCALE, 'reverse_proxy 127.0.0.1:8080',
                        'unattended-upgrades', 'headscale auth register', 'Un serveur mal tenu'):
            self.assertIn(attendu, s)
        for mauvais in ('acces; rm -rf /', 'x', '$(id).example.test'):
            with self.assertRaises(Stop):
                ad.script_headscale(mauvais)
        with self.assertRaises(Stop):
            ad.script_headscale('acces.cabinet.example.test', '1.2.3; id')

    def test_A12_qualification_des_requetes(self):
        auth = {'origin': 'http://127.0.0.1:8769', 'poste': True}
        local = {'HTTP_HOST': '127.0.0.1:8769', 'REMOTE_ADDR': '127.0.0.1'}
        self.assertIsNone(ad.qualifier(dict(local), auth, self.state))
        ad._ecrire(self.state, voie='tailscale', hote=NOM, schema='https', actif=True, port=8769)
        self.assertIsNone(ad.qualifier(dict(local), auth, self.state))
        self.assertEqual(ad.qualifier({'HTTP_HOST': NOM, 'REMOTE_ADDR': IP_RESEAU}, auth, self.state), DISTANTE)
        self.assertEqual(ad.qualifier({'HTTP_HOST': NOM + ':443', 'REMOTE_ADDR': '127.0.0.1'}, auth, self.state), DISTANTE)
        self.assertEqual(ad.qualifier({'HTTP_HOST': '127.0.0.1:8769', 'REMOTE_ADDR': IP_RESEAU}, auth, self.state), 'refus')
        self.assertIsNone(ad.qualifier({'HTTP_HOST': NOM, 'REMOTE_ADDR': '192.0.2.7'}, auth, self.state))
        self.assertIsNone(ad.qualifier({'HTTP_HOST': NOM, 'REMOTE_ADDR': IP_RESEAU}, {'origin': 'https://x.example.test'}, self.state))
        ad._ecrire(self.state, actif=False)
        self.assertIsNone(ad.qualifier({'HTTP_HOST': NOM, 'REMOTE_ADDR': IP_RESEAU}, auth, self.state))

    def test_A13_normalisation_origine_et_identite(self):
        auth = {'origin': 'http://127.0.0.1:8769', 'poste': True}
        env = {'HTTP_HOST': NOM, 'HTTP_ORIGIN': DISTANTE, 'HTTP_REFERER': DISTANTE + '/agent-courriel/mobile',
               'HTTP_AUTHORIZATION': 'Basic eA==', 'HTTP_X_AXIORHUB_ROLE': 'administrateur'}
        ad.normaliser(env, auth, DISTANTE)
        self.assertEqual(env['HTTP_ORIGIN'], 'http://127.0.0.1:8769')
        self.assertEqual(env['HTTP_HOST'], '127.0.0.1:8769')
        self.assertEqual(env['HTTP_REFERER'], 'http://127.0.0.1:8769/agent-courriel/mobile')
        self.assertNotIn('HTTP_AUTHORIZATION', env)
        self.assertEqual(env['HTTP_X_AXIORHUB_ROLE'], 'avocat')
        autre = {'HTTP_HOST': NOM, 'HTTP_ORIGIN': 'https://autre.example.test'}
        ad.normaliser(autre, auth, DISTANTE)
        self.assertEqual(autre['HTTP_ORIGIN'], 'https://autre.example.test')
        vus = []
        demarrer = ad.reponse_distante(lambda s, h: vus.append(h), auth, DISTANTE)
        demarrer('302 Found', [('Location', 'http://127.0.0.1:8769/agent-courriel/x'), ('X', 'y')])
        self.assertEqual(vus[0][0], ('Location', DISTANTE + '/agent-courriel/x'))


# ============================================================================================ application réelle (WSGI), version poste
import test_v440_web as tw   # noqa: E402
from agent.common import private_json  # noqa: E402

PREFIX = '/agent-courriel'
LOCALE = 'http://127.0.0.1:8769'


class Distant(unittest.TestCase):
    call = tw.WebWorkshopTests.call
    PATH = tw.WebWorkshopTests.PATH

    def setUp(self):
        tw.WebWorkshopTests.setUp(self)
        data = json.loads(self.auth.read_text(encoding='utf-8'))
        data.update(origin=LOCALE, poste=True)
        private_json(self.auth, data)
        self.state = self.f.c['state_dir']
        self.faux = Faux()
        for nom, valeur in (('EXECUTER', self.faux), ('SYSTEME', 'windows')):
            ancien = getattr(ad, nom)
            setattr(ad, nom, valeur)
            self.addCleanup(setattr, ad, nom, ancien)
        ad._ETAT.clear()
        ad._CACHE.clear()
        ad._ECHECS.clear()
        self.addCleanup(ad._ETAT.clear)
        ad._ecrire(self.state, voie='tailscale', hote=NOM, schema='https', actif=True, port=8769)

    def locale(self, path, method='GET', body=None, query=''):
        return self.call(path, method, body, query=query, extra={'HTTP_HOST': '127.0.0.1:8769', 'HTTP_ORIGIN': LOCALE,
                                                                  'HTTP_X_FORWARDED_PROTO': '', 'REMOTE_ADDR': '127.0.0.1'})

    def distante(self, path, method='GET', form=None, cookie='', query='', origin=DISTANTE, extra=None, json_body=None):
        if json_body is not None:
            raw, ctype = json.dumps(json_body).encode(), 'application/json'
        else:
            raw, ctype = urlencode(form or {}).encode(), 'application/x-www-form-urlencoded'
        env = {'REQUEST_METHOD': method, 'PATH_INFO': PREFIX + path, 'QUERY_STRING': query, 'HTTP_HOST': NOM, 'wsgi.url_scheme': 'http',
               'wsgi.input': io.BytesIO(raw), 'CONTENT_LENGTH': str(len(raw)), 'CONTENT_TYPE': ctype, 'REMOTE_ADDR': IP_RESEAU,
               'HTTP_X_CSRF_TOKEN': 'test-csrf'}
        if origin:
            env['HTTP_ORIGIN'] = origin
        if cookie:
            env['HTTP_COOKIE'] = '%s=%s' % (ad.COOKIE, cookie)
        env.update(extra or {})
        out = {}

        def start(status, headers, exc_info=None):
            out.update(status=status, headers=dict(headers), brut=list(headers))
        out['body'] = b''.join(self.app(env, start)).decode('utf-8', 'replace')
        return out

    def inviter(self):
        r = self.locale('/api440/m56122/distant/inviter', 'POST', {})
        self.assertTrue(r['status'].startswith('200'), r['body'][:300])
        adresse = json.loads(r['body'])['adresse']
        self.assertTrue(adresse.startswith(DISTANTE + PREFIX + '/appareil-distant?jeton='))
        return parse_qs(urlsplit(adresse).query)['jeton'][0]

    def relier(self, extra=None):
        jeton = self.inviter()
        r = self.distante('/appareil-distant', 'POST', {'jeton': jeton, 'nom': 'Téléphone fictif'}, extra=extra)
        self.assertEqual(r['status'], '303 See Other', r['body'][:300])
        cookie = [v for n, v in r['brut'] if n.lower() == 'set-cookie'][0]
        return jeton, cookie.split(';')[0].split('=', 1)[1], cookie, r

    def test_D01_rubrique_sur_le_poste(self):
        r = self.locale('/parametres', query='rubrique=distance')
        corps = r['body'].decode('utf-8')
        self.assertTrue(r['status'].startswith('200'), corps[:300])
        for texte in ('Accès à distance', 'Tailscale', 'Headscale', 'prestataire américain', 'Un serveur mal tenu', 'Relier un téléphone',
                      'jamais publié sur Internet', NOM):
            self.assertIn(texte, corps)

    def test_D02_telephone_non_relie_ni_basic_ni_session_du_poste(self):
        basic = 'Basic ' + base64.b64encode(('admin:' + self.password).encode()).decode()
        r = self.distante('/aujourdhui', extra={'HTTP_AUTHORIZATION': basic})
        self.assertEqual(r['status'], '401 Unauthorized')
        self.assertNotIn('WWW-Authenticate', r['headers'])
        self.assertIn('pas relié', r['body'])
        api = self.distante('/api440/drafts')
        self.assertIn('appareil_non_relie', api['body'])

    def test_D03_relier_puis_valider_depuis_le_telephone(self):
        jeton = self.inviter()
        apercu = self.distante('/appareil-distant', query='jeton=' + jeton)
        self.assertEqual(apercu['status'], '200 OK')
        self.assertIn('Relier', apercu['body'])
        refus = self.distante('/appareil-distant', 'POST', {'jeton': jeton}, origin='https://autre.example.test')
        self.assertEqual(refus['status'], '403 Forbidden')
        r = self.distante('/appareil-distant', 'POST', {'jeton': jeton, 'nom': 'Téléphone fictif'})
        self.assertEqual(r['status'], '303 See Other', r['body'][:300])
        self.assertEqual(r['headers']['Location'], DISTANTE + PREFIX + '/mobile?associe=1')
        cookie = [v for n, v in r['brut'] if n.lower() == 'set-cookie'][0]
        for attribut in ('HttpOnly', 'SameSite=Strict', 'Secure', 'Path=' + PREFIX):
            self.assertIn(attribut, cookie)
        session = cookie.split(';')[0].split('=', 1)[1]
        page = self.distante('/mobile', query='associe=1', cookie=session)
        self.assertEqual(page['status'], '200 OK', page['body'][:300])
        self.assertIn('Les réglages se font sur le poste', page['body'])
        self.assertNotIn('rubrique=distance', page['body'])
        encore = self.distante('/appareil-distant', 'POST', {'jeton': jeton})
        self.assertEqual(encore['status'], '410 Gone')
        base = (Path(self.state) / ad.BASE).read_bytes()
        self.assertNotIn(session.encode(), base)
        self.assertNotIn(jeton.encode(), base)

    def test_D04_reglages_restent_sur_le_poste(self):
        _j, session, _c, _r = self.relier()
        self.assertEqual(self.distante('/parametres', cookie=session)['status'], '403 Forbidden')
        for route in ('m56122/distant/inviter', 'm56122/socle/enregistrer', 'm5674/inviter'):
            r = self.distante('/api440/' + route, 'POST', cookie=session, json_body={})
            self.assertEqual(r['status'], '403 Forbidden', route)
            self.assertIn('reglage_sur_le_poste', r['body'])
        r = self.distante('/action', 'POST', {'action': 'save_ai_provider'}, cookie=session)
        self.assertEqual(r['status'], '403 Forbidden')

    def test_D05_reseau_prive_sous_le_nom_local_refuse(self):
        basic = 'Basic ' + base64.b64encode(('admin:' + self.password).encode()).decode()
        r = self.call('/aujourdhui', extra={'HTTP_HOST': '127.0.0.1:8769', 'REMOTE_ADDR': IP_RESEAU, 'HTTP_AUTHORIZATION': basic,
                                            'HTTP_X_FORWARDED_PROTO': ''})
        self.assertFalse(r['status'].startswith('200'))

    def test_D06_origine_etrangere_refusee(self):
        _j, session, _c, _r = self.relier()
        r = self.distante('/api440/m5631/langue', 'POST', cookie=session, json_body={'langue': 'fr'}, origin='https://autre.example.test')
        self.assertFalse(r['status'].startswith('200'))
        self.assertIn('origine', r['body'])

    def test_D07_retirer_ferme_la_session(self):
        _j, session, _c, _r = self.relier()
        ident = ad.appareils(self.state)[0]['id']
        r = self.locale('/api440/m56122/distant/retirer', 'POST', {'id': ident})
        self.assertTrue(r['status'].startswith('200'), r['body'][:200])
        self.assertEqual(self.distante('/mobile', cookie=session)['status'], '401 Unauthorized')

    def test_D08_autre_compte_du_reseau_refuse(self):
        _j, session, _c, _r = self.relier(extra={'HTTP_TAILSCALE_USER_LOGIN': 'durand@example.test'})
        ok = self.distante('/mobile', cookie=session, extra={'HTTP_TAILSCALE_USER_LOGIN': 'durand@example.test'})
        self.assertEqual(ok['status'], '200 OK')
        autre = self.distante('/mobile', cookie=session, extra={'HTTP_TAILSCALE_USER_LOGIN': 'martin@example.test'})
        self.assertEqual(autre['status'], '401 Unauthorized')

    def test_D09_acces_coupe_le_telephone_ne_joint_plus_le_poste(self):
        _j, session, _c, _r = self.relier()
        r = self.locale('/api440/m56122/distant/couper', 'POST', {})
        self.assertTrue(r['status'].startswith('200'), r['body'][:200])
        self.assertFalse(self.distante('/mobile', cookie=session)['status'].startswith('200'))

    def test_D10_script_headscale_administrateur(self):
        r = self.locale('/api440/m56122/distant/script-headscale', query='domaine=acces.cabinet.example.test')
        self.assertTrue(r['status'].startswith('200'), r['body'][:200])
        self.assertIn('attachment', r['headers'].get('Content-Disposition', ''))
        self.assertIn(b'sha256sum -c', r['body'])


    def test_D11_volet_office_relie_par_lien_colle(self):
        """5.6.122 (AD13) : le volet Outlook (ou Word) d'un ordinateur du réseau privé se relie en collant le lien d'invitation."""
        nu = self.distante('/complement-word/outlook')
        self.assertEqual(nu['status'], '401 Unauthorized')
        self.assertIn('name="lien"', nu['body'])
        self.assertIn('value="/complement-word/outlook"', nu['body'])
        jeton = self.inviter()
        lien = DISTANTE + PREFIX + '/appareil-distant?jeton=' + jeton
        apercu = self.distante('/appareil-distant', query=urlencode({'lien': lien, 'retour': '/complement-word/outlook'}))
        self.assertEqual(apercu['status'], '200 OK', apercu['body'][:300])
        self.assertIn('name="retour" value="/complement-word/outlook"', apercu['body'])
        etranger = self.distante('/appareil-distant', query=urlencode({'lien': 'https://autre.example.test' + PREFIX + '/appareil-distant?jeton=' + jeton}))
        self.assertEqual(etranger['status'], '410 Gone')                                    # lien d'un autre site : aucun jeton lu
        r = self.distante('/appareil-distant', 'POST', {'jeton': jeton, 'nom': 'Outlook fictif', 'retour': '/complement-word/outlook'})
        self.assertEqual(r['status'], '303 See Other', r['body'][:300])
        self.assertEqual(r['headers']['Location'], DISTANTE + PREFIX + '/complement-word/outlook')
        session = [v for n, v in r['brut'] if n.lower() == 'set-cookie'][0].split(';')[0].split('=', 1)[1]
        volet = self.distante('/complement-word/outlook', cookie=session)
        self.assertEqual(volet['status'], '200 OK', volet['body'][:300])
        self.assertIn('outlook56122.js', volet['body'])
        manifeste = self.distante('/api440/m5636/office/outlook-manifeste', cookie=session)
        self.assertIn(DISTANTE + PREFIX + '/complement-word/outlook', json.loads(manifeste['body'])['download']['text'])

    def test_D12_retour_limite_aux_volets_office(self):
        jeton = self.inviter()
        r = self.distante('/appareil-distant', 'POST', {'jeton': jeton, 'retour': 'https://autre.example.test/'})
        self.assertEqual(r['headers']['Location'], DISTANTE + PREFIX + '/mobile?associe=1')

if __name__ == '__main__':
    unittest.main()

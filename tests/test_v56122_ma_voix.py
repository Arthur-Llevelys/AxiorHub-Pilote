"""5.6.122, lot « Ma voix » : voix de l'assistant remplacée par la voix clonée de la personne (serveur Chatterbox local).

Données fictives, aucun service réel : un FAUX serveur Chatterbox (http.server sur 127.0.0.1, port libre) imite l'API retenue
(travisvn/chatterbox-tts-api : /v1/voices, /v1/audio/speech) ; la résolution des noms est bloquée hors de localhost pendant chaque essai.
Ce que ces essais ne prouvent pas : le micro réel, MediaRecorder et la conversion en WAV dans un navigateur (banc navigateur ou essai
humain sous Edge), ni la qualité du clonage par un vrai Chatterbox.
"""
import array
import base64
import email.parser
import email.policy
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import math
from pathlib import Path
import re
import socket
import threading
import unittest
from unittest.mock import patch
import urllib.parse
import wave

from agent import config567, ma_voix56122 as MV, voice568, voix5694
from agent.common import Stop, private_json
from agent.desk import Desk
import test_agent as fixtures

ROOT = Path(__file__).resolve().parents[1]
STATIC = ROOT / 'agent' / 'static'
OWNER, AUTRE = 'avocat@example.test', 'collaboratrice@example.test'


def wav_extrait(secondes=15.0, amplitude=0.3, taux=24000, canaux=1, parole=None, carre=False):
    """Extrait fictif « parlé » : porteuse modulée (niveau de parole), ou silence après ``parole`` secondes."""
    n = int(secondes * taux)
    ech = array.array('h', bytes(2 * n))
    for i in range(n):
        t = i / taux
        if parole is not None and t > parole:
            continue
        if carre:
            ech[i] = 32767 if (i // 50) % 2 else -32767
        else:
            ech[i] = int(32767 * amplitude * math.sin(2 * math.pi * 180 * t) * (0.6 + 0.4 * math.sin(2 * math.pi * 3 * t)))
    flux = io.BytesIO()
    with wave.open(flux, 'wb') as w:
        w.setnchannels(canaux); w.setsampwidth(2); w.setframerate(taux)
        w.writeframes(ech.tobytes() if canaux == 1 else b''.join(ech[i:i + 1].tobytes() * 2 for i in range(n)))
    return flux.getvalue()


def wav_synthese():
    flux = io.BytesIO()
    with wave.open(flux, 'wb') as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000); w.writeframes(b'\x10\x00\xf0\xff' * 600)
    return flux.getvalue()


class FauxChatterbox:
    """Imite /v1/voices (liste, dépôt multipart, consultation, suppression) et /v1/audio/speech ; garde chaque requête reçue."""

    def __init__(self):
        self.voix, self.requetes = {}, []
        serveur = self

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _rendre(self, statut, corps=b'{}', kind='application/json'):
                self.send_response(statut); self.send_header('Content-Type', kind); self.send_header('Content-Length', str(len(corps)))
                self.end_headers(); self.wfile.write(corps)

            def _lire(self):
                n = int(self.headers.get('Content-Length') or 0)
                corps = self.rfile.read(n) if n else b''
                serveur.requetes.append((self.command, self.path, dict(self.headers), corps))
                return corps

            def _nom(self):
                return urllib.parse.unquote(self.path.split('/v1/voices/', 1)[1]) if '/v1/voices/' in self.path else ''

            def do_GET(self):
                self._lire()
                if self.path == '/v1/voices':
                    return self._rendre(200, json.dumps({'voices': [{'name': n} for n in serveur.voix], 'count': len(serveur.voix)}).encode())
                if self._nom() in serveur.voix:
                    return self._rendre(200, json.dumps({'name': self._nom()}).encode())
                return self._rendre(404, b'{"error":{"message":"Voice not found","type":"voice_not_found_error"}}')

            def do_DELETE(self):
                self._lire()
                if serveur.voix.pop(self._nom(), None) is None:
                    return self._rendre(404, b'{"error":{"message":"Voice not found"}}')
                return self._rendre(200, b'{"message":"deleted"}')

            def do_POST(self):
                corps = self._lire()
                if self.path == '/v1/voices':
                    message = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(
                        b'Content-Type: ' + self.headers['Content-Type'].encode() + b'\r\n\r\n' + corps)
                    champs = {p.get_param('name', header='content-disposition'): p for p in message.iter_parts()}
                    nom = champs['voice_name'].get_content().strip()
                    if nom in serveur.voix:
                        return self._rendre(409, b'{"error":{"message":"Voice already exists","type":"voice_exists_error"}}')
                    serveur.voix[nom] = {'language': champs['language'].get_content().strip(), 'octets': champs['voice_file'].get_payload(decode=True),
                                         'filename': champs['voice_file'].get_filename(), 'type': champs['voice_file'].get_content_type()}
                    return self._rendre(201, json.dumps({'name': nom}).encode())
                if self.path == '/v1/audio/speech':
                    demande = json.loads(corps)
                    if demande.get('voice') not in serveur.voix:
                        return self._rendre(404, b'{"error":{"message":"Voice not found"}}')
                    return self._rendre(200, wav_synthese(), 'audio/wav')
                return self._rendre(404)

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.url = 'http://127.0.0.1:%d' % self.httpd.server_address[1]
        self.fil = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.httpd.shutdown(); self.httpd.server_close()


def port_ferme():
    s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
    return 'http://127.0.0.1:%d' % port


_RESOUDRE = socket.getaddrinfo


def resolution_locale(host, *args, **kwargs):
    """Aucune résolution de nom hors de cette machine pendant les essais."""
    if str(host) not in ('127.0.0.1', 'localhost', '::1'):
        raise socket.gaierror('resolution bloquee pendant les essais : %s' % host)
    return _RESOUDRE(host, *args, **kwargs)


class Base(unittest.TestCase):
    def setUp(self):
        resolution = patch('socket.getaddrinfo', resolution_locale)
        resolution.start(); self.addCleanup(resolution.stop)
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.serveur = FauxChatterbox()
        self.addCleanup(self.serveur.arreter)
        self.desk = Desk(self.f.c)
        self.addCleanup(self.desk.db.close)
        self.desk.c['speech568'] = {'ma_voix_url': self.serveur.url}
        MV._DISPO.clear(); self.addCleanup(MV._DISPO.clear)
        self.extrait = wav_extrait()

    def audits(self, prefixe='ma_voix'):
        return [(a, json.loads(d)) for a, d in self.desk.db.execute("SELECT action, data FROM audit WHERE action LIKE ? ORDER BY id", (prefixe + '%',))]

    def deposer(self, owner=OWNER, version=0, octets=None):
        return MV.enregistrer(self.desk, owner, True, base64.b64encode(octets or self.extrait).decode(), version)


# ================================================================ contrôle de l'extrait
class Controle(unittest.TestCase):
    def test_extrait_correct_mesure(self):
        m = MV.analyser(wav_extrait(15))
        self.assertEqual(m['duree'], 15.0)
        self.assertGreater(m['niveau_db'], -38); self.assertGreater(m['activite'], 0.9); self.assertEqual(m['saturation'], 0)

    def test_refus_explicites(self):
        for octets, code in ((wav_extrait(5), 'ma_voix_trop_courte'), (wav_extrait(31.5), 'ma_voix_trop_longue'),
                             (wav_extrait(15, amplitude=0.004), 'ma_voix_trop_faible'), (wav_extrait(12, carre=True), 'ma_voix_saturee'),
                             (wav_extrait(15, parole=3), 'ma_voix_silence'), (wav_extrait(15, taux=16000), 'ma_voix_format_invalide'),
                             (wav_extrait(11, canaux=2), 'ma_voix_format_invalide'), (b'ID3' + b'\x00' * 5000, 'ma_voix_format_invalide'),
                             (b'RIFF\x00\x00\x00\x00WAVEfmt ', 'ma_voix_format_invalide')):
            with self.subTest(code=code):
                with self.assertRaises(Stop) as ctx:
                    MV.analyser(octets)
                self.assertEqual(str(ctx.exception).split(':')[0], code)
                self.assertIn(code, MV.MESSAGES)

    def test_bornes(self):
        self.assertEqual((MV.DUREE_MIN, MV.DUREE_MAX, MV.TAUX), (10.0, 30.0, 24000))
        MV.analyser(wav_extrait(10.0)); MV.analyser(wav_extrait(30.5))


# ================================================================ accord, enregistrement, envoi au serveur local
class Enregistrement(Base):
    def test_sans_accord_rien_n_est_ecrit_ni_envoye(self):
        for accord in (False, None, 'oui', 1):
            with self.subTest(accord=accord):
                with self.assertRaises(Stop) as ctx:
                    MV.enregistrer(self.desk, OWNER, accord, base64.b64encode(self.extrait).decode())
                self.assertEqual(str(ctx.exception), 'ma_voix_accord_requis')
        self.assertFalse((Path(self.desk.c['state_dir']) / 'ma-voix56122').exists())
        self.assertEqual(self.serveur.requetes, [])

    def test_extrait_garde_en_local_puis_envoye_sous_un_nom_neutre(self):
        out = self.deposer()
        self.assertTrue(out['presente']); self.assertEqual(out['serveur'], 'envoyee'); self.assertFalse(out['actif'])
        fichiers = list((Path(self.desk.c['state_dir']) / 'ma-voix56122').iterdir())
        self.assertEqual(len(fichiers), 1)
        self.assertEqual(fichiers[0].read_bytes(), self.extrait)
        self.assertNotIn('avocat', fichiers[0].name)
        nom = MV.nom_serveur(self.desk, OWNER)
        self.assertRegex(nom, r'^axiorhub-[0-9a-f]{20}$')
        self.assertEqual(list(self.serveur.voix), [nom])
        recu = self.serveur.voix[nom]
        self.assertEqual((recu['octets'], recu['language'], recu['type']), (self.extrait, 'fr', 'audio/wav'))
        for methode, chemin, entetes, corps in self.serveur.requetes:   # rien du compte ne part vers le serveur
            self.assertNotIn(b'avocat', corps); self.assertNotIn('avocat', chemin); self.assertNotIn('example.test', json.dumps(entetes))
        audit = self.audits()
        self.assertEqual([a for a, _ in audit], ['ma_voix_enregistree', 'ma_voix_envoyee'])
        brut = json.dumps([d for _, d in audit])
        self.assertLess(len(brut), 600)                                                              # aucun contenu audio au journal
        self.assertNotIn(base64.b64encode(self.extrait[:300]).decode()[:40], brut)
        self.assertEqual(audit[0][1]['accord_version'], MV.ACCORD_VERSION)

    def test_un_seul_extrait_par_compte_remplace_partout(self):
        self.deposer()
        with self.assertRaises(Stop) as ctx:
            self.deposer(version=0, octets=wav_extrait(12))                                          # page périmée
        self.assertEqual(str(ctx.exception), 'ma_voix_modifiee_recharger')
        second = wav_extrait(12, amplitude=0.25)
        out = self.deposer(version=1, octets=second)
        self.assertEqual(out['version'], 2)
        nom = MV.nom_serveur(self.desk, OWNER)
        self.assertEqual(list(self.serveur.voix), [nom]); self.assertEqual(self.serveur.voix[nom]['octets'], second)
        self.assertEqual([p.read_bytes() for p in (Path(self.desk.c['state_dir']) / 'ma-voix56122').iterdir()], [second])
        self.assertIn(('DELETE', '/v1/voices/' + nom), [(m, c) for m, c, _, _ in self.serveur.requetes])

    def test_serveur_arrete_extrait_garde_et_envoi_relance(self):
        self.desk.c['speech568']['ma_voix_url'] = port_ferme()
        out = self.deposer()
        self.assertTrue(out['presente']); self.assertEqual(out['serveur'], 'non_envoyee')
        self.assertIn('n’a pas pu être envoyé', out['message'])
        with self.assertRaises(Stop) as ctx:
            MV.activer(self.desk, OWNER, True)
        self.assertEqual(str(ctx.exception), 'ma_voix_non_envoyee')
        self.desk.c['speech568']['ma_voix_url'] = self.serveur.url
        MV.envoyer(self.desk, OWNER)
        self.assertEqual(MV.etat(self.desk, OWNER)['serveur'], 'envoyee')
        self.assertEqual(len(self.serveur.voix), 1)

    def test_adresse_locale_seulement(self):
        for adresse in ('http://8.8.8.8:4123', 'https://chatterbox.example.test', 'http://chatterbox.example.test:4123'):
            with self.subTest(adresse=adresse):
                self.desk.c['speech568']['ma_voix_url'] = adresse
                with patch('urllib.request.OpenerDirector.open') as ouvrir:
                    out = self.deposer(version=MV.etat(self.desk, OWNER)['version'])
                ouvrir.assert_not_called()
                self.assertEqual(out['serveur'], 'non_envoyee')
                self.assertEqual(out['erreur'], 'ma_voix_serveur_non_local')
        with self.assertRaises(Stop):
            config567._validate('local_url', 'http://8.8.8.8:4123', 'speech568.ma_voix_url')
        champ = config567.INDEX['speech568.ma_voix_url']
        self.assertEqual((champ[2], champ[3], champ[4]), ('local_url', 'http://127.0.0.1:4123', 'Synthèse vocale'))

    def test_chaque_compte_sa_voix(self):
        self.deposer()
        MV.activer(self.desk, OWNER, True)
        self.assertIsNotNone(MV.active(self.desk, OWNER))
        self.assertIsNone(MV.active(self.desk, AUTRE))
        self.assertFalse(MV.etat(self.desk, AUTRE)['presente'])
        with self.assertRaises(Stop):
            MV.extrait(self.desk, AUTRE)
        self.assertNotEqual(MV.nom_serveur(self.desk, OWNER), MV.nom_serveur(self.desk, AUTRE))
        self.assertEqual(MV.extrait(self.desk, OWNER), self.extrait)


# ================================================================ lecture avec la voix du compte, repli annoncé une fois
class Lecture(Base):
    def setUp(self):
        super().setUp()
        self.deposer()
        MV.activer(self.desk, OWNER, True)

    def test_lecture_par_le_serveur_local_avec_la_voix_du_compte(self):
        prep = voix5694.preparer(self.desk, 'Me DURAND plaide demain.', OWNER)
        self.assertFalse(prep['browser']); self.assertEqual(prep['provider'], 'ma_voix'); self.assertTrue(prep['ma_voix'])
        self.assertEqual(prep['note_voix'], '')
        son = voice568.speech(self.desk, 'Me DURAND plaide demain.', OWNER)
        self.assertEqual(son, wav_synthese())
        demande = json.loads([c for m, p, _, c in self.serveur.requetes if p == '/v1/audio/speech'][-1])
        self.assertEqual(demande['voice'], MV.nom_serveur(self.desk, OWNER))
        self.assertEqual(demande['input'], 'Maître DURAND plaide demain.')                               # texte développé, comme les voix locales
        audit = [json.loads(r[0]) for r in self.desk.db.execute("SELECT data FROM audit WHERE action='synthese_vocale'")]
        self.assertEqual(audit[-1]['provider'], 'ma_voix'); self.assertNotIn('DURAND', json.dumps(audit))
        self.assertTrue(MV._cache(self.desk, OWNER).is_dir())
        # l'autre compte garde la voix habituelle
        self.assertTrue(voix5694.preparer(self.desk, 'Bonjour.', AUTRE)['browser'])

    def test_serveur_arrete_voix_habituelle_annoncee_une_fois(self):
        self.desk.c['speech568']['ma_voix_url'] = port_ferme()
        MV._DISPO.clear()
        prep = voix5694.preparer(self.desk, 'Bonjour.', OWNER)
        self.assertTrue(prep['browser']); self.assertEqual(prep['provider'], 'brindille'); self.assertFalse(prep['ma_voix'])
        self.assertIn('ne répond pas', prep['note_voix'])
        MV._DISPO.clear()
        self.assertNotIn('Chatterbox', voix5694.preparer(self.desk, 'Bonjour.', OWNER)['note_voix'])   # annoncé une seule fois
        with patch('agent.assistant567.speech', return_value=wav_synthese()) as locale:
            self.assertEqual(voice568.speech(self.desk, 'Bonjour.', OWNER), wav_synthese())
        locale.assert_called_once()                                                                   # voix locale habituelle du serveur
        repli = voix5694.dernier_repli(self.desk, OWNER)
        self.assertEqual((repli['requested'], repli['provider']), ('ma_voix', 'espeak'))
        self.assertIn('Chatterbox', repli['message'])
        self.assertEqual([a for a, _ in self.audits('ma_voix_repli')], ['ma_voix_repli'])
        # retour du serveur : sa voix reprend, la panne est oubliée (une nouvelle panne sera de nouveau annoncée)
        self.desk.c['speech568']['ma_voix_url'] = self.serveur.url
        MV._DISPO.clear()
        prep = voix5694.preparer(self.desk, 'Bonjour.', OWNER)
        self.assertFalse(prep['browser']); self.assertEqual(prep['provider'], 'ma_voix')
        self.assertIsNone(MV.etat(self.desk, OWNER)['panne'])

    def test_desactiver_rend_la_voix_habituelle(self):
        MV.activer(self.desk, OWNER, False)
        self.assertIsNone(MV.active(self.desk, OWNER))
        self.assertTrue(voix5694.preparer(self.desk, 'Bonjour.', OWNER)['browser'])

    def test_tester_ma_voix(self):
        self.assertEqual(MV.tester(self.desk, OWNER), wav_synthese())
        self.assertEqual(self.audits('ma_voix_essai')[0][1]['octets'], len(wav_synthese()))
        self.serveur.voix.clear()                                                                     # serveur réinstallé
        with self.assertRaises(Stop) as ctx:
            MV.tester(self.desk, OWNER)
        self.assertEqual(str(ctx.exception), 'ma_voix_introuvable_serveur')
        self.assertEqual(MV.etat(self.desk, OWNER)['serveur'], 'non_envoyee')
        self.assertIsNone(MV.active(self.desk, OWNER))


# ================================================================ suppression
class Suppression(Base):
    def test_supprimer_efface_partout(self):
        self.deposer(); MV.activer(self.desk, OWNER, True)
        voice568.speech(self.desk, 'Bonjour.', OWNER)
        self.assertTrue(MV._cache(self.desk, OWNER).is_dir())
        out = MV.supprimer(self.desk, OWNER)
        self.assertFalse(out['presente']); self.assertFalse(out['actif']); self.assertEqual(out['suppression_en_attente'], '')
        self.assertEqual(list((Path(self.desk.c['state_dir']) / 'ma-voix56122').iterdir()), [])
        self.assertFalse(MV._cache(self.desk, OWNER).exists())
        self.assertEqual(self.serveur.voix, {})
        self.assertIsNone(MV.active(self.desk, OWNER))
        self.assertEqual(self.audits('ma_voix_supprimee')[0][1]['serveur'], 'effacee')

    def test_serveur_arrete_suppression_a_terminer(self):
        self.deposer()
        url = self.serveur.url
        self.desk.c['speech568']['ma_voix_url'] = port_ferme()
        out = MV.supprimer(self.desk, OWNER)
        self.assertFalse(out['presente'])
        nom = MV.nom_serveur(self.desk, OWNER)
        self.assertEqual(out['suppression_en_attente'], nom); self.assertIn(nom, out['message'])
        self.assertEqual(list((Path(self.desk.c['state_dir']) / 'ma-voix56122').iterdir()), [])
        self.desk.c['speech568']['ma_voix_url'] = url
        out = MV.supprimer(self.desk, OWNER)
        self.assertEqual(out['suppression_en_attente'], '')
        self.assertEqual(self.serveur.voix, {})


# ================================================================ pile web : page, routes, droits, script
class Application(unittest.TestCase):
    ORIGIN = 'https://cabinet.example.test'

    def setUp(self):
        from agent.web import App
        resolution = patch('socket.getaddrinfo', resolution_locale)
        resolution.start(); self.addCleanup(resolution.stop)
        self.f = fixtures.EngineTests(methodName='test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        self.serveur = FauxChatterbox()
        self.addCleanup(self.serveur.arreter)
        MV._DISPO.clear(); self.addCleanup(MV._DISPO.clear)
        self.f.c.setdefault('speech568', {})['ma_voix_url'] = self.serveur.url
        self.config = self.f.base / 'config.json'
        private_json(self.config, self.f.c)
        self.auth = self.f.base / 'auth.json'
        sel = 'aa' * 16
        self.secret = 'password-test-only-long'
        private_json(self.auth, {'username': 'admin', 'salt': sel, 'hash': hashlib.scrypt(self.secret.encode(), salt=bytes.fromhex(sel), n=16384, r=8, p=1).hex(),
                                 'origin': self.ORIGIN, 'prefix': '/agent-courriel', 'csrf': 'test-csrf'})
        self.app = App(str(self.config), str(self.auth))

    def requete(self, chemin, methode='GET', corps=None, requete='', csrf='test-csrf'):
        donnees = json.dumps(corps or {}).encode()
        env = {'REQUEST_METHOD': methode, 'PATH_INFO': '/agent-courriel' + chemin, 'QUERY_STRING': requete, 'HTTP_HOST': 'cabinet.example.test',
               'HTTP_X_FORWARDED_PROTO': 'https', 'wsgi.url_scheme': 'http', 'wsgi.input': io.BytesIO(donnees), 'CONTENT_LENGTH': str(len(donnees)),
               'CONTENT_TYPE': 'application/json', 'HTTP_AUTHORIZATION': 'Basic ' + base64.b64encode(('admin:' + self.secret).encode()).decode(),
               'HTTP_ORIGIN': self.ORIGIN, 'HTTP_X_CSRF_TOKEN': csrf}
        sortie = {}

        def debut(statut, entetes):
            sortie.update(status=statut, headers=dict(entetes))
        sortie['body'] = b''.join(self.app(env, debut))
        return sortie

    def section(self):
        page = self.requete('/parametres', requete='rubrique=voix')
        self.assertTrue(page['status'].startswith('200'), page['status'])
        html = page['body'].decode('utf-8')
        m = re.search(r'<section class="v94-voix v122-ma-voix".*?</section>', html, re.S)
        self.assertIsNotNone(m)
        return html, m.group(0)

    def test_page_accord_texte_et_script(self):
        html, section = self.section()
        for point in MV.ACCORD + (MV.ACCORD_CASE,):
            self.assertIn(point.replace('’', '’'), section.replace('&#x27;', "'"))
        self.assertIn('data-v122-accord', section); self.assertIn('data-v122-commencer disabled', section)
        self.assertIn('DURAND contre MARTIN', section)
        self.assertNotIn('type="file"', section)                                                     # aucun fichier choisi : le micro seulement
        self.assertNotIn('style=', section)
        self.assertIn('/static/v56122-ma-voix.js', html)
        self.assertIn('Ma voix (voix clonée)', html)

    def test_routes_enregistrer_ecouter_activer_supprimer(self):
        extrait = wav_extrait(12)
        refus = self.requete('/api440/m5689/voix/ma-voix/enregistrer', 'POST', {'accord': False, 'donnees': base64.b64encode(extrait).decode()})
        self.assertTrue(refus['status'].startswith('400')); self.assertEqual(json.loads(refus['body'])['error'], 'ma_voix_accord_requis')
        sans_jeton = self.requete('/api440/m5689/voix/ma-voix/enregistrer', 'POST', {'accord': True, 'donnees': base64.b64encode(extrait).decode()}, csrf='faux')
        self.assertTrue(sans_jeton['status'].startswith('403'))
        self.assertEqual(self.serveur.voix, {})
        ok = self.requete('/api440/m5689/voix/ma-voix/enregistrer', 'POST', {'accord': True, 'donnees': base64.b64encode(extrait).decode(), 'version': 0})
        self.assertTrue(ok['status'].startswith('200'), ok['body']); self.assertEqual(json.loads(ok['body'])['serveur'], 'envoyee')
        son = self.requete('/api440/m5689/voix/ma-voix/extrait')
        self.assertTrue(son['status'].startswith('200')); self.assertEqual(son['body'], extrait)
        self.assertEqual(son['headers']['Content-Type'], 'audio/wav'); self.assertIn('no-store', son['headers']['Cache-Control'])
        act = self.requete('/api440/m5689/voix/ma-voix/activer', 'POST', {'actif': True})
        self.assertTrue(json.loads(act['body'])['actif'])
        essai = self.requete('/api440/m5689/voix/ma-voix/tester', 'POST', {})
        self.assertTrue(essai['status'].startswith('200')); self.assertEqual(essai['body'], wav_synthese())
        verif = json.loads(self.requete('/api440/m5689/voix/ma-voix/serveur')['body'])
        self.assertTrue(verif['ok'])
        _, section = self.section()
        self.assertIn('Utilisée par l’assistant', section); self.assertIn('data-v122-activer checked', section)
        sup = self.requete('/api440/m5689/voix/ma-voix/supprimer', 'POST', {})
        self.assertFalse(json.loads(sup['body'])['presente']); self.assertEqual(self.serveur.voix, {})
        self.assertTrue(self.requete('/api440/m5689/voix/ma-voix/extrait')['status'].startswith('404'))

    def test_script_servi_sans_ressource_externe_ni_html_injecte(self):
        r = self.requete('/static/v56122-ma-voix.js', requete='v=9.9.99')
        self.assertTrue(r['status'].startswith('200')); self.assertTrue(r['headers']['Content-Type'].startswith('text/javascript'))
        texte = (STATIC / 'v56122-ma-voix.js').read_text(encoding='utf-8')
        self.assertEqual(re.findall(r'https?://|//cdn', texte), [])
        self.assertNotIn('innerHTML', texte); self.assertNotIn('.style', texte); self.assertNotIn('type="file"', texte)
        self.assertNotIn('\r', texte)


class Roles(unittest.TestCase):
    def test_chacun_pour_son_compte(self):
        from agent import voix_web5694
        for route in MV.ROUTES:
            for role in ('administrateur', 'avocat', 'assistant'):
                self.assertTrue(voix_web5694.allowed(role, route))
            self.assertFalse(voix_web5694.allowed('client', route))



class IntegrationCabinet(unittest.TestCase):
    """5.6.122 (intégration) : l'extrait n'entre pas dans les sauvegardes ; sa propre voix n'est jamais robotisée."""

    def test_extrait_hors_des_sauvegardes(self):
        from agent import sauvegarde5688
        self.assertIn('ma-voix56122', sauvegarde5688.EXCLUS_DOSSIERS)

    def test_pas_d_effet_robot_sur_sa_propre_voix(self):
        source = (Path(__file__).resolve().parents[1] / 'agent' / 'voix5694.py').read_text(encoding='utf-8')
        self.assertIn("'robot': plan_voix['robot'] and not (mienne and mienne['prete'])", source)

if __name__ == '__main__':
    unittest.main()

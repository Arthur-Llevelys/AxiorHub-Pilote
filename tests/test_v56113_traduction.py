"""5.6.113, lot 10 : « Traduction en direct (essai) » avec PolyTalk — désactivée par défaut, page masquée, réglage réservé à
l'administrateur, AxiorHub seul client de PolyTalk (WebSocket sur 127.0.0.1, simulée ici par une paire de sockets : aucune connexion
réelle), trace bilingue rangée dans le dossier avec ses droits, installation par commande d'administration seulement.

Données fictives (DURAND, MARTIN, DOS-001, DOS-002) ; aucun réseau, aucun conteneur.
"""
import base64
import hashlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import socket
import struct
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from agent import dictee56110, membres5650, traduction56113 as T
from agent.common import Stop
from test_v56109_historique import ADMIN, Base, DURAND, MARTIN, PREFIX
import test_v510 as t510

ROOT = Path(__file__).resolve().parents[1]


def wav(secondes=1.0):
    n = int(secondes * dictee56110.TAUX)
    return dictee56110.wav(b''.join(struct.pack('<h', int(6000 * math.sin(i / 7))) for i in range(n)))


class FauxPolyTalk:
    """Serveur WebSocket minimal sur une paire de sockets : vérifie la poignée de main et les trames masquées, rend des messages comme PolyTalk."""

    def __init__(self, messages=None, fermer=True):
        self.messages = messages if messages is not None else [
            {'type': 'pipeline_status', 'stage': 'server_connected', 'status': 'done'},
            {'type': 'transcription', 'transcript': 'Bonjour Maître', 'is_partial': True},
            {'type': 'transcription', 'transcript': 'Bonjour Maître DURAND', 'is_partial': False},
            {'type': 'translation', 'translated_text': 'Hello Counsel DURAND'}, {'type': 'tts', 'audio_url': '/media/x.wav'}, {'type': 'complete'}]
        self.requete, self.audio, self.textes = '', b'', []
        self.fermer, self.fin = fermer, threading.Event()        # fermer=False : la connexion reste ouverte (ni « complete » ni fermeture)

    def connecter(self, adresse, timeout=None):
        assert adresse[0] == '127.0.0.1'
        client, serveur = socket.socketpair()
        client.settimeout(5)
        threading.Thread(target=self._servir, args=(serveur,), daemon=True).start()
        return client

    def _lire(self, s, n, tampon):
        while len(tampon[0]) < n:
            tampon[0] += s.recv(65536)
        out, tampon[0] = tampon[0][:n], tampon[0][n:]
        return out

    def _servir(self, s):
        donnees = b''
        while b'\r\n\r\n' not in donnees:
            donnees += s.recv(4096)
        tete, reste = donnees.split(b'\r\n\r\n', 1)
        self.requete = tete.decode()
        cle = next(l.split(':', 1)[1].strip() for l in self.requete.split('\r\n') if l.lower().startswith('sec-websocket-key'))
        accept = base64.b64encode(hashlib.sha1((cle + T.GUID).encode()).digest()).decode()
        s.sendall(('HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: %s\r\n\r\n' % accept).encode())
        tampon = [reste]
        while True:
            b1, b2 = self._lire(s, 2, tampon)
            assert b2 & 0x80, 'trame client non masquée'
            n = b2 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._lire(s, 2, tampon))[0]
            masque = self._lire(s, 4, tampon)
            charge = bytes(c ^ masque[i % 4] for i, c in enumerate(self._lire(s, n, tampon)))
            if b1 & 0x0F == 0x2:
                self.audio += charge
            elif b1 & 0x0F == 0x1:
                self.textes.append(json.loads(charge))
                break
        try:
            for m in self.messages:
                if isinstance(m, (int, float)):                 # pause
                    time.sleep(m)
                    continue
                if isinstance(m, bytes):                        # trame brute (fragment, ping…)
                    s.sendall(m)
                    continue
                corps = json.dumps(m).encode()
                s.sendall(bytes([0x81, len(corps)]) + corps if len(corps) < 126 else bytes([0x81, 126]) + struct.pack('>H', len(corps)) + corps)
            if not self.fermer:
                self.fin.wait(10)
            s.sendall(bytes([0x88, 0]))
            # fermeture propre : lire ce que le client envoie encore (pong, fermeture) jusqu'à ce qu'il ferme ; sinon, sous Windows,
            # fermer avec des données non lues remet la connexion à zéro avant que le client ait tout lu
            s.shutdown(socket.SHUT_WR)
            s.settimeout(5)
            while s.recv(65536):
                pass
        except OSError:
            pass
        s.close()


class Commun(Base):
    def setUp(self):
        super().setUp()
        T.ensure_schema(self.d)
        dossier = tempfile.mkdtemp()
        self.etat = Path(dossier) / 'polytalk.json'
        patcher = patch.dict(os.environ, {'AXIORHUB_POLYTALK_ETAT': str(self.etat)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(membres5650.clear)

    def installer(self, port=9100):
        self.etat.write_text(json.dumps({'port': port, 'revision': 'abc123', 'installe_le': '2026-11-28'}), encoding='utf-8')

    def activer(self):
        self.installer()
        return T.regler(self.d, ADMIN, True, T.reglage(self.d)['revision'])

    def post(self, route, data, qui=DURAND, csrf='test-csrf'):
        raw = json.dumps(data).encode()
        env = {'REQUEST_METHOD': 'POST', 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': csrf, 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        out = T.api(env, self.d, self.auth, PREFIX, T.PREFIXE + route, {}, 'POST')
        out['json'] = json.loads(out['body'])
        return out


class Activation(Commun):
    def test_desactivee_par_defaut_et_page_masquee(self):
        self.assertFalse(T.active(self.d))
        with self.assertRaisesRegex(Stop, 'introuvable'):
            T.page_html(self.d, self.auth, PREFIX, {}, {})
        self.installer()
        self.assertTrue(T.active(self.d))                                        # 5.6.123 : activée par défaut dès l'installation
        self.d.setting(T.CLE_REGLAGE, {'actif': False, 'revision': 1})           # désactivée par l'administrateur : page et routes fermées
        self.assertFalse(T.active(self.d))
        out = self.post('phrase', {'seance': 'a' * 24, 'source': 'fr', 'cible': 'en', 'donnees': base64.b64encode(wav()).decode()})
        self.assertEqual(out['status'], '404 Not Found')
        from agent import fonctions5631
        with patch('agent.traduction56113.active_contexte', return_value=False):
            self.assertFalse(fonctions5631.visible('administrateur', '/traduction-directe'))
            self.assertFalse(fonctions5631.visible('avocat', '/traduction-directe'))
        with patch('agent.traduction56113.active_contexte', return_value=True):
            self.assertTrue(fonctions5631.visible('avocat', '/traduction-directe'))

    def test_seul_l_administrateur_active_et_seulement_si_installe(self):
        self.assertFalse(T.allowed('avocat', 'POST', T.PREFIXE + 'reglage'))
        self.assertEqual(self.post('reglage', {'actif': True, 'revision': 0}, qui=DURAND)['status'], '403 Forbidden')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            T.regler(self.d, MARTIN, True, 0)
        self.assertEqual(self.post('reglage', {'actif': True, 'revision': 0}, qui=ADMIN)['json']['error'], 'non_installe')
        self.installer()
        self.assertEqual(self.post('reglage', {'actif': '1', 'revision': '0'}, qui=ADMIN)['status'], '200 OK')
        self.assertTrue(T.active(self.d))
        self.assertEqual(self.post('reglage', {'actif': False, 'revision': 0}, qui=ADMIN)['status'], '409 Conflict')
        self.assertIn('Activer la page', T.reglage_html(self.d, 'administrateur'))
        self.assertNotIn('<form', T.reglage_html(self.d, 'avocat'))
        self.etat.write_text('{"port": 80}', encoding='utf-8')                     # état abîmé ou port réservé : fermé
        self.assertFalse(T.active(self.d))

    def test_tester_par_le_client_local(self):
        self.installer(9107)
        appels = []
        out = T.tester(self.d, ADMIN, ouvrir=lambda m, chemin: appels.append((m, chemin)) or {'status': 'healthy', 'version': '1.0'})
        self.assertTrue(out['ok'])
        self.assertEqual(appels, [('GET', '/api/health')])
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            T.tester(self.d, DURAND)


class Relais(Commun):
    def test_phrase_relayee_par_la_websocket_locale(self):
        self.activer()
        faux = FauxPolyTalk()
        raw = wav(1.0)
        out = T.phrase(self.d, DURAND, 'b' * 24, 'fr', 'en', base64.b64encode(raw).decode(), informes=True, connecter=faux.connecter)
        self.assertEqual(out, {'texte': 'Bonjour Maître DURAND', 'traduction': 'Hello Counsel DURAND'})
        self.assertIn('GET /api/ws/translate?source_language=fr&target_language=en&mode=live HTTP/1.1', faux.requete)
        self.assertIn('Origin: http://127.0.0.1:9100', faux.requete)
        self.assertEqual(faux.audio, dictee56110.lire_wav(raw))                     # PCM 16 bits envoyé tel quel
        self.assertEqual(faux.textes, [{'type': 'end'}])
        lignes = T.seance_lignes(self.d, DURAND, 'b' * 24)
        self.assertEqual([(x['texte'], x['traduction']) for x in lignes], [('Bonjour Maître DURAND', 'Hello Counsel DURAND')])
        self.assertEqual(T.seance_lignes(self.d, MARTIN, 'b' * 24), [])              # séance privée

    def test_refus_avant_tout_envoi(self):
        self.activer()
        for source, cible, code in (('fr', 'fr', 'langues_identiques'), ('fr', 'xx', 'langue_inconnue')):
            with self.assertRaisesRegex(Stop, code):
                T.phrase(self.d, DURAND, 'c' * 24, source, cible, base64.b64encode(wav()).decode(), informes=True, connecter=lambda *a, **k: self.fail('connexion'))
        with self.assertRaisesRegex(Stop, 'phrase_invalide'):
            T.phrase(self.d, DURAND, 'c' * 24, 'fr', 'en', base64.b64encode(wav(16)).decode(), informes=True, connecter=lambda *a, **k: self.fail('connexion'))
        erreur = FauxPolyTalk([{'type': 'error', 'error': 'refus'}])
        with self.assertRaisesRegex(Stop, 'polytalk_erreur'):
            T.phrase(self.d, DURAND, 'c' * 24, 'fr', 'en', base64.b64encode(wav()).decode(), informes=True, connecter=erreur.connecter)

        def injoignable(*a, **k):
            raise ConnectionRefusedError()
        with self.assertRaisesRegex(Stop, 'polytalk_injoignable'):
            T.phrase(self.d, DURAND, 'c' * 24, 'fr', 'en', base64.b64encode(wav()).decode(), informes=True, connecter=injoignable)

    def _phrase(self, faux, seance='e' * 24):
        debut = time.monotonic()
        try:
            return T.phrase(self.d, DURAND, seance, 'fr', 'en', base64.b64encode(wav()).decode(), informes=True, connecter=faux.connecter), time.monotonic() - debut
        finally:
            faux.fin.set()

    def test_fin_des_que_les_deux_textes_sont_la_sans_complete(self):
        self.activer()
        faux = FauxPolyTalk([{'type': 'transcription', 'transcript': 'Bonjour Maître', 'is_partial': True},
                             {'type': 'transcription', 'transcript': 'Bonjour Maître DURAND', 'is_partial': False},
                             {'type': 'translation', 'translated_text': 'Hello Counsel DURAND'}], fermer=False)
        with patch.object(T, 'DELAI_S', 3):
            out, duree = self._phrase(faux)
        self.assertEqual(out, {'texte': 'Bonjour Maître DURAND', 'traduction': 'Hello Counsel DURAND'})
        self.assertLess(duree, 2)                                                    # sans attendre « complete » ni l'échéance

    def test_echeance_rend_le_resultat_partiel(self):
        self.activer()
        faux = FauxPolyTalk([{'type': 'transcription', 'transcript': 'Bonjour Maître DURAND', 'is_partial': False}], fermer=False)
        with patch.object(T, 'DELAI_S', 0.5):
            out, _ = self._phrase(faux)
        self.assertEqual(out, {'texte': 'Bonjour Maître DURAND', 'traduction': ''})  # la transcription n'est pas perdue
        with patch.object(T, 'DELAI_S', 0.5), self.assertRaisesRegex(Stop, 'polytalk_delai'):
            self._phrase(FauxPolyTalk([], fermer=False), 'f' * 24)                   # rien reçu : délai dépassé

    def test_echeance_globale_meme_si_des_trames_arrivent_sans_fin(self):
        self.activer()
        bavard = []
        for _ in range(15):                                                          # 3 s de trames d'état et de ping
            bavard += [0.2, {'type': 'pipeline_status', 'stage': 'stt', 'status': 'running'}, bytes([0x89, 0])]
        faux = FauxPolyTalk([{'type': 'transcription', 'transcript': 'Bonjour', 'is_partial': False}] + bavard)
        with patch.object(T, 'DELAI_S', 0.6):
            out, duree = self._phrase(faux)
        self.assertEqual(out['texte'], 'Bonjour')
        self.assertLess(duree, 2)                                                    # le délai ne repart pas à chaque trame

    def test_message_fragmente_reassemble(self):
        self.activer()
        corps = json.dumps({'type': 'translation', 'translated_text': 'Hello Counsel DURAND'}).encode()
        milieu = len(corps) // 2
        faux = FauxPolyTalk([{'type': 'transcription', 'transcript': 'Bonjour Maître DURAND', 'is_partial': False},
                             bytes([0x01, milieu]) + corps[:milieu],                 # texte, FIN=0
                             bytes([0x89, 0]),                                       # ping intercalé
                             bytes([0x80, len(corps) - milieu]) + corps[milieu:],    # continuation, FIN=1
                             {'type': 'complete'}])
        out, _ = self._phrase(faux)
        self.assertEqual(out, {'texte': 'Bonjour Maître DURAND', 'traduction': 'Hello Counsel DURAND'})

    def test_participants_informes_obligatoire_au_lancement(self):
        self.activer()
        with self.assertRaisesRegex(Stop, 'participants_non_informes'):
            T.phrase(self.d, DURAND, 'g' * 24, 'fr', 'en', base64.b64encode(wav()).decode(), connecter=lambda *a, **k: self.fail('connexion'))
        html = T.page_html(self.d, {}, '/p', {}, {})
        self.assertIn('data-t113-parler disabled>Parler', html)
        self.assertIn('article 226-1 du Code pénal', html)
        self.assertIn('data-t113-informes', html)
        js = (ROOT / 'agent' / 'static' / 'v56113-traduction.js').read_text(encoding='utf-8')
        self.assertIn("informes: !!(informes && informes.checked)", js)

    def test_aucune_connexion_reelle_par_defaut_dans_le_code(self):
        source = (ROOT / 'agent' / 'traduction56113.py').read_text(encoding='utf-8')
        self.assertIn("('127.0.0.1', port)", source)
        self.assertNotIn('0.0.0.0', source)
        js = (ROOT / 'agent' / 'static' / 'v56113-traduction.js').read_text(encoding='utf-8')
        self.assertNotIn('WebSocket', js)                                           # le navigateur ne parle jamais à PolyTalk
        self.assertNotIn('innerHTML', js)


class Trace(Commun):
    def seance(self, seance='d' * 24, qui=DURAND):
        faux = FauxPolyTalk()
        T.phrase(self.d, qui, seance, 'fr', 'en', base64.b64encode(wav()).decode(), informes=True, connecter=faux.connecter)
        return seance

    def test_trace_bilingue_rangee_avec_droits_et_sans_doublon(self):
        self.activer()
        sid = self.seance()
        docs = t510.FakeDocs({})
        with self.assertRaisesRegex(Stop, 'dossier_inconnu'):
            T.ranger(self.d, DURAND, sid, 'DOS-999', 'cle-t113-0001', client=docs)
        membres5650.set_reserve(self.state, 'DOS-002', [MARTIN[0]])
        with self.assertRaisesRegex(Stop, 'dossier_inconnu'):
            T.ranger(self.d, DURAND, sid, 'DOS-002', 'cle-t113-0002', client=docs)       # dossier réservé : refus neutre
        membres5650.set_reserve(self.state, 'DOS-002', [])
        out = T.ranger(self.d, DURAND, sid, 'DOS-001', 'cle-t113-0003', client=docs)
        self.assertEqual(out['phrases'], 1)
        self.assertEqual(len(docs.files), 1)
        chemin = next(iter(docs.files))
        self.assertIn('Trace bilingue', chemin)
        self.assertEqual(T.seance_lignes(self.d, DURAND, sid), [])                    # phrases effacées après le rangement
        again = T.ranger(self.d, DURAND, sid, 'DOS-001', 'cle-t113-0004', client=docs)
        self.assertTrue(again['deja_range'])
        self.assertEqual(len(docs.files), 1)
        vide = self.post('ranger', {'seance': 'e' * 24, 'dossier': 'DOS-001', 'cle': 'cle-t113-0005'})
        self.assertEqual(vide['json']['error'], 'seance_vide')

    def _anciennes(self):
        from datetime import datetime, timedelta, timezone
        vieille = (datetime.now(timezone.utc) - timedelta(hours=25)).isoformat(timespec='seconds')
        recente = datetime.now(timezone.utc).isoformat(timespec='seconds')
        for quand, texte in ((vieille, 'Phrase ancienne'), (recente, 'Phrase récente')):
            self.d.db.execute('INSERT INTO traduction56113_lignes(seance,owner,source,cible,texte,traduction,created) VALUES(?,?,?,?,?,?,?)',
                              ('f' * 24, DURAND[0], 'fr', 'en', texte, 'Translation', quand))
        self.d.db.commit()

    def textes(self):
        return sorted(r[0] for r in self.d.db.execute('SELECT texte FROM traduction56113_lignes'))

    def test_phrases_de_plus_de_24_h_jamais_effacees_seules_mais_signalees(self):
        """5.6.113 (RGPD) : aucune suppression sans accord exprès de l'administrateur — la maintenance et une nouvelle phrase n'effacent
        rien ; au-delà de la durée indicative (24 h), la phrase est signalée « à examiner »."""
        from agent import activity431, conservation56113 as C
        self._anciennes()
        activity431.maintenance(self.d)
        self.assertEqual(T.purger(self.d), 0)
        self.assertEqual(self.textes(), ['Phrase ancienne', 'Phrase récente'])
        dus = C.elements(self.d, 'traduction')
        self.assertEqual(len(dus), 1)
        self.assertEqual(set(dus[0]), {'id', 'cle', 'date', 'dossier'})              # jamais le texte
        ligne = next(x for x in C.etat(self.d)['categories'] if x['cle'] == 'traduction')
        self.assertTrue(ligne['supprimer'] and ligne['auto_possible'] and not ligne['auto'])
        from agent.common import Stop
        with self.assertRaises(Stop):                                               # nombre inexact : rien
            C.action(self.d, ('admin', 'administrateur'), {'categorie': 'traduction', 'action': 'supprimer', 'tous': True, 'confirmation': 'SUPPRIMER 2'})
        self.assertEqual(C.action(self.d, ('admin', 'administrateur'), {'categorie': 'traduction', 'action': 'supprimer', 'tous': True,
                                                                         'confirmation': 'SUPPRIMER 1'})['nombre'], 1)
        self.assertEqual(self.textes(), ['Phrase récente'])

    def test_purge_des_phrases_seulement_si_cochee_par_l_administrateur(self):
        from agent import conservation56113 as C
        self._anciennes()
        C.regler(self.d, ('admin', 'administrateur'), {'revision': 0, 'auto': {'traduction': True}})
        self.assertEqual(T.purger(self.d), 1)                                       # essai désactivé : la purge cochée a lieu quand même
        self.assertEqual(self.textes(), ['Phrase récente'])

    def test_effacer_et_installation_jamais_depuis_l_interface(self):
        self.activer()
        sid = self.seance()
        self.assertEqual(self.post('effacer', {'seance': sid})['json']['efface'], 1)
        spec = importlib.util.spec_from_file_location('install_polytalk', ROOT / 'install-polytalk.py')
        inst = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inst)
        texte = inst.contenu_surcharge(9100, 'qwen3.5:9b', '/opt/polytalk')
        self.assertIn('"127.0.0.1:9100:8000"', texte)
        self.assertIn('VISUAL_CONTEXT_ENABLED: "false"', texte)
        self.assertIn('TRANSLATION_BASE_URL: "http://host.docker.internal:11434"', texte)
        self.assertIn('type: tmpfs', texte)
        self.assertEqual(texte.count('ports: !reset []'), 3)
        self.assertNotIn('0.0.0.0', texte)
        with self.assertRaisesRegex(RuntimeError, 'sudo'):
            inst.main(['--source', '/opt/polytalk'], racine=1000)
        self.assertEqual([f.name for f in (ROOT / 'agent').glob('*.py') if 'install-polytalk' in f.read_text(encoding='utf-8')], ['traduction56113.py'])   # cité, jamais lancé
        self.assertNotIn('subprocess', (ROOT / 'agent' / 'traduction56113.py').read_text(encoding='utf-8'))

    def test_polytalk_reseaux_fermes_et_transcription_locale_forcee(self):
        spec = importlib.util.spec_from_file_location('install_polytalk', ROOT / 'install-polytalk.py')
        inst = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inst)
        texte = inst.contenu_surcharge(9100, 'qwen3.5:9b', '/opt/polytalk')
        self.assertIn('  polytalk-network:\n    internal: true', texte)                     # services de PolyTalk : aucune sortie
        self.assertIn('com.docker.network.bridge.enable_ip_masquerade: "false"', texte)  # pont vers le serveur seulement
        self.assertIn('      - axiorhub-polytalk-hote', texte)
        self.assertIn('WHISPER_BASE_URL: "http://stt:8000"', texte)                       # transcription forcée en local
        self.assertIn('WHISPER_API_KEY: ""', texte)
        prepa = inst.contenu_surcharge(9100, 'qwen3.5:9b', '/opt/polytalk', preparation=True)
        self.assertIn('internal: false', prepa)
        self.assertNotIn('enable_ip_masquerade', prepa)
        doc = (ROOT / 'docs' / 'POLYTALK-ESSAI.md').read_text(encoding='utf-8')
        self.assertIn('PolyTalk n\'a pas d\'authentification', doc)
        self.assertIn('tout compte local du serveur', doc)

    def test_page_registre_traductions_et_doc(self):
        from agent import fonctions5631, pages5636
        self.assertIn('/traduction-directe', pages5636.PAGES)
        self.assertEqual(fonctions5631.INDEX['traduction_directe'][2], '/traduction-directe')
        self.activer()
        html = T.page_html(self.d, self.auth, PREFIX, {}, {})
        self.assertIn(T.AVERTISSEMENT, html)
        self.assertNotIn('style=', html)
        for lang in ('fr', 'en', 'de', 'es'):
            cat = json.loads((ROOT / 'agent' / 'locales' / ('%s.json' % lang)).read_text(encoding='utf-8'))
            self.assertTrue(cat.get('fn.traduction_directe.label'), lang)
        doc = (ROOT / 'docs' / 'POLYTALK-ESSAI.md').read_text(encoding='utf-8')
        for mot in ('127.0.0.1', 'AGPL-3.0', 'ne remplace pas un interprète', 'install-polytalk.py --retirer'):
            self.assertIn(mot, doc)
        self.assertIn('PolyTalk', (ROOT / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()

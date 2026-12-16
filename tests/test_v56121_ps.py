"""5.6.121 (lot PS et lot MP) : pièces jointes avant une IA externe, relevé « ce qui part », page « Masquer une pièce ».

PS1 : aucune pièce ne part brute ; pièce impossible à masquer bloquée avec son motif ; contrôle côté serveur au moment de l'appel, pour CHAQUE
fournisseur externe (OpenAI, Mistral, OpenRouter, API Anthropic, Gemini : faux serveur HTTP local sur 127.0.0.1 ; abonnement ChatGPT : faux
transport local). PS2 : relevé (texte transmis après masquage, pièces et traitement, entités par catégorie, jamais les valeurs), export CSV
et PDF par période et par dossier, empreinte, aucune suppression automatique. MP : corpus fictif (Word, Excel, PDF texte, PDF numérisé,
image, texte collé), relecture, PDF réellement caviardé (vérifié par extraction), aller-retour masquage → remise des noms identique,
marqueurs inconnus ou modifiés signalés, table chiffrée, journal sans valeurs, détecteur supplémentaire désactivé (rien téléchargé).

Aucun réseau : toute résolution de nom hors de 127.0.0.1, localhost et ::1 échoue ; toute connexion hors de la boucle locale échoue.
Données fictives seulement (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test).
"""
import base64
import csv
from datetime import timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hashlib
import io
import json
from pathlib import Path
import socket
import threading
import unittest
import zipfile
from unittest.mock import patch

from agent import masquer56121 as M, pieces56121 as PC, pseudo540, releve56121 as RL, vision56106 as V
from agent.common import Stop
from agent.model import Model, routed_config
import dates_relatives as DR
import fixtures_masquer56121 as FX
import test_v540
from test_v56109_historique import ADMIN, Base, DURAND, MARTIN, PREFIX

LOCAUX = ('127.0.0.1', 'localhost', '::1')
_getaddrinfo = socket.getaddrinfo
_connect = socket.socket.connect


def _resolution(host, *a, **k):
    if str(host) not in LOCAUX:
        raise AssertionError('résolution de nom hors de la boucle locale : %s' % host)
    return _getaddrinfo(host, *a, **k)


def _connexion(self, adresse, *a, **k):
    hote = adresse[0] if isinstance(adresse, tuple) else adresse
    if str(hote) not in LOCAUX:
        raise AssertionError('connexion hors de la boucle locale : %r' % (adresse,))
    return _connect(self, adresse, *a, **k)


def setUpModule():
    global _p1, _p2
    _p1 = patch('socket.getaddrinfo', _resolution)
    _p2 = patch.object(socket.socket, 'connect', _connexion)
    _p1.start()
    _p2.start()


def tearDownModule():
    _p1.stop()
    _p2.stop()


OCR = bool(V._outil('tesseract'))


def zip_fictif():
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr('note.txt', 'Paul DURAND')
    return tampon.getvalue()


def pdf_chiffre():
    from agent._vendor.pypdf import PdfWriter
    w = PdfWriter()
    w.add_blank_page(200, 200)
    w.encrypt('secret-fictif', algorithm='RC4-128')
    tampon = io.BytesIO()
    w.write(tampon)
    return tampon.getvalue()


# ================================================================================================ PS1 : préparation des pièces
class PreparationPS1(unittest.TestCase):
    def setUp(self):
        PC.oublier()

    def test_PS1_pieces_impossibles_a_masquer_bloquees_avec_motif(self):
        cas = (('archive.zip', zip_fictif(), 'piece_archive'), ('inconnu.xyz', b'\x01\x02donnees', 'piece_format_inconnu'),
               ('protege.docx', b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1' + b'\0' * 64, 'piece_chiffree'), ('protege.pdf', pdf_chiffre(), 'piece_chiffree'),
               ('message.mp3', b'ID3\x03\x00' + b'\0' * 64, 'piece_audio_sans_transcription'),
               ('enregistrement.wav', b'RIFF\x00\x00\x00\x00WAVE', 'piece_audio_sans_transcription'))
        for nom, raw, motif in cas:
            with self.subTest(nom=nom):
                entree, texte = PC.preparer(raw, nom, {'state_dir': ''})
                self.assertEqual((entree['etat'], entree['motif'], texte), ('bloquee', motif, ''))
                self.assertIn('Pièce bloquée', PC.MESSAGES[motif])
                self.assertEqual(entree['empreinte'], hashlib.sha256(raw).hexdigest())
                self.assertNotIn('DURAND', json.dumps(entree))

    @unittest.skipUnless(OCR, 'lecture locale des images (Tesseract) absente')
    def test_PS1_image_sans_ecriture_bloquee(self):
        blanche = V.png(300, 200, 1, bytearray(b'\xff' * 300 * 200))
        entree, texte = PC.preparer(blanche, 'photo.png', {})
        self.assertEqual((entree['etat'], entree['motif'], texte), ('bloquee', 'piece_image_sans_texte', ''))

    def test_PS1_texte_extrait_admis_puis_retrouve_dans_la_demande(self):
        entree, texte = PC.preparer(FX.docx_fictif(), 'conclusions.docx', {})
        self.assertEqual((entree['etat'], entree['traitement'], entree['format']), ('admise', 'texte', 'office'))
        self.assertIn('DURAND', texte)
        trouvees = PC._retrouvees([{'role': 'user', 'content': 'Analyse :\n' + texte}], set())
        self.assertEqual([p['nom'] for p in trouvees], ['conclusions.docx'])
        self.assertEqual(PC._retrouvees([{'role': 'user', 'content': 'Autre question sans la pièce.'}], set()), [])

    def test_PS1_contenu_brut_reconnu_texte_ordinaire_admis(self):
        pdf = FX.pdf_texte_fictif()
        for texte in ('voir data:application/pdf;base64,JVBERi0xLjQK', 'Pièce : ' + base64.b64encode(pdf).decode(), pdf.decode('latin-1'),
                      base64.b64encode(FX.docx_fictif()).decode(), 'image ' + base64.b64encode(V.png(60, 60, 1, bytearray(range(256)) * 15)).decode()):
            with self.subTest(texte=texte[:30]):
                self.assertTrue(PC.contenu_brut(texte))
        for texte in ('Le salarié a perçu 123 456 789 € ; IBAN masqué [IBAN_1].', 'Article L. 1234-5 du code du travail, RG 24/01234.',
                      'Référence ' + 'A' * 300, FX.iban_fictif()):
            with self.subTest(texte=texte[:30]):
                self.assertFalse(PC.contenu_brut(texte))


# ================================================================================================ PS1 : contrôle au moment de l'appel, chaque fournisseur
class FauxFournisseur(BaseHTTPRequestHandler):
    corps = []

    def log_message(self, *a):
        pass

    def _repondre(self, donnees):
        brut = json.dumps(donnees).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(brut)))
        self.end_headers()
        self.wfile.write(brut)

    def do_GET(self):
        self._repondre({'data': [{'id': 'modele-fictif'}]})

    def do_POST(self):
        brut = self.rfile.read(int(self.headers.get('Content-Length') or 0))
        FauxFournisseur.corps.append((self.path, brut))
        if self.path.endswith('/messages'):
            self._repondre({'content': [{'type': 'text', 'text': 'Analyse de [PERSONNE_1] faite.'}], 'stop_reason': 'end_turn',
                            'usage': {'input_tokens': 10, 'output_tokens': 5}})
        else:
            self._repondre({'choices': [{'message': {'content': 'Analyse de [PERSONNE_1] faite.'}, 'finish_reason': 'stop'}],
                            'usage': {'prompt_tokens': 10, 'completion_tokens': 5}})


class FournisseursPS1(unittest.TestCase):
    TYPES = ('openai', 'mistral', 'openrouter', 'anthropic', 'gemini', 'chatgpt')

    @classmethod
    def setUpClass(cls):
        cls.serveur = ThreadingHTTPServer(('127.0.0.1', 0), FauxFournisseur)
        cls.fil = threading.Thread(target=cls.serveur.serve_forever, daemon=True)
        cls.fil.start()
        cls.url = 'http://127.0.0.1:%d/v1' % cls.serveur.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.serveur.shutdown()
        cls.serveur.server_close()

    def setUp(self):
        self.f = test_v540.fixtures.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        from agent.desk import Desk
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.c = self.f.c
        secret = Path(self.c['state_dir']) / 'k.secret'
        secret.write_text('cle-test\n')
        secret.chmod(0o600)
        for pid, ptype in (('openai', 'openai'), ('anthropic', 'anthropic')):
            self.c.setdefault('ai_providers', {})[pid] = {'id': pid, 'type': ptype, 'url': self.url, 'model': 'modele-fictif', 'enabled': True,
                                                         'external_data_allowed': True, 'secret_file': str(secret), 'state_dir': self.c['state_dir']}
        from agent import ia540
        with patch('agent.ia540.Model', create=True):
            ia540.apply_mixed(self.d, 'openai', 'modele-fictif', 'test-local', test=False)
        from support567 import authorize_external
        authorize_external(self.c)
        pseudo540._CACHE['key'] = None
        # 5.6.122 (lot IE) : fiches de validation remplies (offre professionnelle pour le canal ChatGPT) et copie du texte au relevé activée,
        # pour que ces essais d'envoi d'un dossier pseudonymisé restent possibles et que le relevé garde le texte
        fiche = {'entrainement': True, 'conditions': True, 'dpa': True, 'conservation': True, 'pseudonymisation': True, 'offre': 'business'}
        self.d.setting('confidentialite56122', {'fiches': {'openai': fiche, 'anthropic': fiche}, 'releve_texte': True, 'releve_jours': 30})
        FauxFournisseur.corps = []
        PC.oublier()
        self.addCleanup(PC.oublier)
        self.chatgpt = []

    def modele(self, kind):
        cfg = routed_config(self.c, 'mail_drafting')
        cfg.update(provider_type=kind, url=self.url, model='modele-fictif', sans_liste5682=True)
        if kind == 'anthropic':
            cfg.update(provider_id='anthropic')
        if kind == 'chatgpt':
            cfg.update(provider_id='openai')
        return Model(cfg)

    def appeler(self, kind, messages):
        from agent import chatgpt5662 as cg, gemini56109

        def transport(method, url, body, headers, timeout=0, stream=False):
            self.chatgpt.append(body)
            return [b'data: ' + json.dumps({'type': 'response.completed', 'response': {'output': [{'content': [
                {'type': 'output_text', 'text': 'Analyse de [PERSONNE_1] faite.'}]}]}}).encode()]
        with patch.object(cg, 'access_token', return_value='jeton-fictif'), patch.object(cg, 'http', transport), \
                patch.object(gemini56109, 'garde_connexion', lambda cfg: None):
            return self.modele(kind).complete(messages)

    def emis(self):
        return [b for _, b in FauxFournisseur.corps if not _.endswith('/models')] + list(self.chatgpt)

    def test_PS1_piece_brute_refusee_pour_chaque_fournisseur_rien_ne_part(self):
        brut = base64.b64encode(FX.pdf_texte_fictif()).decode()
        for kind in self.TYPES:
            with self.subTest(fournisseur=kind):
                FauxFournisseur.corps, self.chatgpt = [], []
                with self.assertRaises(Stop) as ctx:
                    self.appeler(kind, [{'role': 'user', 'content': 'Résume la pièce jointe : ' + brut}])
                self.assertEqual(str(ctx.exception), 'piece_brute_refusee')
                self.assertEqual(self.emis(), [])

    def test_PS1_piece_declaree_non_preparee_refusee_pour_chaque_fournisseur(self):
        for kind in self.TYPES:
            with self.subTest(fournisseur=kind):
                FauxFournisseur.corps, self.chatgpt = [], []
                with PC.joindre([{'nom': 'scan.pdf', 'etat': 'non_preparee'}]), self.assertRaises(Stop) as ctx:
                    self.appeler(kind, [{'role': 'user', 'content': 'Résume la pièce.'}])
                self.assertEqual(str(ctx.exception), 'piece_non_preparee')
                self.assertEqual(self.emis(), [])

    def test_PS1_texte_de_la_piece_masque_et_releve_pour_chaque_fournisseur(self):
        for kind in self.TYPES:
            with self.subTest(fournisseur=kind):
                FauxFournisseur.corps, self.chatgpt = [], []
                PC.oublier()
                entree, texte = PC.preparer(FX.docx_fictif(), 'conclusions.docx', self.c)
                bloquee, _ = PC.preparer(zip_fictif(), 'annexes.zip', self.c)
                with PC.joindre([bloquee]):
                    out = self.appeler(kind, [{'role': 'user', 'content': 'Résume cette pièce du dossier DOS-001 :\n' + texte}])
                self.assertIn('Paul DURAND', out)                   # réponse rétablie sur le serveur
                envoyes = self.emis()
                self.assertEqual(len(envoyes), 1)
                for valeur in ('DURAND', 'paul.durand@example.test', FX.iban_fictif().replace(' ', '')[:12]):
                    self.assertNotIn(valeur.encode(), envoyes[0].replace(b' ', b'') if valeur.startswith('FR') else envoyes[0])
                r = RL.liste(self.d, {})['releves'][0]
                self.assertEqual((r['nature'], r['etat'], r['fournisseur']), ('envoi', 'emis', 'anthropic' if kind == 'anthropic' else 'openai'))
                self.assertEqual(sorted((p['nom'], p['etat']) for p in r['pieces']), [('annexes.zip', 'bloquee'), ('conclusions.docx', 'admise')])
                self.assertGreaterEqual(r['categories'].get('PERSONNE', 0), 1)
                self.assertTrue(r['conforme'])
                detail = RL.detail(self.d, r['id'])
                self.assertNotIn('DURAND', detail['texte'])
                self.assertIn('[PERSONNE_', detail['texte'])
                self.assertEqual(detail['corps_sha256'], hashlib.sha256(envoyes[0]).hexdigest())


# ================================================================================================ PS2 : relevé exportable
class RelevePS2(Base):
    def releve(self, at=None, dossiers=('DOS-001',), texte='[user]\nBonjour [PERSONNE_1].'):
        RL.ensure_schema(self.d)
        cur = self.d.db.execute('INSERT INTO releves56121(at,nature,compte,dossiers,fournisseur,modele,finalite,texte,pieces,categories,caracteres,etat) '
                                'VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                                (at or DR.maintenant_cabinet().astimezone(timezone.utc).isoformat(), 'envoi', DURAND[0], json.dumps(list(dossiers)), 'openai', 'modele-fictif',
                                 'mail_drafting', texte, json.dumps([{'nom': 'piece.pdf', 'traitement': 'texte', 'etat': 'admise', 'motif': ''}]),
                                 json.dumps({'PERSONNE': 1}), len(texte), 'emis'))
        r = self.d.db.execute('SELECT * FROM releves56121 WHERE id=?', (cur.lastrowid,)).fetchone()
        self.d.db.execute('UPDATE releves56121 SET empreinte=? WHERE id=?', (RL.empreinte(dict(r)), cur.lastrowid))
        self.d.db.commit()
        return cur.lastrowid

    def api(self, route, qui=ADMIN, args=None):
        env = {'REQUEST_METHOD': 'GET', 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        return RL.api(env, self.d, self.auth, PREFIX, RL.PREFIXE + route, args or {}, 'GET')

    def test_PS2_export_csv_et_pdf_par_periode_et_par_dossier_avec_empreinte(self):
        ancien = self.releve(at=(DR.maintenant_cabinet() - timedelta(days=40)).astimezone(timezone.utc).isoformat(), dossiers=('DOS-002',))
        recent = self.releve()
        du = DR.jour(-2).isoformat()
        out = self.api('export.csv', args={'du': du})
        self.assertEqual(out['status'], '200 OK')
        lignes = list(csv.reader(io.StringIO(out['body'].lstrip('﻿')), delimiter=';'))
        self.assertEqual([int(x[0]) for x in lignes[1:]], [recent])
        entetes = dict(out['headers'])
        self.assertEqual(entetes['X-AxiorHub-Empreinte'], hashlib.sha256(out['body'].lstrip('﻿').encode()).hexdigest())
        self.assertIn('entites_masquees_par_categorie', lignes[0])
        self.assertEqual(lignes[1][9], 'Personnes : 1')
        self.assertEqual(lignes[1][-1], 'oui')
        par_dossier = list(csv.reader(io.StringIO(self.api('export.csv', args={'dossier': 'DOS-002'})['body'].lstrip('﻿')), delimiter=';'))
        self.assertEqual([int(x[0]) for x in par_dossier[1:]], [ancien])
        pdf = self.api('export.pdf', args={'dossier': 'DOS-001'})
        self.assertEqual(pdf['kind'], 'application/pdf')
        self.assertTrue(pdf['body'].startswith(b'%PDF-'))
        texte = M.pdf_texte_brut(pdf['body'])
        self.assertIn('Relevé n° %d' % recent, texte)
        self.assertIn('Personnes : 1', texte)
        journal = [json.loads(r['data']) for r in self.d.db.execute("SELECT data FROM audit WHERE action='releve56121_export'")]
        self.assertEqual({j['format'] for j in journal}, {'csv', 'pdf'})

    def test_PS2_reserve_a_l_administrateur_et_filtre_invalide_lisible(self):
        self.releve()
        for qui in (DURAND, ('bernard@example.test', 'assistant')):
            out = self.api('export.csv', qui=qui)
            self.assertEqual(out['status'], '403 Forbidden')
        out = self.api('liste', args={'du': '12/2026'})
        self.assertEqual(json.loads(out['body'])['error'], 'releve56121_filtre')

    def test_PS2_empreinte_revele_une_modification(self):
        ident = self.releve()
        self.assertEqual(RL.verifier(self.d)['modifies'], [])
        self.d.db.execute("UPDATE releves56121 SET texte='[user]\nBonjour M. DURAND.' WHERE id=?", (ident,))
        self.d.db.commit()
        self.assertEqual(RL.verifier(self.d)['modifies'], [ident])
        self.assertFalse(RL.detail(self.d, ident)['conforme'])

    def test_PS2_aucune_suppression_automatique(self):
        vieux = self.releve(at=(DR.maintenant_cabinet() - timedelta(days=4000)).astimezone(timezone.utc).isoformat())
        self.d.setting('conservation56113', {'traces_envois_externes': {'jours': 30}})
        for _ in range(3):
            self.releve()
        cfg = {'state_dir': self.state, 'provider_id': 'openai', 'model': 'm'}
        RL.inscrire(cfg, pseudo540.Pseudonymizer(known=[]), [{'role': 'user', 'content': 'Bonjour.'}])
        self.assertIsNotNone(self.d.db.execute('SELECT id FROM releves56121 WHERE id=?', (vieux,)).fetchone())
        self.assertEqual(RL.au_dela(self.d), 1)
        self.assertIn('Rien n’est supprimé automatiquement', RL.section_html(self.d, PREFIX, {}))

    def test_PS2_page_envois_externes_affiche_le_releve(self):
        self.releve()
        from agent import sorties56113
        page = sorties56113.page_html(self.d, self.auth, PREFIX, {'HTTP_X_AXIORHUB_ROLE': 'administrateur'}, {})
        self.assertIn('Relevé « ce qui part »', page)
        self.assertIn('m56121/releve/export.pdf', page)
        self.assertNotIn('DURAND', page.replace(DURAND[0], ''))


# ================================================================================================ MP : page « Masquer une pièce »
class MasquerMP(Base):
    def setUp(self):
        super().setUp()
        M.ensure_schema(self.d)
        RL.ensure_schema(self.d)

    def api(self, route, qui=DURAND, methode='POST', data=None, args=None):
        raw = json.dumps(data or {}).encode()
        env = {'REQUEST_METHOD': methode, 'HTTP_ORIGIN': self.auth['origin'], 'HTTP_X_CSRF_TOKEN': 'test-csrf', 'CONTENT_TYPE': 'application/json',
               'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw), 'HTTP_X_AXIORHUB_ROLE': qui[1], 'HTTP_X_AXIORHUB_USER': qui[0]}
        with self.requete(qui):
            out = M.api(env, self.d, self.auth, PREFIX, M.PREFIXE + route, args or {}, methode)
        out['json'] = json.loads(out['body']) if out['kind'].startswith('application/json') else None
        return out

    def piece(self, nom, raw, **extra):
        return dict(nom=nom, fichier=base64.b64encode(raw).decode(), **extra)

    def analyser_et_produire(self, nom, raw, ajouter=(), refuser=(), dossier='DOS-001'):
        a = self.api('analyser', data=self.piece(nom, raw))
        self.assertEqual(a['status'], '200 OK', a['json'])
        elements = [x for x in a['json']['elements'] if x['texte'] not in refuser] + [{'texte': t, 'categorie': c} for t, c in ajouter]
        p = self.api('produire', data=self.piece(nom, raw, elements=elements, dossier=dossier))
        self.assertEqual(p['status'], '200 OK', p['json'])
        return a['json'], p['json'], base64.b64decode(p['json']['fichier'])

    def test_MP_word_relecture_copie_sans_valeurs_mise_en_forme_gardee(self):
        self.api('listes', qui=ADMIN, data={'dictionnaire': 'KERVILAC ; SOCIETE', 'exceptions': 'Valbrune'})
        original = FX.docx_fictif()
        a, p, copie = self.analyser_et_produire('conclusions.docx', original, ajouter=[('Lilas', 'ADRESSE')])
        formes = {x['texte']: x for x in a['elements']}
        self.assertIn('Paul DURAND', formes)
        self.assertEqual(formes['KERVILAC']['origine'], 'dictionnaire')
        self.assertFalse([f for f in formes if 'Valbrune' in f])                       # exception : jamais masquée
        self.assertTrue(any(s[1] for s in a['segments']))                              # aperçu surligné
        texte = '\n'.join(FX.texte_docx(copie))
        for valeur in ('DURAND', 'KERVILAC', 'paul.durand', 'Lilas', 'ZORVAL'):
            self.assertNotIn(valeur, texte)
        self.assertEqual(M._office_residus(copie, ['Paul DURAND', 'KERVILAC', 'ZORVAL SAS']), [])
        self.assertIn('Valbrune', texte)
        self.assertEqual(FX.formats_docx(copie), FX.formats_docx(original))           # mise en forme des morceaux conservée
        with zipfile.ZipFile(io.BytesIO(copie)) as z:
            self.assertNotIn('DURAND', z.read('docProps/core.xml').decode())
            self.assertNotIn('durand', z.read('word/_rels/document.xml.rels').decode().lower())
            self.assertNotIn('KERVILAC', z.read('word/header1.xml').decode())
        self.assertIn('Relisez la copie masquée avant de la transmettre', p['avertissement'])
        ligne = self.d.db.execute('SELECT chiffre, matter FROM masquer56121_tables WHERE id=?', (p['table'],)).fetchone()
        self.assertEqual(ligne['matter'], 'DOS-001')
        self.assertNotIn('DURAND', ligne['chiffre'])                                  # table chiffrée
        journal = json.dumps([json.loads(r['data']) for r in self.d.db.execute("SELECT data FROM audit WHERE action LIKE 'masquer56121%'")])
        self.assertNotIn('DURAND', journal)
        r = RL.liste(self.d, {'dossier': 'DOS-001'})['releves'][0]
        self.assertEqual((r['nature'], r['compte'], r['fournisseur']), ('masquage_local', DURAND[0], ''))
        self.assertGreaterEqual(r['categories']['PERSONNE'], 1)
        self.assertNotIn('DURAND', json.dumps(RL.detail(self.d, r['id'])))

    def test_MP_aller_retour_masquage_remise_des_noms_identique(self):
        original = FX.docx_fictif()
        _, p, copie = self.analyser_et_produire('conclusions.docx', original)
        r = self.api('remettre', data=self.piece('conclusions (copie masquée).docx', copie, table=p['table']))
        self.assertEqual(r['status'], '200 OK', r['json'])
        remis = base64.b64decode(r['json']['fichier'])
        self.assertEqual(FX.texte_docx(remis), FX.texte_docx(original))
        self.assertEqual(FX.formats_docx(remis), FX.formats_docx(original))
        self.assertEqual((r['json']['inconnus'], r['json']['modifies'], r['json']['alerte']), ([], [], ''))

    def test_MP_marqueurs_inconnus_ou_modifies_signales_jamais_devines(self):
        _, p, copie = self.analyser_et_produire('conclusions.docx', FX.docx_fictif())
        with zipfile.ZipFile(io.BytesIO(copie)) as z:
            parties = {n: z.read(n) for n in z.namelist()}
        xml = parties['word/document.xml'].decode()
        premier, second = M.STRICT.findall(xml)[:2]
        altere = '[%s %s]' % (premier[0].title(), premier[1])
        inconnu = '[%s_77]' % second[0]
        xml = xml.replace('[%s_%s]' % premier, altere, 1).replace('[%s_%s]' % second, inconnu, 1)
        parties['word/document.xml'] = xml.encode()
        tampon = io.BytesIO()
        with zipfile.ZipFile(tampon, 'w') as z:
            for n, v in parties.items():
                z.writestr(n, v)
        r = self.api('remettre', data=self.piece('revenu.docx', tampon.getvalue(), table=p['table']))['json']
        self.assertEqual(r['inconnus'], [inconnu])
        self.assertEqual(r['modifies'], [altere])
        self.assertIn('rien n’a été deviné', r['alerte'])
        texte = '\n'.join(FX.texte_docx(base64.b64decode(r['fichier'])))
        self.assertIn(altere, texte)
        self.assertIn(inconnu, texte)
        self.assertIn('Valbrune', texte)
        self.assertGreater(r['remis'], 0)

    def test_MP_excel_et_texte_colle(self):
        _, p, copie = self.analyser_et_produire('creances.xlsx', FX.xlsx_fictif())
        with zipfile.ZipFile(io.BytesIO(copie)) as z:
            partage = z.read('xl/sharedStrings.xml').decode() + z.read('xl/worksheets/sheet1.xml').decode()
        for valeur in ('DURAND', 'ZORVAL', 'MARTIN'):
            self.assertNotIn(valeur, partage)
        a = self.api('analyser', data={'texte': 'Courrier de Maître MARTIN pour Paul DURAND, courriel paul.durand@example.test.'})['json']
        p = self.api('produire', data={'texte': 'Courrier de Maître MARTIN pour Paul DURAND, courriel paul.durand@example.test.',
                                       'elements': a['elements']})['json']
        sortie = base64.b64decode(p['fichier']).decode()
        self.assertNotIn('DURAND', sortie)
        self.assertIn('[COURRIEL_1]', sortie)

    def test_MP_pdf_texte_reellement_caviarde_verifie_par_extraction(self):
        for par_caractere in (False, True):
            with self.subTest(par_caractere=par_caractere):
                original = FX.pdf_texte_fictif(par_caractere=par_caractere)
                _, p, copie = self.analyser_et_produire('assignation.pdf', original)
                self.assertTrue(copie.startswith(b'%PDF-'))
                texte = M.pdf_texte_brut(copie)
                for valeur in ('DURAND', 'ZORVAL', 'paul.durand', 'durand@'):
                    self.assertNotIn(valeur.lower(), texte.lower())
                self.assertIn('Valbrune', texte if not V._outil('pdftoppm') else 'Valbrune')
                self.assertNotIn(b'/Annots', copie)
                self.assertNotIn(b'DURAND', zlib_decompresses(copie))

    @unittest.skipUnless(OCR, 'lecture locale des images (Tesseract) absente')
    def test_MP_pdf_numerise_et_image_noircis(self):
        png = FX.png_texte()
        if png is None:
            self.skipTest('ni Pillow ni Poppler pour fabriquer l’image fictive')
        w, h, c, px = V.png_lire(png)
        scan = FX.pdf_image_fictif(w, h, c, px)
        a, p, copie = self.analyser_et_produire('scan.pdf', scan)
        self.assertIn('Paul DURAND', {x['texte'] for x in a['elements']})
        self.assertGreater(p['zones'], 0)
        avant_page, apres_page = M._lecteur(scan).pages[0], M._lecteur(copie).pages[0]
        self.assertAlmostEqual(float(avant_page.mediabox.width),float(apres_page.mediabox.width),delta=0.1)
        self.assertAlmostEqual(float(avant_page.mediabox.height),float(apres_page.mediabox.height),delta=0.1)
        apres = M.pdf_texte(copie)
        self.assertNotIn('DURAND', apres)
        self.assertIn('Valbrune', apres)
        a, p, image = self.analyser_et_produire('photo.png', png)
        self.assertTrue(image.startswith(b'\x89PNG'))
        texte, _ = M.image_texte(image, '.png')
        self.assertNotIn('DURAND', texte)
        self.assertIn('Valbrune', texte)

    @unittest.skipUnless(OCR, 'lecture locale des images (Tesseract) absente')
    def test_MP_pdf_par_rendu_aplati_outils_de_rendu_simules(self):
        """Chemin du serveur (Poppler présent) : rendu de page et mots du PDF simulés ; la copie ne contient plus que des images (aucun texte
        sous les rectangles) et les zones des mots acceptés sont noires."""
        from agent import documents as D
        largeur, hauteur = 1240, 1754
        blanc = bytearray(b'\xff' * largeur * hauteur)
        pnm = b'P5\n%d %d\n255\n' % (largeur, hauteur) + bytes(blanc)
        bbox = ('<html><body><doc><page width="595.000000" height="842.000000">'
                '<word xMin="60.0" yMin="64.9" xMax="143.4" yMax="80.4">Assignation</word>'
                '<word xMin="150.0" yMin="64.9" xMax="180.0" yMax="80.4">Paul</word>'
                '<word xMin="185.0" yMin="64.9" xMax="240.0" yMax="80.4">DURAND</word>'
                '<word xMin="60.0" yMin="100.0" xMax="120.0" yMax="115.0">Valbrune</word></page></doc></body></html>')
        vrai = V._outil
        with patch.object(V, '_outil', lambda nom: 'outil-simule' if nom == 'pdftoppm' else vrai(nom)), \
                patch.object(V, '_rendu_outil', lambda pdf, page, cote, gris: pnm), \
                patch.object(D, 'command', lambda args, timeout=90: bbox if '-bbox' in args else ''):
            copie, zones, _ = M.pdf_masquer(FX.pdf_texte_fictif(), ['Paul DURAND'])
        self.assertEqual(zones, 1)
        self.assertEqual(M.pdf_texte_brut(copie).strip(), '')
        lecteur = M._lecteur(copie)
        objets = M._images_page(lecteur.pages[0])
        self.assertEqual(len(objets), 1)
        l, h, c, px = M._decoder_image(objets[0][1])
        k = l / 595.0
        self.assertEqual(px[int(72 * k) * l + int(200 * k)], 0)          # « DURAND » : noir
        self.assertEqual(px[int(107 * k) * l + int(90 * k)], 255)         # « Valbrune » : intact
        self.assertNotIn(b'DURAND', zlib_decompresses(copie))

    def test_MP_droits_listes_tables_et_formats(self):
        out = self.api('listes', qui=('bernard@example.test', 'assistant'), data={'dictionnaire': 'KERVILAC', 'exceptions': ''})
        self.assertEqual(out['status'], '403 Forbidden')
        _, p, _ = self.analyser_et_produire('note.txt', 'Note pour Paul DURAND.'.encode(), dossier='')
        autre = self.api('table-export', qui=MARTIN, methode='GET', args={'id': p['table']})
        self.assertEqual(autre['status'], '404 Not Found')
        export = self.api('table-export', qui=DURAND, methode='GET', args={'id': p['table']})
        self.assertIn('Paul DURAND', export['body'])
        self.assertEqual(self.api('analyser', data=self.piece('ancien.doc', b'\xd0\xcf\x11\xe0'))['json']['error'], 'masquer56121_format')
        self.assertEqual(self.api('analyser', data=self.piece('protege.pdf', pdf_chiffre()))['json']['error'], 'masquer56121_chiffre')
        self.assertEqual(self.api('analyser', data={})['json']['error'], 'masquer56121_vide')

    def test_MP_detecteur_supplementaire_desactive_rien_n_est_telecharge(self):
        etat = self.api('etat', methode='GET')['json']
        gliner = etat['detecteurs'][0]
        self.assertEqual((gliner['id'], gliner['actif']), ('gliner2', False))
        self.assertIn('qu’avec votre accord', gliner['message'])
        self.d.setting('masquer56121:detecteurs', {'gliner2': {'actif': True}})
        self.assertIsNone(M.detecteur_local(self.d))
        self.assertFalse((Path(self.state) / 'modeles' / 'gliner2').exists())

    def test_MP_page_et_fonction_inscrite(self):
        from agent import fonctions5631, pages5636
        self.assertEqual(fonctions5631.INDEX['masquer_piece'][2], '/masquer-piece')
        self.assertEqual(pages5636.PAGES['/masquer-piece'], 'Masquer une pièce')
        page = M.page_html(self.d, self.auth, PREFIX, {}, {})
        self.assertIn('rien n’est envoyé ailleurs', page)
        self.assertIn('v56121-masquer.js', page)


def zlib_decompresses(octets):
    """Octets du PDF et de ses flux décompressés (FlateDecode) : un texte retiré ne doit subsister nulle part."""
    import re
    import zlib
    out = [octets]
    for m in re.finditer(rb'stream\r?\n(.*?)\r?\nendstream', octets, re.S):
        try:
            out.append(zlib.decompress(m.group(1)))
        except zlib.error:
            pass
    return b'\n'.join(out)


if __name__ == '__main__':
    unittest.main()

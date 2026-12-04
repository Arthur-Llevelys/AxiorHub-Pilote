"""5.6.117 (lot F, F4 ; lot C, C3) : signature de un ou plusieurs PDF — Documenso, Certificat24, Yousign et DocuSign étendus, récapitulatif,
validation, suivi, rangement du signé à côté de l'original, notification Documenso. Données fictives (DOS-001, example.test).

Aucun service réel n'est appelé : Documenso et le Nextcloud de Certificate24 répondent depuis la fabrique HTTP simulée de ``test_v5652``.
Ces essais contrôlent le circuit d'AxiorHub ; ils ne qualifient ni l'API réelle de Documenso, ni celle de Certificate24, ni le rendu des
emplacements de signature chez les prestataires (à qualifier avec un compte réel).
"""
import io
import json
from pathlib import Path
import re
import unittest
from urllib.parse import parse_qs, urlsplit

import test_v5652 as base
from agent import connexions5652 as cx, signature56117 as sig
from agent.common import Stop
from agent.erreurs5634 import http_error

AVOCAT = ('avocat@example.test', 'avocat')
ASSISTANT = ('assistant@example.test', 'assistant')
NUAGE = 'https://nuage.example.test'
JETON = 'jeton-documenso-fictif-123'
CLE_C24 = 'mot-de-passe-application-fictif'
SECRET_NOTIF = 'secret-notification-fictif'


def pdf_fictif(pages=2, largeur=595, hauteur=842):
    try:
        from pypdf import PdfWriter
    except ImportError:
        from agent._vendor.pypdf import PdfWriter
    w = PdfWriter()
    for _ in range(pages):
        w.add_blank_page(width=largeur, height=hauteur)
    out = io.BytesIO()
    w.write(out)
    return out.getvalue()


def ocs(data):
    return {'ocs': {'meta': {'status': 'ok', 'statuscode': 200}, 'data': data}}


class Fichiers(base.Base):
    def setUp(self):
        super().setUp()
        self.f.c['nextcloud'] = {**self.f.c['nextcloud'], 'url': NUAGE, 'username': 'avocat'}
        self.convention = pdf_fictif(2)
        self.annexe = pdf_fictif(1, 842, 595)
        (self.root / 'Dossiers/DEMO/Convention.pdf').write_bytes(self.convention)
        (self.root / 'Dossiers/DEMO/Annexe.pdf').write_bytes(self.annexe)
        from agent import membres5650
        membres5650.set_rights(self.desk.c['state_dir'], 'admin@example.test', 'avocat@example.test', 'avocat', {'reglages': True})

    def fichiers(self, *noms):
        return [{'source': 'nextcloud', 'chemin': '/Dossiers/DEMO/' + n} for n in (noms or ('Convention.pdf', 'Annexe.pdf'))]

    def connecter_documenso(self):
        self.fake.on('GET', '/api/v2/envelope?', {'data': [], 'count': 0})
        view = cx.save(self.desk, *AVOCAT, {'provider': 'documenso', 'adresse': 'https://signature.example.test', 'jeton': JETON,
                                           'secret_notification': SECRET_NOTIF, 'cap_signature_send_approved': True})
        out = cx.test(self.desk, *AVOCAT, view['id'])
        self.assertTrue(out['ok'], out)
        return view

    def connecter_c24(self, cle=CLE_C24):
        self.fake.on('POST', '/apps/certificate24/api/v1/settings/account/check', ocs({'url': NUAGE}))
        view = cx.save(self.desk, *AVOCAT, {'provider': 'certificat24', 'cle_acces': cle, 'cap_signature_send_approved': True})
        out = cx.test(self.desk, *AVOCAT, view['id'])
        self.assertTrue(out['ok'], out)
        return view

    def posts(self, fragment):
        return [c for c in self.fake.calls if c[0] == 'POST' and fragment in c[1]]


class Parametres(Fichiers):
    def test_fiches_liens_et_prestataire_par_defaut(self):
        self.assertEqual(len(cx.PROVIDERS), 16)                                       # les fiches d'origine ne changent pas
        self.assertEqual(cx._spec('documenso')['family'], 'signer_envoyer')
        self.connecter_c24()
        page = cx.settings_html(self.desk, '/p', *AVOCAT, {'famille': 'signer_envoyer'}, 'https://pilote.example.test/p/connexions-retour')
        for texte in ('Créer ou gérer mon compte Certificate24', 'https://www.certificate24.com', 'Réglages de Certificate24 dans Nextcloud',
                      NUAGE + '/index.php/settings/admin/certificate24', 'Créer un mot de passe d’application', NUAGE + '/index.php/settings/user/security',
                      'Clé d’accès d’AxiorHub', 'signature électronique simple', 'prestataire par défaut',
                      'https://pilote.example.test/p/signature/documenso/notification'):
            self.assertIn(texte, page)
        for secret in (CLE_C24, JETON, SECRET_NOTIF):
            self.assertNotIn(secret, page)
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            sig.regler_defaut(self.desk, ASSISTANT, {'prestataire': 'documenso'})
        sig.regler_defaut(self.desk, AVOCAT, {'prestataire': 'certificat24'})
        self.assertEqual(sig.defaut(self.desk), 'certificat24')
        ctx = sig.contexte(self.desk, None, AVOCAT, {'dossier': base.MID, 'fichiers': self.fichiers()})
        self.assertEqual(ctx['defaut'], 'certificat24')
        self.assertEqual([len(f['formats']) for f in ctx['fichiers']], [2, 1])
        self.assertEqual(ctx['fichiers'][1]['formats'][0], [842.0, 595.0])            # page à l'italienne : format réel transmis

    def test_certificat24_tester_sans_effet_et_erreurs_traduites(self):
        view = self.connecter_c24()
        appels = [c for c in self.fake.calls if 'certificate24' in c[1]]
        self.assertEqual([c[0] for c in appels], ['POST'])
        self.assertIn('settings/account/check', appels[0][1])
        self.assertEqual(appels[0][3].get('OCS-APIRequest'), 'true')
        self.assertTrue(appels[0][3].get('Authorization', '').startswith('Basic '))
        self.assertEqual(cx.public_view(self.desk, cx._row(self.desk, view['id']))['etat'], 'verifiee_lecture')
        self.fake.routes = [r for r in self.fake.routes if 'account/check' not in r[1]]

        def refus(method, url, data, headers):
            raise http_error(412, method, url, json.dumps(ocs({'error': 'unconfigured'})).encode())
        self.fake.on('POST', '/apps/certificate24/api/v1/settings/account/check', refus)
        out = cx.test(self.desk, *AVOCAT, view['id'])
        self.assertEqual((out['ok'], out['erreur']), (False, 'certificat24_unconfigured'))
        self.assertIn('pas réglée', sig.message('certificat24_unconfigured'))


class Documenso(Fichiers):
    def preparer(self, **extra):
        data = {'cle': 'cle-signature-0001', 'dossier': base.MID, 'fichiers': self.fichiers(), 'prestataire': 'documenso', 'parcours': 'autres',
                'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'},
                                {'prenom': 'Anne', 'nom': 'DURAND', 'courriel': 'anne.durand@example.test'}],
                'ordre_impose': True, 'titre': 'Convention et annexe', 'champs': {'0': [{'signataire': 0, 'page': 1, 'x': 0.1, 'y': 0.2, 'l': 0.3, 'h': 0.1}]}}
        data.update(extra)
        return sig.preparer(self.desk, None, AVOCAT, data)

    def routes_envoi(self):
        self.fake.on('POST', '/api/v2/envelope/create', {'id': 'envelope_abc123'})
        self.fake.on('POST', '/api/v2/envelope/distribute', {'recipients': []})

    def test_plusieurs_pdf_une_enveloppe_bout_en_bout(self):
        self.connecter_documenso()
        self.routes_envoi()
        recap = self.preparer()
        self.assertEqual(recap['etat'], 'preparee')
        self.assertEqual(len(recap['operations']), 1)                                  # une seule demande pour les deux PDF
        self.assertFalse(self.posts('/envelope/create'))                               # rien n'est transmis à la préparation
        self.assertEqual(self.preparer()['demande'], recap['demande'])                 # même clé, même contenu : même demande
        with self.assertRaisesRegex(Stop, 'cle_reutilisee'):
            self.preparer(titre='Autre objet')
        with self.assertRaisesRegex(Stop, 'relecture_requise'):
            sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte']})
        with self.assertRaisesRegex(Stop, 'recapitulatif_modifie'):
            sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': 'x' * 64, 'relu': True})
        with self.assertRaisesRegex(Stop, 'droit_envoyer_requis|introuvable'):
            sig.valider(self.desk, None, ASSISTANT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        out = sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        self.assertEqual(out['etat'], 'envoyee')
        creation = self.posts('/envelope/create')
        self.assertEqual(len(creation), 1)
        corps = creation[0][2]
        self.assertEqual(corps.count(b'name="files"'), 2)
        self.assertEqual(creation[0][3]['Authorization'], JETON)
        charge = json.loads(re.search(rb'name="payload"\r\n\r\n(.*?)\r\n--', corps, re.S).group(1))
        self.assertEqual(charge['meta']['signingOrder'], 'SEQUENTIAL')
        self.assertEqual([r['signingOrder'] for r in charge['recipients']], [1, 2])
        champ = charge['recipients'][0]['fields'][0]
        self.assertEqual((champ['identifier'], champ['page'], champ['positionX'], champ['positionY'], champ['width']), (0, 1, 10.0, 20.0, 30.0))
        self.assertEqual(charge['recipients'][1]['fields'][0]['page'], 2)              # emplacement par défaut : dernière page
        self.assertEqual(len(self.posts('/envelope/distribute')), 1)
        self.assertEqual(sig.etats(self.desk, 'nextcloud', ['/Dossiers/DEMO/Convention.pdf'])['/Dossiers/DEMO/Convention.pdf']['etat'], 'en_cours')
        again = sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        self.assertTrue(again.get('rejoue'))
        self.assertEqual(len(self.posts('/envelope/create')), 1)                       # second clic : aucun nouvel envoi
        self.fake.on('GET', '/api/v2/envelope/envelope_abc123', {'status': 'PENDING', 'recipients': [{'email': 'paul.martin@example.test', 'signingStatus': 'SIGNED'},
                                                                                                     {'email': 'anne.durand@example.test', 'signingStatus': 'NOT_SIGNED'}]})
        etat = sig.actualiser(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertEqual({f['etat'] for f in etat['fichiers']}, {'partiellement_signe'})
        (self.root / 'Dossiers/DEMO/Convention - signé.pdf').write_bytes(b'%PDF autre fichier deja la')
        self.fake.on('GET', '/api/v2/envelope/envelope_abc123', {'status': 'COMPLETED', 'completedAt': '2026-12-04T10:00:00Z',
                                                                 'recipients': [{'email': 'paul.martin@example.test', 'signingStatus': 'SIGNED'}],
                                                                 'envelopeItems': [{'id': 'envelope_item_2', 'order': 2}, {'id': 'envelope_item_1', 'order': 1}]})
        self.fake.on('GET', '/envelope/item/envelope_item_1/download?version=signed', b'%PDF convention signee')
        self.fake.on('GET', '/envelope/item/envelope_item_2/download?version=signed', b'%PDF annexe signee')
        etat = sig.actualiser(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertEqual({f['etat'] for f in etat['fichiers']}, {'termine'})
        dossier = self.root / 'Dossiers/DEMO'
        self.assertEqual((dossier / 'Convention - signé (2).pdf').read_bytes(), b'%PDF convention signee')   # nom pris : jamais d'écrasement
        self.assertEqual((dossier / 'Convention - signé.pdf').read_bytes(), b'%PDF autre fichier deja la')
        self.assertEqual((dossier / 'Annexe - signé.pdf').read_bytes(), b'%PDF annexe signee')
        self.assertIn('COMPLETED', (dossier / 'Convention - preuve de signature.json').read_text(encoding='utf-8'))
        self.assertEqual((dossier / 'Convention.pdf').read_bytes(), self.convention)                   # original intact
        self.assertEqual(sig.etats(self.desk, 'nextcloud', ['/Dossiers/DEMO/Annexe - signé.pdf'])['/Dossiers/DEMO/Annexe - signé.pdf']['etat'], 'signe')
        ops = self.desk.db.execute("SELECT state FROM connexion_ops5652 WHERE provider='documenso'").fetchall()
        self.assertEqual([r[0] for r in ops], ['terminee'])
        for c in self.fake.calls:
            self.assertNotIn(JETON, c[1])                                              # jeton jamais dans une adresse

    def test_pdf_modifie_annule_le_recapitulatif(self):
        self.connecter_documenso()
        self.routes_envoi()
        recap = self.preparer()
        (self.root / 'Dossiers/DEMO/Annexe.pdf').write_bytes(pdf_fictif(3))
        with self.assertRaisesRegex(Stop, 'document_modifie_depuis_validation'):
            sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        self.assertFalse(self.posts('/envelope/create'))
        apres = sig.recapitulatif(self.desk, AVOCAT, recap['demande'])
        self.assertEqual(apres['etat'], 'a_revoir')
        self.assertEqual({o['etat'] for o in apres['operations']}, {'a_revalider'})
        with self.assertRaisesRegex(Stop, 'document_modifie_depuis_validation'):
            sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': apres['version'], 'empreinte': apres['empreinte'], 'relu': True})

    def test_annuler_puis_preparer_a_nouveau(self):
        self.connecter_documenso()
        recap = self.preparer()
        sig.annuler(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertEqual(sig.recapitulatif(self.desk, AVOCAT, recap['demande'])['etat'], 'annulee')
        nouveau = self.preparer(cle='cle-signature-0002')
        self.assertNotEqual(nouveau['demande'], recap['demande'])
        self.assertEqual({o['etat'] for o in nouveau['operations']}, {'a_valider'})    # nouvelle opération, jamais l'ancienne annulée

    def test_notification_secret_en_temps_constant_et_etat_relu(self):
        self.connecter_documenso()
        self.routes_envoi()
        recap = self.preparer()
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        corps = json.dumps({'event': 'DOCUMENT_COMPLETED', 'payload': {'id': 'envelope_abc123', 'status': 'COMPLETED',
                                                                        'documentUrl': 'https://autre.example.test/vol.pdf'}}).encode()
        self.fake.calls.clear()
        st, out = sig.notification_documenso(self.desk, {'HTTP_X_DOCUMENSO_SECRET': 'mauvais-secret'}, corps)
        self.assertEqual(st, '403 Forbidden')
        st, _ = sig.notification_documenso(self.desk, {}, corps)
        self.assertEqual(st, '403 Forbidden')
        self.assertFalse(self.fake.calls)
        self.fake.on('GET', '/api/v2/envelope/envelope_abc123', {'status': 'REJECTED', 'recipients': []})
        st, out = sig.notification_documenso(self.desk, {'HTTP_X_DOCUMENSO_SECRET': SECRET_NOTIF}, corps)
        self.assertEqual((st, out), ('200 OK', {'ok': True}))
        self.assertTrue(any(c[0] == 'GET' and c[1].endswith('/api/v2/envelope/envelope_abc123') for c in self.fake.calls))   # état relu
        self.assertFalse(any('autre.example.test' in c[1] for c in self.fake.calls))   # aucune adresse de la notification suivie
        self.assertEqual({f['etat'] for f in sig.recapitulatif(self.desk, AVOCAT, recap['demande'])['fichiers']}, {'refuse'})


class Certificat24(Fichiers):
    def setUp(self):
        super().setUp()

        def propfind(method, url, data, headers):
            self.assertIn('/remote.php/dav/files/avocat/Dossiers/DEMO/', url)
            ident = '4242' if 'Convention' in url else '4343'
            return ('<?xml version="1.0"?><d:multistatus xmlns:d="DAV:" xmlns:oc="http://owncloud.org/ns"><d:response><d:propstat><d:prop>'
                    '<oc:fileid>%s</oc:fileid></d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response></d:multistatus>' % ident).encode()
        self.fake.on('PROPFIND', '/remote.php/dav/files/', propfind)
        self.compteur = 0

        def partage(method, url, data, headers):
            self.compteur += 1
            return ocs({'request_id': 'req-%d' % self.compteur})
        self.fake.on('POST', '/apps/certificate24/api/v1/share', partage)

    def test_une_demande_par_pdf_champs_obligatoires_et_retour_du_signe(self):
        self.connecter_c24()
        recap = sig.preparer(self.desk, None, AVOCAT, {
            'cle': 'cle-signature-c24-01', 'dossier': base.MID, 'fichiers': self.fichiers(), 'prestataire': 'certificat24', 'parcours': 'autres',
            'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'}, {'prenom': '', 'nom': 'KERVILAC', 'courriel': 'contact@kervilac.example.test'}],
            'titre': 'Signature', 'champs': {}})
        self.assertEqual(len(recap['operations']), 2)                                  # un PDF par demande
        self.assertTrue(any('un PDF par demande' in a for a in recap['avertissements']))
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        envois = self.posts('/apps/certificate24/api/v1/share')
        self.assertEqual(len(envois), 2)
        corps = [json.loads(c[2]) for c in envois]
        self.assertEqual(sorted(c['file_id'] for c in corps), [4242, 4343])
        premier = next(c for c in corps if c['file_id'] == 4242)
        self.assertEqual(premier['options'], {'signed_save_mode': 'none'})             # Certificate24 ne range rien : AxiorHub range à côté
        self.assertEqual([r['type'] for r in premier['recipients']], ['email', 'email'])
        champs = premier['metadata']['signature_fields']
        self.assertEqual(premier['metadata']['version'], '1.0')
        self.assertEqual(sorted(c['recipient_idx'] for c in champs), [0, 1])
        self.assertTrue(all(c['page'] == 2 and c['width'] > 0 and c['height'] > 0 and c['id'] for c in champs))   # dernière page, en points
        self.assertAlmostEqual(champs[0]['y'], 0.84 * 842, delta=1)
        self.assertTrue(all('format=json' in c[1] and c[3].get('OCS-APIRequest') == 'true' for c in envois))
        self.fake.on('GET', '/apps/certificate24/api/v1/share/req-', ocs({'request_id': 'x', 'signed': '2026-12-04T10:00:00+00:00',
                                                                          'recipients': [{'value': 'paul.martin@example.test', 'signed': '2026-12-04T10:00:00+00:00'}]}))
        self.fake.on('GET', '/index.php/apps/certificate24/download/signed/', b'%PDF signe certificate24')
        etat = sig.actualiser(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertEqual({f['etat'] for f in etat['fichiers']}, {'termine'})
        dossier = self.root / 'Dossiers/DEMO'
        self.assertEqual((dossier / 'Convention - signé.pdf').read_bytes(), b'%PDF signe certificate24')
        self.assertEqual((dossier / 'Annexe - signé.pdf').read_bytes(), b'%PDF signe certificate24')
        self.assertIn('signature électronique simple', (dossier / 'Convention - preuve de signature.json').read_text(encoding='utf-8'))

    def test_je_signe_dans_mon_nextcloud(self):
        view = self.connecter_c24()
        cx.save(self.desk, *AVOCAT, {'provider': 'certificat24', 'id': view['id'], 'compte': 'avocat'})
        cx.test(self.desk, *AVOCAT, view['id'])
        recap = sig.preparer(self.desk, None, AVOCAT, {'cle': 'cle-signature-c24-02', 'fichiers': self.fichiers('Convention.pdf'), 'prestataire': 'certificat24',
                                                      'parcours': 'moi', 'moi': {'prenom': 'Claire', 'nom': 'ZORVAL', 'courriel': 'avocat@example.test'}, 'titre': 'Signature'})
        self.assertEqual(recap['dossier'] if 'dossier' in recap else base.MID, base.MID)
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        corps = json.loads(self.posts('/apps/certificate24/api/v1/share')[0][2])
        self.assertEqual(corps['recipients'], [{'type': 'user', 'value': 'avocat', 'display_name': 'Claire ZORVAL'}])
        self.assertNotIn('recipient_idx', corps['metadata']['signature_fields'][0])

    def test_hors_nextcloud_refuse(self):
        from agent import fichiers56103 as FI
        with self.assertRaisesRegex(Stop, 'certificat24_nextcloud_seulement'):     # fichier d'un dossier choisi sur le disque d'un poste
            sig._fileid(self.desk, FI.SourceLocale(self.desk, dossiers=[]), '/poste/Convention.pdf', None)


class Garde(Fichiers):
    def test_droits_politique_et_controles(self):
        self.connecter_documenso()
        base_data = {'cle': 'cle-signature-garde', 'prestataire': 'documenso', 'parcours': 'autres', 'titre': 'Objet',
                     'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'}]}
        for chemin in ('/Ailleurs/x.pdf', '/Dossiers/DEMO/absent.pdf', '/Dossiers/DEMO/../DEMO/Convention.pdf'):
            with self.assertRaisesRegex(Stop, 'introuvable'):
                sig.contexte(self.desk, None, AVOCAT, {'fichiers': [{'source': 'nextcloud', 'chemin': chemin}]})
        with self.assertRaisesRegex(Stop, 'introuvable'):
            sig.contexte(self.desk, None, AVOCAT, {'fichiers': [{'source': 'autre', 'chemin': '/Dossiers/DEMO/Convention.pdf'}]})
        (self.root / 'Dossiers/DEMO/Note.txt').write_text('texte', encoding='utf-8')
        with self.assertRaisesRegex(Stop, 'pdf_requis'):
            sig.contexte(self.desk, None, AVOCAT, {'fichiers': [{'source': 'nextcloud', 'chemin': '/Dossiers/DEMO/Note.txt'}]})
        (self.root / 'Dossiers/DEMO/Lettre confidentielle au confrère.pdf').write_bytes(pdf_fictif(1))
        with self.assertRaisesRegex(Stop, 'correspondance_confidentielle'):
            sig.preparer(self.desk, None, AVOCAT, {**base_data, 'fichiers': self.fichiers('Lettre confidentielle au confrère.pdf')})
        for signataires, code in (([{'prenom': 'A', 'nom': 'B', 'courriel': 'pas-une-adresse'}], 'courriel_invalide'),
                                  ([{'prenom': 'A', 'nom': 'B', 'courriel': 'a@example.test'}, {'prenom': 'C', 'nom': 'D', 'courriel': 'A@example.test'}], 'signataire_en_double'),
                                  ([], 'aucun_signataire')):
            with self.assertRaisesRegex(Stop, code):
                sig.preparer(self.desk, None, AVOCAT, {**base_data, 'cle': 'cle-' + code[:20], 'signataires': signataires, 'fichiers': self.fichiers('Convention.pdf')})
        with self.assertRaisesRegex(Stop, 'prestataire_indisponible'):
            sig.preparer(self.desk, None, AVOCAT, {**base_data, 'cle': 'cle-signature-yousign', 'prestataire': 'youtrust', 'fichiers': self.fichiers('Convention.pdf')})
        with self.assertRaisesRegex(Stop, 'champ_invalide'):
            sig.preparer(self.desk, None, AVOCAT, {**base_data, 'cle': 'cle-signature-champ', 'fichiers': self.fichiers('Convention.pdf'),
                                                  'champs': {'0': [{'signataire': 0, 'page': 9, 'x': 0.1, 'y': 0.1, 'l': 0.2, 'h': 0.1}]}})
        from agent import membres5650
        membres5650.set_reserve(self.desk.c['state_dir'], base.MID, ['avocat@example.test'])
        with self.assertRaisesRegex(Stop, 'dossier_reserve_tiers'):
            sig.preparer(self.desk, None, AVOCAT, {**base_data, 'cle': 'cle-signature-reserve', 'dossier': base.MID, 'fichiers': self.fichiers('Convention.pdf')})

    def test_routes_apercu_et_etats(self):
        env = {'HTTP_X_AXIORHUB_USER': 'avocat@example.test', 'HTTP_X_AXIORHUB_ROLE': 'avocat'}
        out = sig.api(env, self.desk, {}, '/p', 'm56117/signature/pdf', {'source': 'nextcloud', 'chemin': '/Dossiers/DEMO/Convention.pdf'}, 'GET')
        self.assertEqual((out['status'], out['kind']), ('200 OK', 'application/pdf'))
        self.assertTrue(out['body'].startswith(b'%PDF'))
        out = sig.api(env, self.desk, {}, '/p', 'm56117/signature/pdf', {'source': 'nextcloud', 'chemin': '/Ailleurs/secret.pdf'}, 'GET')
        self.assertEqual(out['status'], '404 Not Found')
        out = sig.api({**env, 'HTTP_X_AXIORHUB_ROLE': 'client'}, self.desk, {}, '/p', 'm56117/signature/demandes', {}, 'GET')
        self.assertEqual(out['status'], '403 Forbidden')
        self.assertFalse(sig.allowed('lecteur', 'GET', 'm56117/signature/demandes'))
        self.assertEqual(sig.etats(self.desk, 'nextcloud', ['/Dossiers/DEMO/Convention.pdf']), {})

    def test_circuit_dossier_travaux(self):
        from unittest.mock import patch
        from agent import modele5651
        with patch.object(modele5651, 'documents', lambda desk, mid, *a, **k: [{'path': '/Dossiers/DEMO/Convention.pdf', 'name': 'Convention.pdf'}]):
            html = cx.matter_panel_html(self.desk, '/p', base.MID, 'avocat@example.test')
        self.assertIn('data-v117s-ouvrir', html)
        self.assertIn('data-chemin="/Dossiers/DEMO/Convention.pdf"', html)
        self.assertIn('/static/v56117-signature.js', html)
        from agent import web440
        self.assertIn('/static/v56117-signature.js', web440.STATIC)
        self.assertIn('/static/v56117-signature.css', web440.STATIC)


class Adaptateurs(base.Base):
    """Yousign et DocuSign étendus à plusieurs PDF ; l'envoi d'origine (un PDF) reste celui de ``test_v5652``."""

    def test_yousign_plusieurs_documents_expiration_et_emplacements(self):
        view = self.connect('youtrust')
        ad = cx.adapter(self.desk, cx._row(self.desk, view['id']))
        self.fake.on('POST', '/v3/signature_requests', {'id': 'sr-9'})
        compte = iter(['doc-a', 'doc-b'])
        self.fake.on('POST', '/signature_requests/sr-9/documents', lambda *a: {'id': next(compte)})
        self.fake.on('POST', '/signature_requests/sr-9/signers', {'id': 'sg'})
        self.fake.on('POST', '/signature_requests/sr-9/activate', {'status': 'ongoing'})
        champ = {'signataire': 0, 'page': 2, 'x': 300.4, 'y': 700.2, 'largeur': 150, 'hauteur': 20}
        out = ad.call('signature.send_approved', {'title': 'Lot', 'reference': 'op-x', 'expiration': '2030-01-31',
                                                  'signers': [{'first_name': 'Paul', 'last_name': 'MARTIN', 'email': 'paul.martin@example.test'}],
                                                  'documents': [{'nom': 'a.pdf', 'contenu': b'%PDF a', 'champs': [champ]}, {'nom': 'b.pdf', 'contenu': b'%PDF b', 'champs': [dict(champ, page=1)]}]})
        self.assertEqual(out['documents_distants'], ['doc-a', 'doc-b'])
        creation = json.loads([c for c in self.fake.calls if c[1].endswith('/v3/signature_requests')][0][2])
        self.assertEqual(creation['expiration_date'], '2030-01-31')
        signer = json.loads([c for c in self.fake.calls if c[1].endswith('/signers')][0][2])
        self.assertEqual([(f['document_id'], f['page'], f['x'], f['width'], f['height']) for f in signer['fields']], [('doc-a', 2, 300, 150, 37), ('doc-b', 1, 300, 150, 37)])

    def test_docusign_plusieurs_documents(self):
        view = self.connect('docusign', oauth=True)
        ad = cx.adapter(self.desk, cx._row(self.desk, view['id']))
        self.fake.on('POST', '/envelopes', {'envelopeId': 'env-1', 'status': 'sent'})
        out = ad.call('signature.send_approved', {'title': 'Lot', 'reference': 'op-y', 'expiration_jours': 10,
                                                  'signers': [{'first_name': 'Anne', 'last_name': 'DURAND', 'email': 'anne.durand@example.test', 'order': 1}],
                                                  'documents': [{'nom': 'a.pdf', 'contenu': b'%PDF a', 'champs': [{'signataire': 0, 'page': 1, 'x': 10, 'y': 20, 'largeur': 1, 'hauteur': 1}]},
                                                                {'nom': 'b.pdf', 'contenu': b'%PDF b', 'champs': []}]})
        self.assertEqual(out['documents_distants'], ['1', '2'])
        env = json.loads([c for c in self.fake.calls if c[1].endswith('/envelopes')][0][2])
        self.assertEqual([d['documentId'] for d in env['documents']], ['1', '2'])
        self.assertEqual(env['recipients']['signers'][0]['tabs']['signHereTabs'], [{'documentId': '1', 'pageNumber': '1', 'xPosition': '10', 'yPosition': '20'}])
        self.assertEqual(env['notification']['expirations']['expireAfter'], '10')


if __name__ == '__main__':
    unittest.main()

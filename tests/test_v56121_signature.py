"""5.6.121 (lot SG) : signature électronique hybride — horodatage RFC 3161 (SG2), coffre de preuve (SG5), page « Signature électronique »,
DocuSeal (SG1 : connecteur et installation par boutons), niveau choisi chez les prestataires qualifiés (SG3), acte d'avocat électronique
supervisé (SG4). Données fictives (DOS-001, example.test).

Aucun service réel : faux horodateur RFC 3161 (autorité fictive créée à l'exécution), faux DocuSeal et faux prestataires (fabrique HTTP
simulée), machine simulée pour le lanceur root de DocuSeal, pilote simulé pour l'e-acte ; toute résolution de nom hors de la boucle locale
lève une erreur.
"""
import base64
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import socket
import unittest
from unittest.mock import patch
import zipfile

import test_v5652 as base
import test_v56117_signature as t117
from faux_docuseal56121 import CLE as CLE_DS, FauxDocuSeal
from faux_eacte56121 import FauxPilote
from faux_horodateur56121 import Autorite, FabriqueHTTP
from agent import coffre_preuve56121 as C, connexions5652 as cx, data_policy5689 as dp, docuseal_serveur56121 as DSS, eacte56121 as EA
from agent import ebarreau56121 as EB, envoi_portail56111 as EP, horodatage56121 as H, signature56117 as sig, signature_page56121 as P
from agent.common import Stop

AVOCAT, ASSISTANT, ADMIN = ('avocat@example.test', 'avocat'), ('assistant@example.test', 'assistant'), ('admin@example.test', 'administrateur')
ROOT = Path(__file__).resolve().parents[1]
_VRAI_GETADDRINFO = socket.getaddrinfo


def _getaddrinfo_local(hote, *a, **k):
    if str(hote) not in ('127.0.0.1', 'localhost', '::1'):
        raise OSError('résolution refusée pendant les essais : %s' % hote)
    return _VRAI_GETADDRINFO(hote, *a, **k)


def racine_lanceur():
    spec = importlib.util.spec_from_file_location('configure_docuseal_essai', str(ROOT / 'configure-docuseal-serveur.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Base(t117.Fichiers):
    def setUp(self):
        super().setUp()
        p = patch('socket.getaddrinfo', _getaddrinfo_local)
        p.start()
        self.addCleanup(p.stop)
        self.autorite = Autorite()
        self.tsa = FabriqueHTTP(self.autorite)
        p = patch.object(H, 'HTTP_FABRIQUE', self.tsa)
        p.start()
        self.addCleanup(p.stop)
        self.ds = FauxDocuSeal()

    def regler_horodatage(self, **extra):
        data = {'url': 'https://horodatage.example.test/tsa', 'nom': 'Horodateur fictif', 'qualifie': True, 'compte': 'cabinet-fictif',
                'mot_de_passe': 'mdp-horodatage-fictif', 'chaine': self.autorite.racine_pem(), 'version': H.reglages(self.desk)['version']}
        data.update(extra)
        return H.enregistrer(self.desk, ADMIN, data)

    def connecter_docuseal(self):
        self.fake.routes = [r for r in self.fake.routes if 'signature.example.test' not in r[1]]
        for meth in ('GET', 'POST'):
            self.fake.on(meth, 'signature.example.test', lambda m, u, d, h: self.ds.traiter(m, u, d, h))
        vue = cx.save(self.desk, *AVOCAT, {'provider': 'docuseal', 'adresse': 'https://signature.example.test', 'jeton': CLE_DS,
                                           'cap_signature_send_approved': True})
        out = cx.test(self.desk, *AVOCAT, vue['id'])
        self.assertTrue(out['ok'], out)
        return vue

    def demande_docuseal(self, **extra):
        data = {'cle': 'cle-sg121-0001', 'dossier': base.MID, 'fichiers': self.fichiers(), 'prestataire': 'docuseal', 'parcours': 'autres',
                'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'},
                                {'prenom': 'Anne', 'nom': 'DURAND', 'courriel': 'anne.durand@example.test'}],
                'ordre_impose': True, 'titre': 'Convention d’honoraires KERVILAC', 'niveau_demande': 'simple'}
        data.update(extra)
        recap = sig.preparer(self.desk, None, AVOCAT, data)
        return recap


# ================================================================================================ SG2 : horodatage
class Horodatage(Base):
    def test_requete_ne_porte_que_l_empreinte_et_jeton_verifie(self):
        self.regler_horodatage()
        document = b'%PDF-1.4 convention fictive DOS-001'
        out = H.horodater(self.desk, AVOCAT, hashlib.sha256(document).digest(), base.MID)
        v = out['verification']
        self.assertEqual((v['niveau'], v['chaine'], v['empreinte_ok'], v['nonce_ok']), ('verifie', 'verifiee', True, True))
        self.assertTrue(v['identifiant_certificat'])
        self.assertIn('Horodateur fictif ZORVAL', v['prestataire'])
        methode, url, entetes = self.tsa.appels[-1]
        self.assertEqual((methode, entetes['Content-Type']), ('POST', 'application/timestamp-query'))
        self.assertTrue(entetes['Authorization'].startswith('Basic '))
        self.assertEqual(self.autorite.recues[-1], hashlib.sha256(document).hexdigest())   # seule l'empreinte est partie
        autre = H.verifier(out['jeton'], hashlib.sha256(b'autre document').digest(), H.ancres(self.desk))
        self.assertEqual((autre['niveau'], autre['empreinte_ok']), ('echec', False))
        sans_chaine = H.verifier(out['jeton'], hashlib.sha256(document).digest(), [])
        self.assertEqual(sans_chaine['niveau'], 'signature_seule')
        etrangere = H.verifier(out['jeton'], hashlib.sha256(document).digest(), [Autorite().racine_der()])
        self.assertEqual(etrangere['niveau'], 'echec')

    def test_reponses_refusees_ou_trompeuses_rien_garde(self):
        self.regler_horodatage()
        e = hashlib.sha256(b'x').digest()
        for mode, code in (('refus', 'horodatage_refuse'), ('autre_empreinte', 'empreinte_differente'), ('autre_nonce', 'nonce_different')):
            self.autorite.mode = mode
            with self.subTest(mode=mode), self.assertRaisesRegex(Stop, code):
                H.horodater(self.desk, AVOCAT, e)

    def test_local_strict_et_non_regle_aucune_tentative(self):
        with self.assertRaisesRegex(Stop, 'horodateur_non_regle'):
            H.horodater(self.desk, AVOCAT, hashlib.sha256(b'x').digest())
        self.regler_horodatage()
        dp.enregistrer(self.desk, {'mode': 'local_strict', 'perimetre': 'Serveur du cabinet', 'version': self.desk.settings(dp.KEY, {}).get('revision', 0)}, ADMIN[0])
        with self.assertRaisesRegex(Stop, 'mode_local_strict'):
            H.horodater(self.desk, AVOCAT, hashlib.sha256(b'x').digest())
        self.assertEqual(self.tsa.appels, [])

    def test_reglage_secrets_au_coffre_et_registre(self):
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            H.enregistrer(self.desk, ASSISTANT, {'url': 'https://horodatage.example.test/tsa'})
        with self.assertRaisesRegex(Stop, 'adresse_horodateur_invalide'):
            self.regler_horodatage(url='http://horodatage.example.test/tsa')
        with self.assertRaisesRegex(Stop, 'chaine_invalide'):
            self.regler_horodatage(chaine='pas un certificat')
        self.regler_horodatage()
        r = H.reglages(self.desk)
        self.assertTrue(r['mot_de_passe'] and r['chaine'] and r['qualifie'])
        brut = json.dumps(self.desk.settings(H.CLE, {}))
        self.assertNotIn('mdp-horodatage-fictif', brut)
        page = H.section_html(self.desk, True)
        self.assertNotIn('mdp-horodatage-fictif', page)
        self.assertIn('BEGIN CERTIFICATE', page)
        with self.assertRaisesRegex(Stop, 'version_en_conflit'):
            self.regler_horodatage(version=0)
        self.assertIn('horodatage', dp.OUTILS)
        out = H.tester(self.desk, ADMIN)
        self.assertTrue(out['ok'], out)


    def test_ecran_dit_la_verification_sans_pyhanko(self):
        with patch.object(H, 'pyhanko_disponible', lambda: False), patch.object(H, '_poste', lambda: False):
            self.assertIn('Serveur Linux : la vérification se fait sans pyHanko', H.section_html(self.desk, False))
        with patch.object(H, 'pyhanko_disponible', lambda: False), patch.object(H, '_poste', lambda: True):
            self.assertIn('pyHanko absent sur ce poste', H.section_html(self.desk, False))
        with patch.object(H, 'pyhanko_disponible', lambda: True):
            self.assertIn('pyHanko installé', H.section_html(self.desk, False))


# ================================================================================================ SG1 + SG5 : DocuSeal, preuve
class DocuSealEtPreuve(Base):
    def test_envoi_suivi_preuve_horodatage_export(self):
        self.connecter_docuseal()
        self.regler_horodatage()
        self.assertIn('docuseal', [p['id'] for p in sig.prestataires(self.desk, *AVOCAT)])
        recap = self.demande_docuseal()
        self.assertEqual(recap['niveau'], 'signature électronique simple')
        self.assertFalse([a for a in self.ds.appels if a[1] == '/api/templates/pdf'])        # rien ne part à la préparation
        out = sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        self.assertEqual(out['etat'], 'envoyee')
        modele = next(a for a in self.ds.appels if a[1] == '/api/templates/pdf')
        corps = json.loads(modele[2])
        self.assertEqual(len(corps['documents']), 2)
        self.assertEqual(base64.b64decode(corps['documents'][0]['file']), self.convention)
        self.assertEqual({c['role'] for c in corps['documents'][0]['fields']}, {'Signataire 1', 'Signataire 2'})
        soumission = next(a for a in self.ds.appels if a[1] == '/api/submissions')
        sc = json.loads(soumission[2])
        self.assertEqual(sc['order'], 'preserved')
        self.assertTrue(all(s['require_email_2fa'] for s in sc['submitters']))             # code à usage unique toujours demandé
        self.assertEqual(soumission[3]['X-Auth-Token'], CLE_DS)
        sid = next(iter(self.ds.soumissions))
        self.ds.completer(sid)
        etat = sig.actualiser(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertEqual({f['etat'] for f in etat['fichiers']}, {'termine'})
        dossier = self.root / 'Dossiers/DEMO'
        self.assertTrue((dossier / 'Convention - signé.pdf').read_bytes().startswith(b'%PDF'))
        self.assertTrue((dossier / 'Convention - preuve de signature.pdf').is_file())     # journal d'audit de DocuSeal
        self.assertIn('email_verified', (dossier / 'Convention - relevé de signature.json').read_text(encoding='utf-8'))
        coffre = C.constituer_depuis_signature(self.desk, None, AVOCAT, recap['demande'])
        natures = [x['nature'] for x in coffre['elements']]
        self.assertEqual(natures.count('document_signe'), 2)
        self.assertIn('journal_audit', natures)
        self.assertIn('journal_identifications', natures)
        self.assertEqual(coffre['niveau'], 'signature électronique simple')
        self.assertEqual(C.constituer_depuis_signature(self.desk, None, AVOCAT, recap['demande'])['coffre'], coffre['coffre'])   # un seul coffre
        apres = C.horodater(self.desk, AVOCAT, coffre['coffre'])
        self.assertEqual(apres['etat'], 'horodate')
        jetons = [x for x in apres['elements'] if x['nature'] == 'jeton']
        self.assertEqual(len(jetons), 3)                                                    # deux documents + le manifeste
        self.assertTrue(all('Jeton vérifié' in x['horodatage'] for x in apres['elements'] if x['nature'] in ('document_signe', 'manifeste')))
        with self.assertRaisesRegex(Stop, 'rien_a_horodater'):
            C.horodater(self.desk, AVOCAT, coffre['coffre'])
        self.assertTrue(C.verifier(self.desk, AVOCAT, coffre['coffre'])['ok'])
        nom, octets = C.exporter(self.desk, AVOCAT, coffre['coffre'])
        z = zipfile.ZipFile(io.BytesIO(octets))
        noms = set(z.namelist())
        self.assertTrue({'NOTICE-VERIFICATION.txt', 'SHA256SUMS', 'chaine-horodateur.pem', 'manifeste-1.json', 'manifeste-1.json.tsr'} <= noms)
        self.assertIn('openssl ts -verify', z.read('NOTICE-VERIFICATION.txt').decode('utf-8'))
        manifeste = json.loads(z.read('manifeste-1.json'))
        self.assertEqual(manifeste['niveau_de_signature'], 'signature électronique simple')
        for ligne in z.read('SHA256SUMS').decode().splitlines():
            empreinte, fichier = ligne.split('  ', 1)
            self.assertEqual(hashlib.sha256(z.read(fichier)).hexdigest(), empreinte)
        fichier = next(x['fichier'] for x in apres['elements'] if x['nature'] == 'document_signe')     # altération hors d'AxiorHub
        (Path(self.desk.c['state_dir']) / C.DOSSIER / coffre['coffre'] / fichier).write_bytes(b'%PDF altere')
        self.assertFalse(C.verifier(self.desk, AVOCAT, coffre['coffre'])['ok'])
        self.assertTrue((Path(self.desk.c['state_dir']) / C.DOSSIER / coffre['coffre'] / fichier).is_file())   # rien supprimé

    def test_jamais_qualifiee_et_adresse_de_fichier_etrangere(self):
        self.connecter_docuseal()
        with self.assertRaisesRegex(Stop, 'niveau_non_propose'):
            self.demande_docuseal(niveau_demande='qualifiee')
        recap = self.demande_docuseal()
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        sid = next(iter(self.ds.soumissions))
        self.ds.completer(sid)
        self.ds.origine = 'https://autre.example.test'                                     # liens vers une autre adresse : refusés
        sig.actualiser(self.desk, AVOCAT, {'demande': recap['demande']})
        self.assertFalse((self.root / 'Dossiers/DEMO/Convention - signé.pdf').exists())
        self.assertFalse(any('autre.example.test' in c[1] for c in self.fake.calls))
        self.assertIn('qualifiée', sig.message('niveau_non_propose') + P.message('docuseal_jamais_qualifiee'))

    def test_coffre_avant_signature_et_droits(self):
        self.connecter_docuseal()
        recap = self.demande_docuseal()
        with self.assertRaisesRegex(Stop, 'signature_non_terminee|aucun_document_signe'):
            C.constituer_depuis_signature(self.desk, None, AVOCAT, recap['demande'])
        with self.assertRaisesRegex(Stop, 'introuvable'):
            C.constituer_depuis_signature(self.desk, None, ASSISTANT, recap['demande'])
        with self.assertRaisesRegex(Stop, 'introuvable'):
            C.coffre(self.desk, AVOCAT, 'cp121-' + '0' * 20)


# ================================================================================================ SG3 : niveau chez les prestataires qualifiés
class NiveauQualifie(Base):
    def connecter_yousign(self):
        vue = self.connect('youtrust', caps=('signature.send_approved',))
        cx.test(self.desk, *AVOCAT, vue['id'])
        self.fake.on('POST', '/v3/signature_requests', {'id': 'sr-1', 'status': 'draft'})
        self.fake.on('POST', '/signature_requests/sr-1/documents', {'id': 'doc-1'})
        self.fake.on('POST', '/signature_requests/sr-1/signers', {'id': 'sg-1'})
        self.fake.on('POST', '/signature_requests/sr-1/activate', {'status': 'ongoing'})
        return vue

    def preparer(self, prestataire, niveau, **extra):
        data = {'cle': 'cle-sg121-%s-%s' % (prestataire, niveau), 'dossier': base.MID, 'fichiers': self.fichiers('Convention.pdf'), 'prestataire': prestataire,
                'parcours': 'autres', 'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test', 'telephone': '+33600000000'}],
                'titre': 'Acte KERVILAC', 'niveau_demande': niveau}
        data.update(extra)
        return sig.preparer(self.desk, None, AVOCAT, data)

    def test_yousign_qualifiee_et_avancee(self):
        self.connecter_yousign()
        recap = self.preparer('youtrust', 'qualifiee')
        self.assertEqual(recap['niveau'], 'signature électronique qualifiée (eIDAS)')
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        signer = json.loads(next(c for c in self.fake.calls if c[1].endswith('/signers'))[2])
        self.assertEqual((signer['signature_level'], signer['signature_authentication_mode']), ('qualified_electronic_signature', None))
        recap = self.preparer('youtrust', 'avancee')
        self.fake.calls.clear()
        sig.valider(self.desk, None, AVOCAT, {'demande': recap['demande'], 'version': recap['version'], 'empreinte': recap['empreinte'], 'relu': True})
        signer = json.loads(next(c for c in self.fake.calls if c[1].endswith('/signers'))[2])
        self.assertEqual((signer['signature_level'], signer['signature_authentication_mode'], signer['info']['phone_number']),
                         ('advanced_electronic_signature', 'otp_sms', '+33600000000'))
        with self.assertRaisesRegex(Stop, 'telephone_requis'):
            self.preparer('youtrust', 'avancee', cle='cle-sg121-sans-tel', signataires=[{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'}])

    def test_certificat24_simple_seulement(self):
        self.fake.on('POST', '/apps/certificate24/api/v1/settings/account/check', t117.ocs({'url': t117.NUAGE}))
        vue = cx.save(self.desk, *AVOCAT, {'provider': 'certificat24', 'cle_acces': t117.CLE_C24, 'cap_signature_send_approved': True})
        cx.test(self.desk, *AVOCAT, vue['id'])
        with self.assertRaisesRegex(Stop, 'niveau_non_propose'):
            self.preparer('certificat24', 'qualifiee')


# ================================================================================================ page
class Page(Base):
    def test_voies_poste_et_serveur(self):
        self.desk.c['docuseal56121_installation'] = 'poste'
        vs = {v['id']: v for v in P.voies(self.desk, *AVOCAT)}
        self.assertFalse(vs['docuseal']['disponible'])
        self.assertIn('Windows ou macOS', vs['docuseal']['raison'])
        self.desk.c['docuseal56121_installation'] = 'paquet'
        self.connecter_docuseal()
        vs = {v['id']: v for v in P.voies(self.desk, *AVOCAT)}
        self.assertTrue(vs['docuseal']['disponible'])
        self.assertEqual(vs['docuseal']['prestataires'][0]['niveaux'], ['simple'])
        html = P.page_html(self.desk, '/p', {'dossier': base.MID}, *AVOCAT)
        for texte in ('Signature électronique', 'Voir ce qui part', 'Convention.pdf', 'DocuSeal (serveur du cabinet)', 'Coffres de preuve',
                      'Acte d’avocat électronique'):
            self.assertIn(texte, html)

    def test_apercu_sans_reseau_et_politique(self):
        self.desk.c['docuseal56121_installation'] = 'paquet'
        self.connecter_docuseal()
        self.fake.calls.clear()
        out = P.apercu(self.desk, None, AVOCAT, {'voie': 'docuseal', 'prestataire': 'docuseal', 'niveau': 'simple', 'dossier': base.MID,
                                                  'fichiers': self.fichiers('Convention.pdf')})
        self.assertEqual(out['documents'][0]['sha256'], hashlib.sha256(self.convention).hexdigest())
        self.assertIn('signature.example.test', out['destination'])
        self.assertTrue(out['autorise'])
        self.assertEqual(self.fake.calls, [])
        with self.assertRaisesRegex(Stop, 'niveau_non_propose'):
            P.apercu(self.desk, None, AVOCAT, {'voie': 'docuseal', 'prestataire': 'docuseal', 'niveau': 'qualifiee', 'fichiers': self.fichiers('Convention.pdf')})
        with self.assertRaisesRegex(Stop, 'voie_indisponible'):
            P.apercu(self.desk, None, AVOCAT, {'voie': 'signaturepdf', 'fichiers': self.fichiers('Convention.pdf')})

    def test_parametres_signer_envoyer(self):
        self.desk.c['docuseal56121_installation'] = 'paquet'
        page = cx.settings_html(self.desk, '/p', *ADMIN, {'famille': 'signer_envoyer'}, 'https://pilote.example.test/p/connexions-retour')
        for texte in ('id="sg121-docuseal"', 'DocuSeal sur ce serveur (signatures courantes', 'Horodatage qualifié (RFC 3161)', 'DocuSeal (auto-hébergé)'):
            self.assertIn(texte, page)
        page = cx.settings_html(self.desk, '/p', *ASSISTANT, {'famille': 'signer_envoyer'}, '')
        self.assertNotIn('id="sg121-docuseal"', page)                                  # installation : administrateur seulement

    def test_routes_et_roles(self):
        self.assertTrue(P.allowed('assistant', 'POST', 'm56121/signature/apercu'))
        self.assertTrue(P.allowed('avocat', 'GET', 'm56121/signature/coffre/archive?id=x'))
        self.assertFalse(P.allowed('avocat', 'POST', 'm56121/signature/coffre/supprimer'))
        self.assertFalse(P.allowed('avocat', 'DELETE', 'm56121/signature/coffre'))
        self.assertFalse(P.allowed('invite', 'GET', 'm56121/signature/etat'))


# ================================================================================================ SG1 : installation de DocuSeal (lanceur root simulé)
class Systeme:
    def __init__(self, racine):
        self.appels = []
        self.racine = racine
        self.ecoute = []

    def executer(self, args):
        self.appels.append(args)
        if args[:2] == ['docker', 'version']:
            return 0, '27.0.0'
        if args[:2] == ['ss', '-Hltn']:
            return 0, '\n'.join('LISTEN 0 128 %s:%d 0.0.0.0:*' % (a, p) for a, p in self.ecoute)
        if args[:3] == ['docker', 'image', 'inspect']:
            return 0, json.dumps(['docker.io/docuseal/docuseal@sha256:' + racine_lanceur().EMPREINTE_IMAGE])
        if args[:2] == ['systemctl', 'enable']:
            self.ecoute.append(('127.0.0.1', 8750))
        return 0, ''


class Lanceur(unittest.TestCase):
    def setUp(self):
        import tempfile
        self.R = racine_lanceur()
        self.tmp = Path(tempfile.mkdtemp())
        self.sys = Systeme(self.tmp)
        self.systeme = self.R.Systeme(self.tmp, executer=self.sys.executer, sonder=lambda port, chemin='/': 200, attendre=lambda s: None, memoire=4 * 1024 ** 3)

    def test_empreinte_relevee_et_unite_boucle_locale(self):
        self.assertTrue(self.R.empreinte_relevee())
        self.assertEqual(self.R.EMPREINTE_IMAGE, '584721be5dc8ca58cbb91213d0e1f8e80ac661593fc3f33f0796d9f00f6425bd')
        unite = self.R.contenu_unite(8750)
        self.assertIn('--publish 127.0.0.1:8750:3000', unite)
        self.assertIn('--pull never', unite)
        self.assertIn('docuseal/docuseal:3.4.2@sha256:' + self.R.EMPREINTE_IMAGE, unite)
        with self.assertRaises(self.R.Refus):
            self.R.valider_demande({'action': 'installer', 'empreinte': 'abc'})
        with self.assertRaises(self.R.Refus):
            self.R.valider_demande({'action': 'preparer', 'exposition': 'mandataire'})
        with self.assertRaises(self.R.Refus):
            self.R.valider_demande({'action': 'preparer', 'exposition': 'mandataire', 'adresse_publique': 'http://signature.example.test'})
        d = self.R.valider_demande({'action': 'preparer', 'exposition': 'mandataire', 'adresse_publique': 'https://signature.example.test', 'commande': 'rm'})
        self.assertNotIn('commande', d)

    def test_installer_puis_desinstaller_donnees_gardees(self):
        etapes = []
        prive = self.R.traiter(self.systeme, {'action': 'preparer', 'exposition': 'mandataire', 'adresse_publique': 'https://signature.example.test'},
                               {}, etapes.append, lambda: False)
        recap = prive['recapitulatif']
        self.assertEqual((recap['port'], recap['empreinte'], recap['exposition']), (8750, self.R.EMPREINTE_IMAGE, 'mandataire'))
        self.assertIn('ProxyPass / http://127.0.0.1:8750/', recap['mandataire'])
        self.assertFalse(any(a[:2] == ['docker', 'pull'] for a in self.sys.appels))           # préparer : rien n'est téléchargé
        with self.assertRaisesRegex(self.R.Refus, 'empreinte_differente'):
            self.R.traiter(self.systeme, {'action': 'installer', 'empreinte': 'f' * 64}, prive, etapes.append, lambda: False)
        prive = self.R.traiter(self.systeme, {'action': 'installer', 'empreinte': recap['empreinte']}, prive, etapes.append, lambda: False)
        self.assertTrue(prive['installe'])
        env = (self.tmp / 'etc/axiorhub-mail-agent/docuseal.env').read_text(encoding='utf-8')
        self.assertIn('HOST=signature.example.test', env)
        self.assertIn('FORCE_SSL=true', env)
        self.assertNotIn('SECRET_KEY_BASE', json.dumps(self.R.etat_public(self.systeme, prive, {})))
        prive = self.R.traiter(self.systeme, {'action': 'desinstaller'}, prive, etapes.append, lambda: False)
        self.assertFalse(any(a[:2] == ['rm', '-rf'] for a in self.sys.appels))                # données gardées par défaut
        self.assertIn('desinstalle_le', prive)

    def test_pilotage_installe_par_la_mise_a_jour(self):
        appels = []
        systemd, lanceurs, dossier = self.tmp / 'systemd', self.tmp / 'lanceurs', self.tmp / 'demandes'
        systemd.mkdir()
        out = self.R.installer_pilotage(source=ROOT, lanceurs=lanceurs, systemd=systemd, dossier=dossier, executer=appels.append, sortie=lambda *a: None)
        self.assertTrue((lanceurs / 'configure-docuseal-serveur.py').is_file())
        self.assertIn(['systemctl', 'enable', '--now', 'axiorhub-docuseal-demande.path'], appels)
        self.assertIn('/usr/local/lib/axiorhub-mail-agent/configure-docuseal-serveur.py --appliquer-demande',
                      (systemd / 'axiorhub-docuseal-demande.service').read_text(encoding='utf-8'))
        self.assertTrue(out['active'])
        self.assertIn('axiorhub-docuseal-demande.path', (ROOT / 'deploy' / 'debian' / 'prerm').read_text(encoding='utf-8'))

    def test_empreinte_a_relever_bloque(self):
        with patch.object(self.R, 'EMPREINTE_IMAGE', 'à relever'):
            prive = self.R.traiter(self.systeme, {'action': 'preparer'}, {}, lambda t: None, lambda: False)
            self.assertEqual(prive['recapitulatif']['empreinte'], '')
            with self.assertRaisesRegex(self.R.Refus, 'empreinte_a_relever'):
                self.R.installer(self.systeme, prive, {'action': 'installer', 'empreinte': 'a' * 64}, lambda t: None, lambda: False)


class InterfaceDocuSeal(Base):
    def test_poste_non_propose_et_demande_confirmee(self):
        self.desk.c['docuseal56121_installation'] = 'poste'
        self.assertIn('Windows ou macOS', DSS.section_html(self.desk))
        with self.assertRaisesRegex(Stop, 'installation_poste'):
            DSS.demander(self.desk, ADMIN[0], {'action': 'preparer'})
        self.desk.c['docuseal56121_installation'] = 'paquet'
        DSS.dossier(self.desk).mkdir()
        out = DSS.demander(self.desk, ADMIN[0], {'action': 'preparer', 'exposition': 'boucle'})
        self.assertEqual(out['action'], 'preparer')
        self.assertTrue((DSS.dossier(self.desk) / 'demande.json').is_file())
        with self.assertRaisesRegex(Stop, 'demande_en_cours'):
            DSS.demander(self.desk, ADMIN[0], {'action': 'preparer'})
        (DSS.dossier(self.desk) / 'demande.json').unlink()
        with self.assertRaisesRegex(Stop, 'recapitulatif_requis'):
            DSS.demander(self.desk, ADMIN[0], {'action': 'installer', 'empreinte': DSS.racine().EMPREINTE_IMAGE})
        with self.assertRaisesRegex(Stop, 'confirmation_requise'):
            DSS.demander(self.desk, ADMIN[0], {'action': 'desinstaller'})
        with self.assertRaisesRegex(Stop, 'confirmation_donnees_requise'):
            DSS.demander(self.desk, ADMIN[0], {'action': 'desinstaller', 'confirmer': True, 'supprimer_donnees': True})
        html = DSS.section_html(self.desk)
        self.assertIn('Préparer l’installation', html)


# ================================================================================================ SG4 : acte d'avocat électronique
class ActeElectronique(Base):
    def preparer(self):
        return EA.preparer(self.desk, None, AVOCAT, {'dossier': base.MID, 'fichiers': self.fichiers(), 'objet': 'Convention KERVILAC',
                                                     'signataires': [{'prenom': 'Paul', 'nom': 'MARTIN', 'courriel': 'paul.martin@example.test'},
                                                                     {'prenom': 'Anne', 'nom': 'DURAND', 'courriel': 'anne.durand@example.test', 'telephone': '+33600000001'}]})

    def test_parcours_complet_sans_envoi_puis_coffre(self):
        pilote = FauxPilote()
        with patch.object(EA, 'PILOTE_FABRIQUE', lambda controle: pilote):
            v = self.preparer()
            self.assertEqual([x['id'] for x in v['etapes']], ['ouvrir', 'session', 'nouvel_acte', 'objet', 'signataire:0', 'signataire:1',
                                                             'document:0', 'document:1', 'proposer_envoi'])
            while v['etat'] in ('prepare', 'en_cours'):
                v = EA.etape(self.desk, AVOCAT, v['acte'])
        self.assertEqual(v['etat'], 'pret_a_envoyer')
        self.assertEqual(pilote.acte['objet'], 'Convention KERVILAC')
        self.assertEqual([s['Nom'] for s in pilote.acte['signataires']], ['MARTIN', 'DURAND'])
        self.assertEqual(len(pilote.acte['documents']), 2)
        self.assertNotIn(('cliquer', 'Envoyer en signature'), pilote.actions)                     # jamais cliqué par AxiorHub
        self.assertEqual(pilote.actions[-1], ('signaler', 'Envoyer en signature'))
        with self.assertRaisesRegex(Stop, 'deja_pret'):
            EA.etape(self.desk, AVOCAT, v['acte'])
        v = EA.envoye(self.desk, AVOCAT, v['acte'])
        c = C.etat(self.desk, AVOCAT, v['coffre'])
        self.assertEqual(c['etat'], 'a_completer')
        self.assertEqual([x['nature'] for x in c['elements']].count('document'), 2)
        c = C.ajouter_accuse(self.desk, AVOCAT, v['coffre'], 'accuse-plateforme.pdf', b'%PDF accuse fictif')
        self.assertEqual(c['etat'], 'constitue')

    def test_connexion_rendue_et_arret(self):
        pilote = FauxPilote(connecte=False)
        with patch.object(EA, 'PILOTE_FABRIQUE', lambda controle: pilote):
            v = self.preparer()
            EA.etape(self.desk, AVOCAT, v['acte'])
            out = EA.etape(self.desk, AVOCAT, v['acte'])
            self.assertEqual((out['etat'], out['message']), ('connexion_requise', EA.MESSAGES['connexion_requise']))
            self.assertFalse([a for a in pilote.actions if a[0] == 'remplir'])                  # rien saisi
            pilote.connecte = True
            EA.reprendre(self.desk, AVOCAT, v['acte'])
            EA.etape(self.desk, AVOCAT, v['acte'])
            EA.arreter(self.desk, AVOCAT, v['acte'])
            with self.assertRaisesRegex(Stop, 'arrete'):
                EA.etape(self.desk, AVOCAT, v['acte'])

    def test_arret_pendant_une_etape_et_garde_fous(self):
        acte = {}

        def fabrique(controle):
            def ctl():
                if len(pilote.actions) >= 1 and acte:
                    EA.arreter(self.desk, AVOCAT, acte['id'])
                controle()
            pilote.controle = ctl
            return pilote
        pilote = FauxPilote()
        with patch.object(EA, 'PILOTE_FABRIQUE', fabrique):
            v = self.preparer()
            acte['id'] = v['acte']
            with self.assertRaisesRegex(Stop, 'arrete'):
                for _ in range(4):
                    EA.etape(self.desk, AVOCAT, v['acte'])
        self.assertTrue(EA.interdit('Envoyer en signature') and EA.interdit('Signer') and not EA.interdit('Ajouter un signataire'))
        with self.assertRaisesRegex(Stop, 'action_interdite'):
            EA.Pilote(None).cliquer('Envoyer en signature')                                    # refusé avant tout événement
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            EA.preparer(self.desk, None, ASSISTANT, {})

    def test_poste_seulement(self):
        with patch.object(EA, 'PILOTE_FABRIQUE', None), patch('agent.navigateur5673.available', lambda auth=None: False):
            v = self.preparer()
            with self.assertRaisesRegex(Stop, 'navigateur_poste_seulement'):
                EA.etape(self.desk, AVOCAT, v['acte'])


# ================================================================================================ § 9.3 : suivi du dépôt e-Barreau (avis du RPVA)
class DepotEbarreau(Base):
    def envoi(self, ident, rg, etat='a_verifier', dossier=base.MID):
        EP.ensure_schema(self.desk)
        self.desk.db.execute('INSERT INTO portail_envois56111(id,acteur,cle,empreinte,dossier,profil_id,profil_version,portail,rg,destinataire,objet,message,'
                             'message_sha256,contenu_sha256,etat,cree_le,maj_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                             (ident, AVOCAT[0], 'cle-' + ident, 'e' * 64, dossier, 'profil-fictif', 1, 'ebarreau', rg, 'Greffe fictif', 'Conclusions DURAND',
                              'texte', 'a' * 64, 'b' * 64, etat, EB._now(), EB._now()))
        self.desk.db.commit()

    def avis(self, objet, n, expediteur=None):
        expediteur = expediteur or ('avis' + '@' + 'rpva.example.test')                 # expéditeur fictif construit au test
        return EB.a_l_arrivee(self.desk, 'c' * 64, {'sender': expediteur, 'subject': objet, 'incoming_message_id': '<avis-%d@example.test>' % n,
                                                    'source_mailbox': 'INBOX', 'source_uid': str(n), 'received_at': ''})

    def test_soumis_accuse_accepte_sans_recul(self):
        self.envoi('env-1', '24/01234')
        self.assertEqual(EB.suivis(self.desk, AVOCAT)[0]['etat'], 'soumis')
        self.assertTrue(self.avis('[RPVA] Avis de réception de votre message — RG 24/01234', 1))
        s = EB.suivis(self.desk, AVOCAT)[0]
        self.assertEqual(s['etat'], 'accuse')
        self.assertIn('acceptation non constatée', s['etat_libelle'])                   # un accusé n'est jamais une acceptation
        self.avis('[RPVA] Acte accepté et enregistré — RG 24/01234', 2)
        self.assertEqual(EB.suivis(self.desk, AVOCAT)[0]['etat'], 'accepte')
        self.avis('[RPVA] Avis de réception — RG 24/01234 (copie)', 3)
        self.assertEqual(EB.suivis(self.desk, AVOCAT)[0]['etat'], 'accepte')             # jamais de recul
        self.avis('[RPVA] Avis de réception de votre message — RG 24/01234', 1)          # même Message-ID : noté une fois
        self.assertEqual(self.desk.db.execute('SELECT COUNT(*) FROM ebarreau_avis56121').fetchone()[0], 3)
        self.assertFalse(self.avis('Bonjour, voici les pièces — RG 24/01234', 4, expediteur='client' + '@' + 'example.test'))

    def test_a_rattacher_puis_geste_de_l_avocat(self):
        self.envoi('env-1', '24/01234')
        self.envoi('env-2', '24/09999')
        self.avis('[RPVA] Avis de réception — RG 25/00001', 5)                         # aucun envoi ne porte ce RG
        self.avis('e-Barreau : avis de réception', 6)                                    # aucun RG
        attente = EB.a_rattacher(self.desk, AVOCAT)
        self.assertEqual(len(attente), 2)
        self.assertEqual({s['etat'] for s in EB.suivis(self.desk, AVOCAT)}, {'soumis'})  # rien n'a bougé seul
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            EB.rattacher(self.desk, ASSISTANT, attente[0]['id'], 'env-1')
        with self.assertRaisesRegex(Stop, 'envoi_introuvable'):
            EB.rattacher(self.desk, AVOCAT, attente[0]['id'], 'env-inconnu')
        out = EB.rattacher(self.desk, AVOCAT, attente[0]['id'], 'env-2')
        self.assertEqual(out['etat'], 'accuse')
        EB.ecarter(self.desk, AVOCAT, attente[1]['id'])
        self.assertEqual(EB.a_rattacher(self.desk, AVOCAT), [])
        html = EB.section_html(self.desk, ADMIN)
        self.assertIn('Dépôts e-Barreau (avis du RPVA)', html)
        self.assertIn('Expéditeurs des avis du RPVA', html)

    def test_expediteur_inscrit_et_rejet(self):
        self.envoi('env-1', '24/01234')
        EB.regler_expediteurs(self.desk, ADMIN, 'greffe' + '@' + 'juridiction.example.test')
        with self.assertRaisesRegex(Stop, 'role_insuffisant'):
            EB.regler_expediteurs(self.desk, AVOCAT, '')
        self.assertTrue(self.avis('Message rejeté : non conforme — RG 24/01234', 7, expediteur='greffe' + '@' + 'juridiction.example.test'))
        s = EB.suivis(self.desk, AVOCAT)[0]
        self.assertEqual((s['etat'], s['rejete']), ('soumis', True))


if __name__ == '__main__':
    unittest.main()

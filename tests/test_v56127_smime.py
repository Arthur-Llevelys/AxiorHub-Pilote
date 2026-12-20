"""5.6.127 (lot MC, point 1 ; D5 : S/MIME) — signer, chiffrer, vérifier.

Recette sur des certificats d'essai générés ici (adresses example.test) : import d'un .p12 (phrase exacte, phrase fausse, rôle, certificat
expiré, usage refusé) ; la clé privée n'est jamais en clair sur le disque ; un courriel signé se vérifie (« Signé par … »), un courriel modifié
après signature est « signature invalide », un courriel sans signature « non signé » ; signature vérifiée par OpenSSL et signature
d'OpenSSL vérifiée ici quand OpenSSL est présent ; chiffrement pour le destinataire et le cabinet, déchiffrement avec la clé du compte ; sans
certificat du destinataire au carnet, rien ne part ; le certificat d'une signature valide entre au carnet. Aucun réseau.
"""
from datetime import datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
import os
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from agent import smime56127 as S
from agent.common import Stop
from agent.desk import Desk
import test_agent as fx

AVOCAT = ('maitre', 'avocat')


def _refuse(*_a, **_k):
    raise OSError('réseau interdit dans les tests')


def certificat(courriel, nom, jours=365, usage_mail=True):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID, ExtendedKeyUsageOID
    cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    sujet = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nom)])
    maintenant = datetime.now(timezone.utc)
    fin = maintenant + timedelta(days=jours)
    debut = min(maintenant - timedelta(days=1), fin - timedelta(days=1))
    b = (x509.CertificateBuilder().subject_name(sujet).issuer_name(sujet).public_key(cle.public_key()).serial_number(x509.random_serial_number())
         .not_valid_before(debut).not_valid_after(fin)
         .add_extension(x509.SubjectAlternativeName([x509.RFC822Name(courriel)]), critical=False)
         .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.EMAIL_PROTECTION if usage_mail else ExtendedKeyUsageOID.SERVER_AUTH]), critical=False))
    return b.sign(cle, hashes.SHA256()), cle


def p12(cert, cle, phrase):
    from cryptography.hazmat.primitives.serialization import BestAvailableEncryption, pkcs12
    return pkcs12.serialize_key_and_certificates(b'essai', cle, cert, None, BestAvailableEncryption(phrase.encode()))


def courriel(de='cabinet@example.test', a='client@example.test'):
    m = EmailMessage(policy=policy.SMTP)
    m['From'], m['To'], m['Subject'] = de, a, 'Votre dossier — pièces reçues'
    m['Message-ID'] = '<essai-smime@example.test>'
    m.set_content('Bonjour,\n\nNous avons bien reçu vos pièces.\nÀ bientôt.\n')
    m.add_attachment(b'%PDF-1.4 fictif', maintype='application', subtype='pdf', filename='piece.pdf')
    return m


class Smime(unittest.TestCase):
    def setUp(self):
        self.f = fx.EngineTests('test_observation_has_no_mail_write')
        self.f.setUp()
        self.addCleanup(self.f.doCleanups)
        for cible, nom in ((socket.socket, 'connect'), (socket, 'create_connection'), (socket, 'getaddrinfo')):
            p = patch.object(cible, nom, _refuse)
            p.start()
            self.addCleanup(p.stop)
        self.d = Desk(self.f.c)
        self.addCleanup(self.d.db.close)
        self.d.c.setdefault('mail', {})['from_address'] = 'cabinet@example.test'
        self.cert, self.cle = certificat('cabinet@example.test', 'Cabinet Fictif')
        self.client_cert, self.client_cle = certificat('client@example.test', 'Client Fictif')

    def installer(self):
        return S.importer(self.d, AVOCAT, p12(self.cert, self.cle, 'phrase-fictive'), 'phrase-fictive')

    def test_import(self):
        with self.assertRaises(Stop):
            S.importer(self.d, AVOCAT, p12(self.cert, self.cle, 'phrase-fictive'), 'fausse')
        with self.assertRaises(Stop):
            S.importer(self.d, ('a', 'assistant'), p12(self.cert, self.cle, 'phrase-fictive'), 'phrase-fictive')
        expire, cle_e = certificat('cabinet@example.test', 'Ancien', jours=-1)
        with self.assertRaises(Stop):
            S.importer(self.d, AVOCAT, p12(expire, cle_e, 'x1'), 'x1')
        web, cle_w = certificat('cabinet@example.test', 'Serveur', usage_mail=False)
        with self.assertRaises(Stop):
            S.importer(self.d, AVOCAT, p12(web, cle_w, 'x2'), 'x2')
        self.assertIn('Cabinet Fictif', self.installer()['message'])
        coffre = Path(self.d.c['state_dir']) / 'vault' / 'smime56127'
        fichiers = list(coffre.glob('*.secret'))
        self.assertEqual(len(fichiers), 1)
        brut = fichiers[0].read_bytes()
        self.assertNotIn(b'PRIVATE KEY', brut)
        self.assertTrue(brut.startswith(b'AXIORHUB-VAULT-V1:'))          # contenu chiffré par le coffre
        self.assertIsNotNone(S.identite(self.d))
        self.installer()                                                # remplacement : l'ancienne clé quitte le coffre
        self.assertEqual(len(list(coffre.glob('*.secret'))), 1)
        S.retirer(self.d, AVOCAT)
        self.assertIsNone(S.identite(self.d))
        self.assertEqual(list(coffre.glob('*.secret')), [])

    def test_signature_verifiee_et_falsification(self):
        self.installer()
        signe = S.appliquer(self.d, courriel(), {S.EN_TETE: 'signer'}, ['client@example.test'])
        self.assertEqual(signe.get_content_type(), 'multipart/signed')
        self.assertEqual(signe['Subject'], 'Votre dossier — pièces reçues')
        brut = signe.as_bytes(policy=policy.SMTP)
        v = S.verifier(self.d, brut)
        self.assertEqual(v['etat'], 'signe_valide', v)
        self.assertIn('Cabinet Fictif', v['libelle'])
        self.assertIn('chaîne de confiance non vérifiée', v['libelle'])
        falsifie = brut.replace(b'piece.pdf', b'pieca.pdf', 1)
        self.assertNotEqual(falsifie, brut)
        self.assertEqual(S.verifier(self.d, falsifie)['etat'], 'signature_invalide')
        self.assertEqual(S.verifier(self.d, courriel().as_bytes(policy=policy.SMTP))['etat'], 'non_signe')
        self.assertEqual(S.verifier(self.d, brut.replace(b'\r\n', b'\n'))['etat'], 'signe_valide')   # fins de ligne Unix (stockage local)

    def test_signature_lue_par_openssl(self):
        openssl = shutil.which('openssl')
        if not openssl:
            self.skipTest('OpenSSL absent')
        self.installer()
        signe = S.appliquer(self.d, courriel(), {S.EN_TETE: 'signer'}, ['client@example.test'])
        from cryptography.hazmat.primitives.serialization import Encoding
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'm.eml').write_bytes(signe.as_bytes(policy=policy.SMTP))
            Path(t, 'ca.pem').write_bytes(self.cert.public_bytes(Encoding.PEM))
            r = subprocess.run([openssl, 'smime', '-verify', '-in', str(Path(t, 'm.eml')), '-CAfile', str(Path(t, 'ca.pem')), '-purpose', 'any',
                                '-out', os.devnull], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_signature_d_openssl_verifiee_ici(self):
        openssl = shutil.which('openssl')
        if not openssl:
            self.skipTest('OpenSSL absent')
        from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, NoEncryption
        with tempfile.TemporaryDirectory() as t:
            Path(t, 'c.pem').write_bytes(self.client_cert.public_bytes(Encoding.PEM))
            Path(t, 'k.pem').write_bytes(self.client_cle.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
            Path(t, 'corps.txt').write_bytes(b'Content-Type: text/plain; charset=utf-8\n\nPieces jointes envoyees.\n')   # OpenSSL met en forme canonique
            r = subprocess.run([openssl, 'smime', '-sign', '-in', str(Path(t, 'corps.txt')), '-signer', str(Path(t, 'c.pem')), '-inkey',
                                str(Path(t, 'k.pem')), '-from', 'client@example.test', '-to', 'cabinet@example.test', '-subject', 'Essai',
                                '-md', 'sha256', '-out', str(Path(t, 'signe.eml'))], capture_output=True, timeout=60)
            signe = Path(t, 'signe.eml').read_bytes() if r.returncode == 0 else b''
        self.assertEqual(r.returncode, 0, r.stderr)
        v = S.verifier(self.d, signe)
        self.assertEqual(v['etat'], 'signe_valide', v)
        self.assertIn('Client Fictif', v['signataire'])
        self.assertEqual([x['courriel'] for x in S.carnet(self.d)], ['client@example.test'])   # entré au carnet

    def test_chiffrement(self):
        if not S.chiffrement_disponible():
            self.skipTest('chiffrement indisponible avec cette bibliothèque')
        self.installer()
        with self.assertRaises(Stop) as ex:
            S.appliquer(self.d, courriel(), {S.EN_TETE: 'signer_chiffrer'}, ['client@example.test'])
        self.assertTrue(str(ex.exception).startswith('smime_certificat_destinataire_absent'))
        S.carnet_ajouter(self.d, self.client_cert, 'importe')
        chiffre = S.appliquer(self.d, courriel(), {S.EN_TETE: 'signer_chiffrer'}, ['client@example.test'])
        brut = chiffre.as_bytes(policy=policy.SMTP)
        self.assertNotIn('pièces reçues'.encode(), brut.split(b'\r\n\r\n', 1)[1])
        self.assertTrue(S.est_chiffre(chiffre))
        v = S.verifier(self.d, brut)                                    # copie du cabinet : déchiffrée avec la clé du compte, puis vérifiée
        self.assertTrue(v['dechiffre'])
        self.assertEqual(v['etat'], 'signe_valide', v)

    def test_options(self):
        self.assertEqual(S.appliquer(self.d, courriel(), {}, ['client@example.test']).get_content_type(), 'multipart/mixed')
        with self.assertRaises(Stop):
            S.appliquer(self.d, courriel(), {S.EN_TETE: 'signer'}, ['client@example.test'])   # aucune identité installée : rien ne part
        with self.assertRaises(Stop):
            S.option_du_brouillon(self.d, {S.EN_TETE: 'n_importe'})
        S.regler(self.d, AVOCAT, {'signer_par_defaut': 'on'})
        self.assertEqual(S.option_du_brouillon(self.d, {}), 'signer')
        self.assertIn('S/MIME', S.section_html(self.d, '', 'avocat'))
        self.assertEqual(S.section_html(self.d, '', 'assistant'), '')


if __name__ == '__main__':
    unittest.main()

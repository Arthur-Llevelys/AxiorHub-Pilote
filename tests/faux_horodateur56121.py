"""5.6.121 (lot SG, SG2) : faux horodateur RFC 3161 pour les essais et les parcours — aucune autorité réelle.

Une autorité FICTIVE (racine « Autorité fictive KERVILAC ») et un certificat d'horodatage (usage 1.3.6.1.5.5.7.3.8) sont créés à
l'exécution ; ``repondre(requete)`` rend une ``TimeStampResp`` signée (RSA, SHA-256) reprenant l'empreinte et le nonce de la demande.
``ServeurHorodatage`` l'expose en HTTP sur 127.0.0.1 (port libre choisi par le système) et note chaque demande reçue (empreinte seule).
Modes d'erreur : ``refus`` (statut 2), ``autre_empreinte`` (jeton pour une autre empreinte), ``autre_nonce``.
"""
from datetime import datetime, timedelta, timezone
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from agent import horodatage56121 as H

OID_SHA256_RSA = '1.2.840.113549.1.1.11'
POLITIQUE = '1.3.6.1.4.1.99999.1.1'


def _nom(cn):
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn), x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'Essais AxiorHub (fictif)')])


class Autorite:
    def __init__(self, cn_racine='Autorité fictive KERVILAC', cn_tsa='Horodateur fictif ZORVAL'):
        maintenant = datetime.now(timezone.utc)
        self.cle_racine = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.racine = (x509.CertificateBuilder().subject_name(_nom(cn_racine)).issuer_name(_nom(cn_racine))
                       .public_key(self.cle_racine.public_key()).serial_number(x509.random_serial_number())
                       .not_valid_before(maintenant - timedelta(days=1)).not_valid_after(maintenant + timedelta(days=3650))
                       .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
                       .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
                       .sign(self.cle_racine, hashes.SHA256()))
        self.cle = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.cert = (x509.CertificateBuilder().subject_name(_nom(cn_tsa)).issuer_name(self.racine.subject)
                     .public_key(self.cle.public_key()).serial_number(x509.random_serial_number())
                     .not_valid_before(maintenant - timedelta(days=1)).not_valid_after(maintenant + timedelta(days=365))
                     .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), critical=True)
                     .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                     .sign(self.cle_racine, hashes.SHA256()))
        self.serie = 1000
        self.mode = ''
        self.recues = []

    def racine_pem(self):
        return self.racine.public_bytes(serialization.Encoding.PEM).decode('ascii')

    def racine_der(self):
        return self.racine.public_bytes(serialization.Encoding.DER)

    def repondre(self, requete):
        req = H.lire_un(requete).enfants()
        imprint = req[1]
        empreinte = imprint.enfants()[1].contenu
        nonce = next((H.entier_lu(x.contenu) for x in req[2:] if x.tag == 0x02), None)
        self.recues.append(empreinte.hex())
        if self.mode == 'refus':
            return H.seq(H.seq(H.entier(2)))
        if self.mode == 'autre_empreinte':
            imprint_brut = H.seq(H.seq(H.oid(H.OID_SHA256), H.NULL), H.octets(hashlib.sha256(b'autre').digest()))
        else:
            imprint_brut = imprint.brut
        if self.mode == 'autre_nonce' and nonce is not None:
            nonce += 1
        self.serie += 1
        tst = [H.entier(1), H.oid(POLITIQUE), imprint_brut, H.entier(self.serie), H.temps_generalise(datetime.now(timezone.utc))]
        if nonce is not None:
            tst.append(H.entier(nonce))
        tst = H.seq(*tst)
        der = self.cert.public_bytes(serialization.Encoding.DER)
        ess = H.seq(H.seq(H.seq(H.octets(hashlib.sha256(der).digest()))))          # signingCertificateV2 (RFC 5035), exigé par OpenSSL
        attrs = H.ensemble(H.seq(H.oid(H.OID_CONTENT_TYPE), H.ensemble(H.oid(H.OID_TST_INFO))),
                           H.seq(H.oid(H.OID_MESSAGE_DIGEST), H.ensemble(H.octets(hashlib.sha256(tst).digest()))),
                           H.seq(H.oid(H.OID_SIGNING_CERT_V2), H.ensemble(ess)))
        signature = self.cle.sign(attrs, padding.PKCS1v15(), hashes.SHA256())
        emetteur = self.cert.issuer.public_bytes()
        signer = H.seq(H.entier(1), H.seq(emetteur, H.entier(self.cert.serial_number)), H.seq(H.oid(H.OID_SHA256), H.NULL),
                       H.contexte(0, H.lire_un(attrs).contenu), H.seq(H.oid(OID_SHA256_RSA), H.NULL), H.octets(signature))
        sd = H.seq(H.entier(3), H.ensemble(H.seq(H.oid(H.OID_SHA256), H.NULL)), H.seq(H.oid(H.OID_TST_INFO), H.contexte(0, H.octets(tst))),
                   H.contexte(0, der), H.ensemble(signer))
        jeton = H.seq(H.oid(H.OID_SIGNED_DATA), H.contexte(0, sd))
        return H.seq(H.seq(H.entier(0)), jeton)


class FabriqueHTTP:
    """Remplace ``horodatage56121.HTTP_FABRIQUE`` : aucune socket ; note les appels (méthode, adresse, en-têtes)."""

    def __init__(self, autorite):
        self.autorite = autorite
        self.appels = []

    def __call__(self, url):
        fab = self

        class Client:
            def request(self, method, cible, data=None, headers=None, limit=0):
                fab.appels.append((method, cible, dict(headers or {})))
                return fab.autorite.repondre(data)
        return Client()


class ServeurHorodatage:
    """Faux horodateur HTTP sur 127.0.0.1 (parcours) : POST application/timestamp-query → application/timestamp-reply."""

    def __init__(self, autorite=None):
        self.autorite = autorite or Autorite()
        autorite_ = self.autorite

        class Gestion(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get('Content-Length') or 0)
                corps = self.rfile.read(n)
                if self.headers.get('Content-Type') != 'application/timestamp-query':
                    self.send_response(415)
                    self.end_headers()
                    return
                rep = autorite_.repondre(corps)
                self.send_response(200)
                self.send_header('Content-Type', 'application/timestamp-reply')
                self.send_header('Content-Length', str(len(rep)))
                self.end_headers()
                self.wfile.write(rep)
        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Gestion)
        self.url = 'http://127.0.0.1:%d/tsa' % self.httpd.server_address[1]
        self.fil = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.fil.start()

    def arreter(self):
        self.httpd.shutdown()
        self.httpd.server_close()

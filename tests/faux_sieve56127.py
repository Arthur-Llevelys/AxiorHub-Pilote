"""Faux serveur ManageSieve (RFC 5804) pour les essais du lot MC (5.6.127) : boucle locale 127.0.0.1, STARTTLS avec un certificat d'essai
généré ici, AUTHENTICATE PLAIN, LISTSCRIPTS, GETSCRIPT, CHECKSCRIPT, PUTSCRIPT, SETACTIVE, LOGOUT. Journal des commandes (sans le mot
de passe). CHECKSCRIPT refuse un ``require`` inconnu du serveur et le mot « ERREUR_DE_SYNTAXE »."""
import base64
from datetime import datetime, timedelta, timezone
import ipaddress
from pathlib import Path
import re
import socket
import ssl
import tempfile
import threading


def certificat_essai(dossier):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    cle = ec.generate_private_key(ec.SECP256R1())
    nom = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'sieve-essai')])
    maintenant = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(nom).issuer_name(nom).public_key(cle.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(maintenant - timedelta(days=1)).not_valid_after(maintenant + timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address('127.0.0.1'))]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(cle, hashes.SHA256()))
    c, k = Path(dossier, 'cert.pem'), Path(dossier, 'cle.pem')
    c.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    k.write_bytes(cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return str(c), str(k)


class FauxSieve:
    def __init__(self, utilisateur='cabinet', mot_de_passe='mdp-fictif', extensions='fileinto vacation date relational imap4flags',
                 tls=True, scripts=None, actif=''):
        self.dossier = tempfile.mkdtemp(prefix='sieve56127-')
        self.cert, self.cle = certificat_essai(self.dossier)
        self.utilisateur, self.mot_de_passe, self.extensions, self.tls = utilisateur, mot_de_passe, extensions, tls
        self.scripts = dict(scripts or {})
        self.actif = actif
        self.journal = []
        self.ecoute = socket.socket()
        self.ecoute.bind(('127.0.0.1', 0))
        self.ecoute.listen(4)
        self.port = self.ecoute.getsockname()[1]
        self.arret = False
        threading.Thread(target=self._boucle, daemon=True).start()

    def contexte_client(self):
        ctx = ssl.create_default_context(cafile=self.cert)
        return ctx

    def fermer(self):
        self.arret = True
        try:
            self.ecoute.close()
        except OSError:
            pass

    # ---------------------------------------------------------------------------------------------------------------- serveur
    def _caps(self, apres_tls=False):
        lignes = ['"IMPLEMENTATION" "Faux Sieve 1.0"', '"SIEVE" "%s"' % self.extensions, '"SASL" "PLAIN"', '"VERSION" "1.0"']
        if self.tls and not apres_tls:
            lignes.append('"STARTTLS"')
        return ''.join(l + '\r\n' for l in lignes) + 'OK "Prêt"\r\n'

    def _boucle(self):
        while not self.arret:
            try:
                conn, _ = self.ecoute.accept()
            except OSError:
                return
            threading.Thread(target=self._session, args=(conn,), daemon=True).start()

    def _session(self, conn):
        flux = {'sock': conn, 'tampon': b''}

        def envoyer(texte):
            flux['sock'].sendall(texte.encode('utf-8') if isinstance(texte, str) else texte)

        def ligne():
            while b'\r\n' not in flux['tampon']:
                d = flux['sock'].recv(4096)
                if not d:
                    raise EOFError
                flux['tampon'] += d
            l, flux['tampon'] = flux['tampon'].split(b'\r\n', 1)
            return l

        def octets(n):
            while len(flux['tampon']) < n:
                d = flux['sock'].recv(4096)
                if not d:
                    raise EOFError
                flux['tampon'] += d
            o, flux['tampon'] = flux['tampon'][:n], flux['tampon'][n:]
            return o

        def litteral(l):
            m = re.search(rb'\{(\d+)\+?\}$', l)
            if not m:
                return None
            data = octets(int(m.group(1)))
            ligne()
            return data.decode('utf-8')

        auth = False
        try:
            envoyer(self._caps())
            while True:
                l = ligne()
                cmd = l.split(b' ', 1)[0].upper().decode()
                self.journal.append(cmd)
                if cmd == 'STARTTLS' and self.tls:
                    envoyer('OK "Négociation"\r\n')
                    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
                    ctx.load_cert_chain(self.cert, self.cle)
                    flux['sock'] = ctx.wrap_socket(flux['sock'], server_side=True)
                    flux['tampon'] = b''
                    envoyer(self._caps(apres_tls=True))
                elif cmd == 'AUTHENTICATE':
                    jeton = re.findall(rb'"([^"]*)"', l)[-1]
                    _z, u, p = base64.b64decode(jeton).decode('utf-8').split('\0')
                    auth = (u, p) == (self.utilisateur, self.mot_de_passe)
                    envoyer('OK\r\n' if auth else 'NO "Identifiants refusés"\r\n')
                elif not auth and cmd != 'LOGOUT':
                    envoyer('NO "Authentification requise"\r\n')
                elif cmd == 'LISTSCRIPTS':
                    envoyer(''.join('"%s"%s\r\n' % (n, ' ACTIVE' if n == self.actif else '') for n in self.scripts) + 'OK\r\n')
                elif cmd == 'GETSCRIPT':
                    nom = re.findall(rb'"([^"]*)"', l)[0].decode()
                    data = self.scripts.get(nom)
                    if data is None:
                        envoyer('NO "Script absent"\r\n')
                    else:
                        b = data.encode('utf-8')
                        envoyer(b'{%d}\r\n' % len(b) + b + b'\r\nOK\r\n')
                elif cmd == 'CHECKSCRIPT':
                    envoyer(self._verifier(litteral(l)))
                elif cmd == 'PUTSCRIPT':
                    nom = re.findall(rb'"([^"]*)"', l)[0].decode()
                    script = litteral(l)
                    reponse = self._verifier(script)
                    if reponse.startswith('OK'):
                        self.scripts[nom] = script
                    envoyer(reponse)
                elif cmd == 'SETACTIVE':
                    nom = re.findall(rb'"([^"]*)"', l)[0].decode()
                    if nom in self.scripts:
                        self.actif = nom
                        envoyer('OK\r\n')
                    else:
                        envoyer('NO "Script absent"\r\n')
                elif cmd == 'LOGOUT':
                    envoyer('OK "Au revoir"\r\n')
                    break
                else:
                    envoyer('NO "Commande inconnue"\r\n')
        except (EOFError, OSError, ssl.SSLError):
            pass
        finally:
            try:
                flux['sock'].close()
            except OSError:
                pass

    def _verifier(self, script):
        connues = set(self.extensions.split())
        for liste in re.findall(r'require\s+(\[[^\]]*\]|"[^"]*")', script or ''):
            for ext in re.findall(r'"([^"]+)"', liste):
                if ext not in connues:
                    return 'NO "Extension inconnue : %s"\r\n' % ext
        if 'ERREUR_DE_SYNTAXE' in (script or ''):
            return 'NO "Erreur de syntaxe ligne 3"\r\n'
        return 'OK\r\n'

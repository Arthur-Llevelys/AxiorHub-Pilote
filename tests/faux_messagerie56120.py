"""5.6.120 (lot M) : faux serveurs locaux pour la messagerie réglée par l'adresse et le mot de passe — IMAP et SMTP réels (sockets sur
127.0.0.1, TLS implicite ou STARTTLS, certificats d'une autorité de test), faux résolveur DNS, faux lecteur HTTPS, faux serveur DNS UDP.

Aucun service réel : chaque serveur écoute sur 127.0.0.1 (port choisi par le système) ; les noms (``imap.example.test``…) n'existent que
par ``autoconfig56120.REDIRECTIONS`` et le certificat reste vérifié pour ces noms. Chaque commande reçue est notée (``journal``), avec, pour
chaque identifiant reçu, l'état du chiffrement à ce moment-là (``identifiants`` : (nom, mot de passe, chiffré)).
Utilisé par ``tests/test_v56120_autoconfig.py`` et ``scripts/parcours_p120m.py``. Données fictives seulement (example.test).
"""
import base64
from datetime import datetime, timedelta, timezone
import os
import socket
import ssl
import struct
import tempfile
import threading


def autorite(noms):
    """(pem de l'autorité, chemin du certificat, chemin de la clé) pour les noms donnés (SAN) ; bibliothèque ``cryptography``."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
    maintenant = datetime.now(timezone.utc)
    cle_ac = ec.generate_private_key(ec.SECP256R1())
    sujet = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, 'Autorite fictive AxiorHub essais 56120')])
    ac = (x509.CertificateBuilder().subject_name(sujet).issuer_name(sujet).public_key(cle_ac.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(maintenant - timedelta(days=1)).not_valid_after(maintenant + timedelta(days=2))
          .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
          .add_extension(x509.KeyUsage(True, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(cle_ac.public_key()), critical=False)
          .sign(cle_ac, hashes.SHA256()))
    dossier = tempfile.mkdtemp(prefix='ac120-')
    certificats = {}
    for nom in noms:
        cle = ec.generate_private_key(ec.SECP256R1())
        feuille = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, nom)])).issuer_name(sujet)
                   .public_key(cle.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(maintenant - timedelta(days=1)).not_valid_after(maintenant + timedelta(days=2))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName(nom)]), critical=False)
                   .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
                   .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
                   .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(cle.public_key()), critical=False)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(cle_ac.public_key()), critical=False)
                   .sign(cle_ac, hashes.SHA256()))
        chemin_c, chemin_k = os.path.join(dossier, nom + '.crt'), os.path.join(dossier, nom + '.key')
        with open(chemin_c, 'wb') as f:
            f.write(feuille.public_bytes(serialization.Encoding.PEM))
        with open(chemin_k, 'wb') as f:
            f.write(cle.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
        certificats[nom] = (chemin_c, chemin_k)
    return ac.public_bytes(serialization.Encoding.PEM).decode('ascii'), certificats, dossier


def contexte_client(pem_autorite):
    """Contexte client qui ne fait confiance qu'à l'autorité de test (nom du serveur vérifié)."""
    ctx = ssl.create_default_context(cadata=pem_autorite)
    ctx.check_hostname = True
    ctx.verify_mode = ssl.CERT_REQUIRED
    return ctx


def contexte_serveur(certificat):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(*certificat)
    return ctx


class _Serveur:
    """Écoute sur 127.0.0.1 ; une connexion à la fois (fil par connexion)."""

    def __init__(self, certificat=None, implicite=True):
        self.ctx = contexte_serveur(certificat) if certificat else None
        self.implicite = implicite and self.ctx is not None
        self.journal, self.identifiants, self.connexions = [], [], 0
        self.ecoute = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.ecoute.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.ecoute.bind(('127.0.0.1', 0))
        self.ecoute.listen(8)
        self.port = self.ecoute.getsockname()[1]
        self.actif = True
        threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        while self.actif:
            try:
                brut, _ = self.ecoute.accept()
            except OSError:
                return
            self.connexions += 1
            threading.Thread(target=self._servir, args=(brut,), daemon=True).start()

    def _servir(self, brut):
        brut.settimeout(10)
        conn = brut
        try:
            if self.implicite:
                try:
                    conn = self.ctx.wrap_socket(brut, server_side=True)
                except (ssl.SSLError, OSError):
                    self.journal.append('TLS_REFUSE')
                    return
            self.dialoguer(conn)
        except (OSError, ssl.SSLError):
            pass
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def arreter(self):
        self.actif = False
        try:
            self.ecoute.close()
        except OSError:
            pass


def _lignes(conn):
    tampon = b''
    while True:
        while b'\r\n' not in tampon:
            morceau = conn.recv(4096)
            if not morceau:
                return
            tampon += morceau
        ligne, tampon = tampon.split(b'\r\n', 1)
        yield ligne.decode('utf-8', 'replace'), conn


def _arguments(texte):
    """Arguments IMAP simples (atomes ou chaînes entre guillemets)."""
    out, i = [], 0
    while i < len(texte):
        if texte[i] == ' ':
            i += 1
            continue
        if texte[i] == '"':
            j, valeur = i + 1, ''
            while j < len(texte) and texte[j] != '"':
                if texte[j] == '\\' and j + 1 < len(texte):
                    j += 1
                valeur += texte[j]
                j += 1
            out.append(valeur)
            i = j + 1
        else:
            j = texte.find(' ', i)
            j = len(texte) if j < 0 else j
            out.append(texte[i:j])
            i = j
    return out


LISTE = ('* LIST (\\HasNoChildren) "/" "INBOX"', '* LIST (\\HasNoChildren \\Drafts) "/" "Drafts"', '* LIST (\\HasNoChildren \\Sent) "/" "Sent"',
         '* LIST (\\HasNoChildren \\Trash) "/" "Trash"')


class FauxIMAP(_Serveur):
    """IMAP minimal : CAPABILITY, STARTTLS, LOGIN, LIST, LOGOUT. ``mot_de_passe`` attendu ; ``refus`` : texte du NO ; ``logindisabled``."""

    def __init__(self, certificat=None, implicite=True, utilisateur='', mot_de_passe='', refus='[AUTHENTICATIONFAILED] Invalid credentials',
                 starttls=True, logindisabled=False):
        self.utilisateur, self.mot_de_passe, self.refus = utilisateur, mot_de_passe, refus
        self.starttls, self.logindisabled = starttls, logindisabled
        super().__init__(certificat, implicite)

    def _caps(self, chiffre):
        caps = ['IMAP4rev1', 'SPECIAL-USE']
        if not chiffre and self.starttls and self.ctx is not None:
            caps.append('STARTTLS')
        if self.logindisabled:
            caps.append('LOGINDISABLED')
        return ' '.join(caps)

    def dialoguer(self, conn):
        chiffre = isinstance(conn, ssl.SSLSocket)
        conn.sendall(b'* OK [CAPABILITY ' + self._caps(chiffre).encode() + b'] Faux IMAP pret\r\n')
        lignes = _lignes(conn)
        for ligne, _ in lignes:
            morceaux = ligne.split(' ', 2)
            if len(morceaux) < 2:
                continue
            tag, cmd, reste = morceaux[0], morceaux[1].upper(), (morceaux[2] if len(morceaux) > 2 else '')
            self.journal.append(cmd)
            if cmd == 'CAPABILITY':
                conn.sendall(('* CAPABILITY %s\r\n%s OK fait\r\n' % (self._caps(chiffre), tag)).encode())
            elif cmd == 'STARTTLS' and not chiffre and self.ctx is not None and self.starttls:
                conn.sendall(('%s OK debut TLS\r\n' % tag).encode())
                conn = self.ctx.wrap_socket(conn, server_side=True)
                chiffre = True
                lignes = _lignes(conn)
                return self._suite(conn, lignes, chiffre)
            elif cmd == 'LOGIN':
                self._login(conn, tag, reste, chiffre)
            elif cmd == 'LIST':
                conn.sendall(('\r\n'.join(LISTE) + '\r\n%s OK LIST fait\r\n' % tag).encode())
            elif cmd == 'LOGOUT':
                conn.sendall(('* BYE au revoir\r\n%s OK fait\r\n' % tag).encode())
                return
            else:
                conn.sendall(('%s BAD inconnu\r\n' % tag).encode())

    def _suite(self, conn, lignes, chiffre):
        for ligne, _ in lignes:
            morceaux = ligne.split(' ', 2)
            if len(morceaux) < 2:
                continue
            tag, cmd, reste = morceaux[0], morceaux[1].upper(), (morceaux[2] if len(morceaux) > 2 else '')
            self.journal.append(cmd)
            if cmd == 'CAPABILITY':
                conn.sendall(('* CAPABILITY %s\r\n%s OK fait\r\n' % (self._caps(chiffre), tag)).encode())
            elif cmd == 'LOGIN':
                self._login(conn, tag, reste, chiffre)
            elif cmd == 'LIST':
                conn.sendall(('\r\n'.join(LISTE) + '\r\n%s OK LIST fait\r\n' % tag).encode())
            elif cmd == 'LOGOUT':
                conn.sendall(('* BYE au revoir\r\n%s OK fait\r\n' % tag).encode())
                return
            else:
                conn.sendall(('%s BAD inconnu\r\n' % tag).encode())

    def _login(self, conn, tag, reste, chiffre):
        args = _arguments(reste)
        nom, mdp = (args + ['', ''])[:2]
        self.identifiants.append((nom, mdp, chiffre))
        if mdp == self.mot_de_passe and (not self.utilisateur or nom == self.utilisateur):
            conn.sendall(('%s OK LOGIN reussi\r\n' % tag).encode())
        else:
            conn.sendall(('%s NO %s\r\n' % (tag, self.refus)).encode())


class FauxSMTP(_Serveur):
    """SMTP minimal : EHLO, STARTTLS, AUTH PLAIN / LOGIN, QUIT ; MAIL, RCPT, DATA notés (ne doivent jamais arriver)."""

    def __init__(self, certificat=None, implicite=True, mot_de_passe='', refus='535 5.7.8 Authentication credentials invalid', starttls=True):
        self.mot_de_passe, self.refus, self.starttls = mot_de_passe, refus, starttls
        super().__init__(certificat, implicite)

    def dialoguer(self, conn):
        chiffre = isinstance(conn, ssl.SSLSocket)
        conn.sendall(b'220 faux.example.test ESMTP\r\n')
        lignes = _lignes(conn)
        attente_login = []
        while True:
            try:
                ligne, _ = next(lignes)
            except StopIteration:
                return
            if attente_login:
                attente_login.append(base64.b64decode(ligne).decode('utf-8', 'replace'))
                if len(attente_login) == 2:
                    conn.sendall(b'334 UGFzc3dvcmQ6\r\n')
                    continue
                self._verifier(conn, 'LOGIN', attente_login[1], attente_login[2], chiffre)
                attente_login = []
                continue
            cmd = ligne.split(' ', 1)[0].upper()
            self.journal.append(cmd)
            if cmd in ('EHLO', 'HELO'):
                ext = ['250-faux.example.test']
                if not chiffre and self.starttls and self.ctx is not None:
                    ext.append('250-STARTTLS')
                ext.append('250 AUTH PLAIN LOGIN')
                conn.sendall(('\r\n'.join(ext) + '\r\n').encode())
            elif cmd == 'STARTTLS' and not chiffre and self.ctx is not None and self.starttls:
                conn.sendall(b'220 pret\r\n')
                conn = self.ctx.wrap_socket(conn, server_side=True)
                chiffre = True
                lignes = _lignes(conn)
            elif cmd == 'AUTH':
                parties = ligne.split(' ')
                if len(parties) >= 2 and parties[1].upper() == 'PLAIN':
                    if len(parties) >= 3:
                        brut = base64.b64decode(parties[2]).decode('utf-8', 'replace').split('\0')
                        self._verifier(conn, '', brut[1] if len(brut) > 1 else '', brut[2] if len(brut) > 2 else '', chiffre)
                    else:
                        conn.sendall(b'334 \r\n')
                elif len(parties) >= 2 and parties[1].upper() == 'LOGIN':
                    attente_login = ['LOGIN']
                    conn.sendall(b'334 VXNlcm5hbWU6\r\n')
                else:
                    conn.sendall(b'504 non\r\n')
            elif cmd in ('MAIL', 'RCPT', 'DATA'):
                conn.sendall(b'250 ok\r\n')
            elif cmd == 'QUIT':
                conn.sendall(b'221 au revoir\r\n')
                return
            else:
                conn.sendall(b'250 ok\r\n')

    def _verifier(self, conn, _mecanisme, nom, mdp, chiffre):
        self.identifiants.append((nom, mdp, chiffre))
        if mdp == self.mot_de_passe:
            conn.sendall(b'235 2.7.0 Authentication successful\r\n')
        else:
            conn.sendall((self.refus + '\r\n').encode())


class FauxResolveur:
    """Résolveur DNS en mémoire : ``srv`` {nom: [(prio, poids, port, cible)]}, ``mx`` {domaine: [(pref, hôte)]} ; questions notées."""

    def __init__(self, srv=None, mx=None):
        self.srv_table, self.mx_table, self.questions = dict(srv or {}), dict(mx or {}), []

    def srv(self, nom):
        self.questions.append(('SRV', nom))
        return list(self.srv_table.get(nom, ()))

    def mx(self, nom):
        self.questions.append(('MX', nom))
        return list(self.mx_table.get(nom, ()))


class FauxLecteur:
    """Lecteur HTTPS en mémoire : {url: octets} ; toute autre adresse lève ``Stop('http_404')`` ; adresses demandées notées."""

    def __init__(self, pages=None):
        self.pages, self.demandes = dict(pages or {}), []

    def __call__(self, url):
        from agent.common import Stop
        self.demandes.append(url)
        if url in self.pages:
            return self.pages[url]
        raise Stop('http_404')


def xml_autoconfig(imap, smtp, domaine='example.test', socket_imap='SSL', socket_smtp='SSL', port_imap=993, port_smtp=465, auth='password-cleartext'):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<clientConfig version="1.1"><emailProvider id="%s"><domain>%s</domain>'
            '<incomingServer type="imap"><hostname>%s</hostname><port>%d</port><socketType>%s</socketType><username>%%EMAILADDRESS%%</username>'
            '<authentication>%s</authentication></incomingServer><outgoingServer type="smtp"><hostname>%s</hostname><port>%d</port>'
            '<socketType>%s</socketType><username>%%EMAILADDRESS%%</username><authentication>%s</authentication></outgoingServer></emailProvider>'
            '</clientConfig>' % (domaine, domaine, imap, port_imap, socket_imap, auth, smtp, port_smtp, socket_smtp, auth)).encode('utf-8')


# ------------------------------------------------------------------------------------------------ faux serveur DNS (UDP, 127.0.0.1)
def _nom(n):
    return b''.join(bytes([len(p)]) + p.encode('ascii') for p in n.strip('.').split('.')) + b'\0'


class FauxDNS:
    """Répond aux questions SRV et MX d'après ``reponses`` {(type, nom): [rdata…]} ; compression de nom dans la réponse (pointeur vers la
    question). Écoute UDP sur 127.0.0.1 seulement."""

    def __init__(self, reponses):
        self.reponses, self.questions = reponses, []
        self.s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.s.bind(('127.0.0.1', 0))
        self.port = self.s.getsockname()[1]
        threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        while True:
            try:
                donnees, origine = self.s.recvfrom(4096)
            except OSError:
                return
            ident = donnees[:2]
            pos, etiquettes = 12, []
            while donnees[pos]:
                etiquettes.append(donnees[pos + 1:pos + 1 + donnees[pos]].decode())
                pos += 1 + donnees[pos]
            qtype = struct.unpack('>H', donnees[pos + 1:pos + 3])[0]
            question = donnees[12:pos + 5]
            nom = '.'.join(etiquettes)
            genre = {33: 'SRV', 15: 'MX'}.get(qtype, '?')
            self.questions.append((genre, nom))
            enregistrements = self.reponses.get((genre, nom))
            if enregistrements is None:
                self.s.sendto(ident + struct.pack('>HHHHH', 0x8183, 1, 0, 0, 0) + question, origine)
                continue
            corps = b''
            for r in enregistrements:
                if genre == 'SRV':
                    rdata = struct.pack('>HHH', r[0], r[1], r[2]) + _nom(r[3])
                else:
                    rdata = struct.pack('>H', r[0]) + _nom(r[1])
                corps += b'\xc0\x0c' + struct.pack('>HHIH', qtype, 1, 300, len(rdata)) + rdata
            self.s.sendto(ident + struct.pack('>HHHHH', 0x8180, 1, len(enregistrements), 0, 0) + question + corps, origine)

    def arreter(self):
        self.s.close()

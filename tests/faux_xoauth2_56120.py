"""5.6.120 (lot S2) : faux Microsoft pour la messagerie par jeton — point de jeton (code + PKCE S256, code d'appareil, renouvellement avec
rotation), faux serveur SMTP et faux serveur IMAP qui EXIGENT XOAUTH2 (vrais échanges réseau sur 127.0.0.1, port choisi par le système).

- ``FauxIdentite`` : appelable comme ``microsoft56103.TRANSPORT``. Refuse, comme Microsoft, une demande de jeton dont les portées couvrent
  plusieurs ressources (Graph et Exchange) ; rend un jeton d'identité OpenID (``preferred_username``, ``oid``) quand ``openid`` est demandé.
- ``FauxSMTP`` : refuse ``AUTH LOGIN`` / ``AUTH PLAIN`` (535 5.7.139, authentification de base désactivée), vérifie la chaîne SASL XOAUTH2
  (``user=<boîte>^Aauth=Bearer <jeton>^A^A``), le jeton (valable, non expiré, portée ``SMTP.Send``, même compte) ; note MAIL, RCPT, DATA.
- ``FauxIMAP`` : refuse ``LOGIN`` ; ``AUTHENTICATE XOAUTH2`` vérifié de même (portée ``IMAP.AccessAsUser.All``) ; LIST, SELECT, APPEND, LOGOUT.
Aucun service réel ; données fictives (example.test)."""
import base64
import hashlib
import json
import socketserver
import threading
import time
from urllib.parse import parse_qs, urlsplit
import uuid

LOGIN = 'https://login.microsoftonline.com/common/oauth2/v2.0/'
EXO = 'https://outlook.office.com/'
SMTP_SEND = EXO + 'SMTP.Send'
IMAP_ALL = EXO + 'IMAP.AccessAsUser.All'
OIDC = ('openid', 'profile', 'email', 'offline_access')


def b64url(octets):
    return base64.urlsafe_b64encode(octets).decode().rstrip('=')


def id_token(compte, oid):
    entete = b64url(json.dumps({'alg': 'none', 'typ': 'JWT'}).encode())
    charge = b64url(json.dumps({'preferred_username': compte, 'oid': oid, 'tid': 'locataire-fictif', 'name': 'Fictif'}).encode())
    return entete + '.' + charge + '.'


def ressources(portees):
    out = set()
    for p in portees:
        if p.lower() in OIDC:
            continue
        out.add(p.rsplit('/', 1)[0].lower() if '://' in p else 'https://graph.microsoft.com')
    return out


class FauxIdentite:
    def __init__(self, horloge):
        self.horloge = horloge
        self.appels, self.codes, self.acces, self.renouvellements, self.appareils = [], {}, {}, {}, {}
        self.demandes = []                 # (type, portées demandées) de chaque échange au point de jeton
        self.portees_en_plus = []
        self.n = 0
        self.compte_id = {}
        self.erreur_renouvellement = ''    # 'invalid_grant', 'interaction_required'…

    def _json(self, valeur, statut=200):
        return statut, {}, json.dumps(valeur).encode()

    def _oid(self, compte):
        return self.compte_id.setdefault(compte, 'oid-' + hashlib.sha256(compte.encode()).hexdigest()[:12])

    def _jetons(self, compte, portees, avec_id):
        self.n += 1
        acces, renouv = 'exo-acces-%d-%s' % (self.n, uuid.uuid4().hex), 'exo-renouv-%d-%s' % (self.n, uuid.uuid4().hex)
        utiles = [p for p in portees if p.lower() not in OIDC]
        self.acces[acces] = {'compte': compte, 'portees': utiles, 'expire': self.horloge() + 3599}
        self.renouvellements[renouv] = {'compte': compte, 'portees': utiles, 'valide': True}
        out = {'token_type': 'Bearer', 'access_token': acces, 'refresh_token': renouv, 'expires_in': 3599, 'scope': ' '.join(utiles + self.portees_en_plus)}
        if avec_id:
            out['id_token'] = id_token(compte, self._oid(compte))
        return out

    def consentir(self, url, compte):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        self.n += 1
        code = 'code-exo-%d' % self.n
        self.codes[code] = {'defi': q['code_challenge'], 'methode': q['code_challenge_method'], 'redirect': q['redirect_uri'], 'compte': compte,
                            'portees': q['scope'].split(), 'client': q['client_id']}
        return {'state': q['state'], 'code': code}

    def __call__(self, methode, url, entetes, corps):
        self.appels.append((methode, url))
        if not url.startswith(LOGIN):
            return self._json({'error': 'inattendu'}, 404)
        f = {k: v[0] for k, v in parse_qs((corps or b'').decode()).items()}
        point = url[len(LOGIN):]
        portees = f.get('scope', '').split()
        if portees and len(ressources(portees)) > 1:   # Microsoft : une seule ressource par jeton (AADSTS28000)
            return self._json({'error': 'invalid_scope', 'error_description': 'AADSTS28000: multiple resources'}, 400)
        if point == 'devicecode':
            self.n += 1
            code = 'appareil-exo-%d-%s' % (self.n, uuid.uuid4().hex)
            self.appareils[code] = {'portees': portees, 'reponses': []}
            self.demandes.append(('devicecode', portees))
            return self._json({'device_code': code, 'user_code': 'MSG%dX7' % self.n, 'verification_uri': 'https://microsoft.com/devicelogin',
                               'expires_in': 900, 'interval': 5})
        g = f.get('grant_type')
        self.demandes.append((g, portees))
        if g == 'authorization_code':
            c = self.codes.pop(f.get('code'), None)
            if not c or c['redirect'] != f.get('redirect_uri') or c['client'] != f.get('client_id'):
                return self._json({'error': 'invalid_grant'}, 400)
            if c['methode'] != 'S256' or b64url(hashlib.sha256(f.get('code_verifier', '').encode()).digest()) != c['defi']:
                return self._json({'error': 'invalid_grant'}, 400)
            return self._json(self._jetons(c['compte'], c['portees'], 'openid' in c['portees']))
        if g == 'refresh_token':
            if self.erreur_renouvellement:
                return self._json({'error': self.erreur_renouvellement}, 400)
            r = self.renouvellements.get(f.get('refresh_token'))
            if not r or not r['valide']:
                return self._json({'error': 'invalid_grant'}, 400)
            r['valide'] = False
            return self._json(self._jetons(r['compte'], portees or r['portees'], 'openid' in portees))
        if g == 'urn:ietf:params:oauth:grant-type:device_code':
            a = self.appareils.get(f.get('device_code'))
            if not a:
                return self._json({'error': 'bad_verification_code'}, 400)
            reponse = a['reponses'].pop(0) if a['reponses'] else 'authorization_pending'
            if reponse.startswith('ok:'):
                return self._json(self._jetons(reponse[3:], a['portees'], 'openid' in a['portees']))
            return self._json({'error': reponse}, 400)
        return self._json({'error': 'unsupported_grant_type'}, 400)

    def verifier(self, chaine_b64, portee):
        """Contrôle d'un échange XOAUTH2 : (vrai, compte) ou (faux, motif)."""
        try:
            brut = base64.b64decode(chaine_b64, validate=True).decode('ascii')
        except (ValueError, UnicodeError):
            return False, 'base64'
        if not brut.startswith('user=') or not brut.endswith('\x01\x01') or brut.count('\x01') != 3:
            return False, 'format'
        user, auth = brut[:-2].split('\x01')
        if not auth.startswith('auth=Bearer '):
            return False, 'format'
        jeton = self.acces.get(auth[len('auth=Bearer '):])
        if jeton is None or jeton['expire'] < self.horloge():
            return False, 'jeton'
        if portee not in jeton['portees'] or jeton['compte'] != user[len('user='):]:
            return False, 'droit'
        return True, jeton['compte']

    def revoquer_tout(self):
        self.acces.clear()


class _Serveur(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False


class _Base:
    def __init__(self, identite, gestion):
        self.identite = identite
        self.journal, self.messages, self.connexions = [], [], 0
        self.serveur = _Serveur(('127.0.0.1', 0), gestion)
        self.serveur.faux = self
        self.port = self.serveur.server_address[1]
        threading.Thread(target=self.serveur.serve_forever, daemon=True).start()

    def arreter(self):
        self.serveur.shutdown()
        self.serveur.server_close()


class _GestionSMTP(socketserver.StreamRequestHandler):
    def ecrire(self, texte):
        self.wfile.write((texte + '\r\n').encode())

    def handle(self):
        faux = self.server.faux
        faux.connexions += 1
        authentifie, expediteur, destinataires = '', '', []
        self.ecrire('220 faux-smtp.example.test ESMTP')
        while True:
            ligne = self.rfile.readline()
            if not ligne:
                return
            texte = ligne.decode('utf-8', 'replace').rstrip('\r\n')
            mot = texte.split(' ', 1)[0].upper()
            faux.journal.append(mot if mot != 'AUTH' else 'AUTH ' + texte.split(' ')[1].upper())
            if mot in ('EHLO', 'HELO'):
                self.wfile.write(b'250-faux-smtp.example.test\r\n250-AUTH LOGIN XOAUTH2\r\n250 8BITMIME\r\n')
            elif mot == 'AUTH':
                parties = texte.split(' ')
                meca = parties[1].upper() if len(parties) > 1 else ''
                if faux.auth_desactive:
                    self.ecrire('535 5.7.139 Authentication unsuccessful, SmtpClientAuthentication is disabled for the Mailbox.')
                    continue
                if meca != 'XOAUTH2':
                    self.ecrire('535 5.7.139 Authentication unsuccessful, basic authentication is disabled.')
                    continue
                chaine = parties[2] if len(parties) > 2 else ''
                if not chaine:
                    self.ecrire('334 ')
                    chaine = self.rfile.readline().decode().strip()
                ok, valeur = faux.identite.verifier(chaine, SMTP_SEND)
                faux.essais.append((ok, valeur))
                if ok:
                    authentifie = valeur
                    self.ecrire('235 2.7.0 Authentication successful')
                else:
                    self.ecrire('535 5.7.3 Authentication unsuccessful')
            elif mot == 'MAIL':
                if not authentifie:
                    self.ecrire('530 5.7.57 Client not authenticated to send mail')
                    continue
                expediteur = texte
                self.ecrire('250 2.1.0 Sender OK')
            elif mot == 'RCPT':
                destinataires.append(texte)
                self.ecrire('250 2.1.5 Recipient OK')
            elif mot == 'DATA':
                self.ecrire('354 Start mail input; end with <CRLF>.<CRLF>')
                corps = []
                while True:
                    l = self.rfile.readline()
                    if not l or l in (b'.\r\n', b'.\n'):
                        break
                    corps.append(l)
                faux.messages.append({'compte': authentifie, 'de': expediteur, 'a': list(destinataires), 'octets': b''.join(corps)})
                destinataires = []
                self.ecrire('250 2.6.0 Queued mail for delivery')
            elif mot == 'QUIT':
                self.ecrire('221 2.0.0 Service closing transmission channel')
                return
            else:
                self.ecrire('250 OK')


class FauxSMTP(_Base):
    def __init__(self, identite):
        self.auth_desactive = False
        self.essais = []
        super().__init__(identite, _GestionSMTP)

    def fabrique(self):
        import smtplib
        faux = self

        def creer(cfg):
            faux.hotes.append(cfg.get('host'))
            return smtplib.SMTP('127.0.0.1', faux.port, timeout=10)
        self.hotes = []
        return creer


class _GestionIMAP(socketserver.StreamRequestHandler):
    def ecrire(self, texte):
        self.wfile.write((texte + '\r\n').encode())

    def handle(self):
        faux = self.server.faux
        faux.connexions += 1
        authentifie = ''
        self.ecrire('* OK faux IMAP4rev1 pret')
        while True:
            ligne = self.rfile.readline()
            if not ligne:
                return
            texte = ligne.decode('utf-8', 'replace').rstrip('\r\n')
            parties = texte.split(' ')
            etiquette, cmd = parties[0], (parties[1].upper() if len(parties) > 1 else '')
            faux.journal.append(cmd)
            if cmd == 'CAPABILITY':
                self.ecrire('* CAPABILITY IMAP4rev1 AUTH=XOAUTH2 UIDPLUS')
                self.ecrire(etiquette + ' OK CAPABILITY completed.')
            elif cmd == 'LOGIN':
                self.ecrire(etiquette + ' NO LOGIN failed.')
            elif cmd == 'AUTHENTICATE':
                if (parties[2].upper() if len(parties) > 2 else '') != 'XOAUTH2':
                    self.ecrire(etiquette + ' NO AUTHENTICATE failed.')
                    continue
                self.ecrire('+ ')
                chaine = self.rfile.readline().decode().strip()
                ok, valeur = faux.identite.verifier(chaine, IMAP_ALL)
                faux.essais.append((ok, valeur))
                if ok:
                    authentifie = valeur
                    self.ecrire(etiquette + ' OK AUTHENTICATE completed.')
                else:
                    self.ecrire(etiquette + ' NO AUTHENTICATE failed.')
            elif not authentifie and cmd not in ('LOGOUT', 'NOOP'):
                self.ecrire(etiquette + ' BAD Command received in Invalid state.')
            elif cmd == 'LIST':
                for nom in ('INBOX', 'Drafts', 'Sent'):
                    self.ecrire('* LIST (\\HasNoChildren) "/" "%s"' % nom)
                self.ecrire(etiquette + ' OK LIST completed.')
            elif cmd in ('SELECT', 'EXAMINE'):
                self.ecrire('* 0 EXISTS')
                self.ecrire('* OK [UIDVALIDITY 7] UIDs valid')
                self.ecrire(etiquette + ' OK [READ-WRITE] SELECT completed.')
            elif cmd == 'APPEND':
                n = int(texte.rsplit('{', 1)[1].rstrip('}'))
                self.ecrire('+ Ready for additional command text.')
                octets = self.rfile.read(n)
                self.rfile.readline()
                faux.ajouts.append({'compte': authentifie, 'boite': parties[2].strip('"'), 'octets': octets})
                self.ecrire(etiquette + ' OK [APPENDUID 7 %d] APPEND completed.' % len(faux.ajouts))
            elif cmd == 'LOGOUT':
                self.ecrire('* BYE Microsoft Exchange Server IMAP4 server signing off.')
                self.ecrire(etiquette + ' OK LOGOUT completed.')
                return
            else:
                self.ecrire(etiquette + ' OK completed.')


class FauxIMAP(_Base):
    def __init__(self, identite):
        self.essais, self.ajouts, self.hotes = [], [], []
        super().__init__(identite, _GestionIMAP)

    def classe(self):
        """Remplaçant de ``imaplib.IMAP4_SSL`` : même signature, connexion en clair au faux serveur local (le TLS n'est pas l'objet du test)."""
        import imaplib
        faux = self

        class IMAPLocal(imaplib.IMAP4):
            def __init__(self, host='', port=993, ssl_context=None, timeout=None):
                faux.hotes.append(host)
                super().__init__('127.0.0.1', faux.port, timeout=timeout)
        return IMAPLocal


def horloge_fixe(debut=None):
    t = [debut or time.time()]
    return t

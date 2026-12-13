import base64
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from email import policy
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import getaddresses, formataddr, format_datetime
from html.parser import HTMLParser
import imaplib
import re
import socket
import ssl
import time

from .common import Stop, digest, fold, read_secret

MID = re.compile(r'<[^<>\s\x00-\x20\x7f-\uffff]+@[^<>\s\x00-\x20\x7f-\uffff]+>')


def ids(s):
    return MID.findall(str(s))[:80]


def addresses(value):
    return [a.lower() for _, a in getaddresses([str(value)]) if a and '@' in a]


def subject_key(value):
    return re.sub(r'^(?:(?:re|tr|fwd?|aw)\s*:\s*)+', '', fold(value)).strip()


def imap_quote(s):
    if '\r' in s or '\n' in s or '\x00' in s:
        raise Stop('parametre_imap_invalide')
    return '"' + s.replace('\\', '\\\\').replace('"', '\\"') + '"'


def modified_utf7(s):
    out, buf = [], []
    def flush():
        if buf:
            out.append('&' + base64.b64encode(''.join(buf).encode('utf-16be')).decode().rstrip('=').replace('/', ',') + '-')
            buf.clear()
    for ch in s:
        if ' ' <= ch <= '~':
            flush()
            out.append('&-' if ch == '&' else ch)
        else:
            buf.append(ch)
    flush()
    return ''.join(out)


_VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
# 5.6.116 (C3) : « height » ancré (jamais précédé d'une lettre ou d'un tiret) : ``line-height:0`` et ``min-height:0`` ne masquent rien
_MASQUE_FIXE = re.compile(r'display\s*:\s*none|visibility\s*:\s*hidden|opacity\s*:\s*0(?:\.0+)?\s*(?:;|$)|'
                          r'(?<![\w-])(?:max-)?height\s*:\s*0(?:px)?\s*(?:;|$)[^"]*overflow\s*:\s*hidden|'
                          r'overflow\s*:\s*hidden[^"]*(?<![\w-])(?:max-)?height\s*:\s*0(?:px)?\s*(?:;|$)', re.I)
# 5.6.109 (C01) : version de l'extraction du corps d'un courriel (texte lu par l'avocat, l'index de recherche et l'IA). Elle entre dans la
# clé des caches de corps extraits : un changement de règle (ici, la sémantique des tailles de police et le repli sur la partie HTML)
# fait recalculer les corps déjà lus avec l'ancienne règle, depuis le message d'origine, jamais pendant un affichage.
EXTRACTEUR_VERSION = 3   # 5.6.116 (C3) : une taille de police nulle ne masque plus que le texte direct du bloc
_TAILLE = re.compile(r'font-size\s*:\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?)\s*([a-z%]*)\s*(?:!\s*important\s*)?(?:;|$)', re.I)
# une unité absolue se ramène au pixel CSS ; le seuil garde la règle d'origine (1 px et 1 pt masqués, 2 px lisibles)
_ABSOLUES = {'px': 1.0, 'pt': 96 / 72, 'pc': 16.0, 'in': 96.0, 'cm': 96 / 2.54, 'mm': 96 / 25.4, 'q': 96 / 101.6}
# une unité relative se ramène à une proportion du texte voisin (1em, 0.9em, 90 % : texte normal) ; l'unité de fenêtre à 1 % de sa largeur
_RELATIVES = {'em': 1.0, 'rem': 1.0, '%': 0.01, 'ex': 0.5, 'ch': 0.5, 'lh': 1.0, 'rlh': 1.0, 'vw': 1.0, 'vh': 1.0, 'vmin': 1.0, 'vmax': 1.0}
SEUIL_ABSOLU = 96 / 72        # pixels CSS : au plus 1 pt (1 px compris) est illisible
SEUIL_RELATIF = 0.2           # proportion : au plus 0,2 em (20 %) est illisible


def taille_masquante(style):
    """Une déclaration ``font-size`` du style rend-elle le texte illisible ? Valeur nulle dans toute unité ; valeur microscopique en
    unité absolue (au plus 1 px ou 1 pt, et leurs équivalents mm, cm, in, pc, Q) ; valeur microscopique en unité relative (au plus
    0,2 em ou rem, 20 %). Une taille relative normale (1em, 0.9em, 1rem, 90 %) n'est jamais du texte caché. Unité inconnue ou valeur
    sans unité non nulle : déclaration invalide, ignorée par un navigateur, donc texte visible."""
    for nombre, unite in _TAILLE.findall(str(style or '')):
        try:
            valeur = float(nombre)
        except ValueError:
            continue
        unite = unite.lower()
        if valeur <= 0:
            if valeur == 0 and (not unite or unite in _ABSOLUES or unite in _RELATIVES):
                return True
            continue
        if unite in _ABSOLUES and valeur * _ABSOLUES[unite] <= SEUIL_ABSOLU + 1e-9:
            return True
        if unite in _RELATIVES and valeur * _RELATIVES[unite] <= SEUIL_RELATIF + 1e-9:
            return True
    return False


class _Masque:
    """Filtre partagé du texte caché par la mise en forme (``mailbox.PlainHTML``, ``lecteur56106``, ``volet56101``) : même appel que
    l'expression d'origine, ``_MASKED.search(style)`` rend une valeur vraie si le style masque le texte. 5.6.109 (C01) : les tailles de
    police sont lues avec leur unité (``taille_masquante``) au lieu d'être comparées comme des chaînes."""
    pattern = _MASQUE_FIXE.pattern

    @staticmethod
    def search(style):
        style = str(style or '')
        return _MASQUE_FIXE.search(style) or (taille_masquante(style) or None)


_MASKED = _Masque()


def masque_total(style):
    """5.6.116 (C3) : le style retire-t-il tout le bloc, images et descendants compris (``display:none``, ``visibility:hidden``,
    ``opacity:0``, hauteur nulle avec débordement caché) ? Le vrai texte caché, souvent un piège pour l'IA."""
    return bool(_MASQUE_FIXE.search(str(style or '')))


_TAILLE_MOT = re.compile(r'font-size\s*:\s*(xx-small|x-small|small|medium|large|x-large|xx-large|xxx-large|initial)\s*(?:!\s*important\s*)?(?:;|$)', re.I)
_RELATIVES_AU_PARENT = ('em', '%', 'ex', 'ch', 'lh')


def taille_retablie(style):
    """5.6.116 (C3) : le style remet-il une taille LISIBLE indépendante du parent (unité absolue, ``rem``, unité de fenêtre, mot-clé
    absolu) ? Sous un bloc de taille nulle, ``1em`` ou ``100 %`` restent nuls : seuls ces cas rendent son texte visible."""
    style = str(style or '')
    if taille_masquante(style):
        return False
    if _TAILLE_MOT.search(style):
        return True
    for nombre, unite in _TAILLE.findall(style):
        try:
            valeur = float(nombre)
        except ValueError:
            continue
        unite = unite.lower()
        if valeur > 0 and (unite in _ABSOLUES or (unite in _RELATIVES and unite not in _RELATIVES_AU_PARENT)):
            return True
    return False


def etat_masque(parent, attrs):
    """5.6.116 (C3) : (texte masqué, bloc entier masqué) d'un élément ouvert, d'après l'état du parent et ses attributs. Une taille de
    police nulle ou minuscule ne masque que le TEXTE (jamais une image, jamais un descendant qui remet une taille lisible) ; ``hidden``,
    ``display:none``, ``visibility:hidden``, ``opacity:0`` masquent tout le bloc."""
    texte_parent, total_parent = parent
    a = attrs if isinstance(attrs, dict) else dict((str(k or '').lower(), v or '') for k, v in attrs)
    style = a.get('style', '') or ''
    if total_parent or 'hidden' in a or masque_total(style):
        return True, True
    if _MASKED.search(style):              # le filtre commun (taille nulle ou minuscule) : texte direct seulement
        return True, False
    if taille_retablie(style):
        return False, False
    return texte_parent, False


DEFAULT_UNSEEN_DAYS = 14


class PlainHTML(HTMLParser):
    """Texte d'un courriel HTML. 5.6.59 : le texte masqué par la mise en forme (display:none, taille nulle, opacité nulle, attribut
    hidden) n'est pas lu comme le reste ; il est mis de côté et signalé (``bouclier5659.hidden_marker``)."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden, self.masked_parts, self.stack = [], 0, [], []
    def _masked(self):
        return bool(self.stack) and self.stack[-1][1]
    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style', 'head'): self.hidden += 1
        if tag in ('p', 'br', 'div', 'li', 'tr'): self.parts.append('\n')
        if tag not in _VOID:
            # 5.6.116 (C3) : (balise, texte masqué, bloc masqué) ; une taille nulle n'est plus héritée par un descendant de taille lisible
            parent = (self.stack[-1][1], self.stack[-1][2]) if self.stack else (False, False)
            self.stack.append((tag,) + etat_masque(parent, dict((k, v or '') for k, v in attrs)))
    def handle_startendtag(self, tag, attrs):
        if tag in ('p', 'br', 'div', 'li', 'tr'): self.parts.append('\n')
    def handle_endtag(self, tag):
        if tag in ('script', 'style', 'head') and self.hidden: self.hidden -= 1
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                break
    def handle_data(self, data):
        if self.hidden: return
        (self.masked_parts if self._masked() else self.parts).append(data)


def partie_html_du_corps(msg):
    """Partie HTML du CORPS de ce message, ou ``None``. Un fichier HTML joint (partie nommée, ou marquée « attachment ») n'est pas le
    corps : ``get_body`` le proposerait pourtant quand il est rangé « inline » à côté d'un texte vide."""
    try:
        part = msg.get_body(preferencelist=('html',))
    except (LookupError, ValueError, AttributeError):
        return None
    if part is None or part.get_content_type() != 'text/html' or part.get_filename() or part.is_attachment():
        return None
    return part


def body_text(msg):
    body = msg.get_body(preferencelist=('plain', 'html'))
    if body is None:
        return ''
    try:
        text = body.get_content()
    except (LookupError, UnicodeError):
        return ''
    if not isinstance(text, str): return ''
    # Une partie plain vide ne doit pas cacher la version HTML du même message.
    if body.get_content_type() == 'text/plain' and not text.strip():
        alternative = partie_html_du_corps(msg)   # 5.6.109 (C01) : jamais un fichier HTML joint pris pour le corps
        if alternative is not None:
            try:
                contenu = alternative.get_content()
            except (LookupError, UnicodeError):
                contenu = ''
            if isinstance(contenu, str) and contenu.strip():
                body, text = alternative, contenu
    if body.get_content_type() == 'text/html':
        p = PlainHTML()
        p.feed(text)
        from .bouclier5659 import hidden_marker
        text = ''.join(p.parts) + hidden_marker(''.join(p.masked_parts))
    return text.strip()


def draft_key(msg):
    """Canonicalize only outer whitespace from a folded private IMAP header.

    Python 3.12.3 can retain the continuation space when a 64-character key
    is serialized on a separate line. Internal whitespace and duplicate keys
    must still fail the read-back check.
    """
    values=msg.get_all('X-AxiorHub-Draft-Key',[])
    if len(values)!=1:return ''
    value=str(values[0]).strip(' \t\r\n')
    return value if re.fullmatch(r'[a-f0-9]{64}',value) else ''


@dataclass
class Mail:
    uid: str
    uidvalidity: str
    mailbox: str
    flags: set
    timestamp: datetime
    msg: EmailMessage
    partiel: dict = None   # 5.6.116 (C1) : gros courriel lu en deux temps (``lecture56116``) : {'taille_lue', 'tronque', 'non_lues'}
    @property
    def mid(self):
        values = ids(self.msg.get('Message-ID', ''))
        return values[0] if len(values) == 1 else ''
    @property
    def refs(self):
        return ids(self.msg.get('References', '')) + ids(self.msg.get('In-Reply-To', ''))
    @property
    def root(self): return self.refs[0] if self.refs else self.mid
    @property
    def sender(self):
        aa = addresses(self.msg.get('From', ''))
        return aa[0] if len(aa) == 1 else ''
    @property
    def subject(self): return str(self.msg.get('Subject', ''))[:500]
    @property
    def text(self): return body_text(self.msg)
    def public(self):
        return {'id': self.mid, 'sender': self.sender, 'subject': self.subject,
                'received_at': self.timestamp.isoformat(), 'text': self.text}
    def key(self, account):
        return digest('|'.join([account, self.mailbox, self.uidvalidity, self.uid]))


def exclusion(mail, cfg, allow_seen=False):
    # ``\\Seen`` is a user-interface state, not a durable ingestion marker.
    # Since 3.1.0, the periodic collector may inspect a bounded recent window
    # of read messages.  UIDVALIDITY/UID remains the idempotency boundary.
    if '\\Seen' in mail.flags and not allow_seen: return 'deja_lu'
    if '\\Answered' in mail.flags: return 'deja_repondu'
    if '\\Deleted' in mail.flags: return 'marque_supprime'
    own = own_addresses(cfg)
    if str(mail.sender or '').lower() in own: return 'message_du_cabinet'
    sender = mail.sender
    if sender in {x.lower() for x in cfg.get('excluded_senders', [])}: return 'expediteur_exclu'
    if sender.rsplit('@', 1)[-1] in cfg.get('excluded_domains', []): return 'domaine_exclu'
    subject = fold(mail.subject)
    if re.match(r'^(?:preview\s+)?report domain\s*:',subject) and 'report-id' in subject:
        return 'rapport_dmarc'
    if (re.search(r'\brecrutements?\b|\bcandidature\b',subject) and
            re.search(r'\bprofil\b|\bjuriste\b|\brecherche active\b|\bcv\b',subject)):
        return 'sollicitation_recrutement'
    # Match a replacement offer, never the isolated words garde à vue or RPVA.
    if (re.search(r'remplacement|remplacant|cherche.{0,25}confrere|permanence', subject)
            and re.search(r'garde.{0,8}vue|\bgav\b', subject)):
        return 'remplacement_garde_a_vue'
    if re.search(r'\b(rpva|e.?barreau)\b', subject) and re.search(r'notification|accuse.{0,8}reception|avis automatique', subject):
        return 'notification_rpva'
    if mail.msg.get('List-Id') or mail.msg.get('List-Unsubscribe'): return 'liste_diffusion'
    auto = str(mail.msg.get('Auto-Submitted', '')).lower().strip()
    if auto and auto != 'no': return 'message_automatique'
    if str(mail.msg.get('Precedence', '')).lower() in ('bulk', 'junk', 'list'): return 'envoi_en_masse'
    if str(mail.msg.get('X-Spam-Flag', '')).upper() == 'YES': return 'indesirable'
    if re.match(r'^(no-?reply|ne-?pas-?repondre|mailer-daemon|postmaster)@', sender): return 'adresse_automatique'
    for pattern in cfg.get('excluded_subject_patterns', []):
        if re.search(pattern, subject): return 'objet_exclu'
    return ''


def message_issue(mail, cfg):
    if not mail.mid: return 'message_id_absent_ou_invalide'
    if not mail.sender or len(mail.msg.get_all('From', [])) != 1: return 'expediteur_ambigu'
    reply = addresses(mail.msg.get('Reply-To', ''))
    if reply and reply != [mail.sender]: return 'reply_to_different_a_verifier'
    if len(mail.msg.get_all('Reply-To', [])) > 1: return 'reply_to_ambigu'
    if not mail.text: return 'corps_non_lisible'
    if len(mail.text) > cfg.get('max_body_chars', 24000): return 'message_trop_long'
    return ''


def own_addresses(cfg):
    """5.6.11 : adresses du cabinet = « own_addresses » + adresse d'expédition + identifiant de connexion s'il est une adresse.
    Un courriel que l'avocat s'envoie depuis son adresse principale n'est jamais une demande à traiter."""
    own = {str(x).strip().lower() for x in cfg.get('own_addresses', []) if str(x).strip()}
    for key in ('from_address', 'username'):
        value = str(cfg.get(key) or '').strip().lower()
        if '@' in value:
            own.add(value)
    # 5.6.56 (audit 5.6.55, § 3.1) : registre unique des identités du cabinet (adresses, expédition, identifiant, alias, identités)
    from .sens5643 import identities, retirees
    return (own | set(identities(cfg))) - retirees(cfg)   # 5.6.89 : registre des adresses confirmées ou retirées, par compte


def recipient_issue(mail, cfg, allowed_recipients=()):
    reason=message_issue(mail,cfg)
    if reason:return reason
    own = own_addresses(cfg)
    recipients = addresses(mail.msg.get('To', '')) + addresses(mail.msg.get('Cc', ''))
    if not own.intersection(recipients): return 'destinataire_cabinet_non_etabli'
    if any(x not in own and x != mail.sender and x not in allowed_recipients for x in recipients):
        return 'destinataires_multiples_a_verifier'
    return ''


def connect(cfg):
    from .common import release_before_network
    release_before_network('imap')   # 5.6.32 : aucun verrou SQLite tenu pendant la connexion à la messagerie
    from .traces5694 import etape
    etape('imap', 'connexion')   # 5.6.94 (T06) : étape notée pour qualifier une erreur, jamais son contenu
    """5.6.30 : connexion IMAP chiffrée — TLS direct (993, par défaut) ou STARTTLS (143, ou « security » = starttls) — avec la cause
    exacte d'un échec (serveur introuvable, port fermé, délai, port sans TLS direct, certificat refusé)."""
    host = str(cfg['host'])
    try:
        port = int(cfg.get('port') or 993)
    except (TypeError, ValueError):
        raise Stop('imap_port_invalide') from None
    security = str(cfg.get('security') or ('starttls' if port == 143 else 'ssl')).lower()
    from .common import _contexte_tls
    context = _contexte_tls()   # 5.6.118 (L3) : contexte par défaut créé une fois par processus (35 à 40 ms par connexion sous Windows)
    try:   # 5.6.96 (M03) : délai de connexion borné par l'appelant (lecture de la discussion), 45 s par défaut
        timeout = max(1, min(int(cfg.get('connect_timeout_seconds') or 45), 300))
    except (TypeError, ValueError):
        timeout = 45
    try:
        if security == 'starttls':
            conn = imaplib.IMAP4(host, port, timeout=timeout)
            if 'STARTTLS' not in conn.capabilities:
                raise Stop('imap_starttls_indisponible')
            conn.starttls(ssl_context=context)
            return conn
        return imaplib.IMAP4_SSL(host, port, ssl_context=context, timeout=timeout)
    except socket.gaierror:
        raise Stop('imap_serveur_introuvable') from None
    except ssl.SSLCertVerificationError:
        raise Stop('imap_certificat_refuse') from None
    except ssl.SSLError as error:
        if 'WRONG_VERSION_NUMBER' in str(error).upper():
            raise Stop('imap_port_sans_tls_direct') from None
        raise Stop('imap_tls_echoue') from None
    except ConnectionRefusedError:
        raise Stop('imap_port_ferme') from None
    except (TimeoutError, socket.timeout):
        raise Stop('imap_delai_depasse') from None
    except (imaplib.IMAP4.error, OSError):
        raise Stop('connexion_imap_echouee') from None


def _noter_imap(secondes, commandes=1):
    """5.6.100 (lot F, R08) : temps et nombre de commandes IMAP de la requête de page en cours (``Server-Timing``), des nombres seulement."""
    try:
        from .affichage5696 import requete_imap
        requete_imap(secondes, commandes)
    except Exception:   # noqa: BLE001 — la mesure ne gêne jamais la messagerie
        pass


# Commandes qui partent vers le serveur : comptées et chronométrées ; ``response``, ``capabilities``… sont des lectures locales.
_COMMANDES_SERVEUR = frozenset(('login', 'select', 'uid', 'search', 'fetch', 'append', 'list', 'lsub', 'status', 'store', 'copy', 'expunge', 'noop',
                                'create', 'delete', 'rename', 'subscribe', 'logout', 'capability', 'namespace', 'getquota', 'idle', 'move', 'starttls',
                                'authenticate'))   # 5.6.120 (lot S2) : XOAUTH2


class _ConnexionMesuree:
    """5.6.100 (lot F, R08) : connexion ``imaplib`` dont chaque commande vers le serveur est chronométrée pour ``Server-Timing``. Tout le reste
    (attributs, réponses en attente, socket) passe tel quel : aucune commande ajoutée, aucun contenu noté."""
    __slots__ = ('_conn',)

    def __init__(self, conn):
        object.__setattr__(self, '_conn', conn)

    def __getattr__(self, nom):
        valeur = getattr(self._conn, nom)
        if nom not in _COMMANDES_SERVEUR or not callable(valeur):
            return valeur

        def mesuree(*args, **kwargs):
            debut = time.perf_counter()
            try:
                return valeur(*args, **kwargs)
            finally:
                _noter_imap(time.perf_counter() - debut)
        return mesuree

    def __setattr__(self, nom, valeur):
        setattr(self._conn, nom, valeur)


# 5.6.100 (lot F, R07) : en-têtes lus pour une liste (aucun corps) et taille d'un lot UID FETCH.
CHAMPS_LISTE = ('FROM', 'TO', 'CC', 'SUBJECT', 'DATE', 'MESSAGE-ID', 'CONTENT-TYPE')
CHAMPS_LISTE += ('REPLY-TO', 'RETURN-PATH', 'AUTHENTICATION-RESULTS', 'LIST-ID', 'LIST-UNSUBSCRIBE')   # 5.6.106 (lot F) : pastille anti-fraude de la liste (en-têtes seuls)
LOT_ENTETES = 100


def _reponses_fetch(data):
    """Réponse brute d'un UID FETCH groupé -> [(méta, littéral ou None)]. Un message arrive en tuple (préfixe, littéral) suivi d'un
    complément (``)`` ou `` FLAGS (...))`` selon le serveur) ; une réponse sans littéral (drapeaux non sollicités) reste seule."""
    sortie, courant = [], None
    for element in data or ():
        if isinstance(element, tuple) and len(element) >= 2:
            if courant is not None:
                sortie.append(courant)
            courant = [bytes(element[0] or b''), element[1] if isinstance(element[1], bytes) else None]
        elif isinstance(element, bytes):
            if courant is not None and not re.match(rb'\d+ \(', element):
                courant[0] += b' ' + element
            else:
                if courant is not None:
                    sortie.append(courant)
                    courant = None
                sortie.append([element, None])
    if courant is not None:
        sortie.append(courant)
    return [(m, l) for m, l in sortie]


class Mailbox:
    def __init__(self, cfg):
        self.cfg = cfg
        debut = time.perf_counter()
        self.conn = _ConnexionMesuree(connect(cfg))
        _noter_imap(time.perf_counter() - debut, 0)   # 5.6.100 (lot F) : connexion et TLS comptés en temps, pas en commandes
        from .traces5694 import etape
        etape('imap', 'login')
        try:
            if str(cfg.get('authentification') or '').strip().lower() == 'microsoft':   # 5.6.120 (lot S2) : jeton Microsoft (XOAUTH2), aucun mot de passe lu
                from .messagerie_microsoft56120 import authentifier_imap
                authentifier_imap(self.conn, cfg)
            else:
                self.conn.login(cfg['username'], read_secret(cfg['password_file']))
        except imaplib.IMAP4.error:
            raise Stop('imap_identifiants_refuses') from None
        except OSError:
            raise Stop('connexion_imap_echouee') from None
        self.selected, self.validity = '', ''

    def close(self):
        try: self.conn.logout()
        except (imaplib.IMAP4.error, OSError): pass

    def select(self, folder):
        from .charge5693 import compter
        compter('imap')   # 5.6.93 : commandes IMAP comptées (page « Charge du serveur »)
        from .traces5694 import etape
        etape('imap', 'select')   # 5.6.94 (T06)
        result, _ = self.conn.select(imap_quote(modified_utf7(folder)), readonly=True)
        if result != 'OK': raise Stop('dossier_imap_inaccessible')
        _, vv = self.conn.response('UIDVALIDITY')
        if not vv or not vv[0]: raise Stop('uidvalidity_absent')
        self.selected, self.validity = folder, vv[0].decode()
        return self.validity

    def search_selection(self, *criteria):
        """5.6.100 (lot F, R07) : UID SEARCH dans la boîte déjà sélectionnée par ``select`` (aucune nouvelle sélection)."""
        if not self.selected:
            raise Stop('dossier_imap_non_selectionne')
        from .charge5693 import compter
        compter('imap')
        from .traces5694 import etape
        etape('imap', 'search')
        status, result = self.conn.uid('SEARCH', None, *criteria)
        if status != 'OK': raise Stop('recherche_imap_echouee')
        return result[0].decode().split() if result and result[0] else []

    def entetes(self, folder, uids, expected_validity=None):
        """5.6.100 (lot F, R07) : en-têtes utiles (``CHAMPS_LISTE``), drapeaux et date de réception d'une page de messages en UID FETCH
        groupés (``LOT_ENTETES`` par commande), sans aucun corps ni marquage « lu » (``BODY.PEEK``). La boîte n'est sélectionnée que si elle
        ne l'est pas déjà ; l'UIDVALIDITY attendue est comparée à celle de la sélection courante (``uidvalidity_modifiee`` sinon).
        Rend {uid: Mail} ; un message disparu ou sans date de réception lisible est simplement absent, comme avant."""
        validity = self.validity if (self.selected == folder and self.validity) else self.select(folder)
        if expected_validity is not None and str(expected_validity) != str(validity):
            raise Stop('uidvalidity_modifiee')
        uids = [str(u) for u in uids if re.fullmatch(r'\d{1,12}', str(u))]
        trouves = {}
        from .charge5693 import compter
        from .traces5694 import etape
        demande = '(UID FLAGS INTERNALDATE BODY.PEEK[HEADER.FIELDS (%s)])' % ' '.join(CHAMPS_LISTE)
        for debut in range(0, len(uids), LOT_ENTETES):
            lot = uids[debut:debut + LOT_ENTETES]
            compter('imap')
            etape('imap', 'fetch')
            status, data = self.conn.uid('FETCH', ','.join(lot), demande)
            if status != 'OK':
                raise Stop('lecture_imap_echouee')
            octets = 0
            for meta, litteral in _reponses_fetch(data):
                uid = re.search(rb'UID (\d+)', meta)
                date = re.search(rb'INTERNALDATE "([^"]+)"', meta)
                if not uid or litteral is None or not date:
                    continue
                try:
                    stamp = datetime.strptime(date[1].decode(), '%d-%b-%Y %H:%M:%S %z')
                except ValueError:
                    continue
                octets += len(litteral)
                flags = {x.decode() for x in imaplib.ParseFlags(meta)}
                message = BytesParser(policy=policy.default).parsebytes(litteral)
                trouves[uid[1].decode()] = Mail(uid[1].decode(), validity, folder, flags, stamp, message)
            compter('imap_octets', octets)
        return trouves

    def search(self, folder, *criteria):
        self.select(folder)
        from .charge5693 import compter
        compter('imap')
        from .traces5694 import etape
        etape('imap', 'search')
        status, result = self.conn.uid('SEARCH', None, *criteria)
        if status != 'OK': raise Stop('recherche_imap_echouee')
        return result[0].decode().split() if result and result[0] else []

    def fetch(self, folder, uid, headers_only=False, *, expected_validity=None):
        validity = self.select(folder)
        if expected_validity is not None and str(expected_validity) != validity:
            raise Stop('uidvalidity_modifiee')
        from .charge5693 import compter
        compter('imap', 2)
        from .traces5694 import etape
        etape('imap', 'fetch')
        status, rr = self.conn.uid('FETCH', uid, '(UID FLAGS INTERNALDATE RFC822.SIZE)')
        meta = b' '.join(x for x in rr if isinstance(x, bytes))
        if status != 'OK' or not meta: raise Stop('message_imap_disparu')
        size = re.search(br'RFC822.SIZE (\d+)', meta)
        flags = {x.decode() for x in imaplib.ParseFlags(meta)}
        date = re.search(br'INTERNALDATE "([^"]+)"', meta)
        if not date: raise Stop('date_imap_absente')
        try:
            stamp = datetime.strptime(date[1].decode(), '%d-%b-%Y %H:%M:%S %z')
        except ValueError: raise Stop('date_imap_invalide') from None
        from .lecture56116 import limite_corps, lire_en_deux_temps
        if not headers_only and (not size or int(size[1]) > limite_corps(self.cfg)):
            # 5.6.116 (C1) : plus de refus en bloc : structure d'abord, puis le texte, le HTML et les petites images intégrées ; les pièces
            # restent dans le message, vides et marquées, et sont lues une par une à la demande (``lire_partie``)
            message, partiel = lire_en_deux_temps(self.conn, uid, limite_corps(self.cfg), compter)
            return Mail(uid, validity, folder, flags, stamp, message, partiel)
        query = '(BODY.PEEK[HEADER])' if headers_only else '(BODY.PEEK[])'
        status, data = self.conn.uid('FETCH', uid, query)
        raw = b''.join(x[1] for x in data if isinstance(x, tuple) and isinstance(x[1], bytes))
        compter('imap_octets', len(raw))   # 5.6.94 (T01) : octets du lot IMAP dans la trace du travail
        if status != 'OK' or not raw: raise Stop('lecture_imap_echouee')
        message = BytesParser(policy=policy.default).parsebytes(raw)
        return Mail(uid, validity, folder, flags, stamp, message)

    def lire_partie(self, folder, uid, section, expected_validity=None, limite=None):
        """5.6.116 (C1) : octets (encodés, tels que le serveur les conserve) d'UNE partie d'un message (``BODY.PEEK[section]`` : le message
        n'est pas marqué lu), pour une pièce non lue d'un gros courriel. Même garde que ``fetch`` : UIDVALIDITY confirmée."""
        from .lecture56116 import SECTION
        if not SECTION.match(str(section or '')):
            raise Stop('piece_invalide')
        validity = self.select(folder)
        if expected_validity is not None and str(expected_validity) != validity:
            raise Stop('uidvalidity_modifiee')
        from .charge5693 import compter
        compter('imap')
        from .traces5694 import etape
        etape('imap', 'fetch')
        status, data = self.conn.uid('FETCH', uid, '(BODY.PEEK[%s])' % section)
        if status != 'OK' or not data or data == [None]:
            raise Stop('lecture_imap_echouee')
        brut = b''.join(x[1] for x in data if isinstance(x, tuple) and len(x) >= 2 and isinstance(x[1], bytes))
        compter('imap_octets', len(brut))
        if limite and len(brut) > int(limite):
            raise Stop('piece_trop_volumineuse')
        return brut

    def fetch_raw(self, folder, uid, expected_validity=None, limit=50 * 1024 * 1024):
        """5.6.43 (cahier v9, § 10.3) : octets COMPLETS d'un message pour sa conservation, tels que le serveur les donne.
        Boîte ouverte en lecture seule, ``BODY.PEEK[]`` (le message n'est pas marqué lu) ; aucune commande STORE, MOVE ou EXPUNGE.
        L'UIDVALIDITY doit être celle de la sélection validée : une UID réutilisée ne désigne jamais un autre message."""
        validity = self.select(folder)
        if expected_validity and str(expected_validity) != str(validity):
            raise Stop('uidvalidity_modifiee')
        from .traces5694 import etape
        etape('imap', 'fetch_raw')
        status, rr = self.conn.uid('FETCH', uid, '(UID FLAGS INTERNALDATE RFC822.SIZE)')
        meta = b' '.join(x for x in rr if isinstance(x, bytes))
        if status != 'OK' or not meta: raise Stop('message_imap_disparu')
        size = re.search(br'RFC822.SIZE (\d+)', meta)
        if not size: raise Stop('taille_imap_absente')
        if int(size[1]) > int(limit): raise Stop('message_trop_volumineux_pour_conservation')
        date = re.search(br'INTERNALDATE "([^"]+)"', meta)
        try:
            internal = datetime.strptime(date[1].decode(), '%d-%b-%Y %H:%M:%S %z').isoformat() if date else ''
        except ValueError:
            internal = ''
        status, data = self.conn.uid('FETCH', uid, '(BODY.PEEK[])')
        raw = b''.join(x[1] for x in data if isinstance(x, tuple) and isinstance(x[1], bytes))
        if status != 'OK' or not raw: raise Stop('lecture_imap_echouee')
        return {'folder': folder, 'uidvalidity': str(validity), 'uid': str(uid), 'raw': raw, 'rfc822_size': int(size[1]),
                'internaldate': internal, 'flags': sorted(x.decode() for x in imaplib.ParseFlags(meta)), 'complete': len(raw) == int(size[1])}

    def unseen(self):
        criteria = ['UNSEEN','UNDELETED']
        days = self.cfg.get('lookback_days',0) or DEFAULT_UNSEEN_DAYS   # 5.6.82 : jamais tout l'historique des non-lus
        if days > 0:
            since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%d-%b-%Y')
            criteria += ['SINCE',since]
        return list(reversed(self.search(self.cfg['inbox'], *criteria)))

    def candidates(self):
        """Return bounded new/recent UIDs, newest first, without duplicates.

        UNSEEN is still queried first for compatibility.  A second bounded
        search includes messages already opened by a user in Roundcube.  The
        state database, keyed by account/mailbox/UIDVALIDITY/UID, decides
        whether a UID has already been processed.
        """
        unseen = self.unseen()
        if not self.cfg.get('process_seen_recent', True):
            return unseen
        days = max(1, min(int(self.cfg.get('retroactive_lookback_days', 7)), 31))
        limit = max(1, min(int(self.cfg.get('retroactive_max_candidates_per_run', 80)), 500))
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime('%d-%b-%Y')
        recent = self.search(self.cfg['inbox'], 'UNDELETED', 'SINCE', since)
        # IMAP UIDs are decimal and monotonically increasing within one
        # UIDVALIDITY epoch.  Fall back to lexical ordering for defensive
        # compatibility with test doubles.
        def order(uid):
            try: return (1, int(uid))
            except (TypeError, ValueError): return (0, str(uid))
        merged = {str(uid) for uid in unseen}
        merged.update(str(uid) for uid in recent)
        return sorted(merged, key=order, reverse=True)[:limit]

    def thread(self, mail, autoriser=None):
        """Autres messages du fil. 5.6.97 (B01) : ``autoriser(m)`` (facultatif) est appelé sur les seuls en-têtes de chaque message ; un
        message refusé est écarté sans que son corps soit jamais lu."""
        if not mail.root: return []
        found = []
        for folder in [self.cfg['inbox'], self.cfg['sent']]:
            uu = self.search(folder, 'UNDELETED', 'OR', 'HEADER', 'Message-ID', imap_quote(mail.root),
                             'OR', 'HEADER', 'References', imap_quote(mail.root),
                             'HEADER', 'In-Reply-To', imap_quote(mail.root))
            if len(uu) > self.cfg.get('max_thread_messages', 35):
                raise Stop('fil_trop_long')
            for uid in uu:
                if autoriser is not None:
                    head = self.fetch(folder, uid, headers_only=True)
                    if head.mid == mail.mid or not autoriser(head): continue
                m = self.fetch(folder, uid)
                if m.mid == mail.mid: continue
                # No subject-only joins: they can blend separate legal matters.
                if m.root == mail.root or mail.root in m.refs or m.mid == mail.root:
                    if len(m.text) > self.cfg.get('max_body_chars', 24000):
                        raise Stop('historique_trop_long')
                    found.append(m)
        unique = {}
        for m in found: unique[m.mid or (m.mailbox + ':' + m.uid)] = m
        return sorted(unique.values(), key=lambda m: m.timestamp)

    def existing_draft(self, mail, draft_mid=None):
        folder = self.cfg['drafts']
        if draft_mid and self.find_own_draft(draft_mid):
            return True
        for key in set([mail.mid, mail.root] + mail.refs):
            if key and self.search(folder, 'UNDELETED', 'OR', 'HEADER', 'In-Reply-To', imap_quote(key),
                                   'HEADER', 'References', imap_quote(key)):
                return True
        # Some clients save drafts without reply headers. Conservatively inspect
        # recent drafts to the same correspondent with the same normalized subject.
        since = (datetime.now(timezone.utc) - timedelta(days=60)).strftime('%d-%b-%Y')
        uu = self.search(folder, 'UNDELETED', 'SINCE', since, 'TO', imap_quote(mail.sender))
        if len(uu) > 60: raise Stop('trop_de_brouillons_a_controler')
        for uid in uu:
            d = self.fetch(folder, uid, headers_only=True)
            if subject_key(d.subject) == subject_key(mail.subject): return True
        return False

    def find_own_draft(self, draft_mid):
        folder = self.cfg['drafts']
        matches = []
        for uid in self.search(folder, 'UNDELETED', 'HEADER', 'Message-ID', imap_quote(draft_mid)):
            draft = self.fetch(folder, uid)
            key = draft_mid.removeprefix('<axiorhub-').removesuffix('@mail-agent.local>')
            if (re.fullmatch(r'[a-f0-9]{64}',key) and draft.mid == draft_mid and '\\Draft' in draft.flags and
                    draft_key(draft.msg) == key and draft.text):
                matches.append(uid)
        if len(matches) > 1: raise Stop('plusieurs_brouillons_meme_identifiant')
        return bool(matches)

    def verify_draft(self, expected):
        """Read the stored message back from the configured Drafts folder.

        An APPEND OK response alone does not establish that the right draft is
        visible in the right folder. Never append again after this fails.
        """
        mid = str(expected.get('Message-ID', ''))
        matches = []
        for uid in self.search(self.cfg['drafts'], 'UNDELETED', 'HEADER',
                               'Message-ID', imap_quote(mid)):
            saved = self.fetch(self.cfg['drafts'], uid)
            if saved.mid == mid: matches.append(saved)
        if not matches: raise Stop('brouillon_non_retrouve')
        if len(matches) != 1: raise Stop('plusieurs_brouillons_meme_identifiant')
        saved = matches[0]
        expected_key=draft_key(expected)
        if ('\\Draft' not in saved.flags or
                not expected_key or draft_key(saved.msg) != expected_key or
                saved.msg.get('In-Reply-To') != expected.get('In-Reply-To') or
                saved.subject != str(expected.get('Subject', '')) or
                addresses(saved.msg.get('From', '')) != addresses(expected.get('From', '')) or
                addresses(saved.msg.get('To', '')) != addresses(expected.get('To', '')) or
                addresses(saved.msg.get('Cc', '')) != addresses(expected.get('Cc', '')) or
                saved.text.replace('\r\n', '\n') != body_text(expected).replace('\r\n', '\n')):
            raise Stop('brouillon_contenu_non_conforme')
        return {'uid': saved.uid, 'uidvalidity': saved.uidvalidity,
                'folder': self.cfg['drafts'], 'verified_at': datetime.now(timezone.utc).isoformat()}

    def preflight(self, mail, draft_mid=None, allow_seen=False, manual=False):
        current = self.fetch(mail.mailbox, mail.uid, headers_only=True)
        if current.uidvalidity != mail.uidvalidity or current.mid != mail.mid:
            return 'message_source_change'
        reason = exclusion(current, self.cfg, allow_seen=allow_seen)
        if reason and not (manual and reason != 'marque_supprime'): return reason
        if self.existing_draft(mail, draft_mid): return 'brouillon_existant'
        if manual: return ''   # 5.6.28 : réponse demandée par l'avocat : ni filtre automatique, ni abstention liée au fil
        own = own_addresses(self.cfg)
        for m in self.thread(mail):
            if m.timestamp >= mail.timestamp:
                if m.sender in own: return 'reponse_envoyee_depuis'
                return 'message_plus_recent_dans_fil'
        # A manually composed reply may lack References / In-Reply-To.
        # A matching outgoing subject is sufficient to abstain, not to merge data.
        since = mail.timestamp.strftime('%d-%b-%Y')
        outgoing = self.search(self.cfg['sent'], 'UNDELETED', 'SINCE', since, 'TO', imap_quote(mail.sender))
        if len(outgoing)>60: raise Stop('historique_envois_a_verifier')
        for uid in outgoing:
            sent = self.fetch(self.cfg['sent'],uid,headers_only=True)
            if sent.sender in own and sent.timestamp>=mail.timestamp and subject_key(sent.subject)==subject_key(mail.subject):
                return 'reponse_envoyee_objet_identique'
        return ''

    def append_draft(self, message):
        # Mailbox mutations: this draft APPEND and, since 5.2.0, append_reminder (own INBOX only). No STORE, COPY, EXPUNGE,
        # SMTP, sendmail, or calendar/file mutation is exposed.
        from .connector_readiness5689 import garde_configuration
        garde_configuration(self.cfg)   # 5.6.89 : révocation relue dans la base avant ce dépôt, quel que soit le circuit
        from .collab56121 import controle_depot
        controle_depot(self.cfg, message)   # 5.6.121 (lot CO) : rien ne part au client sans le dernier niveau de validation (inactif sans circuit)
        from .traces5694 import etape
        etape('imap', 'append')
        status, _ = self.conn.append(imap_quote(modified_utf7(self.cfg['drafts'])),
                                     '(\\Draft)', imaplib.Time2Internaldate(datetime.now(timezone.utc)),
                                     message.as_bytes(policy=policy.SMTP))
        if status != 'OK': raise Stop('append_imap_incertain')

    def append_reminder(self, message):
        # 5.2.0 : rappel d'échéance déposé dans la boîte de réception du cabinet lui-même (non lu, sans envoi SMTP).
        # Expéditeur et destinataire doivent être l'adresse du cabinet : aucun message à destination d'un tiers ne peut être créé ici.
        own = self.cfg.get('from_address', '').strip().lower()
        if not own or str(message.get('From', '')).strip().lower() != own or str(message.get('To', '')).strip().lower() != own:
            raise Stop('rappel_destinataire_refuse')
        status, _ = self.conn.append('INBOX', '', imaplib.Time2Internaldate(datetime.now(timezone.utc)), message.as_bytes(policy=policy.SMTP))
        if status != 'OK': raise Stop('append_imap_incertain')


_MAILBOX_REELLE = Mailbox


def lot_possible(box):
    """5.6.100 (lot F) : la boîte sait-elle lister par lot (vraie ``Mailbox``, ``select``/``search``/``fetch`` non redéfinis) ? Les doubles
    d'essai historiques (fausses boîtes, sous-classes) gardent la lecture message par message."""
    cls = type(box)
    return isinstance(box, _MAILBOX_REELLE) and all(getattr(cls, n, None) is getattr(_MAILBOX_REELLE, n) for n in ('select', 'search', 'fetch'))


def make_draft(mail, cfg, body, key, cc=(), to=None, signature=None, attachments=None):
    """Brouillon de réponse. 5.6.102 (lot S) : ``signature`` = ``signature56102.effective(...)`` (signature de la messagerie, sinon de
    Paramètres) ; sans elle, ``cfg['signature']`` comme avant. Une signature mise en forme ajoute une partie HTML (``multipart/alternative``) ;
    ``attachments`` facultatif (``[(nom, octets, type)]``) : sans pièce, le message est inchangé."""
    if '\r' in cfg['from_name'] or '\n' in cfg['from_name']: raise Stop('identite_invalide')
    result = EmailMessage(policy=policy.SMTP)
    result['From'] = formataddr((cfg['from_name'], cfg['from_address']))
    from .sens5643 import check_recipients   # 5.6.43 (§ 21.2) : garde commune, recalculée au dépôt
    check_recipients(to or mail.sender, cc, cfg)
    result['To'] = to or mail.sender   # 5.6.28 : réponse à un message du cabinet adressée à ses destinataires
    if cc:
        if any(not re.fullmatch(r'[^\s@,;<>]+@[^\s@,;<>]+', a) for a in cc): raise Stop('copie_invalide')
        result['Cc'] = ', '.join(cc)
    result['Subject'] = mail.subject if re.match(r'(?i)^re\s*:', mail.subject) else 'Re: ' + mail.subject
    result['Date'] = format_datetime(datetime.now(timezone.utc))
    result['Message-ID'] = '<axiorhub-' + key + '@mail-agent.local>'
    result['In-Reply-To'] = mail.mid
    chain = list(dict.fromkeys(mail.refs + [mail.mid]))
    result['References'] = ' '.join(chain[-40:])
    # 5.6.70 : un projet contenant « [À COMPLÉTER » est marqué dans l'objet, quel que soit le chemin de dépôt ; 5.6.95 (D04) : aussi un bloc
    # de variantes non choisi ou la ligne « [À RELIRE » ; l'objet dit ce qui reste à faire.
    from .redaction5695 import reste_a_faire
    if reste_a_faire(body or ''):
        from .prudent5667 import mark_subject
        mark_subject(result, body or '')
    result['X-AxiorHub-Draft-Key'] = key
    from .signature56102 import de_configuration, poser
    poser(result, body, signature if signature is not None else de_configuration(cfg), attachments)   # une seule fois, jamais en double
    return result

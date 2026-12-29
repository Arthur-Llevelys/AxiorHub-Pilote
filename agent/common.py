"""Small bounded primitives. No application credentials are handed to the model."""
import base64
import hashlib
import ipaddress
import json
import os
from pathlib import Path, PurePosixPath
import re
import socket
import ssl
import sys
import threading
import unicodedata
import weakref
import urllib.error
import urllib.parse
import http.client
import urllib.request
import xml.etree.ElementTree as ET


class Stop(Exception):
    """Public error codes only: exception messages never contain server replies."""


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def fold(value):
    return ''.join(c for c in unicodedata.normalize('NFKD', value.lower())
                   if not unicodedata.combining(c))


def private_json(path, value):
    path = Path(path)
    # 5.6.15 : si le chemin est un lien symbolique (pont de configuration runtime de l'installation systemd),
    # l'écriture se fait dans sa cible, en conservant propriétaire et droits ; le lien lui-même n'est jamais remplacé.
    linked = path.is_symlink()
    target = path.resolve() if linked else path
    target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    # 5.6.122 : fichier temporaire propre à chaque écriture — deux écritures simultanées du même fichier ne se mélangent plus dans un « .tmp »
    # commun (JSON suivi de restes : « Extra data ») ; la dernière remplace la cible, entière.
    import secrets as _secrets
    tmp = target.with_name('%s.%d.%s.tmp' % (target.name, os.getpid(), _secrets.token_hex(4)))
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        if linked:
            try:
                st = target.stat()
                os.chmod(tmp, st.st_mode & 0o777)
                if getattr(os, 'geteuid', lambda: 1)() == 0:
                    os.chown(tmp, st.st_uid, st.st_gid)
            except OSError:
                pass
        _remplacer(tmp, target)
    except BaseException:
        try:
            tmp.unlink()
        except OSError:
            pass
        raise


def _remplacer(tmp, target, essais=40, pause=0.05):
    """5.6.117 : ``os.replace`` refusé par Windows (« Accès refusé ») tant qu'un autre fil ou processus lit la cible, par exemple pendant
    des créations de dossiers simultanées (B03) : nouvel essai pendant 2 s au plus, puis l'erreur d'origine. Ailleurs, un seul essai."""
    import time
    for n in range(essais if os.name == 'nt' else 1):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if os.name != 'nt' or n == essais - 1:
                raise
            time.sleep(pause)


def read_secret(path):
    p = Path(path)
    from . import portable
    if not p.is_file() or portable.too_open(p.stat().st_mode, 0o027):
        raise Stop('secret_absent_ou_permissions_trop_larges')
    if portable.WINDOWS and os.name == 'nt':   # 5.6.123 : sous Windows, la vraie liste de contrôle d'accès (les bits POSIX n'y disent rien) ;
        # relue seulement sur un vrai Windows (un essai qui simule Windows ailleurs n'a pas d'API de sécurité Windows)
        from .diagnostic5634 import file_permission
        if file_permission(p, True, 'windows').get('status') == 'error':   # DACL nulle, vide ou ouverte à un groupe large
            raise Stop('secret_absent_ou_permissions_trop_larges')
    if p.stat().st_size>16384:raise Stop('secret_invalide')
    value = p.read_text(encoding='utf-8').strip()
    from .vault567 import decrypt
    value = decrypt(p,value)
    if not value or len(value) > 4096 or '\n' in value or '\r' in value:
        raise Stop('secret_invalide')
    return value


def xml_bytes(raw):
    if len(raw) > 12_000_000 or b'\x00' in raw or re.search(br'<!\s*(DOCTYPE|ENTITY)', raw, re.I):
        raise Stop('xml_refuse')
    try:
        return ET.fromstring(raw)
    except ET.ParseError:
        raise Stop('xml_invalide') from None


def xml_office(root, source):
    """5.6.89 : réécriture d'une partie Word lue par ElementTree. Word nomme des préfixes en texte brut dans ``mc:Ignorable`` : un préfixe renommé ou une déclaration inutilisée
    retirée rend le fichier illisible dans Word, alors que les autres lecteurs l'ouvrent. Préfixes et déclarations de la source sont donc repris tels quels."""
    import io
    declared = {}
    for _event, (prefix, uri) in ET.iterparse(io.BytesIO(source), events=('start-ns',)):
        if prefix:
            declared.setdefault(prefix, uri)
            try:
                ET.register_namespace(prefix, uri)
            except ValueError:
                pass
    data = ET.tostring(root, encoding='utf-8', xml_declaration=True)
    missing = b''.join((' xmlns:%s="%s"' % item).encode() for item in declared.items() if ('xmlns:%s=' % item[0]).encode() not in data)
    if missing:
        at = data.index(b'>', data.index(b'?>') + 2)      # fin de la balise racine, juste après la déclaration XML
        at -= data[at - 1:at] == b'/'
        data = data[:at] + missing + data[at:]
    return data


def clean_path(path):
    # Configuration and DAV paths are decoded once. Reject ambiguous encodings.
    if '\\' in path or any(ord(c) < 32 for c in path):
        raise Stop('chemin_refuse')
    parts = path.strip('/').split('/')
    if any(p in ('.', '..') for p in parts) or re.search(r'%[0-9a-f]{2}', path, re.I):
        raise Stop('chemin_refuse')
    return '/' + '/'.join(p for p in parts if p)


def under(path, root):
    path, root = clean_path(path), clean_path(root)
    return path == root or path.startswith(root.rstrip('/') + '/')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_TRACKED = threading.local()
OPEN_TRANSACTIONS = {'count': 0, 'last': ''}


def set_request_mode(mode):
    """5.6.32 : « read » pour l'affichage d'une page (GET) — une écriture concurrente n'y fait attendre que 2 s au plus."""
    _TRACKED.mode = mode


def busy_timeout():
    """2 s pour afficher une page ; 25 s pour une action de l'avocat ou un appel de l'application Nextcloud (5.6.36 : 10 s ne suffisaient
    pas derrière un travail de fond et faisaient apparaître « Un instant… ») ; 10 s pour les services de fond."""
    mode = getattr(_TRACKED, 'mode', '')
    return 2 if mode == 'read' else (25 if mode == 'write' else 10)


def track_connection(owner):
    """5.6.32 : connexions SQLite du fil courant surveillées avant chaque appel réseau. ``owner`` est l'objet qui porte la connexion
    (attribut ``db``, par exemple le Desk) : une connexion sqlite3 n'accepte pas de référence faible, son propriétaire si ; ainsi
    rien n'est retenu en mémoire après la fin de la requête."""
    refs = getattr(_TRACKED, 'dbs', None)
    if refs is None:
        refs = _TRACKED.dbs = []
    refs[:] = [r for r in refs if r() is not None][-20:]
    try:
        refs.append(weakref.ref(owner))
    except TypeError:
        pass


def release_before_network(what=''):
    """Règle « hors transaction : appel réseau » appliquée partout : une écriture SQLite encore ouverte avant un appel au modèle, à un
    connecteur, à Nextcloud ou à la messagerie bloquerait l'interface et les autres services pendant toute la durée de l'appel.
    Elle est validée avant l'appel et signalée (origine) pour correction."""
    for ref in list(getattr(_TRACKED, 'dbs', []) or []):
        owner = ref()
        db = getattr(owner, 'db', None)
        if db is None:
            continue
        try:
            if db.in_transaction:
                import traceback
                frame = next((f for f in reversed(traceback.extract_stack()[:-2]) if 'common.py' not in f.filename), None)
                OPEN_TRANSACTIONS['count'] += 1
                OPEN_TRANSACTIONS['last'] = '%s:%s (%s)' % (Path(frame.filename).name, frame.lineno, what) if frame else what
                stream = sys.stderr or sys.__stderr__
                if stream is not None:
                    print('AxiorHub : transaction SQLite validée avant un appel réseau — ' + OPEN_TRANSACTIONS['last'], file=stream, flush=True)
                db.commit()
        except Exception:   # noqa: BLE001 — une connexion fermée n'empêche pas l'appel
            continue


class _TrackedHTTPConnection(http.client.HTTPConnection):
    """5.6.43 (§ 16.3) : la connexion d'un appel au modèle est déclarée au contrôleur d'arrêt, qui peut la fermer."""
    def connect(self):
        super().connect()
        from .arret5643 import register_connection
        register_connection(self)


class _TrackedHTTPSConnection(http.client.HTTPSConnection):
    def connect(self):
        super().connect()
        from .arret5643 import register_connection
        register_connection(self)


class _TrackedHTTPHandler(urllib.request.HTTPHandler):
    def http_open(self, req):
        return self.do_open(_TrackedHTTPConnection, req)


class _TrackedHTTPSHandler(urllib.request.HTTPSHandler):
    def https_open(self, req):
        return self.do_open(_TrackedHTTPSConnection, req, context=self._context)


EGRESS_GUARD = None   # 5.6.89 : posé par passerelle5689.installer dans les processus de service
TRANSPORT_SUIVI = None   # 5.6.118 (lot I, I2) : posé avec la garde ; transport externe d'une mission inscrit au journal des échanges


def _error_body(error):
    """Début du corps d'une réponse en erreur ; une lecture impossible ne change pas l'erreur remontée."""
    try:
        return error.read(8192)
    except OSError:
        return b''


_TLS = {'contexte': None}
_TLS_VERROU = threading.Lock()


def _contexte_tls():
    """5.6.118 (L3) : contexte TLS par défaut (autorités du système, vérification du nom et du certificat) créé une fois par processus
    et partagé (un ``SSLContext`` sert plusieurs connexions et fils à la fois). Le créer coûtait 35 à 40 ms sous Windows (lecture du
    magasin de certificats) à CHAQUE client HTTP, même pour une adresse en clair (sonde d'Ollama de l'en-tête d'Aujourd'hui)."""
    contexte = _TLS['contexte']
    if contexte is None:
        with _TLS_VERROU:
            contexte = _TLS['contexte']
            if contexte is None:
                contexte = _TLS['contexte'] = ssl.create_default_context()
    return contexte


class HTTP:
    def __init__(self, base, username=None, password=None, local_only=False, timeout=45, local_hosts=()):
        p = urllib.parse.urlsplit(base)
        self.local_only = bool(local_only)
        if p.username or p.password or p.query or p.fragment or p.scheme not in ('https', 'http'):
            raise Stop('url_invalide')
        try:
            address = ipaddress.ip_address(p.hostname)
            loopback = address.is_loopback
            # 5.6.21 : réseau du cabinet (10/8, 172.16/12, 192.168/16, fc00::/7, lien local) admis pour les services locaux ;
            # une adresse publique reste refusée : le texte des dossiers ne sort pas du cabinet sans décision explicite.
            private = address.is_private and not address.is_loopback
        except ValueError:
            loopback = p.hostname in ('localhost','host.docker.internal')
            private = bool(p.hostname) and p.hostname.endswith('.local')
        approved = p.hostname in set(local_hosts) if local_only else False
        if local_only and not (loopback or approved or private):
            raise Stop('ollama_doit_etre_local')
        if p.scheme != 'https' and not (loopback or approved or (local_only and private)):
            raise Stop('https_obligatoire')
        self.base, self.origin = base.rstrip('/'), (p.scheme, p.netloc)
        self.timeout = timeout
        # 5.6.32 : identité explicite ; l'en-tête par défaut « Python-urllib » est refusé (403) par certains services derrière
        # Cloudflare (JusticeLibre). Aucune donnée du cabinet n'y figure.
        from . import __version__
        self.headers = {'User-Agent': 'AxiorHub-Pilote/%s (+https://github.com/Arthur-Llevelys/AxiorHub-Pilote)' % __version__}
        self.last_headers = {}
        self.last_cookies = []   # 5.6.121 (lot PI) : en-têtes Set-Cookie de la dernière réponse, tous gardés (session de l’API de l’INPI)
        if username is not None:
            self.headers['Authorization'] = 'Basic ' + base64.b64encode(
                (username + ':' + password).encode()).decode()
        self.opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({}), NoRedirect(), _TrackedHTTPHandler(),
            _TrackedHTTPSHandler(context=_contexte_tls()))

    suivi134 = None   # 5.6.134 (J134-25) : reçoit les morceaux d'une réponse en flux (``ecriture134``)

    def _lignes(self, r, limit, ligne):
        """Flux d'événements lu ligne par ligne : le délai porte sur le silence, la durée totale reste bornée."""
        import time as _time
        lues, taille, fin = [], 0, _time.monotonic() + self.STREAM_MAX_SECONDS
        while True:
            morceau = r.readline(limit + 1)
            if not morceau:
                return b''.join(lues)
            taille += len(morceau)
            if taille > limit:
                raise Stop('reponse_trop_volumineuse')
            if _time.monotonic() > fin:
                raise Stop('delai_http_depasse')
            lues.append(morceau)
            ligne(morceau)

    def request(self, method, url, data=None, headers=None, limit=12_000_000, ligne=None):
        release_before_network(urllib.parse.urlsplit(url).netloc)   # 5.6.32 : aucun verrou SQLite tenu pendant l'appel
        p = urllib.parse.urlsplit(url)
        if (p.scheme, p.netloc) != self.origin or p.username or p.password or p.fragment:
            raise Stop('origine_http_refusee')
        suivi = TRANSPORT_SUIVI(self, method, url) if TRANSPORT_SUIVI is not None and EGRESS_GUARD is not None else None   # 5.6.118 (lot I, I2)
        if EGRESS_GUARD is not None:
            try:
                EGRESS_GUARD(self, method, url, data)
            except Stop as refus:
                if suivi is not None:
                    suivi.refuser(str(refus))      # refusé AVANT envoi : ce n'est pas un envoi
                raise
        req = urllib.request.Request(url, data=data, method=method,
                                     headers={**self.headers, **(headers or {})})
        try:
            if suivi is not None:
                suivi.commencer()
            with self.opener.open(req, timeout=self.timeout) as r:
                self.last_headers = {k: v for k, v in r.headers.items()}   # 5.6.14 : en-têtes de réponse (session MCP)
                self.last_cookies = list(r.headers.get_all('Set-Cookie') or []) if hasattr(r.headers, 'get_all') else []   # 5.6.121 (lot PI)
                raw = r.read(limit + 1) if ligne is None else self._lignes(r, limit, ligne)
                if len(raw) > limit:
                    raise Stop('reponse_trop_volumineuse')
                if suivi is not None:
                    suivi.confirmer()
                return raw
        except urllib.error.HTTPError as e:   # 5.6.34 (B15) : code public inchangé, détail structuré et anonymisé
            if suivi is not None:
                suivi.confirmer('http_%d' % e.code)   # le service a répondu : l'échange a eu lieu
            from .erreurs5634 import http_error
            raise http_error(e.code, method, url, _error_body(e), e.headers.get('Retry-After') if e.headers else None,
                             e.headers.get('Content-Type') if e.headers else None) from None   # 5.6.94 (F01) ; 5.6.124 (lot 7) : type du corps
        except TimeoutError:
            if suivi is not None:
                suivi.incertain('delai_http_depasse')   # parti, sans réponse : incertain, jamais un faux zéro
            raise Stop('delai_http_depasse') from None
        except urllib.error.URLError as error:
            if isinstance(error.reason,TimeoutError):
                if suivi is not None:
                    suivi.incertain('delai_http_depasse')
                raise Stop('delai_http_depasse') from None
            if suivi is not None:   # connexion jamais établie (nom inconnu, refus) : rien n'est parti ; sinon incertain
                (suivi.refuser if isinstance(error.reason, (ConnectionRefusedError, socket.gaierror)) else suivi.incertain)('connexion_http_indisponible')
            raise Stop('connexion_http_indisponible') from None
        except OSError:
            if suivi is not None:
                suivi.incertain('connexion_http_indisponible')
            raise Stop('connexion_http_indisponible') from None
        except Stop as error:
            if suivi is not None:
                suivi.issue(error, envoye=True)
            raise

    STREAM_MAX_SECONDS = 1800   # plafond d'une génération en flux (le délai ordinaire porte sur le silence entre deux morceaux)

    def _chat_stream(self, url, data):
        """5.6.47 : Ollama /api/chat en flux (lignes JSON). Le délai ``timeout`` s'applique à chaque attente de données ; la génération
        entière est bornée par ``STREAM_MAX_SECONDS``. Le résultat a la forme d'une réponse non fluide (message, done, compteurs)."""
        import time as _time
        release_before_network(urllib.parse.urlsplit(url).netloc)
        p = urllib.parse.urlsplit(url)
        if (p.scheme, p.netloc) != self.origin or p.username or p.password or p.fragment:
            raise Stop('origine_http_refusee')
        req = urllib.request.Request(url, data=json.dumps(data).encode(), method='POST',
                                     headers={**self.headers, 'Content-Type': 'application/json'})
        parts, thinking, calls, final, size = [], [], [], None, 0
        deadline = _time.monotonic() + max(float(self.timeout), float(self.STREAM_MAX_SECONDS))
        try:
            with self.opener.open(req, timeout=self.timeout) as r:
                self.last_headers = {k: v for k, v in r.headers.items()}
                while True:
                    line = r.readline(2_000_001)
                    if not line:
                        break
                    size += len(line)
                    if size > 8_000_000 or len(line) > 2_000_000:
                        raise Stop('reponse_trop_volumineuse')
                    if _time.monotonic() > deadline:
                        raise Stop('delai_http_depasse')
                    if not line.strip():
                        continue
                    try:
                        obj = json.loads(line)
                    except (ValueError, UnicodeError):
                        raise Stop('json_http_invalide') from None
                    if obj.get('error'):
                        raise Stop('generation_ia_incomplete')
                    message = obj.get('message') or {}
                    if message.get('content'):
                        parts.append(message['content'])
                        if self.suivi134 is not None:
                            self.suivi134(message['content'])
                    if message.get('thinking'):
                        thinking.append(message['thinking'])
                    if message.get('tool_calls'):
                        calls.extend(message['tool_calls'])
                    if obj.get('done') is True:
                        final = obj
                        break
        except urllib.error.HTTPError as e:
            from .erreurs5634 import http_error
            raise http_error(e.code, 'POST', url, _error_body(e), e.headers.get('Retry-After') if e.headers else None,
                             e.headers.get('Content-Type') if e.headers else None) from None   # 5.6.94 (F01) ; 5.6.124 (lot 7) : type du corps
        except TimeoutError:
            raise Stop('delai_http_depasse') from None
        except urllib.error.URLError as error:
            if isinstance(error.reason, TimeoutError):
                raise Stop('delai_http_depasse') from None
            raise Stop('connexion_http_indisponible') from None
        except OSError:
            raise Stop('connexion_http_indisponible') from None
        out = dict(final or {'done': False, 'done_reason': 'flux_interrompu'})
        out['message'] = {'role': 'assistant', 'content': ''.join(parts), **({'thinking': ''.join(thinking)} if thinking else {}),
                          **({'tool_calls': calls} if calls else {})}
        return out

    def json(self, method, path, data=None):
        if method == 'POST' and path.endswith('/api/chat') and isinstance(data, dict) and data.get('stream') is True:
            return self._chat_stream(self.base + path, data)   # 5.6.47 : génération locale en flux
        if method == 'POST' and self.suivi134 is not None and isinstance(data, dict) and data.get('stream') is True:
            from .ecriture134 import appeler
            return appeler(self, path, data)   # 5.6.134 : réponse affichée au fil de l'écriture
        raw = self.request(method, self.base + path,
                           None if data is None else json.dumps(data).encode(),
                           {'Content-Type': 'application/json'}, 2_000_000)
        try:
            return json.loads(raw)
        except (ValueError, UnicodeError):
            raise Stop('json_http_invalide') from None


def load_config(path):
    c = json.loads(Path(path).read_text(encoding='utf-8'))
    if c.get('mode') not in ('observe', 'drafts'):
        raise Stop('mode_invalide')
    mail = c.setdefault('mail', {})
    if mail.get('enabled', True) is False:
        # 5.6.31 (R00) : messagerie non choisie — ses contrôles stricts ne bloquent pas les autres fonctions ; valeurs neutres
        # pour le code qui lit encore ces clés. Une messagerie ACTIVÉE garde tous ses contrôles.
        for key, value in (('inbox', 'INBOX'), ('drafts', 'Drafts'), ('sent', 'Sent'), ('host', 'mail.example.com'), ('username', ''),
                           ('own_addresses', ['cabinet@example.com'])):
            mail.setdefault(key, value)
        if not mail.get('own_addresses'):
            mail['own_addresses'] = ['cabinet@example.com']
    else:
        if not mail.get('own_addresses'):
            raise Stop('adresses_du_cabinet_absentes')
        if not mail.get('sent') or not mail.get('drafts'):
            raise Stop('dossiers_imap_absents')
        if mail['drafts'] in (mail.get('inbox'), mail['sent']):
            raise Stop('dossiers_imap_confondus')
    if c['ollama']['model'].endswith('-cloud') or ':cloud' in c['ollama']['model']:
        raise Stop('modele_cloud_refuse')
    autonomy=c.get('autonomy',{})
    control_model=str(autonomy.get('control_model',''))
    if control_model.endswith('-cloud') or ':cloud' in control_model:
        raise Stop('modele_controle_cloud_refuse')
    routing=c.get('model_routing',{})
    try:
        for role in ('fast','complex','control'):
            name=str(routing.get(role+'_model',''))
            if name.endswith('-cloud') or ':cloud' in name:raise Stop('modele_cloud_refuse')
            temperature=float(routing.get(role+'_temperature',0))
            if temperature<0 or temperature>0.3:raise Stop('temperature_modele_invalide')
    except (TypeError,ValueError):raise Stop('temperature_modele_invalide') from None
    if autonomy:
        try:
            interval=int(autonomy.get('mail_monitor_interval_minutes',5))
            batch=int(autonomy.get('mail_batch_size',20))
            confidence=int(autonomy.get('automatic_matter_confidence_min',80))
        except (TypeError,ValueError):
            raise Stop('parametres_autonomie_invalides') from None
        if interval < 5 or interval > 1440 or batch < 1 or batch > 200 or confidence < 70 or confidence > 100:
            raise Stop('parametres_autonomie_invalides')
    if not c['nextcloud'].get('roots'):
        raise Stop('racines_nextcloud_absentes')
    for root in c['nextcloud']['roots']:
        if clean_path(root) == '/':
            raise Stop('racine_globale_refusee')
    for root in c['nextcloud'].get('matter_roots',[]):
        if clean_path(root)=='/' or not any(under(root,parent) for parent in c['nextcloud']['roots']):
            raise Stop('racine_dossiers_clients_hors_racines')
    if c.get('nextcloud_documents'):
        document_account=c['nextcloud_documents']
        if not document_account.get('roots') or any(clean_path(root)=='/' for root in document_account.get('roots',[])):
            raise Stop('racines_documents_nextcloud_invalides')
        if not all(document_account.get(key) for key in ('url','username','password_file')):
            raise Stop('compte_documents_nextcloud_incomplet')
    c['_path'] = str(Path(path).resolve())
    if str(mail.get('authentification') or '').strip().lower() == 'microsoft':   # 5.6.120 (lot S2) : coffre de la connexion Microsoft de la boîte (en mémoire, jamais écrit)
        mail['_state_dir'] = str(c.get('state_dir') or '')
    from .ai_gateway import load_config_settings
    load_config_settings(c)
    from .extensions364 import load_config_settings as load_extension_settings
    load_extension_settings(c)
    from .sens5643 import load_config_identites   # 5.6.89 : adresses propres confirmées ou retirées, par compte
    load_config_identites(c)
    from .cloud5688 import apply_selection   # 5.6.88 : choix central du stockage ; sans choix enregistré, rien ne change
    apply_selection(c)
    return c


def matter_display(matter):
    """Nom affiché d'un dossier : le nom exact du dossier Nextcloud (ex. « ALPHA - SAS EXEMPLE - CONSEIL - 20240101001 »).

    À défaut de chemin, « client — identifiant » comme avant la 5.2.0.
    """
    matter = matter or {}
    chemin = str(matter.get('path', '') or '').rstrip('/')
    folder = chemin.rsplit('/', 1)[-1]                       # 5.6.100 (§ 24) : sans PurePosixPath (appelée des milliers de fois par page)
    if folder in ('.', '..') or '//' in chemin or '/./' in chemin:
        folder = PurePosixPath(chemin).name                  # chemins non normalisés : calcul d'origine
    if folder:
        return folder
    return ' — '.join(x for x in (str(matter.get('client_name', '') or ''), str(matter.get('id', '') or '')) if x) or 'Dossier'


_REGISTRES_CONTROLES = set()   # 5.6.96 (U06) : empreintes des registres déjà contrôlés (contenu des fichiers et racines)


_REGISTRES_LUS = {}            # 5.6.100 (lot F, R08) : (registre, surcouche) -> (signature des fichiers, lignes contrôlées sérialisées)
_REGISTRE_RECENT_NS = 2_000_000_000   # fichier modifié il y a moins de 2 s : relu (horodatage trop proche pour distinguer deux écritures)


def _signature_fichier(chemin):
    try:
        st = os.stat(chemin)
    except FileNotFoundError:
        return None
    return (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)


def oublier_registre():
    """5.6.100 (lot F) : les prochaines lectures du registre relisent les fichiers (après une écriture du registre par ce processus)."""
    _REGISTRES_LUS.clear()


def load_matters(c, unfiltered=False):
    """Registre des dossiers. 5.6.50 : pendant une requête, les dossiers réservés à d'autres membres sont retirés (``unfiltered`` :
    registre complet, pour les contrôles qui doivent tout connaître, comme l'anonymisation).

    5.6.100 (lot F, R08) : le registre et sa surcouche ne sont relus que si l'un d'eux a changé (taille, date de modification, date de
    changement, numéro de fichier) ; sinon les lignes déjà contrôlées sont rendues sous forme de copies neuves (aucune ligne partagée entre
    deux appelants). Un fichier modifié depuis moins de 2 s est toujours relu. Le filtrage des dossiers réservés reste fait à chaque appel."""
    import marshal
    import time as _time
    cle = (str(c['matters_file']), str(Path(c['state_dir']) / 'registry-web.json'))
    signature = (_signature_fichier(cle[0]), _signature_fichier(cle[1]), json.dumps(c['nextcloud']['roots']))
    maintenant = _time.time_ns()
    sure = signature[0] is not None and all(s is None or maintenant - s[1] > _REGISTRE_RECENT_NS for s in signature[:2])
    garde = _REGISTRES_LUS.get(cle)
    if sure and garde is not None and garde[0] == signature:
        rows = marshal.loads(garde[1])
    else:
        rows = _lire_registre(c)
        if sure:
            try:
                if len(_REGISTRES_LUS) > 16:
                    _REGISTRES_LUS.clear()
                _REGISTRES_LUS[cle] = (signature, marshal.dumps(rows))
            except ValueError:   # valeur non sérialisable (jamais pour un JSON) : pas de mémoire, lecture à chaque appel
                _REGISTRES_LUS.pop(cle, None)
    if not unfiltered:
        from .membres5650 import viewer_hidden
        hidden = viewer_hidden()
        if hidden:
            rows = [r for r in rows if r['id'] not in hidden]
    return rows


def _lire_registre(c):
    """Lecture et contrôle complets du registre (fichier de l'administrateur et surcouche du navigateur), sans filtrage par compte."""
    texte = Path(c['matters_file']).read_text(encoding='utf-8')
    rows = json.loads(texte)
    if not isinstance(rows, list):
        raise Stop('registre_dossiers_invalide')
    # Browser-approved changes are separate from the administrator's original file.
    overlay = Path(c['state_dir']) / 'registry-web.json'
    texte_web = ''
    if overlay.exists():
        texte_web = overlay.read_text(encoding='utf-8')
        merged = {r['id']: r for r in rows}
        for row in json.loads(texte_web):
            merged[row['id']] = row
        rows = list(merged.values())
    # 5.6.96 (U06) : le contrôle complet (identifiants, racines, rôles) ne dépend que du contenu des deux fichiers et des racines ; un contenu
    # déjà contrôlé ne l'est pas de nouveau (Aujourd'hui lisait le registre une cinquantaine de fois par page). Les lignes sont toujours relues.
    empreinte = hashlib.sha256('\0'.join((texte, texte_web, json.dumps(c['nextcloud']['roots']))).encode('utf-8')).digest()
    if empreinte not in _REGISTRES_CONTROLES:
        ids = set()
        for r in rows:
            if not isinstance(r.get('id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,80}', r['id']) or r['id'] in ids:
                raise Stop('identifiant_dossier_invalide')
            ids.add(r['id'])
            if not any(under(r['path'], p) for p in c['nextcloud']['roots']):
                raise Stop('dossier_hors_racines')
            for person in r.get('correspondents', []):
                if person.get('role') not in VALID_ROLES:
                    raise Stop('role_correspondant_invalide')
        if len(_REGISTRES_CONTROLES) > 64:
            _REGISTRES_CONTROLES.clear()
        _REGISTRES_CONTROLES.add(empreinte)
    return rows


VALID_ROLES = ('client', 'confrere_adverse', 'tiers', 'prospect', 'juridiction', 'expert', 'administration', 'commissaire_justice',
               'autre_partie', 'personnel')


def matter_scope_conflicts(matters):
    """List registered matter paths that contain another registered matter."""
    conflicts=[]
    for parent in matters:
        descendants=[child for child in matters if child['id']!=parent['id'] and
                     under(child['path'],parent['path']) and
                     clean_path(child['path'])!=clean_path(parent['path'])]
        if descendants:
            conflicts.append({'parent':parent['id'],'parent_path':clean_path(parent['path']),
                              'children':[x['id'] for x in descendants],
                              'child_paths':[clean_path(x['path']) for x in descendants]})
    return conflicts


def indexable_matters(c):
    """Exclude broad parent scopes to prevent cross-matter document leakage."""
    matters=load_matters(c);blocked={x['parent'] for x in matter_scope_conflicts(matters)}
    return [m for m in matters if m['id'] not in blocked]

"""5.6.119 (lot A3) : lecture SANS NAVIGATEUR d'une page publique (idée tirée de l'étude d'OpenBrowser, réécrite).

Une étape « lire une page publique » d'un site dont le profil le permet (``profils_sites56118`` : ``lecture_http: true``) est lue par une
simple requête GET, sans ouvrir le navigateur supervisé : plus rapide, rien d'exécuté, aucune session ni cookie. ``lire(desk, url, mission,
acteur)`` contrôle, DANS CET ORDRE, avant tout octet envoyé :

1. politique de données du cabinet (``data_policy5689.exiger``, destination = origine de l'adresse, finalité ``recherche_publique`` : en
   mode local strict, refus et aucune tentative) ; l'origine est inscrite au registre des prestataires si elle n'y est pas (non admise) ;
2. origine admise par la barrière du navigateur : origine du cabinet inscrite par l'administrateur (``barriere_reseau56118``), origine d'un
   profil de site, ou site de la liste du cabinet ; jamais une adresse de ce poste ou du réseau local non inscrite ;
3. profil du site : ``lecture_http`` permis et navigateur non imposé, aucune étape de connexion indiquée par l'adresse ;
4. requête : GET seulement, sans cookie ni en-tête d'authentification, au plus 3 redirections et chacune vers une origine admise, réponse
   plafonnée à 2 Mo, types ``text/html``, ``application/xhtml+xml`` ou ``text/plain``, délai total de 15 s.

5.6.120 (lot AU, audit 5.6.119) :
- B119-01 : chaque redirection repasse, AVANT d'être suivie, par les contrôles 1 et 3 pour sa destination (une origine admise par le
  navigateur ne vaut pas accord de sortie). Un refus de la politique reste un refus (jamais une bascule vers le navigateur) : la destination
  refusée n'a reçu aucune requête. Un profil de destination qui ne permet pas la lecture sans navigateur rend la main au navigateur supervisé.
- B119-06 : le délai total borne aussi la RÉCEPTION (un serveur qui envoie de petits morceaux réguliers n'échappe plus au délai d'inactivité
  du socket) : une minuterie coupe la connexion à l'échéance, à chaque saut de redirection.

Le texte est extrait par le lecteur HTML déjà présent (``mailbox.PlainHTML``, celui du lecteur de courriels ``lecteur56106`` : scripts et
styles ignorés, texte masqué mis de côté). Chaque lecture est inscrite au journal des échanges (``echanges56118.ouvrir``, service
``lecture_http``) quand elle se fait pour une mission.

Résultat (jamais une erreur brute) :
- ``{'ok': True, 'adresse', 'titre', 'texte', 'octets', 'duree'}`` ;
- ``{'bascule': raison, 'message'}`` : le navigateur supervisé prend le relais (texte utile de moins de 200 caractères, page qui annonce un
  script obligatoire dans ``<noscript>``, page de connexion, profil qui impose le navigateur ou ne permet pas la lecture) ;
- ``{'refus': code, 'message'}`` : rien n'est lu (politique, origine non admise, redirection hors des origines admises, taille, type).
"""
import http.client
from html import unescape
import re
import socket
import ssl
import threading
import time
from urllib.parse import urljoin, urlsplit

from .common import Stop

MAX_OCTETS = 2 * 1024 * 1024
MAX_REDIRECTIONS = 3
DELAI = 15.0
TEXTE_MINIMUM = 200
TYPES = ('text/html', 'application/xhtml+xml', 'text/plain')
FINALITE = 'recherche_publique'      # finalité refusée en mode local strict (aucun repli, aucune tentative)
AGENT = 'AxiorHub-lecture'

MESSAGES = {
    # refus : rien n'est lu
    'adresse_invalide': 'Adresse illisible : rien n’a été lu.',
    'adresse_non_web': 'Seules les adresses http et https se lisent sans navigateur.',
    'origine_non_admise': 'Ce site n’est ni dans la liste du cabinet, ni dans un profil de site, ni inscrit par l’administrateur : rien n’a été lu.',
    'redirection_non_admise': 'La page redirige vers un site non admis : la redirection n’a pas été suivie.',
    'trop_de_redirections': 'Trop de redirections (plus de 3) : la lecture s’est arrêtée.',
    'page_trop_grande': 'Page trop volumineuse (plus de 2 Mo) : la lecture s’est arrêtée.',
    'type_non_lisible': 'Ce n’est pas une page de texte (HTML ou texte brut) : rien n’a été lu.',
    'reponse_en_erreur': 'Le site a répondu par une erreur : rien n’a été lu.',
    'site_injoignable': 'Site injoignable ou trop lent (15 s) : rien n’a été lu.',
    'mode_local_strict': 'Le cabinet travaille en mode « IA locale uniquement » : aucune page n’est lue sur Internet.',
    'politique_refusee': 'Cette destination est refusée par la politique de données du cabinet : aucune requête ne lui a été envoyée.',
    'profils_de_sites_illisibles': 'Les profils de sites sont illisibles : par prudence, rien n’a été lu.',
    # bascules : le navigateur supervisé prend le relais
    'texte_insuffisant': 'Page presque vide sans navigateur (moins de 200 caractères utiles) : le navigateur supervisé prend le relais.',
    'script_obligatoire': 'La page demande JavaScript pour s’afficher : le navigateur supervisé prend le relais.',
    'connexion_requise': 'La page demande une connexion : le navigateur supervisé prend le relais (vous vous connectez vous-même).',
    'profil_navigateur': 'Le profil de ce site impose le navigateur supervisé.',
    'profil_sans_lecture_http': 'Le profil de ce site ne permet pas la lecture sans navigateur : le navigateur supervisé prend le relais.',
    'profil_absent': 'Site sans profil : la lecture sans navigateur n’est pas prévue ; le navigateur supervisé prend le relais.',
}
BASCULES = ('connexion_requise', 'profil_navigateur', 'profil_sans_lecture_http', 'profil_absent', 'texte_insuffisant', 'script_obligatoire')
REFUS = ('adresse_invalide', 'adresse_non_web', 'origine_non_admise', 'redirection_non_admise', 'trop_de_redirections', 'page_trop_grande',
         'type_non_lisible', 'reponse_en_erreur', 'site_injoignable', 'mode_local_strict', 'politique_refusee', 'profils_de_sites_illisibles')
_NOSCRIPT = re.compile(r'<noscript\b[^>]*>(.*?)</noscript\s*>', re.IGNORECASE | re.DOTALL)
_SCRIPT_ANNONCE = re.compile(r'javascript|\bjs\b|activ\w* (?:les )?scripts?|enable scripts?', re.IGNORECASE)
_MOT_DE_PASSE = re.compile(r'<input\b[^>]*\btype\s*=\s*["\']?password', re.IGNORECASE)
_TITRE = re.compile(r'<title\b[^>]*>(.*?)</title\s*>', re.IGNORECASE | re.DOTALL)
_BALISE = re.compile(r'<[^>]+>')


def message(code):
    return MESSAGES.get(str(code or '').split(':')[0], 'Lecture impossible : rien n’a été lu.')


def _refus(code):
    return {'refus': code, 'message': message(code)}


def _bascule(code):
    return {'bascule': code, 'message': message(code)}


# ================================================================================================ origine admise
def _origine(url):
    from .barriere_reseau56118 import origine, origine_texte
    o = origine(url)
    return origine_texte(o) if o else ''


def origine_admise(desk, url):
    """Origine admise par la barrière : origine du cabinet inscrite, origine d'un profil de site (banc d'essai compris), ou site de la
    liste du cabinet (public seulement). Le réseau local et ce poste ne sont admis qu'inscrits par l'administrateur."""
    from . import barriere_reseau56118 as BR, nav5673 as nav
    from . import profils_sites56118 as PS
    o = BR.origine(url)
    if o is None:
        return False
    if BR.origine_inscrite(url, BR.origines_cabinet(desk)):
        return True
    if PS.profil_pour(url, desk) is not None and (nav.host_kind(o[1]) == 'public' or BR.origine_texte(o) in PS.essais()):
        return True
    if nav.host_kind(o[1]) != 'public' or nav.navigation_refusal(url):
        return False
    from .navigateur5673 import sites
    return nav.site_allowed(url, sites(desk))


def choisir_voie(desk, url):
    """« lecture_http » si le profil du site permet la lecture sans navigateur (et ne l'impose pas), sinon « navigateur ». Jamais pour
    une page de connexion (indice d'étape de connexion du profil dans l'adresse)."""
    return 'lecture_http' if _raison_profil(desk, url) is None else 'navigateur'


def _raison_profil(desk, url):
    from . import profils_sites56118 as PS
    p = PS.profil_pour(url, desk)
    if p is None:
        return 'profil_absent'
    if p.navigateur:
        return 'profil_navigateur'
    if not p.lecture_http:
        return 'profil_sans_lecture_http'
    if PS.etapes_connexion(p, url, ''):
        return 'connexion_requise'
    return None


# ================================================================================================ politique et registre
def _inscrire(desk, ident, hote, acteur):
    """Origine inscrite au registre des prestataires si elle n'y est pas (non admise : jamais un accès élargi ici)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connu = db.execute('SELECT 1 FROM prestataires5689 WHERE id=?', (ident,)).fetchone()
        finally:
            db.close()
        if not connu:
            enregistrer_prestataire(desk, {'id': ident, 'nom': hote, 'hote': hote, 'nature': 'site_public', 'public': True, 'admis': False,
                                           'finalites': [FINALITE], 'categories': ['adresse_page']}, acteur or 'cabinet')
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def _politique(desk, url, mission, acteur, inscrire=True):
    from .data_policy5689 import exiger
    ident = _origine(url)
    hote = urlsplit(url).hostname or ''
    if inscrire:
        _inscrire(desk, ident, hote, acteur)
    try:
        exiger(desk.c, 'recherche_web', ident, finalite=FINALITE, local=False, acteur=acteur or '', mission=str(mission or ''))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return 'mode_local_strict' if code == 'mode_local_strict' else 'politique_refusee'
    return None


# ================================================================================================ requête
def _connexion(url, reste):
    p = urlsplit(url)
    port = p.port
    if p.scheme == 'https':
        return http.client.HTTPSConnection(p.hostname, port or 443, timeout=max(0.01, reste), context=ssl.create_default_context())
    return http.client.HTTPConnection(p.hostname, port or 80, timeout=max(0.01, reste))


def _minuterie(c, reste):
    """B119-06 : coupe la connexion ``c`` quand le délai restant est écoulé (le délai du socket ne borne que l'inactivité). Rend
    ``(minuterie, signal, tenir)`` : ``tenir()`` garde le socket dès qu'il existe (HTTP/1.0 peut remettre ``c.sock`` à ``None`` pendant la
    lecture) ; le socket, le signal et la connexion sont liés à CE saut (une minuterie ne vise jamais le saut suivant)."""
    signal, tenu = threading.Event(), []

    def couper(c=c, signal=signal, tenu=tenu):
        signal.set()
        sock = tenu[0] if tenu else getattr(c, 'sock', None)      # pendant la connexion : le socket en cours d'ouverture
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass

    def tenir():
        if not tenu and getattr(c, 'sock', None) is not None:
            tenu.append(c.sock)
    m = threading.Timer(max(0.0, reste), couper)
    m.daemon = True
    m.start()
    return m, signal, tenir


def _redirection(desk, url, r, mission, acteur):
    """B119-01 : destination d'une redirection, contrôlée AVANT d'être suivie : origine admise, politique de données (un refus reste un
    refus), profil du site (lecture sans navigateur permise). Lève ``Stop(code)``."""
    cible = urljoin(url, r.getheader('Location') or '')
    try:
        admise = bool(cible) and origine_admise(desk, cible)
    except Exception:   # noqa: BLE001 — profils illisibles : rien n'est suivi (échec fermé)
        raise Stop('profils_de_sites_illisibles') from None
    if not admise:
        raise Stop('redirection_non_admise')
    refus = _politique(desk, cible, mission, acteur)        # une origine admise par le navigateur ne vaut pas accord de sortie
    if refus:
        raise Stop(refus)
    try:
        raison = _raison_profil(desk, cible)
    except Exception:   # noqa: BLE001
        raise Stop('profils_de_sites_illisibles') from None
    if raison:
        raise Stop(raison)
    return cible.split('#', 1)[0]


def _obtenir(desk, url, fin, mission='', acteur=''):
    """GET sans cookie ni authentification ; redirections vers des origines admises, autorisées par la politique et lisibles sans
    navigateur seulement. Rend (adresse finale, type, octets, en-tête) ou lève ``Stop(code)``. ``fin`` (horloge monotone) borne tout : la
    connexion, la réponse et la réception du corps, à chaque saut."""
    for _ in range(MAX_REDIRECTIONS + 1):
        reste = fin - time.monotonic()
        if reste <= 0:
            raise Stop('site_injoignable')
        p = urlsplit(url)
        chemin = (p.path or '/') + ('?' + p.query if p.query else '')
        from .passerelle5689 import presenter
        presenter('GET', url)   # 5.6.119 : point unique de la passerelle des sorties (journal des envois, sans contenu ; chaque saut de redirection)
        try:
            c = _connexion(url, reste)
        except ValueError:                                         # port illisible (redirection comprise) : jamais une erreur brute
            raise Stop('adresse_invalide') from None
        minuterie, expire, tenir = _minuterie(c, reste)
        try:
            c.putrequest('GET', chemin, skip_accept_encoding=True)
            c.putheader('User-Agent', AGENT)
            c.putheader('Accept', 'text/html,application/xhtml+xml,text/plain;q=0.9')
            c.putheader('Accept-Language', 'fr-FR,fr;q=0.9')
            c.endheaders()
            tenir()
            r = c.getresponse()
            if expire.is_set() or time.monotonic() >= fin:
                raise Stop('site_injoignable')
            if r.status in (301, 302, 303, 307, 308):
                url = _redirection(desk, url, r, mission, acteur)
                continue
            if r.status >= 400:
                raise Stop('connexion_requise' if r.status in (401, 403) else 'reponse_en_erreur')
            genre = (r.getheader('Content-Type') or '').split(';', 1)[0].strip().lower()
            if genre not in TYPES:
                raise Stop('type_non_lisible')
            annonce = r.getheader('Content-Length')
            if annonce and annonce.isdigit() and int(annonce) > MAX_OCTETS:
                raise Stop('page_trop_grande')
            octets = r.read(MAX_OCTETS + 1)
            if expire.is_set() or time.monotonic() >= fin:        # corps coupé à l'échéance : jamais un texte tronqué rendu comme lu
                raise Stop('site_injoignable')
            if len(octets) > MAX_OCTETS:
                raise Stop('page_trop_grande')
            return url, genre, octets, r.getheader('Content-Type') or ''
        except (OSError, http.client.HTTPException, ssl.SSLError, ValueError):
            raise Stop('site_injoignable') from None
        finally:
            minuterie.cancel()
            c.close()
    raise Stop('trop_de_redirections')


def _decoder(octets, entete):
    m = re.search(r'charset\s*=\s*["\']?([\w.-]+)', entete or '', re.IGNORECASE)
    if not m:
        m = re.search(rb'<meta[^>]+charset\s*=\s*["\']?([\w.-]+)', octets[:4096], re.IGNORECASE)
        nom = m.group(1).decode('ascii', 'replace') if m else 'utf-8'
    else:
        nom = m.group(1)
    try:
        return octets.decode(nom, 'replace')
    except LookupError:
        return octets.decode('utf-8', 'replace')


def extraire(html):
    """(titre, texte utile, texte de <noscript>) : lecteur HTML du dépôt (scripts et styles ignorés, texte masqué mis de côté)."""
    from .mailbox import PlainHTML
    noscript = ' '.join(_BALISE.sub(' ', unescape(x)) for x in _NOSCRIPT.findall(html))
    sans = _NOSCRIPT.sub(' ', html)
    m = _TITRE.search(sans)
    titre = re.sub(r'\s+', ' ', unescape(_BALISE.sub(' ', m.group(1)))).strip()[:200] if m else ''
    lecteur = PlainHTML()
    try:
        lecteur.feed(_TITRE.sub(' ', sans))
        lecteur.close()
    except Exception:   # noqa: BLE001 — HTML illisible : texte grossier
        return titre, re.sub(r'\s+', ' ', unescape(_BALISE.sub(' ', sans))).strip(), noscript
    texte = ''.join(lecteur.parts)
    texte = re.sub(r'[ \t\r\f\v]+', ' ', texte)
    texte = re.sub(r'\n\s*\n+', '\n\n', texte).strip()
    return titre, texte, re.sub(r'\s+', ' ', noscript).strip()


# ================================================================================================ lecture
def lire(desk, url, mission='', acteur=''):
    """Lecture sans navigateur d'une page publique : voir l'en-tête du module (contrôles, résultat). Jamais d'erreur brute."""
    debut = time.monotonic()
    url = str(url or '').strip().split('#', 1)[0]
    try:
        p = urlsplit(url)
        if not p.hostname:
            return _refus('adresse_invalide')
    except ValueError:
        return _refus('adresse_invalide')
    if p.scheme not in ('http', 'https'):
        return _refus('adresse_non_web')
    if p.username or p.password:
        return _refus('adresse_invalide')
    try:
        admise = origine_admise(desk, url)                      # calcul seul (rien n'est envoyé) : registre tenu pour les origines admises
        raison = _raison_profil(desk, url) if admise else None
    except Exception:   # noqa: BLE001 — profils illisibles : rien n'est lu (échec fermé)
        return _refus('profils_de_sites_illisibles')
    refus = _politique(desk, url, mission, acteur, admise)      # 1. politique de données (local strict : aucune tentative)
    if refus:
        return _refus(refus)
    if not admise:                                              # 2. origine admise par la barrière
        return _refus('origine_non_admise')
    if raison:
        return _bascule(raison)
    from . import nav5673 as nav
    echange = None
    try:
        from .echanges56118 import ouvrir
        echange = ouvrir(desk, 'lecture_http', 'lecture_http', hote_=p.hostname, categories=('adresse_page',), mission=str(mission or ''),
                         controle=False)
    except Exception:   # noqa: BLE001 — journal indisponible : il ne bloque pas seul (la politique a déjà décidé)
        echange = None
    try:
        if echange is not None:
            echange.commencer()
        finale, genre, octets, entete = _obtenir(desk, url, debut + DELAI, mission=mission, acteur=acteur)   # 4. requête bornée (redirections recontrôlées)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if echange is not None:                                  # réponse reçue (refusée ici) : confirmé avec le motif ; sinon incertain
            echange.issue(ex) if code == 'site_injoignable' else echange.confirmer(code)
        _auditer(desk, url, code, acteur)
        return _bascule(code) if code in BASCULES else _refus(code if code in REFUS else 'site_injoignable')
    if echange is not None:
        echange.confirmer()
    html = _decoder(octets, entete)
    if genre == 'text/plain':
        titre, texte, noscript = '', html.strip(), ''
    else:
        if _MOT_DE_PASSE.search(html):
            _auditer(desk, url, 'connexion_requise', acteur)
            return _bascule('connexion_requise')
        titre, texte, noscript = extraire(html)
        if noscript and _SCRIPT_ANNONCE.search(noscript) and len(texte) < 1000:
            _auditer(desk, url, 'script_obligatoire', acteur)
            return _bascule('script_obligatoire')
    if len(texte) < TEXTE_MINIMUM:
        _auditer(desk, url, 'texte_insuffisant', acteur)
        return _bascule('texte_insuffisant')
    _auditer(desk, url, 'lu', acteur)
    return {'ok': True, 'adresse': nav.history_url(finale), 'titre': titre, 'texte': texte[:200000], 'octets': len(octets),
            'duree': round(time.monotonic() - debut, 2)}


def _auditer(desk, url, issue, acteur):
    """Journal d'audit : site (sans paramètres) et issue seulement, jamais le contenu."""
    try:
        from . import nav5673 as nav
        desk.audit('lecture_http56119', {'site': nav.site_of(url), 'issue': str(issue)[:40], 'par': str(acteur or '')[:80]})
    except Exception:   # noqa: BLE001 — l'audit ne bloque jamais une lecture
        pass

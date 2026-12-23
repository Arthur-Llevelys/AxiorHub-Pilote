"""5.6.118 (lot C) : barrière réseau du navigateur supervisé — chaque requête est décidée AVANT de partir.

Constat de l'audit de la 5.6.117 (§ 1, limite de B10) : le contrôle de l'origine se faisait après le chargement de la page ; une requête
déjà partie (redirection, formulaire, script de la page, nouvel onglet) ne pouvait plus être rattrapée. Désormais :

- **Interception avant envoi** (Chrome DevTools Protocol, domaine ``Fetch``, étape « Request ») sur CHAQUE cible du navigateur piloté :
  onglets existants, nouveaux onglets et fenêtres surgissantes, cadres isolés (OOPIF), travailleurs et service workers. Les nouvelles cibles
  sont rattachées en pause (``Target.setAutoAttach`` avec ``waitForDebuggerOnStart``) : la barrière est posée AVANT leur première requête,
  puis elles sont relancées. Un seul motif (``*``, tous types de ressources) : documents, redirections (chaque étape est une nouvelle
  requête en pause), cadres, XHR / fetch, formulaires, balises ``ping`` ; c'est la décision qui distingue les cas.
- **Décision** (``decider``, fonction pure) d'après l'ORIGINE EXACTE (schéma, hôte, port) :
  refus des adresses avec identifiants, des fichiers locaux, des schémas non web, des adresses de ce poste et du réseau local non inscrites ;
  une **origine du cabinet** (ex. Invoice Ninja auto-hébergé) n'est permise que si l'administrateur l'a inscrite, origine par origine —
  jamais une ouverture générale du réseau local ; les **ressources** d'un site (sous-domaines, CDN) déclarées dans son profil se lisent
  mais ne reçoivent rien (un téléversement ou un envoi de formulaire vers une ressource est refusé).
- **Échec fermé** : une exception du contrôleur, une politique illisible ou une cible impossible à protéger bloque la requête (ou laisse la
  cible en pause, sans jamais la relancer sans barrière).
- **Document principal vers un site non autorisé** (pendant une mission) : la requête est ÉCHOUÉE aussitôt (rien ne part) et notée ; la
  séance pose ensuite la question « autoriser ce site ? » ; après l'accord, la navigation est rejouée (GET seulement : un envoi de formulaire
  n'est jamais renvoyé automatiquement). Voie retenue plutôt que la requête tenue en attente : une requête en pause pendant les minutes de la
  décision expire côté navigateur, bloque la page et ne garantit rien ; l'échec immédiat garantit qu'aucun octet n'est parti.
- **Main à l'avocat** (connexion, CAPTCHA, prise de main) : l'agent n'agit plus ; les requêtes de l'avocat (fournisseur d'identité,
  FranceConnect+…) suivent la politique de base (adresses interdites toujours refusées, sites publics permis). Hors mission (Ordalie,
  portails, navigateur resté ouvert) : même politique de base.
- **Téléchargements** : taille plafonnée PENDANT le flux (``Browser.downloadProgress`` : annulation dès que la taille annoncée ou reçue
  dépasse le plafond) ; type constaté par la signature du fichier (``type_constate``), comparé à l'extension.

- **Profils de sites (lot K1, ``profils_sites56118``)** : source PAR DÉFAUT des ressources d'un site (le réglage « Ressources des sites »
  ne fait qu'ajouter) ; une requête d'envoi qui correspond à une **opération interdite** d'un profil (paiement, soumission, envoi…) est
  ÉCHOUÉE avant de partir pendant une mission, même déclenchée par la page ; la main de l'avocat suit la politique de base.
- **Mode strict** (sous-ressource d'une origine non déclarée refusée) : par défaut sur la page d'un site dont le profil a ses ressources
  RELEVÉES sur le site réel (``ressources_relevees``) ; un site sans profil, ou dont le profil est encore à qualifier, garde la lecture
  permise des sous-ressources publiques (GET sans corps, jamais d'envoi). Réglage de l'administrateur : ``refuser`` (strict partout) ou
  ``autoriser`` (permissif partout, y compris sur un site profilé).

- **Mission confidentielle (5.6.119, recommandation R01 de l'audit)** : mission sur un dossier exclu des envois externes ou réservé à des
  comptes (``moteur56118.dossier_confidentiel``) : ``ressources_non_declarees=refuser`` s'applique quel que soit le réglage — cadres
  (y compris isolés : page inconnue, donc mode strict), nouveaux onglets et fenêtres surgissantes (document principal : question avant
  envoi), redirections (chaque étape est une requête décidée), et **prise en main** : quand la personne a la main, elle navigue où elle
  veut (connexion, FranceConnect+…), mais une page d'un site de la mission (ou une page inconnue) n'envoie rien vers une origine non
  déclarée et n'en charge rien.
- **Mode léger (5.6.119, lot A2)** : sur la page d'un site dont le profil le demande, les images, polices et vidéos sont refusées avant
  envoi pendant que l'agent agit (motif ``mode_leger``, compté à part, jamais une alerte) ; jamais pendant une connexion, une demande
  d'accord ou la main de la personne.

**Ce que la barrière ne promet pas** : une isolation réseau complète. Une adresse ouverte (GET) peut porter des données dans ses
paramètres ; la barrière décide de l'origine, pas du contenu d'une adresse.

Limites connues (dites, pas cachées) : le domaine ``Fetch`` ne voit pas les WebSockets, WebRTC, ni les résolutions DNS anticipées ; les
requêtes propres du navigateur (mises à jour, navigation sécurisée) ne passent pas par une cible ; hors mode strict, une sous-ressource
publique en lecture seule (GET sans corps) d'une origine non déclarée est permise ; la page d'un cadre isolé (OOPIF) n'est pas connue de la
barrière : ses sous-ressources suivent le réglage général, pas le mode strict du site profilé.
"""
from collections import deque
from dataclasses import dataclass
import os
import re
import threading
import time
from urllib.parse import urlsplit

from .common import Stop
from . import nav5673 as nav

CLE_ORIGINES = 'navigateur56118:origines_cabinet'      # origines exactes inscrites par l'administrateur (auto-hébergées)
CLE_RESSOURCES = 'navigateur56118:ressources'          # {site: [ressource, ...]} : profil des sites (lecture seule, aucun envoi)
CLE_REGLAGES = 'navigateur56118:barriere'              # {'ressources_non_declarees': 'autoriser' | 'refuser'}
MOTIFS_FETCH = [{'urlPattern': '*', 'requestStage': 'Request'}]
METHODES_LECTURE = ('GET', 'HEAD', 'OPTIONS')
SANS_RESEAU = ('about', 'data', 'blob')
PLAFOND_DEFAUT = 64 * 1024 * 1024
ESSAI_ORDALIE = 'AXIORHUB_ORDALIE_ESSAI_URL'          # banc d'essai seulement (page Ordalie simulée locale), jamais un réglage
ESSAI_SEANCE = 'AXIORHUB_SEANCE_ESSAI_URL'            # 5.6.130 (lot NS) : même règle, service d'IA juridique simulé

MESSAGES = {
    'adresse_invalide': 'Adresse illisible.',
    'adresse_non_web': 'Adresse non web (seuls http et https s’ouvrent).',
    'fichier_local': 'Fichier de ce poste : jamais ouvert par l’agent.',
    'adresse_avec_identifiants': 'Adresse qui contient un identifiant ou un mot de passe : refusée.',
    'adresse_interne_non_declaree': 'Adresse de ce poste ou du réseau local non inscrite par l’administrateur : refusée.',
    'site_non_autorise': 'Site absent de la liste du cabinet et de l’accord de la mission.',
    'ressource_sans_televersement': 'Ressource déclarée en lecture seule : elle ne reçoit ni fichier ni formulaire.',
    'envoi_vers_site_non_autorise': 'Envoi de données vers un site non autorisé : refusé.',
    'ressource_non_declaree': 'Ressource d’une origine non déclarée dans le profil du site (mode strict).',
    'controleur_en_erreur': 'Contrôle impossible : la requête est bloquée par prudence.',
    'cible_non_protegee': 'Nouvel onglet impossible à protéger : laissé en pause, jamais ouvert sans contrôle.',
    'operation_interdite_profil': 'Opération réservée à l’avocat d’après le profil du site (paiement, soumission, envoi…) : refusée avant envoi.',
    'mode_leger': 'Image, police ou vidéo non chargée (mode léger du profil du site).',
}
# 5.6.119 (R01) : phrase montrée avec la mission ; jamais la promesse d'une isolation complète
LIMITE_ISOLATION = ('La barrière réseau décide de chaque requête avant son envoi, d’après son origine ; elle n’isole pas complètement du '
                    'réseau : une adresse ouverte peut porter des données dans ses paramètres.')
GENRES_LEGERS = ('Image', 'Font', 'Media')


def message(motif):
    return MESSAGES.get(str(motif).split(':')[0], 'Requête refusée avant envoi.')


# ================================================================================================ origines
_PORTS = {'http': 80, 'https': 443, 'ws': 80, 'wss': 443}


def origine(url):
    """(schéma, hôte, port) d'une adresse web, ou None. Hôte en minuscules, sans crochets ; port explicite ou par défaut."""
    try:
        p = urlsplit(str(url or ''))
        scheme = p.scheme.lower()
        host = (p.hostname or '').strip('[]').rstrip('.').lower()
        port = p.port
    except ValueError:
        return None
    if scheme not in _PORTS or not host:
        return None
    return scheme, host, int(port or _PORTS[scheme])


def origine_texte(o):
    scheme, host, port = o
    return '%s://%s:%d' % (scheme, ('[%s]' % host) if ':' in host else host, port)


def normaliser_origine(texte):
    """Origine inscrite par l'administrateur : ``http(s)://hôte[:port]`` sans identifiants, chemin, paramètres ni ancre."""
    brut = str(texte or '').strip()
    try:
        p = urlsplit(brut)
    except ValueError:
        raise Stop('origine_invalide:' + brut[:60]) from None
    if p.scheme.lower() not in ('http', 'https') or not p.hostname or p.username or p.password or p.query or p.fragment or p.path not in ('', '/'):
        raise Stop('origine_invalide:' + brut[:60])
    o = origine(brut)
    if o is None:
        raise Stop('origine_invalide:' + brut[:60])
    return origine_texte(o)


def origine_inscrite(url, origines):
    o = origine(url)
    if o is None:
        return False
    t = origine_texte(o)
    return any(t == str(x) for x in origines or ())


def _couvre(url, entrees):
    """Ressource déclarée : origine exacte (``https://cdn.example.test``) ou domaine (couvre ses sous-domaines)."""
    o = origine(url)
    if o is None:
        return False
    t, host = origine_texte(o), o[1]
    for e in entrees or ():
        e = str(e or '').strip().lower()
        if not e:
            continue
        if '://' in e:
            try:
                if normaliser_origine(e) == t:
                    return True
            except Stop:
                continue
        elif host == e or host.endswith('.' + e):
            return True
    return False


# ================================================================================================ politique
@dataclass(frozen=True)
class Politique:
    """Ce qui est permis pour la requête en cours ; immuable (remplacée d'un bloc, lue sans verrou par le fil de la barrière)."""
    mission: bool = False                 # mission du navigateur supervisé (l'agent agit) ; sinon politique de base
    sites: tuple = ()                     # sites autorisés (liste du cabinet, accord « une fois » de la séance, accord de mission)
    ressources: tuple = ()                # ressources déclarées des sites autorisés (lecture seule)
    cabinet: tuple = ()                   # origines exactes du cabinet (administrateur), droits complets
    strict: bool = False                  # ressources non déclarées refusées
    etiquette: str = 'base'
    strict_origines: tuple = ()           # 5.6.118 (lot K1) : pages des sites profilés (ressources relevées) : mode strict
    interdits: tuple = ()                 # 5.6.118 (lot K1) : ((origine, méthode, motif de chemin, profil, opération), ...) refusés avant envoi
    leger: tuple = ()                     # 5.6.119 (lot A2) : origines des pages en mode léger (images, polices, vidéos refusées)
    confidentielle: bool = False          # 5.6.119 (R01) : mission confidentielle (ressources non déclarées toujours refusées)
    humaine: bool = False                 # 5.6.119 (R01) : la personne a la main pendant une mission confidentielle


@dataclass(frozen=True)
class Decision:
    action: str                           # 'continuer' | 'echouer'
    motif: str = ''
    categorie: str = ''                   # site | cabinet | ressource | inconnue | interdite | locale
    question: bool = False                # document principal vers un site non autorisé : la séance demande l'accord
    rejouable: bool = False               # GET sans corps : rejoué après l'accord


def _liste(valeur):
    return [str(x) for x in valeur if str(x).strip()] if isinstance(valeur, (list, tuple)) else []


def origines_cabinet(desk):
    """Origines inscrites par l'administrateur (``[]`` sans bureau : aucune)."""
    if desk is None:
        return []
    try:
        v = desk.settings(CLE_ORIGINES, [])
    except Exception:   # noqa: BLE001 — réglage illisible : rien d'inscrit (jamais une ouverture)
        return []
    out = []
    for x in v if isinstance(v, list) else []:
        texte = x.get('origine') if isinstance(x, dict) else x
        try:
            out.append(normaliser_origine(texte))
        except Stop:
            continue
    return out


def origines_essai():
    """Banc d'essai seulement : origines des pages simulées (Ordalie ; 5.6.130 : Haiku et Hector AI), bouclage seulement."""
    out = []
    for cle in (ESSAI_ORDALIE, ESSAI_SEANCE):
        essai = os.environ.get(cle, '').strip()
        o = origine(essai) if essai.startswith(('http://127.0.0.1:', 'http://localhost:')) else None
        if o:
            out.append(origine_texte(o))
    return out


def ressources_des_sites(desk, sites):
    """Ressources des sites autorisés : celles des PROFILS de sites (lot K1, source par défaut), puis celles ajoutées par le cabinet."""
    from . import profils_sites56118 as PS
    out = list(PS.ressources_pour(sites, desk))       # profils illisibles : exception, la politique de mission minimale est prise
    if desk is None:
        return out
    try:
        profils = desk.settings(CLE_RESSOURCES, {})
    except Exception:   # noqa: BLE001
        return out
    for site, entrees in (profils.items() if isinstance(profils, dict) else ()):
        if nav.site_allowed('https://%s/' % site, sites):
            out.extend(_liste(entrees))
    return list(dict.fromkeys(out))


def _reglage_ressources(desk):
    if desk is None:
        return ''
    try:
        r = desk.settings(CLE_REGLAGES, {})
    except Exception:   # noqa: BLE001 — réglage illisible : mode strict (échec fermé)
        return 'refuser'
    return str(r.get('ressources_non_declarees') or '') if isinstance(r, dict) else ''


def strict(desk):
    """Mode strict PARTOUT (réglage « refuser » de l'administrateur)."""
    return _reglage_ressources(desk) == 'refuser'


def strict_origines(desk):
    """5.6.118 (lot K1) : pages en mode strict par défaut : sites dont le profil a ses ressources relevées ; « autoriser » : aucune."""
    if _reglage_ressources(desk) == 'autoriser':
        return ()
    from . import profils_sites56118 as PS
    return PS.origines_strictes(desk)


def interdits_profils(desk):
    from . import profils_sites56118 as PS
    return PS.regles_requetes(desk)


def politique_base(desk=None):
    return Politique(mission=False, cabinet=tuple(origines_cabinet(desk) + origines_essai()), strict=False, etiquette='base')


def origines_legeres(desk):
    from . import profils_sites56118 as PS
    return PS.origines_legeres(desk)


def politique_mission(desk, sites, sites_seance=(), domaines_accord=(), confidentielle=False):
    """5.6.119 (R01) : ``confidentielle`` impose le mode strict (« ressources_non_declarees=refuser ») quel que soit le réglage."""
    tous = tuple(dict.fromkeys([str(x) for x in list(sites) + sorted(sites_seance) + list(domaines_accord) if str(x).strip()]))
    return Politique(mission=True, sites=tous, ressources=tuple(ressources_des_sites(desk, tous)),
                     cabinet=tuple(origines_cabinet(desk)), strict=bool(confidentielle) or strict(desk),
                     etiquette='mission_confidentielle' if confidentielle else 'mission',
                     strict_origines=tuple(strict_origines(desk)), interdits=tuple(interdits_profils(desk)),
                     leger=tuple(origines_legeres(desk)), confidentielle=bool(confidentielle))


def sans_leger(politique):
    """5.6.119 (lot A2) : mode léger suspendu (connexion, demande d'accord, récapitulatif avant soumission, main de la personne)."""
    from dataclasses import replace
    return replace(politique, leger=()) if isinstance(politique, Politique) and politique.leger else politique


def politique_main(politique):
    """5.6.119 (R01) : la personne a la main pendant une mission CONFIDENTIELLE : elle ouvre où elle veut, mais les pages des sites de
    la mission restent en mode strict (rien envoyé ni chargé d'une origine non déclarée). Mission ordinaire : politique de base."""
    from dataclasses import replace
    if not isinstance(politique, Politique) or not politique.confidentielle:
        return None
    return replace(politique, humaine=True, leger=(), etiquette='main_confidentielle')


# ================================================================================================ décision (pure)
def _envoi(requete):
    methode = str(requete.get('method') or 'GET').upper()
    return methode not in METHODES_LECTURE or bool(requete.get('hasPostData')) or bool(requete.get('postData')) or bool(requete.get('postDataEntries'))


def categorie(url, politique):
    """(catégorie, motif de refus) d'une adresse pour cette politique."""
    try:
        p = urlsplit(str(url or ''))
        scheme = p.scheme.lower()
        user, password = p.username, p.password
    except ValueError:
        return 'interdite', 'adresse_invalide'
    if scheme in SANS_RESEAU:
        return 'locale', ''
    if scheme == 'file':
        return 'interdite', 'fichier_local'
    if scheme not in _PORTS:
        return 'interdite', 'adresse_non_web'
    if user or password:
        return 'interdite', 'adresse_avec_identifiants'
    o = origine(url)
    if o is None:
        return 'interdite', 'adresse_invalide'
    if origine_texte(o) in politique.cabinet:
        return 'cabinet', ''
    if nav.host_kind(o[1]) != 'public':
        return 'interdite', 'adresse_interne_non_declaree'
    if not politique.mission:
        return 'site', ''
    if nav.site_allowed(url, politique.sites):
        return 'site', ''
    if _couvre(url, politique.ressources):
        return 'ressource', ''
    return 'inconnue', ''


def _interdite(url, methode, politique):
    """Requête d'envoi qui correspond à une opération interdite d'un profil de site (origine exacte, méthode, chemin)."""
    if not politique.interdits:
        return None
    o = origine(url)
    if o is None:
        return None
    t, chemin = origine_texte(o), urlsplit(url).path or '/'
    for orig, m, motif, profil, op in politique.interdits:
        if orig == t and m == methode and re.search(motif, chemin, re.IGNORECASE):
            return '%s:%s' % (profil, op)
    return None


def _page_de_mission(page, politique):
    """5.6.119 (R01) : page d'un site de la mission, ou page inconnue (cadre isolé) : tenue pour une page de la mission (prudence)."""
    return not page or nav.site_allowed(page, politique.sites) or _origine_page(page) in politique.cabinet


def _decider_main(url, cat, envoi, principal, page, politique):
    """5.6.119 (R01) : la personne a la main pendant une mission confidentielle."""
    if principal:                                         # elle ouvre où elle veut, envoie ce qu'elle tape (connexion…)
        return Decision('continuer', '', cat)
    if cat in ('site', 'cabinet') or (cat == 'ressource' and not envoi):
        return Decision('continuer', '', cat)
    if not _page_de_mission(page, politique):             # page d'un autre site (fournisseur d'identité…) : politique de base
        return Decision('continuer', '', cat)
    if envoi:
        return Decision('echouer', 'ressource_sans_televersement' if cat == 'ressource' else 'envoi_vers_site_non_autorise', cat)
    return Decision('echouer', 'ressource_non_declaree', cat)


def decider(requete, politique, principal=False, page='', genre=''):
    """Décision AVANT envoi. ``requete`` : objet ``request`` de ``Fetch.requestPaused`` (url, method, hasPostData…) ; ``principal`` :
    document principal d'un onglet ; ``page`` : adresse du document principal de l'onglet (mode strict d'un site profilé) ; ``genre`` :
    type de ressource (``Image``, ``Font``, ``Media`` : mode léger). Toute erreur ici est rattrapée par l'appelant en ÉCHEC (jamais en
    continuation)."""
    if not isinstance(politique, Politique):
        raise Stop('politique_illisible')
    url = str(requete.get('url') or '')
    if '#' in url:
        url = url.split('#', 1)[0]
    cat, motif = categorie(url, politique)
    if cat == 'interdite':
        return Decision('echouer', motif, cat)
    try:   # 5.6.126 (lot BK) : mode Bunker — le navigateur supervisé ne joint que ce poste et les serveurs du cabinet
        from .bunker56126 import _ETAT as _bk, _garde as _bunker126, admis as _admis126
        if _bunker126() and not _admis126(_bk['config'], url):
            return Decision('echouer', 'mode_bunker', cat)
    except ImportError:
        pass
    if cat == 'locale':
        return Decision('continuer', '', cat)
    envoi = _envoi(requete)
    if politique.mission and politique.humaine:
        return _decider_main(url, cat, envoi, principal, page, politique)
    if (not principal and not envoi and politique.leger and str(genre) in GENRES_LEGERS and page
            and _origine_page(page) in politique.leger):
        return Decision('echouer', 'mode_leger', cat)     # 5.6.119 (lot A2) : avant la décision du site (jamais une alerte)
    if envoi:
        if politique.mission and _interdite(url, str(requete.get('method') or 'GET').upper(), politique):
            return Decision('echouer', 'operation_interdite_profil', cat)   # lot K1 : paiement, soumission, envoi… jamais par l'agent
        if cat in ('site', 'cabinet'):
            return Decision('continuer', '', cat)
        if cat == 'ressource':
            return Decision('echouer', 'ressource_sans_televersement', cat)
        return Decision('echouer', 'envoi_vers_site_non_autorise', cat, question=principal, rejouable=False)
    if principal:
        if cat in ('site', 'cabinet'):
            return Decision('continuer', '', cat)
        return Decision('echouer', 'site_non_autorise', cat, question=True, rejouable=True)
    if cat in ('site', 'cabinet', 'ressource'):
        return Decision('continuer', '', cat)
    if politique.strict or (page and politique.strict_origines and _origine_page(page) in politique.strict_origines):
        return Decision('echouer', 'ressource_non_declaree', cat)
    return Decision('continuer', '', cat)


def _origine_page(page):
    o = origine(page)
    return origine_texte(o) if o else ''


# ================================================================================================ barrière (exécution)
class Barriere:
    """Pose la barrière sur un navigateur piloté (connexion ``cdp5673.CDP``). ``politique_fn()`` rend la politique du moment (mission,
    main humaine ou base) ; ``plafond_fn()`` le plafond de téléchargement en octets."""

    def __init__(self, cdp, politique_fn, plafond_fn=None):
        self.cdp = cdp
        self.politique_fn = politique_fn
        self.plafond_fn = plafond_fn or (lambda: PLAFOND_DEFAUT)
        self.verrou = threading.Lock()
        self.sessions = {}                # sessionId -> {'cible', 'type'}
        self.protegees = {}               # targetId -> sessionId de la barrière
        self.bloques = deque(maxlen=50)   # documents principaux refusés, à présenter par la séance
        self.refus = {}                   # motif -> nombre (journal sans adresse)
        self.decisions = 0
        self.telechargements = {}         # guid -> {'url', 'nom'}
        self.annules = {}                 # guid -> motif (annulé par la barrière pendant le flux)
        self.pages = {}                   # 5.6.118 (lot K1) : targetId -> adresse du document principal permis (mode strict du site profilé)
        self.legers = 0                   # 5.6.119 (lot A2) : ressources non chargées en mode léger (synthèse de la mission, jamais une alerte)
        self.installee = False

    # --------------------------------------------------------------------------------------- pose
    def installer(self, delai=10):
        """Branche les événements, rattache en pause toute nouvelle cible, protège les onglets déjà ouverts. Impossible : ``Stop``."""
        self.cdp.brancher(('Fetch.requestPaused', 'Target.attachedToTarget', 'Target.detachedFromTarget'), self.sur_evenement)
        self.cdp.brancher(('Browser.downloadWillBegin', 'Browser.downloadProgress'), self.sur_telechargement, garder=True)
        self.cdp.send('Target.setAutoAttach', {'autoAttach': True, 'waitForDebuggerOnStart': True, 'flatten': True}, timeout=delai)
        for t in self.cdp.send('Target.getTargets', timeout=delai).get('targetInfos', []):
            if t.get('type') == 'page' and t.get('targetId') not in self.protegees:
                sid = self.cdp.send('Target.attachToTarget', {'targetId': t['targetId'], 'flatten': True}, timeout=delai)['sessionId']
                self._proteger(sid, t, attendre=False)
        self.installee = True
        return self

    def _proteger(self, sid, info, attendre):
        cible, genre = str(info.get('targetId') or ''), str(info.get('type') or '')
        with self.verrou:
            self.sessions[sid] = {'cible': cible, 'type': genre}
            deja = cible in self.protegees
            if not deja:
                self.protegees[cible] = sid
        if not deja:
            self.cdp.send('Fetch.enable', {'patterns': MOTIFS_FETCH, 'handleAuthRequests': False}, session=sid, timeout=10)
            if genre in ('page', 'iframe'):   # cadres isolés et travailleurs de cette cible : rattachés en pause à leur tour
                self.cdp.send('Target.setAutoAttach', {'autoAttach': True, 'waitForDebuggerOnStart': True, 'flatten': True}, session=sid, timeout=10)
        if attendre:
            self.cdp.send('Runtime.runIfWaitingForDebugger', session=sid, timeout=10)

    # --------------------------------------------------------------------------------------- événements
    def sur_evenement(self, msg):
        methode, params = msg.get('method'), msg.get('params') or {}
        if methode == 'Fetch.requestPaused':
            self.sur_requete(params, msg.get('sessionId'))
        elif methode == 'Target.attachedToTarget':
            sid, info = params.get('sessionId'), params.get('targetInfo') or {}
            try:
                self._proteger(sid, info, attendre=bool(params.get('waitingForDebugger')))
            except Exception:   # noqa: BLE001 — échec fermé : la cible reste en pause, jamais relancée sans barrière
                with self.verrou:
                    if self.protegees.get(info.get('targetId')) == sid:
                        self.protegees.pop(info.get('targetId'), None)
                    self.refus['cible_non_protegee'] = self.refus.get('cible_non_protegee', 0) + 1
                    self.bloques.append({'url': str(info.get('url') or ''), 'motif': 'cible_non_protegee', 'cible': str(info.get('targetId') or ''),
                                         'question': False, 'rejouable': False, 'quand': time.time()})
        elif methode == 'Target.detachedFromTarget':
            sid = params.get('sessionId')
            with self.verrou:
                info = self.sessions.pop(sid, None)
                if info and self.protegees.get(info['cible']) == sid:
                    self.protegees.pop(info['cible'], None)

    def sur_requete(self, params, sid):
        """Une requête en pause : ``continueRequest`` ou ``failRequest``, jamais rien d'autre ; toute erreur → échec."""
        rid = params.get('requestId')
        requete = params.get('request') or {}
        try:
            info = self.sessions.get(sid)
            genre = str(params.get('resourceType') or '')
            # session inconnue : prudence, le document est tenu pour principal (question plutôt que lecture silencieuse)
            principal = genre == 'Document' and (info is None or (info['type'] == 'page' and params.get('frameId') == info['cible']))
            page = '' if principal or info is None else self.pages.get(info['cible'], '')
            d = decider(requete, self.politique_fn(), principal=principal, page=page, genre=genre)
            if principal and d.action == 'continuer' and info is not None:
                self.pages[info['cible']] = str(requete.get('url') or '')
        except Exception:   # noqa: BLE001 — échec fermé
            d, principal = Decision('echouer', 'controleur_en_erreur', 'interdite'), False
        self.decisions += 1
        try:
            if d.action == 'continuer':
                self.cdp.envoyer('Fetch.continueRequest', {'requestId': rid}, session=sid)
            else:
                self.cdp.envoyer('Fetch.failRequest', {'requestId': rid, 'errorReason': 'BlockedByClient'}, session=sid)
        except (Stop, OSError):
            pass                              # navigateur fermé : la requête ne part pas non plus
        if d.action != 'continuer':
            with self.verrou:
                if d.motif == 'mode_leger':
                    self.legers += 1
                elif principal:   # présenté par la séance (question ou refus expliqué)
                    self.bloques.append({'url': str(requete.get('url') or ''), 'motif': d.motif, 'cible': (self.sessions.get(sid) or {}).get('cible', ''),
                                         'question': d.question, 'rejouable': d.rejouable, 'quand': time.time()})
                else:           # sous-ressource : comptée par motif (aucune adresse gardée)
                    self.refus[d.motif] = self.refus.get(d.motif, 0) + 1
        return d

    def prendre_bloques(self):
        """Documents principaux refusés depuis le dernier appel (la séance les présente : question ou refus expliqué)."""
        with self.verrou:
            out = list(self.bloques)
            self.bloques.clear()
        return out

    def prendre_legers(self):
        """5.6.119 (lot A2) : ressources non chargées en mode léger depuis le dernier appel."""
        with self.verrou:
            n, self.legers = self.legers, 0
        return n

    def prendre_refus(self):
        with self.verrou:
            out, self.refus = dict(self.refus), {}
        return out

    # --------------------------------------------------------------------------------------- téléchargements
    def sur_telechargement(self, msg):
        methode, p = msg.get('method'), msg.get('params') or {}
        guid = str(p.get('guid') or '')
        if not guid:
            return
        if methode == 'Browser.downloadWillBegin':
            self.telechargements[guid] = {'url': nav.history_url(p.get('url') or ''), 'nom': str(p.get('suggestedFilename') or '')}
            return
        if p.get('state') != 'inProgress' or guid in self.annules:
            return
        try:
            plafond = int(self.plafond_fn())
        except Exception:   # noqa: BLE001 — plafond illisible : le défaut
            plafond = PLAFOND_DEFAUT
        if max(int(p.get('receivedBytes') or 0), int(p.get('totalBytes') or 0)) > plafond:
            self.annules[guid] = 'plafond:%d' % plafond
            try:
                self.cdp.envoyer('Browser.cancelDownload', {'guid': guid})
            except (Stop, OSError):
                pass


# ================================================================================================ type constaté
SIGNATURES = (
    (b'%PDF-', 'pdf', ('.pdf',)),
    (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', 'ole', ('.doc', '.xls', '.ppt', '.msg', '.dot', '.xlt')),
    (b'{\\rtf', 'rtf', ('.rtf', '.doc')),
    (b'\x89PNG\r\n\x1a\n', 'png', ('.png',)),
    (b'\xff\xd8\xff', 'jpeg', ('.jpg', '.jpeg')),
    (b'GIF87a', 'gif', ('.gif',)), (b'GIF89a', 'gif', ('.gif',)),
    (b'II*\x00', 'tiff', ('.tif', '.tiff')), (b'MM\x00*', 'tiff', ('.tif', '.tiff')),
    (b'MZ', 'executable', ()), (b'\x7fELF', 'executable', ()),
)
ZIP = {'word/': ('docx', ('.docx', '.docm', '.dotx')), 'xl/': ('xlsx', ('.xlsx', '.xlsm', '.xltx')), 'ppt/': ('pptx', ('.pptx', '.pptm'))}


def type_constate(octets):
    """(type, extensions compatibles) lus dans les premiers octets — jamais déduits du seul nom. ``executable`` n'a aucune extension sûre."""
    tete = bytes(octets[:16])
    for signature, genre, exts in SIGNATURES:
        if tete.startswith(signature):
            return genre, exts
    if tete.startswith(b'PK\x03\x04'):
        import io
        import zipfile
        try:
            z = zipfile.ZipFile(io.BytesIO(bytes(octets)))
            noms = z.namelist()
            if 'mimetype' in noms:
                mime = z.read('mimetype')[:100].decode('ascii', 'replace')
                if 'opendocument.text' in mime:
                    return 'odt', ('.odt',)
                if 'opendocument.spreadsheet' in mime:
                    return 'ods', ('.ods',)
        except (zipfile.BadZipFile, ValueError, OSError, KeyError):
            return 'zip', ('.zip',)
        for prefixe, (genre, exts) in ZIP.items():
            if any(n.startswith(prefixe) for n in noms):
                return genre, exts
        return 'zip', ('.zip',)
    debut = bytes(octets[:512]).lstrip(b'\xef\xbb\xbf \t\r\n')
    if debut[:1] == b'<':
        return 'html', ('.html', '.htm', '.xml', '.svg', '.xhtml')
    try:
        bytes(octets[:4096]).decode('utf-8')
        if b'\x00' not in bytes(octets[:4096]) and octets:
            return 'texte', ('.txt', '.csv', '.json', '.xml', '.md', '.eml', '.log', '.ics', '.vcf')
    except UnicodeDecodeError:
        pass
    return 'inconnu', ()


def verifier_type(nom, octets):
    """{'type_constate', 'extension', 'type_divergent', 'executable'} : divergence signalée quand le type est connu et que l'extension
    du nom ne lui correspond pas (un exécutable est toujours signalé). Rien n'est ouvert, rien n'est renommé."""
    genre, exts = type_constate(octets)
    m = re.search(r'(\.[A-Za-z0-9]{1,8})$', str(nom or ''))
    ext = m.group(1).lower() if m else ''
    divergent = genre == 'executable' or bool(ext and genre not in ('inconnu',) and exts and ext not in exts)
    return {'type_constate': genre, 'extension': ext, 'type_divergent': divergent, 'executable': genre == 'executable'}


# ================================================================================================ réglages (cabinet)
def enregistrer_origines(desk, owner, role, brut):
    """Origines du cabinet (auto-hébergées) : administrateur seulement ; une par ligne, origine exacte (schéma, hôte, port)."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    items = []
    for ligne in re.split(r'[\s,;]+', str(brut or '')):
        if ligne.strip():
            o = normaliser_origine(ligne)
            if o not in items:
                items.append(o)
    desk.setting(CLE_ORIGINES, [{'origine': o, 'par': str(owner)[:80]} for o in items[:50]])
    desk.audit('navigateur56118_origines', {'nombre': len(items), 'par': str(owner)[:80]})
    return {'ok': True, 'origines': items[:50], 'message': '%d origine(s) du cabinet inscrite(s).' % len(items[:50])}


def enregistrer_ressources(desk, owner, brut):
    """Ressources des sites (profil) : lignes « site : ressource, ressource » ; une ressource est un domaine public ou une origine
    https exacte ; jamais une adresse de ce poste ni du réseau local (celles-ci passent par les origines du cabinet)."""
    profils = {}
    for ligne in str(brut or '').splitlines():
        if not ligne.strip():
            continue
        site, sep, reste = ligne.partition(':')
        site = site.strip().casefold()
        site = site[4:] if site.startswith('www.') else site
        if not sep or not re.fullmatch(r'[a-z0-9.-]{3,253}', site) or nav.host_kind(site) != 'public':
            raise Stop('ressource_invalide:' + ligne[:60])
        entrees = []
        for r in re.split(r'[\s,;]+', reste.strip()):
            r = r.strip().casefold()
            if not r:
                continue
            if '://' in r:
                r = normaliser_origine(r)
                o = origine(r)
                if o is None or nav.host_kind(o[1]) != 'public':
                    raise Stop('ressource_invalide:' + r[:60])
            elif not re.fullmatch(r'[a-z0-9.-]{3,253}', r) or '.' not in r or nav.host_kind(r) != 'public':
                raise Stop('ressource_invalide:' + r[:60])
            if r not in entrees:
                entrees.append(r)
        profils[site] = entrees[:30]
    desk.setting(CLE_RESSOURCES, dict(list(profils.items())[:100]))
    desk.audit('navigateur56118_ressources', {'sites': len(profils), 'par': str(owner)[:80]})
    return {'ok': True, 'ressources': profils, 'message': 'Ressources de %d site(s) enregistrées.' % len(profils)}


def ressources_texte(desk):
    try:
        profils = desk.settings(CLE_RESSOURCES, {})
    except Exception:   # noqa: BLE001
        profils = {}
    return '\n'.join('%s : %s' % (s, ', '.join(_liste(v))) for s, v in (profils.items() if isinstance(profils, dict) else ()))

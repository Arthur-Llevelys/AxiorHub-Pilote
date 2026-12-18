#!/usr/bin/env python3
"""AxiorHub Pilote 5.6.120 (lot FO) — pont entre Fonoster et l'accueil téléphonique d'AxiorHub : NOYAU du contrat d'événements.

Contrat (``docs/FONOSTER.md`` § 6, ``agent/fonoster56119.py``) : pour chaque appel, le pont envoie à AxiorHub, en ``POST`` JSON sur
``/reception56119/fonoster`` à l'adresse LOCALE d'AxiorHub, des événements signés (``X-AxiorHub-Horodatage``, ``X-AxiorHub-Signature:
v1=<HMAC-SHA256(jeton, "<horodatage>.<corps>")>``) ; AxiorHub répond par des consignes (``dire``, ``ecouter``, ``raccrocher``), signées de la
même façon, que le pont VÉRIFIE avant d'agir. Bibliothèque standard seulement ; aucun code de Fonoster.

Ce fichier contient :
- ``signer`` / ``verifier`` : la signature, dans les deux sens ;
- ``ClientAxiorHub`` : un événement envoyé, la réponse vérifiée (JSON des consignes, ou audio WAV d'une phrase préparée) ;
- ``Appel`` : le déroulé d'un appel sur une ``Session`` abstraite (``dire_texte``, ``jouer_audio``, ``ecouter``, ``raccrocher``) ;
- ``main`` : le service systemd (``axiorhub-fonoster-pont.service``).

Ce qui n'est PAS livré (5.6.120) : l'**adaptateur** entre la session vocale de Fonoster (0.68 : session WebSocket signée par AppBridge,
kit ``@fonoster/voice``) et cette ``Session``. Sans lui, le service s'arrête avec le code 78 (configuration incomplète) et un message
clair. Il sera écrit et qualifié avec la ligne SIP réelle du cabinet.

Capacités (``CAPACITES``) : le contrat 1 ne connaît que les consignes (mode ``consignes``). Le pont annonce ses capacités dans chaque
événement (champ ``capacites``) ; deux usages d'un lot suivant y trouveront leur place sans changer ce noyau : un flux audio temps réel
(``flux_audio`` : audio entrant et sortant entre le pont et AxiorHub, reconnaissance et voix locales) et des messages laissés par
l'appelant après annonce (``messages``). Ils sont DÉSACTIVÉS ici : aucune consigne de ce type n'est exécutée (``ACTIONS``), et AxiorHub
refuse aujourd'hui tout événement d'enregistrement.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.request

VERSION_CONTRAT = 1
CHEMIN = '/reception56119/fonoster'
FENETRE = 300
MAX_TOURS = 24                     # consignes par appel au plus (deux questions, touche 0, repli) : garde-fou contre une boucle
MAX_REPONSE = 2_000_000
CAPACITES = {'consignes': True, 'flux_audio': False, 'messages': False}
JETON = re.compile(r'^[0-9a-f]{64}$')
CODE_CONFIGURATION = 78


class Refus(Exception):
    pass


def signer(jeton, horodatage, corps):
    if isinstance(corps, str):
        corps = corps.encode('utf-8')
    return 'v1=' + hmac.new(jeton.encode('utf-8'), str(horodatage).encode('ascii') + b'.' + corps, hashlib.sha256).hexdigest()


def verifier(jeton, entetes, corps, maintenant=None):
    """Réponse d'AxiorHub : horodatage récent et signature exacte ; sinon ``Refus`` (le pont n'agit jamais sur une réponse non signée)."""
    entetes = {str(k).lower(): str(v) for k, v in dict(entetes or {}).items()}
    horodatage = entetes.get('x-axiorhub-horodatage', '')
    if not re.fullmatch(r'[0-9]{9,11}', horodatage):
        raise Refus('reponse_non_signee')
    if abs((time.time() if maintenant is None else maintenant) - int(horodatage)) > FENETRE:
        raise Refus('reponse_perimee')
    if not hmac.compare_digest(entetes.get('x-axiorhub-signature', ''), signer(jeton, horodatage, corps)):
        raise Refus('signature_reponse_invalide')


def capacites_actives():
    return sorted(k for k, v in CAPACITES.items() if v)


class ClientAxiorHub:
    """Envoie un événement signé à AxiorHub et rend la réponse vérifiée. ``ouvrir`` (injectable pour les essais) : (url, corps, entêtes)
    → (statut, entêtes, corps brut)."""

    def __init__(self, url, jeton, hote='', ouvrir=None, horloge=time.time):
        url = str(url or '').rstrip('/')
        if not re.fullmatch(r'http://(127\.0\.0\.1|localhost|\[::1\])(:\d{1,5})?(/[A-Za-z0-9._~/-]*)?', url):
            raise Refus('adresse_axiorhub_non_locale')
        if not JETON.fullmatch(str(jeton or '')):
            raise Refus('jeton_absent')
        self.url, self.jeton, self.hote, self.horloge = url, jeton, hote, horloge
        self._ouvrir = ouvrir or self._http

    @staticmethod
    def _http(url, corps, entetes):
        req = urllib.request.Request(url, data=corps, headers=entetes, method='POST')
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # jamais de mandataire : adresse locale seulement
        try:
            with opener.open(req, timeout=15) as r:
                return r.status, dict(r.headers), r.read(MAX_REPONSE)
        except urllib.error.HTTPError as ex:
            return ex.code, dict(ex.headers), ex.read(MAX_REPONSE)

    def evenement(self, genre, appel, de, **champs):
        data = {'version': VERSION_CONTRAT, 'type': genre, 'appel': appel, 'de': de, 'capacites': capacites_actives(), **champs}
        corps = json.dumps(data, ensure_ascii=False).encode('utf-8')
        horodatage = str(int(self.horloge()))
        entetes = {'Content-Type': 'application/json', 'X-AxiorHub-Horodatage': horodatage,
                   'X-AxiorHub-Signature': signer(self.jeton, horodatage, corps)}
        if self.hote:
            entetes['Host'] = self.hote
        statut, rentetes, brut = self._ouvrir(self.url + CHEMIN, corps, entetes)
        if statut != 200:
            try:
                code = json.loads(brut.decode('utf-8')).get('error') or 'refus'
            except (ValueError, AttributeError, UnicodeDecodeError):
                code = 'refus'
            raise Refus('axiorhub_%s' % code)
        verifier(self.jeton, rentetes, brut, self.horloge())
        genre_reponse = {str(k).lower(): v for k, v in rentetes.items()}.get('content-type', '')
        if genre_reponse.startswith('audio/wav'):
            return brut
        return json.loads(brut.decode('utf-8'))


class Session:
    """Ce que l'adaptateur de Fonoster doit fournir pour un appel (non livré en 5.6.120)."""

    def dire_texte(self, texte):                   # voix du service vocal configuré dans Fonoster (seulement si AxiorHub le demande)
        raise NotImplementedError

    def jouer_audio(self, wav):                    # audio WAV préparé par AxiorHub (voix locale)
        raise NotImplementedError

    def ecouter(self, source, chiffres, delai, duree_max, invite):
        """Écoute (touches, ou parole et touches) pendant que ``invite()`` lit la question ; rend ``{'chiffres': str, 'audio': bytes|None,
        'parole': str|None}`` (``audio`` : WAV 16 kHz mono pour la reconnaissance locale ; ``parole`` : texte du service de Fonoster)."""
        raise NotImplementedError

    def raccrocher(self):
        raise NotImplementedError

    def composer(self, numero):
        """5.6.124 (lot 1) : appel SORTANT vers l'avocat ; rend 'humain', 'messagerie' (répondeur détecté) ou 'echec' (pas de réponse)."""
        raise NotImplementedError


class Appel:
    """Déroulé d'un appel : événement ``appel``, consignes exécutées dans l'ordre, ``saisie`` après chaque écoute, ``fin`` à la fin."""

    def __init__(self, client, session, appel, de):
        self.client, self.session, self.appel, self.de = client, session, appel, de
        self.tours = 0
        self.raccroche = False
        self.champs = {}                                  # 5.6.124 (lot 1) : ``sens`` et ``ordre`` d'un appel sortant, joints à chaque événement

    def _evenement(self, genre, **champs):
        return self.client.evenement(genre, self.appel, self.de, **self.champs, **champs)

    def _dire(self, consigne, interruptible=False):
        if consigne.get('voix') == 'locale':
            wav = self._evenement('son', texte=consigne.get('texte', ''), son=consigne.get('son', ''))
            self.session.jouer_audio(wav)
        elif consigne.get('voix') == 'fonoster':
            self.session.dire_texte(consigne.get('texte', ''))
        else:
            raise Refus('voix_inconnue')

    def _ecouter(self, consigne):
        invite = consigne.get('invite') or {}
        fin = {'fin': consigne['fin']} if consigne.get('fin') == '#' else {}   # 5.6.124 (lot 1) : code personnel terminé par dièse
        entendu = self.session.ecouter(consigne.get('source'), int(consigne.get('chiffres') or 1), int(consigne.get('delai') or 6),
                                       int(consigne.get('duree_max') or 20), lambda: self._dire(invite) if invite else None, **fin) or {}
        chiffres, audio, parole = str(entendu.get('chiffres') or ''), entendu.get('audio'), entendu.get('parole')
        if not (chiffres or audio or parole):
            if self.champs.get('sens') == 'sortant':      # 5.6.124 (lot 1) : silence pendant un appel sortant : AxiorHub conclut (phrase neutre)
                return self._evenement('saisie', suite='', chiffres='')
            return None                                   # rien entendu : consignes suivantes (« Je n'ai rien entendu… »)
        largeur = max(1, min(8, int(consigne.get('chiffres') or 1))) if self.champs.get('sens') == 'sortant' else 1
        champs = {'suite': consigne.get('suite', ''), 'chiffres': chiffres[:largeur]}
        if audio and consigne.get('reconnaissance') == 'locale':
            champs['audio'] = base64.b64encode(audio).decode('ascii')
        elif parole and consigne.get('reconnaissance') == 'fonoster':
            champs['parole'] = str(parole)[:500]
        return self._evenement('saisie', **champs)

    def _raccrocher(self, _consigne):
        self.session.raccrocher()
        self.raccroche = True

    def executer(self, reponse):
        """Consignes d'une réponse ; rend la réponse suivante (après une écoute) ou None. Consigne inconnue : l'appel s'arrête poliment."""
        actions = (reponse or {}).get('actions') or []
        if (reponse or {}).get('enregistrement') is not False:
            raise Refus('reponse_inattendue')
        for consigne in actions:
            self.tours += 1
            if self.tours > MAX_TOURS:
                raise Refus('trop_de_consignes')
            faire = ACTIONS.get(consigne.get('action'))
            if faire is None:
                raise Refus('consigne_inconnue')
            suite = faire(self, consigne)
            if self.raccroche:
                return None
            if suite is not None:
                return suite
        return None

    def derouler(self, **premier):
        try:
            reponse = self._evenement('appel', **premier)
            while reponse is not None and not self.raccroche:
                reponse = self.executer(reponse)
        finally:
            if not self.raccroche:
                try:
                    self.session.raccrocher()
                except Exception:   # noqa: BLE001 — appel déjà terminé
                    pass
                self.raccroche = True
            try:
                self._evenement('fin')
            except Refus:
                pass


def appels_sortants(client):
    """5.6.124 (lot 1) : appels à passer vers l'avocat (mission bloquée, briefing), relevés auprès d'AxiorHub (réponse signée)."""
    reponse = client.evenement('sortants', '', '') or {}
    if reponse.get('enregistrement') is not False:
        raise Refus('reponse_inattendue')
    return [a for a in reponse.get('appels') or [] if isinstance(a, dict) and a.get('ordre') and a.get('numero')]


def passer(client, session, ordre):
    """Un appel sortant : composer, puis le même déroulé par consignes que les appels entrants (``sens: sortant``). Messagerie : AxiorHub
    ne fait dire qu'une phrase neutre."""
    issue = session.composer(ordre['numero'])
    appel = Appel(client, session, 'sortant-' + str(ordre['ordre'])[:40], '')
    appel.champs = {'sens': 'sortant', 'ordre': str(ordre['ordre'])}
    if issue == 'echec':
        try:
            appel._evenement('saisie', suite='', chiffres='')
        except Refus:
            pass
        return 'echec'
    appel.derouler(**({'messagerie': True} if issue == 'messagerie' else {}))
    return issue


# Table des consignes exécutées. Un lot suivant y ajoutera, derrière une capacité activée des deux côtés : « flux » (audio temps réel
# entre le pont et AxiorHub) et « message » (message de l'appelant après annonce). Aucune n'est présente ni exécutée ici.
ACTIONS = {'dire': Appel._dire, 'ecouter': Appel._ecouter, 'raccrocher': Appel._raccrocher}


def adaptateur():
    """Adaptateur Fonoster (``adaptateur_fonoster.py`` à côté de ce fichier) : non livré en 5.6.120."""
    chemin = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'adaptateur_fonoster.py')
    if not os.path.isfile(chemin):
        return None
    import importlib.util
    spec = importlib.util.spec_from_file_location('adaptateur_fonoster', chemin)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None, environ=None):
    argv = sys.argv[1:] if argv is None else argv
    environ = os.environ if environ is None else environ
    if '--service' not in argv:
        print('Pont AxiorHub ↔ Fonoster : lancé par systemd (axiorhub-fonoster-pont.service).')
        return 2
    try:
        client = ClientAxiorHub(environ.get('AXIORHUB_URL', 'http://127.0.0.1:8769'), environ.get('AXIORHUB_PONT_JETON', ''),
                                environ.get('AXIORHUB_HOTE', ''))
    except Refus as ex:
        print('Pont Fonoster : configuration incomplète (%s).' % ex, file=sys.stderr)
        return CODE_CONFIGURATION
    module = adaptateur()
    if module is None:
        print('Pont Fonoster : adaptateur de la session vocale de Fonoster non livré dans cette version ; rien n’est écouté.', file=sys.stderr)
        return CODE_CONFIGURATION
    return module.servir(client, Appel, int(environ.get('PONT_PORT') or 8771))


if __name__ == '__main__':
    sys.exit(main())

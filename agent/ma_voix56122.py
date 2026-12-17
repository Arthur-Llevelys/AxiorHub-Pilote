"""5.6.122 (lot « Ma voix ») : la voix de l'assistant remplacée par la voix de la personne elle-même, clonée par un serveur Chatterbox local.

Décision de l'avocat (14 décembre 2026) : Chatterbox en local (ni ElevenLabs, ni PolyTalk). La règle « aucun clonage de voix » de
``voice568`` est levée pour ce SEUL cas : la voix de la personne elle-même, enregistrée par elle dans l'application, pour son seul compte.

Garanties :
- accord affiché et case cochée obligatoire (``ACCORD``, ``ACCORD_VERSION``) : ma propre voix ; utilisée seulement par l'assistant de mon
  compte ; supprimable à tout moment ; jamais la voix d'une autre personne. Le serveur refuse un dépôt sans ``accord: true`` ;
- un seul extrait par compte, déposé par ce compte (le compte vient de la requête authentifiée, jamais du corps) ; l'écran n'offre que
  l'enregistrement au micro (aucun champ de fichier) et le serveur n'accepte que le format produit par la page (WAV PCM 16 bits mono à
  24 000 Hz), de 10 à 30 secondes, au niveau suffisant, sans saturation ni silence prolongé (``analyser``) ;
- l'extrait est gardé sur ce poste, dans le dossier d'état (``ma-voix56122/<empreinte du compte>.wav``, dossier 0700, fichier 0600) ; il
  n'est envoyé qu'au serveur Chatterbox du réglage ``speech568.ma_voix_url`` (adresse locale ou réseau du cabinet seulement :
  ``HTTP(..., local_only=True)``), sous un nom neutre (``nom_serveur`` : aucune donnée du compte) ;
- « Supprimer ma voix » efface l'extrait local, les lectures déjà produites avec cette voix (cache) et la voix du serveur
  (``DELETE /v1/voices/<nom>``) ; si le serveur ne répond pas, l'écran le dit et garde le nom à effacer jusqu'à la prochaine tentative ;
- journal d'audit sans contenu audio (durée, taille, niveau, état de l'envoi) ;
- lecture (``voice568.synthesize``) : si le compte a activé « Ma voix », la synthèse passe par Chatterbox avec la voix du compte ; si le
  serveur ne répond pas, l'assistant reprend sa voix habituelle, et la panne est annoncée une fois (``signaler_panne``).

Aucun logiciel n'est installé ni lancé par AxiorHub : l'avocat installe lui-même le serveur (``docs/MA-VOIX.md``).
API du serveur retenu (travisvn/chatterbox-tts-api) : ``POST /v1/voices`` (multipart : voice_file, voice_name, language),
``GET /v1/voices/<nom>``, ``DELETE /v1/voices/<nom>``, puis ``POST /v1/audio/speech`` avec ``voice: <nom>``.
"""
import array
import base64
import binascii
from datetime import datetime, timezone
import hashlib
import hmac
import io
import json
import math
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import threading
import time
import urllib.parse
import wave

from .common import Stop

ACCORD_VERSION = '2026-12-14'
ACCORD = ('Cet extrait est ma propre voix, enregistrée par moi-même dans AxiorHub.',
          'Ma voix clonée sera utilisée seulement par l’assistant de mon compte, pour me lire des textes.',
          'Je peux la supprimer à tout moment : l’extrait gardé sur ce poste et la voix du serveur Chatterbox sont alors effacés.',
          'Je n’enregistrerai jamais la voix d’une autre personne.')
ACCORD_CASE = 'J’ai lu ces conditions et je les accepte : il s’agit de ma propre voix.'
# Texte à lire (environ 25 secondes à un rythme posé) : phrases variées, données fictives
TEXTE_A_LIRE = ('Bonjour, je suis l’assistant du cabinet. Je lis à voix haute les notes, les courriers et les rendez-vous de la journée. '
                'Ce matin, nous préparons les conclusions du dossier DURAND contre MARTIN, puis nous appellerons le greffe pour confirmer '
                'la date de l’audience. Les pièces sont classées, la provision est réglée et le client attend notre appel avant midi. '
                'Je parle calmement, distinctement, avec des phrases courtes et naturelles.')
PHRASE_ESSAI = 'Bonjour, voici votre voix. Je lirai vos notes, vos courriers et votre agenda avec elle.'

DUREE_MIN, DUREE_MAX = 10.0, 30.0
MARGE = 0.75                       # secondes tolérées au-delà de 30 s (arrêt automatique de la page)
TAUX = 24000                       # seul format accepté : celui que produit la page (v56122-ma-voix.js)
MAX_WAV = int(TAUX * 2 * (DUREE_MAX + MARGE)) + 4096
MAX_CORPS = (MAX_WAV * 4) // 3 + 8192   # au-delà de 30 s, le dépôt est refusé dès sa taille
NIVEAU_MIN_DB = -38.0              # niveau moyen de la parole (dBFS) au-dessous duquel le clonage serait médiocre
ACTIVITE_MIN = 0.35                # part du temps où l'on parle
SATURATION_MAX = 0.005             # part d'échantillons écrêtés
SEUIL_PAROLE_DB = -45.0
URL_DEFAUT = 'http://127.0.0.1:4123'
LANGUES = ('fr', 'en', 'de', 'es')
MAX_TEXTE = 3000                   # plafond d'une requête du serveur Chatterbox (MAX_TOTAL_LENGTH par défaut)

ROUTE_ETAT = 'voix/ma-voix/etat'
ROUTE_EXTRAIT = 'voix/ma-voix/extrait'
ROUTE_SERVEUR = 'voix/ma-voix/serveur'
ROUTE_ENREGISTRER = 'voix/ma-voix/enregistrer'
ROUTE_ENVOYER = 'voix/ma-voix/envoyer'
ROUTE_ACTIVER = 'voix/ma-voix/activer'
ROUTE_TESTER = 'voix/ma-voix/tester'
ROUTE_SUPPRIMER = 'voix/ma-voix/supprimer'
LECTURE = (ROUTE_ETAT, ROUTE_EXTRAIT, ROUTE_SERVEUR)
ECRITURE = (ROUTE_ENREGISTRER, ROUTE_ENVOYER, ROUTE_ACTIVER, ROUTE_TESTER, ROUTE_SUPPRIMER)
ROUTES = LECTURE + ECRITURE
ROLES = ('administrateur', 'avocat', 'assistant')   # chacun pour son propre compte

MESSAGES = {
    'ma_voix_accord_requis': 'Cochez la case d’accord : seule votre propre voix peut être enregistrée.',
    'ma_voix_format_invalide': 'Enregistrement illisible : recommencez depuis cette page (le micro de l’application seulement).',
    'ma_voix_trop_courte': 'Enregistrement trop court : 10 secondes au moins. Lisez le texte en entier.',
    'ma_voix_trop_longue': 'Enregistrement trop long : 30 secondes au plus.',
    'ma_voix_trop_faible': 'Niveau trop faible : rapprochez-vous du micro ou parlez un peu plus fort, puis recommencez.',
    'ma_voix_saturee': 'Son saturé : éloignez-vous un peu du micro ou baissez son volume, puis recommencez.',
    'ma_voix_silence': 'On vous entend trop peu : lisez le texte d’un bout à l’autre, sans longue pause, puis recommencez.',
    'ma_voix_absente': 'Aucune voix enregistrée pour votre compte.',
    'ma_voix_non_envoyee': 'Votre voix n’est pas encore sur le serveur Chatterbox : envoyez-la d’abord.',
    'ma_voix_modifiee_recharger': 'Votre voix a été modifiée entre-temps : rechargez la page, rien n’a été enregistré.',
    'ma_voix_serveur_injoignable': 'Le serveur Chatterbox ne répond pas. Vérifiez qu’il est démarré (voir le guide d’installation).',
    'ma_voix_serveur_refuse': 'Le serveur Chatterbox a refusé la demande. Vérifiez sa version et le modèle multilingue.',
    'ma_voix_modele_non_charge': 'Le serveur Chatterbox répond, mais son modèle de voix n’est pas chargé : il refuse les voix en français. '
                                 'Ouvrez « Installer Chatterbox sur ce poste » : « Réparer » corrige la cause connue ; sinon patientez s’il démarre.',
    'ma_voix_serveur_non_local': 'Le serveur Chatterbox doit être sur ce poste ou sur le réseau du cabinet.',
    'ma_voix_audio_invalide': 'Le serveur Chatterbox a rendu un son illisible.',
    'ma_voix_texte_trop_long': 'Texte trop long pour une seule lecture avec votre voix.',
}
STATUTS = {'ma_voix_absente': '404 Not Found', 'ma_voix_modifiee_recharger': '409 Conflict', 'ma_voix_serveur_injoignable': '503 Service Unavailable',
           'ma_voix_serveur_refuse': '502 Bad Gateway', 'ma_voix_modele_non_charge': '502 Bad Gateway', 'ma_voix_audio_invalide': '502 Bad Gateway'}

_DISPO = {}            # (url, nom) -> (instant, prête, cause) : vérification courte, gardée 30 s
_DISPO_LOCK = threading.Lock()
DISPO_DUREE = 30.0


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _empreinte_compte(owner):
    return hashlib.sha256(('ma-voix56122\0' + str(owner)).encode('utf-8')).hexdigest()[:32]


def nom_serveur(desk, owner):
    """Nom neutre de la voix sur le serveur Chatterbox : aucune donnée du compte, propre à cette installation (deux cabinets qui partagent
    un serveur n'ont jamais le même nom)."""
    graine = str(Path(desk.c['state_dir']).resolve()) + '\0' + str(owner)
    return 'axiorhub-' + hashlib.sha256(graine.encode('utf-8')).hexdigest()[:20]


def _dossier(desk):
    racine = Path(desk.c['state_dir']) / 'ma-voix56122'
    racine.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(racine, 0o700)
    return racine


def _fichier(desk, owner):
    """Chemin de l'extrait du compte (le dossier n'est créé qu'à l'écriture)."""
    return Path(desk.c['state_dir']) / 'ma-voix56122' / (_empreinte_compte(owner) + '.wav')


def _cache(desk, owner):
    """Lectures produites avec la voix du compte : à part, pour être effacées avec elle."""
    return Path(desk.c['state_dir']) / 'voice568-cache' / ('ma-voix-' + _empreinte_compte(owner))


def _cle(owner):
    return 'ma_voix56122:' + str(owner)


def meta(desk, owner):
    valeur = desk.settings(_cle(owner), None)
    return valeur if isinstance(valeur, dict) else None


def _ecrire_meta(desk, owner, valeur):
    desk.setting(_cle(owner), valeur)


def url(desk):
    regle = (desk.c.get('speech568') or {}).get('ma_voix_url')
    if not regle:   # 5.6.123 : serveur installé par AxiorHub sur ce poste (port choisi à l'installation)
        from .chatterbox_poste56123 import url_locale
        regle = url_locale(desk.c.get('state_dir'))
    return str(regle or URL_DEFAUT).rstrip('/')


# ------------------------------------------------------------------------------------------------ contrôle de l'extrait
def analyser(raw):
    """Durée, niveau et qualité d'un extrait (WAV PCM 16 bits mono 24 000 Hz) ; ``Stop`` explicite sinon. Rien n'est écrit."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > 2 * MAX_WAV or not bytes(raw[:4]) == b'RIFF' or bytes(raw[8:12]) != b'WAVE':
        raise Stop('ma_voix_format_invalide')
    try:
        with wave.open(io.BytesIO(bytes(raw)), 'rb') as w:
            if w.getnchannels() != 1 or w.getsampwidth() != 2 or w.getframerate() != TAUX or w.getcomptype() != 'NONE':
                raise Stop('ma_voix_format_invalide')
            n = w.getnframes()
            pcm = w.readframes(n)
    except (wave.Error, EOFError):
        raise Stop('ma_voix_format_invalide') from None
    if n <= 0 or len(pcm) != n * 2:
        raise Stop('ma_voix_format_invalide')
    duree = n / float(TAUX)
    if duree < DUREE_MIN:
        raise Stop('ma_voix_trop_courte')
    if duree > DUREE_MAX + MARGE:
        raise Stop('ma_voix_trop_longue')
    ech = array.array('h')
    ech.frombytes(pcm)
    if sys.byteorder == 'big':
        ech.byteswap()
    fenetre = TAUX // 50                                   # 20 ms
    actives, energie_active, crete, satures = 0, 0.0, 0, 0
    total = 0
    for debut in range(0, len(ech), fenetre):
        bloc = ech[debut:debut + fenetre]
        if len(bloc) < fenetre // 2:
            break
        total += 1
        carre = sum(x * x for x in bloc) / len(bloc)
        haut = max(max(bloc), -min(bloc))
        crete = max(crete, haut)
        satures += sum(1 for x in bloc if x >= 32700 or x <= -32700)
        if carre > 0 and 10 * math.log10(carre / (32768.0 * 32768.0)) > SEUIL_PAROLE_DB:
            actives += 1
            energie_active += carre
    activite = actives / total if total else 0.0
    niveau = 10 * math.log10(energie_active / actives / (32768.0 * 32768.0)) if actives and energie_active > 0 else -120.0
    saturation = satures / float(len(ech))
    crete_db = 20 * math.log10(crete / 32768.0) if crete else -120.0
    if saturation > SATURATION_MAX:
        raise Stop('ma_voix_saturee')
    if niveau < NIVEAU_MIN_DB:
        raise Stop('ma_voix_trop_faible')
    if activite < ACTIVITE_MIN:
        raise Stop('ma_voix_silence')
    return {'duree': round(duree, 1), 'niveau_db': round(niveau, 1), 'crete_db': round(crete_db, 1), 'activite': round(activite, 2),
            'saturation': round(saturation, 4), 'taille': len(raw)}


# ------------------------------------------------------------------------------------------------ serveur Chatterbox (local seulement)
def _http(desk, timeout):
    from .common import HTTP
    try:
        return HTTP(url(desk), local_only=True, local_hosts=('chatterbox',), timeout=timeout)
    except Stop as ex:
        if str(ex).split(':')[0] in ('ollama_doit_etre_local', 'https_obligatoire', 'url_invalide'):
            raise Stop('ma_voix_serveur_non_local') from None
        raise


def _appel(http, methode, chemin, corps=None, entetes=None, limite=2_000_000):
    """Appel du serveur ; erreurs ramenées à trois causes lisibles (injoignable, refus, introuvable)."""
    try:
        return http.request(methode, http.base + chemin, corps, entetes or {}, limite)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code == 'http_404':
            raise Stop('ma_voix_introuvable_serveur') from None
        if code.startswith('http_'):
            raise Stop('ma_voix_serveur_refuse') from None
        if code in ('connexion_http_indisponible', 'delai_http_depasse'):
            raise Stop('ma_voix_serveur_injoignable') from None
        raise


def _multipart(champs, nom_fichier, octets, type_fichier):
    limite = 'axiorhub-' + secrets.token_hex(12)
    corps = io.BytesIO()
    for cle, valeur in champs:
        corps.write(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (limite, cle, valeur)).encode('utf-8'))
    corps.write(('--%s\r\nContent-Disposition: form-data; name="voice_file"; filename="%s"\r\nContent-Type: %s\r\n\r\n'
                 % (limite, nom_fichier, type_fichier)).encode('utf-8'))
    corps.write(octets)
    corps.write(('\r\n--%s--\r\n' % limite).encode('utf-8'))
    return corps.getvalue(), 'multipart/form-data; boundary=' + limite


def _langue():
    try:
        from .i18n5631 import current
        langue = current()
    except Exception:   # noqa: BLE001 — hors requête : français
        langue = 'fr'
    return langue if langue in LANGUES else 'fr'


def _supprimer_du_serveur(desk, nom):
    """True si la voix n'est plus sur le serveur (effacée, ou déjà absente)."""
    http = _http(desk, 15)
    try:
        _appel(http, 'DELETE', '/v1/voices/' + urllib.parse.quote(nom, safe=''))
    except Stop as ex:
        if str(ex).split(':')[0] != 'ma_voix_introuvable_serveur':
            raise
    return True


def envoyer(desk, owner):
    """Envoie l'extrait du compte au serveur Chatterbox (remplace la voix de même nom). L'état de l'envoi est gardé ; erreur lisible."""
    m = meta(desk, owner)
    chemin = _fichier(desk, owner)
    if not m or not m.get('version') or not chemin.is_file():
        raise Stop('ma_voix_absente')
    octets = chemin.read_bytes()
    if hashlib.sha256(octets).hexdigest() != m.get('sha256'):
        raise Stop('ma_voix_format_invalide')
    nom = nom_serveur(desk, owner)
    try:
        http = _http(desk, 60)
        try:   # un seul extrait par compte : l'ancienne voix de même nom est retirée d'abord (le serveur refuse un nom déjà pris)
            _appel(http, 'DELETE', '/v1/voices/' + urllib.parse.quote(nom, safe=''))
        except Stop as ex:
            if str(ex).split(':')[0] != 'ma_voix_introuvable_serveur':
                raise
        if (m.get('langue') or 'fr') != 'en' and _modele_charge(desk) is False:   # 5.6.124 : cause dite, au lieu d'un refus muet
            raise Stop('ma_voix_modele_non_charge')
        corps, kind = _multipart((('voice_name', nom), ('language', m.get('langue') or 'fr')), 'ma-voix.wav', octets, 'audio/wav')
        _appel(http, 'POST', '/v1/voices', corps, {'Content-Type': kind})
    except Stop as ex:
        code = str(ex).split(':')[0]
        _ecrire_meta(desk, owner, {**m, 'serveur': 'non_envoyee', 'erreur': code, 'actif': False})
        desk.audit('ma_voix_envoi_echoue', {'owner': owner, 'cause': code})
        _oublier_dispo(desk, owner)
        raise Stop(code) from None
    m = {**m, 'serveur': 'envoyee', 'envoyee_le': _now(), 'erreur': '', 'nom': nom}
    _ecrire_meta(desk, owner, m)
    _oublier_dispo(desk, owner)
    desk.audit('ma_voix_envoyee', {'owner': owner, 'taille': len(octets), 'duree': m.get('duree')})
    return m


# ------------------------------------------------------------------------------------------------ actions de la personne
def enregistrer(desk, owner, accord, donnees, version=0):
    """Dépôt de l'extrait enregistré dans la page : accord exigé, contrôles, écriture locale privée, puis envoi au serveur local.
    Un serveur arrêté n'empêche pas de garder l'extrait : l'envoi se relance depuis la page."""
    if accord is not True:
        raise Stop('ma_voix_accord_requis')
    try:
        brut = base64.b64decode(str(donnees or ''), validate=True)
    except (binascii.Error, ValueError):
        raise Stop('ma_voix_format_invalide') from None
    mesures = analyser(brut)
    ancien = meta(desk, owner) or {}
    try:
        attendue = int(version or 0)
    except (TypeError, ValueError):
        raise Stop('ma_voix_modifiee_recharger') from None
    if attendue != int(ancien.get('version') or 0):
        raise Stop('ma_voix_modifiee_recharger')
    cible = _dossier(desk) / _fichier(desk, owner).name
    fd, temp = tempfile.mkstemp(dir=cible.parent, prefix='.extrait-')
    try:
        with os.fdopen(fd, 'wb') as flux:
            flux.write(brut)
            flux.flush()
            os.fsync(flux.fileno())
        os.chmod(temp, 0o600)
        os.replace(temp, cible)
    finally:
        if Path(temp).exists():
            Path(temp).unlink()
    shutil.rmtree(_cache(desk, owner), ignore_errors=True)   # lectures produites avec l'extrait précédent
    m = {'version': int(ancien.get('version') or 0) + 1, 'sha256': hashlib.sha256(brut).hexdigest(), 'enregistree_le': _now(),
         'accord_version': ACCORD_VERSION, 'accord_le': _now(), 'langue': _langue(), 'serveur': 'non_envoyee', 'erreur': '',
         'actif': bool(ancien.get('actif')), **{k: mesures[k] for k in ('duree', 'niveau_db', 'crete_db', 'activite', 'taille')}}
    _ecrire_meta(desk, owner, m)
    desk.audit('ma_voix_enregistree', {'owner': owner, 'duree': m['duree'], 'taille': m['taille'], 'niveau_db': m['niveau_db'],
                                       'accord_version': ACCORD_VERSION, 'remplace': bool(ancien.get('version'))})
    try:
        envoyer(desk, owner)
        message = 'Votre voix est enregistrée et envoyée au serveur Chatterbox. Écoutez-la avec « Tester ma voix ».'
    except Stop as ex:
        message = ('Votre extrait est gardé sur ce poste, mais il n’a pas pu être envoyé au serveur Chatterbox : %s'
                   % MESSAGES.get(str(ex).split(':')[0], str(ex)))
    return {**etat(desk, owner), 'message': message}


def activer(desk, owner, actif):
    m = meta(desk, owner)
    if not m or not m.get('version') or not _fichier(desk, owner).is_file():
        raise Stop('ma_voix_absente')
    if actif and m.get('serveur') != 'envoyee':
        raise Stop('ma_voix_non_envoyee')
    _ecrire_meta(desk, owner, {**m, 'actif': bool(actif)})
    desk.setting(_cle(owner) + ':panne', None)
    desk.audit('ma_voix_activee' if actif else 'ma_voix_desactivee', {'owner': owner})
    return {**etat(desk, owner), 'message': ('L’assistant de votre compte parle désormais avec votre voix.' if actif else
                                             'L’assistant de votre compte reprend sa voix habituelle.')}


def supprimer(desk, owner):
    """Efface l'extrait local, les lectures produites avec lui et la voix du serveur. Sur l'action de la personne seulement."""
    m = meta(desk, owner) or {}
    chemin = _fichier(desk, owner)
    avait = chemin.is_file() or bool(m.get('version'))
    chemin.unlink(missing_ok=True)
    shutil.rmtree(_cache(desk, owner), ignore_errors=True)
    nom = m.get('suppression_en_attente') or nom_serveur(desk, owner)
    serveur_efface, cause = True, ''
    if m.get('serveur') == 'envoyee' or m.get('suppression_en_attente') or m.get('erreur'):
        try:
            _supprimer_du_serveur(desk, nom)
        except Stop as ex:
            serveur_efface, cause = False, str(ex).split(':')[0]
    _oublier_dispo(desk, owner)
    desk.setting(_cle(owner) + ':panne', None)
    _ecrire_meta(desk, owner, {'version': 0, 'actif': False, 'suppression_en_attente': '' if serveur_efface else nom,
                               'supprimee_le': _now(), 'derniere_version': int(m.get('version') or 0)} if (not serveur_efface or avait) else None)
    desk.audit('ma_voix_supprimee', {'owner': owner, 'locale': avait, 'serveur': 'effacee' if serveur_efface else 'en_attente',
                                     **({'cause': cause} if cause else {})})
    if serveur_efface:
        message = 'Votre voix est supprimée : l’extrait gardé sur ce poste et la voix du serveur Chatterbox sont effacés.'
    else:
        message = ('L’extrait gardé sur ce poste est effacé. Le serveur Chatterbox ne répond pas : la voix %s y reste tant qu’il est '
                   'arrêté. Relancez « Supprimer ma voix » quand il est démarré, ou supprimez-la dans le serveur.' % nom)
    return {**etat(desk, owner), 'message': message}


def extrait(desk, owner):
    m = meta(desk, owner)
    chemin = _fichier(desk, owner)
    if not m or not m.get('version') or not chemin.is_file():
        raise Stop('ma_voix_absente')
    octets = chemin.read_bytes()
    if hashlib.sha256(octets).hexdigest() != m.get('sha256'):
        raise Stop('ma_voix_absente')
    return octets


# ------------------------------------------------------------------------------------------------ lecture avec la voix du compte
def active(desk, owner):
    """(adresse, nom, version) si le compte a activé sa voix et qu'elle est sur le serveur ; None sinon. Ne contacte pas le serveur."""
    m = meta(desk, owner)
    if not m or not m.get('actif') or m.get('serveur') != 'envoyee' or not m.get('version'):
        return None
    if not _fichier(desk, owner).is_file():
        return None
    return url(desk), nom_serveur(desk, owner), str(m.get('sha256') or '')[:16]


def _oublier_dispo(desk, owner):
    with _DISPO_LOCK:
        _DISPO.pop((url(desk), nom_serveur(desk, owner)), None)


def disponible(desk, owner):
    """Vérification courte (3 s, gardée 30 s) que le serveur répond et connaît la voix du compte : (prête, cause)."""
    cle = (url(desk), nom_serveur(desk, owner))
    with _DISPO_LOCK:
        connu = _DISPO.get(cle)
        if connu and time.monotonic() - connu[0] < DISPO_DUREE:
            return connu[1], connu[2]
    try:
        _appel(_http(desk, 3), 'GET', '/v1/voices/' + urllib.parse.quote(cle[1], safe=''), limite=200_000)
        resultat = (True, '')
    except Stop as ex:
        resultat = (False, str(ex).split(':')[0])
    with _DISPO_LOCK:
        _DISPO[cle] = (time.monotonic(), resultat[0], resultat[1])
    return resultat


PANNES = ('ma_voix_serveur_injoignable', 'ma_voix_serveur_refuse', 'ma_voix_modele_non_charge', 'ma_voix_introuvable_serveur', 'ma_voix_audio_invalide', 'ma_voix_serveur_non_local')


def est_panne(erreur):
    """Le serveur de « Ma voix » est en cause (et non le texte) : la panne est annoncée."""
    return str(erreur).split(':')[0] in PANNES


def signaler_panne(desk, owner, cause):
    """Panne du serveur de « Ma voix » : rend le message à annoncer la première fois, None ensuite (annoncé une fois par panne)."""
    cle = _cle(owner) + ':panne'
    deja = desk.settings(cle, None)
    if isinstance(deja, dict) and deja.get('depuis'):
        return None
    desk.setting(cle, {'depuis': _now(), 'cause': str(cause or '').split(':')[0]})
    desk.audit('ma_voix_repli', {'owner': owner, 'cause': str(cause or '').split(':')[0]})
    return 'Ma voix : le serveur Chatterbox ne répond pas ; l’assistant reprend sa voix habituelle jusqu’à son retour.'


def retablie(desk, owner):
    cle = _cle(owner) + ':panne'
    if desk.settings(cle, None):
        desk.setting(cle, None)


def preparation(desk, owner):
    """Pour ``voix5694.preparer`` : {'prete': bool, 'annonce': message à dire une fois ou ''} ; None si « Ma voix » n'est pas activée."""
    if not active(desk, owner):
        return None
    prete, cause = disponible(desk, owner)
    if prete:
        retablie(desk, owner)
        return {'prete': True, 'annonce': ''}
    return {'prete': False, 'annonce': signaler_panne(desk, owner, cause) or ''}


def synthetiser(desk, owner, texte, vitesse=1.0, cible=None, cache=True):
    """Texte lu avec la voix du compte (WAV). ``Stop`` si la voix n'est pas active ou si le serveur ne répond pas : l'appelant décide du
    repli. Le texte est développé comme pour les autres voix locales ; il ne part que vers le serveur local."""
    from .lecture5694 import developper
    from .voice568 import _wav
    cible = cible or active(desk, owner)
    if not cible:
        raise Stop('ma_voix_absente')
    adresse, nom, version = cible
    dit = developper(str(texte or '').strip())
    if not dit:
        raise Stop('texte_lecture_vide')
    if len(dit) > MAX_TEXTE:
        raise Stop('ma_voix_texte_trop_long')
    dossier = _cache(desk, owner)
    chemin = None
    if cache:
        dossier.mkdir(mode=0o700, parents=True, exist_ok=True)
        os.chmod(dossier, 0o700)
        empreinte = hashlib.sha256(json.dumps([dit, adresse, nom, version, vitesse], ensure_ascii=False).encode()).hexdigest()
        chemin = dossier / (empreinte + '.wav')
        if chemin.is_file():
            try:
                return _wav(chemin.read_bytes())
            except Stop:
                chemin.unlink(missing_ok=True)
    http = _http(desk, 120)
    corps = {'input': dit, 'voice': nom, 'model': 'chatterbox', 'response_format': 'wav', 'speed': vitesse, 'stream': False}
    brut = _appel(http, 'POST', '/v1/audio/speech', json.dumps(corps).encode(), {'Content-Type': 'application/json'}, 32_000_000)
    try:
        son = _wav(brut)
    except Stop:
        raise Stop('ma_voix_audio_invalide') from None
    if chemin is not None:
        fd, temp = tempfile.mkstemp(dir=dossier, prefix='.audio-')
        try:
            with os.fdopen(fd, 'wb') as flux:
                flux.write(son)
            os.chmod(temp, 0o600)
            os.replace(temp, chemin)
        finally:
            if Path(temp).exists():
                Path(temp).unlink()
        anciens = sorted(dossier.glob('*.wav'), key=lambda x: x.stat().st_mtime, reverse=True)
        for i, vieux in enumerate(anciens):
            if vieux != chemin and (i >= 100 or time.time() - vieux.stat().st_mtime > 86400):
                vieux.unlink(missing_ok=True)
    return son


def tester(desk, owner):
    """« Tester ma voix » : phrase fixe, sans repli (l'erreur réelle est dite)."""
    m = meta(desk, owner)
    if not m or not m.get('version') or not _fichier(desk, owner).is_file():
        raise Stop('ma_voix_absente')
    if m.get('serveur') != 'envoyee':
        raise Stop('ma_voix_non_envoyee')
    from . import assistant567
    vitesse = assistant567.profile(desk, owner).get('speech_rate') or 1.0
    try:
        son = synthetiser(desk, owner, PHRASE_ESSAI, vitesse, (url(desk), nom_serveur(desk, owner), str(m.get('sha256') or '')[:16]), cache=False)
    except Stop as ex:
        if str(ex).split(':')[0] == 'ma_voix_introuvable_serveur':   # serveur réinstallé : la voix n'y est plus
            _ecrire_meta(desk, owner, {**m, 'serveur': 'non_envoyee', 'erreur': 'ma_voix_introuvable_serveur', 'actif': False})
        raise
    desk.audit('ma_voix_essai', {'owner': owner, 'octets': len(son)})
    return son


def _modele_charge(desk):
    """5.6.124 : ``/health`` du serveur : False si le modèle n'a pas pu se charger (il n'accepte alors que l'anglais), None si inconnu."""
    try:
        d = json.loads(_appel(_http(desk, 5), 'GET', '/health', limite=200_000).decode('utf-8', 'replace'))
    except (Stop, ValueError, AttributeError):
        return None
    return bool(d.get('model_loaded')) if isinstance(d, dict) and 'model_loaded' in d else None


def serveur(desk):
    """« Vérifier le serveur » : joignable ou non, et modèle chargé (5.6.124), sans rien écrire ni envoyer."""
    try:
        _appel(_http(desk, 5), 'GET', '/v1/voices', limite=2_000_000)
        if _modele_charge(desk) is False:
            return {'ok': False, 'url': url(desk), 'error': 'ma_voix_modele_non_charge', 'message': MESSAGES['ma_voix_modele_non_charge']}
        return {'ok': True, 'url': url(desk), 'message': 'Le serveur Chatterbox répond et son modèle de voix est chargé.'}
    except Stop as ex:
        code = str(ex).split(':')[0]
        return {'ok': False, 'url': url(desk), 'error': code, 'message': MESSAGES.get(code, 'Le serveur Chatterbox ne répond pas.')}


def etat(desk, owner):
    """Ce que la page affiche, sans contenu audio."""
    m = meta(desk, owner) or {}
    present = bool(m.get('version')) and _fichier(desk, owner).is_file()
    panne = desk.settings(_cle(owner) + ':panne', None)
    return {'presente': present, 'version': int(m.get('version') or 0) if present else 0, 'duree': m.get('duree') if present else None,
            'niveau_db': m.get('niveau_db') if present else None, 'enregistree_le': m.get('enregistree_le') if present else None,
            'serveur': m.get('serveur') if present else None, 'erreur': m.get('erreur') or '', 'actif': bool(present and m.get('actif')),
            'suppression_en_attente': m.get('suppression_en_attente') or '', 'nom': nom_serveur(desk, owner), 'url': url(desk),
            'panne': panne if isinstance(panne, dict) else None, 'accord_version': ACCORD_VERSION,
            'duree_min': DUREE_MIN, 'duree_max': DUREE_MAX, 'taux': TAUX}


# ------------------------------------------------------------------------------------------------ routes (domaine ``m5689/voix``)
def _out(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def _corps(env, auth, limite):
    """Corps JSON borné ; mêmes contrôles d'origine et de jeton CSRF que ``web440.check_post``."""
    if env.get('HTTP_ORIGIN') != auth['origin'] or not hmac.compare_digest(env.get('HTTP_X_CSRF_TOKEN', ''), auth['csrf']):
        raise Stop('origine_ou_csrf_refuse')
    try:
        longueur = int(env.get('CONTENT_LENGTH', '0') or 0)
    except ValueError:
        raise Stop('requete_trop_longue') from None
    if longueur > limite or longueur < 0:
        raise Stop('requete_trop_longue')
    if env.get('CONTENT_TYPE', '').split(';')[0] != 'application/json':
        raise Stop('json_requis')
    try:
        data = json.loads(env['wsgi.input'].read(longueur).decode('utf-8') or '{}')
    except (ValueError, UnicodeError):
        raise Stop('json_invalide') from None
    if not isinstance(data, dict):
        raise Stop('objet_json_requis')
    return data


def _audio(octets):
    return {'status': '200 OK', 'kind': 'audio/wav', 'body': octets,
            'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'inline')], 'csp': "default-src 'none'; sandbox"}


def api(env, desk, auth, route, method, owner, role):
    """Routes de « Ma voix » : le compte vient de la requête authentifiée ; chacun pour son propre compte."""
    try:
        if role not in ROLES:
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if route == ROUTE_ETAT:
                return _out(etat(desk, owner))
            if route == ROUTE_SERVEUR:
                return _out(serveur(desk))
            if route == ROUTE_EXTRAIT:
                return _audio(extrait(desk, owner) if method == 'GET' else b'')
            raise Stop('route_inconnue')
        if method != 'POST':
            raise Stop('methode_refusee')
        if route not in ECRITURE:
            raise Stop('route_inconnue')
        data = _corps(env, auth, MAX_CORPS if route == ROUTE_ENREGISTRER else 4096)
        if route == ROUTE_ENREGISTRER:
            return _out(enregistrer(desk, owner, data.get('accord'), data.get('donnees'), data.get('version')))
        if route == ROUTE_ENVOYER:
            envoyer(desk, owner)
            return _out({**etat(desk, owner), 'message': 'Votre voix est envoyée au serveur Chatterbox.'})
        if route == ROUTE_ACTIVER:
            return _out(activer(desk, owner, data.get('actif') is True))
        if route == ROUTE_TESTER:
            return _audio(tester(desk, owner))
        return _out(supprimer(desk, owner))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code == 'ma_voix_introuvable_serveur':
            message = 'Votre voix n’est plus sur le serveur Chatterbox (réinstallé ?) : renvoyez-la depuis cette page.'
        else:
            message = MESSAGES.get(code)
        if not message:
            from .web import REASONS
            from .erreurs5634 import explain
            message = REASONS.get(code) or explain(code, getattr(ex, 'detail', None))
        statut = STATUTS.get(code) or ('403 Forbidden' if code in ('origine_ou_csrf_refuse', 'role_insuffisant') else
                                       '405 Method Not Allowed' if code == 'methode_refusee' else
                                       '404 Not Found' if code in ('route_inconnue', 'ma_voix_introuvable_serveur') else '400 Bad Request')
        return _out({'error': code, 'message': message}, statut)


# ------------------------------------------------------------------------------------------------ écran (Paramètres › Voix)
def _date(valeur):
    texte = str(valeur or '')[:16]
    if len(texte) < 10:
        return ''
    return '%s/%s/%s' % (texte[8:10], texte[5:7], texte[:4])


def section_html(desk, prefix, owner, role):
    """Bloc « Ma voix (voix clonée) » : accord, texte à lire, enregistrement au micro (``v56122-ma-voix.js``), essai, activation,
    suppression. Sans script : l'état et l'accord restent lisibles, rien ne s'enregistre."""
    from html import escape as e
    from .ui_components5689 import etat_html, etiquette
    st = etat(desk, owner)
    corps = ('<p class="v94-intro">Remplacez la voix de l’assistant de votre compte par votre propre voix. Elle est clonée par un serveur '
             'Chatterbox que vous installez vous-même sur ce poste ou sur le réseau du cabinet : l’extrait n’est envoyé à aucun service '
             'extérieur.</p>')
    if role not in ROLES:
        return ('<section class="v94-voix v122-ma-voix" id="v122-ma-voix"><h2>Ma voix (voix clonée)</h2>%s<p class="ax-muted">Réservé aux '
                'comptes du cabinet.</p></section>') % corps
    corps += '<p class="ax-muted">Serveur Chatterbox utilisé : <code>%s</code> (réglage « Serveur Chatterbox de Ma voix », dans Moteurs de voix).</p>' % e(st['url'])
    if st['suppression_en_attente']:
        corps += etat_html('partiel', 'Suppression à terminer sur le serveur Chatterbox',
                           'La voix %s est encore sur le serveur : relancez « Supprimer ma voix » quand il est démarré.' % st['suppression_en_attente'])
    if st['panne'] and st['actif']:
        corps += etat_html('partiel', 'Le serveur Chatterbox ne répondait pas lors de la dernière lecture : l’assistant a repris sa voix habituelle.')
    if st['presente']:
        envoi = (etiquette('Sur le serveur Chatterbox', 'succes') if st['serveur'] == 'envoyee' else etiquette('Pas encore sur le serveur', 'attention'))
        corps += ('<p class="v122-resume">Votre voix est enregistrée sur ce poste : %s s, le %s. %s %s</p>'
                  % (('%.1f' % float(st['duree'] or 0)).replace('.', ','), _date(st['enregistree_le']), envoi,
                     etiquette('Utilisée par l’assistant', 'info') if st['actif'] else ''))
        if st['serveur'] != 'envoyee' and st['erreur']:
            corps += '<p class="ax-muted">Dernier envoi : %s</p>' % e(MESSAGES.get(st['erreur'], 'échec de l’envoi.'))
        corps += ('<div class="ui89-champ" data-champ="case"><label class="m5-check"><input type="checkbox" data-v122-activer%s%s> '
                  '<span>Utiliser ma voix pour l’assistant de mon compte</span></label><p class="ui89-aide">Si le serveur Chatterbox ne répond '
                  'pas, l’assistant reprend sa voix habituelle et vous le dit une fois.</p></div>') % (
            ' checked' if st['actif'] else '', '' if st['serveur'] == 'envoyee' else ' disabled')
        corps += ('<p class="v94-boutons"><button type="button" class="ax-btn" data-v122-tester%s>Tester ma voix</button> '
                  '<button type="button" class="ax-btn ghost" data-v122-reecouter-extrait>Réécouter mon extrait</button> '
                  '<button type="button" class="ax-btn ghost" data-v122-envoyer%s>Envoyer au serveur</button> '
                  '<button type="button" class="ax-btn ghost" data-v122-remplacer>Remplacer mon extrait</button> '
                  '<button type="button" class="ax-btn ghost" data-v122-supprimer data-confirm="%s">Supprimer ma voix</button></p>') % (
            '' if st['serveur'] == 'envoyee' else ' disabled', ' hidden' if st['serveur'] == 'envoyee' else '',
            e('Supprimer votre voix ? L’extrait gardé sur ce poste et la voix du serveur Chatterbox seront effacés.', quote=True))
    elif st['suppression_en_attente']:
        corps += ('<p class="v94-boutons"><button type="button" class="ax-btn ghost" data-v122-supprimer data-confirm="%s">Supprimer ma voix</button></p>'
                  % e('Relancer la suppression de votre voix sur le serveur Chatterbox ?', quote=True))
    points = ''.join('<li>%s</li>' % e(p) for p in ACCORD)
    corps += ('<div class="v94-profil v122-enregistrement" data-v122-enregistrement%s role="group" aria-labelledby="v122-enr-titre">'
              '<h3 id="v122-enr-titre">%s</h3>'
              '<fieldset class="v122-accord"><legend>Accord</legend><ul>%s</ul>'
              '<div class="ui89-champ" data-champ="case"><label class="m5-check"><input type="checkbox" data-v122-accord> <span>%s</span></label></div>'
              '</fieldset>'
              '<p>Lisez ce texte à voix haute, d’une voix naturelle, dans une pièce calme (entre %d et %d secondes) :</p>'
              '<blockquote class="v122-texte" data-v122-texte>%s</blockquote>'
              '<p class="v94-boutons"><button type="button" class="ax-btn" data-v122-commencer disabled>Commencer l’enregistrement</button> '
              '<button type="button" class="ax-btn ghost" data-v122-arreter disabled>Arrêter</button> '
              '<button type="button" class="ax-btn ghost" data-v122-reecouter hidden>Réécouter</button> '
              '<button type="button" class="ax-btn" data-v122-garder hidden>Enregistrer ma voix</button></p>'
              '<p><label>Niveau du micro <meter min="0" max="1" low="0.25" high="0.9" optimum="0.6" value="0" data-v122-niveau></meter></label> '
              '<output data-v122-duree>0 s</output></p>'
              '<p class="m5-status" role="status" aria-live="polite" data-v122-etat></p></div>') % (
        ' hidden' if st['presente'] else '', 'Remplacer mon extrait' if st['presente'] else 'Enregistrer ma voix', points, e(ACCORD_CASE),
        int(DUREE_MIN), int(DUREE_MAX), e(TEXTE_A_LIRE))
    from .chatterbox_poste56123 import section_html as _cbx123   # 5.6.123 : installation par boutons sur ce poste
    corps += _cbx123(desk, prefix, role)
    corps += ('<details class="v94-guide"><summary>Installer autrement (Docker, autre ordinateur du cabinet)</summary><ol>'
              '<li>Installez <a href="https://www.docker.com/products/docker-desktop/" target="_blank" rel="noopener noreferrer">Docker Desktop</a>, '
              'puis le serveur libre <a href="https://github.com/travisvn/chatterbox-tts-api" target="_blank" rel="noopener noreferrer">'
              'chatterbox-tts-api</a> (licence AGPL-3.0) avec le modèle multilingue (USE_MULTILINGUAL_MODEL=true), nécessaire pour le français.</li>'
              '<li>Démarrez-le sur le port 4123 ; sur un autre ordinateur, indiquez son adresse dans le réglage « Serveur Chatterbox de Ma voix » '
              '(Moteurs de voix). Une carte graphique est recommandée : sur le processeur seul, comptez plusieurs secondes par phrase.</li></ol>'
              '<p class="ax-muted">Guide complet : docs/MA-VOIX.md.</p></details>'
              '<p class="v94-boutons"><button type="button" class="ax-btn ghost" data-v122-verifier>Vérifier le serveur</button></p>'
              '<script defer src="%s/static/v56123-chatterbox.js"></script>' % e(prefix))
    return ('<section class="v94-voix v122-ma-voix" id="v122-ma-voix" aria-labelledby="v122-titre" data-v122-ma-voix data-v122-version="%d" '
            'data-v122-duree-min="%d" data-v122-duree-max="%d" data-v122-taux="%d"><h2 id="v122-titre">Ma voix (voix clonée)</h2>%s'
            '<p class="m5-status" role="status" aria-live="polite" data-v122-statut></p></section>') % (
        st['version'], int(DUREE_MIN), int(DUREE_MAX), TAUX, corps)

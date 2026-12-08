"""5.6.119 (lot D1) : Fonoster, moteur téléphonique de l'accueil administratif (à côté de Twilio, qui reste le moteur par défaut).

Fonoster est un logiciel distinct (licence MIT), auto-hébergé sur le serveur du cabinet seulement (décision de l'avocat du
2026-12-07) : AxiorHub ne contient aucun de ses fichiers, ne l'installe pas et ne l'exécute pas. Il le PILOTE par un contrat
d'événements court, documenté dans ``docs/FONOSTER.md`` :

- **Appel entrant, saisie, voix, ligne** : l'application vocale du serveur (le « pont », raccordée à Fonoster) envoie à AxiorHub, en
  ``POST`` JSON sur ``/reception56119/fonoster``, un événement signé (HMAC-SHA256 du jeton propre à l'installation, rangé au coffre, sur
  « horodatage.corps »), depuis une adresse locale seulement (boucle locale ou réseau privé du serveur, jamais une adresse publique).
  AxiorHub répond par des consignes vocales (``dire``, ``ecouter``, ``raccrocher``), elles aussi signées.
- **Même logique que l'accueil Twilio** (``reception567``) : annonce d'information lue en entier AVANT toute écoute de la parole, motifs
  fermés par mots-clés (``reception567.classify``), deux questions au plus, touche 0 pour le clavier à chaque étape, aucun conseil
  juridique, aucune information de dossier, une tâche relue (``reception567._record``) ; le numéro présenté ne prouve aucune identité.
- **Voix locale** : la parole de l'appelant arrive en audio (WAV court) et est transcrite par la dictée du cabinet (``audio.dictate`` :
  dictée du poste ou passerelle locale) ; les phrases d'AxiorHub sont lues par une voix Piper installée (5.6.118). Un service vocal
  externe configuré dans Fonoster n'est utilisable qu'avec l'accord de l'administrateur (réglage) ET un prestataire admis au registre
  (``data_policy5689``) ; jamais en mode local strict.
- **Aucun enregistrement** : aucune consigne d'enregistrement n'existe ; un événement d'enregistrement est refusé ; l'audio reçu pour la
  transcription n'est jamais conservé. Les transcriptions suivent la conservation de l'accueil (``reception567.purge``). Les numéros sont
  masqués dans les journaux.
- **Écran** : Paramètres › Connexions › Accueil administratif : moteur, ligne SIP (identifiants saisis par l'avocat, rangés au coffre,
  jamais affichés), état de Fonoster (joignable ou non, vérifié sur demande seulement) et « Appel d'essai » simulé vers un numéro fictif
  du banc (aucun appel réel, aucune tâche créée).
"""
import base64
import binascii
import hashlib
import hmac
from html import escape as e
import ipaddress
import json
import re
import secrets
import threading
import time
from urllib.parse import urlsplit

from .common import Stop, read_secret

VERSION_CONTRAT = 1
CHEMIN = '/reception56119/fonoster'
PREFIXE = 'm56119/fonoster/'
ECRITURES = ('etat', 'essai')
MOTEURS = (('twilio', 'Twilio Voice (par défaut)'), ('fonoster', 'Fonoster, sur le serveur du cabinet'))
RECONNAISSANCES = (('locale', 'Locale : dictée du cabinet (aucun service externe)'),
                   ('fonoster', 'Service vocal externe configuré dans Fonoster (prestataire admis au registre, accord exprès)'))
VOIX_ACCUEIL = ('fr-femme', 'fr-homme')
HOTES_LOCAUX = ('fonoster', 'fonoster-pont')        # noms de services du réseau Docker du serveur (``docker/fonoster/``)
PRESTATAIRE_LOCAL = 'fonoster'
PRESTATAIRE_EXTERNE = 'fonoster_vocal_externe'
FINALITE = 'accueil_telephonique'
NUMERO_BANC = '+33100000099'                         # numéro fictif (forme +33 1 00 00 00 xx, jamais attribuée) : jamais composé
FENETRE = 300                                        # secondes d'écart admises avec l'horodatage signé
MAX_CORPS = 1_000_000
MAX_AUDIO = 700_000                                  # WAV 16 kHz mono 16 bits : un peu plus de 20 s
MAX_VUS = 4096
TEXTE_ECRAN = 'Fonoster remplace Twilio, mais une ligne d’un opérateur SIP reste nécessaire.'
NOTICE_LOCALE = ("Cet accueil est automatisé et utilise une intelligence artificielle. Vos paroles sont transcrites sur le serveur du cabinet ; "
                 "aucun enregistrement audio n’est conservé. Aucun conseil juridique n’est donné par téléphone. Pour refuser, utilisez le clavier "
                 "et tapez 0. Pour parler à une personne, rappelez aux horaires d’ouverture.")
NOTICE_EXTERNE = ("Cet accueil est automatisé et utilise une intelligence artificielle. Vos paroles sont transcrites par un prestataire vocal "
                  "choisi par le cabinet ; le cabinet ne conserve aucun enregistrement audio. Aucun conseil juridique n’est donné par téléphone. "
                  "Pour refuser, utilisez le clavier et tapez 0. Pour parler à une personne, rappelez aux horaires d’ouverture.")
SANS_CHOIX = 'Sans choix, veuillez rappeler le cabinet pendant ses horaires d’ouverture.'
RIEN_ENTENDU = 'Je n’ai rien entendu. Merci de rappeler le cabinet pendant ses horaires d’ouverture.'
PAS_COMPRIS = 'Je n’ai pas compris. Dites simplement : rappel, document, rendez-vous ou message.'
ACCUEIL_HUMAIN = 'Cette demande nécessite l’accueil humain du cabinet. Merci de rappeler pendant les horaires d’ouverture.'
RAPPEL_ENREGISTRE = 'Votre demande de rappel administratif a été enregistrée. Elle sera examinée par le cabinet. Aucun délai de réponse n’est garanti.'
MERCI = ('Merci. Votre demande est enregistrée et sera examinée par le cabinet. Aucun délai n’est garanti et aucun conseil juridique '
         'n’est donné par cet accueil. Au revoir.')

MESSAGES = {
    'accueil_non_active': 'L’accueil téléphonique n’est pas activé (Paramètres › Connexions › Accueil administratif).',
    'accueil_moteur_autre': 'Le moteur téléphonique choisi n’est pas Fonoster : cet appel n’est pas traité ici.',
    'adresse_fonoster_non_locale': 'Fonoster doit être joint à une adresse locale du serveur du cabinet (boucle locale, réseau privé ou service Docker).',
    'adresse_fonoster_absente': 'Indiquez l’adresse locale de Fonoster sur le serveur du cabinet, puis enregistrez.',
    'origine_fonoster_refusee': 'Événement refusé : il ne vient pas du serveur du cabinet.',
    'jeton_fonoster_absent': 'Le jeton de liaison Fonoster n’est pas enregistré (Paramètres › Connexions › Accueil administratif).',
    'signature_fonoster_refusee': 'Événement refusé : signature absente ou invalide (jeton de liaison différent ?).',
    'horodatage_fonoster_refuse': 'Événement refusé : horodatage absent ou trop ancien (horloges du serveur à vérifier).',
    'evenement_fonoster_rejoue': 'Événement refusé : il a déjà été reçu.',
    'evenement_fonoster_invalide': 'Événement Fonoster illisible ou incomplet.',
    'evenement_fonoster_inconnu': 'Type d’événement Fonoster inconnu.',
    'version_contrat_fonoster': 'Version du contrat d’événements non prise en charge : mettez à jour le pont Fonoster.',
    'requete_fonoster_trop_grande': 'Événement Fonoster trop volumineux.',
    'format_fonoster_invalide': 'Format d’événement invalide (JSON attendu).',
    'methode_refusee': 'Méthode refusée.',
    'enregistrement_refuse': 'Enregistrement des appels : non proposé. Aucun enregistrement n’est accepté.',
    'etape_fonoster_invalide': 'Étape de l’appel inconnue : l’appel reprend à l’accueil.',
    'reconnaissance_externe_non_autorisee': 'Le service vocal externe de Fonoster n’est pas autorisé (accord de l’administrateur et prestataire admis au registre requis).',
    'reconnaissance_locale_absente': 'La dictée du cabinet n’est pas disponible : l’accueil se fait au clavier.',
    'audio_fonoster_invalide': 'Audio de l’appelant illisible (WAV court attendu).',
    'voix_accueil_absente': 'Aucune voix n’est disponible pour l’accueil : installez une voix Piper française (Paramètres › Voix) ou autorisez le service vocal externe.',
    'son_fonoster_refuse': 'Phrase à lire inconnue : seules les phrases préparées par AxiorHub sont lues.',
    'mode_local_strict': 'Le mode local strict interdit le service vocal externe de Fonoster.',
    'prestataire_non_admis': 'Le service vocal externe de Fonoster n’est pas admis au registre des prestataires.',
    'moteur_reception_invalide': 'Moteur téléphonique inconnu : choisissez Twilio ou Fonoster.',
    'reconnaissance_fonoster_invalide': 'Choix de reconnaissance de la parole inconnu.',
    'voix_fonoster_invalide': 'Voix de l’accueil inconnue.',
    'hote_sip_invalide': 'Nom du serveur SIP invalide (nom d’hôte seul, sans « sip: », sans port ni chemin).',
    'reference_accueil_invalide': 'Référence d’appel invalide.',
    'numero_accueil_invalide': 'Numéro appelant invalide.',
    'role_insuffisant': 'Réservé à l’administrateur.',
    'introuvable': 'Action inconnue.',
    'requete_trop_longue': 'Demande trop longue.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found'}
REFUS_ACCES = ('origine_fonoster_refusee', 'signature_fonoster_refusee', 'horodatage_fonoster_refuse', 'evenement_fonoster_rejoue',
               'jeton_fonoster_absent')
RESEAUX_LOCAUX = tuple(ipaddress.ip_network(x) for x in ('127.0.0.0/8', '10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16', '169.254.0.0/16',
                                                          '::1/128', 'fc00::/7', 'fe80::/10'))   # boucle locale, réseaux privés, lien local
_SUITE = re.compile(r'clavier|1|2:(callback|document|appointment|message)')
_APPEL = re.compile(r'[A-Za-z0-9._:+/=-]{8,200}')
_VUS = {}
_VERROU = threading.Lock()


def message(code):
    return MESSAGES.get(str(code).split(':')[0], 'Accueil Fonoster : opération refusée.')


# ================================================================================================ réglages
def moteur(cfg):
    """Twilio sauf choix exprès de Fonoster : une valeur absente ou inconnue garde Twilio (comportement d'avant la 5.6.119)."""
    return 'fonoster' if str((cfg or {}).get('moteur') or '') == 'fonoster' else 'twilio'


def options(kind):
    if kind == 'reception_moteur':
        return list(MOTEURS)
    if kind == 'fonoster_reconnaissance':
        return list(RECONNAISSANCES)
    if kind == 'fonoster_voix':
        return [('fr-femme', 'Voix Piper française, femme (SIWIS)'), ('fr-homme', 'Voix Piper française, homme (Pierre)')]
    return []


def adresse_locale(valeur):
    """Adresse de Fonoster : http(s) vers la boucle locale, le réseau privé du serveur ou un service Docker nommé ; sinon refus."""
    valeur = str(valeur or '').strip().rstrip('/')
    try:
        p = urlsplit(valeur)
        hote = (p.hostname or '').lower()
        _ = p.port
    except ValueError:
        raise Stop('adresse_fonoster_non_locale') from None
    if p.scheme not in ('http', 'https') or not hote or p.username or p.password or p.query or p.fragment:
        raise Stop('adresse_fonoster_non_locale')
    try:
        local = _reseau_local(ipaddress.ip_address(hote))
    except ValueError:
        local = hote in ('localhost',) + HOTES_LOCAUX
    if not local:
        raise Stop('adresse_fonoster_non_locale')
    return valeur


def valider_reglage(kind, value):
    """Contrôle des réglages du lot D1 (appelé par ``config567._validate``)."""
    if kind == 'reception_moteur':
        if value not in dict(MOTEURS):
            raise Stop('moteur_reception_invalide')
        return value
    if kind == 'fonoster_reconnaissance':
        if value not in dict(RECONNAISSANCES):
            raise Stop('reconnaissance_fonoster_invalide')
        return value
    if kind == 'fonoster_voix':
        if value not in VOIX_ACCUEIL:
            raise Stop('voix_fonoster_invalide')
        return value
    texte = str(value or '').strip()
    if kind == 'fonoster_adresse':
        return adresse_locale(texte) if texte else ''
    if kind == 'sip_hote':
        if not texte:
            return ''
        if len(texte) > 253 or not re.fullmatch(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,62}[A-Za-z0-9])?)*', texte):
            raise Stop('hote_sip_invalide')
        return texte.lower()
    raise Stop('reglage_texte_invalide')


def _cfg(desk):
    return desk.c.get('reception') or {}


def _secret(cfg, cle):
    try:
        return read_secret(cfg.get(cle) or '') if cfg.get(cle) else ''
    except (Stop, OSError):
        return ''


def masquer(numero):
    """Numéro pour un journal ou un écran d'état : les deux derniers chiffres seulement."""
    chiffres = re.sub(r'\D', '', str(numero or ''))
    if not chiffres:
        return ''
    return ('+' if str(numero).strip().startswith('+') else '') + '•' * max(0, len(chiffres) - 2) + chiffres[-2:]


# ================================================================================================ voix et reconnaissance
def externe_permis(desk):
    """(permis, motif) du service vocal externe : accord de l'administrateur, prestataire admis au registre, politique des données."""
    cfg = _cfg(desk)
    if not cfg.get('fonoster_vocal_externe_approuve'):
        return False, 'reconnaissance_externe_non_autorisee'
    from . import data_policy5689 as dp
    fiche = dp._fiche(desk.c.get('state_dir'), PRESTATAIRE_EXTERNE)
    if fiche is None or not fiche['admis']:
        return False, 'prestataire_non_admis'
    try:
        dp.exiger(desk.c, 'voix', PRESTATAIRE_EXTERNE, finalite=FINALITE, local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def _dictee_locale(desk):
    try:
        from .dictee56110 import audio_actif
        return bool(audio_actif(desk.c))
    except Exception:   # noqa: BLE001 — en cas de doute : clavier seulement
        return False


def reconnaissance(desk):
    """Mode d'écoute de la parole : ``locale``, ``fonoster`` (externe permis) ou ``clavier`` (touches seulement), avec le motif."""
    cfg = _cfg(desk)
    if not cfg.get('telephone_speech_enabled'):
        return 'clavier', ''
    if str(cfg.get('fonoster_reconnaissance') or 'locale') == 'fonoster':
        permis, motif = externe_permis(desk)
        return ('fonoster', '') if permis else ('clavier', motif)
    return ('locale', '') if _dictee_locale(desk) else ('clavier', 'reconnaissance_locale_absente')


def _voix_locale(desk):
    """Clé de la voix Piper utilisable pour l'accueil (installée, moteur présent), ou None."""
    try:
        from . import piper56118
        cle = str(_cfg(desk).get('fonoster_voix') or 'fr-femme')
        cle = cle if cle in VOIX_ACCUEIL else 'fr-femme'
        for c in (cle,) + tuple(x for x in VOIX_ACCUEIL if x != cle):
            if piper56118.moteur_present() and piper56118.installee(desk, c):
                return c
    except Exception:   # noqa: BLE001
        return None
    return None


def synthese(desk):
    """``locale`` (voix Piper du serveur), ``fonoster`` (externe permis) ou None (aucune voix : l'accueil ne peut pas répondre)."""
    if _voix_locale(desk):
        return 'locale'
    return 'fonoster' if externe_permis(desk)[0] else None


def notice(desk, mode):
    """Annonce du cabinet (réglage ``reception.speech_notice``) si elle existe, sinon le texte par défaut du mode d'écoute."""
    from .reception567 import notice as notice567
    texte = notice567(_cfg(desk))
    from .reception567 import DEFAULT_NOTICE
    if texte == DEFAULT_NOTICE:          # texte par défaut de Twilio : jamais lu par Fonoster (il nomme Twilio)
        return NOTICE_EXTERNE if mode == 'fonoster' else NOTICE_LOCALE
    return texte


def capacites(desk, base):
    """``reception567.capabilities`` quand le moteur est Fonoster : téléphone prêt avec le jeton et une voix ; mode d'écoute réel."""
    cfg = _cfg(desk)
    mode, _ = reconnaissance(desk)
    pret = bool(cfg.get('administrative_scope_approved') and cfg.get('telephone_enabled') and _secret(cfg, 'fonoster_jeton_file')
                and synthese(desk))
    return {**base, 'telephone': pret, 'moteur': 'fonoster', 'phone_conversation': 'administrative_dtmf_only' if mode == 'clavier' else 'administrative_speech',
            'speech_external': mode == 'fonoster', 'call_recording': False}


# ================================================================================================ signature
def signer(jeton, horodatage, corps):
    if isinstance(corps, str):
        corps = corps.encode('utf-8')
    return 'v1=' + hmac.new(jeton.encode('utf-8'), str(horodatage).encode('ascii') + b'.' + corps, hashlib.sha256).hexdigest()


def _son(jeton, texte):
    return hmac.new(jeton.encode('utf-8'), b'son|' + texte.encode('utf-8'), hashlib.sha256).hexdigest()[:32]


def _locale(env):
    from .garde5670 import client_ip
    try:
        ip = ipaddress.ip_address(client_ip(env))
    except ValueError:
        return False
    return _reseau_local(ip)


def _reseau_local(ip):
    if getattr(ip, 'ipv4_mapped', None):
        ip = ip.ipv4_mapped
    return any(ip.version == n.version and ip in n for n in RESEAUX_LOCAUX)


def _vu(signature, maintenant):
    """Rejeu : une signature n'est admise qu'une fois pendant la fenêtre (ensemble borné, entrées périmées retirées)."""
    with _VERROU:
        if signature in _VUS:
            return True
        if len(_VUS) >= MAX_VUS:
            for k in [k for k, t in _VUS.items() if t < maintenant - FENETRE]:
                del _VUS[k]
            if len(_VUS) >= MAX_VUS:
                _VUS.clear()
        _VUS[signature] = maintenant
        return False


def _verifier(cfg, env, raw):
    if not _locale(env):
        raise Stop('origine_fonoster_refusee')
    jeton = _secret(cfg, 'fonoster_jeton_file')
    if not jeton:
        raise Stop('jeton_fonoster_absent')
    horodatage = str(env.get('HTTP_X_AXIORHUB_HORODATAGE') or '')
    if not re.fullmatch(r'[0-9]{9,11}', horodatage):
        raise Stop('horodatage_fonoster_refuse')
    maintenant = time.time()
    if abs(maintenant - int(horodatage)) > FENETRE:
        raise Stop('horodatage_fonoster_refuse')
    recue = str(env.get('HTTP_X_AXIORHUB_SIGNATURE') or '')
    if not hmac.compare_digest(recue, signer(jeton, horodatage, raw)):
        raise Stop('signature_fonoster_refusee')
    if _vu(recue, maintenant):
        raise Stop('evenement_fonoster_rejoue')
    return jeton


def _reponse(jeton, data, status='200 OK'):
    corps = json.dumps(data, ensure_ascii=False)
    horodatage = str(int(time.time()))
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': corps, 'csp': "default-src 'none'",
            'headers': [('Cache-Control', 'no-store'), ('X-AxiorHub-Horodatage', horodatage),
                        ('X-AxiorHub-Signature', signer(jeton, horodatage, corps))] if jeton else [('Cache-Control', 'no-store')]}


# ================================================================================================ consignes vocales
class _Appel:
    """Contexte d'un événement : jeton (phrases signées), modes de voix et d'écoute, essai (aucune tâche créée)."""

    def __init__(self, desk, jeton, essai=False):
        self.desk, self.jeton, self.essai = desk, jeton, essai
        self.voix = synthese(desk)
        self.ecoute, self.motif_ecoute = reconnaissance(desk)
        if self.voix is None:
            raise Stop('voix_accueil_absente')

    def dire(self, texte):
        out = {'action': 'dire', 'texte': texte, 'voix': self.voix, 'langue': 'fr-FR'}
        if self.voix == 'locale':
            out['son'] = _son(self.jeton, texte)
        return out

    def clavier(self):
        """Accueil par touches (repli de la touche 0, ou faute de reconnaissance de la parole)."""
        from .reception567 import ANNOUNCEMENT
        return [{'action': 'ecouter', 'source': 'touches', 'chiffres': 1, 'delai': 8, 'suite': 'clavier', 'invite': self.dire(ANNOUNCEMENT)},
                self.dire(SANS_CHOIX), {'action': 'raccrocher'}]

    def parole(self, invite, suite, annonce=''):
        """Écoute de la parole ET des touches ; l'annonce, s'il y en a une, est lue en entier AVANT (hors de l'écoute)."""
        from .reception567 import HINTS
        ecoute = {'action': 'ecouter', 'source': 'parole_et_touches', 'chiffres': 1, 'delai': 6, 'duree_max': 20, 'suite': suite,
                  'reconnaissance': self.ecoute, 'indices': HINTS, 'invite': self.dire(invite)}
        if self.ecoute == 'locale':
            ecoute['audio'] = {'format': 'audio/wav', 'frequence': 16000, 'canaux': 1}
        return ([self.dire(annonce)] if annonce else []) + [ecoute, self.dire(RIEN_ENTENDU), {'action': 'raccrocher'}]

    def fin(self, texte):
        return [self.dire(texte), {'action': 'raccrocher'}]


def _texte(valeur, limite):
    return str(valeur or '').strip()[:limite] if isinstance(valeur, (str, int)) else ''


def _entendu(desk, ctx, data):
    """Parole de l'appelant : en mode local, l'AUDIO est transcrit ici (jamais conservé) ; en mode externe, le texte de Fonoster."""
    audio, parole = data.get('audio'), data.get('parole')
    if ctx.ecoute == 'locale':
        if parole:
            raise Stop('reconnaissance_externe_non_autorisee')       # un texte déjà transcrit ailleurs n'est pas « local »
        if not audio:
            return ''
        try:
            brut = base64.b64decode(str(audio), validate=True)
        except (binascii.Error, ValueError):
            raise Stop('audio_fonoster_invalide') from None
        if not brut or len(brut) > MAX_AUDIO or not brut.startswith(b'RIFF'):
            raise Stop('audio_fonoster_invalide')
        from .audio import dictate
        try:
            return str((dictate(desk.c, brut, 'audio/wav') or {}).get('text') or '').strip()[:500]
        except Stop as ex:                     # transcription impossible : traitée comme « rien compris », jamais une erreur pour l'appelant
            desk.audit('fonoster56119_transcription', {'erreur': str(ex).split(':')[0][:60]})
            return ''
    if ctx.ecoute == 'fonoster':
        if audio:
            raise Stop('audio_fonoster_invalide')
        return _texte(parole, 500)
    if audio or parole:
        raise Stop('reconnaissance_externe_non_autorisee')
    return ''


def _enregistrer(desk, ctx, appel, de, texte, label=''):
    if ctx.essai:
        return {'task_id': '', 'essai': True}
    from .reception567 import _record
    out = _record(desk, 'telephone', 'fonoster:' + appel, de, texte, label=label)
    desk.audit('fonoster56119_appel', {'appel': hashlib.sha256(appel.encode()).hexdigest()[:16], 'de': masquer(de), 'task_id': out['task_id'],
                                       'ecoute': ctx.ecoute, 'enregistrement': False})
    return out


def _derouler(desk, ctx, data):
    """Même logique que l'accueil Twilio : annonce, deux questions au plus, touche 0, motifs fermés, tâche relue."""
    from .reception567 import INTENT_LABELS, SPEECH_PROMPT, classify
    from .common import fold
    genre = data.get('type')
    appel, de = _texte(data.get('appel'), 200), _texte(data.get('de'), 32).replace(' ', '')
    if not _APPEL.fullmatch(appel):
        raise Stop('reference_accueil_invalide')
    if not re.fullmatch(r'\+?[0-9]{6,20}', de):
        raise Stop('numero_accueil_invalide')
    if genre == 'appel':
        if ctx.ecoute == 'clavier':
            return ctx.clavier()
        return ctx.parole(SPEECH_PROMPT, '1', annonce=notice(desk, ctx.ecoute))
    suite = _texte(data.get('suite'), 40)
    chiffres = _texte(data.get('chiffres'), 4)
    if not _SUITE.fullmatch(suite) or (chiffres and not re.fullmatch(r'[0-9*#]', chiffres)):
        raise Stop('etape_fonoster_invalide')
    if suite == 'clavier':
        if data.get('audio') or data.get('parole'):
            raise Stop('reconnaissance_externe_non_autorisee')
        if chiffres not in ('1', '2'):
            return ctx.fin(ACCUEIL_HUMAIN)
        _enregistrer(desk, ctx, appel, de, 'Rappel administratif demandé.' if chiffres == '1' else
                     'Demande administrative relative à la transmission d’un document. Aucun document consulté.')
        return ctx.fin(RAPPEL_ENREGISTRE)
    if chiffres == '0':
        return ctx.clavier()                                   # refus de la reconnaissance vocale, possible à chaque étape
    if ctx.ecoute == 'clavier':
        return ctx.clavier()                                   # reconnaissance retirée entre deux étapes : retour au clavier
    dit = _entendu(desk, ctx, data)
    if suite == '1':
        if not dit and not chiffres:
            return ctx.parole(PAS_COMPRIS, '1')
        intention = classify(dit, chiffres)
        return ctx.parole('Compris : ' + INTENT_LABELS[intention].lower() + '. Indiquez maintenant votre nom et, si vous le souhaitez, '
                          'la référence ou le nom du dossier concerné, puis patientez.', '2:' + intention)
    intention = suite.split(':', 1)[1]
    urgent = 'urgen' in fold(dit)
    label = INTENT_LABELS[intention] + (' — signalé urgent' if urgent else '')
    source = 'transcription locale' if ctx.ecoute == 'locale' else 'transcription par le prestataire vocal de Fonoster'
    texte = label + (' — propos de l’appelant (accueil automatisé avec IA ; ' + source + ', non vérifiée) : « ' + dit + ' »' if dit
                     else ' — sans précision (accueil automatisé avec IA).')
    _enregistrer(desk, ctx, appel, de, texte, label=label)
    return ctx.fin(MERCI)


def _ligne(cfg):
    """Paramètres de la ligne SIP pour le pont du serveur (réponse signée, locale, jamais journalisée ni affichée)."""
    return {'domaine': str(cfg.get('sip_domaine') or ''), 'proxy': str(cfg.get('sip_proxy') or ''),
            'identifiant': _secret(cfg, 'sip_identifiant_file'), 'mot_de_passe': _secret(cfg, 'sip_mot_de_passe_file'),
            'transport': 'udp', 'port': 5060}


def _traiter(desk, env, essai=False):
    cfg = _cfg(desk)
    if not cfg.get('telephone_enabled') or not cfg.get('administrative_scope_approved'):
        raise Stop('accueil_non_active')
    if moteur(cfg) != 'fonoster':
        raise Stop('accueil_moteur_autre')
    if env.get('REQUEST_METHOD') != 'POST':
        raise Stop('methode_refusee')
    try:
        longueur = int(env.get('CONTENT_LENGTH') or '0')
    except ValueError:
        raise Stop('evenement_fonoster_invalide') from None
    if not 1 <= longueur <= MAX_CORPS:
        raise Stop('requete_fonoster_trop_grande')
    raw = env['wsgi.input'].read(longueur)
    if len(raw) != longueur:
        raise Stop('evenement_fonoster_invalide')
    jeton = _verifier(cfg, env, raw)
    if str(env.get('CONTENT_TYPE') or '').split(';')[0].strip() != 'application/json':
        raise Stop('format_fonoster_invalide')
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError):
        raise Stop('evenement_fonoster_invalide') from None
    if not isinstance(data, dict):
        raise Stop('evenement_fonoster_invalide')
    if data.get('version') != VERSION_CONTRAT:
        raise Stop('version_contrat_fonoster')
    genre = data.get('type')
    if genre == 'enregistrement' or data.get('enregistrement') or data.get('enregistrer'):
        raise Stop('enregistrement_refuse')
    if genre == 'ligne':
        return jeton, {'version': VERSION_CONTRAT, 'ligne': _ligne(cfg), 'enregistrement': False}
    if genre == 'fin':
        return jeton, {'version': VERSION_CONTRAT, 'ok': True, 'enregistrement': False}
    if genre == 'son':
        texte = _texte(data.get('texte'), 2000)
        if not texte or not hmac.compare_digest(str(data.get('son') or ''), _son(jeton, texte)):
            raise Stop('son_fonoster_refuse')
        cle = _voix_locale(desk)
        if cle is None:
            raise Stop('voix_accueil_absente')
        from .piper56118 import synthetiser
        wav = synthetiser(desk, texte, cle)
        horodatage = str(int(time.time()))
        return jeton, {'status': '200 OK', 'kind': 'audio/wav', 'body': wav, 'csp': "default-src 'none'",
                       'headers': [('Cache-Control', 'no-store'), ('X-AxiorHub-Horodatage', horodatage),
                                   ('X-AxiorHub-Signature', signer(jeton, horodatage, wav))]}
    if genre not in ('appel', 'saisie'):
        raise Stop('evenement_fonoster_inconnu')
    ctx = _Appel(desk, jeton, essai=essai)
    return jeton, {'version': VERSION_CONTRAT, 'appel': _texte(data.get('appel'), 200), 'enregistrement': False,
                   'actions': _derouler(desk, ctx, data)}


def webhook(desk, env):
    """Route publique ``POST /reception56119/fonoster`` : réponse toujours lisible (JSON, message de la table), jamais une erreur brute."""
    from .reception567 import SCHEMA
    desk.db.executescript(SCHEMA)
    try:
        jeton, out = _traiter(desk, env)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = ('403 Forbidden' if code in REFUS_ACCES else '503 Service Unavailable' if code in ('accueil_non_active', 'accueil_moteur_autre', 'voix_accueil_absente')
                  else '405 Method Not Allowed' if code == 'methode_refusee' else '400 Bad Request')
        return _reponse('', {'error': code, 'message': message(code)}, statut)
    if 'kind' in out:
        return out
    return _reponse(jeton, out)


# ================================================================================================ écran : état et appel d'essai
def _inscrire_registre(desk, acteur):
    """Fiches du registre des prestataires (jamais admises d'office) : Fonoster sur le serveur du cabinet, et le service vocal externe."""
    from . import data_policy5689 as dp
    cfg = _cfg(desk)
    fiches = [(PRESTATAIRE_LOCAL, {'nom': 'Fonoster (serveur du cabinet)', 'nature': 'auto_heberge', 'region_inference': dp.REGION_CABINET,
                                   'hote': (urlsplit(str(cfg.get('fonoster_adresse') or '')).hostname or '')})]
    if cfg.get('fonoster_vocal_externe_approuve'):
        fiches.append((PRESTATAIRE_EXTERNE, {'nom': 'Service vocal externe configuré dans Fonoster', 'nature': 'prestataire'}))
    for ident, champs in fiches:
        if dp._fiche(desk.c.get('state_dir'), ident) is None:
            try:
                dp.enregistrer_prestataire(desk, {'id': ident, 'admis': False, **champs}, acteur)
            except Stop:
                pass


def sonder(desk):
    """État de Fonoster : joignable (une réponse HTTP, même une erreur) ou non joignable. Adresse locale seulement ; journal des échanges."""
    from .common import HTTP
    from . import data_policy5689 as dp, echanges56118
    adresse = str(_cfg(desk).get('fonoster_adresse') or '')
    if not adresse:
        raise Stop('adresse_fonoster_absente')
    adresse = adresse_locale(adresse)
    dp.exiger(desk.c, 'voix', PRESTATAIRE_LOCAL, finalite='etat_fonoster', local=True)
    ech = echanges56118.ouvrir(desk.c, 'service', PRESTATAIRE_LOCAL, hote_=urlsplit(adresse).hostname or '', local=True, categories=('requete',))
    erreur = None
    try:
        HTTP(adresse, local_only=True, local_hosts=HOTES_LOCAUX, timeout=3).request('GET', adresse + '/', limit=65536)
        joignable = True
    except Stop as ex:
        joignable = str(ex).startswith('http_')     # une réponse d'erreur prouve que le service répond
        erreur = None if joignable else ex
    if ech is not None:
        ech.issue(erreur, envoye=True)
    return joignable


def etat(desk, acteur='', verifier=True):
    cfg = _cfg(desk)
    mode, motif = reconnaissance(desk)
    voix = synthese(desk)
    out = {'moteur': moteur(cfg), 'jeton': bool(_secret(cfg, 'fonoster_jeton_file')),
           'ligne_sip': {'domaine': bool(cfg.get('sip_domaine')), 'identifiant': bool(_secret(cfg, 'sip_identifiant_file')),
                         'mot_de_passe': bool(_secret(cfg, 'sip_mot_de_passe_file'))},
           'reconnaissance': mode, 'reconnaissance_motif': message(motif) if motif else '', 'voix': voix,
           'adresse': str(cfg.get('fonoster_adresse') or ''), 'joignable': None, 'enregistrement': False,
           'annonce_twilio': moteur(cfg) == 'fonoster' and 'twilio' in notice(desk, mode).casefold()}
    if verifier:
        _inscrire_registre(desk, acteur)
        try:
            out['joignable'] = sonder(desk)
            out['message'] = ('Fonoster est joignable à l’adresse locale indiquée.' if out['joignable']
                              else 'Fonoster n’est pas joignable à l’adresse locale indiquée : vérifiez qu’il est démarré sur le serveur.')
        except Stop as ex:
            out['joignable'] = False
            out['message'] = message(ex)
    return out


def _requete_interne(jeton, data, adresse='127.0.0.1'):
    import io
    raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
    horodatage = str(int(time.time()))
    return {'REQUEST_METHOD': 'POST', 'CONTENT_TYPE': 'application/json', 'CONTENT_LENGTH': str(len(raw)), 'wsgi.input': io.BytesIO(raw),
            'REMOTE_ADDR': adresse, 'HTTP_X_AXIORHUB_HORODATAGE': horodatage,
            'HTTP_X_AXIORHUB_SIGNATURE': signer(jeton, horodatage, raw)}


def essai(desk, acteur=''):
    """« Appel d'essai » : appel SIMULÉ depuis un numéro fictif du banc, par le même chemin signé que Fonoster (aucun appel réel, aucune
    tâche créée, aucun enregistrement). Étapes : annonce avant toute écoute, touche 0 → clavier, touche 1 → demande prise, jeton refusé."""
    cfg = _cfg(desk)
    if moteur(cfg) != 'fonoster':
        raise Stop('accueil_moteur_autre')
    jeton = _secret(cfg, 'fonoster_jeton_file')
    if not jeton:
        raise Stop('jeton_fonoster_absent')
    appel = 'essai-' + secrets.token_hex(8)
    etapes = []

    def evenement(data, cle=jeton):
        return _traiter(desk, _requete_interne(cle, {'version': VERSION_CONTRAT, 'appel': appel, 'de': NUMERO_BANC, **data}), essai=True)[1]

    def noter(libelle, ok):
        etapes.append({'libelle': libelle, 'ok': bool(ok)})
        return ok
    reponses = [evenement({'type': 'appel'})]
    actions = reponses[0]['actions']
    premier = next((i for i, a in enumerate(actions) if a['action'] == 'ecouter'), -1)
    parole = premier >= 0 and actions[premier]['source'] == 'parole_et_touches'
    if parole:
        noter('Annonce lue en entier avant toute écoute de la parole', premier >= 1 and actions[0]['action'] == 'dire')
        reponses.append(evenement({'type': 'saisie', 'suite': '1', 'chiffres': '0'}))
        noter('Touche 0 : retour à l’accueil par touches', reponses[-1]['actions'][0]['source'] == 'touches')
    else:
        noter('Accueil par touches (reconnaissance de la parole non active)', premier == 0 and actions[0]['source'] == 'touches')
    reponses.append(evenement({'type': 'saisie', 'suite': 'clavier', 'chiffres': '1'}))
    noter('Touche 1 : demande de rappel prise (essai : aucune tâche créée)', reponses[-1]['actions'][-1]['action'] == 'raccrocher')
    noter('Aucune consigne d’enregistrement', all(r['enregistrement'] is False and all(a['action'] in ('dire', 'ecouter', 'raccrocher') for a in r['actions'])
                                                    for r in reponses))
    try:
        evenement({'type': 'appel'}, cle='jeton-errone-' + secrets.token_hex(4))
        noter('Jeton erroné refusé', False)
    except Stop as ex:
        noter('Jeton erroné refusé', str(ex) == 'signature_fonoster_refusee')
    ok = all(x['ok'] for x in etapes)
    desk.audit('fonoster56119_essai', {'ok': ok, 'de': masquer(NUMERO_BANC), 'etapes': len(etapes)})
    return {'ok': ok, 'numero': masquer(NUMERO_BANC), 'etapes': etapes, 'ecoute': 'parole' if parole else 'touches',
            'message': ('Appel d’essai simulé réussi : aucun appel réel, aucune tâche créée, aucun enregistrement.' if ok
                        else 'Appel d’essai simulé : une étape a échoué (détail ci-dessous).')}


# ================================================================================================ API de l'écran
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return method == 'POST' and reste in ECRITURES and role == 'administrateur'


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur, role = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if reste not in ECRITURES or method != 'POST':
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = 5000
        if longueur > 4000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        check_post(env, auth)
        if reste == 'etat':
            return _json(etat(desk, acteur))
        return _json(essai(desk, acteur))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


def section_html(desk, prefix, role=''):
    """Paramètres › Connexions › « Accueil administratif : moteur téléphonique » (aucun appel à Fonoster au rendu)."""
    intro = ('<p class="ax-muted"><strong>%s</strong> Twilio reste le moteur par défaut et le repli. Avec Fonoster, l’accueil tourne sur le serveur du cabinet : '
             'la parole est transcrite par la dictée du cabinet et lue par une voix installée sur le serveur ; aucun appel n’est enregistré. '
             'Choisissez le moteur et saisissez la ligne SIP dans « Accueil administratif » ci-dessus (les identifiants SIP sont rangés au coffre '
             'et ne sont jamais affichés).</p>' % e(TEXTE_ECRAN))
    if role != 'administrateur':
        return ('<section class="ax-card f119" id="fonoster56119"><h2>Accueil administratif : moteur téléphonique</h2>%s'
                '<p class="ax-alert" role="status">Réservé à l’administrateur.</p></section>' % intro)
    cfg = _cfg(desk)
    choisi = dict(MOTEURS)[moteur(cfg)]
    jeton = 'enregistré' if _secret(cfg, 'fonoster_jeton_file') else 'non enregistré'
    sip = all((cfg.get('sip_domaine'), _secret(cfg, 'sip_identifiant_file'), _secret(cfg, 'sip_mot_de_passe_file')))
    lignes = (('Moteur choisi', choisi), ('Jeton de liaison', jeton), ('Ligne SIP', 'renseignée' if sip else 'à renseigner'),
              ('État de Fonoster', 'non vérifié'))
    tableau = ''.join('<tr><th scope="row">%s</th><td%s>%s</td></tr>' % (e(a), ' id="f119-joignable" data-etat="inconnu"' if a == 'État de Fonoster' else '',
                                                                       e(b)) for a, b in lignes)
    return ('<section class="ax-card f119" id="fonoster56119"><h2>Accueil administratif : moteur téléphonique</h2>%s'
            '<div class="table"><table class="f119-etat"><tbody>%s</tbody></table></div>'
            '<p class="p5621-links"><button type="button" class="ax-btn ghost" data-f119="etat">Vérifier l’état de Fonoster</button> '
            '<button type="button" class="ax-btn" data-f119="essai">Appel d’essai</button></p>'
            '<p class="ax-muted">L’appel d’essai est simulé depuis un numéro fictif du banc (%s) : aucun appel réel, aucune tâche créée.</p>'
            '<div id="f119-resultat" aria-live="polite"></div><script defer src="%s"></script></section>'
            ) % (intro, tableau, e(masquer(NUMERO_BANC)), e(prefix + '/static/v56119-fonoster.js', quote=True))

"""5.6.124 (lot 6) : client de Speakr pour la page « Réunions » — Speakr installé sur le serveur du cabinet, joint sur la BOUCLE LOCALE
seulement (``127.0.0.1`` ou ``::1``) ; AxiorHub est son seul client.

- **Configuration** : adresse lue dans l'état écrit par le lanceur root (``speakr_serveur56124.lire_etat`` : Speakr installé ET configuré),
  clé d'API lue au coffre (``vault567``, ``common.read_secret``), jamais affichée ni rendue par une route. Toute autre adresse que la boucle
  locale est refusée (``speakr_adresse_non_locale``), avant toute connexion. Sans Speakr configuré : ``configuration`` rend ``None`` et la page
  « Réunions » garde la transcription locale d'AxiorHub.
- **Appels** (API REST v1 de Speakr, documentation publique ``murtaza-nasir.github.io/speakr/user-guide/api-reference/``, relue le
  2026-12-18) : ``GET /api/v1/capabilities`` (test de la clé), ``POST /api/v1/recordings/upload`` (multipart : ``file``, ``title``,
  ``language``, ``idempotency_key``), ``GET /api/v1/recordings/{id}/status``, ``GET /api/v1/recordings/{id}/transcript?format=json``
  (segments : ``speaker_label``/``speaker``, ``start_time``, ``end_time``, ``text``), ``DELETE /api/v1/recordings/{id}`` (copie retirée de
  Speakr une fois la transcription rapatriée). En-tête ``Authorization: Bearer``. Client HTTP commun (``common.HTTP``, ``local_only``) ;
  ``HTTP_FABRIQUE`` permet aux essais de viser un faux Speakr local.
- **Données** : l'audio de la réunion part vers Speakr de la boucle locale (même serveur), jamais vers un prestataire ; le titre envoyé est
  neutre (« Réunion AxiorHub » et un identifiant), sans nom de client ni de dossier.
"""
import json
from pathlib import Path
import re
import secrets
import struct
import urllib.parse

from .common import Stop

COFFRE = 'speakr56124'
CLE_API, JETON_HF = 'cle_api', 'jeton_hf'
CLE_ESSAI = 'speakr56124:essai'
HTTP_FABRIQUE = None          # essais : fabrique d'un client HTTP vers un faux Speakr local
DELAI_HTTP = 120
LIMITE_REPONSE = 40_000_000
STATUTS_PRETS = ('COMPLETED', 'SUMMARIZING')
STATUTS_ECHEC = ('FAILED',)
HOTES_LOCAUX = ('127.0.0.1', '::1', 'localhost')
JETON_HF_RE = re.compile(r'^hf_[A-Za-z0-9]{20,80}$')


# ------------------------------------------------------------------------------------------------ coffre (jamais rendu)
def chemin_coffre(desk, nom):
    if nom not in (CLE_API, JETON_HF):
        raise Stop('parametre_invalide')
    return Path(str(desk.c['state_dir'])) / 'vault' / COFFRE / (nom + '.secret')


def ranger_secret(desk, nom, valeur):
    """Écrit le secret au coffre chiffré ; ne rend que le chemin (jamais la valeur)."""
    from .vault567 import write
    return write(chemin_coffre(desk, nom), valeur)


def secret_present(desk, nom):
    return chemin_coffre(desk, nom).is_file()


def _lire_secret(desk, nom):
    from .common import read_secret
    p = chemin_coffre(desk, nom)
    if not p.is_file():
        return ''
    try:
        return read_secret(p)
    except Stop:
        return ''


# ------------------------------------------------------------------------------------------------ adresse : boucle locale seulement
def adresse_locale(adresse):
    """``http://127.0.0.1:<port>`` (ou ``[::1]``, ``localhost``), sans chemin, identifiant, paramètre ni fragment ; sinon refus."""
    v = str(adresse or '').strip().rstrip('/')
    try:
        p = urllib.parse.urlsplit(v)
        port = p.port
    except ValueError:
        raise Stop('speakr_adresse_non_locale') from None
    if (p.scheme != 'http' or p.hostname not in HOTES_LOCAUX or not port or p.username or p.password or p.query or p.fragment
            or p.path not in ('', '/')):
        raise Stop('speakr_adresse_non_locale')
    return v


def configuration(desk):
    """``{'adresse', 'cle'}`` si Speakr est installé, configuré et relié (clé au coffre) ; ``None`` sinon (transcription locale gardée)."""
    from . import speakr_serveur56124 as SS
    try:
        etat = SS.lire_etat(desk)
    except Stop:
        return None
    if not etat.get('installe') or not etat.get('configure') or not etat.get('adresse'):
        return None
    cle = _lire_secret(desk, CLE_API)
    if not cle:
        return None
    try:
        return {'adresse': adresse_locale(etat['adresse']), 'cle': cle}
    except Stop:
        return None


def actif(desk):
    return configuration(desk) is not None


def _client(conf):
    adresse = adresse_locale(conf.get('adresse'))
    if HTTP_FABRIQUE is not None:
        h = HTTP_FABRIQUE(adresse)
    else:
        from .common import HTTP
        h = HTTP(adresse, local_only=True, timeout=DELAI_HTTP)
    h.headers['Authorization'] = 'Bearer ' + str(conf.get('cle') or '')
    return h, adresse


def _json(brut):
    try:
        data = json.loads(brut or b'{}')
    except (ValueError, UnicodeError):
        raise Stop('speakr_reponse_invalide') from None
    if not isinstance(data, dict):
        raise Stop('speakr_reponse_invalide')
    return data


def _appel(conf, methode, chemin, data=None, entetes=None):
    h, adresse = _client(conf)
    try:
        return _json(h.request(methode, adresse + chemin, data, dict(entetes or {}, Accept='application/json'), LIMITE_REPONSE))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('http_401', 'http_403'):
            raise Stop('speakr_cle_refusee') from None
        if code in ('connexion_http_indisponible', 'delai_http_depasse'):
            raise Stop('speakr_injoignable') from None
        raise


# ------------------------------------------------------------------------------------------------ envoi (multipart en flux)
class CorpsMultipart:
    """Corps ``multipart/form-data`` lu par morceaux : champs texte, puis le fichier WAV (jamais chargé entier en mémoire)."""

    def __init__(self, champs, nom_fichier, chemin):
        self.limite = 'axiorhub-' + secrets.token_hex(12)
        tete = b''.join(('--%s\r\nContent-Disposition: form-data; name="%s"\r\n\r\n%s\r\n' % (self.limite, k, v)).encode('utf-8')
                        for k, v in champs.items())
        tete += ('--%s\r\nContent-Disposition: form-data; name="file"; filename="%s"\r\nContent-Type: audio/wav\r\n\r\n'
                 % (self.limite, nom_fichier)).encode('utf-8')
        self._parties = [tete, Path(chemin), ('\r\n--%s--\r\n' % self.limite).encode('ascii')]
        self.taille = len(tete) + Path(chemin).stat().st_size + len(self._parties[2])
        self._i, self._f = 0, None

    @property
    def type(self):
        return 'multipart/form-data; boundary=' + self.limite

    def read(self, n=-1):
        n = 65536 if n is None or n < 0 else n
        while self._i < len(self._parties):
            partie = self._parties[self._i]
            if isinstance(partie, Path):
                if self._f is None:
                    self._f = open(partie, 'rb')
                bloc = self._f.read(n)
                if bloc:
                    return bloc
                self._f.close()
                self._f = None
            else:
                self._parties[self._i] = b''
                if partie:
                    return partie
            self._i += 1
        return b''

    def close(self):
        if self._f is not None:
            self._f.close()
            self._f = None


def envoyer(conf, chemin_wav, ident, langue='fr', cle=None):
    """Enregistrement WAV envoyé au Speakr local ; ``idempotency_key`` (réunion et révision) : un envoi repris après une coupure ne crée pas
    de doublon, une reprise demandée (nouvelle révision) envoie de nouveau. Rend l'identifiant de l'enregistrement chez Speakr."""
    cle = re.sub(r'[^A-Za-z0-9_-]', '', str(cle or ident))[:80]
    corps = CorpsMultipart({'title': 'Réunion AxiorHub %s' % str(ident)[:12], 'language': langue, 'idempotency_key': 'axiorhub-%s' % cle},
                           'reunion.wav', chemin_wav)
    try:
        data = _appel(conf, 'POST', '/api/v1/recordings/upload', corps, {'Content-Type': corps.type, 'Content-Length': str(corps.taille)})
    finally:
        corps.close()
    rid = data.get('id')
    if not isinstance(rid, (int, str)) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', str(rid)):
        raise Stop('speakr_reponse_invalide')
    return str(rid)


def statut(conf, rid):
    data = _appel(conf, 'GET', '/api/v1/recordings/%s/status' % _rid(rid))
    return {'statut': str(data.get('status') or '').upper(), 'progression': data.get('progress'), 'erreur': str(data.get('error_message') or '')[:300]}


def transcription(conf, rid):
    return _appel(conf, 'GET', '/api/v1/recordings/%s/transcript?format=json' % _rid(rid))


def supprimer(conf, rid):
    """Copie de l'enregistrement retirée de Speakr (l'audio et la transcription restent dans AxiorHub). Échec sans effet sur la réunion."""
    try:
        _appel(conf, 'DELETE', '/api/v1/recordings/%s' % _rid(rid))
        return True
    except Stop:
        return False


def tester(conf):
    """Clé reconnue par le Speakr local : rend sa version (``GET /api/v1/capabilities``)."""
    data = _appel(conf, 'GET', '/api/v1/capabilities')
    return {'ok': True, 'version': str(data.get('speakr_version') or '')[:40]}


def _rid(rid):
    rid = str(rid or '')
    if not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', rid):
        raise Stop('speakr_reponse_invalide')
    return rid


# ------------------------------------------------------------------------------------------------ audio et segments
def wav_concatene(morceaux, cible):
    """Morceaux WAV 16 kHz mono (rangés par rang) mis bout à bout dans ``cible`` ; rend la table des décalages
    ``[(debut_concatene_ms, fin_concatene_ms, debut_reunion_ms)]`` pour replacer les segments de Speakr sur l'horloge de la réunion."""
    from .dictee56110 import TAUX, lire_wav
    cible = Path(cible)
    decalages, total = [], 0
    tmp = cible.with_name(cible.name + '.part')
    with open(tmp, 'wb') as f:
        f.write(b'\0' * 44)
        for debut_ms, chemin in morceaux:
            pcm = lire_wav(Path(chemin).read_bytes())
            duree = len(pcm) * 1000 // (2 * TAUX)
            decalages.append((total, total + duree, int(debut_ms)))
            total += duree
            f.write(pcm)
        taille = f.tell() - 44
        f.seek(0)
        f.write(b'RIFF' + struct.pack('<I', 36 + taille) + b'WAVEfmt ' + struct.pack('<IHHIIHH', 16, 1, 1, TAUX, TAUX * 2, 2, 16) +
                b'data' + struct.pack('<I', taille))
    tmp.replace(cible)
    return decalages


def _vers_reunion(t_ms, decalages):
    for debut, fin, reel in decalages:
        if debut <= t_ms < fin or (t_ms == fin and (debut, fin, reel) == decalages[-1]):
            return reel + (t_ms - debut)
    return (decalages[-1][2] + (t_ms - decalages[-1][0])) if decalages else t_ms


def _secondes(v):
    try:
        return max(0, int(round(float(v) * 1000)))
    except (TypeError, ValueError):
        return 0


def segments(reponse, decalages):
    """Segments de Speakr → ``[[debut_ms, fin_ms, etiquette, texte]]`` sur l'horloge de la réunion. Transcription sans intervenants
    (``kind: plain``) : un seul segment, étiquette vide."""
    out = []
    for s in (reponse.get('segments') if isinstance(reponse.get('segments'), list) else [])[:50_000]:
        if not isinstance(s, dict):
            continue
        texte = re.sub(r'[\x00-\x08\x0b-\x1f]', '', str(s.get('text') or s.get('sentence') or '')).strip()[:4000]
        if not texte:
            continue
        etiquette = re.sub(r'[^\w .\'-]', '', str(s.get('speaker_label') or s.get('speaker') or ''))[:40].strip()
        out.append([_vers_reunion(_secondes(s.get('start_time')), decalages), _vers_reunion(_secondes(s.get('end_time')), decalages), etiquette, texte])
    if not out and str(reponse.get('raw') or '').strip():
        out.append([decalages[0][2] if decalages else 0, 0, '', str(reponse['raw']).strip()[:400_000]])
    return out


def noms_par_defaut(segs):
    """« Intervenant 1 », « Intervenant 2 »… dans l'ordre de première prise de parole."""
    ordre = []
    for s in segs:
        if s[2] and s[2] not in ordre:
            ordre.append(s[2])
    return {etiquette: 'Intervenant %d' % (i + 1) for i, etiquette in enumerate(ordre)}


# ------------------------------------------------------------------------------------------------ essai sur un enregistrement FICTIF
def wav_fictif(secondes=4):
    """Enregistrement fictif (deux tonalités alternées, aucune voix réelle) pour l'essai de bout en bout."""
    import math
    from .dictee56110 import TAUX, wav
    n = int(secondes * TAUX)
    pcm = b''.join(struct.pack('<h', int(6000 * math.sin(2 * math.pi * (330 if (i // TAUX) % 2 else 523) * i / TAUX))) for i in range(n))
    return wav(pcm)


def lancer_essai(desk, acteur=''):
    conf = configuration(desk)
    if conf is None:
        raise Stop('speakr_non_configure')
    dossier = Path(str(desk.c['state_dir'])) / 'speakr56124-essai'
    dossier.mkdir(parents=True, exist_ok=True)
    chemin = dossier / 'essai-fictif.wav'
    chemin.write_bytes(wav_fictif())
    try:
        rid = envoyer(conf, chemin, 'essai-' + secrets.token_hex(4))
    finally:
        chemin.unlink(missing_ok=True)
    desk.setting(CLE_ESSAI, {'id': rid, 'le': desk.now()})
    desk.audit('speakr56124_essai', {'par': str(acteur)[:120]})
    return {'ok': True, 'message': 'Essai lancé sur un enregistrement fictif (aucune voix réelle). Cliquez sur « Voir le résultat de l’essai » '
                                   'dans une minute.'}


def resultat_essai(desk):
    conf = configuration(desk)
    essai = desk.settings(CLE_ESSAI, None)
    if conf is None:
        raise Stop('speakr_non_configure')
    if not isinstance(essai, dict) or not essai.get('id'):
        raise Stop('speakr_aucun_essai')
    st = statut(conf, essai['id'])
    if st['statut'] in STATUTS_ECHEC:
        supprimer(conf, essai['id'])
        desk.setting(CLE_ESSAI, None)
        return {'ok': False, 'message': 'Essai en échec dans Speakr : %s' % (st['erreur'] or 'voir le journal de Speakr.')}
    if st['statut'] not in STATUTS_PRETS:
        return {'ok': True, 'noreload': True, 'message': 'Essai en cours dans Speakr (%s) : réessayez dans un moment.' % (st['statut'].lower() or 'en file')}
    segs = segments(transcription(conf, essai['id']), [(0, 10 ** 9, 0)])
    supprimer(conf, essai['id'])
    desk.setting(CLE_ESSAI, None)
    return {'ok': True, 'message': 'Essai réussi : Speakr a traité l’enregistrement fictif (%d segment(s), %d intervenant(s) distingué(s)) ; la copie '
                                   'de l’essai a été retirée de Speakr.' % (len(segs), len(noms_par_defaut(segs)))}

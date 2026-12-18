"""5.6.113 (lot 10) : « Traduction en direct (essai) » — PolyTalk CE (PolyTalkIO/polytalk, AGPL-3.0), essai encadré (décision 11).

Conception retenue (la plus simple qui reste sûre, voir docs/POLYTALK-ESSAI.md) :
- **PolyTalk n'est jamais exposé** : il écoute sur 127.0.0.1 seulement (``install-polytalk.py``, commande d'administration en root, jamais
  depuis l'interface web) et n'a AUCUNE authentification propre. Le navigateur ne lui parle jamais : AxiorHub est son seul client.
- **Pas de WebSocket entre le navigateur et le serveur** : le serveur d'AxiorHub (waitress) ne sait pas en servir, et un passage direct par
  Apache contournerait l'authentification d'AxiorHub. Le navigateur envoie chaque phrase (WAV 16 kHz mono, 15 s au plus) par une requête
  authentifiée (session, rôle, CSRF) ; AxiorHub ouvre alors, sur 127.0.0.1, la WebSocket de PolyTalk (``/api/ws/translate``), envoie l'audio
  en PCM 16 bits, puis ``{"type": "end"}``, et rend la transcription et la traduction. Latence : une phrase à la fois (essai, pas un
  interprète). La voix de synthèse de PolyTalk n'est pas relayée : l'affichage est bilingue, en texte.
- **Désactivé par défaut** : la page et ses routes n'existent que si l'administrateur l'a activée (Paramètres › IA et automatisations) et
  que l'installation est présente (``/etc/axiorhub-mail-agent/polytalk.json``). Avertissement permanent dans la page.
- **Données** : la traduction passe par le modèle local (Ollama), réglé par l'installation ; aucune donnée ne part ailleurs. Les phrases de la
  séance sont gardées pour la personne jusqu'à « Enregistrer la trace bilingue dans le dossier » (document Word par ``notes5666.deposit``,
  dossier relu, sans doublon) ou « Effacer la séance » (décisions de l'utilisateur). Durée indicative 24 h : au-delà, elles sont signalées
  « à examiner » à l'administrateur (Données et conservation) et ne sont jamais effacées seules, sauf si l'administrateur a coché
  « Purger automatiquement à l'échéance » pour la catégorie « traduction ».
- 5.6.124 (lot 5) : installation « par boutons » sur le serveur installé par paquet (``polytalk_serveur56124`` : demande déposée pour un
  lanceur root, liste fermée ; « Bientôt disponible » tant qu'il n'est pas qualifié) ; « Tester une phrase » (administrateur, rien n'est gardé).
"""
import base64
import binascii
from datetime import datetime, timedelta, timezone
import hashlib
from html import escape as e
import json
import os
from pathlib import Path
import re
import secrets
import socket
import struct
import time
from urllib.parse import urlencode

from .common import Stop

PREFIXE = 'm56113/traduction/'
LECTURES = ('seance',)
ECRITURES = ('phrase', 'ranger', 'effacer')
ADMIN = ('reglage', 'tester', 'installation/demander', 'installation/annuler', 'installation/etat')   # 5.6.124 (lot 5) : installation par boutons
ROLES = ('administrateur', 'avocat', 'assistant')
CLE_REGLAGE = 'traduction56113:reglage'
ETAT_DEFAUT = '/etc/axiorhub-mail-agent/polytalk.json'
LANGUES = {'fr': 'français', 'en': 'anglais', 'de': 'allemand', 'es': 'espagnol', 'it': 'italien', 'pt': 'portugais', 'nl': 'néerlandais',
           'pl': 'polonais', 'ro': 'roumain', 'cs': 'tchèque', 'da': 'danois', 'fi': 'finnois', 'sv': 'suédois'}
AVERTISSEMENT = 'Traduction automatique : elle ne remplace pas un interprète ; vérifiez chaque phrase.'
MAX_PHRASE_S = 15
MAX_CORPS = 700_000
MAX_POST = 20_000
DELAI_S = 30
GARDE_H = 24   # durée indicative (heures) de la catégorie « traduction » de Données et conservation ; jamais un effacement seul
ID = re.compile(r'^[a-f0-9]{24}$')
CLE = re.compile(r'^[A-Za-z0-9_-]{8,80}$')
GUID = '258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
SCHEMA = '''
CREATE TABLE IF NOT EXISTS traduction56113_lignes(id INTEGER PRIMARY KEY, seance TEXT NOT NULL, owner TEXT NOT NULL, source TEXT NOT NULL, cible TEXT NOT NULL,
  texte TEXT NOT NULL, traduction TEXT NOT NULL, created TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS traduction56113_seance ON traduction56113_lignes(owner, seance, id);
CREATE TABLE IF NOT EXISTS traduction56113_rangements(seance TEXT PRIMARY KEY, owner TEXT NOT NULL, matter TEXT NOT NULL, chemin TEXT NOT NULL DEFAULT '',
  empreinte TEXT NOT NULL DEFAULT '', emplacement TEXT NOT NULL DEFAULT '', created TEXT NOT NULL);
'''
EXPORT = (('reunions', 'traductions_rangees', 'traduction56113_rangements', 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = (('traduction56113_lignes', 'phrases de séance avant rangement (durée indicative 24 h, signalées à examiner ; la trace rangée est un document du dossier)'),)
MESSAGES = {'participants_non_informes': 'Cochez « Les participants ont été informés de l’enregistrement » avant de lancer la séance.',
    'introuvable': 'Page introuvable.', 'inactive': 'La traduction en direct (essai) n’est pas activée.',
    'non_installe': 'PolyTalk n’est pas installé sur ce serveur (commande d’administration install-polytalk.py).',
    'langue_inconnue': 'Langue non proposée.', 'langues_identiques': 'Choisissez deux langues différentes.',
    'phrase_invalide': 'Audio refusé : WAV 16 kHz mono de 15 secondes au plus.', 'seance_vide': 'Aucune phrase à enregistrer dans cette séance.',
    'polytalk_injoignable': 'Le service de traduction ne répond pas sur ce serveur.', 'polytalk_erreur': 'Le service de traduction a refusé cette phrase.',
    'polytalk_delai': 'Le service de traduction a mis trop de temps à répondre.', 'dossier_inconnu': 'Dossier introuvable, ou vous n’y avez pas accès.',
    'role_insuffisant': 'Réglage réservé à l’administrateur du cabinet.', 'conflit_de_revision': 'Le réglage a changé entre-temps : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.', 'requete_trop_longue': 'Envoi trop volumineux.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.', 'json_requis': 'Requête invalide.', 'json_invalide': 'Requête invalide.',
    'objet_json_requis': 'Requête invalide.'}
STATUTS = {'introuvable': '404 Not Found', 'inactive': '404 Not Found', 'dossier_inconnu': '404 Not Found', 'role_insuffisant': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'conflit_de_revision': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large',
           'polytalk_injoignable': '503 Service Unavailable', 'polytalk_delai': '504 Gateway Timeout', 'non_installe': '503 Service Unavailable'}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def ensure_schema(desk):
    noms = re.findall(r'CREATE\s+(?:TABLE|INDEX)\s+IF\s+NOT\s+EXISTS\s+(\w+)', SCHEMA)
    existants = {r[0] for r in desk.db.execute('SELECT name FROM sqlite_master')}
    if any(n not in existants for n in noms):
        if desk.db.in_transaction:
            desk.db.commit()
        desk.db.executescript(SCHEMA)


# ------------------------------------------------------------------------------------------------ installation et réglage
def chemin_etat():
    return Path(os.environ.get('AXIORHUB_POLYTALK_ETAT') or ETAT_DEFAUT)


def installation():
    """État écrit par ``install-polytalk.py`` (root) : {'port', 'revision', 'installe_le'} ; absent ou abîmé : None."""
    try:
        data = json.loads(chemin_etat().read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    port = data.get('port') if isinstance(data, dict) else None
    if type(port) is not int or not 1024 <= port <= 65535:
        return None
    modele = str(data.get('modele') or '')
    return {'port': port, 'revision': str(data.get('revision') or '')[:64], 'installe_le': str(data.get('installe_le') or '')[:40],
            'modele': modele if re.fullmatch(r'[A-Za-z0-9._:/-]{1,120}', modele) else ''}


def reglage(desk):
    brut = desk.settings(CLE_REGLAGE, None)
    if not isinstance(brut, dict):
        return {'actif': True, 'revision': 0}   # 5.6.123 : activé par défaut (décision de l’avocat du 17 décembre 2026) (l'installation de PolyTalk reste exigée)
    return {'actif': brut.get('actif', True) is True, 'revision': brut.get('revision') if type(brut.get('revision')) is int else 0}


def active(desk):
    """Page et routes ouvertes : activée par l'administrateur ET installation présente."""
    try:
        return reglage(desk)['actif'] and installation() is not None
    except Exception:   # noqa: BLE001 — en cas de doute : fermée
        return False


def active_contexte():
    """Pour le registre des fonctions (« Toutes les fonctions ») : lecture seule de la configuration de la requête."""
    try:
        from .shell501 import _Desk53, context
        return active(_Desk53(context() or {}))
    except Exception:   # noqa: BLE001
        return False


def regler(desk, qui, actif, revision):
    from . import acces5697
    a = acces5697.acteur_de(qui)
    if a.role != 'administrateur':
        raise Stop('role_insuffisant')
    actuel = reglage(desk)
    try:
        attendue = int(revision)
    except (TypeError, ValueError):
        raise Stop('conflit_de_revision') from None
    if attendue != actuel['revision']:
        raise Stop('conflit_de_revision')
    if actif and installation() is None:
        raise Stop('non_installe')
    neuf = {'actif': bool(actif), 'revision': actuel['revision'] + 1}
    desk.setting(CLE_REGLAGE, neuf)
    desk.audit('traduction56113_reglage', {'actif': neuf['actif']})
    return {**neuf, 'message': 'Traduction en direct (essai) %s.' % ('activée' if neuf['actif'] else 'désactivée')}


def tester(desk, qui, ouvrir=None):
    """« Tester » (administrateur) : ``GET /api/health`` de PolyTalk sur 127.0.0.1, par le client local du cabinet."""
    from . import acces5697
    from .common import HTTP
    if acces5697.acteur_de(qui).role != 'administrateur':
        raise Stop('role_insuffisant')
    inst = installation()
    if inst is None:
        raise Stop('non_installe')
    try:
        sante = (ouvrir or HTTP('http://127.0.0.1:%d' % inst['port'], local_only=True, timeout=5).json)('GET', '/api/health')
    except Stop:
        raise Stop('polytalk_injoignable') from None
    ok = isinstance(sante, dict) and sante.get('status') == 'healthy'
    return {'ok': ok, 'version': str((sante or {}).get('version') or '')[:40], 'message': 'PolyTalk répond.' if ok else 'PolyTalk répond mal.'}


def tester_phrase(desk, qui, donnees, source='fr', cible='en', connecter=None):
    """5.6.124 (lot 5) : « Tester une phrase » (administrateur) — une phrase dite au micro passe par PolyTalk sur 127.0.0.1 ; la
    transcription et la traduction sont rendues à l'écran, RIEN n'est gardé (ni phrase de séance, ni audio, ni texte au journal)."""
    from . import acces5697
    from .dictee56110 import TAUX, lire_wav
    if acces5697.acteur_de(qui).role != 'administrateur':
        raise Stop('role_insuffisant')
    inst = installation()
    if inst is None:
        raise Stop('non_installe')
    source, cible = str(source or 'fr'), str(cible or 'en')
    if source not in LANGUES or cible not in LANGUES:
        raise Stop('langue_inconnue')
    if source == cible:
        raise Stop('langues_identiques')
    try:
        pcm = lire_wav(base64.b64decode(str(donnees or ''), validate=True))
    except (Stop, ValueError, binascii.Error):
        raise Stop('phrase_invalide') from None
    if not pcm or len(pcm) > MAX_PHRASE_S * TAUX * 2:
        raise Stop('phrase_invalide')
    texte, traduction = traduire(pcm, source, cible, inst['port'], connecter)
    desk.audit('traduction56113_test_phrase', {'source': source, 'cible': cible, 'compris': bool(texte), 'traduit': bool(traduction)})
    ok = bool(texte and traduction)
    return {'ok': ok, 'texte': texte, 'traduction': traduction,
            'message': 'Phrase transcrite et traduite par PolyTalk (rien n’est gardé).' if ok else 'PolyTalk n’a rien rendu pour cette phrase : recommencez plus près du micro.'}


# ------------------------------------------------------------------------------------------------ client WebSocket minimal (RFC 6455), 127.0.0.1 seulement
class WebSocketLocale:
    """Client WebSocket réduit au besoin : poignée de main, trames binaires et texte masquées, lecture des trames texte (fragmentées
    ou non), ping/pong, fermeture. ``echeance`` (horloge monotone) borne toute la lecture : le délai ne repart pas à chaque trame."""

    echeance = None

    def __init__(self, port, chemin, connecter=None, delai=DELAI_S):
        self.sock = (connecter or socket.create_connection)(('127.0.0.1', port), timeout=delai)
        cle = base64.b64encode(secrets.token_bytes(16)).decode()
        requete = ('GET %s HTTP/1.1\r\nHost: 127.0.0.1:%d\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: %s\r\n'
                   'Sec-WebSocket-Version: 13\r\nOrigin: http://127.0.0.1:%d\r\n\r\n') % (chemin, port, cle, port)
        self.sock.sendall(requete.encode('ascii'))
        tete = b''
        while b'\r\n\r\n' not in tete:
            morceau = self.sock.recv(4096)
            if not morceau or len(tete) > 16384:
                raise Stop('polytalk_injoignable')
            tete += morceau
        tete, self.reste = tete.split(b'\r\n\r\n', 1)
        lignes = tete.decode('latin-1').split('\r\n')
        attendu = base64.b64encode(hashlib.sha1((cle + GUID).encode()).digest()).decode()
        entetes = {l.split(':', 1)[0].strip().lower(): l.split(':', 1)[1].strip() for l in lignes[1:] if ':' in l}
        if not lignes[0].startswith('HTTP/1.1 101') or entetes.get('sec-websocket-accept') != attendu:
            raise Stop('polytalk_injoignable')

    def envoyer(self, donnees, code=0x2):
        masque = secrets.token_bytes(4)
        n = len(donnees)
        tete = bytes([0x80 | code])
        tete += bytes([0x80 | n]) if n < 126 else (bytes([0x80 | 126]) + struct.pack('>H', n) if n < 65536 else bytes([0x80 | 127]) + struct.pack('>Q', n))
        self.sock.sendall(tete + masque + bytes(b ^ masque[i % 4] for i, b in enumerate(donnees)))

    def _lire(self, n):
        while len(self.reste) < n:
            if self.echeance is not None:
                restant = self.echeance - time.monotonic()
                if restant <= 0:
                    raise socket.timeout('échéance dépassée')
                self.sock.settimeout(restant)
            morceau = self.sock.recv(65536)
            if not morceau:
                raise Stop('polytalk_injoignable')
            self.reste += morceau
        out, self.reste = self.reste[:n], self.reste[n:]
        return out

    def recevoir(self):
        """Prochain message texte (JSON décodé) ; None à la fermeture. Les ping reçoivent un pong ; les trames binaires sont ignorées.
        Un message fragmenté (FIN=0 puis trames de continuation) est réassemblé ; les trames de contrôle peuvent s'intercaler."""
        fragments, genre = None, None
        while True:
            b1, b2 = self._lire(2)
            fin, code, n = b1 & 0x80, b1 & 0x0F, b2 & 0x7F
            if n == 126:
                n = struct.unpack('>H', self._lire(2))[0]
            elif n == 127:
                n = struct.unpack('>Q', self._lire(8))[0]
            if n > 4_000_000:
                raise Stop('polytalk_erreur')
            masque = self._lire(4) if b2 & 0x80 else None
            charge = self._lire(n)
            if masque:
                charge = bytes(c ^ masque[i % 4] for i, c in enumerate(charge))
            if code == 0x8:
                return None
            if code == 0x9:
                self.envoyer(charge, 0xA)
                continue
            if code >= 0x8:                                    # pong ou contrôle inconnu
                continue
            if code in (0x1, 0x2):
                fragments, genre = [charge], code
            elif code == 0x0 and fragments is not None:
                fragments.append(charge)
            else:
                continue                                       # continuation sans début : ignorée
            if sum(len(f) for f in fragments) > 4_000_000:
                raise Stop('polytalk_erreur')
            if not fin:
                continue
            charge, code, fragments = b''.join(fragments), genre, None
            if code == 0x1:
                try:
                    return json.loads(charge.decode('utf-8'))
                except (ValueError, UnicodeError):
                    continue

    def fermer(self):
        try:
            self.envoyer(struct.pack('>H', 1000), 0x8)
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


def traduire(pcm, source, cible, port, connecter=None):
    """Une phrase : audio PCM 16 bits 16 kHz envoyé par trames de 100 ms, puis « end » ; rend (transcription, traduction)."""
    chemin = '/api/ws/translate?' + urlencode({'source_language': source, 'target_language': cible, 'mode': 'live'})
    try:
        ws = WebSocketLocale(port, chemin, connecter)
    except OSError:
        raise Stop('polytalk_injoignable') from None
    # Une seule échéance pour toute la phrase (envoi et réponses) : des trames qui arrivent sans fin ne la repoussent pas.
    # Après « end », on rend dès que la transcription finale et la traduction sont là, sans attendre « complete » ni la fermeture ;
    # à l'échéance, on rend ce qui a été reçu (une transcription sans traduction vaut mieux que rien) ; rien du tout = délai dépassé.
    ws.echeance = time.monotonic() + DELAI_S
    texte, final, traduction = '', False, ''
    try:
        for i in range(0, len(pcm), 3200):
            ws.envoyer(pcm[i:i + 3200])
        ws.envoyer(json.dumps({'type': 'end'}).encode(), 0x1)
        while not (final and traduction):
            msg = ws.recevoir()
            if msg is None:
                break
            if not isinstance(msg, dict):
                continue
            genre = msg.get('type')
            if genre == 'transcription' and isinstance(msg.get('transcript'), str):
                texte = msg['transcript'].strip() or texte
                final = final or (bool(texte) and msg.get('is_partial') is not True)
            elif genre == 'translation' and isinstance(msg.get('translated_text'), str):
                traduction = msg['translated_text'].strip() or traduction
            elif genre == 'error':
                raise Stop('polytalk_erreur')
            elif genre == 'complete':
                break
    except socket.timeout:
        if not (texte or traduction):
            raise Stop('polytalk_delai') from None
    except OSError:
        raise Stop('polytalk_injoignable') from None
    finally:
        ws.fermer()
    return texte[:5000], traduction[:5000]


# ------------------------------------------------------------------------------------------------ séance et trace bilingue
def _acteur(qui):
    from . import acces5697
    try:
        a = acces5697.acteur_de(qui)
    except Stop:
        raise Stop('introuvable') from None
    return a.compte, a.role


def phrase(desk, qui, seance, source, cible, donnees, connecter=None, informes=False):
    from .dictee56110 import TAUX, lire_wav
    compte, _ = _acteur(qui)
    if not active(desk):
        raise Stop('inactive')
    if informes is not True:   # 5.6.113 (RGPD) : séance lancée seulement après « Les participants ont été informés de l'enregistrement »
        raise Stop('participants_non_informes')
    if source not in LANGUES or cible not in LANGUES:
        raise Stop('langue_inconnue')
    if source == cible:
        raise Stop('langues_identiques')
    seance = str(seance or '')
    if not ID.match(seance):
        raise Stop('introuvable')
    try:
        pcm = lire_wav(base64.b64decode(str(donnees or ''), validate=True))
    except (Stop, ValueError, binascii.Error):
        raise Stop('phrase_invalide') from None
    if not pcm or len(pcm) > MAX_PHRASE_S * TAUX * 2:
        raise Stop('phrase_invalide')
    texte, traduction = traduire(pcm, source, cible, installation()['port'], connecter)
    if not texte and not traduction:
        return {'texte': '', 'traduction': '', 'vide': True}
    purger(desk, commit=False)                                       # rien d'effacé, sauf purge automatique cochée par l'administrateur
    desk.db.execute('INSERT INTO traduction56113_lignes(seance,owner,source,cible,texte,traduction,created) VALUES(?,?,?,?,?,?,?)',
                    (seance, compte, source, cible, texte, traduction, _now()))
    desk.db.commit()
    return {'texte': texte, 'traduction': traduction}


def seance_lignes(desk, qui, seance):
    compte, _ = _acteur(qui)
    if not active(desk):
        raise Stop('inactive')
    return [dict(r) for r in desk.db.execute('SELECT source, cible, texte, traduction, created FROM traduction56113_lignes WHERE owner=? AND seance=? ORDER BY id',
                                             (compte, str(seance or '')))]


def purger(desk, maintenant=None, commit=True):
    """5.6.113 (RGPD, décision du cabinet : aucune suppression sans accord exprès de l'administrateur) : n'efface RIEN, sauf si
    l'administrateur a coché « Purger automatiquement à l'échéance » pour la catégorie « traduction » (Données et conservation) ; alors,
    les phrases plus anciennes que la durée réglée (24 h par défaut). Sinon, elles sont seulement signalées « à examiner ». Appelée par la
    maintenance (``activity431``) et à chaque nouvelle phrase. Rend le nombre de phrases effacées."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='traduction56113_lignes'").fetchone():
        return 0
    from . import conservation56113
    regl = conservation56113.reglage(desk)
    jours = regl['durees'].get('traduction')
    if regl['auto'].get('traduction') is not True or jours is None:
        return 0
    limite = ((maintenant or datetime.now(timezone.utc)) - timedelta(days=jours)).isoformat(timespec='seconds')
    n = desk.db.execute('DELETE FROM traduction56113_lignes WHERE created<?', (limite,)).rowcount
    if commit:
        desk.db.commit()
    return n


def maintenance(desk, stamp=None):
    """Boucle de maintenance : purge seulement si l'administrateur l'a cochée (sans réseau, sans PolyTalk)."""
    return purger(desk)


def effacer(desk, qui, seance):
    compte, _ = _acteur(qui)
    n = desk.db.execute('DELETE FROM traduction56113_lignes WHERE owner=? AND seance=?', (compte, str(seance or ''))).rowcount
    desk.db.commit()
    return {'efface': n}


def ranger(desk, qui, seance, dossier, cle, client=None):
    """« Enregistrer la trace bilingue dans le dossier » : document Word (``notes5666.deposit``), dossier relu ; une même séance n'est rangée
    qu'une fois (reprise : le fichier déjà écrit est reconnu) ; les phrases de la séance sont ensuite effacées."""
    from . import acces5697, notes5666
    from .common import load_matters, matter_display
    compte, role = _acteur(qui)
    if not active(desk):
        raise Stop('inactive')
    if not CLE.match(str(cle or '')):
        raise Stop('cle_requise')
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(dossier or '')), None)
    if m is None or not acces5697.peut_lire_dossier(desk, (compte, role), m['id']):
        raise Stop('dossier_inconnu')
    deja = desk.db.execute('SELECT * FROM traduction56113_rangements WHERE seance=? AND owner=?', (str(seance), compte)).fetchone()
    lignes = seance_lignes(desk, qui, seance)
    if not lignes and not (deja and deja['chemin']):
        raise Stop('seance_vide')
    if client is None:
        from .document_projects import _dav
        client = _dav(desk)
    if deja and deja['chemin'] and notes5666._proof(client, deja['chemin'], deja['empreinte']):
        return {'chemin': deja['chemin'], 'emplacement': deja['emplacement'], 'deja_range': True}
    if not lignes:
        raise Stop('seance_vide')
    corps = ['Trace bilingue d’une traduction automatique (essai PolyTalk, modèle local) — %s — dossier %s.' % (lignes[0]['created'][:10], matter_display(m)),
             AVERTISSEMENT, '']
    for x in lignes:
        corps += ['[%s] %s : %s' % (x['created'][11:16], LANGUES[x['source']], x['texte']), '        %s : %s' % (LANGUES[x['cible']], x['traduction'])]

    def reserver(chemin, emplacement, empreinte):
        desk.db.execute('INSERT OR REPLACE INTO traduction56113_rangements(seance,owner,matter,chemin,empreinte,emplacement,created) VALUES(?,?,?,?,?,?,?)',
                        (str(seance), compte, m['id'], chemin, empreinte, emplacement, _now()))
        desk.db.commit()
    note = notes5666.deposit(desk, client, m, 'Traduction en direct', corps, label='Trace bilingue', before_put=reserver)
    desk.db.execute('DELETE FROM traduction56113_lignes WHERE owner=? AND seance=?', (compte, str(seance)))
    desk.db.commit()
    desk.audit('traduction56113_range', {'matter': m['id'], 'phrases': len(lignes), 'emplacement': note['emplacement']})
    return {'chemin': note['chemin'], 'emplacement': note['emplacement'], 'phrases': len(lignes)}


# ------------------------------------------------------------------------------------------------ écrans
def page_html(desk, auth, prefix, env, args):
    if not active(desk):
        raise Stop('introuvable')          # page masquée : même 404 que l'absence
    options = ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in LANGUES.items())
    return ('<section class="t113" data-t113 data-t113-seance="%s" aria-labelledby="t113-titre"><h1 id="t113-titre">Traduction en direct (essai)</h1>'
            '<p class="t113-avertissement" role="note"><strong>%s</strong> Traduction par le modèle local du cabinet ; une phrase à la fois.</p>'
            '<div class="t113-langues"><label>Langue parlée<select data-t113-source>%s</select></label><label>Traduire en<select data-t113-cible>%s</select></label></div>'
            '<div class="t113-informes"><label class="t113-case"><input type="checkbox" data-t113-informes> <span>Les participants ont été informés de '
            'l’enregistrement (et de sa transcription et traduction)</span></label><p class="t113-rappel">Rappel : enregistrer une conversation privée à '
            'l’insu d’une personne peut constituer l’infraction de l’article 226-1 du Code pénal.</p></div>'
            '<div class="t113-commandes"><button type="button" class="ax-btn" data-t113-parler disabled>Parler</button>'
            '<p class="t113-etat" role="status" data-t113-etat></p></div>'
            '<div class="t113-fil" data-t113-fil aria-live="polite"></div>'
            '<div class="t113-ranger"><label>Dossier<input type="search" data-t113-recherche placeholder="Rechercher : client, référence…"></label>'
            '<select data-t113-dossier aria-label="Dossier de la trace"><option value="">Choisir un dossier</option></select>'
            '<button type="button" class="ax-btn ghost" data-t113-ranger>Enregistrer la trace bilingue dans le dossier</button>'
            '<button type="button" class="ax-btn ghost" data-t113-effacer>Effacer la séance</button></div></section>'
            '<script defer src="%s"></script>') % (
        secrets.token_hex(12), e(AVERTISSEMENT), options.replace('value="fr"', 'value="fr" selected'), options.replace('value="en"', 'value="en" selected'),
        e(prefix + '/static/v56113-traduction.js', quote=True))


def reglage_html(desk, role, prefix=None):
    """Paramètres › IA et automatisations : carte de l'essai (administrateur : activer, tester ; autres : état)."""
    r, inst = reglage(desk), installation()
    etat = ('Installé sur ce serveur (port %d, 127.0.0.1 seulement%s).' % (inst['port'], ', révision ' + inst['revision'] if inst['revision'] else '')
            if inst else 'Non installé : commande d’administration « sudo python3 install-polytalk.py » (voir docs/POLYTALK-ESSAI.md).')
    installation_boutons = ''
    if role == 'administrateur':
        try:   # 5.6.124 (lot 5) : installation par boutons (« Bientôt disponible » tant que le lanceur n'est pas qualifié ; poste : Docker Desktop)
            from .polytalk_serveur56124 import section_html
            installation_boutons = section_html(desk)
        except Exception:   # noqa: BLE001 — la carte reste utilisable
            installation_boutons = ''
    if inst:
        etat += ' État lu par AxiorHub : polytalk.json présent%s.' % ((', modèle ' + inst['modele']) if inst.get('modele') else '')
    if role != 'administrateur':
        return ('<section class="ax-card" id="t113-reglage"><h2>Traduction en direct (essai)</h2><p class="ax-muted">%s %s</p></section>') % (
            e('Activée.' if r['actif'] and inst else 'Désactivée.'), e(etat))
    return ('<section class="ax-card" id="t113-reglage"><h2>Traduction en direct (essai)</h2>'
            '<p class="ax-muted">PolyTalk (logiciel libre, AGPL-3.0), installé à part, joint par AxiorHub seulement : la page n’apparaît dans « Toutes les fonctions » '
            'qu’une fois activée. %s</p><p class="ax-muted">%s</p>%s'
            '<form class="m5-form" data-api="m56113/traduction/reglage" data-reload><input type="hidden" name="revision" value="%d">'
            '<label class="i100-choix"><input type="checkbox" name="actif" value="1"%s%s> <span>Activer la page « Traduction en direct (essai) »</span></label>'
            '<button class="ax-btn" type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form>'
            '<form class="m5-form" data-api="m56113/traduction/tester"><button class="ax-btn ghost" type="submit"%s>Tester PolyTalk</button>'
            '<p role="status" class="m5-status"></p></form>%s</section>') % (
        e(AVERTISSEMENT), e(etat), installation_boutons, r['revision'], ' checked' if r['actif'] else '', '' if inst else ' disabled', '' if inst else ' disabled',
        _test_phrase_html(prefix) if inst else '')


def _test_phrase_html(prefix=None):
    """5.6.124 (lot 5) : « Tester une phrase » (micro du navigateur, 8 secondes au plus ; rien n'est gardé)."""
    options = ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in LANGUES.items())
    return ('<div class="p124-phrase" data-p124-phrase-bloc><label>Langue parlée<select data-p124-source>%s</select></label>'
            '<label>Traduire en<select data-p124-cible>%s</select></label>'
            '<button type="button" class="ax-btn ghost" data-p124-phrase>Tester une phrase</button>'
            '<p role="status" class="m5-status" data-p124-resultat aria-live="polite"></p></div>'
            '<script defer src="%s"></script>') % (
        options.replace('value="fr"', 'value="fr" selected'), options.replace('value="en"', 'value="en" selected'),
        e(('static/' if prefix is None else prefix + '/static/') + 'v56124-polytalk.js', quote=True))   # sans préfixe : relatif à « <préfixe>/parametres »


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    if method in ('GET', 'HEAD'):
        return reste in LECTURES
    if method != 'POST':
        return False
    if reste in ADMIN:
        return role == 'administrateur'
    return reste in ECRITURES


def _out(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .reunions56113 import _corps
    from .web567 import actor
    qui = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(qui[1], method, name):
            raise Stop('role_insuffisant' if method == 'POST' and reste in ADMIN else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _out({'lignes': seance_lignes(desk, qui, args.get('seance'))})
        d = _corps(env, auth, MAX_CORPS if reste in ('phrase', 'tester') else MAX_POST)
        if reste == 'reglage':
            return _out(regler(desk, qui, d.get('actif') in (True, '1', 'on'), d.get('revision')))
        if reste.startswith('installation/'):   # 5.6.124 (lot 5) : demande déposée pour le lanceur root (liste fermée), jamais exécutée ici
            from . import polytalk_serveur56124
            return _out(polytalk_serveur56124.api(desk, reste, d, qui[0]))
        if reste == 'tester':
            if d.get('donnees'):
                return _out(tester_phrase(desk, qui, d.get('donnees'), d.get('source'), d.get('cible')))
            return _out(tester(desk, qui))
        if not active(desk):
            raise Stop('inactive')
        if reste == 'phrase':
            return _out(phrase(desk, qui, d.get('seance'), d.get('source'), d.get('cible'), d.get('donnees'), informes=d.get('informes') is True))
        if reste == 'ranger':
            return _out(ranger(desk, qui, d.get('seance'), d.get('dossier'), d.get('cle')))
        return _out(effacer(desk, qui, d.get('seance')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in ('acteur_requis',):
            code = 'introuvable'
        if code in MESSAGES:
            return _out({'error': code, 'message': MESSAGES[code]}, STATUTS.get(code, '422 Unprocessable Entity'))
        if reste.startswith('installation/'):
            from . import polytalk_serveur56124 as PS
            return _out({'error': code, 'message': PS.message(code)}, PS.STATUTS.get(code, '422 Unprocessable Entity'))
        from .erreurs5634 import explain
        return _out({'error': code, 'message': explain(code)}, '422 Unprocessable Entity')

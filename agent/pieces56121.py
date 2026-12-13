"""5.6.121 (lot PS, PS1) : pièces jointes avant un envoi à une IA externe — même pseudonymisation que le texte, ou blocage motivé.

Principe : une pièce (PDF, Word, Excel, image, courriel, audio, archive…) ne part JAMAIS telle quelle vers une IA externe.
- **Préparation** (``preparer``) : texte extrait (``documents.extract`` : Word, Excel, OpenDocument, PDF texte, courriel), OCR local des
  images et des PDF numérisés (Tesseract, déjà employé par l'extraction), transcription locale d'un enregistrement WAV (dictée du poste,
  ``dictee56110``) ; ce texte rejoint la demande et passe par la pseudonymisation commune (``pseudo540``, dans ``model.Model._feuille``).
  Une pièce **impossible à masquer** est **bloquée** avec son motif : document chiffré ou protégé, archive, format inconnu, image sans
  écriture lisible, audio sans transcription locale, fichier illisible. Rien n'en part.
- **Inscription automatique** : chaque extraction faite par ``documents.extract`` (point commun des 42 appelants) est notée pour le fil
  d'exécution courant (mémoire seulement, quinze minutes au plus, 64 pièces au plus : nom, format, traitement, empreinte du fichier, sondes
  du texte pour retrouver la pièce dans la demande). Aucune donnée n'est écrite ici.
- **Contrôle côté serveur au moment de l'appel** (``garde_envoi``, appelé par ``model.Model._feuille`` pour tout fournisseur externe —
  OpenAI, Anthropic, Mistral, OpenRouter, Gemini, abonnement ChatGPT — juste avant la pseudonymisation) : la demande ne doit contenir aucun
  contenu brut de fichier (signature PDF, ZIP/Office, image, audio, document Office ancien ou chiffré, éventuellement encodé en base64 ou
  en adresse ``data:``) ; une pièce déclarée par l'appelant (``joindre``) et non préparée est refusée. Un refus est un arrêt expliqué
  (``Stop`` et son code public), jamais un repli vers une autre IA.
- **Relevé** : la liste des pièces de l'appel et de leur traitement (sans contenu) est remise au relevé « ce qui part » (``releve56121``)
  par ``pieces_de_l_appel`` ; les images de ``vision56106`` y figurent avec leurs zones noircies.
"""
from contextvars import ContextVar
import hashlib
import base64
import binascii
import io
from pathlib import PurePosixPath
import re
import threading
import time
import zipfile

from .common import Stop

TEXTES = frozenset(('.txt', '.md', '.csv'))
OFFICE = frozenset(('.docx', '.odt', '.xlsx'))
IMAGES = frozenset(('.png', '.jpg', '.jpeg', '.tif', '.tiff'))
AUDIO = frozenset(('.wav', '.mp3', '.m4a', '.ogg', '.opus', '.flac', '.aac', '.wma', '.webm', '.amr'))
ARCHIVES = frozenset(('.zip', '.7z', '.rar', '.gz', '.tgz', '.tar', '.bz2', '.xz', '.cab', '.iso'))
FAMILLES = {'.pdf': 'pdf', '.eml': 'courriel'}
FAMILLES.update({x: 'texte' for x in TEXTES})
FAMILLES.update({x: 'office' for x in OFFICE})
FAMILLES.update({x: 'image' for x in IMAGES})
FAMILLES.update({x: 'audio' for x in AUDIO})
FAMILLES.update({x: 'archive' for x in ARCHIVES})

TRAITEMENTS = {'texte': 'Texte extrait puis masqué', 'ocr': 'Texte lu par l’OCR local puis masqué',
               'transcription': 'Enregistrement transcrit sur le serveur puis masqué', 'image_masquee': 'Image : zones noircies sur le texte reconnu',
               'texte_seul': 'Image non transmise : texte seul, masqué', 'bloquee': 'Bloquée : rien n’est parti'}
MESSAGES = {
    'piece_chiffree': 'Pièce bloquée : le document est protégé par un mot de passe ou chiffré ; son contenu ne peut pas être lu pour être masqué. '
                      'Rien n’en a été envoyé. Enregistrez-en une copie sans protection, ou traitez-la avec le modèle local.',
    'piece_archive': 'Pièce bloquée : une archive (ZIP, 7z, RAR…) ne part jamais telle quelle vers une IA externe. Ouvrez-la et joignez les '
                     'pièces une à une : chacune sera masquée.',
    'piece_format_inconnu': 'Pièce bloquée : ce format n’est pas lu par AxiorHub, il ne peut donc pas être masqué. Rien n’en a été envoyé. '
                            'Convertissez-la en PDF, en Word ou en texte.',
    'piece_image_sans_texte': 'Pièce bloquée : aucune écriture lisible n’a été reconnue sur l’image (photo, signature, schéma) ; elle ne peut pas '
                              'être masquée et n’a pas été envoyée.',
    'piece_audio_sans_transcription': 'Pièce bloquée : un enregistrement doit d’abord être transcrit sur le serveur du cabinet (dictée locale, format '
                                      'WAV) ; sans transcription locale, il n’est jamais envoyé.',
    'piece_illisible': 'Pièce bloquée : son texte n’a pas pu être extrait (fichier abîmé, scan illisible, outil de lecture absent) ; rien n’en a '
                       'été envoyé.',
    'piece_trop_volumineuse': 'Pièce bloquée : le fichier dépasse la taille lue par AxiorHub ; rien n’en a été envoyé.',
    'piece_brute_refusee': 'Contrôle avant l’envoi : la demande contient le contenu brut d’un fichier (PDF, Word, image, audio ou archive, '
                           'éventuellement encodé) au lieu de son texte masqué. Rien n’a été envoyé. Joignez la pièce au dossier : son texte sera '
                           'extrait puis masqué. Votre demande est conservée ; aucune autre IA n’a pris le relais.',
    'piece_non_preparee': 'Contrôle avant l’envoi : une pièce jointe à cette demande n’a pas été préparée (texte extrait puis masqué) ; rien n’a '
                          'été envoyé. Votre demande est conservée ; aucune autre IA n’a pris le relais.',
}
CODES_BLOCAGE = frozenset(k for k in MESSAGES if k not in ('piece_brute_refusee', 'piece_non_preparee'))
CODES_ENVOI = frozenset(('piece_brute_refusee', 'piece_non_preparee'))

FENETRE = 900          # secondes : pièces extraites dans ce fil, retrouvées dans la demande qui suit
MAX_RECENTES = 64
LONGUEUR_SONDE = 80
_local = threading.local()


# ================================================================================================ classement et préparation
def famille(nom):
    return FAMILLES.get(PurePosixPath(str(nom or '')).suffix.lower(), 'inconnu')


def _pdf_chiffre(raw):
    try:
        from ._vendor.pypdf import PdfReader
        return bool(PdfReader(io.BytesIO(raw)).is_encrypted)
    except Exception:   # noqa: BLE001 — PDF illisible : l'extraction le dira
        return False


def chiffre(nom, raw):
    """Vrai si le fichier est protégé : PDF chiffré, Word ou Excel enregistré avec mot de passe (conteneur OLE « EncryptedPackage »),
    OpenDocument chiffré (``manifest:encryption-data``)."""
    raw = bytes(raw or b'')
    ext = PurePosixPath(str(nom or '')).suffix.lower()
    if ext == '.pdf' or raw[:5] == b'%PDF-':
        return raw[:5] == b'%PDF-' and _pdf_chiffre(raw)
    if ext in OFFICE:
        if raw[:8] == b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1':
            return True
        if ext == '.odt':
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    if 'META-INF/manifest.xml' in z.namelist():
                        return b'encryption-data' in z.read('META-INF/manifest.xml')
            except (zipfile.BadZipFile, KeyError, RuntimeError, OSError):
                return False
    return False


def _motif_extraction(code, fam):
    code = str(code or '').split(':')[0]
    if code in ('piece_trop_volumineuse', 'archive_decompressee_trop_grosse'):
        return 'piece_trop_volumineuse'
    if code.startswith('format_a_convertir'):
        return {'archive': 'piece_archive', 'audio': 'piece_audio_sans_transcription'}.get(fam, 'piece_format_inconnu')
    if fam == 'image' and code in ('ocr_sans_texte_reconnu', 'document_sans_texte_exploitable', 'ocr_qualite_insuffisante'):
        return 'piece_image_sans_texte'
    return 'piece_illisible'


def _entree(nom, raw, fam, traitement, motif='', texte=''):
    return {'nom': PurePosixPath(str(nom or 'piece')).name[:160], 'format': fam, 'empreinte': hashlib.sha256(bytes(raw or b'')).hexdigest(),
            'octets': len(raw or b''), 'traitement': 'bloquee' if motif else traitement, 'etat': 'bloquee' if motif else 'admise',
            'motif': motif, 'caracteres': len(texte or '')}


def preparer(raw, nom, cfg=None):
    """(entrée, texte) : texte prêt pour la pseudonymisation commune, ou entrée « bloquée » (motif) et texte ''. Ne lève pas pour une pièce
    impossible à masquer : le blocage EST le résultat (l'appelant l'affiche avec ``MESSAGES[motif]``)."""
    raw = bytes(raw or b'')
    cfg = cfg or {}
    fam = famille(nom)
    if fam == 'archive':
        entree = _entree(nom, raw, fam, '', 'piece_archive')
    elif fam == 'inconnu':
        entree = _entree(nom, raw, fam, '', 'piece_format_inconnu')
    elif chiffre(nom, raw):
        entree = _entree(nom, raw, fam, '', 'piece_chiffree')
    elif fam == 'audio':
        texte, motif = '', 'piece_audio_sans_transcription'
        if PurePosixPath(str(nom)).suffix.lower() == '.wav':
            try:
                from .dictee56110 import audio_actif, transcrire
                if audio_actif(cfg):
                    texte = transcrire(cfg, raw) or ''
                    motif = '' if texte.strip() else 'piece_audio_sans_transcription'
            except Stop:
                texte, motif = '', 'piece_audio_sans_transcription'
            except Exception:   # noqa: BLE001 — moteur absent ou en panne : bloquée, jamais envoyée
                texte, motif = '', 'piece_audio_sans_transcription'
        entree = _entree(nom, raw, fam, 'transcription', motif, texte)
        _noter(entree, texte)
        return entree, (texte if not motif else '')
    else:
        from . import documents
        try:
            texte = documents.extract(raw, nom, cfg)       # inscrit lui-même la pièce (``noter_extraction``)
        except Stop as ex:
            entree = _entree(nom, raw, fam, '', _motif_extraction(str(ex), fam))
            return entree, ''
        traitement = 'ocr' if '[Texte OCR local' in texte[:4000] or fam == 'image' else 'texte'
        return _entree(nom, raw, fam, traitement, '', texte), texte
    _noter(entree, '')
    return entree, ''


# ================================================================================================ inscription (fil d'exécution courant)
def _norme(texte):
    return re.sub(r'\s+', ' ', str(texte or '')).strip()


def _sondes(texte):
    t = _norme(texte)
    if len(t) < 24:
        return (t,) if len(t) >= 8 else ()
    n = min(LONGUEUR_SONDE, len(t))
    milieu = max(0, len(t) // 2 - n // 2)
    return tuple(dict.fromkeys((t[:n], t[milieu:milieu + n], t[-n:])))


def _noter(entree, texte):
    recentes = getattr(_local, 'recentes', None)
    if recentes is None:
        recentes = _local.recentes = []
    maintenant = time.monotonic()
    recentes[:] = [x for x in recentes if maintenant - x[0] < FENETRE][-(MAX_RECENTES - 1):]
    recentes.append((maintenant, dict(entree), _sondes(texte) if entree.get('etat') == 'admise' else (), [False]))


def noter_extraction(nom, raw, texte=None, code=''):
    """Appelé par ``documents.extract`` à chaque extraction (réussie : texte ; échouée : code). Ne lève jamais."""
    try:
        fam = famille(nom)
        if code:
            _noter(_entree(nom, raw, fam, '', 'piece_chiffree' if fam in ('pdf', 'office') and chiffre(nom, raw) else _motif_extraction(code, fam)), '')
        else:
            traitement = 'ocr' if '[Texte OCR local' in str(texte or '')[:4000] or fam == 'image' else 'texte'
            _noter(_entree(nom, raw, fam, traitement, '', texte or ''), texte or '')
    except Exception:   # noqa: BLE001 — l'inscription ne bloque ni n'ouvre rien
        pass


def oublier():
    """Vide l'inscription du fil (essais, fin d'une tâche)."""
    _local.recentes = []


# ================================================================================================ pièces déclarées par un appelant
_LOT = ContextVar('axiorhub_pieces56121', default=None)


class Lot:
    """``with joindre([...]):`` pièces jointes à la demande en cours, chacune déjà passée par ``preparer`` (entrée) ou déclarée brute
    (``{'nom': ..., 'etat': 'non_preparee'}``) : une pièce non préparée fait refuser tout envoi externe de la demande."""

    def __init__(self, entrees=()):
        self.entrees = [dict(x) for x in entrees or () if isinstance(x, dict)]
        self._jeton = None

    def __enter__(self):
        self._jeton = _LOT.set(self)
        return self

    def __exit__(self, *exc):
        _LOT.reset(self._jeton)
        return False


def joindre(entrees):
    return Lot(entrees)


# ================================================================================================ contrôle au moment de l'appel
SIGNATURES = ((b'%PDF-', 'pdf'), (b'PK\x03\x04', 'archive'), (b'\x89PNG\r\n', 'image'), (b'\xff\xd8\xff', 'image'), (b'GIF87a', 'image'),
              (b'GIF89a', 'image'), (b'\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1', 'office'), (b'RIFF', 'audio'), (b'ID3', 'audio'), (b'OggS', 'audio'),
              (b'fLaC', 'audio'), (b'7z\xbc\xaf\x27\x1c', 'archive'), (b'Rar!\x1a\x07', 'archive'), (b'\x1f\x8b\x08', 'archive'),
              (b'II*\x00', 'image'), (b'MM\x00*', 'image'), (b'{\\rtf', 'office'))
BASE64 = re.compile(r'[A-Za-z0-9+/]{400,}={0,2}')
DONNEES = re.compile(r'data:[\w.+\-]+/[\w.+\-]+;base64,', re.I)
PDF_BRUT = re.compile(r'%PDF-\d\.\d.{0,4000}?\d+\s+\d+\s+obj', re.S)
OCTETS_BRUTS = re.compile(r'[\x00-\x08\x0e-\x1a]')


def _signature(octets):
    if len(octets) >= 12 and octets[4:8] == b'ftyp':
        return 'audio'          # MP4, M4A, MOV
    for sig, fam in SIGNATURES:
        if octets.startswith(sig):
            return fam
    return ''


def _base64_brut(texte):
    for m in BASE64.finditer(texte):
        morceau = m.group(0)
        if len(morceau) >= 20000 and len(set(morceau[:4000])) >= 32:   # 5.6.121 : base64 réel (alphabet varié), pas une longue suite d'un même caractère
            return True
        try:
            debut = base64.b64decode(morceau[:64 - (64 % 4)] if len(morceau) >= 64 else morceau + '=' * (-len(morceau) % 4), validate=True)
        except (binascii.Error, ValueError):
            continue
        if _signature(debut):
            return True
    return False


def contenu_brut(texte):
    """Vrai si une chaîne porte le contenu brut d'un fichier (et non son texte) : adresse ``data:`` en base64, base64 d'un fichier connu ou
    très long, PDF brut, octets de contrôle d'un binaire décodé en texte."""
    texte = str(texte or '')
    if not texte:
        return False
    if DONNEES.search(texte) or PDF_BRUT.search(texte[:200000]):
        return True
    if len(OCTETS_BRUTS.findall(texte[:200000])) >= 8:
        return True
    if any(texte.find(sig.decode('latin-1')) >= 0 for sig, _ in SIGNATURES if len(sig) >= 4 and sig[0] >= 0x80):
        return True
    return _base64_brut(texte)


def _chaines(valeur):
    if isinstance(valeur, str):
        yield valeur
    elif isinstance(valeur, dict):
        for v in valeur.values():
            yield from _chaines(v)
    elif isinstance(valeur, (list, tuple)):
        for v in valeur:
            yield from _chaines(v)


PIECES_APPEL = ContextVar('axiorhub_pieces56121_appel', default=None)


def garde_envoi(model, messages):
    """Dernier contrôle des pièces avant un envoi externe (tous fournisseurs). Lève ``Stop`` (``piece_brute_refusee``,
    ``piece_non_preparee``) ; sinon note la liste des pièces de cet appel pour le relevé (``PIECES_APPEL``) et la rend."""
    for texte in _chaines(messages):
        if contenu_brut(texte):
            PIECES_APPEL.set(None)
            raise Stop('piece_brute_refusee')
    lot = _LOT.get()
    pieces = []
    if lot is not None:
        for x in lot.entrees:
            if x.get('etat') not in ('admise', 'bloquee'):
                PIECES_APPEL.set(None)
                raise Stop('piece_non_preparee')
            pieces.append(_publique(x))
    pieces += _retrouvees(messages, {p['empreinte'] for p in pieces if p.get('empreinte')})
    pieces += _images(model)
    PIECES_APPEL.set(pieces)
    return pieces


def _publique(x):
    return {k: x.get(k, '') for k in ('nom', 'format', 'empreinte', 'octets', 'traitement', 'etat', 'motif', 'caracteres', 'zones') if k in x}


def _retrouvees(messages, deja):
    """Pièces extraites dans ce fil : celles dont une sonde figure dans la demande ; celles bloquées pendant la préparation (une seule fois)."""
    recentes = getattr(_local, 'recentes', None) or []
    if not recentes:
        return []
    maintenant = time.monotonic()
    demande = _norme(' '.join(_chaines(messages)))
    out = []
    for quand, entree, sondes, signalee in recentes:
        if maintenant - quand >= FENETRE or entree.get('empreinte') in deja:
            continue
        if entree.get('etat') == 'admise':
            if sondes and any(s in demande for s in sondes):
                out.append(_publique(entree))
                deja.add(entree.get('empreinte'))
        elif not signalee[0] and maintenant - quand < 120:
            signalee[0] = True
            out.append(_publique(entree))
            deja.add(entree.get('empreinte'))
    return out


def _images(model):
    try:
        from . import vision56106
        lot = vision56106.lot_courant()
    except Exception:   # noqa: BLE001
        return []
    if lot is None or not lot.pieces:
        return []
    images = getattr(model, '_images56106', None) or []
    bilan = lot.dernier() or {}
    out = []
    for p in lot.pieces:
        entree = {'nom': p.libelle()[:160], 'format': 'image' if p.ext != '.pdf' else 'pdf', 'empreinte': p.sha, 'octets': len(p.raw)}
        if images:
            entree.update(traitement='image_masquee', etat='admise', motif='', zones=int(bilan.get('zones') or 0))
        else:
            entree.update(traitement='texte_seul', etat='admise', motif=str(bilan.get('motif') or ''))
        out.append(entree)
    return out


def prendre():
    """Pièces de l'appel en cours (posées par ``garde_envoi``), retirées après lecture : le relevé les lit une fois."""
    pieces = PIECES_APPEL.get()
    PIECES_APPEL.set(None)
    return list(pieces or [])


def libelle_traitement(entree):
    if entree.get('etat') == 'bloquee':
        return TRAITEMENTS['bloquee'] + ' — ' + MESSAGES.get(entree.get('motif'), entree.get('motif') or '')
    texte = TRAITEMENTS.get(entree.get('traitement'), entree.get('traitement') or '')
    if entree.get('traitement') == 'image_masquee':
        texte += ' (%d zone%s)' % (int(entree.get('zones') or 0), 's' if int(entree.get('zones') or 0) > 1 else '')
    return texte

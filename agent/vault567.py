"""Coffre local chiffré (Fernet), compatible avec les secrets historiques.

La clé appartient au service et doit être sauvegardée avec le volume privé.
Ce chiffrement protège les fichiers copiés isolément ; il ne protège pas d'un
administrateur ou d'un processus disposant aussi de la clé du serveur.

5.6.117 (lot M) : sur un poste macOS, une NOUVELLE clé du coffre est rangée dans le trousseau de session (outil ``security``,
``agent/macos56117.py``) ; le fichier ``.master.key`` ne contient alors qu'une référence (``AXIORHUB-TROUSSEAU-V1:<compte>``), sans
secret : une copie du dossier (sauvegarde Time Machine, disque emporté) ne suffit plus à déchiffrer le coffre. Interface inchangée
(``write``, ``decrypt``). Une clé déjà rangée dans un fichier reste utilisée telle quelle (aucune migration, aucune suppression) ;
trousseau indisponible ou refusé : clé dans le fichier privé, comme sous Windows et Ubuntu. La sauvegarde chiffrée d'AxiorHub
(``sauvegarde5688``) emporte la clé réelle (``contenu_cle``) pour qu'une restauration sur un autre ordinateur reste possible.
"""
from contextlib import contextmanager
from . import portable
from .portable import fcntl   # 5.6.25 : verrous portables Linux / Windows
import os
from pathlib import Path
import tempfile

from .common import Stop

MAGIC = 'AXIORHUB-VAULT-V1:'
REFERENCE_TROUSSEAU = 'AXIORHUB-TROUSSEAU-V1:'
_CLES_TROUSSEAU = {}   # compte → clé, en mémoire seulement (évite un appel à ``security`` par secret lu)


def _compte_trousseau(keyfile):
    import hashlib
    return 'coffre-' + hashlib.sha256(str(Path(keyfile).resolve()).encode('utf-8')).hexdigest()[:24]


def contenu_cle(keyfile, trousseau=None):
    """Octets de la clé du coffre : le fichier lui-même, ou, s'il ne contient qu'une référence, la clé lue dans le trousseau macOS."""
    brut = Path(keyfile).read_bytes()
    texte = brut.strip().decode('ascii', 'replace')
    if not texte.startswith(REFERENCE_TROUSSEAU):
        return brut
    compte = texte[len(REFERENCE_TROUSSEAU):]
    if trousseau is None and compte in _CLES_TROUSSEAU:
        return _CLES_TROUSSEAU[compte]
    from .macos56117 import Trousseau, TrousseauErreur
    try:
        valeur = (trousseau or Trousseau()).lire(compte)
    except TrousseauErreur:
        valeur = None
    if not valeur:
        raise Stop('cle_coffre_absente_du_trousseau')
    if trousseau is None:
        _CLES_TROUSSEAU[compte] = valeur.encode('ascii')
    return valeur.encode('ascii')


def _nouvelle_cle(keyfile, trousseau=None):
    """Crée la clé du coffre : dans le trousseau sur un poste macOS (référence seule dans le fichier), sinon dans le fichier."""
    from cryptography.fernet import Fernet
    cle = Fernet.generate_key()
    from .macos56117 import Trousseau, TrousseauErreur, trousseau_actif
    if trousseau is not None or trousseau_actif():
        compte = _compte_trousseau(keyfile)
        try:
            (trousseau or Trousseau()).ecrire(compte, cle.decode('ascii'))
            _private_write(keyfile, (REFERENCE_TROUSSEAU + compte).encode('ascii') + b'\n')
            return
        except TrousseauErreur:
            import logging
            logging.getLogger('axiorhub').warning('Trousseau macOS indisponible : clé du coffre rangée dans un fichier privé.')
    _private_write(keyfile, cle)


def _fernet(key):
    try:
        from cryptography.fernet import Fernet
        return Fernet(key)
    except (ImportError, ValueError):
        raise Stop('coffre_chiffrement_indisponible') from None


def _private_write(path, data):
    fd, temp = tempfile.mkstemp(prefix='.secret-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
        os.chmod(path, 0o600)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write(path, value, limit=4096):
    path = Path(path)
    if path.is_symlink():
        raise Stop('secret_lien_symbolique_refuse')
    value = str(value or '').strip()
    if not value or len(value) > int(limit) or any(x in value for x in ('\n', '\r', '\0')):
        raise Stop('secret_invalide')
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    with (path.parent / '.vault.lock').open('a') as lock:
        os.chmod(path.parent / '.vault.lock', 0o600)
        fcntl.flock(lock, fcntl.LOCK_EX)
        keyfile = path.parent / '.master.key'
        if not keyfile.exists():
            try:
                _nouvelle_cle(keyfile)   # 5.6.117 (lot M) : trousseau macOS si possible
            except ImportError:
                raise Stop('coffre_chiffrement_indisponible') from None
        if keyfile.is_symlink() or portable.too_open(keyfile.stat().st_mode, 0o077):
            raise Stop('cle_coffre_permissions_incorrectes')
        token = _fernet(contenu_cle(keyfile)).encrypt(value.encode()).decode()
        _private_write(path, (MAGIC + token + '\n').encode())
    return str(path)


def decrypt(path, value):
    if not value.startswith(MAGIC):
        return value                         # import progressif, sans modifier un secret géré par root
    keyfile = Path(path).parent / '.master.key'
    if not keyfile.is_file() or keyfile.is_symlink() or portable.too_open(keyfile.stat().st_mode, 0o077):
        raise Stop('cle_coffre_absente_ou_permissions_incorrectes')
    try:
        return _fernet(contenu_cle(keyfile)).decrypt(value[len(MAGIC):].encode()).decode()
    except Stop:
        raise
    except Exception:
        raise Stop('secret_chiffre_non_dechiffrable') from None

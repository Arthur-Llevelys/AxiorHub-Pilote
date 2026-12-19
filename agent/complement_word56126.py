"""5.6.126 (lot WR, décision D1 de l'avocat du 18 décembre 2026) : le complément Word, téléchargé depuis la publication GitHub et installé
par un bouton.

Le complément Word existe depuis la 5.6.36 (``office5636`` : playbooks en modifications suivies, mémos, reformulation, clauses) ; il
fallait jusqu'ici télécharger le manifeste et le charger dans Word à la main. Désormais :

- **Paquet publié** : chaque version publiée porte ``axiorhub-complement-word-<version>.zip`` (``construire_paquet``), avec son empreinte
  (``.sha256``) et sa signature (``.sig``, clé de l'auteur, comme les installateurs). Il contient le modèle du manifeste
  (``manifeste-modele.xml`` : adresse du serveur et identifiant à compléter) et une notice.
- **« Installer dans Word »** (poste Windows ou Mac ; administrateur ou avocat) : le paquet de la version installée est téléchargé depuis
  ``github.com`` seulement, son empreinte puis sa signature sont vérifiées (``signature5661`` : un paquet non signé par la clé livrée n'est
  jamais utilisé) ; le modèle reçoit l'adresse HTTPS du cabinet (``office5636.base_office`` : version serveur, ou accès à distance en HTTPS
  sur un poste — Office exige HTTPS) ; le manifeste est écrit dans le dossier d'AxiorHub puis déclaré à Word POUR L'UTILISATEUR seulement :
  Windows, catalogue des compléments de développement de Word (``HKCU\\Software\\Microsoft\\Office\\16.0\\WEF\\Developer``) ; macOS, dossier
  ``wef`` du conteneur de Word. Rien n'est installé pour les autres utilisateurs ni dans le système ; « Retirer de Word » défait
  exactement ce qui a été fait.
- Sans adresse HTTPS : refus lisible (``complement_https_requis``) et marche à suivre ; version serveur (Linux) : le manifeste reste à
  télécharger pour les postes des avocats (bouton existant).
Le paquet ne contient aucun code exécutable : le volet reste servi par AxiorHub (même connexion, même jeton CSRF).
"""
from datetime import datetime, timezone
from html import escape as e
import hashlib
import io
from pathlib import Path
import sys
import uuid
import xml.etree.ElementTree as ET
import zipfile

from .common import Stop

PAQUET = 'axiorhub-complement-word-{v}.zip'
MODELE = 'manifeste-modele.xml'
NOTICE = 'LISEZMOI.txt'
FICHIER = 'axiorhub-word.xml'
ROLES = ('administrateur', 'avocat')
MAX_PAQUET = 2_000_000
MAX_MODELE = 200_000
CLE_WINDOWS = r'Software\Microsoft\Office\16.0\WEF\Developer'
WEF_MAC = Path.home() / 'Library' / 'Containers' / 'com.microsoft.Word' / 'Data' / 'Documents' / 'wef'
ETAT = 'complement_word56126:etat'
# marques du modèle (jamais une adresse réelle) : remplacées à l'installation par l'adresse HTTPS du cabinet
_BASE = 'https://axiorhub-hote.invalid/axiorhub-chemin'
MARQUES = {'base': '{{AXIORHUB_BASE}}', 'hote': '{{AXIORHUB_HOTE}}', 'id': '{{AXIORHUB_ID}}'}


def _ident(base):
    return str(uuid.uuid5(uuid.NAMESPACE_URL, 'axiorhub-word|' + base))     # même identifiant que ``office5636.manifest``


def modele():
    """Modèle du manifeste : celui d'``office5636.manifest``, adresse, hôte et identifiant remplacés par des marques."""
    from .office5636 import manifest
    texte = manifest({}, '', _BASE)
    texte = texte.replace(_ident(_BASE), MARQUES['id']).replace(_BASE, MARQUES['base']).replace('https://axiorhub-hote.invalid', 'https://' + MARQUES['hote'])
    if 'invalid' in texte:
        raise Stop('modele_complement_incomplet')
    return texte


def construire_paquet(version):
    """Octets du paquet publié (zip déterministe : dates fixes, ordre fixe)."""
    notice = ('Complément Word d’AxiorHub Pilote %s\n\nCe paquet est utilisé par le bouton « Installer dans Word » d’AxiorHub (page Complément '
              'Word) : AxiorHub vérifie son empreinte et sa signature, y inscrit l’adresse HTTPS de votre serveur AxiorHub puis le déclare à Word '
              'pour votre compte seulement. Il ne contient aucun programme.\n' % version)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for nom, texte in ((MODELE, modele()), (NOTICE, notice)):
            info = zipfile.ZipInfo(nom, date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, texte.encode('utf-8'))
    return out.getvalue()


def remplir(texte, base):
    """Manifeste final à partir du modèle et de l'adresse HTTPS du cabinet ; refus d'une adresse non HTTPS ou d'un modèle inattendu."""
    if not str(base).startswith('https://') or any(c in base for c in '<>"\'&{} \n\r\t'):
        raise Stop('complement_https_requis')
    if any(texte.count(m) == 0 for m in MARQUES.values()):
        raise Stop('modele_complement_invalide')
    hote = base[len('https://'):].split('/', 1)[0]
    final = texte.replace(MARQUES['id'], _ident(base)).replace(MARQUES['base'], base).replace(MARQUES['hote'], hote)
    try:
        racine = ET.fromstring(final.encode('utf-8'))
    except ET.ParseError:
        raise Stop('modele_complement_invalide') from None
    if not racine.tag.endswith('OfficeApp') or '{{' in final:
        raise Stop('modele_complement_invalide')
    return final


def plateforme():
    if sys.platform.startswith('win'):
        return 'windows'
    if sys.platform == 'darwin':
        return 'macos'
    return ''


# ------------------------------------------------------------------------------------------------ déclaration à Word (remplaçable en test)
def _win_ecrire(nom, valeur):
    import winreg
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, CLE_WINDOWS) as cle:
        winreg.SetValueEx(cle, nom, 0, winreg.REG_SZ, valeur)


def _win_effacer(nom):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_WINDOWS, 0, winreg.KEY_SET_VALUE) as cle:
            winreg.DeleteValue(cle, nom)
    except FileNotFoundError:
        pass


def _win_lire(nom):
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, CLE_WINDOWS) as cle:
            return winreg.QueryValueEx(cle, nom)[0]
    except FileNotFoundError:
        return ''


REGISTRE = {'ecrire': _win_ecrire, 'effacer': _win_effacer, 'lire': _win_lire}


def _dossier(desk):
    d = Path(desk.c['state_dir']) / 'complement-word'
    d.mkdir(parents=True, exist_ok=True)
    return d


def _etat(desk):
    v = desk.settings(ETAT, None)
    return v if isinstance(v, dict) else {}


def etat(desk):
    """``{'installe': bool, 'version', 'adresse', 'le', 'plateforme'}`` (déclaration encore présente dans Word, vérifiée)."""
    st = _etat(desk)
    present = False
    try:
        if st.get('plateforme') == 'windows' and st.get('id'):
            present = bool(REGISTRE['lire'](st['id']))
        elif st.get('plateforme') == 'macos' and st.get('chemin'):
            present = Path(st['chemin']).is_file()
    except OSError:
        present = False
    return {'installe': present, 'version': st.get('version', ''), 'adresse': st.get('adresse', ''), 'le': st.get('le', ''),
            'plateforme': plateforme()}


def telecharger_paquet(desk, version, fetch=None, nom=None):
    """Paquet de ``version`` depuis la publication GitHub, empreinte puis signature vérifiées ; rend ses octets. 5.6.126 (lot OO) : ``nom``
    d'un autre paquet publié (panneau ONLYOFFICE)."""
    from . import maj5661 as M
    from .signature5661 import SignatureError, verify_file
    dossier = _dossier(desk) / 'telechargement'
    dossier.mkdir(parents=True, exist_ok=True)
    nom = nom or PAQUET.format(v=version)
    get = fetch or M._download
    for suffixe in ('', '.sha256', '.sig'):
        try:
            get(M.DOWNLOAD.format(v=version, name=nom + suffixe), dossier / (nom + suffixe))
        except Stop:
            raise
        except Exception:   # noqa: BLE001 — absent de la publication (version antérieure) ou réseau indisponible
            raise Stop('complement_non_publie') from None
    cible = dossier / nom
    if cible.stat().st_size > MAX_PAQUET:
        raise Stop('fichier_trop_volumineux')
    raw = cible.read_bytes()
    mots = (dossier / (nom + '.sha256')).read_text(encoding='utf-8').split()
    attendue = mots[0].lower().lstrip('*') if mots else ''
    if hashlib.sha256(raw).hexdigest() != attendue:
        raise Stop('empreinte_differente')
    try:
        verify_file(cible, (dossier / (nom + '.sig')).read_bytes())
    except SignatureError as ex:
        raise Stop(str(ex)) from None
    return raw


def lire_modele(raw):
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            info = z.getinfo(MODELE)
            if info.file_size > MAX_MODELE:
                raise Stop('modele_complement_invalide')
            return z.read(MODELE).decode('utf-8')
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        raise Stop('modele_complement_invalide') from None


def installer(desk, owner, role, env, prefix, fetch=None):
    if role not in ROLES:
        raise Stop('role_insuffisant')
    quoi = plateforme()
    if not quoi:
        raise Stop('complement_poste_seulement')
    from .maj5661 import installed_version
    from .office5636 import base_office
    base = base_office(desk, env, prefix)
    if not base.startswith('https://'):
        raise Stop('complement_https_requis')
    version = installed_version()
    final = remplir(lire_modele(telecharger_paquet(desk, version, fetch)), base)
    ident = _ident(base)
    if quoi == 'windows':
        chemin = _dossier(desk) / FICHIER
        chemin.write_text(final, encoding='utf-8', newline='\n')
        REGISTRE['ecrire'](ident, str(chemin))
    else:
        WEF_MAC.mkdir(parents=True, exist_ok=True)
        chemin = WEF_MAC / FICHIER
        chemin.write_text(final, encoding='utf-8', newline='\n')
    st = {'plateforme': quoi, 'id': ident, 'chemin': str(chemin), 'version': version, 'adresse': base,
          'le': datetime.now(timezone.utc).replace(microsecond=0).isoformat(), 'par': owner}
    desk.setting(ETAT, st)
    desk.audit('complement_word56126_installe', {'version': version, 'plateforme': quoi})
    return {'ok': True, 'message': 'Complément installé dans Word pour votre compte : fermez puis rouvrez Word ; le bouton « AxiorHub » apparaît '
                                   'dans l’onglet Accueil (sinon : Insertion › Mes compléments › Dossier partagé ou Développeur).',
            'etat': etat(desk)}


def retirer(desk, owner, role):
    if role not in ROLES:
        raise Stop('role_insuffisant')
    st = _etat(desk)
    if st.get('plateforme') == 'windows' and st.get('id'):
        REGISTRE['effacer'](st['id'])
    if st.get('chemin'):
        try:
            p = Path(st['chemin'])
            if p.name == FICHIER and p.is_file():
                p.unlink()
        except OSError:
            pass
    desk.setting(ETAT, {})
    desk.audit('complement_word56126_retire', {'par': owner})
    return {'ok': True, 'message': 'Complément retiré de Word pour votre compte (fermez puis rouvrez Word).', 'etat': etat(desk)}


def section_html(desk, env, prefix, role):
    """Encart « Installer dans Word » de la page Complément Word (poste Windows ou Mac seulement)."""
    if not plateforme():
        return ''
    from .office5636 import base_office
    https = base_office(desk, env, prefix).startswith('https://')
    st = etat(desk)
    if role not in ROLES:
        return ''
    if st['installe']:
        corps = ('<p>Installé dans Word pour votre compte (version %s, serveur <code>%s</code>).</p><button type="button" class="ax-btn ghost m5-post" '
                 'data-api="m5636/office/retirer-de-word">Retirer de Word</button>') % (e(st['version']), e(st['adresse']))
    elif https:
        corps = ('<p>AxiorHub télécharge le complément publié avec cette version (site des versions d’AxiorHub sur GitHub), vérifie son empreinte '
                 'et sa signature, y inscrit l’adresse de ce serveur, puis le déclare à Word pour votre compte seulement.</p>'
                 '<button type="button" class="ax-btn m5-post" data-api="m5636/office/installer-dans-word">Installer dans Word</button>')
    else:
        corps = ('<p class="ax-alert">Word exige une adresse HTTPS : ouvrez d’abord l’accès à distance en HTTPS (Paramètres › Accès à distance), '
                 'puis revenez ici.</p>')
    return '<section class="ax-card" id="installer-dans-word"><h2>Installer d’un clic</h2>%s</section>' % corps

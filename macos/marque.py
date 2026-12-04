"""5.6.117 (lot M) : identité de l'application macOS — icône ``.icns`` et ``Info.plist`` d'``AxiorHub Pilote.app``.

- **Icône** : fichier ``.icns`` écrit en Python (aucun outil d'Apple nécessaire, donc vérifiable sous Windows et Linux) à partir de
  l'icône existante (``agent/static/axiorhub-icon-512.png``). Chaque taille est une image PNG rangée sous son type ICNS
  (``icp4`` 16 px … ``ic09`` 512 px, et les variantes « Retina » ``ic11`` à ``ic14``) ; macOS accepte les PNG dans ces entrées
  depuis 10.7. Les tailles sont produites par Pillow quand il est présent (construction) ; sans Pillow, seules les tailles déjà
  disponibles en PNG sont rangées et macOS met à l'échelle.
- **Info.plist** : identifiant ``com.axiorhub.pilote``, version, macOS 12 au minimum, schéma ``axiorhub://`` (liaison ChatGPT
  demandée par le serveur du cabinet, même règle que sous Windows : seul l'identifiant opaque est retenu par le lanceur).
"""
import io
from pathlib import Path
import plistlib
import struct

ROOT = Path(__file__).resolve().parents[1]
ICONE_SOURCE = ROOT / 'agent' / 'static' / 'axiorhub-icon-512.png'
ICONE_LIVREE = 'axiorhub.icns'
NOM = 'AxiorHub Pilote'
IDENTIFIANT = 'com.axiorhub.pilote'
MACOS_MINIMUM = '12.0'
# taille en pixels → types ICNS qui l'utilisent (taille simple, ou double d'une taille « Retina »)
TYPES = {16: ('icp4',), 32: ('icp5', 'ic11'), 64: ('icp6', 'ic12'), 128: ('ic07',), 256: ('ic08', 'ic13'), 512: ('ic09', 'ic14'),
         1024: ('ic10',)}
PNG_SIGNATURE = b'\x89PNG\r\n\x1a\n'


def taille_png(donnees):
    """(largeur, hauteur) lue dans l'en-tête IHDR ; ValueError si ce n'est pas un PNG."""
    if not donnees.startswith(PNG_SIGNATURE) or donnees[12:16] != b'IHDR':
        raise ValueError('png_invalide')
    return struct.unpack('>II', donnees[16:24])


def icns_depuis_pngs(pngs):
    """Fichier ``.icns`` à partir de {taille: octets PNG carrés}. Les tailles hors de ``TYPES`` sont ignorées."""
    entrees = []
    for taille in sorted(pngs):
        donnees = pngs[taille]
        largeur, hauteur = taille_png(donnees)
        if (largeur, hauteur) != (taille, taille):
            raise ValueError('taille_png_incoherente')
        for type_ in TYPES.get(taille, ()):
            entrees.append(type_.encode('ascii') + struct.pack('>I', len(donnees) + 8) + donnees)
    if not entrees:
        raise ValueError('aucune_taille_utilisable')
    corps = b''.join(entrees)
    return b'icns' + struct.pack('>I', len(corps) + 8) + corps


def lire_icns(donnees):
    """[(type, taille_png)] d'un fichier ``.icns`` (contrôle de la construction et des essais)."""
    if donnees[:4] != b'icns' or struct.unpack('>I', donnees[4:8])[0] != len(donnees):
        raise ValueError('icns_invalide')
    out, pos = [], 8
    while pos < len(donnees):
        type_, longueur = donnees[pos:pos + 4].decode('ascii'), struct.unpack('>I', donnees[pos + 4:pos + 8])[0]
        if longueur < 8 or pos + longueur > len(donnees):
            raise ValueError('icns_tronque')
        out.append((type_, taille_png(donnees[pos + 8:pos + longueur])[0]))
        pos += longueur
    return out


def pngs_pour_icns(source=ICONE_SOURCE, tailles=(16, 32, 64, 128, 256, 512)):
    """Tailles de l'icône : redimensionnées par Pillow s'il est présent, sinon seulement la taille de la source."""
    brut = Path(source).read_bytes()
    largeur = taille_png(brut)[0]
    try:
        from PIL import Image
    except ImportError:
        return {largeur: brut} if largeur in TYPES else {}
    image = Image.open(io.BytesIO(brut)).convert('RGBA')
    out = {}
    for taille in tailles:
        tampon = io.BytesIO()
        image.resize((taille, taille), Image.LANCZOS).save(tampon, format='PNG', optimize=True)
        out[taille] = tampon.getvalue()
    return out


def ecrire_icns(cible, source=ICONE_SOURCE):
    cible = Path(cible)
    cible.write_bytes(icns_depuis_pngs(pngs_pour_icns(source)))
    return cible


def info_plist(version, executable=NOM, architecture=None):
    """Clés propres à AxiorHub dans ``Info.plist`` (PyInstaller y ajoute les siennes)."""
    donnees = {
        'CFBundleName': NOM,
        'CFBundleDisplayName': NOM,
        'CFBundleIdentifier': IDENTIFIANT,
        'CFBundleExecutable': executable,
        'CFBundleIconFile': ICONE_LIVREE,
        'CFBundlePackageType': 'APPL',
        'CFBundleVersion': str(version),
        'CFBundleShortVersionString': str(version),
        'CFBundleInfoDictionaryVersion': '6.0',
        'CFBundleDevelopmentRegion': 'fr',
        'CFBundleURLTypes': [{'CFBundleURLName': IDENTIFIANT + '.liaison', 'CFBundleURLSchemes': ['axiorhub']}],
        'LSMinimumSystemVersion': MACOS_MINIMUM,
        'LSApplicationCategoryType': 'public.app-category.productivity',
        'NSHighResolutionCapable': True,
        'NSHumanReadableCopyright': 'AxiorHub Pilote — licence dans LICENSE',
        'LSEnvironment': {'PYTHONUTF8': '1'},
    }
    if architecture:
        donnees['LSArchitecturePriority'] = [architecture]
    return donnees


def info_plist_octets(version, **kw):
    return plistlib.dumps(info_plist(version, **kw), fmt=plistlib.FMT_XML, sort_keys=True)

"""5.6.117 (lot E) : avatars de la conversation vocale — galerie, prénom de l'avatar et « Mon image ».

Décision (demandes de l'avocat du 4 décembre 2026, cahier 5.6.117, lot E) :
- une galerie de vignettes remplace la liste « Portrait A / Portrait B », dans les options de la conversation vocale (``v568.js``) et dans
  Paramètres › Voix (aperçu) ;
- quatorze images fournies par l'auteur du projet (portraits au crayon de couleur, style animation en robe d'avocat, robots) sont livrées
  en WebP carrés, sans métadonnées, dans ``static/avatars117/`` (512 px, et 160 px pour les vignettes ; empreintes dans ``EMPREINTES``).
  Elles remplacent les douze portraits SVG dessinés au premier passage de ce lot : un compte qui en avait choisi un revient à l'avatar par
  défaut, sans erreur (``RETIRES``, ``assistant567.profile``) ;
- les deux portraits d'origine restent (``portrait_a``, ``portrait_b``) : un compte qui les avait choisis les garde ;
- chaque avatar a un prénom par défaut (``PRENOMS``, prénoms usuels inventés), modifiable par la personne pour son compte (``valider_prenom`` :
  1 à 30 caractères, lettres accentuées, espace, trait d'union, apostrophe) et rétablissable ; « Mon image » s'appelle « Assistant » par
  défaut. Ce prénom est celui de l'assistant à l'oral : titre du volet vocal, accueil, et consigne donnée au modèle déjà configuré pour la
  conversation vocale (``consigne_vocale``), pour que la personne puisse l'interpeller par son prénom. Il n'est envoyé nulle part ailleurs ;
- « Mon image » : la personne importe une photo ou une image (JPEG ou PNG, 2 Mo au plus), gardée sur son compte.

Garanties de « Mon image » :
- type lu dans la signature des octets et dans l'en-tête (jamais l'extension ni le type annoncé) ; SVG, GIF, WebP et tout autre contenu
  refusés ; dimensions bornées ;
- octets rangés dans la base du cabinet (table ``avatars56117_images``, une ligne par compte), jamais dans un dossier servi tel quel ;
- re-servie seulement à son propriétaire (``GET /api440/m5689/voix/avatar/image`` : le compte vient de la requête authentifiée, jamais d'un
  paramètre), avec ``Cache-Control: private, no-store``, ``Content-Disposition: inline`` et une CSP ``default-src 'none'; sandbox`` ; aucune
  image : 404 neutre. Elle n'est envoyée à aucun service, à aucun modèle d'IA, et n'entre pas dans l'export du cabinet (``EXPORT_EXCLUES``) ;
- écriture : version attendue (409 si l'image a changé ailleurs depuis l'ouverture de la page), clé d'idempotence, contrôle de la pause de
  l'IA (``pause5629.checkpoint``), audit sans contenu (type, dimensions, taille). Remplacer ou retirer l'image n'a lieu que sur l'action de la
  personne, confirmée à l'écran ; AxiorHub ne retire jamais une image de lui-même.

Limites : la bouche et les yeux ne s'animent que sur les portraits dessinés A et B ; une image (livrée ou importée) reçoit un halo qui suit
le niveau sonore de la voix Brindille et une légère « respiration » (aucune déformation de l'image). Avec une voix du serveur ou « moins
d'animations » demandé par le système, rien ne bouge.
"""
import base64
import binascii
from datetime import datetime, timezone
import hashlib
import hmac
import json
import re
import sqlite3
import unicodedata

from .common import Stop

# ------------------------------------------------------------------------------------------------ catalogue (mêmes clés que les scripts)
# (clé, libellé, prénom par défaut) ; image livrée : static/avatars117/<fichier>.webp et <fichier>-160.webp
ORIGINE = (('portrait_a', 'Portrait A', 'Inès'), ('portrait_b', 'Portrait B', 'Malik'))
PORTRAITS_IMAGES = (('portrait_01', 'Portrait 1', 'Samir'), ('portrait_02', 'Portrait 2', 'Julien'), ('portrait_03', 'Portrait 3', 'Moussa'),
                    ('portrait_04', 'Portrait 4', 'Kenji'), ('portrait_05', 'Portrait 5', 'Claire'), ('portrait_06', 'Portrait 6', 'Leïla'),
                    ('portrait_07', 'Portrait 7', 'Aminata'), ('portrait_08', 'Portrait 8', 'Yuna'), ('portrait_09', 'Portrait 9', 'Hélène'))
ANIMATION = (('animation_01', 'Style animation 1', 'Hugo'), ('animation_02', 'Style animation 2', 'Théo'), ('animation_03', 'Style animation 3', 'Camille'))
ROBOTS = (('robot_01', 'Robot 1', 'Alix'), ('robot_02', 'Robot 2', 'Sacha'))
MON_IMAGE = 'mon_image'
# 5.6.118 (lot N1) : type de voix de chaque avatar livré (vu sur les images) ; robots : voix claire (décision 10 de l'avocat).
VOIX = {'portrait_a': 'femme', 'portrait_b': 'homme', 'portrait_01': 'homme', 'portrait_02': 'homme', 'portrait_03': 'homme',
        'portrait_04': 'homme', 'portrait_05': 'femme', 'portrait_06': 'femme', 'portrait_07': 'femme', 'portrait_08': 'femme',
        'portrait_09': 'femme', 'animation_01': 'homme', 'animation_02': 'homme', 'animation_03': 'femme', 'robot_01': 'neutre',
        'robot_02': 'neutre'}
PRENOM_MON_IMAGE = 'Assistant'
# Avatar par défaut (demande de l'avocat du 4 décembre 2026) : le robot beige et bleu, pour tout compte qui n'a jamais choisi (valeur absente
# ou historique « icone »), qui avait un portrait retiré du catalogue ou dont « Mon image » n'existe plus. « Aucun » choisi est respecté.
DEFAUT = 'robot_01'
IMAGES = {k: k.replace('_', '-') for k, _, _ in PORTRAITS_IMAGES + ANIMATION + ROBOTS}
LIVRES = tuple(k for k, _, _ in ORIGINE + PORTRAITS_IMAGES + ANIMATION + ROBOTS)
DESSINES = LIVRES        # nom historique (5.6.117, premier passage) : avatars fournis par le logiciel
CLES = LIVRES + (MON_IMAGE,)
LIBELLES = {k: l for k, l, _ in ORIGINE + PORTRAITS_IMAGES + ANIMATION + ROBOTS}
LIBELLES[MON_IMAGE] = 'Mon image'
PRENOMS = {k: p for k, _, p in ORIGINE + PORTRAITS_IMAGES + ANIMATION + ROBOTS}
PRENOMS[MON_IMAGE] = PRENOM_MON_IMAGE
# Portraits SVG du premier passage (jamais publiés) : un choix enregistré revient à l'avatar par défaut, sans erreur
RETIRES = ('reel_helene', 'reel_karim', 'reel_awa', 'reel_bernard', 'reel_jia', 'reel_arjun', 'aquarelle_lina', 'aquarelle_malo',
           'aquarelle_iris', 'aquarelle_basile', 'aquarelle_nell', 'aquarelle_sacha')
TYPE_IMAGE = 'image/webp'
EMPREINTES = {   # sha256 des fichiers livrés (vérifiés par les tests et le diagnostic des fichiers embarqués)
    'animation-01-160.webp': '388b21516c9bf3157e892f1c654d51d968427f4aaf4cc7768eb4119a9e7c202a',
    'animation-01.webp': 'f67b1e819f2c0144e8ac21b81ab662a4a7fcaaf46e36e8c0038d60dd0ba43978',
    'animation-02-160.webp': '4a3a76fd183a531cc038a917a27cc17b8988f59ea15f5c78cc67537639abcb93',
    'animation-02.webp': 'ef61ce70945323bec00fc38183ee36f554b13844feb3b1203b67fbfba2dde38a',
    'animation-03-160.webp': '4bfc9e5935ec84bb5449d7f6cfdadecca626bf61c24592060d9058984a178557',
    'animation-03.webp': 'f119344fb01f4278fc89f7c75ad07aecb213803c82f8c936b77571f8d6830a5a',
    'portrait-01-160.webp': '0f66de104b73c6081d62e6e094f87d2ccba19c3a7a2c4eac16bef35dff6eb14b',
    'portrait-01.webp': 'a23121ae65ecaab1584bf2617fcb71bd96c1a54dcaa6b8f58269a618ab33c8c0',
    'portrait-02-160.webp': '5fb3a98997b87c6d2e4838e3d7ad5595303b09afce90fa4fee0fb3d311c7ca92',
    'portrait-02.webp': '0d93036052bece34ca61003a516997749f9e5780d071399a19aafd0b4c9c7e61',
    'portrait-03-160.webp': 'd27622a65931883956f623b4a333f1b8343451b460474151d0519bc23dc499ae',
    'portrait-03.webp': 'b073923e87043153297c630ab3217ed602982a58072a255e03589fb048485bcc',
    'portrait-04-160.webp': '096ff9e8b726748a24e8c6e8647f03222be1ed0413d255da5e77e245ed91a0ac',
    'portrait-04.webp': '96b998c0dc99be34cf3a71805dd1b0ce7c9bdbd688a9cd06fa3232c6502fdf4f',
    'portrait-05-160.webp': '637aa78d65cd6ba9f095592fce55c6527d357e231a5c52d42800eac10a7fc706',
    'portrait-05.webp': '33e1433abd47e21057d6b609a2f37357a0b733b1f3e7fa70e01d1dfe159aeb1a',
    'portrait-06-160.webp': '9bd12ca2cee64c56088e8e0ce58f365930145c4dcfb34e0b3b6fbd37ff012ada',
    'portrait-06.webp': 'fd6f6649f7111c1a17e3214c04d792c248e2c68b532ff135f9a91ed3fe2a1986',
    'portrait-07-160.webp': '8cb8ef1a070f494f7f63fcfb3f7bf9a96765d47a86ac9c6ffc8a793dc7fafa53',
    'portrait-07.webp': '754621181a40b042369f0f9b78b5870bd20b056130f3e64bdc23a2b6f0106ed4',
    'portrait-08-160.webp': 'b2e77b8c605fbef76cf9cf1230e5111fbf2140beb6a90a29dd00bdab54b8804f',
    'portrait-08.webp': '30112004208262e98a272e46f588c78a80671d5b4cc1938ec25b9795cd12439a',
    'portrait-09-160.webp': 'd4b02029cc377b64c4c2540549ca3de70eaab8e98a39e2c1650b96a4847875c3',
    'portrait-09.webp': '594de7869ab31700d3b1926d623d36bc80f8e59371390fb5ec793bc0160ec548',
    'robot-01-160.webp': '2c51821e7139173eb18a964ee0d7d13320a5c41aba2c0f1fa8321a937479286a',
    'robot-01.webp': '6fbf71596d2d86b44ba4985ec70eb1c4f4bffd0aa5ffc28e1ed5fc94d990094e',
    'robot-02-160.webp': '58f14801ec22f359f14c6f365be76b1dec6ce72e028c126f5a53bdfded2909bf',
    'robot-02.webp': '5b155f38cac519bee4f41f1490be91ebeb49a0f11ff2f980ec0fefb57bd96382',
}


def effectif(valeur, a_image=False):
    """Avatar réellement montré pour la valeur enregistrée : « aucun » si la personne l'a choisi, l'avatar livré choisi, « Mon image » si
    l'image existe ; sinon le défaut (robot)."""
    if valeur == 'aucun':
        return 'aucun'
    if valeur in LIVRES or (valeur == MON_IMAGE and a_image):
        return valeur
    return DEFAUT


def statiques():
    """Entrées de ``web440.STATIC`` (adresse → type) des images livrées."""
    out = {**{'/static/avatars117/' + nom: TYPE_IMAGE for nom in EMPREINTES}, '/static/avatars117/reperes.json': 'application/json'}
    for nom in variantes_produit_empreintes():   # 5.6.117 (lot E) : variantes « du produit » (pièces recalées hors ligne)
        out['/static/avatars117/variantes/' + nom] = TYPE_IMAGE
    if variantes_produit_empreintes():
        out['/static/avatars117/variantes.json'] = 'application/json'
    return out


def variantes_produit_empreintes():
    """{fichier: sha256} des variantes du produit déclarées dans ``static/avatars117/variantes.json`` (absent : aucune)."""
    from pathlib import Path
    chemin = Path(__file__).resolve().parent / 'static' / 'avatars117' / 'variantes.json'
    try:
        doc = json.loads(chemin.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return {v['fichier']: v['sha256'] for pieces in (doc.get('variantes') or {}).values() for v in pieces.values()
            if re.fullmatch(r'[a-z]+-\d\d-(entrouverte|ouverte|pensif)\.webp', str(v.get('fichier') or '')) and re.fullmatch(r'[0-9a-f]{64}', str(v.get('sha256') or ''))}


# ------------------------------------------------------------------------------------------------ prénom de l'avatar
PRENOM_MAX = 30
_PONCTUATION_PRENOM = " -'’"


def valider_prenom(texte):
    """Prénom saisi : espaces réduits, 1 à 30 caractères, lettres (accents compris), espace, trait d'union, apostrophe ; une lettre au moins.
    Rend le prénom propre ou Stop('prenom_avatar_invalide')."""
    if not isinstance(texte, str):
        raise Stop('prenom_avatar_invalide')
    propre = ' '.join(unicodedata.normalize('NFC', texte).split()).replace('’', "'")
    if not 1 <= len(propre) <= PRENOM_MAX or not any(c.isalpha() for c in propre) or not all(c.isalpha() or c in _PONCTUATION_PRENOM for c in propre):
        raise Stop('prenom_avatar_invalide')
    return propre


def appliquer_prenom(actuels, donnees):
    """``donnees`` = {'cle': avatar, 'prenom': texte | None} ; None ou vide : prénom d'origine rétabli. Rend le nouveau dictionnaire."""
    if not isinstance(donnees, dict) or str(donnees.get('cle') or '') not in CLES:
        raise Stop('prenom_avatar_invalide')
    out = {k: v for k, v in (actuels or {}).items() if k in CLES and isinstance(v, str)}
    cle, valeur = str(donnees['cle']), donnees.get('prenom')
    if valeur is None or (isinstance(valeur, str) and not valeur.strip()):
        out.pop(cle, None)
    else:
        propre = valider_prenom(valeur)
        if propre == PRENOMS[cle]:
            out.pop(cle, None)
        else:
            out[cle] = propre
    return out


def prenoms(profil):
    """Prénom de chaque avatar pour ce profil : choix de la personne, sinon le prénom d'origine."""
    propres = profil.get('avatar_prenoms') if isinstance(profil.get('avatar_prenoms'), dict) else {}
    return {k: (propres[k] if isinstance(propres.get(k), str) and propres[k] else PRENOMS[k]) for k in CLES}


def prenom_vocal(desk, owner):
    """Prénom de l'assistant à l'oral : celui de l'avatar choisi (« Mon image » seulement si l'image existe), sinon le nom de l'assistant."""
    from . import assistant567
    profil = assistant567.profile(desk, owner)
    avatar = effectif(str(profil.get('avatar') or ''), a_une_image(desk.db, owner))
    if avatar != 'aucun':
        return prenoms(profil)[avatar]
    return str(profil.get('name') or 'Pilote')


def consigne_vocale(desk, owner):
    """Consigne de la conversation vocale donnée au modèle déjà configuré (jamais à un autre service) : le prénom de l'assistant."""
    prenom = prenom_vocal(desk, owner)
    return {'prenom': prenom, 'consigne': ('Tu t’appelles %s. Quand l’utilisateur t’appelle par ce prénom (par exemple « %s », « Dis %s », « Hé %s »), '
                                           'c’est à toi qu’il parle : ce n’est ni une partie, ni un tiers, ni un mot de la question. Réponds sans répéter '
                                           'ton prénom à chaque phrase.') % (prenom, prenom, prenom, prenom)}


# ------------------------------------------------------------------------------------------------ « Mon image »
MAX_IMAGE = 2 * 1024 * 1024                      # octets décodés (2 Mo)
MAX_CORPS = (MAX_IMAGE * 4) // 3 + 4096          # corps JSON d'un dépôt (base64 + enveloppe)
COTE_MIN, COTE_MAX, RAPPORT_MAX = 48, 8192, 3.0
TYPES = {'png': 'image/png', 'jpeg': 'image/jpeg'}
CLE = re.compile(r'^[A-Za-z0-9_-]{8,80}$')
SCHEMA = '''
CREATE TABLE IF NOT EXISTS avatars56117_images(compte TEXT PRIMARY KEY, type TEXT NOT NULL, largeur INTEGER NOT NULL, hauteur INTEGER NOT NULL,
  octets INTEGER NOT NULL, sha256 TEXT NOT NULL, donnees BLOB NOT NULL, version INTEGER NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS avatars56117_recus(compte TEXT NOT NULL, route TEXT NOT NULL, cle TEXT NOT NULL, empreinte TEXT NOT NULL,
  reponse TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(compte, route, cle));
CREATE TABLE IF NOT EXISTS avatars56117_variantes(cle TEXT NOT NULL, nom TEXT NOT NULL, donnees BLOB NOT NULL, sha256 TEXT NOT NULL, octets INTEGER NOT NULL,
  residu REAL NOT NULL, dx REAL NOT NULL, dy REAL NOT NULL, echelle REAL NOT NULL, version INTEGER NOT NULL, auteur TEXT NOT NULL, updated TEXT NOT NULL,
  PRIMARY KEY(cle, nom));
'''
# Export du cabinet (5.6.108) : l'image est personnelle et n'est re-servie qu'à son propriétaire ; elle n'entre pas dans l'export.
# Les reçus d'idempotence sont exclus par leur famille (``export5688.FAMILLES_EXCLUES``).
EXPORT = ()
EXPORT_EXCLUES = (('avatars56117_images', 'Image personnelle de l’avatar vocal : propre au compte, re-servie à lui seul, jamais reprise dans '
                                          'un export du cabinet (5.6.117).'),
                  ('avatars56117_variantes', 'Variantes d’affichage des avatars livrés (bouche, yeux) : ressources d’interface du cabinet, '
                                             'sans contenu propre aux dossiers (5.6.117).'))
MESSAGES = {
    'avatar_image_type': 'Ce fichier n’est pas une image JPEG ou PNG. Les images SVG sont refusées : elles peuvent contenir des scripts.',
    'avatar_image_trop_lourde': 'L’image dépasse 2 Mo : réduisez-la, puis recommencez.',
    'avatar_image_dimensions': 'L’image doit mesurer entre 48 et 8192 pixels de côté, et ne pas être plus de trois fois plus large que haute.',
    'avatar_image_absente': 'Aucune image n’est enregistrée pour votre compte.',
    'avatar_image_modifiee': 'Votre image a changé depuis l’ouverture de la page : rechargez-la, puis recommencez.',
    'version_requise': 'La version lue est nécessaire pour enregistrer : rechargez la page.',
    'cle_idempotence_requise': 'Cette action demande une clé d’essai valide.',
    'cle_idempotence_deja_utilisee': 'Cette clé a déjà servi à une autre action.',
    'requete_trop_longue': 'Le fichier envoyé est trop lourd.',
    'variante_inconnue': 'Variante inconnue : bouche entrouverte, bouche ouverte, bouche arrondie, yeux fermés, attentif ou pensif.',
    'variante_avatar_inconnu': 'Les variantes ne concernent que les portraits livrés avec AxiorHub.',
    'variante_type': 'L’image recalée doit être un PNG de 512 × 512 pixels (préparé par la page) : rechargez la page, puis recommencez.',
    'variante_non_superposable': 'Cette image ne se superpose pas au portrait : régénérez-la avec le même cadrage, le même fond et le même vêtement.',
    'variante_absente': 'Aucune variante de ce type n’est enregistrée pour ce portrait.',
    'variante_modifiee': 'Cette variante a changé depuis l’ouverture de la page : rechargez-la, puis recommencez.',
    'role_insuffisant': 'Seul un administrateur dépose ou retire les variantes des portraits.',
}
STATUTS = {'avatar_image_absente': '404 Not Found', 'avatar_image_modifiee': '409 Conflict', 'cle_idempotence_deja_utilisee': '409 Conflict',
           'variante_absente': '404 Not Found', 'variante_modifiee': '409 Conflict', 'variante_non_superposable': '422 Unprocessable Entity',
           'requete_trop_longue': '413 Payload Too Large'}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _compte(owner):
    return str(owner or 'cabinet')[:200]


def schema(desk):
    """Création idempotente, sur une écriture seulement (jamais pendant un affichage)."""
    desk.db.executescript(SCHEMA)


def detecter(octets):
    """(sorte, largeur, hauteur) d'après la signature et l'en-tête ; Stop('avatar_image_type') pour tout autre contenu (SVG compris).
    Même lecteur d'en-tête que le logo du cabinet (``identite56106.detecter``), restreint ici au JPEG et au PNG."""
    from .identite56106 import detecter as lire_entete
    b = bytes(octets or b'')
    if not (b.startswith(b'\x89PNG\r\n\x1a\n') or b.startswith(b'\xff\xd8\xff')):
        raise Stop('avatar_image_type')
    try:
        sorte, largeur, hauteur = lire_entete(b)
    except Stop:
        raise Stop('avatar_image_type') from None
    if sorte not in TYPES:
        raise Stop('avatar_image_type')
    return sorte, largeur, hauteur


def valider(octets):
    """Contrôles complets : taille, signature, dimensions, rapport. Rend {'type', 'largeur', 'hauteur', 'octets', 'sha256'}."""
    if not octets:
        raise Stop('avatar_image_type')
    if len(octets) > MAX_IMAGE:
        raise Stop('avatar_image_trop_lourde')
    sorte, largeur, hauteur = detecter(octets)
    if not (COTE_MIN <= largeur <= COTE_MAX and COTE_MIN <= hauteur <= COTE_MAX) or max(largeur, hauteur) / min(largeur, hauteur) > RAPPORT_MAX:
        raise Stop('avatar_image_dimensions')
    return {'type': TYPES[sorte], 'largeur': largeur, 'hauteur': hauteur, 'octets': len(octets), 'sha256': hashlib.sha256(octets).hexdigest()}


def decoder(donnees):
    """Contenu base64 (avec ou sans en-tête « data:…;base64, ») ; le type annoncé n'est jamais cru."""
    texte = str(donnees or '')
    if texte.startswith('data:'):
        texte = texte.split(',', 1)[1] if ',' in texte else ''
    if len(texte) > (MAX_IMAGE * 4) // 3 + 8:
        raise Stop('avatar_image_trop_lourde')
    try:
        return base64.b64decode(texte, validate=True)
    except (binascii.Error, ValueError):
        raise Stop('avatar_image_type') from None


def _ligne(db, owner):
    try:
        return db.execute('SELECT type, largeur, hauteur, octets, sha256, version, updated FROM avatars56117_images WHERE compte=?',
                          (_compte(owner),)).fetchone()
    except sqlite3.OperationalError:      # table encore absente : aucune image n'a jamais été importée
        return None


def meta(desk, owner):
    """Métadonnées de l'image du compte (sans les octets), ou None."""
    row = _ligne(desk.db, owner)
    if not row:
        return None
    return {'type': row[0], 'largeur': row[1], 'hauteur': row[2], 'octets': row[3], 'empreinte': str(row[4])[:16], 'version': row[5],
            'modifiee': row[6]}


def version(desk, owner):
    row = _ligne(desk.db, owner)
    return int(row[5]) if row else 0


def a_une_image(db, owner):
    """Pour une connexion quelconque (lecture seule comprise) : le compte a-t-il une image ?"""
    return _ligne(db, owner) is not None


def image(desk, owner):
    """(type, octets) de l'image du compte, ou Stop('avatar_image_absente') — même réponse neutre qu'il n'y en ait jamais eu ou qu'elle ait
    été retirée. Le type servi est relu dans les octets ; un contenu altéré (empreinte différente) n'est jamais servi."""
    try:
        row = desk.db.execute('SELECT sha256, donnees FROM avatars56117_images WHERE compte=?', (_compte(owner),)).fetchone()
    except sqlite3.OperationalError:
        row = None
    if not row:
        raise Stop('avatar_image_absente')
    octets = bytes(row[1])
    if hashlib.sha256(octets).hexdigest() != row[0]:
        raise Stop('avatar_image_absente')
    return TYPES[detecter(octets)[0]], octets


def _attendue(desk, owner, valeur):
    if valeur is None or not re.fullmatch(r'\d{1,9}', str(valeur)):
        raise Stop('version_requise')
    if int(valeur) != version(desk, owner):
        raise Stop('avatar_image_modifiee')


def deposer(desk, owner, attendue, donnees):
    """Importe (ou remplace, sur l'action confirmée de la personne) l'image du compte. Rend les métadonnées et la nouvelle version."""
    from .pause5629 import checkpoint
    octets = decoder(donnees)
    m = valider(octets)
    schema(desk)
    _attendue(desk, owner, attendue)
    checkpoint(desk)
    actuelle = _ligne(desk.db, owner)
    if actuelle and actuelle[4] == m['sha256']:
        return {'enregistre': True, 'inchange': True, 'image': meta(desk, owner), 'message': 'Cette image est déjà la vôtre.'}
    nouvelle = (int(actuelle[5]) if actuelle else 0) + 1
    desk.db.execute('INSERT OR REPLACE INTO avatars56117_images VALUES(?,?,?,?,?,?,?,?,?)',
                    (_compte(owner), m['type'], m['largeur'], m['hauteur'], m['octets'], m['sha256'], sqlite3.Binary(octets), nouvelle, _now()))
    desk.db.commit()
    desk.audit('avatar56117_image', {'action': 'remplacer' if actuelle else 'importer', 'owner_hash': hashlib.sha256(_compte(owner).encode()).hexdigest(),
                                     'type': m['type'], 'largeur': m['largeur'], 'hauteur': m['hauteur'], 'octets': m['octets']})
    return {'enregistre': True, 'image': meta(desk, owner), 'message': 'Image enregistrée pour votre compte. Elle n’est montrée qu’à vous.'}


def retirer(desk, owner, attendue):
    """Retire l'image du compte, sur la demande confirmée de la personne. Un avatar « Mon image » choisi revient à « Aucun avatar »."""
    from .pause5629 import checkpoint
    from . import assistant567
    schema(desk)
    _attendue(desk, owner, attendue)
    if not _ligne(desk.db, owner):
        raise Stop('avatar_image_absente')
    checkpoint(desk)
    desk.db.execute('DELETE FROM avatars56117_images WHERE compte=?', (_compte(owner),))
    desk.db.commit()
    desk.audit('avatar56117_image', {'action': 'retirer', 'owner_hash': hashlib.sha256(_compte(owner).encode()).hexdigest()})
    if assistant567.profile(desk, owner).get('avatar') == MON_IMAGE:
        assistant567.save_profile(desk, {'avatar': 'icone'}, owner)   # retour au défaut (robot), comme un compte qui n'a jamais choisi
    return {'enregistre': True, 'image': None, 'message': 'Image retirée. L’avatar de la conversation est revenu au robot par défaut.'}


# ------------------------------------------------------------------------------------------------ variantes déposées (administrateur)
# Variantes communes au cabinet pour chaque image livrée : la page les recale sur le portrait (translation et léger changement d'échelle,
# par corrélation hors bouche et hors yeux) et envoie l'image recalée en PNG 512 × 512. Le serveur ne fait confiance à rien : il relit le
# PNG (lecteur en Python pur, aucune dépendance : Pillow n'est pas une dépendance du serveur), le compare à la référence 64 × 64 du portrait
# en dehors des zones de la bouche et des yeux (masque tiré des repères) et refuse une image qui ne se superpose pas.
VARIANTES = (('bouche_entrouverte', 'Bouche entrouverte', 'seule la bouche est entrouverte'),
             ('bouche_ouverte', 'Bouche ouverte (« a »)', 'seule la bouche est ouverte comme pour dire « a »'),
             ('bouche_o', 'Bouche arrondie (« o »)', 'seule la bouche est arrondie comme pour dire « o »'),
             ('yeux_fermes', 'Yeux fermés', 'seuls les yeux sont fermés, le reste du visage ne bouge pas'),
             ('attentif', 'Attentif', 'seuls les sourcils sont un peu levés, regard attentif'),
             ('pensif', 'Pensif', 'seuls les sourcils et le regard changent : air pensif'))
NOMS_VARIANTES = tuple(n for n, _, _ in VARIANTES)
CONSIGNE_VARIANTE = 'Exactement le même portrait, même cadrage, même fond, même vêtement ; %s.'
MAX_VARIANTE_SOURCE = 4 * 1024 * 1024            # fichier choisi par l'administrateur (contrôlé par la page avant recalage)
MAX_VARIANTE = 3 * 1024 * 1024                   # PNG recalé reçu
MAX_CORPS_VARIANTE = (MAX_VARIANTE * 4) // 3 + 8192
COTE_VARIANTE = 512
SEUIL_RESIDU = 7.5                               # écart moyen admis (0-255) hors bouche et hors yeux, sur 64 × 64 (même image : 1,4 ; échelle 5 % : 8)


def lire_png(octets):
    """(largeur, hauteur, lignes) d'un PNG 8 bits RVB ou RVBA non entrelacé ; lignes = liste de bytearray RVBA. Stop('variante_type') sinon."""
    import struct
    import zlib
    b = bytes(octets or b'')
    if not b.startswith(b'\x89PNG\r\n\x1a\n'):
        raise Stop('variante_type')
    i, entete, donnees = 8, None, []
    while i + 8 <= len(b):
        longueur, genre = struct.unpack('>I4s', b[i:i + 8])
        corps = b[i + 8:i + 8 + longueur]
        if len(corps) != longueur:
            raise Stop('variante_type')
        if genre == b'IHDR':
            entete = struct.unpack('>IIBBBBB', corps)
        elif genre == b'IDAT':
            donnees.append(corps)
        elif genre == b'IEND':
            break
        i += 12 + longueur
    if not entete:
        raise Stop('variante_type')
    w, h, prof, couleur, _, _, entrelace = entete
    if prof != 8 or couleur not in (2, 6) or entrelace or not (0 < w <= 4096 and 0 < h <= 4096):
        raise Stop('variante_type')
    n = 4 if couleur == 6 else 3
    try:
        brut = zlib.decompress(b''.join(donnees))
    except zlib.error:
        raise Stop('variante_type') from None
    pas = w * n
    if len(brut) < h * (pas + 1):
        raise Stop('variante_type')
    lignes, prec = [], bytearray(pas)
    for y in range(h):
        filtre, ligne = brut[y * (pas + 1)], bytearray(brut[y * (pas + 1) + 1:(y + 1) * (pas + 1)])
        if filtre == 1:
            for x in range(n, pas):
                ligne[x] = (ligne[x] + ligne[x - n]) & 255
        elif filtre == 2:
            ligne = bytearray((a + c) & 255 for a, c in zip(ligne, prec))
        elif filtre == 3:
            for x in range(pas):
                ligne[x] = (ligne[x] + ((ligne[x - n] if x >= n else 0) + prec[x]) // 2) & 255
        elif filtre == 4:
            for x in range(pas):
                a = ligne[x - n] if x >= n else 0
                c0 = prec[x - n] if x >= n else 0
                bb = prec[x]
                pp = a + bb - c0
                pa, pb, pc = abs(pp - a), abs(pp - bb), abs(pp - c0)
                ligne[x] = (ligne[x] + (a if pa <= pb and pa <= pc else bb if pb <= pc else c0)) & 255
        elif filtre != 0:
            raise Stop('variante_type')
        lignes.append(ligne)
        prec = ligne
    if n == 3:
        lignes = [bytearray(v for k in range(0, pas, 3) for v in (l[k], l[k + 1], l[k + 2], 255)) for l in lignes]
    return w, h, lignes


def gris64(w, h, lignes):
    """Luminance moyenne par blocs (64 × 64), quatre points par bloc (même formule que les références)."""
    out = bytearray(64 * 64)
    bx, by = w / 64, h / 64
    for j in range(64):
        for i in range(64):
            s = 0
            for fy, fx in ((0.25, 0.25), (0.25, 0.75), (0.75, 0.25), (0.75, 0.75)):
                y, x = int((j + fy) * by), int((i + fx) * bx)
                o = x * 4
                l = lignes[y]
                s += (l[o] * 299 + l[o + 1] * 587 + l[o + 2] * 114) // 1000
            out[j * 64 + i] = s // 4
    return out


def _references():
    from pathlib import Path
    doc = json.loads((Path(__file__).resolve().parent / 'avatars56117_references.json').read_text(encoding='utf-8'))
    return {k: base64.b64decode(v) for k, v in doc['references'].items()}


def _reperes():
    from pathlib import Path
    return json.loads((Path(__file__).resolve().parent / 'static' / 'avatars117' / 'reperes.json').read_text(encoding='utf-8'))['reperes']


def masque64(cle):
    """Masque 64 × 64 (1 = comparé) : tout le portrait sauf la bouche (et le menton) et les yeux avec les sourcils, élargis."""
    R = _reperes()[IMAGES[cle]]
    zones = []
    if R.get('type') == 'robot':
        zones.append(R['ecran'])
    else:
        b = R['bouche']
        zones.append([b['g'][0] - 0.06, b['h'][1] - 0.05, b['d'][0] + 0.06, R['menton'][1] + 0.04])
        for Y, S in zip(R['yeux'], R['sourcils']):
            zones.append([min(Y['boite'][0], S[0]) - 0.04, S[1] - 0.04, max(Y['boite'][2], S[2]) + 0.04, Y['boite'][3] + 0.04])
    m = bytearray(64 * 64)
    for j in range(64):
        for i in range(64):
            x, y = (i + 0.5) / 64, (j + 0.5) / 64
            m[j * 64 + i] = 0 if any(z[0] <= x <= z[2] and z[1] <= y <= z[3] for z in zones) else 1
    return m


def residu(cle, gris):
    """(écart au recalage reçu, meilleur écart à ±1 pixel) entre une image 64 × 64 et la référence du portrait, hors zones masquées (0-255)."""
    ref, m = _references()[IMAGES[cle]], masque64(cle)
    ecarts = {}
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            total = n = 0
            for j in range(2, 62):
                for i in range(2, 62):
                    k = j * 64 + i
                    if m[k]:
                        total += abs(ref[k] - gris[(j + dy) * 64 + i + dx])
                        n += 1
            ecarts[(dx, dy)] = total / max(1, n)
    return round(ecarts[(0, 0)], 2), round(min(ecarts.values()), 2)


def superposable(cle, gris):
    """Rend l'écart si l'image se superpose au portrait ; Stop('variante_non_superposable') si le reste du visage diffère (écart trop grand)
    ou si un décalage subsiste (un pixel à 64 × 64, soit 8 pixels du portrait, ferait mieux de plus de 1,5)."""
    ecart, meilleur = residu(cle, gris)
    if ecart > SEUIL_RESIDU or ecart - meilleur > 1.5:
        raise Stop('variante_non_superposable')
    return ecart


def variantes_de(desk, cle=None):
    """{cle: {nom: jeton de version}} des variantes enregistrées (lecture seule ; table absente : aucune)."""
    try:
        rows = desk.db.execute('SELECT cle, nom, sha256, version FROM avatars56117_variantes' + (' WHERE cle=?' if cle else ''), ((cle,) if cle else ())).fetchall()
    except sqlite3.OperationalError:
        rows = []
    out = {}
    for c, n, sha, v in rows:
        out.setdefault(c, {})[n] = '%d-%s' % (v, sha[:12])
    return out


def deposer_variante(desk, owner, cle, nom, attendue, donnees, recalage=None):
    """Enregistre une variante recalée par la page, après contrôle du PNG et de sa superposition au portrait (administrateur)."""
    from .pause5629 import checkpoint
    if cle not in IMAGES:
        raise Stop('variante_avatar_inconnu')
    if nom not in NOMS_VARIANTES:
        raise Stop('variante_inconnue')
    texte = str(donnees or '')
    if texte.startswith('data:'):
        texte = texte.split(',', 1)[1] if ',' in texte else ''
    if len(texte) > (MAX_VARIANTE * 4) // 3 + 8:
        raise Stop('requete_trop_longue')
    try:
        octets = base64.b64decode(texte, validate=True)
    except (binascii.Error, ValueError):
        raise Stop('variante_type') from None
    w, h, lignes = lire_png(octets)
    if (w, h) != (COTE_VARIANTE, COTE_VARIANTE):
        raise Stop('variante_type')
    ecart = superposable(cle, gris64(w, h, lignes))
    schema(desk)
    row = desk.db.execute('SELECT version FROM avatars56117_variantes WHERE cle=? AND nom=?', (cle, nom)).fetchone()
    actuelle = int(row[0]) if row else 0
    if attendue is None or not re.fullmatch(r'\d{1,9}', str(attendue)):
        raise Stop('version_requise')
    if int(attendue) != actuelle:
        raise Stop('variante_modifiee')
    checkpoint(desk)
    r = recalage if isinstance(recalage, dict) else {}
    nombre = lambda k, d: float(r.get(k)) if isinstance(r.get(k), (int, float)) and abs(float(r.get(k))) < 1000 else d
    sha = hashlib.sha256(octets).hexdigest()
    desk.db.execute('INSERT OR REPLACE INTO avatars56117_variantes VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                    (cle, nom, sqlite3.Binary(octets), sha, len(octets), ecart, nombre('dx', 0.0), nombre('dy', 0.0), nombre('echelle', 1.0), actuelle + 1,
                     hashlib.sha256(_compte(owner).encode()).hexdigest(), _now()))
    desk.db.commit()
    desk.audit('avatar56117_variante', {'action': 'remplacer' if row else 'deposer', 'cle': cle, 'nom': nom, 'octets': len(octets), 'residu': ecart})
    return {'enregistre': True, 'cle': cle, 'nom': nom, 'version': actuelle + 1, 'residu': ecart, 'variantes': variantes_de(desk, cle).get(cle, {}),
            'message': 'Variante enregistrée : elle se superpose au portrait (écart %.1f).' % ecart}


def retirer_variante(desk, owner, cle, nom, attendue):
    """Retire une variante, sur la demande confirmée d'un administrateur ; le portrait revient à la déformation pour cette zone."""
    from .pause5629 import checkpoint
    if cle not in IMAGES or nom not in NOMS_VARIANTES:
        raise Stop('variante_inconnue')
    schema(desk)
    row = desk.db.execute('SELECT version FROM avatars56117_variantes WHERE cle=? AND nom=?', (cle, nom)).fetchone()
    if not row:
        raise Stop('variante_absente')
    if attendue is None or str(attendue) != str(row[0]):
        raise Stop('variante_modifiee')
    checkpoint(desk)
    desk.db.execute('DELETE FROM avatars56117_variantes WHERE cle=? AND nom=?', (cle, nom))
    desk.db.commit()
    desk.audit('avatar56117_variante', {'action': 'retirer', 'cle': cle, 'nom': nom})
    return {'enregistre': True, 'cle': cle, 'nom': nom, 'variantes': variantes_de(desk, cle).get(cle, {}), 'message': 'Variante retirée.'}


def variante(desk, cle, nom):
    try:
        row = desk.db.execute('SELECT donnees, sha256 FROM avatars56117_variantes WHERE cle=? AND nom=?', (str(cle), str(nom))).fetchone()
    except sqlite3.OperationalError:
        row = None
    if not row or hashlib.sha256(bytes(row[0])).hexdigest() != row[1]:
        raise Stop('variante_absente')
    return bytes(row[0])


# ------------------------------------------------------------------------------------------------ routes (domaine ``m5689/voix``)
ROUTE_IMAGE = 'voix/avatar/image'
ROUTE_RETIRER = 'voix/avatar/image/retirer'
ROUTE_VARIANTE = 'voix/avatar/variante'
ROUTE_VARIANTE_RETIRER = 'voix/avatar/variante/retirer'
ROUTE_VARIANTES = 'voix/avatar/variantes'
ROUTES = (ROUTE_IMAGE, ROUTE_RETIRER, ROUTE_VARIANTE, ROUTE_VARIANTE_RETIRER, ROUTE_VARIANTES)
ROUTES_ADMIN = (ROUTE_VARIANTE, ROUTE_VARIANTE_RETIRER)   # en écriture seulement


def _out(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def _corps(env, auth, limite):
    """Corps JSON borné (borne propre au dépôt d'une image) ; mêmes contrôles d'origine et de jeton CSRF que ``web440.check_post``."""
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


def api(env, desk, auth, route, method, owner, role='avocat', args=None):
    """``GET voix/avatar/image`` (l'image du compte, à lui seul) ; ``POST voix/avatar/image`` (importer ou remplacer) ;
    ``POST voix/avatar/image/retirer`` ; variantes des portraits livrés : ``GET voix/avatar/variantes`` (liste) et ``GET voix/avatar/variante``
    (comptes du cabinet), ``POST voix/avatar/variante`` et ``…/retirer`` (administrateur). Erreurs : JSON français, jamais un code affiché."""
    args = args or {}
    try:
        if method in ('GET', 'HEAD') and route == ROUTE_VARIANTES:
            cle = str(args.get('cle') or '')
            return _out({'variantes': variantes_de(desk, cle or None).get(cle, {}) if cle else variantes_de(desk)})
        if method in ('GET', 'HEAD') and route == ROUTE_VARIANTE:
            octets = variante(desk, str(args.get('cle') or ''), str(args.get('nom') or ''))
            return {'status': '200 OK', 'kind': 'image/png', 'body': octets if method == 'GET' else b'',
                    'headers': [('Cache-Control', 'private, max-age=3600'), ('Content-Disposition', 'inline')], 'csp': "default-src 'none'; sandbox"}
        if method in ('GET', 'HEAD'):
            if route != ROUTE_IMAGE:
                raise Stop('route_inconnue')
            kind, octets = image(desk, owner)
            return {'status': '200 OK', 'kind': kind, 'body': octets if method == 'GET' else b'',
                    'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'inline')], 'csp': "default-src 'none'; sandbox"}
        if method != 'POST':
            raise Stop('methode_refusee')
        if route in ROUTES_ADMIN and role != 'administrateur':
            raise Stop('role_insuffisant')
        data = _corps(env, auth, MAX_CORPS if route == ROUTE_IMAGE else MAX_CORPS_VARIANTE if route == ROUTE_VARIANTE else 4096)
        cle = str(data.get('cle') or '')
        if not CLE.fullmatch(cle):
            raise Stop('cle_idempotence_requise')
        empreinte = hashlib.sha256(json.dumps([route, {k: (hashlib.sha256(str(v).encode()).hexdigest() if k == 'donnees' else v)
                                                       for k, v in data.items() if k != 'cle'}], sort_keys=True, default=str).encode()).hexdigest()
        schema(desk)
        recu = desk.db.execute('SELECT empreinte, reponse FROM avatars56117_recus WHERE compte=? AND route=? AND cle=?', (_compte(owner), route, cle)).fetchone()
        if recu:
            if recu[0] != empreinte:
                raise Stop('cle_idempotence_deja_utilisee')
            return _out(json.loads(recu[1]))
        if route == ROUTE_IMAGE:
            out = deposer(desk, owner, data.get('version'), data.get('donnees'))
        elif route == ROUTE_RETIRER:
            out = retirer(desk, owner, data.get('version'))
        elif route == ROUTE_VARIANTE:
            out = deposer_variante(desk, owner, str(data.get('avatar') or ''), str(data.get('nom') or ''), data.get('version'), data.get('donnees'), data.get('recalage'))
        elif route == ROUTE_VARIANTE_RETIRER:
            out = retirer_variante(desk, owner, str(data.get('avatar') or ''), str(data.get('nom') or ''), data.get('version'))
        else:
            raise Stop('route_inconnue')
        desk.db.execute('INSERT OR IGNORE INTO avatars56117_recus VALUES(?,?,?,?,?,?)', (_compte(owner), route, cle, empreinte, json.dumps(out, ensure_ascii=False), _now()))
        desk.db.commit()
        return _out(out)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if method in ('GET', 'HEAD') and code in ('avatar_image_absente', 'route_inconnue', 'variante_absente'):
            return _out({'error': 'introuvable', 'message': 'Élément introuvable.'}, '404 Not Found')
        message = MESSAGES.get(code)
        if not message:
            from .web import REASONS
            from .erreurs5634 import explain
            message = REASONS.get(code) or explain(code, getattr(ex, 'detail', None))
        statut = STATUTS.get(code) or ('403 Forbidden' if code in ('origine_ou_csrf_refuse', 'role_insuffisant') else
                                       '405 Method Not Allowed' if code == 'methode_refusee' else
                                       '404 Not Found' if code == 'route_inconnue' else '400 Bad Request')
        return _out({'error': code, 'message': message}, statut)

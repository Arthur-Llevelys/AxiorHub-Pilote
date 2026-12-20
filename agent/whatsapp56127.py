"""5.6.127 (lot WA, voie 1) : importer une discussion WhatsApp exportée dans un dossier.

Demande de l'avocat (19 décembre 2026) : gérer les discussions WhatsApp — messages textes, vocaux, images. Voie retenue en premier :
l'export de WhatsApp (discussion › Plus › Exporter la discussion, avec médias), qui reste au cabinet, sans compte Meta.

Ce module ne fait que LIRE l'export et FABRIQUER la pièce ; il ne modifie jamais le fichier d'origine :

- ``lire_export(nom, raw)`` : un ``.zip`` (fichier texte de la discussion + médias) ou le ``.txt`` seul ; formats Android et iPhone, en
  français et en anglais, dates jour/mois ou mois/jour (déduites de l'ensemble du fichier), heures sur 24 h ou AM/PM, messages sur
  plusieurs lignes, marques invisibles d'iPhone (U+200E), pièces jointes (« (fichier joint) », « <attached: …> », « <pièce jointe : …> »),
  médias non exportés (« <Média omis> »), messages supprimés et modifiés, messages du système (chiffrement, groupe) ;
- ``pdf(discussion, …)`` : pièce PDF présentable — en-tête (participants, période, fichier d'origine et son empreinte SHA-256, mode de
  production), messages datés dans l'ordre avec leur auteur, **photos JPEG intégrées telles quelles** (aucune recompression), vocaux
  avec leur transcription marquée « automatique, à vérifier » (ou « non transcrit »), autres médias cités par leur nom ; pages
  numérotées. Police standard des PDF : les émojis et caractères hors de l'alphabet latin sont remplacés par une marque visible, et
  l'en-tête le dit (le texte exact reste dans l'export d'origine, dont l'empreinte figure en tête).

L'import dans un dossier (copie des médias, transcription des vocaux sur le poste, inscription au registre des pièces sur le numéro
choisi par l'avocat) est dans ``whatsapp_import56127``.
"""
from datetime import datetime
import hashlib
import io
from pathlib import PurePosixPath
import re
import textwrap
import zipfile

from .common import Stop

MAX_EXPORT = 2 * 1024 ** 3          # 2 Gio : export avec médias
MAX_TEXTE = 50 * 1024 ** 2          # fichier texte de la discussion
MAX_MESSAGES = 200_000
IMAGES = {'.jpg', '.jpeg', '.png', '.webp', '.gif', '.heic'}
AUDIOS = {'.opus', '.ogg', '.m4a', '.mp3', '.aac', '.amr', '.wav'}
VIDEOS = {'.mp4', '.3gp', '.mov', '.avi', '.mkv'}
INVISIBLES = re.compile('[\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]')

# « 19/12/2026 14:05 - Nom: texte » (Android) ; « [19/12/2026 14:05:33] Nom: texte » (iPhone) ; « 12/19/26, 2:05 PM - Nom: texte ».
LIGNE = re.compile(r'^\[?(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4}),?\s+(\d{1,2})[:.h](\d{2})(?:[:.](\d{2}))?\s*([AaPp]\.?\s?[Mm]\.?)?\]?\s*(?:[-–]\s+)?(.*)$')
AUTEUR = re.compile(r'^([^:]{1,80}?)\s?:\s(.*)$', re.S)
JOINT_ANDROID = re.compile(r'^(.{1,200}?\.[A-Za-z0-9]{2,5})\s+\((?:fichier joint|file attached|archivo adjunto|Datei angehängt)\)\s*(.*)$', re.S)
JOINT_IPHONE = re.compile(r'^<(?:attached|pi[eè]ce jointe|joint|adjunto|Anhang)\s*:\s*([^>]{1,200})>\s*(.*)$', re.S | re.I)
OMIS = re.compile(r'^<?\s*(?:m[ée]dias? omis|media omitted|image (?:omise|absente)|audio (?:omis|absent)|vid[ée]o (?:omise|absente)|'
                  r'document (?:omis|absent)|sticker (?:omis|absent)|GIF (?:omis|absent)|image omitted|audio omitted|video omitted|'
                  r'document omitted|sticker omitted|GIF omitted)\s*>?$', re.I)
SUPPRIME = re.compile(r'^(?:ce message a été supprimé|vous avez supprimé ce message|this message was deleted|you deleted this message)\.?$', re.I)
MODIFIE = re.compile(r'\s*<(?:ce message a été modifié|this message was edited)>\s*$', re.I)


def _texte_export(raw):
    for enc in ('utf-8-sig', 'utf-16'):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode('cp1252', 'replace')


def lire_export(nom, raw):
    """Rend ``{'texte', 'nom_texte', 'medias': {nom: octets}, 'empreinte'}`` ; refuse un export illisible ou trop grand."""
    if not raw or len(raw) > MAX_EXPORT:
        raise Stop('export_whatsapp_vide_ou_trop_grand')
    empreinte = hashlib.sha256(raw).hexdigest()
    if str(nom).lower().endswith('.zip') or raw[:4] == b'PK\x03\x04':
        try:
            z = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise Stop('export_whatsapp_zip_illisible') from None
        noms = [i for i in z.infolist() if not i.is_dir() and '..' not in i.filename.replace('\\', '/').split('/')]
        textes = [i for i in noms if i.filename.lower().endswith('.txt')]
        if not textes:
            raise Stop('export_whatsapp_sans_discussion')
        texte = sorted(textes, key=lambda i: (not PurePosixPath(i.filename).name.startswith('_chat'), -i.file_size))[0]
        if texte.file_size > MAX_TEXTE:
            raise Stop('export_whatsapp_trop_grand')
        medias = {}
        total = 0
        for i in noms:
            if i is texte:
                continue
            total += i.file_size
            if total > MAX_EXPORT:
                raise Stop('export_whatsapp_trop_grand')
            medias[PurePosixPath(i.filename.replace('\\', '/')).name] = z.read(i)
        return {'texte': _texte_export(z.read(texte)), 'nom_texte': PurePosixPath(texte.filename).name, 'medias': medias, 'empreinte': empreinte}
    if len(raw) > MAX_TEXTE:
        raise Stop('export_whatsapp_trop_grand')
    return {'texte': _texte_export(raw), 'nom_texte': PurePosixPath(str(nom)).name, 'medias': {}, 'empreinte': empreinte}


def _ordre_dates(lignes):
    """``'jm'`` (jour/mois) ou ``'mj'`` (mois/jour), d'après toutes les dates du fichier ; à défaut jour/mois (usage français)."""
    jm = mj = False
    for m in lignes:
        a, b = int(m.group(1)), int(m.group(2))
        jm |= a > 12
        mj |= b > 12
    return 'mj' if mj and not jm else 'jm'


def nature_media(nom):
    n = str(nom).lower()
    ext = PurePosixPath(n).suffix
    if ext in AUDIOS:
        return 'vocal' if (n.startswith('ptt-') or '-audio-' in n or ext == '.opus') else 'audio'
    if ext in IMAGES:
        return 'image'
    if ext in VIDEOS:
        return 'video'
    return 'document'


def analyser(texte, medias=None):
    """Messages de la discussion, dans l'ordre du fichier. Rend ``{'messages', 'participants', 'debut', 'fin', 'ordre_dates'}``."""
    medias = medias or {}
    lignes = [INVISIBLES.sub('', x).rstrip('\r') for x in str(texte or '').split('\n')]
    entetes = [LIGNE.match(x) for x in lignes]
    ordre = _ordre_dates([m for m in entetes if m])
    messages = []
    for brut, m in zip(lignes, entetes):
        if not m:
            if messages and brut.strip():
                messages[-1]['texte'] += '\n' + brut
            elif messages and not brut.strip() and messages[-1]['texte']:
                messages[-1]['texte'] += '\n'
            continue
        j, mo = (int(m.group(1)), int(m.group(2))) if ordre == 'jm' else (int(m.group(2)), int(m.group(1)))
        an = int(m.group(3)) + (2000 if len(m.group(3)) == 2 else 0)
        h, mi, s = int(m.group(4)), int(m.group(5)), int(m.group(6) or 0)
        ampm = (m.group(7) or '').lower().replace('.', '').replace(' ', '')
        if ampm == 'pm' and h < 12:
            h += 12
        elif ampm == 'am' and h == 12:
            h = 0
        try:
            quand = datetime(an, mo, j, h, mi, s)
        except ValueError:
            if messages:
                messages[-1]['texte'] += '\n' + brut
            continue
        reste = m.group(8)
        a = AUTEUR.match(reste)
        if a:
            messages.append({'quand': quand, 'auteur': a.group(1).strip(), 'texte': a.group(2), 'systeme': False})
        else:
            messages.append({'quand': quand, 'auteur': '', 'texte': reste, 'systeme': True})
        if len(messages) > MAX_MESSAGES:
            raise Stop('export_whatsapp_trop_de_messages')
    for msg in messages:
        _qualifier(msg, medias)
    participants = []
    for msg in messages:
        if msg['auteur'] and msg['auteur'] not in participants:
            participants.append(msg['auteur'])
    return {'messages': messages, 'participants': participants, 'ordre_dates': ordre,
            'debut': messages[0]['quand'] if messages else None, 'fin': messages[-1]['quand'] if messages else None}


def _qualifier(msg, medias):
    texte = msg['texte'].strip('\n')
    msg.update({'supprime': False, 'modifie': False, 'media': None})
    if MODIFIE.search(texte):
        msg['modifie'] = True
        texte = MODIFIE.sub('', texte)
    premiere, _, suite = texte.partition('\n')
    j = JOINT_IPHONE.match(premiere.strip()) or JOINT_ANDROID.match(premiere.strip())
    if j:
        nom = j.group(1).strip()
        msg['media'] = {'nom': nom, 'nature': nature_media(nom), 'present': nom in medias,
                        'sha256': hashlib.sha256(medias[nom]).hexdigest() if nom in medias else ''}
        texte = '\n'.join(x for x in (j.group(2).strip(), suite) if x)
    elif OMIS.match(premiere.strip()):
        msg['media'] = {'nom': '', 'nature': 'omis', 'present': False, 'sha256': ''}
        texte = suite
    elif SUPPRIME.match(texte.strip()):
        msg['supprime'] = True
    msg['texte'] = texte.strip('\n')


# ------------------------------------------------------------------------------------------------ pièce PDF
def _latin(texte):
    """Texte encodable dans la police standard des PDF (WinAnsi) ; un émoji ou un caractère hors alphabet latin → « [émoji] » /
    « [car.] » (marque visible, expliquée en tête de pièce)."""
    out, dernier = [], ''
    for c in str(texte):
        try:
            c.encode('cp1252')
            out.append(c)
            dernier = ''
        except UnicodeEncodeError:
            marque = '[émoji]' if ord(c) >= 0x1F000 or 0x2600 <= ord(c) <= 0x27BF else '[car.]'
            if c in '\ufe0f\u200d' or 0x1F3FB <= ord(c) <= 0x1F3FF:
                continue           # sélecteur de variante, liaison, couleur de peau : partie de l'émoji précédent
            if marque != dernier:
                out.append(marque)
            dernier = marque
    return ''.join(out)


def _pdf_chaine(texte):
    raw = _latin(texte).encode('cp1252', 'replace').decode('latin1')
    return '(' + raw.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)') + ')'


def dimensions_jpeg(raw):
    """(largeur, hauteur, composantes) d'un JPEG lu dans ses marqueurs SOF ; ``None`` si ce n'est pas un JPEG utilisable tel quel."""
    if raw[:2] != b'\xff\xd8':
        return None
    i = 2
    while i + 9 < len(raw):
        if raw[i] != 0xFF:
            i += 1
            continue
        marqueur = raw[i + 1]
        if marqueur in (0xD8, 0x01) or 0xD0 <= marqueur <= 0xD7:
            i += 2
            continue
        longueur = int.from_bytes(raw[i + 2:i + 4], 'big')
        if marqueur in (0xC0, 0xC1, 0xC2):
            h, w, comp = int.from_bytes(raw[i + 5:i + 7], 'big'), int.from_bytes(raw[i + 7:i + 9], 'big'), raw[i + 9]
            return (w, h, comp) if w and h and comp in (1, 3) else None
        i += 2 + longueur
    return None


def _horodatage(d):
    return d.strftime('%d/%m/%Y %H:%M') + (d.strftime(':%S') if d.second else '')


def pdf(discussion, export, titre='', transcriptions=None, produit_le=None, numero_piece=''):
    """Pièce PDF (A4). ``export`` : résultat de ``lire_export`` ; ``transcriptions`` : {nom du vocal: texte}."""
    transcriptions = transcriptions or {}
    produit_le = produit_le or datetime.now()
    marge, largeur_utile, haut, bas = 50, 495, 800, 50
    ops, pages, images = [], [], []
    y = [haut]

    def nouvelle_page():
        if ops:
            pages.append(list(ops))
            ops.clear()
        y[0] = haut

    def place(h):
        if y[0] - h < bas:
            nouvelle_page()

    def ligne(texte, taille=9, gras=False, retrait=0, couleur=None):
        place(taille + 3)
        police = '/F2' if gras else '/F1'
        if couleur:
            ops.append('%s rg' % couleur)
        ops.append('BT %s %d Tf %d %d Td %s Tj ET' % (police, taille, marge + retrait, y[0], _pdf_chaine(texte)))
        if couleur:
            ops.append('0 0 0 rg')
        y[0] -= taille + 3

    def paragraphe(texte, taille=9, gras=False, retrait=0, couleur=None):
        colonnes = max(20, int((largeur_utile - retrait) / (taille * 0.5)))
        for brut in str(texte).split('\n'):
            for morceau in textwrap.wrap(brut, colonnes, replace_whitespace=False) or ['']:
                ligne(morceau, taille, gras, retrait, couleur)

    participants = ', '.join(discussion['participants']) or 'participants non identifiés'
    entete = (numero_piece + ' — ' if numero_piece else '') + (titre or 'Échanges WhatsApp')
    paragraphe(entete, 14, True)
    y[0] -= 4
    paragraphe('Participants : ' + participants, 10)
    if discussion['debut']:
        paragraphe('Période : du %s au %s — %d message(s)' % (_horodatage(discussion['debut']), _horodatage(discussion['fin']), len(discussion['messages'])), 10)
    paragraphe('Source : export WhatsApp « %s » (fichier texte « %s »), SHA-256 %s' % (export.get('nom', ''), export['nom_texte'], export['empreinte']), 8)
    paragraphe('Pièce établie le %s par AxiorHub Pilote à partir de cet export, sans modification des messages. Les émojis et les caractères '
               'hors alphabet latin sont remplacés par [émoji] ou [car.] : le texte exact figure dans l’export d’origine. Les transcriptions '
               'des messages vocaux sont automatiques et à vérifier sur l’audio d’origine.' % produit_le.strftime('%d/%m/%Y à %H:%M'), 8, couleur='0.35 0.35 0.35')
    y[0] -= 8
    for msg in discussion['messages']:
        if msg['systeme']:
            paragraphe('%s — %s' % (_horodatage(msg['quand']), msg['texte']), 8, retrait=10, couleur='0.45 0.45 0.45')
            continue
        place(30)
        ligne('%s — %s%s' % (_horodatage(msg['quand']), msg['auteur'], ' (modifié)' if msg['modifie'] else ''), 9, True)
        if msg['supprime']:
            paragraphe('[message supprimé]', 9, retrait=10, couleur='0.45 0.45 0.45')
        media = msg['media']
        if media:
            nom = media['nom']
            if media['nature'] == 'omis':
                paragraphe('[média non inclus dans l’export]', 9, retrait=10, couleur='0.45 0.45 0.45')
            elif media['nature'] == 'image' and media['present']:
                dims = dimensions_jpeg(export['medias'][nom])
                if dims:
                    w, h, comp = dims
                    echelle = min(220.0 / w, 220.0 / h, 1.0)
                    lw, lh = w * echelle, h * echelle
                    place(lh + 14)
                    images.append((export['medias'][nom], w, h, comp))
                    ops.append('q %.2f 0 0 %.2f %d %.2f cm /Im%d Do Q' % (lw, lh, marge + 10, y[0] - lh, len(images)))
                    y[0] -= lh + 4
                paragraphe('[photo : %s ; SHA-256 %s]' % (nom, media['sha256'][:16] + '…'), 7, retrait=10, couleur='0.45 0.45 0.45')
            elif media['nature'] in ('vocal', 'audio'):
                t = transcriptions.get(nom)
                if t:
                    paragraphe('[message vocal %s — transcription automatique, à vérifier] « %s »' % (nom, t), 9, retrait=10)
                else:
                    paragraphe('[message vocal %s — %s]' % (nom, 'non transcrit' if media['present'] else 'fichier absent de l’export'), 9, retrait=10,
                               couleur='0.45 0.45 0.45')
            else:
                paragraphe('[%s : %s%s]' % ({'image': 'photo', 'video': 'vidéo', 'document': 'document'}.get(media['nature'], 'fichier'), nom,
                                             '' if media['present'] else ' — absent de l’export'), 9, retrait=10, couleur='0.45 0.45 0.45')
        if msg['texte']:
            paragraphe(msg['texte'], 9, retrait=10)
        y[0] -= 3
    nouvelle_page()
    return _assembler(pages, images, entete)


def _assembler(pages, images, titre):
    objets = {1: b'<< /Type /Catalog /Pages 2 0 R >>',
              3: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
              4: b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>'}
    suivant = 5
    refs_images = []
    for raw, w, h, comp in images:
        entete = ('<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /DCTDecode /Length %d >>\nstream\n'
                  % (w, h, 'DeviceGray' if comp == 1 else 'DeviceRGB', len(raw))).encode()
        objets[suivant] = entete + raw + b'\nendstream'
        refs_images.append(suivant)
        suivant += 1
    ressources_images = ' '.join('/Im%d %d 0 R' % (i + 1, ref) for i, ref in enumerate(refs_images))
    kids = []
    total = len(pages)
    for n, ops in enumerate(pages, 1):
        pied = 'BT /F1 7 Tf 50 30 Td %s Tj ET' % _pdf_chaine('%s — page %d / %d' % (titre[:90], n, total))
        flux = ('\n'.join(ops + [pied])).encode('latin1')
        page_id, contenu_id = suivant, suivant + 1
        suivant += 2
        kids.append('%d 0 R' % page_id)
        objets[page_id] = ('<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R /F2 4 0 R >>%s >> /Contents %d 0 R >>'
                           % ((' /XObject << %s >>' % ressources_images) if ressources_images else '', contenu_id)).encode()
        objets[contenu_id] = ('<< /Length %d >>\nstream\n' % len(flux)).encode() + flux + b'\nendstream'
    objets[2] = ('<< /Type /Pages /Count %d /Kids [%s] >>' % (total, ' '.join(kids))).encode()
    sortie = bytearray(b'%PDF-1.4\n%\xe2\xe3\xcf\xd3\n')
    positions = [0]
    for numero in range(1, max(objets) + 1):
        positions.append(len(sortie))
        sortie += str(numero).encode() + b' 0 obj\n' + objets[numero] + b'\nendobj\n'
    xref = len(sortie)
    sortie += b'xref\n0 ' + str(len(positions)).encode() + b'\n0000000000 65535 f \n'
    for p in positions[1:]:
        sortie += ('%010d 00000 n \n' % p).encode()
    sortie += b'trailer\n<< /Size ' + str(len(positions)).encode() + b' /Root 1 0 R >>\nstartxref\n' + str(xref).encode() + b'\n%%EOF\n'
    return bytes(sortie)


def chronologie(discussion):
    """Texte brut : une ligne par message (date, auteur, texte ou média), pour la fiche du dossier et la recherche."""
    out = []
    for m in discussion['messages']:
        quoi = m['texte'].replace('\n', ' ') if m['texte'] else ''
        if m['media']:
            quoi = ('[%s %s] ' % (m['media']['nature'], m['media']['nom'])).replace(' ]', ']') + quoi
        if m['supprime']:
            quoi = '[message supprimé]'
        out.append('%s — %s — %s' % (_horodatage(m['quand']), m['auteur'] or 'système', quoi.strip()))
    return '\n'.join(out)

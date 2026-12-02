"""5.6.116 (lot L1) : lecture des gros courriels en deux temps (C1), images des lettres d'information (C3), messages d'erreur du lecteur en
français clair (E6).

C1. Un courriel dont la taille totale dépasse ``max_message_bytes`` (20 Mo par défaut), ou dont le serveur ne donne pas la taille, n'est plus
refusé en entier (``message_trop_volumineux``). ``Mailbox.fetch`` lit d'abord sa STRUCTURE (``BODYSTRUCTURE``), puis, dans une seule commande,
l'en-tête, l'en-tête MIME de chaque partie et seulement le texte, le HTML et les petites images intégrées (``cid:``). La limite ne s'applique
plus qu'à ce qui est réellement lu : un texte qui la dépasse est lu en partie (« Courriel très long : début affiché »). Les autres parties
(pièces jointes, grosses images, courriels joints) restent dans le message sous la forme d'une partie VIDE, avec ses en-têtes d'origine (nom,
type) ; ``partie_non_lue(part)`` donne sa section IMAP et sa taille. Une telle pièce est lue à la demande, seule (``Mailbox.lire_partie`` :
``BODY.PEEK[section]``), dans la limite ``max_piece_bytes`` (50 Mo par défaut).

Sûreté : la marque d'une partie non lue est posée ici, à l'assemblage, sur l'objet Python de la partie (jamais lue dans un en-tête reçu : une
marque présente dans le courriel d'origine est retirée avant l'analyse). Tout code qui copie, transfère ou envoie les octets d'une pièce
vérifie ``partie_non_lue`` (ou ``exiger_complet``) : une partie vide n'est jamais copiée comme si c'était la pièce.
"""
import base64
import binascii
import quopri
import re
from email import policy
from email.parser import BytesParser

from .common import Stop

MARQUE = 'X-AxiorHub-Partie-Non-Lue'
_MARQUE_OCTETS = MARQUE.encode('ascii')
MAX_IMAGE_INTEGREE = 2_100_000      # octets ENCODÉS (base64) d'une image intégrée lue d'office : décodée, elle tient dans lecteur56106.MAX_IMAGE
MAX_PIECE = 50_000_000              # octets encodés d'une pièce ouverte à la demande (même ordre que la conservation, ``fetch_raw``)
MAX_PARTIES = 400                   # au-delà, la structure n'est pas suivie (lecture d'un seul bloc dans la limite)
SECTION = re.compile(r'^[1-9]\d{0,3}(?:\.[1-9]\d{0,3}){0,20}$')


def limite_corps(cfg):
    try:
        return max(1, int((cfg or {}).get('max_message_bytes', 20_000_000)))
    except (TypeError, ValueError):
        return 20_000_000


def limite_piece(cfg):
    """Octets au plus d'une pièce ouverte à la demande : ``max_piece_bytes`` (50 Mo par défaut), jamais moins que la limite du corps."""
    try:
        valeur = int((cfg or {}).get('max_piece_bytes') or MAX_PIECE)
    except (TypeError, ValueError):
        valeur = MAX_PIECE
    return max(valeur, limite_corps(cfg))


# ------------------------------------------------------------------------------------------------ réponse IMAP en listes
class _Atome(str):
    """Atome IMAP (mot sans guillemets), distinct d'une chaîne entre guillemets."""


_OUVRE, _FERME = object(), object()      # parenthèses : jamais confondues avec la chaîne « ( » entre guillemets


def _segments(data):
    """Réponse ``imaplib`` -> [('t', octets) | ('l', littéral)] : un littéral ``{n}`` est remis à sa place."""
    out = []
    for element in data or ():
        if isinstance(element, tuple) and len(element) >= 2:
            tete = bytes(element[0] or b'')
            m = re.search(rb'\{(\d+)\}\s*$', tete)
            out.append(('t', tete[:m.start()] if m else tete))
            if isinstance(element[1], bytes):
                out.append(('l', element[1]))
        elif isinstance(element, bytes):
            out.append(('t', element))
    return out


def _jetons(data):
    jetons = []
    for genre, octets in _segments(data):
        if genre == 'l':
            jetons.append(octets.decode('utf-8', 'replace'))
            continue
        i, n = 0, len(octets)
        while i < n:
            c = octets[i:i + 1]
            if c in b' \t\r\n':
                i += 1
            elif c in b'()':
                jetons.append(_OUVRE if c == b'(' else _FERME)
                i += 1
            elif c == b'"':
                j, morceau = i + 1, bytearray()
                while j < n and octets[j:j + 1] != b'"':
                    if octets[j:j + 1] == b'\\' and j + 1 < n:
                        j += 1
                    morceau += octets[j:j + 1]
                    j += 1
                jetons.append(bytes(morceau).decode('utf-8', 'replace'))
                i = j + 1
            else:
                j = i
                while j < n and octets[j:j + 1] not in b' \t\r\n()"':
                    if octets[j:j + 1] == b'[':           # BODY[HEADER.FIELDS (A B)] : les crochets font partie de l'atome
                        fin = octets.find(b']', j)
                        j = fin if fin > 0 else j
                    j += 1
                mot = octets[i:j].decode('utf-8', 'replace')
                jetons.append(None if mot.upper() == 'NIL' else _Atome(mot))
                i = j
    return jetons


def _arbre(jetons):
    racine, pile = [], []
    courant = racine
    for j in jetons:
        if j is _OUVRE:
            nouveau = []
            courant.append(nouveau)
            pile.append(courant)
            courant = nouveau
        elif j is _FERME:
            if pile:
                courant = pile.pop()
        else:
            courant.append(j)
    return racine


def structure_de(data):
    """Liste BODYSTRUCTURE d'une réponse ``UID FETCH (BODYSTRUCTURE)``, ou None."""
    def chercher(liste):
        for i, x in enumerate(liste):
            if isinstance(x, _Atome) and x.upper() == 'BODYSTRUCTURE' and i + 1 < len(liste) and isinstance(liste[i + 1], list):
                return liste[i + 1]
            if isinstance(x, list):
                trouve = chercher(x)
                if trouve is not None:
                    return trouve
        return None
    return chercher(_arbre(_jetons(data)))


# ------------------------------------------------------------------------------------------------ structure -> plan de lecture
def _params(x):
    out = {}
    if isinstance(x, list):
        for i in range(0, len(x) - 1, 2):
            if isinstance(x[i], str) and isinstance(x[i + 1], str):
                out[x[i].lower()] = x[i + 1]
    return out


def _entier(x):
    try:
        return max(0, int(str(x)))
    except (TypeError, ValueError):
        return 0


def noeud(b, section=''):
    """Nœud de la structure : {'section', 'multipart', 'type', 'params', 'enfants' | 'taille', 'encodage', 'cid', 'disposition', 'nomme'}.
    La section d'un message qui n'est pas en plusieurs parties est « 1 » (RFC 3501, § 6.4.5)."""
    if not isinstance(b, list) or not b:
        raise Stop('structure_imap_illisible')
    if isinstance(b[0], list):
        enfants, i = [], 0
        while i < len(b) and isinstance(b[i], list):
            enfants.append(b[i])
            i += 1
        sous = str(b[i]).lower() if i < len(b) and isinstance(b[i], str) else 'mixed'
        params = _params(b[i + 1]) if i + 1 < len(b) else {}
        return {'section': section, 'multipart': True, 'type': 'multipart/' + sous, 'params': params,
                'enfants': [noeud(c, (section + '.' if section else '') + str(k + 1)) for k, c in enumerate(enfants)]}
    if len(b) < 7:
        raise Stop('structure_imap_illisible')
    principal, sous = str(b[0] or '').lower(), str(b[1] or '').lower()
    params = _params(b[2])
    rang = 7 + (1 if principal == 'text' else 3 if (principal, sous) == ('message', 'rfc822') else 0) + 1   # MD5 sauté
    dispo = b[rang] if len(b) > rang else None
    dtype, dparams = '', {}
    if isinstance(dispo, list) and dispo:
        dtype = str(dispo[0] or '').lower()
        dparams = _params(dispo[1]) if len(dispo) > 1 else {}
    return {'section': section or '1', 'multipart': False, 'type': principal + '/' + sous, 'params': params,
            'cid': str(b[3] or '').strip() if isinstance(b[3], str) else '', 'encodage': str(b[5] or '7bit').lower(), 'taille': _entier(b[6]),
            'disposition': dtype, 'nomme': any(k.startswith('filename') for k in dparams) or any(k.startswith('name') for k in params)}


def feuilles(n):
    if not n['multipart']:
        return [n]
    out = []
    for e in n['enfants']:
        out += feuilles(e)
    return out


def tous(n):
    out = [n]
    for e in n.get('enfants', ()):
        out += tous(e)
    return out


def _corps(f):
    return f['type'] in ('text/plain', 'text/html') and not f['nomme'] and f['disposition'] != 'attachment'


def _image(f):
    return f['type'].startswith('image/') and bool(f['cid']) and f['disposition'] != 'attachment'


def plan(racine, limite):
    """{section: None (en entier) | n (les n premiers octets)} : le texte et le HTML d'abord, puis les petites images intégrées, dans la
    limite des octets réellement lus. Tout le reste attend une demande."""
    lus, reste = {}, limite
    for f in feuilles(racine):
        if _corps(f):
            if f['taille'] <= reste:
                lus[f['section']] = None
                reste -= f['taille']
            else:
                lus[f['section']] = reste
                reste = 0
    for f in feuilles(racine):
        if _image(f) and f['taille'] <= MAX_IMAGE_INTEGREE and f['taille'] <= reste:
            lus[f['section']] = None
            reste -= f['taille']
    return lus


# ------------------------------------------------------------------------------------------------ assemblage
def _sections(data):
    """{section demandée: octets} d'une réponse FETCH à plusieurs littéraux (``BODY[1.MIME] {123}``…)."""
    out = {}
    for element in data or ():
        if isinstance(element, tuple) and len(element) >= 2 and isinstance(element[1], bytes):
            m = re.search(rb'BODY\[([^\]]*)\](?:<\d+>)?\s*\{\d+\}\s*$', bytes(element[0] or b''))
            if m:
                out[m.group(1).decode('ascii', 'replace').upper()] = element[1]
    return out


def _sans_marque(entete):
    """En-tête reçu, débarrassé de toute marque ``X-AxiorHub-Partie-Non-Lue`` (jamais crue si elle vient du courriel) ; finit par une
    ligne vide."""
    lignes, garder = [], True
    for ligne in re.split(rb'(?<=\n)', entete or b''):
        if ligne[:1] in (b' ', b'\t'):
            if garder:
                lignes.append(ligne)
            continue
        garder = not ligne.lower().startswith(_MARQUE_OCTETS.lower() + b':')
        if garder:
            lignes.append(ligne)
    texte = b''.join(lignes).rstrip(b'\r\n')
    return texte + b'\r\n\r\n' if texte else b'\r\n'


def _synthese(n):
    """En-tête MIME rebâti depuis la structure quand le serveur ne le donne pas."""
    def p(params):
        return ''.join('; %s="%s"' % (k, str(v).replace('\\', '\\\\').replace('"', '\\"')) for k, v in params.items()
                       if re.fullmatch(r'[a-z0-9*._-]{1,60}', k))
    lignes = ['Content-Type: %s%s' % (n['type'], p(n['params']))]
    if not n['multipart']:
        lignes.append('Content-Transfer-Encoding: %s' % (re.sub(r'[^a-z0-9-]', '', n['encodage']) or '7bit'))
        if n['cid']:
            lignes.append('Content-ID: %s' % re.sub(r'[\r\n]', '', n['cid']))
        if n['disposition']:
            lignes.append('Content-Disposition: %s' % re.sub(r'[^a-z-]', '', n['disposition']))
    return ('\r\n'.join(lignes) + '\r\n\r\n').encode('utf-8', 'replace')


def _couper(octets, encodage):
    """Début d'une partie lue en partie : coupé à la fin d'une ligne (jamais au milieu d'un quadruplet base64 ou d'un ``=XX``)."""
    fin = octets.rfind(b'\n')
    if fin >= 0:
        return octets[:fin + 1]
    if encodage == 'base64':
        return octets[:len(octets) - len(octets) % 4]
    return octets


def assembler(racine, entetes, contenus, plan_lu):
    """Octets RFC 822 du message rebâti : multiparties et en-têtes d'origine, contenus lus, parties non lues vides et marquées."""
    def entete_de(n, haut):
        brut = entetes.get('HEADER' if haut else n['section'] + '.MIME')
        return _sans_marque(brut) if brut is not None else _synthese(n)

    def bloc(n, haut=False):
        tete = entete_de(n, haut)
        if n['multipart']:
            frontiere = n['params'].get('boundary', '')
            if not frontiere or len(frontiere) > 200 or re.search(r'[\r\n]', frontiere):
                raise Stop('structure_imap_illisible')
            f = frontiere.encode('utf-8', 'replace')
            corps = b''.join(b'--' + f + b'\r\n' + bloc(e) + b'\r\n' for e in n['enfants'])
            return tete + corps + b'--' + f + b'--\r\n'
        if n['section'] in plan_lu:                       # texte, HTML ou petite image : lu (en entier, ou son début)
            contenu = contenus.get(n['section'], b'')
            return tete + (contenu if plan_lu[n['section']] is None else _couper(contenu, n['encodage']))
        marque = ('%s: %s %d\r\n' % (MARQUE, n['section'], n['taille'])).encode('ascii')
        return (tete[:-2] if tete.endswith(b'\r\n\r\n') else b'') + marque + b'\r\n'
    return bloc(racine, True)


def marquer(message):
    """Pose la marque Python des parties non lues (posées par ``assembler`` seulement) et retire l'en-tête technique. Rend leur liste."""
    non_lues = []
    for part in message.walk():
        valeur = part.get(MARQUE)
        if valeur is None:
            continue
        del part[MARQUE]
        m = re.fullmatch(r'\s*([0-9.]+)\s+(\d+)\s*', str(valeur))
        if not m:
            continue
        info = {'section': m.group(1), 'taille': int(m.group(2)),
                'encodage': str(part.get('Content-Transfer-Encoding', '7bit') or '7bit').strip().lower(),
                'type': part.get_content_type(), 'nom': str(part.get_filename() or '')[:200]}
        part._axh_non_lue = info
        non_lues.append(info)
    return non_lues


def partie_non_lue(part):
    """{'section', 'taille', 'encodage', 'type', 'nom'} si cette partie n'a pas été lue (gros courriel lu en deux temps), sinon None."""
    return getattr(part, '_axh_non_lue', None)


def taille_estimee(part):
    """Taille décodée estimée d'une partie non lue (base64 : 57 octets par ligne de 78), sinon None."""
    info = partie_non_lue(part)
    if info is None:
        return None
    return info['taille'] * 57 // 78 if info['encodage'] == 'base64' else info['taille']


def exiger_complet(msg, code='message_trop_volumineux'):
    """Refus (comme avant la 5.6.116) quand une pièce de ce message n'a pas été lue : rien n'est copié, transféré ou envoyé à moitié."""
    message = getattr(msg, 'msg', msg)
    for part in message.walk():
        if partie_non_lue(part) is not None:
            raise Stop(code)


def lire_en_deux_temps(conn, uid, limite, compter=None):
    """(EmailMessage, informations) d'un gros courriel. ``informations`` : {'taille_lue', 'tronque', 'non_lues': [...]}.
    Structure illisible : lecture d'un seul bloc dans la limite ; au-delà, ``message_trop_volumineux`` comme avant."""
    status, data = conn.uid('FETCH', uid, '(BODYSTRUCTURE)')
    if compter:
        compter('imap')
    racine = None
    if status == 'OK':
        try:
            brut = structure_de(data)
            racine = noeud(brut) if brut is not None else None
            if racine is not None and len(tous(racine)) > MAX_PARTIES:
                racine = None
        except (Stop, RecursionError):
            racine = None
    if racine is None:
        return _un_bloc(conn, uid, limite, compter)
    lu = plan(racine, limite)
    demandes = ['BODY.PEEK[HEADER]'] + ['BODY.PEEK[%s.MIME]' % n['section'] for n in tous(racine)[1:]]
    for section, n in lu.items():
        if n is None:
            demandes.append('BODY.PEEK[%s]' % section)
        elif n > 0:
            demandes.append('BODY.PEEK[%s]<0.%d>' % (section, n))
    status, data = conn.uid('FETCH', uid, '(%s)' % ' '.join(demandes))
    if compter:
        compter('imap')
    if status != 'OK':
        raise Stop('lecture_imap_echouee')
    recus = _sections(data)
    if 'HEADER' not in recus:
        raise Stop('lecture_imap_echouee')
    entetes = {k: v for k, v in recus.items() if k == 'HEADER' or k.endswith('.MIME')}
    contenus = {k: v for k, v in recus.items() if k != 'HEADER' and not k.endswith('.MIME')}
    try:
        octets = assembler(racine, entetes, contenus, lu)
    except Stop:
        return _un_bloc(conn, uid, limite, compter)
    if compter:
        compter('imap_octets', sum(len(v) for v in recus.values()))
    message = BytesParser(policy=policy.default).parsebytes(octets)
    non_lues = marquer(message)
    tronque = any(n is not None and (n < _taille(racine, s)) for s, n in lu.items())
    info = {'taille_lue': sum(len(v) for v in contenus.values()), 'tronque': tronque, 'non_lues': non_lues}
    message._axh_partiel = info
    return message, info


def _taille(racine, section):
    for f in feuilles(racine):
        if f['section'] == section:
            return f['taille']
    return 0


def _un_bloc(conn, uid, limite, compter=None):
    """Repli sans structure lisible : les ``limite`` + 1 premiers octets ; un message qui tient dans la limite est lu en entier."""
    status, data = conn.uid('FETCH', uid, '(BODY.PEEK[]<0.%d>)' % (limite + 1))
    if compter:
        compter('imap')
    brut = b''.join(x[1] for x in data or () if isinstance(x, tuple) and len(x) >= 2 and isinstance(x[1], bytes))
    if status != 'OK' or not brut:
        raise Stop('lecture_imap_echouee')
    if len(brut) > limite:
        raise Stop('message_trop_volumineux')
    return BytesParser(policy=policy.default).parsebytes(brut), None


def decoder(part, brut):
    """Octets d'une pièce lue à la demande, décodés selon son encodage (un courriel joint est rendu tel quel, comme ``octets_de``)."""
    info = partie_non_lue(part) or {}
    if part.get_content_type() == 'message/rfc822':
        return brut
    encodage = info.get('encodage') or str(part.get('Content-Transfer-Encoding', '7bit') or '7bit').strip().lower()
    if encodage == 'base64':
        propre = re.sub(rb'[^A-Za-z0-9+/]', b'', brut)
        try:
            return base64.b64decode(propre + b'=' * (-len(propre) % 4))
        except (binascii.Error, ValueError):
            raise Stop('piece_illisible') from None
    if encodage == 'quoted-printable':
        return quopri.decodestring(brut)
    return brut


def lire_piece(box, mail, part, cfg):
    """Octets décodés d'une pièce : ceux du message si elle a été lue, sinon cette seule partie lue au serveur (``BODY.PEEK[section]``)."""
    info = partie_non_lue(part)
    if info is None:
        from .pieces56109 import octets_de
        return octets_de(part)
    limite = limite_piece(cfg)
    if info['taille'] > limite or not SECTION.match(info['section']):
        raise Stop('piece_trop_volumineuse' if info['taille'] > limite else 'piece_invalide')
    brut = box.lire_partie(mail.mailbox, mail.uid, info['section'], expected_validity=mail.uidvalidity, limite=limite)
    return decoder(part, brut)


# ------------------------------------------------------------------------------------------------ lecteur : état de lecture, repli
CLES_CADRE = ('uid', 'dossier', 'uidvalidity', 'cle_courriel')


def lien_images(args):
    """Adresse RELATIVE du même cadre avec les images (« Afficher les images » dans le corps isolé : le cadre se recharge lui-même)."""
    from urllib.parse import urlencode
    valeurs = [(k, str(args.get(k))[:300]) for k in CLES_CADRE if str(args.get(k) or '')]
    return '?' + urlencode(valeurs + [('images', '1')])


def _url_messagerie(desk):
    """Adresse de la messagerie en ligne du cabinet (Roundcube) si elle est réglée, jamais l'adresse d'exemple."""
    try:
        from .workstation import _configured_url
        url = _configured_url(desk, 'roundcube')
    except Exception:   # noqa: BLE001 — réglage illisible : pas de lien
        return ''
    return '' if not url or 'example.com' in url or 'example.test' in url else url


def etat_lecture(desk, mail, stats):
    """Champs ajoutés à la route ``courriel`` du lecteur : gros courriel lu en partie (C1), corps vide ou fait d'images (C3)."""
    partiel = getattr(mail, 'partiel', None) or {}
    if stats is None:
        vide = not str(mail.text or '').strip()
    else:
        vide = not stats.get('texte') and not stats.get('affichees')
    return {'lecture_partielle': bool(partiel), 'tronque': bool(partiel.get('tronque')), 'pieces_non_lues': len(partiel.get('non_lues') or ()),
            'messagerie_url': _url_messagerie(desk) if partiel else '', 'corps_vide': bool(vide),
            'images_http': int((stats or {}).get('http') or 0), 'images_ecartees': int((stats or {}).get('ecartees') or 0)}


def avant_corps(mail, stats, args):
    """HTML (sûr) placé en tête du cadre isolé : « Courriel très long : début affiché » (C1) ; repli d'un corps vide (C3) : « Ce courriel est
    composé d'images », « Afficher les images » (le cadre se recharge avec les images) et la liste des pièces jointes."""
    from html import escape as e
    out = ''
    partiel = getattr(mail, 'partiel', None) or {}
    if partiel.get('tronque'):
        out += ('<p class="lx-long" role="note"><strong>Courriel très long : début affiché.</strong> '
                'La suite est dans votre messagerie habituelle.</p>')
    if stats is None:
        vide = not str(mail.text or '').strip()
    else:
        vide = not stats.get('texte') and not stats.get('affichees')
    if not vide:
        return out
    noms = []
    for n, part in enumerate(mail.msg.iter_attachments()):
        noms.append(str(part.get_filename() or 'pièce %d' % (n + 1))[:150])
    images = str((args or {}).get('images') or '') == '1'
    sures = int((stats or {}).get('externes') or 0) - int((stats or {}).get('http') or 0)
    a_des_images = bool(stats and (stats.get('externes') or stats.get('ecartees') or stats.get('integrees'))) or any(
        p.get_content_maintype() == 'image' for p in mail.msg.iter_attachments())
    lignes = ['<p><strong>%s</strong></p>' % ('Ce courriel est composé d’images.' if a_des_images else 'Ce courriel ne contient aucun texte.')]
    if sures > 0 and not images:
        lignes.append('<p><a href="%s">Afficher les images</a></p>' % e(lien_images(args or {}), quote=True))
    elif images and a_des_images:
        lignes.append('<p>Les images n’ont pas pu être affichées : ouvrez ce courriel dans votre messagerie habituelle.</p>')
    if noms:
        lignes.append('<p>Pièces jointes : %s</p>' % e(', '.join(noms)[:2000]))
    return out + '<div class="lx-repli" role="note">%s</div>' % ''.join(lignes)


# ------------------------------------------------------------------------------------------------ E6 : messages d'erreur du lecteur
MESSAGES = {
    'message_trop_volumineux': 'Ce courriel est trop volumineux pour être lu ici : ouvrez-le dans votre messagerie habituelle.',
    'piece_trop_volumineuse': 'Cette pièce jointe est trop volumineuse pour être ouverte ici : ouvrez-la dans votre messagerie habituelle.',
    'piece_trop_volumineuse_pour_transfert': 'Une pièce jointe de ce courriel est trop volumineuse pour être reprise ici : transférez le courriel depuis votre messagerie habituelle.',
    'piece_jointe_trop_volumineuse': 'Pièce jointe trop volumineuse pour être lue : le courriel attend votre examen.',
    'piece_illisible': 'Cette pièce jointe est illisible : ouvrez-la dans votre messagerie habituelle.',
    'structure_imap_illisible': 'Le serveur de messagerie a décrit ce courriel de façon illisible : ouvrez-le dans votre messagerie habituelle.',
    'lecture_imap_echouee': 'Le serveur de messagerie n’a pas transmis ce courriel : réessayez dans un instant.',
    'message_imap_disparu': 'Ce courriel n’est plus à cet emplacement : il a peut-être été déplacé ou supprimé. Actualisez la liste.',
    'date_imap_absente': 'Le serveur de messagerie a transmis ce courriel sans date : ouvrez-le dans votre messagerie habituelle.',
    'date_imap_invalide': 'Le serveur de messagerie a transmis ce courriel avec une date illisible : ouvrez-le dans votre messagerie habituelle.',
    'dossier_imap_inaccessible': 'Ce dossier de la messagerie est inaccessible : il a peut-être été renommé ou supprimé. Actualisez la liste.',
    'dossier_imap_non_selectionne': 'Dossier de la messagerie non ouvert : actualisez la liste.',
    'uidvalidity_absent': 'Le serveur de messagerie n’a pas confirmé ce dossier : réessayez dans un instant.',
    'recherche_imap_echouee': 'La recherche dans la messagerie a échoué : réessayez dans un instant.',
    'parametre_imap_invalide': 'Recherche impossible avec ces caractères : modifiez le texte recherché.',
    'connexion_imap_interrompue': 'La connexion à la messagerie a été interrompue : réessayez dans un instant.',
    'dossier_messagerie_inconnu': 'Ce dossier de la messagerie n’existe plus : actualisez la liste.',
    'fil_trop_long': 'Conversation trop longue pour être affichée : seul ce courriel est montré.',
    'historique_trop_long': 'Conversation trop volumineuse pour être affichée : seul ce courriel est montré.',
    'aucune_piece_jointe': 'Ce courriel n’a pas de pièce jointe.',
    'apercu_format_non_pris_en_charge': 'Pas d’aperçu pour ce format : téléchargez la pièce.',
    'document_pdf_invalide': 'Ce fichier ne contient pas un PDF lisible : téléchargez-le pour l’ouvrir avec un autre logiciel.',
    'affichage_invalide': 'Affichage inconnu : choisissez « Mis en forme » ou « Texte ».',
    'contenu_a_enregistrer_invalide': 'Choisissez ce qu’il faut enregistrer : le courriel ou ses pièces jointes.',
    'nom_fichier_indisponible': 'Trop de fichiers portent déjà ce nom dans ce dossier : choisissez un autre dossier.',
    'route_inconnue': 'Action inconnue : rechargez la page.',
    'methode_refusee': 'Action refusée : rechargez la page.',
    'resume_absent': 'Résumé introuvable : relancez « Résumer avec l’IA ».',
    'resume_pas_pret': 'Le résumé n’est pas encore prêt.',
    'lot_non_confirme': 'Ce classement n’a pas encore été confirmé.',
    'piece_jointe_absente': 'Pièce jointe introuvable : rouvrez le courriel.',
    'piece_invalide': 'Pièce mal désignée : rouvrez le courriel.',
    'piece_modifiee': 'Le courriel a changé depuis son affichage : rouvrez-le avant de classer ses pièces. Rien n’a été copié.',
    'piece_non_classable': 'Cette pièce ne peut pas être classée d’ici : téléchargez-la.',
}


def expliquer(code):
    """Message français d'un code du lecteur ou de la lecture IMAP, ou ''."""
    return MESSAGES.get(str(code or '').split(':')[0], '')

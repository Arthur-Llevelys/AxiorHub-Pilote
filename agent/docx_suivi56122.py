"""5.6.122 (lot RW2) : lire les paragraphes d'un document Word et y écrire des MODIFICATIONS SUIVIES (révisions Word), sans dépendance.

Utilisé par la vue scindée (``vue_scindee56122``) quand aucun serveur de documents n'est installé : l'avocat donne ses instructions à gauche,
voit le document à droite, et chaque proposition acceptée est écrite dans le fichier comme une révision que Word, LibreOffice, OnlyOffice
ou Collabora montrent et permettent d'accepter ou de refuser :
- insertion d'un ou plusieurs paragraphes après un paragraphe (``w:ins`` sur les passages et sur la marque de paragraphe) ;
- remplacement d'un extrait (ancien texte en ``w:del``/``w:delText``, nouveau en ``w:ins``) — seulement dans un paragraphe simple (sans
  lien, champ, contrôle de contenu ni révision déjà présente) ; sinon refus lisible, jamais une écriture approximative ;
- commentaire rattaché à un paragraphe (partie ``word/comments.xml`` créée au besoin, relation et type déclarés) ;
- 5.6.126 (lot WR) : révision d'un paragraphe entier au plus juste (``revise_paragraph``) : seule la portion qui change est écrite
  (``ecart``), les passages touchés sont coupés et gardent leur mise en forme ; un passage qui contient autre chose que du texte refuse
  (``revisable``), et la proposition devient alors un commentaire. Un commentaire peut porter son auteur (note interne ou motif).
Le XML est modifié comme du texte, à l'endroit exact du paragraphe visé : tout le reste du fichier (styles, numérotation, en-têtes, images,
autres parties de l'archive) est recopié à l'identique. Le résultat est relu (XML bien formé) avant d'être rendu.
"""
from datetime import datetime, timezone
from html import unescape
import io
import re
import xml.etree.ElementTree as ET
import zipfile

from .common import Stop

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
AUTEUR = 'AxiorHub (IA)'
TAILLE_MAX = 15 * 1024 * 1024
DOCUMENT = 'word/document.xml'
COMMENTAIRES = 'word/comments.xml'
RELATIONS = 'word/_rels/document.xml.rels'
TYPES = '[Content_Types].xml'
REL_COMMENTAIRES = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments'
TYPE_COMMENTAIRES = 'application/vnd.openxmlformats-officedocument.wordprocessingml.comments+xml'
COMPLEXES = ('<w:hyperlink', '<w:fldSimple', '<w:fldChar', '<w:sdt', '<w:ins ', '<w:ins>', '<w:del ', '<w:del>', '<w:smartTag', '<w:moveFrom', '<w:moveTo',
             '<w:customXml', '<w:object', '<mc:AlternateContent')
_JETON = re.compile(r'<w:p(?=[\s>/])[^>]*?(/?)>|</w:p>')


def _esc(texte):
    return str(texte).replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def lire(raw):
    """(archive ouverte, XML du document) ; contrôle de taille et de forme."""
    if not isinstance(raw, (bytes, bytearray)) or len(raw) > TAILLE_MAX:
        raise Stop('document_word_trop_volumineux')
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        xml = z.read(DOCUMENT).decode('utf-8')
    except (zipfile.BadZipFile, KeyError, UnicodeDecodeError):
        raise Stop('document_word_illisible') from None
    return z, xml


def _spans(xml):
    """Positions (début, fin) des paragraphes de premier niveau du corps (un paragraphe dans une zone de texte reste dans son paragraphe)."""
    corps = xml.find('<w:body')
    out, pile = [], []
    for m in _JETON.finditer(xml, corps if corps >= 0 else 0):
        if m.group(0) == '</w:p>':
            if pile:
                debut = pile.pop()
                if not pile:
                    out.append((debut, m.end()))
        elif m.group(1) == '/':
            if not pile:
                out.append((m.start(), m.end()))
        else:
            pile.append(m.start())
    return out


def _segments(px):
    """Texte du paragraphe par morceaux : normal, inséré, supprimé (révisions déjà présentes comprises)."""
    out, etat = [], []
    for m in re.finditer(r'<w:(ins|del)\b[^>]*?(/?)>|</w:(ins|del)>|<w:t(?:\s[^>]*)?>([^<]*)</w:t>|<w:delText(?:\s[^>]*)?>([^<]*)</w:delText>|<w:tab/>|<w:br/>', px):
        g = m.group(0)
        if m.group(1) and not m.group(2):
            etat.append(m.group(1))
        elif m.group(3):
            if etat:
                etat.pop()
        elif m.group(4) is not None or m.group(5) is not None or g in ('<w:tab/>', '<w:br/>'):
            texte = '\t' if g == '<w:tab/>' else '\n' if g == '<w:br/>' else unescape(m.group(4) if m.group(4) is not None else m.group(5))
            genre = 'del' if 'del' in etat or m.group(5) is not None else ('ins' if 'ins' in etat else 'normal')
            if out and out[-1]['genre'] == genre:
                out[-1]['texte'] += texte
            else:
                out.append({'genre': genre, 'texte': texte})
    return out


def _style(px):
    m = re.search(r'<w:pStyle w:val="([^"]+)"', px)
    return m.group(1) if m else ''


def paragraphes(xml):
    out = []
    for i, (a, b) in enumerate(_spans(xml)):
        px = xml[a:b]
        seg = _segments(px)
        texte = ''.join(s['texte'] for s in seg if s['genre'] != 'del')
        out.append({'index': i, 'debut': a, 'fin': b, 'xml': px, 'texte': texte, 'segments': seg, 'style': _style(px),
                    'simple': not any(c in px for c in COMPLEXES)})
    return out


def blocs(raw):
    """Blocs au format du pont (``block_id``, ``text``, ``patchable``) pour la préparation des propositions ; paragraphes vides écartés."""
    _z, xml = lire(raw)
    return [{'block_id': 'b%d' % p['index'], 'text': p['texte'], 'patchable': True, 'style': p['style'], 'simple': p['simple']}
            for p in paragraphes(xml) if p['texte'].strip()]


def _ids(texte):
    return [int(x) for x in re.findall(r'w:id="(\d+)"', texte)]


def _quand(quand=None):
    return (quand or datetime.now(timezone.utc)).strftime('%Y-%m-%dT%H:%M:%SZ')


def _run_props(px):
    """Mise en forme du premier passage du paragraphe (reprise pour le texte nouveau)."""
    m = re.search(r'<w:r\b[^>]*>\s*(<w:rPr>.*?</w:rPr>)', px, re.S)
    return m.group(1) if m else ''


def _para_insere(ligne, rev, auteur, date, ppr=''):
    marque = '<w:rPr><w:ins w:id="%d" w:author="%s" w:date="%s"/></w:rPr>' % (rev(), _esc(auteur), date)
    if ppr:
        ppr = re.sub(r'<w:rPr>.*?</w:rPr>', '', ppr, flags=re.S).replace('</w:pPr>', marque + '</w:pPr>')
    else:
        ppr = '<w:pPr>%s</w:pPr>' % marque
    return ('<w:p>%s<w:ins w:id="%d" w:author="%s" w:date="%s"><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:ins></w:p>'
            % (ppr, rev(), _esc(auteur), date, _esc(ligne)))


def _remplacer(px, attendu, nouveau, rev, auteur, date):
    """Paragraphe simple : tous ses passages supprimés en révision, puis le texte modifié inséré en révision (mise en forme du premier passage)."""
    debut_runs = re.search(r'<w:r[\s>]', px)
    fin = px.rfind('</w:p>')
    if not debut_runs:
        raise Stop('paragraphe_sans_texte')
    texte = ''.join(s['texte'] for s in _segments(px) if s['genre'] != 'del')
    if texte.count(attendu) != 1:
        raise Stop('texte_change')
    zone = px[debut_runs.start():fin]
    seuls = re.findall(r'<w:r\b[^>]*>.*?</w:r>', zone, re.S)
    if len(seuls) == 1 and zone.strip() == seuls[0].strip() and '<w:tab/>' not in zone and '<w:br/>' not in zone:
        # un seul passage : seul l'extrait change (avant, ancien barré, nouveau inséré, après), même mise en forme
        rpr = _run_props(px)
        avant, apres = texte.split(attendu, 1)
        run = lambda t: '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, _esc(t)) if t else ''
        return (px[:debut_runs.start()] + run(avant)
                + '<w:del w:id="%d" w:author="%s" w:date="%s"><w:r>%s<w:delText xml:space="preserve">%s</w:delText></w:r></w:del>' % (rev(), _esc(auteur), date, rpr, _esc(attendu))
                + '<w:ins w:id="%d" w:author="%s" w:date="%s"><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:ins>' % (rev(), _esc(auteur), date, rpr, _esc(nouveau))
                + run(apres) + px[fin:])
    supprime = re.sub(r'<w:t(\s[^>]*)?>', lambda m: '<w:delText%s>' % (m.group(1) or ' xml:space="preserve"'), zone).replace('</w:t>', '</w:delText>')
    rpr = _run_props(px)
    ajout = texte.replace(attendu, nouveau, 1)
    return (px[:debut_runs.start()] + '<w:del w:id="%d" w:author="%s" w:date="%s">%s</w:del>' % (rev(), _esc(auteur), date, supprime)
            + '<w:ins w:id="%d" w:author="%s" w:date="%s"><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:ins>' % (rev(), _esc(auteur), date, rpr, _esc(ajout))
            + px[fin:])


# ---------------------------------------------------------------------------------------- 5.6.126 (lot WR) : révision au plus juste
_RUN = re.compile(r'<w:r(?:\s[^>]*)?>(?:(?!</w:r>).)*</w:r>', re.S)
_RUN_SIMPLE = re.compile(r'<w:r(?:\s[^>]*)?>\s*(<w:rPr>(?:(?!</w:rPr>).)*</w:rPr>|<w:rPr/>)?\s*(?:<w:lastRenderedPageBreak/>\s*)?'
                         r'(?:<w:t(?:\s[^>]*)?>([^<]*)</w:t>)?\s*</w:r>', re.S)
_MOTS = re.compile(r'\s+|\w+|[^\w\s]', re.U)


def ecart(ancien, nouveau):
    """(début, fin, texte nouveau) : la plus petite portion de ``ancien`` (en caractères, découpée aux mots) à remplacer par ``texte nouveau``
    pour obtenir ``nouveau`` ; préfixe et suffixe communs gardés tels quels. ``None`` si les deux textes sont identiques. Une simple insertion
    rend une portion vide (``début == fin``) : rien n'est supprimé."""
    a, b = _MOTS.findall(ancien), _MOTS.findall(nouveau)
    if ''.join(a) != ancien or ''.join(b) != nouveau:
        return None
    if a == b:
        return None
    i = 0
    while i < len(a) and i < len(b) and a[i] == b[i]:
        i += 1
    j = 0
    while j < len(a) - i and j < len(b) - i and a[len(a) - 1 - j] == b[len(b) - 1 - j]:
        j += 1
    debut = len(''.join(a[:i]))
    fin = len(ancien) - len(''.join(a[len(a) - j:])) if j else len(ancien)
    return debut, fin, ''.join(b[i:len(b) - j])


def _passages(px):
    """Passages (``w:r``) de premier niveau du paragraphe : position, propriétés, texte, et s'ils sont réécrivables (texte seul)."""
    out, pos = [], 0
    for m in _RUN.finditer(px):
        simple = _RUN_SIMPLE.fullmatch(m.group(0))
        texte = ''.join(x['texte'] for x in _segments(m.group(0)))
        out.append({'debut': m.start(), 'fin': m.end(), 'rpr': (simple.group(1) or '') if simple else '', 'simple': bool(simple),
                    'texte': texte, 'pos': pos})
        pos += len(texte)
    return out


def revisable(paragraphe, nouveau):
    """Vrai si ``nouveau`` peut remplacer le texte du paragraphe par une révision propre : paragraphe simple, écart trouvé, et chaque passage
    touché ne contient que du texte (pas de tabulation, saut, champ ni image) — sinon la proposition devient un commentaire."""
    if not paragraphe.get('simple'):
        return False
    e = ecart(paragraphe['texte'], nouveau)
    if e is None:
        return False
    runs = _passages(paragraphe['xml'])
    if ''.join(r['texte'] for r in runs) != paragraphe['texte']:
        return False
    touches = _touches(runs, e[0], e[1])
    return bool(touches) and all(r['simple'] for r in touches)


def _touches(runs, debut, fin):
    """Passages touchés par la portion [début, fin) ; pour une insertion pure, le passage qui contient le point d'insertion (fin du passage
    précédent de préférence, pour reprendre la mise en forme du texte qui précède)."""
    if debut < fin:
        return [r for r in runs if r['pos'] < fin and r['pos'] + len(r['texte']) > debut]
    avec = [r for r in runs if r['texte'] and r['pos'] < debut <= r['pos'] + len(r['texte'])]
    if not avec and debut == 0:
        avec = [r for r in runs if r['texte']][:1]
    return avec[:1]


def _reviser(px, ancien_texte, nouveau, rev, auteur, date):
    """Remplace dans le paragraphe la seule portion qui change (``ecart``) : les passages touchés sont coupés, la partie retirée passe en
    ``w:del`` avec SA mise en forme, le texte nouveau en ``w:ins`` avec la mise en forme du premier passage touché ; tout le reste du
    paragraphe (autres passages, signets, marques) est recopié à l'identique."""
    e = ecart(ancien_texte, nouveau)
    if e is None:
        raise Stop('texte_change')
    debut, fin, ajout = e
    runs = _passages(px)
    if ''.join(r['texte'] for r in runs) != ancien_texte:
        raise Stop('texte_change')
    touches = _touches(runs, debut, fin)
    if not touches or not all(r['simple'] for r in touches):
        raise Stop('paragraphe_complexe')
    run = lambda rpr, t: '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, _esc(t)) if t else ''
    insertion = lambda: ('<w:ins w:id="%d" w:author="%s" w:date="%s"><w:r>%s<w:t xml:space="preserve">%s</w:t></w:r></w:ins>'
                         % (rev(), _esc(auteur), date, touches[0]['rpr'], _esc(ajout))) if ajout else ''
    if debut == fin:      # insertion pure : le passage est coupé au point d'insertion, rien n'est supprimé
        r = touches[0]
        a = debut - r['pos']
        return px[:r['debut']] + run(r['rpr'], r['texte'][:a]) + insertion() + run(r['rpr'], r['texte'][a:]) + px[r['fin']:]
    morceaux = [px[:touches[0]['debut']]]
    for k, r in enumerate(touches):
        a, b = max(debut - r['pos'], 0), min(fin - r['pos'], len(r['texte']))
        if k:
            morceaux.append(px[touches[k - 1]['fin']:r['debut']])
        morceaux.append(run(r['rpr'], r['texte'][:a]))
        morceaux.append('<w:del w:id="%d" w:author="%s" w:date="%s"><w:r>%s<w:delText xml:space="preserve">%s</w:delText></w:r></w:del>'
                        % (rev(), _esc(auteur), date, r['rpr'], _esc(r['texte'][a:b])))
        if k == len(touches) - 1:
            morceaux.append(insertion())
            morceaux.append(run(r['rpr'], r['texte'][b:]))
    morceaux.append(px[touches[-1]['fin']:])
    return ''.join(morceaux)


def _commenter(px, cid):
    ppr = re.search(r'<w:pPr>.*?</w:pPr>|<w:pPr/>', px, re.S)
    ouverture = re.match(r'<w:p\b[^>]*>', px)
    if px.endswith('/>'):   # paragraphe vide auto-fermant
        return px[:-2] + '><w:commentRangeStart w:id="%d"/><w:commentRangeEnd w:id="%d"/><w:r><w:commentReference w:id="%d"/></w:r></w:p>' % (cid, cid, cid)
    pos = ppr.end() if ppr else ouverture.end()
    fin = px.rfind('</w:p>')
    return (px[:pos] + '<w:commentRangeStart w:id="%d"/>' % cid + px[pos:fin] + '<w:commentRangeEnd w:id="%d"/><w:r><w:commentReference w:id="%d"/></w:r>' % (cid, cid)
            + px[fin:])


def appliquer(raw, operations, auteur=AUTEUR, quand=None, suivi=True):
    """Applique des opérations du pont (``action``, ``block_id`` = « b<index> », ``expected``, ``replacement``) en révisions Word ; rend les octets.
    Chaque ancre est relue : un paragraphe changé, absent ou complexe (pour un remplacement) arrête tout, rien n'est écrit.
    5.6.123 : quand une révision est écrite, le suivi des modifications est aussi ACTIVÉ dans le document (``activer_suivi``), pour que la
    frappe suivante de l'avocat soit suivie elle aussi. Un document protégé ou aux réglages inconnus garde ses révisions sans activation
    (``suivi_active`` permet de le signaler)."""
    z, xml = lire(raw)
    paras = {'b%d' % p['index']: p for p in paragraphes(xml)}
    date = _quand(quand)
    parties = {n: z.read(n) for n in z.namelist()}
    commentaires = parties.get(COMMENTAIRES, b'').decode('utf-8')
    compteur = [max(_ids(xml) + _ids(commentaires) + [0])]

    def rev():
        compteur[0] += 1
        return compteur[0]
    changements = {}       # index du paragraphe → [XML du paragraphe visé, paragraphes insérés après lui]
    nouveaux_commentaires = []
    for op in operations:
        p = paras.get(str(op.get('block_id') or ''))
        if p is None:
            raise Stop('ancre_absente')
        action, attendu, texte = op.get('action'), str(op.get('expected') or ''), str(op.get('replacement') or '')
        cible = changements.setdefault(p['index'], [p['xml'], ''])
        if action == 'replace_text':
            if not p['simple']:
                raise Stop('paragraphe_complexe')
            if not attendu or p['texte'].count(attendu) != 1:
                raise Stop('texte_change')
            cible[0] = _remplacer(cible[0], attendu, texte, rev, auteur, date)
        elif action == 'revise_paragraph':   # 5.6.126 (lot WR) : paragraphe entier attendu, nouveau texte complet ; seul l'écart est écrit
            if p['texte'] != attendu or cible[0] != p['xml']:
                raise Stop('texte_change')
            if not revisable(p, texte):
                raise Stop('paragraphe_complexe')
            cible[0] = _reviser(cible[0], attendu, texte, rev, op.get('author') or auteur, date)
        elif action in ('insert_after_block', 'add_comment'):
            if p['texte'] != attendu:
                raise Stop('texte_change')
            if action == 'insert_after_block':
                ppr = re.search(r'<w:pPr>.*?</w:pPr>', p['xml'], re.S)
                corps = ppr.group(0) if ppr and not re.search(r'Heading|Titre|Title', ppr.group(0)) and '<w:numPr>' not in ppr.group(0) else ''
                cible[1] += ''.join(_para_insere(ligne, rev, auteur, date, corps) for ligne in texte.split('\n'))
            else:
                cid = rev()
                cible[0] = _commenter(cible[0], cid)
                lignes = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % _esc(x) for x in texte.split('\n'))   # 5.6.126 : plusieurs lignes
                nouveaux_commentaires.append('<w:comment w:id="%d" w:author="%s" w:date="%s" w:initials="IA">%s</w:comment>'
                                             % (cid, _esc(op.get('author') or auteur), date, lignes))
        else:
            raise Stop('commande_invalide')
    morceaux, pos = [], 0
    for p in sorted(paras.values(), key=lambda x: x['debut']):
        if p['index'] in changements:
            morceaux.append(xml[pos:p['debut']])
            morceaux.extend(changements[p['index']])
            pos = p['fin']
    morceaux.append(xml[pos:])
    xml2 = ''.join(morceaux)
    parties[DOCUMENT] = xml2.encode('utf-8')
    if nouveaux_commentaires:
        if not commentaires:
            commentaires = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:comments xmlns:w="%s"></w:comments>' % W)
        parties[COMMENTAIRES] = commentaires.replace('</w:comments>', ''.join(nouveaux_commentaires) + '</w:comments>').encode('utf-8')
        rels = parties.get(RELATIONS, b'').decode('utf-8')
        if rels and REL_COMMENTAIRES not in rels:
            n = max([int(x) for x in re.findall(r'Id="rId(\d+)"', rels)] + [0]) + 1
            parties[RELATIONS] = rels.replace('</Relationships>', '<Relationship Id="rId%d" Type="%s" Target="comments.xml"/></Relationships>' % (n, REL_COMMENTAIRES)).encode('utf-8')
        types = parties.get(TYPES, b'').decode('utf-8')
        if types and '/word/comments.xml' not in types:
            parties[TYPES] = types.replace('</Types>', '<Override PartName="/word/comments.xml" ContentType="%s"/></Types>' % TYPE_COMMENTAIRES).encode('utf-8')
    for nom in (DOCUMENT, COMMENTAIRES, RELATIONS, TYPES):
        if nom in parties:
            try:
                ET.fromstring(parties[nom])
            except ET.ParseError:
                raise Stop('document_word_resultat_invalide') from None
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for info in z.infolist():
            dest.writestr(info, parties[info.filename])
        for nom in parties:
            if nom not in z.namelist():
                dest.writestr(nom, parties[nom])
    resultat = out.getvalue()
    if suivi and any(op.get('action') in ('replace_text', 'insert_after_block', 'revise_paragraph') for op in operations):
        try:
            resultat = activer_suivi(resultat)
        except Stop as ex:
            if str(ex) != 'reglages_word_a_controler':
                raise
    return resultat


def activer_suivi(raw):
    """5.6.123 : active le suivi des modifications pour la suite de la frappe (``w:trackRevisions`` et ``w:revisionView`` dans
    word/settings.xml). Conserve les espaces de noms Word ; refuse les structures inconnues ou protégées (``reglages_word_a_controler``)."""
    z, _ = lire(raw)
    nom = 'word/settings.xml'
    autres = {}
    if nom not in z.namelist():
        # Le générateur minimal d'AxiorHub n'écrit pas toujours de partie settings.
        rels = z.read(RELATIONS).decode('utf8')
        types = z.read(TYPES).decode('utf8')
        if (
            '/settings' in rels
            or '/word/settings.xml' in types
            or '</Relationships>' not in rels
            or '</Types>' not in types
            or 'rIdAxiorHubRevision' in rels
        ):
            raise Stop('reglages_word_a_controler')
        autres[RELATIONS] = rels.replace(
            '</Relationships>',
            '<Relationship Id="rIdAxiorHubRevision" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/settings" Target="settings.xml"/></Relationships>',
        ).encode()
        autres[TYPES] = types.replace(
            '</Types>',
            '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/></Types>',
        ).encode()
        s = f'<w:settings xmlns:w="{W}"></w:settings>'
    else:
        s = z.read(nom).decode('utf-8')
    tag = '{' + W + '}'
    root = ET.fromstring(s)
    if (
        root.tag != tag + 'settings'
        or not re.search(r'<w:settings\b', s)
        or root.find(tag + 'documentProtection') is not None
    ):
        raise Stop('reglages_word_a_controler')
    for n, chaine in [
        (
            'revisionView',
            '<w:revisionView w:markup="1" w:insDel="1" w:formatting="1"/>',
        ),
        ('trackRevisions', '<w:trackRevisions/>'),
    ]:
        regex = r'<w:' + n + r'\b[^>]*?/>'
        if root.find(tag + n) is not None:
            if len(root.findall(tag + n)) != 1 or len(re.findall(regex, s)) != 1:
                raise Stop('reglages_word_a_controler')
            s = re.sub(regex, chaine, s, count=1)
        else:
            suivants = 'trackRevisions|' if n == 'revisionView' else ''
            match = re.search(
                r'<w:(?:'
                + suivants
                + r'doNotTrackMoves|doNotTrackFormatting|documentProtection|defaultTabStop|compat|characterSpacingControl|rsids|themeFontLang|decimalSymbol|listSeparator)\b|</w:settings>',
                s,
            )
            if not match:
                raise Stop('reglages_word_a_controler')
            s = s[: match.start()] + chaine + s[match.start() :]
    if ET.fromstring(s).find(tag + 'trackRevisions') is None:
        raise Stop('reglages_word_a_controler')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for i in z.infolist():
            if i.filename != nom:
                dest.writestr(
                    i, autres[i.filename] if i.filename in autres else z.read(i)
                )
        dest.writestr(nom, s.encode('utf8'))
    return out.getvalue()


def suivi_active(raw):
    """Vrai si le document demande à Word de suivre les modifications (``w:trackRevisions``)."""
    z, _ = lire(raw)
    try:
        s = z.read('word/settings.xml').decode('utf-8')
    except KeyError:
        return False
    try:
        return ET.fromstring(s).find('{%s}trackRevisions' % W) is not None
    except ET.ParseError:
        return False


def apercu(raw):
    """Paragraphes à afficher (style, morceaux normal / inséré / supprimé, commentaires de l'IA)."""
    z, xml = lire(raw)
    try:
        com = z.read(COMMENTAIRES).decode('utf-8')
    except KeyError:
        com = ''
    textes = {int(i): unescape(re.sub(r'<[^>]+>', '', t)) for i, t in re.findall(r'<w:comment w:id="(\d+)"[^>]*>(.*?)</w:comment>', com, re.S)}
    out = []
    for p in paragraphes(xml):
        ids = [int(x) for x in re.findall(r'<w:commentReference w:id="(\d+)"', p['xml'])]
        out.append({'id': 'b%d' % p['index'], 'style': p['style'], 'titre': bool(re.search(r'Heading|Titre|Title', p['style'])),
                    'segments': p['segments'], 'commentaires': [textes[i] for i in ids if i in textes]})
    return out

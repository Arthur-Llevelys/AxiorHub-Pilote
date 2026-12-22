"""5.6.128 (P13, décision D4) : style du cabinet tiré d'un document de référence Word, montré, modifiable, validé, puis appliqué.

- **Lecture** (``extraire``) : seulement la mise en forme du document de référence — police, taille, interligne, espaces avant et après,
  retrait de première ligne, alignement (défauts du document et style « Normal »), marges de la section, en-tête et pied de page (texte
  seul : une partie qui porte une image n'est pas reprise et c'est dit), présence d'une numérotation. Le texte du corps n'est jamais lu ni
  gardé. Un document à macros (``vbaProject.bin``) est refusé (``corporate5636.check_docx``).
- **Validation** : le style tiré est montré dans un formulaire ; l'avocat le corrige puis le valide (réglage ``style56128:cabinet``,
  révisé) ; rien n'est appliqué tant qu'il n'est pas validé.
- **Application** (``appliquer``) : au document Word produit — défauts et style « Normal » de ``styles.xml`` (créé s'il manque), marges de
  chaque section, en-tête et pied repris du document de référence s'ils ont été retenus. Corporate d'abord (actes produits sur le modèle
  générique ; un modèle Word du cabinet garde sa propre mise en forme).
- **Contrôle de conformité** (``controler``) : le document produit relu de la même façon ; tout écart (police, taille, interligne, marges)
  est dit.
"""
import io
import json
import re
import zipfile

from .common import Stop

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REGLAGE = 'style56128:cabinet'
PREFIXE = 'm56128/style/'
CHAMPS = ('police', 'taille_pt', 'interligne', 'avant_pt', 'apres_pt', 'retrait_cm', 'alignement', 'marge_haut_cm', 'marge_droite_cm',
          'marge_bas_cm', 'marge_gauche_cm')
ALIGNEMENTS = {'both': 'justifié', 'left': 'à gauche', 'start': 'à gauche', 'center': 'centré', 'right': 'à droite', 'end': 'à droite'}
DEFAUT = {'police': 'Calibri', 'taille_pt': 11.0, 'interligne': 1.0, 'avant_pt': 0.0, 'apres_pt': 0.0, 'retrait_cm': 0.0, 'alignement': 'left',
          'marge_haut_cm': 2.54, 'marge_droite_cm': 2.54, 'marge_bas_cm': 2.54, 'marge_gauche_cm': 2.54}
MAX_ENTETE = 20_000


def _attr(xml, balise, nom):
    m = re.search(r'<w:%s\b[^>]*\bw:%s="([^"]*)"' % (balise, nom), xml or '')
    return m.group(1) if m else None


def _bloc(xml, debut, fin):
    i = (xml or '').find(debut)
    if i < 0:
        return ''
    j = xml.find(fin, i)
    return xml[i:j + len(fin)] if j > 0 else ''


def _nombre(v, defaut=None):
    try:
        return float(v)
    except (TypeError, ValueError):
        return defaut


def _lire_style(styles):
    """Valeurs des défauts du document, surchargées par le style « Normal »."""
    out = {}
    for bloc in (_bloc(styles, '<w:docDefaults', '</w:docDefaults>'),
                 next((m.group(0) for m in re.finditer(r'<w:style\b[^>]*w:styleId="Normal"[^>]*>.*?</w:style>', styles or '', re.S)), '')):
        if not bloc:
            continue
        police = _attr(bloc, 'rFonts', 'ascii') or _attr(bloc, 'rFonts', 'hAnsi')
        if police:
            out['police'] = police
        sz = _nombre(_attr(bloc, 'sz', 'val'))
        if sz:
            out['taille_pt'] = sz / 2
        ligne, regle = _nombre(_attr(bloc, 'spacing', 'line')), _attr(bloc, 'spacing', 'lineRule')
        if ligne and (regle in (None, 'auto')):
            out['interligne'] = round(ligne / 240, 2)
        for nom, cle in (('before', 'avant_pt'), ('after', 'apres_pt')):
            v = _nombre(_attr(bloc, 'spacing', nom))
            if v is not None:
                out[cle] = round(v / 20, 1)
        v = _nombre(_attr(bloc, 'ind', 'firstLine'))
        if v is not None:
            out['retrait_cm'] = round(v / 567, 2)
        jc = _attr(bloc, 'jc', 'val')
        if jc:
            out['alignement'] = jc
    return out


def _parties(z):
    noms = set(z.namelist())
    lire = lambda n: z.read(n).decode('utf-8') if n in noms else ''   # noqa: E731
    return noms, lire


def _entete_pied(z, noms, lire, document):
    """XML de l'en-tête et du pied par défaut, texte seul ; (xml, raison) — raison si une partie n'est pas reprise."""
    rels = lire('word/_rels/document.xml.rels')
    out, raisons = {}, []
    for genre, balise in (('entete', 'headerReference'), ('pied', 'footerReference')):
        m = re.search(r'<w:%s\b[^>]*w:type="default"[^>]*r:id="([^"]+)"' % balise, document) or \
            re.search(r'<w:%s\b[^>]*r:id="([^"]+)"' % balise, document)
        if not m:
            continue
        cible = re.search(r'<Relationship\b[^>]*Id="%s"[^>]*Target="([^"]+)"' % re.escape(m.group(1)), rels) or \
            re.search(r'<Relationship\b[^>]*Target="([^"]+)"[^>]*Id="%s"' % re.escape(m.group(1)), rels)
        if not cible:
            continue
        nom = 'word/' + cible.group(1).lstrip('/').replace('word/', '')
        xml = lire(nom)
        rels_partie = lire(nom.replace('word/', 'word/_rels/') + '.rels')
        if not xml or len(xml) > MAX_ENTETE:
            continue
        if 'image' in rels_partie or '<w:drawing' in xml or '<w:pict' in xml:
            raisons.append('%s avec une image : non repris' % ('En-tête' if genre == 'entete' else 'Pied de page'))
            continue
        out[genre] = xml
    return out, raisons


def extraire(raw):
    """Style du document de référence : {champs…, 'entete': xml|'', 'pied': xml|'', 'numerotation': bool, 'raisons': [...]}."""
    from .corporate5636 import check_docx
    check_docx(raw)                                     # .docx lisible, 8 Mo au plus, jamais de macros
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        noms, lire = _parties(z)
        styles, document = lire('word/styles.xml'), lire('word/document.xml')
        style = dict(DEFAUT)
        style.update(_lire_style(styles))
        sect = list(re.finditer(r'<w:sectPr\b.*?</w:sectPr>', document, re.S))
        if sect:
            dernier = sect[-1].group(0)
            for nom, cle in (('top', 'marge_haut_cm'), ('right', 'marge_droite_cm'), ('bottom', 'marge_bas_cm'), ('left', 'marge_gauche_cm')):
                v = _nombre(_attr(dernier, 'pgMar', nom))
                if v is not None:
                    style[cle] = round(v / 567, 2)
        ep, raisons = _entete_pied(z, noms, lire, document)
    style.update(entete=ep.get('entete', ''), pied=ep.get('pied', ''), numerotation='word/numbering.xml' in noms, raisons=raisons)
    return style


def resume(style):
    return ('%s %g pt, interligne %g, avant %g pt, après %g pt, retrait %g cm, %s ; marges %g / %g / %g / %g cm (haut, droite, bas, gauche)'
            % (style['police'], style['taille_pt'], style['interligne'], style['avant_pt'], style['apres_pt'], style['retrait_cm'],
               ALIGNEMENTS.get(style['alignement'], style['alignement']), style['marge_haut_cm'], style['marge_droite_cm'], style['marge_bas_cm'],
               style['marge_gauche_cm']))


def corriger(style, saisie):
    """Valeurs saisies par l'avocat, bornées ; rend un nouveau style (en-tête et pied gardés ou retirés selon les cases)."""
    out = dict(style)
    police = re.sub(r'[^\w \-]', '', str(saisie.get('police') or style.get('police') or ''), flags=re.U).strip()[:60]
    if not police:
        raise Stop('style_police_requise')
    out['police'] = police
    bornes = {'taille_pt': (6, 30), 'interligne': (0.8, 3), 'avant_pt': (0, 72), 'apres_pt': (0, 72), 'retrait_cm': (0, 5),
              'marge_haut_cm': (0.5, 6), 'marge_droite_cm': (0.5, 6), 'marge_bas_cm': (0.5, 6), 'marge_gauche_cm': (0.5, 6)}
    for cle, (bas, haut) in bornes.items():
        v = _nombre(str(saisie.get(cle, style.get(cle))).replace(',', '.'))
        if v is None or not bas <= v <= haut:
            raise Stop('style_valeur_invalide')
        out[cle] = round(v, 2)
    if str(saisie.get('alignement') or out['alignement']) not in ALIGNEMENTS:
        raise Stop('style_valeur_invalide')
    out['alignement'] = str(saisie.get('alignement') or out['alignement'])
    for cle in ('entete', 'pied'):
        if saisie.get('garder_' + cle) not in (True, 'on', '1', 'true'):
            out[cle] = ''
    return out


# ------------------------------------------------------------------------------------------------ application
def _rpr(style):
    return ('<w:rPr><w:rFonts w:ascii="%s" w:hAnsi="%s" w:cs="%s" w:eastAsia="%s"/><w:sz w:val="%d"/><w:szCs w:val="%d"/></w:rPr>'
            % ((style['police'],) * 4 + (round(style['taille_pt'] * 2),) * 2))


def _ppr(style):
    return ('<w:pPr><w:spacing w:before="%d" w:after="%d" w:line="%d" w:lineRule="auto"/><w:ind w:firstLine="%d"/><w:jc w:val="%s"/></w:pPr>'
            % (round(style['avant_pt'] * 20), round(style['apres_pt'] * 20), round(style['interligne'] * 240), round(style['retrait_cm'] * 567),
               style['alignement']))


def _styles(xml, style):
    defauts = '<w:docDefaults><w:rPrDefault>%s</w:rPrDefault><w:pPrDefault>%s</w:pPrDefault></w:docDefaults>' % (_rpr(style), _ppr(style))
    normal = ('<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/>%s%s</w:style>' % (_ppr(style), _rpr(style)))
    if not xml:
        return '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:styles xmlns:w="%s">%s%s</w:styles>' % (W, defauts, normal)
    xml = re.sub(r'<w:docDefaults\b.*?</w:docDefaults>', '', xml, flags=re.S)
    xml = re.sub(r'<w:style\b[^>]*w:styleId="Normal"[^>]*>.*?</w:style>', '', xml, flags=re.S)
    return re.sub(r'(<w:styles\b[^>]*>)', lambda m: m.group(1) + defauts + normal, xml, count=1)


def _marges(document, style):
    marge = ('w:top="%d" w:right="%d" w:bottom="%d" w:left="%d"' % tuple(round(style[k] * 567) for k in
                                                                          ('marge_haut_cm', 'marge_droite_cm', 'marge_bas_cm', 'marge_gauche_cm')))

    def section(m):
        s = m.group(0)
        if '<w:pgMar' in s:
            return re.sub(r'<w:pgMar\b[^>]*/>', lambda p: re.sub(r'w:(top|right|bottom|left)="[^"]*"', '', p.group(0)).replace('<w:pgMar', '<w:pgMar ' + marge), s)
        return s.replace('</w:sectPr>', '<w:pgMar %s/></w:sectPr>' % marge)
    return re.sub(r'<w:sectPr\b.*?</w:sectPr>', section, document, flags=re.S)


def appliquer(raw, style):
    """Nouveau DOCX : styles et marges du cabinet ; en-tête et pied du document de référence s'ils ont été retenus."""
    src, out = io.BytesIO(raw), io.BytesIO()
    with zipfile.ZipFile(src) as zin:
        noms = set(zin.namelist())
        lire = lambda n: zin.read(n).decode('utf-8') if n in noms else ''   # noqa: E731
        parties = {n: zin.read(n) for n in zin.namelist() if not n.lower().endswith('vbaproject.bin')}
        types, rels, document = lire('[Content_Types].xml'), lire('word/_rels/document.xml.rels'), lire('word/document.xml')
        if not document:
            raise Stop('modele_docx_invalide')
        parties['word/styles.xml'] = _styles(lire('word/styles.xml'), style).encode('utf-8')
        if 'word/styles.xml' not in noms:
            types = types.replace('</Types>', '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.'
                                              'wordprocessingml.styles+xml"/></Types>')
            rels = rels or ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/'
                            '2006/relationships"></Relationships>')
            rels = rels.replace('</Relationships>', '<Relationship Id="rIdStyle128" Type="%s/styles" Target="styles.xml"/></Relationships>' % R)
        document = _marges(document, style)
        for genre, balise, partie, ct, typ in (('entete', 'headerReference', 'word/header128.xml', 'header+xml', 'header'),
                                               ('pied', 'footerReference', 'word/footer128.xml', 'footer+xml', 'footer')):
            xml = style.get(genre) or ''
            if not xml:
                continue
            parties[partie] = xml.encode('utf-8')
            types = types.replace('</Types>', '<Override PartName="/%s" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.%s"/>'
                                              '</Types>' % (partie, ct))
            rid = 'rId%s128' % typ
            rels = (rels or '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"></Relationships>').replace(
                '</Relationships>', '<Relationship Id="%s" Type="%s/%s" Target="%s"/></Relationships>' % (rid, R, typ, partie[5:]))
            if 'xmlns:r=' not in document[:2000]:
                document = document.replace('<w:document ', '<w:document xmlns:r="%s" ' % R, 1)
            document = re.sub(r'<w:%s\b[^>]*/>' % balise, '', document)
            document = re.sub(r'(<w:sectPr\b[^>]*>)', lambda m: m.group(1) + '<w:%s w:type="default" r:id="%s"/>' % (balise, rid), document)
        parties['word/document.xml'] = document.encode('utf-8')
        parties['[Content_Types].xml'] = types.encode('utf-8')
        if rels:
            parties['word/_rels/document.xml.rels'] = rels.encode('utf-8')
        with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as zout:
            ordre = ['[Content_Types].xml'] + [n for n in parties if n != '[Content_Types].xml']
            for n in ordre:
                zout.writestr(zipfile.ZipInfo(n, date_time=(2020, 1, 1, 0, 0, 0)), parties[n])
    return out.getvalue()


def controler(raw, style):
    """Écarts entre le document produit et le style du cabinet (liste vide : conforme)."""
    lu = extraire(raw)
    ecarts = []
    for cle in CHAMPS:
        a, b = lu.get(cle), style.get(cle)
        if isinstance(b, float) and isinstance(a, (int, float)):
            if abs(a - b) > 0.05:
                ecarts.append('%s : %s au lieu de %s' % (cle, a, b))
        elif a != b:
            ecarts.append('%s : %s au lieu de %s' % (cle, a, b))
    return ecarts


# ------------------------------------------------------------------------------------------------ réglage du cabinet
def cabinet(desk):
    """Style VALIDÉ du cabinet, ou None."""
    r = desk.settings(REGLAGE, None) or {}
    return r.get('style') if r.get('valide') else None


def proposer(desk, raw, nom, owner):
    style = extraire(raw)
    r = desk.settings(REGLAGE, None) or {}
    desk.setting(REGLAGE, {'style': style, 'source': str(nom or '')[:200], 'valide': False, 'par': str(owner)[:80], 'le': desk.now(),
                           'revision': int(r.get('revision') or 0) + 1, 'precedent': r.get('style') if r.get('valide') else r.get('precedent')})
    desk.audit('style56128_propose', {'source': str(nom or '')[:120], 'par': str(owner)[:80]})
    return {'style': style, 'resume': resume(style), 'message': 'Style tiré du document : vérifiez-le, corrigez-le si besoin, puis validez-le.'}


def valider(desk, saisie, revision, owner):
    r = desk.settings(REGLAGE, None) or {}
    if not r.get('style'):
        raise Stop('style_absent')
    if str(revision) != str(r.get('revision')):
        raise Stop('version_perimee')
    style = corriger(r['style'], saisie)
    desk.setting(REGLAGE, dict(r, style=style, valide=True, par=str(owner)[:80], le=desk.now(), revision=int(r.get('revision') or 0) + 1))
    desk.audit('style56128_valide', {'par': str(owner)[:80], 'police': style['police'], 'taille': style['taille_pt']})
    return {'message': 'Style du cabinet validé : il s’applique aux actes produits (Corporate d’abord).', 'resume': resume(style)}


def retirer(desk, owner):
    r = desk.settings(REGLAGE, None) or {}
    desk.setting(REGLAGE, dict(r, valide=False, le=desk.now(), revision=int(r.get('revision') or 0) + 1))
    desk.audit('style56128_retire', {'par': str(owner)[:80]})
    return {'message': 'Style du cabinet retiré : les actes reprennent la mise en forme par défaut.'}


# ------------------------------------------------------------------------------------------------ 5.6.129 (lot A2, A2-2) : papier du cabinet
# Logo et signature relevés dans les documents déposés (``configuration56129``), montrés, puis retenus par l'avocat : ils sont rangés ici,
# à côté de la mise en forme, dans le réglage ``style56128:papier`` (révisé, précédent gardé, journal). PNG ou JPEG seulement (jamais de
# SVG ni de format qui porte du code), 1 Mo au plus par image.
PAPIER = 'style56128:papier'
GENRES_PAPIER = {'logo': 'Logo du cabinet', 'signature': 'Signature'}
MAX_IMAGE = 1_000_000


def type_image(octets):
    """« image/png » ou « image/jpeg » d'après la signature des octets ; None sinon."""
    b = bytes(octets or b'')[:8]
    if b.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png'
    if b.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg'
    return None


def empreinte_image(octets):
    import hashlib
    return hashlib.sha256(bytes(octets)).hexdigest()[:32]


def papier(desk):
    """{'logo': {...}|None, 'signature': {...}|None} retenus (sans les octets) : type, taille, empreinte, source, auteur, date."""
    r = desk.settings(PAPIER, None) or {}
    out = {}
    for genre in GENRES_PAPIER:
        x = r.get(genre)
        out[genre] = {k: v for k, v in x.items() if k != 'donnees'} if isinstance(x, dict) and x.get('donnees') else None
    out['revision'] = int(r.get('revision') or 0)
    return out


def image_papier(desk, genre):
    """(octets, type) de l'image retenue, ou None."""
    import base64
    x = (desk.settings(PAPIER, None) or {}).get(genre)
    if not isinstance(x, dict) or not x.get('donnees'):
        return None
    return base64.b64decode(x['donnees']), x.get('type', '')


def retenir_image(desk, owner, genre, octets, source=''):
    """Image retenue par l'avocat (son geste vaut validation) ; l'image précédente du même genre est gardée en « precedent »."""
    import base64
    if genre not in GENRES_PAPIER:
        raise Stop('papier_genre_inconnu')
    octets = bytes(octets or b'')
    mime = type_image(octets)
    if not mime:
        raise Stop('papier_image_refusee')
    if len(octets) > MAX_IMAGE:
        raise Stop('papier_image_trop_lourde')
    r = desk.settings(PAPIER, None) or {}
    neuf = {'donnees': base64.b64encode(octets).decode('ascii'), 'type': mime, 'taille': len(octets), 'empreinte': empreinte_image(octets),
            'source': str(source or '')[:200], 'par': str(owner)[:80], 'le': desk.now()}
    desk.setting(PAPIER, dict(r, **{genre: neuf, 'precedent_' + genre: r.get(genre), 'revision': int(r.get('revision') or 0) + 1}))
    desk.audit('style56128_papier', {'genre': genre, 'empreinte': neuf['empreinte'], 'source': neuf['source'][:120], 'par': str(owner)[:80]})
    return {'message': '%s retenu pour le papier du cabinet.' % GENRES_PAPIER[genre], 'empreinte': neuf['empreinte']}


def appliquer_si_valide(desk, raw):
    """Pour les producteurs d'actes : (octets, appliqué?) — jamais d'échec de production à cause du style."""
    style = cabinet(desk)
    if not style:
        return raw, False
    try:
        return appliquer(raw, style), True
    except Exception:   # noqa: BLE001 — l'acte reste produit dans sa mise en forme d'origine (dit par l'appelant)
        return raw, False


def section_html(desk, prefix, role):
    from html import escape as e
    r = desk.settings(REGLAGE, None) or {}
    s = r.get('style')
    peut = role in ('administrateur', 'avocat')
    etat = ('<p><strong>Style validé</strong> (%s, le %s) : %s.</p>' % (e(r.get('par', '')), e(str(r.get('le', ''))[:10]), e(resume(s)))
            if s and r.get('valide') else '<p class="ax-muted">Aucun style validé : les actes gardent la mise en forme par défaut.</p>')
    formulaire = ''
    if peut and s and not r.get('valide'):
        champs = ''.join('<label class="rev88-champ"><span>%s</span><input name="%s" value="%s"></label>' % (e(lib), cle, e(str(s.get(cle)), quote=True))
                         for cle, lib in (('police', 'Police'), ('taille_pt', 'Taille (pt)'), ('interligne', 'Interligne'), ('avant_pt', 'Espace avant (pt)'),
                                          ('apres_pt', 'Espace après (pt)'), ('retrait_cm', 'Retrait 1re ligne (cm)'), ('marge_haut_cm', 'Marge haut (cm)'),
                                          ('marge_droite_cm', 'Marge droite (cm)'), ('marge_bas_cm', 'Marge bas (cm)'), ('marge_gauche_cm', 'Marge gauche (cm)')))
        champs += '<label class="rev88-champ"><span>Alignement</span><select name="alignement">%s</select></label>' % ''.join(
            '<option value="%s"%s>%s</option>' % (k, ' selected' if k == s.get('alignement') else '', e(v)) for k, v in ALIGNEMENTS.items() if k not in ('start', 'end'))
        for cle, lib in (('entete', 'Reprendre l’en-tête du document'), ('pied', 'Reprendre le pied de page du document')):
            if s.get(cle):
                champs += '<label class="rev88-coche"><input type="checkbox" name="garder_%s" checked> %s</label>' % (cle, e(lib))
        raisons = ''.join('<li>%s</li>' % e(x) for x in s.get('raisons') or [])
        formulaire = ('<h3>Style tiré de « %s » — à vérifier</h3>%s<form class="m5-form" data-api="%svalider" data-reload>%s'
                      '<input type="hidden" name="version" value="%s"><button class="ax-btn" type="submit">Valider ce style</button>'
                      '<p role="status" class="m5-status"></p></form>') % (e(r.get('source', '')), '<ul>%s</ul>' % raisons if raisons else '', PREFIXE,
                                                                       champs, e(str(r.get('revision', 0)), quote=True))
    depot = ''
    if peut:
        depot = ('<p><label>Document de référence (.docx, sans macro) <input type="file" accept=".docx" data-st128-fichier></label> '
                 '<button type="button" class="ax-btn ghost" data-st128="extraire">Tirer le style de ce document</button> '
                 '%s<span role="status" data-st128-statut></span></p>'
                 '<script defer src="%s/static/v56128-style.js"></script>'
                 ) % ('<button type="button" class="ax-btn ghost" data-st128="retirer">Retirer le style</button> ' if r.get('valide') else '',
                      e(prefix, quote=True))
    pap = papier(desk)                                   # 5.6.129 (lot A2, A2-2) : logo et signature retenus (Configuration intelligente)
    accord = {'logo': ('logo', 'retenu', 'non retenu'), 'signature': ('signature', 'retenue', 'non retenue')}
    etat += '<p class="ax-muted" data-st129-papier>Papier du cabinet (Configuration intelligente) : %s.</p>' % ' ; '.join(
        '%s %s' % (accord[g][0], ('%s (%s, le %s)' % (accord[g][1], e(pap[g]['par']), e(str(pap[g]['le'])[:10]))) if pap[g] else accord[g][2])
        for g in GENRES_PAPIER)
    return ('<section class="ax-card" id="style56128"><h2>Mise en forme du cabinet</h2><p class="ax-muted">Police, taille, interligne, marges, retraits, '
            'en-tête et pied tirés d’un document de référence que vous choisissez (seule la mise en forme est lue, jamais le texte), montrés '
            'avant d’être appliqués aux actes produits.</p>%s%s%s</section>') % (etat, formulaire, depot)


def statiques():
    return {'/static/v56128-style.js': 'text/javascript'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    return method == 'POST' and reste in ('extraire', 'valider', 'retirer') and role in ('administrateur', 'avocat')


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


MESSAGES = {'modele_word_actif_refuse': 'Document à macros refusé : choisissez un .docx sans macro.',
            'modele_word_docx_invalide': 'Ce fichier n’est pas un document Word (.docx) lisible.', 'taille_modele_word_invalide': 'Document vide ou trop volumineux (8 Mo au plus).',
            'style_absent': 'Tirez d’abord le style d’un document de référence.', 'version_perimee': 'Le style a changé entre-temps : rechargez la page.',
            'style_valeur_invalide': 'Une valeur est hors des bornes usuelles : vérifiez la saisie.', 'style_police_requise': 'Indiquez une police.',
            'role_insuffisant': 'Réservé à l’avocat ou à l’administrateur.',
            'papier_genre_inconnu': 'Image du papier inconnue : rechargez la page.',
            'papier_image_refusee': 'Seules les images PNG ou JPEG sont reprises pour le papier du cabinet.',
            'papier_image_trop_lourde': 'Image trop lourde pour le papier du cabinet (1 Mo au plus).'}


def api(env, desk, auth, prefix, name, args, method):
    from urllib.parse import unquote
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant')
        if reste == 'extraire':
            from .reversibilite5688 import _garde
            _garde(env, auth)
            longueur = int(env.get('CONTENT_LENGTH') or 0)
            if not 0 < longueur <= 8_000_000:
                raise Stop('taille_modele_word_invalide')
            return _json(proposer(desk, env['wsgi.input'].read(longueur), unquote(env.get('HTTP_X_NOM_FICHIER', '')), acteur[0]))
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'valider':
            return _json(valider(desk, d, d.get('version'), acteur[0]))
        return _json(retirer(desk, acteur[0]))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': MESSAGES.get(code, 'Action impossible (%s).' % code)},
                     {'role_insuffisant': '403 Forbidden', 'version_perimee': '409 Conflict'}.get(code, '422 Unprocessable Entity'))

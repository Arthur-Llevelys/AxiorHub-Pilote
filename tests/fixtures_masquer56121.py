"""5.6.121 (lots PS et MP) : corpus fictif de pièces (Word, Excel, PDF texte, PDF numérisé, image) fabriquées à la volée, sans dépendance.

Noms fictifs seulement (DURAND, MARTIN, KERVILAC, ZORVAL, DOS-001, example.test). Les identifiants (IBAN, NIR) sont calculés à l'exécution
avec leur clé, jamais écrits en dur.
"""
import io
import zipfile
import zlib

NS_W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'


def iban_fictif():
    """IBAN français de forme valide (clé modulo 97 calculée), banque et compte fictifs."""
    bban = '3000' + '6000' + '01' + '12345678901' + '89'
    chiffres = ''.join(str(int(c, 36)) for c in bban + 'FR00')
    cle = 98 - int(chiffres) % 97
    brut = 'FR%02d%s' % (cle, bban)
    return ' '.join(brut[i:i + 4] for i in range(0, len(brut), 4))


def _paragraphe(*runs, style=''):
    corps = ''.join('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ('<w:rPr><w:b/></w:rPr>' if gras else '', texte) for texte, gras in runs)
    return '<w:p>%s%s</w:p>' % ('<w:pPr><w:pStyle w:val="%s"/></w:pPr>' % style if style else '', corps)


def docx_fictif(paragraphes=None, entete='Cabinet KERVILAC — dossier DOS-001', auteur='Paul DURAND'):
    """Word minimal : paragraphes (liste de listes de (texte, gras)) ; « DURAND » coupé en deux morceaux de mise en forme différente."""
    paragraphes = paragraphes or [
        [('Conclusions pour Monsieur Paul ', False), ('DUR', True), ('AND', False), (', demeurant 12 rue des Lilas.', False)],
        [('La société ZORVAL SAS est représentée par Maître MARTIN.', False)],
        [('Courriel : paul.durand@example.test ; IBAN : %s.' % iban_fictif(), False)],
        [('Le tribunal judiciaire de Valbrune statuera.', False)],
    ]
    corps = ''.join(_paragraphe(*p) for p in paragraphes)
    document = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="%s" xmlns:r="http://schemas.openxmlformats.org/'
                'officeDocument/2006/relationships"><w:body>%s<w:sectPr><w:headerReference w:type="default" r:id="rId9"/></w:sectPr></w:body></w:document>'
                % (NS_W, corps))
    header = '<?xml version="1.0" encoding="UTF-8"?>\n<w:hdr xmlns:w="%s">%s</w:hdr>' % (NS_W, _paragraphe((entete, False)))
    core = ('<?xml version="1.0" encoding="UTF-8"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:title>Conclusions DURAND</dc:title><dc:creator>%s</dc:creator>'
            '<cp:lastModifiedBy>%s</cp:lastModifiedBy></cp:coreProperties>' % (auteur, auteur))
    types = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '</Relationships>')
    doc_rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId9" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
                '<Relationship Id="rId10" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                'Target="mailto:paul.durand@example.test" TargetMode="External"/></Relationships>')
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', rels)
        z.writestr('word/document.xml', document)
        z.writestr('word/header1.xml', header)
        z.writestr('word/_rels/document.xml.rels', doc_rels)
        z.writestr('docProps/core.xml', core)
    return tampon.getvalue()


def texte_docx(octets):
    """Texte des paragraphes du corps (morceaux réunis), pour comparer original et remise des noms."""
    import re
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        xml = z.read('word/document.xml').decode('utf-8')
    out = []
    for p in re.findall(r'<w:p>.*?</w:p>', xml, re.S):
        out.append(''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p)))
    return out


def formats_docx(octets):
    """Suite des propriétés de morceau (gras ou non) : la mise en forme doit rester la même."""
    import re
    with zipfile.ZipFile(io.BytesIO(octets)) as z:
        xml = z.read('word/document.xml').decode('utf-8')
    return re.findall(r'<w:r>(<w:rPr>.*?</w:rPr>)?<w:t', xml)


def xlsx_fictif():
    """Excel minimal : chaînes partagées (noms, courriel), une chaîne en ligne, un nombre."""
    shared = ('<?xml version="1.0" encoding="UTF-8"?>\n<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="4" uniqueCount="4">'
              '<si><t>Créancier</t></si><si><t>Paul DURAND</t></si><si><r><t>ZORVAL </t></r><r><rPr><b/></rPr><t>SAS</t></r></si>'
              '<si><t>contact@example.test</t></si></sst>')
    sheet = ('<?xml version="1.0" encoding="UTF-8"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
             '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1"><v>1200</v></c></row>'
             '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="B2" t="s"><v>3</v></c></row>'
             '<row r="3"><c r="A3" t="s"><v>2</v></c><c r="B3" t="inlineStr"><is><t>Maître MARTIN</t></is></c></row></sheetData></worksheet>')
    workbook = ('<?xml version="1.0" encoding="UTF-8"?>\n<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Créances" sheetId="1" r:id="rId1"/></sheets></workbook>')
    types = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
             '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
             '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
             '<Override PartName="/xl/sharedStrings.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sharedStrings+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
    wb_rels = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
               '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
               '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/sharedStrings" Target="sharedStrings.xml"/></Relationships>')
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', types)
        z.writestr('_rels/.rels', rels)
        z.writestr('xl/workbook.xml', workbook)
        z.writestr('xl/_rels/workbook.xml.rels', wb_rels)
        z.writestr('xl/worksheets/sheet1.xml', sheet)
        z.writestr('xl/sharedStrings.xml', shared)
    return tampon.getvalue()


def _pdf(objets):
    out, positions = bytearray(b'%PDF-1.4\n'), []
    for n, obj in enumerate(objets, 1):
        positions.append(len(out))
        out += b'%d 0 obj\n' % n + obj + b'\nendobj\n'
    xref = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objets) + 1)
    for p in positions:
        out += b'%010d 00000 n \n' % p
    out += b'trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objets) + 1, len(objets), xref)
    return bytes(out)


def _chaine(t):
    return t.encode('cp1252').replace(b'\\', b'\\\\').replace(b'(', b'\\(').replace(b')', b'\\)')


def pdf_texte_fictif(lignes=None, par_caractere=False, annotation=True):
    """PDF texte d'une page (Helvetica) : une ligne par affichage, ou un affichage par caractère (producteurs qui découpent tout)."""
    lignes = lignes or ['Assignation pour Monsieur Paul DURAND', 'contre la société ZORVAL SAS', 'Courriel : paul.durand@example.test',
                        'Tribunal judiciaire de Valbrune']
    ops = [b'BT /F1 14 Tf 60 760 Td 20 TL']
    for ligne in lignes:
        if par_caractere:
            ops.append(b' '.join(b'(' + _chaine(c) + b') Tj' for c in ligne) + b' T*')
        else:
            ops.append(b'(' + _chaine(ligne) + b') Tj T*')
    ops.append(b'ET')
    contenu = b'\n'.join(ops)
    annots = b' /Annots [6 0 R]' if annotation else b''
    objets = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R' + annots + b' >>',
              b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>',
              b'<< /Length %d >>\nstream\n' % len(contenu) + contenu + b'\nendstream',
              b'<< /Type /Annot /Subtype /Text /Rect [10 10 30 30] /Contents (Note sur Paul DURAND) >>',
              b'<< /Author (Paul DURAND) /Title (Assignation DURAND) >>']
    return _pdf(objets)


def pdf_image_fictif(largeur, hauteur, canaux, pixels):
    """PDF « numérisé » : une page faite d'une seule image FlateDecode (aucun texte)."""
    donnees = zlib.compress(bytes(pixels), 6)
    l_pt, h_pt = 595.0, 595.0 * hauteur / largeur
    contenu = b'q %.2f 0 0 %.2f 0 0 cm /Im0 Do Q' % (l_pt, h_pt)
    objets = [b'<< /Type /Catalog /Pages 2 0 R >>', b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
              b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>' % (l_pt, h_pt),
              b'<< /Type /XObject /Subtype /Image /Width %d /Height %d /ColorSpace /%s /BitsPerComponent 8 /Filter /FlateDecode /Length %d >>\nstream\n'
              % (largeur, hauteur, b'DeviceGray' if canaux == 1 else b'DeviceRGB', len(donnees)) + donnees + b'\nendstream',
              b'<< /Length %d >>\nstream\n' % len(contenu) + contenu + b'\nendstream', b'<< /Producer (essai) >>']
    return _pdf(objets)


def png_texte(lignes=('Monsieur Paul DURAND', 'ZORVAL SAS', 'Tribunal de Valbrune')):
    """PNG d'un texte noir sur blanc lisible par l'OCR : Pillow s'il est présent (poste de développement), sinon rendu d'un PDF texte par
    Poppler ; None si aucun des deux (le test est alors sauté)."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        Image = None
    if Image is not None:
        police = None
        for nom in ('DejaVuSans.ttf', 'arial.ttf', 'Arial.ttf', 'LiberationSans-Regular.ttf'):
            try:
                police = ImageFont.truetype(nom, 44)
                break
            except OSError:
                continue
        if police is None:
            police = ImageFont.load_default()
        image = Image.new('L', (1400, 120 + 90 * len(lignes)), 255)
        dessin = ImageDraw.Draw(image)
        for i, ligne in enumerate(lignes):
            dessin.text((60, 60 + 90 * i), ligne, fill=0, font=police)
        tampon = io.BytesIO()
        image.save(tampon, 'PNG')
        return tampon.getvalue()
    from agent import vision56106 as V
    if not V._outil('pdftoppm'):
        return None
    w, h, c, px = V.pnm(V._rendu_outil(pdf_texte_fictif(list(lignes), annotation=False), 1, 1800, True))
    return V.png(w, h, c, px)

"""5.6.118 (lot P) : Pandoc SIMULÉ pour les tests et le banc (aucun Pandoc réel requis, aucun réseau).

Lancé comme Pandoc par ``pandoc56118.lancer`` quand ``pandoc56118.COMMANDE_ESSAI = [sys.executable, '-I', ce_fichier]`` : mêmes options
(``--sandbox``, ``--data-dir``, ``--resource-path``, ``-f``, ``-t``, ``-o``, ``--standalone``), conversion du TEXTE seulement (paragraphes)
entre docx, odt, markdown, html, rtf et plain. Refuse toute option qu'AxiorHub ne doit jamais passer (filtres, Lua, extraction de médias).
"""
from html import escape, unescape
import io
import re
import sys
import zipfile

INTERDITES = ('--filter', '-F', '--lua-filter', '-L', '--extract-media', '--defaults', '-d')


def paragraphes(raw, fmt):
    fmt = fmt.split('-')[0].split('+')[0]
    if fmt == 'docx':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read('word/document.xml').decode('utf-8')
        return [unescape(''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', p))) for p in re.findall(r'<w:p[ >].*?</w:p>', xml, re.S)]
    if fmt == 'odt':
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            xml = z.read('content.xml').decode('utf-8')
        return [unescape(re.sub(r'<[^>]+>', '', p)) for p in re.findall(r'<text:[ph][ >].*?</text:[ph]>', xml, re.S)]
    texte = raw.decode('utf-8', errors='replace')
    if fmt == 'html':
        texte = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', '', texte)
        return [unescape(re.sub(r'<[^>]+>', '', p)).strip() for p in re.findall(r'(?is)<(?:p|h[1-6]|li)[^>]*>(.*?)</(?:p|h[1-6]|li)>', texte)]
    if fmt == 'rtf':
        texte = re.sub(r'\\u(-?\d+)\??', lambda m: chr(int(m.group(1)) % 65536), texte)
        texte = re.sub(r'\\par\b ?', '\n\n', texte)
        texte = re.sub(r'\\[a-zA-Z]+-?\d* ?', '', texte)
        texte = re.sub(r'[{}]', '', texte)
    if fmt == 'markdown':
        texte = re.sub(r'(?m)^#+\s*', '', texte)
        texte = re.sub(r'\\(.)', r'\1', texte)
        texte = texte.replace('*', '')
    return [re.sub(r'\s+', ' ', b).strip() for b in re.split(r'\n\s*\n', texte) if b.strip()]


def docx(paras):
    w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    corps = ''.join('<w:p><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % escape(p) for p in paras)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w', zipfile.ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml', '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="xml" ContentType="application/xml"/>'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>')
        z.writestr('_rels/.rels', '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" '
                   'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr('word/document.xml', '<?xml version="1.0" encoding="UTF-8"?><w:document xmlns:w="%s"><w:body>%s</w:body></w:document>' % (w, corps))
    return tampon.getvalue()


def odt(paras):
    corps = ''.join('<text:p>%s</text:p>' % escape(p) for p in paras)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, 'w') as z:
        z.writestr(zipfile.ZipInfo('mimetype'), 'application/vnd.oasis.opendocument.text')
        z.writestr('META-INF/manifest.xml', '<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="urn:oasis:names:tc:opendocument:xmlns:manifest:1.0">'
                   '<manifest:file-entry manifest:full-path="/" manifest:media-type="application/vnd.oasis.opendocument.text"/>'
                   '<manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
        z.writestr('content.xml', '<?xml version="1.0" encoding="UTF-8"?><office:document-content xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" '
                   'xmlns:text="urn:oasis:names:tc:opendocument:xmlns:text:1.0" office:version="1.3"><office:body><office:text>%s</office:text></office:body>'
                   '</office:document-content>' % corps)
    return tampon.getvalue()


def ecrire(paras, fmt):
    if fmt == 'docx':
        return docx(paras)
    if fmt == 'odt':
        return odt(paras)
    if fmt == 'html':
        return ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>document</title></head><body>%s</body></html>' %
                ''.join('<p>%s</p>' % escape(p) for p in paras)).encode('utf-8')
    if fmt == 'rtf':
        def rtf(p):
            return ''.join(c if ord(c) < 128 and c not in '\\{}' else '\\u%d?' % (ord(c) if ord(c) < 32768 else ord(c) - 65536) for c in p)
        return ('{\\rtf1\\ansi\\deff0 ' + ''.join('{\\pard %s\\par}\n' % rtf(p) for p in paras) + '}').encode('ascii')
    return '\n\n'.join(paras).encode('utf-8')


def main(argv):
    if any(a in INTERDITES or a.split('=')[0] in INTERDITES for a in argv):
        sys.stderr.write('option interdite\n')
        return 9
    if '--sandbox' not in argv:
        sys.stderr.write('--sandbox absent\n')
        return 8
    a = list(argv)
    lire = lambda nom: a[a.index(nom) + 1]
    entree, sortie, cible = lire('-f'), lire('-t'), lire('-o')
    source = a[-1]
    with open(source, 'rb') as f:
        paras = [p for p in paragraphes(f.read(), entree) if p]
    with open(cible, 'wb') as f:
        f.write(ecrire(paras, sortie))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))

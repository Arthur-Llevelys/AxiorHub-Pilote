"""Bounded local extraction. Child commands are fixed and never supplied by AI."""
from email import policy
from email.parser import BytesParser
import io
import csv
import os
from pathlib import Path
import re
try:
    import resource
except ImportError:   # Windows : pas de limites de ressources par processus
    resource = None
import subprocess
import sys
import tempfile
import time
import zipfile

from .common import Stop, xml_bytes
from . import portable
from .mailbox import body_text

SUPPORTED = {'.pdf', '.docx', '.odt', '.xlsx', '.txt', '.md', '.csv', '.eml', '.png', '.jpg', '.jpeg', '.tif', '.tiff'}

# 5.6.109 (lot Q, G22) : options locales d'extraction et de détection, NON imposées et désactivées. Aucune n'est livrée ni téléchargée : une
# option ne devient « disponible » que si le cabinet l'a installée lui-même sur le poste (module importable localement), l'a qualifiée par
# ``scripts/mesure-qualite56109.py`` ET l'a activée (``documents.options56109``). Sinon l'extracteur natif ci-dessous reste seul employé,
# sans erreur ni repli externe. Le contrat reste le même (pages, originaux conservés) ; la signature entre dans la clé du cache de qualité.
EXTRACTEUR_VERSION = 'natif-5.6.132'
OPTIONS56109 = {
    'iscc_tika': {'libelle': 'Extraction iscc-tika (formats mal lus)', 'nature': 'extraction', 'module': 'iscc_tika'},
    'paddleocr': {'libelle': 'OCR PaddleOCR (scans et tableaux, processeur)', 'nature': 'ocr', 'module': 'paddleocr'},
    'gliner': {'libelle': 'Détecteur local GLiNER (zones sensibles)', 'nature': 'detection', 'module': 'gliner'},
    'privacy_filter': {'libelle': 'Détecteur local privacy-filter (comparaison)', 'nature': 'detection', 'module': 'privacy_filter'},
}


def options_locales(cfg):
    """État de chaque option : ``desactivee`` (défaut), ``non_installee`` (demandée mais absente du poste : rien n'est téléchargé),
    ``a_qualifier`` (installée, activée, sans mesure enregistrée) ou ``adaptateur_non_livre``. Aucune importation du module ici."""
    import importlib.util
    demandees = (cfg or {}).get('options56109') or {}
    out = {}
    for oid, spec in OPTIONS56109.items():
        choix = demandees.get(oid) if isinstance(demandees, dict) else None
        if not isinstance(choix, dict) or choix.get('active') is not True:
            out[oid] = 'desactivee'
            continue
        try:
            present = importlib.util.find_spec(spec['module']) is not None
        except (ImportError, ValueError):
            present = False
        # aucun adaptateur n'est livré dans cette version : même installée et qualifiée, l'option n'est pas employée (jamais « active »)
        out[oid] = 'non_installee' if not present else ('adaptateur_non_livre' if choix.get('qualifiee') is True else 'a_qualifier')
    return out


def signature_extraction(cfg):
    """Version de l'extracteur et des options effectivement actives (clé du cache de qualité) ; OCR natif compris."""
    actives = sorted(o for o, etat in options_locales(cfg).items() if etat == 'active')
    return '%s|ocr=%s|%s' % (EXTRACTEUR_VERSION, 'oui' if (cfg or {}).get('ocr', True) else 'non', ','.join(actives) or 'aucune_option')


def _pdf_pages(raw, cfg):
    """Extract every PDF page independently so citations cannot drift."""
    started=time.monotonic()
    if _poppler_missing():   # 5.6.25 : Windows sans Poppler
        texts=_pypdf_texts(raw);maximum=int(cfg.get('max_pdf_pages_long',cfg.get('max_pdf_pages',60)))
        if len(texts)>maximum:raise Stop('pdf_trop_long_ou_protege')
        pages=[]
        for number,page in enumerate(texts,1):
            page=page.strip()
            if len(page)<30:raise Stop('pdf_scan_ocr_necessaire_installer_poppler_et_tesseract')
            pages.append({'page':number,'label':'p. '+str(number),'text':page,'extraction':'text','citation_kind':'page'})
        return _scrub_pages(raw, pages)
    with tempfile.TemporaryDirectory(prefix='axiorhub-pages-') as td:
        source=Path(td)/'input.pdf';source.write_bytes(raw)
        info=command([_tool('pdfinfo'),str(source)])
        match=re.search(r'^Pages:\s+(\d+)',info,re.M)
        maximum=int(cfg.get('max_pdf_pages_long',cfg.get('max_pdf_pages',60)))
        if not match or int(match[1])>maximum:raise Stop('pdf_trop_long_ou_protege')
        count=int(match[1]);pages=[];echecs=[]
        for number in range(1,count+1):
            if time.monotonic()-started>cfg.get('max_extraction_seconds_long',600):
                raise Stop('temps_extraction_depasse')
            page=command([_tool('pdftotext'),'-f',str(number),'-l',str(number),
                          '-layout','-enc','UTF-8',str(source),'-']).replace('\x00','').strip()
            method='text'
            if len(page)<30:
                if not cfg.get('ocr',True):raise Stop('pdf_scan_ocr_necessaire')
                lue,motif=lire_page_scannee(source,number,td);method='ocr'
                if motif and page:lue,motif,method=page,'','text'   # « Pièce n° 4 » seul sur sa page : ce texte suffit
                page=lue
                if motif:echecs.append(motif);method='illisible' if motif!='page_blanche' else 'blanche'
            if not page:raise Stop('page_pdf_sans_texte_exploitable')
            pages.append({'page':number,'label':'p. '+str(number),'text':page,
                          'extraction':method,'citation_kind':'page'})
        if len(echecs)==count:raise Stop(next((m for m in echecs if m!='page_blanche'),'page_pdf_sans_texte_exploitable'))
        return _scrub_pages(raw, pages)


def _scrub_pages(raw, pages):
    """5.6.77 : texte caché des PDF retiré et signalé (pdfmasque5677), page par page."""
    from .pdfmasque5677 import scrub
    for item, text in zip(pages, scrub(raw, [p['text'] for p in pages])):
        item['text'] = text
    return pages


def extract_pages(raw, name, cfg):
    """Return complete page-aware text for long-document workflows.

    DOCX page numbers are obtained from a local LibreOffice PDF rendering.  If
    rendering is unavailable, the function returns one explicitly labelled
    logical section rather than inventing Word page numbers.
    """
    if len(raw)>cfg.get('max_file_bytes_long',20_000_000):raise Stop('piece_trop_volumineuse')
    ext=Path(name).suffix.lower()
    if ext=='.pdf':return _pdf_pages(raw,cfg)
    if ext=='.docx':
        with tempfile.TemporaryDirectory(prefix='axiorhub-docx-pages-',ignore_cleanup_errors=portable.WINDOWS) as td:   # LibreOffice peut garder son profil ouvert un instant sous Windows
            source=Path(td)/'source.docx';source.write_bytes(raw)
            rendered=Path(td)/'source.pdf'
            for _attempt in (1,2):   # 5.6.30 : profil neuf sous Windows = premier lancement sans conversion
                try:
                    p=portable.run_tool([_tool('libreoffice'),'-env:UserInstallation='+Path(td,'profil').as_uri(),'--headless','--convert-to','pdf',
                        '--outdir',td,str(source)],int(cfg.get('max_extraction_seconds_long',600)),limits,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                        env=portable.tool_env(HOME=td))
                except (FileNotFoundError,OSError,subprocess.TimeoutExpired):p=None
                if p is None or p.returncode or rendered.is_file():break
            if p is not None and p.returncode==0 and rendered.is_file():
                return _pdf_pages(portable.read_output(rendered),cfg)
        text=extract(raw,name,{**cfg,'max_document_chars':cfg.get('max_document_chars_long',2_000_000)})
        return [{'page':1,'label':'section logique 1','text':text,
                 'extraction':'docx_xml','citation_kind':'logical_section'}]
    text=extract(raw,name,{**cfg,'max_document_chars':cfg.get('max_document_chars_long',2_000_000)})
    return [{'page':1,'label':'section logique 1','text':text,
             'extraction':'native','citation_kind':'logical_section'}]


def _tool(name):
    """5.6.25 : chemin fixe sous Linux (jamais pris dans le PATH), dossiers d'installation habituels sous Windows."""
    if not portable.WINDOWS:
        return '/usr/bin/' + name
    from .outils_ocr56106 import chemin   # 5.6.106 (lot W) : outils embarqués dans l'application Windows d'abord
    return chemin(name) or name


def _pypdf_texts(raw):
    """5.6.25 : repli Windows sans Poppler — texte natif page par page (pypdf). Un scan reste à lire par OCR."""
    try:
        from pypdf import PdfReader
    except ImportError:
        try:   # 5.6.102 : copie embarquée (5.6.78) quand pypdf n'est pas installé (poste sans Poppler, conteneur)
            from ._vendor.pypdf import PdfReader
        except ImportError:
            raise Stop('extracteur_pdf_absent_installer_poppler') from None
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            raise Stop('pdf_trop_long_ou_protege')
        return [(page.extract_text() or '').replace('\x00', '') for page in reader.pages]
    except Stop:
        raise
    except Exception:
        raise Stop('pdf_illisible') from None


def _poppler_missing():
    # Git pour Windows fournit un pdftotext isolé : Poppler n'est retenu que complet (pdfinfo et pdftotext)
    from .outils_ocr56106 import chemin   # 5.6.106 (lot W) : Poppler embarqué dans l'application Windows
    return portable.WINDOWS and not (chemin('pdfinfo') and chemin('pdftotext'))


def limits():
    if resource is None:
        return
    for nom, valeur in (('RLIMIT_CPU', 90), ('RLIMIT_AS', 1800 * 1024**2), ('RLIMIT_FSIZE', 70 * 1024**2), ('RLIMIT_NOFILE', 96)):
        try:
            resource.setrlimit(getattr(resource, nom), (valeur, valeur))
        except (ValueError, OSError):
            # 5.6.117 (lot M) : macOS refuse certaines limites (RLIMIT_AS) ; sous Linux, une erreur reste une erreur
            if sys.platform != 'darwin':
                raise


def command(args, timeout=90):
    try:
        p = portable.run_tool(args, timeout, limits, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env=portable.tool_env(OMP_THREAD_LIMIT=1))
        if p.returncode: raise Stop('extraction_locale_echouee')
        if len(p.stdout) > 4_000_000: raise Stop('texte_extrait_trop_long')
        return p.stdout.decode('utf-8', 'replace')
    except (FileNotFoundError, OSError, subprocess.TimeoutExpired):
        raise Stop('extracteur_absent_ou_delai_depasse') from None


def _docx_masked(root):
    """5.6.59 : éléments de texte d'un Word rendus invisibles (texte masqué, taille d'au plus 2 points) → {id(élément): texte}."""
    out = {}
    for run in root.iter():
        if run.tag.rsplit('}', 1)[-1] != 'r':
            continue
        props = next((c for c in run if c.tag.rsplit('}', 1)[-1] == 'rPr'), None)
        if props is None:
            continue
        hidden = False
        for c in props:
            name = c.tag.rsplit('}', 1)[-1]
            val = next((v for k, v in c.attrib.items() if k.rsplit('}', 1)[-1] == 'val'), None)
            if name in ('vanish', 'specVanish') and str(val).lower() not in ('0', 'false', 'off'):
                hidden = True
            elif name == 'sz' and str(val or '').isdigit() and int(val) <= 4:
                hidden = True
        if hidden:
            for t in run.iter():
                if t.tag.rsplit('}', 1)[-1] == 't':
                    out[id(t)] = t.text or ''
    return out


def ocr_mesure(path):
    """(texte, confiance moyenne de 0 à 100) : ``ocr`` refuse sous 70, la relecture demandée par l'avocat (``pages133``) montre la mesure."""
    from .outils_ocr56106 import langues   # 5.6.106 (lot W) : langues choisies par le cabinet (fra+eng par défaut), installées seulement
    tsv = command([_tool('tesseract'),str(path),'stdout','-l',langues(),'tsv'])
    words = [r for r in csv.DictReader(io.StringIO(tsv),delimiter='\t')
             if r.get('text','').strip() and float(r.get('conf','-1')) >= 0]
    if not words: raise Stop('ocr_sans_texte_reconnu')
    confidence = sum(float(r['conf'])*len(r['text']) for r in words)/sum(len(r['text']) for r in words)
    lines = {}
    for r in words:
        key = tuple(r[k] for k in ('page_num','block_num','par_num','line_num'))
        lines.setdefault(key,[]).append(r['text'])
    return '\n'.join(' '.join(w) for w in lines.values()), confidence


def ocr(path):
    texte, confidence = ocr_mesure(path)
    if confidence < 70: raise Stop('ocr_qualite_insuffisante')
    return '[Texte OCR local : vérifier les noms, montants et dates sur l’original]\n'+texte


# 5.6.132 (lot IX) : mentions courtes (moins de 30 caractères) : ``etatdoc56117`` compte ces pages comme « sans texte lu » et le dit
PAGE_BLANCHE, PAGE_ILLISIBLE = '[Page blanche]', '[Page non lue]'


def _blanche(source, numero, dossier):
    """Page sans encre visible : rendue en petit et en gris ; moins d'un point sombre sur deux mille."""
    base = str(Path(dossier) / ('gris-' + str(numero)))
    command([_tool('pdftoppm'), '-f', str(numero), '-l', str(numero), '-scale-to', '600', '-singlefile', '-gray', str(source), base])
    image = Path(base + '.pgm').read_bytes()
    entete = re.match(rb'P5\s+(\d+)\s+(\d+)\s+(\d+)\s', image)
    points = image[entete.end():] if entete else b''
    return bool(points) and sum(1 for x in points if x < 160) * 2000 < len(points)


def lire_page_scannee(source, numero, dossier):
    """5.6.132 (lot IX) : texte d'une page scannée. Une page mal reconnue est relue une fois, plus grande et en gris. Si elle reste illisible, elle est
    signalée à sa place : les autres pages du document ne sont pas perdues, et rien n'est deviné. Rend (texte, motif d'échec ou '')."""
    motif = ''
    for taille, options in (('1800', ()), ('3000', ('-gray',))):
        base = str(Path(dossier) / ('page-%d-%s' % (numero, taille)))
        try:
            command([_tool('pdftoppm'), '-f', str(numero), '-l', str(numero), '-scale-to', taille, '-singlefile', *options, '-png', str(source), base])
            return ocr(base + '.png').strip(), ''
        except Stop as ex:
            motif = str(ex)
            if motif not in ('ocr_sans_texte_reconnu', 'ocr_qualite_insuffisante'):
                raise      # outil absent ou en panne : ce n'est pas la page qui est en cause
        finally:
            Path(base + '.png').unlink(missing_ok=True)
        if motif == 'ocr_sans_texte_reconnu':
            try:
                if _blanche(source, numero, dossier):
                    return PAGE_BLANCHE, 'page_blanche'
            except (Stop, OSError):
                pass
    return PAGE_ILLISIBLE, motif


def extract(raw, name, cfg):
    """Texte d'une pièce. 5.6.121 (lot PS, PS1) : chaque extraction, réussie ou non, est inscrite pour le fil courant (``pieces56121``) :
    le relevé « ce qui part » liste ainsi les pièces d'une demande externe et leur traitement (aucun contenu écrit)."""
    from .pieces56121 import noter_extraction
    try:
        text = _extraire(raw, name, cfg)
    except Stop as ex:
        noter_extraction(name, raw, code=str(ex))
        raise
    try:   # 5.6.128 (P11) : tableaux d'un PDF lus par docling (facultatif, poste suffisant, activé par l'administrateur) ; sinon inchangé
        from .lecture_fine56128 import completer
        text = completer(raw, name, text, cfg)
    except Exception:   # noqa: BLE001 — la lecture actuelle n'échoue jamais à cause de la lecture fine
        pass
    noter_extraction(name, raw, text)
    return text


def _extraire(raw, name, cfg):
    from .charge5693 import compter
    compter('extraction')   # 5.6.93 : extraction de texte comptée (page « Charge du serveur »)
    started = time.monotonic()
    if len(raw) > cfg.get('max_file_bytes', 15_000_000): raise Stop('piece_trop_volumineuse')
    ext = Path(name).suffix.lower()
    if ext not in SUPPORTED: raise Stop('format_a_convertir_' + re.sub(r'[^a-z0-9]', '', ext)[:8])
    if ext in {'.txt', '.md', '.csv'}:
        try: text = raw.decode('utf-8-sig')
        except UnicodeDecodeError: text = raw.decode('cp1252', errors='replace')
    elif ext in {'.docx', '.odt', '.xlsx'}:
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > 60_000_000:
                    raise Stop('archive_decompressee_trop_grosse')
                paths = ['word/document.xml'] if ext == '.docx' else ['content.xml']
                if ext == '.xlsx':
                    paths = sorted(n for n in z.namelist() if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',n))
                    shared=[]
                    if 'xl/sharedStrings.xml' in z.namelist():
                        shared_root=xml_bytes(z.read('xl/sharedStrings.xml'))
                        shared=[''.join(node.itertext()) for node in shared_root if node.tag.rsplit('}',1)[-1]=='si']
                if ext == '.docx':
                    paths += [n for n in ('word/footnotes.xml', 'word/endnotes.xml') if n in z.namelist()]
                out, hidden_words = [], []
                for p in paths:
                    root = xml_bytes(z.read(p))
                    if ext == '.xlsx':
                        out.append('\n[Feuille '+p.rsplit('/',1)[-1]+']\n')
                        for row in root.iter():
                            if row.tag.rsplit('}',1)[-1]!='row':continue
                            values=[]
                            for cell in row:
                                if cell.tag.rsplit('}',1)[-1]!='c':continue
                                raw_value=next((n.text or '' for n in cell.iter() if n.tag.rsplit('}',1)[-1] in ('v','t')),'')
                                if cell.attrib.get('t')=='s' and raw_value.isdigit() and int(raw_value)<len(shared):raw_value=shared[int(raw_value)]
                                values.append(raw_value)
                            if any(values):out.append('\t'.join(values)+'\n')
                        continue
                    masked = _docx_masked(root) if ext == '.docx' else {}   # 5.6.59 : texte masqué (bouclier5659)
                    hidden_words.extend(masked.values())
                    for node in root.iter():
                        tag = node.tag.rsplit('}', 1)[-1]
                        if ext == '.docx' and tag == 't' and id(node) in masked:
                            continue
                        if ext == '.docx' and tag in ('t', 'tab', 'br', 'p'):
                            out.append((node.text or '') if tag == 't' else '\n')
                        elif ext == '.odt' and tag in ('p', 'h'):
                            out.append(''.join(node.itertext()) + '\n')
                text = ''.join(out)
                if hidden_words:
                    from .bouclier5659 import hidden_marker
                    text += hidden_marker(''.join(hidden_words), 'du document Word')
        except (zipfile.BadZipFile, KeyError, RuntimeError):
            raise Stop('document_office_non_lisible') from None
    elif ext == '.eml':
        text = body_text(BytesParser(policy=policy.default).parsebytes(raw))
    else:
        with tempfile.TemporaryDirectory(prefix='axiorhub-extract-') as td:
            source = Path(td) / ('input' + ext)
            source.write_bytes(raw)
            if ext != '.pdf':
                if not cfg.get('ocr', True): raise Stop('ocr_desactive')
                text = ocr(source)
            elif _poppler_missing():   # 5.6.25 : Windows sans Poppler — texte natif, un scan demande Poppler et Tesseract
                texts = _pypdf_texts(raw)
                if len(texts) > cfg.get('max_pdf_pages', 60): raise Stop('pdf_trop_long_ou_protege')
                if any(len(page.strip()) < 30 for page in texts) and not ''.join(texts).strip():
                    raise Stop('pdf_scan_ocr_necessaire_installer_poppler_et_tesseract')
                from .pdfmasque5677 import scrub   # 5.6.77 : texte caché des PDF
                text = '\n'.join('[Page %d]\n%s' % (i + 1, page) for i, page in enumerate(scrub(raw, texts)))
            else:
                info = command([_tool('pdfinfo'), str(source)])
                match = re.search(r'^Pages:\s+(\d+)', info, re.M)
                if not match or int(match[1]) > cfg.get('max_pdf_pages', 60):
                    raise Stop('pdf_trop_long_ou_protege')
                count = int(match[1])
                native = command([_tool('pdftotext'), '-layout', '-enc', 'UTF-8', str(source), '-'])
                pages = native.split('\f')
                out, echecs = [], []
                for i in range(count):
                    if time.monotonic()-started > cfg.get('max_extraction_seconds',120):
                        raise Stop('temps_extraction_depasse')
                    page = pages[i] if i < len(pages) else ''
                    if len(page.strip()) < 30:
                        if not cfg.get('ocr', True): raise Stop('pdf_scan_ocr_necessaire')
                        lue, motif = lire_page_scannee(source, i+1, td)
                        if motif and page.strip(): lue, motif = page, ''   # « Pièce n° 4 » seul sur sa page : ce texte suffit
                        if motif: echecs.append(motif)
                        page = lue
                    out.append(page)
                if len(echecs) == count: raise Stop(next((m for m in echecs if m != 'page_blanche'), 'document_sans_texte_exploitable'))
                from .pdfmasque5677 import scrub   # 5.6.77 : texte caché des PDF
                text = '\n'.join('[Page ' + str(i+1) + ']\n' + page for i, page in enumerate(scrub(raw, out)))
    text = text.replace('\x00', '').strip()
    if not text: raise Stop('document_sans_texte_exploitable')
    if len(text) > cfg.get('max_document_chars', 100000):
        raise Stop('document_trop_long_pour_analyse')
    return text

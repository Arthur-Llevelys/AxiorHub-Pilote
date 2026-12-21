"""5.6.128 (P7) : caviardages défaillants dans les PDF faits par d'autres (idée de l'outil x-ray, réécrite avec le pypdf embarqué, décision D2).

Un rectangle noir posé PAR-DESSUS un texte ne le supprime pas : le texte reste dans le fichier, se copie et se lit. Avant toute remise ou
tout envoi (« Vérifier avant remise », ``controle_envoi56122``), chaque page est relue par le code :
- rectangles remplis d'une couleur sombre dans le contenu de la page (opérateurs ``re`` puis remplissage, matrice courante suivie) ;
- annotations sombres (``/Square`` à fond sombre) et annotations de caviardage ``/Redact`` jamais appliquées ;
- positions des textes affichés (y compris le texte invisible de la reconnaissance des caractères d'un scan).
Un texte écrit AVANT un rectangle sombre qui le recouvre (ou sous une annotation sombre) est signalé, page par page, avec un extrait
masqué (deux lettres et la longueur : le contrôle ne rediffuse pas ce qui devait être caché). Jamais de blocage : la remise reste la
décision de l'avocat, invité à caviarder pour de vrai (Outils PDF › Caviarder, ``outils_pdf56108``). Limites dites : formulaires XObject
et images non examinés ; positions des textes approchées (largeur estimée).
"""
import io
import re

SOMBRE = 0.2            # composante maximale d'une couleur « noire » (gris, RVB ; CMJN converti)
RECOUVREMENT = 0.5      # part de la boîte d'un texte couverte par le rectangle pour le dire « sous le rectangle »
MAX_PAGES = 300
MAX_TEXTES_PAGE = 50
REMPLIR = {'f', 'F', 'f*', 'B', 'B*', 'b', 'b*'}
MONTRER = {'Tj', 'TJ', "'", '"'}


def _mult(a, b):
    """Produit de matrices PDF [a b c d e f] : a puis b."""
    return [a[0] * b[0] + a[1] * b[2], a[0] * b[1] + a[1] * b[3], a[2] * b[0] + a[3] * b[2], a[2] * b[1] + a[3] * b[3],
            a[4] * b[0] + a[5] * b[2] + b[4], a[4] * b[1] + a[5] * b[3] + b[5]]


def _point(m, x, y):
    return x * m[0] + y * m[2] + m[4], x * m[1] + y * m[3] + m[5]


def _boite(m, x0, y0, x1, y1):
    pts = [_point(m, x, y) for x, y in ((x0, y0), (x1, y0), (x0, y1), (x1, y1))]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def _nombres(ops):
    out = []
    for o in ops:
        try:
            out.append(float(o))
        except (TypeError, ValueError):
            return None
    return out


def _sombre(composantes):
    if not composantes:
        return False
    if len(composantes) == 1:
        return composantes[0] <= SOMBRE
    if len(composantes) == 3:
        return max(composantes) <= SOMBRE
    if len(composantes) == 4:
        c, m, j, k = composantes
        return max((1 - c) * (1 - k), (1 - m) * (1 - k), (1 - j) * (1 - k)) <= SOMBRE
    return False


def _texte(op):
    if isinstance(op, (list, tuple)):
        return ''.join(_texte(x) for x in op if not isinstance(x, (int, float)) and not hasattr(x, 'as_numeric'))
    try:
        return str(op)
    except Exception:   # noqa: BLE001
        return ''


def lire_page(page, reader=None):
    """(rectangles sombres [(boîte, rang)], textes [(boîte, rang, texte)]) dans l'espace de la page, dans l'ordre de dessin."""
    from ._vendor.pypdf.generic import ContentStream
    contenu = page.get_contents()
    if contenu is None:
        return [], []
    ops = ContentStream(contenu, reader).operations
    ctm, pile = [1, 0, 0, 1, 0, 0], []
    remplissage, chemin = [0.0], []
    tm = tlm = [1, 0, 0, 1, 0, 0]
    taille, interligne = 12.0, 0.0
    rects, textes = [], []
    for rang, (operandes, operateur) in enumerate(ops):
        op = operateur.decode('latin-1') if isinstance(operateur, bytes) else str(operateur)
        if op == 'q':
            pile.append((list(ctm), list(remplissage)))
        elif op == 'Q':
            if pile:
                ctm, remplissage = pile.pop()
        elif op == 'cm':
            n = _nombres(operandes)
            if n and len(n) == 6:
                ctm = _mult(n, ctm)
        elif op in ('g', 'rg', 'k', 'sc', 'scn'):
            n = _nombres(operandes)
            remplissage = n if n is not None else [1.0]
        elif op == 're':
            n = _nombres(operandes)
            if n and len(n) == 4:
                x, y, w, h = n
                chemin.append(_boite(ctm, x, y, x + w, y + h))
        elif op in REMPLIR:
            if _sombre(remplissage):
                rects.extend((b, rang) for b in chemin if (b[2] - b[0]) > 2 and (b[3] - b[1]) > 2)
            chemin = []
        elif op in ('n', 'S', 's'):
            chemin = []
        elif op == 'BT':
            tm = tlm = [1, 0, 0, 1, 0, 0]
        elif op == 'Tf':
            n = _nombres(operandes[1:2])
            if n:
                taille = n[0] or taille
        elif op == 'TL':
            n = _nombres(operandes)
            if n:
                interligne = n[0]
        elif op in ('Td', 'TD'):
            n = _nombres(operandes)
            if n and len(n) == 2:
                if op == 'TD':
                    interligne = -n[1]
                tlm = _mult([1, 0, 0, 1, n[0], n[1]], tlm)
                tm = list(tlm)
        elif op == 'Tm':
            n = _nombres(operandes)
            if n and len(n) == 6:
                tm = tlm = n
        elif op == 'T*':
            tlm = _mult([1, 0, 0, 1, 0, -interligne], tlm)
            tm = list(tlm)
        if op in MONTRER:
            if op in ("'", '"'):
                tlm = _mult([1, 0, 0, 1, 0, -interligne], tlm)
                tm = list(tlm)
            brut = _texte(operandes[-1] if operandes else '')
            visible = re.sub(r'\s+', ' ', brut).strip()
            largeur = max(len(brut), 1) * taille * 0.5
            m = _mult(tm, ctm)
            if visible:
                textes.append((_boite(m, 0, -0.2 * taille, largeur, 0.8 * taille), rang, visible))
            tm = _mult([1, 0, 0, 1, largeur, 0], tm)
    return rects, textes


def _part_couverte(t, r):
    ix = max(0.0, min(t[2], r[2]) - max(t[0], r[0]))
    iy = max(0.0, min(t[3], r[3]) - max(t[1], r[1]))
    aire = max((t[2] - t[0]) * (t[3] - t[1]), 1e-6)
    return ix * iy / aire


def _annotations(page):
    """[(boîte, non_appliquee)] des annotations sombres ou de caviardage."""
    out = []
    for a in page.get('/Annots') or []:
        try:
            a = a.get_object()
            sous = str(a.get('/Subtype') or '')
            boite = [float(v) for v in a.get('/Rect')]
            boite = (min(boite[0], boite[2]), min(boite[1], boite[3]), max(boite[0], boite[2]), max(boite[1], boite[3]))
        except Exception:   # noqa: BLE001 — annotation illisible : ignorée ici (signalée par ailleurs comme annotation)
            continue
        if sous == '/Redact':
            out.append((boite, True))
        elif sous == '/Square' and _sombre(_nombres(a.get('/IC') or []) or []):
            out.append((boite, False))
    return out


def masquer(texte):
    """Extrait masqué : deux premiers caractères, puis la longueur (le contrôle ne rediffuse pas ce qui devait être caché)."""
    t = re.sub(r'\s+', ' ', str(texte)).strip()
    return '« %s… » (%d caractères)' % (t[:2], len(t)) if len(t) > 2 else '« … »'


def analyser(raw):
    """{'pages': [{'page', 'textes': n, 'extraits': [...], 'non_appliquee': bool}], 'limites': [...], 'erreur': ''}."""
    from ._vendor.pypdf import PdfReader
    out = {'pages': [], 'limites': [], 'erreur': ''}
    try:
        reader = PdfReader(io.BytesIO(raw))
        if reader.is_encrypted:
            out['erreur'] = 'pdf_protege'
            return out
        pages = reader.pages
    except Exception:   # noqa: BLE001 — un PDF illisible n'est jamais dit sûr
        out['erreur'] = 'pdf_illisible'
        return out
    if len(pages) > MAX_PAGES:
        out['limites'].append('Seules les %d premières pages ont été contrôlées.' % MAX_PAGES)
    formes = False
    for numero, page in enumerate(pages[:MAX_PAGES], start=1):
        try:
            rects, textes = lire_page(page, reader)
            ressources = page.get('/Resources') or {}
            xo = ressources.get('/XObject') if hasattr(ressources, 'get') else None
            if xo and any(str(x.get_object().get('/Subtype')) == '/Form' for x in xo.values()):
                formes = True
        except Exception:   # noqa: BLE001
            out['limites'].append('Page %d : contenu illisible, non contrôlée.' % numero)
            continue
        annots = _annotations(page)
        sous, non_appliquee = [], False
        for boite, rang, texte in textes:
            if any(rr > rang and _part_couverte(boite, r) >= RECOUVREMENT for r, rr in rects):
                sous.append(texte)
                continue
            for r, redact in annots:
                if _part_couverte(boite, r) >= RECOUVREMENT:
                    sous.append(texte)
                    non_appliquee = non_appliquee or redact
                    break
        if sous:
            out['pages'].append({'page': numero, 'textes': len(sous), 'extraits': [masquer(t) for t in sous[:3]], 'non_appliquee': non_appliquee})
    if formes:
        out['limites'].append('Contenus en formulaire (XObject) non examinés : vérifiez à l’œil les pages concernées.')
    return out


def constats(nom, raw, constat):
    """Constats de « Vérifier avant remise » (fonction ``constat`` de ``controle_envoi56122``) : un par page, « à confirmer », jamais bloquant."""
    a = analyser(raw)
    out = []
    for p in a['pages'][:MAX_TEXTES_PAGE]:
        libelle = ('Caviardage non appliqué page %d : le texte marqué reste dans le PDF' if p['non_appliquee'] else
                   'Caviardage défaillant page %d : texte encore lisible sous un rectangle noir') % p['page']
        detail = '%d texte(s) sous la zone, par exemple %s. Caviardez pour de vrai (Outils PDF › Caviarder) avant de transmettre.' % (
            p['textes'], ', '.join(p['extraits'][:2]))
        out.append(constat('pdf_caviardage_defaillant', 'a_confirmer', libelle, detail, nom))
    return out

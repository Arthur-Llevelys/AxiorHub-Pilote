"""5.6.133 (lot DIF) : ce qui change entre deux versions d'une même pièce. Calcul local, sans IA : le même couple rend toujours le même résultat.

Le texte est comparé phrase par phrase, sans tenir compte des retours à la ligne, de la page ni de la typographie. Une phrase retrouvée ailleurs est
un déplacement, pas une suppression. Les écarts qui touchent un montant, une négation, une date, un nom, une condition, une obligation ou une
référence passent en premier : ce sont ceux qu'on ne doit pas manquer. Aucun écart n'est jugé favorable ou défavorable.

Une lecture partielle ne permet pas de dire qu'une phrase a été retirée : l'écart s'appelle alors « non relu dans la nouvelle version ».
"""
from collections import defaultdict
import difflib
import re
import unicodedata

from .common import fold

MAX_PHRASES = 6000       # par version ; au-delà, la comparaison est dite partielle
PROCHE = 0.55            # deux phrases qui se ressemblent assez pour être la même, modifiée
LECTURE = 0.90           # une différence de lecture de scan touche peu de caractères
MARQUE_PAGE = re.compile(r'\[Page (\d{1,5})\]')
ABREGE = re.compile(r'(?:\b(?:M|MM|Mme|Mlle|Me|Dr|art|al|n|p|pp|cf|ex|St|Ste|No|Nr|Abs|Mr|Mrs|vs|etc|ch|civ|com|crim|soc|S\.A|c)|\b[A-Z])\.$', re.I)
TITRE = re.compile(r'^\W*(?:(?:article|art|clause|section|chapitre|titre|artikel|art[íi]culo|cl[áa]usula|pyk[äa]l[äa]|§)\s*)?(?:n°\s*)?(?:\d+(?:[.-]\d+)*|[IVXL]+|[a-z])\s*[.):°-]*$', re.I)
IMPORTANTS = ('montant', 'negation', 'date', 'identite', 'condition', 'obligation', 'reference')
LIBELLES = {'montant': 'Montant', 'negation': 'Négation', 'date': 'Date', 'identite': 'Nom ou partie', 'condition': 'Condition',
            'obligation': 'Obligation', 'reference': 'Référence', 'texte': 'Rédaction'}
SORTES = {'modifie': 'Modifié', 'retire': 'Retiré', 'ajoute': 'Ajouté', 'deplace': 'Déplacé', 'deplace_modifie': 'Déplacé et modifié',
          'non_relu': 'Non relu dans la nouvelle version'}
NEGATION = re.compile(r"\b(?:ne|n|non|ni|sans|aucune?s?|jamais|nul(?:le)?|sauf|excepte|hormis|exclu(?:e|s|es)?|not|no|never|without|except|unless|excluding"
                      r"|nicht|kein(?:e|en|er|es)?|nie|ohne|ausser|nunca|ningun[ao]?|sin|salvo|excepto|ei|eivat|ilman|lukuun)\b")
CONDITION = re.compile(r"\b(?:si|sous reserve|a condition|a defaut|lorsque|en cas de?|au plus tard|dans un delai|avant le|apres le|if|provided|subject to|within|in the event|when"
                       r"|wenn|falls|sofern|innerhalb|vorbehaltlich|cuando|siempre que|en caso de|dentro de|jos|edellyttaen|kuluessa)\b")
OBLIGATION = re.compile(r"\b(?:doit|doivent|devra|devront|peut|peuvent|pourra|pourront|oblige[es]*|obligatoire(?:ment)?|facultatif|facultative|tenue?s?|engage(?:nt)?|interdit(?:e|s|es)?"
                        r"|garantit|renonce(?:nt)?|shall|must|may|will|obliged|prohibited|muss|mussen|darf|durfen|kann|konnen|soll|sollen|verpflichtet|debe|deben|debera|deberan|puede"
                        r"|podra|obligad[oa]s?|prohibid[oa]s?|taytyy|pitaa|saa|velvollinen|on oikeus)\b")
MOIS = {}
for _n, _noms in enumerate(('janvier january januar enero tammikuuta', 'fevrier february februar febrero helmikuuta', 'mars march marz marzo maaliskuuta',
                            'avril april abril huhtikuuta', 'mai may mayo toukokuuta', 'juin june juni junio kesakuuta', 'juillet july juli julio heinakuuta',
                            'aout august agosto elokuuta', 'septembre september septiembre syyskuuta', 'octobre october oktober octubre lokakuuta',
                            'novembre november noviembre marraskuuta', 'decembre december dezember diciembre joulukuuta'), 1):
    MOIS.update({m: _n for m in _noms.split()})
_M = '|'.join(sorted(MOIS, key=len, reverse=True))
DATES = (re.compile(r'\b(\d{1,2})(?:er|st|nd|rd|th)?\.?\s+(?:de\s+)?(%s)\s+(?:de\s+)?(\d{4})\b' % _M), re.compile(r'\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b'),
         re.compile(r'\b(\d{4})-(\d{2})-(\d{2})\b'))
DUREE = re.compile(r'\b(\d{1,4}|un|une|deux|trois|quatre|cinq|six|sept|huit|dix|douze|quinze|vingt|trente|soixante)\s+(jour|semaine|mois|annee|an|day|week|month|year|tag|woche|monat|jahr|dia|mes|ano)(?:s|es|e|en)?\b')
NOMBRE = re.compile(r'(?<![\w/])\d{1,3}(?:[ .\u202f\u00a0]\d{3})+(?:,\d+)?|(?<![\w/])\d+(?:[.,]\d+)?')
MONNAIE = re.compile(r'(%s)\s*(€|euros?|eur|k€|m€|chf|francs?|usd|\$|£|gbp|livres?|cad|%%|pour cent|ht|ttc)|(€|£|\$|chf|eur|cad|usd)\s*(%s)' % (NOMBRE.pattern, NOMBRE.pattern))
PORTEE = re.compile(r'\b(?:par|per|pro|por)\s+(sinistre|annee|an|mois|jour|evenement|personne|lot|claim|year|month|day|event|schadensfall|jahr|monat|siniestro|ano|mes)\b|\b(ht|ttc|hors taxes|toutes taxes comprises)\b')
REFERENCE = re.compile(r'\b(?:articles?|art\.?|section|clause|§+|artikel|articulo|pykala|annexe|piece|rg|pourvoi|facture)\s*(?:n[o°]\s*)?((?:[lrd]\.?\s*)?\d[\w./-]*)')
NOM = re.compile(r"\b(?:M\.|MM\.|Mme|Mlle|Me|Maître|Monsieur|Madame|Dr|la société|société|SCI|SARL|SAS|SASU|SA|SNC|GmbH|AG|Ltd|LLC|Oy|S\.L\.|Herr|Frau|Mr|Mrs|Ms|Sr|Sra)\s+"
                 r"((?:[A-ZÀ-ÖØ-Þ][\w’'-]+)(?:\s+[A-ZÀ-ÖØ-Þ][\w’'-]+){0,3})")


def _simple(texte):
    """Forme comparée : sans accents, casse, guillemets, espaces ni césure de fin de ligne."""
    t = re.sub(r'(\w)[-\u00ad\u2010]\s*\n\s*(\w)', r'\1\2', str(texte or ''))
    t = unicodedata.normalize('NFKC', t).replace('’', "'").replace('‘', "'")
    t = re.sub(r'[«»“”„"]', ' ', re.sub(r'[‐‑‒–—−]', '-', t))
    t = re.sub(r'(?<=\d)[ \u00a0\u202f](?=\d{3}\b)', '', t)   # « 100 000 » et « 100000 » sont le même nombre
    return ' '.join(re.sub(r'\s+([,;:.!?])', r'\1', fold(t)).split())


def _courante(ligne):
    """Forme d'un en-tête ou d'un pied de page : seul le numéro de page est ignoré ; une ligne de tableau avec ses chiffres n'en est pas un."""
    return re.sub(r'\bpage \d+(?: ?(?:/|sur|of|von|de) ?\d+)?|^-? ?\d+(?: ?/ ?\d+)? ?-?$', '#', _simple(ligne))


def phrases(texte):
    """[(texte tel qu'écrit, page ou None, forme comparée)] dans l'ordre ; en-têtes et pieds répétés à chaque page retirés."""
    texte = str(texte or '').replace('\x00', '')
    morceaux, page, debut = [], None, 0
    for m in [*MARQUE_PAGE.finditer(texte), None]:
        fin = m.start() if m else len(texte)
        morceaux.append((page, texte[debut:fin]))
        if m:
            page, debut = int(m.group(1)), m.end()
    if len(morceaux) > 4:
        vues = defaultdict(set)
        for p, t in morceaux:
            lignes = [x.strip() for x in t.splitlines() if x.strip()]
            for x in {*lignes[:2], *lignes[-2:]}:
                vues[_courante(x)].add(p)
        courantes = {k for k, v in vues.items() if k and len(v) >= max(4, len(morceaux) // 2)}
        morceaux = [(p, '\n'.join(x for x in t.splitlines() if _courante(x) not in courantes)) for p, t in morceaux]
    out, attente, page_attente = [], '', None
    for page, t in morceaux:
        for bloc in re.split(r'\n[ \t]*\n', t):
            for ligne in re.split(r'(?<=[.!?;:])\s+(?=[^\s])', bloc):
                if not ligne.strip():
                    continue
                page_attente = page if not attente else page_attente
                attente = (attente + ' ' + ligne).strip() if attente else ligne.strip()
                if ABREGE.search(attente) or TITRE.match(attente):   # « Art. 3 », « Article 2. » : la phrase continue
                    continue
                out.append((attente, page_attente))
                attente = ''
        # une phrase coupée par un changement de page continue sur la page suivante
        if out and not attente and out[-1][0][-1:] not in '.!?;:' and page is not None and len(out[-1][0]) > 60:
            attente, page_attente = out.pop()
    if attente:
        out.append((attente, page_attente))
    return [(t, p, _simple(t)) for t, p in out if re.search(r'\w', t)]


def _montants(s):
    out = set()
    for m in MONNAIE.finditer(s):
        n, unite = (m.group(1), m.group(2)) if m.group(1) else (m.group(4), m.group(3))
        n = re.sub(r'[ \u202f\u00a0]|\.(?=\d{3}\b)', '', n).replace(',', '.')
        try:
            n = '%g' % float(n) if len(n) < 7 else str(float(n)).rstrip('0').rstrip('.')
        except ValueError:
            continue
        out.add((n, 'eur' if unite.startswith('eur') or unite == '€' else unite))
    return out | {('portee', next(g for g in m.groups() if g)) for m in PORTEE.finditer(s)} if out else out


def _dates(s):
    out = set()
    for i, rx in enumerate(DATES):
        for a, b, c in rx.findall(s):
            j, m, n = (c, b, a) if i == 2 else (a, MOIS.get(b) or b, c)
            if 1 <= int(m) <= 12 and 1 <= int(j) <= 31:
                out.add('%s-%02d-%02d' % (n, int(m), int(j)))
    return out | {' '.join(x) for x in DUREE.findall(s)}


def signes(texte, simple=None):
    """Ce qui, dans une phrase, engage : {nature: ensemble de valeurs comparables}."""
    s = _simple(texte) if simple is None else simple
    return {'montant': _montants(s), 'negation': set(NEGATION.findall(s)), 'date': _dates(s), 'identite': {_simple(x) for x in NOM.findall(texte)},
            'condition': set(CONDITION.findall(s)), 'obligation': set(OBLIGATION.findall(s)), 'reference': {re.sub(r'[\s.]', '', x).rstrip('-/') for x in REFERENCE.findall(s)}}


def natures(avant, apres):
    a, b = signes(*avant) if avant else {}, signes(*apres) if apres else {}
    return [k for k in IMPORTANTS if a.get(k, set()) != b.get(k, set())]


def _proche(a, b):
    if not a or not b:
        return 0.0
    mots_a, mots_b = a.split(), b.split()
    m = difflib.SequenceMatcher(None, mots_a, mots_b, autojunk=False)
    return m.ratio() if m.quick_ratio() >= PROCHE else 0.0


def _apparier(anciens, neufs):
    """Paires (i, j) de phrases qui se ressemblent, dans l'ordre du texte ; le reste est retiré ou ajouté."""
    notes = sorted(((_proche(a[2], b[2]), -abs(i - j), i, j) for i, a in enumerate(anciens) for j, b in enumerate(neufs)), reverse=True)
    pris_a, pris_b, paires = set(), set(), []
    for note, _, i, j in notes:
        if note < PROCHE:
            break
        if i in pris_a or j in pris_b or any((i - x) * (j - y) < 0 for x, y in paires):
            continue
        pris_a.add(i)
        pris_b.add(j)
        paires.append((i, j))
    return paires


def _ecart(sorte, a, b, rang):
    touche = natures((a[0], a[2]) if a else None, (b[0], b[2]) if b else None) if sorte != 'deplace' else []
    return {'sorte': sorte, 'natures': touche, 'avant': a[0] if a else '', 'page_avant': a[1] if a else None, 'apres': b[0] if b else '',
            'page_apres': b[1] if b else None, 'rang': rang}


def _lecture_seule(a, b):
    """Deux lectures du même scan : très peu de caractères diffèrent et aucune valeur importante ne change une fois les zéros et les uns rétablis."""
    from .references132 import chiffres
    ca, cb = _simple(chiffres(a[0])), _simple(chiffres(b[0]))
    if ca == cb:
        return True
    sa, sb = signes(a[0], ca), signes(b[0], cb)
    return all(sa[k] == sb[k] for k in IMPORTANTS) and NOMBRE.findall(ca) == NOMBRE.findall(cb) and difflib.SequenceMatcher(None, ca, cb, autojunk=False).ratio() >= LECTURE


def comparer(avant, apres, scan=False, partielle=False):
    """``{etat, ecarts, importants, lecture, partiel}``. ``etat`` : ``identique`` (même texte), ``lecture`` (même document mieux lu), ``nouvelle``.
    ``scan`` : l'une des versions vient d'une reconnaissance de caractères ; ``partielle`` : la nouvelle version n'est pas lue en entier."""
    pa, pb = phrases(avant), phrases(apres)
    trop = len(pa) > MAX_PHRASES or len(pb) > MAX_PHRASES
    pa, pb = pa[:MAX_PHRASES], pb[:MAX_PHRASES]
    if not pa or not pb:
        return {'etat': 'illisible', 'ecarts': [], 'importants': 0, 'lecture': 0, 'partiel': True}
    if [p[2] for p in pa] == [p[2] for p in pb] or re.sub(r'\W', '', ' '.join(p[2] for p in pa)) == re.sub(r'\W', '', ' '.join(p[2] for p in pb)):
        return {'etat': 'identique', 'ecarts': [], 'importants': 0, 'lecture': 0, 'partiel': partielle or trop}
    ecarts, retires, ajoutes, lecture = [], [], [], 0
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, [p[2] for p in pa], [p[2] for p in pb], autojunk=False).get_opcodes():
        if op == 'equal':
            continue
        anciens, neufs = pa[i1:i2], pb[j1:j2]
        paires = _apparier(anciens, neufs) if len(anciens) * len(neufs) <= 4000 else []
        for i, j in paires:
            if scan and _lecture_seule(anciens[i], neufs[j]):
                lecture += 1
            else:
                ecarts.append(_ecart('modifie', anciens[i], neufs[j], j1 + j))
        retires += [(a, j1) for i, a in enumerate(anciens) if i not in {x for x, _ in paires}]
        ajoutes += [(b, j1 + j) for j, b in enumerate(neufs) if j not in {y for _, y in paires}]
    # déplacements : la même phrase, ou presque, retirée ici et ajoutée là
    par_forme = defaultdict(list)
    for x in ajoutes:
        par_forme[x[0][2]].append(x)
    seuls = []
    for a, rang in retires:
        if par_forme.get(a[2]):
            x = par_forme[a[2]].pop(0)
            ajoutes.remove(x)
            ecarts.append(_ecart('deplace', a, x[0], x[1]))
        else:
            seuls.append((a, rang))
    for a, rang in seuls:
        meilleur = max(((_proche(a[2], b[0][2]), k) for k, b in enumerate(ajoutes)), default=(0, 0)) if len(seuls) * len(ajoutes) <= 40000 else (0, 0)
        if meilleur[0] >= 0.75:
            b, r = ajoutes.pop(meilleur[1])
            ecarts.append(_ecart('deplace_modifie', a, b, r))
        else:
            ecarts.append(_ecart('non_relu' if partielle or trop else 'retire', a, None, rang))
    ecarts += [_ecart('ajoute', None, b, r) for b, r in ajoutes]
    ordre = {k: i for i, k in enumerate(IMPORTANTS)}
    ecarts.sort(key=lambda x: (not x['natures'], x['sorte'] == 'non_relu', min((ordre[n] for n in x['natures']), default=9), x['rang']))
    return {'etat': 'nouvelle' if ecarts else 'lecture', 'ecarts': ecarts, 'importants': sum(bool(x['natures']) for x in ecarts), 'lecture': lecture,
            'partiel': partielle or trop}

"""5.6.133 (lot HV) : les calculs d'un travail sont faits par le programme, jamais par l'IA.

L'IA dit seulement quelle opération est utile (une date de départ et une durée, deux dates, une opération sur des montants) ; le résultat vient d'ici.
Durées civiles simples : ni prorogation au jour ouvrable ni délai de distance ; le jour de la semaine est donné pour que l'avocat le voie.
Fonctions pures, sans réseau ni horloge."""
import ast
import datetime as dt
import re
from fractions import Fraction

NOMS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
UNITES = ('jours', 'jours_ouvrables', 'jours_ouvres', 'semaines', 'mois', 'annees')
DITS = {'jours_ouvrables': 'jours ouvrables', 'jours_ouvres': 'jours ouvrés'}
SCHEMA = {'type': 'array', 'maxItems': 12, 'items': {
    'type': 'object', 'required': ['libelle', 'sorte', 'depart', 'arrivee', 'duree', 'unite', 'sens', 'operation'],
    'properties': {'libelle': {'type': 'string'}, 'sorte': {'type': 'string', 'enum': ['date', 'ecart', 'montant']}, 'depart': {'type': 'string'},
                   'arrivee': {'type': 'string'}, 'duree': {'type': 'integer'}, 'unite': {'type': 'string', 'enum': list(UNITES)},
                   'sens': {'type': 'string', 'enum': ['apres', 'avant']}, 'operation': {'type': 'string'}}}}
_MOIS = r'janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre'
_DATE = r'(\d{1,2})(?:er)?\s+(%s)(?:\s+(\d{4}))?' % _MOIS
_NOMBRE = r'\d{1,3}(?:[ .\u00a0\u202f]\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?'


def en_date(texte):
    """« 2025-02-14 », « 14/02/2025 » ou « 14 février 2025 » ; None si illisible."""
    t = str(texte or '').strip()
    m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', t)
    n = re.fullmatch(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', t)
    k = re.fullmatch(_DATE, t, re.I)
    try:
        if m:
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        if n:
            return dt.date(int(n[3]), int(n[2]), int(n[1]))
        if k and k[3]:
            return dt.date(int(k[3]), _rang(k[2]), int(k[1]))
    except ValueError:
        pass
    return None


def _rang(nom):
    from .ecarts133 import _simple
    return next(i for i, x in enumerate(NOMS, 1) if _simple(x) == _simple(nom))


def dire(d):
    return '%s %s %d' % ('1er' if d.day == 1 else d.day, NOMS[d.month - 1], d.year)


def decaler(d, duree, unite, sens='apres'):
    n = -int(duree) if sens == 'avant' else int(duree)
    if unite in DITS:      # ouvrables : sans les dimanches ; ouvrés : ni samedi ni dimanche. Les jours fériés dépendent du pays : ils sont signalés, pas devinés
        repos, reste = (6,) if unite == 'jours_ouvrables' else (5, 6), min(abs(n), 2000)
        while reste:
            d += dt.timedelta(days=1 if n > 0 else -1)
            reste -= d.weekday() not in repos
        return d
    if unite in ('jours', 'semaines'):
        return d + dt.timedelta(days=n * (7 if unite == 'semaines' else 1))
    m = d.year * 12 + d.month - 1 + n * (12 if unite == 'annees' else 1)
    a, mois = m // 12, m % 12 + 1
    dernier = ((dt.date(a + (mois == 12), mois % 12 + 1, 1)) - dt.timedelta(days=1)).day
    return dt.date(a, mois, min(d.day, dernier))


def _nombre(brut):
    t = re.sub(r'[ \u00a0\u202f]', '', brut)
    if ',' in t:
        t = t.replace('.', '').replace(',', '.')
    elif re.fullmatch(r'\d{1,3}(\.\d{3})+', t):
        t = t.replace('.', '')
    return Fraction(t)


def valeur(operation):
    """Résultat exact d'une opération écrite « 9 120 / 4 × 2 × 50 % », ou None. Seuls + − × ÷ % et les parenthèses sont admis."""
    t = re.sub(r'(?i)euros?|eur\b|€|h\.?\s?t\.?|t\.?t\.?c\.?', '', str(operation or ''))
    t = t.replace('×', '*').replace('÷', '/').replace('−', '-').replace('–', '-').replace(':', '/')
    t = re.sub(r'(?<=[\d) ])[xX](?=[\d( ])', '*', t)
    nombres = []

    def garder(m):
        nombres.append(_nombre(m[1]) / (100 if m[2] else 1))
        return ' n[%d] ' % (len(nombres) - 1)
    t = re.sub(r'(%s)\s*(%%)?' % _NOMBRE, garder, t).strip()
    if not nombres or len(t) > 600 or re.sub(r'n\[\d+\]|[-+*/() ]', '', t):
        return None

    def lire(x):
        if isinstance(x, ast.Expression):
            return lire(x.body)
        if isinstance(x, ast.BinOp) and isinstance(x.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = lire(x.left), lire(x.right)
            return a + b if isinstance(x.op, ast.Add) else a - b if isinstance(x.op, ast.Sub) else a * b if isinstance(x.op, ast.Mult) else a / b
        if isinstance(x, ast.UnaryOp) and isinstance(x.op, ast.USub):
            return -lire(x.operand)
        if isinstance(x, ast.Subscript):
            return nombres[x.slice.value]
        raise ValueError
    try:
        return lire(ast.parse(re.sub(r'\s+', '', t), mode='eval'))
    except (ValueError, SyntaxError, ZeroDivisionError, RecursionError):
        return None


def montant(v):
    c = round(v * 100)
    s = '%d' % (abs(c) // 100)
    s = ' '.join(re.findall(r'\d{1,3}', s[::-1]))[::-1]
    return ('-' if c < 0 else '') + s + (',%02d' % (abs(c) % 100) if c % 100 else '')


def anciennete(debut, fin):
    """« 6 ans, 2 mois et 4 jours » : au-delà d'un an, c'est ainsi que la loi et les barèmes comptent, pas en semaines."""
    a, b = min(debut, fin), max(debut, fin)
    mois = (b.year - a.year) * 12 + b.month - a.month
    if decaler(a, mois, 'mois') > b:
        mois -= 1
    reste = (b - (decaler(a, mois, 'mois') if mois else a)).days
    dits = [x for x in ('%d an%s' % (mois // 12, 's' if mois >= 24 else '') if mois >= 12 else '', '%d mois' % (mois % 12) if mois % 12 else '', '%d jour%s' % (reste, 's' if reste > 1 else '') if reste else '') if x]
    return ' et '.join([', '.join(dits[:-1])] + dits[-1:]) if len(dits) > 1 else ''.join(dits)


def calculer(x):
    """Phrase « libellé : opération = résultat » ; '' si l'opération demandée est incomplète."""
    if not isinstance(x, dict):
        return ''
    nom = ' '.join(str(x.get('libelle') or '').split())[:160]
    debut, fin = en_date(x.get('depart')), en_date(x.get('arrivee'))
    try:
        if x.get('sorte') == 'date' and debut and int(x.get('duree') or 0) > 0 and x.get('unite') in UNITES:
            ecrit = ' '.join(str(x.get(k) or '') for k in ('libelle', 'operation'))
            if x['unite'] == 'jours' and re.search(r'\bouvr(?:able|[ée])', ecrit, re.I):      # l'IA a écrit « ouvrables » mais choisi « jours »
                x = {**x, 'unite': 'jours_ouvrables' if re.search(r'\bouvrable', ecrit, re.I) else 'jours_ouvres'}
            r = decaler(debut, x['duree'], x['unite'], x.get('sens'))
            if x['unite'] in DITS:
                plein = ''
                if x.get('intervalle') and x.get('sens') != 'avant':      # « pas moins de cinq jours ouvrables après » : cinq jours pleins, l'acte n'est possible que le jour suivant
                    p = decaler(r, 1, x['unite'])
                    plein = ' ; ce jour compte encore dans le délai : l’acte est possible au plus tôt le %s %s' % (JOURS[p.weekday()], dire(p))
                return '%s : %s %s %d %s = %s (%s ; jours fériés à vérifier%s)' % (nom, dire(debut), '−' if x.get('sens') == 'avant' else '+', x['duree'], DITS[x['unite']], dire(r), JOURS[r.weekday()], plein)
            unite = 'an%s' % ('s' if x['duree'] > 1 else '') if x['unite'] == 'annees' else 'mois' if x['unite'] == 'mois' else x['unite'][:None if x['duree'] > 1 else -1]
            return '%s : %s %s %d %s = %s (%s)' % (nom, dire(debut), '−' if x.get('sens') == 'avant' else '+', x['duree'], unite, dire(r), JOURS[r.weekday()])
        if x.get('sorte') == 'ecart' and debut and fin:
            n = abs((fin - debut).days)
            if n >= 365:
                return '%s : du %s au %s = %s (%d jours)' % (nom, dire(min(debut, fin)), dire(max(debut, fin)), anciennete(debut, fin), n)
            return '%s : du %s au %s = %d jours%s' % (nom, dire(min(debut, fin)), dire(max(debut, fin)), n,
                                                       ', soit %d semaines%s' % (n // 7, ' et %d jour%s' % (n % 7, 's' if n % 7 > 1 else '') if n % 7 else '') if n >= 7 else '')
    except (ValueError, OverflowError, TypeError):
        return ''
    if x.get('sorte') == 'montant':
        op = ' '.join(str(x.get('operation') or '').split('=')[0].split())
        v = valeur(op)
        if v is not None and re.search(r'[-+*/×÷xX:%−]', op):
            return '%s : %s = %s' % (nom, op, montant(v))
    return ''


_DELAI_ECRIT = re.compile(r'(\d{4}-\d{1,2}-\d{1,2}|\d{1,2}/\d{1,2}/\d{4}|%s)\s*([+−-])\s*(\d{1,3})\s*(jours? ouvrables?|jours? ouvr[ée]s?|jours?|semaines?|mois|ans?|ann[ée]es?)\b' % _DATE.replace('(', '(?:').replace('(?:?:', '(?:'), re.I)


_EN_LETTRES = dict(zip('deux trois quatre cinq six sept huit neuf dix quinze vingt trente'.split(), (2, 3, 4, 5, 6, 7, 8, 9, 10, 15, 20, 30)))


def intervalle_minimum(n, reference):
    """La règle jointe interdit-elle d'agir « moins de n jours après » ? Le jour de départ ne compte pas et les n jours doivent être pleins."""
    dits = '|'.join([str(n)] + [k for k, v in _EN_LETTRES.items() if v == n])
    return bool(re.search(r'\bmoins\s+de\s+(?:%s)(?:\s*\([^)]{1,12}\))?\s+jours?\s+(?:francs\s+|ouvrables?\s+|ouvr[ée]s?\s+)*apr[èe]s\b' % dits, str(reference or ''), re.I))


def jours_de_la_regle(n, reference):
    """« jours_ouvrables » ou « jours_ouvres » quand les pièces ne donnent ce nombre de jours que sous cette forme (« cinq jours ouvrables ») ; sinon « jours »."""
    dits = '|'.join([str(n)] + [m for m, v in _EN_LETTRES.items() if v == n])
    formes = {m.lower()[:6] for m in re.findall(r'\b(?:%s)(?:\s*\([^)]{1,12}\))?\s+jours?\b(?:\s+(?:francs|pleins))?(\s+ouvr\w+)?' % dits, reference, re.I)}
    if len(formes) != 1 or formes == {''}:
        return 'jours'
    return 'jours_ouvrables' if re.search(r'\b(?:%s)(?:\s*\([^)]{1,12}\))?\s+jours?\s+(?:francs\s+)?ouvrable' % dits, reference, re.I) else 'jours_ouvres'


def _unite(mot):
    m = mot.lower()
    return 'jours_ouvrables' if 'ouvrable' in m else 'jours_ouvres' if 'ouvr' in m else {'j': 'jours', 's': 'semaines', 'm': 'mois', 'a': 'annees'}[m[0]]


def delais_ecrits(texte):
    """« 8 janvier 2025 + 6 semaines » écrit dans des notes : le même calcul, fait ici. Une date sans année est laissée."""
    out = []
    for m in _DELAI_ECRIT.finditer(re.sub(r'[*_]{2}', '', str(texte or ''))):
        x = {'libelle': 'Délai', 'sorte': 'date', 'depart': m[1], 'duree': int(m[3]), 'unite': _unite(m[4]),
             'sens': 'apres' if m[2] == '+' else 'avant'}
        dit = calculer(x)
        if dit and dit not in out:
            out.append(dit)
    return out


# ------------------------------------------------------------------------------------------------ égalités écrites dans un projet
_EGAL = re.compile(r'((?:%s)(?:[^\S\n]*(?:€|euros?|%%))?(?:[^\S\n]*[-+*/×÷x−–][^\S\n]*\(?[^\S\n]*(?:%s)(?:[^\S\n]*(?:€|euros?|%%))?[^\S\n]*\)?)+)[^\S\n]*=[^\S\n]*(%s)' % (_NOMBRE, _NOMBRE, _NOMBRE), re.I)
_JOUR_PLUS = re.compile(_DATE + r'\s*\+\s*(\d{1,3})\s*(jours? ouvrables?|jours? ouvr[ée]s?|jours?|semaines?|mois|ans?|ann[ée]es?)\s*=\s*' + _DATE, re.I)
_POURCENT = re.compile(r'(%s)\s*%%\s*(?:de|du|×|x)\s*(%s)\s*(?:€|euros?)[^.;\n=]{0,25}?(?:=|soit|égal(?:e)? à)\s*(%s)\s*(?:€|euros?)' % (_NOMBRE, _NOMBRE, _NOMBRE), re.I)


def _egalites(t):
    """Les égalités lues en entier. « 8,25 années × 1/4 × 2 100 = 4 331,25 » n'est lue qu'à partir de « 1/4 », et « 8,25 × 1/4 × 2 100 = 8,25 × 525 = 4 331,25 » a un résultat
    intermédiaire : ni l'une ni l'autre ne permet de dire que le résultat est faux, encore moins de le changer."""
    for m in _EGAL.finditer(t):
        avant, apres = t[max(0, m.start() - 40):m.start()], t[m.end():m.end() + 24]
        if not re.search(r'(?:[+*/×÷−]|(?<![a-zà-ÿ])x)[^\S\n]*$|\d[^\S\n]*[a-zà-ÿ²³.%€]*[^\S\n]*[-–][^\S\n]*$', avant, re.I) and not re.match(r'\s*(?:€|euros?|%|[a-zà-ÿ]{1,9})?\s*[+*/×÷−]\s*[(\d]|\s*(?:€|euros?)?\s+[-x–]\s+[(\d]', apres, re.I):
            yield m


def _egale(m):
    """Valeur juste d'une égalité trouvée par _EGAL ; « 35 % + 25 % = 60 % » se compte en points."""
    v = valeur(m[1])
    return v * 100 if v is not None and re.match(r'\s*%', m.string[m.end():]) else v


def _permis(operation, v):
    """Écart admis : « 10 × 14 408,33 = 144 083,33 » est juste quand 14 408,33 est lui-même un arrondi. Produits et quotients seulement."""
    if v is None or re.search(r'(?<=[\d) €%])\s*[-+−–]\s*(?=[\d(])', str(operation or '')):
        return Fraction(1, 100)
    ecart = Fraction(1, 100)
    for m in re.finditer(_NOMBRE, str(operation)):
        decimales = re.search(r'[,.](\d{2,4})$', m[0])
        n = _nombre(m[0]) if decimales else 0
        if n:
            ecart += abs(v / n) * Fraction(1, 2 * 10 ** len(decimales[1]))
    return ecart


def egalites_fausses(texte):
    """[(ce qui est écrit, résultat juste)] pour les égalités écrites en toutes lettres dans un projet."""
    out = []
    t = re.sub(r'\*\*|__', '', str(texte or ''))
    for m in _egalites(t):
        v = _egale(m)
        if v is not None and abs(v - _nombre(m[2])) > _permis(m[1], v):
            out.append((' '.join(m[0].split()), montant(v)))
    for m in _DETAIL.finditer(t):      # « 16 h (6 + 2 + 5 + 1) » : le total peut venir d'une pièce ; il est signalé, pas changé
        v = valeur(re.sub(r'(?i)(?<=\d)\s*%s(?![a-zà-ÿ])' % _UNITE_DITE, '', m[2]))
        if v is not None and abs(v - _nombre(m[1])) > Fraction(1, 100):
            out.append((' '.join(m[0].split()), montant(v)))
    for m in _POURCENT.finditer(t):
        v = _nombre(m[1]) * _nombre(m[2]) / 100
        if abs(v - _nombre(m[3])) > Fraction(1, 100):
            out.append((' '.join(m[0].split()), montant(v)))
    for m in _JOUR_PLUS.finditer(t):
        a = m[3] or m[8]
        if a:
            try:
                d = decaler(dt.date(int(a), _rang(m[2]), int(m[1])), int(m[4]), _unite(m[5]))
            except ValueError:
                continue
            if (d.day, d.month) != (int(m[6]), _rang(m[7])):
                out.append((' '.join(m[0].split()), dire(d)))
    return out


# ------------------------------------------------------------------------------------------------ opérations refaites dans le document
_UNITE_DITE = r'(?:€|euros?|h|heures?|jours?|semaines?|mois|km|m²)'
_EXPRESSION = r'\(?[^\S\n]*(?:%s)(?:[^\S\n]*(?:%s\b|€|%%))?(?:[^\S\n]*[-+*/×÷x−–][^\S\n]*\(?[^\S\n]*(?:%s)(?:[^\S\n]*(?:%s\b|€|%%))?[^\S\n]*\)?)+' % (_NOMBRE, _UNITE_DITE, _NOMBRE, _UNITE_DITE)
_DETAIL = re.compile(r'(?<![\d,.])(%s)\s*%s\s*\((?:calcul|soit|détail)?\s*:?\s*(%s)\s*\.?\)' % (_NOMBRE, _UNITE_DITE, _EXPRESSION), re.I)      # « 2 079 € (Calcul : 15 + 458 + …) »
_DEDUIT = re.compile(r'\bavoir\b|\br[èe]glement|\bversement|\bacompte|\bpaiement|\bpay[ée]|\bd[ée]du|\bmoins\b|\bremise|\bpart\b|^\W*-', re.I)
_CELLULE = re.compile(r'^\W*(%s)\s*(?:€|euros?)?(?:\s*\([^)]*\))?\W*$' % _NOMBRE, re.I)


def totaux_faux(texte):
    """[(total écrit, somme de la colonne)] pour les tableaux dont la ligne « Total » n'est pas la somme. Un tableau qui déduit une somme n'est pas jugé."""
    out, lignes = [], []
    for ligne in re.sub(r'\*\*|__', '', str(texte or '')).split('\n') + ['']:
        if ligne.strip().startswith('|'):
            lignes.append([c.strip() for c in ligne.strip().strip('|').split('|')])
            continue
        corps = [x for x in lignes[1:] if not all(re.fullmatch(r':?-+:?|', c) for c in x)]
        lignes = []
        if len(corps) < 3 or not re.match(r'\W*total', corps[-1][0], re.I) or any(_DEDUIT.search(x[0]) or re.match(r'\W*(?:sous-)?total', x[0], re.I) for x in corps[:-1]):
            continue
        for i, dit in enumerate(corps[-1][1:], 1):
            m = _CELLULE.match(dit)
            valeurs = [_CELLULE.match(x[i]) if i < len(x) else None for x in corps[:-1]]
            if not m or not all(valeurs) or any(re.match(r'\W*[-−–]\s*\d', x[i]) for x in corps):
                continue
            somme = sum(_nombre(v[1]) for v in valeurs)
            if somme and Fraction(1, 100) < abs(somme - _nombre(m[1])) <= somme / 10:      # un écart plus grand : la ligne dit sans doute autre chose
                out.append((m[1], montant(somme)))
    return out


def poses(texte):
    """Opérations justes écrites dans le texte, « 7 200 × 18 % = 1 296 » ou « 1 296 € (7 200 € × 18 %) » : leur résultat est contrôlé par le programme."""
    nu = re.sub(r'\*\*|__', '', str(texte or ''))
    lues = [(m.start(), m[2], valeur(re.sub(r'(?i)(?<=\d)\s*%s(?![a-zà-ÿ])' % _UNITE_DITE, '', m[2])), m[1]) for m in _DETAIL.finditer(nu)]
    lues += [(m.start(), m[1], _egale(m), m[2]) for m in _egalites(nu)]
    return ['%s = %s' % (operation, dit) for _, operation, v, dit in sorted(lues, key=lambda x: x[0]) if v is not None and abs(v - _nombre(dit)) <= Fraction(1, 100)]


def refaire(texte, reference=''):
    """(texte, [(écrit, juste)]) : le résultat faux d'une opération écrite est remplacé par le résultat juste, partout où il est repris.
    Un nombre qui figure dans les pièces n'est jamais changé."""
    texte = str(texte or '')
    connus = {_nombre(n) for n in re.findall(_NOMBRE, reference)}
    nu = re.sub(r'\*\*|__', '', texte)
    fautes = [(m[1], valeur(re.sub(r'(?i)(?<=\d)\s*%s(?![a-zà-ÿ])' % _UNITE_DITE, '', m[2]))) for m in _DETAIL.finditer(nu)] + [
        (m[2], v) for m in _egalites(nu) for v in (_egale(m),) if v is not None and abs(v - _nombre(m[2])) > _permis(m[1], v)]
    fautes = [(dit, v) for dit, v in fautes if v is not None and v > 0] + [(dit, _nombre(juste)) for dit, juste in totaux_faux(texte)]
    bons = {_nombre(m[2]) for m in _egalites(nu) for v in (_egale(m),) if v is not None and abs(v - _nombre(m[2])) <= _permis(m[1], v)}
    bons |= {_nombre(dit) for dit, v in fautes if abs(v - _nombre(dit)) <= Fraction(1, 100)}
    faits = []
    for dit, v in fautes:
        n = _nombre(dit)
        if abs(v - n) <= Fraction(1, 100) or n in connus or n in bons or any(n == _nombre(a) for a, _ in faits):
            continue
        neuf = re.sub(r'(?<![\d,.])%s(?!\d|[,.]\d|[ \u00a0\u202f]\d{3})' % re.escape(dit), montant(v), texte)
        if neuf != texte:
            texte, faits = neuf, faits + [(dit, montant(v))]
    return texte, faits

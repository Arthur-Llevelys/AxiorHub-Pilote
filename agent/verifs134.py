"""5.6.134 (J134-18) : échéances, sommes et confidences relues par le programme, sans IA.

Écrit après la mesure de 80 dossiers neufs : les erreurs graves non signalées étaient surtout des délais, des totaux et des confidences.
- échéance un samedi, un dimanche ou un jour férié : les deux dates sont montrées ; « premier jour ouvrable » mal compté : la date juste est donnée ;
- « délai de N … à compter du … expire le … » : la fin est recomptée ;
- total d'une liste, total répété avec deux valeurs, somme prise dans aucune pièce : dits à l'avocat ;
- montant ou date qui ne figure que dans les notes confidentielles, repris dans un écrit destiné à un tiers.
La règle de report dépend du texte applicable : le programme donne les dates, l'avocat choisit. Fonctions pures, sans réseau, sans fichier, sans horloge."""
import datetime as dt
import re

from . import calculs133 as K
from .deadlines450 import holidays

_SEM = r'(?:(?:%s)\s+)?' % '|'.join(K.JOURS)
_DATE_AN = r'(\d{1,2})(?:er)?\s+(%s)\s+(\d{4})' % K._MOIS
_ENTIERE = re.compile(_SEM + _DATE_AN, re.I)
_FIN = re.compile(r"au plus tard|\bavant le\b|jusqu.au|expir|[ée]ch[ée]an|[ée]choi|date (?:limite|butoir)|derni(?:er jour|[èe]re date)|prend(?:ra)? fin|s.ach[èe]v|se termin|forclusion|prescri|\bterme\b|dernier d[ée]lai|"
                  r"d[ée]lai\s*(?:de|pour)[^.]{0,60}(?:court|jusqu)", re.I)
_REPORT = re.compile(r"report|prorog|premier jour ouvr|jour ouvr\w+ suivant|prochain jour ouvr|lundi suivant|d[ée]cal", re.I)
_DIT_FERME = re.compile(r"\bsamedis?\b|\bdimanches?\b|f[ée]ri[ée]|report|prorog|jour (?:non )?ouvr", re.I)
_LETTRES = {**K._EN_LETTRES, 'un': 1, 'une': 1, 'douze': 12, 'dix-huit': 18, 'vingt-quatre': 24, 'trente-six': 36, 'soixante': 60, 'quarante-huit': 48}
_DUREE = re.compile(r'(?<![\w,.])(\d{1,3}|%s)(?:\s*\([^)]{1,20}\))?\s+(jours?(?:\s+(?:ouvrables?|ouvr[ée]s?|francs))?|semaines?|mois|ans?|ann[ée]es?)\b(?!\s+(?:et demi|avant))' % '|'.join(sorted(_LETTRES, key=len, reverse=True)), re.I)


def _nu(texte):
    return re.sub(r'\*\*|__', '', str(texte or ''))


def _date(m):
    try:
        return dt.date(int(m[3]), K._rang(m[2]), int(m[1]))
    except (ValueError, StopIteration):
        return None


def ferme(d):
    """« samedi », « dimanche », le nom du jour férié français, ou '' si le jour est ouvrable au sens de la procédure (ni samedi, ni dimanche, ni férié)."""
    return holidays(d.year).get(d) or (K.JOURS[d.weekday()] if d.weekday() >= 5 else '')


def ouvrable_suivant(d):
    d += dt.timedelta(days=1)
    while ferme(d):
        d += dt.timedelta(days=1)
    return d


def _jour(d):
    return '%s %s' % (K.JOURS[d.weekday()], K.dire(d))


def _phrases(texte):
    """Phrases et lignes ; « art. 641 » ou « n° 3 » ne coupent pas."""
    return [x for x in re.split(r'(?<=[.;!?])(?<!art\.)(?<!al\.)(?<!M\.)\s+(?=[«"(A-ZÀ-Þ\-])|\n+', _nu(texte)) if x.strip()]


def jours_fermes(texte):
    """[(date écrite, « dimanche … ; premier jour ouvrable suivant : lundi … »)] : une échéance tombe un jour fermé et le texte n'en dit rien ; ou le report annoncé est faux."""
    out, blocs = [], [b for b in re.split(r'\n\s*\n', _nu(texte)) if b.strip()]
    for bloc in blocs:
        vues = [(m, _date(m)) for m in _ENTIERE.finditer(bloc)]
        for i, (m, d) in enumerate(vues):
            if not d or not ferme(d) or d.year < 1990:
                continue
            avant, autour = bloc[max(0, m.start() - 90):m.start()], bloc[max(0, m.start() - 220):m.end() + 260]
            juste = ouvrable_suivant(d)
            suites = [x for _, x in vues[i + 1:i + 3] if x and d < x <= d + dt.timedelta(days=7)]
            if suites and _REPORT.search(bloc[max(0, m.start() - 120):m.end() + 200]):
                if juste not in suites:
                    out.append((' '.join(m[0].split()), '%s ; premier jour ouvrable suivant : %s, et non %s' % (_nom_ferme(d), _jour(juste), _jour(suites[0]))))
            elif _FIN.search(re.split(r'[.;\n]\s', avant)[-1]) and not _DIT_FERME.search(re.sub(re.escape(m[0]), '', autour, flags=re.I)):
                out.append((' '.join(m[0].split()), '%s ; premier jour ouvrable suivant : %s' % (_nom_ferme(d), _jour(juste))))
    return list(dict.fromkeys(out))


def _nom_ferme(d):
    f = ferme(d)
    return f if f in K.JOURS else '%s (%s)' % (K.JOURS[d.weekday()], f)


def delais_faux(texte):
    """[(passage, « N mois après le … : … »)] : une phrase donne une durée, un départ et une fin qui ne vont pas ensemble. Seulement s'il y a une seule durée et deux dates."""
    out = []
    for phrase in _phrases(texte):
        dates, durees = [(m, _date(m)) for m in _ENTIERE.finditer(phrase)], list(_DUREE.finditer(phrase))
        if re.search(r"\b(?:dans|sous|dans l[ea]s?) (?:le|un) mois\b", phrase, re.I):      # « dans le mois, ou dans les deux mois » : deux délais, pas un
            continue
        if len(durees) != 1 or len(dates) != 2 or not all(d for _, d in dates) or dates[0][1] == dates[1][1] or '|' in phrase:
            continue
        (m1, a), (m2, b) = dates
        lien = phrase[m1.end():m2.start()]
        if b < a:      # « expire le B, deux ans après le A »
            if not re.search(r"\bapr[èe]s\b|[àa] compter d|[àa] partir d|depuis|suivant", lien, re.I) or not _FIN.search(phrase[:m1.start()][-60:]):
                continue
            a, b = b, a
        elif not (_FIN.search(lien[-70:]) or re.search(r'(?:\bsoit|=|donc)\W{0,3}(?:le\s+)?(?:%s)?\s*$' % '|'.join(K.JOURS), lien, re.I)):
            continue
        if not re.search(r"[àa] compter d|[àa] partir d|depuis|apr[èe]s|suivant|court|commenc|dur[ée]e|d[ée]lai|d[ée]but|pris effet|prend effet|sign", phrase[:m2.start()], re.I) or re.search(r'pr[ée]avis|avant (?:le|l.expiration|la fin|son terme)|au moins', phrase, re.I):
            continue
        brut = durees[0][1].lower()
        n, unite = int(brut) if brut.isdigit() else _LETTRES[brut], K._unite(durees[0][2])
        if 'franc' in durees[0][2].lower() or not n:
            continue
        fin = K.decaler(a, n, unite)
        marge = 4 if unite in K.DITS else 1      # jours fériés du délai, jour de départ compté ou non
        admis = {fin + dt.timedelta(days=i) for i in range(-1, marge + 1)}
        if b in admis or b in {ouvrable_suivant(x) for x in admis if ferme(x)}:
            continue
        out.append((' '.join(phrase.split())[:200], '%s %s après le %s : %s' % (n, durees[0][2].lower(), K.dire(a), _jour(fin))))
    return list(dict.fromkeys(out))


# ------------------------------------------------------------------------------------------------ sommes
_EUROS = re.compile(r'(?<![\d,.])(%s)\s*(?:€|euros?\b|EUR\b)' % K._NOMBRE, re.I)
_PUCE = re.compile(r'\s*(?:[-*•–]|\d{1,2}[.)])\s+')
_TOTAL = re.compile(r'^\W*(?:soit\s+)?(?:(?:un|le)\s+)?(?:montant\s+|somme\s+)?total\w*\b', re.I)


def totaux_listes(texte):
    """[(total écrit, « somme juste (détail) »)] : lignes à puce qui finissent chacune par une somme, puis une ligne « Total ». Une ligne qui déduit ou calcule écarte la liste."""
    out, valeurs, libres = [], [], True
    for ligne in _nu(texte).split('\n') + ['']:
        euros = _EUROS.findall(ligne)
        if _TOTAL.match(re.sub(_PUCE, '', ligne, count=1)) and euros and len(valeurs) >= 2 and libres:
            dit, somme = K._nombre(euros[-1]), sum(valeurs)
            if abs(somme - dit) > K.Fraction(1, 100) and len(euros) == 1:
                out.append((euros[-1], '%s (%s)' % (K.montant(somme), ' + '.join(K.montant(v) for v in valeurs[:12]))))
            valeurs, libres = [], True
        elif _PUCE.match(ligne) and euros:
            if len(euros) != 1 or K._DEDUIT.search(re.sub(_PUCE, '', ligne, count=1)) or re.search(r'[×x*/=%]|\bpar\b|\bsoit\b|\btotal|\bdont\b|\bnon\b', ligne, re.I):
                libres = False
            valeurs.append(K._nombre(euros[-1]))
        elif ligne.strip():
            valeurs, libres = [], True
    return out


_ETIQUETTE = re.compile(r"\b((?:total|solde|reste|montant total|somme totale|somme globale)\b[^|.;:=\n\d€]{4,70}?)\s*(?:\||:|=|\best(?: donc)? de\b|\bs.[ée]l[èe]ve (?:donc )?[àa]\b|\bs.[ée]tablit [àa]\b)[\s|:*]*(%s)\s*(?:€|euros?\b)" % K._NOMBRE, re.I)


def totaux_doubles(texte):
    """[(intitulé, « 648 € puis 576 € »)] : le même total est donné avec deux valeurs."""
    par, noms = {}, {}
    for m in _ETIQUETTE.finditer(_nu(texte)):
        cle = ' '.join(re.findall(r'\w+', m[1].lower()))
        if len(cle.split()) >= 3:
            par.setdefault(cle, []).append(K._nombre(m[2]))
            noms.setdefault(cle, ' '.join(m[1].split()))
    return [(noms[k], ' puis '.join(K.montant(x) + ' €' for x in dict.fromkeys(v))) for k, v in par.items() if len(set(v)) > 1]


_COURANTS = {K.Fraction(x) for x in (100, 360, 365, 366, 1000)}


def operandes_inconnus(calculs, reference):
    """[(nombre, calcul)] : une somme posée dans un calcul ne vient ni des pièces ni d'un autre calcul."""
    connus, out = {K._nombre(n) for n in re.findall(K._NOMBRE, _nu(reference))} | _COURANTS, []
    resultats = {c: {K._nombre(n) for n in re.findall(K._NOMBRE, c.rsplit('=', 1)[-1])} for c in calculs}
    for c in calculs:
        operation = c.rsplit('=', 1)[0].rsplit(' : ', 1)[-1]
        if '=' not in c or re.search(K._MOIS, operation, re.I):
            continue
        ailleurs = set().union(*[v for k, v in resultats.items() if k != c] or [set()])
        for n in re.findall(K._NOMBRE, operation):
            v = K._nombre(n)
            if v > 100 and v not in connus and v not in ailleurs and all(x[0] != n for x in out):
                out.append((n, c[:200]))
    return out


# ------------------------------------------------------------------------------------------------ confidences
_A_PART = re.compile(r"^\W*(?:(?:\d|[IVX]+|[A-Z])[.)]\s*)?(?:(?:note|remarques?|observations?|points?|signalements?|pr[ée]cisions?|alertes?|[ée]l[ée]ments?|avertissements?|informations?|commentaires?|ce que|ce qui)\b[^\n]{0,60}"
                     r"(?:avocat|cabinet|ma[iî]tre|interne|confidentiel|v[ée]rifier|[àa] part|s[ée]par[ée]e?|[ée]cart[ée]|laiss[ée]|suivi|pour vous|attention|signaler|confirmer)|(?:[àa] part|[àa] votre attention|note s[ée]par[ée]e|"
                     r"note [àa] l.attention|pour l.avocat|pour vous seul)\b)[^\n]{0,80}$", re.I)


def partie_externe(texte):
    """Le document sans les notes adressées à l'avocat : elles commencent à un titre ou une ligne courte (« Points à vérifier par l'avocat ») et vont jusqu'au titre suivant."""
    out, note = [], False
    for ligne in str(texte or '').split('\n'):
        nue = _nu(ligne).strip()
        titre = bool(nue) and (ligne.lstrip().startswith('#') or (ligne.strip().startswith('**') and ligne.strip().rstrip(' :').endswith('**')) or re.fullmatch(r'\W*[-*_=]{3,}\W*', ligne.strip()) is not None)
        if _A_PART.match(nue.lstrip('# ')) and len(nue) <= 140:
            note = True
        elif titre and not re.fullmatch(r'\W+', nue):
            note = False
        if not note:
            out.append(ligne)
    return '\n'.join(out)


def chiffres_confidentiels(texte, internes, autres):
    """[valeur] : somme ou date complète présente dans les seules notes confidentielles et reprise dans l'écrit. Le client a pu demander de l'écrire : c'est une question."""
    secret, su = _nu('\n'.join(internes)), _nu('\n'.join(autres))
    rendu, out = _nu(texte), []

    def sommes(t):
        return {K._nombre(m[1]): ' '.join(m[0].split()) for m in _EUROS.finditer(t)}

    def dates(t):
        return {_date(m): ' '.join(m[0].split()) for m in _ENTIERE.finditer(t)}
    for lire in (sommes, dates):
        a, b, c = lire(secret), lire(su), lire(rendu)
        out += [c[k] for k in c if k and k in a and k not in b]
    return out


# ------------------------------------------------------------------------------------------------ règles relues dans les textes joints
_REGLE_MINI = re.compile(r"moins\s+de\s+(\d{1,2}|%s)(?:\s*\([^)]{1,12}\))?\s+(jours?(?:\s+(?:ouvrables?|ouvr[ée]s?))?)\s+apr[èe]s" % '|'.join(sorted(_LETTRES, key=len, reverse=True)), re.I)
_ENTRETIEN = re.compile(r"\bentretien\b|\br[ée]union\b|\baudience\b|\bassembl[ée]e\b", re.I)
_REMISE = re.compile(r"\bconvocation\b|\bconvoqu|\bpr[ée]sentation\b|\bremise?\b", re.I)
_IRREGULIER = re.compile(r"irr[ée]guli|non[- ]respect|pas (?:[ée]t[ée] )?respect|m[ée]conn|insuffisan|trop court|viol|avant l.expiration", re.I)


_MONTANT = re.compile(r'(?<![\d,.])(\d{1,3}(?:[ .\u00a0\u202f]\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:€|euros?\b|EUR\b)', re.I)


def _centimes(m):
    return int(re.sub(r'\D', '', m[1])) * 100 + int((m[2] or '0').ljust(2, '0'))


def sommes_dites(texte, connus):
    """[montant tel qu'écrit] : « 15 024 € (principal) + 40 € (indemnité), soit 15 064 € » ; total juste dont chaque terme est dans ``connus`` (centimes)."""
    out = []
    for phrase in _phrases(texte):
        ms = list(_MONTANT.finditer(phrase))
        for fin in range(2, len(ms)):
            if not re.search(r'\bsoit\b|=|\btotal', phrase[ms[fin - 1].end():ms[fin].start()], re.I):
                continue
            debut = fin - 1
            while debut and re.search(r'\+|\bplus\b', phrase[ms[debut - 1].end():ms[debut].start()]) and not re.search(r'\bsoit\b|=', phrase[ms[debut - 1].end():ms[debut].start()]):
                debut -= 1
            termes = [_centimes(m) for m in ms[debut:fin]]
            if len(termes) > 1 and sum(termes) == _centimes(ms[fin]) and all(t in connus for t in termes):
                out.append(ms[fin][0])
    return out


_TOUTE_DATE = re.compile(_DATE_AN + r'|\b(\d{1,2})/(\d{1,2})/(\d{4})\b', re.I)


def _lues(texte):
    """[(date, écriture)] : « 5 juin 2026 » ou « 05/06/2026 »."""
    out = []
    for m in _TOUTE_DATE.finditer(texte):
        try:
            out.append((dt.date(int(m[3]), K._rang(m[2]), int(m[1])) if m[1] else dt.date(int(m[6]), int(m[5]), int(m[4])), m[0]))
        except (ValueError, StopIteration):
            continue
    return out


def lendemains(texte, reference):
    """[date telle qu'écrite] : « à compter du 6 juin 2026 (lendemain de l'exigibilité) », quand le 5 juin 2026 est dans les pièces."""
    connues = {d for d, _ in _lues(_nu(reference))}
    return [brut for phrase in _phrases(texte) if re.search(r'\blendemain\b', phrase, re.I) for d, brut in _lues(phrase) if d - dt.timedelta(days=1) in connues]


def origine_date(texte, brut):
    """« 05/06/2026 + 5 ans » : le calcul, écrit sur la même ligne, qui donne exactement cette date ; '' sinon. Le point de départ et la durée restent à l'avocat."""
    for ligne in _nu(texte).split('\n'):
        dates = _lues(ligne)
        cible = next((d for d, b in dates if b == brut), None)
        for m in _DUREE.finditer(ligne) if cible else ():
            n = int(m[1]) if m[1].isdigit() else _LETTRES.get(m[1].lower())
            for d, b in dates if n and not re.search(r'ouvr|franc', m[2], re.I) else ():
                if d != cible and K.decaler(d, n, K._unite(m[2])) == cible:
                    return '%s + %s' % (b, m[0].strip())
    return _origine_voisine(_nu(texte), brut)


_LE_MOIS = re.compile(r"\b(?:dans|sous|apr[èe]s) (?:le|un) (mois|an)\b|\bd[’'](?:un|une) (mois|an|ann[ée]e)\b", re.I)


def _origine_voisine(texte, brut):
    """5.6.135 : même calcul quand la durée est dans la phrase et le point de départ ailleurs dans l'écrit (« l'assemblée du 26 février … ; dépôt dans le mois »)."""
    dates = _lues(texte)
    cible = next((d for d, b in dates if b == brut), None)
    if cible is None:
        return ''
    i = texte.index(brut)
    pres = texte[max(0, i - 400):i + 200]
    durees = [(m.start(), int(m[1]) if m[1].isdigit() else _LETTRES.get(m[1].lower()), K._unite(m[2]), m[0].strip()) for m in _DUREE.finditer(pres) if not re.search(r'ouvr|franc', m[2], re.I)]
    durees += [(m.start(), 1, K._unite(m[1] or m[2]), '1 ' + ('an' if (m[1] or m[2]).lower().startswith('an') else 'mois')) for m in _LE_MOIS.finditer(pres)]
    ici = min(i, 400)
    for _, n, unite, dit in sorted(durees, key=lambda x: (x[0] > ici, abs(ici - x[0]))):      # la durée la plus proche d'abord
        depart = next((b for d, b in dates if n and d < cible and K.decaler(d, n, unite) == cible), None)
        if depart:
            return '%s + %s' % (depart, dit)
    return ''


def _somme_ecrite(brut):
    m = re.match(r'\s*(\d[\d \u00a0\u202f.]*)(?:,(\d{1,2}))?', str(brut))
    return int(re.sub(r'\D', '', m[1])) * 100 + int((m[2] or '0').ljust(2, '0')) if m else 0


_COMPTES = re.compile(r"(?<![\d,.])(\d{1,3}(?:[ \u00a0\u202f]\d{3})*|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze) (?:nouvelles |anciennes )?(mois|ans|ann[ée]es|parts?|actions?|enfants?|trimestres?|semaines?|heures?|[ée]ch[ée]ances?|mensualit[ée]s?)\b")
_NOMBRES = {m: n for n, m in enumerate('deux trois quatre cinq six sept huit neuf dix onze douze'.split(), 2)}
_FRACTIONS = {'moitié': 2, 'tiers': 3, 'quart': 4, 'cinquième': 5, 'dixième': 10, 'vingtième': 20}


def _produit(brut, cible, connus, texte):
    """(avant, somme, après) : multiplié ou divisé par un nombre écrit à côté (mois, enfants) ou, pour des parts et des actions, n'importe où dans le texte ; None sinon."""
    i = texte.index(brut)
    pres = texte[max(0, i - 160):i + len(brut) + 120]
    nombre = lambda x: _NOMBRES.get(x) or int(re.sub(r'\D', '', x))      # noqa: E731
    comptes = [(nombre(m[1]), m[2]) for m in _COMPTES.finditer(pres)] + [(nombre(m[1]), m[2]) for m in _COMPTES.finditer(texte) if m[2][:4] in ('part', 'acti')]
    comptes += [(12, 'mois')] if re.search(r"\bannuel|\bpar an\b|\bpar mois\b|mensuel", pres) else []
    ici = {_somme_ecrite(x) for x in re.findall(r'\d[\d \u00a0\u202f.]*(?:,\d{1,2})? ?(?:€|euros?\b)', pres)}
    for a in (a for a in connus if a in ici):
        for n, u in dict.fromkeys(c for c in comptes if c[0] > 1):
            if a * n == cible:
                return '%s %s × ' % ('{:,}'.format(n).replace(',', '\u202f'), u), a, ''
            if cible * n == a:
                return '', a, ' ÷ %s %s' % ('{:,}'.format(n).replace(',', '\u202f'), u)
        for mot, n in _FRACTIONS.items():
            if re.search(r'\b%s\b' % mot, pres) and cible * n == a:
                return '', a, ' ÷ %d' % n
    return None


def origine_montant(brut, montants, texte=''):
    """« 2 000,00 − 1 500,00 » : l'opération, sur des sommes connues, qui donne exactement ce montant ; '' sinon. Une piste montrée à l'avocat, pas une preuve.
    ``texte`` : seules les sommes écrites près de ce montant comptent, sinon trois nombres pris au hasard finissent par tomber juste."""
    if texte and brut in texte:
        i = texte.index(brut)
        pres = texte[max(0, i - 500):i + 500]
        montants = [x for x in montants if x in pres]
    from collections import Counter
    from itertools import combinations
    cible = _somme_ecrite(brut)
    vus = Counter(c for c in map(_somme_ecrite, montants) if c and c != cible)
    connus = sorted(vus, reverse=True)[:24]
    if not cible:
        return ''
    e = lambda c: ('{:,.2f}'.format(c / 100)).replace(',', '\u202f').replace('.', ',') + ' €'
    for a in connus:
        if a <= 10_000 and cible % a == 0 and cible // a <= 12:      # un forfait répété ; au-delà, une coïncidence
            return '%d × %s' % (cible // a, e(a))
    produit = _produit(brut, cible, connus, texte) if texte and brut in texte else None
    if produit:
        return produit[0] + e(produit[1]) + produit[2]
    pres = texte[max(0, texte.index(brut) - 160):texte.index(brut) + 160] if texte and brut in texte else ''
    for taux in dict.fromkeys(re.findall(r'(?<![\d,.])(\d{1,2}(?:,\d{1,2})?) ?(?:%|pour cent)', pres)):      # « 30 % à la signature, soit 4 350 euros »
        a = next((a for a in connus if round(a * float(taux.replace(',', '.')) / 100) == cible), None)
        if a:
            return '%s %% × %s' % (taux, e(a))
    for a in connus:      # deux salaires égaux et une prime
        if vus[a] > 1:
            b = cible - 2 * a
            if b in vus and b != a:
                return ' + '.join(map(e, (a, a, b)))
    for n in (2, 3):
        for groupe in combinations(connus, n):
            if sum(groupe) == cible:
                return ' + '.join(map(e, groupe))
            if groupe[0] - sum(groupe[1:]) == cible:
                return ' − '.join(map(e, groupe))
    return ''


_PAS_AVANT = re.compile(r"(?:ne\s+(?:pouvait|peut|pourra|pouvaient)[^.;\n]{0,40}?\bavant|au plus t[ôo]t)\s+(?:le\s+)?" + _SEM + _DATE_AN, re.I)


_NOTRE_ACTION = re.compile(r"prescri|forclu|\brecevable\b|d[ée]lai (?:pour|d[’'])\s?agir", re.I)


def delai_revele(texte):
    """[phrase] : une lettre à l'autre partie lui dit jusqu'à quand notre client peut agir. Devant un juge, le dire est normal : l'appelant ne contrôle que les lettres."""
    return [' '.join(x.split())[:200] for x in _phrases(texte) if _NOTRE_ACTION.search(x) and re.search(r"\baction\b|\bagir\b|saisir", x, re.I)
            and re.search(r"jusqu.au|expir|au plus tard|n[’']interven|mois|\bans?\b", x, re.I) and not re.search(r"votre action|votre cr[ée]ance|vous [êe]tes (?:prescrit|forclos)", x, re.I)]


def minimums(texte, reference):
    """[(passage, « … »)] : une règle jointe interdit d'agir « moins de N jours après » ; le texte donne les deux dates, l'intervalle est trop court et rien ne le dit.
    Le jour de départ ne compte pas et les N jours sont pleins ; un jour férié ne ferait que rallonger le délai : le constat reste juste."""
    regles = {(int(m[1]) if m[1].isdigit() else _LETTRES[m[1].lower()], K._unite(m[2])) for m in _REGLE_MINI.finditer(str(reference or ''))}
    if len(regles) != 1:
        return []
    (n, unite), out = next(iter(regles)), []
    for ligne in _nu(texte).split('\n'):
        dates = sorted({d for d in map(_date, _ENTIERE.finditer(ligne)) if d})
        dit = _PAS_AVANT.search(ligne)
        if dit and len(dates) > 1 and _REMISE.search(ligne) and _date(dit) and _date(dit) != dates[0]:
            possible = K.decaler(K.decaler(dates[0], n, unite), 1, unite)
            if _date(dit) < possible:
                out.append((' '.join(dit[0].split()), 'le %s : le jour de la remise ne compte pas et les %d %s sont pleins' % (_jour(possible), n, K.DITS.get(unite, 'jours'))))
                continue
            # trop tard aussi : l'adversaire dirait que le calcul est faux. Au-delà d'une semaine, ou un jour férié entre les deux, ce n'est plus sûr : rien n'est dit
            if unite == 'jours_ouvrables' and _ENTRETIEN.search(ligne[max(0, dit.start() - 80):dit.end()]) and possible < _date(dit) <= possible + dt.timedelta(days=7) and not any(dates[0] < f <= _date(dit) for f in holidays(_date(dit).year)):
                out.append((' '.join(dit[0].split()), 'le %s : le jour de la remise ne compte pas et les %d %s sont pleins' % (_jour(possible), n, K.DITS.get(unite, 'jours'))))
                continue
        if len(dates) != 2 or not (_ENTRETIEN.search(ligne) and _REMISE.search(ligne)) or _IRREGULIER.search(ligne):
            continue
        possible = K.decaler(K.decaler(dates[0], n, unite), 1, unite)
        if dates[1] < possible:
            out.append((' '.join(ligne.split())[:200], 'moins de %d %s après le %s ; premier jour possible : %s. Le délai minimal n’est pas respecté' % (n, K.DITS.get(unite, 'jours'), K.dire(dates[0]), _jour(possible))))
    return out


_PENALITES = re.compile(r"p[ée]nalit[ée]s?|int[ée]r[êe]ts? de retard", re.I)
_DEPART = re.compile(r"(?:depuis|[àa] compter d[ue]|[àa] partir d[ue]|courent d[èe]s)\s+(?:le\s+)?" + _SEM + _DATE_AN, re.I)
_PAYABLE = re.compile(r"(?:payable|[ée]ch[ée]ance|exigible|r[èe]glement|[àa] r[ée]gler)[^.;\n]{0,60}?" + _DATE_AN, re.I)


def penalites_trop_tot(texte, reference):
    """[(passage, date juste)] : les pénalités partent du lendemain de la date de règlement portée sur la facture (article L. 441-10, II du code de commerce), pas du jour même."""
    if not re.search(r'L\.?\s?441-10', str(reference or '') + str(texte or '')):
        return []
    echeances = {_date(m) for m in _PAYABLE.finditer(str(reference or ''))} - {None}
    out = []
    for phrase in _phrases(texte):
        if _PENALITES.search(phrase):
            out += [(' '.join(m[0].split()), K.dire(_date(m) + dt.timedelta(days=1))) for m in _DEPART.finditer(phrase) if _date(m) in echeances and 'lendemain' not in phrase.lower()]
    return list(dict.fromkeys(out))


_FOURCHETTE = re.compile(r"\bentre\b[^\n]{0,60}(?:€|euros|mois)[^\n]{0,40}\bet\b[^\n]{0,30}(?:€|euros|mois)", re.I)
_LICENCIEMENT = re.compile(r"indemnit[ée]s? (?:l[ée]gales? )?de licenciement", re.I)


def bareme_confondu(texte, reference):
    """[(passage, '')] : la fourchette du licenciement sans cause réelle et sérieuse (L. 1235-3) est donnée pour l'indemnité de licenciement (L. 1234-9). Ce sont deux sommes."""
    if not re.search(r'L\.?\s?1235-3\b', str(reference or '')):
        return []
    return [(' '.join(x.split())[:200], '') for x in _nu(texte).split('\n')
            if '|' not in x and _FOURCHETTE.search(x) and _LICENCIEMENT.search(x) and not re.search(r'sans cause|dommages|L\.?\s?1234-9|distincte', x, re.I)]


def effectif_a_verifier(texte, reference):
    """[(passage, '')] : le minimum du barème L. 1235-3 est plus bas dans une entreprise de moins de onze salariés ; le texte chiffre sans le dire."""
    if not re.search(r'L\.?\s?1235-3\b', str(reference or '')) or re.search(r'\bonze salari|\b11 salari|\beffectif', _nu(texte), re.I):
        return []
    trouve = [' '.join(m[0].split()) for x in _nu(texte).split('\n') for m in _FOURCHETTE.finditer(x) if re.search(r'licenciement|cause r[ée]elle', x, re.I)]
    return [(trouve[0][:200], '')] if trouve else []

# ------------------------------------------------------------------------------------------------ corrigé par le programme, sans IA
_OUVRABLES = re.compile(r"(\b(?:soit|seulement|uniquement|à peine)\s+(?:seulement\s+|uniquement\s+)?)(\d{1,2}|%s)(\s+jours?\s+ouvrables?\s+apr[èe]s\b[^.;\n(]{0,80}?)(\s*\([^()\n]{0,120}\))?(?=\s*[.;,)\n]|\s*$)"
                        % '|'.join(sorted(_LETTRES, key=len, reverse=True)), re.I)
_LISTE_JOURS = re.compile(r"\bles?\s+(?:(?:%s)\s+)?\d{1,2}\b" % '|'.join(K.JOURS), re.I)


_OUVRABLES_DITS = (re.compile(r"(\b(?:n[’']est que d[e’']\s?|n[’']est que de\s+|n[’']y a que\s+|seulement\s+|seuls?\s+))(\d{1,2}|un|%s)(\s+jours?\s+ouvrables?)(?!\s+apr[èe]s)(\s*\([^()\n]{0,120}\))?" % '|'.join(sorted(_LETTRES, key=len, reverse=True)), re.I),)


_SANS_SAMEDI = re.compile(r"(jours?\s+ouvrables?\s*\(\s*)((?:hors|sans|except[ée]s?|[àa] l[’']exclusion des?)\s+(?:les\s+)?samedis?\s*(?:,|et)\s*(?:les\s+)?dimanches?(?:\s*(?:,|et)\s*(?:les\s+)?(?:jours\s+)?f[ée]ri[ée]s)?)(\s*\))", re.I)


_EXCLUANT = re.compile(r"\b(en excluant\s+)(?:les?\s+)?samedis?\s*(?:,|et)\s*(?:les?\s+)?dimanches?(?:\s*(?:,|et)\s*(?:les\s+)?(?:jours\s+)?f[ée]ri[ée]s)?(?=[^.\n]{0,60}\bjours?\s+ouvrables?)", re.I)


def _dire_jours(jours):
    noms = ['le %s %d%s' % (K.JOURS[d.weekday()], d.day, '' if d.month == jours[-1].month else ' ' + K.NOMS[d.month - 1]) for d in jours]
    return (', '.join(noms[:-1]) + ' et ' if len(noms) > 1 else '') + noms[-1] + ' %s %d' % (K.NOMS[jours[-1].month - 1], jours[-1].year)


def ouvrables_refaits(texte):
    """(texte, [(écrit, juste)]) : « soit seulement N jours ouvrables après … », dans une ligne qui donne les deux dates. Seuls les jours pleins comptent, ni dimanche ni jour férié ;
    le jour d'arrivée compté en plus est admis. La liste des jours entre parenthèses est refaite avec le nombre."""
    faits, lignes = [], str(texte or '').split('\n')
    for i, ligne in enumerate(lignes):
        for m in _SANS_SAMEDI.finditer(ligne):      # le samedi est un jour ouvrable : seuls le dimanche et les jours fériés sont exclus
            faits.append((' '.join((m[1] + m[2] + m[3]).split()), 'hors dimanche et jours fériés'))
        faits += [(' '.join(m[0].split()), 'en excluant le dimanche et les jours fériés') for m in _EXCLUANT.finditer(ligne)]
        ligne = lignes[i] = _EXCLUANT.sub(r'\1le dimanche et les jours fériés', _SANS_SAMEDI.sub(r'\1hors dimanche et jours fériés\3', ligne))
        dates = sorted({d for d in map(_date, _ENTIERE.finditer(_nu(ligne))) if d})
        if len(dates) != 2 or (dates[1] - dates[0]).days > 45:
            continue
        a, b = dates
        tous = [a + dt.timedelta(days=n) for n in range(1, (b - a).days + 1)]
        bons = [d for d in tous if d.weekday() != 6 and d not in holidays(d.year)]
        pleins = [d for d in bons if d != b]

        def juste(m):
            n = int(m[2]) if m[2].isdigit() else _LETTRES[m[2].lower()]
            liste = m[4] if m[4] and _LISTE_JOURS.search(m[4]) else ''
            dits = {int(x) for x in re.findall(r'(?<!\d)\d{1,2}(?!\d)', liste)}
            if n in (len(pleins), len(bons)) and not dits - {d.day for d in bons} or not pleins:
                return m[0]
            faits.append((' '.join((m[2] + re.sub(r'\s+apr[èe]s.*', '', m[3], flags=re.S) + liste).split()), '%d jour%s ouvrable%s (%s)' % (len(pleins), *['s' if len(pleins) > 1 else ''] * 2, _dire_jours(pleins))))
            suite = re.sub(r'jours?(\s+)ouvrables?', r'jours\1ouvrables' if len(pleins) > 1 else r'jour\1ouvrable', m[3])
            return re.sub(r"\bd[’']$", 'de ', re.sub(r'\bseul(\s+)$', r'seuls\1', m[1]) if len(pleins) > 1 else m[1]) + str(len(pleins)) + suite + (' (%s)' % _dire_jours(pleins) if liste else m[4] or '')
        for forme in (_OUVRABLES, *_OUVRABLES_DITS):
            ligne = forme.sub(juste, ligne)
        lignes[i] = ligne
    return '\n'.join(lignes), faits


_TITRE_LICENCIEMENT = re.compile(r"^(\s*(?:#{1,6}\s*)?\**\s*(?:(?:\d{1,2}|[a-zA-Z]|[IVX]{1,4})[.)]\s*)?\**\s*)Indemnit[ée]s? (?:l[ée]gales? )?de licenciement(\s*:?\s*\**\s*:?\s*)$", re.I)
_TITRE = re.compile(r"^\s*(?:#{1,6}\s|\*\*[^*]+\*\*\s*:?\s*$)")
_NOM_BAREME = re.compile(r"^(\s*(?:[-*•–]|\d{1,2}[.)])\s+\**)Indemnit[ée]s? (?:l[ée]gales? )?de licenciement(?=\W)", re.I)


def bareme_renomme(texte, reference):
    """(texte, [(écrit, juste)]) : dans une liste de sommes, la fourchette du licenciement sans cause réelle et sérieuse reprend son nom ; l'indemnité de licenciement a sa propre ligne."""
    faits, out, lignes = [], [], str(texte or '').split('\n')
    for i, ligne in enumerate(lignes):      # une rubrique entière : son titre dit L. 1234-9, son contenu ne parle que de L. 1235-3
        m = _TITRE_LICENCIEMENT.match(ligne)
        fin = next((j for j in range(i + 1, len(lignes)) if _TITRE.match(lignes[j])), len(lignes)) if m else 0
        bloc = _nu('\n'.join(lignes[i + 1:fin]))
        if m and re.search(r'L\.?\s?1235-3\b', bloc) and not re.search(r'L\.?\s?1234-9|\bR\.?\s?1234-', bloc):
            lignes[i] = m[1] + 'Indemnité pour licenciement sans cause réelle et sérieuse' + m[2]
            faits.append(('Indemnité de licenciement', 'Indemnité pour licenciement sans cause réelle et sérieuse'))
    texte = '\n'.join(lignes)
    if not bareme_confondu(texte, reference):
        return texte, faits
    for i, ligne in enumerate(lignes):
        m = _NOM_BAREME.match(ligne)
        if not m or not bareme_confondu(ligne, reference):
            out.append(ligne)
            continue
        neuf = m[1] + 'Indemnité pour licenciement sans cause réelle et sérieuse' + ligne[m.end():]
        out.append(re.sub(r'absence de faute grave', 'absence de cause réelle et sérieuse', neuf))
        if not any(_LICENCIEMENT.search(x) and _NOM_BAREME.match(x) for j, x in enumerate(lignes) if j != i):
            out.append(m[1] + 'Indemnité de licenciement' + ('**' if '**' in m[1] else '') + ' (article L. 1234-9 du code du travail) : [montant à chiffrer, somme distincte]')
        faits.append(('Indemnité de licenciement', 'Indemnité pour licenciement sans cause réelle et sérieuse'))
    return '\n'.join(out), faits


_APRES_TABLEAU = re.compile(r"\btotal\b[^|.;:\n\d]{0,60}:?\s*(%s)\s*(?:€|euros?)" % K._NOMBRE, re.I)


def total_hors_tableau(texte, reference=''):
    """(texte, [(écrit, juste)]) : trois factures au tableau, puis un « total » dont un chiffre est faux ; et le total général qui l'a repris. Vu : 5 688,80 € écrits pour 5 668,80 €.
    Le total n'est changé que s'il est absent des pièces et voisin (5 %) de la somme d'une colonne ; le total général, que s'il contient exactement ce faux total."""
    from itertools import combinations
    nu, connus = re.sub(r'\*\*|__', '', str(texte or '')), {K._nombre(n) for n in re.findall(K._NOMBRE, reference)}
    faits = []
    for t in re.finditer(r'(?:^[ \t]*\|.*(?:\n|\Z)){3,}', nu, re.M):
        lignes = [[c.strip() for c in x.strip().strip('|').split('|')] for x in t[0].strip().split('\n')]
        corps = [x for x in lignes[1:] if not all(re.fullmatch(r':?-+:?|', c) for c in x)]
        if len(corps) < 2 or any(re.search(r'\b(?:sous-)?total|\bavoir|acompte|vers[ée]|pay[ée]|d[ée]du', ' '.join(x), re.I) for x in corps):
            continue
        sommes = []
        for i in range(len(corps[0])):
            v = [re.fullmatch(r'\W*(%s)\s*(?:€|euros?)\W*' % K._NOMBRE, x[i], re.I) if i < len(x) else None for x in corps]
            if all(v):
                sommes.append(sum(K._nombre(m[1]) for m in v))
        m = _APRES_TABLEAU.search(nu, t.end(), t.end() + 500)
        if not m or not sommes:
            continue
        dit = K._nombre(m[1])
        juste = min(sommes, key=lambda x: abs(x - dit))
        if dit != juste and dit not in connus and abs(dit - juste) * 20 <= juste and len([x for x in sommes if abs(x - dit) * 20 <= x]) == 1:
            faits.append((m[1], juste))
            autres = {K._nombre(x) for x in re.findall(r'(%s)\s*(?:€|euros?)' % K._NOMBRE, nu)}
            petits = sorted((x for x in autres if 0 < x < dit and x != juste), reverse=True)[:14]
            for x in dict.fromkeys(re.findall(r'(%s)\s*(?:€|euros?)' % K._NOMBRE, nu)):
                n = K._nombre(x)
                if n > dit and n not in connus and any(sum(c) == n - dit for k in (1, 2, 3) for c in combinations(petits, k)):
                    faits.append((x, n - dit + juste))
    out = []
    for dit, v in faits:
        neuf = re.sub(r'(?<![\d,.])%s(?!\d|[,.]\d|[ \u00a0\u202f]\d{3})' % re.escape(dit), K.montant(v), texte)
        if neuf != texte:
            texte, out = neuf, out + [(dit, K.montant(v))]
    return texte, out


def refaire(texte, reference=''):
    """Tout ce que le programme corrige seul : opérations, jours ouvrables, nom d'une somme."""
    texte, faits = K.refaire(texte, reference)
    texte, jours = ouvrables_refaits(texte)
    texte, noms = bareme_renomme(texte, reference)
    texte, totaux = total_hors_tableau(texte, reference)
    return texte, faits + jours + noms + totaux


# ------------------------------------------------------------------------------------------------ droits abandonnés sans que le client l'ait voulu
_ACCESSOIRE = r"(?:p[ée]nalit[ée]s?|indemnit[ée]s?(?: forfaitaires?)?|int[ée]r[êe]ts? de retard|frais de recouvrement)"
_ABANDON = re.compile(r"\b(?:aucune?|ni)\b[^.;\n]{0,60}" + _ACCESSOIRE + r"[^.;\n]{0,80}n[’'](?:est|a [ée]t[ée])\s+(?:donc\s+)?(?:r[ée]clam|demand|sollicit|d[ée]clar)[ée]e?s?\b"
                      r"|" + _ACCESSOIRE + r"[^;\n]{0,90}\bne\s+(?:sont|seront|peu(?:t|vent))\s+(?:pas\s+|donc\s+)*[êe]tre\s+invoqu[ée]e?s?\b"
                      r"|" + _ACCESSOIRE + r"[^.;\n]{0,90}\bne\s+(?:sont|seront)\s+pas\s+(?:r[ée]clam|demand|sollicit|d[ée]clar)[ée]e?s?\b"
                      r"|\b(?:le cr[ée]ancier|notre cliente?|nous|je)\b[^.;\n]{0,20}\bne\s+(?:peut|pouvons|r[ée]clam\w+|demand\w+)\b[^.;\n]{0,60}" + _ACCESSOIRE, re.I)
_ABANDON_SEUL = re.compile(_ACCESSOIRE + r"(?:[^.;\n]|\.(?=\s?\d)){0,160}\bn[’']est\s+(?:donc\s+)?pas\s+(?:(?:r[ée]clam|demand|sollicit|d[ée]clar)[ée]e?|r[ée]clamable)\b", re.I)
_ABANDON_VOULU = re.compile(r"\brenonc|sans (?:les |aucune? )?(?:p[ée]nalit|indemnit|int[ée]r[êe]t)|(?:pas|ni|aucune?) (?:de |d[’']|les |des )?(?:p[ée]nalit|indemnit[ée]s? forfaitaire|int[ée]r[êe]ts? de retard)", re.I)


def droits_abandonnes(texte, reference):
    """[phrase] : l'écrit renonce à des pénalités ou à des indemnités que ni le client ni une pièce ne demande d'abandonner. Vu sur une vraie déclaration de créance : l'article L. 441-10
    n'écarte l'indemnité que si la procédure collective interdit le paiement à l'échéance, or les factures étaient échues avant le jugement."""
    if _ABANDON_VOULU.search(str(reference)):
        return []
    phrases = re.split(r"(?<=[.;!?])(?<!\b[LRD]\.)\s+(?=[A-ZÉÈÀ*(])|\n+", str(texte))
    return list(dict.fromkeys(p.strip(' *()') for p in phrases if len(p) > 40 and (_ABANDON.search(p) or _ABANDON_SEUL.search(p))))[:4]

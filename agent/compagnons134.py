"""5.6.134 : une somme due et oubliée est signalée, puis réclamée.

Vu sur de vrais projets : la lettre qui conteste un licenciement demandait le préavis et les dommages-intérêts, jamais l'indemnité légale de licenciement ; la mise en demeure laissait
« à déterminer » une indemnité que le décret fixe à 40 euros. L'IA n'y était pour rien : elle n'avait pas lu l'article qui donne la somme. Trois remèdes :

* ``completer`` : un article qui renvoie à un autre ne se lit pas seul. Les textes compagnons sont lus à la source, comme les autres ;
* ``dus`` : quand les pièces suffisent, la somme est calculée avant la rédaction et remise à l'IA avec les autres calculs ;
* ``oublis`` : le programme compare le projet aux textes lus. Sans le texte sous les yeux, il ne dit rien.
"""
from __future__ import annotations

import datetime as dt
import re
from fractions import Fraction

from . import calculs133 as K, verifs134 as V

_TRAVAIL, _COMMERCE = 'du code du travail', 'du code de commerce'
_RUPTURE = ('L. 1234-9', 'R. 1234-1', 'R. 1234-2', 'L. 1234-5')
# (article lu, code, textes sans lesquels il ne donne pas la somme)
COMPAGNONS = (('L1235-3', _TRAVAIL, _RUPTURE), ('L1237-13', _TRAVAIL, ('L. 1237-14', 'R. 1234-1', 'R. 1234-2', 'R. 1234-4')), ('L1234-1', _TRAVAIL, _RUPTURE), ('L441-10', _COMMERCE, ('D. 441-5',)))


def manquants(droit):
    """Références des textes compagnons qui n'ont pas encore été lus."""
    from .citations134 import non_lues
    lus = ' '.join(re.sub(r'[\s.]', '', '%s %s' % (d.get('reference') or '', d.get('titre') or '')) + ' ' for d in droit)
    voulus = list(dict.fromkeys('article %s %s' % (x, code) for tete, code, suite in COMPAGNONS if re.search(re.escape(tete) + r'(?![\d-])', lus) for x in suite))
    return non_lues('\n'.join(x + '.' for x in voulus), droit) if voulus else []


def completer(droit, lire, place):
    """Les textes lus, puis leurs compagnons tant qu'il reste de la place. ``lire(références, déjà lus)`` : même lecture à la source que pour un texte cité."""
    refs = manquants(droit)
    out = list(droit)
    for d in lire(refs, len(droit)) if refs else ():
        if len(d['texte']) <= place:
            place -= len(d['texte'])
            out.append({**d, 'id': 'D%d' % (len(out) + 1)})
    return out


# ------------------------------------------------------------------------------------------------ sommes oubliées
_NOUS_DEMANDONS = re.compile(r"\b(?:je|nous)\s+(?:vous\s+)?(?:contest|r[ée]clam|sollicit|demand|mets\b|mettons\b)", re.I)
_INDEMNITE = re.compile(r"indemnit[ée]s? (?:l[ée]gales?|conventionnelles?) de licenciement|L\.?\s?1234-9|R\.?\s?1234-[12](?!\d)", re.I)
_NOM_SEUL = re.compile(r"indemnit[ée]s? de licenciement\b(?! sans)[^\n]{0,60}", re.I)
_BAREME = re.compile(r"sans cause|L\.?\s?1235-3|\bminim|\bmaxim", re.I)
_PREAVIS = re.compile(r"pr[ée]avis[\s\S]{0,200}?(?:€|euros)|(?:€|euros)[^\n]{0,80}pr[ée]avis", re.I)
_CONGES = re.compile(r"cong[ée]s? pay[ée]s?[^\n]{0,80}pr[ée]avis|pr[ée]avis[\s\S]{0,200}?cong[ée]s? pay[ée]s?|cong[ée]s? pay[ée]s? (?:aff[ée]rents?|correspondants?|y\b)", re.I)
_CREANCE = re.compile(r"d[ée]claration de cr[ée]ance|mise? en demeure|mettons en demeure", re.I)
_FORFAIT = re.compile(r"indemnit[ée]s? forfaitaires?|frais de recouvrement", re.I)


def _lu(reference, article):
    return re.search(r'\b%s\.?\s?%s(?![\d-])' % (article[0], re.escape(article[1:])), str(reference))


def _mois_complets(debut, fin):
    n = (fin.year - debut.year) * 12 + fin.month - debut.month
    return n - (K.decaler(debut, n, 'mois') > fin)


def _preavis_legal(mois):
    """Mois de préavis de l'article L. 1234-1 ; avant six mois d'ancienneté, il ne dépend pas de la loi."""
    return 2 if mois >= 24 else 1 if mois >= 6 else 0


def _dates(phrases):
    return {d for x in phrases for d in map(V._date, V._ENTIERE.finditer(x)) if d}      # noqa: SLF001


def indemnite_legale(texte, reference, rupture=None):
    """« 2 100 × 6 / 4 + 2 100 × 4 / 12 / 4 = 3 325 € … », ou '' dès qu'une donnée manque ou se discute. L'ancienneté court jusqu'à la fin du préavis."""
    ph = V._phrases(str(reference or ''))      # noqa: SLF001
    salaires = {V._centimes(m) for x in ph if re.search(r'salaire', x, re.I) and re.search(r'\bbrut', x, re.I) and re.search(r'mensuel|par mois', x, re.I) for m in V._MONTANT.finditer(x)}      # noqa: SLF001
    entrees = _dates(x for x in ph if re.search(r"contrat de travail|\bengag[ée]|\bembauch", x, re.I) and not re.search(r"rupture|licenci|notifi", x, re.I))
    lettres = {d for x in V._phrases(texte) if re.search(r'notifi', x, re.I) and re.search(r'licenci', x, re.I) for d in _dates([x])}      # noqa: SLF001
    lettres &= _dates(x for x in ph if re.search(r'recommand|pr[ée]sent[ée]e|re[çc]ue', x, re.I))      # la date d'une absence reprochée, dans la même phrase, n'est pas celle de la rupture
    durees = {V._LETTRES.get(m.lower()) or int(m) for m in re.findall(r"pr[ée]avis (?:l[ée]gal )?(?:est )?de (un|deux|trois|[123]) mois", '\n'.join([str(texte), str(reference)]), re.I)}      # noqa: SLF001
    if rupture:                                             # lue dans la lettre de licenciement elle-même, avant tout projet
        lettres, durees = {rupture[0]}, {rupture[1]}
    if not durees and len(entrees) == 1 and _lu(reference, 'L1234-1'):      # le projet tait la durée : celle de la loi, selon l'ancienneté
        durees = {_preavis_legal(_mois_complets(min(entrees), d)) for d in lettres if d > min(entrees)} - {0}
    if len(salaires) != 1 or len(entrees) != 1 or not lettres or len(durees) != 1:
        return ''
    salaire, entree = Fraction(salaires.pop(), 100), entrees.pop()
    mois = {_mois_complets(entree, K.decaler(d, next(iter(durees)), 'mois')) for d in lettres if d > entree}
    if len(mois) != 1 or not 8 <= min(mois) <= 720:
        return ''
    operation, total, ans = _formule(salaire, mois.pop())
    return '%s = %s € pour une ancienneté de %s, préavis compris' % (operation, K.montant(total), ans)


def _formule(salaire, n):
    """(opération, somme, ancienneté) de l'article R. 1234-2 : un quart de mois par année jusqu'à dix ans, un tiers ensuite, mois complets compris."""
    dix, apres = min(n, 120), max(0, n - 120)
    morceaux = [(a, diviseur, part) for total, part in ((dix, 4), (apres, 3)) for a, diviseur in ((total // 12, ''), (total % 12, ' / 12')) if a]
    operation = ' + '.join('%s € × %d%s / %d' % (K.montant(salaire), a, diviseur, part) for a, diviseur, part in morceaux)
    total = sum(salaire * a / (12 if diviseur else 1) / part for a, diviseur, part in morceaux)
    ans = ' et '.join(x for x in ('%d an%s' % (n // 12, 's' if n >= 24 else '') if n >= 12 else '', '%d mois' % (n % 12) if n % 12 else '') if x)
    return operation, total, ans


_CONVENTIONNELLE = re.compile(r'\brupture (?:conventionnelle|d[’\']un commun accord|amiable)', re.I)


def _date_dite(phrases, motif, base):
    """La seule date écrite juste après le motif ; sans année, la première qui suit ``base``. None si aucune, ou plusieurs."""
    vues = set()
    for x in phrases:
        for m in re.finditer(motif + r'[^.;\n]{0,40}?\b(\d{1,2})(?:er)?\s+(%s)\b(?:\s+(\d{4}))?' % K._MOIS, x, re.I):      # noqa: SLF001
            try:
                d = dt.date(int(m[3] or base.year), K._rang(m[2]), int(m[1]))      # noqa: SLF001
                vues.add(d if m[3] or d >= base else d.replace(year=d.year + 1))
            except (ValueError, StopIteration):
                continue
    return vues.pop() if len(vues) == 1 else None


def _conventionnelle(pieces, consigne, reference):
    """Rupture conventionnelle : indemnité minimale et premier jour possible de la rupture, d'après les articles lus. Une donnée absente ou double : la ligne manque."""
    if not _CONVENTIONNELLE.search(str(consigne)):
        return []
    from .deadlines450 import holidays
    faits = [p for p in pieces if not re.match(r'[DC]\d', str(p.get('id') or ''))]
    ph = [x for p in faits for x in V._phrases(p['texte'])]      # noqa: SLF001
    ecrites = _dates(x for p in faits for x in [str(p.get('titre') or ''), *re.findall(r'(?im)^date ?:.*$', p['texte'])])
    if not ecrites:
        return []
    base, dits, out = max(ecrites), [*V._phrases(str(consigne)), *ph], []      # noqa: SLF001
    signature = _date_dite(dits, r'\bsign\w*', base)
    depart = _date_dite(dits, r'\b(?:d[ée]part|partir\w*|quitter\w*|fin du contrat|date de rupture)', base)
    possible = None
    if signature and _lu(reference, 'L1237-13') and _lu(reference, 'L1237-14'):
        feries = {*holidays(signature.year), *holidays(signature.year + 1)}

        def ouvrable(d, n=0):
            while n or d.weekday() == 6 or d in feries:
                d += dt.timedelta(days=1)
                n -= bool(n) and d.weekday() != 6 and d not in feries
            return d
        fin = signature + dt.timedelta(days=15)
        while fin.weekday() > 4 or fin in feries:      # le dernier jour tombe un samedi, un dimanche ou un jour férié
            fin += dt.timedelta(days=1)
        envoi = ouvrable(fin + dt.timedelta(days=1))
        possible = ouvrable(envoi, 15) + dt.timedelta(days=1)
        out.append('Calendrier de la rupture conventionnelle (articles L. 1237-13 et L. 1237-14 du code du travail), signature le %s : rétractation possible jusqu’au %s inclus ; demande d’homologation au plus tôt le %s ; '
                   'instruction de quinze jours ouvrables à compter de sa réception ; rupture au plus tôt le %s si la demande est reçue le jour même et que l’administration garde le silence%s' % (
                       K.dire(signature), K.dire(fin), K.dire(envoi), K.dire(possible), '. Un départ le %s est impossible' % K.dire(depart) if depart and depart < possible else ''))
    salaires = {V._centimes(m) for x in ph if re.search(r'salaire', x, re.I) and re.search(r'\bbrut', x, re.I) and re.search(r'mensuel|par mois|moyen', x, re.I) for m in V._MONTANT.finditer(x)}      # noqa: SLF001
    entrees = _dates(x for x in ph if re.search(r"contrat (?:de travail|[àa] dur[ée]e)|\bengag[ée]|\bembauch|\bentr[ée]e? (?:dans|en fonction|au service)", x, re.I) and not re.search(r'rupture|licenci|notifi', x, re.I))
    rupture = max((d for d in (depart, possible) if d), default=None)
    if salaires and len(entrees) == 1 and rupture and _lu(reference, 'R1234-2'):
        n = _mois_complets(min(entrees), rupture)
        if 8 <= n <= 720:
            operation, total, ans = _formule(Fraction(max(salaires), 100), n)
            out.append('Indemnité minimale de la rupture conventionnelle (articles L. 1237-13, L. 1234-9 et R. 1234-2 du code du travail), sur le salaire moyen le plus avantageux%s, pour une ancienneté de %s au %s : '
                       '%s = %s €. Une somme inférieure n’est pas valable ; la convention collective peut prévoir plus' % (' des pièces' if len(salaires) > 1 else '', ans, K.dire(rupture), operation, K.montant(total)))
    return out


def _reclamee(texte):
    """L'indemnité de licenciement est demandée : par son article ou son nom exact, ou sous ce seul nom avec un montant qui n'est pas celui du barème des dommages-intérêts."""
    if _INDEMNITE.search(texte):
        return True
    bareme = {V._centimes(m) for x in texte.split('\n') if _BAREME.search(x) for m in V._MONTANT.finditer(x)}      # noqa: SLF001
    for m in _NOM_SEUL.finditer(texte):
        avant = list(V._MONTANT.finditer(texte[max(0, m.start() - 20):m.start()].rpartition('\n')[2]))[-1:]      # noqa: SLF001 — « 3 325,00 € (indemnité de licenciement) »
        if {V._centimes(x) for x in (avant or list(V._MONTANT.finditer(m[0]))[:1])} - bareme:      # noqa: SLF001
            return True
    return False


def oublis(texte, reference):
    """[(sorte, somme oubliée, '')] dans un écrit adressé à l'autre partie. Muet si le texte de loi qui donne la somme n'a pas été lu."""
    texte, out = V._nu(texte), []      # noqa: SLF001
    conteste = re.search(r'licenci', texte, re.I) and _NOUS_DEMANDONS.search(texte) and (_PREAVIS.search(texte) or re.search(r'L\.?\s?1235-3', texte))
    if conteste and _lu(reference, 'L1234-9') and not _reclamee(texte):
        calcul = indemnite_legale(texte, reference)
        out.append(('oubli', 'l’indemnité légale de licenciement (articles L. 1234-9 et R. 1234-2 du code du travail)' + (', soit %s' % calcul if calcul else ', montant à calculer'), ''))
    elif conteste and _lu(reference, 'L1234-9') and not re.search(r'convention collective', texte, re.I):
        calcul = indemnite_legale(texte, reference)
        juste = V._centimes(list(V._MONTANT.finditer(calcul.split(' pour une')[0]))[-1]) if calcul else None      # noqa: SLF001
        if juste and juste not in {V._centimes(m) for m in V._MONTANT.finditer(texte)}:      # noqa: SLF001
            out.append(('legale', calcul, ''))
    if conteste and _lu(reference, 'L1235-3') and not re.search(r'L\.?\s?1235-3|dommages|sans cause r[ée]elle[^\n]{0,80}(?:€|euros)', texte, re.I):
        out.append(('oubli', 'l’indemnité pour licenciement sans cause réelle et sérieuse (article L. 1235-3 du code du travail), entre le minimum et le maximum que son barème donne pour l’ancienneté', ''))
    if conteste and _lu(reference, 'L1234-5') and _PREAVIS.search(texte) and not _CONGES.search(texte):
        out.append(('oubli', 'les congés payés sur préavis, que l’article L. 1234-5 du code du travail ajoute à l’indemnité compensatrice', ''))
    if _lu(reference, 'D441-5') and _FORFAIT.search(texte) and 4000 not in {V._centimes(m) for m in V._MONTANT.finditer(texte)} and 'quarante euros' not in texte.lower() and not V.droits_abandonnes(texte, reference):      # noqa: SLF001
        out.append(('forfait', 'l’indemnité forfaitaire pour frais de recouvrement est de 40 euros par facture payée en retard (article D. 441-5 du code de commerce)', ''))
    if (_lu(reference, 'D441-5') and _CREANCE.search(texte) and re.search(r'\bfactures?\b', texte, re.I) and not _FORFAIT.search(texte) and not re.search(r'p[ée]nalit[ée]|int[ée]r[êe]ts? de retard', texte, re.I)
            and not V._ABANDON_VOULU.search(str(reference))):      # noqa: SLF001
        out.append(('oubli', 'les pénalités de retard et l’indemnité forfaitaire de 40 euros pour chaque facture échue et impayée avant toute procédure collective (articles L. 441-10 et D. 441-5 du code de commerce)', ''))
    return out


# ------------------------------------------------------------------------------------------------ sommes dues, calculées avant la rédaction
_FACTURE = re.compile(r"facture\s+(?:n[°ºo]\s*)?([\w/-]*\d[\w/-]*)\s+du\s+", re.I)
_A_JOURS = re.compile(r"(?:payable|r[ée]glable|paiement|[ée]ch[ée]ance)[^.\n]{0,20}?\b(?:[àa]|sous)\s+(trente|quarante-cinq|soixante|\d{1,2})\s+jours(?! fin)", re.I)
_LE = re.compile(r"(?:payable (?:le|au plus tard le)|[ée]ch[ée]ance\s*(?:le|:|au)?)\s*", re.I)
_JOURS = {'trente': 30, 'quarante-cinq': 45, 'soixante': 60}
_OUVERTURE = re.compile(r"jugement[\s\S]*(?:sauvegarde|redressement|liquidation)|(?:sauvegarde|redressement|liquidation)[\s\S]*jugement", re.I)
_PAYEE = re.compile(r"virement|r[èe]glement|pay[ée]e?s?\b|ch[èe]que|acompte", re.I)


def _echeance(texte):
    """(numéro, date d'échéance) d'une pièce qui est une seule facture, ou None."""
    nu = V._nu(texte)      # noqa: SLF001
    numeros = {m[1]: m.end() for m in reversed(list(_FACTURE.finditer(nu)))}
    if len(numeros) != 1:
        return None
    numero, fin = numeros.popitem()
    emise = V._ENTIERE.match(nu, fin)      # noqa: SLF001
    ecrites = {d for m in _LE.finditer(nu) for d in [V._ENTIERE.match(nu, m.end())] if d for d in [V._date(d)] if d}      # noqa: SLF001
    jours = {_JOURS.get(x.lower()) or int(x) for x in _A_JOURS.findall(nu)}
    if len(ecrites) == 1:
        return numero, ecrites.pop()
    if ecrites or not emise or not V._date(emise) or len(jours) != 1:      # noqa: SLF001
        return None
    return numero, V._date(emise) + dt.timedelta(days=jours.pop())      # noqa: SLF001


def _forfaits(pieces, reference):
    """Factures échues avant le jugement d'ouverture : l'article L. 441-10 n'écarte l'indemnité que si la procédure interdisait le paiement à l'échéance."""
    faits = [p for p in pieces if not re.match(r'[DC]\d', str(p.get('id') or ''))]
    ph = [x for p in faits for x in V._phrases(p['texte'])]      # noqa: SLF001
    ouvertures = _dates(x for x in ph if _OUVERTURE.search(x) and not re.search(r'BODACC|publi', x, re.I))
    if len(ouvertures) != 1 or V._ABANDON_VOULU.search(str(reference)):      # noqa: SLF001
        return ''
    jugement, echues = ouvertures.pop(), {}
    for p in faits:
        e = _echeance(p['texte'])
        totaux = {V._centimes(m) for m in V._MONTANT.finditer(p['texte'])}      # noqa: SLF001
        if not e or not totaux:
            continue
        verses = [V._centimes(m) for x in ph if e[0] in x and _PAYEE.search(x) and not _FACTURE.search(x) for m in V._MONTANT.finditer(x)]      # noqa: SLF001
        if e[1] < jugement and sum(verses) < max(totaux):
            echues[e[0]] = e[1]
    if not echues:
        return ''
    n = len(echues)
    return 'Indemnité forfaitaire de recouvrement (articles L. 441-10 et D. 441-5 du code de commerce), due en plus du principal pour %s avant le jugement du %s : %d × 40 € = %d €' % (
        ', '.join('la facture %s échue le %s' % (k, K.dire(d)) for k, d in sorted(echues.items())), K.dire(jugement), n, 40 * n)


def bareme(reference, annees):
    """(minimum, maximum) en mois de salaire, lus dans le texte de l'article L. 1235-3 : son tableau, ou la phrase d'un extrait. None s'il n'y est pas."""
    if not _lu(reference, 'L1235-3'):
        return None
    n, nombre = min(annees, 30), r'(\d{1,2}(?:[,.]5)?)'
    m = (re.search(r'^\s*%d(?: et au-del[àa])?\s*[|\t;]\s*%s\s*[|\t;]\s*%s\s*(?:\||$)' % (n, nombre, nombre), str(reference), re.M)
         or re.search(r'\b%d ans(?: d.anciennet[ée])? : %s mois minimum, %s mois maximum' % (n, nombre, nombre), str(reference)))
    bas, haut = [Fraction(x.replace(',', '.')) for x in m.groups()] if m else (0, 0)
    return (bas, haut) if 0 < bas <= haut <= 20 else None


def _effectif(mot):
    """« 17 », « dix-sept », « quarante » ; 0 pour « les salariés » ou « vos salariés »."""
    mot = mot.lower()
    if mot.isdigit():
        return int(mot)
    return V._LETTRES.get(mot, 0) or (17 if re.match(r'(?:dix-|onze|douze|treize|quatorze|quinze|seize|vingt|trente|quarante|cinquante|soixante|quatre-vingt|cent|mille)', mot) else 0)      # noqa: SLF001


def _sans_cause(reference, fait, salaire, annees):
    """Dommages-intérêts du barème, à demander en plus. Le minimum baisse sous onze salariés : sans l'effectif, la ligne le dit."""
    trouve = bareme(reference, annees)
    if not trouve:
        return []
    dits = {_effectif(x) for x in re.findall(r"(?<![\w-])((?:[a-zà-ÿ]+-)*[a-zà-ÿ]+|\d{1,5})\s+salari[ée]s\b", fait, re.I)} - {0}
    n = dits.pop() if len(dits) == 1 else 0                  # deux effectifs dans les pièces : on ne tranche pas
    nom = 'Indemnité pour licenciement sans cause réelle et sérieuse (article L. 1235-3 du code du travail), à demander en plus des autres sommes, %s'
    dire = lambda titre, mois: '%s : %s € × %s = %s €' % (nom % titre, K.montant(salaire), K.montant(mois), K.montant(salaire * mois))      # noqa: E731
    haut = dire('maximum pour %d ans d’ancienneté' % annees, trouve[1])
    if n and n < 11:
        return [haut]                                       # le minimum réduit a son propre tableau : l'IA le lit dans l'article
    return [dire('minimum pour %d ans d’ancienneté%s' % (annees, '' if n else ' (plus bas si l’employeur a moins de onze salariés)'), trouve[0]), haut]


def _licenciement(pieces, reference):
    """Préavis, congés payés et indemnité légale d'un salarié licencié sans préavis, au minimum légal : une convention collective peut donner plus."""
    faits = [p for p in pieces if not re.match(r'[DC]\d', str(p.get('id') or ''))]
    lettres = [V._nu(p['texte']) for p in faits if re.search(r'\bnotifi\w+[^.]{0,80}licenci', p['texte'], re.I)]      # noqa: SLF001
    fait = '\n'.join(p['texte'] for p in faits)
    entrees = _dates(x for x in V._phrases(fait) if re.search(r'contrat de travail|\bengag[ée]|\bembauch', x, re.I) and not re.search(r'rupture|licenci|notifi', x, re.I))      # noqa: SLF001
    if len(lettres) != 1 or len(entrees) != 1 or not re.search(r'faute (?:grave|lourde)|(?:sans|ni) pr[ée]avis', lettres[0], re.I):
        return []
    recues = [V._ENTIERE.match(lettres[0], m.end()) for m in re.finditer(r'(?:pr[ée]sent[ée]e|re[çc]ue|remise)[^.\d]{0,30}?(?=\d)', lettres[0], re.I)]      # noqa: SLF001
    recues = {V._date(m) for m in recues if m} - {None}      # noqa: SLF001
    if len(recues) != 1:
        return []
    rupture, entree = recues.pop(), entrees.pop()
    anciennete = _mois_complets(entree, rupture)
    mois = _preavis_legal(anciennete)
    calcul = indemnite_legale(fait, reference, (rupture, mois)) if mois else ''
    if not calcul:
        return []
    salaire = next(V._centimes(m) for x in V._phrases(fait) if re.search(r'salaire', x, re.I) and re.search(r'\bbrut', x, re.I) for m in V._MONTANT.finditer(x))      # noqa: SLF001
    preavis, out, si = Fraction(salaire * mois, 100), [], 'due si la faute grave ou lourde est écartée, au minimum légal'
    if _lu(reference, 'L1234-1'):
        out.append('Indemnité compensatrice de préavis (articles L. 1234-1 et L. 1234-5 du code du travail), %s : %s € × %d = %s €' % (si, K.montant(Fraction(salaire, 100)), mois, K.montant(preavis)))
        if _lu(reference, 'L1234-5'):
            out.append('Congés payés sur ce préavis (article L. 1234-5 du code du travail), un dixième : %s € / 10 = %s €' % (K.montant(preavis), K.montant(preavis / 10)))
    operation, reste = calcul.split(' pour une ancienneté ', 1)
    out.append('Indemnité légale de licenciement (articles L. 1234-9 et R. 1234-2 du code du travail), %s. Le préavis compte dans l’ancienneté, qui court donc jusqu’au %s et non '
               'jusqu’à la lettre de licenciement, ancienneté %s : %s' % (si, K.dire(K.decaler(rupture, mois, 'mois')), reste, operation))
    return out + _sans_cause(reference, fait, Fraction(salaire, 100), anciennete // 12)


def dus(pieces, consigne=''):
    """Lignes de calcul remises à l'IA avant la rédaction. Rien sans le texte de loi, ni si une donnée manque dans les pièces ou se discute."""
    reference = consigne + '\n' + '\n'.join('%s\n%s' % (p['titre'], p['texte']) for p in pieces)
    out = []
    if _lu(reference, 'L1234-9') and _lu(reference, 'R1234-2'):
        out += _licenciement(pieces, reference)
    out += _conventionnelle(pieces, consigne, reference)
    if _lu(reference, 'D441-5'):
        out.append(_forfaits(pieces, reference))
    return [x for x in out if x]

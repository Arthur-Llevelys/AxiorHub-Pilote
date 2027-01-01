"""5.6.135 (CAL-2) — échéances : l'IA dit la règle qu'elle a lue, le programme compte.

Une date limite n'est gardée que si elle se recalcule : un évènement daté du dossier, plus une durée écrite dans un texte lu ou dans une pièce. Plusieurs évènements
peuvent faire partir le délai : chacun donne son échéance, « à confirmer » par l'avocat. Fonctions pures : ni horloge, ni base, ni réseau.
Règles de computation : jour de l'évènement non compté, mois et années de quantième à quantième (art. 641 CPC) ; terme d'un samedi, d'un dimanche ou d'un jour férié
reporté au premier jour ouvrable (art. 642 CPC) pour un délai de procédure seulement : la date reportée est donnée à part, jamais à la place de l'autre."""
import datetime as dt
import re

from .calculs133 import NOMS, decaler, dire, en_date
from .fiabilite135 import _plat, durees, normative

_MOIS = '|'.join(_plat(n) for n in NOMS)
_DATE = re.compile(r'\b(\d{4})-(\d{2})-(\d{2})(?!\d)|\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b|\b(\d{1,2})(?:er)? (%s) (\d{4})\b' % _MOIS)
# L'évènement qui fait partir un délai, reconnu dans la règle lue comme dans le dossier : (nom montré, mots)
EVENEMENTS = (
    ('la signification', r'signifi\w+'), ('la notification', r'notifi\w+'), ('la réception', r'recu\w*|reception|recoit|avis de reception'),
    ('la livraison', r'livr\w+|delivrance'), ('le licenciement', r'licenci\w+|rupture du contrat'), ('l’accident ou le dommage', r'accident\w*|dommage\w*|sinistre\w*|consolid\w+'),
    ('l’échéance de la somme due', r'exigib\w+|echeance|echue?s?|rembours\w+|payable\w*|impaye\w*'), ('la conclusion du contrat', r'conclu\w*|signe\w*|signature|acceptation'),
    ('la découverte', r'decouver\w+|connaissance|connu\w*|connaitre'), ('le jugement ou la décision', r'jugement\w*|prononce\w*|decision\w*|arret|ordonnance'),
    ('la réception des travaux', r'travaux'), ('la publication', r'publi\w+'), ('le décès', r'deces|decedee?s?'))
_LIMITE = re.compile(r"\b(?:date limite|dernier jour|expir\w*|prescri\w*|forclos\w*|forclusion|delai|deadline)\b")
# « loi du 6 juillet 1989 » : la date d'un texte n'est jamais une date limite
_TEXTE = re.compile(r"\b(?:loi|decret|ordonnance|arrete|directive|reglement|code)\b[^.;,]{0,40}\bdu (?:lundi |mardi |mercredi |jeudi |vendredi )?$")
_COMMENCE = re.compile(r"\b(?:depuis|a compter du|a partir du|en vigueur|des le|commence|debute|court)\b(?: (?:le|du|au))?(?: (?:lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche))?\s*$")
_SUPPOSE = re.compile(r"\b(?:si|en cas de|a supposer|en supposant|par exemple)\b")
# « a licencié le 18 juin 2026 » : un fait accompli porte sa date, le programme ne la réécrit pas ; « le délai a expiré le… », lui, se calcule
_ACCOMPLI = re.compile(r"\b(?:a|ont|avait|avaient|est|sont|etait|etaient|fut|ete)\b(?: \w+){1,4}(?: (?:par|a|au) [^.;,]{0,40})?,? (?:le|du|en date du) $")
_TERME = re.compile(r"\bexpir|\bprescri|\bech[eu]|\bacqui|\bforclo|\btermin|\battein|\beteint|\bdepuis\b|\bfin\b|\bjusqu|\bavant\b|\btard\b|\blimite\b|\bdelai\b")
# « la réception du contrat le 28 décembre 2026 », « à compter du 3 mai 2026 » : la date d'un évènement ou d'un départ ne devient jamais une échéance
_DEPART = re.compile(r"(?:\b(?:%s)\b(?: [\w.]+){0,6}|\ba (?:compter|partir)),? (?:le|du|en date du) (?:lundi |mardi |mercredi |jeudi |vendredi |samedi |dimanche )?$" % '|'.join(m for _, m in EVENEMENTS))
_SANS_ANNEE = re.compile(r'\b(\d{1,2})(?:er)? (%s)\b(?! \d{4})(?! (?:de )?chaque)' % _MOIS)
_DECOMPTE = re.compile(r"\b(?:a compter|a partir|depuis|suivant|courir|court|compte[rz]?|part|apres|from|ab dem)\b")


def dates(texte):
    """[(date, début, fin)] écrites dans un texte, dans l'ordre ; une date impossible (30 février) est ignorée."""
    out = []
    for m in _DATE.finditer(_plat(texte)):
        try:
            if m[1]:
                d = dt.date(int(m[1]), int(m[2]), int(m[3]))
            elif m[4]:
                d = dt.date(int(m[6]), int(m[5]), int(m[4]))
            else:
                d = en_date('%s %s %s' % (m[7], m[8], m[9]))
        except ValueError:
            continue
        if d:
            out.append((d, m.start(), m.end()))
    return out


def _sans_annee(phrase, repere):
    """[(date, début, fin)] : « hier 28 décembre », dans un courriel du 29 décembre 2026, est le 28 décembre 2026. L'année est celle qui rapproche le plus la date du repère."""
    out = []
    for m in _SANS_ANNEE.finditer(_plat(phrase)) if repere else ():
        possibles = [d for a in (-1, 0, 1) for d in [en_date('%s %s %d' % (m[1], m[2], repere.year + a))] if d]
        if possibles:
            out.append((min(possibles, key=lambda d: abs(d - repere)), m.start(), m.end()))
    return out


def _phrases(texte):
    return [' '.join(x.split()) for x in re.split(r'(?<=[.;!?])\s+|\n+', str(texte or '')) if x.strip()]


def faits_dates(textes):
    """[(date, {évènements nommés autour}, phrase)] : ce que le dossier et la question datent."""
    out, vus = [], set()
    textes = [str(t or '') for t in textes]
    commun = next((d for t in textes for d, _, _ in dates(t)), None)
    for t in textes:
        repere = next((d for d, _, _ in dates(t)), commun)
        for phrase in _phrases(t):
            p, ds = _plat(phrase), dates(phrase)
            repere = ds[0][0] if ds else repere      # l'année suit le récit : « jugement du 20 octobre 2026, signifié le 5 novembre »
            ds = sorted(ds + _sans_annee(phrase, repere), key=lambda x: x[1])
            noms = [set() for _ in ds]
            for n, mots in EVENEMENTS:      # chaque évènement va à la date la plus proche ; il s'écrit d'ordinaire avant elle (« signifié le 5 novembre »)
                for m in re.finditer(r'\b(?:%s)\b' % mots, p):
                    ecart, i = min((a - m.end() if m.end() <= a else 3 * (m.start() - b) + 20, i) for i, (_, a, b) in enumerate(ds)) if ds else (999, 0)
                    if ecart <= 230:
                        noms[i].add(n)
            for (d, _, _), siens in zip(ds, noms):
                if (d, frozenset(siens)) not in vus:
                    vus.add((d, frozenset(siens)))
                    out.append((d, siens, phrase))
    return out


def termes(depart, ensemble):
    """{date} : les termes possibles d'une durée {(n, unité)} partie de ``depart``."""
    out = set()
    for n, u in ensemble:
        if n and n <= 1200:
            out.add(decaler(depart, n, {'jour': 'jours', 'mois': 'mois'}.get(u, 'jours')) if u in ('jour', 'mois') else depart + dt.timedelta(hours=n))
    return out


def reporte(d):
    """Le terme d'un délai de procédure qui tombe un samedi, un dimanche ou un jour férié (art. 642 CPC)."""
    from .deadlines450 import holidays
    while d.weekday() > 4 or d in holidays(d.year):
        d += dt.timedelta(days=1)
    return d


def _date(jour):
    return dt.date.fromisoformat(jour) if isinstance(jour, str) and jour else jour or None


def fausses(texte, lus, faits, jour=None):
    """[(phrase, date écrite, {dates justes})] : les dates limites qui ne se recalculent pas. ``lus`` : textes de loi lus ; ``faits`` : textes du dossier et question.
    Une date déjà écrite dans le dossier est un fait, pas un calcul de l'IA."""
    connues, jour = {d for d, _, _ in faits_dates(faits)}, _date(jour)
    sures = durees(' '.join(lus)) | durees(' '.join(faits))
    out = []
    for phrase in _phrases(texte):
        ds = dates(phrase)
        if not ds or not _LIMITE.search(_plat(phrase)):
            continue
        la = durees(phrase) & sures or sures
        p = _plat(phrase)
        departs = connues | ({jour} if jour else set()) | ({x for x, _, _ in ds[:1]} if _SUPPOSE.search(p[:ds[0][1]]) else set())      # « si vous remettez la lettre le 4 janvier, fin le 18 » : le départ est supposé, le terme se vérifie
        possibles = {t for d in departs for t in termes(d, la)}
        possibles |= {reporte(t) for t in possibles} | {t + dt.timedelta(days=n) for t in possibles for n in (-1, 1)}      # un bail de neuf ans du 1er avril finit le 31 mars
        for d, debut, _ in ds:
            if d not in departs and d not in possibles and not _TEXTE.search(p[:debut]):
                ici = {x for x, _, _ in ds if x in connues}
                out.append((phrase, d, {t for x in ici for t in termes(x, durees(phrase) & sures)}))
    return out


def corriger(texte, lus, faits, jour=None):
    """(texte, [(écrite, juste)], [(phrase, date)]) : la date fausse dont le départ et la durée sont dans la même phrase est refaite ; sinon elle reste à retirer."""
    refaites, restent = [], []
    for phrase, d, justes in fausses(texte, lus, faits, jour):
        if len(justes) == 1 and not _accompli(phrase, d) and not _depart(phrase, d):
            juste = next(iter(justes))
            neuf = _dans(texte, phrase, _ecritures(d), dire(juste))      # la phrase fausse seulement : la même date, ailleurs, peut être un fait
            if neuf != texte:
                texte = neuf
                refaites.append((dire(d), dire(juste)))
                continue
        restent.append((phrase, d))
    return texte, refaites, restent


def _accompli(phrase, d):
    p = _plat(phrase)
    return any(x == d and m and not _TERME.search(m[0]) for x, debut, _ in dates(phrase) for m in [_ACCOMPLI.search(p[:debut])])


def _depart(phrase, d):
    p = _plat(phrase)
    return any(x == d and m and not _TERME.search(m[0]) for x, debut, _ in dates(phrase) for m in [_DEPART.search(p[:debut])])


def _dans(texte, phrase, motif, neuf):
    """Remplace ``motif`` dans cette phrase du texte, et nulle part ailleurs."""
    mots = r'\s+'.join(re.escape(m) for m in phrase.split())
    return re.sub(mots, lambda m: re.sub(motif, neuf, m[0], flags=re.I), texte)


def terme_de_piece(phrase, faits):
    """« Le bail expire le 31 mars 2027 » : simple addition d'une date et d'une durée écrites dans une même pièce. Ce n'est pas une règle."""
    if not dates(phrase) or not re.search(r'\b(?:bail|contrat|avenant|convention|mandat|garantie|abonnement|offre|devis|promesse|pret|licence)\b', _plat(phrase)):
        return False
    return any(durees(f) and dates(f) and not fausses(phrase, [], [f]) for f in faits)


def _ecritures(d):
    mois = NOMS[d.month - 1].replace('é', '[ée]').replace('û', '[ûu]')
    return r'\b(?:0?%d(?:er)?\s+%s\s+%d|0?%d[/.]0?%d[/.]%d|%s)\b' % (d.day, mois, d.year, d.day, d.month, d.year, d.isoformat())


def candidates(texte, faits, reference='', limite=4):
    """[ligne] : pour chaque délai énoncé dans une phrase gardée, l'échéance que donne chaque évènement daté du dossier qui peut le faire partir. Toujours « à confirmer ». Le délai dont la réponse donne déjà la date, recalculée, n'en reçoit pas une seconde : deux dates pour un même délai égarent le lecteur."""
    evts, out = faits_dates(faits), []
    connues, ecrites = {d for d, _, _ in evts}, {d for d, _, _ in dates(texte)}
    ecrites -= connues
    donnes = {x for x in durees(texte) if any({t, reporte(t)} & ecrites for d in connues for t in termes(d, {x}))}
    for phrase in _phrases(texte):
        p, ds = _plat(phrase), durees(phrase) - donnes
        if not ds or not normative(phrase) or not (_DECOMPTE.search(p) or re.search(r'prescri|delai|forclu', p)):
            continue
        depart = _DECOMPTE.search(p)
        apres = p[depart.end():] if depart else ''
        noms = [n for _, n in sorted((m.start(), n) for n, mots in EVENEMENTS for m in [re.search(r'\b(?:%s)\b' % mots, apres)] if m)][:1]      # « à compter de LA SIGNIFICATION du jugement »
        prescription = re.search(r'prescri', p)
        for d, siens, _ in evts:
            communs = [n for n in noms if n in siens] or (['l’échéance de la somme due'] if prescription and 'l’échéance de la somme due' in siens else [])
            if not communs:
                continue
            for n, u in sorted(ds, key=str):
                if u not in ('jour', 'mois') or not n:
                    continue
                t = next(iter(termes(d, {(n, u)})))
                r = reporte(t)
                ligne = 'Échéance possible, à confirmer : %s (%s après le %s, %s)%s.' % (
                    dire(t), _dire_duree(n, u), dire(d), communs[0], '' if r == t or prescription else ' ; délai de procédure : reportée au %s' % dire(r))
                if ligne not in out:
                    out.append(ligne)
    return out[:limite]


def repos(texte, faits):
    """[ligne] : une date limite écrite qui tombe un samedi, un dimanche ou un jour férié. Le calendrier est un fait ; le report dépend du texte, que l'avocat vérifie."""
    from .calculs133 import JOURS
    connues, out = {d for d, _, _ in faits_dates(faits)}, []
    for phrase in _phrases(texte):
        if not _LIMITE.search(_plat(phrase)):
            continue
        for d, debut, _ in dates(phrase):
            r = reporte(d)
            if d in connues or r == d or _COMMENCE.search(_plat(phrase)[max(0, debut - 40):debut]) or re.search(r'\breport|proroge|ouvrable|ferie|samedi|dimanche', _plat(phrase)):
                continue
            ligne = 'Le %s est un %s : vérifiez si ce délai est prolongé jusqu’au premier jour ouvrable, le %s.' % (dire(d), JOURS[d.weekday()] if d.weekday() > 4 else 'jour férié', dire(r))
            if ligne not in out:
                out.append(ligne)
    return out[:3]


def _dire_duree(n, u):
    if u == 'mois' and n % 12 == 0:
        return '%d an%s' % (n // 12, 's' * (n > 12))
    return '%d %s' % (n, 'mois' if u == 'mois' else 'jour' + 's' * (n > 1))

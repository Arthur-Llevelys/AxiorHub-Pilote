"""5.6.128 (P2) : contrôle des chiffres — un délai, un montant ou un taux rattaché à un article cité doit figurer dans cet article à la date utile.

Décision de l'avocat (cahier 5.6.128, P2, 20 décembre 2026 ; idée tirée de judicex, réécrite) : après la relecture datée des références
(``textes_verifies56126``), chaque quantité écrite près d'un article cité — dans la phrase de la référence ou la suivante — est cherchée dans
le texte de cet article en vigueur à la date utile. Absente de tous les articles relus de cette fenêtre : constat
« [à vérifier] le délai de 15 jours n'apparaît pas dans l'article R. 1234-2 en vigueur au 3 mars 2026 », dans « Vérifier avant remise ».

Tout est fait par le CODE (plus sûr que le modèle prévu au cahier) : nombres en chiffres (« 120 000 », « 4,5 ») ou en lettres (« quinze »,
« quarante-cinq », « quatre-vingt-dix », « quinze (15) jours »), unités ramenées à une forme commune (un an = 12 mois, une semaine =
7 jours). Un article non relu (non vérifiable, non retrouvé) ne donne aucun constat de chiffre : la référence porte déjà « [à vérifier] ».
Jamais bloquant.
"""
import re

from .paliers56128 import NOMBRES_EN_LETTRES, _sans_accent

UNITES = {'jour': 'jour', 'jours': 'jour', 'semaine': 'semaine', 'semaines': 'semaine', 'mois': 'mois', 'an': 'an', 'ans': 'an',
          'annee': 'an', 'annees': 'an', 'heure': 'heure', 'heures': 'heure', '%': '%', 'pour cent': '%', 'pourcent': '%',
          'euro': 'euro', 'euros': 'euro', '€': 'euro'}
QUOI = {'jour': 'le délai de', 'semaine': 'le délai de', 'mois': 'le délai de', 'an': 'la durée de', 'heure': 'le délai de',
        '%': 'le taux de', 'euro': 'le montant de'}
_DIZAINES = {'vingt': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50, 'soixante': 60}
_MOTS = sorted(set(NOMBRES_EN_LETTRES) | {'mille', 'cents', 'vingts', 'et'}, key=len, reverse=True)
_LETTRES = r'(?:%s)(?:[\s-]+(?:%s))*' % ('|'.join(_MOTS), '|'.join(_MOTS))
_CHIFFRES = r'\d{1,3}(?:[\u00a0\u202f .]\d{3})+(?:,\d+)?|\d+(?:,\d+)?'
_UNITE = r'jours?|semaines?|mois|ann[ée]es?|ans?|heures?|%|pour\s?cent|euros?|€'
QUANTITE = re.compile(r'(?<![\w,.])(?P<n>%s|%s)(?:\s*\(\s*(?P<p>%s)\s*\))?\s*(?P<u>%s)(?![\w])' % (_CHIFFRES, _LETTRES, _CHIFFRES, _UNITE),
                      re.IGNORECASE)
_FIN_PHRASE = re.compile(r'(?<=[.;!?])\s+(?=[A-ZÀ-ÖØ-Ý«"(])|\n+')


def en_nombre(brut):
    """Valeur d'un nombre en chiffres ou en lettres (``None`` si illisible) : « 120 000 » → 120000, « 4,5 » → 4.5, « quarante-cinq » → 45,
    « quatre-vingt-dix » → 90, « deux cents » → 200, « trois mille » → 3000."""
    s = _sans_accent_txt(str(brut or '').strip().casefold())
    if re.fullmatch(_CHIFFRES, s):
        try:
            return float(re.sub(r'[\u00a0\u202f .]', '', s).replace(',', '.'))
        except ValueError:
            return None
    total, courant = 0, 0
    mots = [m for m in re.split(r'[\s-]+', s) if m and m != 'et']
    if not mots:
        return None
    for i, m in enumerate(mots):
        if m in ('vingt', 'vingts') and i > 0 and mots[i - 1] == 'quatre':
            courant = courant - 4 + 80
        elif m in ('cent', 'cents'):
            courant = (courant or 1) * 100
        elif m == 'mille':
            total += (courant or 1) * 1000
            courant = 0
        elif m in _DIZAINES:
            courant += _DIZAINES[m]
        elif m in NOMBRES_EN_LETTRES:
            courant += int(NOMBRES_EN_LETTRES[m])
        else:
            return None
    return float(total + courant)


def _sans_accent_txt(s):
    return ''.join(_sans_accent(c) for c in s)


def canon(valeur, unite):
    """Forme commune : un an = 12 mois, une semaine = 7 jours ; le reste inchangé."""
    if unite == 'an':
        return (round(valeur * 12, 4), 'mois')
    if unite == 'semaine':
        return (round(valeur * 7, 4), 'jour')
    return (round(valeur, 4), unite)


def quantites(texte):
    """Quantités d'un texte : ``[{'brut', 'debut', 'fin', 'valeur', 'unite'}]``. « quinze (15) jours » compte une fois (valeur 15)."""
    out = []
    for m in QUANTITE.finditer(str(texte or '')):
        valeur = en_nombre(m.group('p')) if m.group('p') else en_nombre(m.group('n'))
        if valeur is None:
            continue
        u = _sans_accent_txt(re.sub(r'\s+', ' ', m.group('u').casefold()))
        unite = UNITES.get(u, UNITES.get(u.rstrip('s')))
        if unite:
            q = {'brut': m.group(0), 'debut': m.start(), 'fin': m.end(), 'valeur': valeur, 'unite': unite}
            if m.group('p') and en_nombre(m.group('n')) != valeur:
                q['contradictoire'] = True
            out.append(q)
    return out


def _phrases(texte):
    bornes, debut = [], 0
    for m in _FIN_PHRASE.finditer(texte):
        bornes.append((debut, m.start()))
        debut = m.end()
    bornes.append((debut, len(texte)))
    return [b for b in bornes if b[1] > b[0]]


def texte_article(donnees):
    """Texte d'un article rendu par un connecteur (copie locale : ``texte`` ; JusticeLibre : ``texte``, ``text``, ``contenu`` ou ``content``)."""
    if not isinstance(donnees, dict):
        return ''
    for cle in ('texte', 'text', 'contenu', 'content'):
        v = donnees.get(cle)
        if isinstance(v, str) and v.strip():
            return v
    return ''


def _date_fr(iso):
    from .textes_verifies56126 import _date_fr as f
    return f(iso)


def controler(texte, resultats):
    """Constats ``[{'reference', 'chiffre', 'date_utile', 'message'}]`` pour les quantités du ``texte`` absentes des articles relus de leur
    fenêtre (phrase de la référence et la suivante). ``resultats`` : sortie de ``textes_verifies56126.verifier`` (positions et
    ``texte_article`` des articles relus)."""
    texte = str(texte or '')
    phrases = _phrases(texte)
    articles = [r for r in resultats if r.get('type') == 'article' and r.get('texte_article')]
    if not articles:
        return []

    def indice(pos):
        return next((i for i, (a, b) in enumerate(phrases) if a <= pos < b or (i == len(phrases) - 1 and pos >= a)), len(phrases) - 1)

    if not phrases:
        return []
    # Une référence distincte ouvre sa propre fenêtre, même si sa source n'a pas été relue.
    avec_article = {indice(r['debut']) for r in resultats if r.get('type') == 'article'}
    fenetres = {}
    for r in articles:
        i = indice(r['debut'])
        fin = i if i + 1 in avec_article else min(i + 1, len(phrases) - 1)
        a, b = phrases[i][0], phrases[fin][1]
        fenetres.setdefault((a, b), []).append(r)
    constats, vus = [], set()
    references = [(r['debut'], r['fin']) for r in resultats]
    for (a, b), refs in sorted(fenetres.items()):
        connues = set()
        for r in refs:
            connues |= {canon(q['valeur'], q['unite']) for q in quantites(r['texte_article']) if not q.get('contradictoire')}
        for q in quantites(texte[a:b]):
            debut = a + q['debut']
            if any(d <= debut < f for d, f in references):            # un numéro d'article n'est pas une quantité
                continue
            if not q.get('contradictoire') and canon(q['valeur'], q['unite']) in connues:
                continue
            ref = min(refs, key=lambda r: abs(r['debut'] - debut))
            cle = (debut, ref['cle'])
            if cle in vus:
                continue
            vus.add(cle)
            chiffre = re.sub(r'\s+', ' ', q['brut']).strip()
            if q.get('contradictoire'):
                constats.append({'reference': ref['brut'], 'chiffre': chiffre, 'date_utile': ref['date_utile'], 'position': debut,
                                 'message': '[à vérifier] indication contradictoire « %s » : les deux nombres diffèrent.' % chiffre})
                continue
            constats.append({'reference': ref['brut'], 'chiffre': chiffre, 'date_utile': ref['date_utile'], 'position': debut,
                             'message': '[à vérifier] %s %s n’apparaît pas dans l’%s en vigueur au %s' % (
                                 QUOI.get(q['unite'], 'le chiffre'), chiffre, _article(ref['brut']), _date_fr(ref['date_utile']))})
    return constats


def _article(brut):
    brut = re.sub(r'\s+', ' ', str(brut or '')).strip()
    return brut if fold_article(brut) else 'article ' + brut


def fold_article(brut):
    return brut.casefold().startswith(('article', 'art.', 'art '))

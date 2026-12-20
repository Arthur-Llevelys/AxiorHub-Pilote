"""5.6.127 (lot NA, constats de l'avocat du 19 décembre 2026) : lecture des écritures reçues comme un avocat les lit.

Constat : « la note produite est peu pertinente et pas adaptée à un avocat ou un juriste, elle n'est pas exploitable », « des questions
stupides à la fin ». Causes dans ``delta56100`` : partie lue dans les métadonnées seulement (« à préciser », donc aucune comparaison avec
les écritures précédentes) ; citations = début de page (en-tête « Affaire … Dossier n° … ») ; dates en vrac (doublons, dates de
jurisprudence) ; questions ajoutées d'office et questions du modèle non filtrées.

Fonctions sans modèle, appelées par ``delta56100`` :

- ``entete(texte)`` : partie qui conclut et sa qualité (page de garde : « POUR : … », « demanderesse », « intimée »…), numéro des
  écritures, juridiction, RG, audience annoncée ;
- ``partie_lue(texte)`` : nom de la partie qui conclut, forme stable (pour retrouver ses écritures précédentes) ;
- ``citation(point, extrait)`` : la phrase de l'extrait qui porte le point (et non l'en-tête de la page), entière, bornée ;
- ``dates(points, ancres)`` : dates normalisées, sans doublon, chacune avec son contexte ; dates d'une décision citée écartées ;
- ``questions_utiles(questions)`` : écarte les questions dont AxiorHub connaît ou peut trouver la réponse et les questions de forme ;
  trois au plus.
"""
from datetime import date
import re
import unicodedata

MOIS = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
        'novembre': 11, 'decembre': 12}
NOMS_MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
QUALITES = (('demanderesse', 'demanderesse'), ('demandeur', 'demandeur'), ('defenderesse', 'défenderesse'), ('defendeur', 'défendeur'),
            ('appelante', 'appelante'), ('appelant', 'appelant'), ('intimee', 'intimée'), ('intime', 'intimé'), ('requerante', 'requérante'),
            ('requerant', 'requérant'), ('intervenante', 'intervenante'), ('intervenant', 'intervenant'))
MAX_QUESTIONS = 3
# Questions dont AxiorHub connaît ou peut trouver la réponse, ou qui ne servent pas l'avocat (constats du 19 décembre 2026).
QUESTIONS_INTERDITES = re.compile(
    r"qui a produit|qui (?:l.)?a (?:emise?|redige|ecrit)|qui en est l.auteur|nature exacte|s.agit-il d.une note|note interne|est-(?:il|elle) "
    r"(?:joint|jointe|disponible)|sont-(?:ils|elles) joint|disponibles? pour verification|joints? au dossier|jointes? au dossier|"
    r"destinee?s?|role dans la procedure|coherente?s? avec le calendrier|simple projection|brouillon|notification automatique|"
    r"instruction interne|parametr")


def plier(texte):
    t = ''.join(c for c in unicodedata.normalize('NFKD', str(texte or '').lower()) if not unicodedata.combining(c))
    return t.replace('\u2019', "'").replace('\u2018', "'")


def _espaces(texte):
    return re.sub(r'\s+', ' ', str(texte or '')).strip()


# ------------------------------------------------------------------------------------------------ en-tête des écritures
_POUR = re.compile(r'\bPOUR\s*:?\s*(.{3,240}?)(?=\bCONTRE\b|\bAyant pour avocat\b|\bRepr[ée]sent[ée]e?\b|$)', re.S)
_NUMERO = re.compile(r'\b(CONCLUSIONS(?:\s+R[ÉE]CAPITULATIVES)?(?:\s+EN\s+R[ÉE]PONSE)?\s+N\s*[°o]?\s*(\d+)|CONCLUSIONS\s+R[ÉE]CAPITULATIVES|'
                     r'CONCLUSIONS\s+EN\s+R[ÉE]PONSE|ASSIGNATION|REQU[ÊE]TE|M[ÉE]MOIRE)\b', re.I)
_RG = re.compile(r'\bR\.?\s?G\.?\s*(?:n\s*[°o]\s*)?:?\s*([0-9]{2,4}\s?[A-Z]?\s?[/.]?\s?[0-9]{3,6}|[0-9]{4}[A-Z][0-9]{3,6})', re.I)
_JURIDICTION = re.compile(r"\b(Tribunal\s+(?:judiciaire|de\s+commerce|des\s+activit[ée]s\s+[ée]conomiques|administratif|de\s+proximit[ée])"
                          r"(?:\s+de\s+[A-ZÀ-Ý][\w\-' ]{1,30})?|TAE\s+[A-ZÀ-Ý][a-zà-ÿ]+|Cour\s+d.appel\s+de\s+[A-ZÀ-Ý][\w\-]+|Conseil\s+de\s+prud.hommes"
                          r"(?:\s+de\s+[A-ZÀ-Ý][\w\-]+)?|Juge\s+de\s+l.ex[ée]cution|Juge\s+aux\s+affaires\s+familiales)", re.I)
_AUDIENCE = re.compile(r"\baudience\s+(?:du|de\s+plaidoirie\s+du|fix[ée]e\s+au)\s+(\d{1,2}(?:er)?\s+[a-zéû]+\s+\d{4}|\d{1,2}[/.]\d{1,2}[/.]\d{4})", re.I)


def _qualite(fragment):
    p = plier(fragment)
    for cle, libelle in QUALITES:
        if re.search(r'\b%s\b' % cle, p):
            return libelle
    return ''


def _nom(fragment):
    nom = _espaces(fragment)
    nom = re.split(r',|\bSoci[ée]t[ée] (?:par actions|anonyme|[àa] responsabilit[ée])|\bau capital\b|\bimmatricul|\bdont le si[èe]ge|\bn[ée]e? le\b|'
                  r'\bdemeurant\b|\bprise en la personne\b', nom, maxsplit=1, flags=re.I)[0]
    nom = re.sub(r"^(?:la|le|les|l')\s*", '', nom.strip(), flags=re.I)
    return nom.strip(' :;-.')[:120]


def entete(texte):
    """En-tête lu dans les premières pages ; chaque champ vide s'il n'est pas lisible (jamais deviné)."""
    debut = str(texte or '')[:5000]
    out = {'partie': '', 'qualite': '', 'numero': '', 'juridiction': '', 'rg': '', 'audience': ''}
    m = _POUR.search(debut)
    if m:
        out['partie'], out['qualite'] = _nom(m.group(1)), _qualite(m.group(1))
    if not out['qualite'] and m:
        out['qualite'] = _qualite(debut[m.start():m.start() + 600])
    m = _NUMERO.search(debut)
    if m:
        out['numero'] = ('n° %s' % m.group(2)) if m.group(2) else _espaces(m.group(1)).lower()
    m = _JURIDICTION.search(debut)
    if m:
        out['juridiction'] = _espaces(m.group(1))
    m = _RG.search(debut)
    if m:
        out['rg'] = re.sub(r'\s+', '', m.group(1))
    m = _AUDIENCE.search(debut)
    if m:
        out['audience'] = _espaces(m.group(1))
    return out


def partie_lue(texte):
    return entete(texte)['partie']


# ------------------------------------------------------------------------------------------------ citations
_EN_TETE_PAGE = re.compile(r'\bAffaire\s*:.*?\bDossier\s+n\s*[°o]?\s*:?\s*\S+|\bR\.?G\.?\s*n?\s*[°o]?\s*:?\s*\S+\s+Audience\s+du\s+\S+\s+\S+\s+\S+', re.I | re.S)


def _phrases(extrait):
    texte = _EN_TETE_PAGE.sub(' ', str(extrait or ''))
    texte = re.sub(r'^\s*\d{1,3}\s+', ' ', texte)          # numéro de page en tête
    morceaux = re.split(r'(?<=[.;:!?»])\s+(?=[A-ZÀ-Ý«"(0-9–-])|\n{2,}', texte)
    return [_espaces(m) for m in morceaux if len(_espaces(m)) >= 25]


def _mots(texte):
    return {w for w in re.findall(r'[a-z0-9]{4,}', plier(texte))}


def citation(point, extrait, limite=320):
    """Phrase de l'extrait la plus proche du point (mots communs), entière jusqu'à ``limite`` caractères, coupée à un mot sinon."""
    phrases = _phrases(extrait)
    if not phrases:
        return _espaces(extrait)[:limite]
    cible = _mots(point)
    meilleure = max(phrases, key=lambda p: (len(_mots(p) & cible), -abs(len(p) - 220)))
    if len(meilleure) <= limite:
        return meilleure
    coupe = meilleure[:limite].rsplit(' ', 1)[0]
    return coupe + ' …'


# ------------------------------------------------------------------------------------------------ dates
_DATE = re.compile(r'\b(\d{1,2})[/.](\d{1,2})[/.]((?:19|20)\d{2})\b|\b((?:19|20)\d{2})-(\d{2})-(\d{2})\b|'
                   r'\b(\d{1,2})(?:er)?\s+(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)\s+((?:19|20)\d{2})\b',
                   re.I)
# Date d'une décision citée : la référence la précède immédiatement (« Cass. com., 3 juin 2025 », « CA Lyon, 1re ch., 12 mars 2020 »,
# « arrêt du … ») ou un numéro de pourvoi la suit.
_JURIS_AVANT = re.compile(r"(?:cass\.?|cour de cassation|civ\.?\s*\d?(?:re|e|ère|ème)?|com\.?|soc\.?|crim\.?|ch\.?\s*mixte|ass\.?\s*pl[ée]n\.?|"
                          r"arr[êe]t|jugement|ca\s+[A-ZÀ-Ý][\w\-]+|cour d.appel de [A-ZÀ-Ý][\w\-]+|tribunal (?:de commerce|judiciaire) de [A-ZÀ-Ý][\w\-]+|"
                          r"tj\s+[A-ZÀ-Ý][\w\-]+)[\s,]*(?:\d+(?:e|re|ère|ème)?\s*ch(?:ambre)?\.?[\s,]*)?(?:du\s+|en date du\s+)?$", re.I)
_JURIS_APRES = re.compile(r"^[\s,]*(?:\(?\s*pourvoi|n\s*[°o]\s*\d{2}-\d{2}[.\-]\d{3}|RG\s)", re.I)


def _iso(m):
    try:
        if m.group(1):
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
        if m.group(4):
            return date(int(m.group(4)), int(m.group(5)), int(m.group(6)))
        return date(int(m.group(9)), MOIS[plier(m.group(8))], int(m.group(7)))
    except (ValueError, KeyError):
        return None


def en_toutes_lettres(d):
    return '%d%s %s %d' % (d.day, 'er' if d.day == 1 else '', NOMS_MOIS[d.month - 1], d.year)


def dates(points, ancres, limite=15):
    """Dates des passages cités : une par jour, avec le contexte de sa première occurrence ; une date citée avec une décision de justice
    (« Cass. com., 3 juin 2025 », « arrêt du … ») est écartée de la chronologie. Toujours « À vérifier »."""
    vues, out = {}, []
    for p in points:
        for a in p['ancres']:
            texte = _EN_TETE_PAGE.sub(' ', str(ancres[a].get('extrait') or ''))
            for m in _DATE.finditer(texte):
                d = _iso(m)
                if not d or d in vues:
                    continue
                avant = texte[max(0, m.start() - 70):m.start()]
                if _JURIS_AVANT.search(avant) or _JURIS_APRES.search(texte[m.end():m.end() + 30]):
                    vues[d] = None
                    continue
                point = texte.rfind('. ', 0, m.start())
                debut = max(point + 2 if point >= 0 else 0, m.start() - 110)
                fin = texte.find('. ', m.end())
                fin = min(fin if fin >= 0 else len(texte), m.end() + 80)
                contexte = _espaces(texte[debut:fin])
                if contexte.count('(') > contexte.count(')'):
                    contexte = contexte[:contexte.rfind('(')].rstrip()
                vues[d] = True
                out.append({'date': en_toutes_lettres(d), 'iso': d.isoformat(), 'ancre': a, 'statut': 'a_verifier', 'libelle': 'À vérifier',
                            'contexte': contexte[:170]})
    out.sort(key=lambda x: x['iso'])
    return out[:limite]


# ------------------------------------------------------------------------------------------------ questions
def questions_utiles(questions, limite=MAX_QUESTIONS):
    out = []
    for q in questions:
        q = _espaces(q)
        if not q or QUESTIONS_INTERDITES.search(plier(q)):
            continue
        if plier(q) in {plier(x) for x in out}:
            continue
        out.append(q)
    return out[:limite]

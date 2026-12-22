"""5.6.129 (lot A2, A2-1 et A2-4) : pack « Canada hors Québec » de la configuration intelligente — ordres professionnels provinciaux et
territoriaux, sources officielles à consulter, formats indicatifs des numéros de membre, relevé par le CODE des ordres, numéros de membre
et identifiants canadiens dans un document déposé.

Règles :

- Fonctions pures : aucune écriture, aucun réseau. Les adresses des ordres sont des LIENS donnés à l'avocat (il consulte lui-même) ; aucune
  n'a été vérifiée en ligne au moment de l'écriture : chacune porte « [à vérifier] » (``verifie`` faux) tant qu'un relecteur ne l'a pas
  confirmée.
- Un format de numéro de membre n'est qu'INDICATIF (et lui-même « [à vérifier] ») : une forme conforme ne prouve pas l'attribution du
  numéro, une forme atypique est « à vérifier », jamais « invalide ». Aucun numéro n'est refusé pour sa forme.
- Le texte d'un document est une DONNÉE : seules des expressions régulières y relèvent des valeurs ; aucune phrase n'y est suivie.
- Le Québec figure dans la table pour la reconnaissance (profil Québec/Canada, A2-4), signalé ``hors_quebec`` faux.
"""
import re

from .common import fold

A_VERIFIER = '[à vérifier]'

# code de province : nom français, nom anglais, sigles, site, annuaire des membres, format indicatif du numéro (expression, libellé), vérifié
ORDRES = {
    'ON': {'fr': 'Barreau de l’Ontario', 'en': 'Law Society of Ontario', 'sigles': ('LSO', 'LSUC'), 'autres': ('Law Society of Upper Canada',),
           'site': 'https://lso.ca/', 'annuaire': 'https://lso.ca/public-resources/finding-a-lawyer-or-paralegal/directory-search',
           'format': (r'\d{4,6}[A-Z]', 'numéro de permis : chiffres suivis d’une lettre (par exemple 12345A)')},
    'BC': {'fr': 'Barreau de la Colombie-Britannique', 'en': 'Law Society of British Columbia', 'sigles': ('LSBC',), 'autres': (),
           'site': 'https://www.lawsociety.bc.ca/', 'annuaire': 'https://www.lawsociety.bc.ca/lsbc/apps/lkup/mbr-search.cfm', 'format': None},
    'AB': {'fr': 'Barreau de l’Alberta', 'en': 'Law Society of Alberta', 'sigles': ('LSA',), 'autres': (),
           'site': 'https://www.lawsociety.ab.ca/', 'annuaire': 'https://www.lawsociety.ab.ca/public/lawyer-directory/', 'format': None},
    'SK': {'fr': 'Barreau de la Saskatchewan', 'en': 'Law Society of Saskatchewan', 'sigles': ('LSS',), 'autres': (),
           'site': 'https://www.lawsociety.sk.ca/', 'annuaire': '', 'format': None},
    'MB': {'fr': 'Barreau du Manitoba', 'en': 'Law Society of Manitoba', 'sigles': ('LSM',), 'autres': (),
           'site': 'https://lawsociety.mb.ca/', 'annuaire': '', 'format': None},
    'NB': {'fr': 'Barreau du Nouveau-Brunswick', 'en': 'Law Society of New Brunswick', 'sigles': ('LSNB',), 'autres': (),
           'site': 'https://lawsociety-barreau.nb.ca/', 'annuaire': '', 'format': None},
    'NS': {'fr': 'Société du barreau de la Nouvelle-Écosse', 'en': 'Nova Scotia Barristers’ Society', 'sigles': ('NSBS',),
           'autres': ("Nova Scotia Barristers' Society",), 'site': 'https://nsbs.org/', 'annuaire': '', 'format': None},
    'PE': {'fr': 'Barreau de l’Île-du-Prince-Édouard', 'en': 'Law Society of Prince Edward Island', 'sigles': ('LSPEI',), 'autres': (),
           'site': 'https://lawsocietypei.ca/', 'annuaire': '', 'format': None},
    'NL': {'fr': 'Barreau de Terre-Neuve-et-Labrador', 'en': 'Law Society of Newfoundland and Labrador', 'sigles': ('LSNL',), 'autres': (),
           'site': 'https://lawsociety.nf.ca/', 'annuaire': '', 'format': None},
    'YT': {'fr': 'Barreau du Yukon', 'en': 'Law Society of Yukon', 'sigles': ('LSY',), 'autres': (),
           'site': 'https://lawsocietyyukon.com/', 'annuaire': '', 'format': None},
    'NT': {'fr': 'Barreau des Territoires du Nord-Ouest', 'en': 'Law Society of the Northwest Territories', 'sigles': ('LSNT',), 'autres': (),
           'site': 'https://lawsociety.nt.ca/', 'annuaire': '', 'format': None},
    'NU': {'fr': 'Barreau du Nunavut', 'en': 'Law Society of Nunavut', 'sigles': ('LSN',), 'autres': (),
           'site': 'https://lawsociety.nu.ca/', 'annuaire': '', 'format': None},
    'QC': {'fr': 'Barreau du Québec', 'en': 'Barreau du Québec', 'sigles': (), 'autres': (), 'site': 'https://www.barreau.qc.ca/',
           'annuaire': '', 'format': None, 'hors_quebec': False},
}
for _code, _o in ORDRES.items():
    _o.setdefault('hors_quebec', True)
    _o.setdefault('verifie', False)          # aucune adresse ni aucun format confirmé par un relecteur : « [à vérifier] » partout
NATIONAL = {'nom': 'Fédération des ordres professionnels de juristes du Canada', 'site': 'https://flsc.ca/', 'verifie': False}

# Identifiants canadiens relevés par le code (libellé exprès exigé : un nombre seul n'est jamais pris pour un identifiant)
NEQ = re.compile(r'\bNEQ\b\s*(?:n[°o]\.?|:)?\s*:?\s*(\d{4}\s?\d{3}\s?\d{3})\b')
NE = re.compile(r'(?:\bBN\b|\bNE\b|Business Number|num[ée]ro d[’\']entreprise(?: f[ée]d[ée]ral)?)\s*(?:n[°o]\.?|:)?\s*:?\s*(\d{3}\s?\d{3}\s?\d{3})(?!\s?\d)')
TPS_TVH = re.compile(r'\b(\d{3}\s?\d{3}\s?\d{3})\s?RT\s?(\d{4})\b')
TVQ = re.compile(r'\b(\d{10})\s?TQ\s?(\d{4})\b')
CORPORATIONS = re.compile(r'(?:Corporation|Corporations Canada|soci[ée]t[ée] f[ée]d[ée]rale)\s*(?:n[°o]\.?|number|num[ée]ro|#)\s*:?\s*(\d{7,9})\b', re.I)
NUMERO_MEMBRE = re.compile(
    r'(?:\b(?:LSO|LSUC|LSBC|LSA|LSS|LSM|LSNB|NSBS|LSPEI|LSNL|LSY|LSNT|LSN)\b\s*(?:#|no\.?|n[°o]\.?|number|num[ée]ro)?'
    r'|\b(?:licen[cs]e|member(?:ship)?|membre|matricule|permis)\s*(?:#|no\.?|n[°o]\.?|number|num[ée]ro|num\.))'
    r'\s*:?\s*([A-Z]?\d[0-9A-Z-]{2,11})\b', re.I)


def _motifs(code):
    o = ORDRES[code]
    noms = (o['fr'], o['en']) + tuple(o['autres'])
    alts = [re.sub(r"['’]", "['’]", re.escape(n)) for n in noms]
    return re.compile(r'(?:%s)' % '|'.join(alts), re.I)


_MOTIFS = {code: _motifs(code) for code in ORDRES}
_SIGLES = {s: code for code, o in ORDRES.items() for s in o['sigles']}


def ordres_cites(texte):
    """Codes des ordres nommés en toutes lettres (français ou anglais) dans le texte, dans l'ordre d'apparition, sans doublon."""
    trouves = []
    for code, motif in _MOTIFS.items():
        m = motif.search(texte or '')
        if m:
            trouves.append((m.start(), code))
    return [c for _p, c in sorted(trouves)]


def ordre_par_nom(nom):
    """Code de province d'un ordre d'après son nom (français, anglais ou sigle) ; '' si inconnu."""
    n = fold(str(nom or '').strip())
    for code, o in ORDRES.items():
        if n and n in {fold(o['fr']), fold(o['en'])} | {fold(x) for x in o['autres']} | {fold(s) for s in o['sigles']}:
            return code
    return ''


def controle_numero(code, numero):
    """{'etat': 'conforme_indicatif' | 'a_verifier', 'message'} : jamais « invalide » (une expression ne prouve pas l'attribution)."""
    o = ORDRES.get(code)
    valeur = re.sub(r'\s+', '', str(numero or '')).upper()
    if not o:
        return {'etat': 'a_verifier', 'message': 'Ordre non reconnu : numéro à vérifier auprès de l’ordre %s.' % A_VERIFIER}
    if not o['format']:
        return {'etat': 'a_verifier', 'message': 'Format du numéro de membre non documenté pour %s : à vérifier à l’annuaire de l’ordre %s.'
                % (o['fr'], A_VERIFIER)}
    motif, libelle = o['format']
    if re.fullmatch(motif, valeur):
        return {'etat': 'conforme_indicatif', 'message': 'Forme conforme au format indicatif (%s) %s ; une forme correcte ne prouve pas '
                'l’attribution du numéro : vérifiez-le à l’annuaire de l’ordre.' % (libelle, A_VERIFIER)}
    return {'etat': 'a_verifier', 'message': 'Format atypique pour %s (%s %s) : à vérifier, jamais refusé pour sa forme.' % (o['fr'], libelle, A_VERIFIER)}


def sources(codes=None):
    """[(nom, adresse, vérifié)] des ordres demandés (tous les ordres hors Québec par défaut), puis la Fédération ; adresses https seulement."""
    codes = codes or [c for c, o in ORDRES.items() if o['hors_quebec']]
    out = []
    for code in codes:
        o = ORDRES.get(code)
        if not o:
            continue
        out.append(('%s (%s)' % (o['fr'], o['en']) if o['fr'] != o['en'] else o['fr'], o['site'], o['verifie']))
        if o['annuaire']:
            out.append(('%s : annuaire des membres' % o['fr'], o['annuaire'], o['verifie']))
    out.append((NATIONAL['nom'], NATIONAL['site'], NATIONAL['verifie']))
    return [x for x in out if x[1].startswith('https://')]


def _extrait(texte, m):
    debut = max(0, m.start() - 40)
    return texte[debut:m.end() + 40].replace('\n', ' ')


def decouvrir(texte):
    """Candidats canadiens trouvés par le CODE : [(champ, valeur, extrait)].

    - ordre et province : seulement si l'ordre est nommé en toutes lettres ;
    - numéro de membre : seulement si un ordre canadien est nommé dans le même document (sinon un « membre n° » d'un autre pays serait pris) ;
    - NEQ, NE, TPS/TVH (selon le libellé voisin), TVQ, Corporations Canada : libellé exprès exigé.
    """
    texte = str(texte or '')[:200_000]
    out = []
    cites = ordres_cites(texte)
    for code in cites:
        m = _MOTIFS[code].search(texte)
        out.append(('ca_ordre', ORDRES[code]['fr'], _extrait(texte, m)))
        if ORDRES[code]['hors_quebec']:
            out.append(('ca_province', code, _extrait(texte, m)))
    if cites or any(re.search(r'\b%s\b' % s, texte) for s in _SIGLES):
        for m in NUMERO_MEMBRE.finditer(texte):
            valeur = m.group(1).upper()
            if re.fullmatch(r'\d{9,}', valeur):        # un NE ou un numéro de taxe n'est pas un numéro de membre
                continue
            out.append(('ca_numero_membre', valeur, _extrait(texte, m)))
    for m in NEQ.finditer(texte):
        out.append(('ca_neq', re.sub(r'\s', '', m.group(1)), _extrait(texte, m)))
    for m in NE.finditer(texte):
        out.append(('ca_ne_federal', re.sub(r'\s', '', m.group(1)), _extrait(texte, m)))
    for m in TPS_TVH.finditer(texte):
        avant = fold(texte[max(0, m.start() - 40):m.start()])
        valeur = '%s RT%s' % (re.sub(r'\s', '', m.group(1)), m.group(2))
        if re.search(r'\b(tvh|hst)\b', avant):
            out.append(('ca_tvh', valeur, _extrait(texte, m)))
        elif re.search(r'\b(tps|gst)\b', avant):
            out.append(('ca_tps', valeur, _extrait(texte, m)))
        else:                                          # programme RT sans libellé : seul le NE (neuf chiffres) est sûr
            out.append(('ca_ne_federal', re.sub(r'\s', '', m.group(1)), _extrait(texte, m)))
    for m in TVQ.finditer(texte):
        out.append(('ca_tvq', '%s TQ%s' % (m.group(1), m.group(2)), _extrait(texte, m)))
    for m in CORPORATIONS.finditer(texte):
        out.append(('ca_corporations_canada', m.group(1), _extrait(texte, m)))
    return out

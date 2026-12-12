"""5.6.120 (lot QA, Q1 — priorité sécurité) : motifs de masquage partagés par tous les filtres qui masquent avant un envoi externe.

Un seul module de motifs, au lieu d'expressions dispersées : ``pseudo540`` (pseudonymisation réversible avant une IA externe, via
``Model._leaf``), ``legal_research`` (requête juridique anonymisée), ``hybrid400`` (anonymisation des envois hybrides), ``savoir5659``
(savoir-faire partagé), ``signalement5636`` (signalement d'anomalie), ``evaluation410`` et ``entrainement56119`` (contrôle des cas et
des données d'entraînement), ``apprentissage5651`` et ``corrections56119`` (exemples rendus anonymes).

Deux familles, TOUJOURS cumulées (un cabinet québécois masque aussi les formats français, un client peut être français ; et inversement) ;
le profil de juridiction (``juridiction56120.familles_masquage``) ne choisit que l'ordre :

- ``FR`` : téléphone (+33 / 0X), NIR, IBAN, carte bancaire, SIRET, SIREN mentionné ;
- ``CA`` : téléphone nord-américain (``514 555-0100``, ``(514) 555-0100``, ``+1 514 …``), NAS (9 chiffres, contrôle de Luhn ; mentionné :
  masqué même avec une clé fausse), NEQ (10 chiffres, préfixe 11, 22 ou 33 : format seulement, aucune clé officielle publiée), NE fédéral
  (9 chiffres et compte de programme ``RT0001``, ``TQ0001``…), code postal (``A1A 1A1``), adresse (« rue », « boulevard », « chemin »,
  « rang », « avenue », « Street », « Avenue »…), carte d'assurance maladie du Québec (4 lettres et 8 chiffres, date plausible), permis de
  conduire du Québec (1 lettre et 12 chiffres), coordonnées bancaires canadiennes (transit 5 chiffres, institution 3, compte).

Faux positifs évités : un nombre suivi d'une devise ou d'un pourcentage (``123 456 789 $``, ``1100000000 €``) n'est jamais un identifiant ;
les dates (``2026-12-08``, ``08/12/2026``) et les montants ne correspondent à aucun motif (groupes de 3 chiffres pour les milliers, jamais
3-3-4 ; un compte bancaire exige le mot « compte » et 7 à 12 chiffres d'un seul tenant).

Interface : ``motifs(familles)``, ``reperer(texte, familles)`` (intervalles non chevauchants), ``masquer(texte, remplacement, familles)``,
``contient(texte, familles)``. Aucune donnée n'est journalisée ici.
"""
from collections import namedtuple
import re

Motif = namedtuple('Motif', 'nom famille categorie regex groupe valider')
FAMILLES = ('FR', 'CA')
ETIQUETTES = {'TELEPHONE': 'TÉLÉPHONE', 'NUMERO': 'NUMÉRO', 'ADRESSE': 'ADRESSE', 'IBAN': 'IBAN'}
LIBELLES = {'telephone_fr': 'téléphone français', 'nir': 'NIR', 'iban': 'IBAN', 'carte': 'carte bancaire', 'siret': 'SIRET',
            'siren_mention': 'SIREN', 'ne_federal': 'numéro d’entreprise fédéral', 'banque_ca': 'coordonnées bancaires canadiennes',
            'telephone_ca': 'téléphone', 'nas_mention': 'NAS', 'nas': 'NAS', 'neq': 'NEQ', 'ramq': 'assurance maladie (RAMQ)',
            'permis_qc': 'permis de conduire du Québec', 'code_postal_ca': 'code postal canadien', 'adresse_ca': 'adresse postale',
            'adresse_en': 'adresse postale', 'transit_ca': 'transit bancaire', 'institution_ca': 'institution financière', 'compte_ca': 'compte bancaire'}

# Un nombre suivi d'une devise, d'un pourcentage ou d'une unité n'est pas un identifiant.
_PAS_MONTANT = r'(?![\d,]|\.\d|\s*(?:\$|€|%|k\$|M\$|k€|M€|CAD\b|USD\b|EUR\b|dollars?\b|euros?\b))'

# ------------------------------------------------------------------------------------------------ famille FR (expressions de ``pseudo540``)
TELEPHONE_FR = re.compile(r'(?<![\d+])(?:(?:\+|00)33[ .-]?[1-9]|0[1-9])(?:[ .-]?\d{2}){4}(?!\d)')
# variante des filtres simples (``savoir5659``, ``signalement5636``, ``evaluation410``, ``entrainement56119``, ``hybrid400``) : tout blanc
# entre les groupes (espace insécable, retour à la ligne), forme la plus large des expressions qu'ils employaient
TELEPHONE_FR_LARGE = re.compile(r'(?<![\d+])(?:(?:\+|00)33\s?[1-9]|0[1-9])(?:[\s.-]?\d{2}){4}(?!\d)')
TELEPHONE_INTL = re.compile(r'(?<![\d+])\+(?!33)\d{2,3}(?:[ .-]?\d{2,4}){3,5}(?!\d)')
NIR = re.compile(r'(?<!\d)[1-478][ .\-]?\d{2}[ .\-]?(?:0[1-9]|1[0-2]|[2-9]\d)[ .\-]?(?:\d{2}|2[AB])[ .\-]?\d{3}[ .\-]?\d{3}'
                 r'(?:[ .\-]?\d{2})?(?!\d)')
IBAN = re.compile(r'\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){3,7}(?:[ ]?[A-Z0-9]{1,3})?\b')
CARTE = re.compile(r'\b(?:\d{4}[ -]){3}\d{4}\b')
SIRET = re.compile(r'\b\d{3}[ ]?\d{3}[ ]?\d{3}[ ]?\d{5}\b')
SIREN_MENTION = re.compile(r'(?i)(?:siren|rcs[^\d\n]{0,30})\s*:?\s*(\d{3}[ ]?\d{3}[ ]?\d{3})\b')

# ------------------------------------------------------------------------------------------------ famille CA
_SEP = r'[ .\-\u00a0]'
TELEPHONE_CA = re.compile(r'(?<![\w+])(?:(?:\+\s?1|1)%s?)?(?:\(\s?[2-9]\d{2}\s?\)%s?|[2-9]\d{2}%s)[2-9]\d{2}%s\d{4}(?!\d)'
                          r'|(?<![\w+])\+1[2-9]\d{2}[2-9]\d{6}(?!\d)' % (_SEP, _SEP, _SEP, _SEP))
NE_FEDERAL = re.compile(r'(?<![\w])\d{3}\s?\d{3}\s?\d{3}\d?\s?(?:RT|RC|RP|RR|RZ|RM|RD|RG|RN|IC|TQ)\s?\d{4}(?!\d)')
BANQUE_CA = re.compile(r'(?<![\d\-/.])\d{5}[ \-]\d{3}[ \-]\d{7,12}(?!\d|[\-/.]\d)')
NAS_MENTION = re.compile(r"(?i)\b(?:NAS|num[ée]ro d.assurance sociale|SIN|social insurance number)\s*(?:n[°o]\.?\s*|#\s*)?:?\s*"
                         r'(\d{3}[ \-]?\d{3}[ \-]?\d{3})(?!\d)')
NAS = re.compile(r'(?<![\d,.\-/])([1-79]\d{2})([ \-]?)(\d{3})\2(\d{3})' + _PAS_MONTANT)
NEQ = re.compile(r'(?<![\d,.\-/])(?:11|22|33)\d{8}' + _PAS_MONTANT + r'|(?i:\bNEQ\b)\s*(?:n[°o]\.?\s*|#\s*)?:?\s*(\d{4}[ ]?\d{3}[ ]?\d{3})(?!\d)')
RAMQ = re.compile(r'(?<![A-Za-z0-9])[A-Z]{4}[ \-]?\d{4}[ \-]?\d{4}(?![A-Za-z0-9])')
PERMIS_QC = re.compile(r'(?<![A-Za-z0-9])[A-Z]\d{4}[ \-]?\d{6}[ \-]?\d{2}(?![A-Za-z0-9])')
CODE_POSTAL_CA = re.compile(r'(?<![A-Za-z0-9])[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z][ \-\u00a0]?\d[ABCEGHJ-NPRSTV-Z]\d(?![A-Za-z0-9])')
_VOIES_FR = (r'rue|boulevard|boul\.|bd|chemin|ch\.|rang|avenue|av\.|route|mont[ée]e|c[ôo]te|croissant|place|promenade|terrasse|ruelle|'
             r'carr[ée]|all[ée]e|impasse|autoroute|sentier')
ADRESSE_CA = re.compile(r"(?<![\w/.,])\d{1,6}(?:-\d{1,4})?[A-Za-z]?,?\s+(?:\d{1,2}(?:e|er|re|ème)\s+)?(?i:%s)\b[^\n\x1c-\x1e,;()]{0,60}?"
                        r"(?=\s*(?:[,;()\n\x1c-\x1e]|$|\.\s|[–-]\s|\(|[A-Z]\d[A-Z]))" % _VOIES_FR)
ADRESSE_EN = re.compile(r"(?<![\w/.,])\d{1,6}(?:-\d{1,4})?[A-Za-z]?\s+(?:[A-Z0-9][\w'’.\-]*\s+){1,4}"
                        r"(?:Street|St\.|Avenue|Ave\.?|Road|Rd\.?|Boulevard|Blvd\.?|Drive|Dr\.|Lane|Ln\.?|Crescent|Cres\.?|Court|Ct\.?|Way|Place|Pl\.|"
                        r"Terrace|Parkway|Highway|Hwy\.?)(?:\s+(?:North|South|East|West|N\.?|S\.?|E\.?|W\.?))?(?![\w])")
TRANSIT_CA = re.compile(r'(?i)\b(?:no\.?\s+de\s+transit|transit|succursale|branch)\s*(?:n[°o]\.?\s*|#\s*|no\.?\s*)?:?\s*(\d{5})(?!\d)')
INSTITUTION_CA = re.compile(r'(?i)\binstitution(?:\s+financi[èe]re)?\s*(?:n[°o]\.?\s*|#\s*|no\.?\s*)?:?\s*(\d{3})(?!\d)')
COMPTE_CA = re.compile(r'(?i)\b(?:compte|folio|account)(?:\s+bancaire)?\s*(?:n[°o]\.?\s*|#\s*|no\.?\s*)?:?\s*(\d{7,12})(?!\d|[/.\-]\d)')


def luhn(chiffres):
    chiffres = re.sub(r'\D', '', str(chiffres or ''))
    if not chiffres:
        return False
    total = 0
    for i, c in enumerate(reversed(chiffres)):
        n = int(c) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def nas_valide(valeur):
    """NAS : 9 chiffres, premier chiffre 1 à 7 ou 9, clé de Luhn."""
    c = re.sub(r'\D', '', str(valeur or ''))
    return len(c) == 9 and c[0] in '12345679' and luhn(c)


def ramq_plausible(valeur):
    """Carte d'assurance maladie : AAAA AAMM JJNN ; mois 01-12 (51-62 pour une femme), jour 01-31 (format seulement)."""
    c = re.sub(r'[\s\-]', '', str(valeur or ''))
    if not re.fullmatch(r'[A-Z]{4}\d{8}', c):
        return False
    mois, jour = int(c[6:8]), int(c[8:10])
    return (1 <= mois <= 12 or 51 <= mois <= 62) and 1 <= jour <= 31


def neq_format(valeur):
    c = re.sub(r'\D', '', str(valeur or ''))
    return len(c) == 10 and c[:2] in ('11', '22', '33')


MOTIFS = {
    'FR': (Motif('telephone_fr', 'FR', 'TELEPHONE', TELEPHONE_FR, 0, None),
           Motif('iban', 'FR', 'IBAN', IBAN, 0, None),
           Motif('nir', 'FR', 'NUMERO', NIR, 0, None),
           Motif('carte', 'FR', 'NUMERO', CARTE, 0, None),
           Motif('siret', 'FR', 'NUMERO', SIRET, 0, None),
           Motif('siren_mention', 'FR', 'NUMERO', SIREN_MENTION, 1, None)),
    'CA': (Motif('ne_federal', 'CA', 'NUMERO', NE_FEDERAL, 0, None),
           Motif('banque_ca', 'CA', 'NUMERO', BANQUE_CA, 0, None),
           Motif('telephone_ca', 'CA', 'TELEPHONE', TELEPHONE_CA, 0, None),
           Motif('nas_mention', 'CA', 'NUMERO', NAS_MENTION, 1, None),
           Motif('nas', 'CA', 'NUMERO', NAS, 0, nas_valide),
           Motif('neq', 'CA', 'NUMERO', NEQ, 0, None),
           Motif('ramq', 'CA', 'NUMERO', RAMQ, 0, ramq_plausible),
           Motif('permis_qc', 'CA', 'NUMERO', PERMIS_QC, 0, None),
           Motif('code_postal_ca', 'CA', 'ADRESSE', CODE_POSTAL_CA, 0, None),
           Motif('adresse_ca', 'CA', 'ADRESSE', ADRESSE_CA, 0, None),
           Motif('adresse_en', 'CA', 'ADRESSE', ADRESSE_EN, 0, None),
           Motif('transit_ca', 'CA', 'NUMERO', TRANSIT_CA, 1, None),
           Motif('institution_ca', 'CA', 'NUMERO', INSTITUTION_CA, 1, None),
           Motif('compte_ca', 'CA', 'NUMERO', COMPTE_CA, 1, None)),
}


def familles_ordonnees(familles=None):
    """Familles demandées d'abord, puis toutes les autres (motifs cumulés) ; ``familles`` : ``('CA',)``, ``('CA', 'FR')``…"""
    demandees = [f for f in (familles or ()) if f in MOTIFS]
    return tuple(dict.fromkeys(demandees + list(FAMILLES)))


def motifs(familles=None, seulement=False):
    """Motifs dans l'ordre d'application ; ``seulement`` : les familles demandées seules (usage interne de ``pseudo540``)."""
    ordre = tuple(f for f in (familles or ()) if f in MOTIFS) if seulement else familles_ordonnees(familles)
    return tuple(m for f in ordre for m in MOTIFS[f])


def _groupe(m, motif):
    if motif.groupe:
        return motif.groupe
    if motif.nom == 'neq' and m.group(1):   # « NEQ : 1100 000 000 » : le numéro seul
        return 1
    return 0


def reperer(texte, familles=None, seulement=False):
    """[(début, fin, motif)] non chevauchants, triés : le premier motif qui couvre un passage l'emporte (ordre de ``motifs``)."""
    texte = str(texte or '')
    pris = []
    for motif in motifs(familles, seulement):
        for m in motif.regex.finditer(texte):
            g = _groupe(m, motif)
            a, b = m.span(g)
            if a < 0 or a == b:
                continue
            valeur = texte[a:b]
            if motif.valider is not None and not motif.valider(valeur):
                continue
            if any(a < y and x < b for x, y, _ in pris):
                continue
            pris.append((a, b, motif))
    return sorted(pris, key=lambda t: t[0])


def remplacement_defaut(motif, valeur):
    return '[%s]' % ETIQUETTES.get(motif.categorie, motif.categorie)


def masquer(texte, remplacement=None, familles=None, seulement=False):
    """(texte masqué, {nom du motif: nombre}) ; ``remplacement(motif, valeur)`` donne le marqueur (``[TÉLÉPHONE]`` par défaut)."""
    texte = str(texte or '')
    remplacement = remplacement or remplacement_defaut
    out, dernier, compte = [], 0, {}
    for a, b, motif in reperer(texte, familles, seulement):
        out.append(texte[dernier:a])
        out.append(remplacement(motif, texte[a:b]))
        compte[motif.nom] = compte.get(motif.nom, 0) + 1
        dernier = b
    out.append(texte[dernier:])
    return ''.join(out), compte


def contient(texte, familles=None, seulement=False):
    """Vrai si le texte contient encore une donnée d'un des formats (contrôle avant un envoi ou un enregistrement)."""
    return bool(reperer(texte, familles, seulement))


def trouves(texte, familles=None):
    """Noms lisibles des formats trouvés (jamais les valeurs) : pour un message d'erreur."""
    return sorted({LIBELLES.get(m.nom, m.nom) for _, _, m in reperer(texte, familles)})

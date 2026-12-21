"""5.6.120 (lot QA2, cahier Québec § 15.2) : identités, coordonnées, banque, montants et dates aux formats canadiens et français.

Fonctions pures (aucune écriture, aucun réseau), employées par le profil du cabinet et du dossier (``profil56120``), la facturation et les
contrôles rendus conditionnels au profil :

- ``IDENTIFIANTS`` : NEQ (Registraire des entreprises du Québec), NE fédéral (Agence du revenu du Canada), numéro de société de Corporations
  Canada, SIREN et SIRET (INSEE), TVA intracommunautaire, autre identifiant ; chacun avec son **organisme d'origine**. ``identifiant(type,
  valeur, organisme)`` normalise et contrôle le FORMAT seulement (aucune clé officielle n'est publiée pour le NEQ ni pour le NE : aucune
  n'est inventée) ; une forme douteuse donne un avertissement, jamais un refus muet.
- ``INSCRIPTIONS`` : TPS et TVH (NE + ``RT`` + 4 chiffres), TVQ (10 chiffres + ``TQ`` + 4 chiffres) ; numéros saisis, aucun calcul de taxe ici.
- ``PROVINCES`` (13 provinces et territoires, libellés français et anglais), ``code_postal_ca`` (``A1A 1A1``), ``code_postal_fr`` (5 chiffres,
  appliqué SEULEMENT à une adresse française), ``telephone`` (nord-américain, français ou international ; cumulés, sans ambiguïté : un
  numéro nord-américain ne commence jamais par 0 ni 1 après l'indicatif).
- ``banque_ca`` (transit 5 chiffres, institution 3, compte 7 à 12) : **aucun IBAN n'est exigé** pour des coordonnées canadiennes.
- ``montant(centimes, devise, locale)`` : ``fr-CA`` → ``1 234,56 $`` ; ``en-CA`` → ``$1,234.56`` ; ``fr-FR`` → ``1 234,56 €``.
- ``date_affichee(iso, locale)`` : affichage non ambigu (``AAAA-MM-JJ`` au Canada, ``JJ/MM/AAAA`` en France) ; ``date_longue``.

Rien ici ne déduit un régime juridique d'une langue, d'une adresse, d'un code postal ou d'un indicatif téléphonique.
"""
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re

PROVINCES = {
    'AB': ('Alberta', 'Alberta'), 'BC': ('Colombie-Britannique', 'British Columbia'), 'MB': ('Manitoba', 'Manitoba'),
    'NB': ('Nouveau-Brunswick', 'New Brunswick'), 'NL': ('Terre-Neuve-et-Labrador', 'Newfoundland and Labrador'),
    'NS': ('Nouvelle-Écosse', 'Nova Scotia'), 'NT': ('Territoires du Nord-Ouest', 'Northwest Territories'), 'NU': ('Nunavut', 'Nunavut'),
    'ON': ('Ontario', 'Ontario'), 'PE': ('Île-du-Prince-Édouard', 'Prince Edward Island'), 'QC': ('Québec', 'Quebec'),
    'SK': ('Saskatchewan', 'Saskatchewan'), 'YT': ('Yukon', 'Yukon'),
}
TERRITOIRES = ('NT', 'NU', 'YT')
# Fuseaux proposés au choix pour un bureau (jamais déduits de la province : un bureau peut suivre un autre fuseau).
FUSEAUX_BUREAUX = ('America/St_Johns', 'America/Halifax', 'America/Moncton', 'America/Toronto', 'America/Winnipeg', 'America/Regina',
                   'America/Edmonton', 'America/Vancouver', 'America/Whitehorse', 'America/Yellowknife', 'America/Iqaluit', 'Europe/Paris',
                   'Europe/Brussels', 'UTC')
LANGUES = {'fr': 'Français', 'en': 'Anglais', 'es': 'Espagnol', 'de': 'Allemand'}
DEVISES = {'CAD': 'Dollar canadien (CAD)', 'EUR': 'Euro (EUR)', 'USD': 'Dollar américain (USD)'}
LOCALES = {'fr-CA': 'Français (Canada) : 1 234,56 $', 'en-CA': 'Anglais (Canada) : $1,234.56', 'fr-FR': 'Français (France) : 1 234,56 €'}


class Invalide(ValueError):
    """Valeur refusée ; ``str(ex)`` est un message lisible (jamais la valeur saisie)."""


# ------------------------------------------------------------------------------------------------ identifiants d'entreprise
IDENTIFIANTS = {
    'neq': {'libelle': 'NEQ (numéro d’entreprise du Québec)', 'organisme': 'Registraire des entreprises du Québec', 'pays': 'CA'},
    'ne_federal': {'libelle': 'NE (numéro d’entreprise fédéral)', 'organisme': 'Agence du revenu du Canada', 'pays': 'CA'},
    'corporations_canada': {'libelle': 'Numéro de société (Corporations Canada)',
                            'organisme': 'Corporations Canada (Innovation, Sciences et Développement économique Canada)', 'pays': 'CA'},
    'siren': {'libelle': 'SIREN', 'organisme': 'INSEE (répertoire Sirene)', 'pays': 'FR'},
    'siret': {'libelle': 'SIRET', 'organisme': 'INSEE (répertoire Sirene)', 'pays': 'FR'},
    'tva_ue': {'libelle': 'Numéro de TVA intracommunautaire', 'organisme': 'Administration fiscale de l’État membre', 'pays': 'UE'},
    # 5.6.128 (lot A, A3) : Espagne et Allemagne (format et clé de contrôle quand elle existe ; jamais une vérification au registre)
    'nif_es': {'libelle': 'NIF / NIE / CIF (Espagne)', 'organisme': 'Agencia Tributaria', 'pays': 'ES'},
    'ust_idnr': {'libelle': 'USt-IdNr (numéro de TVA allemand)', 'organisme': 'Bundeszentralamt für Steuern', 'pays': 'DE'},
    'steuernummer': {'libelle': 'Steuernummer (numéro fiscal allemand)', 'organisme': 'Finanzamt', 'pays': 'DE'},
    'w_idnr': {'libelle': 'W-IdNr (numéro d’identification économique allemand)', 'organisme': 'Bundeszentralamt für Steuern', 'pays': 'DE'},
    'autre': {'libelle': 'Autre identifiant', 'organisme': '', 'pays': ''},
}
INSCRIPTIONS = {
    'tps': {'libelle': 'TPS (taxe sur les produits et services)', 'organisme': 'Agence du revenu du Canada', 'exemple': '123456789 RT0001'},
    'tvq': {'libelle': 'TVQ (taxe de vente du Québec)', 'organisme': 'Revenu Québec', 'exemple': '1234567890 TQ0001'},
    'tvh': {'libelle': 'TVH (taxe de vente harmonisée)', 'organisme': 'Agence du revenu du Canada', 'exemple': '123456789 RT0001'},
}
PROGRAMMES_ARC = ('RT', 'RC', 'RP', 'RR', 'RZ', 'RM', 'RD', 'RG', 'RN', 'IC')


def _compact(valeur):
    return re.sub(r'[\s.\- ]', '', str(valeur or '')).upper()


def cle_tva_fr(siren):
    """5.6.128 (lot A, A3) : clé de la TVA française tirée du SIREN : (12 + 3 × (SIREN mod 97)) mod 97, sur deux chiffres."""
    return '%02d' % ((12 + 3 * (int(siren) % 97)) % 97)


NIF_LETTRES = 'TRWAGMYFPDXBNJZSQVHLCKE'


def nif_es_valide(c):
    """DNI (8 chiffres + lettre), NIE (X, Y ou Z + 7 chiffres + lettre) ou CIF (lettre + 7 chiffres + contrôle) : clé vérifiée."""
    m = re.fullmatch(r'(\d{8})([A-Z])', c)
    if m:
        return NIF_LETTRES[int(m.group(1)) % 23] == m.group(2)
    m = re.fullmatch(r'([XYZ])(\d{7})([A-Z])', c)
    if m:
        return NIF_LETTRES[int(str('XYZ'.index(m.group(1))) + m.group(2)) % 23] == m.group(3)
    m = re.fullmatch(r'([ABCDEFGHJNPQRSUVW])(\d{7})([0-9A-J])', c)
    if m:
        chiffres = m.group(2)
        pairs = sum(int(chiffres[i]) for i in (1, 3, 5))
        impairs = sum(sum(divmod(int(chiffres[i]) * 2, 10)) for i in (0, 2, 4, 6))
        controle = (10 - (pairs + impairs) % 10) % 10
        return m.group(3) in (str(controle), 'JABCDEFGHI'[controle])
    return None


def ust_idnr_valide(c):
    """USt-IdNr : DE + 9 chiffres, dernier chiffre de contrôle selon ISO 7064 MOD 11,10."""
    m = re.fullmatch(r'DE(\d{9})', c)
    if not m:
        return None
    produit = 10
    for ch in m.group(1)[:8]:
        somme = (int(ch) + produit) % 10 or 10
        produit = (2 * somme) % 11
    controle = (11 - produit) % 10
    return controle == int(m.group(1)[8])


def luhn(chiffres):
    c = re.sub(r'\D', '', str(chiffres or ''))
    if not c:
        return False
    total = 0
    for i, ch in enumerate(reversed(c)):
        n = int(ch) * (2 if i % 2 else 1)
        total += n - 9 if n > 9 else n
    return total % 10 == 0


def identifiant(type_, valeur, organisme=''):
    """{'type', 'libelle', 'valeur', 'organisme', 'avertissement'} ; ``Invalide`` si le format est impossible. Format seulement."""
    if type_ not in IDENTIFIANTS:
        raise Invalide('Type d’identifiant inconnu.')
    spec = IDENTIFIANTS[type_]
    brut = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    if not brut:
        raise Invalide('Indiquez le numéro.')
    if len(brut) > 40:
        raise Invalide('Numéro trop long.')
    c = _compact(brut)
    avert = ''
    if type_ == 'neq':
        if not re.fullmatch(r'\d{10}', c):
            raise Invalide('NEQ : dix chiffres attendus.')
        if c[:2] not in ('11', '22', '33'):
            avert = 'NEQ inhabituel (il commence d’ordinaire par 11, 22 ou 33) : vérifiez-le au registre.'
        normal = c
    elif type_ == 'ne_federal':
        m = re.fullmatch(r'(\d{9})(?:([A-Z]{2})(\d{4}))?', c)
        if not m or (m.group(2) and m.group(2) not in PROGRAMMES_ARC + ('TQ',)):
            raise Invalide('NE : neuf chiffres, suivis au besoin du compte de programme (par exemple RT0001).')
        normal = m.group(1) + ((' %s%s' % (m.group(2), m.group(3))) if m.group(2) else '')
    elif type_ == 'corporations_canada':
        if not re.fullmatch(r'\d{7,9}', c):
            raise Invalide('Numéro de société de Corporations Canada : sept à neuf chiffres.')
        normal = c
    elif type_ == 'siren':
        if not re.fullmatch(r'\d{9}', c) or c == '000000000':
            raise Invalide('SIREN : neuf chiffres.')
        if not luhn(c):
            avert = 'La clé de contrôle du SIREN ne correspond pas : vérifiez le numéro.'
        normal = c
    elif type_ == 'siret':
        if not re.fullmatch(r'\d{14}', c):
            raise Invalide('SIRET : quatorze chiffres.')
        if not luhn(c) and not c.startswith('356000000'):   # 5.6.128 (A3) : clé de Luhn (La Poste a sa propre règle)
            avert = 'La clé de contrôle du SIRET ne correspond pas : vérifiez le numéro.'
        normal = c
    elif type_ == 'tva_ue':
        if not re.fullmatch(r'[A-Z]{2}[0-9A-Z]{2,13}', c):
            raise Invalide('Numéro de TVA intracommunautaire : code du pays et numéro.')
        if c.startswith('FR'):   # 5.6.128 (A3) : clé française calculée depuis le SIREN
            m = re.fullmatch(r'FR([0-9A-Z]{2})(\d{9})', c)
            if not m:
                raise Invalide('TVA française : FR, deux caractères de clé, puis le SIREN (neuf chiffres).')
            if m.group(1).isdigit() and m.group(1) != cle_tva_fr(m.group(2)):
                avert = 'La clé de la TVA française ne correspond pas au SIREN (attendue : %s).' % cle_tva_fr(m.group(2))
        elif c.startswith('DE') and ust_idnr_valide(c) is False:
            avert = 'La clé de contrôle du numéro de TVA allemand ne correspond pas : vérifiez le numéro.'
        normal = c
    elif type_ == 'nif_es':
        ok = nif_es_valide(c)
        if ok is None:
            raise Invalide('NIF, NIE ou CIF : 8 chiffres et une lettre, X/Y/Z, 7 chiffres et une lettre, ou une lettre, 7 chiffres et un contrôle.')
        if not ok:
            avert = 'La lettre ou le chiffre de contrôle ne correspond pas : vérifiez le numéro.'
        normal = c
    elif type_ == 'ust_idnr':
        ok = ust_idnr_valide(c)
        if ok is None:
            raise Invalide('USt-IdNr : DE suivi de neuf chiffres.')
        if not ok:
            avert = 'La clé de contrôle de l’USt-IdNr ne correspond pas : vérifiez le numéro.'
        normal = c
    elif type_ == 'steuernummer':
        chiffres = re.sub(r'[/\s.\-]', '', str(valeur or ''))
        if not re.fullmatch(r'\d{10,13}', chiffres):
            raise Invalide('Steuernummer : dix à treize chiffres (barres obliques permises).')
        normal = re.sub(r'\s+', '', brut)
    elif type_ == 'w_idnr':
        if not re.fullmatch(r'DE\d{9}(\d{5})?', c):
            raise Invalide('W-IdNr : DE, neuf chiffres, puis au besoin les cinq chiffres du critère de distinction.')
        normal = c
    else:
        if any(ord(x) < 32 for x in brut):
            raise Invalide('Caractère refusé.')
        normal = brut
    org = re.sub(r'\s+', ' ', str(organisme or '')).strip()[:160] or spec['organisme']
    if not org:
        raise Invalide('Indiquez l’organisme qui a attribué ce numéro.')
    return {'type': type_, 'libelle': spec['libelle'], 'valeur': normal, 'organisme': org, 'avertissement': avert}


def inscription(type_, valeur):
    """Numéro d'inscription aux taxes (TPS, TVQ, TVH) normalisé, ``''`` si vide ; ``Invalide`` si la forme est impossible. Aucun calcul."""
    c = _compact(valeur)
    if not c:
        return ''
    if type_ in ('tps', 'tvh'):
        m = re.fullmatch(r'(\d{9})RT(\d{4})', c)
        if not m:
            raise Invalide('%s : neuf chiffres, puis RT et quatre chiffres (par exemple 123456789 RT0001).' % type_.upper())
        return '%s RT%s' % (m.group(1), m.group(2))
    if type_ == 'tvq':
        m = re.fullmatch(r'(\d{10})TQ(\d{4})', c)
        if not m:
            raise Invalide('TVQ : dix chiffres, puis TQ et quatre chiffres (par exemple 1234567890 TQ0001).')
        return '%s TQ%s' % (m.group(1), m.group(2))
    raise Invalide('Inscription inconnue.')


def numero_taxe_canadien(valeur):
    """Vrai pour un numéro de TPS/TVH (``123456789RT0001``) ou de TVQ (``1234567890TQ0001``), espaces ignorés."""
    c = _compact(valeur)
    return bool(re.fullmatch(r'\d{9}RT\d{4}|\d{10}TQ\d{4}', c))


# ------------------------------------------------------------------------------------------------ coordonnées
def province(code):
    """Code de province ou de territoire (``QC``), ``''`` si vide ; ``Invalide`` si inconnu."""
    c = str(code or '').strip().upper()
    if not c:
        return ''
    if c not in PROVINCES:
        raise Invalide('Province ou territoire inconnu.')
    return c


def libelle_province(code, langue='fr'):
    p = PROVINCES.get(str(code or '').upper())
    return (p[1] if langue == 'en' else p[0]) if p else ''


def code_postal_ca(valeur):
    """``H0H 0H0`` normalisé, ``''`` si vide ; ``Invalide`` si la forme n'est pas canadienne."""
    c = _compact(valeur)
    if not c:
        return ''
    if not re.fullmatch(r'[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z]\d[ABCEGHJ-NPRSTV-Z]\d', c):
        raise Invalide('Code postal canadien : lettre, chiffre, lettre, espace, chiffre, lettre, chiffre (par exemple H0H 0H0).')
    return c[:3] + ' ' + c[3:]


def code_postal_fr(valeur):
    """Cinq chiffres, pour une adresse FRANÇAISE seulement ; ``''`` si vide."""
    c = re.sub(r'\s', '', str(valeur or ''))
    if not c:
        return ''
    if not re.fullmatch(r'\d{5}', c):
        raise Invalide('Code postal français : cinq chiffres.')
    return c


def code_postal(valeur, pays):
    """Contrôle selon le pays DE L'ADRESSE (jamais selon le profil du cabinet) : CA, FR, sinon texte court sans contrôle de forme."""
    if pays == 'CA':
        return code_postal_ca(valeur)
    if pays == 'FR':
        return code_postal_fr(valeur)
    v = re.sub(r'\s+', ' ', str(valeur or '')).strip()
    if len(v) > 12 or any(ord(x) < 32 for x in v):
        raise Invalide('Code postal trop long.')
    return v


def telephone(valeur):
    """{'e164', 'affiche'} pour un numéro nord-américain (``514 555-0100``, ``+1 514…``), français (0X XX XX XX XX) ou international ;
    ``None`` si vide ; ``Invalide`` sinon. Aucun régime n'en est déduit."""
    brut = str(valeur or '').strip()
    if not brut:
        return None
    s = re.sub(r'[\s.()\- ]', '', brut)
    if s.startswith('00'):
        s = '+' + s[2:]
    m = re.fullmatch(r'(?:\+?1)?([2-9]\d{2})([2-9]\d{2})(\d{4})', s)
    if m:
        return {'e164': '+1' + ''.join(m.groups()), 'affiche': '%s %s-%s' % m.groups()}
    if re.fullmatch(r'0[1-9]\d{8}', s):
        return {'e164': '+33' + s[1:], 'affiche': ' '.join(s[i:i + 2] for i in range(0, 10, 2))}
    if re.fullmatch(r'\+[1-9]\d{7,14}', s):
        return {'e164': s, 'affiche': brut[:30]}
    raise Invalide('Numéro de téléphone illisible (par exemple 514 555-0100 ou +1 514 555-0100).')


def telephone_e164(valeur):
    """Forme internationale du numéro, ``None`` si vide ou illisible (pour un envoi : rappel, SMS)."""
    try:
        t = telephone(valeur)
    except Invalide:
        return None
    return t['e164'] if t else None


# ------------------------------------------------------------------------------------------------ banque
def banque_ca(transit, institution, compte):
    """Coordonnées bancaires canadiennes normalisées {'transit', 'institution', 'compte'} ; toutes vides : ``{}`` ; ``Invalide`` avec le
    nom du champ fautif en tête du message (``transit:…``). Aucun IBAN n'est exigé."""
    t, i, c = (re.sub(r'[\s\-]', '', str(x or '')) for x in (transit, institution, compte))
    if not (t or i or c):
        return {}
    if not re.fullmatch(r'\d{5}', t):
        raise Invalide('transit:Numéro de transit (succursale) : cinq chiffres.')
    if not re.fullmatch(r'\d{3}', i):
        raise Invalide('institution:Numéro d’institution financière : trois chiffres.')
    if not re.fullmatch(r'\d{7,12}', c):
        raise Invalide('compte:Numéro de compte : sept à douze chiffres.')
    return {'transit': t, 'institution': i, 'compte': c}


def masquer_compte(b):
    """Forme affichable sans le numéro complet : « transit 12345, institution 999, compte •••4321 »."""
    if not b:
        return ''
    return 'transit %s, institution %s, compte •••%s' % (b['transit'], b['institution'], b['compte'][-4:])


# ------------------------------------------------------------------------------------------------ montants et dates
_ESP = ' '


def _groupes(entier, sep):
    s = str(entier)
    out = []
    while len(s) > 3:
        out.insert(0, s[-3:])
        s = s[:-3]
    out.insert(0, s)
    return sep.join(out)


def montant(centimes, devise='CAD', locale='fr-CA'):
    """Montant mis en forme selon la locale ; ``centimes`` entier (jamais de flottant)."""
    n = int(centimes)
    signe = '-' if n < 0 else ''
    n = abs(n)
    entier, cents = divmod(n, 100)
    devise = str(devise or 'CAD').upper()
    if locale == 'en-CA':
        symbole = {'CAD': '$', 'USD': 'US$', 'EUR': '€'}.get(devise, devise + ' ')
        return '%s%s%s.%02d' % (signe, symbole, _groupes(entier, ','), cents)
    # 5.6.121 (lot PF) : formats des profils « cadrage seulement » (point décimal en anglais, point des milliers en allemand et en espagnol)
    if locale in ('en-GB', 'en-US'):
        symbole = {'GBP': '£', 'USD': '$', 'EUR': '€'}.get(devise, devise + ' ')
        return '%s%s%s.%02d' % (signe, symbole, _groupes(entier, ','), cents)
    if locale in ('de-DE', 'es-ES'):
        symbole = {'EUR': '€', 'GBP': '£', 'USD': '$'}.get(devise, devise)
        return '%s%s,%02d%s%s' % (signe, _groupes(entier, '.'), cents, _ESP, symbole)
    symbole = {'CAD': '$', 'USD': '$' + _ESP + 'US', 'EUR': '€'}.get(devise, devise)
    return '%s%s,%02d%s%s' % (signe, _groupes(entier, _ESP), cents, _ESP, symbole)


def centimes(texte):
    """« 1 234,56 », « 1,234.56 », « 1234.5 » → 123456 (Decimal, arrondi au centime) ; ``Invalide`` sinon."""
    s = re.sub(r'[\s  $€]|CAD|EUR|USD', '', str(texte or ''))
    if re.fullmatch(r'-?\d{1,3}(,\d{3})+(\.\d{1,2})?', s):
        s = s.replace(',', '')
    elif re.fullmatch(r'-?\d+(,\d{1,2})?', s):
        s = s.replace(',', '.')
    if not re.fullmatch(r'-?\d+(\.\d{1,2})?', s):
        raise Invalide('Montant illisible.')
    return int((Decimal(s) * 100).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


MOIS_FR = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
MOIS_EN = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December')


def _jour(iso):
    try:
        return date.fromisoformat(str(iso or '')[:10])
    except ValueError:
        return None


def date_affichee(iso, locale='fr-CA'):
    """Date courte non ambiguë : ``2026-12-09`` au Canada (fr-CA, en-CA), ``09/12/2026`` en France ; texte d'origine si illisible."""
    d = _jour(iso)
    if d is None:
        return str(iso or '')
    return d.strftime('%d/%m/%Y') if locale == 'fr-FR' else d.isoformat()


def date_longue(iso, locale='fr-CA'):
    """« 9 décembre 2026 » (fr-CA, fr-FR, « 1er » le premier du mois) ou « December 9, 2026 » (en-CA)."""
    d = _jour(iso)
    if d is None:
        return str(iso or '')
    if locale == 'en-CA':
        return '%s %d, %d' % (MOIS_EN[d.month - 1], d.day, d.year)
    return '%d%s %s %d' % (d.day, 'er' if d.day == 1 else '', MOIS_FR[d.month - 1], d.year)

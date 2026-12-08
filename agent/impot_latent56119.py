"""5.6.119 (C8.3) : impôt latent par enveloppe (compte-titres, PEA, assurance-vie, PER) — ESTIMATION INDICATIVE, calculée par le code.

Le calcul n'est jamais fait par le modèle. Chaque taux, seuil et durée vient d'un article (CGI, CSS, ordonnance n° 96-50) relu sur Légifrance
le 7 décembre 2026 (``SOURCES`` : intitulé, lien officiel de la version lue, date de vérification). Les taux valent pour une « date utile »
de l'année 2026 (``VALABLE_DU`` / ``VALABLE_AU``) : hors de cette période, le barème est signalé périmé AVANT tout calcul et rien n'est calculé
(les taux des prélèvements sociaux ont changé au 1er janvier 2026 ; une loi de finances peut les changer au 1er janvier 2027).

Hypothèse générale : chaque enveloppe est liquidée en totalité à la date utile (rachat total, clôture, cession de toutes les lignes ou sortie
en capital), par une personne fiscalement domiciliée en France. Les hypothèses propres à chaque enveloppe sont rendues avec le résultat.
Un cas non couvert est REFUSÉ avec son explication, jamais approché. Résultat arrondi au centime par ligne (demi-centime au-dessus).
Aucun conseil : le résultat est à vérifier par l'avocat (mention rendue avec chaque calcul et dans chaque export).
"""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import io
import json
import re

from .common import Stop

PREFIXE = 'm56119/impot/'
ROLES = ('administrateur', 'avocat', 'assistant')
CHECKED_AT = '2026-12-07'
VALABLE_DU, VALABLE_AU = date(2026, 1, 1), date(2026, 12, 31)
AVERTISSEMENT = ('Estimation indicative calculée par AxiorHub à partir des textes relus le 07/12/2026 et des données saisies. Ce n’est pas un '
                 'conseil fiscal : les hypothèses, les montants et la situation du foyer sont à vérifier par l’avocat avant tout usage.')
L = 'https://www.legifrance.gouv.fr/'
SOURCES = {
    'cgi_200a': ('CGI, art. 200 A (taux forfaitaire de 12,8 % ; option globale pour le barème ; 7,5 % des contrats de plus de huit ans)',
                 L + 'codes/article_lc/LEGIARTI000053546896/2026-02-21'),
    'cgi_197': ('CGI, art. 197 (barème : taux marginaux de 0, 11, 30, 41 et 45 %)', L + 'codes/article_lc/LEGIARTI000053542636/2026-02-21'),
    'cgi_125_0_a': ('CGI, art. 125-0 A (assurance-vie : abattement de 4 600 € ou 9 200 € après huit ans ; prélèvement libératoire 35 %, 15 %, 7,5 %)',
                    L + 'codes/article_lc/LEGIARTI000044989424/2022-01-01'),
    'cgi_150_0_a': ('CGI, art. 150-0 A, II, 2 (PEA : gain imposable en cas de retrait ou de clôture avant cinq ans)',
                    L + 'codes/article_lc/LEGIARTI000053543761/2026-02-21'),
    'cgi_157': ('CGI, art. 157, 5° bis (PEA : produits et plus-values exonérés d’impôt sur le revenu, sous réserve du 5 de l’article 200 A)',
                L + 'codes/article_lc/LEGIARTI000053543192/2026-02-21'),
    'cgi_158': ('CGI, art. 158, 5, b quinquies (PER : capital imposé sans abattement pour la part des versements ; produits selon l’article 200 A)',
                L + 'codes/article_lc/LEGIARTI000054373673/2026-07-01'),
    'cgi_235_ter': ('CGI, art. 235 ter (prélèvement de solidarité : 7,5 %)', L + 'codes/article_lc/LEGIARTI000037949145/2019-01-01'),
    'css_l136_6': ('CSS, art. L136-6 (CSG sur les revenus du patrimoine, dont les plus-values ; sans abattement)',
                   L + 'codes/article_lc/LEGIARTI000051218166/2025-02-16'),
    'css_l136_7': ('CSS, art. L136-7 (CSG sur les produits de placement : PEA, assurance-vie, produits du PER)',
                   L + 'codes/article_lc/LEGIARTI000053584839/2026-02-21'),
    'css_l136_8': ('CSS, art. L136-8 (CSG : 10,6 % sur les revenus du patrimoine et produits de placement ; 9,2 % sur les produits d’assurance-vie)',
                   L + 'codes/article_lc/LEGIARTI000054336623/2026-06-27'),
    'ord_96_50_15': ('Ordonnance n° 96-50, art. 15 (CRDS sur les revenus du patrimoine)', L + 'loda/article_lc/LEGIARTI000037949589/2019-01-01'),
    'ord_96_50_16': ('Ordonnance n° 96-50, art. 16 (CRDS sur les produits de placement)', L + 'loda/article_lc/LEGIARTI000037949582/2019-01-01'),
    'ord_96_50_19': ('Ordonnance n° 96-50, art. 19 (taux de la CRDS : 0,5 %)', L + 'loda/article_lc/LEGIARTI000041466982/2020-01-01'),
}
D = Decimal
TAUX = {      # (taux en %, sources) — aucun taux sans sa source
    'pfu_ir': (D('12.8'), ('cgi_200a',)),
    'av_8ans': (D('7.5'), ('cgi_200a', 'cgi_125_0_a')),
    'av_pfl_moins_4': (D('35'), ('cgi_125_0_a',)),
    'av_pfl_4_8': (D('15'), ('cgi_125_0_a',)),
    'av_pfl_8': (D('7.5'), ('cgi_125_0_a',)),
    'csg_patrimoine': (D('10.6'), ('css_l136_6', 'css_l136_8')),
    'csg_placement': (D('10.6'), ('css_l136_7', 'css_l136_8')),
    'csg_assurance_vie': (D('9.2'), ('css_l136_7', 'css_l136_8')),
    'crds_patrimoine': (D('0.5'), ('ord_96_50_15', 'ord_96_50_19')),
    'crds_placement': (D('0.5'), ('ord_96_50_16', 'ord_96_50_19')),
    'solidarite': (D('7.5'), ('cgi_235_ter',)),
}
SEUILS = {'pea_annees': (5, ('cgi_150_0_a', 'cgi_157')), 'av_annees': (8, ('cgi_125_0_a', 'cgi_200a')), 'av_pfl_annees': (4, ('cgi_125_0_a',)),
          'av_abattement_seul': (D('4600'), ('cgi_125_0_a',)), 'av_abattement_couple': (D('9200'), ('cgi_125_0_a',)),
          'av_plafond_primes': (D('150000'), ('cgi_200a',)), 'av_date_primes': (date(2017, 9, 27), ('cgi_125_0_a', 'cgi_200a'))}
TMI = (0, 11, 30, 41, 45)                           # CGI, art. 197, I, 1
TYPES = {'cto': 'Compte-titres ordinaire', 'pea': 'Plan d’épargne en actions (PEA)', 'assurance_vie': 'Assurance-vie', 'per': 'Plan d’épargne retraite (PER)'}
OPTIONS = {'forfaitaire': 'Prélèvement forfaitaire', 'bareme': 'Barème de l’impôt sur le revenu'}
SITUATIONS = {'seul': 'Personne seule (célibataire, veuve ou divorcée)', 'couple': 'Couple soumis à imposition commune'}
LIMITE_ENVELOPPES = 20
MONTANT_MAX = D('1000000000')

MESSAGES = {
    'bareme_perime': 'Barème périmé pour cette date utile : les taux enregistrés valent pour une date utile en 2026 (textes relus le 07/12/2026). '
                     'Ils doivent être revérifiés (mise à jour d’AxiorHub) avant tout calcul ; rien n’a été calculé.',
    'aucune_enveloppe': 'Ajoutez au moins une enveloppe.',
    'trop_d_enveloppes': 'Vingt enveloppes au plus par calcul.',
    'type_inconnu': 'Type d’enveloppe non couvert : compte-titres ordinaire, PEA, assurance-vie ou PER seulement.',
    'date_invalide': 'Date invalide : saisissez une date au format JJ/MM/AAAA.',
    'date_ouverture_future': 'La date d’ouverture est postérieure à la date utile.',
    'montant_invalide': 'Montant invalide : saisissez un nombre positif (par exemple 12 500,00).',
    'option_requise': 'Choisissez l’option fiscale : prélèvement forfaitaire ou barème.',
    'tmi_requis': 'Indiquez le taux marginal d’imposition du foyer (0, 11, 30, 41 ou 45 %).',
    'situation_requise': 'Indiquez la situation du foyer (personne seule ou couple soumis à imposition commune) : elle fixe l’abattement de l’assurance-vie.',
    'cto_titres_avant_2018_bareme': 'Non couvert : compte-titres ouvert avant le 1er janvier 2018 avec l’option pour le barème. Les titres acquis avant '
                                    'cette date peuvent ouvrir droit à un abattement pour durée de détention, à calculer ligne par ligne (CGI, art. 150-0 D, '
                                    'auquel renvoie l’art. 200 A) : calcul non fait.',
    'pea_avant_2018': 'Non couvert : PEA ouvert avant le 1er janvier 2018. Une partie du gain relève des taux historiques des prélèvements sociaux '
                      '(gains acquis avant 2018 et pendant les cinq premières années du plan) : le calcul exige les valeurs du plan à ces dates.',
    'av_avant_1998': 'Non couvert : contrat d’assurance-vie souscrit avant le 1er janvier 1998 (exonérations et taux historiques propres aux primes '
                     'anciennes, CGI art. 125-0 A, I bis à I quater A).',
    'av_primes_incoherentes': 'Montants incohérents : les primes versées jusqu’au 26/09/2017 dépassent le total des versements, ou existent pour un contrat '
                              'souscrit après cette date.',
    'av_repartition_produits_requise': 'Indiquez la part des produits attachés aux primes versées jusqu’au 26/09/2017 (relevé de l’assureur) : '
                                       'elle n’est pas déduite par proportion.',
    'av_produits_incoherents': 'Montants incohérents : la part des produits indiquée dépasse les produits du contrat.',
    'per_versements_non_deduits': 'Non couvert : PER dont les versements n’ont pas été déduits du revenu imposable, ou compartiment d’épargne salariale '
                                  'ou obligatoire. Seule la sortie en capital des versements volontaires déduits est calculée.',
    'per_moins_value': 'Non couvert : PER dont la valeur est inférieure aux versements (sortie en capital en perte).',
    'format_inconnu': 'Format d’export inconnu : Word ou tableur seulement.',
    'introuvable': 'Élément introuvable.',
    'role_insuffisant': 'Action réservée.',
    'droit_exporter_requis': 'Votre compte n’a pas le droit « Exporter des données ».',
    'requete_trop_longue': 'Demande trop volumineuse.',
    'stockage_indisponible': 'Stockage du dossier indisponible : le fichier n’a pas été enregistré. Réessayez dans un instant.',
    'dossier_sans_repertoire': 'Ce dossier n’a pas de répertoire de stockage : le fichier ne peut pas y être enregistré.',
    'export_non_relu': 'Le fichier écrit n’a pas pu être relu à l’identique : vérifiez le stockage du dossier.',
}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'droit_exporter_requis': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'stockage_indisponible': '503 Service Unavailable'}
NON_COUVERTS = ('cto_titres_avant_2018_bareme', 'pea_avant_2018', 'av_avant_1998', 'per_versements_non_deduits', 'per_moins_value', 'type_inconnu')


class Refus(Stop):
    """Refus rattaché à une enveloppe (rang et libellé), pour l'écran."""

    def __init__(self, code, rang=None, libelle=''):
        super().__init__(code)
        self.detail = {'rang': rang, 'libelle': libelle, 'non_couvert': code in NON_COUVERTS}


# ================================================================================================ saisie
def montant(valeur, code='montant_invalide'):
    """« 12 500,50 », « 12500.5 » ou nombre → Decimal positif, au centime."""
    if isinstance(valeur, (int, float)) and not isinstance(valeur, bool):
        texte = repr(valeur)
    else:
        texte = re.sub(r'[\s  €]', '', str(valeur if valeur is not None else '')).replace(',', '.')
    if not re.fullmatch(r'\d{1,10}(\.\d{1,2})?', texte):
        raise Stop(code)
    d = D(texte)
    if d > MONTANT_MAX:
        raise Stop(code)
    return d


def jour(valeur):
    texte = str(valeur or '').strip()
    m = re.fullmatch(r'(\d{2})/(\d{2})/(\d{4})', texte)
    try:
        return date(int(m.group(3)), int(m.group(2)), int(m.group(1))) if m else date.fromisoformat(texte)
    except ValueError:
        raise Stop('date_invalide') from None


def anniversaire(d, annees):
    try:
        return d.replace(year=d.year + annees)
    except ValueError:                       # 29 février : 1er mars de l'année anniversaire
        return date(d.year + annees, 3, 1)


def anciennete(ouverture, date_utile):
    """Années révolues entre l'ouverture et la date utile."""
    n = date_utile.year - ouverture.year
    return n if date_utile >= anniversaire(ouverture, n) else n - 1


def _cent(x):
    return x.quantize(D('0.01'), rounding=ROUND_HALF_UP)


def euros(x):
    """« 1 234,56 € » (espace fine insécable)."""
    s = '%s' % _cent(D(x))
    ent, dec = s.split('.')
    signe = '-' if ent.startswith('-') else ''
    ent = ent.lstrip('-')
    groupes = []
    while ent:
        groupes.insert(0, ent[-3:])
        ent = ent[:-3]
    return '%s%s,%s €' % (signe, ' '.join(groupes) or '0', dec)


def pct(x):
    s = ('%s' % D(x).normalize()).replace('.', ',')
    return s + ' %'


def bareme_valable(date_utile):
    """Signal AVANT tout calcul : la date utile doit tomber dans la période de validité des taux relevés."""
    return VALABLE_DU <= date_utile <= VALABLE_AU


# ================================================================================================ lignes de calcul
def _sources(cles):
    return [{'texte': SOURCES[k][0], 'lien': SOURCES[k][1], 'verifie_le': CHECKED_AT} for k in cles]


def _ligne(libelle, base, cle_taux=None, taux=None, articles=(), nature='ir'):
    if cle_taux:
        taux, articles = TAUX[cle_taux][0], TAUX[cle_taux][1]
    base = _cent(max(D(0), base))
    m = _cent(base * D(taux) / 100)
    return {'libelle': libelle, 'base': str(base), 'taux': str(D(taux)), 'montant': str(m), 'nature': nature,
            'articles': [SOURCES[k][0] for k in articles], 'sources': _sources(articles)}


def _info(libelle, articles):
    """Ligne d'information sans montant (abattement, exonération)."""
    return {'libelle': libelle, 'base': '', 'taux': '', 'montant': '0.00', 'nature': 'info', 'articles': [SOURCES[k][0] for k in articles],
            'sources': _sources(articles)}


def _ps(base, assurance_vie=False, patrimoine=False):
    if assurance_vie:
        csg = 'csg_assurance_vie'
    else:
        csg = 'csg_patrimoine' if patrimoine else 'csg_placement'
    crds = 'crds_patrimoine' if patrimoine else 'crds_placement'
    return [_ligne('CSG', base, csg, nature='ps'), _ligne('CRDS', base, crds, nature='ps'), _ligne('Prélèvement de solidarité', base, 'solidarite', nature='ps')]


def _tmi(e):
    try:
        t = int(str(e.get('tmi') if e.get('tmi') is not None else '').strip().rstrip('%').strip())
    except ValueError:
        raise Stop('tmi_requis') from None
    if t not in TMI:
        raise Stop('tmi_requis')
    return t


def _ligne_bareme(libelle, base, t):
    return _ligne(libelle, base, taux=D(t), articles=('cgi_200a', 'cgi_197'))


HYP_BAREME = ('Barème : le montant imposable est taxé au taux marginal indiqué (%d %%), sans changement de tranche ; la décote, la contribution '
              'exceptionnelle sur les hauts revenus et la CSG déductible ne sont pas calculées. L’option pour le barème vaut pour l’ensemble des '
              'revenus du foyer de l’année.')


# ================================================================================================ enveloppes
def _cto(e, du, ouverture, versements, valeur, option):
    hyp = ['Les versements saisis valent prix de revient fiscal des titres (frais d’acquisition compris).',
           'Toutes les lignes sont cédées à la date utile.']
    if option == 'bareme' and ouverture < date(2018, 1, 1):
        raise Stop('cto_titres_avant_2018_bareme')
    pv = valeur - versements
    lignes = []
    if pv <= 0:
        hyp.append('Moins-value latente : aucun impôt ; son imputation sur d’autres gains n’est pas calculée.')
        return D(0), lignes, hyp
    if option == 'forfaitaire':
        lignes.append(_ligne('Impôt sur le revenu (prélèvement forfaitaire)', pv, 'pfu_ir'))
    else:
        t = _tmi(e)
        lignes.append(_ligne_bareme('Impôt sur le revenu (barème, taux marginal)', pv, t))
        hyp.append(HYP_BAREME % t)
    lignes += _ps(pv, patrimoine=True)
    return pv, lignes, hyp


def _pea(e, du, ouverture, versements, valeur, option):
    hyp = ['Clôture du plan à la date utile ; titres admis aux négociations (sans titres non cotés soumis à la limite de 10 %).']
    if ouverture < date(2018, 1, 1):
        raise Stop('pea_avant_2018')
    gain = valeur - versements
    lignes = []
    if gain <= 0:
        hyp.append('Valeur inférieure aux versements : aucun impôt ; l’imputation de la perte n’est pas calculée.')
        return D(0), lignes, hyp
    annees = anciennete(ouverture, du)
    if annees >= SEUILS['pea_annees'][0]:
        lignes.append(_info('Impôt sur le revenu : exonéré (plan de cinq ans ou plus)', ('cgi_157', 'cgi_150_0_a')))
    elif option == 'forfaitaire':
        lignes.append(_ligne('Impôt sur le revenu (clôture avant cinq ans, prélèvement forfaitaire)', gain, taux=TAUX['pfu_ir'][0],
                             articles=('cgi_150_0_a', 'cgi_200a')))
    else:
        t = _tmi(e)
        lignes.append(_ligne('Impôt sur le revenu (clôture avant cinq ans, barème)', gain, taux=D(t), articles=('cgi_150_0_a', 'cgi_200a', 'cgi_197')))
        hyp.append(HYP_BAREME % t)
    lignes += _ps(gain)
    return gain, lignes, hyp


def _assurance_vie(e, du, ouverture, versements, valeur, option, rang):
    hyp = ['Rachat total du contrat à la date utile ; contrat souscrit auprès d’une entreprise d’assurance établie en France.',
           'Aucun autre rachat dans l’année : l’abattement annuel est entièrement disponible pour ce contrat.']
    if ouverture < date(1998, 1, 1):
        raise Stop('av_avant_1998')
    charniere = SEUILS['av_date_primes'][0]
    v1 = montant(e.get('versements_avant_2017') or 0)
    if v1 > versements or (v1 > 0 and ouverture >= charniere):
        raise Stop('av_primes_incoherentes')
    v2 = versements - v1
    produits = valeur - versements
    lignes = []
    if produits <= 0:
        hyp.append('Valeur inférieure aux versements : aucun produit imposable.')
        return D(0), lignes, hyp
    if v1 == 0:
        p1, p2 = D(0), produits
    elif v2 == 0:
        p1, p2 = produits, D(0)
    else:
        if e.get('produits_avant_2017') in (None, ''):
            raise Stop('av_repartition_produits_requise')
        p1 = montant(e.get('produits_avant_2017'))
        if p1 > produits:
            raise Stop('av_produits_incoherents')
        p2 = produits - p1
    annees = anciennete(ouverture, du)
    huit = annees >= SEUILS['av_annees'][0]
    abattement = D(0)
    if huit:
        situation = str(e.get('situation') or '')
        if situation not in SITUATIONS:
            raise Stop('situation_requise')
        abattement = SEUILS['av_abattement_couple' if situation == 'couple' else 'av_abattement_seul'][0]
    if option == 'bareme':
        t = _tmi(e)
        imposable = max(D(0), produits - abattement)
        if huit:
            lignes.append(_info('Abattement annuel imputé : %s' % euros(min(abattement, produits)), ('cgi_125_0_a',)))
        lignes.append(_ligne('Impôt sur le revenu (barème, taux marginal)', imposable, taux=D(t), articles=('cgi_200a', 'cgi_125_0_a', 'cgi_197')))
        hyp.append(HYP_BAREME % t)
    else:
        if not huit:
            if p1 > 0:
                cle = 'av_pfl_moins_4' if annees < SEUILS['av_pfl_annees'][0] else 'av_pfl_4_8'
                lignes.append(_ligne('Prélèvement libératoire (primes versées jusqu’au 26/09/2017)', p1, cle))
            if p2 > 0:
                lignes.append(_ligne('Impôt sur le revenu (primes versées depuis le 27/09/2017, prélèvement forfaitaire)', p2, 'pfu_ir'))
        else:
            s1 = montant(e['primes_avant_2017_tous_contrats']) if e.get('primes_avant_2017_tous_contrats') not in (None, '') else v1
            s2 = montant(e['primes_apres_2017_tous_contrats']) if e.get('primes_apres_2017_tous_contrats') not in (None, '') else v2
            if e.get('primes_avant_2017_tous_contrats') in (None, '') and e.get('primes_apres_2017_tous_contrats') in (None, ''):
                hyp.append('Seuil de 150 000 € apprécié sur les seules primes de ce contrat (aucun autre contrat déclaré).')
            plafond = SEUILS['av_plafond_primes'][0]
            if p2 > 0 and s2 > 0 and s1 + s2 > plafond:
                part = _cent(p2 * max(D(0), plafond - s1) / s2)
                p2a, p2b = min(part, p2), p2 - min(part, p2)
            else:
                p2a, p2b = p2, D(0)
            reste = abattement
            imputes = []
            for libelle, base in (('7,5 %', p2a), ('12,8 %', p2b)):
                pris = min(reste, base)
                reste -= pris
                imputes.append(base - pris)
            lignes.append(_info('Abattement annuel : %s, imputé d’abord sur les produits des primes versées depuis le 27/09/2017, le solde en crédit '
                                'd’impôt sur les primes antérieures' % euros(abattement), ('cgi_125_0_a',)))
            if p2a > 0:
                lignes.append(_ligne('Impôt sur le revenu (primes depuis le 27/09/2017, contrat de huit ans ou plus, part sous 150 000 €)', imputes[0], 'av_8ans'))
            if p2b > 0:
                lignes.append(_ligne('Impôt sur le revenu (primes depuis le 27/09/2017, part au-delà de 150 000 €)', imputes[1], 'pfu_ir'))
            if p1 > 0:
                lignes.append(_ligne('Prélèvement libératoire (primes versées jusqu’au 26/09/2017), après crédit d’impôt de l’abattement restant',
                                     max(D(0), p1 - reste), 'av_pfl_8'))
    deja = montant(e.get('produits_deja_soumis_ps') or 0)
    if deja > produits:
        raise Stop('av_produits_incoherents')
    if deja:
        hyp.append('Produits déjà soumis aux prélèvements sociaux (fonds en euros) déduits de leur base : %s.' % euros(deja))
    else:
        hyp.append('Aucun produit déjà soumis aux prélèvements sociaux n’a été saisi (fonds en euros prélevés chaque année : à vérifier sur les relevés).')
    lignes += _ps(produits - deja, assurance_vie=True)
    return produits, lignes, hyp


def _per(e, du, ouverture, versements, valeur, option):
    hyp = ['Sortie en capital à l’échéance (départ à la retraite) du compartiment des versements volontaires déduits du revenu imposable.',
           'Un capital important peut faire changer de tranche : l’impôt réel peut être supérieur à cette estimation.']
    if str(e.get('versements_deduits') or '') not in ('oui', 'true', '1', 'on') and e.get('versements_deduits') is not True:
        raise Stop('per_versements_non_deduits')
    if valeur < versements:
        raise Stop('per_moins_value')
    t = _tmi(e)
    gain = valeur - versements
    lignes = [_ligne('Impôt sur le revenu sur la part des versements (barème, sans abattement)', versements, taux=D(t), articles=('cgi_158', 'cgi_197'))]
    if gain > 0:
        if option == 'forfaitaire':
            lignes.append(_ligne('Impôt sur le revenu sur les produits (prélèvement forfaitaire)', gain, taux=TAUX['pfu_ir'][0], articles=('cgi_158', 'cgi_200a')))
        else:
            lignes.append(_ligne('Impôt sur le revenu sur les produits (barème)', gain, taux=D(t), articles=('cgi_158', 'cgi_200a', 'cgi_197')))
        lignes += _ps(gain)
    hyp.append(HYP_BAREME % t)
    return gain, lignes, hyp


def calculer_enveloppe(e, date_utile, rang=1):
    """Une enveloppe → plus-value, lignes (base, taux, montant, articles), totaux et hypothèses. Refus motivé sinon."""
    libelle = str(e.get('libelle') or '').strip()[:120]
    try:
        typ = str(e.get('type') or '')
        if typ not in TYPES:
            raise Stop('type_inconnu')
        ouverture = jour(e.get('ouverture'))
        if ouverture > date_utile:
            raise Stop('date_ouverture_future')
        versements, valeur = montant(e.get('versements')), montant(e.get('valeur'))
        option = str(e.get('option') or '')
        if option not in OPTIONS:
            raise Stop('option_requise')
        if typ == 'cto':
            pv, lignes, hyp = _cto(e, date_utile, ouverture, versements, valeur, option)
        elif typ == 'pea':
            pv, lignes, hyp = _pea(e, date_utile, ouverture, versements, valeur, option)
        elif typ == 'assurance_vie':
            pv, lignes, hyp = _assurance_vie(e, date_utile, ouverture, versements, valeur, option, rang)
        else:
            pv, lignes, hyp = _per(e, date_utile, ouverture, versements, valeur, option)
    except Refus:
        raise
    except Stop as ex:
        raise Refus(str(ex), rang, libelle) from None
    ir = _cent(sum((D(x['montant']) for x in lignes if x['nature'] == 'ir'), D(0)))
    ps = _cent(sum((D(x['montant']) for x in lignes if x['nature'] == 'ps'), D(0)))
    return {'rang': rang, 'type': typ, 'type_libelle': TYPES[typ], 'libelle': libelle or TYPES[typ], 'ouverture': ouverture.isoformat(),
            'anciennete_annees': anciennete(ouverture, date_utile), 'versements': str(versements), 'valeur': str(valeur), 'option': option,
            'option_libelle': OPTIONS[option], 'plus_value': str(_cent(pv)), 'lignes': lignes, 'impot_revenu': str(ir), 'prelevements_sociaux': str(ps),
            'total': str(ir + ps), 'hypotheses': hyp}


def calculer(enveloppes, date_utile=None):
    """Toutes les enveloppes à la date utile (aujourd'hui par défaut). Barème périmé : refus AVANT tout calcul."""
    du = jour(date_utile) if date_utile else date.today()
    if not bareme_valable(du):
        raise Stop('bareme_perime')
    if not isinstance(enveloppes, list) or not enveloppes:
        raise Stop('aucune_enveloppe')
    if len(enveloppes) > LIMITE_ENVELOPPES:
        raise Stop('trop_d_enveloppes')
    resultats = [calculer_enveloppe(e if isinstance(e, dict) else {}, du, i + 1) for i, e in enumerate(enveloppes)]
    ir = _cent(sum((D(r['impot_revenu']) for r in resultats), D(0)))
    ps = _cent(sum((D(r['prelevements_sociaux']) for r in resultats), D(0)))
    return {'date_utile': du.isoformat(), 'verifie_le': CHECKED_AT, 'valable_du': VALABLE_DU.isoformat(), 'valable_au': VALABLE_AU.isoformat(),
            'enveloppes': resultats, 'total': {'impot_revenu': str(ir), 'prelevements_sociaux': str(ps), 'total': str(ir + ps)},
            'avertissement': AVERTISSEMENT, 'estimation_indicative': True}


def etat_bareme(aujourd_hui=None):
    """Pour l'écran : date de vérification, période de validité, et signal « périmé » pour la date du jour."""
    j = aujourd_hui or date.today()
    return {'verifie_le': CHECKED_AT, 'valable_du': VALABLE_DU.isoformat(), 'valable_au': VALABLE_AU.isoformat(), 'perime': not bareme_valable(j),
            'message': MESSAGES['bareme_perime'] if not bareme_valable(j) else '', 'avertissement': AVERTISSEMENT,
            'types': TYPES, 'options': OPTIONS, 'situations': SITUATIONS, 'tmi': list(TMI)}


# ================================================================================================ exports (Word, tableur)
def _fr_date(iso):
    return '%s/%s/%s' % (iso[8:10], iso[5:7], iso[:4]) if iso else ''


def _garde(cellule):
    texte = str(cellule)
    return "'" + texte if texte[:1] in ('=', '+', '-', '@', '\t', '\r') else texte


def tableur(resultat, dossier=''):
    """CSV (séparateur « ; », UTF-8 avec BOM) : une ligne par élément du calcul, avec l'article appliqué ; cellules neutralisées."""
    import csv
    sortie = io.StringIO()
    w = csv.writer(sortie, delimiter=';', lineterminator='\r\n')
    w.writerow(['Impôt latent par enveloppe — estimation indicative', dossier, 'Date utile', _fr_date(resultat['date_utile'])])
    w.writerow(['Enveloppe', 'Élément', 'Base (€)', 'Taux (%)', 'Montant (€)', 'Articles appliqués'])
    for r in resultat['enveloppes']:
        w.writerow([_garde(r['libelle']), 'Plus-value ou produits latents', r['plus_value'].replace('.', ','), '', '', ''])
        for x in r['lignes']:
            w.writerow([_garde(r['libelle']), _garde(x['libelle']), x['base'].replace('.', ','), x['taux'].replace('.', ','),
                        x['montant'].replace('.', ','), _garde(' ; '.join(x['articles']))])
        w.writerow([_garde(r['libelle']), 'Total de l’enveloppe', '', '', r['total'].replace('.', ','), ''])
    t = resultat['total']
    w.writerow(['Total', 'Impôt sur le revenu', '', '', t['impot_revenu'].replace('.', ','), ''])
    w.writerow(['Total', 'Prélèvements sociaux', '', '', t['prelevements_sociaux'].replace('.', ','), ''])
    w.writerow(['Total', 'Impôt latent estimé', '', '', t['total'].replace('.', ','), ''])
    w.writerow([_garde(resultat['avertissement'])])
    for r in resultat['enveloppes']:
        for h in r['hypotheses']:
            w.writerow(['Hypothèse', _garde(r['libelle']), _garde(h)])
    return ('﻿' + sortie.getvalue()).encode('utf-8')


def word(resultat, dossier=''):
    """Document Word (aucun modèle) : avertissement en tête, détail ligne par ligne, hypothèses et sources."""
    from .bibliotheque5639 import build_docx
    p = [('Impôt latent par enveloppe — estimation indicative', 'titre'),
         ('Dossier %s — date utile : %s — textes relus le %s' % (dossier or '—', _fr_date(resultat['date_utile']), _fr_date(resultat['verifie_le'])), 'texte'),
         (resultat['avertissement'], 'note')]
    for r in resultat['enveloppes']:
        p.append(('%s — %s (ouverture le %s, %d an%s ; %s)' % (r['libelle'], r['type_libelle'], _fr_date(r['ouverture']), r['anciennete_annees'],
                                                               's' if r['anciennete_annees'] > 1 else '', r['option_libelle']), 'article'))
        p.append(('Versements : %s ; valeur à la date utile : %s ; plus-value ou produits latents : %s.' % (euros(r['versements']), euros(r['valeur']),
                                                                                                          euros(r['plus_value'])), 'texte'))
        for x in r['lignes']:
            if x['nature'] == 'info':
                p.append(('%s (%s)' % (x['libelle'], ' ; '.join(x['articles'])), 'liste'))
            else:
                p.append(('%s : %s × %s = %s (%s)' % (x['libelle'], euros(x['base']), pct(x['taux']), euros(x['montant']), ' ; '.join(x['articles'])), 'liste'))
        p.append(('Total de l’enveloppe : %s (impôt sur le revenu %s ; prélèvements sociaux %s).' % (euros(r['total']), euros(r['impot_revenu']),
                                                                                                     euros(r['prelevements_sociaux'])), 'texte'))
        for h in r['hypotheses']:
            p.append(('Hypothèse : ' + h, 'liste'))
    t = resultat['total']
    p.append(('Impôt latent estimé : %s (impôt sur le revenu %s ; prélèvements sociaux %s).' % (euros(t['total']), euros(t['impot_revenu']),
                                                                                                euros(t['prelevements_sociaux'])), 'article'))
    p.append(('Sources (relues le %s)' % _fr_date(CHECKED_AT), 'article'))
    for k in sorted({k for r in resultat['enveloppes'] for x in r['lignes'] for s in x['sources'] for k in SOURCES if SOURCES[k][0] == s['texte']}):
        p.append(('%s — %s' % SOURCES[k], 'liste'))
    p.append((resultat['avertissement'], 'note'))
    return build_docx(p, 'fr', notice=False)


FORMATS = {'word': ('docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', word),
           'tableur': ('csv', 'text/csv; charset=utf-8', tableur)}


def exporter(desk, acteur, dossier, enveloppes, date_utile, fmt, client=None):
    """Calcule, produit le fichier et l'enregistre dans le répertoire du dossier (nom libre, aucun fichier remplacé), puis le relit."""
    import hashlib
    from pathlib import PurePosixPath
    from .carte_mentale56119 import _client, _dossier
    from .common import clean_path
    from .livrables_export5689 import _chemin_libre
    if fmt not in FORMATS:
        raise Stop('format_inconnu')
    a, m = _dossier(desk, acteur, dossier)
    resultat = calculer(enveloppes, date_utile)
    ext, mime, fabrique = FORMATS[fmt]
    data = fabrique(resultat, str(m['id']))
    if not m.get('path'):
        raise Stop('dossier_sans_repertoire')
    client = _client(desk, client)
    nom = 'Impôt latent - %s - %s.%s' % (re.sub(r'[\\/:*?"<>|#%]+', '-', str(m['id']))[:60], resultat['date_utile'], ext)
    try:
        chemin = _chemin_libre(client, clean_path(m['path']), nom)
        client.put_file(chemin, data, mime)
        relu = client.download({**client.stat(chemin), 'path': chemin})
    except Stop as ex:
        if str(ex) == 'fichier_nom_indisponible':
            raise
        raise Stop('stockage_indisponible') from None
    if hashlib.sha256(relu).digest() != hashlib.sha256(data).digest():
        raise Stop('export_non_relu')
    desk.audit('impot_latent56119_exporte', {'dossier': str(m['id']), 'par': a.compte, 'format': fmt, 'enveloppes': len(resultat['enveloppes'])})
    return {'chemin': chemin, 'nom': PurePosixPath(chemin).name, 'format': fmt, 'octets': len(data), 'mime': mime,
            'message': 'Estimation enregistrée dans le dossier : %s' % PurePosixPath(chemin).name}


# ================================================================================================ routes
def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code, None)
    except Exception:   # noqa: BLE001
        return 'Demande refusée.'


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    return (method in ('GET', 'HEAD') and action in ('bareme', 'telecharger')) or (method == 'POST' and action in ('calculer', 'exporter'))


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """``GET bareme`` (date de vérification, validité, listes) ; ``POST calculer`` (aucune écriture) ; ``POST exporter`` (Word ou tableur,
    enregistré dans le dossier) ; ``GET telecharger?dossier=…&chemin=…`` (copie, droit « Exporter »)."""
    from urllib.parse import quote
    from .web567 import actor
    owner, role = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('bareme', 'calculer', 'exporter', 'telecharger'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .carte_mentale56119 import _dossier, _peut_exporter
        if method in ('GET', 'HEAD') and action == 'bareme':
            return _json(etat_bareme())
        if method in ('GET', 'HEAD'):
            if not _peut_exporter(desk, owner, role):
                raise Stop('droit_exporter_requis')
            return _telecharger(desk, (owner, role), args or {})
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > 60000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        _dossier(desk, (owner, role), data.get('dossier'))        # droits du dossier avant tout calcul
        if action == 'calculer':
            try:
                return _json(calculer(data.get('enveloppes'), data.get('date_utile') or None))
            except Stop as ex:      # refus du calcul (barème périmé, cas non couvert, saisie) : réponse attendue, rendue en 200 avec ``refus``
                return _json(dict(_corps_refus(ex), refus=True))
        r = exporter(desk, (owner, role), data.get('dossier'), data.get('enveloppes'), data.get('date_utile') or None, str(data.get('format') or ''))
        r['telechargement'] = '%s/api440/%stelecharger?dossier=%s&chemin=%s' % (prefix, PREFIXE, quote(str(data.get('dossier'))), quote(r['chemin']))
        r['peut_telecharger'] = _peut_exporter(desk, owner, role)
        return _json(r, '201 Created')
    except Stop as ex:
        return _json(_corps_refus(ex), STATUTS.get(str(ex).split(':')[0], '422 Unprocessable Entity'))


def _corps_refus(ex):
    code = str(ex).split(':')[0]
    corps = {'error': code, 'message': message(code)}
    if getattr(ex, 'detail', None):
        corps['detail'] = ex.detail
        if ex.detail.get('rang'):
            corps['message'] = 'Enveloppe %s%s : %s' % (ex.detail['rang'], (' (%s)' % ex.detail['libelle']) if ex.detail.get('libelle') else '', corps['message'])
    return corps


def _telecharger(desk, acteur, args):
    from pathlib import PurePosixPath
    from urllib.parse import quote
    from .carte_mentale56119 import _client, _dossier
    from .common import clean_path, under
    _a, m = _dossier(desk, acteur, args.get('dossier'))
    try:
        chemin = clean_path(str(args.get('chemin') or ''))
    except Stop:
        raise Stop('introuvable') from None
    ext = PurePosixPath(chemin).suffix.lstrip('.')
    if not m.get('path') or not under(chemin, m['path']) or ext not in ('docx', 'csv') or not PurePosixPath(chemin).name.startswith('Impôt latent'):
        raise Stop('introuvable')
    client = _client(desk)
    try:
        data = client.download({**client.stat(chemin), 'path': chemin})
    except Stop:
        raise Stop('introuvable') from None
    mime = FORMATS['word' if ext == 'docx' else 'tableur'][1]
    return {'status': '200 OK', 'kind': mime, 'body': data,
            'headers': [('Cache-Control', 'private, no-store'), ('X-Content-Type-Options', 'nosniff'),
                        ('Content-Disposition', "attachment; filename=\"impot-latent.%s\"; filename*=UTF-8''%s" % (ext, quote(PurePosixPath(chemin).name)))]}

"""5.6.120 (lot MM, MM3) : les vingt modèles de mission métier (droit français), déclarés sur le moteur ``modeles_mission56120``.

Référence : ``parcours-metier-5.6.120.md`` (vingt modèles : instruction type, étapes, livrables, résultat attendu) et cahier 5.6.120, § 4 octies.

**Statut** : les vingt modèles sont « expérimentaux » tant qu'un avocat ne les a pas relus sur leurs sources officielles (``sources_officielles`` :
toutes à relire avant qualification). Aucun délai, aucun article, aucune juridiction n'est appliqué comme une valeur : un délai ou une
procédure non qualifié devient une question (« recopiez la mention de la décision ») ou un point « à vérifier » de la carte, jamais une date
calculée. Aucun délai générique : le suivi s'inscrit à l'échéance que l'avocat a vérifiée (``suivi.echeance``).

**Déclarations seulement** : chaque modèle est une déclaration ``axiorhub-modele-mission-1`` validée par ``valider_modele`` (documents
d'entrée, questionnaire conditionnel ``axiorhub-questionnaire-1``, étapes, livrables typés, contrôles de fin, prochaine action) ; déclencheurs
par groupes de mots avec mots d'exclusion entre modèles proches (bail commercial / bail rural, prud'hommes / URSSAF, rectification fiscale /
redressement URSSAF, cession de titres / fonds de commerce). Une instruction qui vise plusieurs modèles donne une question (moteur).

**Actions génériques ajoutées au registre** (aucun appel réseau, aucun envoi, aucune suppression ; aucun modèle de langage ; fichiers NEUFS
dans le dossier, relus, inscrits au registre commun des livrables) :
- ``documents.inventaire`` : index des documents d'entrée (cote attribuée dans l'ordre du choix, catégorie, contenu lu, empreinte), documents
  attendus absents, chronologie des dates relevées dans les pièces avec leur emplacement (page ou paragraphe) ;
- ``tableau.matrice`` : tableau de travail à colonnes déclarées (« désordre — preuve — intervenant — demande — suite »…), chaque preuve
  rattachée à un document choisi, ou signalée ;
- ``calcul.tableau`` : tableau calculé par le code (fonctions déterministes du registre ``CALCULS``, en décimal exact) à hypothèses
  modifiables (une réponse modifiée refait le tableau) ; une règle qui dépend d'un barème ou d'un texte non qualifié laisse la cellule « à
  renseigner par l'avocat » ;
- ``note.trame`` : note structurée (faits, questions juridiques, plan, points à vérifier, sources à relire), en Word ; une étape de rédaction
  marquée ``ia`` attend la reprise quand l'IA est en pause (les autres continuent) et ne rédige jamais d'office ;
- ``suivi.echeance`` : prochaine action, avec l'échéance que l'avocat a vérifiée (aucune n'est calculée).
Ces actions sont « recalculables » : une réponse modifiée les rejoue (nouveau fichier, l'ancien reste ; la validation est à renouveler).
Données fictives dans les essais.
"""
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import re

from . import modeles_mission56120 as MM
from .common import Stop, fold, matter_display

DROIT = 'FR'
MESSAGES = {
    'calcul_inconnu': 'Ce calcul n’existe pas dans AxiorHub : le modèle de mission est à corriger.',
    'tableau_sans_colonnes': 'Ce tableau n’a pas de colonnes déclarées : le modèle de mission est à corriger.',
}
MM.MESSAGES.update({k: v for k, v in MESSAGES.items() if k not in MM.MESSAGES})
A_RENSEIGNER = 'à renseigner par l’avocat'
A_COMPLETER = 'à compléter'
AVERTISSEMENT = 'Modèle expérimental : à relire par l’avocat sur les sources officielles avant tout usage. Rien n’est envoyé, déposé ni signé.'
MAX_LIGNES = 200
MAX_DATES = 120
_DEUX = Decimal('0.01')


# ======================================================================================== nombres, montants, lignes (déterministe, sans flottant)
def nombre(valeur):
    """« 12 500,50 € », « 12500.5 », « 3,5 % », « 1/4 » → ``Decimal`` exact ; illisible ou vide → ``None``."""
    if valeur is None or isinstance(valeur, bool):
        return None
    if isinstance(valeur, (int, Decimal)):
        return Decimal(valeur)
    s = re.sub(r'[\s  €%]|eur(?:os?)?\b|ha\b', '', str(valeur), flags=re.I)
    m = re.fullmatch(r'(-?\d+)/(\d+)', s)
    if m:
        return Decimal(m.group(1)) / Decimal(m.group(2)) if int(m.group(2)) else None
    s = s.replace(',', '.')
    if s.count('.') > 1:
        tete, _, queue = s.rpartition('.')
        s = tete.replace('.', '') + '.' + queue
    if not re.fullmatch(r'-?\d+(?:\.\d+)?', s):
        return None
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def entier(valeur):
    d = nombre(valeur)
    return int(d) if d is not None and d == d.to_integral_value() else None


def arrondi(d):
    return d.quantize(_DEUX, rounding=ROUND_HALF_UP)


def eur(d):
    """Montant à la française : « 12 500,50 € » (arrondi au centime, demi vers le haut)."""
    return format(arrondi(d), ',.2f').replace(',', ' ').replace('.', ',') + ' €'


def deci(d, chiffres=2, unite=''):
    q = d.quantize(Decimal(1).scaleb(-chiffres), rounding=ROUND_HALF_UP)
    return format(q, ',.%df' % chiffres).replace(',', ' ').replace('.', ',') + ((' ' + unite) if unite else '')


def pct(d):
    return deci(d, 2) + ' %'


def lignes(texte, colonnes=0):
    """Texte à une ligne par élément, colonnes séparées par « ; » (ou « | », ou tabulation) → listes de cellules (complétées à ``colonnes``)."""
    out = []
    for brut in str(texte or '').splitlines():
        if not brut.strip():
            continue
        cellules = [c.strip() for c in re.split(r'\s*[;|\t]\s*', brut.strip())]
        if colonnes:
            cellules = (cellules + [''] * colonnes)[:colonnes]
        out.append(cellules)
        if len(out) >= MAX_LIGNES:
            break
    return out


def _date(valeur):
    try:
        return date.fromisoformat(str(valeur or ''))
    except ValueError:
        return None


def mois_complets(debut, fin):
    """Mois entiers écoulés entre deux dates (le jour du mois compte : du 15/03 au 14/04, zéro mois)."""
    if not debut or not fin or fin < debut:
        return None
    mois = (fin.year - debut.year) * 12 + (fin.month - debut.month)
    if fin.day < debut.day:
        mois -= 1
    return max(0, mois)


# ======================================================================================== registre des calculs (fonctions pures, testées)
CALCULS = {}


def calcul(nom):
    def inscrire(fonction):
        CALCULS[nom] = fonction
        return fonction
    return inscrire


def _res(titre):
    return {'titre': titre, 'hypotheses': [], 'colonnes': [], 'lignes': [], 'totaux': [], 'a_renseigner': [], 'alertes': [], 'resultats': {}}


def _hyp(res, libelle, valeur, affichee=None):
    """Hypothèse lue dans les réponses (modifiable) ; absente : « à renseigner par l'avocat » (jamais une valeur supposée)."""
    if valeur in (None, ''):
        res['hypotheses'].append((libelle, A_RENSEIGNER))
        res['a_renseigner'].append(libelle)
    else:
        res['hypotheses'].append((libelle, affichee if affichee is not None else str(valeur)))


@calcul('capital')
def calcul_capital(v, p=None):
    """Tableau du capital avant et après une cession de titres ou une augmentation de capital (souscription) : valeur nominale, nombre de
    titres et pourcentage par associé, contrôle de la répartition, prix total ou prime d'émission."""
    res = _res('Tableau du capital avant et après l’opération')
    capital, total, n = nombre(v.get('capital_avant')), entier(v.get('titres_avant')), entier(v.get('nb_titres_operation'))
    operation = str(v.get('operation') or '')
    souscription = 'souscription' in fold(operation)
    entrant, cedant, prix = str(v.get('entrant') or '').strip(), str(v.get('cedant') or '').strip(), nombre(v.get('prix_unitaire'))
    _hyp(res, 'Opération', operation)
    _hyp(res, 'Capital social avant l’opération', capital, eur(capital) if capital is not None else None)
    _hyp(res, 'Nombre total de titres avant l’opération', total)
    _hyp(res, 'Nombre de titres cédés ou souscrits', n)
    _hyp(res, 'Nouvel associé', entrant)
    if not souscription:
        _hyp(res, 'Associé cédant', cedant)
    _hyp(res, 'Prix par titre (ou prix d’émission)', prix, eur(prix) if prix is not None else None)
    repartition = []
    for i, (nom, nb) in enumerate(lignes(v.get('repartition_avant'), 2), 1):
        k = entier(nb)
        if not nom or k is None or k < 0:
            res['alertes'].append('Répartition, ligne %d illisible (attendu : Nom ; nombre de titres) : à corriger.' % i)
            continue
        repartition.append([nom, k])
    if not repartition:
        res['a_renseigner'].append('Répartition actuelle du capital')
    if capital is None or not total or n is None or not repartition or not entrant or (not souscription and not cedant):
        res['alertes'].append('Calcul non fait tant que les hypothèses ci-dessus ne sont pas renseignées.')
        return res
    nominal = capital / total
    if arrondi(nominal) != nominal:
        res['alertes'].append('Valeur nominale non ronde au centime (%s) : capital et nombre de titres à vérifier.' % deci(nominal, 6))
    somme = sum(k for _n, k in repartition)
    if somme != total:
        res['alertes'].append('La répartition totalise %d titres pour %d titres déclarés : à vérifier.' % (somme, total))
    apres = [[nom, k] for nom, k in repartition]

    def _ligne(nom):
        for x in apres:
            if fold(x[0]) == fold(nom):
                return x
        x = [nom, 0]
        apres.append(x)
        return x
    if souscription:
        total_apres = total + n
        capital_apres = capital + nominal * n
        _ligne(entrant)[1] += n
        res['totaux'].append(('Capital social après l’opération', eur(capital_apres)))
        if prix is not None:
            if prix < nominal:
                res['alertes'].append('Prix d’émission inférieur à la valeur nominale : à vérifier.')
            res['totaux'].append(('Montant de la souscription', eur(prix * n)))
            res['totaux'].append(('Prime d’émission totale', eur((prix - nominal) * n)))
            res['resultats']['prime_totale'] = arrondi((prix - nominal) * n)
    else:
        total_apres, capital_apres = total, capital
        source = next((x for x in apres if fold(x[0]) == fold(cedant)), None)
        if source is None:
            res['alertes'].append('Le cédant « %s » n’apparaît pas dans la répartition : à vérifier.' % cedant)
            return res
        if source[1] < n:
            res['alertes'].append('Le cédant ne détient que %d titres pour %d titres cédés : à vérifier.' % (source[1], n))
            return res
        source[1] -= n
        _ligne(entrant)[1] += n
        res['totaux'].append(('Capital social après l’opération (inchangé)', eur(capital_apres)))
        if prix is not None:
            res['totaux'].append(('Prix total de la cession', eur(prix * n)))
            res['resultats']['prix_total'] = arrondi(prix * n)
    res['totaux'].insert(0, ('Valeur nominale d’un titre', eur(nominal)))
    res['totaux'].append(('Nombre total de titres après l’opération', str(total_apres)))
    avant = {fold(nom): k for nom, k in repartition}
    res['colonnes'] = ['Associé', 'Titres avant', '% avant', 'Titres après', '% après']
    pourcentages = {}
    for nom, k in apres:
        a = avant.get(fold(nom), 0)
        pa = arrondi(Decimal(a) * 100 / total)
        pp = arrondi(Decimal(k) * 100 / total_apres)
        pourcentages[nom] = pp
        res['lignes'].append([nom, str(a), pct(pa), str(k), pct(pp)])
    res['resultats'].update(nominal=nominal, capital_apres=arrondi(capital_apres), titres_apres=total_apres, pourcentages_apres=pourcentages)
    return res


@calcul('prix_cession')
def calcul_prix_cession(v, p=None):
    """5.6.122 (lot CJ5, ticket A3) : contrôle du prix d'une cession, indépendant du tableau du capital (``controles56122.controler_prix``).
    Réponses attendues : ``valeur_entreprise``, ``dette_brute``, ``tresorerie``, ``bfr_constate``, ``bfr_cible`` (montants), et pour chacun
    ``<poste>_devise``, ``<poste>_date``, ``<poste>_clause``, ``<poste>_emplacement`` ; ``ajout_tresorerie`` (oui/non), ``dette_retenue``
    (« brute » ou « nette »). Une cible absente : « Prix à compléter »."""
    from .controles56122 import POSTES_PRIX, controler_prix
    res = _res('Contrôle du prix de cession')
    saisies = {}
    for cle, libelle in POSTES_PRIX:
        saisies[cle] = {k: v.get('%s_%s' % (cle, k)) for k in ('devise', 'date', 'clause', 'emplacement')}
        saisies[cle]['montant'] = v.get(cle)
        montant = nombre(v.get(cle))
        _hyp(res, libelle, montant, eur(montant) if montant is not None else None)
        if montant is not None:
            saisies[cle]['montant'] = str(montant)
    ajout = str(v.get('ajout_tresorerie') or '').strip().lower() in ('oui', 'true', '1', 'on')
    r = controler_prix(saisies, 'gross' if 'brut' in fold(str(v.get('dette_retenue') or '')) else 'net', ajout)
    res['colonnes'] = ['Contrôle', 'Calcul', 'Résultat']
    res['lignes'] = [list(x) for x in r['lignes']]
    res['alertes'] += [r['statut']] + r['questions'] + r['provenance_a_completer']
    res['resultats'].update(statut=r['statut'], **(r.get('resultats') or {}))
    return res


@calcul('prudhommes')
def calcul_prudhommes(v, p=None):
    """Calculs prud'homaux détaillés : ancienneté (mois entiers), indemnité compensatrice de préavis et congés afférents, indemnité de
    licenciement par tranches, dommages et intérêts en mois de salaire, autres demandes. Durées, fractions, taux et barèmes : réponses de
    l'avocat (loi ou convention collective, à vérifier), jamais supposés."""
    res = _res('Calculs prud’homaux')
    salaire = nombre(v.get('salaire_reference'))
    debut, fin = _date(v.get('date_entree')), _date(v.get('date_sortie'))
    _hyp(res, 'Salaire mensuel brut de référence', salaire, eur(salaire) if salaire is not None else None)
    _hyp(res, 'Date d’entrée', v.get('date_entree'))
    _hyp(res, 'Date de fin retenue pour l’ancienneté', v.get('date_sortie'))
    preavis, taux_cp = nombre(v.get('preavis_mois')), nombre(v.get('taux_conges'))
    f1, seuil, f2, mois_di = nombre(v.get('fraction_1')), nombre(v.get('seuil_annees')), nombre(v.get('fraction_2')), nombre(v.get('mois_dommages'))
    _hyp(res, 'Durée du préavis (mois)', preavis, deci(preavis, 2) if preavis is not None else None)
    _hyp(res, 'Préavis', v.get('preavis_effectue'))
    _hyp(res, 'Taux de l’indemnité de congés payés sur préavis (%)', taux_cp, pct(taux_cp) if taux_cp is not None else None)
    _hyp(res, 'Indemnité de licenciement : fraction de mois par année jusqu’au seuil', v.get('fraction_1'))
    _hyp(res, 'Indemnité de licenciement : seuil (années)', v.get('seuil_annees'))
    _hyp(res, 'Indemnité de licenciement : fraction de mois par année au-delà du seuil', v.get('fraction_2'))
    _hyp(res, 'Dommages et intérêts demandés (mois de salaire)', mois_di, deci(mois_di, 2) if mois_di is not None else None)
    res['colonnes'] = ['Demande', 'Base et formule', 'Montant']
    total = Decimal(0)
    mois = mois_complets(debut, fin)
    annees = Decimal(mois) / 12 if mois is not None else None
    if mois is None:
        res['lignes'].append(['Ancienneté', 'Dates d’entrée et de fin', A_RENSEIGNER])
    else:
        res['lignes'].append(['Ancienneté', '%d mois entiers' % mois, '%d an(s) et %d mois (%s années)' % (mois // 12, mois % 12, deci(annees, 4))])
        res['resultats']['anciennete_mois'] = mois
    non_execute = 'non execute' in fold(str(v.get('preavis_effectue') or ''))
    indemnite_preavis = None
    if not non_execute:
        res['lignes'].append(['Indemnité compensatrice de préavis', 'Préavis exécuté ou payé (selon la réponse)', 'Sans objet'])
    elif salaire is None or preavis is None:
        res['lignes'].append(['Indemnité compensatrice de préavis', 'Salaire × durée du préavis', A_RENSEIGNER])
    else:
        indemnite_preavis = arrondi(salaire * preavis)
        total += indemnite_preavis
        res['lignes'].append(['Indemnité compensatrice de préavis', '%s × %s mois' % (eur(salaire), deci(preavis, 2)), eur(indemnite_preavis)])
        res['resultats']['preavis'] = indemnite_preavis
        if taux_cp is None:
            res['lignes'].append(['Congés payés sur préavis', 'Indemnité de préavis × taux', A_RENSEIGNER])
        else:
            cp = arrondi(indemnite_preavis * taux_cp / 100)
            total += cp
            res['lignes'].append(['Congés payés sur préavis', '%s × %s' % (eur(indemnite_preavis), pct(taux_cp)), eur(cp)])
            res['resultats']['conges_preavis'] = cp
    if salaire is None or annees is None or f1 is None:
        res['lignes'].append(['Indemnité de licenciement', 'Salaire × (années × fraction)', A_RENSEIGNER])
    else:
        if seuil is not None and f2 is not None:
            premiere, au_dela = min(annees, seuil), max(Decimal(0), annees - seuil)
            indemnite = arrondi(salaire * (premiere * f1 + au_dela * f2))
            formule = '%s × (%s × %s + %s × %s)' % (eur(salaire), deci(premiere, 4), v.get('fraction_1'), deci(au_dela, 4), v.get('fraction_2'))
        else:
            indemnite = arrondi(salaire * annees * f1)
            formule = '%s × %s × %s' % (eur(salaire), deci(annees, 4), v.get('fraction_1'))
            res['alertes'].append('Indemnité de licenciement calculée à une seule fraction : seuil et seconde fraction à vérifier.')
        total += indemnite
        res['lignes'].append(['Indemnité de licenciement', formule, eur(indemnite)])
        res['resultats']['indemnite_licenciement'] = indemnite
    if salaire is None or mois_di is None:
        res['lignes'].append(['Dommages et intérêts', 'Salaire × nombre de mois', A_RENSEIGNER])
    else:
        di = arrondi(salaire * mois_di)
        total += di
        res['lignes'].append(['Dommages et intérêts', '%s × %s mois' % (eur(salaire), deci(mois_di, 2)), eur(di)])
        res['resultats']['dommages'] = di
    for i, (libelle, montant) in enumerate(lignes(v.get('autres_demandes'), 2), 1):
        m = nombre(montant)
        if m is None:
            res['lignes'].append([libelle or 'Demande %d' % i, 'Montant déclaré', A_RENSEIGNER])
            continue
        total += arrondi(m)
        res['lignes'].append([libelle or 'Demande %d' % i, 'Montant déclaré', eur(m)])
    res['totaux'].append(('Total des demandes chiffrées', eur(total)))
    res['resultats']['total'] = arrondi(total)
    res['alertes'].append('Droit à chaque indemnité selon le motif de rupture, salaire de référence et barème applicable : à vérifier par l’avocat.')
    return res


@calcul('indexation_loyer')
def calcul_indexation(v, p=None):
    """Indexation du loyer (déterministe) : loyer de référence × indice de la période / indice de référence, variation, régularisation sur
    le nombre de mois déclaré. Plafonnement, clause d'échelle mobile et indice applicable : à vérifier (aucune règle appliquée d'office)."""
    res = _res('Indexation du loyer')
    base, i0 = nombre(v.get('loyer_base')), nombre(v.get('indice_base'))
    _hyp(res, 'Loyer annuel de référence (HT)', base, eur(base) if base is not None else None)
    _hyp(res, 'Indice', v.get('indice_type'))
    _hyp(res, 'Indice de référence', i0, deci(i0, 2) if i0 is not None else None)
    periodes = lignes(v.get('indices_suivants'), 2)
    if not periodes:
        res['a_renseigner'].append('Indices des périodes suivantes')
    res['colonnes'] = ['Période', 'Indice', 'Coefficient', 'Loyer annuel indexé', 'Variation']
    dernier = None
    if base is not None and i0:
        for i, (periode, indice) in enumerate(periodes, 1):
            ix = nombre(indice)
            if ix is None:
                res['alertes'].append('Indice illisible pour « %s » : à corriger.' % (periode or 'ligne %d' % i))
                continue
            loyer = arrondi(base * ix / i0)
            dernier = loyer
            res['lignes'].append([periode or 'Période %d' % i, deci(ix, 2), deci(ix / i0, 6), eur(loyer), pct((ix / i0 - 1) * 100)])
        if dernier is not None:
            res['totaux'].append(('Dernier loyer annuel indexé', eur(dernier)))
            res['totaux'].append(('Loyer mensuel correspondant', eur(dernier / 12)))
            res['resultats']['dernier_loyer'] = dernier
    paye, mois = nombre(v.get('loyer_paye')), nombre(v.get('mois_regularisation'))
    if dernier is not None and paye is not None and mois is not None:
        regul = arrondi((dernier - paye) / 12 * mois)
        res['totaux'].append(('Régularisation sur %s mois ((loyer indexé − loyer payé) / 12 × mois)' % deci(mois, 0), eur(regul)))
        res['resultats']['regularisation'] = regul
    elif dernier is not None:
        res['a_renseigner'].append('Loyer annuel payé et nombre de mois à régulariser (pour la régularisation)')
    res['alertes'].append('Indice applicable, date de révision, plafonnement et clause d’échelle mobile : à vérifier sur le bail et les textes.')
    return res


@calcul('fiscal')
def calcul_fiscal(v, p=None):
    """Rehaussements par chef, reproductibles : droits = base × taux ; majoration = droits × taux de majoration ; intérêt de retard = droits ×
    taux mensuel × nombre de mois ; écart avec les droits notifiés. Taux et durées : réponses de l'avocat (à vérifier), jamais supposés."""
    res = _res('Rehaussements par chef (calcul reproductible)')
    tm, nm = nombre(v.get('taux_interet_mensuel')), nombre(v.get('mois_interet'))
    _hyp(res, 'Taux mensuel de l’intérêt de retard (%)', tm, pct(tm) if tm is not None else None)
    _hyp(res, 'Nombre de mois d’intérêt de retard', nm, deci(nm, 0) if nm is not None else None)
    res['colonnes'] = ['Chef', 'Base rectifiée', 'Droits', 'Majoration', 'Intérêt de retard', 'Total', 'Écart avec les droits notifiés']
    totaux = {k: Decimal(0) for k in ('droits', 'majoration', 'interets', 'total')}
    chefs = lignes(v.get('chefs'), 5)
    if not chefs:
        res['a_renseigner'].append('Chefs de rectification (chef ; base ; taux ; majoration ; droits notifiés)')
    for i, (chef, base_t, taux_t, maj_t, notifie_t) in enumerate(chefs, 1):
        base, taux, maj, notifie = nombre(base_t), nombre(taux_t), nombre(maj_t), nombre(notifie_t)
        if base is None or taux is None:
            res['lignes'].append([chef or 'Chef %d' % i, base_t or A_RENSEIGNER, A_RENSEIGNER, '', '', '', ''])
            continue
        droits = arrondi(base * taux / 100)
        majoration = arrondi(droits * maj / 100) if maj is not None else None
        interets = arrondi(droits * tm / 100 * nm) if tm is not None and nm is not None else None
        total = droits + (majoration or 0) + (interets or 0)
        totaux['droits'] += droits
        totaux['majoration'] += majoration or 0
        totaux['interets'] += interets or 0
        totaux['total'] += total
        ecart = eur(droits - notifie) if notifie is not None else '—'
        res['lignes'].append([chef or 'Chef %d' % i, eur(base), eur(droits), eur(majoration) if majoration is not None else A_RENSEIGNER,
                              eur(interets) if interets is not None else A_RENSEIGNER, eur(total), ecart])
        if notifie is not None and droits != arrondi(notifie):
            res['alertes'].append('« %s » : droits recalculés (%s) différents des droits notifiés (%s) — à examiner.' % (chef or i, eur(droits), eur(notifie)))
    for cle, libelle in (('droits', 'Total des droits'), ('majoration', 'Total des majorations'), ('interets', 'Total de l’intérêt de retard'),
                         ('total', 'Total général')):
        res['totaux'].append((libelle, eur(totaux[cle])))
        res['resultats'][cle] = arrondi(totaux[cle])
    res['alertes'].append('Taux, majorations et intérêt de retard : à vérifier sur la proposition et les textes dans leur version applicable.')
    return res


@calcul('lignes_chiffrees')
def calcul_lignes(v, p=None):
    """Tableau générique de lignes chiffrées : colonnes déclarées par le modèle (``colonnes``, ``numeriques``, ``unites``), totaux par colonne,
    différence par ligne (``difference`` : colonne de base moins d'autres colonnes) et contrôle d'un total contre une réponse (``controle``)."""
    p = p or {}
    res = _res(p.get('titre') or 'Tableau chiffré')
    colonnes = list(p.get('colonnes') or [])
    numeriques = [int(i) for i in p.get('numeriques') or []]
    unites = {int(k): u for k, u in (p.get('unites') or {}).items()}
    diff = p.get('difference') or None
    res['colonnes'] = colonnes + ([diff['libelle']] if diff else [])
    totaux = {i: Decimal(0) for i in numeriques}
    total_diff = Decimal(0)

    def fmt(d, i):
        return eur(d) if unites.get(i, 'eur') == 'eur' else deci(d, 2, unites.get(i, ''))
    rows = lignes(v.get(p.get('champ', '')), len(colonnes))
    if not rows:
        res['a_renseigner'].append(p.get('libelle_champ') or 'Lignes du tableau')
    for n, cellules in enumerate(rows, 1):
        sortie = list(cellules)
        valeurs = {}
        for i in numeriques:
            d = nombre(cellules[i]) if i < len(cellules) else None
            if d is None and cellules[i]:
                res['alertes'].append('Ligne %d, « %s » : nombre illisible (%s) — à corriger.' % (n, colonnes[i], cellules[i]))
            if d is None:
                sortie[i] = A_RENSEIGNER if not cellules[i] or cellules[i] == '' else cellules[i]
                continue
            valeurs[i] = d
            totaux[i] += d
            sortie[i] = fmt(d, i)
        if diff:
            base = valeurs.get(int(diff['de']))
            if base is None:
                sortie.append(A_RENSEIGNER)
            else:
                reste = base - sum(valeurs.get(int(j), Decimal(0)) for j in diff.get('moins') or [])
                total_diff += reste
                sortie.append(fmt(reste, int(diff['de'])))
        res['lignes'].append(sortie)
    for i in numeriques:
        res['totaux'].append(('Total — %s' % colonnes[i], fmt(totaux[i], i)))
        res['resultats']['total_%d' % i] = arrondi(totaux[i])
    if diff:
        res['totaux'].append(('Total — %s' % diff['libelle'], fmt(total_diff, int(diff['de']))))
        res['resultats']['total_difference'] = arrondi(total_diff)
    controle = p.get('controle') or None
    if controle and rows:
        attendu = nombre(v.get(controle['champ']))
        i = int(controle['colonne'])
        if attendu is None:
            res['a_renseigner'].append(controle.get('libelle') or 'Montant de contrôle')
        elif arrondi(attendu) != arrondi(totaux.get(i, Decimal(0))):
            res['alertes'].append('Le total (%s) diffère du montant déclaré (%s) : à vérifier.' % (fmt(totaux[i], i), fmt(attendu, i)))
        else:
            res['totaux'].append(('Contrôle : total égal au montant déclaré', fmt(attendu, i)))
    for x in p.get('verifier') or []:
        res['alertes'].append(str(x))
    return res


@calcul('dft')
def calcul_dft(v, p=None):
    """Déficit fonctionnel temporaire : base journalière × jours × taux, par période. La base journalière est une réponse de l'avocat
    (référentiel à vérifier) : sans elle, rien n'est chiffré."""
    res = _res('Déficit fonctionnel temporaire')
    base = nombre(v.get('dft_base'))
    _hyp(res, 'Base journalière retenue', base, eur(base) if base is not None else None)
    res['colonnes'] = ['Période', 'Jours', 'Taux', 'Montant']
    total = Decimal(0)
    periodes = lignes(v.get('dft_periodes'), 3)
    if not periodes:
        res['a_renseigner'].append('Périodes du déficit fonctionnel temporaire (période ; jours ; taux)')
    for i, (periode, jours_t, taux_t) in enumerate(periodes, 1):
        jours, taux = nombre(jours_t), nombre(taux_t)
        if base is None or jours is None or taux is None:
            res['lignes'].append([periode or 'Période %d' % i, jours_t, taux_t, A_RENSEIGNER])
            continue
        montant = arrondi(base * jours * taux / 100)
        total += montant
        res['lignes'].append([periode or 'Période %d' % i, deci(jours, 0), pct(taux), eur(montant)])
    res['totaux'].append(('Total du déficit fonctionnel temporaire', eur(total)))
    res['resultats']['total'] = arrondi(total)
    return res


@calcul('rupture_commerciale')
def calcul_rupture(v, p=None):
    """Chiffrage aux hypothèses modifiables : chiffre d'affaires annuel moyen, marge, préavis manquant (préavis jugé raisonnable par
    l'avocat moins préavis accordé) → perte de marge ; investissements non amortis à part (fondement à vérifier)."""
    res = _res('Chiffrage de la rupture (hypothèses modifiables)')
    marge, retenu, accorde = nombre(v.get('taux_marge')), nombre(v.get('preavis_retenu_mois')), nombre(v.get('preavis_accorde_mois'))
    invest = nombre(v.get('investissements'))
    _hyp(res, 'Taux de marge retenu (%)', marge, pct(marge) if marge is not None else None)
    _hyp(res, 'Préavis jugé raisonnable par l’avocat (mois)', retenu, deci(retenu, 2) if retenu is not None else None)
    _hyp(res, 'Préavis effectivement accordé (mois)', accorde, deci(accorde, 2) if accorde is not None else None)
    res['colonnes'] = ['Année', 'Chiffre d’affaires']
    cas = []
    for annee, ca in lignes(v.get('ca_annuels'), 2):
        d = nombre(ca)
        if d is None:
            res['alertes'].append('Chiffre d’affaires illisible pour « %s » : à corriger.' % annee)
            continue
        cas.append(d)
        res['lignes'].append([annee, eur(d)])
    if not cas:
        res['a_renseigner'].append('Chiffre d’affaires annuel réalisé avec le partenaire')
        return res
    moyen = sum(cas) / len(cas)
    mensuel = moyen / 12
    res['totaux'].append(('Chiffre d’affaires annuel moyen (%d année(s))' % len(cas), eur(moyen)))
    res['totaux'].append(('Chiffre d’affaires mensuel moyen', eur(mensuel)))
    res['resultats']['ca_moyen'] = arrondi(moyen)
    if marge is None or retenu is None or accorde is None:
        res['alertes'].append('Perte de marge non chiffrée tant que la marge et les préavis ne sont pas renseignés.')
        return res
    manquant = max(Decimal(0), retenu - accorde)
    perte = arrondi(mensuel * marge / 100 * manquant)
    res['totaux'].append(('Marge mensuelle moyenne', eur(mensuel * marge / 100)))
    res['totaux'].append(('Préavis manquant (mois)', deci(manquant, 2)))
    res['totaux'].append(('Perte de marge sur le préavis manquant', eur(perte)))
    res['resultats'].update(manquant=manquant, perte=perte)
    if invest is not None:
        res['totaux'].append(('Investissements non amortis (fondement et preuve à vérifier)', eur(invest)))
        res['totaux'].append(('Total avec les investissements', eur(perte + invest)))
        res['resultats']['total'] = arrondi(perte + invest)
    res['alertes'].append('Durée du préavis raisonnable et nature de la marge : appréciations de l’avocat, à justifier (jurisprudence comparable à rechercher).')
    return res


@calcul('budget_famille')
def calcul_budget(v, p=None):
    """Revenus et charges mensuels par parent (lignes « Parent ; revenus ; charges ») : disponible de chacun. La contribution à l'entretien
    des enfants n'est jamais calculée ici : elle reste « à renseigner par l'avocat »."""
    res = _res('Revenus et charges par parent')
    res['colonnes'] = ['Parent', 'Revenus mensuels', 'Charges mensuelles', 'Disponible']
    par = {}
    for i, (parent, revenus, charges) in enumerate(lignes(v.get('budget'), 3), 1):
        r, c = nombre(revenus) or Decimal(0), nombre(charges) or Decimal(0)
        if nombre(revenus) is None and revenus:
            res['alertes'].append('Ligne %d : revenus illisibles — à corriger.' % i)
        if nombre(charges) is None and charges:
            res['alertes'].append('Ligne %d : charges illisibles — à corriger.' % i)
        x = par.setdefault(parent or 'Parent %d' % i, [Decimal(0), Decimal(0)])
        x[0] += r
        x[1] += c
    if not par:
        res['a_renseigner'].append('Revenus et charges de chaque parent')
    for parent, (r, c) in par.items():
        res['lignes'].append([parent, eur(r), eur(c), eur(r - c)])
        res['resultats'][parent] = arrondi(r - c)
    res['totaux'].append(('Contribution à l’entretien et à l’éducation des enfants', A_RENSEIGNER))
    res['a_renseigner'].append('Montant de la contribution (appréciation de l’avocat ; table de référence indicative à vérifier)')
    return res


# ======================================================================================== outils des actions
def _champs(ctx):
    return {c['id']: c for c in ctx.modele['questionnaire']['champs']}


def _affiche(ctx, champ):
    from . import questionnaires56108 as QS
    v = ctx.valeur(champ)
    c = _champs(ctx).get(champ)
    if v in (None, '') or c is None:
        return None
    return QS.affichage(c, v)


def _cellule(texte):
    return str(texte if texte is not None else '').replace('|', '/').replace('\n', ' ').strip() or ' '


def _md_table(colonnes, rangs):
    if not colonnes:
        return []
    out = ['| ' + ' | '.join(_cellule(c) for c in colonnes) + ' |', '|' + '---|' * len(colonnes)]
    for r in rangs:
        out.append('| ' + ' | '.join(_cellule(c) for c in (list(r) + [''] * len(colonnes))[:len(colonnes)]) + ' |')
    return out


def _entete(ctx, titre):
    d = ctx.dossier()
    return ['# ' + titre, '', 'Dossier : %s — %s.' % (matter_display(d), ctx.modele['libelle']), '', '> ' + AVERTISSEMENT, '']


def _cotes(ctx):
    """Cote attribuée à chaque document choisi, dans l'ordre du choix (préfixe du modèle) : la même dans l'index et dans les tableaux."""
    prefixe = str(ctx.parametres.get('prefixe') or 'D')[:4]
    return {chemin: '%s%d' % (prefixe, i) for i, chemin in enumerate(ctx.row['entrees'].get('documents') or [], 1)}


def _nom(chemin):
    return str(chemin).rsplit('/', 1)[-1]


def _ecrire(ctx, nom_fichier, raw, mime, titre, lid):
    """Fichier neuf du livrable (jamais d'écrasement), relu et inscrit au registre ; même contenu à la reprise : rien n'est réécrit."""
    f = MM._ecrire_livrable(ctx, nom_fichier, raw, mime, 'note', titre, lid)
    return f, {'fichier_' + lid: {k: f[k] for k in ('chemin', 'nom', 'sha256', 'taille')}}


def _nom_fichier(titre, ctx, ext):
    propre = re.sub(r'[^\w’\' -]+', '-', titre, flags=re.UNICODE).strip(' -')[:80] or 'Livrable'
    return '%s - %s.%s' % (propre, ctx.ident[:8], ext)


def _condition(si, valeurs):
    if not si:
        return True
    if si.get('champ') not in valeurs:
        return False
    if 'egal' in si:
        return valeurs[si['champ']] == si['egal']
    return valeurs[si['champ']] in (si.get('dans') or ())


# ---------------------------------------------------------------------------------------- dates relevées dans les pièces
_MOIS = {'janvier': 1, 'fevrier': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'aout': 8, 'septembre': 9, 'octobre': 10,
         'novembre': 11, 'decembre': 12}
_DATE_NUM = re.compile(r'\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b')
_DATE_ISO = re.compile(r'\b(\d{4})-(\d{2})-(\d{2})\b')
_DATE_LETTRES = re.compile(r'\b(\d{1,2})(?:er)?\s+(%s)\s+(\d{4})\b' % '|'.join(_MOIS))


def dates_du_texte(texte):
    """Dates écrites dans un texte (« 12/03/2026 », « 2026-03-12 », « 1er mars 2026 ») → [(date, extrait)] ; dates impossibles ignorées."""
    plat = fold(str(texte or ''))
    out = []
    for rx, ordre in ((_DATE_NUM, 'jma'), (_DATE_ISO, 'amj'), (_DATE_LETTRES, 'jMa')):
        for m in rx.finditer(plat):
            a, b, c = m.groups()
            try:
                if ordre == 'jma':
                    d = date(int(c), int(b), int(a))
                elif ordre == 'amj':
                    d = date(int(a), int(b), int(c))
                else:
                    d = date(int(c), _MOIS[b], int(a))
            except ValueError:
                continue
            debut, fin = max(0, m.start() - 70), min(len(texte), m.end() + 70)
            out.append((d, re.sub(r'\s+', ' ', str(texte)[debut:fin]).strip(), m.start()))
    out.sort(key=lambda x: x[2])
    vus, propres = set(), []
    for d, extrait, _pos in out:
        if (d, extrait) not in vus:
            vus.add((d, extrait))
            propres.append((d, extrait))
    return propres


def _unites(raw, chemin):
    """Unités lues d'un document : pages d'un PDF (« p. 2 »), paragraphes d'un Word (« § 4 »), lignes d'un texte (« l. 7 »)."""
    ext = _nom(chemin).rsplit('.', 1)[-1].lower() if '.' in _nom(chemin) else ''
    if ext == 'pdf':
        try:
            import io
            from ._vendor.pypdf import PdfReader
            pages = PdfReader(io.BytesIO(bytes(raw)), strict=False).pages
            return [('p. %d' % i, p.extract_text() or '') for i, p in enumerate(pages, 1)]
        except Exception:   # noqa: BLE001 — lecteur PDF indisponible : texte d'ensemble
            pass
    unite = '§' if ext == 'docx' else ('l.' if ext in ('txt', 'md') else '§')
    paragraphes = [x for x in MM.texte_fichier(raw, chemin)]
    out, n = [], 0
    for x in paragraphes:
        if x.strip():
            n += 1
            out.append(('%s %d' % (unite, n), x))
    return out


# ======================================================================================== actions génériques
@MM.action('documents.inventaire', distante=True, recalculable=True, libelle='Index des documents d’entrée et chronologie des dates relevées')
def a_inventaire(ctx):
    """Index des documents choisis (cote, catégorie, contenu lu, empreinte), documents attendus absents, chronologie des dates relevées avec
    leur emplacement. Lecture seule des pièces ; un format non lu est indiqué, jamais deviné."""
    p = ctx.parametres
    titre = p.get('titre') or 'Index des documents'
    lid = p.get('livrable') or 'index'
    cotes = _cotes(ctx)
    categories = [(str(c[0]), [fold(m) for m in c[1]]) for c in p.get('categories') or []]
    index, dates, illisibles = [], [], []
    trouves = set()
    for chemin, cote in cotes.items():
        nom = _nom(chemin)
        try:
            raw, _info = MM._lire_fichier(ctx, chemin)
            unites = _unites(raw, chemin)
        except Stop as ex:
            illisibles.append(nom)
            index.append([cote, nom, 'Non lu', MM.message(str(ex).split(':')[0]), ''])
            continue
        sha = MM._sha(raw)
        debut = fold(nom + ' ' + ' '.join(t for _u, t in unites[:30])[:3000])
        cat = next((lib for lib, mots in categories if any(m in debut for m in mots)), 'Autre')
        for lib, mots in p.get('attendus') or []:
            if any(fold(m) in fold(nom) or fold(m) in debut for m in mots):
                trouves.add(lib)
        sorte = unites[0][0].split(' ')[0] if unites else '§'
        index.append([cote, nom, cat, '%d %s' % (len(unites), {'p.': 'page(s)', 'l.': 'ligne(s)'}.get(sorte, 'paragraphe(s)')), sha[:12]])
        for u, texte in unites:
            for d, extrait in dates_du_texte(texte):
                if len(dates) < MAX_DATES:
                    dates.append((d, cote, u, extrait))
    dates.sort(key=lambda x: (x[0], x[1]))
    manquants = [lib for lib, _m in p.get('attendus') or [] if lib not in trouves]
    md = _entete(ctx, titre)
    md += ['Cotes attribuées par AxiorHub dans l’ordre des documents choisis : à rapprocher de la cote officielle du dossier.', '']
    md += _md_table(['Cote', 'Document', 'Catégorie', 'Contenu lu', 'Empreinte'], index) if index else ['Aucun document choisi pour cette mission.']
    if p.get('attendus'):
        md += ['', '## Documents attendus', ''] + _md_table(['Document attendu', 'Trouvé parmi les documents choisis'],
                                                           [[lib, 'Oui' if lib in trouves else 'Non'] for lib, _m in p['attendus']])
    md += ['', '## Chronologie (dates relevées dans les documents)', '']
    md += _md_table(['Date', 'Cote', 'Emplacement', 'Extrait'], [[MM._date_fr(d), c, u, x] for d, c, u, x in dates]) if dates else [
        'Aucune date relevée dans les documents lus.']
    f, recus = _ecrire(ctx, _nom_fichier(titre, ctx, 'md'), '\n'.join(md).encode('utf-8'), 'text/markdown', titre, lid)
    reste = ['Document attendu non fourni : %s.' % x for x in manquants][:6]
    if illisibles:
        reste.append('Documents non lus (format) : %s.' % ', '.join(illisibles)[:200])
    if dates:
        reste.append('Chronologie : dates relevées automatiquement dans les pièces, à contrôler sur chaque pièce.')
    rangs = [{'nature': r[0], 'texte': '%s — %s' % (r[1], r[2])} for r in index][:25]
    rangs += [{'nature': MM._date_fr(d), 'texte': '%s, %s' % (c, u), 'passage': x[:200]} for d, c, u, x in dates][:15]
    recus.update(documents=len(index), dates=len(dates), manquants=len(manquants))
    return {'etat': 'fait', 'recus': recus, 'reste': reste,
            'livrables': {lid: {'etat': 'pret', 'libelle': titre, 'etape': ctx.etape['id'], **f, 'tableau': rangs,
                                'apercu': '%d document(s) indexé(s), %d date(s) relevée(s), %d document(s) attendu(s) absent(s).' % (len(index), len(dates), len(manquants))}},
            'message': 'Index préparé : %d document(s), %d date(s) relevée(s).' % (len(index), len(dates))}


def _piece(cellule, cotes):
    """Preuve citée dans un tableau → document choisi correspondant (nom contenu, ou nom du fichier contenu dans la cellule)."""
    c = fold(cellule or '').strip()
    if not c:
        return None
    for chemin, cote in cotes.items():
        nom = fold(_nom(chemin))
        racine = nom.rsplit('.', 1)[0]
        if c == fold(cote) or c in nom or (len(racine) >= 4 and racine in c):
            return '%s (%s)' % (_nom(chemin), cote)
    return None


@MM.action('tableau.matrice', distante=True, recalculable=True, libelle='Tableau de travail à colonnes déclarées, preuves rattachées aux pièces')
def a_matrice(ctx):
    """Tableau de travail : une ligne par élément déclaré dans la réponse (colonnes séparées par « ; ») ; cellule requise vide : « à
    compléter » ; colonne de preuve : chaque preuve rattachée à un document choisi, sinon signalée. Aucune ligne inventée."""
    p = ctx.parametres
    colonnes = list(p.get('colonnes') or [])
    if not colonnes:
        return {'etat': 'bloque', 'message': MESSAGES['tableau_sans_colonnes']}
    titre = p.get('titre') or 'Tableau de travail'
    lid = p.get('livrable') or 'tableau'
    cotes = _cotes(ctx)
    preuve = p.get('colonne_preuve')
    requises = set(int(i) for i in p.get('requises') or [0])
    rangs, non_rattachees, a_completer = [], 0, 0
    sources = lignes(ctx.valeur(p.get('champ', '')), len(colonnes))
    for cellules in sources:
        sortie = []
        for i, c in enumerate(cellules):
            if not c and i in requises:
                sortie.append(A_COMPLETER)
                a_completer += 1
            elif preuve is not None and i == int(preuve) and c:
                trouve = _piece(c, cotes)
                if trouve:
                    sortie.append(trouve)
                else:
                    sortie.append('%s — pièce non retrouvée parmi les documents choisis' % c)
                    non_rattachees += 1
            elif preuve is not None and i == int(preuve):
                sortie.append('à rattacher à une pièce')
                non_rattachees += 1
            else:
                sortie.append(c)
        rangs.append(sortie)
    reste = []
    if not rangs:
        rangs = [[A_COMPLETER] * len(colonnes)]
        reste.append('Tableau « %s » à compléter : répondez à la question « %s ».' % (titre, (_champs(ctx).get(p.get('champ', '')) or {}).get('libelle', '')))
    if non_rattachees:
        reste.append('%s : %d preuve(s) à rattacher à une pièce du dossier.' % (titre, non_rattachees))
    if a_completer:
        reste.append('%s : %d cellule(s) à compléter.' % (titre, a_completer))
    reste += [str(x) for x in p.get('verifier') or []][:4]
    md = _entete(ctx, titre)
    if p.get('note'):
        md += [str(p['note']), '']
    md += _md_table(colonnes, rangs)
    f, recus = _ecrire(ctx, _nom_fichier(titre, ctx, 'md'), '\n'.join(md).encode('utf-8'), 'text/markdown', titre, lid)
    recus.update(lignes=len(sources), preuves_a_rattacher=non_rattachees)
    tableau = [{'nature': r[0], 'texte': ' — '.join(x for x in r[1:] if x)} for r in rangs][:40]
    return {'etat': 'fait', 'recus': recus, 'reste': reste[:8],
            'livrables': {lid: {'etat': 'pret', 'libelle': titre, 'etape': ctx.etape['id'], **f, 'tableau': tableau,
                                'apercu': '%d ligne(s) ; colonnes : %s.' % (len(sources), ', '.join(colonnes))}},
            'message': 'Tableau préparé : %d ligne(s).' % len(sources)}


@MM.action('calcul.tableau', distante=True, recalculable=True, libelle='Tableau calculé par le code (hypothèses modifiables)')
def a_calcul(ctx):
    """Calcul déterministe du registre ``CALCULS`` sur les réponses de la mission (hypothèses modifiables) : tableau en Markdown, totaux et
    cellules « à renseigner par l'avocat » ; aucune valeur supposée."""
    p = ctx.parametres
    fonction = CALCULS.get(p.get('calcul'))
    if fonction is None:
        return {'etat': 'bloque', 'message': MESSAGES['calcul_inconnu']}
    res = fonction(dict(ctx.valeurs), p)
    titre = p.get('titre') or res['titre']
    lid = p.get('livrable') or 'calcul'
    md = _entete(ctx, titre)
    md += ['Calcul fait par le code, de façon déterministe, à partir des hypothèses ci-dessous : modifiez une réponse de la mission pour le '
           'refaire. Aucune valeur n’est supposée : une cellule « %s » attend votre réponse.' % A_RENSEIGNER, '']
    if res['hypotheses']:
        md += ['## Hypothèses', ''] + _md_table(['Hypothèse', 'Valeur retenue'], res['hypotheses']) + ['']
    if res['colonnes'] and res['lignes']:
        md += ['## Calcul', ''] + _md_table(res['colonnes'], res['lignes']) + ['']
    if res['totaux']:
        md += ['## Résultats', ''] + _md_table(['Résultat', 'Montant'], res['totaux']) + ['']
    if res['a_renseigner']:
        md += ['## À renseigner par l’avocat', ''] + ['- ' + x for x in res['a_renseigner']] + ['']
    if res['alertes']:
        md += ['## Points à vérifier', ''] + ['- ' + x for x in res['alertes']]
    f, recus = _ecrire(ctx, _nom_fichier(titre, ctx, 'md'), '\n'.join(md).encode('utf-8'), 'text/markdown', titre, lid)
    tableau = [{'nature': a, 'texte': b} for a, b in res['totaux']] + [{'nature': 'À renseigner par l’avocat', 'texte': x} for x in res['a_renseigner']]
    reste = ['%s — %s : %s.' % (titre, 'à renseigner par l’avocat', x) for x in res['a_renseigner']][:4] + res['alertes'][:6]
    recus.update(calcul=p.get('calcul'), a_renseigner=len(res['a_renseigner']))
    principal = res['totaux'][-1] if res['totaux'] else ('', '')
    return {'etat': 'fait', 'recus': recus, 'reste': reste,
            'livrables': {lid: {'etat': 'pret', 'libelle': titre, 'etape': ctx.etape['id'], **f, 'tableau': tableau[:40],
                                'apercu': ('%s : %s.' % principal) if principal[0] else 'Hypothèses à renseigner.'}},
            'message': 'Calcul fait par le code (%d hypothèse(s) à renseigner).' % len(res['a_renseigner'])}


@MM.action('note.trame', distante=True, recalculable=True, libelle='Note structurée : faits, questions, plan, points à vérifier')
def a_note(ctx):
    """Note en Word composée par le code : sections déclarées par le modèle (réponses, points, documents, sources à relire), points « à
    vérifier » reportés dans la carte. Une étape de rédaction prépare le plan et les sections à rédiger : rien n'est rédigé d'office."""
    from . import trames56117 as T
    p = ctx.parametres
    titre = p.get('titre') or 'Note'
    lid = p.get('livrable') or 'note'
    champs = _champs(ctx)
    cotes = _cotes(ctx)
    corps = [T._p(titre, 'Titre'), T._p('Dossier : %s — %s' % (matter_display(ctx.dossier()), ctx.modele['libelle'])), T._p(AVERTISSEMENT)]
    texte, verifier, manquants = [titre], [], 0
    for section in p.get('sections') or []:
        if not _condition(section.get('si'), ctx.valeurs):
            continue
        corps.append(T._p(section.get('titre') or 'Section', 'Article'))
        texte.append(section.get('titre') or '')
        for cid in section.get('champs') or []:
            c = champs.get(cid)
            if c is None:
                continue
            valeur = _affiche(ctx, cid)
            if valeur is None:
                manquants += 1
            for i, ligne in enumerate(str(valeur if valeur is not None else A_COMPLETER).splitlines() or [A_COMPLETER]):
                corps.append(T._p(('%s : %s' % (c['libelle'], ligne)) if i == 0 else '– ' + ligne))
                texte.append(ligne)
        for point in section.get('points') or []:
            corps.append(T._p('– ' + point))
            texte.append(point)
        for point in section.get('verifier') or []:
            corps.append(T._p('– À vérifier : ' + point))
            verifier.append(point)
        if section.get('documents'):
            if not cotes:
                corps.append(T._p('Aucun document choisi pour cette mission.'))
            for chemin, cote in cotes.items():
                corps.append(T._p('– %s : %s' % (cote, _nom(chemin))))
        if section.get('livrables'):
            for l in section['livrables']:
                x = ctx.livrables.get(l) or {}
                corps.append(T._p('– %s : %s' % (x.get('libelle') or l, x.get('nom') or 'pas encore préparé')))
        if section.get('sources'):
            for s in ctx.modele['sources_officielles'] or ['Aucune source déclarée.']:
                corps.append(T._p('– ' + s))
    if p.get('redaction'):
        corps.append(T._p('Sections à rédiger', 'Article'))
        for s in p.get('plan') or []:
            corps.append(T._p('– ' + s))
        corps.append(T._p('Rédaction à compléter par l’avocat ou par l’assistant depuis Produire : rien n’est rédigé d’office.'))
    raw = T.paquet(T._document(corps))
    f, recus = _ecrire(ctx, _nom_fichier(titre, ctx, 'docx'), raw, MM.DOCX, titre, lid)
    reste = ['%s — à vérifier : %s' % (titre, x) for x in verifier][:6]
    if p.get('redaction'):
        reste.append('%s : trame préparée ; la rédaction reste à faire (rien n’est rédigé d’office).' % titre)
    recus.update(sections=len(p.get('sections') or []), a_completer=manquants)
    return {'etat': 'fait', 'recus': recus, 'reste': reste,
            'livrables': {lid: {'etat': 'pret', 'libelle': titre, 'etape': ctx.etape['id'], **f,
                                'apercu': ' '.join(x for x in texte if x)[:400]}},
            'message': 'Note préparée (%d réponse(s) à compléter, %d point(s) à vérifier).' % (manquants, len(verifier))}


@MM.action('suivi.echeance', recalculable=True, libelle='Prochaine action et échéance vérifiée par l’avocat')
def a_echeance(ctx):
    """Prochaine action enregistrée, avec l'échéance que l'avocat a VÉRIFIÉE (réponse datée) ; sans elle, aucune date n'est inscrite :
    jamais de délai générique ni de date calculée."""
    pa = ctx.modele['prochaine_action']
    echeance = str(ctx.valeur(ctx.parametres.get('champ', 'echeance_verifiee')) or '')
    prochaine = {'libelle': pa['libelle'], 'suivi': pa['suivi'], 'echeance': echeance, 'echeance_fr': MM._date_fr(echeance) if echeance else '',
                 'le': MM._maintenant()}
    reste = [] if echeance else ['Aucune échéance inscrite : indiquez celle que vous avez vérifiée sur la pièce ou le texte (rien n’est calculé d’office).']
    return {'etat': 'fait', 'prochaine': prochaine, 'recus': {'prochaine': pa['libelle'][:200], 'echeance': echeance}, 'reste': reste,
            'message': 'Prochaine action enregistrée%s.' % ((' ; échéance vérifiée : ' + prochaine['echeance_fr']) if echeance else ' (sans échéance)')}


# ======================================================================================== briques des déclarations
FORMAT_Q = 'axiorhub-questionnaire-1'
CONTROLES_FIN = ['livrables_indispensables', 'fichiers_identiques', 'aucun_envoi']
INTERDITS = ['envoyer_courriel', 'signer_document', 'deposer_juridiction', 'emettre_facture', 'supprimer']
PETITS_NOTE = ['faits', 'questions_juridiques', 'plan']


def _questionnaire(champs):
    return {'format': FORMAT_Q, 'systeme_juridique': DROIT, 'langue': 'fr', 'champs': champs + [ECHEANCE]}


def T(ident, libelle, groupe='operation', **plus):
    return {'id': ident, 'libelle': libelle, 'type': 'texte', 'groupe': groupe, **plus}


def M(ident, libelle, groupe='economie', **plus):
    return {'id': ident, 'libelle': libelle, 'type': 'montant', 'groupe': groupe, 'devise': 'EUR', **plus}


def D(ident, libelle, groupe='conditions', **plus):
    return {'id': ident, 'libelle': libelle, 'type': 'date', 'groupe': groupe, **plus}


def B(ident, libelle, groupe='conditions', **plus):
    return {'id': ident, 'libelle': libelle, 'type': 'booleen', 'groupe': groupe, **plus}


def C(ident, libelle, options, groupe='operation', **plus):
    return {'id': ident, 'libelle': libelle, 'type': 'choix', 'groupe': groupe, 'options': list(options), **plus}


def L(ident, libelle, format_ligne, groupe='operation', **plus):
    """Question à lignes (tableau) : une ligne par élément, colonnes séparées par « ; »."""
    return {'id': ident, 'libelle': libelle, 'type': 'texte', 'groupe': groupe, 'multiligne': True,
            'aide': 'Une ligne par élément, colonnes séparées par « ; » : %s.' % format_ligne, **plus}


ECHEANCE = D('echeance_verifiee', 'Prochaine échéance vérifiée par l’avocat (facultatif)',
             aide='Date lue sur la pièce ou dans le texte applicable : AxiorHub ne calcule aucun délai.')


def _condition_etape(x, actif_si):
    """Étape conditionnelle : la réponse qui en décide devient une question indispensable de « Ce qui manque » (jamais une étape muette)."""
    if actif_si:
        x['actif_si'] = actif_si
        x['requiert'] = [actif_si['champ']] + [c for c in x['requiert'] if c != actif_si['champ']]
    return x


def INDEX(categories, attendus, prefixe='D', titre='Index des documents et chronologie'):
    return {'id': 'index', 'libelle': 'Index des documents d’entrée et chronologie', 'action': 'documents.inventaire', 'competence': 'controle_code',
            'livrables': ['index'], 'petits_modeles': ['faits'],
            'parametres': {'titre': titre, 'livrable': 'index', 'prefixe': prefixe, 'categories': categories, 'attendus': attendus}}


def MATRICE(ident, libelle, champ, colonnes, preuve=None, requiert=(), apres=('index',), verifier=(), note='', actif_si=None, requises=(0,), prefixe='D'):
    x = {'id': ident, 'libelle': libelle, 'action': 'tableau.matrice', 'competence': 'controle_code', 'requiert': list(requiert), 'apres': list(apres),
         'livrables': [ident], 'parametres': {'titre': libelle, 'livrable': ident, 'champ': champ, 'colonnes': list(colonnes), 'requises': list(requises),
                                              'verifier': list(verifier), 'note': note, 'prefixe': prefixe}}
    if preuve is not None:
        x['parametres']['colonne_preuve'] = preuve
    return _condition_etape(x, actif_si)


def CALC(ident, libelle, calcul_nom, requiert=(), apres=(), actif_si=None, **params):
    x = {'id': ident, 'libelle': libelle, 'action': 'calcul.tableau', 'competence': 'controle_code', 'requiert': list(requiert), 'apres': list(apres),
         'livrables': [ident], 'parametres': {'calcul': calcul_nom, 'titre': libelle, 'livrable': ident, **params}}
    return _condition_etape(x, actif_si)


def NOTE(ident, libelle, sections, requiert=(), apres=('index',), competence='assistant_juridique', redaction=False, plan=(), actif_si=None):
    """Note composée par le code ; ``redaction`` : étape de rédaction (marquée ``ia``, facultative) : plan et sections à rédiger, rien d'office."""
    x = {'id': ident, 'libelle': libelle, 'action': 'note.trame', 'competence': 'redaction_cabinet' if redaction else competence, 'requiert': list(requiert),
         'apres': list(apres), 'livrables': [ident], 'petits_modeles': ['plan', 'sections'] if redaction else list(PETITS_NOTE),
         'parametres': {'titre': libelle, 'livrable': ident, 'sections': sections, 'redaction': bool(redaction), 'plan': list(plan)}}
    if redaction:
        x.update(ia=True, facultative=True)
    return _condition_etape(x, actif_si)


def SUIVI(apres):
    return {'id': 'suivi', 'libelle': 'Prochaine action et échéance vérifiée', 'action': 'suivi.echeance', 'competence': 'controle_code', 'apres': list(apres),
            'parametres': {'champ': 'echeance_verifiee'}}


def SUIVI_TABLEAU(ident, libelle, titre, elements, apres):
    return {'id': ident, 'libelle': libelle, 'action': 'tableau.suivi', 'competence': 'controle_code', 'apres': list(apres), 'livrables': [ident],
            'parametres': {'titre': titre, 'livrable': ident, 'elements': elements}}


def LIV(ident, libelle, role='document', indispensable=True):
    return {'id': ident, 'role': role, 'libelle': libelle, 'indispensable': indispensable, 'preuves': ['registre', 'sha256']}


LIV_INDEX = LIV('index', 'Index des documents et chronologie')
SOURCES = {'titre': 'Sources à relire avant qualification', 'sources': True}
DOCUMENTS = {'titre': 'Documents réunis (cotes)', 'documents': True}


# Déclencheurs communs : une mission guidée se lance par une demande de travail (« prépare », « monte », « pilote »…), jamais par une question,
# un document isolé (note, courrier, acte à rédiger), un devis ou une facture : ces demandes suivent leur chemin habituel.
VERBES = ('prepare|preparer|preparez|monte|monter|pilote|piloter|audite|auditer|chiffre|chiffrer|mets|mettre|fais le point|faire le point|aide moi|'
          'lance|lancer|organise|organiser|constitue|constituer|instruis|instruire|suis|suivre|gere|gerer|conduis|conduire|accompagne|accompagner')
EXCLUS_COMMUNS = ['devis', 'facture', 'factures', 'facturer', 'redige', 'rediger', 'redigez', 'quel', 'quels', 'quelle', 'quelles', 'que faut il', 'comment',
                  'pourquoi', 'est ce que', 'combien de', 'resume', 'resumer', 'traduis', 'traduire', 'convertis', 'une note', 'note sur', 'courrier', 'mail',
                  'courriel', 'pieces au soutien']


def _modele(ident, libelle, famille, objectif, role_avocat, perimetre, groupes, exclus, entrees, champs, etapes, livrables, prochaine, sources, resultat):
    groupes = [[VERBES] + list(g) for g in groupes]
    exclus = list(exclus) + [x for x in EXCLUS_COMMUNS if x not in exclus]
    return {'format': MM.FORMAT, 'id': ident, 'version': 1, 'statut': 'experimental', 'famille': famille, 'droit': DROIT, 'libelle': libelle,
            'objectif': objectif, 'role_avocat': role_avocat, 'perimetre': perimetre, 'interdits': list(INTERDITS),
            'declencheurs': {'groupes': groupes, 'exclus': exclus},
            'documents_entree': [{'id': i, 'libelle': lib, 'genre': 'document', 'indispensable': False} for i, lib in entrees],
            'questionnaire': _questionnaire(champs), 'etapes': etapes, 'livrables': livrables, 'controles_fin': list(CONTROLES_FIN),
            'prochaine_action': {'suivi_jours': 0, **prochaine}, 'sources_officielles': [s + ' — à relire' for s in sources], 'resultat': resultat}


MODELES_METIER = []

# 1. Sociétés — cession de titres et entrée d'un associé ------------------------------------------------------------------------------------
_SOUSCRIPTION = 'Augmentation de capital (souscription)'
MODELES_METIER.append(_modele(
    'societes_entree_associe', 'Sociétés : cession de titres et entrée d’un associé', 'societes',
    'Préparer l’entrée d’un associé par cession de titres ou par souscription : manques identifiés, clauses statutaires et du pacte relevées, tableau '
    'du capital avant et après calculé par le code, note d’options, trames des actes et suivi de la réalisation.',
    'Conseil de la société, du cédant ou de l’entrant (à préciser au dossier)',
    ['Lire les statuts, le pacte, les actes et les comptes réunis', 'Calculer le capital avant et après l’opération', 'Préparer la note d’options et les trames d’actes',
     'Suivre conditions, signatures, paiements et formalités'],
    [['entree|entrer|faire entrer|arrivee', 'capital|associe|associee|associes'], ['cession|ceder|cede', 'parts sociales|actions|titres'],
     ['augmentation de capital', 'souscription|souscrire|nouvel associe|nouvelle associee|investisseur'], ['mission guidee', 'cession']],
    ['fonds de commerce', 'agricole', 'gaec', 'earl', 'rural', 'fermage', 'urssaf'],
    [('statuts', 'Statuts à jour'), ('pacte', 'Pacte d’associés'), ('actes', 'Actes et décisions antérieurs'), ('comptes', 'Derniers comptes'),
     ('identites', 'Identités et extrait d’immatriculation')],
    [C('forme_sociale', 'Forme de la société', ['SARL (parts sociales)', 'SAS ou SA (actions)', 'Autre forme (à préciser)']),
     C('operation', 'Mode d’entrée', ['Cession de titres', _SOUSCRIPTION]),
     T('entrant', 'Nouvel associé (nom ou dénomination)', 'parties'),
     T('cedant', 'Associé cédant', 'parties', actif_si={'champ': 'operation', 'egal': 'Cession de titres'}),
     M('capital_avant', 'Capital social actuel'),
     T('titres_avant', 'Nombre total de titres avant l’opération', 'economie', aide='Nombre entier, tel qu’il figure aux statuts à jour.'),
     L('repartition_avant', 'Répartition actuelle du capital', 'associé ; nombre de titres', 'economie'),
     T('nb_titres_operation', 'Nombre de titres cédés ou souscrits', 'economie'),
     M('prix_unitaire', 'Prix par titre (cession) ou prix d’émission (souscription)', aide='Facultatif : sans prix, le tableau le laisse à renseigner.'),
     T('financement', 'Financement du prix', 'economie', multiligne=True),
     C('garanties', 'Garanties envisagées', ['Garantie d’actif et de passif', 'Déclarations seules', 'Aucune garantie', 'À décider'], 'conditions'),
     C('agrement', 'Clause d’agrément', ['Prévue par les statuts ou le pacte', 'Absente', 'À vérifier dans les statuts'], 'conditions',
       aide='Lue par l’avocat dans les statuts et le pacte ; AxiorHub ne tranche pas.'),
     C('preemption', 'Droit de préemption', ['Prévu par les statuts ou le pacte', 'Absent', 'À vérifier dans les statuts'], 'conditions'),
     C('inalienabilite', 'Clause d’inaliénabilité', ['Prévue par les statuts ou le pacte', 'Absente', 'À vérifier dans les statuts'], 'conditions'),
     T('gouvernance', 'Changements de gouvernance (mandats, droits de vote, pacte)', 'pouvoirs', multiligne=True),
     B('signatures_obtenues', 'Actes signés par toutes les parties'), B('paiement_recu', 'Prix payé ou souscription libérée (justificatif reçu)'),
     B('formalites_faites', 'Formalités accomplies (récépissés reçus)')],
    [INDEX([['Statuts', ['statuts']], ['Pacte', ['pacte']], ['Actes et décisions', ['proces verbal', 'assemblee', 'decision', 'acte']],
            ['Comptes', ['bilan', 'comptes', 'liasse']], ['Identité et immatriculation', ['kbis', 'identite', 'immatriculation']]],
           [['Statuts à jour', ['statuts']], ['Pacte d’associés', ['pacte']], ['Derniers comptes', ['bilan', 'comptes']]]),
     NOTE('clauses', 'Clauses statutaires et du pacte à appliquer', [
         {'titre': 'Société et opération', 'champs': ['forme_sociale', 'operation', 'entrant', 'cedant']},
         {'titre': 'Clauses relevées par l’avocat', 'champs': ['agrement', 'preemption', 'inalienabilite']},
         {'titre': 'Parts sociales de SARL', 'si': {'champ': 'forme_sociale', 'egal': 'SARL (parts sociales)'}, 'verifier': [
             'Agrément de la cession de parts à un tiers : majorité et procédure prévues par la loi et les statuts',
             'Forme de la cession et formalités d’opposabilité à la société et aux tiers']},
         {'titre': 'Actions de SAS ou de SA', 'si': {'champ': 'forme_sociale', 'egal': 'SAS ou SA (actions)'}, 'verifier': [
             'Clauses statutaires d’agrément, de préemption ou d’inaliénabilité et leurs délais',
             'Ordre de mouvement et inscription au registre des mouvements de titres']},
         {'titre': 'Procédures et délais', 'verifier': ['Délais de notification et de réponse des clauses : lus dans les statuts et le pacte, aucun délai appliqué d’office']},
         DOCUMENTS, SOURCES], requiert=['forme_sociale', 'operation']),
     CALC('capital', 'Tableau du capital avant et après', 'capital',
          requiert=['operation', 'capital_avant', 'titres_avant', 'repartition_avant', 'nb_titres_operation', 'entrant']),
     NOTE('note_options', 'Note d’options : cession ou souscription', [
         {'titre': 'Faits', 'champs': ['forme_sociale', 'operation', 'entrant', 'nb_titres_operation', 'prix_unitaire']},
         {'titre': 'Prix, financement et garanties', 'champs': ['financement', 'garanties']},
         {'titre': 'Gouvernance', 'champs': ['gouvernance']},
         {'titre': 'Options à comparer', 'points': ['Cession de titres : prix au cédant, capital inchangé, agrément et préemption à purger.',
                                                    'Souscription : apport à la société, capital augmenté, décision collective et droit préférentiel à traiter.']},
         {'titre': 'Tableau du capital', 'livrables': ['capital']},
         {'titre': 'En cas de litige', 'verifier': ['Refus d’agrément, contestation d’une décision sociale ou mise en jeu de la garantie : dossier à constituer séparément']}],
         requiert=['operation'], apres=('index', 'capital')),
     NOTE('trames_actes', 'Trames des actes de réalisation', [
         {'titre': 'Actes à préparer', 'points': ['Acte de cession ou bulletin de souscription', 'Décisions des associés', 'Pacte ou avenant au pacte',
                                                  'Garantie', 'Formalités']}],
         apres=('note_options',), redaction=True, plan=['Parties et titres', 'Prix et paiement', 'Conditions', 'Garanties', 'Formalités']),
     SUIVI_TABLEAU('realisation', 'Suivi de la réalisation (prêt, manquant, à décider, réalisé avec preuve)', 'Suivi de la réalisation de l’entrée au capital', [
         {'libelle': 'Statuts à jour', 'document': ['statuts']}, {'libelle': 'Pacte d’associés', 'document': ['pacte']},
         {'libelle': 'Clause d’agrément examinée', 'champ': 'agrement'}, {'libelle': 'Prix par titre', 'champ': 'prix_unitaire'},
         {'libelle': 'Signatures', 'champ': 'signatures_obtenues', 'preuve': True}, {'libelle': 'Paiement ou libération', 'champ': 'paiement_recu', 'preuve': True},
         {'libelle': 'Formalités et récépissés', 'champ': 'formalites_faites', 'preuve': True}], ['capital']),
     SUIVI(['note_options', 'realisation'])],
    [LIV_INDEX, LIV('clauses', 'Clauses à appliquer', 'note_synthese'), LIV('capital', 'Tableau du capital avant et après'),
     LIV('note_options', 'Note d’options', 'note_synthese'), LIV('trames_actes', 'Trames des actes', 'acte_word', False),
     LIV('realisation', 'Suivi de la réalisation')],
    {'libelle': 'Relisez le tableau du capital et la note d’options, puis arrêtez avec le client le mode d’entrée.',
     'detail': 'Les clauses, majorités et délais statutaires restent à vérifier sur les statuts et le pacte ; rien n’est signé ni déposé.',
     'suivi': 'Suivre conditions, signatures, paiements et récépissés'},
    ['Code de commerce, articles L. 223-13 et suivants (cession de parts de SARL)', 'Code de commerce, articles L. 227-13 et suivants (clauses statutaires de SAS)',
     'Code de commerce, article L. 228-23 (agrément dans les sociétés par actions)', 'Code général des impôts, article 726 (droits d’enregistrement)'],
    'Dossier de réalisation complet : capital cohérent avant et après, clauses relevées, options comparées, engagements suivis.'))

# 2. Immobilier — désordres après travaux ---------------------------------------------------------------------------------------------------
_EXPERTISE = 'Expertise judiciaire'
MODELES_METIER.append(_modele(
    'immobilier_desordres', 'Immobilier : désordres après travaux', 'immobilier',
    'Réunir les preuves des désordres apparus après travaux, distinguer chaque désordre et chaque intervenant, rattacher chaque affirmation à une pièce, '
    'chiffrer les demandes et préparer la voie amiable ou l’expertise.',
    'Conseil du maître d’ouvrage, de l’entreprise ou de l’assureur (à préciser)',
    ['Lire devis, marchés, factures, procès-verbaux, photos, échanges et rapports', 'Tenir le tableau désordre, preuve, intervenant, demande, suite',
     'Chiffrer les reprises', 'Préparer demandes de documents, déclarations et stratégie'],
    [['desordres|desordre|malfacons|malfacon|fissures|infiltrations|vices de construction', 'travaux|chantier|reception|construction|renovation|maison']],
    ['bail commercial', 'fermage', 'loyer'],
    [('marches', 'Devis et marchés'), ('factures', 'Factures'), ('reception', 'Procès-verbal de réception et réserves'), ('photos', 'Photos datées'),
     ('echanges', 'Échanges'), ('assurances', 'Attestations d’assurance'), ('rapports', 'Rapports et constats')],
    [C('client_qualite', 'Qualité du client', ['Maître d’ouvrage', 'Entreprise', 'Assureur', 'Autre'], 'parties'),
     D('date_reception', 'Date de réception des travaux', aide='Lue sur le procès-verbal ; sans réception, répondez « Je ne sais pas ».'),
     B('reserves', 'Réserves émises à la réception'),
     L('desordres', 'Désordres constatés', 'désordre ; preuve (nom de la pièce) ; intervenant ; demande ; suite'),
     L('intervenants', 'Intervenants et assureurs', 'nom ; rôle ; assureur', 'parties'),
     L('chiffrage', 'Chiffrage des reprises', 'désordre ; montant du devis de reprise', 'economie'),
     C('dommages_ouvrage', 'Assurance dommages-ouvrage', ['Souscrite', 'Non souscrite', 'À vérifier'], 'conditions'),
     C('voie', 'Voie envisagée', ['Amiable d’abord', _EXPERTISE, 'Action au fond', 'À décider'], 'litiges'),
     T('questions_expert', 'Questions à proposer à l’expert', 'litiges', multiligne=True, actif_si={'champ': 'voie', 'egal': _EXPERTISE})],
    [INDEX([['Devis et marchés', ['devis', 'marche']], ['Factures', ['facture']], ['Réception et réserves', ['reception', 'reserve']],
            ['Photos', ['photo', '.jpg', '.png']], ['Assurances', ['assurance', 'attestation']], ['Rapports et constats', ['rapport', 'constat', 'expertise']]],
           [['Procès-verbal de réception', ['reception']], ['Devis ou marché', ['devis', 'marche']], ['Attestation d’assurance', ['assurance']]]),
     MATRICE('tableau_desordres', 'Tableau désordre — preuve — intervenant — demande — suite', 'desordres',
             ['Désordre', 'Preuve', 'Intervenant', 'Demande', 'Suite'], preuve=1, requiert=['desordres'], requises=(0, 1, 2),
             verifier=['Qualification de chaque désordre (apparent ou caché, réservé ou non, gravité) : à vérifier par l’avocat']),
     CALC('chiffrage_reprises', 'Chiffrage des reprises', 'lignes_chiffrees', apres=('index',), champ='chiffrage', colonnes=['Désordre', 'Montant du devis de reprise'],
          numeriques=[1], libelle_champ='Chiffrage des reprises'),
     NOTE('strategie', 'Garanties, demandes de documents et stratégie amiable', [
         {'titre': 'Faits', 'champs': ['client_qualite', 'date_reception', 'reserves', 'dommages_ouvrage', 'voie']},
         {'titre': 'Intervenants', 'champs': ['intervenants']},
         {'titre': 'Démarches à préparer', 'points': ['Demandes de documents aux intervenants', 'Déclarations aux assureurs', 'Courriers et proposition amiable']},
         {'titre': 'Garanties et délais', 'verifier': ['Garantie applicable à chaque désordre (parfait achèvement, biennale, décennale ou responsabilité contractuelle)',
                                                      'Délais d’action à partir de la réception, sur les textes applicables (aucun délai appliqué d’office)',
                                                      'Forme et délais de la déclaration à l’assureur dommages-ouvrage']},
         {'titre': 'Tableaux', 'livrables': ['tableau_desordres', 'chiffrage_reprises']}, SOURCES],
         requiert=['client_qualite', 'voie'], apres=('index', 'tableau_desordres')),
     NOTE('expertise', 'Expertise : demande, questions et dires', [
         {'titre': 'Questions à l’expert', 'champs': ['questions_expert']},
         {'titre': 'Procédure', 'verifier': ['Conditions de la mesure d’instruction avant tout procès et juridiction compétente']}],
         apres=('strategie',), redaction=True, plan=['Faits et désordres', 'Motif légitime', 'Mission proposée', 'Dires'], actif_si={'champ': 'voie', 'egal': _EXPERTISE}),
     SUIVI(['strategie'])],
    [LIV_INDEX, LIV('tableau_desordres', 'Tableau des désordres'), LIV('chiffrage_reprises', 'Chiffrage des reprises', indispensable=False),
     LIV('strategie', 'Garanties et stratégie', 'note_synthese'), LIV('expertise', 'Trame de l’expertise', 'acte_word', False)],
    {'libelle': 'Relisez le tableau des désordres et choisissez la suite (amiable, expertise ou action).',
     'detail': 'Garanties et délais à vérifier pour chaque désordre ; suivre ensuite les reprises et les paiements.', 'suivi': 'Suivre les reprises, déclarations et paiements'},
    ['Code civil, articles 1792 et suivants (responsabilité des constructeurs, réception)', 'Code des assurances, articles L. 241-1 et L. 242-1 (assurances construction)',
     'Code de procédure civile, article 145 (mesure d’instruction avant tout procès)'],
    'Tableau « désordre — preuve — intervenant — demande — suite », chiffrage, stratégie amiable ou expertise.'))

# 3. Commercial — rupture d'une relation fournisseur / distributeur -------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'rupture_relation_commerciale', 'Commercial : rupture d’une relation fournisseur ou distributeur', 'contrats',
    'Documenter la relation et sa rupture, chiffrer le préjudice à hypothèses modifiables, comparer les options (poursuite, préavis négocié, transition, '
    'indemnisation, sortie) et préparer courrier, protocole ou contentieux.',
    'Conseil de la victime ou de l’auteur de la rupture (à préciser)',
    ['Lire contrats, commandes, chiffre d’affaires, conditions et notification', 'Chiffrer la perte de marge sur le préavis manquant', 'Comparer les options',
     'Préparer courrier et protocole'],
    [['rupture|rompre|resiliation|deferencement|deferencer', 'relation commerciale|relation etablie|fournisseur|distributeur|distribution|concessionnaire|franchise']],
    ['salarie', 'licenciement', 'informatique', 'saas', 'logiciel', 'bail'],
    [('contrats', 'Contrats et conditions'), ('commandes', 'Commandes et factures'), ('chiffre', 'Chiffre d’affaires par année'), ('notification', 'Notification de la rupture')],
    [C('client_position', 'Position du client', ['Victime de la rupture', 'Auteur de la rupture'], 'parties'),
     D('date_debut_relation', 'Début de la relation'), D('date_notification', 'Date de la notification de la rupture'),
     T('preavis_accorde_mois', 'Préavis accordé (mois)', 'conditions'),
     L('ca_annuels', 'Chiffre d’affaires réalisé avec le partenaire', 'année ; chiffre d’affaires', 'economie'),
     T('taux_marge', 'Taux de marge retenu (%)', 'economie', aide='Marge à justifier (attestation comptable) ; sa nature est à décider par l’avocat.'),
     T('preavis_retenu_mois', 'Préavis jugé raisonnable (mois)', 'conditions',
       aide='Apprécié par l’avocat (durée de la relation, dépendance, jurisprudence) ; AxiorHub ne le fixe pas.'),
     B('exclusivite', 'Exclusivité', 'obligations'), M('investissements', 'Investissements non amortis'),
     C('option', 'Option privilégiée', ['Poursuite négociée', 'Préavis négocié', 'Transition', 'Indemnisation amiable', 'Contentieux', 'À décider'], 'litiges')],
    [INDEX([['Contrats et conditions', ['contrat', 'conditions']], ['Commandes et factures', ['commande', 'facture']],
            ['Chiffre d’affaires', ['chiffre d affaires']], ['Notification', ['notification', 'resiliation', 'rupture']]],
           [['Notification de la rupture', ['notification', 'rupture', 'resiliation']], ['Contrat ou conditions', ['contrat', 'conditions']]]),
     NOTE('enjeux', 'Enjeux contractuels et conditions de la rupture', [
         {'titre': 'Faits', 'champs': ['client_position', 'date_debut_relation', 'date_notification', 'preavis_accorde_mois', 'exclusivite']},
         {'titre': 'Questions juridiques', 'verifier': ['Caractère établi de la relation et brutalité de la rupture', 'Stipulations contractuelles de préavis et de sortie',
                                                         'Juridiction spécialement désignée et compétence', 'Jurisprudence comparable : décisions à rechercher, différences à noter']},
         DOCUMENTS, SOURCES], requiert=['client_position']),
     CALC('chiffrage', 'Chiffrage aux hypothèses modifiables', 'rupture_commerciale', requiert=['ca_annuels']),
     NOTE('options', 'Note d’options', [
         {'titre': 'Option privilégiée', 'champs': ['option']},
         {'titre': 'Options à comparer', 'points': ['Poursuite négociée', 'Préavis négocié', 'Transition', 'Indemnisation amiable', 'Sortie ou contentieux']},
         {'titre': 'Chiffrage', 'livrables': ['chiffrage']}], requiert=['option'], apres=('enjeux', 'chiffrage')),
     NOTE('protocole', 'Courrier et protocole', [{'titre': 'Éléments repris', 'champs': ['client_position', 'option']}], apres=('options',), redaction=True,
          plan=['Rappel de la relation', 'Position', 'Proposition', 'Protocole : objet, concessions, exécution']),
     SUIVI(['options'])],
    [LIV_INDEX, LIV('enjeux', 'Enjeux et conditions de la rupture', 'note_synthese'), LIV('chiffrage', 'Chiffrage aux hypothèses modifiables'),
     LIV('options', 'Note d’options', 'note_synthese'), LIV('protocole', 'Trame du courrier et du protocole', 'acte_word', False)],
    {'libelle': 'Relisez le chiffrage et la note d’options, puis choisissez la stratégie avec le client.',
     'detail': 'Préavis raisonnable et marge : appréciations à justifier ; juridiction compétente à vérifier.', 'suivi': 'Suivre la négociation ou l’exécution'},
    ['Code de commerce, article L. 442-1, II (rupture brutale d’une relation commerciale établie)',
     'Code de commerce, partie réglementaire (juridictions spécialement désignées)'],
    'Stratégie documentée, chiffrage aux hypothèses modifiables, courrier ou protocole prêt à rédiger.'))

# 4. Famille — séparation, enfants, patrimoine -----------------------------------------------------------------------------------------------
_DCM = 'Divorce par consentement mutuel extrajudiciaire'
MODELES_METIER.append(_modele(
    'famille_separation', 'Famille : séparation, enfants, patrimoine', 'personnes',
    'Préparer le premier rendez-vous et les scénarios de séparation centrés sur le client et les enfants : situation, revenus, charges, biens, dettes, '
    'pièces manquantes, urgences ; voie amiable ou contentieuse.',
    'Avocat de l’un des parents ou époux',
    ['Lire les pièces réunies', 'Synthèse du premier rendez-vous', 'Tableau des revenus et charges', 'Scénarios et voies possibles'],
    [['separation|divorce|divorcer|se separer', 'enfant|enfants|residence|pension|patrimoine|rendez vous|epoux|epouse|concubin|pacs|biens']],
    ['commerciale', 'salarie', 'societe'],
    [('etat_civil', 'Livret de famille et actes d’état civil'), ('revenus', 'Justificatifs de revenus'), ('charges', 'Justificatifs de charges'),
     ('biens', 'Titres de propriété et relevés'), ('dettes', 'Prêts et dettes')],
    [C('situation', 'Situation du couple', ['Mariage', 'PACS', 'Concubinage'], 'parties'),
     T('enfants', 'Enfants (prénom et âge)', 'parties', multiligne=True),
     B('urgence', 'Urgence signalée (violences, départ, mise en danger)'),
     T('demandes_client', 'Demandes du client', 'obligations', multiligne=True),
     L('budget', 'Revenus et charges', 'parent ; revenus mensuels ; charges mensuelles', 'economie'),
     L('biens', 'Biens', 'bien ; valeur estimée ; propriétaire', 'economie'),
     L('dettes', 'Dettes', 'dette ; montant restant ; débiteur', 'economie'),
     C('voie', 'Voie envisagée', ['Accord amiable à construire', _DCM, 'Voie contentieuse', 'À décider après le rendez-vous'], 'litiges')],
    [INDEX([['État civil', ['livret', 'naissance', 'mariage', 'pacs']], ['Revenus', ['salaire', 'avis d imposition', 'revenu', 'bulletin']],
            ['Charges', ['loyer', 'charge', 'facture']], ['Biens', ['propriete', 'releve', 'acte']], ['Dettes', ['pret', 'credit', 'dette']]],
           [['Livret de famille ou actes d’état civil', ['livret', 'naissance', 'mariage']], ['Justificatifs de revenus', ['salaire', 'bulletin', 'imposition']]]),
     NOTE('synthese_rdv', 'Synthèse pour le premier rendez-vous', [
         {'titre': 'Situation', 'champs': ['situation', 'enfants', 'urgence']}, {'titre': 'Demandes', 'champs': ['demandes_client']},
         {'titre': 'Patrimoine', 'champs': ['biens', 'dettes']},
         {'titre': 'Urgence', 'si': {'champ': 'urgence', 'egal': True}, 'verifier': ['Mesures urgentes possibles et juridiction : à examiner en priorité']},
         DOCUMENTS], requiert=['situation', 'enfants']),
     CALC('budget_parents', 'Revenus et charges par parent', 'budget_famille', requiert=['budget']),
     NOTE('scenarios', 'Scénarios : résidence, contributions, logement, liquidation', [
         {'titre': 'Voie envisagée', 'champs': ['voie']},
         {'titre': 'Scénarios à comparer', 'points': ['Résidence des enfants et organisation', 'Contribution à l’entretien et à l’éducation', 'Logement',
                                                      'Liquidation des intérêts patrimoniaux']},
         {'titre': 'Divorce par consentement mutuel extrajudiciaire', 'si': {'champ': 'voie', 'egal': _DCM},
          'verifier': ['Un avocat par époux et dépôt de la convention chez un notaire', 'Cas où cette voie est exclue (enfant demandant à être entendu, époux protégé)']},
         {'titre': 'Contributions', 'verifier': ['Montant de la contribution : appréciation de l’avocat, table de référence indicative à vérifier']},
         {'titre': 'Tableau', 'livrables': ['budget_parents']}, SOURCES], requiert=['voie'], apres=('synthese_rdv', 'budget_parents')),
     NOTE('convention', 'Trame de la convention', [{'titre': 'Éléments repris', 'champs': ['situation', 'enfants', 'biens']}], apres=('scenarios',), redaction=True,
          plan=['Parties', 'Enfants', 'Contributions', 'Logement', 'Liquidation'], actif_si={'champ': 'voie', 'egal': _DCM}),
     SUIVI(['scenarios'])],
    [LIV_INDEX, LIV('synthese_rdv', 'Synthèse du premier rendez-vous', 'note_synthese'), LIV('budget_parents', 'Revenus et charges par parent'),
     LIV('scenarios', 'Scénarios', 'note_synthese'), LIV('convention', 'Trame de la convention', 'acte_word', False)],
    {'libelle': 'Relisez la synthèse et les scénarios avant le rendez-vous, puis listez les pièces manquantes.',
     'detail': 'Contribution et choix de la voie : appréciations de l’avocat ; urgences traitées en priorité.', 'suivi': 'Suivre formalités et obligations'},
    ['Code civil, articles 229 et suivants (divorce), dont l’article 229-1 (consentement mutuel par acte d’avocats)',
     'Code civil, articles 371-2 et 373-2-2 (contribution à l’entretien et à l’éducation des enfants)'],
    'Dossier centré sur le client et les enfants, propositions réalisables, pièces manquantes listées.'))

# 5. Pénal — défense correctionnelle --------------------------------------------------------------------------------------------------------
_APRES_DECISION = 'Après la décision'
MODELES_METIER.append(_modele(
    'penal_defense', 'Pénal : défense correctionnelle', 'contentieux',
    'Préparer un dossier d’audience où chaque point renvoie à une cote : index du dossier, éléments à charge et à décharge rattachés aux éléments '
    'constitutifs, entretien ciblé, difficultés procédurales soumises à l’avocat, puis analyse de la décision.',
    'Avocat du prévenu ou de la partie civile (à préciser)',
    ['Indexer le dossier (procès-verbaux, auditions, expertises, scellés, convocations)', 'Tableau à charge et à décharge', 'Préparer l’entretien et l’audience'],
    [['tribunal correctionnel|correctionnel|correctionnelle|prevenu|prevenue|comparution immediate|citation directe', 'defense|defendre|audience|dossier|plaidoirie']],
    ['prud hommes', 'urssaf'],
    [('pv', 'Procès-verbaux'), ('auditions', 'Auditions'), ('expertises', 'Expertises'), ('convocation', 'Convocation ou citation')],
    [L('infractions', 'Infractions reprochées (telles que visées à l’acte de poursuite)', 'infraction ; texte visé ; date des faits'),
     C('mode_saisine', 'Mode de saisine', ['Citation directe', 'Convocation par officier de police judiciaire', 'Comparution immédiate', 'Ordonnance de renvoi', 'Autre'], 'litiges'),
     D('date_audience', 'Date d’audience'),
     L('elements', 'Éléments à charge et à décharge', 'élément ; à charge ou à décharge ; élément constitutif visé ; cote', 'litiges'),
     T('declarations_client', 'Déclarations du client (entretien)', 'parties', multiligne=True, aide='Gardées séparées des pièces du dossier.'),
     T('difficultes', 'Difficultés procédurales relevées', 'litiges', multiligne=True, aide='Soumises à l’avocat avec leur fondement, jamais tranchées par AxiorHub.'),
     T('personnalite', 'Éléments de personnalité', 'parties', multiligne=True),
     C('phase', 'Étape', ['Avant l’audience', _APRES_DECISION], 'litiges'),
     T('decision', 'Dispositif de la décision (recopié)', 'litiges', multiligne=True, actif_si={'champ': 'phase', 'egal': _APRES_DECISION})],
    [INDEX([['Procès-verbal', ['proces verbal', 'pv ']], ['Audition', ['audition']], ['Expertise', ['expertise']], ['Scellés', ['scelle']],
            ['Convocation ou citation', ['convocation', 'citation']]],
           [['Acte de poursuite (convocation ou citation)', ['convocation', 'citation', 'ordonnance']]], prefixe='D'),
     MATRICE('charge_decharge', 'Éléments à charge et à décharge', 'elements', ['Élément', 'À charge ou à décharge', 'Élément constitutif', 'Cote'], preuve=3,
             requiert=['elements'], requises=(0, 1, 3)),
     NOTE('entretien', 'Entretien ciblé et dossier de personnalité', [
         {'titre': 'Poursuites', 'champs': ['infractions', 'mode_saisine', 'date_audience']},
         {'titre': 'Déclarations du client (séparées des pièces)', 'champs': ['declarations_client']},
         {'titre': 'Personnalité', 'champs': ['personnalite']},
         {'titre': 'Questions à poser', 'points': ['Points du dossier contestés par le client', 'Pièces de personnalité à réunir']}], requiert=['infractions']),
     NOTE('procedure', 'Difficultés procédurales soumises à l’avocat', [
         {'titre': 'Difficultés relevées', 'champs': ['difficultes']},
         {'titre': 'Fondements', 'verifier': ['Fondement et moment de chaque exception ou nullité : à vérifier dans le code de procédure pénale']}, SOURCES],
         apres=('index', 'charge_decharge'), competence='procedure'),
     NOTE('conclusions', 'Conclusions et plan de plaidoirie', [{'titre': 'Éléments repris', 'livrables': ['charge_decharge']}], apres=('procedure',),
          redaction=True, plan=['Faits', 'Éléments constitutifs', 'Procédure', 'Personnalité', 'Demandes']),
     NOTE('analyse_decision', 'Analyse de la décision et voies de recours', [
         {'titre': 'Décision', 'champs': ['decision']},
         {'titre': 'Voies de recours', 'verifier': ['Voie, délai et forme du recours : à vérifier sur la décision et le code de procédure pénale (aucun délai appliqué d’office)']}],
         requiert=['decision'], actif_si={'champ': 'phase', 'egal': _APRES_DECISION}, competence='procedure'),
     SUIVI(['entretien', 'procedure'])],
    [LIV('index', 'Index du dossier (cotes et pages)'), LIV('charge_decharge', 'Tableau à charge et à décharge'),
     LIV('entretien', 'Entretien et personnalité', 'note_synthese'), LIV('procedure', 'Difficultés procédurales', 'note_synthese'),
     LIV('conclusions', 'Trame des conclusions', 'acte_word', False), LIV('analyse_decision', 'Analyse de la décision', 'note_synthese')],
    {'libelle': 'Relisez l’index et le tableau à charge et à décharge, puis préparez l’entretien.',
     'detail': 'Les cotes d’AxiorHub suivent l’ordre des documents choisis : rapprochez-les de la cote officielle.', 'suivi': 'Préparer l’audience puis analyser la décision'},
    ['Code de procédure pénale, articles 381 et suivants (tribunal correctionnel)', 'Code de procédure pénale, articles 496 et suivants (appel des jugements correctionnels)'],
    'Dossier d’audience où chaque point renvoie à une cote, difficultés procédurales soumises à l’avocat.'))

# 6. Étrangers — séjour, refus, recours -----------------------------------------------------------------------------------------------------
_SANS_DECISION = 'Pas encore de décision (demande à déposer)'
_REFUS_SEUL = 'Refus de séjour sans mesure d’éloignement'
_AVEC_OQTF = ['Refus de séjour avec obligation de quitter le territoire', 'Obligation de quitter le territoire seule', 'Autre mesure d’éloignement']
_DECIDE = [_REFUS_SEUL] + _AVEC_OQTF
MODELES_METIER.append(_modele(
    'etrangers_sejour', 'Étrangers : séjour, refus, recours', 'personnes',
    'Établir la situation exacte, faire apparaître l’urgence sans délai générique, préparer le dossier administratif ou le recours (chronologie, moyens '
    'individualisés, bordereau) et suivre dépôt, audience et décision.',
    'Avocat de la personne étrangère',
    ['Lire les décisions, notifications et pièces', 'Distinguer refus de séjour et mesure d’éloignement', 'Préparer le dossier ou le recours'],
    [['titre de sejour|sejour|oqtf|obligation de quitter|eloignement|refus de sejour|etranger|etrangere', 'recours|refus|dossier|demande|renouvellement|prefecture']],
    ['marche public', 'urssaf'],
    [('decision', 'Décision et notification'), ('identite', 'Passeport et état civil'), ('sejour', 'Titres et récépissés antérieurs'),
     ('famille', 'Pièces familiales'), ('travail', 'Pièces professionnelles')],
    [T('nationalite', 'Nationalité', 'parties'),
     C('decision_type', 'Décision en cause', _DECIDE + [_SANS_DECISION], 'litiges'),
     D('date_notification', 'Date de notification', actif_si={'champ': 'decision_type', 'dans': _DECIDE}),
     T('mention_recours', 'Voies et délais de recours mentionnés sur la décision (recopiés)', 'litiges', multiligne=True,
       aide='Recopiez exactement la mention de la décision : AxiorHub ne calcule aucun délai.', actif_si={'champ': 'decision_type', 'dans': _DECIDE}),
     B('retention', 'Placement en rétention ou assignation à résidence'),
     T('fondement', 'Fondement de la demande de séjour', 'operation'),
     T('parcours', 'Parcours (entrée, séjours, titres antérieurs)', 'operation', multiligne=True),
     T('famille', 'Situation familiale', 'parties', multiligne=True), T('travail', 'Situation professionnelle', 'parties', multiligne=True),
     B('portail', 'Aide à la saisie sur le portail autorisée par le client'),
     C('delai_verifie', 'Délai de recours', ['Vérifié par l’avocat sur la décision et les textes', 'À vérifier'], 'litiges')],
    [INDEX([['Décision et notification', ['decision', 'arrete', 'notification', 'oqtf']], ['Identité', ['passeport', 'naissance', 'identite']],
            ['Séjour', ['titre de sejour', 'recepisse', 'visa']], ['Famille', ['mariage', 'enfant', 'famille']], ['Travail', ['contrat de travail', 'bulletin', 'salaire']]],
           [['Décision contestée et sa notification', ['decision', 'arrete', 'notification']], ['Passeport', ['passeport']]]),
     NOTE('situation', 'Situation exacte', [
         {'titre': 'Personne', 'champs': ['nationalite', 'fondement', 'parcours', 'famille', 'travail']}, DOCUMENTS], requiert=['nationalite', 'decision_type']),
     NOTE('urgence', 'Urgence, délai et compétence', [
         {'titre': 'Décision', 'champs': ['decision_type', 'date_notification', 'mention_recours', 'retention', 'delai_verifie']},
         {'titre': 'Refus de séjour sans éloignement', 'si': {'champ': 'decision_type', 'egal': _REFUS_SEUL},
          'verifier': ['Recours applicable au refus de séjour seul et son délai, selon la décision et les textes du cas']},
         {'titre': 'Mesure d’éloignement', 'si': {'champ': 'decision_type', 'dans': _AVEC_OQTF},
          'verifier': ['Délai et juridiction propres à la mesure d’éloignement et au mode de notification : à vérifier sur la décision et les textes du cas',
                       'Rétention ou assignation : délais particuliers à vérifier']},
         {'titre': 'Règle', 'points': ['Aucun délai générique : seuls la mention de la décision et le texte applicable au cas font foi.']}, SOURCES],
         requiert=['decision_type'], competence='procedure'),
     NOTE('dossier_admin', 'Dossier administratif à déposer', [
         {'titre': 'Demande', 'champs': ['fondement', 'portail']}, {'titre': 'Pièces', 'documents': True}],
         requiert=['fondement'], actif_si={'champ': 'decision_type', 'egal': _SANS_DECISION}),
     NOTE('recours', 'Requête : chronologie, moyens individualisés, bordereau', [
         {'titre': 'Urgence et compétence', 'champs': ['decision_type', 'mention_recours', 'delai_verifie']}, {'titre': 'Bordereau', 'documents': True}],
         requiert=['delai_verifie'], apres=('urgence',), redaction=True, plan=['Chronologie', 'Moyens individualisés', 'Conclusions', 'Bordereau des pièces'],
         actif_si={'champ': 'decision_type', 'dans': _DECIDE}),
     SUIVI(['urgence'])],
    [LIV_INDEX, LIV('situation', 'Situation exacte', 'note_synthese'), LIV('urgence', 'Urgence, délai et compétence', 'note_synthese'),
     LIV('dossier_admin', 'Dossier administratif', 'note_synthese', False), LIV('recours', 'Trame de la requête', 'acte_word', False)],
    {'libelle': 'Vérifiez le délai de recours sur la décision et les textes du cas, puis relisez la note d’urgence.',
     'detail': 'Lacunes listées dans l’index ; aucune saisie sur un portail sans votre accord et celui du client.', 'suivi': 'Suivre le dépôt, l’audience et la décision'},
    ['Code de l’entrée et du séjour des étrangers et du droit d’asile (séjour, éloignement, contentieux) dans sa version en vigueur',
     'Code de justice administrative (procédures et délais)'],
    'Dossier exploitable malgré l’urgence : situation, urgence sans délai générique, lacunes identifiées.'))

# 7. Marchés publics — candidature puis contestation ---------------------------------------------------------------------------------------
_REJET = 'Rejet reçu'
_ATTRIBUE = 'Marché attribué'
MODELES_METIER.append(_modele(
    'marches_publics', 'Marchés publics : candidature puis contestation', 'public',
    'Lire la consultation, tenir la matrice des exigences, contrôler la remise et son accusé ; en cas de rejet, distinguer les recours selon la signature '
    'du contrat ; en cas d’attribution, suivre l’exécution.',
    'Conseil de l’entreprise candidate',
    ['Lire règlement, cahiers, critères, pièces, variantes et calendrier', 'Matrice des exigences et justificatifs', 'Contrôle de la remise', 'Rejet ou attribution'],
    [['marche public|marches publics|appel d offres|commande publique|dce|consultation publique', 'candidature|offre|rejet|attribution|recours|refere precontractuel|evince|evincee']],
    [],
    [('rc', 'Règlement de la consultation'), ('cahiers', 'Cahiers des charges'), ('avis', 'Avis et modifications'), ('rejet', 'Lettre de rejet')],
    [T('acheteur', 'Acheteur', 'parties'), T('objet', 'Objet du marché'),
     D('date_limite', 'Date limite de remise (lue dans le règlement de la consultation)'),
     T('criteres', 'Critères et pondération (lus dans le règlement)', 'conditions', multiligne=True),
     L('exigences', 'Exigences de la consultation', 'exigence ; justificatif ; source (article du règlement ou du cahier) ; état', 'conditions'),
     C('variantes', 'Variantes', ['Autorisées', 'Interdites', 'Non précisé'], 'conditions'),
     T('questions_acheteur', 'Questions à poser à l’acheteur', 'conditions', multiligne=True),
     B('depot_accuse', 'Accusé de dépôt de l’offre conservé'),
     C('phase', 'Étape', ['Candidature et offre', _REJET, _ATTRIBUE], 'litiges'),
     T('motifs_rejet', 'Motifs du rejet communiqués', 'litiges', multiligne=True, actif_si={'champ': 'phase', 'egal': _REJET}),
     C('contrat_signe', 'Signature du contrat', ['Contrat non encore signé', 'Contrat signé', 'À vérifier'], 'litiges', actif_si={'champ': 'phase', 'egal': _REJET})],
    [INDEX([['Règlement de la consultation', ['reglement']], ['Cahiers', ['ccap', 'cctp', 'cahier']], ['Prix', ['bpu', 'dpgf', 'prix']],
            ['Avis et modifications', ['avis', 'modification', 'rectificatif']], ['Rejet', ['rejet']]],
           [['Règlement de la consultation', ['reglement']], ['Cahier des clauses techniques', ['cctp', 'technique']]]),
     MATRICE('matrice_exigences', 'Matrice des exigences', 'exigences', ['Exigence', 'Justificatif', 'Source', 'État'], requiert=['exigences'], requises=(0, 2),
             verifier=['Justificatifs : données réelles et à jour de l’entreprise, fournies par le client']),
     NOTE('lecture', 'Lecture de la consultation', [
         {'titre': 'Consultation', 'champs': ['acheteur', 'objet', 'date_limite', 'criteres', 'variantes']},
         {'titre': 'Questions à l’acheteur', 'champs': ['questions_acheteur']},
         {'titre': 'Calendrier', 'verifier': ['Date et heure limites : relire l’avis et le règlement, modifications comprises (rien n’est calculé)']}],
         requiert=['acheteur', 'objet']),
     SUIVI_TABLEAU('remise', 'Contrôle de la remise', 'Contrôle de la remise', [
         {'libelle': 'Règlement de la consultation', 'document': ['reglement']}, {'libelle': 'Critères lus', 'champ': 'criteres'},
         {'libelle': 'Date limite lue', 'champ': 'date_limite'}, {'libelle': 'Accusé de dépôt', 'champ': 'depot_accuse', 'preuve': True}], ['matrice_exigences']),
     NOTE('rejet', 'Rejet : informations à demander et recours à distinguer', [
         {'titre': 'Rejet', 'champs': ['motifs_rejet', 'contrat_signe']},
         {'titre': 'Recours', 'verifier': ['Avant signature : recours précontractuel ; après signature : recours contractuel ou contestation de validité — conditions et délais à vérifier',
                                           'Information des candidats évincés et délai avant signature : à vérifier dans le code de la commande publique']}, SOURCES],
         requiert=['contrat_signe'], actif_si={'champ': 'phase', 'egal': _REJET}, competence='procedure'),
     NOTE('execution', 'Suivi d’exécution', [{'titre': 'Marché', 'champs': ['acheteur', 'objet']},
                                              {'titre': 'Suivi', 'points': ['Ordres de service', 'Délais d’exécution', 'Pénalités', 'Paiements']}],
          actif_si={'champ': 'phase', 'egal': _ATTRIBUE}),
     SUIVI(['lecture', 'remise'])],
    [LIV_INDEX, LIV('matrice_exigences', 'Matrice des exigences'), LIV('lecture', 'Lecture de la consultation', 'note_synthese'),
     LIV('remise', 'Contrôle de la remise'), LIV('rejet', 'Rejet et recours', 'note_synthese'), LIV('execution', 'Suivi d’exécution', 'note_synthese')],
    {'libelle': 'Relisez la matrice des exigences et le contrôle de la remise avant le dépôt.',
     'detail': 'Calendrier relu sur l’avis et le règlement ; recours à distinguer selon la signature du contrat.', 'suivi': 'Suivre la remise, puis le rejet ou l’exécution'},
    ['Code de la commande publique', 'Code de la commande publique, articles R. 2181-1 et suivants (information des candidats évincés)',
     'Code de justice administrative, articles L. 551-1 et suivants (référés précontractuel et contractuel)'],
    'Candidature contrôlée, puis suivi d’exécution ou recours prêt à relire.'))

# 8. Administratif — responsabilité d'une collectivité --------------------------------------------------------------------------------------
_RECLAMEE = ['Oui, réponse reçue', 'Oui, sans réponse']
MODELES_METIER.append(_modele(
    'responsabilite_collectivite', 'Administratif : responsabilité d’une collectivité', 'public',
    'Réunir circonstances, preuves et dommages, identifier la personne publique et les fondements, préparer la demande de communication, la réclamation '
    'indemnitaire et la proposition amiable, puis la requête avec le tableau des préjudices.',
    'Avocat de la victime',
    ['Lire photos, attestations, échanges et justificatifs', 'Tableau des préjudices', 'Réclamation préalable', 'Requête après la réponse'],
    [['commune|collectivite|departement|region|personne publique|mairie|etablissement public', 'responsabilite|indemnisation|indemnitaire|dommage|dommages|accident|chute|prejudice']],
    ['marche public', 'marches publics', 'candidature', 'urssaf'],
    [('photos', 'Photos'), ('attestations', 'Attestations'), ('echanges', 'Échanges avec la collectivité'), ('justificatifs', 'Justificatifs des dommages')],
    [T('personne_publique', 'Personne publique mise en cause', 'parties'), D('date_faits', 'Date des faits'),
     T('circonstances', 'Circonstances', 'operation', multiligne=True),
     C('fondement', 'Fondement envisagé', ['Défaut d’entretien normal d’un ouvrage public', 'Faute', 'Responsabilité sans faute', 'À déterminer'], 'litiges'),
     L('dommages', 'Préjudices', 'poste ; montant ; justificatif', 'economie'),
     B('communication_demandee', 'Communication de documents demandée'),
     C('reclamation', 'Réclamation préalable', ['Non'] + _RECLAMEE, 'litiges'),
     D('date_reclamation', 'Date de réception de la réclamation', actif_si={'champ': 'reclamation', 'dans': _RECLAMEE}),
     T('faits_contestes', 'Faits contestés', 'litiges', multiligne=True),
     B('paiement_recu', 'Sommes reçues (justificatif)')],
    [INDEX([['Photos', ['photo', '.jpg', '.png']], ['Attestations', ['attestation', 'temoin']], ['Échanges', ['courrier', 'mail', 'lettre']],
            ['Justificatifs', ['facture', 'certificat', 'justificatif']]], [['Justificatifs des dommages', ['facture', 'certificat', 'justificatif']]]),
     NOTE('analyse', 'Personne publique, fondements et compétence', [
         {'titre': 'Faits', 'champs': ['personne_publique', 'date_faits', 'circonstances', 'fondement', 'faits_contestes']},
         {'titre': 'À vérifier', 'verifier': ['Personne publique responsable et juridiction compétente', 'Prescription des créances sur les personnes publiques',
                                              'Liaison du contentieux par une décision préalable et délai de recours']}, SOURCES],
         requiert=['personne_publique', 'fondement']),
     CALC('prejudices', 'Tableau des préjudices', 'lignes_chiffrees', requiert=['dommages'], champ='dommages', colonnes=['Poste', 'Montant', 'Justificatif'],
          numeriques=[1], libelle_champ='Préjudices'),
     NOTE('reclamation_amiable', 'Demande de communication, réclamation et proposition amiable', [
         {'titre': 'Démarches', 'champs': ['communication_demandee', 'reclamation', 'date_reclamation']},
         {'titre': 'Contenu', 'points': ['Demande de communication des documents administratifs', 'Réclamation indemnitaire chiffrée', 'Proposition amiable']},
         {'titre': 'Préjudices', 'livrables': ['prejudices']}], requiert=['reclamation'], apres=('analyse', 'prejudices')),
     NOTE('requete', 'Requête, mémoire et bordereau', [{'titre': 'Réclamation', 'champs': ['reclamation', 'date_reclamation']}, {'titre': 'Bordereau', 'documents': True}],
          apres=('reclamation_amiable',), redaction=True, plan=['Faits', 'Responsabilité', 'Préjudices', 'Conclusions', 'Bordereau'],
          actif_si={'champ': 'reclamation', 'dans': _RECLAMEE}),
     SUIVI_TABLEAU('paiement', 'Suivi : demande, réception, décisions et sommes', 'Suivi de la demande et des paiements', [
         {'libelle': 'Réclamation préalable', 'champ': 'reclamation'}, {'libelle': 'Date de réception de la réclamation', 'champ': 'date_reclamation'},
         {'libelle': 'Sommes reçues', 'champ': 'paiement_recu', 'preuve': True}], ['prejudices']),
     SUIVI(['reclamation_amiable', 'paiement'])],
    [LIV_INDEX, LIV('analyse', 'Fondements et compétence', 'note_synthese'), LIV('prejudices', 'Tableau des préjudices'),
     LIV('reclamation_amiable', 'Réclamation et proposition amiable', 'note_synthese'), LIV('requete', 'Trame de la requête', 'acte_word', False),
     LIV('paiement', 'Suivi des paiements')],
    {'libelle': 'Relisez le tableau des préjudices et la réclamation, puis adressez-la vous-même.',
     'detail': 'Liaison du contentieux et délais à vérifier ; aucune date calculée d’office.', 'suivi': 'Suivre la réponse, les décisions et les paiements'},
    ['Code de justice administrative, article R. 421-1 (décision préalable et recours)', 'Code des relations entre le public et l’administration, articles L. 311-1 et suivants',
     'Loi n° 68-1250 du 31 décembre 1968 (prescription des créances sur les personnes publiques)'],
    'Demande, réception, décisions et sommes obtenues réunies.'))

# 9. Marque — dépôt et défense -------------------------------------------------------------------------------------------------------------
_DEFENSE = ['Objection ou opposition', 'Atteinte ou contrefaçon']
MODELES_METIER.append(_modele(
    'marque_depot_defense', 'Marque : dépôt et défense', 'propriete_intellectuelle',
    'Tenir la fiche de la marque reliée aux recherches, au dépôt et à la défense : signe, titulaire, produits et services, territoires, antériorités '
    '(la conclusion de disponibilité appartient à l’avocat), objection, opposition, atteinte et portefeuille.',
    'Conseil du titulaire ou du déposant',
    ['Lire recherches et pièces', 'Libellés des produits et services', 'Antériorités relevées', 'Défense et portefeuille'],
    [['marque|marques', 'depot|deposer|opposition|contrefacon|anteriorite|anteriorites|renouvellement|inpi|euipo|enregistrement']],
    ['fonds de commerce'],
    [('recherches', 'Rapports de recherche'), ('signe', 'Représentation du signe'), ('usage', 'Preuves d’usage'), ('notifications', 'Notifications de l’office')],
    [T('signe', 'Signe', 'operation'), C('type_signe', 'Type de signe', ['Verbal', 'Figuratif', 'Semi-figuratif', 'Autre'], 'operation'),
     T('titulaire', 'Titulaire', 'parties'), T('activites', 'Activités', 'operation', multiligne=True),
     L('classes', 'Produits et services', 'classe ; libellé des produits et services'),
     C('territoires', 'Territoires', ['France', 'Union européenne', 'International', 'Plusieurs'], 'operation'),
     L('anteriorites', 'Antériorités relevées', 'marque antérieure ; titulaire ; classes ; observation', 'litiges'),
     C('disponibilite', 'Conclusion de disponibilité', ['Non conclue (à apprécier par l’avocat)', 'Disponible selon l’avocat', 'Risque selon l’avocat'], 'litiges'),
     C('phase', 'Étape', ['Dépôt'] + _DEFENSE + ['Gestion du portefeuille'], 'litiges'),
     T('notification', 'Notification reçue (objet et délai mentionné, recopiés)', 'litiges', multiligne=True, actif_si={'champ': 'phase', 'dans': _DEFENSE})],
    [INDEX([['Recherche', ['recherche', 'anteriorite']], ['Signe', ['logo', 'signe', '.png', '.jpg']], ['Usage', ['facture', 'catalogue', 'usage']],
            ['Notification', ['notification', 'objection', 'opposition']]], [['Rapport de recherche d’antériorités', ['recherche', 'anteriorite']]]),
     MATRICE('libelles', 'Libellés des produits et services', 'classes', ['Classe', 'Libellé'], requiert=['classes'], requises=(0, 1)),
     MATRICE('anteriorites_tableau', 'Antériorités relevées', 'anteriorites', ['Marque antérieure', 'Titulaire', 'Classes', 'Observation'],
             verifier=['La conclusion de disponibilité appartient à l’avocat']),
     NOTE('fiche_marque', 'Fiche de la marque', [
         {'titre': 'Marque', 'champs': ['signe', 'type_signe', 'titulaire', 'territoires', 'activites']},
         {'titre': 'Disponibilité', 'champs': ['disponibilite'], 'points': ['La conclusion de disponibilité appartient à l’avocat.']},
         {'titre': 'Dossier de dépôt', 'livrables': ['libelles', 'anteriorites_tableau']}, SOURCES], requiert=['signe', 'titulaire'], apres=('libelles',)),
     NOTE('defense', 'Objection, opposition ou atteinte', [
         {'titre': 'Notification', 'champs': ['notification']},
         {'titre': 'Délais', 'verifier': ['Délais d’opposition, de réponse ou d’action : lus sur la notification et vérifiés dans les textes', 'Coexistence possible : à examiner']}],
         actif_si={'champ': 'phase', 'dans': _DEFENSE}, competence='procedure'),
     NOTE('portefeuille', 'Portefeuille : licences, preuves d’usage, renouvellements', [
         {'titre': 'Suivi', 'points': ['Licences', 'Preuves d’usage', 'Renouvellements']},
         {'titre': 'Dates', 'verifier': ['Dates de renouvellement : lues sur le registre de l’office']}], actif_si={'champ': 'phase', 'egal': 'Gestion du portefeuille'}),
     SUIVI(['fiche_marque'])],
    [LIV_INDEX, LIV('libelles', 'Libellés des produits et services'), LIV('anteriorites_tableau', 'Antériorités relevées'),
     LIV('fiche_marque', 'Fiche de la marque', 'note_synthese'), LIV('defense', 'Défense de la marque', 'note_synthese'),
     LIV('portefeuille', 'Portefeuille', 'note_synthese')],
    {'libelle': 'Relisez les libellés et les antériorités, puis concluez sur la disponibilité.',
     'detail': 'Délais d’opposition et de renouvellement lus sur les notifications et le registre.', 'suivi': 'Suivre le dépôt, la défense et les renouvellements'},
    ['Code de la propriété intellectuelle, articles L. 711-1 et suivants (marques)', 'Code de la propriété intellectuelle, article L. 712-4 (opposition)',
     'Règlement (UE) 2017/1001 sur la marque de l’Union européenne'],
    'Fiche de marque reliée aux recherches, au dépôt et à la défense.'))

# 10. Propriété intellectuelle — droits sur un logiciel ou une création -------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'droits_logiciel_creation', 'Propriété intellectuelle : droits sur un logiciel ou une création', 'propriete_intellectuelle',
    'Établir pour chaque création qui en est l’auteur, sur quel fondement les droits sont détenus, avec quelles limites et quelle régularisation : '
    'fondateurs, salariés, prestataires, tiers et bibliothèques.',
    'Conseil de la société ou du créateur',
    ['Lire contrats, cessions et licences', 'Tableau création, auteur, fondement, limites, régularisation', 'Régularisations et restrictions'],
    [['logiciel|code source|oeuvre|application mobile|site internet', 'droits|titularite|cession de droits|licence|auteur|contributeurs|contributions']],
    ['marque', 'negocier', 'negociation'],
    [('contrats', 'Contrats de travail et de prestation'), ('cessions', 'Cessions de droits'), ('licences', 'Licences'), ('preuves', 'Preuves de création')],
    [T('creation', 'Création concernée'),
     L('contributions', 'Contributions', 'création ou module ; auteur ; statut (fondateur, salarié, prestataire, tiers) ; fondement ; limites ; régularisation', 'parties'),
     L('bibliotheques', 'Bibliothèques et composants de tiers', 'composant ; licence ; obligations'),
     B('litige', 'Litige en cours ou envisagé', 'litiges')],
    [INDEX([['Contrats', ['contrat']], ['Cessions', ['cession']], ['Licences', ['licence', 'license']], ['Preuves de création', ['depot', 'horodatage', 'commit']]],
           [['Contrats des contributeurs', ['contrat']]]),
     MATRICE('titularite', 'Tableau création — auteur — fondement — limites — régularisation', 'contributions',
             ['Création', 'Auteur', 'Statut', 'Fondement', 'Limites', 'Régularisation'], requiert=['contributions'], requises=(0, 1, 2, 3)),
     MATRICE('bibliotheques_tableau', 'Bibliothèques et composants de tiers', 'bibliotheques', ['Composant', 'Licence', 'Obligations'],
             verifier=['Obligations de chaque licence de composant : à vérifier sur son texte']),
     NOTE('regularisations', 'Régularisations et restrictions', [
         {'titre': 'Création', 'champs': ['creation']},
         {'titre': 'À vérifier', 'verifier': ['Salariés : dévolution des droits sur le logiciel selon les conditions légales',
                                              'Prestataires et fondateurs : cession écrite et mentions requises', 'Licences de tiers : compatibilité et obligations']},
         {'titre': 'Tableaux', 'livrables': ['titularite', 'bibliotheques_tableau']}, SOURCES], requiert=['creation'], apres=('titularite',)),
     NOTE('litige_note', 'Litige : preuves de création, titularité, usage', [{'titre': 'Preuves', 'documents': True}],
          actif_si={'champ': 'litige', 'egal': True}, competence='procedure'),
     SUIVI(['regularisations'])],
    [LIV_INDEX, LIV('titularite', 'Tableau des droits'), LIV('bibliotheques_tableau', 'Composants de tiers'),
     LIV('regularisations', 'Régularisations', 'note_synthese'), LIV('litige_note', 'Litige', 'note_synthese')],
    {'libelle': 'Relisez le tableau des droits et validez la liste des régularisations.',
     'detail': 'Chaque fondement est à vérifier sur le contrat ou la cession correspondante.', 'suivi': 'Suivre la signature des régularisations'},
    ['Code de la propriété intellectuelle, article L. 113-9 (logiciels créés par des salariés)',
     'Code de la propriété intellectuelle, article L. 131-3 (mentions des cessions de droits)'],
    'Tableau « création — auteur — fondement — limites — régularisation ».'))

# 11. Contrats — négocier un contrat informatique ------------------------------------------------------------------------------------------
_APRES_SIGNATURE = 'Après signature'
MODELES_METIER.append(_modele(
    'contrat_informatique', 'Contrats : négocier un contrat informatique', 'contrats',
    'Comparer le contrat aux positions du cabinet (souhaitée, acceptable, à décider), dresser le tableau des risques, contrôler la cohérence et préparer '
    'le courriel de négociation ; après signature, suivre obligations, livrables, révisions et préavis.',
    'Conseil du client (acheteur ou prestataire)',
    ['Lire le contrat et ses annexes', 'Tableau des positions', 'Tableau des risques', 'Cohérence : définitions, annexes, responsabilité, sortie'],
    [['contrat|contrats', 'informatique|saas|integration|infogerance|logiciel|editeur|hebergement|cloud', 'negocier|negociation|revue|relecture|positions|risques|relire']],
    ['droits du logiciel', 'titularite'],
    [('contrat', 'Contrat et conditions'), ('annexes', 'Annexes (niveaux de service, plan d’assurance qualité)'), ('donnees', 'Accord sur les données')],
    [T('operation', 'Opération'), T('prestations', 'Prestations', 'obligations', multiligne=True), T('prix', 'Prix et modalités', 'economie'),
     B('donnees_personnelles', 'Données personnelles traitées par le prestataire', 'donnees'),
     L('positions', 'Positions sur les clauses', 'clause ; position souhaitée ; position acceptable ; à décider', 'redaction'),
     L('risques', 'Risques', 'risque ; gravité ; clause concernée ; mesure', 'responsabilite'),
     C('phase', 'Étape', ['Négociation', _APRES_SIGNATURE, 'Inexécution'], 'litiges'),
     L('obligations', 'Obligations à suivre', 'obligation ; échéance ; préavis', 'duree', actif_si={'champ': 'phase', 'egal': _APRES_SIGNATURE})],
    [INDEX([['Contrat', ['contrat', 'conditions']], ['Annexes', ['annexe', 'sla', 'niveau de service']], ['Données', ['donnees', 'dpa', 'sous traitance']]],
           [['Contrat', ['contrat']]]),
     MATRICE('positions_tableau', 'Positions du cabinet sur les clauses', 'positions', ['Clause', 'Position souhaitée', 'Position acceptable', 'À décider'],
             requiert=['positions'], requises=(0, 1)),
     MATRICE('risques_tableau', 'Tableau des risques', 'risques', ['Risque', 'Gravité', 'Clause', 'Mesure']),
     NOTE('coherence', 'Cohérence : définitions, annexes, responsabilité, sortie', [
         {'titre': 'Opération', 'champs': ['operation', 'prestations', 'prix', 'donnees_personnelles']},
         {'titre': 'Contrôles', 'points': ['Définitions employées partout de la même façon', 'Annexes citées et jointes', 'Responsabilité et plafonds', 'Réversibilité et sortie']},
         {'titre': 'Données personnelles', 'si': {'champ': 'donnees_personnelles', 'egal': True}, 'verifier': ['Accord de sous-traitance de données et ses mentions']},
         SOURCES], requiert=['operation'], apres=('positions_tableau',)),
     NOTE('courriel_negociation', 'Courriel de négociation', [{'titre': 'Points', 'livrables': ['positions_tableau']}], apres=('coherence',), redaction=True,
          plan=['Points acceptés', 'Points à modifier', 'Points à discuter']),
     MATRICE('suivi_obligations', 'Obligations, livrables, révisions et préavis', 'obligations', ['Obligation', 'Échéance', 'Préavis'],
             actif_si={'champ': 'phase', 'egal': _APRES_SIGNATURE}),
     SUIVI(['coherence'])],
    [LIV_INDEX, LIV('positions_tableau', 'Positions sur les clauses'), LIV('risques_tableau', 'Tableau des risques'),
     LIV('coherence', 'Cohérence du contrat', 'note_synthese'), LIV('courriel_negociation', 'Trame du courriel de négociation', 'acte_word', False),
     LIV('suivi_obligations', 'Suivi des obligations', indispensable=False)],
    {'libelle': 'Relisez les positions et les risques, puis arrêtez les points à négocier.',
     'detail': 'Après signature, le contrat devient un outil de suivi (obligations, préavis).', 'suivi': 'Suivre la négociation puis l’exécution'},
    ['Code civil, articles 1112 à 1112-2 (négociations et information)', 'Code civil, articles 1170 et 1171 (clauses privant l’obligation essentielle, déséquilibre)',
     'Règlement (UE) 2016/679, article 28 (sous-traitant)'],
    'Positions, risques et cohérence contrôlés ; le contrat signé devient un outil de suivi.'))

# 12. Consommation — vente en ligne --------------------------------------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'vente_en_ligne', 'Consommation : vente en ligne', 'conformite',
    'Auditer le parcours de vente réel (informations, conditions générales, confirmation, garanties, rétractation, médiation), lister les changements, '
    'traiter les réclamations et vérifier les pages modifiées et les remboursements.',
    'Conseil du vendeur en ligne',
    ['Lire conditions, pages et réclamations', 'Audit du parcours de vente', 'Liste des changements', 'Vérification des pages modifiées'],
    [['vente en ligne|site marchand|e commerce|ecommerce|boutique en ligne|site de vente', 'audit|audite|auditer|cgv|conformite|reclamation|reclamations|retractation|litige']],
    [],
    [('cgv', 'Conditions générales de vente'), ('pages', 'Captures des pages du parcours'), ('reclamations', 'Réclamations reçues')],
    [T('produits', 'Produits ou services vendus', 'operation', multiligne=True),
     C('clientele', 'Clientèle', ['Consommateurs', 'Professionnels', 'Les deux'], 'parties'), T('pays', 'Pays de vente', 'operation'),
     T('paiement', 'Modes de paiement', 'economie'), T('livraison', 'Livraison', 'obligations'), B('abonnement', 'Vente par abonnement', 'obligations'),
     T('mediateur', 'Médiateur de la consommation désigné', 'litiges'),
     L('reclamations', 'Réclamations', 'réclamation ; date ; motif ; suite', 'litiges'),
     L('changements', 'Changements à apporter', 'page ou document ; changement ; fondement à vérifier ; fait', 'redaction'),
     L('pages_modifiees', 'Pages modifiées et remboursements à vérifier', 'page ou remboursement ; modification ; date', 'redaction')],
    [INDEX([['Conditions générales', ['cgv', 'conditions generales']], ['Pages du site', ['capture', 'page', '.png']], ['Réclamations', ['reclamation', 'plainte']]],
           [['Conditions générales de vente', ['cgv', 'conditions generales']]]),
     NOTE('audit', 'Audit du parcours de vente', [
         {'titre': 'Vente réelle', 'champs': ['produits', 'clientele', 'pays', 'paiement', 'livraison', 'abonnement', 'mediateur']},
         {'titre': 'Points du parcours', 'verifier': ['Informations précontractuelles affichées avant la commande', 'Conditions générales accessibles et acceptées',
                                                      'Confirmation de la commande sur un support durable', 'Garanties légales présentées',
                                                      'Droit de rétractation, ses exceptions et le formulaire', 'Médiateur de la consommation indiqué']},
         {'titre': 'Abonnement', 'si': {'champ': 'abonnement', 'egal': True}, 'verifier': ['Information, reconduction et résiliation de l’abonnement']},
         SOURCES], requiert=['clientele']),
     MATRICE('changements_tableau', 'Liste des changements', 'changements', ['Page ou document', 'Changement', 'Fondement à vérifier', 'Fait'], apres=('audit',)),
     MATRICE('reclamations_tableau', 'Réclamations', 'reclamations', ['Réclamation', 'Date', 'Motif', 'Suite']),
     MATRICE('verification', 'Vérification des pages modifiées et des remboursements', 'pages_modifiees', ['Page ou remboursement', 'Modification', 'Date'],
             apres=('changements_tableau',)),
     SUIVI(['audit', 'changements_tableau'])],
    [LIV_INDEX, LIV('audit', 'Audit du parcours de vente', 'note_synthese'), LIV('changements_tableau', 'Liste des changements'),
     LIV('reclamations_tableau', 'Réclamations', indispensable=False), LIV('verification', 'Vérification des pages modifiées', indispensable=False)],
    {'libelle': 'Relisez l’audit et la liste des changements, puis faites valider les pages modifiées.',
     'detail': 'Chaque point est à vérifier sur le site réel et sur les textes.', 'suivi': 'Vérifier les pages modifiées et les remboursements'},
    ['Code de la consommation, articles L. 111-1 et suivants (information précontractuelle)', 'Code de la consommation, articles L. 221-1 et suivants (contrats à distance)',
     'Code de la consommation, articles L. 217-3 et suivants (garantie légale de conformité)', 'Code de la consommation, articles L. 612-1 et suivants (médiation)'],
    'Cohérence entre documents, site et réclamations, changements suivis jusqu’à leur vérification.'))

# 13. Conformité RGPD puis incident --------------------------------------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'rgpd_conformite_incident', 'Conformité RGPD puis incident', 'conformite',
    'Établir le registre des traitements, apprécier la nécessité d’une analyse d’impact (méthode de la CNIL), suivre un plan d’action par des preuves '
    'et, en cas d’incident ou de contrôle, documenter faits, chronologie et réponses.',
    'Conseil du responsable de traitement',
    ['Lire activités, outils, prestataires et sécurité', 'Registre des traitements', 'Analyse d’impact : nécessité', 'Plan d’action suivi par des preuves'],
    [['rgpd|donnees personnelles|cnil|protection des donnees', 'registre|conformite|aipd|incident|violation|fuite|controle|audit']],
    [],
    [('politiques', 'Politiques et mentions d’information'), ('contrats', 'Contrats des prestataires'), ('securite', 'Mesures de sécurité'), ('incident', 'Éléments de l’incident')],
    [T('activites', 'Activités de l’organisme', 'operation', multiligne=True),
     L('traitements', 'Traitements', 'traitement ; finalité ; base légale ; données ; durée de conservation ; destinataires', 'donnees'),
     L('prestataires', 'Prestataires', 'prestataire ; rôle ; contrat', 'donnees'),
     B('transferts', 'Transferts hors de l’Union européenne', 'donnees'),
     T('criteres_aipd', 'Critères de risque relevés (méthode de la CNIL)', 'donnees', multiligne=True),
     L('plan', 'Plan d’action', 'action ; responsable ; échéance ; preuve (nom de la pièce)', 'obligations'),
     B('incident', 'Incident ou contrôle en cours', 'litiges'),
     T('incident_faits', 'Faits et chronologie de l’incident', 'litiges', multiligne=True, actif_si={'champ': 'incident', 'egal': True}),
     C('notification', 'Notification de l’incident', ['Décidée par l’avocat et le responsable', 'Écartée par l’avocat et le responsable', 'À décider'], 'litiges',
       actif_si={'champ': 'incident', 'egal': True})],
    [INDEX([['Politiques', ['politique', 'mention', 'information']], ['Contrats', ['contrat', 'dpa', 'sous traitance']], ['Sécurité', ['securite', 'pssi', 'sauvegarde']],
            ['Incident', ['incident', 'violation', 'journal']]], [['Mentions d’information', ['mention', 'politique']], ['Contrats des prestataires', ['contrat', 'dpa']]]),
     MATRICE('registre', 'Registre des traitements', 'traitements', ['Traitement', 'Finalité', 'Base légale', 'Données', 'Durée de conservation', 'Destinataires'],
             requiert=['traitements'], requises=(0, 1, 2)),
     MATRICE('prestataires_tableau', 'Prestataires et contrats', 'prestataires', ['Prestataire', 'Rôle', 'Contrat'], preuve=2),
     NOTE('aipd', 'Analyse d’impact : nécessité et méthode', [
         {'titre': 'Activités et critères relevés', 'champs': ['activites', 'criteres_aipd', 'transferts']},
         {'titre': 'Décision', 'verifier': ['Nécessité d’une analyse d’impact : décision du responsable, critères à vérifier (méthode PIA de la CNIL)',
                                            'Transferts : encadrement à vérifier']}, SOURCES], requiert=['transferts'], apres=('registre',)),
     MATRICE('plan_action', 'Plan d’action (responsable, échéance, preuve)', 'plan', ['Action', 'Responsable', 'Échéance', 'Preuve'], preuve=3,
             requiert=['plan'], requises=(0, 1)),
     NOTE('incident_note', 'Incident ou contrôle : faits, chronologie, réponses', [
         {'titre': 'Faits', 'champs': ['incident_faits', 'notification']},
         {'titre': 'Décision', 'points': ['La notification est décidée par l’avocat et le responsable de traitement, jamais par AxiorHub.'],
          'verifier': ['Délai et contenu de la notification à l’autorité et de l’information des personnes']}],
         requiert=['incident_faits'], actif_si={'champ': 'incident', 'egal': True}, competence='procedure'),
     SUIVI(['aipd', 'plan_action'])],
    [LIV_INDEX, LIV('registre', 'Registre des traitements'), LIV('prestataires_tableau', 'Prestataires et contrats', indispensable=False),
     LIV('aipd', 'Analyse d’impact', 'note_synthese'), LIV('plan_action', 'Plan d’action'), LIV('incident_note', 'Incident ou contrôle', 'note_synthese')],
    {'libelle': 'Relisez le registre et le plan d’action, puis faites décider la nécessité d’une analyse d’impact.',
     'detail': 'Chaque action du plan attend sa preuve ; la notification d’un incident reste une décision de l’avocat et du responsable.',
     'suivi': 'Suivre le plan d’action par ses preuves'},
    ['Règlement (UE) 2016/679, articles 28, 30, 33, 34 et 35', 'Loi n° 78-17 du 6 janvier 1978 modifiée', 'CNIL, méthode d’analyse d’impact (PIA)'],
    'Plan d’action suivi par des preuves ; incident documenté, notification décidée par l’avocat et le responsable.'))

# 14. Affaires — acquisition d'un fonds de commerce (remplace le modèle d'exemple du moteur, même identifiant) -----------------------------
MODELES_METIER.append(_modele(
    'acquisition_fonds', 'Affaires : acquisition d’un fonds de commerce', 'societes',
    'Réunir l’espace documentaire, auditer les risques et les obstacles, préparer lettre d’intention, promesse ou acte et piloter la réalisation : prêt, '
    'manquant, à décider, réalisé avec preuve ; puis suivre oppositions, remises et garanties.',
    'Conseil de l’acquéreur',
    ['Lire bail, activité, comptes, salariés, contrats et autorisations', 'Audit des risques et des manques', 'Ventilation du prix', 'Pilotage de la réalisation'],
    [['acquisition|acquerir|rachat|achat|reprise|cession|vente', 'fonds de commerce'], ['mission guidee', 'cession']],
    ['bail rural', 'fermage'],
    [('bail', 'Bail commercial'), ('comptes', 'Comptes et attestations'), ('salaries', 'Registre du personnel et contrats'), ('contrats', 'Contrats en cours'),
     ('autorisations', 'Autorisations et licences')],
    [T('vendeur', 'Cédant', 'parties'), M('prix', 'Prix global envisagé (HT)'),
     L('ventilation', 'Ventilation du prix', 'élément (incorporels, matériel, marchandises) ; prix', 'economie'),
     T('conditions_suspensives', 'Conditions suspensives', 'conditions', multiligne=True),
     C('bail_cessible', 'Cession du bail', ['Autorisée par le bail', 'Agrément du bailleur requis', 'À vérifier dans le bail'], 'conditions'),
     B('salaries', 'Salariés attachés au fonds', 'operation'),
     C('information_salaries', 'Information préalable des salariés', ['Faite', 'À faire', 'À vérifier'], 'conditions', actif_si={'champ': 'salaries', 'egal': True}),
     T('autorisations', 'Autorisations et licences nécessaires', 'conditions', multiligne=True),
     C('acte_choisi', 'Acte à préparer', ['Lettre d’intention', 'Promesse ou compromis', 'Acte de cession'], 'redaction'),
     B('signatures', 'Acte signé (justificatif)'), B('sequestre', 'Prix versé au séquestre (justificatif)'), B('formalites', 'Formalités et publicité accomplies (justificatifs)'),
     B('oppositions_purgees', 'Oppositions purgées (justificatif)')],
    [INDEX([['Bail', ['bail']], ['Comptes', ['bilan', 'comptes', 'attestation']], ['Salariés', ['registre du personnel', 'contrat de travail', 'salarie']],
            ['Contrats', ['contrat']], ['Autorisations', ['autorisation', 'licence']]],
           [['Bail commercial', ['bail']], ['Comptes des derniers exercices', ['bilan', 'comptes']]]),
     NOTE('audit', 'Audit : risques, manques, conditions, obstacles', [
         {'titre': 'Opération', 'champs': ['vendeur', 'prix', 'conditions_suspensives', 'bail_cessible', 'salaries', 'information_salaries', 'autorisations']},
         {'titre': 'À vérifier', 'verifier': ['Mentions et annexes de l’acte de cession', 'Publicité de la cession et délai d’opposition des créanciers (aucun délai appliqué d’office)',
                                              'Sort des contrats de travail et information préalable des salariés', 'Solidarité fiscale de l’acquéreur']},
         DOCUMENTS, SOURCES], requiert=['vendeur', 'bail_cessible']),
     CALC('ventilation_prix', 'Ventilation du prix', 'lignes_chiffrees', apres=('index',), champ='ventilation', colonnes=['Élément', 'Prix'], numeriques=[1],
          libelle_champ='Ventilation du prix', controle={'champ': 'prix', 'colonne': 1, 'libelle': 'Prix global envisagé'}),
     NOTE('actes', 'Lettre d’intention, promesse ou acte', [{'titre': 'Acte', 'champs': ['acte_choisi', 'conditions_suspensives']}], apres=('audit',), redaction=True,
          plan=['Parties', 'Désignation du fonds', 'Prix et ventilation', 'Conditions', 'Garanties', 'Annexes']),
     SUIVI_TABLEAU('pilotage', 'Pilotage « prêt / manquant / à décider / réalisé avec preuve »', 'Acquisition du fonds — pilotage', [
         {'libelle': 'Bail commercial', 'document': ['bail']}, {'libelle': 'Comptes des derniers exercices', 'document': ['bilan', 'comptes']},
         {'libelle': 'Prix', 'champ': 'prix'}, {'libelle': 'Conditions suspensives', 'champ': 'conditions_suspensives'},
         {'libelle': 'Cession du bail', 'champ': 'bail_cessible'}, {'libelle': 'Signatures', 'champ': 'signatures', 'preuve': True},
         {'libelle': 'Séquestre du prix', 'champ': 'sequestre', 'preuve': True}, {'libelle': 'Formalités et publicité', 'champ': 'formalites', 'preuve': True},
         {'libelle': 'Oppositions purgées', 'champ': 'oppositions_purgees', 'preuve': True}], ['audit']),
     NOTE('apres_cession', 'Après la cession : oppositions, remises, garanties', [
         {'titre': 'Suivi', 'points': ['Oppositions des créanciers', 'Remise du prix au cédant', 'Mise en jeu des garanties']},
         {'titre': 'Délais', 'verifier': ['Délais d’opposition et de séquestre : à vérifier dans les textes applicables']}], apres=('pilotage',)),
     SUIVI(['audit', 'pilotage'])],
    [LIV_INDEX, LIV('audit', 'Audit de l’acquisition', 'note_synthese'), LIV('ventilation_prix', 'Ventilation du prix', indispensable=False),
     LIV('actes', 'Trame de l’acte', 'acte_word', False), LIV('pilotage', 'Tableau de pilotage de l’acquisition'),
     LIV('apres_cession', 'Après la cession', 'note_synthese', False)],
    {'libelle': 'Relisez l’audit et le tableau de pilotage, puis préparez l’acte dans Cessions.',
     'detail': 'Publicité, oppositions et formalités propres à la cession : à relire sur les sources officielles.', 'suivi': 'Point d’étape sur les conditions et les documents manquants'},
    ['Code de commerce, articles L. 141-1 et suivants (vente du fonds de commerce)', 'Code de commerce, articles L. 141-23 et suivants (information préalable des salariés)',
     'Code de commerce, article L. 145-16 (cession du bail avec le fonds)', 'Code du travail, article L. 1224-1 (transfert des contrats de travail)',
     'Code général des impôts, article 719 (droits d’enregistrement)'],
    'Tableau « prêt / manquant / à décider / réalisé avec preuve », audit, ventilation du prix, actes à préparer.'))

# 15. Fiscal — réponse à une proposition de rectification ----------------------------------------------------------------------------------
_RECOUVREMENT = ['Mise en recouvrement', 'Réclamation ou contentieux']
MODELES_METIER.append(_modele(
    'fiscal_rectification', 'Fiscal : réponse à une proposition de rectification', 'fiscal_social',
    'Situer la phase et la procédure, analyser chaque chef (montant, raisonnement, faits, pièces, textes et doctrine dans la bonne version), reproduire '
    'les calculs par le code, préparer les observations puis la réclamation, le sursis de paiement et le recours.',
    'Conseil du contribuable',
    ['Lire la proposition et les pièces', 'Analyse par chef', 'Calculs reproductibles', 'Observations, réclamation et sursis distingués'],
    [['proposition de rectification|rectification fiscale|redressement fiscal|controle fiscal|verification de comptabilite',
      'reponse|repondre|observations|contester|contestation|reclamation|analyse|prepare']],
    ['urssaf', 'cotisations'],
    [('proposition', 'Proposition de rectification'), ('avis', 'Avis de vérification'), ('pieces', 'Pièces comptables'), ('echanges', 'Échanges avec le service')],
    [C('phase', 'Phase', ['Contrôle en cours', 'Proposition de rectification reçue'] + _RECOUVREMENT, 'litiges'),
     C('procedure', 'Procédure suivie', ['Procédure contradictoire', 'Taxation ou évaluation d’office', 'À vérifier'], 'litiges'),
     T('impots', 'Impôts et périodes visés', 'operation'), D('date_reception', 'Date de réception de la proposition'),
     T('mention_delai', 'Délai de réponse mentionné sur la proposition (recopié)', 'litiges', aide='Recopiez la mention : AxiorHub ne calcule aucun délai.'),
     L('chefs', 'Chefs de rectification chiffrés', 'chef ; base rectifiée ; taux d’imposition (%) ; taux de majoration (%) ; droits notifiés', 'economie'),
     L('analyse_chefs', 'Analyse par chef', 'chef ; raisonnement de l’administration ; faits et pièces ; textes et doctrine (version applicable)', 'litiges'),
     T('taux_interet_mensuel', 'Taux mensuel de l’intérêt de retard (%)', 'economie', aide='À vérifier sur la proposition et le texte applicable.'),
     T('mois_interet', 'Nombre de mois d’intérêt de retard', 'economie'),
     B('sursis', 'Sursis de paiement à demander', 'litiges', actif_si={'champ': 'phase', 'dans': _RECOUVREMENT}),
     B('degrevement', 'Dégrèvement obtenu (justificatif)')],
    [INDEX([['Proposition de rectification', ['proposition', 'rectification']], ['Avis', ['avis']], ['Pièces comptables', ['grand livre', 'facture', 'bilan']],
            ['Échanges', ['courrier', 'reponse']]], [['Proposition de rectification', ['proposition', 'rectification']]]),
     MATRICE('analyse', 'Analyse par chef', 'analyse_chefs', ['Chef', 'Raisonnement de l’administration', 'Faits et pièces', 'Textes et doctrine (version)'],
             preuve=2, requiert=['analyse_chefs'], requises=(0, 1), verifier=['Textes et doctrine dans leur version applicable à la période : à vérifier']),
     CALC('calculs', 'Calculs reproductibles par chef', 'fiscal', requiert=['chefs']),
     NOTE('observations', 'Plan des observations', [
         {'titre': 'Procédure', 'champs': ['phase', 'procedure', 'impots', 'date_reception', 'mention_delai']},
         {'titre': 'Délais', 'verifier': ['Délai de réponse et possibilités de prolongation : lus sur la proposition et vérifiés dans le livre des procédures fiscales']},
         {'titre': 'Chefs', 'livrables': ['analyse', 'calculs']}, SOURCES], requiert=['phase', 'procedure'], apres=('analyse', 'calculs'), competence='procedure'),
     NOTE('redaction_observations', 'Observations du contribuable', [{'titre': 'Chefs', 'livrables': ['analyse', 'calculs']}], apres=('observations',),
          redaction=True, plan=['Procédure', 'Chef par chef', 'Calculs', 'Demandes']),
     NOTE('recours', 'Réclamation, sursis de paiement et recours', [
         {'titre': 'Recouvrement', 'champs': ['sursis']},
         {'titre': 'À distinguer', 'verifier': ['Réclamation préalable et ses délais', 'Sursis de paiement : demande distincte et garanties', 'Recours devant le juge après décision']}],
         actif_si={'champ': 'phase', 'dans': _RECOUVREMENT}, competence='procedure'),
     SUIVI_TABLEAU('issue', 'Issue : dégrèvement et solde', 'Issue de la contestation', [
         {'libelle': 'Proposition de rectification', 'document': ['proposition', 'rectification']}, {'libelle': 'Phase', 'champ': 'phase'},
         {'libelle': 'Dégrèvement', 'champ': 'degrevement', 'preuve': True}], ['calculs']),
     SUIVI(['observations', 'issue'])],
    [LIV_INDEX, LIV('analyse', 'Analyse par chef'), LIV('calculs', 'Calculs reproductibles'), LIV('observations', 'Plan des observations', 'note_synthese'),
     LIV('redaction_observations', 'Trame des observations', 'acte_word', False), LIV('recours', 'Réclamation et sursis', 'note_synthese'),
     LIV('issue', 'Issue de la contestation')],
    {'libelle': 'Relisez l’analyse par chef et les calculs, puis vérifiez le délai de réponse sur la proposition.',
     'detail': 'Sursis de paiement et réclamation sont des démarches distinctes ; textes et doctrine dans la bonne version.', 'suivi': 'Suivre la réponse, le dégrèvement et le solde'},
    ['Livre des procédures fiscales, articles L. 55 et suivants (procédure de rectification contradictoire)', 'Livre des procédures fiscales, article L. 80 A (doctrine opposable)',
     'Livre des procédures fiscales, article L. 277 (sursis de paiement)', 'Livre des procédures fiscales, articles R.* 196-1 et suivants (réclamations)', 'BOFiP-Impôts'],
    'Contestation traçable : chaque chef analysé, calculs reproductibles, démarches distinguées.'))

# 16. Sécurité sociale — contrôle et redressement URSSAF ----------------------------------------------------------------------------------
_ETAPES_URSSAF = ['Avis de contrôle', 'Lettre d’observations reçue', 'Mise en demeure reçue', 'Contrainte reçue', 'Décision de la commission de recours amiable']
MODELES_METIER.append(_modele(
    'urssaf_redressement', 'Sécurité sociale : contrôle et redressement URSSAF', 'fiscal_social',
    'Analyser chaque chef de redressement, conduire la phase contradictoire (réponse, annexes, versions transmises) et choisir le bon circuit : '
    'contestation, recours amiable préalable, opposition à contrainte.',
    'Conseil du cotisant',
    ['Lire avis, lettre d’observations, échanges et documents sociaux', 'Analyse par chef', 'Montants redressés et contestés', 'Bon circuit de contestation'],
    [['urssaf|msa|cotisations sociales', 'controle|redressement|lettre d observations|mise en demeure|contrainte|recours|analyse']],
    ['proposition de rectification', 'prud hommes', 'licenciement'],
    [('avis', 'Avis de contrôle'), ('lettre', 'Lettre d’observations'), ('mise_en_demeure', 'Mise en demeure ou contrainte'), ('documents', 'Documents sociaux')],
    [C('etape_procedure', 'Étape de la procédure', _ETAPES_URSSAF, 'litiges'),
     D('date_reception', 'Date de réception de l’acte'),
     T('mention_delai', 'Délai et voie de recours mentionnés sur l’acte (recopiés)', 'litiges', multiligne=True, aide='Recopiez la mention : AxiorHub ne calcule aucun délai.'),
     L('chefs', 'Chefs de redressement chiffrés', 'chef ; montant redressé ; montant contesté', 'economie'),
     L('analyse_chefs', 'Analyse par chef', 'chef ; motif de l’inspecteur ; pièces ; arguments', 'litiges'),
     L('versions', 'Documents transmis', 'document ; date ; version', 'conditions')],
    [INDEX([['Avis de contrôle', ['avis']], ['Lettre d’observations', ['observations']], ['Mise en demeure ou contrainte', ['mise en demeure', 'contrainte']],
            ['Documents sociaux', ['dsn', 'bulletin', 'contrat']]], [['Lettre d’observations', ['observations']]]),
     MATRICE('analyse', 'Analyse par chef de redressement', 'analyse_chefs', ['Chef', 'Motif de l’inspecteur', 'Pièces', 'Arguments'], preuve=2,
             requiert=['analyse_chefs'], requises=(0, 1)),
     CALC('montants', 'Montants redressés et contestés', 'lignes_chiffrees', requiert=['chefs'], champ='chefs', colonnes=['Chef', 'Montant redressé', 'Montant contesté'],
          numeriques=[1, 2], difference={'libelle': 'Montant non contesté', 'de': 1, 'moins': [2]}, libelle_champ='Chefs de redressement chiffrés',
          verifier=['Majorations de retard : taux et calcul à vérifier sur l’acte et les textes']),
     NOTE('circuit', 'Bon circuit de contestation', [
         {'titre': 'Acte reçu', 'champs': ['etape_procedure', 'date_reception', 'mention_delai']},
         {'titre': 'Phase contradictoire', 'si': {'champ': 'etape_procedure', 'egal': 'Lettre d’observations reçue'},
          'verifier': ['Délai de réponse à la lettre d’observations et sa prolongation éventuelle']},
         {'titre': 'Recours amiable préalable', 'si': {'champ': 'etape_procedure', 'dans': ['Mise en demeure reçue', 'Décision de la commission de recours amiable']},
          'verifier': ['Saisine préalable de la commission de recours amiable, puis juridiction compétente : délais à vérifier']},
         {'titre': 'Opposition à contrainte', 'si': {'champ': 'etape_procedure', 'egal': 'Contrainte reçue'},
          'verifier': ['Opposition à contrainte : juridiction, forme et délai à vérifier sur l’acte (circuit distinct du recours amiable)']},
         {'titre': 'Versions transmises', 'champs': ['versions']}, SOURCES], requiert=['etape_procedure'], apres=('analyse',), competence='procedure'),
     NOTE('reponse', 'Réponse à la lettre d’observations', [{'titre': 'Chefs', 'livrables': ['analyse', 'montants']}], apres=('circuit',), redaction=True,
          plan=['Chef par chef', 'Pièces jointes', 'Demandes'], actif_si={'champ': 'etape_procedure', 'egal': 'Lettre d’observations reçue'}),
     SUIVI(['circuit'])],
    [LIV_INDEX, LIV('analyse', 'Analyse par chef'), LIV('montants', 'Montants redressés et contestés'), LIV('circuit', 'Bon circuit de contestation', 'note_synthese'),
     LIV('reponse', 'Trame de la réponse', 'acte_word', False)],
    {'libelle': 'Relisez l’analyse par chef et vérifiez sur l’acte le délai et la voie de recours.',
     'detail': 'Contestation, recours amiable préalable et opposition à contrainte sont des circuits distincts.', 'suivi': 'Suivre la phase contradictoire et la décision'},
    ['Code de la sécurité sociale, article R. 243-59 (contrôle, lettre d’observations)', 'Code de la sécurité sociale, article R. 142-1 (recours amiable préalable)',
     'Code de la sécurité sociale, articles L. 244-2 et L. 244-9 (mise en demeure, contrainte)'],
    'Dossier par chef de redressement et bonne prochaine démarche.'))

# 17. Préjudice corporel — indemnisation ---------------------------------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'prejudice_corporel', 'Préjudice corporel : indemnisation', 'personnes',
    'Établir la chronologie médicale et ses lacunes, préparer l’expertise (doléances, questions au médecin-conseil), chiffrer poste par poste avec les '
    'créances des tiers payeurs et les provisions, puis comparer l’offre et rapprocher les paiements.',
    'Avocat de la victime',
    ['Lire pièces médicales, arrêts, frais et aides', 'Chronologie et lacunes', 'Préparer l’expertise', 'Tableau par poste'],
    [['prejudice corporel|dommage corporel|dommages corporels|victime|accident de la circulation|blessures|blesse|blessee',
      'indemnisation|indemniser|offre|expertise|postes|chiffrage|chiffre|chiffrer']],
    [],
    [('medical', 'Pièces médicales'), ('arrets', 'Arrêts de travail'), ('frais', 'Justificatifs de frais'), ('tiers_payeurs', 'Relevés des tiers payeurs')],
    [C('fait_generateur', 'Fait générateur', ['Accident de la circulation', 'Accident médical', 'Agression', 'Autre'], 'operation'),
     D('date_faits', 'Date des faits'), D('date_consolidation', 'Date de consolidation (selon l’expertise)'),
     C('expertise', 'Expertise', ['Pas encore d’expertise', 'Expertise amiable', 'Expertise judiciaire'], 'litiges'),
     T('doleances', 'Doléances de la victime', 'parties', multiligne=True),
     L('postes', 'Postes de préjudice', 'poste ; montant demandé ; créance des tiers payeurs ; provisions versées', 'economie'),
     M('dft_base', 'Base journalière du déficit fonctionnel temporaire', aide='Référentiel à vérifier par l’avocat : sans base, rien n’est chiffré.'),
     L('dft_periodes', 'Périodes du déficit fonctionnel temporaire', 'période ; nombre de jours ; taux (%)', 'economie'),
     M('offre_recue', 'Offre reçue (montant total)')],
    [INDEX([['Pièces médicales', ['certificat', 'compte rendu', 'ordonnance', 'medical']], ['Arrêts de travail', ['arret de travail']],
            ['Frais', ['facture', 'frais']], ['Tiers payeurs', ['cpam', 'mutuelle', 'releve']]],
           [['Certificat médical initial', ['certificat']], ['Relevé des débours des tiers payeurs', ['cpam', 'debours', 'releve']]]),
     NOTE('expertise_note', 'Préparation de l’expertise', [
         {'titre': 'Faits', 'champs': ['fait_generateur', 'date_faits', 'date_consolidation', 'expertise']},
         {'titre': 'Doléances', 'champs': ['doleances']},
         {'titre': 'Questions au médecin-conseil', 'points': ['Lésions imputables', 'Date de consolidation', 'Postes temporaires et permanents à évaluer']}, SOURCES],
         requiert=['fait_generateur', 'expertise']),
     CALC('postes_tableau', 'Tableau par poste de préjudice', 'lignes_chiffrees', requiert=['postes'], champ='postes',
          colonnes=['Poste', 'Montant demandé', 'Créance des tiers payeurs', 'Provisions versées'], numeriques=[1, 2, 3],
          difference={'libelle': 'Solde après tiers payeurs et provisions', 'de': 1, 'moins': [2, 3]}, libelle_champ='Postes de préjudice',
          verifier=['Imputation des créances des tiers payeurs poste par poste : à vérifier', 'Capitalisation des postes futurs : barème à renseigner par l’avocat']),
     CALC('dft', 'Déficit fonctionnel temporaire', 'dft', apres=('index',)),
     NOTE('offre', 'Offre, provisions et paiements', [
         {'titre': 'Offre', 'champs': ['offre_recue']}, {'titre': 'Chiffrage', 'livrables': ['postes_tableau', 'dft']},
         {'titre': 'À vérifier', 'verifier': ['Délais et contenu de l’offre de l’assureur selon le régime applicable']}], apres=('postes_tableau',)),
     SUIVI(['expertise_note', 'offre'])],
    [LIV_INDEX, LIV('expertise_note', 'Préparation de l’expertise', 'note_synthese'), LIV('postes_tableau', 'Tableau par poste'),
     LIV('dft', 'Déficit fonctionnel temporaire', indispensable=False), LIV('offre', 'Offre et paiements', 'note_synthese')],
    {'libelle': 'Relisez le tableau par poste et préparez les questions de l’expertise.',
     'detail': 'Chaque montant est relié à ses justificatifs ; imputation des tiers payeurs et capitalisation à vérifier.', 'suivi': 'Suivre l’expertise, l’offre et les paiements'},
    ['Loi n° 85-677 du 5 juillet 1985 (victimes d’accidents de la circulation)', 'Code des assurances, articles L. 211-9 et suivants (offre d’indemnité)',
     'Nomenclature des postes de préjudice (rapport Dintilhac)', 'Loi n° 2006-1640 du 21 décembre 2006 (recours des tiers payeurs poste par poste)'],
    'Chiffrage explicable, relié aux justificatifs, offre comparée.'))

# 18. Travail — rupture et prud'hommes -----------------------------------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'travail_prudhommes', 'Travail : rupture et prud’hommes', 'travail',
    'Reconstituer chronologie, procédure, motifs et preuves, détailler les calculs par le code, conduire la négociation dans le mandat et préparer '
    'requête ou défense, conclusions et bordereau ; suivre versements et documents de fin de contrat.',
    'Avocat du salarié ou de l’employeur (à préciser)',
    ['Lire contrat, avenants, convention collective, bulletins et courriers', 'Calculs détaillés', 'Tableau demande, fondement, preuve, calcul, réponse adverse',
     'Négociation dans le mandat'],
    [['licenciement|licencie|licenciee|prud hommes|prudhommes|prud homal|prud homale|prud homales|demission|rupture conventionnelle|rupture du contrat de travail|prise d acte',
      'conteste|contester|contestation|calcul|indemnite|indemnites|defense|defendre|requete|saisine|saisir|dossier|rupture']],
    ['urssaf', 'cotisations', 'logiciel'],
    [('contrat', 'Contrat de travail et avenants'), ('convention', 'Convention collective'), ('bulletins', 'Bulletins de paie'), ('courriers', 'Courriers et notification')],
    [C('client_qualite', 'Qualité du client', ['Salarié', 'Employeur'], 'parties'), T('convention_collective', 'Convention collective applicable', 'conditions'),
     D('date_entree', 'Date d’entrée'), D('date_sortie', 'Date de fin du contrat retenue pour l’ancienneté'),
     M('salaire_reference', 'Salaire mensuel brut de référence', aide='Mode de calcul le plus favorable : à vérifier.'),
     C('motif_rupture', 'Mode de rupture', ['Licenciement pour motif personnel', 'Licenciement pour faute grave ou lourde', 'Licenciement économique',
                                           'Rupture conventionnelle', 'Démission ou prise d’acte', 'Autre'], 'litiges'),
     T('preavis_mois', 'Durée du préavis (mois)', 'conditions', aide='Selon la loi ou la convention collective : à vérifier.'),
     C('preavis_effectue', 'Préavis', ['Préavis exécuté ou payé', 'Préavis non exécuté ni payé'], 'conditions'),
     T('taux_conges', 'Taux de l’indemnité de congés payés sur préavis (%)', 'economie', aide='À vérifier.'),
     T('fraction_1', 'Indemnité de licenciement : fraction de mois par année jusqu’au seuil', 'economie', aide='Par exemple « 1/4 » ; loi ou convention : à vérifier.'),
     T('seuil_annees', 'Indemnité de licenciement : seuil (années)', 'economie'),
     T('fraction_2', 'Indemnité de licenciement : fraction de mois par année au-delà du seuil', 'economie'),
     T('mois_dommages', 'Dommages et intérêts demandés (mois de salaire)', 'economie', aide='Dans le barème applicable : à vérifier par l’avocat.'),
     L('autres_demandes', 'Autres demandes chiffrées', 'demande ; montant', 'economie'),
     L('demandes', 'Demandes et réponses', 'demande ; fondement ; preuve (nom de la pièce) ; calcul ; réponse adverse', 'litiges'),
     M('mandat', 'Plancher de négociation autorisé par le client'),
     C('phase', 'Étape', ['Négociation', 'Conciliation', 'Jugement'], 'litiges'),
     B('documents_fin', 'Documents de fin de contrat remis (justificatif)'), B('versements', 'Sommes versées (justificatif)')],
    [INDEX([['Contrat et avenants', ['contrat', 'avenant']], ['Convention collective', ['convention']], ['Bulletins de paie', ['bulletin', 'paie']],
            ['Courriers', ['convocation', 'notification', 'lettre', 'courrier']]],
           [['Contrat de travail', ['contrat']], ['Bulletins de paie', ['bulletin', 'paie']], ['Lettre de rupture', ['notification', 'licenciement', 'lettre']]]),
     CALC('calculs', 'Calculs prud’homaux détaillés', 'prudhommes', requiert=['date_entree', 'date_sortie', 'salaire_reference', 'preavis_effectue']),
     MATRICE('demandes_tableau', 'Tableau demande — fondement — preuve — calcul — réponse adverse', 'demandes',
             ['Demande', 'Fondement', 'Preuve', 'Calcul', 'Réponse adverse'], preuve=2, requiert=['demandes'], requises=(0, 1)),
     NOTE('options', 'Note d’options et négociation dans le mandat', [
         {'titre': 'Faits', 'champs': ['client_qualite', 'convention_collective', 'motif_rupture', 'date_entree', 'date_sortie']},
         {'titre': 'Mandat', 'champs': ['mandat', 'phase'], 'points': ['Aucune proposition au-delà du mandat écrit du client.']},
         {'titre': 'Procédure', 'verifier': ['Régularité de la procédure de rupture et motifs énoncés', 'Prescription des demandes : à vérifier pour chacune',
                                             'Saisine du conseil de prud’hommes : forme et pièces']},
         {'titre': 'Calculs et demandes', 'livrables': ['calculs', 'demandes_tableau']}, SOURCES],
         requiert=['client_qualite', 'motif_rupture', 'phase'], apres=('calculs', 'demandes_tableau')),
     NOTE('requete', 'Requête ou défense, conclusions et bordereau', [{'titre': 'Demandes', 'livrables': ['demandes_tableau', 'calculs']},
                                                                      {'titre': 'Bordereau', 'documents': True}],
          apres=('options',), redaction=True, plan=['Faits', 'Demandes et fondements', 'Calculs', 'Bordereau (conciliation ou jugement)']),
     SUIVI_TABLEAU('fin_contrat', 'Suivi des versements et documents de fin de contrat', 'Versements et documents de fin de contrat', [
         {'libelle': 'Bulletins de paie', 'document': ['bulletin', 'paie']}, {'libelle': 'Documents de fin de contrat', 'champ': 'documents_fin', 'preuve': True},
         {'libelle': 'Sommes versées', 'champ': 'versements', 'preuve': True}], ['calculs']),
     SUIVI(['options', 'fin_contrat'])],
    [LIV_INDEX, LIV('calculs', 'Calculs prud’homaux'), LIV('demandes_tableau', 'Tableau des demandes'), LIV('options', 'Note d’options', 'note_synthese'),
     LIV('requete', 'Trame de la requête ou de la défense', 'acte_word', False), LIV('fin_contrat', 'Versements et documents de fin de contrat')],
    {'libelle': 'Relisez les calculs et le tableau des demandes, puis arrêtez la stratégie dans le mandat du client.',
     'detail': 'Durées, fractions, taux et barème sont vos réponses : chaque cellule vide reste à renseigner.', 'suivi': 'Suivre la conciliation, le jugement et les versements'},
    ['Code du travail, articles L. 1232-1 et suivants (licenciement pour motif personnel)', 'Code du travail, articles L. 1234-1 et suivants (préavis et indemnité de licenciement)',
     'Code du travail, article R. 1234-2 (calcul de l’indemnité légale)', 'Code du travail, article L. 1235-3 (indemnité pour licenciement sans cause réelle et sérieuse)',
     'Code du travail, articles R. 1452-1 et suivants (saisine du conseil de prud’hommes)'],
    'Tableau « demande — fondement — preuve — calcul — réponse adverse », calculs détaillés, négociation dans le mandat.'))

# 19. Baux commerciaux — renouvellement et loyer -------------------------------------------------------------------------------------------
_ACTES_BAIL = ['Renouvellement', 'Congé', 'Révision du loyer', 'Fixation judiciaire']
MODELES_METIER.append(_modele(
    'bail_commercial_loyer', 'Baux commerciaux : renouvellement et loyer', 'immobilier',
    'Lire le bail sous l’angle financier et juridique : version applicable, loyer, charges, indexation calculée par le code, travaux, destination ; puis '
    'options et actes après choix de l’avocat, fixation du loyer ou autre litige, prochaines dates.',
    'Conseil du bailleur ou du locataire (à préciser)',
    ['Lire bail, avenants, loyers, charges et travaux', 'Indexation calculée par le code', 'Options et actes après choix de l’avocat', 'Prochaines dates'],
    [['bail commercial|baux commerciaux|bail 3 6 9|locaux commerciaux', 'renouvellement|loyer|indexation|revision|conge|deplafonnement|fixation|analyse'],
     ['mission guidee', 'bail']],
    ['rural', 'ruraux', 'fermage', 'agricole'],
    [('bail', 'Bail et avenants'), ('quittances', 'Quittances et appels de loyer'), ('charges', 'Charges et travaux'), ('indices', 'Publications des indices')],
    [C('client_qualite', 'Qualité du client', ['Bailleur', 'Locataire'], 'parties'), D('date_effet', 'Date d’effet du bail'),
     T('duree', 'Durée du bail', 'duree'), T('destination', 'Destination des lieux', 'obligations'),
     M('loyer_base', 'Loyer annuel de référence (HT)'), C('indice_type', 'Indice', ['ILC', 'ILAT', 'ICC', 'Autre'], 'economie'),
     T('indice_base', 'Indice de référence (valeur)', 'economie'),
     L('indices_suivants', 'Indices des périodes suivantes', 'période ; valeur de l’indice', 'economie'),
     M('loyer_paye', 'Loyer annuel actuellement payé (HT)'), T('mois_regularisation', 'Nombre de mois à régulariser', 'economie'),
     T('charges_travaux', 'Charges et travaux', 'obligations', multiligne=True),
     C('option', 'Option retenue par l’avocat', _ACTES_BAIL + ['À décider'], 'litiges'),
     L('prochaines_dates', 'Prochaines dates', 'date ; événement ; source (clause du bail ou texte)', 'duree')],
    [INDEX([['Bail et avenants', ['bail', 'avenant']], ['Loyers', ['quittance', 'appel de loyer', 'loyer']], ['Charges et travaux', ['charge', 'travaux']],
            ['Indices', ['indice', 'insee']]], [['Bail commercial', ['bail']], ['Dernier avenant ou quittance', ['avenant', 'quittance']]]),
     CALC('indexation', 'Indexation du loyer (calcul déterministe)', 'indexation_loyer', requiert=['loyer_base', 'indice_base', 'indices_suivants']),
     NOTE('lecture', 'Lecture financière et juridique du bail', [
         {'titre': 'Bail', 'champs': ['client_qualite', 'date_effet', 'duree', 'destination', 'indice_type', 'charges_travaux']},
         {'titre': 'À vérifier', 'verifier': ['Version applicable du bail et de ses avenants', 'Plafonnement et motifs de déplafonnement',
                                              'Clause d’échelle mobile et révision', 'Dates de congé et de demande de renouvellement (aucun délai appliqué d’office)']},
         {'titre': 'Indexation', 'livrables': ['indexation']}, SOURCES], requiert=['client_qualite'], apres=('index', 'indexation')),
     MATRICE('dates', 'Prochaines dates', 'prochaines_dates', ['Date', 'Événement', 'Source'], requises=(0, 1, 2)),
     NOTE('actes', 'Actes après choix de l’avocat', [{'titre': 'Option', 'champs': ['option']}], apres=('lecture',), redaction=True,
          plan=['Acte choisi', 'Motifs', 'Loyer proposé', 'Forme et délai à vérifier'], actif_si={'champ': 'option', 'dans': _ACTES_BAIL}),
     SUIVI(['lecture'])],
    [LIV_INDEX, LIV('indexation', 'Indexation du loyer'), LIV('lecture', 'Lecture du bail', 'note_synthese'), LIV('dates', 'Prochaines dates', indispensable=False),
     LIV('actes', 'Trame de l’acte', 'acte_word', False)],
    {'libelle': 'Relisez l’indexation et la lecture du bail, puis choisissez l’option (renouvellement, congé, révision ou fixation).',
     'detail': 'Plafonnement, échelle mobile et dates : à vérifier sur le bail et les textes.', 'suivi': 'Suivre les prochaines dates du bail'},
    ['Code de commerce, articles L. 145-1 et suivants (baux commerciaux)', 'Code de commerce, articles L. 145-9 et L. 145-10 (congé et renouvellement)',
     'Code de commerce, articles L. 145-33 et suivants (fixation du loyer, plafonnement)', 'Code de commerce, articles L. 145-38 et L. 145-39 (révision, échelle mobile)'],
    'Lecture financière et juridique cohérente du bail : indexation, options, prochaines dates.'))

# 20. Rural — transmission d'exploitation et bail rural -----------------------------------------------------------------------------------
MODELES_METIER.append(_modele(
    'rural_transmission', 'Rural : transmission d’exploitation et bail rural', 'immobilier',
    'Donner une vision par parcelle, contrat et intervenant : transmission de titres ou cession d’actifs, sort des baux, autorisations administratives, '
    'droits des organismes, actes et démarches ; en cas de conflit, distinguer le tribunal paritaire des questions administratives.',
    'Conseil de l’exploitant, du repreneur ou du propriétaire (à préciser)',
    ['Lire baux, titres, relevés parcellaires et statuts', 'Tableau des parcelles', 'Transmission et sort des baux', 'Conflit éventuel'],
    [['bail rural|baux ruraux|fermage|exploitation agricole|gaec|earl|scea|agriculteur|agricultrice',
      'transmission|transmettre|cession|reprise|installation|conge|renouvellement|bail|baux'], ['mission guidee', 'bail']],
    ['bail commercial', 'baux commerciaux', 'locaux commerciaux'],
    [('baux', 'Baux ruraux'), ('parcellaire', 'Relevé parcellaire'), ('statuts', 'Statuts de la société d’exploitation'), ('titres', 'Titres de propriété')],
    [T('exploitants', 'Exploitants et sociétés', 'parties', multiligne=True),
     C('forme', 'Forme de l’exploitation', ['Exploitation individuelle', 'Société d’exploitation'], 'operation'),
     C('mode_transmission', 'Mode de transmission', ['Transmission de titres', 'Cession d’actifs', 'À décider'], 'operation'),
     L('parcelles', 'Parcelles', 'parcelle ; commune ; surface (ha) ; bail ; propriétaire', 'operation'),
     L('intervenants', 'Contrats et intervenants par parcelle', 'parcelle ; contrat ; intervenant ; démarche ; état', 'parties'),
     C('autorisation_exploiter', 'Autorisation d’exploiter', ['Requise', 'Non requise', 'À vérifier'], 'conditions'),
     C('safer', 'Droit de préemption d’un organisme', ['Applicable', 'Non applicable', 'À vérifier'], 'conditions'),
     B('conflit', 'Conflit (congé, fermage, renouvellement)', 'litiges'),
     C('conflit_nature', 'Nature du conflit', ['Congé', 'Fermage', 'Renouvellement', 'Autre'], 'litiges', actif_si={'champ': 'conflit', 'egal': True})],
    [INDEX([['Baux ruraux', ['bail']], ['Relevé parcellaire', ['parcellaire', 'cadastre', 'msa']], ['Statuts', ['statuts']], ['Titres de propriété', ['titre', 'acte']]],
           [['Baux ruraux', ['bail']], ['Relevé parcellaire', ['parcellaire', 'cadastre']]]),
     CALC('parcelles_tableau', 'Tableau des parcelles', 'lignes_chiffrees', requiert=['parcelles'], champ='parcelles',
          colonnes=['Parcelle', 'Commune', 'Surface', 'Bail', 'Propriétaire'], numeriques=[2], unites={'2': 'ha'}, libelle_champ='Parcelles'),
     NOTE('transmission', 'Transmission, sort des baux et autorisations', [
         {'titre': 'Exploitation', 'champs': ['exploitants', 'forme', 'mode_transmission', 'autorisation_exploiter', 'safer']},
         {'titre': 'À vérifier', 'verifier': ['Cession ou apport du bail rural : conditions et accord du bailleur ou du juge', 'Contrôle des structures : autorisation d’exploiter',
                                              'Droits de préemption des organismes et du preneur']},
         {'titre': 'Parcelles', 'livrables': ['parcelles_tableau']}, SOURCES], requiert=['mode_transmission'], apres=('parcelles_tableau',)),
     MATRICE('vision_parcelles', 'Vision par parcelle, contrat et intervenant', 'intervenants', ['Parcelle', 'Contrat', 'Intervenant', 'Démarche', 'État'],
             requises=(0, 1, 2)),
     NOTE('conflit_note', 'Conflit : tribunal paritaire ou question administrative', [
         {'titre': 'Conflit', 'champs': ['conflit_nature']},
         {'titre': 'À distinguer', 'verifier': ['Litiges entre bailleur et preneur : tribunal paritaire des baux ruraux ; autorisations : voie administrative — compétence et délais à vérifier']}],
         actif_si={'champ': 'conflit', 'egal': True}, competence='procedure'),
     SUIVI(['transmission'])],
    [LIV_INDEX, LIV('parcelles_tableau', 'Tableau des parcelles'), LIV('transmission', 'Transmission et sort des baux', 'note_synthese'),
     LIV('vision_parcelles', 'Vision par parcelle', indispensable=False), LIV('conflit_note', 'Conflit', 'note_synthese')],
    {'libelle': 'Relisez le tableau des parcelles et la note de transmission, puis lancez les démarches choisies.',
     'detail': 'Accord du bailleur, autorisation d’exploiter et préemption : à vérifier parcelle par parcelle.', 'suivi': 'Suivre les autorisations, actes et démarches'},
    ['Code rural et de la pêche maritime, articles L. 411-1 et suivants (statut du fermage)', 'Code rural et de la pêche maritime, article L. 411-35 (cession du bail)',
     'Code rural et de la pêche maritime, articles L. 331-1 et suivants (contrôle des structures)',
     'Code rural et de la pêche maritime, articles L. 143-1 et suivants (préemption des SAFER)', 'Code rural et de la pêche maritime, article L. 491-1 (tribunal paritaire)'],
    'Vision par parcelle, contrat et intervenant ; transmission et conflits distingués.'))


# Instruction type de chaque modèle (``parcours-metier-5.6.120.md``) : sert aux essais de sélection et à l'aide.
INSTRUCTIONS_TYPES = {
    'societes_entree_associe': 'Prépare l’entrée de Mme MARTIN au capital de la SAS KERVILAC',
    'immobilier_desordres': 'Monte le dossier des désordres apparus après les travaux de rénovation chez M. DURAND',
    'rupture_relation_commerciale': 'Notre distributeur KERVILAC vient de nous notifier la rupture de la relation commerciale : prépare la stratégie',
    'famille_separation': 'Prépare le premier rendez-vous de Mme DURAND : séparation, résidence des enfants et partage des biens',
    'penal_defense': 'Prépare la défense de M. DURAND devant le tribunal correctionnel : index du dossier et audience',
    'etrangers_sejour': 'M. DURAND a reçu un refus de titre de séjour avec obligation de quitter le territoire : prépare le recours',
    'marches_publics': 'Prépare la candidature de la société KERVILAC au marché public de la commune de Valbrune',
    'responsabilite_collectivite': 'Notre client a chuté sur la voie publique : prépare la demande indemnitaire contre la commune',
    'marque_depot_defense': 'Prépare le dépôt de la marque ZORVAL et la recherche d’antériorités',
    'droits_logiciel_creation': 'Fais le point sur les droits du logiciel développé par les fondateurs, les salariés et les prestataires de KERVILAC',
    'contrat_informatique': 'Aide-moi à négocier le contrat SaaS de la société KERVILAC avec son éditeur',
    'vente_en_ligne': 'Audite le site de vente en ligne de la société KERVILAC : CGV, rétractation et réclamations',
    'rgpd_conformite_incident': 'Mets en conformité RGPD la société KERVILAC : registre des traitements, AIPD et plan d’action',
    'acquisition_fonds': 'Pilote l’acquisition du fonds de commerce de la société ZORVAL par notre client',
    'fiscal_rectification': 'Prépare la réponse à la proposition de rectification reçue par la SAS KERVILAC',
    'urssaf_redressement': 'La société KERVILAC a reçu une lettre d’observations de l’URSSAF : prépare la contestation du redressement',
    'prejudice_corporel': 'Chiffre l’indemnisation du préjudice corporel de Mme DURAND, victime d’un accident de la circulation',
    'travail_prudhommes': 'M. DURAND conteste son licenciement : prépare la saisine du conseil de prud’hommes et le calcul des indemnités',
    'bail_commercial_loyer': 'Prépare le renouvellement du bail commercial de la SARL ZORVAL et l’indexation du loyer',
    'rural_transmission': 'Prépare la transmission de l’exploitation agricole de M. DURAND et le sort de ses baux ruraux',
}
FONDS = next(m for m in MODELES_METIER if m['id'] == 'acquisition_fonds')


def declarer_tous():
    """Inscrit les vingt modèles au registre unique (validés un à un) ; rejouable."""
    return [MM.declarer(m) for m in MODELES_METIER]


declarer_tous()

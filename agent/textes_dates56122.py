"""5.6.122 (lot CJ4) : recette de référence « assignation en référé-expertise » (cahier 5.6.122, § 38) — textes de procédure à la date
utile et liste UNIQUE des points à vérifier.

Versions relevées sur Légifrance (lecture par JusticeLibre) le 2026-12-14, à relire par le cabinet avant usage. Aucun appel réseau ici : le
contrôle « en ligne » d'une version passe par le connecteur retenu par le routage (OpenLegi, seulement s'il est déclaré qualifié) ; sans
lui, la liste demande une vérification manuelle sur Légifrance.

Deux bascules de date comptent pour une assignation en référé-expertise devant le président du tribunal judiciaire :
- article 145 du CPC (décret n° 2025-619 du 8 juillet 2025, art. 14 I) : instances introduites à compter du 1er septembre 2025 —
  compétence territoriale au choix du demandeur (juridiction du fond ou du lieu d'exécution de la mesure) ; immeuble : juridiction du
  lieu de l'immeuble, seule compétente ;
- articles 56 (4°) et 472 (alinéa 3) du CPC (décret n° 2026-683 du 27 juillet 2026, art. 21) : instances introduites à compter du
  1er octobre 2026 — la mention des conséquences du défaut renvoie, le cas échéant, au troisième alinéa de l'article 472 (acte délivré à
  personne).
L'article 238 (le technicien ne porte jamais d'appréciation d'ordre juridique) est inchangé depuis 1976.

``date_utile`` : date prévue de délivrance de l'assignation (aujourd'hui par défaut, fuseau du cabinet) ; elle se règle dans la demande
(« délivrance prévue le 2026-12-20 », « instance introduite le 2025-06-01 »).
"""
from datetime import date
import re

RELEVE = '2026-12-14'
LEGIFRANCE = 'https://www.legifrance.gouv.fr/codes/article_lc/%s/%s'

# (article, début, fin exclue, LEGIARTI, ce qui compte pour la recette)
TEXTES = (
    ('145', '1976-01-01', '2025-09-01', 'LEGIARTI000006410268',
     'motif légitime de conserver ou d’établir avant tout procès la preuve de faits dont pourrait dépendre la solution d’un litige ; '
     'aucune règle propre de compétence territoriale'),
    ('145', '2025-09-01', '', 'LEGIARTI000051869339',
     'motif légitime avant tout procès ; compétence territoriale au choix du demandeur : juridiction susceptible de connaître du fond ou '
     'celle du lieu d’exécution de la mesure ; mesure portant sur un immeuble : juridiction du lieu de l’immeuble seule compétente '
     '(instances introduites à compter du 1er septembre 2025)'),
    ('56', '2021-01-01', '2026-10-01', 'LEGIARTI000042597344',
     'mentions de l’assignation à peine de nullité : lieu, jour et heure de l’audience ; moyens en fait et en droit ; bordereau des pièces '
     'annexé ; modalités de comparution et conséquences du défaut ; chambre désignée le cas échéant'),
    ('56', '2026-10-01', '', 'LEGIARTI000054560943',
     'mêmes mentions ; le 4° renvoie en outre, le cas échéant, aux modalités du troisième alinéa de l’article 472 (instances introduites '
     'à compter du 1er octobre 2026)'),
    ('238', '1976-01-01', '', 'LEGIARTI000006410368',
     'le technicien répond aux seuls points de sa mission et ne porte jamais d’appréciation d’ordre juridique'),
    ('472', '1976-01-01', '2026-10-01', 'LEGIARTI000006410732',
     'défaut de comparution : le juge ne fait droit à la demande que s’il l’estime régulière, recevable et bien fondée'),
    ('472', '2026-10-01', '', 'LEGIARTI000054560950',
     'alinéa 3 : acte délivré à personne, le juge peut faire droit à la demande recevable, sauf opposition du demandeur et hors ordre '
     'public, liberté protégée ou droit fondamental (instances introduites à compter du 1er octobre 2026)'),
)
ARTICLES = ('145', '56', '238', '472')
BASCULES = (('145', '2025-09-01'), ('56', '2026-10-01'), ('472', '2026-10-01'))

_DATE_RE = re.compile(r'(?:d[ée]livr\w*|introdu\w*|signifi\w*|instance)\D{0,30}?(\d{4}-\d{2}-\d{2})', re.I)


def _jour(valeur):
    if isinstance(valeur, date):
        return valeur
    try:
        return date.fromisoformat(str(valeur or '')[:10])
    except ValueError:
        return None


def date_de_la_demande(instruction):
    """Date utile écrite dans la demande (« délivrance prévue le 2026-12-20 »), sinon ``None``."""
    m = _DATE_RE.search(str(instruction or ''))
    return _jour(m.group(1)) if m else None


def version(article, date_utile):
    """Version de l'article applicable à la date utile : dict (article, debut, fin, legiarti, url, contenu), ou ``None``."""
    jour = _jour(date_utile)
    if jour is None:
        return None
    for art, debut, fin, legiarti, contenu in TEXTES:
        if art == article and date.fromisoformat(debut) <= jour and (not fin or jour < date.fromisoformat(fin)):
            return {'article': art, 'debut': debut, 'fin': fin, 'legiarti': legiarti, 'url': LEGIFRANCE % (legiarti, debut), 'contenu': contenu}
    return None


def a_date(date_utile):
    """Les quatre articles de la recette, dans leur version à la date utile."""
    return [v for v in (version(a, date_utile) for a in ARTICLES) if v]


def _proche(date_utile, jours=31):
    """Bascules à moins d'un mois de la date utile : la date exacte d'introduction de l'instance décide de la version."""
    jour = _jour(date_utile)
    if jour is None:
        return []
    return [(a, b) for a, b in BASCULES if abs((date.fromisoformat(b) - jour).days) <= jours]


def controles(date_utile=None, verification='manuelle', date_explicite=False):
    """Liste UNIQUE des points à vérifier (fond, compétence, forme, textes), dans l'ordre de relecture. ``verification`` : identifiant du
    connecteur qualifié retenu par le routage (« openlegi »), sinon « manuelle »."""
    jour = _jour(date_utile)
    p = ['Mesure avant tout procès (article 145) et non en cours d’instance : aucune instance au fond déjà engagée sur ce litige',
         'Litige plausible et motif légitime : faits à conserver ou à établir, incidence possible sur la solution du litige',
         'Pertinence de chaque fait invoqué et de chaque pièce (numéro et page)',
         'Mesure sollicitée délimitée : objet, lieux ou objets à examiner, spécialité de l’expert',
         'Parties à appeler, assureurs concernés et objections prévisibles',
         'Mission technique : constats, causes, chiffrage, sans aucune appréciation juridique (article 238)']
    v145 = version('145', jour) if jour else None
    if v145 and v145['debut'] >= '2025-09-01':
        p += ['Compétence territoriale (article 145 dans sa rédaction applicable aux instances introduites à compter du 1er septembre 2025) : '
              'choix motivé entre la juridiction du fond et celle du lieu d’exécution de la mesure',
              'Mesure portant sur un immeuble : juridiction du lieu de l’immeuble, seule compétente',
              'Distinguer le lieu du dommage et l’objet concret de la mesure']
    else:
        p += ['Compétence territoriale selon la version antérieure de l’article 145 (instance introduite avant le 1er septembre 2025) : '
              'règles générales de compétence',
              'Distinguer le lieu du dommage et l’objet concret de la mesure']
    v56 = version('56', jour) if jour else None
    p += ['Mentions de l’acte (article 54 et article 56) et chambre désignée le cas échéant',
          'Comparution et représentation devant le président du tribunal judiciaire',
          'Audience : lieu, jour et heure à confirmer auprès du greffe',
          ('Conséquences du défaut de comparution, avec le renvoi au troisième alinéa de l’article 472 (instance introduite à compter du '
           '1er octobre 2026 ; acte délivré à personne ?)') if v56 and v56['debut'] >= '2026-10-01' else
          'Conséquences du défaut de comparution (article 56, 4°, version antérieure au 1er octobre 2026)',
          'Signification par commissaire de justice et placement de l’assignation : délais à vérifier',
          'Consignation, suivi de la mesure, dépôt du rapport et dépens',
          'Bordereau des pièces annexé, numéroté et relié aux faits',
          'Toute donnée absente reste [À COMPLÉTER] : rien n’est inventé']
    if jour is None:
        p.append('Date prévue de délivrance de l’assignation à fixer : elle décide de la version des articles 145, 56 et 472')
    else:
        if not date_explicite:
            p.append('Date prévue de délivrance retenue : %s (aujourd’hui par défaut) ; la modifier si l’acte part plus tard'
                     % jour.isoformat())
        for art, bascule in _proche(jour):
            p.append('Article %s : bascule de version le %s, à moins d’un mois de la date retenue ; vérifier la date exacte '
                     'd’introduction de l’instance' % (art, bascule))
    if verification and verification != 'manuelle':
        p.append('Versions des articles 145, 56, 238 et 472 contrôlées par %s à la date retenue ; relire le résultat' % verification)
    else:
        p.append('Versions des articles 145, 56, 238 et 472 à vérifier manuellement sur Légifrance à la date retenue (aucune source '
                 'qualifiée)')
    return p


def liste_unique(*listes):
    """Fusion sans doublon (comparaison sans casse ni espaces), dans l'ordre d'arrivée."""
    vus, out = set(), []
    for liste in listes:
        for x in liste or []:
            cle = ' '.join(str(x).lower().split())
            if cle and cle not in vus:
                vus.add(cle)
                out.append(str(x))
    return out


def bloc_methode(date_utile, verification='manuelle'):
    """Bloc transmis au modèle avec la méthode du plan : textes à la date utile (versions relevées par le cabinet) et règles de sortie."""
    jour = _jour(date_utile)
    lignes = ['TEXTES À LA DATE UTILE (%s ; versions relevées sur Légifrance le %s, à relire) :'
              % (jour.isoformat() if jour else 'date à fixer', RELEVE)]
    for v in a_date(jour) if jour else []:
        lignes.append('- Article %s du code de procédure civile, version en vigueur depuis le %s (%s) : %s.'
                      % (v['article'], v['debut'], v['legiarti'], v['contenu']))
    if not jour:
        lignes.append('- Date de délivrance inconnue : citer les articles 145, 56, 238 et 472 sans en fixer la version et l’écrire '
                      '[À COMPLÉTER : date de délivrance et version applicable].')
    lignes.append('Ne cite pas d’autre version que celles-ci. Contrôle des textes : %s.'
                  % ('par %s (source qualifiée)' % verification if verification and verification != 'manuelle'
                     else 'manuel sur Légifrance, aucune source qualifiée'))
    lignes.append('SORTIES : projet interne à relire, mission technique, bordereau, liste des points à vérifier. Aucune signification, '
                  'aucune réservation d’audience, aucune transmission : l’avocat seul décide de la suite.')
    return '\n'.join(lignes)

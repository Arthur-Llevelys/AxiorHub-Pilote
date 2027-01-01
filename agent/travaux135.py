"""5.6.135 — les dix travaux que le cabinet fait le plus souvent (décision du 2026-12-29).

Une fiche par travail (``data/travaux135.json``) : comment le reconnaître, le plan, les points que le document doit contenir, ce qu'il ne faut pas écrire, les renseignements
nécessaires et les articles à ouvrir d'abord. Le programme lit ces articles dans la copie officielle du poste, avant la rédaction et dans tous les modes : aucun appel à l'IA,
aucun réseau. Un point qui repose sur un texte n'est exigé que si ce texte a été lu. Les consignes du cabinet pour ce travail s'ajoutent à la fiche et l'emportent sur son plan.

La fiche guide et contrôle ; elle n'énonce aucune règle elle-même. Un renseignement absent est demandé, jamais deviné."""
import datetime as dt
from fractions import Fraction
import json
from pathlib import Path
import re

from .common import fold
from .fiabilite135 import _plat

DONNEES = Path(__file__).resolve().parent / 'data' / 'travaux135.json'
REGLAGE, CONSIGNES_MAX = 'travaux135:consignes', 4000
REGLAGE_TRAMES, TRAME_MAX = 'travaux135:trames', 12000
ARTICLES_MAX, PART = 24, .6           # articles lus d'office ; part de la place des textes de loi qu'ils peuvent prendre
PART_QUESTIONS = .8                    # les questions du dossier sont posées : la recherche qui suit en mode complet garde le reste
_VERBE = (r"(?:redig\w*|prepar\w*|ecri[srtv]\w*|dress\w*|etabli\w*|cre(?:e|er|es|ez|ation)\b|constitu\w*|fai[st]\b|faire|faites|realis\w*|produi\w*|genere\w*|redaction|propos\w*|modifi\w*|complet\w*|"
          r"met(?:s|tre|tez)\b|il me faut|je veux|je voudrais|j.ai besoin d|besoin d|assign\w*|recouvr\w*|lance[rz]?|relance[rz]?|approuv\w*|depos\w*|convoqu\w*|repon[ds]\w*|envoi\w*|envoy\w*|conclu(?:s|re|ez)\b)")
_REPONSE = r"\brepon\w+ (?:a|au|aux) (?:(?:la|l.|le|les|leur|leurs|sa|ses|son|cette|ces|ce|cet) ?)?(?:\w+ ){0,2}?(?:%s)\b"
_REPONSE_ACTE, _REPONSE_LETTRE = re.compile(_REPONSE % 'assignations?|conclusions|ecritures'), re.compile(_REPONSE % 'mises? en demeure|requetes?|statuts|contrats?|protocoles?|relances?|courriels?|lettres?')
_VALANT = re.compile(r"\A[^.;:?!\n]{0,12}\b(?:de|d.|valant|portant)\s*(?:mise en demeure|relance|sommation|recouvrement)\b")
_ELIDE = re.compile(r"[’']")
_POUR_NOMME = re.compile(r"\bpour (?:(?:la|le|les) |l['’])?(?:[a-zà-ÿ-]+ )?(?!Pâques|Noël)[A-ZÀ-Ý][\wà-ÿ-]+")
# « Me X propose une transaction. Rédige-lui la réponse » : c'est l'autre qui propose, et c'est une lettre qu'on demande
_AUTRE_PROPOSE = re.compile(r"(?<=\w) (?<!\bet )(?<!\bpuis )(?<!\bdonc )(?<!\balors )(?<!\bensuite )(?<!\bclient )(?<!\bcliente )(?<!\bon )(?:me |m.|nous |lui |leur )?(?:propose|proposent|a propose|ont propose)\b(?=(?: (?:a|pour|de)\b[^.;:?!\n]{0,40})? (?:une?|la|le|un projet de)\b)")
_REPONSE_DEMANDEE = re.compile(r"\b(?:redige|prepare|ecris|redigez|preparez|ecrivez)(?:[- ](?:lui|leur|moi))? (?:la|une|ma|notre|sa) reponse\b(?! (?:a|au|aux) )")


def _charger():
    try:
        d = json.loads(DONNEES.read_text(encoding='utf-8'))
        return d['travaux'], d['socle'], d.get('matieres') or []
    except (OSError, ValueError, KeyError):
        return [], [], []


TRAVAUX, SOCLE, MATIERES = _charger()


def _charger_trames():
    try:
        return json.loads(DONNEES.with_name('trames135.json').read_text(encoding='utf-8'))['trames']
    except (OSError, ValueError, KeyError):
        return {}


TRAMES = _charger_trames()


def _charger_modeles():
    try:
        return json.loads(DONNEES.with_name('modeles135.json').read_text(encoding='utf-8'))['modeles']
    except (OSError, ValueError, KeyError):
        return []


MODELES = _charger_modeles()


def fiche(ident):
    return next((f for f in TRAVAUX + SOCLE if f['id'] == ident), None)


def _contexte(question, pieces=()):
    return re.sub(r'\ben particulier\b', ' ', _ELIDE.sub(' ', _plat(' \n '.join([str(question or '')] + ['%s \n %s' % (p.get('titre') or '', p.get('texte') or '') for p in pieces]))))


# Ce que la question ne dit pas et que les pièces disent : le régime applicable. « Le bailleur peut-il réclamer cinq ans de charges ? » ne se lit pas dans le même texte pour un logement ou un commerce.
_LOGEMENT = re.compile(r"residence principale|bail d.habitation|\b89.462\b|6 juillet 1989|locataires? (?:de l.|du |d.un )(?:appartement|logement|studio|maison)|logement (?:vide|nu|meuble|loue)|(?:appartement|studio|logement) loue")
_COMMERCE = re.compile(r"bail commercial|baux commerciaux|local commercial|locaux commerciaux|\bl ?145-")
_BAIL = re.compile(r"\b(?:bail|baux|bailleur\w*|locatair\w*|loyers?|proprietaire|charges|commandement|expuls\w+|conge)\b")
_SALARIE = re.compile(r"contrat de travail|\bsalariee?s?\b|bulletins? de (?:paie|salaire)|licencie\w*|prud.?hom\w+")
_ENFANTS = re.compile(r"juge aux affaires familiales|residence (?:des|de l.|habituelle des) enfants?|autorite parentale|pension alimentaire|contribution a l.entretien")


def regime(question, pieces=()):
    """Quelques mots qui nomment le régime du dossier, tirés des pièces ; '' quand elles n'en disent rien ou se contredisent."""
    c, q = _contexte(question, pieces), _plat(str(question or ''))
    out = []
    if _BAIL.search(q):
        logement, commerce = bool(_LOGEMENT.search(c)), bool(_COMMERCE.search(c))
        if logement != commerce:
            out.append('logement, bail d’habitation, résidence principale' if logement else 'bail commercial')
    if _SALARIE.search(c) and not out:
        out.append('salarié, employeur, contrat de travail')
    if _ENFANTS.search(c) and not out:
        out.append('enfants, séparation des parents')
    return out[0] if out else ''


def avec_regime(question, sources):
    """La question de droit suivie du régime que disent les pièces lues, pour la recherche seulement ; inchangée sinon."""
    from .fiabilite135 import SORTES_DROIT, question_de_droit
    if not question_de_droit(question):
        return question
    nom = regime(question, [{'titre': s.get('title') or s.get('subject') or '', 'texte': str(s.get('excerpt') or '')[:20000]} for s in sources if s.get('kind') not in SORTES_DROIT])
    return '%s (%s)' % (question, nom) if nom else question


def _hors_regime(d, nom):
    """Un article des baux commerciaux n'éclaire pas un logement, et l'inverse."""
    r = _plat(d['reference']).replace('.', '').replace(' ', '')
    commerce, logement = bool(re.search(r'[lr]145-', r) and 'commerce' in r), '89-462' in r
    return commerce if 'habitation' in nom else logement if 'bail commercial' in nom else False


def _vaut(regle, contexte):
    return not (regle.get('si') and not re.search(regle['si'], contexte)) and not (regle.get('sauf') and re.search(regle['sauf'], contexte))


_ENTETE = re.compile(r'\W*(?:(?:une?|le|la) )?(?:(?:projet|brouillon|ebauche) (?:de |d ?.? ?))?')


def reconnaitre(question):
    """La fiche du travail demandé, ou None. Le document le plus proche du verbe l'emporte : « résume l'assignation » est une synthèse, « rédige l'assignation » une assignation."""
    q = _ELIDE.sub(' ', _plat(str(question or '')))
    q = _REPONSE_DEMANDEE.sub(' ecris une lettre ', _AUTRE_PROPOSE.sub(' ', q))
    nue = _REPONSE_LETTRE.sub(' ecris une lettre ', _REPONSE_ACTE.sub(' redige des conclusions ', q))      # répondre à une mise en demeure n'est pas en rédiger une
    trouves = []
    for rang, f in enumerate(TRAVAUX + SOCLE):
        for motif in f['reconnaitre']:
            for m in re.finditer(r'(?:%s)(?!\w)' % motif, nue):
                if m.start() and nue[m.start() - 1].isalnum():
                    continue
                avant = re.split(r'[.?!\n;]', nue[:m.start()])[-1][-110:]
                seul = f['id'] in ('relecture_contrat', 'synthese', 'delais') or motif.startswith('(?:cree') or re.match(_VERBE, m[0]) or motif.startswith('met(')
                seul = seul or (_ENTETE.fullmatch(nue[:m.start()]) and not nue.rstrip().endswith('?') and not re.match(r' (?:recue?|datee?|de l|d.un)\b', nue[m.end():]))      # « Lettre à Me X : … », sans verbe
                verbes = [v.end() for v in re.finditer(r'\b' + _VERBE, avant)]
                if not seul and (not verbes or re.search(r'\bque\b', avant[verbes[-1]:])):
                    continue
                if f['id'] == 'correspondance' and _VALANT.search(nue[m.end():m.end() + 45]):
                    continue
                if f['id'] == 'delais' and not re.search(r'\b(?:quel|jusqu|combien|calcul|quand|dernier jour)', nue):
                    continue
                trouves.append((2 if f['id'] == 'delais' else 0, m.start(), rang, f))
                break
    if not trouves and re.search(r'\b(?:repon\w+|reponse|ecri\w+|dis|dites|annonce\w*|informe\w*|propose\w*|demande[rz]?|expliqu\w+)\b', nue):      # « Réponds à Me X, l'avocate du salarié : … » : une lettre, sans le mot
        from .controles134 import pour_un_tiers
        au_client = re.search(r'\b(?:au|a mon|a ma|a notre|a la) client', nue) and re.search(r'\bpar (?:courriel|e-?mail|mail|lettre|courrier|ecrit|message)\b', nue)
        return next(f for f in TRAVAUX if f['id'] == 'correspondance') if au_client or pour_un_tiers(question) else None
    return min(trouves, key=lambda t: t[:3])[3] if trouves else None


ACTES = frozenset(('mise_en_demeure', 'assignation', 'conclusions', 'redaction_contrat', 'protocole', 'creation_societe', 'approbation_comptes', 'correspondance'))


def ecrit_demande(question):
    """La demande porte sur un écrit fini (acte, contrat, lettre), pas sur une réponse à l'avocat."""
    from .controles134 import pour_un_tiers
    return pour_un_tiers(question) or (reconnaitre(question) or {}).get('id') in ACTES


def articles(f, contexte):
    """[(texte, numéro)] que la fiche demande de lire, selon ce que disent la demande et les pièces."""
    return list(dict.fromkeys(tuple(a) for t in f['textes'] if _vaut(t, contexte) for a in t['articles']))[:ARTICLES_MAX]


def matieres(ident, contexte):
    """[(texte, numéro)] : ce que la matière du dossier fait ouvrir, quel que soit l'écrit (un licenciement appelle la prescription de l'action, un dépôt de marque le délai d'opposition).
    Mesuré le 2026-12-29 sur vingt dossiers fictifs : les fiches seules n'ouvraient que 45 des 119 textes utiles. À tour de rôle : la matière la plus bavarde ne prend pas toute la place."""
    listes = [m['articles'] for m in MATIERES if (not m.get('travaux') or ident in m['travaux']) and _vaut(m, contexte) and (not m.get('aussi') or re.search(m['aussi'], contexte))]
    return list(dict.fromkeys(tuple(x[i]) for i in range(max(map(len, listes), default=0)) for x in listes if i < len(x)))


def manquants(f, contexte, question=''):
    """Renseignements de la fiche dont aucun mot n'apparaît dans la demande ni dans les pièces. ``motif_demande`` : ce que la demande seule suffit à dire (« pour la société X ») ;
    ``pour_nomme`` : « pour les Ateliers Pontbréhec », un nom propre après « pour » ; ``sauf_demande`` : le travail demandé n'en a pas besoin."""
    demande = _ELIDE.sub(' ', _plat(question)).replace('.', ' ').replace('  ', ' ')
    return [x['nom'] for x in f['informations'] if not re.search(x['motif'], contexte) and not (x.get('sauf') and re.search(x['sauf'], contexte)) and not (x.get('motif_demande') and re.search(x['motif_demande'], demande))
            and not (x.get('sauf_demande') and re.search(x['sauf_demande'], demande)) and not (x.get('pour_nomme') and _POUR_NOMME.search(str(question or '')))]


# ------------------------------------------------------------------------------------------------ textes lus d'office
RIN = 'Règlement intérieur national de la profession d\'avocat'


def _rgpd(numeros, place):
    """Le règlement européen n'est pas dans les codes français : seize articles, au texte officiel, sont livrés avec le logiciel."""
    if not numeros:
        return []
    livre, out = json.loads((Path(__file__).parent / 'data' / 'rgpd135.json').read_text(encoding='utf-8')), []
    for code, n in numeros:
        if code == RIN:      # l'article 3.2 tel que réécrit par la décision du 12 juin 2026 (JO du 28 octobre 2026)
            texte = livre['rin']['articles'].get(str(n))
            if texte and len(texte) <= place - sum(len(d['texte']) for d in out):
                out.append({'id': 'D%d' % (len(out) + 1), 'titre': '%s, article %s (JO du 28 octobre 2026)' % (RIN, n), 'texte': texte, 'reference': 'article %s du %s' % (n, RIN), 'url': livre['rin']['url'], 'sur': True, 'message': ''})
            continue
        texte = livre['articles'].get(str(n))
        if texte and len(texte) <= place - sum(len(d['texte']) for d in out):
            out.append({'id': 'D%d' % (len(out) + 1), 'titre': 'RGPD, article %s (texte officiel, règlement (UE) 2016/679)' % n, 'texte': texte, 'reference': 'article %s du RGPD' % n, 'url': livre['url'],
                        'sur': True, 'message': ''})
    return out


def lire(desk, refs, question, pieces, place, quand='jour'):
    """Articles lus en entier dans la copie officielle du poste, prêts pour la rédaction et le contrôle des citations. Trop long pour la place restante : laissé, jamais coupé."""
    from .recherche134 import Budget, _copie_locale, conduire, dates_utiles
    europe = _rgpd([(c, n) for c, n in refs if c in ('RGPD', RIN)], place)
    refs, place = [x for x in refs if x[0] not in ('RGPD', RIN)], place - sum(len(d['texte']) for d in europe)
    local = _copie_locale(desk) if refs else None
    if local is None:
        return europe
    jour = dt.date.today().isoformat()
    dates = dates_utiles(question, pieces) if quand == 'contrat' else {}
    # le contrat garde la loi civile du jour où il a été signé ; les autres codes (travail, commerce, procédure) sont lus dans leur version actuelle :
    # une relation ouverte en 2011 ou un contrat de travail de 1990 n'appelle pas le code de l'époque
    anciens = [x for x in refs if 'contrat' in dates and fold(x[0]) == 'code civil']
    trouvees = []
    for groupe, quand_lire in ((anciens, dates), ([x for x in refs if x not in anciens], {})):
        if groupe:
            formulaire = {'questions': [], 'textes': [{'code': c, 'article': n, 'date': 'contrat'} for c, n in groupe], 'decisions': [], 'juridictions': [], 'these': '', 'these_contraire': ''}
            trouvees += conduire(formulaire, quand_lire, (jour, 'aujourdhui'), [], lambda t, reference=False: t, Budget(), local, tours=1)['sources']
    rangs = {fold(n): i for i, (_, n) in reversed(list(enumerate(refs)))}

    def rang(source):
        m = re.search(r'article (\S+)', source['reference'], re.I)
        return rangs.get(fold(m[1]), len(refs)) if m else len(refs)
    r = {'sources': sorted(trouvees, key=rang)}
    out, reste = list(europe), place
    demandes = {fold(n) for _, n in refs}
    for s in r['sources']:
        numero = re.search(r'article (\S+)', s['reference'], re.I)
        if len(s['texte']) > reste or not numero or fold(numero[1]) not in demandes:      # les articles voisins sont l'affaire de la recherche, pas de la fiche
            continue
        reste -= len(s['texte'])
        out.append({'id': 'D%d' % (len(out) + 1), 'titre': '%s%s' % (s['titre'], ' (' + s['version'] + ')' if s['version'] else ''), 'texte': s['texte'], 'reference': s['reference'], 'url': s['url'],
                    'sur': bool(s['lu_en_entier'] and s['version_verifiee']), 'message': s['message']})
    return out


def d_office(question, pieces):
    """[(texte, numéro)] sans aucune IA : les articles que la demande appelle d'elle-même, puis ceux qu'elle cite."""
    from .droit135 import reperes
    from .recherche134 import formulaire_programme
    return list(dict.fromkeys(list(reperes('%s %s' % (question, regime(question, pieces)))) + [(t['code'], t['article']) for t in formulaire_programme(question, pieces)['textes']]))[:8]


def ajouter(droit, fixes):
    """Les textes de la fiche à la suite de ceux déjà lus : les numéros que les notes citent ne changent pas."""
    connus = {d['id'] for d in droit}
    rang, out = max([int(re.sub(r'\D', '', x) or 0) for x in connus] or [0]), list(droit)
    for d in reunir(droit, fixes)[len(reunir(droit, ())):]:
        rang += 1
        out.append({**d, 'id': 'D%d' % rang})
    return out


def _cle(reference):
    """« Article 7-1 du Loi 89-462 » et « Article 7-1, Loi n° 89-462 du 6 juillet 1989 » : le même article."""
    r = fold(str(reference))
    m = re.search(r'\b(article\s+(?:annexe\s+)?\S+?),?\s.*?\b(\d{2,4}-\d{1,5})\b', r) if re.search(r'\b(?:loi|decret|ordonnance)\b', r) else None
    return re.sub(r'[^a-z0-9|]', '', '%s|%s' % m.groups() if m else re.sub(r'\b(?:du|de la|de)\b', ' ', r))


def reunir(fixes, autres):
    """Une seule liste numérotée : les textes de la fiche d'abord, puis ceux de la recherche, sans doublon."""
    vus, out = set(), []
    for d in [*fixes, *autres]:
        cle = _cle(d['reference'] or d['titre'])
        if cle not in vus:
            vus.add(cle)
            out.append({**d, 'id': 'D%d' % (len(out) + 1)})
    return out


def exceptions(config, droit, jour=''):
    """Les mêmes textes ; le titre d'une règle générale nomme l'article qui y déroge, qu'il ait été lu ou non. Le texte officiel n'est jamais modifié."""
    from . import droit135 as D, legi56126 as L
    if not droit or not L.etat(config)['cherchable']:
        return droit
    db, out = L.ouvrir(config), []
    try:
        for d in droit:
            m = re.match(r"article (\S+?),? (?:du |de la |de l['’])?(.+)", str(d.get('reference') or ''), re.I)
            ident = L.texte_de(db, m[2]) if m and 'exception :' not in d['titre'] else None
            autres = [a['num'] for a in D.derogations(config, ident, m[1], jour, db=db)] if ident else []
            out.append({**d, 'titre': d['titre'] + ' [exception : voir article %s du même texte]' % ', '.join(autres)} if autres else d)
    finally:
        db.close()
    return out


# ------------------------------------------------------------------------------------------------ calculs de l'approbation des comptes
_SOMME = r'(\d[\d \u00a0\u202f.]*(?:,\d{1,2})?) ?(?:€|euros?)'


def _somme(textes, noms):
    """La somme écrite après l'un de ces noms, si toutes les pièces donnent la même ; None sinon."""
    vues = {Fraction(re.sub(r'[ \u00a0\u202f.]', '', m[1]).replace(',', '.')) for t in textes for m in re.finditer(r'(?:%s)[^.;\n€\d]{0,60}?%s' % (noms, _SOMME), t)}
    return vues.pop() if len(vues) == 1 else None


def _euros(x):
    centimes = round(x * 100)
    s = '{:,}'.format(centimes // 100).replace(',', ' ')
    return '%s,%02d €' % (s, centimes % 100)


def calculs_comptes(question, pieces, lus):
    """Dates limites et réserve légale, chacune seulement si le texte qui la fixe a été lu et si les données sont écrites sans contradiction."""
    from .calculs133 import decaler, dire
    from .delais135 import dates
    tout = [_plat('%s . %s' % (p.get('titre') or '', p.get('texte') or '')) for p in pieces] + [_plat(question)]
    contexte, lu = _contexte(question, pieces), {re.sub(r'[^a-z0-9]', '', fold(m[1])) for d in lus for m in [re.search(r'article (\S+)', d['reference'], re.I)] if m}
    sarl, sas = bool(re.search(r'\b(?:sarl|eurl)\b|responsabilite limitee', contexte)), bool(re.search(r'\bsasu?\b|actions simplifiee', contexte))
    seul = bool(re.search(r'\b(?:eurl|sasu)\b|associee? unique', contexte))
    out = []

    def seule_date(motif):
        vues = {d for t in tout for m in re.finditer(motif, t) for d, a, _ in dates(t[m.end():m.end() + 40])[:1] if a <= 14}
        return vues.pop() if len(vues) == 1 else None
    cloture = seule_date(r'\b(?:clos|close|cloture|cloturee?|cloturant)\b(?: (?:de l.exercice|de l.annee))?')
    if cloture and (sarl and 'l22326' in lu or sas and seul and 'l2279' in lu) and not (sarl and sas):
        fin = decaler(cloture, 6, 'mois')
        out.append('Approbation des comptes : six mois à compter de la clôture du %s, soit au plus tard le %s' % (dire(cloture), dire(fin)))
    approbation = seule_date(r'\b(?:assemblee|approuves?|approuvee?s?|decision de l.associee? unique|reunis?|tenue)\b(?: (?:generale|ordinaire|annuelle|s.est tenue|du|le|en date))*')
    if approbation and cloture and cloture < approbation < cloture + dt.timedelta(days=500) and {'l23222', 'l23223'} & lu:
        out.append('Dépôt des comptes au greffe après une approbation du %s : au plus tard le %s, ou le %s par voie électronique' % (
            dire(approbation), dire(decaler(approbation, 1, 'mois')), dire(decaler(approbation, 2, 'mois'))))
    capital, benefice, reserve = _somme(tout, r'\bcapital(?: social)?\b'), _somme(tout, r'\b(?:benefice|resultat beneficiaire)\b'), _somme(tout, r'\breserve legale\b')
    if 'l23210' in lu and None not in (capital, benefice, reserve) and capital > 0 and benefice > 0 and reserve <= capital:
        pertes = _somme(tout, r'\b(?:report a nouveau debiteur|pertes? anterieures?)\b')
        dit = any(re.search(r'report a nouveau debiteur|pertes? anterieure', t) and not re.search(r'(?:aucune?|sans|ni|pas de) (?:report a nouveau debiteur|pertes? anterieure)', t) for t in tout)
        if pertes is not None or not dit:      # des pertes dites mais non chiffrées : pas de calcul
            base = max(Fraction(0), benefice - (pertes or 0))
            plafond = capital / 10
            dotation = max(Fraction(0), min(base / 20, plafond - reserve))
            out.append('Dotation minimale à la réserve légale : %s (un vingtième de %s, dans la limite du dixième du capital, soit %s, dont %s déjà constitués)%s' % (
                _euros(dotation), _euros(base), _euros(plafond), _euros(reserve), '' if pertes is not None else ', sauf pertes antérieures non signalées dans les pièces'))
    propres = _somme(tout, r'\bcapitaux propres\b')
    if propres is not None and capital and {'l22342', 'l225248'} & lu and propres < capital / 2:
        out.append('Capitaux propres (%s) inférieurs à la moitié du capital (%s)' % (_euros(propres), _euros(capital / 2)))
    return out


# ------------------------------------------------------------------------------------------------ ce que la rédaction reçoit
def _regle(desk, cle, ident, maximum):
    d = desk.settings(cle, {})
    return str((d if isinstance(d, dict) else {}).get(ident) or '').strip()[:maximum]


def consignes(desk, ident):
    return _regle(desk, REGLAGE, ident, CONSIGNES_MAX)


def trame_du_cabinet(desk, ident):
    return _regle(desk, REGLAGE_TRAMES, ident, TRAME_MAX)


def regler(desk, ident, texte, cle=REGLAGE, maximum=CONSIGNES_MAX):
    if not fiche(ident):
        from .common import Stop
        raise Stop('travail_inconnu135')
    d = desk.settings(cle, {})
    d = {k: v for k, v in (d if isinstance(d, dict) else {}).items() if fiche(k)}
    texte = str(texte or '').replace('\r\n', '\n').strip()[:maximum]
    d.pop(ident, None)
    if texte:
        d[ident] = texte
    desk.setting(cle, d)
    return texte


def regler_trame(desk, ident, texte):
    return regler(desk, ident, texte, REGLAGE_TRAMES, TRAME_MAX)


def _numeros(lus):
    return {re.sub(r'[^a-z0-9]', '', fold(m[1])): d for d in lus for m in [re.search(r'article (\S+)', d['reference'], re.I)] if m}


def specialise(ident, question, contexte):
    """Le modèle spécialisé que la demande et les pièces désignent, ou None : dans le doute, le socle vaut mieux qu'un modèle voisin."""
    q = _ELIDE.sub(' ', _plat(str(question or '')))
    for m in MODELES:
        if ident not in m['travaux'] or not _vaut(m, q) or (m.get('aussi') and not re.search(m['aussi'], q)):
            continue
        if (m.get('contexte') and not re.search(m['contexte'], contexte)) or (m.get('sauf_contexte') and re.search(m['sauf_contexte'], contexte)):
            continue
        return m
    return None


def modele_pour(f, question, contexte, pieces=()):
    """Modèle suivi pour ce travail ; pour une relecture, celui du contrat relu : ses articles sont ouverts, sa trame n'est pas suivie."""
    if f['id'] == 'relecture_contrat':
        return specialise('redaction_contrat', ' '.join([str(question or '')] + [str(p.get('titre') or '') for p in pieces]), contexte)
    return specialise(f['id'], question, contexte)


def trame(f, question, contexte, propre='', lus=()):
    """La trame à suivre : celle du cabinet, sinon la variante fournie que la demande appelle ; '' quand aucune ne convient (lettre à un tiers qui n'est ni client ni confrère)."""
    if propre:
        return propre
    m = specialise(f['id'], question, contexte)
    if m:
        return m['texte']
    q = _ELIDE.sub(' ', _plat(str(question or '')))
    v = next((v for v in (TRAMES.get(f['id']) or {}).get('variantes') or () if _vaut(v, q)), None)
    if not v:
        return ''
    texte, connus = v['texte'], _numeros(lus)
    for debut, nums, sinon in v.get('si_lu') or ():      # aucune règle sans son texte, même dans une trame
        if not any(re.sub(r'[^a-z0-9]', '', fold(n)) in connus for n in nums):
            texte = '\n'.join(x for x in (sinon if l.startswith(debut) else l for l in texte.split('\n')) if x)
    if f['id'] == 'creation_societe':      # une seule forme : l'article de l'autre n'est pas montré à l'IA
        sas, sarl = bool(re.search(r'\b(?:sasu?|actions simplifiee)\b', contexte)), bool(re.search(r'\b(?:sarl|eurl|responsabilite limitee)\b', contexte))
        if sas != sarl:
            texte = re.sub(r'(?m)^Variante %s : .*\n?' % ('SARL' if sas else 'SAS'), '', texte)
            texte = re.sub(r'(?m)^Variante (?:SAS|SARL) : ', '', texte)
    return texte


def _francais(desk, matter):
    try:
        from .juridiction56120 import droit
        return str(droit(desk, (matter or {}).get('id') if isinstance(matter, dict) else matter) or 'FR')[:2].upper() == 'FR'
    except Exception:   # noqa: BLE001 — droit du dossier illisible : le droit français, comme ailleurs
        return True


def points(f, contexte, lus):
    """[{'point', 'appui'}] : un point qui repose sur un texte n'est exigé que si l'un de ses textes a été lu."""
    numeros, out = _numeros(lus), []
    for x in f['points']:
        siens = [numeros[k] for k in (re.sub(r'[^a-z0-9]', '', fold(n)) for n in x.get('textes') or ()) if k in numeros]
        if _vaut(x, contexte) and (siens or not x.get('textes')):
            out.append({'point': x['point'], 'appui': ', '.join('%s, %s' % (d['id'], d['reference']) for d in siens)[:120]})
    return out


def accorder_consoeur(question, texte):
    """« Écris à ma consœur » : l'appel et la formule de la trame, au masculin, sont accordés ; rien d'autre n'est touché."""
    if not re.search(r'\bcons(?:œ|oe)ur\b', str(question or ''), re.I) or re.search(r'\bconfr[èe]re\b', str(question or ''), re.I):
        return texte
    return re.sub(r'\b(M)on ([Cc])her ([Cc])onfr[èe]re\b', lambda m: 'Ma %shère %sonsœur' % (m[2], m[3]), str(texte or ''))


MOTIVES = frozenset(('assignation', 'conclusions', 'mise_en_demeure', 'consultation', 'relecture_contrat', 'delais'))      # une règle y est toujours rattachée à son article
DISPOSITIF = frozenset(('assignation', 'conclusions'))
_ARTICLE_CITE = re.compile(r'\b(?:articles?|art\.)\s+(?:[LRDA]\.?\s*)?\d', re.I)
_SOMME_DEMANDEE = re.compile(r'\d[\d \u00a0\u202f.]*(?:,\d{1,2})?\s*(?:€|euros?)', re.I)


def oublis(question, texte, nombre_lus, tr=lambda x: x):
    """[ligne pour l'avocat] : ce qui manque à un acte et se voit sans aucune IA : règle sans article, frais ou dépens absents du dispositif, somme demandée dans la discussion et perdue au dispositif.
    Mesuré le 2026-12-29 : l'article manquait dans six dossiers fictifs sur vingt, une demande d'argent dans trois."""
    f, texte = reconnaitre(question), str(texte or '')
    if not f or f['id'] not in MOTIVES or len(texte) < 600:
        return []
    out, corps = [], re.split(r'par ces motifs', texte, flags=re.I)
    discussion, fin = corps[0], corps[-1] if len(corps) > 1 else ''
    if nombre_lus:
        nus = [x for x in re.findall(r'(?im)^[ \t>*_-]*en droit\b.*$', discussion) if not _ARTICLE_CITE.search(x) and '[À COMPLÉTER' not in x]
        if not _ARTICLE_CITE.search(discussion):
            out.append(tr('Aucun article de loi n’est cité, alors que des textes ont été lus : à rattacher à chaque règle avant usage.'))
        elif nus:
            out.append(tr('Règles énoncées sans leur article dans la discussion : %d. À compléter avant usage.') % len(nus))
    if f['id'] not in DISPOSITIF or not fin:
        return out
    plat = _plat(fin)
    if not re.search(r'administrati|penal|correctionnel|prevenu', _plat(question + ' ' + texte[:1500])):
        frais = [x for x in re.split(r'\n|;', fin) if re.search(r'article\s+700|irr[ée]p[ée]tibles', x, re.I) and not re.search(r'd[ée]bout|rejet|infirm|r[ée]form', x, re.I)]
        if not frais:
            out.append(tr('Le dispositif ne demande rien au titre de l’article 700 du Code de procédure civile : à confirmer.'))
        elif not any(_SOMME_DEMANDEE.search(x) or '[À COMPLÉTER' in x for x in frais):
            out.append(tr('Le dispositif demande l’article 700 du Code de procédure civile sans aucun montant : à compléter.'))
        if 'depens' not in plat:
            out.append(tr('Le dispositif ne demande pas les dépens : à confirmer.'))
    chiffres = {re.sub(r'\D', '', x.split(',')[0]) for x in _SOMME_DEMANDEE.findall(fin)}
    perdues = []
    for phrase in re.split(r'(?<=[.;!?])\s+|\n', discussion):
        if re.search(r'il y a lieu de condamner|(?:sera|seront|doit [êe]tre) condamn|sollicite la condamnation|demande la condamnation', phrase, re.I):
            perdues += [x.strip() for x in _SOMME_DEMANDEE.findall(phrase) if re.sub(r'\D', '', x.split(',')[0]) not in chiffres and x.strip() not in perdues]
    if perdues:
        out.append(tr('Sommes demandées dans la discussion et absentes du dispositif : %s.') % ' ; '.join(perdues[:4]))
    return out


def avis(f, attendus, propres='', modele='', controles=()):
    """Texte ajouté à la demande de rédaction."""
    lignes = ['\n\nMÉTHODE DU CABINET POUR CE TRAVAIL (%s)' % f['titre']] + ([] if modele else ['Plan :'] + ['%d. %s' % (i, x) for i, x in enumerate(f['plan'], 1)])
    lignes += ['Le document doit contenir :'] + ['- %s%s' % (x['point'], ' (%s)' % x['appui'] if x['appui'] else '') for x in attendus]
    lignes.append('Un texte de loi lu qui ne régit pas ce dossier (autre bail, autre profession, autre contrat) est laissé de côté, sans en parler.')
    lignes += ['À ne pas faire :'] + ['- ' + x for x in f['interdits']]
    if f['informations']:
        lignes.append('Renseignements à chercher dans les pièces : %s. S’il en manque un, écris à sa place [À COMPLÉTER : ce qu’il faut] ; ne l’invente jamais et ne mets pas de valeur habituelle.'
                      % ' ; '.join(x['nom'] for x in f['informations']))
    if f['id'] in ACTES:
        lignes.append('C’est un écrit fini : donne les résultats, pas la méthode. Ni « fait de départ », ni « durée », ni vérification d’un délai déjà respecté, ni numéro interne (« Pièce D4 », « P2 »), ni article qui ne s’applique pas : ces notes sont pour l’avocat. Lieu et date de l’écrit, date d’une lettre reçue qui n’en porte pas, date limite que ni les pièces ni un texte ne fixent : écris [À COMPLÉTER : …], jamais une date choisie par toi.')
    if f['id'] in MOTIVES:
        lignes.append('Chaque règle de droit énoncée nomme, dans la même phrase, son article et son texte, pris parmi les textes lus : « selon l’article 1103 du Code civil, … ». Une règle sans article lu n’est pas écrite.')
    if f['id'] in DISPOSITIF:
        lignes.append('Chaque somme que le client demande ou que les pièces annoncent (principal, pénalités, indemnités, dommages et intérêts, article 700 du Code de procédure civile) garde son montant, dans la discussion puis au '
                      'dispositif ; un montant que rien ne donne reste [À COMPLÉTER : montant]. Le dispositif demande aussi les dépens. Aucune prétention soutenue n’y manque.')
    if modele:
        lignes += ['TRAME À SUIVRE. Garde son ordre et ses formules, accordées aux personnes. Remplace chaque champ entre crochets par ce que disent la demande et les pièces ; ce qu’elles ne disent pas reste [À COMPLÉTER : …], '
                   'sans rien inventer. Retire les rubriques, variantes et lignes de tableau sans objet, et toute indication qui s’adresse au rédacteur. Ajoute ce que le dossier exige et que la trame n’a pas prévu.',
                   '<<<', modele, '>>>']
    if controles:
        lignes += ['Contrôles de l’avocat pour ce modèle, à respecter sans les recopier :'] + ['- ' + x for x in controles]
    if propres:
        lignes += ['Consignes du cabinet pour ce travail ; elles l’emportent sur le plan ci-dessus, jamais sur les pièces ni sur les textes de loi :', propres]
    return '\n'.join(lignes)


REFLEXES_LUS = 12     # articles décisifs lus avant ceux du modèle et de la matière
RECHERCHE = frozenset(('consultation', 'assignation', 'conclusions', 'relecture_contrat', 'delais'))      # la question de droit change à chaque dossier : la fiche ne suffit pas


def cherches(desk, question, fixes, place, modele, pieces=()):
    """Mode le plus rapide : les articles trouvés par le sens dans la copie locale, à la suite de ceux de la fiche. Sans copie ni question de droit : rien."""
    from .fiabilite135 import textes_utiles
    try:
        nom = regime(question, pieces)
        trouves = textes_utiles(desk.c, question + (' (%s)' % nom if nom else ''), place=max(4000, place), limite=4, modele=modele, delai=8)
    except Exception as ex:   # noqa: BLE001 — la recherche est une aide : les textes de la fiche restent
        from .arret5643 import STOP_CODES
        if str(ex).split(':')[0] in STOP_CODES:
            raise
        return fixes
    return reunir(fixes, [d for d in trouves if not _hors_regime(d, nom)])


def poser_questions(desk, question, pieces, appeler, refs=None):
    """Les questions de droit du dossier et leurs articles (``questions135``) ; avec ``refs``, la seconde lecture, autour des articles déjà choisis.
    Une panne ici n'arrête pas le travail : il se fait avec les listes préparées, comme avant."""
    from . import questions135
    try:
        return questions135.preparer(desk, question, pieces, appeler) if refs is None else questions135.autour(desk, question, pieces, refs, appeler)
    except Exception as ex:   # noqa: BLE001 — aide à la recherche ; une pause ou un arrêt demandé, eux, remontent
        from .arret5643 import STOP_CODES
        from .common import Stop
        if isinstance(ex, Stop) and (str(ex).split(':')[0] in STOP_CODES or appeler is None):
            raise
        desk.audit('questions135_echec', {'motif': str(ex).split(':')[0][:60] if isinstance(ex, Stop) else type(ex).__name__})
        return []


def preparer(desk, question, pieces, matter=None, place=0, rapide=False, modele=None, appeler=None):
    """{'fiche', 'droit', 'avis', 'points', 'calculs', 'manque'} pour ce travail. Sans fiche reconnue, un mode rapide lit au moins les textes que la demande appelle."""
    from .fiabilite135 import appelle_du_droit
    francais, f = _francais(desk, matter), reconnaitre(question)
    contexte = _contexte(question, pieces)
    refs = articles(f, contexte) if f and francais else []
    if francais and (f or appelle_du_droit(question)):
        refs = list(dict.fromkeys(refs + matieres((f or {}).get('id') or '', contexte)))[:ARTICLES_MAX]
    if rapide and francais:
        refs = list(dict.fromkeys(refs + d_office(question, pieces)))[:ARTICLES_MAX]
    suivi = modele_pour(f, question, contexte, pieces) if f and francais else None
    if suivi:      # les articles que l'avocat a placés en repère de son modèle sont lus avant ceux de la matière
        refs = list(dict.fromkeys([tuple(a) for a in suivi['articles']] + refs))[:ARTICLES_MAX]
    from . import alje135, echeances135
    reflexes = alje135.declenches(question, pieces, (f or {}).get('id') or '', limite=alje135.LARGE if appeler else alje135.MAX) if francais and (f or appelle_du_droit(question)) else None      # 5.6.135 (ALJE) : ce qu'il faut vérifier avant d'écrire, et ses textes ; None : pas un travail de droit français, [] : aucune fiche, mais les questions générales restent à poser
    if len(reflexes or ()) > alje135.MAX:
        from .travail133 import trier_reflexes
        reflexes = trier_reflexes(appeler, question, pieces, reflexes)
    decisifs = []
    if reflexes:
        # « avec » : combien d'articles du réflexe se lisent ensemble (le minimum d'une rupture conventionnelle est dans un autre article que la rupture)
        decisifs = [tuple(r['articles'][0]) for r in reflexes] + [tuple(a) for r in reflexes for a in r['articles'][1:r.get('avec', 1)]]
        refs = list(dict.fromkeys(decisifs[:REFLEXES_LUS] + refs + decisifs[REFLEXES_LUS:]))[:ARTICLES_MAX]
    if francais:      # l'article qui fait courir un délai du dossier passe avant tout
        refs = list(dict.fromkeys(echeances135.articles(question, pieces) + refs))[:ARTICLES_MAX]
    questions = poser_questions(desk, question, pieces, appeler) if francais and (f or appelle_du_droit(question)) else []
    from .mentions135 import references as mentions_imposees
    imposes = mentions_imposees(question, pieces) if francais else []      # les textes qui imposent une mention dans cet acte
    refs = list(dict.fromkeys(imposes + refs))[:ARTICLES_MAX]
    if questions:      # 5.6.135 : le premier texte de chaque question, ceux qui imposent une mention, celui de chaque règle validée, puis les autres textes des questions, puis les listes préparées pour ce type d'écrit
        from .questions135 import references
        cherchees = references(questions)
        premiers = list(dict.fromkeys(q['articles'][0] for q in questions if q['articles']))
        refs = list(dict.fromkeys(echeances135.articles(question, pieces) + premiers + imposes + decisifs[:REFLEXES_LUS] + cherchees + refs))[:ARTICLES_MAX + len(questions)]
        suite = poser_questions(desk, question, pieces, appeler, refs)      # la sanction, l'exception, le régime propre : autour de ce qui vient d'être choisi
        questions = questions + [q for q in suite if q['question']]
        refs = list(dict.fromkeys(echeances135.articles(question, pieces) + premiers + [a for q in suite for a in q['articles']] + refs))[:ARTICLES_MAX + len(questions) + 14]
    lus = lire(desk, refs, question, pieces, int(place * (PART if not questions else PART_QUESTIONS if not rapide else 1)), (f or {}).get('date') or 'contrat')
    if rapide and francais and not questions and (f is None or f['id'] in RECHERCHE):
        lus = cherches(desk, question, lus, int(place * PART), modele, pieces)
    if francais:
        lus = exceptions(desk.c, lus)
    if not f:
        return {'fiche': None, 'droit': lus, 'avis': '', 'trame': '', 'modele': None, 'points': [], 'calculs': [], 'manque': [], 'reflexes': reflexes, 'questions': questions, 'mentions': francais}
    attendus, modele_suivi = points(f, contexte, lus), trame(f, question, contexte, trame_du_cabinet(desk, f['id']), lus) if francais else ''
    return {'fiche': f, 'droit': lus, 'avis': avis(f, attendus, consignes(desk, f['id']), modele_suivi, suivi['controles'] if suivi and modele_suivi == suivi['texte'] else ()), 'trame': modele_suivi, 'modele': suivi, 'points': attendus, 'manque': manquants(f, contexte, question), 'reflexes': reflexes, 'questions': questions, 'mentions': francais,
            'calculs': (calculs_comptes(question, pieces, lus) if f['id'] == 'approbation_comptes' else []) + echeances_dites(f, question, pieces, lus)}


def echeances_dites(f, question, pieces, lus):
    """Les échéances du dossier, données à l'IA pour un écrit du cabinet ou de son client ; jamais pour un acte ni pour un tiers : notre délai ne regarde pas l'adversaire."""
    from . import echeances135
    from .controles134 import pour_un_tiers
    from .fiabilite135 import _aujourdhui
    if f['id'] in ACTES or pour_un_tiers(question):
        return []
    return echeances135.lignes(echeances135.calculer(question, pieces, lus, _aujourdhui()))


def ligne_manque(p, tr=lambda x: x):
    lignes = [tr('Renseignements non trouvés dans les pièces, à fournir pour finir : %s.') % ' ; '.join(tr(x) for x in p['manque'])] if p['manque'] else []
    if p.get('modele') and p.get('trame') == p['modele']['texte']:
        lignes.append(tr('Modèle suivi : %s. Vérifiez qu’il convient à ce dossier.') % p['modele']['titre'])
    return lignes

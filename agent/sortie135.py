"""5.6.135 — dernier contrôle d'un écrit qui part à un tiers : ce qui ne se produit pas, ne regarde pas le destinataire, ou n'était écrit que pour l'avocat.

1. Un message du client à son avocat, une note du cabinet ne sont ni une pièce ni une source citée : ils quittent le bordereau, les pièces suivantes sont renumérotées.
2. Un contrat ne raconte pas la vie d'une personne qui n'y est pas partie (licenciement, santé, sanction).
3. Une remarque du rédacteur à l'avocat (« montant à demander à l'avocat ») n'est pas dans l'acte ; ce qu'elle signalait devient un blanc à compléter ou va dans les réserves.
Fonctions pures. Chaque retrait est rendu, avec sa raison : l'avocat voit tout ce qui a été enlevé."""
import re

A_COMPLETER = '[À COMPLÉTER : %s]'
RAISONS = {'piece': 'message confidentiel du client à son avocat, ou note du cabinet : il ne se produit pas', 'personne': 'information personnelle sur quelqu’un qui n’est pas partie au contrat',
           'remarque': 'remarque destinée à l’avocat, laissée dans l’écrit'}
_ENTETE_A = re.compile(r"^\W*(?:[àa]|to|destinataires?) ?:[^\n]*\b(?:cabinet|avocate?s?|ma[iî]tre|conseil)\b", re.I | re.M)
_SALUT = re.compile(r"^\W*(?:(?:bonjour|bonsoir|cher|ch[èe]re),? )?ma[iî]tre(?: [A-ZÀ-Þ][\w'’\-]+){0,2}\s*[,:!.]?\s*$|^\W*(?:bonjour|bonsoir|cher|ch[èe]re),? ma[iî]tre\s*[,:!.]", re.I | re.M)      # salut seul sur sa ligne, ou suivi du message
_NOTE_CABINET = re.compile(r"^\W*(?:notre|mon|ma) cliente? ?:|^\W*en face ?:", re.I | re.M)
_TITRE_CABINET = re.compile(r"\bfiches? d[’'](?:entretien|appel)\b(?! (?:pr[ée]alable|annuel|professionnel|d[’'][ée]valuation))"
                            r"|\bfiches? (?:de|du) (?:(?:premier|1er) )?(?:rendez[- ]vous|r\.?d\.?v\b)(?! (?:m[ée]dical|chez|[àa] l[’']h[ôo]pital|du chantier|de chantier))", re.I)
_VENU_D_AILLEURS = re.compile(r"\badvers\w+|\bconfr[èe]re\b|\bcons[oœ]e?ur\b|\bofficiel\w*\b|\bhuissier|\bcommissaire de justice\b|\bgreffe\b|\bexpert\b|\bdu cabinet\b", re.I)
_DE = re.compile(r"^\W*(?:de|from|exp[ée]diteur) ?: *([^<\n(]+)", re.I | re.M)


def _expediteur(piece):
    m = _DE.search(str(piece.get('texte') or '')[:400])
    noms = re.findall(r"[A-ZÀ-Þ][\w'’\-]{2,}", m[1]) if m else []
    return noms[-1] if noms else ''

# « Ma cliente ne peut accepter votre proposition en l'état » : c'est la réponse que la lettre porte, pas une confidence. Une somme, une raison ou un fait de plus, et ce n'est plus un simple refus.
_NON = re.compile(r"\bne (?:peu[tx]|peuvent|sauraient|saurait|pourra|pourront|souhait\w+|enten[dt]\w*|accept\w+|donn\w+|consent\w*|renonc\w+)\b|\bn accept\w+|\brefus\w*|\bdeclin\w+|\bnouve(?:lle|au) (?:proposition|offre|version|projet)\b")
_MOTS_DU_REFUS = re.compile(r"^(?:client|clients|cliente|clientes|mandant\w*|monsieur|madame|societe|refus\w*|declin\w*|peut|peux|peuvent|saurait|sauraient|pourra|pourront|souhait\w*|enten[dt]\w*|accept\w*|donn\w*|consent\w*|accord\w*|acced\w*|suite|"
                            r"favorable\w*|favorablement|votre|cette|celle|celui|leur|vous|nous|proposition\w*|propose\w*|offre\w*|transaction\w*|avenant|protocole|projet|geste|commercial|termes|etat|actuel\w*|present\w*|etre|donc|toutefois|cependant|ainsi|"
                            r"regret\w*|inform\w*|indiqu\w*|confirm\w*|savoir|faire|fait|pour|dans|telle|quelle|quel|formul\w*|adress\w*|transmis\w*|courrier|lettre|date|"
                            r"renonc\w*|modifi\w*|prev[ou]\w*|nouve\w*|serai[st]|reconnaissant\w*|bien|vouloir|parvenir|tenant|tenir|compte|position|puiss\w*|examin\w*|etudi\w*|avant|afin|retour|sans|clause\w*|merci|remerci\w*)$")


def simple_refus(phrase, connu=''):
    """``connu`` : ce que le destinataire a déjà lu ou écrit ; refuser une clause de son propre projet ne lui apprend rien."""
    from .fiabilite135 import _plat
    sues = set(re.findall(r'[a-z]{4,}|\d+', _plat(connu)))
    if set(re.findall(r'\d+', phrase)) - sues or not _NON.search(' '.join(re.sub(r"['’]", ' ', _plat(phrase)).split())):
        return False
    mots = re.findall(r"[^\W\d_]{4,}", phrase)
    return all((n and m[0].isupper()) or _plat(m) in sues or _MOTS_DU_REFUS.match(_plat(m)) for n, m in enumerate(mots))      # un nom propre ne dit rien de plus


def confiee(piece, consigne=''):
    """Écrit pour l'avocat seul : message que son client lui adresse, ou fiche du cabinet. Le message du destinataire de l'écrit, lui, est connu de ce destinataire."""
    titre, texte = str(piece.get('titre') or ''), str(piece.get('texte') or '')
    if _TITRE_CABINET.search(titre) or _NOTE_CABINET.search(texte[:600]):
        return True
    tete = texte[:500]
    if not (_ENTETE_A.search(tete) or _SALUT.search(tete)) or _VENU_D_AILLEURS.search(titre) or re.search(r"\bvotre cliente?\b|\bcher confr[èe]re\b", texte, re.I):
        return False
    nom = _expediteur(piece)
    if nom and re.search(r"\b(?:accord|entendus?|entendues?|protocole|transaction|transig\w+|n[ée]goci\w+) avec\b(?:(?!\bpour\b|\bclient)[^.;\n]){0,60}\b%s\b" % re.escape(nom), str(consigne), re.I):      # « On s'est mis d'accord avec X » : X est en face, son message n'est pas une confidence
        return False
    return not (nom and re.search(r"\b(?:contre|adverse|r[ée]pon\w+ [àa]|[ée]cri\w* [àa]|lettre [àa]|courriel [àa]|courrier [àa])\b(?:(?!\bpour\b)[^;\n]){0,40}\b%s\b" % re.escape(nom), str(consigne), re.I))


# ------------------------------------------------------------------------------------------------ 1. pièces
_MOIS = 'janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[ûu]t|septembre|octobre|novembre|d[ée]cembre'
_SORTES = (r'courriels?|e-?mails?|mails?|messages?', r'lettres?|courriers?', r'notes?|fiches?|comptes?[- ]rendus?')
_LIGNE_PIECE = re.compile(r"^(?P<tete>\W*(?:pi[èe]ce\s*)?(?:n[°o]\s*)?P?)(?P<n>\d{1,2})(?P<sep>\s*(?:[—–:.)\-]|\s)\s*)(?P<nom>[^\n]*)$", re.I)
_RENVOI = re.compile(r"(?P<avant>\bpi[èe]ces?\s+(?:adverses?\s+)?(?:n[°os.]*\s*)?)(?P<suite>P?\d{1,2}(?:\s*(?:,|et|à|-)\s*(?:n[°o]\s*)?P?\d{1,2})*)", re.I)


def _dates(texte):
    from .delais135 import dates
    return {d for d, _, _ in dates(texte)}


def _sortes(texte):
    return {i for i, s in enumerate(_SORTES) if re.search(r'\b(?:%s)\b' % s, texte, re.I)}


def _designe(texte, confidentielles, autres):
    """La pièce confidentielle que ces mots désignent sans ambiguïté : même sorte d'écrit et même date ; si une autre pièce répond aux deux, il faut aussi le nom de l'auteur."""
    d, s = _dates(texte), _sortes(texte)
    if not s:
        return None
    for p in confidentielles:
        titre = str(p.get('titre') or '')
        siennes = _dates(titre) or _dates(str(p.get('texte') or '')[:300])
        if d and d & siennes and s & _sortes(titre):
            autre, nom = any(d & _dates(str(a.get('titre') or '')) and s & _sortes(str(a.get('titre') or '')) for a in autres), _expediteur(p)
            if not autre or nom and re.search(r'\b(?:de|par)\b[^.;\n]{0,40}\b%s\b' % re.escape(nom), texte, re.I):
                return p
        if not d and re.search(r"\b(?:du|de la|de notre|de son) cliente?\b[^.;\n]{0,30}\b(?:[àa] (?:son|notre|l[’']) ?(?:avocat|conseil)|au cabinet)\b", texte, re.I):
            return p
    return None


def pieces(texte, dossier, consigne='', corps=True):
    """(texte sans les pièces confidentielles, retraits). Un numéro retiré ne laisse ni trou dans le bordereau ni renvoi vers une autre pièce. ``corps`` : False, le bordereau seulement."""
    from .controles134 import _INTERNE
    ecartees = [p for p in dossier if p.get('reservee') or confiee(p, consigne) or _INTERNE.search(str(p.get('titre') or ''))]
    autres = [p for p in dossier if p not in ecartees and not p.get('ouverte')]
    if not ecartees:
        return texte, []
    lignes, numeros, partis, bordereau = str(texte).split('\n'), {}, [], None
    for i, ligne in enumerate(lignes):
        if re.match(r"^\W*(?:bordereau|liste|inventaire)\b[^\n]{0,60}\bpi[èe]ces\b|^\W*pi[èe]ces (?:jointes|communiqu[ée]es|vers[ée]es)\b", ligne, re.I):
            bordereau = i
        m = _LIGNE_PIECE.match(ligne) if bordereau is not None else None
        if m:
            numeros[i] = int(m['n'])
    fin = len(lignes)
    if bordereau is not None and not corps:      # l'explication demandée par l'avocat suit souvent le bordereau : la liste s'arrête au premier titre, trait, ou paragraphe qui n'est pas une pièce
        vue = False
        for i in range(bordereau + 1, len(lignes)):
            element = bool(re.match(r"^\s*(?:[-*•|]|P?\d{1,2}\s*[—–:.)\-]|\**\s*pi[èe]ce\b)", lignes[i], re.I)) and not re.match(r'^\s*(?:-{3,}|\*{3,})\s*$', lignes[i])
            if lignes[i].strip() and not element and (vue or lignes[i].lstrip().startswith(('#', '---', '***'))):
                fin = i
                break
            vue = vue or element
    numeros = {i: k for i, k in numeros.items() if i < fin}
    retires = {i for i in range(len(lignes)) if bordereau is not None and bordereau < i < fin and _designe(lignes[i], ecartees, autres)}
    if retires:
        partis = [{'passage': ' '.join(lignes[i].split())[:400], 'raison': RAISONS['piece'], 'source': str(_designe(lignes[i], ecartees, autres).get('titre') or '')[:120]} for i in sorted(retires)]
        restants = [n for i, n in sorted(numeros.items()) if i not in retires]
        partants = {numeros[i] for i in retires if i in numeros}
        suivi = sorted(numeros.values()) == list(range(1, len(numeros) + 1))
        neuf = {n: k for k, n in enumerate(restants, 1)} if suivi else {n: n for n in restants}
        gardees = []
        for i, ligne in enumerate(lignes):
            if i in retires:
                continue
            m = _LIGNE_PIECE.match(ligne) if i in numeros else None
            gardees.append(m['tete'] + str(neuf.get(int(m['n']), int(m['n']))) + m['sep'] + m['nom'] if m else _renvois(ligne, partants, neuf))
        texte = re.sub(r'\n{3,}', '\n\n', '\n'.join(gardees))
    # dans le corps : « par courriel du 22 décembre 2026 à son conseil, elle… »
    from .fiabilite135 import _positions, _sans
    enlever = []
    if not corps:
        return texte, partis
    for a, b, phrase in _positions(texte):
        p = _designe(phrase, ecartees, autres)
        if p:
            enlever.append((a, b))
            partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': RAISONS['piece'], 'source': str(p.get('titre') or '')[:120]})
    return (_sans(texte, enlever) if enlever else texte), partis


def _renvois(ligne, partants, neuf):
    def refaire(m):
        nombres = [(x[1], int(x[2])) for x in re.finditer(r'(P?)(\d{1,2})', m['suite'])]
        gardes = [(p, neuf.get(n, n)) for p, n in nombres if n not in partants]
        if len(gardes) == len(nombres):
            return m['avant'] + re.sub(r'\d{1,2}', lambda x: str(neuf.get(int(x[0]), int(x[0]))), m['suite'])
        return m['avant'] + ' et '.join(p + str(n) for p, n in gardes) if gardes else A_COMPLETER % 'pièce à produire'
    return _RENVOI.sub(refaire, ligne) if partants else ligne


# ------------------------------------------------------------------------------------------------ 2. personnes étrangères au contrat
_PERSONNE = re.compile(r"\b(?:M\.|MM\.|Mme|Mlle|Monsieur|Madame)\s+((?:[A-ZÀ-Þ][\w'’\-]+\s*){1,3})")
_INTIME = re.compile(r"\blicenci\w+|\bd[ée]mission\w*|\br[ée]embauch\w+|\bmaladie\b|\bmalade\b|\barr[êe]t de travail\b|\bhospitalis\w+|\bsant[ée]\b|\bhandicap\w*|\benceinte\b|\bgrossesse\b|\bsanction\w*|\bavertissement\b|\bfaute\b|\bcondamn\w+|"
                     r"\bdivorc\w+|\bs[ée]par[ée]e?s?\b|\bdettes?\b|\bsurendett\w+|\binaptitude\b|\binapte\b|\bprud[’']hom\w+", re.I)
_TEXTE_PARTIES = 1800


def personnes(texte, consigne):
    """(texte, retraits) : dans un contrat, la phrase qui dit d'une personne étrangère à l'acte ce qui ne regarde que cette personne."""
    from .fiabilite135 import _positions, _sans, contractuel
    if not contractuel(consigne):
        return texte, []
    tete = re.split(r"^\W*(?:article|titre|clause)\b|^\W*(?:1|I)[.)]\s", texte[:_TEXTE_PARTIES], maxsplit=1, flags=re.I | re.M)[0]
    connus = '%s\n%s' % (consigne, ' '.join(x for _, _, x in _positions(tete) if not _INTIME.search(x)))      # être nommé dans l'exposé ne fait pas de quelqu'un une partie
    signataires = ' '.join(re.findall(r"\b(?:repr[ée]sent\w+|g[ée]rante?|pr[ée]sidente?|directeur|directrice|mandataire|notaire|avocate?)\b[^.;\n]{0,80}", texte, flags=re.I))
    enlever, partis = [], []
    for a, b, phrase in _positions(texte):
        if not _INTIME.search(phrase) or re.search(r'\bremplac\w+', phrase, re.I):      # le salarié remplacé doit être nommé (L1242-12)
            continue
        noms = [m[1].split()[-1] for m in _PERSONNE.finditer(phrase)]
        if any(n not in connus and n not in signataires for n in noms):
            enlever.append((a, b))
            partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': RAISONS['personne'], 'source': ''})
    return (_sans(texte, enlever) if enlever else texte), partis


# ------------------------------------------------------------------------------------------------ 3. remarques à l'avocat
_A_QUI = r"(?:[àa]|aupr[èe]s de|par|avec) (?:l[’']avocate?|notre cliente?|votre cliente?|le client|la cliente)"
_DEMANDER = r"(?:[àa]|devant [êe]tre|reste [àa]) (?:demand|confirm|v[ée]rifi|valid|chiffr|arbitr|pr[ée]cis|fix)\w+"
_DANS_BLANC = re.compile(r"(\[À COMPL[ÉE]TER : [^\]\n]*?),?\s*(?:chiffr[ée]e?s? )?%s(?: %s)?(?: et non [àa] inventer)?[^\]\n]*\]" % (_DEMANDER, _A_QUI), re.I)
# « [À COMPLÉTER : montant, non chiffré dans les pièces] » : le blanc dit ce qui manque, pas l'état de notre dossier
_QUEUE_BLANC = re.compile(r"(\[À COMPL[ÉE]TER : [^\]\n]{3,}?)\s*[,;:—–-]\s*(?:\b(?:non|aucune?|si)\b)[^\]\n]*\b(?:pi[èe]ces|dossier|texte lu)\b[^\]\n]*\]", re.I)
# « [montant à chiffrer par l'avocat, à vérifier] » : un blanc écrit autrement ; le reste de la phrase, souvent une demande, est juste
_BLANC_LIBRE = re.compile(r"\[(?!À COMPL[ÉE]TER)(?=[^\]\n]*%s(?: %s)?)[^\]\n]*\]" % (_DEMANDER, _A_QUI), re.I)
_CONSTAT, _A_FAIRE = re.compile(r"\[À V[ÉE]RIFIER : "), re.compile(r"%s|%s" % (_DEMANDER, _A_QUI), re.I)
_DEMANDE = re.compile(r"^\W*(?:(?:\d+[.)]|[a-z][.)])\s*)?(?:de )?(?:condamner|d[ée]bouter|juger|dire|ordonner|fixer|constater|prononcer|rejeter|d[ée]clarer|allouer)\b|\b(?:demande|sollicite|r[ée]clame|condamnation)\b", re.I)
# « il n'est pas établi dans les pièces que l'absence ait désorganisé le magasin » : un argument ; seule la mention de notre dossier part
_PAS_ETABLI = re.compile(r"(\bil n[’']est pas (?:[ée]tabli|d[ée]montr[ée]|prouv[ée]|justifi[ée])) (?:dans les pi[èe]ces(?: (?:du dossier|fournies|lues|jointes))?|au dossier|dans (?:le|notre) dossier)(?= qu)", re.I)
_APPOSEE = re.compile(r",\s*(?P<quoi>montant|somme|date|dur[ée]e|taux|nom|adresse|point)?\s*%s %s[^,;.\n\]]*,?" % (_DEMANDER, _A_QUI), re.I)
_PHRASE_INTERNE = re.compile(
    # l'état de notre dossier, écrit au destinataire ; « aucun décompte n'est fourni par le bailleur » est un argument, il reste
    r"^\W*aucune?\b(?:(?!\bpar (?:la|le|les|l[’'])\b)[^.\n]){0,120}?\b(?:signal|mentionn|indiqu|renseign|pr[ée]cis|[ée]tabli)\w*(?: \w+)? (?:dans les pi[èe]ces|dans (?:le|notre) dossier|au dossier)\b"
    r"|^\W*il n[’']est fait [ée]tat d[^.\n]{0,100}\b(?:dans les pi[èe]ces|dans (?:le|notre) dossier|au dossier)\b"
    r"|^\W*(?:aucune? [ée]criture|(?:les )?derni[èe]res [ée]critures)\b[^.\n]{0,80}\b(?:fourni|communiqu|joint)\w*[^.\n]{0,20}\bdossier\b|"
    r"^\W*avant (?:l[’']assignation|la d[ée]livrance|l[’']audience|tout(?:e)? (?:d[ée]p[ôo]t|signature|envoi|saisine|notification)|(?:de |le )?d[ée]p(?:oser|[ôo]t)|signature|envoi)\b[^,\n]{0,40}, (?:il (?:faut|faudra|convient de) )?"
    r"(?:organiser|v[ée]rifier|prouver|compl[ée]ter|joindre|demander|obtenir|recueillir|produire|chiffrer|confirmer|r[ée]unir|faire|s[’']assurer)\b"
    r"|\blaiss[ée]e?s? (?:sans r[ée]ponse|en blanc|en suspens|ouverte?s?)\b[^.\n]{0,40}\b(?:faute|dans l[’']attente|[àa] d[ée]faut)\b|\bnon [àa] inventer\b|\br[ée]serves? (?:pr[ée]alables? )?du cabinet\b"
    r"|\bl[’']avocate? (?:devra|doit|v[ée]rifiera|compl[ée]tera|choisira|confirmera)\b|\b%s %s\b" % (_DEMANDER, _A_QUI), re.I)


def _quoi(passage):
    m = re.search(r"\b(montant|somme|date|dur[ée]e|taux|nom|adresse)\b", passage, re.I)
    return m[1].lower() if m else 'montant' if re.search(r'chiffr', passage, re.I) else 'point à préciser'


def remarques(texte, consigne=''):
    """(texte, retraits). Dans un blanc ou une apposition, seule la remarque part ; une phrase entière écrite pour l'avocat lui est rendue à part."""
    from .fiabilite135 import _positions, _sans
    if re.search(r'\bhonoraires\b', str(consigne), re.I):      # la convention d'honoraires dit ce que l'avocat devra faire
        return texte, []
    texte = _DANS_BLANC.sub(lambda m: m[1].rstrip(' ,') + ']', texte)
    texte = _PAS_ETABLI.sub(r'\1', texte)
    # « [À VÉRIFIER : 24/01234] » : la marque du logiciel lui-même ; l'effacer ferait perdre la donnée relevée
    texte = _BLANC_LIBRE.sub(lambda m: m[0] if _CONSTAT.match(m[0]) and not _A_FAIRE.search(m[0][13:]) else A_COMPLETER % (_quoi(m[0]) if len(m[0]) < 160 else 'point à préciser'), texte)
    texte = _QUEUE_BLANC.sub(lambda m: m[1].rstrip(' ,;:—–-') + ']', texte)
    partis = []

    def blanc(m):
        partis.append({'passage': ' '.join(m[0].split()).strip(' ,')[:400], 'raison': RAISONS['remarque'], 'source': ''})
        return ' ' + A_COMPLETER % _quoi(m[0]) + (',' if m[0].endswith(',') else '')
    texte = _APPOSEE.sub(blanc, texte)
    enlever = []
    for a, b, phrase in _positions(texte):
        if _PHRASE_INTERNE.search(re.sub(r'\[À COMPL[ÉE]TER[^\]]*\]', ' ', phrase).replace('*', '')):
            if _DEMANDE.search(phrase):      # une demande ne disparaît jamais avec la remarque qu'elle porte : elle est signalée, l'avocat la reprend
                partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': RAISONS['remarque'], 'source': '', 'reste': True})
                continue
            enlever.append((a, b))
            partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': RAISONS['remarque'], 'source': ''})
    return (_sans(texte, enlever) if enlever else texte), partis


def controler(texte, dossier, consigne):
    """(texte qui peut sortir, retraits)."""
    from .controles134 import _NOTE_DEMANDEE
    from .fiabilite135 import pour_le_client
    if _NOTE_DEMANDEE.search(str(consigne)):      # une note séparée est demandée dans le même travail : elle parle à l'avocat, et de tout ; mais le bordereau, lui, part avec l'acte
        return (texte, []) if pour_le_client(consigne) else pieces(texte, dossier, consigne, corps=False)
    out, au_client = [], pour_le_client(consigne)
    for etape in (lambda t: (t, []) if au_client else pieces(t, dossier, consigne), lambda t: personnes(t, consigne), lambda t: remarques(t, consigne)):
        texte, partis = etape(texte)
        out += partis
    return texte, out

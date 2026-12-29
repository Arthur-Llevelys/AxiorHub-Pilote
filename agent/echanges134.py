"""5.6.134 : ce que les agents d'une équipe se transmettent.

Chaque note est rangée sous les mêmes rubriques : faits prouvés, faits affirmés sans preuve, règles, arguments, contradictions, questions ouvertes, recommandations. L'IA écrit librement sous
ces titres ; le programme range et vérifie. Un « fait prouvé » dont la date ou la somme n'est pas dans la pièce indiquée, ou qui n'indique aucune pièce, quitte la rubrique des faits prouvés :
le Rédacteur ne le reçoit plus comme acquis.

La mémoire de travail de l'équipe réunit les notes par nature. Elle vit avec ce travail, jamais dans la mémoire du dossier : rien n'y entre sans l'avocat.
"""
from __future__ import annotations

import re

# (clé, titre demandé à l'IA et montré à l'avocat, ce qu'on y met, titres voisins que les modèles écrivent)
RUBRIQUES = (
    ('fait', 'Faits prouvés', 'un fait, une date ou une somme par ligne, avec le repère de sa pièce', r'faits? (?:prouv|[ée]tabli|constant|certain)|dates? et (?:les )?montants?|montants? et (?:les )?dates?|chronologie|clauses?'),
    ('allegue', 'Affirmé sans preuve', 'ce qu’une partie dit sans pièce qui le prouve ; dis laquelle', r'affirm|all[ée]gu|all[ée]gation|non (?:prouv|d[ée]montr)'),
    ('regle', 'Règles', 'la règle exacte, sa condition, le repère D du texte lu', r'r[èe]gles?|textes?\b|droit applicable|fondements?|r[ée]f[ée]rences?'),
    ('argument', 'Arguments', 'un raisonnement utile, avec le fait et la règle qui le portent', r'arguments?|objections?|moyens?|analyse|points? (?:forts?|faibles?)|discussion'),
    ('contradiction', 'Contradictions', 'deux pièces, ou deux affirmations, qui ne s’accordent pas', r'contradiction|incoh[ée]rence|divergence'),
    ('question', 'À établir', 'ce qui manque ou reste sans réponse', r'[àa] [ée]tablir|questions?|manqu|absent|(?:pi[èe]ces?|informations?|[ée]l[ée]ments?) (?:manquant|[àa] )|[àa] v[ée]rifier|incertitude'),
    ('conseil', 'Recommandations', 'ce que tu conseilles d’écrire ou de demander', r'recommand|conseil|pr[ée]conisation|[àa] [ée]crire|strat[ée]gie|r[ée]ponses? possibles?'),
)
TITRES = {k: titre for k, titre, _, _ in RUBRIQUES}
# Quand la place manque, ce qui décide passe avant le reste
PRIORITE = ('fait', 'contradiction', 'allegue', 'question', 'regle', 'argument', 'conseil')
_MOTIFS = {k: re.compile(r'\A(?:les? |des? )?(?:%s)' % motif, re.I) for k, _, _, motif in RUBRIQUES}
# « Affirmations non prouvées » avant « prouvés », « Pièces manquantes » avant « Pièces » : l'ordre de lecture compte
_ORDRE = ('allegue', 'contradiction', 'question', 'fait', 'regle', 'conseil', 'argument')
_TITRE = re.compile(r'\A\s*(?:#{1,6}\s*|\*\*\s*|(?:\d{1,2}|[A-Z]|[IVX]{1,4})[.)]\s*)*(?P<t>[^\n:*#]{3,70}?)\s*(?:\*\*)?\s*:?\s*(?:\*\*)?\s*\Z')
_PUCE = re.compile(r'\A\s*(?:[-•–]|\*(?!\*)|\d{1,2}[.)])\s+')
_REPERE = re.compile(r'\b(P\d{1,3})\b')
_FORMULE = re.compile(r'\A\s*(?:voici|bonjour|cher conf|bien confraternellement|en r[ée]sum[ée])\b', re.I)
MAX_LIGNES = 40


def consigne():
    return ('Range ta note sous ces titres, dans cet ordre ; laisse de côté ceux qui n’ont rien. Une puce par point.\n'
            + '\n'.join('**%s** : %s.' % (titre, quoi) for _, titre, quoi, _ in RUBRIQUES))


def _rubrique(titre):
    return next((k for k in _ORDRE if _MOTIFS[k].search(titre.strip())), '')


def lire(note):
    """{rubrique: [lignes]} ; {} si la note n'est pas rangée : elle est alors transmise telle quelle, comme avant."""
    out, cle, perdues = {}, '', 0
    for ligne in str(note or '').split('\n'):
        if not ligne.strip() or re.fullmatch(r'\W+', ligne):
            continue
        titre = None if _PUCE.match(ligne) else _TITRE.match(ligne)
        k = _rubrique(titre['t']) if titre else ''
        if k:
            cle = k
            continue
        propre = ' '.join(_PUCE.sub('', ligne).replace('**', '').split())
        if re.fullmatch(r'(?:n[ée]ant|aucune?s?|rien)\b.{0,40}', propre, re.I):
            continue
        if cle:
            out.setdefault(cle, []).append(propre)
        elif not _FORMULE.match(propre):
            perdues += 1
    return out if out and perdues <= 2 else {}      # deux phrases d'introduction, pas une note entière hors rubrique


def _dans_la_piece(ligne, pieces):
    """'' si dates et sommes de la ligne figurent dans l'une des pièces qu'elle indique ; sinon, ce qui ne va pas."""
    from .travail133 import citations_absentes, faits_absents
    par = {p['id']: p for p in pieces}
    citees = [par[r] for r in dict.fromkeys(_REPERE.findall(ligne)) if r in par]
    if not citees:
        return 'aucune pièce lue indiquée'
    nu = _REPERE.sub('', ligne)
    absents = [brut for sorte, brut in faits_absents(nu, ' '.join(p['titre'] + ' ' + p['texte'] for p in citees)) if sorte != 'article']
    if absents:
        return '« %s » ne figure pas dans %s' % (absents[0], ', '.join(p['id'] for p in citees))
    return 'passage recopié introuvable' if citations_absentes(nu, citees) else ''


def _lue_a_la_source(ligne, pieces):
    """'' si chaque texte ou décision de la ligne a été lu à la source ; sinon, lequel ne l'a pas été."""
    from .citations134 import non_lues
    manque = non_lues(ligne if ligne.rstrip()[-1:] in '.;!?' else ligne + '.', [p for p in pieces if p['id'][:1] == 'D'])
    return 'texte non lu à la source : %s' % manque[0]['brut'] if manque else ''


def verifier(releve, pieces, outils=False):
    """(relevé, [(point, motif)]). Un fait mal prouvé ou une règle non lue reste transmis, mais sous « À établir », avec le motif. ``outils`` : un fait peut venir d'un outil, sans pièce."""
    if not releve:
        return releve, []
    out, dits = {k: list(v) for k, v in releve.items()}, []
    for k, controle in (('fait', _dans_la_piece), ('regle', _lue_a_la_source)):
        out[k] = []
        for ligne in dict.fromkeys(releve.get(k) or ()):
            motif = '' if outils and k == 'fait' and not _REPERE.search(ligne) else controle(ligne, pieces)
            if motif:
                out.setdefault('question', []).append('%s (à vérifier : %s)' % (ligne, motif))
                dits.append((ligne, motif))
            else:
                out[k].append(ligne)
    return {k: v[:MAX_LIGNES] for k, v in out.items() if v}, dits


def texte(releve):
    """La note rangée, telle que l'avocat et les agents suivants la lisent."""
    return '\n\n'.join('%s :\n%s' % (titre, '\n'.join('- ' + x for x in releve[k])) for k, titre, _, _ in RUBRIQUES if releve.get(k))


def _cle(ligne):
    return re.sub(r'[\W_]+', ' ', ligne).strip().casefold()


def memoire(notes, limite):
    """(texte, nombre de points laissés) : la mémoire de travail commune, [(nom de l'agent, relevé)] réunis par nature, sans doublon. Si la place manque, ce qui décide est gardé, et rien
    n'est coupé au milieu."""
    vues, gardees, reste, oubliees = set(), {}, limite - 40 * len(RUBRIQUES), 0
    for k in PRIORITE:
        for nom, releve in notes:
            for ligne in releve.get(k) or ():
                if _cle(ligne) in vues:
                    continue
                vues.add(_cle(ligne))
                dite = '- %s [%s]' % (ligne, nom)
                if len(dite) + 1 > reste:
                    oubliees += 1
                    continue
                reste -= len(dite) + 1
                gardees.setdefault(k, []).append(dite)
    return '\n\n'.join('%s :\n%s' % (TITRES[k], '\n'.join(gardees[k])) for k, _, _, _ in RUBRIQUES if k in gardees), oubliees

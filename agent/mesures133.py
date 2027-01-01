"""5.6.133 (HV-3) : quelle IA locale réussit le mieux chaque type de travail, d'après nos mesures sur des dossiers fictifs.

Les chiffres viennent de ``data/mesures133.json`` (banc ``bench/public56133``, moitié « vérification », jamais utilisée pour régler le logiciel).
Un modèle non mesuré n'est ni conseillé ni déconseillé. AxiorHub propose ; il ne change jamais d'IA tout seul."""
from html import escape as e
import json
from pathlib import Path
import re

FICHIER = Path(__file__).resolve().parent / 'data' / 'mesures133.json'
GENRES = {'question': 'Répondre à une question sur les pièces', 'acte': 'Rédiger un courrier ou un acte', 'revision': 'Relire un contrat', 'resume': 'Résumer un dossier',
          'chronologie': 'Établir une chronologie', 'extraction': 'Relever des informations', 'regle': 'Appliquer une règle à des faits'}
ECART = .10            # en dessous, deux IA sont tenues pour équivalentes (20 à 50 critères par genre : un écart plus faible tient au hasard)
_MOTIFS = (('chronologie', r'\bchronologi|\bfrise\b'), ('revision', r'\b(?:relis|relire|relecture|r[ée]vis\w+|analyse[rz]?)\b.{0,40}\b(?:contrat|bail|clauses?|accord|cgv|conditions)'),
           ('resume', r'\br[ée]sum|\bsynth[èe]s|\bfai[st]\s+le\s+point|\bnote\s+de\s+synth'), ('extraction', r'\brel[èe]ve|\bextrai|\bliste[rz]?\b|\btableau\b|\brecense|\bfiche\b'))


def donnees():
    try:
        return json.loads(FICHIER.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


# un écrit qui part, même sans le mot « lettre » : « prépare le courriel », « écris à notre client »
_ECRIT = re.compile(r"\b(?:r[ée]dig|pr[ée]par|[ée]cri[srtv])\w*\b[^.?!\n]{0,60}\b(?:courriels?|e-?mails?)\b|\b[ée]cri(?:s|re|vez)(?:-lui\b|\s+(?:à|au|aux)\s+(?:notre|nos|mon|ma|mes|la|l['’]|M\.|Mme|Me\b|Ma[îi]tre|client|confr[èe]re|b[âa]tonnier|greffe|juge|bailleur))", re.I)


def genre(question):
    from .navigation133 import type_document
    q = str(question or '')
    for nom, motif in _MOTIFS:
        if re.search(motif, q, re.I):
            return nom
    from .travaux135 import ecrit_demande      # 5.6.135 : « prépare le procès-verbal », « Lettre à Me X : … », « mets en demeure »
    return 'acte' if type_document(q) or _ECRIT.search(q) or ecrit_demande(q) else 'question'


def part(modele, nom_genre=''):
    """Part des critères réussis (0 à 1) pour ce type de travail, ou pour l'ensemble ; None si rien n'est mesuré."""
    g = (modele.get('genres') or {}).get(nom_genre) if nom_genre else modele.get('total')
    return g[0] / g[1] if g and g[1] else None


def mesure(nom):
    from .ia_locale56108 import correspond
    return next((m for m in donnees().get('modeles') or [] if correspond(str(nom or ''), m['nom'])), None)


def conseil(actuel, installes, question):
    """(modèle installé qui fait mieux, sa part, part de l'actuel) ou None."""
    g, ici = genre(question), mesure(actuel)
    if not ici or part(ici, g) is None:
        return None
    autres = [(part(m, g), nom) for nom in installes for m in [mesure(nom)] if m and m['nom'] != ici['nom'] and part(m, g) is not None]
    # 5.6.134 (J134-13) : une erreur grave de plus écarte une IA, quel que soit son pourcentage
    autres = [x for x in autres if x[1] is not None and not _plus_de_graves(mesure(x[1]), ici)]
    mieux = max(autres, default=None)
    return (mieux[1], mieux[0], part(ici, g)) if mieux and mieux[0] >= part(ici, g) + ECART else None


def _plus_de_graves(autre, ici):
    """Part des travaux avec une erreur grave (nom inventé, contresens, secret révélé, calcul faux qui change le résultat) ; non relevée : aucune conclusion."""
    a, b = autre.get('graves'), ici.get('graves')
    return bool(a and b) and a[0] * b[1] > b[0] * a[1]


def tableau_html():
    d = donnees()
    modeles = d.get('modeles') or []
    if not modeles:
        return ''

    def case(m, g):
        p = part(m, g)
        meilleurs = [part(x, g) for x in modeles if part(x, g) is not None]
        texte = '—' if p is None else '%d %%' % round(100 * p)
        return '<td>%s</td>' % ('<strong>%s</strong>' % texte if p is not None and p >= max(meilleurs) - 1e-9 else texte)
    lignes = ''.join('<tr><th scope="row">%s</th>%s</tr>' % (e(l), ''.join(case(m, g) for m in modeles)) for g, l in GENRES.items())
    lignes += '<tr><th scope="row">Ensemble</th>%s</tr>' % ''.join(case(m, '') for m in modeles)
    lignes += '<tr><th scope="row">Durée moyenne d’un travail</th>%s</tr>' % ''.join('<td>%s</td>' % (('%d min %02d s' % divmod(int(m['duree_s']), 60)) if m.get('duree_s') else '—') for m in modeles)
    if any(m.get('graves') for m in modeles):
        lignes += '<tr><th scope="row">Travaux avec une erreur grave</th>%s</tr>' % ''.join('<td>%s</td>' % ('%d sur %d' % tuple(m['graves']) if m.get('graves') else '—') for m in modeles)
    return ('<details class="m133"><summary>Quelle IA pour quel travail ? Nos mesures</summary><div class="table-scroll"><table class="ax-table" data-m133><thead><tr>'
            '<th scope="col">Travail</th>%s</tr></thead><tbody>%s</tbody></table></div>'
            '<p class="ax-muted">Part des points attendus réussis, sur des dossiers fictifs jamais utilisés pour régler AxiorHub.</p>'
            '<p class="ax-muted">Peu de travaux par type : quelques points d’écart ne veulent rien dire. Le résultat reste à relire.</p></details>') % (
        ''.join('<th scope="col" translate="no">%s</th>' % e(m['nom']) for m in modeles), lignes)

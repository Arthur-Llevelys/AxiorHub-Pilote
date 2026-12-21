"""5.6.128 (P10) : décision lue par zones — exposé du litige, moyens, motivation, dispositif — et citation attribuée à la juridiction.

Décision de l'avocat (cahier 5.6.128, P10, 20 décembre 2026 ; idée tirée d'arretiste-judiciaire, réécrite) :

- **zones** : Judilibre fournit, pour chaque décision, les positions de ses zones (``zones`` : introduction, expose, moyens, motivations,
  dispositif, annexes) ; elles sont gardées telles quelles (bornées au texte). Pour une autre source, le CODE découpe le texte d'après les
  intitulés habituels (« Faits et procédure », « Examen du moyen », « Réponse de la Cour », « Motifs de la décision », « PAR CES
  MOTIFS ») ; aucun intitulé reconnu : pas de zones (rien n'est deviné) ;
- **contrôle** : dans un texte produit, une citation entre guillemets écrite près d'une décision citée (phrase de la référence et la
  suivante) et présentée comme la position de la juridiction (« la Cour juge que », « la cour d'appel a retenu »…) est cherchée dans le
  texte de la décision (``paliers56128.ancrer_palier``). Tirée d'un moyen, de l'exposé du litige ou de l'en-tête : constat « [à vérifier]
  la citation « … » attribuée à la juridiction provient des moyens, pas de la motivation ». Introuvable dans la décision : constat aussi.
  Jamais bloquant (règle de la 5.6.126).
"""
import re

from . import paliers56128 as P

ZONES = ('introduction', 'expose', 'moyens', 'motivations', 'dispositif', 'annexes')
LIBELLES = {'introduction': 'En-tête', 'expose': 'Exposé du litige', 'moyens': 'Moyens', 'motivations': 'Motivation',
            'dispositif': 'Dispositif', 'annexes': 'Annexes'}
PROVENANCE = {'introduction': 'de l’en-tête', 'expose': 'de l’exposé du litige', 'moyens': 'des moyens', 'annexes': 'des annexes'}
HORS_MOTIVATION = tuple(PROVENANCE)
TEXTE_MAX = 200_000
CITATION_COURT = 90

_REPERES = (
    ('expose', r'(?:FAITS\s+ET\s+PROC[ÉE]DURE|Faits\s+et\s+proc[ée]dure|EXPOS[ÉE]\s+DU\s+LITIGE|Expos[ée]\s+du\s+litige)'),
    ('moyens', r'(?:Examen\s+du\s+(?:premier\s+|second\s+|deuxi[èe]me\s+|troisi[èe]me\s+)?moyen|[ÉE]nonc[ée]\s+du\s+moyen|MOYENS?\s+DES\s+PARTIES|'
               r'Moyens?\s+des\s+parties|Moyens?\s+annex[ée]s?|MOYENS?\s+ANNEX[ÉE]S?)'),
    ('motivations', r'(?:R[ée]ponse\s+de\s+la\s+Cour|MOTIFS\s+DE\s+LA\s+D[ÉE]CISION|Motifs\s+de\s+la\s+d[ée]cision|MOTIVATION|SUR\s+CE)'),
    ('dispositif', r'(?:PAR\s+CES\s+MOTIFS|DISPOSITIF)'),
)
_INTITULE = re.compile(r'^[ \t]*(?:%s)\b' % '|'.join('(?P<%s>%s)' % (z, r) for z, r in _REPERES), re.MULTILINE)
ATTRIBUTION = re.compile(r"\b(?:la\s+(?:Cour(?:\s+de\s+cassation)?|Haute\s+juridiction|chambre|cour\s+d['’]appel|juridiction|Cour\s+d['’]appel)|"
                         r"le\s+(?:Conseil\s+d['’][ÉE]tat|Conseil\s+constitutionnel|tribunal|juge)|les\s+juges)\b[^.«“\"]{0,80}?\b"
                         r"(?:juge|a\s+jug[ée]|d[ée]cide|a\s+d[ée]cid[ée]|retient|a\s+retenu|[ée]nonce|a\s+[ée]nonc[ée]|rappelle|a\s+rappel[ée]|affirme|"
                         r"consid[èe]re|a\s+consid[ée]r[ée]|estime|a\s+estim[ée]|pr[ée]cise|a\s+pr[ée]cis[ée]|pose|censure|approuve|souligne)\b",
                         re.IGNORECASE)
CITATION = re.compile(r'«\s*(?P<a>[^»]{12,1500}?)\s*»|“(?P<b>[^”]{12,1500})”|"(?P<c>[^"\n]{12,1500})"')


def zones_judilibre(donnees, longueur):
    """Zones fournies par Judilibre (``{'motivations': [{'start', 'end'}], …}``) : ``[{'zone', 'libelle', 'debut', 'fin'}]`` triées, bornées au
    texte ; une entrée malformée est ignorée."""
    z = donnees.get('zones') if isinstance(donnees, dict) else None
    out = []
    if isinstance(z, dict):
        for nom, morceaux in z.items():
            if nom not in ZONES or not isinstance(morceaux, list):
                continue
            for m in morceaux:
                a, b = (m.get('start'), m.get('end')) if isinstance(m, dict) else (None, None)
                if isinstance(a, int) and isinstance(b, int) and not isinstance(a, bool) and 0 <= a < b and a < longueur:
                    out.append({'zone': nom, 'libelle': LIBELLES[nom], 'debut': a, 'fin': min(b, longueur)})
    return sorted(out, key=lambda x: x['debut'])


def decouper(texte):
    """Zones d'un texte sans zones fournies, d'après ses intitulés ; ``[]`` si aucun intitulé n'est reconnu. Le texte avant le premier
    intitulé est l'en-tête ; chaque zone court jusqu'à l'intitulé suivant."""
    texte = str(texte or '')
    reperes = [(m.start(), next(k for k, v in m.groupdict().items() if v)) for m in _INTITULE.finditer(texte)]
    if not reperes:
        return []
    out = [{'zone': 'introduction', 'libelle': LIBELLES['introduction'], 'debut': 0, 'fin': reperes[0][0]}] if reperes[0][0] > 0 else []
    for i, (debut, zone) in enumerate(reperes):
        fin = reperes[i + 1][0] if i + 1 < len(reperes) else len(texte)
        if fin <= debut:
            continue
        if out and out[-1]['zone'] == zone and out[-1]['fin'] == debut:   # « Examen du moyen » puis « Énoncé du moyen » : une seule zone
            out[-1]['fin'] = fin
        else:
            out.append({'zone': zone, 'libelle': LIBELLES[zone], 'debut': debut, 'fin': fin})
    return out


def zones_de(donnees, texte):
    """Zones de Judilibre si elles existent, sinon découpage par intitulés."""
    return zones_judilibre(donnees, len(str(texte or ''))) or decouper(texte)


def zone_de(zones, position):
    for z in zones or ():
        if z['debut'] <= position < z['fin']:
            return z['zone']
    return ''


def par_zones(texte, zones, limite=12000):
    """Texte d'une décision rangé par zones, pour l'outil « Lire une décision » : ``[{'zone', 'libelle', 'texte'}]`` (chaque zone bornée)."""
    texte = str(texte or '')
    return [{'zone': z['zone'], 'libelle': z['libelle'], 'texte': texte[z['debut']:z['fin']].strip()[:limite]} for z in zones]


def _court(s):
    s = re.sub(r'\s+', ' ', s).strip()
    return s if len(s) <= CITATION_COURT else s[:CITATION_COURT - 1].rstrip() + '…'


def controler(texte, resultats):
    """Constats ``[{'reference', 'citation', 'zone', 'message'}]`` pour les citations attribuées à la juridiction qui viennent d'une autre
    zone que la motivation ou le dispositif, ou qui sont introuvables dans la décision. ``resultats`` : sortie de
    ``textes_verifies56126.verifier`` (positions, ``texte_decision`` et ``zones`` des décisions relues)."""
    from .chiffres56128 import _phrases
    texte = str(texte or '')
    decisions = [r for r in resultats if r.get('type') == 'decision' and r.get('texte_decision')]
    if not decisions:
        return []
    phrases = _phrases(texte)
    constats, vues = [], set()
    for r in decisions:
        i = next((k for k, (a, b) in enumerate(phrases) if a <= r['debut'] < b), len(phrases) - 1)
        a, b = phrases[max(0, i - 1)][0], phrases[min(i + 1, len(phrases) - 1)][1]
        for m in CITATION.finditer(texte, a, b):
            cite = m.group('a') or m.group('b') or m.group('c') or ''
            avant = texte[max(a, m.start() - 200):m.start()]
            if not ATTRIBUTION.search(avant) or (m.start(), r['cle']) in vues:
                continue
            vues.add((m.start(), r['cle']))
            anc = P.ancrer_palier(r['texte_decision'], cite)
            if not anc:
                constats.append({'reference': r['brut'], 'citation': _court(cite), 'zone': '',
                                 'message': '[à vérifier] la citation « %s » attribuée à la juridiction n’a pas été retrouvée dans la décision %s'
                                            % (_court(cite), r['brut'])})
                continue
            zone = zone_de(r.get('zones') or [], anc['debut'])
            if zone in HORS_MOTIVATION:
                constats.append({'reference': r['brut'], 'citation': _court(cite), 'zone': zone,
                                 'message': '[à vérifier] la citation « %s » attribuée à la juridiction provient %s, pas de la motivation (%s)'
                                            % (_court(cite), PROVENANCE[zone], r['brut'])})
    return constats

"""5.6.135 : la contradiction qu'un procès-verbal porte sur lui-même, vue par le programme et non par l'IA.

Un procès-verbal ne peut ni approuver ce que le vote a rejeté, ni compter un délai de dépôt depuis une approbation qui n'a pas eu lieu."""
import re

_RESOLUTION = re.compile(r"^\W*(?:(?:premi[èe]re|deuxi[èe]me|seconde|troisi[èe]me|quatri[èe]me|cinqui[èe]me|sixi[èe]me|septi[èe]me|huiti[èe]me|neuvi[èe]me|dixi[èe]me|derni[èe]re|unique) r[ée]solution|r[ée]solution (?:n[°o] ?)?(?:\d+|unique))\b[^\n]*$", re.I | re.M)
_REJETEE = re.compile(r"\br[ée]solution\b[^.\n]{0,60}\b(?:n[’']est (?:donc )?pas (?:adopt|approuv|vot)[ée]e|n[’']a (?:donc )?pas [ée]t[ée] (?:adopt|approuv|vot)[ée]e|(?:est|a [ée]t[ée]) (?:donc )?rejet[ée]e)|"
                      r"\bmajorit[ée]\b[^.\n]{0,90}\bn(?:[’']est|[’']a|[’'][ée]tant|[’']ayant) (?:donc )?pas (?:[ée]t[ée] )?(?:atteinte|r[ée]unie|obtenue)", re.I)
_DECIDE = re.compile(r"\b(?:l[’']assembl[ée]e|elle|les associ[ée]s)\b(?:[^.;:\n]{0,120}?,)? ?(?:\bg[ée]n[ée]rale\b )?((?:approuve|d[ée]cide|affecte|nomme|autorise|distribue)(?:nt)?|donne(?:nt)? quitus)\b", re.I)
_PROPOSE = re.compile(r"\b(?:projet de r[ée]solution|r[ée]solution (?:propos|soumis)|texte (?:propos|soumis)|(?:est|[ée]tait|il est) (?:propos|soumis)|propose (?:d|de)\b|texte de la r[ée]solution)", re.I)
_COMPTES = re.compile(r"\bapprobation des comptes|approu\w+ les comptes|\bcomptes\b", re.I)
_DEPOT = re.compile(r"[^.\n]*\bd[ée]p[ôo]t\b[^.\n]*\bapprobation\b[^.\n]*(?:\bsoit\b|\bavant le\b|\bau plus tard\b)[^.\n]*", re.I)


def votes_contredits(texte):
    """[(sorte, passage, '')] : « vote », une résolution rejetée mais écrite comme décidée ; « depot », un délai compté depuis une approbation refusée."""
    texte, out, refuses = str(texte or ''), [], False
    titres = list(_RESOLUTION.finditer(texte))
    for i, m in enumerate(titres):
        corps = texte[m.end():titres[i + 1].start() if i + 1 < len(titres) else len(texte)]
        if not _REJETEE.search(corps):
            continue
        refuses = refuses or bool(_COMPTES.search(m[0] + corps[:400]) and re.search(r'\bapprou', m[0] + corps, re.I))
        decide = _DECIDE.search(corps)
        if decide and not _PROPOSE.search(corps[:decide.start() + 40]):
            out.append(('vote', ' '.join(m[0].strip(' #*').split())[:120], ''))
    if refuses:
        out += [('depot', ' '.join(x[0].split())[:200], '') for x in _DEPOT.finditer(texte)][:1]
    return out


# ------------------------------------------------------------------------------------------------ heures
_H = r'(\d{1,2}) ?h(?:eures?)?(?: ?([0-5]\d))?(?!\w)'
_PLAGE = re.compile(_H + r' (?:à|et|jusqu.à) ' + _H)
_COUPURE = re.compile(r'\b(?:interruption|coupure|pause)\b((?:(?!interruption|coupure|pause)[^.;]){0,60}?)\b' + _H, re.I)


def _minutes(h, m):
    return int(h) * 60 + int(m or 0)


def heures_fausses(texte):
    """[(passage, durée juste)] : une interruption dite de 2 h 30 entre 12 h 30 et 14 h. L'IA lit mal les heures, et bâtit ensuite une règle sur ce chiffre."""
    out = []
    for phrase in re.split(r'(?<=[.;])\s|\n', re.sub(r'[\u00a0\u202f]', ' ', str(texte or ''))):
        c = _COUPURE.search(phrase)
        if not c or re.search(r'sup[ée]rieure|inf[ée]rieure|maxim|minim|au plus|au moins|plus de|moins de|entre|à partir|d[ée]passe|exc[èe]de', c[1], re.I):
            continue
        dite, plages = _minutes(c[2], c[3]), [(_minutes(*p[:2]), _minutes(*p[2:])) for p in _PLAGE.findall(phrase)]
        plages = [p for p in plages if p[1] > p[0]]
        juste = min(plages[0][1] - plages[0][0], dite) if len(plages) == 1 else plages[1][0] - plages[0][1] if len(plages) == 2 else 0
        if juste > 0 and dite != juste:      # une seule plage : la pause peut être au milieu, elle ne peut pas être plus longue
            out.append((phrase[c.start():c.end()], '%d h' % (juste // 60) + (' %02d' % (juste % 60) if juste % 60 else '') if juste >= 60 else '%d minutes' % juste))
    return out

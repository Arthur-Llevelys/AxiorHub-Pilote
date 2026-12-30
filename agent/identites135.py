"""5.6.135 — un nom de famille que le dossier ne donne pas n'entre pas dans un acte.

« Lubin, né le 12 février 2020 » et « Mme Nolwenn Castelnaude » ne disent pas que l'enfant s'appelle Lubin Castelnaude : ce peut être le nom du père. Le prénom connu, accolé au nom d'une
AUTRE personne du dossier, reçoit un blanc à compléter ; l'avocat le lit dans les réserves. Fonctions pures. Rien n'est jamais remplacé par un autre nom."""
import re

BLANC = '[À COMPLÉTER : nom de famille]'
_NOM = r"[A-ZÀ-Þ][a-zà-ÿ'’]*[a-zà-ÿ](?:-[A-ZÀ-Þ]?[a-zà-ÿ]+)*"
_CAP = r"[A-ZÀ-Þ][A-ZÀ-Þ'’\-]{2,}"
_COUPLE = re.compile(r"(?<![\w’'\-])(%s) (%s|%s)(?![\w’'\-])" % (_NOM, _NOM, _CAP))
_CIVILITE = re.compile(r"\b(?:M\.|MM\.|Mme|Mlle|Monsieur|Madame|Mademoiselle|Ma[iî]tre|Me|[ÉE]poux|[ée]pouse|[Vv]euve)\s+((?:(?:%s|%s)\s+){0,3}(?:%s|%s))(?![\w’'\-])" % (_NOM, _CAP, _NOM, _CAP))


def _plat(x):
    return re.sub(r'\s+', ' ', str(x).replace('’', "'")).strip().lower()


def _partage(prenom, nom, connu):
    """« Paul et Marie Lambert », « Lambert Paul », « Paul, Jean Lambert » : le dossier donne bien ce nom à ce prénom."""
    p, n = re.escape(_plat(prenom)), re.escape(_plat(nom))
    return bool(re.search(r"\b%s\b(?:[ ,]+(?:et |ou |[\w'\-]+ ?)){0,4}[ ,]*\b%s\b" % (p, n), connu) or re.search(r'\b%s,? %s\b' % (n, p), connu))


def deduits(texte, dossier):
    """[(prénom, nom)] : couples écrits par l'IA dont le dossier connaît chaque moitié, mais séparément. ``dossier`` : textes des pièces et demande."""
    brut = '\n'.join(str(x) for x in dossier)
    connu, out = _plat(brut), []
    familles = {_plat(m[1].split()[-1]) for m in _CIVILITE.finditer(brut) if m[1].split()}
    for m in _COUPLE.finditer(str(texte)):
        prenom, nom = m[1], m[2]
        if re.fullmatch(r'Ma[iî]tre|Me|Madame|Monsieur|Mademoiselle|Docteur|Professeur', prenom) or (prenom, nom) in out or _plat(nom) not in familles or _plat(prenom) in familles or _partage(prenom, nom, connu):
            continue
        if re.search(r"(?<![\w’'\-])%s(?![\w’'\-])" % re.escape(prenom), brut) and not re.search(r"(?:M\.|Mme|Mlle|Monsieur|Madame|soci[ée]t[ée]|SARL|SAS|SCI|rue|[àa])\s+%s\b" % re.escape(prenom), brut):
            out.append((prenom, nom))
    return out


def controler(texte, dossier):
    """(texte, [prénoms]) : chaque nom déduit devient un blanc ; le prénom, lui, est au dossier."""
    couples = deduits(texte, dossier)
    for prenom, nom in couples:
        texte = re.sub(r"(?<![\w’'\-])%s %s(?![\w’'\-])" % (re.escape(prenom), re.escape(nom)), '%s %s' % (prenom, BLANC), texte)
    return texte, [p for p, _ in couples]

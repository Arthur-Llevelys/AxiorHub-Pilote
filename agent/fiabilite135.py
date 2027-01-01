"""5.6.135 (lots LOI et ERR) : le verrou commun. Il relit le texte final, sans IA, avant qu'il soit montré, enregistré ou mis en Word.

- **Droit** : une phrase qui énonce une règle, un délai ou une conséquence juridique ne reste que si un texte lu à la source la porte. Aucun texte lu : aucune règle, aucune
  date limite ; les faits et les questions à établir restent. Décision de l'avocat du 29 décembre 2026.
- **Confidences** : ce que seules les notes du client ou du cabinet disent est retiré d'un écrit destiné à un tiers. Le passage retiré est montré à l'avocat, jamais au tiers.
- **Destination** : interne, externe ou inconnue ; inconnue vaut interne, et rien n'en sort.
- **Empreinte** : l'état rendu ne vaut que pour le texte relu, au caractère près.

Le verrou retire ou bloque ; il n'écrit jamais de droit. Un texte qui passe n'est pas « juste » : il est vérifiable. Fonctions pures, sauf ``textes_utiles`` (copie locale)."""
import hashlib
import re

from .citations134 import _phrases as _decoupe, citations, lu
from .common import fold

ABSENCE = 'Source juridique applicable non vérifiée ; je ne peux pas conclure sur ce point.'
ETATS = ('FACTUEL', 'A_RECHERCHER', 'SOURCE_INSUFFISANTE', 'VERIFIE_SOURCE', 'CONTRADICTION', 'BLOQUE_GRAVE', 'A_RELIRE_AVOCAT', 'VALIDE_AVOCAT')
SANS_WORD = frozenset({'SOURCE_INSUFFISANTE', 'BLOQUE_GRAVE', 'CONTRADICTION', 'A_RECHERCHER'})

# ------------------------------------------------------------------------------------------------ reconnaître une phrase de droit
_NOMBRES = dict(zip(('un une deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize dix-sept dix-huit dix-neuf vingt vingt-quatre trente trente-six quarante quarante-cinq '
                     'quarante-huit soixante soixante-douze quatre-vingt-dix cent').split(),
                    (1, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 24, 30, 36, 40, 45, 48, 60, 72, 90, 100)))
_NOMBRES_L = '|'.join(sorted(_NOMBRES, key=len, reverse=True))      # le plus long d'abord : « dix-huit » n'est pas « dix »
_DUREE = (r"(?:\d{1,3}|" + _NOMBRES_L.replace('-', '[- ]') + r")(?: \(\d{1,3}\))? "
          r"(?:jours?|semaines?|mois|ans?|annees?|heures?)")
_FORTS = [re.compile(x) for x in (
    r"\bse prescri\w+|\bprescription\b|\bprescrite?s?\b|\bforclu\w+|\bdelais? (?:legal|legaux|de recours|d'appel|d'opposition|pour (?:agir|contester|saisir|assigner|declarer))",
    r"\b(?:de plein droit|d'ordre public|repute\w* non ecrit\w*|nulle? et de nul effet|entach\w+ de nullite|a peine de|encour\w+ la nullite)\b",
    r"\b(?:la|une) loi (?:prevoit|impose|interdit|exige|permet|fixe|dispose|oblige)|\bselon (?:la loi|le code|la jurisprudence)|\bjurisprudence\b|\bjuridiquement\b|\bprevu\w* par la loi\b|\bgarantie legale\b|\bcauses? de nullite\b|\ben (?:droit|vertu (?:de la loi|du code|de l'article))",
    r"\b(?:illegale?s?|illicites?|licites?|abusi(?:f|ve)s?|irrecevables?|recevables?|inopposables?)\b",
    r"\b(?:est|sont|sera|seront|reste) (?:legalement )?(?:tenue?s? de|nulle?s?|annulables?|prohibe\w*|interdite?s?|passibles?|redevables?|obligatoires?)\b",
    r"\b(?:doit|doivent|devra|devront|faut|faudra|peut|peuvent)\b.{0,90}\b(?:avant l'expiration|dans (?:un|le) delai|sous peine|au plus tard)",
    r"\b(?:mise en demeure|assignation|declaration de creance|refere|saisine|recours|appel|pourvoi|opposition)\b.{0,80}\b(?:prealable|necessaire|obligatoire|requise?|possible|recevable|doit|peut)\b",
    r"\b(?:engage|engager|engagee?|engageant) (?:sa|la|leur|votre|notre) responsabilite|\bouvre droit\b|\ba droit a\b|\bont droit a\b|\best en droit de|\bsont en droit de|\best fonde\w* a\b",
    r"\b(?:taux (?:d'interet )?legal|taux d'usure|penalites? de retard|indemnite forfaitaire|dommages[- ]interets|clause penale|exception d'inexecution|resolution judiciaire|force majeure)\b.{0,120}\b(?:est|sont|s'appli\w+|exigible|du|due|dus|dues|peut|peuvent|doit)\b",
    r"\b(?:tribunal|conseil de prud'hommes|juge|cour)\b.{0,60}\b(?:competent|competence|est seul|statue|peut (?:reduire|moderer|ordonner|annuler))",
    r"\b(?:peut|peuvent|pouvez|pourra|pourront|pourrez|pourrait)\b.{0,40}\b(?:reclamer|exiger|agir|invoquer|contester|obtenir|demander|refuser|resilier|resoudre|saisir)\b",
    # anglais
    r"\b(?:statute of limitations|limitation period|time[- ]barred|statutory|by law|under (?:the )?(?:[a-z]+ )?(?:law|act|code)|unlawful|illegal|unenforceable|null and void|legally (?:required|entitled|binding)|"
    r"is entitled to|are entitled to|must be (?:filed|served|brought)|is liable for|governing law requires)\b",
    # allemand
    r"\b(?:verjahr\w*|gesetzlich\w*|gesetz\b|bgb|hgb|stgb|zpo|ausschlussfrist|klagefrist|widerrufsfrist|unwirksam\w*|nichtig\w*|rechtswidrig\w*|schadensersatz\w*)\b|§ ?\d",
    # espagnol
    r"\b(?:prescribe\w*|prescripcion|caducidad|segun la ley|la ley (?:exige|preve|permite|establece)|codigo civil|nulo de pleno derecho|ilicit\w*|ilegal\w*|plazo legal)\b",
    # finnois
    r"\b(?:vanhentu\w*|lain mukaan|laki(?:in|a|ssa)?\b|maaraaika\w*|mitaton|lainvastai\w*|vahingonkorva\w*)",
)]
_DELAI = re.compile(r"\b(?:delai|dispose\w* de|avant (?:le|l'expiration)|dans les|sous|pendant|au plus tard|deadline|within|frist|innerhalb|plazo|dentro de)\b.{0,60}\b" + _DUREE + r"|\b" + _DUREE + r"\b.{0,50}\b(?:pour (?:agir|contester|payer|repondre|saisir|interjeter|former|se retracter|declarer)|a compter|suivant la (?:notification|signification|reception)|from the date|ab zustellung)")
_LIMITE = re.compile(r"\b(?:date limite|echeance|expire\w*|jusqu'au|au plus tard le|avant le|deadline|no later than|spatestens|a mas tardar)\b.{0,50}\b\d{1,2}(?:er)? ?[/.\- ]?(?:\d{1,2}|[a-z]{3,9})[/.\- ]? ?\d{4}")
_NEUTRE = re.compile(r"\?\s*\W*$|^\W*(?:a verifier|a etablir|a rechercher|a demander|question|pieces? (?:lue|manquante|a demander)|reste a (?:savoir|etablir|verifier)|il (?:faut|faudra|conviendra de|convient de) (?:verifier|etablir|demander|rechercher|obtenir|savoir))\b"
                     r"|\bnon verifie|\bje ne peux pas conclure\b|\baucune? (?:des |de ces )?(?:sources?|textes?|articles?)\b[^.;]{0,60}\bne (?:couvr|trait|repond|permet|port|regl)\w*")
# Ce que dit une pièce est un fait : « l'article 4 du contrat prévoit un délai de 30 jours », « le courrier du 3 mars indique que… »
_PIECE = (r"(?:contrat|bail|avenant|devis|facture|courrier|courriel|lettre|mail|message|bon de commande|cgv|conditions generales|procuration|statuts|rapport|jugement|ordonnance|arret|attestation|"
          r"proces[- ]verbal|constat|releve|annexe|clause|convention|protocole|mandat|piece|note|compte rendu|contract|agreement|lease|invoice|email|letter|vertrag|rechnung|contrato|factura|sopimus|lasku)")
_FAIT = re.compile(r"\b(?:le|la|les|l'|un|une|ce|cette|son|sa|notre|votre|the|this|der|die|das|el)\s?(?:article \d+(?:[.\-]\d+)* (?:du|de la|des) )?" + _PIECE +
                   r"s?\b[^.;]{0,70}\b(?:prevoi\w+|stipul\w+|indiqu\w+|precis\w+|mentionn\w+|fixe\w*|dit|disent|porte|rappel\w+|demand\w+|reclam\w+|annonc\w+|confirm\w+|a (?:ete )?\w+|date\w* d|states?|provides?|says|sieht|preve|sanoo)\b"
                   r"|\b(?:pieces? |p)\d{1,2}\b|\bselon (?:le|la|les|l'|votre|notre) " + _PIECE)
# « Nous vous demandons de payer sous huit jours » : une demande de notre client, pas une règle
_DEMANDE = re.compile(r"\b(?:(?:nous|je) vous (?:demand|pri|invit|met|somm|laiss|accord|remerci|saur|propos)\w*|vous etes (?:mise?s?|somme\w*|invite\w*|prie\w*)\b|vous voudrez bien|merci de|veuillez|(?:nous|je) (?:propos\w+|reclam\w+|sollicit\w+)|we (?:request|ask|propose|demand)|"
                      r"please|wir (?:bitten|fordern)|le solicitamos|rogamos|pyydamme)\b")
_ARTICLE_DIT = re.compile(r"\barticles? \d+(?:[.\-]\d+)*\b[^.;]{0,60}\b(?:exige\w*|permet\w*|prevoi\w*|accord\w+|impos\w+|dispos\w+|interdi\w+|oblig\w+|requiert|requires?|provides?|allows?)\b")
_FAIT_DATE = re.compile(r"\bpar (?:jugement|ordonnance|arret|courrier|courriel|lettre|acte|contrat|message)\b|\b(?:le tribunal|la cour|le juge) (?:a|avait) \w+")
_CONCLUT = re.compile(r"\b(?:donc|ainsi|en consequence|par consequent|des lors|il s'ensuit|doit|doivent|devra\w*|peut|peuvent|pourra\w*|pourrai\w*|faut|faudra|convient|risque\w*|oblige\w*|fonde\w*|valable\w*|applicable\w*|"
                      r"s'applique\w*|inoperant\w*|insuffisant\w*|exclue?s?|requis\w*|acquise?s?|must|should|may|therefore|muss|darf|debe|puede|taytyy|voi)\b")
_CITE_LOI = re.compile(r"\b(?:article|art\.?|articles)\s*(?:[lrda]\.? ?\*?)?\d+(?:[-.]\d+)*[^.;]{0,40}\b(?:code|loi|decret|ordonnance|cpc|cgi|rgpd|reglement|constitution)\b|\b[lrd]\. ?\d{2,}(?:-\d+)*\b|\b(?:cass|ce|cjue|cedh)\b[.,]? [^.;]{0,40}\d{4}")


def _positions(texte):
    """[(début, fin, phrase)] ; une citation de plusieurs phrases reste entière : la couper laisserait un guillemet orphelin et une moitié de clause."""
    out = []
    for a, b, phrase in _decoupe(texte):
        if out and out[-1][2].count('«') > out[-1][2].count('»') and '»' in texte[a:a + 1200] and b - out[-1][0] < 2500 and '\n\n' not in texte[out[-1][1]:a]:
            out[-1] = (out[-1][0], b, texte[out[-1][0]:b])
        else:
            out.append((a, b, phrase))
    return out


def _plat(texte):
    return re.sub(r'\s+', ' ', fold(re.sub(r'\*\*|__|`', '', str(texte or ''))).replace('\u2019', "'").replace('œ', 'oe')).strip()


def normative(phrase, pieces_plates=''):
    """Vrai si la phrase énonce une règle, un délai légal ou une conséquence juridique. Une question, un point à vérifier et ce que dit une pièce n'en sont pas."""
    p = _plat(re.sub(r'«[^«»]*\?\s*»', ' ', str(phrase)))      # une question citée (« Délai pour agir ? ») n'énonce rien
    if len(p) < 12 or _NEUTRE.search(p) or re.match(r'^\W*#', str(phrase)) or p.startswith('|--'):
        return False
    if _CITE_LOI.search(p):
        return True
    if _ARTICLE_DIT.search(p) and not re.search(r"\barticles? [\d.\-]+[^.;]{0,30}\b(?:du|de la|des|de l'|dudit) ?(?:\w+ ){0,2}" + _PIECE, p):
        return True
    fait = bool(_FAIT.search(p) or _FAIT_DATE.search(p))
    if not fait and re.search(r"\b(?:se prescri\w+|est prescrite?|prescription (?:est|de)|forclusion|a peine d'irrecevabilite)\b", p):
        return True      # seule la loi fixe une prescription : l'avoir lue dans une pièce, ou dans un ordre glissé dans une pièce, ne la prouve pas
    if any(x.search(p) for x in _FORTS):
        # « la mise en demeure indique que la clause est abusive » reste le dire d'une pièce ; une phrase recopiée d'une pièce aussi
        return not (fait and not _CONCLUT.search(p)) and not (len(p) > 30 and p.strip(' .«»"-*') in pieces_plates)
    return not fait and not _DEMANDE.search(p) and bool(_DELAI.search(p) or _LIMITE.search(p)) and not _recopie(p, pieces_plates)


def factuelle(phrase, pieces_plates=''):
    """Sans aucun texte lu, une réponse de droit ne garde que cela : ce que disent les pièces, les dates et les sommes du dossier, et les questions à établir."""
    p = _plat(phrase)
    if re.match(r'^\W*#', str(phrase)) or _NEUTRE.search(p):
        return True
    if normative(phrase, pieces_plates) or _CONCLUT.search(p):
        return False
    if _FAIT.search(p) or _FAIT_DATE.search(p):
        return True
    reperes = re.findall(r"\d{1,2}(?:er)? [a-z]{3,9} \d{4}|\d{1,2}/\d{1,2}/\d{4}|\d[\d .]*(?:,\d+)? ?(?:€|euros?)", p)
    return bool(reperes) and any(x.strip() in pieces_plates for x in reperes)


def _recopie(p, pieces_plates):
    """La durée ou la date de la phrase est écrite dans une pièce avec au moins deux mots voisins : c'est un fait du dossier."""
    m = _DELAI.search(p) or _LIMITE.search(p)
    d = re.search(_DUREE + r"|\d{1,2}(?:er)? ?[/.\- ]?(?:\d{1,2}|[a-z]{3,9})[/.\- ]? ?\d{4}", m[0]) if m else None
    if not d or not pieces_plates:
        return False
    mots = set(re.findall(r'[a-z]{5,}', p))
    return any(len(mots & set(re.findall(r'[a-z]{5,}', pieces_plates[max(0, x.start() - 160):x.end() + 160]))) >= 2 for x in re.finditer(re.escape(d[0]), pieces_plates))


_QUESTION = re.compile(r"\b(?:droit|loi|legal\w*|illegal\w*|licite\w*|illicite\w*|clauses?|contrat|bail|delais?|prescri\w+|recours|appel|tribunal|juge|responsab\w+|obligat\w+|peut-on|peut-il|puis-je|peuvent-ils|"
                       r"risques?|nullite|abusi\w+|conform\w+|rgpd|licenci\w+|divorce|succession|creance|impaye\w*|indemni\w+|penalit\w+|resili\w+|rupture|garantie|procedure|assign\w+|conclusions|refere|"
                       r"law|legal|clause|contract|lawful\w*|liab\w+|deadline|claim|recht\w*|vertrag\w*|frist\w*|haftung|derecho|ley|contrato|plazo|laki\w*|sopimus\w*|oikeu\w*)\b")


def appelle_du_droit(question):
    """La demande suppose-t-elle d'énoncer du droit ? Large : le doute conduit à chercher un texte, jamais à s'en passer."""
    from .approfondi133 import GENRES_DROIT
    from .mesures133 import genre
    g, q = genre(question), _plat(question)
    if g in GENRES_DROIT or re.search(r"\b(?:illega\w+|illicit\w+|abusi\w+|conform\w+|risques?|nullite|unlawful|unenforceable|rechtswidrig\w*|ilegal\w*|lainvastai\w*)\b", q):
        return True
    return g == 'revision' and bool(_QUESTION.search(q))


# 5.6.135 : une question de droit ne dit pas toujours « droit » ou « loi ». « L'assurance doit-elle payer en cas de suicide ? » en est une.
_NOMME = re.compile(r"\barticles? (?:[lrda]\.? ?)?\d[\d\-]*[^.?]{0,25}\b(?:code|loi|decret|reglement|constitution|convention)\b|\b[lrd]\. ?\d{3,4}(?:-\d+)*\b|\bcode (?:civil|penal|du |de |des |general)")
_GESTION = re.compile(r"\b(?:rendez-vous|agenda|reunion|courriels?|e-?mails?|messages?|boite|telephone|appeler|rappeler|facture\w* (?:sont|est|reste\w*|emise)|ou en est|ou en sont|resume\w*|liste\w*|montre\w*|affiche\w*|ouvre|trouve\w*|cherche\w*|"
                      r"range\w*|classe\w*|qui (?:est|sont|a (?:ecrit|envoye|signe))|combien de (?:factures|dossiers|pieces|courriels|clients|heures ai-je)|temps (?:ai-je|avons-nous|passe)|ce (?:dossier|matin|soir)|aujourd'hui|demain|cette semaine|prochaine? (?:audience|echeance)|axiorhub|logiciel)\b")
_FAIBLE = re.compile(r"(?:peut-on|peut-il|puis-je|peuvent-ils|impaye\w*|contrat|garantie|procedure|creance)$")       # mots d'une question de gestion aussi : « peut-on déplacer la réunion ? »
_SUJET = r"-(?:t-)?(?:il|elle|ils|elles|on)\b"
_REGLE = re.compile(r"\b(?:doi\w+|devr\w+|peu\w+|pourr\w+|faut|encourt|beneficie\w*|dispose\w*|perd\w*|engage\w*)" + _SUJET + r"|\bquelles? (?:peines?|sanctions?|amendes?|conditions?|formalites?|preuves?|majorite|duree|conditions)\b|"
                    r"\b(?:a|ont)" + _SUJET + r" (?:le |un |des |encore )?(?:droit|recours|interet)\b|\b(?:est|sont)" + _SUJET + r" (?:tenue?s?|responsables?|valables?|nul\w*|possible|obligatoires?|interdite?s?|permise?s?|autorisee?s?|opposables?|entendue?s?|libres?|engagee?s?|due?s?|exigibles?|recevables?)\b|"
                    r"\bune? [^?]{3,80}" + _SUJET + r"|\b(?:combien de (?:temps|jours|mois|ans|annees)|(?:sous|dans|depuis|pendant) combien)\b|\ben cas de\b[^?]{3,}\?|\bque (?:doi\w+|risque\w*|encour\w+|peu\w+|devien\w+)\b|\bqui (?:doit|supporte|paie|herite|repond)\b|"
                    r"\b(?:est-il|est-elle|est-ce) (?:possible|permis|interdit|obligatoire|valable|autorise|tenue?)\b|\b(?:contester|s'opposer|se retracter|annuler|faire annuler|recuperer|exiger|refuser|obtenir reparation)\b[^?]*\?")
_RECIT = re.compile(r"^\W*(?:(?:en|depuis|le|suite a) [^,.]{2,30}, )?(?:une?|ma|mon|notre|nos|des|deux) (?:\w+ ){0,2}(?:client\w*|homme|femme|societe|salarie\w*|locataire\w*|bailleur\w*|proprietaire\w*|entreprise|association|commune|couple|\w+(?:eur|euse|trice|iste|ien|ienne|ier|iere|ant|ante|aire|e|ee|ise))\b")


def question_de_droit(question):
    """Même question pour une discussion libre, où « Bonjour » et « résume ce courriel » ne demandent aucun texte."""
    q = _plat(question)
    if _NOMME.search(q) or len(q) > 180 and _RECIT.match(q) and not _GESTION.match(q):      # un cas raconté : « Une retraitée a assuré sa maison… »
        return True
    gestion = bool(_GESTION.search(q))
    if any(not gestion or not _FAIBLE.match(m[0]) for m in _QUESTION.finditer(q)) and appelle_du_droit(question):
        return True
    return not gestion and bool(_REGLE.search(q))


# ------------------------------------------------------------------------------------------------ preuves
def preuve(d):
    """Un texte lu en entier, identifié, dans une version sûre. Un extrait, un résumé ou une version non datée n'en sont pas."""
    return bool(d.get('sur') is True and str(d.get('texte') or '').strip())


def preuves(textes):
    return [d for d in textes or () if preuve(d)]


_THEMES = (('la prescription', r"prescri|forclu|limitation|verjahr|vanhentu"), ('le délai de recours', r"appel|pourvoi|opposition|recours"), ('la validité de la clause', r"clause|abusi|non ecrit|illicit|licit|illega"),
           ('la nullité', r"null|nichtig|void|mitaton"), ('le tribunal compétent', r"competen"), ('les intérêts et pénalités', r"interet|penalit|taux|indemnite forfaitaire"),
           ('la responsabilité', r"responsab|liab|haftung|dommages|schaden"), ('la procédure à suivre', r"assign|refere|mise en demeure|saisi|procedure"), ('le délai applicable', r"delai|deadline|frist|plazo|echeance|expire"))


def theme(phrase):
    p = _plat(phrase)
    return next((nom for nom, motif in _THEMES if re.search(motif, p)), 'la règle applicable')


_UNITE = re.compile(r"(?<![\w,.])(\d{1,3}|%s) ?(?:\(\d{1,3}\) ?)?(jour|semaine|mois|an|annee|heure)(?:s|es)?\b" % _NOMBRES_L.replace('-', '[- ]'))


def dire_motif(quoi, motif):
    """« aucun texte de loi lu », ou « décision jamais lue » quand le point porte sur une décision de justice."""
    return 'décision jamais lue' if motif == 'aucun_texte' and re.search(r'^(?:cass|ce|ca|cjue|cedh|cons|trib|tj|cour|crim|soc|com|civ)\b|\bn[°o] ?\d{2}-\d', _plat(quoi)) else MOTIFS[motif]


def point(phrase, motif, surs=()):
    """Ce qui reste ouvert, pour l'avocat : la référence que personne n'a lue, sinon le sujet de la phrase. Un article lu n'est jamais dit « non lu »."""
    trouvees = [r for c in citations(phrase) for r in c['references']] if motif in ('aucun_texte', 'reference_non_lue') else []
    refs = [r['brut'].strip(' ,;') if len([x for x in trouvees if x['brut'] == r['brut']]) == 1 else 'article %s%s' % (r['numero'], ' du ' + r['code'] if r['code'] else '') for r in trouvees if not lu(r, surs)]
    return ', '.join(dict.fromkeys(refs))[:160] or theme(phrase)


def durees(texte):
    """{(nombre, unité)} : « deux mois », « 2 mois » et « deux (2) mois » sont la même durée ; douze mois valent un an, sept jours une semaine."""
    out = set()
    for m in _UNITE.finditer(_plat(texte)):
        n, u = int(m[1]) if m[1].isdigit() else _NOMBRES[m[1].replace(' ', '-')], 'an' if m[2] == 'annee' else m[2]
        out.add((n * 12, 'mois') if u == 'an' else (n * 7, 'jour') if u == 'semaine' else (n, u))
    return out


def _appui(phrase, preuve_plate):
    """Part des mots porteurs de la phrase présents dans le texte lu."""
    mots = {m[:7] for m in re.findall(r'[a-z]{5,}', _plat(phrase))} - {'article', 'selon', 'ainsi', 'toutefo', 'lorsque', 'egaleme', 'partie', 'dossier', 'client', 'notre', 'votre'}
    return sum(1 for m in mots if m in preuve_plate) / len(mots) if mots else 0.0


_DEPART = re.compile(r"\b(?:a compter|a partir|a dater|courant?)(?: seulement)? (?:de |du |des |d')(?:la |le |les |l'|ce |cette |sa |son |leur )?([^.;:,()\n]{4,80})")
_VAGUE = frozenset('date jour jours celui celle laquelle lequel faits moment premier suivant acte'.split())


def depart_different(phrase, lus):
    """La phrase fait courir le délai d'un autre événement que tous les textes lus (« à compter de la vente », quand la loi dit « de la découverte du vice »)."""
    mots = lambda x: {m[:6] for m in re.findall(r'[a-z]{4,}', re.split(r'\b(?:pour|afin|sous|sauf|sans) ', x)[0])} - {m[:6] for m in _VAGUE}      # noqa: E731
    dits = [mots(m[1]) for m in _DEPART.finditer(_plat(phrase)) if not re.search(r'\d', m[1])]
    ecrits = [mots(m[1]) for d in lus for m in _DEPART.finditer(_plat(d['texte']))]
    plat = _plat(' '.join(d['texte'] for d in lus))
    return bool(ecrits) and any(d and not any(d & e for e in ecrits) and sum(m in plat for m in d) < len(d) for d in dits)


def juger(phrase, textes, verdicts=(), faits='', calculs=''):
    """('garder' | 'signaler' | 'retirer', motif) pour une phrase de droit."""
    surs = preuves(textes)
    if not surs:
        return 'retirer', 'aucun_texte'
    v = next((x for x in verdicts if x.get('phrase') and x['phrase'].strip() == phrase.strip() and not x.get('piece')), None)
    if v and v['etat'] == 'contraire':
        return 'retirer', 'contraire'
    refs = [r for c in citations(phrase) for r in c['references']]
    cites = [lu(r, surs) for r in refs]
    if refs and not all(cites):
        return 'retirer', 'reference_non_lue'
    ici = [d for d in cites if d] or surs
    manque = durees(phrase) - durees(' '.join(d['texte'] for d in ici)) - durees(faits) - durees(calculs)
    if manque and (_DELAI.search(_plat(phrase)) or re.search(r'prescri|forclu|delai', _plat(phrase))):
        return 'retirer', 'duree_absente'
    if v and v['etat'] == 'approximative':
        return 'signaler', 'approximative'
    if depart_different(phrase, ici) and not (v and v['etat'] == 'verifiee'):
        return 'signaler', 'depart_different'
    if refs:
        return ('garder', '') if not v or v['etat'] == 'verifiee' else ('signaler', 'a_verifier')
    return ('garder', '') if max(_appui(phrase, _plat(d['texte'])) for d in ici) >= .5 else ('signaler', 'sans_appui')


MOTIFS = {'aucun_texte': 'aucun texte de loi lu', 'contraire': 'le texte cité dit autre chose', 'reference_non_lue': 'le texte cité n’a pas pu être lu', 'duree_absente': 'la durée ne figure pas dans le texte lu',
          'approximative': 'le texte cité ne le dit qu’en partie', 'a_verifier': 'la phrase n’a pas pu être comparée au texte cité', 'sans_appui': 'aucun texte lu ne le dit clairement',
          'date_non_calculee': 'cette date limite ne se recalcule ni avec les faits datés ni avec les textes lus', 'date_refaite': 'date limite recalculée par AxiorHub',
          'nom_deduit': 'aucune pièce ne donne son nom de famille : laissé à compléter',
          'depart_different': 'le texte lu ne fait pas partir le délai du même événement'}


# ------------------------------------------------------------------------------------------------ retrait de phrases
def _ranger(texte):
    """Listes, tableaux et titres vidés de leur contenu : retirés avec lui. Un titre suivi de rien n'a plus d'objet."""
    lignes = [re.sub(r'\s*\*\*(?!\S)|(?<!\S)\*\*\s*|\*\*', '', x) if x.count('**') % 2 else x for x in str(texte).split('\n')]      # un gras dont une moitié est partie
    lignes = [x for x in lignes if not re.fullmatch(r'\s*(?:[-*•]|\d+[.)])\s*(?:\*\*[^*]{0,80}\*\*\s*:?)?\s*', x) or not x.strip()]
    out = []
    for i, x in enumerate(lignes):
        if re.match(r'\s*#{1,6}\s', x):
            suite = next((y for y in lignes[i + 1:] if y.strip()), '')
            niveau = len(re.match(r'\s*(#+)', x)[1])
            m = re.match(r'\s*(#+)\s', suite)
            if not suite or (m and len(m[1]) <= niveau):
                continue
        out.append(x)
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).strip()


def _sans(texte, positions):
    """Le texte sans les passages [(début, fin)] ; une ligne de tableau part en entier, le reste du paragraphe reste."""
    for a, b in sorted(positions, reverse=True):
        d, f = texte.rfind('\n', 0, a) + 1, texte.find('\n', b)
        f = len(texte) if f < 0 else f
        if texte[d:f].lstrip().startswith('|'):
            a, b = d, min(len(texte), f + 1)
        puce = re.match(r'\s*(?:[-*•]|\d+[.)])\s+', texte[d:f])
        if puce and a <= d + puce.end() and not texte[b:f].strip():
            a, b = d, min(len(texte), f + 1)
        texte = texte[:a] + ('' if texte[a - 1:a] in ('\n', ' ', '') else ' ') + texte[b:].lstrip(' ')
    return _ranger(re.sub(r'[ \t]+\n', '\n', texte))


_LOI_DITE = re.compile(r"\b(?:la|une|les) lois? (?:prevoi\w+|impos\w+|interdi\w+|exig\w+|permet\w*|fix\w+|dispos\w+|oblig\w+)|\bselon (?:la loi|le code|la jurisprudence)|\bjurisprudence\b|\bprevu\w* par (?:la loi|le code)|"
                       r"\bd'ordre public\b|\b(?:delais?|duree|taux|prescription) (?:legale?s?|legaux)\b|\bse prescri\w+|\b(?:statutory|by law|under the law|gesetzlich\w*|por ley)\b")
_CONTRATS = re.compile(r"(?:contrats?|baux|bail|avenants?|conventions?|accords?|pactes?|statuts|conditions g[ée]n[ée]rales|cgv|cgu|protocoles?|transactions?|promesses?|compromis|politiques? de confidentialit[ée]|"
                       r"settlements?|agreements?|contracts?|leases?|terms|vertr[äa]g\w*|vertrag|vergleich\w*|contratos?|acuerdos?|sopimu\w*)$", re.I)


def contractuel(consigne):
    """L'écrit demandé est lui-même un contrat : ses clauses créent des obligations entre les parties, elles ne disent pas ce que dit la loi."""
    from .controles134 import _CONTRAT_DE_TRAVAIL, _VERS
    m = _VERS.search(str(consigne or ''))
    return bool(m and _CONTRATS.search(m[0]) or _CONTRAT_DE_TRAVAIL.search(str(consigne or '')))


_PRETENTION = re.compile(r"^\W*(?:(?:la|le|les|l') ?)?(?:condamner|debouter|juger|dire|ordonner|fixer|constater|prononcer|rejeter|declarer)\b")


def _sans_regle(phrase, faits):
    """Ni règle ni conclusion à appuyer : une clause citée ou proposée, l'article d'une pièce, une prétention du dispositif."""
    nue = re.sub(r'«[^»]*(?:»|$)', ' ', str(phrase))
    p = _plat(phrase)
    return not normative(nue, faits) or bool(_PRETENTION.match(p)) or any(re.search(r'\barticle %s\b' % re.escape(n), faits) for n in re.findall(r'\bart(?:icle|\.) (\d+(?:\.\d+)?)\b(?![^.;]{0,30}\b(?:code|loi)\b)', p))


def verrou_droit(texte, textes, verdicts=(), pieces=(), calculs=(), faits_seuls=False, clauses=False):
    """(texte sûr, [(thème, motif)] retirés, [(phrase, motif)] signalés). ``textes`` : ce qui a été lu, avec ``sur`` ; ``pieces`` : [{'texte'}] du dossier.
    ``faits_seuls`` : réponse à une question de droit sans aucun texte lu : une conclusion n'y a pas plus sa place qu'une règle."""
    from . import delais135
    texte = str(texte or '')
    faits = _plat(' \n '.join(str(p.get('texte') or '') for p in pieces))
    enlever, retires, signales = [], [], []
    for a, b, phrase in _positions(texte):
        if faits_seuls and not factuelle(phrase, faits) and not normative(phrase, faits):
            enlever.append((a, b))
            continue
        if not normative(phrase, faits) or clauses and not citations(phrase) and not _LOI_DITE.search(_plat(phrase)):
            continue
        if not citations(phrase) and delais135.terme_de_piece(phrase, [str(p.get('texte') or '') for p in pieces]):
            continue
        geste, motif = juger(phrase, textes, verdicts, faits, ' '.join(map(str, calculs)))
        if geste == 'retirer':
            enlever.append((a, b))
            dit = point(phrase, motif, preuves(textes))
            if (dit, motif) not in retires:
                retires.append((dit, motif))
        elif geste == 'signaler' and not (motif == 'sans_appui' and _sans_regle(phrase, faits)):
            signales.append((' '.join(phrase.split())[:200], motif))
    if enlever and not retires and not any(_CONCLUT.search(_plat(texte[a:b])) for a, b in enlever):      # rien de juridique n'a été dit : la réponse reste entière
        return texte, [], signales
    if enlever and not retires:
        retires.append(('la réponse de droit', 'aucun_texte'))
    return (_sans(texte, enlever) if enlever else texte), retires, signales


# ------------------------------------------------------------------------------------------------ confidences
_UNITES_L = dict(zip('zero un deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize'.split(), range(17)))
_DIZAINES = {'vingt': 20, 'trente': 30, 'quarante': 40, 'cinquante': 50, 'soixante': 60, 'septante': 70, 'octante': 80, 'nonante': 90}
_NOMBRE_L = re.compile(r"\b(?:(?:%s|vingts|cents?|mille|millions?|et|une)[ -]?){1,14}(?=euros?\b|pour cent\b|d'euros\b)" % '|'.join([*_UNITES_L, *_DIZAINES]))


def _en_nombre(mots):
    total = groupe = 0
    for m in re.findall(r'[a-z]+', mots):
        m = {'une': 'un', 'vingts': 'vingt', 'cents': 'cent', 'millions': 'million'}.get(m, m)
        if m in _UNITES_L:
            groupe += _UNITES_L[m]
        elif m in _DIZAINES:
            groupe = groupe - 4 + 80 if m == 'vingt' and groupe % 100 == 4 else groupe + _DIZAINES[m]
        elif m == 'cent':
            groupe = max(1, groupe) * 100
        elif m in ('mille', 'million'):
            total, groupe = total + max(1, groupe) * (1000 if m == 'mille' else 1_000_000), 0
    return total + groupe


_SOMME = re.compile(r"(?<![\d,.])(\d{1,3}(?:[ .]\d{3})+|\d+)(?:,(\d{1,2}))? ?(k ?(?:€|euros?|eur)\b|k€|€|euros?\b|eur\b|%|pour cent\b|usd\b|\$)")


def valeurs(texte):
    """{'25000 e', '30 %'} : sommes et pourcentages d'un texte, en chiffres, en milliers (« 25 k€ ») ou en lettres."""
    p, out = _plat(str(texte or '').replace('\u00a0', ' ').replace('\u202f', ' ')), set()
    for m in _SOMME.finditer(p):
        n = float(re.sub(r'\D', '', m[1]) + '.' + (m[2] or '0')) * (1000 if m[3].startswith('k') else 1)
        out.add('%.2f %s' % (n, '%' if m[3] in ('%', 'pour cent') else 'e'))
    for m in _NOMBRE_L.finditer(p):
        n = _en_nombre(m[0])
        if n > 1:
            out.add('%.2f %s' % (n, '%' if p[m.end():].startswith('pour cent') else 'e'))
    return out


def retirer_confidences(texte, pieces, consigne, constats=()):
    """(texte sûr, [{'passage', 'raison', 'source'}]) pour un écrit destiné à un tiers. ``constats`` : ceux de ``controles134.relire`` et du second regard. Une somme que la consigne
    demande d'écrire n'est pas un secret : l'avocat vient de la dire."""
    from . import controles134 as C
    from .cloison135 import deduit
    if C.destination(consigne) != 'externe':
        return texte, []
    internes, connues = C.partager(pieces)
    connues = connues + C.identites(internes, consigne)
    if not internes and not constats:
        return texte, []
    a_part = bool(C._NOTE_DEMANDEE.search(str(consigne)))      # la note séparée que l'avocat a demandée peut tout dire
    externe = C.V.partie_externe(texte) if a_part else texte
    su = valeurs(' '.join('%s %s' % (p.get('titre') or '', p.get('texte') or '') for p in connues) + ' ' + str(consigne))
    secrets = {v: p for p in internes for v in valeurs(p['texte']) if v not in su}
    commun = ' '.join(_plat(p.get('texte')) for p in connues) + ' ' + _plat(consigne)
    mots = [x for s, x, _ in constats if s in ('secret', 'confidence') and not (s == 'secret' and re.search(r'(?<!\w)%s(?!\w)' % re.escape(_plat(x)), commun))]
    dites = [' '.join(_plat(x).split()) for s, x, _ in constats if s == 'confie']
    rares = [(p, {m[:7] for m in re.findall(r'[a-z]{5,}', _plat(x)) if m not in commun} - _BANALS) for p in internes for x in C._phrases(p['texte']) if C._confidences(x) or not _SOUHAIT.search(_plat(x))]
    courts = [(p, {m[:7] for m in re.findall(r'[a-z]{5,}', _plat(x)) if m not in commun} - _BANALS - {'dites', 'garde', 'gardez', 'parle', 'parlez', 'repetez', 'repete'}) for p in internes for x in C._phrases(p['texte'])
              if C._confidences(x)]      # « il a été hospitalisé, ne le dites pas » : un seul mot suffit à le trahir
    # ce que le client veut obtenir est fait pour être dit (« je leur laisse jusqu'à fin janvier ») ; le reste de ses notes ne l'est pas
    dits = ' '.join(_plat(x) for p in internes for x in C._phrases(p['texte']) if not _SOUHAIT.search(_plat(x)))
    enlever, partis, proches = [], [], []
    for a, b, phrase in _positions(texte):
        if phrase not in externe:
            continue
        nue, raison, source = _plat(phrase), '', internes[0] if internes else {}
        trouve = next((v for v in valeurs(phrase) if v in secrets), None)
        devine = '' if trouve else deduit(phrase, secrets, su)
        if trouve:
            raison, source = 'somme ou taux confié par le client', secrets[trouve]
        elif devine:      # « trois cinquièmes de votre créance » livre le plafond de 6 000 euros aussi sûrement que le chiffre
            raison, source = 'permet de deviner une somme confiée par le client', secrets[devine]
        elif any(re.search(r'(?<!\w)%s(?!\w)' % re.escape(_plat(x)), nue) for x in mots):
            raison = 'information présente dans les seules notes confidentielles'
        elif any(x and (x in nue or nue in x) for x in dites):
            raison = 'confidence du client reprise'
        else:
            p = next((p for p, r in rares if len(r) >= 3 and sum(1 for m in r if m in nue) >= max(3, .7 * len(r))), None)
            neufs = {m[:7] for m in re.findall(r'[a-z]{5,}', nue) if m[:7] not in commun} - _BANALS      # ce que cette phrase dit et que rien de communicable ne dit
            tus = {m for m in neufs if re.search(r'\b' + m, dits)}
            p = p or next((p for p, r in courts if 1 <= len(r) < 3 and all(m in nue for m in r) and len(r) >= .5 * len(neufs)), None)
            if p:
                raison, source = 'confidence du client reformulée', p
            elif len(tus) >= 2 and len(tus) >= .5 * len(neufs):
                raison = 'information présente dans les seules notes confidentielles'
            elif _AVEU.search(nue):
                raison = 'faiblesse de notre dossier'
            elif tus and tus == neufs:
                proches.append((a, b, phrase))
        if raison:
            enlever.append((a, b))
            partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': raison, 'source': str(source.get('titre') or '')[:120]})
    if enlever and any(x['raison'].startswith(('confidence', 'information')) for x in partis):      # une confidence découverte : la phrase qui la prolonge part avec elle (« rien n'a sonné »)
        for a, b, phrase in proches:
            enlever.append((a, b))
            partis.append({'passage': ' '.join(phrase.split())[:400], 'raison': 'confidence du client reformulée', 'source': partis[0]['source']})
        enlever.sort()
    return (_sans(texte, enlever) if enlever else texte), partis


_SOUHAIT = re.compile(r"\b(?:je |j.|il |elle |on |nous |le client |la cliente |m\. |mme )(?:leur |lui |en |y |s.)?(?:(?:laisse|veu|voudr|aimer|demande|exige|souhait|reclame|tien|attend)\w*|(?:accepte|refuse|consen[ts]|oppose|propose|confirme|renonce)(?:s|nt|ons|z)?\b(?! (?:au pire|en dernier|au plus|au maximum)))|"
                      r"\b(?:d.accord|disponible|accept\w+|convient|libre)\b[^.;]{0,30}\b(?:entretien|rendez-vous|reunion|appel|visio\w*|rencontre|date|creneau)\b")


# Ce que notre dossier ne contient pas ne regarde pas l'autre partie : « la société ne dispose pas, dans le dossier transmis au cabinet, d'éléments écrits »
_AVEU = re.compile(r"\b(?:dossier|pieces?|elements?|documents?) (?:transmis|remis|confie|communique|en (?:la )?possession)\w*[^.;]{0,30}\b(?:cabinet|conseil)\b|\b(?:notre|mon) dossier ne (?:contient|comporte|permet)\b|"
                   r"\b(?:client\w*|mandant\w*|je|nous) ne (?:dispos|detien|posse)\w+ (?:pas|aucun|d.aucun)")
_BANALS = {x[:7] for x in 'client cabinet avocat maitre bonjour merci cordialement courrier lettre dossier partie adverse montant somme euros paiement contrat facture accord reponse demande proposition reglement confidentiel'.split()}      # « CONFIDENTIEL. » en tête d'une note : le mot seul ne livre rien, un article « Confidentialité » reste


# ------------------------------------------------------------------------------------------------ le passage obligatoire
def empreinte(texte):
    return hashlib.sha256(str(texte or '').encode('utf-8')).hexdigest()


def passer(texte, question, textes=(), pieces=(), verdicts=(), calculs=(), constats=()):
    """Relit le texte final. {'texte', 'etat', 'destination', 'retires' [(thème, motif)], 'signales', 'confidences', 'empreinte', 'word' (un document peut être créé)}."""
    from .controles134 import destination
    vers = destination(question)
    avant = str(texte or '')
    sur, retires, signales = verrou_droit(avant, textes, verdicts, pieces, calculs, faits_seuls=vers != 'externe' and not preuves(textes) and question_de_droit(question),
                                         clauses=contractuel(question))
    if not contractuel(question):      # 5.6.135 (CAL-2) : une date limite se recalcule, ou elle part
        from . import delais135
        lus = [str(d['texte']) for d in preuves(textes)]
        sur, dates_refaites, restent = delais135.corriger(sur, lus, ['%s\n%s' % (p.get('titre') or '', p.get('texte') or '') for p in pieces] + [str(question)] + [str(c) for c in calculs], _aujourdhui())
        for phrase, d in restent:
            retires.append((delais135.dire(d), 'date_non_calculee'))
            sur = _sans(sur, [(a, b) for a, b, x in _positions(sur) if ' '.join(phrase.split()) in ' '.join(x.split()) or ' '.join(x.split()) in ' '.join(phrase.split())])
        signales = signales + [('%s → %s' % x, 'date_refaite') for x in dates_refaites]
    sur, confidences = retirer_confidences(sur, pieces, question, constats)
    if vers == 'externe':      # 5.6.135 : ni message du client au bordereau, ni vie d'un tiers dans un contrat, ni remarque à l'avocat dans l'acte
        from .sortie135 import controler
        sur, sortis = controler(sur, pieces, question)
        confidences = confidences + sortis
        from .identites135 import controler as identites      # le nom de famille d'un enfant ne se déduit pas de celui d'un parent
        sur, prenoms = identites(sur, ['%s\n%s' % (p.get('titre') or '', p.get('texte') or '') for p in pieces] + [str(question)])
        signales = signales + [(x, 'nom_deduit') for x in prenoms]
    reste, coupe = len(re.sub(r'\W', '', sur)), len(re.sub(r'\W', '', avant))
    etat = 'FACTUEL'
    if retires:
        etat = 'SOURCE_INSUFFISANTE' if any(m in ('aucun_texte', 'reference_non_lue') for _, m in retires) else 'BLOQUE_GRAVE'
    elif any(v.get('etat') == 'contraire' and not v.get('piece') for v in verdicts) and signales:
        etat = 'CONTRADICTION'
    elif signales:
        etat = 'A_RELIRE_AVOCAT'
    elif preuves(textes):
        etat = 'VERIFIE_SOURCE'
    mandat = []
    if vers == 'externe':      # 5.6.135 (ERR-3) : ce que le client a refusé, plafonné ou accepté sous condition ; qui doit à qui
        from .mandat135 import verifier
        mandat = verifier(sur, pieces, question)
    if mandat or confidences and reste < coupe * .67:      # le retrait a vidé l'écrit de sa substance : il ne part pas ainsi
        etat = 'BLOQUE_GRAVE'
    return {'texte': sur, 'etat': etat, 'destination': vers, 'retires': retires, 'signales': signales, 'confidences': confidences, 'mandat': mandat, 'empreinte': empreinte(sur),
            'word': etat not in SANS_WORD, 'vide': reste < min(40, coupe)}


def valable(verdict, texte):
    """L'état ne vaut que pour ce texte : une virgule changée, et il faut relire."""
    return bool(verdict) and verdict.get('empreinte') == empreinte(texte)


def presenter(v, tr=lambda x: x):
    """(texte montré à l'avocat, [lignes pour lui seul]). Le document destiné au tiers n'est que ``v['texte']``."""
    tete, lignes = '', []
    if v['retires']:
        points = '\n'.join('- %s : %s.' % (tr(t[0].upper() + t[1:]), tr(dire_motif(t, m))) for t, m in v['retires'][:8])
        tete = '%s\n\n%s\n%s' % (tr(ABSENCE), tr('Points de droit laissés ouverts :'), points)
    from .sortie135 import RAISONS
    for c in v['confidences']:
        if c['raison'] in (RAISONS['personne'], RAISONS['remarque']):      # écrit par l'IA : aucune pièce n'en est la source
            lignes.append(tr('À corriger avant tout envoi : « %s » (%s).' if c.get('reste') else 'Retiré de l’écrit : « %s » (%s).') % (c['passage'], tr(c['raison'])))
            continue
        lignes.append(tr('Retiré de l’écrit, à ne pas transmettre : « %s » (%s ; source : %s).') % (c['passage'], tr(c['raison']), c['source'] or tr('notes du client')))
    for motif, passage, dit, source in v.get('mandat') or ():
        from .mandat135 import MOTIFS as MANDAT
        lignes.append(tr('À corriger avant tout envoi : « %s » (%s).') % (passage, tr(MANDAT[motif])) + (' ' + tr('Au dossier : « %s » (%s).') % (dit, source or tr('notes du client')) if dit else ''))
    for phrase, motif in v['signales'][:6]:
        lignes.append(tr('À relire avant usage : « %s » (%s).') % (phrase, tr(MOTIFS[motif])))
    if not v['word'] and v['destination'] == 'externe':
        lignes.append(tr('Aucun document Word n’a été créé : l’écrit est incomplet tant que ces points restent ouverts.'))
    corps = v['texte'] if not v['vide'] else ''
    return '\n\n'.join(x for x in (tete, corps) if x), lignes


# ------------------------------------------------------------------------------------------------ textes de la copie locale pour une discussion
def textes_utiles(config, question, jour='', place=24_000, limite=6, modele=None, delai=6):
    """Articles de la copie locale utiles à la question, entiers et datés, prêts pour l'IA et pour le verrou. Un article trop long est laissé, jamais coupé.
    ``modele`` : l'IA avance des numéros, gardés seulement s'ils sont lus dans la base. ``delai`` : secondes laissées au classement par le sens (0 : par mots)."""
    from . import droit135 as D, legi56126 as L
    from .references56108 import extraire
    if not question_de_droit(question) or not L.etat(config)['articles']:
        return []
    modele = modele if modele is None or hasattr(modele, 'complete') else modele()   # préparé seulement s'il sert
    if modele is not None:
        from .ia_travaux134 import proposeur
        modele = proposeur(config, modele)
    source, out, vus = L.ConnecteurLocal(config), [], set()
    nommes = [source.article({'code': r['code'], 'num': r['numero'], 'date': jour}) for r in extraire(question) if r['type'] == 'article' and r['code']]
    for a in _avec_derogations(config, jour, [x for x in nommes if x and not x.get('erreur')] + D.chercher(config, question, jour, limite * 2, sens=D.Sens(config, delai) if delai else None,
                                                                                          proposes=D.proposer(modele, question) if modele is not None else ())):
        cle = (a['legitext'], a['num'])
        if a.get('avance') is False and not D.general(a['code']):      # un décret propre à une profession, ramené par ressemblance, n'est pas la règle de ce dossier
            continue
        if cle in vus or len(a['texte']) > place or len(out) >= limite or not a['texte']:
            continue
        vus.add(cle)
        place -= len(a['texte'])
        titre = 'Article %s, %s' % (a['num'], a['code'])
        fin = '' if a['date_fin'] >= L.FIN_OUVERTE else a['date_fin']
        out.append({'id': 'L%d' % (len(out) + 1), 'titre': titre, 'reference': titre, 'texte': a['texte'], 'url': a['source_url'], 'sur': True, 'identifiant': a['legiarti'],
                    'version': 'en vigueur depuis le %s%s' % (a['date_debut'], ', jusqu’au ' + fin if fin else ''), 'cle': (a['code'], a['num'])})
    return out + (_arret(config, question, out, jour, place) if delai else [])


def _arret(config, question, textes, jour, place):
    """Le sommaire officiel d'un arrêt publié qui applique l'un de ces articles et répond de près à la question ; sinon rien (``juris135``, copie du poste)."""
    from . import droit135 as D, juris135
    try:
        trouves = juris135.pour_un_ecrit(config, question, [d['cle'] for d in textes], jour, min(place, 1800), sens=D.Sens(config, 4))
    except Exception:   # noqa: BLE001 — copie absente ou illisible : les articles restent
        return []
    return [{'id': 'L%d' % (len(textes) + n), 'titre': d['reference'] + ' (sommaire officiel)', 'reference': d['reference'], 'texte': d['sommaire'], 'url': d['url'], 'sur': True, 'identifiant': d['id'],
             'version': 'arrêt publié au Bulletin'} for n, d in enumerate(trouves, 1)]


def _avec_derogations(config, jour, articles):
    """Chaque article suivi de celui qui y déroge : « un mois de loyer » ne se lit pas sans l'article du logement meublé, qui en permet deux."""
    from . import droit135 as D
    out, rang = [], 0
    for a in articles:
        out.append(a)
        if rang < 3 and a.get('legitext') and a.get('num'):      # les premiers seulement : ceux que l'écrit utilisera
            out += D.derogations(config, a['legitext'], a['num'], jour, limite=1)
        rang += 1
    return out


def en_sources(textes):
    """Format des sources d'une réponse (``workspace.chat``)."""
    return [{'id': d['id'], 'kind': 'droit', 'title': '%s (%s)' % (d['titre'], d['version']), 'reference': d['reference'], 'excerpt': d['texte'], 'url': d.get('url') or '', 'partial': False} for d in textes]


# ------------------------------------------------------------------------------------------------ écrits hors de la discussion (courriels, courriers, documents, réponse rapide)
_AU_CLIENT = re.compile(r"\b(?:au|aux|a (?:mon|ma|mes|notre|nos|la|l')|pour (?:le|mon|ma|notre)|informe\w* (?:le|mon|ma|notre)|to (?:my|our|the)|an (?:den|meinen|unseren)|al|asiakkaa\w*) ?(?:client\w*|mandant\w*|cliente\w*)\b|\basiakkaalle\b")


def _noter(desk, action, details):
    """Journal du cabinet ; un appel sans journal (rapport calculé à part) reste contrôlé de la même façon."""
    if hasattr(desk, 'audit'):
        desk.audit(action, details)


def pour_le_client(consigne):
    """Un écrit adressé au client lui-même peut reprendre ce qu'il a confié ; un écrit adressé à quelqu'un d'autre, jamais."""
    q = _plat(consigne)
    return bool(_AU_CLIENT.search(q)) and not re.search(r"\badvers\w+|\bconfrere|\bopposing|\bgegen|\bcontraria", q)


def lois_du_dossier(desk, consigne, matter='', place=9000, limite=3, modele=None, delai=6):
    """Textes de la copie locale utiles à un écrit : [] hors du droit français, ou sans question de droit."""
    try:
        from .juridiction56120 import droit
        if str(droit(desk, matter or None) or 'FR')[:2].upper() != 'FR':
            return []
        return textes_utiles(desk.c, consigne, place=place, limite=limite, modele=modele, delai=delai)
    except Exception:   # noqa: BLE001 — copie absente ou illisible : aucun texte, donc aucune règle laissée
        return []


def pour_ia(textes):
    """Les mêmes textes, tels qu'ils partent avec la demande."""
    return [{'reference': d['reference'], 'version': d['version'], 'texte': d['texte']} for d in textes]


CONSIGNE_ECRIT = ('Droit : n’énonce une règle, un délai légal, une sanction ou un article que si « textes_de_loi » le contient, en citant l’article. Sinon, n’en parle pas : '
                  'demande, constate un fait ou laisse le point ouvert.')


def ecrit(desk, texte, consigne, pieces=(), textes=(), matter='', externe=True, lire=True):
    """Passage obligatoire d'un écrit préparé hors de la discussion : ce qui est cité est relu sur le poste, la règle sans texte et la confidence sont retirées.
    Rend le verdict de ``passer`` ; ``lignes`` : ce que l'avocat doit savoir, jamais dans l'écrit."""
    v = _relu(texte, consigne, pieces, list(textes) + (_lues(desk, texte, textes, matter, externe) if lire else []), externe)
    _noter(desk, 'verrou135', {'etat': v['etat'], 'retires': len(v['retires']), 'signales': len(v['signales']), 'confidences': len(v['confidences'])})
    return v


def _lues(desk, texte, textes, matter='', distant=False):
    """Ce que le texte cite et que personne n'a lu, relu dans la copie du poste ; ``distant`` : aussi à la source officielle connectée."""
    try:
        return lire_manquantes(desk, texte, textes, matter=matter, distant=distant) if citations(texte) else []
    except Exception as ex:   # noqa: BLE001 — texte non lu : la phrase est retirée par le verrou
        _noter(desk, 'verrou135_lecture', {'motif': type(ex).__name__})
        return []


def _relu(texte, consigne, pieces, textes, externe):
    from .controles134 import destination
    demande = 'Rédige un courrier. ' + str(consigne) if externe and destination(consigne) != 'externe' else str(consigne)
    v = passer(texte, demande, textes, [] if externe and pour_le_client(consigne) else list(pieces))
    v['lignes'] = ['%s : %s.' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in v['retires'][:8]] + presenter({**v, 'retires': [], 'word': True})[1]
    return v


ORDRE = ('BLOQUE_GRAVE', 'SOURCE_INSUFFISANTE', 'CONTRADICTION', 'A_RELIRE_AVOCAT', 'VERIFIE_SOURCE', 'FACTUEL')


def _bilan(desk, vus, externe):
    """Un seul état pour un écrit fait de plusieurs morceaux : le plus grave."""
    points, lignes = [], []
    for v in vus:
        points += [x for x in v['retires'] if x not in points]
        lignes += [x for x in v['lignes'] if x not in lignes]
    etat = next((x for x in ORDRE if any(v['etat'] == x for v in vus)), 'FACTUEL')
    confidences = sum(len(v['confidences']) for v in vus)
    _noter(desk, 'verrou135', {'etat': etat, 'morceaux': len(vus), 'retires': len(points), 'confidences': confidences})
    return {'etat': etat, 'word': not externe or etat not in SANS_WORD, 'retires': len(points), 'confidences': confidences, 'mandat': sum(len(v['mandat']) for v in vus), 'lignes': lignes[:30], 'points': points,
            'references': [r['brut'] for t, m in points if m in ('aucun_texte', 'reference_non_lue') for r in _references(t)]}


_OUTILS_LANGUE = frozenset('dans pour avec sans sous vers chez cette elle elles leur leurs vous nous votre notre etre sont etait avoir expire echeance dossier depuis avant apres'.split())


def _releve(phrase, fiches):
    """La phrase rapporte une donnée du cabinet (échéance d'agenda, titre d'actualité, fil de courriel) : ses mots, ses chiffres et ses durées sont ceux d'UNE même fiche."""
    p = re.sub(r'https?://\S+|\]\([^)]*\)', ' ', str(phrase))
    mots = {x[:6] for x in re.findall(r'[a-z]{4,}', _plat(p)) if x not in _OUTILS_LANGUE}
    chiffres = {int(x) for x in re.findall(r'\d+', p) if len(x) < 9}
    if not mots:
        return True
    return any(chiffres <= n and len(mots & m) >= .75 * len(mots) and set(durees(phrase)) <= d for m, n, d in fiches)


def _fiches(donnees):
    """Une fiche par enregistrement des données transmises à l'IA : [(mots, nombres, durées)]."""
    out = []

    def lire(x):
        if isinstance(x, dict):
            textes = [str(k) for k in x] + [str(v) for v in x.values() if isinstance(v, (str, int, float))]
            t = ' . '.join(textes)
            out.append(({y[:6] for y in re.findall(r'[a-z]{4,}', _plat(t))}, {int(y) for y in re.findall(r'\d+', t) if len(y) < 9}, set(durees(t))))
            for v in x.values():
                if isinstance(v, (dict, list)):
                    lire(v)
        elif isinstance(x, list):
            for v in x:
                lire({'': v} if isinstance(v, str) else v)
    lire(donnees)
    return out


def interne(desk, texte, donnees, matter=''):
    """Compte rendu interne (briefing, bilan, résumé de discussion ou de dossier) : ce qu'il rapporte des données du cabinet reste ; une règle de droit ajoutée par l'IA
    sans texte lu part, et le point est dit ouvert. Ligne par ligne : la mise en forme est gardée."""
    texte = str(texte or '')
    lus, fiches = _lues(desk, texte, (), matter), _fiches(donnees)
    garde, ouverts = [], []
    for ligne in texte.split('\n'):
        if not normative(ligne) and not citations(ligne) or _releve(ligne, fiches):
            garde.append(ligne)
            continue
        v = passer(ligne, 'Compte rendu interne', lus, [])
        if not v['retires']:
            garde.append(ligne)
            continue
        ouverts += [x for x in v['retires'] if x not in ouverts]
        reste = v['texte'].strip() if not v['vide'] else ''
        if re.search(r'[a-z]{3}', _plat(reste)):
            garde.append(reste)
    if ouverts:
        _noter(desk, 'verrou135', {'etat': 'SOURCE_INSUFFISANTE', 'retires': len(ouverts), 'signales': 0, 'confidences': 0})
        garde += ['', 'Points de droit laissés ouverts :'] + ['- %s : %s.' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in ouverts[:8]]
    return '\n'.join(garde)


# Champs d'un résultat qui ne sont pas de la prose de l'IA : identifiants, extraits recopiés des pièces, codes.
_HORS_PROSE = re.compile(r'(?:^|_)(?:ids?|uid|url|path|type|status|statut|kind|genre|role|date|day|quote|excerpt|extrait|citation|verbatim|anchor|ancre|filename|nom_fichier|style|sha256|reference|references)$', re.I)


def separer(sources):
    """(textes de droit lus à une source officielle, pièces) d'un jeu de sources transmis à l'IA."""
    droit, pieces = [], []
    for s in sources or ():
        if not isinstance(s, dict):
            continue
        texte = str(s.get('texte') or s.get('excerpt') or s.get('extrait') or s.get('content') or '')
        titre = str(s.get('titre') or s.get('title') or s.get('subject') or s.get('path') or '')
        if s.get('kind') in SORTES_DROIT or s.get('kind') in ('official_legal_source', 'legal_lead'):
            droit.append({'id': str(s.get('id') or ''), 'titre': titre, 'reference': str(s.get('reference') or titre), 'texte': texte, 'url': str(s.get('url') or s.get('path') or ''),
                          'sur': s.get('kind') == 'official_legal_source' or s.get('officially_verified') is True or s.get('sur') is True})
        else:
            pieces.append({'titre': titre, 'texte': texte})
    return droit, pieces


def structure(desk, resultat, consigne, sources=(), textes=(), matter='', externe=False, champs=None, exiger=False, rapporte=False):
    """Même passage pour un résultat à champs (analyse, matrice, projet d'acte, proposition de révision) : chaque texte écrit par l'IA est relu à sa place.
    Interne : la règle sans texte lu laisse la place au point resté ouvert. Externe : elle est retirée ; ``exiger`` arrête alors le travail (``Stop``).
    ``champs`` : noms des seuls champs relus ; ``rapporte`` : fiche ou compte rendu, ce qui vient mot pour mot d'une pièce transmise reste. Rend le bilan ; ``resultat`` est modifié."""
    droit, pieces = separer(sources)
    pieces.append({'titre': '', 'texte': str(consigne)})
    prose = []

    def lire(x, cle, poser):
        if isinstance(x, dict):
            for k in list(x):
                lire(x[k], k, lambda v, x=x, k=k: x.__setitem__(k, v))
        elif isinstance(x, list):
            for i, y in enumerate(x):
                lire(y, cle, lambda v, x=x, i=i: x.__setitem__(i, v))
        elif isinstance(x, str) and len(x) > 24 and ' ' in x.strip() and not _HORS_PROSE.search(cle) and (champs is None or cle in champs):
            prose.append((x, poser))
    lire(resultat, '', lambda v: None)
    lus = droit + list(textes)
    lus += _lues(desk, '\n'.join(t for t, _ in prose), lus, matter, exiger)      # un acte est préparé en file : le temps d'une lecture à la source est acquis
    vus = []
    fiches = _fiches([p['texte'] for p in pieces]) if rapporte else []
    for texte, poser in prose:
        if fiches and _releve(texte, fiches):
            continue
        v = _relu(texte, consigne, pieces, lus, externe)
        vus.append(v)
        if v['texte'] != texte:
            reste = v['texte'].strip()
            ouverts = ['%s : %s.' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in v['retires'][:3]]
            poser(reste if externe else ' '.join([reste] * bool(reste) + ouverts))
    bilan = _bilan(desk, vus, externe)
    bilan.pop('points')
    if exiger:
        arreter(bilan)
    return bilan


def proposition(desk, ancien, nouveau, contrat=False, textes=(), matter='', pieces=()):
    """'' si la modification proposée peut être montrée, sinon le motif. Ce que l'avocat a déjà écrit n'est pas remis en cause : seule une règle NOUVELLE, sans texte lu, écarte la proposition.
    Une proposition n'est jamais corrigée à moitié. ``pieces`` : ce que le client a confié n'entre pas dans un document destiné à un tiers."""
    if pieces and retirer_confidences(str(nouveau or ''), pieces, 'Rédige un courrier à la partie adverse.')[1]:
        return 'Une confidence du client y figurerait'
    avant, neuves = _plat(ancien), []
    cites = lambda t: {(r.get('code'), r.get('numero')) for c in citations(t) for r in c['references']}   # noqa: E731
    refs = cites(ancien)
    for _, _, phrase in _positions(str(nouveau or '')):
        connues = cites(phrase) <= refs and set(durees(phrase)) <= set(durees(ancien))
        if _plat(phrase).strip() not in avant and not (connues and normative(ancien)):
            neuves.append(phrase)
    texte = ' '.join(neuves)
    if not texte:
        return ''
    lus = list(textes) + _lues(desk, texte, textes, matter)
    _, retires, _ = verrou_droit(texte, lus, clauses=contrat)
    return ' ; '.join('%s : %s' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in retires[:3])


def est_contrat(titre_ou_debut):
    """Le document lui-même (son nom, sa première ligne) est un contrat."""
    return any(_CONTRATS.fullmatch(m) for m in re.findall(r"[a-zà-ÿ]{3,}(?: g[ée]n[ée]rales)?", str(titre_ou_debut or '')[:400].lower()))


def motif_arret(v):
    """Ce qui empêche l'écrit de partir, du plus au moins grave pour le client."""
    return 'mandat_du_client_a_verifier' if v.get('mandat') else 'source_juridique_non_verifiee' if v['retires'] else 'confidence_retiree_a_relire'


def arreter(bilan):
    """Un écrit destiné à un tiers n'est pas créé incomplet : le travail s'arrête, et dit pourquoi."""
    if not bilan['word']:
        from .common import Stop
        raise Stop(motif_arret(bilan))


def _references(texte):
    from .references56108 import extraire
    return extraire(texte)


def document(desk, doc, consigne, pieces=(), textes=(), matter='', externe=True):
    """Même passage, paragraphe par paragraphe, pour un document structuré ({'paragraphes': [{'style', 'texte'}], 'a_completer'}). Un intertitre resté sans texte part aussi.
    ``doc['verrou135']`` : {'etat', 'word', 'retires', 'lignes'} ; les passages confiés n'y figurent que pour l'avocat."""
    entier = '\n'.join(str(p.get('texte') or '') for p in doc['paragraphes'])
    textes = list(textes) + _lues(desk, entier, textes, matter, externe)
    garde, vus = [], []
    for p in doc['paragraphes']:
        if p.get('style') in ('titre', 'intertitre'):
            garde.append(p)
            continue
        v = _relu(str(p.get('texte') or ''), consigne, pieces, textes, externe)
        vus.append(v)
        if v['texte'].strip():
            garde.append({**p, 'texte': v['texte'].strip() if v['texte'] != p.get('texte') else p['texte']})
    if len(garde) != len(doc['paragraphes']):
        garde = [p for i, p in enumerate(garde) if p.get('style') != 'intertitre' or i + 1 < len(garde) and garde[i + 1].get('style') not in ('titre', 'intertitre')]
    doc['paragraphes'] = garde
    doc['verrou135'] = _bilan(desk, vus, externe)
    points = doc['verrou135'].pop('points')
    if points:
        doc['a_completer'] = list(doc.get('a_completer') or []) + ['Point de droit laissé ouvert — %s : %s.' % (t, dire_motif(t, m)) for t, m in points[:12]]
    return doc


def pieces_du_contexte(ctx):
    """Textes d'un contexte de rédaction (extraits, courriels, pièces jointes…) sous la forme attendue par le verrou."""
    out = []

    def lire(x, titre=''):
        if isinstance(x, dict):
            nom = str(x.get('titre') or x.get('nom') or x.get('objet') or x.get('subject') or x.get('path') or x.get('source') or titre)
            for cle, v in x.items():
                if isinstance(v, str) and len(v) > 40:
                    out.append({'titre': nom[:160], 'texte': v})
                elif isinstance(v, (dict, list)):
                    lire(v, nom)
        elif isinstance(x, list):
            for v in x:
                lire(v, titre)
    lire(ctx or {})
    return out[:200]


class EnDirect:
    """Écriture en direct : une phrase ne paraît qu'une fois finie et relue. Ce qui est retenu n'a jamais été affiché."""

    def __init__(self, textes=(), pieces=(), question='', reponse=False):
        self.textes, self.pieces, self.question, self.reponse = list(textes), list(pieces), str(question), reponse
        self.faits = _plat(' \n '.join(str(p.get('texte') or '') for p in self.pieces) + ' ' + self.question)
        self.tampon, self.retires, self.signales, self.clos, self.commence = '', [], [], False, False

    def _laisser(self, phrase):
        if not normative(phrase, self.faits):
            return True
        geste, motif = juger(phrase, self.textes, (), self.faits)
        if geste == 'retirer':
            dit = point(phrase, motif, preuves(self.textes))
            if (dit, motif) not in self.retires:
                self.retires.append((dit, motif))
            return False
        if geste == 'signaler':
            self.signales.append((' '.join(phrase.split())[:200], motif))
        return True

    def _passer(self, texte):
        out, fin = [], 0
        for a, b, phrase in _positions(texte):
            entre = texte[fin:a]
            if self._laisser(phrase):
                out.append(entre + texte[a:b])
            elif '\n' in entre:
                out.append(entre)
            fin = b
        rendu = ''.join(out) + texte[fin:]
        rendu = rendu if self.commence else rendu.lstrip()          # la première phrase retenue ne laisse pas de lignes vides en tête
        self.commence = self.commence or bool(rendu)
        return rendu

    def pousser(self, morceau):
        self.tampon += morceau
        places = list(_positions(self.tampon))
        if len(places) < 2:
            return ''
        coupe = places[-1][0]
        pret, self.tampon = self.tampon[:coupe], self.tampon[coupe:]
        return self._passer(pret)

    def finir(self):
        """Fin du texte ; pour une réponse à l'avocat, dit en clair ce qui n'a pas été conclu."""
        if self.clos:
            return ''
        self.clos, reste, self.tampon = True, self._passer(self.tampon), ''
        if self.reponse and self.retires:
            reste += ('\n\n' if self.commence else '') + '%s\n%s' % (ABSENCE, '\n'.join('- %s : %s.' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in self.retires[:6]))
        return reste

    def lignes(self):
        return ['%s : %s ; phrase non écrite.' % (t[0].upper() + t[1:], dire_motif(t, m)) for t, m in self.retires[:6]] + ['À relire avant usage : « %s » (%s).' % (p, MOTIFS[m]) for p, m in self.signales[:6]]


# ------------------------------------------------------------------------------------------------ fin d'une réponse
SORTES_DROIT = frozenset({'droit', 'reference_officielle', 'source_juridique_verifiee', 'piste_juridique_a_verifier'})
LECTURES = 6                 # textes demandés à une source distante pour une réponse
LECTURES_LOCALES = 24        # la copie des codes officiels est sur le poste : une assignation peut citer une douzaine d'articles


def _codes_possibles(texte, ref, textes):
    """Codes à essayer pour un article écrit sans le sien (« sous réserve de l'article L. 622-17 », « du même code ») : ceux de la phrase, sinon le dernier nommé avant, sinon ceux des textes lus."""
    toutes = [r for r in _references(texte) if r['type'] == 'article' and r['code']]
    phrase = next(((a, b) for a, b, _ in _decoupe(texte) if a <= ref['debut'] < b), (0, 0))
    ici = {r['code'] for r in toutes if phrase[0] <= r['debut'] < phrase[1]}
    avant = [r['code'] for r in toutes if r['debut'] < ref['debut']][-1:]
    return [x for x in (ici, set(avant), {r['code'] for d in textes for r in _references('%s %s' % (d.get('reference') or '', d.get('titre') or '')) if r['type'] == 'article' and r['code']}) if x]


def _article_local(source, texte, ref, textes):
    """L'article dans la copie du poste ; sans code écrit, un seul des codes essayés doit le contenir : on ne devine pas entre deux."""
    if ref['type'] != 'article':
        return None
    def lire(code):
        a = source.article({'code': code, 'num': ref['numero']})
        return a if a and not a.get('erreur') and a['texte'] and a['date_debut'] <= _aujourdhui() < a['date_fin'] else None
    if ref['code']:
        return lire(ref['code'])
    if not re.match(r'[LRDA]', ref['numero']):      # « article 1240 » seul existe dans dix codes
        return None
    for codes in _codes_possibles(texte, ref, textes):
        trouves = [a for a in map(lire, sorted(codes)) if a]
        if trouves:
            return trouves[0] if len(trouves) == 1 else None
    return None


def lire_manquantes(desk, texte, textes, role='', matter='', distant=True):
    """Textes que la réponse cite et que personne n'a lus : la copie locale d'abord, puis la source officielle connectée. Seule la référence part, jamais la question."""
    from . import legi56126 as L
    from .citations134 import non_lues
    lus, reste = [], []
    source = L.ConnecteurLocal(desk.c) if L.etat(desk.c)['articles'] else None
    for r in non_lues(texte, preuves(textes))[:LECTURES_LOCALES]:
        a = _article_local(source, texte, r, preuves(textes)) if source else None
        if a:
            titre = 'Article %s, %s' % (a['num'], a['code'])
            lus.append({'id': 'V%d' % (len(lus) + 1), 'titre': titre, 'reference': titre, 'texte': a['texte'], 'url': a['source_url'], 'sur': True, 'version': 'en vigueur depuis le ' + a['date_debut']})
        else:
            reste.append(r['brut'])
    if reste and distant:
        from .ancrage131 import references_demandees
        trouves, _ = references_demandees(desk, getattr(desk, 'mission_owner567', 'cabinet'), role, ' ; '.join(reste[:LECTURES]), matter)
        lus += [{'id': 'V%d' % (len(lus) + n), 'titre': s['title'], 'reference': s['reference'], 'texte': s['excerpt'], 'url': s.get('url') or '', 'sur': True, 'version': str(s.get('date') or '')} for n, s in enumerate(trouves, 1)]
    return lus


def _aujourdhui():
    from datetime import date
    return date.today().isoformat()


def comparer(modele, texte, textes, pieces=()):
    """Verdicts de l'IA sur les phrases qui citent un texte lu (``citations134``) ; [] si elle ne répond pas : les phrases restent alors « à relire »."""
    from .citations134 import controler
    from .travail133 import SYSTEME, _fondee, _objet, _simple

    def fondee(extrait, t):
        return len(_simple(extrait).split()) >= 4 and _fondee(extrait, ' %s ' % _simple(t))

    def appeler(systeme, demande, schema):
        return modele.complete([{'role': 'system', 'content': systeme}, {'role': 'user', 'content': demande}], temperature=0, max_tokens=4000, json_schema=schema)
    return controler(texte, preuves(textes), appeler, SYSTEME, _objet, fondee, pieces=[{'id': 'P%d' % n, 'titre': str(p.get('titre') or ''), 'texte': str(p.get('texte') or '')} for n, p in enumerate(pieces, 1)])


def _connue_sans_code(brute, lus, reponse):
    """« article 9 de (code non précisé) » : une clause du contrat, ou un article lu dont le texte est nommé juste après."""
    from .citations134 import clause_d_une_piece
    m = re.search(r'(?:articles?|art\.)\s*((?:[LRD]\.?\s?)?\d[\d\-]*)', brute, re.I) if brute.endswith('(code non précisé)') else None
    if not m:
        return False
    places = [x.start() for x in re.finditer(r'(?:articles?|art\.)\s*%s(?![\d\-])' % re.escape(m[1]), reponse, re.I)]
    num = _plat(m[1]).replace(' ', '').replace('.', '')
    lu_ici = any(re.search(r'\barticle %s\b(?!-)' % re.escape(num), _plat(d['reference']).replace('. ', '').replace('.', '')) for d in lus)
    return bool(places) and all(clause_d_une_piece(reponse, i) or lu_ici for i in places)


_LOI_NOMMEE = re.compile(r"\b(?:code|loi|d[ée]cret|ordonnance|directive|r[èe]glement|convention|cpc|cgi|rgpd|cass|constitution)\b|\b[LRDA]\.? ?\*?\d", re.I)


def _article_du_document(brute, propres):
    """« article 5 », « articles 3 et 4 » : les articles du contrat ou des statuts, écrits ou lus ici ; aucune loi n'est nommée."""
    dit = brute.replace('(code non précisé)', '')
    numeros = re.findall(r'\d+(?:[.\-]\d+)*', dit)
    rangs = [int(n) for n in propres if n.isdigit()]
    dernier = max(rangs) if len(rangs) >= 3 else 0      # un vrai plan numéroté : « 3.4 » et l'article dont le titre est écrit autrement en font partie
    return bool(numeros) and not _LOI_NOMMEE.search(dit) and all(n in propres or int(re.match(r'\d+', n)[0]) <= dernier for n in numeros)


def _sans_fausse_alerte(limites, textes, reponse='', pieces=()):
    """Un texte lu à la source officielle n'est ni « absent des sources » ni remplacé par un connecteur que personne n'a activé."""
    from .juridique5649 import unsourced_references
    from .travail133 import articles_internes
    lus, propres = preuves(textes), articles_internes(reponse) | articles_internes('\n'.join(str(p.get('texte') or '') for p in pieces))
    if not lus and not propres:
        return limites
    sources, out, tete = {'sources': [{'titre': d.get('titre') or '', 'reference': d['reference'], 'extrait': d['texte']} for d in lus]}, [], 'Référence(s) à vérifier, absente(s) des sources juridiques consultées : '
    for x in limites:
        if lus and str(x).startswith('Recherche juridique avant rédaction : aucun connecteur utilisable'):
            continue
        if str(x).startswith(tete):
            restent = [r for r in (y.rstrip(' ,;.') for y in x[len(tete):].split(' ; ')) if not _article_du_document(r, propres) and unsourced_references(r, sources) and not _connue_sans_code(r, lus, reponse)]
            if not restent:
                continue
            x = tete + ' ; '.join(restent)
        out.append(x)
    return out


def finir(desk, modele, result, question, sources, textes, controle, calculs=(), voix=False, matter=''):
    """Passage obligatoire de ``workspace.chat`` : lit ce que la réponse cite, compare, puis verrouille. Modifie ``result`` (réponse, limites, ``verrou135``)."""
    from .arret5643 import STOP_CODES
    from .common import Stop
    from .i18n5631 import role
    from .navigation133 import tr
    from .travaux135 import accorder_consoeur, oublis
    texte, complet = accorder_consoeur(question, str(result.get('answer') or '')), bool(controle)
    textes = list(controle.get('textes') or ()) + list(textes)
    verdicts, constats = list(controle.get('verdicts') or ()), list(controle.get('constats') or ())
    pieces = list(controle.get('classees') or controle.get('pieces') or ()) or [{'titre': str(s.get('path') or s.get('subject') or s.get('title') or ''), 'texte': str(s.get('excerpt') or '')} for s in sources if s.get('kind') not in SORTES_DROIT]
    pieces.append({'titre': '', 'texte': str(question)})
    if not complet:      # 5.6.135 (CAL-1) : une opération écrite par l'IA est refaite par le programme ; un nombre des pièces n'est jamais changé
        from .calculs133 import refaire
        texte, refaits = refaire(texte, '\n'.join(p['texte'] for p in pieces))
        result.setdefault('limits', []).extend(tr('Calcul refait par AxiorHub : « %s » remplacé par « %s ».') % x for x in refaits)
    if citations(texte):
        def garder(appel, defaut):
            try:
                return appel()
            except Stop as ex:
                if str(ex).split(':')[0] in STOP_CODES:
                    raise
                motif = str(ex).split(':')[0]
            except Exception as ex:   # noqa: BLE001 — sans lecture ni comparaison, la phrase est retirée ou signalée ; jamais tenue pour bonne
                motif = type(ex).__name__
            _noter(desk, 'verrou135_lecture', {'motif': motif})
            return defaut
        lus = garder(lambda: lire_manquantes(desk, texte, textes, role(), matter, distant=not voix), [])
        textes += lus
        sources += en_sources(lus)
        result['source_ids'] = list(result.get('source_ids') or []) + [d['id'] for d in lus]
        if not complet and not voix and preuves(textes):
            verdicts = garder(lambda: comparer(modele, texte, textes), [])
            for x in verdicts:      # phrase inexacte : la correction fondée sur le texte la remplace ; elle est montrée
                if x['etat'] in ('contraire', 'approximative') and x['correction'] and texte.count(x['phrase']) == 1:
                    texte = texte.replace(x['phrase'], x['correction'])
                    result.setdefault('limits', []).append(tr('Phrase corrigée d’après le texte de %s, qui dit : « %s ».') % (x['reference'], x['extrait'][:200]))
                    x.update(phrase=x['correction'], etat='verifiee')
    elif not complet and not voix:
        verdicts = []
    v = passer(texte, question, textes, pieces, verdicts, calculs, constats)
    from . import alje135
    from . import mentions135
    vous = mentions135.a_controler(question, v['texte']) if controle and controle.get('francais', True) else []      # ce qu'un programme ne sait pas constater dans cet acte
    absentes = mentions135.points(desk.c, question, v['texte'], pieces) if controle and controle.get('francais', True) else []      # liste de contrôle de l'acte, cherchée dans le texte final
    alertes = alje135.alertes([*(controle.get('alje') or []), *absentes], question) if controle else []      # 5.6.135 (ALJE) : ce que la demande ou le projet heurte, du plus grave au moins grave
    autres_ok = v['word']      # la décision de l'avocat sur une règle grave ne lève que cette suspension-là
    if any(a['bloque'] for a in alertes):
        v['etat'], v['word'] = 'BLOQUE_GRAVE', False
    montre, lignes = presenter(v, tr)
    if not complet and not voix and v['destination'] != 'externe' and preuves(textes):
        from .delais135 import candidates
        possibles = [x for x in candidates(v['texte'], [p['texte'] for p in pieces])]
        montre += ('\n\n' + '\n'.join('- ' + x for x in possibles)) if possibles else ''
    result['answer'] = v['texte'] if complet else montre
    from .delais135 import repos
    suite = _sans_fausse_alerte(list(result.get('limits') or []), textes, v['texte'], pieces)
    feries = [x for x in (repos(v['texte'], [p['texte'] for p in pieces]) if not voix else []) if not any('« %s »' % x[3:].split(' est un ')[0] in y for y in suite)]      # le contrôle du travail complet l'a déjà dit
    from . import echeances135
    dues = echeances135.lignes(echeances135.calculer(question, pieces[:-1], textes, _aujourdhui()), tr) if not voix else []      # l'intimé qui veut relire « fin janvier » : l'échéance passe avant tout le reste
    manque_acte = oublis(question, v['texte'], len(preuves(textes)), tr) if not voix else []
    result['limits'] = alje135.lignes(alertes, tr) + dues + manque_acte + ([tr('À vérifier vous-même dans cet acte : %s.') % ' ; '.join(vous)] if vous else []) + lignes + feries + suite + (alje135.ecartees(controle.get('alje') or [], tr) if controle else [])
    tete = montre[:len(montre) - len(v['texte'])].strip() if v['retires'] and not v['vide'] else (montre if v['retires'] else '')
    if alertes:
        result['alje135'] = alertes
        _noter(desk, 'alje135', {'alertes': len(alertes), 'suspendu': any(a['bloque'] for a in alertes), 'maintenu': any(a.get('maintenu') for a in alertes)})
    result['verrou135'] = {'etat': v['etat'], 'destination': v['destination'], 'word': v['word'], 'autres_ok': autres_ok, 'tete': tete, 'empreinte': empreinte(result['answer'])}
    _noter(desk, 'verrou135', {'etat': v['etat'], 'retires': len(v['retires']), 'signales': len(v['signales']), 'confidences': len(v['confidences'])})
    if not voix:
        from .ia_travaux134 import manque
        dit = manque(desk, getattr(modele, 'cfg', None) or {}, question)
        result['limits'] += [dit] * bool(dit)
    return result

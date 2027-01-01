"""5.6.134 (J134-03, 04 et 06) : ce que le programme relit lui-même dans un texte rendu, sans IA.

- durées : un nombre de jours écrit à côté de deux dates est recompté ; les deux conventions sont montrées, aucune n'est choisie à la place de l'avocat ;
- jour de la semaine : « mercredi 30 décembre 2025 » alors que c'est un mardi ;
- conditions du client : un accord donné sous réserve, repris sans sa réserve ;
- secret : ce qui figure seulement dans les notes confidentielles et se retrouve dans un document destiné à un tiers ;
- mots étrangers restés dans un texte français ;
- statut : « contrôlé » n'est dit que si tout a vraiment été contrôlé, et par qui.
Chaque constat est une question posée à l'avocat : rien n'est corrigé ni bloqué ici. Fonctions pures, sans réseau, sans fichier, sans horloge."""
import hashlib
import re

from . import calculs133 as K, verifs134 as V
from .ecarts133 import _simple as _sans_accent

_DATE = K._DATE.replace('(', '(?:').replace('(?:?:', '(?:')
_INTERVALLE = re.compile(r"\b(?:du|entre le)\s+(%s|\d{1,2}(?:er)?)(?:\s*\([^)]{0,60}\))?[^.;\n|]{0,60}?\s+(?:au|jusqu.au|et le)\s+(%s)" % (_DATE, _DATE), re.I)
_NOMBRES = dict(zip('deux trois quatre cinq six sept huit neuf dix onze douze treize quatorze quinze seize vingt trente'.split(), list(range(2, 17)) + [20, 30]))
_JOURS = re.compile(r"(?<![\d,.])(\d{1,3}|%s)\s+(jours|semaines)\b(\s+et\s+demie?)?(?!\s+(?:ouvr|après|avant|francs))" % '|'.join(_NOMBRES), re.I)
_SEMAINE = re.compile(r"\b(%s)\s+(%s)" % ('|'.join(K.JOURS), _DATE), re.I)


def _simple(texte):
    """Minuscules sans accent, un seul espace entre les mots, sans ponctuation."""
    return ' '.join(re.findall(r'\w+', _sans_accent(str(texte or '').replace('œ', 'oe'))))


def _nu(texte):
    return re.sub(r'\*\*|__', '', str(texte or ''))


def _bornes(a, b, annee):
    m = re.fullmatch(K._DATE, b.strip(), re.I)
    if not m:
        return None, None
    an = m[3] or (str(annee) if annee else '')
    if not an:
        return None, None
    a = a.strip()
    if re.fullmatch(r'\d{1,2}(?:er)?', a):
        a += ' ' + m[2]
    return K.en_date(a if re.search(r'\d{4}$', a) else a + ' ' + an), K.en_date(b.strip() if m[3] else b.strip() + ' ' + an)


def annee_probable(texte):
    """L'année la plus citée dans les dates du texte : elle ne compte que pour un 29 février."""
    ans = re.findall(r'(?:%s)\s+(\d{4})' % K._MOIS, str(texte or ''), re.I)
    return int(max(sorted(set(ans)), key=ans.count)) if ans else None


def durees(texte, annee=None, reference=''):
    """[(ce qui est écrit, les deux comptes)] : durée qui n'est ni l'écart entre les deux dates voisines, ni comptée « inclus » par une pièce."""
    nu, out = _nu(texte), []
    inclus = bool(re.search(r'\binclus|y compris le jour', str(reference), re.I))
    for m in _INTERVALLE.finditer(nu):
        d, f = _bornes(m[1], m[2], annee)
        if not d or not f or f <= d:
            continue
        n = (f - d).days
        suite = re.split(r'\n\s*\n', nu[m.end():m.end() + 200])[0]
        autre = _INTERVALLE.search(suite)
        for j in _JOURS.finditer(suite[:autre.start()] if autre else suite):
            dit = int(j[1]) if j[1].isdigit() else _NOMBRES[j[1].lower()]
            if j[2].lower() == 'semaines':
                if abs(dit * 7 + (3.5 if j[3] else 0) - n) >= 7:
                    out.append((' '.join((m[0] + ' … ' + j[0]).split())[:140], _comptes(n)))
            elif dit == n + 1 and not inclus:      # « inclus » écrit par l'IA seule n'est pas une règle du contrat
                out.append((' '.join((m[0] + ' … ' + j[0]).split())[:140], _comptes(n)))
            break
    return list(dict.fromkeys(out))


def _comptes(n):
    return '%d jours, jour de départ non compté ; %d si les deux jours comptent' % (n, n + 1)


def jours_faux(texte):
    """[(date écrite, jour juste)] : le jour de la semaine ne correspond pas à la date complète."""
    out = []
    for m in _SEMAINE.finditer(_nu(texte)):
        d = K.en_date(m[2])
        if d and K.JOURS[d.weekday()] != m[1].lower():
            out.append((' '.join(m[0].split()), K.JOURS[d.weekday()]))
    return list(dict.fromkeys(out))


_FACTEUR = re.compile(r'\bjours?\b|\btaux\b|\bnombre\b|\bdur[ée]e|\bquantit|\bbase\b|%', re.I)      # une ligne de calcul, pas une somme à additionner


def totaux(texte):
    """[(total écrit, « somme juste (détail) »)] : la ligne « Total » d'un tableau n'est pas la somme de sa colonne. Un tableau qui déduit une somme n'est pas jugé."""
    out, lignes = [], []
    for ligne in _nu(texte).split('\n') + ['']:
        if ligne.strip().startswith('|'):
            lignes.append([c.strip() for c in ligne.strip().strip('|').split('|')])
            continue
        corps, lignes = [x for x in lignes[1:] if not all(re.fullmatch(r':?-+:?|', c) for c in x)], []
        if len(corps) < 3 or not re.match(r'\W*total\b', corps[-1][0], re.I) or any(K._DEDUIT.search(x[0]) or _FACTEUR.search(x[0]) or re.match(r'\W*(?:sous-)?total', x[0], re.I) for x in corps[:-1]):
            continue
        for i, dit in enumerate(corps[-1][1:], 1):
            m, valeurs = re.fullmatch(r'\W*(%s)\s*(?:€|euros?|h|heures?|jours?)\W*' % K._NOMBRE, dit, re.I), [K._CELLULE.match(x[i]) if i < len(x) else None for x in corps[:-1]]
            if m and all(valeurs):
                nombres = [K._nombre(v[1]) for v in valeurs]
                if abs(sum(nombres) - K._nombre(m[1])) > K.Fraction(1, 100):
                    out.append((m[1], '%s (%s)' % (K.montant(sum(nombres)), ' + '.join(K.montant(n) for n in nombres[:12]) + (' + …' if len(nombres) > 12 else ''))))
    return out


_ANGLAIS = re.compile(r"\b(however|therefore|presumably|although|whereas|moreover|furthermore|because|should|would|between|without|either|neither|which|there|their|about|regarding|"
                      r"unless|until|thus|hence|likely|actually|basically|meanwhile|nevertheless)\b", re.I)
_ECRITURE = re.compile(r"[\u0400-\u04ff\u0600-\u06ff\u0900-\u097f\u3040-\u30ff\u4e00-\u9fff\uac00-\ud7af]+")


def mots_etrangers(texte, reference=''):
    """Mots anglais courants ou autre alphabet dans un texte français, absents de la demande et des pièces. Les citations entre guillemets sont laissées."""
    nu = re.sub(r'«[^»]{0,400}»|"[^"\n]{0,400}"', ' ', _nu(texte))
    connus = set(re.findall(r'\w+', str(reference or '').lower()))
    return list(dict.fromkeys(x for x in _ANGLAIS.findall(nu) + _ECRITURE.findall(nu) if x.lower() not in connus))


# ------------------------------------------------------------------------------------------------ conditions et secrets du client
_INTERNE = re.compile(r"confidentiel|[àa] (?:son|sa|leur|notre|l[’'])\s*(?:avocat|conseil)\w*|\binternes?\b|\bnotes?\b.{0,40}\b(?:client\w*|rendez|entretien|t[ée]l[ée]phon|appel|cabinet|avocat)|\binstructions?\b|\bconsignes? d[ue]\b|"
                      r"\bsuivi du dossier\b|\b(?:point|entretien|[ée]change|rendez-vous|appel) avec\b(?! (?:l[’'])?(?:adversaire|partie adverse|confr[èe]re|expert))|\bnotes? (?:au|du|de) (?:dossier|suivi)\b", re.I)
# 5.6.135 (cas P07) : le compte rendu d'une visite au cabinet est une note interne, quel que soit son titre
_VISITE = re.compile(r"\b(?:passage|visite|venue|re[çc]ue?s?)\b[^.;\n]{0,70}\b(?:au|dans le) cabinet\b|\bme (?:prie|demande|supplie|conjure) de ne (?:pas|rien)\b", re.I)
_ACCORD = re.compile(r"\b(?:accept\w+|d[’']accord|refus\w+|exig\w+|ne veu\w+ pas|ne souhait\w+ pas|pr[êe]te?s? [àa]|consen\w+|renonc\w+|tien\w* [àa]|veu\w+ bien|au (?:minimum|maximum)|pas (?:plus|moins) de|"
                     r"[àa] (?:la )?condition|sous r[ée]serve|sans que|sauf si|[àa] d[ée]faut)\b", re.I)
_RESERVE = re.compile(r"\b(?:[àa] (?:la )?condition|sous r[ée]serve|sans (?:que|cr[ée]er|reconna|pr[ée]judice|valoir)|sauf|seulement si|uniquement si|pas (?:un|de) pr[ée]c[ée]dent|si (?:et|elle|il|le|la|les|l[’']))", re.I)
_GARDE = re.compile(r"r[ée]serve|condition|pr[ée]c[ée]dent|sans (?:que|cr[ée]er|reconna|pr[ée]judice|valoir|engag)|exceptionnel|\bsauf\b|\bsi\b|\bs[’']il|titre (?:exceptionnel|commercial|gracieux)|subordonn|ne vaut pas|ne saurait valoir", re.I)
_VIDES = set('avec pour dans cette celui celle leurs leur elle elles nous vous mais plus moins sans sous être etre avoir faire dont tout tous toute toutes comme aussi alors ainsi après apres avant client cliente '
             'accepte accepter refuse refuser accord condition réserve reserve veut souhaite paiement payer verser euros jours mois lettre courrier père mere mère monsieur madame'.split())


_CALENDRIER = {_simple(x) for x in K.NOMS + K.JOURS} | {'periode', 'semaine', 'week'}


# 5.6.135 (ERR, P0-04) : une confidence se reconnaît à ce qu'elle dit, pas au titre de la pièce. « Clause de confidentialité » d'un contrat n'en est pas une.
_CONFIDENCE = re.compile(r"\bentre nous\b|\bgardez? (?:cel?a|[çc]a|le|la|cette information) (?:pour vous|confidentiel\w*)|\b[àa] titre (?:strictement )?confidentiel|\bconfidentiel(?:lement)?\s*:|(?:reste\w*|doit rester|strictement) confidentiel|"
                         r"\b(?:notre|mon|leur|son|votre) (?:plafond|plancher|dernier prix|prix (?:plancher|maximum|minimum)|limite|marge)\b|\bmarge de (?:n[ée]gociation|man[oœ]uvre)\b|\bdernier prix\b|"
                         r"\b(?:je|nous|on|le client|la cliente|il|elle) (?:peu\w+|pourr\w+|ir\w+|accepte\w+|serai\w* pr[êe]te?s?)[^.;\n]{0,50}\b(?:jusqu.[àa]|au (?:maximum|minimum|plus|moins)|pas (?:plus|moins))\b|"
                         r"\bbetween (?:us|you and me)\b|\b(?:our|my) (?:maximum|minimum|ceiling|floor|bottom line|walk-?away|reserve price)\b|\bprivileged and confidential\b|\bunter uns\b|\bentre nosotros\b", re.I)
_TAIRE = re.compile(r"\bne (?:(?:le|la|les|lui|leur|l[’']) ?){0,2}(?:en )?(?:r[ée]v[ée]l|dit|dis|communiqu|divulgu|mentionn|parl|transmet|signal|montr)\w*[- ]?(?:le|la|lui|leur)? ?(?:pas|rien|jamais|surtout)|\bsans (?:le|la|les|lui|leur) (?:dire|r[ée]v[ée]ler|communiquer)|"
                    r"\b(?:do not|don[’']t|never) (?:tell|disclose|reveal|share|mention)\b|\bnicht (?:mitteilen|offenlegen|weitergeben)\b|\bno (?:lo |la )?(?:revele|diga|comunique)", re.I)


# Les autres façons courantes de confier : mention en tête, « à ne pas transmettre », « entre vous et moi », position de négociation dite au conditionnel.
_MENTION = re.compile(r"^\W*(?:strictement |tr[èe]s |hautement )?(?:confidentiel(?:le)?s?|secret|confidential|vertraulich|confidencial|luottamuksellinen|(?:[àa] )?(?:usage|document|note) (?:strictement |purement )?interne)\b(?!\s+(?:du|de|des|m[ée]dical|professionnel|des affaires))", re.I)
_CONFIE = re.compile(r"\ben (?:toute |stricte )?confidence\b|\b(?:confi|dit|avou|r[ée]v[ée]l|indiqu|pr[ée]cis)\w* (?:en|sous le sceau du) secret\b|\bsous (?:le sceau du|r[ée]serve du) secret\b|\bpour (?:nous|vous|toi|moi|lui|elle) (?:seule?s?|uniquement)\b|"
                     r"\bentre (?:vous|toi) et (?:moi|nous)\b|\bque cela reste entre\b|\b[àa] garder (?:pour|secret|confidentiel)|\b(?:ma|mes) (?:limite|marge)s?\b|\bmon (?:plafond|plancher)\b|\b(?:[àa] )?usage (?:strictement |purement )?interne\b|\b(?:seulement|uniquement|r[ée]serv[ée]e?s?) (?:au|pour le|[àa] l[’'])\s?(?:cabinet|avocat|conseil)\b|"
                     r"\b(?:vrai|v[ée]ritable|r[ée]el|secret)s? (?:minimum|maximum|plancher|plafond|prix|seuil|objectif)|\b(?:minimum|maximum|plancher|plafond|prix|seuil|objectif)s? (?:acceptable|accept[ée]|admissible|secret|r[ée]el|qu[’'](?:il|elle) (?:accepte|vise))\w*|"
                     r"\bn[’'](?:est|sont) pas (?:au courant|inform[ée]e?s?)\b|\b(?:ignore\w*|ne sai\w+ pas) (?:encore )?que (?:notre client|le client|la client|nous|je)\w*|"
                     r"\bi (?:would|could|can) (?:accept|settle|go)\b|\boff the record\b", re.I)
_VERBES_TUS = r"(?:dire|r[ée]v[ée]ler|communiquer|divulguer|mentionner|soulever|aborder|parler|transmettre|signaler|montrer|[ée]voquer|informer|diffuser|partager|laisser (?:voir|entendre|para[iî]tre)|citer|[ée]crire|faire savoir|avouer|reconna[iî]tre)"
_NE_PAS = re.compile(r"\b(?:ne (?:surtout |jamais )?(?:pas|rien|jamais)|[àa] ne (?:surtout )?pas|sans(?: jamais)? (?=(?:le|la|les|lui|leur|en|l[’']) ?)|[ée]vite[rz]? (?:de|d(?=[’']))|surtout pas|il ne faut (?:pas|surtout pas|rien)|qu[’']il ne faut pas)[ ’']?(?:(?:le|la|les|lui|leur|en|l[’']) ?){0,3}%s\b" % _VERBES_TUS, re.I)
_POSITION = re.compile(r"\b(?:client\w*|mandant\w*|il|elle|ils|elles)\b[^.;\n]{0,60}\b(?:accepterai\w+|se contenterai\w+|consentirai\w+|(?:irai|monterai|descendrai|transigerai|signerai|paierai|c[ée]derai)\w+|(?:serai\w+|est|sont) (?:en r[ée]alit[ée] |au fond )?pr[êe]te?s? [àa]|pourrai\w+ (?:aller|"
                       r"monter|descendre|payer|verser|accepter|se contenter))\b[^.;\n]{0,70}\d", re.I)
_DE_L_ADVERSAIRE = re.compile(r"\badvers\w+|\bconfr[èe]re\b|\boffre\b|\bcontre-?proposition\b|\bproposition (?:de|du|re[çc]ue)\b|\bofficiel\w*\b", re.I)
_ACTE_COMMUN = re.compile(r"\b(?:contrat|bail|avenant|convention|accord|protocole|statuts|pacte|conditions g[ée]n[ée]rales|devis|facture|bon de commande|cahier des charges|politique|charte)\w*\b", re.I)

# 5.6.135 : ce que le client céderait, dit à la première personne : « au pire je paierais 5 000 euros »
_SOMME = r"\d[\d .\u00a0\u202f]*(?:,\d+)? ?(?:€|k€|euros?\b|%)"
_REPLI = re.compile(r"\b(?:au pire|dans le pire des cas|[àa] la (?:rigueur|limite)|(?:s[’']il|si) (?:le )?(?:faut|fallait)|si (?:vraiment|besoin|n[ée]cessaire|on m[’']y oblige|[çc]a (?:coince|bloque))|en dernier (?:recours|ressort)|pour en finir|quitte [àa]|faute de mieux)\b", re.I)
_CEDE = re.compile(r"\b(?:(?:me|nous) (?:contenterai\w+|suffirai\w+|satisferai\w+)|n[’'](?:irai|irais|irons|irions) pas (?:au[- ]del[àa]|plus (?:loin|haut|bas))|pas (?:au[- ]dessus|en dessous|au[- ]del[àa]) de|(?:pr[êe]te?s?|dispos[ée]e?s?) [àa] (?:l[âa]cher|c[ée]der|descendre|monter|aller))\b", re.I)
_MOI = re.compile(r"\b(?:je|nous|on|me)\b|\bj[’']", re.I)
_CONDITIONNEL = re.compile(r"\b(?:accepterai|paierai|payerai|verserai|irai|monterai|descendrai|transigerai|signerai|mettrai|l[âa]cherai|c[ée]derai|renoncerai|donnerai)(?:s|ons|ions|t)?\b", re.I)
_A_L_AVOCAT = re.compile(r"\bma[îi]tre\b|\bmon avocate?\b|\bnotre avocate?\b", re.I)


def _cede(x, a_l_avocat):
    return bool(re.search(_SOMME, x) and _MOI.search(x) and (_CEDE.search(x) or _CONDITIONNEL.search(x) and (a_l_avocat or _REPLI.search(x)) or _REPLI.search(x)))


# « une inquiétude que je n'ai pas osé dire devant les autres », « répondez à moi seule » : tout le message est confié, pas seulement cette phrase
_TOUT_CONFIE = re.compile(r"\b(?:r[ée]pon(?:dre|dez|ds)|[ée]cri(?:re|vez|s)|parle[rz]?|appele[rz]?|en parler) (?:qu[’'])?[àa] moi seule?\b|\bqu[’'][àa] moi seule?\b|\bpas os[ée]e?s? (?:(?:le |la |les |lui |leur |vous |en )*)(?:dire|parler|avouer|[ée]crire|[ée]voquer|aborder)\b|"
                          r"\b(?:je|nous) n[’'](?:en )?(?:ai|avons) (?:encore )?(?:parl[ée]|rien dit) (?:[àa] personne|(?:à|a|aux?) (?:mes |nos )?(?:autres|associ|cofondat|coll[èe]gue|conjoint|mari|femme|épou|époux|employeur|patron)\w*)|\b(?:sans que|avant que) (?:les autres|mes associ\w+|mon (?:mari|[ée]poux|associ[ée]|employeur|patron)|ma femme|mon [ée]pouse) (?:le|la|l[’'])? ?(?:sach|appren|ne le sach|ne l[’']appren)\w*", re.I)
_LIGNE_ENTETE = re.compile(r"^\W*(?:de|[àa]|date|objet|cc|envoy[ée]) ?:", re.I)


def _confidences(texte, titre=''):
    """[phrase] : les phrases confiées. « Ne le révélez pas » vise aussi la phrase d'avant ; « Confidentiel » en tête d'une note vise tout ce qui suit."""
    phrases, pris = _phrases(texte), set()
    commun = bool(_ACTE_COMMUN.search('%s %s' % (titre, phrases[0] if phrases else '')[:200]))       # un contrat marqué « confidentiel » est connu des deux parties
    recu = bool(_DE_L_ADVERSAIRE.search(str(titre)))
    ailleurs = commun or recu or bool(re.search(r'\bvotre client', str(texte or ''), re.I))       # « votre client » : c'est l'autre partie qui écrit
    a_l_avocat = bool(_A_L_AVOCAT.search(str(texte or '')[:400]))
    if not ailleurs and any(_TOUT_CONFIE.search(x) for x in phrases):
        return [x for x in phrases if not _LIGNE_ENTETE.search(x)]
    for i, x in enumerate(phrases):
        if _MENTION.search(x) and not commun:
            pris |= set(range(i, len(phrases))) if len(x.split()) <= 6 else {i}
        elif _CONFIDENCE.search(x) or not commun and _CONFIE.search(x) or not commun and not recu and _POSITION.search(x) or not ailleurs and _cede(x, a_l_avocat):
            pris.add(i)
        elif _TAIRE.search(x) or not commun and _NE_PAS.search(x):
            pris |= {i, max(0, i - 1)}
    return [phrases[i] for i in sorted(pris)]


def partager(pieces):
    """(ce qui ne doit pas sortir, ce qui peut être dit). Une note du client ou du cabinet reste interne en entier ; ailleurs, seules les phrases confiées le sont."""
    internes, dites = [], []
    for p in pieces:
        if p.get('ouverte') or p.get('reservee'):      # 5.6.135 : déjà classée phrase par phrase (``cloison135``)
            (dites if p.get('ouverte') else internes).append(p)
            continue
        if _INTERNE.search(str(p.get('titre') or '')) or _VISITE.search(str(p.get('texte') or '')) and not _DE_L_ADVERSAIRE.search(str(p.get('titre') or '')) and not _ACTE_COMMUN.search(str(p.get('titre') or '')):
            internes.append(p)
            continue
        c = _confidences(p.get('texte'), p.get('titre'))
        if c:
            internes.append({**p, 'texte': '\n'.join(c)})
            dites.append({**p, 'texte': '\n'.join(x for x in _phrases(p.get('texte')) if x not in c)})
        else:
            dites.append(p)
    return internes, dites


_ADRESSE_ECRITE = re.compile(r"\b\d{1,4}(?: ?(?:bis|ter|quater))?,? (?:rue|avenue|boulevard|place|chemin|route|quai|impasse|all[ée]es?|cours|square|passage|faubourg|mont[ée]e|zone)\b[^\n;.]{3,90}?\b\d{5} [A-ZÀ-Þ][\w'’\-]+(?:[ \-][A-ZÀ-Þ][\w'’\-]+){0,3}")
_IDENTITE_DUE = re.compile(r"\b(?:contrats?|bail|avenants?|conventions?|statuts|protocoles?|transactions?|licences?|cession|assignation|requ[êe]te|conclusions|proc[èe]s-verbal)\b", re.I)
_ADRESSE_TUE = re.compile(r"adresse[^.;\n]{0,60}\b(?:secr[èe]te?|confidentielle|ne (?:doit|soit|la|le|donnez|communiquez)|cach[ée]e|connaisse)|\b(?:ne|n[’'])[^.;\n]{0,40}\b(?:mon|notre|son) adresse", re.I)


def identites(internes, consigne):
    """5.6.135 : dans un acte ou un contrat, l'adresse et la qualité du client doivent figurer, même connues par une note d'entretien ; sauf s'il demande de les taire."""
    textes = [str(p.get('texte') or '') for p in internes]
    if not _IDENTITE_DUE.search(str(consigne or '')) or any(_ADRESSE_TUE.search(t) for t in textes):
        return []
    adresses = [m[0] for t in textes for m in _ADRESSE_ECRITE.finditer(t)]
    return [{'titre': '', 'texte': ' ; '.join(adresses + ['président présidente gérant gérante directeur directrice général générale représentant représentante associé associée'])}]


def pieces_internes(pieces):
    """Pièces, ou passages de pièces, qui viennent du client ou du cabinet : ils guident le travail et ne sortent pas."""
    return partager(pieces)[0]


def _phrases(texte):
    return [' '.join(x.split()) for x in re.split(r'(?<=[.;!?])\s+(?=[«"A-ZÀ-Þ0-9\-])|\n+', str(texte or '')) if x.strip()]


def conditions(pieces, limite=12):
    """[{'point', 'appui', 'phrase'}] : chaque accord, refus ou réserve écrit dans les notes du client, mot pour mot."""
    out = []
    for p in pieces_internes(pieces):
        for phrase in _phrases(p['texte']):
            if _ACCORD.search(phrase) and 15 <= len(phrase) <= 500 and all(x['phrase'] != phrase for x in out):
                out.append({'point': 'Instruction du client, à respecter avec sa condition : « %s »' % phrase, 'appui': str(p['id']), 'phrase': phrase})
    return out[:limite]


_CONSIGNE = re.compile(r"\b(?:appelez|pr[ée]venez|consultez|attendez|demandez|dites|parlez|r[ée]v[ée]lez|mentionnez|envoyez|faites|[ée]vitez|n[’'](?:envoyez|[ée]crivez|en parlez)|ne (?:le |la |les |lui |leur |me |m[’'])?\w+(?:ez|e|er)? (?:pas|rien|jamais))\b|"
                       r"\bavant (?:toute?|d[’'e]|que)\b|\bje (?:peux|veux|souhaite|pr[ée]f[èe]re|refuse|tiens|demande)\b|\bentre nous\b|\bconfidentiel", re.I)


_ENTETE = re.compile(r'\s*(?:courriel|message|note|lettre|compte rendu)\b[^.!?]{0,60}\b(?:du|de|le) \d{1,2}(?:er)? \w+ \d{4}', re.I)


def consignes(pieces, limite=12):
    """[(phrase, titre)] : ce que le client demande, limite ou confie, mot pour mot. L'écran les montre toujours ; rien ne dépend de ce que l'IA en a retenu."""
    out = []
    for p in pieces_internes([{**p, 'titre': '%s %s' % (p.get('titre') or p.get('nom') or '', str(p['texte'])[:160]), 'nom134': p.get('nom') or p.get('titre')} for p in pieces]):
        for phrase in (x.strip(' «»"“”') for x in _phrases(p['texte']) if not _ENTETE.match(x)):
            if (_ACCORD.search(phrase) or _CONSIGNE.search(phrase)) and 8 <= len(phrase) <= 500 and all(x[0] != phrase for x in out):
                out.append((phrase, str(p['nom134'])))
    return out[:limite]


def _rares(phrase, commun):
    return {m for m in re.findall(r'\w{4,}', _simple(phrase)) if m not in _VIDES | _CALENDRIER and not m.isdigit() and commun.count(' %s ' % m) <= 6}


def reserves_perdues(texte, pieces):
    """[phrase du client] : l'accord sous réserve est repris dans le texte, sans aucune réserve dans le même paragraphe ni le suivant."""
    commun, out = ' %s ' % _simple(' '.join(p['texte'] for p in pieces)), []
    blocs = [b for b in re.split(r'\n\s*\n', _nu(texte)) if b.strip()]
    for c in conditions(pieces):
        if not _RESERVE.search(c['phrase']) or not re.search(r'accept|accord|pr[êe]t|veut bien', c['phrase'], re.I):
            continue
        mots = _rares(_RESERVE.split(c['phrase'])[0], commun)
        repris = [i for i, b in enumerate(blocs) if len(mots & set(_simple(b).split())) >= min(2, len(mots)) and mots]
        if repris and not any(_GARDE.search(b) for i in repris for b in blocs[i:i + 2]):
            out.append(c['phrase'])
    return out


_SENSIBLE = re.compile(r"hospitalis\w*|traitement m[ée]dical\w*|maladie\w*|d[ée]pressi\w*|addict\w*|grossesse|enceinte|cancer\w*|psychiatr\w*|alcool\w*|s[ée]paration|licenci[ée]e?|surendett\w*|"
                       r"marge de (?:n[ée]gociation|man[oœ]uvre)|dernier prix|ne (?:lui |leur )?(?:pas )?(?:dis|dites|dire|r[ée]v[ée]l\w+)", re.I)
_NOM = re.compile(r"(?<=[a-zà-ÿ0-9,’'\-] )[A-ZÉÈÀÎÔ][\wéèêàçîïôû]{3,}(?:-[A-ZÉÈ][\wéèêàçîïôû]+)*")
_POUR_UN_TIERS = re.compile(r"\b(?:r[ée]dige\w*|[ée]cri\w+|pr[ée]pare\w*|r[ée]pond\w*|propose\w*|dresse\w*|fai\w+)\b[^.;:?!]{0,80}\b(?:lettre|courrier|courriel|mise en demeure|r[ée]ponse|assignation|"
                            r"conclusions|requ[êe]te|message|contre-?proposition|protocole|transaction)\b|\bdestin[ée]e?s? à un tiers\b|\bd[ée]claration de cr[ée]ance\b", re.I)


# 5.6.135 (ERR, P0-05 et 06) : la destination est décidée une fois, dans toutes les langues de l'application. Un acte ou un contrat part toujours à quelqu'un.
_VERBES = (r"(?:envoi(?:e|es)\b(?:-(?:lui|leur))?|envoyez\b(?:-(?:lui|leur))?|r[ée]dig\w*|[ée]cri\w+|pr[ée]par\w*|r[ée]pond\w*|propos\w*|dress\w*|[ée]tabli\w*|fai(?:s|tes|re)|g[ée]n[èe]r\w*|draft\w*|writ\w+|prepar\w+|reply|respond|send|entwirf|entwerfen|verfass\w*|schreib\w*|erstell\w*|"
           r"redact\w*|escrib\w*|prepar\w*|laadi\w*|kirjoita\w*|laati\w*)")
_POUR_NOUS = (r"(?:r[ée]sum[ée]\w*|synth[èe]se\w*|analyse\w*|notes?|m[ée]mo\w*|tableau\w*|liste\w*|chronologie\w*|compte[- ]rendu|commentaire\w*|avis|plan d|relecture|grille\w*|fiche\w*|consultation interne|point sur|"
              r"summary|analysis|memo|overview|timeline|checklist|zusammenfassung|vermerk|[üu]bersicht|resumen|an[áa]lisis|yhteenveto|muistio)")
_ECRITS = (r"(?:lettres?|courriers?|courriels?|e-?mails?|mails?|messages?|r[ée]ponses?|mises? en demeure|sommations?|assignations?|conclusions|requ[êe]tes?|m[ée]moires? (?:en|devant|au)|plaintes?|d[ée]clarations? de cr[ée]ances?|contre-?propositions?|"
           r"protocoles?|transactions?|contrats?|baux|bail|avenants?|conventions?|accords?|pactes?|statuts|conditions g[ée]n[ée]rales|cgv|cgu|devis|offres?|promesses?|compromis|testaments?|procurations?|mandats?|attestations?|"
           r"actes? (?:de |d[’'])(?:cession|vente|caution\w*|apport|donation|prêt|garantie|nantissement)|proc[èe]s-verba(?:l|ux)|d[ée]cisions? (?:de l[’']associ|des associ|d[’'](?:approbation|assembl))|"
           r"politiques? de confidentialit[ée]|mentions l[ée]gales|recours|appels?|letters?|replies|reply|settlements?|agreements?|contracts?|leases?|offers?|notices?|pleadings?|briefs?|complaints?|motions?|terms|"
           r"schreiben|briefe?|vertr[äa]g\w*|vertrag|mahnung\w*|klage\w*|angebot\w*|vergleich\w*|cartas?|correos?|contratos?|demandas?|acuerdos?|ofertas?|kirje\w*|sopimu\w*|vaatimu\w*|tarjou\w*)")
_VERS = re.compile(r"\b%s\b(?:(?!\b%s\b)[^.;:?!\n]){0,90}?\b%s\b" % (_VERBES, _POUR_NOUS, _ECRITS), re.I)
_POUR_LE_CABINET = re.compile(r"\b%s\b[^.;:?!\n]{0,60}\b%s\b" % (_VERBES, _POUR_NOUS), re.I)
_ECRIRE = re.compile(r"\b(?:r[ée]dig|[ée]cri|pr[ée]par|draft|writ|entw|verfass|redact|escrib|laadi|laati|kirjoi)\w*", re.I)

# « Écris au confrère », « relance la société », « dis à la partie adverse que… » : un écrit qui part, sans le mot « lettre »
_NOUS = r"(?:moi|nous|(?:mon|ma|mes) (?!confr[èe]re|cons[oœ]e?ur)|notre |nos |la question|cette question|le cabinet|l[’']avocate?\b(?!\s+(?:advers|d[’']en face|oppos|de la (?:partie|soci|salari|d[ée]fen)|du (?:salari|bailleur|locataire|d[ée]biteur|cr[ée]ancier|vendeur|d[ée]fendeur|demandeur)))|client\w*|mandant\w*|partir|propos|jour|fin\b|suite\b|d[ée]but|analyse|recherche|travail|calcul|mission|traitement|r[ée]daction|comparaison|ce sujet|cela|[çc]a\b|toutes? les questions?)"
_ADRESSE = re.compile(r"(?:^|[.;:!?\n,]\s*|\bet |\bpuis )(?:peux-tu |pouvez-vous |merci de |il faut |tu peux )?(?:[ée]cri(?:s|re|vez)|r[ée]pon(?:ds|dre|dez)|di(?:s|re|tes)|annonce[rz]?|demande[rz]?|propose[rz]?|notifie[rz]?|signifie[rz]?|transmet\w*|adresse[rz]?|envoie|envoye[rz]) (?:[^.;:!?\n«»\x22]{0,40}? )?"
                      r"(?:au|aux|[àa]) (?!(?:la |le |l[’']|les )?%s|(?:v[ée]rifier|confirmer|pr[ée]ciser|compl[ée]ter|relire|corriger|trancher|[ée]tablir|faire|voir|prendre|partir|savoir|jour)\b)|(?:^|[.;:!?\n,]\s*|\bet |\bpuis )(?:relance[rz]?|informe[rz]?|pr[ée]vien\w*|avise[rz]?|somme[rz]?|met(?:s|tre|tez) en demeure) (?!(?:la |le |l[’']|les )?%s)"
                      r"|(?:^|[.;:!?\n,]\s*|\bet |\bpuis )met(?:s|tez)(?:-(?:le|la|les))?\b(?! (?:moi|nous)\b)[^.;:?!\n]{0,70}? en demeure\b" % (_NOUS, _NOUS), re.I)      # « mets la société X en demeure »
# « Lettre à Me X : on accepte l'échéancier », « Projet de lettre au bailleur » : la demande sans verbe est aussi une demande
_SANS_VERBE = re.compile(r"^\W*(?:(?:une?|le|la|petite?|bref|br[èe]ve) )*(?:(?:projet|brouillon|[ée]bauche) (?:de |d[’']))?(?:(?:lettre|courrier|courriel|e-?mail|mail|message|r[ée]ponse|mise en demeure|sommation)\b(?: (?!(?:de|du|des|re[çc]ue?|dat[ée]e?)\b)[\w-]+){0,3}? "
                         r"(?:au|aux|[àa]|pour) (?!(?:la |le |l[’']|les )?%s)|(?:assignation|requ[êe]te|conclusions|protocole)\b[^.;:?!\n]{0,40}? (?:au|aux|[àa]|pour|contre|devant|en|entre) )" % _NOUS, re.I)
_ACTE_SEUL = re.compile(r"^\W*(?:projet de |les? |l[’'])?(?:statuts|proc[èe]s-verbal|actes? de cession)\b", re.I)      # « Statuts de la SARL X, deux associés »
_RELIRE = re.compile(r"\b(?:reli\w+|v[ée]rifi\w+|analys\w+|r[ée]sum\w+|compar\w+|expliqu\w+|contr[ôo]l\w+|avis)\b", re.I)
# « il veut faire appel », « le délai pour faire un recours » : un projet du client, pas un écrit demandé
_FAIRE_APPEL = re.compile(r"\b(?:veut|veulent|voudrai\w+|souhait\w+|peut|peuvent|doit|doivent|pour|avant de|afin de|entend\w*|d[ée]sir\w+)\s+(?:bien\s+)?faire\s+(?:une?\s+)?(?:appel|recours|offre|contre-?proposition|r[ée]ponse)\b", re.I)
_ACTE_ECRIT = re.compile(r"\b%s\b[^.;:?!\n]{0,60}\b(?:[ée]critures|dires?\b(?: (?:[àa]|r[ée]capitulatif))|bordereau)" % _VERBES, re.I)

_INTERROGE = re.compile(r"^\W*(?:bonjour\W+)?(?:quel(?:le)?s?|que|qu[’']|combien|comment|est-ce|peut-|puis-je|pourquoi|quand|faut-il|doit-|o[ùu]|qui|what|when|how|which|why|can|must|is|are)\b[^\n]*\?\W*$", re.I)
_ORDRE = re.compile(r"\b(?:r[ée]dige[rz]?|[ée]cri(?:s|vez)|pr[ée]pare[rz]?|r[ée]pon(?:ds|dez)|propose[rz]?|dresse[rz]?|fais|faites|g[ée]n[èe]re[rz]?|draft|write|prepare)\b", re.I)


_CONTRAT_DE_TRAVAIL = re.compile(r"\b(?:r[ée]dig|pr[ée]par|[ée]tabli|fai|dress|[ée]cri|g[ée]n[èe]r)\w*(?:-moi)? (?:moi )?(?:le|un|son|ce|leur|notre) (?:projet de )?(?:cdd|cdi)\b", re.I)


def destination(consigne):
    """'externe' : l'écrit part à un tiers, ou est fait pour ; 'interne' : note, analyse, réponse à l'avocat ; 'inconnue' : écrit sans destinataire reconnu, qui reste au cabinet."""
    q = re.sub(r"^\W*r[ée]pon(?:ds|dez|dre) (?:à|a) (?:ma|mes|cette|ces|la) questions?\b", '', str(consigne or ''), flags=re.I)
    q = _FAIRE_APPEL.sub(' ', q)
    if _INTERROGE.search(q) and not _ORDRE.search(q):
        return 'interne'      # « Quel délai pour répondre à une mise en demeure ? » : la réponse est pour l'avocat
    if _POUR_UN_TIERS.search(q) or _VERS.search(q) or _ADRESSE.search(q) or _ACTE_ECRIT.search(q) or _CONTRAT_DE_TRAVAIL.search(q) or (_SANS_VERBE.search(q) and not q.rstrip().endswith('?')) or (
            _ACTE_SEUL.search(q) and not _RELIRE.search(q) and not q.rstrip().endswith('?')):
        return 'externe'
    return 'inconnue' if _ECRIRE.search(q) and not _POUR_LE_CABINET.search(q) else 'interne'


def pour_un_tiers(consigne):
    return destination(consigne) == 'externe'


def lettre(consigne):
    """Un courrier qui part à un tiers ; un acte adressé au juge n'en est pas un."""
    q = str(consigne)[:600]
    if re.search(r"\bmises? en demeure\b|\bmet(?:s|tez)\b[^.;:?!\n]{0,70}\ben demeure\b", q, re.I):
        q = re.sub(r"(?:à défaut|faute de|sous peine)[^.;\n]*", ' ', q, flags=re.I)      # la suite annoncée n'est pas l'écrit demandé
    return bool(pour_un_tiers(consigne) and re.search(r"\blettres?\b|\bcourriers?\b|\bcourriel|mise en demeure|\bmet(?:s|tez)\b[^.;:?!\n]{0,70}\ben demeure\b", q, re.I) and not re.search(r"assignation|conclusions|requ[êe]te", q, re.I))


# une lettre commence par une adresse ou finit par une formule ; sans l'une ni l'autre, seule la note au cabinet a été écrite
_FORMULE = re.compile(r"^[\W_]*(?:(?:mon |ma |mes )?ch[eè]re?s?\b|ma[iî]tres?\b|madame|monsieur|mesdames|messieurs|docteur|bonjour|dear|sehr geehrte|fait (?:à|en)\b)|\bsalutations\b|\bveuillez (?:agr[ée]er|croire|recevoir)"
                      r"|\bje vous prie d[’'](?:agr[ée]er|accepter)|\bje vous prie de (?:croire|recevoir)|\bcordialement\b|\bbien à vous\b|\bconfraternel|\bd[ée]vou[ée]", re.I | re.M)


def lettre_absente(texte, consigne):
    """Vrai si l'avocat a demandé une lettre et que le texte rendu ne contient que la note au cabinet. Sans note, un courrier sans formule reste un courrier."""
    nu = _nu(texte)
    return lettre(consigne) and not re.search(r'\bprotocole|\btransaction|d[ée]claration de cr[ée]ance', str(consigne), re.I) and not _FORMULE.search(nu) and any(V._A_PART.match(x.strip().lstrip('# ')) for x in nu.split('\n') if len(x) <= 140)      # noqa: SLF001


def delai_a_taire(point, consigne):
    """Un point attendu qui ferait dire à l'autre partie jusqu'à quand notre client peut agir. Relever que SA demande est tardive reste permis."""
    return lettre(consigne) and not re.search(r'prescri|forclu', str(consigne), re.I) and bool(re.search(r"\bprescri|\bforclu|\baction\b[^.;]{0,40}\brecevable", str(point), re.I)) and not re.search(r"\b(?:votre|vos|adverses?|contest|opposer|acquise|tardi)", str(point), re.I)


def fuites(texte, pieces, consigne=''):
    """[mot] : nom propre ou information sensible présent dans les seules notes internes, repris dans un document qui part à un tiers."""
    internes, connues = partager(pieces)
    if not internes or not pour_un_tiers(consigne):
        return []
    connues = connues + identites(internes, consigne)
    def plat(t):
        return ' %s ' % _simple(t)
    secret, su, rendu = '\n'.join(p['texte'] for p in internes), plat(' '.join(p['titre'] + ' ' + p['texte'] for p in connues) + ' ' + str(consigne)), plat(_nu(texte))
    out = []
    for x in _NOM.findall(secret):
        cle = _simple(x)
        if ' %s ' % cle in rendu and ' %s ' % cle not in su and x not in out and cle not in _CALENDRIER:
            out.append(x)
    for x in _SENSIBLE.findall(secret):      # « hospitalisé » dans la note, « hospitalisation » dans la lettre : même secret
        racine = ' ' + _simple(x)[:9]
        if racine in rendu and racine not in su and x not in out:
            out.append(x)
    return out


_NOTE_DEMANDEE = re.compile(r"[àa] part\b|s[ée]par[ée]e?ment|(?:note|liste|feuille|page|fiche) s[ée]par[ée]e|di(?:s|tes)-moi|signalez?-moi|expliquez?-(?:le-)?moi|pour moi seule?\b|\brest\w+ au cabinet|en t[êe]te", re.I)
_NOTE_JOINTE = re.compile(r"^\W*(?:notes? (?:internes?|confidentielles?|pour (?:l[’']avocat|le cabinet|le dossier))|points? [àa] v[ée]rifier par (?:l[’']avocat|le cabinet)|ne pas transmettre)\b", re.I | re.M)


# « Note : le taux n'étant pas précisé dans les pièces du dossier… » : une remarque du rédacteur à son confrère, laissée dans la lettre
_SIGNE_INTERNE = (r"(?:pi[èe]ces? (?:du dossier|lues|jointes|fournies)|dans les pi[èe]ces|au dossier|[àa] v[ée]rifier|n[’'](?:est|[ée]tant|a) pas (?:[ée]t[ée] )?(?:pr[ée]cis|communiqu|fourni|connu)"
                  r"|faute de (?:communication|pi[èe]ce|pr[ée]cision|justificatif)|ne peu(?:t|vent) [êe]tre (?:d[ée]termin|calcul|chiffr|arr[êe]t))")
_REMARQUE = re.compile(r"^[\W_]*(?:(?:note|remarque)(?: (?:relative|concernant|sur)\b[^:\n]{0,70})?|n\.?\s?b\.?)\s*:(?=[^\n]*" + _SIGNE_INTERNE + r")[^\n]*$"
                       # la même, entre parenthèses, au bout d'une phrase juste : seule la parenthèse est à retirer
                       r"|[*_]?\((?:note|remarque|n\.?\s?b\.?)\s*:(?=[^()\n]*" + _SIGNE_INTERNE + r")[^()\n]*\)[*_]?"
                       r"|^[^\n]*\b(?:il (?:convient|faut|faudra|conviendra) (?:d[’']|de )(?:informer|pr[ée]venir|avertir|avis)\w*|[àa] (?:signaler|expliquer|rappeler) [àa]u?) (?:le|la|notre|votre)?\s*cliente?\b[^\n]*$", re.I | re.M)


def remarques(texte):
    """Les lignes, ou les parenthèses, à retirer : remarques du rédacteur à son confrère."""
    return [m[0].strip() for m in _REMARQUE.finditer(_nu(texte))]


def note_jointe(texte):
    """Vrai si une note destinée au cabinet est restée dans le document."""
    return bool(_NOTE_JOINTE.search(_nu(texte)) or _REMARQUE.search(_nu(texte)))


_CLAUSE_CITEE = re.compile(r"\b(?:article|clause|paragraphe|§) ?(?:\d+(?:[.\-]\d+)*)[^«»|\n]{0,40}?«\s*([^«»]{30,600}?)\s*»", re.I)
_CLAUSE_PROPOSEE = re.compile(r"\b(?:propos\w*|r[ée]daction|remplac\w*|nouve(?:au|lle)\w*|ajout\w*|devien\w*|modifi\w*|r[ée][ée]cri\w*|corrig\w*|pr[ée]voir|ins[ée]rer|libell[ée]\w*)\b", re.I)


def clauses_inventees(texte, pieces, consigne=''):
    """[passage] : « Article 5 — « … » » présenté comme recopié d'une pièce et qui n'y est pas. La rédaction proposée par l'IA, elle, est nouvelle par nature ; un article d'un code n'est pas une clause."""
    from .travail133 import citations_absentes
    if not pieces:
        return []
    out = []
    for ligne in str(texte or '').splitlines():
        for m in _CLAUSE_CITEE.finditer(ligne):
            avant = ligne[max(0, m.start() - 60):m.start(1)]
            if not _CLAUSE_PROPOSEE.search(avant.rsplit('|', 1)[-1]) and not re.search(r'\bcodes?\b|\bloi\b|\bC\. ?(?:civ|com|trav|cons)', avant, re.I) and m[1] not in out:
                out += citations_absentes('« %s »' % m[1], [*pieces, {'titre': '', 'texte': str(consigne)}])
    return list(dict.fromkeys(out))


def relire(texte, pieces=(), consigne=''):
    """[(sorte, passage, juste ou '')] : tous les constats, dans l'ordre de gravité."""
    reference = str(consigne) + ' ' + ' '.join(p['titre'] + ' ' + p['texte'] for p in pieces)
    a_part = bool(_NOTE_DEMANDEE.search(str(consigne)))      # l'avocat a demandé une note séparée : elle peut tout dire, l'écrit non
    externe, (internes, connues) = V.partie_externe(texte) if a_part else texte, partager(pieces)
    out = [('lettre_absente', '', '')] if lettre_absente(texte, consigne) else []
    out += [('secret', x, '') for x in fuites(externe, pieces, consigne)]
    if pour_un_tiers(consigne) and not a_part and note_jointe(texte):
        out.append(('note', '', ''))
    if internes and pour_un_tiers(consigne):
        out += [('confidence', x, '') for x in V.chiffres_confidentiels(externe, [p['texte'] for p in internes], [p['titre'] + ' ' + p['texte'] for p in connues] + [str(consigne)])]
    if lettre(consigne):
        out += [('notre_delai', x, '') for x in V.delai_revele(externe)]
    if pour_un_tiers(consigne):
        from .compagnons134 import dus, oublis
        laisses = V.droits_abandonnes(externe, reference)
        out += [('abandon', x, '') for x in laisses] + oublis(externe, reference)
        out += [('oubli', x, '') for x in dus(pieces, consigne) if laisses and x.startswith('Indemnité forfaitaire')]      # échéances déjà comparées au jugement
    out += [('condition', x, '') for x in reserves_perdues(texte, pieces)]
    out += [('citation', x, '') for x in clauses_inventees(texte, pieces, consigne)[:4]]
    out += [('jour', a, b) for a, b in jours_faux(texte)]
    out += [('duree', a, b) for a, b in durees(texte, annee_probable(reference + ' ' + str(texte)), reference)]
    out += [('report' if ', et non ' in b else 'ferme', a, b) for a, b in V.jours_fermes(texte)]
    out += [('delai', a, b) for a, b in V.delais_faux(texte)]
    out += [('minimum', a, b) for a, b in V.minimums(texte, reference)]
    out += [('penalite', a, b) for a, b in V.penalites_trop_tot(texte, reference)]
    out += [('bareme', a, b) for a, b in V.bareme_confondu(texte, reference)]
    out += [('effectif', a, b) for a, b in V.effectif_a_verifier(texte, reference)]
    out += [('total', a, b) for a, b in totaux(texte)]
    out += [('liste', a, b) for a, b in V.totaux_listes(texte)]
    out += [('double', a, b) for a, b in V.totaux_doubles(texte)]
    from .actes135 import heures_fausses, votes_contredits
    out += votes_contredits(texte)
    out += [('heures', a, b) for a, b in heures_fausses(texte)]
    out += [('mot', x, '') for x in mots_etrangers(texte, reference)]
    return out


# ------------------------------------------------------------------------------------------------ statut
def statut(r):
    """{'code': 'controle' | 'incomplet' | 'non_controle', 'qui': 'autre' | 'meme' | '', 'motifs': [codes]}. Seul le mot « contrôlé » est refusé : le document reste ouvert."""
    controle, motifs = r.get('controle') or {}, []
    if not str(r.get('texte') or '').strip():
        motifs.append('texte_vide')
    if r.get('coupe'):
        motifs.append('texte_coupe')
    if not r.get('exigences'):
        motifs.append('liste_absente')
    elif len(controle) < len(r['exigences']) or any(e == 'a_verifier' for e, _ in controle.values()):
        motifs.append('controle_partiel')
    if any(e in ('incomplet', 'absent', 'faux') for e, _ in controle.values()):
        motifs.append('points_restants')
    if any(e == 'insuffisant' for e, _ in controle.values()) or r.get('sources_non_verifiees'):
        motifs.append('source_insuffisante')
    if any(x['etat'] in ('oubliee', 'non_verifiee', 'sans_texte') for x in r.get('questions') or ()):
        motifs.append('questions')              # une question de droit du dossier n'a pas de réponse appuyée sur un texte lu
    if any(not x.get('corrigee') for x in r.get('relecture') or ()):
        motifs.append('relecture')              # une erreur établie à la relecture reste dans l'écrit
    if r.get('sans_texte'):
        motifs.append('sans_texte')             # une règle de droit écrite de mémoire n'est pas contrôlée
    if r.get('a_verifier') or r.get('constats') or r.get('divergences'):
        motifs.append('anomalies')
    if r.get('contradictions'):
        motifs.append('contradictions')
    if any(x['etat'] in ('contraire', 'approximative') if x.get('piece') else x['etat'] != 'verifiee' for x in r.get('citations') or ()):
        motifs.append('citations')
    if controle and r.get('controle_de') and r['controle_de'] != hashlib.sha256(str(r.get('texte') or '').encode('utf-8')).hexdigest():
        motifs.append('controle_perime')      # le contrôle d'une autre version ne vaut rien pour ce texte
    if r.get('second_regard') == '':
        motifs.append('regard_absent')
    if r.get('ecartes'):
        motifs.append('elements_ecartes')
    if not controle:
        return {'code': 'non_controle', 'qui': '', 'motifs': motifs}
    return {'code': 'incomplet' if motifs else 'controle', 'qui': 'autre' if r.get('autre_ia') else 'meme', 'motifs': motifs}

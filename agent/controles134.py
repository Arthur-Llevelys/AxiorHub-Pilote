"""5.6.134 (J134-03, 04 et 06) : ce que le programme relit lui-même dans un texte rendu, sans IA.

- durées : un nombre de jours écrit à côté de deux dates est recompté ; les deux conventions sont montrées, aucune n'est choisie à la place de l'avocat ;
- jour de la semaine : « mercredi 30 décembre 2025 » alors que c'est un mardi ;
- conditions du client : un accord donné sous réserve, repris sans sa réserve ;
- secret : ce qui figure seulement dans les notes confidentielles et se retrouve dans un document destiné à un tiers ;
- mots étrangers restés dans un texte français ;
- statut : « contrôlé » n'est dit que si tout a vraiment été contrôlé, et par qui.
Chaque constat est une question posée à l'avocat : rien n'est corrigé ni bloqué ici. Fonctions pures, sans réseau, sans fichier, sans horloge."""
import re

from . import calculs133 as K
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
_INTERNE = re.compile(r"confidentiel|\binternes?\b|\bnotes?\b.{0,40}\b(?:client\w*|rendez|entretien|t[ée]l[ée]phon|appel|cabinet|avocat)|\binstructions?\b|\bconsignes? d[ue]\b", re.I)
_ACCORD = re.compile(r"\b(?:accept\w+|d[’']accord|refus\w+|exig\w+|ne veu\w+ pas|ne souhait\w+ pas|pr[êe]te?s? [àa]|consen\w+|renonc\w+|tien\w* [àa]|veu\w+ bien|au (?:minimum|maximum)|pas (?:plus|moins) de|"
                     r"[àa] (?:la )?condition|sous r[ée]serve|sans que|sauf si|[àa] d[ée]faut)\b", re.I)
_RESERVE = re.compile(r"\b(?:[àa] (?:la )?condition|sous r[ée]serve|sans (?:que|cr[ée]er|reconna|pr[ée]judice|valoir)|sauf|seulement si|uniquement si|pas (?:un|de) pr[ée]c[ée]dent|si (?:et|elle|il|le|la|les|l[’']))", re.I)
_GARDE = re.compile(r"r[ée]serve|condition|pr[ée]c[ée]dent|sans (?:que|cr[ée]er|reconna|pr[ée]judice|valoir|engag)|exceptionnel|\bsauf\b|\bsi\b|\bs[’']il|titre (?:exceptionnel|commercial|gracieux)|subordonn|ne vaut pas|ne saurait valoir", re.I)
_VIDES = set('avec pour dans cette celui celle leurs leur elle elles nous vous mais plus moins sans sous être etre avoir faire dont tout tous toute toutes comme aussi alors ainsi après apres avant client cliente '
             'accepte accepter refuse refuser accord condition réserve reserve veut souhaite paiement payer verser euros jours mois lettre courrier père mere mère monsieur madame'.split())


_CALENDRIER = {_simple(x) for x in K.NOMS + K.JOURS} | {'periode', 'semaine', 'week'}


def pieces_internes(pieces):
    """Pièces qui sont des notes du client ou du cabinet : elles guident le travail et ne sortent pas."""
    return [p for p in pieces if _INTERNE.search(str(p.get('titre') or ''))]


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
                            r"conclusions|requ[êe]te|message|contre-?proposition|protocole|transaction)\b|^\W*r[ée]pond(?:s|re|ez) (?:à|au|aux)\b", re.I)


def pour_un_tiers(consigne):
    return bool(_POUR_UN_TIERS.search(str(consigne or '')))


def fuites(texte, pieces, consigne=''):
    """[mot] : nom propre ou information sensible présent dans les seules notes internes, repris dans un document qui part à un tiers."""
    internes = pieces_internes(pieces)
    if not internes or not pour_un_tiers(consigne):
        return []
    def plat(t):
        return ' %s ' % _simple(t)
    secret, su, rendu = '\n'.join(p['texte'] for p in internes), plat(' '.join(p['titre'] + ' ' + p['texte'] for p in pieces if p not in internes) + ' ' + str(consigne)), plat(_nu(texte))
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


_NOTE_JOINTE = re.compile(r"^\W*(?:notes? (?:internes?|confidentielles?|pour (?:l[’']avocat|le cabinet|le dossier))|points? [àa] v[ée]rifier par (?:l[’']avocat|le cabinet)|ne pas transmettre)\b", re.I | re.M)


def note_jointe(texte):
    """Vrai si une note destinée au cabinet est restée dans le document."""
    return bool(_NOTE_JOINTE.search(_nu(texte)))


def relire(texte, pieces=(), consigne=''):
    """[(sorte, passage, juste ou '')] : tous les constats, dans l'ordre de gravité."""
    reference = str(consigne) + ' ' + ' '.join(p['titre'] + ' ' + p['texte'] for p in pieces)
    out = [('secret', x, '') for x in fuites(texte, pieces, consigne)]
    if pour_un_tiers(consigne) and note_jointe(texte):
        out.append(('note', '', ''))
    out += [('condition', x, '') for x in reserves_perdues(texte, pieces)]
    out += [('jour', a, b) for a, b in jours_faux(texte)]
    out += [('duree', a, b) for a, b in durees(texte, annee_probable(reference + ' ' + str(texte)), reference)]
    out += [('total', a, b) for a, b in totaux(texte)]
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
    if r.get('a_verifier') or r.get('constats'):
        motifs.append('anomalies')
    if r.get('ecartes'):
        motifs.append('elements_ecartes')
    if not controle:
        return {'code': 'non_controle', 'qui': '', 'motifs': motifs}
    return {'code': 'incomplet' if motifs else 'controle', 'qui': 'autre' if r.get('autre_ia') else 'meme', 'motifs': motifs}

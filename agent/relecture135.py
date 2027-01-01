"""5.6.135 : la relecture contradictoire avant remise. Elle prend la place du contradicteur (``contradicteur134``) dans le travail complet : autant d'appels à l'IA.

Constat du 1er janvier 2027, sur vingt dossiers fictifs déjà notés : la même IA se corrige mal parce qu'elle relit avec les textes qu'elle a déjà choisis. Ici :
1. ``invite`` : l'IA critique l'écrit librement (règle d'un autre cas, oubli, consigne du client, fait, note interne), sans donner d'article ;
2. ``articles`` : le programme cherche la règle attendue dans la copie officielle, par les mots de la demande et par le sens, aussi hors du code nommé ;
3. ``invite_tri`` : l'IA recopie l'article, le compare à l'écrit, puis conclut ; ``lire_tri`` n'admet une critique que si l'article ou la pièce a bien été recopié.
Une critique établie est écrite par le rédacteur quand elle ne livre rien de réservé ; sinon elle est montrée à l'avocat, en tête. Rien ne sort du poste pour chercher un texte.
Fonctions pures, sauf ``articles`` (copie locale)."""
import re

MAX = 6
SORTES = {'OUBLI': 'texte oublié', 'REGLE': 'règle d’un autre cas', 'CLIENT': 'consigne du client', 'FAIT': 'fait inventé', 'INTERNE': 'note interne'}
DROIT = ('REGLE', 'OUBLI')

LIRE = """

DOCUMENT :
<<<
%s
>>>

Tu es l'avocat adverse, puis l'associé qui relit avant l'envoi. Un collaborateur a rendu ce document. Tu connais toutes les pièces. Cherche seulement ce qui ferait perdre un droit, de l'argent ou une garantie au client, ou rendrait l'acte nul ou irrecevable.

Passe en revue, dans cet ordre :
1. CLIENT : compare chaque date, durée, somme et condition du document avec ce que le client a écrit vouloir. Le document accepte-t-il ce que le client refuse, ou reprend-il le chiffre de l'autre partie ?
2. FAIT : chaque partie a-t-elle la forme sociale, la qualité, le nom, la date que donnent les pièces ? Quelque chose est-il affirmé sans pièce ?
3. INTERNE : le document envoie-t-il ou cite-t-il une note, une fiche ou un courriel qui doit rester au cabinet ?
4. REGLE : pour chaque règle que le document applique, vise-t-elle bien cette personne, ce contrat, cette société, cette procédure ? Le contrat est-il antérieur à ce texte ? Le document prend-il le régime général alors qu'un régime spécial s'applique, ou l'inverse ?
5. OUBLI : quel régime particulier naît de la qualité des personnes (salarié, consommateur, personne protégée, administration, assuré, associé…), de la nature du contrat ou d'un événement daté ? Quelle formalité, quel délai court, quelle conséquence fiscale ou financière ce régime impose-t-il, et que le document ne dit pas ? Un délai finit-il un samedi, un dimanche ou un jour férié ?

Réponds par quatre à six lignes, de la plus grave à la moins grave, sous cette forme exacte :
SORTE | passage du document recopié mot pour mot (ou « absent ») | ce qui ne va pas, en une phrase | extrait de la pièce recopié mot pour mot | nom du code | règle que tu t'attends à lire dans la loi, avec les mots de la loi
SORTE est un seul mot : CLIENT, FAIT, INTERNE, REGLE ou OUBLI. Pour CLIENT, FAIT et INTERNE, écris « aucun » dans les deux dernières colonnes. Aucun numéro d'article. Aucun point de style, de mise en forme ou de prudence. Ne réponds jamais que le document est bon : donne toujours au moins quatre lignes, les points les plus dangereux à vérifier, même si tu n'es pas sûr. Un autre avocat fera le tri."""

TRIER = """

DOCUMENT :
<<<
%s
>>>

ARTICLES OFFICIELS :
%s

OBJECTIONS :
%s

Un relecteur a critiqué ce document. Sa critique peut être juste, fausse, ou juste avec un mauvais chiffre ou un mauvais code. Ne juge pas le relecteur : juge le document.
Pour chaque objection, lis les articles officiels donnés, choisis celui qui régit vraiment cette personne, ce contrat et cette date, puis compare-le au document.
Une ligne par objection, sous cette forme exacte, dans cet ordre :
numéro | phrase de l'article recopiée mot pour mot (ou « aucun ») | référence de l'article (ou « aucun ») | extrait de la pièce recopié mot pour mot | ce que dit le document sur ce point : CONFORME, CONTRAIRE ou MUET | correction à faire, en une phrase, avec la date, la somme ou la mention exacte (ou « aucune »)
Repères :
- CONTRAIRE si le document applique une règle faite pour une autre personne, une autre situation ou un autre contrat, même si la phrase de l'article y est bien recopiée : vérifie la condition écrite au début de l'alinéa ou du « 1° », « 2° », « 3° ».
- CONTRAIRE aussi si l'article donne un chiffre différent de celui du document, même quand le relecteur se trompait de chiffre : écris celui de l'article.
- MUET si l'article impose, à ces parties et à cette date, une formalité, un délai, une somme ou une sanction que le document ne dit nulle part et dont l'oubli coûterait un droit ou de l'argent.
- CONFORME si le document dit déjà la même chose, si aucun article donné ne dit la règle, ou si une condition de l'article n'est pas établie par les pièces.
- Pour CLIENT, FAIT et INTERNE, aucun article n'est nécessaire : compare le document à la pièce.
Rien d'autre que ces lignes."""


def invite(cadre, texte):
    return cadre + LIRE % texte


def _colonnes(ligne):
    return [' '.join(x.split()).strip(' *«»"“”') for x in ligne.strip().strip('|').split('|')]


def lire(reponse, projet, corpus, fondee):
    """[{'sorte', 'passage', 'probleme', 'piece', 'code', 'regle', 'passage_ok', 'piece_ok'}] : au plus six critiques, sans doublon."""
    out = []
    for ligne in str(reponse or '').split('\n'):
        c = _colonnes(ligne)
        if len(c) < 4 or len(c[2]) < 12:
            continue
        mot = re.sub(r'[^A-Z]', '', c[0].upper().replace('È', 'E').replace('É', 'E'))
        sorte = next((k for k in SORTES if mot.endswith(k)), None)
        if sorte and all(c[2] != x['probleme'] for x in out):
            c += ['', '']
            out.append({'sorte': sorte, 'passage': c[1][:400], 'probleme': c[2][:400], 'piece': c[3][:400], 'code': c[4][:90], 'regle': c[5][:400], 'passage_ok': fondee(c[1], projet), 'piece_ok': fondee(c[3], corpus)})
    return out[:MAX]


def articles(config, demande, objections, jour=''):
    """{'numéro, code': texte} : les articles que chaque critique de droit appelle ; ``objection['articles']`` garde les siens. Copie absente : rien, et la critique de droit ne sera pas admise."""
    from . import droit135 as D, legi56126 as L, questions135 as Q
    droit = [o for o in objections if o['sorte'] in DROIT and len(o['regle']) > 12]
    lus = {}
    if not droit or not L.etat(config)['articles']:
        return lus

    def poser(o, a):
        cle = '%s, %s' % (a['num'], a['code'])
        lus[cle] = ' '.join(a['texte'].split())
        if cle not in o.setdefault('articles', []):
            o['articles'].append(cle)
    for o in droit:      # la demande nomme le contrat et la personne (« cession du fonds de commerce »), la critique dit la règle
        for a in D.chercher(config, '%s %s' % (str(demande)[:200], o['regle']), jour, 8)[:7]:
            if a['texte']:
                poser(o, a)
    for par, nomme in ((4, True), (2, False)):
        groupes, trouves = Q.candidats(config, [(o['code'] if nomme else '', o['probleme'][:160], o['regle']) for o in droit], jour, par=par)
        for o, g in zip(droit, groupes):
            for n in g['tous'][:par]:
                poser(o, trouves[n])
                for x in D.derogations(config, trouves[n]['legitext'], trouves[n]['num'], jour) if trouves[n].get('legitext') else ():      # « un mois » est la règle du logement vide : l'article du meublé qui y déroge se lit avec elle
                    poser(o, x)
                    o.setdefault('exceptions', {}).setdefault(_numero(trouves[n]['num']), x['num'])
    return lus


def invite_tri(cadre, texte, objections, lus, place=20000):
    part = max(450, min(1600, place // max(1, len(lus))))
    dites = ['OBJECTION %d (%s) — document : « %s » — %s — pièce : « %s »%s' % (
        i, SORTES[o['sorte']], o['passage'], o['probleme'], o['piece'], ' — articles à lire : ' + ' ; '.join(o['articles']) if o.get('articles') else '') for i, o in enumerate(objections, 1)]
    return cadre + TRIER % (texte, '\n\n'.join('[%s] %s' % (k, v[:part]) for k, v in lus.items()) or 'aucun', '\n'.join(dites))


def lire_tri(reponse, objections, lus, corpus, simple, fondee):
    """Les seules critiques établies : article recopié pour le droit, pièce recopiée pour un fait ou une consigne, passage présent pour une note interne."""
    dits = ' %s ' % simple(' '.join(lus.values()))
    for ligne in str(reponse or '').split('\n'):
        c = _colonnes(ligne)
        m = re.search(r'\d+', c[0]) if len(c) >= 6 else None
        if not m or not 1 <= int(m[0]) <= len(objections):
            continue
        o = objections[int(m[0]) - 1]
        piece = o['piece_ok'] or fondee(c[3], corpus)
        preuve = {'INTERNE': o['passage_ok'], 'CLIENT': piece, 'FAIT': piece}.get(o['sorte'], fondee(c[1], dits) and (o['passage_ok'] or piece))
        correction = c[5][:400]
        o['etablie'] = bool(c[4].upper().startswith(('CONTRAIRE', 'MUET')) and preuve and len(correction) > 12 and not correction.lower().startswith('aucun'))
        m = re.search(r'(?:[LRDA]\.? ?\*?)?\d+(?:-\d+)*', c[2])
        o['exception'] = (o.get('exceptions') or {}).get(_numero(m[0]) if m else '', '') if o['sorte'] in DROIT else ''
        o.update(article=c[1][:300] if o['sorte'] in DROIT else '', reference=c[2][:120] if o['sorte'] in DROIT else '', correction=correction)
    return [o for o in objections if o.get('etablie')]


def _numero(num):
    from .legi56126 import cle_numero
    return cle_numero(num)


def _nombres(texte):
    return {re.sub(r'\D', '', x) for x in re.findall(r'\d[\d \u00a0\u202f.]*', str(texte or ''))} - {''}


_MOIS = ('janvier', 'fevrier', 'mars', 'avril', 'mai', 'juin', 'juillet', 'aout', 'septembre', 'octobre', 'novembre', 'decembre')


def _dates(texte):
    import unicodedata
    t = ''.join(c for c in unicodedata.normalize('NFD', str(texte).lower()) if not unicodedata.combining(c))
    lettres = {(int(j), _MOIS.index(m) + 1, int(a)) for j, m, a in re.findall(r'\b(\d{1,2})(?:er)?\s+(%s)\s+(\d{4})\b' % '|'.join(_MOIS), t)}
    return lettres | {(int(j), int(m), int(a)) for j, m, a in re.findall(r'\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b', t)}


def date_neuve(o, connu):
    """La correction avance une date absente des pièces et du document : calcul de l'IA, donc jamais écrit ; l'avocat la voit, à recalculer."""
    o['date_neuve'] = bool(_dates(o['correction']) - _dates(connu))
    return o['date_neuve']


def transmissible(o, visibles, lus, tout_visible):
    """Le rédacteur peut-il lire cette critique ? Une consigne du client ou une note interne ne passe que si rien n'est réservé ; un chiffre que le rédacteur ne connaît pas non plus."""
    if tout_visible:
        return True
    if o['sorte'] not in DROIT:
        return False
    return not _nombres('%s %s' % (o['probleme'], o['correction'])) - _nombres(visibles) - _nombres(' '.join(lus.get(k, '') for k in o.get('articles') or ()))


def a_reprendre(objections):
    return ['Erreur établie à la relecture : %s%s%s À écrire : %s' % (
        o['probleme'].rstrip('. ') + '.', ' Passage : « %s ».' % o['passage'] if o['passage_ok'] else '', ' Texte lu (%s) : « %s ».' % (o['reference'], o['article']) if o['reference'] and o['article'] else '',
        o['correction']) for o in objections]


def suivre(objections, avant, apres, simple):
    """``corrigee`` : le passage critiqué a changé, ou ce que la correction demandait d'écrire est maintenant dans le texte. Dans le doute, la critique reste montrée."""
    neuf, ancien = simple(apres), simple(avant)
    ajoute = _nombres(apres) - _nombres(avant)
    for o in objections:
        attendus = _nombres(o['correction'])
        if avant == apres:
            o['corrigee'] = False
        elif o['passage_ok']:
            p = simple(o['passage'])
            o['corrigee'] = p not in neuf and (not attendus or bool(attendus & _nombres(apres)))
        else:
            mots = [m for m in simple(o['correction']).split() if len(m) > 6]
            nouveaux = [m for m in mots if m in neuf and m not in ancien]
            o['corrigee'] = bool(attendus & ajoute) or bool(mots) and len(nouveaux) * 3 >= len(mots)
    return objections


MESSAGES = {'ouverte': 'À corriger avant envoi : %s À écrire : %s', 'article': ' Texte lu : %s.', 'corrigee': 'Corrigé à la relecture : %s Vérifiez : %s',
            'exception': ' L’article %s déroge à ce texte : vérifiez lequel s’applique à ce dossier.',
            'date': ' Date calculée par l’IA, non vérifiée : refaites le calcul.'}


def lignes(objections, tr=lambda x: x):
    """Pour l'avocat seul : d'abord ce qui reste à corriger, puis ce que la relecture a fait corriger."""
    out = []
    for etat, o in sorted(((('corrigee' if o.get('corrigee') else 'ouverte'), o) for o in objections or ()), key=lambda x: x[0] != 'ouverte'):
        out.append(tr(MESSAGES[etat]) % (o['probleme'].rstrip('. ') + '.', o['correction']) + (tr(MESSAGES['article']) % o['reference'] if o.get('reference') else '') +
                   (tr(MESSAGES['exception']) % o['exception'] if o.get('exception') and etat == 'ouverte' else '') + (tr(MESSAGES['date']) if o.get('date_neuve') and etat == 'ouverte' else ''))
    return out

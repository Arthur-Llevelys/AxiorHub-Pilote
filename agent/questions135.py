"""5.6.135 : les questions de droit du dossier, posées avant d'écrire, et suivies jusqu'au document rendu.

Constat du 31 décembre 2026 : sur vingt dossiers, 126 des 200 articles nécessaires n'avaient pas été lus, alors qu'ils étaient tous dans la copie du poste. Le programme cherchait avec la demande
de l'avocat, qui ne dit pas le droit. Désormais :
1. ``poser``     : l'IA écrit les questions de droit du dossier et le code où chacune trouve sa réponse, sans numéro d'article ;
2. ``candidats`` : le programme cherche chaque question dans la copie officielle (mots, puis sens) ;
3. ``choisir``   : l'IA désigne, parmi ces articles seulement, ceux à lire en entier ;
4. ``controler`` : dans le document rendu, chaque question a une réponse, appuyée sur un texte lu. Sinon la question est reprise, puis montrée à l'avocat, et le travail est dit incomplet.
L'IA ne fait entrer aucun texte : elle choisit parmi des articles que la base a rendus. Rien ne sort du poste."""
from itertools import zip_longest
import re

MAX, CANDIDATS, PAR_QUESTION, DEBUT = 10, 12, 3, 130
LIGNE = re.compile(r"^[\s\-*•\d.)]*([^|]{4,90}?)\s*\|\s*([^|]{8,240}?)\s*(?:\|\s*(.{0,400}))?$")
SCHEMA = {'type': 'object', 'required': ['questions'], 'properties': {'questions': {'type': 'array', 'maxItems': MAX, 'items': {
    'type': 'object', 'required': ['numero', 'etat', 'passage', 'textes'], 'properties': {'numero': {'type': 'integer'}, 'etat': {'type': 'string', 'enum': ['traitee', 'oubliee', 'sans_objet']},
                                                                                      'passage': {'type': 'string', 'maxLength': 300}, 'textes': {'type': 'array', 'maxItems': 4, 'items': {'type': 'string', 'maxLength': 6}}}}}}}


def invite(cadre):
    return cadre + ("\n\nTRAVAIL AVANT RÉDACTION. N’écris pas le document demandé. Tu es avocat en France : dresse la liste des questions de droit à vérifier dans les codes pour ce dossier.\n"
                    "De 7 à 10 lignes, sur des points différents, dans l’ordre d’importance, chacune sous cette forme exacte :\nnom du code | question | règle\n"
                    "Exemple : Code du travail | rupture anticipée du contrat à durée déterminée par l’employeur, cas autorisés | Le contrat de travail à durée déterminée ne peut être rompu avant l’échéance du "
                    "terme qu’en cas d’accord des parties, de faute grave, de force majeure ou d’inaptitude.\n"
                    "- « nom du code » : le code qui contient la réponse (Code civil, Code de procédure civile, Code de commerce, Code du travail, Code de la consommation, Code de la propriété intellectuelle, "
                    "Code de l’organisation judiciaire, Code des procédures civiles d’exécution, Code monétaire et financier, Code général des impôts, Code pénal…), ou la loi si la règle n’est pas dans un code.\n"
                    "- « question » : quinze mots au plus, avec les mots du code. Chaque ligne se comprend seule et nomme la matière (« contestation de la paternité », « renouvellement d’une marque », "
                    "« crédit à la consommation »). Aucun nom, date ni montant du dossier, aucun numéro d’article.\n"
                    "- « règle » : la phrase que tu t’attends à lire dans l’article, avec les mots de la loi, vingt-cinq mots au plus. Elle ne sert qu’à retrouver l’article : le texte officiel sera lu ensuite. "
                    "Si le délai ou le chiffre n’est pas certain, écris la phrase sans lui.\n"
                    "Pense chaque fois à : la qualification exacte du contrat ou de la relation, et son régime propre ; le délai pour agir et sa sanction ; le tribunal compétent ; l’avocat obligatoire ; "
                    "les conditions et mentions obligatoires de l’écrit demandé ; la règle protectrice de la partie faible ; ce qui rendrait la demande impossible ou dangereuse ; ce qu’il faut faire ensuite "
                    "et dans quel délai. Seulement ce qui sert à CE dossier. Rien d’autre que ces lignes.")


def lire(reponse):
    """[(code, question, règle attendue)] ; une ligne mal écrite est laissée, un numéro d'article avancé est retiré : seule la base en donne."""
    out = []
    for ligne in str(reponse or '').split('\n'):
        m = LIGNE.match(ligne.strip().strip('|').strip())
        if not m:
            continue
        code = m[1].strip(' *«»"')
        q = re.sub(r"\(?\b(?:art(?:icle)?s?\.? ?)?[LRD]\.? ?\*?\d+(?:-\d+)*\b\)?|\bart(?:icle)?s?\.? \d+(?:-\d+)*", '', m[2])
        q = re.sub(r'\(\s*\)', '', q).strip(' *«»".;,')
        if len(q) >= 8 and not re.search(r'nom du code', code, re.I) and q not in [x[1] for x in out]:
            out.append((code, q, (m[3] or '').strip(' *«»"')))
    return out[:MAX]


def candidats(config, questions, jour='', delai=6, par=CANDIDATS):
    """[{'code', 'question', 'neufs': [numéro], 'tous': [numéro]}], {numéro: article} : un article trouvé pour deux questions n'est montré qu'une fois."""
    from . import droit135 as D, legi56126 as L, sens135
    if not L.etat(config)['articles']:
        return [], {}
    db, vus, par_numero, out = L.ouvrir(config), {}, {}, []
    try:
        modele = D.Sens(config)._modele() if delai else None
        index = sens135.Index(config, db, modele, D._jour(jour)) if modele is not None else None
    except Exception:   # noqa: BLE001 — modèle de recherche absent : les mots suffisent
        modele = index = None
    try:
        for code, q, regle in questions:
            texte = L.texte_de(db, code)
            sens = []
            if index is not None:
                try:
                    sens = index.proches('%s. %s' % (q, regle) if regle else q, texte or '', par)
                except Exception:   # noqa: BLE001 — modèle occupé ou arrêté : on n'essaie plus pour ce dossier
                    modele = index = None
            if sens and (not texte or texte in index.prets):      # mesuré sur vingt dossiers : 126 articles utiles par le sens seul, 107 en y mêlant les mots
                trouves = sens
            else:      # code sans empreintes (une loi, un petit code) ou modèle absent : les mots, comme avant
                trouves = sens135.reunir(D.chercher(config, q, jour, par, codes=(texte,) if texte else None, db=db, sens=D.Sens(config, delai) if modele is not None else None), sens, par)
            neufs, tous = [], []
            for a in trouves:
                if not a['texte'] or not (a['legitext'] == texte or D.general(a['code'])):
                    continue
                cle = (a['legitext'], a['num'])
                if cle not in vus:
                    vus[cle] = len(vus) + 1
                    par_numero[vus[cle]] = a
                    neufs.append(vus[cle])
                tous.append(vus[cle])
            out.append({'code': code, 'question': q, 'neufs': neufs, 'tous': tous})
    finally:
        db.close()
    return out, par_numero


def invite_choix(cadre, groupes, articles):
    lignes = []
    for i, g in enumerate(groupes, 1):
        lignes.append('QUESTION %d — %s (%s)' % (i, g['question'], g['code']))
        for n in g['neufs']:
            a = articles[n]
            lignes.append('[%d] %s, %s — %s : %s' % (n, a['num'], a['code'], str(a.get('plan') or '').split(' > ')[-1][-70:], ' '.join(a['texte'].split())[:DEBUT]))
        deja = [n for n in g['tous'] if n not in g['neufs']]
        if deja:
            lignes.append('(voir aussi %s)' % ', '.join('[%d]' % n for n in deja))
    return ('%s\n\nTRAVAIL AVANT RÉDACTION. N’écris pas le document demandé. Voici les questions de droit que pose ce dossier et, sous chacune, des articles trouvés dans les codes (début du texte seulement).\n'
            'Choisis les articles à lire en entier avant d’écrire : ceux qui donnent la règle, le délai, la sanction, le juge compétent, la mention obligatoire ou l’exception utile à CE dossier. Écarte ceux d’une autre matière.\n'
            'Réponds une ligne par question, avec les numéros entre crochets, %d au plus, le plus utile d’abord : « 1 : 4, 7 ». Écris « 3 : aucun » si rien ne répond à la question. Rien d’autre.\n\n%s'
            % (cadre, PAR_QUESTION, '\n'.join(lignes)))


def lire_choix(reponse, groupes, articles):
    """{rang de la question: [numéro]} ; une question sans ligne garde ses deux premiers articles : un oubli de l'IA ne vaut pas « aucun »."""
    out = {}
    for m in re.finditer(r'(?m)^\W*(?:questions? )?(\d{1,2})\s*(?:[:.)\-—])\s*(.*)$', str(reponse or ''), re.I):
        i = int(m[1])
        if 1 <= i <= len(groupes) and i not in out:
            out[i] = list(dict.fromkeys(n for n in (int(x) for x in re.findall(r'\d+', m[2])) if n in articles))[:PAR_QUESTION]
    return {i: out.get(i, g['tous'][:2]) for i, g in enumerate(groupes, 1)}


# ------------------------------------------------------------------------------------------------ autour des textes choisis : la sanction, l'exception, le régime propre
AUTOUR, AJOUTES, NOUVELLES, LISTE = 110, 14, 4, 6       # articles montrés autour de ceux déjà choisis ; ajoutés au plus ; questions nouvelles ; articles cités par un même texte
_SANCTION = re.compile(r"nullit|\bnul\b|\bnulle\b|non [ée]crite|puni|amende|sanction|d[ée]ch[ée]ance|[àa] d[ée]faut|d[ée]rogation|exception|toutefois|ne s.applique|au plus tard|d[ée]lai", re.I)


def voisinage(config, refs, jour, maximum=AUTOUR):
    """[article] autour de ``refs`` [(code, numéro)] : ceux qui citent un article retenu (souvent sa sanction), ceux auxquels il renvoie, ceux de sa section, puis les numéros voisins.
    Mesuré le 2027-01-01 : « licenciement nul d'une femme enceinte » était lu, « l'indemnité due en cas de nullité », écrit ailleurs et qui le cite, ne l'était pas."""
    from . import droit135 as D, legi56126 as L
    import json
    db, out, vus, files = L.ouvrir(config), [], set(), []
    try:
        ici = []
        for code, num in refs:
            ident = L.texte_de(db, code)
            v = L.version(db, ident, num, jour) if ident else None
            if v and not v.get('erreur'):
                ici.append(v)
                vus.add((v['legitext'], v['num']))
        for v in ici:
            f = db.execute('SELECT plan, renvois FROM fiches WHERE id=?', (v['id'],)).fetchone()
            cite, cites = [], []
            if L.cherchable(db):
                n = ' '.join(re.findall(r'[a-z0-9]+', re.sub(r'^([lrda])(?=\d)', r'\1 ', _norme_num(v['num']))))
                forme = '"%s"' % n if re.match(r'[a-z]', n) else '"article %s" OR "articles %s"' % (n, n)
                for (rang,) in db.execute('SELECT rowid FROM mots WHERE mots MATCH ? ORDER BY bm25(mots) LIMIT 400', ('texte : (%s)' % forme,)).fetchall():
                    a = db.execute("SELECT * FROM articles WHERE id=? AND legitext=? AND debut<=? AND fin>? AND texte<>''", ('LEGIARTI%012d' % rang, v['legitext'], jour, jour)).fetchone()
                    if a and a['num'] != v['num'] and re.search(r'(?<![\d-])%s(?![\d-]*\d)' % re.escape(_norme_num(v['num'])), _norme_num(a['texte'])):
                        cite.append(dict(a))
                serie = re.match(r'([lrda]\d+(?:-\d+)*)-(\d+)$', _norme_num(v['num']))      # « des articles L. 1225-1 à L. 1225-28 » : L. 1225-4 y est, sans être écrit
                for (rang,) in db.execute('SELECT rowid FROM mots WHERE mots MATCH ? ORDER BY bm25(mots) LIMIT 400', ('texte : "%s"' % ' '.join(re.findall(r'[a-z]|\d+', serie[1])),)).fetchall() if serie else ():
                    a = db.execute("SELECT * FROM articles WHERE id=? AND legitext=? AND debut<=? AND fin>? AND texte<>''", ('LEGIARTI%012d' % rang, v['legitext'], jour, jour)).fetchone()
                    if a and a['num'] != v['num'] and any(int(x) <= int(serie[2]) <= int(y) for x, y in re.findall(r'%s-(\d+) [àa] %s-(\d+)(?![\d-]*\d)' % (re.escape(serie[1]), re.escape(serie[1])), _norme_num(a['texte']))):
                        cite.append(dict(a))
            for cid, n in json.loads((f and f['renvois']) or '[]'):
                a = L.version(db, cid, n, jour)
                if a and not a.get('erreur') and a['texte'] and a['debut'] <= jour < a['fin']:
                    cites.append(a)
            proches = []
            if f and f['plan']:
                proches = [dict(r) for r in db.execute("SELECT a.* FROM fiches f JOIN articles a ON a.id=f.id WHERE f.plan=? AND a.legitext=? AND a.debut<=? AND a.fin>? AND a.texte<>''", (f['plan'], v['legitext'], jour, jour))]
                proches.sort(key=lambda a: _ecart(D, a['num'], v['num']))
            suite = [a for a in (_suivant(db, v, pas, jour) for pas in (1, -1, 2, -2, 3)) if a]
            cite.sort(key=lambda a: (not _SANCTION.search(a['texte']), len(a['texte'])))
            files.append([x for groupe in zip_longest(cite[:LISTE], suite, cites[:LISTE], proches[:12]) for x in groupe if x])
        for rang in zip_longest(*files):      # à tour de rôle : un article très cité ne prend pas toute la place
            for a in rang:
                if a and (a['legitext'], a['num']) not in vus and len(out) < maximum:
                    vus.add((a['legitext'], a['num']))
                    out.append(L._rendre(db, db.execute('SELECT * FROM articles WHERE id=?', (a['id'],)).fetchone()))
    finally:
        db.close()
    return out


def _norme_num(texte):
    """« L. 1225-4 » et « L1225-4 » : la même suite de lettres, sans rien perdre du reste du texte."""
    return re.sub(r'\b([lrda])\.? ?\*?(?=\d)', r'\1', str(texte).lower())


def _ecart(D, a, b):
    x, y = D._ordre(a), D._ordre(b)
    return [abs(i - j) for i, j in zip_longest(x, y, fillvalue=0)]


def _suivant(db, v, pas, jour):
    """L'article dont le dernier nombre suit ou précède : 252 et 254, L221-9 et L221-10."""
    m = re.match(r'(.*?)(\d+)$', v['num'])
    if not m or int(m[2]) + pas < 1:
        return None
    from . import legi56126 as L
    a = L.version(db, v['legitext'], '%s%d' % (m[1], int(m[2]) + pas), jour)
    return a if a and not a.get('erreur') and a['texte'] and a['debut'] <= jour < a['fin'] else None


def invite_autour(cadre, retenus, proches):
    lignes = ['[%d] %s, %s — %s : %s' % (i, a['num'], a['code'], str(a.get('plan') or '').split(' > ')[-1][-60:], ' '.join(a['texte'].split())[:150]) for i, a in enumerate(proches, 1)]
    return ('%s\n\nTRAVAIL AVANT RÉDACTION. N’écris pas le document demandé. Ces articles seront lus en entier : %s.\n'
            'Voici ceux qui les entourent dans les codes : ils les citent, les complètent ou les suivent (début du texte seulement).\n\n%s\n\n'
            'Il reste souvent à lire : la sanction de la règle (nullité, amende, indemnité), son exception, le régime propre à cette situation, le délai, la forme, la suite de la procédure.\n'
            'Réponds en deux parties, rien d’autre :\n'
            '1. Une ligne « ajouter : 3, 17, 24 » : les numéros entre crochets des articles à lire aussi pour CE dossier, %d au plus, le plus utile d’abord. « ajouter : aucun » s’il ne manque rien.\n'
            '2. Si une règle décisive pour ce dossier n’est ni dans la première liste ni dans la seconde, %d lignes au plus sous cette forme : nom du code ou de la loi | question | règle que tu t’attends à lire. Aucun numéro d’article.'
            % (cadre, ' ; '.join('%s, %s' % (n, c) for c, n in retenus), '\n'.join(lignes), AJOUTES, NOUVELLES))


def lire_autour(reponse, proches):
    """([article], [(code, question, règle)])."""
    m = re.search(r'ajouter\W{0,6}\s*:?\s*([^\n]*)', str(reponse or ''), re.I)
    numeros = list(dict.fromkeys(int(x) for x in re.findall(r'\d+', m[1]) if 1 <= int(x) <= len(proches))) if m else []
    return [proches[i - 1] for i in numeros[:AJOUTES]], lire(str(reponse or ''))[:NOUVELLES]


def completer(config, cadre, retenus, appeler, systeme, jour):
    """Seconde lecture : [{'code', 'question', 'articles'}] à ajouter. Une question nouvelle prend les articles trouvés les plus proches, sans autre appel."""
    proches = voisinage(config, retenus, jour)
    if not proches:
        return []
    ajouts, neuves = lire_autour(appeler(systeme, invite_autour(cadre, retenus, proches), None), proches)
    out = [{'code': '', 'question': '', 'articles': [(a['code'], a['num']) for a in ajouts]}] if ajouts else []
    if neuves:
        groupes, articles = candidats(config, neuves, jour, par=PAR_QUESTION)
        out += [{'code': g['code'], 'question': g['question'], 'articles': [(articles[n]['code'], articles[n]['num']) for n in g['tous'][:PAR_QUESTION]]} for g in groupes if g['tous']]
    return out


def preparer(desk, consigne, pieces, appeler, systeme='', jour=''):
    """[{'code', 'question', 'articles': [(code, numéro)]}]. [] sans copie locale, sans IA, ou si l'IA ne pose aucune question : le travail continue comme avant, et rien n'est dit « vérifié »."""
    from .legi56126 import etat
    from .travail133 import SYSTEME, _cadre
    if appeler is None or not etat(desk.c)['articles']:
        return []
    from .fiabilite135 import _aujourdhui
    cadre = _cadre(consigne, pieces)
    questions = lire(appeler(systeme or SYSTEME, invite(cadre), None))
    if not questions:
        return []
    groupes, articles = candidats(desk.c, questions, jour or _aujourdhui())
    choix = lire_choix(appeler(systeme or SYSTEME, invite_choix(cadre, groupes, articles), None), groupes, articles) if articles else {}
    return [{'code': g['code'], 'question': g['question'], 'articles': [(articles[n]['code'], articles[n]['num']) for n in choix.get(i, ())]} for i, g in enumerate(groupes, 1)]


def autour(desk, consigne, pieces, refs, appeler, systeme='', jour=''):
    """La seconde lecture, pour le travail en cours : [{'code', 'question', 'articles'}] à ajouter à ``refs``. [] sans copie locale, sans IA ou sans article déjà choisi."""
    from .legi56126 import etat
    from .travail133 import SYSTEME, _cadre
    if appeler is None or not refs or not etat(desk.c)['articles']:
        return []
    from .fiabilite135 import _aujourdhui
    return completer(desk.c, _cadre(consigne, pieces), refs, appeler, systeme or SYSTEME, jour or _aujourdhui())


def references(questions):
    """[(code, numéro)] : le premier texte de chaque question, puis les deuxièmes, puis les troisièmes. S'il faut en laisser, chaque question garde au moins le sien."""
    return list(dict.fromkeys(q['articles'][k] for k in range(PAR_QUESTION) for q in questions if len(q['articles']) > k))


# ------------------------------------------------------------------------------------------------ après l'écriture
def _norme(num):
    return re.sub(r'[^a-z0-9]', '', str(num).lower())


def lier(questions, droit):
    """Ajoute à chaque question « textes » : les identifiants (D1…) de ses articles vraiment lus, dans leur code."""
    from .common import fold
    lus = {}
    for d in droit or ():
        m = re.search(r'article (\S+)', str(d.get('reference') or d.get('titre') or ''), re.I)
        if m:
            lus.setdefault(_norme(m[1].strip(',;')), []).append((d['id'], fold(str(d.get('reference') or '') + ' ' + str(d.get('titre') or ''))))
    for q in questions:
        q['textes'] = []
        for code, num in q['articles']:
            siens = lus.get(_norme(num), [])
            exact = [i for i, r in siens if fold(code) in r or re.search(r'\d{2,4}-\d+', code) and re.search(r'\d{2,4}-\d+', code)[0] in r] or [i for i, _ in siens][:1]
            q['textes'] += [i for i in exact if i not in q['textes']]
    return questions


def pour_rediger(questions):
    """Ce que le rédacteur reçoit : les questions, et les textes lus qui y répondent. Une question sans texte lu ne donne lieu à aucune règle."""
    if not questions:
        return ''
    lignes = ['%d. %s (%s)' % (i, q['question'], ', '.join(q['textes']) if q.get('textes') else 'aucun texte lu : ne donne pas de règle, signale le point à vérifier') for i, q in enumerate(questions, 1)]
    return ('\n\nQuestions de droit de ce dossier, avec les textes lus pour chacune. Avant d’écrire, réponds à chacune pour toi-même avec le texte indiqué. Dans le document, applique la règle, le délai, '
            'la juridiction ou la mention obligatoire dès que ce dossier est concerné ; si un texte ne concerne pas ce dossier, n’en parle pas. Ne recopie pas cette liste.\n' + '\n'.join(lignes))


def invite_controle(cadre, questions, projet):
    lignes = '\n'.join('%d. %s (textes lus : %s)' % (i, q['question'], ', '.join(q.get('textes') or ()) or 'aucun') for i, q in enumerate(questions, 1))
    return ('%s\n\nPROJET À CONTRÔLER :\n<<<\n%s\n>>>\n\nCONTRÔLE. Voici les questions de droit de ce dossier et les textes lus pour chacune.\n%s\n\nPour chaque question, dis ce que fait le projet :\n'
            '- « traitee » : le projet applique la règle juste à ce dossier. « passage » : les mots exacts du projet qui le font, vingt-cinq mots au plus. « textes » : le ou les textes lus qui donnent cette règle (D1, D2…).\n'
            '- « oubliee » : la règle concerne ce dossier et le projet n’en dit rien, ou l’applique mal. « passage » : la phrase à ajouter au document, avec les faits de ce dossier, trente mots au plus. Ne recopie pas la loi et n’écris aucune remarque pour l’avocat.\n'
            '- « sans_objet » : après lecture des textes, la question ne change rien pour ce dossier. « passage » : la raison, douze mots au plus.\n'
            'Relis le texte de loi avant de répondre. Une règle seulement évoquée, sans la date, le juge, la somme ou la mention qu’elle impose ici, est « oubliee ». Un blanc « [À COMPLÉTER : …] » laissé pour une donnée absente des pièces ne rend pas la règle « oubliee ».' % (cadre, projet, lignes))


def lire_controle(reponse, questions, fondee, textes):
    """[{'numero', 'question', 'etat', 'dit', 'textes'}] : « traitee » exige un passage retrouvé dans le projet et un texte lu ; à défaut, la question reste ouverte."""
    dits = {}
    for x in (reponse or {}).get('questions') or []:
        if isinstance(x, dict) and isinstance(x.get('numero'), int):
            dits.setdefault(x['numero'], x)
    out = []
    for i, q in enumerate(questions, 1):
        x = dits.get(i) or {}
        etat, dit = x.get('etat'), ' '.join(str(x.get('passage') or '').split())[:300]
        siens = [t for t in x.get('textes') or () if t in textes] if isinstance(x.get('textes'), list) else []
        siens = siens or (q.get('textes') or [])
        if etat == 'traitee':
            etat = 'traitee' if siens and dit and fondee(dit) else 'non_verifiee' if siens else 'sans_texte'
        elif etat == 'oubliee':
            etat = 'oubliee' if siens and dit else 'sans_texte'
        elif etat == 'sans_objet' and dit:
            etat = 'sans_objet' if siens else 'sans_texte'
        else:
            etat = 'non_verifiee' if siens else 'sans_texte'
        out.append({'numero': i, 'question': q['question'], 'etat': etat, 'dit': dit, 'textes': siens})
    return out



_VIDES = frozenset('dans pour avec cette leur leurs elle elles sont etre selon article articles code sans sous plus doit dont tout toute tous'.split())


def _pleins(texte):
    from .common import fold
    return [m[:7] for m in re.findall(r'[a-z]{4,}|\d+', re.sub(r'(?<=\d)[ \u00a0\u202f](?=\d{3})', '', fold(str(texte or '')))) if m not in _VIDES]


def deja_dites(suivi, texte):
    """Une question dite « oubliee » alors que le document contient déjà la phrase attendue, à quelques mots près : elle est traitée. Même mesure après la correction, sans nouvel appel à l'IA."""
    lignes = [set(_pleins(x)) for x in str(texte or '').split('\n') if len(x) > 20]
    paires = [a | b for a, b in zip(lignes, lignes[1:])] or lignes
    for x in suivi:
        mots = set(_pleins(x['dit'])) if x['etat'] == 'oubliee' else ()
        if len(mots) >= 4 and any(len(mots & p) >= .7 * len(mots) and all(m in p for m in mots if m.isdigit()) for p in paires):      # un chiffre différent n'est pas la même réponse
            x['etat'] = 'traitee'
    return suivi


def a_reprendre(suivi):
    return ['Question de droit oubliée ou mal appliquée : %s. À écrire d’après %s : %s' % (x['question'], ', '.join(x['textes']), x['dit']) for x in suivi if x['etat'] == 'oubliee']


OUVERTES = ('oubliee', 'non_verifiee', 'sans_texte')
MESSAGES = {'oubliee': 'Question de droit sans réponse dans le document : %s. Texte lu : %s.', 'non_verifiee': 'Question de droit à vérifier : %s. Texte lu : %s.',
            'sans_texte': 'Question de droit sans texte trouvé : %s. À rechercher avant d’employer ce document.'}


def lignes(suivi, titres, tr=lambda x: x):
    """Ce que l'avocat lit : seulement les questions restées ouvertes, les oublis d'abord."""
    out = []
    for etat in OUVERTES:
        for x in suivi or ():
            if x['etat'] == etat:
                out.append(tr(MESSAGES[etat]) % ((x['question'],) if etat == 'sans_texte' else (x['question'], ' ; '.join(titres.get(t, t) for t in x['textes'][:2]))))
    return out

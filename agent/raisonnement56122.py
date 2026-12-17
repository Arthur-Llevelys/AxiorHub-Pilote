"""5.6.122 (lot HV, HV9) : « Vérification du raisonnement juridique » — une jurisprudence authentique peut être citée à contresens.

Trois contrôles DISTINCTS par décision citée dans l'acte, jamais confondus à l'écran :
1. **Présence** : le texte de la décision est-il au dossier (index des documents, pièces importées) et le passage cité y figure-t-il ?
   « Retrouvé » (passage entre guillemets relu à l'identique, à la ponctuation et aux espaces près), « Rapproché » (pas de guillemets :
   la phrase de l'acte est rapprochée, par ses mots, d'une phrase de la décision ; à vérifier), « Non retrouvé », « Décision absente du
   dossier » ou « Illisible » — présence et portée restent alors NON VÉRIFIÉES, jamais présumées.
2. **Portée** : où le passage se trouve dans la décision. Motifs de la juridiction (appui), argument d'une partie (moyen), motifs de la
   décision attaquée, ou THÈSE ÉCARTÉE (la juridiction rejette ce que l'acte lui prête : phrase de rejet, moyen d'un pourvoi rejeté,
   motifs d'un arrêt cassé). Repérage lexical des parties de la décision (énoncé du moyen, réponse de la Cour, dispositif) : il signale,
   il ne conclut pas ; la place indéterminée est dite comme telle.
3. **Sources contraires** : jamais présumées examinées. L'avocat déclare les avoir examinées (note facultative) ; la déclaration vaut pour le
   dossier et la décision, avec son auteur et sa date.

Les constats deviennent des objections de « Relire comme le confrère adverse » (contrôle Jurisprudence) et, par HV8, des décisions à prendre.
Aucun appel réseau, aucun modèle. Contrôle du droit français seulement (références françaises) ; un autre droit est dit non contrôlé ici.
"""
from datetime import datetime, timezone
import json
import re

from .common import Stop, fold

PREFIXE = 'm56122/raisonnement/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_EXAMEN = ('administrateur', 'avocat')
ROUTES_POST = ('examiner',)
CONTEXTE = 220
SEUIL_RAPPROCHEMENT = 0.6
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hv9_examens(matter TEXT NOT NULL, cle TEXT NOT NULL, acteur TEXT NOT NULL, note TEXT NOT NULL DEFAULT '',
    le TEXT NOT NULL, PRIMARY KEY(matter, cle));
'''
EXPORT = (('dossiers', 'sources_contraires_examinees', 'hv9_examens', 'desk.sqlite3', 'matter'),)
PRESENCES = {'retrouvee': 'Passage retrouvé dans la décision', 'rapprochee': 'Phrase rapprochée par ses mots (à vérifier)',
             'non_retrouvee': 'Passage introuvable dans la décision produite', 'decision_absente': 'Texte de la décision absent du dossier',
             'illisible': 'Texte de la décision illisible'}
PORTEES = {'motifs': 'Motifs de la juridiction', 'moyen': 'Argument d’une partie, pas de la juridiction',
           'motifs_attaques': 'Motifs de la décision attaquée', 'these_ecartee': 'Thèse écartée par la juridiction',
           'indeterminee': 'Place dans la décision non déterminée', 'non_verifiee': 'Portée non vérifiée'}
CONTRAIRES = {'non_examinees': 'Sources contraires non examinées', 'examinees': 'Sources contraires examinées par l’avocat'}
MESSAGES = {'raisonnement_reference_inconnue': 'Décision inconnue dans cette relecture : rechargez la page.',
            'raisonnement_note_trop_longue': 'Note trop longue (500 caractères au plus).'}

# Parties d'une décision (texte replié : sans accents, minuscules, apostrophes droites)
MOYEN = re.compile(r"enonce du moyen|expose du moyen|fait grief a (?:l'arret|au jugement|l'ordonnance)|selon le moyen|le moyen (?:soutient|fait valoir|reproche)|"
                   r"(?:fait valoir|soutient|pretend|allegue) que|conclut a ce que|demande a la cour")
COUR = re.compile(r"reponse de la cour|mais attendu|vu (?:l'article|les articles)|sur ce,|motifs de la decision|la cour considere|il s'en deduit|"
                  r"il resulte de ce(?:s|t|tte)? |appreciation souveraine|motivation")
ATTAQUE = re.compile(r"l'arret (?:retient|releve|enonce|constate)|le jugement (?:retient|releve|enonce)|la cour d'appel a (?:retenu|considere|estime)|"
                     r"pour (?:rejeter|accueillir|condamner|debouter|dire)[^.]{0,160}l'arret (?:retient|enonce|releve)")
REJET = re.compile(r"c'est a tort|a tort|ne saurait|n'est pas fonde|manque en fait|est inoperant|doit etre ecarte|ne peut (?:etre )?(?:retenu|accueilli|prosperer)|"
                   r"contrairement a|n'a pas pour effet|ne suffit pas|en (?:violation|meconnaissance) de|a viole|est rejete")
REJETTE = re.compile(r"\brejette (?:le|les) pourvois?\b|\brejette le recours\b|\bconfirme (?:le jugement|l'ordonnance)\b")
CASSE = re.compile(r"\bcasse et annule\b|\bcasse\b[^.]{0,40}\bannule\b|\binfirme\b|\bannule (?:le jugement|l'arret|la decision)\b")
GUILLEMETS = re.compile(r"[«\"“]\s*([^»\"”]{12,600}?)\s*[»\"”]")
MOT = re.compile(r"[a-z0-9]{4,}")


def schema(desk):
    desk.db.executescript(SCHEMA)


def _plier(texte):
    """Repli caractère par caractère (sans accents, minuscules, apostrophes droites) : la longueur du texte est conservée."""
    out = []
    for c in str(texte or ''):
        if c in '\u2019\u2018\u02bc':
            out.append("'")
        elif c in '\u00a0\u202f':
            out.append(' ')
        else:
            f = fold(c)
            out.append(f[0] if f else c)
    return ''.join(out)


def _norme(texte):
    """Texte replié sur une ligne : chaque caractère garde sa position (pour retrouver le passage dans le texte d'origine)."""
    return re.sub(r'\s', ' ', _plier(texte))


def _siege(label):
    t = fold(label).replace('’', "'")
    t = re.sub(r"^(?:c\.?\s*a\.?|cour d'appel)\s+(?:de\s+|d')?", '', t)
    return re.sub(r'[^a-z0-9]', '', t)


def cle(ref):
    """Clé stable d'une décision : son numéro (pourvoi, RG, requête), chiffres et lettres seulement."""
    numero = ref.get('pourvoi') or ref.get('rg') or ref.get('ce_number') or ref.get('cc_number') or ''
    base = re.sub(r'[^0-9A-Za-z]', '', numero).upper()
    if ref.get('rg') and ref.get('court') == 'ca':
        # Les examens des sources contraires ne doivent pas se transmettre d'une cour à l'autre.
        return 'CA' + _siege(ref.get('court_label', '')).upper() + 'RG' + base + 'D' + (ref.get('date') or '').replace('-', '')
    return base


def _numero_re(ref):
    numero = ref.get('pourvoi') or ref.get('rg') or ref.get('ce_number') or ref.get('cc_number') or ''
    morceaux = [m for m in re.split(r'[^0-9A-Za-z]+', numero) if m]
    if not morceaux:
        return None
    return re.compile(r'(?<![0-9])' + r'[\s./-]?'.join(re.escape(m) for m in morceaux) + r'(?![0-9])', re.I)


# ---------------------------------------------------------------------------------------------------- texte de la décision
def _textes_du_dossier(desk, matter):
    """(chemin, texte, erreur) des documents du dossier : index des documents, puis versions courantes des pièces importées."""
    out = []
    try:
        from .index import DocumentIndex
        index = DocumentIndex(desk.c['state_dir'])
        try:
            for row in index.db.execute('SELECT path, text, error FROM docs WHERE matter=?', (str(matter),)):
                out.append((str(row[0]), str(row[1] or ''), str(row[2] or '')))
        finally:
            index.db.close()
    except Exception:   # noqa: BLE001 — index absent : les pièces importées restent lues
        pass
    try:
        lignes = desk.db.execute("""SELECT v.path, group_concat(s.texte, char(10)) AS texte FROM source_versions5689 v JOIN source_segments5689 s USING(version_id)
            WHERE v.matter=? AND v.etat='courante' GROUP BY v.version_id ORDER BY v.importe_le DESC LIMIT 200""", (str(matter),))
        connus = {c for c, _t, _e in out}
        for row in lignes:
            if row['path'] not in connus:
                out.append((str(row['path']), str(row['texte'] or ''), ''))
    except Exception:   # noqa: BLE001 — pièces importées absentes
        pass
    return out


def trouver_decision(textes, ref, projet=''):
    """Document du dossier qui porte le numéro de la décision (hors l'acte relu) : ``(chemin, texte, erreur)`` ou ``None``."""
    motif = _numero_re(ref)
    if not motif:
        return None
    candidats = []
    for chemin, texte, erreur in textes:
        if chemin == projet:
            continue
        m = motif.search(texte[:4000]) or motif.search(texte)
        if m and ref.get('court') == 'ca' and ref.get('rg'):
            from .refs470 import COURT_RE, parse_date
            # Même numéro dans des ressorts distincts. Un mémoire citant un arrêt ne l'authentifie pas.
            entete = texte[:1200]
            siege = _siege(ref.get('court_label', ''))
            tribunal = COURT_RE.search(entete)
            if (not siege or not tribunal or tribunal.start() > 200 or m.start() > 1050
                    or re.search(r'\b(?:conclusions|assignation|bordereau|memoire)\b', fold(entete[:tribunal.start()]))
                    or not re.match(r"^(?:c\.?\s*a\.?\s|cour d[’']appel)", tribunal['court'], re.I)
                    or _siege(tribunal['court']) != siege):
                continue
            if ref.get('date') and parse_date(entete) != ref['date']:
                continue
            if len(set(re.findall(r'\b\d{2}/\d{3,6}\b', entete))) > 1:
                continue
        if m:
            candidats.append((m.start(), chemin, texte, erreur))   # le numéro en tête de document désigne la décision elle-même
    if not candidats:
        return None
    if ref.get('court') == 'ca' and len({c[2] for c in candidats}) != 1:
        return None
    candidats.sort(key=lambda x: x[0])
    _p, chemin, texte, erreur = candidats[0]
    return chemin, texte, erreur


# ---------------------------------------------------------------------------------------------------- présence et portée
def _phrase(texte_norme, debut, fin):
    a = max(texte_norme.rfind('. ', 0, debut), texte_norme.rfind(' ; ', 0, debut), texte_norme.rfind('  ', 0, debut))
    a = a + 2 if a >= 0 else 0
    b = len(texte_norme)
    for sep in ('. ', ' ; ', '  '):
        i = texte_norme.find(sep, fin)
        if i >= 0:
            b = min(b, i + 1)
    return a, b


def _mots(texte):
    vides = {'dans', 'pour', 'avec', 'sans', 'sous', 'leur', 'leurs', 'elle', 'elles', 'ainsi', 'cette', 'comme', 'etre', 'avoir', 'sont', 'fait',
             'plus', 'tout', 'tous', 'toute', 'toutes', 'entre', 'meme', 'apres', 'avant', 'selon', 'lorsque', 'dont', 'ceux', 'celle', 'celui'}
    return [m for m in MOT.findall(_plier(texte)) if m not in vides]


def _rapprocher(phrase_acte, texte_norme):
    """Meilleure phrase de la décision par recouvrement de mots ; ``(debut, fin, taux)`` ou ``None``."""
    cibles = set(_mots(phrase_acte))
    if len(cibles) < 4:
        return None
    meilleur = None
    pos = 0
    for morceau in re.split(r'(?<=[.;])\s', texte_norme):
        debut = texte_norme.find(morceau, pos)
        pos = debut + len(morceau)
        mots = set(_mots(morceau))
        if not mots:
            continue
        taux = len(cibles & mots) / len(cibles)
        if not meilleur or taux > meilleur[2]:
            meilleur = (debut, debut + len(morceau), taux)
    return meilleur if meilleur and meilleur[2] >= SEUIL_RAPPROCHEMENT else None


def portee(texte_norme, debut, fin, proposition=None):
    """Place du passage dans la décision (voir le docstring du module). ``proposition`` : ce que l'acte attribue à la décision, quand le
    passage a été rapproché par ses mots (la phrase entière est alors examinée, sauf si l'acte reprend lui-même la négation)."""
    a, b = _phrase(texte_norme, debut, fin)
    if proposition is None:
        # la phrase de la décision HORS du passage cité : citer la phrase de rejet elle-même n'est pas un contresens
        phrase = texte_norme[a:debut] + ' … ' + texte_norme[fin:b]
    else:
        phrase = '' if REJET.search(_plier(proposition)) else texte_norme[a:b]
    avant = texte_norme[:debut]
    dispositif = texte_norme[-3000:]
    rejet_pourvoi, cassation = bool(REJETTE.search(dispositif)), bool(CASSE.search(dispositif))
    reperes = []
    for genre, motif in (('moyen', MOYEN), ('cour', COUR), ('attaque', ATTAQUE)):
        dernier = None
        for m in motif.finditer(avant):
            dernier = m.start()
        if dernier is not None:
            reperes.append((dernier, genre))
    section = max(reperes)[1] if reperes else ''
    if section in ('cour', 'attaque') and REJET.search(phrase):
        return 'these_ecartee', 'La phrase de la décision qui contient le passage l’écarte expressément.'
    if section == 'moyen':
        if rejet_pourvoi:
            return 'these_ecartee', 'Le passage figure dans le moyen d’une partie, et la juridiction a rejeté ce moyen.'
        return 'moyen', 'Le passage figure dans le moyen d’une partie%s : citez la réponse de la juridiction.' % (' (moyen accueilli)' if cassation else '')
    if section == 'attaque':
        if cassation:
            return 'these_ecartee', 'Le passage reprend les motifs de la décision attaquée, que la juridiction a censurés.'
        return 'motifs_attaques', 'Le passage reprend les motifs de la décision attaquée, non ceux de la juridiction qui statue.'
    if section == 'cour':
        return 'motifs', 'Le passage figure dans les motifs de la juridiction.'
    if REJET.search(phrase):
        return 'these_ecartee', 'La phrase de la décision qui contient le passage l’écarte expressément.'
    return 'indeterminee', 'Les parties de la décision (moyen, réponse, dispositif) n’ont pas été repérées : lisez le passage.'


def _guillemets(phrase_acte):
    m = GUILLEMETS.search(phrase_acte or '')
    return m.group(1).strip() if m else ''


def _sans_reference(phrase_acte, ref_raw):
    """La proposition que l'acte attribue à la décision : la phrase sans la référence ni le verbe d'attribution."""
    # la référence relevée peut englober la proposition (« La Cour de cassation a jugé que … (Cass. …) ») : seules les parenthèses partent
    t = re.sub(r'\([^()]*\)', ' ', phrase_acte)
    t = re.sub(r"(?i)\b(la cour de cassation|le conseil d['’]état|la cour d['’]appel|la cour|le tribunal|la juridiction)\b[^,;:]{0,40}?\b(a jugé|juge|a retenu|retient|"
               r"a rappelé|rappelle|a dit pour droit|considère|a considéré|énonce)\s+(que|qu['’])", ' ', t)
    return ' '.join(t.split())


def analyser_citation(textes, ref, phrase_acte, projet=''):
    """Les trois contrôles d'une décision citée. ``textes`` : documents du dossier (``_textes_du_dossier``)."""
    citation = _guillemets(phrase_acte)
    out = {'cle': cle(ref), 'decision': '', 'document': '', 'citation': citation, 'passage': '', 'presence': 'decision_absente',
           'portee': 'non_verifiee', 'explication': 'Déposez la décision dans le dossier pour vérifier le passage et sa portée.'}
    doc = trouver_decision(textes, ref, projet)
    if not doc:
        return out
    chemin, texte, erreur = doc
    out['document'] = chemin
    if erreur or len(texte.strip()) < 200:
        out.update(presence='illisible', explication='Texte de la décision vide ou illisible : présence et portée non vérifiées.')
        return out
    norme = _norme(texte)
    if citation:
        cible = ' '.join(_norme(citation).split())
        motif = re.compile(r'\s*'.join(re.escape(x) for x in cible.split(' ')))
        m = motif.search(norme)
        if not m:
            out.update(presence='non_retrouvee', explication='Le passage entre guillemets ne figure pas dans la décision produite.')
            return out
        debut, fin = m.start(), m.end()
        out['presence'] = 'retrouvee'
    else:
        r = _rapprocher(_sans_reference(phrase_acte, ref.get('raw', '')), norme)
        if not r:
            out.update(presence='non_retrouvee', explication='Aucune phrase de la décision ne correspond à ce que l’acte lui attribue : lisez la décision.')
            return out
        debut, fin, _taux = r
        out['presence'] = 'rapprochee'
    out['portee'], out['explication'] = portee(norme, debut, fin, None if citation else _sans_reference(phrase_acte, ref.get('raw', '')))
    a, b = max(0, debut - CONTEXTE), min(len(texte), fin + CONTEXTE)
    if a > 0:   # extrait borné à des mots entiers
        a = next((k + 1 for k in range(a, debut) if texte[k].isspace()), a)
    if b < len(texte):
        b = next((k for k in range(b, fin, -1) if texte[k - 1].isspace()), b)
    out['passage'] = ('… ' if a > 0 else '') + ' '.join(texte[a:b].split()) + (' …' if b < len(texte) else '')
    out['decision'] = ' '.join(texte[debut:fin].split())[:600]
    return out


# ---------------------------------------------------------------------------------------------------- sources contraires
def examens(desk, matter):
    schema(desk)
    return {r['cle']: {'acteur': r['acteur'], 'note': r['note'], 'le': r['le']}
            for r in desk.db.execute('SELECT * FROM hv9_examens WHERE matter=?', (str(matter or ''),))}


def completer(desk, v):
    """Ajoute à chaque objection analysée l'état « sources contraires » du dossier (lu à chaque affichage)."""
    try:
        faits = examens(desk, v.get('dossier') or '')
    except Exception:   # noqa: BLE001
        faits = {}
    for o in v.get('objections') or []:
        h = o.get('hv9')
        if h:
            e = faits.get(h.get('cle') or '')
            h['contraires'] = 'examinees' if e else 'non_examinees'
            h['examen'] = e
    v['hv9_libelles'] = {'presences': PRESENCES, 'portees': PORTEES, 'contraires': CONTRAIRES}
    return v


def examiner(desk, acteur, rid, cle_, note='', annuler=False):
    from . import relecture_adverse56122 as RA
    owner, role = acteur
    if role not in ROLES_EXAMEN:
        raise Stop('role_insuffisant')
    r = RA._relecture(desk, rid, owner)
    RA.acces_actuel(desk, r, role)
    cles = {(o.get('hv9') or {}).get('cle') for o in json.loads(r['objections'])}
    cle_ = str(cle_ or '')
    if not cle_ or cle_ not in cles:
        raise Stop('raisonnement_reference_inconnue')
    note = ' '.join(str(note or '').split())
    if len(note) > 500:
        raise Stop('raisonnement_note_trop_longue')
    schema(desk)
    if annuler:
        desk.db.execute('DELETE FROM hv9_examens WHERE matter=? AND cle=?', (r['matter'], cle_))
        message = 'Déclaration retirée : sources contraires non examinées.'
    else:
        desk.db.execute('INSERT OR REPLACE INTO hv9_examens(matter,cle,acteur,note,le) VALUES(?,?,?,?,?)',
                        (r['matter'], cle_, str(owner), note, datetime.now(timezone.utc).isoformat(timespec='seconds')))
        message = 'Sources contraires déclarées examinées.'
    desk.db.commit()
    desk.audit('raisonnement56122_examen', {'relecture': r['id'], 'matter': r['matter'], 'annule': bool(annuler)})   # jamais la note
    return {'message': message}


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES_EXAMEN and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        return out(examiner(desk, (owner, role), data.get('id'), data.get('cle'), data.get('note'), bool(data.get('annuler'))))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': MESSAGES.get(code) or explain(code)},
                   {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found',
                    'relecture_introuvable': '404 Not Found', 'dossier_reserve': '403 Forbidden'}.get(code, '422 Unprocessable Entity'))

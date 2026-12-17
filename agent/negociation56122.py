"""5.6.122 (lot HV, HV11) : « Mémoire des négociations » — ce qui a été refusé ne revient pas sans que l'avocat le voie.

- **Mémoire du dossier** (``hv11_positions``) : refus opposés à l'autre partie (la formulation refusée), concessions accordées, limites du
  mandat sur un point (avocat et administrateur seulement, jamais écrites dans un document), accords exceptionnels. Tout reste PROPRE AU
  DOSSIER : rien n'est repris dans un autre dossier ni dans les règles du cabinet (une règle réutilisable passe par l'apprentissage du
  cabinet, avec auteur, champ, source et date de réexamen). Retirer une position la garde à l'historique (état « retirée »).
- **Retour d'un contrat** (``examiner``) : le document revenu est lu tel quel (modifications suivies comprises) et comparé à la version de
  référence (document choisi du dossier, sinon la version de départ connue, ``reprise56122.depart``) :
  1. refus qui RÉAPPARAÎT, où qu'il soit (corps, définitions, annexe ; inséré en modification suivie ou non) : critique ;
  2. modifications proposées par l'autre partie (insertions et suppressions suivies), rapprochées des concessions déjà accordées ;
  3. définition ou annexe modifiée qui change l'effet d'une clause restée IDENTIQUE : la clause est nommée avec le terme redéfini.
  Le résumé ne dit jamais qu'un point est réglé : il compte ce qui reste à décider.
Un accord exige une formulation complète concordante. Les autres rapprochements restent indicatifs et leurs limites sont affichées.
Aucun appel à un modèle, rien n'est modifié dans le document. API ``m56122/negociation/*`` (POST, CSRF, trois rôles ; la limite : avocat et
administrateur). Journal d'audit : ni les formulations, ni les limites.
"""
from datetime import datetime, timezone
from html import escape as e
import json
from pathlib import PurePosixPath
import re
import uuid

from .common import Stop, fold

PREFIXE = 'm56122/negociation/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_LIMITE = ('administrateur', 'avocat')
ROUTES_POST = ('positions', 'noter', 'retirer', 'examiner')
NATURES = {'refus': 'Refus opposé', 'concession': 'Concession accordée', 'limite': 'Limite du mandat', 'accord': 'Accord exceptionnel (propre au dossier)'}
TEXTE_MAX = 2000
SUJET_MAX = 160
SEUIL = 0.75          # seuil de présélection lexicale, jamais suffisant pour déclarer une concession
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hv11_positions(id TEXT PRIMARY KEY, matter TEXT NOT NULL, nature TEXT NOT NULL, sujet TEXT NOT NULL, texte TEXT NOT NULL,
    document TEXT NOT NULL DEFAULT '', auteur TEXT NOT NULL, le TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'active', retiree_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS hv11_positions_matter ON hv11_positions(matter, etat);
'''
EXPORT = (('dossiers', 'memoire_des_negociations', 'hv11_positions', 'desk.sqlite3', 'matter'),)
MESSAGES = {'negociation_nature_invalide': 'Choisissez : refus, concession, limite ou accord exceptionnel.',
            'negociation_texte_requis': 'Indiquez la formulation concernée.',
            'negociation_texte_trop_long': 'Texte trop long.',
            'negociation_limite_reservee': 'Seuls l’avocat et l’administrateur notent une limite du mandat.',
            'negociation_position_introuvable': 'Position introuvable.',
            'negociation_reference_illisible': 'Version de référence illisible : choisissez un autre document Word du dossier.'}
VIDES = frozenset('dans pour avec sans sous leur leurs elle elles ainsi cette comme etre avoir sont fait plus tout tous toute toutes entre meme '
                  'apres avant selon lorsque dont ceux celle celui partie parties present presente article clause'.split())
ANNEXE = re.compile(r'^\s*(annexe|appendice|schedule|exhibit)\b', re.I)
DEFINITIONS = re.compile(r'^\s*(?:article\s+[\w.]+\s*[-–—.:]?\s*)?d[ée]finitions?\b|^\s*interpr[ée]tation\b', re.I)
ARTICLE = re.compile(r'^\s*(article|art\.)\s+[\w.]+', re.I)
TERME = re.compile(r"[«\"“]\s*([A-ZÀ-Ý][^»\"”]{1,60}?)\s*[»\"”]\s*(?:,\s*)?(?:d[ée]signe|signifie|s['’]entend|a le sens|vise|means|shall mean)", re.I)
OU_REFUS = {('corps', True): 'Dans le corps du contrat, inséré en modification suivie', ('corps', False): 'Dans le corps du contrat, sans marque de modification',
            ('definitions', True): 'Dans une définition, insérée en modification suivie', ('definitions', False): 'Dans une définition, sans marque de modification',
            ('annexe', True): 'Dans une annexe, insérée en modification suivie', ('annexe', False): 'Dans une annexe, sans marque de modification'}
RENVOI_ANNEXE = re.compile(r'\b(annexe|appendice|schedule|exhibit)\s+(?:n[°º]\s*)?([0-9]+(?:\.[0-9]+)*|[IVXLCDM]+|[A-Z])\b', re.I)


def schema(desk):
    desk.db.executescript(SCHEMA)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ---------------------------------------------------------------------------------------------------- mémoire du dossier
def _matter(desk, acteur, matter):
    """Dossier visible par la personne (liste filtrée : dossiers réservés exclus ; un alias du registre se résout) ; sinon ``introuvable``."""
    from .common import load_matters
    matter = str(matter or '')
    visibles = {str(m['id']) for m in load_matters(desk.c)}
    if matter not in visibles:
        try:
            from . import dossiers5697
            matter = dossiers5697.resoudre(desk, matter) or matter
        except Exception:   # noqa: BLE001
            pass
    if not matter or matter not in visibles:
        raise Stop('introuvable')
    return matter


def positions(desk, matter, role, toutes=False):
    schema(desk)
    rows = desk.db.execute('SELECT * FROM hv11_positions WHERE matter=?%s ORDER BY le DESC' % ('' if toutes else " AND etat='active'"), (matter,))
    out = []
    for r in rows:
        d = dict(r)
        if d['nature'] == 'limite' and role not in ROLES_LIMITE:
            d['texte'] = ''            # l'assistant voit qu'une limite existe sur ce point, pas sa teneur
            d['masque'] = True
        out.append(d)
    return out


def noter(desk, acteur, matter, nature, sujet, texte, document=''):
    owner, role = acteur
    mid = _matter(desk, acteur, matter)
    if nature not in NATURES:
        raise Stop('negociation_nature_invalide')
    if nature == 'limite' and role not in ROLES_LIMITE:
        raise Stop('negociation_limite_reservee')
    sujet = ' '.join(str(sujet or '').split())[:SUJET_MAX]
    texte = str(texte or '').replace('\r\n', '\n').strip()
    if not texte:
        raise Stop('negociation_texte_requis')
    if len(texte) > TEXTE_MAX:
        raise Stop('negociation_texte_trop_long')
    schema(desk)
    pid = uuid.uuid4().hex
    desk.db.execute('INSERT INTO hv11_positions(id,matter,nature,sujet,texte,document,auteur,le) VALUES(?,?,?,?,?,?,?,?)',
                    (pid, mid, nature, sujet or NATURES[nature], texte, str(document or '')[:500], str(owner), _now()))
    desk.db.commit()
    desk.audit('negociation56122_position', {'matter': mid, 'nature': nature})   # jamais la formulation
    return {'message': 'Noté dans la mémoire des négociations du dossier.', 'id': pid}


def retirer(desk, acteur, matter, pid):
    owner, role = acteur
    mid = _matter(desk, acteur, matter)
    schema(desk)
    r = desk.db.execute("SELECT nature FROM hv11_positions WHERE id=? AND matter=? AND etat='active'", (str(pid or ''), mid)).fetchone()
    if not r:
        raise Stop('negociation_position_introuvable')
    if r['nature'] == 'limite' and role not in ROLES_LIMITE:
        raise Stop('negociation_limite_reservee')
    desk.db.execute("UPDATE hv11_positions SET etat='retiree', retiree_le=? WHERE id=?", (_now(), str(pid)))
    desk.db.commit()
    desk.audit('negociation56122_retrait', {'matter': mid, 'nature': r['nature']})
    return {'message': 'Position retirée (conservée à l’historique).'}


# ---------------------------------------------------------------------------------------------------- retour d'un contrat
def _sections(paras):
    """Section de chaque paragraphe : corps, definitions ou annexe (titres repérés par leurs mots)."""
    out, courant = [], 'corps'
    for p in paras:
        t = p['texte'].strip()
        if ANNEXE.match(t) and len(t) < 160:
            courant = 'annexe'
        elif DEFINITIONS.match(t) and len(t) < 160:
            courant = 'definitions'
        elif ARTICLE.match(t) and len(t) < 160 and courant != 'annexe':
            courant = 'corps'
        out.append('definitions' if TERME.search(t) else courant)   # une définition reste une définition, même placée en annexe
    return out


def _exact(texte):
    """Le texte entier compte, notamment l'ordre des parties, les petits nombres et la ponctuation interne."""
    return ' '.join(str(texte or '').replace('’', "'").split()).removesuffix('.').strip()


def _profil(texte):
    mots = re.findall(r'[a-z0-9]+', fold(texte))
    utiles = frozenset(m for m in mots if len(m) >= 3 and m not in VIDES)
    return _exact(texte), utiles, tuple(m for m in mots if m in NEGATIONS)


NEGATIONS = frozenset('ne n pas jamais non aucun aucune sans nul nulle ni interdit exclu exclue'.split())
SENSIBLE = re.compile(r'\d|[%€$£<>]|\b(?:sans|sauf|sous réserve|ne|pas|jamais|aucune?|ni|uniquement|exclu\w*|interdit\w*|non)\b', re.I)


def _voisin(a, b):
    """Correspondance lexicale pour repérer les candidats. Une ressemblance ne vaut jamais accord."""
    cle, mots, _ = a
    texte, autres, _ = b
    if not cle or not texte:
        return False
    if len(mots) < 3:
        return bool(re.search(r'(?<!\w)' + re.escape(cle) + r'(?!\w)', texte, re.I))
    return len(mots & autres) >= SEUIL * len(mots)


def _extrait(t, n=320):
    t = ' '.join(str(t or '').split())
    return t if len(t) <= n else t[: n - 1].rsplit(' ', 1)[0] + ' …'


def _ecart(avant, apres):
    """Centrer les deux extraits sur le premier écart, même en fin de paragraphe."""
    a, b = avant.split(), apres.split()
    i = 0
    while i < min(len(a), len(b)) and a[i] == b[i]:
        i += 1

    def fenetre(mots):
        debit = max(0, i - 8)
        return ('… ' if debit else '') + _extrait(' '.join(mots[debit:]), 260)

    return {'avant': fenetre(a), 'apres': fenetre(b)}


def _references(textes):
    """Conserver les textes originaux pour les justifications. Ne pas écraser les définitions répétées."""
    definitions, annexes, cle = {}, {}, None
    for t in textes:
        for m in TERME.finditer(t):
            terme = ' '.join(m.group(1).split())
            definitions.setdefault(terme.casefold(), (terme, []))[1].append(t)
        m = ANNEXE.match(t.strip())
        if m and len(t.strip()) < 160:
            n = re.match(r'\s*(?:n[°º]\s*)?([0-9]+(?:\.[0-9]+)*|[IVXLCDM]+|[A-Z])\b', t.strip()[m.end() :], re.I)
            cle = n.group(1).upper() if n else None
        if cle is not None:
            annexes.setdefault(cle, []).append(t)
    return ({k: (nom, ' '.join(v)) for k, (nom, v) in definitions.items()}, {k: ' '.join(v) for k, v in annexes.items()})


def _renvois(paras, sections, reference, constats):
    avant, ann_av = _references(reference)
    apres, ann_ap = _references(p['texte'] for p in paras if p['texte'].strip())
    existantes = {_exact(t) for t in reference}
    changements = []
    for k in sorted(avant.keys() | apres.keys()):
        nom = (avant.get(k) or apres[k])[0]
        a, b = avant.get(k, ('', ''))[1], apres.get(k, ('', ''))[1]
        if _exact(a) != _exact(b):
            changements.append((re.compile(r'(?<!\w)' + r'\s+'.join(map(re.escape, nom.split())) + r'(?!\w)', re.I), nom, a, b))
    for p, sec in zip(paras, sections):
        if sec != 'corps' or not p['texte'].strip() or _exact(p['texte']) not in existantes:
            continue

        def signaler(type_, nom, a, b):
            mot = 'définition' if type_ == 'definition' else 'annexe'
            etat = 'modifiée' if a and b else ('introuvable dans le retour' if a else 'ajoutée dans le retour')
            constats.append(
                {
                    'code': type_ + '_modifiee',
                    'gravite': 'important',
                    'bloc': 'b%d' % p['index'],
                    'section': sec,
                    'titre': 'Clause inchangée, mais ' + mot + ' ' + etat,   # 5.6.123 : libellé historique (traduit) gardé
                    'sujet': nom,
                    'detail': 'Contrôler la portée du renvoi et réclamer tout élément manquant.',
                    'extrait': _extrait(p['texte']),
                    **_ecart(a, b),
                }
            )

        for motif, nom, a, b in changements:
            if motif.search(p['texte']):
                signaler('definition', nom, a, b)
        for k in sorted({m.group(2).upper() for m in RENVOI_ANNEXE.finditer(p['texte'])}):
            a, b = ann_av.get(k, ''), ann_ap.get(k, '')
            if _exact(a) != _exact(b):
                signaler('annexe', 'Annexe ' + k, a, b)


def _sans_marques(paras, sections, reference, constats):
    """Aligner sur les paragraphes identiques puis rapprocher les modifications sensibles du corps du texte."""
    from difflib import SequenceMatcher

    vus = {c['bloc'] for c in constats}
    refs = [_exact(t) for t in reference]
    actuels = [_exact(p['texte']) for p in paras]
    deja = set(refs)
    # Borner les cas pathologiques des très longs actes et des paragraphes répétés.
    if len(refs) + len(actuels) > 6000:
        return False
    anciennes_sections = _sections([{'texte': t} for t in reference])
    presents = set(actuels)
    retraits = {_exact(' '.join(s['texte'] for s in p['segments'] if s['genre'] == 'del')) for p in paras}
    for op, i, j, k, fin in SequenceMatcher(None, refs, actuels).get_opcodes():
        if op == 'delete':
            for z in range(i, j):
                if (
                    anciennes_sections[z] != 'corps'
                    or not refs[z]
                    or refs[z] in presents
                    or refs[z] in retraits
                    or ARTICLE.match(refs[z])
                ):
                    continue
                constats.append(
                    {
                        'code': 'suppression_sans_marque',
                        'gravite': 'important',
                        'bloc': 'r%d' % z,
                        'section': 'corps',
                        'titre': 'Passage de référence non retrouvé',
                        'sujet': '',
                        'detail': 'Contrôler une suppression ou un déplacement dans le retour.',
                        'extrait': _extrait(reference[z]),
                        'avant': _extrait(reference[z]),
                        'apres': '',
                    }
                )
        if op not in ('replace', 'insert'):
            continue
        for n in range(k, fin):
            p, b = paras[n], actuels[n]
            bloc = 'b%d' % p['index']
            if (
                not b
                or b in deja
                or sections[n] != 'corps'
                or bloc in vus
                or ARTICLE.match(b)
                or not SENSIBLE.search(b)
                and not any(SENSIBLE.search(r) for r in refs[i : min(j, i + 20)])
            ):
                continue
            possibles = range(i, min(j, i + 20))
            cible = _profil(b)[1]

            def score(z):
                m = _profil(refs[z])[1]
                return len(cible & m) / max(1, len(cible | m))

            proche = max(possibles, key=score, default=None)
            a = reference[proche] if proche is not None and score(proche) >= 0.5 else ''
            if not a and not SENSIBLE.search(b):
                continue
            constats.append(
                {
                    'code': 'ecart_sans_marque',
                    'gravite': 'important',
                    'bloc': bloc,
                    'section': sections[n],
                    'titre': 'Écart sans révision Word' if a else 'Nouvelle formulation sans révision Word',
                    'sujet': '',
                    'detail': 'Vérifier la différence et sa portée. Le rapprochement des paragraphes est indicatif.',
                    'extrait': _extrait(p['texte']),
                    **_ecart(a, p['texte']),
                }
            )
    return True


def comparer(paras, reference, memoire):
    """Comparer le texte proposé, hors suppressions. Ne jamais utiliser les limites internes comme modèle de texte."""
    paras = [p for p in paras if p['texte'].strip() or any(s['genre'] == 'del' for s in p['segments'])]
    sections = _sections(paras)
    constats, limites = [], []
    profils = [_profil(p['texte']) for p in paras]
    connus = {_exact(t) for t in (reference or [])}
    refus, concessions = [], []
    for m in memoire:
        if m['nature'] not in ('refus', 'concession', 'accord') or not str(m.get('texte') or '').strip():
            continue
        (refus if m['nature'] == 'refus' else concessions).append((m, _profil(m['texte'])))
    # Deux paragraphes successifs seulement, dans la même section et sans titre intercalaire.
    joints = {}
    if refus:
        for i in range(len(paras) - 1):
            a, b = profils[i][0], profils[i + 1][0]
            if (
                a
                and b
                and sections[i] == sections[i + 1]
                and not re.search(r'[.;!?]\s*$', paras[i]['texte'])
                and not ARTICLE.match(a)
                and not ARTICLE.match(b)
                and not ANNEXE.match(a)
                and not ANNEXE.match(b)
            ):
                joints[i] = _profil(paras[i]['texte'] + ' ' + paras[i + 1]['texte'])
    for m, cible in refus:
        for i, (p, sec, profil) in enumerate(zip(paras, sections, profils)):
            texte = p['texte']
            fin = i
            if not _voisin(cible, profil):
                if (
                    i not in joints
                    or len(cible[1]) < 3
                    or not _voisin(cible, joints[i])
                    or _voisin(cible, profils[i + 1])
                    or not cible[1] & profil[1]
                    or not cible[1] & profils[i + 1][1]
                ):
                    continue
                fin, profil = i + 1, joints[i]
                texte += ' ' + paras[fin]['texte']
            inversion = cible[2] != profil[2]
            if inversion and profil[0] in connus and not cible[2] and 'pas' in profil[2] and ('ne' in profil[2] or 'n' in profil[2]):
                continue
            certain = not inversion and bool(re.search(r'(?<!\w)' + re.escape(cible[0]) + r'(?!\w)', profil[0], re.I))
            insere = any(s['genre'] == 'ins' for q in paras[i : fin + 1] for s in q['segments'])
            constats.append(
                {
                    'code': 'refus_reapparu' if certain else 'refus_proche',
                    'gravite': 'critique' if certain else 'important',
                    'bloc': 'b%d' % p['index'],
                    'section': sec,
                    'titre': 'Un refus déjà opposé réapparaît' if certain else 'Formulation proche d’un refus à vérifier',
                    'sujet': m['sujet'],
                    'position': m['id'],
                    'detail': OU_REFUS[(sec, insere)]
                    + (' · deux paragraphes successifs' if fin != i else '')
                    + (' · vérifier le sens de la négation' if inversion else ''),
                    'extrait': _extrait(texte),
                    'refuse': _extrait(m['texte']),
                    **({'bloc_fin': 'b%d' % paras[fin]['index']} if fin != i else {}),
                }
            )
    vus = {c['bloc'] for c in constats} | {c['bloc_fin'] for c in constats if c.get('bloc_fin')}
    for p, sec, profil in zip(paras, sections, profils):
        ins = ' '.join(s['texte'] for s in p['segments'] if s['genre'] == 'ins').strip()
        sup = ' '.join(s['texte'] for s in p['segments'] if s['genre'] == 'del').strip()
        bloc = 'b%d' % p['index']
        if not (ins or sup) or bloc in vus:
            continue
        retire = not profil[0] and any(x[0] == _exact(sup) for _, x in refus)
        exacte = next((c for c, x in concessions if ins and not sup and x[0] == profil[0]), None)
        voisine = next((c for c, x in concessions if _voisin(x, profil)), None) if not exacte else None
        pos = exacte or voisine
        titre = (
            'Concession déjà accordée'
            if exacte
            else 'Suppression proposée d’un texte refusé'
            if retire
            else 'Écart avec une concession du dossier'
            if voisine
            else 'Modification proposée par l’autre partie'
        )
        constats.append(
            {
                'code': 'modification_adverse',
                'gravite': 'info' if exacte or retire else 'important',
                'bloc': bloc,
                'section': sec,
                'titre': titre,
                'sujet': pos['sujet'] if pos else '',
                'position': pos['id'] if pos else '',
                'detail': (
                    'Contrôler les parties, chiffres et conditions avant de répondre.'
                    if voisine
                    else 'La suppression doit encore être confirmée.'
                    if retire
                    else ' · '.join(
                        x
                        for x in (
                            ('Ajout : « %s »' % _extrait(ins, 200)) if ins else '',
                            ('Retrait : « %s »' % _extrait(sup, 200)) if sup else '',
                        )
                        if x
                    )
                ),
                'extrait': _extrait(p['texte'] or sup),
                **(_ecart(voisine['texte'], p['texte']) if voisine else {}),
                **({'origine': 'Position du dossier'} if voisine else {}),
            }
        )
    if not any((t or '').strip() for t in (reference or [])):
        limites.append(
            'Aucune version de référence : les définitions et annexes n’ont pas été comparées. Choisissez la version envoyée.'
        )
    else:
        _renvois(paras, sections, reference, constats)
        # Une formulation acceptée peut changer d'effet par renvoi.
        impacts = {c['bloc'] for c in constats if c['code'] in ('definition_modifiee', 'annexe_modifiee')}
        for c in constats:
            if c['bloc'] in impacts and c['gravite'] == 'info' and c.get('position'):
                c.update(
                    titre='Texte connu, portée à confirmer',
                    gravite='important',
                    detail='La position antérieure ne suffit plus. Contrôler le renvoi modifié.',
                )
        if not _sans_marques(paras, sections, reference, constats):
            limites.append('Document long. La comparaison des modifications sans suivi a été omise.')
    limites.append(
        'Contrôle partiel du texte. Vérifiez aussi les suppressions, annexes séparées, tableaux et formulations indirectes.'
    )
    ordre = {'critique': 0, 'important': 1, 'info': 2}
    constats.sort(key=lambda c: (ordre[c['gravite']], int(c['bloc'][1:])))
    compte = {g: sum(1 for c in constats if c['gravite'] == g) for g in ordre}
    if compte['critique']:
        resume = '%d refus réapparu(s) : ces points ne sont pas réglés.' % compte['critique']
    elif compte['important']:
        resume = '%d point(s) à examiner avant de répondre.' % compte['important']
    elif compte['info']:
        resume = '%d information(s) à confirmer avant de répondre.' % compte['info']
    else:
        resume = 'Aucun point relevé par ce rapprochement : relisez tout de même le document revenu.'
    if compte['critique'] and compte['important']:
        resume += ' %d autre(s) point(s) à examiner.' % compte['important']
    limites += [
        'Une reformulation profonde peut échapper au contrôle. Vérifier le sens et les conditions de chaque rapprochement.',
        'Seuls les refus, concessions et accords notés dans la mémoire du dossier sont recherchés.',
    ]
    return {'constats': constats, 'compte': compte, 'resume': resume, 'limites': limites}


def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def examiner(desk, acteur, path, reference='', client=None):
    from . import docx_suivi56122 as D
    from .vue_scindee56122 import _verifier_acces
    owner, role = acteur
    path, matter = _verifier_acces(desk, owner, role, path)
    c = _client(desk, client)
    _z, xml = D.lire(c.download(c.stat(path)))
    paras = D.paragraphes(xml)
    ref_textes, ref_nom = None, ''
    if reference:
        rpath, rmatter = _verifier_acces(desk, owner, role, reference)
        if rmatter != matter:
            raise Stop('introuvable')
        try:
            _z2, xml2 = D.lire(c.download(c.stat(rpath)))
        except Stop:
            raise Stop('negociation_reference_illisible') from None
        ref_textes, ref_nom = [p['texte'] for p in D.paragraphes(xml2) if p['texte'].strip()], PurePosixPath(rpath).name
    else:
        from .reprise56122 import depart
        ref_textes = depart(desk, path)
        ref_nom = 'version de départ connue' if ref_textes else ''
    out = comparer(paras, ref_textes, positions(desk, matter, role) if matter else [])
    out.update(nom=PurePosixPath(path).name, chemin=path, dossier=matter, reference=ref_nom)
    desk.audit('negociation56122_examen', {'matter': matter, 'critiques': out['compte']['critique'], 'importants': out['compte']['important']})
    return out


def documents_word(desk, matter, path):
    """Documents Word du dossier proposés comme version de référence (index des documents), hors le document examiné."""
    try:
        from .index import DocumentIndex
        i = DocumentIndex(desk.c['state_dir'])
        try:
            return [r[0] for r in i.db.execute("SELECT path FROM docs WHERE matter=? AND lower(path) LIKE '%.docx' AND path<>? ORDER BY path LIMIT 200", (matter, path))]
        finally:
            i.db.close()
    except Exception:   # noqa: BLE001
        return []


# ---------------------------------------------------------------------------------------------------- page et API
def lien(prefix, path, matter=''):
    from urllib.parse import urlencode
    return prefix + '/documents/edit?' + urlencode({'vue': 'negociation', 'path': path, 'matter': matter})


def page_html(desk, prefix, path, matter=''):
    options = ''.join('<option value="%s">%s</option>' % (e(p, quote=True), e(PurePosixPath(p).name)) for p in documents_word(desk, matter, path))
    return ('<section class="ng122" data-ng122 data-chemin="%s" data-dossier="%s">'
            '<div class="ra122-barre"><a class="ax-btn ghost" href="%s">← Documents</a><h1>Mémoire des négociations <span class="ax-muted notranslate">%s</span></h1></div>'
            '<p class="ax-muted">Ce qui a été refusé, accordé ou réservé dans ce dossier, et ce que le contrat revenu en fait. Rien n’est modifié dans le '
            'document ; la mémoire reste propre au dossier.</p>'
            '<form class="ra122-form" data-ng122-examiner><label>Version de référence<select name="reference"><option value="">Version de départ connue</option>%s</select></label>'
            '<button type="submit" class="ax-btn">Examiner ce document</button></form>'
            '<p class="ax-muted" role="status" aria-live="polite" data-ng122-etat></p><div data-ng122-resultat></div>'
            # 5.6.122 (lot HN) : contrôle approfondi en quatre étapes (conduite56122) : chaque affirmation de l'IA relue par le code
            '<section class="hn122 ax-card" data-hn122><h2 class="ng122-titre">Contrôle approfondi en quatre étapes</h2>'
            '<p class="ax-muted">Contrôle déterministe, contrôle sémantique par l’IA (reformulations, contournements, contradictions '
            'implicites), contrôle contradictoire (arguments de l’autre partie), recommandation stratégique. Une citation de l’IA non '
            'retrouvée mot pour mot dans le contrat est écartée ; les limites du mandat ne sont jamais transmises. Rien n’est envoyé.</p>'
            '<p class="hn122-actions"><button type="button" class="ax-btn" data-hn122-lancer>Lancer le contrôle approfondi</button> '
            '<button type="button" class="ax-btn ghost" data-hn122-arreter hidden>Arrêter</button></p>'
            '<ol class="hn122-etapes" data-hn122-etapes></ol><p class="ax-muted" role="status" aria-live="polite" data-hn122-etat></p>'
            '<div data-hn122-resultat></div></section>'
            '<h2 class="ng122-titre">Mémoire du dossier</h2><ul class="ng122-positions" data-ng122-positions></ul>'
            '<details class="ax-card ng122-ajout"><summary>Noter un refus, une concession, une limite ou un accord</summary>'
            '<form class="ra122-decision" data-ng122-noter><label class="ra122-champ">Nature<select name="nature">%s</select></label>'
            '<label class="ra122-champ">Sujet<input name="sujet" maxlength="%d" placeholder="Ex. : plafond de responsabilité"></label>'
            '<label class="ra122-champ">Formulation<textarea name="texte" rows="3" maxlength="%d"></textarea></label>'
            '<button type="submit" class="ax-btn">Noter</button></form></details>'
            '<details class="ra122-limites"><summary>Limites de ce contrôle</summary><ul data-ng122-limites></ul></details>'
            '</section><script defer src="%s/static/v56122-negociation.js"></script><script defer src="%s/static/v56122-conduite.js"></script>') % (
        e(path, quote=True), e(matter, quote=True), e(prefix + '/documents', quote=True), e(PurePosixPath(path).name), options,
        ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in NATURES.items()), SUJET_MAX, TEXTE_MAX, e(prefix, quote=True), e(prefix, quote=True))


def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method, client=None):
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
        acteur = (owner, role)
        if route == 'examiner':
            return out(examiner(desk, acteur, data.get('path'), str(data.get('reference') or ''), client))
        if route == 'noter':
            return out(noter(desk, acteur, data.get('matter'), str(data.get('nature') or ''), data.get('sujet'), data.get('texte'), data.get('document')))
        if route == 'retirer':
            return out(retirer(desk, acteur, data.get('matter'), data.get('id')))
        mid = _matter(desk, acteur, data.get('matter'))
        return out({'positions': positions(desk, mid, role), 'natures': NATURES})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': MESSAGES.get(code) or explain(code)},
                   {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found', 'introuvable': '404 Not Found',
                    'dossier_reserve': '403 Forbidden', 'negociation_limite_reservee': '403 Forbidden',
                    'negociation_position_introuvable': '404 Not Found'}.get(code, '422 Unprocessable Entity'))

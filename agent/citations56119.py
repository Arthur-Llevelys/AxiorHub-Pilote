"""5.6.119 (lot C, C1) : citations contrôlées avant restitution.

Décision (cahier 5.6.119, § 4 C1, accord du 2026-12-06 ; seuil décidé le 2026-12-07) : aucune référence juridique absente des sources
récupérées pendant la mission n'apparaît sans marque dans une carte « Résultat à valider » ou dans une réponse de l'assistant.

- ``controler_reponse(texte, sources_recuperees)`` : chaque référence détectée dans le texte (article, décision, ECLI, numéro de pourvoi,
  numéro du Conseil d'État ou du Conseil constitutionnel, CELEX) doit correspondre à une source récupérée ; sinon la phrase qui la porte est
  marquée « À relire » et la référence est listée dans « Ce qui n'a pas pu être vérifié ». La détection reprend l'extraction déterministe
  existante (``references56108.extraire``, ``refs470``), complétée par l'ECLI et le CELEX : aucun second extracteur d'articles.
- **Aucun rattachement par proximité** : un article n'est rattaché à un texte que si la citation nomme ce texte (« article 1240 du code
  civil ») ET qu'une source porte le même article du même texte. Un article cité sans son texte (« article 700 ») est « À relire » (texte non
  nommé) ; une source qui cite un article sans dire de quel code il relève ne rattache rien.
- Sources admises : les autorités revérifiées sur la source officielle (``legal_research.legal_source``), les passages et pièces relus par
  le programme (lecture déterministe des pièces, extraits de l'index) ; jamais une piste non vérifiée, jamais un texte produit par un modèle.
- **Seuil de proximité** (``SEUIL_DEFAUT`` = 0,35, réglable dans Paramètres › IA › Recherche dans les documents) : part des mots utiles de la
  question présents dans le passage (comparaison locale, sans réseau ni modèle). Sous le seuil pour tous les passages : « Aucun passage du
  dossier ne répond assez précisément à la question », avec les trois passages les plus proches en pistes.

Limites : le contrôle dit si une référence figure dans les sources récupérées ; il ne dit ni que la source est applicable ni que la règle est
bien interprétée (l'avocat en juge). Une référence absente de l'extraction (forme inhabituelle) n'est pas contrôlée : la liste des formes
reconnues est celle de ``refs470`` et de ce module.
"""
import json
import re
import secrets

from .common import Stop, fold

PREFIXE = 'm56119/citations/'
ROLES = ('administrateur', 'avocat', 'assistant')
MARQUE = 'À relire'
MARQUE_TEXTE = '[À relire]'
TITRE_NON_VERIFIE = 'Ce qui n’a pas pu être vérifié'
SETTING_SEUIL = 'citations56119:seuil_proximite'
SEUIL_DEFAUT = 0.35
SEUIL_MIN, SEUIL_MAX = 0.05, 0.95
PISTES = 3
PHRASE_MAX = 240
MOTIFS = {'absente_des_sources': 'absente des sources récupérées pendant la mission',
          'texte_non_nomme': 'article cité sans le texte (code ou loi) auquel il appartient : non rattaché'}
TYPES = {'article': 'Article', 'decision': 'Décision', 'ecli': 'ECLI', 'celex': 'Texte de l’Union (CELEX)'}
MESSAGES = {
    'aucun_passage_assez_proche': 'Aucun passage du dossier ne répond assez précisément à la question.',
    'pistes_proches': 'Passages les plus proches, à titre de pistes :',
    'seuil_invalide': 'Choisissez un seuil entre 0,05 et 0,95.',
    'version_perimee': 'Le réglage a changé depuis l’affichage : rechargez la page.',
    'cle_requise': 'Demande incomplète : rechargez la page.',
    'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'introuvable': 'Action introuvable.',
    'reglage_enregistre': 'Seuil enregistré.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'version_perimee': '409 Conflict', 'introuvable': '404 Not Found'}

ECLI = re.compile(r'\bECLI:[A-Z]{2}:[A-Z0-9]{1,7}:\d{4}:[A-Z0-9.]{1,30}', re.I)
CELEX = re.compile(r'(?<![A-Za-z0-9])([1-9CE]\d{4}[A-Z]{1,2}\d{4}(?:\(\d{2}\))?)(?![A-Za-z0-9])')
_ABREVIATIONS = frozenset(('cass', 'civ', 'com', 'soc', 'crim', 'art', 'al', 'ch', 'req', 'bull', 'pl', 'ass', 'plén', 'plen', 'cf', 'obs',
                           'jur', 'ibid', 'op', 'cit', 'sect', 'mme', 'm', 'me', 'mm', 'dr', 'av', 'ca', 'ce', 'cc', 'tj', 't', 'rec', 'leb',
                           'gaz', 'pal', 'rev', 'trim', 'proc', 'pén', 'pen', 'cons', 'consom', 'trav', 'urb', 'assur', 'vol', 'no', 'n',
                           'p', 'pp', 'c', 'mon', 'fin', 'sec', 'env', 'éd', 'ed', 'etc', 'adm', 'admin', 'jcp', 'aj', 'rtd', 'rjs', 'bjs',
                           'janv', 'févr', 'fevr', 'avr', 'juil', 'sept', 'oct', 'nov', 'déc', 'dec'))


# ------------------------------------------------------------------------------------------------ détection
def detecter(texte):
    """Références d'un texte, triées par position : ``[{cle, type, brut, debut, fin, code, numero}]``. Reprend
    ``references56108.extraire`` (articles, décisions, pourvois, numéros CE et CC, décisions datées, RG) et y ajoute ECLI et CELEX."""
    from .references56108 import extraire
    texte = str(texte or '')
    speciaux = []
    for m in ECLI.finditer(texte):
        brut = m.group(0).rstrip('.')
        speciaux.append({'cle': 'ecli:' + brut.upper(), 'type': 'ecli', 'brut': brut, 'debut': m.start(), 'fin': m.start() + len(brut), 'code': '',
                         'numero': brut.upper()})
    for m in CELEX.finditer(texte):
        if any(s['debut'] <= m.start() < s['fin'] for s in speciaux):
            continue
        brut = m.group(1)
        speciaux.append({'cle': 'celex:' + brut.upper(), 'type': 'celex', 'brut': brut, 'debut': m.start(1), 'fin': m.end(1), 'code': '', 'numero': brut.upper()})
    out = [r for r in extraire(texte) if not any(s['debut'] <= r['debut'] < s['fin'] or r['debut'] <= s['debut'] < r['fin'] for s in speciaux)]
    out += speciaux
    out.sort(key=lambda r: (r['debut'], r['fin']))
    return out


def _bornes(texte):
    """Débuts de phrase : après « . », « ! », « ? » ou « … » suivis d'un blanc et d'une lettre non minuscule (abréviations juridiques
    courantes écartées : « Cass. civ. 1re », « art. », « n° »…), et après chaque saut de ligne."""
    debuts = {0}
    for m in re.finditer(r'\n+', texte):
        debuts.add(m.end())
    for m in re.finditer(r'([.!?…])(\s+)(?=\S)', texte):
        suivant = texte[m.end()]
        if suivant.islower():
            continue
        if m.group(1) == '.':
            mot = re.search(r'([A-Za-zÀ-ÿ]+)$', texte[max(0, m.start() - 12):m.start()])
            if mot and (mot.group(1).lower() in _ABREVIATIONS or len(mot.group(1)) == 1):
                continue
        debuts.add(m.end())
    return sorted(debuts)


def _phrase(texte, debuts, position):
    """(début, fin) de la phrase qui contient ``position`` ; la fin exclut les blancs finals."""
    d = max(x for x in debuts if x <= position)
    suivants = [x for x in debuts if x > position]
    f = suivants[0] if suivants else len(texte)
    while f > d and texte[f - 1].isspace():
        f -= 1
    return d, f


# ------------------------------------------------------------------------------------------------ sources récupérées
_CHAMPS = ('reference', 'identifier', 'identifiant', 'identifiant_officiel', 'ecli', 'celex', 'title', 'titre', 'exact_excerpt', 'extrait_exact',
           'excerpt', 'extrait', 'texte', 'text', 'summary', 'subject', 'numero', 'court', 'date')


def _texte_source(source):
    if isinstance(source, str):
        return source
    if not isinstance(source, dict):
        return ''
    morceaux = [str(source.get(k) or '') for k in _CHAMPS]
    if source.get('code') and (source.get('article') or source.get('numero')):
        morceaux.append('article %s du %s' % (source.get('article') or source.get('numero'), source.get('code')))
    return '\n'.join(m for m in morceaux if m.strip())


def _plie(x):
    return re.sub(r'[^a-z0-9]', '', fold(str(x or '')))


class Connues:
    """Références portées par les sources récupérées, normalisées pour la comparaison (aucune proximité : égalité des clés)."""

    def __init__(self, sources):
        from .refs470 import POURVOI, _norm_pourvoi, canonical_code, normalize_number
        self.articles, self.decisions, self.ecli, self.celex = set(), set(), set(), set()
        textes = []
        for s in sources or ():
            t = _texte_source(s)
            if not t.strip():
                continue
            textes.append(t)
            for r in detecter(t):
                if r['type'] == 'article':
                    if r['code']:
                        self.articles.add((r['code'], r['numero']))
                elif r['type'] == 'ecli':
                    self.ecli.add(r['numero'])
                elif r['type'] == 'celex':
                    self.celex.add(r['numero'])
                else:
                    self.decisions.add(r['cle'])
            if isinstance(s, dict):   # identité déclarée de la source (champs structurés), en plus de son texte
                code = canonical_code(str(s.get('code') or '')) or ''
                num = str(s.get('article') or s.get('numero') or '')
                if code and num:
                    self.articles.add((code, normalize_number(num)))
                for k in ('identifier', 'identifiant', 'reference', 'numero'):
                    v = str(s.get(k) or '').strip()
                    m = POURVOI.fullmatch(v)
                    if m:
                        self.decisions.add('pourvoi:' + _norm_pourvoi(m.group(1)))
                    elif re.fullmatch(r'\d{5,7}', v) and 'conseil' in fold(str(s.get('court') or '')):
                        self.decisions.add('ce:' + v)
                if s.get('ecli'):
                    self.ecli.add(str(s['ecli']).strip().rstrip('.').upper())
                if s.get('celex'):
                    self.celex.add(str(s['celex']).strip().upper())
        self.plie = _plie(' '.join(textes))

    def motif(self, ref):
        """'' si la référence est rattachée à une source récupérée, sinon le motif (``MOTIFS``)."""
        if ref['type'] == 'article':
            if not ref['code']:
                return 'texte_non_nomme'
            return '' if (ref['code'], ref['numero']) in self.articles else 'absente_des_sources'
        if ref['type'] == 'ecli':
            return '' if ref['numero'] in self.ecli else 'absente_des_sources'
        if ref['type'] == 'celex':
            return '' if ref['numero'] in self.celex or _plie(ref['numero']) in self.plie else 'absente_des_sources'
        if ref['cle'] in self.decisions:
            return ''
        if ref['cle'].startswith('rg:'):   # numéro de rôle repris d'une pièce relue (le dossier lui-même) : rattaché
            return '' if _plie(ref['numero']) and _plie(ref['numero']) in self.plie else 'absente_des_sources'
        return 'absente_des_sources'


# ------------------------------------------------------------------------------------------------ contrôle avant restitution
def _court(texte, n=PHRASE_MAX):
    t = re.sub(r'\s+', ' ', str(texte or '')).strip()
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


_NUMERO = r'(?:(?:articles?|art\.)\s*)?(?:[LRDA]\.?\s?\*?)?\d+(?:-\d+)*'
_SUITE = re.compile(r'(?:\s*(?:,|et|ou)\s*%s)+\s+(?:du|de la|de l[’\'])\s*' % _NUMERO, re.I)
_AVANT = re.compile(r'\b((?:code|constitution)\b[^,;:.()|]{0,60}?)\s*,?\s*(?:articles?|art\.)?\s*$', re.I)


def _code_en_tete(texte):
    """Le code nommé au tout début de ``texte`` (« Code de la propriété intellectuelle. », « Code civil et ») : l'écriture reconnue la plus longue."""
    from .refs470 import canonical_code
    mots = re.match(r'[^,;:.()|\n«»]*', texte)[0].split()[:9]
    return next((c for n in range(len(mots), 0, -1) for c in [canonical_code(' '.join(mots[:n]))] if c), '')


def _code_de_la_liste(texte, ref):
    """5.6.135 : « L122-6, L714-1 et L131-3 du Code de la propriété intellectuelle », « Code civil, articles 1170 et 1171 » : un seul nom de code vaut pour toute la liste."""
    from .refs470 import canonical_code
    suite = _SUITE.match(texte, ref['fin'])
    if suite:
        return _code_en_tete(texte[suite.end():suite.end() + 90])
    avant = _AVANT.search(texte[max(0, ref['debut'] - 90):ref['debut']])
    return canonical_code(avant[1]) or '' if avant else ''


def controler_reponse(texte, sources_recuperees, contexte=()):
    """Contrôle d'un texte avant sa restitution (carte « Résultat à valider », réponse de l'assistant).

    ``sources_recuperees`` : sources récupérées pendant la mission (dictionnaires de ``legal_research.legal_source``, passages ou pièces relus
    — champs ``reference``, ``identifier``, ``ecli``, ``title``, ``exact_excerpt``, ``excerpt``, ``texte``, ``code`` + ``article``… — ou
    chaînes). ``contexte`` : textes de référence du dossier lui-même (numéro de rôle), jamais un texte produit par un modèle.

    Rend ``{references, a_relire, non_verifie, texte_marque, complet, nombre}`` : chaque phrase qui porte une référence non rattachée est
    suivie de « [À relire] » dans ``texte_marque`` ; ``non_verifie`` alimente « Ce qui n'a pas pu être vérifié »."""
    texte = str(texte or '')
    connues = Connues(list(sources_recuperees or ()) + list(contexte or ()))
    debuts = _bornes(texte)
    refs, phrases = [], {}
    trouvees = detecter(texte)
    codes = {}
    for r in trouvees:
        if r['type'] == 'article' and not r.get('code'):
            code = _code_de_la_liste(texte, r)
            if code:
                r['code'], r['cle'] = code, 'art:%s:%s' % (code, r['numero'])
        if r['type'] == 'article' and r.get('code'):
            codes.setdefault(r['numero'], {})[r['code']] = r
    for r in trouvees:
        if r['type'] == 'article' and not r.get('code') and len(codes.get(r['numero'], ())) == 1:      # 5.6.135 : « article 700 », nommé avec son code ailleurs dans le même écrit
            r = {**next(iter(codes[r['numero']].values())), **{k: r[k] for k in ('brut', 'debut', 'fin')}}
        motif = connues.motif(r)
        d, f = _phrase(texte, debuts, r['debut'])
        item = {'cle': r['cle'], 'type': r['type'], 'type_libelle': TYPES.get(r['type'], r['type']), 'brut': _court(r['brut'], 160),
                'debut': r['debut'], 'fin': r['fin'], 'etat': 'a_relire' if motif else 'rattachee', 'motif': motif,
                'motif_libelle': MOTIFS.get(motif, ''), 'phrase': _court(texte[d:f])}
        refs.append(item)
        if motif:
            phrases.setdefault((d, f), []).append(item['brut'])
    marque = texte
    for (d, f) in sorted(phrases, reverse=True):
        if not marque[f:f + len(MARQUE_TEXTE) + 2].lstrip().startswith(MARQUE_TEXTE):
            marque = marque[:f] + ' ' + MARQUE_TEXTE + marque[f:]
    vus, non_verifie = set(), []
    for x in refs:
        if x['etat'] == 'a_relire' and (x['cle'], x['motif']) not in vus:
            vus.add((x['cle'], x['motif']))
            non_verifie.append({'reference': x['brut'], 'type': x['type'], 'motif': x['motif'],
                                'libelle': '« %s » : %s' % (x['brut'], MOTIFS[x['motif']])})
    a_relire = [{'phrase': _court(texte[d:f]), 'references': list(dict.fromkeys(b))} for (d, f), b in sorted(phrases.items())]
    return {'references': refs, 'a_relire': a_relire, 'non_verifie': non_verifie, 'texte_marque': marque, 'complet': not non_verifie,
            'nombre': {'detectees': len(refs), 'rattachees': sum(1 for x in refs if x['etat'] == 'rattachee'), 'a_relire': len(refs) - sum(1 for x in refs if x['etat'] == 'rattachee')},
            'titre_non_verifie': TITRE_NON_VERIFIE}


LECTURES_DETERMINISTES = ('lecture_pieces', 'lecture_echanges', 'lecture_ecriture', 'lecture_ecritures', 'lecture_ecriture_adverse', 'selection_ecritures')


def sources_de_mission(par_type):
    """Sources récupérées pendant une mission, à partir des contenus de ses tâches (``{type de tâche: [contenu, ...]}``) : autorités
    revérifiées de la tâche « recherche » (``sources_juridiques``) et extraits des lectures déterministes des pièces et échanges. Les pistes non
    vérifiées et les contenus produits par un modèle (analyses, sections, relecture) n'en font jamais partie."""
    out = []
    for typ, contenus in (par_type or {}).items():
        for c in contenus or ():
            if not isinstance(c, dict):
                continue
            if typ == 'recherche':
                out += [s for s in c.get('sources_juridiques') or [] if isinstance(s, dict)]
            elif typ in LECTURES_DETERMINISTES or str(typ).startswith('lecture_'):
                for it in c.get('items') or []:
                    if isinstance(it, dict) and (it.get('excerpt') or it.get('texte') or it.get('text')):
                        out.append({'title': str(it.get('name') or it.get('path') or ''), 'excerpt': str(it.get('excerpt') or it.get('texte') or it.get('text') or '')})
    return out


def lignes_carte(controle):
    """Lignes du « Reste à vérifier » d'une carte (liste toujours affichée) : phrases « À relire » puis « Ce qui n'a pas pu être vérifié »."""
    out = ['%s : « %s »' % (MARQUE, p['phrase']) for p in (controle or {}).get('a_relire', [])]
    out += ['%s : %s.' % (TITRE_NON_VERIFIE, x['libelle']) for x in (controle or {}).get('non_verifie', [])]
    return out


def resume_carte(controle):
    """Section ``citations`` d'une carte (données) : compte, phrases à relire, références non vérifiées ; sans le texte complet."""
    c = controle or {}
    return {'titre_non_verifie': TITRE_NON_VERIFIE, 'marque': MARQUE, 'complet': bool(c.get('complet', True)), 'nombre': c.get('nombre') or {},
            'a_relire': list(c.get('a_relire') or [])[:30], 'non_verifie': list(c.get('non_verifie') or [])[:30]}


def annoter_reponse(result, sources, contexte=(), marquer=True):
    """Réponse de l'assistant (``{'answer', 'limits', ...}``) : phrases marquées « [À relire] » et références non rattachées ajoutées aux
    limites (« Ce qui n'a pas pu être vérifié : … »). Rend le contrôle. Ne retire rien du texte. ``marquer`` : faux, seules les limites le disent."""
    controle = controler_reponse(result.get('answer'), sources, contexte)
    if controle['non_verifie']:
        if marquer:
            result['answer'] = controle['texte_marque']
        result['limits'] = list(result.get('limits') or []) + ['%s : %s.' % (TITRE_NON_VERIFIE, x['libelle']) for x in controle['non_verifie']]
    return controle


# ------------------------------------------------------------------------------------------------ seuil de proximité des passages
def _mots(texte):
    from .recherche5695 import _mots as mots
    return mots(texte)


def proximite(question, texte):
    """Part (0 à 1) des mots utiles de la question présents dans le passage ; un mot de 5 lettres ou plus est retrouvé par ses 5 premières
    lettres (pluriels, accords). Question sans mot utile : 1 (rien à mesurer, aucun passage écarté)."""
    q = _mots(question)
    if not q:
        return 1.0
    t = _mots(texte)
    prefixes = {m[:5] for m in t if len(m) >= 5}
    n = sum(1 for m in q if m in t or (len(m) >= 5 and m[:5] in prefixes))
    return round(n / len(q), 4)


def appliquer_seuil(passages, question, seuil):
    """(retenus, pistes) : chaque passage reçoit ``proximite``. Le seuil porte sur l'ensemble (cahier C1.3 : « sous le seuil pour TOUS les
    passages ») : si au moins un passage l'atteint (ou un élément validé par l'avocat, déjà filtré par sa pertinence), tous les passages
    classés sont gardés dans leur ordre ; sinon aucun n'est retenu et ``pistes`` = les trois plus proches."""
    seuil = float(seuil)
    notes = []
    for p in passages or ():
        p = dict(p)
        p['proximite'] = proximite(question, p.pop('_entier', '') or p.get('extrait') or p.get('excerpt') or p.get('texte') or '')
        notes.append(p)
    if not notes or any(p.get('valide_avocat') or p['proximite'] >= seuil for p in notes):
        return notes, []
    return [], sorted(notes, key=lambda p: -p['proximite'])[:PISTES]


def _valeur_seuil(v):
    try:
        x = round(float(str(v).replace(',', '.')), 2)
    except (TypeError, ValueError):
        raise Stop('seuil_invalide') from None
    if not SEUIL_MIN <= x <= SEUIL_MAX:
        raise Stop('seuil_invalide')
    return x


def reglage(desk):
    """``{'seuil', 'version', 'modifie_par', 'modifie_le'}`` ; absent ou illisible : 0,35, version 0. Lecture seule."""
    try:
        brut = desk.settings(SETTING_SEUIL, None)
    except Exception:   # noqa: BLE001 — base illisible : le défaut décidé s'applique
        brut = None
    brut = brut if isinstance(brut, dict) else {}
    try:
        valeur = _valeur_seuil(brut.get('seuil', SEUIL_DEFAUT))
    except Stop:
        valeur = SEUIL_DEFAUT
    return {'seuil': valeur, 'version': int(brut.get('version') or 0) if str(brut.get('version') or '0').isdigit() else 0,
            'modifie_par': str(brut.get('modifie_par') or ''), 'modifie_le': str(brut.get('modifie_le') or ''), 'cle': str(brut.get('cle') or '')}


def seuil(desk):
    return reglage(desk)['seuil']


def enregistrer_seuil(desk, owner, role, valeur, version, cle):
    """Administrateur seulement ; version attendue (409 si périmée) ; clé d'idempotence (la même clé rejouée rend le réglage sans réécrire) ;
    point de contrôle de pause ; journal d'audit."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', str(cle or '')):
        raise Stop('cle_requise')
    actuel = reglage(desk)
    if actuel['cle'] == cle:
        return actuel
    try:
        attendue = int(version)
    except (TypeError, ValueError):
        raise Stop('version_perimee') from None
    if attendue != actuel['version']:
        raise Stop('version_perimee')
    x = _valeur_seuil(valeur)
    from .pause5629 import checkpoint
    checkpoint(desk)
    from datetime import datetime, timezone
    nouveau = {'seuil': x, 'version': actuel['version'] + 1, 'modifie_par': str(owner or '')[:120],
               'modifie_le': datetime.now(timezone.utc).isoformat(timespec='seconds'), 'cle': cle}
    desk.db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)', (SETTING_SEUIL, json.dumps(nouveau, ensure_ascii=False)))
    desk.db.commit()
    desk.audit('citations56119_seuil', {'seuil': x, 'version': nouveau['version'], 'owner': owner})
    return reglage(desk)


def recherche(desk, matter, question, limite=10, acteur=None, role=None, **options):
    """Recherche dans un dossier avec le seuil réglé : ``{passages, pistes, message, seuil, etat}``. Sous le seuil pour tous les passages :
    aucun passage, ``message`` « Aucun passage du dossier ne répond assez précisément à la question » et les trois plus proches en pistes."""
    from .recherche5695 import chercher
    s = options.pop('min_relative', None)
    s = seuil(desk) if s is None else float(s)
    passages, etat = chercher(desk, matter, question, limite, acteur, role, min_relative=s, **options)
    return {'passages': passages, 'pistes': etat.get('pistes') or [], 'message': etat.get('message') or '', 'seuil': s, 'etat': etat}


# ------------------------------------------------------------------------------------------------ Paramètres › IA › Recherche dans les documents
def section_html(desk, prefix='', role='administrateur'):
    """Bloc « Recherche dans les documents » : seuil de proximité des passages (administrateur). GET sans écriture."""
    from html import escape as e
    r = reglage(desk)
    lecture = ('<p class="ax-muted">Seuil en vigueur : %s (par défaut 0,35). Un passage dont moins de cette part des mots utiles de la question '
               'figure dans le texte n’est pas proposé ; si aucun passage n’atteint le seuil, l’assistant le dit et montre les trois plus proches '
               'comme pistes.</p>') % e(('%.2f' % r['seuil']).replace('.', ','))
    formulaire = ''
    if role == 'administrateur':
        formulaire = ('<form class="m5-form" data-api="%sseuil" data-reload><input type="hidden" name="version" value="%d">'
                      '<input type="hidden" name="cle" value="%s"><label for="c56119-seuil">Seuil de proximité des passages (entre 0,05 et 0,95)</label>'
                      '<input id="c56119-seuil" name="seuil" type="number" min="0.05" max="0.95" step="0.05" value="%s" inputmode="decimal" required>'
                      '<button class="ax-btn" type="submit">Enregistrer</button><p role="status" class="m5-status"></p></form>') % (
            PREFIXE, r['version'], secrets.token_hex(12), e('%.2f' % r['seuil'], quote=True))
    return ('<section class="ax-card c56119" id="citations56119"><h2>Recherche dans les documents</h2>%s%s'
            '<p class="ax-muted">Avant toute restitution, chaque référence citée (article, décision, ECLI, pourvoi, CELEX) est comparée aux sources '
            'récupérées : une référence absente est marquée « À relire » et listée dans « Ce qui n’a pas pu être vérifié ». Un article n’est rattaché '
            'à un texte que si la citation nomme ce texte.</p><p><a href="%s">Voir l’index et le moteur de recherche</a></p></section>') % (
                lecture, formulaire, e(prefix + '/modele-cabinet?vue=alre134', quote=True))


def message(code):
    from .erreurs5634 import explain
    return MESSAGES.get(code) or explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'reglage'
    return method == 'POST' and action == 'seuil' and role == 'administrateur'


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """Routes ``/api440/m56119/citations/<action>`` : ``reglage`` (GET, trois rôles) et ``seuil`` (POST, administrateur, CSRF, version, clé)."""
    from .web567 import actor
    owner, role = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('reglage', 'seuil'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            r = reglage(desk)
            return _json({'seuil': r['seuil'], 'version': r['version'], 'defaut': SEUIL_DEFAUT})
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > 4000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        r = enregistrer_seuil(desk, owner, role, data.get('seuil'), data.get('version'), data.get('cle'))
        return _json({'seuil': r['seuil'], 'version': r['version'], 'message': MESSAGES['reglage_enregistre']})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))

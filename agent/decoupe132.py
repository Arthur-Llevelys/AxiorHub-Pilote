"""5.6.132 (lots RE et IX) : découpage d'une pièce selon son plan, page de chaque passage, variantes de mots, index refait sans coupure.

- ``decouper(texte)`` → passages ``{texte, debut, fin, page, page_fin, partie, ocr}``. Un passage ne chevauche jamais deux grandes parties
  (faits, discussion, dispositif…) ; les courts articles qui se suivent restent ensemble. Sans plan reconnaissable : coupe en fin de phrase.
  ``page`` vaut ``None`` quand la pièce n'a pas de pages (Word, courriel) : aucune page n'est devinée.
- ``racines(texte)`` : formes d'un même mot (singulier, pluriel, féminin, verbe) ramenées à une racine. Un mot qui contient un chiffre n'est
  jamais transformé. La recherche par mots exacts reste première (``index.ranked_chunks``) : les racines et les variantes la complètent.
- ``variantes(question)`` : autres façons de dire la même chose, lues dans ``data/variantes132.json`` (petit dictionnaire juridique).
- ``refaire(index, dossier)`` : un index ancien est refait pièce par pièce, à partir du texte déjà extrait (rien n'est retéléchargé). L'ancien
  découpage d'une pièce sert jusqu'à la seconde où le nouveau, avec ses empreintes de sens, est prêt ; une coupure ne perd rien.

Aucun appel réseau ici, sauf le calcul local des empreintes déjà prévu par ``rag.Embedder``.
"""
from bisect import bisect_right
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import time

from .common import Stop, digest, fold
from .references132 import chiffres

VERSION = 1
TAILLE = 2200
RECOUVREMENT = 250
LIMITE = 4000          # passages au plus par pièce (8 Mo de texte environ) ; au-delà, la couverture partielle est signalée
PAGE = re.compile(r'\[Page (\d{1,5})\]')
OCR = '[Texte OCR local'
_NU = r'(?im)^[ \t]*(?:[IVX]{1,5}[ \t]*[.)–—-]+[ \t]*|[A-Z\d][ \t]*[.)–—-]+[ \t]*)?'
GRANDE = re.compile(_NU + r'''(?:
  (?:rappel\ des\ |expos[ée]\ des\ |les\ )?faits(?:\ et\ (?:de\ la\ )?proc[ée]dure)?|expos[ée]\ du\ litige|(?:rappel\ de\ )?(?:la\ )?proc[ée]dure(?:\ ant[ée]rieure)?
  |pr[ée]tentions(?:\ et\ moyens)?(?:\ des\ parties)?|discussion|(?:les\ )?motifs(?:\ de\ la\ d[ée]cision)?|en\ fait|en\ droit|sur\ ce|par\ ces\ motifs|dispositif
  |pr[ée]ambule|conclusions?\ de\ l[’']expert|annexe(?:\ [\w°]+)?|bordereau(?:\ de(?:s)?\ pi[èe]ces)?(?:\ communiqu[ée]es)?
  |tatbestand|entscheidungsgr[üu]nde|gr[üu]nde|sachverhalt|antr[äa]ge|rechtliche\ w[üu]rdigung|anlage(?:\ \w+)?
  |(?:antecedentes\ de\ )?hechos|fundamentos(?:\ de\ derecho)?|fallo|suplico|anexo(?:\ \w+)?
  |(?:statement\ of\ )?facts|background|grounds|reasons(?:\ for\ (?:the\ )?(?:decision|judgment))?|relief\ sought|order|schedule(?:\ \w+)?
  |tosiseikat|perustelut|tuomiolauselma|vaatimukset|liite(?:\ \w+)?
  )[ \t]*[:.]?[ \t]*$'''.replace('\n  ', '').replace('\\ ', r'[ ]'))
PETITE = re.compile(r'(?im)^[ \t]*(?:(?:article|clause|art\.|section|chapitre|titre|r[ée]solution|question|point|cl[áa]usula|art[íi]culo|§|pyk[äa]l[äa])[ \t]*(?:n°[ \t]*)?'
                    r'(?:\d+|[IVX]+\b|premier|unique)[^\n]{0,120}|\d+(?:\.\d+){1,4}\.?[ \t]+\S[^\n]{0,120}|sur[ ](?:la|le|les|l[’\'])[^\n.;]{4,110})$')
CAPITALES = re.compile(r"(?m)^[ \t]*(?=[^\n]*[A-ZÀ-ÝŒ]{4})[A-ZÀ-ÝŒ0-9][A-ZÀ-ÝŒ0-9 ’'°.,:()/&–—-]{7,110}$")


def _titres(texte):
    """[(position, grande partie ?, intitulé)] triés ; une ligne répétée (en-tête de page) n'est pas un titre."""
    vus = {}
    for rx, grande in ((CAPITALES, True), (PETITE, False), (GRANDE, True)):
        for m in rx.finditer(texte):
            vus[m.start()] = (grande, re.sub(r'\s+', ' ', m.group(0)).strip(' .:–—-'))
    compte = Counter(t for _, t in vus.values())
    return [(p, g, t[:120]) for p, (g, t) in sorted(vus.items()) if t and compte[t] < 3]


def _blocs(texte, taille):
    """[(début, fin, intitulé)] : une grande partie ouvre toujours un bloc ; les petits articles se regroupent jusqu'à ``taille``."""
    titres = _titres(texte)
    if not titres:
        return [(0, len(texte), '')]
    coupes = []
    if titres[0][0] > 0:
        coupes.append((0, ''))
    partie = ''
    for i, (pos, grande, titre) in enumerate(titres):
        suite = titres[i + 1][0] if i + 1 < len(titres) else len(texte)
        if grande:
            partie = titre
            # deux titres qui se suivent sans texte (« DISCUSSION », puis « I. … ») ouvrent un seul bloc
            if coupes and not texte[coupes[-1][0]:pos].strip().replace(coupes[-1][1], '').strip(' .:–—-\n') and coupes[-1][1]:
                coupes[-1] = (coupes[-1][0], (coupes[-1][1] + ' › ' + titre)[:200])
            else:
                coupes.append((pos, titre))
        elif not coupes or suite - coupes[-1][0] > taille:
            coupes.append((pos, (partie + ' › ' + titre if partie else titre)[:200]))
    return [(p, coupes[i + 1][0] if i + 1 < len(coupes) else len(texte), t) for i, (p, t) in enumerate(coupes)]


def decouper(texte, taille=TAILLE, recouvrement=RECOUVREMENT, limite=LIMITE):
    texte = str(texte or '').replace('\x00', '').strip()
    marques = [(m.start(), int(m.group(1))) for m in PAGE.finditer(texte)]
    positions = [p for p, _ in marques]
    lues = {n for i, (p, n) in enumerate(marques) if OCR in texte[p:marques[i + 1][0] if i + 1 < len(marques) else len(texte)]}
    sans_pages = not marques and OCR in texte

    def page(position):
        i = bisect_right(positions, position)
        return marques[i - 1][1] if i else None

    out = []
    for a, b, partie in _blocs(texte, taille):
        debut = a
        while debut < b and len(out) < limite:
            fin = min(b, debut + taille)
            if fin < b:
                mini = debut + taille // 2
                coupe = max(texte.rfind('\n', mini, fin), texte.rfind('. ', mini, fin), texte.rfind('\n[Page ', mini, fin))
                if coupe > debut:
                    fin = coupe + 1
            morceau = texte[debut:fin]
            gauche = debut + len(morceau) - len(morceau.lstrip())
            morceau = re.sub(r'\s*\[Page \d{1,5}\]\s*$', '', morceau).strip()   # une marque de page seule en fin de passage annonce la suite
            if morceau and not PAGE.fullmatch(morceau):
                p, pf = page(gauche), page(gauche + len(morceau) - 1)
                out.append({'texte': morceau, 'debut': gauche, 'fin': gauche + len(morceau), 'page': p, 'page_fin': pf, 'partie': partie,
                            'ocr': sans_pages or any(p is not None and p <= n <= pf for n in lues)})
            if fin >= b:
                break
            debut = max(debut + 1, fin - recouvrement)
            saut = re.compile(r'\s').search(texte, debut, fin)   # le passage suivant commence sur un mot entier
            debut = saut.end() if saut else debut
    return out


def page_dans(texte, position, depart=None):
    """Page d'une position dans un passage : dernière marque qui la précède, sinon la page de début du passage."""
    page_ = depart
    for m in PAGE.finditer(str(texte or '')[:max(0, position)]):
        page_ = int(m.group(1))
    return page_


# ------------------------------------------------------------------------------------------------ formes d'un même mot
_MOT = re.compile(r'[a-z0-9]{2,}')
VIDES = {
    'fr': '''le la les un une des du de au aux et ou en dans sur sous par pour avec sans que qui quoi dont ce cet cette ces son sa ses leur leurs mon ma mes notre
             nos votre vos il elle ils elles on nous vous je tu se est sont etait ete etre a ont avait avoir ne pas plus moins comme si quel quelle quels quelles quand
             comment combien pourquoi lui y tout tous toute toutes entre apres avant lors selon fait dit dire dossier piece pieces quelqu quelque''',
    'en': '''the a an of to in on at by for with from and or not is are was were be been has have had do does did what when who whom which how much many why it its
             this that these those his her their our your we you he she they any all after before under''',
    'de': '''der die das den dem des ein eine einen einem einer eines und oder nicht ist sind war waren wird wurde hat haben in im an am auf aus bei mit nach von vom
             zu zum zur fur gegen was wann wer wen wem wie viel viele welche welcher welches es er sie wir ihr sein seine ihre als dass''',
    'es': '''el la los las un una unos unas de del al y o en con por para sin que quien quienes cual cuales cuando como cuanto cuanta cuantos es son fue era ha han
             se su sus lo le les no mas este esta estos estas entre sobre segun donde''',
    'fi': '''ja tai ei on oli ovat olivat olla se ne han hanen he heidan mika mita milloin kuka kuinka paljon miten missa mista joka jotka kun etta kuin myos ennen
             jalkeen sen taman tama''',
}
VIDES = {k: frozenset(v.split()) for k, v in VIDES.items()}
SUFFIXES = {
    'fr': (('issement', 'i'), ('iation', 'i'), ('ification', 'ifi'), ('ation', ''), ('atrice', ''), ('ateur', ''), ('ement', ''), ('euse', ''), ('erent', ''),
           ('aient', ''), ('eront', ''), ('erait', ''), ('eur', ''), ('ait', ''), ('era', ''), ('ant', ''), ('ee', ''), ('er', ''), ('ez', ''), ('ir', ''), ('re', ''),
           ('if', ''), ('ive', ''), ('it', 'i'), ('ion', ''), ('u', ''), ('e', '')),
    'en': (('ization', ''), ('ation', ''), ('ement', ''), ('ment', ''), ('ness', ''), ('ing', ''), ('ied', 'y'), ('ies', 'y'), ('ed', ''), ('er', ''), ('or', ''),
           ('al', ''), ('ly', ''), ('es', ''), ('s', ''), ('e', '')),
    'de': (('ungen', ''), ('ung', ''), ('igkeit', ''), ('heiten', ''), ('heit', ''), ('lich', ''), ('isch', ''), ('ten', ''), ('te', ''), ('ern', ''), ('en', ''),
           ('er', ''), ('em', ''), ('es', ''), ('et', ''), ('e', ''), ('n', ''), ('s', ''), ('t', '')),
    'es': (('aciones', ''), ('acion', ''), ('amientos', ''), ('amiento', ''), ('imientos', ''), ('imiento', ''), ('adores', ''), ('ador', ''), ('adora', ''),
           ('ados', ''), ('adas', ''), ('ado', ''), ('ada', ''), ('idos', ''), ('idas', ''), ('ido', ''), ('ida', ''), ('aron', ''), ('ieron', ''), ('ar', ''),
           ('er', ''), ('ir', ''), ('es', ''), ('os', ''), ('as', ''), ('o', ''), ('a', ''), ('e', ''), ('s', '')),
    'fi': (('misesta', ''), ('misen', ''), ('minen', ''), ('uksesta', 'u'), ('uksen', 'u'), ('uus', 'u'), ('us', 'u'), ('issa', ''), ('ista', ''), ('ille', ''),
           ('illa', ''), ('ssa', ''), ('sta', ''), ('lla', ''), ('lta', ''), ('lle', ''), ('ksi', ''), ('jen', ''), ('ien', ''), ('iden', ''), ('aan', ''),
           ('een', ''), ('oon', ''), ('nsa', ''), ('in', ''), ('en', ''), ('an', ''), ('on', ''), ('n', ''), ('t', ''), ('a', ''), ('i', ''), ('e', '')),
}
IRREGULIERS = {'fr': {'baux': 'bail', 'bail': 'bail', 'travaux': 'travail', 'travail': 'travail', 'oeil': 'oeil', 'yeux': 'oeil', 'du': 'du', 'dus': 'du', 'due': 'du', 'mis': 'met',
                      'mise': 'met', 'mises': 'met', 'paye': 'pai', 'payes': 'pai', 'payee': 'pai', 'payees': 'pai', 'indemnite': 'indemnis',
                      'indemnites': 'indemnis', 'vente': 'vend', 'ventes': 'vend'}}


@lru_cache(maxsize=65536)
def racine(mot, langue='fr'):
    """Racine d'un mot déjà plié (sans accent ni majuscule). Un nombre, une référence ou un mot très court reste tel quel."""
    if any(c.isdigit() for c in mot):
        return mot
    irr = IRREGULIERS.get(langue, {}).get(mot)
    if irr:
        return irr
    if len(mot) < 4:
        return mot
    m = mot
    if langue == 'fr':
        m = m[:-3] + 'al' if m.endswith('aux') and len(m) > 5 else m.rstrip('sx') if len(m.rstrip('sx')) >= 3 else m
    elif langue == 'en' and m.endswith('s') and not m.endswith(('ss', 'ies')) and len(m) > 4:
        m = m[:-1]
    for suffixe, remplace in SUFFIXES.get(langue, SUFFIXES['fr']):
        if m.endswith(suffixe) and len(m) - len(suffixe) >= (3 if len(suffixe) > 2 else 4) - (1 if langue == 'fr' and suffixe in ('er', 'ee') else 0):
            m = m[:-len(suffixe)] + remplace
            break
    if len(m) > 3 and m[-1] == m[-2] and m[-1] not in 'aeiou':
        m = m[:-1]
    return m[:-1] + 'i' if m.endswith('y') and len(m) > 2 else m


def langue_de(texte):
    """Langue la plus probable d'après les petits mots ; le français à défaut."""
    mots = Counter(_MOT.findall(fold(str(texte or '')[:20000])))
    notes = {k: sum(mots[v] for v in vides) for k, vides in VIDES.items()}
    meilleure = max(notes, key=lambda k: (notes[k], k == 'fr'))
    return meilleure if notes[meilleure] > notes['fr'] else 'fr'


def racines(texte, langue=None):
    """Racines utiles d'un texte, dans l'ordre, avec répétitions (la fréquence compte dans le classement)."""
    langue = langue or langue_de(texte)
    vides = VIDES[langue]
    return [racine(m, langue) for m in _MOT.findall(fold(texte or '')) if m not in vides]


@lru_cache(maxsize=1)
def _dictionnaire():
    try:
        brut = json.loads((Path(__file__).with_name('data') / 'variantes132.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    out = {}
    for langue, groupes in brut.get('groupes', {}).items():
        if langue in VIDES:
            out[langue] = [[tuple(dict.fromkeys(racines(x, langue))) for x in g] for g in groupes]
    return out


def variantes(question, langue=None):
    """Autres façons de le dire : liste de tuples de racines (tous les mots d'un tuple sont attendus dans le passage)."""
    langue = langue or langue_de(question)
    siennes = set(racines(question, langue))
    out = {}
    for groupe in _dictionnaire().get(langue, ()):
        if any(expr and set(expr) <= siennes for expr in groupe):
            for expr in groupe:
                if expr and not set(expr) <= siennes:
                    out[expr] = True
    return list(out)[:40]


# ------------------------------------------------------------------------------------------------ table des racines et index refait
SCHEMA = '''
CREATE VIRTUAL TABLE IF NOT EXISTS racines132 USING fts5(cle,racines,chunk_no UNINDEXED,tokenize="unicode61");
CREATE TABLE IF NOT EXISTS decoupe132(matter TEXT NOT NULL,source_id TEXT NOT NULL,version INTEGER NOT NULL,passages INTEGER NOT NULL,cle TEXT NOT NULL,
  PRIMARY KEY(matter,source_id));
CREATE INDEX IF NOT EXISTS decoupe132_cle ON decoupe132(cle);
'''


def _cle(mid):
    return 'm' + digest('dossier132|' + str(mid))[:20]


def _cle_source(mid, source_id):
    return 's' + digest(str(mid) + '|' + str(source_id))[:24]


def retirer(db, mid, source_id):
    db.execute('DELETE FROM racines132 WHERE rowid IN (SELECT rowid FROM racines132 WHERE racines132 MATCH ?)', ('cle:"%s"' % _cle_source(mid, source_id),))
    db.execute('DELETE FROM decoupe132 WHERE matter=? AND source_id=?', (mid, source_id))


def inscrire(db, mid, source_id, path, passages):
    """Racines de chaque passage, avec l'intitulé de sa partie et le nom de la pièce ; ``passages`` : [(numéro, texte, partie)]."""
    langue = langue_de(' '.join(t for _, t, _ in passages[:6]))
    nom = str(path or '').rsplit('/', 1)[-1].rsplit('.', 1)[0]
    cle = _cle(mid) + ' ' + _cle_source(mid, source_id)
    for n, texte, partie in passages:
        corrige = chiffres(texte)
        if corrige != texte:   # nombres mal lus sur un scan : la forme corrigée s'ajoute, le texte montré ne change pas
            texte += ' ' + ' '.join(sorted(set(re.findall(r'[\w/-]*\d[\w/-]*', corrige)) - set(re.findall(r'[\w/-]*\d[\w/-]*', texte))))
        db.execute('INSERT INTO racines132(cle,racines,chunk_no) VALUES(?,?,?)',
                   (cle, ' '.join(racines(texte, langue) + racines((partie or '') + ' ' + nom, langue)), n))
    db.execute('INSERT OR REPLACE INTO decoupe132 VALUES(?,?,?,?,?)', (mid, source_id, VERSION, len(passages), _cle_source(mid, source_id)))


def chercher(db, mid, question, maximum=60):
    """[(dossier, source, numéro)] trouvés par les racines et les variantes, du plus proche au moins proche ; ``mid`` vide : tout le cabinet."""
    langue = langue_de(question)
    siennes = list(dict.fromkeys(racines(question, langue)))[:30]
    if not siennes:
        return []
    q = lambda m: '"%s"' % m   # noqa: E731 — racines : lettres et chiffres seulement
    morceaux = [q(m) for m in siennes] + ['(' + ' AND '.join(q(m) for m in v) + ')' for v in variantes(question, langue)]
    out = []
    for cle, n in db.execute('SELECT cle,chunk_no FROM racines132 WHERE racines132 MATCH ? ORDER BY bm25(racines132,0.0,1.0) LIMIT ?',
                             (('cle:"%s" AND ' % _cle(mid) if mid else '') + 'racines:(%s)' % ' OR '.join(morceaux), int(maximum))).fetchall():
        s = db.execute('SELECT matter,source_id FROM decoupe132 WHERE cle=?', (cle.split(' ')[-1],)).fetchone()
        if s:
            out.append((s[0], s[1], int(n)))
    return out


def meta_passage(p):
    m = {'debut': p['debut']}
    if p.get('partie'):
        m['partie'] = p['partie']
    if p.get('page') is not None:
        m.update(page=p['page'], page_fin=p['page_fin'])
    if p.get('ocr'):
        m['ocr'] = True
    return m


def repere(meta):
    """« p. 7 », « p. 7 à 8 », suivi de la partie et de « lu par reconnaissance de caractères » ; '' si rien n'est connu."""
    if isinstance(meta, str):
        try:
            meta = json.loads(meta) if meta else {}
        except ValueError:
            meta = {}
    p, pf = meta.get('page'), meta.get('page_fin')
    out = [('p. %d' % p if pf in (None, p) else 'p. %d à %d' % (p, pf))] if isinstance(p, int) else []
    if meta.get('partie'):
        out.append(str(meta['partie'])[:120])
    if meta.get('ocr'):
        out.append('lu par reconnaissance de caractères')
    return ', '.join(out)


def avancement(db, mid=None):
    """(pièces au découpage actuel, pièces de l'index) du dossier, ou de tout le cabinet."""
    ou, args = (' AND c.matter=?', (mid,)) if mid else ('', ())
    total = db.execute('SELECT COUNT(*) FROM (SELECT DISTINCT matter,source_id FROM knowledge_chunks c WHERE 1=1%s)' % ou, args).fetchone()[0]
    faits = db.execute('''SELECT COUNT(*) FROM (SELECT DISTINCT c.matter,c.source_id FROM knowledge_chunks c JOIN decoupe132 d
      ON d.matter=c.matter AND d.source_id=c.source_id AND d.version=? WHERE 1=1%s)''' % ou, (VERSION, *args)).fetchone()[0]
    return faits, total


def refaire(index, matter, budget=20, secondes=20.0):
    """Refait au plus ``budget`` pièces du dossier. Une pièce est remplacée en une seule écriture ; en cas d'échec, l'ancienne version reste."""
    mid = matter['id'] if isinstance(matter, dict) else matter
    db, fin, faits = index.db, time.monotonic() + secondes, 0
    lignes = db.execute('''SELECT c.source_id,c.path,c.etag,c.modified,c.kind,MIN(c.indexed_at) FROM knowledge_chunks c WHERE c.matter=? AND NOT EXISTS
      (SELECT 1 FROM decoupe132 d WHERE d.matter=c.matter AND d.source_id=c.source_id AND d.version=?) GROUP BY c.source_id LIMIT ?''',
                        (mid, VERSION, int(budget))).fetchall()
    erreur = ''
    for sid, path, etag, modified, kind, stamp in lignes:
        if time.monotonic() > fin:
            break
        anciens = db.execute('SELECT chunk_no,text,meta FROM knowledge_chunks WHERE matter=? AND source_id=? ORDER BY chunk_no', (mid, sid)).fetchall()
        doc = db.execute("SELECT text FROM docs WHERE matter=? AND path=? AND etag=? AND error=''", (mid, path, etag)).fetchone() if kind == 'document' else None
        neufs = decouper(doc[0]) if doc and doc[0] else []
        try:
            if not neufs:   # courriel, pièce jointe : texte d'origine absent de l'index ; passages gardés, page et racines ajoutées
                _completer(db, mid, sid, path, anciens)
                faits += 1
                continue
            vecteurs = None
            modele = index.modele_embeddings() if index._semantique() else ''
            if modele and db.execute('SELECT 1 FROM knowledge_embeddings WHERE matter=? AND source_id=? AND model=? LIMIT 1', (mid, sid, modele)).fetchone():
                from .index import _labelled
                vecteurs = []
                for i in range(0, len(neufs), 24):
                    vecteurs += index.embedder().embed([_labelled(p['texte'], path, kind) for p in neufs[i:i + 24]])
            try:
                commun = json.loads(anciens[0][2]) if anciens and anciens[0][2] else {}
            except ValueError:
                commun = {}
            commun = {k: v for k, v in commun.items() if k not in ('coverage', 'indexed_chunks', 'debut', 'partie', 'page', 'page_fin', 'ocr')}
            index.remove_knowledge(mid, sid)
            index.ecrire132(mid, sid, path, etag, modified, kind, neufs, commun, stamp)
            if vecteurs:
                for i, v in enumerate(vecteurs):
                    db.execute('INSERT OR REPLACE INTO knowledge_embeddings VALUES (?,?,?,?,?)', (mid, sid, i, modele, json.dumps(v, separators=(',', ':'))))
            db.commit()
            faits += 1
        except Stop as ex:   # calcul local arrêté ou occupé : cette pièce garde son ancien index, reprise au prochain passage
            db.rollback()
            erreur = str(ex)
            break
    return {'refaites': faits, 'restantes': (lambda a: a[1] - a[0])(avancement(db, mid)), 'erreur': erreur}


def _completer(db, mid, sid, path, anciens):
    page_, ocr, passages = None, False, []
    for n, texte, brut in anciens:
        try:
            meta = json.loads(brut) if brut else {}
        except ValueError:
            meta = {}
        premiere = PAGE.match(str(texte or '').lstrip())
        depart = int(premiere.group(1)) if premiere else page_
        page_ = page_dans(texte, len(texte or ''), depart)
        ocr = OCR in (texte or '')
        if depart is not None:
            meta.update(page=depart, page_fin=page_)
        if ocr:
            meta['ocr'] = True
        db.execute('UPDATE knowledge_chunks SET meta=? WHERE matter=? AND source_id=? AND chunk_no=?', (json.dumps(meta, ensure_ascii=False), mid, sid, n))
        passages.append((n, texte or '', meta.get('partie', '')))
    retirer(db, mid, sid)
    inscrire(db, mid, sid, path, passages)
    db.commit()

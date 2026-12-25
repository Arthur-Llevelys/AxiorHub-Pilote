"""5.6.133 (lot RAG) : retrouver le bon passage à l'intérieur d'une longue pièce.

La recherche habituelle (``index.ranked_chunks``) trouve presque toujours la bonne pièce ; dans une expertise de cent pages, le bon passage se
perdait ensuite : quatre morceaux au plus par pièce, puis un extrait recoupé. Ici, les longues pièces retenues sont relues par petites fenêtres
comparées à la question PAR LE SENS, avec l'intitulé de leur partie.

- Une fenêtre est un extrait exact d'un passage déjà indexé (``knowledge_chunks``) : même pièce, même version, même numéro de passage, même page.
  Droits, pièces écartées et relecture des citations s'appliquent donc sans changement.
- Seules les longues pièces en ont : l'ordre des pièces courtes et le classement des pièces ne changent pas.
- Les empreintes se calculent en tâche de fond (``completer``), après celles des passages. Tant qu'elles manquent, ou sans recherche par le sens,
  la recherche habituelle est rendue telle quelle.
- Aucun texte n'est recopié dans la table : positions et empreintes seulement. Aucune question n'est enregistrée.
"""
from array import array
import json
import re
import sqlite3
import time

from .common import Stop
from .rag import norme, produit, question_pour

LONGUE = 12            # une pièce est longue au-delà de ce nombre de passages (25 pages environ)
TAILLE = 700           # caractères d'une fenêtre…
PAS = 450              # … et avance d'une fenêtre à la suivante
PIECES = 30            # longues pièces relues au plus : celles que la recherche habituelle a trouvées d'abord
LOT = 24               # fenêtres envoyées ensemble au calcul des empreintes
MONTRE = 1100          # caractères d'un passage rendu : la fenêtre et les phrases qui l'entourent
TETE = 20              # 5.6.134 : premières fenêtres, dans l'ordre du sens seul…
PLACES = 60            # … et fenêtres rendues en tout
MELEES = 10            # premières places où chaque pièce courte garde la sienne ; ensuite, une pièce courte…
SUITE = 3              # … après trois fenêtres
VERSION = 1
SCHEMA = '''
CREATE TABLE IF NOT EXISTS fenetres133(matter TEXT NOT NULL,source_id TEXT NOT NULL,model TEXT NOT NULL,version INTEGER NOT NULL,chunk_no INTEGER NOT NULL,
  debut INTEGER NOT NULL,fin INTEGER NOT NULL,vecteur BLOB NOT NULL,PRIMARY KEY(matter,source_id,model,chunk_no,debut));
'''
_PHRASE = re.compile(r'(?<=[.!?;:])\s+|\n')

def fenetres(texte):
    """[(début, fin)] : fenêtres qui se recouvrent et commencent, si possible, au début d'une phrase."""
    texte, out, d = str(texte or ''), [], 0
    while True:
        a = d
        if a:
            c = max(texte.rfind('. ', a - 150, a), texte.rfind('\n', a - 150, a))
            a = c + 1 if c > 0 else a
        fin = min(len(texte), d + TAILLE)
        if texte[a:fin].strip():
            out.append((a, fin))
        if fin >= len(texte):
            return out
        d += PAS


def _partie(meta):
    try:
        return str((json.loads(meta) if meta else {}).get('partie') or '')
    except (ValueError, AttributeError):
        return ''


def etiquette(texte, partie, chemin):
    """Ce qui est comparé à la question : nom de la pièce, intitulé de la partie, texte de la fenêtre."""
    from .index import _labelled
    return _labelled((partie + '\n' + texte) if partie else texte, chemin, 'document')


def lire(brut):
    v = array('f')
    v.frombytes(brut)
    return v


def retirer(db, mid, source_id):
    db.execute('DELETE FROM fenetres133 WHERE matter=? AND source_id=?', (mid, source_id))


def _longues(db, mid, sources=None):
    ou, args = '', [mid]
    if sources is not None:
        sources = list(sources)
        if not sources:
            return {}
        ou = ' AND source_id IN (%s)' % ','.join('?' * len(sources))
        args += sources
    return dict(db.execute('SELECT source_id,COUNT(*) n FROM knowledge_chunks WHERE matter=?%s GROUP BY source_id HAVING n>?' % ou, (*args, LONGUE)).fetchall())


def _faites(db, mid, modele):
    """Pièces dont toutes les fenêtres sont prêtes pour ce modèle (le dernier passage est écrit avec les autres, en une fois)."""
    return {r[0] for r in db.execute('SELECT DISTINCT source_id FROM fenetres133 WHERE matter=? AND model=? AND version=?', (mid, modele, VERSION))}


def avancement(index, mid):
    """(longues pièces prêtes, longues pièces du dossier) ; (0, 0) sans recherche par le sens."""
    if not index._semantique():
        return 0, 0
    longues = set(_longues(index.db, mid))
    return len(longues & _faites(index.db, mid, index.modele_embeddings())), len(longues)


def completer(index, matter, secondes=20.0, arret=None):
    """Calcule les fenêtres des longues pièces qui n'en ont pas, pièce par pièce ; une pièce est écrite en une seule fois. Une coupure ne laisse
    donc jamais une pièce à moitié faite ; le calcul reprend à la pièce suivante au prochain passage."""
    mid = matter['id'] if isinstance(matter, dict) else matter
    if not index._semantique():
        return {'faites': 0, 'restantes': 0, 'erreur': ''}
    db, modele, fin, faites, erreur = index.db, index.modele_embeddings(), time.monotonic() + secondes, 0, ''
    prets = _faites(db, mid, modele)
    reste = [s for s in _longues(db, mid) if s not in prets]
    for sid in reste:
        if (faites and time.monotonic() > fin) or (arret and arret()):
            break
        lignes = db.execute('SELECT chunk_no,text,path,meta,etag FROM knowledge_chunks WHERE matter=? AND source_id=? ORDER BY chunk_no', (mid, sid)).fetchall()
        plan = [(n, a, b, etiquette(t[a:b], _partie(meta), chemin)) for n, t, chemin, meta, _ in lignes for a, b in fenetres(t)]
        try:
            vecteurs = []
            for i in range(0, len(plan), LOT):
                vecteurs += index.embedder().embed([x[3] for x in plan[i:i + LOT]])
        except Stop as ex:   # moteur occupé ou absent : rien d'écrit pour cette pièce
            erreur = str(ex)
            break
        actuel = db.execute('SELECT COUNT(*),MIN(etag) FROM knowledge_chunks WHERE matter=? AND source_id=?', (mid, sid)).fetchone()
        if not lignes or actuel != (len(lignes), min(r[4] for r in lignes)):
            continue   # pièce remplacée pendant le calcul : elle sera reprise
        db.execute('DELETE FROM fenetres133 WHERE matter=? AND source_id=? AND model=?', (mid, sid, modele))
        db.executemany('INSERT INTO fenetres133 VALUES (?,?,?,?,?,?,?,?)',
                       [(mid, sid, modele, VERSION, n, a, b, norme(v).tobytes()) for (n, a, b, _), v in zip(plan, vecteurs)])
        db.commit()
        faites += 1
    return {'faites': faites, 'restantes': len(reste) - faites, 'erreur': erreur}


def sens(index, matter, secondes=20.0, arret=None):
    """Travail de fond d'un dossier : empreintes des passages d'abord, puis, quand il n'en manque plus, celles des longues pièces. Le travail suivant
    reprend le reste ; avant la 5.6.133, vingt-quatre passages seulement par travail : une expertise de cent pages attendait des heures."""
    fin, passages = time.monotonic() + secondes, index.ensure_embeddings(matter)
    faits = passages.get('created', 0)
    while passages.get('pending') and not passages.get('error') and passages.get('created') and time.monotonic() < fin and not (arret and arret()):
        passages = index.ensure_embeddings(matter)
        faits += passages.get('created', 0)
    passages = {**passages, 'created': faits}
    if passages.get('pending') or passages.get('error'):
        return {'embeddings': passages}
    return {'embeddings': passages, 'fenetres': completer(index, matter, max(1.0, fin - time.monotonic()), arret)}


def _vecteurs(index, textes):
    """Empreintes de la question et de ses reformulations, normées ; [] si le moteur ne répond pas dans le délai court habituel."""
    try:
        e = index.embedder()
        if e is None:
            return []
        avant, e.http.timeout = e.http.timeout, e.query_timeout
        try:
            return [norme(v) for v in e.embed([question_pour(e.model, t[:4000]) for t in textes])]
        finally:
            e.http.timeout = avant
    except Stop:
        return []


def _sans_recouvrement(cles, nombre):
    """Fenêtres dans l'ordre reçu, sans celles qui recouvrent une fenêtre déjà gardée du même passage."""
    out, vues = [], {}
    for cle in cles:
        sid, n, a, b = cle
        if any(a < y and x < b for x, y in vues.get((sid, n), ())):
            continue
        vues.setdefault((sid, n), []).append((a, b))
        out.append(cle)
        if len(out) >= nombre:
            break
    return out


def _tour_a_tour(listes, nombre):
    """Le premier de chaque liste, puis le deuxième de chaque… sans doublon."""
    out = dict.fromkeys(liste[k] for k in range(max(map(len, listes), default=0)) for liste in listes if k < len(liste))
    return _sans_recouvrement(out, nombre)


def classer(index, mid, sources, vecteurs, passages=(), traduites=()):
    """[(note, pièce, passage, début, fin)] : fenêtres des longues pièces, sans recouvrement.

    Les ``TETE`` premières sont les plus proches de la question, comme en 5.6.133. Les suivantes viennent tour à tour de quatre classements :
    le dossier entier, la question sans ses reformulations, la meilleure de chaque pièce, et ``passages`` trouvés par les mots de même racine.
    Un scan, un tableau ou une pièce étrangère est moins proche en bloc : son bon passage, premier dans sa pièce, se perdait au centième rang
    du dossier. Mesuré le 25 décembre 2026 (docs/MESURE-RECHERCHE-5.6.134.md).
    ``traduites`` : [(empreinte de la question traduite, pièces écrites dans cette langue)], un classement de plus par langue."""
    modele, notes, etrangeres = index.modele_embeddings(), {}, [{} for _ in traduites]
    if not sources or not vecteurs:
        return []
    for sid, n, a, b, brut in index.db.execute('SELECT source_id,chunk_no,debut,fin,vecteur FROM fenetres133 WHERE matter=? AND model=? AND version=? AND source_id IN (%s)'
                                               % ','.join('?' * len(sources)), (mid, modele, VERSION, *sources)):
        v = lire(brut)
        if len(v) == len(vecteurs[0]):
            notes[(sid, n, a, b)] = [produit(v, q) for q in vecteurs]
            for note, (q, pieces) in zip(etrangeres, traduites):
                if sid in pieces and len(q) == len(v):
                    note[(sid, n, a, b)] = produit(v, q)
    points = {cle: (2 * n[0] + sum(n[1:])) / (len(n) + 1) for cle, n in notes.items()}   # la question compte double : une reformulation malheureuse ne l'emporte pas seule
    dossier = sorted(points, key=lambda k: (-points[k], k))
    seule = sorted(notes, key=lambda k: (-notes[k][0], k))
    pieces, meilleure = {}, {}
    for cle in _sans_recouvrement(dossier, len(dossier)):
        pieces.setdefault(cle[0], []).append(cle)
    for cle in dossier:
        meilleure.setdefault(cle[:2], cle)
    par_piece = [cle for rang in range(PLACES) for cle in sorted((p[rang] for p in pieces.values() if len(p) > rang), key=lambda k: (-points[k], k))]
    mots = [meilleure[p] for p in passages if p in meilleure]
    tete = _sans_recouvrement(dossier, TETE)
    suite = _tour_a_tour([_sans_recouvrement(x, PLACES) for x in (dossier, seule, par_piece, mots, *(sorted(e, key=lambda k, e=e: (-e[k], k)) for e in etrangeres))], PLACES)
    return [(points[cle], *cle) for cle in _sans_recouvrement(dict.fromkeys([*tete, *suite]), PLACES)]


def montrer(texte, a, b, maximum=MONTRE):
    """La fenêtre complétée par les phrases entières qui l'entourent, dans le même passage : (début, fin) dans ``texte``."""
    marge = max(0, maximum - (b - a)) // 2
    bas, haut = max(0, a - marge), min(len(texte), b + marge)
    coupes = [0] + [m.end() for m in _PHRASE.finditer(texte)] + [len(texte)]
    debut = min((c for c in coupes if bas <= c <= a), default=a)
    fin = max((c for c in coupes if b <= c <= haut), default=None)
    if fin is None:
        fin = texte.rfind(' ', b, haut) if haut < len(texte) else haut
        fin = fin if fin > b else b
    return debut, fin


def _ligne(ligne, a, b):
    """La ligne de l'index réduite à la fenêtre ; page, partie et mention « lu par reconnaissance » suivent, le numéro de passage ne change pas."""
    from .decoupe132 import page_dans
    texte = str(ligne[7] or '')
    debut, fin = montrer(texte, a, b)
    try:
        meta = json.loads(ligne[8]) if ligne[8] else {}
    except ValueError:
        meta = {}
    page = page_dans(texte, debut + 1, meta.get('page'))
    if page is not None:
        meta.update(page=page, page_fin=page_dans(texte, fin, meta.get('page')))
    meta['fenetre133'] = [debut, fin]
    return (*ligne[:7], texte[debut:fin].strip(), json.dumps(meta, ensure_ascii=False), *ligne[9:])


def langues(index, mid, sources=None):
    """{pièce longue: langue}, d'après un passage pris au quart de la pièce (l'en-tête peut être bilingue)."""
    from .decoupe132 import langue_de
    out = {}
    for sid, n in _longues(index.db, mid, sources).items():
        r = index.db.execute('SELECT text FROM knowledge_chunks WHERE matter=? AND source_id=? ORDER BY chunk_no LIMIT 1 OFFSET ?', (mid, sid, n // 4)).fetchone()
        out[sid] = langue_de(r[0]) if r else 'fr'
    return out


def approfondir(index, mid, gardes, question, autres=(), traduites=None):
    """``gardes`` : [(ligne, note, provenance)] de la recherche habituelle, droits et pièces écartées déjà appliqués. Les passages des longues
    pièces sont remplacés par leurs meilleures fenêtres ; les pièces courtes ne bougent pas. Sans fenêtre prête : ``gardes`` inchangé."""
    from .lecture132 import identifiant
    if not gardes or not hasattr(index, 'db') or not index._semantique() or identifiant(question):
        return gardes
    ordre = list(dict.fromkeys(r[0][1] for r in gardes))
    prets = _faites(index.db, mid, index.modele_embeddings()) & set(_longues(index.db, mid, ordre))
    prets = {s for s in [s for s in ordre if s in prets][:PIECES]}
    if not prets:
        return gardes
    from .decoupe132 import chercher as par_racines
    try:
        mots = [cle[1:] for cle in par_racines(index.db, mid, question, 400)]
    except sqlite3.OperationalError:   # index d'avant la 5.6.132 : pas encore de racines
        mots = []
    traduites = traduites or {}
    vecteurs = _vecteurs(index, [question, *autres, *traduites.values()])
    base, suite = vecteurs[:1 + len(autres)], vecteurs[1 + len(autres):]
    parlees = langues(index, mid, sorted(prets)) if suite else {}
    trouvees = classer(index, mid, sorted(prets), base, mots, [(v, {s for s, x in parlees.items() if x == langue}) for langue, v in zip(traduites, suite)])
    if not trouvees:
        return gardes
    lignes = {}
    for sid in prets:
        for ligne in index.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? AND source_id=?', (mid, sid)):
            lignes[(sid, ligne[6])] = ligne
    fenetres_ = [_ligne(lignes[(sid, n)], a, b) for _, sid, n, a, b in trouvees if (sid, n) in lignes]
    return _meler(gardes, fenetres_, prets)


def _meler(gardes, fenetres_, prets):
    """Les pièces courtes gardent leur place. Les places des longues pièces vont aux meilleures fenêtres, toutes longues pièces confondues : réserver
    chaque place à sa pièce faisait passer un mauvais passage devant le bon. Mesuré le 24 décembre 2026 (docs/MESURE-RECHERCHE-5.6.133.md).
    5.6.134 : au-delà des ``MELEES`` premières places, les pièces courtes, souvent plus nombreuses, repoussaient les fenêtres trop loin pour être
    relues ; elles alternent désormais, sans qu'aucune ne soit retirée."""
    reste, sortie, n = [(f, 'fenetre') for f in fenetres_], [], 0
    while n < len(gardes) and len(sortie) < MELEES:
        ligne, _, provenance = gardes[n]
        n += 1
        if ligne[1] not in prets:
            sortie.append((ligne, provenance))
        elif reste:
            sortie.append(reste.pop(0))
    courtes = [(ligne, provenance) for ligne, _, provenance in gardes[n:] if ligne[1] not in prets]
    while reste or courtes:
        sortie += reste[:SUITE] + courtes[:1]
        reste, courtes = reste[SUITE:], courtes[1:]
    notes = sorted((n for _, n, _ in gardes), reverse=True)
    return [(ligne, notes[min(i, len(notes) - 1)], provenance) for i, (ligne, provenance) in enumerate(sortie)]

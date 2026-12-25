"""5.6.133 (lots IDX-03 et IDX-04) : pages difficiles, relecture d'une page et correction de la transcription.

L'écran montre l'original à côté du texte lu. « Relire la page » propose une lecture, l'avocat l'enregistre ou non. Une correction porte sur une page d'une
version précise : l'ancienne lecture est gardée avec l'auteur et la date, et la correction est reposée si la même version est relue. Tout se fait sur le
poste, sans IA. Le document d'origine n'est jamais modifié."""
from datetime import datetime, timezone
import hashlib
from html import escape
from pathlib import Path, PurePosixPath
import re
import sqlite3
import tempfile
from urllib.parse import urlencode
import uuid

from . import documents as D, pieces131 as P
from .common import Stop, digest
from .index import DocumentIndex

SCHEMA = """CREATE TABLE IF NOT EXISTS transcriptions133(id TEXT PRIMARY KEY, matter TEXT NOT NULL, path TEXT NOT NULL, etag TEXT NOT NULL, page INTEGER NOT NULL,
  avant TEXT NOT NULL, apres TEXT NOT NULL, par TEXT NOT NULL, le TEXT NOT NULL, annulee_par TEXT NOT NULL DEFAULT '', annulee_le TEXT NOT NULL DEFAULT '')"""
MARQUE = re.compile(r'\[Page (\d+)\]\n?')
RECONNU = re.compile(r'^\s*\[Texte OCR local[^\]\n]*\]\n?')
MAX = 30_000            # caractères d'une page corrigée
IMAGE = 6_000_000       # octets d'une image affichée
IMAGES = {'.png': 'png', '.jpg': 'jpeg', '.jpeg': 'jpeg'}
NATURES = {'non_lue': 'Page non lue', 'courte': 'Presque aucun texte', 'reconnue': 'Lue par reconnaissance', 'blanche': 'Page blanche', 'texte': 'Texte du document', 'corrigee': 'Corrigée'}
CAS = {'protege': ('Pièce protégée ou trop longue', 'Ouvrez l’original, enregistrez une copie sans mot de passe, puis demandez une nouvelle lecture.'),
       'illisible': ('Scan illisible', 'Aucune page n’a pu être lue. Numérisez de nouveau l’original si possible.'),
       'panne': ('Lecture en panne', 'La pièce n’est pas en cause : un outil manque ou le temps de lecture a été dépassé.'),
       'autre': ('Pièce non lue', 'Ouvrez l’original.')}


# ------------------------------------------------------------------------------------------------ texte d'une page
def pages(texte):
    """[(numéro, début, fin)] ; une pièce sans marque de page compte pour une seule page, numérotée 0."""
    m = list(MARQUE.finditer(texte or ''))
    return [(int(x[1]), x.end(), m[i + 1].start() if i + 1 < len(m) else len(texte)) for i, x in enumerate(m)] or [(0, 0, len(texte or ''))]


def lire(texte, page):
    return next((texte[a:b] for n, a, b in pages(texte) if n == page), None)


def nature(contenu):
    t = contenu.strip()
    if t == D.PAGE_BLANCHE:
        return 'blanche'
    if t == D.PAGE_ILLISIBLE or not t:
        return 'non_lue'
    if RECONNU.match(contenu):
        return 'reconnue'
    return 'courte' if len(t) < 30 else 'texte'


def poser(texte, page, nouveau):
    for n, a, b in pages(texte):
        if n == page:
            return texte[:a] + nouveau.strip() + ('\n' if b < len(texte) else '') + texte[b:]
    return texte


def cas(erreur):
    code = str(erreur or '').split(':')[0]
    if code == 'pdf_trop_long_ou_protege':
        return 'protege'
    if code in ('page_pdf_sans_texte_exploitable', 'document_sans_texte_exploitable', 'aucun_texte_lisible', 'ocr_sans_texte_reconnu', 'ocr_qualite_insuffisante'):
        return 'illisible'
    if 'installer' in code or code in ('extracteur_absent_ou_delai_depasse', 'temps_extraction_depasse', 'extraction_locale_echouee', 'pdf_scan_ocr_necessaire', 'ocr_desactive'):
        return 'panne'
    return 'autre'


# ------------------------------------------------------------------------------------------------ corrections gardées
def _present(db):
    return db.execute("SELECT 1 FROM sqlite_master WHERE name='transcriptions133'").fetchone() is not None


def appliquer(state_dir, mid, path, etag, texte):
    """Même version relue : les corrections de l'avocat sont reposées. Une autre version n'en reçoit aucune. Jamais d'exception."""
    base = Path(state_dir or '.') / 'desk.sqlite3'
    if not texte or not etag or not base.is_file():
        return texte
    try:
        db = sqlite3.connect(base.resolve().as_uri() + '?mode=ro', uri=True, timeout=5)
        try:
            if not _present(db):
                return texte
            for page, apres in db.execute("SELECT page,apres FROM transcriptions133 WHERE matter=? AND path=? AND etag=? AND annulee_le='' ORDER BY rowid", (str(mid), path, etag)):
                texte = poser(texte, page, apres)
        finally:
            db.close()
    except sqlite3.Error:
        pass
    return texte


def corrections(desk, mid, path, etag, page=None):
    if not _present(desk.db):
        return []
    lignes = desk.db.execute('SELECT id,page,avant,apres,par,le,annulee_par,annulee_le FROM transcriptions133 WHERE matter=? AND path=? AND etag=? ORDER BY rowid DESC', (mid, path, etag)).fetchall()
    cles = ('id', 'page', 'avant', 'apres', 'par', 'le', 'annulee_par', 'annulee_le')
    return [x for x in (dict(zip(cles, tuple(r))) for r in lignes) if page is None or x['page'] == page]


def _index(desk):
    return DocumentIndex(desk.c['state_dir'], rag=desk.c.get('rag'))


def _permis(desk, owner, mid, path=None):
    from .recherche5695 import pieces_ecartees
    if mid not in P.autorises(desk, owner):
        raise Stop('refus')
    exclus = pieces_ecartees(desk, mid)
    if path is not None and path in exclus:
        raise Stop('refus')
    return exclus


def _doc(idx, mid, path):
    r = idx.db.execute('SELECT text,etag,modified,error FROM docs WHERE matter=? AND path=?', (mid, path)).fetchone()
    if not r:
        raise Stop('introuvable')
    return {'texte': str(r[0] or ''), 'etag': str(r[1] or ''), 'modified': str(r[2] or ''), 'erreur': str(r[3] or '')}


def _reecrire(idx, mid, path, doc, texte):
    """Texte de l'index remplacé sans relire le fichier ; les empreintes des passages inchangés sont gardées."""
    sid = digest(mid + '|document|' + path)
    vecteurs = {} if idx.rag.get('qdrant_url') else {
        (t, m): v for t, m, v in idx.db.execute('SELECT c.text,e.model,e.vector FROM knowledge_chunks c JOIN knowledge_embeddings e ON e.matter=c.matter AND e.source_id=c.source_id '
                                               'AND e.chunk_no=c.chunk_no WHERE c.matter=? AND c.source_id=?', (mid, sid))}
    idx.remove_knowledge(mid, sid)
    idx.db.execute('UPDATE docs SET text=? WHERE matter=? AND path=?', (texte, mid, path))
    idx.db.execute('DELETE FROM search WHERE matter=? AND path=?', (mid, path))
    idx.db.execute('INSERT INTO search VALUES (?,?,?)', (mid, path, texte))
    idx.put_source(mid, path, texte, doc['etag'], doc['modified'], 'document', {'confidentiality': 'matter', 'author': 'unknown', 'source': 'nextcloud'})
    neufs = idx.db.execute('SELECT chunk_no,text FROM knowledge_chunks WHERE matter=? AND source_id=?', (mid, sid)).fetchall()
    for (t, modele), v in vecteurs.items():
        for n, neuf in neufs:
            if neuf == t:
                idx.db.execute('INSERT OR IGNORE INTO knowledge_embeddings VALUES (?,?,?,?,?)', (mid, sid, n, modele, v))
    idx.db.commit()


def _cle(contenu):
    return hashlib.sha256(contenu.encode()).hexdigest()[:24]


def corriger(desk, owner, mid, path, page, vu, nouveau):
    """``vu`` : empreinte de la page affichée ; une page relue entre-temps n'est jamais écrasée."""
    _permis(desk, owner, mid, path)
    nouveau = RECONNU.sub('', str(nouveau or '').replace('\r\n', '\n').replace('\x00', '')).strip()
    if not nouveau or len(nouveau) > MAX or MARQUE.search(nouveau):
        raise Stop('texte')
    idx = _index(desk)
    try:
        doc = _doc(idx, mid, path)
        avant = lire(doc['texte'], page)
        if avant is None or not doc['etag'] or _cle(avant) != vu:
            raise Stop('change')
        if RECONNU.sub('', avant).strip() == nouveau:
            raise Stop('identique')
        desk.db.execute(SCHEMA)
        ident = uuid.uuid4().hex
        desk.db.execute('INSERT INTO transcriptions133(id,matter,path,etag,page,avant,apres,par,le) VALUES (?,?,?,?,?,?,?,?,?)',
                        (ident, mid, path, doc['etag'], page, avant, nouveau, owner, datetime.now(timezone.utc).isoformat(timespec='seconds')))
        desk.db.commit()          # la décision d'abord : si l'index échoue, elle est reposée à la prochaine lecture
        _reecrire(idx, mid, path, doc, poser(doc['texte'], page, nouveau))
    finally:
        idx.db.close()
    desk.audit('transcription133', {'action': 'corriger', 'id': ident, 'matter': mid, 'page': page, 'owner': owner})
    return ident


def annuler(desk, owner, mid, path, ident):
    """Seule la dernière correction active d'une page s'annule : la lecture précédente revient."""
    _permis(desk, owner, mid, path)
    idx = _index(desk)
    try:
        doc = _doc(idx, mid, path)
        tout = [x for x in corrections(desk, mid, path, doc['etag']) if not x['annulee_le']]
        x = next((x for x in tout if x['id'] == ident), None)
        if not x or next(y for y in tout if y['page'] == x['page'])['id'] != ident:
            raise Stop('change')
        desk.db.execute("UPDATE transcriptions133 SET annulee_par=?,annulee_le=? WHERE id=? AND annulee_le=''", (owner, datetime.now(timezone.utc).isoformat(timespec='seconds'), ident))
        desk.db.commit()
        _reecrire(idx, mid, path, doc, poser(doc['texte'], x['page'], x['avant']))
    finally:
        idx.db.close()
    desk.audit('transcription133', {'action': 'annuler', 'id': ident, 'matter': mid, 'page': x['page'], 'owner': owner})


def redemander(desk, owner, mid, path):
    """Pièce en échec : oubliée par l'inventaire, elle est relue au prochain passage de l'analyse. Rien n'est supprimé."""
    _permis(desk, owner, mid, path)
    idx = _index(desk)
    try:
        if not _doc(idx, mid, path)['erreur']:
            raise Stop('change')
        idx.db.execute("UPDATE docs SET etag='' WHERE matter=? AND path=?", (mid, path))
        idx.db.commit()
    finally:
        idx.db.close()
    desk.audit('transcription133', {'action': 'redemander', 'matter': mid, 'owner': owner})


# ------------------------------------------------------------------------------------------------ provenance (IDX-02)
def provenance(desk, mid, path):
    """Pièce jointe rangée par AxiorHub : {'nom', 'courriel', 'de', 'recu', 'range', 'version'} ; None pour une pièce déposée autrement."""
    import json
    try:
        r = desk.db.execute("""SELECT s.source_name,s.version,l.confirmed_at,a.headers_json,a.internaldate FROM mail_archive_assets s
            JOIN mail_archive_links l ON l.id=s.link_id JOIN mail_archives a ON a.id=l.archive_id
            WHERE l.matter_id=? AND s.path=? AND s.kind='attachment' AND s.state='verified' LIMIT 1""", (mid, path)).fetchone()
        if r:
            h = json.loads(r[3] or '{}')
            return {'nom': r[0], 'version': r[1], 'range': r[2] or '', 'courriel': str(h.get('subject') or ''), 'de': str(h.get('from') or ''), 'recu': str(h.get('declared_date') or r[4] or '')}
    except (sqlite3.Error, ValueError):
        pass
    try:
        r = desk.db.execute('SELECT mail_key,filed FROM attachments_filed5636 WHERE matter=? AND path=? LIMIT 1', (mid, path)).fetchone()
    except sqlite3.Error:
        return None
    if not r:
        return None
    from .desk import report_for
    try:
        c = report_for(desk.c, r[0])
    except (Stop, OSError, ValueError, KeyError):      # relevé expiré : la date de rangement reste connue
        c = {}
    return {'nom': '', 'version': 1, 'range': r[1], 'courriel': str(c.get('subject') or ''), 'de': str(c.get('sender') or ''), 'recu': str(c.get('received_at') or '')}


def provenance_html(desk, mid, path, e):
    p = provenance(desk, mid, path)
    if not p:
        return ''
    from .parcours132 import date
    lignes = [('Reçue avec le courriel :', p['courriel']), ('Expéditeur :', p['de']), ('Reçu le :', date(desk, p['recu']) if p['recu'] else ''), ('Nom d’origine :', p['nom']),
              ('Copie rangée le :', date(desk, p['range']) if p['range'] else ''), ('Version :', p['version'] if int(p['version'] or 1) > 1 else '')]
    return '<details><summary>D’où vient cette pièce</summary><ul>%s</ul></details>' % ''.join('<li><span>%s</span> %s</li>' % (a, e(b)) for a, b in lignes if b)


# ------------------------------------------------------------------------------------------------ original et relecture
def _version(desk, path):
    from .document_projects import _dav
    return _dav(desk).stat(path)['etag']


def _original(desk, path, etag):
    from .document_projects import _dav
    dav = _dav(desk)
    st = dav.stat(path)
    if st['etag'] != etag:
        raise Stop('version')
    return dav.download({'path': path, 'etag': st['etag'], 'size': st.get('size', 0)})


def tourner(pgm, quarts):
    """Image grise P5 tournée par quarts de tour dans le sens des aiguilles d'une montre."""
    m = re.match(rb'P5\s+(\d+)\s+(\d+)\s+(\d+)\s', pgm)
    if not m:
        raise Stop('image')
    larg, haut, px = int(m[1]), int(m[2]), pgm[m.end():]
    if quarts % 4 == 2:
        px = px[::-1]
    elif quarts % 4 == 1:
        larg, haut, px = haut, larg, b''.join(px[c::larg][::-1] for c in range(larg))
    elif quarts % 4 == 3:
        larg, haut, px = haut, larg, b''.join(px[c::larg] for c in range(larg - 1, -1, -1))
    return b'P5\n%d %d\n%s\n' % (larg, haut, m[3]) + px


def _rendre(source, page, base, *options):
    D.command([D._tool('pdftoppm'), '-f', str(page), '-l', str(page), '-singlefile', *options, str(source), str(base)])


def _gris(brut, page, td, taille=3200):
    """Page d'un PDF en image grise P5 : Poppler, ou PDFium sur un poste qui n'a pas Poppler."""
    if not D._poppler_missing():
        (td / 'a.pdf').write_bytes(brut)
        _rendre(td / 'a.pdf', page, td / 'g', '-gray', '-scale-to', str(taille))
        return (td / 'g.pgm').read_bytes()
    from .cabinet_docs33 import _pdfium
    pdfium = _pdfium()
    if pdfium is None:
        raise Stop('outil')
    doc = pdfium.PdfDocument(brut)
    try:
        feuille = doc[page - 1]
        b = feuille.render(scale=taille / max(*feuille.get_size(), 1), grayscale=True)
        brutes = bytes(b.buffer)
        pas = b.n_channels
        return b'P5\n%d %d\n255\n' % (b.width, b.height) + b''.join(brutes[y * b.stride:y * b.stride + b.width * pas:pas] for y in range(b.height))
    finally:
        doc.close()


def apercu(brut, path, page):
    """(type, octets) de l'image de la page d'origine, ou None quand elle ne peut pas être montrée."""
    ext = PurePosixPath(path).suffix.lower()
    if ext in IMAGES:
        genre, image = IMAGES[ext], brut
    elif ext == '.pdf' and page:
        genre = 'png'
        if D._poppler_missing():
            from .cabinet_docs33 import _pdfium, _png
            pdfium = _pdfium()
            if pdfium is None:
                return None
            doc = pdfium.PdfDocument(brut)
            try:
                feuille = doc[page - 1]
                b = feuille.render(scale=1450 / max(*feuille.get_size(), 1), rev_byteorder=True)
                image = _png(b.width, b.height, b.stride, b.n_channels, b.buffer)
            finally:
                doc.close()
        else:
            with tempfile.TemporaryDirectory(prefix='axiorhub-page133-') as td:
                (Path(td) / 'a.pdf').write_bytes(brut)
                _rendre(Path(td) / 'a.pdf', page, Path(td) / 'p', '-gray', '-png', '-scale-to', '1600')
                image = (Path(td) / 'p.png').read_bytes()
    else:
        return None
    return ('image/' + genre, image) if len(image) <= IMAGE else None


def image(desk, owner, args):
    """Page d'origine servie à part, mêmes droits que l'écran : la politique de sécurité de la page refuse les images intégrées."""
    try:
        mid, path = str(args.get('affaire') or ''), str(args.get('document') or '')
        _permis(desk, owner, mid, path)
        idx = _index(desk)
        try:
            doc = _doc(idx, mid, path)
        finally:
            idx.db.close()
        num = int(args.get('page') or 0)
        if lire(doc['texte'], num) is None:
            raise Stop('introuvable')
        vue = apercu(_original(desk, path, doc['etag']), path, num)
    except Exception:   # noqa: BLE001 — refus, panne de Nextcloud ou outil absent : même réponse neutre
        vue = None
    if not vue:
        return {'status': '404 Not Found', 'kind': 'text/plain; charset=utf-8', 'body': ''}
    return {'status': '200 OK', 'kind': vue[0], 'body': vue[1], 'headers': [('Cache-Control', 'no-store, private'), ('X-Content-Type-Options', 'nosniff')]}


def relire(brut, path, page):
    """(texte proposé, confiance de 0 à 100, quarts de tour). Plus grand, en gris, puis tourné : la meilleure lecture est proposée, jamais enregistrée."""
    ext = PurePosixPath(path).suffix.lower()
    meilleur = ('', 0.0, 0)
    with tempfile.TemporaryDirectory(prefix='axiorhub-page133-') as td:
        td = Path(td)
        if ext in IMAGES:
            (td / ('i' + ext)).write_bytes(brut)
            texte, conf = D.ocr_mesure(td / ('i' + ext))
            return texte, conf, 0
        if ext != '.pdf' or not page:
            raise Stop('outil')
        gris = _gris(brut, page, td)
        for quarts in (0, 1, 3, 2):
            f = td / ('t%d.pgm' % quarts)
            f.write_bytes(tourner(gris, quarts) if quarts else gris)
            try:
                texte, conf = D.ocr_mesure(f)
            except Stop as ex:
                if str(ex) != 'ocr_sans_texte_reconnu':
                    raise
                continue
            finally:
                f.unlink(missing_ok=True)
            if conf * min(len(texte), 400) > meilleur[1] * min(len(meilleur[0]), 400):
                meilleur = (texte, conf, quarts)
            if conf >= 85 and len(texte) >= 200:
                break
    return meilleur


# ------------------------------------------------------------------------------------------------ écran
ERREURS = {'change': 'Cette page a changé entre-temps. Relisez-la avant de la corriger.', 'texte': 'Le texte corrigé est vide ou trop long.', 'identique': 'Le texte n’a pas changé : rien à enregistrer.',
           'version': 'L’original a changé depuis sa lecture. Attendez la fin de l’analyse du dossier.', 'outil': 'Relecture impossible pour ce type de fichier ou sur ce poste.'}


def _date(desk, v):
    from .atelier129 import date
    return date(desk, v)


def page(desk, owner, prefix, csrf, data, post=False):
    from .atelier129 import ROUTE, bouton, hidden
    from .index133 import panneau

    def e(x):
        return escape(str(x), quote=True)
    url = prefix + ROUTE + '?vue=pages133'
    debut = '<div class="ac129"><header><h1>Vérifier la lecture d’une pièce</h1><p>L’original à côté du texte lu. Tout se fait sur votre poste, sans IA. L’original n’est jamais modifié.</p></header>'
    fin = '<p><a href="%s">Vérifier dans les pièces</a></p></div>' % e(prefix + ROUTE + '?vue=pieces131')
    note = ''
    try:
        noms = P.autorises(desk, owner)
        mid, path = str(data.get('affaire') or ''), str(data.get('document') or '')
        num = int(data['page']) if str(data.get('page') or '').isdigit() else None
        if mid:
            _permis(desk, owner, mid, path or None)
        propose = None
        if post:
            faire = str(data.get('geste') or '')
            try:
                if faire == 'corriger':
                    corriger(desk, owner, mid, path, num, str(data.get('vu') or ''), data.get('texte'))
                    note = '<p role="status">Correction enregistrée. Les recherches et les rédactions utilisent ce texte.</p>'
                elif faire == 'annuler':
                    annuler(desk, owner, mid, path, str(data.get('correction') or ''))
                    note = '<p role="status">Correction annulée. La lecture précédente est revenue.</p>'
                elif faire == 'redemander':
                    redemander(desk, owner, mid, path)
                    note = '<p role="status">Nouvelle lecture demandée. Elle se fera au prochain passage de l’analyse du dossier.</p>'
                elif faire in ('suspendre_index', 'reprendre_index'):
                    from .index133 import basculer
                    basculer(desk, owner, mid, faire == 'suspendre_index')
                    note = '<p role="status">%s</p>' % ('Mise à jour suspendue pour ce dossier.' if faire == 'suspendre_index' else 'Mise à jour reprise.')
                elif faire == 'relire':
                    idx = _index(desk)
                    try:
                        propose = relire(_original(desk, path, _doc(idx, mid, path)['etag']), path, num)
                    finally:
                        idx.db.close()
            except Stop as ex:
                note = '<p role="alert">%s</p>' % ERREURS.get(str(ex), 'Action impossible. Vérifiez la pièce et réessayez.')
                propose = ('', 0, 0) if faire == 'relire' and str(ex) not in ERREURS else None
        corps = note + '<form action="%s" method="get"><input type="hidden" name="vue" value="pages133"><label>Dossier<select required name="affaire"><option value="">Choisir un dossier</option>%s</select></label><button type="submit">Afficher les pièces</button></form>' % (
            e(prefix + ROUTE), ''.join('<option value="%s"%s>%s</option>' % (e(k), ' selected' if k == mid else '', e(v)) for k, v in sorted(noms.items(), key=lambda x: x[1])))
        if not mid:
            return '200 OK', debut + corps + fin

        def lien(p, n=None):
            return url + '&' + urlencode({'affaire': mid, 'document': p, **({'page': n} if n is not None else {})})
        idx = _index(desk)
        try:
            if not path:
                return '200 OK', debut + corps + _liste(idx, _permis(desk, owner, mid), mid, e, lien, noms[mid], prefix) + panneau(desk, mid, prefix, csrf, e, bouton, hidden, _permis(desk, owner, mid)) + fin
            doc = _doc(idx, mid, path)
        finally:
            idx.db.close()
        champs = hidden('affaire', mid) + hidden('document', path)
        corps += '<section><h2>%s</h2>' % e(PurePosixPath(path).name) + provenance_html(desk, mid, path, e)
        if doc['erreur'] or not doc['texte']:
            titre, aide = CAS[cas(doc['erreur'])]
            from .etatdoc56117 import motif_lisible
            corps += '<p role="alert"><b>%s</b> · <span>%s</span></p><p>%s</p>' % (titre, e(motif_lisible(doc['erreur'].split(':')[0])), aide)
            return '200 OK', debut + corps + bouton(prefix, csrf, 'pages133', 'Demander une nouvelle lecture', champs + hidden('geste', 'redemander')) + '</section>' + fin
        toutes = pages(doc['texte'])
        actives = {x['page'] for x in corrections(desk, mid, path, doc['etag']) if not x['annulee_le']}
        natures = {n: 'corrigee' if n in actives else nature(doc['texte'][a:b]) for n, a, b in toutes}
        for k in ('non_lue', 'courte', 'reconnue', 'corrigee', 'blanche', 'texte'):
            quelles = [n for n in natures if natures[n] == k]
            if quelles and quelles != [0]:
                corps += '<p><span>%s</span> (%d) : %s%s</p>' % (NATURES[k], len(quelles), ' '.join('<a href="%s"%s>%d</a>' % (e(lien(path, n)), ' aria-current="page"' if n == num else '', n) for n in quelles[:60]), ' …' if len(quelles) > 60 else '')
        corps += '</section>'
        if num is None:
            num = next((n for k in ('non_lue', 'courte', 'reconnue', 'texte') for n in natures if natures[n] == k), toutes[0][0])
        contenu = lire(doc['texte'], num)
        if contenu is None:
            raise Stop('introuvable')
        corps += _une(desk, e, prefix, csrf, champs, bouton, hidden, mid, path, doc, num, contenu, natures[num], propose)
        return '200 OK', debut + corps + fin
    except (Stop, OSError, ValueError, KeyError, sqlite3.Error):
        return '422 Unprocessable Entity', debut + '<p role="alert">Lecture indisponible. Vérifiez le dossier, la pièce et les autorisations.</p>' + fin


def _liste(idx, exclus, mid, e, lien, nom, prefix):
    a_voir, reste = [], []
    for path, texte, erreur in idx.db.execute('SELECT path,text,error FROM docs WHERE matter=? ORDER BY path', (mid,)):
        if path in exclus or str(erreur or '').startswith('representation_secondaire'):
            continue
        if erreur or not texte:
            a_voir.append((path, CAS[cas(erreur)][0], None))
            continue
        ns = [(n, nature(texte[a:b])) for n, a, b in pages(texte)]
        faibles = [n for n, k in ns if k in ('non_lue', 'courte') and n]
        if faibles:
            a_voir.append((path, 'Pages non lues ou presque vides', faibles))
        else:
            reste.append((path, 'Lue par reconnaissance' if any(k == 'reconnue' for _, k in ns) else ''))
    out = '<section><h2>%s</h2><h3>À vérifier</h3>' % e(nom)
    out += '<ul>%s</ul>' % ''.join('<li><a href="%s">%s</a> · <span>%s</span>%s</li>' % (e(lien(p, f[0] if f else None)), e(PurePosixPath(p).name), t, ' ' + ', '.join(map(str, f[:20])) if f else '')
                                   for p, t, f in a_voir[:200]) if a_voir else '<p>Aucune page signalée. Un chiffre peut tout de même être mal lu sur un scan.</p>'
    if reste:
        reste.sort(key=lambda x: (not x[1], x[0]))
        out += '<details><summary>Autres pièces</summary><ul>%s</ul>%s</details>' % (''.join('<li><a href="%s">%s</a>%s</li>' % (e(lien(p)), e(PurePosixPath(p).name), ' · <span>%s</span>' % t if t else '') for p, t in reste[:300]),
                                                                                 '<p>Liste limitée aux %d premières pièces.</p>' % 300 if len(reste) > 300 else '')
    return out + '</section>'


def _une(desk, e, prefix, csrf, champs, bouton, hidden, mid, path, doc, num, contenu, genre, propose):
    from . import citations56117 as C
    from .atelier129 import ROUTE
    voir, motif = PurePosixPath(path).suffix.lower() in (('.pdf', *IMAGES) if num else IMAGES), ''
    try:
        if voir and _version(desk, path) != doc['etag']:
            voir, motif = False, ERREURS['version']
    except Exception:   # noqa: BLE001 — Nextcloud indisponible : le texte reste corrigeable
        voir = False
    image = prefix + ROUTE + '?' + urlencode({'vue': 'pages133', 'image': 1, 'affaire': mid, 'document': path, 'page': num})
    texte, dit = RECONNU.sub('', contenu).strip('\n'), ''
    if genre in ('non_lue', 'blanche') and texte.strip() in (D.PAGE_BLANCHE, D.PAGE_ILLISIBLE):
        texte = ''
    if propose:
        if propose[0].strip():
            texte = propose[0].strip()
            dit = '<p role="status"><b>Nouvelle lecture proposée, non enregistrée.</b> <span>Confiance</span> %d %%.%s <span>Comparez chaque nom, date et montant avec l’original.</span></p>' % (
                propose[1], ' <span>Page tournée pour la lecture.</span>' if propose[2] else '')
        else:
            dit = '<p role="alert">La nouvelle lecture n’a rien donné. Recopiez le passage utile d’après l’original.</p>'
    commun = champs + hidden('page', num) + hidden('vu', _cle(contenu))
    ouvrir = C.lien(prefix, mid, {'document': path, 'page': num or None, 'version': doc['etag'], 'extrait': ''}, 'Ouvrir l’original')
    out = '<section><h2>%s</h2><p><span>%s</span> · %s</p>%s<div class="pages133"><figure>%s</figure><div>' % (
        '<span>Page</span> %d' % num if num else 'Texte de la pièce', NATURES[genre], ouvrir, dit,
        '<img src="%s" alt="Page d’origine">' % e(image) if voir else '<p>%s</p>' % (motif or 'L’original ne peut pas être affiché ici. Ouvrez-le pour comparer.'))
    if len(texte) > MAX:
        out += '<p>Ce texte est trop long pour être corrigé ici.</p>'
    else:
        out += bouton(prefix, csrf, 'pages133', 'Enregistrer la correction', commun + hidden('geste', 'corriger') +
                      '<label>Texte lu, à corriger d’après l’original<textarea name="texte" rows="22" translate="no" data-no-dictation required maxlength="%d">%s</textarea></label>' % (MAX, e(texte)))
    if PurePosixPath(path).suffix.lower() in ('.pdf', *IMAGES):
        out += bouton(prefix, csrf, 'pages133', 'Relire la page', commun + hidden('geste', 'relire')).replace('<button type="submit">', '<button type="submit" class="secondary">')
    out += '</div></div>'
    faites = corrections(desk, mid, path, doc['etag'], num)
    if faites:
        active = next((x['id'] for x in faites if not x['annulee_le']), '')
        out += '<h3>Corrections de cette page</h3>'
        for x in faites:
            out += '<article><p><span>Corrigée le</span> %s · %s%s</p><details><summary>Lecture précédente</summary><pre translate="no">%s</pre></details>%s</article>' % (
                e(_date(desk, x['le'])), e(x['par']), ' · <span>Annulée le</span> %s · %s' % (e(_date(desk, x['annulee_le'])), e(x['annulee_par'])) if x['annulee_le'] else '', e(x['avant']),
                bouton(prefix, csrf, 'pages133', 'Annuler cette correction', commun + hidden('geste', 'annuler') + hidden('correction', x['id'])).replace('<button type="submit">', '<button type="submit" class="secondary">')
                if x['id'] == active else '')
    return out + '</section>'

"""5.6.133 (lot DIF) : « Voir les changements » quand une pièce est remplacée.

L'index garde le texte des dernières versions lues d'une pièce ; la comparaison (``ecarts133``) se fait sur le poste, sans IA. L'écran montre les
écarts importants d'abord, puis ce que l'ancien passage fondait dans le dossier : faits, délais, projets. L'avocat décide ligne par ligne. Rien n'est
modifié d'office : une correction préparée est une proposition à valider, et le document d'origine n'est jamais réécrit.
"""
import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from html import escape
from pathlib import PurePosixPath
from urllib.parse import urlencode

from . import ecarts133 as E, pieces131 as P
from .common import Stop, fold
from .index import DocumentIndex

GARDEES = 5        # anciennes versions gardées par pièce
MONTRES = 200      # écarts affichés au plus
ROLE = 'administrateur'
LIE = '\u0298'     # lettre absente des textes juridiques
SCHEMA_INDEX = '''
CREATE TABLE IF NOT EXISTS versions133(matter TEXT NOT NULL, path TEXT NOT NULL, empreinte TEXT NOT NULL, etag TEXT NOT NULL, modified TEXT NOT NULL,
  text TEXT NOT NULL, remplacee_le TEXT NOT NULL, PRIMARY KEY(matter, path, empreinte));
'''
SCHEMA = '''
CREATE TABLE IF NOT EXISTS suites133(id TEXT PRIMARY KEY, matter TEXT NOT NULL, path TEXT NOT NULL, avant TEXT NOT NULL, apres TEXT NOT NULL, nature TEXT NOT NULL, objet TEXT NOT NULL,
  decision TEXT NOT NULL, par TEXT NOT NULL, le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS suites133_matter ON suites133(matter, path);
'''
NATURES = {'fait': 'Fait du dossier', 'delai': 'Délai', 'projet': 'Projet rédigé'}
DECISIONS = {'sans_incidence': 'Sans incidence', 'plus_tard': 'Plus tard', 'correction': 'Correction préparée'}


def empreinte(texte):
    return hashlib.sha256(str(texte or '').encode()).hexdigest()


# ------------------------------------------------------------------------------------------------ index : garder l'ancien texte
def ancienne(db, mid, path):
    """Avant de relire une pièce : sa version connue, ou None."""
    row = db.execute("SELECT etag,modified,text FROM docs WHERE matter=? AND path=? AND text<>''", (mid, path)).fetchone()
    return tuple(row) if row else None


def garder(db, mid, path, vieille, texte):
    """Après la lecture : l'ancien texte est gardé s'il a changé, ou si la nouvelle version n'a pas pu être lue. La même version n'est gardée qu'une fois."""
    if not vieille or vieille[2] == texte:
        return False
    db.execute('INSERT OR REPLACE INTO versions133 VALUES(?,?,?,?,?,?,?)',
               (mid, path, empreinte(vieille[2]), vieille[0] or '', vieille[1] or '', vieille[2], datetime.now(timezone.utc).isoformat(timespec='microseconds')))
    db.execute('''DELETE FROM versions133 WHERE matter=? AND path=? AND empreinte NOT IN
        (SELECT empreinte FROM versions133 WHERE matter=? AND path=? ORDER BY remplacee_le DESC LIMIT ?)''', (mid, path, mid, path, GARDEES))
    return True


def oublier(db, mid, path):
    """Pièce retirée du dossier : ses anciennes versions disparaissent avec elle (IDX-06)."""
    db.execute('DELETE FROM versions133 WHERE matter=? AND path=?', (mid, path))


# ------------------------------------------------------------------------------------------------ lecture
def schema(desk):
    desk.db.executescript(SCHEMA)


def _index(desk):
    return DocumentIndex(desk.c['state_dir'], rag={'enabled': False})


def _permis(desk, owner, mid):
    if mid not in P.autorises(desk, owner):
        raise Stop('refus')
    return P.recherche.pieces_ecartees(desk, mid)


def remplacees(desk, owner, mid):
    """[{path, nom, versions}] des pièces du dossier dont une ancienne version est gardée ; les plus récentes d'abord."""
    exclus = _permis(desk, owner, mid)
    idx = _index(desk)
    try:
        rows = idx.db.execute('''SELECT v.path,COUNT(*),MAX(v.remplacee_le) FROM versions133 v JOIN docs d ON d.matter=v.matter AND d.path=v.path
            WHERE v.matter=? GROUP BY v.path ORDER BY 3 DESC''', (mid,)).fetchall()
        return [{'path': p, 'nom': PurePosixPath(p).name, 'versions': n, 'le': str(le)[:10]} for p, n, le in rows if p not in exclus]
    finally:
        idx.db.close()


def versions(idx, mid, path):
    """Versions connues, la plus récente d'abord : {cle, date, etag, texte, courante}."""
    row = idx.db.execute('SELECT etag,modified,text,error FROM docs WHERE matter=? AND path=?', (mid, path)).fetchone()
    if not row:
        raise Stop('piece_absente')
    out = [{'cle': empreinte(row[2]), 'date': P._jour(row[1]), 'etag': row[0], 'texte': row[2] or '', 'courante': True}]
    for r in idx.db.execute('SELECT empreinte,modified,etag,text FROM versions133 WHERE matter=? AND path=? ORDER BY remplacee_le DESC', (mid, path)):
        if r[0] != out[0]['cle']:
            out.append({'cle': r[0], 'date': P._jour(r[1]), 'etag': r[2], 'texte': r[3], 'courante': False})
    return out


def _partielle(texte):
    from .etatdoc56117 import _etat
    return _etat('', texte, False, bool(texte.strip()))[0] != 'indexe'


def comparer(desk, owner, mid, path, cle='', autre=''):
    """Compare une ancienne version à la version courante de la pièce ; ``autre`` : une autre pièce du dossier tient lieu d'ancienne version
    (« contrat v1.pdf » et « contrat v2.pdf »)."""
    from .decoupe132 import OCR
    exclus = _permis(desk, owner, mid)
    if path in exclus or autre in exclus:
        raise Stop('refus')
    idx = _index(desk)
    try:
        connues = versions(idx, mid, path)
        nouvelle = connues[0]
        if autre:
            vieille = dict(versions(idx, mid, autre)[0], courante=False)
        else:
            vieille = next((v for v in connues[1:] if not cle or v['cle'] == cle), None)
        if not vieille:
            raise Stop('version_absente')
    finally:
        idx.db.close()
    _permis(desk, owner, mid)   # le droit est relu après la lecture
    r = E.comparer(vieille['texte'], nouvelle['texte'], scan=OCR in vieille['texte'] or OCR in nouvelle['texte'], partielle=_partielle(nouvelle['texte']))
    return dict(r, avant=vieille, apres=nouvelle, path=path, autre=autre)


# ------------------------------------------------------------------------------------------------ ce que l'ancien passage fondait
def _touche(passage, ecarts):
    """Premier écart dont l'ancien texte porte ce passage : l'un contient l'autre, ou presque tous les mots du plus court s'y trouvent."""
    s = E._simple(passage)
    if len(s) < 12:
        return None
    mots = set(re.findall(r'\w{3,}', s))
    for n, x in enumerate(ecarts):
        if not x['avant'] or x['sorte'] == 'deplace':
            continue
        a = E._simple(x['avant'])
        am = set(re.findall(r'\w{3,}', a))
        if (len(a) >= 12 and (s in a or a in s)) or (min(len(mots), len(am)) >= 4 and len(mots & am) >= 0.8 * min(len(mots), len(am))):
            return n
    return None


def _table(desk, nom):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (nom,)).fetchone())


def suites(desk, owner, mid, r):
    """Faits, délais et projets que l'ancien passage fondait. Les éléments rejetés ou remplacés n'y figurent plus."""
    _permis(desk, owner, mid)
    path, ecarts, out = r['autre'] or r['path'], r['ecarts'], []

    def ajouter(nature, objet, texte, passage, href, **k):
        n = _touche(passage, ecarts)
        if n is not None:
            ident = hashlib.sha256(json.dumps([mid, r['path'], r['avant']['cle'], r['apres']['cle'], nature, str(objet)]).encode()).hexdigest()[:32]
            out.append(dict(id=ident, nature=nature, objet=str(objet), texte=' '.join(str(texte).split())[:400], ecart=n, ouvrir=href, **k))
    dossier = '/dossier?' + urlencode({'id': mid})
    if _table(desk, 'case_assertions5689'):
        for x in desk.db.execute('''SELECT a.id,a.statement,a.passage,a.revision,a.status FROM case_assertions5689 a JOIN source_versions5689 v ON v.version_id=a.version_id
                WHERE a.matter=? AND v.path=? AND a.status NOT IN ('rejected','superseded') ORDER BY a.created''', (mid, path)).fetchall():
            ajouter('fait', x[0], x[1], x[2] or x[1], dossier, revision=x[3])
    if _table(desk, 'deadline_candidates5689'):
        for x in desk.db.execute('''SELECT id,evenement,date_calculee,citation FROM deadline_candidates5689 WHERE matter=? AND source_path=?
                AND statut NOT IN ('rejete','remplace') ORDER BY created''', (mid, path)).fetchall():
            ajouter('delai', x[0], ' · '.join(y for y in (x[1], x[2]) if y), x[3], dossier)
    if _table(desk, 'd51_draft_paragraphs'):
        for x in desk.db.execute("SELECT work,idx,text,sources FROM d51_draft_paragraphs WHERE matter=? AND state='actif' ORDER BY work,idx", (mid,)).fetchall():
            if path in x[3] or PurePosixPath(path).name in x[3]:
                ajouter('projet', '%s:%d' % (x[0], x[1]), x[2], x[2], dossier)
    decisions = {}
    if _table(desk, 'suites133'):
        decisions = {x[0]: (x[1], x[2]) for x in desk.db.execute('SELECT id,decision,le FROM suites133 WHERE matter=? AND path=?', (mid, r['path']))}
    for x in out:
        x['decision'], x['le'] = decisions.get(x['id'], ('', ''))
    return out


def decider(desk, owner, mid, r, ident, choix):
    """Un clic, un élément. « Préparer une correction » ajoute un fait à valider avec le nouveau passage ; l'ancien fait reste tel quel jusqu'à la
    décision de l'avocat. Un délai n'est jamais recalculé ici."""
    x = next((x for x in suites(desk, owner, mid, r) if x['id'] == ident), None)
    if not x or choix not in DECISIONS or (choix == 'correction' and x['nature'] != 'fait'):
        raise Stop('selection')
    if choix == 'correction' and x['decision'] != 'correction':
        from . import assertions5689 as A
        apres = r['ecarts'][x['ecart']]['apres']
        if not apres:
            raise Stop('selection')
        ligne = A.charger(desk, x['objet'], owner, ROLE)
        nom = PurePosixPath(r['path']).name
        jour = r['apres']['date']
        texte = 'Nouvelle version de « %s »%s : « %s ». À comparer au fait : « %s ».' % (nom, ' du %s/%s/%s' % (jour[8:], jour[5:7], jour[:4]) if jour else '',
                                                                                     ' '.join(apres.split())[:1500], ligne['statement'][:1500])
        A.ajouter(desk, mid, {'cle': 'dif133-' + x['id'], 'kind': ligne['kind'], 'statement': texte, 'asserted_by': ligne['asserted_by'], 'partie': ligne['partie']}, owner, ROLE)
    schema(desk)
    with desk.db:
        desk.db.execute('INSERT OR REPLACE INTO suites133 VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (x['id'], mid, r['path'], r['avant']['cle'], r['apres']['cle'], x['nature'], x['objet'], choix, owner, datetime.now(timezone.utc).isoformat(timespec='seconds')))
        desk.audit('suite_version133', {'matter': mid, 'element': x['objet'], 'nature': x['nature'], 'decision': choix, 'par': str(owner)[:80]})
    return x


# ------------------------------------------------------------------------------------------------ écran
def _cote(e, x, autre, balise):
    """Un passage avec ses mots différents repérés ; sans vis-à-vis, le passage entier."""
    if not x:
        return '<p>—</p>'
    if not autre:
        return '<pre>%s</pre>' % e(x)
    from .versions_texte56119 import differences
    # « 100 000 » se lit et se marque d'un bloc : l'espace des milliers devient une lettre le temps de la comparaison
    x, autre = (re.sub(r'(?<=\d)[ \u00a0\u202f](?=\d{3}\b)', LIE, t) for t in (x, autre))
    a, b = (x, autre) if balise == 'del' else (autre, x)
    morceaux = differences(a, b)['a' if balise == 'del' else 'b']
    return '<pre>%s</pre>' % ''.join(e(m['texte'].replace(LIE, '\u00a0')) if m['type'] == 'egal' else '<%s>%s</%s>' % (balise, e(m['texte'].replace(LIE, '\u00a0')), balise) for m in morceaux)


def _ecart(e, x):
    titre = ' · '.join('<span>%s</span>' % t for t in [E.SORTES[x['sorte']], *(E.LIBELLES[n] for n in x['natures'])])
    page = lambda n: ' <small><span>Page</span> %d</small>' % n if n else ''
    deplace = x['sorte'] == 'deplace'
    return ('<article class="dif133"><h3>%s</h3><div><section><h4><span>Avant</span>%s</h4>%s</section><section><h4><span>Après</span>%s</h4>%s</section></div></article>'
            % (titre, page(x['page_avant']), _cote(e, x['avant'], '' if deplace else x['apres'], 'del'), page(x['page_apres']),
               _cote(e, x['apres'], '' if deplace else x['avant'], 'ins')))


def _version(e, v, titre):
    j = v['date']
    pages = [int(n) for n in E.MARQUE_PAGE.findall(v['texte'])]
    return '<li><b>%s</b> · %s · <span>%s</span> %s · <span>Empreinte</span> <code>%s</code></li>' % (
        titre, '%s/%s/%s' % (j[8:], j[5:7], j[:4]) if j else '<span>Date inconnue</span>', 'Pages lues :' if pages else 'Caractères lus :',
        len(set(pages)) if pages else len(v['texte']), e(v['cle'][:12]))


def _suite(e, x, prefix, csrf, champs, bouton, hidden):
    out = '<article><h3><span>%s</span></h3><p>%s</p><p><a href="#ecart-%d">Voir l’écart</a> · <a href="%s">Ouvrir</a></p>' % (
        NATURES[x['nature']], e(x['texte']), x['ecart'], e(prefix + x['ouvrir'], quote=True))
    if x['decision']:
        out += '<p><b>%s</b></p>' % DECISIONS[x['decision']]
    if x['decision'] not in ('correction', 'sans_incidence'):
        boutons = ([('correction', 'Préparer une correction')] if x['nature'] == 'fait' and x['remplacable'] else []) + [('sans_incidence', 'Sans incidence')]
        if x['decision'] != 'plus_tard':
            boutons.append(('plus_tard', 'Plus tard'))
        out += ''.join(bouton(prefix, csrf, 'versions133', t, champs + hidden('suite', x['id']) + hidden('choix', c)) for c, t in boutons)
    return out + '</article>'


ETATS = {'identique': ('Même contenu.', 'Seule la mise en page ou le fichier a changé. Vos validations restent valables.'),
         'lecture': ('Même document, mieux lu.', 'Seule la lecture du scan diffère. Aucun montant, aucune date, aucun nom ne change.'),
         'illisible': ('Comparaison impossible.', 'L’une des versions n’a pas pu être lue. Ouvrez la pièce ou relancez sa lecture.')}


def page(desk, owner, prefix, csrf, data):
    from .atelier129 import ROUTE, bouton, hidden

    def e(x, quote=True):
        return escape(str(x), quote=quote)
    url = prefix + ROUTE + '?vue=versions133'
    debut = '<div class="ac129"><header><h1>Voir les changements</h1><p>Deux versions d’une pièce, comparées sur votre poste. Aucune IA, rien n’est envoyé.</p></header>'
    fin = '<p><a href="%s">Vérifier dans les pièces</a></p></div>' % e(prefix + ROUTE + '?vue=pieces131')
    try:
        noms = P.autorises(desk, owner)
        mid = str(data.get('affaire') or '')
        if mid and mid not in noms:
            raise Stop('refus')
        options = '<option value="">Choisir un dossier</option>' + ''.join(
            '<option value="%s"%s>%s</option>' % (e(k), ' selected' if k == mid else '', e(v)) for k, v in sorted(noms.items(), key=lambda x: x[1]))
        corps = '<form action="%s" method="get"><input type="hidden" name="vue" value="versions133"><label>Dossier<select required name="affaire">%s</select></label><button type="submit">Afficher les pièces</button></form>' % (
            e(prefix + ROUTE), options)
        if not mid:
            return '200 OK', debut + corps + fin
        path = str(data.get('document') or '')
        if not path:
            return '200 OK', debut + corps + _choix(desk, owner, mid, e, url, noms[mid]) + fin
        r = comparer(desk, owner, mid, path, str(data.get('ancienne') or ''), str(data.get('autre') or ''))
        champs = ''.join(hidden(k, v) for k, v in (('affaire', mid), ('document', path), ('ancienne', r['avant']['cle'] if not r['autre'] else ''), ('autre', r['autre'])))
        note = ''
        if data.get('suite'):
            decider(desk, owner, mid, r, str(data['suite']), str(data.get('choix') or ''))
            note = '<p role="status">Décision enregistrée.</p>'
        corps = note + '<section><h2>%s</h2><ul>%s%s</ul>' % (e(PurePosixPath(path).name), _version(e, r['avant'], 'Ancienne version'), _version(e, r['apres'], 'Nouvelle version'))
        if r['partiel'] and r['etat'] != 'illisible':
            corps += '<p role="alert">La nouvelle version n’est pas lue en entier : un passage absent n’est pas forcément retiré.</p>'
        if r['etat'] != 'nouvelle':
            corps += '<p><b>%s</b> %s</p></section>' % ETATS[r['etat']]
            return '200 OK', debut + corps + fin
        touches = suites(desk, owner, mid, r)
        for x in touches:
            x['remplacable'] = bool(r['ecarts'][x['ecart']]['apres'])
        n, total = r['importants'], len(r['ecarts'])
        corps += '<p><span>Écarts importants :</span> <b>%d</b> · <span>Tous les écarts :</span> <b>%d</b></p></section>' % (n, total)
        lignes = ['<div id="ecart-%d">%s</div>' % (i, _ecart(e, x)) for i, x in enumerate(r['ecarts'][:MONTRES])]
        corps += '<section><h2>À vérifier d’abord</h2>%s</section>' % (''.join(lignes[:n]) or '<p>Aucun montant, date, nom, négation, condition, obligation ou référence modifié.</p>')
        corps += '<section><h2>Ce que l’ancien passage fondait</h2>%s</section>' % (
            ''.join(_suite(e, x, prefix, csrf, champs, bouton, hidden) for x in touches) or '<p>Aucun fait, délai ou projet repéré dans AxiorHub. Vérifiez les actes déjà envoyés.</p>')
        if lignes[n:]:
            corps += '<details%s><summary>Autres écarts de rédaction</summary>%s</details>' % ('' if n else ' open', ''.join(lignes[n:]))
        if total > MONTRES:
            corps += '<p>Liste limitée aux %d premiers écarts. Ouvrez les deux documents pour le reste.</p>' % MONTRES
        return '200 OK', debut + corps + fin
    except (Stop, OSError, ValueError, KeyError, sqlite3.Error):
        return '422 Unprocessable Entity', debut + '<p role="alert">Comparaison indisponible. Vérifiez le dossier, les deux versions et les autorisations.</p>' + fin


def _choix(desk, owner, mid, e, url, nom):
    def lien(path, **k):
        return url + '&' + urlencode(dict(affaire=mid, document=path, **k))
    lignes = remplacees(desk, owner, mid)
    out = '<section><h2>%s</h2><h3>Pièces remplacées</h3>' % e(nom)
    out += ''.join('<p><a href="%s">%s</a> · <span>Remplacée le</span> %s/%s/%s</p>' % (e(lien(x['path'])), e(x['nom']), x['le'][8:], x['le'][5:7], x['le'][:4]) for x in lignes[:50])
    if not lignes:
        out += '<p>Aucune ancienne version gardée. AxiorHub garde désormais l’ancienne version dès qu’une pièce change.</p>'
    exclus = _permis(desk, owner, mid)
    idx = _index(desk)
    try:
        docs = [r[0] for r in idx.db.execute("SELECT path FROM docs WHERE matter=? AND text<>'' ORDER BY path", (mid,)) if r[0] not in exclus]
    finally:
        idx.db.close()
    options = ''.join('<option value="%s">%s</option>' % (e(d), e(PurePosixPath(d).name)) for d in docs)
    if len(docs) > 1:
        from .atelier129 import ROUTE
        out += ('<h3>Comparer deux pièces du dossier</h3><form action="%s" method="get"><input type="hidden" name="vue" value="versions133"><input type="hidden" name="affaire" value="%s">'
                '<label>Ancienne version<select name="autre">%s</select></label><label>Nouvelle version<select name="document">%s</select></label><button type="submit">Voir les changements</button></form>'
                % (e(url.split('?')[0]), e(mid), options, options))
    return out + '</section>'

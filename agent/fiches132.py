"""5.6.132 (lot FI) : la fiche du dossier se remplit seule, et l'avocat valide sur un seul écran.

Lecture : quand l'ordinateur est libre, l'IA **locale** lit une pièce à la fois et propose des éléments (``extraction5689`` : chaque élément garde son passage
exact). Rien ne part au dehors : le modèle local seul est permis ici ; une IA externe ne lit une pièce que sur demande expresse, pièce par pièce. Dès qu'une
demande de l'avocat attend, la lecture s'arrête et reprendra où elle en était.

Validation : les lignes simples se valident ensemble, chacune affichée avec son extrait. Restent à décider une par une : ce qui contredit le dossier, ce
qu'affirme l'adversaire, ce qui peut faire courir un délai, ce qui vient d'un scan. Une validation groupée s'annule d'un clic, sauf pour les lignes changées
depuis.
"""
from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import PurePosixPath
import re
import sqlite3
import time

from html import escape as e

from .common import Stop, indexable_matters, load_matters

JOB = 'lecture_fiche132'
REGLAGE = 'fiches132:lecture_auto'
ESSAIS = 2
INTERVALLE = 60
GROUPE_MAX = 100
AFFICHEES = 40
SCHEMA = '''
CREATE TABLE IF NOT EXISTS lectures132(matter TEXT NOT NULL, path TEXT NOT NULL, etag TEXT NOT NULL, etat TEXT NOT NULL, run TEXT NOT NULL DEFAULT '', essais INTEGER NOT NULL DEFAULT 0,
  motif TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL, PRIMARY KEY(matter, path));
CREATE TABLE IF NOT EXISTS validations_groupees132(id TEXT PRIMARY KEY, matter TEXT NOT NULL, acteur TEXT NOT NULL, elements TEXT NOT NULL, etat TEXT NOT NULL DEFAULT 'validee', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS validations_groupees132_matter ON validations_groupees132(matter, created);
'''
# Ce qui peut faire courir un délai ou l'arrêter : relu un par un, dans les cinq langues de l'application.
DELAI = re.compile(r'(?i)\b(?:signifi|notifi|jugement|ordonnance|arr[eê]t\b|mise en demeure|licenci|d[ée]lai|recours|appel\b|pourvoi|[ée]ch[ée]ance|r[ée]sili|prescri|forclus|p[ée]rempt|assign'
                   r'|served?\b|service of|judgment|deadline|time limit|appeal|terminat|limitation|zugestell|zustellung|urteil|beschluss|frist|k[üu]ndig|berufung|verj[äa]hr'
                   r'|sentencia|plazo|recurso|vencimiento|despido|prescripci|tiedoksi|tuomio|m[äa][äa]r[äa]aika|valitus|irtisano|vanhentu)')
MOTIFS = {'auteur': 'Écrit d’une partie : auteur du propos à vérifier', 'contradiction': 'Contredit un autre élément du dossier', 'allegation': 'Affirmé par une autre partie que le client', 'delai': 'Peut faire courir un délai',
          'scan': 'Texte reconnu sur un scan : à comparer à l’original', 'source': 'Source remplacée, retirée ou à rattacher', 'reclasser': 'Nature à préciser', 'reserve': 'Décision réservée à l’avocat'}


# Date ou durée écrite dans la phrase : l'IA oublie parfois de la rendre à part, la ligne n'en est pas moins sensible.
TEMPS = re.compile(r'(?i)\d{1,2}(?:er|\.|º)?\s+(?:de\s+)?[^\W\d]{3,12}\.?\s+(?:de\s+)?\d{4}|\d{1,2}[/.]\d{1,2}[/.]\d{2,4}|\d{4}-\d\d-\d\d'
                   r'|\b(?:jours?|semaines?|mois|days?|weeks?|months?|tagen?|wochen?|monat(?:e|en|s)?|d[ií]as?|semanas?|mes(?:es)?|p[äa]iv[äa]\w*|viikko\w*|viiko\w*|kuukau\w*)\b')
ECRIT = re.compile(r'\b(?:madame|monsieur|maitre|confrere|nous|vous|je|conclusions|dear|sehr geehrte|estimad[oa]s?|hyva)\b')


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def schema(desk):
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE name='validations_groupees132'").fetchone():
        desk.db.executescript(SCHEMA)
        desk.db.commit()


# ------------------------------------------------------------------------------------------------ lecture de fond
def active(desk):
    return bool(desk.settings(REGLAGE, True))


def regler(desk, oui, auteur):
    desk.setting(REGLAGE, bool(oui))
    desk.audit('fiches132_reglage', {'actif': bool(oui), 'par': str(auteur)[:80]})


def modele_local(desk, mid):
    """Modèle local, ou ``Stop('modele_local_requis')`` : la lecture automatique ne sort jamais de l'ordinateur du cabinet."""
    from . import chaine5689
    from .model import modele_local_seul
    with modele_local_seul():
        modele = chaine5689.modele_pour(desk, mid, 'legal_analysis')
    if not chaine5689.destination(modele)[1]:
        raise Stop('modele_local_requis')
    return modele


def demande_en_attente(desk):
    """Un travail demandé par une personne attend ou tourne : la lecture de fond laisse la place."""
    return bool(desk.db.execute("SELECT 1 FROM jobs WHERE origin='user' AND kind<>? AND status IN ('pending','running') LIMIT 1", (JOB,)).fetchone())


def _ecartee(path, texte):
    """Projets, brouillons et notes de recherche du cabinet : ce ne sont pas des sources du dossier."""
    from .assertions5689 import classer
    nature, candidats = classer(path, texte[:600])
    return nature == 'note_recherche' or 'projet' in candidats


def prochaine(desk):
    """Première pièce à lire : dossiers visibles et indexables, pièce la plus récente d'abord. Rend (dossier, chemin, version) ou None."""
    from .arret5643 import _read
    from .index import DocumentIndex
    from .recherche5695 import pieces_ecartees
    schema(desk)
    pause, en_pause = _read(desk.c['state_dir'])
    if pause:
        return None
    dossiers = {str(m['id']): m for m in indexable_matters(desk.c) if str(m['id']) not in en_pause}
    vues = {(r[0], r[1]): r for r in desk.db.execute('SELECT matter,path,etag,etat,essais FROM lectures132')}
    index = DocumentIndex(desk.c['state_dir'], rag={'enabled': False})
    ecartees = {}
    try:
        for mid, path, etag, tete in index.db.execute("SELECT matter,path,etag,substr(text,1,700) FROM docs WHERE error='' AND length(text)>=200 ORDER BY modified DESC"):
            if mid not in dossiers:
                continue
            vue = vues.get((mid, path))
            if vue and vue[2] == etag and (vue[3] not in ('reprendre', 'echec') or vue[4] >= ESSAIS):
                continue
            if mid not in ecartees:
                ecartees[mid] = pieces_ecartees(desk, mid)
            if path in ecartees[mid] or _ecartee(path, tete):
                continue
            return mid, path, etag
    finally:
        index.db.close()
    return None


_VU = {}


def tick(desk, maintenant=None):
    """Une pièce à la fois, seulement si rien d'autre n'attend. Rend le numéro du travail, ou None."""
    maintenant = time.monotonic() if maintenant is None else maintenant
    cle = str(desk.c.get('state_dir', ''))
    if cle in _VU and maintenant - _VU[cle] < INTERVALLE:
        return None
    _VU[cle] = maintenant
    if not active(desk) or desk.db.execute("SELECT 1 FROM jobs WHERE status IN ('pending','running') LIMIT 1").fetchone():
        return None
    choix = prochaine(desk)
    if not choix:
        return None
    try:
        modele_local(desk, choix[0])
    except Stop:      # aucune IA locale : rien n'est lu en fond, et rien n'est marqué comme échoué
        return None
    return desk.enqueue(JOB, {'matter': choix[0], 'path': choix[1], 'etag': choix[2]}, priority=90, origin='automatic')


def _noter(desk, mid, path, etag, etat, run='', motif='', essai=0):
    desk.db.execute('''INSERT INTO lectures132(matter,path,etag,etat,run,essais,motif,updated) VALUES(?,?,?,?,?,?,?,?) ON CONFLICT(matter,path) DO UPDATE SET
      essais=CASE WHEN lectures132.etag=excluded.etag THEN lectures132.essais ELSE 0 END+excluded.essais, etag=excluded.etag, etat=excluded.etat, run=excluded.run, motif=excluded.motif, updated=excluded.updated''',
                    (mid, path, etag, etat, run, essai, motif[:120], _now()))
    desk.db.commit()


def completer_scan(desk, version_row, textes):
    """Pages sans texte propre : leur texte reconnu, déjà dans l'index, est ajouté à la version lue. ``textes`` : {page: texte}."""
    from . import assertions5689 as A, cache_extraction5689
    vid, faites = version_row['version_id'], 0
    connues = {str(r[0]).split(',')[0] for r in desk.db.execute("SELECT locator FROM source_segments5689 WHERE version_id=? AND locator_kind='pdf_page'", (vid,))}
    ordre = desk.db.execute('SELECT COALESCE(MAX(ordre),-1) FROM source_segments5689 WHERE version_id=?', (vid,)).fetchone()[0]
    with A.transaction(desk):
        for page, texte in sorted(textes.items()):
            if str(page) in connues:
                continue
            morceaux = A._decouper(texte)
            for i, morceau in enumerate(morceaux, 1):
                ordre += 1
                desk.db.execute('INSERT INTO source_segments5689(version_id,ordre,locator_kind,locator,texte) VALUES(?,?,?,?,?)',
                                (vid, ordre, 'pdf_page', str(page) if len(morceaux) == 1 else '%d, passage %d' % (page, i), morceau))
            faites += bool(morceaux)
    if faites:
        cache_extraction5689.invalider(desk, matter=str(version_row['matter']), empreinte=version_row['sha256'], motif='pages_reconnues')
    return faites


def pages_reconnues(desk, mid, path, etag=''):
    """{page: texte} des pages lues par reconnaissance de caractères, d'après l'index du dossier."""
    from .decoupe132 import OCR
    from .etatdoc56117 import pages
    from .index import DocumentIndex
    index = DocumentIndex(desk.c['state_dir'], rag={'enabled': False})
    try:
        row = index.db.execute("SELECT text,etag FROM docs WHERE matter=? AND path=? AND error=''", (mid, path)).fetchone()
    finally:
        index.db.close()
    if not row or (etag and row[1] and row[1] != etag):
        return {}
    return {n: t for n, t in pages(row[0]) if n and OCR in t}


def perform(desk, kind, args, client=None, modele=None):
    """Travail « lecture_fiche132 » : importe la version de la pièce puis la lit avec l'IA locale. Une lecture interrompue garde les parties déjà lues."""
    from . import assertions5689 as A, extraction5689 as X
    schema(desk)
    A.ensure_schema(desk)
    mid, path, etag = str(args['matter']), str(args['path']), str(args.get('etag') or '')
    if not active(desk):
        return {'status': 'suspendu', 'matter': mid}
    modele = modele or modele_local(desk, mid)
    A.acces(desk, mid, 'cabinet', 'administrateur')
    matter = next(m for m in load_matters(desk.c) if str(m['id']) == mid)
    from .common import clean_path, under
    path = clean_path(path)
    if not under(path, matter['path']):
        raise Stop('source_mission_autre_dossier')
    if client is None:
        from .document_projects import _dav
        client = _dav(desk)
    try:
        info = client.stat(path)
        raw = client.download({**info, 'path': path})
        version = A.importer_version(desk, mid, path, raw, etag=info.get('etag') or '', source_id=str(info.get('fileid') or ''), acteur='cabinet')
        if version['etat'] != 'courante':
            _noter(desk, mid, path, etag, 'ecartee', motif='version_' + version['etat'])
            return {'status': 'ecartee', 'matter': mid}
        completer_scan(desk, version, pages_reconnues(desk, mid, path, info.get('etag') or ''))
        run = X.lancer(desk, mid, version['version_id'], 'cabinet', 'administrateur', 'auto-' + hashlib.sha256((version['version_id'] + X.EXTRACTEUR).encode()).hexdigest()[:40], enfiler=False)
        if run['etat'] == 'terminee':
            _noter(desk, mid, path, etag, 'lue', run['id'])
            return {'status': 'deja_lue', 'matter': mid}
        out = X.executer(desk, {'run': run['id'], 'ceder': True}, modele=modele)
    except Stop as ex:
        from .arret5643 import STOP_CODES
        code = str(ex).split(':')[0]
        _noter(desk, mid, path, etag, 'reprendre' if code in STOP_CODES else 'echec', motif=code, essai=0 if code in STOP_CODES else 1)
        raise
    _noter(desk, mid, path, etag, 'reprendre' if out['status'] == 'reporte' else 'lue', run['id'])
    return out


def avancement(desk, mid):
    """(pièces lues, pièces lisibles, à relire à la main) du dossier."""
    from .index import DocumentIndex
    schema(desk)
    index = DocumentIndex(desk.c['state_dir'], rag={'enabled': False})
    try:
        versions = dict(index.db.execute("SELECT path,etag FROM docs WHERE matter=? AND error='' AND length(text)>=200", (mid,)).fetchall())
    finally:
        index.db.close()
    rows = desk.db.execute('SELECT path,etag,etat,essais FROM lectures132 WHERE matter=?', (mid,)).fetchall()
    lues = sum(1 for r in rows if r[2] == 'lue' and versions.get(r[0]) == r[1])
    echecs = sum(1 for r in rows if r[2] == 'echec' and r[3] >= ESSAIS and versions.get(r[0]) == r[1])
    return lues, len(versions), echecs


# ------------------------------------------------------------------------------------------------ à valider
def _sur_scan(desk, rows):
    """Éléments dont la page a été lue par reconnaissance de caractères."""
    from .decoupe132 import OCR
    out, pages = set(), {}
    for r in rows:
        if r['locator_kind'] != 'pdf_page' or not r['version_id']:
            continue
        if r['version_id'] not in pages:
            pages[r['version_id']] = {str(s[0]).split(',')[0] for s in desk.db.execute("SELECT locator FROM source_segments5689 WHERE version_id=? AND locator_kind='pdf_page' AND texte LIKE ?", (r['version_id'], '%' + OCR + '%'))}
        if str(r['locator']).split(',')[0] in pages[r['version_id']]:
            out.add(r['id'])
    return out


def _ecrits_de_partie(desk, rows):
    """Versions qui sont un courrier ou un acte de procédure : une phrase y est le propos de quelqu'un, même quand la lecture ne sait pas de qui."""
    from . import assertions5689 as A
    out = set()
    for v in {r['version_id'] for r in rows if r['version_id']}:
        row = desk.db.execute('SELECT categorie FROM source_versions5689 WHERE version_id=?', (v,)).fetchone()
        if row and row['categorie'] in ('correspondance', 'acte_procedure'):
            out.add(v)
        elif row and row['categorie'] == 'a_reclasser':
            debut = A.normaliser(' '.join(s[0] for s in desk.db.execute('SELECT texte FROM source_segments5689 WHERE version_id=? LIMIT 12', (v,))))[:2500]
            if ECRIT.search(debut):
                out.add(v)
    return out


def trier(desk, mid):
    """Éléments à confirmer, en deux listes : (lignes simples, [(ligne, motif)] à décider une par une). Les règles sont celles du serveur, relues à la validation."""
    from . import assertions5689 as A, extraction5689 as X
    rows = desk.db.execute("SELECT * FROM case_assertions5689 WHERE matter=? AND status IN ('proposed','extracted') ORDER BY version_id, CAST(locator AS INTEGER), created", (mid,)).fetchall()
    contredits = set()
    for r in desk.db.execute("SELECT source_assertion,target_assertion FROM assertion_relations5689 WHERE matter=? AND relation='contredit' AND state='ouverte'", (mid,)):
        contredits |= {r[0], r[1]}
    clients, scans, ecrits = X._clients(desk, mid), _sur_scan(desk, rows), _ecrits_de_partie(desk, rows)
    simples, une_a_une = [], []
    for r in rows:
        motif = ('source' if not r['version_id'] or r['source_etat'] != 'a_jour' else 'reserve' if r['kind'] in A.RESERVES_AVOCAT else 'contradiction' if r['id'] in contredits
                 else 'allegation' if r['kind'] == 'allegation' and A.normaliser(r['asserted_by']) not in clients
                 else 'delai' if r['kind'] == 'procedural_event' or (r['date_evenement'] or r['cle_valeur'].startswith('date') or TEMPS.search(r['passage'])) and DELAI.search(r['statement'] + ' ' + r['passage'])
                 else 'auteur' if r['kind'] == 'fact' and r['version_id'] in ecrits and A.normaliser(r['asserted_by']) not in clients
                 else 'scan' if r['id'] in scans else 'reclasser' if r['a_reclasser'] else '')
        if motif:
            une_a_une.append((r, motif))
        else:
            simples.append(r)
    return simples, une_a_une


def valider_groupe(desk, mid, data, acteur, role):
    """Valide d'un geste les lignes simples affichées et cochées. Une ligne changée, disparue ou devenue sensible depuis l'affichage est laissée de côté et comptée."""
    from . import assertions5689 as A
    A.ensure_schema(desk)
    schema(desk)
    A.acces(desk, mid, acteur, role)
    A._peut_valider(desk, acteur, role)
    cle = A._cle(data.get('cle'))
    if data.get('extraits_lus') is not True:
        raise Stop('passage_a_relire')
    demandes = data.get('elements')
    if not isinstance(demandes, list) or not 0 < len(demandes) <= GROUPE_MAX:
        raise Stop('selection_groupee_invalide')
    ident = hashlib.sha256(('groupe132|%s|%s|%s' % (mid, acteur, cle)).encode()).hexdigest()[:32]
    deja = desk.db.execute('SELECT * FROM validations_groupees132 WHERE id=?', (ident,)).fetchone()
    if deja:
        return {'groupe': ident, 'valides': len(json.loads(deja['elements'])), 'laisses': 0}
    simples = {r['id']: r for r in trier(desk, mid)[0]}
    faits, laisses = [], 0
    for x in demandes:
        r = simples.get(str(x.get('id') or '')) if isinstance(x, dict) else None
        if r is None or str(x.get('revision')) != str(r['revision']) or any(f['id'] == r['id'] for f in faits):
            laisses += 1
            continue
        try:
            v = A.decider(desk, r['id'], {'action': 'valider', 'revision': r['revision'], 'cle': '%s-%s' % (ident, r['id'][:16]), 'passage_relu': True, 'motif': 'Validation groupée'}, acteur, role)
        except Stop as ex:
            if str(ex) not in ('version_perimee', 'element_remplace'):
                raise
            laisses += 1
            continue
        faits.append({'id': r['id'], 'revision': v['revision'], 'avant': r['status'], 'controle': r['passage_controle']})
        desk.db.execute('INSERT INTO validations_groupees132 VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET elements=excluded.elements, updated=excluded.updated',
                        (ident, mid, str(acteur)[:200], json.dumps(faits), 'validee', _now(), _now()))
        desk.db.commit()      # après chaque ligne : une coupure laisse un groupe annulable
    if faits:
        desk.audit('validation_groupee132', {'matter': mid, 'groupe': ident, 'valides': len(faits), 'laisses': laisses, 'par': str(acteur)[:80]})
    return {'groupe': ident if faits else '', 'valides': len(faits), 'laisses': laisses}


def annuler_groupe(desk, mid, ident, acteur, role):
    """Remet « à confirmer » les lignes de la validation groupée, sauf celles qui ont changé depuis."""
    from . import assertions5689 as A, memoire5651
    A.ensure_schema(desk)
    schema(desk)
    A.acces(desk, mid, acteur, role)
    A._peut_valider(desk, acteur, role)
    remis, gardes = [], 0
    with A.transaction(desk):
        groupe = desk.db.execute('SELECT * FROM validations_groupees132 WHERE id=? AND matter=?', (str(ident), mid)).fetchone()
        if not groupe:
            raise Stop('groupe_absent')
        if groupe['etat'] == 'annulee':
            return {'remis': 0, 'gardes': 0}
        for f in json.loads(groupe['elements']):
            r = desk.db.execute('SELECT * FROM case_assertions5689 WHERE id=?', (f['id'],)).fetchone()
            if not r or r['status'] != 'validated' or r['revision'] != f['revision']:
                gardes += 1
                continue
            desk.db.execute('UPDATE case_assertions5689 SET status=?, passage_controle=?, revision=revision+1, updated=? WHERE id=?', (f['avant'], f['controle'], _now(), r['id']))
            A._evenement(desk, mid, r['id'], r['revision'], r['revision'] + 1, 'annuler', {'action': 'annuler', 'groupe': groupe['id']}, json.dumps(dict(r), ensure_ascii=False), acteur, 'Validation groupée annulée', None, '')
            remis.append(r['id'])
        desk.db.execute("UPDATE validations_groupees132 SET etat='annulee', updated=? WHERE id=?", (_now(), groupe['id']))
        if remis:
            memoire5651.record_change(desk, mid, 'correction', 'element', groupe['id'], 'annulee', 'Validation groupée annulée : %d élément(s) à confirmer de nouveau' % len(remis), {'auteur': str(acteur)[:80]}, commit=False)
        desk.audit('annulation_groupee132', {'matter': mid, 'groupe': groupe['id'], 'remis': len(remis), 'gardes': gardes, 'par': str(acteur)[:80]})
    A.indexer(desk, remis)
    return {'remis': len(remis), 'gardes': gardes}


def dernier_groupe(desk, mid):
    limite = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    return desk.db.execute("SELECT * FROM validations_groupees132 WHERE matter=? AND etat='validee' AND created>? ORDER BY created DESC LIMIT 1", (mid, limite)).fetchone()


# ------------------------------------------------------------------------------------------------ écran
def _lieu(r):
    return {'pdf_page': 'page %s', 'paragraph': 'paragraphe %s', 'bookmark': 'signet %s'}.get(r['locator_kind'], '%s') % r['locator']


def _source(r, noms, liens):
    nom = e(noms.get(r['version_id'], 'source'))
    href = (liens or {}).get(r['version_id'])
    return '<span class="d89-src">%s, %s</span>' % ('<a href="%s">%s</a>' % (e(href, quote=True), nom) if href else nom, e(_lieu(r)))


def bloc_html(desk, prefix, mid, liens=None):
    """« À valider dans ce dossier » : lignes simples cochées et validées ensemble, puis lignes à décider une par une avec leur motif."""
    from . import assertions5689 as A
    schema(desk)
    simples, une_a_une = trier(desk, mid)
    noms = {r[0]: PurePosixPath(r[1]).name for r in desk.db.execute('SELECT version_id,path FROM source_versions5689 WHERE matter=?', (mid,))}
    lues, total, echecs = avancement(desk, mid)
    etat = '<p class="fc-muted">Lecture automatique des pièces : %d sur %d%s.</p>' % (lues, total, (' ; %d à lire à la main' % echecs) if echecs else '')
    if not active(desk):
        etat = '<p class="fc-muted">Lecture automatique des pièces suspendue par l’administrateur.</p>'
    groupe = dernier_groupe(desk, mid)
    annuler = ''
    if groupe:
        annuler = '<p>Dernière validation groupée : %d ligne(s). <button type="button" class="ax-btn ghost" data-annuler132="%s">Annuler cette validation</button></p>' % (len(json.loads(groupe['elements'])), e(groupe['id'], quote=True))
    corps = ''
    if simples:
        lignes = ''.join('<li class="d89-ligne"><label><input type="checkbox" checked data-element="%s" data-revision="%s"> <strong>%s</strong></label> <span class="fc-muted"><span>%s</span> · <span>selon</span> <span>%s</span></span><blockquote>%s</blockquote>%s</li>' % (
            e(r['id'], quote=True), e(str(r['revision']), quote=True), e(r['statement'][:600]), e(A.KINDS[r['kind']]), e(r['asserted_by']), e(r['passage'][:700]), _source(r, noms, liens)) for r in simples[:AFFICHEES])
        corps += ('<h4>Lignes simples</h4><p class="fc-muted">Relisez chaque extrait, décochez ce qui ne va pas, puis validez le reste en une fois.</p><ul class="fc-list" data-simples132>%s</ul>'
                  '<p><button type="button" class="ax-btn" data-valider132>J’ai lu ces extraits : valider les lignes cochées</button></p>') % lignes
        if len(simples) > AFFICHEES:
            corps += '<p class="fc-muted">%d autre(s) ligne(s) simple(s) après celles-ci.</p>' % (len(simples) - AFFICHEES)
    if une_a_une:
        lignes = ''.join('<li class="d89-ligne"><span class="d89-note">%s</span><blockquote>%s</blockquote><ul class="fc-list">%s</ul></li>' % (e(MOTIFS[m]), e(r['passage'][:700]), A._ligne(A.vue(r), True, liens)) for r, m in une_a_une[:AFFICHEES])
        corps += '<h4>À décider une par une</h4><ul class="fc-list">%s</ul>' % lignes
        if len(une_a_une) > AFFICHEES:
            corps += '<p class="fc-muted">%d autre(s) ligne(s) à décider après celles-ci.</p>' % (len(une_a_une) - AFFICHEES)
    if not corps:
        corps = '<p class="fc-empty">Rien à valider dans ce dossier.</p>'
    return '<div class="d132-valider" data-matter="%s"><h3>À valider dans ce dossier</h3>%s%s%s</div>' % (e(mid, quote=True), etat, annuler, corps)

"""5.6.127 (lot WA, voie 1) : « Importer une discussion WhatsApp » dans un dossier (page ``/dossier/whatsapp``).

L'avocat dépose dans le dossier l'export de WhatsApp (discussion › Plus › Exporter la discussion, « Joindre les médias ») : un ``.zip``,
ou le ``.txt`` seul. AxiorHub, sur son geste :

1. lit l'export (``whatsapp56127``) sans jamais le modifier ; empreinte SHA-256 relevée ;
2. copie les photos, vocaux, vidéos et documents dans un sous-dossier « <nom de l'export> (médias) » à côté de l'export ;
3. dépose la **pièce PDF** « <nom de l'export> - pièce WhatsApp.pdf » (messages datés, auteurs, photos intégrées, empreinte de l'export) ;
4. propose de **transcrire les vocaux sur ce poste** : le navigateur lit l'audio Opus, le convertit en WAV 16 kHz (comme la dictée) et la
   dictée du poste (``dictee56110``, whisper.cpp) le transcrit ; rien ne sort du cabinet ; transcription marquée « automatique, à vérifier » ;
5. « Refaire la pièce avec les transcriptions » dépose une NOUVELLE pièce (jamais d'écrasement) ;
6. « Inscrire au registre des pièces » : sur le numéro choisi par l'avocat (``contentieux_pieces5689.ajouter``), côté cabinet.

Chaque fichier déposé est inscrit au registre des productions (``productions56127``) : jamais relu comme un avis ni comme des écritures.
Droits : ceux du dossier (404 neutre) ; import et transcription : administrateur, avocat, assistant ; inscription au registre des pièces :
administrateur et avocat. Aucun modèle d'IA, aucun envoi.
"""
from datetime import datetime
from html import escape as e
import hashlib
import hmac
import json
import mimetypes
from pathlib import PurePosixPath
import re
import uuid
from urllib.parse import urlencode

from .common import Stop, clean_path, load_matters, under

PAGE = '/dossier/whatsapp'
PREFIXE = 'm56127/whatsapp/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_PIECE = ('administrateur', 'avocat')
MAX_IMPORT = 300_000_000
ROUTES_GET = ('audio',)
ROUTES_POST = ('importer', 'transcrire', 'refaire', 'inscrire')
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')
# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('dossiers', 'discussions_whatsapp_importees', 'whatsapp56127_imports', 'desk.sqlite3', 'matter'),
          ('dossiers', 'transcriptions_des_vocaux_whatsapp', 'whatsapp56127_vocaux', 'desk.sqlite3', ('import_id', 'whatsapp56127_imports', 'id', 'matter')))
EXPORT_EXCLUES = (('whatsapp56127_cles', 'Reçus techniques d’idempotence des imports WhatsApp (aucun contenu du cabinet).'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS whatsapp56127_imports(id TEXT PRIMARY KEY, cle TEXT NOT NULL UNIQUE, matter TEXT NOT NULL, source TEXT NOT NULL,
  source_sha TEXT NOT NULL, titre TEXT NOT NULL, pdf TEXT NOT NULL, medias TEXT NOT NULL DEFAULT '', participants TEXT NOT NULL DEFAULT '[]',
  debut TEXT NOT NULL DEFAULT '', fin TEXT NOT NULL DEFAULT '', messages INTEGER NOT NULL DEFAULT 0, vocaux TEXT NOT NULL DEFAULT '[]',
  piece TEXT NOT NULL DEFAULT '', par TEXT NOT NULL, cree_le TEXT NOT NULL, modifie_le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS whatsapp56127_imports_m ON whatsapp56127_imports(matter, cree_le);
CREATE TABLE IF NOT EXISTS whatsapp56127_vocaux(import_id TEXT NOT NULL, nom TEXT NOT NULL, texte TEXT NOT NULL, par TEXT NOT NULL, le TEXT NOT NULL,
  PRIMARY KEY(import_id, nom));
CREATE TABLE IF NOT EXISTS whatsapp56127_cles(cle TEXT PRIMARY KEY, acteur TEXT NOT NULL, recu TEXT NOT NULL);'''
MESSAGES = {
    'introuvable': 'Dossier ou fichier introuvable.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'export_whatsapp_vide_ou_trop_grand': 'Export vide ou trop volumineux (300 Mo au plus pour l’import).',
    'export_whatsapp_zip_illisible': 'Le fichier .zip est illisible.',
    'export_whatsapp_sans_discussion': 'Le .zip ne contient pas le fichier texte de la discussion : refaites l’export depuis WhatsApp.',
    'export_whatsapp_sans_message': 'Aucun message reconnu dans ce fichier : est-ce bien un export de WhatsApp ?',
    'export_whatsapp_trop_grand': 'Export trop volumineux.', 'version_perimee': 'Le fichier a changé depuis l’affichage : rechargez la page.',
    'transcription_locale_non_configuree': 'La dictée de ce poste n’est pas installée (Paramètres › Dictée) : les vocaux ne peuvent pas être transcrits ici.',
    'vocal_introuvable': 'Ce message vocal n’est pas dans l’export (exporté sans les médias ?).',
    'numero_piece_requis': 'Indiquez le numéro de la pièce.', 'numero_deja_utilise': 'Ce numéro de pièce est déjà utilisé dans ce dossier.',
    'cle_idempotence_requise': 'Requête incomplète : rechargez la page.', 'audio_invalide': 'Audio converti invalide.',
}


def schema(desk):
    desk.db.executescript(SCHEMA)


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code)
    except Exception:   # noqa: BLE001
        return code.replace('_', ' ')


def _acteur(acteur):
    from . import acces5697
    return acces5697.acteur_de(acteur)


def _dossier(desk, a, dossier_id):
    from . import documents5697
    try:
        return documents5697.dossier(desk, a, str(dossier_id or '')[:80])
    except Stop as ex:
        if str(ex) in ('controle_acces_indisponible', 'stockage_injoignable'):
            raise
        raise Stop('introuvable') from None


def _racine(desk, d, chemin):
    """Racine du dossier qui contient ``chemin`` (le dossier peut avoir plusieurs emplacements) ; 404 neutre sinon."""
    m = next((x for x in load_matters(desk.c, unfiltered=True) if x['id'] == d['id']), None) or {}
    racines = [d['path']] + [clean_path(str(p)) for p in (m.get('paths') or []) if str(p).strip()]
    chemin = clean_path(chemin)
    for r in racines:
        if r and under(chemin, r):
            return r, chemin
    raise Stop('introuvable')


def _client(desk):
    from .document_projects import _dav
    return _dav(desk)


def _lire(client, chemin):
    try:
        info = client.stat(chemin)
    except Stop as ex:
        if str(ex) in ('fichier_nextcloud_introuvable', 'http_404', 'chemin_est_un_dossier'):
            raise Stop('introuvable') from None
        raise
    if int(info.get('size') or 0) > MAX_IMPORT:
        raise Stop('export_whatsapp_vide_ou_trop_grand')
    return client.download({**info, 'path': chemin})


def _existe(client, chemin):
    try:
        client.stat(chemin)
        return True
    except Stop as ex:
        if str(ex) in ('fichier_nextcloud_introuvable', 'http_404'):
            return False
        raise


def _chemin_libre(client, dossier, base, ext):
    base = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', base).strip(' .')[:150] or 'Pièce WhatsApp'
    for n in range(1, 50):
        chemin = clean_path('%s/%s%s%s' % (dossier, base, '' if n == 1 else ' (%d)' % n, ext))
        if not _existe(client, chemin):
            return chemin
    raise Stop('nom_fichier_indisponible')


def _cle(desk, compte, data):
    cle = str(data.get('cle') or '')
    if not CLE.match(cle):
        raise Stop('cle_idempotence_requise')
    row = desk.db.execute('SELECT * FROM whatsapp56127_cles WHERE cle=?', (cle,)).fetchone()
    if row:
        if row['acteur'] != compte:
            raise Stop('cle_reutilisee')
        return cle, json.loads(row['recu'])
    return cle, None


def _noter_cle(desk, cle, compte, recu):
    desk.db.execute('INSERT OR REPLACE INTO whatsapp56127_cles(cle,acteur,recu) VALUES(?,?,?)', (cle, compte, json.dumps(recu, ensure_ascii=False, default=str)))
    desk.db.commit()


def exports(desk, dossier_id):
    """Fichiers .zip et .txt du dossier (classement du dossier, lecture seule)."""
    try:
        if desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='d51_documents'").fetchone() is None:
            return []
        rows = desk.db.execute("SELECT path, name FROM d51_documents WHERE matter=? AND (lower(name) LIKE '%.zip' OR lower(name) LIKE '%.txt') "
                               "ORDER BY (lower(name) LIKE '%whatsapp%') DESC, name LIMIT 300", (dossier_id,)).fetchall()
        return [(r[0], r[1]) for r in rows]
    except Exception:   # noqa: BLE001
        return []


def _deposer(desk, client, chemin, raw, matter, nature):
    from . import productions56127
    client.put_file(chemin, raw, mimetypes.guess_type(chemin)[0] or 'application/octet-stream')
    productions56127.enregistrer(desk, chemin, raw, matter, nature)


def _transcriptions(desk, import_id):
    return {r['nom']: r['texte'] for r in desk.db.execute('SELECT nom, texte FROM whatsapp56127_vocaux WHERE import_id=?', (import_id,))}


def importer(desk, acteur, data):
    """Import d'un export du dossier (``d``, ``p``, ``empreinte`` lue à l'affichage, ``titre`` facultatif, ``cle``)."""
    from . import whatsapp56127 as W
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    cle, deja = _cle(desk, a.compte, data)
    if deja:
        return dict(deja, rejoue=True)
    d = _dossier(desk, a, data.get('d'))
    racine, source = _racine(desk, d, str(data.get('p') or ''))
    if PurePosixPath(source).suffix.lower() not in ('.zip', '.txt'):
        raise Stop('introuvable')
    client = _client(desk)
    raw = _lire(client, source)
    sha = hashlib.sha256(raw).hexdigest()
    if data.get('empreinte') and str(data['empreinte']) != sha:
        raise Stop('version_perimee')
    export = W.lire_export(PurePosixPath(source).name, raw)
    export['nom'] = PurePosixPath(source).name
    discussion = W.analyser(export['texte'], export['medias'])
    if not discussion['messages']:
        raise Stop('export_whatsapp_sans_message')
    stem = PurePosixPath(source).stem
    parent = str(PurePosixPath(source).parent)
    titre = str(data.get('titre') or '').strip()[:200] or ('Échanges WhatsApp — ' + ', '.join(discussion['participants'][:4]))
    vocaux = []
    if export['medias']:
        dossier_medias = clean_path('%s/%s (médias)' % (parent, stem))
        if hasattr(client, 'ensure_folder'):
            client.ensure_folder(dossier_medias, racine)
        for nom, contenu in sorted(export['medias'].items()):
            chemin = clean_path('%s/%s' % (dossier_medias, re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', nom)))
            if not _existe(client, chemin):
                _deposer(desk, client, chemin, contenu, d['id'], 'media_whatsapp')
            if W.nature_media(nom) in ('vocal', 'audio'):
                vocaux.append({'nom': nom, 'chemin': chemin, 'sha256': hashlib.sha256(contenu).hexdigest()})
    else:
        dossier_medias = ''
    ident = uuid.uuid4().hex[:20]
    pdf_chemin = _chemin_libre(client, parent, '%s - pièce WhatsApp' % stem, '.pdf')
    _deposer(desk, client, pdf_chemin, W.pdf(discussion, export, titre), d['id'], 'piece_whatsapp')
    maintenant = desk.now()
    desk.db.execute('INSERT INTO whatsapp56127_imports(id,cle,matter,source,source_sha,titre,pdf,medias,participants,debut,fin,messages,vocaux,par,cree_le,'
                    'modifie_le) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, cle, d['id'], source, sha, titre, pdf_chemin, dossier_medias, json.dumps(discussion['participants'], ensure_ascii=False),
                     discussion['debut'].isoformat(), discussion['fin'].isoformat(), len(discussion['messages']), json.dumps(vocaux, ensure_ascii=False),
                     a.compte, maintenant, maintenant))
    desk.db.commit()
    desk.audit('whatsapp56127_import', {'dossier': d['id'], 'messages': len(discussion['messages']), 'medias': len(export['medias']), 'vocaux': len(vocaux)})
    recu = {'ok': True, 'id': ident, 'pdf': pdf_chemin, 'medias': dossier_medias, 'messages': len(discussion['messages']), 'vocaux': len(vocaux),
            'message': 'Discussion importée : %d message(s), %d média(s) copié(s), pièce PDF « %s » déposée. L’export d’origine est inchangé.' % (
                len(discussion['messages']), len(export['medias']), PurePosixPath(pdf_chemin).name)}
    _noter_cle(desk, cle, a.compte, recu)
    return recu


def _import(desk, a, import_id):
    schema(desk)
    row = desk.db.execute('SELECT * FROM whatsapp56127_imports WHERE id=?', (str(import_id or '')[:40],)).fetchone()
    if row is None:
        raise Stop('introuvable')
    _dossier(desk, a, row['matter'])           # droits du dossier relus
    return dict(row)


def _vocal(row, nom):
    v = next((x for x in json.loads(row['vocaux'] or '[]') if x['nom'] == nom), None)
    if v is None:
        raise Stop('vocal_introuvable')
    return v


def audio(desk, acteur, import_id, nom):
    """Octets du vocal (copie du dossier), pour que le navigateur le convertisse en WAV ; empreinte contrôlée."""
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    row = _import(desk, a, import_id)
    v = _vocal(row, str(nom or ''))
    raw = _lire(_client(desk), v['chemin'])
    if hashlib.sha256(raw).hexdigest() != v['sha256']:
        raise Stop('version_perimee')
    return raw


def transcrire(desk, acteur, import_id, nom, wav):
    """WAV 16 kHz du vocal → texte par la dictée du poste ; enregistré (« automatique, à vérifier »)."""
    from . import dictee56110
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    row = _import(desk, a, import_id)
    _vocal(row, str(nom or ''))
    if not dictee56110.active(desk.c):
        raise Stop('transcription_locale_non_configuree')
    if not wav or len(wav) > dictee56110.MAX_OCTETS:
        raise Stop('audio_invalide')
    texte = dictee56110.transcrire(desk.c, wav)
    desk.db.execute('INSERT OR REPLACE INTO whatsapp56127_vocaux(import_id,nom,texte,par,le) VALUES(?,?,?,?,?)', (row['id'], nom, texte, a.compte, desk.now()))
    desk.db.commit()
    return {'ok': True, 'nom': nom, 'texte': texte, 'message': 'Vocal transcrit (automatique, à vérifier).' if texte else 'Aucune parole reconnue dans ce vocal.'}


def refaire(desk, acteur, data):
    """Nouvelle pièce avec les transcriptions (jamais d'écrasement de la précédente)."""
    from . import whatsapp56127 as W
    a = _acteur(acteur)
    if a.role not in ROLES:
        raise Stop('role_insuffisant')
    cle, deja = _cle(desk, a.compte, data)
    if deja:
        return dict(deja, rejoue=True)
    row = _import(desk, a, data.get('import'))
    client = _client(desk)
    raw = _lire(client, row['source'])
    if hashlib.sha256(raw).hexdigest() != row['source_sha']:
        raise Stop('version_perimee')
    export = W.lire_export(PurePosixPath(row['source']).name, raw)
    export['nom'] = PurePosixPath(row['source']).name
    discussion = W.analyser(export['texte'], export['medias'])
    parent, stem = str(PurePosixPath(row['source']).parent), PurePosixPath(row['source']).stem
    chemin = _chemin_libre(client, parent, '%s - pièce WhatsApp (avec transcriptions)' % stem, '.pdf')
    _deposer(desk, client, chemin, W.pdf(discussion, export, row['titre'], _transcriptions(desk, row['id'])), row['matter'], 'piece_whatsapp')
    desk.db.execute('UPDATE whatsapp56127_imports SET pdf=?, modifie_le=? WHERE id=?', (chemin, desk.now(), row['id']))
    desk.db.commit()
    recu = {'ok': True, 'pdf': chemin, 'message': 'Nouvelle pièce déposée : « %s ». La précédente est conservée.' % PurePosixPath(chemin).name}
    _noter_cle(desk, cle, a.compte, recu)
    return recu


def inscrire(desk, acteur, data):
    """Inscrit la pièce PDF au registre des pièces du dossier, côté cabinet, sous le numéro choisi par l'avocat."""
    from . import contentieux_pieces5689
    a = _acteur(acteur)
    if a.role not in ROLES_PIECE:
        raise Stop('role_insuffisant')
    row = _import(desk, a, data.get('import'))
    numero = str(data.get('numero') or '').strip()
    if not numero:
        raise Stop('numero_piece_requis')
    piece = contentieux_pieces5689.ajouter(desk, row['matter'], {'cle': str(data.get('cle') or ''), 'cote': 'cabinet', 'numero': numero,
                                                                 'titre': row['titre'], 'path': row['pdf'], 'partie': ''}, a.compte, a.role)
    desk.db.execute('UPDATE whatsapp56127_imports SET piece=?, modifie_le=? WHERE id=?', (numero, desk.now(), row['id']))
    desk.db.commit()
    return {'ok': True, 'piece': piece, 'message': 'Pièce n° %s inscrite au registre des pièces du dossier.' % numero}


# ------------------------------------------------------------------------------------------------ page
AIDE = ('<details class="wa127-aide"><summary>Comment exporter une discussion WhatsApp</summary><ul>'
        '<li><strong>Android</strong> : ouvrez la discussion › ⋮ › Plus › <em>Exporter la discussion</em> › <em>Inclure les médias</em>, puis '
        'enregistrez le fichier .zip dans le dossier du client (Nextcloud, ou le dossier du poste).</li>'
        '<li><strong>iPhone</strong> : ouvrez la discussion › touchez le nom du contact ou du groupe › <em>Exporter la discussion</em> › '
        '<em>Joindre les médias</em>, puis enregistrez le .zip dans le dossier du client (app Fichiers).</li>'
        '<li>Sans les médias, seul le texte est importé : les photos et vocaux apparaissent comme « non inclus dans l’export ».</li>'
        '<li>Rien ne part chez Meta ni ailleurs : l’export est lu sur ce serveur ou ce poste, et les vocaux sont transcrits par la dictée du '
        'poste.</li></ul></details>')


def _date_fr(iso):
    try:
        return datetime.fromisoformat(str(iso)).strftime('%d/%m/%Y %H:%M')
    except ValueError:
        return str(iso)[:16]


def page_html(desk, a, prefix, args):
    from . import dictee56110
    schema(desk)
    d = _dossier(desk, a, args.get('d'))
    lignes = ''.join(
        '<li><span>%s</span> <form class="wa127-import" data-wa127-importer data-d="%s" data-p="%s">'
        '<input type="text" name="titre" maxlength="200" placeholder="Intitulé de la pièce (facultatif)">'
        '<button type="submit" class="ax-btn">Importer</button></form></li>' % (e(nom), e(d['id'], quote=True), e(chemin, quote=True))
        for chemin, nom in exports(desk, d['id'])) or '<li class="ax-muted">Aucun fichier .zip ni .txt dans ce dossier : déposez-y l’export de WhatsApp.</li>'
    dictee = dictee56110.active(desk.c)
    faits = ''
    for r in desk.db.execute('SELECT * FROM whatsapp56127_imports WHERE matter=? ORDER BY cree_le DESC LIMIT 50', (d['id'],)):
        r = dict(r)
        trans = _transcriptions(desk, r['id'])
        vocaux = json.loads(r['vocaux'] or '[]')
        lien_pdf = prefix + '/dossier/fichier?' + urlencode({'matter': r['matter'], 'path': r['pdf']})
        items_vocaux = ''.join(
            '<li data-wa127-vocal data-import="%s" data-nom="%s"><span>%s</span> %s</li>' % (
                e(r['id'], quote=True), e(v['nom'], quote=True), e(v['nom']),
                ('<q>%s</q> <small>(automatique, à vérifier)</small>' % e(trans[v['nom']])) if trans.get(v['nom']) else
                ('<button type="button" class="ax-btn ghost" data-wa127-transcrire>Transcrire sur ce poste</button>' if dictee else
                 '<small>non transcrit (dictée du poste non installée)</small>')) for v in vocaux)
        piece = ('<p>Inscrite au registre des pièces : <strong>n° %s</strong></p>' % e(r['piece'])) if r['piece'] else (
            '<form data-wa127-inscrire data-import="%s"><label>Inscrire au registre des pièces, n° <input name="numero" maxlength="30" size="6" required></label> '
            '<button type="submit" class="ax-btn ghost">Inscrire</button></form>' % e(r['id'], quote=True)) if a.role in ROLES_PIECE else ''
        faits += ('<article class="ax-card wa127-fait"><h3>%s</h3><p>%s · du %s au %s · %d message(s)</p>'
                  '<p><a class="ax-btn ghost" href="%s" target="_blank" rel="noopener">Ouvrir la pièce PDF</a> <small>%s</small></p>%s%s%s</article>') % (
            e(r['titre']), e(', '.join(json.loads(r['participants'] or '[]'))), e(_date_fr(r['debut'])), e(_date_fr(r['fin'])),
            r['messages'], e(lien_pdf, quote=True), e(PurePosixPath(r['pdf']).name),
            ('<h4>Messages vocaux</h4><ul class="wa127-vocaux">%s</ul>' % items_vocaux) if vocaux else '',
            ('<p><button type="button" class="ax-btn ghost" data-wa127-refaire data-import="%s">Refaire la pièce avec les transcriptions</button></p>' % e(r['id'], quote=True))
            if trans else '', piece)
    return ('<div class="wa127" data-wa127 data-prefix="%s"><p><a href="%s">← Retour au dossier</a></p><h1>Discussion WhatsApp — %s</h1>'
            '<p>Importez une discussion exportée de WhatsApp : messages datés, photos, vocaux transcrits sur ce poste, pièce PDF présentable avec '
            'l’empreinte de l’export. L’export d’origine n’est jamais modifié.</p>%s<h2>Exports présents dans le dossier</h2><ul class="wa127-exports">%s</ul>'
            '<p class="wa127-statut" role="status" data-wa127-statut></p><h2>Discussions importées</h2>%s</div>') % (
        e(prefix, quote=True), e(prefix + '/dossier?' + urlencode({'id': d['id']}), quote=True), e(d['libelle']), AIDE, lignes,
        faits or '<p class="ax-muted">Aucune discussion importée dans ce dossier.</p>')


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    head = '<script defer src="%s/static/v56127-whatsapp.js"></script>' % e(prefix, quote=True)
    try:
        try:
            if role not in ROLES:
                raise Stop('introuvable')
            corps = page_html(desk, _acteur((owner, role)), prefix, args)
            out = page_out(shell('Discussion WhatsApp', corps, prefix, auth['csrf'], '/dossiers', head))
        except Stop as ex:
            code = str(ex).split(':')[0]
            out = page_out(shell('Discussion WhatsApp', '<div class="wa127"><p class="notice">%s</p><p><a class="ax-btn ghost" href="%s">Retour aux dossiers</a></p></div>' % (
                e(message(code)), e(prefix + '/dossiers', quote=True)), prefix, auth['csrf'], '/dossiers'))
            out['status'] = '404 Not Found' if code == 'introuvable' else '400 Bad Request'
        out.setdefault('headers', []).append(('Cache-Control', 'private, no-store'))
        return out
    finally:
        try:
            desk.db.close()
        except Exception:   # noqa: BLE001
            pass


def lien(prefix, dossier_id):
    return prefix + PAGE + '?' + urlencode({'d': dossier_id})


# ------------------------------------------------------------------------------------------------ API
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    return route in (ROUTES_GET if method in ('GET', 'HEAD') else ROUTES_POST if method == 'POST' else ())


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'version_perimee': '409 Conflict', 'cle_reutilisee': '409 Conflict',
           'numero_deja_utilise': '409 Conflict', 'origine_ou_csrf_refuse': '403 Forbidden'}


def _wav(env, auth):
    """Corps WAV brut (comme la dictée) : origine et jeton contrôlés, taille bornée."""
    from . import dictee56110
    if env.get('HTTP_ORIGIN') != auth['origin'] or not hmac.compare_digest(env.get('HTTP_X_CSRF_TOKEN', ''), auth['csrf']):
        raise Stop('origine_ou_csrf_refuse')
    if env.get('CONTENT_TYPE', '').split(';')[0] != 'audio/wav':
        raise Stop('audio_invalide')
    longueur = int(env.get('CONTENT_LENGTH', '0') or 0)
    if not 44 < longueur <= dictee56110.MAX_OCTETS:
        raise Stop('audio_invalide')
    return env['wsgi.input'].read(longueur)


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('introuvable')
        acteur = (owner, role)
        if route == 'audio':
            raw = audio(desk, acteur, args.get('import'), args.get('nom'))
            return {'status': '200 OK', 'kind': 'application/octet-stream', 'body': raw, 'headers': [('Cache-Control', 'private, no-store'),
                                                                                                     ('X-Content-Type-Options', 'nosniff')]}
        if route == 'transcrire':
            return _out(transcrire(desk, acteur, args.get('import'), str(args.get('nom') or ''), _wav(env, auth)))
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'importer':
            return _out(importer(desk, acteur, data))
        if route == 'refaire':
            return _out(refaire(desk, acteur, data))
        return _out(inscrire(desk, acteur, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request'))

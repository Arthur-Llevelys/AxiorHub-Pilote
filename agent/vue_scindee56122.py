"""5.6.122 (lot RW2, cahier 5.6.122 « Rédiger à deux sur le document Word ») : vue scindée, sans serveur de documents.

Instructions à gauche, document à droite (aperçu des paragraphes, révisions de l'IA visibles : texte inséré souligné, texte supprimé barré,
commentaires) ; même préparation des propositions que dans l'éditeur intégré (``instruction56122`` : contrôle daté des CGV, clauses du
cabinet sans modèle, sinon le modèle vérifié par le logiciel). Chaque proposition est appliquée ou rejetée une à une ; une proposition
appliquée est écrite dans le fichier en MODIFICATION SUIVIE (``docx_suivi56122`` : révisions Word acceptables ou refusables dans Word,
LibreOffice, OnlyOffice ou Collabora). « Annuler la dernière modification » rétablit la version précédente de la copie de travail.

- Accès : page ``/documents/edit?vue=scindee&path=…`` (mêmes droits que l'éditeur), API ``m56122/scinde/*`` ; dossier du document déduit
  de son emplacement ; dossier réservé : refus ; une session de travail n'est visible que de la personne qui l'a ouverte.
- La copie de travail est gardée dans la base locale ; **l'original n'est jamais remplacé** : « Enregistrer une nouvelle version » écrit
  un NOUVEAU fichier à côté (« … (révisé AAAAMMJJ-HHMM).docx », création exclusive), relu et comparé par empreinte.
- Export : Word (copie de travail) ; PDF par LibreOffice quand il est installé (sinon dit comme tel).
- Journal d'audit : ni l'instruction, ni le texte du document.
"""
from html import escape as e
import hashlib
import json
import re
from pathlib import PurePosixPath
import time
import uuid

from .common import Stop

PREFIXE = 'm56122/scinde/'
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES_GET = ('vue', 'exporter', 'pieces', 'alertes')
ROUTES_POST = ('ouvrir', 'demander', 'decider', 'annuler', 'enregistrer', 'confronter', 'corriger', 'vu')
VERSIONS_GARDEES = 20
SCHEMA = '''
CREATE TABLE IF NOT EXISTS vs56122_sessions(id TEXT PRIMARY KEY, owner TEXT NOT NULL, path TEXT NOT NULL, matter TEXT NOT NULL DEFAULT '', source_sha TEXT NOT NULL,
    docx BLOB NOT NULL, version INTEGER NOT NULL DEFAULT 0, enregistre TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vs56122_versions(session TEXT NOT NULL, version INTEGER NOT NULL, docx BLOB NOT NULL, created TEXT NOT NULL, PRIMARY KEY(session, version));
CREATE TABLE IF NOT EXISTS vs56122_demandes(id TEXT PRIMARY KEY, session TEXT NOT NULL, instruction TEXT NOT NULL, voie TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL,
    resultat TEXT NOT NULL DEFAULT '{}', version INTEGER NOT NULL, created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vs56122_propositions(id TEXT PRIMARY KEY, session TEXT NOT NULL, demande TEXT NOT NULL, operations TEXT NOT NULL, raison TEXT NOT NULL DEFAULT '',
    etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '', created TEXT NOT NULL, updated TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vs56122_rejets(session TEXT NOT NULL, sha TEXT NOT NULL, PRIMARY KEY(session, sha));
'''
from . import suivi_pieces56122 as suivi
SCHEMA += suivi.SCHEMA
EXPORT = ()
EXPORT_EXCLUES = (('vs56122_suivi', 'empreintes temporaires de la liste de reprise Word, propres au compte'),
                  ('vs56122_sessions', 'copies de travail temporaires d’un document du dossier (la version enregistrée est un fichier du dossier)'),
                  ('vs56122_versions', 'états précédents d’une copie de travail, pour « Annuler la dernière modification »'),
                  ('vs56122_demandes', 'instructions de travail d’une session de la vue scindée (le résultat est dans le document du dossier)'),
                  ('vs56122_propositions', 'propositions d’une session de la vue scindée (appliquées : révisions du document ; sinon sans effet)'),
                  ('vs56122_rejets', 'empreintes des propositions rejetées, pour ne pas les reproposer'))
MESSAGES = {
    'document_word_requis': 'La vue scindée ouvre les documents Word (.docx).', 'document_word_illisible': 'Ce fichier Word est illisible.',
    'document_word_trop_volumineux': 'Document trop volumineux pour la vue scindée (15 Mo au plus).', 'session_introuvable': 'Session de travail introuvable.',
    'proposition_introuvable': 'Proposition introuvable.', 'proposition_deja_traitee': 'Cette proposition a déjà été traitée.',
    'texte_change': 'Le paragraphe visé a changé depuis la proposition : elle n’est pas appliquée. Relancez l’instruction.',
    'ancre_absente': 'Le paragraphe visé n’existe plus : la proposition n’est pas appliquée.',
    'paragraphe_complexe': 'Ce paragraphe contient un lien, un champ ou une révision : remplacez le texte vous-même ; la proposition peut être ajoutée en commentaire.',
    'rien_a_annuler': 'Aucune modification à annuler.', 'pdf_indisponible': 'Export PDF indisponible : LibreOffice n’est pas installé sur ce serveur. Exportez en Word.',
    'instruction_document_vide': 'Écrivez votre instruction.', 'instruction_document_trop_longue': 'Instruction trop longue (2 000 caractères au plus).',
    'dossier_reserve': 'Ce document appartient à un dossier qui vous est réservé.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
    'route_inconnue': 'Action inconnue.'}
STATUTS = {'role_insuffisant': '403 Forbidden', 'dossier_reserve': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'session_introuvable': '404 Not Found',
           'proposition_introuvable': '404 Not Found', 'route_inconnue': '404 Not Found', 'texte_change': '409 Conflict', 'proposition_deja_traitee': '409 Conflict'}


def schema(desk):
    desk.db.executescript(SCHEMA)


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else str(data).encode('utf-8')).hexdigest()


def _client(desk, client=None):
    if client is not None:
        return client
    from .office440 import dav_client
    return dav_client(desk)


def _verifier_acces(desk, owner, role, path):
    from .membres5650 import hidden_for
    from .office440 import matter_of
    from .web440 import allowed_path
    path = allowed_path(desk, path)
    if PurePosixPath(path).suffix.lower() != '.docx':
        raise Stop('document_word_requis')
    matter = matter_of(desk, path)
    if matter and matter in hidden_for(desk.c['state_dir'], owner, role):
        raise Stop('dossier_reserve')
    return path, matter


def ouvrir(desk, acteur, path, client=None):
    """Copie de travail du document (lu sur le serveur de fichiers) ; une session par ouverture."""
    from . import docx_suivi56122 as D
    owner, role = acteur
    schema(desk)
    path, matter = _verifier_acces(desk, owner, role, path)
    c = _client(desk, client)
    raw = c.download(c.stat(path))
    D.lire(raw)
    sid = uuid.uuid4().hex
    now = desk.now()
    desk.db.execute('INSERT INTO vs56122_sessions(id,owner,path,matter,source_sha,docx,version,created,updated) VALUES(?,?,?,?,?,?,0,?,?)',
                    (sid, str(owner), path, matter, _sha(raw), raw, now, now))
    desk.db.commit()
    desk.audit('vue_scindee56122_ouverte', {'session': sid, 'matter': matter})
    actif = suivi.observer(desk, sid, acteur)
    return {'id': sid, 'suivi_pieces': actif}


def _session(desk, sid, owner):
    schema(desk)
    row = desk.db.execute('SELECT * FROM vs56122_sessions WHERE id=? AND owner=?', (str(sid or ''), str(owner))).fetchone()
    if not row:
        raise Stop('session_introuvable')
    return row


def vue(desk, sid, owner):
    from . import docx_suivi56122 as D
    s = _session(desk, sid, owner)
    demandes = [dict(r) for r in desk.db.execute('SELECT id, instruction, voie, etat, resultat, created FROM vs56122_demandes WHERE session=? ORDER BY created DESC, rowid DESC LIMIT 10', (s['id'],))]
    for d in demandes:
        d['resultat'] = json.loads(d['resultat'] or '{}')
    props = []
    for r in desk.db.execute('SELECT * FROM vs56122_propositions WHERE session=? ORDER BY created, rowid', (s['id'],)):
        ops = json.loads(r['operations'])
        props.append({'id': r['id'], 'demande': r['demande'], 'etat': r['etat'], 'motif': r['motif'], 'raison': r['raison'],
                      'operations': [{'action': o['action'], 'bloc': o['block_id'], 'avant': o['expected'], 'apres': o['replacement']} for o in ops]})
    return {'id': s['id'], 'nom': PurePosixPath(s['path']).name, 'chemin': s['path'], 'version': s['version'], 'enregistre': s['enregistre'],
            'modifie': _sha(s['docx']) != s['source_sha'], 'apercu': D.apercu(s['docx']), 'demandes': demandes, 'propositions': props,
            'annulable': bool(desk.db.execute('SELECT 1 FROM vs56122_versions WHERE session=?', (s['id'],)).fetchone())}


def _rejete(desk, sid):
    return lambda texte: bool(desk.db.execute('SELECT 1 FROM vs56122_rejets WHERE session=? AND sha=?', (sid, _sha(texte))).fetchone())


def _enregistrer_props(desk, s, did, props):
    now = desk.now()
    for ops, raison in props:
        desk.db.execute('INSERT INTO vs56122_propositions(id,session,demande,operations,raison,etat,created,updated) VALUES(?,?,?,?,?,?,?,?)',
                        (uuid.uuid4().hex, s['id'], did, json.dumps(ops, ensure_ascii=False), raison[:500], 'proposee', now, now))


def demander(desk, sid, owner, instruction, lancer=True):
    """Instruction de l'avocat : propositions aussitôt (contrôle, bibliothèque) ou par un travail de fond (modèle)."""
    from . import docx_suivi56122 as D, instruction56122 as I
    import re
    s = _session(desk, sid, owner)
    texte = re.sub(r'\s+', ' ', str(instruction or '')).strip()
    if len(texte) < 3:
        raise Stop('instruction_document_vide')
    if len(texte) > I.INSTRUCTION_MAX:
        raise Stop('instruction_document_trop_longue')
    did = uuid.uuid4().hex
    now = desk.now()
    blocs = D.blocs(s['docx'])
    fait = I.propositions_sans_modele(texte, blocs)
    if fait is not None:
        voie, resultat, props = fait
        desk.db.execute('INSERT INTO vs56122_demandes VALUES(?,?,?,?,?,?,?,?,?)', (did, s['id'], texte, voie, 'pret', json.dumps(resultat, ensure_ascii=False),
                                                                                  s['version'], now, now))
        _enregistrer_props(desk, s, did, props)
        desk.db.commit()
        desk.audit('vue_scindee56122_demande', {'session': s['id'], 'voie': voie, 'propositions': len(props)})
        return {'demande': did, 'etat': 'pret', 'voie': voie, 'message': resultat['summary']}
    desk.db.execute('INSERT INTO vs56122_demandes VALUES(?,?,?,?,?,?,?,?,?)', (did, s['id'], texte, 'modele', 'en_cours', '{}', s['version'], now, now))
    desk.db.commit()
    if lancer:
        desk.enqueue('vue_scindee56122', {'demande': did})
    desk.audit('vue_scindee56122_demande', {'session': s['id'], 'voie': 'modele'})
    return {'demande': did, 'etat': 'en_cours', 'voie': 'modele', 'message': 'Instruction transmise à l’IA : les propositions s’afficheront à gauche.'}


def executer(desk, args, model=None):
    """Travail de fond ``vue_scindee56122`` : la voie « modèle » (local par défaut, réglages du cabinet)."""
    from . import docx_suivi56122 as D, instruction56122 as I
    schema(desk)
    d = desk.db.execute('SELECT * FROM vs56122_demandes WHERE id=?', (str(args.get('demande') or ''),)).fetchone()
    if not d or d['etat'] != 'en_cours':
        return {'etat': d['etat'] if d else 'absente'}
    s = desk.db.execute('SELECT * FROM vs56122_sessions WHERE id=?', (d['session'],)).fetchone()
    try:
        if model is None:
            from .docrequest520 import _model
            model = _model(desk, s['matter'])
        blocs = D.blocs(s['docx'])
        resume, props, refusees = I.propositions_du_modele(d['instruction'], blocs, model, _rejete(desk, s['id']), I.refus135(desk, blocs, s['matter']))
        etat = 'partiel' if refusees else 'pret'
    except Exception as ex:   # noqa: BLE001 — modèle absent, pause, délai, réponse illisible : état honnête, rien n'est proposé
        resume, props, etat = I.echec_modele(ex), [], 'echec'
    courant = desk.db.execute('SELECT version FROM vs56122_sessions WHERE id=?', (s['id'],)).fetchone()['version']
    if etat != 'echec' and courant != d['version']:
        resume += ' Le document a changé pendant la préparation : chaque proposition sera relue au moment de l’appliquer.'
    desk.db.execute('UPDATE vs56122_demandes SET etat=?, resultat=?, updated=? WHERE id=?',
                    (etat, json.dumps({'summary': resume, 'impacts': [], 'limites': []}, ensure_ascii=False), desk.now(), d['id']))
    _enregistrer_props(desk, s, d['id'], props)
    desk.db.commit()
    desk.audit('vue_scindee56122_modele', {'session': s['id'], 'etat': etat, 'propositions': len(props)})
    return {'etat': etat, 'propositions': len(props)}


def decider(desk, sid, owner, pid, decision):
    """Appliquer (révision Word écrite dans la copie de travail) ou rejeter (texte mémorisé pour ne pas être reproposé)."""
    s = _session(desk, sid, owner)
    return _decider(desk, s, pid, decision)


def _decider(desk, s, pid, decision, auteur=None):
    """Réutilisé par la correction manuelle, après vérification de la copie de travail."""
    from . import docx_suivi56122 as D
    p = desk.db.execute('SELECT * FROM vs56122_propositions WHERE id=? AND session=?', (str(pid or ''), s['id'])).fetchone()
    if not p:
        raise Stop('proposition_introuvable')
    if p['etat'] != 'proposee':
        raise Stop('proposition_deja_traitee')
    ops = json.loads(p['operations'])
    now = desk.now()
    if decision == 'rejeter':
        for o in ops:
            desk.db.execute('INSERT OR IGNORE INTO vs56122_rejets VALUES(?,?)', (s['id'], _sha(o['replacement'])))
        desk.db.execute("UPDATE vs56122_propositions SET etat='rejetee', updated=? WHERE id=?", (now, p['id']))
        desk.db.commit()
        return {'message': 'Proposition rejetée : elle ne sera pas reproposée.'}
    if decision != 'appliquer':
        raise Stop('route_inconnue')
    try:
        nouveau = D.appliquer(s['docx'], ops, auteur=auteur or D.AUTEUR)
    except Stop as ex:
        desk.db.execute("UPDATE vs56122_propositions SET etat='perimee', motif=?, updated=? WHERE id=?", (str(ex), now, p['id']))
        desk.db.commit()
        raise
    # L’ancienne copie ne peut plus gagner une course contre une révision déjà validée.
    if not desk.db.execute('UPDATE vs56122_sessions SET updated=updated WHERE id=? AND version=? AND docx=?',
                           (s['id'], s['version'], s['docx'])).rowcount or not desk.db.execute(
            "SELECT 1 FROM vs56122_propositions WHERE id=? AND etat='proposee'", (p['id'],)).fetchone():
        desk.db.rollback()
        raise Stop('texte_change')
    desk.db.execute('INSERT OR REPLACE INTO vs56122_versions VALUES(?,?,?,?)', (s['id'], s['version'], s['docx'], now))
    desk.db.execute('DELETE FROM vs56122_versions WHERE session=? AND version<=?', (s['id'], s['version'] - VERSIONS_GARDEES))
    desk.db.execute('UPDATE vs56122_sessions SET docx=?, version=version+1, enregistre=\'\', updated=? WHERE id=?', (nouveau, now, s['id']))
    desk.db.execute("UPDATE vs56122_propositions SET etat='appliquee', updated=? WHERE id=?", (now, p['id']))
    desk.db.commit()
    desk.audit('vue_scindee56122_appliquee', {'session': s['id'], 'operations': len(ops)})
    if D.suivi_active(nouveau):   # 5.6.123 : le suivi reste actif pour la frappe suivante dans Word
        message = 'Modification écrite en suivi des modifications. Le suivi reste activé pour vos prochaines modifications dans Word.'
    else:
        message = ('Modification écrite en suivi des modifications. Ce document est protégé ou ses réglages sont inhabituels : '
                   'activez vous-même le suivi dans Word (Révision › Suivi des modifications) avant de continuer.')
    return {'message': message, 'version': s['version'] + 1}


def annuler(desk, sid, owner):
    """Rétablit la copie de travail d'avant la dernière proposition appliquée."""
    s = _session(desk, sid, owner)
    v = desk.db.execute('SELECT * FROM vs56122_versions WHERE session=? ORDER BY version DESC LIMIT 1', (s['id'],)).fetchone()
    if not v:
        raise Stop('rien_a_annuler')
    now = desk.now()
    derniere = desk.db.execute("SELECT id FROM vs56122_propositions WHERE session=? AND etat='appliquee' ORDER BY updated DESC, rowid DESC LIMIT 1", (s['id'],)).fetchone()
    desk.db.execute('UPDATE vs56122_sessions SET docx=?, version=?, enregistre=\'\', updated=? WHERE id=?', (v['docx'], v['version'], now, s['id']))
    desk.db.execute('DELETE FROM vs56122_versions WHERE session=? AND version>=?', (s['id'], v['version']))
    if derniere:
        desk.db.execute("UPDATE vs56122_propositions SET etat='annulee', updated=? WHERE id=?", (now, derniere['id']))
    desk.db.commit()
    return {'message': 'Dernière modification annulée.', 'version': v['version']}


def enregistrer(desk, sid, owner, client=None):
    """Nouvelle version à côté de l'original (création exclusive), relue et comparée par empreinte ; l'original n'est jamais remplacé."""
    s = _session(desk, sid, owner)
    c = _client(desk, client)
    p = PurePosixPath(s['path'])
    stamp = time.strftime('%Y%m%d-%H%M')
    chemin = ''
    for n in range(20):
        chemin = str(p.with_name('%s (révisé %s%s)%s' % (p.stem, stamp, '' if n == 0 else '-%d' % n, p.suffix)))
        try:
            c.put_file(chemin, s['docx'], 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
            break
        except Stop as ex:
            if str(ex) != 'http_412' or n == 19:
                raise
    relu = c.download(c.stat(chemin))
    if _sha(relu) != _sha(s['docx']):
        raise Stop('relecture_nextcloud_non_conforme')
    desk.db.execute('UPDATE vs56122_sessions SET enregistre=?, updated=? WHERE id=?', (chemin, desk.now(), s['id']))
    desk.db.commit()
    desk.audit('vue_scindee56122_enregistree', {'session': s['id'], 'matter': s['matter']})
    return {'message': 'Nouvelle version enregistrée à côté de l’original : %s. L’original est inchangé.' % PurePosixPath(chemin).name, 'chemin': chemin}


def exporter(desk, sid, owner, forme='docx'):
    s = _session(desk, sid, owner)
    nom = PurePosixPath(s['path']).stem + ' (révisé)'
    if forme == 'pdf':
        from .pieces510 import docx_to_pdf
        pdf = docx_to_pdf(s['docx'])
        if not pdf:
            raise Stop('pdf_indisponible')
        return pdf, nom + '.pdf', 'application/pdf'
    return s['docx'], nom + '.docx', 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'


# ================================================================================================ page et routes
def page_html(prefix, path, matter='', session=''):
    """Corps de la page (la coquille vient de ``web440.shell``) : instructions à gauche, document à droite. ``session`` : reprendre une session
    déjà ouverte (corrections de « Relire comme le confrère adverse », 5.6.122 HV1) ; elle reste propre à la personne qui l'a ouverte."""
    return ('<section class="vs122" data-vs122 data-chemin="%s" data-dossier="%s" data-session="%s">'
            '<div class="vs122-barre"><a class="ax-btn ghost" href="%s">← Documents</a><h1 class="vs122-titre">%s</h1>'
            '<span class="ax-muted" data-vs122-version></span></div>'
            '<div class="vs122-colonnes"><div class="vs122-gauche" role="complementary" aria-label="Instructions et propositions">'
            '<form data-vs122-demande><label>Demander à l’IA<textarea name="instruction" rows="4" maxlength="2000" placeholder="Ex. : ajoute une clause de '
            'confidentialité renforcée ; vérifie que le formulaire de rétractation est annexé et ajoute-le si besoin"></textarea></label>'
            '<button type="submit" class="ax-btn" data-vs122-envoyer>Proposer les modifications</button></form>'
            '<details class="v122-revue" data-vs122-revue><summary>Confronter le projet à une pièce</summary>'
            '<p class="ax-muted">Contrôle local des montants, délais, hypothèses de cause et mentions internes. '
            'Seule la version indexée est comparée. Vérifiez la dernière version dans le dossier.</p>'
            '<label>Périmètre<select><option value="projet">Projet seul</option></select></label>'
            '<div class="vs122-actions"><button type="button" class="ax-btn" data-revue-lancer>Relire</button>'
            '<button type="button" class="ax-btn ghost" data-revue-actualiser>Actualiser la liste</button></div>'
            '<p role="status" aria-live="polite" data-revue-etat></p><div data-revue-resultat></div></details>'
            '<p class="ax-muted vs122-etat" role="status" aria-live="polite" data-vs122-etat>Ouverture du document…</p>'
            '<div data-vs122-reponse></div><h2>Propositions</h2><div data-vs122-propositions></div>'
            '<div class="vs122-actions"><button type="button" class="ax-btn ghost" data-vs122="annuler">Annuler la dernière modification</button>'
            '<button type="button" class="ax-btn" data-vs122="enregistrer">Enregistrer une nouvelle version</button>'
            '<a class="ax-btn ghost" data-vs122-export="docx">Exporter en Word</a><a class="ax-btn ghost" data-vs122-export="pdf">Exporter en PDF</a>'
            '<button type="button" class="ax-btn ghost" data-ce122-ouvrir>Vérifier avant remise</button></div><div data-ce122-hote hidden></div>'
            '<p class="ax-muted">Rien n’est écrit sans votre clic « Appliquer » ; chaque modification est une révision Word (suivi des modifications). '
            'L’original n’est jamais remplacé.</p></div>'
            '<article class="vs122-document" aria-label="Document" data-vs122-document></article></div></section>'
            '<script defer src="%s/static/v56122-controle.js"></script><script defer src="%s/static/v56122-scinde.js"></script>') % (
        e(path, quote=True), e(matter, quote=True), e(re.sub(r'[^0-9a-f]', '', str(session or ''))[:32], quote=True), e(prefix + '/documents', quote=True),
        e(PurePosixPath(path).name), e(prefix, quote=True), e(prefix, quote=True))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method == 'GET':
        return role in ROLES and route in ROUTES_GET
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method, client=None):
    from .web567 import actor
    from . import confronter56122 as revue
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_GET + ROUTES_POST else 'route_inconnue')
        if method == 'GET':
            if route == 'alertes':
                return _out(suivi.alertes(desk, (owner, role), prefix))
            if route in ('vue', 'exporter'):
                session = _session(desk, args.get('id'), owner)
                if session['matter']:
                    revue.acces(desk, session, (owner, role))
            if route == 'pieces':
                return _out(revue.pieces(desk, _session(desk, args.get('id'), owner), (owner, role)))
            if route == 'exporter':
                corps, nom, genre = exporter(desk, args.get('id'), owner, str(args.get('format') or 'docx'))
                from urllib.parse import quote
                return {'status': '200 OK', 'kind': genre, 'body': corps, 'headers': [('Cache-Control', 'private, no-store'),
                        ('Content-Disposition', "attachment; filename*=UTF-8''%s" % quote(nom))]}
            return _out(vue(desk, args.get('id'), owner))
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'ouvrir':
            return _out(ouvrir(desk, (owner, role), data.get('path'), client))
        if route == 'vu':
            return _out(suivi.vu(desk, _session(desk, data.get('id'), owner), (owner, role), data.get('repere')))
        if route in ('confronter', 'corriger'):
            s = _session(desk, data.get('id'), owner)
            if route == 'confronter':
                return _out(revue.comparer(desk, s, (owner, role), data.get('piece'), prefix))
            return _out(revue.corriger(desk, s, (owner, role), data))
        if route == 'demander':
            return _out(demander(desk, data.get('id'), owner, data.get('instruction')))
        if route == 'decider':
            return _out(decider(desk, data.get('id'), owner, data.get('proposition'), str(data.get('decision') or '')))
        if route == 'annuler':
            return _out(annuler(desk, data.get('id'), owner))
        return _out(enregistrer(desk, data.get('id'), owner, client))
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        from .web import REASONS
        return _out({'error': code, 'message': revue.MESSAGES.get(code) or MESSAGES.get(code) or REASONS.get(code) or 'Action impossible (%s).' % code}, revue.STATUTS.get(code) or STATUTS.get(code, '400 Bad Request'))

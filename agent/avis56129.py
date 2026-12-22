"""5.6.129 (lot PR, PR4) : retours de cabinets — formulaire d'avis anonyme, publication seulement avec accord exprès.

Principes (aucune donnée identifiante stockée sans accord) :

- l'auteur n'est JAMAIS enregistré : ni compte, ni adresse, ni poste, ni heure ; la date est réduite au mois (``AAAA-MM``) ; aucun
  événement du journal d'audit au dépôt (il porterait l'auteur) ;
- seuls les champs de la liste fermée ``CHAMPS`` sont lus ; le profil vient d'une liste fermée (``PROFILS``) ;
- dans le texte, adresses électroniques, numéros de téléphone et adresses web sont masqués avant tout enregistrement ;
- la signature (nom ou cabinet, facultative) n'est gardée que si l'auteur coche À LA FOIS l'accord de publication et l'accord de
  signature ; sinon elle est écartée avant l'enregistrement ;
- **publiable** (``publiable``, fonction pure) seulement avec la case d'accord exprès cochée par l'auteur (décochée par défaut), un texte
  non vide et un accord non retiré ; un avis sans accord n'est JAMAIS publiable, même par l'administrateur ;
- l'auteur reçoit un code de retrait (montré une fois, gardé haché) qui lui permet de retirer son accord sans se faire connaître ;
- stockage local (table ``avis56129`` de ``desk.sqlite3``, créée par ``schema``) ; rien n'est envoyé : la page des avis publiés est un
  fichier Markdown que l'administrateur télécharge et diffuse lui-même.
"""
from datetime import datetime
import hashlib
from html import escape as e
import json
import re
import secrets

from .common import Stop

PREFIXE = 'm56129/avis/'
ROLES = ('administrateur', 'avocat', 'collaborateur', 'assistant')
PROFILS = {'': 'non précisé', 'individuel': 'avocat exerçant seul', 'petit': 'cabinet de 2 à 10 personnes',
           'moyen': 'cabinet de plus de 10 personnes', 'autre': 'autre structure'}
# Export intégral (export5688) : table déclarée ici ; à activer en ajoutant 'avis56129' à export5688.MODULES_DECLARANTS.
EXPORT = (('cabinet', 'avis_anonymes', 'avis56129', 'desk.sqlite3', None),)
CHAMPS = ('note', 'texte', 'profil', 'accord_publication', 'accord_signature', 'signature')
TEXTE_MAX = 4000
SIGNATURE_MAX = 120
MASQUE = {'courriel': '[adresse masquée]', 'telephone': '[numéro masqué]', 'lien': '[lien masqué]'}
COURRIEL = re.compile(r'[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+')
LIEN = re.compile(r'(?:https?://|www\.)\S+', re.I)
TELEPHONE = re.compile(r'(?<!\w)\+?\d[\d .\-()]{7,}\d(?!\w)')
MESSAGES = {'role_insuffisant': 'Action réservée à l’administrateur du cabinet.', 'avis_vide': 'Écrivez un avis ou choisissez une note.',
            'note_invalide': 'La note va de 1 à 5.', 'accord_absent': 'Cet avis ne peut pas être publié : son auteur n’a pas donné son accord '
            'exprès.', 'avis_inconnu': 'Avis introuvable.', 'code_inconnu': 'Code de retrait inconnu.'}

SCHEMA = '''CREATE TABLE IF NOT EXISTS avis56129 (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mois TEXT NOT NULL,
    note INTEGER,
    texte TEXT NOT NULL DEFAULT '',
    profil TEXT NOT NULL DEFAULT '',
    accord_publication INTEGER NOT NULL DEFAULT 0,
    signature TEXT NOT NULL DEFAULT '',
    retrait TEXT NOT NULL DEFAULT '',
    accord_retire INTEGER NOT NULL DEFAULT 0,
    publie INTEGER NOT NULL DEFAULT 0,
    publie_mois TEXT NOT NULL DEFAULT ''
)'''


def schema(desk):
    desk.db.execute(SCHEMA)


def _vrai(x):
    return x is True or str(x).strip().lower() in ('1', 'true', 'on', 'oui', 'yes')


def masquer(texte):
    """Fonction pure : retire du texte les adresses électroniques, adresses web et numéros de téléphone."""
    t = COURRIEL.sub(MASQUE['courriel'], str(texte or ''))
    t = LIEN.sub(MASQUE['lien'], t)
    return TELEPHONE.sub(MASQUE['telephone'], t)


def nettoyer(donnees):
    """Fonction pure : ne garde que les champs admis, masqués et bornés ; écarte la signature sans double accord.

    Lève ``Stop('note_invalide')`` ou ``Stop('avis_vide')``. Ne lit jamais l'auteur ni aucun autre champ reçu."""
    d = {k: (donnees or {}).get(k) for k in CHAMPS}
    note = d['note']
    if note in (None, ''):
        note = None
    else:
        try:
            note = int(note)
        except (TypeError, ValueError):
            raise Stop('note_invalide') from None
        if not 1 <= note <= 5:
            raise Stop('note_invalide')
    texte = re.sub(r'\s+\n', '\n', masquer(str(d['texte'] or '').replace('\r', ''))).strip()[:TEXTE_MAX]
    if not texte and note is None:
        raise Stop('avis_vide')
    accord = _vrai(d['accord_publication'])
    signature = ''
    if accord and _vrai(d['accord_signature']):
        signature = re.sub(r'\s+', ' ', masquer(d['signature'] or '')).strip()[:SIGNATURE_MAX]
    profil = str(d['profil'] or '')
    return {'note': note, 'texte': texte, 'profil': profil if profil in PROFILS else '', 'accord_publication': 1 if accord else 0,
            'signature': signature}


def publiable(avis):
    """Fonction pure : un avis n'est publiable qu'avec l'accord exprès de son auteur, non retiré, et un texte."""
    a = dict(avis or {})
    return bool(a.get('accord_publication') == 1 and not a.get('accord_retire') and str(a.get('texte') or '').strip())


def _hache(code):
    return hashlib.sha256(('avis56129:' + str(code or '').strip().upper()).encode('utf-8')).hexdigest()


def deposer(desk, donnees, maintenant=None):
    """Enregistre un avis nettoyé ; renvoie le code de retrait (montré une seule fois). Aucun auteur, aucune trace d'audit."""
    propre = nettoyer(donnees)
    schema(desk)
    code = secrets.token_hex(5).upper()
    desk.db.execute('INSERT INTO avis56129 (mois, note, texte, profil, accord_publication, signature, retrait) VALUES (?,?,?,?,?,?,?)',
                    ((maintenant or datetime.now()).strftime('%Y-%m'), propre['note'], propre['texte'], propre['profil'],
                     propre['accord_publication'], propre['signature'], _hache(code)))
    desk.db.commit()
    return {'code_retrait': code, 'accord_publication': bool(propre['accord_publication']),
            'message': 'Merci. Avis enregistré sur ce poste, sans votre nom. Gardez ce code pour retirer votre accord : %s.' % code}


def _ligne(desk, avis_id):
    schema(desk)
    try:
        avis_id = int(avis_id)
    except (TypeError, ValueError):
        raise Stop('avis_inconnu') from None
    cur = desk.db.execute('SELECT * FROM avis56129 WHERE id=?', (avis_id,))
    r = cur.fetchone()
    if r is None:
        raise Stop('avis_inconnu')
    return dict(zip([c[0] for c in cur.description], r))


def _audit(desk, action, detail):
    f = getattr(desk, 'audit', None)
    if callable(f):
        f(action, detail)


def publier(desk, avis_id, maintenant=None):
    avis = _ligne(desk, avis_id)
    if not publiable(avis):
        raise Stop('accord_absent')
    desk.db.execute('UPDATE avis56129 SET publie=1, publie_mois=? WHERE id=?', ((maintenant or datetime.now()).strftime('%Y-%m'), avis['id']))
    desk.db.commit()
    _audit(desk, 'avis56129_publie', {'avis': avis['id']})
    return {'id': avis['id'], 'publie': True}


def depublier(desk, avis_id):
    avis = _ligne(desk, avis_id)
    desk.db.execute('UPDATE avis56129 SET publie=0 WHERE id=?', (avis['id'],))
    desk.db.commit()
    _audit(desk, 'avis56129_depublie', {'avis': avis['id']})
    return {'id': avis['id'], 'publie': False}


def retirer_accord(desk, code):
    """L'auteur retire son accord avec son code, sans se faire connaître : l'avis cesse d'être publié et ne peut plus l'être."""
    schema(desk)
    h = _hache(code)
    r = desk.db.execute('SELECT id FROM avis56129 WHERE retrait=?', (h,)).fetchone() if str(code or '').strip() else None
    if r is None:
        raise Stop('code_inconnu')
    desk.db.execute("UPDATE avis56129 SET accord_retire=1, accord_publication=0, publie=0, signature='' WHERE id=?", (r[0],))
    desk.db.commit()
    return {'accord_retire': True, 'message': 'Votre accord est retiré : cet avis ne sera plus publié.'}


def liste(desk):
    schema(desk)
    cur = desk.db.execute('SELECT id, mois, note, texte, profil, accord_publication, signature, accord_retire, publie, publie_mois FROM avis56129 '
                          'ORDER BY id DESC LIMIT 500')
    noms = [c[0] for c in cur.description]
    return [dict(dict(zip(noms, r)), publiable=publiable(dict(zip(noms, r)))) for r in cur.fetchall()]


def markdown_publies(avis):
    """Fonction pure : page Markdown des avis publiés (seuls les avis publiables et publiés y entrent)."""
    blocs = ['# Retours de cabinets sur AxiorHub Pilote', '',
             'Avis publiés avec l’accord exprès de leurs auteurs ; textes non modifiés, sauf coordonnées masquées.', '']
    n = 0
    for a in avis or ():
        if not (a.get('publie') and publiable(a)):
            continue
        n += 1
        tete = '## %s — %s' % (a.get('mois') or '', PROFILS.get(a.get('profil') or '', PROFILS['']))
        note = ('Note : %d/5' % a['note']) if a.get('note') else ''
        signe = ('— %s' % a['signature']) if a.get('signature') else '— anonyme'
        blocs += [tete, '', note, '', str(a.get('texte') or '').strip(), '', signe, '']
    if not n:
        blocs.append('Aucun avis publié pour l’instant.')
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(blocs)).strip() + '\n'


# ------------------------------------------------------------------------------------------------------------------- écran
def formulaire_html(prefix):
    """Formulaire d'avis (toutes personnes du cabinet) ; cases d'accord décochées par défaut."""
    options = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v)) for k, v in PROFILS.items())
    return ('<form class="m5-form" data-api="%sdeposer" autocomplete="off"><fieldset><legend>Votre avis sur AxiorHub</legend>'
            '<p class="ax-muted">Anonyme : ni votre nom, ni votre compte, ni l’heure ne sont enregistrés (seulement le mois). Adresses, '
            'numéros et liens sont masqués. Rien n’est envoyé : l’avis reste sur ce poste.</p>'
            '<label>Note <select name="note"><option value="">—</option><option>5</option><option>4</option><option>3</option><option>2'
            '</option><option>1</option></select></label><label>Votre structure <select name="profil">%s</select></label>'
            '<label>Avis <textarea name="texte" rows="5" maxlength="%d"></textarea></label>'
            '<label><input type="checkbox" name="accord_publication" value="on"> J’accepte expressément que cet avis soit publié, sans mon '
            'nom, sur la page des retours d’AxiorHub.</label>'
            '<label><input type="checkbox" name="accord_signature" value="on"> J’accepte en outre qu’il soit signé ainsi :</label>'
            '<label>Signature (facultative) <input name="signature" maxlength="%d"></label></fieldset>'
            '<button class="ax-btn" type="submit">Déposer l’avis</button><p role="status" class="m5-status"></p></form>'
            '<details><summary>Retirer mon accord</summary><form class="m5-form" data-api="%sretirer" autocomplete="off"><label>Code de '
            'retrait <input name="code" required></label><button class="ax-btn ghost" type="submit">Retirer</button><p role="status" '
            'class="m5-status"></p></form></details>') % (e(PREFIXE, quote=True), options, TEXTE_MAX, SIGNATURE_MAX, e(PREFIXE, quote=True))


def section_html(desk, prefix, role):
    if role not in ROLES:
        return ''
    admin = ''
    if role == 'administrateur':
        lignes = []
        for a in liste(desk):
            etat = 'publié' if a['publie'] else ('publiable' if a['publiable'] else ('accord retiré' if a['accord_retire'] else 'sans accord'))
            geste = ''
            if a['publiable'] and not a['publie']:
                geste = ('<form class="m5-form m5-inline" data-api="%spublier" data-reload="1"><input type="hidden" name="id" value="%d"><button '
                         'class="ax-btn ghost" type="submit">Publier</button></form>') % (e(PREFIXE, quote=True), a['id'])
            elif a['publie']:
                geste = ('<form class="m5-form m5-inline" data-api="%sdepublier" data-reload="1"><input type="hidden" name="id" value="%d">'
                         '<button class="ax-btn ghost" type="submit">Retirer de la page</button></form>') % (e(PREFIXE, quote=True), a['id'])
            lignes.append('<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
                e(a['mois']), e(str(a['note'] or '—')), e(a['texte'][:300]), e(etat), geste))
        admin = ('<h3>Avis reçus</h3><table class="vf-table"><thead><tr><th>Mois</th><th>Note</th><th>Avis</th><th>État</th><th></th></tr>'
                 '</thead><tbody>%s</tbody></table><p><a href="%s">Télécharger la page des avis publiés (Markdown)</a></p>') % (
            ''.join(lignes) or '<tr><td colspan="5">Aucun avis.</td></tr>', e(prefix + '/api440/' + PREFIXE + 'publies.md', quote=True))
    return ('<section class="ax-card" id="avis56129"><h2>Retours de cabinets</h2>%s%s</section>') % (formulaire_html(prefix), admin)


# -------------------------------------------------------------------------------------------------------------------- route
def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste in ('liste', 'publies.md') and role == 'administrateur'
    if method != 'POST':
        return False
    if reste in ('deposer', 'retirer'):
        return role in ROLES
    return reste in ('publier', 'depublier') and role == 'administrateur'


def _json(out, statut='200 OK'):
    return {'status': statut, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    role = actor(env)[1]            # le rôle seul sert au contrôle ; l'utilisateur n'est jamais lu
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        if method in ('GET', 'HEAD'):
            if reste == 'liste':
                return _json({'avis': liste(desk)})
            return {'status': '200 OK', 'kind': 'text/markdown; charset=utf-8', 'body': markdown_publies(liste(desk)).encode('utf-8'),
                    'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'attachment; filename="avis-publies.md"')]}
        from .web440 import check_post
        d = check_post(env, auth)
        if reste == 'deposer':
            return _json(deposer(desk, d))
        if reste == 'retirer':
            return _json(retirer_accord(desk, d.get('code')))
        if reste == 'publier':
            return _json(publier(desk, d.get('id')))
        return _json(depublier(desk, d.get('id')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'avis_inconnu': '404 Not Found', 'code_inconnu': '404 Not Found',
                  'accord_absent': '409 Conflict'}.get(code, '422 Unprocessable Entity')
        return _json({'error': code, 'message': MESSAGES.get(code, 'Demande refusée.')}, statut)

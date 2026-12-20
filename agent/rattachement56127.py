"""5.6.127 (lot RC) : rattacher plus sûrement chaque courriel à son dossier, dès l'ouverture.

Le chronomètre des diligences (lot MC) et la fiche du dossier n'ont de valeur que si le courriel est rattaché au bon dossier. Le classement
de la 5.6.117 (``classement56117.determiner`` : fil déjà classé, correspondant du dossier, référence dans l'objet, proposition) est complété :

- **Nouvelle règle « numéro »** (avant la simple proposition) : le numéro RG d'un dossier (registre ``dossiers5697`` et procédures
  ``d51_procedures``) ou sa référence du cabinet, trouvés dans l'objet ou le début du texte (espaces, points et barres ignorés). Un numéro
  trop court (moins de 5 caractères utiles) ne compte pas.
- **Dès l'ouverture** du courriel, le lecteur propose : « Rattacher à … ? » avec la raison ; un clic confirme ; rien n'est rattaché sans ce
  clic. Deux dossiers possibles : l'avocat choisit (jamais de rattachement silencieux en cas de doute). Déjà rattaché : dit simplement.
- **Confirmation** : ``dossiers5697.rattacher_message`` (choix de l'avocat, prioritaire sur toute proposition, aucune action dans la
  messagerie, clé d'idempotence, droits relus) avec les en-têtes relus au serveur (Message-ID, objet, expéditeur, date).
"""
import json
import re

from .common import Stop, fold

PREFIXE = 'm56127/rattachement/'
ROLES = ('administrateur', 'avocat', 'assistant')
MIN_NUMERO = 5
MESSAGES = {'introuvable': 'Courriel ou dossier introuvable.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
            'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.', 'cle_requise': 'Requête incomplète : rechargez la page.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}


def _compact(texte):
    return re.sub(r'[\s./\\_-]+', '', fold(str(texte or '')))


def numeros_des_dossiers(desk, visibles):
    """{numéro compacté: {dossiers}} : RG du registre et des procédures, référence du cabinet."""
    out = {}

    def ajouter(valeur, mid):
        v = _compact(valeur)
        if len(v) >= MIN_NUMERO and mid in visibles:
            out.setdefault(v, set()).add(mid)
    for sql in ("SELECT id, rg FROM dossiers5697 WHERE statut='actif'", "SELECT id, reference FROM dossiers5697 WHERE statut='actif'",
                'SELECT matter, rg FROM d51_procedures'):
        try:
            for mid, valeur in desk.db.execute(sql):
                ajouter(valeur, str(mid))
        except Exception:   # noqa: BLE001 — table absente : la règle s'en passe
            continue
    for mid, m in visibles.items():
        for ref in m.get('references') or []:
            ajouter(ref, mid)
    return out


def regle_numeros(desk, mail, visibles):
    """Dossiers dont le numéro RG ou la référence figure dans l'objet ou le début du texte du courriel."""
    table = numeros_des_dossiers(desk, visibles)
    if not table:
        return set(), ''
    texte = _compact(str(mail.subject or '') + ' ' + str(getattr(mail, 'text', '') or '')[:3000])
    trouves = set()
    for numero, mids in table.items():
        if numero in texte:
            trouves |= mids
    return trouves, ('numéro RG ou référence du dossier dans le courriel' if trouves else '')


def proposer(desk, acteur, mail):
    """Pour le lecteur : ``{id, label, motif, confiance, rattache, candidats: [{id, label}]}`` ou None (aucun indice)."""
    from . import classement56117 as C
    from .common import matter_display
    visibles = C._dossiers_visibles(desk, acteur)
    choix, raison, confiance, candidats = C.determiner(desk, desk.c.get('mail') or {}, mail, visibles)
    deja, _ = C._deja_classes(desk, desk.c.get('mail') or {}, mail, visibles)
    libelle = lambda mid: matter_display(visibles[mid]) if mid in visibles else mid
    if not choix and not candidats:
        return None
    rattache = bool(choix and choix in deja and raison == 'déjà rattaché à ce dossier')
    return {'id': choix, 'label': libelle(choix) if choix else '', 'motif': raison, 'confiance': confiance, 'rattache': rattache,
            'candidats': [{'id': x, 'label': libelle(x)} for x in candidats if x in visibles][:6]}


def confirmer(desk, acteur, data, box=None):
    """Rattachement confirmé par l'avocat (un clic) : en-têtes relus au serveur, ``dossiers5697.rattacher_message``."""
    from . import dossiers5697, lecteur56106
    from .messages5697 import compte_de
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    matter = str(data.get('matter') or '')[:80]
    cle = str(data.get('cle') or '')[:120]
    if not matter or not re.fullmatch(r'[A-Za-z0-9_.:-]{8,120}', cle):
        raise Stop('cle_requise')
    own = box is None
    box = box or lecteur56106._boite(desk)
    try:
        mail, ref, folder = lecteur56106.lire(desk, acteur, box, data, corps=False)
    finally:
        if own:
            lecteur56106._fermer(box)
    message = {'compte': compte_de(desk.c.get('mail')), 'boite': folder, 'uidvalidity': str(ref.uidvalidity), 'uid': str(mail.uid),
               'message_id': mail.mid or '', 'sujet': mail.subject or '', 'expediteur': str(mail.msg.get('From', '')),
               'date': mail.timestamp.isoformat() if getattr(mail, 'timestamp', None) else ''}
    recu = dossiers5697.rattacher_message(desk, acteur, matter, message, cle, data.get('version'), str(data.get('motif') or 'confirmé à l’ouverture')[:200])
    return {**recu, 'url': recu.get('url', '')}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and route == 'confirmer' and role in ROLES


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        data = check_post(env, auth)
        recu = confirmer(desk, (owner, role), data)
        if recu.get('url'):
            recu['url'] = prefix + recu['url']
        return _out(recu)
    except Stop as ex:
        code = str(ex).split(':')[0]
        detail = getattr(ex, 'detail', None) or {}
        from .erreurs5634 import explain
        texte = MESSAGES.get(code) or detail.get('message') or explain(code)
        return _out({'error': code, 'message': texte}, STATUTS.get(code, '409 Conflict' if detail else '400 Bad Request'))

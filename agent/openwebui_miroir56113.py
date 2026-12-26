"""5.6.113 (lot 5) : instructions données à l'agent AxiorHub recopiées dans Open WebUI.

Après chaque réponse de l'agent (``integration.answer_question``, fonction « assistant », auteur identifié), l'échange (instruction et
réponse) est mis en file DANS LA MÊME TRANSACTION que la réponse, sans aucun appel réseau : la réponse n'est jamais retardée ni bloquée par
Open WebUI. Un travail de faible priorité (``openwebui_miroir56113``) l'écrit ensuite avec la clé d'API de l'auteur :
- dans une conversation dédiée au dossier (« Agent AxiorHub — <référence> - <intitulé du dossier> »), rangée dans le dossier Open WebUI de
  la personne pour ce dossier ; sans dossier : conversation « Agent AxiorHub — Général » dans le dossier Open WebUI « Général » ;
- et dans la conversation de travail du dossier (conversation principale de la 5.6.112), relue juste avant l'écriture : si la personne y a
  écrit entre-temps, la copie repart de la version la plus récente (rien de ce qu'elle a écrit n'est perdu).
Messages : « Instruction donnée à AxiorHub » et « Réponse de l'agent AxiorHub — à relire », identifiants déterministes (uuid5) : un nouvel
essai n'ajoute jamais de doublon. ``GET /api/v1/chats/{id}`` puis ``POST /api/v1/chats/{id}`` (``history.messages`` avec ``parentId`` et
``currentId``, et ``messages``) ; conversation supprimée : recréée.

Activé par défaut pour tout le cabinet ; l'administrateur peut le couper (carte Open WebUI des Paramètres). Open WebUI non configuré : rien
en file. Erreurs : sans clé de la personne → ``sans_cle`` ; clé refusée → ``cle_refusee`` ; passerelle des sorties → ``refuse_politique`` ;
injoignable → nouveaux essais (1 min à 6 h), abandon au bout de 48 h ; la page Conversations IA dit « N échanges non reportés —
Réessayer ».
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
import re
import secrets
import time
import uuid
from urllib.parse import quote

from .common import Stop

TABLE = 'openwebui_miroir_v56113'
DEDIEES = 'openwebui_dediees_v56113'
TRAVAIL = 'openwebui_miroir56113'
REGLAGE = 'openwebui56113:miroir'
SCHEMA = ('CREATE TABLE IF NOT EXISTS openwebui_miroir_v56113(id INTEGER PRIMARY KEY, owner TEXT NOT NULL, matter TEXT NOT NULL DEFAULT \'\', '
          'thread_id TEXT NOT NULL, question_id INTEGER NOT NULL, reponse_id INTEGER NOT NULL, cible TEXT NOT NULL, etat TEXT NOT NULL, '
          'essais INTEGER NOT NULL DEFAULT 0, prochain TEXT NOT NULL DEFAULT \'\', erreur TEXT NOT NULL DEFAULT \'\', chat_id TEXT NOT NULL DEFAULT \'\', '
          'created TEXT NOT NULL, updated TEXT NOT NULL, UNIQUE(reponse_id, cible));\n'
          'CREATE INDEX IF NOT EXISTS openwebui_miroir_v56113_owner ON openwebui_miroir_v56113(owner, etat);\n'
          'CREATE TABLE IF NOT EXISTS openwebui_dediees_v56113(owner TEXT NOT NULL, origin TEXT NOT NULL, matter TEXT NOT NULL, chat_id TEXT NOT NULL, '
          'created TEXT NOT NULL, PRIMARY KEY(owner, origin, matter));\n')
CIBLES = ('dediee', 'travail')
DELAIS = (60, 300, 900, 3600, 3 * 3600, 6 * 3600)
ABANDON = 48 * 3600
ESSAIS_ECRITURE = 3
NAMESPACE = uuid.UUID('6f0f1d57-5a3c-4d1e-9a51-56113a0c0de5')
TITRE_INSTRUCTION = 'Instruction donnée à AxiorHub'
TITRE_REPONSE = 'Réponse de l’agent AxiorHub — à relire'
NON_REPORTES = ('en_file', 'abandonne')
ID_CHAT = re.compile(r'[A-Za-z0-9\-]{8,80}')


def ensure_schema(desk):
    from .openwebui_comptes56113 import schema
    schema(desk, SCHEMA)   # jamais executescript : appelé dans la transaction de la réponse de l'agent (point de sauvegarde gardé)


def actif(desk):
    v = desk.settings(REGLAGE, None)
    return not (isinstance(v, dict) and v.get('actif') is False)


def _maintenant():
    return datetime.now(timezone.utc)


# ------------------------------------------------------------------------------------------------ mise en file (sans réseau)
def mettre_en_file(desk, auteur, thread_id, question_id, reponse_id, matter, purpose):
    """Appelée par ``answer_question`` APRÈS l'insertion de la réponse, AVANT sa validation : lignes et travail insérés dans la même transaction
    (point de sauvegarde : une erreur ici n'annule jamais la réponse). Aucun appel réseau. Rend l'identifiant du travail, ou ``None``."""
    if purpose != 'assistant' or not reponse_id:
        return None
    if not str(auteur or '').strip():   # demande sans auteur explicite : propriétaire du fil (historique56109), s'il est connu
        try:
            from .fils134 import fils
            r = fils(desk).execute('SELECT owner_id FROM assistant_thread_owners109 WHERE thread_id=?', (str(thread_id),)).fetchone()
            auteur = str(r[0] or '') if r else ''
        except Exception:   # noqa: BLE001
            auteur = ''
        if not auteur:
            return None
    try:
        from .conversations56112 import adresse
        if not adresse(desk) or not actif(desk):
            return None
    except Exception:   # noqa: BLE001
        return None
    desk.db.execute('SAVEPOINT miroir56113')
    try:
        ensure_schema(desk)
        quand = desk.now()
        for cible in CIBLES:
            if cible == 'travail' and not (matter and _conversation_de_travail(desk, auteur, matter)):
                continue   # sans dossier, ou conversation de travail jamais ouverte : seulement la conversation dédiée
            desk.db.execute('INSERT OR IGNORE INTO %s(owner,matter,thread_id,question_id,reponse_id,cible,etat,created,updated) VALUES(?,?,?,?,?,?,?,?,?)'
                            % TABLE, (str(auteur), str(matter or ''), str(thread_id), int(question_id), int(reponse_id), cible, 'en_file', quand, quand))
        jid = desk.enqueue(TRAVAIL, {'reponse': int(reponse_id)}, origin='automatic', transactional=True)
        desk.db.execute('RELEASE miroir56113')
        return jid
    except Exception:   # noqa: BLE001 — file indisponible : la réponse reste enregistrée, l'échange n'est pas reporté
        desk.db.execute('ROLLBACK TO miroir56113')
        desk.db.execute('RELEASE miroir56113')
        return None


def _conversation_de_travail(desk, owner, matter):
    from .conversations56112 import TABLE as PRINCIPALE
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (PRINCIPALE,)).fetchone():
        return False
    return bool(desk.db.execute('SELECT 1 FROM %s WHERE owner=? AND matter=?' % PRINCIPALE, (str(owner), str(matter))).fetchone())


# ------------------------------------------------------------------------------------------------ écriture dans Open WebUI
def _uuid(*parts):
    return str(uuid.uuid5(NAMESPACE, '|'.join(str(p) for p in parts)))


def fil_supprime(desk, thread_id):
    """Fil à la corbeille ou purgé (``assistant_thread_owners109.deleted_at``, ou fil absent)."""
    from .fils134 import fils
    try:
        if not fils(desk).execute('SELECT 1 FROM assistant_threads WHERE id=?', (str(thread_id),)).fetchone():
            return True
        r = fils(desk).execute('SELECT deleted_at FROM assistant_thread_owners109 WHERE thread_id=?', (str(thread_id),)).fetchone()
    except Stop:             # 5.6.134 : PostgreSQL muet : on ne sait pas, le travail attend
        raise
    except Exception:   # noqa: BLE001 — schéma de l'historique absent : fil sans propriétaire connu
        return False
    return bool(r and r[0])


def retirer_fil(desk, thread_id):
    """Discussion supprimée (corbeille) ou purgée : copies encore en file annulées, copies déjà écrites dans Open WebUI marquées « à retirer »
    et travail de retrait mis en file, DANS la transaction de l'appelant (point de sauvegarde ; aucun réseau). Une restauration ne les remet
    pas. Rend ``{annulees, a_retirer, travail}``."""
    out = {'annulees': 0, 'a_retirer': 0, 'travail': None}
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return out
    desk.db.execute('SAVEPOINT retrait56113')
    try:
        quand = desk.now()
        out['annulees'] = desk.db.execute("UPDATE %s SET etat='annule', prochain='', updated=? WHERE thread_id=? AND etat IN ('en_file','sans_cle',"
                                          "'abandonne')" % TABLE, (quand, str(thread_id))).rowcount
        out['a_retirer'] = desk.db.execute("UPDATE %s SET etat='a_retirer', essais=0, prochain='', erreur='', created=?, updated=? WHERE thread_id=? "
                                           "AND etat='fait'" % TABLE, (quand, quand, str(thread_id))).rowcount
        if desk.db.execute("SELECT 1 FROM %s WHERE thread_id=? AND etat='a_retirer'" % TABLE, (str(thread_id),)).fetchone():
            out['travail'] = desk.enqueue(TRAVAIL, {'retrait': str(thread_id)}, origin='automatic', transactional=True)
        desk.db.execute('RELEASE retrait56113')
    except Exception:   # noqa: BLE001 — la suppression de la discussion n'échoue jamais pour la copie Open WebUI
        desk.db.execute('ROLLBACK TO retrait56113')
        desk.db.execute('RELEASE retrait56113')
    return out


def _retirer_du_chat(chat, lignes):
    """Copie de ``chat`` sans les messages écrits par AxiorHub pour ``lignes`` (identifiants uuid5) : les enfants d'un message retiré sont
    rattachés à son parent, ``currentId`` remonté ; ``None`` si rien n'y est plus (déjà retiré)."""
    chat = json.loads(json.dumps(chat or {}))
    hist = chat.get('history') if isinstance(chat.get('history'), dict) else {}
    msgs = hist.get('messages') if isinstance(hist.get('messages'), dict) else {}
    ids = set()
    for l in lignes:
        ids |= {_uuid('instruction', l['reponse_id'], l['cible']), _uuid('reponse', l['reponse_id'], l['cible'])}
    presents = [i for i in ids if i in msgs]
    if not presents:
        return None
    def ancetre(i):
        while i in ids and i in msgs:
            i = msgs[i].get('parentId')
        return i if i in msgs else None
    for i in presents:
        for enfant in list(msgs[i].get('childrenIds') or []):
            if enfant in msgs and enfant not in ids:
                p = ancetre(i)
                msgs[enfant]['parentId'] = p
                if p:
                    msgs[p]['childrenIds'] = list(msgs[p].get('childrenIds') or []) + [enfant]
    for i in presents:
        p = msgs[i].get('parentId')
        if p in msgs and p not in ids:
            msgs[p]['childrenIds'] = [x for x in (msgs[p].get('childrenIds') or []) if x not in ids]
    courant = hist.get('currentId')
    if courant in ids:
        hist['currentId'] = ancetre(courant)
    for i in presents:
        del msgs[i]
    hist['messages'] = msgs
    chat['history'] = hist
    chat['messages'] = [x for x in (chat.get('messages') or []) if isinstance(x, dict) and x.get('id') not in ids]
    return chat


def _supprimer_messages(c, chat_id, detail, lignes):
    """Open WebUI 0.13.5 (essai réel) : écrire une conversation FUSIONNE son historique (un message absent du corps est gardé) ; les messages
    copiés sont donc retirés par ``DELETE /api/v1/chats/{id}/messages/{mid}`` (le message et ses réponses directes ; les messages suivants
    sont rattachés au message précédent). L'instruction est retirée avec sa réponse copiée ; si la personne a tiré de l'instruction une autre
    réponse, seule la réponse copiée est retirée ; un message dont le retrait emporterait un message de la personne est laissé (« à
    retirer »). Rend ``None`` si Open WebUI n'a pas cette route (version antérieure), ``'branche'`` si quelque chose est laissé, sinon
    ``'fait'``."""
    msgs = ((detail.get('chat') or {}).get('history') or {}).get('messages') or {}
    msgs = msgs if isinstance(msgs, dict) else {}

    def suite(i):
        return [x for x in (msgs.get(i, {}).get('childrenIds') or []) if x in msgs]
    cibles, branche = [], False
    for l in lignes:
        qid, aid = _uuid('instruction', l['reponse_id'], l['cible']), _uuid('reponse', l['reponse_id'], l['cible'])
        if qid in msgs and not [x for x in suite(qid) if x != aid]:
            cibles.append(qid)
        elif aid in msgs and not suite(aid):
            cibles.append(aid)
            branche = branche or qid in msgs
        elif qid in msgs or aid in msgs:
            branche = True
    for n, cible in enumerate(cibles):
        statut, _r = c.appel('DELETE', '/api/v1/chats/%s/messages/%s' % (quote(chat_id, safe=''), quote(cible, safe='')))
        if statut in (404, 405) and n == 0:
            return None
        if statut >= 500:
            raise _Echec('a_retirer', 'openwebui_injoignable')
        # 401 : conversation supprimée entre-temps, ou message déjà retiré (0.13.5) ; la relecture qui suit tranche
    return 'branche' if branche else 'fait'


def _reecrire(c, chat_id, detail, groupe):
    """Open WebUI sans suppression de message : conversation réécrite sans les copies, relue juste avant l'écriture."""
    for _ in range(ESSAIS_ECRITURE):
        if detail is None:
            return 'retire', ''
        neuf = _retirer_du_chat(detail.get('chat') or {}, groupe)
        if neuf is None:
            return 'retire', ''
        juste_avant = _lire(c, chat_id)
        if juste_avant is not None and (juste_avant.get('updated_at') != detail.get('updated_at')
                                        or (juste_avant.get('chat') or {}) != (detail.get('chat') or {})):
            detail = juste_avant
            continue
        statut, _r = c.appel('POST', '/api/v1/chats/' + quote(chat_id, safe=''), {'chat': neuf})
        if statut != 200:
            raise _Echec('a_retirer', 'openwebui_injoignable')
        return 'retire', ''
    return 'a_retirer', 'conversation_modifiee'


def _retirer_conversation(c, base, cle, chat_id, groupe):
    """Retrait des copies de ``groupe`` dans une conversation ; vérifié en relisant la conversation. Rend ``(etat, erreur)``."""
    from .conversations56112 import _cle_valide
    detail = _lire(c, chat_id)
    if detail is None:   # conversation supprimée : rien à retirer (ou clé refusée)
        return ('retire', '') if _cle_valide(base, cle) else ('retrait_impossible', 'cle_refusee')
    if _retirer_du_chat(detail.get('chat') or {}, groupe) is None:
        return 'retire', ''
    fait = _supprimer_messages(c, chat_id, detail, groupe)
    if fait is None:
        return _reecrire(c, chat_id, detail, groupe)
    detail = _lire(c, chat_id)
    if detail is None:
        return ('retire', '') if _cle_valide(base, cle) else ('retrait_impossible', 'cle_refusee')
    if _retirer_du_chat(detail.get('chat') or {}, groupe) is None:
        return 'retire', ''
    return 'a_retirer', ('conversation_modifiee' if fait == 'branche' else 'openwebui_injoignable')


def _retrait(desk, args):
    """Travail ``{'retrait': fil}`` : messages copiés retirés des conversations Open WebUI (clé de l'auteur), relus juste avant l'écriture."""
    from .conversations56112 import adresse, cle_api, client
    from .openwebui_reglage56112 import ErreurOpenWebUI
    fil = str(args.get('retrait') or '')
    lignes = [dict(r) for r in desk.db.execute("SELECT * FROM %s WHERE thread_id=? AND etat='a_retirer' ORDER BY id" % TABLE, (fil,))]
    base = adresse(desk)
    groupes = {}
    for l in lignes:
        groupes.setdefault((l['owner'], l['chat_id']), []).append(l)
    replanifier, bilan = None, {}
    for (owner, chat_id), groupe in groupes.items():
        cle = cle_api(desk, owner)
        etat, erreur = 'a_retirer', ''
        if not base or not cle or not chat_id:
            etat, erreur = 'retrait_impossible', ('openwebui_non_configure' if not base else 'sans_cle' if not cle else 'conversation_inconnue')
        else:
            c = client(base, cle)
            try:
                etat, erreur = _retirer_conversation(c, base, cle, chat_id, groupe)
            except _Echec as ex:
                erreur = ex.code
            except ErreurOpenWebUI as ex:
                erreur = str(ex).split(':')[0]
                if erreur != 'openwebui_injoignable':
                    etat = 'retrait_impossible'
        for l in groupe:
            essais = int(l['essais']) + (1 if etat == 'a_retirer' else 0)
            prochain = ''
            if etat == 'a_retirer':
                if (_maintenant() - datetime.fromisoformat(l['created'])).total_seconds() >= ABANDON:
                    etat = 'retrait_impossible'
                else:
                    prochain = (_maintenant() + timedelta(seconds=DELAIS[min(essais - 1, len(DELAIS) - 1)])).isoformat()
                    replanifier = min(replanifier or prochain, prochain)
            desk.db.execute('UPDATE %s SET etat=?, essais=?, prochain=?, erreur=?, updated=? WHERE id=?' % TABLE,
                            (etat, essais, prochain, erreur, desk.now(), l['id']))
            bilan[l['cible']] = etat
        desk.db.commit()
    if replanifier:
        try:
            jid = desk.enqueue(TRAVAIL, {'retrait': fil, 'essai': int(args.get('essai') or 0) + 1}, origin='automatic')
            desk.db.execute("UPDATE jobs SET not_before=? WHERE id=? AND status='pending'", (replanifier, jid))
            desk.db.commit()
        except Stop:
            pass
    return {'retrait': True, 'cibles': bilan}


def a_retirer(desk, owner):
    """Copies d'échanges de ``owner`` encore présentes dans Open WebUI après la suppression de leur discussion (essai déjà fait, ou abandon)."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return 0
    return desk.db.execute("SELECT COUNT(DISTINCT reponse_id) FROM %s WHERE owner=? AND (etat='retrait_impossible' OR (etat='a_retirer' AND essais>0))"
                           % TABLE, (owner,)).fetchone()[0]


def _contenu(desk, ligne):
    from .fils134 import fils
    r = fils(desk).execute('SELECT id, role, content FROM assistant_messages WHERE id IN (?,?)', (ligne['question_id'], ligne['reponse_id'])).fetchall()
    par_id = {x['id']: x for x in r}
    q, a = par_id.get(ligne['question_id']), par_id.get(ligne['reponse_id'])
    return (str(q['content'] or '') if q else ''), (str(a['content'] or '') if a else '')


def _ajouter(chat, ligne, question, reponse):
    """Copie de ``chat`` avec l'instruction et la réponse ajoutées à la fin du fil courant ; ``None`` si elles y sont déjà (nouvel essai)."""
    chat = json.loads(json.dumps(chat or {}))
    hist = chat.get('history') if isinstance(chat.get('history'), dict) else {}
    msgs = hist.get('messages') if isinstance(hist.get('messages'), dict) else {}
    qid, aid = _uuid('instruction', ligne['reponse_id'], ligne['cible']), _uuid('reponse', ligne['reponse_id'], ligne['cible'])
    if qid in msgs or aid in msgs:
        return None
    parent = hist.get('currentId') if hist.get('currentId') in msgs else None
    t = int(time.time())
    m_q = {'id': qid, 'parentId': parent, 'childrenIds': [aid], 'role': 'user', 'content': '**' + TITRE_INSTRUCTION + '**\n\n' + question, 'timestamp': t}
    m_a = {'id': aid, 'parentId': qid, 'childrenIds': [], 'role': 'assistant', 'content': '**' + TITRE_REPONSE + '**\n\n' + reponse, 'timestamp': t,
           'model': 'axiorhub', 'modelName': 'Agent AxiorHub', 'done': True}
    if parent:
        msgs[parent]['childrenIds'] = list(msgs[parent].get('childrenIds') or []) + [qid]
    msgs[qid], msgs[aid] = m_q, m_a
    hist['messages'], hist['currentId'] = msgs, aid
    chat['history'] = hist
    chat['messages'] = [x for x in (chat.get('messages') or []) if isinstance(x, dict)] + [m_q, m_a]
    return chat


class _Echec(Exception):
    def __init__(self, etat, code):
        super().__init__(code)
        self.etat, self.code = etat, code


def _lire(c, chat_id):
    statut, data = c.appel('GET', '/api/v1/chats/' + quote(chat_id, safe=''))
    if statut == 200 and isinstance(data, dict):
        return data
    if statut in (401, 403, 404):
        return None   # supprimée (0.13.5 : 401) ou clé refusée : la clé est relue à part
    raise _Echec('en_file', 'openwebui_injoignable')


def _ecrire(c, chat_id, ligne, question, reponse):
    """Relit la conversation, ajoute l'échange, relit JUSTE avant d'écrire : si elle a changé (la personne y écrit), reprend de la plus récente."""
    detail = _lire(c, chat_id)
    for _ in range(ESSAIS_ECRITURE):
        if detail is None:
            return False
        neuf = _ajouter(detail.get('chat') or {}, ligne, question, reponse)
        if neuf is None:
            return True   # déjà écrit (nouvel essai) : aucun doublon
        juste_avant = _lire(c, chat_id)
        if juste_avant is None:
            return False
        if juste_avant.get('updated_at') != detail.get('updated_at') or (juste_avant.get('chat') or {}) != (detail.get('chat') or {}):
            detail = juste_avant   # écriture de la personne entre-temps : on repart de sa version
            continue
        statut, _r = c.appel('POST', '/api/v1/chats/' + quote(chat_id, safe=''), {'chat': neuf})
        if statut == 200:
            return True
        if statut in (401, 403, 404):
            return False
        raise _Echec('en_file', 'openwebui_injoignable')
    raise _Echec('en_file', 'conversation_modifiee')


def titre_dediee(desk, matter):
    if not matter:
        return 'Agent AxiorHub — Général'
    from .common import load_matters, matter_display
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(matter)), None)
    if not m:
        return ('Agent AxiorHub — ' + str(matter))[:200]
    refs = [str(x) for x in (m.get('references') or []) if str(x or '').strip()]
    ref, intitule = (refs[0] if refs else str(m['id'])), matter_display(m)
    return ('Agent AxiorHub — ' + (intitule if intitule.lower().startswith(ref.lower()) else ref + ' - ' + intitule))[:200]


def _creer(desk, c, owner, o, matter, titre, dossier_matter):
    from . import openwebui_liens56113 as L
    try:
        fid = L.dossier_owui(desk, c, owner, o, dossier_matter, L.nom_pour(desk, dossier_matter))
    except Stop:
        fid = None
    conversation = {'title': titre, 'models': [], 'messages': [], 'history': {'messages': {}, 'currentId': None}, 'tags': [], 'params': {},
                    'files': [], 'timestamp': int(time.time() * 1000)}
    statut, corps = c.appel('POST', '/api/v1/chats/new', {'chat': conversation, 'folder_id': fid})
    if fid and statut == 404:
        statut, corps = c.appel('POST', '/api/v1/chats/new', {'chat': conversation, 'folder_id': None})
    if statut in (401, 403):
        raise _Echec('cle_refusee', 'cle_refusee')
    ident = str((corps or {}).get('id') or '') if isinstance(corps, dict) else ''
    if statut != 200 or not ID_CHAT.fullmatch(ident):
        raise _Echec('en_file', 'openwebui_injoignable')
    return ident


def _conversation(desk, c, ligne, o, recreer=False):
    """Identifiant de la conversation cible (dédiée ou de travail), créée si elle n'existe pas ou plus ; ``''`` : pas de conversation de travail."""
    from . import openwebui_liens56113 as L
    owner, matter = ligne['owner'], ligne['matter']
    if ligne['cible'] == 'dediee':
        if not recreer:
            r = desk.db.execute('SELECT chat_id FROM %s WHERE owner=? AND origin=? AND matter=?' % DEDIEES, (owner, o, matter)).fetchone()
            if r:
                return r[0]
        ident = _creer(desk, c, owner, o, matter, titre_dediee(desk, matter), matter)
        desk.db.execute('INSERT OR REPLACE INTO %s VALUES(?,?,?,?,?)' % DEDIEES, (owner, o, matter, ident, desk.now()))
        desk.db.commit()
        if matter:
            L.lier(desk, owner, o, ident, matter, 'axiorhub', 'confirme', titre_dediee(desk, matter))
        return ident
    from .conversations56112 import TABLE as PRINCIPALE, ensure_schema as schema_principal
    schema_principal(desk)
    r = desk.db.execute('SELECT chat_id FROM %s WHERE owner=? AND matter=? AND origin=?' % PRINCIPALE, (owner, matter, o)).fetchone()
    if r and not recreer:
        return r[0]
    if not r:
        return ''   # la personne n'a jamais ouvert la conversation de travail de ce dossier : seule la conversation dédiée reçoit la copie
    from .common import load_matters, matter_display
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(matter)), None)
    if not m:
        return ''
    ident = _creer(desk, c, owner, o, matter, ('Dossier ' + matter_display(m))[:200], matter)
    desk.db.execute('INSERT OR REPLACE INTO %s VALUES(?,?,?,?,?)' % PRINCIPALE, (owner, matter, o, ident, desk.now()))
    desk.db.commit()
    L.lier(desk, owner, o, ident, matter, 'axiorhub', 'confirme', ('Dossier ' + matter_display(m))[:200])
    return ident


def _traiter(desk, ligne, c, base, cle):
    from .conversations56112 import _cle_valide, origine
    o = origine(base)
    question, reponse = _contenu(desk, ligne)
    for recreer in (False, True):
        chat_id = _conversation(desk, c, ligne, o, recreer)
        if not chat_id:
            return 'sans_objet', '', ''
        if _ecrire(c, chat_id, ligne, question, reponse):
            return 'fait', '', chat_id
        if not _cle_valide(base, cle):
            raise _Echec('cle_refusee', 'cle_refusee')
    raise _Echec('en_file', 'conversation_introuvable')


def _planifier(desk, reponse_id, essai, quand):
    try:
        jid = desk.enqueue(TRAVAIL, {'reponse': int(reponse_id), 'essai': int(essai)}, origin='automatic')
        desk.db.execute("UPDATE jobs SET not_before=? WHERE id=? AND status='pending'", (quand, jid))
        desk.db.commit()
    except Stop:
        pass


def job(desk, args):
    """Écrit dans Open WebUI les copies en file d'une réponse (``{'reponse'[, 'essai']}``) ; le résultat ne contient ni texte ni secret."""
    from .conversations56112 import adresse, cle_api, client
    from .openwebui_reglage56112 import ErreurOpenWebUI
    ensure_schema(desk)
    if (args or {}).get('retrait'):
        return _retrait(desk, args)
    reponse_id = int((args or {}).get('reponse') or 0)
    lignes = [dict(r) for r in desk.db.execute("SELECT * FROM %s WHERE reponse_id=? AND etat='en_file' ORDER BY id" % TABLE, (reponse_id,))]
    base = adresse(desk)
    resultats = {}
    replanifier = None
    for ligne in lignes:
        etat, erreur, chat_id = 'en_file', '', ligne['chat_id']
        cle = cle_api(desk, ligne['owner'])
        question, reponse = _contenu(desk, ligne)
        if fil_supprime(desk, ligne['thread_id']) or not question.strip() or not reponse.strip():
            etat, erreur = 'annule', 'discussion_supprimee'   # supprimée ou purgée entre-temps : jamais écrite (ni vide)
        elif not base:
            etat, erreur = 'abandonne', 'openwebui_non_configure'
        elif not cle:
            etat, erreur = 'sans_cle', 'sans_cle'
        else:
            try:
                etat, erreur, chat_id = _traiter(desk, ligne, client(base, cle), base, cle)
            except _Echec as ex:
                etat, erreur = ex.etat, ex.code
            except ErreurOpenWebUI as ex:
                code = str(ex).split(':')[0]
                etat, erreur = ('en_file', code) if code == 'openwebui_injoignable' else ('refuse_politique', code) if code in (
                    'destination_non_autorisee', 'destination_introuvable') else ('echec', code)
            except Stop as ex:
                etat, erreur = 'refuse_politique', str(ex).split(':')[0]
        essais = int(ligne['essais']) + (1 if etat == 'en_file' else 0)
        prochain = ''
        if etat == 'en_file':
            age = (_maintenant() - datetime.fromisoformat(ligne['created'])).total_seconds()
            if age >= ABANDON:
                etat = 'abandonne'
            else:
                prochain = (_maintenant() + timedelta(seconds=DELAIS[min(essais - 1, len(DELAIS) - 1)])).isoformat()
                replanifier = min(replanifier or prochain, prochain)
        desk.db.execute('UPDATE %s SET etat=?, essais=?, prochain=?, erreur=?, chat_id=?, updated=? WHERE id=?' % TABLE,
                        (etat, essais, prochain, erreur, chat_id or '', desk.now(), ligne['id']))
        desk.db.commit()
        resultats[ligne['cible']] = etat
    if replanifier:
        _planifier(desk, reponse_id, int((args or {}).get('essai') or 0) + 1, replanifier)
    return {'reponse': reponse_id, 'cibles': resultats}


# ------------------------------------------------------------------------------------------------ compteur, nouvel essai, réglage
def non_reportes(desk, owner):
    """Nombre d'échanges de ``owner`` pas encore reportés après au moins un essai (ou abandonnés)."""
    if not desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return 0
    return desk.db.execute("SELECT COUNT(DISTINCT reponse_id) FROM %s WHERE owner=? AND (etat='abandonne' OR (etat='en_file' AND essais>0))" % TABLE,
                           (owner,)).fetchone()[0]


def reessayer(desk, qui, data):
    from .openwebui_comptes56113 import une_fois
    owner = qui[0]

    def faire():
        ensure_schema(desk)
        ids = [r[0] for r in desk.db.execute("SELECT DISTINCT reponse_id FROM %s WHERE owner=? AND (etat='abandonne' OR (etat='en_file' AND essais>0))"
                                             % TABLE, (owner,))]
        desk.db.execute("UPDATE %s SET etat='en_file', essais=0, created=?, prochain='', updated=? WHERE owner=? AND (etat='abandonne' OR (etat='en_file' AND essais>0))"
                        % TABLE, (desk.now(), desk.now(), owner))
        desk.db.commit()
        for rid in ids:
            try:
                desk.enqueue(TRAVAIL, {'reponse': rid, 'essai': 0, 'relance': secrets.token_hex(4)}, origin='user')
            except Stop:
                pass
        return {'relances': len(ids), 'message': '%d échange(s) remis en file pour Open WebUI.' % len(ids)}
    return une_fois(desk, owner, data.get('cle'), 'openwebui56113_miroir_reessayer', {}, faire)


def regler(desk, qui, data):
    from .openwebui_comptes56113 import une_fois
    valeur = data.get('actif')
    if type(valeur) is not bool:
        raise Stop('valeur_invalide')

    def faire():
        desk.setting(REGLAGE, {'actif': valeur, 'par': qui[0], 'at': desk.now()})
        desk.audit('openwebui56113_miroir_reglage', {'actif': valeur})
        return {'actif': valeur, 'message': 'Copie des instructions dans Open WebUI ' + ('activée.' if valeur else 'coupée.')}
    return une_fois(desk, qui[0], data.get('cle'), 'openwebui56113_miroir_reglage', {'actif': valeur}, faire)


ROUTES = {'miroir/reessayer': ('POST', ('administrateur', 'avocat', 'assistant')), 'miroir/reglage': ('POST', ('administrateur',))}


def allowed(role, method, reste):
    r = ROUTES.get(str(reste or '').split('?', 1)[0])
    return bool(r) and r[0] == method and role in r[1]


def api(env, desk, auth, reste, method, qui):
    from .openwebui_comptes56113 import MESSAGES as M2, STATUTS as S2, _json
    reste = str(reste or '').split('?', 1)[0].strip('/')
    r = ROUTES.get(reste)
    if not r or r[0] != method:
        return _json({'error': 'introuvable', 'message': M2['introuvable']}, S2['introuvable'])
    if qui[1] not in r[1]:
        return _json({'error': 'role_insuffisant', 'message': M2['role_insuffisant']}, S2['role_insuffisant'])
    try:
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth) or {}
        return _json(reessayer(desk, qui, data) if reste == 'miroir/reessayer' else regler(desk, qui, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': M2.get(code, 'Valeur refusée.' if code == 'valeur_invalide' else code.replace('_', ' '))},
                     S2.get(code, '400 Bad Request'))


def compteur_html(desk, owner):
    """Page Conversations IA : « N échanges non reportés — Réessayer » et copies de discussions supprimées encore à retirer."""
    n, restes = non_reportes(desk, owner), a_retirer(desk, owner)
    reste = ('<div class="cv113-miroir" role="status"><span>%d copie(s) de discussions supprimées encore présente(s) dans Open WebUI : leur '
             'retrait sera réessayé</span></div>' % restes) if restes else ''
    if not n:
        return reste
    return reste + ('<div class="cv113-miroir" role="status"><span>%d échange(s) avec l’agent AxiorHub non reporté(s) dans Open WebUI</span>' % n +
            '<form class="m5-form" data-api="m56113/openwebui/miroir/reessayer" data-reload><input type="hidden" name="cle" value="' +
            e(secrets.token_urlsafe(18), quote=True) + '"><button class="ax-btn ghost" type="submit">Réessayer</button></form></div>')


def reglage_html(desk):
    """Carte Open WebUI des Paramètres (administrateur) : couper ou rétablir la copie des instructions."""
    on = actif(desk)
    return ('<div class="cv113-miroir-reglage"><h4>Copie des instructions de l’agent AxiorHub</h4><p class="cv112-aide">' +
            ('Activée : chaque instruction donnée à l’agent AxiorHub et sa réponse sont recopiées dans Open WebUI (conversation dédiée au dossier '
             'et conversation de travail), avec la clé de la personne.' if on else 'Coupée : rien n’est recopié dans Open WebUI.') +
            '</p><form class="m5-form" data-api="m56113/openwebui/miroir/reglage" data-reload><input type="hidden" name="cle" value="' +
            e(secrets.token_urlsafe(18), quote=True) + '"><label><input type="checkbox" name="actif"' + (' checked' if on else '') +
            '> <span>Recopier les instructions dans Open WebUI</span></label><button class="ax-btn ghost" type="submit">Enregistrer</button></form></div>')

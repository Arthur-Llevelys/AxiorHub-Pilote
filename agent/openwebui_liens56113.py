"""5.6.113 (lot 4) : conversations Open WebUI rattachées au bon dossier.

Chaque personne a, dans Open WebUI, un dossier par dossier AxiorHub (créé automatiquement, ``POST /api/v1/folders/``, nommé « référence -
nom du client », ex. fictif « DOS-001 - MARTIN ») et un dossier « Général » pour ce qui n'a pas de dossier. Les dossiers Open WebUI
appartiennent à une personne : ils sont créés et lus avec SA clé d'API, jamais avec la clé d'administrateur.

Rattachement (table ``openwebui_liens_v56113`` ; la conversation de travail de la 5.6.112, table ``openwebui_conversations_v56112``, reste
la conversation principale), du plus sûr au moins sûr :
1. conversation créée par AxiorHub → confirmée (``axiorhub``) ;
2. conversation rangée dans le dossier Open WebUI du dossier (dossier créé par AxiorHub, ou associé à la main) → confirmée (``dossier_owui``) ;
3. outil AxiorHub appelé depuis la conversation pour un dossier (l'outil transmet l'identifiant de la conversation et l'adresse de la
   personne ; le serveur revérifie que la personne a accès au dossier, sinon refus neutre) → confirmée (``outil``) ;
4. référence de dossier (identifiant ou référence exacte, type ``DOS-001``) dans le titre ou le premier message → seulement PROPOSÉE
   (``reference``) ; jamais sur un simple nom de client.
Un dossier que la personne ne peut pas lire n'est jamais proposé ni confirmé. Un rejet (« Pas ce dossier ») n'est JAMAIS reproposé
(table ``openwebui_rejets_v56113``). Un rattachement fait à la main (``manuel``) n'est jamais remplacé par un signal automatique.

Balayage en arrière-plan (travail ``openwebui_liens56113``) avec la clé de la personne : ``GET /api/v1/chats/?page=N&include_folders=true``
(du plus récent au plus ancien, arrêt au curseur ``updated_at`` du balayage précédent), lecture du premier message des seules conversations
nouvelles ou modifiées ; une conversation supprimée dans Open WebUI (relue : 401 ou 404, la clé restant valable) perd son rattachement.

Correction : onglet du dossier (conversations rattachées, « Pas ce dossier », « Rattacher à… » limité aux dossiers accessibles) et page
Conversations IA (rubrique « Non classées »). Après correction : la conversation est rangée dans le dossier Open WebUI correspondant
(``POST /api/v1/chats/{id}/folder``), « Général » après un rejet ; audit. Routes ``/api440/m56113/openwebui/liens/rattacher`` et
``…/liens/rejeter`` (trois rôles, CSRF, clé d'idempotence, 404 neutre pour un dossier ou une conversation absents ou interdits, no-store).

5.6.116 (lot L4, P1 à P3) : avant chaque balayage, les projets de la personne sont tenus à jour (``projets_owui56116`` : un projet par dossier
en cours, instructions délimitées). Une conversation déplacée par la personne dans le projet d'un autre dossier suit au balayage suivant
(même rattachée à la main : le déplacement est son geste le plus récent, sauf rejet de ce dossier) ; déplacée dans « Général », elle n'est
plus rattachée ; elle cesse d'être la conversation principale de l'ancien dossier.
"""
import hashlib
from html import escape as e
import json
import re
import secrets
from urllib.parse import quote

from .common import Stop

TABLE = 'openwebui_liens_v56113'
REJETS = 'openwebui_rejets_v56113'
DOSSIERS = 'openwebui_dossiers_v56113'
TRAVAIL = 'openwebui_liens56113'
SCHEMA = ('CREATE TABLE IF NOT EXISTS openwebui_liens_v56113(owner TEXT NOT NULL, origin TEXT NOT NULL, chat_id TEXT NOT NULL, matter TEXT NOT NULL DEFAULT \'\', '
          'source TEXT NOT NULL DEFAULT \'\', etat TEXT NOT NULL, titre TEXT NOT NULL DEFAULT \'\', updated TEXT NOT NULL, verifie TEXT NOT NULL DEFAULT \'\', '
          'PRIMARY KEY(owner, origin, chat_id));\n'
          'CREATE INDEX IF NOT EXISTS openwebui_liens_v56113_dossier ON openwebui_liens_v56113(owner, origin, matter);\n'
          'CREATE TABLE IF NOT EXISTS openwebui_rejets_v56113(owner TEXT NOT NULL, origin TEXT NOT NULL, chat_id TEXT NOT NULL, matter TEXT NOT NULL, '
          'created TEXT NOT NULL, PRIMARY KEY(owner, origin, chat_id, matter));\n'
          'CREATE TABLE IF NOT EXISTS openwebui_dossiers_v56113(owner TEXT NOT NULL, origin TEXT NOT NULL, matter TEXT NOT NULL, folder_id TEXT NOT NULL, '
          'nom TEXT NOT NULL, created TEXT NOT NULL, PRIMARY KEY(owner, origin, matter));')
GENERAL = 'Général'
ID_CHAT = re.compile(r'[A-Za-z0-9\-]{8,80}')
ID_DOSSIER = re.compile(r'[A-Za-z0-9_.:\-]{1,200}')
ROLES = ('administrateur', 'avocat', 'assistant')
ROUTES = {'liens/rattacher': 'POST', 'liens/rejeter': 'POST'}
PAGES_MAX = 20
DETAILS_MAX = 60
VERIFICATIONS_MAX = 30
REVERIFICATION = 86400   # une conversation rattachée est relue au plus une fois par jour (suppression dans Open WebUI)
DELAI_BALAYAGE = 600
LIBELLES = {'axiorhub': 'créée par AxiorHub', 'dossier_owui': 'rangée dans le dossier Open WebUI', 'outil': 'outil AxiorHub appelé pour ce dossier',
            'reference': 'référence du dossier trouvée', 'manuel': 'rattachée à la main'}
MESSAGES = {'introuvable': 'Conversation ou dossier introuvable.', 'sans_cle': 'Votre clé d’API Open WebUI n’est pas enregistrée.'}


def ensure_schema(desk):
    from .openwebui_comptes56113 import schema
    schema(desk, SCHEMA)   # jamais executescript (validation implicite de la transaction de l'appelant)


def _table_existe(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone())


def nom_dossier(m):
    """« référence - nom du client » (ex. fictif « DOS-001 - MARTIN »), d'après la fiche du dossier."""
    refs = [str(x) for x in (m.get('references') or []) if str(x or '').strip()]
    ref = refs[0] if refs else str(m.get('id') or '')
    client = str(m.get('client_name') or '').strip()
    return ((ref + ' - ' + client) if client and client.lower() not in ref.lower() else ref)[:200] or 'Dossier'


# ------------------------------------------------------------------------------------------------ rattachements
def _ligne(desk, owner, origin, chat):
    r = desk.db.execute('SELECT * FROM %s WHERE owner=? AND origin=? AND chat_id=?' % TABLE, (owner, origin, chat)).fetchone()
    return dict(r) if r else None


def rejete(desk, owner, origin, chat, matter):
    return bool(desk.db.execute('SELECT 1 FROM %s WHERE owner=? AND origin=? AND chat_id=? AND matter=?' % REJETS, (owner, origin, chat, matter)).fetchone())


def lier(desk, owner, origin, chat, matter, source, etat='confirme', titre=None):
    """Enregistre un rattachement selon les règles de priorité ; rend True s'il a été posé."""
    chat = str(chat or '')
    if not ID_CHAT.fullmatch(chat) or not owner or not origin:
        return False
    ensure_schema(desk)
    actuel = _ligne(desk, owner, origin, chat)
    if source != 'manuel':
        if matter and rejete(desk, owner, origin, chat, matter):
            return False
        if actuel and actuel['source'] == 'manuel' and actuel['etat'] == 'confirme':
            return False
        if actuel and actuel['etat'] == 'confirme' and etat in ('propose', 'non_classe'):
            return False
        if actuel and actuel['etat'] == 'propose' and etat == 'non_classe':
            return False
        if actuel and actuel['matter'] == matter and actuel['etat'] == etat and (titre is None or titre == actuel['titre']):
            return False
    if source != 'manuel' and actuel and actuel['matter'] == (matter or '') and actuel['etat'] == etat:
        source = actuel['source']   # même rattachement, seul le titre a changé : la provenance d'origine est gardée (essai réel)
    titre = (actuel or {}).get('titre', '') if titre is None else str(titre)[:300]
    desk.db.execute('INSERT OR REPLACE INTO %s(owner,origin,chat_id,matter,source,etat,titre,updated,verifie) VALUES(?,?,?,?,?,?,?,?,?)' % TABLE,
                    (owner, origin, chat, matter or '', source, etat, titre, desk.now(), (actuel or {}).get('verifie') or desk.now()))
    desk.db.commit()
    if etat == 'confirme' and (not actuel or actuel['matter'] != matter or actuel['etat'] != 'confirme'):
        desk.audit('openwebui56113_lien', {'owner': owner, 'matter': matter, 'source': source})
    return True


def retirer(desk, owner, origin, chat):
    """Conversation supprimée dans Open WebUI : rattachement retiré (et conversation principale oubliée)."""
    from .conversations56112 import TABLE as PRINCIPALE, ensure_schema as schema_principal
    ensure_schema(desk)
    schema_principal(desk)
    desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=?' % TABLE, (owner, origin, chat))
    desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=?' % PRINCIPALE, (owner, origin, chat))
    desk.db.commit()


def conversations_du_dossier(desk, owner, origin, matter):
    """Conversations de ``owner`` rattachées ou proposées pour ce dossier (lecture seule ; la conversation principale de la 5.6.112 comprise)."""
    from .conversations56112 import TABLE as PRINCIPALE
    out = {}
    if desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (PRINCIPALE,)).fetchone():
        for r in desk.db.execute('SELECT chat_id FROM %s WHERE owner=? AND origin=? AND matter=?' % PRINCIPALE, (owner, origin, matter)):
            out[r['chat_id']] = {'chat_id': r['chat_id'], 'matter': matter, 'source': 'axiorhub', 'etat': 'confirme', 'titre': '', 'principale': True}
    if _table_existe(desk):
        for r in desk.db.execute("SELECT * FROM %s WHERE owner=? AND origin=? AND matter=? AND etat IN ('confirme','propose') ORDER BY updated DESC LIMIT 200"
                                 % TABLE, (owner, origin, matter)):
            out[r['chat_id']] = dict(dict(r), principale=r['chat_id'] in out)
    return list(out.values())


def non_classees(desk, owner, origin):
    if not _table_existe(desk):
        return []
    return [dict(r) for r in desk.db.execute("SELECT * FROM %s WHERE owner=? AND origin=? AND etat IN ('non_classe','propose') ORDER BY updated DESC LIMIT 100"
                                             % TABLE, (owner, origin))]


# ------------------------------------------------------------------------------------------------ dossiers Open WebUI de la personne
def _exiger(c, methode, chemin, corps=None):
    from .openwebui_reglage56112 import ErreurOpenWebUI
    statut, data = c.appel(methode, chemin, corps)
    if statut in (401, 403):
        raise ErreurOpenWebUI('cle_refusee')
    if statut >= 500:
        raise ErreurOpenWebUI('openwebui_injoignable')
    return statut, data


def dossier_owui(desk, c, owner, origin, matter, nom):
    """Identifiant du dossier Open WebUI de ``owner`` pour ``matter`` (``''`` : « Général »), créé s'il n'existe pas ; idempotent (un dossier de
    même nom à la racine, créé à la main, est repris). ``None`` si Open WebUI refuse."""
    ensure_schema(desk)
    r = desk.db.execute('SELECT folder_id FROM %s WHERE owner=? AND origin=? AND matter=?' % DOSSIERS, (owner, origin, matter)).fetchone()
    if r:
        return r[0]

    def chercher():
        statut, liste = _exiger(c, 'GET', '/api/v1/folders/')
        if statut != 200 or not isinstance(liste, list):
            return None
        for f in liste:
            if isinstance(f, dict) and str(f.get('name') or '') == nom and not f.get('parent_id') and ID_DOSSIER.fullmatch(str(f.get('id') or '')):
                return str(f['id'])
        return ''
    fid = chercher()
    if fid is None:
        return None
    if not fid:
        statut, cree = _exiger(c, 'POST', '/api/v1/folders/', {'name': nom})
        fid = str((cree or {}).get('id') or '') if statut == 200 and isinstance(cree, dict) else ''
        if not ID_DOSSIER.fullmatch(fid):
            fid = chercher() or ''   # créé entre-temps (deux onglets) : repris
        if not fid:
            return None
    desk.db.execute('INSERT OR REPLACE INTO %s VALUES(?,?,?,?,?,?)' % DOSSIERS, (owner, origin, matter, fid, nom, desk.now()))
    desk.db.commit()
    return fid


def _oublier_dossier(desk, owner, origin, matter):
    desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND matter=?' % DOSSIERS, (owner, origin, matter))
    desk.db.commit()


def nom_pour(desk, matter):
    if not matter:
        return GENERAL
    from .common import load_matters
    m = next((x for x in load_matters(desk.c) if str(x['id']) == str(matter)), None)
    return nom_dossier(m) if m else str(matter)


def deplacer(desk, c, owner, origin, chat, matter):
    """Range la conversation dans le dossier Open WebUI de ``matter`` (« Général » si vide) ; un dossier disparu est recréé une fois."""
    for _ in range(2):
        fid = dossier_owui(desk, c, owner, origin, matter, nom_pour(desk, matter))
        if not fid:
            return False
        statut, _r = _exiger(c, 'POST', '/api/v1/chats/%s/folder' % quote(chat, safe=''), {'folder_id': fid})
        if statut == 200:
            return True
        if statut != 404:
            return False
        _oublier_dossier(desk, owner, origin, matter)
    return False


# ------------------------------------------------------------------------------------------------ personne et droits
def personne(desk, courriel=None, owner=None):
    """(owner, rôle) d'après l'annuaire local (comptes) ou les membres vus ; ``(None, None)`` si inconnue."""
    from .openwebui_comptes56113 import comptes_axiorhub
    comptes = comptes_axiorhub(desk)
    if owner and owner in comptes:
        return owner, comptes[owner]['role'] if comptes[owner]['actif'] else None
    if courriel:
        for o, cpt in comptes.items():
            if str(cpt.get('email') or '').lower() == str(courriel).lower():
                return o, cpt['role'] if cpt['actif'] else None
    try:
        from .membres5650 import directory
        membres = directory(desk)
    except Exception:   # noqa: BLE001
        membres = {}
    cle = owner or courriel
    if cle and cle in membres:
        return cle, str(membres[cle].get('role') or 'assistant')
    return None, None


def peut_lire(desk, owner, role, matter):
    if not owner or not role:
        return False
    from .conversation56111 import dossier
    try:
        dossier(desk, (owner, role), matter)
    except Stop:
        return False
    return True


# ------------------------------------------------------------------------------------------------ signal 3 : outil AxiorHub
CHAMP_DOSSIER = re.compile(r'/(?:matters|assistance/comparables)/([A-Za-z0-9_-]{1,80})(?:/|$)')
CLES_DOSSIER = ('matter', 'matter_id', 'reference_dossier', 'dossier')
IDENTIFIANT = re.compile(r'(?:[a-f0-9]{32}|[a-f0-9]{64})')   # identifiants aléatoires : uniques d'une table à l'autre
TRAVAIL_API = re.compile(r'/jobs/(\d{1,12})(?:/|$)')
_TABLES = {}
COLONNES_DOSSIER = ('matter', 'matter_id', 'matter_ref', 'dossier', 'dossier_id')
EN_TETES = ('HTTP_X_OWUI_CHAT_ID', 'HTTP_X_OWUI_USER_EMAIL', 'HTTP_X_OWUI_TOOL')
ECRITURE_ASSISTANT = ('/assistant', '/search', '/navigateur/confier')   # 5.6.124 (lot 3) : l'assistant confie aussi une tâche au navigateur


def _tables_a_dossier(desk):
    """[(table, colonne du dossier)] des tables qui ont un identifiant ``id`` et une colonne de dossier : objets désignés dans l'adresse
    (gardé 5 minutes par base)."""
    import time
    cle = str(desk.c.get('state_dir'))
    deja = _TABLES.get(cle)
    if deja and time.time() - deja[0] < 300:
        return deja[1]
    out = []
    for (nom,) in desk.db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
        try:
            cols = {r[1] for r in desk.db.execute('PRAGMA table_info("%s")' % nom.replace('"', ''))}
        except Exception:   # noqa: BLE001
            continue
        col = next((c for c in COLONNES_DOSSIER if c in cols), '')
        if 'id' in cols and col:
            out.append((nom, col))
    _TABLES[cle] = (time.time(), out)
    return out


def dossiers_vises(desk, api_path, payload, query):
    """Dossiers désignés par la requête : adresse (``/matters/<id>``…), paramètres (``?matter=``…), corps, et objets désignés par leur
    identifiant dans l'adresse (travail, fil, projet… : leur dossier est relu dans la base)."""
    vus = set()
    m = CHAMP_DOSSIER.match(api_path or '')
    if m:
        vus.add(m.group(1))
    for source in (payload or {}, query or {}):
        if isinstance(source, dict):
            for cle in CLES_DOSSIER:
                v = source.get(cle)
                v = v[0] if isinstance(v, list) and v else v
                if isinstance(v, str) and v.strip():
                    vus.add(v.strip())
    t = TRAVAIL_API.match(api_path or '')
    if t:   # travail désigné par son numéro : son dossier (les numéros ne sont uniques que dans la file)
        r = desk.db.execute('SELECT matter_ref FROM jobs WHERE id=?', (int(t.group(1)),)).fetchone()
        if r and r[0]:
            vus.add(str(r[0]))
    ids = [seg for seg in str(api_path or '').split('/') if IDENTIFIANT.fullmatch(seg)]
    if ids:
        tables = _tables_a_dossier(desk)
        for ident in ids:
            for table, col in tables:
                try:
                    r = desk.db.execute('SELECT "%s" FROM "%s" WHERE id=? LIMIT 1' % (col, table), (ident,)).fetchone()
                except Exception:   # noqa: BLE001
                    continue
                if r and r[0]:
                    vus.add(str(r[0]))
    return vus


def garde_outil(cfg, env, api_path, payload, query=None):
    """Appel de l'API d'intégration (``/api/v1``). Les en-têtes ``X-OWUI-*`` de l'outil AxiorHub d'Open WebUI ne sont crus QUE si la requête a été
    authentifiée par le jeton de service réellement vérifié (``axiorhub.jeton_service``, posé par ``web.App.authenticate``) ; sinon ils sont
    retirés (session, jeton personnel : chacun reste soi-même). Avec la personne (outil 5.6.113) :
    - personne inconnue d'AxiorHub ou désactivée : refus ;
    - ses droits s'appliquent à TOUTE la requête : rôle (écritures : administrateur et avocat ; assistant : question et recherche), dossiers
      désignés (adresse, ``?matter=``, corps, objets par identifiant) relus avec ses droits (refus neutre), dossiers réservés masqués pour la
      suite du traitement (``membres5650``), réponse contrôlée (``controle_resultat``) ;
    - la conversation est rattachée au dossier visé (confirmée, ``outil``).
    L'outil 5.6.113 envoie toujours ``X-OWUI-Tool`` : sans personne, il est refusé. Sans ces en-têtes (autres intégrations au jeton du
    cabinet) : comportement inchangé. Rend ``{owner, role}`` ou ``None``."""
    # Distribution autonome et application Nextcloud : le frontal injecte le jeton de service POUR une personne connectée (en-tête d'identité
    # posé par lui) ; une telle requête n'est jamais l'outil : ses en-têtes X-OWUI-* sont retirés (sinon une personne agirait au nom d'une autre).
    if not env.get('axiorhub.jeton_service') or env.get('HTTP_X_AXIORHUB_USER'):
        for k in EN_TETES:
            env.pop(k, None)
        return None
    chat = str(env.get('HTTP_X_OWUI_CHAT_ID') or '').strip()
    courriel = str(env.get('HTTP_X_OWUI_USER_EMAIL') or '').strip()
    if not courriel:
        if env.get('HTTP_X_OWUI_TOOL'):
            raise Stop('personne_requise')   # outil 5.6.113 appelé sans la personne : jamais les droits du jeton du cabinet
        return None
    from .desk import Desk
    from . import membres5650
    d = Desk(cfg)
    try:
        owner, role = personne(d, courriel=courriel)
        if not owner or role not in ROLES:
            raise Stop('personne_inconnue')
        methode = str(env.get('REQUEST_METHOD') or 'GET')
        if methode not in ('GET', 'HEAD') and role not in ('administrateur', 'avocat') and api_path not in ECRITURE_ASSISTANT:
            raise Stop('role_insuffisant')
        vises = dossiers_vises(d, api_path, payload, query)
        for matter in vises:
            if not peut_lire(d, owner, role, matter):
                raise Stop('introuvable')
        membres5650.set_author(owner)
        membres5650.set_viewer_role(role)
        membres5650.set_viewer(membres5650.hidden_for(d.c['state_dir'], owner, role))
        from .conversations56112 import adresse, origine
        base = adresse(d)
        if base and ID_CHAT.fullmatch(chat) and len(vises) == 1:
            lier(d, owner, origine(base), chat, next(iter(vises)), 'outil', 'confirme')
        return {'owner': owner, 'role': role}
    finally:
        d.db.close()


def controle_resultat(cfg, personne_, result):
    """Réponse destinée à l'outil pour une personne : un dossier qu'elle ne peut pas lire n'y figure jamais (refus neutre)."""
    if not personne_ or not isinstance(result, dict):
        return result
    vus = {str(result.get(k)).strip() for k in CLES_DOSSIER if isinstance(result.get(k), str) and result.get(k).strip()}
    if not vus:
        return result
    from .desk import Desk
    d = Desk(cfg)
    try:
        for matter in vus:
            if not peut_lire(d, personne_['owner'], personne_['role'], matter):
                raise Stop('introuvable')
    finally:
        d.db.close()
    return result


# ------------------------------------------------------------------------------------------------ balayage (clé de la personne)
def _references(desk):
    """{référence: dossier} : identifiants et références des dossiers (au moins un chiffre, 4 caractères), jamais les noms de client."""
    from .common import load_matters
    out = {}
    for m in load_matters(desk.c):
        for ref in [m.get('id')] + list(m.get('references') or []):
            ref = str(ref or '').strip()
            if len(ref) >= 4 and re.search(r'\d', ref):
                out.setdefault(ref, str(m['id']))
    return out


def _trouver_reference(texte, refs):
    trouves = {mid for ref, mid in refs.items() if re.search(r'(?<![A-Za-z0-9])' + re.escape(ref) + r'(?![A-Za-z0-9])', texte or '', re.I)}
    return trouves


def _premier_message(detail):
    chat = (detail or {}).get('chat') if isinstance(detail, dict) else None
    if not isinstance(chat, dict):
        return ''
    for msg in chat.get('messages') or []:
        if isinstance(msg, dict) and msg.get('role') == 'user':
            return str(msg.get('content') or '')[:4000]
    hist = ((chat.get('history') or {}).get('messages') or {}) if isinstance(chat.get('history'), dict) else {}
    racines = [x for x in hist.values() if isinstance(x, dict) and x.get('role') == 'user' and not x.get('parentId')]
    return str(racines[0].get('content') or '')[:4000] if racines else ''


def _cle_curseur(owner, origin):
    return 'openwebui56113:balayage:' + hashlib.sha256((owner + '|' + origin).encode('utf-8')).hexdigest()[:32]


def balayer(desk, owner, c=None):
    """Balayage des conversations de ``owner`` avec SA clé d'API. Rend un résumé sans contenu."""
    from .conversations56112 import TABLE as PRINCIPALE, _cle_valide, adresse, cle_api, client, ensure_schema as schema_principal, origine
    base = adresse(desk)
    if not base:
        return {'etat': 'non_configure'}
    cle = cle_api(desk, owner)
    if not cle:
        return {'etat': 'sans_cle'}
    c = c or client(base, cle)
    o = origine(base)
    ensure_schema(desk)
    schema_principal(desk)
    role = personne(desk, owner=owner)[1] or 'assistant'
    for r in desk.db.execute('SELECT chat_id, matter FROM %s WHERE owner=? AND origin=?' % PRINCIPALE, (owner, o)).fetchall():
        lier(desk, owner, o, r['chat_id'], r['matter'], 'axiorhub', 'confirme')
    dossiers = {r['folder_id']: r['matter'] for r in desk.db.execute('SELECT folder_id, matter FROM %s WHERE owner=? AND origin=?' % DOSSIERS, (owner, o))}
    try:
        from .workstation import ensure_schema as schema_poste
        schema_poste(desk)
        for r in desk.db.execute('SELECT matter, folder_id, folder_url FROM matter_workspace_links_v310'):
            if origine(r['folder_url']) == o:
                dossiers.setdefault(str(r['folder_id']), str(r['matter']))
    except Exception:   # noqa: BLE001 — association manuelle illisible : seuls les dossiers créés par AxiorHub comptent
        pass
    refs = _references(desk)
    etat_curseur = desk.settings(_cle_curseur(owner, o), {}) or {}
    curseur = int(etat_curseur.get('updated_at') or 0)
    vus, nouveaux, plus_recent = set(), [], curseur
    try:
        fini = False
        for page in range(1, PAGES_MAX + 1):
            statut, liste = _exiger(c, 'GET', '/api/v1/chats/?page=%d&include_folders=true' % page)
            if statut != 200 or not isinstance(liste, list) or not liste:
                break
            for ch in liste:
                if not isinstance(ch, dict) or not ID_CHAT.fullmatch(str(ch.get('id') or '')):
                    continue
                vus.add(str(ch['id']))
                maj = int(ch.get('updated_at') or 0)
                if maj <= curseur:
                    fini = True
                    break
                nouveaux.append(ch)
                plus_recent = max(plus_recent, maj)
            if fini:
                break
        resume = {'lues': len(nouveaux), 'confirmees': 0, 'proposees': 0, 'retirees': 0, 'deplacees': 0}
        for ch in nouveaux[:DETAILS_MAX]:
            ident, titre = str(ch['id']), str(ch.get('title') or '')
            detail = None
            if 'folder_id' in ch:
                fid = str(ch.get('folder_id') or '')
            else:   # 0.13.5 (essai réel) : la liste ne donne pas le dossier Open WebUI ; il est lu dans la conversation (au plus DETAILS_MAX)
                statut, lu = _exiger(c, 'GET', '/api/v1/chats/' + quote(ident, safe=''))
                detail = lu if statut == 200 and isinstance(lu, dict) else None
                fid = str((detail or {}).get('folder_id') or '')
            matter = dossiers.get(fid) if fid else None
            if matter and peut_lire(desk, owner, role, matter):
                _deplacement_manuel(desk, owner, o, ident, matter)
                if lier(desk, owner, o, ident, matter, 'dossier_owui', 'confirme', titre):
                    resume['confirmees'] += 1
                    _suivre_deplacement(desk, owner, o, ident, matter)
                continue
            if fid and fid in dossiers and dossiers[fid] == '' and _sortir_du_projet(desk, owner, o, ident, titre):
                resume['deplacees'] += 1   # 5.6.116 (P3) : déplacée dans « Général »
                continue
            trouves = {x for x in _trouver_reference(titre, refs) if peut_lire(desk, owner, role, x)}
            if not trouves:
                if detail is None:
                    statut, lu = _exiger(c, 'GET', '/api/v1/chats/' + quote(ident, safe=''))
                    detail = lu if statut == 200 and isinstance(lu, dict) else None
                if detail is not None:
                    trouves = {x for x in _trouver_reference(_premier_message(detail), refs) if peut_lire(desk, owner, role, x)}
            trouves = {x for x in trouves if not rejete(desk, owner, o, ident, x)}
            if len(trouves) == 1:
                if lier(desk, owner, o, ident, trouves.pop(), 'reference', 'propose', titre):
                    resume['proposees'] += 1
            else:
                lier(desk, owner, o, ident, '', '', 'non_classe', titre)
        # conversations supprimées dans Open WebUI : rattachement retiré (0.13.5 : 401 aussi pour une conversation supprimée)
        cle_ok = None
        from datetime import datetime, timedelta, timezone
        limite = (datetime.now(timezone.utc) - timedelta(seconds=REVERIFICATION)).isoformat()
        for r in desk.db.execute("SELECT chat_id FROM %s WHERE owner=? AND origin=? AND verifie<? ORDER BY verifie LIMIT ?" % TABLE,
                                 (owner, o, limite, VERIFICATIONS_MAX)).fetchall():
            if r['chat_id'] in vus:
                continue
            statut, _d = c.appel('GET', '/api/v1/chats/' + quote(r['chat_id'], safe=''))
            if statut == 200:
                desk.db.execute('UPDATE %s SET verifie=? WHERE owner=? AND origin=? AND chat_id=?' % TABLE, (desk.now(), owner, o, r['chat_id']))
                desk.db.commit()
                continue
            if statut in (401, 403, 404):
                if statut != 404 and cle_ok is None:
                    cle_ok = _cle_valide(base, cle)
                if statut == 404 or cle_ok:
                    retirer(desk, owner, o, r['chat_id'])
                    resume['retirees'] += 1
                    continue
                return dict(resume, etat='cle_refusee')
    except Stop as ex:
        return {'etat': str(ex).split(':')[0]}
    desk.setting(_cle_curseur(owner, o), {'updated_at': plus_recent, 'at': desk.now()})
    return dict(resume, etat='fait')


def _suivre_deplacement(desk, owner, origin, chat, matter):
    """5.6.116 (P3) : conversation rangée dans le projet d'un AUTRE dossier : si elle était la conversation principale de l'ancien dossier
    (5.6.112), elle ne l'est plus (sinon le balayage suivant la rattacherait de nouveau à l'ancien dossier)."""
    from .conversations56112 import TABLE as PRINCIPALE, ensure_schema as schema_principal
    schema_principal(desk)
    n = desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=? AND matter<>?' % PRINCIPALE, (owner, origin, chat, matter)).rowcount
    desk.db.commit()
    if n:
        desk.audit('openwebui56116_deplacement', {'owner': owner, 'matter': matter})


def _deplacement_manuel(desk, owner, origin, chat, matter):
    """5.6.116 (P3) : conversation rattachée à la main, puis déplacée par la personne dans le projet d'un autre dossier : le déplacement, plus
    récent et fait par elle, l'emporte (sauf si elle avait rejeté ce dossier pour cette conversation)."""
    actuel = _ligne(desk, owner, origin, chat)
    if (actuel and actuel['source'] == 'manuel' and actuel['etat'] == 'confirme' and actuel['matter'] and actuel['matter'] != matter
            and not rejete(desk, owner, origin, chat, matter)):
        desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=?' % TABLE, (owner, origin, chat))
        desk.db.commit()


def _sortir_du_projet(desk, owner, origin, chat, titre):
    """5.6.116 (P3) : conversation rattachée, puis déplacée par la personne dans le dossier « Général » : son rattachement la suit (elle
    n'est plus rattachée à son ancien dossier). Rend True si le rattachement a changé."""
    from .conversations56112 import TABLE as PRINCIPALE, ensure_schema as schema_principal
    actuel = _ligne(desk, owner, origin, chat)
    if not actuel or actuel['etat'] != 'confirme' or not actuel['matter']:
        return False
    schema_principal(desk)
    desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=?' % PRINCIPALE, (owner, origin, chat))
    desk.db.execute('INSERT OR REPLACE INTO %s(owner,origin,chat_id,matter,source,etat,titre,updated,verifie) VALUES(?,?,?,?,?,?,?,?,?)' % TABLE,
                    (owner, origin, chat, '', '', 'non_classe', str(titre or actuel['titre'])[:300], desk.now(), actuel.get('verifie') or desk.now()))
    desk.db.commit()
    desk.audit('openwebui56116_deplacement', {'owner': owner, 'matter': ''})
    return True


def _projets(desk, owner):
    """5.6.116 (P1, P2) : projets Open WebUI de la personne tenus à jour avant le balayage ; jamais bloquant."""
    try:
        from .projets_owui56116 import resume_json, synchroniser
        return resume_json(synchroniser(desk, owner))
    except Exception:   # noqa: BLE001 — le balayage des conversations a lieu quoi qu'il arrive
        return {'etat': 'erreur'}


def job(desk, args):
    owner = str((args or {}).get('compte') or '')
    if not owner:
        return {'etat': 'sans_compte'}
    projets = _projets(desk, owner)   # 5.6.116 : d'abord les projets (tous les dossiers en cours connus du balayage, P3)
    return dict(balayer(desk, owner), projets=projets)


def planifier_balayage(desk, owner, delai=DELAI_BALAYAGE):
    """Affichage de la page Conversations IA ou d'un onglet de dossier : balayage mis en file au plus une fois par ``delai`` ; jamais d'erreur."""
    try:
        from .conversations56112 import adresse, cle_api, origine
        base = adresse(desk)
        if not base or not owner or not cle_api(desk, owner):
            return False
        import time
        cle = _cle_curseur(owner, origine(base)) + ':demande'
        derniere = float((desk.settings(cle, {}) or {}).get('t') or 0)
        if time.time() - derniere < delai:
            return False
        desk.setting(cle, {'t': time.time()})
        desk.enqueue(TRAVAIL, {'compte': owner}, origin='automatic')
        return True
    except Exception:   # noqa: BLE001
        return False


# ------------------------------------------------------------------------------------------------ correction
def _possede(desk, owner, origin, chat):
    from .conversations56112 import TABLE as PRINCIPALE
    if _table_existe(desk) and _ligne(desk, owner, origin, chat):
        return True
    try:
        return bool(desk.db.execute('SELECT 1 FROM %s WHERE owner=? AND origin=? AND chat_id=?' % PRINCIPALE, (owner, origin, chat)).fetchone())
    except Exception:   # noqa: BLE001
        return False


def _contexte(desk, qui, data):
    from .conversations56112 import adresse, origine
    owner, role = qui
    base = adresse(desk)
    if not base:
        raise Stop('openwebui_non_configure')
    o = origine(base)
    chat = str(data.get('chat_id') or '')
    if not ID_CHAT.fullmatch(chat) or not _possede(desk, owner, o, chat):
        raise Stop('introuvable')   # conversation d'une autre personne ou inconnue : même refus
    return owner, role, base, o, chat


def _client_de(desk, base, owner):
    from .conversations56112 import cle_api, client
    cle = cle_api(desk, owner)
    return client(base, cle) if cle else None


def rattacher(desk, qui, data):
    from .conversation56111 import dossier
    owner, role, base, o, chat = _contexte(desk, qui, data)
    _a, m = dossier(desk, (owner, role), str(data.get('dossier') or ''))
    matter = str(m['id'])
    from .openwebui_comptes56113 import une_fois

    def faire():
        ensure_schema(desk)
        desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=? AND matter=?' % REJETS, (owner, o, chat, matter))
        lier(desk, owner, o, chat, matter, 'manuel', 'confirme')
        range_ = False
        c = _client_de(desk, base, owner)
        if c is not None:
            try:
                range_ = deplacer(desk, c, owner, o, chat, matter)
            except Stop:
                range_ = False
        desk.audit('openwebui56113_lien_manuel', {'owner': owner, 'matter': matter, 'range': range_})
        return {'matter': matter, 'range': range_, 'message': 'Conversation rattachée au dossier.' if range_ else
                'Conversation rattachée au dossier ; Open WebUI ne l’a pas rangée dans le dossier correspondant.'}
    return une_fois(desk, owner, data.get('cle'), 'openwebui56113_rattacher', {'chat': chat, 'matter': matter}, faire)


def rejeter(desk, qui, data):
    from .conversations56112 import TABLE as PRINCIPALE, ensure_schema as schema_principal
    owner, role, base, o, chat = _contexte(desk, qui, data)
    schema_principal(desk)
    matter = str(data.get('dossier') or '')
    ligne = _ligne(desk, owner, o, chat) if _table_existe(desk) else None
    principale = desk.db.execute('SELECT 1 FROM %s WHERE owner=? AND origin=? AND chat_id=? AND matter=?' % PRINCIPALE, (owner, o, chat, matter)).fetchone()
    if not principale and not (ligne and ligne['matter'] == matter and ligne['etat'] in ('confirme', 'propose')):
        raise Stop('introuvable')
    from .openwebui_comptes56113 import une_fois

    def faire():
        ensure_schema(desk)
        desk.db.execute('INSERT OR IGNORE INTO %s VALUES(?,?,?,?,?)' % REJETS, (owner, o, chat, matter, desk.now()))
        desk.db.execute('DELETE FROM %s WHERE owner=? AND origin=? AND chat_id=? AND matter=?' % PRINCIPALE, (owner, o, chat, matter))
        desk.db.commit()
        lier(desk, owner, o, chat, '', 'manuel', 'non_classe')
        range_ = False
        c = _client_de(desk, base, owner)
        if c is not None:
            try:
                range_ = deplacer(desk, c, owner, o, chat, '')
            except Stop:
                range_ = False
        desk.audit('openwebui56113_lien_rejete', {'owner': owner, 'matter': matter})
        return {'matter': matter, 'message': 'Conversation retirée de ce dossier ; elle ne lui sera plus proposée.'}
    return une_fois(desk, owner, data.get('cle'), 'openwebui56113_rejeter', {'chat': chat, 'matter': matter}, faire)


def allowed(role, method, reste):
    return role in ROLES and ROUTES.get(str(reste or '').split('?', 1)[0]) == method


def api(env, desk, auth, reste, method, qui):
    from .openwebui_comptes56113 import MESSAGES as M2, STATUTS as S2, _json
    messages, statuts = dict(M2, **MESSAGES), dict(S2, introuvable='404 Not Found')
    reste = str(reste or '').split('?', 1)[0].strip('/')
    if ROUTES.get(reste) != method:
        return _json({'error': 'introuvable', 'message': messages['introuvable']}, '404 Not Found')
    if qui[1] not in ROLES:
        return _json({'error': 'role_insuffisant', 'message': messages['role_insuffisant']}, statuts['role_insuffisant'])
    try:
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth) or {}
        return _json(rattacher(desk, qui, data) if reste == 'liens/rattacher' else rejeter(desk, qui, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': messages.get(code, code.replace('_', ' '))}, statuts.get(code, '400 Bad Request'))


# ------------------------------------------------------------------------------------------------ présentation
def _datalist(desk, owner, role):
    from .acces5697 import peut_lire_dossier
    from .common import load_matters, matter_display
    options = ''
    for m in load_matters(desk.c):
        try:
            ok = peut_lire_dossier(desk, (owner, role), m['id'])
        except Exception:   # noqa: BLE001
            ok = False
        if ok:
            options += '<option value="' + e(str(m['id']), quote=True) + '">' + e(matter_display(m)) + '</option>'
    return '<datalist id="cv113-dossiers">' + options + '</datalist>'


def _formulaires(r, matter=''):
    cle = lambda: '<input type="hidden" name="cle" value="' + e(secrets.token_urlsafe(18), quote=True) + '">'
    chat = '<input type="hidden" name="chat_id" value="' + e(r['chat_id'], quote=True) + '">'
    out = ''
    if matter:
        if r.get('etat') == 'propose':
            out += ('<form class="m5-form cv113-lien-action" data-api="m56113/openwebui/liens/rattacher" data-reload>' + cle() + chat +
                    '<input type="hidden" name="dossier" value="' + e(matter, quote=True) + '"><button class="ax-btn ghost" type="submit">Confirmer</button></form>')
        out += ('<form class="m5-form cv113-lien-action" data-api="m56113/openwebui/liens/rejeter" data-reload>' + cle() + chat +
                '<input type="hidden" name="dossier" value="' + e(matter, quote=True) + '"><button class="ax-btn ghost" type="submit">Pas ce dossier</button></form>')
    out += ('<form class="m5-form cv113-lien-action" data-api="m56113/openwebui/liens/rattacher" data-reload>' + cle() + chat +
            '<label><span>Rattacher à…</span> <input name="dossier" list="cv113-dossiers" maxlength="80" required autocomplete="off"></label>'
            '<button class="ax-btn ghost" type="submit">Rattacher</button></form>')
    return out


def _ligne_html(base, r, matter=''):
    from .conversations56112 import url_conversation
    titre = r.get('titre') or r['chat_id']
    etat = ('Proposée : ' if r.get('etat') == 'propose' else '') if matter else ''
    detail = LIBELLES.get(r.get('source') or '', '')
    propose = ''
    if not matter and r.get('etat') == 'propose' and r.get('matter'):
        propose = ' <span>Dossier proposé :</span> <code>' + e(r['matter']) + '</code>'
    return ('<li class="cv113-lien"><a href="' + e(url_conversation(base, r['chat_id']), quote=True) + '" target="_blank" rel="noopener noreferrer">' +
            e(titre) + '</a> ' + (('<span>' + e(etat.strip()) + '</span> ') if etat else '') + (('<small>' + e(detail) + '</small>') if detail else '') +
            propose + _formulaires(r, matter or (r.get('matter') if r.get('etat') == 'propose' else '')) + '</li>')


def onglet_html(desk, owner, role, m):
    """Onglet du dossier : conversations de la personne rattachées ou proposées pour ce dossier (lecture de la base, aucun appel réseau)."""
    from .conversations56112 import adresse, origine
    base = adresse(desk)
    if not base or not owner:
        return ''
    planifier_balayage(desk, owner)
    lignes = conversations_du_dossier(desk, owner, origine(base), str(m['id']))
    corps = ''.join(_ligne_html(base, r, str(m['id'])) for r in lignes) or '<li>Aucune conversation rattachée pour le moment.</li>'
    return ('<section class="cv113-liens"><h3>Conversations Open WebUI rattachées à ce dossier</h3><ul>' + corps + '</ul>' +
            _datalist(desk, owner, role) + '</section>')


def non_classees_html(desk, owner, role):
    """Page Conversations IA : rubrique « Non classées » (conversations de la personne sans dossier, ou avec un dossier seulement proposé)."""
    from .conversations56112 import adresse, origine
    base = adresse(desk)
    if not base or not owner:
        return ''
    planifier_balayage(desk, owner)
    lignes = non_classees(desk, owner, origine(base))
    if not lignes:
        return ''
    return ('<section class="cv113-liens"><h2>Non classées</h2><ul>' + ''.join(_ligne_html(base, r) for r in lignes) + '</ul>' +
            _datalist(desk, owner, role) + '</section>')

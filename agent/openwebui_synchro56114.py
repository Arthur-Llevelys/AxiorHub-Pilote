"""5.6.114 (lot L5, cahier § 2 point 8) : conversations de l'Open WebUI de CE poste recopiées dans l'Open WebUI du cabinet (serveur).

- **Sens** : du poste vers le serveur seulement. Le poste reste la source ; le serveur reçoit une copie à jour, dans le compte de la MÊME
  personne, écrite avec SA clé d'API Open WebUI (celle que ``conversations56112`` garde chiffrée pour l'Open WebUI du cabinet). Jamais la
  clé d'administrateur : Open WebUI 0.13.5 n'a d'ailleurs aucune route pour écrire dans le compte d'un autre.
- **Source** : ``source_locale(desk, owner)`` rend ``(adresse, clé de la personne)`` de l'Open WebUI de ce poste, ou ``None`` (pas installé,
  pas choisi). Branchement : ``SOURCE`` (fonction posée par le module d'installation sur le poste), sinon, s'il existe,
  ``openwebui_poste56114.source_synchronisation``. Les lectures locales (bouclage) ne sortent pas de la machine : elles ne vont pas au
  journal des envois.
- **Lecture** : ``GET /api/v1/chats/?page=N&include_folders=true&status=all`` (toutes les conversations, rangées ou archivées), puis
  ``GET /api/v1/chats/{id}`` pour celles qui ont changé (``updated_at`` plus récent que la version recopiée).
- **Écriture** : création par ``POST /api/v1/chats/import`` (dates et ``meta.axiorhub_sync`` gardés, dossier Open WebUI du dossier
  AxiorHub) ; mise à jour par ``POST /api/v1/chats/{id}`` (historique fusionné par identifiant de message : aucun doublon) ; changement de
  dossier par ``POST /api/v1/chats/{id}/folder``.
- **Pas de doublon** : table de correspondance sur le poste (``openwebui_synchro_v56114``) et identifiant de synchronisation porté par la
  copie (``meta.axiorhub_sync`` et ``chat.axiorhub_sync`` : poste, conversation, version). Table perdue (ou envoi interrompu entre la
  création et l'écriture de la correspondance) : la copie est retrouvée dans l'export du serveur (``GET /api/v1/chats/all``, NDJSON).
- **Dossiers** : une conversation rattachée à un dossier AxiorHub sur le poste (rattachement confirmé, ou rangée dans le dossier Open WebUI
  de ce dossier) va dans le dossier Open WebUI du serveur pour ce dossier, « référence - client », créé au besoin avec la clé de la personne
  (``openwebui_liens56113.dossier_owui``).
- **Dossiers réservés** : jamais recopiés (ni créés, ni mis à jour), sauf réglage exprès de l'administrateur. Liste des réservés illisible :
  aucune conversation rattachée à un dossier n'est recopiée.
- **Pièces jointes** : non recopiées (références ``files`` retirées de la copie ; le texte des messages est recopié). Les recopier
  demanderait de téléverser chaque fichier sur le serveur et de réécrire ses références : non livré.
- **Suppressions** : une conversation supprimée sur le poste n'est JAMAIS supprimée sur le serveur, sauf si la personne a coché
  « Supprimer aussi la copie du cabinet » (réglage personnel, décoché par défaut).
- **Rythme** : le processus de travail sonde l'Open WebUI local toutes les 30 s (une page de liste, en bouclage) ; une conversation modifiée
  puis stable d'une sonde à l'autre (réponse terminée) déclenche une synchronisation ; sinon une synchronisation complète toutes les 5 min.
  Serveur injoignable : les conversations restent « en attente » (file sur le poste) et repartent au retour du réseau.
- **Journal** : chaque écriture vers le serveur passe par la passerelle des sorties (``sorties56113`` : date, hôte, volume, dossier) ; jamais
  le contenu.
- **État** (Paramètres › Open WebUI) : dernière synchronisation, envois en attente, erreurs, « Synchroniser maintenant ».

Travail ``openwebui_synchro56114`` (``{'compte': owner}``), sans IA ; un seul à la fois par personne (verrou en base, valable entre processus).
"""
from datetime import datetime
import hashlib
from html import escape as e
import importlib
import re
import secrets
import threading
import time
from urllib.parse import quote

from .common import Stop

TABLE = 'openwebui_synchro_v56114'
VERROU = 'openwebui_synchro_verrou_v56114'
# 5.6.114 : export de réversibilité (export56108) : correspondances poste → cabinet exportées (identifiants et états, aucun contenu
# de conversation : les conversations restent dans Open WebUI) ; le verrou de passage est technique et transitoire.
EXPORT = (('conversations', 'copies_des_conversations_vers_le_cabinet', TABLE, 'desk.sqlite3', 'matter'),)
EXPORT_EXCLUES = ((VERROU, 'verrou technique d’un passage de synchronisation en cours (aucune donnée, effacé à la fin du passage)'),)
SCHEMA = ('CREATE TABLE IF NOT EXISTS openwebui_synchro_v56114(owner TEXT NOT NULL, source TEXT NOT NULL, chat_id TEXT NOT NULL, '
          "cible TEXT NOT NULL, cible_id TEXT NOT NULL DEFAULT '', version INTEGER NOT NULL DEFAULT 0, matter TEXT NOT NULL DEFAULT '', "
          "etat TEXT NOT NULL, erreur TEXT NOT NULL DEFAULT '', titre TEXT NOT NULL DEFAULT '', updated TEXT NOT NULL, "
          'PRIMARY KEY(owner, source, chat_id, cible));\n'
          'CREATE TABLE IF NOT EXISTS openwebui_synchro_verrou_v56114(owner TEXT PRIMARY KEY, depuis REAL NOT NULL)')
TRAVAIL = 'openwebui_synchro56114'
REGLAGE = 'openwebui56114:synchro'                  # administrateur : {'actif': bool, 'reserves': bool}
PERSONNE = 'openwebui56114:synchro:personne:'       # + empreinte du compte : {'supprimer_copie': bool}
ETAT = 'openwebui56114:synchro:etat:'               # + empreinte du compte : dernière synchronisation (sans contenu)
POSTE_ID = 'openwebui56114:synchro:poste'
PERSONNES = 'openwebui56114:synchro:personnes'
DEFAUT = {'actif': True, 'reserves': False}
ID_CHAT = re.compile(r'[A-Za-z0-9\-]{8,80}')
PAGES_MAX = 50
PAR_PASSAGE = 60                                    # conversations écrites au plus par passage (le reste attend le suivant)
SONDE = 30
PERIODE = 300
VERROU_MAX = 900
ETATS = {'copie': 'recopiée', 'en_attente': 'en attente', 'exclu': 'dossier réservé : non recopiée', 'supprime': 'supprimée sur le poste',
         'copie_supprimee': 'supprimée sur le poste et au cabinet', 'creation': 'création en cours'}
MESSAGES = {'synchro_inactive': 'La synchronisation des conversations est coupée par l’administrateur.',
            'sans_source': 'Open WebUI n’est pas installé ou pas choisi sur ce poste : rien à recopier.',
            'sans_cle_serveur': 'Votre clé d’API de l’Open WebUI du cabinet n’est pas enregistrée (Conversations IA › Conversation propre à chaque '
                                'dossier).',
            'meme_instance': 'L’Open WebUI de ce poste est celui du cabinet : rien à recopier.',
            'synchro_en_cours': 'Une synchronisation est déjà en cours.'}
SOURCE = None
_SONDES = {}
_DECLENCHE = {}
_TICK = {'t': 0.0}
_VERROU_LOCAL = threading.Lock()


# ------------------------------------------------------------------------------------------------ réglages, source, état
def ensure_schema(desk):
    from .openwebui_comptes56113 import schema
    schema(desk, SCHEMA)


def _h(owner):
    return hashlib.sha256(('openwebui56114:' + str(owner or '')).encode('utf-8')).hexdigest()[:32]


def reglage(desk):
    brut = desk.settings(REGLAGE, None)
    out = dict(DEFAUT)
    if isinstance(brut, dict):
        out.update({k: brut[k] for k in DEFAUT if type(brut.get(k)) is bool})
    return out


def reglage_personne(desk, owner):
    brut = desk.settings(PERSONNE + _h(owner), None)
    return {'supprimer_copie': bool(isinstance(brut, dict) and brut.get('supprimer_copie') is True)}


def poste_id(desk):
    ident = desk.settings(POSTE_ID, '')
    if not (isinstance(ident, str) and re.fullmatch(r'[a-f0-9]{16}', ident)):
        ident = secrets.token_hex(8)
        desk.setting(POSTE_ID, ident)
    return ident


def source_locale(desk, owner):
    """``(adresse, clé)`` de l'Open WebUI de ce poste pour ``owner``, ou ``None`` (branchement : voir l'en-tête du module)."""
    fn = SOURCE
    if fn is None:
        try:
            fn = getattr(importlib.import_module('agent.openwebui_poste56114'), 'source_synchronisation', None)
        except ImportError:
            fn = None
    if fn is None:
        return None
    try:
        r = fn(desk, owner)
    except Exception:   # noqa: BLE001 — Open WebUI du poste illisible : rien à recopier
        return None
    if not r or not isinstance(r, (tuple, list)) or len(r) != 2 or not r[0] or not r[1]:
        return None
    return str(r[0]), str(r[1])


def personnes(desk):
    """Comptes à synchroniser : ceux de l'annuaire local, ceux qui ont déjà des copies et ceux qui ont ouvert la carte."""
    out = set()
    try:
        from .openwebui_comptes56113 import comptes_axiorhub
        out |= {o for o, c in comptes_axiorhub(desk).items() if c.get('actif')}
    except Exception:   # noqa: BLE001
        pass
    vus = desk.settings(PERSONNES, []) or []
    out |= {str(x) for x in vus if isinstance(x, str)}
    try:
        ensure_schema(desk)
        out |= {r[0] for r in desk.db.execute('SELECT DISTINCT owner FROM %s' % TABLE)}
    except Exception:   # noqa: BLE001
        pass
    return sorted(x for x in out if x)


def noter_personne(desk, owner):
    vus = [x for x in (desk.settings(PERSONNES, []) or []) if isinstance(x, str)]
    if owner and owner not in vus:
        desk.setting(PERSONNES, (vus + [owner])[-50:])


def etat(desk, owner):
    brut = desk.settings(ETAT + _h(owner), None)
    out = brut if isinstance(brut, dict) else {}
    try:
        ensure_schema(desk)
        out['en_attente'] = desk.db.execute("SELECT COUNT(*) FROM %s WHERE owner=? AND etat IN ('en_attente','creation')" % TABLE, (owner,)).fetchone()[0]
        out['copiees'] = desk.db.execute("SELECT COUNT(*) FROM %s WHERE owner=? AND etat='copie'" % TABLE, (owner,)).fetchone()[0]
        out['exclues'] = desk.db.execute("SELECT COUNT(*) FROM %s WHERE owner=? AND etat='exclu'" % TABLE, (owner,)).fetchone()[0]
    except Exception:   # noqa: BLE001
        pass
    return out


# ------------------------------------------------------------------------------------------------ verrou (un passage à la fois par personne)
def _prendre(desk, owner):
    ensure_schema(desk)
    with _VERROU_LOCAL:
        maintenant = time.time()
        desk.db.execute('DELETE FROM %s WHERE owner=? AND depuis<?' % VERROU, (owner, maintenant - VERROU_MAX))
        cur = desk.db.execute('INSERT OR IGNORE INTO %s(owner, depuis) VALUES(?,?)' % VERROU, (owner, maintenant))
        desk.db.commit()
        return cur.rowcount == 1


def _rendre(desk, owner):
    desk.db.execute('DELETE FROM %s WHERE owner=?' % VERROU, (owner,))
    desk.db.commit()


# ------------------------------------------------------------------------------------------------ rattachement au dossier, dossiers réservés
def _dossier_local(desk, owner, origine_locale, chat_id, folder_id):
    """Dossier AxiorHub de la conversation sur le poste : rattachement confirmé, conversation principale, ou dossier Open WebUI du dossier."""
    from . import openwebui_liens56113 as L
    from .conversations56112 import TABLE as PRINCIPALE
    try:
        L.ensure_schema(desk)
        r = desk.db.execute("SELECT matter FROM %s WHERE owner=? AND origin=? AND chat_id=? AND etat='confirme'" % L.TABLE,
                            (owner, origine_locale, chat_id)).fetchone()
        if r and r[0]:
            return str(r[0])
        if desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (PRINCIPALE,)).fetchone():
            r = desk.db.execute('SELECT matter FROM %s WHERE owner=? AND origin=? AND chat_id=?' % PRINCIPALE, (owner, origine_locale, chat_id)).fetchone()
            if r and r[0]:
                return str(r[0])
        if folder_id:
            r = desk.db.execute('SELECT matter FROM %s WHERE owner=? AND origin=? AND folder_id=?' % L.DOSSIERS, (owner, origine_locale, folder_id)).fetchone()
            if r and r[0]:
                return str(r[0])
    except Exception:   # noqa: BLE001 — rattachement illisible : conversation recopiée hors dossier
        pass
    return ''


def _reserves(desk):
    """Dossiers réservés (``membres5650``) ; ``None`` si la liste est illisible (aucune conversation d'un dossier n'est alors recopiée)."""
    try:
        from .membres5650 import load
        return set(str(x) for x in (load(desk.c['state_dir']).get('reserves') or {}))
    except Exception:   # noqa: BLE001
        return None


# ------------------------------------------------------------------------------------------------ copie
def _sans_pieces(valeur):
    """Copie sans références de fichiers (pièces jointes non recopiées : elles n'existent pas sur le serveur)."""
    if isinstance(valeur, dict):
        return {k: _sans_pieces(v) for k, v in valeur.items() if k not in ('files', 'machine_id', 'working_directory', 'terminal_id')}
    if isinstance(valeur, list):
        return [_sans_pieces(v) for v in valeur]
    return valeur


def _copie(detail, marque):
    chat = _sans_pieces(dict(detail.get('chat') or {}))
    chat['axiorhub_sync'] = marque
    chat.setdefault('title', str(detail.get('title') or 'Conversation'))
    return chat


def _exiger(c, methode, chemin, corps=None):
    from .openwebui_reglage56112 import ErreurOpenWebUI
    statut, data = c.appel(methode, chemin, corps)
    if statut >= 500:
        raise ErreurOpenWebUI('openwebui_injoignable')
    return statut, data


def _lister(c):
    """{id: (updated_at, folder_id, titre)} de toutes les conversations de la personne ; ``complet`` faux si la liste a été coupée."""
    out, complet = {}, False
    for page in range(1, PAGES_MAX + 1):
        statut, liste = _exiger(c, 'GET', '/api/v1/chats/?page=%d&include_folders=true&status=all' % page)
        if statut in (401, 403):
            raise Stop('cle_locale_refusee')
        if statut != 200 or not isinstance(liste, list):
            raise Stop('lecture_locale_impossible')
        if not liste:
            complet = True
            break
        for ch in liste:
            if isinstance(ch, dict) and ID_CHAT.fullmatch(str(ch.get('id') or '')):
                out[str(ch['id'])] = (int(ch.get('updated_at') or 0), str(ch.get('folder_id') or ''), str(ch.get('title') or '')[:300])
        if len(liste) < 60:
            complet = True
            break
    return out, complet


def _retrouver(c_srv, poste, cache):
    """{conversation du poste: copie sur le serveur} d'après l'export du serveur (une lecture par passage, au besoin)."""
    if cache.get('export') is None:
        statut, lignes = c_srv.lire_ndjson('/api/v1/chats/all')
        if statut in (401, 403):
            raise Stop('cle_refusee')
        cache['export'] = {}
        for x in (lignes if statut == 200 and isinstance(lignes, list) else []):
            marque = (x.get('meta') or {}).get('axiorhub_sync') or (x.get('chat') or {}).get('axiorhub_sync') or {}
            if isinstance(marque, dict) and marque.get('poste') == poste and ID_CHAT.fullmatch(str(x.get('id') or '')):
                cache['export'][str(marque.get('chat_id') or '')] = str(x['id'])
    return cache['export']


def _ecrire(desk, c_srv, owner, origine_srv, ligne, detail, matter, poste, cache):
    """Crée ou met à jour la copie ; rend l'identifiant de la copie sur le serveur."""
    from . import openwebui_liens56113 as L
    from . import sorties56113
    chat_id = str(detail.get('id') or ligne['chat_id'])
    version = int(detail.get('updated_at') or 0)
    marque = {'poste': poste, 'chat_id': chat_id, 'version': version}
    copie = _copie(detail, marque)
    with sorties56113.contexte('Synchronisation des conversations Open WebUI (poste → cabinet)', [matter] if matter else ()):
        cible = ligne.get('cible_id') or ''
        if not cible and (ligne.get('etat') == 'creation' or cache.get('table_vide')):
            cible = _retrouver(c_srv, poste, cache).get(chat_id, '')   # table perdue ou création interrompue : copie retrouvée
        dossier = L.dossier_owui(desk, c_srv, owner, origine_srv, matter, L.nom_pour(desk, matter)) if matter else None
        if cible:
            statut, _r = _exiger(c_srv, 'POST', '/api/v1/chats/' + quote(cible, safe=''),
                                 {'chat': {k: copie[k] for k in ('title', 'models', 'history', 'messages', 'params', 'axiorhub_sync') if k in copie}})
            if statut == 200:
                if matter != (ligne.get('matter') or ''):   # rattachée à un autre dossier (ou plus à aucun) sur le poste : rangée de même
                    _exiger(c_srv, 'POST', '/api/v1/chats/%s/folder' % quote(cible, safe=''), {'folder_id': dossier})
                return cible
            if statut not in (401, 403, 404):
                raise Stop('ecriture_refusee')
            from .conversations56112 import _cle_valide, adresse_cabinet as adresse
            if statut != 404 and not _cle_valide(adresse(desk), c_srv.cle):
                raise Stop('cle_refusee')
            cible = ''   # copie supprimée sur le serveur : recréée (le poste est la source)
        _marquer(desk, owner, ligne, 'creation', '', matter=matter)
        statut, cree = _exiger(c_srv, 'POST', '/api/v1/chats/import', {'chats': [{
            'chat': copie, 'meta': {'axiorhub_sync': marque}, 'folder_id': dossier, 'pinned': bool(detail.get('pinned')),
            'archived': bool(detail.get('archived')), 'created_at': detail.get('created_at'), 'updated_at': detail.get('updated_at')}]})
        if statut in (401, 403):
            raise Stop('cle_refusee')
        ident = str(((cree or [{}])[0] or {}).get('id') or '') if statut == 200 and isinstance(cree, list) else ''
        if not ID_CHAT.fullmatch(ident):
            raise Stop('ecriture_refusee')
        return ident


def _marquer(desk, owner, ligne, etat_, erreur='', cible_id=None, version=None, matter=None, titre=None):
    desk.db.execute('INSERT OR REPLACE INTO %s(owner,source,chat_id,cible,cible_id,version,matter,etat,erreur,titre,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?)'
                    % TABLE, (owner, ligne['source'], ligne['chat_id'], ligne['cible'], ligne.get('cible_id', '') if cible_id is None else cible_id,
                              int(ligne.get('version') or 0) if version is None else int(version), ligne.get('matter', '') if matter is None else matter,
                              etat_, erreur[:80], ligne.get('titre', '') if titre is None else titre[:300], desk.now()))
    desk.db.commit()
    ligne.update(etat=etat_)


def synchroniser(desk, owner, c_local=None, c_srv=None):
    """Un passage complet pour ``owner`` : rend un résumé sans contenu (``etat``, ``copiees``, ``en_attente``, ``exclues``, ``supprimees``)."""
    from .conversations56112 import adresse_cabinet as adresse, cle_api_cabinet as cle_api, client, origine
    from .openwebui_reglage56112 import Client, ErreurOpenWebUI
    if not reglage(desk)['actif']:
        return {'etat': 'synchro_inactive'}
    src = source_locale(desk, owner) if c_local is None else (None, None)
    if c_local is None and not src:
        return {'etat': 'sans_source'}
    base_srv = adresse(desk)
    cle_srv = cle_api(desk, owner) if base_srv else ''
    if not base_srv or not cle_srv:
        return _fin(desk, owner, {'etat': 'sans_cle_serveur'})
    if c_local is None:
        try:
            c_local = Client(src[0], src[1], delai=30, local_seulement=True)
        except ErreurOpenWebUI:
            return _fin(desk, owner, {'etat': 'sans_source'})
        if origine(src[0]) and origine(src[0]) == origine(base_srv):
            return _fin(desk, owner, {'etat': 'meme_instance'})
    c_srv = c_srv or client(base_srv, cle_srv, 60)
    o_local = '%s://%s' % (c_local.p.scheme, c_local.p.netloc)
    o_srv = '%s://%s' % (c_srv.p.scheme, c_srv.p.netloc)
    if not _prendre(desk, owner):
        return {'etat': 'synchro_en_cours'}
    resume = {'copiees': 0, 'en_attente': 0, 'exclues': 0, 'supprimees': 0, 'copies_supprimees': 0}
    try:
        poste = poste_id(desk)
        lignes = {r['chat_id']: dict(r) for r in desk.db.execute('SELECT * FROM %s WHERE owner=? AND source=? AND cible=?' % TABLE, (owner, o_local, o_srv))}
        cache = {'table_vide': not lignes}
        try:
            locales, complet = _lister(c_local)
        except ErreurOpenWebUI:
            return _fin(desk, owner, dict(resume, etat='source_injoignable'))
        reserves = _reserves(desk)
        recopier_reserves = reglage(desk)['reserves']
        a_faire = sorted((cid for cid, (maj, _f, _t) in locales.items()
                          if cid not in lignes or lignes[cid]['etat'] in ('en_attente', 'creation') or maj > int(lignes[cid]['version'] or 0)
                          or lignes[cid]['etat'] == 'exclu'), key=lambda x: locales[x][0])
        erreur = ''
        faites = 0
        for cid in a_faire:
            maj, folder, titre = locales[cid]
            ligne = lignes.get(cid) or {'source': o_local, 'chat_id': cid, 'cible': o_srv, 'cible_id': '', 'version': 0, 'matter': '', 'etat': '',
                                        'titre': titre}
            matter = _dossier_local(desk, owner, o_local, cid, folder)
            if matter and (reserves is None or (matter in reserves and not recopier_reserves)):
                if ligne.get('etat') != 'exclu':
                    _marquer(desk, owner, ligne, 'exclu', 'dossier_reserve', version=maj, matter=matter, titre=titre)
                resume['exclues'] += 1
                continue
            if erreur or faites >= PAR_PASSAGE:
                if ligne.get('etat') not in ('en_attente', 'creation'):
                    _marquer(desk, owner, ligne, 'en_attente', erreur, matter=matter, titre=titre)
                resume['en_attente'] += 1
                continue
            try:
                statut, detail = _exiger(c_local, 'GET', '/api/v1/chats/' + quote(cid, safe=''))
                if statut != 200 or not isinstance(detail, dict):
                    continue   # supprimée entre la liste et la lecture : vue au prochain passage
                cible = _ecrire(desk, c_srv, owner, o_srv, ligne, detail, matter, poste, cache)
                _marquer(desk, owner, ligne, 'copie', '', cible_id=cible, version=int(detail.get('updated_at') or maj), matter=matter, titre=titre)
                resume['copiees'] += 1
                faites += 1
            except (ErreurOpenWebUI, Stop) as ex:
                erreur = str(ex).split(':')[0] or 'echec'
                if ligne.get('etat') != 'creation':
                    _marquer(desk, owner, ligne, 'en_attente', erreur, matter=matter, titre=titre)
                resume['en_attente'] += 1
        # conversations disparues du poste : jamais supprimées au cabinet sans la case de la personne
        if complet and not erreur:
            supprimer = reglage_personne(desk, owner)['supprimer_copie']
            for cid, ligne in lignes.items():
                if cid in locales or ligne['etat'] in ('supprime', 'copie_supprimee'):
                    continue
                statut, _d = c_local.appel('GET', '/api/v1/chats/' + quote(cid, safe=''))
                if statut == 200:
                    continue
                if statut in (401, 403):   # 0.13.5 : 401 aussi pour une conversation supprimée ; la clé locale est relue
                    s2, _l = c_local.appel('GET', '/api/v1/chats/?page=1')
                    if s2 != 200:
                        break
                if supprimer and ligne.get('cible_id') and ligne['etat'] != 'exclu':
                    try:
                        from . import sorties56113
                        with sorties56113.contexte('Synchronisation des conversations Open WebUI (suppression demandée)',
                                                   [ligne['matter']] if ligne.get('matter') else ()):
                            s3, _r = c_srv.appel('DELETE', '/api/v1/chats/' + quote(ligne['cible_id'], safe=''))
                    except (ErreurOpenWebUI, Stop):
                        break
                    if s3 in (200, 401, 404):
                        _marquer(desk, owner, ligne, 'copie_supprimee')
                        resume['copies_supprimees'] += 1
                    continue
                _marquer(desk, owner, ligne, 'supprime')
                resume['supprimees'] += 1
        out = dict(resume, etat='erreur' if erreur else 'fait', erreur=erreur)
        desk.audit('openwebui56114_synchro', {'owner': owner, **{k: v for k, v in out.items() if k != 'erreur'}, 'erreur': erreur})
        return _fin(desk, owner, out)
    finally:
        _rendre(desk, owner)


def _fin(desk, owner, out):
    avant = desk.settings(ETAT + _h(owner), None)
    avant = avant if isinstance(avant, dict) else {}
    nouveau = {'at': desk.now(), 'etat': out.get('etat'), 'erreur': out.get('erreur') or (out.get('etat') if out.get('etat') not in ('fait',) else ''),
               'copiees': int(out.get('copiees') or 0), 'reussie': desk.now() if out.get('etat') == 'fait' else avant.get('reussie', '')}
    desk.setting(ETAT + _h(owner), nouveau)
    return out


# ------------------------------------------------------------------------------------------------ rythme (processus de travail)
def job(desk, args):
    owner = str((args or {}).get('compte') or '')
    if not owner:
        return {'etat': 'sans_compte'}
    try:
        return synchroniser(desk, owner)
    except Stop as ex:
        return _fin(desk, owner, {'etat': 'erreur', 'erreur': str(ex).split(':')[0]})


def planifier(desk, owner, priorite=None):
    """Met un passage en file (jamais deux en attente pour la même personne)."""
    import json
    try:
        for r in desk.db.execute("SELECT args FROM jobs WHERE kind=? AND status IN ('pending','running')", (TRAVAIL,)):
            try:
                if json.loads(r[0] or '{}').get('compte') == owner:
                    return False
            except ValueError:
                continue
        desk.enqueue(TRAVAIL, {'compte': owner}, priority=priorite, origin='automatic')
        return True
    except Stop:
        return False


def tick(desk, maintenant=None):
    """Appelé par le processus de travail (toutes les 3 s) ; sonde au plus toutes les ``SONDE`` secondes. Une conversation modifiée puis
    stable d'une sonde à l'autre (réponse terminée) déclenche un passage ; sinon un passage toutes les ``PERIODE`` secondes. Jamais d'erreur."""
    maintenant = time.time() if maintenant is None else maintenant
    try:   # 5.6.116 (L4, P1) : projets Open WebUI de chaque personne tenus à jour (balayage en file toutes les 15 min) ; jamais bloquant
        from .projets_owui56116 import tick as _projets
        _projets(desk, maintenant)
    except Exception:   # noqa: BLE001
        pass
    if maintenant - _TICK['t'] < SONDE:
        return []
    _TICK['t'] = maintenant
    lances = []
    try:
        if not reglage(desk)['actif']:
            return []
        from .conversations56112 import adresse_cabinet as adresse, cle_api_cabinet as cle_api
        if not adresse(desk):
            return []
        for owner in personnes(desk):
            src = source_locale(desk, owner)
            if not src or not cle_api(desk, owner):
                continue
            derniere = desk.settings(ETAT + _h(owner), None) or {}
            ecoule = maintenant - _epoch(derniere.get('at'))
            plus_recent = _sonde(src)
            precedent = _SONDES.get(owner)
            _SONDES[owner] = plus_recent
            copie = int((desk.db.execute('SELECT MAX(version) FROM %s WHERE owner=?' % TABLE, (owner,)).fetchone() or [0])[0] or 0) \
                if _table(desk) else 0
            fin_de_reponse = (plus_recent is not None and plus_recent > copie and precedent == plus_recent
                              and _DECLENCHE.get(owner) != plus_recent)   # une seule fois par réponse ; les nouveaux essais suivent la période
            if fin_de_reponse or ecoule >= PERIODE:
                if planifier(desk, owner):
                    lances.append(owner)
                if fin_de_reponse:
                    _DECLENCHE[owner] = plus_recent
    except Exception:   # noqa: BLE001 — jamais bloquant pour la file
        pass
    return lances


def _table(desk):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone())


def _epoch(iso):
    try:
        return datetime.fromisoformat(str(iso)).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _sonde(src):
    """``updated_at`` le plus récent de l'Open WebUI local (une page de liste, en bouclage), ou ``None``."""
    from .openwebui_reglage56112 import Client, ErreurOpenWebUI
    try:
        statut, liste = Client(src[0], src[1], delai=10, local_seulement=True).appel('GET', '/api/v1/chats/?page=1&include_folders=true&status=all')
    except (ErreurOpenWebUI, Stop):
        return None
    if statut != 200 or not isinstance(liste, list):
        return None
    return max([int(x.get('updated_at') or 0) for x in liste if isinstance(x, dict)] or [0])


# ------------------------------------------------------------------------------------------------ Paramètres › Open WebUI
def enregistrer(desk, qui, data):
    """Administrateur : synchronisation active, dossiers réservés recopiés (réglage exprès)."""
    def b(k):
        v = data.get(k)
        if type(v) is bool:
            return v
        if v in (None, '', '0', 'false', 'off'):
            return False
        if v in ('1', 'true', 'on'):
            return True
        raise Stop('valeur_invalide')
    nouveau = {'actif': b('actif'), 'reserves': b('reserves')}
    desk.setting(REGLAGE, nouveau)
    desk.audit('openwebui56114_synchro_reglage', dict(nouveau, auteur=qui[0]))
    return {'noreload': True, 'message': 'Réglage enregistré : synchronisation %s%s.' % (
        'active' if nouveau['actif'] else 'coupée', ' ; conversations des dossiers réservés recopiées' if nouveau['reserves'] else '')}


def enregistrer_personne(desk, qui, data):
    v = data.get('supprimer_copie')
    supprimer = v is True or v in ('1', 'true', 'on')
    desk.setting(PERSONNE + _h(qui[0]), {'supprimer_copie': supprimer})
    noter_personne(desk, qui[0])
    desk.audit('openwebui56114_synchro_personne', {'owner': qui[0], 'supprimer_copie': supprimer})
    return {'noreload': True, 'message': ('Une conversation supprimée sur ce poste sera aussi supprimée au cabinet.' if supprimer else
                                          'Une conversation supprimée sur ce poste reste au cabinet.')}


def maintenant_(desk, qui):
    owner = qui[0]
    noter_personne(desk, owner)
    if not reglage(desk)['actif']:
        raise Stop('synchro_inactive')
    if not source_locale(desk, owner):
        raise Stop('sans_source')
    from .conversations56112 import adresse_cabinet as adresse, cle_api_cabinet as cle_api
    if not adresse(desk) or not cle_api(desk, owner):
        raise Stop('sans_cle_serveur')
    lance = planifier(desk, owner, priorite=5)
    return {'noreload': True, 'message': 'Synchronisation lancée : l’état se met à jour dans un instant.' if lance else MESSAGES['synchro_en_cours']}


def carte_html(desk, owner, admin=True):
    """Carte « Synchronisation vers l'Open WebUI du cabinet » (Paramètres › Open WebUI) : affichée sans aucun appel réseau."""
    from .conversations56112 import PREFIXE
    r = reglage(desk)
    try:
        noter_personne(desk, owner)
        st = etat(desk, owner)
        p = reglage_personne(desk, owner)
        src = source_locale(desk, owner)
    except Exception:   # noqa: BLE001
        st, p, src = {}, {'supprimer_copie': False}, None
    quand = str(st.get('reussie') or '')[:16].replace('T', ' ')
    lignes = ['Dernière synchronisation réussie : %s.' % (e(quand) + ' (UTC)' if quand else 'aucune'),
              'Conversations recopiées : %d ; en attente : %d ; dossiers réservés non recopiées : %d.'
              % (int(st.get('copiees') or 0), int(st.get('en_attente') or 0), int(st.get('exclues') or 0))]
    if st.get('erreur'):
        lignes.append('Dernière erreur : %s.' % e(MESSAGES.get(st['erreur'], str(st['erreur']).replace('_', ' '))))
    if not src:
        lignes.append(e(MESSAGES['sans_source']))
    corps = ('<section class="cv112-admin" id="cv114-synchro"><h3>Synchronisation vers l’Open WebUI du cabinet</h3>'
             '<p class="cv112-aide">Les conversations de l’Open WebUI de ce poste sont recopiées dans votre compte de l’Open WebUI du cabinet '
             '(à la fin de chaque réponse, puis toutes les 5 minutes ; hors connexion, elles attendent). Une conversation rattachée à un '
             'dossier va dans le dossier Open WebUI de ce dossier. Pièces jointes non recopiées.</p>'
             '<p class="cv112-aide" data-cv114-synchro-etat>' + '<br>'.join(lignes) + '</p>'
             '<form class="m5-form cv112-test" data-api="' + PREFIXE + 'synchro-maintenant"><button class="ax-btn ghost" type="submit">'
             'Synchroniser maintenant</button></form>'
             '<form class="m5-form cv114-form" data-api="' + PREFIXE + 'synchro-personne"><label class="cv114-case"><input type="checkbox" '
             'name="supprimer_copie"' + (' checked' if p['supprimer_copie'] else '') + '> Supprimer aussi la copie du cabinet quand je supprime '
             'une conversation sur ce poste</label><button class="ax-btn ghost" type="submit">Enregistrer</button></form>')
    if admin:
        corps += ('<form class="m5-form cv114-form" data-api="' + PREFIXE + 'synchro"><label class="cv114-case"><input type="checkbox" name="actif"' +
                  (' checked' if r['actif'] else '') + '> Synchronisation active</label><label class="cv114-case"><input type="checkbox" '
                  'name="reserves"' + (' checked' if r['reserves'] else '') + '> Recopier aussi les conversations des dossiers réservés</label>'
                  '<button class="ax-btn ghost" type="submit">Enregistrer</button></form>')
    return corps + '</section>'


def api(desk, action, qui, data):
    if action == 'synchro':
        return enregistrer(desk, qui, data)
    if action == 'synchro-personne':
        return enregistrer_personne(desk, qui, data)
    if action == 'synchro-maintenant':
        return maintenant_(desk, qui)
    raise Stop('introuvable')

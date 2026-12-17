"""5.6.121 (lot QL, cahier § 9.12) : source publique « vie privée au Canada » (movahedi.ca) pour le profil Québec.

Documentation publique relue le 2026-12-12 (lecture seule) : page « Developers » (https://movahedi.ca/developers) et conditions de l'API
(https://movahedi.ca/api/v1/terms, version 2026-09-01). Faits retenus :
- API REST en lecture seule, sans compte : ``GET /api/v1/law25/checklist`` (liste de contrôle de la Loi 25, ``data.items``),
  ``/api/v1/glossary`` (``q``, ``page``, ``per_page`` ; ``data`` liste, ``meta.total``), ``/api/v1/enforcement`` (décisions de la CAI et du
  Commissariat ; ``source_url`` officiel), ``/api/v1/breach-deadlines`` (règles de notification d'un incident, sans délai inventé : « with
  diligence » pour la Loi 25), ``/api/v1/cookies/classify?name=`` (un nom de témoin) ; enveloppe ``data`` / ``meta`` (``corpus_version``) ;
- chaque réponse porte un ``ETag`` (``If-None-Match`` → ``304``) ; quota anonyme de 2 000 appels par jour (heure universelle), ``429`` avec
  ``Retry-After`` au-delà ;
- conditions : usage commercial permis dans les quotas, contenu ÉDUCATIF (pas un avis juridique, à vérifier sur les sources officielles liées),
  crédit avec lien si le contenu est republié en substance, fourni tel quel.
Formes exactes des listes Loi 25, glossaire et règles d'incident : non publiées en détail ; lues de façon tolérante, à qualifier sur une
vraie réponse (aucun appel réel pendant le développement : faux serveur local dans les essais).

Règles (cahier § 9.12) :
- **Désactivée par défaut** ; l'administrateur l'active dans Paramètres › Sources (Québec et Canada), ce qui l'admet au registre des
  prestataires (source publique, aucune donnée de dossier) ; la désactiver la retire du registre des admis.
- **Chaque sortie** : en mode local strict, refus AVANT toute tentative ; ``data_policy5689.exiger`` au plus près de l'appel ; journal des
  envois (``sorties56113``, par la passerelle de ``common.HTTP``), journal des échanges d'une mission (``echanges56118``) et journal propre
  (``vieprivee_ca56121_journal`` : ressource, état, code ; jamais de terme ni de contenu).
- **Demandes génériques seulement** (catégorie de la liste, terme du glossaire, nom d'un témoin, mot-clé de décision) ; une demande qui
  contient une donnée connue du cabinet (référence ou nom d'un dossier, client, partie) est REFUSÉE côté serveur, avant toute lecture.
- **Appels REST directs** plutôt que le serveur MCP (moins de surface ; l'empreinte du contrat d'outils MCP ne servirait qu'à un connecteur
  MCP, non proposé).
- **Copie locale datée** : liste Loi 25, glossaire, décisions et règles d'incident relus AU PLUS une fois par jour (ETag, quota respecté),
  gardés avec ``corpus_version`` et la date de lecture ; tout fonctionne hors ligne ensuite (recherches dans la copie).
- **Usages** : liste de contrôle affichée À CÔTÉ de la gouvernance du cabinet dans Confidentialité (Loi 25), chaque point relié à l'écran
  d'AxiorHub qui y répond, sans jamais dire si le cabinet respecte la loi ; rappel des règles de notification dans le registre des incidents
  (la décision reste à l'avocat) ; décisions et définitions présentées comme des PISTES avec leur lien officiel ; mention « source :
  movahedi.ca, contenu éducatif » sur chaque affichage.
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
import re
import secrets
from urllib.parse import urlencode

from .common import Stop

PREFIXE = 'm56121/vieprivee/'
BASE = 'https://movahedi.ca'
HOTE = 'movahedi.ca'
PRESTATAIRE = 'movahedi_ca'
NOM_PRESTATAIRE = 'movahedi.ca — API publique « vie privée au Canada » (contenu éducatif)'
FINALITE = 'source_vie_privee_ca'
REGLAGE = 'vieprivee_ca56121:reglage'
MENTION = 'Source : movahedi.ca, contenu éducatif (pas un avis juridique).'
CONDITIONS = 'https://movahedi.ca/api/v1/terms'
PAR_PAGE = 50
PAGES_MAX = 10
MAX_REPONSE = 3_000_000
DELAI = 20
RESSOURCES = {'loi25': ('/api/v1/law25/checklist', 'Liste de contrôle de la Loi 25'), 'glossaire': ('/api/v1/glossary', 'Glossaire'),
              'decisions': ('/api/v1/enforcement', 'Décisions (CAI, Commissariat)'),
              'incidents': ('/api/v1/breach-deadlines', 'Règles de notification d’un incident')}
PAGINEES = ('glossaire', 'decisions')
NATURES = {'loi25': 'Liste de contrôle de la Loi 25', 'glossaire': 'Terme du glossaire', 'decisions': 'Mot-clé de décision', 'temoin': 'Nom d’un témoin (cookie)'}
REGULATEURS = {'cai': 'Commission d’accès à l’information du Québec', 'opc': 'Commissariat à la protection de la vie privée du Canada'}

SCHEMA = '''
CREATE TABLE IF NOT EXISTS vieprivee_ca56121_copies(ressource TEXT PRIMARY KEY, contenu TEXT NOT NULL DEFAULT '', etag TEXT NOT NULL DEFAULT '',
  corpus_version TEXT NOT NULL DEFAULT '', lu_le TEXT NOT NULL DEFAULT '', essai_le TEXT NOT NULL DEFAULT '', statut TEXT NOT NULL DEFAULT '',
  code TEXT NOT NULL DEFAULT '', prochain_essai TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS vieprivee_ca56121_journal(id INTEGER PRIMARY KEY, at TEXT NOT NULL, ressource TEXT NOT NULL, statut TEXT NOT NULL,
  code TEXT NOT NULL DEFAULT '', par TEXT NOT NULL DEFAULT '');
'''
TABLES = ('vieprivee_ca56121_copies', 'vieprivee_ca56121_journal')
# Réversibilité : copie d'une source publique et journal sans contenu ni terme
EXPORT = (('cabinet', 'source_vie_privee_ca_copie_locale', 'vieprivee_ca56121_copies', 'desk.sqlite3', None),
          ('cabinet', 'source_vie_privee_ca_journal', 'vieprivee_ca56121_journal', 'desk.sqlite3', None))

# Point de la liste → écran d'AxiorHub qui y répond (mots de la catégorie ou de l'intitulé, en anglais ou en français)
ECRANS = (
    (('officer', 'person in charge', 'responsable', 'governance', 'gouvernance', 'accountab'), 'Responsable et politiques', '/parametres?rubrique=cabinet#l25-gouvernance'),
    (('impact', 'pia', 'efvp', 'assessment', 'évaluation'), 'Évaluations des facteurs relatifs à la vie privée', '/parametres?rubrique=cabinet#l25-evaluations'),
    (('incident', 'breach'), 'Registre des incidents de confidentialité', '/parametres?rubrique=cabinet#l25-incidents'),
    (('access', 'rectif', 'portab', 'request', 'accès', 'demande'), 'Demandes d’accès et de rectification', '/parametres?rubrique=cabinet#l25-demandes'),
    (('transfer', 'outside quebec', 'outside québec', 'communication', 'service provider', 'contract', 'mandate', 'entente'),
     'Ententes écrites et flux examinés', '/parametres?rubrique=cabinet#l25-ententes'),
    (('retention', 'destruction', 'destroy', 'anonymi', 'conservation'), 'Données et conservation', '/parametres?rubrique=donnees'),
    (('policy', 'policies', 'transparen', 'notice', 'politique'), 'Responsable et politiques', '/parametres?rubrique=cabinet#l25-gouvernance'),
)

MESSAGES = {
    'vpca_desactivee': 'La source « vie privée au Canada » (movahedi.ca) est désactivée : aucun appel n’est fait. L’administrateur l’active dans '
                       'Paramètres › Sources (Québec et Canada).',
    'vpca_local_strict': 'Mode local strict : aucune demande ne part vers movahedi.ca (aucune tentative). La copie locale reste consultable.',
    'vpca_donnee_dossier': 'Demande refusée : elle contient une donnée d’un dossier (nom, référence, client ou partie). Seules des demandes générales '
                           'partent (catégorie de la liste, terme, nom d’un témoin, mot-clé).',
    'vpca_terme_invalide': 'Terme non accepté : 2 à 80 caractères, lettres, chiffres, espaces et ponctuation simple.',
    'vpca_nature_inconnue': 'Type de demande inconnu.',
    'vpca_quota': 'Quota quotidien de movahedi.ca atteint : nouvel essai demain (heure universelle). La copie locale reste consultable.',
    'vpca_deja_lue': 'La copie locale a déjà été relue aujourd’hui : nouvel essai demain au plus tôt.',
    'vpca_injoignable': 'movahedi.ca est injoignable pour le moment : la copie locale reste consultable.',
    'vpca_indisponible': 'movahedi.ca a répondu par une erreur : nouvel essai plus tard ; la copie locale reste consultable.',
    'vpca_reponse_inattendue': 'Réponse inattendue de movahedi.ca : rien n’a été gardé.',
    'vpca_role': 'Réservé à un avocat ou à l’administrateur (réglage et relecture : administrateur).',
    'vpca_role_admin': 'Réservé à l’administrateur du cabinet.',
    'vpca_version_perimee': 'Le réglage a changé depuis l’affichage : rechargez la page.',
    'vpca_introuvable': 'Action introuvable.',
    'vpca_requete_trop_longue': 'Demande trop longue.',
    'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.',
    'mode_local_strict': 'Mode local strict : aucune demande ne part vers movahedi.ca (aucune tentative).',
    'prestataire_non_admis': 'movahedi.ca n’est pas admis au registre des prestataires du cabinet : réactivez la source dans Paramètres › Sources.',
}
STATUTS_HTTP = {'vpca_role': '403 Forbidden', 'vpca_role_admin': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'vpca_introuvable': '404 Not Found',
                'vpca_version_perimee': '409 Conflict', 'vpca_quota': '429 Too Many Requests', 'vpca_requete_trop_longue': '413 Payload Too Large'}

_PRETS = set()


# ------------------------------------------------------------------------------------------------ schéma, réglage
def _cle_schema(desk):
    return getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))


def ensure_schema(desk):
    cle = _cle_schema(desk)
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(dt=None):
    return (dt or _maintenant()).isoformat(timespec='seconds')


def _jour_utc(dt=None):
    return (dt or _maintenant()).strftime('%Y-%m-%d')


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    try:
        from .data_policy5689 import MOTIFS
        if code in MOTIFS:
            return MOTIFS[code]
    except Exception:   # noqa: BLE001
        pass
    return 'Demande refusée.'


def reglage(desk):
    v = desk.settings(REGLAGE, None)
    v = v if isinstance(v, dict) else {}
    return {'actif': v.get('actif', True) is True,   # 5.6.123 : activé par défaut (décision de l’avocat du 17 décembre 2026)
            'revision': int(v.get('revision') or 0), 'par': str(v.get('par') or ''), 'le': str(v.get('le') or '')}


def actif(desk):
    return reglage(desk)['actif']


def local_strict(desk):
    from .selection_sources5697 import local_strict as ls
    return ls(desk)


def inscrire_prestataire(desk, admis=None):
    """movahedi.ca au registre des prestataires (source publique) ; ``admis`` suit l'activation décidée par l'administrateur."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            ligne = db.execute('SELECT revision, admis FROM prestataires5689 WHERE id=?', (PRESTATAIRE,)).fetchone()
        finally:
            db.close()
        if ligne is not None and (admis is None or bool(ligne['admis']) == bool(admis)):
            return
        enregistrer_prestataire(desk, {'id': PRESTATAIRE, 'nom': NOM_PRESTATAIRE, 'hote': HOTE, 'nature': 'source_publique', 'public': True,
                                       'admis': bool(admis), 'finalites': [FINALITE], 'categories': [], 'preuve': CONDITIONS,
                                       **({'version': ligne['revision']} if ligne is not None else {})}, 'cabinet')
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def regler(desk, owner, role, data):
    if role != 'administrateur':
        raise Stop('vpca_role_admin')
    actuel = reglage(desk)
    try:
        if int(data.get('version') if data.get('version') not in (None, '') else -1) != actuel['revision']:
            raise Stop('vpca_version_perimee')
    except (TypeError, ValueError):
        raise Stop('vpca_version_perimee') from None
    neuf = {'actif': data.get('actif') is True, 'revision': actuel['revision'] + 1, 'par': str(owner or '')[:120], 'le': _iso()}
    desk.setting(REGLAGE, neuf)
    inscrire_prestataire(desk, admis=neuf['actif'])
    desk.audit('vieprivee_ca56121_reglage', {'actif': neuf['actif'], 'revision': neuf['revision']})
    return {**neuf, 'message': ('Source activée et admise au registre des prestataires (source publique, aucune donnée de dossier). La copie locale se relit '
                                'au plus une fois par jour.') if neuf['actif'] else 'Source désactivée : aucun appel ne sera fait ; la copie locale reste lisible.'}


# ------------------------------------------------------------------------------------------------ demandes génériques
_TERME = re.compile(r"[\w .,'’()/&:+-]{2,80}")
_TEMOIN = re.compile(r'[A-Za-z0-9_.\-]{1,80}')


def donnee_du_cabinet(config, texte):
    """Même contrôle que les recherches de propriété industrielle (``pi56121.donnee_du_cabinet``) : référence ou nom d'un dossier, client,
    partie ou contact connus du cabinet. Registre illisible : vrai (prudence)."""
    try:
        from .pi56121 import donnee_du_cabinet as d
        return d(config, texte)
    except Exception:   # noqa: BLE001
        return True


def controler(desk, nature, terme):
    """Contrôle côté serveur, avant toute lecture ou tout appel : nature connue, terme général, aucune donnée de dossier."""
    if nature not in NATURES:
        raise Stop('vpca_nature_inconnue')
    terme = re.sub(r'\s+', ' ', str(terme or '')).strip()
    motif = _TEMOIN if nature == 'temoin' else _TERME
    if nature == 'loi25' and not terme:
        return ''
    if not motif.fullmatch(terme):
        raise Stop('vpca_terme_invalide')
    if donnee_du_cabinet(desk.c, terme):
        raise Stop('vpca_donnee_dossier')
    return terme


# ------------------------------------------------------------------------------------------------ réseau (REST direct)
def _entete(entetes, nom):
    for k, v in (entetes or {}).items():
        if str(k).lower() == nom.lower():
            return str(v)
    return ''


def _journal(desk, ressource, statut, code='', par=''):
    ensure_schema(desk)
    desk.db.execute('INSERT INTO vieprivee_ca56121_journal(at,ressource,statut,code,par) VALUES(?,?,?,?,?)',
                    (_iso(), ressource[:40], statut[:20], str(code)[:60], str(par or '')[:120]))
    desk.db.commit()


def _garde(desk, acteur=('cabinet', ''), requete=''):
    """Refus AVANT toute tentative : source désactivée, mode local strict, puis politique des données (registre des prestataires)."""
    if not actif(desk):
        raise Stop('vpca_desactivee')
    if local_strict(desk):
        raise Stop('vpca_local_strict')
    inscrire_prestataire(desk, admis=True)
    from .data_policy5689 import exiger
    exiger(desk.c, 'outil_mcp', PRESTATAIRE, finalite=FINALITE, requete=requete, acteur=acteur[0], role=acteur[1])


def _get(desk, chemin, etag='', acteur=('cabinet', ''), requete=''):
    """GET ``chemin`` sur movahedi.ca : (objet JSON ou None si 304, ETag). Refus lisibles, aucune adresse ni secret dans une erreur."""
    _garde(desk, acteur, requete)
    from .common import HTTP
    echange = None
    try:
        from .echanges56118 import ouvrir
        echange = ouvrir(desk, 'source_juridique', 'vie_privee_ca', hote_=HOTE, categories=('requete',), controle=False)
    except Exception:   # noqa: BLE001 — journal des échanges indisponible : il ne bloque pas seul
        echange = None
    entetes = {'Accept': 'application/json'}
    if etag:
        entetes['If-None-Match'] = etag
    try:
        if echange is not None:
            echange.commencer()
        client = HTTP(BASE, timeout=DELAI)
        brut = client.request('GET', BASE + chemin, None, entetes, MAX_REPONSE)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if echange is not None:
            try:
                echange.issue(ex) if code in ('delai_http_depasse', 'connexion_http_indisponible') else echange.confirmer(code)
            except Exception:   # noqa: BLE001
                pass
        if code == 'http_304':
            return None, etag
        if code == 'http_429':
            erreur = Stop('vpca_quota')
            erreur.retry_after = (getattr(ex, 'detail', None) or {}).get('retry_after')
            raise erreur from None
        if code in ('delai_http_depasse', 'connexion_http_indisponible'):
            raise Stop('vpca_injoignable') from None
        if code in MESSAGES or code in ('mode_local_strict',):
            raise
        raise Stop('vpca_indisponible') from None
    except AssertionError:   # essais : adresse inattendue signalée, jamais masquée
        raise
    except Exception:   # noqa: BLE001
        if echange is not None:
            try:
                echange.incertain('connexion_http_indisponible')
            except Exception:   # noqa: BLE001
                pass
        raise Stop('vpca_injoignable') from None
    if echange is not None:
        try:
            echange.confirmer()
        except Exception:   # noqa: BLE001
            pass
    try:
        obj = json.loads(brut.decode('utf-8') if isinstance(brut, (bytes, bytearray)) else brut)
    except (ValueError, UnicodeError):
        raise Stop('vpca_reponse_inattendue') from None
    if not isinstance(obj, dict):
        raise Stop('vpca_reponse_inattendue')
    return obj, _entete(client.last_headers, 'ETag')


# ------------------------------------------------------------------------------------------------ copie locale (au plus une fois par jour)
def _copie_ligne(desk, cle):
    ensure_schema(desk)
    r = desk.db.execute('SELECT * FROM vieprivee_ca56121_copies WHERE ressource=?', (cle,)).fetchone()
    return dict(r) if r else None


def _ecrire_copie(desk, cle, **valeurs):
    ensure_schema(desk)
    actuel = _copie_ligne(desk, cle) or {'ressource': cle, 'contenu': '', 'etag': '', 'corpus_version': '', 'lu_le': '', 'essai_le': '', 'statut': '',
                                         'code': '', 'prochain_essai': ''}
    actuel.update(valeurs)
    desk.db.execute('INSERT OR REPLACE INTO vieprivee_ca56121_copies(ressource,contenu,etag,corpus_version,lu_le,essai_le,statut,code,prochain_essai) '
                    'VALUES(?,?,?,?,?,?,?,?,?)', tuple(actuel[k] for k in ('ressource', 'contenu', 'etag', 'corpus_version', 'lu_le', 'essai_le', 'statut',
                                                                            'code', 'prochain_essai')))
    desk.db.commit()


def prochain_essai(desk):
    """Instant avant lequel aucune relecture n'est tentée (quota 429 : demain en heure universelle, ou ``Retry-After`` s'il est plus tard)."""
    ensure_schema(desk)
    r = desk.db.execute("SELECT MAX(prochain_essai) FROM vieprivee_ca56121_copies WHERE prochain_essai<>''").fetchone()
    return str(r[0] or '') if r else ''


def _chemin(ressource, page=1):
    base = RESSOURCES[ressource][0]
    if ressource in PAGINEES:
        return base + '?' + urlencode({'page': page, 'per_page': PAR_PAGE})
    return base


def _corpus(obj):
    meta = obj.get('meta') if isinstance(obj.get('meta'), dict) else {}
    return str(meta.get('corpus_version') or meta.get('version') or '')[:40]


def actualiser(desk, owner='cabinet', role='administrateur', maintenant=None):
    """Relecture de la copie locale : au plus une fois par jour (UTC) et par ressource, ETag envoyé, quota respecté (429 : arrêt, nouvel
    essai demain). Rend {ressource: état} ; rien n'est tenté si la source est désactivée ou en mode local strict."""
    if role != 'administrateur':
        raise Stop('vpca_role_admin')
    if not actif(desk):
        raise Stop('vpca_desactivee')
    if local_strict(desk):
        raise Stop('vpca_local_strict')
    maintenant = maintenant or _maintenant()
    jour = _jour_utc(maintenant)
    attente = prochain_essai(desk)
    if attente and _iso(maintenant) < attente:
        raise Stop('vpca_quota')
    etats = {}
    for ressource in RESSOURCES:
        page, total_pages = 1, 1
        while page <= total_pages and page <= PAGES_MAX:
            cle = ressource if ressource not in PAGINEES else '%s:%d' % (ressource, page)
            ligne = _copie_ligne(desk, cle) or {}
            if str(ligne.get('essai_le') or '')[:10] == jour and ligne.get('statut') in ('lu', 'inchange'):
                etats[cle] = 'deja_lu_aujourdhui'
                total_pages = max(total_pages, _pages_connues(ligne))
                page += 1
                continue
            try:
                obj, etag = _get(desk, _chemin(ressource, page), str(ligne.get('etag') or ''), (owner, role))
            except Stop as ex:
                code = str(ex).split(':')[0]
                if code == 'vpca_quota':
                    demain = (maintenant + timedelta(days=1)).strftime('%Y-%m-%dT00:00:00+00:00')
                    retry = getattr(ex, 'retry_after', None)
                    plus_tard = _iso(maintenant + timedelta(seconds=int(retry))) if retry else ''
                    _ecrire_copie(desk, cle, essai_le=_iso(maintenant), statut='quota', code=code, prochain_essai=max(demain, plus_tard))
                    _journal(desk, cle, 'quota', code, owner)
                    etats[cle] = 'quota'
                    etats['_arret'] = 'quota'
                    return etats
                _ecrire_copie(desk, cle, essai_le=_iso(maintenant), statut='erreur', code=code)
                _journal(desk, cle, 'erreur', code, owner)
                etats[cle] = 'erreur'
                if code in ('vpca_desactivee', 'vpca_local_strict', 'mode_local_strict', 'prestataire_non_admis') or code.startswith('loi25_'):
                    etats['_arret'] = code
                    return etats
                break
            if obj is None:
                _ecrire_copie(desk, cle, essai_le=_iso(maintenant), lu_le=_iso(maintenant), statut='inchange', code='', prochain_essai='')
                _journal(desk, cle, 'inchange', '', owner)
                etats[cle] = 'inchange'
                total_pages = max(total_pages, _pages_connues(ligne))
            else:
                _ecrire_copie(desk, cle, contenu=json.dumps(obj, ensure_ascii=False), etag=etag, corpus_version=_corpus(obj), lu_le=_iso(maintenant),
                              essai_le=_iso(maintenant), statut='lu', code='', prochain_essai='')
                _journal(desk, cle, 'lu', '', owner)
                etats[cle] = 'lu'
                total_pages = max(total_pages, _pages_connues({'contenu': json.dumps(obj)}))
            page += 1
    if any(v != 'deja_lu_aujourdhui' for k, v in etats.items() if not k.startswith('_')):   # 5.6.123 : rien de nouveau, rien au journal
        desk.audit('vieprivee_ca56121_actualiser', {k: v for k, v in etats.items() if not k.startswith('_')})
    return etats


def _pages_connues(ligne):
    try:
        meta = json.loads(ligne.get('contenu') or '{}').get('meta') or {}
        total, par = int(meta.get('total') or 0), int(meta.get('per_page') or PAR_PAGE)
        return max(1, -(-total // max(1, par)))
    except (ValueError, TypeError, AttributeError):
        return 1


def droit_canadien(desk):
    """5.6.123 : vrai si le cabinet pratique un droit canadien (principal ou secondaire). Activée par défaut, la source n'est relue
    automatiquement que pour ces cabinets ; ailleurs, seule une relecture demandée par l'administrateur la contacte."""
    try:
        from .juridiction56120 import droits_pratiques
        return any(str(c).upper().startswith('CA') for c in droits_pratiques(desk))
    except Exception:   # noqa: BLE001 — profil illisible : aucune relecture automatique
        return False


def maintenance(desk, maintenant=None):
    """Relecture quotidienne facultative (tâche du serveur) : rien si la source est désactivée ou en mode local strict ; jamais d'erreur."""
    try:
        if not actif(desk) or local_strict(desk) or not droit_canadien(desk):
            return {}
        return actualiser(desk, 'serveur', 'administrateur', maintenant)
    except Stop:
        return {}


def _contenus(desk, ressource):
    ensure_schema(desk)
    if ressource in PAGINEES:
        rows = desk.db.execute("SELECT * FROM vieprivee_ca56121_copies WHERE ressource LIKE ? AND contenu<>''", (ressource + ':%',)).fetchall()
        rows = sorted((dict(r) for r in rows), key=lambda r: int(r['ressource'].split(':')[1]))
    else:
        r = _copie_ligne(desk, ressource)
        rows = [r] if r and r.get('contenu') else []
    return rows


def _liste(obj):
    data = obj.get('data')
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for k in ('items', 'results', 'regimes', 'rules', 'deadlines', 'checklist'):
            if isinstance(data.get(k), list):
                return data[k]
    return []


def copie(desk, ressource):
    """Copie locale d'une ressource (lue hors ligne) : éléments, version du corpus, date de lecture ; vide si jamais lue."""
    rows = _contenus(desk, ressource)
    elements = []
    for r in rows:
        try:
            elements += [x for x in _liste(json.loads(r['contenu'])) if isinstance(x, dict)]
        except ValueError:
            continue
    return {'ressource': ressource, 'elements': elements, 'corpus_version': rows[0]['corpus_version'] if rows else '',
            'lu_le': max((r['lu_le'] for r in rows), default=''), 'presente': bool(rows)}


def _t(x, *cles):
    for k in cles:
        v = x.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            return str(v)
    return ''


def _lien_sur(url):
    url = str(url or '').strip()
    return url if re.fullmatch(r'https://[A-Za-z0-9.-]+(/[^\s"<>]*)?', url) else ''


def ecran_pour(point):
    texte = ' '.join(str(point.get(k) or '') for k in ('categorie', 'titre')).lower()
    for mots, libelle, chemin in ECRANS:
        if any(m in texte for m in mots):
            return {'libelle': libelle, 'chemin': chemin}
    return None


def liste_loi25(desk):
    c = copie(desk, 'loi25')
    points = []
    for i, x in enumerate(c['elements']):
        p = {'id': _t(x, 'id', 'key', 'slug') or str(i + 1), 'categorie': _t(x, 'category', 'categorie', 'section'),
             'titre': _t(x, 'title', 'requirement', 'name', 'label', 'check'), 'detail': _t(x, 'description', 'summary', 'guidance', 'details')[:600],
             'reference': _t(x, 'citation', 'reference', 'law_reference', 'article', 'provision'), 'lien': _lien_sur(_t(x, 'source_url', 'url', 'link'))}
        p['ecran'] = ecran_pour(p)
        points.append(p)
    return {**{k: c[k] for k in ('corpus_version', 'lu_le', 'presente')}, 'points': points}


def regle_incident_loi25(desk):
    """Règle de notification d'un incident pour la Loi 25 dans la copie (texte de la source) ; ``None`` si absente."""
    c = copie(desk, 'incidents')
    for x in c['elements']:
        brut = json.dumps(x, ensure_ascii=False).lower()
        if 'law 25' in brut or 'loi 25' in brut or 'quebec' in brut or 'québec' in brut:
            return {'regime': _t(x, 'regime', 'name', 'law', 'jurisdiction', 'title') or 'Loi 25 (Québec)',
                    'regle': _t(x, 'standard', 'deadline', 'timing', 'rule', 'notification', 'summary', 'description')[:400],
                    'lien': _lien_sur(_t(x, 'source_url', 'url', 'link')), 'corpus_version': c['corpus_version'], 'lu_le': c['lu_le']}
    return None


def chercher(desk, owner, role, data):
    """Recherche générique : dans la copie locale (liste Loi 25, glossaire, décisions ; hors ligne), ou nom d'un témoin auprès de la source.
    Contrôle côté serveur AVANT toute lecture : une donnée de dossier est refusée."""
    if role not in ('administrateur', 'avocat'):
        raise Stop('vpca_role')
    nature = str(data.get('nature') or '')
    terme = controler(desk, nature, data.get('terme'))
    if not actif(desk) and nature == 'temoin':
        raise Stop('vpca_desactivee')
    bas = terme.lower()
    resultats = []
    if nature == 'temoin':
        obj, _etag = _get(desk, '/api/v1/cookies/classify?' + urlencode({'name': terme}), '', (owner, role), terme)
        d = obj.get('data') if isinstance(obj.get('data'), dict) else {}
        resultats.append({'titre': _t(d, 'name', 'cookie') or terme, 'texte': ' · '.join(x for x in (
            _t(d, 'vendor'), _t(d, 'purpose', 'category'), _t(d, 'party', 'first_party'), _t(d, 'retention', 'typical_retention')) if x), 'lien': ''})
        _journal(desk, 'temoin', 'lu', '', owner)
        c = {'corpus_version': _corpus(obj), 'lu_le': _iso()}
    elif nature == 'loi25':
        l = liste_loi25(desk)
        c = l
        for p in l['points']:
            if not bas or bas in (p['categorie'] + ' ' + p['titre'] + ' ' + p['detail']).lower():
                resultats.append({'titre': p['titre'], 'texte': p['detail'], 'lien': p['lien']})
    else:
        c = copie(desk, nature)
        for x in c['elements']:
            if nature == 'glossaire':
                titre, texte = _t(x, 'term', 'name', 'title'), _t(x, 'definition', 'summary', 'description')
                lien = _lien_sur(_t(x, 'source_url', 'url'))
            else:
                titre = ' · '.join(y for y in (_t(x, 'title'), _t(x, 'date'), REGULATEURS.get(_t(x, 'regulator').lower(), _t(x, 'regulator'))) if y)
                texte, lien = _t(x, 'summary', 'description'), _lien_sur(_t(x, 'source_url', 'url'))
            if bas in (titre + ' ' + texte + ' ' + _t(x, 'slug', 'id')).lower():
                resultats.append({'titre': titre, 'texte': texte[:800], 'lien': lien})
    return {'nature': nature, 'resultats': resultats[:20], 'total': len(resultats), 'corpus_version': c.get('corpus_version', ''), 'lu_le': c.get('lu_le', ''),
            'mention': MENTION, 'pistes': 'Pistes à vérifier sur la source officielle (lien) ; jamais une conclusion.',
            'message': ('%d résultat(s).' % len(resultats)) if resultats else 'Aucun résultat dans la copie locale.'}


def etat(desk):
    ensure_schema(desk)
    r = reglage(desk)
    copies = [dict(x) for x in desk.db.execute('SELECT ressource, corpus_version, lu_le, essai_le, statut, code FROM vieprivee_ca56121_copies ORDER BY ressource')]
    journal = [dict(x) for x in desk.db.execute('SELECT at, ressource, statut, code FROM vieprivee_ca56121_journal ORDER BY id DESC LIMIT 10')]
    return {'actif': r['actif'], 'revision': r['revision'], 'local_strict': local_strict(desk), 'copies': copies, 'journal': journal,
            'prochain_essai': prochain_essai(desk), 'mention': MENTION}


# ------------------------------------------------------------------------------------------------ affichage
def _date_lecture(iso):
    return str(iso or '')[:16].replace('T', ' ') or 'jamais'


def _feuille(prefix):
    try:
        from .shell501 import BUNDLE
        if 'v56121-rgpd.css' in BUNDLE:
            return ''
    except Exception:   # noqa: BLE001
        pass
    return '<link rel="stylesheet" href="%s/static/v56121-rgpd.css">' % e(prefix, quote=True)


def _mention_html(corpus='', lu_le=''):
    return '<p class="vpca-mention" data-vpca-mention>%s%s</p>' % (e(MENTION), e(' Version du corpus : %s ; copie lue le %s (UTC).' % (
        corpus or 'inconnue', _date_lecture(lu_le))) if (corpus or lu_le) else '')


def bloc_loi25_html(desk, prefix, role):
    """Confidentialité (Loi 25), à côté de la gouvernance : liste de contrôle de la source, chaque point relié à l'écran d'AxiorHub ;
    décisions comme pistes ; recherche dans la copie locale. Aucun jugement sur la situation du cabinet."""
    if not actif(desk) and not copie(desk, 'loi25')['presente']:
        return ('<details class="l25-bloc vpca" id="vpca-loi25"><summary>Liste de contrôle de la Loi 25 (source publique)</summary>'
                '<p class="ax-muted" data-vpca-desactivee>Source « vie privée au Canada » (movahedi.ca) désactivée : rien n’est lu ni envoyé. '
                'L’administrateur peut l’activer dans <a href="%s">Paramètres › Sources</a>.</p>%s</details>') % (
            e(prefix + '/parametres?rubrique=recherche#vpca-reglage', quote=True), _feuille(prefix))
    l = liste_loi25(desk)
    lignes = []
    for p in l['points']:
        ecran = ('<a href="%s">%s</a>' % (e(prefix + p['ecran']['chemin'], quote=True), e(p['ecran']['libelle'])) if p['ecran']
                 else '<span class="ax-muted">Aucun écran d’AxiorHub : à apprécier par le responsable</span>')
        ref = e(p['reference']) + ((' <a href="%s" rel="noopener noreferrer" target="_blank">source</a>' % e(p['lien'], quote=True)) if p['lien'] else '')
        lignes.append('<tr data-vpca-point="%s"><td>%s</td><td><strong>%s</strong>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(p['id'], quote=True), e(p['categorie'] or '—'), e(p['titre'] or '—'), ('<br><span class="ax-muted">%s</span>' % e(p['detail'])) if p['detail'] else '',
            ref or '—', ecran))
    tableau = ('<div class="rg121-table"><table class="vpca-table"><caption>Liste de contrôle (texte de la source, en anglais)</caption><thead><tr>'
               '<th scope="col">Catégorie</th><th scope="col">Point</th><th scope="col">Référence</th><th scope="col">Écran d’AxiorHub</th></tr></thead>'
               '<tbody>%s</tbody></table></div>') % ''.join(lignes) if lignes else \
        '<p class="ax-muted" data-vpca-sans-copie>Copie locale absente : l’administrateur la relit depuis Paramètres › Sources.</p>'
    dec = copie(desk, 'decisions')
    pistes = ''.join('<li>%s%s</li>' % (e(' · '.join(y for y in (_t(x, 'date'), _t(x, 'title'), REGULATEURS.get(_t(x, 'regulator').lower(), _t(x, 'regulator'))) if y)),
                                        (' — <a href="%s" rel="noopener noreferrer" target="_blank">lien officiel à vérifier</a>' % e(_lien_sur(_t(x, 'source_url')), quote=True))
                                        if _lien_sur(_t(x, 'source_url')) else '') for x in dec['elements'][:8])
    recherche = ('<form class="vpca-recherche" data-vpca-chercher data-api="%s" novalidate><label class="d98-champ">Chercher (copie locale ; un nom de témoin est demandé à la source)'
                 '<select name="nature">%s</select></label><label class="d98-champ">Terme (général : jamais un nom ni une référence de dossier)'
                 '<input type="text" name="terme" maxlength="80" autocomplete="off" spellcheck="false"></label>'
                 '<button class="ax-btn ghost" type="submit">Chercher</button><p class="d97-statut" role="status" aria-live="polite" data-vpca-statut></p>'
                 '<ul class="vpca-resultats" data-vpca-resultats></ul></form>') % (
        e(prefix + '/api440/' + PREFIXE + 'chercher', quote=True), ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v)) for k, v in NATURES.items()))
    return ('<details class="l25-bloc vpca" id="vpca-loi25" open><summary>Liste de contrôle de la Loi 25 (source publique, à côté de votre gouvernance)</summary>'
            '<p class="ax-muted">Aide à la revue : chaque point renvoie à l’écran d’AxiorHub qui y répond. Cette liste ne dit pas si le cabinet respecte '
            'la loi : l’appréciation appartient au responsable de la protection des renseignements personnels.</p>%s'
            '<h4>Décisions de la CAI et du Commissariat (pistes)</h4>%s%s%s<script defer src="%s"></script>%s</details>') % (
        tableau, ('<ul class="vpca-pistes">%s</ul>' % pistes) if pistes else '<p class="ax-muted">Aucune décision dans la copie locale.</p>',
        recherche, _mention_html(l['corpus_version'], l['lu_le']), e(prefix + '/static/v56121-vieprivee.js', quote=True), _feuille(prefix))


def rappel_incident_html(desk):
    """Registre des incidents : rappel de la règle de notification de la source ; la décision reste à l'avocat."""
    try:
        r = regle_incident_loi25(desk)
    except Exception:   # noqa: BLE001
        r = None
    if not r:
        return ''
    return ('<p class="vpca-rappel" role="note" data-vpca-incident>Règle de notification selon la source (%s) : « %s ». La décision de notifier, et '
            'quand, reste à l’avocat.%s</p>%s') % (
        e(r['regime']), e(r['regle'] or 'voir la source'), (' <a href="%s" rel="noopener noreferrer" target="_blank">Lien officiel</a>' % e(r['lien'], quote=True)) if r['lien'] else '',
        _mention_html(r['corpus_version'], r['lu_le']))


def carte_reglage_html(desk, prefix, role):
    """Paramètres › Sources (Québec et Canada) : activation par l'administrateur, état de la copie, journal (sans terme ni contenu)."""
    s = etat(desk)
    copies = ''.join('<li>%s : %s (%s, corpus %s)</li>' % (e(c['ressource']), e({'lu': 'lue', 'inchange': 'inchangée (ETag)', 'quota': 'quota atteint',
                                                                                 'erreur': 'erreur'}.get(c['statut'], c['statut'] or '—')),
                                                           e(_date_lecture(c['lu_le'] or c['essai_le'])), e(c['corpus_version'] or '—')) for c in s['copies'])
    journal = ''.join('<li>%s · %s · %s%s</li>' % (e(_date_lecture(j['at'])), e(j['ressource']), e(j['statut']), (' · ' + e(message(j['code']))) if j['code'] else '')
                      for j in s['journal'])
    corps = ('<p data-vpca-actif="%s">Source « vie privée au Canada » (movahedi.ca) : <strong>%s</strong>. %s</p>'
             '<p class="ax-muted">Contenu éducatif (liste de contrôle de la Loi 25, glossaire, décisions de la CAI et du Commissariat, règles de notification '
             'd’un incident). Seules des demandes générales partent, jamais une donnée de dossier ; copie locale relue au plus une fois par jour ; '
             'quota public respecté. <a href="%s" rel="noopener noreferrer" target="_blank">Conditions de l’API</a>.</p>') % (
        '1' if s['actif'] else '0', 'activée' if s['actif'] else 'désactivée',
        e(MESSAGES['vpca_local_strict']) if s['local_strict'] else '', e(CONDITIONS, quote=True))
    if s['prochain_essai']:
        corps += '<p class="ax-alert" role="status" data-vpca-quota>%s</p>' % e(MESSAGES['vpca_quota'])
    if role == 'administrateur':
        corps += ('<form class="d97-form d98-form vpca-form" data-d97-api="%sreglage" data-d97-apres="recharger" novalidate>'
                  '<input type="hidden" name="version" value="%d"><label class="l25-case"><input type="checkbox" name="actif"%s> '
                  '<span>Activer la source (elle est alors admise au registre des prestataires comme source publique)</span></label>'
                  '<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer</button><span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
            e(PREFIXE, quote=True), s['revision'], ' checked' if s['actif'] else '')
        if s['actif']:
            corps += ('<form class="d97-form d98-form vpca-form" data-d97-api="%sactualiser" data-d97-apres="recharger" novalidate>'
                      '<input type="hidden" name="cle" value="%s"><div class="d98-actions"><button class="ax-btn ghost" type="submit">Relire la copie locale</button>'
                      '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (e(PREFIXE, quote=True), secrets.token_hex(8))
    corps += ('<details class="vpca-details"><summary>Copie locale et journal des échanges</summary><ul>%s</ul><ul class="vpca-journal">%s</ul></details>' % (
        copies or '<li>Aucune copie locale.</li>', journal or '<li>Aucun échange.</li>'))
    return ('<section class="ax-card vpca" id="vpca-reglage" aria-labelledby="vpca-titre"><h3 id="vpca-titre">Vie privée au Canada (movahedi.ca)</h3>%s%s%s</section>') % (
        corps, _mention_html(), _feuille(prefix))


# ------------------------------------------------------------------------------------------------ routes
def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'etat'
    if method != 'POST':
        return False
    return action == 'chercher' or (action in ('reglage', 'actualiser') and role == 'administrateur')


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56121/vieprivee/<action>`` : ``etat`` (GET), ``chercher`` (POST ; avocat et administrateur) ; ``reglage``, ``actualiser``
    (POST, administrateur). CSRF, no-store ; refus lisibles (désactivée, local strict, donnée de dossier, quota)."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('etat', 'chercher', 'reglage', 'actualiser'):
            raise Stop('vpca_introuvable')
        if not allowed(role, method, name):
            raise Stop('vpca_role_admin' if role == 'avocat' else 'vpca_role')
        if method in ('GET', 'HEAD'):
            return out(etat(desk))
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 8000:
            raise Stop('vpca_requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if action == 'reglage':
            return out(regler(desk, owner, role, data))
        if action == 'actualiser':
            etats = actualiser(desk, owner, role)
            if etats.get('_arret') == 'quota':
                raise Stop('vpca_quota')
            if etats.get('_arret'):
                raise Stop(etats['_arret'])
            lus = sum(1 for k, v in etats.items() if not k.startswith('_') and v in ('lu', 'inchange'))
            deja = sum(1 for k, v in etats.items() if v == 'deja_lu_aujourdhui')
            if not lus and deja:
                raise Stop('vpca_deja_lue')
            return out({'etats': etats, 'message': 'Copie locale relue (%d ressource(s)).' % lus})
        return out(chercher(desk, owner, role, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code)}, STATUTS_HTTP.get(code, '422 Unprocessable Entity'))

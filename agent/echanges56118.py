"""5.6.118 (lot I, I2 — audit E08) : échanges réellement effectués par une mission.

Une ligne dans la mission (« Modèle local ; 2 registres consultés ; coût connu 0,04 USD ; autres coûts non disponibles ») et « Détails des
échanges » : modèle, services contactés, catégories de données, heure, état de l'appel.

- **Chaque transport** d'une mission est inscrit ici avec son état : ``autorise`` (contrôles passés, rien n'est parti), ``commence`` (marqué
  juste avant que les octets partent), ``confirme`` (une réponse est revenue, même une erreur du service), ``refuse`` (refusé AVANT envoi :
  ce n'est pas un envoi), ``incertain`` (parti, sans réponse sûre : délai dépassé, coupure, arrêt pendant l'appel). Un délai dépassé après
  le départ est « incertain », jamais un faux zéro ; un appel resté « commencé » sans retour (processus arrêté) se lit « incertain ».
- **Identifiant d'appel commun, sans second grand livre** : la colonne ``appel`` porte l'identifiant de la réservation du registre du
  budget (``budget_ledger5689.call_id``) quand il y en a une, sinon l'identifiant de l'échange ; le même identifiant est posé sur le span de
  l'appel (``traces5694``, attribut ``axiorhub.appel.id``). Aucun montant n'est écrit ici : le coût est LU dans le registre du budget.
- **Branchements** : appels au modèle (``model._traced`` : autorisé avant, ``arret5643.interruptible`` : commencé à l'émission, issue
  après) ; transports HTTP externes d'une mission (``common.HTTP.request`` via ``passerelle5689.installer``) ; pages ouvertes par le
  navigateur supervisé ; recherches web d'Unsloth (lot E) par ``recherche_web_unsloth``, un service contacté de plus.
- **Accord de mission** (``accord56118``) : quand la mission en a un, ses bornes sont relues ici, juste avant l'effet ; un refus est inscrit
  « refusé » et rien ne part.
- **Confidentialité** : liste fermée de valeurs (codes, hôte sans chemin ni paramètre, modèle, catégories prévues) ; jamais d'en-tête
  Authorization, de clé, de cookie, de PIN, d'adresse à jeton ni de texte de document. Une valeur hors format est remplacée, jamais écrite.
- Une panne du journal ne bloque ni n'ouvre aucun envoi (le refus d'un accord, lui, bloque toujours). Aucune purge automatique.
"""
import contextvars
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading

from .common import Stop

SCHEMA = '''CREATE TABLE IF NOT EXISTS echanges56118(id TEXT PRIMARY KEY, appel TEXT NOT NULL DEFAULT '', mission TEXT NOT NULL DEFAULT '',
  travail TEXT NOT NULL DEFAULT '', genre TEXT NOT NULL, service TEXT NOT NULL, hote TEXT NOT NULL DEFAULT '', modele TEXT NOT NULL DEFAULT '',
  local INTEGER NOT NULL DEFAULT 0, categories TEXT NOT NULL DEFAULT '[]', etat TEXT NOT NULL, motif TEXT NOT NULL DEFAULT '',
  accord TEXT NOT NULL DEFAULT '', autorise_le TEXT NOT NULL, commence_le TEXT NOT NULL DEFAULT '', fin_le TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS echanges56118_mission ON echanges56118(mission, autorise_le);
CREATE INDEX IF NOT EXISTS echanges56118_travail ON echanges56118(travail);
CREATE INDEX IF NOT EXISTS echanges56118_appel ON echanges56118(appel);
'''
# export de réversibilité (``export5688.MODULES_DECLARANTS``) : le journal suit la mission et son dossier (aucun contenu, aucun secret)
EXPORT = (('missions', 'echanges_des_missions', 'echanges56118', 'desk.sqlite3', ('mission', 'missions_v567', 'id', 'matter')),)
ETATS = {'autorise': 'Autorisé', 'commence': 'Commencé', 'confirme': 'Confirmé', 'refuse': 'Refusé (rien n’est parti)', 'incertain': 'Incertain'}
FINAUX = ('confirme', 'refuse', 'incertain')
GENRES = {'modele': 'Modèle', 'registre': 'Registre', 'source_juridique': 'Source juridique', 'recherche_web': 'Recherche web',
          'navigateur': 'Navigateur supervisé', 'lecture_http': 'Lecture sans navigateur', 'service': 'Service'}
CATEGORIES = {'texte_demande': 'Texte de la demande', 'contenu_dossier': 'Contenu du dossier (pseudonymisé si externe)', 'pieces': 'Pièces choisies',
              'courriel': 'Courriel', 'identite_societe': 'Identité d’une société', 'requete_juridique': 'Requête juridique',
              'requete_web': 'Termes de recherche', 'adresse_page': 'Adresse de la page', 'requete': 'Requête au service'}
# service → (genre, opération de l'accord, catégories) ; les autres hôtes externes : « service »
SERVICES = {'registres': ('registre', 'registre', ['identite_societe']), 'legifrance': ('source_juridique', 'source_juridique', ['requete_juridique']),
            'sources_juridiques': ('source_juridique', 'source_juridique', ['requete_juridique']),
            'tavily': ('recherche_web', 'recherche_web', ['requete_web']),
            'unsloth_recherche': ('recherche_web', 'recherche_web', ['requete_web']),        # lot E : recherches web d'Unsloth
            'openai': ('modele', 'modele_externe', ['texte_demande']), 'anthropic': ('modele', 'modele_externe', ['texte_demande']),
            'mistral': ('modele', 'modele_externe', ['texte_demande']), 'openrouter': ('modele', 'modele_externe', ['texte_demande']),
            'chatgpt': ('modele', 'modele_externe', ['texte_demande'])}
NOMS = {'unsloth_recherche': 'Recherches web d’Unsloth', 'local': 'Modèle local du cabinet'}
# codes d'une issue où le service a RÉPONDU (même par une erreur) : l'échange a eu lieu. Les autres, après le départ : incertain.
REPONDU = ('generation_ia_incomplete', 'generation_ia_raisonnement_epuise', 'reponse_trop_volumineuse', 'contexte_ia_insuffisant',
           'reponse_ia_illisible', 'reponse_consommee_en_raisonnement', 'json_invalide')
PERIME_MINUTES = 15          # « commencé » sans retour depuis ce délai : lu « incertain » (processus arrêté pendant l'appel)
_CODE = re.compile(r'[a-z0-9][a-z0-9_.:-]{0,79}')
_MODELE = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/+-]{0,119}')
_HOTE = re.compile(r'[a-z0-9][a-z0-9.-]{0,252}')
_ID = re.compile(r'[0-9a-f]{32}')
_SECRET = re.compile(r'authorization|bearer|cookie|token|jeton|apikey|api_key|secret|password|mot.?de.?passe|\bpin\b|sk-', re.I)

_MISSION = contextvars.ContextVar('axiorhub_echanges56118_mission', default='')    # navigateur supervisé : mission de la séance
_COURANT = contextvars.ContextVar('axiorhub_echanges56118_courant', default=None)  # échange du modèle en cours dans ce fil
_schemas = set()
_verrou = threading.Lock()
_missions_de_travail = {}


# ======================================================================================== valeurs admises (liste fermée)
def _code(valeur, defaut=''):
    v = str(valeur or '').split(':', 1)[0].strip()
    return v if _CODE.fullmatch(v) and not _SECRET.search(v) else defaut


def _modele(valeur):
    v = str(valeur or '').strip()
    return v if _MODELE.fullmatch(v) and '@' not in v and not _SECRET.search(v) else ''


def hote(valeur):
    """Hôte seul : jamais de schéma, d'identifiant, de chemin, de paramètre ni de fragment (une adresse à jeton n'est pas écrite)."""
    v = str(valeur or '').strip().lower()
    if '://' in v or '/' in v or '?' in v or '@' in v:
        from urllib.parse import urlsplit
        try:
            v = urlsplit(v if '://' in v else 'https://' + v).hostname or ''
        except ValueError:
            return ''
    v = v.rstrip('.')
    return v if _HOTE.fullmatch(v) else ''


def _categories(valeurs):
    return sorted({str(v) for v in valeurs or () if str(v) in CATEGORIES})


# ======================================================================================== base
def _connexion(state_dir):
    chemin = Path(state_dir) / 'desk.sqlite3'
    if not chemin.is_file():
        return None
    db = sqlite3.connect(chemin, timeout=5)
    db.row_factory = sqlite3.Row
    try:
        _assurer(db, str(chemin))
        if db.in_transaction:
            db.commit()
    except sqlite3.Error:
        db.close()
        raise
    return db


def schema(desk):
    desk.db.executescript(SCHEMA)


def _maintenant():
    return datetime.now(timezone.utc).isoformat()


def _state_dir(cible):
    if isinstance(cible, (str, Path)):
        return str(cible)
    return str((getattr(cible, 'c', None) or {}).get('state_dir') or '')


# ======================================================================================== contexte de mission
def definir_mission(mission):
    """Fil du navigateur supervisé : les échanges de ce fil (pages, appels au modèle) appartiennent à cette mission."""
    return _MISSION.set(str(mission or '')[:64])


def _travail_courant():
    from .arret5643 import current_job
    job = current_job()
    if not job or not job.get('job_id'):
        return ''
    try:
        from .routage5682 import _mission
        return str(_mission() or job['job_id'])
    except Exception:   # noqa: BLE001
        return str(job['job_id'])


def _mission_de_travail(db, travail, state_dir=''):
    if not travail:
        return ''
    cle = (str(state_dir), str(travail))
    if cle in _missions_de_travail:
        return _missions_de_travail[cle]
    try:
        row = db.execute('SELECT id FROM missions_v567 WHERE job_id=? ORDER BY created DESC LIMIT 1', (int(travail),)).fetchone()
    except (sqlite3.Error, ValueError):
        return ''
    mission = row[0] if row else ''
    if len(_missions_de_travail) > 512:
        _missions_de_travail.clear()
    if mission:                              # une mission trouvée ne change plus ; une absence est relue (mission créée ensuite)
        _missions_de_travail[cle] = mission
    return mission


# ======================================================================================== un échange
class Echange:
    """Un transport inscrit. Les transitions ne reviennent jamais en arrière (un état final n'est plus modifié)."""

    def __init__(self, state_dir, ident, mission=''):
        self.state_dir, self.id, self.mission = state_dir, ident, mission
        self.commence = False

    def _maj(self, etat, depuis, motif='', **colonnes):
        try:
            db = _connexion(self.state_dir)
        except sqlite3.Error:
            return
        if db is None:
            return
        try:
            champs = ['etat=?', 'motif=CASE WHEN ?<>\'\' THEN ? ELSE motif END']
            valeurs = [etat, _code(motif), _code(motif)]
            for k, v in colonnes.items():
                champs.append('%s=?' % k)
                valeurs.append(v)
            db.execute('UPDATE echanges56118 SET %s WHERE id=? AND etat IN (%s)' % (', '.join(champs), ','.join('?' * len(depuis))),
                       valeurs + [self.id] + list(depuis))
            db.commit()
        except sqlite3.Error:
            pass
        finally:
            db.close()

    def commencer(self):
        if not self.commence:
            self.commence = True
            self._maj('commence', ('autorise',), commence_le=_maintenant())

    def confirmer(self, motif='', appel=''):
        self._maj('confirme', ('autorise', 'commence'), motif, fin_le=_maintenant(), **({'appel': appel} if _ID.fullmatch(str(appel or '')) else {}))

    def refuser(self, motif):
        """Refus AVANT envoi. Si l'envoi avait commencé, ce n'est plus un refus : l'issue est incertaine."""
        if self.commence:
            return self.incertain(motif)
        self._maj('refuse', ('autorise',), motif, fin_le=_maintenant())

    def incertain(self, motif='', appel=''):
        self._maj('incertain', ('autorise', 'commence'), motif or 'sans_reponse', fin_le=_maintenant(),
                  **({'appel': appel} if _ID.fullmatch(str(appel or '')) else {}))

    def issue(self, erreur=None, envoye=None, appel=''):
        """Issue d'après l'exception : avant départ → refusé ; réponse reçue → confirmé ; sinon incertain (jamais un faux zéro)."""
        if erreur is None:
            return self.confirmer(appel=appel)
        code = _code(str(erreur), 'erreur')
        parti = self.commence if envoye is None else bool(envoye)
        if not parti:
            return self.refuser(code)
        if code.startswith('http_') or code in REPONDU:
            return self.confirmer(code, appel=appel)
        return self.incertain(code, appel=appel)


def ouvrir(cible, genre, service, *, hote_='', modele='', local=False, categories=(), mission='', travail='', operation='', site='',
           controle=True, desk=None, acteur=None):
    """Inscrit un transport « autorisé » après avoir relu l'accord de la mission (s'il y en a un). Refus d'accord : inscrit « refusé »,
    l'extension précise est demandée, puis ``Stop`` (rien ne part). Hors mission : ``None`` (rien n'est inscrit)."""
    state_dir = _state_dir(cible)
    if not state_dir:
        return None
    if not mission and not travail:
        mission = _MISSION.get()
        travail = '' if mission else _travail_courant()
        if not mission and not travail:
            return None                          # hors mission et hors travail : rien à inscrire (aucune base ouverte)
    try:
        db = _connexion(state_dir)
    except sqlite3.Error:
        return None
    if db is None:
        return None
    refus = None
    try:
        mission = mission or _mission_de_travail(db, travail, state_dir)
        if not mission:
            return None
        ident = secrets.token_hex(16)
        genre_ = genre if genre in GENRES else 'service'
        ligne = [ident, ident, mission[:64], str(travail)[:32], genre_, _code(service, 'service'), hote(hote_), _modele(modele), int(bool(local)),
                 json.dumps(_categories(categories)), 'autorise', '', '', _maintenant()]
        if controle and operation:
            from . import accord56118
            try:
                accord = accord56118.dernier_accord(db, mission)
            except sqlite3.Error:
                accord = None
            if accord is not None:
                ligne[12] = accord['id']
                try:
                    accord56118.controler(db, accord['id'], operation, site or hote_, desk=desk, acteur=acteur)
                except accord56118.HorsPerimetre as ex:
                    accord56118.demander_extension(db, accord['id'], ex.extension)
                    refus = ex
                except Stop as ex:
                    refus = ex
        if refus is not None:
            ligne[10], ligne[11] = 'refuse', _code(str(refus), 'refuse')
        db.execute('INSERT INTO echanges56118(id,appel,mission,travail,genre,service,hote,modele,local,categories,etat,motif,accord,autorise_le) '
                   'VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', ligne)
        if refus is not None:
            db.execute('UPDATE echanges56118 SET fin_le=? WHERE id=?', (_maintenant(), ident))
        db.commit()
    except sqlite3.Error:
        return None
    finally:
        db.close()
    if refus is not None:
        out = Stop(_code(str(refus), 'accord_refuse'))
        out.extension = getattr(refus, 'extension', None)
        raise out
    return Echange(state_dir, ident, mission)


# ======================================================================================== appels au modèle
def pour_modele(cfg, stage=''):
    """``model._traced`` : avant l'appel. Rend l'échange (ou None hors mission) ; l'accord refusé lève ``Stop``."""
    cfg = cfg if isinstance(cfg, dict) else {}
    cfg.pop('_echange56118', None)
    cfg.pop('_budget_call5689', None)        # l'identifiant de réservation sera celui de CET appel, jamais celui d'un précédent
    state_dir = cfg.get('state_dir')
    if not state_dir:
        return None
    type_ = str(cfg.get('provider_type') or cfg.get('type') or 'ollama')
    from .moteur56118 import est_local as _local118   # 5.6.118 (lot E1) : moteur local à une adresse locale : échange local
    local = _local118(cfg)
    service = 'local' if local else _code(cfg.get('provider_id') or type_, 'externe')
    try:
        hote_ = '' if local else hote(cfg.get('url'))
    except Exception:   # noqa: BLE001
        hote_ = ''
    ech = ouvrir(state_dir, 'modele', service, hote_=hote_, modele=cfg.get('model') or '', local=local, categories=('texte_demande', 'contenu_dossier'),
                 operation='modele_local' if local else 'modele_externe')
    if ech is not None:
        cfg['_echange56118'] = ech.id
        ech._jeton = _COURANT.set(ech)
        if cfg.get('forcage56119'):   # 5.6.119 (lot E3) : modèle forcé depuis la zone d'instruction : « choisi par l'utilisateur »
            from .forcages56119 import noter_echange
            noter_echange(state_dir, ech.id)
    return ech


def emission(cfg):
    """``arret5643.interruptible`` : la pause vient d'être relue, l'appel part MAINTENANT."""
    ech = _COURANT.get()
    if ech is not None and isinstance(cfg, dict) and cfg.get('_echange56118') == ech.id:
        ech.commencer()


def fin_modele(cfg, ech, erreur=None):
    if ech is None:
        return
    try:
        cfg = cfg if isinstance(cfg, dict) else {}
        appel = str(cfg.get('_budget_call5689') or '')
        envoye = None
        if cfg.get('_emission5689') == 'preparee':      # réservation faite, rien n'est parti (registre du budget)
            envoye = False
        ech.issue(erreur, envoye=envoye, appel=appel)
    finally:
        try:
            _COURANT.reset(ech._jeton)
        except (AttributeError, ValueError):
            _COURANT.set(None)


def appel_courant(cfg):
    """Identifiant d'appel commun (registre du budget, sinon échange) pour le span de ``traces5694``."""
    cfg = cfg if isinstance(cfg, dict) else {}
    for cle in ('_budget_call5689', '_echange56118'):
        v = str(cfg.get(cle) or '')
        if _ID.fullmatch(v):
            return v
    return ''


# ======================================================================================== transports HTTP externes d'une mission
def suivi_http(client, methode, url):
    """``common.HTTP.request`` (posé par ``passerelle5689.installer``) : transport externe d'une mission → échange. Hôte local ou service du
    cabinet, client local, appel au modèle déjà suivi, hors mission : None."""
    if getattr(client, 'local_only', False) or _COURANT.get() is not None:
        return None
    from . import passerelle5689 as PS
    config = PS._etat.get('config')
    if not config:
        return None
    h = hote(url)
    if not h or PS._locale(h) or h in PS.services_prives(config) or h in _hotes_modeles(config):
        return None                             # un appel au modèle est suivi par ``model._traced`` (jamais deux fois)
    from .sorties56113 import service_de
    service = service_de(config, h)
    genre, operation, categories = SERVICES.get(service, ('service', 'service_externe', ['requete']))
    if genre == 'modele':
        return None
    return ouvrir(config.get('state_dir') or '', genre, service, hote_=h, categories=categories, operation=operation, site=h)


def _hotes_modeles(config):
    out = set()
    for p in ((config or {}).get('ai_providers') or {}).values():
        if isinstance(p, dict) and p.get('url'):
            out.add(hote(p['url']))
    return out


def recherche_web_unsloth(cible, requete_hote='', mission=''):
    """Lot E (à brancher) : une recherche web lancée par Unsloth est un service contacté de plus. Usage : ``ech = recherche_web_unsloth(...)``,
    ``ech.commencer()`` juste avant l'envoi, puis ``ech.issue(erreur)``. Aucun texte de la requête n'est gardé (catégorie seulement)."""
    return ouvrir(cible, 'recherche_web', 'unsloth_recherche', hote_=requete_hote, categories=('requete_web',), mission=mission,
                  operation='recherche_web', site=requete_hote)


def navigation(desk, mission, url):
    """Page ouverte par le navigateur supervisé (les bornes du site ont été relues par la boucle juste avant)."""
    return ouvrir(desk, 'navigateur', 'navigateur', hote_=hote(url), categories=('adresse_page',), mission=mission, controle=False)


# ======================================================================================== lecture : ligne et détails
def _couts(state_dir, appels):
    """Montants LUS dans le registre du budget (aucun montant n'est tenu ici). {appel: (micro connu ou None, devise)}"""
    if not appels:
        return {}
    try:
        from .budget_ledger5689 import connect
        db = connect(state_dir)
    except Exception:   # noqa: BLE001 — registre indisponible : coûts non disponibles
        return {}
    try:
        lignes = db.execute('SELECT call_id,state,retained_micro,currency FROM budget_reservations5689 WHERE call_id IN (%s)' % ','.join('?' * len(appels)),
                            list(appels)).fetchall()
    except sqlite3.Error:
        return {}
    finally:
        db.close()
    out = {}
    for r in lignes:
        connu = r['retained_micro'] if r['state'] == 'settled' and r['retained_micro'] is not None and r['currency'] != 'CRD' else None
        out[r['call_id']] = (connu, r['currency'], r['state'] == 'settled' and r['currency'] == 'CRD')
    return out


def _etat_lu(r, maintenant):
    if r['etat'] == 'commence':
        try:
            debut = datetime.fromisoformat(r['commence_le'] or r['autorise_le'])
        except ValueError:
            return 'incertain'
        if maintenant - debut > timedelta(minutes=PERIME_MINUTES):
            return 'incertain'
    return r['etat']


def _montant(micro_, devise):
    v = Decimal(int(micro_)) / Decimal(1_000_000)
    texte = '%.2f' % v if v >= Decimal('0.01') or v == 0 else '%.4f' % v
    return '%s %s' % (texte.replace('.', ','), devise)


def _service_lisible(r):
    if r['local']:
        return NOMS['local']
    if r['service'] in NOMS:
        return NOMS[r['service']]
    try:
        from .sorties56113 import SERVICES as S
        nom = next((x[1] for x in S if x[0] == r['service']), '')
    except Exception:   # noqa: BLE001
        nom = ''
    return nom or r['hote'] or r['service']


def _pluriel(n, un, plusieurs):
    return (un if n == 1 else plusieurs) % n


def _assurer(db, cle):
    """Table créée une fois par base et par processus, instruction par instruction (jamais ``executescript`` sur une connexion partagée :
    il validerait une transaction en cours)."""
    if cle in _schemas:
        return
    with _verrou:
        for instruction in [x.strip() for x in SCHEMA.split(';') if x.strip()]:
            db.execute(instruction)
        _schemas.add(cle)


def lignes(cible, mission, travail=''):
    requete = 'SELECT * FROM echanges56118 WHERE mission=?' + (' OR travail=?' if travail else '') + ' ORDER BY autorise_le, rowid LIMIT 500'
    valeurs = (str(mission),) + ((str(travail),) if travail else ())
    if getattr(cible, 'db', None) is not None:      # page : connexion de la requête (aucune connexion de plus)
        try:
            _assurer(cible.db, str(Path(_state_dir(cible)) / 'desk.sqlite3'))
            return [dict(r) for r in cible.db.execute(requete, valeurs)]
        except sqlite3.Error:
            return []
    try:
        db = _connexion(_state_dir(cible))
    except sqlite3.Error:
        return []
    if db is None:
        return []
    try:
        return [dict(r) for r in db.execute(requete, valeurs)]
    except sqlite3.Error:
        return []
    finally:
        db.close()


def synthese(cible, mission, travail=''):
    """Ligne de la mission (segments à afficher séparés par « ; ») et détails. Rien n'est inventé : sans montant au registre, le coût est
    « non disponible » ; sans échange, la ligne le dit."""
    rows = lignes(cible, mission, travail)
    maintenant = datetime.now(timezone.utc)
    for r in rows:
        r['etat'] = _etat_lu(r, maintenant)
    couts = _couts(_state_dir(cible), sorted({r['appel'] for r in rows if not r['local'] and r['appel']}))
    if not rows:
        return {'segments': ['Aucun échange enregistré pour cette mission'], 'details': [], 'nombre': 0}
    effectues = [r for r in rows if r['etat'] in ('confirme', 'commence', 'incertain')]
    segs = []
    local = any(r['genre'] == 'modele' and r['local'] for r in effectues)
    externe = any(r['genre'] == 'modele' and not r['local'] for r in effectues)
    if local or externe:
        segs.append('Modèle local et modèle externe' if local and externe else ('Modèle local' if local else 'Modèle externe'))
    compte = lambda g: len([r for r in rows if r['genre'] == g and r['etat'] == 'confirme'])   # noqa: E731
    for genre, un, plusieurs in (('registre', '%d registre consulté', '%d registres consultés'),
                                 ('source_juridique', '%d source juridique consultée', '%d sources juridiques consultées'),
                                 ('recherche_web', '%d recherche web', '%d recherches web'),
                                 ('navigateur', '%d page ouverte par le navigateur', '%d pages ouvertes par le navigateur'),
                                 ('service', '%d autre service contacté', '%d autres services contactés')):
        n = compte(genre)
        if n:
            segs.append(_pluriel(n, un, plusieurs))
    incertains = len([r for r in rows if r['etat'] == 'incertain'])
    if incertains:
        segs.append(_pluriel(incertains, '%d échange incertain', '%d échanges incertains'))
    refuses = len([r for r in rows if r['etat'] == 'refuse'])
    if refuses:
        segs.append(_pluriel(refuses, '%d refusé avant envoi', '%d refusés avant envoi'))
    connu, devise, inconnus = 0, 'USD', 0
    for r in effectues:
        if r['local'] or r['genre'] == 'navigateur':
            continue                           # modèle local et pages consultées par le poste : aucun coût facturé par un tiers
        c = couts.get(r['appel'])
        if c and c[0] is not None:
            connu += int(c[0])
            devise = c[1]
        elif c and c[2]:
            continue                           # abonnement (forfait) : coût déjà payé, pas à l'appel
        else:
            inconnus += 1
    if connu:
        segs.append('coût connu ' + _montant(connu, devise))
    if inconnus:
        segs.append('autres coûts non disponibles' if connu else 'coûts non disponibles')
    elif not connu:
        segs.append('aucun coût externe')
    details = []
    for r in rows:
        c = couts.get(r['appel'])
        details.append({'heure': r['autorise_le'], 'genre': GENRES.get(r['genre'], 'Service') if r['genre'] != 'modele' else ('Modèle local' if r['local'] else 'Modèle externe'),
                        'service': _service_lisible(r), 'modele': r['modele'], 'categories': [CATEGORIES[c_] for c_ in json.loads(r['categories'] or '[]') if c_ in CATEGORIES],
                        'etat': r['etat'], 'etat_libelle': ETATS.get(r['etat'], r['etat']), 'motif': r['motif'],
                        'cout': _montant(c[0], c[1]) if c and c[0] is not None else '', 'appel': r['appel'][:12]})
    return {'segments': segs, 'details': details[-200:], 'nombre': len(rows)}

"""Missions persistantes : une intention, les producteurs existants, un résultat prouvé.

Pas de second moteur IA. Les missions référencent les jobs, conversations et
documents du cabinet. Elles n'autorisent jamais un envoi, une signature ou une
suppression. Une commande répétée avec le même identifiant ne crée pas de travail.
"""
import contextvars
import hashlib
import json
import re
import secrets
import os
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
from urllib.parse import urlencode

from .common import Stop, clean_path, fold, load_matters, matter_display, under

SCHEMA = '''CREATE TABLE IF NOT EXISTS missions_v567(
 id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_key TEXT NOT NULL,
 fingerprint TEXT NOT NULL, instruction TEXT NOT NULL, matter TEXT NOT NULL,
 kind TEXT NOT NULL, state TEXT NOT NULL, context TEXT NOT NULL, plan TEXT NOT NULL,
 exceptions TEXT NOT NULL, job_id INTEGER, ref TEXT NOT NULL DEFAULT '',
 created TEXT NOT NULL, updated TEXT NOT NULL, UNIQUE(owner,request_key));
 CREATE INDEX IF NOT EXISTS missions567_owner ON missions_v567(owner,updated);
 CREATE TABLE IF NOT EXISTS mission_events_v567(
 id INTEGER PRIMARY KEY, mission TEXT NOT NULL, at TEXT NOT NULL,
 kind TEXT NOT NULL, detail TEXT NOT NULL);
'''
ACTIVE = {'creating', 'queued', 'running', 'cancel_requested'}
LABELS = {'creating': 'Demande enregistrée', 'queued': 'En attente', 'running': 'Préparation en cours',
          'suggested':'Plan proposé, préparation non lancée',
          'cancel_requested': 'Arrêt demandé', 'paused': 'Suspendue', 'decision': 'Une précision est nécessaire',
          'prepared': 'Projet préparé', 'verified': 'Dépôt vérifié', 'answered': 'Réponse disponible',
          'abstained': 'Aucune production nécessaire', 'error': 'Traitement interrompu', 'cancelled': 'Annulée',
          'suspended': 'Suspendue', 'interrupted': 'Non terminée · à relancer'}   # 5.6.97 (B09, B10) ; 5.6.115 (E2) : état dit en phrase d'action
# 5.6.97 (B09) : ordre de lancement écrit dans la même transaction que la mission et son reçu, puis traité sous bail ; une clé par mission et
# par phase (lancement, précision, reprise-n). Un ordre resté sans suite (service coupé après la validation) est repris par le superviseur ou
# à la lecture de la mission ; un travail déjà créé pour la mission est rattaché, jamais recréé.
ORDRES = '''CREATE TABLE IF NOT EXISTS missions_ordres5697(
 id TEXT PRIMARY KEY, mission TEXT NOT NULL, phase TEXT NOT NULL, etat TEXT NOT NULL, bail REAL NOT NULL DEFAULT 0,
 tentatives INTEGER NOT NULL DEFAULT 0, job_id INTEGER, erreur TEXT NOT NULL DEFAULT '', cree REAL NOT NULL, maj TEXT NOT NULL, UNIQUE(mission, phase));
 CREATE INDEX IF NOT EXISTS missions_ordres5697_etat ON missions_ordres5697(etat, cree);
'''
BAIL_SECONDES = 90          # durée pendant laquelle un lancement en cours n'est pas repris par un autre
RELANCE_SECONDES = 15       # un ordre jamais pris depuis ce délai est repris (le lancement suit normalement la validation dans la même requête)
INTERRUPTION_SECONDES = 120  # mission ancienne restée « Demande enregistrée » sans ordre ni travail : « Interrompue · reprendre »
TENTATIVES_MAX = 3
_horloge = time.time
# 5.6.97 : états du panneau, du clic jusqu'au résultat (« Envoi en cours » et « Refusée » avant tout reçu sont posés par le navigateur)
PANNEAU = {'creating': ('recue', 'Reçue'), 'queued': ('attente', 'En attente de calcul'), 'running': ('en_cours', 'En cours'),
           'cancel_requested': ('en_cours', 'Arrêt demandé'), 'answered': ('reponse_prete', 'Réponse prête'), 'prepared': ('projet_a_relire', 'Projet à relire'),
           'verified': ('projet_a_relire', 'À relire — projet prêt'), 'decision': ('choix_requis', 'Choix requis'),
           'suspended': ('suspendue', 'Suspendue'), 'paused': ('suspendue', 'Suspendue'), 'error': ('interrompue', 'Non terminée'),
           'interrupted': ('interrompue', 'Non terminée'), 'cancelled': ('annulee', 'Annulée'), 'abstained': ('sans_production', 'Aucune production nécessaire'),
           'suggested': ('plan_propose', 'Plan proposé')}
REFUS = ('autorisation_mission_revoquee', 'autorisation_mission_absente', 'autorisation_mission_non_verifiable', 'depot_brouillon_role_insuffisant',
         'role_insuffisant', 'dossier_reserve', 'dossier_decline_conflit', 'conflit_a_examiner', 'mission_annulee')
DOSSIER_A_CHOISIR = ('dossier_requis', 'dossier_ambigu', 'changement_dossier')
SANS_DOSSIER = '__sans_dossier__'   # 5.6.115 (C1) : choix explicite « Sans dossier (tout le cabinet) » de la carte de choix
KINDS_SANS_DOSSIER = ('question', 'mail')   # une question, une analyse ou un courriel ; un document (Word) exige un dossier


def ensure_schema(desk):
    desk.db.executescript(SCHEMA)
    desk.db.execute('CREATE TABLE IF NOT EXISTS missions_hidden5636(id TEXT PRIMARY KEY, owner TEXT NOT NULL, at TEXT NOT NULL)')   # 5.6.36
    desk.db.executescript(ORDRES)   # 5.6.97 (B09)
    from .forcages56119 import ensure_schema as _forcages56119   # 5.6.119 (lot E2) : choix forcés de la mission (table compagne, migration additive)
    _forcages56119(desk)


def auth_root():
    return Path(os.environ.get('AXIORHUB_AUTH_STATE') or (os.environ.get('AXIORHUB_DATA_DIR', '/data') + '/auth'))


def owner_for(login):
    """5.6.37 : propriétaire d'une mission demandée hors de l'interface (application Nextcloud).

    Avec comptes propres (mode Docker), la mission appartient au compte relié ; avec l'authentification du serveur,
    elle appartient au cabinet, comme celles de l'interface (sinon check_authority la refuserait)."""
    login = str(login or '')
    if login and (auth_root() / 'users.sqlite3').is_file():
        return login
    return 'cabinet'


def check_authority(desk, args):
    """Revalide la mission immédiatement avant un effet, même après une longue inférence."""
    ident = str(args.get('mission_id') or '')
    if not ident:
        desk.mission_owner567 = 'cabinet'
        return
    from .sync56108_missions import garde_cle   # 5.6.108 (lot S5) : mission attribuée à un autre poste : aucun appel ni effet ici (relu avant chaque effet)
    garde_cle(desk, 'mission567:' + ident)
    if desk.settings('missions567:pause', False):
        raise Stop('preparation_suspendue')
    row = desk.db.execute('SELECT m.owner,m.kind,m.state,j.status AS job_status FROM missions_v567 m LEFT JOIN jobs j ON j.id=m.job_id WHERE m.id=?', (ident,)).fetchone()
    if not row:
        raise Stop('autorisation_mission_absente')
    desk.mission_owner567 = row['owner']
    _limit_ai(desk, row['owner'])
    if row['state'] in ('cancelled', 'cancel_requested'):   # 5.6.34 (B16) : vérifié avant chaque effet
        raise Stop('mission_annulee')
    if row['state'] == 'paused' or row['job_status'] in ('cancelled','cancel_requested'):
        raise Stop('preparation_suspendue')
    from .connector_readiness5689 import garde_mission
    garde_mission(desk, row['kind'])   # 5.6.89 : capacité révoquée ou refusée : seules les missions qui en dépendent s'arrêtent, relu avant chaque effet
    if row['owner'] == 'cabinet':
        return                         # installation avec authentification serveur
    root = auth_root()
    if not (root / 'users.sqlite3').is_file():
        raise Stop('autorisation_mission_non_verifiable')
    db = sqlite3.connect('file:' + str(root / 'users.sqlite3') + '?mode=ro', uri=True, timeout=10)
    try:
        member = db.execute('SELECT active,role FROM users WHERE email=?', (row['owner'],)).fetchone()
    finally:
        db.close()
    if not member or not member[0] or member[1] not in ('administrateur', 'avocat', 'assistant'):
        raise Stop('autorisation_mission_revoquee')
    if member[1] == 'assistant' and row['kind'] == 'mail':
        raise Stop('depot_brouillon_role_insuffisant')


def _limit_ai(desk, owner):
    """5.6.88 : une mission lit pour son propriétaire : ses droits bornent « Ce que l'IA peut voir » (registre illisible : tout fermé
    de ce que les droits peuvent fermer, jamais ouvert)."""
    from . import membres5650
    membres5650.set_author(owner)
    if owner == 'cabinet':
        membres5650.set_ai_denied(())
        return
    try:
        row = desk.db.execute('SELECT role FROM membres5650 WHERE owner=?', (owner,)).fetchone()
    except sqlite3.Error:   # annuaire pas encore créé
        row = None
    try:
        membres5650.set_ai_denied(membres5650.ai_limits(desk.c['state_dir'], owner, row['role'] if row else 'avocat'))
    except Stop:
        membres5650.set_ai_denied(('factures', 'temps'))


def _event(desk, ident, kind, detail):
    _inscrire(desk, ident, kind, detail)
    desk.db.commit()
    from .live430 import emit
    emit(desk, 'mission', 'Mission : ' + LABELS.get(kind, kind), matter=str(detail.get('matter') or ''))


def _inscrire(desk, ident, kind, detail):
    """5.6.97 (B09) : événement écrit dans la transaction de l'appelant, sans validation ni notification (le reçu de la mission)."""
    desk.db.execute('INSERT INTO mission_events_v567(mission,at,kind,detail) VALUES (?,?,?,?)',
                    (ident, desk.now(), kind, json.dumps(detail, ensure_ascii=False)))


def _annoncer(desk, kind, matter):
    """Notification après validation ; une panne ne défait rien (la mission, son reçu et son ordre existent déjà)."""
    try:
        from .live430 import emit
        emit(desk, 'mission', 'Mission : ' + LABELS.get(kind, kind), matter=str(matter or ''))
    except Exception:   # noqa: BLE001
        if desk.db.in_transaction:
            desk.db.rollback()


def _ordre(desk, mission, phase):
    """Ordre de lancement inséré dans la transaction de l'appelant. ``phase`` : lancement, precision ou reprise (numérotée ici)."""
    if phase != 'lancement':
        phase += '-%d' % (desk.db.execute('SELECT COUNT(*) FROM missions_ordres5697 WHERE mission=?', (mission,)).fetchone()[0] + 1)
    ident = uuid.uuid4().hex
    desk.db.execute("INSERT INTO missions_ordres5697(id,mission,phase,etat,cree,maj) VALUES (?,?,?,'a_lancer',?,?)", (ident, mission, phase, _horloge(), desk.now()))
    return ident


def _clore_ordre(desk, ident, etat, job_id=None, erreur=''):
    desk.db.execute('UPDATE missions_ordres5697 SET etat=?,job_id=?,erreur=?,bail=0,maj=? WHERE id=?', (etat, job_id, str(erreur)[:120], desk.now(), ident))
    desk.db.commit()


def _ref_du_travail(ident, kind, args):
    """Référence de la mission d'après le travail produit pour elle (preuve de rattachement)."""
    if kind == 'docrequest520':
        return 'docreq:' + str(args.get('request') or '')
    if kind == 'assistant_answer':
        return 'ask:' + str(args.get('thread') or '')
    if kind == 'maildraft5613':
        return 'newmail:' + ident
    if kind == 'mission_conseil5689':
        return 'conseil:' + ident
    if kind == 'assistance5689':
        return 'assistance:' + ident
    return 'mail:' + str(args.get('key') or '')


def _rattacher(desk, row):
    """Un travail déjà produit pour cette mission (coupure entre la mise en file et l'écriture de la mission) est rattaché : relu, jamais recréé."""
    orphan = desk.db.execute("SELECT id,kind,args FROM jobs WHERE json_valid(args) AND json_extract(args,'$.mission_id')=? ORDER BY id LIMIT 1", (row['id'],)).fetchone()
    if not orphan:
        return False
    ref = _ref_du_travail(row['id'], orphan['kind'], json.loads(orphan['args']))
    desk.db.execute("UPDATE missions_v567 SET job_id=?,ref=?,state='queued' WHERE id=?", (orphan['id'], ref, row['id']))
    desk.db.commit()
    row.update(job_id=orphan['id'], ref=ref, state='queued')
    return True


def _role(desk, owner):
    if owner == 'cabinet':
        return 'administrateur'
    try:
        row = desk.db.execute('SELECT role FROM membres5650 WHERE owner=?', (owner,)).fetchone()
    except sqlite3.Error:
        row = None
    return row['role'] if row else 'avocat'


def _au_nom_du_proprietaire(desk, owner, fonction, *args):
    """Reprise hors de la requête d'origine : dossiers masqués et limites de l'IA du propriétaire de la mission, dans un contexte copié (la
    requête ou le superviseur qui reprend garde le sien)."""
    def dedans():
        from . import membres5650
        membres5650.set_viewer(membres5650.hidden_for(desk.c.get('state_dir'), owner, _role(desk, owner)))
        membres5650.set_viewer_role(_role(desk, owner))
        _limit_ai(desk, owner)
        return fonction(*args)
    return contextvars.copy_context().run(dedans)


def _executer_ordre(desk, ident, reprise=False):
    """Traite un ordre sous bail : un seul lanceur à la fois ; mission relue avant l'effet ; travail existant rattaché ; un ordre devenu sans
    objet (mission annulée, suspendue, déjà lancée) est clos sans effet. ``reprise`` : hors de la requête d'origine (contexte du propriétaire)."""
    t = _horloge()
    pris = desk.db.execute("UPDATE missions_ordres5697 SET etat='en_cours',bail=?,tentatives=tentatives+1,maj=? WHERE id=? AND "
                           "(etat='a_lancer' OR (etat='en_cours' AND bail<?))", (t + BAIL_SECONDES, desk.now(), ident, t)).rowcount
    desk.db.commit()
    if not pris:
        return
    ordre = desk.db.execute('SELECT * FROM missions_ordres5697 WHERE id=?', (ident,)).fetchone()
    row = desk.db.execute('SELECT * FROM missions_v567 WHERE id=?', (ordre['mission'],)).fetchone()
    if not row or row['state'] != 'creating' or row['job_id']:
        _clore_ordre(desk, ident, 'sans_objet', row['job_id'] if row else None)
        return
    row = dict(row)
    if _rattacher(desk, row):
        _clore_ordre(desk, ident, 'fait', row['job_id'])
        return
    if ordre['tentatives'] > TENTATIVES_MAX:   # lancement qui échoue à chaque reprise : l'avocat décide, rien n'est relancé en boucle
        desk.db.execute("UPDATE missions_v567 SET state='interrupted',updated=? WHERE id=? AND state='creating' AND job_id IS NULL", (desk.now(), row['id']))
        _clore_ordre(desk, ident, 'echec', None, 'tentatives_epuisees')
        return
    if reprise:
        _au_nom_du_proprietaire(desk, row['owner'], _launch, desk, row)
    else:
        _launch(desk, row)
    apres = desk.db.execute('SELECT state,job_id,exceptions FROM missions_v567 WHERE id=?', (row['id'],)).fetchone()
    _clore_ordre(desk, ident, 'fait' if apres['job_id'] else 'echec', apres['job_id'], '' if apres['job_id'] else (json.loads(apres['exceptions'] or '[]') or [{}])[0].get('code', ''))


def _reserver(desk, mission, sql, valeurs, phase):
    """Passage à « Demande enregistrée » et ordre de lancement dans une seule transaction ; rien si un autre clic a déjà pris la mission."""
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if not desk.db.execute(sql, valeurs).rowcount:
            desk.db.commit()
            return ''
        ordre = _ordre(desk, mission, phase)
        desk.db.commit()
        return ordre
    except BaseException:
        desk.db.rollback()
        raise


def reprendre_ordres(desk, mission=None, limite=10, immediat=False):
    """5.6.97 (B09) : ordres restés sans suite (jamais pris depuis ``RELANCE_SECONDES``, ou bail échu) : repris, au plus ``limite`` à la fois.
    ``immediat`` : la même demande est rejouée par son auteur : un ordre jamais pris est traité sans attendre (la prise est atomique, un seul
    lanceur gagne). Rend le nombre d'ordres traités. Aucune exception ne remonte : l'ordre reste en place pour un prochain passage."""
    ensure_schema(desk)
    t = _horloge()
    sql = "SELECT id FROM missions_ordres5697 WHERE ((etat='a_lancer' AND cree<?) OR (etat='en_cours' AND bail<?))"
    valeurs = [t + 1 if immediat else t - RELANCE_SECONDES, t]
    if mission:
        sql, valeurs = sql + ' AND mission=?', valeurs + [mission]
    traites = 0
    for (ident,) in desk.db.execute(sql + ' ORDER BY cree LIMIT ?', valeurs + [limite]).fetchall():
        try:
            _executer_ordre(desk, ident, reprise=True)
            traites += 1
        except Exception:   # noqa: BLE001 — bail conservé : repris au passage suivant, au plus TENTATIVES_MAX fois
            if desk.db.in_transaction:
                desk.db.rollback()
    return traites


def superviser_ordres(c, desk=None):
    """Appelé par le superviseur du travailleur (toutes les 30 s) : aucune IA appelée, aucune transaction gardée ouverte. Sans ordre en
    souffrance, rien n'est ouvert ni écrit (lecture seule de la base)."""
    if desk is None:
        chemin = Path(c['state_dir']) / 'desk.sqlite3'
        if not chemin.is_file():
            return None
        base = sqlite3.connect(chemin.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            attente = base.execute("SELECT COUNT(*) FROM missions_ordres5697 WHERE etat IN ('a_lancer','en_cours')").fetchone()[0]
        except sqlite3.Error:
            attente = 0
        finally:
            base.close()
        if not attente:
            return None
        from .desk import Desk
        desk = Desk(c)
    reprendre_ordres(desk)
    return desk


def _interrompre_si_orpheline(desk, row):
    """Mission d'avant la 5.6.97 restée « Demande enregistrée » sans travail ni ordre : elle n'a jamais démarré. Elle passe à « Interrompue ·
    reprendre » (aucun effet rejoué, aucune donnée certifiée) ; l'avocat la relance d'un clic."""
    if row['state'] != 'creating' or row['job_id']:
        return
    if desk.db.execute('SELECT 1 FROM missions_ordres5697 WHERE mission=? LIMIT 1', (row['id'],)).fetchone():
        return
    try:
        cree = datetime.fromisoformat(str(row['created']).replace('Z', '+00:00'))
        cree = cree if cree.tzinfo else cree.replace(tzinfo=timezone.utc)
    except ValueError:
        cree = datetime.min.replace(tzinfo=timezone.utc)
    if (datetime.now(timezone.utc) - cree).total_seconds() < INTERRUPTION_SECONDES:
        return
    message = [{'code': 'mission_interrompue', 'message': 'La préparation n’a jamais démarré (service interrompu). Rien n’a été produit ni envoyé : reprenez-la.'}]
    if desk.db.execute("UPDATE missions_v567 SET state='interrupted',exceptions=?,updated=? WHERE id=? AND state='creating' AND job_id IS NULL",
                       (json.dumps(message, ensure_ascii=False), desk.now(), row['id'])).rowcount:
        _inscrire(desk, row['id'], 'interrupted', {'matter': row['matter'], 'motif': 'sans_travail_ni_ordre'})
    desk.db.commit()
    row.update(state='interrupted', exceptions=json.dumps(message, ensure_ascii=False))


def _row(desk, ident, owner, admin=False):
    if not re.fullmatch(r'[a-f0-9]{32}', str(ident)):
        raise Stop('mission_invalide')
    ensure_schema(desk)
    row = desk.db.execute('SELECT * FROM missions_v567 WHERE id=?', (ident,)).fetchone()
    if not row or (row['owner'] != owner and not admin):
        raise Stop('mission_absente')
    return dict(row)


def _suite_de(desk, thread_id, matter, mail_key, owner):
    """5.6.113 (lot 1) : discussion à poursuivre, contrôlée dès la création de la mission : même dossier et même contexte (portée), puis
    propriétaire ou participant (``historique56109.controler_continuation``). Refus neutre, rien n'est enregistré."""
    if not re.fullmatch(r'[a-f0-9]{32}', thread_id):
        raise Stop('conversation_invalide')
    from .fils134 import fils
    t = fils(desk).execute('SELECT scope, matter FROM assistant_threads WHERE id=?', (thread_id,)).fetchone()
    if t is None or str(t['matter'] or '') != (matter['id'] if matter else ''):
        raise Stop('conversation_autre_contexte')
    from .workspace import chat_scope
    if chat_scope(desk.c, {'matter': matter['id'] if matter else '', 'key': mail_key})[0] != t['scope']:
        raise Stop('conversation_autre_contexte')
    from . import historique56109
    historique56109.controler_continuation(desk, thread_id, owner)
    return thread_id


def _context(desk, data, matter, owner='cabinet'):
    raw = data.get('context') or {}
    if not isinstance(raw, dict):
        raise Stop('contexte_mission_invalide')
    parent_id = str(raw.get('mission_id') or '')
    active, recent, thread_id = '', [], ''
    if parent_id:
        previous = get(desk,parent_id,owner)
        # 5.6.134 (essai 14) : le dossier de la mission précédente a pu changer depuis son affichage (dossier choisi ou créé sur la carte). La demande n'en est
        # alors pas la suite : elle part seule, sans rien reprendre de l'autre dossier. Elle était refusée, avec un code interne à l'écran.
        if previous['matter'] != (matter['id'] if matter else ''):
            parent_id = ''
        else:
            active = previous['instruction'][:300]
            if previous['result'].get('text'):
                recent = [previous['result']['text'][:4000]]
            if previous['kind']=='question' and previous['ref'].startswith('ask:'):
                thread_id = previous['ref'][4:]
    if raw.get('thread_id') and 'parent_mission' not in raw:   # 5.6.113 (lot 1) : « Continuer ici » (volet) ; un contexte déjà enregistré n'est pas relu
        thread_id = _suite_de(desk, str(raw.get('thread_id')), matter, str(raw.get('mail_key') or ''), owner)
    sources = raw.get('selected_documents') or []
    if not isinstance(sources, list) or len(sources) > 20:
        raise Stop('sources_mission_invalides')
    paths = []
    for source in sources:
        path = clean_path(str(source))
        if not matter or not under(path, matter['path']):
            raise Stop('source_mission_autre_dossier')
        if path not in paths:
            paths.append(path)
    attachments = data.get('attachments') or []
    from .improvements36 import MAX_ATTACHMENTS
    if not isinstance(attachments, list) or len(attachments) > MAX_ATTACHMENTS:
        raise Stop('trop_de_pieces_jointes')
    key = str(raw.get('mail_key') or '')
    if key:
        from .workspace import chat_scope
        _, selected, _ = chat_scope(desk.c, {'matter': matter['id'] if matter else '', 'key': key})
        if selected and matter and selected['id'] != matter['id']:
            raise Stop('courriel_mission_autre_dossier')
    for ident in attachments:
        from .improvements36 import attachment_source
        attachment_source(desk, str(ident), matter['id'] if matter else '', key)
    page = str(raw.get('page') or '/')
    if not re.fullmatch(r'/[A-Za-z0-9/_-]{0,160}', page):
        page = '/'
    extra = {}
    if raw.get('ui') is not None:   # 5.6.89 : contexte du panneau, revalidé sur le serveur : il n'élargit rien, le dossier reste celui de la mission
        from .ui_ai5689 import pour_mission
        vu = pour_mission(desk, raw['ui'], matter['id'] if matter else '', owner)
        for path in vu['documents']:
            path = clean_path(path)
            if not matter or not under(path, matter['path']):
                raise Stop('source_mission_autre_dossier')
            if path not in paths and len(paths) < 20:
                paths.append(path)
        extra = {'fonction': vu['fonction_libelle'], 'objets': vu['objets']}
    if raw.get('images56106'):   # 5.6.106 (lot I) : images ou pages jointes, dans le dossier de la mission seulement
        from .vision56106 import valider_choix as _choix56106
        extra['images56106'] = _choix56106(raw['images56106'], matter)
    if raw.get('outils118') in ('accepte', 'refuse'):   # 5.6.118 (lot L) : « Refuser » de 3 s vu avant l'envoi dans le volet ; rien d'autre n'est admis
        extra['outils118'] = raw['outils118']
    if raw.get('ecran56120'):   # 5.6.120 (lot PR, PR3) : carte affichée (question, aide, réponses non secrètes), revalidée et bornée ; jamais un refus
        from .produire56120 import valider_ecran
        ecran = valider_ecran(raw['ecran56120'], matter['id'] if matter else '')
        if ecran:
            extra['ecran56120'] = ecran
    return {'page': page, 'selected_documents': paths, 'mail_key': key,
            'attachments': list(dict.fromkeys(str(a) for a in attachments)),
            'parent_mission':parent_id, 'active_mission':active, 'recent_results':recent, 'thread_id':thread_id,
            'due': str(data.get('due') or '')[:32], 'channel': 'voice' if data.get('channel') == 'voice' else 'text', **extra}


def carte_fil(text, reponse, data, state='answered', exceptions=(), sources=(), perimetre='general'):
    """5.6.96 (R01) : réponse immédiate dans le fil, sans mission enregistrée ni travail en file (acquiescement, météo, recherche publique à
    confirmer). Même forme qu'une mission pour les cartes du texte et de la voix ; identifiant vide : rien à relire ni à reprendre."""
    plan = {'objective': text, 'deliverable': 'Réponse dans le fil', 'intent': 'question', 'intent_reasons': ['Réponse immédiate, sans lecture de dossier ni mission.'],
            'intent_explicit': False, 'steps': ['Répondre dans le fil'], 'restrictions': ['Aucune lecture de dossier', 'Aucun envoi'], 'document_kind': '', 'new_mail': False,
            'autonomy': 'prepare', 'perimetre': perimetre}
    row = {'id': '', 'kind': 'question', 'state': state, 'label': LABELS.get(state, state), 'conversation': True, 'instruction': text, 'matter': '', 'matter_label': '',
           'exceptions': list(exceptions), 'plan': plan, 'result': {'text': reponse, 'sources': list(sources)} if state == 'answered' else {},
           'context': {'page': '/', 'channel': 'voice' if data.get('channel') == 'voice' else 'text', 'selected_documents': [], 'attachments': []},
           'job': None, 'title': text, 'subtitle': '', 'automatic': False, 'complex': False}
    from .pilote5613 import result_lines
    row['lignes'] = result_lines(row)
    row['panneau'] = etat_panneau(row)   # 5.6.97 : réponse immédiate (sans travail) : affichée selon son type
    return row


def create(desk, data, owner='cabinet', role=None):
    text = str(data.get('instruction') or '').strip()
    # 5.6.96 (R01) : le périmètre est classé AVANT le dossier (acquiescement, question publique, lecture du cabinet, mode Général, demande
    # sur un dossier). Le dossier n'est résolu que pour une demande sur un dossier ou sur demande explicite ; une intention de production
    # choisie explicitement garde la protection actuelle (dossier_ambigu, changement_dossier).
    from . import recherche_publique5696 as public
    requested = 'analysis' if data.get('analysis_only') is True else str(data.get('intent') or 'auto')
    from .pieces56117 import detecter as _pieces117, depuis_assistant as _carte_pieces117
    if requested in ('auto', 'document', 'mission') and not isinstance(data.get('conseil5689'), dict) and _pieces117(text):
        # 5.6.117 (lot H) : « prépare les pièces au soutien de ces conclusions » : carte des pièces (bordereau de l'acte, tableau à valider,
        # format), jamais une rédaction ; même carte depuis la page Missions (même route)
        return _carte_pieces117(desk, data, owner)
    from .conversion56118 import detecter as _conversion118, depuis_assistant as _carte_conversion118
    if requested in ('auto', 'document', 'mission') and not isinstance(data.get('conseil5689'), dict) and _conversion118(text):
        # 5.6.118 (lot P1) : « Convertis ce document en Markdown » : le format est lu dans la demande (liste fermée), le code choisit l'outil ;
        # nouveau fichier à côté du document coché, rouvert et contrôlé, inscrit « À relire » (pièce à valider) ; même carte depuis Missions
        return _carte_conversion118(desk, data, owner)
    if requested in ('auto', 'document', 'mission') and not isinstance(data.get('conseil5689'), dict):
        # 5.6.120 (lot MM) : modèle de mission reconnu par le CODE dans l'instruction (« Prépare la lettre de mission de ce prospect… »,
        # « Voici les nouvelles conclusions adverses : mets à jour notre projet… ») : carte de la mission guidée (Objectif, Ce qui manque,
        # Travaux prêts, Prochaine action) ; même objet depuis Missions, Aujourd'hui, Courriels, Produire et le dossier ; rien n'est envoyé
        from .modeles_mission56120 import depuis_assistant as _carte_mm120
        _carte_mm = _carte_mm120(desk, data, owner, role)
        if _carte_mm is not None:
            return _carte_mm
    if requested in ('auto', 'document', 'mission') and not isinstance(data.get('conseil5689'), dict):
        # 5.6.120 (lot P1) : « Analyse les documents de procédure ci-joints, note les dates dans mes agendas… et rédige les mails
        # d'information… » : intention reconnue par le code (pièces jointes ou documents cochés + agenda ou information) ; une carte
        # « Résultat à valider » (dates à cocher par agenda, brouillons à relire) ; rien n'est inscrit ni déposé sans geste
        from .procedure56120 import detecter as _procedure120, depuis_assistant as _carte_procedure120
        _ctx120 = data.get('context') if isinstance(data.get('context'), dict) else {}
        if _procedure120(text, len([a for a in (data.get('attachments') or []) if a]) + len([p for p in (_ctx120.get('selected_documents') or []) if p])):
            _carte120 = _carte_procedure120(desk, data, owner, role)
            if _carte120 is not None:
                return _carte120
    from .factures56118 import detecter as _facture118, depuis_assistant as _carte_facture118, libre as _facture118_libre
    if requested in ('auto', 'document', 'mission', 'facturation') and not isinstance(data.get('conseil5689'), dict) and _facture118(text) \
            and (requested != 'facturation' or _facture118_libre(text)):   # « Facturation » choisie sans montant ni client : parcours d'Honoraires (5.6.14)
        # 5.6.118 (lot D) : « Prépare un devis de… à 800 € HT pour… » : fiche structurée montrée avant toute écriture, puis brouillon dans
        # Invoice Ninja (ou saisie guidée Indy), PDF rouvert et projet de courriel ; même carte depuis la page Missions (même route)
        return _carte_facture118(desk, data, owner)
    cadre = public.cadrer(text, data) if requested in public.INTENTIONS_OUVERTES else public.cadre_dossier(text)
    if cadre['perimetre'] == 'acquiescement':
        return carte_fil(text, public.reponse_acquiescement(text), data, perimetre='acquiescement')
    data = public.restreindre(data, cadre)
    text = str(data.get('instruction') or '').strip()
    ensure_schema(desk)
    if not 3 <= len(text) <= 12000:
        raise Stop('question_requise_12000_caracteres_maximum')
    token = str(data.get('request_key') or '')
    if not re.fullmatch(r'[A-Za-z0-9-]{16,80}', token):
        raise Stop('identifiant_requete_invalide')
    if cadre['perimetre'] == 'public':   # 5.6.96 (R03, R04) : outil du bon tour ; rien ne part sans confirmation du texte exact
        immediat = public.avant_mission(desk, cadre, owner)
        if immediat:
            state, texte, exceptions, sources = immediat
            return carte_fil(text, texte, data, state, exceptions, sources, perimetre='public')
    matters = {str(m['id']): m for m in load_matters(desk.c)}
    chosen = str(data.get('matter') or '')
    if chosen and chosen not in matters:
        raise Stop('dossier_absent')
    from .docrequest520 import rattachement, guess_kind
    trouve = rattachement(desk, text) if cadre['resoudre_dossier'] else {'dossier': None, 'candidats': [], 'faible': False}
    named, candidates = trouve['dossier'], trouve['candidats']
    f = fold(text)
    # 5.6.13 : l'intention (Question / Analyse / Document / Brouillon de courriel) est explicite ou classée par pilote5613,
    # jamais déduite d'un seul mot comme « contrat » ou « audience » ; une question ne crée plus de document.
    # 5.6.115 (C1) : classée avant le choix du dossier (une question ou un courriel n'exige pas de dossier) ; même courriel que le contexte.
    raw_ctx = data.get('context') if isinstance(data.get('context'), dict) else {}
    from .pilote5613 import resolve_intent, DELIVERABLES
    intent = resolve_intent(text, 'question' if cadre['perimetre'] == 'public' and requested == 'auto' else requested, str(raw_ctx.get('mail_key') or ''))
    try:   # 5.6.113 (2nd essai réel) : « demande à Ordalie de rédiger une note Word… » part vers Ordalie (qui produit le document, dans la
        # même conversation), jamais vers la rédaction locale : la demande suit le chemin des questions, où le crochet d'Ordalie la prend
        from .ordalie56113 import detecter as _ord_detecter, reglages as _ord_reglages
        if intent['intent'] in ('document', 'analysis', 'mail') and _ord_detecter(text) and _ord_reglages(desk)['actif']:   # « réponds aux mails … avec Ordalie » : mission composée
            intent = dict(intent, intent='question')
    except Exception:   # noqa: BLE001 — sans Ordalie, l'intention reste celle classée
        pass
    from .equipe134 import demande as _equipe134   # 5.6.134 (lot EQ) : « confie à mon équipe … » suit le chemin des questions, où l'équipe la prend
    if _equipe134(text):
        intent = dict(intent, intent='question')
    exceptions, possibles = [], []
    sans_dossier_possible = intent['intent'] in ('question', 'analysis', 'mail') and not isinstance(data.get('conseil5689'), dict)
    if chosen and named and named['id'] != chosen:
        exceptions.append({'code': 'changement_dossier', 'message': 'La demande nomme un autre dossier. Choisissez explicitement le dossier de cette mission.',
                           'candidates': [{'id': m['id'], 'label': matter_display(m)} for m in (matters[chosen], named)]})
    elif not chosen and named:
        chosen = named['id']
    elif not chosen and candidates and trouve['faible'] and sans_dossier_possible:
        # 5.6.115 (C1) : rattachement faible (seulement des mots du nom d'un dossier) : la question ou le courriel part sans dossier ;
        # les dossiers possibles sont gardés pour « Dossier possible : … — Rattacher » sur la carte (aucune question bloquante)
        possibles = [{'id': m['id'], 'label': matter_display(m)} for m in candidates[:3]]
    elif not chosen and candidates:
        exceptions.append({'code': 'dossier_ambigu', 'message': 'Quel dossier concerne cette demande ?',
                           'candidates': [{'id': m['id'], 'label': matter_display(m)} for m in candidates]})
    ctx = _context(desk, data, matters.get(chosen), owner)
    if possibles:
        ctx['possibles'] = possibles
    from . import forcages56119   # 5.6.119 (lot E2) : choix forcés contrôlés AVANT toute écriture ; un choix non permis est refusé, jamais ignoré
    forcages = forcages56119.valider(desk, owner, role or _role(desk, owner), data.get('forcages'), chosen,
                                     contexte={'instruction': text, 'selected_documents': ctx['selected_documents']})
    if forcages and intent['intent'] in ('mission', 'facturation'):
        if forcages56119.seulement_reflexion(forcages):
            forcages = None   # 5.6.122 : « Réfléchir » seul : sans objet pour ces parcours, ignoré (jamais un refus)
        else:
            raise Stop('forcages_non_applicables')
    if intent['intent'] == 'mission':      # 5.6.14 : mission complexe (parcours par tâches)
        from . import taches5614
        from .parcours5614 import detect
        if not chosen:
            raise Stop('dossier_requis_pour_mission_complexe')
        m = taches5614.create(desk, {'instruction': text, 'matter': chosen, 'parcours': str(data.get('parcours') or detect(text) or 'assignation'), 'request_key': token,
                                     'answers': data.get('answers') or {}, 'autonomy': data.get('autonomy') or 'prepare'}, owner)
        return complex_shim(m)
    if intent['intent'] == 'facturation':  # 5.6.14 : parcours de facturation — aperçu et données manquantes, aucune écriture sans validation
        from .facturation5614 import missing_for
        if not chosen:
            raise Stop('dossier_requis_pour_facturation')
        info = missing_for(desk, chosen, 'quote')
        return {'id': 'facturation-' + chosen, 'kind': 'facturation', 'state': 'decision' if info['missing'] else 'prepared', 'label': 'Données manquantes' if info['missing'] else 'Prêt : créer le projet ou le devis depuis Honoraires',
                'instruction': text, 'matter': chosen, 'matter_label': matter_display(matters[chosen]), 'exceptions': [{'code': 'facturation', 'message': 'À renseigner : ' + ', '.join(info['missing'])}] if info['missing'] else [],
                'plan': {'deliverable': 'Facturation Invoice Ninja', 'steps': ['Vérifier société, client facturé et tarif', 'Créer ou rattacher le projet', 'Préparer le devis en brouillon (aperçu)', 'Relire dans Invoice Ninja'], 'restrictions': ['Aucun envoi', 'Aucune conversion', 'Aucun paiement']},
                'result': {'message': 'Parcours de facturation : ' + ('données manquantes à compléter.' if info['missing'] else 'tout est prêt.'), 'open_url': '/honoraires?' + urlencode({'matter': chosen}), 'missing': info['missing']}, 'context': ctx, 'job': None}
    kind = {'question': 'question', 'analysis': 'question', 'document': 'document', 'mail': 'mail'}[intent['intent']]
    conseil = data.get('conseil5689') if isinstance(data.get('conseil5689'), dict) else None   # 5.6.89 : consultation ou revue de contrat depuis le dossier (contrat de mission dans consultation5689)
    if conseil:
        kind = 'conseil'
    assistance = data.get('assistance5689') if isinstance(data.get('assistance5689'), dict) else None   # 5.6.89 : action du panneau IA (posé par ui_ai5689.creer, retiré des demandes du navigateur)
    if assistance:
        kind = 'assistance'
    if kind == 'document' and not chosen and not exceptions:
        exceptions.append({'code': 'dossier_requis', 'message': 'Choisissez le dossier où préparer ce document.',
                           'candidates': [{'id': m['id'], 'label': matter_display(m)} for m in list(matters.values())[:100]]})
    if desk.settings('missions567:pause', False):
        exceptions.append({'code': 'preparation_suspendue', 'message': 'La préparation de nouvelles missions est suspendue par l’administrateur.'})
    plan = {'objective': text, 'deliverable': DELIVERABLES[intent['intent']],
            'intent': intent['intent'], 'intent_reasons': intent['reasons'], 'intent_explicit': intent['explicit'], 'perimetre': cadre['perimetre'],   # 5.6.96 (R01)
            'steps': ['Identifier le dossier et les sources' if cadre['perimetre'] == 'dossier' else 'Identifier le périmètre et les sources',
                      'Consulter les sources publiques autorisées' if cadre['perimetre'] == 'public' else 'Consulter les sources autorisées et l’agenda',
                      'Préparer le résultat', 'Contrôler et relire le dépôt' if kind != 'question' else 'Présenter la réponse et ses sources'],
            'restrictions': ['Aucun envoi de courriel', 'Aucun dépôt auprès d’un tiers', 'Aucune signature ni facture définitive'],
            'document_kind': 'note' if 'plaidoirie' in f or 'audience' in f else guess_kind(text),
            'new_mail': kind == 'mail' and not ctx['mail_key']}
    from .assistant567 import profile
    autonomy = str(data.get('autonomy') or ('suggest' if profile(desk,owner)['initiative']=='proposer' else 'prepare'))
    if autonomy not in ('prepare','suggest'):
        raise Stop('autonomie_mission_invalide')
    plan['autonomy']=autonomy
    if conseil:
        plan.update(deliverable=conseil['livrable'], steps=conseil['etapes'], document_kind='')
    if assistance:
        plan.update(deliverable=assistance['livrable'], steps=assistance['etapes'], document_kind='')
    canonical = json.dumps({'instruction': text, 'matter': chosen, 'kind': kind, 'context': ctx,'autonomy':autonomy,
                            **({'forcages56119': forcages} if forcages else {})}, ensure_ascii=False, sort_keys=True)   # 5.6.119 (lot E2)
    fp = hashlib.sha256(canonical.encode()).hexdigest()
    ident, stamp = secrets.token_hex(16), desk.now()
    etat = 'decision' if exceptions else ('suggested' if autonomy=='suggest' else 'creating')
    ordre = ''
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        old = desk.db.execute('SELECT id,fingerprint FROM missions_v567 WHERE owner=? AND request_key=?', (owner, token)).fetchone()
        if old:
            if old['fingerprint'] != fp:
                raise Stop('requete_reutilisee_avec_autres_donnees')
            desk.db.commit()
            reprendre_ordres(desk, old['id'], immediat=True)   # 5.6.97 (B09) : même clé rejouée après une coupure : l'ordre resté sans suite est repris, une fois
            return get(desk, old['id'], owner)
        desk.db.execute('INSERT INTO missions_v567 VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)',
                        (ident, owner, token, fp, text, chosen, kind, etat,
                         json.dumps(ctx, ensure_ascii=False), json.dumps(plan, ensure_ascii=False), json.dumps(exceptions, ensure_ascii=False), '', stamp, stamp))
        # 5.6.97 (B09) : mission, reçu et ordre de lancement dans la même transaction ; le lancement suit la validation
        _inscrire(desk, ident, 'decision' if exceptions else 'creating', {'matter': chosen, 'kind': kind})
        forcages56119.enregistrer(desk, ident, owner, forcages)   # 5.6.119 (lot E2) : même transaction ; relus par chaque travail et chaque reprise
        if etat == 'creating':
            ordre = _ordre(desk, ident, 'lancement')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    _annoncer(desk, 'decision' if exceptions else 'creating', chosen)
    if ordre:
        _executer_ordre(desk, ordre)
    return get(desk, ident, owner)


def _suite_dans(desk, ctx, matter):
    """5.6.115 (C1) : demande relancée dans le dossier choisi (ou sans dossier) : la mission précédente et la discussion poursuivies d'une
    autre portée ne sont pas reprises (nouvelle discussion), au lieu d'un refus au lancement (« conversation d'un autre contexte »)."""
    ctx = dict(ctx)
    parent = str(ctx.get('parent_mission') or '')
    if parent:
        r = desk.db.execute('SELECT matter FROM missions_v567 WHERE id=?', (parent,)).fetchone()
        if not r or str(r['matter'] or '') != matter:
            ctx.update(parent_mission='', active_mission='', recent_results=[], thread_id='')
    if ctx.get('thread_id'):
        from .fils134 import fils
        t = fils(desk).execute('SELECT matter FROM assistant_threads WHERE id=?', (str(ctx['thread_id']),)).fetchone()
        if not t or str(t['matter'] or '') != matter:
            ctx['thread_id'] = ''
    return ctx


def lancer_en_fond(desk, ordre):
    """5.6.115 (C2) : lancement d'un ordre hors de la requête (fil du processus web, base ouverte à part) ; la réponse au clic n'attend
    pas. Un fil qui ne démarre pas ou s'arrête laisse l'ordre en place : le superviseur ou la lecture de la mission le reprennent."""
    c = desk.c

    def fil():
        try:
            from .desk import Desk
            d = Desk(c)
        except Exception:   # noqa: BLE001 — base indisponible : l'ordre reste « à lancer »
            return
        try:
            _executer_ordre(d, ordre, reprise=True)
        except Exception:   # noqa: BLE001 — bail gardé : repris au passage suivant du superviseur
            if d.db.in_transaction:
                d.db.rollback()
        finally:
            try:
                d.db.close()
            except Exception:   # noqa: BLE001
                pass
    try:
        _demarrer(fil)
    except RuntimeError:   # aucun fil disponible : lancement dans la requête, comme avant
        _executer_ordre(desk, ordre)


def _demarrer(cible):
    """Fil de fond (remplacé par une exécution directe dans les essais)."""
    import threading
    threading.Thread(target=cible, daemon=True, name='mission567-lancement').start()


def rattacher(desk, row, matter, owner='cabinet', admin=False, fond=False):
    """5.6.115 (C1) : « Dossier possible : … — Rattacher » : la même demande est relancée dans ce dossier, sans nouvelle saisie (nouvelle
    mission liée à la première ; celle-ci et sa réponse restent). Un second clic rend la même mission (clé dérivée de la mission et du dossier)."""
    if row['kind'] not in KINDS_SANS_DOSSIER or row['matter']:
        raise Stop('mission_deja_dans_un_dossier')
    cible = next((m for m in load_matters(desk.c) if m['id'] == matter), None)
    if not matter or cible is None:
        raise Stop('dossier_absent')
    if desk.settings('missions567:pause', False):
        raise Stop('preparation_suspendue')
    ancien = json.loads(row['context'])
    cle = 'rattacher-' + hashlib.sha256((row['id'] + '|' + matter).encode()).hexdigest()[:40]
    base = {k: v for k, v in ancien.items() if k not in ('possibles', 'rattachee115', 'a_revalider115', 'selected_documents', 'thread_id')}
    ctx = dict(base, selected_documents=[], thread_id='', parent_mission='', active_mission='', recent_results=[], rattache_de115=row['id'],
               a_revalider115=True)
    plan = json.loads(row['plan'])
    ident, stamp = secrets.token_hex(16), desk.now()
    fp = hashlib.sha256(json.dumps({'instruction': row['instruction'], 'matter': matter, 'kind': row['kind'], 'context': ctx}, ensure_ascii=False,
                                   sort_keys=True).encode()).hexdigest()
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        deja = desk.db.execute('SELECT id FROM missions_v567 WHERE owner=? AND request_key=?', (row['owner'], cle)).fetchone()
        if deja:   # second clic (ou clic simultané) : la mission déjà relancée, jamais une deuxième
            desk.db.commit()
            return get(desk, deja['id'], owner, admin)
        desk.db.execute('INSERT INTO missions_v567 VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,?,?,?)',
                        (ident, row['owner'], cle, fp, row['instruction'], matter, row['kind'], 'creating',
                         json.dumps(ctx, ensure_ascii=False), json.dumps(plan, ensure_ascii=False), '[]', '', stamp, stamp))
        _inscrire(desk, ident, 'creating', {'matter': matter, 'kind': row['kind'], 'rattache_de': row['id']})
        desk.db.execute('UPDATE missions_v567 SET context=?,updated=? WHERE id=?',
                        (json.dumps(dict(ancien, rattachee115={'mission': ident, 'matter': matter, 'label': matter_display(cible)}), ensure_ascii=False),
                         stamp, row['id']))
        ordre = _ordre(desk, ident, 'lancement')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    _annoncer(desk, 'creating', matter)
    if fond:
        lancer_en_fond(desk, ordre)
    else:
        _executer_ordre(desk, ordre)
    return get(desk, ident, owner, admin)


def _revalider(desk, row, ctx):
    """5.6.115 (C2) : contrôle du contexte fait au lancement (pièces, documents choisis, courriel) quand la réponse au clic n'a pas attendu."""
    if not ctx.get('a_revalider115'):
        return ctx
    matter = next((m for m in load_matters(desk.c) if m['id'] == row['matter']), None) if row['matter'] else None
    if row['matter'] and matter is None:
        raise Stop('dossier_absent')
    _context(desk, {'context': ctx, 'attachments': ctx.get('attachments', [])}, matter, row['owner'])
    ctx = {k: v for k, v in ctx.items() if k != 'a_revalider115'}
    desk.db.execute('UPDATE missions_v567 SET context=? WHERE id=?', (json.dumps(ctx, ensure_ascii=False), row['id']))
    desk.db.commit()
    return ctx


def _launch(desk, row):
    ctx, plan = json.loads(row['context']), json.loads(row['plan'])
    try:
        ctx = _revalider(desk, row, ctx)
        if row['kind'] == 'conseil':
            job = desk.enqueue('mission_conseil5689', {'mission_id': row['id'], 'matter': row['matter'], 'owner': row['owner']}, priority=0)
            ref = 'conseil:' + row['id']
        elif row['kind'] == 'assistance':
            job = desk.enqueue('assistance5689', {'mission_id': row['id'], 'matter': row['matter'], 'owner': row['owner']}, priority=0)
            ref = 'assistance:' + row['id']
        elif row['kind'] == 'mail' and not ctx.get('mail_key'):
            # 5.6.13 : courriel demandé sans courriel sélectionné → brouillon neuf dans Drafts (jamais un Word par défaut)
            job = desk.enqueue('maildraft5613', {'instruction': row['instruction'], 'matter': row['matter'], 'mission_id': row['id'],
                               'attachments': ctx.get('attachments', []), 'selected_documents': ctx.get('selected_documents', [])}, priority=0)
            ref = 'newmail:' + row['id']
        elif row['kind'] == 'mail':
            job = desk.enqueue('prepare_reply', {'key': ctx['mail_key'], 'matter': row['matter'],
                               'instruction': row['instruction'], 'mission_id': row['id'], 'pieces_jointes': 'oui'}, priority=0)   # 5.6.102 (lot P)
            ref = 'mail:' + ctx['mail_key']
        elif row['kind'] == 'document':
            from .docrequest520 import submit
            out = submit(desk, row['instruction'], row['matter'], plan['document_kind'],
                         attachments=ctx['attachments'], mission_id=row['id'], selected_documents=ctx['selected_documents'])
            job, ref = out['job_id'], 'docreq:' + out['request']
        else:
            from .integration import submit_question
            out = submit_question(desk, row['instruction'], row['matter'], ctx['mail_key'], attachment_ids=ctx['attachments'],
                                  thread_id=ctx.get('thread_id',''), page_context={k:ctx.get(k) for k in ('page','selected_documents','active_mission','recent_results','fonction','objets','images56106','outils118','ecran56120')}, mission_id=row['id'],   # 5.6.106 (lot I) : images jointes
                                  purpose='voice_conversation' if ctx.get('channel')=='voice' else 'assistant', auteur=row['owner'])
            job, ref = out['job_id'], 'ask:' + out['thread_id']
        desk.db.execute("UPDATE missions_v567 SET state='queued',job_id=?,ref=?,updated=? WHERE id=?", (job, ref, desk.now(), row['id']))
        desk.db.commit()
        _event(desk, row['id'], 'queued', {'matter': row['matter'], 'job_id': job})
    except (Stop, OSError) as error:
        if desk.db.in_transaction:
            desk.db.rollback()
        # 5.6.115 (E2) : le motif en une phrase (code traduit), pas « consultez le motif »
        from .file5657 import _reason
        motif = _reason(str(error)) if isinstance(error, Stop) else 'Le dossier ou ses fichiers n’ont pas pu être lus.'
        desk.db.execute("UPDATE missions_v567 SET state='error',exceptions=?,updated=? WHERE id=?",
                        (json.dumps([{'code': str(error), 'message': motif}], ensure_ascii=False), desk.now(), row['id']))
        desk.db.commit()


def _reponse_de(desk, thread_id, job_id):
    """Réponse liée à la question de cette mission : la réponse porte le travail de sa question (5.6.97) ; pour une réponse plus ancienne, la
    première réponse du fil après le message demandeur. Jamais la dernière réponse d'un fil où d'autres questions ont été posées depuis."""
    from .fils134 import fils
    answer = fils(desk).execute("SELECT content,sources FROM assistant_messages WHERE thread_id=? AND role='assistant' AND job_id=? ORDER BY id LIMIT 1",
                             (thread_id, job_id)).fetchone()
    if answer:
        return answer
    asked = fils(desk).execute("SELECT id FROM assistant_messages WHERE thread_id=? AND role='user' AND job_id=? ORDER BY id LIMIT 1", (thread_id, job_id)).fetchone()
    if not asked:
        return None
    return fils(desk).execute("SELECT content,sources FROM assistant_messages WHERE thread_id=? AND role='assistant' AND id>? AND (job_id IS NULL OR job_id=?) ORDER BY id LIMIT 1",
                           (thread_id, asked['id'], job_id)).fetchone()


def _suspension(desk, job):
    """5.6.97 (B10) : motif d'un travail suspendu et reprise attendue. Pause programmée : reprise automatique à la fin de la plage (heure locale
    du planning, « demain 7 h » quand la plage passe minuit) ; pause manuelle ou du dossier : reprise manuelle, quand la pause est levée."""
    motif = str(job['stop_reason'] or '')
    if motif == 'pause_horaire':
        from . import horaires_ia5689 as h
        now = h._utc(None)
        try:
            horaire = h.lire_horaire(h.photo(desk), now)
        except Stop:
            horaire = {'incident': 'illisible', 'pause': False, 'fin': None}
        if horaire.get('pause') and horaire.get('fin') and not horaire.get('incident'):
            zone = h._zone(horaire['politique']['timezone'])
            fin = horaire['fin'].astimezone(zone)
            quand = h._jour(fin, now.astimezone(zone)) + ' ' + h._heure(fin)
            return {'motif': 'pause_horaire', 'reprise': 'automatique', 'jusqua': horaire['fin'].isoformat(), 'libelle': 'Suspendue jusqu’à ' + quand,
                    'geste': 'Pause programmée de l’IA : la demande reprendra seule ' + quand + ', une seule fois. Rien à refaire.'}
        if horaire.get('pause'):
            return {'motif': 'pause_horaire', 'reprise': 'manuelle', 'jusqua': '', 'libelle': 'Suspendue : pause programmée sans fin prévue',
                    'geste': 'La demande reprendra quand la programmation de l’IA le permettra (Paramètres › Horaires de l’IA).'}
        return {'motif': 'pause_horaire', 'reprise': 'automatique', 'jusqua': '', 'libelle': 'Suspendue · reprise imminente',
                'geste': 'La plage de pause est terminée : la demande est remise en file sous peu, une seule fois.'}
    if motif == 'pause_dossier':
        return {'motif': 'pause_dossier', 'reprise': 'manuelle', 'jusqua': '', 'libelle': 'Suspendue : IA en pause sur ce dossier',
                'geste': 'La demande reprendra quand la pause de ce dossier sera levée. Rien à refaire.'}
    return {'motif': motif or 'pause', 'reprise': 'manuelle', 'jusqua': '', 'libelle': 'Suspendue : IA en pause',
            'geste': 'La demande reprendra quand l’IA sera relancée (« Reprendre l’IA »). Rien à refaire.'}


def _motif_phrase(row):
    """5.6.115 (E2) : motif d'arrêt en une phrase (déjà traduit par ``file5657._reason``), terminé par un point."""
    motif = str((row.get('job') or {}).get('error') or '').strip() or ' '.join(
        str(x.get('message') or '') for x in row.get('exceptions') or [] if isinstance(x, dict)).strip()
    if motif and motif[-1] not in '.!?…':
        motif += '.'
    return motif


def etat_panneau(row):
    """5.6.97 : état explicite d'une demande pour le panneau, avec le geste utile. Un HTTP 200 seul n'annonce jamais un document prêt : « Projet à
    relire » suit l'état réel de la mission, « Réponse prête » une réponse enregistrée."""
    state = str(row.get('state') or '')
    code, libelle = PANNEAU.get(state, ('recue', row.get('label') or 'Reçue'))
    exceptions = [x for x in row.get('exceptions') or [] if isinstance(x, dict)]
    codes = {str(x.get('code') or '') for x in exceptions}
    geste = ''
    if state == 'creating':
        geste = 'Demande reçue par le serveur : la préparation démarre.'
    elif state == 'queued':
        geste = 'Calcul en file d’attente : le résultat s’affichera ici.'
    elif state == 'running':
        geste = 'Préparation en cours. Vous pouvez fermer le panneau : le travail continue.'
    elif state == 'decision':
        if codes & set(DOSSIER_A_CHOISIR):
            libelle, geste = 'Choix requis : le dossier', 'Choisissez le dossier ci-dessous puis « Lancer dans ce dossier » : la même demande repart, sans nouvelle saisie.'
        elif 'recherche_publique_a_confirmer' in codes:
            libelle, geste = 'Choix requis : confirmer la recherche', 'Rien n’est parti : confirmez la recherche publique proposée, ou reformulez.'
        elif 'preparation_suspendue' in codes:
            code, libelle, geste = 'suspendue', 'Suspendue', 'La préparation des nouvelles demandes est suspendue par l’administrateur.'
        else:
            geste = ' '.join(str(x.get('message') or '') for x in exceptions).strip() or 'Une précision est nécessaire pour démarrer.'
    elif state == 'suspended':
        s = row.get('suspension') or {}
        libelle, geste = s.get('libelle') or libelle, s.get('geste') or ''
    elif state == 'paused':
        geste = 'Suspendue à votre demande : « Reprendre » relance le même travail.'
    elif state in ('error', 'interrupted'):
        erreur = str((row.get('job') or {}).get('code') or '')
        if codes & set(REFUS) or any(c in erreur for c in REFUS):
            code, libelle, geste = 'refusee', 'Refusée', 'Les droits ou le contrôle du dossier ne permettent pas cette demande. Rien n’a été produit.'
        elif state == 'interrupted':
            # 5.6.115 (E2) : « Non terminée — rien n'a été envoyé. [motif] [Relancer] »
            geste = 'Non terminée — rien n’a été envoyé. La préparation n’a pas abouti : « Reprendre » relance la même demande.'
        else:
            geste = 'Non terminée — rien n’a été envoyé. ' + (_motif_phrase(row) or 'La préparation s’est arrêtée.') + ' « Relancer » reprend la même demande.'
    elif state == 'answered' and row.get('ordalie') and not row['ordalie'].get('texte'):
        # 5.6.113 : envoyée à Ordalie, rien n'est encore revenu : jamais « Réponse prête » ; l'état en direct est dans la carte de mission
        o = row['ordalie']
        if o.get('fini'):
            code, libelle, geste = 'interrompue', 'Ordalie : ' + str(o.get('message') or ''), 'Voir la carte de la mission Ordalie pour reprendre.'
        else:
            code, libelle, geste = 'en_cours', 'Envoyée à Ordalie', 'Ordalie : ' + str(o.get('message') or '') + '. La réponse arrivera ici.'
    elif state == 'answered' and row.get('ordalie'):
        libelle, geste = 'Réponse d’Ordalie prête', 'Lisez la réponse d’Ordalie, ses sources et ses documents ci-dessous (à relire).'
    elif state == 'answered':
        geste = 'Lisez la réponse et ses sources ci-dessous.'
    elif state in ('prepared', 'verified'):
        if state == 'verified' and row.get('kind') == 'mail':
            libelle = 'À relire — brouillon prêt'   # 5.6.115 (E2)
        geste = ('Relisez le brouillon. Rien n’est envoyé sans vous.' if row.get('kind') == 'mail' else 'Ouvrez le projet pour le relire. Rien n’est envoyé sans vous.')
    elif state == 'suggested':
        geste = 'Plan proposé : « Démarrer la préparation » pour lancer.'
    return {'code': code, 'libelle': libelle, 'geste': geste}


# 5.6.122 (lot assistant, fenêtre) : la carte du volet montre un titre court (« Réponse à <nom> : <objet> ») et un aperçu du brouillon.
# Le nom seul de l'expéditeur (jamais son adresse) ; la consigne brute « rédiger une réponse au mail <date> | <nom> <adresse> | <objet> »
# sert de repli. ``title`` reste la demande entière (page Missions, « Voir la demande entière »).
_ADRESSE122 = re.compile(r'<?[^\s<>@|]+@[^\s<>@|]+>?')
_CONSIGNE122 = re.compile(r'^\s*(?:r[ée]dig\w*|pr[ée]par\w*|[ée]cri\w*)\s+(?:une\s+|la\s+)?r[ée]ponse\s+(?:au|à\s+ce|à\s+l[ae’\']?)\s*(?:mail|courriel|message)\b', re.I)
_PREFIXE_OBJET122 = re.compile(r'^\s*(?:(?:re|tr|fw|fwd|réf)\s*:\s*)+', re.I)
TITRE_COURT_MAX = 120
APERCU_MAX = 300


def nom_seul(valeur):
    """Nom affiché d'un en-tête « Nom <adresse> » ; jamais l'adresse (vide si l'en-tête n'a pas de nom)."""
    from email.utils import parseaddr
    texte = str(valeur or '').strip()
    if not texte:
        return ''
    nom = (parseaddr(texte)[0] or texte) if '<' in texte else texte
    nom = ' '.join(_ADRESSE122.sub(' ', nom).replace('"', ' ').split()).strip(' <>,;:-')
    return '' if '@' in nom else nom


def _consigne122(instruction):
    """Repli : « rédiger une réponse au mail <date> | <nom> <adresse> | <objet> » → (nom, objet) ; sinon ('', '')."""
    texte = ' '.join(str(instruction or '').split())
    parties = [x.strip() for x in texte.split('|')]
    if len(parties) < 3 or not _CONSIGNE122.match(parties[0]):
        return '', ''
    return nom_seul(parties[1]), ' | '.join(x for x in parties[2:] if x)


def titre_court(nom, objet):
    objet = _PREFIXE_OBJET122.sub('', ' '.join(str(objet or '').split())).strip()
    nom = nom_seul(nom)
    if nom and objet:
        titre = 'Réponse à %s : %s' % (nom, objet)
    elif objet:
        titre = 'Réponse au courriel : %s' % objet
    elif nom:
        titre = 'Réponse à %s' % nom
    else:
        return ''
    return titre if len(titre) <= TITRE_COURT_MAX else titre[:TITRE_COURT_MAX - 1].rstrip() + '…'


def apercu(texte, n=APERCU_MAX):
    """Extrait en texte simple (espaces réduits), ``n`` caractères au plus."""
    t = ' '.join(re.sub(r'<[^>]{0,200}>', ' ', str(texte or '')).split())
    return t if len(t) <= n else t[:n - 1].rstrip() + '…'


def _courriel122(desk, row):
    ctx = row.get('context') if isinstance(row.get('context'), dict) else {}
    cle = str(ctx.get('mail_key') or '')
    rapport = {}
    if re.fullmatch('[0-9a-f]{64}', cle):
        try:
            from .desk import report_for
            rapport = report_for(desk.c, cle)
        except Exception:   # noqa: BLE001 — rapport absent ou expiré : la consigne sert de repli
            rapport = {}
    nom = ''
    for v in (rapport.get('from'), rapport.get('sender'), ctx.get('from'), ctx.get('sender')):
        nom = nom_seul(v)
        if nom:
            break
    objet = str(rapport.get('subject') or ctx.get('subject') or (row.get('result') or {}).get('subject') or '')
    if not (nom and objet):
        n2, o2 = _consigne122(row.get('instruction', ''))
        nom, objet = nom or n2, objet or o2
    titre = titre_court(nom, objet)
    if titre:
        row['titre_court'] = titre
    res = row.get('result')
    if not isinstance(res, dict) or res.get('text') or row.get('state') not in ('prepared', 'verified'):
        return
    corps = str(rapport.get('draft_body') or '')
    if not corps and cle:
        try:   # projet préparé, pas encore déposé (en attente de décision)
            ligne = desk.db.execute('SELECT data FROM manual_drafts WHERE mail_key=?', (cle,)).fetchone()
            corps = str(((json.loads(ligne[0] or '{}') if ligne else {}).get('result') or {}).get('body') or '')
        except Exception:   # noqa: BLE001 — table absente : pas d'aperçu
            corps = ''
    if not corps:
        corps = str(res.get('body') or '')
    if corps.strip():
        res['apercu'] = apercu(corps)


def get(desk, ident, owner='cabinet', admin=False, prefix='', comparer=True):
    row = _row(desk, ident, owner, admin)
    if not row['job_id'] and row['state'] in ('creating','error'):
        _rattacher(desk, row)
    if not row['job_id'] and row['state'] == 'creating':   # 5.6.97 (B09) : ordre resté sans suite repris ; mission ancienne sans ordre : interrompue
        if reprendre_ordres(desk, ident):
            row = _row(desk, ident, owner, admin)
        _interrompre_si_orpheline(desk, row)
    for key in ('context', 'plan', 'exceptions'):
        row[key] = json.loads(row[key])
    row['result'] = {}
    if row['job_id']:
        job = desk.db.execute('SELECT id,status,progress,result,stop_reason,not_before,created,started,finished FROM jobs WHERE id=?', (row['job_id'],)).fetchone()
        if job:
            result = json.loads(job['result'] or '{}')
            # 5.6.97 (B10) : un travail suspendu (pause manuelle, du dossier, programmée) est projeté « Suspendue », avec motif et reprise
            state = {'pending': 'queued', 'running': 'running', 'error': 'error', 'cancelled': 'paused', 'cancel_requested': 'cancel_requested',
                     'suspended': 'suspended'}.get(job['status'], row['state'])
            if row['state'] == 'cancelled' or (row['state'] == 'cancel_requested' and job['status'] in ('cancelled', 'error', 'done')):
                state = 'cancelled' if job['status'] != 'done' or row['state'] == 'cancelled' else state   # 5.6.34 : annulation durable
            if job['status'] == 'done' and row['state'] not in ('cancelled','cancel_requested'):
                state = 'prepared'
                if row['kind'] == 'mail' and row['ref'].startswith('newmail:'):
                    state = 'verified' if result.get('brouillon_imap') == 'verifie' else 'prepared'
                    row['result'] = {'message': result.get('message', ''), 'proof': 'Brouillon relu dans ' + str(result.get('folder', '')) if result.get('brouillon_imap') == 'verifie' else '',
                                     'subject': result.get('subject', ''), 'to_complete': result.get('to_complete', []), 'manifest': result.get('manifest', {}),
                                     'location': 'Rangé dans vos brouillons · destinataire à renseigner', 'open_url': prefix + '/a-relire'}   # 5.6.115 (E2)
                elif row['kind'] == 'mail':
                    state = 'verified' if result.get('brouillon_imap') == 'verifie' else ('prepared' if result.get('projet_prepare') else 'abstained')
                    row['result'] = {'message': result.get('message', ''), 'proof': result.get('brouillon_imap', ''),
                                     'open_url': prefix + '/mail?' + urlencode({'key': row['context']['mail_key']})}
                elif row['kind'] == 'document' and row['ref'].startswith('docreq:'):
                    doc = desk.db.execute('SELECT status,path,result FROM docreq520 WHERE id=?', (row['ref'][7:],)).fetchone()
                    if doc and doc['status'] == 'cree':
                        proof = json.loads(doc['result'] or '{}')
                        state = 'verified' if proof.get('readback_sha256') == proof.get('sha256') and proof.get('sha256') else 'prepared'
                        from .pilote5613 import document_checks   # 5.6.13 : trois états distincts
                        checks = document_checks(desk, doc, proof)
                        root = next((m['path'] for m in load_matters(desk.c) if m['id'] == row['matter']), '')
                        rel = doc['path'][len(root):].lstrip('/') if root and doc['path'].startswith(root) else doc['path']
                        row['result'] = {'message': 'Projet Word disponible dans le dossier.', 'path': doc['path'], 'sources': proof.get('sources', []),
                                         'to_complete': proof.get('to_complete', []), 'proof': proof.get('readback_sha256', ''),
                                         'open_url': prefix + '/documents/edit?' + urlencode({'path': doc['path']}),
                                         'location': rel, 'checks': checks, 'control': (proof.get('control') or {}).get('summary', ''),
                                         'template': (proof.get('template') or {}).get('label', ''), 'manifest': proof.get('manifest', {}),
                                         'revision_diff': proof.get('revision_diff'), 'rule_proposal': proof.get('rule_proposal'), 'notes': proof.get('notes', [])}
                        if row['result']['rule_proposal']:
                            from .pilote5613 import rule_proposal
                            current = rule_proposal(desk, row['result']['rule_proposal']['id'])
                            row['result']['rule_proposal']['state'] = current['state'] if current else 'proposed'
                    elif doc and doc['status'] == 'dossier_a_choisir':
                        state = 'decision'
                        proof = json.loads(doc['result'] or '{}')
                        if not row['exceptions']:
                            row['exceptions'] = [{'code': 'dossier_ambigu', 'message': 'Quel dossier concerne cette demande ?', 'candidates': proof.get('candidates', [])}]
                elif row['kind'] == 'conseil':
                    from .consultation5689 import resultat_mission
                    state, row['result'] = resultat_mission(desk, ident, prefix)
                elif row['kind'] == 'assistance':
                    from .ui_ai5689 import resultat_mission as resultat_assistance
                    state, row['result'] = resultat_assistance(desk, ident, prefix)
                elif row['kind'] == 'question' and row['ref'].startswith('ask:'):
                    from .fils134 import MESSAGES as _FILS134
                    try:
                        answer = _reponse_de(desk, row['ref'][4:], job['id'])   # 5.6.97 (B09) : la réponse à SA question, pas la dernière du fil
                    except Stop as ex:   # 5.6.134 : PostgreSQL muet : la carte le dit, les autres missions restent lisibles
                        if str(ex) not in _FILS134:
                            raise
                        answer, row['result'] = None, {'text': _FILS134[str(ex)], 'sources': []}
                    if answer:
                        state = 'answered'
                        row['result'] = {'text': answer['content'], 'sources': json.loads(answer['sources'] or '[]')}
                        if result.get('reessayer') is True:   # 5.6.119 (lot V) : lecture des courriels partielle ou impossible (acces5683.liste_answer)
                            row['result']['reessayer'] = True
                        try:   # 5.6.113 : « demande à Ordalie… » : la carte suit la demande ; la réponse d'Ordalie, ses sources et ses documents y arrivent
                            from .ordalie56113 import pour_mission
                            row['ordalie'] = pour_mission(desk, row['ref'][4:], job['id'])
                        except Exception:   # noqa: BLE001 — la carte garde la réponse d'AxiorHub
                            row['ordalie'] = None
                        if row['ordalie'] and row['ordalie']['texte']:
                            row['result'] = {'text': row['ordalie']['texte'], 'sources': row['ordalie']['sources']}
            if row['state'] == 'cancel_requested' and job['status'] in ('done','error','cancelled'):
                state = 'cancelled'
            row['job'] = {'id': job['id'], 'status': job['status'], 'progress': job['progress'] or '',
                          'error': result.get('erreur', '') if job['status'] == 'error' else '',
                          'code': str(result.get('erreur', '')) if job['status'] == 'error' else ''}   # 5.6.97 : code brut (le motif affiché est traduit)
            row['job']['duree'] = _duree(desk, job, result)   # 5.6.135 : temps restant estimé
            from .routage5682 import for_job
            row['choix_ia'] = for_job(desk.c['state_dir'], job['id'])   # 5.6.82 : modèle réel, effort, raison courte, consommation
            from .choix_modele56109 import appels_mission as _appels56109
            row['appels_ia'] = _appels56109(desk.c['state_dir'], job['id'])   # 5.6.109 (lot T) : par appel : modèle, choix fixé ou non, taille transmise, contexte écarté
            from .data_policy5689 import synthese_mission
            row['synthese_donnees'] = synthese_mission(desk, job['id'])
            try:   # 5.6.124 (lot 8) : « Quelle IA a travaillé ? » visible, sans détail technique ; jamais bloquant pour la carte
                from .quelle_ia56124 import pour_mission as _quelle_ia124
                row['quelle_ia124'] = _quelle_ia124(desk, row)
            except Exception:   # noqa: BLE001
                row['quelle_ia124'] = None
            try:   # 5.6.134 : compétences et connecteurs réellement employés, dits à côté de la roue crantée ; jamais bloquant pour la carte
                from .volet134 import employes as _employes134
                row['employes134'] = _employes134(desk, row)
            except Exception:   # noqa: BLE001
                row['employes134'] = None   # 5.6.89 : Données utilisées, Services destinataires, Limites
            if state == 'suspended':   # 5.6.97 (B10) : projection seulement ; la mission reste « en attente » en base et reprend avec son travail
                row['suspension'] = _suspension(desk, job)
            elif state != row['state']:
                desk.db.execute('UPDATE missions_v567 SET state=?,updated=? WHERE id=?', (state, desk.now(), ident))
                desk.db.commit()
            row['state'] = state
            row['job'].update(cree=job['created'] or '', demarre=job['started'] or '', termine=job['finished'] or '')
    if comparer and isinstance(row.get('result'), dict) and row['result'].get('text'):   # 5.6.134 : titres, gras, listes et tableaux (texte échappé)
        from .rendu133 import html as _html133
        row['result']['html'] = _html133(row['result']['text'], row.get('matter') or '', prefix)
    row['label'] = LABELS.get(row['state'], row['state'])
    row['matter_label'] = next((matter_display(m) for m in load_matters(desk.c) if m['id'] == row['matter']), '')
    # 5.6.61 : présentation — l'instruction d'une mission automatique contient la consigne de sécurité donnée au modèle ; l'avocat voit
    # l'objet (« Document nouveau ou modifié : X ») et l'action de l'agent, le motif d'échec en clair, jamais une progression périmée.
    from .file5657 import mission_text, _reason
    action, subject = mission_text(row.get('instruction', ''))
    row['title'], row['subtitle'], row['automatic'] = (subject, action, True) if subject else (row.get('instruction', ''), '', False)
    if row.get('kind') == 'mail':   # 5.6.122 (lot assistant) : titre court et aperçu du brouillon pour la carte du volet ; ``title`` inchangé
        try:
            _courriel122(desk, row)
        except Exception:   # noqa: BLE001 — la carte garde le titre complet
            pass
    job = row.get('job')
    if isinstance(job, dict):
        if row['state'] not in ('creating', 'queued', 'running'):
            job['progress'] = ''
        if job.get('error'):
            job['error'] = _reason(job['error'])
    for x in row.get('exceptions') or []:
        if isinstance(x, dict) and x.get('message') and ' ' not in str(x['message']).strip():
            x['message'] = _reason(x['message'])
    from .pilote5613 import result_lines
    row['lignes'] = result_lines(row)   # 5.6.89 (B11) : résultat demandé, résultat préparé, dépôt vérifié
    from .ui_ai5689 import pour_carte
    row['resultat5689'] = pour_carte(desk, row)   # 5.6.89 : même contrat de résultat pour toute mission
    row['panneau'] = etat_panneau(row)   # 5.6.97 : état explicite et geste utile
    row['ligne115'] = ligne_liste(row)   # 5.6.115 (E3) : ligne de la liste Missions, même texte pour le serveur et le navigateur
    try:   # 5.6.118 (lot I) : accord de mission (I1) et échanges réellement effectués (I2) ; jamais bloquant pour la carte
        from .accord56118 import pour_carte
        row['accord56118'] = pour_carte(desk, row)
    except Exception:   # noqa: BLE001
        row['accord56118'] = None
    try:
        from .echanges56118 import synthese
        row['echanges56118'] = synthese(desk, row['id'], str(row.get('job_id') or ''))
    except Exception:   # noqa: BLE001
        row['echanges56118'] = None
    try:   # 5.6.118 (lot K2) : étapes du navigateur confiées à un poste (en attente d'un poste, confiée à…, reçu) ; jamais bloquant
        from .delegation56118 import pour_carte as delegation_carte
        row['delegation56118'] = delegation_carte(desk, row)
    except Exception:   # noqa: BLE001
        row['delegation56118'] = None
    try:   # 5.6.124 (lot 8) : relance possible (même consigne, mêmes pièces) et liens entre l'original et ses relances, pour comparer
        from .quelle_ia56124 import _relancable, liens as _liens124
        row['relance124'] = {'possible': _relancable(row) and row['state'] not in ACTIVE, **_liens124(desk, row['id'])}
        if comparer and row['relance124']['relance_de']:   # résultat d'origine montré à côté de la relance (un seul niveau)
            from .quelle_ia56124 import pour_comparer
            row['relance124']['origine'] = pour_comparer(get(desk, row['relance124']['relance_de'], owner, admin, prefix, comparer=False))
    except Exception:   # noqa: BLE001
        row['relance124'] = None
    row['verifie_a'] = desk.now()
    row.pop('fingerprint', None)
    return row


FILTRES115 = {'reponse_prete': 'a_relire', 'projet_a_relire': 'a_relire', 'recue': 'en_cours', 'attente': 'en_cours', 'en_cours': 'en_cours',
              'suspendue': 'en_cours', 'choix_requis': 'a_reprendre', 'interrompue': 'a_reprendre', 'refusee': 'a_reprendre',
              'plan_propose': 'a_reprendre'}


def _date_courte(stamp):
    try:
        d = datetime.fromisoformat(str(stamp).replace('Z', '+00:00'))
    except ValueError:
        return ''
    d = (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).astimezone()
    return d.strftime('%d/%m %H:%M') if d.year == datetime.now().year else d.strftime('%d/%m/%Y')


def ligne_liste(row):
    """5.6.115 (E3) : une ligne de la liste Missions : demande abrégée, dossier, état en clair, date ; catégorie des filtres (À relire, En
    cours, Non terminées). Calculée une fois ici : la page et son actualisation affichent exactement le même texte."""
    titre = re.sub(r'\s+', ' ', str(row.get('title') or row.get('instruction') or '')).strip()
    panneau = row.get('panneau') or {}
    code = str(panneau.get('code') or '')
    return {'demande': titre if len(titre) <= 110 else titre[:109].rstrip() + '…', 'dossier': row.get('matter_label') or 'Tout le cabinet',
            'etat': str(panneau.get('libelle') or row.get('label') or ''), 'code': code, 'date': _date_courte(row.get('created')),
            'quand': str(row.get('created') or ''), 'filtre': FILTRES115.get(code, 'close')}


def complex_shim(m):
    """Présentation d'une mission complexe dans le panneau Pilote (même carte que les missions simples)."""
    return {'id': m['id'], 'kind': 'mission5614', 'state': {'active': 'running', 'decision': 'decision', 'a_valider': 'prepared', 'validee': 'verified', 'terminee': 'prepared', 'annulee': 'paused',
                                                       'suspendue': 'paused', 'suspendue_budget': 'decision', 'bloquee': 'error', 'suggested': 'suggested'}.get(m['state'], 'running'),
            'label': m['label'], 'instruction': m['objective'], 'matter': m['matter'], 'matter_label': m['matter_label'], 'exceptions': [{'code': d['kind'], 'message': d['question']} for d in m['decisions']],
            'plan': {'deliverable': 'Mission complexe : ' + m['title'], 'steps': [t['code'] + ' ' + t['title'] + ' — ' + (t['outcome_label'] if t['run_state'] == 'terminee' else t['label']) for t in m['tasks']],
                     'restrictions': ['Aucun envoi', 'Aucune signification', 'Validation du contenu par l’avocat'], 'intent_reasons': [m['next_action']]},
            'result': {'message': m['next_action'], 'open_url': m['url'], 'location': m['deliverable'] or ''}, 'context': {}, 'job': {'id': 0, 'status': m['state'], 'progress': '%d/%d livrables acceptés' % (m['progress']['accepted'], m['progress']['required']), 'error': ''}, 'complex': True,
            # 5.6.118 (lot O) : carte commune « Résultat à valider » (questions regroupées, manifeste, validation de l'ensemble) dessinée dans
            # la même carte du panneau Missions par v56118-resultat.js, qui la relit par ``m56118/resultat/carte`` (aucun nouvel écran)
            'resultat118': {'mission': m['id'], 'validation': m['validation'], 'questions': len(m['decisions']),
                            'pret': m['validation'] in ('a_decider', 'validee', 'a_renouveler')}}


def listing(desk, owner='cabinet', admin=False, prefix=''):
    ensure_schema(desk)
    rows = desk.db.execute('SELECT id FROM missions_v567 WHERE id NOT IN (SELECT id FROM missions_hidden5636)' + ('' if admin else ' AND owner=?') +
                          ' ORDER BY created DESC LIMIT 40', () if admin else (owner,)).fetchall()
    out = [get(desk, r['id'], owner, admin, prefix) for r in rows]
    from .modeles_mission56120 import listing as _guidees   # 5.6.120 (lot MM) : missions guidées, même identifiant que leur carte (« #mission-mm120-… »)
    guidees = _guidees(desk, owner, admin)
    if guidees:
        out = sorted(out + guidees, key=lambda m: str(m.get('created') or ''), reverse=True)[:40]
    return out


def control(desk, data, owner='cabinet', admin=False, fond=False):
    """Action sur une mission. ``fond`` (5.6.115, C2) : requête de l'interface : le lancement qui suit un choix de dossier passe en
    arrière-plan et la réponse est immédiate (« Demande reçue »)."""
    row = _row(desk, str(data.get('id') or ''), owner, admin)
    current = get(desk, row['id'], owner, admin)
    row = _row(desk, row['id'], owner, admin)  # get peut avoir rattaché un job orphelin
    action = str(data.get('action') or '')
    if action == 'pause':
        if current['state'] not in ACTIVE:
            raise Stop('mission_non_active')
        if row['job_id']:
            desk.cancel_job(row['job_id'])
        else:
            desk.db.execute("UPDATE missions_v567 SET state='paused',updated=? WHERE id=?", (desk.now(), row['id']))
            desk.db.commit()
    elif action == 'resolve':
        if current['state'] != 'decision':
            raise Stop('mission_sans_question')
        matter = str(data.get('matter') or '')
        if matter == SANS_DOSSIER:
            # 5.6.115 (C1) : « Sans dossier (tout le cabinet) » : une question, une analyse ou un courriel ; un document est déposé dans un dossier
            if row['kind'] not in KINDS_SANS_DOSSIER:
                raise Stop('dossier_requis_pour_document')
            matter = ''
            cible = None
        else:
            # 5.6.115 (C1) : n'importe quel dossier du cabinet (« Autre dossier », dossier créé à l'instant), pas seulement les candidats
            cible = next((m for m in load_matters(desk.c) if m['id'] == matter), None)
            if not matter or cible is None:
                raise Stop('dossier_absent')
        ctx = _suite_dans(desk, json.loads(row['context']), matter)
        if not fond:
            _context(desk, {'context': ctx, 'attachments': ctx['attachments']}, cible, row['owner'])
        if desk.settings('missions567:pause', False):
            raise Stop('preparation_suspendue')
        # 5.6.115 (C2) : réponse immédiate : le contrôle du contexte (pièces, documents choisis, courriel) est refait par le lancement, en
        # arrière-plan ; un refus y passe la mission en « Non terminée » avec son motif, rien n'est produit
        nouveau = dict(ctx, a_revalider115=True) if fond else ctx
        nouveau.pop('possibles', None)
        # 5.6.97 (B09) : choix du dossier et ordre de lancement dans la même transaction ; la même demande repart, sans nouvelle saisie
        ordre = _reserver(desk, row['id'], "UPDATE missions_v567 SET matter=?,context=?,state='creating',exceptions='[]',updated=? WHERE id=? AND state='decision'",
                          (matter, json.dumps(nouveau, ensure_ascii=False), desk.now(), row['id']), 'precision')
        if not ordre:
            return get(desk, row['id'], owner, admin)
        if fond:
            lancer_en_fond(desk, ordre)
        else:
            _executer_ordre(desk, ordre)
    elif action == 'rattacher':
        return rattacher(desk, row, str(data.get('matter') or ''), owner, admin, fond)
    elif action == 'validate':
        # 5.6.13 : validation de l'avocat, distincte du dépôt vérifié et du contrôle juridique.
        if row['kind'] != 'document' or current['state'] not in ('verified', 'prepared') or not current['result'].get('path'):
            raise Stop('mission_sans_projet_a_valider')
        from .cockpit530 import review
        from .common import digest
        review(desk, {'item': 'doc:' + digest(current['result']['path'])[:24], 'decision': 'valide'})
    elif action == 'resume':
        if current['state'] not in ('error', 'paused','suggested','interrupted'):   # 5.6.97 (B09) : « Interrompue · reprendre »
            raise Stop('mission_non_reprenante')
        if desk.settings('missions567:pause', False):
            raise Stop('preparation_suspendue')
        if row['job_id']:
            # Reprend le même job et son producteur, donc le même identifiant de
            # document. Les producteurs vérifient leurs dépôts avant de rejouer.
            desk.db.execute("UPDATE jobs SET status='pending',finished=NULL,result=NULL WHERE id=? AND status IN ('error','cancelled')", (row['job_id'],))
            desk.db.execute("UPDATE missions_v567 SET state='queued',exceptions='[]',updated=? WHERE id=?", (desk.now(), row['id']))
            desk.db.commit()
            from .fils134 import fils
            f134 = fils(desk)   # 5.6.134 : dans la discussion aussi, la demande relancée n'est plus en échec
            f134.execute("UPDATE assistant_messages SET status='queued',updated=? WHERE job_id=? AND role='user' AND status IN ('error','cancelled')", (desk.now(), row['job_id']))
            f134.commit()
        else:
            ordre=_reserver(desk,row['id'],"UPDATE missions_v567 SET state='creating',exceptions='[]',updated=? WHERE id=? AND state IN ('error','paused','suggested','interrupted')",
                            (desk.now(),row['id']),'reprise')
            if not ordre:
                return get(desk,row['id'],owner,admin)
            if fond:   # 5.6.115 (C2) : « Relancer » répond tout de suite ; le lancement suit en arrière-plan
                lancer_en_fond(desk, ordre)
            else:
                _executer_ordre(desk,ordre)
    elif action == 'cancel':   # 5.6.36 : annulation définitive (un projet déjà déposé reste dans le dossier)
        if current['state'] in ('cancelled',):
            raise Stop('mission_deja_annulee')
        if row['job_id']:
            try:
                desk.cancel_job(row['job_id'])
            except Stop:
                pass   # travail déjà terminé : seule la mission est close
        desk.db.execute("UPDATE missions_v567 SET state='cancelled',updated=? WHERE id=?", (desk.now(), row['id']))
        desk.db.commit()
    elif action == 'relancer':   # 5.6.124 (lot 8) : « Relancer avec une autre IA » : NOUVELLE mission, l'ancienne reste telle quelle
        from .quelle_ia56124 import relancer
        return relancer(desk, current, data, owner, _role(desk, owner), admin)
    elif action == 'hide':   # 5.6.36 : retirée de la liste (rien n'est effacé : historique et projets conservés)
        if current['state'] in ACTIVE or current['state'] == 'suspended':   # 5.6.97 (B10) : un travail suspendu reprendra
            raise Stop('mission_active_a_annuler_dabord')
        desk.db.execute('INSERT OR REPLACE INTO missions_hidden5636 VALUES(?,?,?)', (row['id'], owner, desk.now()))
        desk.db.commit()
    else:
        raise Stop('action_mission_invalide')
    _event(desk, row['id'], action, {'matter': row['matter']})
    return get(desk, row['id'], owner, admin)


def _duree(desk, job, result):
    """5.6.135 : temps restant estimé du travail, ou de celui qu'une question a lancé en arrière-plan (« je prépare… ») ; None quand rien n'est en cours."""
    from .duree135 import du_fil, du_travail
    if job['status'] in ('pending', 'running'):
        return du_travail(desk, job['id'], job['status'])
    recent = str(job['finished'] or '') > (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    return du_fil(desk, result.get('thread_id')) if job['status'] == 'done' and recent and isinstance(result, dict) else None

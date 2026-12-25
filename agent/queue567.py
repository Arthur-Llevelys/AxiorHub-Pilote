"""Concurrence bornée des producteurs isolés et reprise des seuls travaux rejouables."""
from contextlib import contextmanager
from .portable import fcntl   # 5.6.25 : verrous portables Linux / Windows
import hashlib
import json
from pathlib import Path

from .common import Stop

READ568={'document568_scan','document568_compile','sent568_scan','received568_scan','proactive568_cycle','news568_collect'}
SCOPED = {'docrequest520', 'prepare_reply', 'assistant_answer'} | READ568
REPLAY_SAFE = SCOPED | {'live_calendar430', 'live_documents430','followup568_prepare','talk568_prepare','document568_run'}
# 5.6.35 : relevés de pièces rejouables (fragments acquis en cache, état de chaque pièce conservé) — repris après redémarrage.
REPLAY_SAFE |= {'digest_pieces5632'}
# 5.6.89 (B06) : rangement des notes rejouable : le journal rangement5689 reprend chaque note à son étape manquante, sans recréer de fichier.
REPLAY_SAFE |= {'ranger_notes5666'}
# 5.6.122 (HV10) : mesure d'une nouvelle pièce (recalculée, sans modèle) et relecture approfondie (objections dédupliquées) : reprises seules.
REPLAY_SAFE |= {'conduite134', 'conduite134_ia'}   # 5.6.134 (lot AZ) : la file de la conduite reprend elle-même son travail interrompu
REPLAY_SAFE |= {'reprise56122', 'relecture_adverse56122', 'lecture_fiche132'}
# 5.6.122 (lot HN) : conduite vérifiée : étapes terminées conservées, seule l'étape interrompue est rejouée ; rien d'externe n'est déclenché.
REPLAY_SAFE |= {'conduite56122'}


@contextmanager
def producer_lock(config, kind, args):
    if kind == 'assistant_answer':
        # 5.6.80 : une question ne modifie ni dossier ni document : elle n'attend plus le verrou général (tenu pendant toute une génération par
        # les travaux de fond) ni le verrou du dossier ; seules deux réponses d'un même fil restent exclusives.
        locks = Path(config['state_dir']) / 'producer-locks567'
        locks.mkdir(mode=0o700, exist_ok=True)
        with (locks / (hashlib.sha256(('fil:' + str(args.get('thread') or args.get('message') or '')).encode()).hexdigest() + '.lock')).open('a') as resource:
            try:
                fcntl.flock(resource, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Stop('traitement_deja_en_cours') from None
            yield
        return
    if kind not in SCOPED:
        from .desk import run_lock
        with run_lock(config):
            yield
        return
    scope = str(args.get('matter') or args.get('matter_id') or args.get('key') or args.get('thread') or 'cabinet')
    if kind in READ568:scope='read568:'+kind+':'+str(args.get('owner') or 'cabinet')
    locks = Path(config['state_dir']) / 'producer-locks567'
    locks.mkdir(mode=0o700, exist_ok=True)
    path = locks / (hashlib.sha256(scope.encode()).hexdigest() + '.lock')
    with open(Path(config['state_dir']) / 'run.lock','a') as global_lock, path.open('a') as resource:
        try:
            fcntl.flock(global_lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(resource, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop('traitement_deja_en_cours') from None
        yield


def _older_than(desk, job_id, hours):
    from datetime import datetime, timedelta, timezone
    from .arret5643 import active_created
    row = desk.db.execute('SELECT created,pause_secondes FROM jobs WHERE id=?', (job_id,)).fetchone()
    try:
        created = datetime.fromisoformat(str(active_created(row)))   # 5.6.89 : la durée d'une pause programmée n'est pas de l'ancienneté
    except (TypeError, ValueError):
        return False
    created = created if created.tzinfo else created.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - created > timedelta(hours=hours)


def recover(desk, worker_id):
    rows=desk.db.execute("SELECT id,kind,status,args,attempts,stop_reason FROM jobs WHERE status IN ('running','cancel_requested') AND (worker=? OR (worker IS NULL AND ?='1'))",(str(worker_id),str(worker_id))).fetchall()
    counts={'resumed':0,'cancelled':0,'review':0}
    for row in rows:
        if row['status']=='cancel_requested' and row['stop_reason'] in ('pause','pause_dossier','pause_horaire'):
            # 5.6.81 : arrêté par une pause (mise à jour comprise) : repris à la levée de la pause, jamais perdu
            state,result='suspended',{'message':'Suspendu : IA en pause. Repris automatiquement à la reprise.'};counts['resumed']+=1
        elif row['status']=='cancel_requested':
            state,result='cancelled',{'message':'Arrêt confirmé au redémarrage ; les dépôts déjà effectués restent conservés.'};counts['cancelled']+=1
        elif row['kind']=='task5614':   # 5.6.24 (F02) : rapprochement des opérations avant toute reprise d'une tâche de mission
            try:
                from .taches5614 import recover_job
                state,result=recover_job(desk,json.loads(row['args'] or '{}'))
            except Exception as ex:
                state,result='error',{'erreur':'reprise_mission_impossible:'+str(ex)[:80]}
            counts['resumed' if state=='pending' else ('cancelled' if state=='cancelled' else 'review')]+=1
        elif row['kind']=='assistant_answer' and _older_than(desk,row['id'],6):
            # 5.6.60 : une question posée il y a plus de 6 h n'est plus relancée à chaque redémarrage
            state,result='error',{'erreur':'question_trop_ancienne','message':'Question trop ancienne pour être reprise automatiquement : reposez-la.'}
            counts['review']+=1
        elif row['kind'] in REPLAY_SAFE and int(row['attempts'] or 0)<3:
            state,result='pending',None;counts['resumed']+=1
        else:
            state,result='error',{'erreur':'service_redemarre_verifier_avant_relance'};counts['review']+=1
        # 5.6.43 (§ 16.2) : transition conditionnelle ; une annulation enregistrée entre-temps n'est jamais remise en file
        changed=desk.db.execute('UPDATE jobs SET status=?,finished=?,result=? WHERE id=? AND status=?',(state,None if state in ('pending','suspended') else desk.now(),json.dumps(result) if result else None,row['id'],row['status'])).rowcount
        if not changed and state=='pending':
            desk.db.execute("UPDATE jobs SET status='cancelled',finished=? WHERE id=? AND status='cancel_requested'",(desk.now(),row['id']))
    desk.db.commit()
    if rows:desk.audit('reprise567_apres_redemarrage',counts)
    try:   # 5.6.66 : travaux suspendus par une pause déjà levée (voir arret5643.release_stale)
        from .arret5643 import release_stale
        release_stale(desk)
    except Exception:   # noqa: BLE001 — jamais bloquant au démarrage
        if desk.db.in_transaction:desk.db.rollback()
    return counts

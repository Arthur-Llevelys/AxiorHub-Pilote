"""5.6.43 (cahier v9, § 16) : contrôleur unique de pause et d'annulation.

Sémantique :
- **Pause de l'IA** (réglage ``missions567:pause``) : aucun nouvel appel au modèle, les appels actifs sont interrompus, les producteurs
  automatiques ne mettent plus rien en file. Les travaux en attente sont **suspendus** (état reprenable ``suspended``), jamais annulés ;
  « Reprendre » les remet en file. Les actions déterministes explicitement demandées (sans IA) restent possibles.
- **Pause d'un dossier** : même contrôle pour les travaux automatiques de ce dossier (``matter`` ou ``matter_id``) ; ceux en attente sont
  suspendus et repris à la levée de la pause.
- **Annulation** : terminale. Un travail en file passe à ``cancelled`` ; un travail actif à ``cancel_requested`` puis ``cancelled`` quand le
  worker le confirme ; ses enfants non achevés sont annulés et aucun enfant nouveau ne peut être créé.

- **Pause programmée** (5.6.89, ``horaires_ia5689``) : motif interne ``pause_horaire``, code ``ia_en_pause_horaire``. Elle ne touche jamais au réglage de
  la pause manuelle : elle se recalcule à chaque contrôle. Un travail suspendu par elle ne repart que si plus aucune pause ne le concerne, et il garde
  la trace de la durée suspendue : l'attente programmée n'est ni de l'ancienneté ni une tentative.

Les décisions sont lues dans la base à chaque contrôle (aucun cache faisant autorité). Si la vérification est impossible, le travail est
suspendu avec le motif ``controle_pause_indisponible``.

Interruption d'une inférence : chaque appel au modèle fait dans un travail est exécuté dans un fil surveillé. Toutes les secondes (même si
le fournisseur ne renvoie rien), l'état du travail, la pause globale et la pause du dossier sont relus ; sur arrêt, la connexion de CET
appel est fermée (le fournisseur local reçoit la déconnexion) et le résultat éventuel est ignoré. La fermeture du transport ne prouve pas
que le calcul est arrêté chez le fournisseur : le journal le dit (« interruption demandée — calcul peut-être encore actif »).
"""
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket
import sqlite3
import threading
import time

from .common import Stop

ORIGINS = ('user', 'automatic', 'control', 'legacy')
PAUSE_GLOBAL = 'missions567:pause'
PAUSE_MATTERS = 'pause5629:matters'
AUTOMATIC_PRIORITY = 30
PAUSE_HORAIRE, CODE_HORAIRE, CODE_ILLISIBLE = 'pause_horaire', 'ia_en_pause_horaire', 'horaires_ia_illisibles'   # 5.6.89
CODES_HORAIRES = (CODE_HORAIRE, CODE_ILLISIBLE)
STOP_CODES = frozenset({'operation_annulee', 'ia_en_pause', 'automatismes_en_pause', 'agent_en_pause_sur_ce_dossier', 'dossier_en_pause',
                        'controle_pause_indisponible', CODE_HORAIRE, CODE_ILLISIBLE})
PAUSE_MOTIFS = ('pause', 'pause_dossier', PAUSE_HORAIRE)
# Travaux sans appel au modèle : ils restent exécutables pendant la pause de l'IA (contrôles, réglages, surveillance des agendas et
# fichiers, dépôts déjà validés, conservation des courriels et des pièces).
DETERMINISTIC = frozenset({'synchro_livrables5689', 'controle_livrable5689', 'export_livrable5689', 'sauvegarde5688', 'export5688', 'controle5688', 'maj_local5661', 'automation_setting', 'live_calendar430', 'live_documents430', 'deposit_draft', 'archive_correspondence5643',
                           'file_mail_attachments5643', 'verify_deliverable420'})
# 5.6.108 (lot T) : outils d'Assistance métier (coaching lexical, fiche d'appel, compte rendu, calculs, revue de facturation, comparaison
# qualifiée) : aucun appel au modèle ; ils restent utilisables pendant la pause de l'IA.
DETERMINISTIC = DETERMINISTIC | frozenset({'openwebui_comptes56113', 'openwebui_liens56113', 'openwebui_miroir56113', 'openwebui_synchro56114'})   # 5.6.113 (lot 2) : comptes reportés dans Open WebUI, sans modèle
DETERMINISTIC = DETERMINISTIC | frozenset({'coach_hearing35', 'prepare_call35', 'record_call35', 'calculate35', 'billing_review35',
                                           'classify_comparable35'})
DETERMINISTIC = DETERMINISTIC | frozenset({'notes56113_ranger', 'notes56113_extraire'})   # 5.6.113 (lot 8) : rangement d'une note, texte des pièces (aucun modèle)
DETERMINISTIC = DETERMINISTIC | frozenset({'parties56117'})   # 5.6.117 (lot A, A2) : « Vérifier les parties » (registres publics et Infogreffe, aucun modèle)
DETERMINISTIC = DETERMINISTIC | frozenset({'reprise56122'})   # 5.6.122 (lot HV, HV2) : reprise après une nouvelle pièce (lecture des documents, aucun modèle)
DETERMINISTIC = DETERMINISTIC | frozenset({'conduite134'})   # 5.6.134 (lot AZ) : conduite des dossiers, étapes sans IA (la rédaction est 'conduite134_ia')
DETERMINISTIC = DETERMINISTIC | frozenset({'pieces56117'})   # 5.6.117 (lot H) : pièces au soutien d'un acte (conversion, tampon, fusion ; aucun modèle)
# 5.6.89 : travaux que la pause programmée laisse passer ; le contrôle de santé lit l'état des services sans inférence.
SANS_MODELE = DETERMINISTIC | {'health'}
POLL_SECONDS = 1.0

_local = threading.local()


# ---------------------------------------------------------------- lecture fraîche des décisions
def _read_all(state_dir, now=None, matter='', automatic=False):
    """5.6.89 : (pause manuelle, dossiers en pause, code du planning), une seule lecture sans cache de la base de l'instance."""
    from . import horaires_ia5689 as horaires
    values = horaires.photo(state_dir or '')
    try:
        matters = json.loads(values.get(PAUSE_MATTERS) or '{}')
        manual = bool(json.loads(values.get(PAUSE_GLOBAL) or 'false'))
    except (ValueError, TypeError):
        raise Stop('controle_pause_indisponible') from None
    code = horaires.code_de(horaires.lire_horaire(values, horaires._utc(now)), matter, automatic) if horaires.CLE_POLITIQUE in values else ''
    return manual, (matters if isinstance(matters, dict) else {}), code


def _read(state_dir, now=None):
    """(pause globale, dossiers en pause) lus sans cache dans la base de l'instance. 5.6.89 : la pause globale inclut le planning."""
    manual, matters, code = _read_all(state_dir, now, automatic=True)
    return manual or bool(code), matters


PAUSE_REASONS = {'pause': 'ia_en_pause', 'pause_dossier': 'agent_en_pause_sur_ce_dossier', PAUSE_HORAIRE: CODE_HORAIRE}


def stop_code(status, stop_reason):
    """5.6.44 (audit F09) : code d'arrêt d'un travail selon son état ET son motif. Une demande d'arrêt posée par la pause donne le code
    de pause (le travail sera suspendu, donc repris) ; seule une annulation (motif utilisateur, parent ou ancien) est terminale."""
    if status == 'cancelled':
        return 'operation_annulee'
    if status == 'cancel_requested':
        return PAUSE_REASONS.get(str(stop_reason or ''), 'operation_annulee')
    return ''


def _job_state(state_dir, job_id):
    path = Path(state_dir or '') / 'desk.sqlite3'
    if not job_id or not path.is_file():
        return '', None
    try:
        db = sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            row = db.execute('SELECT status,stop_reason FROM jobs WHERE id=?', (int(job_id),)).fetchone()
        finally:
            db.close()
    except (sqlite3.Error, ValueError, TypeError):
        raise Stop('controle_pause_indisponible') from None
    return (row[0], row[1]) if row else ('absent', None)


def _job_status(state_dir, job_id):
    return _job_state(state_dir, job_id)[0]


def job_stop_code(state_dir, job_id):
    return stop_code(*_job_state(state_dir, job_id))


def manual_paused(desk):
    """5.6.89 : la seule pause décidée par l'avocat (réglage ``missions567:pause``), jamais écrite par le planning."""
    return bool(desk.settings(PAUSE_GLOBAL, False))


def global_paused(desk, now=None, matter=''):
    """L'IA est-elle arrêtée pour un travail automatique ? Pause manuelle ou, depuis 5.6.89, plage programmée (sauf dérogation qui couvre l'automatisme)."""
    if manual_paused(desk):
        return True
    from . import horaires_ia5689 as horaires
    return bool(horaires.code_horaire(desk, now, matter, automatic=True))


def _held_by_schedule(desk, row, args=None, now=None):
    """5.6.89 : le planning retient-il ce travail ? Évalué pour lui : un travail déterministe passe, une dérogation vaut dans son périmètre."""
    from . import horaires_ia5689 as horaires
    keys = row.keys()
    if 'kind' in keys and row['kind'] in SANS_MODELE:
        return False
    if args is None:
        args = horaires._args(row) if 'args' in keys else {}
    return bool(horaires.code_horaire(desk, now, str(row['matter_ref'] or ''), is_automatic_row(row, args)))


def pause_in_effect(desk, row, now=None):
    """5.6.66 : la pause qui a suspendu ce travail est-elle toujours en vigueur ? (pause de l'IA, ou pause de SON dossier)
    5.6.89 : un travail suspendu par le planning reste retenu tant qu'un AUTRE motif le concerne : à 7 h, la pause manuelle ou celle du dossier
    prend le relais et rien ne le relâche.
    5.6.124 (audit B123-11) : quel que soit le motif qui l'a suspendu, le travail reste retenu tant qu'UNE pause le concerne encore (pause de
    l'IA, pause de son dossier, plage programmée) : lever la pause de l'IA ne relâche pas un travail dont le dossier est en pause, ni pendant
    la plage programmée ; seule la fin de toutes les pauses le remet en file. Un travail sans modèle (``SANS_MODELE``) reste libre de la seule
    plage programmée, comme avant."""
    reason = row['stop_reason'] if 'stop_reason' in row.keys() else None
    if reason not in ('pause', 'pause_dossier', PAUSE_HORAIRE):
        return False
    if manual_paused(desk):
        return True
    paused = desk.settings(PAUSE_MATTERS, {}) or {}
    if isinstance(paused, dict) and str(row['matter_ref'] or '') in paused:
        return True
    return _held_by_schedule(desk, row, now=now)


def _clock():
    from .horaires_ia5689 import maintenant
    return maintenant()


def _parsed(value, default):
    try:
        found = datetime.fromisoformat(str(value))
        return found if found.tzinfo else found.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return default


def _paused_seconds(row, now):
    """Durée programmée déjà enregistrée, plus la suspension en cours : elle ne compte pas dans l'ancienneté active du travail."""
    total = int(row['pause_secondes'] or 0)
    if row['pause_debut']:
        total += max(0, int((now - _parsed(row['pause_debut'], now)).total_seconds()))
    return total


def active_created(row):
    """Création décalée de la durée suspendue par le planning : l'attente programmée ne compte ni comme ancienneté ni comme attente de file."""
    seconds = int(row['pause_secondes'] or 0)
    if not seconds:
        return row['created']
    found = _parsed(row['created'], None)
    return (found + timedelta(seconds=seconds)).isoformat() if found else row['created']


def _requeue(desk, row, now, delay=None):
    """Remise en file conditionnelle : une annulation enregistrée entre-temps reste terminale. La durée de la pause est enregistrée."""
    when = (now + timedelta(seconds=delay)).isoformat() if delay else None
    return desk.db.execute("UPDATE jobs SET status='pending',stop_reason=NULL,result=NULL,not_before=COALESCE(?,not_before),pause_debut=NULL,pause_secondes=? "
                           "WHERE id=? AND status='suspended'", (when, _paused_seconds(row, now), row['id'])).rowcount


def _hold_for_schedule(desk, row, now):
    """La pause d'origine est levée mais le planning s'applique : le travail reste suspendu, au titre du planning."""
    desk.db.execute("UPDATE jobs SET stop_reason=?,pause_debut=COALESCE(pause_debut,?) WHERE id=? AND status='suspended'", (PAUSE_HORAIRE, now.isoformat(), row['id']))


def _close_job(desk, row, message, extra=None):
    return desk.db.execute("UPDATE jobs SET status='cancelled',finished=?,result=? WHERE id=? AND status='suspended'",
                           (desk.now(), json.dumps({'message': message, **(extra or {})}, ensure_ascii=False), row['id'])).rowcount


def _delay_for(index):
    """Reprise bornée : quelques travaux automatiques tout de suite, les suivants espacés par ``not_before``, sans rafale."""
    from .horaires_ia5689 import REPRISE_ESPACEMENT, REPRISE_IMMEDIATE
    return (index - REPRISE_IMMEDIATE + 1) * REPRISE_ESPACEMENT if index >= REPRISE_IMMEDIATE else None


def _duplicate(desk, row):
    """Même travail déjà en file ou en cours : à la reprise, un seul passage."""
    return desk.db.execute("SELECT 1 FROM jobs WHERE kind=? AND args=? AND id<>? AND status IN ('pending','running','cancel_requested') LIMIT 1",
                           (row['kind'], row['args'], row['id'])).fetchone() is not None


STALE_USER_HOURS = 6


ECHEANCE_MESSAGE = 'Échéance dépassée pendant la pause programmée : ce travail ne repart pas seul. Revalidez-le, sources à jour, avant toute publication.'


def release_stale(desk, now=None):
    """5.6.66 : travaux restés « suspendus » alors que leur pause est levée (reprise passée par un autre chemin, version antérieure).
    Une demande de l'avocat de moins de 6 h est remise en file ; tout le reste est clos avec un motif lisible (les contrôles périodiques
    sont reprogrammés par leur planificateur). Renvoie (remis en file, clos)."""
    from . import horaires_ia5689 as horaires
    now = now or _clock()
    rows = desk.db.execute("SELECT id,kind,origin,priority,args,created,stop_reason,matter_ref,pause_debut,pause_secondes FROM jobs WHERE status='suspended' "
                           "ORDER BY priority,id").fetchall()
    limit = (now - timedelta(hours=STALE_USER_HOURS)).isoformat()
    revived = closed = automatics = 0
    for r in rows:
        if pause_in_effect(desk, r, now):
            continue
        args = horaires._args(r)
        if _held_by_schedule(desk, r, args, now):   # 5.6.89 : pause d'origine levée, planning en vigueur : ni close ni reprise
            _hold_for_schedule(desk, r, now)
            continue
        automatic_row = is_automatic_row(r, args)
        if r['stop_reason'] == PAUSE_HORAIRE:
            # 5.6.89 : la seule attente programmée ne rend pas une demande obsolète ; l'échéance absolue, elle, s'impose toujours.
            active_age = now - _parsed(r['created'], now) - timedelta(seconds=_paused_seconds(r, now))
            if horaires.motif_revalidation(args, now):
                closed += _close_job(desk, r, ECHEANCE_MESSAGE, {'revalidation_requise': True})
            elif not automatic_row and active_age > timedelta(hours=STALE_USER_HOURS):
                closed += _close_job(desk, r, 'Demande ancienne, au-delà de la suspension programmée ; à relancer si besoin.')
            else:
                revived += _requeue(desk, r, now, _delay_for(automatics) if automatic_row else None)
                automatics += 1 if automatic_row else 0
        elif not automatic_row and str(r['created'] or '') >= limit:
            revived += desk.db.execute("UPDATE jobs SET status='pending',stop_reason=NULL,result=NULL WHERE id=? AND status='suspended'",
                                       (r['id'],)).rowcount
        else:
            closed += desk.db.execute("UPDATE jobs SET status='cancelled',finished=?,result=? WHERE id=? AND status='suspended'",
                                      (desk.now(), json.dumps({'message': 'Suspendu par une pause levée depuis ; clos (les contrôles '
                                                               'automatiques sont reprogrammés, une demande ancienne est à relancer si besoin).'},
                                                              ensure_ascii=False), r['id'])).rowcount
    desk.db.commit()
    if revived or closed:
        desk.audit('arret5666_suspendus_sans_pause', {'remis_en_file': revived, 'clos': closed})
    return revived, closed


def matter_of(args):
    args = args or {}
    return str(args.get('matter') or args.get('matter_id') or '')


# ---------------------------------------------------------------- origine des travaux
def resolve_origin(desk, kind, args, priority, explicit=None):
    """Origine explicite > contexte du planificateur > travail parent > déduction historique (migration)."""
    if explicit:
        if explicit not in ORIGINS:
            raise Stop('origine_travail_invalide')
        return explicit
    context = getattr(desk, 'origin_context', None)
    if context in ORIGINS:
        return context
    parent = getattr(desk, 'active_job_id', None)
    if parent:
        try:
            row = desk.db.execute('SELECT origin FROM jobs WHERE id=?', (parent,)).fetchone()
        except sqlite3.Error:
            row = None
        if row and row[0] in ('user', 'automatic', 'control'):
            return row[0]
    if kind == 'automation_setting':   # 5.6.65 : un réglage enregistré depuis l'interface (priorité 80) reste une action de l'avocat
        return 'user'
    if str((args or {}).get('automatic') or '') == 'yes' or int(priority if priority is not None else 0) >= AUTOMATIC_PRIORITY:
        return 'automatic'
    return 'user'


class automatic:
    """``with automatic(desk):`` — les travaux mis en file par un planificateur portent l'origine « automatic »."""
    def __init__(self, desk, origin='automatic'):
        self.desk, self.origin = desk, origin

    def __enter__(self):
        self.previous = getattr(self.desk, 'origin_context', None)
        self.desk.origin_context = self.origin
        return self.desk

    def __exit__(self, *exc):
        self.desk.origin_context = self.previous
        return False


def is_automatic_row(row, args=None):
    """Origine enregistrée d'abord ; la priorité ne sert qu'aux travaux antérieurs à 5.6.43 (origine « legacy »)."""
    try:
        origin = row['origin']
    except (IndexError, KeyError, TypeError):
        origin = None
    if origin == 'automatic':
        return True
    if origin in ('user', 'control'):
        return False
    try:
        priority = row['priority']
    except (IndexError, KeyError, TypeError):
        priority = 0
    try:
        kind = row['kind']
    except (IndexError, KeyError, TypeError):
        kind = ''
    return kind == 'live_mail430' or str((args or {}).get('automatic') or '') == 'yes' or int(priority or 0) >= AUTOMATIC_PRIORITY


def check_parent(desk):
    """Un travail annulé ou dont l'arrêt est demandé ne crée plus d'enfant."""
    parent = getattr(desk, 'active_job_id', None)
    if not parent:
        return None
    row = desk.db.execute('SELECT status,stop_reason FROM jobs WHERE id=?', (parent,)).fetchone()
    code = stop_code(row[0], row[1]) if row else ''
    if code:
        raise Stop(code)
    return parent


# ---------------------------------------------------------------- pause globale et reprise
def pause_all(desk, on, owner='cabinet'):
    """Enregistre la pause AVANT de répondre, suspend la file automatique et demande l'arrêt des travaux automatiques actifs."""
    on = bool(on)
    desk.setting(PAUSE_GLOBAL, on)
    counts = {'suspendus': 0, 'arrets_demandes': 0, 'en_cours_a_interrompre': 0, 'repris': 0}
    if on:
        stamp = desk.now()
        if not desk.db.in_transaction:
            desk.db.execute('BEGIN IMMEDIATE')
        auto = "(origin='automatic' OR (origin='legacy' AND (priority>=? OR kind='live_mail430' OR json_extract(args,'$.automatic')='yes')))"
        counts['suspendus'] = desk.db.execute(
            "UPDATE jobs SET status='suspended',stop_reason='pause',result=? WHERE status='pending' AND " + auto,
            (json.dumps({'message': 'Suspendu : IA en pause. Repris automatiquement à la reprise.'}), AUTOMATIC_PRIORITY)).rowcount
        counts['arrets_demandes'] = desk.db.execute(
            "UPDATE jobs SET status='cancel_requested',stop_reason='pause',result=? WHERE status='running' AND " + auto,
            (json.dumps({'message': 'Arrêt demandé par la pause de l’IA ; confirmation du worker attendue.'}), AUTOMATIC_PRIORITY)).rowcount
        placeholders = ','.join('?' * len(DETERMINISTIC))
        counts['en_cours_a_interrompre'] = desk.db.execute(
            "SELECT COUNT(*) FROM jobs WHERE status='running' AND kind NOT IN (%s)" % placeholders, tuple(DETERMINISTIC)).fetchone()[0]
        desk.db.commit()
        desk.audit('arret5643_pause_globale', {'pause': True, 'owner': owner, **counts, 'at': stamp})
        message = ('IA en pause : aucun nouvel appel au modèle ni travail automatique. %d travail(aux) suspendu(s), %d arrêt(s) demandé(s)%s. '
                   'Les actions manuelles sans IA restent possibles.' % (
                       counts['suspendus'], counts['arrets_demandes'],
                       (', arrêt demandé pour %d appel(s) au modèle en cours' % counts['en_cours_a_interrompre'])
                       if counts['en_cours_a_interrompre'] else ''))
    else:
        counts['repris'] = resume(desk)
        desk.audit('arret5643_pause_globale', {'pause': False, 'owner': owner, **counts})
        message = 'IA reprise. %d travail(aux) suspendu(s) remis en file.' % counts['repris']
        if global_paused(desk):   # 5.6.89 : « Reprendre » lève la pause manuelle, jamais les horaires enregistrés
            message += ' La pause programmée reste en vigueur.'
    return {'paused': on, **counts, 'message': message}


def resume(desk, matter=None, now=None):
    """Remet en file les travaux suspendus par une pause levée (globale ou d'un dossier) ; jamais les travaux annulés.
    5.6.89 : chaque travail est réévalué. La pause manuelle prime ; un travail encore retenu par le planning reste suspendu à ce titre, sans que
    « Reprendre » n'y change rien ; l'échéance dépassée impose une revalidation ; les demandes de l'avocat d'abord, puis les automatismes, espacés."""
    if manual_paused(desk):
        return 0
    from . import horaires_ia5689 as horaires
    now = now or _clock()
    paused_matters = desk.settings(PAUSE_MATTERS, {}) or {}
    paused_matters = paused_matters if isinstance(paused_matters, dict) else {}
    rows = desk.db.execute("SELECT id,kind,origin,priority,args,created,matter_ref,stop_reason,pause_debut,pause_secondes FROM jobs WHERE status='suspended' "
                           "ORDER BY CASE origin WHEN 'automatic' THEN 1 ELSE 0 END,priority,id").fetchall()
    count = automatics = 0
    for r in rows:
        if (matter is not None and r['matter_ref'] != matter) or str(r['matter_ref'] or '') in paused_matters:
            continue
        args = horaires._args(r)
        if _held_by_schedule(desk, r, args, now):
            if r['stop_reason'] != PAUSE_HORAIRE:
                _hold_for_schedule(desk, r, now)
            continue
        if r['stop_reason'] == PAUSE_HORAIRE:
            if horaires.motif_revalidation(args, now):
                _close_job(desk, r, ECHEANCE_MESSAGE, {'revalidation_requise': True})
                continue
            if _duplicate(desk, r):
                _close_job(desk, r, 'Regroupé avec un travail identique à la reprise.')
                continue
        automatic_row = is_automatic_row(r, args)
        count += _requeue(desk, r, now, _delay_for(automatics) if automatic_row else None)
        automatics += 1 if automatic_row else 0
    # 5.6.44 (F09) : reprise avant acquittement de la pause — la demande d'arrêt posée par la pause est retirée ; un travail encore actif
    # continue, et un travail interrompu entre-temps est remis en file par le worker (pas de second clic).
    stopping = desk.db.execute("SELECT id,kind,origin,priority,args,matter_ref,stop_reason FROM jobs WHERE status='cancel_requested' AND stop_reason IN ('pause','pause_dossier','pause_horaire')").fetchall()
    for r in stopping:
        if (matter is None or r['matter_ref'] == matter) and str(r['matter_ref'] or '') not in paused_matters and not _held_by_schedule(desk, r, now=now):
            desk.db.execute("UPDATE jobs SET status='running',stop_reason=NULL WHERE id=? AND status='cancel_requested' AND stop_reason=?",
                            (r['id'], r['stop_reason']))
    desk.db.commit()
    release_stale(desk, now)   # 5.6.66 : et les travaux suspendus par une pause déjà levée
    return count


def suspend_matter(desk, mid):
    """Pause d'un dossier : ses travaux automatiques en attente sont suspendus, ceux en cours reçoivent une demande d'arrêt."""
    cond = ("matter_ref=? AND (origin='automatic' OR (origin='legacy' AND (priority>=? OR json_extract(args,'$.automatic')='yes')))")
    suspended = desk.db.execute("UPDATE jobs SET status='suspended',stop_reason='pause_dossier',result=? WHERE status='pending' AND " + cond,
                                (json.dumps({'message': 'Suspendu : IA en pause sur ce dossier.'}), mid, AUTOMATIC_PRIORITY)).rowcount
    stopping = desk.db.execute("UPDATE jobs SET status='cancel_requested',stop_reason='pause_dossier' WHERE status='running' AND " + cond,
                               (mid, AUTOMATIC_PRIORITY)).rowcount
    desk.db.commit()
    return suspended, stopping


def cancel_descendants(desk, job_id):
    """Annulation terminale des enfants non achevés (récursive, bornée)."""
    stamp, seen, todo, cancelled, stopping = desk.now(), set(), [int(job_id)], 0, 0
    while todo and len(seen) < 500:
        parent = todo.pop()
        if parent in seen:
            continue
        seen.add(parent)
        children = [r[0] for r in desk.db.execute('SELECT id FROM jobs WHERE parent_job_id=?', (parent,))]
        cancelled += desk.db.execute(
            "UPDATE jobs SET status='cancelled',finished=?,result=? WHERE parent_job_id=? AND status IN ('pending','suspended')",
            (stamp, json.dumps({'message': 'Annulé avec le travail parent.'}), parent)).rowcount
        stopping += desk.db.execute("UPDATE jobs SET status='cancel_requested',stop_reason='parent' WHERE parent_job_id=? AND "
                                    "(status='running' OR (status='cancel_requested' AND stop_reason IN ('pause','pause_dossier','pause_horaire')))", (parent,)).rowcount
        todo.extend(children)
    desk.db.commit()
    return cancelled, stopping


# ---------------------------------------------------------------- contexte du travail en cours (worker)
class job_context:
    """Déclaré par le worker autour de l'exécution d'un travail : les appels au modèle de ce fil sont rattachés au travail."""
    def __init__(self, state_dir, job_id, matter='', automatic=False):
        self.value = {'state_dir': str(state_dir or ''), 'job_id': job_id, 'matter': str(matter or ''), 'automatic': bool(automatic)}

    def __enter__(self):
        self.previous = getattr(_local, 'job', None)
        _local.job = self.value
        return self.value

    def __exit__(self, *exc):
        _local.job = self.previous
        return False


def current_job():
    return getattr(_local, 'job', None)


def reason_to_stop(state_dir=None, job=None, now=None):
    """Motif d'arrêt courant ('' si l'appel au modèle peut se faire) : annulation, pause globale, pause du dossier, plage horaire."""
    job = job if job is not None else current_job()
    state_dir = (job or {}).get('state_dir') or state_dir
    if not state_dir:
        return ''
    if job and job.get('job_id'):
        code = job_stop_code(state_dir, job['job_id'])
        if code:
            return code
    automatic_job = bool(job and job.get('automatic'))
    paused, matters, schedule = _read_all(state_dir, now, (job or {}).get('matter') or '', automatic_job)
    if paused:
        return 'ia_en_pause'
    if automatic_job and job.get('matter') and job['matter'] in matters:
        return 'agent_en_pause_sur_ce_dossier'
    return schedule   # 5.6.89 : le planning vient après la pause manuelle et celle du dossier ; la dérogation ne neutralise que lui


def before_model_call(cfg):
    from .rapide5680 import yield_to_questions
    yield_to_questions(current_job())   # 5.6.80 : un travail automatique laisse passer une question de l'avocat
    reason = reason_to_stop((cfg or {}).get('state_dir'))
    if reason:
        raise Stop(reason)


# ---------------------------------------------------------------- appel au modèle interruptible
def _close(sock):
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        sock.close()
    except OSError:
        pass


class _Slot:
    """Transport d'un seul appel au modèle. 5.6.44 (audit F01) : la socket est retenue dès la connexion, car urllib détache
    ``conn.sock`` une fois les en-têtes reçus alors que le corps est encore lu sur cette même socket."""
    def __init__(self):
        self.conn = None
        self.sock = None
        self.stopped = False
        self.lock = threading.Lock()

    def attach(self, conn):
        with self.lock:
            self.conn, self.sock = conn, getattr(conn, 'sock', None)
            stopped = self.stopped
        if stopped and self.sock is not None:   # arrêt demandé avant l'ouverture : la connexion est refermée aussitôt
            _close(self.sock)

    def abort(self):
        with self.lock:
            self.stopped = True
            sock = self.sock or (getattr(self.conn, 'sock', None) if self.conn is not None else None)
        if sock is None:
            return False
        _close(sock)
        return True

    def release(self):
        with self.lock:
            self.conn = self.sock = None


def register_connection(conn):
    """Appelé par le transport HTTP à l'ouverture d'une connexion : rend l'appel du modèle de ce fil interruptible."""
    slot = getattr(_local, 'slot', None)
    if slot is not None:
        slot.attach(conn)


def interruptible(call, cfg=None, poll=POLL_SECONDS):
    """Exécute ``call()`` (un appel HTTP au modèle) en surveillant l'arrêt. Hors d'un travail : appel direct après contrôle de pause.
    5.6.127 (lot RP) : chaque appel est noté par le répartiteur (demande de l'avocat, ou étape de fond mesurée pour estimer l'attente)."""
    before_model_call(cfg)
    from . import repartiteur56127 as _rp
    job = current_job()
    _debut = _rp.debut_appel(job, cfg)
    try:
        return _interruptible(call, cfg, poll, job)
    finally:
        _rp.fin_appel(job, cfg, _debut)


def _interruptible(call, cfg, poll, job):
    emission = (cfg or {}).get('_emettre5689')
    if emission:
        emission()      # 5.6.89 : la pause vient d'être réévaluée : la réservation passe « émise » juste avant le réseau
    if (cfg or {}).get('_echange56118'):
        from .echanges56118 import emission as _commence56118
        _commence56118(cfg)   # 5.6.118 (lot I, I2) : l'échange de la mission passe « commencé » au même instant
    if not job or not job.get('job_id'):
        return call()
    box, slot = {}, _Slot()

    def run():
        _local.slot = slot
        try:
            box['value'] = call()
        except BaseException as error:   # noqa: BLE001 — remonté au fil appelant
            box['error'] = error
        finally:
            _local.slot = None
            slot.release()

    worker = threading.Thread(target=run, name='axiorhub-inference-%s' % job['job_id'], daemon=True)
    worker.start()
    while True:
        worker.join(poll)
        if not worker.is_alive():
            break
        try:
            reason = reason_to_stop(job=job)
        except Stop as error:
            reason = str(error)
        if reason:
            closed = slot.abort()
            worker.join(5)
            _note(job, reason, closed, worker.is_alive())
            raise Stop(reason)
    if 'error' in box:
        raise box['error']
    reason = reason_to_stop(job=job)   # le résultat d'un appel terminé après l'arrêt n'engage aucune action
    if reason:
        if reason in PAUSE_REASONS.values() or reason in CODES_HORAIRES:   # 5.6.89 : réponse tardive gardée comme résultat partiel, jamais publiée
            from .horaires_ia5689 import garder_reponse_tardive
            garder_reponse_tardive(job, reason, box.get('value'))
        raise Stop(reason)
    return box.get('value')


def _note(job, reason, closed, still_alive):
    """Trace l'interruption (sans contenu) dans le journal d'activité du travail."""
    # 5.6.44 (F01) : distinguer demande d'arrêt, transport fermé et fin constatée de l'appel ; la fermeture du transport ne prouve
    # pas que le fournisseur a cessé son calcul.
    state = ('transport fermé' if closed else 'arrêt demandé avant l’ouverture du transport') + (
        ' ; appel encore en cours de fermeture' if still_alive else ' ; appel terminé côté AxiorHub') + (
        ' ; arrêt du calcul chez le fournisseur non confirmé' if closed else '')
    path = Path(job['state_dir']) / 'desk.sqlite3'
    try:
        db = sqlite3.connect(str(path), timeout=5)
        try:
            db.execute('INSERT INTO audit VALUES(NULL,?,?,?)', (time.strftime('%Y-%m-%dT%H:%M:%S+00:00', time.gmtime()), 'arret5643_inference',
                       json.dumps({'job': job['job_id'], 'motif': reason, 'etat': state})))
            db.commit()
        finally:
            db.close()
    except sqlite3.Error:
        pass


LABELS = {'suspended': 'Suspendu (pause)', 'cancel_requested': 'Arrêt demandé', 'cancelled': 'Annulé', 'pending': 'En attente',
          'running': 'En cours', 'done': 'Terminé', 'error': 'Erreur',
          'ignored': 'Ignoré (relances suspendues pour ce dossier)'}   # 5.6.94 (F02)

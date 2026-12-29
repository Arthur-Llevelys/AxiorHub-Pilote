#!/usr/bin/env python3
"""Upgrade a verified AxiorHub installation to the release named in VERSION."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
try:
    import fcntl
except ImportError:   # 5.6.25 : Windows (essais) — verrous portables
    from agent.portable import fcntl
import hashlib
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import sqlite3
import subprocess
import tempfile
import urllib.parse
import uuid

BASE = Path('/opt/axiorhub-mail-agent')
CONFIG = Path('/etc/axiorhub-mail-agent/config.json')
STATE = Path('/var/lib/axiorhub-mail-agent')
VERSION = '5.6.135'
SUPPORTED_PREVIOUS = ('3.5.0','3.5.1','3.6.0','3.6.1','3.6.2','3.6.3','3.6.4','3.6.5','3.7.0','3.8.0','3.8.1','3.9.0','3.9.1','3.9.2','3.9.3','4.0.0','4.1.0','4.1.1','4.2.0','4.3.0','4.3.1','4.4.0','4.5.0','4.6.0','4.7.0','4.8.0','4.9.0','5.0.0','5.0.1','5.1.0','5.2.0','5.2.1','5.3.0','5.4.0','5.5.0','5.6.0','5.6.1','5.6.2','5.6.3','5.6.4','5.6.5','5.6.6','5.6.7','5.6.8','5.6.9','5.6.10','5.6.11','5.6.12','5.6.13','5.6.14','5.6.15','5.6.16','5.6.17','5.6.18','5.6.19','5.6.20','5.6.21','5.6.22','5.6.23','5.6.24','5.6.25','5.6.26','5.6.27','5.6.28','5.6.29','5.6.30','5.6.31','5.6.32','5.6.33','5.6.34','5.6.35','5.6.36','5.6.37','5.6.38','5.6.39','5.6.40','5.6.41','5.6.42','5.6.43','5.6.44','5.6.45','5.6.46','5.6.47','5.6.48','5.6.49','5.6.50','5.6.51','5.6.52','5.6.53','5.6.54','5.6.55','5.6.56','5.6.57','5.6.58','5.6.59','5.6.60','5.6.61','5.6.62','5.6.63','5.6.64','5.6.65','5.6.66','5.6.67','5.6.68','5.6.69','5.6.70','5.6.71','5.6.72','5.6.73','5.6.74','5.6.75','5.6.76','5.6.77','5.6.78','5.6.79','5.6.80','5.6.81','5.6.82','5.6.83','5.6.84','5.6.85','5.6.86','5.6.87','5.6.88','5.6.89','5.6.90','5.6.91','5.6.92','5.6.93','5.6.94','5.6.95','5.6.96','5.6.97','5.6.98','5.6.99','5.6.100','5.6.101','5.6.102','5.6.103','5.6.104','5.6.105','5.6.106','5.6.107','5.6.108','5.6.109','5.6.110','5.6.111','5.6.112','5.6.113','5.6.114','5.6.115','5.6.116','5.6.117','5.6.118','5.6.119','5.6.120','5.6.121','5.6.122','5.6.123','5.6.124','5.6.125','5.6.126','5.6.127','5.6.128','5.6.129','5.6.130','5.6.131','5.6.132','5.6.133','5.6.134')


def digest(data):
    return hashlib.sha256(data).hexdigest()


def verify(root):
    manifest = root / 'MANIFEST.sha256'
    if not manifest.is_file() or manifest.is_symlink():
        raise RuntimeError('Manifeste absent ou ambigu.')
    listed=set()
    for line in manifest.read_text().splitlines():
        try: expected, name = line.split('  ', 1)
        except ValueError: raise RuntimeError('Ligne de manifeste invalide.') from None
        relative = Path(name)
        if relative.is_absolute() or '..' in relative.parts:
            raise RuntimeError('Chemin du manifeste refusé.')
        listed.add(relative.as_posix())
        path = root / relative
        if path.is_symlink() or root.resolve() not in path.resolve().parents:
            raise RuntimeError('Lien dans le paquet refusé.')
        if not path.is_file(): raise RuntimeError('Fichier du manifeste absent : '+name)
        if digest(path.read_bytes()) != expected:
            raise RuntimeError('Un fichier diffère du manifeste : '+name)
    actual={path.relative_to(root).as_posix() for path in root.rglob('*')
            if path.is_file() and path != manifest and '__pycache__' not in path.parts
            and path.suffix != '.pyc'}
    unexpected=sorted(actual-listed)
    if unexpected:
        raise RuntimeError('Fichier hors manifeste refusé : '+unexpected[0])


def atomic(path, data, uid, gid, mode):
    fd, temporary = tempfile.mkstemp(prefix=path.name+'.new-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as f:
            (os.fchown(f.fileno(), uid, gid) if hasattr(os, 'fchown') else None)
            (os.fchmod(f.fileno(), mode) if hasattr(os, 'fchmod') else None)
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def switch(base, release):
    temporary = base / ('current.new-'+uuid.uuid4().hex)
    try:
        temporary.symlink_to(release)
        os.replace(temporary, base/'current')
    finally:
        if temporary.is_symlink():
            temporary.unlink()


def updated_config(before):
    c=json.loads(before)
    rag=c.setdefault('rag',{})
    rag.setdefault('enabled',True);rag.setdefault('embedding_model','qwen3-embedding:0.6b')
    rag.setdefault('embedding_chunks_per_run',24);rag.setdefault('timeout_seconds',180)
    automation=c.setdefault('automation',{})
    automation.setdefault('health_enabled',True);automation.setdefault('health_interval_minutes',30)
    automation.setdefault('sync_enabled',True);automation.setdefault('sync_interval_minutes',30)
    automation.setdefault('index_all_enabled',False);automation.setdefault('index_interval_minutes',360)
    automation.setdefault('reconcile_inbox_enabled',True);automation.setdefault('reconcile_interval_minutes',15)
    automation.setdefault('classify_portfolio_enabled',True);automation.setdefault('portfolio_interval_minutes',360)
    automation.setdefault('nextcloud_tasks_enabled',False)
    automation.setdefault('nextcloud_tasks_interval_minutes',15)
    automation.setdefault('daily_digest_enabled',False);automation.setdefault('daily_digest_hour',8)
    integration=c.setdefault('integration',{})
    integration.setdefault('api_enabled',True)
    integration.setdefault('conversation_retention_days',90)
    integration.setdefault('global_search_limit',12)
    integration.setdefault('supervised_openwebui',True)
    integration.setdefault('approval_minutes',30)
    legal_memory=c.setdefault('legal_memory',{})
    legal_memory.setdefault('enabled',True)
    legal_memory.setdefault('calendar_past_days',730)
    legal_memory.setdefault('calendar_future_days',730)
    legal_memory.setdefault('assistant_records',10)
    legal_memory.setdefault('timeline_limit',300)
    strategic=c.setdefault('strategic',{})
    strategic.setdefault('enabled',True)
    strategic.setdefault('max_sources',30)
    strategic.setdefault('max_projects_per_matter',100)
    proactive=c.setdefault('proactive',{})
    proactive.setdefault('enabled',True)
    proactive.setdefault('monitor_interval_minutes',30)
    proactive.setdefault('monitor_batch_size',10)
    proactive.setdefault('monitor_live_nextcloud',True)
    proactive.setdefault('deadline_warning_days',14)
    proactive.setdefault('unanswered_warning_hours',24)
    proactive.setdefault('stale_strategy_on_new_source',True)
    proactive.setdefault('daily_dashboard_enabled',True)
    proactive.setdefault('daily_dashboard_hour',7)
    proactive.setdefault('timezone','Europe/Paris')
    preparation34=c.setdefault('preparation34',{})
    preparation34.setdefault('enabled',True)
    preparation34.setdefault('timezone','Europe/Paris')
    portfolio=c.setdefault('portfolio',{})
    portfolio.setdefault('enabled',True)
    portfolio.setdefault('active_days',180)
    portfolio.setdefault('archive_days',730)
    portfolio.setdefault('bootstrap_months',18)
    portfolio.setdefault('mail_batch_size',100)
    portfolio.setdefault('folder_batch_size',10)
    portfolio.setdefault('reconcile_batch_size',200)
    portfolio.setdefault('backlog_days',14)
    nc=c.setdefault('nextcloud',{})
    if not nc.get('matter_roots'):
        nc['matter_roots']=[(root.rstrip('/')+'/01 - Dossiers'
            if root.rstrip('/').rsplit('/',1)[-1].casefold()=='cabinet exemple' else root)
            for root in nc.get('roots',[])]
    workflow=c.setdefault('nextcloud_workflow',{})
    workflow.setdefault('enabled',False)
    workflow.setdefault('url',nc.get('url','https://cloud.example.com'))
    workflow.setdefault('username','compte-technique@example.com')
    workflow.setdefault('password_file','')
    workflow.setdefault('roots',nc.get('matter_roots') or nc.get('roots',[]))
    workflow.setdefault('calendar_read_urls',c.get('calendar',{}).get('urls',[]))
    workflow.setdefault('task_calendar_url','')
    workflow.setdefault('planning_calendar_url','')
    workflow.setdefault('project_folder','90 - Projets IA')
    workflow.setdefault('notes_enabled',False)
    workflow.setdefault('deck_enabled',False)
    planning=c.setdefault('planning',{})
    planning.setdefault('timezone',c.get('calendar',{}).get('timezone','Europe/Paris'))
    planning.setdefault('weekdays',[0,1,2,3,4])
    planning.setdefault('working_hours',c.get('calendar',{}).get('working_hours',[['09:00','12:00'],['14:00','18:00']]))
    planning.setdefault('max_daily_minutes',360)
    planning.setdefault('approval_minutes',30)
    document_projects=c.setdefault('document_projects',{})
    document_projects.setdefault('enabled',True)
    document_projects.setdefault('approval_minutes',60)
    document_projects.setdefault('destination_subfolder','20_Actes_et_conclusions/90_AxiorHub_Brouillons')
    document_projects.setdefault('max_generated_file_bytes',20_000_000)
    document_projects.setdefault('require_certain_latest_writings',True)
    document_projects.setdefault('deterministic_control_enabled',True)
    hearing=c.setdefault('hearing',{})
    hearing.setdefault('enabled',True)
    hearing.setdefault('approval_minutes',60)
    hearing.setdefault('destination_subfolder','60_Audiences/90_AxiorHub_Brouillons')
    word=c.setdefault('word_legal',{})
    word.setdefault('enabled',True)
    word.setdefault('approval_minutes',60)
    word.setdefault('destination_subfolder','20_Actes_et_conclusions/90_AxiorHub_Brouillons')
    word.setdefault('tracked_author','AxiorHub')
    word.setdefault('clean_and_compared',True)
    nc.setdefault('inventory_page_files',250)
    nc.setdefault('max_inventory_directories',2000)
    nc.setdefault('max_analysis_files',5000)
    documents=c.setdefault('documents',{})
    documents.setdefault('inventory_page_files',250)
    documents.setdefault('index_updates_per_run',25)
    documents.setdefault('max_file_bytes_long',20_000_000)
    documents.setdefault('max_document_chars_long',2_000_000)
    documents.setdefault('max_pdf_pages_long',400)
    documents.setdefault('max_extraction_seconds_long',600)
    documents.setdefault('long_chunk_chars',5200)
    legal=c.setdefault('legal_research',{})
    legal.setdefault('enabled',True)
    legal.setdefault('official_hosts',['legifrance.gouv.fr','courdecassation.fr','justice.fr',
      'conseil-etat.fr','conseil-constitutionnel.fr','eur-lex.europa.eu','curia.europa.eu'])
    legal.setdefault('max_results_per_provider',8)
    providers=legal.setdefault('providers',{})
    for name in ('openlegal','openlegi','goodlegal','pappers'):
        provider=providers.setdefault(name,{})
        provider.setdefault('enabled',False)
        provider.setdefault('url','')
        provider.setdefault('search_path','/search')
        provider.setdefault('api_key_file','')
        provider.setdefault('timeout_seconds',45)
    autonomy=c.setdefault('autonomy',{})
    autonomy.setdefault('enabled',True)
    autonomy.setdefault('mail_monitor_interval_minutes',5)
    autonomy.setdefault('mail_batch_size',20)
    autonomy.setdefault('automatic_document_previews_enabled',True)
    autonomy.setdefault('automatic_internal_files_enabled',True)
    autonomy.setdefault('document_control_enabled',True)
    autonomy.setdefault('control_model',c.get('ollama',{}).get('model',''))
    autonomy.setdefault('diligence_proposals_enabled',True)
    autonomy.setdefault('billing_proposals_enabled',True)
    autonomy.setdefault('automatic_matter_confidence_min',80)
    orchestrator=c.setdefault('orchestrator',{})
    orchestrator.setdefault('enabled',True)
    orchestrator.setdefault('mail_monitor_interval_minutes',5)
    orchestrator.setdefault('mail_batch_size',20)
    orchestrator.setdefault('matter_confidence_min',85)
    orchestrator.setdefault('trigger_adapted_projects',True)
    orchestrator.setdefault('automatic_mail_drafts_enabled',True)
    orchestrator.setdefault('automatic_legal_projects_enabled',True)
    orchestrator.setdefault('propose_client_replies',True)
    orchestrator.setdefault('propose_diligences',True)
    orchestrator.setdefault('propose_billing',True)
    orchestrator.setdefault('single_notification',True)
    production=c.setdefault('production',{})
    production.setdefault('enabled',True)
    production.setdefault('interval_minutes',5)
    production.setdefault('batch_size',20)
    production.setdefault('auto_advance_playbooks',True)
    production.setdefault('retry_failed_drafts',True)
    production.setdefault('max_automatic_attempts',3)
    production.setdefault('verify_remote_deliverables',True)
    production.setdefault('verification_retry_limit',3)
    production.setdefault('useful_metrics_days',30)
    production.setdefault('automatic_internal_and_reversible',True)
    opinions=c.setdefault('opinions',{})
    opinions.setdefault('enabled',True)
    opinions.setdefault('max_authorities',30)
    opinions.setdefault('max_dossier_sources',30)
    opinions.setdefault('providers',['openlegi','goodlegal','pappers'])
    opinions.setdefault('require_verified_official_authorities',True)
    opinions.setdefault('qualitative_calibration_only',True)
    opinions.setdefault('numeric_probability_forbidden',True)
    routing=c.setdefault('model_routing',{})
    routing.setdefault('fast_model','')
    routing.setdefault('complex_model',c.get('ollama',{}).get('model',''))
    routing.setdefault('control_model',autonomy.get('control_model',''))
    routing.setdefault('fast_temperature',0)
    routing.setdefault('complex_temperature',0)
    routing.setdefault('control_temperature',0)
    c.setdefault('ai_providers',{})
    c.setdefault('lawve_extensions',{})
    gateway=c.setdefault('ai_gateway',{})
    gateway.setdefault('roundcube_enabled',True)
    gateway.setdefault('audit_content',False)
    pilot=c.setdefault('cabinet_pilotage',{})
    pilot.setdefault('enabled',True)
    pilot.setdefault('refresh_interval_minutes',30)
    pilot.setdefault('continuous_tests_interval_minutes',60)
    pilot.setdefault('workload_horizon_days',14)
    pilot.setdefault('daily_capacity_minutes',420)
    pilot.setdefault('inactive_days',90)
    pilot.setdefault('meeting_horizon_days',30)
    pilot.setdefault('unbilled_lookback_days',30)
    pilot.setdefault('group_max_items',50)
    pilot.setdefault('batch_approval_minutes',30)
    audio=c.setdefault('audio',{})
    audio.setdefault('enabled',False)
    audio.setdefault('bridge_base_url','http://127.0.0.1:9011')
    audio.setdefault('bridge_token_file','/etc/axiorhub-mail-agent/vocal-bridge-token')
    audio.setdefault('dictation_timeout_seconds',180)
    audio.setdefault('max_dictation_bytes',8000000)
    mail=c.setdefault('mail',{})
    mail.setdefault('process_seen_recent',True)
    mail.setdefault('retroactive_lookback_days',7)
    mail.setdefault('retroactive_max_candidates_per_run',80)
    workstation=c.setdefault('workstation',{})
    workstation.setdefault('roundcube_url','https://courriel.example.com/webmail/')
    workstation.setdefault('roundcube_drafts_url','https://courriel.example.com/webmail/?_task=mail&_mbox=INBOX.Drafts')
    workstation.setdefault('openwebui_url','https://ai.example.com/')
    workstation.setdefault('nextcloud_url',str(nc.get('url','https://cloud.example.com')).rstrip('/')+'/index.php/apps/files/')
    workstation.setdefault('onlyoffice_url','https://myoffice.example.com/welcome/')
    workstation.setdefault('invoice_ninja_url','')
    workstation.setdefault('pdf_tools_url','https://pdf.example.com/')
    invoice=c.setdefault('invoice_ninja',{})
    invoice.setdefault('enabled',False)
    invoice.setdefault('base_url','')
    invoice.setdefault('api_token_file','/etc/axiorhub-mail-agent/invoice-ninja-api-token')
    invoice.setdefault('timeout_seconds',30)
    invoice.setdefault('max_pages',3)
    invoice.setdefault('read_only',True)
    c.setdefault('guided_ui',{}).setdefault('enabled',True)
    document_account=c.setdefault('nextcloud_documents',{})
    if not document_account:
        document_account.update({key:nc.get(key) for key in
          ('url','username','password_file','roots','matter_roots','max_depth','max_files','max_file_bytes',
           'inventory_page_files','max_inventory_directories','max_analysis_files')
          if key in nc})
    document_account.setdefault('max_generated_file_bytes',20_000_000)
    reliability=c.setdefault('reliability393',{})
    reliability.setdefault('running_stale_hours',2)
    reliability.setdefault('pending_stale_hours',6)
    reliability.setdefault('index_fresh_hours',24)
    reliability.setdefault('verification_limit',100)
    hybrid=c.setdefault('hybrid_routing',{})
    hybrid.setdefault('mode','local')
    hybrid.setdefault('external_provider','openrouter')
    hybrid.setdefault('threshold',65)
    hybrid.setdefault('allowed_purposes',['assistant','legal_analysis','hearing','document_drafting','control'])
    hybrid.setdefault('external_client_data_approved',False)
    hybrid.setdefault('fallback_local_on_error',True)
    hybrid.setdefault('escalate_after_local_failure',True)
    hybrid.setdefault('anonymize_external',True)
    hybrid.setdefault('max_external_characters',120000)
    hybrid.setdefault('excluded_matters',[])
    hybrid.setdefault('benchmark_min_external_gain',5.0)
    updates=c.setdefault('updates',{})
    updates.setdefault('channel','stable')
    updates.setdefault('metadata_url','')
    updates.setdefault('require_signature',True)
    updates.setdefault('minisign_public_key_file','/etc/axiorhub-mail-agent/update-minisign.pub')
    return (json.dumps(c,ensure_ascii=False,indent=2)+'\n').encode()


def calm_backlog(state):
    """Cancel only obsolete maintenance work, never a user/business action."""
    path=state/'desk.sqlite3'
    if not path.exists():return 0
    db=sqlite3.connect(path,timeout=10)
    try:
        stamp=datetime.now(timezone.utc).isoformat()
        result=json.dumps({'message':'Maintenance ancienne annulée lors de la mise à jour 3.0.0.'})
        cur=db.execute('''UPDATE jobs SET status='cancelled',finished=?,result=?
          WHERE status='pending' AND kind IN ('index','index_all','refresh_brief','sync_legal_memory','memory_all','discover','sync','daily_digest','monitor_all','monitor_matter','build_daily_dashboard','autonomy_mail_sweep','orchestrator_mail_sweep','refresh_operational_memory','refresh_cabinet_pilotage','run_continuous_business_tests')''',(stamp,result))
        for key in ('index_all_enabled','daily_digest_enabled'):
            db.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('automation:'+key,'false'))
        db.commit();return cur.rowcount
    finally:db.close()


def schedule_bootstrap(state):
    """Queue the one-click migration without doing network work as root."""
    path=state/'desk.sqlite3'
    if not path.exists():return 0
    db=sqlite3.connect(path,timeout=10)
    try:
        columns={row[1] for row in db.execute('PRAGMA table_info(jobs)')}
        if not columns:return 0
        raw=json.dumps({'restart':'yes'},sort_keys=True);stamp=datetime.now(timezone.utc).isoformat()
        if db.execute("SELECT 1 FROM jobs WHERE kind='organize_cabinet' AND status IN ('pending','running')").fetchone():
            return 0
        if 'priority' in columns:
            db.execute('INSERT INTO jobs(kind,args,status,created,finished,result,priority) VALUES(?,?,?,?,NULL,NULL,?)',
                       ('organize_cabinet',raw,'pending',stamp,0))
        else:
            db.execute('INSERT INTO jobs(kind,args,status,created,finished,result) VALUES(?,?,?,?,NULL,NULL)',
                       ('organize_cabinet',raw,'pending',stamp))
        db.commit();return 1
    finally:db.close()


def migrate_legal_research(state):
    """Create 2.4 registries and invalidate previews lacking the new controls."""
    path=state/'desk.sqlite3'
    if not path.exists():return {'expired_projects':0,'registries_created':False}
    from agent.legal_research import SCHEMAS
    db=sqlite3.connect(path,timeout=10)
    try:
        for sql in SCHEMAS:db.executescript(sql)
        expired=0
        tables={row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'document_projects_v220' in tables:
            stamp=datetime.now(timezone.utc).isoformat()
            expired=db.execute("UPDATE document_projects_v220 SET status='expired',decided=? WHERE status='pending'",(stamp,)).rowcount
        db.commit();return {'expired_projects':expired,'registries_created':True}
    finally:db.close()


def migrate_hearing_word(state):
    """Create the supervised hearing and Word registries without touching documents."""
    path=state/'desk.sqlite3'
    if not path.exists():return {'registries_created':False}
    from agent.hearing import SCHEMAS as hearing_schemas
    from agent.word_legal import SCHEMAS as word_schemas
    db=sqlite3.connect(path,timeout=10)
    try:
        for sql in [*hearing_schemas,*word_schemas]:db.executescript(sql)
        db.commit();return {'registries_created':True}
    finally:db.close()


def migrate_orchestrator_opinions(state):
    """Create 2.6 local registries; no mail or Nextcloud mutation occurs."""
    path=state/'desk.sqlite3'
    if not path.exists():return {'registries_created':False}
    from agent.orchestrator import SCHEMAS as orchestration_schemas
    from agent.opinions import SCHEMAS as opinion_schemas
    db=sqlite3.connect(path,timeout=10)
    try:
        for sql in [*orchestration_schemas,*opinion_schemas]:db.executescript(sql)
        db.execute("INSERT OR REPLACE INTO settings VALUES (?,?)",('automation:orchestrator_enabled','true'))
        db.commit();return {'registries_created':True}
    finally:db.close()


def migrate_cabinet_pilotage(state):
    """Preserve the 3.0 control-tower schema and the administrator's switch."""
    path=state/'desk.sqlite3'
    if not path.exists():return {'registries_created':False}
    db=sqlite3.connect(path,timeout=10)
    try:
        class Holder:pass
        holder=Holder();holder.db=db
        from agent.cabinet_pilot import ensure_schema
        ensure_schema(holder)
        db.execute("INSERT OR IGNORE INTO settings VALUES (?,?)",('automation:cabinet_pilotage_enabled','true'))
        db.commit();return {'registries_created':True}
    finally:db.close()


def migrate_workstation(state):
    """Create 3.1 workstation mappings and read-only caches locally."""
    path=state/'desk.sqlite3'
    if not path.exists():return {'registries_created':False}
    migrate_cabinet_pilotage(state)
    db=sqlite3.connect(path,timeout=10)
    try:
        class Holder:pass
        holder=Holder();holder.db=db
        from agent.workstation import ensure_schema
        ensure_schema(holder)
        db.commit();return {'registries_created':True}
    finally:db.close()


# Compatibility for administrators who imported this function in local checks.
def migrate_autonomy(state):return migrate_legal_research(state)


def prune_false_discoveries(state,configured):
    """Remove only empty auto-discoveries outside the dedicated client root."""
    path=state/'registry-web.json'
    if not path.exists():return 0,''
    rows=json.loads(path.read_text());roots=configured.get('nextcloud',{}).get('matter_roots',[])
    def inside(value,root):
        value=posixpath.normpath(value);root=posixpath.normpath(root)
        return value==root or value.startswith(root.rstrip('/')+'/')
    kept=[];removed=[]
    for row in rows:
        automatic=bool(row.get('discovered_at')) and not row.get('registered_at')
        outside=not any(inside(row.get('path',''),root) for root in roots)
        if automatic and outside and not row.get('correspondents'):removed.append(row)
        else:kept.append(row)
    if not removed:return 0,''
    stat=path.stat();backups=state/'registry-backups';backups.mkdir(mode=0o700,exist_ok=True)
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:8]
    backup=backups/('registry-before-3.1.0-'+stamp+'.json')
    atomic(backup,path.read_bytes(),stat.st_uid,stat.st_gid,0o600)
    atomic(path,(json.dumps(kept,ensure_ascii=False,indent=2)+'\n').encode(),stat.st_uid,stat.st_gid,stat.st_mode & 0o777)
    return len(removed),str(backup)


@contextmanager
def locked(state):
    with open(state/'run.lock', 'a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError('Un traitement est en cours. Attendre sa fin puis relancer.') from None
        yield


def upgrade(source, base=BASE, config=CONFIG, state=STATE, quiesce=None, systemd=None, launcher=None):
    """Atomically switch an authenticated release to VERSION."""
    verify(source)
    if not (base/'current').is_symlink() or not config.is_file():
        raise RuntimeError('Installation AxiorHub ou configuration introuvable.')
    with locked(state):
        old=(base/'current').resolve()
        release=base/'releases'/VERSION
        if old==release:
            verify(release)
            print('Version %s déjà active : réinstallation sans migration ; aucun nouveau point de retour arrière n’est créé. '
                  'Données et configuration conservées.' % VERSION)
            return
        if old not in tuple(base/'releases'/version for version in SUPPORTED_PREVIOUS):
            raise RuntimeError('Cette mise à jour directe exige une version précédente comprise entre %s et %s.' % (SUPPORTED_PREVIOUS[0], SUPPORTED_PREVIOUS[-1]))
        verify(old)
        old_manifest=digest((old/'MANIFEST.sha256').read_bytes())
        if release.exists():
            verify(release)
            if (release/'MANIFEST.sha256').read_bytes()!=(source/'MANIFEST.sha256').read_bytes():
                raise RuntimeError('Une autre version %s existe déjà.' % VERSION)
        for path in source.rglob('*'):
            if path.is_symlink():raise RuntimeError('Lien symbolique dans le paquet refusé.')
        need=sum(p.stat().st_size for p in source.rglob('*') if p.is_file())*2+sum(p.stat().st_size for p in state.glob('*.sqlite3'))
        if shutil.disk_usage(base).free<need:   # 5.6.34 (B13) : refus AVANT tout arrêt de service ou toute copie
            raise RuntimeError('Espace disque insuffisant pour la mise à jour et ses sauvegardes : libérer de la place puis relancer.')
        if quiesce:quiesce()
        if not release.exists():
            staging=base/'releases'/('.'+VERSION+'-'+uuid.uuid4().hex)
            try:
                shutil.copytree(source,staging,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
                for path in [staging,*staging.rglob('*')]:
                    os.chown(path,0,0)
                    os.chmod(path,0o755 if path.is_dir() else 0o644)
                verify(staging)
                os.rename(staging,release)
            finally:
                if staging.exists():shutil.rmtree(staging)
        config_stat=config.stat();backup_dir=config.parent/'backups';backup_dir.mkdir(mode=0o750,exist_ok=True)
        backup=backup_dir/('config-before-'+VERSION+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'.json')
        atomic(backup,config.read_bytes(),config_stat.st_uid,config_stat.st_gid,0o600)
        receipt={'previous_release':str(old),'previous_version':old.name,'target_version':VERSION,'previous_manifest_sha256':old_manifest,
          'config_backup':str(backup)}
        # Snapshot real SQLite files while services are stopped. Online backup
        # also incorporates committed WAL pages; copying the main file cannot.
        # 5.6.80 : place faite AVANT la copie (le disque peut être presque plein) ; la dernière sauvegarde reste, la nouvelle s'y ajoute
        removed,freed=prune_database_backups(backup_dir,DB_BACKUP_GENERATIONS-1)
        if removed:print('Anciennes sauvegardes de bases retirées : %d fichier(s), %.1f Go libérés.' % (removed,freed/1_000_000_000))
        databases=[]
        for path in state.glob('*.sqlite3'):
            if not est_base_sqlite(path):continue   # 5.6.109 : jamais d'open() sur une base (incident de production, verrous POSIX)
            dest=backup_dir/(path.stem+'-before-'+VERSION+'-'+uuid.uuid4().hex+'.sqlite3')
            source_db=sqlite3.connect(path);target_db=sqlite3.connect(dest)
            try:source_db.backup(target_db)
            finally:target_db.close();source_db.close()
            dest.chmod(0o600);databases.append(str(dest))
        receipt['database_backups']=databases
        # 5.6.109 : les unités systemd déjà installées sont réécrites depuis la version livrée (redémarrage sans boucle, limites mémoire) ;
        # l'ancien contenu est gardé dans backups/. Sans cela, une mise à jour gardait les unités de la première installation.
        if systemd is None and Path(base)==BASE:systemd=SYSTEMD
        receipt['unit_backups']=refresh_units(release,systemd,backup_dir,MANAGED_UNITS) if systemd is not None else []
        # 5.6.112 : la commande axiorhub-mail est remise à jour avec la version (nouvelle sous-commande « openwebui ») ; sans cela, elle restait
        # celle de la première installation et « sudo axiorhub-mail openwebui » était refusée sur un serveur mis à jour.
        if launcher is None and Path(base)==BASE:launcher=LAUNCHER
        receipt['launcher_backup']=refresh_launcher(release,launcher,backup_dir) if launcher is not None else None
        # 5.6.113 (lot 6) : pilotage d'Open WebUI (unités, lanceur root, installation clé en main si Open WebUI a été installé par AxiorHub),
        # sous le verrou partagé avec une action root en cours sur Open WebUI (attente bornée ; occupé : reporté à la prochaine mise à jour)
        with openwebui_lock() as held:
            if held:
                receipt['unit_backups']+=refresh_units(release,systemd,backup_dir,OPENWEBUI_UNITS) if systemd is not None else []
                receipt['openwebui_launcher_backup']=refresh_openwebui_launcher(release,OPENWEBUI_LAUNCHER if Path(base)==BASE else None,backup_dir)
                # chemin commun à install.sh et au paquet Debian (postinst appelle upgrade.upgrade)
                receipt['openwebui_control']=install_openwebui_control(release,systemd,OPENWEBUI_LAUNCHER,OPENWEBUI_REQUESTS,backup_dir) if Path(base)==BASE else None
            else:
                receipt['openwebui_control']={'reporte':'verrou_occupe'}
                print('Une action sur Open WebUI est en cours : son pilotage sera remis à jour à la prochaine mise à jour.')
        # 5.6.119 (lot F, F1) : pilotage du moteur local du serveur (Unsloth Studio) depuis les Paramètres, installé sans commande à taper
        receipt['moteur_control']=_moteur_pilotage(release,systemd) if Path(base)==BASE and systemd is not None else None
        # 5.6.120 (lot FO) : pilotage du pont Fonoster et de Fonoster depuis la carte « Accueil téléphonique », installé sans commande à taper
        receipt['fonoster_control']=_fonoster_pilotage(release,systemd) if Path(base)==BASE and systemd is not None else None
        # 5.6.121 (lot SX) : pilotage de SearXNG depuis Paramètres › Recherche juridique et veille, installé sans commande à taper
        receipt['searxng_control']=_searxng_pilotage(release,systemd) if Path(base)==BASE and systemd is not None else None
        # 5.6.121 (lot DA) : pilotage de Docassemble (facultatif) depuis Paramètres › Connexions, installé sans commande à taper
        receipt['docassemble_control']=_docassemble_pilotage(release,systemd) if Path(base)==BASE and systemd is not None else None
        # 5.6.121 (lot SG) : pilotage de DocuSeal depuis Paramètres › Connexions, installé sans commande à taper
        receipt['docuseal_control']=_docuseal_pilotage(release,systemd) if Path(base)==BASE and systemd is not None else None
        receipt['polytalk_control']=_pilotage124('polytalk',release,systemd) if Path(base)==BASE and systemd is not None else None   # 5.6.124 (lot 5)
        receipt['speakr_control']=_pilotage124('speakr',release,systemd) if Path(base)==BASE and systemd is not None else None   # 5.6.124 (lot 6)
        atomic(receipt_path(base),json.dumps(receipt).encode(),0,0,0o600)
        switch(base,release)
        print('Mise à jour directe %s → %s terminée. Configuration, secrets, dossiers, index et état conservés.' % (old.name, VERSION))
        if Path(base) == BASE:   # 5.6.112 : outil AxiorHub et réglages d'Open WebUI remis à jour (clé gardée par AxiorHub ; sans elle, rien)
            try:
                subprocess.run(['/usr/bin/python3', str(release / 'configure-openwebui.py'), '--auto'], timeout=300, check=False)
            except (OSError, subprocess.SubprocessError):
                print('Open WebUI non resynchronisé : sudo axiorhub-mail openwebui --auto')


SYSTEMD = Path('/etc/systemd/system')
# Unités livrées dans deploy/ et gérées par AxiorHub (même liste que installer.CORE_UNITS, vérifiée par test_v56109_integration_i1)
MANAGED_UNITS = ('axiorhub-mail-agent.service','axiorhub-mail-agent.timer','axiorhub-mail-agent-cleanup.service','axiorhub-mail-agent-cleanup.timer',
                 'axiorhub-mail-ui.service','axiorhub-mail-desk-worker.service','axiorhub-mail-watch.service','axiorhub-mail-desk-worker@.service')


LAUNCHER = Path('/usr/local/bin/axiorhub-mail')
# 5.6.113 (lot 6) : unités du pilotage d'Open WebUI, installées par install-openwebui.py (pas dans CORE_UNITS) ; réécrites si présentes
OPENWEBUI_UNITS = ('axiorhub-openwebui-demande.path', 'axiorhub-openwebui-demande.service')
MOTEUR_UNITS = ('axiorhub-moteur-demande.path', 'axiorhub-moteur-demande.service')   # 5.6.119 (lot F, F1) : demandes root du moteur local


def _moteur_pilotage(release, systemd):
    """5.6.119 (lot F, F1) : lanceur root (copié hors du dossier du code), unités de la demande et dossier des demandes du moteur local,
    par ``configure-moteur-serveur.installer_pilotage`` de la version installée. Un échec n'arrête jamais la mise à jour."""
    import importlib.util
    try:
        spec=importlib.util.spec_from_file_location('cms_upgrade',str(Path(release)/'configure-moteur-serveur.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage du moteur local non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,m.Refus) as exc:
        print('Pilotage du moteur local non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
FONOSTER_UNITS = ('axiorhub-fonoster-demande.path', 'axiorhub-fonoster-demande.service')   # 5.6.120 (lot FO) : demandes root du pont Fonoster


def _fonoster_pilotage(release, systemd):
    """5.6.120 (lot FO) : lanceur root (copié hors du dossier du code), unités de la demande et dossier des demandes du pont Fonoster et de
    Fonoster, par ``configure-fonoster-serveur.installer_pilotage`` de la version installée. Un échec n'arrête jamais la mise à jour.
    Rien n'est installé ni démarré côté Fonoster : seul le pilotage (l'interface propose l'installation quand le lanceur est qualifié)."""
    import importlib.util
    try:
        spec=importlib.util.spec_from_file_location('cfs_upgrade',str(Path(release)/'configure-fonoster-serveur.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage de Fonoster non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,m.Refus) as exc:
        print('Pilotage de Fonoster non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}


OPENWEBUI_LAUNCHER = Path('/usr/local/lib/axiorhub-mail-agent/openwebui-root.py')
OPENWEBUI_STATE = Path('/etc/axiorhub-mail-agent/openwebui.json')   # écrit par install-openwebui.py : Open WebUI installé par AxiorHub
OPENWEBUI_REQUESTS = Path('/var/lib/axiorhub-mail-agent/openwebui')


OPENWEBUI_LOCK = Path('/run/lock/axiorhub-mail-agent-maj.lock')   # partagé avec miseajour.py et openwebui-root.py



SEARXNG_UNITS = ('axiorhub-searxng-demande.path', 'axiorhub-searxng-demande.service')   # 5.6.121 (lot SX) : demandes root de SearXNG


def _searxng_pilotage(release, systemd):
    """5.6.121 (lot SX) : lanceur root (copié hors du dossier du code), unités de la demande et dossier des demandes de SearXNG, par
    ``configure-searxng-serveur.installer_pilotage`` de la version installée. Un échec n'arrête jamais la mise à jour. Rien n'est installé
    côté SearXNG : seul le pilotage (l'administrateur installe SearXNG par les boutons des Paramètres)."""
    import importlib.util
    try:
        spec=importlib.util.spec_from_file_location('css_upgrade',str(Path(release)/'configure-searxng-serveur.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage de SearXNG non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,m.Refus) as exc:
        print('Pilotage de SearXNG non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}


DOCASSEMBLE_UNITS = ('axiorhub-docassemble-demande.path', 'axiorhub-docassemble-demande.service')   # 5.6.121 (lot DA) : demandes root de Docassemble


def _docassemble_pilotage(release, systemd):
    """5.6.121 (lot DA) : lanceur root (copié hors du dossier du code), unités de la demande et dossier des demandes de Docassemble, par
    ``configure-docassemble-serveur.installer_pilotage`` de la version installée. Un échec n'arrête jamais la mise à jour. RIEN n'est installé
    côté Docassemble : seul le pilotage (l'administrateur installe Docassemble, s'il le veut, par les boutons des Paramètres)."""
    import importlib.util
    try:
        spec=importlib.util.spec_from_file_location('cds_upgrade',str(Path(release)/'configure-docassemble-serveur.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage de Docassemble non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,m.Refus) as exc:
        print('Pilotage de Docassemble non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}


DOCUSEAL_UNITS = ('axiorhub-docuseal-demande.path', 'axiorhub-docuseal-demande.service')   # 5.6.121 (lot SG) : demandes root de DocuSeal


def _docuseal_pilotage(release, systemd):
    """5.6.121 (lot SG) : lanceur root (copié hors du dossier du code), unités de la demande et dossier des demandes de DocuSeal, par
    ``configure-docuseal-serveur.installer_pilotage`` de la version installée. Un échec n'arrête jamais la mise à jour. Rien n'est installé
    côté DocuSeal : seul le pilotage (l'administrateur installe DocuSeal par les boutons des Paramètres)."""
    import importlib.util
    try:
        spec=importlib.util.spec_from_file_location('cdu_upgrade',str(Path(release)/'configure-docuseal-serveur.py'))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage de DocuSeal non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,m.Refus) as exc:
        print('Pilotage de DocuSeal non installé (%s)'%type(exc).__name__);return {'erreur':type(exc).__name__}

def _pilotage124(nom, release, systemd):
    """5.6.124 (lots 5 et 6) : lanceur root et unités de demande de PolyTalk (``nom='polytalk'``) ou de Speakr (``'speakr'``), comme DocuSeal.
    Un échec n'arrête jamais la mise à jour ; rien n'est installé côté PolyTalk ni Speakr (boutons des Paramètres, après qualification)."""
    import importlib.util
    libelle={'polytalk':'PolyTalk','speakr':'Speakr'}[nom]
    try:
        spec=importlib.util.spec_from_file_location('c124_'+nom,str(Path(release)/('configure-%s-serveur.py'%nom)))
        m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
    except (OSError,ImportError,SyntaxError) as exc:
        print('Pilotage de %s non installé (%s)'%(libelle,type(exc).__name__));return {'erreur':type(exc).__name__}
    try:
        return m.installer_pilotage(release,systemd=systemd)
    except (OSError,getattr(m,'Refus',OSError)) as exc:
        print('Pilotage de %s non installé (%s)'%(libelle,type(exc).__name__));return {'erreur':type(exc).__name__}

@contextmanager

def openwebui_lock(path=None, wait=600, pause=5):
    """5.6.113 : écritures du pilotage d'Open WebUI (lanceur root, unités) sous le verrou partagé, attente bornée ; rend True s'il est tenu.
    Déjà tenu par la mise à jour depuis l'interface (``AXIORHUB_VERROU_MAJ_TENU``) ou plateforme sans ``/run/lock`` : True sans attendre."""
    path=Path(path or OPENWEBUI_LOCK)
    if os.environ.get('AXIORHUB_VERROU_MAJ_TENU')=='1' or not path.parent.is_dir():
        yield True;return
    import time
    with open(path,'a') as f:
        try:
            import fcntl
        except ImportError:
            yield True;return
        end=time.monotonic()+wait
        while True:
            try:
                fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB);held=True;break
            except BlockingIOError:
                if time.monotonic()>=end:held=False;break
                time.sleep(pause)
        yield held


def openwebui_axiorhub(run=None):
    """Conteneur ``axiorhub-openwebui`` présent ET portant l'étiquette ``axiorhub=openwebui`` (Docker absent ou arrêté : False)."""
    run=run or (lambda args:subprocess.run(args,capture_output=True,text=True,timeout=30,check=False))
    try:
        r=run(['docker','container','inspect','axiorhub-openwebui'])
        if r.returncode:return False
        data=json.loads(r.stdout)[0]
        return ((data.get('Config') or {}).get('Labels') or {}).get('axiorhub')=='openwebui'
    except (OSError,subprocess.SubprocessError,ValueError,IndexError,KeyError,TypeError,AttributeError):
        return False


def install_openwebui_control(release, systemd, launcher, requests, backup_dir, state=None, inspect=None, run=None):
    """5.6.113 (lot 6) : Open WebUI installé par AxiorHub (état présent, conteneur étiqueté) : pilotage depuis les Paramètres installé sans
    commande à taper — lanceur root, dossier des demandes, unités ``axiorhub-openwebui-demande.path/.service``, ``.path`` activé — par le même
    code qu'``install-openwebui.py`` (``installer_pilotage``) ; anciens fichiers copiés dans ``backup_dir``. Sinon : rien (None). Une panne
    ici ne fait jamais échouer la mise à jour d'AxiorHub."""
    state=Path(state or OPENWEBUI_STATE)
    if systemd is None or not state.is_file() or not (inspect or openwebui_axiorhub)():
        return None
    try:
        import importlib.util
        spec=importlib.util.spec_from_file_location('install_openwebui_upgrade',str(Path(release)/'install-openwebui.py'))
        ins=importlib.util.module_from_spec(spec);spec.loader.exec_module(ins)
        run=run or (lambda args:subprocess.run(args,capture_output=True,text=True,timeout=60,check=False))
        done=ins.installer_pilotage(release,launcher,systemd,requests,sortie=print,activer=True,executer=run,sauvegardes=backup_dir)
        return done or None
    except (OSError,RuntimeError,subprocess.SubprocessError) as exc:
        print('Pilotage d’Open WebUI non installé (%s) : sudo python3 %s' % (type(exc).__name__,Path(release)/'install-openwebui.py'))
        return {'erreur':type(exc).__name__}


def refresh_openwebui_launcher(release, launcher, backup_dir):
    """5.6.113 (lot 6) : réécrit ``openwebui-root.py`` déjà installé hors du dossier du code s'il diffère de la version livrée (root, 0755) ;
    absent ou lien symbolique : rien. Rend le chemin de la copie de l'ancien contenu, ou None."""
    if launcher is None:return None
    target=Path(launcher);shipped=Path(release)/'openwebui-root.py'
    if target.is_symlink() or not target.is_file() or not shipped.is_file():return None
    before=target.read_bytes();after=shipped.read_bytes()
    if before==after:return None
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
    backup=Path(backup_dir)/('openwebui-root.py-before-'+VERSION+'-'+stamp)
    atomic(backup,before,0,0,0o600)
    atomic(target,after,0,0,0o755)
    return str(backup)


def refresh_launcher(release, launcher, backup_dir):
    """5.6.112 : réécrit la commande ``axiorhub-mail`` déjà installée depuis ``release/deploy/axiorhub-mail`` si son contenu diffère (même
    propriétaire, droits 0755). Commande absente ou lien symbolique : rien. L'ancien contenu est copié dans ``backup_dir`` (0600). La commande
    n'appelle que ``/opt/axiorhub-mail-agent/current`` : un retour arrière la laisse utilisable. Rend le chemin de la copie, ou None."""
    target=Path(launcher);shipped=Path(release)/'deploy'/'axiorhub-mail'
    if target.is_symlink() or not target.is_file() or not shipped.is_file():return None
    before=target.read_bytes();after=shipped.read_bytes()
    if before==after:return None
    st=target.stat()
    backup=Path(backup_dir)/('axiorhub-mail-before-'+VERSION+'-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    atomic(backup,before,st.st_uid,st.st_gid,0o600)
    atomic(target,after,st.st_uid,st.st_gid,0o755)
    return str(backup)


def refresh_units(release, systemd, backup_dir, units=None):
    """5.6.109 : réécrit, depuis ``release/deploy``, les unités gérées DÉJÀ PRÉSENTES dans ``systemd`` dont le contenu diffère ; aucune unité
    n'est ajoutée ni activée (l'installation de l'interface en reste maîtresse). L'ancien contenu est copié dans ``backup_dir`` (0600) ; un
    lien symbolique n'est jamais suivi ni remplacé. Rend [{'unit', 'backup'}]. L'appelant recharge systemd (``daemon-reload``) avant de relancer
    les services. Un retour arrière ne remet pas les anciennes unités : les nouvelles règlent seulement le redémarrage et la mémoire."""
    stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ');done=[]
    for unit in (MANAGED_UNITS+OPENWEBUI_UNITS+MOTEUR_UNITS if units is None else units):
        target=Path(systemd)/unit;shipped=Path(release)/'deploy'/unit
        if target.is_symlink() or not target.is_file() or not shipped.is_file():continue
        before=target.read_bytes();after=shipped.read_bytes()
        if before==after:continue
        st=target.stat()
        backup=Path(backup_dir)/(unit+'-before-'+VERSION+'-'+stamp)
        atomic(backup,before,st.st_uid,st.st_gid,0o600)
        atomic(target,after,st.st_uid,st.st_gid,0o644)
        done.append({'unit':unit,'backup':str(backup)})
    return done


def est_base_sqlite(path):
    """5.6.109 : reconnaît une base SQLite SANS l'ouvrir par un descripteur Python. Sous Linux, ouvrir puis refermer directement un fichier de base
    annule tous les verrous POSIX que le processus tient sur elle (incident d'un serveur de production en 5.6.108 ; essai
    ``tests/essai_verrous56109.py``). La taille se lit par ``stat`` ; le contenu, par ``sqlite3`` en lecture seule (``mode=ro`` : rien n'est créé,
    un fichier qui n'est pas une base reste intact). Fichier absent, vide ou illisible : False."""
    try:
        if not path.is_file() or path.stat().st_size<100:   # en-tête SQLite : 100 octets ; un fichier vide n'est pas une base à sauvegarder
            return False
        db=sqlite3.connect('file:'+urllib.parse.quote(Path(path).resolve().as_posix(),safe='/:')+'?mode=ro',uri=True)
        try:db.execute('PRAGMA schema_version').fetchone()
        finally:db.close()
        return True
    except (OSError,sqlite3.Error):
        return False


DB_BACKUP_GENERATIONS = 2
DB_BACKUP_NAME = re.compile(r'^.+-before-(\d+\.\d+\.\d+)-[0-9a-f]{32}\.sqlite3$')


def prune_database_backups(backup_dir, keep=DB_BACKUP_GENERATIONS):
    """5.6.80 : garde les sauvegardes de bases des ``keep`` dernières mises à jour. Chacune copie toutes les bases, index des documents compris :
    sans limite, plusieurs centaines de Go s'accumulaient dans /etc. Seuls les fichiers au nom exact de ces sauvegardes sont retirés ; les copies
    de configuration, très légères, restent. Une suppression impossible n'empêche pas la mise à jour. Retourne (fichiers retirés, octets libérés)."""
    generations = {}
    for path in Path(backup_dir).glob('*-before-*.sqlite3'):
        found = DB_BACKUP_NAME.match(path.name)
        if found and path.is_file() and not path.is_symlink():
            generations.setdefault(found.group(1), []).append(path)
    newest = sorted(generations, key=lambda v: max(p.stat().st_mtime for p in generations[v]), reverse=True)
    removed, freed = 0, 0
    for version in newest[max(0, keep):]:
        for path in generations[version]:
            try:
                size = path.stat().st_size
                path.unlink()
                removed += 1
                freed += size
            except OSError:
                pass
    return removed, freed


def receipt_path(base=BASE):
    return base/('upgrade-%s.json' % VERSION)


def rollback(base=BASE, config=CONFIG, state=STATE, quiesce=None):
    """5.6.34 (B13) : le reçu est contrôlé AVANT toute modification de l'installation. Sans reçu (installation neuve ou réinstallation de
    la même version), aucun retour arrière n'est promis. Seul le code est restauré : les données actuelles sont conservées et les
    sauvegardes de bases faites avant la mise à jour restent disponibles (leur restauration est une décision distincte)."""
    with locked(state):
        if (base/'current').resolve()!=base/'releases'/VERSION:
            raise RuntimeError('Le retour arrière exige la version %s active.' % VERSION)
        path=receipt_path(base)
        if not path.is_file():
            raise RuntimeError('Aucun point de retour arrière disponible : cette version n’a pas été installée par mise à jour d’une version précédente.')
        try:receipt=json.loads(path.read_text())
        except ValueError:raise RuntimeError('Reçu de mise à jour illisible : retour arrière refusé.') from None
        if not isinstance(receipt,dict) or not receipt.get('previous_release') or not receipt.get('previous_manifest_sha256'):
            raise RuntimeError('Reçu de mise à jour incomplet : retour arrière refusé.')
        old=Path(receipt['previous_release'])
        if old==base/'releases'/VERSION or old not in tuple(base/'releases'/version for version in SUPPORTED_PREVIOUS):
            raise RuntimeError('Cible de retour arrière refusée.')
        if receipt.get('previous_version') and receipt['previous_version']!=old.name:
            raise RuntimeError('Reçu de mise à jour incohérent : retour arrière refusé.')
        if not old.is_dir():
            raise RuntimeError('Version précédente absente : retour arrière impossible.')
        verify(old)
        if digest((old/'MANIFEST.sha256').read_bytes())!=receipt['previous_manifest_sha256']:
            raise RuntimeError('Version précédente modifiée : arrêt.')
        if quiesce:quiesce()
        switch(base,old)
        backups=receipt.get('database_backups') or []
        print('Version '+old.name+' restaurée (code). Données et configuration actuelles conservées'
              +((' ; sauvegardes des bases d’avant la mise à jour : '+', '.join(backups)) if backups else '')+'.')

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--rollback',action='store_true')
    args=parser.parse_args()
    if os.geteuid()!=0:raise SystemExit('Exécuter avec sudo python3 upgrade.py')
    os.umask(0o077)
    units=['axiorhub-mail-ui.service','axiorhub-mail-desk-worker.service','axiorhub-mail-watch.service',
           *['axiorhub-mail-desk-worker@'+str(n)+'.service' for n in range(2,5)]]
    timer='axiorhub-mail-agent.timer'
    timer_active=subprocess.run(['systemctl','is-active','--quiet',timer]).returncode==0
    if timer_active:subprocess.run(['systemctl','stop',timer],check=True)
    active=[u for u in units if subprocess.run(['systemctl','is-active','--quiet',u]).returncode==0]
    stopped=[]
    try:
        def quiesce():
            for unit in active:
                subprocess.run(['systemctl','stop',unit],check=True)
                stopped.append(unit)
        if args.rollback:
            rollback(quiesce=quiesce)
        else:
            upgrade(Path(__file__).resolve().parent,quiesce=quiesce)
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
    except Exception:
        raise SystemExit('Mise à jour interrompue : vérifier droits, espace et journal privé.') from None
    finally:
        subprocess.run(['systemctl','daemon-reload'],check=False)   # 5.6.109 : unités réécrites par refresh_units avant la relance
        for unit in stopped:subprocess.run(['systemctl','start',unit],check=False)
        if timer_active:subprocess.run(['systemctl','start',timer],check=False)

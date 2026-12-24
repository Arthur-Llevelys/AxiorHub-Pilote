"""Bounded health checks and dashboard data."""
from datetime import datetime,timezone
import json
import time
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .common import Stop,load_matters
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)
from .dav import DAV
from .mailbox import Mailbox
from .model import Model,provider_diagnostic
from .rag import Embedder
from .state import State


def health(desk):
    result={'imap':'error','nextcloud':'error','ollama':'error','embeddings':'disabled','at':desk.now()}
    try:
        box=Mailbox(desk.c['mail'])
        try:box.select(desk.c['mail']['inbox']);result['imap']='ok'
        finally:box.close()
    except Stop as ex:result['imap']=str(ex)
    try:DAV(desk.c['nextcloud']).list_folder(desk.c['nextcloud']['roots'][0]);result['nextcloud']='ok'
    except Stop as ex:result['nextcloud']=str(ex)
    from .ai_gateway import provider_registry
    result['ai_providers']={}
    for provider_id,cfg in provider_registry(desk.c).items():
        diagnostic=provider_diagnostic(cfg)
        result['ai_providers'][provider_id]=diagnostic
        if provider_id=='ollama':result['ollama']='ok' if diagnostic['status']=='ok' else diagnostic.get('error','error')
    from .extensions364 import list_items
    result['extensions']={item['id']:{'kind':item['kind'],'status':item.get('status',''),
      'enabled':item.get('enabled',False),'last_test':item.get('last_test',{})} for item in list_items(desk)}
    if desk.c.get('rag',{}).get('enabled'):
        try:Embedder(desk.c['ollama'],desk.c['rag']);result['embeddings']='ok'
        except Stop as ex:result['embeddings']=str(ex)
    try:
        from .office440 import maintenance      # 5.6.84 : reprise des sauvegardes interrompues, rétention du miroir
        result['office5684']=maintenance(desk)
    except Stop as ex:result['office5684']=str(ex)
    desk.setting('health',result);return result


def exceptions(desk):
    c=desk.c;state=State(c['state_dir']);counts=state.counts()
    index=__import__('agent.index',fromlist=['DocumentIndex']).DocumentIndex(c['state_dir'])
    doc_errors=index.db.execute("SELECT COUNT(*) FROM docs WHERE error<>''").fetchone()[0]
    unindexed=0
    for m in load_matters(c):
        if not index.db.execute('SELECT 1 FROM docs WHERE matter=? LIMIT 1',(m['id'],)).fetchone():unindexed+=1
    jobs=desk.db.execute("SELECT COUNT(*) FROM jobs WHERE status='error'").fetchone()[0]
    waiting=desk.db.execute("SELECT COUNT(*) FROM jobs WHERE status='pending'").fetchone()[0]
    proposals=desk.db.execute("SELECT COUNT(*) FROM proposals WHERE status='pending'").fetchone()[0]
    deadlines=desk.db.execute("SELECT COUNT(*) FROM deadline_proposals WHERE status='pending'").fetchone()[0]
    tasks=desk.db.execute("SELECT COUNT(*) FROM tasks WHERE status='open'").fetchone()[0]
    now_dt=datetime.now(timezone.utc);delayed24=delayed48=0
    for _,status,_,stamp in state.rows(1000):
        if status not in ('review','error'):continue
        try:age=now_dt-datetime.fromisoformat(stamp)
        except (ValueError,TypeError):continue
        delayed24+=age.total_seconds()>=86400;delayed48+=age.total_seconds()>=172800
    attachment_errors=0
    for row in desk.db.execute('SELECT data FROM attachment_reviews'):
        try:attachment_errors+=len(json.loads(row[0]).get('errors',[]))
        except (ValueError,TypeError):pass
    memory=__import__('agent.memory',fromlist=['SentMemory']).SentMemory(c).status()
    unlearned=(memory.get('last_learning') or {}).get('reasons',{}).get('correspondant_non_associe',0)
    return {'brouillons':counts.get('drafted',0),'a_verifier':counts.get('review',0)+counts.get('error',0),
            'associations':proposals,'documents_en_erreur':doc_errors,'dossiers_sans_index':unindexed,
            'taches_en_erreur':jobs,'operations_en_attente':waiting,'dates_a_confirmer':deadlines,
            'relances_ou_taches':tasks,'sans_reponse_24h':delayed24,'sans_reponse_48h':delayed48,
            'pieces_illisibles':attachment_errors,'reponses_non_apprises':unlearned,
            'sante':desk.settings('health',{})}


def daily_digest(desk):
    # Kept as a harmless compatibility target for a job created by 1.5.1.
    # Technical counters belong in Administration, never in the mail drafts.
    return {'resume':'desactive_en_1_5_2','brouillon':False,
            'message':'La synthèse technique quotidienne est désactivée.'}


def automation_tick(desk):
    """5.6.43 (§ 16.1) : origine « automatic » pour tout ce que ce planificateur met en file."""
    from .arret5643 import automatic
    try:   # 5.6.88 : sauvegarde quotidienne et rétention des exports ; avant le reste : ni la pause de l'IA ni une erreur plus loin ne les arrêtent
        from . import export5688, sauvegarde5688
        sauvegarde5688.schedule(desk)
        export5688.schedule(desk)
    except Exception:pass   # jamais bloquant ; l'absence de réussite se voit dans « Aujourd'hui » après 48 h
    try:   # 5.6.89 : planning de l'IA : recalculé à chaque passage, sans modèle ni travail en file ; n'écrit que si l'état change
        from . import horaires_ia5689
        horaires_ia5689.surveiller(desk)
    except Exception:   # l'état réel est de toute façon relu avant chaque appel au modèle
        if desk.db.in_transaction:desk.db.rollback()
    try:   # 5.6.120 (lot EC) : espace client — transcriptions locales des vocaux, puis propositions internes (IA en pause : rien ; rien n'est envoyé au client)
        from . import espace_client56120
        espace_client56120.traiter_en_attente(desk)
    except Exception:   # noqa: BLE001 — jamais bloquant ; la file attend le passage suivant
        if desk.db.in_transaction:desk.db.rollback()
    _registre_livrables(desk)
    with automatic(desk):
        return _automation_tick_5642(desk)


_REGISTRE_VU = {}
REGISTRE_SECONDES = 60


def _registre_livrables(desk, now_ts=None):
    """5.6.101 (R05) : le registre des livrables suit les journaux locaux des producteurs depuis l'arrière-plan, plus depuis l'affichage (la
    file commune et « À relire » le lisaient en le réécrivant pendant chaque GET). Lecture locale sans réseau ni IA, une page par source
    au plus, une signature par source quand rien n'a changé ; une fois par minute au plus (horloge en mémoire : rien n'est écrit pour la
    cadence). Le passage complet (stockage, 40 pages par source) reste ``livrables_travaux5689``, toutes les 10 minutes."""
    now_ts=time.time() if now_ts is None else now_ts
    cle=str(desk.c.get('state_dir',''))
    if now_ts-_REGISTRE_VU.get(cle,0)<REGISTRE_SECONDES:
        return False
    _REGISTRE_VU[cle]=now_ts
    try:
        from . import livrables5689
        return livrables5689.synchroniser(desk)
    except Exception:   # une source illisible n'arrête jamais la boucle des automatismes ; l'affichage lit le dernier état, signalé comme ancien
        if desk.db.in_transaction:desk.db.rollback()
        return False


def _automation_tick_5642(desk):
    if desk.settings('missions567:pause', False):
        return
    from . import economie569   # 5.6.9 : contrôles périodiques espacés en régime économe
    from .arret5643 import global_paused
    scheduled_pause=global_paused(desk)   # 5.6.89 : pendant une plage, seul ce qui se passe de l'IA tourne ; les passages manqués ne sont pas rejoués
    cfg=desk.c.get('automation',{});now_ts=datetime.now(timezone.utc).timestamp()
    try:
        if not scheduled_pause:economie569.resume_deferred(desk)   # 5.6.11 : travaux différés par le quota, repris à leur échéance
    except Exception:pass
    try:
        from .reception567 import purge   # 5.6.11 : conservation des messages d'accueil appliquée chaque jour, pas seulement à l'ouverture de la liste
        purge(desk)
    except Exception:pass
    try:   # 5.6.14 (N07) : relecture périodique des statuts et paiements Invoice Ninja (lecture seule)
        ninja=desk.c.get('invoice_ninja',{})
        if ninja.get('enabled') and ninja.get('api_token_file') and now_ts-desk.settings('auto:ninja_sync5614',0)>=economie569.interval(desk,'index_all',int(ninja.get('sync_interval_minutes',120)))*60:
            desk.setting('auto:ninja_sync5614',now_ts)
            from .facturation5614 import pull
            pull(desk)
    except Exception:pass
    if scheduled_pause:
        return _tick_sans_ia(desk,cfg,now_ts)
    schedules=[('health','health_interval_minutes',30),('sync','sync_interval_minutes',30),
      ('reconcile_inbox','reconcile_interval_minutes',15),
      ('classify_portfolio','portfolio_interval_minutes',360),
      ('index_all','index_interval_minutes',360)]
    workflow=desk.c.get('nextcloud_workflow') or {}
    if workflow.get('enabled'):
        schedules.append(('sync_caldav_tasks','nextcloud_tasks_interval_minutes',15))
    from . import cadence5662   # 5.6.62 : repos après la fin du précédent ; contre-pression si la file est chargée
    for job,key,default in schedules:
        setting_key='nextcloud_tasks_enabled' if job=='sync_caldav_tasks' else job+'_enabled'
        if not desk.settings('automation:'+setting_key,cfg.get(setting_key,True)):continue
        if job in ('reconcile_inbox','classify_portfolio'):
            from . import autonomy480
            if not autonomy480.allows(desk,'classement','agir'):continue
        last=desk.settings('auto:'+job,0)
        every=economie569.interval(desk,job,int(cfg.get(key,default)))
        from .charge5693 import intervalle_minutes   # 5.6.93 : fréquence de surveillance (relevé des correspondants, santé, classement)
        every=intervalle_minutes(desk,job,every)
        if now_ts-last>=every*60 and cadence5662.allow(desk,job,every,now_ts):
            # Reconciliation and portfolio refresh are background hygiene. They
            # must never overtake a draft or a question explicitly requested by
            # the lawyer.
            priority=(60 if job in ('reconcile_inbox','classify_portfolio') else
                      50 if job=='sync_caldav_tasks' else None)
            desk.enqueue(job,priority=priority);desk.setting('auto:'+job,now_ts)
    try:   # 5.6.132 (lot FI) : une pièce à la fois, lue par l'IA locale quand la file est vide
        from .fiches132 import tick as _fiches132
        _fiches132(desk)
    except Exception:   # noqa: BLE001 — jamais bloquant ; repris au passage suivant
        if desk.db.in_transaction:desk.db.rollback()
    try:   # 5.6.122 (lot MT6) : une fois par jour, les nouveaux modèles du dossier du cabinet (si l'avocat l'a demandé)
        from .dossier_modeles56122 import planifier as _modeles56122
        _modeles56122(desk, now_ts)
    except Exception:   # noqa: BLE001 — la planification des autres travaux continue
        pass
    try:   # 5.6.67 (point 5) : une fois par jour, corrections récurrentes et mesure des documents (sans appel au modèle)
        last=desk.settings('auto:apprentissage5667',0)
        if now_ts-last>=86400 and cadence5662.allow(desk,'apprentissage5667',1440,now_ts):
            desk.enqueue('apprentissage5667',priority=70);desk.setting('auto:apprentissage5667',now_ts)
    except Stop:pass
    proactive=desk.c.get('proactive',{})
    if desk.settings('automation:proactive_enabled',proactive.get('enabled',True)):
        minutes=economie569.interval(desk,'monitor_all',max(5,int(proactive.get('monitor_interval_minutes',30))))
        from .surveillance5671 import round_minutes
        minutes=round_minutes(desk,minutes)   # 5.6.71 : 6 h au moins quand la veille des documents tourne
        from .charge5693 import intervalle_minutes as _freq5693
        minutes=_freq5693(desk,'monitor_all',minutes)   # 5.6.93
        last=desk.settings('auto:monitor_all',0)
        if now_ts-last>=minutes*60 and cadence5662.allow(desk,'monitor_all',minutes,now_ts):
            desk.enqueue('monitor_all');desk.setting('auto:monitor_all',now_ts)
        if desk.settings('automation:daily_dashboard_enabled',proactive.get('daily_dashboard_enabled',True)):
            try:local=datetime.now(ZoneInfo(proactive.get('timezone') or juridiction56120.fuseau(desk)))
            except ZoneInfoNotFoundError:local=datetime.now(timezone.utc)
            day=local.date().isoformat();hour=max(0,min(int(proactive.get('daily_dashboard_hour',7)),23))
            if local.hour>=hour and desk.settings('auto:daily_dashboard_day','')!=day:
                desk.enqueue('build_daily_dashboard');desk.setting('auto:daily_dashboard_day',day)
    autonomy=desk.c.get('autonomy',{})
    orchestrator=desk.c.get('orchestrator',{})
    if desk.settings('automation:orchestrator_enabled',orchestrator.get('enabled',False)):
        minutes=max(5,int(orchestrator.get('mail_monitor_interval_minutes',5)))
        last=desk.settings('auto:orchestrator_mail_sweep',0)
        if now_ts-last>=minutes*60 and cadence5662.allow(desk,'orchestrator_mail_sweep',minutes,now_ts):
            desk.enqueue('orchestrator_mail_sweep',priority=40)
            desk.setting('auto:orchestrator_mail_sweep',now_ts)
    elif desk.settings('automation:autonomy_enabled',autonomy.get('enabled',False)):
        minutes=max(5,int(autonomy.get('mail_monitor_interval_minutes',5)))
        last=desk.settings('auto:autonomy_mail_sweep',0)
        if now_ts-last>=minutes*60 and cadence5662.allow(desk,'autonomy_mail_sweep',minutes,now_ts):
            desk.enqueue('autonomy_mail_sweep',priority=40)
            desk.setting('auto:autonomy_mail_sweep',now_ts)
    try:   # 5.6.127 (lot WA, voie 2) : médias WhatsApp Business reçus, téléchargés avant l'expiration de leur identifiant (7 jours)
        from . import whatsapp_business56127
        whatsapp_business56127.telecharger_en_attente(desk)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.127 (lot MC) : absence installée sur le serveur et terminée → bloc retiré du script Sieve
        from . import sieve56127
        sieve56127.fin_automatique(desk)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.127 (lot RP) : moteur local sans appel depuis N minutes → veille (si l'administrateur l'a coché)
        from . import repartiteur56127
        repartiteur56127.surveiller(desk)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.126 (lot RN) : revue nocturne des dossiers, une fois par nuit
        from . import revue_nuit56126
        revue_nuit56126.schedule(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.71 : réponses « sans dossier » (courriels qui appellent une réponse, dossier non confirmé), toutes les 10 minutes
        from . import reponses5671
        reponses5671.schedule(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.89 : registre des livrables comparé au stockage, toutes les 10 minutes (empreintes hors de l'affichage)
        from . import livrables_travaux5689
        livrables_travaux5689.schedule(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.93 : opérations de livrables rapprochées de leur travail, une seule fois, sans réveiller une annulation
        if not desk.settings('operations5693:migre', False):
            from . import operations5693
            operations5693.migrer(desk, appliquer=True)
            desk.setting('operations5693:migre', True)
    except Exception:pass   # une reprise impossible n'arrête jamais la boucle des automatismes
    try:   # 5.6.89 : classement des documents repris une seule fois : additif, répétable, sans lecture du stockage ni effet externe
        if not desk.settings('contentieux5689:migre', False):
            from . import contentieux_pieces5689
            if not contentieux_pieces5689.migrer(desk).get('echecs'):
                desk.setting('contentieux5689:migre', True)
    except Exception:pass   # une reprise impossible n'arrête jamais la boucle des automatismes
    try:   # 5.6.87 : notes internes de l'agent rangées dans leur dossier, toutes les 15 minutes
        from . import notes5666
        notes5666.schedule(desk,now_ts)
    except Exception:pass   # une messagerie injoignable n'arrête jamais la boucle des automatismes
    try:   # 5.6.88 : facturation électronique, relevé en lecture seule (factures reçues, statuts, comptes rendus), si une plateforme est configurée
        from . import efacture5688
        efacture5688.schedule(desk,now_ts)
    except Exception:pass   # une plateforme injoignable n'arrête jamais la boucle des automatismes
    try:   # 5.6.97 (lot gmail) : relève Gmail en lecture seule (sans IA), si le fournisseur est activé et une boîte connectée
        from . import gmail5697
        gmail5697.schedule(desk,now_ts)
    except Exception:pass   # Google injoignable n'arrête jamais la boucle des automatismes
    try:   # 5.6.76 : prospects repérés dans les courriels (modèle local, propositions), toutes les 15 minutes
        from . import crm5676
        crm5676.schedule(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.88 : veille des sociétés (un passage par jour au plus, sans modèle) ; mentions dans les tâches ; rétention de la mémoire proposée
        from . import crm5688,memoire5688,notes5688
        crm5688.schedule(desk,now_ts)
        notes5688.scanner_taches(desk,now_ts)
        memoire5688.entretien(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.113 (lot 8) : notes d'Aujourd'hui — reçus expirés purgés, dossiers de pièces orphelins retirés (une fois par heure au plus)
        from . import notes56113
        notes56113.entretien(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.99 : répertoires de dépôt (« 09 - Scanner ») : travaux automatiques écartés, demandes en échec annulées (choix du cabinet)
        from . import bruit5668
        bruit5668.ecarter_depots(desk)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.100 (lot D) : résultats lisibles de l'IA projetés par dossier (livrables prêts, fiches, rappels), toutes les 10 minutes
        from . import resultats56100
        resultats56100.entretien(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    try:   # 5.6.102 (lot K) : réponses aux devis (accord du client, modèle local) et plans de préparation à faire avancer, toutes les 10 minutes
        from . import accord56102
        accord56102.schedule(desk,now_ts)
    except Exception:pass   # une source illisible n'arrête jamais la boucle des automatismes
    pilot=desk.c.get('cabinet_pilotage',{})
    if desk.settings('automation:cabinet_pilotage_enabled',pilot.get('enabled',True)):
        minutes=economie569.interval(desk,'refresh_cabinet_pilotage',max(5,int(pilot.get('refresh_interval_minutes',30))))
        from .charge5693 import intervalle_minutes as _pilot5693
        minutes=_pilot5693(desk,'refresh_cabinet_pilotage',minutes)   # 5.6.93
        last=desk.settings('auto:refresh_cabinet_pilotage',0)
        if now_ts-last>=minutes*60 and cadence5662.allow(desk,'refresh_cabinet_pilotage',minutes,now_ts):
            desk.enqueue('refresh_cabinet_pilotage',priority=65)
            desk.setting('auto:refresh_cabinet_pilotage',now_ts)
        test_minutes=economie569.interval(desk,'run_continuous_business_tests',max(15,int(pilot.get('continuous_tests_interval_minutes',60))))
        last_test=desk.settings('auto:run_continuous_business_tests',0)
        from .activite5671 import integrity_due
        if integrity_due(now_ts,last_test) and cadence5662.allow(desk,'run_continuous_business_tests',test_minutes,now_ts):   # 5.6.71 : une fois par nuit
            desk.enqueue('run_continuous_business_tests',priority=90)
            desk.setting('auto:run_continuous_business_tests',now_ts)
    from .proactive34 import schedule
    schedule(desk)
    production=desk.c.get('production',{})
    if desk.settings('automation:production_enabled',production.get('enabled',True)):
        minutes=economie569.interval(desk,'production_cycle391',max(5,int(production.get('interval_minutes',5))))
        from .charge5693 import intervalle_minutes as _freq5693
        minutes=_freq5693(desk,'production_cycle391',minutes)   # 5.6.93
        last=desk.settings('auto:production_cycle391',0)
        if now_ts-last>=minutes*60 and cadence5662.allow(desk,'production_cycle391',minutes,now_ts):
            desk.enqueue('production_cycle391',{'limit':int(production.get('batch_size',20))},priority=35)
            desk.setting('auto:production_cycle391',now_ts)
        day=datetime.now(timezone.utc).date().isoformat()
        if desk.settings('auto:metrics420_day','')!=day:
            desk.enqueue('snapshot_metrics420',{'days':int(production.get('useful_metrics_days',30))},priority=90)
            desk.setting('auto:metrics420_day',day)


def _tick_sans_ia(desk,cfg,now_ts):
    """5.6.89 : pendant une plage programmée : contrôle de santé (sans inférence) et relevé en lecture seule de la facturation électronique."""
    from . import cadence5662,economie569
    every=economie569.interval(desk,'health',int(cfg.get('health_interval_minutes',30)))
    if desk.settings('automation:health_enabled',cfg.get('health_enabled',True)) and now_ts-desk.settings('auto:health',0)>=every*60 and cadence5662.allow(desk,'health',every,now_ts):
        desk.enqueue('health');desk.setting('auto:health',now_ts)
    try:
        from . import efacture5688
        efacture5688.schedule(desk,now_ts)
    except Exception:pass   # une plateforme injoignable n'arrête jamais la boucle des automatismes
    try:   # 5.6.97 (lot gmail) : relève Gmail en lecture seule (sans IA), si le fournisseur est activé et une boîte connectée
        from . import gmail5697
        gmail5697.schedule(desk,now_ts)
    except Exception:pass   # Google injoignable n'arrête jamais la boucle des automatismes


def perform(desk,kind,args):
    if kind=='health':return health(desk)
    if kind=='daily_digest':return daily_digest(desk)
    if kind=='automation_setting':
        key=args.get('key','')
        if key not in ('health_enabled','sync_enabled','index_all_enabled','daily_digest_enabled',
                       'reconcile_inbox_enabled','classify_portfolio_enabled','nextcloud_tasks_enabled',
                       'proactive_enabled','daily_dashboard_enabled','autonomy_enabled',
                       'automatic_document_previews_enabled','document_control_enabled',
                       'automatic_mail_drafts_enabled','automatic_legal_projects_enabled',
                       'automatic_internal_files_enabled','production_enabled','mail_projects_to_complete_enabled',
                       'diligence_proposals_enabled','billing_proposals_enabled'):
            if key not in ('orchestrator_enabled','opinion_projects_enabled','cabinet_pilotage_enabled',
                           'preparation34_enabled'):
                raise Stop('automatisme_invalide')
        value=args.get('value')=='yes'
        if key in ('proactive_enabled','daily_dashboard_enabled'):
            desk.c.setdefault('proactive',{})[key.removesuffix('_enabled')+'_enabled' if key=='daily_dashboard_enabled' else 'enabled']=value
            desk.setting('automation:'+key,value)
        elif key in ('autonomy_enabled','automatic_document_previews_enabled',
                     'automatic_mail_drafts_enabled','automatic_legal_projects_enabled','mail_projects_to_complete_enabled',
                     'automatic_internal_files_enabled',
                     'document_control_enabled','diligence_proposals_enabled','billing_proposals_enabled'):
            desk.setting('automation:'+key,value)
        elif key in ('orchestrator_enabled','opinion_projects_enabled','cabinet_pilotage_enabled'):
            desk.setting('automation:'+key,value)
        else:desk.setting('automation:'+key,value)
        desk.audit('automatisme_modifie',{'key':key,'enabled':value})
        return {'automatisme':key,'active':value}
    raise Stop('action_inconnue')

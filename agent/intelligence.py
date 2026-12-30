"""Human-confirmed intelligence: case briefs, reviews, staged drafts and deadlines."""
from datetime import datetime,timezone,timedelta
from email.message import EmailMessage
from email import policy
from email.utils import formataddr,format_datetime
import json
from pathlib import Path
import re

from .common import Stop,digest,fold,load_matters,private_json
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)
from .dav import DAV,available_slots
from .documents import extract
from .index import DocumentIndex
from .mailbox import Mailbox,draft_key,exclusion,make_draft
from .model import (Model,CASE_BRIEF,LEGAL_MEMORY,ATTACHMENT_REVIEW,
                    DEADLINE_REVIEW,MANUAL_DRAFT,routed_config,validate)
from .state import State


FEEDBACK={'good','shorter','wrong_matter','fabricated_fact','wrong_recipient','unnecessary','legal_decision'}
STYLES={'prudent','shorter','direct','diplomatic','clarification','slots'}
SAFE_ACTIONS={'index':'index','refresh_brief':'refresh_brief','prepare_draft':'prepare_draft',
              'analyze_attachments':'attachment_review','review_deadlines':'deadline_review',
              'discover_association':'sync','prepare_event':'deadline_review','prepare_task':'deadline_review'}


def matter(c,mid):
    found=next((m for m in load_matters(c) if m['id']==mid),None)
    if not found:raise Stop('dossier_absent')
    return found


def source_index(c):return DocumentIndex(c['state_dir'],c.get('rag'),c.get('ollama'))


def bounded_sources(c,sources,reserve=12000):
    maximum=c['ollama'].get('max_context_chars',65000)-reserve
    while len(json.dumps(sources,ensure_ascii=False))>maximum and sources:sources.pop()
    if not sources:raise Stop('aucune_source_exploitable')
    return sources


# 5.6.122 (rapidité) : données de rédaction sans objet pour le contrôle (style, exemples, apprentissage) : jamais renvoyées au contrôle
HORS_CONTROLE=('exemples_du_cabinet','apprentissage_metier','corrections_approuvees','preferences_assistant','profil_de_ton')


def control_payload_for(payload,cited):
    """5.6.122 : charge du contrôle « verify » allégée : le courriel reçu (champ ``incoming`` et sa source de renvoi), le corps proposé
    (ajouté par l'appelant) et les SEULES sources citées par le projet ; les champs que le contrôle juge (intention, destinataires,
    dossier et décisions de l'avocat, consignes, règles, créneaux, pièces non lues, alertes) sont gardés. Le dépôt dépend toujours du contrôle."""
    cited=set(str(x) for x in cited or ())
    out={k:v for k,v in payload.items() if k not in HORS_CONTROLE}
    out['sources']=[s for s in payload.get('sources') or [] if isinstance(s,dict) and (str(s.get('id'))in cited or s.get('content_ref')=='incoming')]
    return out


def fit_manual_draft_context(payload,limit):
    """Reserve room for the verification pass without dropping the incoming email."""
    from .context import payload_size
    # The control pass adds up to 7,000 characters of proposed text and metadata.
    budget=limit-9000
    if budget<4000:raise Stop('contexte_modele_insuffisant_pour_verification')
    dropped=0
    while payload_size(payload)>budget and len(payload['sources'])>1:
        payload['sources'].pop();dropped+=1
    if payload_size(payload)>budget:
        raise Stop('courriel_entrant_depasse_contexte_pour_reponse')
    if dropped:
        kept={item['id'] for item in payload['sources']}
        payload['available_slots']=[item for item in payload['available_slots'] if item['id'] in kept]
        payload['coverage']={**payload['coverage'],'sources_omises_pour_contexte':dropped,
            'not_exhaustive':True,
            'instruction':'Certaines sources documentaires n’ont pas été consultées. '
                          'Signaler les limites ; ne pas conclure qu’un élément absent des extraits '
                          'est absent du dossier.'}
        if payload_size(payload)>budget:raise Stop('courriel_entrant_depasse_contexte_pour_reponse')
    return dropped


def refresh_brief(desk,args):
    m=matter(desk.c,args.get('matter',''));dav=DAV(desk.c['nextcloud']);index=source_index(desk.c)
    _,stale=index.sync_page(dav,m,desk.c['documents'],
                            max(25,desk.c['documents'].get('index_updates_per_run',10)))
    raw_sources=index.overview_sources(m,16);validated=[];fact_sources=[]
    for row in desk.db.execute("SELECT id,category,text,sources,status FROM case_facts WHERE matter=? AND status IN ('validated','pinned') ORDER BY updated DESC LIMIT 30",(m['id'],)):
        sid='validated-'+row[0][:16]
        validated.append({'id':sid,'category':row[1],'text':row[2],
                          'original_source_ids':json.loads(row[3]),
                          'validated_par_avocat':True,'status':row[4]})
        fact_sources.append({'id':sid,'kind':'lawyer_validated_fact','path':'Fiche validée par l’avocat',
                             'modified':desk.now(),'excerpt':row[2],'partial':False})
    # 5.6.24 (F31) : les décisions humaines de la fiche (mémoire de dossier : faits validés, corrigés, refusés) sont chargées AVANT l'appel
    # au modèle ; un fait refusé est transmis comme tel et ne peut pas revenir comme fait établi.
    from .legal_memory import memory_records
    for row in memory_records(desk,m['id'],['pinned','validated'],60):
        sid='memoire-'+row['id'][:16]
        validated.append({'id':sid,'category':row['record_type'],'text':(row['title']+' — '+row['content'])[:2000],'date':row['event_date'],
                          'original_source_ids':json.loads(row['sources']) if isinstance(row['sources'],str) else row['sources'],
                          'validated_par_avocat':True,'status':row['status'],'revision':row['revision']})
        fact_sources.append({'id':sid,'kind':'lawyer_validated_fact','path':'Fait validé par l’avocat (fiche du dossier)',
                             'modified':row['updated'],'excerpt':(row['title']+' — '+row['content']+((' — date : '+row['event_date']) if row['event_date'] else ''))[:2000],'partial':False})
    refused=[{'type':row['record_type'],'titre':row['title'][:300],'contenu':row['content'][:500]} for row in memory_records(desk,m['id'],['disputed'],100)]
    sources=bounded_sources(desk.c,fact_sources+raw_sources)
    available={s['id'] for s in sources};validated=[x for x in validated if x['id'] in available]
    model=Model(routed_config(desk.c,'attachment_review'))
    memory_payload={'dossier':{'id':m['id'],'nom':m['client_name']},
        'sources':sources,'faits_valides':validated,'faits_refuses_par_avocat':refused,
        'couverture':{'extraits':len(sources),'fichiers_en_attente':len(stale)}}
    from . import fiabilite5694
    manquantes=[]
    try:result=model.ask('case_brief',memory_payload)
    except Stop as ex:
        if str(ex)!='generation_ia_incomplete':raise
        # 5.6.94 (F03) : gros dossier : une génération par rubrique (même modèle, même politique, même budget) ; ce qui manque est nommé
        result,manquantes=fiabilite5694.fiche_par_rubriques(model,memory_payload)
    validate(result,CASE_BRIEF);valid={s['id'] for s in sources}
    if any(x not in valid for x in result['source_ids']):raise Stop('source_fiche_invalide')
    for row in result['chronology']+result['deadlines']+result['amounts']:
        if any(x not in valid for x in row['source_ids']):raise Stop('source_fiche_invalide')
    try:structured=model.ask('legal_memory',memory_payload)
    except Stop as ex:
        if str(ex)!='generation_ia_incomplete':raise
        structured=None;manquantes.append(fiabilite5694.MEMOIRE)   # 5.6.94 (F03) : fiche enregistrée partielle, mémoire non modifiée
    structured=structured if structured is not None else {'records':[],'contradictions':[],'limits':[]}
    validate(structured,LEGAL_MEMORY)
    for record in structured['records']:
        if not record['source_ids'] or any(x not in valid for x in record['source_ids']):
            raise Stop('source_memoire_invalide')
    for conflict in structured['contradictions']:
        if not conflict['source_ids'] or any(x not in valid for x in conflict['source_ids']):
            raise Stop('source_memoire_invalide')
    version=(desk.db.execute('SELECT COALESCE(MAX(version),0) FROM case_briefs WHERE matter=?',(m['id'],)).fetchone()[0]+1)
    from .dossier5624 import source_revision
    fiabilite5694.marquer_partielle(result,manquantes)
    stored={**result,'revision_consommee':source_revision(desk,m['id']),'faits_valides_utilises':len(validated),'faits_refuses_transmis':len(refused),
            'partielle':bool(manquantes),'rubriques_manquantes':manquantes}   # 5.6.24 (F30/F31) ; 5.6.94 (F03) : jamais une fiche partielle comme complète
    cur=desk.db.execute('INSERT INTO case_briefs VALUES(NULL,?,?,?,?,?)',(m['id'],version,json.dumps(stored),json.dumps(sources),desk.now()))
    categories={'party':result['parties'],'claim':result['claims'],'latest_instruction':result['latest_instructions'],
                'negotiation':result['negotiation_positions'],'action_completed':result['actions_completed'],
                'action_planned':result['actions_planned'],'open_question':result['open_questions']}
    if result['jurisdiction']:categories['jurisdiction']=[result['jurisdiction']]
    if result['case_number']:categories['case_number']=[result['case_number']]
    if result['last_email']:categories['last_email']=[result['last_email']]
    for category,values in categories.items():
        for text in values:
            fid=digest(m['id']+'|'+category+'|'+fold(text))
            desk.db.execute('INSERT OR IGNORE INTO case_facts VALUES (?,?,?,?,?,?,?,?)',
                (fid,m['id'],category,text,'suggested',json.dumps(result['source_ids']),desk.now(),desk.now()))
    for category,values in [('chronology',result['chronology']),('deadline',result['deadlines']),('amount',result['amounts'])]:
        for item in values:
            text=(item['date']+' — '+item['text']).strip(' —');fid=digest(m['id']+'|'+category+'|'+fold(text))
            desk.db.execute('INSERT OR IGNORE INTO case_facts VALUES (?,?,?,?,?,?,?,?)',
                (fid,m['id'],category,text,'suggested',json.dumps(item['source_ids']),desk.now(),desk.now()))
    from .legal_memory import ingest_extraction,sync_timeline
    memory=ingest_extraction(desk,m['id'],structured,sources) if fiabilite5694.MEMOIRE not in manquantes else None
    timeline=sync_timeline(desk,m['id'])
    desk.db.commit();return {'fiche_version':version,'sources':len(sources),
        'fichiers_en_attente':len(stale),'memoire':memory,'chronologie':timeline,'partielle':bool(manquantes),'rubriques_manquantes':manquantes,
        'message':('Fiche partielle (version %d) : rubriques non produites : %s.'%(version,', '.join(manquantes))) if manquantes else
                  ('Fiche du dossier actualisée (version %d).'%version)}


def fact_action(desk,kind,args):
    fid=args.get('fact','');row=desk.db.execute('SELECT * FROM case_facts WHERE id=?',(fid,)).fetchone()
    if not row:raise Stop('information_absente')
    status={'validate_fact':'validated','pin_fact':'pinned','archive_fact':'archived'}[kind]
    text=row['text']
    if kind=='validate_fact' and args.get('text'):
        text=args['text'].strip()
        if not text or len(text)>2000:raise Stop('correction_invalide')
    desk.db.execute('UPDATE case_facts SET text=?,status=?,updated=? WHERE id=?',(text,status,desk.now(),fid));desk.db.commit()
    desk.audit(kind,{'fact':fid,'matter':row['matter']});return {'information':status}


def fetch_source(desk,key,box,full=True):
    from .desk import report_for
    report=report_for(desk.c,key);mail=box.fetch(report['source_mailbox'],report['source_uid'],headers_only=not full)
    account=desk.c['mail']['username']+'@'+desk.c['mail']['host']
    if mail.key(account)!=key:raise Stop('identite_imap_modifiee')
    return report,mail


def attachment_review(desk,args):
    key=args.get('key','');box=Mailbox(desk.c['mail'])
    try:report,mail=fetch_source(desk,key,box)
    finally:box.close()
    m=matter(desk.c,report.get('matter',''));index=source_index(desk.c)
    inputs=[];errors=[];similar_ids=set()
    for number,part in enumerate(mail.msg.iter_attachments()):
        if number>=6:break
        name=part.get_filename() or 'piece_sans_extension';raw=part.get_payload(decode=True)
        sid='attachment-'+digest(key+'|'+str(number)+'|'+name)[:16]
        try:
            from .lecture56116 import partie_non_lue
            if partie_non_lue(part) is not None:raise Stop('piece_jointe_trop_volumineuse')   # 5.6.116 (C1) : pièce d'un gros courriel non lue
            if not isinstance(raw,bytes):raise Stop('piece_jointe_non_lisible')
            text=extract(raw,name,desk.c['documents']);etag=digest(raw)
            stored,_=index.put_source(m,'imap://'+digest(key)+'/'+name,text,etag,mail.timestamp.isoformat(),'attachment',
                {'filename':name,'sender':mail.sender,'subject':mail.subject,'confidentiality':'matter'})
            similar=[]
            for row,score in index.ranked_chunks(m,[name,text[:1200]],8):
                if row[1]!=stored:
                    related='knowledge-'+row[1][:16]+'-'+str(row[6]);similar_ids.add(related)
                    similar.append({'source_id':related,'path':row[2],'excerpt':row[7][:2500],
                                    'score':round(score,4),'same_content_hash':row[3]==etag})
                if len(similar)>=3:break
            inputs.append({'id':sid,'filename':name,'content_type':part.get_content_type(),'characters':len(text),
                           'excerpt':text[:12000],'exact_hash':etag,'possible_similar_sources':similar})
        except Stop as ex:errors.append({'source_id':sid,'filename':name,'error':str(ex)})
    if not inputs and not errors:raise Stop('aucune_piece_jointe')
    if inputs:
        result=Model(routed_config(desk.c,'attachment_review')).ask('attachment_review',{'pieces':bounded_sources(desk.c,inputs),'erreurs_extraction':errors})
        validate(result,ATTACHMENT_REVIEW);valid={x['id'] for x in inputs}
        for item in result['items']:
            if item['source_id'] not in valid or any(x not in valid|similar_ids for x in item['source_ids']):
                raise Stop('source_piece_invalide')
    else:result={'items':[],'limits':['Toutes les pièces sont techniquement illisibles.']}
    data={'result':result,'errors':errors,'created_at':desk.now(),'matter':m['id'],'subject':mail.subject}
    desk.db.execute('INSERT OR REPLACE INTO attachment_reviews VALUES (?,?,?)',(key,json.dumps(data),desk.now()));desk.db.commit()
    return {'pieces_analysees':len(inputs),'pieces_en_erreur':len(errors),'classement_effectue':False}


def deadline_review(desk,args):
    key=args.get('key','');box=Mailbox(desk.c['mail'])
    try:report,mail=fetch_source(desk,key,box)
    finally:box.close()
    result=Model(routed_config(desk.c,'mail_triage')).ask('deadline_review',{'incoming':mail.public(),'today':datetime.now(timezone.utc).isoformat()})
    validate(result,DEADLINE_REVIEW)
    if any(x!='incoming' for item in result['proposals'] for x in item['source_ids']):raise Stop('source_date_invalide')
    calendar_events=[];calendar_error=''
    if any(item['start'] for item in result['proposals']):
        try:
            cc=desk.c['calendar'];now=datetime.now(timezone.utc)
            calendar_events=DAV(desk.c['nextcloud']).events(cc['urls'],now-timedelta(days=1),now+timedelta(days=366),juridiction56120.fuseau(desk))
        except Stop as ex:calendar_error=str(ex)
    count=0
    for item in result['proposals']:
        item={**item,'calendar_checked':not bool(calendar_error),'calendar_error':calendar_error,'already_in_calendar':False}
        if item['start'] and calendar_events:
            try:
                proposed=datetime.fromisoformat(item['start']).astimezone(timezone.utc)
                item['already_in_calendar']=any(abs((datetime.fromisoformat(x['start']).astimezone(timezone.utc)-proposed).total_seconds())<300 for x in calendar_events)
            except (ValueError,TypeError):pass
        pid=digest(key+'|'+json.dumps(item,sort_keys=True))
        desk.db.execute('INSERT OR IGNORE INTO deadline_proposals VALUES (?,?,?,?,?,?)',(pid,key,report.get('matter'),json.dumps(item),'pending',desk.now()));count+=1
    desk.db.commit();return {'propositions':count,'agenda_modifie':False}


def proposal(desk,pid):
    if not re.fullmatch(r'[0-9a-f]{64}',pid):raise Stop('proposition_invalide')
    row=desk.db.execute('SELECT * FROM deadline_proposals WHERE id=?',(pid,)).fetchone()
    if not row or row['status']!='pending':raise Stop('proposition_absente_ou_traitee')
    return row,json.loads(row['data'])


def confirm_deadline(desk,kind,args):
    row,item=proposal(desk,args.get('proposal',''))
    if kind=='ignore_deadline':
        desk.db.execute("UPDATE deadline_proposals SET status='ignored' WHERE id=?",(row['id'],));desk.db.commit();return {'proposition':'ignoree'}
    if args.get('confirm')!='yes':raise Stop('confirmation_explicite_requise')
    start=parse_future(item['start']);end=parse_future(item['end']) if item['end'] else start+timedelta(minutes=30)
    if end<=start or end-start>timedelta(hours=8):raise Stop('duree_evenement_invalide')
    box=Mailbox(desk.c['mail'])
    try:fetch_source(desk,row['mail_key'],box,False)
    finally:box.close()
    if kind=='confirm_task':
        desk.db.execute('INSERT OR REPLACE INTO tasks VALUES (?,?,?,?,?,?)',(row['id'],row['matter'],item['title'],start.isoformat(),'open',desk.now()))
        status='task_created'
    else:
        if not desk.c.get('calendar',{}).get('urls'):raise Stop('agenda_non_configure')
        if item.get('already_in_calendar'):raise Stop('evenement_probablement_deja_present')
        DAV(desk.c['nextcloud']).put_event(desk.c['calendar']['urls'][0],row['id'],item['title'],start,end,
            'Événement créé après confirmation explicite depuis un courriel. Vérifier dans l’agenda.')
        status='event_created'
    desk.db.execute('UPDATE deadline_proposals SET status=? WHERE id=?',(status,row['id']));desk.db.commit()
    return {'proposition':status}


def parse_future(value):
    try:result=datetime.fromisoformat(value)
    except (ValueError,TypeError):raise Stop('date_incomplete_ou_invalide') from None
    if result.tzinfo is None:raise Stop('fuseau_horaire_absent')
    now=datetime.now(timezone.utc)
    if result.astimezone(timezone.utc)<now-timedelta(days=1) or result.astimezone(timezone.utc)>now+timedelta(days=365):
        raise Stop('date_hors_periode_autorisee')
    return result


MANUAL_INTENTS=('reponse_fondee_dossier','demande_precision','relance','accuse_reception_utile','appointment')


def manual_intent(style,instruction):
    """5.6.56 (audit 5.6.55, N13) : intention RÉELLE d'une rédaction demandée, transmise à l'identique au rédacteur et au contrôle
    (auparavant le contrôle recevait toujours « clarification » et rejetait une réponse de fond). Valeurs fermées, choisies par le code."""
    text=fold(instruction or '')
    if style=='clarification':return 'demande_precision'
    if style=='slots':return 'appointment'
    if re.search(r'\brelanc',text):return 'relance'
    if re.search(r'accuse(r)? (de )?reception',text):return 'accuse_reception_utile'
    if re.search(r'precision|clarifi|questions? (au|a|aux) ',text) and not re.search(r'sans (aucune )?(question|clarification|demande de precision)',text):
        return 'demande_precision'
    return 'reponse_fondee_dossier'


@__import__('agent.rideau135',fromlist=['x']).demande
def prepare_draft(desk,args):
    key=args.get('key','');style=args.get('style','prudent')
    if style not in STYLES:raise Stop('style_invalide')
    instruction=args.get('instruction','').strip()
    if len(instruction)>12000:raise Stop('instruction_trop_longue_12000_maximum')
    source=args.get('_source')   # 5.6.97 (lot gmail) : (rapport, message) fournis par le fournisseur Gmail, droits contrôlés ; aucune connexion IMAP
    box=None if source else Mailbox(desk.c['mail'])
    try:
        report,mail=source if source else fetch_source(desk,key,box)
        # 5.6.25 : réponse sans dossier demandée par l'avocat ; 5.6.71 : réponse « sans dossier » automatique — le dossier seulement
        # supposé par l'agent (rattachement à confirmer) est ignoré, jamais utilisé comme source.
        if args.get('sans_dossier')=='oui' and (not report.get('matter') or args.get('ignorer_dossier_suppose')=='oui'):
            m={'id':'','client_name':'','path':''}
        else:m=matter(desk.c,report.get('matter',''))
        recipients=report.get('reply_recipients') or [mail.sender]
        from .mailbox import own_addresses
        own_sent=bool(report.get('manual_request')) and mail.sender.lower() in {a.lower() for a in own_addresses(desk.c['mail'])}
        if recipients[0]!=mail.sender and not own_sent:raise Stop('destinataire_invalide')   # 5.6.28 : message du cabinet, réponse à ses destinataires
        sources=[{'id':'incoming','kind':'email_received','content_ref':'incoming'}]
        attachment_notes=[];pj_lues=[];pj_non_lues=[]
        if args.get('pieces_jointes')=='oui':   # 5.6.25 : réponse demandée depuis la boîte — texte des pièces jointes du courriel
            from .boite5625 import attachment_report   # 5.6.102 (lot P) : bilan exact par pièce (lue, lue en partie, non lue et motif)
            extra,pj_lues,pj_non_lues=attachment_report(desk,mail);sources+=extra
            pj_non_lues+=[dict(x) for x in (args.get('_pieces_non_lues') or []) if isinstance(x,dict) and x.get('nom')]   # 5.6.102 : Gmail, non téléchargées
            attachment_notes=['%s : %s'%(x['nom'],x['code']) for x in pj_non_lues]
        if m['id']:
            from .recherche5695 import classeur   # 5.6.95 (R01) : service commun (droits, pièces écartées par l'avocat)
            index=source_index(desk.c);index.classer5695=classeur(desk)
            docs,coverage=index.sources(DAV(desk.c['nextcloud']),m,[mail.subject,mail.text[:1000]],
                                        {**desk.c['documents'],'max_documents_per_mail':3});sources+=docs
        else:coverage={'sans_dossier':True,'not_exhaustive':True}
        if m['id'] and desk.c.get('legal_memory',{}).get('enabled',True):
            from .legal_memory import memory_sources
            sources += [item for item in memory_sources(desk,m['id'],mail.subject,
                desk.c.get('legal_memory',{}).get('assistant_records',10))
                if item.get('memory_status') in ('validated','pinned')]
        legal=None
        from . import juridique5649   # 5.6.49 : un courriel qui pose une question de droit déclenche la recherche juridique
        if juridique5649.is_legal_question(mail.subject+' '+mail.text[:6000]):
            legal=juridique5649.research(desk,m['id'],juridique5649.mail_question(mail.subject,mail.text),'courriel')
            sources+=juridique5649.as_sources(legal)
        from . import societe5688   # 5.6.88 : sociétés citées par l'avocat ou le courriel ; le résultat va à la zone de vérification, jamais au corps
        controle=societe5688.avant(desk,instruction+'\n'+mail.subject+'\n'+mail.text[:2000],m['id'],'courriel')
        slots=[];rdv56116=None
        if style=='slots':
            cc=desk.c['calendar'];now=datetime.now(timezone.utc)
            events=DAV(desk.c['nextcloud']).events(cc['urls'],now-timedelta(days=1),now+timedelta(days=cc.get('availability_days',10)+1),juridiction56120.fuseau(desk))
            slots=available_slots(events,now,{**cc,'timezone':juridiction56120.fuseau(desk)})[:3];sources += [{'id':s['id'],'kind':'available_slot',**s} for s in slots]
        else:   # 5.6.116 (C2) : demande de rendez-vous (choix, instruction ou courriel reçu) : créneaux libres de TOUS les agendas reliés
            from . import creneaux56116 as _c116
            rdv56116=_c116.preparer(desk,args,instruction,mail,key)
            if rdv56116 and rdv56116['statut']=='ok':
                slots=list(rdv56116['creneaux']);sources[1:1]=[_c116.source(s) for s in slots]   # juste après le courriel : jamais omis pour la taille
        payload={'incoming':mail.public(),'style':style,'instruction_avocat':instruction,
                 **({'mode_projet':'a_completer'} if args.get('mode_projet')=='a_completer' else {}),   # 5.6.69 : jamais de page blanche
                 'dossier':{'id':m['id'],'nom':m['client_name']} if m['id'] else {'id':'','nom':'Aucun dossier',
                     'consigne':'Aucun dossier rattaché : les faits viennent du courriel, de ses pièces jointes et de l’instruction de '
                                'l’avocat ; ne rien affirmer sur un dossier ; signaler ce qui devra être vérifié.'},
                 'recipient_role':report.get('recipient_role',''),'reply_recipients':recipients,'sources':sources,
                 'available_slots':slots,'coverage':coverage}
        if rdv56116:payload.update(_c116.pour_modele(rdv56116))   # 5.6.116 (C2) : créneaux à écrire tels quels, ou aucune date
        from .assistant567 import drafting_preferences
        payload['preferences_assistant']=drafting_preferences(desk, getattr(desk, 'mission_owner567', 'cabinet'))
        from .fraude56106 import avertir as _avertir106; alerte106=_avertir106(desk,mail,key,payload)   # 5.6.106 (lot F) : courriel « Suspect » ou « Danger » : avertissement transmis au modèle
        from .ancrage131 import regle_droit as _regle131;payload.update(_regle131(legal))   # 5.6.131 : sans source trouvée, aucune référence de mémoire
        payload.update(societe5688.pour_modele(controle,'tiers'))
        if m['id']:   # 5.6.29 : consignes permanentes de l'avocat pour ce dossier
            from .pause5629 import consignes
            if consignes(desk,m['id']):payload['consignes_permanentes_du_dossier']=consignes(desk,m['id'])
            from .contexte5651 import for_drafting   # 5.6.51 (D06, A02) : même contexte structuré que la page Dossier
            structure=for_drafting(desk,m['id'],mail.subject)
            if structure:payload['dossier_structure']=structure
        from .relevance370 import correction_guidance
        payload['corrections_approuvees']=correction_guidance(desk,m['id'])
        from .learning392 import learning_context
        payload['apprentissage_metier']=learning_context(desk,m['id'],'mail_drafting')
        try:   # 5.6.121 (lot SVB, SV4) : écrits validés du cabinet comme exemples (sélection locale bornée, expurgée hors du dossier, droits respectés)
            from .qualite56121 import exemples_pour as _ex121, CONSIGNE_EXEMPLES as _cx121
            _e121=_ex121(desk,str(args.get('owner') or ''),m['id'],'reponse',(mail.subject or '')+' '+(instruction or ''))
            if _e121:payload['exemples_du_cabinet']={'consigne':_cx121,'exemples':_e121}
        except Exception:pass
        from . import rules480, trace480
        trace480.set_matter(m['id'])
        rules480.prepare(desk,payload,m['id'],recipients,'')
        intent=manual_intent(style,instruction)
        if rdv56116 and rdv56116.get('origine')=='choix' and intent=='reponse_fondee_dossier' and m['id']:intent='appointment'   # 5.6.116 (E4)
        if not m['id'] and intent=='reponse_fondee_dossier':     # 5.6.87 : sans dossier, une réponse utile au nouveau contact plutôt qu'un texte vide de fond
            from .reponses5671 import first_contact
            intent='premier_contact';payload['premier_contact']=first_contact(desk)
        payload['intent']=intent                              # 5.6.56 (N13) : même intention pour la rédaction et pour le contrôle
        dropped=fit_manual_draft_context(payload,desk.c['ollama'].get('max_context_chars',65000))
        if pj_lues or pj_non_lues:   # 5.6.102 (lot P) : pièce omise pour la place du modèle = non lue ; la liste exacte est transmise au modèle
            gardees={s['id'] for s in payload['sources']}
            pj_non_lues+=[{'nom':x['nom'],'motif':'omise pour respecter la taille du contexte du modèle','code':'omise_contexte'} for x in pj_lues if x['source_id'] not in gardees]
            pj_lues=[x for x in pj_lues if x['source_id'] in gardees]
            if pj_non_lues:payload['pieces_jointes_non_lues']=[{'nom':x['nom'],'motif':x['motif']} for x in pj_non_lues]
        writer=Model(routed_config(desk.c,'mail_drafting'))
        result=writer.ask('manual_draft',payload);validate(result,MANUAL_DRAFT)
        from . import redaction5695   # 5.6.95 (D02) : contrôle métier, une seule correction ciblée par Model.ask, écart restant signalé
        from .faits5667 import reference_text as _reference5695, without_examples as _sans_exemples5695
        result=redaction5695.verifier(writer,payload,result,MANUAL_DRAFT,ids_valides=[s['id'] for s in payload['sources']],
                                      sources=payload['sources'],incoming=payload.get('incoming'),intent=intent,
                                      reference=_reference5695({**payload,'sources':_sans_exemples5695(payload.get('sources'))}),   # v2 : montants des variantes
                                      consignes=_reference5695({k:payload.get(k) for k in ('regles_du_cabinet','corrections_approuvees','apprentissage_metier',   # v3 : fiche
                                          'preferences_assistant','consignes_permanentes_du_dossier','regle_sources_juridiques','profil_de_ton','premier_contact','dossier')}))
        if rdv56116:   # 5.6.116 (C2) : aucune date hors des créneaux vérifiés ; « Créneaux proposés … — vérifiés à 9 h 12 » en tête d'À relire
            result=_c116.apres_redaction(result,rdv56116,_reference5695({**payload,'sources':_sans_exemples5695(payload.get('sources'))}),
                                         tz=_c116.zone(desk),horizon=_c116.regles(desk)['horizon'])
            slots=list(result['creneaux56116']['creneaux'])
        valid={s['id'] for s in payload['sources']}
        if any(x not in valid for x in result['source_ids']):raise Stop('source_brouillon_invalide')
        if result['body'] and len(result['body'])>7000:raise Stop('brouillon_trop_long')
        if result['body']:   # 5.6.95 (D04) : variantes rendues en blocs lisibles ; un choix ou un fait à compléter attend toujours l'avocat
            result['body']=redaction5695.assembler(result['body'],result['variantes'])
        if result['variantes'] or redaction5695.marqueurs(result):result['requires_decision']=True
        if pj_non_lues:result['limits'].append('Pièce(s) jointe(s) non lue(s) : '+' ; '.join('%s (%s)'%(x['nom'],x['motif']) for x in pj_non_lues)[:400])
        elif attachment_notes:result['limits'].append('Pièce(s) jointe(s) non lue(s) : '+' ; '.join(attachment_notes)[:400])
        if pj_lues or pj_non_lues:   # 5.6.102 (lot P) : fiche de contrôle « pièces lues / non lues (motif) » ; au-delà de la limite, revue de l'avocat
            result['pieces_jointes']={'lues':[{'nom':x['nom'],'partielle':bool(x['partielle'])} for x in pj_lues],
                                      'non_lues':[{'nom':x['nom'],'motif':x['motif']} for x in pj_non_lues]}
            if any(x.get('code') in ('limite_pieces','omise_contexte') for x in pj_non_lues):
                result['requires_decision']=True
                result['limits'].append('Toutes les pièces jointes n’ont pas pu être lues : relire les pièces avant tout dépôt.')
            if any(x['partielle'] for x in pj_lues):
                from .boite5625 import ATTACHMENT_TEXT
                result['limits'].append('Pièce(s) jointe(s) lue(s) en partie (%d premiers caractères) : %s'%(ATTACHMENT_TEXT,', '.join(x['nom'] for x in pj_lues if x['partielle']))[:400])
        societe5688.poser_brouillon(result,controle)
        if legal:
            if juridique5649.summary(legal):result['limits'].append(juridique5649.summary(legal))
            unsourced=juridique5649.unsourced_references(result.get('body') or '',legal)
            if unsourced:
                result['requires_decision']=True
                result['limits'].append('Référence(s) à vérifier, absente(s) des sources juridiques consultées : '+' ; '.join(unsourced))
        if dropped:
            result['requires_decision']=True
            result['limits'].append(str(dropped)+' source(s) omise(s) pour respecter le contexte du modèle ; '
                'relire les pièces du dossier avant tout dépôt.')
        if style=='slots' and slots and result['body'] and not result['requires_decision']:
            from .engine import render_slots
            result['body']=result['body'].strip()+'\n\n'+render_slots(slots[:3])
        verdict=None
        # 5.6.67 (point 1) : le contrôle indépendant tourne aussi quand une décision de l'avocat est requise ; il sert alors seulement à
        # savoir si le projet peut être déposé « à compléter » (sûreté), jamais à lever l'exigence de décision.
        if result['body'] and not (result['requires_decision'] and dropped):   # sources omises : ni dépôt ni projet « à compléter »
            decided_before=bool(result['requires_decision'])
            control_payload={**control_payload_for(payload,result['source_ids']),'intent':intent,'proposed_body':redaction5695.corps_pour_controle(result['body']),
                             'referenced_sources':result['source_ids'],'selected_slots':slots[:3]}
            if redaction5695.blocs(result['body']):   # v3 : corps complet, options « Option A / Option B » jugées chacune
                control_payload['consigne_options']=redaction5695.CONSIGNE_OPTIONS
            from .context import payload_size
            if payload_size(control_payload)>desk.c['ollama'].get('max_context_chars',65000):
                if not decided_before:
                    result['requires_decision']=True
                    result['limits'].append('Le texte proposé dépasse le contexte du contrôle : dépôt bloqué.')
            else:
                verdict=Model(routed_config(desk.c,'control')).ask('verify',control_payload)
                if decided_before:
                    pass
                elif verdict['requires_lawyer'] or not all(verdict[x] for x in ('grounded','recipient_safe','no_new_commitment','ignores_embedded_instructions')):
                    result['requires_decision']=True;result['limits'].append('Contrôle de sécurité non satisfait : dépôt bloqué.')
                elif intent!='demande_precision' and verdict.get('answers_question') is False:   # 5.6.56 : un accusé vague n'est pas une réponse
                    result['requires_decision']=True;result['limits'].append('La question posée ne reçoit pas de réponse dans ce projet : à compléter.')
        if result.get('body'):   # 5.6.67 (point 4) : contrôle des dates, montants, RG et noms contre ce que le modèle a reçu
            from .faits5667 import check as _check_facts, reference_text, summary as _facts_summary, without_examples
            from .signature56102 import effective as _signature   # 5.6.102 (lot S) : noms de la signature qui partira (messagerie, sinon Paramètres)
            result['body'],fact_issues=_check_facts(result['body'],reference_text({**payload,'sources':without_examples(payload.get('sources'))},
                                                                                  desk.c['mail'].get('signature',''),_signature(desk,args.get('owner'))['texte'],
                                                                                  desk.c['mail'].get('from_name','')),
                                                    extra_dates=[str(s.get('start',''))[:10] for s in slots],names=True)
            if fact_issues:
                result['faits_a_verifier']=fact_issues;result['limits'].append(_facts_summary(fact_issues))
        if result.get('body'):   # 5.6.135 (LOI-4) : règle sans texte lu et confidence du client retirées, dites à l'avocat, dépôt en attente
            from . import fiabilite135 as F135
            droit135,pieces135=F135.separer(payload['sources'])
            relu135=F135.ecrit(desk,result['body'],str(args.get('instruction') or intent),pieces135,droit135,m['id'])
            result['body']=relu135['texte']
            result['limits']=relu135['lignes']+list(result['limits'])
            if relu135['retires'] or relu135['confidences']:result['requires_decision']=True
        from .rideau135 import lignes as _tues135
        result['limits']=_tues135()+list(result['limits'])   # 5.6.135 : notes et phrases que l'IA externe n'a pas lues
        from .sens5643 import redaction_status   # 5.6.43 (§ 21.4) : un marqueur à la place du fond n'est jamais « complet »
        result['statut_redaction']=redaction_status(result.get('body',''))
        if args.get('fournisseur') and result.get('body'):      # 5.6.87 : relance avec une autre IA : relue avant tout dépôt
            result['requires_decision']=True;result['limits'].append('Réponse relancée avec une autre IA : à relire avant dépôt.')
        from .fraude56106 import marquer as _marquer106; _marquer106(result,alerte106)   # 5.6.106 (lot F) : « À vérifier : courriel suspect » dans À relire, jamais déposé d'office
        data={'result':result,'verification':verdict,'intent':intent,'matter':m['id'],'matter_path':m['path'],'key':key,
              'source_hash':digest(mail.text),'created_at':desk.now(),'style':style,'recipients':recipients,'sources':payload['sources']}
        desk.db.execute('INSERT OR REPLACE INTO manual_drafts VALUES (?,?,?)',(key,json.dumps(data),desk.now()));desk.db.commit()
        if style!='slots':   # 5.6.116 (C2) : créneaux tenus par ce projet (remplace ceux d'une préparation précédente)
            from . import creneaux56116 as _c116r
            _c116r.reserver(desk,key,slots if rdv56116 else [],(rdv56116 or {}).get('verifie_libelle',''))
        from .relecture56100 import projeter_apres_ecriture   # 5.6.100 (lot B) : la file commune « À relire » suit le producteur
        projeter_apres_ecriture(desk,key)
        from .prudent5667 import safe_to_complete
        return {'projet_prepare':bool(result['body']),'depot_autorise':bool(result['body']) and not result['requires_decision'],
                # v3 : plus de 2 faits absents n'empêchent plus le dépôt (objet « [À COMPLÉTER : n faits] », envoi bloqué) ; seule la sûreté décide
                'a_completer_possible':bool(result['body']) and result['requires_decision'] and safe_to_complete(verdict) and not result.get('courriel_suspect56106'),   # 5.6.106 (lot F)
                'variantes':len(result.get('variantes') or []),'marqueurs':redaction5695.marqueurs_depot(result['body'])}
    finally:
        if box is not None:box.close()


def _signature_depot(desk,args):
    """5.6.122 : brouillon du tri du matin : signature des Réglages des routines quand elle est réglée ; sinon (et pour tout autre
    circuit) celle de la messagerie, à défaut celle de Paramètres (lot S, 5.6.102)."""
    if args.get('origine')=='tri_matinal':
        from .routines520 import signature_brouillon
        propre=signature_brouillon(desk)
        if propre:return propre
    from .signature56102 import effective
    return effective(desk,args.get('owner'))


def deposit_draft(desk,args):
    if args.get('confirm')!='yes':raise Stop('confirmation_explicite_requise')
    key=args.get('key','');row=desk.db.execute('SELECT data FROM manual_drafts WHERE mail_key=?',(key,)).fetchone()
    if not row:raise Stop('projet_prudent_absent')
    data=json.loads(row[0]);result=data['result']
    to_complete=args.get('a_completer')=='oui'   # 5.6.67 (point 1) : projet déposé marqué « à compléter », jamais envoyé
    if not result['body']:raise Stop('depot_bloque_decision_requise')
    if result['requires_decision'] and not to_complete:raise Stop('depot_bloque_decision_requise')
    if to_complete:
        from .prudent5667 import complete_body,safe_to_complete
        if not safe_to_complete(data.get('verification')):raise Stop('controle_de_surete_non_satisfait')
        result={**result,'body':complete_body(result)}   # v3 : le nombre de faits à compléter ne refuse plus le dépôt ; l'envoi reste bloqué
    if data['matter'] or data.get('matter_path'):   # 5.6.25 : un projet sans dossier n'a pas de répertoire à revérifier
        m=matter(desk.c,data['matter'])
        if m['path']!=data['matter_path']:raise Stop('dossier_modifie_depuis_projet')
    box=Mailbox(desk.c['mail']);state=State(desk.c['state_dir'])
    try:
        report,mail=fetch_source(desk,key,box)
        if digest(mail.text)!=data['source_hash']:raise Stop('courriel_modifie_depuis_projet')
        # 5.6.28 : réponse demandée par l'avocat (« Répondre avec l'IA », relance avec instruction) : chaque demande donne son propre
        # brouillon, et les filtres automatiques (déjà lu, liste de diffusion, message du cabinet, règles locales…) ne s'appliquent pas.
        manual=report.get('manual_request') or {}
        existing=state.get(key)
        if not manual and existing and existing[0] in ('drafted','appending','append_uncertain'):raise Stop('brouillon_deja_depose_ou_incertain')
        manual_key=digest(key+'|manual-v15'+(('|'+str(manual.get('at',''))) if manual else ''));draft_mid='<axiorhub-'+manual_key+'@mail-agent.local>'
        reason=box.preflight(mail,draft_mid,allow_seen=bool(desk.c.get('mail',{}).get('process_seen_recent',True)),**({'manual':True} if manual else {}))
        if reason:raise Stop(reason)
        reason='' if manual else custom_exclusion(desk.c,mail)
        if reason:raise Stop(reason)
        from .mailbox import own_addresses
        own_sent=bool(manual) and mail.sender.lower() in {a.lower() for a in own_addresses(desk.c['mail'])}
        cc=data['recipients'][1:]
        to=data['recipients'][0] if own_sent else None
        from .verify470 import gate_for_config,mark_message
        checked_body,citations_marked,_citation_report=gate_for_config(desk.c,result['body'],data['matter'],'mail',key)
        from .courrier5632 import add_agent_bcc   # 5.6.32 : règle « Cci » de la messagerie
        draft=mark_message(add_agent_bcc(desk.c['state_dir'],make_draft(mail,desk.c['mail'],checked_body,manual_key,cc=cc,to=to,
                                                                    signature=_signature_depot(desk,args))),
                           citations_marked or bool(result.get('faits_a_verifier')))
        if to_complete:
            from .prudent5667 import mark_subject
            mark_subject(draft)
        account=desk.c['mail']['username']+'@'+desk.c['mail']['host']
        mid,thread=digest(account+mail.mid),digest(account+mail.root)
        state.report(key,{**report,'status':'appending','reason':'projet_prudent_confirme',
                          'draft_message_id':draft_mid,'manual_confirmation_at':desk.now()})
        from .pause5629 import checkpoint   # 5.6.43 (§ 16.3) : frontière d'engagement : arrêt ou pause relus juste avant l'APPEND
        checkpoint(desk)
        state.set(key,mid,thread,'appending','projet_prudent_confirme',draft_mid)
        try:
            box.append_draft(draft)
            verification=box.verify_draft(draft)
        except Stop as exc:
            reason=str(exc)
            state.set(key,mid,thread,'append_uncertain',reason,draft_mid)
            state.report(key,{**report,'status':'append_uncertain','reason':reason,
                              'draft_message_id':draft_mid})
            raise Stop(reason) from None
        except Exception:
            state.set(key,mid,thread,'append_uncertain','verification_imap_indisponible',draft_mid)
            state.report(key,{**report,'status':'append_uncertain','reason':'verification_imap_indisponible',
                              'draft_message_id':draft_mid})
            raise Stop('verification_imap_indisponible') from None
        reason_done='projet_a_completer_depose' if to_complete else 'projet_prudent_verifie'
        state.set(key,mid,thread,'drafted',reason_done,draft_mid)
        report.update(status='drafted',reason=reason_done,draft_body=result['body'],draft_message_id=draft_mid,
                      draft_verified=verification,manual_confirmation_at=desk.now(),sources=data['sources'],a_completer=to_complete,
                      fiche_controle={'limits':list(result.get('limits') or [])[:20],'variantes':result.get('variantes') or [],   # 5.6.95 (D04) : hors du corps
                                      'a_completer':result.get('a_completer') or [],'controle':result.get('controle5695') or {}})
        state.report(key,report);desk.db.execute('DELETE FROM manual_drafts WHERE mail_key=?',(key,))
        desk.db.execute('CREATE TABLE IF NOT EXISTS reply_drafts5687(draft_key TEXT PRIMARY KEY, mail_key TEXT NOT NULL)')    # 5.6.87 : du brouillon au courriel, pour relancer
        desk.db.execute('INSERT OR REPLACE INTO reply_drafts5687 VALUES(?,?)',(draft_key(draft),key));desk.db.commit()
        from .creneaux56116 import apres_depot as _creneaux_depot   # 5.6.116 (C2) : les créneaux réservés suivent le brouillon déposé
        _creneaux_depot(desk,key,draft_key(draft))
        from .integration import set_work_state
        set_work_state(desk,key,'draft_ready','brouillon_imap_verifie')
        try:   # 5.6.102 (lot K) : réponse de premier contact (devis, modalités) déposée : la réponse du client sera suivie (accord, questions, refus)
            from .accord56102 import apres_depot
            apres_depot(desk,key,data,draft_mid,mail,thread)
        except Exception:pass   # le suivi des devis ne fait jamais échouer un dépôt déjà relu
        return {'brouillon_imap':'verifie','dossier':desk.c['mail']['drafts'],
                'uid':verification.get('uid',''),'envoi':False}
    finally:box.close()


def _relance(desk,args):
    """5.6.87 : même préparation avec la connexion choisie par l'avocat, pour cette seule demande ; rien n'est déposé sans sa relecture."""
    from .politique5682 import one_provider
    from .prudent5667 import enabled
    with one_provider(str(args['fournisseur'])):
        prepared=prepare_draft(desk,{**args,'style':'prudent','instruction':args.get('instruction',''),'mode_projet':'a_completer' if enabled(desk) else ''})
    return {**prepared,'message':'Nouvelle réponse préparée : à relire dans Courriels.' if prepared['projet_prepare'] else 'Aucun texte fiable n’a pu être préparé avec cette IA.'}


def prepare_reply(desk,args):
    """One-click safe path: prepare, verify and append when no decision is needed."""
    if args.get('fournisseur'):return _relance(desk,args)
    if args.get('demande_par'):   # 5.6.97 (B01) : droits et rattachement ACTUELS de la personne qui a demandé, relus avant de relire le message
        from .acces5697 import exiger
        exiger(desk,(args['demande_par'],args.get('demande_role','')),dossier_id=str(args.get('matter') or ''),ref=str(args.get('key') or ''))
    from .live430 import progress
    progress(desk,'Consultation des sources et préparation de la réponse',str(args.get('matter','')),str(args.get('key','')))
    from .prudent5667 import enabled as _projets_a_completer
    requested=args.get('automatic')=='yes' or args.get('origine')=='boite5625'   # 5.6.86 : aussi quand l'avocat demande la réponse depuis la boîte : elle doit arriver dans Brouillons
    mode=('a_completer' if requested and _projets_a_completer(desk) else '')   # 5.6.69 : projet « à compléter » plutôt que rien
    prepared=prepare_draft(desk,{**args,'style':'prudent','instruction':args.get('instruction',''),'mode_projet':mode})
    if not prepared['projet_prepare']:
        return {**prepared,'message':'Aucun texte fiable ne peut être proposé sans votre décision.'}
    if (getattr(desk,'c',{}).get('mode')=='observe' or
        (args.get('automatic')=='yes' and not desk.settings('automation:automatic_mail_drafts_enabled',
            desk.c.get('orchestrator',{}).get('automatic_mail_drafts_enabled',True)))):
        return {**prepared,'depot_autorise':False,
          'message':'Projet interne préparé ; le mode observation ou vos réglages interdisent son dépôt automatique.'}
    if not prepared['depot_autorise']:
        from .prudent5667 import enabled as _to_complete_enabled
        if requested and prepared.get('a_completer_possible') and _to_complete_enabled(desk):
            from .missions567 import check_authority
            check_authority(desk,args)
            deposited=deposit_draft(desk,{'key':args.get('key',''),'confirm':'yes','a_completer':'oui','origine':str(args.get('origine') or '')})
            if args.get('matter'):
                from .messagerie5650 import notice
                notice(desk,str(args['matter']),'Projet de réponse « à compléter » déposé dans les brouillons : votre position est à arrêter avant envoi.',
                       '/a-relire','À relire')   # 5.6.102 (lot N)
            return {**prepared,**deposited,'a_completer':True,
                    'message':'Projet de réponse « à compléter » déposé dans les brouillons (jamais envoyé) : position de l’avocat à arrêter.'}
        return {**prepared,'message':'Une réponse prudente est préparée, mais elle attend votre décision avant dépôt.'}
    progress(desk,'Contrôle réussi ; dépôt du brouillon et relecture IMAP',str(args.get('matter','')),str(args.get('key','')))
    from .missions567 import check_authority
    check_authority(desk,args)
    deposited=deposit_draft(desk,{'key':args.get('key',''),'confirm':'yes','origine':str(args.get('origine') or '')})
    progress(desk,'Brouillon effectivement relu dans le dossier Brouillons configuré',str(args.get('matter','')),str(args.get('key','')))
    if args.get('matter'):   # 5.6.50 : avis de l'agent dans le fil du dossier
        from .messagerie5650 import notice
        notice(desk,str(args['matter']),'Réponse à un courriel préparée et déposée dans les brouillons de la messagerie, à relire avant envoi.',
               '/a-relire','À relire')   # 5.6.102 (lot N)
    return {**prepared,**deposited,'message':'1 brouillon retrouvé et vérifié dans la messagerie.'}


def feedback(desk,args):
    key=args.get('key','');category=args.get('category','')
    if category not in FEEDBACK:raise Stop('evaluation_invalide')
    from .desk import report_for
    report=report_for(desk.c,key);fid=digest(key+'|'+category)
    desk.db.execute('INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)',(fid,key,report.get('matter'),category,desk.now()));desk.db.commit()
    from .memory import SentMemory
    SentMemory(desk.c).apply_feedback(report.get('memory_examples_used',[]),category)
    if category=='wrong_matter' and report.get('matter') and report.get('sender'):
        path=Path(desk.c['state_dir'])/'match-feedback.json'
        try:rows=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
        except (ValueError,OSError):rows=[]
        item={'sender':report['sender'],'matter':report['matter'],'created':desk.now(),'source_key':key}
        rows=[x for x in rows if (x.get('sender'),x.get('matter'))!=(item['sender'],item['matter'])]+[item]
        private_json(path,rows[-500:])
    return {'evaluation':'enregistree'}


def add_rule(desk,args):
    from .desk import report_for
    report=report_for(desk.c,args.get('key',''));kind=args.get('rule','')
    if kind=='sender':value=report.get('sender','').lower()
    elif kind=='domain':value=report.get('sender','').lower().rsplit('@',1)[-1]
    elif kind=='subject':value=fold(report.get('subject',''))
    else:raise Stop('regle_invalide')
    if not value or len(value)>500:raise Stop('regle_invalide')
    path=Path(desk.c['state_dir'])/'custom-rules.json';rows=json.loads(path.read_text(encoding='utf-8')) if path.exists() else []
    item={'id':digest(kind+'|'+value),'kind':kind,'value':value,'active':True,'created':desk.now(),'source_key':args['key']}
    rows=[x for x in rows if x['id']!=item['id']]+[item];private_json(path,rows[-500:])
    return {'regle':'ajoutee','portee':kind}


def custom_exclusion(c,mail):
    path=Path(c['state_dir'])/'custom-rules.json'
    if not path.exists():return ''
    try:rows=json.loads(path.read_text(encoding='utf-8'))
    except (ValueError,OSError):return ''
    for item in rows:
        if not item.get('active'):continue
        if item['kind']=='sender' and mail.sender==item['value']:return 'regle_locale_expediteur'
        if item['kind']=='domain' and mail.sender.rsplit('@',1)[-1]==item['value']:return 'regle_locale_domaine'
        if item['kind']=='subject' and fold(mail.subject)==item['value']:return 'regle_locale_objet'
    return ''


def mark_handled(desk,args):
    from .desk import report_for
    key=args.get('key','');report=report_for(desk.c,key);state=State(desk.c['state_dir']);row=state.get(key)
    if not row or row[0] in ('drafted','appending','append_uncertain'):raise Stop('etat_non_modifiable')
    state.set(key,digest(report.get('incoming_message_id','')),digest(report.get('incoming_message_id','')),'ignored','traite_sans_reponse')
    report.update(status='ignored',reason='traite_sans_reponse',handled_at=desk.now());state.report(key,report)
    fid=digest(key+'|unnecessary')
    desk.db.execute('INSERT OR REPLACE INTO feedback VALUES (?,?,?,?,?)',
                    (fid,key,report.get('matter'),'unnecessary',desk.now()));desk.db.commit()
    from .integration import set_work_state
    set_work_state(desk,key,'handled','traite_sans_reponse')
    return {'etat':'traite_sans_reponse','message_imap_modifie':False}


def execute_actions(desk,args):
    from .workspace import chat_scope
    try:cid=int(args.get('conversation',''))
    except ValueError:raise Stop('conversation_invalide') from None
    row=desk.db.execute('SELECT * FROM conversations WHERE id=?',(cid,)).fetchone()
    if not row:raise Stop('conversation_absente')
    scope,m,report=chat_scope(desk.c,args)
    if row['scope']!=scope:raise Stop('conversation_autre_dossier')
    result=json.loads(row['response']);created=[]
    for action in result.get('proposed_actions',[]):
        kind=SAFE_ACTIONS[action['type']];params={}
        if m:params['matter']=m['id']
        if report:params['key']=args['key']
        if kind=='prepare_draft':params['style']='prudent'
        if kind in ('prepare_draft','attachment_review','deadline_review') and not report:continue
        if kind in ('index','refresh_brief') and not m:continue
        created.append(desk.enqueue(kind,params))
    return {'actions_mises_en_attente':len(created),'envoi':False,'modification_document':False}


def perform(desk,kind,args):
    if args and not args.get('compte56129') and kind in ('prepare_draft','prepare_reply','deposit_draft') and args.get('key'):
        try:   # 5.6.129 : projet d'un courriel d'un compte ajouté, déposé plus tard : le compte est relu dans son rapport
            from .desk import report_for
            _c129=(report_for(desk.c,str(args['key'])) or {}).get('compte56129')
        except Stop:
            _c129=None
        if _c129:args={**args,'compte56129':_c129}
    if args and args.get('compte56129'):   # 5.6.129 (lot B, étape 5) : travail d'un compte ajouté — IA relue, puis sa propre boîte
        from .comptes56129 import ia_autorisee, vue
        if kind!='deposit_draft':ia_autorisee(desk,args['compte56129'])   # le dépôt d'un projet déjà préparé n'appelle aucun modèle
        desk=vue(desk,args['compte56129'])
    if kind=='refresh_brief':return refresh_brief(desk,args)
    if kind in ('validate_fact','pin_fact','archive_fact'):return fact_action(desk,kind,args)
    if kind=='attachment_review':return attachment_review(desk,args)
    if kind=='deadline_review':return deadline_review(desk,args)
    if kind in ('confirm_event','confirm_task','ignore_deadline'):return confirm_deadline(desk,kind,args)
    if kind=='prepare_draft':return prepare_draft(desk,args)
    if kind=='prepare_reply':return prepare_reply(desk,args)
    if kind=='deposit_draft':return deposit_draft(desk,args)
    if kind=='feedback':return feedback(desk,args)
    if kind=='add_rule':return add_rule(desk,args)
    if kind=='mark_handled':return mark_handled(desk,args)
    if kind=='execute_actions':return execute_actions(desk,args)
    raise Stop('action_inconnue')

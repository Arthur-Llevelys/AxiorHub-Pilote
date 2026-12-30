"""Workflow, conversational history and narrow integration API helpers.

The module contains no network listener and performs no arbitrary command.  It
only exposes bounded operations already controlled by the mail-agent backend.
"""
from datetime import datetime, timezone, timedelta
import json
import re
import secrets
import sqlite3
from pathlib import Path

from .common import Stop, digest, load_matters
from .desk import report_for
from .index import DocumentIndex
from .state import State


TERMINAL_WORK_STATES = {'draft_ready', 'handled', 'archived'}
ACTIVE_WORK_STATES = {'needs_action', 'needs_confirmation', 'drafting', 'processing'}
STABLE_WORK_STATES = TERMINAL_WORK_STATES | {'backlog'}
CONFIRM_REASONS = {
    'correspondant_ou_dossier_a_confirmer', 'destinataires_multiples_a_verifier',
    'divulgation_a_un_tiers_a_valider', 'index_dossier_a_completer',
    'demande_ambigue', 'aucun_document_exploitable', 'controle_qualite_non_satisfait',
}


def workflow_state(status, reason):
    if status == 'drafted':
        return 'draft_ready'
    if status == 'ignored':
        return 'ignored'
    if status in ('appending', 'append_uncertain'):
        return 'drafting'
    if status == 'retry':
        return 'processing'
    if reason in CONFIRM_REASONS:
        return 'needs_confirmation'
    return 'needs_action'


def sync_work_items(desk):
    """Project immutable processing reports into a mutable business inbox."""
    state = State(desk.c['state_dir'])
    seen = set()
    for key, status, reason, stamp in state.rows(5000):
        try:
            report = report_for(desk.c, key)
        except Stop:
            continue
        seen.add(key)
        target = workflow_state(status, reason)
        linked=desk.db.execute('''SELECT matter FROM portfolio_mail_links
          WHERE mail_key=? AND status IN ('automatic','confirmed')
          ORDER BY confidence DESC,updated DESC LIMIT 1''',(key,)).fetchone()
        matter_value=report.get('matter') or (linked['matter'] if linked else '')
        row = desk.db.execute('SELECT state,source_status,source_reason FROM work_items WHERE mail_key=?',
                              (key,)).fetchone()
        if not row:
            desk.db.execute('''INSERT INTO work_items
                (mail_key,state,source_status,source_reason,matter,subject,sender,received,updated,resolved)
                VALUES (?,?,?,?,?,?,?,?,?,NULL)''',
                (key, target, status, reason, matter_value,
                 report.get('subject') or '', report.get('sender') or '',
                 report.get('received_at') or stamp, stamp))
            if matter_value:   # 5.6.36 : rangement automatique des pièces jointes, seulement si l'avocat l'a activé
                try:
                    from .ged5636 import after_mail
                    after_mail(desk, key, matter_value)
                except Exception:   # noqa: BLE001 — jamais bloquant pour la boîte de réception
                    pass
            try:   # 5.6.36 : une assignation repérée → plan d'actions proposé (rien n'est exécuté sans validation)
                from .initiatives5636 import observe
                observe(desk, key, report)
            except Exception:   # noqa: BLE001
                pass
            continue
        current = row['state']
        if current in STABLE_WORK_STATES and target not in ('draft_ready',):
            desk.db.execute('UPDATE work_items SET source_status=?,source_reason=? WHERE mail_key=?',
                            (status, reason, key))
            continue
        # A user action moves the card immediately. Keep that transitional state
        # until the underlying report changes or the queued action finishes.
        if current in ('drafting', 'processing') and row['source_status'] == status and row['source_reason'] == reason:
            continue
        desk.db.execute('''UPDATE work_items SET state=?,source_status=?,source_reason=?,matter=?,
            subject=?,sender=?,received=?,updated=?,resolved=? WHERE mail_key=?''',
            (target, status, reason, matter_value, report.get('subject') or '',
             report.get('sender') or '', report.get('received_at') or stamp, stamp,
             stamp if target in TERMINAL_WORK_STATES else None, key))
    desk.db.commit()
    return len(seen)


def set_work_state(desk, key, state, reason=''):
    if state not in ACTIVE_WORK_STATES | STABLE_WORK_STATES | {'ignored'}:
        raise Stop('etat_metier_invalide')
    row = desk.db.execute('SELECT 1 FROM work_items WHERE mail_key=?', (key,)).fetchone()
    if not row:
        sync_work_items(desk)
    stamp = desk.now()
    cur = desk.db.execute('UPDATE work_items SET state=?,updated=?,resolved=? WHERE mail_key=?',
                          (state, stamp, stamp if state in TERMINAL_WORK_STATES else None, key))
    if not cur.rowcount:
        raise Stop('courriel_absent_du_tableau')
    desk.audit('etat_metier_modifie', {'key': key, 'state': state, 'reason': reason})
    desk.db.commit()


def work_items(desk, states=None, limit=100):
    sync_work_items(desk)
    limit = max(1, min(int(limit), 200))
    if states:
        states = [x for x in states if x in ACTIVE_WORK_STATES | STABLE_WORK_STATES | {'ignored'}]
        if not states:
            return []
        marks = ','.join('?' for _ in states)
        rows = desk.db.execute('SELECT * FROM work_items WHERE state IN ('+marks+') ORDER BY updated DESC LIMIT ?',
                               (*states, limit)).fetchall()
    else:
        rows = desk.db.execute('SELECT * FROM work_items ORDER BY updated DESC LIMIT ?', (limit,)).fetchall()
    return [dict(x) for x in rows]


def _page_context(value, selected_matter=''):
    if not isinstance(value,dict):return {}
    context={}
    for key,maximum in (('page',160),('active_mission',300),('fonction',120)):
        if value.get(key):context[key]=str(value[key]).strip()[:maximum]
    documents=value.get('selected_documents',[])
    if isinstance(documents,list):context['selected_documents']=[str(x).strip()[:1000] for x in documents if str(x).strip()][:20]
    results=value.get('recent_results',[])
    if isinstance(results,list):context['recent_results']=[str(x).strip()[:800] for x in results if str(x).strip()][:5]
    objets=value.get('objets',[])   # 5.6.89 : objets déjà revalidés par ui_ai5689.pour_mission
    if isinstance(objets,list) and objets:context['objets']=[{k:str(o.get(k) or '')[:200] for k in ('titre','version','nature')} for o in objets if isinstance(o,dict)][:20]
    if value.get('outils118') in ('accepte', 'refuse'):   # 5.6.118 (lot E4) : « Refuser » de 3 s vu avant l'envoi (outils d'Unsloth) ; rien d'autre n'est admis
        context['outils118'] = value['outils118']
    if value.get('ecran56120'):   # 5.6.120 (lot PR, PR3) : écran affiché (questionnaire en cartes), revalidé et borné à nouveau ; dossier de la demande seulement
        from .produire56120 import valider_ecran
        ecran=valider_ecran(value['ecran56120'],selected_matter,deja_valide=True)
        if ecran:context['ecran_affiche']=ecran
    if value.get('images56106'):   # 5.6.106 (lot I) : copie bornée ; dossier et chemins revérifiés par vision56106.conversation
        from .vision56106 import nettoyer_choix
        context['images56106']=nettoyer_choix(value['images56106'])
    # The browser context may describe the current matter, but it can never
    # switch the server-side scope chosen and validated by chat_scope.
    context['matter']=str(selected_matter or '')[:80]
    return context


def submit_question(desk, question, matter='', mail_key='', thread_id='', attachment_id='', attachment_ids=None, page_context=None, mission_id='', purpose='assistant', auteur=''):
    if purpose not in ('assistant','voice_conversation'):raise Stop('fonction_ia_invalide')
    from .workspace import chat_scope
    question = (question or '').strip()
    if not question or len(question) > 12000:
        raise Stop('question_requise_12000_caracteres_maximum')
    scope, selected, report = chat_scope(desk.c, {'matter': matter, 'key': mail_key})
    attachments=[]
    if isinstance(attachment_ids,list):attachments=[str(x) for x in attachment_ids if x]
    elif attachment_id:attachments=[str(attachment_id)]
    from .improvements36 import MAX_ATTACHMENTS
    if len(attachments)>MAX_ATTACHMENTS or len(set(attachments))!=len(attachments):raise Stop('trop_de_pieces_jointes')
    if attachment_id and not attachments:attachments=[str(attachment_id)]
    for ident in attachments:
        from .improvements36 import attachment_source
        attachment_source(desk,ident,matter,mail_key)
    from . import fils134
    fils = fils134.fils(desk)   # 5.6.134 : base intégrée ou PostgreSQL ; injoignable : refus avant tout effet, le texte reste dans la page
    postgresql = fils134.en_postgresql(desk)
    reprise = fils134.orpheline(fils, mission_id) if postgresql else None   # mission relancée après une coupure : sa question existe déjà
    if reprise:
        job = fils134.lancer(desk, reprise['id'], json.loads(reprise['travail']))
        fils134.relier(fils, reprise['id'], job)
        return {'thread_id': reprise['thread_id'], 'message_id': reprise['id'], 'job_id': job, 'status': 'queued',
                'scope': 'matter' if selected else ('mail' if report else 'cabinet')}
    if thread_id:
        if not re.fullmatch(r'[a-f0-9]{32}', thread_id):
            raise Stop('conversation_invalide')
        thread = fils.execute('SELECT * FROM assistant_threads WHERE id=?', (thread_id,)).fetchone()
        if not thread or thread['scope'] != scope:
            raise Stop('conversation_autre_contexte')
        from . import historique56109   # 5.6.109 (lot H, F09) : continuer = propriétaire ou participant ; fil supprimé ou non attribué : refusé
        historique56109.controler_continuation(desk, thread_id, auteur)
    nouveau = not thread_id
    if nouveau:
        thread_id = secrets.token_hex(16)
        title = question[:90]
        fils.execute('''INSERT INTO assistant_threads
            (id,scope,matter,mail_key,title,created,updated) VALUES (?,?,?,?,?,?,?)''',
            (thread_id, scope, selected['id'] if selected else '', mail_key if report else '',
             title, desk.now(), desk.now()))
        from . import historique56109   # 5.6.109 (lot H, F09) : propriétaire établi par le serveur (requête ou auteur de la mission), validé avec le reste
        historique56109.attribuer_creation(desk, thread_id, auteur)
    cur = fils.execute('''INSERT INTO assistant_messages
        (thread_id,role,content,status,sources,job_id,created,updated)
        VALUES (?,?,?,?,?,NULL,?,?)''',
        (thread_id, 'user', question, 'queued', '[]', desk.now(), desk.now()))
    message_id = cur.lastrowid
    safe_context=_page_context(page_context,selected['id'] if selected else '')
    from .membres5650 import ai_denied, current_author, viewer_hidden
    demandeur = str(auteur or current_author() or '')   # 5.6.133 : la vue « Historique » ne passe pas ``auteur`` : Ordalie et le navigateur y étaient refusés
    # 5.6.83 : la réponse se prépare hors de la requête : les dossiers réservés de cette personne l'accompagnent
    # 5.6.88 : et ce que ses droits lui ferment : l'assistant n'ouvre jamais ce qu'elle ne peut pas ouvrir
    travail = {'message': message_id, 'thread': thread_id, 'masques': sorted(viewer_hidden()),
               'vue_ia': sorted(ai_denied()),
               'mission_id':mission_id,
               'matter': matter, 'key': mail_key,
               'attachment_id':attachments[0] if attachments else '',
               'attachment_ids':attachments,
               'page_context':safe_context,'purpose':purpose,
               **({'demandeur':demandeur} if demandeur and not auteur else {}),
               **({'auteur':str(auteur)} if auteur else {})}   # 5.6.88 : seule une demande d'une personne identifiée alimente la mémoire proposée
    try:   # 5.6.109 (lot H, F09) : fil, message, propriétaire et travail validés ensemble (mise en file transactionnelle), ou rien
        if postgresql:   # 5.6.134 : deux bases : la question et de quoi la relancer, puis le travail, puis le lien (``fils134.reparer`` finit après une coupure)
            job = _question_postgresql(desk, fils, fils134, thread_id, message_id, travail, nouveau)
        else:
            job = desk.enqueue('assistant_answer', travail, transactional=True)
            desk.db.execute('UPDATE assistant_messages SET job_id=? WHERE id=?', (job, message_id))
            desk.db.execute('UPDATE assistant_threads SET updated=? WHERE id=?', (desk.now(), thread_id))
            desk.db.commit()
    except BaseException:
        fils134.annuler(desk)
        raise
    desk.notify_queued(job, {'matter': matter, 'key': mail_key})
    return {'thread_id': thread_id, 'message_id': message_id, 'job_id': job,
            'status': 'queued', 'scope': 'matter' if selected else ('mail' if report else 'cabinet')}


def _question_postgresql(desk, fils, fils134, thread_id, message_id, travail, nouveau):
    fils134.garder_travail(fils, message_id, travail)
    fils.execute('UPDATE assistant_threads SET updated=? WHERE id=?', (desk.now(), thread_id))
    fils.commit()
    try:
        job = fils134.lancer(desk, message_id, travail)
    except BaseException:   # rien n'est parti : la question, que personne n'a encore vue, est retirée comme le ferait une seule base ; sinon ``reparer`` la reprendra
        try:
            fils.execute('DELETE FROM assistant_messages WHERE id=?', (message_id,))
            if nouveau:
                fils.execute('DELETE FROM assistant_thread_owners109 WHERE thread_id=?', (thread_id,))
                fils.execute('DELETE FROM assistant_threads WHERE id=?', (thread_id,))
            fils.commit()
        except Stop:
            pass
        raise
    try:
        fils134.relier(fils, message_id, job)
    except Stop:   # la question et son travail existent : le lien sera remis par ``reparer`` ou par la réponse
        pass
    return job


def answer_question(desk, args):
    from .workspace import chat
    from .dav import DAV
    from .mailbox import Mailbox
    from .model import Model,routed_config

    try:
        message_id = int(args.get('message', 0))
    except (TypeError, ValueError):
        raise Stop('message_assistant_invalide') from None
    from . import fils134
    fils = fils134.fils(desk)
    postgresql = fils134.en_postgresql(desk)
    row = fils.execute("SELECT * FROM assistant_messages WHERE id=? AND role='user'",
                          (message_id,)).fetchone()
    if not row or row['thread_id'] != args.get('thread'):
        raise Stop('message_assistant_absent')
    question_job = row['job_id'] or (fils134.travail_de(desk, message_id) if postgresql else None)
    if row['status']=='done':
        if postgresql:   # arrêt entre la réponse et sa copie vers Open WebUI : la copie est demandée maintenant (jamais deux fois)
            _copier_open_webui(desk, args, row['thread_id'], message_id, fils134.reponse_de(fils, message_id, fils134.rang(args)))
        return {'thread_id':row['thread_id'],'status':'done','message':'Réponse déjà préparée ; aucune nouvelle inférence.'}
    if postgresql and not row['job_id'] and question_job:
        fils134.relier(fils, message_id, question_job)
    fils.execute('UPDATE assistant_messages SET status=?,updated=? WHERE id=?',
                 ('running', desk.now(), message_id)); fils.commit()
    matter = args.get('matter', '')
    key = args.get('key', '')
    box = Mailbox(desk.c['mail']) if key else None
    from . import membres5650, rapide5680
    purpose = args.get('purpose','assistant')
    rapide5680.mark(desk.c['state_dir'])   # 5.6.80 : les travaux automatiques laissent passer cette question
    membres5650.set_viewer(args.get('masques') or ())   # 5.6.83 : mêmes dossiers masqués que pour l'auteur de la question
    membres5650.set_ai_denied(args.get('vue_ia') or ())   # 5.6.88 : mêmes limites que ses droits
    try:
        route = routed_config(desk.c,purpose)
        route['timeout_seconds'] = rapide5680.deadline(desk.c,purpose,route.get('timeout_seconds',240))
        quick = rapide5680.small_talk_answer(row['content']) if rapide5680.conversation_only(args,matter,key,row['content']) else None   # 5.6.81
        _ordalie = None
        try:   # 5.6.113 (lot 12) : « demande à Ordalie », « compare avec Ordalie »… : envoi préparé, rien ne part sans « Autoriser »
            from .ordalie56113 import depuis_l_agent as _ordalie56113
            _ordalie = _ordalie56113(desk,str(args.get('auteur') or args.get('demandeur') or ''),'',row['content'],matter,row['thread_id'],message_id,args.get('page_context'))
        except Exception:
            _ordalie = None
        if _ordalie and _ordalie['genre'] in ('question','redaction'):   # l'agent ne répond pas à la place d'Ordalie : il dit quoi vérifier et où autoriser
            quick = {'answer':_ordalie['texte'],'sources':[],'proposed_actions':[],'conversation':True}
        _sources134 = []
        if quick is None and _ordalie is None:   # 5.6.134 (lot MCP) : « avec le connecteur X… » ; « ajoute le connecteur MCP de X »
            try:
                from . import mcp_demande134, mcp_perso134
                _qui134 = str(args.get('auteur') or args.get('demandeur') or '')
                _texte134 = mcp_demande134.depuis_l_agent(desk, _qui134, row['content'], row['thread_id'])
                _mcp134 = {'texte': _texte134} if _texte134 else mcp_perso134.pour_discussion(desk, _qui134, row['content'], matter, row['thread_id'], message_id, rapide5680.is_voice(purpose)) or {}
            except Exception as _ex134:   # noqa: BLE001 — la discussion continue ; l'incident est noté sans contenu
                _mcp134 = {}
                desk.audit('connecteur134_incident', {'type': type(_ex134).__name__})
            _sources134 = _mcp134.get('sources') or []
            if _mcp134.get('texte'):
                quick = {'answer':_mcp134['texte'],'sources':[],'proposed_actions':[],'conversation':True}
        if quick is None and _ordalie is None and not _sources134:   # 5.6.133 (lot NAV) : « avec Haiku », « va sur tel site avec le navigateur »
            try:
                from .navigation133 import depuis_l_agent as _nav133
                _navigation133 = _nav133(desk,str(args.get('auteur') or args.get('demandeur') or ''),'',row['content'],matter,row['thread_id'])
            except Exception:
                _navigation133 = None
            if _navigation133:
                quick = {'answer':_navigation133,'sources':[],'proposed_actions':[],'conversation':True}
        if quick is None and not _sources134:   # 5.6.134 (lot EQ) : « confie à mon équipe … »
            from .equipe134 import depuis_l_agent as _equipe134
            _confie134 = _equipe134(desk,args,route,matter,row['thread_id'],message_id,row['content'])
            if not _confie134 and _ordalie is None:            # l'IA décide elle-même d'une équipe, ou la propose
                from .equipe_choix134 import avant as _choix134
                try:
                    _confie134 = _choix134(desk,args,matter,row['thread_id'],message_id,row['content'])
                except Exception as _exeq134:   # noqa: BLE001 — sans équipe, la réponse suit son cours ; l'incident est noté sans contenu
                    desk.audit('equipe134_incident', {'type': type(_exeq134).__name__})
            if _confie134:
                quick = {'answer':_confie134,'sources':[],'proposed_actions':[],'conversation':True}
        if quick is None and _ordalie is None and not _sources134:   # 5.6.133 (lot HV) : document ou étude demandés dans un dossier : travail de fond en plusieurs passes
            from .approfondi133 import depuis_l_agent as _travail133
            _attente133 = _travail133(desk,args,route,matter,row['thread_id'],message_id,row['content'])
            if _attente133:
                quick = {'answer':_attente133,'sources':[],'proposed_actions':[],'conversation':True}
        if quick is None:   # 5.6.109 (I2) : « Crée un agent de prise de rendez-vous… » : chemin du parcours guidé, sans modèle, rien n'est créé
            from .bland56109 import reponse_intention
            quick = reponse_intention(desk, row['content'])
        from . import forcages56119 as _f56119
        if quick is None and not key and not _sources134 and not _f56119.competences_imposees():   # 5.6.119 (lot C, C5) : deux compétences du cabinet à égalité : l'assistant demande laquelle utiliser, sans modèle ; (lot E) sauf compétence imposée par la roue crantée
            from .competences56109 import reponse_ambiguite
            quick = reponse_ambiguite(desk, row['content'], str(args.get('auteur') or 'cabinet'))
        from . import acces5683, societe5688   # 5.6.88 : lu ici pour que la réponse de repli porte aussi le contrôle, sans modèle
        liste = not key and acces5683.liste_simple(row['content'])   # 5.6.96 (M02) : liste simple de courriels : ni contrôle de société, ni modèle
        controle = {} if quick or liste else societe5688.avant(desk,row['content'],matter,'voix' if rapide5680.is_voice(purpose) else 'assistant')
        from .moteur56118 import conversation as _conversation118   # 5.6.118 (lot E4) : premier choix de la conversation, dossier ; outils d'Unsloth selon les règles
        _cadre118 = _conversation118(desk.c['state_dir'], row['thread_id'], str((args.get('page_context') or {}).get('outils118') or ''), matter,
                                     str(args.get('auteur') or ''))
        _cadre118.__enter__()
        from .ecriture134 import suivre as _suivre134   # 5.6.134 (J134-25) : texte affiché pendant que l'IA l'écrit, effacé à la fin
        _ecriture134 = _suivre134(desk.c['state_dir'], message_id)
        _ecriture134.__enter__()
        if quick is None and not rapide5680.is_voice(purpose):   # 5.6.135 (IA-1) : une question de droit va à l'IA du droit ; à voix haute, l'IA de la discussion garde la parole, sous le même verrou
            from .ia_travaux134 import pour as _pour135
            route = _pour135(desk, row['content'], purpose, route)
        from . import duree135 as _duree135   # 5.6.135 : temps restant estimé, pour cette IA
        if quick:
            _duree135.sans_mesure()
        else:
            _duree135.preciser('question|' + str(route.get('model') or ''))
        try:
            result = quick or chat(desk, {'matter': matter, 'key': key, 'question': row['content'], 'societe5688': controle,
                                 'attachment_id':args.get('attachment_id',''),
                                 'attachment_ids':args.get('attachment_ids',[]), 'auteur':str(args.get('auteur') or ''),   # 5.6.96 (M04)
                                 'page_context':_page_context(args.get('page_context'),matter),'rapide':True,'purpose':purpose,
                                 'fil113': row['thread_id'], **({'sources134': _sources134} if _sources134 else {})},   # 5.6.113 (lot 1) : mémoire du modèle reliée à la discussion
                          DAV(desk.c['nextcloud']) if matter else None,
                          _ModeleDiffere(Model,route), box, return_result=True)
            if not quick and matter and not key:   # 5.6.135 : IA externe sans dépense maximale fixée : dit une fois par jour, sur un travail qui y aurait eu droit
                from .externe135 import conseil as _conseil135
                _dit135 = _conseil135(desk, route, row['content'])
                if _dit135:
                    result = {**result, 'answer': str(result['answer']) + '\n\n' + _dit135}
        except Stop as error:
            if str(error) not in rapide5680.BUSY_CODES or _f56119.modele_impose():   # 5.6.119 (lot E3) : modèle forcé muet : aucune réponse de repli, la mission attend
                raise
            result = societe5688.poser_reponse(rapide5680.fallback_answer(desk.c,matter,row['content']),controle)   # modèle occupé : les passages trouvés, annoncés comme tels
        finally:
            _ecriture134.__exit__(None, None, None)
            _cadre118.__exit__(None, None, None)
    except Exception:
        fils134.annuler(desk)
        try:
            fils = fils134.fils(desk)
            fils.execute('UPDATE assistant_messages SET status=?,updated=? WHERE id=?',
                         ('error', desk.now(), message_id)); fils.commit()
        except Stop:   # PostgreSQL muet : le motif d'origine compte
            pass
        raise
    finally:
        membres5650.clear()
        rapide5680.clear(desk.c['state_dir'])
        if box:
            box.close()
    fils = fils134.fils(desk)
    if postgresql:
        fils.execute('BEGIN IMMEDIATE')   # 5.6.134 : un travail refait après une coupure retrouve la réponse déjà écrite au lieu d'en ajouter une
    fils.execute('UPDATE assistant_messages SET status=?,updated=? WHERE id=?',
                 ('done', desk.now(), message_id))
    # 5.6.97 (B09) : la réponse porte le travail de SA question : la mission retrouve sa réponse même si d'autres questions suivent dans le fil
    colonnes = 'thread_id,role,content,status,sources,job_id,created,updated'
    _reponse = fils134.ajouter_reponse(fils, message_id, fils134.rang(args), colonnes, (row['thread_id'], 'assistant', result['answer'], 'done',
         json.dumps(result.get('sources', []) + societe5688.sources_carte(controle), ensure_ascii=False), question_job, desk.now(), desk.now()))
    fils.execute('UPDATE assistant_threads SET updated=? WHERE id=?',
                 (desk.now(), row['thread_id']))
    if _ordalie and _ordalie['genre'] in ('comparaison','verification'):   # 5.6.113 (lot 12) : la réponse d'AxiorHub d'abord, puis l'envoi à Ordalie à autoriser
        fils134.ajouter_reponse(fils, message_id, fils134.rang(args) + 1, colonnes, (row['thread_id'],'assistant',_ordalie['texte'],'done','[]',question_job,desk.now(),desk.now()))
    if postgresql:
        fils.commit()   # la réponse d'abord : tout ce qui suit peut être refait
    _copier_open_webui(desk, args, row['thread_id'], message_id, _reponse)
    try:   # 5.6.88 : propositions à retenir (motifs, sans modèle par défaut) ; ne retarde ni n'empêche jamais la réponse
        from . import memoire5688
        if not result.get('connecteur'):   # 5.6.96 : une liste rendue par le connecteur ne contient aucune rédaction à retenir
            memoire5688.apres_echange(desk,str(args.get('auteur') or ''),row['thread_id'],message_id,matter,row['content'],purpose)
    except Exception:pass
    return {'thread_id': row['thread_id'], 'status': 'done',
            'sources': len(result.get('sources', [])), 'proposed_actions': result.get('proposed_actions', []),
            **({'repli': True} if result.get('repli') else {}),
            **({'reessayer': True} if result.get('reessayer') is True else {}),   # 5.6.119 (lot V) : lecture des courriels partielle ou impossible : « Réessayer » sur la carte
            # 5.6.118 (lot I, I3) : plan validé et exécuteur choisi par le code (API qualifiée ou navigateur supervisé) ; rien n'a été exécuté
            **({'plan56118': result['plan56118']} if isinstance(result.get('plan56118'), dict) else {}),
            # le contrôle par un second modèle retarderait la voix ; une réponse de repli ou une liste du connecteur ne contient aucune rédaction à contrôler
            **({'sans_controle': True} if result.get('repli') or result.get('conversation') or result.get('connecteur') or rapide5680.is_voice(purpose) else {})}


def _copier_open_webui(desk, args, thread_id, message_id, reponse):
    """5.6.113 (lot 5) : échange mis en file pour Open WebUI, sans réseau, puis validation ; jamais d'effet sur la réponse. Base intégrée : dans la
    transaction de la réponse. PostgreSQL : juste après elle."""
    travail = None
    try:
        from .openwebui_miroir56113 import mettre_en_file
        travail = mettre_en_file(desk, str(args.get('auteur') or ''), thread_id, message_id, reponse, args.get('matter', ''), args.get('purpose','assistant'))
    except Exception:
        travail = None
    desk.db.commit()
    if travail:
        desk.notify_queued(travail, {'reponse': reponse})


class _ModeleDiffere:
    """5.6.96 (M02) : le modèle n'est construit qu'au premier usage ; une liste simple de courriels, rendue par le connecteur, ne l'instancie jamais."""
    def __init__(self, factory, route):
        self._factory, self._route, self._instance = factory, route, None

    def __getattr__(self, name):
        if self._instance is None:
            self._instance = self._factory(self._route)
        return getattr(self._instance, name)


def threads(desk, limit=30, purger=True):
    """Dernières conversations. 5.6.100 (R05) : ``purger=False`` pour les écrans de consultation (tableau de bord) : aucune écriture.
    5.6.109 (lot H, F09) : l'archive n'est plus purgée (``purger`` est conservé pour les appelants, sans effet) ; en requête, seulement les
    fils de la personne (propriétaire ou participant), droits du dossier appliqués avant LIMIT (``historique56109``)."""
    from . import historique56109
    return historique56109.fils_recents(desk, max(1, min(int(limit), 100)))


def thread_messages(desk, thread_id, before_id=None, limit=100):
    """5.6.118 (audit B09) : les ``limit`` messages les plus récents (avant ``before_id`` pour remonter), en ordre chronologique ;
    une longue conversation montre toujours sa fin."""
    if not re.fullmatch(r'[a-f0-9]{32}', thread_id or ''):
        raise Stop('conversation_invalide')
    from . import fils134
    if not fils134.fils(desk).execute('SELECT 1 FROM assistant_threads WHERE id=?', (thread_id,)).fetchone():
        raise Stop('conversation_absente')
    from . import historique56109   # 5.6.109 (lot H, F09) : en requête, même réponse « absente » pour le fil d'une autre personne
    historique56109.exiger_lecture_requete(desk, thread_id)
    limite = max(1, min(int(limit or 100), 200))
    sql, params = 'SELECT * FROM assistant_messages WHERE thread_id=?', [thread_id]
    if before_id not in (None, ''):
        sql += ' AND id<?'
        params.append(int(before_id))
    params.append(limite)
    return list(reversed([dict(x) for x in fils134.fils(desk).execute(sql + ' ORDER BY id DESC LIMIT ?', params)]))


def cabinet_search(c, query, limit=12):
    query = (query or '').strip()
    if not query or len(query) > 1000:
        raise Stop('recherche_requise_1000_caracteres_maximum')
    matters = {m['id']: m for m in load_matters(c)}
    rows, coverage = DocumentIndex(c['state_dir'], c.get('rag'), c.get('ollama')).global_sources(
        [query], limit=max(1, min(int(limit), 30)))
    portfolio={}
    try:
        db=sqlite3.connect(Path(c['state_dir'])/'desk.sqlite3')
        portfolio={row[0]:row[1] for row in db.execute('SELECT matter,state FROM matter_portfolio')}
        db.close()
    except sqlite3.Error:
        portfolio={}
    results = []
    for row in rows:
        m = matters.get(row['matter'])
        if not m:
            continue
        results.append({**row, 'matter_name': m.get('client_name', ''), 'matter_path': m['path'],
                        'portfolio_state':portfolio.get(row['matter'],'dormant')})
    return {'query': query, 'results': results, 'coverage': coverage,
            'warning': 'Résultats limités aux contenus déjà indexés ; chaque extrait reste à vérifier dans sa source.'}


def dashboard(desk, synchroniser=False):
    """Tableau de bord. 5.6.100 (R05) : lecture seule par défaut (pages, API) ; seul le travail de fond (tableau quotidien) synchronise
    la boîte métier (``synchroniser=True``) avant de compter."""
    from .legal_memory import ensure_schema
    ensure_schema(desk)
    from .strategic import ensure_schema as ensure_strategic_schema
    ensure_strategic_schema(desk)
    if synchroniser:
        sync_work_items(desk)
    counts = {row[0]: row[1] for row in desk.db.execute(
        'SELECT state,COUNT(*) FROM work_items GROUP BY state')}
    index = DocumentIndex(desk.c['state_dir'])
    matters = {m['id']: m for m in load_matters(desk.c)}
    from .portfolio import portfolio_rows,portfolio_summary
    portfolio=portfolio_summary(desk)
    active_rows=portfolio_rows(desk,['active','to_confirm'],limit=200,refresh_missing=False)
    active_ids={row['matter'] for row in active_rows}
    recent = []
    for portfolio_row in active_rows[:12]:
        mid=portfolio_row['matter'];stamp=portfolio_row['last_external_activity'] or portfolio_row['next_event']
        if mid not in matters:
            continue
        m = matters[mid]
        docs = index.db.execute('SELECT COUNT(*) FROM docs WHERE matter=?', (mid,)).fetchone()[0]
        open_tasks = desk.db.execute("SELECT COUNT(*) FROM tasks WHERE matter=? AND status='open'", (mid,)).fetchone()[0]
        brief = desk.db.execute('SELECT data FROM case_briefs WHERE matter=? ORDER BY version DESC LIMIT 1', (mid,)).fetchone()
        summary = ''
        if brief:
            try:
                summary = json.loads(brief[0]).get('summary', '')[:400]
            except (ValueError, TypeError):
                pass
        recent.append({'id': mid, 'name': m.get('client_name', ''), 'path': m['path'],
                       'last_activity': stamp, 'documents': docs, 'open_tasks': open_tasks,
                       'portfolio_state':portfolio_row['state'],
                       'memory_to_confirm':desk.db.execute("SELECT COUNT(*) FROM legal_memory_records WHERE matter=? AND status='suggested'",(mid,)).fetchone()[0],
                       'memory_conflicts':desk.db.execute("SELECT COUNT(*) FROM legal_memory_conflicts WHERE matter=? AND status='open'",(mid,)).fetchone()[0],
                       'strategy_count':desk.db.execute('SELECT COUNT(*) FROM strategy_analyses WHERE matter=?',(mid,)).fetchone()[0],
                       'matrix_to_confirm':desk.db.execute("SELECT COUNT(*) FROM evidence_matrix_rows WHERE matter=? AND status='proposed'",(mid,)).fetchone()[0],
                       'act_projects':desk.db.execute('SELECT COUNT(*) FROM act_projects WHERE matter=?',(mid,)).fetchone()[0],
                       'summary': summary})
    active_jobs = [dict(x) for x in desk.db.execute(
        "SELECT id,kind,status,priority,created FROM jobs WHERE status IN ('pending','running','cancel_requested') ORDER BY priority,id LIMIT 20")]
    from .fils134 import MESSAGES as _FILS134
    try:
        last_threads, muet = threads(desk, 8, purger=synchroniser), ''
    except Stop as ex:   # 5.6.134 : PostgreSQL muet : le reste du tableau reste lisible, et l'écran le dit
        if str(ex) not in _FILS134:
            raise
        last_threads, muet = [], _FILS134[str(ex)]
    def scoped_count(table,condition):
        if not active_ids:return 0
        marks=','.join('?' for _ in active_ids)
        return desk.db.execute('SELECT COUNT(*) FROM '+table+' WHERE '+condition+
          ' AND matter IN ('+marks+')',tuple(active_ids)).fetchone()[0]
    memory_to_confirm=scoped_count('legal_memory_records',"status='suggested'")
    memory_conflicts=scoped_count('legal_memory_conflicts',"status='open'")
    matrix_to_confirm=scoped_count('evidence_matrix_rows',"status='proposed'")
    act_projects_count=scoped_count('act_projects',"status<>'archived'")
    return {'counts': counts, 'recent_matters': recent, 'jobs': active_jobs,
            'portfolio':portfolio,
            'legal_memory':{'to_confirm':memory_to_confirm,'conflicts':memory_conflicts},
            'strategic':{'matrix_to_confirm':matrix_to_confirm,'act_projects':act_projects_count},
            'conversations': last_threads, **({'conversations_message': muet} if muet else {}), 'generated_at': desk.now(),
            'proposed_actions': [
                {'label': 'Préparer les réponses en attente', 'count': counts.get('needs_action', 0)},
                {'label': 'Confirmer les dossiers proposés', 'count': counts.get('needs_confirmation', 0)},
                {'label': 'Vérifier les brouillons prêts', 'count': counts.get('draft_ready', 0)},
                {'label': 'Confirmer les informations extraites', 'count': memory_to_confirm},
                {'label': 'Examiner les contradictions', 'count': memory_conflicts},
                {'label': 'Vérifier les matrices de preuve', 'count': matrix_to_confirm},
                {'label': 'Relire les projets d’actes', 'count': act_projects_count},
            ]}

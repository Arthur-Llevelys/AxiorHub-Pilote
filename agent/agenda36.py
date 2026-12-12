"""Live CalDAV list, week and month views with only unambiguous case links."""
import calendar
from datetime import date, datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

from .common import Stop
from .improvements36 import matter_option
from .common import load_matters
from .workplan import calendar_events,_calendar_urls,EVENT_UID
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)

JOURS = ('Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche')   # 5.6.24 : libellés indépendants de la locale du serveur
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')


def e(value):return escape(str(value if value is not None else ''),quote=True)


def settings_block(desk,form,source):
    """Réglages repliés : rappels d'échéances (deux sous-vues) et, en ligne seulement, modification des agendas distants."""
    from .agenda520 import enabled as personal_on
    from .reminders520 import settings as reminder_settings
    rs=reminder_settings(desk)
    # 5.6.43 (§ 17.4) : les rappels d'échéances valent pour les deux sous-vues ; la modification d'agendas distants, seulement en ligne
    return ('<details class="ws-task-editor"><summary>'+('Réglages : rappels' if source=='personal' else 'Réglages : modification de mes agendas en ligne et rappels')+'</summary>'+
        ('' if source=='personal' else form('set_agenda_personal_edit','Enregistrer',None,'<label><input type="checkbox" name="enabled" value="yes"'+(' checked' if personal_on(desk) else '')+
             '> Autoriser la modification de mes agendas et tâches en ligne (titre, horaire, échéance, état ; jamais de suppression)</label>'))+
        form('save_reminders520','Enregistrer les rappels',None,
             '<label><input type="checkbox" name="push" value="yes"'+(' checked' if rs['push'] else '')+'> Rappels d’échéances et de prescriptions par notification mobile (sans contenu)</label>'
             '<label><input type="checkbox" name="email" value="yes"'+(' checked' if rs['email'] else '')+'> Récapitulatif déposé dans votre boîte de réception (aucun envoi)</label>')+
        '</details>')


def chosen_view(desk,args):
    """5.6.14 (U03) : semaine par défaut ; une vue choisie explicitement devient la préférence. 5.6.97 : vue « Jour » ajoutée."""
    explicit=args.get('view','')
    if explicit in ('list','week','month','day'):
        try:
            if desk.settings('agenda5614:view','week')!=explicit:desk.setting('agenda5614:view',explicit)
        except Exception:pass
        return explicit
    view=desk.settings('agenda5614:view','week')
    return view if view in ('list','week','month','day') else 'week'


def page(desk,args,link,url,form=None,source='online'):
    """5.6.43 (§ 17.4) : ``source='online'`` (Agenda en ligne, calendriers CalDAV configurés) ou ``'personal'`` (Agenda personnel).
    5.6.97 (§ 14) : Jour et Semaine sont la grille horaire interactive (``grille5697``) ; Mois et Liste restent ces vues."""
    sub='personnel' if source=='personal' else 'en_ligne'
    view=chosen_view(desk,args)
    grille=''
    if view in ('day','week'):   # la grille tient l'écran ; la vue détaillée de la semaine (liens vers les dossiers, modifications en ligne,
        from .grille5697 import page as grid_page   # ajout dans plusieurs agendas, tâches à programmer, réglages) reste dessous, repliée
        from .agenda5643 import subnav_html
        grille=grid_page(desk,{**args,'view':view},url,url(''),source,subnav=subnav_html(sub,args,url))
        view='week'
    try:day=date.fromisoformat(args.get('date','') or datetime.now(juridiction56120.zone(desk)).date().isoformat())
    except ValueError:raise Stop('date_agenda_invalide') from None
    if view=='week':
        first=day-timedelta(days=day.weekday());last=first+timedelta(days=7)
    else:
        first=day.replace(day=1)
        last=(first.replace(year=first.year+1,month=1) if first.month==12
              else first.replace(month=first.month+1))
    tz=ZoneInfo(juridiction56120.fuseau(desk))
    begin=datetime.combine(first,datetime.min.time(),tz)
    end=datetime.combine(last,datetime.min.time(),tz)
    # Refresh on demand; the same view can be used during a CalDAV outage
    # with its last cached data and an explicit warning.
    warning='';configured=bool(_calendar_urls(desk))
    if source=='personal':
        data=calendar_events(desk,begin.isoformat(),end.isoformat(),refresh=False,source='personal')
    else:
        try:
            if not configured:raise Stop('aucun_calendrier_configure')
            data=calendar_events(desk,begin.isoformat(),end.isoformat(),refresh=not grille,source='online')   # 5.6.97 : la grille vient de relire
        except (Stop,OSError,TimeoutError,ValueError,KeyError):
            data=calendar_events(desk,begin.isoformat(),end.isoformat(),refresh=False,source='online')
            warning=('Lecture CalDAV indisponible : données en cache, potentiellement incomplètes.' if configured else '')
    events=data['events']
    by_day={}
    matters=[]
    try:
        from .bruit5668 import clients
        matters=clients(load_matters(desk.c))   # 5.6.99 : choix de dossier sans répertoire de dépôt
    except Stop:matters=[]
    cfg=desk.c.get('nextcloud_workflow') or {}
    writable=bool(form and cfg.get('enabled') and cfg.get('planning_calendar_url'))

    def matter_select(selected=''):
        return '<label>Dossier<select name="matter"><option value="">Sans dossier</option>'+''.join(
            '<option value="'+e(m['id'])+'"'+(' selected' if m['id']==selected else '')+'>'+e(matter_option(m))+'</option>' for m in matters)+'</select></label>'

    from .agenda520 import enabled as personal_enabled
    personal=bool(form and cfg.get('enabled') and personal_enabled(desk))

    def personal_editor(event,start,ending):
        if not personal or event.get('recurrence_id'):
            return ''
        all_day=start.time()==datetime.min.time() and ending.time()==datetime.min.time() and (ending-start).days>=1
        minutes=max(5,int((ending-start).total_seconds()//60))
        when=('<label>Date<input type="date" name="start" required value="'+e(start.date().isoformat())+'"></label>' if all_day else
              '<label>Début<input type="datetime-local" name="start" required value="'+e(start.strftime('%Y-%m-%dT%H:%M'))+'"></label>'
              '<label>Durée (minutes)<input type="number" name="duration_minutes" min="5" max="1440" step="5" value="'+str(minutes)+'"></label>')
        return ('<details class="ws-task-editor"><summary>Modifier cet événement en ligne</summary>'+form('edit_personal_event','Enregistrer dans Nextcloud',{'event':event['id']},
            '<label>Intitulé<input name="title" required maxlength="300" value="'+e(event['title'])+'"></label>'+when)+
            '<small>Seuls l’intitulé et l’horaire sont réécrits ; rappels, participants et catégories sont conservés. Séries récurrentes non modifiables ici.</small></details>')

    def editor(event,start,ending):
        if source=='personal':return ''   # l'Agenda personnel se modifie dans son panneau, jamais vers un agenda distant
        if not (writable and EVENT_UID.fullmatch(str(event.get('uid','')))):
            return personal_editor(event,start,ending)
        minutes=max(5,int((ending-start).total_seconds()//60))
        ident={'uid':event['uid']}
        return ('<details class="ws-task-editor"><summary>Modifier ou supprimer</summary>'+form('edit_agenda_event','Enregistrer les modifications',ident,
            '<label>Intitulé<input name="title" required minlength="3" maxlength="200" value="'+e(event['title'])+'"></label>'+matter_select(event['matter'])+
            '<label>Début<input type="datetime-local" name="start" required value="'+e(start.strftime('%Y-%m-%dT%H:%M'))+'"></label>'
            '<label>Durée (minutes)<input type="number" name="duration_minutes" min="5" max="1440" step="5" value="'+str(minutes)+'"></label>')+
            form('cancel_agenda_event','Supprimer cet événement',{**ident,'confirm':'yes'})+'</details>')

    def event_card(event):
        start=datetime.fromisoformat(event['starts']).astimezone(tz)
        ending=datetime.fromisoformat(event['ends']).astimezone(tz)
        label=e(event['title'] or 'Événement')
        when=e(start.strftime('%H:%M')+' – '+ending.strftime('%H:%M'))
        if event['matter']:
            return '<article class="ws-calendar-event"><time>'+when+'</time><strong>'+label+'</strong>'+link('/matter','Ouvrir le dossier',id=event['matter'])+editor(event,start,ending)+'</article>'
        details=' · Rapprochement ambigu' if len(event['matter_candidates'])>1 else ' · Aucun dossier relié'
        return '<article class="ws-calendar-event"><time>'+when+'</time><strong>'+label+'</strong><small>'+details+'</small>'+editor(event,start,ending)+'</article>'
    for event in events:
        begin_local=datetime.fromisoformat(event['starts']).astimezone(tz).date()
        end_local=(datetime.fromisoformat(event['ends']).astimezone(tz)-timedelta(microseconds=1)).date()
        cursor=max(first,begin_local)
        while cursor<=end_local and cursor<last:
            by_day.setdefault(cursor,[]).append(event)
            cursor+=timedelta(days=1)
    delta=timedelta(days=7 if view=='week' else 1)
    previous=(first-delta if view=='week' else first-timedelta(days=1))
    following=(last if view=='week' else last)
    if source=='personal':
        out='<section class="ws-calendar"><h2>Agenda personnel — vue de la période</h2><p class="notice">Local, non synchronisé : événements enregistrés dans AxiorHub sur l’instance utilisée.</p>'
    else:
        names=', '.join(str(u).rstrip('/').rsplit('/',1)[-1] for u in _calendar_urls(desk)) or ''
        fresh=desk.db.execute("SELECT MAX(fetched) FROM calendar_cache WHERE calendar_url<>'local:agenda'").fetchone()[0] or ''
        out=('<section class="ws-calendar"><h2>Agenda en ligne</h2><p>'+(('Calendriers consultés : '+e(names)+(' · dernière actualisation : '+e(fresh[:16].replace('T',' '))+' (UTC)' if fresh else '')) if names else
             'Aucun calendrier en ligne n’est configuré.')+' '+link('/planning','Actualiser',vue='agenda',agenda='en_ligne',view=view,date=day.isoformat())+'</p>')
        if not configured:   # état vide explicite ; aucun basculement silencieux vers l'Agenda personnel
            out+=('<p class="empty">Ajoutez un agenda Nextcloud, CalDAV ou Google dans '+link('/parametres','Paramètres › Connexions',tab='connexions')+
                  ' pour l’afficher ici. Vos événements locaux restent dans « Agenda personnel ».</p>')
    if form is not None and source!='personal':   # 5.6.25 : ajout direct dans les agendas configurés (Nextcloud, CalDAV, Google)
        from .agenda5625 import form_html
        out+=form_html('',day,matters)
    if form is not None:
        out+=settings_block(desk,form,source)
    out+='<nav class="ws-calendar-nav" aria-label="Vues de l’agenda">'+''.join(
        '<a '+('aria-current="page" ' if view==v else '')+'href="'+e(url('/planning',vue='agenda',agenda=sub,view=v,date=day.isoformat()))+'">'+label+'</a>'
        for v,label in [('day','Jour'),('week','Semaine'),('month','Mois'),('list','Liste')])+'</nav>'
    out+=('<div class="ws-calendar-nav">'+link('/planning','← Précédent',vue='agenda',agenda=sub,view=view,date=previous.isoformat())+'<strong>'+
          e(first.strftime('%d/%m/%Y'))+' – '+e((last-timedelta(days=1)).strftime('%d/%m/%Y'))+'</strong>'+
          link('/planning','Suivant →',vue='agenda',agenda=sub,view=view,date=following.isoformat())+'</div>')
    out+='<p>'+str(len(events))+' événement(s) sur cette période · '+str(data['counts']['linked'])+' relié(s) à un dossier certain.</p>'
    if warning:out+='<p class="notice">'+e(warning)+'</p>'
    if view=='month':
        out+='<div class="ws-calendar-month">'
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(first.year,first.month):
            for item in week:
                out+='<section class="ws-calendar-day'+(' ws-calendar-outside' if item.month!=first.month else '')+'"><h3>'+e(item.strftime('%a %d/%m'))+'</h3>'
                out+=''.join(event_card(ev) for ev in by_day.get(item,[]))
                out+='</section>'
        out+='</div>'
    else:
        if view=='week':
            days=[first+timedelta(days=x) for x in range(7)]
            if writable:
                # 5.6.97 (B07) : tâches lues pour l'acteur de la requête, droits du dossier joints avant la limite (deux tables)
                from .acces5697 import acteur_requete
                from .agenda_lecture5697 import taches as taches_visibles
                tasks=taches_visibles(desk,acteur_requete(),limite=30,a_programmer=True)[:50]
                if tasks:
                    out+=('<section class="ax-dnd" aria-label="Tâches à programmer"><p><strong>Glissez une tâche sur un jour</strong> pour la programmer (heure et durée à confirmer).</p><div class="ax-dnd-tasks">'+
                          ''.join('<span class="ax-dnd-task" draggable="true" tabindex="0" data-task="'+e(x['id'])+'">'+e(x['title'][:90])+'</span>' for x in tasks)+'</div>'+
                          '<div class="ax-dnd-form" hidden>'+form('schedule_work_task','Programmer dans l’agenda',{'task':''},
                              '<p class="ax-dnd-label"></p><label>Début<input type="datetime-local" name="start" required></label>'
                              '<label>Durée (minutes)<input type="number" name="duration_minutes" value="60" min="15" max="480" step="15"></label>')+'</div></section>')
            out+='<div class="ws-calendar-week">'
        else:
            days=sorted(by_day)
            out+='<div class="ws-calendar-list">'
        for item in days:
            out+='<section class="ws-calendar-day" data-day="'+e(item.isoformat())+'"><h3>'+e(JOURS[item.weekday()]+item.strftime(' %d/%m/%Y'))+'</h3>'   # 5.6.24 : jours en français
            out+=''.join(event_card(ev) for ev in by_day.get(item,[]))
            if not by_day.get(item):out+='<small>Aucun événement connu</small>'
            out+='</section>'
        if not days:out+='<p>Aucun événement connu pour cette période.</p>'
        out+='</div>'
    out+='</section>'
    if grille:   # 5.6.97 (§ 14) : même contenu qu'avant, replié sous la grille ; rien n'est retiré
        return (grille+'<details class="ag97-gerer ag97-detaillee"><summary>Vue détaillée de la semaine : dossiers reliés, modification en ligne, '
                'ajout dans plusieurs agendas, tâches à programmer, réglages</summary>'+out+'</details>')
    return out

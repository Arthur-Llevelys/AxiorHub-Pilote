"""Poste de pilotage « Aujourd'hui » (AxiorHub 5.3.0).

Un seul écran centré sur l'agent :
- en haut, la zone d'instruction (texte, dictée, pièces jointes) : l'agent devine le dossier, l'avocat peut le corriger ; une demande de
  document part vers la rédaction (docrequest520), une question vers l'assistant ; l'agent répond dans le fil et poursuit son travail
  automatique ;
- trois colonnes : « À relire » (brouillons et documents, ouverts dans un panneau latéral, sans changer de page), « Ce que fait l'agent »
  (en cours, fait, bloqué avec le motif et l'action), « Ma journée » (agenda, Tâches Nextcloud, tableau Deck) ;
- les routines (briefing, tri, bilan, documents à préparer) en onglets, et l'apprentissage du style.

Lecture seule par défaut : seules les actions explicites écrivent (demande, relecture, tâche cochée, réglages Deck/Tâches).
Toutes les valeurs affichées sont échappées ; le navigateur reçoit des fragments HTML construits ici.
"""
from datetime import date, datetime, time as dtime, timedelta, timezone
from html import escape as e
import json
from pathlib import PurePosixPath
import re
import time
from urllib.parse import urlencode
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .common import Stop, clean_path, digest, fold, load_matters, matter_display, under
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)

DOC_VERBS = ('prepare', 'redige', 'rediger', 'ecris', 'ecrire', 'etablis', 'etablir', 'fais', 'faire', 'drafte', 'propose un projet', 'genere', 'produis')
TYPE_LABELS = {'conclusions': 'Conclusions', 'assignation': 'Acte de procédure', 'courrier': 'Courrier', 'courriel': 'Projet de courriel',
               'mise_en_demeure': 'Mise en demeure', 'contrat': 'Contrat', 'note': 'Note', 'compte_rendu': 'Compte rendu'}
TYPE_CLASS = {'Courriel': 'mail', 'Conclusions': 'proc', 'Acte de procédure': 'proc', 'Courrier': 'corr', 'Projet de courriel': 'corr',
              'Mise en demeure': 'corr', 'Compte rendu': 'corr', 'Contrat': 'conseil', 'Note': 'conseil'}
NOISE = {'live_calendar430', 'live_documents430', 'health', 'snapshot_metrics420', 'automation_setting', 'deck530_sync', 'verify_deliverable420',
         'refresh_operational_memory', 'sync_legal_memory', 'extract_facts460', 'build_daily_dashboard', 'memory_all', 'index_all', 'monitor_all',
         'autonomy_mail_sweep', 'sync', 'discover'}   # 5.6.71 : la préparation des réponses figure dans « Fait » quand elle a produit
NOISE |= {'synchro_livrables5689', 'controle_livrable5689'}   # 5.6.89 : tenue du registre des livrables, sans production
MAIL_KINDS = {'run', 'live_mail430'}


def ensure_schema(desk):
    desk.db.executescript('''
    CREATE TABLE IF NOT EXISTS cockpit530_messages(id INTEGER PRIMARY KEY, role TEXT NOT NULL, text TEXT NOT NULL, matter TEXT NOT NULL,
      ref TEXT NOT NULL, created TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cockpit530_reviewed(item TEXT PRIMARY KEY, decision TEXT NOT NULL, title TEXT NOT NULL, at TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS cockpit5624_dismissed(job INTEGER PRIMARY KEY, at TEXT NOT NULL);
    ''')
    desk.db.commit()


def tz(desk):
    try:
        return ZoneInfo(juridiction56120.fuseau(desk))
    except ZoneInfoNotFoundError:
        return timezone.utc


def _labels(desk):
    try:
        return {m['id']: matter_display(m) for m in load_matters(desk.c)}
    except Stop:
        return {}


def _matters(desk):
    try:
        return {m['id']: m for m in load_matters(desk.c)}
    except Stop:
        return {}


def _reason(code):
    from .web520 import _reason as r
    return r(code)


def _local(desk, stamp, fmt='%H:%M'):
    try:
        value = datetime.fromisoformat(str(stamp))
        if not value.tzinfo:
            value = value.replace(tzinfo=timezone.utc)
        local = value.astimezone(tz(desk))
        today = datetime.now(tz(desk)).date()
        if local.date() == today:
            return local.strftime(fmt)
        if local.date() == today - timedelta(days=1):
            return 'hier ' + local.strftime(fmt)
        return local.strftime('%d/%m ') + local.strftime(fmt)
    except (TypeError, ValueError):
        return ''


def _ago(seconds):
    seconds = max(0, int(seconds))
    if seconds < 90:
        return 'à l’instant'
    if seconds < 5400:
        return 'depuis %d min' % (seconds // 60)
    return 'depuis %d h' % (seconds // 3600)


# ======================================================================================== dossier deviné
def guess(desk, text):
    from .docrequest520 import find_matter
    text = str(text or '')[:4000]
    if len(text.strip()) < 3:
        return {'matter': '', 'label': '', 'how': 'en attente', 'candidates': []}
    from . import maildigest562
    if maildigest562.detect(text, datetime.now(tz(desk)).date()):
        return {'matter': '', 'label': '', 'how': 'question sur les courriels reçus : tout le cabinet', 'candidates': []}
    matter, candidates = find_matter(desk, text)
    if matter:
        return {'matter': matter['id'], 'label': matter_display(matter), 'how': 'deviné par l’agent', 'candidates': []}
    return {'matter': '', 'label': '', 'how': 'à préciser' if candidates else 'en attente',
            'candidates': [{'id': m['id'], 'label': matter_display(m)} for m in candidates[:6]]}


def is_document_request(text):
    from .docrequest520 import guess_kind
    f = ' ' + re.sub(r'[^a-z0-9]+', ' ', fold(text)) + ' '
    verb = any(' %s ' % v in f or f.lstrip().startswith(v + ' ') for v in DOC_VERBS)
    return verb and guess_kind(text) != 'auto'


# ======================================================================================== conversation
def ask(desk, data):
    ensure_schema(desk)
    text = re.sub(r'[ \t]+', ' ', str(data.get('text') or '')).strip()
    if not 3 <= len(text) <= 4000:
        raise Stop('instruction_vide_ou_trop_longue')
    files = [str(x) for x in (data.get('attachments') or []) if x][:3] if isinstance(data.get('attachments'), list) else []
    chosen = str(data.get('matter') or '')
    matters = _matters(desk)
    if chosen and chosen not in matters:
        raise Stop('dossier_absent')
    if str(data.get('mode') or '') != 'document' and not files:
        from . import maildigest562
        digest = maildigest562.answer(desk, text, matter=chosen)
        if digest is not None:
            now = desk.now()
            desk.db.execute('INSERT INTO cockpit530_messages(role,text,matter,ref,created) VALUES(?,?,?,?,?)', ('user', text, chosen, '', now))
            desk.db.execute('INSERT INTO cockpit530_messages(role,text,matter,ref,created) VALUES(?,?,?,?,?)', ('agent', digest, chosen, '', now))
            desk.db.commit()
            desk.audit('cockpit530_instruction', {'matter': chosen, 'kind': 'resume_courriels', 'attachments': 0})
            return {'message': 'Résumé des courriels prêt.', 'matter': chosen, 'ref': ''}
    g = guess(desk, text)
    mid = chosen or g['matter']
    label = matter_display(matters[mid]) if mid else ''
    if str(data.get('mode') or '') == 'document' or is_document_request(text):
        from . import docrequest520 as dr
        out = dr.submit(desk, text, mid, 'auto', '', files)
        ref = 'docreq:' + out['request']
        reply = ('Compris. Je travaille dans le dossier « %s » : lecture des pièces, des courriels et de l’agenda du dossier%s. '
                 'Le projet arrivera dans « À relire ».' % (label, (' et de %d pièce(s) jointe(s)' % len(files)) if files else '')) if mid else \
            'Compris. Je cherche d’abord le dossier concerné ; s’il y a un doute, je vous demanderai de le préciser.'
    else:
        from .integration import submit_question
        out = submit_question(desk, text, mid, attachment_ids=files)
        ref = 'ask:%s:%s' % (out['thread_id'], out['message_id'])
        reply = 'Je regarde%s et je vous réponds ici.' % ((' dans le dossier « %s »' % label) if mid else ' dans l’ensemble du cabinet')
    now = desk.now()
    desk.db.execute('INSERT INTO cockpit530_messages(role,text,matter,ref,created) VALUES(?,?,?,?,?)', ('user', text, mid, '', now))
    desk.db.execute('INSERT INTO cockpit530_messages(role,text,matter,ref,created) VALUES(?,?,?,?,?)', ('agent', reply, mid, ref, now))
    desk.db.commit()
    desk.audit('cockpit530_instruction', {'matter': mid, 'kind': ref.split(':', 1)[0], 'attachments': len(files)})
    return {'message': 'Instruction transmise à l’agent.', 'matter': mid, 'ref': ref}


def _follow_up(desk, prefix, ref):
    """Suite donnée par l'agent : (html, en attente ?)."""
    kind, _, rest = ref.partition(':')
    if kind == 'docreq':
        row = desk.db.execute('SELECT * FROM docreq520 WHERE id=?', (rest,)).fetchone()
        if not row:
            return '', False
        res = json.loads(row['result'] or '{}')
        if row['status'] == 'cree':
            name = PurePosixPath(row['path']).name
            # 5.6.5 : où le document a été enregistré (dossier › sous-dossier) et modification directe dans Nextcloud.
            root = (_matters(desk).get(row['matter']) or {}).get('path', '')
            rel = row['path'][len(root):].lstrip('/') if root and row['path'].startswith(root) else row['path']
            folder = str(PurePosixPath(rel).parent)
            where = _labels(desk).get(row['matter'], '') + ((' › ' + folder.replace('/', ' › ')) if folder not in ('', '.') else '')
            return ('Document « %s » prêt : il vous attend dans « À relire ». Enregistré dans %s. <button type="button" class="ax-btn ghost c530-small" data-open-path="%s" '
                    'data-open-matter="%s">Modifier le document</button> <a href="%s">Éditeur AxiorHub</a>' % (
                e(name), e(where or 'le dossier'), e(row['path'], quote=True), e(row['matter'], quote=True),
                e(prefix + '/documents/edit?' + urlencode({'path': row['path'], 'matter': row['matter']})))), False
        if row['status'] == 'dossier_a_choisir':
            cands = ', '.join(c['label'] for c in res.get('candidates', [])[:4])
            return e('Je n’ai pas trouvé le dossier avec certitude%s. Précisez-le avec « Corriger » puis renvoyez la demande.' % (
                (' (peut-être : %s)' % cands) if cands else '')), False
        if row['status'] == 'echec':
            return e('Je n’ai pas pu préparer ce document : %s' % _reason(res.get('error', 'action_interrompue'))), False
        if row['status'] == 'annule':
            return e('Demande arrêtée à votre demande.'), False
        return e('Rédaction en cours…' if row['status'] == 'en_cours' else 'En file d’attente…'), True
    if kind == 'ask':
        thread, _, mid = rest.partition(':')
        try:
            mid = int(mid)
        except ValueError:
            return '', False
        from .fils134 import fils
        answer = fils(desk).execute("SELECT content,status FROM assistant_messages WHERE thread_id=? AND id>? AND role='assistant' ORDER BY id LIMIT 1",
                                 (thread, mid)).fetchone()
        if answer:
            text = answer['content'] or ''
            return e(text[:3000] + ('…' if len(text) > 3000 else '')), False
        q = fils(desk).execute('SELECT status FROM assistant_messages WHERE id=?', (mid,)).fetchone()
        if q and q['status'] == 'cancelled':
            return e('Question arrêtée à votre demande.'), False
        if q and q['status'] == 'error':
            return e('Je n’ai pas pu répondre (voir « Pourquoi rien n’est produit ? »).'), False
        return e('Je cherche…'), True
    return '', False


def thread_html(desk, prefix):
    ensure_schema(desk)
    rows = list(reversed(desk.db.execute('SELECT * FROM cockpit530_messages ORDER BY id DESC LIMIT 8').fetchall()))
    out, waiting = [], False
    if not rows:
        greeting = greeting_text(desk)
        out.append('<div class="c530-msg agent"><p>%s</p></div>' % e(greeting))
    for r in rows:
        if r['role'] == 'user':
            out.append('<div class="c530-msg me"><p>%s</p></div>' % e(r['text']))
            continue
        extra, pending = _follow_up(desk, prefix, r['ref']) if r['ref'] else ('', False)
        waiting = waiting or pending
        stop = ('<button type="button" class="ax-btn ghost c530-small c561-stop" data-stop="%s">Arrêter</button>' % e(r['ref'], quote=True)) if pending else ''
        out.append('<div class="c530-msg agent"><p>%s</p>%s%s</div>' % (e(r['text']), ('<p class="c530-follow%s">%s</p>' % (' pending' if pending else '', extra)) if extra else '', stop))
    tools = ('<div class="c561-thread-tools"><button type="button" class="ax-btn ghost c530-small" data-clear="1" title="Efface les messages affichés ; '
             'les travaux et documents ne sont pas touchés">Effacer la discussion</button></div>') if rows else ''
    return '%s<div class="c530-thread" data-waiting="%s" aria-live="polite">%s</div>' % (tools, '1' if waiting else '0', ''.join(out))


def job_of(desk, ref):
    """Travail de la file correspondant à une demande du fil (« docreq:… » ou « ask:… »), ou 0."""
    kind, _, rest = str(ref or '').partition(':')
    if kind == 'docreq':
        row = desk.db.execute('SELECT job_id FROM docreq520 WHERE id=?', (rest,)).fetchone() if _table(desk, 'docreq520') else None
        return int(row['job_id'] or 0) if row else 0
    if kind == 'ask':
        try:
            mid = int(rest.partition(':')[2])
        except ValueError:
            return 0
        from .fils134 import fils, travail_lie
        row = fils(desk).execute('SELECT job_id FROM assistant_messages WHERE id=?', (mid,)).fetchone()
        return int(travail_lie(desk, mid, row['job_id']) or 0) if row else 0
    return 0


def stop(desk, data):
    """Arrête la tâche demandée dans le fil : annulée si elle attend, arrêt demandé si elle a commencé."""
    ref = str(data.get('ref') or '')
    job = job_of(desk, ref)
    if not job:
        raise Stop('travail_invalide')
    try:
        out = desk.cancel_job(job)
    except Stop as ex:
        if str(ex) == 'operation_deja_terminee':
            return {'message': 'Cette tâche est déjà terminée.'}
        raise
    if out.get('already') and out['status'] == 'cancelled':   # 5.6.43 : second arrêt, annulation idempotente
        return {'message': 'Cette tâche est déjà terminée.'}
    from . import fils134
    kind, _, rest = ref.partition(':')
    if out['status'] == 'cancelled':
        if kind == 'docreq':
            desk.db.execute("UPDATE docreq520 SET status='annule', updated=? WHERE id=?", (desk.now(), rest))
        else:
            fils134.fils(desk).execute("UPDATE assistant_messages SET status='cancelled', updated=? WHERE id=?", (desk.now(), int(rest.partition(':')[2])))
        fils134.valider(desk)
        return {'message': 'Tâche arrêtée avant son démarrage.'}
    return {'message': 'Arrêt demandé : le travail en cours s’arrête sans être relancé (un document déjà déposé reste conservé).'}


def clear(desk):
    """Efface la discussion affichée (les travaux, documents et brouillons ne sont pas touchés)."""
    ensure_schema(desk)
    n = desk.db.execute('DELETE FROM cockpit530_messages').rowcount
    desk.db.commit()
    desk.audit('cockpit530_discussion_effacee', {'messages': n})
    return {'message': 'Discussion effacée.'}


def cancel(desk, data):
    """Annule un travail depuis son détail (« Ce que fait l'agent »)."""
    try:
        jid = int(data.get('job'))
    except (TypeError, ValueError):
        raise Stop('travail_invalide') from None
    out = desk.cancel_job(jid)
    return {'message': 'Travail annulé.' if out['status'] == 'cancelled' else 'Arrêt demandé : le travail en cours s’arrête sans être relancé.'}


def greeting_text(desk):
    since = (datetime.now(timezone.utc) - timedelta(hours=16)).isoformat()
    try:
        from .state import State
        examined = State(desk.c['state_dir']).db.execute('SELECT COUNT(*) FROM messages WHERE updated>=?', (since,)).fetchone()[0]
    except Exception:
        examined = 0
    items = review_items(desk, cached_only=True)
    mails = sum(1 for x in items if x['type'] == 'Courriel')
    docs = sum(1 for x in items if x['type'] not in ('Courriel', 'Note interne'))
    return ('Bonjour Maître. Depuis hier soir : %d courriel(s) analysé(s) ; %d brouillon(s) et %d document(s) à relire. '
            'Donnez-moi une instruction, ou laissez-moi continuer seul.' % (examined, mails, docs))


# ======================================================================================== à relire
def _drafts(desk, refresh=True):
    cache = desk.settings('cockpit530:drafts', None) or {}
    if refresh and time.time() - float(cache.get('at', 0)) > 120:
        try:
            from . import drafts440
            listing = drafts440.list_drafts(desk.c['mail'], 40)
            # 5.6.66 : aussi les réponses en attente sans marque de l'agent (brouillon réenregistré par la messagerie, qui retire
            # l'en-tête X-AxiorHub) : une réponse préparée ne disparaît plus d'Aujourd'hui.
            cache = {'at': time.time(), 'ok': True, 'validity': listing['uidvalidity'],
                     'items': [{**{k: x.get(k, '') for k in ('uid', 'subject', 'to', 'date', 'agent_key', 'message_id', 'in_reply_to')},
                                'agent': bool(x.get('agent'))}
                               for x in listing['items'] if x.get('agent') or x.get('in_reply_to')
                               or str(x.get('message_id', '')).startswith('axiorhub-')]}
        except Exception:
            # 5.6.62 : messagerie injoignable — nouvel essai dans 10 min (et non 2) : le worker ne reste pas bloqué jusqu'à 45 s toutes les 2 min
            cache = {**cache, 'at': time.time() + 480, 'ok': False}
        desk.setting('cockpit530:drafts', cache)
    return cache


def _draft_matter(desk, d):
    """Dossier d'un brouillon de l'agent : clé du courriel d'origine (état local, lien courriel-dossier), sinon courriel auquel il répond."""
    keys = []
    if d.get('agent_key'):
        keys.append(str(d['agent_key']).strip())
    mids = [m for m in (d.get('message_id'), d.get('in_reply_to')) if m]
    try:
        from .state import State
        st = State(desk.c['state_dir'])
        for m in mids:
            for form in {m.strip('<>'), '<' + m.strip('<>') + '>'}:
                row = st.db.execute('SELECT key FROM messages WHERE draft_mid=? OR mid=? LIMIT 1', (form, form)).fetchone()
                if row:
                    keys.append(row[0])
    except Exception:
        pass
    for key in keys:
        for sql in ('SELECT matter FROM work_items WHERE mail_key=?', "SELECT matter FROM portfolio_mail_links WHERE mail_key=? AND matter<>'' LIMIT 1"):
            try:
                row = desk.db.execute(sql, (key,)).fetchone()
            except Exception:
                row = None
            if row and row[0]:
                return row[0]
    for m in mids:
        for form in {m.strip('<>'), '<' + m.strip('<>') + '>'}:
            try:
                row = desk.db.execute("SELECT matter FROM portfolio_mail_links WHERE message_id=? AND matter<>'' LIMIT 1", (form,)).fetchone()
            except Exception:
                row = None
            if row:
                return row[0]
    # 5.6.66 : brouillon d'un avis de procédure (« Avis de renvoi – … ») : sa clé est tirée de l'avis, qui connaît son dossier
    agent_keys = {k for k in keys if k}
    if agent_keys:
        try:
            from .common import digest
            for row in desk.db.execute('SELECT id,matter FROM notices440 ORDER BY updated DESC LIMIT 500').fetchall():
                if digest('notice-draft440|' + row['id']) in agent_keys and row['matter']:
                    return row['matter']
        except Exception:   # noqa: BLE001 — table absente
            pass
    return ''


NOTE_PREFIXES = ('[À traiter]', '[Projet]')


def is_internal_note(desk, d):
    """5.6.66 : brouillon de note interne — adressé au seul cabinet, ou titré « [À traiter] » / « [Projet] » par l'agent."""
    subject = str(d.get('subject') or '').strip()
    if d.get('agent', True) and subject.startswith(NOTE_PREFIXES):
        return True
    from email.utils import getaddresses
    from .mailbox import own_addresses
    own = {a.lower() for a in own_addresses(desk.c.get('mail', {}))}
    to = [a.lower() for _, a in getaddresses([str(d.get('to') or '')]) if a]
    return bool(to) and all(a in own for a in to)


def review_items(desk, cached_only=False):
    ensure_schema(desk)
    labels, matters = _labels(desk), _matters(desk)
    done = {r[0] for r in desk.db.execute('SELECT item FROM cockpit530_reviewed')}
    out = []
    cache = _drafts(desk, refresh=not cached_only)
    try:   # 5.6.100 (R04) : chaque brouillon contrôlé sur son origine pour la personne de la requête, avant titres et compteurs
        from .acces_courriel56100 import filtrer_brouillons_caches
        brouillons = filtrer_brouillons_caches(desk, None, desk.c.get('mail') or {}, cache.get('validity', ''), cache.get('items', []))
    except Stop:   # contrôle en panne : la source est masquée, jamais montrée sans contrôle
        brouillons = []
    for d in brouillons:
        try:   # 5.6.89 (B01) : une ligne mal formée n'emporte pas les suivantes
            item = 'mail:%s:%s' % (cache.get('validity', ''), d['uid'])
            if item in done:
                continue
            mid = _draft_matter(desk, d)
            internal = is_internal_note(desk, d)   # 5.6.66 : note interne (adressée au cabinet) ≠ courriel à envoyer
            out.append({'id': item, 'type': 'Note interne' if internal else 'Courriel', 'title': d['subject'] or '(sans objet)', 'matter': mid,
                        'matter_label': labels.get(mid, ''), 'when': d.get('date', ''), 'to': d.get('to', ''), 'internal': internal,
                        'agent': d.get('agent', True), 'uid': d.get('uid', ''), 'validity': cache.get('validity', ''),
                        'dest': 'Brouillons (messagerie) — à %s' % (d.get('to') or 'destinataire')})
        except (KeyError, TypeError, AttributeError) as ex:
            desk.audit('cockpit530_brouillon_illisible', {'ligne': str(d.get('uid', ''))[:40] if isinstance(d, dict) else '', 'cause': type(ex).__name__})
    from . import livrables5689   # 5.6.89 (B01, B02, B03) : les documents viennent du registre commun, lu par Aujourd'hui, Produire et Dossier
    out += livrables5689.a_relire(desk, labels, matters)
    out.sort(key=lambda x: str(x['when']), reverse=True)
    return out


def review_html(desk, prefix):
    items = review_items(desk)
    note = '' if desk.settings('cockpit530:drafts', {}).get('ok', True) else '<p class="c530-note">Brouillons de la messagerie non lus pour l’instant (connexion).</p>'
    from . import livrables5689
    partial = any(s['state'] in ('unavailable', 'partial', 'stale') for s in livrables5689.etat_sources(desk))   # 5.6.89 (UX12) : jamais « Tout est relu » sur une lecture incomplète
    if partial:
        note += '<p class="c530-note">Liste incomplète : une source de documents n’a pas pu être lue entièrement.</p>'
    rows = ''.join(
        '<li class="c530-has-icons"><button type="button" class="c530-item" data-item="%s"><span class="c530-row"><span class="c530-type %s">%s</span><span class="c530-when">%s</span></span>'
        '<strong>%s</strong><span class="c530-sub">%s</span><span class="c530-dest">→ %s</span></button><span class="c530-icons">%s</span></li>' % (
            e(x['id'], quote=True), TYPE_CLASS.get(x['type'], 'doc'), e(x['type']), e(_local(desk, x['when'])), e(x['title']),
            e(x['matter_label'] or 'dossier non identifié'), e(x['dest']), _review_icons(x)) for x in items[:25])
    empty = '<p class="c530-empty">Rien à afficher pour l’instant, mais la liste est incomplète.</p>' if partial else '<p class="c530-empty">Tout est relu. L’agent vous préviendra ici du prochain projet.</p>'
    return ('<div class="c530-head"><h2 id="c530-t-review">À relire <span class="c530-count">%d</span></h2><span class="c530-hint">un clic pour ouvrir</span></div>%s%s') % (
        len(items), note, ('<ul class="c530-list">%s</ul>' % rows) if rows else empty)


ICONS = {'ignore': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 3l18 18M10.6 5.1A10 10 0 0 1 22 12a17 17 0 0 1-3.2 4.2M6.1 6.1A17 17 0 0 0 2 12s3.6 7 10 7a9.6 9.6 0 0 0 4-.9"/></svg>',
         'trash': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14"/></svg>',
         'edit': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M4 20h4L19 9l-4-4L4 16v4zM14 6l4 4"/></svg>',
         'add': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>',
         'stop': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="1"/></svg>',
         'pause': '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M8 5v14M16 5v14"/></svg>'}


def _icon(kind, label, attrs):
    """5.6.24 : petit bouton-icône accessible (libellé lu par les lecteurs d'écran et affiché au survol)."""
    return '<button type="button" class="c530-ico %s" title="%s" aria-label="%s"%s>%s</button>' % (
        kind, e(label, quote=True), e(label, quote=True), ''.join(' %s="%s"' % (k, e(str(v), quote=True)) for k, v in attrs.items()), ICONS[kind])


def _review_icons(x):
    out = _icon('ignore', 'Ignorer : retirer de « À relire » (rien n’est supprimé)', {'data-ignore': x['id']})
    if x.get('request') and x.get('path'):
        out += _icon('trash', 'Supprimer le fichier produit par l’agent (corbeille, restaurable)', {'data-trash': x['id'], 'data-name': x['title']})
    return out


def ignore_item(desk, data):
    """5.6.24 : retire un élément de « À relire » sans décision de relecture ni suppression."""
    x = _find(desk, str(data.get('item') or ''))
    desk.db.execute('INSERT OR REPLACE INTO cockpit530_reviewed VALUES(?,?,?,?)', (x['id'], 'ignore', ('%s — %s' % (x['title'], x['matter_label']))[:250], desk.now()))
    desk.db.commit()
    from . import livrables5689
    livrables5689.depuis_cockpit(desk, x['id'], 'ignore')
    desk.audit('cockpit5624_ignore', {'item': digest(x['id'])[:16]})
    return {'message': 'Retiré de « À relire ». Le fichier ou le brouillon reste en place.'}


def trash_item(desk, data):
    """5.6.24 : supprime un document PRODUIT PAR L'AGENT, seulement s'il est inchangé depuis son dépôt (empreinte), vers la corbeille Nextcloud
    ou la corbeille du dossier local (restaurable). Un document modifié par l'avocat n'est jamais supprimé ici."""
    import hashlib
    x = _find(desk, str(data.get('item') or ''))
    if not (x.get('request') and x.get('path')):
        raise Stop('suppression_reservee_aux_documents_de_l_agent')
    row = desk.db.execute('SELECT result,path FROM docreq520 WHERE id=?', (x['request'],)).fetchone()
    sha = json.loads(row['result'] or '{}').get('sha256', '') if row else ''
    if not row or row['path'] != x['path'] or not sha:
        raise Stop('empreinte_document_absente_suppression_refusee')
    from .document_projects import _dav
    client = _dav(desk)
    meta = client.stat(x['path'])
    if hashlib.sha256(client.download(meta)).hexdigest() != sha:
        raise Stop('document_modifie_depuis_depot_suppression_refusee')
    client.trash_file(x['path'], meta['etag'])
    desk.db.execute("UPDATE docreq520 SET status='supprime',updated=? WHERE id=?", (desk.now(), x['request']))
    desk.db.execute('INSERT OR REPLACE INTO cockpit530_reviewed VALUES(?,?,?,?)', (x['id'], 'supprime', ('%s — %s' % (x['title'], x['matter_label']))[:250], desk.now()))
    desk.db.commit()
    from . import livrables5689
    livrables5689.depuis_cockpit(desk, x['id'], 'supprime')
    desk.audit('cockpit5624_document_supprime', {'item': digest(x['id'])[:16], 'request': x['request']})
    return {'message': 'Document « %s » supprimé (corbeille, restaurable).' % x['title']}


def dismiss_job(desk, data):
    try:
        jid = int(data.get('job'))
    except (TypeError, ValueError):
        raise Stop('travail_invalide') from None
    if not desk.db.execute("SELECT 1 FROM jobs WHERE id=? AND status='error'", (jid,)).fetchone():
        raise Stop('travail_invalide')
    desk.db.execute('INSERT OR REPLACE INTO cockpit5624_dismissed VALUES(?,?)', (jid, desk.now()))
    desk.db.commit()
    return {'message': 'Blocage masqué de « Ce que fait l’agent ». Le travail reste consultable dans l’historique.'}


def _find(desk, item):
    for x in review_items(desk, cached_only=True):
        if x['id'] == item or ('path' in x and 'doc:' + digest(x['path'])[:24] == item):   # 5.6.89 : identité stable, ou chemin de la version courante
            return x
    raise Stop('element_a_relire_absent')


def item_html(desk, prefix, item):
    x = _find(desk, item)
    sources, actions, body, meta = [], '', '', ''
    if x['type'] == 'Courriel':
        from . import drafts440
        validity, uid = item.split(':')[1:3]
        d = drafts440.get_draft(desk.c['mail'], uid, validity)
        body = d['body']
        meta = '<p class="c530-meta">À : %s</p>' % e(d['to'])
        src = d.get('source') or {}
        if src:
            sources.append('Courriel de %s : « %s »' % (src['sender'], src['subject']))
            # 5.6.5 : le courriel d'origine est visible ici et s'ouvre dans la messagerie.
            meta += ('<details class="c565-origin" open><summary>Courriel d’origine : %s — %s</summary><p class="c530-meta">« %s »</p>'
                     '<pre class="c565-excerpt">%s</pre>%s</details>') % (
                e(src.get('sender', '')), e(_local(desk, src.get('date', ''), '%d/%m %H:%M')), e(src.get('subject', '')),
                e(str(src.get('text', ''))[:1500] + ('…' if len(str(src.get('text', ''))) > 1500 else '')),
                _mail_link(desk, src.get('mailbox', ''), src.get('uid', ''), 'show', 'Ouvrir le courriel d’origine dans la messagerie'))
        revise = bool(src.get('key'))
        actions = ('<a class="ax-btn ghost" href="%s">Ouvrir dans « À relire »</a>' % e(prefix + '/a-relire?' + urlencode({'uid': d.get('uid', uid)})) +
                   _mail_link(desk, desk.c['mail'].get('drafts', 'Drafts'), d.get('uid', uid), 'edit', 'Brouillon dans la messagerie') +
                   '<button type="button" class="ax-btn" data-act="relu">Marquer comme relu</button>')
        hidden = '<input type="hidden" name="key" value="%s">' % e(d['source']['key'], quote=True) if revise else ''
    else:
        from .document_projects import _dav
        from .documents import extract
        client = _dav(desk)
        try:
            raw = client.download({**client.stat(x['path']), 'path': x['path']})
        except Stop as ex:
            # 5.6.11 : un document déplacé ou supprimé dans Nextcloud s'explique au lieu d'afficher « http 404 ».
            missing = str(ex) in ('http_404', 'fichier_nextcloud_introuvable')
            return ('<div class="c530-drawer-head"><span class="c530-type doc">%s</span><h2 id="c530-drawer-title">%s</h2><p class="c530-sub">%s</p></div>'
                    '<div class="c530-drawer-body"><p class="notice">%s</p><p class="c530-meta">Emplacement attendu : %s</p></div>'
                    '<div class="c530-drawer-foot" data-item="%s"><div class="c530-actions"><button type="button" class="ax-btn ghost" data-act="ecarte">Ignorer</button></div></div>') % (
                e(x['type']), e(x['title']), e(x['matter_label'] or 'dossier non identifié'),
                e('Ce document n’est plus à cet emplacement dans Nextcloud (déplacé, renommé ou supprimé). S’il a été rangé ailleurs, rien n’est perdu ; sinon, demandez-le à nouveau.'
                  if missing else 'Nextcloud n’a pas pu fournir ce document (%s). Réessayez dans un instant.' % str(ex).replace('_', ' ')),
                e(x['path']), e(item, quote=True))
        text = extract(raw, PurePosixPath(x['path']).name, {**desk.c.get('documents', {}), 'max_document_chars': 60000})
        body = text if isinstance(text, str) else text.get('text', '')
        if x.get('request'):
            row = desk.db.execute('SELECT result FROM docreq520 WHERE id=?', (x['request'],)).fetchone()
            res = json.loads(row['result'] or '{}') if row else {}
            sources += ['Sources citées : ' + ', '.join(res.get('sources', [])[:12])] if res.get('sources') else []
            sources += ['À compléter : ' + ' ; '.join(res.get('to_complete', [])[:8])] if res.get('to_complete') else []
            sources += res.get('notes', [])[:3]
        url = ''
        try:
            url = client.file_web_url(x['path'])
        except Exception:
            pass
        # 5.6.5 : emplacement exact du document et modification directe (Nextcloud / OnlyOffice en premier).
        folder = str(PurePosixPath(x['dest']).parent) if '/' in x['dest'] else ''
        meta = ('<p class="c565-where"><strong>Emplacement :</strong> %s%s › <strong>%s</strong></p>' % (
            e(x['matter_label'] or 'dossier non identifié'), (' › ' + e(folder.replace('/', ' › '))) if folder and folder != '.' else '',
            e(PurePosixPath(x['path']).name)))
        actions = (('<a class="ax-btn" target="_blank" rel="noopener noreferrer" href="%s">Modifier le document</a>' % e(url, quote=True)) if url.startswith('https://') else
                   '<button type="button" class="ax-btn" data-open-path="%s" data-open-matter="%s">Modifier le document</button>' % (
                       e(x['path'], quote=True), e(x['matter'], quote=True))) + (
                   '<a class="ax-btn ghost" href="%s">Éditeur AxiorHub</a>' % e(prefix + '/documents/edit?' + urlencode({'path': x['path'], 'matter': x['matter']}))) + (
                   '<button type="button" class="ax-btn ghost" data-act="valide">Valider le projet</button>')
        revise, hidden = True, ''
    revise_html = ('<div class="c530-revise">%s<label class="c530-sr" for="c530-rev">Faire modifier par l’IA</label><input id="c530-rev" name="instruction" maxlength="2000" '
                   'placeholder="Faire modifier par l’IA : ex. ton plus ferme, ajouter la date d’audience"><button type="button" class="ax-btn ghost" data-act="revise">'
                   'Nouvelle version</button></div>' % hidden) if revise else ''
    return ('<div class="c530-drawer-head"><span class="c530-type %s">%s</span><h2 id="c530-drawer-title">%s</h2><p class="c530-sub">%s</p><p class="c530-meta">Enregistré : %s</p>%s</div>'
            '<div class="c530-drawer-body"><div class="c530-doc">%s</div>%s</div>'
            '<div class="c530-drawer-foot" data-item="%s">%s<div class="c530-actions">%s<button type="button" class="ax-btn ghost" data-act="ecarte">Ignorer</button></div></div>') % (
        TYPE_CLASS.get(x['type'], 'doc'), e(x['type']), e(x['title']), e(x['matter_label'] or 'dossier non identifié'), e(x['dest']), meta,
        e(body[:15000] + ('\n…' if len(body) > 15000 else '')),
        ('<h3>Sources</h3><ul>%s</ul>' % ''.join('<li>%s</li>' % e(s) for s in sources)) if sources else '',
        e(item, quote=True), revise_html, actions)


def _mail_link(desk, mailbox, uid, action, label):
    """Lien Roundcube vers un message précis (lecture du courriel d'origine ou édition du brouillon) ; rien si le webmail n'est pas configuré."""
    from urllib.parse import quote
    try:
        from .workstation import external_links
        base = external_links(desk).get('roundcube') or ''
    except Exception:
        base = ''
    uid = re.sub(r'\D', '', str(uid or ''))[:12]
    if not base.startswith('https://') or not uid or not mailbox:
        return ''
    url = '%s?_task=mail&_mbox=%s&_uid=%s&_action=%s' % (base.split('?', 1)[0], quote(str(mailbox), safe=''), uid, action)
    return '<a class="ax-btn ghost" target="_blank" rel="noopener noreferrer" href="%s">%s</a>' % (e(url, quote=True), e(label))


def review(desk, data):
    item, decision = str(data.get('item') or ''), str(data.get('decision') or '')
    if decision not in ('valide', 'relu', 'ecarte'):
        raise Stop('decision_invalide')
    x = _find(desk, item)
    desk.db.execute('INSERT OR REPLACE INTO cockpit530_reviewed VALUES(?,?,?,?)', (item, decision, ('%s — %s' % (x['title'], x['matter_label']))[:250], desk.now()))
    desk.db.commit()
    from . import livrables5689
    livrables5689.depuis_cockpit(desk, x['id'], decision)   # 5.6.89 (B02) : la relecture porte sur le document et sa version, pas sur son chemin
    if x.get('request'):   # 5.6.14 (C12) : validation attachée au hash du contenu
        try:
            from .pilote5613 import record_validation
            row = desk.db.execute('SELECT result FROM docreq520 WHERE id=?', (x['request'],)).fetchone()
            sha = json.loads(row['result'] or '{}').get('sha256', '') if row else ''
            record_validation(desk, item, x.get('path', ''), sha, decision)
        except Exception:
            pass
    try:
        from .learning410 import record_review
        record_review(desk, item, x['matter'], 'mail_drafting' if x['type'] == 'Courriel' else 'document_drafting',
                      {'valide': 'accepted', 'relu': 'accepted', 'ecarte': 'rejected'}[decision])
    except Exception:
        pass
    desk.audit('cockpit530_relecture', {'item': digest(item)[:16], 'decision': decision})
    msg = {'valide': 'Projet validé. Il passe dans « Fait ».', 'relu': 'Brouillon marqué comme relu ; il reste dans votre dossier Brouillons.',
           'ecarte': 'Projet écarté. L’agent en tiendra compte. (Le fichier ou le brouillon n’est pas supprimé.)'}[decision]
    return {'message': msg}


def revise(desk, data):
    item, instruction = str(data.get('item') or ''), re.sub(r'\s+', ' ', str(data.get('instruction') or '')).strip()
    if not 3 <= len(instruction) <= 2000:
        raise Stop('instruction_vide_ou_trop_longue')
    x = _find(desk, item)
    if x['type'] == 'Courriel':
        key = str(data.get('key') or '')
        if not re.fullmatch(r'[0-9a-f]{64}', key):
            raise Stop('courriel_source_introuvable')
        job = desk.enqueue('prepare_reply', {'key': key, 'instruction': instruction, 'pieces_jointes': 'oui'})   # 5.6.102 (lot P) : pièces jointes lues
        return {'message': 'Nouveau brouillon demandé (travail n° %d). L’ancien reste dans Brouillons.' % job}
    from . import docrequest520 as dr
    if x.get('request'):
        out = dr.submit(desk, instruction, '', 'auto', x['request'])
    else:
        out = dr.submit(desk, instruction, x['matter'], 'auto', '', None, x['path'])
    ensure_schema(desk)
    desk.db.execute('INSERT INTO cockpit530_messages(role,text,matter,ref,created) VALUES(?,?,?,?,?)',
                    ('agent', 'Nouvelle version de « %s » demandée : %s' % (x['title'], instruction), x['matter'], 'docreq:' + out['request'], desk.now()))
    desk.db.commit()
    return {'message': 'Nouvelle version demandée : elle arrivera dans « À relire », à côté de l’original.'}


# ======================================================================================== ce que fait l'agent
def business_state(kind, status, result=None, priority=None):
    from .etat5657 import business_state as _bs
    return _bs(kind, status, result, priority)


def feed(desk):
    from .web import JOB_LABELS
    from . import queue521
    labels = _labels(desk)
    from . import activite5671   # 5.6.71 : à quoi sert chaque travail, ce qu'il a produit ; travaux techniques non listés
    from . import travaux5689    # 5.6.89 (chap. 20) : même lecture des états que l'en-tête et la file
    label = lambda k: 'Analyse des nouveaux courriels' if k in MAIL_KINDS else (activite5671.ORCHESTRATOR_LABEL if k == 'orchestrator_mail_sweep' else JOB_LABELS.get(k, k))
    out = {'en_cours': [], 'fait': [], 'bloque': []}
    ensure_schema(desk)   # 5.6.24 : table des blocages masqués

    def matter_of(raw):
        try:
            args = json.loads(raw or '{}')
            if not isinstance(args, dict):
                return ''
            what = _what(desk, args)
            where = labels.get(str(args.get('matter', '')), '')
            return ' — '.join(x for x in (where, what) if x)
        except ValueError:
            return ''
    for r in desk.db.execute("SELECT id,kind,args,status,created,started,priority,result,stop_reason,blocked_by,not_before FROM jobs WHERE status IN ('running','pending','cancel_requested','suspended') "
                             "ORDER BY CASE status WHEN 'running' THEN 0 WHEN 'cancel_requested' THEN 1 WHEN 'pending' THEN 2 ELSE 3 END, priority, id LIMIT 40"):
        if r['kind'] in NOISE or r['kind'] == 'orchestrator_mail_sweep' or activite5671.hidden(r['kind'], r['args']):
            continue
        view = travaux5689.projection(desk, r)
        out['en_cours'].append({'job': r['id'], 'status':r['status'], 'etat': view['label'], 'code_etat': view['etat'], 'text': label(r['kind']),
                                'matter': matter_of(r['args']), 'running': r['status'] in ('running','cancel_requested'),
                                'when': ('arrêt demandé' if r['status']=='cancel_requested' else ('suspendu (pause de l’IA)' if r['status']=='suspended' else
                                         (_ago(queue521._age_seconds(r['started'] or r['created'])) if r['status'] == 'running' else 'en attente depuis ' + view['duree']))),
                                'detail': ' · '.join(x for x in ((view['etape'] if r['status'] == 'running' and view['etape'] else activite5671.purpose(r['kind'])), travaux5689.phrase_attente(view)) if x)})
        if len(out['en_cours']) >= 8:
            break
    since = (datetime.now(timezone.utc) - timedelta(hours=24)).isoformat()
    for r in desk.db.execute("SELECT id,kind,args,finished,result FROM jobs WHERE status='done' AND finished>=? ORDER BY id DESC LIMIT 60", (since,)):
        if r['kind'] in NOISE or activite5671.hidden(r['kind'], r['args']) or len(out['fait']) >= 10:
            continue
        msg = desk.db.execute('SELECT business_message,status FROM production_deliverables_v420 WHERE job_id=? ORDER BY updated DESC LIMIT 1', (r['id'],)).fetchone() \
            if _table(desk, 'production_deliverables_v420') else None
        try:
            shown, detail = activite5671.done_detail(r['kind'], r['result'])
        except (ValueError, TypeError):
            shown, detail = True, ''
        if not shown:
            continue
        out['fait'].append({'job': r['id'], 'text': msg['business_message'] if msg else label(r['kind']), 'matter': matter_of(r['args']), 'when': _local(desk, r['finished']),
                            'detail': detail, 'etat': travaux5689.etat(r['kind'], 'done', r['result'], verified=bool(msg and msg['status'] == 'verified'))[1]})
    for r in desk.db.execute("SELECT id,kind,args,priority,finished,result FROM jobs WHERE status='error' AND finished>=? ORDER BY id DESC LIMIT 40", (since,)):
        try:
            code = json.loads(r['result'] or '{}').get('erreur', 'action_interrompue')
        except ValueError:
            code = 'action_interrompue'
        if r['kind'] in NOISE or r['kind'] == 'orchestrator_mail_sweep' or (code == queue521.INTERRUPTED and queue521.automatic(r['kind'], r['priority'])) \
                or desk.db.execute('SELECT 1 FROM cockpit5624_dismissed WHERE job=?', (r['id'],)).fetchone():
            continue
        out['bloque'].append({'job': r['id'], 'text': label(r['kind']), 'matter': matter_of(r['args']), 'when': _local(desk, r['finished']), 'detail': _reason(code),
                              'etat': travaux5689.etat(r['kind'], 'error', r['result'], r['priority'])[1],
                              'retry': r['id'] if r['kind'] not in ('automation_setting',) else 0})
    try:
        from .state import State
        n = State(desk.c['state_dir']).db.execute("SELECT COUNT(*) FROM messages WHERE status='review' AND updated>=? AND "
                                                  "(reason LIKE '%correspondant%' OR reason LIKE '%dossier%')", (since,)).fetchone()[0]
        if n:
            out['bloque'].insert(0, {'text': '%d courriel(s) : correspondant ou dossier à confirmer' % n, 'matter': '', 'when': '24 h',
                                     'detail': 'Une réponse « sans dossier » (à compléter) est préparée pour ceux qui appellent une réponse ; '
                                               'confirmez l’expéditeur et son dossier pour des réponses fondées sur le dossier.', 'link': '/associations',
                                     'link_label': 'Rattacher'})
    except Exception:
        pass
    try:
        from . import conflicts500
        for p in conflicts500.pending(desk)[:3]:
            if conflicts500.matter_gate_state(desk, p['matter'])['gated']:
                out['bloque'].append({'text': 'Production suspendue : conflits d’intérêts à examiner', 'matter': p['label'], 'when': '',
                                      'detail': 'Aucun projet n’est rédigé tant que la recherche n’est pas examinée.',
                                      'link': '/conflits?' + urlencode({'matter': p['matter']}), 'link_label': 'Examiner'})
    except Exception:
        pass
    # 5.6.89 (chap. 20) : alertes identiques réunies sur une ligne, leur détail reste accessible
    out['bloque'] = travaux5689.regrouper(out['bloque'], lambda a: (a['text'], a['detail'], a.get('link', '')))[:8]
    return out


def _what(desk, args):
    """5.6.1 : objet précis d'un travail, affiché sous son libellé (nom de la pièce, document demandé, objet du courriel)."""
    if args.get('path'):
        return PurePosixPath(str(args['path'])).name
    if args.get('request') and _table(desk, 'docreq520'):
        row = desk.db.execute('SELECT request FROM docreq520 WHERE id=?', (str(args['request']),)).fetchone()
        if row:
            text = re.sub(r'\s+', ' ', row['request']).strip()
            return '« %s »' % (text[:90] + ('…' if len(text) > 90 else ''))
    key = args.get('key') or args.get('mail_key')
    if key:
        row = desk.db.execute('SELECT subject FROM work_items WHERE mail_key=?', (str(key),)).fetchone()
        if row and row['subject']:
            return '« %s »' % row['subject'][:90]
    return ''


def _table(desk, name):
    return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


def feed_html(desk, prefix, current='en_cours'):
    ensure_schema(desk)
    f = feed(desk)
    tabs = ''.join('<button type="button" class="c530-pill" data-feed="%s" aria-pressed="%s">%s · %d</button>' % (
        k, 'true' if k == current else 'false', label, len(f[k])) for k, label in (('en_cours', 'En cours et en attente'), ('fait', 'Fait'), ('bloque', 'Bloqué')))
    lists = ''
    for k in ('en_cours', 'fait', 'bloque'):
        rows = ''
        for a in f[k]:
            action = ''
            if a.get('retry'):
                action = '<button type="button" class="ax-btn ghost c530-small" data-retry="%d">Relancer</button>' % a['retry']
                action += _icon('ignore', 'Ignorer ce blocage (le masquer)', {'data-dismiss': a['retry']})
            elif k == 'en_cours' and a.get('job'):
                action = ('<button type="button" class="ax-btn ghost c530-small" disabled>Arrêt demandé</button>'
                          if a.get('status')=='cancel_requested' else _icon('stop', 'Arrêter ce travail', {'data-cancel-job': a['job']}))
            if a.get('job') and k in ('en_cours', 'bloque'):   # 5.6.29 : mettre l'IA en pause sur le dossier de ce travail
                try:
                    jm = desk.db.execute("SELECT json_extract(args,'$.matter') FROM jobs WHERE id=?", (a['job'],)).fetchone()
                except Exception:   # pylint: disable=broad-except
                    jm = None
                if jm and jm[0]:
                    action += _icon('pause', 'Mettre l’IA en pause sur ce dossier (plus de travail automatique)', {'data-pause-matter': jm[0]})
            elif a.get('link'):
                action = '<a class="ax-btn ghost c530-small" href="%s">%s</a>' % (e(prefix + a['link']), e(a['link_label']))
            title = ('<button type="button" class="c561-open" data-job="%d" title="Voir le détail">%s</button>' % (a['job'], e(a['text']))) if a.get('job') else (
                '<strong>%s</strong>' % e(a['text']))
            if a.get('etat'):                                  # 5.6.57 (A01) : état réel (projet prêt, question, échec repris…)
                title += ' <span class="c5657-etat">%s</span>' % e(a['etat'])
            others = ''
            if a.get('autres'):                                # 5.6.89 : une ligne par alerte identique, le détail reste dépliable
                others = '<details class="c5689-autres"><summary>%d cas identiques</summary><ul>%s</ul></details>' % (a['nombre'], ''.join(
                    '<li>%s</li>' % e(' · '.join(x for x in (o.get('matter'), o.get('when')) if x)) for o in a['autres']))
            rows += ('<li class="c530-act %s"%s><span class="c530-dot" aria-hidden="true"></span><div><div class="c530-row">%s<span class="c530-when">%s</span></div>'
                     '%s%s%s%s%s</div></li>') % (
                k + (' running' if a.get('running') else '') + (' c561-clickable' if a.get('job') else ''),
                (' data-job="%d"' % a['job']) if a.get('job') else '', title, e(a['when']),
                ('<span class="c530-sub">%s</span>' % e(a['matter'])) if a['matter'] else '', ('<span class="c530-dest">%s</span>' % e(a['detail'])) if a['detail'] else '',
                '<span class="c530-bar" aria-hidden="true"><span></span></span>' if a.get('running') else '', others, action)
        empty = {'en_cours': 'Rien en cours : l’agent attend le prochain courriel ou votre instruction.', 'fait': 'Rien de terminé depuis 24 heures.',
                 'bloque': 'Aucun blocage.'}[k]
        lists += '<ul class="c530-list c530-feed" data-status="%s"%s>%s</ul>' % (k, '' if k == current else ' hidden', rows or '<li class="c530-empty">%s</li>' % e(empty))
    from .travaux5689 import ETATS, libelle_compteurs
    shown = {k: sum(1 for a in f['en_cours'] if a.get('code_etat') == k) for k in ('en_cours', 'attente_calcul', 'suspendu')}
    # 5.6.115 (E1) : compteurs techniques des travaux, avec les détails techniques seulement
    scope = '<p class="c530-note ax-technique">Travaux visibles ici : %s. L’en-tête compte aussi les contrôles techniques.</p>' % e(libelle_compteurs(shown)) if f['en_cours'] else ''
    return '<div class="c530-head"><h2 id="c530-t-agent">Ce que fait l’agent</h2></div><div class="c530-pills" role="group" aria-label="Filtrer l’activité">%s</div>%s%s' % (tabs, scope, lists)


def retry(desk, data):
    from .desk import JOBS
    try:
        jid = int(data.get('job'))
    except (TypeError, ValueError):
        raise Stop('travail_invalide') from None
    row = desk.db.execute("SELECT kind,args FROM jobs WHERE id=? AND status='error'", (jid,)).fetchone()
    if not row or row['kind'] not in JOBS or row['kind'] in NOISE or row['kind'] == 'orchestrator_mail_sweep':
        raise Stop('travail_invalide')
    job = desk.enqueue(row['kind'], json.loads(row['args'] or '{}'), origin='user')   # 5.6.89 : clic de l'avocat après correction, jamais pris pour une relance automatique
    return {'message': 'Relancé (travail n° %d).' % job}


# ======================================================================================== ma journée
def day_html(desk, prefix, evenements_html=None):
    """Ma journée. 5.6.100 (lot E, § 21.3) : ``evenements_html`` (agenda lu avec les droits de la personne par ``accueil56100.agenda_html``)
    remplace la liste des événements lue ici ; les tâches, le Deck et les réglages restent ceux de ce bloc."""
    labels = _labels(desk)
    z = tz(desk)
    today = datetime.now(z).date()
    start = datetime.combine(today, dtime.min, z).astimezone(timezone.utc).isoformat()
    end = datetime.combine(today + timedelta(days=1), dtime.min, z).astimezone(timezone.utc).isoformat()
    try:
        events = [] if evenements_html is not None else [dict(r) for r in desk.db.execute('SELECT id,uid,title,starts,ends,matter FROM calendar_cache WHERE starts<? AND ends>? ORDER BY starts LIMIT 12', (end, start))]
    except Exception:
        events = []
    from .workplan import EVENT_UID
    from . import agenda520
    personal = agenda520.enabled(desk)
    ressort = ''
    try:
        from . import routines520
        ressort = routines520.settings(desk).get('ressort', '')
    except Exception:
        pass
    ev_html = ''
    for ev in events:
        s = datetime.fromisoformat(ev['starts']).astimezone(z)
        when = 'Journée' if s.time() == dtime.min else s.strftime('%H:%M')
        title = ev['title'] or 'Événement'
        far = ressort and 'audience' in fold(title) and fold(ressort) not in fold(title) and re.search(r'\b(tj|tribunal|cour|ca|cph)\b', fold(title))
        own = bool(EVENT_UID.fullmatch(str(ev.get('uid') or '')))
        try:
            minutes = max(5, int((datetime.fromisoformat(ev['ends']) - datetime.fromisoformat(ev['starts'])).total_seconds() // 60))
        except (TypeError, ValueError):
            minutes = 60
        icons = ''
        if ev.get('matter'):   # 5.6.57 (A04) : préparer cet événement (fiche immédiate dans le dossier)
            from urllib.parse import urlencode as _ue57
            icons += '<a class="c530-ico c5657-prep" href="%s" title="Préparer" aria-label="Préparer cet événement">%s</a>' % (
                e(prefix + '/dossier?' + _ue57({'id': ev['matter'], 'vue': 'travaux'}) + '#p57-preparation', quote=True),
                '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M9 11l3 3 8-8"/>'
                '<path d="M20 12v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg>')
        if own or personal:
            icons += _icon('edit', 'Modifier l’événement', {'data-ev-edit': ev['id'], 'data-title': title, 'data-start': s.strftime('%Y-%m-%dT%H:%M'), 'data-duration': minutes})
        if own:
            icons += _icon('trash', 'Supprimer l’événement', {'data-ev-del': ev['id'], 'data-title': title})
        ev_html += '<li class="c530-ev%s c530-has-icons"><time>%s</time><div><strong>%s</strong>%s</div><span class="c530-icons">%s</span></li>' % (
            ' far' if far else '', e(when), e(title), ('<span class="c530-sub">%s</span>' % e(labels.get(ev['matter'], ''))) if ev['matter'] else '', icons)
    try:
        tasks = [dict(r) for r in desk.db.execute("SELECT id,external_uid,title,due,status,matter,updated FROM work_tasks_v211 WHERE status NOT IN ('completed','cancelled') "
                                                  "ORDER BY CASE WHEN due='' THEN 1 ELSE 0 END, due LIMIT 8")]
        tasks += [dict(r) for r in desk.db.execute("SELECT id,external_uid,title,due,status,matter,updated FROM work_tasks_v211 WHERE status='completed' AND updated>=? "
                                                   "ORDER BY updated DESC LIMIT 3", (start,))]
    except Exception:
        tasks = []
    tk_html = ''
    for t in tasks:
        mine = not str(t['external_uid']).startswith('axiorhub-')
        due = ''
        if t['due']:
            try:
                dd = datetime.fromisoformat(t['due']).astimezone(z).date()
                due = 'aujourd’hui' if dd == today else ('demain' if dd == today + timedelta(days=1) else dd.strftime('%d/%m'))
                due = ('en retard · ' + due) if dd < today and t['status'] != 'completed' else due
            except ValueError:
                due = ''
        sub = ' · '.join(x for x in (labels.get(t['matter'], ''), due) if x)
        icons = ''
        if not mine or personal:
            icons = (_icon('edit', 'Modifier la tâche', {'data-tk-edit': t['id'], 'data-title': t['title'], 'data-due': str(t['due'] or '')[:10]})
                     + _icon('trash', 'Supprimer la tâche (annulée dans Nextcloud)', {'data-tk-del': t['id'], 'data-title': t['title']}))
        tk_html += ('<li class="c530-task c530-has-icons"><input type="checkbox" id="c530-tk-%s" data-task="%s"%s><label for="c530-tk-%s"><span class="%s" title="%s">%s</span>%s</label>'
                    '<span class="c530-by %s">%s</span><span class="c530-icons">%s</span></li>') % (
            e(t['id'], quote=True), e(t['id'], quote=True), ' checked' if t['status'] == 'completed' else '', e(t['id'], quote=True),
            'c530-done' if t['status'] == 'completed' else '', e(t['title'], quote=True), e(t['title']), ('<span class="c530-sub">%s</span>' % e(sub)) if sub else '',   # 5.6.95 (A03) : titre complet en infobulle
            'me' if mine else 'agent', 'Vous' if mine else 'Agent', icons)
    from . import deck530
    s = deck530.settings(desk)
    board = desk.settings('deck530:board_url', '') or ''
    deck_cols = ''.join('<div class="c530-deckcol c%d"><strong>%d</strong><span>%s</span></div>' % (i, n, e(name)) for i, (name, n) in enumerate(deck530.counts(desk)))
    last = desk.settings('deck530:last', {}) or {}
    status = ('Dernière synchronisation : %s.' % e(_local(desk, last.get('at', '')))) if last.get('at') else ('Désactivé.' if not (s['deck'] or s['tasks']) else 'Première synchronisation dans 5 minutes au plus.')
    settings_form = ('<details class="c530-settings"><summary>Réglages Deck et Tâches</summary><form class="m5-form" data-api="m530/nextcloud" data-reload="1">'
                     '<label class="m5-check"><input type="checkbox" name="deck"%s> Tableau Deck du travail de l’agent</label>'
                     '<label class="m5-check"><input type="checkbox" name="tasks"%s> Une tâche « Relire : … » par document produit</label>'
                     '<label class="m5-field">Titre du tableau<input name="board" maxlength="80" value="%s"></label>'
                     '<label class="m5-field">Partager le tableau avec le compte Nextcloud<input name="share_with" maxlength="64" value="%s" placeholder="votre identifiant Nextcloud"></label>'
                     '<p class="c530-note">AxiorHub n’écrit que dans son tableau et sa liste de tâches, sans jamais rien supprimer.</p>'
                     '<button class="ax-btn" type="submit">Enregistrer</button></form>'
                     '<form class="m5-form m5-inline" data-api="m530/nextcloud/sync" data-reload="1"><button class="ax-btn ghost" type="submit">Synchroniser maintenant</button></form></details>') % (
        ' checked' if s['deck'] else '', ' checked' if s['tasks'] else '', e(s['board'], quote=True), e(s['share_with'], quote=True))
    add_ev = _icon('add', 'Ajouter un événement', {'data-day-add': 'event'})
    add_tk = _icon('add', 'Ajouter une tâche', {'data-day-add': 'task'})
    return ('<div class="c530-head"><h2 id="c530-t-day">Ma journée</h2><span class="c530-icons">' + add_ev + '</span><a href="%s">Agenda</a></div>%s'
            '<div class="c530-head sub"><h3>Tâches Nextcloud</h3><span class="c530-icons">' + add_tk + '</span><a href="%s">Toutes les tâches</a></div>%s'
            '<div class="c530-head sub"><h3>Deck · %s</h3>%s</div><div class="c530-deck">%s</div><p class="c530-note">%s</p>%s') % (
        e(prefix + '/planning?vue=agenda'), evenements_html if evenements_html is not None else ('<ul class="c530-list">%s</ul>' % ev_html) if ev_html else '<p class="c530-empty">Rien à l’agenda aujourd’hui.</p>',
        e(prefix + '/planning?vue=taches'), ('<ul class="c530-list">%s</ul>' % tk_html) if tk_html else '<p class="c530-empty">Aucune tâche ouverte.</p>',
        e(s['board']), ('<a target="_blank" rel="noopener noreferrer" href="%s">Ouvrir dans Deck</a>' % e(board, quote=True)) if board.startswith('https://') else '',
        deck_cols, status, settings_form)


def _title_arg(data, minimum=3, maximum=200):
    title = re.sub(r'\s+', ' ', str(data.get('title') or '')).strip()
    if not minimum <= len(title) <= maximum:
        raise Stop('intitule_invalide')
    return title


def event_create(desk, data):
    from .workplan import create_event
    out = create_event(desk, {'title': _title_arg(data), 'start': str(data.get('start') or ''), 'duration_minutes': data.get('duration_minutes') or 60,
                              'matter': str(data.get('matter') or '')})
    return {'message': out['message']}


def _event_row(desk, data):
    row = desk.db.execute('SELECT * FROM calendar_cache WHERE id=?', (str(data.get('event') or ''),)).fetchone()
    if not row:
        raise Stop('evenement_absent')
    return row


def event_edit(desk, data):
    from .workplan import EVENT_UID, edit_event
    row = _event_row(desk, data)
    args = {'title': _title_arg(data), 'start': str(data.get('start') or ''), 'duration_minutes': data.get('duration_minutes') or 60}
    if EVENT_UID.fullmatch(str(row['uid'] or '')):
        out = edit_event(desk, {**args, 'uid': row['uid'], 'matter': row['matter'] or ''})
    else:
        from . import agenda520
        out = agenda520.edit_event(desk, {**args, 'event': row['id']})
    return {'message': out['message']}


def event_delete(desk, data):
    from .workplan import EVENT_UID, cancel_event
    row = _event_row(desk, data)
    if not EVENT_UID.fullmatch(str(row['uid'] or '')):
        raise Stop('evenement_externe_suppression_dans_nextcloud')
    return {'message': cancel_event(desk, {'uid': row['uid'], 'confirm': 'yes'})['message']}


def task_create(desk, data):
    """5.6.24 : nouvelle tâche dans la liste de tâches Nextcloud de l'agent (configurée dans Planification), relue ensuite."""
    from .workplan import _dav, sync_tasks
    from zoneinfo import ZoneInfo
    cfg = desk.c.get('nextcloud_workflow') or {}
    url = cfg.get('task_calendar_url', '')
    if not cfg.get('enabled') or not url:
        raise Stop('liste_taches_non_configuree')
    title = _title_arg(data)
    due = str(data.get('due') or '')[:10]
    when = ''
    if due:
        try:
            when = datetime.combine(date.fromisoformat(due), dtime(17, 0), ZoneInfo(desk.c.get('planning', {}).get('timezone') or juridiction56120.fuseau(desk))).isoformat()
        except ValueError:
            raise Stop('date_tache_invalide') from None
    matter = str(data.get('matter') or '')
    uid = 'axiorhub-' + digest('task5624|' + title + '|' + due + '|' + desk.now())[:32] + '@mail-agent.local'
    _dav(desk).put_todo(url, uid, title, ('Dossier : ' + labels_for(desk).get(matter, matter)) if matter else '', None, when or None, 'NEEDS-ACTION', 5, 0)
    try:
        sync_tasks(desk)
    except (Stop, OSError, ValueError):
        pass
    desk.audit('cockpit5624_tache_creee', {'matter': matter})
    return {'message': 'Tâche « %s » ajoutée dans Nextcloud.' % title}


def labels_for(desk):
    return _labels(desk)


def _task_row(desk, data):
    row = desk.db.execute('SELECT * FROM work_tasks_v211 WHERE id=?', (str(data.get('task') or ''),)).fetchone()
    if not row:
        raise Stop('tache_absente')
    return row


def task_edit(desk, data):
    row = _task_row(desk, data)
    args = {'task': row['id'], 'title': _title_arg(data), 'due': str(data.get('due') or '')[:10]}
    if str(row['external_uid']).startswith('axiorhub-'):
        from .workplan import edit_task
        edit_task(desk, args)
    else:
        from . import agenda520
        agenda520.edit_task(desk, args)
    return {'message': 'Tâche modifiée dans Nextcloud.'}


def task_delete(desk, data):
    row = _task_row(desk, data)
    if str(row['external_uid']).startswith('axiorhub-'):
        from .workplan import update_task_status
        update_task_status(desk, {'task': row['id'], 'status': 'cancelled'})
    else:
        from . import agenda520
        agenda520.edit_task(desk, {'task': row['id'], 'status': 'cancelled'})
    return {'message': 'Tâche supprimée de la liste (annulée dans Nextcloud, historique conservé).'}


def toggle_task(desk, data):
    tid, done = str(data.get('task') or ''), bool(data.get('done'))
    row = desk.db.execute('SELECT external_uid FROM work_tasks_v211 WHERE id=?', (tid,)).fetchone()
    if not row:
        raise Stop('tache_absente')
    status = 'completed' if done else 'todo'
    if str(row['external_uid']).startswith('axiorhub-'):
        from .workplan import update_task_status
        update_task_status(desk, {'task': tid, 'status': status})
    else:
        from . import agenda520
        agenda520.edit_task(desk, {'task': tid, 'status': status})
    return {'message': 'Tâche cochée dans Nextcloud.' if done else 'Tâche rouverte dans Nextcloud.'}


# ======================================================================================== routines et style
LIEN_MATIN = '<p class="c530-note">Ce briefing vaut pour tout le cabinet. Pour vous aujourd’hui : <a href="#t88-matin">Ma liste du jour</a>.</p>'


def routines_html(desk, prefix, owner='cabinet'):
    from . import routines520 as r5
    tabs = [('briefing', 'Briefing du matin'), ('tri', 'Tri des courriels'), ('bilan', 'Bilan de la semaine'), ('docs', 'Documents à préparer')]
    panels = ''
    for kind, name in tabs[:3]:
        rep = r5.latest(desk, kind)
        if rep:
            body = '<p class="c530-note">%s</p>%s' % (e('Produit le ' + _local(desk, rep['created'], '%H:%M')), r5.render_markdown(rep['text']))
            body += ''.join('<p class="c530-note">%s</p>' % e(n) for n in (rep['notes'] or []))
            if kind == 'briefing':   # 5.6.32 : résumé oral, à lire ou à écouter
                from .oral5632 import panel_html
                body += panel_html(rep['id'])
        else:
            body = '<p class="c530-empty">Pas encore produit.</p>'
        if kind == 'briefing':   # 5.6.89 (B12) : le briefing vaut pour tout le cabinet ; la liste personnelle n'est rendue qu'une fois, au-dessus, et ce lien y mène
            body = LIEN_MATIN + body
        body += '<form class="m5-form m5-inline" data-api="m530/routine" data-reload="1"><input type="hidden" name="kind" value="%s"><button class="ax-btn ghost" type="submit">Générer maintenant</button></form>' % kind
        panels += '<div class="c530-panel" role="tabpanel" data-panel="%s"%s>%s</div>' % (kind, '' if kind == 'briefing' else ' hidden', body)
    labels = _labels(desk)
    docs = ''
    try:
        for d in r5.documents(desk)[:12]:
            due = (' — échéance ' + d['due'][8:10] + '/' + d['due'][5:7]) if d['due'] else ''
            action = ('<button type="button" class="ax-btn ghost c530-small" data-prepare="%s" data-matter="%s">Préparer avec l’IA</button>' % (
                e(d['instruction'] or d['title'], quote=True), e(d['matter'], quote=True))) if d['matter'] else '<span class="c530-note">dossier à préciser</span>'
            docs += '<li class="c530-todo"><div><strong>%s</strong><span class="c530-sub">%s%s</span></div>%s</li>' % (
                e(d['title']), e(labels.get(d['matter'], d['source'])), e(due), action)
    except Exception:
        pass
    panels += '<div class="c530-panel" role="tabpanel" data-panel="docs" hidden>%s</div>' % (
        ('<ul class="c530-list">%s</ul>' % docs) if docs else '<p class="c530-empty">Aucun document en attente.</p>')
    buttons = ''.join('<button type="button" role="tab" class="c530-pill" data-tab="%s" aria-selected="%s">%s</button>' % (k, 'true' if k == 'briefing' else 'false', e(n)) for k, n in tabs)
    return ('<div class="c530-head"><h2 id="c530-t-routines">Comptes rendus — Mes routines | Mes agents IA</h2><div class="c530-pills" role="tablist" aria-label="Comptes rendus — Mes routines | Mes agents IA">%s</div></div>%s'
            '<p class="c530-note"><a href="%s">Heures, jours, signature et exclusions</a></p>') % (buttons, panels, e(prefix + '/aujourdhui?vue=essentiel'))


def style_html(desk, prefix):
    """5.5.0 : corpus analysé, habitudes à valider (boutons), part des brouillons envoyés sans retouche."""
    from . import style550
    o = style550.overview(desk)
    tel_quel = total = None
    try:
        from . import learning480
        t = learning480.dashboard(desk, months=1)['total']
        total, tel_quel = t['total'], t['pct'].get('tel_quel')
    except Exception:
        pass
    pending = ''.join(
        '<li class="c530-habit"><span class="c530-type">%s</span><p>%s</p><span class="c530-sub">%s</span>'
        '<div class="c530-actions"><button type="button" class="ax-btn ghost c530-small" data-habit="%s" data-action="valider">Valider</button>'
        '<button type="button" class="ax-btn ghost c530-small" data-habit="%s" data-action="ecarter">Écarter</button></div></li>' % (
            e(style550.TYPES.get(h['doc_type'], h['doc_type'])), e(h['text']), e(h['evidence']), e(h['id'], quote=True), e(h['id'], quote=True))
        for h in o['pending'][:3])
    stats = ''.join('<div><strong>%d</strong><span>%s</span></div>' % (n, e(label)) for n, label in (
        (o['files'], 'écrits des dossiers'), (o['mails'], 'courriels envoyés'), (len(o['validated']), 'habitudes appliquées'), (len(o['pending']), 'à valider')))
    rate = ('<p class="c530-note">%s %% des brouillons du mois envoyés sans retouche (%d rapproché(s)).</p>' % (
        ('%g' % tel_quel) if tel_quel is not None else '—', total)) if total else ''
    return ('<div class="c530-head"><h2 id="c530-t-style">Style du cabinet</h2><a href="%s">Mon style</a></div><div class="c530-stats">%s</div>'
            '<h3>Habitudes à valider</h3>%s%s') % (
        e(prefix + '/mon-style'), stats,
        ('<ul class="c530-list">%s</ul>' % pending) if pending else '<p class="c530-empty">Rien à valider. L’agent analyse vos écrits chaque nuit.</p>', rate)


# ======================================================================================== page
def header_html(desk):
    from .travaux5689 import compteurs, libelle_compteurs   # 5.6.89 (chap. 20) : mêmes compteurs que la file, périmètre annoncé
    counts = compteurs(desk)
    nxt = ''
    try:
        row = desk.db.execute("SELECT next_check FROM live_services_v430 WHERE name='surveillance'").fetchone()
        if row and row['next_check']:
            secs = float(row['next_check']) - time.time()
            nxt = ' · prochain contrôle des courriels %s' % ('dans %d min' % max(1, int(secs // 60)) if secs > 0 else 'imminent')
    except Exception:
        pass
    # 5.6.36 : plus de bandeau rouge ; un indicateur neutre ouvre « Points à vérifier » en bas de page (chaque point a son bouton)
    from .sante5636 import indicator_html
    alert = indicator_html(desk, '')
    # 5.6.115 (E1, E3) : en mode simple, une phrase pour l'avocat ; compteurs techniques et prochain contrôle des courriels avec les détails
    # 5.6.123 : compteurs techniques bornés en largeur (détails affichés par défaut) ; leur texte entier reste dans l'infobulle
    return ('<span class="c530-status" title="%s"><span class="c530-live" aria-hidden="true"></span><span class="a115-simple">%s</span>'
            '<span class="ax-technique" title="%s">%s%s</span></span>%s') % (
        e(counts['perimetre'], quote=True), e(phrase_compteurs(counts)), e(libelle_compteurs(counts) + nxt, quote=True), e(libelle_compteurs(counts)), e(nxt), alert)


def phrase_compteurs(counts):
    """5.6.115 (E1) : compteurs de l'en-tête dits simplement (« en attente de calcul » devient « en file d'attente »)."""
    if not (counts['en_cours'] or counts['attente_calcul'] or counts['suspendu']):
        return 'Aucun travail en cours'
    parts = ['%d en cours' % counts['en_cours']]
    if counts['attente_calcul']:
        parts.append('%d en file d’attente' % counts['attente_calcul'])
    if counts['suspendu']:
        parts.append('%d en pause' % counts['suspendu'])
    return ' · '.join(parts)


def _matin5688(desk, prefix, owner):
    try:
        from .matin5688 import html as matin
        return matin(desk, prefix, owner)
    except Exception:   # noqa: BLE001 — la page Aujourd'hui s'affiche toujours
        return ''


COMPOSEUR = (
            # 5.6.19 : le Pilote est la fenêtre flottante (bouton robot) ; l'ancien composeur reste masqué (script v530 toujours lié).
            '<section class="c530-card c530-composer" aria-label="Conversation avec l’agent" data-legacy-composer hidden>%s'
            '<label class="c530-sr" for="c530-text">Instruction à l’agent</label>'
            '<textarea id="c530-text" rows="3" maxlength="4000" placeholder="Demandez à l’agent… ex. « Prépare la réponse au confrère sur le calendrier de procédure dans le dossier LEROY »"></textarea>'
            '<div class="c530-bar2"><div class="c530-dossier"><span class="c530-sub">Dossier :</span> <strong id="c530-dossier-label">à deviner d’après votre demande</strong> '
            '<span class="c530-badge" id="c530-dossier-how">en attente</span> <label class="c530-sub">Corriger <select id="c530-override"><option value="">Laisser l’agent deviner</option>%s</select></label>'
            '<span id="c530-files"></span></div>'
            '<div class="c530-tools"><input type="file" id="c530-file" hidden multiple accept=".pdf,.docx,.odt,.txt,.md,.csv,.eml,.zip">'
            '<button type="button" class="c530-icon" id="c530-attach" aria-label="Joindre un document" title="Joindre un document (PDF, Word, texte, courriel)">'
            '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg></button>'
            '<button type="button" class="c530-icon" id="c530-mic" aria-label="Dicter" title="Dicter" aria-pressed="false">'
            '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3"/></svg></button>'
            '<button type="button" class="ax-btn c530-send" id="c530-send"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">'
            '<path d="M4 12l16-8-6 16-2-7z"/></svg>Envoyer</button></div></div>'
            '<p class="c530-note">L’agent continue son travail automatique pendant la conversation. Rien n’est envoyé, déposé ni signé sans vous. Ctrl+Entrée pour envoyer.</p></section>')
TIROIR = (
            '<div class="c530-drawer" id="c530-drawer" hidden><div class="c530-backdrop" data-close="1" aria-hidden="true"></div>'
            '<div class="c530-panelside" role="dialog" aria-modal="true" aria-labelledby="c530-drawer-title"><button type="button" class="c530-icon c530-close" data-close="1" aria-label="Fermer">'
            '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg></button>'
                        '<div id="c530-drawer-content"></div></div></div>')


def page(desk, prefix, csrf='', owner='cabinet', queue=''):
    ensure_schema(desk)
    from .aujourdhui5614 import decisions_html, routines_bar_html   # 5.6.14 (U01, U02) : routines en tête, « À décider » compact
    from .budget5668 import banner_html as _banner5668            # 5.6.68 : plafond de l'IA externe atteint
    from .ia5672 import banner_html as _banner5672_local          # 5.6.72 : modèle local d'IA injoignable
    from .reversibilite5688 import banner_html as _banner5688     # 5.6.88 : pas de sauvegarde réussie depuis 48 h

    def _banner5672(desk, prefix):                                 # 5.6.82 : limite d'usage de l'abonnement, distincte d'une panne
        from .ia5682 import banner_html
        return banner_html(desk, prefix) + _banner5672_local(desk, prefix)
    z = tz(desk)
    days = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
    months = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
    now = datetime.now(z)
    when = '%s %d %s %d' % (days[now.weekday()].capitalize(), now.day, months[now.month - 1], now.year)
    header = header_html(desk).replace('href="diagnostic"', 'href="%s"' % e(prefix + '/diagnostic', quote=True))
    matin = _matin5688(desk, prefix, owner)
    if _accueil5689(desk):        # 5.6.89 (§ 12) : mêmes morceaux, nouvelle disposition ; un incident rend l'ancienne page
        try:                      # 5.6.96 (U06) : rendue d'abord, sans construire l'ancienne page ; seuls les blocs affichés sont calculés
            # 5.6.101 (lot P, P01) : formulaires des routines et comptes rendus du briefing chargés à l'ouverture (mêmes fonctions, mêmes droits)
            from .aujourdhui56101 import attente
            return _page5689(desk, prefix, owner, when, header, _banner5672(desk, prefix) + _banner5668(desk, prefix, owner=owner) + _banner5688(desk, prefix) + _donnees56113(desk, prefix),
                             routines_bar_html(desk, prefix, {'owner': owner}, compact=True, formulaires_differes=True), matin,
                             '<h2 class="c530-sr" id="c530-t-routines">Comptes rendus — Mes routines | Mes agents IA</h2>' + attente('briefing', prefix), queue)
        except Exception as ex:   # noqa: BLE001 — la page Aujourd'hui s'affiche toujours
            import logging
            logging.getLogger(__name__).exception('accueil 5.6.89 : %s', ex)
    routines = routines_html(desk, prefix, owner)
    if not matin:                  # 5.6.89 (B12) : pas de lien vers une carte absente
        routines = routines.replace(LIEN_MATIN, '')
    options = ''.join('<option value="%s">%s</option>' % (e(mid, quote=True), e(label)) for mid, label in sorted(_labels(desk).items(), key=lambda kv: fold(kv[1])))
    html = ('<div class="c530" id="c530" data-prefix="%s">'
            '<header class="c530-top"><div><p class="c530-date">%s</p><h1>Aujourd’hui</h1></div><div class="c530-statusbar" id="c530-header">%s</div></header>%s'
            # 5.6.17 : le cadre « Routines du cabinet » (briefing, tri, bilan, documents) est en tête de page, avant le Pilote.
            '<!--t88-haut-->__ACTUELLEMENT5695__<div class="c530-split c530-split--top"><section class="c530-card" id="c530-routines" aria-labelledby="c530-t-routines">%s</section><!--/b88:routines-->'
            '<section class="c530-card" id="c530-style" aria-labelledby="c530-t-style">%s</section><!--/b88:style--></div><!--/t88-haut-->'
            '%s%s'
            # 5.6.57 (A09) : « À relire » rejoint la file unique « À décider / À relire » (en bas de page)
            # 5.6.62 : la file « À décider / À relire » prend la première colonne ; « Reprendre là où j’en étais » passe en bas de page
            '<!--t88-bas--><div class="c530-cols c5657-cols"><div class="c5662-file" id="c5656-file">__FILE5656__</div><!--/b88:file--><section class="c530-card" id="c530-feed" aria-labelledby="c530-t-agent">%s</section><!--/b88:activite-->'
            '<section class="c530-card" id="c530-day" aria-labelledby="c530-t-day">%s</section><!--/b88:journee--></div>'
            # 5.6.56 (audit 5.6.55, N02, § 5.3) : veille sur toute la largeur du contenu, puis la file unique en bas, dans ce conteneur.
            '<section class="c530-card c5656-wide" id="c5632-veille" aria-labelledby="c5632-t-veille">__VEILLE5632__</section><!--/b88:veille--><!--t88-extra-->'
            '<div class="c5656-wide c5662-reprise">__REPRISE5657__</div><!--/b88:reprise--><!--/t88-bas-->'
            '<!--t88-panneau--><p class="c530-note"><a href="%s">Vue « essentiel du jour » (5.2)</a> · <a href="%s">Ancien cockpit</a></p>'
            '%s</div>') % (
        e(prefix, quote=True), e(when), header, _securite56101(desk, prefix, owner) + _hv10(desk, prefix, owner) + _banner5672(desk, prefix) + _banner5668(desk, prefix, owner=owner) + _banner5688(desk, prefix) + _donnees56113(desk, prefix) + routines_bar_html(desk, prefix, {'owner': owner}) + matin, routines, style_html(desk, prefix),
        COMPOSEUR % (thread_html(desk, prefix), options), '',
        feed_html(desk, prefix), day_html(desk, prefix),
        e(prefix + '/aujourdhui?vue=essentiel'), e(prefix + '/aujourdhui?vue=cockpit'), TIROIR)
    from .sante5636 import panel_html
    try:
        from .reprise5657 import card_html as _reprise57
        reprise = _reprise57(desk, owner, prefix)
    except Exception:   # noqa: BLE001 — la carte de reprise ne doit jamais empêcher l'affichage d'Aujourd'hui
        reprise = ''
    try:   # 5.6.89 (UX12, UX13) : liste incomplète ou anciens projets non relus, dits au-dessus de la file
        from .livrables_web5689 import aujourdhui_html
        queue = aujourdhui_html(desk, prefix) + (queue or '')
    except Exception:   # noqa: BLE001 — ce bandeau ne doit jamais empêcher l'affichage d'Aujourd'hui
        pass
    veille = veille_card(desk, prefix, owner)
    actuellement = ''
    try:   # 5.6.95 (A01) : encadré « Actuellement » aussi sur l'ancienne page ; masqué par la personne : rien n'est calculé
        from . import tableau5688
        if 'actuellement' not in tableau5688.charger(desk, owner)['masques']:
            from .actuellement5695 import bloc_html
            from .i18n5631 import role as _role95
            actuellement = bloc_html(desk, prefix, owner, _role95()) + '<!--/b88:actuellement-->'
    except Exception:   # noqa: BLE001 — l'encadré ne doit jamais empêcher l'affichage d'Aujourd'hui
        actuellement = ''
    html = html.replace('__VEILLE5632__', veille).replace('__FILE5656__', queue or '').replace('__REPRISE5657__', reprise).replace('__ACTUELLEMENT5695__', actuellement)
    return _personnel5688(desk, prefix, html, owner) + panel_html(desk, prefix)


def _donnees56113(desk, prefix):
    """5.6.113 (RGPD) : rappel discret « Données à examiner » pour l'administrateur (durées de conservation dépassées ; rien n'est effacé)."""
    try:
        from .conservation56113 import bandeau_html
        from .i18n5631 import role
        return bandeau_html(desk, prefix, role())
    except Exception:   # noqa: BLE001 — le rappel ne doit jamais empêcher l'affichage d'Aujourd'hui
        return ''


def _securite56101(desk, prefix, owner):
    """5.6.101 (lot P) : bandeau de sécurité du serveur (lot S) aussi sur l'ancienne disposition, sous l'en-tête."""
    from .aujourdhui56101 import bandeau_securite
    from .i18n5631 import role
    return bandeau_securite(desk, prefix, owner, role())


def _accueil5689(desk):
    from .ui_drapeaux5689 import lire
    return lire(desk)['accueil']


# 5.6.96 (U06) : blocs du bas d'Aujourd'hui servis à l'ouverture de leur pli quand la personne les a repliés (``m530/part?name=``, mêmes droits).
DIFFERES = ('veille', 'societes', 'memoire', 'reprise')


def _differe5696(bloc):
    """Contenu d'attente d'un bloc replié : chargé à l'ouverture par v5696-affichage.js. La veille garde sa section (même identifiant, même titre)."""
    attente = '<p class="a96-differe" role="status">Contenu chargé à l’ouverture de ce bloc.</p>'
    if bloc == 'veille':
        return ('<section class="c530-card c5656-wide" id="c5632-veille" aria-labelledby="c5632-t-veille" data-a96-part="veille">'
                '<h2 class="c530-sr" id="c5632-t-veille">Veille juridique</h2>%s</section>') % attente
    return '<div class="a96-part" data-a96-part="%s">%s</div>' % (e(bloc, quote=True), attente)


def _page5689(desk, prefix, owner, when, header, bandeaux, barre, matin, routines, queue):
    """5.6.96 (U06) : les réglages de la personne (``tableau5688``) sont lus avant de construire les blocs : un bloc masqué n'est pas calculé,
    un bloc du bas replié n'est construit qu'à l'ouverture de son pli. Le composeur historique, masqué, ne porte plus la liste des dossiers."""
    from . import accueil5689, crm5688, memoire5688, tableau5688
    from .actuellement5695 import plis_fermes
    from .membres5650 import viewer_hidden
    hidden = viewer_hidden() or frozenset()
    prefs = tableau5688.charger(desk, owner)
    masques, fermes = set(prefs['masques']), plis_fermes(desk, owner)
    # 5.6.101 (lot P, P02) : avec la nouvelle présentation et l'ordre par défaut, « Ma journée » est construite par le rang (agenda lu avec les
    # droits de la personne) : la version de la colonne n'est plus calculée pour rien (repère vide, invisible, si le rang échouait)
    from .accueil56100 import nouvelle
    rang_journee = nouvelle(desk, owner) and list(prefs['ordre']) == list(tableau5688.IDS)

    def reprise():
        r = _reprise5689(desk, owner, prefix)
        return ('<div class="c5656-wide c5662-reprise">%s</div>' % r) if r else ''
    constructeurs = (
        ('routines', lambda: accueil5689.routines_bloc(barre, routines, accueil5689.resume_briefing(desk))),
        # 5.6.101 (lot P, P01) : « Style du cabinet » est replié (``accueil5689.page``) : son contenu est chargé à l'ouverture du pli
        ('style', lambda: '<section class="c530-card" id="c530-style" aria-label="Style du cabinet">%s</section>' % _attente56101('style', prefix)),
        ('file', lambda: '<div class="c5662-file" id="c5656-file">%s</div>' % (queue or '')),
        ('activite', lambda: '<section class="c530-card" id="c530-feed" aria-labelledby="c530-t-agent">%s</section>' % feed_html(desk, prefix)),
        ('journee', lambda: '<!--p101:journee-->' if rang_journee else '<section class="c530-card" id="c530-day" aria-labelledby="c530-t-day">%s</section>' % day_html(desk, prefix)),
        ('veille', lambda: '<section class="c530-card c5656-wide" id="c5632-veille" aria-labelledby="c5632-t-veille">%s</section>' % veille_card(desk, prefix, owner)),
        ('reprise', reprise), ('societes', lambda: crm5688.today_html(desk, prefix, compact=nouvelle(desk, owner))),   # 5.6.118 (lot H, H2) : annonces dans la file
        ('memoire', lambda: memoire5688.panel_html(desk, owner, '', hidden)))
    blocs = {}
    for bloc, construire in constructeurs:
        if bloc in masques:
            continue
        blocs[bloc] = _differe5696(bloc) if bloc in DIFFERES and bloc in fermes else construire()
    return accueil5689.page(desk, prefix, owner, {'date': when, 'entete': header, 'bandeaux': bandeaux, 'matin': matin, 'blocs': blocs, 'composeur': COMPOSEUR % (thread_html(desk, prefix), ''), 'tiroir': TIROIR})


def _attente56101(nom, prefix):
    from .aujourdhui56101 import attente
    return attente(nom, prefix)


def _hv10(desk, prefix, owner):
    """5.6.122 (HV10) : « Travail à reprendre » en tête d'Aujourd'hui (jamais replié : une interruption doit se voir) ; vide s'il n'y a rien."""
    r = ''
    try:
        from .continuite56122 import bloc_html
        r = bloc_html(desk, owner, prefix)
    except Exception:   # noqa: BLE001 — Aujourd'hui s'affiche sans ce bloc
        pass
    try:   # 5.6.122 (HV12) : prochaines diligences d'exécution (suites après signature ou jugement)
        from .i18n5631 import role as _role122
        from .suivi56122 import bloc_html as _suivi122
        r += _suivi122(desk, (owner, _role122()), prefix)
    except Exception:   # noqa: BLE001
        pass
    return ('<section class="c530-card c5656-wide hv10-carte" aria-label="Travail à reprendre">%s</section>' % r) if r else ''


def _reprise5689(desk, owner, prefix):
    try:
        from .reprise5657 import card_html as _reprise57
        return _reprise57(desk, owner, prefix)
    except Exception:   # noqa: BLE001 — la carte de reprise ne doit jamais empêcher l'affichage d'Aujourd'hui
        return ''


def _part5696(desk, prefix, bloc):
    """Bloc du bas demandé à l'ouverture de son pli : mêmes fonctions, même compte et mêmes dossiers masqués que la page complète."""
    from .affichage5696 import compte_courant
    from .membres5650 import viewer_hidden
    owner = compte_courant()
    if bloc == 'veille':
        return veille_card(desk, prefix, owner)
    if bloc == 'reprise':
        r = _reprise5689(desk, owner, prefix)
        return ('<div class="c5656-wide c5662-reprise">%s</div>' % r) if r else ''
    if bloc == 'societes':
        from .crm5688 import today_html
        from .accueil56100 import nouvelle
        return today_html(desk, prefix, compact=nouvelle(desk, owner))   # 5.6.118 (lot H, H2) : annonces dans la file, pas répétées ici
    from .memoire5688 import panel_html
    return panel_html(desk, owner, '', viewer_hidden() or frozenset())


def _personnel5688(desk, prefix, html, owner):
    """5.6.88 : blocs facultatifs (veille des sociétés, mémoire à valider), ordre, masquage et couleur de la personne ; un incident rend la page d'origine."""
    from . import tableau5688
    try:
        from . import crm5688, memoire5688
        from .i18n5631 import role
        from .membres5650 import viewer_hidden
        hidden = viewer_hidden() or frozenset()
        from .accueil56100 import nouvelle
        extras = {'societes': crm5688.today_html(desk, prefix, compact=nouvelle(desk, owner)), 'memoire': memoire5688.panel_html(desk, owner, '', hidden)}
        return tableau5688.appliquer(desk, html, owner, extras, role())
    except Exception as ex:   # noqa: BLE001 — la page Aujourd'hui s'affiche toujours
        import logging
        logging.getLogger(__name__).exception('page personnelle : %s', ex)
        return tableau5688._sans_reperes(html)


def veille_card(desk, prefix, owner='cabinet'):
    """5.6.32 (VJ01) : cadre « Veille juridique » ; une erreur de la veille ne doit jamais empêcher l'affichage d'Aujourd'hui."""
    try:
        from .veille5632 import card_html
        return card_html(desk, prefix, owner)
    except Exception as ex:   # noqa: BLE001 — cadre facultatif
        import logging
        logging.getLogger(__name__).warning('veille5632 card: %s', ex)
        return '<h2 id="c5632-t-veille">Veille juridique</h2><p>Veille momentanément indisponible.</p>'


def _travail5689(desk, prefix):
    from .accueil5689 import travail_html
    return travail_html(desk, prefix)


PARTS = {'thread': thread_html, 'review': review_html, 'feed': feed_html, 'day': day_html, 'travail': _travail5689}


def handle(desk, name, data, method='POST', args=None):
    n = name[len('m530/'):]
    args = dict(args or {})
    # 5.6.1 : préfixe d'adresse de l'interface (ex. /agent-courriel) pour les liens des fragments ; seul un chemin simple est accepté.
    if not re.fullmatch(r'(?:/[A-Za-z0-9_-]{1,40}){0,3}', str(args.get('prefix') or '')):
        args['prefix'] = ''
    if method == 'GET':
        if n == 'guess':
            return guess(desk, args.get('text', ''))
        if n == 'part':
            part = args.get('name', '')
            prefix = str(args.get('prefix') or '')
            if part == 'header':
                return {'html': header_html(desk)}
            if part in DIFFERES:   # 5.6.96 (U06) : bloc replié d'Aujourd'hui, servi à l'ouverture
                return {'html': _part5696(desk, prefix, part)}
            if part not in PARTS:
                raise Stop('route_inconnue')
            return {'html': PARTS[part](desk, prefix)}
        if n == 'item':
            return {'html': item_html(desk, str(args.get('prefix') or ''), str(args.get('id') or ''))}
        if n == 'job':
            from . import jobview561
            return {'html': jobview561.job_html(desk, str(args.get('prefix') or ''), args.get('id'))}
        if n == 'open':
            from . import jobview561
            return jobview561.open_url(desk, args.get('path', ''), args.get('matter', ''))
        raise Stop('route_inconnue')
    if n == 'ask':
        return ask(desk, data)
    if n == 'review':
        return review(desk, data)
    if n == 'revise':
        return revise(desk, data)
    if n == 'retry':
        return retry(desk, data)
    if n == 'stop':
        return stop(desk, data)
    if n == 'clear':
        return clear(desk)
    if n == 'cancel':
        return cancel(desk, data)
    if n == 'task':
        return toggle_task(desk, data)
    routes5624 = {'item/ignore': ignore_item, 'item/trash': trash_item, 'dismiss': dismiss_job, 'event/create': event_create, 'event/edit': event_edit,
                  'event/delete': event_delete, 'task/create': task_create, 'task/edit': task_edit, 'task/delete': task_delete}
    if n in routes5624:   # 5.6.24 : boutons-icônes d'Aujourd'hui
        ensure_schema(desk)
        return routes5624[n](desk, data)
    if n == 'routine':
        kind = str(data.get('kind') or '')
        from . import routines520
        if kind not in routines520.KINDS:
            raise Stop('routine_inconnue')
        from . import routines5652   # 5.6.52 (R06) : passage manuel identifiable, idempotent, distinct de la récurrence
        occ = routines5652.run_now(desk, 'cabinet', 'administrateur', 'r520-' + kind)
        return {'message': 'Génération lancée (travail n° %s).' % occ.get('job_id')}
    if n == 'nextcloud':
        from . import deck530
        return deck530.save_settings(desk, data)
    if n == 'nextcloud/sync':
        job = desk.enqueue('deck530_sync', {}, priority=0)
        return {'message': 'Synchronisation lancée (travail n° %d).' % job}
    raise Stop('route_inconnue')

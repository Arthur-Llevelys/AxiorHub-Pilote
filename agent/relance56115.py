"""5.6.115 (D3) : « Relancer si pas de réponse le… » sur un message envoyé (page Courriels).

Demande de l'avocat : sur un message envoyé, choisir une date ; à cette date, s'il n'y a pas de réponse dans le fil, un brouillon de relance
neutre est préparé et rangé dans « À relire » (brouillons de la messagerie). Il n'est **jamais envoyé seul** : la personne le relit, puis
« Envoyer… » (aperçu, confirmation, file des envois programmés).

- **Programmer** (``programmer``) : geste d'une personne seulement (jamais un travail de l'agent ni un automatisme) ; le message doit être
  un envoi du cabinet (``sens5643.direction`` = ``sent``) ; date du lendemain à un an ; contrôle à 9 h (heure du cabinet). Une relance déjà
  prévue pour ce message est remplacée par la nouvelle date (une seule relance active par message).
- **Réglages respectés**, relus à la programmation ET à l'échéance (``conditions``) : service en mode « brouillons » (pas en observation),
  « Brouillons de courriels » actif (``automation:automatic_mail_drafts_enabled``), suivi des réponses actif pour le compte (profil de
  proactivité activé avec le rôle « Courriels et engagements », A1), et pas d'observation forcée (pause générale, vacances). Quand l'un manque,
  l'écran le dit en une phrase, avec le réglage à changer ; à l'échéance, la relance passe à « impossible » avec son motif (rien n'est déposé).
- **Échéance** (``echeances``, appelé par le cycle de proactivité ``proactive568``) : le message est relu (même Message-ID) ; une réponse d'une
  adresse extérieure au cabinet, arrivée après lui dans le fil, clôt la relance (« réponse reçue ») ; sinon un brouillon de réponse au fil est
  déposé (``mailbox.make_draft`` : destinataires contrôlés, signature, Message-ID propre) puis relu dans Brouillons ; un dépôt dont la preuve
  manque passe « à vérifier » et n'est jamais refait seul.
"""
from datetime import datetime, timedelta, timezone
from email.utils import getaddresses
import hashlib
import json
import re
import sqlite3
import time

from .common import Stop

PREFIXE = 'm56106/envoi/'           # routes servies par ``envoi56106`` (mêmes rôles, même contrôle de requête)
ROUTES_GET = ('relance_etat',)
ROUTES_POST = ('relance', 'relance_annuler')
HEURE_CONTROLE = 9
HORIZON_JOURS = 366
PAR_PASSE = 5
SCHEMA = '''
CREATE TABLE IF NOT EXISTS relance56115(
  id TEXT PRIMARY KEY, owner TEXT NOT NULL, dossier TEXT NOT NULL, uid TEXT NOT NULL, uidvalidity TEXT NOT NULL, message_id TEXT NOT NULL,
  objet TEXT NOT NULL DEFAULT '', destinataires TEXT NOT NULL DEFAULT '', echeance REAL NOT NULL,
  etat TEXT NOT NULL CHECK (etat IN ('programmee','preparee','reponse_recue','impossible','annulee','a_verifier')),
  motif TEXT NOT NULL DEFAULT '', brouillon TEXT NOT NULL DEFAULT '', cree REAL NOT NULL, maj REAL NOT NULL);
CREATE INDEX IF NOT EXISTS relance56115_echeance ON relance56115(etat, echeance);
CREATE INDEX IF NOT EXISTS relance56115_message ON relance56115(owner, message_id);
'''
# 5.6.115 : table déclarée à l'export du cabinet (export5688.MODULES_DECLARANTS), rangée par dossier
EXPORT = (('courriels', 'relances_si_pas_de_reponse', 'relance56115', 'desk.sqlite3', 'dossier'),)
ETATS = {'programmee': 'Relance prévue', 'preparee': 'Brouillon de relance prêt dans À relire', 'reponse_recue': 'Réponse reçue : pas de relance',
         'impossible': 'Relance impossible', 'annulee': 'Relance annulée', 'a_verifier': 'Dépôt de la relance à vérifier dans Brouillons'}
MESSAGES = {
    'mode_observation': 'Relance impossible : le service est en mode « observation » ; aucun brouillon ne peut être préparé.',
    'brouillons_automatiques_en_pause': 'Relance impossible : « Brouillons de courriels » est en pause (Ce qu’AxiorHub prépare en arrière-plan).',
    'suivi_reponses_desactive': 'Relance impossible : le suivi des réponses n’est pas activé pour votre compte (Paramètres › Proactivité, '
                                'rôle « Courriels et engagements »).',
    'observation_proactivite': 'Relance impossible pour le moment : vos initiatives sont en observation (pause, vacances ou dossier exclu).',
    'relance_message_non_envoye': 'Ce message n’est pas un envoi du cabinet : la relance ne s’applique qu’à un message envoyé.',
    'relance_date_invalide': 'Choisissez une date de relance à partir de demain, dans l’année qui vient.',
    'relance_introuvable': 'Relance introuvable.',
    'relance_deja_traitee': 'Cette relance est déjà traitée : elle ne peut plus être annulée.',
    'relance_programmee': 'Relance prévue : si personne n’a répondu, un brouillon de relance sera prêt dans À relire. Rien ne part sans vous.',
    'relance_annulee': 'Relance annulée.',
    'message_relance_introuvable': 'Le message d’origine n’a pas été retrouvé (déplacé ou supprimé) : aucune relance préparée.',
    'reponse_recue': 'Une réponse est arrivée dans le fil : aucune relance préparée.',
}
LIENS = {'suivi_reponses_desactive': '/parametres/proactivite', 'observation_proactivite': '/parametres/proactivite'}
CORPS = ('Bonjour,\n\nJe me permets de revenir vers vous à la suite de mon courriel du %s, resté sans réponse à ce jour.\n\n'
         'Pourriez-vous m’indiquer où en est ce point ?\n\nBien cordialement,')


def ensure_schema(desk):
    """Création idempotente au démarrage (``envoi56106.ensure_schema``, appelé par ``Desk``)."""
    desk.db.executescript(SCHEMA)


def message(code):
    return MESSAGES.get(code) or code


def _drafts_actifs(desk):
    return bool(desk.settings('automation:automatic_mail_drafts_enabled',
                              (desk.c.get('orchestrator') or {}).get('automatic_mail_drafts_enabled', True)))


def conditions(desk, owner, matter=''):
    """Réglages qui empêchent la relance, dans l'ordre où la personne les règle : [code]. Liste vide : relance possible."""
    from . import settings568
    out = []
    if desk.c.get('mode') != 'drafts':
        out.append('mode_observation')
    if not _drafts_actifs(desk):
        out.append('brouillons_automatiques_en_pause')
    p = settings568.profile(desk, str(owner or 'cabinet'))
    if not p.get('enabled') or 'A1' not in (p.get('roles') or []):
        out.append('suivi_reponses_desactive')
    elif settings568.mode(desk, str(owner or 'cabinet'), matter) == 'observe':
        out.append('observation_proactivite')
    return out


def _zone(desk):
    from .envoi56106 import _zone as zone
    return zone(desk)


def _echeance(desk, texte, now):
    m = re.fullmatch(r'(\d{4})-(\d{2})-(\d{2})', str(texte or '').strip())
    if not m:
        raise Stop('relance_date_invalide')
    try:
        ts = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), HEURE_CONTROLE, 0, tzinfo=_zone(desk)).timestamp()
    except (ValueError, OverflowError):
        raise Stop('relance_date_invalide') from None
    demain = datetime.fromtimestamp(now, _zone(desk)).date() + timedelta(days=1)
    if datetime.fromtimestamp(ts, _zone(desk)).date() < demain or ts > now + HORIZON_JOURS * 86400:
        raise Stop('relance_date_invalide')
    return ts


def _vue(desk, row):
    from .envoi56106 import libelle
    return {'id': row['id'], 'etat': row['etat'], 'etat_libelle': ETATS.get(row['etat'], row['etat']), 'echeance': libelle(desk, row['echeance']),
            'motif': message(row['motif']) if row['motif'] else '', 'annulable': row['etat'] == 'programmee', 'objet': row['objet']}


def _table(desk):
    try:
        return bool(desk.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='relance56115'").fetchone())
    except sqlite3.Error:
        return False


def etat(desk, owner, dossier='', uid=''):
    """Lecture seule : relance possible ou non (motifs en clair) et relances connues de ce message (dossier, UID) pour ce compte."""
    motifs = conditions(desk, owner)
    rows = []
    if uid and _table(desk):
        rows = desk.db.execute('SELECT * FROM relance56115 WHERE owner=? AND dossier=? AND uid=? ORDER BY cree DESC LIMIT 5',
                               (str(owner or 'cabinet'), str(dossier)[:200], str(uid)[:20])).fetchall()
    return {'possible': not motifs, 'motifs': [{'code': c, 'texte': message(c), 'lien': LIENS.get(c, '')} for c in motifs],
            'relances': [_vue(desk, r) for r in rows], 'heure': '%d h' % HEURE_CONTROLE}


def _lire(desk, box, dossier, uid, uidvalidity):
    from .mailbox import Mailbox
    client = box or Mailbox(desk.c['mail'])
    try:
        mail = client.fetch(str(dossier), str(uid), headers_only=True)
    finally:
        if box is None:
            client.close()
    if uidvalidity and str(mail.uidvalidity) != str(uidvalidity):
        raise Stop('message_relance_introuvable')
    return mail


def _externes(desk, mail):
    from .sens5643 import identities
    own = identities(desk.c['mail'])
    return [a.lower() for _, a in getaddresses([str(mail.msg.get('To', ''))]) if '@' in str(a or '') and a.lower() not in own]


def programmer(desk, owner, role, dossier, uid, uidvalidity, date_texte, now=None, box=None):
    """Geste de la personne : la relance est notée (aucun dépôt, aucun envoi maintenant). Réglage manquant : refus avec son motif."""
    from .envoi56106 import _humain_requis
    from .sens5643 import direction
    _humain_requis(desk)
    now = time.time() if now is None else now
    owner = str(owner or 'cabinet')
    echeance = _echeance(desk, date_texte, now)
    motifs = conditions(desk, owner)
    if motifs:
        raise Stop(motifs[0])
    if not re.fullmatch(r'\d{1,12}', str(uid or '')):
        raise Stop('message_relance_introuvable')
    mail = _lire(desk, box, dossier, uid, uidvalidity)
    if direction(mail, desk.c['mail']) != 'sent' or not mail.mid or not _externes(desk, mail):
        raise Stop('relance_message_non_envoye')
    ensure_schema(desk)
    desk.db.execute("UPDATE relance56115 SET etat='annulee', maj=? WHERE owner=? AND message_id=? AND etat='programmee'", (now, owner, mail.mid))
    ident = hashlib.sha256(('%s|%s|%s' % (owner, mail.mid, now)).encode()).hexdigest()[:24]
    desk.db.execute('INSERT INTO relance56115(id,owner,dossier,uid,uidvalidity,message_id,objet,destinataires,echeance,etat,cree,maj) '
                    "VALUES(?,?,?,?,?,?,?,?,?,'programmee',?,?)",
                    (ident, owner, str(dossier)[:200], str(mail.uid), str(mail.uidvalidity), mail.mid, mail.subject[:200],
                     json.dumps(_externes(desk, mail)), echeance, now, now))
    desk.db.commit()
    desk.audit('relance56115_programmee', {'jours': round((echeance - now) / 86400)})
    row = desk.db.execute('SELECT * FROM relance56115 WHERE id=?', (ident,)).fetchone()
    return {**_vue(desk, row), 'message': message('relance_programmee')}


def annuler(desk, owner, ident, now=None):
    now = time.time() if now is None else now
    row = desk.db.execute('SELECT * FROM relance56115 WHERE id=? AND owner=?', (str(ident or ''), str(owner or 'cabinet'))).fetchone() \
        if _table(desk) else None
    if row is None:
        raise Stop('relance_introuvable')
    if row['etat'] != 'programmee':
        raise Stop('relance_deja_traitee')
    desk.db.execute("UPDATE relance56115 SET etat='annulee', maj=? WHERE id=? AND etat='programmee'", (now, row['id']))
    desk.db.commit()
    desk.audit('relance56115_annulee', {})
    return {**_vue(desk, desk.db.execute('SELECT * FROM relance56115 WHERE id=?', (row['id'],)).fetchone()), 'message': message('relance_annulee')}


def _clore(desk, row, etat_, motif='', brouillon='', now=None):
    desk.db.execute('UPDATE relance56115 SET etat=?, motif=?, brouillon=?, maj=? WHERE id=?',
                    (etat_, motif, brouillon, time.time() if now is None else now, row['id']))
    desk.db.commit()


def _une(desk, row, client, now):
    from .mailbox import make_draft
    from .sens5643 import identities
    from .signature56102 import pour_config
    motifs = conditions(desk, row['owner'])
    if motifs:
        _clore(desk, row, 'impossible', motifs[0], now=now)
        return 'impossible'
    cfg = desk.c['mail']
    try:
        original = client.fetch(row['dossier'], row['uid'], headers_only=True)
    except Stop:
        original = None
    if original is None or str(original.uidvalidity) != row['uidvalidity'] or original.mid != row['message_id']:
        _clore(desk, row, 'impossible', 'message_relance_introuvable', now=now)
        return 'impossible'
    own = identities(cfg)
    fil = client.thread(original)
    if any(str(m.sender or '').lower() not in own and m.timestamp > original.timestamp for m in fil):
        _clore(desk, row, 'reponse_recue', 'reponse_recue', now=now)
        return 'reponse_recue'
    cle = hashlib.sha256(('relance56115|' + row['id']).encode()).hexdigest()
    mid = '<axiorhub-%s@mail-agent.local>' % cle
    if not client.find_own_draft(mid):
        date = original.timestamp.astimezone(_zone(desk)).strftime('%d/%m/%Y')
        try:
            signature = pour_config(desk.c, row['owner'])
        except Exception:   # noqa: BLE001 — signature illisible : celle de Paramètres (make_draft)
            signature = None
        to = ', '.join(json.loads(row['destinataires'] or '[]'))
        draft = make_draft(original, cfg, CORPS % date, cle, to=to, signature=signature)
        draft['X-AxiorHub-Automation'] = 'relance56115'
        _clore(desk, row, 'a_verifier', '', mid, now=now)            # intention écrite avant le dépôt : jamais un second dépôt en aveugle
        client.append_draft(draft)
        client.verify_draft(draft)
    _clore(desk, row, 'preparee', '', mid, now=now)
    desk.audit('relance56115_preparee', {})
    try:
        from .live430 import emit
        emit(desk, 'produced', 'Brouillon de relance prêt dans À relire (non envoyé)', dedupe='relance56115-' + row['id'])
    except Exception:   # noqa: BLE001 — annonce facultative
        pass
    return 'preparee'


def echeances(desk, owner=None, now=None, box=None):
    """Relances arrivées à échéance (au plus ``PAR_PASSE`` par passage). Rien n'est envoyé : un brouillon au plus, relu dans Brouillons."""
    now = time.time() if now is None else now
    if not _table(desk):
        return {}
    sql, args = "SELECT * FROM relance56115 WHERE etat='programmee' AND echeance<=?", [now]
    if owner is not None:
        sql += ' AND owner=?'
        args.append(str(owner))
    rows = desk.db.execute(sql + ' ORDER BY echeance LIMIT ?', args + [PAR_PASSE]).fetchall()
    if not rows:
        return {}
    from .mailbox import Mailbox
    client = box or Mailbox(desk.c['mail'])
    out = {}
    try:
        for row in rows:
            try:
                resultat = _une(desk, row, client, now)
            except Stop as ex:
                code = str(ex).split(':')[0]
                courant = desk.db.execute('SELECT etat FROM relance56115 WHERE id=?', (row['id'],)).fetchone()[0]
                if courant != 'a_verifier':   # dépôt commencé : doute gardé (jamais refait seul) ; sinon motif en clair
                    _clore(desk, row, 'impossible', code, now=now)
                resultat = courant if courant == 'a_verifier' else 'impossible'
            out[resultat] = out.get(resultat, 0) + 1
    finally:
        if box is None:
            client.close()
    return out


def api(desk, owner, role, route, data):
    """Routes servies par ``envoi56106`` : ``relance_etat`` (GET), ``relance`` et ``relance_annuler`` (POST)."""
    if route == 'relance_etat':
        return etat(desk, owner, str((data or {}).get('dossier') or ''), str((data or {}).get('uid') or ''))
    if route == 'relance':
        return programmer(desk, owner, role, str(data.get('dossier') or ''), str(data.get('uid') or ''), str(data.get('uidvalidity') or ''),
                          str(data.get('date') or ''))
    return annuler(desk, owner, str(data.get('id') or ''))

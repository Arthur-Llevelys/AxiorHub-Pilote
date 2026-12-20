"""5.6.127 (lot MC, point 4) : message d'absence envoyé par AxiorHub quand le serveur n'a pas Sieve (ou pas l'extension « vacation »).

**Exception D10** (décision de l'avocat du 19 décembre 2026) à la règle « aucun module de l'agent ne déclenche un envoi » : ce module est le
SEUL autorisé à atteindre le circuit d'envoi (liste fermée dans ``test_v490``), et seulement pendant une absence que l'avocat a lui-même
programmée et confiée à AxiorHub (état ``locale``). Rien d'autre que la réponse d'absence ne peut partir d'ici.

Le message d'absence se met d'abord SUR LE SERVEUR (``sieve56127``). Quand c'est impossible, il peut être confié à AxiorHub : la page
le dit clairement (« AxiorHub répond tant qu'il tourne : poste éteint ou AxiorHub fermé, pas de réponse »). Mêmes réglages (du … au …,
objet, texte, une réponse par correspondant tous les N jours, contacts connus seulement).

Appelé par le moteur des courriels (``engine.run``) après le traitement de chaque courriel de la boîte de réception. Garde-fous RFC 3834,
tous vérifiés avant tout envoi : période en cours ; jamais à une adresse du cabinet ; jamais aux listes (``List-Id``, ``List-Unsubscribe``,
``List-Post``, ``Precedence: bulk|list|junk``) ; jamais à un courriel ``Auto-Submitted`` autre que ``no``, ni à une réponse automatique
connue (``X-Auto-Response-Suppress``, ``X-Autoreply``, ``X-Autorespond``) ; jamais aux adresses « noreply », robots, MAILER-DAEMON,
postmaster ; jamais sans adresse de retour (``Return-Path: <>``) ; seulement si le cabinet est destinataire direct (À ou Cc) ; une seule
réponse par correspondant sur la période choisie (journal) ; au plus ``MAX_PAR_JOUR`` réponses par jour. La réponse porte
``Auto-Submitted: auto-replied`` (RFC 3834) et ``In-Reply-To`` / ``References``. Le journal garde l'adresse du correspondant, le jour et le
Message-ID de la réponse, jamais le texte reçu.
"""
from datetime import date, datetime, timedelta, timezone
from email import policy
from email.message import EmailMessage
from email.utils import format_datetime, getaddresses, make_msgid, parseaddr
import json
from pathlib import Path
import re
import sqlite3

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('cabinet', 'reponses_d_absence_envoyees', 'absence56127_envois', 'desk.sqlite3', None),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS absence56127_envois(id INTEGER PRIMARY KEY AUTOINCREMENT, compte TEXT NOT NULL, correspondant TEXT NOT NULL,
  le TEXT NOT NULL, message_id TEXT NOT NULL, issue TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS absence56127_envois_c ON absence56127_envois(compte, correspondant, le)'''
MAX_PAR_JOUR = 200
ROBOTS = re.compile(r'^(?:no-?reply|ne-?pas-?repondre|nepasrepondre|do-?not-?reply|mailer-daemon|postmaster|bounces?|notifications?|'
                    r'automated|auto-?reply|robot|daemon)([+._-].*)?$', re.I)


def compte(config):
    cfg = config.get('mail') or {}
    return '%s@%s' % (cfg.get('username') or '', cfg.get('host') or '')


def _absence(db, compte_):
    try:
        cur = db.execute("SELECT * FROM sieve56127_absences WHERE compte=? AND etat='locale'", (compte_,))
    except sqlite3.Error:
        return None
    row = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], row)) if row else None


def motif_de_refus(msg, absence, propres, contacts, deja, aujourdhui):
    """'' si une réponse d'absence peut partir ; sinon la raison."""
    if not absence:
        return 'aucune_absence'
    if not absence['debut'] <= aujourdhui.isoformat() <= absence['fin']:
        return 'hors_periode'
    try:   # un courriel reçu AVANT le début de l'absence (retraité plus tard) n'appelle pas de réponse
        from email.utils import parsedate_to_datetime
        recu_le = parsedate_to_datetime(str(msg.get('Date', '')))
        if recu_le and recu_le.date().isoformat() < absence['debut']:
            return 'anterieur_a_l_absence'
    except (TypeError, ValueError):
        pass
    expediteur = parseaddr(str(msg.get('Reply-To') or msg.get('From') or ''))[1].lower()
    if not expediteur or '@' not in expediteur:
        return 'sans_expediteur'
    if expediteur in propres:
        return 'adresse_du_cabinet'
    if str(msg.get('Return-Path', '')).strip() == '<>':
        return 'sans_adresse_de_retour'
    if any(msg.get(h) for h in ('List-Id', 'List-Unsubscribe', 'List-Post')) or \
            str(msg.get('Precedence', '')).strip().lower() in ('bulk', 'list', 'junk'):
        return 'liste_de_diffusion'
    auto = str(msg.get('Auto-Submitted', '')).strip().lower()
    if (auto and auto != 'no') or any(msg.get(h) for h in ('X-Auto-Response-Suppress', 'X-Autoreply', 'X-Autorespond')):
        return 'reponse_automatique'
    if ROBOTS.match(expediteur.split('@', 1)[0]):
        return 'adresse_de_robot'
    destinataires = {a.lower() for _n, a in getaddresses([str(msg.get('To', '')), str(msg.get('Cc', ''))])}
    if propres and not (propres & destinataires):
        return 'pas_destinataire_direct'      # copie cachée, alias de liste : RFC 3834, § 2
    if absence.get('contacts_seuls') and expediteur not in contacts:
        return 'contact_inconnu'
    if deja:
        return 'deja_repondu'
    return ''


def reponse(msg, absence, de):
    out = EmailMessage(policy=policy.SMTP)
    out['From'] = de
    out['To'] = parseaddr(str(msg.get('Reply-To') or msg.get('From') or ''))[1]
    out['Subject'] = absence['objet']
    out['Date'] = format_datetime(datetime.now(timezone.utc))
    out['Message-ID'] = make_msgid(domain=(de.rsplit('@', 1)[-1] or 'localhost'))
    if msg.get('Message-ID'):
        out['In-Reply-To'] = str(msg['Message-ID'])
        out['References'] = (str(msg.get('References', '')) + ' ' + str(msg['Message-ID'])).strip()
    out['Auto-Submitted'] = 'auto-replied'
    out['X-Auto-Response-Suppress'] = 'All'
    out.set_content(absence['texte'].replace('\r\n', '\n').rstrip() + '\n')
    return out


def apres_reception(config, msg, envoyer=None, aujourdhui=None):
    """Après le traitement d'un courriel reçu : réponse d'absence si tout le permet. Ne lève jamais d'exception ; rend le motif, 'envoye'
    ou 'echec'."""
    try:
        chemin = Path(str(config.get('state_dir') or '')) / 'desk.sqlite3'
        if not chemin.exists():
            return 'aucune_absence'
        db = sqlite3.connect(str(chemin), timeout=5)
        try:
            c = compte(config)
            absence = _absence(db, c)
            if not absence:
                return 'aucune_absence'
            for instruction in SCHEMA.split(';'):
                db.execute(instruction)
            from .juridiction56120 import zone
            aujourdhui = aujourdhui or datetime.now(zone()).date()   # jour du cabinet (fuseau posé par le travail en cours)
            from .mailbox import own_addresses
            propres = own_addresses(config.get('mail') or {})
            expediteur = parseaddr(str(msg.get('Reply-To') or msg.get('From') or ''))[1].lower()
            depuis = (aujourdhui - timedelta(days=int(absence['jours']) - 1)).isoformat()
            deja = db.execute("SELECT 1 FROM absence56127_envois WHERE compte=? AND correspondant=? AND le>=? AND issue='envoye'",
                              (c, expediteur, depuis)).fetchone() is not None
            contacts = set()
            if absence.get('contacts_seuls'):
                row = db.execute("SELECT value FROM settings WHERE key='sieve56127:contacts'").fetchone()
                try:
                    contacts = set(json.loads(json.loads(row[0]))) if row else set()
                except (ValueError, TypeError):
                    contacts = set()
            motif = motif_de_refus(msg, absence, propres, contacts, deja, aujourdhui)
            if motif:
                return motif
            if db.execute("SELECT COUNT(*) FROM absence56127_envois WHERE compte=? AND le>=? AND issue='envoye'",
                          (c, aujourdhui.isoformat())).fetchone()[0] >= MAX_PAR_JOUR:
                return 'plafond_du_jour'
            de = str((config.get('mail') or {}).get('from_address') or '')
            message = reponse(msg, absence, de)
            if envoyer is None:
                from .send490 import _smtp_send, smtp_config

                class _Bureau:
                    c = config
                smtp = smtp_config(_Bureau)
                if not smtp:
                    return 'smtp_absent'
                envoyer = lambda m, dest: _smtp_send(smtp, m, de, [dest])
            try:
                envoyer(message, expediteur)
                issue = 'envoye'
            except Exception:   # noqa: BLE001 — échec noté, aucune nouvelle tentative en boucle
                issue = 'echec'
            db.execute('INSERT INTO absence56127_envois(compte,correspondant,le,message_id,issue) VALUES (?,?,?,?,?)',
                       (c, expediteur, aujourdhui.isoformat(), str(message['Message-ID'])[:300], issue))
            db.commit()
            return issue
        finally:
            db.close()
    except Exception:   # noqa: BLE001 — la réception des courriels ne tombe jamais à cause du message d'absence
        return 'erreur'

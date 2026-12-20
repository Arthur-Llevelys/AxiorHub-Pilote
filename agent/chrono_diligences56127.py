"""5.6.127 (lot MC, point 6) : chronomètre des diligences sur les courriels des dossiers.

Distinct du chronomètre ANONYME de la 5.6.101 (``chrono56101`` : mesure personnelle, sans dossier ni contenu) et du chronomètre de
facturation par dossier de la 5.6.121 (FA8), dont il reprend le circuit d'inscription (``gestion56109.signaler_trace``, durée « mesurée »).

- Le navigateur compte le temps passé sur un courriel (lecture et réponse) : bouton « Chronométrer », ou démarrage automatique à
  l'ouverture si la personne l'a choisi (désactivé par défaut) ; pause et reprise ; arrêt au changement de courriel, à la fermeture de la
  page, à l'envoi, ou après une inactivité réglable (5 minutes par défaut, temps d'inactivité retiré). Il n'envoie que la durée et la
  référence du courriel (UID, dossier IMAP, UIDVALIDITY), jamais le contenu.
- Le serveur relit les en-têtes du courriel (Message-ID, objet, expéditeur, date), retrouve le dossier auquel il est RATTACHÉ (registre
  ``message_dossier5697`` ; jamais une simple proposition) et inscrit une diligence « mesurée » : libellé « Lecture et réponse au courriel
  de … du … », une diligence par courriel, par jour et par personne ; les mesures suivantes du même jour s'y ajoutent (jusqu'à 24 h). Une
  diligence déjà validée n'est jamais modifiée : la mesure suivante en ouvre une autre. Tout reste à valider dans la préfacturation : rien
  n'est facturé sans validation.
- Courriel sans dossier : la durée attend « à rattacher » (liste de la personne) ; rattachée plus tard au dossier choisi.
- Clé d'idempotence par mesure : un envoi répété (connexion coupée, deux onglets) n'est compté qu'une fois.
"""
from datetime import datetime, timezone
from email.utils import parseaddr
import hashlib
import json
import math
import re

from .common import Stop

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('dossiers', 'temps_mesures_sur_les_courriels', 'chrono56127_mesures', 'desk.sqlite3', 'matter'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS chrono56127_mesures(id INTEGER PRIMARY KEY AUTOINCREMENT, cle TEXT NOT NULL UNIQUE, compte TEXT NOT NULL,
  message_ref TEXT NOT NULL, mail_key TEXT NOT NULL DEFAULT '', matter TEXT NOT NULL DEFAULT '', jour TEXT NOT NULL, secondes INTEGER NOT NULL,
  libelle TEXT NOT NULL, diligence TEXT NOT NULL DEFAULT '', etat TEXT NOT NULL CHECK (etat IN ('inscrite','a_rattacher','ecartee')), le TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS chrono56127_mesures_c ON chrono56127_mesures(compte, etat)'''
PREFIXE = 'm56127/chrono/'
REGLAGE = 'chrono56127:'
DEFAUTS = {'auto': False, 'inactivite_min': 5}
MIN_SECONDES, MAX_SECONDES = 5, 4 * 3600
CLE = re.compile(r'^[A-Za-z0-9_.:-]{8,120}$')
MESSAGES = {'mesure_invalide': 'Mesure invalide.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
            'introuvable': 'Courriel ou mesure introuvable.', 'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}


def schema(desk):
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def reglages(desk, owner):
    r = desk.settings(REGLAGE + str(owner), {}) or {}
    r = r if isinstance(r, dict) else {}
    try:
        inactivite = max(1, min(int(r.get('inactivite_min') or DEFAUTS['inactivite_min']), 60))
    except (TypeError, ValueError):
        inactivite = DEFAUTS['inactivite_min']
    return {'auto': bool(r.get('auto')), 'inactivite_min': inactivite}


def regler(desk, acteur, data):
    owner, _role = acteur
    brut = data.get('inactivite_min')
    try:
        inactivite = DEFAUTS['inactivite_min'] if brut in (None, '') else int(brut)
    except (TypeError, ValueError):
        raise Stop('mesure_invalide') from None
    if not 1 <= inactivite <= 60:
        raise Stop('mesure_invalide')
    r = {'auto': str(data.get('auto') or '').lower() in ('1', 'on', 'true', 'oui'), 'inactivite_min': inactivite}
    desk.setting(REGLAGE + str(owner), r)
    return {'ok': True, 'reglages': r, 'message': 'Réglage du chronomètre enregistré.'}


def _jour(desk):
    try:
        from .gestion56109 import jour_cabinet
        return jour_cabinet(desk).isoformat()
    except Exception:   # noqa: BLE001
        return datetime.now().date().isoformat()


def _libelle(mail):
    nom, adresse = parseaddr(str(mail.msg.get('From', '')))
    quand = mail.timestamp.strftime('%d/%m/%Y') if getattr(mail, 'timestamp', None) else ''
    return ('Lecture et réponse au courriel de %s%s' % (nom or adresse or 'correspondant', (' du ' + quand) if quand else ''))[:200]


def _source(compte, message_ref, jour, rang=1):
    base = hashlib.sha256(('%s|%s|%s' % (compte, message_ref, jour)).encode('utf-8')).hexdigest()[:32]
    return 'mel-%s%s' % (base, '' if rang == 1 else '-%d' % rang)


def inscrire(desk, acteur, matter, message_ref, jour, minutes, libelle):
    """Diligence « mesurée » du jour pour ce courriel : créée, ou complétée si elle existe et n'est pas encore validée."""
    from . import gestion56109 as G
    compte = str(acteur[0])
    for rang in range(1, 50):
        source = _source(compte, message_ref, jour, rang)
        row = desk.db.execute("SELECT d.id, d.statut, d.minutes FROM prefact_traces56109 t JOIN prefact_diligences56109 d ON d.id=t.diligence "
                              "WHERE t.trace=?", ('travail|' + source,)).fetchone()
        if row is None:
            return G.signaler_trace(desk, acteur, {'dossier': matter, 'nature': 'travail', 'source': source, 'jour': jour, 'minutes': str(minutes),
                                                   'origine': 'mesuree', 'libelle': libelle})['diligence']
        if row['statut'] not in G.FINAUX:
            total = min(1440, int(row['minutes'] or 0) + int(minutes))
            desk.db.execute("UPDATE prefact_diligences56109 SET minutes=?, origine_duree='mesuree', version=version+1, modifie_le=? WHERE id=?",
                            (total, _now(), row['id']))
            G._rafraichir(desk, row['id'])
            desk.db.commit()
            return row['id']
    raise Stop('mesure_invalide')


def mesurer(desk, acteur, data, box=None):
    """Une mesure envoyée par le navigateur : inscrite au dossier rattaché, ou mise « à rattacher »."""
    from . import dossiers5697, lecteur56106
    from .messages5697 import cle_canonique, compte_de
    owner, role = acteur
    if role not in ('administrateur', 'avocat', 'assistant'):
        raise Stop('role_insuffisant')
    cle = str(data.get('cle') or '')
    try:
        secondes = int(data.get('secondes'))
    except (TypeError, ValueError):
        raise Stop('mesure_invalide') from None
    if not CLE.match(cle) or not MIN_SECONDES <= secondes <= MAX_SECONDES:
        raise Stop('mesure_invalide')
    schema(desk)
    deja = desk.db.execute('SELECT * FROM chrono56127_mesures WHERE cle=?', (cle,)).fetchone()
    if deja:
        return {'ok': True, 'etat': deja['etat'], 'deja': True, 'message': 'Mesure déjà enregistrée.'}
    own = box is None
    box = box or lecteur56106._boite(desk)
    try:
        mail, ref, folder = lecteur56106.lire(desk, acteur, box, data, corps=False)
    finally:
        if own:
            lecteur56106._fermer(box)
    compte = compte_de(desk.c.get('mail'))
    message_ref = dossiers5697.reference_message(compte, folder, str(ref.uidvalidity), str(mail.uid), mail.mid or '')
    mail_key = cle_canonique(compte, folder, str(ref.uidvalidity), str(mail.uid))
    matter = dossiers5697.dossier_du_message(desk, compte, folder, str(ref.uidvalidity), str(mail.uid), mail.mid or '') or ''
    jour, libelle = _jour(desk), _libelle(mail)
    minutes = max(1, math.ceil(secondes / 60))
    diligence, etat = '', 'a_rattacher'
    if matter:
        diligence, etat = inscrire(desk, acteur, matter, message_ref, jour, minutes, libelle), 'inscrite'
    desk.db.execute('INSERT INTO chrono56127_mesures(cle,compte,message_ref,mail_key,matter,jour,secondes,libelle,diligence,etat,le) '
                    'VALUES (?,?,?,?,?,?,?,?,?,?,?)', (cle, str(owner)[:120], message_ref, mail_key, matter, jour, secondes, libelle, diligence, etat, _now()))
    desk.db.commit()
    texte = ('%d min ajoutée(s) aux diligences du dossier, à valider dans la préfacturation.' % minutes) if matter else \
        ('%d min en attente : rattachez ce courriel à un dossier.' % minutes)
    return {'ok': True, 'etat': etat, 'minutes': minutes, 'diligence': diligence, 'message': texte}


def a_rattacher(desk, acteur):
    schema(desk)
    return [dict(r) for r in desk.db.execute("SELECT id, jour, secondes, libelle FROM chrono56127_mesures WHERE compte=? AND etat='a_rattacher' "
                                             'ORDER BY id DESC LIMIT 100', (str(acteur[0]),))]


def rattacher(desk, acteur, ident, matter):
    """Une mesure en attente rejoint le dossier choisi (droits du dossier relus par la préfacturation)."""
    schema(desk)
    row = desk.db.execute("SELECT * FROM chrono56127_mesures WHERE id=? AND compte=? AND etat='a_rattacher'", (int(ident), str(acteur[0]))).fetchone()
    if not row:
        raise Stop('introuvable')
    minutes = max(1, math.ceil(row['secondes'] / 60))
    diligence = inscrire(desk, acteur, str(matter), row['message_ref'], row['jour'], minutes, row['libelle'])
    desk.db.execute("UPDATE chrono56127_mesures SET etat='inscrite', matter=?, diligence=? WHERE id=?", (str(matter), diligence, row['id']))
    desk.db.commit()
    return {'ok': True, 'diligence': diligence, 'message': 'Durée rattachée au dossier, à valider dans la préfacturation.'}


def ecarter(desk, acteur, ident):
    schema(desk)
    n = desk.db.execute("UPDATE chrono56127_mesures SET etat='ecartee' WHERE id=? AND compte=? AND etat='a_rattacher'", (int(ident), str(acteur[0]))).rowcount
    desk.db.commit()
    if not n:
        raise Stop('introuvable')
    return {'ok': True, 'message': 'Durée écartée.'}


def section_html(desk, prefix, owner, role):
    """Paramètres › Courriels : réglage personnel du chronomètre, et durées en attente d'un dossier."""
    from html import escape as e
    if role not in ROLES:
        return ''
    r = reglages(desk, owner)
    attente = a_rattacher(desk, (owner, role))
    lignes = ''.join('<li>%s — %d min (%s)</li>' % (e(x['libelle']), max(1, math.ceil(x['secondes'] / 60)), e(x['jour'])) for x in attente[:20])
    return ('<section class="ax-card" id="chrono56127" data-chrono127><h2>Chronomètre des diligences sur les courriels</h2>'
            '<p>Le bouton « ⏱ Chronométrer » mesure le temps passé à lire un courriel et à y répondre. La durée devient une diligence '
            '« mesurée » du dossier, à valider dans la préfacturation (jamais facturée sans validation). Votre réglage ne vaut que pour vous.</p>'
            '<form data-chrono127-regler><p><label><input type="checkbox" name="auto" value="on"%s> Démarrer automatiquement à l’ouverture d’un '
            'courriel rattaché à un dossier</label></p><p><label>Pause après <input type="number" name="inactivite_min" min="1" max="60" value="%d"> '
            'min sans activité (ce temps n’est pas compté)</label></p><p><button type="submit" class="ax-btn ghost">Enregistrer</button> '
            '<span role="status" data-chrono127-statut></span></p></form>%s</section>') % (
        ' checked' if r['auto'] else '', r['inactivite_min'],
        ('<h3>Durées en attente d’un dossier</h3><p>Rattachez le courriel à son dossier depuis le lecteur : la durée suivra.</p><ul>%s</ul>' % lignes)
        if lignes else '')


# ---------------------------------------------------------------------------------------------------------------- API
ROUTES_GET = ('reglages', 'a_rattacher')
ROUTES_POST = ('mesure', 'regler', 'rattacher', 'ecarter')
ROLES = ('administrateur', 'avocat', 'assistant')


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if role not in ROLES:
        return False
    return route in (ROUTES_GET if method in ('GET', 'HEAD') else ROUTES_POST if method == 'POST' else ())


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('introuvable')
        acteur = (owner, role)
        if route == 'reglages':
            return _out(reglages(desk, owner))
        if route == 'a_rattacher':
            return _out({'mesures': a_rattacher(desk, acteur)})
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'mesure':
            return _out(mesurer(desk, acteur, data))
        if route == 'regler':
            return _out(regler(desk, acteur, data))
        if route == 'rattacher':
            return _out(rattacher(desk, acteur, data.get('id'), data.get('matter')))
        return _out(ecarter(desk, acteur, data.get('id')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        detail = getattr(ex, 'detail', None) or {}
        return _out({'error': code, 'message': MESSAGES.get(code) or detail.get('message') or code}, STATUTS.get(code, '400 Bad Request'))

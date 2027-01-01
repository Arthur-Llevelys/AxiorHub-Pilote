"""5.6.116 (C2) : créneaux de rendez-vous proposés dans une réponse préparée par l'IA, lus dans TOUS les agendas reliés.

Règles de l'avocat (cahier 5.6.116, § 5 bis), valeurs par défaut :
- du lundi au vendredi, de 9 h à 12 h et de 14 h à 18 h ; rendez-vous d'une heure, au plus tôt le lendemain ; trois créneaux sur les dix
  jours suivants ; jours fériés français exclus (``deadlines450.holidays``) ; fuseau du cabinet (``calendar.timezone``) ;
- AUCUN chevauchement avec un événement existant, quel que soit l'agenda : agenda en ligne (Nextcloud, CalDAV de ``calendar.urls``), autres
  calendriers CalDAV ou Google autorisés (``calendriers5697.cibles``), Agenda personnel d'AxiorHub (``agenda5634``), audiences
  (``audiences5688``) et échéances confirmées (``deadlines450``, journée entière) ; un événement d'une journée entière bloque la journée ;
- aucun créneau déjà proposé dans un autre brouillon encore en attente (table ``creneaux56116``) : la réservation tombe quand le projet est
  écarté (il quitte ``manual_drafts`` sans dépôt), quand le créneau est passé, ou à l'expiration (7 jours sans envoi) ;
- un agenda relié illisible : aucune date n'est proposée (« Agenda injoignable : créneaux à compléter ») ; aucun agenda relié :
  « Agenda non relié : créneaux à compléter ».

Les créneaux sont revérifiés au moment de l'envoi (``controle_envoi``, appelé par le contrôle commun du module d’envoi : aperçu, confirmation, départ
d'un envoi programmé) : un créneau devenu occupé retient l'envoi (« Créneau devenu indisponible : mettre à jour les dates »).
Aucun rendez-vous n'est inscrit dans un agenda par ce module. Aucun appel au modèle : détection et contrôle déterministes.
Compatibilité : ``calendar.weekdays``, ``calendar.working_hours`` et ``calendar.availability_days`` restent lus comme valeurs de départ ;
``dav.available_slots`` (style « slots » de l'ancienne page, chemin automatique) est inchangé.
"""
from datetime import date, datetime, time as dtime, timedelta, timezone
import json
import re
import sqlite3

from .common import Stop, fold

CLE = 'creneaux56116:regles'
EXPIRATION_JOURS = 7                     # un projet non envoyé libère ses créneaux au bout de 7 jours
PAS_MINUTES = 30
JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
MOIS = ('janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre')
DUREES = (30, 45, 60, 90, 120)
DELAIS = (0, 1, 2, 3)                    # 0 : le jour même (deux heures plus tard au plus tôt) ; 1 : le lendemain…
HORIZONS = (5, 7, 10, 14, 21, 30)
DEFAUT = {'jours': [0, 1, 2, 3, 4], 'plages': [['09:00', '12:00'], ['14:00', '18:00']], 'duree': 60, 'delai_jours': 1, 'nombre': 3, 'horizon': 10}

MESSAGES = {
    'injoignable': 'Agenda injoignable : créneaux à compléter',
    'non_relie': 'Agenda non relié : créneaux à compléter (Paramètres › Agenda)',
    'aucun': 'Aucun créneau libre dans la période choisie : créneaux à compléter',
    'creneau_indisponible': 'Créneau devenu indisponible : mettre à jour les dates.',
    'agenda_injoignable_envoi': 'Agenda injoignable : les créneaux proposés n’ont pas pu être revérifiés. Nouvel essai dans un instant ; rien n’est parti.',
    'regles_invalides': 'Réglage des rendez-vous invalide : vérifiez les jours et les heures.',
    'enregistre': 'Réglage des rendez-vous enregistré.',
    'retabli': 'Valeurs par défaut rétablies.',
}
MARQUEUR = {'injoignable': '[À COMPLÉTER : créneaux — agenda injoignable]', 'non_relie': '[À COMPLÉTER : créneaux — agenda non relié]',
            'aucun': '[À COMPLÉTER : créneaux — aucun créneau libre]'}


# ================================================================================================ réglage
def _heure(texte):
    m = re.fullmatch(r'([01]?\d|2[0-3]):([0-5]\d)', str(texte or '').strip())
    return (int(m.group(1)), int(m.group(2))) if m else None


def _valider(r):
    jours = sorted({int(x) for x in r.get('jours') or [] if str(x).isdigit() and 0 <= int(x) <= 6})
    plages = []
    for p in r.get('plages') or []:
        if not isinstance(p, (list, tuple)) or len(p) != 2:
            raise Stop('regles_invalides')
        a, b = _heure(p[0]), _heure(p[1])
        if a is None or b is None or a >= b:
            raise Stop('regles_invalides')
        plages.append(['%02d:%02d' % a, '%02d:%02d' % b])
    plages.sort()
    if any(plages[i][1] > plages[i + 1][0] for i in range(len(plages) - 1)):
        raise Stop('regles_invalides')
    duree, delai, nombre, horizon = (int(r.get(k)) for k in ('duree', 'delai_jours', 'nombre', 'horizon'))
    if not jours or not plages or duree not in DUREES or delai not in DELAIS or not 1 <= nombre <= 5 or horizon not in HORIZONS:
        raise Stop('regles_invalides')
    return {'jours': jours, 'plages': plages, 'duree': duree, 'delai_jours': delai, 'nombre': nombre, 'horizon': horizon}


def regles(desk):
    """Réglage en vigueur : Paramètres › Agenda, sinon les valeurs de l'avocat (jours, plages et horizon repris de ``calendar`` s'ils y sont)."""
    try:
        enregistre = desk.settings(CLE, None)
    except Exception:   # noqa: BLE001 — base indisponible : valeurs par défaut
        enregistre = None
    if isinstance(enregistre, dict):
        try:
            return {**_valider({**DEFAUT, **enregistre}), 'personnalise': True}
        except (Stop, TypeError, ValueError):
            pass
    cc = (getattr(desk, 'c', {}) or {}).get('calendar') or {}
    base = dict(DEFAUT)
    for cle, nom in (('weekdays', 'jours'), ('working_hours', 'plages'), ('availability_days', 'horizon')):
        if cc.get(cle) is not None:
            try:
                base = _valider({**base, nom: cc[cle]})
            except (Stop, TypeError, ValueError):
                pass
    return {**base, 'personnalise': False}


def enregistrer(desk, data, compte='cabinet'):
    """Paramètres › Agenda : cases des jours (``jour_0`` … ``jour_6``), matin et après-midi (vides : pas de plage), durée, délai, nombre,
    horizon. ``action=retablir`` : valeurs par défaut de l'avocat."""
    if str(data.get('action') or '') == 'retablir':
        desk.db.execute('DELETE FROM settings WHERE key=?', (CLE,))
        desk.db.commit()
        desk.audit('creneaux56116_regles', {'action': 'retablir', 'par': str(compte)[:120]})
        return {'message': MESSAGES['retabli']}
    vrai = lambda v: v is True or str(v).lower() in ('1', 'true', 'on', 'oui')
    jours = [i for i in range(7) if vrai(data.get('jour_%d' % i))]
    plages = []
    for a, b in (('matin_debut', 'matin_fin'), ('apres_debut', 'apres_fin')):
        if str(data.get(a) or '').strip() or str(data.get(b) or '').strip():
            plages.append([str(data.get(a) or '').strip()[:5], str(data.get(b) or '').strip()[:5]])
    try:
        r = _valider({'jours': jours, 'plages': plages, 'duree': data.get('duree'), 'delai_jours': data.get('delai_jours'),
                      'nombre': data.get('nombre'), 'horizon': data.get('horizon')})
    except (TypeError, ValueError):
        raise Stop('regles_invalides') from None
    desk.setting(CLE, r)
    desk.audit('creneaux56116_regles', {'action': 'enregistrer', 'par': str(compte)[:120]})
    return {'message': MESSAGES['enregistre'], 'regles': r}


# ================================================================================================ détection d'une demande de rendez-vous
_NEGATION = re.compile(r"\b(?:sans|pas de|ne pas|ne propose pas|ne proposez pas|aucune?)\b[^.;\n]{0,25}\b(?:rendez|rdv|creneau|date|disponib|horaire)")
_INSTRUCTION = re.compile(
    r"\b(?:propos\w*|donn\w*|indiqu\w*|communiqu\w*|envoy\w*|suggere\w*|offr\w*)\b[^.;\n]{0,40}\b(?:dates?|creneaux?|horaires?|disponibilites?|rendez[- ]vous|rdv)\b"
    r"|\b(?:mes|nos|des|les) disponibilites\b|\bcreneaux?\b|\brendez[- ]vous\b|\brdv\b|\bquand (?:etes|seriez|serez)[- ]vous disponibles?\b"
    r"|\bfixer (?:un|une) (?:date|rendez|reunion|entretien|rencontre)|\bprendre rendez|\b(?:un|une) (?:entretien|reunion|consultation) (?:au cabinet|en visio|par telephone)"
    r"|\b(?:propose|suggest|offer|give)\b[^.;\n]{0,30}\b(?:dates|times|slots|availability)\b|\bmy availability\b|\b(?:appointment|time slots?|meeting slots?)\b"
    r"|\bschedule (?:a|an) (?:call|meeting)\b")
_COURRIEL = re.compile(
    r"\b(?:prendre|fixer|obtenir|solliciter|demander|organiser|convenir d'?un|caler|planifier|avoir)\b[^.;\n?]{0,30}\b(?:rendez[- ]vous|rdv|entretien|reunion|consultation|creneau|rencontre)\b"
    r"|\b(?:vos|tes) disponibilites\b|\bquand (?:etes|seriez|serez)[- ]vous disponibles?\b|\b(?:etes|seriez|serez)[- ]vous disponibles?\b"
    r"|\bpourrions[- ]nous (?:nous )?(?:voir|rencontrer|echanger de vive voix|convenir)\b|\bpourriez[- ]vous me (?:recevoir|proposer (?:un|une|des) (?:date|creneau|rendez))"
    r"|\bme recevoir\b|\bun (?:premier )?rendez[- ]vous\b|\bproposer (?:un|une|des) (?:dates?|creneaux?|rendez[- ]vous)\b"
    r"|\b(?:book|schedule|arrange|set up) (?:an? )?(?:appointment|meeting|call)\b|\bare you available\b|\byour availability\b")
_CITATION = re.compile(r"(?im)^(?:>|le .{3,120} a (?:e|é)crit ?:|on .{3,120} wrote:|-{2,}\s*(?:original|message d'origine|message transf)).*")


def _sans_citation(texte):
    """Dernier message seulement : l'historique cité (« > », « Le … a écrit : ») ne compte pas."""
    m = _CITATION.search(str(texte or ''))
    return str(texte or '')[:m.start()] if m else str(texte or '')


def demande_dans_instruction(instruction):
    t = fold(str(instruction or ''))
    return bool(t.strip()) and not _NEGATION.search(t) and bool(_INSTRUCTION.search(t))


def demande_dans_courriel(sujet, corps):
    t = fold(str(sujet or '') + '\n' + _sans_citation(corps)[:6000])
    return bool(_COURRIEL.search(t))


def detecter(instruction='', sujet='', corps='', choix=''):
    """'choix' (« Proposer des rendez-vous » de la fenêtre guidée), 'instruction', 'courriel' ou '' (aucune demande).
    Un autre choix explicite (accusé de réception, pièces) ou une instruction qui exclut les dates l'emporte sur le courriel."""
    if choix == 'rendez_vous':
        return 'choix'
    if fold(str(instruction or '')) and _NEGATION.search(fold(str(instruction or ''))):
        return ''
    if demande_dans_instruction(instruction):
        return 'instruction'
    if choix in ('accuse_reception', 'pieces'):
        return ''
    return 'courriel' if demande_dans_courriel(sujet, corps) else ''


# ================================================================================================ libellés
def zone(desk):
    from .agenda5634 import _tz
    return _tz(desk)


def heure_libelle(dt):
    return '%d h' % dt.hour if not dt.minute else '%d h %02d' % (dt.hour, dt.minute)


def libelle(dt, tz=None):
    """« mardi 8 décembre à 10 h » (« 1er » pour le premier du mois, minutes si besoin)."""
    d = dt.astimezone(tz) if tz is not None else dt
    return '%s %s %s à %s' % (JOURS[d.weekday()], '1er' if d.day == 1 else str(d.day), MOIS[d.month - 1], heure_libelle(d))


def enumeration(libelles):
    libelles = list(libelles)
    if len(libelles) <= 1:
        return ''.join(libelles)
    return ', '.join(libelles[:-1]) + ' ou ' + libelles[-1]


def bloc_liste(creneaux, fin=False):
    texte = 'Je peux vous proposer les créneaux suivants :\n' + '\n'.join('- ' + c['libelle'] for c in creneaux)
    return texte + ('\n\nMerci de m’indiquer celui qui vous conviendrait.' if fin else '')


def ligne_a_relire(etat, presents=None):
    """« Créneaux proposés : mardi 8 décembre à 10 h, … — vérifiés dans votre agenda à 9 h 12 » (ou le motif s'il n'y en a pas)."""
    if etat.get('statut') != 'ok':
        return MESSAGES.get(etat.get('statut'), MESSAGES['injoignable'])
    noms = [c['libelle'] for c in (presents if presents is not None else etat['creneaux'])]
    return 'Créneaux proposés : %s — vérifiés dans votre agenda à %s' % (', '.join(noms), etat.get('verifie_libelle', ''))


# ================================================================================================ lecture des agendas
def _instant(valeur, tz):
    """Instant aware depuis une chaîne ISO (date seule : minuit dans le fuseau du cabinet)."""
    s = str(valeur or '').strip().replace('Z', '+00:00')
    if len(s) == 10:
        return datetime.combine(date.fromisoformat(s), dtime(0, 0), tz), True
    d = datetime.fromisoformat(s)
    return (d if d.tzinfo else d.replace(tzinfo=tz)), False


def _jours_couverts(a, b, tz):
    """Jours (dans le fuseau du cabinet) touchés par un événement d'une journée entière [a, b)."""
    premier = a.astimezone(tz).date()
    dernier = (b - timedelta(seconds=1)).astimezone(tz).date() if b > a else premier
    out, d = set(), premier
    while d <= dernier and len(out) < 400:
        out.add(d)
        d += timedelta(days=1)
    return out


class Lecture:
    """Occupations lues dans les agendas reliés sur une période : intervalles, jours bloqués, sources lues, sources en panne."""

    def __init__(self):
        self.occupe, self.jours, self.lus, self.pannes, self.relie = [], set(), [], [], False

    def ajouter(self, a, b, journee, tz):
        if b <= a:
            b = a + timedelta(minutes=1)
        if journee:
            self.jours |= _jours_couverts(a, b, tz)
        self.occupe.append((a, b))


def _locaux(desk, lecture, debut, fin, tz):
    """Agenda personnel, audiences et échéances confirmées du cabinet : lus en base, sans filtre de droits (un dossier masqué occupe aussi)."""
    from . import agenda5634
    agenda5634.schema(desk)
    a_utc, b_utc = debut.astimezone(timezone.utc).isoformat(), fin.astimezone(timezone.utc).isoformat()
    if desk.db.execute('SELECT 1 FROM agenda5634 LIMIT 1').fetchone():
        lecture.relie = True
    for r in desk.db.execute("SELECT starts,ends,all_day FROM agenda5634 WHERE status='actif' AND starts<? AND ends>?", (b_utc, a_utc)):
        a, _ = _instant(r['starts'], tz)
        b, _ = _instant(r['ends'], tz)
        lecture.ajouter(a, b, bool(r['all_day']), tz)
    try:
        if desk.db.execute('SELECT 1 FROM audiences5688 LIMIT 1').fetchone():
            lecture.relie = True
        for r in desk.db.execute("SELECT starts,ends,all_day FROM audiences5688 WHERE statut NOT IN ('annulee','ecartee') AND starts<>'' AND starts<?",
                                 (b_utc,)):
            a, j = _instant(r['starts'], tz)
            b = _instant(r['ends'], tz)[0] if str(r['ends'] or '').strip() else a + (timedelta(days=1) if j else timedelta(hours=1))
            if b > debut:
                lecture.ajouter(a, b, bool(r['all_day']) or j, tz)
    except sqlite3.OperationalError:   # table des audiences pas encore créée
        pass
    try:
        rows = desk.db.execute("SELECT due FROM deadlines450 WHERE status IN ('confirmee','manuel') AND due>=? AND due<=?",
                               (debut.astimezone(tz).date().isoformat(), fin.astimezone(tz).date().isoformat())).fetchall()
        if rows:
            lecture.relie = True
        for r in rows:
            jour = date.fromisoformat(str(r['due'])[:10])
            a = datetime.combine(jour, dtime(0, 0), tz)
            lecture.ajouter(a, a + timedelta(days=1), True, tz)
    except (sqlite3.OperationalError, ValueError):
        pass
    lecture.lus.append('Agenda personnel')


def _en_ligne(desk, lecture, debut, fin, tz, dav=None):
    from .workplan import _calendar_urls, _dav
    urls = _calendar_urls(desk)
    if not urls:
        return
    lecture.relie = True
    try:
        client = dav or _dav(desk)
        for ev in client.events(urls, debut, fin, tz.key):
            if str(ev.get('status') or '').upper() == 'CANCELLED' or not ev.get('start'):
                continue
            a, j1 = _instant(ev['start'], tz)
            b, _ = _instant(ev['end'], tz)
            lecture.ajouter(a, b, bool(ev.get('all_day')) or j1, tz)
        lecture.lus.append('Agenda en ligne (Nextcloud)')
    except Exception:   # noqa: BLE001 — toute panne de lecture : aucune date ne sera proposée
        lecture.pannes.append('Agenda en ligne (Nextcloud)')


def _cibles(desk, lecture, debut, fin, tz, owner, cibles=None, clients=None):
    from . import calendriers5697 as c97
    try:
        liste = cibles if cibles is not None else c97.cibles(desk, owner)
    except Exception:   # noqa: BLE001 — réglage illisible : aucune cible supplémentaire
        liste = []
    for c in liste:
        if c.get('fournisseur') == 'nextcloud':   # même collection que « Agenda en ligne »
            continue
        if c.get('fournisseur') == 'google':
            try:
                if not (c97.google_reglage(desk)['actif'] and c97._google_connecte(desk, owner)):
                    continue
            except Exception:   # noqa: BLE001
                continue
        lecture.relie = True
        nom = str(c.get('libelle') or c.get('id') or 'Calendrier')
        try:
            client = (clients or {}).get(c.get('id')) or c97.adaptateur(desk, owner, c)
            for ev in client.lire(debut, fin):
                a, j1 = _instant(ev['debut'], tz)
                b, _ = _instant(ev['fin'], tz)
                lecture.ajouter(a, b, bool(ev.get('journee')) or j1, tz)
            lecture.lus.append(nom)
        except Exception:   # noqa: BLE001
            lecture.pannes.append(nom)


def lire_agendas(desk, debut, fin, owner='cabinet', dav=None, cibles=None, clients=None):
    tz = zone(desk)
    lecture = Lecture()
    _locaux(desk, lecture, debut, fin, tz)
    _en_ligne(desk, lecture, debut, fin, tz, dav)
    _cibles(desk, lecture, debut, fin, tz, owner, cibles, clients)
    return lecture


# ================================================================================================ réservations (brouillons en attente)
# Export du cabinet (5.6.108) : créneaux proposés dans les réponses, rattachés au courriel comme les brouillons conservés.
EXPORT = (('courriels', 'creneaux_proposes_dans_les_reponses', 'creneaux56116', 'desk.sqlite3', 'mail_key'),)


def schema(desk):
    desk.db.executescript('''
    CREATE TABLE IF NOT EXISTS creneaux56116(mail_key TEXT NOT NULL, debut TEXT NOT NULL, fin TEXT NOT NULL, libelle TEXT NOT NULL,
      etat TEXT NOT NULL, draft_key TEXT NOT NULL DEFAULT '', cree TEXT NOT NULL, maj TEXT NOT NULL, verifie TEXT NOT NULL DEFAULT '',
      PRIMARY KEY(mail_key, debut));
    CREATE INDEX IF NOT EXISTS creneaux56116_draft ON creneaux56116(draft_key);''')


def reservations(desk, maintenant=None, exclure_cle=''):
    """Créneaux encore tenus par un autre projet : projet en attente dans À relire (« propose »), déposé non envoyé (« depose », 7 jours),
    envoyé (« envoye », jusqu'au créneau). Un projet écarté a quitté ``manual_drafts`` : ses créneaux ne comptent plus."""
    schema(desk)
    now = (maintenant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    limite = (now - timedelta(days=EXPIRATION_JOURS)).isoformat()
    out = []
    for r in desk.db.execute("SELECT c.*, EXISTS(SELECT 1 FROM manual_drafts m WHERE m.mail_key=c.mail_key) AS en_attente FROM creneaux56116 c "
                             "WHERE c.fin>? AND c.mail_key<>?", (now.isoformat(), str(exclure_cle or ''))):
        if r['etat'] == 'envoye' or (r['etat'] == 'depose' and r['cree'] >= limite) or (r['etat'] == 'propose' and r['en_attente'] and r['cree'] >= limite):
            out.append((datetime.fromisoformat(r['debut']), datetime.fromisoformat(r['fin'])))
    return out


def reserver(desk, mail_key, creneaux, verifie=''):
    """Remplace les créneaux tenus par le projet de ce courriel (nouvelle préparation : les anciens sont libérés)."""
    schema(desk)
    stamp = datetime.now(timezone.utc).isoformat()
    desk.db.execute('DELETE FROM creneaux56116 WHERE mail_key=?', (str(mail_key),))
    for c in creneaux:
        desk.db.execute("INSERT OR REPLACE INTO creneaux56116(mail_key,debut,fin,libelle,etat,draft_key,cree,maj,verifie) VALUES(?,?,?,?,'propose','',?,?,?)",
                        (str(mail_key), datetime.fromisoformat(c['start']).astimezone(timezone.utc).isoformat(),
                         datetime.fromisoformat(c['end']).astimezone(timezone.utc).isoformat(), c['libelle'], stamp, stamp, str(verifie or '')))
    desk.db.commit()


def ligne_brouillon(desk, mail_key='', cle_brouillon=''):
    """À relire, brouillon déposé dans la messagerie (courriel d'origine ou clé ``X-AxiorHub-Draft-Key``) :
    « Créneaux proposés : … — vérifiés dans votre agenda à 9 h 12 » (vide sinon)."""
    if not mail_key and not cle_brouillon:
        return ''
    try:
        rows = desk.db.execute("SELECT libelle,verifie FROM creneaux56116 WHERE (mail_key=? OR draft_key=?) AND etat IN ('depose','envoye') ORDER BY debut",
                               (str(mail_key or '-'), str(cle_brouillon or '-'))).fetchall()
    except sqlite3.OperationalError:
        return ''
    if not rows:
        return ''
    return ligne_a_relire({'statut': 'ok', 'verifie_libelle': rows[0]['verifie']}, [{'libelle': r['libelle']} for r in rows])


def apres_depot(desk, mail_key, cle_brouillon):
    """Projet déposé dans Brouillons : la réservation suit le brouillon (sa clé ``X-AxiorHub-Draft-Key``)."""
    schema(desk)
    desk.db.execute("UPDATE creneaux56116 SET etat='depose', draft_key=?, maj=? WHERE mail_key=? AND etat='propose'",
                    (str(cle_brouillon or ''), datetime.now(timezone.utc).isoformat(), str(mail_key)))
    desk.db.commit()


def _texte_message(msg):
    from .mailbox import body_text
    try:
        texte = body_text(msg)
    except Exception:   # noqa: BLE001
        texte = ''
    parts = [texte]
    for part in msg.walk():
        if part.get_content_type() == 'text/html':
            try:
                html = part.get_content()
            except Exception:   # noqa: BLE001
                continue
            parts.append(re.sub(r'<[^>]+>', ' ', html.replace('&nbsp;', ' ')))
    return re.sub(r'\s+', ' ', ' '.join(parts))


def _du_brouillon(desk, msg):
    from .mailbox import draft_key
    cle = draft_key(msg)
    if not cle:
        return '', []
    try:   # lecture seule, sans création de table (aucun COMMIT implicite au milieu d'un contrôle d'envoi)
        rows = desk.db.execute("SELECT * FROM creneaux56116 WHERE draft_key=? AND etat IN ('depose','envoye')", (cle,)).fetchall()
    except sqlite3.OperationalError:
        return cle, []
    if not rows:
        return cle, []
    texte = _texte_message(msg)
    return cle, [r for r in rows if r['libelle'] in texte]


def controle_envoi(desk, msg, maintenant=None, lecteur=None):
    """Revérification au moment de l'envoi (aperçu, confirmation, départ programmé) des créneaux encore écrits dans le brouillon.
    Créneau passé ou devenu occupé : ``creneau_indisponible`` (envoi retenu) ; agenda illisible : ``agenda_injoignable_envoi`` (nouvel essai)."""
    try:
        _cle, rows = _du_brouillon(desk, msg)
    except sqlite3.Error:
        return
    if not rows:
        return
    now = (maintenant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    tz = zone(desk)
    creneaux = [(datetime.fromisoformat(r['debut']), datetime.fromisoformat(r['fin'])) for r in rows]
    if any(a <= now for a, _b in creneaux):
        desk.audit('creneaux56116_envoi_retenu', {'motif': 'creneau_passe'})
        raise Stop('creneau_indisponible')
    debut, fin = min(a for a, _ in creneaux) - timedelta(days=1), max(b for _, b in creneaux) + timedelta(days=1)
    lecture = (lecteur or lire_agendas)(desk, debut, fin)
    if lecture.pannes:
        raise Stop('agenda_injoignable_envoi')
    for a, b in creneaux:
        if a.astimezone(tz).date() in lecture.jours or any(a < y and b > x for x, y in lecture.occupe):
            desk.audit('creneaux56116_envoi_retenu', {'motif': 'creneau_occupe'})
            raise Stop('creneau_indisponible')


def apres_envoi(desk, msg):
    """Brouillon parti : ses créneaux restent tenus jusqu'à leur date (la réponse du client est attendue)."""
    from .mailbox import draft_key
    cle = draft_key(msg)
    if not cle:
        return
    try:
        n = desk.db.execute("UPDATE creneaux56116 SET etat='envoye', maj=? WHERE draft_key=? AND etat='depose'",
                            (datetime.now(timezone.utc).isoformat(), cle)).rowcount
    except sqlite3.OperationalError:   # aucune réservation n'a jamais été faite
        return
    if n:
        desk.db.commit()


# ================================================================================================ calcul des créneaux libres
def libres(lecture, reserves, maintenant, r, tz, desk=None):
    """Créneaux libres selon les règles : d'abord le premier de chaque jour (variété), puis les suivants s'il en manque."""
    now = maintenant.astimezone(tz)
    if r['delai_jours'] >= 1:
        tot = datetime.combine(now.date() + timedelta(days=r['delai_jours']), dtime(0, 0), tz)
    else:
        tot = now + timedelta(hours=2)
    from .deadlines450 import holidays
    if desk is not None:   # 5.6.120 (lot QB) : jours fériés du droit du cabinet (Québec : art. 82 C.p.c. et Loi d'interprétation)
        from .delais_qc56120 import feries_du_cabinet
        holidays = lambda annee: feries_du_cabinet(desk, annee)   # noqa: E731
    feries = set(holidays(now.year)) | set(holidays(now.year + 1))
    duree, pas = timedelta(minutes=r['duree']), timedelta(minutes=PAS_MINUTES)
    occupe = list(lecture.occupe) + list(reserves)
    par_jour = []
    for offset in range(0, r['horizon'] + 1):
        jour = now.date() + timedelta(days=offset)
        if jour.weekday() not in r['jours'] or jour in feries or jour in lecture.jours:
            continue
        du_jour = []
        for a, b in r['plages']:
            h, m = map(int, a.split(':'))
            curseur = datetime.combine(jour, dtime(h, m), tz)
            h, m = map(int, b.split(':'))
            fin = datetime.combine(jour, dtime(h, m), tz)
            while curseur + duree <= fin:
                if curseur >= tot and not any(curseur < y and curseur + duree > x for x, y in occupe):
                    du_jour.append(curseur)
                curseur += pas
        if du_jour:
            par_jour.append(du_jour)
    choisis = [j[0] for j in par_jour][:r['nombre']]
    if len(choisis) < r['nombre']:
        for c in sorted(x for j in par_jour for x in j[1:]):
            if len(choisis) >= r['nombre']:
                break
            if not any(c < y + duree and c + duree > y for y in choisis):
                choisis.append(c)
    return [{'id': 'slot-' + c.strftime('%Y%m%dT%H%M'), 'start': c.isoformat(), 'end': (c + duree).isoformat(), 'libelle': libelle(c, tz)}
            for c in sorted(choisis)]


def calculer(desk, owner='cabinet', maintenant=None, exclure_cle='', dav=None, cibles=None, clients=None):
    """État des créneaux à proposer : statut ``ok`` (créneaux), ``injoignable``, ``non_relie`` ou ``aucun`` ; heure de la vérification."""
    r = regles(desk)
    tz = zone(desk)
    now = (maintenant or datetime.now(timezone.utc)).astimezone(timezone.utc)
    debut, fin = now - timedelta(days=1), now + timedelta(days=r['horizon'] + 2)
    lecture = lire_agendas(desk, debut, fin, owner, dav, cibles, clients)
    verifie = now.astimezone(tz)
    base = {'verifie_a': verifie.isoformat(), 'verifie_libelle': '%d h %02d' % (verifie.hour, verifie.minute), 'creneaux': [],
            'agendas_lus': lecture.lus, 'agendas_injoignables': lecture.pannes, 'duree': r['duree']}
    if lecture.pannes:
        return {**base, 'statut': 'injoignable'}
    if not lecture.relie:
        return {**base, 'statut': 'non_relie'}
    creneaux = libres(lecture, reservations(desk, now, exclure_cle), now, r, tz, desk)
    return {**base, 'statut': 'ok' if creneaux else 'aucun', 'creneaux': creneaux}


def source(c):
    """Source transmise au modèle : le libellé exact à écrire et les formes d'heure admises par le contrôle des heures."""
    d = datetime.fromisoformat(c['start'])
    return {'id': c['id'], 'kind': 'available_slot', 'start': c['start'], 'end': c['end'], 'libelle': c['libelle'],
            'heures_admises': [heure_libelle(d), '%dh%02d' % (d.hour, d.minute), '%02d:%02d' % (d.hour, d.minute), '%d h %02d' % (d.hour, d.minute)]}


def pour_modele(etat):
    if etat['statut'] == 'ok':
        return {'creneaux_proposes': {
            'creneaux': [c['libelle'] for c in etat['creneaux']], 'duree_minutes': etat['duree'],
            'consigne': ('Créneaux libres vérifiés dans tous les agendas du cabinet. Propose ces créneaux au destinataire en les écrivant '
                         'exactement comme ci-dessus (jour, date et heure), sans en ajouter ni en modifier aucun, et demande-lui lequel lui convient. '
                         'Ne confirme aucun rendez-vous. Ces dates ne sont jamais des « [À COMPLÉTER] ».')}}
    return {'creneaux_indisponibles': {
        'motif': MESSAGES.get(etat['statut'], MESSAGES['injoignable']),
        'consigne': 'Aucune date ni heure de rendez-vous ne doit être proposée : écris « %s » à l’endroit des créneaux.' % MARQUEUR.get(etat['statut'], MARQUEUR['injoignable'])}}


# ================================================================================================ contrôle du texte rédigé
_J = r'(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)'
_M = r'(janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)'
_H = r'(?:\s*,?\s*(?:à|a|de|dès|des|vers)\s+(\d{1,2})\s*(?:h|heures?|:)\s*(\d{2})?)?'
_DATE_MOIS = re.compile(r'(?<![\w/])(?:' + _J + r'\s+)?(1er|\d{1,2})\s+' + _M + r'(?:\s+(\d{4}))?' + _H, re.I)
_DATE_NUM = re.compile(r'(?<![\w/])(?:' + _J + r'\s+)?(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\w/])' + _H, re.I)
_JOUR_HEURE = re.compile(r'(?<![\w/])' + _J + r'(?:\s+prochain)?\s+(?:à|a|dès|des|vers)\s+(\d{1,2})\s*(?:h|heures?)\s*(\d{2})?', re.I)
_PROPOSITION = re.compile(r'disponib|rendez|rdv|cr[ée]neau|propos|recevoir|rencontr|convenir|entretien|r[ée]union|rappeler|visio|t[ée]l[ée]phon|conviendrait|appointment|available', re.I)
_OFFRE = re.compile(r"\b(?:je|nous) (?:vous )?(?:pourr(?:ais|ions|ai|ons)|peux|pouvons|propos(?:e|ons)|suis disponible|sommes disponibles|serai|serons)\b|\bpourr(?:ais|ions)-(?:je|nous)|\b(?:seriez|[êe]tes)-vous (?:libre|disponible)", re.I)
_MARQUEUR = re.compile(r'\[(?:À|A) COMPL[ÉE]TER\s*:\s*([^\]\n]*)\]', re.I)
_MARQUEUR_DATE = re.compile(r'date|heure|horaire|cr[ée]neau|disponib|rendez|rdv|jour', re.I)
_FORMULE = re.compile(r'^(?:bien (?:à vous|cordialement|confraternellement|sincèrement)|cordialement|je vous prie|veuillez agréer|dans l’attente|dans l\'attente|'
                      r'avec mes|recevez|très cordialement|sincères salutations)', re.I)
_MOIS_NUM = {fold(m): i + 1 for i, m in enumerate(MOIS)}
_JOURS_NUM = {fold(j): i for i, j in enumerate(JOURS)}


def _date(jour, mois, annee, today):
    try:
        j = 1 if str(jour).lower() == '1er' else int(jour)
        mois = int(mois)
        if annee:
            a = int(annee)
            a = a + 2000 if a < 100 else a
            return date(a, mois, j)
        d, recent = date(today.year, mois, j), today - timedelta(days=60)
        if d < recent:
            return date(today.year + 1, mois, j)
        # 5.6.135 : en janvier et février, « le 30 décembre » sans année est la date qui vient de passer, pas celle de la fin de l'année
        return date(today.year - 1, mois, j) if recent.year < today.year and (mois, j) >= (recent.month, recent.day) else d
    except (TypeError, ValueError):
        return None


def mentions(texte, today):
    """[(début, fin, date|None, jour de semaine|None, (h, m)|None)] : dates et heures écrites dans le texte."""
    out = []
    for m in _DATE_MOIS.finditer(texte):
        d = _date(m.group(2), _MOIS_NUM.get(fold(m.group(3))), m.group(4), today)
        out.append((m.start(), m.end(), d, _JOURS_NUM.get(fold(m.group(1) or ''), None) if m.group(1) else None,
                    (int(m.group(5)), int(m.group(6) or 0)) if m.group(5) else None))
    for m in _DATE_NUM.finditer(texte):
        if any(a <= m.start() < b for a, b, *_ in out):
            continue
        d = _date(m.group(2), m.group(3), m.group(4), today)
        out.append((m.start(), m.end(), d, _JOURS_NUM.get(fold(m.group(1) or ''), None) if m.group(1) else None,
                    (int(m.group(5)), int(m.group(6) or 0)) if m.group(5) else None))
    for m in _JOUR_HEURE.finditer(texte):
        if any(a <= m.start() < b or a < m.end() <= b for a, b, *_ in out):
            continue
        out.append((m.start(), m.end(), None, _JOURS_NUM[fold(m.group(1))], (int(m.group(2)), int(m.group(3) or 0))))
    return sorted(out, key=lambda x: x[0])


def _correspond(mention, creneaux, tz):
    _a, _b, d, jour, hm = mention
    for c in creneaux:
        s = datetime.fromisoformat(c['start']).astimezone(tz)
        if (d is None or s.date() == d) and (jour is None or s.weekday() == jour) and (hm is None or (s.hour, s.minute) == hm):
            return True
    return False


def _jours_mois(texte, today):
    """(jour, mois) connus par la référence (dates écrites, dates ISO), plus aujourd'hui."""
    out = {(m[2].day, m[2].month) for m in mentions(texte, today) if m[2] is not None}
    out |= {(int(d), int(mo)) for _y, mo, d in re.findall(r'(\d{4})-(\d{2})-(\d{2})', texte)}
    return out | {(today.day, today.month)}


def _fautive(mention, ligne, creneaux, reference_jm, today, horizon, tz):
    _a, _b, d, _jour, _hm = mention
    if d is not None and d < today:                      # date passée (courriel reçu, rappel des faits) : contrôle des faits ordinaire ; offerte avec une heure, elle a été inventée
        return bool(_hm and (_OFFRE.search(ligne[:_a]) or re.match(r'\s*vous convien(?:t|drait)', ligne[_b:], re.I)) and (d.day, d.month) not in reference_jm)
    if creneaux and _correspond(mention, creneaux, tz):
        return False
    connue = d is not None and (d.day, d.month) in reference_jm
    proposition = bool(_PROPOSITION.search(ligne))
    if d is not None and d > today + timedelta(days=horizon + 14):
        return proposition and not connue                # date lointaine (audience, échéance) : seulement si elle est proposée
    return not connue or proposition


def _phrases(ligne):
    return re.split(r'(?<=[.!?])\s+', ligne)


def corriger(body, etat, reference='', maintenant=None, tz=None, horizon=10):
    """Après la rédaction : dates hors liste remplacées par la liste, repères de date remplacés par les créneaux ; sans créneau, aucune date
    proposée (repère « [À COMPLÉTER : créneaux — …] »). Rend (corps, remarques)."""
    tz = tz or timezone.utc
    today = (maintenant or datetime.now(timezone.utc)).astimezone(tz).date()
    creneaux = etat.get('creneaux') or []
    ok = etat.get('statut') == 'ok' and bool(creneaux)
    reference_jm = _jours_mois(str(reference or ''), today)
    remarques = []
    lignes, sortie = str(body or '').replace('\r\n', '\n').split('\n'), []
    present = ok and any(c['libelle'] in body for c in creneaux)
    for ligne in lignes:
        # repères « [À COMPLÉTER : date / créneau / heure] »
        seul = _MARQUEUR.fullmatch(ligne.strip())
        if ok and seul and _MARQUEUR_DATE.search(seul.group(1)):
            if not present:
                sortie.append(bloc_liste(creneaux))
                present = True
            remarques.append('repère de date remplacé par les créneaux')
            continue
        if ok:
            def inline(m):
                nonlocal present
                if not _MARQUEUR_DATE.search(m.group(1)):
                    return m.group(0)
                avant = ligne[max(0, m.start() - 60):m.start()]
                if re.search(r'heure|horaire', m.group(1), re.I) and not re.search(r'date|cr[ée]neau|jour|rendez', m.group(1), re.I):
                    for c in creneaux:
                        s = datetime.fromisoformat(c['start']).astimezone(tz)
                        if re.search(r'\b(?:1er|%d)\s+%s' % (s.day, MOIS[s.month - 1]), avant, re.I):
                            return heure_libelle(s)
                present = True
                return enumeration(c['libelle'] for c in creneaux)
            nouvelle = _MARQUEUR.sub(inline, ligne)
            if nouvelle != ligne:
                remarques.append('repère de date remplacé par les créneaux')
                ligne = nouvelle
        # dates écrites hors de la liste
        fautives = [m for m in mentions(ligne, today) if _fautive(m, ligne, creneaux, reference_jm, today, horizon, tz)]
        if not fautives:
            sortie.append(ligne)
            continue
        remarques.append('date hors agenda retirée : ' + ', '.join(ligne[a:b] for a, b, *_ in fautives)[:200])
        if not ok:
            for a, b, *_ in reversed(fautives):
                ligne = ligne[:a] + '[À COMPLÉTER : créneau]' + ligne[b:]
            sortie.append(ligne)
            continue
        gardees = [p for p in _phrases(ligne) if not any(_fautive(m, p, creneaux, reference_jm, today, horizon, tz) for m in mentions(p, today))]
        reste = ' '.join(gardees).strip()
        if reste:
            sortie.append((ligne[:len(ligne) - len(ligne.lstrip())]) + reste)
        if not present:
            sortie.append(bloc_liste(creneaux))
            present = True
    texte = '\n'.join(sortie)
    texte = re.sub(r'\n{3,}', '\n\n', texte)
    if ok and not any(c['libelle'] in texte for c in creneaux):
        texte = _avant_formule(texte, bloc_liste(creneaux, fin=True))
        remarques.append('créneaux ajoutés au texte')
    if not ok and not any(_MARQUEUR_DATE.search(m.group(1)) for m in _MARQUEUR.finditer(texte)):
        texte = _avant_formule(texte, MARQUEUR.get(etat.get('statut'), MARQUEUR['injoignable']))
    return texte, remarques


def corriger_sur_place(texte, etat, reference='', maintenant=None, tz=None, horizon=10):
    """Texte court (option d'un choix) : date hors liste ou repère de date remplacés à leur place (créneaux énumérés, ou repère)."""
    tz = tz or timezone.utc
    today = (maintenant or datetime.now(timezone.utc)).astimezone(tz).date()
    creneaux = etat.get('creneaux') or []
    ok = etat.get('statut') == 'ok' and bool(creneaux)
    remplacement = enumeration(c['libelle'] for c in creneaux) if ok else '[À COMPLÉTER : créneau]'
    reference_jm = _jours_mois(str(reference or ''), today)
    remarques = []
    texte = str(texte or '')
    fautives = [m for m in mentions(texte, today) if _fautive(m, texte, creneaux, reference_jm, today, horizon, tz)]
    for a, b, *_ in reversed(fautives):
        remarques.append('date hors agenda retirée : ' + texte[a:b])
        texte = texte[:a] + remplacement + texte[b:]
    if ok:
        texte = _MARQUEUR.sub(lambda m: remplacement if _MARQUEUR_DATE.search(m.group(1)) else m.group(0), texte)
    return texte, remarques


def _avant_formule(texte, bloc):
    """Insère un paragraphe avant la formule de politesse finale (ou à la fin)."""
    paragraphes = texte.rstrip().split('\n\n')
    for i in range(len(paragraphes) - 1, 0, -1):
        if _FORMULE.match(paragraphes[i].strip()):
            return '\n\n'.join(paragraphes[:i] + [bloc] + paragraphes[i:])
    return texte.rstrip() + '\n\n' + bloc


def presents(body, etat):
    return [c for c in etat.get('creneaux') or [] if c['libelle'] in str(body or '')]


def apres_redaction(result, etat, reference='', maintenant=None, tz=None, horizon=10):
    """Projet rédigé : corps et variantes corrigés, ligne « Créneaux proposés … » en tête de « À relire », faits à compléter de date retirés."""
    if result.get('body'):
        result['body'], remarques = corriger(result['body'], etat, reference, maintenant, tz, horizon)
    else:
        remarques = []
    for p in result.get('variantes') or []:   # options d'un choix : remplacement sur place, jamais de liste insérée
        for o in p.get('options') or []:
            o['texte'], r2 = corriger_sur_place(o.get('texte') or '', etat, reference, maintenant, tz, horizon)
            remarques += r2
    if etat.get('statut') == 'ok':
        result['a_completer'] = [x for x in (result.get('a_completer') or [])
                                 if not (isinstance(x, dict) and _MARQUEUR_DATE.search(str(x.get('quoi') or '')))]
    gardes = presents(result.get('body'), etat)
    result['limits'] = [ligne_a_relire(etat, gardes)] + [x for x in (result.get('limits') or []) if not str(x).startswith('Créneaux proposés :')]
    if remarques:
        result['limits'].append('Contrôle des dates : ' + ' ; '.join(dict.fromkeys(remarques))[:400])
    if etat.get('statut') != 'ok':
        result['requires_decision'] = True
    result['creneaux56116'] = {'statut': etat['statut'], 'verifie_a': etat.get('verifie_a', ''), 'verifie_libelle': etat.get('verifie_libelle', ''),
                               'creneaux': gardes, 'agendas_lus': etat.get('agendas_lus', []), 'agendas_injoignables': etat.get('agendas_injoignables', [])}
    return result


def preparer(desk, args, instruction, mail, cle):
    """Demande de rendez-vous reconnue (choix de la fenêtre guidée, instruction, courriel reçu) : état des créneaux ; sinon None."""
    choix = str(args.get('intention') or ('rendez_vous' if args.get('rendez_vous') == 'oui' else ''))
    origine = detecter(instruction, getattr(mail, 'subject', ''), getattr(mail, 'text', ''), choix)
    if not origine:
        return None
    owner = str(args.get('owner') or args.get('demande_par') or getattr(desk, 'mission_owner567', '') or 'cabinet')
    etat = calculer(desk, owner, exclure_cle=cle)
    etat['origine'] = origine
    try:
        desk.audit('creneaux56116_calcul', {'statut': etat['statut'], 'nombre': len(etat['creneaux']), 'origine': origine})
    except Exception:   # noqa: BLE001 — le journal ne fait jamais échouer la préparation
        pass
    return etat


# ================================================================================================ Paramètres › Agenda
def section_html(desk, prefix='', role='administrateur'):
    from html import escape as e
    r = regles(desk)
    noms = ('Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche')
    plages = list(r['plages']) + [['', '']] * (2 - len(r['plages']))
    matin, apres = plages[0], plages[1] if len(plages) > 1 else ['', '']
    modifiable = role in ('administrateur', 'avocat')
    off = '' if modifiable else ' disabled'

    def choix(nom, valeurs, courant, libelle_de):
        return '<select name="%s"%s>%s</select>' % (nom, off, ''.join('<option value="%d"%s>%s</option>' % (v, ' selected' if v == courant else '', e(libelle_de(v)))
                                                                     for v in valeurs))
    jours = ''.join('<label class="m5-check"><input type="checkbox" name="jour_%d"%s%s> %s</label>' % (i, ' checked' if i in r['jours'] else '', off, n)
                    for i, n in enumerate(noms))
    duree = choix('duree', DUREES, r['duree'], lambda v: {30: '30 minutes', 45: '45 minutes', 60: '1 heure', 90: '1 heure 30', 120: '2 heures'}[v])
    delai = choix('delai_jours', DELAIS, r['delai_jours'], lambda v: {0: 'le jour même (2 h plus tard)', 1: 'le lendemain', 2: 'dans 2 jours', 3: 'dans 3 jours'}[v])
    nombre = choix('nombre', (1, 2, 3, 4, 5), r['nombre'], lambda v: '1 créneau' if v == 1 else '%d créneaux' % v)
    horizon = choix('horizon', HORIZONS, r['horizon'], lambda v: '%d jours suivants' % v)
    heure = lambda nom, v, titre: '<label>%s<input type="time" name="%s" value="%s" step="900"%s></label>' % (titre, nom, e(v or ''), off)
    sources = ''.join('<li>%s</li>' % e(x) for x in _sources_lisibles(desk))
    corps = ('<p class="ax-muted">Quand une réponse propose des rendez-vous, AxiorHub lit vos agendas et ne propose que des créneaux libres, '
             'sans chevauchement avec un événement existant. Aucun rendez-vous n’est inscrit avant l’accord du client.</p>'
             '<fieldset><legend>Jours de rendez-vous</legend><div class="c116-jours">%s</div></fieldset>'
             '<div class="c116-plages">%s%s%s%s</div>'
             '<div class="c116-choix"><label>Durée d’un rendez-vous%s</label><label>Au plus tôt%s</label>'
             '<label>Nombre de créneaux proposés%s</label><label>Période proposée%s</label></div>'
             '<p class="ax-muted">Agendas consultés :</p><ul class="c116-sources">%s</ul>') % (
        jours, heure('matin_debut', matin[0], 'Début du matin'), heure('matin_fin', matin[1], 'Fin du matin'),
        heure('apres_debut', apres[0], 'Début de l’après-midi'), heure('apres_fin', apres[1], 'Fin de l’après-midi'), duree, delai, nombre, horizon, sources)
    if not modifiable:
        return '<section class="ax-card" id="creneaux56116"><h2>Rendez-vous proposés par l’IA</h2>%s</section>' % corps
    return ('<section class="ax-card" id="creneaux56116"><h2>Rendez-vous proposés par l’IA</h2>'
            '<form class="m5-form c116-form" data-api="m56116/creneaux/regles" data-reload>%s'
            '<div class="ax-actions"><button class="ax-btn" type="submit">Enregistrer</button> '
            '<button class="ax-btn ghost" type="submit" data-extra="action=retablir" data-confirm="Rétablir les horaires par défaut (lundi à vendredi, '
            '9 h–12 h et 14 h–18 h, 1 heure, le lendemain, 3 créneaux sur 10 jours) ?">Rétablir les valeurs par défaut</button></div>'
            '<p role="status" class="m5-status"></p></form></section>') % corps


def _sources_lisibles(desk):
    """Agendas pris en compte (sans appel réseau) : pour l'écran de réglage."""
    noms = ['Agenda personnel d’AxiorHub, audiences et échéances']
    try:
        from .workplan import _calendar_urls
        if _calendar_urls(desk):
            noms.append('Agenda en ligne (Nextcloud)')
    except Exception:   # noqa: BLE001
        pass
    try:
        from .calendriers5697 import cibles
        noms += [str(c['libelle']) for c in cibles(desk, 'cabinet') if c.get('fournisseur') in ('caldav', 'google')]
    except Exception:   # noqa: BLE001
        pass
    return noms


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    return method == 'POST' and reste == 'm56116/creneaux/regles' and role in ('administrateur', 'avocat')


def api(env, desk, auth, prefix, name, args, method):
    from .reunions56113 import _corps
    from .web567 import actor
    qui = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        if not allowed(qui[1], method, name):
            raise Stop('role_insuffisant')
        return out(enregistrer(desk, _corps(env, auth, 20000), qui[0]))
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code in MESSAGES:
            return out({'error': code, 'message': MESSAGES[code]}, '422 Unprocessable Entity')
        from .erreurs5634 import explain
        return out({'error': code, 'message': explain(code)}, '403 Forbidden' if code == 'role_insuffisant' else '422 Unprocessable Entity')

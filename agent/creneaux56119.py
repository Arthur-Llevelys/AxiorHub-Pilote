"""5.6.119 (C8.1) : « Placer mes tâches » — tâches ouvertes placées dans les créneaux libres de l'agenda, sur proposition seulement.

- ``proposer(desk, acteur, debut, fin)`` lit les occupations de la période : Agenda personnel (``agenda5634``, événements de la personne et du
  cabinet), audiences (``audiences5688``) et agenda en ligne Nextcloud (CalDAV de ``calendar.urls``, même lecture que ``creneaux56116``). Des
  événements, seuls le début, la fin et la journée entière sont lus : jamais un titre, un lieu ni une description (un événement privé n'est
  qu'une occupation). Un événement « transparent » (disponible) n'occupe pas.
- Règles : heures et jours de travail des préférences de la personne (``agenda5697.preferences``), marge de 15 minutes avant et après chaque
  rendez-vous et chaque audience, jours fériés (``deadlines450.holidays``), journée entière bloquée par un événement d'une journée.
- Tâches : ``agenda5697.taches_non_programmees`` (ouvertes, sans bloc réservé, droits du dossier appliqués), classées par échéance puis par
  priorité ; durée = estimation de la tâche synchronisée (``work_tasks_v211.duration_minutes``), sinon une heure. Échéance déjà passée ou
  créneau placé après l'échéance : signalés sur la ligne.
- Le résultat est TOUJOURS une proposition « Tâche → créneau ». Rien n'est écrit tant que la personne n'a pas coché ses lignes et cliqué
  « Réserver ces créneaux » : ``reserver`` revérifie alors chaque tâche et chaque créneau (agenda relu), puis appelle ``agenda5697.creer``
  (nature « Autre », lien vers la tâche, clé d'idempotence dérivée de la clé de l'écran : un double clic ne crée rien deux fois).
- Aucun appel au modèle ; aucune nouvelle table ; agenda en ligne injoignable : aucune proposition (jamais un créneau supposé libre).
- 5.6.120 (lot AU, audit 5.6.119, B119-05) : une proposition devenue passée (écran resté ouvert) ne se réserve plus (« creneau_depasse »,
  409 : relancer la proposition) ; le rejeu d'une réservation déjà confirmée reste rendu tel quel, sans doublon, même une fois l'heure passée.
  L'heure courante vient de ``_maintenant()`` (horloge figée par les essais).
"""
from datetime import date, datetime, time as dtime, timedelta, timezone
import hashlib
import json
import re

from .common import Stop

PREFIXE = 'm56119/creneaux/'
ROLES = ('administrateur', 'avocat', 'assistant')
MARGE = timedelta(minutes=15)
PAS = 15                                   # minutes : les créneaux commencent au quart d'heure
DUREE_DEFAUT = 60
DUREE_MIN, DUREE_MAX = 15, 600
LIMITE_TACHES = 50
LIMITE_CHOIX = 30
PERIODES = {'cette_semaine': 'Cette semaine', 'semaine_prochaine': 'La semaine prochaine'}
PRIORITE_RANG = {'haute': 0, 'normale': 1, 'basse': 2}
NATURES_AVEC_MARGE = ('rendez_vous', 'audience', 'repas')

MESSAGES = {
    'proposition': 'Proposition seulement : rien n’est réservé tant que vous n’avez pas coché vos lignes puis cliqué « Réserver ces créneaux ».',
    'aucune_tache': 'Aucune tâche ouverte à placer : toutes vos tâches ont déjà un créneau, ou aucune n’est ouverte.',
    'agenda_injoignable': 'Agenda en ligne injoignable : aucun créneau n’est proposé (un créneau ne peut pas être supposé libre). Réessayez dans un instant.',
    'agenda_non_relie': 'Agenda en ligne non relié : seuls l’Agenda personnel et les audiences ont été lus.',
    'periode_invalide': 'Période invalide : choisissez « Cette semaine » ou « La semaine prochaine ».',
    'aucun_creneau_choisi': 'Cochez au moins une ligne avant de réserver.',
    'trop_de_creneaux': 'Trop de lignes cochées en une fois (30 au plus).',
    'creneau_invalide': 'Créneau invalide : relancez la proposition.',
    'hors_heures_de_travail': 'Un créneau choisi sort de vos heures ou jours de travail : relancez la proposition.',
    'creneaux_se_chevauchent': 'Deux créneaux cochés se chevauchent : relancez la proposition.',
    'creneau_depasse': 'Un créneau choisi est déjà passé : rien n’a été réservé. Relancez la proposition.',
    'creneau_devenu_occupe': 'Un créneau n’est plus libre (agenda modifié entre-temps) : rien n’a été réservé. Relancez la proposition.',
    'tache_deja_programmee': 'Une tâche a déjà un créneau ou n’est plus ouverte : rien n’a été réservé. Relancez la proposition.',
    'cle_requise': 'Rouvrez l’écran : la clé de cette réservation est absente.',
    'droit_agenda_requis': 'Votre compte n’a pas le droit « Gérer l’agenda et les tâches ».',
    'role_insuffisant': 'Action réservée.',
    'introuvable': 'Élément introuvable.',
    'requete_trop_longue': 'Demande trop volumineuse.',
}
ALERTES = {
    'echeance_depassee': 'Échéance dépassée',
    'apres_echeance': 'Créneau placé après l’échéance',
}
MOTIFS_SANS_CRENEAU = {
    'aucun_creneau': 'Aucun créneau libre assez long dans la période.',
    'trop_longue': 'Durée estimée plus longue qu’une journée de travail : à découper.',
}
STATUTS = {'role_insuffisant': '403 Forbidden', 'droit_agenda_requis': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'introuvable': '404 Not Found', 'creneau_devenu_occupe': '409 Conflict', 'creneau_depasse': '409 Conflict', 'tache_deja_programmee': '409 Conflict',
           'cle_idempotence_deja_utilisee': '409 Conflict', 'agenda_injoignable': '503 Service Unavailable'}


class Refus(Stop):
    """Refus avec détail lisible (tâches concernées)."""

    def __init__(self, code, detail=None):
        super().__init__(code)
        self.detail = detail or {}


# ================================================================================================ libellés et heures
def _maintenant():
    """Heure courante (UTC, consciente du fuseau) ; un seul point, figé par les essais."""
    return datetime.now(timezone.utc)


def _zone(desk, compte):
    from . import agenda5697
    return agenda5697.zone_de(desk, agenda5697.preferences(desk, compte)['zone'])


def _heure(dt):
    return '%d h' % dt.hour if not dt.minute else '%d h %02d' % (dt.hour, dt.minute)


def libelle(debut, fin):
    """« lundi 14 décembre, 9 h – 10 h 30 »."""
    from .creneaux56116 import JOURS, MOIS
    return '%s %s %s, %s – %s' % (JOURS[debut.weekday()], '1er' if debut.day == 1 else str(debut.day), MOIS[debut.month - 1], _heure(debut), _heure(fin))


def _date_fr(texte):
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', str(texte or ''))
    return '%s/%s/%s' % (m.group(3), m.group(2), m.group(1)) if m else ''


def _quart_sup(dt):
    reste = (dt.minute % PAS) * 60 + dt.second + dt.microsecond / 1e6
    return dt if not reste else (dt + timedelta(seconds=PAS * 60 - reste)).replace(second=0, microsecond=0)


def _quart_inf(dt):
    return dt.replace(minute=dt.minute - dt.minute % PAS, second=0, microsecond=0)


def periode(choix, maintenant, tz):
    """Début et fin de la période choisie, dans le fuseau de la personne (fin exclusive : lundi suivant à minuit)."""
    if choix not in PERIODES:
        raise Stop('periode_invalide')
    now = maintenant.astimezone(tz)
    lundi = now.date() - timedelta(days=now.weekday())
    if choix == 'semaine_prochaine':
        lundi += timedelta(days=7)
        debut = datetime.combine(lundi, dtime(0, 0), tz)
    else:
        debut = now
    return debut, datetime.combine(lundi + timedelta(days=7), dtime(0, 0), tz)


# ================================================================================================ occupations
class Occupations:
    """Intervalles occupés (avec ou sans marge), jours bloqués, agendas lus et agendas en panne. Aucun titre n'est conservé."""

    def __init__(self):
        self.intervalles, self.jours, self.lus, self.pannes, self.en_ligne = [], set(), [], [], False

    def ajouter(self, a, b, journee, marge, tz):
        if b <= a:
            b = a + timedelta(minutes=1)
        if journee:
            d, dernier = a.astimezone(tz).date(), (b - timedelta(seconds=1)).astimezone(tz).date()
            while d <= dernier and len(self.jours) < 800:
                self.jours.add(d)
                d += timedelta(days=1)
            return
        self.intervalles.append((a - MARGE, b + MARGE) if marge else (a, b))


def _instant(valeur, tz):
    s = str(valeur or '').strip().replace('Z', '+00:00')
    if len(s) == 10:
        return datetime.combine(date.fromisoformat(s), dtime(0, 0), tz), True
    d = datetime.fromisoformat(s)
    return (d if d.tzinfo else d.replace(tzinfo=tz)), False


def lire_occupations(desk, compte, debut, fin, tz, dav=None):
    """Occupations de la période : Agenda personnel (personne et cabinet), audiences, agenda en ligne. Début, fin et journée seulement."""
    import sqlite3
    from . import agenda5697
    agenda5697.schema(desk)
    occ = Occupations()
    a_utc, b_utc = debut.astimezone(timezone.utc).isoformat(), fin.astimezone(timezone.utc).isoformat()
    for r in desk.db.execute("SELECT a.starts, a.ends, a.all_day, a.kind, COALESCE(m.nature,'') AS nature, COALESCE(m.tache_id,'') AS tache "
                             "FROM agenda5634 a LEFT JOIN agenda5697 m ON m.event_id=a.id WHERE a.status='actif' AND a.starts<? AND a.ends>? "
                             "AND a.owner IN (?, 'cabinet', '')", (b_utc, a_utc, str(compte))):
        if r['kind'] == 'echeance' and not r['nature']:      # une échéance est une date limite, pas un temps occupé
            continue
        a, _ = _instant(r['starts'], tz)
        b, _ = _instant(r['ends'], tz)
        nature = r['nature'] or r['kind']
        occ.ajouter(a, b, bool(r['all_day']), nature in NATURES_AVEC_MARGE and not r['tache'], tz)
    occ.lus.append('Agenda personnel')
    try:
        for r in desk.db.execute("SELECT starts, ends, all_day FROM audiences5688 WHERE statut NOT IN ('annulee','ecartee') AND starts<>'' AND starts<?",
                                 (b_utc,)):
            a, j = _instant(r['starts'], tz)
            b = _instant(r['ends'], tz)[0] if str(r['ends'] or '').strip() else a + (timedelta(days=1) if j else timedelta(hours=1))
            if b > debut:
                occ.ajouter(a, b, bool(r['all_day']) or j, True, tz)
        occ.lus.append('Audiences')
    except sqlite3.OperationalError:        # registre des audiences pas encore créé
        pass
    from .workplan import _calendar_urls, _dav
    urls = _calendar_urls(desk)
    if urls:
        occ.en_ligne = True
        try:
            client = dav or _dav(desk)
            for ev in client.events(urls, debut, fin, tz.key):
                if str(ev.get('status') or '').upper() == 'CANCELLED' or not ev.get('start') or ev.get('busy') is False:
                    continue
                a, j1 = _instant(ev['start'], tz)
                b, _ = _instant(ev.get('end') or ev['start'], tz)
                occ.ajouter(a, b, bool(ev.get('all_day')) or j1, True, tz)   # un rendez-vous du calendrier en ligne : marge appliquée
            occ.lus.append('Agenda en ligne (Nextcloud)')
        except Exception:   # noqa: BLE001 — toute panne de lecture : aucune proposition
            occ.pannes.append('Agenda en ligne (Nextcloud)')
    return occ


def _feries(debut, fin, desk=None):
    from .deadlines450 import holidays
    if desk is not None:   # 5.6.120 (lot QB) : jours fériés du droit du cabinet (Québec : art. 82 C.p.c. et Loi d'interprétation)
        from .delais_qc56120 import feries_du_cabinet
        holidays = lambda annee: feries_du_cabinet(desk, annee)   # noqa: E731
    out = set()
    for annee in range(debut.year, fin.year + 1):
        out |= set(holidays(annee))
    return out


def _soustraire(libres, a, b):
    out = []
    for x, y in libres:
        if b <= x or a >= y:
            out.append((x, y))
            continue
        if x < a:
            out.append((x, a))
        if b < y:
            out.append((b, y))
    return out


def creneaux_libres(occ, prefs, tz, debut, fin, au_plus_tot, desk=None):
    """Intervalles libres (alignés au quart d'heure) dans les heures et jours de travail, hors fériés et jours bloqués."""
    feries = _feries(debut.astimezone(tz).date(), fin.astimezone(tz).date(), desk)
    out = []
    jour = debut.astimezone(tz).date()
    dernier = (fin - timedelta(seconds=1)).astimezone(tz).date()
    while jour <= dernier:
        ouvre = prefs['jours'] == 7 or jour.weekday() < 5
        if ouvre and jour not in feries and jour not in occ.jours:
            a = datetime.combine(jour, dtime(prefs['heure_debut'] % 24, 0), tz)
            b = datetime.combine(jour, dtime(0, 0), tz) + timedelta(hours=prefs['heure_fin'])
            a, b = max(a, debut, au_plus_tot), min(b, fin)
            libres = [(a, b)] if a < b else []
            for x, y in occ.intervalles:
                libres = _soustraire(libres, x, y)
            for x, y in libres:
                x, y = _quart_sup(x.astimezone(tz)), _quart_inf(y.astimezone(tz))
                if y - x >= timedelta(minutes=PAS):
                    out.append((x, y))
        jour += timedelta(days=1)
    return sorted(out)


# ================================================================================================ tâches
def _duree(desk, tid):
    try:
        row = desk.db.execute('SELECT duration_minutes FROM work_tasks_v211 WHERE id=?', (tid,)).fetchone()
    except Exception:   # noqa: BLE001 — table des tâches synchronisées absente : durée par défaut
        row = None
    try:
        minutes = int(row[0]) if row else 0
    except (TypeError, ValueError):
        minutes = 0
    return (minutes, True) if DUREE_MIN <= minutes <= DUREE_MAX else (DUREE_DEFAUT, False)


def taches(desk, acteur):
    """Tâches à placer, droits appliqués, classées par échéance (sans échéance en dernier) puis par priorité."""
    from . import agenda5697
    rows = agenda5697.taches_non_programmees(desk, acteur, LIMITE_TACHES)
    out = []
    for r in rows:
        minutes, estimee = _duree(desk, r['id'])
        out.append({'id': r['id'], 'titre': r['title'] or 'Tâche', 'dossier': r['matter'] or '', 'echeance': str(r['due'] or '')[:10],
                    'priorite': r['priorite'] if r['priorite'] in PRIORITE_RANG else 'normale', 'duree_minutes': minutes, 'duree_estimee': estimee})
    out.sort(key=lambda t: (t['echeance'] == '', t['echeance'], PRIORITE_RANG[t['priorite']]))
    return out


def _alertes(tache, aujourd_hui, debut=None):
    out = []
    if tache['echeance']:
        try:
            due = date.fromisoformat(tache['echeance'])
        except ValueError:
            return out
        if due < aujourd_hui:
            out.append({'code': 'echeance_depassee', 'message': '%s (le %s)' % (ALERTES['echeance_depassee'], _date_fr(tache['echeance']))})
        elif debut is not None and debut.date() > due:
            out.append({'code': 'apres_echeance', 'message': '%s (le %s)' % (ALERTES['apres_echeance'], _date_fr(tache['echeance']))})
    return out


# ================================================================================================ proposition
def _acteur(acteur):
    from .acces5697 import acteur_de
    return acteur_de(acteur)


def proposer(desk, acteur, debut, fin, dav=None, maintenant=None):
    """Proposition « Tâche → créneau » sur [debut, fin). Aucune écriture, aucun appel au modèle."""
    from . import agenda5697
    a = _acteur(acteur)
    prefs = agenda5697.preferences(desk, a.compte)
    tz = _zone(desk, a.compte)
    now = (maintenant or _maintenant()).astimezone(tz)
    if not (isinstance(debut, datetime) and isinstance(fin, datetime)) or not debut < fin <= debut + timedelta(days=15):
        raise Stop('periode_invalide')
    debut, fin = debut.astimezone(tz), fin.astimezone(tz)
    base = {'debut': debut.isoformat(), 'fin': fin.isoformat(), 'propositions': [], 'sans_creneau': [], 'agendas_lus': [], 'avertissements': [],
            'heures': {'debut': prefs['heure_debut'], 'fin': prefs['heure_fin'], 'jours': prefs['jours']}, 'marge_minutes': 15,
            'message': MESSAGES['proposition']}
    a_placer = taches(desk, a)
    if not a_placer:
        return dict(base, statut='aucune_tache', message=MESSAGES['aucune_tache'])
    occ = lire_occupations(desk, a.compte, debut, fin, tz, dav)
    base['agendas_lus'] = occ.lus
    if occ.pannes:
        return dict(base, statut='injoignable', message=MESSAGES['agenda_injoignable'], agendas_injoignables=occ.pannes)
    if not occ.en_ligne:
        base['avertissements'].append(MESSAGES['agenda_non_relie'])
    libres = creneaux_libres(occ, prefs, tz, debut, fin, _quart_sup(now), desk)
    journee = timedelta(hours=prefs['heure_fin'] - prefs['heure_debut'])
    aujourd_hui = now.date()
    for t in a_placer:
        duree = timedelta(minutes=t['duree_minutes'])
        if duree > journee:
            base['sans_creneau'].append({'tache': t, 'motif': 'trop_longue', 'message': MOTIFS_SANS_CRENEAU['trop_longue'], 'alertes': _alertes(t, aujourd_hui)})
            continue
        place = next((i for i, (x, y) in enumerate(libres) if y - x >= duree), None)
        if place is None:
            base['sans_creneau'].append({'tache': t, 'motif': 'aucun_creneau', 'message': MOTIFS_SANS_CRENEAU['aucun_creneau'], 'alertes': _alertes(t, aujourd_hui)})
            continue
        x, y = libres[place]
        libres[place:place + 1] = [(x + duree, y)] if x + duree < y else []
        base['propositions'].append({'tache': t, 'debut': x.isoformat(), 'fin': (x + duree).isoformat(), 'libelle': libelle(x, x + duree),
                                     'duree_minutes': t['duree_minutes'], 'alertes': _alertes(t, aujourd_hui, x)})
    return dict(base, statut='ok' if base['propositions'] else 'aucun')


# ================================================================================================ réservation (geste explicite)
def _cle(valeur):
    cle = str(valeur or '').strip()
    if not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', cle):
        raise Stop('cle_requise')
    return cle


def cle_ligne(cle, tache_id):
    """Clé d'idempotence d'une ligne : la même clé d'écran et la même tâche donnent toujours la même clé (double clic sans doublon)."""
    return 'c56119-' + hashlib.sha256(('%s|%s' % (cle, tache_id)).encode()).hexdigest()[:40]


def _deja_faite(desk, compte, calendrier, cle):
    from .agenda5697 import cabinet_id
    return desk.db.execute('SELECT 1 FROM agenda_ops5697 WHERE cabinet=? AND acteur=? AND commande=? AND calendrier=? AND cle=?',
                           (cabinet_id(desk), compte, 'creer', calendrier, cle)).fetchone() is not None


def _choix(desk, choix, tz, prefs):
    if not isinstance(choix, list) or not choix:
        raise Stop('aucun_creneau_choisi')
    if len(choix) > LIMITE_CHOIX:
        raise Stop('trop_de_creneaux')
    feries = None
    out = []
    for c in choix:
        if not isinstance(c, dict):
            raise Stop('creneau_invalide')
        try:
            a, b = datetime.fromisoformat(str(c.get('debut') or '')), datetime.fromisoformat(str(c.get('fin') or ''))
        except ValueError:
            raise Stop('creneau_invalide') from None
        if a.tzinfo is None or b.tzinfo is None:
            raise Stop('creneau_invalide')
        a, b = a.astimezone(tz), b.astimezone(tz)
        if not timedelta(minutes=DUREE_MIN) <= b - a <= timedelta(minutes=DUREE_MAX) or a.date() != (b - timedelta(seconds=1)).date():
            raise Stop('creneau_invalide')
        feries = feries if feries is not None else _feries(a.date() - timedelta(days=400), a.date() + timedelta(days=400), desk)
        ouverture = datetime.combine(a.date(), dtime(prefs['heure_debut'] % 24, 0), tz)
        fermeture = datetime.combine(a.date(), dtime(0, 0), tz) + timedelta(hours=prefs['heure_fin'])
        if (prefs['jours'] != 7 and a.weekday() >= 5) or a.date() in feries or a < ouverture or b > fermeture:
            raise Stop('hors_heures_de_travail')
        tid = str(c.get('tache') or '')[:64]
        if not tid:
            raise Stop('creneau_invalide')
        out.append({'tache': tid, 'debut': a, 'fin': b})
    out.sort(key=lambda x: x['debut'])
    if len({x['tache'] for x in out}) != len(out) or any(out[i]['fin'] > out[i + 1]['debut'] for i in range(len(out) - 1)):
        raise Stop('creneaux_se_chevauchent')
    return out


def reserver(desk, acteur, choix, cle, auth=None, dav=None, maintenant=None, calendrier='local'):
    """Réserve les lignes cochées : chaque tâche et chaque créneau revérifiés (agenda relu), puis ``agenda5697.creer`` pour chacun.
    Tout ou rien à la vérification : un seul créneau devenu occupé et rien n'est réservé."""
    from . import agenda5697
    a = _acteur(acteur)
    cle = _cle(cle)
    prefs = agenda5697.preferences(desk, a.compte)
    tz = _zone(desk, a.compte)
    lignes = _choix(desk, choix, tz, prefs)
    calendrier = str(calendrier or 'local')
    agenda5697.schema(desk)
    for ligne in lignes:
        ligne['cle'] = cle_ligne(cle, ligne['tache'])
        ligne['rejeu'] = _deja_faite(desk, a.compte, calendrier, ligne['cle'])
    nouvelles = [x for x in lignes if not x['rejeu']]
    if nouvelles:
        moment = maintenant or _maintenant()       # B119-05 : après le rejeu (déjà confirmé : rendu tel quel), avant toute lecture ou écriture
        if not isinstance(moment, datetime) or moment.tzinfo is None:
            raise Stop('creneau_invalide')
        depasses = [x for x in nouvelles if x['debut'] < moment]
        if depasses:                                # titres des seules tâches que la personne voit (droits du dossier appliqués)
            visibles = {t['id']: t['titre'] for t in taches(desk, a)}
            raise Refus('creneau_depasse', {'taches': [visibles[x['tache']] for x in depasses if x['tache'] in visibles]})
        ouvertes = {t['id']: t for t in taches(desk, a)}
        absentes = [x['tache'] for x in nouvelles if x['tache'] not in ouvertes]
        if absentes:
            raise Refus('tache_deja_programmee', {'taches': absentes})
        debut, fin = min(x['debut'] for x in nouvelles), max(x['fin'] for x in nouvelles)
        occ = lire_occupations(desk, a.compte, debut - timedelta(hours=1), fin + timedelta(hours=1), tz, dav)
        if occ.pannes:
            raise Stop('agenda_injoignable')
        pris = [x for x in nouvelles if x['debut'].date() in occ.jours or any(x['debut'] < y and x['fin'] > z for z, y in occ.intervalles)]
        if pris:
            raise Refus('creneau_devenu_occupe', {'taches': [ouvertes[x['tache']]['titre'] for x in pris]})
    resultats = []
    for x in lignes:            # titre relu dans le registre : un rejeu envoie exactement le même contenu qu'à la première réservation
        row = desk.db.execute('SELECT title FROM tasks WHERE id=?', (x['tache'],)).fetchone()
        titre = (row['title'] if row else '') or 'Tâche'
        r = agenda5697.creer(desk, a, {'objet': 'evenement', 'nature': 'autre', 'titre': ('Tâche : ' + titre)[:200], 'tache_existante': x['tache'],
                                       'debut': x['debut'].isoformat(), 'fin': x['fin'].isoformat(), 'cle': x['cle'], 'calendrier': calendrier,
                                       'notes': 'Créneau réservé depuis « Placer mes tâches ».'}, auth)
        resultats.append({'tache': x['tache'], 'evenement': r.get('evenement_id', ''), 'libelle': libelle(x['debut'], x['fin']), 'rejeu': bool(r.get('rejeu'))})
    desk.audit('creneaux56119_reserves', {'par': a.compte, 'nombre': len(resultats), 'calendrier': calendrier})
    n = len(resultats)
    return {'reserves': resultats, 'message': '%d créneau%s réservé%s dans l’Agenda personnel, chacun relié à sa tâche.' % (n, 'x' if n > 1 else '', 's' if n > 1 else '')
            if calendrier == 'local' else '%d créneau%s envoyé%s au calendrier choisi.' % (n, 'x' if n > 1 else '', 's' if n > 1 else '')}


# ================================================================================================ écran et routes
def page_html(prefix=''):
    """Agenda › « Placer mes tâches » : choix de la période ; la proposition et la réservation sont rendues par ``v56119-creneaux.js`` (balise
    du script incluse : les pages de ``web.py`` ne chargent que les scripts de leur contenu)."""
    from html import escape as e
    choix = ''.join('<label class="c119-periode"><input type="radio" name="periode" value="%s"%s> %s</label>' % (k, ' checked' if k == 'cette_semaine' else '', e(v))
                    for k, v in PERIODES.items())
    return ('<section class="ax-card c119-section" id="creneaux56119" data-v56119-creneaux>'
            '<h2>Placer mes tâches</h2>'
            '<p class="ax-muted">AxiorHub cherche, dans vos heures de travail, les créneaux libres de votre agenda (Agenda personnel, audiences et agenda en ligne), '
            'avec 15 minutes de marge autour des rendez-vous et des audiences, hors jours fériés. Vos tâches ouvertes y sont placées par échéance puis par priorité. '
            'C’est une proposition : rien n’est réservé sans votre clic sur « Réserver ces créneaux ».</p>'
            '<form class="c119-form" data-c119-form><fieldset class="c119-periodes"><legend>Période</legend>%s</fieldset>'
            '<button type="submit" class="ax-btn">Proposer des créneaux</button></form>'
            '<p class="c119-etat" role="status" aria-live="polite" data-c119-etat></p>'
            '<div class="c119-resultat" data-c119-resultat></div></section>'
            '<script defer src="%s/static/v56119-creneaux.js"></script>') % (choix, e(prefix, quote=True))


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .agenda_web5697 import MESSAGES as M97
    if code in M97:
        return M97[code]
    try:
        from .erreurs5634 import explain
        return explain(code, None)
    except Exception:   # noqa: BLE001
        return 'Demande refusée.'


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    return (method in ('GET', 'HEAD') and action == 'proposer') or (method == 'POST' and action == 'reserver')


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """``GET proposer?periode=…`` (proposition, aucune écriture) ; ``POST reserver`` (CSRF, droit « agenda », lignes cochées, clé)."""
    from .acces5697 import acteur_de
    from .web567 import actor
    owner, role = actor(env)
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in ('proposer', 'reserver'):
            raise Stop('introuvable')
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        acteur = acteur_de((owner, role))
        if method in ('GET', 'HEAD'):
            tz = _zone(desk, acteur.compte)
            debut, fin = periode(str((args or {}).get('periode') or 'cette_semaine'), _maintenant(), tz)
            return _json(proposer(desk, acteur, debut, fin))
        length = int(env.get('CONTENT_LENGTH') or 0) if str(env.get('CONTENT_LENGTH') or '0').isdigit() else 0
        if length > 60000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        from .membres5650 import effective_rights
        if role != 'administrateur' and not effective_rights(desk.c['state_dir'], owner, role).get('agenda'):
            raise Stop('droit_agenda_requis')
        return _json(reserver(desk, acteur, data.get('choix'), data.get('cle'), auth, calendrier=str(data.get('calendrier') or 'local')), '201 Created')
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if getattr(ex, 'detail', None):
            corps['detail'] = ex.detail
        return _json(corps, STATUTS.get(code, '422 Unprocessable Entity'))

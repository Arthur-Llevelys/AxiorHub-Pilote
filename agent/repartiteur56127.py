"""5.6.127 (lot RP) : répartiteur du travail de l'IA — ce que l'avocat demande passe avant tout le reste.

Sur le poste minimum (32 Go, carte de 8 Go), un seul modèle tourne et traite une demande à la fois. Le répartiteur complète ce qui existe
déjà (voie rapide des questions et cession des travaux automatiques, ``rapide5680`` ; pauses et plages programmées, ``horaires_ia5689``) :

- **Demande de l'avocat d'abord.** Un travail de fond ne s'interrompt jamais au milieu d'un appel au modèle (rien n'est perdu) : il cède à la
  fin de l'étape en cours (``rapide5680.yield_to_questions``). Quand une question attend la fin d'une étape de fond, l'attente est dite
  (« l'IA termine une étape d'un travail de fond, environ N s ») d'après la durée des dernières étapes mesurées sur ce poste.
- **Travaux lourds repoussés** (``LOURDS`` : revue nocturne, index complet, mémoire de tous les dossiers, fiches de dossier, résumés en
  lot) : un travail lourd AUTOMATIQUE ne démarre que dans un créneau — la nuit (plage réglable), ou un temps mort (aucune demande de
  l'avocat depuis N minutes) — poste sur secteur, sans mise à jour en cours, dans la limite du plafond du créneau. Hors créneau, il reste
  en file (« repoussé », avec la raison) et repart seul ; un travail lourd demandé par l'avocat part tout de suite.
- **Mise à jour de nuit** (``maj5661``) : jamais en même temps qu'un travail lourd, et aucun travail lourd pendant une mise à jour.
- **Mémoire rendue** quand l'IA est inactive : Ollama garde le modèle N minutes après le dernier appel (``keep_alive``) ; llama-server peut
  être mis en veille après N minutes sans appel (réglage, désactivé par défaut) et redémarre à la demande suivante.
- **Écran « Ce que fait l'IA »** : étape en cours, travaux en attente, travaux repoussés avec la raison, créneau actuel.

Le changement de modèle selon la tâche (lot MT) passera par ce module ; il n'existe pas encore. Aucune donnée d'un dossier n'est écrite dans
les fichiers d'état (types de travaux et durées seulement).
"""
from datetime import datetime, timedelta, timezone
from html import escape as e
import json
import os
from pathlib import Path
import sqlite3
import sys
import time

from .common import Stop

REGLAGES = 'repartiteur56127:reglages'
DEFAUTS = {'actif': True, 'nuit_debut': '20:00', 'nuit_fin': '07:00', 'inactivite_min': 15, 'plafond_nuit_min': 360,
           'plafond_creux_min': 45, 'secteur': True, 'liberer_min': 15, 'veille_moteur': False}
BORNES = {'inactivite_min': (5, 240), 'plafond_nuit_min': (15, 720), 'plafond_creux_min': (5, 240), 'liberer_min': (2, 240)}
LOURDS = frozenset({'revue_nuit56126', 'index_all', 'memory_all', 'precedents56126_index', 'fiche_dossier5627', 'digest_pieces5632', 'sens135_codes'})
REPORT_SECONDES = 600                  # un travail lourd repoussé est réexaminé dix minutes plus tard
DUREES_MAX = 20                        # étapes de fond mesurées pour l'estimation de l'attente
F_DEMANDE = 'rp56127-derniere-demande'
F_APPEL = 'rp56127-dernier-appel'
F_FOND = 'rp56127-fond.json'
F_DUREES = 'rp56127-durees.json'
# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT_EXCLUES = (('repartiteur56127_lourds', 'Durées techniques des travaux lourds par créneau (aucune donnée de dossier ni de client).'),
                  ('repartiteur56127_repousses', 'État technique des travaux repoussés par le répartiteur, recalculé à chaque tour.'))
SCHEMA = '''CREATE TABLE IF NOT EXISTS repartiteur56127_lourds(job_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, debut TEXT NOT NULL, cle TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS repartiteur56127_lourds_cle ON repartiteur56127_lourds(cle);
CREATE TABLE IF NOT EXISTS repartiteur56127_repousses(job_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, raison TEXT NOT NULL, le TEXT NOT NULL);'''
LIBELLES = {'revue_nuit56126': 'Revue nocturne des dossiers', 'index_all': 'Index de recherche de tous les documents',
            'memory_all': 'Mémoire de tous les dossiers', 'precedents56126_index': 'Index des actes du cabinet',
            'sens135_codes': 'Préparation de la recherche dans les codes',
            'fiche_dossier5627': 'Fiche de dossier', 'digest_pieces5632': 'Résumé des pièces'}
RAISONS = {'nuit': 'nuit', 'creux': 'temps mort', 'batterie': 'le poste fonctionne sur batterie', 'maj': 'une mise à jour est en cours',
           'plafond': 'plafond du créneau atteint', 'avocat': 'l’avocat travaille', 'inactif': 'répartiteur désactivé'}
MESSAGES = {'introuvable': 'Page introuvable.', 'reglage_invalide': 'Réglage invalide.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
            'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}
PREFIXE = 'm56127/repartiteur/'
ROUTES_GET = ('etat',)
ROUTES_POST = ('regler',)
ROLES_LECTURE = ('administrateur', 'avocat', 'assistant')
ROLES_REGLAGE = ('administrateur',)


def _utc():
    return datetime.now(timezone.utc)


def schema(desk):
    """Instruction par instruction : appelé sous ``BEGIN IMMEDIATE`` (``executescript`` validerait la transaction en cours)."""
    for instruction in SCHEMA.split(';'):
        if instruction.strip():
            desk.db.execute(instruction)


# ---------------------------------------------------------------------------------------------------------------- réglages
def _heure(texte, defaut):
    try:
        h, m = str(texte).split(':')
        h, m = int(h), int(m)
        if 0 <= h <= 23 and 0 <= m <= 59:
            return '%02d:%02d' % (h, m)
    except (ValueError, TypeError):
        pass
    if defaut is None:
        raise Stop('reglage_invalide')
    return defaut


def _normaliser(brut):
    r = dict(DEFAUTS)
    for k, v in (brut if isinstance(brut, dict) else {}).items():
        if k in ('actif', 'secteur', 'veille_moteur'):
            r[k] = bool(v)
        elif k in ('nuit_debut', 'nuit_fin'):
            r[k] = _heure(v, DEFAUTS[k])
        elif k in BORNES:
            try:
                r[k] = max(BORNES[k][0], min(int(v), BORNES[k][1]))
            except (TypeError, ValueError):
                pass
    return r


def reglages(desk):
    return _normaliser(desk.settings(REGLAGES, {}) or {})


def reglages_sans_bureau(state_dir):
    """Lecture seule, sans cache, depuis le fil d'un appel au modèle (aucun bureau ouvert)."""
    try:
        db = sqlite3.connect((Path(state_dir) / 'desk.sqlite3').resolve().as_uri() + '?mode=ro', uri=True, timeout=1)
        try:
            row = db.execute('SELECT value FROM settings WHERE key=?', (REGLAGES,)).fetchone()
        finally:
            db.close()
        return _normaliser(json.loads(row[0]) if row and row[0] else {})
    except (sqlite3.Error, OSError, ValueError, TypeError):
        return dict(DEFAUTS)


def regler(desk, role, data):
    if role not in ROLES_REGLAGE:
        raise Stop('role_insuffisant')
    r = reglages(desk)
    for k in ('actif', 'secteur', 'veille_moteur'):
        if k in data:
            r[k] = str(data.get(k)).lower() in ('1', 'on', 'true', 'oui')
    for k in ('nuit_debut', 'nuit_fin'):
        if k in data:
            r[k] = _heure(data.get(k), None)
    for k, (bas, haut) in BORNES.items():
        if k in data:
            try:
                v = int(data.get(k))
            except (TypeError, ValueError):
                raise Stop('reglage_invalide') from None
            if not bas <= v <= haut:
                raise Stop('reglage_invalide')
            r[k] = v
    desk.setting(REGLAGES, r)
    return r


# ---------------------------------------------------------------------------------------------------------------- traces d'activité
def _fichier(state_dir, nom):
    return Path(state_dir) / nom


def _toucher(state_dir, nom):
    try:
        p = _fichier(state_dir, nom)
        p.touch()
        os.utime(p, None)
    except OSError:
        pass


def _age(state_dir, nom):
    """Secondes depuis la dernière trace, ou None s'il n'y en a jamais eu."""
    try:
        return max(0.0, time.time() - _fichier(state_dir, nom).stat().st_mtime)
    except OSError:
        return None


def noter_demande(state_dir):
    """Une demande de l'avocat (question, mission lancée par lui, appel interactif) : le temps mort recommence."""
    if state_dir:
        _toucher(state_dir, F_DEMANDE)


def debut_appel(job, cfg=None):
    """Avant l'appel au modèle (``arret5643.interruptible``) : trace de l'étape de fond en cours, ou de la demande de l'avocat."""
    state_dir = (job or {}).get('state_dir') or (cfg or {}).get('state_dir')
    if not state_dir:
        return None
    if job and job.get('automatic'):
        try:
            _fichier(state_dir, F_FOND).write_text(json.dumps({'debut': time.time(), 'job': job.get('job_id')}), encoding='utf-8')
        except OSError:
            pass
        return time.time()
    noter_demande(state_dir)
    return None


def fin_appel(job, cfg=None, debut=None):
    state_dir = (job or {}).get('state_dir') or (cfg or {}).get('state_dir')
    if not state_dir:
        return
    _toucher(state_dir, F_APPEL)
    if debut is None:
        return
    try:
        _fichier(state_dir, F_FOND).unlink()
    except OSError:
        pass
    duree = round(max(0.0, time.time() - debut), 1)
    try:
        p = _fichier(state_dir, F_DUREES)
        anciennes = json.loads(p.read_text(encoding='utf-8')) if p.exists() else []
        anciennes = [float(x) for x in anciennes if isinstance(x, (int, float))][-(DUREES_MAX - 1):]
        p.write_text(json.dumps(anciennes + [duree]), encoding='utf-8')
    except (OSError, ValueError, TypeError):
        pass


def etape_de_fond(state_dir):
    """``{depuis, estimation}`` (secondes) si une étape de fond occupe le modèle, sinon None. Une trace de plus de 30 minutes est ignorée
    (processus arrêté en plein appel)."""
    try:
        fond = json.loads(_fichier(state_dir, F_FOND).read_text(encoding='utf-8'))
        depuis = max(0.0, time.time() - float(fond.get('debut') or 0))
    except (OSError, ValueError, TypeError):
        return None
    if depuis > 1800:
        return None
    try:
        durees = [float(x) for x in json.loads(_fichier(state_dir, F_DUREES).read_text(encoding='utf-8'))]
    except (OSError, ValueError, TypeError):
        durees = []
    moyenne = sorted(durees)[len(durees) // 2] if durees else 30.0
    return {'depuis': int(depuis), 'estimation': int(max(5, moyenne - depuis))}


def annoncer_attente(desk, row):
    """Question de l'avocat prise pendant une étape de fond : l'attente est dite dans la progression du travail."""
    etape = etape_de_fond(desk.c['state_dir'])
    if not etape:
        return ''
    texte = 'L’IA termine une étape d’un travail de fond (environ %d s), puis répond à votre demande.' % etape['estimation']
    try:
        from .live430 import progress
        args = json.loads(row['args'] or '{}') if 'args' in row.keys() else {}
        progress(desk, texte, str((args if isinstance(args, dict) else {}).get('matter') or ''))
    except Exception:   # noqa: BLE001 — l'annonce n'empêche jamais la réponse
        pass
    return texte


# ---------------------------------------------------------------------------------------------------------------- créneaux
def _minutes(hhmm):
    h, m = hhmm.split(':')
    return int(h) * 60 + int(m)


def debut_nuit(r, local):
    """Début de la nuit en cours (datetime local naïf) si ``local`` est dans la plage ``nuit_debut`` → ``nuit_fin``, sinon None."""
    d, f = _minutes(r['nuit_debut']), _minutes(r['nuit_fin'])
    t = local.hour * 60 + local.minute
    jour = local.replace(hour=0, minute=0, second=0, microsecond=0)
    if d == f:
        return None
    if d < f:
        return jour + timedelta(minutes=d) if d <= t < f else None
    if t >= d:
        return jour + timedelta(minutes=d)
    if t < f:
        return jour - timedelta(days=1) + timedelta(minutes=d)
    return None


_SECTEUR = {'le': 0.0, 'valeur': None}


def sur_secteur():
    """True (secteur ou poste fixe), False (sur batterie), None (inconnu, traité comme secteur). Relu au plus une fois par minute."""
    if time.time() - _SECTEUR['le'] < 60:
        return _SECTEUR['valeur']
    valeur = None
    try:
        if sys.platform == 'win32':
            import ctypes

            class _Etat(ctypes.Structure):
                _fields_ = [('ACLineStatus', ctypes.c_byte), ('BatteryFlag', ctypes.c_byte), ('BatteryLifePercent', ctypes.c_byte),
                            ('SystemStatusFlag', ctypes.c_byte), ('BatteryLifeTime', ctypes.c_ulong), ('BatteryFullLifeTime', ctypes.c_ulong)]
            etat = _Etat()
            if ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(etat)):
                valeur = {0: False, 1: True}.get(etat.ACLineStatus & 0xFF)
        elif sys.platform == 'darwin':
            import subprocess
            sortie = subprocess.run(['pmset', '-g', 'batt'], capture_output=True, text=True, timeout=5).stdout
            valeur = True if 'AC Power' in sortie else False if 'Battery Power' in sortie else None
        else:
            racine = Path('/sys/class/power_supply')
            secteurs = [p for p in racine.iterdir() if (p / 'type').exists() and (p / 'type').read_text().strip() == 'Mains'] if racine.exists() else []
            if secteurs:
                valeur = any((p / 'online').exists() and (p / 'online').read_text().strip() == '1' for p in secteurs)
    except Exception:   # noqa: BLE001 — inconnu : traité comme secteur
        valeur = None
    _SECTEUR.update(le=time.time(), valeur=valeur)
    return valeur


def maj_en_cours(desk):
    try:
        return desk.db.execute("SELECT 1 FROM jobs WHERE kind='maj_local5661' AND status IN ('pending','running') LIMIT 1").fetchone() is not None
    except sqlite3.Error:
        return False


def _consomme(desk, cle):
    """Secondes de travail lourd déjà passées dans ce créneau (travaux finis et en cours)."""
    schema(desk)
    total = 0.0
    maintenant = _utc()
    for debut, fin in desk.db.execute('SELECT l.debut, j.finished FROM repartiteur56127_lourds l LEFT JOIN jobs j ON j.id=l.job_id WHERE l.cle=?', (cle,)):
        try:
            a = datetime.fromisoformat(debut)
            b = datetime.fromisoformat(fin) if fin else maintenant
            a = a if a.tzinfo else a.replace(tzinfo=timezone.utc)
            b = b if b.tzinfo else b.replace(tzinfo=timezone.utc)
            total += max(0.0, (b - a).total_seconds())
        except (TypeError, ValueError):
            continue
    return total


def creneau(desk, local=None):
    """``{ok, type, raison, cle, reste_min}`` : un travail lourd automatique peut-il démarrer maintenant ?"""
    r = reglages(desk)
    if not r['actif']:
        return {'ok': True, 'type': '', 'raison': 'inactif', 'cle': '', 'reste_min': None}
    if maj_en_cours(desk):
        return {'ok': False, 'type': '', 'raison': 'maj', 'cle': '', 'reste_min': None}
    if r['secteur'] and sur_secteur() is False:
        return {'ok': False, 'type': '', 'raison': 'batterie', 'cle': '', 'reste_min': None}
    local = local or datetime.now()
    nuit = debut_nuit(r, local)
    if nuit is not None:
        cle, plafond, genre = 'nuit:' + nuit.strftime('%Y-%m-%dT%H:%M'), r['plafond_nuit_min'], 'nuit'
    else:
        age = _age(desk.c['state_dir'], F_DEMANDE)
        if age is not None and age < r['inactivite_min'] * 60:
            return {'ok': False, 'type': '', 'raison': 'avocat', 'cle': '', 'reste_min': int((r['inactivite_min'] * 60 - age) // 60) + 1}
        depuis = time.time() - (age or 0)
        cle, plafond, genre = 'creux:' + datetime.fromtimestamp(depuis).strftime('%Y-%m-%dT%H:%M'), r['plafond_creux_min'], 'creux'
    reste = plafond * 60 - _consomme(desk, cle)
    if reste <= 0:
        return {'ok': False, 'type': genre, 'raison': 'plafond', 'cle': cle, 'reste_min': 0}
    return {'ok': True, 'type': genre, 'raison': genre, 'cle': cle, 'reste_min': int(reste // 60)}


def _automatique(row):
    from .arret5643 import is_automatic_row
    try:
        args = json.loads(row['args'] or '{}')
    except (ValueError, TypeError):
        args = {}
    return is_automatic_row(row, args if isinstance(args, dict) else {})


def examiner(desk, row):
    """Appelé par ``Desk.work_once`` sous ``BEGIN IMMEDIATE``, avant de prendre ``row`` : True si le travail peut démarrer. Un travail lourd
    automatique hors créneau est repoussé (``not_before`` + 10 min, raison notée) ; sinon il est compté dans son créneau."""
    if row['kind'] not in LOURDS or not _automatique(row):
        return True
    schema(desk)
    c = creneau(desk)
    if not c['ok']:
        quand = (_utc() + timedelta(seconds=REPORT_SECONDES)).isoformat()
        desk.db.execute("UPDATE jobs SET not_before=? WHERE id=? AND status='pending'", (quand, row['id']))
        desk.db.execute('INSERT OR REPLACE INTO repartiteur56127_repousses VALUES (?,?,?,?)', (row['id'], row['kind'], c['raison'], _utc().isoformat()))
        return False
    desk.db.execute('DELETE FROM repartiteur56127_repousses WHERE job_id=?', (row['id'],))
    if c['cle']:
        desk.db.execute('INSERT OR REPLACE INTO repartiteur56127_lourds VALUES (?,?,?,?)', (row['id'], row['kind'], _utc().isoformat(), c['cle']))
    return True


def lourd_en_cours(desk):
    try:
        return desk.db.execute("SELECT 1 FROM jobs WHERE status='running' AND kind IN (%s) LIMIT 1" % ','.join('?' * len(LOURDS)),
                               tuple(LOURDS)).fetchone() is not None
    except sqlite3.Error:
        return False


# ---------------------------------------------------------------------------------------------------------------- mémoire
def keep_alive(state_dir):
    """Durée pendant laquelle Ollama garde le modèle après le dernier appel (``keep_alive``)."""
    if not state_dir:
        return '30m'
    return '%dm' % reglages_sans_bureau(state_dir)['liberer_min']


def _marque_veille(state_dir):
    from .pilote_moteur56118 import racine
    return racine(state_dir) / 'veille56127.json'


def en_veille(state_dir):
    try:
        return _marque_veille(state_dir).exists()
    except Exception:   # noqa: BLE001
        return False


def surveiller(desk):
    """Boucle des automatismes : llama-server sans appel depuis N minutes, aucun travail en cours → mis en veille (mémoire rendue).
    Seulement si l'administrateur l'a coché, et seulement pour le moteur qu'AxiorHub pilote lui-même. Ne lève jamais d'exception."""
    try:
        r = reglages(desk)
        state_dir = desk.c['state_dir']
        if not r['veille_moteur'] or en_veille(state_dir):
            return False
        from . import pilote_moteur56118 as pilote
        if not pilote.installation(state_dir) or pilote.pilotage(state_dir)['voulu'] != 'marche' or not pilote.processus(state_dir)[0]:
            return False
        age = _age(state_dir, F_APPEL)
        if age is None or age < r['liberer_min'] * 60:
            return False
        if desk.db.execute("SELECT 1 FROM jobs WHERE status='running' LIMIT 1").fetchone():
            return False
        _marque_veille(state_dir).write_text(json.dumps({'le': _utc().isoformat()}), encoding='utf-8')
        pilote.arreter(state_dir, voulu='veille')
        desk.audit('repartiteur56127_veille', {'apres_minutes': r['liberer_min']})
        return True
    except Exception:   # noqa: BLE001 — la boucle des automatismes continue
        return False


def reveiller(state_dir, delai=180):
    """Avant un appel au moteur local : moteur mis en veille par le répartiteur → relancé, prêt, puis l'appel part."""
    if not state_dir or not en_veille(state_dir):
        return False
    from . import pilote_moteur56118 as pilote
    try:
        _marque_veille(state_dir).unlink()
    except OSError:
        pass
    pilote.demarrer(state_dir, 'repartiteur')
    pilote.attendre_pret(state_dir, delai)
    return True


# ---------------------------------------------------------------------------------------------------------------- écran
def etat(desk):
    """Ce que fait l'IA : étape de fond en cours, travaux en cours et en attente, travaux repoussés (raison), créneau actuel."""
    schema(desk)
    from .rapide5680 import busy
    state_dir = desk.c['state_dir']
    c = creneau(desk)
    en_cours = [dict(id=r['id'], kind=r['kind'], libelle=libelle(r['kind']), progression=r['progress'] or '', depuis=r['started'] or '')
                for r in desk.db.execute("SELECT id, kind, progress, started FROM jobs WHERE status='running' ORDER BY started")]
    attente = [dict(id=r['id'], kind=r['kind'], libelle=libelle(r['kind'])) for r in desk.db.execute(
        "SELECT j.id, j.kind FROM jobs j LEFT JOIN repartiteur56127_repousses p ON p.job_id=j.id WHERE j.status='pending' AND p.job_id IS NULL "
        "ORDER BY j.priority, j.id LIMIT 30")]
    repousses = [dict(id=r['job_id'], kind=r['kind'], libelle=libelle(r['kind']), raison=RAISONS.get(r['raison'], r['raison']), le=r['le'])
                 for r in desk.db.execute("SELECT p.* FROM repartiteur56127_repousses p JOIN jobs j ON j.id=p.job_id WHERE j.status='pending' ORDER BY p.le")]
    return {'creneau': {**c, 'libelle': RAISONS.get(c['raison'], c['raison'])}, 'question_en_cours': busy(state_dir),
            'etape_de_fond': etape_de_fond(state_dir), 'en_cours': en_cours, 'attente': attente, 'repousses': repousses,
            'veille': en_veille(state_dir), 'reglages': reglages(desk)}


def libelle(kind):
    if kind in LIBELLES:
        return LIBELLES[kind]
    try:
        from .web import JOB_LABELS
        return JOB_LABELS.get(kind) or kind
    except Exception:   # noqa: BLE001
        return kind


def _phrase_creneau(c):
    if c['raison'] == 'inactif':
        return 'Répartiteur désactivé : les travaux lourds démarrent dès qu’ils sont en file.'
    if c['ok']:
        return 'Créneau ouvert (%s) : les travaux lourds peuvent avancer, encore %s min au plus.' % (RAISONS[c['type']], c['reste_min'])
    if c['raison'] == 'avocat':
        return 'Vous travaillez : les travaux lourds attendent un temps mort (dans %s min sans demande) ou la nuit.' % c['reste_min']
    return 'Travaux lourds en attente : %s.' % RAISONS.get(c['raison'], c['raison'])


def _liste(items, vide, fmt):
    if not items:
        return '<p class="ax-muted">%s</p>' % e(vide)
    return '<ul>%s</ul>' % ''.join('<li>%s</li>' % fmt(i) for i in items)


def etat_html(desk):
    s = etat(desk)
    etape = s['etape_de_fond']
    lignes = ['<p data-rp127-creneau>%s</p>' % e(_phrase_creneau(s['creneau']))]
    if s['question_en_cours']:
        lignes.append('<p><strong>Une question de l’avocat est en cours de réponse</strong> : elle passe avant le travail de fond.</p>')
    if etape:
        lignes.append('<p>Étape de fond en cours depuis %d s (fin estimée dans environ %d s).</p>' % (etape['depuis'], etape['estimation']))
    if s['veille']:
        lignes.append('<p>Moteur local en veille : mémoire rendue ; il redémarre à la prochaine demande.</p>')
    lignes.append('<h3>En cours</h3>' + _liste(s['en_cours'], 'Rien en cours.', lambda i: '%s%s' % (
        e(i['libelle']), (' — ' + e(i['progression'])) if i['progression'] else '')))
    lignes.append('<h3>En attente</h3>' + _liste(s['attente'], 'Aucun travail en attente.', lambda i: e(i['libelle'])))
    lignes.append('<h3>Repoussés</h3>' + _liste(s['repousses'], 'Aucun travail repoussé.', lambda i: '%s — <small>%s</small>' % (
        e(i['libelle']), e(i['raison']))))
    return '<div data-rp127-etat>%s</div>' % ''.join(lignes)


def section_html(desk, prefix, role):
    if role not in ROLES_LECTURE:
        return ''
    r = reglages(desk)
    corps = etat_html(desk)
    if role in ROLES_REGLAGE:
        coche = lambda k: ' checked' if r[k] else ''
        corps += ('<details class="rp127-reglages"><summary>Régler le répartiteur</summary>'
                  '<form data-rp127-regler>'
                  '<p><label><input type="checkbox" name="actif" value="on"%s> Repousser les travaux lourds automatiques à la nuit ou aux temps morts</label></p>'
                  '<p><label>Nuit de <input type="time" name="nuit_debut" value="%s" required></label> '
                  '<label>à <input type="time" name="nuit_fin" value="%s" required></label></p>'
                  '<p><label>Temps mort : aucune demande depuis <input type="number" name="inactivite_min" min="5" max="240" value="%d"> min</label></p>'
                  '<p><label>Plafond par nuit <input type="number" name="plafond_nuit_min" min="15" max="720" value="%d"> min</label> '
                  '<label>par temps mort <input type="number" name="plafond_creux_min" min="5" max="240" value="%d"> min</label></p>'
                  '<p><label><input type="checkbox" name="secteur" value="on"%s> Seulement quand le poste est sur secteur</label></p>'
                  '<p><label>Rendre la mémoire de l’IA après <input type="number" name="liberer_min" min="2" max="240" value="%d"> min sans demande</label></p>'
                  '<p><label><input type="checkbox" name="veille_moteur" value="on"%s> Mettre aussi en veille le moteur local (llama-server) '
                  'piloté par AxiorHub ; il redémarre à la demande suivante (quelques secondes d’attente)</label></p>'
                  '<p><button type="submit" class="ax-btn">Enregistrer</button> <span role="status" data-rp127-statut></span></p>'
                  '</form></details>') % (coche('actif'), e(r['nuit_debut'], quote=True), e(r['nuit_fin'], quote=True), r['inactivite_min'],
                                          r['plafond_nuit_min'], r['plafond_creux_min'], coche('secteur'), r['liberer_min'], coche('veille_moteur'))
    return ('<section class="ax-card" id="repartiteur56127" data-rp127 data-prefix="%s"><h2>Ce que fait l’IA</h2>'
            '<p>Vos demandes passent avant le travail de fond. Les travaux lourds automatiques (revue de nuit, index complet, fiches '
            'de dossier) attendent la nuit ou un temps mort, et jamais pendant une mise à jour.</p>%s</section>'
            '<script defer src="%s/static/v56127-repartiteur.js"></script>') % (e(prefix, quote=True), corps, e(prefix, quote=True))


# ---------------------------------------------------------------------------------------------------------------- API
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return route in ROUTES_GET and role in ROLES_LECTURE
    return method == 'POST' and route in ROUTES_POST and role in ROLES_REGLAGE


def message(code):
    return MESSAGES.get(code) or code


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        _owner, role = actor(env)
        route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('introuvable')
        if route == 'etat':
            return _out({'html': etat_html(desk)})
        from .web440 import check_post
        data = check_post(env, auth)
        r = regler(desk, role, {**{k: '' for k in ('actif', 'secteur', 'veille_moteur')}, **data})
        desk.audit('repartiteur56127_reglages', {k: r[k] for k in DEFAUTS})
        return _out({'ok': True, 'reglages': r, 'message': 'Réglages enregistrés.'})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
                                                                 'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '400 Bad Request'))

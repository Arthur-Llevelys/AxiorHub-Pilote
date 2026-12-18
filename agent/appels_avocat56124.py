"""5.6.124 (lot 1) : l'assistant appelle l'avocat — mission bloquée par une décision, briefing du matin.

Deux réglages indépendants par personne (Paramètres › Assistant › « M'appeler ») : « m'appeler si une mission attend ma décision » et
« briefing du matin » (heure, jours). Le numéro (ou l'adresse SIP) est rangé au coffre, jamais affiché ni journalisé (seulement masqué).

Canal : Fonoster du serveur du cabinet (ligne SIP existante), par le contrat d'événements signé de ``fonoster56119`` :
- le pont demande les appels à passer (événement ``sortants``) : AxiorHub rend les ordres prêts (numéro compris, réponse signée, réseau
  local seulement) et les marque « en cours » ;
- l'appel se déroule par consignes (``dire``, ``ecouter``, ``raccrocher``), événements ``appel`` / ``saisie`` avec ``sens: sortant``.

**Mode discret, toujours** : rien du dossier n'est dit avant le code de la personne tapé au clavier ; une messagerie vocale n'entend qu'une
phrase neutre (« l'assistant du cabinet a essayé de vous joindre ») ; aucun nom de client n'est jamais prononcé (titres et dossiers dits par
leur nombre, jamais par leur nom). La ligne SIP n'est pas chiffrée de bout en bout : c'est la raison de ce mode.

**Au téléphone, seulement** : écouter, « rappeler dans une heure », « je m'en occupe dans l'application », « plus d'appel aujourd'hui ».
Jamais d'envoi, de dépôt, de paiement ni de signature : ces gestes restent dans l'application, après relecture.

**Anti-doublon** : un appel par décision (clé unique), plafond par jour, heures de silence, délai minimal entre deux appels, aucun appel si
la personne est active dans AxiorHub (dernière activité récente). Transcription gardée (ce qui a été dit et les touches), jamais l'audio.
"""
from datetime import datetime, time as dtime, timedelta, timezone
import hashlib
import hmac
import json
import re
import secrets
from pathlib import Path

from .common import Stop

# Export du cabinet : journal des appels (nature, état, issue, transcription sans audio ni chiffres du code) ; jamais le numéro (au coffre)
EXPORT = (('routines', 'appels_de_l_assistant_a_l_avocat', 'appels124', 'desk.sqlite3', None),)
EXPORT_EXCLUES = ()
CLE = 'appels124:'
PRESENCE = 'appels124_presence:'
SCHEMA = ('CREATE TABLE IF NOT EXISTS appels124(id TEXT PRIMARY KEY, owner TEXT NOT NULL, nature TEXT NOT NULL, cle TEXT NOT NULL UNIQUE, '
          'etat TEXT NOT NULL, cree TEXT NOT NULL, prevu TEXT NOT NULL, passe TEXT NOT NULL DEFAULT \'\', essais INTEGER NOT NULL DEFAULT 0, '
          'transcription TEXT NOT NULL DEFAULT \'[]\', issue TEXT NOT NULL DEFAULT \'\')')
NATURES = {'decision': 'Mission en attente de votre décision', 'briefing': 'Briefing du matin'}
ETATS = ('a_passer', 'en_cours', 'passe', 'sans_reponse', 'annule')
JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')
DEFAUTS = {'decision': False, 'briefing': False, 'heure': '08:30', 'jours': [0, 1, 2, 3, 4], 'silence_debut': '20:00', 'silence_fin': '08:00',
           'plafond_jour': 3, 'delai_min': 60, 'attente_decision_min': 30, 'code_h': '', 'code_sel': ''}
PLAFOND_MAX = 10
PRESENCE_MIN = 10                     # minutes : personne active dans AxiorHub, pas d'appel
ESSAIS_CODE = 2
NUMERO = re.compile(r'^(?:\+[1-9][0-9]{6,14}|sips?:[A-Za-z0-9._%+-]{1,64}@[A-Za-z0-9.-]{1,200})$')
CODE = re.compile(r'^[0-9]{4,8}$')
HEURE = re.compile(r'^([01][0-9]|2[0-3]):[0-5][0-9]$')

ACCUEIL = ('Bonjour, ici l’assistant du cabinet. Pour continuer, tapez votre code personnel suivi de la touche dièse.')
NEUTRE = 'L’assistant du cabinet a essayé de vous joindre. Consultez l’application. Au revoir.'
CODE_FAUX = 'Code incorrect.'
MENU_DECISION = ('Tapez 1 pour être rappelé dans une heure, 2 si vous vous en occupez dans l’application, 9 pour ne plus être appelé '
                 'aujourd’hui.')
MENU_BRIEFING = 'Tapez 1 pour réécouter, 9 pour ne plus être appelé aujourd’hui, ou raccrochez.'
FIN = 'C’est noté. Aucun envoi, dépôt, paiement ni signature ne se fait par téléphone. Au revoir.'

MESSAGES = {
    'appels124_numero_invalide': 'Numéro invalide : format international (+33…) ou adresse SIP (sip:…).',
    'appels124_code_invalide': 'Le code doit compter 4 à 8 chiffres.',
    'appels124_code_requis': 'Choisissez d’abord votre code personnel : rien n’est dit au téléphone avant ce code.',
    'appels124_numero_requis': 'Indiquez d’abord le numéro où vous joindre.',
    'appels124_heure_invalide': 'Heure invalide (format 08:30).',
    'appels124_reglage_invalide': 'Réglage invalide.',
    'appels124_canal_absent': 'Les appels passent par Fonoster sur le serveur du cabinet : choisissez Fonoster dans « Accueil téléphonique » et générez le jeton de liaison.',
    'appels124_ordre_inconnu': 'Appel inconnu ou déjà terminé.',
}


def message(code):
    return MESSAGES.get(code, code)


def _maintenant():
    return datetime.now(timezone.utc)


def _iso(d):
    return d.astimezone(timezone.utc).replace(microsecond=0).isoformat()


def ensure_schema(desk):
    desk.db.execute(SCHEMA)


def _fuseau(desk):
    from .aujourdhui56121 import _fuseau
    return _fuseau(desk)


# ================================================================================================ réglages par personne
def _cle_personne(owner):
    return hashlib.sha256(str(owner).encode('utf-8')).hexdigest()[:32]


def _chemin_numero(desk, owner):
    d = Path(desk.c['state_dir']) / 'vault' / 'appels124'
    d.mkdir(parents=True, exist_ok=True)
    return d / (_cle_personne(owner) + '.secret')


def reglages(desk, owner):
    brut = desk.settings(CLE + str(owner), None) or {}
    out = dict(DEFAUTS)
    if isinstance(brut, dict):
        out.update({k: brut[k] for k in DEFAUTS if k in brut})
    return out


def numero(desk, owner):
    from .common import read_secret
    p = _chemin_numero(desk, owner)
    try:
        return read_secret(p) if p.is_file() else ''
    except Exception:   # noqa: BLE001 — coffre illisible : pas d'appel
        return ''


def masquer(valeur):
    v = str(valeur or '')
    if v.startswith('sip'):
        return 'sip:…@' + v.rpartition('@')[2]
    return (v[:3] + '…' + v[-2:]) if len(v) > 6 else '…'


def _hacher(code, sel):
    return hashlib.pbkdf2_hmac('sha256', code.encode('utf-8'), bytes.fromhex(sel), 200_000).hex()


def enregistrer(desk, owner, data):
    """Réglages de la personne ; numéro et code seulement s'ils sont saisis (jamais renvoyés)."""
    r = reglages(desk, owner)
    for k in ('decision', 'briefing'):
        if k in data:
            r[k] = data[k] in (True, 'on', '1', 'oui', 'true')
    for k in ('heure', 'silence_debut', 'silence_fin'):
        if k in data:
            v = str(data[k] or '').strip()
            if not HEURE.match(v):
                raise Stop('appels124_heure_invalide')
            r[k] = v
    if 'jours' in data:
        brut = data['jours'] if isinstance(data['jours'], list) else str(data['jours'] or '').split(',')
        try:
            jours = sorted({int(x) for x in brut if str(x).strip() != ''})
        except ValueError:
            raise Stop('appels124_reglage_invalide') from None
        if any(j not in range(7) for j in jours):
            raise Stop('appels124_reglage_invalide')
        r['jours'] = jours
    for k, borne in (('plafond_jour', PLAFOND_MAX), ('delai_min', 24 * 60), ('attente_decision_min', 24 * 60)):
        if k in data:
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                raise Stop('appels124_reglage_invalide') from None
            if not 0 < v <= borne:
                raise Stop('appels124_reglage_invalide')
            r[k] = v
    nouveau = str(data.get('numero') or '').strip().replace(' ', '')
    if nouveau:
        if not NUMERO.match(nouveau):
            raise Stop('appels124_numero_invalide')
        from .vault567 import write
        write(_chemin_numero(desk, owner), nouveau)
    code = str(data.get('code') or '').strip()
    if code:
        if not CODE.match(code):
            raise Stop('appels124_code_invalide')
        r['code_sel'] = secrets.token_hex(16)
        r['code_h'] = _hacher(code, r['code_sel'])
    if (r['decision'] or r['briefing']):
        if not r['code_h']:
            raise Stop('appels124_code_requis')
        if not numero(desk, owner):
            raise Stop('appels124_numero_requis')
    desk.setting(CLE + str(owner), r)
    desk.audit('appels124_reglages', {'par': str(owner)[:80], 'decision': r['decision'], 'briefing': r['briefing'],
                                      'numero': masquer(numero(desk, owner)) if nouveau else 'inchangé'})
    return vue(desk, owner)


def vue(desk, owner):
    r = reglages(desk, owner)
    n = numero(desk, owner)
    return {'decision': r['decision'], 'briefing': r['briefing'], 'heure': r['heure'], 'jours': r['jours'], 'silence_debut': r['silence_debut'],
            'silence_fin': r['silence_fin'], 'plafond_jour': r['plafond_jour'], 'delai_min': r['delai_min'],
            'attente_decision_min': r['attente_decision_min'], 'numero': masquer(n) if n else '', 'code': bool(r['code_h']),
            'canal': canal_pret(desk)}


def canal_pret(desk):
    try:
        from .fonoster56119 import _cfg, _secret, moteur
        cfg = _cfg(desk)
        return moteur(cfg) == 'fonoster' and bool(_secret(cfg, 'fonoster_jeton_file'))
    except Exception:   # noqa: BLE001
        return False


# ================================================================================================ présence et contraintes
def noter_presence(desk, owner):
    """Appelée par l'actualisation des pages ouvertes (``/live/snapshot``) : la personne est là, on ne l'appelle pas. Une écriture
    toutes les deux minutes au plus, facultative (jamais bloquante)."""
    try:
        now = _maintenant()
        avant = desk.settings(PRESENCE + str(owner), '') or ''
        try:
            if avant and now - datetime.fromisoformat(avant) < timedelta(minutes=2):
                return
        except ValueError:
            pass
        desk.soft_write('INSERT OR REPLACE INTO settings VALUES (?,?)', (PRESENCE + str(owner), json.dumps(_iso(now))))
    except Exception:   # noqa: BLE001
        pass


def _present(desk, owner, now):
    v = desk.settings(PRESENCE + str(owner), '') or ''
    try:
        return now - datetime.fromisoformat(v) < timedelta(minutes=PRESENCE_MIN)
    except ValueError:
        return False


def _dans_silence(r, locale):
    debut, fin = dtime.fromisoformat(r['silence_debut']), dtime.fromisoformat(r['silence_fin'])
    t = locale.time()
    return (debut <= t or t < fin) if debut > fin else (debut <= t < fin)


def _appels_du_jour(desk, owner, locale):
    debut = datetime.combine(locale.date(), dtime.min, locale.tzinfo)
    return desk.db.execute("SELECT COUNT(*) FROM appels124 WHERE owner=? AND etat IN ('en_cours','passe','sans_reponse') AND passe>=?",
                           (str(owner), _iso(debut))).fetchone()[0]


def _dernier(desk, owner):
    row = desk.db.execute("SELECT MAX(passe) FROM appels124 WHERE owner=? AND passe<>''", (str(owner),)).fetchone()
    try:
        return datetime.fromisoformat(row[0]) if row and row[0] else None
    except ValueError:
        return None


def _bloque_aujourdhui(desk, owner, locale):
    return desk.settings(CLE + 'pause:' + str(owner), '') == locale.date().isoformat()


def contraintes(desk, owner, now=None):
    """Raison de ne pas appeler maintenant (texte), ou ``''``."""
    now = now or _maintenant()
    r = reglages(desk, owner)
    locale = now.astimezone(_fuseau(desk))
    if _bloque_aujourdhui(desk, owner, locale):
        return 'appels suspendus pour aujourd’hui'
    if _dans_silence(r, locale):
        return 'heures de silence'
    if _present(desk, owner, now):
        return 'personne active dans AxiorHub'
    if _appels_du_jour(desk, owner, locale) >= int(r['plafond_jour']):
        return 'plafond du jour atteint'
    d = _dernier(desk, owner)
    if d and now - d < timedelta(minutes=int(r['delai_min'])):
        return 'délai depuis le dernier appel'
    return ''


# ================================================================================================ ordres d'appel
def _personnes(desk):
    rows = desk.db.execute("SELECT key FROM settings WHERE key LIKE 'appels124:%' AND key NOT LIKE 'appels124:pause:%'").fetchall()
    return [row[0][len(CLE):] for row in rows]


def _creer(desk, owner, nature, cle, prevu):
    try:
        desk.db.execute('INSERT INTO appels124(id,owner,nature,cle,etat,cree,prevu) VALUES (?,?,?,?,?,?,?)',
                        (secrets.token_hex(12), str(owner), nature, cle, 'a_passer', _iso(_maintenant()), _iso(prevu)))
        return True
    except Exception:   # noqa: BLE001 — clé déjà présente : un appel par décision, un briefing par jour
        return False


def planifier(desk, now=None):
    """Prépare les ordres (sans appeler) : décisions en attente depuis le délai réglé ; briefing à l'heure, les jours choisis."""
    ensure_schema(desk)
    now = now or _maintenant()
    crees = 0
    for owner in _personnes(desk):
        r = reglages(desk, owner)
        if not (r['decision'] or r['briefing']) or not r['code_h'] or not numero(desk, owner):
            continue
        locale = now.astimezone(_fuseau(desk))
        if r['decision']:
            from .missions567 import ensure_schema as _m
            _m(desk)
            limite = _iso(now - timedelta(minutes=int(r['attente_decision_min'])))
            for row in desk.db.execute("SELECT id FROM missions_v567 WHERE owner=? AND state='decision' AND updated<=?", (str(owner), limite)):
                crees += _creer(desk, owner, 'decision', 'decision:' + row[0], now)
        if r['briefing'] and locale.weekday() in r['jours']:
            h = dtime.fromisoformat(r['heure'])
            heure = datetime.combine(locale.date(), h, locale.tzinfo)
            if heure <= locale < heure + timedelta(hours=2):
                crees += _creer(desk, owner, 'briefing', 'briefing:%s:%s' % (_cle_personne(owner), locale.date().isoformat()), heure)
    desk.db.commit()
    return crees


def sortants(desk, now=None):
    """Événement ``sortants`` du pont : ordres prêts (contraintes relues maintenant), marqués « en cours ». Numéro compris (réponse
    signée, réseau local du serveur seulement) ; jamais journalisé."""
    now = now or _maintenant()
    planifier(desk, now)
    out = []
    for row in desk.db.execute("SELECT * FROM appels124 WHERE etat='a_passer' AND prevu<=? ORDER BY prevu LIMIT 5", (_iso(now),)).fetchall():
        if row['nature'] == 'decision' and not _decision_ouverte(desk, row):
            desk.db.execute("UPDATE appels124 SET etat='annule', issue='decision_prise' WHERE id=?", (row['id'],))
            continue
        if contraintes(desk, row['owner'], now) or any(o['owner'] == row['owner'] for o in out):
            continue
        n = numero(desk, row['owner'])
        if not n:
            continue
        desk.db.execute("UPDATE appels124 SET etat='en_cours', passe=?, essais=essais+1 WHERE id=?", (_iso(now), row['id']))
        out.append({'ordre': row['id'], 'numero': n, 'owner': row['owner']})
    desk.db.commit()
    for o in out:
        desk.audit('appels124_appel', {'ordre': o['ordre'], 'numero': masquer(o['numero'])})
    return [{'ordre': o['ordre'], 'numero': o['numero']} for o in out]


def _decision_ouverte(desk, row):
    mission = row['cle'].partition(':')[2]
    m = desk.db.execute('SELECT state FROM missions_v567 WHERE id=?', (mission,)).fetchone()
    return bool(m) and m['state'] == 'decision'


# ================================================================================================ déroulé de l'appel (consignes)
def _ordre(desk, ident):
    row = desk.db.execute("SELECT * FROM appels124 WHERE id=? AND etat='en_cours'", (str(ident or ''),)).fetchone()
    if not row:
        raise Stop('appels124_ordre_inconnu')
    return row


def _noter(desk, row, qui, texte):
    t = json.loads(row['transcription'] or '[]')
    t.append({'a': _iso(_maintenant()), 'qui': qui, 'texte': texte[:600]})
    desk.db.execute('UPDATE appels124 SET transcription=? WHERE id=?', (json.dumps(t[-80:], ensure_ascii=False), row['id']))
    desk.db.commit()


def _ecouter(suite, chiffres=1, fin=''):
    return {'action': 'ecouter', 'source': 'touches', 'suite': suite, 'chiffres': chiffres, 'delai': 10, **({'fin': fin} if fin else {})}


def _raccrocher(desk, row, etat, issue):
    desk.db.execute('UPDATE appels124 SET etat=?, issue=? WHERE id=?', (etat, issue, row['id']))
    desk.db.commit()
    return {'action': 'raccrocher'}


def contenu(desk, row):
    """Ce qui est dit après le code : jamais un nom de client ni de partie (nombres et natures seulement)."""
    if row['nature'] == 'briefing':
        from . import aujourdhui56121 as A
        try:
            r = A.resume(desk, '', row['owner'], _role(desk, row['owner']))
            return A.phrase_texte(A.morceaux_phrase(desk, row['owner'], r))
        except Exception:   # noqa: BLE001 — sans les registres, on le dit
            return 'Le résumé de la journée n’a pas pu être lu : consultez l’application.'
    n = desk.db.execute("SELECT COUNT(*) FROM missions_v567 WHERE owner=? AND state='decision'", (row['owner'],)).fetchone()[0]
    return ('Une mission attend votre décision dans l’application.' if n <= 1 else
            '%d missions attendent votre décision dans l’application.' % n) + ' Rien n’a été envoyé ni déposé.'


def _role(desk, owner):
    from .missions567 import _role
    return _role(desk, owner)


def derouler(desk, data, jeton=None):
    """Événements ``appel`` (``sens: sortant``) et ``saisie`` d'un appel sortant : consignes à suivre (phrases signées et lues par la voix
    de l'accueil quand ``jeton`` est donné, comme pour les appels entrants)."""
    ensure_schema(desk)
    row = _ordre(desk, data.get('ordre'))
    voix = None
    if jeton:
        from .fonoster56119 import _Appel
        voix = _Appel(desk, jeton)

    def _dire(_desk, _row, texte):
        _noter(desk, row, 'assistant', texte)
        return voix.dire(texte) if voix else {'action': 'dire', 'texte': texte}
    genre, suite, chiffres = data.get('type'), str(data.get('suite') or ''), str(data.get('chiffres') or '')
    if genre == 'appel':
        if data.get('messagerie') is True:                       # répondeur détecté par le pont : phrase neutre seulement
            return [_dire(desk, row, NEUTRE), _raccrocher(desk, row, 'sans_reponse', 'messagerie')]
        return [_dire(desk, row, ACCUEIL), _ecouter('code:1', 8, '#')]
    if genre != 'saisie':
        raise Stop('evenement_fonoster_inconnu')
    if suite == '':                                               # silence : aucune touche
        return [_dire(desk, row, NEUTRE), _raccrocher(desk, row, 'sans_reponse', 'silence')]
    if suite.startswith('code:'):
        essai = int(suite[5:] or '1')
        r = reglages(desk, row['owner'])
        _noter(desk, row, 'personne', 'code tapé')                # jamais les chiffres
        if r['code_h'] and CODE.match(chiffres) and hmac.compare_digest(_hacher(chiffres, r['code_sel']), r['code_h']):
            texte = contenu(desk, row)
            menu = MENU_BRIEFING if row['nature'] == 'briefing' else MENU_DECISION
            return [_dire(desk, row, texte), _dire(desk, row, menu), _ecouter('choix')]
        if essai < ESSAIS_CODE:
            return [_dire(desk, row, CODE_FAUX + ' ' + ACCUEIL), _ecouter('code:%d' % (essai + 1), 8, '#')]
        return [_dire(desk, row, NEUTRE), _raccrocher(desk, row, 'sans_reponse', 'code_refuse')]
    if suite == 'choix':
        _noter(desk, row, 'personne', 'touche %s' % chiffres[:1])
        if chiffres == '1' and row['nature'] == 'briefing':
            texte = contenu(desk, row)
            return [_dire(desk, row, texte), _dire(desk, row, MENU_BRIEFING), _ecouter('choix')]
        if chiffres == '1':
            _creer(desk, row['owner'], 'decision', row['cle'] + ':rappel:' + secrets.token_hex(4), _maintenant() + timedelta(hours=1))
            desk.db.commit()
            return [_dire(desk, row, 'Je vous rappelle dans une heure. ' + FIN), _raccrocher(desk, row, 'passe', 'rappel_1h')]
        if chiffres == '9':
            locale = _maintenant().astimezone(_fuseau(desk))
            desk.setting(CLE + 'pause:' + row['owner'], locale.date().isoformat())
            return [_dire(desk, row, 'Plus aucun appel aujourd’hui. ' + FIN), _raccrocher(desk, row, 'passe', 'pause_du_jour')]
        return [_dire(desk, row, FIN), _raccrocher(desk, row, 'passe', 'dans_l_application' if chiffres == '2' else 'fin')]
    raise Stop('evenement_fonoster_invalide')


def journal(desk, owner, limite=20):
    ensure_schema(desk)
    rows = desk.db.execute('SELECT nature,etat,prevu,passe,issue,transcription FROM appels124 WHERE owner=? ORDER BY cree DESC LIMIT ?',
                           (str(owner), int(limite))).fetchall()
    return [{'nature': NATURES.get(r['nature'], r['nature']), 'etat': r['etat'], 'passe': r['passe'] or r['prevu'], 'issue': r['issue'],
             'transcription': json.loads(r['transcription'] or '[]')} for r in rows]

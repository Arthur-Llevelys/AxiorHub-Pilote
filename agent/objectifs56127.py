"""5.6.127 (lot MO) : mesurer les trois objectifs du 15 décembre 2026 — mesuré, jamais affirmé.

Objectifs (cahier 5.6.122, « collaborateur juridique numérique ») : (1) une instruction unique pour prendre en charge un dossier et préparer
ses livrables ; (2) une décision humaine éclairée, avec accès immédiat aux preuves, pour chaque difficulté importante ; (3) au moins 25 %
de temps actif en moins, à qualité égale ou supérieure, sans erreur critique.

- **Mesures** sur des dossiers FICTIFS suivis de bout en bout (kit A, B, C ou autres) : une ligne par dossier et par étape ; le nombre
  d'instructions données par l'avocat est compté dans la file des travaux (``compter``, travaux d'origine « avocat » de ce dossier depuis
  le début de la mesure) et peut être corrigé ; décisions importantes, dont celles prises avec les preuves sous les yeux, erreurs relevées
  (dont critiques), temps actif mesuré (chronomètre des diligences, lot MC, ou saisi) et temps de référence pour le même travail.
- **Tableau** : pour chaque objectif, ce qui est mesuré (jamais extrapolé) et le nombre de mesures ; une erreur critique écarte le
  résultat de l'objectif 3. Mention permanente : aucune affirmation publique avant 50 cas, dont 15 tenus à l'écart du développement, notés
  en aveugle par un praticien tiers (règle du banc comparatif HV6).
- Saisie : administrateur et avocat ; lecture : les mêmes. Données des seuls dossiers fictifs : un dossier réel n'a pas sa place ici.
"""
from datetime import datetime, timezone
from html import escape as e
import json
import uuid

from .common import Stop

# 5.6.127 : export de réversibilité (``export5688.MODULES_DECLARANTS``)
EXPORT = (('cabinet', 'objectifs_mesures', 'objectifs56127_mesures', 'desk.sqlite3', 'matter'),)
SCHEMA = '''CREATE TABLE IF NOT EXISTS objectifs56127_mesures(id TEXT PRIMARY KEY, dossier TEXT NOT NULL, etape TEXT NOT NULL DEFAULT '',
  matter TEXT NOT NULL DEFAULT '', debut TEXT NOT NULL DEFAULT '', instructions INTEGER NOT NULL DEFAULT 0, decisions INTEGER NOT NULL DEFAULT 0,
  decisions_preuves INTEGER NOT NULL DEFAULT 0, erreurs INTEGER NOT NULL DEFAULT 0, erreurs_critiques INTEGER NOT NULL DEFAULT 0,
  minutes_actives INTEGER NOT NULL DEFAULT 0, minutes_reference INTEGER NOT NULL DEFAULT 0, note TEXT NOT NULL DEFAULT '', par TEXT NOT NULL,
  le TEXT NOT NULL)'''
PREFIXE = 'm56127/objectifs/'
ROLES = ('administrateur', 'avocat')
ENTIERS = ('instructions', 'decisions', 'decisions_preuves', 'erreurs', 'erreurs_critiques', 'minutes_actives', 'minutes_reference')
SEUIL_PUBLIC = 50
MESSAGES = {'introuvable': 'Mesure introuvable.', 'role_insuffisant': 'Votre rôle ne permet pas cette action.',
            'mesure_invalide': 'Mesure invalide : nombres entiers positifs ; décisions avec preuves ≤ décisions ; erreurs critiques ≤ erreurs.',
            'dossier_requis': 'Nommez le dossier fictif mesuré.', 'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}
STATUTS = {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}


def schema(desk):
    desk.db.execute(SCHEMA)


def compter(desk, matter, depuis):
    """Instructions de l'avocat sur ce dossier depuis ``depuis`` : travaux d'origine « avocat » (questions, demandes, missions)."""
    if not matter:
        return 0
    try:
        return int(desk.db.execute("SELECT COUNT(*) FROM jobs WHERE matter_ref=? AND origin='user' AND created>=?", (matter, depuis or '')).fetchone()[0])
    except Exception:   # noqa: BLE001
        return 0


def enregistrer(desk, acteur, data):
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    schema(desk)
    dossier = ' '.join(str(data.get('dossier') or '').split())[:120]
    if not dossier:
        raise Stop('dossier_requis')
    valeurs = {}
    for k in ENTIERS:
        try:
            v = int(data.get(k) or 0)
        except (TypeError, ValueError):
            raise Stop('mesure_invalide') from None
        if not 0 <= v <= 100000:
            raise Stop('mesure_invalide')
        valeurs[k] = v
    matter, debut = str(data.get('matter') or '')[:80], str(data.get('debut') or '')[:40]
    if matter and debut and not str(data.get('instructions') or '').strip():
        valeurs['instructions'] = compter(desk, matter, debut)
    if valeurs['decisions_preuves'] > valeurs['decisions'] or valeurs['erreurs_critiques'] > valeurs['erreurs']:
        raise Stop('mesure_invalide')
    ident = uuid.uuid4().hex
    desk.db.execute('INSERT INTO objectifs56127_mesures VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (ident, dossier, str(data.get('etape') or '')[:120], matter, debut, *(valeurs[k] for k in ENTIERS),
                     str(data.get('note') or '')[:1000], str(owner)[:120], datetime.now(timezone.utc).isoformat(timespec='seconds')))
    desk.db.commit()
    desk.audit('objectifs56127_mesure', {'id': ident})
    return {'ok': True, 'id': ident, 'message': 'Mesure enregistrée.'}


def bilan(desk):
    """Ce qui est mesuré pour chaque objectif ; ``None`` quand rien n'est encore mesuré (jamais un chiffre inventé)."""
    schema(desk)
    rows = [dict(r) for r in desk.db.execute('SELECT * FROM objectifs56127_mesures ORDER BY le')]
    par_dossier = {}
    for r in rows:
        par_dossier.setdefault(r['dossier'], []).append(r)
    n = len(par_dossier)
    o1 = None
    if n:
        unique = sum(1 for lignes in par_dossier.values() if sum(x['instructions'] for x in lignes) == 1)
        o1 = {'atteint': unique, 'sur': n}
    decisions = sum(r['decisions'] for r in rows)
    o2 = {'atteint': sum(r['decisions_preuves'] for r in rows), 'sur': decisions} if decisions else None
    actives, reference = sum(r['minutes_actives'] for r in rows if r['minutes_reference']), sum(r['minutes_reference'] for r in rows)
    critiques = sum(r['erreurs_critiques'] for r in rows)
    o3 = None
    if reference:
        gain = 1 - actives / reference
        o3 = {'gain': gain, 'minutes_actives': actives, 'minutes_reference': reference, 'erreurs_critiques': critiques,
              'atteint': gain >= 0.25 and critiques == 0}
    return {'dossiers': n, 'mesures': len(rows), 'o1': o1, 'o2': o2, 'o3': o3, 'lignes': rows}


def section_html(desk, prefix, role):
    if role not in ROLES:
        return ''
    b = bilan(desk)
    pct = lambda a, s: '%d %%' % round(100 * a / s) if s else '—'

    def ligne(titre, valeur):
        return '<tr><th scope="row">%s</th><td>%s</td></tr>' % (e(titre), valeur)
    o1 = ('%d dossier(s) sur %d pris en charge en une seule instruction' % (b['o1']['atteint'], b['o1']['sur'])) if b['o1'] else 'Pas encore mesuré'
    o2 = ('%d décision(s) sur %d prises avec les preuves sous les yeux (%s)' % (b['o2']['atteint'], b['o2']['sur'], pct(b['o2']['atteint'], b['o2']['sur']))
          if b['o2'] else 'Pas encore mesuré')
    if b['o3']:
        o3 = ('%s de temps actif en moins (%d min contre %d min de référence) ; %d erreur(s) critique(s)%s' % (
            pct(round(b['o3']['gain'] * 1000), 1000), b['o3']['minutes_actives'], b['o3']['minutes_reference'], b['o3']['erreurs_critiques'],
            ' — résultat écarté' if b['o3']['erreurs_critiques'] else ''))
    else:
        o3 = 'Pas encore mesuré'
    tableau = '<table class="ax-table"><tbody>%s%s%s</tbody></table>' % (
        ligne('1. Une instruction unique', e(o1)), ligne('2. Décision éclairée, preuves à portée', e(o2)), ligne('3. −25 % de temps actif, sans erreur critique', e(o3)))
    form = ('<details><summary>Ajouter une mesure (dossier fictif)</summary><form data-mo127>'
            '<p><label>Dossier fictif <input name="dossier" maxlength="120" required placeholder="Kit A — référé-expertise"></label> '
            '<label>Étape <input name="etape" maxlength="120"></label></p>'
            '<p><label>Instructions données <input type="number" min="0" name="instructions"></label> '
            '<label>Décisions importantes <input type="number" min="0" name="decisions"></label> '
            '<label>dont avec les preuves <input type="number" min="0" name="decisions_preuves"></label></p>'
            '<p><label>Erreurs relevées <input type="number" min="0" name="erreurs"></label> '
            '<label>dont critiques <input type="number" min="0" name="erreurs_critiques"></label></p>'
            '<p><label>Temps actif (min) <input type="number" min="0" name="minutes_actives"></label> '
            '<label>Temps de référence (min) <input type="number" min="0" name="minutes_reference"></label></p>'
            '<p><label>Note <input name="note" maxlength="1000"></label></p>'
            '<p><button type="submit" class="ax-btn ghost">Enregistrer la mesure</button> <span role="status" data-mo127-statut></span></p></form></details>')
    return ('<details class="p5621-section p5660-sec" id="objectifs56127"><summary>Objectifs mesurés (%d dossier(s) fictif(s), %d mesure(s))</summary>'
            '<section class="ax-card"><p>Mesuré sur des dossiers fictifs suivis de bout en bout, jamais extrapolé. Aucune affirmation publique '
            'avant %d cas, dont 15 tenus à l’écart du développement, notés en aveugle par un praticien tiers.</p>%s%s</section></details>'
            '<script defer src="%s/static/v56127-objectifs.js"></script>') % (b['dossiers'], b['mesures'], SEUIL_PUBLIC, tableau, form, e(prefix, quote=True))


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and route == 'enregistrer' and role in ROLES


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        return _out(enregistrer(desk, (owner, role), check_post(env, auth)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': MESSAGES.get(code, code)}, STATUTS.get(code, '400 Bad Request'))

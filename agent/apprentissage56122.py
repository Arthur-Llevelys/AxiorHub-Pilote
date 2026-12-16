"""5.6.122 (lot HV, HV13) : « Apprentissage du cabinet » — une règle réutilisable a toujours un auteur, un champ, une source et une date de
réexamen ; elle naît de corrections répétées ou d'une négociation, après validation, et reste retirable.

Relie l'existant (``corrections56119`` → carte « À retenir ? » ``memoire5688`` → règle du cabinet ``learning410`` ; page « Ce que le logiciel a
retenu de vous » ``preferences56121``) :
- **Fiche de la règle** (``hv13_fiches``) : auteur (la personne qui l'a retenue), champ (ce à quoi elle s'applique), source (corrections
  répétées : nombre et dossiers, toujours pseudonymisés ; ou négociation d'un dossier), date de réexamen (un an par défaut). Posée dès qu'une
  règle du cabinet est retenue ; une règle plus ancienne est « à documenter ». La page des préférences la montre et permet de la compléter
  (avocat et administrateur).
- **Réexamen** : une règle dont la date est passée apparaît dans « Travail à reprendre » (Aujourd'hui) ; la prolonger, la corriger ou la
  retirer se fait sur la page des préférences.
- **Nouvelles sources de corrections** : une correction proposée par la relecture adverse (HV1) que l'avocat réécrit avant de la retenir
  rejoint les corrections répétées (mêmes exclusions et même expurgation que ``corrections56119``).
- **Négociation → règle** (HV11) : un refus ou une concession peut être PROPOSÉ comme règle du cabinet ; la formulation est expurgée des
  données du dossier ; la proposition passe par « À retenir ? » (rien n'entre dans le contexte de l'IA avant la décision). Un accord
  exceptionnel ou une limite du mandat ne se promeut jamais : ils restent propres au dossier.
Aucun appel à un modèle. API ``m56122/apprentissage/*`` (POST, CSRF ; avocat et administrateur). Journal : jamais le texte d'une règle.
"""
from datetime import date, datetime, timedelta, timezone
from html import escape as e
import json
import re

from .common import Stop

PREFIXE = 'm56122/apprentissage/'
ROLES = ('administrateur', 'avocat')
ROUTES_POST = ('documenter', 'promouvoir')
REEXAMEN_JOURS = 365
SCHEMA = '''
CREATE TABLE IF NOT EXISTS hv13_fiches(ref TEXT PRIMARY KEY, auteur TEXT NOT NULL, champ TEXT NOT NULL, source TEXT NOT NULL, reexamen TEXT NOT NULL,
    cree_le TEXT NOT NULL, maj TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS hv13_promotions(fil TEXT PRIMARY KEY, champ TEXT NOT NULL, source TEXT NOT NULL, auteur TEXT NOT NULL, le TEXT NOT NULL);
'''
EXPORT = (('relecture', 'fiches_des_regles_apprises', 'hv13_fiches', 'desk.sqlite3', None),
          ('relecture', 'regles_proposees_depuis_une_negociation', 'hv13_promotions', 'desk.sqlite3', None))
MESSAGES = {'apprentissage_fiche_invalide': 'Vérifiez les champs signalés : rien n’a été enregistré.',
            'apprentissage_regle_introuvable': 'Règle introuvable.',
            'apprentissage_non_promouvable': 'Seuls un refus ou une concession peuvent être proposés comme règle du cabinet : un accord exceptionnel '
                                             'ou une limite du mandat restent propres au dossier.',
            'apprentissage_expurgation_indisponible': 'Les données du dossier n’ont pas pu être retirées de la formulation : rien n’a été proposé.',
            'apprentissage_deja_propose': 'Cette position est déjà proposée comme règle du cabinet.'}


def schema(desk):
    desk.db.executescript(SCHEMA)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _texte(v, mini, maxi):
    t = ' '.join(str(v or '').split())
    return t if mini <= len(t) <= maxi else None


# ---------------------------------------------------------------------------------------------------- fiches
def fiche(desk, ref):
    schema(desk)
    r = desk.db.execute('SELECT * FROM hv13_fiches WHERE ref=?', (str(ref),)).fetchone()
    return dict(r) if r else None


def fiche_auto(desk, ref, auteur, champ, source):
    """Fiche posée à la naissance de la règle (jamais remplacée : une fiche complétée par l'avocat reste la sienne)."""
    schema(desk)
    maintenant = _now()
    desk.db.execute('INSERT OR IGNORE INTO hv13_fiches(ref,auteur,champ,source,reexamen,cree_le,maj) VALUES(?,?,?,?,?,?,?)',
                    (str(ref), str(auteur or 'cabinet')[:160], str(champ)[:160], str(source)[:300],
                     (date.today() + timedelta(days=REEXAMEN_JOURS)).isoformat(), maintenant, maintenant))
    desk.db.commit()


def documenter(desk, acteur, ref, champ, source, reexamen):
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    ref = str(ref or '')
    m = re.fullmatch(r'r:(\d+)', ref)
    if not m or not desk.db.execute("SELECT 1 FROM business_rules_v410 WHERE id=? AND scope='cabinet'", (int(m.group(1)),)).fetchone():
        raise Stop('apprentissage_regle_introuvable')
    champs = {}
    c, s = _texte(champ, 3, 160), _texte(source, 3, 300)
    if c is None:
        champs['champ'] = 'Indiquez ce à quoi la règle s’applique (3 à 160 caractères).'
    if s is None:
        champs['source'] = 'Indiquez d’où vient la règle (3 à 300 caractères).'
    r = str(reexamen or '').strip()
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', r) or r < date.today().isoformat():
        champs['reexamen'] = 'Date de réexamen à venir requise.'
    if champs:
        ex = Stop('apprentissage_fiche_invalide')
        ex.champs = champs
        raise ex
    schema(desk)
    actuelle = fiche(desk, ref)
    desk.db.execute('INSERT OR REPLACE INTO hv13_fiches(ref,auteur,champ,source,reexamen,cree_le,maj) VALUES(?,?,?,?,?,?,?)',
                    (ref, actuelle['auteur'] if actuelle else str(owner), c, s, r, actuelle['cree_le'] if actuelle else _now(), _now()))
    desk.db.commit()
    desk.audit('apprentissage56122_fiche', {'regle': ref, 'reexamen': r})
    return {'message': 'Fiche de la règle enregistrée.'}


def completer_retenu(desk, out):
    """Crochet de ``preferences56121.retenu`` : fiche (ou « à documenter ») de chaque règle du cabinet."""
    aujourdhui = date.today().isoformat()
    for x in (out.get('actives') or []) + (out.get('retirees') or []):
        if not str(x.get('id', '')).startswith('r:') or x.get('portee') != 'cabinet':
            continue
        f = fiche(desk, x['id'])
        x['fiche'] = f
        x['a_documenter'] = f is None
        x['reexamen_du'] = bool(f and f['reexamen'] <= aujourdhui and x.get('etat') == 'active')
    return out


def fiche_html(x, prefix):
    """Ligne « Auteur · Champ · Source · Réexamen » d'une règle du cabinet, et le formulaire pour la compléter (formulaire commun)."""
    if 'fiche' not in x:
        return ''
    f = x['fiche'] or {}
    if f:
        ligne = ('<p class="pm121-meta hv13-fiche%s"><span>Retenue par %s</span> · <span>Champ : %s</span> · <span>Source : %s</span> · '
                 '<span>Réexamen le %s</span>%s</p>') % (
            ' hv13-du' if x.get('reexamen_du') else '', e(f['auteur']), e(f['champ']), e(f['source']), e(f['reexamen']),
            ' · <strong>À réexaminer</strong>' if x.get('reexamen_du') else '')
    else:
        ligne = '<p class="pm121-meta hv13-fiche hv13-du"><strong>À documenter</strong> : auteur, champ, source et date de réexamen manquants.</p>'
    defaut = (date.today() + timedelta(days=REEXAMEN_JOURS)).isoformat()
    form = ('<details class="hv13-documenter"><summary>%s</summary><form class="d97-form hv13-form" data-d97-api="%s" data-d97-apres="recharger">'
            '<input type="hidden" name="ref" value="%s"><label>Champ<input name="champ" maxlength="160" value="%s" placeholder="Ex. : contrats de prestation"></label>'
            '<span class="d97-erreur" data-erreur="champ"></span><label>Source<input name="source" maxlength="300" value="%s"></label>'
            '<span class="d97-erreur" data-erreur="source"></span><label>Réexamen<input type="date" name="reexamen" value="%s"></label>'
            '<span class="d97-erreur" data-erreur="reexamen"></span><button class="ax-btn" type="submit">Enregistrer la fiche</button>'
            '<span class="d97-statut ax-muted" role="status"></span></form></details>') % (
        'Compléter la fiche' if not f else ('Réexaminer' if x.get('reexamen_du') else 'Modifier la fiche'), e(PREFIXE + 'documenter', quote=True),
        e(x['id'], quote=True), e(f.get('champ', '')), e(f.get('source', '')), e(f['reexamen'] if f and not x.get('reexamen_du') else defaut))
    return ligne + form


def dus(desk):
    """Règles du cabinet actives dont la date de réexamen est passée (pour « Travail à reprendre »)."""
    schema(desk)
    try:
        rows = desk.db.execute("""SELECT f.ref, f.champ, f.reexamen, b.instruction FROM hv13_fiches f JOIN business_rules_v410 b ON 'r:' || b.id = f.ref
            WHERE b.status='active' AND f.reexamen<=? ORDER BY f.reexamen""", (date.today().isoformat(),)).fetchall()
    except Exception:   # noqa: BLE001 — règles métier absentes
        return []
    return [dict(r) for r in rows]


# ---------------------------------------------------------------------------------------------------- crochets
def apres_retenue(desk, ref, par, fil):
    """Crochet de ``memoire5688._retenir_regle`` (portée cabinet) : fiche de la règle selon son origine (corrections ou négociation)."""
    schema(desk)
    p = desk.db.execute('SELECT * FROM hv13_promotions WHERE fil=?', (str(fil or ''),)).fetchone()
    if p:
        fiche_auto(desk, ref, par, p['champ'], p['source'])
        return
    source = 'Corrections répétées'
    try:
        from .corrections56119 import resume
        r = resume(desk, str(fil or '').split(':', 1)[-1])
        if r['occurrences']:
            source = 'Corrections répétées : %d fois, dans %d dossier(s), par %d personne(s)' % (r['occurrences'], r['dossiers'], r['auteurs'])
    except Exception:   # noqa: BLE001
        pass
    fiche_auto(desk, ref, par, 'Rédaction (tous documents)', source)


def correction_relecture(desk, auteur, matter, propose, valide, source):
    """Une correction proposée par la relecture adverse, réécrite par l'avocat, rejoint les corrections répétées (jamais bloquant)."""
    try:
        if propose and valide and ' '.join(propose.split()) != ' '.join(valide.split()):
            from .corrections56119 import apprendre
            return apprendre(desk, auteur, matter, 'relecture_adverse', propose, valide, source=source)
    except Exception:   # noqa: BLE001 — l'apprentissage ne bloque jamais la décision de l'avocat
        if desk.db.in_transaction:
            desk.db.rollback()
    return None


def promouvoir(desk, acteur, matter, position, champ):
    """Propose une position de négociation (refus ou concession) comme règle du cabinet, décidée dans « À retenir ? »."""
    from . import negociation56122 as N
    from .corrections56119 import _expurger
    from .memoire5688 import proposer_regle
    owner, role = acteur
    if role not in ROLES:
        raise Stop('role_insuffisant')
    mid = N._matter(desk, acteur, matter)
    N.schema(desk)
    p = desk.db.execute("SELECT * FROM hv11_positions WHERE id=? AND matter=? AND etat='active'", (str(position or ''), mid)).fetchone()
    if not p:
        raise Stop('negociation_position_introuvable')
    if p['nature'] not in ('refus', 'concession'):
        raise Stop('apprentissage_non_promouvable')
    c = _texte(champ, 3, 160)
    if c is None:
        ex = Stop('apprentissage_fiche_invalide')
        ex.champs = {'champ': 'Indiquez ce à quoi la règle s’appliquerait (3 à 160 caractères).'}
        raise ex
    texte = _expurger(desk, mid, p['texte'])
    if texte is None:
        raise Stop('apprentissage_expurgation_indisponible')
    texte = ' '.join(texte.split())[:300]
    consigne = ('En négociation (%s) : refuser « %s ».' if p['nature'] == 'refus' else 'En négociation (%s) : la concession « %s » est acceptable.') % (c, texte)
    fil = 'hv11:' + p['id']
    schema(desk)
    if desk.db.execute('SELECT 1 FROM hv13_promotions WHERE fil=?', (fil,)).fetchone():
        raise Stop('apprentissage_deja_propose')
    ident = proposer_regle(desk, owner, 'cabinet', consigne, fil, fil)
    if not ident:
        raise Stop('apprentissage_deja_propose')
    desk.db.execute('INSERT INTO hv13_promotions(fil,champ,source,auteur,le) VALUES(?,?,?,?,?)',
                    (fil, c, 'Négociation d’un dossier du cabinet (%s, %s)' % (N.NATURES[p['nature']].lower(), p['le'][:10]), str(owner), _now()))
    desk.db.commit()
    desk.audit('apprentissage56122_promotion', {'nature': p['nature']})   # ni le dossier, ni la formulation
    return {'message': 'Proposée comme règle du cabinet : décidez-la dans « À retenir ? ». Rien n’est appliqué avant votre décision.', 'proposition': ident}


# ---------------------------------------------------------------------------------------------------- API
def allowed(role, method, api_):
    route = str(api_ or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return method == 'POST' and role in ROLES and route in ROUTES_POST


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .erreurs5634 import explain

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_POST else 'route_inconnue')
        from .web440 import check_post
        data = check_post(env, auth)
        if route == 'documenter':
            return out(documenter(desk, (owner, role), data.get('ref'), data.get('champ'), data.get('source'), data.get('reexamen')))
        return out(promouvoir(desk, (owner, role), data.get('matter'), data.get('id'), data.get('champ')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .negociation56122 import MESSAGES as MN
        corps = {'error': code, 'message': MESSAGES.get(code) or MN.get(code) or explain(code)}
        if getattr(ex, 'champs', None):
            corps['champs'] = ex.champs
        return out(corps, {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'route_inconnue': '404 Not Found',
                           'introuvable': '404 Not Found', 'apprentissage_regle_introuvable': '404 Not Found',
                           'negociation_position_introuvable': '404 Not Found', 'apprentissage_deja_propose': '409 Conflict'}.get(code, '422 Unprocessable Entity'))

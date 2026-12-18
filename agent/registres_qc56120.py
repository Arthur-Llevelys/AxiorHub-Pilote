"""5.6.120 (lot QD, Q6 ; cahier Québec § 8, § 15.2, § 15.4, § 15.12) : registres des entreprises au Québec et au Canada.

Ce que permettent les sources (``quebec-sources-2026-12-08.md``, rubrique 2) :

- **Registraire des entreprises du Québec (REQ)** : données ouvertes sous CC BY-NC-SA 4.0 (pas d'usage commercial), aucune API publique
  trouvée : **lien guidé** vers la recherche officielle, puis saisie par l'avocat de ce qu'il a constaté. Aucune synchronisation, aucune
  aspiration de page ;
- **Corporations Canada** (sociétés fédérales) : fichiers CSV sous Licence du gouvernement ouvert – Canada (format des fichiers depuis avril
  2026 non qualifié) et API à clé dont la licence n'est pas publiée [À revérifier] : **lien guidé** et constat saisi ; l'import local des CSV
  attend la qualification de leur format ; l'API n'est pas appelée.

Le **régime** d'une entreprise (Québec : LSAQ ou immatriculation au REQ ; fédéral : LCSA, Corporations Canada ; autre province ; hors du
Canada) est TOUJOURS choisi explicitement par l'avocat : il n'est jamais déduit de l'adresse, de la langue, du code postal ni de l'indicatif
(``regime`` ignore ces champs ; un régime absent vaut « à préciser » et aucun registre n'est proposé d'office). Chaque identifiant est
rattaché à son organisme d'origine (``identites56120``) et contrôlé pour son FORMAT seulement (aucune clé officielle n'est publiée pour le
NEQ). Les constats sont un historique : une correction ajoute une ligne, rien n'est modifié ni supprimé.
"""
from datetime import date, datetime, timezone
from html import escape as e
import json
import re
import secrets
from urllib.parse import quote, urlsplit

from .common import Stop

PREFIXE = 'm56120/registres-qc/'
SCHEMA = '''CREATE TABLE IF NOT EXISTS registres_qc56120_constats(id TEXT PRIMARY KEY, matter TEXT NOT NULL, partie TEXT NOT NULL, regime TEXT NOT NULL,
  registre TEXT NOT NULL, identifiant_type TEXT NOT NULL DEFAULT '', identifiant TEXT NOT NULL DEFAULT '', organisme TEXT NOT NULL DEFAULT '',
  denomination TEXT NOT NULL DEFAULT '', statut TEXT NOT NULL DEFAULT '', constate_le TEXT NOT NULL, source TEXT NOT NULL DEFAULT '',
  note TEXT NOT NULL DEFAULT '', saisi_par TEXT NOT NULL DEFAULT '', saisi_le TEXT NOT NULL DEFAULT '', cle TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS registres_qc56120_constats_matter ON registres_qc56120_constats(matter);'''
EXPORT = (('dossiers', 'registres_quebec_canada_constats', 'registres_qc56120_constats', 'desk.sqlite3', 'matter'),)

REGIMES = {'quebec': 'Québec : Loi sur les sociétés par actions (LSAQ) ou immatriculation au Registraire des entreprises',
           'federal': 'Fédéral : Loi canadienne sur les sociétés par actions (LCSA), Corporations Canada',
           'autre_province': 'Autre province ou territoire du Canada', 'etranger': 'Constituée hors du Canada'}
REGISTRES = {
    'req': {'nom': 'Registraire des entreprises du Québec (REQ)', 'organisme': 'Registraire des entreprises du Québec', 'identifiant': 'neq',
            'licence': 'Données ouvertes sous CC BY-NC-SA 4.0 (pas d’usage commercial) ; aucune API publique : consultation par l’avocat',
            'mode': 'lien_guide',
            'liens': (('Recherche officielle au registre', 'https://www.quebec.ca/entreprises-et-travailleurs-autonomes/obtenir-renseignements-entreprise/recherche-registre-entreprises'),),
            'hotes': ('www.quebec.ca', 'www.registreentreprises.gouv.qc.ca'),
            'guide': ('Ouvrez la recherche officielle (nouvel onglet).', 'Cherchez par NEQ, sinon par nom.',
                      'Reportez ici ce que vous avez constaté : dénomination, statut, date. Rien n’est copié automatiquement.')},
    'corporations_canada': {'nom': 'Corporations Canada (sociétés fédérales)', 'organisme': 'Corporations Canada (Innovation, Sciences et Développement économique Canada)',
                            'identifiant': 'corporations_canada',
                            'licence': 'Fichiers CSV sous Licence du gouvernement ouvert – Canada (format à qualifier avant tout import) ; API à clé dont la licence '
                                       'n’est pas publiée [À revérifier] : non appelée',
                            'mode': 'lien_guide',
                            'liens': (('Recherche d’une société fédérale', 'https://ised-isde.canada.ca/cc/lgcy/fdrlCrpSrch.html?locale=fr_CA'),
                                      ('Données ouvertes « Sociétés fédérales »', 'https://open.canada.ca/data/fr/dataset/0032ce54-c5dd-4b66-99a0-320a7b5e99f2')),
                            'hotes': ('ised-isde.canada.ca', 'open.canada.ca'),
                            'guide': ('Ouvrez la recherche officielle (nouvel onglet).', 'Cherchez par numéro de société, sinon par dénomination.',
                                      'Reportez ici ce que vous avez constaté. Une société fédérale qui exerce au Québec y est d’ordinaire aussi immatriculée '
                                      '(NEQ) : vérifiez aussi le REQ.')},
    # 5.6.124 (demande de l'avocat) : sûretés mobilières et droits immobiliers, mêmes principes (lien guidé, constat saisi, rien d'aspiré)
    'rdprm': {'nom': 'Registre des droits personnels et réels mobiliers (RDPRM)', 'organisme': 'Registre des droits personnels et réels mobiliers',
              'identifiant': '',
              'licence': 'Consultation payante, avec compte ; aucune API publique : consultation par l’avocat',
              'mode': 'lien_guide',
              'liens': (('Consultation du RDPRM', 'https://www.rdprm.gouv.qc.ca/Consultation/'),),
              'hotes': ('www.rdprm.gouv.qc.ca',),
              'guide': ('Ouvrez la consultation du RDPRM (nouvel onglet) et connectez-vous.',
                        'Cherchez par nom de la personne ou de l’entreprise, ou par numéro de série d’un véhicule.',
                        'Reportez ici ce que vous avez constaté (hypothèques mobilières, réserves de propriété, droits inscrits) ; conservez l’état '
                        'certifié dans le dossier. Rien n’est copié automatiquement.')},
    'registre_foncier': {'nom': 'Registre foncier du Québec', 'organisme': 'Registre foncier du Québec (ministère des Ressources naturelles et des Forêts)',
                         'identifiant': '',
                         'licence': 'Numéro de lot gratuit (carte interactive) ; index des immeubles et actes payants ; aucune API publique',
                         'mode': 'lien_guide',
                         'liens': (('Registre foncier du Québec en ligne', 'https://www.registrefoncier.gouv.qc.ca/'),
                                   ('Trouver un numéro de lot', 'https://appli.foncier.gouv.qc.ca/infolot/')),
                         'hotes': ('www.registrefoncier.gouv.qc.ca', 'appli.foncier.gouv.qc.ca'),
                         'guide': ('Trouvez le numéro de lot à partir de l’adresse (lien gratuit).',
                                   'Consultez l’index des immeubles du lot (frais de consultation), puis les actes utiles.',
                                   'Reportez ici ce que vous avez constaté (propriétaire inscrit, hypothèques, servitudes) avec le numéro de lot dans la '
                                   'note. Rien n’est copié automatiquement.')},
}
# Registres proposés selon le régime CHOISI ; jamais selon l'adresse.
PAR_REGIME = {'quebec': ('req', 'rdprm', 'registre_foncier'), 'federal': ('corporations_canada', 'req', 'rdprm', 'registre_foncier'),
              'autre_province': (), 'etranger': ()}
NOTES_REGIME = {'': 'Régime à préciser par l’avocat : aucun registre n’est proposé d’office (l’adresse ne suffit pas).',
                'autre_province': 'Registre de la province concernée : hors du périmètre de cette version (profil propre à chaque province).',
                'etranger': 'Registre du pays de constitution : voyez les registres étrangers (Paramètres › Sources).'}
STATUTS = ('', 'Active', 'Immatriculée', 'Radiée', 'Dissoute', 'En liquidation', 'Inactive', 'Autre')

MESSAGES = {
    'registres_role_insuffisant': 'Votre rôle ne permet pas de saisir un constat de registre.',
    'registres_champs_invalides': 'Certains champs sont à corriger : voyez les messages sous les champs. Rien n’a été enregistré.',
    'regime_a_preciser': 'Choisissez le régime de l’entreprise (Québec, fédéral…) : il n’est jamais déduit de l’adresse.',
    'registres_cle_requise': 'Demande incomplète : rechargez la page.',
    'registres_introuvable': 'Action introuvable.',
    'requete_trop_longue': 'Demande trop longue.',
}

_PRETS = set()


class Invalide(Stop):
    def __init__(self, champs):
        super().__init__('registres_champs_invalides')
        self.champs = champs


def ensure_schema(desk):
    cle = getattr(desk, '_schema_key', None) or id(getattr(desk, 'db', None))
    if cle in _PRETS:
        return
    desk.db.executescript(SCHEMA)
    desk.db.commit()
    if len(_PRETS) > 256:
        _PRETS.clear()
    _PRETS.add(cle)


# ------------------------------------------------------------------------------------------------ régime et registres (fonctions pures)
def regime(fiche):
    """Régime explicite de la fiche (``fiche['regime']``) ; ``''`` (à préciser) s'il manque. L'adresse, la province, le code postal, le
    téléphone et la langue de la fiche ne sont JAMAIS lus ici."""
    r = str((fiche or {}).get('regime') or '').strip()
    return r if r in REGIMES else ''


def registres_pour(fiche):
    """``{'regime', 'registres': [...], 'note'}`` : registres à consulter pour ce régime choisi ; aucun pour un régime à préciser."""
    r = regime(fiche)
    ids = PAR_REGIME.get(r, ())
    return {'regime': r, 'regime_libelle': REGIMES.get(r, 'À préciser'), 'registres': [{'id': i, **REGISTRES[i]} for i in ids],
            'note': NOTES_REGIME.get(r, '')}


def documents_corporatifs(fiche):
    """Loi de constitution qui détermine documents et formalités (§ 15.4) : LSAQ pour le Québec, LCSA pour le fédéral ; ``''`` sinon."""
    return {'quebec': 'LSAQ', 'federal': 'LCSA'}.get(regime(fiche), '')


def controler_identifiant(type_, valeur):
    """Identifiant normalisé avec son organisme d'origine (``identites56120.identifiant``) ; format seulement."""
    from . import identites56120 as I
    try:
        return I.identifiant(type_, valeur, I.IDENTIFIANTS.get(type_, {}).get('organisme', ''))
    except I.Invalide as ex:
        raise Invalide({'identifiant': str(ex)}) from None


def source_officielle(url, registre):
    """Vrai si l'adresse consultée est HTTPS sur un hôte du registre (aucune autre source n'est enregistrée comme constat officiel)."""
    p = urlsplit(str(url or ''))
    return p.scheme == 'https' and not p.username and (p.hostname or '').lower() in REGISTRES[registre]['hotes']


# ------------------------------------------------------------------------------------------------ constats (historique)
def _jour(v):
    try:
        return date.fromisoformat(str(v or '').strip()).isoformat()
    except ValueError:
        return None


def constats(desk, matter_id):
    ensure_schema(desk)
    cur = desk.db.execute('SELECT * FROM registres_qc56120_constats WHERE matter=? ORDER BY saisi_le DESC, rowid DESC', (str(matter_id),))
    noms = [d[0] for d in cur.description]
    return [dict(zip(noms, r)) for r in cur.fetchall()]


def enregistrer_constat(desk, owner, role, matter_id, data):
    if role not in ('administrateur', 'avocat'):
        raise Stop('registres_role_insuffisant')
    ensure_schema(desk)
    from .juridiction56120 import _acces_dossier
    mid = _acces_dossier(desk, owner, role, matter_id)
    cle = str(data.get('cle') or '')
    if not re.fullmatch(r'[A-Za-z0-9_.:-]{8,80}', cle):
        raise Stop('registres_cle_requise')
    deja = desk.db.execute('SELECT id FROM registres_qc56120_constats WHERE cle=?', (cle,)).fetchone()
    if deja:
        return {**next(c for c in constats(desk, mid) if c['id'] == deja[0]), 'message': 'Constat déjà enregistré.'}
    err = {}
    partie = re.sub(r'\s+', ' ', str(data.get('partie') or '')).strip()[:160]
    if not partie:
        err['partie'] = 'Indiquez l’entreprise (partie) concernée.'
    r = regime(data)
    if not r:
        err['regime'] = MESSAGES['regime_a_preciser']
    registre = str(data.get('registre') or '')
    if r and registre not in PAR_REGIME.get(r, ()):
        err['registre'] = 'Ce registre ne correspond pas au régime choisi.' if registre in REGISTRES else 'Choisissez le registre consulté.'
    constate_le = _jour(data.get('constate_le'))
    if not constate_le:
        err['constate_le'] = 'Date du constat au format AAAA-MM-JJ.'
    ident = {'type': '', 'valeur': '', 'organisme': '', 'avertissement': ''}
    if str(data.get('identifiant') or '').strip():
        type_ = str(data.get('identifiant_type') or (REGISTRES[registre]['identifiant'] if registre in REGISTRES else ''))
        try:
            ident = controler_identifiant(type_, data.get('identifiant'))
            ident = {'type': ident['type'], 'valeur': ident['valeur'], 'organisme': ident['organisme'], 'avertissement': ident.get('avertissement') or ''}
        except Invalide as ex:
            err.update(ex.champs)
    source = str(data.get('source') or '').strip()[:400]
    if source and registre in REGISTRES and not source_officielle(source, registre):
        err['source'] = 'Adresse consultée : seule une page officielle du registre (HTTPS) est acceptée.'
    statut = str(data.get('statut') or '')
    if statut not in STATUTS:
        err['statut'] = 'Statut inconnu.'
    if err:
        raise Invalide(err)
    from .pause5629 import checkpoint
    checkpoint(desk)
    cid = 'rqc-' + secrets.token_hex(8)
    desk.db.execute('INSERT INTO registres_qc56120_constats(id, matter, partie, regime, registre, identifiant_type, identifiant, organisme, denomination, statut, '
                    'constate_le, source, note, saisi_par, saisi_le, cle) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
                    (cid, mid, partie, r, registre, ident['type'], ident['valeur'], ident['organisme'], str(data.get('denomination') or '').strip()[:200], statut,
                     constate_le, source, str(data.get('note') or '').strip()[:600], str(owner or '')[:120],
                     datetime.now(timezone.utc).isoformat(timespec='seconds'), cle))
    desk.db.commit()
    desk.audit('registres_qc56120_constat', {'matter': mid, 'id': cid, 'regime': r, 'registre': registre, 'owner': str(owner or '')[:120]})
    out = next(c for c in constats(desk, mid) if c['id'] == cid)
    return {**out, 'avertissement': ident['avertissement'], 'loi_constitutive': documents_corporatifs({'regime': r}),
            'message': 'Constat enregistré (%s, %s).' % (REGISTRES[registre]['nom'], constate_le) + ((' ' + ident['avertissement']) if ident['avertissement'] else '')}


# ------------------------------------------------------------------------------------------------ carte du dossier
def carte_dossier(desk, acteur, prefix, m):
    """Onglet Juridiction de la fiche : registres des entreprises (Québec et Canada). Ne lève jamais."""
    try:
        from . import dossiers5697 as D
        a = D._acteur(acteur)
        mid = str((m or {}).get('id') or '')
        if not mid:
            return ''
        lignes = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(c['partie']), e(REGIMES.get(c['regime'], c['regime'])), e(REGISTRES.get(c['registre'], {}).get('nom', c['registre'])),
            e(('%s (%s)' % (c['identifiant'], c['organisme'])) if c['identifiant'] else '—'), e(' — '.join(x for x in (c['denomination'], c['statut']) if x) or '—'),
            e(c['constate_le'])) for c in constats(desk, mid))
        tableau = ('<div class="l25-table-zone"><table class="vf-table"><caption>Constats saisis (historique)</caption><thead><tr><th scope="col">Entreprise</th>'
                   '<th scope="col">Régime</th><th scope="col">Registre</th><th scope="col">Identifiant</th><th scope="col">Constaté</th><th scope="col">Le</th>'
                   '</tr></thead><tbody>%s</tbody></table></div>' % lignes) if lignes else '<p class="ax-muted" data-rqc-aucun>Aucun constat saisi.</p>'
        guides = ''.join('<details class="rqc-guide" data-rqc-registre="%s"><summary>%s</summary><p class="ax-muted">%s</p><ol>%s</ol><p>%s</p></details>' % (
            e(k, quote=True), e(r['nom']), e(r['licence']), ''.join('<li>%s</li>' % e(x) for x in r['guide']),
            ' '.join('<a class="ax-btn ghost" href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(u, quote=True), e(t)) for t, u in r['liens']))
            for k, r in REGISTRES.items())
        form = ''
        if a.role in ('administrateur', 'avocat'):
            opt_regime = '<option value="">À préciser (choix obligatoire)</option>' + ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in REGIMES.items())
            opt_reg = '<option value="">Choisir…</option>' + ''.join('<option value="%s">%s</option>' % (k, e(v['nom'])) for k, v in REGISTRES.items())
            from .identites56120 import IDENTIFIANTS
            opt_type = ''.join('<option value="%s">%s</option>' % (k, e(v['libelle'])) for k, v in IDENTIFIANTS.items() if v['pays'] == 'CA')
            opt_statut = ''.join('<option value="%s">%s</option>' % (e(s, quote=True), e(s or '—')) for s in STATUTS)

            def champ(lib, nom, extra='', aide=''):
                return ('<label class="d98-champ">%s%s<input type="text" name="%s" %s><span class="d97-erreur" data-erreur="%s" role="alert"></span></label>' % (
                    e(lib), ('<span class="l25-aide">%s</span>' % e(aide)) if aide else '', nom, extra, nom))
            form = ('<form class="d97-form d98-form rqc-form" data-d97-api="%s" data-d97-apres="recharger" novalidate><input type="hidden" name="cle" value="%s">'
                    '%s<label class="d98-champ">Régime<span class="l25-aide">Choisi par vous : jamais déduit de l’adresse ni de la langue.</span><select name="regime">%s</select>'
                    '<span class="d97-erreur" data-erreur="regime" role="alert"></span></label>'
                    '<label class="d98-champ">Registre consulté<select name="registre">%s</select><span class="d97-erreur" data-erreur="registre" role="alert"></span></label>'
                    '<label class="d98-champ">Type d’identifiant<select name="identifiant_type">%s</select></label>%s%s'
                    '<label class="d98-champ">Statut constaté<select name="statut">%s</select><span class="d97-erreur" data-erreur="statut" role="alert"></span></label>'
                    '%s%s%s<div class="d98-actions"><button class="ax-btn" type="submit">Enregistrer le constat</button>'
                    '<span class="d97-statut" role="status" aria-live="polite"></span></div></form>') % (
                e(PREFIXE + 'constat/' + quote(mid, safe=''), quote=True), secrets.token_hex(12), champ('Entreprise (partie)', 'partie', 'maxlength="160"'),
                opt_regime, opt_reg, opt_type, champ('Identifiant', 'identifiant', 'maxlength="40" inputmode="numeric"', 'Format contrôlé seulement (aucune clé officielle publiée pour le NEQ).'),
                champ('Dénomination constatée', 'denomination', 'maxlength="200"'), opt_statut,
                champ('Constaté le', 'constate_le', 'maxlength="10" placeholder="AAAA-MM-JJ" value="%s"' % date.today().isoformat()),
                champ('Adresse de la page consultée (facultative)', 'source', 'maxlength="400"', 'Page officielle du registre seulement.'), champ('Note', 'note', 'maxlength="600"'))
        return ('<section class="d79-card rqc-carte" id="registres-qc56120" aria-labelledby="rqc-titre"><div class="d79-card-head"><h2 id="rqc-titre">Registres du '
                'Québec et du Canada : entreprises, RDPRM, registre foncier</h2></div><p class="ax-muted">Consultation par l’avocat sur les registres officiels, puis saisie de ce qui a été constaté ; '
                'rien n’est copié automatiquement. Le régime (Québec ou fédéral) se choisit : il détermine les registres et les documents corporatifs.</p>%s%s%s</section>') % (
            guides, tableau, form)
    except Exception:   # noqa: BLE001 — l'onglet reste utilisable
        return ''


# ------------------------------------------------------------------------------------------------ routes
def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action == 'registres'
    return method == 'POST' and action.startswith('constat/') and role in ('administrateur', 'avocat')


def api(env, desk, auth, prefix, name, args, method):
    """``/api440/m56120/registres-qc/<action>`` : ``registres?regime=`` (GET, trois rôles) ; ``constat/<dossier>`` (POST, avocat ou administrateur ;
    droits du dossier relus). CSRF, no-store, aucun réseau."""
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action != 'registres' and not action.startswith('constat/'):
            raise Stop('registres_introuvable')
        if not allowed(role, method, name):
            raise Stop('registres_role_insuffisant')
        if method in ('GET', 'HEAD'):
            return out(registres_pour({'regime': (args or {}).get('regime')}))
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 8000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        from urllib.parse import unquote
        return out(enregistrer_constat(desk, owner, role, unquote(action[len('constat/'):]), check_post(env, auth)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if isinstance(getattr(ex, 'champs', None), dict) and ex.champs:
            corps['champs'] = ex.champs
        statut = {'registres_role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found',
                  'registres_introuvable': '404 Not Found', 'requete_trop_longue': '413 Payload Too Large'}.get(code, '422 Unprocessable Entity')
        return out(corps, statut)

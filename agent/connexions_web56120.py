"""5.6.120 (lot CX) : routes ``/api440/m56120/connexions/…`` et cartes de Paramètres › Connexions — agenda Nextcloud sans adresse (N),
assistants Google (G) et Microsoft (S1), connexion du serveur depuis un poste (S3), réglage du mode accompagné (G-bis).

Droits : agenda Nextcloud et demandes de connexion reçues par le poste → chaque personne pour elle-même ; assistants, choix des agendas de
l'application intégrée et mode accompagné → administrateur. Réponses ``private, no-store`` ; refus lisibles (``MESSAGES`` des modules),
jamais une erreur brute, jamais un secret, un jeton ni un mot de passe d'application. Aucun appel réseau au rendu des cartes.
"""
from html import escape as e
import json

from .common import Stop
from . import accompagnement56120 as ac
from . import caldav56123 as cd   # 5.6.123 : agendas CalDAV de tout fournisseur
from . import assistants_connexion56120 as asc
from . import nextcloud_agenda56120 as nc
from . import transfert_poste56120 as tp

PREFIXE = 'm56120/connexions/'
TOUS = ('nextcloud/chercher', 'nextcloud/demarrer', 'nextcloud/sonder', 'nextcloud/choisir', 'nextcloud/rafraichir', 'nextcloud/deconnecter',
        'poste/accepter', 'poste/refuser', 'caldav/connecter', 'caldav/choisir', 'caldav/rafraichir', 'caldav/deconnecter')
ADMIN = ('nextcloud/exapp', 'google/etape', 'google/voir', 'google/coller', 'google/connecter', 'google/verifier', 'google/expliquer',
         'google/recommencer', 'microsoft/etape', 'microsoft/voir', 'microsoft/coller', 'microsoft/connecter', 'microsoft/appareil',
         'microsoft/verifier', 'microsoft/expliquer', 'microsoft/recommencer', 'accompagnement/regler')
ROUTES_GET = ('etat',)
STATUTS = {'role_insuffisant': '403 Forbidden', 'configuration_modifiee_recharger': '409 Conflict', 'nextcloud56120_compte_absent': '404 Not Found',
           'nextcloud56120_flux_inconnu': '404 Not Found', 'transfert56120_demande_inconnue': '404 Not Found', 'caldav56123_compte_absent': '404 Not Found'}
CODES_GOOGLE = ('redirect_uri_mismatch', 'invalid_client', 'unauthorized_client', 'deleted_client', 'disabled_client', 'access_denied',
                'admin_policy_enforced', 'org_internal', 'invalid_scope', 'SERVICE_DISABLED')
CODES_MICROSOFT = ('AADSTS50011', 'AADSTS700016', 'AADSTS50194', 'AADSTS7000218', 'AADSTS65001', 'AADSTS90094', 'AADSTS65004', 'AADSTS50105',
                   'AADSTS53003', 'AADSTS50020')


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method == 'GET':
        return role in ('administrateur', 'avocat', 'assistant') and route in ROUTES_GET
    if route in TOUS:
        return role in ('administrateur', 'avocat', 'assistant')
    return role == 'administrateur' and route in ADMIN


def _out(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def message(code):
    for table in (nc.MESSAGES, cd.MESSAGES, asc.MESSAGES, tp.MESSAGES, ac.MESSAGES):
        if code in table:
            return table[code]
    try:
        from . import microsoft56103 as ms
        from . import google5697 as gg
        if code in ms.MESSAGES:
            return ms.MESSAGES[code]
        if code in gg.MESSAGES:
            return gg.MESSAGES[code]
        from .data_policy5689 import MOTIFS
        if code in MOTIFS:
            return MOTIFS[code]
    except Exception:   # noqa: BLE001
        pass
    from .erreurs5634 import explain
    return explain(code)


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '400 Bad Request'))


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):]
    if not allowed(role, method, PREFIXE + route):
        raise Stop('role_insuffisant' if route in TOUS + ADMIN + ROUTES_GET else 'route_inconnue')
    if method == 'GET':
        return _out({'nextcloud': nc.comptes(desk, owner), 'caldav': cd.comptes(desk, owner), 'poste': tp.a_consentir(desk),
                     **({'google': asc.etat_google(desk, auth), 'microsoft': asc.etat_microsoft(desk)} if role == 'administrateur' else {})})
    from .web440 import check_post
    data = check_post(env, auth)
    groupe, action = route.split('/', 1)
    if groupe == 'nextcloud':
        return _out(_nextcloud(desk, env, owner, role, prefix, action, data))
    if groupe == 'poste':
        return _out(_poste(desk, owner, role, prefix, action, data))
    if groupe == 'caldav':
        return _out(_caldav(desk, owner, role, prefix, action, data))
    if groupe == 'google':
        return _out(_google(desk, env, auth, owner, prefix, action, data))
    if groupe == 'microsoft':
        return _out(_microsoft(desk, env, auth, owner, role, prefix, action, data))
    out = ac.regler(desk, owner, data.get('actif'))
    return {**_out({**out, 'html': carte_google(desk, prefix, owner, role, env, auth, interieur=True)})}


# ------------------------------------------------------------------------------------------------ actions
def _nextcloud(desk, env, owner, role, prefix, action, data):
    carte = lambda: carte_nextcloud(desk, prefix, owner, role, env, interieur=True)   # noqa: E731
    if action == 'chercher':
        out = nc.chercher(desk, str(data.get('adresse') or ''))
        return {**out, 'message': ('Nextcloud trouvé : %s.' if out['provenance'] == 'saisie' else 'Nextcloud trouvé d’après votre domaine : %s.') % out['base']}
    if action == 'demarrer':
        return nc.demarrer(desk, owner, str(data.get('base') or ''))
    if action == 'sonder':
        out = nc.sonder(desk, owner, str(data.get('flux') or ''))
        return {**out, 'html': carte()} if out['etat'] == 'termine' else out
    if action == 'choisir':
        nc.choisir(desk, owner, str(data.get('compte') or ''), data.get('urls') if isinstance(data.get('urls'), list) else [])
        return {'message': 'Agendas enregistrés : AxiorHub les lit et peut y déposer les événements que vous validez.', 'html': carte()}
    if action == 'rafraichir':
        nc.rafraichir(desk, owner, str(data.get('compte') or ''))
        return {'message': 'Liste des agendas relue.', 'html': carte()}
    if action == 'deconnecter':
        out = nc.deconnecter(desk, owner, str(data.get('compte') or ''))
        return {**out, 'html': carte()}
    if action == 'exapp':
        out = nc.choisir_exapp(desk, env, data.get('urls') if isinstance(data.get('urls'), list) else [])
        return {**out, 'message': 'Agendas lus par AxiorHub enregistrés.', 'html': carte()}
    raise Stop('route_inconnue')


def _caldav(desk, owner, role, prefix, action, data):
    """5.6.123 : agendas CalDAV de tout fournisseur (chacun pour lui-même). Le mot de passe saisi n'est jamais renvoyé."""
    carte = lambda: carte_caldav(desk, prefix, owner, role, interieur=True)   # noqa: E731
    compte = str(data.get('compte') or '')
    if action == 'connecter':
        out = cd.connecter(desk, owner, str(data.get('fournisseur') or 'autre'), str(data.get('adresse') or ''),
                           str(data.get('identifiant') or ''), str(data.get('mot_de_passe') or ''))
        n = len(out['agendas'])
        return {'message': ('%d agenda trouvé : cochez-le pour l’utiliser.' if n == 1 else '%d agendas trouvés : cochez ceux à utiliser.') % n,
                'html': carte()}
    if action == 'choisir':
        cd.choisir(desk, owner, compte, data.get('urls') if isinstance(data.get('urls'), list) else [])
        return {'message': 'Agendas enregistrés : AxiorHub les lit et peut y déposer les événements que vous validez.', 'html': carte()}
    if action == 'rafraichir':
        cd.rafraichir(desk, owner, compte)
        return {'message': 'Liste des agendas relue.', 'html': carte()}
    if action == 'deconnecter':
        out = cd.deconnecter(desk, owner, compte)
        return {**out, 'html': carte()}
    raise Stop('route_inconnue')


def _poste(desk, owner, role, prefix, action, data):
    ident = str(data.get('demande') or '')
    if action == 'accepter':
        return tp.lancer(desk, ident)
    out = tp.refuser(desk, ident)
    return {**out, 'message': 'Demande refusée : rien n’a été transmis.'}


def _session(env, auth):
    from .google5697 import session_de
    return session_de(env, auth)


def _google(desk, env, auth, owner, prefix, action, data):
    carte = lambda: carte_google(desk, prefix, owner, 'administrateur', env, auth, interieur=True)   # noqa: E731
    if action == 'etape':
        asc.avancer_google(desk, auth, str(data.get('etape') or ''), data.get('donnees') if isinstance(data.get('donnees'), dict) else {})
        return {'html': carte()}
    if action == 'voir':
        asc.voir_google(desk, str(data.get('etape') or ''))
        return {'html': carte()}
    if action == 'recommencer':
        asc.recommencer(desk, 'google')
        return {'html': carte()}
    if action == 'coller':
        out = asc.coller_google(desk, env, auth, data.get('client_id'), data.get('secret'))
        return {**out, 'html': carte()}
    if action == 'connecter':
        return asc.connecter_google(desk, owner, _session(env, auth))
    if action == 'verifier':
        out = asc.verifier_google(desk, owner, auth)
        return {**out, 'html': carte()}
    if action == 'expliquer':
        code = str(data.get('code') or '')
        if code not in CODES_GOOGLE:
            raise Stop('assistant56120_etape_inconnue')
        return {'code': code, 'message': asc.traduire_google(code, desk, auth)}
    raise Stop('route_inconnue')


def _microsoft(desk, env, auth, owner, role, prefix, action, data):
    from . import microsoft56103 as ms
    carte = lambda: carte_microsoft(desk, prefix, owner, role, env, interieur=True)   # noqa: E731
    if action == 'etape':
        asc.avancer_microsoft(desk, str(data.get('etape') or ''), data.get('donnees') if isinstance(data.get('donnees'), dict) else {})
        return {'html': carte()}
    if action == 'voir':
        asc.voir_microsoft(desk, str(data.get('etape') or ''))
        return {'html': carte()}
    if action == 'recommencer':
        asc.recommencer(desk, 'microsoft')
        return {'html': carte()}
    if action == 'coller':
        out = asc.coller_microsoft(desk, env, data.get('client_id'))
        return {**out, 'html': carte()}
    if action == 'verifier':
        out = asc.verifier_microsoft(desk, owner)
        return {**out, 'html': carte()}
    if action == 'expliquer':
        code = str(data.get('code') or '')
        if code not in CODES_MICROSOFT:
            raise Stop('assistant56120_etape_inconnue')
        return {'code': code, 'message': asc.traduire_microsoft(code)}
    caps = asc.valeurs_microsoft(desk)['capacites']
    if action == 'connecter':
        if ms.mode_pour(env) == 'pkce':
            return ms.demarrer_pkce(desk, owner, caps, ms.ecouter_retour(desk.c))
        out = tp.demander(desk, owner, caps)
        return {**out, 'message': 'Demande transmise : ouvrez AxiorHub sur votre poste associé et acceptez la connexion Microsoft (Paramètres › Connexions).',
                'html': carte()}
    if action == 'appareil':
        return ms.demarrer_appareil(desk, owner, caps)
    raise Stop('route_inconnue')


# ------------------------------------------------------------------------------------------------ rendu
def _section(ident, titre, corps, prefix, interieur):
    if interieur:
        return corps
    return ('<section class="ax-card cx120-carte" id="%s" data-cx-zone="%s"><h2>%s</h2><div class="cx120-corps">%s</div>'
            '<div class="cx120-retour" role="status" aria-live="polite"></div><script defer src="%s"></script></section>') % (
        ident, ident, e(titre), corps, e(prefix + '/static/v56120-connexions.js', quote=True))


def _copie(libelle, valeur, ident=''):
    if not valeur:
        return ''
    return ('<div class="cx120-valeur"><span class="cx120-libelle">%s</span><code%s>%s</code>'
            '<button type="button" class="ax-btn ghost cx120-copier" data-cx-copier>Copier</button></div>') % (
        e(libelle), (' id="%s"' % e(ident, quote=True)) if ident else '', e(valeur))


def _lien(libelle, url):
    return '<a class="ax-btn ghost cx120-lien" href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(url, quote=True), e(libelle))


def _fait(texte='J’ai terminé cette étape dans la console'):
    return '<label class="cx120-fait"><input type="checkbox" name="fait"> %s</label>' % e(texte)


def _bouton(route, libelle, etape='', classe='ax-btn'):
    return '<button type="button" class="%s" data-cx="%s"%s>%s</button>' % (classe, e(route, quote=True), (' data-cx-etape="%s"' % e(etape, quote=True)) if etape else '', e(libelle))


def _etapes(guide, etat):
    items = []
    for n, x in enumerate(etat['etapes'], 1):
        courante = x['id'] == etat['courante']
        items.append('<li class="cx120-pas%s%s"><button type="button" class="cx120-pas-btn" data-cx="%s/voir" data-cx-etape="%s"%s><span class="cx120-num">%d.</span> <span>%s</span>%s</button></li>' % (
            ' est-faite' if x['faite'] else '', ' est-courante' if courante else '', guide, x['id'], ' aria-current="step"' if courante else '', n,
            e(x['titre']), ' <span class="cx120-ok" aria-label="faite">✓</span>' if x['faite'] else ''))
    return '<ol class="cx120-etapes">%s</ol>' % ''.join(items)


def _essai(etat, etape):
    essai = etat.get('essai') or {}
    if essai.get('etape') != etape or not essai.get('texte'):
        return ''
    ok = essai.get('code') in ('ok', 'invalid_grant')
    return '<p class="%s" role="status" data-cx-essai="%s">%s</p>' % ('s5636-ok' if ok else 'ax-alert', e(str(essai.get('code')), quote=True), e(essai['texte']))


def carte_google(desk, prefix, owner, role, env=None, auth=None, interieur=False):
    titre = 'Assistant Google : l’application du cabinet'
    if role != 'administrateur':
        return _section('assistant-google56120', titre, '<p class="ax-muted">Réservé à l’administrateur du cabinet.</p>', prefix, interieur)
    auth = auth or ((env or {}).get('axiorhub.auth') if isinstance(env, dict) else None) or {}
    et = asc.etat_google(desk, auth)
    v = et['valeurs']
    etape = et['courante']
    intro = ('<p class="ax-muted">Chaque cabinet crée sa propre application Google (aucun secret Google n’est livré avec AxiorHub). Une étape par écran ; '
             'les valeurs à copier sont prêtes. Textes et liens relus le %s.</p>') % e(v['relu'])
    etat_conf = ('<p class="s5636-ok">Application configurée (client %s).</p>' % e(et['client'])) if et['configure'] else ''
    corps = ''
    if etape == 'cas':
        corps = ('<fieldset class="cx120-choix"><legend>Le compte Google du cabinet</legend>'
                 '<label><input type="radio" name="cas" value="workspace"%s> Google Workspace du cabinet (adresse à votre nom de domaine) : application « Interne », '
                 'aucune vérification par Google</label>'
                 '<label><input type="radio" name="cas" value="grand_public"%s> Gmail grand public (@gmail.com) : application « Externe » publiée, moins de 100 '
                 'utilisateurs ; Google affiche un écran d’avertissement que vous accepterez</label></fieldset>'
                 '<label class="cx120-fait"><input type="checkbox" name="gmail"%s> Lire aussi Gmail par cette application (sinon : agenda seulement ; pour Gmail, '
                 'un mot de passe d’application suffit aussi)</label>') % (
            ' checked' if et['cas'] == 'workspace' else '', ' checked' if et['cas'] == 'grand_public' else '', ' checked' if et['gmail'] else '')
        corps += _bouton('google/etape', 'Valider et continuer', 'cas')
    elif etape == 'projet':
        corps = ('<p>Ouvrez la page de création de projet, collez le nom proposé, puis cliquez vous-même « Créer ». Recopiez ensuite l’identifiant du projet '
                 '(affiché sous le nom, par exemple axiorhub-pilote-123456) : les liens suivants l’utiliseront.</p>%s%s'
                 '<label class="cx120-champ">Identifiant du projet <input name="projet" autocomplete="off" spellcheck="false" value="%s"></label>%s') % (
            _lien('Ouvrir « Nouveau projet »', v['liens']['projet']), _copie('Nom du projet', v['nom_projet']), e(et['projet'], quote=True),
            _bouton('google/etape', 'Vérifier et continuer', 'projet'))
    elif etape == 'api':
        corps = '<p>Activez l’API pour ce projet : cliquez vous-même « Activer » sur chaque page.</p><div class="ax-actions">%s%s</div>%s%s' % (
            _lien('API Google Calendar', v['liens']['api_agenda']), _lien('API Gmail', v['liens']['api_gmail']) if v['gmail'] else '',
            _fait('J’ai activé l’API (vérifié par la connexion d’essai, à la dernière étape)'), _bouton('google/etape', 'Continuer', 'api'))
    elif etape == 'consentement':
        audience = ('Interne (comptes de votre organisation seulement)' if v['audience'] == 'Interne' else
                    'Externe, puis « Publier l’application » (état « En production »)')
        corps = ('<p>Dans « Google Auth Platform » : « Branding » (identité), « Audience », « Data Access » (portées). Copiez ces valeurs :</p>'
                 '<div class="ax-actions">%s%s%s</div>%s%s%s%s<div class="cx120-valeur"><span class="cx120-libelle">Audience</span><strong>%s</strong></div>'
                 '<p class="cx120-libelle">Portées exactes à ajouter (« Ajouter ou supprimer des niveaux d’accès » › « Ajouter manuellement ») :</p>%s'
                 '<p class="ax-muted">Acceptez vous-même la politique des données utilisateur des API Google ; AxiorHub ne coche rien.</p>%s%s') % (
            _lien('Branding', v['liens']['marque']), _lien('Audience', v['liens']['audience']), _lien('Data Access', v['liens']['portees']),
            _copie('Nom de l’application', v['nom_application']), _copie('Adresse d’assistance', v['assistance']),
            _copie('Domaine autorisé', v['domaine']) or '<p class="ax-muted">Domaine autorisé : aucun sur un poste.</p>', _copie('Adresse de contact', v['contact']),
            e(audience), ''.join(_copie('Portée', x) for x in v['portees']), _fait(), _bouton('google/etape', 'Continuer', 'consentement'))
    elif etape == 'identifiant':
        if v['poste']:
            adresse = ('<p>Sur ce poste : type « Application de bureau ». Rien à déclarer : Google accepte l’adresse locale calculée par AxiorHub '
                       '(%s).</p>') % e(v['adresse_retour'])
        elif v['erreur_adresse']:
            adresse = '<p class="ax-alert" role="status">%s</p>' % e(message(v['erreur_adresse']))
        else:
            adresse = ('<p>Type « Application Web ». Dans « URI de redirection autorisés », ajoutez exactement l’adresse de retour de ce serveur :</p>%s'
                       % _copie('Adresse de retour', v['adresse_retour'], 'cx120-adresse-retour'))
        corps = '<p>Créez le client OAuth :</p><div class="ax-actions">%s</div>%s%s%s%s' % (
            _lien('Ouvrir « Créer un client »', v['liens']['client']), _copie('Nom du client', v['nom_application']), adresse, _fait(),
            _bouton('google/etape', 'Continuer', 'identifiant'))
    elif etape == 'coller':
        corps = ('<p>Google affiche l’identifiant et le secret du client. Collez-les ici : le secret part au coffre et ne sera plus affiché. AxiorHub les fait '
                 'reconnaître par Google sans obtenir aucun accès.</p>'
                 '<label class="cx120-champ">Identifiant du client <input name="client_id" autocomplete="off" spellcheck="false"></label>'
                 '<label class="cx120-champ">Secret du client <input name="secret" type="password" autocomplete="off"></label>%s%s') % (
            _bouton('google/coller', 'Vérifier et enregistrer'), _essai(et, 'coller'))
    else:
        options = ''.join('<option value="%s">%s</option>' % (c, e(c)) for c in CODES_GOOGLE)
        corps = ('<p>Dernière étape : connectez le compte Google du cabinet, puis vérifiez. Une page Google s’ouvre ; acceptez l’accès à l’agenda.</p>'
                 '<div class="ax-actions">%s%s</div>%s%s'
                 '<details class="cx120-erreurs"><summary>Google affiche une erreur ?</summary><label class="cx120-champ">Erreur affichée par Google '
                 '<select name="code">%s</select></label>%s<textarea readonly rows="7" class="cx120-texte" aria-label="Texte pour l’administrateur Google Workspace">%s'
                 '</textarea></details>') % (
            _bouton('google/connecter', 'Se connecter avec Google'), _bouton('google/verifier', 'Vérifier la connexion', classe='ax-btn ghost'),
            _essai(et, 'coller'), _essai(et, 'verifier'), options, _bouton('google/expliquer', 'Que faire ?', classe='ax-btn ghost'),
            e(asc.texte_admin_workspace()))
    accomp = ('<details class="cx120-accomp"><summary>Mode accompagné dans le navigateur supervisé (essai)</summary><p class="ax-muted">%s</p>'
              '<label class="e5636-switch"><input type="checkbox" name="actif" data-cx-reglage="accompagnement/regler"%s> Activer le mode accompagné '
              '(désactivé par défaut : pages à qualifier sur la console réelle)</label></details>') % (
        e('Vous vous connectez vous-même ; AxiorHub ouvre chaque page, surligne le bouton de l’étape et remplit les seuls champs non secrets. '
          'Les boutons qui engagent le cabinet (accepter les conditions, Créer, Publier) sont toujours cliqués par vous.'), ' checked' if ac.actif(desk) else '')
    html = '%s%s%s<form class="cx120-etape" data-cx-guide="google" data-cx-form><h3>%s</h3>%s</form><div class="ax-actions">%s</div>%s' % (
        intro, etat_conf, _etapes('google', et), e(asc.TITRES[etape]), corps, _bouton('google/recommencer', 'Recommencer l’assistant', classe='ax-btn ghost'), accomp)
    return _section('assistant-google56120', titre, html, prefix, interieur)


def _demandes_poste(desk):
    try:
        rows = tp.a_consentir(desk)
    except Exception:   # noqa: BLE001
        rows = []
    if not rows:
        return ''
    items = ''
    for r in rows:
        actions = ''
        if r['etat'] in ('a_consentir', 'en_cours'):
            actions = ('<button type="button" class="ax-btn" data-cx="poste/accepter" data-cx-demande="%s">Se connecter avec Microsoft pour le serveur</button>'
                       '<button type="button" class="ax-btn ghost" data-cx="poste/refuser" data-cx-demande="%s">Refuser</button>') % (
                e(r['id'], quote=True), e(r['id'], quote=True))
        items += '<li><span>Le serveur du cabinet demande une connexion Microsoft (%s) :</span> <strong>%s</strong> %s</li>' % (
            e(', '.join(r['capacites'])), e(r['libelle']), actions)
    return '<div class="cx120-poste"><h3>Demandes du serveur</h3><ul>%s</ul></div>' % items


def carte_microsoft(desk, prefix, owner, role, env=None, interieur=False):
    from . import microsoft56103 as ms
    titre = 'Assistant Microsoft : l’application du cabinet'
    demandes = _demandes_poste(desk)
    if role != 'administrateur':
        corps = demandes or '<p class="ax-muted">Réservé à l’administrateur du cabinet.</p>'
        return _section('assistant-microsoft56120', titre, corps, prefix, interieur)
    et = asc.etat_microsoft(desk)
    v = et['valeurs']
    etape = et['courante']
    intro = ('<p class="ax-muted">L’application intégrée d’AxiorHub (%s) suffit dans la plupart des cabinets. Cet assistant inscrit l’application PROPRE du '
             'cabinet dans Microsoft Entra (client public, aucun secret) ; elle passe alors avant l’application intégrée. Textes et liens relus le %s.</p>') % (
        e(et['integree']), e(v['relu']))
    etat_conf = ('<p class="s5636-ok">Application du cabinet enregistrée (%s).</p>' % e(et['client'])) if et['client_propre'] else ''
    if etape == 'inscription':
        cases = ''.join('<label class="e5636-switch"><input type="checkbox" name="capacites" value="%s"%s> %s</label>' % (
            c, ' checked' if c in v['capacites'] else '', e(ms.LIBELLES[c])) for c in ('courrier', 'agenda', 'fichiers'))
        corps = ('<p>Ouvrez « Nouvelle inscription », collez le nom, choisissez le type de comptes indiqué, puis cliquez vous-même « Inscrire ».</p>'
                 '<div class="ax-actions">%s</div>%s%s<fieldset><legend>Usages du cabinet</legend>%s<label class="e5636-switch"><input type="checkbox" name="messagerie"%s> '
                 'Messagerie Microsoft 365 sans mot de passe (lecture IMAP et envoi SMTP par jeton)</label></fieldset>%s%s') % (
            _lien('Ouvrir « Nouvelle inscription »', v['liens']['inscription']), _copie('Nom de l’application', v['nom_application']),
            _copie('Types de comptes pris en charge', v['types_comptes']), cases, ' checked' if v['messagerie'] else '', _fait(),
            _bouton('microsoft/etape', 'Continuer', 'inscription'))
    elif etape == 'plateforme':
        corps = ('<p>Dans l’application : « Authentification » › « Ajouter une plateforme » › « Applications mobiles et de bureau ». Ajoutez l’adresse de retour, '
                 'puis, dans « Paramètres avancés », réglez « Autoriser les flux de clients publics » sur Oui. Enregistrez vous-même.</p>%s%s%s%s%s') % (
            _copie('Plateforme', v['plateforme']), _copie('Adresse de retour', v['adresse_retour']), _copie('Autoriser les flux de clients publics', v['flux_publics']),
            _fait(), _bouton('microsoft/etape', 'Continuer', 'plateforme'))
    elif etape == 'autorisations':
        exch = ('<p class="cx120-libelle">Office 365 Exchange Online (« API utilisées par mon organisation »), autorisations déléguées :</p>%s'
                % ''.join(_copie('Autorisation', x) for x in v['exchange'])) if v['exchange'] else ''
        corps = ('<p>« Autorisations des API » › « Ajouter une autorisation » › Microsoft Graph › « Autorisations déléguées ». Jamais Mail.Send : AxiorHub '
                 'n’envoie rien par Graph.</p>%s%s<p class="ax-muted">Dans un cabinet sous Microsoft 365, l’administrateur peut ensuite cliquer « Accorder un '
                 'consentement d’administrateur » : c’est lui qui le fait.</p>%s%s') % (
            ''.join(_copie('Microsoft Graph', x) for x in v['graph']), exch, _fait(), _bouton('microsoft/etape', 'Continuer', 'autorisations'))
    elif etape == 'coller':
        corps = ('<p>Copiez l’« ID d’application (client) » (Vue d’ensemble de l’application) : ce n’est pas un secret. AxiorHub vérifie auprès de Microsoft '
                 'que l’application existe, sans obtenir aucun accès.</p><label class="cx120-champ">ID d’application (client) <input name="client_id" '
                 'autocomplete="off" spellcheck="false"></label>%s%s') % (_bouton('microsoft/coller', 'Vérifier et enregistrer'), _essai(et, 'coller'))
    else:
        options = ''.join('<option value="%s">%s</option>' % (c, e(c)) for c in CODES_MICROSOFT)
        poste = ms.mode_pour(env) == 'pkce'
        boutons = (_bouton('microsoft/connecter', 'Se connecter avec Microsoft') if poste else
                   _bouton('microsoft/connecter', 'Se connecter depuis un poste associé (recommandé)') +
                   _bouton('microsoft/appareil', 'Code d’appareil (secours)', classe='ax-btn ghost'))
        aide = ('Une page Microsoft s’ouvre dans ce navigateur ; le retour arrive sur ce poste.' if poste else
                'Sur un serveur, la connexion se fait sur votre poste associé puis lui est transmise chiffrée. Le code d’appareil reste possible en secours, '
                'mais beaucoup d’organisations le bloquent.')
        try:
            derniere = tp.derniere(desk, owner)
        except Exception:   # noqa: BLE001
            derniere = None
        suivi = '<p class="ax-muted" data-cx-transfert="%s">Demande au poste : %s</p>' % (e(derniere['etat'], quote=True), e(derniere['libelle'])) if derniere else ''
        corps = ('<p>%s</p><div class="ax-actions">%s%s</div>%s%s%s<details class="cx120-erreurs"><summary>Microsoft affiche une erreur (AADSTS…) ?</summary>'
                 '<label class="cx120-champ">Code affiché <select name="code">%s</select></label>%s</details>') % (
            e(aide), boutons, _bouton('microsoft/verifier', 'Vérifier la connexion', classe='ax-btn ghost'), suivi, _essai(et, 'coller'), _essai(et, 'verifier'),
            options, _bouton('microsoft/expliquer', 'Que faire ?', classe='ax-btn ghost'))
    html = '%s%s%s%s<form class="cx120-etape" data-cx-guide="microsoft" data-cx-form><h3>%s</h3>%s</form><div class="ax-actions">%s</div>' % (
        demandes, intro, etat_conf, _etapes('microsoft', et), e(asc.TITRES[etape]), corps,
        _bouton('microsoft/recommencer', 'Recommencer l’assistant', classe='ax-btn ghost'))
    return _section('assistant-microsoft56120', titre, html, prefix, interieur)


def _agendas(compte, agendas, route='nextcloud/choisir'):
    lignes = ''.join('<label class="cx120-agenda"><input type="checkbox" name="urls" value="%s"%s%s> %s%s</label>' % (
        e(a['url'], quote=True), ' checked' if a.get('choisi') else '', '' if a.get('ecriture', True) else '',
        e(a['nom']), '' if a.get('ecriture') is True else ' <span class="ax-muted">(%s)</span>' % (   # 5.6.124 (B123-08) : trois états
            'lecture seule' if a.get('ecriture') is False else 'lecture seule : droits non communiqués par le serveur')) for a in agendas)
    return ('<form class="cx120-agendas" data-cx-form%s><fieldset><legend>Agendas à utiliser</legend>%s</fieldset>%s</form>') % (
        (' data-cx-compte="%s"' % e(compte, quote=True)) if compte else '', lignes or '<p class="ax-muted">Aucun agenda.</p>',
        _bouton(route, 'Enregistrer le choix'))


def carte_caldav(desk, prefix, owner, role, env=None, interieur=False):
    """5.6.123 : « Agendas CalDAV » — tout fournisseur (iCloud, Fastmail, mailbox.org, Nextcloud, Radicale, Baïkal, SOGo, Zimbra,
    Synology…) : adresse ou fournisseur, identifiant et mot de passe ; AxiorHub trouve les agendas. Aucun appel réseau au rendu."""
    blocs = ''
    for c in cd.comptes(desk, owner):
        k = c['compte']
        blocs += ('<div class="cx120-compte" data-cx-compte="%s"><p class="s5636-ok">%s : relié à %s (compte %s).</p>%s<div class="ax-actions">%s%s'
                  '</div></div>') % (e(k['id'], quote=True), e(k['fournisseur']), e(k['serveur']), e(k['utilisateur']),
                                     _agendas(k['id'], c['agendas'], 'caldav/choisir'),
                                     _bouton('caldav/rafraichir', 'Relire les agendas', classe='ax-btn ghost'),
                                     _bouton('caldav/deconnecter', 'Déconnecter', classe='ax-btn ghost'))
    options = ''.join('<option value="%s"%s>%s</option>' % (e(f[0], quote=True), ' selected' if f[0] == 'autre' else '', e(f[1]))
                      for f in cd.FOURNISSEURS)
    aides = ''.join('<li><strong>%s</strong> : %s</li>' % (e(f[1]), e(f[3])) for f in cd.FOURNISSEURS)
    corps = ('<p class="ax-muted">Tout agenda CalDAV : iCloud, Fastmail, mailbox.org, Nextcloud, Radicale, Baïkal, SOGo, Zimbra, Synology… '
             'Choisissez votre fournisseur ou indiquez l’adresse du serveur, puis l’identifiant et le mot de passe : AxiorHub trouve vos agendas, '
             'vous cochez ceux à utiliser. Utilisez un mot de passe d’application quand le fournisseur en propose ; il est rangé au coffre et '
             'jamais réaffiché. HTTPS obligatoire, sauf pour un serveur installé sur cet ordinateur.</p>%s'
             '<form class="cx120-trouver" data-cx-form autocomplete="off">'
             '<label class="cx120-champ">Fournisseur <select name="fournisseur">%s</select></label>'
             '<label class="cx120-champ">Adresse du serveur (facultative pour iCloud, Fastmail et mailbox.org) <input name="adresse" '
             'spellcheck="false" placeholder="https://agenda.exemple.fr"></label>'
             '<label class="cx120-champ">Identifiant <input name="identifiant" autocomplete="username" spellcheck="false" '
             'placeholder="souvent votre adresse électronique"></label>'
             '<label class="cx120-champ">Mot de passe <input name="mot_de_passe" type="password" autocomplete="new-password"></label>'
             '<details><summary>Où trouver ces informations ?</summary><ul>%s</ul></details>'
             '<div class="ax-actions">%s</div></form>') % (blocs, options, aides, _bouton('caldav/connecter', 'Trouver mes agendas'))
    return _section('caldav56123', 'Agendas CalDAV (tout fournisseur)', corps, prefix, interieur)


def carte_nextcloud(desk, prefix, owner, role, env=None, interieur=False):
    titre = 'Agenda Nextcloud'
    if nc.exapp(desk):
        try:
            agendas = nc.agendas_exapp(desk)
            liste = (_agendas('', agendas, 'nextcloud/exapp') if role == 'administrateur' else
                     '<ul>%s</ul>' % ''.join('<li>%s%s</li>' % (e(a['nom']), ' ✓' if a['choisi'] else '') for a in agendas))
        except Stop as ex:
            liste = '<p class="ax-alert" role="status">%s</p>' % e(message(str(ex)))
        corps = '<p class="ax-muted">%s</p>%s' % (
            'Application intégrée à Nextcloud : rien à saisir. Agendas du compte de service AxiorHub (ceux qui lui sont partagés y figurent).'
            if role == 'administrateur' else 'Application intégrée à Nextcloud : rien à saisir. Agendas du compte de service AxiorHub (ceux qui lui sont '
            'partagés y figurent) ; l’administrateur choisit ceux qu’AxiorHub lit.', liste)
        return _section('nextcloud56120', titre, corps, prefix, interieur)
    comptes = nc.comptes(desk, owner)
    blocs = ''
    for c in comptes:
        k = c['compte']
        blocs += ('<div class="cx120-compte" data-cx-compte="%s"><p class="s5636-ok">Connecté à %s (compte %s).</p>%s<div class="ax-actions">%s%s'
                  '</div></div>') % (e(k['id'], quote=True), e(k['serveur']), e(k['utilisateur']), _agendas(k['id'], c['agendas']),
                                     _bouton('nextcloud/rafraichir', 'Relire les agendas', classe='ax-btn ghost'),
                                     _bouton('nextcloud/deconnecter', 'Déconnecter (révoque le mot de passe d’application)', classe='ax-btn ghost'))
    suggestion = str((desk.c.get('mail') or {}).get('from_address') or '')
    corps = ('<p class="ax-muted">Sans adresse d’agenda à recopier : indiquez l’adresse de votre Nextcloud, ou votre adresse électronique pour qu’AxiorHub le '
             'trouve. La connexion se fait dans la page de Nextcloud (double authentification comprise) ; AxiorHub reçoit un mot de passe d’application '
             'révocable, rangé au coffre.</p>%s<form class="cx120-trouver" data-cx-form><label class="cx120-champ">Adresse du Nextcloud ou adresse '
             'électronique <input name="adresse" autocomplete="off" spellcheck="false" value="%s" placeholder="https://cloud.exemple.fr"></label>'
             '<input type="hidden" name="base" value=""><div class="ax-actions">%s%s</div></form>') % (
        blocs, e(suggestion, quote=True), _bouton('nextcloud/chercher', 'Trouver mon Nextcloud'),
        '<button type="button" class="ax-btn" data-cx="nextcloud/demarrer" hidden>Se connecter dans le navigateur</button>')
    return _section('nextcloud56120', titre, corps, prefix, interieur)

"""5.6.120 (lot S2) : routes ``/api440/m56120/messagerie/…`` et section « Messagerie Microsoft 365 / Outlook.com sans mot de passe » de
Paramètres › Connexions (administrateur seulement : la boîte est celle du cabinet).

- ``etat`` (GET) : vue sans secret, aucun appel à Microsoft, aucune écriture.
- ``connexion`` : poste → page Microsoft dans ce navigateur (retour localhost, PKCE) ; serveur → code d'appareil en secours.
- ``appareil/sonder``, ``deconnecter``.
- ``tester/lecture`` : IMAP + XOAUTH2 + liste des dossiers (rien n'est modifié) ; ``tester/envoi`` : SMTP + XOAUTH2 puis fin de session (aucun
  message envoyé).
- ``mode`` : ``mail.authentification`` = ``microsoft`` (seulement si la boîte est reliée avec chaque autorisation utile) ou ``mot_de_passe``.
Réponses ``private, no-store`` ; refus lisibles (``MESSAGES``), jamais une erreur brute ni un jeton.
"""
from html import escape as e
import json

from .common import Stop
from . import messagerie_microsoft56120 as mm
from . import microsoft56103 as ms

PREFIXE = 'm56120/messagerie/'
ROUTES_GET = ('etat',)
ROUTES_POST = ('connexion', 'appareil/sonder', 'deconnecter', 'tester/lecture', 'tester/envoi', 'mode')
STATUTS = {'role_insuffisant': '403 Forbidden', 'messagerie56120_appareil_inconnu': '404 Not Found', 'messagerie56120_mode_non_pret': '409 Conflict',
           'configuration_modifiee_recharger': '409 Conflict', 'messagerie56120_tentative_remplacee': '409 Conflict'}


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return role == 'administrateur' and route in (ROUTES_GET if method == 'GET' else ROUTES_POST)


def _out(value, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(value, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def _message(code):
    texte = mm.MESSAGES.get(code) or ms.MESSAGES.get(code)
    if texte:
        return texte
    from .erreurs5634 import explain
    return explain(code)


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as ex:
        code = str(ex).split(':')[0]
        if code.startswith('microsoft56103_reconnexion_requise'):
            code = 'messagerie56120_reconnexion_requise'
        return _out({'error': code, 'message': _message(code)}, STATUTS.get(code, '400 Bad Request'))


def _revision(desk, env):
    from .config567 import catalog
    return int(catalog(desk, env)['revision'])


def changer_mode(desk, env, mode):
    """Écrit ``mail.authentification`` par l'enregistrement commun des réglages (révision, validation, coffre intact) ; aucun mot de passe
    n'est effacé en passant à ``microsoft`` (retour possible)."""
    if mode not in mm.MODES_AUTH:
        raise Stop('messagerie56120_mode_inconnu')
    if mode == 'microsoft' and not mm.pret_pour_microsoft(desk):
        raise Stop('messagerie56120_mode_non_pret')
    from .config567 import save
    out = save(desk, {'values': {'mail.authentification': mode}, 'revision': _revision(desk, env)}, env)
    desk.audit('messagerie56120_mode', {'mode': mode})
    texte = ('La messagerie lit et envoie désormais par la connexion Microsoft, sans mot de passe.' if mode == 'microsoft' else
             'La messagerie utilise de nouveau le mot de passe enregistré.')
    return {'mode': mode, 'revision': out.get('revision'), 'message': texte}


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):]
    if not allowed(role, method, PREFIXE + route):
        raise Stop('route_inconnue' if route not in ROUTES_GET + ROUTES_POST else 'role_insuffisant')
    if method == 'GET':
        return _out(mm.etat(desk))
    from .web440 import check_post
    data = check_post(env, auth)
    if route == 'connexion':
        caps = [str(c) for c in (data.get('capacites') or []) if isinstance(c, str)][:2]
        mm.portees(caps or mm.capacites_reglees(desk.c) or ['lecture'])      # garde-fou avant toute écoute ou tout appel
        if ms.mode_pour(env) == 'pkce':
            ms._exiger_client(desk)
            mm._exiger_boite(desk)
            return _out(mm.demarrer_pkce(desk, owner, caps or mm.capacites_reglees(desk.c) or ['lecture'], mm.ecouter(desk)))
        return _out(mm.demarrer_appareil(desk, owner, caps or mm.capacites_reglees(desk.c) or ['lecture']))
    if route == 'appareil/sonder':
        return _out(mm.sonder_appareil(desk, data.get('flux')))
    if route == 'deconnecter':
        return _out(mm.deconnecter(desk))
    if route == 'tester/lecture':
        return _out(mm.tester_lecture(desk))
    if route == 'tester/envoi':
        return _out(mm.tester_envoi(desk))
    return _out(changer_mode(desk, env, str(data.get('mode') or '')))


# ------------------------------------------------------------------------------------------------ Paramètres › Connexions
def section_html(desk, prefix, owner, role, env=None):
    """Section « Messagerie Microsoft 365 / Outlook.com sans mot de passe » : avertissement, état réel, connexion, tests, choix du mode.
    Aucun appel réseau au rendu, aucune écriture."""
    titre = '<h2>Messagerie Microsoft 365 / Outlook.com sans mot de passe</h2>'
    if role != 'administrateur':
        return ('<section class="ax-card" id="messagerie56120">%s<p class="ax-muted">Réglage de la boîte du cabinet, réservé à l’administrateur.</p></section>'
                % titre)
    out = mm.etat(desk)
    bandeau = mm.avertissement_html(desk, prefix)
    intro = ('<p class="ax-muted">Pour une boîte hébergée chez Microsoft (Microsoft 365 ou Outlook.com) : AxiorHub lit (IMAP) et envoie (SMTP) par '
             'une connexion Microsoft, sans mot de passe. Les règles d’envoi ne changent pas : votre validation, aucun doublon, copie dans les '
             'éléments envoyés, envois différés.</p>')
    if not out['disponible']:
        return '<section class="ax-card" id="messagerie56120">%s%s%s<p class="ax-muted" role="status">%s</p></section>' % (
            titre, bandeau, intro, e(ms.MESSAGE_INDISPONIBLE))
    if not out['boite']:
        return '<section class="ax-card" id="messagerie56120">%s%s%s<p class="ax-alert" role="status">%s</p></section>' % (
            titre, bandeau, intro, e(mm.MESSAGES['messagerie56120_boite_absente']))
    c = out['connexion']
    if c['etat'] == 'active':
        caps = ', '.join(mm.LIBELLES[x] for x in c['capacites']) or '—'
        etat_html = ('<p class="s5636-ok" data-mm120-etat="active">Connecté : <strong>%s</strong></p><p class="ax-muted">Autorisations accordées par '
                     'Microsoft : %s.</p>') % (e(c['boite']), e(caps))
    elif c['etat'] == 'a_reconnecter':
        etat_html = '<p class="ax-alert" role="status" data-mm120-etat="a_reconnecter">À reconnecter : %s</p>' % e(mm.MESSAGES['messagerie56120_reconnexion_requise'])
    else:
        etat_html = '<p class="ax-muted" data-mm120-etat="absente">Boîte <strong>%s</strong> : non connectée à Microsoft.</p>' % e(out['boite'])
    reglees = out['capacites_reglees'] or ['lecture']
    cases = ''.join('<label class="e5636-switch"><input type="checkbox" name="capacites" value="%s"%s> %s</label>'
                    % (x, ' checked' if x in reglees or x in c['capacites'] else '', e(mm.LIBELLES[x])) for x in ('lecture', 'envoi'))
    mode = ms.mode_pour(env)
    aide_mode = ('Une page Microsoft s’ouvre dans ce navigateur ; le retour arrive sur ce poste.' if mode == 'pkce' else
                 'Un code s’affiche : saisissez-le sur microsoft.com/devicelogin depuis n’importe quel appareil (en secours ; la connexion depuis '
                 'un poste est préférable).')
    flux = ''
    if out['flux']:
        flux = ('<p class="m103-code" data-mm120-flux="%s" data-mm120-intervalle="%d">Code à saisir : <strong>%s</strong> sur <a href="%s" target="_blank" '
                'rel="noopener noreferrer">%s</a></p>') % (e(out['flux']['flux'], quote=True), int(out['flux']['intervalle']), e(out['flux']['code']),
                                                           e(out['flux']['adresse'], quote=True), e(out['flux']['adresse']))
    actif = out['authentification'] == 'microsoft'
    choix = ('<p data-mm120-mode="%s">Authentification utilisée : <strong>%s</strong></p>' % (
        out['authentification'], 'connexion Microsoft (sans mot de passe)' if actif else 'mot de passe'))
    if actif:
        choix += '<button type="button" class="ax-btn ghost" data-mm120="mode" data-mm120-valeur="mot_de_passe">Revenir au mot de passe</button>'
    elif mm.pret_pour_microsoft(desk):
        choix += '<button type="button" class="ax-btn" data-mm120="mode" data-mm120-valeur="microsoft">Utiliser la connexion Microsoft pour la messagerie</button>'
    tests = ''
    if c['etat'] == 'active':
        tests = ('<div class="ax-actions"><button type="button" class="ax-btn ghost" data-mm120="tester/lecture">Tester la lecture</button>'
                 '<button type="button" class="ax-btn ghost" data-mm120="tester/envoi">Tester l’envoi</button></div>'
                 '<p class="ax-muted">Le test d’envoi se connecte et s’authentifie seulement : aucun message n’est envoyé.</p>')
    admin = ('<details class="mm120-admin"><summary>Texte à transmettre à l’administrateur Microsoft 365</summary><textarea readonly rows="12" '
             'class="mm120-texte" aria-label="Texte à transmettre à l’administrateur Microsoft 365">%s</textarea></details>') % e(mm.texte_administrateur(desk.c))
    corps = ('%s%s<form class="mm120-connexion" data-mm120="connexion"><fieldset><legend>Autorisations demandées pour la boîte %s</legend>%s</fieldset>'
             '<p class="ax-muted">%s</p><div class="ax-actions"><button type="submit" class="ax-btn">%s</button>%s</div></form>'
             '<div class="mm120-retour" role="status" aria-live="polite">%s</div>%s%s%s') % (
        intro, etat_html, e(out['boite']), cases, e(aide_mode),
        'Se connecter avec Microsoft pour la messagerie' if c['etat'] != 'active' else 'Reconnecter avec Microsoft',
        '<button type="button" class="ax-btn ghost" data-mm120="deconnecter">Déconnecter</button>' if c['etat'] in ('active', 'a_reconnecter') else '',
        flux, tests, choix, '' if bandeau else admin)
    return ('<section class="ax-card" id="messagerie56120">%s%s%s<script defer src="%s"></script></section>'
            % (titre, bandeau, corps, e(prefix + '/static/v56120-messagerie.js', quote=True)))

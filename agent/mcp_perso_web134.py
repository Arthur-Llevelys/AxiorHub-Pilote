"""5.6.134 (lot MCP) : écran « Mes connecteurs » et ses gestes. Chaque geste relit la personne, son rôle et la fiche côté serveur ; une clé
reçue n'est jamais renvoyée ; un texte venu d'un service est échappé, borné et marqué comme tel."""

from . import mcp_compte134 as C, mcp_demande134 as D, mcp_perso134 as P
from .common import Stop
from .conduite_web134 import _nom, _out, e

PREFIXE = 'm56134/mcp/'
GESTES = ('lire-configuration', 'ajouter', 'modifier', 'essayer', 'outils', 'activer', 'retirer', 'proposer', 'reglage', 'decider', 'compte/preparer', 'compte/demarrer',
          'demande/repondre', 'demande/cle')
RESERVES = ('proposer', 'reglage')
LECTURES = ('etat', 'compte/retour')
TITRE = 'Mes connecteurs'
STATUTS = {'role_insuffisant': '403 Forbidden', 'connecteur134_ferme': '403 Forbidden', 'connecteur134_confrere': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden',
           'connecteur134_absent': '404 Not Found', 'demande134_absente': '404 Not Found', 'route_inconnue': '404 Not Found', 'envoi134_depasse': '409 Conflict',
           'outils134_change': '409 Conflict', 'demande134_finie': '409 Conflict'}


def message(code):
    return {'route_inconnue': 'Action inconnue.', 'origine_ou_csrf_refuse': 'Votre session a changé. Rechargez la page.'}.get(str(code).split(':')[0]) or D.message(code)


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if role not in P.ROLES:
        return False
    return route in LECTURES if method == 'GET' else method == 'POST' and route in GESTES and (route not in RESERVES or role == 'administrateur')


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post
    from .web567 import actor
    route = str(name or '')[len(PREFIXE):].split('?', 1)[0]
    try:
        acteur = actor(env)
        if route not in GESTES + LECTURES or (method == 'GET') != (route in LECTURES):
            raise Stop('route_inconnue')
        if not allowed(acteur[1], method, PREFIXE + route):
            raise Stop('role_insuffisant')
        if route == 'compte/retour':
            return retour(env, desk, prefix, acteur, args)
        if route == 'etat':
            P._membre(desk, acteur)
            fil = str(args.get('fil') or '')[:80]
            return _out({'envois': P.envois(desk, acteur, fil), 'demandes': D.etat(desk, acteur, fil)})
        return _out(geste(env, desk, auth, acteur, route, check_post(env, auth)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


def _oui(v):
    return v is True or str(v) in ('1', 'true', 'oui')


def _essai(desk, acteur, ident, debut=''):
    """Essai juste après l'ajout ou la correction : un échec est dit, la fiche reste."""
    f = P.lire(desk, acteur, ident, True)
    if f['etat'] == 'cle_attendue':
        return {'id': ident, 'message': debut + 'Enregistrez maintenant sa clé.'}
    if f['etat'] == 'compte_attendu':
        return {'id': ident, 'message': debut + 'Connectez maintenant votre compte.'}
    try:
        f = P.essayer(desk, acteur, ident)
    except Stop as ex:
        return {'id': ident, 'echec': True, 'message': debut + 'L’essai n’a pas réussi. ' + message(ex)}
    return {'id': ident, 'message': debut + 'Connexion réussie : %d outil(s). Choisissez ceux que vous permettez.' % len(f['outils'])}


def geste(env, desk, auth, acteur, route, data):
    ident = str(data.get('id') or '')
    if route == 'lire-configuration':
        P._peut_ajouter(desk, acteur)
        lu = P.lire_configuration(data.get('configuration'))
        dit = ['Configuration lue.'] + (['La clé est reprise sans être affichée.'] if lu['cle'] else []) + (['Seul le premier serveur est repris.'] if lu['autres'] else [])
        return {**{k: lu[k] for k in ('nom', 'url', 'acces', 'entete')}, 'cle': bool(lu['cle']), 'message': ' '.join(dit)}
    if route == 'ajouter':
        champs = {k: str(data.get(k) or '') for k in ('nom', 'url', 'acces', 'entete', 'cle', 'configuration')}
        return _essai(desk, acteur, P.ajouter(desk, acteur, champs), 'Connecteur ajouté. ')
    if route == 'modifier':
        champs = {k: str(data[k]) for k in ('nom', 'url', 'acces', 'entete', 'cle') if k in data}
        P.modifier(desk, acteur, ident, champs)
        return _essai(desk, acteur, ident, 'Modification enregistrée. ')
    if route == 'essayer':
        f = P.essayer(desk, acteur, ident)
        return {'message': 'Connexion réussie : %d outil(s). %s' % (len(f['outils']), 'Relisez les outils suspendus.' if f['etat'] == 'suspendu' else 'Vérifiez les outils permis.')}
    if route == 'outils':
        n = P.choisir(desk, acteur, ident, data.get('permis'))
        return {'message': '%d outil(s) permis. Le connecteur est prêt.' % n if n else 'Aucun outil permis : le connecteur ne sert pas.'}
    if route == 'activer':
        P.activer(desk, acteur, ident, _oui(data.get('oui')))
        return {'message': 'Connecteur activé.' if _oui(data.get('oui')) else 'Connecteur désactivé.'}
    if route == 'retirer':
        P.retirer(desk, acteur, ident)
        return {'message': 'Connecteur retiré. Sa clé est effacée d’AxiorHub.'}
    if route == 'proposer':
        P.proposer(desk, acteur, ident, _oui(data.get('oui')))
        return {'message': 'Connecteur proposé à tout le cabinet.' if _oui(data.get('oui')) else 'Connecteur repris : vous seul l’utilisez.'}
    if route == 'reglage':
        P.regler(desk, acteur, _oui(data.get('oui')))
        return {'message': 'Chacun peut ajouter ses connecteurs.' if _oui(data.get('oui')) else 'Seuls les administrateurs ajoutent des connecteurs.'}
    if route == 'decider':
        return P.decider(desk, acteur, ident, str(data.get('choix') or ''), data.get('vue'), data.get('textes') if isinstance(data.get('textes'), dict) else {})
    if route == 'compte/preparer':
        return C.preparer(desk, acteur, ident)
    if route == 'compte/demarrer':
        from .oauth_mcp5697 import marqueur_session
        from .office440 import public_base
        return C.demarrer(desk, acteur, marqueur_session(env), ident, data.get('site'), public_base(desk, auth))
    if route == 'demande/repondre':
        return D.repondre(desk, acteur, ident, str(data.get('choix') or ''))
    return D.coller_cle(desk, acteur, ident, data.get('cle'))


def retour(env, desk, prefix, acteur, args):
    """Retour du service après la connexion au compte ; ni code ni jeton dans l'adresse suivante."""
    from .oauth_mcp5697 import marqueur_session
    try:
        ident = C.terminer(desk, acteur, marqueur_session(env), args)
        suite = 'compte=ok#c-' + ident
        try:
            P.essayer(desk, acteur, ident, P.lire(desk, acteur, ident, True)['origine'] == 'discussion')
        except Stop:
            pass                                   # l'échec est noté sur la fiche
    except Stop as ex:
        suite = 'compte=' + str(ex).split(':')[0][:40]
    return {'status': '303 See Other', 'kind': 'text/plain; charset=utf-8', 'body': b'', 'headers': [('Location', prefix + P.PAGE + '?' + suite), ('Cache-Control', 'no-store')]}


# ------------------------------------------------------------------------------------------------ rendu
def _form(route, bouton, champs, corps='', confirmer='', ghost=False):
    return '<form class="m134-form" data-m134="%s"%s>%s%s<button class="ax-btn%s" type="submit">%s</button></form>' % (
        route, ' data-confirm="%s"' % e(confirmer) if confirmer else '', ''.join('<input type="hidden" name="%s" value="%s">' % (e(k), e(v)) for k, v in champs.items()),
        corps, ' ghost' if ghost else '', e(bouton))


def _acces(choisi):
    return '<label>Façon de se connecter <select name="acces">%s</select></label>' % ''.join(
        '<option value="%s"%s>%s</option>' % (k, ' selected' if k == choisi else '', e(v)) for k, v in P.ACCES.items())


def _champ_cle(texte='Clé'):
    return '<label data-m134-cle>%s <input type="password" name="cle" autocomplete="new-password" spellcheck="false" maxlength="4096"></label>' % e(texte)


def _entete(valeur=''):
    return ('<details data-m134-cle><summary>Le service demande un en-tête particulier</summary><label>Nom de l’en-tête (laissez vide si vous ne savez pas) '
            '<input name="entete" maxlength="60" autocomplete="off" value="%s"></label></details>') % e(valeur)


def _outils(f, modifiable):
    if not f['outils']:
        return ''
    lignes = ''
    for i, o in enumerate(f['outils']):
        coche = o['permis'] or (modifiable and f['etat'] == 'a_choisir' and o['niveau'] == 'lire' and not f['actif'])
        etat = ('<strong class="m134-alerte">N’existe plus chez le fournisseur</strong>' if o.get('absent') else '<strong class="m134-alerte">A changé : suspendu, à relire</strong>'
                if o.get('suspendu') else '<strong>Nouveau</strong>' if o.get('neuf') else '')
        case = '<input type="checkbox" name="permis" value="%s" data-empreinte="%s" id="o-%s-%d"%s>' % (
            e(o['nom']), e(o['empreinte']), f['id'], i, ' checked' if coche else '') if modifiable and not o.get('absent') else ''
        lignes += '<li>%s<div><label for="o-%s-%d">%s</label> <span class="m134-niveau m134-%s">%s</span> %s<p class="ax-muted">%s</p></div></li>' % (
            case, f['id'], i, _nom(o['titre']), o['niveau'], P.NIVEAUX[o['niveau']], etat, _nom(o['description']) if o['description'] else 'Le service ne dit pas ce que fait cet outil.')
    liste = '<ul class="m134-outils">%s</ul>' % lignes
    aide = ('<p class="ax-muted">Lire : consulte seulement. Préparer : crée un projet. Agir : peut modifier ou envoyer. '
            'Préparer et Agir demandent votre confirmation à chaque fois. Les descriptions viennent du service.</p>')
    if not modifiable:
        return '<details class="m134-volet"><summary>Outils</summary>%s</details>' % (aide + liste)
    ouvert = ' open' if f['etat'] in ('a_choisir', 'suspendu') else ''
    return '<details class="m134-volet"%s><summary>Outils : %d permis sur %d</summary>%s</details>' % (
        ouvert, sum(1 for o in f['outils'] if o['permis']), len(f['outils']), aide + _form('outils', 'Permettre les outils cochés', {'id': f['id']}, liste))


def _carte(f, acteur, sien, libre):
    tete = '<h3>%s <span class="m134-etat">%s</span></h3><p class="ax-muted">%s · %s</p>' % (
        _nom(f['nom']), e(P.ETATS.get(f['etat'], '') if f['actif'] or f['etat'] != 'pret' else 'Désactivé'), _nom(f['hote']), e(P.ACCES[f['acces']]))
    if not sien:
        return '<section class="ax-card m134-carte" id="c-%s">%s<p>Proposé par votre administrateur.</p>%s</section>' % (f['id'], tete, _outils(f, False))
    if f['portee'] == 'cabinet':
        tete += '<p><strong>Proposé à tout le cabinet.</strong></p>'
    if f['etat'] == 'panne' and f['motif']:
        tete += '<p class="m134-alerte">%s</p>' % e(message(f['motif']))
    if f['etat'] == 'suspendu':
        tete += '<p class="m134-alerte">Le service a changé un outil. Relisez la liste, puis permettez de nouveau les outils utiles.</p>'
    if not libre:
        return '<section class="ax-card m134-carte" id="c-%s">%s<div class="m134-gestes">%s</div></section>' % (f['id'], tete, _retirer(f))
    corps = ''
    if f['etat'] == 'cle_attendue':
        corps += _form('modifier', 'Enregistrer la clé', {'id': f['id']}, _champ_cle('Clé du service'))
    if f['acces'] == 'compte':
        corps += '<button class="ax-btn%s" type="button" data-m134-compte="%s">%s</button>' % (
            '' if f['etat'] == 'compte_attendu' else ' ghost', f['id'], 'Connecter mon compte' if f['etat'] == 'compte_attendu' else 'Connecter de nouveau mon compte')
    if f['etat'] not in ('cle_attendue', 'compte_attendu'):
        corps += _form('essayer', 'Essayer', {'id': f['id']}, ghost=f['etat'] not in ('a_essayer', 'panne'))
    permis = any(o['permis'] for o in f['outils'])
    if f['actif']:
        corps += _form('activer', 'Désactiver', {'id': f['id'], 'oui': '0'}, ghost=True)
    elif permis:
        corps += _form('activer', 'Activer', {'id': f['id'], 'oui': '1'})
    if acteur[1] == 'administrateur' and f['acces'] != 'compte':
        if f['portee'] == 'cabinet':
            corps += _form('proposer', 'Ne plus proposer au cabinet', {'id': f['id'], 'oui': '0'}, ghost=True)
        elif f['actif'] and permis:
            corps += _form('proposer', 'Proposer à tout le cabinet', {'id': f['id'], 'oui': '1'}, ghost=True, confirmer=(
                'Proposer ce connecteur à tout le cabinet ? Votre clé servira pour tous, sans être montrée. Chacun confirmera son premier envoi.'))
    corps += _retirer(f)
    exemple = '<p>Dans une discussion, écrivez par exemple : « avec le connecteur %s, cherche… ».</p>' % _nom(f['nom']) if f['actif'] and permis else ''
    modif = '<details class="m134-volet"><summary>Modifier</summary>%s</details>' % _form(
        'modifier', 'Enregistrer', {'id': f['id']}, '<label>Nom <input name="nom" required maxlength="60" value="%s"></label><label>Adresse du serveur <input name="url" type="url" required '
        'maxlength="500" spellcheck="false" value="%s"></label>%s%s%s<p class="ax-muted">Une nouvelle adresse efface la clé enregistrée.</p>' % (
            e(f['nom']), e(f['url']), _acces(f['acces']), _champ_cle('Remplacer la clé (facultatif)'), _entete(f['entete'])))
    return '<section class="ax-card m134-carte" id="c-%s">%s%s%s<div class="m134-gestes">%s</div>%s</section>' % (f['id'], tete, exemple, _outils(f, True), corps, modif)


def _retirer(f):
    return _form('retirer', 'Retirer', {'id': f['id']}, ghost=True, confirmer='Retirer ce connecteur ? Sa clé sera effacée d’AxiorHub. Pensez à la supprimer aussi chez le fournisseur.')


def _ajout(ouvert):
    return ('<details class="ax-card m134-volet"%s id="ajouter"><summary><h2>Ajouter un connecteur</h2></summary>'
            '<p>Le fournisseur du service vous donne l’adresse de son serveur « MCP ». Elle commence par https://.</p>%s</details>') % (
        ' open' if ouvert else '',
        _form('ajouter', 'Ajouter et essayer', {}, (
            '<details><summary>Coller une configuration toute prête</summary><label>Configuration (texte qui contient « mcpServers ») <textarea name="configuration" rows="6" spellcheck="false" '
            'data-dictation-ready="1"></textarea></label><button class="ax-btn ghost" type="button" data-m134-lire>Remplir les champs</button></details>'
            '<label>Nom <input name="nom" maxlength="60" autocomplete="off"></label>'
            '<label>Adresse du serveur <input name="url" type="url" maxlength="500" spellcheck="false" placeholder="https://" autocomplete="off"></label>%s%s%s'
            '<p class="ax-muted">Votre clé est chiffrée sur AxiorHub. Elle ne sera plus jamais affichée.</p>') % (_acces('aucune'), _champ_cle(), _entete())))


def page_html(desk, prefix, acteur, args=None):
    P._membre(desk, acteur)
    admin, libre = acteur[1] == 'administrateur', acteur[1] == 'administrateur' or P.ajout_libre(desk)
    fiches = P.liste(desk, acteur)
    miens, autres = [f for f in fiches if f['owner'] == acteur[0]], [f for f in fiches if f['owner'] != acteur[0]]
    etat = str((args or {}).get('compte') or '')
    avis = ('<p class="ax-alert" role="status">%s</p>' % e('Votre compte est connecté.' if etat == 'ok' else message(etat))) if etat else ''
    out = ('<div class="m134-tete"><h1>%s</h1><p>Un connecteur relie vos discussions à un service extérieur : base juridique, agenda, outil métier. '
           'Il sert seulement quand vous le demandez.</p></div>%s<div data-m134-suivi hidden></div>') % (TITRE, avis)
    if not libre:
        out += '<p class="ax-alert">%s Vos connecteurs déjà ajoutés ne servent plus.</p>' % e(message('connecteur134_ferme'))
    if miens:
        out += ''.join(_carte(f, acteur, True, libre) for f in miens)
    elif libre:
        out += '<p class="ax-muted">Vous n’avez encore ajouté aucun connecteur.</p>'
    if libre:
        out += _ajout(not miens) + ('<section class="ax-card"><h2>Le demander dans une discussion</h2><p>Écrivez à l’assistant : « ajoute le connecteur MCP de » suivi du nom du service. '
                                    'Il cherche la page officielle dans le navigateur de votre poste et vous la montre avant tout ajout.</p></section>')
    if autres:
        out += '<h2>Connecteurs du cabinet</h2>' + ''.join(_carte(f, acteur, False, libre) for f in autres)
    out += '<p class="ax-muted">Ce qui part : votre question seulement, noms et montants masqués. Le texte exact vous est montré avant le premier envoi. Un dossier réservé ou exclu ne sort jamais.</p>'
    if admin:
        ouvert = P.ajout_libre(desk)
        out += '<section class="ax-card"><h2>Réglage du cabinet</h2><p>%s</p>%s</section>' % (
            'Chacun peut ajouter ses connecteurs.' if ouvert else 'Seuls les administrateurs ajoutent des connecteurs.',
            _form('reglage', 'Réserver l’ajout aux administrateurs' if ouvert else 'Permettre à chacun d’ajouter ses connecteurs', {'oui': '0' if ouvert else '1'}, ghost=True, confirmer=(
                'Réserver l’ajout aux administrateurs ? Les connecteurs déjà ajoutés par les autres personnes ne serviront plus.' if ouvert else '')))
    return out


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    acteur, desk = actor(env), Desk(cfg)
    try:
        try:
            corps = page_html(desk, prefix, acteur, args)
        except Stop as ex:
            corps = '<h1>%s</h1><p class="ax-alert">%s</p>' % (TITRE, e(message(ex)))
    finally:
        desk.db.close()
    out = page_out(shell(TITRE, '<div class="m134">%s</div>' % corps, prefix, auth['csrf'], P.PAGE))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out

"""5.6.134 (lot EQ) : écran « Mon équipe » — le tableau des agents, une ligne par agent — et les gestes de son propriétaire.

Une équipe est privée : toute lecture et toute écriture portent le compte de la requête. Le tableau est enregistré en une fois, avec la version affichée : une équipe changée
ailleurs n'est pas écrasée. L'annonce (qui passera, avec quelle IA, combien d'appels) est la même ici et dans la discussion."""
from html import escape
import json
from urllib.parse import quote

from . import equipe134 as Q, equipe_choix134 as C, equipe_maj134 as Y, equipes_pretes134 as P
from .common import Stop

PAGE = '/mon-equipe'
PREFIXE = 'm56134/equipe/'
ROLES = ('administrateur', 'avocat', 'assistant')
GESTES = ('preparer', 'suspendre', 'reprendre', 'annuler', 'remplacer', 'accepter', 'refuser', 'seule', 'autonomie', 'actualiser', 'enregistrer', 'nouvelle', 'copier', 'defaut', 'retirer', 'origine', 'proposer', 'phrase')
STATUTS = {'equipe134_conflit': '409 Conflict', 'equipe134_introuvable': '404 Not Found', 'equipe134_route': '404 Not Found', 'dossier_introuvable_ou_non_accessible': '404 Not Found',
           'equipe134_travail_absent': '404 Not Found', 'equipe134_arret_en_cours': '409 Conflict', 'equipe134_remplacement': '409 Conflict', 'equipe134_offre': '409 Conflict', 'equipe134_maj_absente': '404 Not Found', 'equipe134_maj_en_cours': '409 Conflict', 'equipe134_role': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}
TITRE = 'Mon équipe'


def e(v, quote=True):   # noqa: A002
    return escape(str(v if v is not None else ''), quote=quote)


def _nom(v):
    """Texte écrit par la personne : jamais traduit."""
    return '<span translate="no">%s</span>' % e(v)


def message(code):
    propres = {'origine_ou_csrf_refuse': 'Votre session a changé. Rechargez la page.', 'dossier_introuvable_ou_non_accessible': 'Ce dossier est introuvable.',
               'dossier_requis': Q.MESSAGES['equipe134_dossier']}
    return propres.get(code) or Q.message(code) or 'Action impossible. Rechargez la page et recommencez.'


# ------------------------------------------------------------------------------------------------ le tableau
def _options_ia(agent, ias, cabinet):
    choisie, out, groupes = agent['ia'], ['<option value="">%s</option>' % e(cabinet)], {}
    for connexion, modele, libelle, acces in ias:
        groupes.setdefault('IA externes' if acces == 'externe' else 'IA sur place', []).append(({'connexion': connexion, 'modele': modele}, libelle))
    if choisie and choisie not in [x for g in groupes.values() for x, _ in g]:
        out.append('<option value="%s" selected>%s — ne répond pas pour le moment</option>' % (e(json.dumps(choisie, ensure_ascii=False)), e(choisie['modele'])))
    for nom in ('IA sur place', 'IA externes'):
        if groupes.get(nom):
            out.append('<optgroup label="%s">%s</optgroup>' % (nom, ''.join('<option translate="no" value="%s"%s>%s</option>' % (
                e(json.dumps(x, ensure_ascii=False)), ' selected' if x == choisie else '', e(lib)) for x, lib in groupes[nom])))
    return ''.join(out)


def ligne_html(a, ias, cabinet, outils):
    r, coche = Q.ROLES[a['role']], lambda v: ' checked' if v else ''
    if a['role'] == 'forme':
        consulte = '<p class="ax-muted">Le projet seulement</p>'
    else:
        cases = ('droit',) if a['role'] == 'citations' else tuple(Q.CONSULTE)
        consulte = '<fieldset class="eq134-cases"><legend class="sr-only">Peut consulter</legend>%s</fieldset>' % ''.join(
            '<label><input type="checkbox" data-eq134-consulte value="%s"%s> %s</label>' % (c, coche(c in a['consulte']), Q.CONSULTE[c]) for c in cases)
    if r['outils']:
        consulte += ('<details class="eq134-outils"><summary>Outils : <span data-eq134-nb-outils>%d</span></summary><p class="ax-muted">L’agent lit et prépare. Il n’envoie rien.</p>'
                     '<fieldset class="eq134-cases"><legend class="sr-only">Outils</legend>%s</fieldset></details>') % (
            len(a['outils']), ''.join('<label><input type="checkbox" data-eq134-outil value="%s"%s> %s</label>' % (e(o['nom']), coche(o['nom'] in a['outils']), e(o['titre'])) for o in outils))
    consigne = ('<details class="eq134-consigne"%s><summary>Consigne personnelle</summary><textarea data-no-dictation data-eq134-champ="consigne" rows="4" maxlength="%d" aria-label="Consigne personnelle" '
                'placeholder="Exemple : cite toujours la page de la pièce." translate="no">%s</textarea></details>') % (
        ' open' if a['role'] == 'libre' else '', Q.MAX_CONSIGNE, e(a['consigne'])) if r.get('consigne', True) else ''
    return ('<tr role="row" data-eq134-agent data-cle="%(cle)s" data-role="%(role)s"%(avant)s>'
            '<td role="cell" class="eq134-ordre" data-titre="Ordre"><span class="eq134-rang" data-eq134-rang aria-hidden="true"></span>'
            '<button type="button" class="ax-btn ghost" data-eq134-geste="monter" aria-label="Monter" title="Monter">↑</button>'
            '<button type="button" class="ax-btn ghost" data-eq134-geste="descendre" aria-label="Descendre" title="Descendre">↓</button></td>'
            '<td role="cell" class="eq134-actif" data-titre="Actif"><input type="checkbox" data-eq134-champ="actif" aria-label="Actif"%(actif)s></td>'
            '<td role="cell" class="eq134-qui" data-titre="Agent"><input data-eq134-champ="nom" maxlength="60" required aria-label="Nom de l’agent" value="%(nom)s">'
            '<textarea data-no-dictation data-eq134-champ="mission" rows="2" maxlength="200" aria-label="Rôle en une phrase">%(mission)s</textarea><p class="ax-muted eq134-genre">%(genre)s</p>%(consigne)s</td>'
            '<td role="cell" data-titre="IA"><select data-eq134-champ="ia" aria-label="IA de cet agent">%(ias)s</select></td>'
            '<td role="cell" data-titre="Peut consulter">%(consulte)s</td>'
            '<td role="cell" data-titre="Effort"><select data-eq134-champ="effort" aria-label="Effort">%(efforts)s</select></td>'
            '<td role="cell" class="eq134-gestes" data-titre="Gestes"><button type="button" class="ax-btn ghost" data-eq134-geste="dupliquer">Dupliquer</button>'
            '<button type="button" class="ax-btn ghost" data-eq134-geste="retirer">Retirer</button></td></tr>') % {
        'cle': e(a['cle']), 'role': e(a['role']), 'actif': coche(a['actif']), 'nom': e(a['nom']), 'mission': e(a['mission']), 'consigne': consigne, 'consulte': consulte,
        'avant': ' data-avant="1"' if r['phase'] == 'avant' else '',
        'genre': {'avant': 'Travaille avant le Rédacteur', 'apres': 'Travaille après le Rédacteur', 'redaction': 'Rend le document', 'deux': 'Travaille avant ou après le Rédacteur'}[r['phase']],
        'ias': _options_ia(a, ias, cabinet), 'efforts': ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == a['effort'] else '', v) for k, v in Q.EFFORTS.items())}


def _choix(desk, owner, role):
    """(IA permises, remarques, libellé de l'IA du cabinet, outils permis à ce compte)."""
    from . import outils56121 as ot
    from .forcages56119 import refus_role, reglage, message as motif
    from .model import routed_config
    ctx = ot.Contexte(desk, owner, role, 'agent')
    refus = refus_role(reglage(desk.c), role)
    ias, notes = ([], [motif(refus)]) if refus else Q.ias(desk)
    try:
        cabinet = 'Celle du cabinet : %s' % Q.nom_ia(routed_config(desk.c, 'assistant'))
    except Stop:
        cabinet = 'Celle du cabinet'
    return ias, notes, cabinet, [o for o in ot.outils_agent() if ot.permis(ctx, o)]


def _prevu(desk, owner, role, ident):
    try:
        return Q.phrase_annonce(Q.annonce(desk, owner, role, '', ident=ident))
    except Stop as ex:
        return message(str(ex).split(':')[0])


def _autonomie(choix):
    return ('<fieldset class="eq134-autonomie" data-eq134-autonomie><legend>Quand travailler en équipe ?</legend>%s<p role="status" aria-live="polite"></p></fieldset>' % ''.join(
        '<label><input type="radio" name="eq134-autonomie" value="%s"%s><span><strong>%s</strong><small class="ax-muted">%s</small></span></label>' % (k, ' checked' if k == choix else '', e(v), e(C.AIDES[k]))
        for k, v in C.CHOIX.items()))


def page_html(desk, prefix, args, owner, role):
    toutes = Q.equipes(desk, owner)
    eq = next((x for x in toutes if x['id'] and x['id'] == str(args.get('equipe') or '')), toutes[0])
    ias, notes, cabinet, outils = _choix(desk, owner, role)
    ligne = lambda a: ligne_html(a, ias, cabinet, outils)      # noqa: E731
    onglets = ''.join('<li><a href="%s"%s>%s%s</a></li>' % (e('%s%s?equipe=%s' % (prefix, PAGE, quote(x['id']))), ' aria-current="page"' if x['id'] == eq['id'] else '', _nom(x['nom']),
                                                             ' <span class="ax-muted">(par défaut)</span>' if x['defaut'] else '') for x in toutes)
    bouton = lambda geste, texte, quoi='', demande='': ('<button type="button" class="ax-btn ghost" data-eq134-serveur="%s"%s%s>%s</button>' % (      # noqa: E731
        geste, ' data-valeur="%s"' % e(quoi) if quoi else '', ' data-demande="%s"' % e(demande) if demande else '', texte))
    gestes = ''
    if eq['id'] and not eq['defaut']:
        gestes += bouton('defaut', 'Choisir par défaut')
    gestes += bouton('origine', 'Remettre l’équipe d’origine', demande='Remettre les agents d’origine ? Vos réglages de cette équipe seront perdus.')
    if eq['id'] and role == 'administrateur':
        gestes += bouton('proposer', 'Ne plus proposer au cabinet', 'non') if eq['propose'] else bouton('proposer', 'Proposer au cabinet', 'oui')
    if eq['id'] and len(toutes) > 1:
        gestes += bouton('retirer', 'Supprimer cette équipe', demande='Supprimer cette équipe ? Vos discussions ne changent pas.')
    cabinet_ = ''.join('<li>%s — %s %s</li>' % (_nom(x['nom']), _nom(', '.join(a['nom'] for a in x['agents'] if a['actif'])),
                                                '<button type="button" class="ax-btn ghost" data-eq134-serveur="copier" data-equipe="%s">Copier dans mes équipes</button>' % e(x['id']))
                       for x in Q.proposees(desk, owner))
    pretes = ''.join('<li><strong>%s</strong> <span>%s</span><p class="ax-muted">%s</p><button type="button" class="ax-btn ghost" data-eq134-serveur="copier" data-equipe="%s">'
                     'Copier dans mes équipes</button></li>' % (e(x['nom']), e(x['usage']), ' '.join('<span>%s</span>' % e(a['nom']) for a in x['agents']), e(x['id'])) for x in P.toutes())
    modeles = ''.join('<template data-eq134-modele="%s">%s</template>' % (k, ligne({**Q.nouvel_agent(k), 'cle': ''})) for k in Q.ROLES)
    return ('<section class="eq134" data-eq134 data-api="%(api)s" data-page="%(page)s" data-equipe="%(id)s" data-version="%(version)d" aria-labelledby="eq134-titre">'
            '<h1 id="eq134-titre">Mon équipe</h1>'
            '<p>Composez votre équipe d’agents IA. Dans la discussion d’un dossier, cliquez sur « Confier à mon équipe ».</p>'
            '<p class="ax-muted">Les agents passent une fois chacun, de haut en bas. Le Rédacteur rend le document. Vous relisez toujours le résultat.</p>'
            '%(autonomie)s<div role="navigation" aria-label="Mes équipes"><ul class="eq134-equipes">%(onglets)s</ul></div>'
            '<form data-eq134-form novalidate autocomplete="off">'
            '<label class="eq134-nom">Nom de l’équipe <input data-eq134-nom maxlength="60" required value="%(nom)s"></label>'
            '<div class="eq134-cadre"><table role="table"><caption class="sr-only">Agents de l’équipe, dans l’ordre de passage</caption>'
            '<thead role="rowgroup"><tr role="row">%(tetes)s</tr></thead><tbody role="rowgroup" data-eq134-lignes>%(lignes)s</tbody></table></div>'
            '<div class="eq134-ajout"><label>Ajouter un agent <select data-eq134-role><option value="">Choisir…</option>%(roles)s</select></label></div>'
            '<details class="eq134-phrase"><summary>Créer un agent en une phrase</summary><label>Ce que l’agent doit faire <textarea data-eq134-phrase rows="2" maxlength="600" '
            'placeholder="Exemple : relève dans les pièces tout ce qui concerne le préavis"></textarea></label>'
            '<button type="button" class="ax-btn ghost" data-eq134-creer>Préparer cet agent</button></details>'
            '<p class="eq134-annonce" data-eq134-annonce>%(prevu)s</p>%(notes)s'
            '<div class="eq134-pied"><button type="submit" class="ax-btn ax-btn-primary">Enregistrer</button><p role="status" aria-live="polite" data-eq134-statut></p></div></form>'
            '<div class="eq134-autres">%(gestes)s</div>'
            '<details class="eq134-nouvelle"><summary>Créer une autre équipe</summary><label>Nom <input data-eq134-nouvelle maxlength="60"></label>'
            '<button type="button" class="ax-btn ghost" data-eq134-serveur="nouvelle">Créer l’équipe</button></details>%(cabinet)s'
            '<section class="eq134-pretes" aria-labelledby="eq134-pretes"><h2 id="eq134-pretes">Équipes prêtes à l’emploi</h2><p>AxiorHub choisit l’équipe qui convient au travail demandé. Vous pouvez en prendre une '
            'autre avant de confier. Pour en changer une, copiez-la.</p><ul>%(pretes)s</ul></section>%(modeles)s</section>') % {
        'autonomie': _autonomie(C.choix(desk, owner)), 'api': e(prefix + '/api440/' + PREFIXE), 'page': e(prefix + PAGE), 'id': e(eq['id']), 'version': eq['version'], 'nom': e(eq['nom']), 'onglets': onglets,
        'tetes': ''.join('<th role="columnheader" scope="col">%s</th>' % x for x in ('Ordre', 'Actif', 'Agent', 'IA', 'Peut consulter', 'Effort', 'Gestes')),
        'lignes': ''.join(ligne(a) for a in eq['agents']), 'roles': ''.join('<option value="%s">%s</option>' % (k, e(r['nom'])) for k, r in Q.ROLES.items()),
        'prevu': e(_prevu(desk, owner, role, eq['id'])), 'notes': ''.join('<p class="ax-muted">%s</p>' % e(x) for x in dict.fromkeys(notes)), 'gestes': gestes, 'modeles': modeles, 'pretes': pretes,
        'cabinet': '<section aria-labelledby="eq134-cabinet"><h2 id="eq134-cabinet">Équipes proposées par le cabinet</h2><ul>%s</ul></section>' % cabinet_ if cabinet_ else ''}


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        corps = page_html(desk, prefix, args, owner, role)
    finally:
        desk.db.close()
    out = page_out(shell(TITRE, corps, prefix, auth['csrf'], '/agents-ia', head=''))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out


# ------------------------------------------------------------------------------------------------ gestes
def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return role in ROLES and ((method == 'GET' and route in ('annonce', 'suivi')) or (method == 'POST' and route in GESTES and (route != 'proposer' or role == 'administrateur')))


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str), 'headers': [('Cache-Control', 'private, no-store')]}


def _dossier(desk, owner, role, prefix, args):
    """Le dossier, relu pour ce compte."""
    from . import outils56121 as ot
    from .claude5675 import _matter
    ctx = ot.Contexte(desk, owner, role, 'assistant', prefix=prefix)
    with ot.portee(ctx):
        return _matter(ctx, args.get('dossier'))['id']


def _travaux(desk, owner, matter):
    en_cours = Q.suivi(desk, owner, matter)
    return {'travaux': en_cours + C.offres(desk, owner, matter) + Y.a_mettre_a_jour(desk, owner, matter)}


def _annoncer(desk, owner, role, prefix, args, travail=''):
    """Avant de confier : l'équipe et son IA, pour ce dossier. Le dossier est relu pour ce compte."""
    mid = _dossier(desk, owner, role, prefix, args)
    x = Q.annonce(desk, owner, role, mid, ident=str(args.get('equipe') or ''), travail=travail)
    return {'id': x['id'] or Q.ORIGINELLE, 'nom': x['equipe'], 'auto': x['auto'], 'texte': Q.phrase_annonce(x), 'equipes': [{'id': y['id'] or Q.ORIGINELLE, 'nom': y['nom'], 'defaut': y['defaut'], 'usage': y.get('usage') or ''} for y in Q.equipes(desk, owner) + P.toutes()]}


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post
    from .web567 import actor
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0]
        if not allowed(role, method, PREFIXE + route):
            raise Stop('equipe134_role' if route == 'proposer' and method == 'POST' else 'equipe134_route')
        if route == 'annonce':
            return _out(_annoncer(desk, owner, role, prefix, args))
        if route == 'suivi':
            return _out(_travaux(desk, owner, _dossier(desk, owner, role, prefix, args)))
        data = check_post(env, auth)
        if route == 'preparer':                              # le travail demandé voyage dans le corps : jamais dans une adresse
            return _out(_annoncer(desk, owner, role, prefix, data, str(data.get('travail') or '')[:4000]))
        ident = str(data.get('id') or '')
        if route in ('suspendre', 'reprendre', 'annuler', 'remplacer', 'accepter', 'refuser', 'seule'):
            mid = _dossier(desk, owner, role, prefix, data)      # un dossier fermé depuis le lancement ne se conduit plus d'ici
            {'suspendre': Q.suspendre, 'reprendre': Q.reprendre, 'annuler': Q.annuler, 'remplacer': Q.remplacer, 'accepter': C.accepter, 'refuser': C.refuser, 'seule': C.seule}[route](desk, owner, ident)
            return _out(_travaux(desk, owner, mid))
        if route == 'actualiser':
            mid = _dossier(desk, owner, role, prefix, data)
            Y.lancer(desk, owner, mid, ident, data.get('precision'))
            return _out(_travaux(desk, owner, mid))
        if route == 'autonomie':
            C.choisir(desk, owner, str(data.get('valeur') or ''))
            return _out({'message': 'Choix enregistré.'})
        if route == 'phrase':
            a = Q.en_une_phrase(desk, owner, role, str(data.get('phrase') or ''))
            ias, _, cabinet, outils = _choix(desk, owner, role)
            return _out({'html': ligne_html(a, ias, cabinet, outils), 'message': 'Agent prêt. Relisez-le, puis enregistrez.'})
        if route == 'enregistrer':
            ident = Q.enregistrer(desk, owner, role, data)
            return _out({'id': ident, 'version': Q.equipe(desk, owner, ident)['version'], 'annonce': _prevu(desk, owner, role, ident), 'message': 'Équipe enregistrée.'})
        if route == 'nouvelle':
            ident = Q.creer(desk, owner, data.get('nom'))
        elif route == 'copier':
            ident = Q.copier(desk, owner, ident)
        elif route == 'defaut':
            Q.par_defaut(desk, owner, ident)
        elif route == 'retirer':
            Q.retirer(desk, owner, ident)
            ident = ''
        elif route == 'origine':
            Q.remettre_origine(desk, owner, ident)
        elif route == 'proposer':
            Q.proposer(desk, owner, role, ident, data.get('valeur') == 'oui')
        return _out({'id': ident, 'url': '%s%s%s' % (prefix, PAGE, '?equipe=' + quote(ident) if ident else '')})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _out({'error': code, 'message': message(code)}, STATUTS.get(code, '422 Unprocessable Entity'))


# ------------------------------------------------------------------------------------------------ discussion
def contributions_html(m, html):
    """La réponse, puis chaque contribution repliée. Tout ce qui vient d'une IA est échappé."""
    volets = ''.join('<details class="eq134-part"><summary>%s</summary>%s%s%s</details>' % (
        _nom(x['titre']), '<p>%s</p>' % e(x['motif']) if x['motif'] else '',
        '<ul>%s</ul>' % ''.join('<li translate="no">%s</li>' % e(y) for y in x['lignes']) if x['lignes'] else '',
        '<div class="eq134-texte" translate="no">%s</div>' % e(x['notes']) if x['notes'] else '') for x in m['equipe'])
    return (html or '<div class="eq134-texte">%s</div>' % e(m['contenu'])) + '<div class="eq134-parts"><p>Le travail de chaque agent :</p>%s%s</div>' % (volets, '<button type="button" class="ax-btn ghost" data-eq134-maj="%s">Mettre à jour ce travail</button>' % e(m['equipe_maj']) if m.get('equipe_maj') else '')


def bouton_html():
    """Près de l'envoi, dans le volet de l'assistant."""
    return ('<button type="button" id="ws-ai-equipe" class="v119-icone" data-eq134-confier aria-expanded="false" aria-label="Confier à mon équipe" title="Confier à mon équipe d’agents IA">'
            '<svg class="v119-ico" viewBox="0 0 24 24" aria-hidden="true" focusable="false" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round">'
            '<circle cx="9" cy="8" r="3.2"/><path d="M2.8 19.5c0-3.4 2.8-5.6 6.2-5.6s6.2 2.2 6.2 5.6"/><circle cx="17" cy="9" r="2.4"/><path d="M17.4 14.2c2.4.2 4 1.9 4 4.3"/></svg></button>')

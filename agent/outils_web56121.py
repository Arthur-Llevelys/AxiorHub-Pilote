"""5.6.121 (lots OT et AG) : page « Agents et outils de l'IA » (``/agents-ia``) et routes ``/api440/m56121/outils/…``.

- Instruction en plusieurs étapes (OT3) : plan proposé et affiché (niveau de chaque outil), exécution étape par étape (lectures, puis
  préparations, puis propositions), « Arrêter » entre deux étapes, plafond d'appels.
- Propositions à valider (OT2) : « Confirmer » (clic de l'avocat ; avocat ou administrateur ayant le droit), « Écarter », « Marquer comme relu ».
- Galerie « Agents prêts à l'emploi », « Décrivez ce que l'agent doit faire », fiche corrigeable, « Essayer maintenant », enregistrement (lot AG).
- Catalogue des outils par niveau et journal des appels.
Rôles : lecture et plan pour les trois rôles (outils filtrés par les droits) ; confirmer, créer ou modifier un agent : avocat et administrateur.
CSRF et ``no-store`` sur toutes les routes ; refus lisibles (tables ``MESSAGES``).
"""
from html import escape as e
import json

from . import agents56121 as ag, assistant56121 as asst, outils56121 as ot
from .common import Stop

PAGE = '/agents-ia'
PREFIXE = 'm56121/outils/'
LECTURES = ('catalogue', 'plan', 'propositions', 'journal', 'galerie', 'agent')
ECRITURES = ('planifier', 'etape', 'arreter', 'confirmer', 'ecarter', 'relu', 'fiche', 'galerie/utiliser', 'essayer', 'enregistrer', 'modifier')
AVOCAT = ('confirmer', 'fiche', 'galerie/utiliser', 'essayer', 'enregistrer', 'modifier')
ROLES = ('administrateur', 'avocat', 'assistant')


def allowed(role, method, api_):
    reste = str(api_ or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE) or role not in ROLES:
        return False
    action = reste[len(PREFIXE):].strip('/')
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    if method != 'POST' or action not in ECRITURES:
        return False
    return role in ('avocat', 'administrateur') if action in AVOCAT else True


def _message(code):
    if code.startswith('ag56121_'):
        return ag.message(code)
    if code.startswith('ot56121_'):
        return ot.message(code)
    from .erreurs5634 import explain
    return explain(code) or code


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
        if action not in LECTURES + ECRITURES:
            raise Stop('ot56121_route')
        if not allowed(role, method, name):
            raise Stop('ot56121_role')
        ctx = ot.Contexte(desk, owner, role, 'assistant', prefix=prefix, auth=auth)
        if method in ('GET', 'HEAD'):
            if action == 'catalogue':
                return out({'outils': [ot.public(o) for o in ot.catalogue(ctx)]})
            if action == 'plan':
                return out(asst.plan(desk, owner, role, str(args.get('id') or '')))
            if action == 'propositions':
                return out({'propositions': ot.propositions(desk, owner, role)})
            if action == 'journal':
                return out({'appels': ot.journal(desk, owner, role, 30)})
            if action == 'agent':
                return out(ag.fiche_de(desk, owner, role, str(args.get('id') or '')))
            return out({'galerie': ag.galerie()})
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 40000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        if action == 'planifier':
            return out(asst.planifier(desk, owner, role, data.get('instruction'), data.get('dossier') or '', prefix, auth))
        if action == 'etape':
            return out(asst.etape(desk, owner, role, str(data.get('plan') or ''), prefix, auth))
        if action == 'arreter':
            return out(asst.arreter(desk, owner, role, str(data.get('plan') or '')))
        if action == 'confirmer':
            if data.get('clic') is not True:   # geste de l'avocat sur le bouton (jamais un appel de modèle ou d'agent)
                raise Stop('ot56121_proposition_role')
            return out(ot.confirmer(desk, owner, role, str(data.get('proposition') or ''), prefix))
        if action == 'ecarter':
            return out(ot.ecarter(desk, owner, role, str(data.get('proposition') or '')))
        if action == 'relu':
            return out(ot.relue(desk, owner, role, str(data.get('proposition') or '')))
        if action == 'fiche':
            return out(ag.proposer_fiche(desk, owner, role, data.get('phrase')))
        if action == 'galerie/utiliser':
            return out(ag.depuis_galerie(data.get('id')))
        if action == 'essayer':
            return out(ag.essayer(desk, owner, role, data.get('fiche') or {}, str(data.get('dossier') or ''), prefix=prefix, auth=auth))
        if action == 'enregistrer':
            return out(ag.enregistrer(desk, owner, role, data.get('fiche') or {}, data.get('activer') is not False, str(data.get('cle') or '')))
        return out(ag.modifier(desk, owner, role, str(data.get('id') or ''), data.get('fiche') or {}, data.get('version') or 0))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'ot56121_role': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden', 'ag56121_role': '403 Forbidden', 'ot56121_proposition_role': '403 Forbidden',
                  'ot56121_route': '404 Not Found', 'ot56121_plan_absent': '404 Not Found', 'ot56121_proposition_absente': '404 Not Found',
                  'routine_absente': '404 Not Found', 'ag56121_agent_absent': '404 Not Found', 'dossier_introuvable_ou_non_accessible': '404 Not Found',
                  'requete_trop_longue': '413 Payload Too Large', 'version_en_conflit': '409 Conflict', 'ot56121_plan_arrete': '409 Conflict',
                  'ot56121_plafond_etapes': '409 Conflict'}.get(code, '422 Unprocessable Entity')
        return out({'error': code, 'message': _message(code)}, statut)


# ================================================================================================ page
def _niveau(n):
    return '<span class="ot121-niveau ot121-%s">%s</span>' % (e(n), e(ot.NIVEAUX[n]))


def _proposition_html(p, role):
    gestes = ''
    if p['etat'] in ('a_confirmer', 'a_valider') and p['confirmable'] and role in ('avocat', 'administrateur'):
        gestes += '<button class="ax-btn ax-btn-primary" type="button" data-ot121-confirmer="%s">Confirmer</button>' % e(p['id'], quote=True)
    if p['etat'] == 'a_relire':
        gestes += '<button class="ax-btn" type="button" data-ot121-relu="%s">Marquer comme relu</button>' % e(p['id'], quote=True)
    gestes += '<button class="ax-btn ghost" type="button" data-ot121-ecarter="%s">Écarter</button>' % e(p['id'], quote=True)
    resume = ('<details class="ot121-resume"><summary>Lire</summary><pre>%s</pre></details>' % e(p['resume'])) if p.get('resume') else ''
    return ('<li class="ot121-prop" id="ot121-prop-%s" data-ot121-prop="%s" data-etat="%s">%s <strong>%s</strong> <span class="ax-muted">%s%s</span>%s'
            '<div class="ot121-gestes">%s</div></li>') % (
        e(p['id'], quote=True), e(p['id'], quote=True), e(p['etat'], quote=True), _niveau(p['niveau']), e(p['titre']), e(p['etat_libelle']),
        (' · dossier ' + e(p['dossier'])) if p['dossier'] else '', resume, gestes)


def page_html(desk, prefix, args, owner, role):
    ot.tous()
    ctx = ot.Contexte(desk, owner, role, 'assistant', prefix=prefix)
    avocat = role in ('avocat', 'administrateur')
    choisi = str(args.get('dossier') or '')
    dossiers = '<option value="">Aucun dossier (cabinet)</option>' + ag.options_dossiers(desk, owner, role, choisi)
    props = ot.propositions(desk, owner, role)
    props_html = ''.join(_proposition_html(p, role) for p in props) or '<li class="ax-muted" data-ot121-vide>Aucune proposition en attente.</li>'
    cartes_g = ''.join(
        ('<article class="ag121-modele" data-ag121-modele="%(id)s"><h3>%(nom)s</h3><p>%(fait)s</p><dl><dt>Quand</dt><dd>%(quand)s</dd><dt>Ce qu’il lit</dt>'
         '<dd>%(lit)s</dd><dt>Ce qu’il produit</dt><dd>%(produit)s</dd><dt>Outils</dt><dd>%(outils)s</dd></dl>%(bouton)s</article>') % {
            'id': e(g['id'], quote=True), 'nom': e(g['nom']), 'fait': e(g['fait']), 'quand': e(g['quand_libelle']), 'lit': e(g['lit']), 'produit': e(g['produit']),
            'outils': ' '.join('%s %s' % (_niveau(o['niveau']), e(o['titre'])) for o in g['outils']),
            'bouton': ('<button class="ax-btn" type="button" data-ag121-utiliser="%s">Utiliser cet agent</button>' % e(g['id'], quote=True)) if avocat else ''}
        for g in ag.galerie())
    from .routines5652 import DAYS, FREQS
    freqs = ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in FREQS.items() if k != 'intervalle')
    jours = ''.join('<label class="ag121-jour"><input type="checkbox" name="jour" value="%s"> %s</label>' % (k, e(v)) for k, v in DAYS)
    outils_cases = ''.join('<label class="ag121-outil"><input type="checkbox" name="outil" value="%s"> %s %s</label>' % (
        e(o['nom'], quote=True), _niveau(o['niveau']), e(o['titre'])) for o in ot.outils_agent() if ot.permis(ctx, o))
    agent = ''
    if args.get('agent') and avocat:
        try:
            agent = json.dumps(ag.fiche_de(desk, owner, role, str(args['agent'])), ensure_ascii=False)
        except Stop:
            agent = ''
    mes_agents = ''.join(ag.carte_html(c, prefix) for c in ag.cartes(desk, owner, role)) or '<p class="ax-muted">Aucun agent pour le moment.</p>'
    cat = ''.join('<section class="ot121-cat"><h3>%s</h3><p class="ax-muted">%s</p><ul>%s</ul></section>' % (
        _niveau(n), e(ot.NIVEAUX_AIDE[n]), ''.join('<li data-ot121-outil="%s"><strong>%s</strong> — %s</li>' % (e(o['nom'], quote=True), e(o['titre']), e(o['description']))
                                                  for o in ot.catalogue(ctx) if o['niveau'] == n) or '<li class="ax-muted">Aucun outil pour votre rôle.</li>')
        for n in ot.NIVEAUX)
    journal = ''.join('<li><span>%s</span> <code>%s</code> <span class="ax-muted">%s · %s%s</span></li>' % (
        e(j['at'][:16].replace('T', ' ')), e(j['outil']), e(j['canal']), 'réussi' if j['ok'] else 'refusé', (' (%s)' % e(j['code'])) if j['code'] else '')
        for j in ot.journal(desk, owner, role, 20)) or '<li class="ax-muted">Aucun appel.</li>'
    creation = ''
    if avocat:
        creation = ('<section class="ag121-creer" id="ag121-creer" aria-labelledby="ag121-creer-titre" data-ag121-agent-fiche="%(agent)s">'
                    '<h2 id="ag121-creer-titre">Décrivez ce que l’agent doit faire</h2>'
                    '<div class="ot121-ligne"><textarea data-ag121-phrase rows="2" maxlength="600" aria-label="Phrase décrivant l’agent" '
                    'placeholder="Chaque lundi, liste les dossiers prud’homaux sans nouvelle depuis 30 jours et prépare un courriel au client"></textarea>'
                    '<button class="ax-btn" type="button" data-ag121="fiche">Proposer la fiche</button></div>'
                    '<form class="ag121-fiche" data-ag121-fiche hidden novalidate autocomplete="off"><h3>Fiche de l’agent</h3>'
                    '<label class="ot121-champ">Nom<input name="nom" maxlength="80" required></label>'
                    '<div class="ot121-ligne"><label class="ot121-champ">Quand<select name="freq">%(freqs)s</select></label>'
                    '<label class="ot121-champ">Heure<input name="heure" type="time" value="08:00"></label></div>'
                    '<fieldset class="ag121-jours"><legend>Jours</legend>%(jours)s</fieldset>'
                    '<label class="ot121-champ">Dossiers suivis (aucun : tout le cabinet)<select name="dossiers" multiple size="4">%(dossiers_m)s</select></label>'
                    '<label class="ot121-champ">Ce qu’il lit<input name="sources" maxlength="300"></label>'
                    '<label class="ot121-champ">Ce qu’il produit<input name="resultat" maxlength="300"></label>'
                    '<label class="ot121-champ">Consigne<textarea name="consigne" rows="3" maxlength="1500"></textarea></label>'
                    '<fieldset class="ag121-outils"><legend>Outils employés (lire et préparer seulement)</legend>%(outils)s</fieldset>'
                    '<p class="ag121-validation" data-ag121-validation></p><ul class="ag121-ecartes" data-ag121-ecartes></ul>'
                    '<div class="ot121-ligne"><label class="ot121-champ">Essai sur le dossier<select name="essai_dossier">%(dossiers)s</select></label>'
                    '<button class="ax-btn" type="button" data-ag121="essayer">Essayer maintenant</button></div>'
                    '<section class="ag121-essai" data-ag121-essai hidden aria-label="Résultat de l’essai"><h4>Résultat de l’essai (sans effet)</h4>'
                    '<ol data-ag121-essai-etapes></ol></section>'
                    '<div class="ot121-ligne"><button class="ax-btn ax-btn-primary" type="button" data-ag121="enregistrer">Enregistrer et activer</button>'
                    '<button class="ax-btn ghost" type="button" data-ag121="enregistrer-pause">Enregistrer en pause</button></div>'
                    '<p class="ot121-statut" role="status" aria-live="polite" data-ag121-statut></p></form></section>') % {
            'agent': e(agent, quote=True), 'freqs': freqs, 'jours': jours, 'dossiers': ag.options_dossiers(desk, owner, role, choisi),
            'dossiers_m': ag.options_dossiers(desk, owner, role), 'outils': outils_cases}
    return ('<section class="ot121" data-ot121 data-prefixe="%(api)s" data-avocat="%(avocat)s" aria-labelledby="ot121-titre">'
            '<h1 id="ot121-titre">Agents et outils de l’IA</h1>'
            '<p class="ax-muted">L’IA lit et prépare ; elle n’agit jamais seule : chaque action est une proposition que vous confirmez d’un clic.</p>'
            '<p><a href="%(equipe)s">Mon équipe</a> : choisir les agents qui travaillent ensemble sur un dossier.</p>'   # 5.6.134 (lot EQ)
            '<section class="ot121-instruction" aria-labelledby="ot121-instr-titre"><h2 id="ot121-instr-titre">Donner une instruction</h2>'
            '<form data-ot121-form novalidate autocomplete="off"><label class="ot121-champ">Votre instruction<textarea name="instruction" rows="3" maxlength="2000" '
            'data-ot121-instruction>%(instr)s</textarea></label><div class="ot121-ligne"><label class="ot121-champ">Dossier<select name="dossier" '
            'data-ot121-dossier>%(dossiers)s</select></label><button class="ax-btn ax-btn-primary" type="button" data-ot121="planifier">Proposer un plan</button></div></form>'
            '<section class="ot121-plan" data-ot121-plan hidden aria-labelledby="ot121-plan-titre"><h3 id="ot121-plan-titre">Plan proposé</h3>'
            '<p class="ax-muted" data-ot121-explication></p><ol class="ot121-etapes" data-ot121-etapes></ol>'
            '<p class="ax-muted" data-ot121-plafond></p><div class="ot121-ligne"><button class="ax-btn ax-btn-primary" type="button" data-ot121="executer">Exécuter le plan</button>'
            '<button class="ax-btn warn" type="button" data-ot121="arreter">Arrêter</button></div></section>'
            '<p class="ot121-statut" role="status" aria-live="polite" data-ot121-statut></p></section>'
            '<section class="ot121-propositions" id="ot121-propositions" aria-labelledby="ot121-props-titre"><h2 id="ot121-props-titre">Propositions à valider</h2>'
            '<ul data-ot121-props>%(props)s</ul></section>'
            '<section class="ag121-galerie" id="ag121-galerie" aria-labelledby="ag121-galerie-titre"><h2 id="ag121-galerie-titre">Agents prêts à l’emploi</h2>'
            '<div class="ag121-modeles">%(galerie)s</div></section>%(creation)s'
            '<section class="ag121-mes" aria-labelledby="ag121-mes-titre"><h2 id="ag121-mes-titre">Mes agents</h2><div class="ag121-cartes">%(mes)s</div></section>'
            '<details class="ot121-catalogue"><summary>Outils de l’IA (%(n)d) — les mêmes pour l’assistant, les agents et le connecteur MCP</summary>%(cat)s</details>'
            '<details class="ot121-journal"><summary>Journal des appels d’outils</summary><ul>%(journal)s</ul></details>'
            '</section>') % {
        'equipe': e(prefix + '/mon-equipe', quote=True), 'api': e(PREFIXE, quote=True), 'avocat': '1' if avocat else '0', 'instr': e(str(args.get('instruction') or '')[:2000]), 'dossiers': dossiers,
        'props': props_html, 'galerie': cartes_g, 'creation': creation, 'mes': mes_agents, 'n': len(ot.catalogue(ctx)), 'cat': cat, 'journal': journal}


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .shell501 import BUNDLE
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        corps = page_html(desk, prefix, args, owner, role)
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/v56121-outils.js"></script>' % e(prefix, quote=True)
    if 'v56121-outils.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/v56121-outils.css">' % e(prefix, quote=True)
    out = page_out(shell('Agents et outils de l’IA', corps, prefix, auth['csrf'], PAGE, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out

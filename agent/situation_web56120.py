"""5.6.120 (lot AB) : routes et fragments d'écran de « Situation du cabinet » et « Situation du dossier » (sans nouvelle page).

- Aujourd'hui : bloc « Situation du cabinet » (*Dossiers en cours, priorités et organisation du suivi*) — quatre rubriques résumées
  (dossiers nécessitant une intervention, prochaines échéances, engagements envers les clients, travaux prêts), « Vue détaillée », et quatre
  boutons distincts : « Préparer une synthèse », « Organiser un relais », « Transmettre un dossier à un confrère », « Consulter les
  interventions réalisées » (fenêtre de dialogue, ``v56120-situation.js``). Pour un confrère désigné : bloc « Dossiers qui vous sont
  confiés », limité à ses délégations actives.
- Dossier : section « Situation du dossier » (mêmes quatre rubriques limitées à l'affaire, et les quatre actions).
- Paramètres › Droits et accès : « Confrères désignés et règles de délégation ».
- À relire : bandeau des interventions du confrère à vérifier.

API : ``/api440/m56120/situation/<route>`` (JSON, ``Cache-Control: private, no-store``) ; le service relit acteur, droits, dossiers, relais
et révision à chaque appel ; refus lisibles (``situation56120.MESSAGES``).
"""
from html import escape as e
import json

from .common import Stop
from . import situation56120 as ab

PREFIXE = 'm56120/situation/'
ROUTES_GET = ('etat', 'situation', 'affaires', 'fiche', 'documents', 'compte_rendu', 'journal', 'export')
ROUTES_POST = ('preparer', 'dossiers', 'client_informe', 'deleguer', 'revoquer', 'resume', 'verifier', 'clore', 'confrere/designer', 'confrere/retirer')
ROLES = ('administrateur', 'avocat', 'assistant')
ROLES_POST = ('administrateur', 'avocat')
SCRIPT = 'v56120-situation.js'
FEUILLE = 'v56120-situation.css'
ACTIONS = (('synthese', 'Préparer une synthèse'), ('relais', 'Organiser un relais'), ('transmettre', 'Transmettre un dossier à un confrère'),
           ('interventions', 'Consulter les interventions réalisées'))


def allowed(role, method, api):
    """Règle du rôle (standalone_auth) : lecture pour les trois rôles (le service filtre par compte) ; écritures pour l'avocat et l'administrateur."""
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return role in ROLES and route in ROUTES_GET
    return method == 'POST' and role in ROLES_POST and route in ROUTES_POST


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        return _out({'error': code, 'message': ab.message(code)}, ab.STATUTS_HTTP.get(code, '400 Bad Request'))


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
    if not allowed(role, method, PREFIXE + route):
        raise Stop('role_insuffisant' if route in ROUTES_POST + ROUTES_GET else 'route_inconnue')
    a = ab.acteur_de((owner, role))
    ab.ensure_schema(desk)
    if method in ('GET', 'HEAD'):
        if route == 'etat':
            return _out(etat(desk, a, auth))
        if route == 'situation':
            return _out(ab.situation(desk, a, str(args.get('dossier') or ''), args.get('horizon') or ab.HORIZON_DEFAUT))
        if route == 'affaires':
            r = ab._absence(desk, a, args.get('absence'))
            return _out(ab.affaires(desk, a, r['debut'], r['fin'], r['marge'], dossiers=r['dossiers'] or None))
        if route == 'fiche':
            return _out(ab.fiche(desk, a, args.get('dossier'), str(args.get('absence') or '')))
        if route == 'documents':
            return _out(ab.documents(desk, a, args.get('dossier')))
        if route == 'compte_rendu':
            return _out(ab.compte_rendu(desk, a, args.get('absence')))
        if route == 'journal':
            return _out({'journal': ab.journal(desk, a, args.get('absence'))})
        if route == 'export':
            if ab.est_confrere(desk.c['state_dir'], a.compte):
                raise Stop('compte_confrere')
            z = ab.dossier_zip(desk, a, args.get('dossier'), str(args.get('absence') or ''))
            desk.audit('situation56120_export', {'dossier': str(args.get('dossier') or ''), 'sha256': z['sha256'], 'documents': z['documents'], 'inclus': z['inclus']})
            ab.journaliser(desk, a.compte, 'export_reprise', absence=str(args.get('absence') or '')[:40], dossier=str(args.get('dossier') or '')[:80],
                           detail={'sha256': z['sha256'], 'documents': z['documents'], 'inclus': z['inclus'], 'nom': z['nom']})
            desk.db.commit()
            return {'status': '200 OK', 'kind': 'application/zip', 'body': z['octets'],
                    'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'attachment; filename="%s"' % z['nom']),
                                ('X-Content-Type-Options', 'nosniff')]}
    from .web440 import check_post
    data = check_post(env, auth)
    if route == 'preparer':
        return _out(ab.preparer(desk, a, data))
    if route == 'dossiers':
        return _out({'absence': ab.choisir_dossiers(desk, a, data)})
    if route == 'client_informe':
        return _out({'absence': ab.client_informe(desk, a, data)})
    if route == 'deleguer':
        return _out({'absence': ab.deleguer(desk, a, data)})
    if route == 'revoquer':
        return _out({'delegation': ab.revoquer(desk, a, data)})
    if route == 'resume':
        return _out({'fiche': ab.resumer(desk, a, data)})
    if route == 'verifier':
        return _out(ab.verifier(desk, a, data))
    if route == 'clore':
        return _out({'absence': ab.clore(desk, a, data)})
    if route == 'confrere/designer':
        return _out({'confreres': ab.designer(desk, a, data, auth)})
    if route == 'confrere/retirer':
        return _out({'confreres': ab.retirer_confrere(desk, a, data)})
    raise Stop('route_inconnue')


def etat(desk, a, auth=None):
    """État pour la fenêtre : relais de l'acteur, confrères désignés, dossiers visibles, délégations reçues (confrère), IA en pause."""
    from .membres5650 import effective_rights
    confrere = ab.est_confrere(desk.c['state_dir'], a.compte)
    droits = effective_rights(desk.c['state_dir'], a.compte, a.role)
    masques = ab._masques(desk, a)
    dossiers = [{'id': k, 'libelle': ab._libelle(m)} for k, m in ab._matters(desk).items() if k not in masques]
    return {'compte': a.compte, 'confrere': confrere, 'titulaire_possible': (not confrere) and a.role in ROLES_POST,
            'absences': [] if confrere else ab.absences_de(desk, a), 'confreres': [] if confrere else ab.confreres(desk),
            'recues': ab.delegations_recues(desk, a), 'ia_en_pause': ab.ia_en_pause(desk), 'export_permis': bool(droits.get('exporter')) and not confrere,
            'operations': [{'id': k, 'libelle': ab.OPERATIONS[k]} for k in ab.OPERATIONS_ORDRE], 'marge_defaut': ab.MARGE_DEFAUT,
            'modes': [{'id': k, 'libelle': v} for k, v in ab.MODES_TRANSMISSION.items()],
            'dossiers': sorted(dossiers, key=lambda d: d['libelle'].lower()), 'aujourdhui': ab.jour(ab.fuseau_de(desk, a.compte)).isoformat()}


# ------------------------------------------------------------------------------------------------ fragments d'écran
def _script(prefix):
    return '<script defer src="%s"></script>' % e(prefix + '/static/' + SCRIPT, quote=True)


def _dialogue():
    return ('<dialog class="ab120-dialogue" id="ab120-dialogue" aria-labelledby="ab120-titre" data-ab120-dialogue>'
            '<div class="ab120-cadre"><header class="ab120-tete"><h2 id="ab120-titre" tabindex="-1">Situation du cabinet</h2>'
            '<button type="button" class="ax-btn ghost ab120-fermer" data-ab120-fermer aria-label="Fermer la fenêtre">×</button></header>'
            '<div class="ab120-corps" data-ab120-corps></div><p class="ab120-statut" role="status" aria-live="polite" data-ab120-statut></p></div></dialog>')


def _actions_html(dossier=''):
    attr = (' data-dossier="%s"' % e(dossier, quote=True)) if dossier else ''
    return '<div class="ab120-actions" role="group" aria-label="Actions de suivi">%s</div>' % ''.join(
        '<button type="button" class="ax-btn ghost" data-ab120-action="%s"%s aria-haspopup="dialog" aria-controls="ab120-dialogue">%s</button>' % (k, attr, e(v))
        for k, v in ACTIONS)


def _element_html(prefix, x, avec_dossier=True):
    src = x.get('source') or {}
    lien = ('<a class="ab120-source" href="%s">%s</a>' % (e(prefix + src['lien'], quote=True), e(src.get('libelle') or 'source'))) if src.get('lien') else ''
    statut = ('<span class="ab120-pastille ab120-%s">%s</span> ' % (e(x['statut']), e(x['statut_libelle']))) if x.get('statut') else ''
    dossier = ('<span class="ab120-dos">%s</span> ' % e(x.get('dossier_libelle') or x.get('dossier') or '')) if avec_dossier else ''
    return '<li>%s<span class="ab120-quand">%s</span> %s%s%s</li>' % (statut, e(x.get('quand') or x.get('date') or 'sans date'), dossier, e(x.get('titre') or ''),
                                                                    (' — ' + lien) if lien else '')


TITRES_COURTS = {'intervention': 'à intervenir', 'echeances': 'échéance(s)', 'engagements': 'engagement(s) clients', 'travaux': 'travail(aux) prêt(s)'}


def rubriques_html(prefix, sit, limite=3, avec_dossier=True, court=False):
    """Les quatre rubriques rendues par le serveur (résumé : ``limite`` éléments chacune). ``court`` : libellés courts (Aujourd'hui, une ligne),
    le titre complet en info-bulle ; les éléments restent dans la vue détaillée."""
    blocs = []
    for r in sit['rubriques']:
        if court:
            blocs.append('<section class="ab120-rubrique" data-ab120-rubrique="%s" title="%s"><h3><span class="ab120-nombre">%d</span> %s</h3></section>' % (
                e(r['cle'], quote=True), e(r['titre'], quote=True), r['nombre'], e(TITRES_COURTS.get(r['cle'], r['titre']))))
            continue
        if r['cle'] == 'intervention':
            items = ''.join('<li><a href="%s">%s</a> <span class="ab120-de">%s</span></li>' % (
                e(prefix + d['lien'], quote=True), e(d['libelle']), e(', '.join(d['motifs']))) for d in r['elements'][:limite])
        else:
            items = ''.join(_element_html(prefix, x, avec_dossier) for x in r['elements'][:limite])
        reste = r['nombre'] - min(limite, r['nombre'])
        blocs.append('<section class="ab120-rubrique" data-ab120-rubrique="%s"><h3><span class="ab120-nombre">%d</span> %s</h3><ul class="ab120-lignes">%s</ul>%s</section>' % (
            e(r['cle'], quote=True), r['nombre'], e(r['titre']), items or '<li class="ab120-vide">Rien à signaler.</li>',
            ('<p class="ab120-de">et %d autre(s) dans la vue détaillée</p>' % reste) if reste > 0 else ''))
    return '<div class="ab120-rubriques">%s</div>' % ''.join(blocs)


def accueil_html(desk, prefix, owner, role):
    """Aujourd'hui : bloc « Situation du cabinet » (titulaire) ou « Dossiers qui vous sont confiés » (confrère désigné). Une erreur rend ''."""
    try:
        a = ab.acteur_de((owner, role))
        if ab.est_confrere(desk.c['state_dir'], a.compte):
            return bandeau_confrere(desk, prefix, a)
        if ab.pret(desk):   # affichage : aucune création de table ; une délégation échue est seulement marquée expirée
            ab.expirer(desk)
        sit = ab.situation(desk, a)
        etat_court = ''
        if a.role in ROLES_POST:
            for x in ab.absences_de(desk, a):
                if x['etat'] == 'terminee':
                    continue
                actives = sum(1 for d in x['delegations'] if d['etat'] == 'active')
                etat_court = ('Relais terminé le %s : interventions à consulter' % x['fin']) if x['terminee_periode'] else \
                    ('%s du %s au %s%s' % (x['nature_libelle'], x['debut'], x['fin'], (' — %d délégation(s) active(s)' % actives) if actives else ''))
                break
        # 5.6.120 (recette GitHub) : résumé COMPACT sur Aujourd'hui — un élément par rubrique, actions dans la ligne de titre, avertissement
        # court ; le détail reste dans la « Vue détaillée ». Le bloc complet repoussait « Travail préparé » sous la ligne de flottaison.
        verif = ('<span class="ab120-avertir ab120-avertir-court" title="Jamais présenté(s) comme confirmé(s)">À vérifier : %d</span>' % sit['a_verifier']) if sit['a_verifier'] else ''
        return ('<section class="ab120-bloc ab120-compact" id="ab120-situation" aria-labelledby="ab120-bloc-titre" data-ab120-accueil>'
                '<header class="ab120-bloc-tete"><h2 id="ab120-bloc-titre">Situation du cabinet</h2><span class="ab120-sous"><span>Dossiers en cours, priorités et '
                'organisation du suivi</span> · <span>%d prochains jours</span></span>%s%s'
                '<span class="ab120-tete-actions">%s<button type="button" class="ax-btn ghost" data-ab120-action="detail" aria-haspopup="dialog" '
                'aria-controls="ab120-dialogue">Vue détaillée</button></span></header>%s%s%s</section>') % (
            sit['horizon'], rubriques_html(prefix, sit, court=True), verif,
            ('<details class="ab120-organiser"><summary class="ax-btn ghost">Organiser le suivi</summary>%s</details>' % _actions_html()) if a.role in ROLES_POST else '',
            (('<p class="ab120-court" data-ab120-court>%s</p>' % e(etat_court)) if etat_court else '') + _factures56121(desk, prefix, a), _dialogue(), _script(prefix))
    except Exception:   # noqa: BLE001 — Aujourd'hui s'affiche toujours
        import logging
        logging.getLogger(__name__).exception('situation56120 : accueil')
        return ''


def _factures56121(desk, prefix, a):
    """5.6.121 (lot FA, FA2) : « Facture prête à relire » — une ligne courte par proposition (trois au plus), lien vers l'onglet Facturation du
    dossier ; vide sans droit de voir les honoraires ou sans proposition. Ne lève jamais."""
    try:
        from .facturation56121 import factures_pretes, fmt
        from urllib.parse import urlencode
        cartes = factures_pretes(desk, (a.compte, a.role))
    except Exception:   # noqa: BLE001
        return ''
    if not cartes:
        return ''
    liens = ''.join('<li><a href="%s">%s</a> — %s (%s HT)</li>' % (
        e(prefix + '/dossier?' + urlencode({'id': c['matter'], 'vue': 'facturation'}), quote=True), e(c['matter']), e(c['declencheur_libelle']),
        e(fmt(c['provision_cents'] if c['provision_cents'] is not None else c['total_ht_cents']))) for c in cartes[:3])
    return ('<div class="fa121-situation-court" data-fa121-situation><strong>Facture%s prête%s à relire (%d)</strong><ul>%s</ul></div>' % (
        's' if len(cartes) > 1 else '', 's' if len(cartes) > 1 else '', len(cartes), liens))


def bandeau_confrere(desk, prefix, a):
    recues = [d for d in ab.delegations_recues(desk, a) if d['etat'] in ('active', 'programmee')]
    if not recues:
        corps = '<p>Aucune délégation active : vous ne voyez aucun dossier du cabinet pour l’instant.</p>'
    else:
        blocs = []
        for d in recues:
            dossiers = ''.join('<li><a href="%s">%s</a> <button type="button" class="ax-btn ghost" data-ab120-fiche="%s" aria-haspopup="dialog" '
                               'aria-controls="ab120-dialogue">Synthèse du dossier</button></li>' % (
                                   e(prefix + ab._lien_dossier(x['id']), quote=True), e(x['libelle']), e(x['id'], quote=True)) for x in d['dossiers'])
            blocs.append('<div class="ab120-deleg"><p><strong>%s</strong> — du %s au %s — %s</p><p class="ab120-de">Opérations permises : %s. '
                         'L’envoi reste une décision du titulaire.</p><ul class="ab120-liste">%s</ul></div>' % (
                             e('Relais pour %s' % d['titulaire']), e(d['debut']), e(d['fin']), e(d['etat_libelle']),
                             e(', '.join(d['operations_libelles'])), dossiers))
        corps = ''.join(blocs)
    return ('<section class="ab120-bloc ab120-confrere" id="ab120-situation" aria-labelledby="ab120-bloc-titre" data-ab120-confrere>'
            '<header class="ab120-bloc-tete"><div><h2 id="ab120-bloc-titre">Dossiers qui vous sont confiés</h2><p class="ab120-sous">Relais organisé par le '
            'titulaire : seuls ces dossiers vous sont ouverts</p></div></header>%s'
            '<p class="ab120-de">Chacune de vos actions est consignée et remise au titulaire. Le secret professionnel et l’information du client '
            'restent des décisions du titulaire.</p>%s%s</section>') % (corps, _dialogue(), _script(prefix))


def _ligne_html(prefix, l):
    src = l['source']
    lien = ('<a class="ab120-source" href="%s">%s</a>' % (e(prefix + src['lien'], quote=True), e(src['libelle']))) if src.get('lien') else \
        '<span class="ab120-source">%s</span>' % e(src['libelle'])
    statut = ('<span class="ab120-pastille ab120-%s">%s</span> ' % (e(l['statut']), e(l['statut_libelle']))) if l.get('statut') else ''
    return '<li>%s%s <span class="ab120-de">— source : %s</span></li>' % (statut, e(l['texte']), lien)


def carte_dossier(desk, auth, prefix, m):
    """Page du dossier : section « Situation du dossier » (quatre rubriques limitées à l'affaire, et les quatre actions). Sans IA."""
    from .i18n5631 import role as role_courant
    from . import membres5650
    owner = membres5650.current_author() or str((auth or {}).get('owner') or 'cabinet')
    role = membres5650.viewer_role() if membres5650.current_author() else role_courant()
    a = ab.acteur_de((owner, role))
    confrere = ab.est_confrere(desk.c['state_dir'], a.compte)
    sit = ab.situation(desk, a, m['id'], ab.HORIZON_MAX)
    if confrere or a.role not in ROLES_POST:
        actions = ('<div class="ab120-actions"><button type="button" class="ax-btn ghost" data-ab120-fiche="%s" aria-haspopup="dialog" aria-controls="ab120-dialogue">'
                   'Synthèse du dossier</button></div>') % e(m['id'], quote=True)
    else:
        actions = _actions_html(m['id'])
    return ('<section class="ax-card ab120-dossier" id="ab120-situation-dossier" aria-labelledby="ab120-dossier-titre" data-ab120-dossier="%s">'
            '<h2 id="ab120-dossier-titre">Situation du dossier</h2><p class="ab120-sous">Prochains %d jours, construite par le logiciel (sans IA)</p>%s%s%s%s</section>') % (
        e(m['id'], quote=True), sit['horizon'], rubriques_html(prefix, sit, limite=5, avec_dossier=False), actions, _dialogue(), _script(prefix))


def parametres_html(desk, auth, prefix, role, owner='cabinet'):
    """Paramètres › Droits et accès : confrères désignés et règle de délégation de chacun (administrateur ou droit « Réglages »)."""
    from . import membres5650
    a = ab.acteur_de((owner or 'cabinet', role))
    if not ab._peut_regler(desk, a):
        return ''
    designes = ab.confreres(desk)
    deja = {c['compte'] for c in designes}
    membres = [m for m in membres5650.directory(desk, auth or {}).values() if m.get('role') in ('avocat', 'assistant') and m['owner'] not in deja and m['owner'] != a.compte]
    lignes = ''.join('<li><strong>%s</strong> <span class="ab120-de">%s%s — désigné le %s ; opérations permises : %s</span> '
                     '<button type="button" class="ax-btn ghost" data-ab120-retirer="%s">Retirer la désignation</button></li>' % (
                         e(c['nom']), e(c['compte']), e(' — ' + c['ordre_professionnel']) if c['ordre_professionnel'] else '', e(c['designe_le'][:10]), e(', '.join(ab.OPERATIONS[o] for o in c['operations'] if o in ab.OPERATIONS)),
                         e(c['compte'], quote=True)) for c in designes)
    options = ''.join('<option value="%s">%s</option>' % (e(m['owner'], quote=True), e(membres5650.label(m))) for m in sorted(membres, key=lambda m: (m.get('name') or '').lower()))
    ops = ''.join('<label class="ab120-case"><input type="checkbox" name="operations" value="%s"%s%s> %s</label>' % (
        k, ' checked' if k in ('consulter', 'preparer') else '', ' disabled' if k == 'consulter' else '', e(ab.OPERATIONS[k])) for k in ab.OPERATIONS_ORDRE)
    return ('<section class="ax-card ab120-reglage" id="confreres-designes" aria-labelledby="ab120-reglage-titre" data-ab120-reglage>'
            '<h2 id="ab120-reglage-titre">Confrères désignés et règles de délégation</h2>'
            '<p class="ax-muted">Un confrère désigné peut recevoir un relais ou la transmission d’un dossier, selon les habilitations et modalités professionnelles '
            'que le cabinet retient. Tant qu’aucune délégation n’est active, il ne voit '
            'aucun dossier ; ensuite, seulement les dossiers délégués, pendant la période choisie, avec des droits jamais plus larges que ceux du '
            'titulaire. L’envoi n’est jamais délégué. Le compte se crée d’abord dans « Comptes du cabinet » (rôle Avocat ou Assistant(e)).</p>'
            '<ul class="ab120-liste">%s</ul>'
            '<form class="ab120-form" data-ab120-designer novalidate><label for="ab120-compte">Compte à désigner</label>'
            '<select id="ab120-compte" name="compte" required><option value="">Choisir un compte…</option>%s</select>'
            '<label for="ab120-ordre">Ordre professionnel et numéro de membre (facultatif, tout pays)</label>'
            '<input id="ab120-ordre" name="ordre_professionnel" type="text" maxlength="160" autocomplete="off" aria-describedby="ab120-ordre-aide">'
            '<p class="ab120-de" id="ab120-ordre-aide">Texte libre, tel que le confrère le déclare (barreau, ordre, province ou pays) : aucun format imposé.</p>'
            '<fieldset><legend>Opérations que ce confrère pourra recevoir</legend>%s</fieldset>'
            '<button type="submit" class="ax-btn">Désigner ce confrère</button><p class="ab120-statut" role="status" aria-live="polite" data-ab120-statut></p></form>%s</section>') % (
        lignes or '<li class="ab120-vide">Aucun confrère désigné.</li>', options, ops, _script(prefix))


def bandeau_relecture(desk, prefix, acteur):
    """File « À relire » : interventions du confrère à vérifier (renvoi aux interventions réalisées). Rien s'il n'y en a pas."""
    try:
        a = ab.acteur_de(acteur)
        items = ab.a_verifier(desk, a)
    except Exception:   # noqa: BLE001 — la file s'affiche toujours
        return ''
    if not items:
        return ''
    n = sum(x['nombre'] for x in items)
    return ('<p class="ab120-relire" data-ab120-relire>%s <button type="button" class="ax-btn ghost" data-ab120-compte-rendu="%s" aria-haspopup="dialog" '
            'aria-controls="ab120-dialogue">Consulter les interventions réalisées</button></p>%s%s') % (
        e('Transmissions à vérifier : %d intervention(s) du confrère.' % n), e(items[0]['absence'], quote=True), _dialogue(), _script(prefix))

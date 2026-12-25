"""5.6.121 (lot PM) : pages « Préréglages du cabinet » (PM1, PM3) et « Ce que le logiciel a retenu de vous » (PM4), et leurs routes.

- ``GET /prereglages`` : préréglages « Cabinet individuel · France » et « Cabinet individuel · Québec » (5.6.121, lot QA : celui du droit actuel
  du cabinet en premier, carte ``#prereglage`` ; l'autre ensuite, carte ``#prereglage-autre``, avec l'écran « ce qui change » du droit
  applicable et sa case de confirmation) (ce qui change, ligne par ligne ; « J'applique ce préréglage », administrateur),
  « Ce que l'assistant peut lire » (un dossier, une boîte dédiée, ou toute la messagerie sur confirmation ; administrateur), règle fixe.
- ``GET /ce-que-je-retiens`` : « Ce que le logiciel a retenu de vous » : préférences retenues (texte, portée, origine) ; Corriger, Retirer,
  Rétablir, changer la portée (ce dossier / tout le cabinet / vous seulement). Trois rôles ; chacun ne voit et ne modifie que ce qui lui revient.
- Routes (domaine ``preferences`` de ``web5689``, POST avec contrôle d'origine et jeton CSRF) : ``preferences/prereglage``,
  ``preferences/perimetre``, ``preferences/retenu``. Compte et rôle de la requête, jamais du corps. Refus lisibles (``MESSAGES``).
- 5.6.121 (lot SVB, SV4 et SV5) : sur « Ce que le logiciel a retenu de vous », les préférences apprises des corrections (« Appris de vos
  corrections », constatées N fois), les préférences proposées (mode « après votre accord » : Appliquer, Écarter, Corriger, Portée), l'indicateur
  discret « Vos corrections ont baissé de … % depuis le … » (seulement avec assez de données), la qualité des brouillons (prêts, utilisés, délai
  et correction médians) et les réglages de l'apprentissage (administrateur : seuil, application, entraînement seulement proposé) ;
  route ``preferences/apprentissage``.
"""
from html import escape as e
import secrets

from . import preferences56121 as pm
from .common import Stop

PAGE_PREREGLAGES = '/prereglages'
PAGE_RETENU = '/ce-que-je-retiens'
ROUTES = ('preferences/prereglage', 'preferences/perimetre', 'preferences/retenu', 'preferences/apprentissage')
SCRIPT = 'v56121-preferences.js'
FEUILLE = 'v56121-preferences.css'


def allowed(role, route):
    return role in ('administrateur', 'avocat', 'assistant') and route.split('?', 1)[0] in ROUTES


def _message(code):
    if code in pm.MESSAGES:
        return pm.MESSAGES[code]
    try:
        from .erreurs5634 import explain
        return explain(code) or 'Action refusée.'
    except Exception:   # noqa: BLE001
        return 'Action refusée.'


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import json_out
    try:
        return _route(env, desk, auth, prefix, name, args, method)
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = pm.STATUTS.get(code) or ('403 Forbidden' if code in ('origine_ou_csrf_refuse', 'role_insuffisant') else '400 Bad Request')
        return json_out({'error': code, 'message': _message(code)}, statut)


def _masques(desk, owner, role):
    try:
        from .accueil_web5696 import _masques as m
        return m(desk, owner, role)
    except Exception:   # noqa: BLE001
        return frozenset()


def _route(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    from .web567 import actor
    owner, role = actor(env)
    route = name[len('m5689/'):].split('?', 1)[0]
    if not allowed(role, route):
        raise Stop('role_insuffisant')
    if method != 'POST':
        raise Stop('route_inconnue')
    data = check_post(env, auth)
    if route == 'preferences/prereglage':
        return json_out(pm.appliquer(desk, owner, role, data))
    if route == 'preferences/perimetre':
        return json_out(pm.choisir_perimetre(desk, owner, role, data))
    if route == 'preferences/apprentissage':
        from .qualite56121 import regler
        return json_out(regler(desk, owner, role, data))
    return json_out(pm.modifier(desk, owner, role, data, _masques(desk, owner, role)))


# ------------------------------------------------------------------------------------------------ pages
def _options_dossiers(desk, choisi=''):
    from .common import load_matters, matter_display
    return ''.join('<option value="%s"%s>%s</option>' % (e(str(m['id']), quote=True), ' selected' if str(m['id']) == choisi else '', e(matter_display(m)))
                   for m in load_matters(desk.c)[:500])


def _carte_prereglage(desk, prefix, admin, ident, principal):
    """Une carte de préréglage : ce qui change, ligne par ligne ; si le droit applicable du cabinet change (5.6.121, lot QA, QA1), l'écran
    « ce qui change » de ``juridiction56120`` et la case de confirmation du droit, exigée par ``appliquer``."""
    p = pm.proposition(desk, ident)
    per0 = pm.perimetre(desk)

    def cellule(x, cle):
        if x['quoi'] == 'Ce que l’assistant peut lire' and x[cle] == pm.libelle_perimetre(desk, per0):
            return pm.libelle_perimetre_html(desk, per0)
        return e(x[cle])
    lignes = ''.join('<tr%s%s><th scope="row">%s</th><td>%s</td><td>%s%s</td></tr>' % (
        ' class="pm121-change"' if x['change'] else '', ' data-pm121-ligne="droit"' if x['quoi'] == 'Droit applicable du cabinet' else '',
        e(x['quoi']), cellule(x, 'actuel'), cellule(x, 'apres'),
        ' <span class="pm121-marque">change</span>' if x['change'] else (' <span class="pm121-marque pm121-fixe">fixe</span>' if x.get('fixe') else ''))
        for x in p['lignes'])
    applique = ''
    if p['applique']:
        applique = '<p class="pm121-etat" role="status"><span>Préréglage appliqué le</span> <time>%s</time></p>' % e(str(p['applique'].get('le') or '')[:10])
    sans_local = ('<p class="ax-muted">Aucun modèle local n’est encore réglé : le choix automatique s’appliquera dès qu’il le sera '
                  '(<a href="%s">installer l’IA locale</a>).</p>' % e(prefix + '/parametres?rubrique=ia#ia-locale56108', quote=True)) if p['sans_modele_local'] else ''
    d = p['droit']
    droit_html, confirmer = '', ''
    if d['change']:
        a = d['apercu']
        rangs = ''.join('<tr><th scope="row">%s</th><td>%s</td><td>%s</td></tr>' % (e(x['rubrique']), e(x['avant']), e(x['apres'])) for x in a['change'])
        pareil = ''.join('<li>%s</li>' % e(x) for x in a['ne_change_pas'])
        droit_html = ('<details class="pm121-droit" data-pm121-droit="%s" open><summary><span>Ce préréglage change le droit applicable du cabinet :</span> '
                      '<strong>%s</strong> → <strong>%s</strong></summary><table class="pm121-table"><thead><tr><th scope="col">Rubrique</th>'
                      '<th scope="col">Aujourd’hui</th><th scope="col">Après</th></tr></thead><tbody>%s</tbody></table>'
                      '<p><strong>Ce qui ne change pas</strong></p><ul>%s</ul></details>') % (
            e(d['apres'], quote=True), e(d['actuel_libelle']), e(d['apres_libelle']), rangs, pareil)
        confirmer = ('<input type="hidden" name="droit_version" value="%d"><label class="pm121-accord pm121-accord-droit">'
                     '<input type="checkbox" name="droit_confirme" value="1"> <span>Je confirme le changement du droit applicable du cabinet :</span> '
                     '<strong>%s</strong> → <strong>%s</strong></label> ') % (int(d['version']), e(d['actuel_libelle']), e(d['apres_libelle']))
    if admin:
        action = ('<form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-cle="%s"><input type="hidden" name="prereglage" value="%s">%s'
                  '<label class="pm121-accord"><input type="checkbox" name="accord" value="1"> J’applique ce préréglage</label> '
                  '<button class="ax-btn" type="submit">Appliquer le préréglage</button><p class="pm121-message" role="status"></p></form>') % (
            e(prefix + '/api440/m5689/preferences/prereglage', quote=True), e('pm121-' + secrets.token_hex(10), quote=True), e(p['id'], quote=True), confirmer)
    else:
        action = '<p class="ax-muted">Seul l’administrateur du cabinet applique un préréglage.</p>'
    ident_html = 'prereglage' if principal else 'prereglage-' + ident
    propose = ('<p class="pm121-etat"><span>Proposé pour votre cabinet : droit applicable actuel,</span> <strong>%s</strong>.</p>' % e(d['actuel_libelle'])
               if principal else '<p class="ax-muted">Autre préréglage : il change le droit applicable du cabinet ; rien ne change sans votre confirmation.</p>'
               if d['change'] else '')
    return ('<section class="ax-card pm121-carte" id="%s" data-pm121-prereglage="%s" aria-labelledby="%s-titre"><h2 id="%s-titre">%s</h2><p>%s</p>%s%s'
            '<table class="pm121-table"><thead><tr><th scope="col">Réglage</th><th scope="col">Aujourd’hui</th><th scope="col">Avec le préréglage</th></tr></thead>'
            '<tbody>%s</tbody></table>%s%s%s</section>') % (ident_html, e(p['id'], quote=True), ident_html, ident_html, e(p['titre']), e(p['resume']), propose,
                                                            applique, lignes, droit_html, sans_local, action)


def prereglages_html(desk, prefix, owner, role):
    admin = role == 'administrateur'
    ordre = pm.ordre_prereglages(desk)   # 5.6.121 (lot QA, QA1) : le préréglage du droit actuel du cabinet d'abord
    carte1 = ''.join(_carte_prereglage(desk, prefix, admin, ident, n == 0) for n, ident in enumerate(ordre))
    per = pm.perimetre(desk)
    actuel = '<p class="pm121-etat" role="status"><span>Aujourd’hui :</span> %s</p>' % pm.libelle_perimetre_html(desk, per)
    if per['origine'] == 'existant':
        actuel += '<p class="ax-muted">Réglage conservé depuis la version précédente : rien ne change tant que vous ne choisissez pas.</p>'
    if admin:
        coche = lambda m: ' checked' if per['mode'] == m else ''   # noqa: E731
        form = ('<form class="pm121-form" novalidate data-pm121-api="%s"><fieldset><legend>L’assistant peut lire</legend>'
                '<label class="pm121-choix"><input type="radio" name="mode" value="dossier"%s> Un dossier : <select name="dossier" aria-label="Dossier">%s</select></label>'
                '<label class="pm121-choix"><input type="radio" name="mode" value="boite"%s> Une boîte ou un dossier de la messagerie dédié : '
                '<input type="text" name="boite" maxlength="120" value="%s" placeholder="AxiorHub" aria-label="Nom de la boîte ou du dossier"></label>'
                '<label class="pm121-choix"><input type="radio" name="mode" value="tout"%s> Toute la messagerie (déconseillé)</label>'
                '<label class="pm121-confirme"><input type="checkbox" name="confirme" value="1"> Je confirme : l’assistant pourra lire tous les courriels du cabinet</label>'
                '</fieldset><button class="ax-btn" type="submit">Enregistrer</button><p class="pm121-message" role="status"></p></form>') % (
            e(prefix + '/api440/m5689/preferences/perimetre', quote=True), coche('dossier'), _options_dossiers(desk, per['dossier']), coche('boite'),
            e(per['boite'], quote=True), coche('tout'))
    else:
        form = '<p class="ax-muted">Seul l’administrateur du cabinet modifie ce réglage.</p>'
    carte2 = ('<section class="ax-card pm121-carte" id="perimetre" aria-labelledby="pm121-pe-titre"><h2 id="pm121-pe-titre">Ce que l’assistant peut lire</h2>'
              '<p>Un périmètre étroit : un dossier, ou une boîte ou un dossier de la messagerie réservé à l’assistant. Jamais toute la messagerie par '
              'défaut.</p>%s%s</section>') % (actuel, form)
    carte3 = ('<section class="ax-card pm121-carte" id="regle" aria-labelledby="pm121-re-titre"><h2 id="pm121-re-titre">Règle fixe</h2>'
              '<p class="pm121-regle"><strong>%s</strong></p><p class="ax-muted">%s</p>'
              '<p><a href="%s">Ce que le logiciel a retenu de vous</a></p></section>') % (e(pm.REGLE_FIXE), e(pm.REGLE_AIDE), e(prefix + PAGE_RETENU, quote=True))
    return ('<div class="pm121" data-pm121><header class="pm121-tete"><h1>Préréglages du cabinet</h1>'
            '<p class="ax-muted">Des réglages pensés pour votre métier, pas des paramètres d’IA : chacun reste modifiable ensuite.</p></header>%s%s%s</div>') % (carte1, carte2, carte3)


def _element_html(x, prefix, desk, actif):
    ident = e(x['id'], quote=True)
    morceaux = ['<span>%s</span>%s' % (e(x['portee_libelle']), (' : <strong>%s</strong>' % e(x['dossier_libelle'])) if x['dossier'] else '')]
    morceaux += ['<span>%s</span>' % e(v) for v in (x['origine'], x.get('categorie') or '') if v]
    if x.get('appris'):
        morceaux.append('<span>constaté</span> <span data-q121-occurrences>%d</span> <span>fois</span>' % int(x['appris'].get('occurrences') or 0))
    meta = '<span class="pm121-sep" aria-hidden="true"> · </span>'.join(morceaux)
    if not x['modifiable']:
        actions = '<p class="ax-muted">Modifiable par l’administrateur ou une personne qui a le droit de valider.</p>'
    elif x.get('etat') == 'proposee':
        actions = _actions_proposee(x, prefix, desk)
    elif actif:
        choix = ''.join('<option value="%s">%s</option>' % (k, e(pm.PORTEES[k])) for k in x['portees'] if k != x['portee'] or k == 'dossier')
        actions = ('<details class="pm121-corriger"><summary>Corriger</summary><form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger>'
                   '<input type="hidden" name="id" value="%s"><input type="hidden" name="action" value="corriger"><input type="hidden" name="version" value="%s">'
                   '<label>Texte <textarea name="texte" rows="2" maxlength="1000">%s</textarea></label><button class="ax-btn" type="submit">Enregistrer la correction</button>'
                   '<p class="pm121-message" role="status"></p></form></details>'
                   '<details class="pm121-portee"><summary>Portée</summary><form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger>'
                   '<input type="hidden" name="id" value="%s"><input type="hidden" name="action" value="portee"><input type="hidden" name="version" value="%s">'
                   '<label>Nouvelle portée <select name="portee">%s</select></label> <label>Dossier <select name="dossier">%s</select></label> '
                   '<button class="ax-btn" type="submit">Changer la portée</button><p class="pm121-message" role="status"></p></form></details>'
                   '<form class="pm121-form pm121-retirer" data-pm121-api="%s" data-pm121-recharger><input type="hidden" name="id" value="%s">'
                   '<input type="hidden" name="action" value="retirer"><input type="hidden" name="version" value="%s">'
                   '<button class="ax-btn ghost" type="submit">Retirer</button><p class="pm121-message" role="status"></p></form>') % (
            e(prefix + '/api440/m5689/preferences/retenu', quote=True), ident, x['version'], e(x['texte']),
            e(prefix + '/api440/m5689/preferences/retenu', quote=True), ident, x['version'], choix, _options_dossiers(desk, x['dossier']),
            e(prefix + '/api440/m5689/preferences/retenu', quote=True), ident, x['version'])
    else:
        actions = ('<form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger><input type="hidden" name="id" value="%s">'
                   '<input type="hidden" name="action" value="retablir"><input type="hidden" name="version" value="%s">'
                   '<button class="ax-btn ghost" type="submit">Rétablir</button><p class="pm121-message" role="status"></p></form>') % (
            e(prefix + '/api440/m5689/preferences/retenu', quote=True), ident, x['version'])
    from .apprentissage56122 import fiche_html   # 5.6.122 (HV13) : auteur, champ, source et date de réexamen d'une règle du cabinet
    fiche = fiche_html(x, prefix) if x.get('modifiable') else ''
    return '<li class="pm121-pref" data-pm121-pref="%s"><p class="pm121-texte">%s</p><p class="pm121-meta">%s</p>%s%s</li>' % (ident, e(x['texte']), meta, fiche, actions)


def _actions_proposee(x, prefix, desk):
    """Préférence apprise proposée (mode « après votre accord ») : Appliquer, Écarter, Corriger, Portée."""
    api_ = e(prefix + '/api440/m5689/preferences/retenu', quote=True)
    ident = e(x['id'], quote=True)
    choix = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == x['portee'] else '', e(pm.PORTEES[k])) for k in x['portees'])
    return ('<form class="pm121-form q121-appliquer" data-pm121-api="%s" data-pm121-recharger><input type="hidden" name="id" value="%s">'
            '<input type="hidden" name="action" value="appliquer"><input type="hidden" name="version" value="%s">'
            '<button class="ax-btn" type="submit">Appliquer</button><p class="pm121-message" role="status"></p></form>'
            '<form class="pm121-form pm121-retirer" data-pm121-api="%s" data-pm121-recharger><input type="hidden" name="id" value="%s">'
            '<input type="hidden" name="action" value="retirer"><input type="hidden" name="version" value="%s">'
            '<button class="ax-btn ghost" type="submit">Écarter</button><p class="pm121-message" role="status"></p></form>'
            '<details class="pm121-corriger"><summary>Corriger</summary><form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger>'
            '<input type="hidden" name="id" value="%s"><input type="hidden" name="action" value="corriger"><input type="hidden" name="version" value="%s">'
            '<label>Texte <textarea name="texte" rows="2" maxlength="1000">%s</textarea></label><button class="ax-btn" type="submit">Enregistrer la correction</button>'
            '<p class="pm121-message" role="status"></p></form></details>'
            '<details class="pm121-portee"><summary>Portée</summary><form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger>'
            '<input type="hidden" name="id" value="%s"><input type="hidden" name="action" value="portee"><input type="hidden" name="version" value="%s">'
            '<label>Nouvelle portée <select name="portee">%s</select></label> <label>Dossier <select name="dossier">%s</select></label> '
            '<button class="ax-btn" type="submit">Changer la portée</button><p class="pm121-message" role="status"></p></form></details>') % (
        api_, ident, x['version'], api_, ident, x['version'], api_, ident, x['version'], e(x['texte']), api_, ident, x['version'], choix,
        _options_dossiers(desk, x['dossier']))


def _progres_html(p):
    """Indicateur discret (SV5) : chaque morceau fixe dans sa balise (traduit à la sortie), le nombre et la date à part. 5.6.122 (HV0.3) : la
    hausse et la stabilité s'affichent aussi (une hausse n'est jamais tue)."""
    if not p:
        return ''
    jour = p['depuis'][8:10] + '/' + p['depuis'][5:7] + '/' + p['depuis'][:4]
    sens = p.get('tendance') or 'baisse'
    date = '<time datetime="%s">%s</time>' % (e(p['depuis'], quote=True), e(jour))
    if sens == 'baisse':
        corps = '<span>Vos corrections ont baissé de</span> <strong>%d %%</strong> <span>depuis le</span> %s.' % (int(p['baisse_pct']), date)
    elif sens == 'hausse' and p.get('hausse_pct') is not None:
        corps = '<span>Vos corrections ont augmenté de</span> <strong>%d %%</strong> <span>depuis le</span> %s.' % (int(p['hausse_pct']), date)
    elif sens == 'hausse':
        corps = '<span>Vos corrections ont augmenté depuis le</span> %s.' % date
    else:
        corps = '<span>Vos corrections sont stables depuis le</span> %s.' % date
    return '<p class="ax-muted q121-progres" data-q121-progres="%s" role="status">%s</p>' % (e(sens, quote=True), corps)


def progres_ligne_html(desk, prefix, owner):
    """Indicateur discret pour Aujourd'hui (raccord du lot SVB) : une ligne, seulement avec assez de données (baisse, hausse ou stabilité) ; sinon ''."""
    try:
        from .qualite56121 import progres
        p = progres(desk, owner)
    except Exception:   # noqa: BLE001
        return ''
    if not p:
        return ''
    return _progres_html(p).replace('</p>', ' <a href="%s">Ce que le logiciel a retenu de vous</a></p>' % e(prefix + PAGE_RETENU, quote=True))


def _qualite_html(desk, prefix, owner, role):
    """Qualité des brouillons (SV5) et réglages de l'apprentissage (SV4) ; administrateur : tout le cabinet et le formulaire."""
    from . import qualite56121 as qa
    admin = role == 'administrateur'
    lignes = []
    tend = {t['travail']: t for t in qa.tendances(desk, None if admin else owner)}   # 5.6.122 (HV0.3) : tendance et corrections de fond
    sens_lib = {'baisse': 'En baisse', 'hausse': 'En hausse', 'stable': 'Stable'}
    for m in qa.mesures(desk, None if admin else owner):
        taux = '—' if m['taux'] is None else '%d %%' % round(100 * m['taux'])
        corr = '—' if m['distance_mediane'] is None else '%d %%' % round(100 * m['distance_mediane'])
        t = tend.get(m['travail']) or {}
        sens = sens_lib.get(t.get('tendance') or '', '—')
        fond = '—' if t.get('fond_apres') is None else ('%d → %d' % (t['fond_avant'] or 0, t['fond_apres']) if t.get('fond_avant') is not None else '%d' % t['fond_apres'])
        lignes.append('<tr data-q121-travail="%s"><th scope="row">%s</th><td>%d</td><td>%d</td><td>%s</td><td>%s</td><td>%s</td>'
                      '<td data-q122-tendance="%s">%s</td><td data-q122-fond>%s</td></tr>' % (
            e(m['travail'], quote=True), e(m['libelle']), m['prets'], m['utilises'], e(taux), e(qa.delai_lisible(m['delai_median_s'])), e(corr),
            e(t.get('tendance') or '', quote=True), e(sens), e(fond)))
    tableau = ('<table class="pm121-table q121-mesures"><thead><tr><th scope="col">Travail</th><th scope="col">Brouillons prêts</th>'
               '<th scope="col">Utilisés</th><th scope="col">Taux d’utilisation</th><th scope="col">Délai médian</th><th scope="col">Correction médiane</th>'
               '<th scope="col">Tendance</th><th scope="col">Corrections de fond (début → fin)</th></tr></thead><tbody>%s</tbody></table>') % ''.join(lignes)
    portee = 'Tout le cabinet, 90 derniers jours.' if admin else 'Vos brouillons, 90 derniers jours.'
    carte1 = ('<section class="ax-card pm121-carte q121-carte" id="q121-qualite" aria-labelledby="q121-qu-titre"><h2 id="q121-qu-titre">Qualité des brouillons</h2>'
              '<p class="ax-muted"><span>%s</span> <span>Mesuré sur ce poste : temps entre le brouillon prêt et son utilisation, part du texte corrigée, '
              'brouillons réellement utilisés.</span> <span>Corrections de fond : montants, dates et délais, références juridiques et négations '
              'modifiés par vous, une retouche minime pouvant corriger une erreur grave.</span></p>%s</section>') % (e(portee), tableau)
    reg = qa.reglages(desk)
    ent = qa.proposition_entrainement(desk)
    if admin:
        options = ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if reg['application'] == k else '', e(v)) for k, v in qa.APPLICATIONS.items())
        corps = ('<form class="pm121-form" novalidate data-pm121-api="%s" data-pm121-recharger>'
                 '<label>Occurrences concordantes avant d’apprendre <input type="number" name="seuil" min="2" max="20" value="%d"></label>'
                 '<label>Préférences apprises <select name="application">%s</select></label>'
                 '<label>Exemples avant de proposer un entraînement <input type="number" name="seuil_entrainement" min="20" max="10000" value="%d"></label>'
                 '<button class="ax-btn" type="submit">Enregistrer</button><p class="pm121-message" role="status"></p></form>') % (
            e(prefix + '/api440/m5689/preferences/apprentissage', quote=True), reg['seuil'], options, reg['seuil_entrainement'])
        if ent['proposer']:
            corps += ('<p class="pm121-etat" data-q121-entrainement><span>Exemples validés disponibles :</span> <strong>%d</strong>. '
                      '<span>Un modèle adapté au style du cabinet peut être entraîné (facultatif, rien n’est lancé sans vous).</span> '
                      '<a href="%s">Voir l’entraînement</a></p>') % (ent['exemples'], e(prefix + '/parametres?rubrique=ia#m118-installation', quote=True))
        else:
            corps += ('<p class="ax-muted" data-q121-entrainement><span>Entraînement d’un modèle : proposé à partir de</span> <strong>%d</strong> '
                      '<span>exemples validés.</span> <span>Aujourd’hui :</span> <strong>%d</strong>.</p>') % (ent['seuil'], ent['exemples'])
    else:
        corps = ('<p class="ax-muted"><span>Une préférence est apprise après</span> <strong>%d</strong> <span>corrections concordantes.</span> '
                 '<span>%s</span></p>') % (reg['seuil'], e(qa.APPLICATIONS[reg['application']]))
    carte2 = ('<section class="ax-card pm121-carte q121-carte" id="q121-reglages" aria-labelledby="q121-re-titre"><h2 id="q121-re-titre">Apprentissage</h2>'
              '<p class="ax-muted">Chaque brouillon corrigé puis utilisé est comparé à sa version finale : les corrections qui reviennent deviennent des '
              'préférences, affichées ici et retirables. Tout reste sur ce poste ; aucun modèle n’est entraîné.</p>%s</section>') % corps
    return carte1 + carte2


def retenu_html(desk, prefix, owner, role):
    from .consignes133 import html as contraires      # 5.6.133 (COR-02)
    r = pm.retenu(desk, owner, role, _masques(desk, owner, role))
    actives = ''.join(_element_html(x, prefix, desk, True) for x in r['actives']) or '<li class="ax-muted" data-pm121-vide>Rien n’a encore été retenu.</li>'
    retirees = ''.join(_element_html(x, prefix, desk, False) for x in r['retirees'])
    attente = ''
    if r['en_attente']:
        attente = '<p class="pm121-etat">%s <a href="%s">Les décider</a></p>' % (
            e('1 proposition « À retenir ? » attend votre décision.' if r['en_attente'] == 1 else '%d propositions « À retenir ? » attendent votre décision.' % r['en_attente']),
            e(prefix + '/aujourdhui?affichage=complet', quote=True))
    proposees = ''.join(_element_html(x, prefix, desk, False) for x in r.get('proposees') or [])
    if proposees:
        proposees = ('<section class="ax-card pm121-carte q121-carte" id="q121-proposees" aria-labelledby="q121-pr-titre"><h2 id="q121-pr-titre">Proposées à partir '
                     'de vos corrections</h2><p class="ax-muted">Elles ne s’appliquent qu’après « Appliquer ».</p><ul class="pm121-liste">%s</ul></section>') % proposees
    return ('<div class="pm121" data-pm121><header class="pm121-tete"><h1>Ce que le logiciel a retenu de vous</h1>'
            '<p class="ax-muted">Votre style, les corrections apprises et les consignes permanentes. Les corrections qui reviennent dans vos brouillons '
            'deviennent des préférences, affichées ici ; chaque préférence se corrige ou se retire, et sa portée (ce dossier, tout le cabinet, vous seulement) '
            'se change.</p>%s</header>%s'
            '<section class="ax-card pm121-carte" aria-labelledby="pm121-ac-titre"><h2 id="pm121-ac-titre">Préférences retenues</h2><ul class="pm121-liste">%s</ul></section>'
            '%s%s%s<section class="ax-card pm121-carte" aria-labelledby="pm121-fi-titre"><h2 id="pm121-fi-titre">Règle fixe</h2><p><strong>%s</strong></p>'
            '<p class="ax-muted">%s</p></section></div>') % (
        _progres_html(r.get('progres')), attente + contraires(r['actives'], prefix), actives,
        ('<section class="ax-card pm121-carte" aria-labelledby="pm121-rt-titre"><h2 id="pm121-rt-titre">Retirées</h2><ul class="pm121-liste">%s</ul></section>' % retirees)
        if retirees else '', proposees, _qualite_html(desk, prefix, owner, role), e(pm.REGLE_FIXE), e(pm.REGLE_AIDE))


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .shell501 import BUNDLE
    from .web440 import page_out
    from .web567 import actor
    owner, role = actor(env)
    desk = Desk(cfg)
    try:
        if path == PAGE_RETENU:
            titre, corps = 'Ce que le logiciel a retenu de vous', retenu_html(desk, prefix, owner, role)
        else:
            titre, corps = 'Préréglages du cabinet', prereglages_html(desk, prefix, owner, role)
    finally:
        desk.db.close()
    head = '<script defer src="%s/static/%s"></script>' % (e(prefix, quote=True), SCRIPT)
    if FEUILLE not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/%s">' % (e(prefix, quote=True), FEUILLE)
    out = page_out(shell(titre, corps, prefix, auth['csrf'], path, head=head))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out

"""5.6.120 (lot QB) : routes ``/api440/m56120/qb/*`` et cartes de l'onglet Juridiction d'un dossier québécois.

Cartes (montées par ``juridiction56120.montage_fiche``, après le profil territorial ; ne lèvent jamais) :
- « Délais (registre québécois) » : moteur du dossier, règles avec leur source, leur période et leur qualification, calcul d'une échéance,
  échéances (à vérifier, calculée, confirmée), ordonnances du dossier (protocole de l'instance, jugement) qui priment ;
- « Actes et dépôt au greffe » : circuit du dossier (Lexius ou Greffe numérique, périmètre, formats, restrictions, points à revérifier), actes
  et leurs états avec leurs preuves (préparé → signé → signifié ou notifié → soumis → accepté → justificatif), retour en arrière motivé ;
- « Ouverture de mandat » : client, représentant autorisé, tiers concerné, périmètre, conditions et honoraires ; identité et informations
  financières (accès propres, consultation journalisée) ; conflits et consentement ; cloisonnement ;
- « Modèles d'actes québécois » : trames de la bibliothèque unique avec leur qualification (expérimentales sans relecteur).
Un dossier de droit français n'a aucune de ces cartes (rien ne change pour lui). Formulaires ``d97-form`` (JSON, CSRF, clé d'idempotence).

Routes (lectures : trois rôles ; écritures : rôle relu par chaque service) : GET ``regles``, ``bibliotheque``, ``dossier/<id>``,
``delais/apercu/<id>?regle=&date=`` ; POST ``delais/calculer/<id>``, ``delais/confirmer/<id>``, ``ordonnance/<id>``, ``ordonnance/retirer/<id>``,
``acte/<id>``, ``acte/etat/<id>``, ``acte/retour/<id>``, ``mandat/<id>``, ``sensible/<id>``, ``sensibles/lire/<id>``, ``conflits/<id>``,
``conflits/decision/<id>``, ``cloisonnement/<id>``, ``cloisonnement/lever/<id>``. Réponses ``no-store`` ; refus lisibles (table ``MESSAGES``
de chaque module).
"""
from html import escape as e
import json
import secrets
from urllib.parse import quote, unquote

from .common import Stop

PREFIXE = 'm56120/qb/'
LECTURES = ('regles', 'bibliotheque', 'dossier', 'delais/apercu')
ECRITURES = {'delais/calculer': ('administrateur', 'avocat', 'assistant'), 'delais/confirmer': ('administrateur', 'avocat'),
             'ordonnance': ('administrateur', 'avocat', 'assistant'), 'ordonnance/retirer': ('administrateur', 'avocat'),
             'acte': ('administrateur', 'avocat', 'assistant'), 'acte/etat': ('administrateur', 'avocat', 'assistant'),
             'acte/retour': ('administrateur', 'avocat'), 'mandat': ('administrateur', 'avocat', 'assistant'),
             'sensible': ('administrateur', 'avocat'), 'sensibles/lire': ('administrateur', 'avocat'),
             'conflits': ('administrateur', 'avocat', 'assistant'), 'conflits/decision': ('administrateur', 'avocat'),
             'cloisonnement': ('administrateur', 'avocat'), 'cloisonnement/lever': ('administrateur', 'avocat')}
ROLES = ('administrateur', 'avocat', 'assistant')
STATUTS = {'role_insuffisant': '403 Forbidden', 'validation_avocat_requise': '403 Forbidden', 'acces_sensible_refuse': '403 Forbidden',
           'origine_ou_csrf_refuse': '403 Forbidden', 'introuvable': '404 Not Found', 'route_inconnue': '404 Not Found', 'acte_introuvable': '404 Not Found',
           'echeance_introuvable': '404 Not Found', 'ordonnance_introuvable': '404 Not Found', 'version_perimee': '409 Conflict',
           'cle_reutilisee': '409 Conflict', 'requete_trop_longue': '413 Payload Too Large'}
MESSAGES = {'route_inconnue': 'Route inconnue.', 'introuvable': 'Dossier introuvable, ou non accessible avec vos droits.',
            'requete_trop_longue': 'Demande trop longue.', 'origine_ou_csrf_refuse': 'Session expirée ou origine refusée : rechargez la page.'}


def message(code):
    from . import actes_qc56120 as A, bibliotheque_qc56120 as B, delais_qc56120 as Q, mandat_qc56120 as M
    for table in (MESSAGES, Q.MESSAGES, A.MESSAGES, M.MESSAGES, B.MESSAGES):
        if code in table:
            return table[code]
    from .erreurs5634 import explain
    return explain(code)


def _action(name):
    reste = str(name or '').split('?', 1)[0]
    if not reste.startswith(PREFIXE):
        return '', ''
    reste = reste[len(PREFIXE):].strip('/')
    for act in sorted(list(LECTURES) + list(ECRITURES), key=len, reverse=True):
        if reste == act or reste.startswith(act + '/'):
            return act, unquote(reste[len(act):].strip('/'))
    return reste, ''


def allowed(role, method, api_):
    action, _ = _action(api_)
    if role not in ROLES or not action:
        return False
    if method in ('GET', 'HEAD'):
        return action in LECTURES
    return method == 'POST' and role in ECRITURES.get(action, ())


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from . import actes_qc56120 as A, bibliotheque_qc56120 as B, delais_qc56120 as Q, mandat_qc56120 as M
    owner, role = actor(env)
    acteur = (owner, role)

    def out(data, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        action, mid = _action(name)
        if action not in LECTURES and action not in ECRITURES:
            raise Stop('route_inconnue')
        if not allowed(role, method, name):
            raise Stop('validation_avocat_requise' if role in ROLES else 'role_insuffisant')
        args = args or {}
        if method in ('GET', 'HEAD'):
            if action == 'regles':
                return out(Q.regles_publiques())
            if action == 'bibliotheque':
                return out({'trames': B.catalogue(desk)})
            from .juridiction56120 import _acces_dossier
            mid = _acces_dossier(desk, owner, role, mid)
            if action == 'delais/apercu':
                return out(Q.calculer(desk, mid, str(args.get('regle') or ''), str(args.get('date') or ''), str(args.get('ordonnance') or '')))
            return out(etat_dossier(desk, acteur, mid))
        length = str(env.get('CONTENT_LENGTH') or '0')
        if length.isdigit() and int(length) > 40000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth)
        fonctions = {'delais/calculer': Q.enregistrer, 'delais/confirmer': Q.confirmer, 'ordonnance': Q.ajouter_ordonnance,
                     'ordonnance/retirer': Q.retirer_ordonnance, 'acte': A.creer, 'acte/etat': A.changer_etat, 'acte/retour': A.revenir,
                     'mandat': M.enregistrer_mandat, 'sensible': M.ajouter_sensible, 'conflits': M.verifier_conflits,
                     'conflits/decision': M.decider_conflits, 'cloisonnement': M.cloisonner, 'cloisonnement/lever': M.lever}
        if action == 'sensibles/lire':
            return out(M.lire_sensibles(desk, acteur, mid))
        res = fonctions[action](desk, acteur, mid, data)
        if isinstance(res, dict) and 'message' not in res:
            res = {**res, 'message': 'Enregistré.'}
        return out(res)
    except Stop as ex:
        code = str(ex).split(':')[0]
        corps = {'error': code, 'message': message(code)}
        if isinstance(getattr(ex, 'champs', None), dict) and ex.champs:
            corps['champs'] = ex.champs
        return out(corps, STATUTS.get(code, '422 Unprocessable Entity'))


def etat_dossier(desk, acteur, mid):
    """Tout l'état québécois d'un dossier (lecture seule ; aucune information sensible, seulement leur nombre)."""
    from . import actes_qc56120 as A, bibliotheque_qc56120 as B, delais_qc56120 as Q, mandat_qc56120 as M
    from .vocabulaire_qc56120 import masques
    m = Q.moteur(desk, mid)
    out = {'moteur': m, 'masques': list(masques(desk, mid))}
    if m['moteur'] == 'FR':
        return out
    out.update(regles=Q.regles_applicables(desk, mid), echeances=Q.liste(desk, mid), ordonnances=Q.ordonnances(desk, mid, toutes=True),
               circuit=A.circuit(desk, mid), actes=A.liste(desk, mid), mandat=M.mandat(desk, mid), manquants_mandat=M.manquants(desk, mid),
               sensibles=M.sensibles_compte(desk, mid), conflits=M.derniere_verification(desk, mid), cloisonnements=M.cloisonnements(desk, mid),
               bibliotheque=B.catalogue(desk))
    return out


# ------------------------------------------------------------------------------------------------ écrans
def _api(route, mid):
    return PREFIXE + route + '/' + quote(str(mid), safe='')


def _form(api_, champs, bouton, classe='', confirmer=''):
    return ('<form class="d97-form qb-form %s" data-d97-api="%s" data-d97-apres="recharger" novalidate%s><input type="hidden" name="cle" value="%s">%s'
            '<div class="d98-actions"><button class="ax-btn%s" type="submit">%s</button><span class="d97-statut" role="status" aria-live="polite"></span></div>'
            '</form>') % (e(classe, quote=True), e(api_, quote=True), (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '',
                          secrets.token_hex(12), champs, ' ghost' if 'qb-mini' in classe else '', e(bouton))


def _champ(lib, nom, valeur='', type_='text', maxi=200, aide='', attrs=''):
    aid = ('qb-aide-' + nom + secrets.token_hex(3)) if aide else ''
    return ('<label class="d98-champ">%s<input type="%s" name="%s" value="%s" maxlength="%d"%s%s><span class="d97-erreur" data-erreur="%s" role="alert"></span>'
            '%s</label>') % (e(lib), type_, e(nom, quote=True), e(str(valeur or ''), quote=True), maxi, (' aria-describedby="%s"' % aid) if aid else '',
                             attrs, e(nom, quote=True), ('<small class="ax-muted" id="%s">%s</small>' % (aid, e(aide))) if aide else '')


def _zone(lib, nom, valeur='', maxi=2000):
    return ('<label class="d98-champ d98-large">%s<textarea name="%s" rows="3" maxlength="%d">%s</textarea><span class="d97-erreur" data-erreur="%s" '
            'role="alert"></span></label>') % (e(lib), e(nom, quote=True), maxi, e(str(valeur or '')), e(nom, quote=True))


def _select(lib, nom, options, actuel='', vide='— choisir —'):
    opts = ('<option value="">%s</option>' % e(vide)) if vide is not None else ''
    opts += ''.join('<option value="%s"%s>%s</option>' % (e(k, quote=True), ' selected' if k == actuel else '', e(v)) for k, v in options.items())
    return ('<label class="d98-champ">%s<select name="%s">%s</select><span class="d97-erreur" data-erreur="%s" role="alert"></span></label>') % (
        e(lib), e(nom, quote=True), opts, e(nom, quote=True))


def _case(lib, nom, coche=False):
    return '<label class="d98-case"><input type="checkbox" name="%s" value="1"%s> %s</label>' % (e(nom, quote=True), ' checked' if coche else '', e(lib))


def _liste(items):
    items = [x for x in items if x]
    return ('<ul class="qb-liste">%s</ul>' % ''.join('<li>%s</li>' % e(x) for x in items)) if items else ''


def _carte(ident, titre, corps, sous=''):
    return ('<section class="d79-card qb-carte" id="%s" aria-labelledby="%s-t"><div class="d79-card-head"><h2 id="%s-t">%s</h2></div>%s%s</section>') % (
        ident, ident, ident, e(titre), ('<p class="ax-muted">%s</p>' % e(sous)) if sous else '', corps)


def _carte_delais(desk, a, mid, moteur):
    from . import delais_qc56120 as Q
    data = Q.ressource()
    regles = Q.regles_applicables(desk, mid)
    lignes = ''.join('<tr data-qb-regle="%s"><th scope="row">%s</th><td>%s</td><td>%s → %s</td><td>%s</td></tr>' % (
        e(r['id'], quote=True), e(r['libelle']), e(' ; '.join(r['sources'])), e(r['periode'].get('debut') or '…'), e(r['periode'].get('fin') or 'en vigueur'),
        e(('Source qualifiée' if r['qualifiee'] else 'À vérifier : ' + r['motif_non_qualifiee']) + ('' if r['applicable'] else ' — ' + r['motif'])))
        for r in regles)
    tableau = ('<div class="d79-tablewrap"><table class="vf-table qb-table"><caption>Registre des règles (vérifié le %s)</caption><thead><tr><th scope="col">Règle</th>'
               '<th scope="col">Source</th><th scope="col">Période</th><th scope="col">Statut</th></tr></thead><tbody>%s</tbody></table></div>') % (
        e(data['verifie_le']), lignes)
    etat = ('<p data-qb-moteur="CA-QC" data-qb-confirme="%s">%s</p>' % ('1' if moteur['confirme'] else '0', e(
        'Droit du dossier confirmé : droit québécois.' if moteur['confirme'] else
        'Droit du dossier non confirmé (droit du cabinet par défaut) : toute date reste « à vérifier » tant qu’il n’est pas confirmé dans le profil territorial.')))
    calc = ''
    if a.role in Q.ROLES:
        options = {r['id']: r['libelle'] for r in regles if r['applicable']}
        calc = '<details class="qb-details" open><summary>Calculer une échéance</summary>%s</details>' % _form(
            _api('delais/calculer', mid), '<div class="d98-grille">%s%s</div>' % (_select('Règle du registre', 'regle', options),
                                                                                 _champ('Date de l’événement (AAAA-MM-JJ)', 'date_evenement', '', 'date', 10)),
            'Calculer et inscrire')
    echeances = ''
    for x in Q.liste(desk, mid):
        c = x['calcul']
        date_txt = ('À vérifier : %s (date indicative, non confirmée)' % x['date_libelle']) if x['statut'] == 'a_verifier' and x['date_calculee'] else \
            ('À vérifier : aucune date' if x['statut'] in ('a_verifier', 'hors_periode') and not x['date_calculee'] else '%s — %s' % (x.get('date_libelle', ''), x['statut_libelle']))
        actions = ''
        if x['statut'] == 'calculee' and a.role in Q.VALIDEURS:
            actions = _form(_api('delais/confirmer', mid), '<input type="hidden" name="id" value="%s"><input type="hidden" name="version" value="%d">' % (
                e(x['id'], quote=True), x['revision']), 'Confirmer cette date', 'qb-mini')
        regle = (c.get('regle') or {}).get('libelle') or ('Ordonnance du dossier' if c.get('origine') == 'ordonnance' else '')
        echeances += ('<li class="qb-echeance" data-qb-echeance="%s" data-qb-statut="%s"><strong>%s</strong> <span>%s</span>%s%s%s<details><summary>Étapes et '
                      'sources</summary><ol>%s</ol>%s</details>%s</li>') % (
            e(x['id'], quote=True), e(x['statut'], quote=True), e(regle), e(date_txt),
            ('<p class="qb-origine" data-qb-origine="ordonnance">Ordonnance du dossier : elle prime sur la règle.</p>' if c.get('origine') == 'ordonnance' else ''),
            _liste(c.get('motifs') or []), _liste(c.get('questions') or []), ''.join('<li>%s</li>' % e(s) for s in c.get('etapes') or []),
            _liste(['Sources : ' + ' ; '.join(c.get('sources') or [])] + list(c.get('notes') or []) + list(c.get('exceptions') or [])), actions)
    echeances = '<ul class="qb-echeances">%s</ul>' % (echeances or '<li class="ax-muted">Aucune échéance calculée.</li>')
    ords = ''
    for o in Q.ordonnances(desk, mid, toutes=True):
        fixe = ('date fixée : ' + o['date_fixee']) if o['mode'] == 'date' else ('délai : %d %s' % (o['nombre'], o['unite']))
        retirer = ''
        if o['actif'] and a.role in Q.VALIDEURS:
            retirer = '<details><summary>Retirer</summary>%s</details>' % _form(
                _api('ordonnance/retirer', mid), '<input type="hidden" name="id" value="%s"><input type="hidden" name="version" value="%d">%s' % (
                    e(o['id'], quote=True), o['revision'], _champ('Motif (obligatoire)', 'motif', '', 'text', 500)), 'Retirer l’ordonnance', 'qb-mini')
        ords += '<li data-qb-ordonnance="%s">%s du %s — %s — %s%s%s</li>' % (
            e(o['id'], quote=True), e(Q.TYPES_ORDONNANCE.get(o['type'], o['type'])), e(o['date_ordonnance']), e(data['objets'].get(o['objet'], 'autre objet')), e(fixe),
            '' if o['actif'] else e(' — retirée (%s)' % o['motif_retrait']), retirer)
    ajout = ''
    if a.role in Q.ROLES:
        ajout = '<details class="qb-details"><summary>Inscrire une ordonnance du dossier</summary>%s</details>' % _form(
            _api('ordonnance', mid), '<div class="d98-grille">%s%s%s%s%s%s%s%s%s%s</div>' % (
                _select('Type', 'type', Q.TYPES_ORDONNANCE), _select('Ce qu’elle fixe', 'objet', {**data['objets'], 'autre': 'Autre échéance'}),
                _champ('Date de l’ordonnance', 'date_ordonnance', '', 'date', 10), _select('Forme', 'mode', Q.MODES),
                _champ('Date fixée (si date)', 'date_fixee', '', 'date', 10), _champ('Délai (nombre, si délai)', 'nombre', '', 'number', 4),
                _select('Unité (si délai)', 'unite', Q.UNITES), _champ('Départ du délai (si délai)', 'date_depart', '', 'date', 10),
                _champ('Pièce du dossier (chemin ou cote)', 'piece', '', 'text', 400, 'Sans pièce, l’échéance reste « à vérifier ».'),
                _champ('Référence', 'reference', '', 'text', 200)), 'Inscrire l’ordonnance')
    corps = (etat + tableau + _liste([data['avertissement']]) + calc + '<h3>Échéances</h3>' + echeances +
             '<h3>Ordonnances du dossier</h3><ul class="qb-ordonnances">%s</ul>' % (ords or '<li class="ax-muted">Aucune ordonnance inscrite.</li>') + ajout)
    return _carte('qb-delais', 'Délais (registre québécois)', corps, 'Calcul selon le Code de procédure civile du Québec (art. 82 et 83) ; les périodes où '
                  'les tribunaux ne siègent pas ne suspendent pas les délais. Aucun modèle d’IA n’intervient.')


def _champs_etat(cible):
    from . import actes_qc56120 as A
    base = _champ('Date de la preuve', 'date', '', 'date', 10)
    if cible == 'signifie':
        return _select('Mode', 'mode', A.MODES_NOTIFICATION) + _champ('Preuve (procès-verbal de signification, bordereau d’envoi, accusé de réception)', 'piece',
                                                                       '', 'text', 400) + _champ('Motif (si sans objet)', 'motif', '', 'text', 500) + base
    if cible == 'soumis':
        return (_champ('Confirmation de soumission (pièce du dossier)', 'piece', '', 'text', 400) +
                _champ('ou envoi préparé (identifiant pe-…)', 'envoi', '', 'text', 40, 'Envoi préparé dans « Dépôts au greffe » dont la confirmation est enregistrée.') + base)
    if cible == 'accepte':
        return (_select('Nature de la preuve d’acceptation', 'nature', A.NATURES_ACCEPTATION) +
                _champ('Preuve d’acceptation du greffe (pièce du dossier)', 'piece', '', 'text', 400, 'Distincte de la confirmation de soumission.') + base)
    lib = {'signe': 'Document signé (pièce du dossier)', 'justificatif': 'Justificatif conservé (chemin dans le dossier)'}.get(cible, 'Pièce')
    return _champ(lib, 'piece', '', 'text', 400) + base


def _carte_actes(desk, a, mid):
    from . import actes_qc56120 as A
    c = A.circuit(desk, mid)
    infos = [c.get('motif')] + list(c.get('questions') or [])
    detail = ''
    if c.get('circuit') in A.CIRCUITS:
        detail = ('<dl class="qb-dl"><div><dt>Périmètre</dt><dd>%s</dd></div><div><dt>Formats</dt><dd>%s</dd></div></dl>%s<p class="ax-muted">À revérifier :</p>%s'
                  '<p><a class="ax-btn ghost" href="%s" target="_blank" rel="noopener noreferrer">Ouvrir le portail (%s)</a></p>') % (
            e(c['perimetre']), e(c['formats']), _liste(c['restrictions']), _liste(c['a_reverifier']), e(A.PORTAIL, quote=True), e(c['libelle']))   # 5.6.124
    circuit = ('<div class="qb-circuit" data-qb-circuit="%s"><h3>Circuit du dossier : %s</h3>%s%s<p class="qb-avert">AxiorHub prépare (texte exact, pièces, '
               'confirmation, accusé) ; le dépôt se fait par vous dans le portail. Aucune API, aucun portail piloté, aucun dépôt sans votre geste.</p></div>') % (
        e(c.get('circuit') or '', quote=True), e(c.get('libelle') or 'à déterminer'), _liste(infos), detail)
    creer = ''
    if a.role in A.ROLES:
        creer = '<details class="qb-details"><summary>Préparer un acte</summary>%s</details>' % _form(
            _api('acte', mid), '<div class="d98-grille">%s%s%s%s</div>' % (
                _champ('Titre de l’acte', 'titre', '', 'text', 200), _champ('Type d’acte (terme repris tel quel)', 'type_acte', '', 'text', 120, attrs=' list="qb-types"'),
                _champ('Pièce (projet)', 'piece', '', 'text', 400), _case('Une signature est nécessaire', 'signature_requise', True)) +
            '<datalist id="qb-types"><option value="Demande introductive d’instance"><option value="Défense"><option value="Déclaration sous serment">'
            '<option value="Liste de pièces"><option value="Mise en demeure"></datalist>', 'Préparer')
    actes = ''
    for x in A.liste(desk, mid):
        etapes = ''
        idx = A.ORDRE.index(x['etat'])
        for i, (k, lib) in enumerate(A.ETATS):
            if k == 'signe' and not x['signature_requise']:
                continue
            classe = 'fait' if i < idx else ('courant' if i == idx else 'a-venir')
            etapes += '<li class="qb-etape qb-%s"%s>%s</li>' % (classe, ' aria-current="step"' if i == idx else '', e(lib.split(' — ')[0]))
        suite = ''
        if x['suivant']:
            suite = '<details class="qb-details"><summary>Passer à : %s</summary>%s</details>' % (e(A.LIBELLES[x['suivant']]), _form(
                _api('acte/etat', mid), '<input type="hidden" name="id" value="%s"><input type="hidden" name="version" value="%d"><input type="hidden" name="etat" '
                'value="%s"><div class="d98-grille">%s</div>' % (e(x['id'], quote=True), x['version'], e(x['suivant'], quote=True), _champs_etat(x['suivant'])),
                'Enregistrer : ' + A.LIBELLES[x['suivant']]))
        retour = ''
        if idx > 0 and a.role in A.VALIDEURS:
            retour = '<details class="qb-details"><summary>Revenir à un état antérieur</summary>%s</details>' % _form(
                _api('acte/retour', mid), '<input type="hidden" name="id" value="%s"><input type="hidden" name="version" value="%d"><div class="d98-grille">%s%s</div>' % (
                    e(x['id'], quote=True), x['version'], _select('État', 'etat', {k: v for k, v in A.ETATS[:idx]}),
                    _champ('Motif (obligatoire, journalisé)', 'motif', '', 'text', 500)), 'Revenir', 'qb-mini')
        journal = ''.join('<li>%s — %s : %s%s%s</li>' % (e(j['quand'][:16].replace('T', ' ')), e(j['auteur']), e(
            {'creation': 'préparé', 'etat': '%s → %s' % (A.LIBELLES.get(j['de'], j['de']), A.LIBELLES.get(j['vers'], j['vers'])),
             'retour': 'retour %s → %s' % (A.LIBELLES.get(j['de'], j['de']), A.LIBELLES.get(j['vers'], j['vers']))}[j['action']]),
            (' — preuve : ' + e(j['preuve'].get('piece') or j['preuve'].get('envoi') or '')) if j['preuve'].get('piece') or j['preuve'].get('envoi') else '',
            (' — motif : ' + e(j['motif'])) if j['motif'] else '') for j in x['journal'])
        actes += ('<li class="qb-acte" data-qb-acte="%s" data-qb-etat="%s"><h3>%s <span class="ax-muted">%s</span></h3><p class="qb-etat-libelle">%s</p>'
                  '<ol class="qb-etapes">%s</ol>%s%s<details><summary>Journal</summary><ul>%s</ul></details></li>') % (
            e(x['id'], quote=True), e(x['etat'], quote=True), e(x['titre']), e(x['type_acte']), e(x['etat_libelle']), etapes, suite, retour, journal)
    corps = circuit + creer + '<ul class="qb-actes">%s</ul>' % (actes or '<li class="ax-muted">Aucun acte préparé.</li>')
    return _carte('qb-actes', 'Actes et dépôt au greffe', corps, 'Une soumission au greffe n’est jamais une acceptation : chaque état porte sa preuve.')


def _carte_mandat(desk, a, mid):
    from . import mandat_qc56120 as M
    m = M.mandat(desk, mid)
    manq = M.manquants(desk, mid)
    corps = ('<p data-qb-manquants="%s">%s</p>' % (e(' | '.join(manq), quote=True), e('À compléter : ' + ', '.join(manq) + '.' if manq else
                                                                                         'Ouverture de mandat complète.')))
    if a.role in M.ROLES:
        corps += '<details class="qb-details"%s><summary>Mandat : client, représentant, tiers, périmètre, honoraires</summary>%s</details>' % (
            ' open' if not m['version'] else '', _form(_api('mandat', mid), '<input type="hidden" name="version" value="%d"><div class="d98-grille">%s</div>' % (
                m['version'], ''.join((
                    _champ('Client', 'client', m['client']), _champ('Type de client (personne physique, société…)', 'client_type', m['client_type']),
                    _champ('Représentant autorisé', 'representant', m['representant']), _champ('Qualité du représentant', 'representant_qualite', m['representant_qualite']),
                    _champ('Preuve du pouvoir (pièce)', 'representant_preuve', m['representant_preuve'], 'text', 400),
                    _champ('Tiers concerné', 'tiers', m['tiers']), _champ('Lien du tiers avec le mandat', 'tiers_lien', m['tiers_lien']),
                    _zone('Parties adverses connues (une par ligne ou séparées par « ; »)', 'adverses', m['adverses']),
                    _case('Mandat à portée limitée', 'portee_limitee', m['portee_limitee']), _zone('Périmètre : services inclus', 'perimetre', m['perimetre']),
                    _zone('Services exclus', 'exclusions', m['exclusions']), _select('Mode d’honoraires', 'mode_honoraires', M.MODES_HONORAIRES, m['mode_honoraires']),
                    _champ('Taux', 'taux', m['taux']), _champ('Forfait', 'forfait', m['forfait']), _champ('Avance demandée', 'avance', m['avance']),
                    _champ('Convention écrite (pièce)', 'convention_piece', m['convention_piece'], 'text', 400),
                    _case('Intérêts convenus par écrit', 'interets_ecrits', m['interets_ecrits']), _champ('Taux d’intérêt convenu', 'interets_taux', m['interets_taux']),
                    _zone('Autres conditions', 'conditions', m['conditions'])))), 'Enregistrer le mandat'))
    compte = M.sensibles_compte(desk, mid)
    corps += '<h3>Identité et informations financières</h3><p data-qb-sensibles="%d">%s</p>' % (sum(compte.values()), e(
        '%d vérification(s) d’identité, %d information(s) financière(s). Accès réservé aux avocats et administrateurs ; chaque consultation est journalisée ; '
        'aucune suppression automatique.' % (compte.get('identite', 0), compte.get('financier', 0))))
    if a.role in M.ACCES_SENSIBLES:
        corps += '<details class="qb-details"><summary>Inscrire une vérification ou une information financière</summary>%s</details>' % _form(
            _api('sensible', mid), '<div class="d98-grille">%s</div>' % ''.join((
                _select('Catégorie', 'categorie', M.CATEGORIES), _select('Personne', 'personne', M.PERSONNES), _champ('Nom de la personne', 'personne_nom'),
                _select('Méthode de vérification (identité)', 'methode', M.METHODES_IDENTITE), _champ('Type de document', 'document_type'),
                _champ('Quatre derniers caractères du numéro (facultatif)', 'reference_partielle', '', 'text', 4),
                _champ('Description (information financière, sans numéro de compte)', 'description', '', 'text', 500),
                _champ('Copie au dossier (chemin)', 'piece', '', 'text', 400), _champ('Date de la vérification', 'date_verification', '', 'date', 10))),
            'Inscrire')
        corps += _form(_api('sensibles/lire', mid), '', 'Consulter (consultation journalisée)', 'qb-mini')
    derniere = M.derniere_verification(desk, mid)
    corps += '<h3>Conflits d’intérêts</h3>'
    if derniere:
        corps += '<p data-qb-conflits="%s">Dernière vérification : %s%s.</p>' % (e(derniere['statut'], quote=True), e(derniere['statut']), e(
            (' — décision : %s par %s' % (M.DECISIONS.get(derniere['decision'], derniere['decision']), derniere['par'])) if derniere['decision'] else ' — décision à prendre'))
        if not derniere['decision'] and a.role in M.VALIDEURS:
            corps += _form(_api('conflits/decision', mid), '<input type="hidden" name="id" value="%s"><div class="d98-grille">%s%s%s%s</div>' % (
                e(derniere['id'], quote=True), _select('Décision', 'decision', M.DECISIONS), _champ('Motif de la décision', 'note', '', 'text', 500),
                _champ('Consentement obtenu (qui, comment, quand)', 'consentement', '', 'text', 500, 'Code de déontologie, art. 74.'),
                _champ('Pièce du consentement', 'piece_consentement', '', 'text', 400)), 'Enregistrer la décision')
    else:
        corps += '<p class="ax-muted" data-qb-conflits="">Aucune vérification enregistrée pour ce mandat.</p>'
    corps += _form(_api('conflits', mid), '', 'Vérifier les conflits (toutes les parties, tout le cabinet)', 'qb-mini')
    clo = M.cloisonnements(desk, mid)
    corps += '<h3>Cloisonnement</h3><ul class="qb-liste">%s</ul>' % (''.join('<li data-qb-cloisonnement="%s">%s — %s (posé par %s le %s)%s</li>' % (
        e(c['compte'], quote=True), e(c['compte']), e(c['motif']), e(c['pose_par']), e(c['pose_le'][:10]),
        ('<details><summary>Lever</summary>%s</details>' % _form(_api('cloisonnement/lever', mid), '<input type="hidden" name="id" value="%s">%s' % (
            e(c['id'], quote=True), _champ('Motif de la levée', 'motif', '', 'text', 500)), 'Lever', 'qb-mini')) if a.role in M.VALIDEURS else '') for c in clo)
        or '<li class="ax-muted">Aucun cloisonnement.</li>')
    if a.role in M.VALIDEURS:
        corps += '<details class="qb-details"><summary>Cloisonner un compte (art. 75)</summary>%s</details>' % _form(
            _api('cloisonnement', mid), '<div class="d98-grille">%s%s</div>' % (_champ('Compte', 'compte', '', 'text', 120),
                                                                               _champ('Motif', 'motif', '', 'text', 500)), 'Cloisonner')
    return _carte('qb-mandat', 'Ouverture de mandat', corps, 'Client, représentant autorisé et tiers concerné distingués ; rien n’est déduit de la langue '
                  'ni de l’adresse.')


def _carte_modeles(desk):
    from . import bibliotheque_qc56120 as B
    lignes = ''.join('<li data-qb-trame="%s" data-qb-qualification="%s"><strong>%s</strong> <span class="ax-muted">%s · %s · version %d · rédigée le %s</span> — '
                     '<span>%s</span></li>' % (e(t['id'], quote=True), e(t['statut'], quote=True), e(t['titre']), e(t['matiere']), e(t['langue']), t['version'],
                                              e(t['redaction_le']), e(t['statut_libelle'])) for t in B.catalogue(desk))
    return _carte('qb-modeles', 'Modèles d’actes québécois', '<ul class="qb-liste">%s</ul>' % lignes,
                  'Trames de structure de la bibliothèque des modèles, à relire et valider par un avocat du Québec ; sans relecteur, une trame reste '
                  'expérimentale. Régime corporatif (LSAQ ou LCSA) choisi explicitement.')


def montage_fiche(desk, acteur, prefix, m):
    """Cartes québécoises de l'onglet Juridiction ; rien pour un dossier de droit français ; ne lève jamais."""
    try:
        from .acces5697 import acteur_de
        from . import delais_qc56120 as Q
        a = acteur_de(acteur)
        mid = str((m or {}).get('id') or '')
        if not mid:
            return ''
        moteur = Q.moteur(desk, mid)
        if moteur['moteur'] == 'FR':
            return ''
        if moteur['moteur'] != Q.TERRITOIRE:
            return _carte('qb-delais', 'Délais et actes', '<p data-qb-moteur="aucun" role="status">%s</p>' % e(Q.MESSAGES[moteur['code']]),
                          'Aucune règle québécoise ni française n’est appliquée d’office à ce dossier.')
        html = ''
        for fn, args in ((_carte_delais, (desk, a, mid, moteur)), (_carte_actes, (desk, a, mid)), (_carte_mandat, (desk, a, mid)), (_carte_modeles, (desk,))):
            try:
                html += fn(*args)
            except Stop:
                continue
            except Exception:   # noqa: BLE001 — une carte en panne n'empêche pas les autres
                try:
                    desk.audit('quebec56120_carte_indisponible', {'matter': mid, 'carte': fn.__name__})
                except Exception:   # noqa: BLE001
                    pass
                html += '<p class="d79-warn">Une carte québécoise est momentanément indisponible.</p>'
        return html
    except Exception:   # noqa: BLE001
        return ''

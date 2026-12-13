"""5.6.121 (lot CO) : écrans de la collaboration interne — onglet « Équipe » du dossier (coédition et verrous, validation avant envoi au client,
fil de discussion avec commentaires sur un passage) et page « Répartition et charge » (charge par personne, alertes, réaffectation en un geste,
réglages de l'administrateur : circuits par type d'acte, contrôle des envois, verrou exclusif, associés, seuils).

Aucun HTML venu du navigateur n'est réinjecté : tout est échappé ; les formulaires passent par le contrat commun ``m5-form`` (Origin, CSRF,
réponse lisible, rechargement) ; ``v56121-collab.js`` ne fait que la sélection d'un passage et l'affichage des champs selon la nature.
"""
from html import escape as e
import secrets
from pathlib import PurePosixPath
from urllib.parse import urlencode

from .common import Stop, matter_display
from . import collab56121 as C

API = C.PREFIXE


def _cle():
    return 'co121-' + secrets.token_hex(12)


def _form(action, contenu, bouton, cls='ax-btn ghost', confirmer='', extra='', cle=False, attrs=''):
    return ('<form class="m5-form co121-form co121-bouton" data-api="%s" data-reload%s%s>%s%s<button class="%s" type="submit"%s>%s</button>'
            '<p role="status" class="m5-status"></p></form>') % (
        e(API + action, quote=True), (' data-confirm="%s"' % e(confirmer, quote=True)) if confirmer else '', attrs,
        ('<input type="hidden" name="cle" value="%s">' % e(_cle(), quote=True)) if cle else '', contenu, e(cls, quote=True),
        (' ' + extra) if extra else '', e(bouton))


def _cache(nom, valeur):
    return '<input type="hidden" name="%s" value="%s">' % (e(nom, quote=True), e(str(valeur), quote=True))


def _court(sha):
    return str(sha or '')[:12]


def _feuille(prefix):
    from .shell501 import BUNDLE
    head = '<script defer src="%s/static/v56121-collab.js"></script>' % e(prefix, quote=True)
    if 'v56121-collab.css' not in BUNDLE:   # tant que la feuille n'est pas réunie (raccord BUNDLE), elle est servie à part
        head += '<link rel="stylesheet" href="%s/static/v56121-collab.css">' % e(prefix, quote=True)
    return head


# ================================================================================================ onglet « Équipe » du dossier
def _verrous_html(desk, prefix, acteur, m):
    from . import office440
    mid = m['id']
    lignes = []
    for v in C.verrous(desk, acteur, mid):
        avec = ', '.join(p.get('nom') or p.get('compte') for p in v['participants'])
        peut = v['compte'] == acteur[0] or acteur[1] == 'administrateur'
        bouton = _form('liberer', _cache('verrou', v['id']), 'Libérer', confirmer='Libérer le verrou de ce document ?') if peut else ''
        lignes.append('<li class="co121-verrou" data-co121-verrou="%s"><strong>%s</strong> — <span>modifié par %s depuis le %s</span>%s%s%s</li>' % (
            e(v['id'], quote=True), e(v['nom_document']), e(v['nom']), e(C.heure_lisible(desk, v['depuis'])),
            (' <span class="co121-avec">%s %s</span>' % (e('avec'), e(avec))) if avec else '',
            ' <span class="co121-abandon">%s</span>' % e('peut-être abandonné (aucun signe depuis 12 heures)') if v['abandon'] else '', bouton))
    verrous = ('<ul class="co121-liste">%s</ul>' % ''.join(lignes)) if lignes else '<p class="ax-muted">Aucun document de ce dossier n’est en cours de modification.</p>'
    cfg = office440.settings(desk)
    docs = []
    try:
        from . import modele5651
        docs = [d for d in modele5651.documents(desk, mid, limit=300) if office440.extension(d['path']) in office440.EDITABLE]
    except Exception:   # noqa: BLE001 — documents non encore lus : liste vide
        docs = []
    if not cfg['enabled']:
        ouvrir = ('<p class="ax-muted">%s <a href="%s">%s</a></p>' % (
            e('Aucun serveur de documents (OnlyOffice ou Collabora) n’est relié : la coédition s’ouvre une fois l’éditeur réglé.'),
            e(prefix + '/atelier/reglages', quote=True), e('Régler l’éditeur de documents')))
    elif not docs:
        ouvrir = '<p class="ax-muted">%s</p>' % e('Aucun document modifiable n’est encore classé dans ce dossier.')
    else:
        ouvrir = '<ul class="co121-liste co121-docs">%s</ul>' % ''.join(
            '<li><span>%s</span> <a class="ax-btn ghost" data-co121-coediter href="%s">%s</a></li>' % (
                e(d.get('name') or PurePosixPath(d['path']).name),
                e(prefix + '/documents/edit?' + urlencode({'path': d['path'], 'matter': mid}), quote=True), e('Ouvrir en coédition'))
            for d in docs[:60])
    regle = C.reglages(desk)
    note = ('Verrou exclusif : tant qu’une personne modifie un document, les autres l’ouvrent en lecture seule.' if regle['verrou_exclusif'] else
            'Coédition : plusieurs personnes peuvent modifier le même document en même temps ; le verrou indique qui le modifie et depuis quand.')
    return ('<section class="d79-card co121-card" id="co121-coedition"><div class="d79-card-head"><h2>%s</h2></div><p class="ax-muted">%s</p>'
            '<h3>%s</h3>%s<h3>%s</h3>%s</section>') % (
        e('Coédition et verrous'), e(note), e('Documents en cours de modification'), verrous, e('Coéditer un document du dossier'), ouvrir)


def _circuit_txt(desk, niveaux, connus=None):
    return ' → '.join([e('Demande')] + [e(n.get('libelle') or C.libelle_qui(n.get('qui', ''), connus)) for n in niveaux])


def _demande_html(desk, prefix, acteur, d, connus):
    etat = C.ETATS.get(d['etat'], d['etat'])
    hist = ''.join('<li class="co121-trace co121-trace-%s"><strong>%s</strong> — %s %s, %s <span class="ax-muted">(%s %s)</span>%s</li>' % (
        e(v['decision'], quote=True), e(v['libelle']), e('validé par' if v['decision'] == 'valide' else 'refusé par'), e(v['nom'] or v['compte']),
        e('le ' + C.heure_lisible(desk, v['le'])), e('version'), e(_court(v['sha256'])),
        (' — <em>%s</em>' % e(v['motif'])) if v['motif'] else '') for v in d['validations'])
    attente = ('<p class="co121-attente">%s <strong>%s</strong></p>' % (e('En attente :'), e(d['niveau_libelle']))) if d['etat'] == 'en_cours' else ''
    corps = ''
    if d['texte']:
        corps = ('<details class="co121-version"%s><summary>%s</summary><p class="ax-muted">%s</p>'
                 '<pre class="co121-texte" data-co121-texte data-co121-demande="%s" tabindex="0">\n%s</pre></details>') % (
            ' open' if d['etat'] == 'en_cours' and d['nature'] == 'texte' else '', e('Version exacte à valider'),
            e('Sélectionnez un passage pour le commenter.'), e(d['id'], quote=True), e(d['texte']))
    elif d['chemin']:
        corps = '<p><a href="%s">%s</a></p>' % (e(prefix + '/documents/edit?' + urlencode({'path': d['chemin'], 'matter': d['matter'], 'mode': 'view'}), quote=True),
                                               e('Ouvrir la version à valider (lecture seule)'))
    actions = ''
    if d['peut_decider']:
        actions = ('<form class="m5-form co121-form co121-decider" data-api="%s" data-reload>%s%s%s'
                   '<label class="co121-champ">%s<textarea name="motif" rows="2" maxlength="1000"></textarea></label>'
                   '<div class="co121-boutons"><button class="ax-btn ax-btn-primary" type="submit" data-extra="decision=valider">%s</button>'
                   '<button class="ax-btn ghost" type="submit" data-extra="decision=refuser">%s</button></div><p role="status" class="m5-status"></p></form>') % (
            e(API + 'decider', quote=True), _cache('demande', d['id']), _cache('revision', d['revision']), _cache('sha256', d['sha256']),
            e('Motif (obligatoire pour un refus)'), e('Valider cette version'), e('Refuser'))
    if d['etat'] == 'en_cours' and (d['demandeur'] == acteur[0] or acteur[1] == 'administrateur'):
        actions += _form('retirer', _cache('demande', d['id']) + _cache('revision', d['revision']), 'Retirer la demande',
                         confirmer='Retirer cette demande de validation ?')
    commentaire = ('<form class="m5-form co121-form co121-commenter" data-api="%s" data-reload data-co121-commenter="%s">'
                   '<input type="hidden" name="cle" value="%s">%s%s<input type="hidden" name="debut" value="-1"><input type="hidden" name="fin" value="-1">'
                   '<p class="co121-citation" data-co121-citation hidden></p>'
                   '<label class="co121-champ">%s<input name="citation" maxlength="2000" data-co121-citation-champ></label>'
                   '<label class="co121-champ">%s<textarea name="texte" rows="2" maxlength="4000" required></textarea></label>'
                   '<button class="ax-btn ghost" type="submit">%s</button><p role="status" class="m5-status"></p></form>') % (
        e(API + 'ecrire', quote=True), e(d['id'], quote=True), e(_cle(), quote=True), _cache('dossier', d['matter']), _cache('demande', d['id']),
        e('Passage cité (sélectionnez-le dans la version, ou recopiez-le)'), e('Commentaire'), e('Commenter'))
    return ('<article class="co121-demande co121-etat-%s" id="co121-demande-%s" data-co121-etat="%s"><header><h3>%s</h3>'
            '<p class="ax-muted">%s · %s %s · %s %s · %s</p></header><p class="co121-circuit">%s</p><p class="co121-statut"><strong>%s</strong></p>%s'
            '<ol class="co121-traces">%s</ol>%s%s<details class="co121-commentaire"><summary>%s</summary>%s</details></article>') % (
        e(d['etat'], quote=True), e(d['id'], quote=True), e(d['etat'], quote=True), e(d['titre']), e(d['libelle_type']), e('demandée par'),
        e(d['demandeur_nom'] or d['demandeur']), e('le'), e(C.heure_lisible(desk, d['cree_le'])), e('version %s' % _court(d['sha256'])),
        _circuit_txt(desk, d['niveaux'], connus), e(etat), attente, hist, corps, actions, e('Commenter un passage'), commentaire)


def _validation_html(desk, prefix, acteur, m, auth):
    mid = m['id']
    connus = C._membres(desk, auth)
    circuits = C.circuits(desk, actifs_seulement=True)
    if not circuits:
        etat = '<p class="ax-muted co121-inactif">%s%s</p>' % (
            e('Aucun circuit de validation n’est réglé : les envois au client ne sont pas contrôlés.'),
            (' <a href="%s">%s</a>' % (e(prefix + C.PAGE + '#co121-reglages', quote=True), e('Régler les circuits'))) if acteur[1] == 'administrateur' else '')
        formulaire = ''
    else:
        etat = '<ul class="co121-circuits">%s</ul><p class="ax-muted">%s</p>' % (
            ''.join('<li><strong>%s</strong> : %s</li>' % (e(c['libelle']), _circuit_txt(desk, c['niveaux'], connus)) for c in circuits),
            e('Rien ne part au client (courriel déposé, espace client, signature, partage) sans la validation du dernier niveau de la version exacte.'))
        docs = []
        try:
            from . import modele5651
            docs = modele5651.documents(desk, mid, limit=300)
        except Exception:   # noqa: BLE001
            docs = []
        options_docs = ''.join('<option value="%s">%s</option>' % (e(d['path'], quote=True), e(d.get('name') or PurePosixPath(d['path']).name)) for d in docs[:200])
        formulaire = ('<details class="co121-nouvelle"><summary class="ax-btn">%s</summary>'
                      '<form class="m5-form co121-form" data-api="%s" data-reload data-co121-demander><input type="hidden" name="cle" value="%s">%s'
                      '<label class="co121-champ">%s<select name="type_acte">%s</select></label>'
                      '<label class="co121-champ">%s<input name="titre" maxlength="200" required></label>'
                      '<fieldset class="co121-nature"><legend>%s</legend><label><input type="radio" name="nature" value="document"%s> %s</label> '
                      '<label><input type="radio" name="nature" value="texte"%s> %s</label></fieldset>'
                      '<label class="co121-champ" data-co121-pour="document"%s>%s<select name="chemin">%s</select></label>'
                      '<label class="co121-champ" data-co121-pour="texte"%s>%s<textarea name="texte" rows="6" maxlength="100000"></textarea></label>'
                      '<button class="ax-btn ax-btn-primary" type="submit">%s</button><p role="status" class="m5-status"></p></form></details>') % (
            e('Demander une validation'), e(API + 'demander', quote=True), e(_cle(), quote=True), _cache('dossier', mid), e('Type d’acte'),
            ''.join('<option value="%s">%s</option>' % (e(c['type_acte'], quote=True), e(c['libelle'])) for c in circuits), e('Titre'), e('Version à valider'),
            ' checked' if docs else '', e('Un document du dossier'), '' if docs else ' checked', e('Un texte (courriel, message au client)'),
            '' if docs else ' hidden', e('Document'), options_docs or '<option value="">—</option>', ' hidden' if docs else '',
            e('Texte exact qui partira'), e('Envoyer la demande'))
    liste = C.demandes(desk, acteur, mid)
    cartes = ''.join(_demande_html(desk, prefix, acteur, d, connus) for d in liste) or '<p class="ax-muted">%s</p>' % e('Aucune demande de validation.')
    return ('<section class="d79-card co121-card" id="co121-validation"><div class="d79-card-head"><h2>%s</h2></div>%s%s<div class="co121-demandes">%s</div></section>') % (
        e('Validation avant envoi au client'), etat, formulaire, cartes)


def _fil_html(desk, prefix, acteur, m):
    mid = m['id']
    titres = {d['id']: d['titre'] for d in C.demandes(desk, acteur, mid, limite=300)}
    lignes = []
    for x in C.fil(desk, acteur, mid):
        cite = ('<blockquote class="co121-cite">%s</blockquote>' % e(x['citation'])) if x['citation'] else ''
        lien = (' <a href="#co121-demande-%s">%s</a>' % (e(x['demande'], quote=True), e('« %s »' % titres.get(x['demande'], '…')))) if x['demande'] else ''
        resolu = (' <span class="co121-resolu">%s</span>' % e('traité')) if x['etat'] == 'resolu' else ''
        bouton = _form('resoudre', _cache('message', x['id']), 'Marquer comme traité') if x['etat'] == 'ouvert' and x['citation'] else ''
        lignes.append('<li class="co121-message" data-co121-message="%s"><p class="co121-entete"><strong>%s</strong> <span class="ax-muted">%s</span>%s%s</p>'
                      '%s<p class="co121-corps">%s</p>%s</li>' % (
                          e(x['id'], quote=True), e(x['nom'] or x['auteur']), e(C.heure_lisible(desk, x['cree_le'])), lien, resolu, cite, e(x['texte']), bouton))
    liste = ('<ol class="co121-fil">%s</ol>' % ''.join(lignes)) if lignes else '<p class="ax-muted">%s</p>' % e('Aucun message pour le moment.')
    options = '<option value="">%s</option>' % e('Aucune') + ''.join(
        '<option value="%s">%s</option>' % (e(k, quote=True), e(v)) for k, v in list(titres.items())[:100])
    form = ('<form class="m5-form co121-form" data-api="%s" data-reload><input type="hidden" name="cle" value="%s">%s'
            '<label class="co121-champ">%s<textarea name="texte" rows="3" maxlength="4000" required></textarea></label>'
            '<label class="co121-champ">%s<select name="demande">%s</select></label>'
            '<button class="ax-btn" type="submit">%s</button><p role="status" class="m5-status"></p></form>') % (
        e(API + 'ecrire', quote=True), e(_cle(), quote=True), _cache('dossier', mid), e('Message à l’équipe'), e('Au sujet de la demande'), options,
        e('Publier dans le fil'))
    return ('<section class="d79-card co121-card" id="co121-fil"><div class="d79-card-head"><h2>%s</h2></div><p class="ax-muted">%s</p>%s%s</section>') % (
        e('Fil de discussion du dossier'), e('Visible des seuls membres qui ont accès au dossier ; jamais transmis au client.'), liste, form)


def onglet_html(desk, auth, prefix, m, args):
    from .membres5650 import current_author, viewer_role
    acteur = (current_author() or 'cabinet', viewer_role())
    C.ensure_schema(desk)
    if not C._peut_lire(desk, acteur, m['id']):
        raise Stop('collab56121_introuvable')
    out = '<div class="co121" data-co121>'
    for titre, fn, extra in (('Coédition', _verrous_html, ()), ('Validation', _validation_html, (auth,)), ('Fil', _fil_html, ())):
        try:
            out += fn(desk, prefix, acteur, m, *extra)
        except Stop as ex:
            out += '<p class="d79-warn">%s : %s</p>' % (e(titre), e(C.message(str(ex))))
    out += '<p><a class="ax-btn ghost" href="%s">%s</a></p></div>' % (e(prefix + C.PAGE, quote=True), e('Répartition et charge du cabinet'))
    return out + _feuille(prefix)


# ================================================================================================ page « Répartition et charge »
def _heures(minutes):
    if minutes is None:
        return '<span class="ax-muted">%s</span>' % e('non visible')
    h, mn = divmod(int(minutes), 60)
    return e('%d h %02d' % (h, mn))


def _charge_html(desk, prefix, acteur, auth):
    c = C.charge(desk, acteur, auth)
    connus = C._membres(desk, auth)
    options = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e('%s (%s)' % (v.get('name') or k, {'administrateur': 'administrateur',
                      'avocat': 'avocat', 'assistant': 'assistant(e)'}.get(v.get('role'), v.get('role') or ''))))
                      for k, v in sorted(connus.items(), key=lambda kv: str(kv[1].get('name') or kv[0]).lower()))
    lignes, details = [], []
    for x in c['personnes']:
        alertes = ''.join('<li>%s</li>' % e(a['texte']) for a in x['alertes'])
        lignes.append(('<tr data-co121-personne="%s"%s><th scope="row">%s</th><td>%d</td><td>%d%s</td><td>%d / %d</td><td>%s</td><td>%s</td></tr>') % (
            e(x['compte'], quote=True), ' class="co121-surcharge"' if x['alertes'] else '', e(x['nom']), len(x['dossiers']), x['taches'],
            (' <span class="co121-retard">%s</span>' % e('dont %d en retard' % x['taches_retard'])) if x['taches_retard'] else '',
            x['echeances_7j'], x['echeances_14j'], _heures(x['minutes']),
            ('<ul class="co121-alertes">%s</ul>' % alertes) if alertes else '<span class="ax-muted">—</span>'))
        if c['peut_reaffecter'] and x['dossiers']:
            cases = ''.join('<label class="co121-case"><input type="checkbox" name="%s"> %s</label>' % (e('dossier:' + d['id'], quote=True), e(d['nom']))
                            for d in sorted(x['dossiers'], key=lambda d: d['nom'].lower()))
            details.append(('<details class="co121-reaffecter" data-co121-de="%s"><summary>%s</summary>'
                            '<form class="m5-form co121-form" data-api="%s" data-reload><input type="hidden" name="cle" value="%s">%s'
                            '<div class="co121-cases">%s</div><label class="co121-champ">%s<select name="vers">%s</select></label>'
                            '<label class="co121-case"><input type="checkbox" name="avec_taches" checked> %s</label>'
                            '<button class="ax-btn ax-btn-primary" type="submit">%s</button><p role="status" class="m5-status"></p></form></details>') % (
                e(x['compte'], quote=True), e('Réaffecter des dossiers de %s' % x['nom']), e(API + 'reaffecter', quote=True), e(_cle(), quote=True),
                _cache('de', x['compte']), cases, e('Confier à'), options, e('avec leurs tâches ouvertes'), e('Réaffecter')))
    sans = ''
    if c['sans_responsable']:
        cases = ''.join('<label class="co121-case"><input type="checkbox" name="%s"> %s</label>' % (e('dossier:' + d['id'], quote=True), e(d['nom']))
                        for d in c['sans_responsable'][:200])
        form = ('<form class="m5-form co121-form" data-api="%s" data-reload><input type="hidden" name="cle" value="%s"><div class="co121-cases">%s</div>'
                '<label class="co121-champ">%s<select name="vers">%s</select></label><button class="ax-btn" type="submit">%s</button>'
                '<p role="status" class="m5-status"></p></form>') % (e(API + 'reaffecter', quote=True), e(_cle(), quote=True), cases, e('Confier à'), options,
                                                                    e('Attribuer')) if c['peut_reaffecter'] else ''
        sans = '<details class="co121-sans"><summary>%s</summary>%s</details>' % (e('Dossiers sans responsable (%d)' % len(c['sans_responsable'])),
                                                                                form or '<ul>%s</ul>' % ''.join('<li>%s</li>' % e(d['nom']) for d in c['sans_responsable'][:50]))
    s = c['seuils']
    lundi, dimanche = c['semaine']
    return ('<section class="ax-card co121-card" id="co121-charge"><h2>%s</h2><p class="ax-muted">%s</p>'
            '<div class="co121-defile"><table class="co121-table"><thead><tr><th scope="col">%s</th><th scope="col">%s</th><th scope="col">%s</th>'
            '<th scope="col">%s</th><th scope="col">%s</th><th scope="col">%s</th></tr></thead><tbody>%s</tbody></table></div>'
            '<p class="ax-muted">%s</p>%s%s</section>') % (
        e('Charge par personne'), e('Semaine du %s au %s. Seuls comptent les dossiers que vous pouvez voir.' % (_jour(lundi), _jour(dimanche))),
        e('Personne'), e('Dossiers'), e('Tâches ouvertes'), e('Échéances 7 j / 14 j'), e('Temps validé (semaine)'), e('Alertes'), ''.join(lignes),
        e('Seuils d’alerte : %d dossiers, %d tâches ouvertes, %d échéances à 7 jours, %d heures validées par semaine.' % (
            s['dossiers'], s['taches'], s['echeances'], s['heures'])), ''.join(details), sans)


def _jour(iso):
    return '%s/%s/%s' % (iso[8:10], iso[5:7], iso[:4])


def _journal_html(desk, acteur):
    lignes = []
    for j in C.journal_reaffectations(desk, acteur, 20):
        d = j['details']
        quoi = 'Dossier' if j['action'] == 'reaffectation_dossier' else 'Tâche'
        lignes.append('<li><span class="ax-muted">%s</span> — %s %s : %s → %s <span class="ax-muted">(%s %s)</span></li>' % (
            e(C.heure_lisible(desk, j['le'])), e(quoi), e(j['objet']), e(d.get('de') or 'sans responsable'), e(d.get('vers') or ''), e('par'), e(j['compte'])))
    return ('<section class="ax-card co121-card" id="co121-journal"><h2>%s</h2>%s</section>') % (
        e('Journal des réaffectations'), ('<ol class="co121-journal">%s</ol>' % ''.join(lignes)) if lignes else '<p class="ax-muted">%s</p>' % e('Aucune réaffectation.'))


def _qui_options(connus, choisi=''):
    out = '<option value="">—</option>' + ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == choisi else '', e(v)) for k, v in C.QUI)
    for k, v in sorted(connus.items(), key=lambda kv: str(kv[1].get('name') or kv[0]).lower()):
        val = 'compte:' + k
        out += '<option value="%s"%s>%s</option>' % (e(val, quote=True), ' selected' if val == choisi else '', e(str(v.get('name') or k)))
    return out


def _circuit_form(circuit, connus):
    niveaux = circuit['niveaux'] if circuit else [{'qui': 'associe', 'libelle': 'Associé'}]
    champs = ''
    for i in range(1, C.MAX_NIVEAUX + 1):
        n = niveaux[i - 1] if i <= len(niveaux) else {'qui': '', 'libelle': ''}
        champs += ('<div class="co121-niveau"><span>%s</span><label class="co121-champ">%s<select name="niveau_%d_qui">%s</select></label>'
                   '<label class="co121-champ">%s<input name="niveau_%d_libelle" maxlength="60" value="%s"></label></div>') % (
            e('Niveau %d' % i), e('Qui valide'), i, _qui_options(connus, n.get('qui', '')), e('Libellé'), i, e(n.get('libelle', ''), quote=True))
    if circuit:
        tete = _cache('type_acte', circuit['type_acte']) + _cache('revision', circuit['revision']) + (
            '<label class="co121-champ">%s<input name="libelle" maxlength="80" value="%s"></label>' % (e('Libellé du type d’acte'), e(circuit['libelle'], quote=True)))
        actif = '<label class="co121-case"><input type="checkbox" name="actif"%s> %s</label>' % (' checked' if circuit['actif'] else '', e('Circuit actif'))
        bouton = 'Enregistrer le circuit'
    else:
        tete = ('<label class="co121-champ">%s<select name="type_acte">%s</select></label><label class="co121-champ">%s<input name="libelle" maxlength="80"></label>') % (
            e('Type d’acte'), ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in C.TYPES_SUGGERES), e('Libellé (facultatif)'))
        actif = '<label class="co121-case"><input type="checkbox" name="actif" checked> %s</label>' % e('Circuit actif')
        bouton = 'Créer le circuit'
    return ('<form class="m5-form co121-form co121-circuit-form" data-api="%s" data-reload%s>%s<div class="co121-niveaux">%s</div>%s'
            '<button class="ax-btn" type="submit">%s</button><p role="status" class="m5-status"></p></form>') % (
        e(API + 'circuit', quote=True), (' data-co121-circuit="%s"' % e(circuit['type_acte'], quote=True)) if circuit else ' data-co121-circuit-nouveau',
        tete, champs, actif, e(bouton))


def _reglages_html(desk, auth, connus):
    reg = C.reglages(desk)
    circuits = C.circuits(desk)
    cartes = ''.join('<article class="co121-circuit-carte"><h3>%s</h3><p class="ax-muted">%s</p>%s</article>' % (
        e(c['libelle']), _circuit_txt(desk, c['niveaux'], connus) + (' — ' + e('suspendu') if not c['actif'] else ''), _circuit_form(c, connus)) for c in circuits)
    canaux = ''.join('<label class="co121-case"><input type="checkbox" name="canal_%s"%s> %s</label>' % (k, ' checked' if reg['canaux'].get(k) else '', e(v))
                     for k, v in C.CANAUX)
    perimetre = ''.join('<label class="co121-case"><input type="radio" name="perimetre_courriel" value="%s"%s> %s</label>' % (
        k, ' checked' if reg['perimetre_courriel'] == k else '', e(v)) for k, v in C.PERIMETRES)
    associes = ''.join('<label class="co121-case"><input type="checkbox" name="%s"%s> %s</label>' % (
        e('associe:' + k, quote=True), ' checked' if k in reg['associes'] else '', e(str(v.get('name') or k)))
        for k, v in sorted(connus.items(), key=lambda kv: str(kv[1].get('name') or kv[0]).lower()) if v.get('role') == 'avocat')
    seuils = ''.join('<label class="co121-champ">%s<input type="number" min="1" max="500" name="seuil_%s" value="%d"></label>' % (e(lib), k, reg['seuils'][k])
                     for k, lib, _d in C.SEUILS)
    form = ('<form class="m5-form co121-form" data-api="%s" data-reload data-co121-reglages>%s'
            '<fieldset><legend>%s</legend><p class="ax-muted">%s</p>%s</fieldset>'
            '<fieldset><legend>%s</legend>%s</fieldset>'
            '<fieldset><legend>%s</legend><label class="co121-case"><input type="checkbox" name="verrou_exclusif"%s> %s</label></fieldset>'
            '<fieldset><legend>%s</legend><p class="ax-muted">%s</p>%s</fieldset>'
            '<fieldset><legend>%s</legend><div class="co121-seuils">%s</div></fieldset>'
            '<button class="ax-btn ax-btn-primary" type="submit">%s</button><p role="status" class="m5-status"></p></form>') % (
        e(API + 'reglages', quote=True), _cache('revision', reg['revision']), e('Envois contrôlés'),
        e('Le contrôle n’agit qu’une fois au moins un circuit actif : sans circuit, rien n’est exigé.'), canaux, e('Courriels déposés'), perimetre,
        e('Coédition'), ' checked' if reg['verrou_exclusif'] else '', e('Verrou exclusif (les autres membres ouvrent le document en lecture seule)'),
        e('Associés'), e('Un associé valide le niveau « Associé » et peut réaffecter des dossiers, comme l’administrateur.'),
        associes or '<p class="ax-muted">%s</p>' % e('Aucun compte avocat.'), e('Seuils d’alerte de surcharge'), seuils, e('Enregistrer les réglages'))
    return ('<section class="ax-card co121-card" id="co121-reglages"><h2>%s</h2><h3>%s</h3><p class="ax-muted">%s</p>%s'
            '<details class="co121-nouveau"><summary class="ax-btn ghost">%s</summary>%s</details><h3>%s</h3>%s</section>') % (
        e('Réglages de la collaboration'), e('Circuits de validation par type d’acte'),
        e('Exemple : collaborateur → associé. La personne qui demande ne valide jamais sa propre demande ; une même personne ne valide qu’un niveau.'),
        cartes or '<p class="ax-muted">%s</p>' % e('Aucun circuit : les envois au client ne sont pas contrôlés.'), e('Nouveau circuit'), _circuit_form(None, connus),
        e('Contrôle des envois, verrou, associés et seuils'), form)


def page_html(desk, auth, prefix, args, acteur):
    C.ensure_schema(desk)
    connus = C._membres(desk, auth)
    corps = ('<section class="co121 co121-page" data-co121><h1>%s</h1><p class="ax-muted">%s</p>%s%s%s</section>') % (
        e('Répartition et charge du cabinet'), e('Dossiers, tâches, échéances et temps validé par personne ; alertes de surcharge ; réaffectation en un geste.'),
        _charge_html(desk, prefix, acteur, auth), _journal_html(desk, acteur), _reglages_html(desk, auth, connus) if acteur[1] == 'administrateur' else '')
    return corps


def page_route(env, cfg, auth, prefix, path, args, shell):
    from .desk import Desk
    from .web440 import page_out
    from .web567 import actor
    acteur = actor(env)
    desk = Desk(cfg)
    try:
        corps = page_html(desk, auth, prefix, args, acteur)
    finally:
        desk.db.close()
    out = page_out(shell('Répartition et charge', corps, prefix, auth['csrf'], C.PAGE, head=_feuille(prefix)))
    out['headers'] = [h for h in out.get('headers', []) if h[0].lower() != 'cache-control'] + [('Cache-Control', 'private, no-store')]
    return out

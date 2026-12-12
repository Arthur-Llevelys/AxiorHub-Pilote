"""5.6.120 (lot ST) : page /accueil-administratif = le standard du cabinet (sans nouvelle entrée de menu), et ses routes.

Quatre rubriques (``?vue=``) : **Appels** (appels reçus et passés : date, numéro masqué ou nom, durée, motif, résumé, urgence, état « à
rappeler / traité » ; fiche : conversation transcrite, dossier probable proposé et « Rattacher au dossier », créneau « à confirmer » à
confirmer ou refuser, avocat prévenu ; simulateur du pont factice local ; anciennes demandes de l'accueil par touches), **Messages**
(écoute, transcription, résumé, « Rappeler », « Créer une tâche », « Rattacher au dossier », « Garder avec le dossier » ; audios arrivés à
échéance PROPOSÉS à la suppression à l'administrateur), **Appeler** (appel depuis la ligne du cabinet : « Bientôt disponible » ; appels
confiés à l'assistante, programmés, validés par l'avocat) et **Réglages** (carte « Accueil téléphonique » du lot FO, la même que dans
Paramètres, et réglages du standard ; administrateur).

API : ``/api440/m56120/standard/<route>`` (JSON, ``Cache-Control: private, no-store`` ; l'audio en ``audio/wav``) ; refus lisibles
(``standard56120.MESSAGES``) ; le service relit rôle, dossiers masqués et validations à chaque appel.
"""
from datetime import datetime
from html import escape as e
import json

from .common import Stop
from . import standard56120 as S

PREFIXE = S.PREFIXE
SCRIPT = 'v56120-standard.js'
VUES = (('appels', 'Appels'), ('messages', 'Messages'), ('appeler', 'Appeler'), ('reglages', 'Réglages'))
ROUTES_GET = ('etat', 'appels', 'messages', 'programmes', 'audio')
POST_TOUS = ('appel/traite', 'appel/rattacher', 'appel/tache', 'message/retranscrire', 'programme/creer', 'programme/annuler')
POST_DECISION = ('simulation/demarrer', 'simulation/tour', 'creneau/confirmer', 'creneau/refuser', 'message/conserver', 'programme/valider',
                 'programme/refuser', 'programme/lancer', 'appeler')
POST_ADMIN = ('conservation/supprimer', 'reglages')
ROUTES_POST = POST_TOUS + POST_DECISION + POST_ADMIN
ETATS_APPEL = {'en_cours': 'en cours', 'a_rappeler': 'à rappeler', 'traite': 'traité'}
ETATS_CRENEAU = {'a_confirmer': 'à confirmer', 'confirme': 'confirmé', 'refuse': 'refusé'}
ETATS_PROGRAMME = {'a_valider': 'à valider par l’avocat', 'valide': 'validé', 'refuse': 'refusé', 'en_cours': 'en cours', 'termine': 'terminé',
                   'annule': 'annulé'}
JOURS = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')


def allowed(role, method, api):
    """Règle du rôle (standalone_auth) : lecture pour les trois rôles ; écritures selon la route (le service relit tout)."""
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return role in S.ROLES and route in ROUTES_GET
    if method != 'POST':
        return False
    if route in POST_TOUS:
        return role in S.ROLES
    if route in POST_DECISION:
        return role in S.ROLES_DECISION
    return route in POST_ADMIN and role == 'administrateur'


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _api(env, desk, auth, prefix, name, args, method)
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        return _out({'error': code, 'message': S.message(code)}, S.STATUTS.get(code, '422 Unprocessable Entity'))


def _api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur, role = actor(env)
    route = name.split('?', 1)[0][len(PREFIXE):] if name.startswith(PREFIXE) else ''
    if route not in ROUTES_GET + ROUTES_POST:
        raise Stop('route_inconnue')
    if not allowed(role, method, PREFIXE + route):
        raise Stop('reserve_administrateur' if route in POST_ADMIN else 'role_insuffisant')
    S.ensure_schema(desk)
    if method in ('GET', 'HEAD'):
        if route == 'etat':
            return _out(S.etat(desk, acteur, role))
        if route == 'appels':
            return _out({'appels': S.appels(desk, acteur, role)})
        if route == 'messages':
            return _out({'messages': S.messages(desk, acteur, role)})
        if route == 'programmes':
            return _out({'programmes': S.programmes(desk, acteur, role)})
        mid = str(args.get('id') or '')
        visibles = {m['id'] for m in S.messages(desk, acteur, role, limite=5000)}
        if mid not in visibles:
            raise Stop('message_introuvable')
        brut = S.audio_message(desk, mid)
        S.marquer_ecoute(desk, mid)
        return {'status': '200 OK', 'kind': 'audio/wav', 'body': brut,
                'headers': [('Cache-Control', 'private, no-store'), ('Content-Disposition', 'inline; filename="message.wav"'),
                            ('X-Content-Type-Options', 'nosniff')]}
    try:
        longueur = int(env.get('CONTENT_LENGTH') or 0)
    except ValueError:
        longueur = 0
    if longueur > 32000:
        raise Stop('requete_trop_longue')
    from .web440 import check_post
    data = check_post(env, auth)
    data = data if isinstance(data, dict) else {}
    if route == 'simulation/demarrer':
        return _out(S.simulation_demarrer(desk, acteur, role, ignorer_horaires=data.get('ignorer_horaires') is not False))
    if route == 'simulation/tour':
        return _out(S.simulation_tour(desk, acteur, role, data))
    if route == 'appel/traite':
        return _out(S.marquer_traite(desk, acteur, role, data.get('appel'), data.get('traite') is not False))
    if route == 'appel/rattacher':
        return _out(S.rattacher(desk, acteur, role, data.get('appel'), data.get('dossier')))
    if route == 'appel/tache':
        return _out(S.creer_tache(desk, acteur, role, data.get('appel')))
    if route in ('creneau/confirmer', 'creneau/refuser'):
        return _out(S.decider_creneau(desk, acteur, role, data.get('creneau'), route.split('/')[1]))
    if route == 'message/conserver':
        return _out(S.conserver(desk, acteur, role, data.get('message'), data.get('garder') is not False))
    if route == 'message/retranscrire':
        return _out(S.retranscrire(desk, acteur, data.get('message'), role))
    if route == 'conservation/supprimer':
        return _out(S.supprimer_audios(desk, acteur, role, data.get('messages') or [], data.get('confirme') is True))
    if route == 'programme/creer':
        return _out(S.creer_programme(desk, acteur, role, data))
    if route in ('programme/valider', 'programme/refuser'):
        return _out(S.valider_programme(desk, acteur, role, data.get('programme'), 'valider' if route.endswith('valider') else 'refuser'))
    if route == 'programme/lancer':
        reponses = [str(x) for x in (data.get('reponses') or [])][:4] if isinstance(data.get('reponses'), list) else []
        return _out(S.lancer_programme(desk, acteur, role, data.get('programme'), simulation=data.get('simulation') is not False, reponses=reponses))
    if route == 'programme/annuler':
        return _out(S.annuler_programme(desk, acteur, role, data.get('programme')))
    if route == 'appeler':
        if not S.numero_valide(data.get('numero')):
            raise Stop('numero_invalide')
        raise Stop('conversation_non_qualifiee')   # l'appel depuis la ligne du cabinet attend la qualification du pont
    if route == 'reglages':
        return _out(S.enregistrer_reglages(desk, acteur, role, data))
    raise Stop('route_inconnue')


# ================================================================================================ écran
def _quand(desk, iso):
    if not iso:
        return ''
    try:
        d = datetime.fromisoformat(iso).astimezone(S._zone(desk))
    except ValueError:
        return str(iso)[:16]
    return d.strftime('%d/%m/%Y %H:%M')


def _duree(secondes):
    s = int(secondes or 0)
    return '%d min %02d s' % (s // 60, s % 60) if s >= 60 else '%d s' % s


def _bouton(libelle, route, corps, classe='ax-btn ghost', confirmer=''):
    return '<button type="button" class="%s" data-st120-action="%s" data-st120-corps="%s"%s>%s</button>' % (
        classe, e(route, quote=True), e(json.dumps(corps, ensure_ascii=False), quote=True),
        (' data-st120-confirmer="%s"' % e(confirmer, quote=True)) if confirmer else '', e(libelle))


def _badge(texte, genre=''):
    return '<span class="st120-badge%s">%s</span>' % ((' st120-' + genre) if genre else '', e(texte))


def _tel(numero, libelle='Rappeler'):
    n = S.numero_valide(numero)
    return '<a class="ax-btn" href="tel:%s">%s</a>' % (e(n, quote=True), e(libelle)) if n else ''


def _choix_dossier(desk, acteur, role, propose='', route='appel/rattacher', corps=None):
    from .common import load_matters
    caches = S._visibles(desk, acteur, role)
    options = ''.join('<option value="%s"%s>%s</option>' % (e(str(m['id']), quote=True), ' selected' if str(m['id']) == propose else '',
                                                            e(str(m['id']) + ' — ' + str(m.get('client_name') or '')))
                      for m in load_matters(desk.c, unfiltered=True) if str(m['id']) not in caches)
    if not options:
        return ''
    return ('<span class="st120-rattacher"><label><span class="st120-sr">Dossier</span><select data-st120-dossier>'
            '<option value="">Choisir un dossier…</option>%s</select></label>%s</span>') % (options, _bouton('Rattacher au dossier', route, corps or {}))


def _etat_html(desk, role, etat):
    lignes = []
    if not etat['qualifie']:
        lignes.append('<p>%s Conversation réelle par la ligne du cabinet : l’essai réel avec la ligne SIP du cabinet reste à faire. En attendant, '
                      'tout s’essaie avec le simulateur (pont factice local), sans aucun appel téléphonique.</p>' % _badge('Bientôt disponible', 'bientot'))
    if etat['ia_en_pause']:
        lignes.append('<p>%s Le standard lit le message d’accueil enregistré et prend les messages, sans conversation.</p>' % _badge('IA en pause', 'pause'))
    lignes.append('<p class="ax-muted">%s</p>' % e('Cabinet ouvert : l’assistante converse avec l’appelant.' if etat['ouvert'] else
                                                  'En dehors des heures d’ouverture : message d’accueil enregistré et prise de message.'))
    return '<div class="st120-etat" role="status">%s</div>' % ''.join(lignes)


def _onglets(prefix, vue):
    return '<nav class="st120-onglets" aria-label="Rubriques du standard">%s</nav>' % ''.join(
        '<a href="%s"%s>%s</a>' % (e(prefix + '/accueil-administratif?vue=' + v, quote=True), ' aria-current="page"' if v == vue else '', e(l))
        for v, l in VUES)


def _conversation_html(conv):
    if not conv:
        return '<p class="ax-muted">Aucune conversation (message seul).</p>'
    return '<ol class="st120-fil">%s</ol>' % ''.join(
        '<li class="st120-%s"><strong>%s</strong> %s</li>' % ('ia' if t['qui'] == 'ia' else 'appelant', e('Assistante :' if t['qui'] == 'ia' else 'Appelant :'),
                                                            e(t['texte'])) for t in conv)


def _appel_html(desk, acteur, role, a):
    decision = role in S.ROLES_DECISION
    titre = a['nom'] or a['numero_masque'] or 'numéro inconnu'
    badges = [_badge(ETATS_APPEL.get(a['etat'], a['etat']), 'traite' if a['etat'] == 'traite' else 'rappeler')]
    if a['urgence']:
        badges.append(_badge('Urgent', 'urgent'))
    if a['simulation']:
        badges.append(_badge('Appel simulé', 'simule'))
    badges.append(_badge('Sortant' if a['sens'] == 'sortant' else 'Entrant'))
    corps = {'appel': a['id']}
    fiche = ['<dl class="st120-coord"><dt>Nom</dt><dd>%s</dd><dt>Numéro présenté</dt><dd>%s</dd><dt>Numéro de rappel</dt><dd>%s</dd>'
             '<dt>Motif</dt><dd>%s</dd><dt>Dossier évoqué</dt><dd>%s</dd></dl>' % (
                 e(a['nom'] or '—'), e(a['numero_masque'] or '—'), e(a['numero_rappel'] or a['numero'] or '—'),
                 e(S.MOTIFS.get(a['motif'], '—')), e(a['dossier_evoque'] or '—'))]
    if a['dossier']:
        fiche.append('<p>Rattaché au dossier <strong>%s</strong>.</p>' % e(a['dossier']))
    else:
        if a['dossier_propose']:
            fiche.append('<p class="st120-propose">Dossier probable : <strong>%s</strong> (%s). Rien n’est rattaché sans votre geste.</p>' % (
                e(a['dossier_propose']), e(a['dossier_propose_raison'])))
        fiche.append(_choix_dossier(desk, acteur, role, a['dossier_propose'], corps=corps))
    for c in a['creneaux']:
        ligne = 'Créneau choisi par l’appelant : %s — %s' % (c['libelle'], ETATS_CRENEAU.get(c['etat'], c['etat']))
        boutons = (_bouton('Confirmer le rendez-vous', 'creneau/confirmer', {'creneau': c['id']}, 'ax-btn') + ' ' +
                   _bouton('Refuser', 'creneau/refuser', {'creneau': c['id']})) if decision and c['etat'] == 'a_confirmer' else ''
        fiche.append('<p class="st120-creneau" data-etat="%s">%s %s</p>' % (e(c['etat'], quote=True), e(ligne), boutons))
    if a['notifications']:
        fiche.append('<p>Avocat prévenu : %s</p>' % e(' ; '.join('%s (%s)' % (dict(S.CANAUX).get(n['canal'], n['canal']), S.ETATS_NOTIF.get(n['etat'], n['etat']))
                                                               for n in a['notifications'])))
    if a['messages']:
        fiche.append('<p><a href="%s">Message enregistré : écouter dans Messages</a></p>' % e('?vue=messages#message-' + a['messages'][0], quote=True))
    fiche.append('<h4>Conversation (transcription écrite ; aucun audio de la conversation n’est gardé)</h4>' + _conversation_html(a['conversation']))
    actions = [_tel(a['numero_rappel'] or a['numero'])]
    actions.append(_bouton('Remettre « à rappeler »', 'appel/traite', dict(corps, traite=False)) if a['etat'] == 'traite'
                   else _bouton('Marquer traité', 'appel/traite', corps))
    if a['sens'] == 'entrant':
        actions.append(_bouton('Créer une tâche', 'appel/tache', corps))
    return ('<article class="st120-appel ax-card" id="appel-%s" data-urgence="%d"><header><h3>%s</h3><p class="st120-meta">%s · %s · %s %s</p></header>'
            '<p class="st120-resume">%s</p><details><summary>Fiche de l’appel</summary>%s</details><p class="st120-actions">%s</p></article>') % (
        e(a['id'], quote=True), int(a['urgence']), e(titre), e(_quand(desk, a['debut'])), e(_duree(a['duree'])), e(S.MOTIFS.get(a['motif'], 'Appel')),
        ''.join(badges), e(a['resume'] or 'Appel en cours.'), ''.join(fiche), ' '.join(x for x in actions if x))


def _simulateur_html():
    return ('<details class="st120-simulateur ax-card" id="st120-simulateur"><summary>Essayer le standard : appel simulé (pont factice local)</summary>'
            '<p class="ax-muted">Le pont factice signe les événements comme le pont du serveur et les remet en mémoire : aucun appel téléphonique, '
            'numéro fictif. Ce que vous écrivez tient lieu de transcription ; l’appel est marqué « simulé », aucune tâche n’est créée et l’avocat '
            'n’est pas réellement prévenu.</p>'
            '<label class="st120-case"><input type="checkbox" id="st120-sim-horaires" checked> Simuler pendant les heures d’ouverture</label>'
            '<p><button type="button" class="ax-btn" id="st120-sim-demarrer">Démarrer un appel simulé</button></p>'
            '<ol class="st120-fil" id="st120-sim-fil" aria-live="polite"></ol>'
            '<div class="st120-sim-saisie" id="st120-sim-saisie" hidden>'
            '<label for="st120-sim-texte">L’appelant dit…</label><div class="st120-ligne"><input type="text" id="st120-sim-texte" data-no-dictation '
            'maxlength="500"><button type="button" class="ax-btn" id="st120-sim-envoyer">Envoyer</button></div>'
            '<p class="st120-ligne"><button type="button" class="ax-btn ghost" data-st120-touche="0">Touche 0</button> '
            '<button type="button" class="ax-btn ghost" data-st120-touche="1">Touche 1</button> '
            '<button type="button" class="ax-btn ghost" data-st120-touche="2">Touche 2</button> '
            '<button type="button" class="ax-btn ghost" id="st120-sim-raccrocher">Raccrocher</button></p>'
            '<label for="st120-sim-message">Message laissé après le signal (transcription simulée)</label>'
            '<textarea id="st120-sim-message" rows="2" maxlength="2000" data-no-dictation></textarea>'
            '<p><button type="button" class="ax-btn" id="st120-sim-laisser">Laisser ce message</button></p></div>'
            '<p class="st120-statut" id="st120-sim-statut" role="status"></p></details>')


def vue_appels(desk, acteur, role, prefix):
    liste = S.appels(desk, acteur, role)
    html = _simulateur_html() if role in S.ROLES_DECISION else ''
    html += '<h2>Appels reçus et passés</h2>'
    html += ''.join(_appel_html(desk, acteur, role, a) for a in liste) or '<p class="ax-muted">Aucun appel pour le moment.</p>'
    try:
        from .reception567 import listing
        anciens = listing(desk)
    except Exception:   # noqa: BLE001
        anciens = []
    if anciens:
        html += ('<details class="st120-anciens"><summary>Demandes de l’accueil par touches (motifs fermés)</summary><p class="ax-muted">Le numéro appelant '
                 'ne constitue pas une preuve d’identité.</p>%s</details>') % ''.join(
            '<article class="mission567-card"><h3>%s</h3><p>%s</p><pre>%s</pre><a href="%s">Traiter dans les tâches</a></article>' % (
                e(r['channel'] + ' — ' + (S.masquer(r['caller']) or 'coordonnées purgées')), e(_quand(desk, r['at'])),
                e(r['text'] or 'Message purgé selon la rétention configurée.'), e(prefix + '/taches', quote=True)) for r in anciens)
    return html


def _message_html(desk, acteur, role, prefix, m):
    decision = role in S.ROLES_DECISION
    titre = m['nom'] or m['numero_masque'] or 'numéro inconnu'
    badges = []
    if m['urgence']:
        badges.append(_badge('Urgent', 'urgent'))
    if m['simulation']:
        badges.append(_badge('Appel simulé', 'simule'))
    if m['conserver']:
        badges.append(_badge('Gardé avec le dossier'))
    if m['audio_present']:
        audio = '<audio controls preload="none" src="%s"></audio>' % e(prefix + '/api440/' + PREFIXE + 'audio?id=' + m['id'], quote=True)
    else:
        audio = '<p class="ax-muted">Audio supprimé le %s ; la transcription est gardée.</p>' % e(_quand(desk, m['audio_supprime_le']))
    source = {'locale': 'Transcription locale (serveur du cabinet)', 'simulation': 'Transcription simulée (pont factice)'}.get(m['transcription_source'], 'Transcription')
    if m['transcription_etat'] == 'indisponible':
        transcription = '<p class="ax-alert">%s</p>' % e(S.MESSAGES['transcription_indisponible'])
    else:
        transcription = '<blockquote class="st120-transcription"><p class="ax-muted">%s</p><p>%s</p></blockquote>' % (e(source), e(m['transcription'] or '(vide)'))
    corps = {'appel': m['appel']}
    actions = [_tel(m['numero_rappel'] or m['numero']), _bouton('Créer une tâche', 'appel/tache', corps)]
    if m['transcription_etat'] in ('indisponible', 'vide') and m['audio_present']:
        actions.append(_bouton('Retranscrire', 'message/retranscrire', {'message': m['id']}))
    if decision:
        actions.append(_bouton('Ne plus garder avec le dossier', 'message/conserver', {'message': m['id'], 'garder': False}) if m['conserver']
                       else _bouton('Garder avec le dossier', 'message/conserver', {'message': m['id']}))
    rattacher = '<p>Rattaché au dossier <strong>%s</strong>.</p>' % e(m['dossier']) if m['dossier'] else _choix_dossier(desk, acteur, role, m['dossier_propose'], corps=corps)
    return ('<article class="st120-message ax-card" id="message-%s"><header><h3>%s</h3><p class="st120-meta">%s · %s · %s %s</p></header>%s%s'
            '<p class="st120-resume">%s</p>%s<p class="st120-actions">%s</p></article>') % (
        e(m['id'], quote=True), e(titre), e(_quand(desk, m['cree'])), e('%.0f s' % (m['audio_duree'] or 0)), e(S.MOTIFS.get(m['motif'], 'Message')),
        ''.join(badges), audio, transcription, e(m['resume']), rattacher, ' '.join(x for x in actions if x))


def vue_messages(desk, acteur, role, prefix):
    html = ''
    r = S.reglages(desk)
    if role == 'administrateur':
        echus = S.echeances(desk)
        if echus:
            lignes = ''.join('<li><label class="st120-case"><input type="checkbox" data-st120-echu="%s"> %s — %s (%s)</label></li>' % (
                e(x['id'], quote=True), e(_quand(desk, x['cree'])), e(x['nom'] or S.masquer(x['numero']) or 'numéro inconnu'),
                e('transcription gardée' if x['transcription_etat'] == 'faite' else 'transcription absente')) for x in echus)
            html += ('<section class="st120-conservation ax-card" id="st120-conservation"><h2>Conservation de l’audio</h2>'
                     '<p>%d message(s) ont dépassé la durée de conservation réglée (%d jours). Leur suppression vous est proposée ; rien n’est '
                     'supprimé sans votre accord. Les transcriptions et les fiches restent.</p><ul class="st120-liste">%s</ul><p>%s</p></section>') % (
                len(echus), r['conservation_jours'], lignes,
                '<button type="button" class="ax-btn danger" id="st120-supprimer-audios">Supprimer l’audio des messages cochés</button>')
        else:
            html += '<p class="ax-muted st120-conservation-vide">Aucun audio n’a dépassé la durée de conservation réglée (%d jours).</p>' % r['conservation_jours']
    liste = S.messages(desk, acteur, role)
    html += '<h2>Messages enregistrés</h2>'
    html += ''.join(_message_html(desk, acteur, role, prefix, m) for m in liste) or '<p class="ax-muted">Aucun message enregistré.</p>'
    return html


def _programme_html(desk, role, p):
    decision = role in S.ROLES_DECISION
    corps = {'programme': p['id']}
    boutons = []
    if decision and p['etat'] == 'a_valider':
        boutons += [_bouton('Valider cet appel', 'programme/valider', corps, 'ax-btn'), _bouton('Refuser', 'programme/refuser', corps)]
    if decision and p['etat'] == 'valide' and p['validation_a_jour']:
        boutons.append('<span class="st120-ligne"><label><span class="st120-sr">Réponse fictive de l’appelé</span><input type="text" '
                       'data-st120-reponse placeholder="Réponse fictive de l’appelé" maxlength="300" data-no-dictation></label>%s</span>'
                       % _bouton('Lancer en simulation', 'programme/lancer', dict(corps, simulation=True), 'ax-btn'))
        boutons.append('<button type="button" class="ax-btn ghost" disabled>Lancer l’appel réel</button> %s' % _badge('Bientôt disponible', 'bientot'))
    if p['etat'] in ('a_valider', 'valide'):
        boutons.append(_bouton('Annuler', 'programme/annuler', corps))
    plage = '%s — %s' % (_quand(desk, p['plage_debut']), _quand(desk, p['plage_fin'])[-5:])
    compte = ('<details open><summary>Compte rendu</summary><pre class="st120-compte-rendu">%s</pre></details>' % e(p['compte_rendu'])) if p['compte_rendu'] else ''
    return ('<article class="st120-programme ax-card" id="programme-%s" data-etat="%s"><header><h3>%s</h3><p class="st120-meta">%s %s</p></header>'
            '<dl class="st120-coord"><dt>Objet</dt><dd>%s</dd><dt>Texte validé dit par l’assistante</dt><dd>%s</dd><dt>Essais</dt><dd>%d sur %d</dd></dl>%s'
            '<p class="st120-actions">%s</p></article>') % (
        e(p['id'], quote=True), e(p['etat'], quote=True), e((p['nom'] or 'Correspondant') + ' — ' + p['numero_masque']), e(plage),
        _badge(ETATS_PROGRAMME.get(p['etat'], p['etat']), 'traite' if p['etat'] == 'termine' else ''),
        e(p['objet_libelle']), e(p['texte']), int(p['essais']), int(p['essais_max']), compte, ' '.join(boutons))


def vue_appeler(desk, acteur, role, prefix):
    from .common import load_matters
    r = S.reglages(desk)
    s = r['appels_sortants']
    contacts = S.contacts_avec_numero(desk)
    caches = S._visibles(desk, acteur, role)
    html = ('<section class="ax-card st120-appeler"><h2>Appeler un numéro</h2><p class="ax-muted">L’appel depuis la ligne SIP du cabinet (vous parlez '
            'depuis le poste, ou le serveur rappelle d’abord votre téléphone) attend l’essai réel avec la ligne du cabinet.</p>'
            '<div class="st120-champs"><label>Numéro<input type="tel" id="st120-appeler-numero" autocomplete="off" data-no-dictation></label>'
            '<label>Nom (facultatif)<input type="text" id="st120-appeler-nom" data-no-dictation></label></div>'
            '<p class="st120-actions"><button type="button" class="ax-btn ghost" disabled>Appeler depuis la ligne du cabinet</button> %s '
            '<a class="ax-btn" id="st120-appeler-tel" href="tel:">Appeler avec votre téléphone</a></p></section>') % _badge('Bientôt disponible', 'bientot')
    choix_contacts = ''.join('<option value="%s">%s</option>' % (e(c['id'], quote=True), e(c['nom'] + ' — ' + c['numero_masque'])) for c in contacts)
    dossiers = ''.join('<option value="%s">%s</option>' % (e(str(m['id']), quote=True), e(str(m['id']) + ' — ' + str(m.get('client_name') or '')))
                       for m in load_matters(desk.c, unfiltered=True) if str(m['id']) not in caches)
    objets = ''.join('<option value="%s">%s</option>' % (e(k, quote=True), e(v)) for k, v in S.OBJETS)
    html += ('<section class="ax-card st120-programmer" id="st120-programmer"><h2>Appels confiés à l’assistante</h2>'
             '<p class="ax-muted">L’assistante annonce d’emblée qu’elle est l’assistante virtuelle du cabinet, s’en tient à l’objet et au texte validés par '
             'l’avocat, ne donne aucun conseil juridique, prend une réponse ou un message et propose de faire rappeler l’avocat. Seulement vers un '
             'client, un contact ou un correspondant d’un dossier (jamais de démarchage), dans les heures d’appel réglées (%s, de %s à %s) ; '
             'chaque appel est validé une fois par l’avocat avant de partir ; arrêt immédiat si l’appelé le demande.</p>'
             '<div class="st120-champs">'
             '<label>Contact<select id="st120-pg-contact"><option value="">Choisir un contact…</option>%s</select></label>'
             '<label>Ou numéro d’un correspondant connu<input type="tel" id="st120-pg-numero" autocomplete="off" data-no-dictation></label>'
             '<label>Nom (facultatif)<input type="text" id="st120-pg-nom" maxlength="120" data-no-dictation></label>'
             '<label>Dossier (facultatif)<select id="st120-pg-dossier"><option value="">Aucun</option>%s</select></label>'
             '<label>Objet<select id="st120-pg-objet">%s</select></label>'
             '<label>Précision de l’objet (pour « Autre »)<input type="text" id="st120-pg-precision" maxlength="200" data-no-dictation></label>'
             '<label class="st120-large">Texte exact que dira l’assistante (600 caractères au plus)<textarea id="st120-pg-texte" rows="3" maxlength="600" data-no-dictation></textarea></label>'
             '<label>Date<input type="date" id="st120-pg-date"></label>'
             '<label>De<input type="time" id="st120-pg-debut" value="%s"></label><label>À<input type="time" id="st120-pg-fin" value="%s"></label>'
             '<label>Essais<select id="st120-pg-essais"><option>1</option><option>2</option><option>3</option></select></label></div>'
             '<p><button type="button" class="ax-btn" id="st120-pg-creer">Enregistrer l’appel (à valider par l’avocat)</button></p>'
             '<p class="st120-statut" id="st120-pg-statut" role="status"></p></section>') % (
        e(', '.join(JOURS[j] for j in s['jours'])), e(s['debut']), e(s['fin']), choix_contacts, dossiers, objets, e(s['debut']), e(s['fin']))
    liste = S.programmes(desk, acteur, role)
    html += '<h2>Appels programmés</h2>' + (''.join(_programme_html(desk, role, p) for p in liste) or '<p class="ax-muted">Aucun appel programmé.</p>')
    return html


def _reglages_standard_html(desk):
    r = S.reglages(desk)
    i, o, s, n = r['informations'], r['ouverture'], r['appels_sortants'], r['notification']

    def jours(nom, choisis, cle):
        return '<fieldset class="st120-jours"><legend>%s</legend>%s</fieldset>' % (e(nom), ''.join(
            '<label class="st120-case"><input type="checkbox" data-st120-jour="%s" value="%d"%s> %s</label>' % (
                cle, j, ' checked' if j in choisis else '', e(JOURS[j])) for j in range(7)))
    plages = o['plages'] + [['', '']] * (2 - len(o['plages']))
    regles = ''.join('<label class="st120-case"><input type="checkbox" data-st120-regle="%s"%s> %s</label>' % (
        e(k, quote=True), ' checked' if k in r['regles_urgence'] else '', e(l)) for k, l, _m in S.REGLES_URGENCE)
    portable = bool(n.get('sms_numero_file'))
    service = S.service_sms(desk)
    return ('<section class="ax-card st120-reglages-standard" id="st120-reglages" data-version="%d"><h2>Réglages du standard</h2>'
            '<div class="st120-champs"><label>Nom annoncé (« vous êtes bien au cabinet… »)<input type="text" data-st120-r="nom_cabinet" value="%s" maxlength="120"></label></div>'
            '<h3>Informations publiques données par l’assistante</h3><div class="st120-champs">'
            '<label>Adresse<input type="text" data-st120-r="informations.adresse" value="%s" maxlength="400"></label>'
            '<label>Horaires<input type="text" data-st120-r="informations.horaires" value="%s" maxlength="400"></label>'
            '<label>Accès<input type="text" data-st120-r="informations.acces" value="%s" maxlength="400"></label>'
            '<label>Pièces à apporter à un premier rendez-vous<input type="text" data-st120-r="informations.pieces" value="%s" maxlength="400"></label></div>'
            '<h3>Heures d’ouverture (en dehors : message seul)</h3>%s<div class="st120-champs">'
            '<label>Matin, de<input type="time" data-st120-r="plage0.debut" value="%s"></label><label>à<input type="time" data-st120-r="plage0.fin" value="%s"></label>'
            '<label>Après-midi, de<input type="time" data-st120-r="plage1.debut" value="%s"></label><label>à<input type="time" data-st120-r="plage1.fin" value="%s"></label></div>'
            '<h3>Heures des appels confiés à l’assistante</h3>%s<div class="st120-champs">'
            '<label>De<input type="time" data-st120-r="sortants.debut" value="%s"></label><label>À<input type="time" data-st120-r="sortants.fin" value="%s"></label></div>'
            '<h3>Message d’accueil enregistré (IA en pause, en dehors des heures)</h3>'
            '<label class="st120-large"><span class="st120-sr">Message d’accueil enregistré</span><textarea data-st120-r="message_accueil" rows="3" maxlength="800" data-no-dictation>%s</textarea></label>'
            '<h3>Urgence : l’avocat est prévenu tout de suite</h3>%s'
            '<label class="st120-large">Mots d’urgence propres au cabinet (un par ligne)<textarea data-st120-r="mots_urgence" rows="3" data-no-dictation>%s</textarea></label>'
            '<div class="st120-champs"><label class="st120-case"><input type="checkbox" data-st120-r="notification.talk"%s> Message dans Nextcloud Talk (salon privé « %s »)</label>'
            '<label>Courriel de l’avocat<input type="email" data-st120-r="notification.courriel" value="%s" autocomplete="off"></label>'
            '<label class="st120-case"><input type="checkbox" data-st120-r="notification.sms"%s> SMS (seulement si un service SMS est réglé)</label>'
            '<label>Portable de l’avocat pour le SMS (rangé au coffre, jamais réaffiché)<input type="password" data-st120-r="notification.sms_numero" '
            'autocomplete="new-password" placeholder="%s"></label></div><p class="ax-muted">Service SMS : %s</p>'
            '<h3>Conservation et export</h3><div class="st120-champs">'
            '<label>Durée de conservation de l’audio des messages, en jours (7 à 365)<input type="number" min="7" max="365" data-st120-r="conservation_jours" value="%d"></label>'
            '<label>Audio dans l’export du cabinet<select data-st120-r="audio_export"><option value="inclure"%s>Inclure l’audio</option>'
            '<option value="exclure"%s>Exclure l’audio (transcriptions seulement)</option></select></label></div>'
            '<p class="ax-muted">À l’échéance, la suppression de l’audio est proposée à l’administrateur (rubrique Messages), jamais faite '
            'sans son accord ; la transcription reste avec la fiche.</p>'
            '<p><button type="button" class="ax-btn" id="st120-reglages-enregistrer">Enregistrer les réglages du standard</button></p>'
            '<p class="st120-statut" id="st120-reglages-statut" role="status"></p>'
            '<details><summary>Texte d’information pour le site et la messagerie vocale</summary><p class="ax-muted">À relire et adapter : texte '
            'sous la responsabilité du cabinet.</p><textarea readonly rows="6" class="st120-large" aria-label="Texte d’information">%s</textarea></details>'
            '<details><summary>Ce qui reste à vérifier avec la ligne SIP réelle du cabinet</summary><ul>%s</ul></details></section>') % (
        int(r['version']), e(r['nom_cabinet'], quote=True), e(i['adresse'], quote=True), e(i['horaires'], quote=True), e(i['acces'], quote=True),
        e(i['pieces'], quote=True), jours('Jours d’ouverture', o['jours'], 'ouverture'), e(plages[0][0], quote=True), e(plages[0][1], quote=True),
        e(plages[1][0], quote=True), e(plages[1][1], quote=True), jours('Jours d’appel', s['jours'], 'sortants'), e(s['debut'], quote=True), e(s['fin'], quote=True),
        e(r['message_accueil']), regles, e('\n'.join(r['mots_urgence'])), ' checked' if n.get('talk') else '', e(S.SALON_TALK), e(n.get('courriel') or '', quote=True),
        ' checked' if n.get('sms') else '', e('Enregistré ; laisser vide pour le conserver' if portable else 'À saisir', quote=True),
        e('Bland (la demande d’envoi est préparée, à confirmer dans Bland)' if service else 'aucun service SMS réglé : aucun SMS ne part'),
        r['conservation_jours'], ' selected' if r['audio_export'] == 'inclure' else '', ' selected' if r['audio_export'] == 'exclure' else '',
        e(S.texte_information_rgpd(desk, r)), ''.join('<li>%s</li>' % e(x) for x in S.RESTE_A_QUALIFIER))


def vue_reglages(desk, acteur, role, prefix, env):
    if role != 'administrateur':
        return '<p class="ax-alert" role="status">Réservé à l’administrateur.</p>'
    html = ''
    try:   # carte « Accueil téléphonique » du lot FO (moteur, ligne SIP, jeton, voix) : la même que dans Paramètres › Connexions
        from .telephonie56120 import reglages_accueil
        html += reglages_accueil(desk, prefix, role, env)
    except Exception:   # noqa: BLE001 — la page reste utilisable sans la carte
        html += '<p class="ax-alert" role="status">Section indisponible pour le moment.</p>'
    return html + _reglages_standard_html(desk)


def page(desk, auth, prefix, env, args=None):
    """Corps de /accueil-administratif (gabarit commun ``web440.shell``), rubrique ``?vue=`` (Appels par défaut)."""
    from .web440 import shell
    from .web567 import actor
    acteur, role = actor(env)
    S.ensure_schema(desk)
    vue = str((args or {}).get('vue') or 'appels')
    vue = vue if vue in dict(VUES) else 'appels'
    etat = S.etat(desk, acteur, role)
    corps = {'appels': lambda: vue_appels(desk, acteur, role, prefix), 'messages': lambda: vue_messages(desk, acteur, role, prefix),
             'appeler': lambda: vue_appeler(desk, acteur, role, prefix), 'reglages': lambda: vue_reglages(desk, acteur, role, prefix, env)}[vue]()
    body = ('<div class="st120" id="standard56120" data-vue="%s" data-role="%s"><h1>Accueil administratif — standard du cabinet</h1>'
            '<p class="ax-muted">L’assistante virtuelle répond au nom du cabinet, prend les messages (audio et transcription) et propose des '
            'créneaux « à confirmer ». Elle annonce toujours qu’elle est un assistant automatique et ne donne aucun conseil juridique.</p>%s%s'
            '<p class="st120-statut" id="st120-statut" role="status" aria-live="polite"></p>'
            '<section class="st120-vue" id="st120-%s" aria-labelledby="st120-titre-%s"><h2 class="st120-sr" id="st120-titre-%s">%s</h2>%s</section>'
            '<p class="ax-muted">Les frais de téléphonie (ligne SIP, Twilio, WhatsApp) sont facturés par leurs fournisseurs ; AxiorHub ne les a pas '
            'mesurés et ne les présente pas comme nuls.</p>'
            '<script defer src="%s"></script></div>') % (
        e(vue, quote=True), e(role, quote=True), _etat_html(desk, role, etat), _onglets(prefix, vue), e(vue, quote=True), e(vue, quote=True),
        e(vue, quote=True), e(dict(VUES)[vue]), corps, e(prefix + '/static/' + SCRIPT, quote=True))
    return shell('Accueil administratif', body, prefix, auth['csrf'], '/accueil-administratif')

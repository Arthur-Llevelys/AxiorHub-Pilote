"""5.6.73 : page « Navigateur supervisé » et routes ``/api440/m5673/...`` (poste Windows ou Ubuntu seulement).

- GET ``etat`` : séance en cours (état, question en attente, pas, fichiers, résumé) ;
- POST ``lancer`` (tâche, dossier), ``decision`` (autoriser, refuser, toujours, reprendre), ``main`` (prendre / rendre la main),
  ``arreter``, ``fermer`` (fermer le navigateur) : avocat, assistant, administrateur ;
- POST ``sites`` : liste des sites autorisés (avocat, administrateur) ;
- POST ``fenetre_normale`` (5.6.113) : « Se connecter dans une fenêtre normale » (même profil, sans pilotage ; l'avocat se connecte lui-même).
- POST ``ressources`` (5.6.118, lot C) : ressources des sites (sous-domaines, CDN : lecture seule, aucun envoi) (avocat, administrateur) ;
- POST ``origines`` (5.6.118, lot C) : origines du cabinet auto-hébergées (ex. Invoice Ninja sur le réseau local) (administrateur).
- 5.6.118 (lot I) : ``lancer`` reçoit l'accord de la mission (``accord`` ou ``mission``), vérifié puis remis à ``navigateur5673.start(autorisation=…)``.
- 5.6.118 (lot K2) : sur le serveur ou dans l'ExApp, ``lancer`` CONFIE l'étape à un poste appairé (``delegation56118``) ou la met en attente
  (« Cette étape nécessite un poste connecté ») ; ``etat`` rend alors les postes et les étapes confiées. Rien ne s'exécute sur le serveur.
"""
from html import escape as e
import re

from .common import Stop

WORK = ('lancer', 'decision', 'main', 'arreter', 'fermer', 'fenetre_normale', 'vue', 'vue/image', 'vue/geste')   # 5.6.124 (lot 3) : vue en direct
LAWYER = ('sites', 'ressources')
ADMIN = ('origines',)
REGLAGES = LAWYER + ADMIN           # se règlent aussi depuis les Paramètres, sans poste
POSTE_REQUIS = 'Cette étape nécessite un poste connecté.'


def allowed(role, route):
    route = route.split('?', 1)[0]
    if route in WORK or route == 'etat':
        return role in ('administrateur', 'avocat', 'assistant')
    if route in ADMIN:
        return role == 'administrateur'
    return route in LAWYER and role in ('administrateur', 'avocat')


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import json_out
    from .web567 import actor
    from . import navigateur5673 as nv
    owner, role = actor(env)
    route = name[len('m5673/'):].split('?', 1)[0]
    if route not in WORK + REGLAGES + ('etat',):
        raise Stop('route_inconnue')
    if not allowed(role, route):
        raise Stop('role_insuffisant')
    from .poste56109 import _poste_local
    local = _poste_local(auth, desk)
    if route not in REGLAGES and not local:   # 5.6.113 : la liste des sites se règle aussi depuis les Paramètres
        if route in ('lancer', 'etat'):     # 5.6.118 (lot K2) : étape confiée à un poste appairé, ou en attente d'un poste connecté
            return _delegation(env, desk, auth, route, method, owner, role, json_out)
        raise Stop('navigateur_reserve_au_poste')            # 5.6.118 (lot C) : « Cette étape nécessite un poste connecté »
    if route in REGLAGES:
        if method != 'POST':
            raise Stop('methode_refusee')
        from .web5634 import _post
        data = _post(env, auth, 20_000)
        if route == 'ressources':
            from .barriere_reseau56118 import enregistrer_ressources
            return json_out(enregistrer_ressources(desk, owner, str(data.get('ressources') or '')))
        if route == 'origines':
            from .barriere_reseau56118 import enregistrer_origines
            return json_out(enregistrer_origines(desk, owner, role, str(data.get('origines') or '')))
        return json_out(nv.save_sites(desk, owner, str(data.get('sites') or '')))
    mgr = nv.manager(desk.c)
    if route == 'vue/image':   # 5.6.124 (lot 3) : image JPEG de l'onglet piloté, jeton court lié à la séance et à la personne
        from . import vue_directe56124 as vd
        donnees, numero, _meta = vd.image(mgr, str(args.get('id') or ''), owner, role, str(args.get('jeton') or ''))
        return {'status': '200 OK', 'kind': 'image/jpeg', 'body': donnees, 'headers': [('Cache-Control', 'no-store'), ('X-AxiorHub-Image', str(numero))]}
    if route == 'etat':
        s = mgr.session
        # 5.6.113 (lot 12) : les envois à Ordalie en file sont lancés par le fil du service (``ordalie56113.demarrer_lanceur``), jamais ici
        return json_out({'seance': s.public() if s is not None else None, 'fenetre_normale': mgr.etat_normale()})
    if method != 'POST':
        raise Stop('methode_refusee')
    from .web5634 import _post
    data = _post(env, auth, 20_000)
    if route == 'lancer':
        matter = str(data.get('dossier') or '')
        if matter:
            from .common import load_matters
            from .membres5650 import viewer_hidden
            if matter in (viewer_hidden() or frozenset()):
                raise Stop('dossier_reserve')
            if not any(str(m['id']) == matter for m in load_matters(desk.c)):
                raise Stop('dossier_inconnu')
        tache = str(data.get('tache') or '')
        site = str(data.get('site') or '')
        if site.startswith('site:'):   # 5.6.113 : site choisi dans la liste des sites autorisés : la consigne le précise à l'agent
            site = site[5:]
            if site not in nv.sites(desk):
                raise Stop('site_invalide')
            tache = 'Sur le site %s : %s' % (site, tache)
        preuve = str(data.get('preuve') or '')   # 5.6.109 (lot O) : preuve de fin exigée (fichier reçu, page enregistrée) ; rôle relu à la reprise
        # 5.6.118 (lot I, I1) : accord de mission (désigné par son identifiant ou par la mission) vérifié MAINTENANT (état, intégrité, compte,
        # droits, site choisi), puis remis à la séance, qui le relit à chaque pas. Site hors accord : extension précise demandée, rien ne part.
        from .accord56118 import pour_navigateur
        accord = pour_navigateur(desk, (owner, role), str(data.get('accord') or ''), str(data.get('mission') or ''), site if '.' in site else '')
        out = mgr.start(owner, tache, matter, role=role, preuves=(preuve,) if preuve else (), autorisation=accord)
        desk.audit('navigateur5673_lancement', {'seance': out['id'], 'dossier': matter, 'par': str(owner)[:80], 'accord': accord[:16]})
        return json_out({'ok': True, 'seance': out, 'message': 'L’agent démarre dans la fenêtre du navigateur.'})
    sid = str(data.get('id') or '')
    if route in ('vue', 'vue/geste'):   # 5.6.124 (lot 3) : jeton de la vue ; gestes seulement quand la main est à la personne (acquittée)
        from . import vue_directe56124 as vd
        if route == 'vue':
            return json_out(vd.ouvrir(mgr, sid, owner, role))
        return json_out(vd.geste(mgr, sid, owner, role, str(data.get('jeton') or ''), data.get('geste') if isinstance(data.get('geste'), dict) else {}))
    if route == 'decision':
        choice = str(data.get('choix') or '')
        out = mgr.decide(sid, choice, str(data.get('reponse') or ''))
        desk.audit('navigateur5673_decision', {'seance': sid, 'choix': choice, 'par': str(owner)[:80]})
        return json_out({'ok': True, 'seance': out, 'message': {'autoriser': 'Autorisé.', 'refuser': 'Refusé.', 'toujours': 'Site ajouté à la liste.',
                                                                'reprendre': 'L’agent reprend.'}.get(choice, 'Enregistré.')})
    if route == 'main':
        on = str(data.get('prendre') or '') in ('1', 'oui', 'true')
        out = mgr.take(sid, on, acteur=(owner, role), desk=desk)   # 5.6.109 (lot O, G13) : main rendue seulement une fois acquittée
        return json_out({'ok': True, 'seance': out, 'message': ('La main est à vous : plus aucune commande de l’agent n’est en cours.' if out.get('main_acquittee')
                                                                else 'Transfert de la main en cours : attendez la confirmation avant toute saisie.')
                         if on else 'L’agent reprend : nouvelle observation de la page, droits relus.'})
    if route == 'arreter':
        out = mgr.stop(sid)
        desk.audit('navigateur5673_arret', {'seance': sid, 'par': str(owner)[:80]})
        return json_out({'ok': True, 'seance': out, 'message': 'Arrêt demandé.'})
    if route == 'fermer':
        return json_out(mgr.close_browser())
    if route == 'fenetre_normale':
        out = mgr.fenetre_normale(owner, role, str(data.get('adresse') or ''))
        desk.audit('navigateur5673_fenetre_normale', {'par': str(owner)[:80], 'adresse': nv.nav.history_url(str(data.get('adresse') or ''))[:200]})
        return json_out({**out, 'message': 'Fenêtre normale ouverte avec le profil d’AxiorHub : connectez-vous vous-même, fermez-la, puis « Reprendre ».'})
    return json_out(nv.save_sites(desk, owner, str(data.get('sites') or '')))


def _verifier_dossier(desk, matter):
    from .common import load_matters
    from .membres5650 import viewer_hidden
    if matter in (viewer_hidden() or frozenset()):
        raise Stop('dossier_reserve')
    if not any(str(m['id']) == matter for m in load_matters(desk.c)):
        raise Stop('dossier_inconnu')


def _delegation(env, desk, auth, route, method, owner, role, json_out):
    """5.6.118 (lot K2) : serveur ou ExApp — l'étape est confiée au poste appairé prêt (un seul exécute), ou elle attend un poste connecté."""
    from . import delegation56118 as D
    from . import navigateur5673 as nv
    if route == 'etat':
        return json_out({'seance': None, 'delegation': D.etat_serveur(desk, (owner, role)), 'poste_requis': POSTE_REQUIS})
    if method != 'POST':
        raise Stop('methode_refusee')
    from .web5634 import _post
    data = _post(env, auth, 20_000)
    matter = str(data.get('dossier') or '')
    if matter:
        _verifier_dossier(desk, matter)
    site = str(data.get('site') or '')
    if site == 'ordalie':
        raise Stop('navigateur_reserve_au_poste')
    if site.startswith('site:'):
        site = site[5:]
        if site not in nv.sites(desk):
            raise Stop('site_invalide')
    from .accord56118 import pour_navigateur
    accord = pour_navigateur(desk, (owner, role), str(data.get('accord') or ''), str(data.get('mission') or ''), site if '.' in site else '')
    mission = str(data.get('mission') or '') if re.fullmatch(r'[0-9a-f]{32}', str(data.get('mission') or '')) else ''
    out = D.demander(desk, (owner, role), str(data.get('tache') or ''), site, matter, mission, accord, str(data.get('cle') or ''),
                     str(data.get('poste') or ''))
    message = (D.MESSAGES['demandee'] % out['poste']) if out['etat'] == 'confiee' else (
        D.MESSAGES['choisir'] if out['etat'] == 'a_choisir' else D.MESSAGES['en_attente'])
    return json_out({'ok': True, 'delegation': out, 'message': message})


def delegation_html(desk, prefix, args, env, auth=None):
    """5.6.118 (lot K2) : page du navigateur sur le serveur — l'étape est confiée à un poste appairé ; état réel des postes et des étapes."""
    import json
    from . import delegation56118 as D
    from . import navigateur5673 as nv
    from .common import load_matters, matter_display
    from .membres5650 import viewer_hidden
    from .web567 import actor
    acteur = actor(env)
    etat = D.etat_serveur(desk, acteur)
    hidden = viewer_hidden() or frozenset()
    choisi = str(args.get('dossier') or args.get('matter') or '')
    options = ''.join('<option value="%s"%s>%s</option>' % (e(str(m['id']), quote=True), ' selected' if str(m['id']) == choisi else '', e(matter_display(m)))
                      for m in load_matters(desk.c) if str(m['id']) not in hidden)
    sites = ''.join('<option value="site:%s">%s</option>' % (e(x, quote=True), e(x)) for x in nv.sites(desk))
    prets = [p for p in etat['postes'] if p['joignable']]
    if prets:
        statut = 'Étapes confiées à : %s' % ', '.join(p['libelle'] for p in prets)
    elif etat['postes']:
        statut = 'En attente d’un poste connecté : le poste associé ne s’est pas manifesté récemment.'
    else:
        statut = 'En attente d’un poste connecté : aucun poste appairé (Paramètres › IA et automatisations › Accès à ce poste).'
    mission = str(args.get('mission') or '')
    return ('<section class="n56118-delegation n5673-delegation" id="n5673-delegation" data-prefix="%(prefix)s">'
            '<p class="n56118-lien" role="status" data-dlg56118-statut><strong>%(statut)s</strong></p>'
            '<form class="n5673-start" data-dlg56118-lancer><label for="n5673-tache">Que doit faire l’agent ?</label>'
            '<textarea id="n5673-tache" name="tache" rows="2" required placeholder="Ex. : récupère l’extrait d’immatriculation de la société"></textarea>'
            '<div class="n5673-ligne"><label class="n5673-champ"><span>Site</span><select name="site"><option value="">Automatique</option>%(sites)s</select></label>'
            '<label class="n5673-champ n5673-champ-dossier"><span>Dossier</span><select name="dossier"><option value="">— aucun —</option>%(options)s</select></label>'
            '%(mission)s<button class="ax-btn" type="submit">Confier à un poste</button></div></form>'
            '<div data-dlg56118-liste>%(liste)s</div><script type="application/json" id="n5673-delegation-config">%(config)s</script></section>') % {
        'prefix': e(prefix, quote=True), 'statut': e(statut), 'sites': sites, 'options': options, 'liste': D.liste_etapes_html(etat['etapes']),
        'mission': ('<input type="hidden" name="mission" value="%s">' % e(mission)) if re.fullmatch(r'[0-9a-f]{32}', mission) else '',
        'config': json.dumps({'postes': etat['postes']}, ensure_ascii=False).replace('<', '\\u003c')}


# 5.6.113 (essai réel) : états en mots dans « Dernières séances » ; une séance non finie qui n'est plus celle du navigateur (application
# fermée, processus relancé) est dite interrompue, jamais « en_cours ».
ETATS_LISIBLES = {'termine': 'terminé', 'arrete': 'arrêté', 'erreur': 'interrompu', 'limite_atteinte': 'limite atteinte — à reprendre',
                  'a_verifier': 'à vérifier', 'demarrage': 'démarrage', 'en_cours': 'en cours', 'validation': 'accord demandé',
                  'site_a_autoriser': 'site à autoriser', 'attente_avocat': 'vous attend', 'main_a_l_avocat': 'main à l’avocat',
                  'transfert_de_controle': 'transfert de la main', 'en_pause': 'en pause', 'besoin_utilisateur': 'besoin de vous'}


def etat_lisible(etat, vivante=False):
    from . import navigateur5673 as nv
    if etat not in nv.FINALS and not vivante:
        return 'interrompu (séance non terminée)'
    return ETATS_LISIBLES.get(etat, 'inconnu')


def page_html(desk, prefix, args, env, auth=None):
    """5.6.113 (refonte validée par le cabinet) : l'essentiel tient dans un écran de portable (1366 × 768) sans défiler.

    De haut en bas : alertes d'une ligne (seulement si quelque chose empêche de travailler) ; confirmations et questions d'Ordalie, toujours
    au même endroit ; UN champ « Que doit faire l'agent ? » (un seul micro), avec sur la ligne du dessous le site (Automatique, Ordalie, un
    site autorisé), le dossier (prérempli) et « Envoyer » ; la mission en cours dans une seule carte ; les missions récentes (5 lignes) et
    « Tout l'historique » ; « Détails techniques » replié. Sites autorisés, réglages d'Ordalie, modèle du navigateur et accès à ce poste sont
    dans Paramètres › IA et automatisations › « Navigateur supervisé »."""
    import json
    from . import navigateur5673 as nv
    from .cdp5673 import find_browser
    from .common import load_matters, matter_display
    from .membres5650 import viewer_hidden
    intro = ('<p class="ax-muted">Confiez une tâche à l’agent : il travaille dans une fenêtre du navigateur de ce poste, que vous voyez. '
             'Il ne saisit jamais de mot de passe, de code ni de numéro de carte ; payer, envoyer, déposer, signer ou supprimer attendent '
             'votre accord ici. Les fichiers récupérés vont dans « %s » du dossier choisi.</p>' % e(nv.FOLDER))
    from .poste56109 import _poste_local
    if not _poste_local(auth, desk):   # 5.6.118 (lot C, K2) : serveur ou ExApp : le navigateur tourne sur un poste appairé, à qui l'étape est confiée
        return ('<section class="ax-card n5673"><h2>Navigateur supervisé</h2>%s<p class="notice" data-n5673-poste-requis><strong>%s</strong> '
                'Le navigateur supervisé fonctionne dans l’application AxiorHub Pilote pour Windows ou Ubuntu (poste de l’avocat), jamais sur le '
                'serveur du cabinet : l’étape est confiée à un poste appairé, avec l’accord de la personne sur ce poste.</p>%s</section>') % (
            intro, e(POSTE_REQUIS), delegation_html(desk, prefix, args, env, auth))
    found = find_browser()
    if not found:
        return ('<section class="ax-card n5673"><h2>Navigateur supervisé</h2>%s<p class="notice">Aucun navigateur compatible trouvé sur ce poste : '
                'installez Microsoft Edge, Google Chrome ou Chromium, puis rechargez la page.</p></section>') % intro
    from . import ordalie56113 as od
    o_cfg = od.reglages(desk)
    hidden = viewer_hidden() or frozenset()
    choisi = str(args.get('dossier') or args.get('matter') or '')
    from .membres5650 import load as _membres
    reserves = set((_membres(desk.c['state_dir']).get('reserves') or {}).keys())   # jamais pour Ordalie (désactivés quand Ordalie est choisi)
    options = ''.join('<option value="%s"%s%s>%s</option>' % (e(str(m['id']), quote=True), ' selected' if str(m['id']) == choisi else '',
                                                              ' data-reserve="1"' if str(m['id']) in reserves else '', e(matter_display(m)))
                      for m in load_matters(desk.c) if str(m['id']) not in hidden)
    sites = nv.sites(desk)
    choix_site = '<option value="">Automatique</option>' + ('<option value="ordalie">Ordalie</option>' if o_cfg['actif'] else '') + ''.join(
        '<option value="site:%s">%s</option>' % (e(x, quote=True), e(x)) for x in sites)
    reglages = prefix + '/parametres?rubrique=ia#navigateur-supervise'
    alertes = []
    if not o_cfg['actif']:
        alertes.append('Ordalie est désactivé par le cabinet.')
    try:
        from .navigateur56109 import etat_reglage
        m = etat_reglage(desk)
        if m.get('erreur'):
            alertes.append(str(m.get('message') or 'Modèle du navigateur indisponible.'))
        elif m.get('qualification_code') in ('a_requalifier', 'autre_modele'):
            alertes.append(('Modèle du navigateur :', str(m.get('qualification') or '').rstrip('.')))
    except Exception:   # noqa: BLE001 — l'alerte ne bloque jamais la page
        pass
    alerte_html = ''.join('<p class="n5673-alerte" role="status">%s <a href="%s">Paramètres</a></p>' % (
        ' '.join('<span>%s</span>' % e(y) for y in (x if isinstance(x, tuple) else (x,))), e(reglages, quote=True)) for x in alertes)
    genres = ''.join('<option value="%s">%s</option>' % (g, e(od.T('genre.' + g))) for g in od.GENRES)
    ordalie_options = ('<span class="n5673-ordalie" data-n5673-ordalie hidden>'
                       '<label class="n5673-champ"><span>Demande</span><select name="genre"><option value="">Selon la phrase</option>%s</select></label>'
                       '<label class="n5673-case"><input type="checkbox" name="pseudonymiser"%s><span>Pseudonymiser les noms</span></label>'
                       '<label class="n5673-case"><input type="checkbox" name="nouvelle"><span>Nouvelle conversation Ordalie</span></label></span>') % (
        genres, ' checked' if o_cfg['pseudonymiser'] else '')
    # missions récentes : 5 lignes (date, tâche, site, état en mots, résultat) ; Ordalie : lien vers sa réponse
    vivante = nv.manager(desk.c).session
    vivante = vivante.id if vivante is not None and vivante.state not in nv.FINALS else ''
    od.ensure_schema(desk)
    par_seance = {str(r['seance']): r['id'] for r in desk.db.execute("SELECT id, seance FROM ordalie56113_demandes WHERE seance<>'' ORDER BY id")}
    historique = nv.history(desk, 20)

    def ligne(h):
        ordalie = str(h['tache']).startswith('Ordalie')
        demande = par_seance.get(str(h['id']))
        if demande:
            resultat = '<a href="?ordalie=%d#o113-d%d">Voir la réponse</a>' % (demande, demande)
        else:
            resultat = e(', '.join(f['nom'] for f in h['fichiers'])[:160] or str(h.get('resume') or '')[:160] or '—')
        return '<tr><td>%s</td><td>%s</td><td>%s</td><td>%s</td><td>%s</td></tr>' % (
            e(h['debut'][:16].replace('T', ' ')), e(h['tache'][:120]), 'Ordalie' if ordalie else 'Web', e(etat_lisible(h['etat'], h['id'] == vivante)), resultat)
    tete = '<thead><tr><th>Date</th><th>Tâche</th><th>Site</th><th>État</th><th>Résultat</th></tr></thead>'
    recentes = ''.join(ligne(h) for h in historique[:5]) or '<tr><td colspan="5">Aucune mission.</td></tr>'
    toutes = ''.join(ligne(h) for h in historique) or '<tr><td colspan="5">Aucune mission.</td></tr>'
    config = {'ordalie': {'actif': o_cfg['actif'], 'api': prefix + '/api440/' + od.PREFIXE}}
    try:   # 5.6.118 (lot K2) : étapes confiées par le serveur du cabinet, à accepter sur ce poste
        from . import delegation56118 as D
        vp = D.vue_poste(desk)
        if vp.get('relie') and vp.get('a_consentir'):
            alerte_html += D.section_html(desk, actor_env(env), True)
    except Exception:   # noqa: BLE001 — la page reste utilisable
        pass
    from .seances56130 import carte_html as seances130_html   # 5.6.130 (lot NS) : Haiku et Hector AI, si le cabinet les a activés
    seances130 = seances130_html(desk, prefix, *actor_env(env), options=''.join(
        '<option value="%s">%s</option>' % (e(str(m['id']), quote=True), e(matter_display(m)))
        for m in load_matters(desk.c) if str(m['id']) not in hidden and str(m['id']) not in reserves))
    return ('<section class="ax-card n5673" id="n5673" data-prefix="%(prefix)s"><h2>Navigateur supervisé</h2>%(alertes)s'
            '<div class="n5673-confirmations" id="n5673-confirmations" aria-live="assertive"><div data-o113-question></div><div data-o113-a-autoriser></div></div>'
            '<form class="n5673-start" data-n5673="lancer"><label for="n5673-tache">Que doit faire l’agent ?</label>'
            '<textarea id="n5673-tache" name="tache" rows="2" required placeholder="Ex. : demande à Ordalie le délai de prescription de l’action en paiement, '
            'ou récupère l’extrait d’immatriculation de la société"></textarea>'
            '<div class="n5673-ligne"><label class="n5673-champ"><span>Site</span><select id="n5673-site" name="site">%(sites)s</select></label>'
            '<label class="n5673-champ n5673-champ-dossier"><span>Dossier</span><select id="n5673-dossier" name="dossier" data-c5670-search>'
            '<option value="">— aucun (fichiers gardés sur ce poste) —</option>%(options)s</select></label>%(ordalie)s'
            '%(mission)s<button class="ax-btn" type="submit">Envoyer</button></div></form>'
            '<section class="n5673-mission" id="n5673-mission" aria-label="Mission en cours"><div class="n5673-live" id="n5673-live" aria-live="polite"></div>'
            '<div data-o113-mission></div><p class="n5673-file" data-o113-file hidden></p></section>%(vue124)s'
            '<section class="n5673-recentes" aria-labelledby="n5673-recentes-titre"><h3 id="n5673-recentes-titre">Missions récentes</h3>'
            '<div class="table"><table class="n5673-table">%(tete)s<tbody>%(recentes)s</tbody></table></div>'
            '<details class="n5673-historique" id="n5673-historique"><summary>Tout l’historique</summary>'
            '<div class="table"><table class="n5673-table">%(tete)s<tbody>%(toutes)s</tbody></table></div>'
            '<div class="o113-demandes" data-o113-demandes aria-live="polite"></div></details></section>'
            '<details class="n5673-details" id="n5673-details"><summary>Détails techniques</summary>'
            '<p class="ax-muted">Navigateur utilisé : <code>%(found)s</code></p><div data-n5673-technique></div>'
            '<form data-n5673="fenetre_normale" class="n5673-normale"><p class="ax-muted">Certains sites, dont Google, refusent les connexions dans un '
            'navigateur piloté : une fenêtre ordinaire (même profil, sans pilotage) vous laisse vous connecter vous-même ; fermez-la ensuite.</p>'
            '<label for="n5673-adresse">Adresse du site (https)</label><input id="n5673-adresse" name="adresse" type="url" placeholder="https://">'
            '<button class="ax-btn ghost" type="submit">Se connecter dans une fenêtre normale</button></form>'
            '<p class="ax-muted">Sites autorisés, Ordalie, modèle du navigateur et accès à ce poste : <a href="%(reglages)s">Paramètres</a>.</p></details>'
            '<script type="application/json" id="n5673-config">%(config)s</script>'
            '<script type="application/json" data-o113-config>%(o113)s</script>'
            '<script defer src="%(js_ordalie)s"></script><script defer src="%(js_agent)s"></script></section>%(seances130)s') % {
        'mission': ('<input type="hidden" name="mission" value="%s">' % e(str(args.get('mission'))) if re.fullmatch(r'[0-9a-f]{32}', str(args.get('mission') or '')) else ''),
        'prefix': e(prefix, quote=True), 'alertes': alerte_html, 'sites': choix_site, 'options': options, 'ordalie': ordalie_options if o_cfg['actif'] else '',
        'tete': tete, 'recentes': recentes, 'toutes': toutes, 'found': e(found), 'reglages': e(reglages, quote=True),
        'config': json.dumps(config, ensure_ascii=False).replace('<', '\\u003c'),
        'o113': json.dumps(od.config_page(desk, prefix, args), ensure_ascii=False).replace('<', '\\u003c'),
        'js_ordalie': e(prefix + '/static/v56113-ordalie.js', quote=True), 'js_agent': e(prefix + '/static/v56113-ordalie-agent.js', quote=True),
        'vue124': vue124_html(prefix), 'seances130': seances130}


def vue124_html(prefix):
    """5.6.124 (lot 3) : « Voir en direct » — image de l'onglet que pilote l'agent ; gestes seulement quand la main est à vous."""
    return ('<details class="n124-vue" id="n124-vue"><summary>Voir en direct</summary>'
            '<p class="ax-muted" data-n124-etat aria-live="polite">Ouvrez ce panneau pendant une mission pour voir ce que fait l’agent.</p>'
            '<img class="n124-image" data-n124-image tabindex="0" alt="Page pilotée par l’agent" hidden>'
            '<p data-n124-outils hidden><button type="button" class="ax-btn ghost" data-n124-action="copier">Copier la sélection</button> '
            '<button type="button" class="ax-btn ghost" data-n124-action="coller">Coller</button> '
            '<span class="ax-muted">Mot de passe ou code : tapez-le dans la fenêtre du navigateur, jamais ici.</span></p>'
            '<script defer src="%s"></script></details>') % e(prefix + '/static/v56124-vue-directe.js', quote=True)


def actor_env(env):
    from .web567 import actor
    return actor(env)


def reglages_html(desk, prefix, env, auth=None):
    """Paramètres › IA et automatisations › « Navigateur supervisé » : sites autorisés (avocat, administrateur), réglages d'Ordalie
    (administrateur), modèle du navigateur et accès à ce poste (lecture seule) ; déplacés de la page du navigateur (5.6.113)."""
    from . import navigateur5673 as nv
    from . import ordalie56113 as od
    from .web567 import actor
    role = actor(env)[1]
    sites = ''
    if role in ('administrateur', 'avocat'):
        sites = ('<h3>Sites autorisés (%d)</h3><p class="ax-muted">Un site absent de cette liste demande votre accord la première fois. Un domaine '
                 'couvre ses sous-domaines.</p><form class="m5-form" data-api="m5673/sites" data-reload><label for="n5673-sites">Un site par ligne</label>'
                 '<textarea id="n5673-sites" name="sites" rows="6">%s</textarea><button class="ax-btn" type="submit">Enregistrer la liste</button></form>') % (
            len(nv.sites(desk)), e('\n'.join(nv.sites(desk))))
    return ('<section class="ax-card n5673-reglages" id="navigateur-supervise"><h2>Navigateur supervisé</h2>%s%s%s</section>' % (
        sites, _barriere_html(desk, role), od.reglages_html(desk, prefix, role)) + _modele56109(desk, prefix, env, auth))


def _barriere_html(desk, role):
    """5.6.118 (lot C) : ressources des sites (avocat, administrateur) et origines du cabinet auto-hébergées (administrateur)."""
    from .barriere_reseau56118 import origines_cabinet, ressources_texte
    if role not in ('administrateur', 'avocat'):
        return ''
    html = ('<h3>Ressources des sites</h3><p class="ax-muted">Chaque requête du navigateur est contrôlée avant de partir. Les ressources nécessaires '
            'd’un site (sous-domaines, CDN) se déclarent ici : elles se lisent mais ne reçoivent jamais de fichier ni de formulaire.</p>'
            '<form class="m5-form" data-api="m5673/ressources" data-reload><label for="n5673-ressources">Une ligne par site : '
            '« site : ressource, ressource »</label><textarea id="n5673-ressources" name="ressources" rows="4" placeholder="example.test : '
            'cdn.example.test">%s</textarea><button class="ax-btn" type="submit">Enregistrer les ressources</button></form>') % e(ressources_texte(desk))
    if role == 'administrateur':
        html += ('<h3>Origines du cabinet (auto-hébergées)</h3><p class="ax-muted">Un service du cabinet sur ce poste ou le réseau local (ex. Invoice '
                 'Ninja) n’est joignable par le navigateur supervisé que si son origine exacte (schéma, hôte, port) est inscrite ici. Le reste du '
                 'réseau local reste fermé.</p><form class="m5-form" data-api="m5673/origines" data-reload><label for="n5673-origines">Une origine '
                 'par ligne</label><textarea id="n5673-origines" name="origines" rows="3" placeholder="http://192.168.1.20:8080">%s</textarea>'
                 '<button class="ax-btn" type="submit">Enregistrer les origines</button></form>') % e('\n'.join(origines_cabinet(desk)))
    return html


def _modele56109(desk, prefix, env, auth):
    """5.6.109 (lot O, G24 et F12) : modèle du navigateur réellement retenu (origine, profil, qualification) et accès à ce poste, en lecture seule."""
    from .navigateur56109 import section_html
    from .poste56109 import section_html as poste_html
    from .web567 import actor
    acteur = actor(env)
    return section_html(desk, prefix, acteur[1]) + poste_html(desk, acteur, auth)

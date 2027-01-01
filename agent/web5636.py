"""5.6.36 : routes /api440/m5636/… (points à vérifier, demandes écartées, dossiers de la surveillance, missions)."""
from .common import Stop
from .web5634 import _post


# Droits en écriture des routes m5636 (mode autonome : même règle que le serveur, testée).
ADMIN_ONLY = ('nextcloud/app', 'nextcloud/cle/revoquer', 'microsoft/', 'compte/', 'comptes/', 'travaux-sans-suite/')   # 5.6.42 : compte de l'interface
ASSISTANT_ROUTES = ('contacts/', 'pieces/analyser', 'pieces/ranger-pj', 'corporate/operation', 'corporate/apercu', 'corporate/societe', 'corporate/souscription',
                    'outils/memo/rediger', 'travail/ecarter', 'office/reformuler', 'office/controle-cgv', 'office/outlook-',
                    'talk/')   # 5.6.43 (§ 22) : chacun règle sa propre page Talk


def allowed(role, route):
    if role == 'administrateur':
        return True
    if route.startswith(ADMIN_ONLY):
        return False
    if role == 'avocat':
        return True
    return role == 'assistant' and route.startswith(ASSISTANT_ROUTES)


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import json_out
    from .web567 import actor
    owner, role = actor(env)
    route = name[len('m5636/'):].split('?', 1)[0]
    if method == 'GET':
        if route == 'points':
            from . import sante5636
            return json_out({'points': sante5636.checks(desk)})
        if route == 'signalement':
            from . import signalement5636
            return json_out(signalement5636.report(desk))
        if route.startswith('office/'):   # 5.6.36 : complément Word (le manifeste porte l'adresse de ce serveur)
            from . import office5636
            out = office5636.api_get(desk, route, args, env, prefix)
            if out is not None:
                return json_out(out)
        from . import fonctions5636
        out = fonctions5636.get(desk, route, args, owner, role)
        if out is not None:
            return json_out(out)
        raise Stop('route_inconnue')
    if method != 'POST':
        raise Stop('methode_refusee')
    data = _post(env, auth, 12_000_000 if route.startswith(('documents/', 'corporate/import', 'grilles/import', 'office/')) else 400_000)
    if route in ('talk/enregistrer', 'talk/tester', 'talk/fenetre'):   # 5.6.43 (§ 22) : préférence de l'utilisateur connecté (jamais celle d'un autre)
        from . import talk5643
        if route == 'talk/fenetre':   # 5.6.114 (B8) : sur un poste, Talk dans sa propre fenêtre d'application
            return json_out(talk5643.ouvrir_fenetre(desk, owner, auth))
        return json_out(talk5643.save(desk, owner, data) if route == 'talk/enregistrer' else talk5643.test(desk, data, env, auth))
    if route in ('comptes/recuperation', 'comptes/ajouter', 'comptes/modifier'):   # 5.6.48 : comptes de la version serveur
        from . import membres5650
        # 5.6.88 : le droit « gérer les comptes » ouvre la création et la modification, jamais l'adresse de l'administrateur
        delegated = role != 'administrateur' and route != 'comptes/recuperation' and membres5650.can_manage_accounts(desk.c['state_dir'], owner, role)
        if role != 'administrateur' and not delegated:
            raise Stop('role_insuffisant')
        from . import connexion5648
        if not connexion5648.enabled(auth):
            raise Stop('comptes_du_cabinet_dans_la_page_comptes')
        db48 = connexion5648.connect(desk.c['state_dir'])
        try:
            if route == 'comptes/recuperation':
                saved = connexion5648.set_admin_email(db48, data.get('email'))
                return json_out({'message': ('Adresse de récupération enregistrée : %s.' % saved) if saved else 'Adresse de récupération retirée.'})
            from . import openwebui_comptes56113 as owui   # 5.6.113 (lot 2) : même changement dans Open WebUI, par un travail en file
            if route == 'comptes/ajouter':
                out = connexion5648.add_user(db48, owner, data, delegated)
                owui.signaler(desk, str(data.get('ident') or '').strip(), str(data.get('password') or ''))
                return json_out(out)
            out = connexion5648.update_user(db48, owner, data, delegated)
            owui.signaler(desk, owui.ident_du_compte(db48, data.get('id')),
                          str(data.get('password') or '') if str(data.get('action') or '') == 'provisoire' else None)
            return json_out(out)
        finally:
            db48.close()
    if route == 'compte/mot-de-passe':   # 5.6.42 : identifiant et mot de passe de l'interface (administrateur)
        if role != 'administrateur':
            raise Stop('role_insuffisant')
        from . import comptes5642
        return json_out(comptes5642.change(desk, auth, data, owner))
    if route in ('travaux-sans-suite/simuler', 'travaux-sans-suite/appliquer'):   # 5.6.118 (lot A) : administrateur seul, simulation d'abord
        from . import reprise56118
        if route.endswith('simuler'):
            return json_out(reprise56118.simuler(desk, role))
        return json_out(reprise56118.appliquer(desk, role, owner, data.get('empreinte')))
    from . import sante5636
    if route == 'erreurs/ecarter':
        return json_out(sante5636.dismiss_errors(desk, owner))
    if route == 'travail/ecarter':
        return json_out(sante5636.dismiss_job(desk, data.get('job'), owner))
    if route in ('dossier/reessayer', 'dossier/ignorer', 'dossier/retablir'):
        if role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        from .watch430 import retry_folder
        return json_out(retry_folder(desk, data.get('matter'), ignore=route == 'dossier/ignorer', restore=route == 'dossier/retablir'))
    if route in ('dossier/retrouver', 'dossier/deplacer'):   # 5.6.94 (F05) : dossier introuvable dans Nextcloud (404)
        if role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        from . import fiabilite5694
        if route == 'dossier/retrouver':
            return json_out(fiabilite5694.retrouver(desk, data.get('matter'), owner=owner))
        return json_out(fiabilite5694.deplacer(desk, data.get('matter'), data.get('path'), owner=owner))
    if route in ('mission/annuler', 'mission/retirer'):
        from . import missions567
        return json_out(missions567.control(desk, {'id': data.get('id'), 'action': 'cancel' if route == 'mission/annuler' else 'hide'}, owner,
                                           role == 'administrateur'))
    if route.startswith('office/outlook-'):   # 5.6.122 (AD13) : complément Outlook (message ouvert lu au clic, réponse préparée, rien n'est envoyé)
        from . import outlook_complement56122
        out = outlook_complement56122.api_post(desk, route, data, (owner, role))
        if out is not None:
            return json_out(out)
    if route in ('bunker/regler', 'bunker/codes'):   # 5.6.126 (lot BK) : mode Bunker, copie locale des codes (administrateur)
        from . import bunker56126
        if route == 'bunker/regler':
            return json_out(bunker56126.regler(desk, owner, role, bool(data.get('actif')), data.get('serveurs')))
        if role != 'administrateur':
            raise Stop('droit_insuffisant')
        desk.enqueue('legi56126_telecharger', {}, priority=0, origin='user')
        return json_out({'message': 'Téléchargement de la copie locale des codes lancé (environ 1,2 Go) : suivez-le dans la file des travaux.'})
    if route == 'codes':   # 5.6.135 (LOI-1) : codes officiels, depuis Paramètres › Recherche (administrateur)
        from . import ecran_codes135 as K
        geste = data.get('geste')
        return json_out(K.regler(desk, role, data.get('auto') is True) if geste == 'auto' else K.revenir(desk, role) if geste == 'revenir' else K.lancer_arrets(desk, role) if geste == 'jurisprudence' else K.lancer(desk, role))
    if route == 'travaux':   # 5.6.135 : consignes du cabinet pour un travail fréquent (Rédiger › Modèles)
        from . import ecran_travaux135
        return json_out(ecran_travaux135.regler(desk, role, data))
    if route == 'bunker/corpus':   # 5.6.128 (P5) : décisions ou conventions collectives hors ligne, un corpus à la fois (administrateur)
        from . import bunker56126, jurisprudence56128
        corpus = str(data.get('corpus') or '').upper()
        if role != 'administrateur':
            raise Stop('droit_insuffisant')
        if corpus not in jurisprudence56128.CORPUS:
            raise Stop('corpus_inconnu')
        if bunker56126.actif(desk.c.get('state_dir')):
            raise Stop('mode_bunker')
        desk.enqueue('jurisprudence56128_telecharger', {'corpus': corpus}, priority=0, origin='user')
        return json_out({'message': 'Téléchargement lancé : %s. Suivez-le dans la file des travaux.' % jurisprudence56128.CORPUS[corpus]['libelle']})
    if route == 'confiance/regler':   # 5.6.126 (lot AC) : préparer d'office ou sur demande
        from . import confiance56126
        return json_out(confiance56126.regler(desk, owner, role, data.get('travail'), data.get('niveau')))
    if route == 'revue-nuit/repondre':   # 5.6.126 (lot CR) : réponse en un clic à une question de la revue nocturne
        from . import revue_nuit56126
        return json_out(revue_nuit56126.repondre(desk, owner, role, data.get('id'), data.get('choix')))
    if route == 'banc-note/lancer':   # 5.6.126 (lot BQ) : banc noté avec le modèle local
        from . import banc_note56126
        return json_out(banc_note56126.lancer(desk, owner, role))
    if route in ('office/installer-dans-onlyoffice', 'office/retirer-de-onlyoffice'):   # 5.6.126 (lot OO) : panneau ONLYOFFICE Desktop
        from . import onlyoffice56126 as OO
        return json_out(OO.installer(desk, owner, role, env, prefix) if route == 'office/installer-dans-onlyoffice' else OO.retirer(desk, owner, role))
    if route in ('office/installer-dans-word', 'office/retirer-de-word'):   # 5.6.126 (lot WR, D1) : complément publié, installé d'un clic
        from . import complement_word56126 as CW
        return json_out(CW.installer(desk, owner, role, env, prefix) if route == 'office/installer-dans-word' else CW.retirer(desk, owner, role))
    if route.startswith('office/'):
        from . import office5636
        out = office5636.api_post(desk, route, data, owner)
        if out is not None:
            return json_out(out)
    if route.startswith('microsoft/'):   # 5.6.36 : agenda Microsoft 365 (connexion OAuth : adresse de retour calculée depuis la requête)
        if role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        from . import microsoft5636
        out = microsoft5636.api_post(desk, route, data, owner, env, prefix)
        if out is not None:
            return json_out(out)
    from . import fonctions5636
    out = fonctions5636.post(desk, route, data, owner, role, prefix)
    if out is not None:
        return json_out(out)
    raise Stop('route_inconnue')

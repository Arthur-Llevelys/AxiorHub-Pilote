"""5.6.25 : API de la boîte de réception (Courriels) et de l'ajout d'événements (Agenda et tâches).

Lecture de la boîte et réponses : avocat et administrateur. Ajout d'événement : avocat, administrateur et assistant(e).
Les écritures passent par le contrôle d'origine et le jeton CSRF communs (``check_post``)."""
from .common import Stop
from .web567 import actor


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    from . import agenda5625, boite5625
    owner, role = actor(env)
    route = name[len('m5625/'):].split('?', 1)[0]
    mail_roles = ('administrateur', 'avocat')
    compte = str(args.get('compte') or '') if route.startswith('boite/') else ''   # 5.6.129 (lot B, étape 4) : compte affiché, dans l'adresse
    if compte:
        from . import comptes56129
        if role not in mail_roles:
            raise Stop('role_insuffisant')
        if method == 'GET' and route == 'boite/liste':
            plusieurs = comptes56129.selection(desk, compte)
            if plusieurs:   # boîte de réception unifiée : tous les comptes ou ceux choisis, badge du compte sur chaque ligne
                from .boite56106 import avec_affichage, options_liste
                return json_out(comptes56129.boite_unifiee(desk, plusieurs, args.get('page') or 1, args.get('q') or '', acteur=(owner, role),
                                                           options=options_liste(avec_affichage(desk, owner, args))))
        ajoute = comptes56129.ajoute_designe(desk, compte)
        desk = comptes56129.vue_demandee(desk, compte)
    if method == 'GET':
        if route.startswith('boite/') and role not in mail_roles:
            raise Stop('role_insuffisant')
        folder = args.get('dossier') or None
        if route == 'boite/dossiers':
            return json_out(boite5625.folders(desk))
        if route == 'boite/nouveau-dossier':
            return json_out(boite5625.matter_proposal(desk))
        if route == 'boite/liste':
            from .comptes56129 import bureau
            from .boite56106 import avec_affichage, options_liste   # 5.6.106 (lot L) : tri, filtres, corps, destinataire, période (côté serveur IMAP)
            return json_out(boite5625.listing(desk, args.get('page') or 1, args.get('q') or '', folder=folder, acteur=(owner, role),
                                              options=options_liste(avec_affichage(bureau(desk), owner, args))))
        if route == 'boite/courriel':
            return json_out(boite5625.message(desk, args.get('uid'), folder=folder, acteur=(owner, role), validity=args.get('uidvalidity')))
        if route == 'boite/piece':
            return json_out(boite5625.attachment_text(desk, args.get('uid'), args.get('index'), folder=folder, acteur=(owner, role), validity=args.get('uidvalidity')))
        if route == 'agenda/cibles':
            return json_out({'targets': agenda5625.targets(desk, owner)})
        raise Stop('route_inconnue')
    if method != 'POST':
        raise Stop('methode_refusee')
    data = check_post(env, auth)
    if route == 'agenda/creer':
        if role not in ('administrateur', 'avocat', 'assistant'):
            raise Stop('role_insuffisant')
        return json_out(agenda5625.create(desk, owner, data))
    if role not in mail_roles:
        raise Stop('role_insuffisant')
    if route == 'boite/repondre':
        uid, folder = data.get('uid'), data.get('dossier') or None
        expected_key = ''
        if not uid and data.get('key'):   # relance depuis un brouillon : courriel d'origine retrouvé par son rapport
            from .desk import report_for
            from .acces_courriel56100 import exiger   # 5.6.100 (R04) : message, projet et rattachements du serveur
            expected_key = str(data['key'])
            exiger(desk, (owner, role), expected_key)
            report = report_for(desk.c, expected_key)
            uid, folder = report.get('source_uid'), report.get('source_mailbox') or None
            data.setdefault('matter', report.get('matter', ''))
        return json_out(boite5625.request_reply(desk, uid, str(data.get('matter') or ''), str(data.get('instruction') or ''),
                                                data.get('pieces_jointes', True) not in (False, 'non', '0'), owner, folder=folder,
                                                without_matter=data.get('sans_dossier') in (True, 'oui', '1'),
                                                role=role, expected_key=expected_key, validity=data.get('uidvalidity'),
                                                intention=str(data.get('intention') or '')))   # 5.6.116 (E4) : choix de la fenêtre guidée
    if route == 'boite/creer-dossier':
        if compte and ajoute:   # 5.6.129 : courriel d'un compte ajouté — le dossier est créé, ses pièces ne sont pas mises en attente (étape 5)
            data = {k: v for k, v in data.items() if k not in ('uid', 'uidvalidity', 'mail_key', 'folder')}
        return json_out(boite5625.create_matter(desk, data, owner))
    if route == 'boite/supprimer':
        return json_out(boite5625.discard_reply(desk, data.get('uid'), str(data.get('uidvalidity') or ''), acteur=(owner, role)))
    raise Stop('route_inconnue')

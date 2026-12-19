"""5.6.36 : pages ajoutées (menu « Toutes les fonctions ») — une route, un titre, un rendu ; même enveloppe que les autres pages."""
from .common import Stop

PAGES = {
    '/contacts-crm': 'Contacts & CRM',
    '/initiatives': 'Initiatives',
    '/pieces-donnees': 'Données des pièces',
    '/outils-ia': 'Outils IA',
    '/corporate': 'Corporate',
    '/formulaires': 'Formulaires officiels',
    '/cessions': 'Cessions de fonds et de bail',
    '/relances': 'Relances d’impayés',
    '/complement-word': 'Complément Word',
    '/complement-onlyoffice': 'Panneau ONLYOFFICE et Euro-Office',   # 5.6.126 (lot OO)
    '/microsoft-retour': 'Microsoft 365',
    '/facturation': 'Facturation et honoraires',   # 5.6.53 (audit 5.6.52, § 4)
    '/contribution': 'Contribution au chiffre d’affaires',   # 5.6.88 : réservée au droit « facturation »
    '/operation': 'Opération externe',   # 5.6.53 (U01) : fiche de ce qui engage le cabinet, avant « Valider et transmettre »
    '/connexions-retour': 'Connexions',   # 5.6.52 : retour d'autorisation OAuth (Microsoft Graph, Google Workspace, DocuSign)
    '/complement-word/volet': 'AxiorHub',
    '/complement-word/outlook': 'AxiorHub',   # 5.6.122 (AD13) : volet du complément Outlook
    '/toutes-les-fonctions': 'Toutes les fonctions',
    '/messagerie': 'Messagerie instantanée',
    '/conversations-ia': 'Conversations IA',   # 5.6.112 : instance Open WebUI du cabinet dans un cadre (conversations de tous les dossiers)   # 5.6.50 ; 5.6.102 (lot N) : ancien titre « Messagerie du cabinet »
    '/savoir-faire': 'Savoir-faire du cabinet',   # 5.6.59 (A07)
    '/securite-ia': 'Sécurité de l’IA',   # 5.6.59 : instructions cachées dans les sources
    '/navigateur': 'Navigateur supervisé',   # 5.6.73 : poste Windows ou Ubuntu
    '/mes-taches': 'Mes tâches',   # 5.6.88 : responsable, échéance, rappel, statut
    '/mobile': 'Accès mobile',   # URL conservée, usage et réglages expliqués
    '/mon-compte': 'Mon compte',   # 5.6.88 : double authentification et jetons d'API de la personne
    '/parametres/journal-audit': 'Journal d’audit',   # 5.6.88 (administrateur)
    '/parametres/ia-visible': 'Ce que l’IA peut voir',   # 5.6.88 (administrateur)
    '/parametres/gouvernance': 'Données et budget de l’IA',   # 5.6.89 (administrateur)
    '/banc-essai': 'Banc d’essai et état des fonctions',   # 5.6.89 : hors de /parametres, un avocat y donne son avis de relecteur
    '/reunions': 'Réunions',
    '/masquer-piece': 'Masquer une pièce',   # 5.6.121 (lot MP) : masquer soi-même une pièce, puis remettre les noms dans un Word (tout en local)
    '/traduction-directe': 'Traduction en direct (essai)',   # 5.6.113 (lot 10) : PolyTalk, page masquée (404) tant qu'elle n'est pas activée   # 5.6.113 (lot 9) : enregistrer, transcrire (local), compte rendu relu, rangé dans le dossier
    '/donnees-personne': 'Données d’une personne',   # 5.6.113 (RGPD) : accès, rectification, effacement, portabilité (administrateur)
    '/registre-rgpd': 'Registre RGPD du dossier',   # 5.6.121 (lot RG) : catégories, base légale, conservation, destinataires (avocat, administrateur)
    '/demandes-personnes': 'Demandes des personnes',   # 5.6.121 (lot RG) : accès, rectification, effacement, opposition ; délai d'un mois suivi
    '/envois-externes': 'Envois vers l’extérieur',   # 5.6.113 (RGPD) : sous-traitants, transferts hors UE, journal des envois (administrateur)
    '/parametres/droits': 'Droits et accès',   # 5.6.50 (administrateur)   # 5.6.37 : page du menu « Toutes les fonctions » (interface affichée dans Nextcloud)
}


def page(desk, auth, prefix, env, args, path, shell):
    title = PAGES[path]
    if path == '/complement-word/volet':   # volet affiché dans Word : page autonome (en-têtes propres à Office)
        from . import office5636
        return office5636.taskpane(desk, auth, prefix)
    if path == '/complement-word/outlook':   # 5.6.122 (AD13) : volet affiché dans Outlook
        from . import outlook_complement56122
        return outlook_complement56122.volet(desk, auth, prefix)
    if path == '/messagerie':   # 5.6.50 : messagerie interne du cabinet
        from . import web5650
        body = web5650.messagerie_page(desk, auth, prefix, env, args)
    elif path in ('/mon-compte', '/parametres/journal-audit', '/parametres/ia-visible'):   # 5.6.88
        from . import securite5688
        render = {'/mon-compte': securite5688.compte_page, '/parametres/journal-audit': securite5688.journal_page, '/parametres/ia-visible': securite5688.vue_ia_page}[path]
        body = render(desk, auth, prefix, env, args)
    elif path == '/parametres/gouvernance':   # 5.6.89
        from . import gouvernance_web5689
        body = gouvernance_web5689.page(desk, auth, prefix, env, args)
    elif path == '/banc-essai':   # 5.6.89
        from . import qualif_web5689
        body = qualif_web5689.page(desk, auth, prefix, env, args)
    elif path == '/parametres/droits':
        from .web567 import actor
        if actor(env)[1] != 'administrateur':
            raise Stop('role_insuffisant')
        from . import web5650
        body = web5650.droits_page(desk, auth, prefix, env, args)
    elif path == '/donnees-personne':   # 5.6.113 (RGPD)
        from . import personnes56113
        body = personnes56113.page_html(desk, auth, prefix, env, args)
    elif path in ('/registre-rgpd', '/demandes-personnes'):   # 5.6.121 (lot RG)
        from . import registre_rgpd56121
        body = registre_rgpd56121.page(desk, auth, prefix, env, args, path)
    elif path == '/envois-externes':   # 5.6.113 (RGPD)
        from . import sorties56113
        body = sorties56113.page_html(desk, auth, prefix, env, args)
    elif path == '/traduction-directe':   # 5.6.113 (lot 10)
        from . import traduction56113
        body = traduction56113.page_html(desk, auth, prefix, env, args)
    elif path == '/masquer-piece':   # 5.6.121 (lot MP)
        from . import masquer56121
        body = masquer56121.page_html(desk, auth, prefix, env, args)
    elif path == '/reunions':   # 5.6.113 (lot 9)
        from . import reunions56113
        body = reunions56113.page_html(desk, auth, prefix, env, args)
    elif path == '/conversations-ia':   # 5.6.112
        from . import conversations56112
        body = conversations56112.page_html(desk, auth, prefix, env, args)
    elif path == '/mobile':   # 5.6.74
        from . import appareils5674
        body = appareils5674.mobile_page(desk, prefix, args, env, auth=auth)
    elif path == '/mes-taches':   # 5.6.88
        from . import agenda5688
        body = agenda5688.mes_taches_page(desk, auth, prefix, env, args)
    elif path == '/navigateur':   # 5.6.73
        from . import web5673
        body = web5673.page_html(desk, prefix, args, env, auth)   # 5.6.113 : Ordalie choisi dans le champ unique de la page (plus de carte séparée)
    elif path == '/savoir-faire':
        from . import web5659
        body = web5659.savoir_page(desk, auth, prefix, env, args)
    elif path == '/securite-ia':
        from . import web5659
        body = web5659.securite_page(desk, auth, prefix, env, args)
    elif path == '/contacts-crm':
        from . import crm5636, crm5676
        from .web567 import actor
        view = args.get('vue') if args.get('vue') in ('opportunites', 'veille') else ''   # 5.6.76 : opportunités et prospects ; 5.6.88 : veille des sociétés
        if view == 'veille':
            from . import crm5688
            body = crm5676.tabs_html(prefix, view) + crm5688.page_html(desk, prefix)
        else:
            body = crm5676.tabs_html(prefix, view) + (crm5676.page_html(desk, prefix, args, actor(env)[1]) if view else crm5636.page_html(desk, prefix, args))
    elif path == '/initiatives':
        from . import initiatives5636
        body = initiatives5636.page_html(desk, prefix, args, env)
    elif path == '/pieces-donnees':
        from . import ged5636
        body = ged5636.page_html(desk, prefix, args)
    elif path == '/outils-ia':
        from . import outils5636
        body = outils5636.page_html(desk, prefix, args)
    elif path == '/cessions':   # 5.6.84
        from . import web5684
        body = web5684.cessions_page(desk, prefix, args, env)
    elif path == '/formulaires':   # 5.6.83
        from . import formulaires5683
        from .web567 import actor
        body = formulaires5683.page_html(desk, prefix, args, actor(env)[1])
    elif path == '/corporate':
        from . import corporate5636
        body = corporate5636.page_html(desk, prefix, args)
    elif path == '/relances':
        from . import relances5636
        body = relances5636.page_html(desk, prefix, args)
    elif path == '/toutes-les-fonctions':
        return shell(_all_title(), all_functions_html(desk, prefix), prefix, auth['csrf'], path)
    elif path == '/facturation':
        from . import web5653
        body = web5653.page(desk, auth, prefix, env, args)
    elif path == '/contribution':
        from . import contribution5688
        body = contribution5688.page(desk, auth, prefix, env, args)
    elif path == '/operation':
        from .web567 import actor
        from . import connexions5652
        owner, role = actor(env)
        body = connexions5652.sheet_html(desk, prefix, owner, role, str(args.get('id') or ''))
    elif path == '/connexions-retour':
        from html import escape as _e
        from .web567 import actor
        from . import connexions5652
        try:
            out = connexions5652.oauth_finish(desk, actor(env)[0], args)
            body = '<p>%s</p>' % _e('Compte autorisé et vérifié : %s.' % ', '.join(str(v) for v in (out.get('identite') or {}).values() if v) if out.get('ok')
                                    else 'Autorisation enregistrée, mais le test de lecture a échoué : %s.' % out.get('erreur', ''))
        except Stop as ex:
            body = '<p>%s</p>' % _e('Autorisation non enregistrée : %s.' % str(ex).split(':')[0])
        body += '<p><a class="ax-btn" href="%s">Retour aux connexions</a></p>' % _e(prefix + '/parametres?rubrique=connexions#cx52', quote=True)
        body += '<p><a class="ax-btn ghost" href="%s">Stockage des documents</a></p>' % _e(prefix + '/parametres?rubrique=stockage', quote=True)   # 5.6.88 : stockages cloud
    elif path == '/microsoft-retour':
        from . import microsoft5636
        body = microsoft5636.return_page(desk, prefix, args)
    elif path == '/complement-onlyoffice':   # 5.6.126 (lot OO)
        from . import onlyoffice56126
        from .web567 import actor as _acteur126
        body = onlyoffice56126.page_html(desk, prefix, env, _acteur126(env)[1])
    else:
        from . import office5636
        from .web567 import actor as _acteur126
        body = office5636.page_html(desk, prefix, args, env, _acteur126(env)[1])
    if path == '/mobile':
        from . import interface56100, relecture56100
        from .web567 import actor
        head = relecture56100.tete_html(prefix) if interface56100.active(desk, actor(env)[0]) else ''
        return shell(title, '<div class="p5636">' + body + '</div>', prefix, auth['csrf'], path, head=head)
    if path == '/conversations-ia':   # 5.6.112 : ouverture de la conversation d'un dossier (?dossier=) après l'affichage
        from html import escape as _e112
        # 5.6.113 : pleine largeur (« p5636-large ») : le cadre d'Open WebUI ne garde pas la largeur de lecture (1 180 px) des autres pages
        return shell(title, '<div class="p5636 p5636-large">' + body + '</div>', prefix, auth['csrf'], path,
                     head='<script defer src="%s/static/v56112-conversations.js"></script>' % _e112(prefix, quote=True))
    html = shell(title, '<div class="p5636">' + body + '</div>', prefix, auth['csrf'], path)
    if path == '/messagerie' and 'data-t103-config' in body:   # 5.6.103 (lot T) : tableau blanc ouvert dans cette page (img-src data: blob:, rien d'externe)
        return {'status': '200 OK', 'kind': 'text/html; charset=utf-8', 'body': html, 'csp_img': 'data: blob:'}
    return html


def _all_title():
    from .i18n5631 import t
    return t('menu.all')


def all_functions_html(desk, prefix):
    """5.6.37 : les fonctions du menu « Toutes les fonctions », en page (mêmes groupes, mêmes liens, mêmes états de disponibilité)."""
    import re
    from .fonctions5631 import panel_html
    from .i18n5631 import current, role
    from .shell501 import context
    panel = panel_html(prefix, '/toutes-les-fonctions', context(), role(), current())
    start = panel.find('<section class="f5631-group"')
    end = panel.rfind('</div></details>')
    groups = panel[start:end] if start >= 0 and end > start else ''
    groups = re.sub(r' aria-current="page"', '', groups)
    return ('<div class="p5637-fonctions"><h1>%s</h1><div class="f5631-panel p5637-panel">%s</div></div>' % (_all_title(), groups))

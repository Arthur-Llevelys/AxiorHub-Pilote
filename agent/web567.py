"""Couche UI 5.6.7, intégrée au gabarit et à la sécurité existants."""
from html import escape as e
import json
import shutil

from .common import Stop
from . import assistant567, missions567


def actor(env):
    return str(env.get('HTTP_X_AXIORHUB_USER') or 'cabinet'), str(env.get('HTTP_X_AXIORHUB_ROLE') or 'administrateur')


def api(env, desk, auth, prefix, name, args, method):
    from .web440 import check_post, json_out
    owner, role = actor(env)
    if method == 'GET':
        if name == 'm567/missions':
            return json_out({'missions': missions567.listing(desk, owner, role == 'administrateur', prefix)})
        if name == 'm567/mission':
            if str(args.get('id', '')).startswith('f118-'):   # 5.6.118 (lot D) : carte « devis ou facture en brouillon » relue au rechargement
                from .factures56118 import carte_mission as carte_f118
                return json_out(carte_f118(desk, args.get('id', ''), owner))
            if str(args.get('id', '')).startswith('p120-'):   # 5.6.120 (lot P) : carte « documents de procédure : dates et informations » relue
                from .procedure56120 import carte_mission as carte_p120
                return json_out(carte_p120(desk, args.get('id', ''), owner))
            if str(args.get('id', '')).startswith('mm120-'):   # 5.6.120 (lot MM) : mission guidée (quatre éléments) relue au rechargement, même objet partout
                from .modeles_mission56120 import carte_mission as carte_mm120
                return json_out(carte_mm120(desk, args.get('id', ''), owner, role, prefix))
            if str(args.get('id', '')).startswith('p117h-'):   # 5.6.117 (lot H) : carte « pièces au soutien de l'acte » relue au rechargement
                from .pieces56117 import carte_mission
                return json_out(carte_mission(desk, args.get('id', ''), owner))
            try:
                return json_out(missions567.get(desk, args.get('id', ''), owner, role == 'administrateur', prefix))
            except Stop as ex:
                if str(ex) != 'mission_absente':
                    raise
                from . import taches5614   # 5.6.14 : mission complexe affichée dans le même panneau
                return json_out(missions567.complex_shim(taches5614.get(desk, args.get('id', ''), owner, role == 'administrateur', prefix)))
        if name == 'm567/profile':
            return json_out(_profil_vocal(desk, owner, assistant567.profile(desk, owner)))
        if name == 'm567/briefing':
            from .voice568 import briefing
            return json_out(briefing(desk, owner))
        if name == 'm567/matters':      # 5.6.13 : sélection du dossier (client, adversaire, référence, alias ; récents en premier)
            from .pilote5613 import matters_listing
            return json_out({'matters': matters_listing(desk)})
        if name == 'm567/attachments':   # 5.6.13 : liste commune texte–voix des pièces jointes
            from .pilote5613 import attachments_listing
            idents = [x for x in str(args.get('ids', '')).split(',') if x]
            return json_out({'attachments': attachments_listing(desk, idents, str(args.get('matter') or ''), str(args.get('key') or ''))})
        if name == 'm567/capabilities':
            from .reception567 import capabilities
            return json_out({'missions': True, 'speech_local': bool(__import__('agent.portable',fromlist=['which']).which('espeak-ng')),
                             'dictation_configured': bool(desk.c.get('audio', {}).get('enabled')),
                             **capabilities(desk)})
        if name.startswith('m567/config/'):
            if role != 'administrateur':raise Stop('role_insuffisant')
            from .config567 import handle
            return json_out(handle(desk,name,dict(args or {}),env,method))   # 5.6.24 : paramètres de lecture (navigation du dossier local)
        if name == 'm567/relance/options':   # 5.6.124 (lot 8) : IA réellement connectées et permises pour relancer cette mission
            from .quelle_ia56124 import options_relance
            return json_out(options_relance(desk, owner, role, missions567.get(desk, str(args.get('id') or ''), owner, role == 'administrateur')))
        if name == 'm567/ia134':   # 5.6.134 : IA qui recevra la prochaine demande (ligne d'envoi de l'assistant)
            from .volet134 import modele_prevu
            return json_out(modele_prevu(desk))
        if name in ('m567/forcages', 'm567/forcages/mission'):   # 5.6.119 (lot E) : choix permis de la roue crantée ; traçabilité d'une mission
            from . import forcages56119
            return json_out(forcages56119.api(desk, owner, role, role == 'administrateur', name, args, method))
        raise Stop('route_inconnue')
    if method != 'POST':
        raise Stop('methode_refusee')
    data = check_post(env, auth)
    if name == 'm567/mission/create':
        if role == 'assistant' and str((data.get('context') or {}).get('mail_key') or ''):
            raise Stop('depot_brouillon_role_insuffisant')
        data.pop('assistance5689', None)   # 5.6.89 : circuit réservé au service, qui refait contexte et droits
        return json_out(missions567.create(desk, data, owner, role))   # 5.6.119 (lot E2) : rôle de la requête pour les choix forcés
    if name == 'm567/forcages/automatique':   # 5.6.119 (lot E3) : « Revenir au choix automatique » (choix de la mission abandonnés, audité, reprise)
        from . import forcages56119
        return json_out(forcages56119.api(desk, owner, role, role == 'administrateur', name, args, method, data))
    if name == 'm567/mission/intent':   # 5.6.13 : résultat attendu annoncé avant de démarrer
        from .pilote5613 import preview
        return json_out(preview(desk, data, owner))
    if name == 'm567/mission/control':
        if str(data.get('action') or '') == 'validate' and role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        # 5.6.115 (C2) : depuis l'interface, le lancement qui suit un choix passe en arrière-plan : la réponse au clic est immédiate
        return json_out(missions567.control(desk, data, owner, role == 'administrateur', fond=True))
    if name == 'm567/auto':   # 5.6.115 (C3) : interrupteur personnel « Actualisation automatique » de la page Missions
        return json_out(regler_auto(desk, owner, data.get('auto') is not False))
    if name == 'm567/rule/decide':      # 5.6.13 : règle proposée après une correction
        if role not in ('administrateur', 'avocat'):
            raise Stop('role_insuffisant')
        from .pilote5613 import decide_rule
        return json_out(decide_rule(desk, str(data.get('id') or ''), str(data.get('action') or '')))
    if name == 'm567/profile':
        return json_out(_profil_vocal(desk, owner, assistant567.save_profile(desk, data, owner)))
    if name == 'm567/speech':
        from .voice568 import speech
        return {'status': '200 OK', 'kind': 'audio/wav', 'body': speech(desk, data.get('text', ''), owner,str(data.get('matter') or ''))}
    if name.startswith('m567/config/'):
        if role != 'administrateur':raise Stop('role_insuffisant')
        from .config567 import handle
        return json_out(handle(desk,name,data,env,method))
    raise Stop('route_inconnue')


def _profil_vocal(desk, owner, profil):
    """5.6.117 (lot E) : profil rendu avec le prénom de l'assistant à l'oral et le prénom de chaque avatar pour ce compte (lecture seule)."""
    from . import avatars56117
    return {**profil, 'prenom_vocal': avatars56117.prenom_vocal(desk, owner), 'prenoms_avatar': avatars56117.prenoms(profil)}


AUTO_CLE = 'missions115:arret:'   # + compte : actualisation automatique de la page Missions arrêtée par cette personne
FILTRES = (('a_relire', 'À relire'), ('en_cours', 'En cours'), ('non_terminees', 'Non terminées'), ('toutes', 'Toutes'))


def auto_actif(desk, owner):
    """5.6.115 (C3) : actualisation automatique de la page Missions (activée par défaut ; choix mémorisé pour la personne)."""
    return not bool(desk.settings(AUTO_CLE + str(owner or 'cabinet'), False))


def regler_auto(desk, owner, actif):
    desk.setting(AUTO_CLE + str(owner or 'cabinet'), not bool(actif))
    return {'auto': bool(actif)}


def ligne(row):
    """5.6.115 (E3) : une ligne de la liste Missions. Même gabarit que ``ligne115`` de v567.js (le navigateur ne remplace une ligne que si
    son contenu a changé) : demande abrégée, dossier, état en clair, date."""
    l = row.get('ligne115') or missions567.ligne_liste(row)
    return ('<li class="mission115-ligne" data-mission-id="' + e(row['id']) + '" data-etat="' + e(l['code']) + '" data-filtre="' + e(l['filtre']) + '">'
            '<button type="button" class="mission115-choisir" aria-pressed="false">'
            '<span class="mission115-demande">' + e(l['demande']) + '</span>'
            '<span class="mission115-meta"><span class="mission115-dossier">' + e(l['dossier']) + '</span>'
            '<span class="mission115-etat">' + e(l['etat']) + '</span>'
            '<time datetime="' + e(l['quand']) + '">' + e(l['date']) + '</time></span></button></li>')


def _compte(rows, filtre):
    cats = {'a_relire': ('a_relire',), 'en_cours': ('en_cours',), 'non_terminees': ('en_cours', 'a_reprendre')}.get(filtre)
    return sum(1 for r in rows if cats is None or (r.get('ligne115') or {}).get('filtre') in cats)


def page(desk, auth, prefix, env):
    """5.6.115 (E3, C3) : liste compacte à gauche (une ligne par mission, défilement propre), détail de la mission choisie à droite
    (défilement propre, pied d'actions toujours visible), filtres en haut ; la page tient dans l'écran et ne défile pas en entier.
    Le détail est dessiné par v567.js à partir des données jointes (un seul gabarit de carte, celui du volet de l'assistant)."""
    from .web440 import shell
    owner, role = actor(env)
    rows = missions567.listing(desk, owner, role == 'administrateur', prefix)
    auto = auto_actif(desk, owner)
    filtres = ''.join('<button type="button" class="mission115-filtre" data-filtre115="' + k + '" aria-pressed="' + ('true' if k == 'toutes' else 'false') + '">'
                      + e(v) + ' <span class="mission115-compte">' + str(_compte(rows, k)) + '</span></button>' for k, v in FILTRES)
    body = ('<section class="mission115-page" data-mission115-page data-auto="' + ('1' if auto else '0') + '" aria-labelledby="mission115-titre">'
            '<header class="mission115-tete"><h1 id="mission115-titre">Missions</h1>'
            '<div class="mission115-actions-page"><button type="button" data-mission-open>Confier une mission</button>'
            '<button type="button" class="ghost" data-briefing567>Écouter le briefing</button>'
            '<a href="' + e(prefix) + '/engagements">Engagements et suites</a><a href="' + e(prefix) + '/parametres/proactivite">Régler les initiatives</a>'
            '<a href="' + e(prefix) + '/agents-ia#ag121-galerie" data-ag121-galerie-lien>Agents prêts à l’emploi</a></div>'   # 5.6.121 (lot AG)
            '<div class="mission115-filtres" role="group" aria-label="Afficher les missions">' + filtres + '</div>'
            '<div class="mission115-rafraichir"><label class="mission115-auto"><input type="checkbox" data-mission115-auto' + (' checked' if auto else '') + '> '
            'Actualisation automatique</label><button type="button" class="ghost" data-mission115-actualiser>Actualiser</button></div>'
            '<p id="mission567-page-status" class="mission115-statut" role="status"></p></header>'
            '<div class="mission115-corps"><ul id="mission567-list" class="mission115-liste" aria-label="Missions">' + ''.join(ligne(r) for r in rows) + '</ul>'
            '<section id="mission115-detail" class="mission115-detail" aria-label="Mission choisie" tabindex="-1"><div class="mission115-detail-corps">'
            + ('<p class="mission115-vide">Choisissez une mission dans la liste.</p>' if rows else
               '<p class="notice">Confiez une première mission avec le bouton robot. Son contexte et son état seront conservés ici.</p>')
            + '</div></section></div></section>'
            '<script type="application/json" id="mission115-donnees">' + json.dumps(rows, ensure_ascii=False, default=str).replace('<', '\\u003c') + '</script>')
    return shell('Missions', body, prefix, auth['csrf'], '/aujourdhui')


def preferences_page(desk, auth, prefix, env, shell=None):
    from .web440 import shell as default_shell   # 5.6.21
    shell = shell or default_shell
    owner, _ = actor(env)
    p = assistant567.profile(desk, owner)
    def opts(values, current):
        return ''.join('<option value="' + e(key) + '"' + (' selected' if current == key else '') + '>' + e(label) + '</option>' for key, label in values)
    body = '<h1>Voix et comportement</h1><p>La personnalisation règle la manière de travailler. L’assistant reste identifié comme une IA ; elle ne change pas les permissions ni la politique de confidentialité.</p>'
    body += '<form id="assistant567-preferences"><label>Nom affiché<input name="name" maxlength="40" value="' + e(p['name']) + '"></label>'
    body += '<label>Ton<select name="tone">' + opts([('sobre', 'Sobre'), ('direct', 'Direct'), ('pedagogique', 'Pédagogique')], p['tone']) + '</select></label>'
    body += '<label>Initiative<select name="initiative">' + opts([('preparer','Préparer les missions internes'),('proposer','Proposer le plan sans lancer')],p['initiative']) + '</select></label>'
    body += '<label>Longueur<select name="length">' + opts([('courte', 'Courte'), ('developpee', 'Développée')], p['length']) + '</select></label>'
    body += '<label><input type="checkbox" name="speech_enabled"' + (' checked' if p['speech_enabled'] else '') + '> Lecture vocale à la demande</label><label><input type="checkbox" name="discreet"' + (' checked' if p['discreet'] else '') + '> Briefing discret : ne pas prononcer les noms de clients</label>'
    body += '<label>Vitesse<input name="speech_rate" type="number" min="0.7" max="1.5" step="0.1" value="' + str(p['speech_rate']) + '"></label>'
    lexicon = '\n'.join(x['heard'] + ' = ' + x['written'] for x in p['lexicon'])
    body += '<label>Lexique de dictée (forme entendue = forme écrite)<textarea name="lexicon" rows="5">' + e(lexicon) + '</textarea></label><p>Les corrections restent visibles et modifiables avant le démarrage. Les nombres, dates et références ne sont pas remplacés par le lexique.</p><button>Enregistrer mes préférences</button><p id="assistant567-preferences-status" role="status"></p></form>'
    body += '<section><h2>Accueil téléphonique et WhatsApp</h2><p>Accueil Twilio par touches ou conversationnel (l’appelant dit l’objet de son appel : rappel, document, rendez-vous ou message ; deux questions au plus) et réception WhatsApp Business Cloud : demandes administratives transformées en tâches vérifiées. L’annonce lue à l’appelant (accueil automatisé avec IA, transcription Twilio, aucun enregistrement, aucun conseil juridique, touche 0 pour le clavier) se modifie dans Paramètres › Connexions › Accueil administratif. Désactivés jusqu’à configuration des comptes officiels et des signatures. Aucun conseil juridique, aucune consultation de dossier ni réponse WhatsApp automatique.</p></section>'
    body += '<a href="'+e(prefix)+'/parametres/proactivite">Initiatives, engagements, Talk et veille</a> · <a href="'+e(prefix)+'/accueil-administratif">Ouvrir les demandes reçues</a>'
    return shell('Voix et comportement', body, prefix, auth['csrf'], '/parametres')


def connections_page(desk,auth,prefix,env,shell=None,groups=None,exclude=(),tests=None,heading=None):
    from .web440 import shell as default_shell   # 5.6.21 : rendu injectable (concentrateur Paramètres), groupes filtrables
    shell=shell or default_shell
    from .config567 import catalog
    _,role=actor(env)
    if role!='administrateur':raise Stop('role_insuffisant')
    data=catalog(desk,env)
    if groups is not None or exclude:
        data={**data,'fields':[f for f in data['fields'] if (groups is None or f['group'] in groups) and f['group'] not in exclude]}
    try:   # 5.6.120 (lot FO) : le téléphone se règle dans la carte « Accueil téléphonique » (telephonie56120) ; plus de champ en double ici
        from .telephonie56120 import CLES as _cles120, renvoi_html as _renvoi120
        data={**data,'fields':[f for f in data['fields'] if f['key'] not in _cles120]}
    except Exception:   # noqa: BLE001 — sans la carte, les champs restent dans leur groupe
        _cles120,_renvoi120=(),None
    body='<h1>'+e(heading or 'Connexions et configuration')+'</h1><p>Les secrets existants ne sont jamais affichés. Une valeur vide conserve le secret. Les paramètres Docker demandent un plan de déploiement et un redémarrage.</p><form id="connections567-form">'
    groups={}
    for field in data['fields']:groups.setdefault(field['group'],[]).append(field)
    for group,fields in groups.items():
        body+='<details'+(' open' if group in ('Courriels','Nextcloud') else '')+'><summary>'+e(group)+'</summary>'
        if group=='Courriels':   # 5.6.120 (lot S2) : avertissement Microsoft (fin de SMTP AUTH par mot de passe), lecture seule
            try:
                from .messagerie_microsoft56120 import avertissement_html as _avert120
                body+=_avert120(desk,prefix,avec_texte=False)
            except Exception:   # noqa: BLE001 — la page reste affichée sans l'avertissement
                pass
        if group=='Courriels':   # 5.6.30 : aide aux réglages de la messagerie
            body+=('<p class="ax-muted cfg567-help">Réglages habituels : <strong>port 993 avec « TLS direct »</strong> (la plupart des hébergeurs) ou '
                   '<strong>port 143 avec « STARTTLS »</strong>. L’identifiant est en général l’adresse complète. Certains hébergeurs (Gmail…) '
                   'exigent un mot de passe d’application ; Microsoft 365 et Outlook.com passent par la connexion Microsoft (section « Messagerie '
                   'Microsoft 365 / Outlook.com sans mot de passe »). Après « Enregistrer les changements », cliquez sur « Tester IMAP » : '
                   'le message indique la cause exacte d’un échec (serveur introuvable, mauvais port, certificat, mot de passe).</p>')
        if group=='Accueil administratif' and _renvoi120:   # 5.6.120 (lot FO) : lien direct vers la carte « Accueil téléphonique »
            body+=_renvoi120(prefix)
        if group=='Nextcloud':
            body+=('<p class="ax-muted cfg567-help">Avec un dossier de travail local, indiquez le dossier synchronisé principal (par exemple '
                   'C:\\Users\\vous\\Nextcloud sous Windows) et gardez les racines telles qu’elles apparaissent dans Nextcloud '
                   '(par exemple /CABINET).</p>')
        body+='<div class="mission567-fields">'
        for f in fields:
            key,typ=f['key'],f['type'];value=f['value']
            # 5.6.98 : une case à cocher précède son libellé, sur la même ligne (elle était centrée sous le libellé)
            body+=('<label class="cfg98-case"><input type="checkbox" data-config567="'+e(key)+'"'+(' checked' if value else '')+'> '+e(f['label'])) if typ=='bool' else '<label>'+e(f['label'])
            if typ=='paths':   # 5.6.36 : dossiers choisis en cliquant ; la saisie manuelle reste possible (repliée)
                chips=''.join('<li><span>📁 '+e(v)+'</span><button type="button" class="ghost" data-nc5636-remove="'+e(v)+'" aria-label="Retirer '+e(v)+'">×</button></li>'
                              for v in (value or []))
                body+=('<div class="nc5636-paths" data-nc5636-field="'+e(key)+'"><ul class="nc5636-chosen">'+(chips or '<li class="ax-muted nc5636-none">Aucun dossier choisi.</li>')+
                       '</ul><button type="button" class="ghost" data-nc5636-browse="'+e(key)+'">📁 Ajouter un dossier…</button>'
                       '<details class="nc5636-raw"><summary>Saisie manuelle (avancé)</summary><textarea aria-label="Saisie manuelle des chemins, un par ligne" data-config567="'+e(key)+'" data-no-dictation rows="3">'+
                       e('\n'.join(value or []))+'</textarea></details></div>')
            elif typ in ('lines','urls'):
                body+='<textarea data-config567="'+e(key)+'" data-no-dictation rows="3">'+e('\n'.join(value or []))+'</textarea>'
            elif typ=='bool':
                pass   # 5.6.98 : case déjà écrite avant le libellé
            elif typ=='secret':
                body+='<input type="password" data-config567="'+e(key)+'" autocomplete="new-password" placeholder="'+('Secret configuré ; laisser vide pour le conserver' if f['secret_configured'] else 'Nouveau secret')+'">'
            elif typ in ('imap_security','smtp_security'):   # 5.6.30 : choix explicite du chiffrement
                options=([('','Automatique (d’après le port : 993 → TLS direct, 143 → STARTTLS)')] if typ=='imap_security' else [])+[
                    ('ssl','TLS direct (SSL) — en général port 993 (IMAP) ou 465 (SMTP)'),('starttls','STARTTLS — en général port 143 (IMAP) ou 587 (SMTP)')]
                body+='<select data-config567="'+e(key)+'">'+''.join('<option value="'+e(v)+'"'+(' selected' if str(value or '')==v else '')+'>'+e(l)+'</option>' for v,l in options)+'</select>'
            elif typ=='mail_authentification':   # 5.6.120 (lot S2) : mot de passe ou connexion Microsoft (la boîte se relie dans « Messagerie Microsoft… »)
                from .messagerie_microsoft56120 import OPTIONS as _options120
                body+='<select data-config567="'+e(key)+'">'+''.join('<option value="'+e(v)+'"'+(' selected' if str(value or 'mot_de_passe')==v else '')+'>'+e(l)+'</option>' for v,l in _options120)+'</select>'
            elif typ in ('reception_moteur','fonoster_reconnaissance','fonoster_voix'):   # 5.6.119 (lot D1) : choix fermés de l'accueil Fonoster
                from .fonoster56119 import options as _options119
                body+='<select data-config567="'+e(key)+'">'+''.join('<option value="'+e(v)+'"'+(' selected' if str(value or '')==v else '')+'>'+e(l)+'</option>' for v,l in _options119(typ))+'</select>'
            elif typ=='local_dir':   # 5.6.24 : bouton de sélection du dossier de travail
                body+=('<span class="browse567-field"><input type="text" data-config567="'+e(key)+'" value="'+e(str(value))+'" placeholder="vide = Nextcloud (WebDAV)">'
                       '<button type="button" class="ghost" data-browse567="'+e(key)+'">📁 Choisir…</button></span>')
            else:
                body+='<input type="'+('number' if typ in ('integer','port') else 'text')+'" data-config567="'+e(key)+'" value="'+e(str(value))+'">'
            body+='</label>'
        body+='</div></details>'
    body+='<button type="submit">Enregistrer les changements</button><p id="connections567-status" role="status"></p></form><section><h2>Tests de connexion</h2><p>Enregistrez d’abord vos changements. Les tests ne créent ni facture ni courriel et ne sélectionnent pas vos agendas à votre place.</p>'
    for name,label in [x for x in (('imap','IMAP'),('nextcloud','Nextcloud / agendas'),('ollama','Ollama'),('invoice_ninja','Invoice Ninja'),('voice','la voix de secours (lecture à voix haute)')) if tests is None or x[0] in tests]:
        body+='<button type="button" data-connector567="'+name+'">Tester '+label+'</button> '
    body+='</section><details><summary>Variables Docker et plan de déploiement</summary><p>Ces variables sont inventoriées. Les secrets ne sont pas exportés ; appliquer ce plan reste une opération d’administration du serveur.</p><table><thead><tr><th>Variable</th><th>Valeur d’exemple / nouveau choix</th><th>Application</th></tr></thead><tbody>'
    for item in data['infrastructure']:
        body+='<tr><td>'+e(item['name'])+'</td><td>'+('Secret à configurer dans le coffre' if item['secret'] else '<input data-docker567="'+e(item['name'])+'" value="'+e(item['example'])+'" aria-label="'+e(item['name'])+'">')+'</td><td>Redémarrage requis</td></tr>'
    body+='</tbody></table><button type="button" data-docker-plan567>Préparer le plan .env expurgé</button><pre id="docker567-plan"></pre></details>'
    body+='<script type="application/json" id="config567-catalog">'+json.dumps(data,ensure_ascii=False).replace('<','\\u003c')+'</script>'
    return shell('Connexions',body,prefix,auth['csrf'],'/parametres')


def reception_page(desk, auth, prefix, env):
    try:   # 5.6.120 (lot ST) : la page devient le standard du cabinet (Appels, Messages, Appeler, Réglages) ; même route, aucun menu ajouté
        from urllib.parse import parse_qs as _pq120
        from .standard_web56120 import page as _standard120
        _args120={k:v[0] for k,v in _pq120(env.get('QUERY_STRING',''),max_num_fields=20).items()}
        return _standard120(desk,auth,prefix,env,_args120)
    except Exception:   # noqa: BLE001 — repli : l'ancienne page des demandes reste affichée
        import logging
        logging.getLogger(__name__).exception('standard56120 : page indisponible, repli sur la liste des demandes')
    from .web440 import shell
    from .reception567 import listing
    body='<h1>Accueil administratif</h1><p>Le numéro appelant ne constitue pas une preuve d’identité. Les demandes de conseil ou de contenu de dossier restent réservées à l’accueil humain.</p>'
    for r in listing(desk):
        body+='<article class="mission567-card"><h2>'+e(r['channel']+' — '+(r['caller'] or 'coordonnées purgées'))+'</h2><p>'+e(r['at'])+'</p><pre>'+e(r['text'] or 'Message purgé selon la rétention configurée.')+'</pre><p>Tâche locale relue : '+e(r['task_id'])+'</p><a href="'+e(prefix)+'/taches">Traiter dans les tâches</a></article>'
    body+='<p>Aucun enregistrement audio. Les frais de téléphone et de WhatsApp sont facturés par leurs fournisseurs ; AxiorHub ne les a pas mesurés et ne les présente pas comme nuls.</p>'
    try:   # 5.6.120 (lot FO) : section « Réglages » (administrateur) : même carte « Accueil téléphonique » que Paramètres › Connexions
        from .telephonie56120 import reglages_accueil
        body+=reglages_accueil(desk,prefix,actor(env)[1],env)
    except Exception:   # noqa: BLE001 — la page des demandes reste affichée sans la carte
        pass
    return shell('Accueil administratif',body,prefix,auth['csrf'],'/accueil-administratif')

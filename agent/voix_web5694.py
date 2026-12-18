"""5.6.94 (V03, V08) : routes ``/api440/m5689/voix/*`` et section Carbon de Paramètres › Voix.

Routes : ``voix/etat`` (lecture, tous les rôles) ; ``voix/preparer`` (texte développé pour la voix du navigateur, avocat et administrateur,
comme la lecture vocale existante ``m568/speech``) ; ``voix/reglages`` (choix de la voix et de la voix de repli : administrateur, déclaré dans
``standalone_auth.ADMIN_API`` donc droit « réglages »). L'écriture passe par ``config567.save`` : même contrôle de révision (409 si la page
est périmée), même écriture atomique du fichier de configuration. Le compte vient de la requête authentifiée, jamais du corps.

La section est rendue entièrement côté serveur avec les composants communs (``ui_components5689``) ; ``v5694-voix-page.js`` n'ajoute que
l'essai d'écoute. Les réglages personnels (vitesse, Alkove) sont enregistrés par la route existante du profil (``m567/profile``).

5.6.96 (lot voix) : ``voix/preparer`` reçoit le texte entier (V01) et un profil d'essai facultatif, refusé hors de la liste fermée (V05) ;
la section montre le profil Brindille (écouter, définir par défaut), « Interrompre en parlant » (V03), l'avatar 2D (V06) et le dernier
passage du serveur à sa voix de secours, avec la cause (V04).

5.6.117 (lot E) : l'avatar se choisit dans une galerie de vignettes (boutons radio natifs du formulaire des préférences, dessins ajoutés par
``v5696-avatar.js``) ; « Mon image » s'importe, se remplace ou se retire par ``voix/avatar/image`` et ``voix/avatar/image/retirer``
(``avatars56117`` : chacun pour son compte, image re-servie à lui seul).

5.6.122 (lot « Ma voix ») : ``voix/ma-voix/*`` (``ma_voix56122``) : état, extrait du compte (à lui seul), vérification du serveur,
enregistrement avec accord, envoi, activation, essai et suppression ; chacun pour son propre compte (le compte vient de la requête).
"""
from html import escape as e

from .common import Stop
from . import voix5694

LECTURE = ('voix/etat',)
ECRITURE = ('voix/preparer', 'voix/reglages', 'voix/piper/installer', 'voix/piper/retirer', 'voix/piper/essai')   # 5.6.118 (lot N2)
NOMS = {'brindille': 'Brindille', 'kokoro': 'Kokoro', 'espeak': 'eSpeak NG', 'chatterbox': 'Chatterbox', 'elevenlabs': 'ElevenLabs'}
LIENS = {'cc_by': 'https://creativecommons.org/licenses/by/4.0/', 'kyutai': 'https://github.com/kyutai-labs/pocket-tts',
         'mfa': 'https://github.com/MontrealCorpusTools/mfa-models', 'alkove': 'https://github.com/alkove-ai/alkove',
         'brindille': 'https://huggingface.co/edbrdi/brindille', 'aurora': 'https://huggingface.co/AuroraAI-Research/AuroraTTS-100K',
         'lex': 'https://huggingface.co/alkove-ai/alkove-lex-1-preview'}


def allowed(role, route):
    route = route.split('?', 1)[0]
    from .avatars56117 import ROUTES as ROUTES_AVATAR
    if route in ROUTES_AVATAR:   # 5.6.117 (lot E) : « Mon image » — chacun pour son propre compte (le compte vient de la requête)
        return role in ('administrateur', 'avocat', 'assistant')
    from .ma_voix56122 import ROLES as ROLES_MA_VOIX, ROUTES as ROUTES_MA_VOIX
    if route in ROUTES_MA_VOIX:   # 5.6.122 (lot « Ma voix ») : chacun pour son propre compte
        return role in ROLES_MA_VOIX
    if route in LECTURE:
        return role in ('administrateur', 'avocat', 'assistant')
    if route in ('voix/preparer', 'voix/piper/essai'):
        return role in ('administrateur', 'avocat')
    if route in ('voix/reglages', 'voix/piper/installer', 'voix/piper/retirer'):
        return role == 'administrateur'
    return False


def _erreur(error):
    from .erreurs5634 import explain
    from .web import REASONS
    from .web440 import json_out
    code = str(error).split(':')[0]
    statut = ('403 Forbidden' if code == 'role_insuffisant' else '409 Conflict' if code == 'configuration_modifiee_recharger' else
              '404 Not Found' if code in ('route_inconnue', 'dossier_absent') else '400 Bad Request')
    message = {'configuration_modifiee_recharger': 'La configuration a été modifiée entre-temps : rechargez la page, rien n’a été enregistré.',
               'voix_repli_invalide': 'La voix de repli doit être une voix locale : eSpeak NG, Kokoro ou Chatterbox.',
               'fournisseur_voix_invalide': 'Voix inconnue.',
               'profil_voix_invalide': 'Profil de voix inconnu : « Français posé » ou « Brindille originale » seulement.',
               'texte_lecture_vide': 'Aucun texte à lire.'}.get(code) or REASONS.get(code) or explain(code, getattr(error, 'detail', None))
    return json_out({'error': code, 'message': message}, statut)


def api(env, desk, auth, prefix, name, args, method):
    try:
        return _route(env, desk, auth, name, args, method)
    except Stop as error:
        return _erreur(error)


def _route(env, desk, auth, name, args, method):
    from .web440 import check_post, json_out
    from .web567 import actor
    owner, role = actor(env)
    route = name[len('m5689/'):].split('?', 1)[0]
    from . import avatars56117
    if route in avatars56117.ROUTES:   # 5.6.117 (lot E) : « Mon image » (réponses et erreurs propres : octets servis, corps borné à 2 Mo)
        if not allowed(role, route):
            raise Stop('role_insuffisant')
        return avatars56117.api(env, desk, auth, route, method, owner, role, args)
    from . import ma_voix56122
    if route in ma_voix56122.ROUTES:   # 5.6.122 (lot « Ma voix ») : réponses et erreurs propres (son servi, corps borné)
        if not allowed(role, route):
            raise Stop('role_insuffisant')
        return ma_voix56122.api(env, desk, auth, route, method, owner, role)
    if method == 'GET':
        if route not in LECTURE:
            raise Stop('route_inconnue')
        return json_out(voix5694.etat(desk, owner))
    if method != 'POST':
        raise Stop('methode_refusee')
    if route not in ECRITURE:
        raise Stop('route_inconnue')
    data = check_post(env, auth)
    if not allowed(role, route):
        raise Stop('role_insuffisant')
    if route == 'voix/piper/essai':   # 5.6.118 (lot N5) : écouter une voix installée (phrase d'exemple fixe)
        from . import assistant567, piper56118
        vitesse = assistant567.profile(desk, owner).get('speech_rate') or 1.0
        return {'status': '200 OK', 'kind': 'audio/wav', 'body': piper56118.essai(desk, str(data.get('cle') or ''), vitesse)}
    if route in ('voix/piper/installer', 'voix/piper/retirer'):   # 5.6.118 (lot N2) : voix Piper à la demande (administrateur)
        from . import piper56118
        if route == 'voix/piper/retirer':
            return json_out(piper56118.retirer(desk, owner, role, str(data.get('cle') or '')))
        cles = data.get('cles')
        cles = [str(data.get('cle'))] if data.get('cle') else (list(piper56118.CATALOGUE) if cles in (None, '', 'toutes') else cles)
        return json_out(piper56118.demander(desk, owner, role, cles if isinstance(cles, list) else []))
    if route == 'voix/preparer':
        dossier = str(data.get('matter') or '')
        if dossier:
            from .membres5650 import hidden_for
            if dossier in hidden_for(desk.c['state_dir'], owner, role):
                raise Stop('dossier_absent')
        # 5.6.96 (V01) : texte entier (le plafond explicite est appliqué et annoncé par preparer) ; V05 : profil d'essai, liste fermée
        profil = data.get('profil')
        return json_out(voix5694.preparer(desk, str(data.get('text') or ''), owner, dossier, profil=None if profil is None else str(profil)))
    fournisseur, repli = str(data.get('fournisseur') or ''), str(data.get('repli') or voix5694.REPLI_DEFAUT)
    if fournisseur not in voix5694.FOURNISSEURS:
        raise Stop('fournisseur_voix_invalide')
    if repli not in voix5694.REPLIS:
        raise Stop('voix_repli_invalide')
    try:
        revision = int(data.get('revision'))
    except (TypeError, ValueError):
        raise Stop('configuration_modifiee_recharger') from None
    from . import config567
    out = config567.save(desk, {'revision': revision, 'values': {'speech568.provider': fournisseur, 'speech568.fallback_provider': repli}}, env)
    return json_out({'revision': out['revision'], 'provider': fournisseur, 'fallback': repli,
                     'message': 'Voix enregistrée : %s ; repli du serveur : %s.' % (NOMS[fournisseur], NOMS[repli])})


# ---------------------------------------------------------------- écran
def _lien(cle, texte):
    return '<a href="%s" target="_blank" rel="noopener noreferrer">%s</a>' % (e(LIENS[cle], quote=True), texte)


def _licences(prefix, th):
    local = lambda chemin, texte: '<a href="%s">%s</a>' % (e(prefix + '/static/' + chemin, quote=True), texte)
    resume = th('voix5694.licences_resume', estelle=_cle_html('estelle'), cc=_cle_html('cc'), mfa=_cle_html('mfa'), alkove=_cle_html('alkove'),
                apache=_cle_html('apache'))
    resume = (resume.replace(_cle_html('estelle'), _lien('kyutai', th('voix5694.lic_estelle'))).replace(_cle_html('cc'), _lien('cc_by', 'CC BY 4.0'))
              .replace(_cle_html('mfa'), _lien('mfa', 'Montreal Forced Aligner')).replace(_cle_html('alkove'), _lien('alkove', 'Alkove'))
              .replace(_cle_html('apache'), local('alkove/LICENSE', 'Apache 2.0')))
    details = ('<ul class="v94-credits">'
               '<li>%s</li><li>%s</li><li>%s</li><li>%s</li></ul><p>%s · %s · %s · %s</p>') % (
        th('voix5694.credit_brindille', revision=voix5694.BRINDILLE_REVISION[:12]).replace('Brindille', _lien('brindille', 'Brindille'), 1),
        th('voix5694.credit_lex').replace('Lex', _lien('lex', 'Lex'), 1),
        th('voix5694.credit_aurora').replace('AuroraTTS-100K', _lien('aurora', 'AuroraTTS-100K'), 1),
        th('voix5694.credit_alkove', version=voix5694.ALKOVE_VERSION),
        local('brindille/NOTICE', th('voix5694.notice_brindille')), local('brindille/LICENSE', th('voix5694.licence_brindille')),
        local('alkove/NOTICE', th('voix5694.notice_alkove')), local('alkove/LICENSE', th('voix5694.licence_alkove')))
    return '<div class="v94-licences"><h3>%s</h3><p data-v94-licences>%s</p>%s</div>' % (th('voix5694.licences'), resume, details)


def _cle_html(nom):
    """Repère inséré dans un texte traduit (déjà échappé) puis remplacé par un lien : la traduction place le lien où la langue l'exige."""
    return '[[%s]]' % nom


def section_html(desk, prefix, owner, role, env):
    from .i18n5631 import current, th
    from . import assistant567
    from .ui_components5689 import case, etat_html, etiquette, formulaire, liste
    actuel, secours = voix5694.fournisseur(desk.c), voix5694.repli(desk.c)
    profil = assistant567.profile(desk, owner)
    nom = lambda cle: NOMS.get(cle) or ('Ma voix' if cle == 'ma_voix' else cle)   # 5.6.122 : repli après « Ma voix »
    corps = '<p class="v94-intro">%s</p>' % th('voix5694.intro')
    corps += '<p class="v94-actuelle">%s %s</p>' % (
        th('voix5694.actuelle', voix=nom(actuel)), etiquette(th('voix5694.tag_choisie'), 'succes') if actuel in NOMS else etiquette(th('voix5694.tag_inconnue'), 'erreur'))
    if actuel == 'brindille':
        corps += '<p class="ax-muted">%s</p>' % th('voix5694.repli', voix=nom(secours))
    secours_utilise = voix5694.dernier_repli(desk, owner)   # 5.6.96 (V04) : passage du serveur à sa voix de secours, avec la cause
    if secours_utilise:
        from .i18n5631 import t
        corps += etat_html('partiel', t('voix5694.secours_utilise', voix=nom(secours_utilise['provider']), cause=secours_utilise['message'],
                                        demandee=nom(secours_utilise['requested']) or '?', date=secours_utilise['at'][:16].replace('T', ' ')))
    cartes = ''
    for cle in voix5694.FOURNISSEURS:
        marques = (etiquette(th('voix5694.tag_defaut'), 'info') if cle == voix5694.DEFAUT else '') + (etiquette(th('voix5694.tag_choisie'), 'succes') if cle == actuel else '')
        cartes += '<li class="v94-carte" data-voix="%s"><strong>%s</strong> %s<p>%s</p></li>' % (
            e(cle, quote=True), th('voix5694.p_' + cle), marques, th('voix5694.p_' + cle + '_desc'))
    corps += '<ul class="v94-cartes" aria-label="%s">%s</ul>' % (th('voix5694.choix'), cartes)
    if role == 'administrateur':
        try:
            from .config567 import catalog
            revision = int(catalog(desk, env)['revision'])
        except (Stop, OSError, ValueError, KeyError):
            revision = None
        if revision is None:
            corps += etat_html('erreur', th('voix5694.config_illisible'))
        else:
            options = [(cle, th('voix5694.p_' + cle)) for cle in voix5694.FOURNISSEURS]
            replis = [(cle, nom(cle)) for cle in voix5694.REPLIS]
            # data-config567 : même clé que le formulaire des connexions ; le choix ne se règle qu'ici sur cette page
            champs = liste('fournisseur', th('voix5694.choix'), options, actuel if actuel in voix5694.FOURNISSEURS else voix5694.DEFAUT,
                           aide=th('voix5694.choix_aide')).replace('<select name="fournisseur"', '<select name="fournisseur" data-config567="speech568.provider"', 1)
            champs += liste('repli', th('voix5694.repli_libelle'), replis, secours, aide=th('voix5694.repli_aide')).replace(
                '<select name="repli"', '<select name="repli" data-config567="speech568.fallback_provider"', 1)
            champs += '<input type="hidden" name="revision" value="%d"><p><button type="submit" class="ax-btn">%s</button></p>' % (revision, th('voix5694.enregistrer'))
            corps += formulaire('m5689/voix/reglages', champs, recharge=True, classe='v94-choix')
    else:
        corps += '<p class="ax-muted">%s</p>' % th('voix5694.lecture_seule')
    # essai d'écoute : le texte d'exemple fait entendre les abréviations développées (V04) ; rien n'est lu avant le clic
    vitesse = max(0.7, min(1.5, float(profil.get('speech_rate') or 1.0)))
    corps += ('<div class="v94-essai" role="group" aria-labelledby="v94-essai-titre"><h3 id="v94-essai-titre">%s</h3>'
              '<label class="m5-field ui89-champ"><span>%s</span><textarea id="v94-essai-texte" rows="3" maxlength="2000" data-no-dictation>%s</textarea></label>'
              '<p class="v94-boutons"><button type="button" class="ax-btn" data-v94-ecouter>%s</button> '
              '<button type="button" class="ax-btn ghost" data-v94-arreter>%s</button></p>'
              '<p id="v94-essai-etat" class="m5-status" role="status" aria-live="polite" data-v94-etat></p></div>') % (
        th('voix5694.essai'), th('voix5694.essai_texte'), th('voix5694.essai_exemple'), th('voix5694.ecouter'), th('voix5694.arreter'))
    # 5.6.96 (V05) : profil de la voix Brindille. Hors du formulaire des préférences : enregistrer la vitesse ne fige pas le profil par
    # défaut ; « Écouter ce profil » essaie sans enregistrer, « Définir par défaut » enregistre le choix du compte (v5694-voix-page.js).
    profils = [(cle, th('voix5694.profil_' + cle) + (' · ' + th('voix5694.tag_defaut') if cle == voix5694.PROFIL_DEFAUT else ''))
               for cle in voix5694.PROFILS]
    corps += ('<div class="v94-profil" role="group" aria-labelledby="v94-profil-titre"><h3 id="v94-profil-titre">%s</h3><p class="ax-muted">%s</p>%s'
              '<p class="v94-boutons"><button type="button" class="ax-btn ghost" data-v94-ecouter-profil>%s</button> '
              '<button type="button" class="ax-btn ghost" data-v94-defaut>%s</button></p>'
              '<p class="m5-status" role="status" aria-live="polite" data-v94-profil-etat></p></div>') % (
        th('voix5694.profil'), th('voix5694.profil_intro'),
        liste('voix_brindille', th('voix5694.profil_libelle'), profils, voix5694.profil_voix(profil), aide=th('voix5694.profil_aide')),
        th('voix5694.ecouter_profil'), th('voix5694.definir_defaut'))
    # réglages personnels : vitesse (déjà dans le profil) et Alkove ; route existante du profil
    reglages = ('<label class="m5-field ui89-champ"><span>%s <output id="v94-vitesse-valeur" for="v94-vitesse">%s</output></span>'
                '<input type="range" id="v94-vitesse" name="speech_rate" min="0.7" max="1.5" step="0.1" value="%.1f" aria-describedby="v94-vitesse-aide">'
                '<span class="ui89-aide" id="v94-vitesse-aide">%s</span></label>') % (
        th('voix5694.vitesse'), ('%.1f' % vitesse).replace('.', ',') if current() == 'fr' else '%.1f' % vitesse, vitesse, th('voix5694.vitesse_aide'))
    reglages += '<h3>%s</h3><p class="ax-muted">%s</p>' % (th('voix5694.dictee'), th('voix5694.dictee_intro'))
    reglages += case('voice_isolation', th('voix5694.isoler'), bool(profil.get('voice_isolation', True)), aide=th('voix5694.isoler_aide'))
    reglages += case('stop_on_silence', th('voix5694.arret'), bool(profil.get('stop_on_silence', True)), aide=th('voix5694.arret_aide'))
    # 5.6.96 (V03) : « Interrompre en parlant », désactivé par défaut (décision du cabinet : le micro n'interrompt pas la voix)
    reglages += case('interruption_vocale', th('voix5694.interruption'), profil.get('interruption_vocale') is True, aide=th('voix5694.interruption_aide'))
    # 5.6.96 (V06) : avatar 2D facultatif ; l'icône historique s'affiche comme « aucun ». 5.6.117 (lot E) : galerie de vignettes
    reglages += '<h3>%s</h3><p class="ax-muted">%s</p>' % (th('voix5694.avatar'), th('voix5694.avatar_intro'))
    reglages += galerie_html(desk, owner, profil, th)
    reglages += voix_genre_html(profil, desk)   # 5.6.118 (lot N1, N5) : voix qui suit l'avatar, ou choix forcé ; « Mon image » ; 5.6.124 : voix naturelle
    reglages += '<p><button type="submit" class="ax-btn">%s</button></p>' % th('voix5694.enregistrer_prefs')
    corps += formulaire('m567/profile', reglages, classe='v94-reglages')
    if role == 'administrateur':   # 5.6.117 (lot E) : variantes des portraits livrés (communes au cabinet), hors du formulaire des préférences
        corps += variantes_html(desk)
    try:
        from .kokoro5634 import guide_html
        from .diagnostic5634 import install_mode
        guide = guide_html(current(), install_mode(desk.c))
    except Exception:   # noqa: BLE001 — le guide est une aide : son absence ne bloque pas la page
        guide = ''
    if guide:
        corps += '<details class="v94-guide"><summary>%s</summary>%s</details>' % (th('voix5694.guide_kokoro'), guide)
    corps += voix_naturelles_html(desk, role)   # 5.6.118 (lot N2, N5)
    corps += _licences(prefix, th)
    return ('<section class="v94-voix" id="v94-voix" aria-labelledby="v94-titre" data-v94-page><h2 id="v94-titre">%s</h2>%s</section>'
            % (th('voix5694.titre'), corps))


GENRES_LIB = {'auto': 'Selon l’avatar (recommandé)', 'homme': 'Voix d’homme', 'femme': 'Voix de femme'}
AVATAR_VOIX_LIB = {'neutre': 'Voix claire (par défaut)', 'homme': 'Voix d’homme', 'femme': 'Voix de femme'}
LANGUES_LIB = {'fr': 'Français', 'en': 'Anglais', 'es': 'Espagnol', 'de': 'Allemand'}


def voix_genre_html(profil, desk=None):
    """5.6.118 (lot N1, N5) : voix qui suit l'avatar (défaut) ou choix forcé ; type de voix de « Mon image » ; effet robot (choix de chacun).
    5.6.124 : « Voix naturelle de l'assistant » — une voix Piper installée, qui prime sur l'avatar et sur Brindille."""
    from .ui_components5689 import case, liste
    html = '<h3>Voix de l’assistant</h3><p class="ax-muted">La voix suit l’avatar choisi et la langue de l’interface. Vous pouvez la forcer.</p>'
    options = [('', 'Automatique (selon l’avatar)')]
    try:
        from . import piper56118
        options += [(k, '%s — %s, %s' % (v['nom'], LANGUES_LIB[v['langue']], 'homme' if v['genre'] == 'homme' else 'femme'))
                    for k, v in piper56118.CATALOGUE.items() if desk is not None and piper56118.installee(desk, k)]
    except Exception:   # noqa: BLE001 — la liste reste « Automatique »
        pass
    courante = str(profil.get('voix_naturelle') or '')
    if courante and courante not in dict(options):
        options.append((courante, 'Voix choisie, plus installée'))
    html += liste('voix_naturelle', 'Voix naturelle de l’assistant', options, courante,
                  aide='Choisissez une voix installée (tableau « Voix naturelles » plus bas) : elle remplace Brindille pour l’assistant, dans sa langue.')
    html += liste('voix_genre', 'Type de voix', list(GENRES_LIB.items()), str(profil.get('voix_genre') or 'auto'))
    html += liste('avatar_voix', 'Voix de « Mon image »', list(AVATAR_VOIX_LIB.items()), str(profil.get('avatar_voix') or 'neutre'),
                  aide='Utilisé seulement si votre avatar est « Mon image ».')
    html += case('voix_robot', 'Effet robot (voix restée intelligible)', bool(profil.get('voix_robot')),
                 aide='Jamais imposé : les avatars robots parlent avec une voix claire, sauf si vous cochez cette case.')
    return html


def voix_naturelles_html(desk, role):
    """5.6.118 (lot N2) : voix Piper homme et femme dans les quatre langues, téléchargées à la demande par l'administrateur."""
    from . import piper56118 as P
    from .ui_components5689 import etat_html, etiquette, formulaire
    st = P.etat(desk)
    lignes = ''
    for v in st['voix']:
        marque = etiquette('Installée', 'succes') if v['installee'] else etiquette('Non installée', 'neutre')
        action = ''
        if v['installee'] and st['moteur'] and role in ('administrateur', 'avocat'):
            action += ('<button type="button" class="ax-btn ghost" data-v118-ecouter="%s">Écouter</button>'
                       '<span class="m5-status v124-etat-ligne" role="status" aria-live="polite" data-v118-etat-ligne></span>') % e(v['cle'], quote=True)   # 5.6.124 : message à côté du bouton
        if role == 'administrateur':
            if v['installee']:
                action += formulaire('m5689/voix/piper/retirer', '<input type="hidden" name="cle" value="%s"><button type="submit" class="ax-btn ghost">Retirer</button>'
                                    % e(v['cle'], quote=True), recharge=True, classe='v118-voix-action',
                                    attributs='data-confirm="%s"' % e('Retirer la voix %s de ce serveur ?' % v['nom'], quote=True))
            else:
                action += formulaire('m5689/voix/piper/installer', '<input type="hidden" name="cle" value="%s"><button type="submit" class="ax-btn ghost">Installer</button>'
                                    % e(v['cle'], quote=True), recharge=True, classe='v118-voix-action')
        lignes += '<tr><td>%s</td><td>%s</td><td>%s</td><td>%d Mo</td><td>%s</td><td><small>%s — %s</small></td><td>%s</td></tr>' % (
            e(LANGUES_LIB[v['langue']]), 'Homme' if v['genre'] == 'homme' else 'Femme', e(v['nom']), v['taille_mo'], marque, e(v['licence']), e(v['credits']), action)
    html = ('<div class="v118-voix" role="group" aria-labelledby="v118-voix-titre"><h3 id="v118-voix-titre">Voix naturelles (homme et femme)</h3>'
            '<p class="ax-muted">Voix locales Piper : rien ne quitte la machine pendant la lecture. Téléchargées seulement à la demande de '
            'l’administrateur, depuis le dépôt officiel, à une version figée et contrôlée (empreinte), avec leur fiche de licence.</p>')
    if not st['moteur']:
        html += etat_html('partiel', 'Moteur Piper absent de cette installation : les voix peuvent être installées, la lecture les utilisera dès que le moteur sera présent.')
    travail = st.get('travail') or {}
    if travail.get('etat') in ('en_file', 'en_cours'):
        html += etat_html('chargement', 'Téléchargement des voix en cours : vous pouvez continuer à travailler.')
    elif travail.get('etat') in ('echec', 'partiel') and travail.get('erreur'):
        html += etat_html('erreur' if travail['etat'] == 'echec' else 'partiel', 'Téléchargement interrompu : %s. Rien d’incomplet n’est utilisé ; relancez « Installer ».'
                          % str(travail['erreur']).replace('_', ' '))
    html += ('<table class="v118-voix-table"><thead><tr><th>Langue</th><th>Voix</th><th>Nom</th><th>Taille</th><th>État</th><th>Licence et crédits</th>'
             '<th></th></tr></thead><tbody>%s</tbody></table><p class="m5-status" role="status" aria-live="polite" data-v118-etat></p>') % lignes
    manquantes = [v for v in st['voix'] if not v['installee']]
    if role == 'administrateur' and manquantes:
        total = sum(v['taille_mo'] for v in manquantes)
        html += formulaire('m5689/voix/piper/installer', '<input type="hidden" name="cles" value="toutes"><button type="submit" class="ax-btn">%s</button>'
                           % e('Installer les %d voix manquantes (environ %d Mo)' % (len(manquantes), total)), recharge=True, classe='v118-voix-toutes')
    elif role != 'administrateur':
        html += '<p class="ax-muted">Seul l’administrateur installe ou retire les voix.</p>'
    return html + '</div>'


def galerie_html(desk, owner, profil, th):
    """5.6.117 (lot E) : galerie de l'avatar, dans le formulaire des préférences (boutons radio natifs, nom ``avatar``) : « Aucun avatar »,
    portraits dessinés d'origine, portraits, style animation, robots, « Mon image » ; prénom sous chaque vignette, « Renommer » et
    « Rétablir le prénom d'origine » pour l'avatar choisi. Sans script, les noms restent lisibles et le choix s'enregistre ; les vignettes,
    l'aperçu et le prénom sont gérés par ``v5694-voix-page.js`` et ``v5696-avatar.js`` (déclaré sur cette page). Le clavier suit la règle
    native des boutons radio (flèches dans le groupe, Tab pour en sortir)."""
    from html import unescape
    from . import avatars56117
    tx = lambda cle, **v: unescape(th(cle, **v))   # texte brut (échappé une seule fois, à l'insertion)
    avatar = str(profil.get('avatar') or 'icone')
    image = avatars56117.meta(desk, owner)
    choisi = avatars56117.effectif(avatar, bool(image))   # robot par défaut ; « aucun » seulement s'il est choisi
    prenoms = avatars56117.prenoms(profil)

    def vignette(cle, desactive=False, aide=''):
        libelle = tx('voix5694.avatar_aucun') if cle == 'aucun' else avatars56117.LIBELLES[cle]
        prenom = '' if cle == 'aucun' else prenoms[cle]
        etiquette = libelle if cle == 'aucun' else '%s (%s)' % (prenom, libelle)
        return ('<label class="v117-vignette" data-v117-cle="%s" data-v117-libelle="%s" data-v117-prenom="%s" data-v117-prenom-origine="%s">'
                '<input type="radio" class="v117-radio" name="avatar" value="%s" aria-label="%s"%s%s%s>'
                '<span class="v117-image" data-v117-portrait="%s" aria-hidden="true"></span><span class="v117-nom">%s</span></label>') % (
            e(cle, quote=True), e(libelle, quote=True), e(prenom, quote=True), e(avatars56117.PRENOMS.get(cle, ''), quote=True),
            e(cle, quote=True), e(etiquette, quote=True), ' checked' if cle == choisi else '', ' disabled' if desactive else '',
            (' aria-describedby="%s"' % aide) if aide else '', e(cle, quote=True), e(prenom or libelle))

    def famille(titre, contenu, classe=''):
        return '<fieldset class="v117-famille%s"><legend>%s</legend><div class="v117-grille">%s</div></fieldset>' % (classe, titre, contenu)

    corps = famille(th('voix5694.avatar_famille_aucun'), vignette('aucun') + ''.join(vignette(k) for k, _, _ in avatars56117.ORIGINE))
    corps += famille(th('voix5694.avatar_famille_portraits'), ''.join(vignette(k) for k, _, _ in avatars56117.PORTRAITS_IMAGES))
    corps += famille(th('voix5694.avatar_famille_animation'), ''.join(vignette(k) for k, _, _ in avatars56117.ANIMATION))
    corps += famille(th('voix5694.avatar_famille_robots'), ''.join(vignette(k) for k, _, _ in avatars56117.ROBOTS))
    actions = ('<label class="ax-btn ghost v117-fichier" data-v117-importer-texte="%s" data-v117-remplacer-texte="%s">%s<input type="file" class="v117-champ-fichier" '
               'accept="image/jpeg,image/png" data-v117-importer></label> <button type="button" class="ax-btn ghost" data-v117-retirer%s>%s</button>') % (
        th('voix5694.avatar_importer'), th('voix5694.avatar_remplacer'), th('voix5694.avatar_remplacer') if image else th('voix5694.avatar_importer'),
        '' if image else ' hidden', th('voix5694.avatar_retirer'))
    corps += famille(th('voix5694.avatar_famille_image'), vignette(avatars56117.MON_IMAGE, desactive=not image, aide='v117-image-aide'), ' v117-famille-image')
    corps = corps[:-len('</fieldset>')] + ('<p class="ui89-aide v117-aide" id="v117-image-aide">%s</p><p class="v117-actions">%s</p></fieldset>') % (
        th('voix5694.avatar_image_aide'), actions)
    personnalise = choisi != 'aucun' and prenoms[choisi] != avatars56117.PRENOMS[choisi]
    corps += ('<div class="v117-renommer" data-v117-renommer%s><label class="v117-prenom-champ"><span data-v117-prenom-libelle data-v117-modele="%s">%s</span>'
              '<input type="text" class="v117-prenom" maxlength="%d" autocomplete="off" spellcheck="false" value="%s" data-v117-saisie-prenom aria-describedby="v117-prenom-aide">'
              '</label><p class="v117-actions"><button type="button" class="ax-btn ghost" data-v117-renommer-ok>%s</button> '
              '<button type="button" class="ax-btn ghost" data-v117-retablir%s>%s</button></p><p class="ui89-aide v117-aide" id="v117-prenom-aide">%s</p></div>'
              '<p class="m5-status" role="status" aria-live="polite" data-v117-statut></p>') % (
        ' hidden' if choisi == 'aucun' else '', th('voix5694.avatar_prenom_libelle', avatar='{avatar}'),
        th('voix5694.avatar_prenom_libelle', avatar=avatars56117.LIBELLES.get(choisi, '')), avatars56117.PRENOM_MAX,
        e('' if choisi == 'aucun' else prenoms[choisi], quote=True), th('voix5694.avatar_renommer'), '' if personnalise else ' disabled',
        th('voix5694.avatar_retablir'), th('voix5694.avatar_prenom_aide'))
    return ('<div class="v117-galerie" data-v117-galerie data-v117-version="%d" role="group" aria-label="%s">%s</div>'
            '<p class="ui89-aide">%s</p><div class="v96-apercu v117-apercu" data-v94-apercu-avatar aria-live="polite"></div>') % (
        int(image['version']) if image else 0, th('voix5694.avatar_libelle'), corps, th('voix5694.avatar_aide'))


def variantes_html(desk):
    """5.6.117 (lot E) : « Variantes des portraits » (administrateur) : pour chaque image livrée, jusqu'à six variantes (bouche entrouverte,
    « a », « o », yeux fermés, attentif, pensif). La page contrôle et recale l'image choisie sur le portrait, le serveur vérifie qu'elle se
    superpose (hors bouche et hors yeux) ; une variante remplace la déformation pour la zone qu'elle couvre. Retrait : sur confirmation."""
    from . import avatars56117
    presentes = {}
    try:
        for cle, nom, version, ecart in desk.db.execute('SELECT cle, nom, version, residu FROM avatars56117_variantes'):
            presentes[(cle, nom)] = (version, ecart)
    except Exception:   # noqa: BLE001 — table encore absente : aucune variante
        presentes = {}
    consignes = ''.join('<li><strong>%s</strong> : « %s »</li>' % (e(lib), e(avatars56117.CONSIGNE_VARIANTE % consigne)) for _, lib, consigne in avatars56117.VARIANTES)
    lignes = ''
    for cle, libelle, prenom in avatars56117.PORTRAITS_IMAGES + avatars56117.ANIMATION + avatars56117.ROBOTS:
        cases = ''
        for nom, lib, _ in avatars56117.VARIANTES:
            version, ecart = presentes.get((cle, nom), (0, None))
            etat = ('Présente (écart %.1f)' % ecart) if version else 'Absente'
            cases += ('<li class="v117-variante" data-v117-avatar="%s" data-v117-variante="%s" data-v117-version="%d"><span class="v117-variante-nom">%s</span> '
                      '<span class="v117-variante-etat" data-v117-variante-etat>%s</span> '
                      '<label class="ax-btn ghost v117-fichier">%s<input type="file" class="v117-champ-fichier" accept="image/png,image/jpeg,image/webp" '
                      'data-v117-variante-fichier aria-label="%s"></label> <button type="button" class="ax-btn ghost" data-v117-variante-retirer%s>Retirer</button></li>') % (
                e(cle, quote=True), e(nom, quote=True), version, e(lib), etat, 'Remplacer…' if version else 'Ajouter…',
                e('%s pour %s (%s)' % (lib, prenom, libelle), quote=True), '' if version else ' hidden')
        nombre = sum(1 for (c, _n) in presentes if c == cle)
        lignes += ('<details class="v117-variantes-portrait"><summary><span class="v117-image v117-image-petite" data-v117-portrait="%s" aria-hidden="true"></span> '
                   '%s (%s) · <span data-v117-variantes-nombre>%d</span> variante(s)</summary><ul class="v117-variantes-liste">%s</ul></details>') % (
            e(cle, quote=True), e(prenom), e(libelle), nombre, cases)
    return ('<div class="v94-profil v117-variantes" role="group" aria-labelledby="v117-variantes-titre" data-v117-variantes><h3 id="v117-variantes-titre">Variantes des portraits '
            '(administrateur)</h3><p class="ax-muted">Sans variante, la bouche, les yeux et les sourcils de chaque portrait sont animés par une légère déformation. '
            'Pour un meilleur rendu, ajoutez des variantes : elles sont communes au cabinet et utilisées automatiquement. Chaque image (JPEG, PNG ou WebP, 4 Mo au '
            'plus) est recalée sur le portrait puis vérifiée : une image qui ne se superpose pas est refusée. Seules les zones de la bouche et des yeux sont '
            'utilisées.</p><details class="v117-consignes"><summary>Consigne à donner à votre outil de génération d’images</summary><ul>%s</ul></details>%s'
            '<p class="m5-status" role="status" aria-live="polite" data-v117-variantes-statut></p></div>') % (consignes, lignes)

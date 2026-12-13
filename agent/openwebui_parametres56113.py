"""5.6.113 (lot 3) : réglages d'Open WebUI depuis les Paramètres d'AxiorHub, par son API.

Les réglages persistants d'Open WebUI ne sont lus dans son environnement qu'au premier démarrage : ensuite c'est sa base qui compte. Ils
sont donc changés par l'API d'administration, sans redémarrage, avec la clé d'administrateur gardée chiffrée par AxiorHub.

- Liste FERMÉE et typée (``REGLAGES``) : inscription libre, rôle par défaut (``pending`` ou ``user`` : jamais ``admin``), clés d'API, partage
  communautaire, notes sur les réponses, durée des sessions (positive : jamais « sans fin ») ; droits par défaut (supprimer et exporter ses
  conversations, conversations temporaires, recherche sur le web, interpréteur de code) ; modèle par défaut (un modèle proposé par Open
  WebUI) ; voix de la lecture à voix haute. Toute autre clé, tout type inattendu : refus (400), rien n'est envoyé.
- Chaque écriture relit l'objet complet (``/api/v1/auths/admin/config``, ``/api/v1/users/default/permissions``, ``/api/v1/configs/models``,
  ``/api/v1/audio/config``), ne change QUE le champ demandé, renvoie l'objet complet, puis relit pour vérifier.
- Écart : la valeur affichée est renvoyée avec le formulaire (``attendu``) ; si Open WebUI a changé depuis (réglé directement dans Open
  WebUI), ou si la valeur actuelle n'est plus celle qu'AxiorHub a appliquée la dernière fois, l'écriture est refusée (409
  ``ecart_detecte``) tant que « Remplacer » n'est pas coché : rien n'est écrasé sans prévenir.
- Révision des choix enregistrés par AxiorHub (réglage ``openwebui56113:parametres``) : un vieil onglet est refusé (409), clé
  d'idempotence (une commande = un effet), administrateur seulement (403 sinon), CSRF, no-store.
- Les secrets d'Open WebUI (clés des fournisseurs, de la voix…) ne sont jamais rendus : seules les valeurs de la liste fermée le sont.
- Les choix faits ici ne sont pas défaits par la synchronisation automatique de la 5.6.112 (``choix_cabinet`` dans ses entrées).

Routes ``/api440/m56113/openwebui/parametres`` (GET : état) et ``…/parametres/appliquer`` (POST ``{cle, revision, reglage, valeur, attendu,
forcer}``), aiguillées par ``openwebui_comptes56113.api``.
"""
import json
import re

from .common import Stop

ETAT = 'openwebui56113:parametres'
GROUPES = {   # groupe : (lecture, écriture)
    'administration': ('/api/v1/auths/admin/config', '/api/v1/auths/admin/config'),
    'permissions': ('/api/v1/users/default/permissions', '/api/v1/users/default/permissions'),
    'modeles': ('/api/v1/configs/models', '/api/v1/configs/models'),
    'voix': ('/api/v1/audio/config', '/api/v1/audio/config/update'),
}
DUREE = re.compile(r'(?:[1-9]\d{0,4}(?:ms|s|m|h|d|w)){1,4}')
TEXTE = re.compile(r'[A-Za-z0-9_.:+\- ]{0,100}')
MODELE = re.compile(r'[A-Za-z0-9_.:/@+\-]{1,200}')
# clé : (groupe, chemin dans l'objet du groupe, type, choix, libellé)
REGLAGES = {
    'ENABLE_SIGNUP': ('administration', ('ENABLE_SIGNUP',), 'bool', (), 'Inscription libre sur la page de connexion d’Open WebUI'),
    'DEFAULT_USER_ROLE': ('administration', ('DEFAULT_USER_ROLE',), 'choix', ('pending', 'user'), 'Rôle d’un compte inscrit librement'),
    'ENABLE_API_KEYS': ('administration', ('ENABLE_API_KEYS',), 'bool', (), 'Clés d’API (conversation propre à chaque dossier)'),
    'ENABLE_COMMUNITY_SHARING': ('administration', ('ENABLE_COMMUNITY_SHARING',), 'bool', (), 'Partage avec la communauté Open WebUI'),
    'ENABLE_MESSAGE_RATING': ('administration', ('ENABLE_MESSAGE_RATING',), 'bool', (), 'Notes sur les réponses'),
    'JWT_EXPIRES_IN': ('administration', ('JWT_EXPIRES_IN',), 'duree', (), 'Durée des sessions (ex. 12h, 7d, 4w)'),
    'permissions.chat.delete': ('permissions', ('chat', 'delete'), 'bool', (), 'Droit par défaut : supprimer ses conversations'),
    'permissions.chat.export': ('permissions', ('chat', 'export'), 'bool', (), 'Droit par défaut : exporter ses conversations'),
    'permissions.chat.temporary': ('permissions', ('chat', 'temporary'), 'bool', (), 'Droit par défaut : conversations temporaires'),
    'permissions.features.web_search': ('permissions', ('features', 'web_search'), 'bool', (), 'Droit par défaut : recherche sur le web'),
    'permissions.features.code_interpreter': ('permissions', ('features', 'code_interpreter'), 'bool', (), 'Droit par défaut : interpréteur de code'),
    'DEFAULT_MODELS': ('modeles', ('DEFAULT_MODELS',), 'modele', (), 'Modèle par défaut'),
    'tts.VOICE': ('voix', ('tts', 'VOICE'), 'texte', (), 'Voix de la lecture à voix haute'),
}
# 5.6.121 (lot OW3) : fonctions d'Open WebUI qui doublent AxiorHub, éteintes par défaut par le réglage automatique
# (``openwebui_reglage56112.DOUBLONS_AXIORHUB``) ; les rallumer ici est le « réglage explicite de l'administrateur ». Proposées seulement si
# la version installée les a (0.14.0 et suivantes pour les agendas CalDAV, les tâches et les équipes).
REGLAGES.update({
    'ENABLE_CALENDAR_CALDAV': ('administration', ('ENABLE_CALENDAR_CALDAV',), 'bool', (),
                               'Agendas synchronisés dans les deux sens par Open WebUI (CalDAV) — doublon de l’agenda d’AxiorHub'),
    'ENABLE_AUTOMATIONS': ('administration', ('ENABLE_AUTOMATIONS',), 'bool', (),
                           'Automatisations programmables d’Open WebUI — doublon des missions d’AxiorHub'),
    'ENABLE_AUTOMATION_WEBHOOKS': ('administration', ('ENABLE_AUTOMATION_WEBHOOKS',), 'bool', (),
                                   'Automatisations déclenchées de l’extérieur (webhooks) d’Open WebUI'),
    'ENABLE_TASKS': ('administration', ('ENABLE_TASKS',), 'bool', (), 'Tâches des dossiers d’Open WebUI — doublon des tâches d’AxiorHub'),
    'ENABLE_TEAMS': ('administration', ('ENABLE_TEAMS',), 'bool', (), 'Équipes et partage avec des équipes dans Open WebUI'),
})
SEULEMENT_SI_PRESENT = frozenset(('ENABLE_CALENDAR_CALDAV', 'ENABLE_AUTOMATIONS', 'ENABLE_AUTOMATION_WEBHOOKS', 'ENABLE_TASKS', 'ENABLE_TEAMS'))
MESSAGES = {'reglage_inconnu': 'Ce réglage ne fait pas partie de ceux qu’AxiorHub peut changer.',
            'valeur_invalide': 'Valeur refusée pour ce réglage.',
            'ecart_detecte': 'Ce réglage a été changé dans Open WebUI depuis son affichage ou sa dernière application par AxiorHub : rechargez la page '
                             'pour voir sa valeur actuelle, ou cochez « Remplacer la valeur d’Open WebUI ».',
            'conflit_de_revision': 'Les réglages ont changé depuis l’affichage de la page : rechargez-la.',
            'non_enregistre': 'Open WebUI n’a pas enregistré ce réglage.',
            'modele_inconnu': 'Ce modèle n’est pas proposé par Open WebUI.',
            'reglage_absent_version': 'Ce réglage n’existe pas dans la version d’Open WebUI installée.'}
STATUTS = {'reglage_absent_version': '409 Conflict', 'reglage_inconnu': '400 Bad Request', 'valeur_invalide': '400 Bad Request', 'ecart_detecte': '409 Conflict',
           'conflit_de_revision': '409 Conflict', 'non_enregistre': '502 Bad Gateway', 'modele_inconnu': '400 Bad Request'}
ROUTES = {'parametres': 'GET', 'parametres/appliquer': 'POST'}


def allowed(role, method, reste):
    return role == 'administrateur' and ROUTES.get(str(reste or '').split('?', 1)[0]) == method


# ------------------------------------------------------------------------------------------------ lecture
def _connexion(desk):
    from . import openwebui_comptes56113 as OC
    base, admin = OC._relie(desk)
    if not base:
        raise Stop('openwebui_non_configure')
    if not admin:
        raise Stop('cle_admin_absente')
    return OC._client(base, admin)


def _lire_groupe(c, groupe):
    from .openwebui_comptes56113 import _exiger
    data = _exiger(c, 'GET', GROUPES[groupe][0])
    if not isinstance(data, dict):
        from .openwebui_reglage56112 import ErreurOpenWebUI
        raise ErreurOpenWebUI('reponse_inattendue')
    return data


def _valeur(objet, chemin):
    for k in chemin:
        if not isinstance(objet, dict) or k not in objet:
            return None, False
        objet = objet[k]
    return objet, True


def _poser(objet, chemin, valeur):
    copie = json.loads(json.dumps(objet))
    o = copie
    for k in chemin[:-1]:
        if not isinstance(o.get(k), dict):
            o[k] = {}
        o = o[k]
    o[chemin[-1]] = valeur
    return copie


def _modeles(c):
    from .openwebui_comptes56113 import _exiger
    data = _exiger(c, 'GET', '/api/models') or {}
    return sorted({str(m.get('id')) for m in (data.get('data') or []) if isinstance(m, dict) and MODELE.fullmatch(str(m.get('id') or ''))})


def etat_enregistre(desk):
    brut = desk.settings(ETAT, None)
    brut = brut if isinstance(brut, dict) else {}
    appliques = brut.get('appliques') if isinstance(brut.get('appliques'), dict) else {}
    return {'revision': brut.get('revision') if type(brut.get('revision')) is int else 0,
            'appliques': {k: v for k, v in appliques.items() if k in REGLAGES}, 'at': brut.get('at') if isinstance(brut.get('at'), dict) else {}}


def choix_cabinet(desk):
    """Réglages appliqués depuis les Paramètres : la synchronisation automatique de la 5.6.112 ne les défait pas."""
    try:
        return dict(etat_enregistre(desk)['appliques'])
    except Exception:   # noqa: BLE001
        return {}


def lire(desk, c=None):
    """État des réglages de la liste fermée (valeur actuelle dans Open WebUI, valeur appliquée par AxiorHub, écart) ; aucune autre donnée."""
    c = c or _connexion(desk)
    objets = {g: _lire_groupe(c, g) for g in GROUPES}
    modeles = _modeles(c)
    enregistre = etat_enregistre(desk)
    out = []
    for cle, (groupe, chemin, genre, choix, libelle) in REGLAGES.items():
        valeur, present = _valeur(objets[groupe], chemin)
        if not present and cle in SEULEMENT_SI_PRESENT:   # 5.6.121 (lot OW3) : fonction absente de cette version : rien à proposer
            continue
        if valeur is not None and not _forme_ok(genre, choix, valeur, modeles, lecture=True):
            valeur = None   # forme inattendue (version d'Open WebUI) : jamais rendue telle quelle
        ligne = {'reglage': cle, 'libelle': libelle, 'type': genre, 'valeur': valeur, 'present': present,
                 'choix': list(modeles) if genre == 'modele' else list(choix)}
        if cle in enregistre['appliques']:
            ligne['appliquee'] = enregistre['appliques'][cle]
            ligne['ecart'] = enregistre['appliques'][cle] != valeur
        else:
            ligne['ecart'] = False
        out.append(ligne)
    return {'revision': enregistre['revision'], 'reglages': out}


# ------------------------------------------------------------------------------------------------ validation
def _forme_ok(genre, choix, v, modeles=(), lecture=False):
    if genre == 'bool':
        return type(v) is bool
    if genre == 'choix':
        return isinstance(v, str) and (v in choix or (lecture and v in ('pending', 'user', 'admin')))
    if genre == 'duree':
        return isinstance(v, str) and (bool(DUREE.fullmatch(v)) or (lecture and v in ('-1', '0')))
    if genre == 'texte':
        return isinstance(v, str) and bool(TEXTE.fullmatch(v))
    if genre == 'modele':
        if not isinstance(v, str):
            return False
        ids = [x for x in v.split(',') if x]
        return all(MODELE.fullmatch(x) for x in ids) and (lecture or all(x in modeles for x in ids))
    return False


def valider(reglage, valeur):
    """Clé de la liste fermée et type exact (contrôle AVANT tout appel à Open WebUI). Le modèle est contrôlé contre la liste d'Open WebUI ensuite."""
    if not isinstance(reglage, str) or reglage not in REGLAGES:
        raise Stop('reglage_inconnu')
    genre, choix = REGLAGES[reglage][2], REGLAGES[reglage][3]
    if genre == 'modele':
        if not isinstance(valeur, str) or not all(MODELE.fullmatch(x) for x in valeur.split(',') if x):
            raise Stop('valeur_invalide')
        return valeur
    if not _forme_ok(genre, choix, valeur):
        raise Stop('valeur_invalide')
    return valeur


def _attendu(brut):
    """Valeur affichée renvoyée par le formulaire (texte JSON) : ``None`` si elle était absente."""
    if brut is None or brut == '':
        return None
    if isinstance(brut, str):
        try:
            return json.loads(brut)
        except ValueError:
            raise Stop('valeur_invalide') from None
    return brut


def _revision(brut):
    if type(brut) is int:
        return brut
    if isinstance(brut, str) and re.fullmatch(r'\d{1,9}', brut):
        return int(brut)
    return None


# ------------------------------------------------------------------------------------------------ écriture
def appliquer(desk, qui, data, c=None):
    """Applique UN réglage de la liste fermée dans Open WebUI (objet complet relu, seul ce champ changé, relu après écriture)."""
    from . import openwebui_comptes56113 as OC
    from .discussions56109 import Refus, revision_attendue
    reglage, valeur = data.get('reglage'), data.get('valeur')
    valider(reglage, valeur)
    attendu, revision = _attendu(data.get('attendu')), _revision(data.get('revision'))
    forcer = data.get('forcer') is True or str(data.get('forcer') or '') in ('1', 'true', 'on')
    groupe, chemin, genre = REGLAGES[reglage][:3]

    def faire():
        enregistre = etat_enregistre(desk)
        revision_attendue(enregistre['revision'], revision)
        client = c or _connexion(desk)
        objet = _lire_groupe(client, groupe)
        actuelle, present = _valeur(objet, chemin)
        if not present and reglage in SEULEMENT_SI_PRESENT:
            raise Stop('reglage_absent_version')
        if genre == 'modele' and not all(x in _modeles(client) for x in str(valeur).split(',') if x):
            raise Stop('modele_inconnu')
        ecart = actuelle != attendu or (reglage in enregistre['appliques'] and enregistre['appliques'][reglage] != actuelle)
        if ecart and not forcer:
            raise Refus('ecart_detecte')
        if actuelle != valeur:
            if groupe == 'voix':   # Open WebUI attend les deux réglages, synthèse et dictée, complets
                neuf = _poser(objet, chemin, valeur)
                statut, _ = client.appel('POST', GROUPES[groupe][1], {'tts': neuf.get('tts') or {}, 'stt': neuf.get('stt') or {}})
                if statut in (401, 403):
                    from .openwebui_reglage56112 import ErreurOpenWebUI
                    raise ErreurOpenWebUI('cle_admin_refusee')   # 0.13.5 : réglage enregistré puis 500 si Whisper ne peut se charger : relu ci-dessous
            else:
                corps = _poser(objet, chemin, valeur)
                if groupe == 'administration':   # 0.13.5 : champs de la double authentification jamais renvoyés avec une clé d'API (403)
                    from .openwebui_reglage56112 import config_admin_a_ecrire
                    corps = config_admin_a_ecrire(corps)
                OC._exiger(client, 'POST', GROUPES[groupe][1], corps)
            relue, _ = _valeur(_lire_groupe(client, groupe), chemin)
            if relue != valeur:
                raise Stop('non_enregistre')
        appliques = dict(enregistre['appliques'], **{reglage: valeur})
        quand = dict(enregistre['at'], **{reglage: desk.now()})
        desk.setting(ETAT, {'revision': enregistre['revision'] + 1, 'appliques': appliques, 'at': quand})
        desk.audit('openwebui56113_parametre', {'reglage': reglage, 'valeur': valeur, 'remplace': bool(ecart), 'auteur': qui[0]})
        return {'reglage': reglage, 'valeur': valeur, 'revision': enregistre['revision'] + 1,
                'message': 'Réglage appliqué dans Open WebUI.' if actuelle != valeur else 'Réglage déjà à cette valeur dans Open WebUI.'}
    return OC.une_fois(desk, qui[0], data.get('cle'), 'openwebui56113_parametre',
                       {'reglage': reglage, 'valeur': valeur, 'attendu': attendu, 'forcer': forcer, 'revision': revision}, faire)


# ------------------------------------------------------------------------------------------------ routes
def api(env, desk, auth, prefix, reste, args, method, qui):
    from .openwebui_comptes56113 import MESSAGES as M2, STATUTS as S2, _json
    messages, statuts = dict(M2, **MESSAGES), dict(S2, **STATUTS)
    reste = str(reste or '').split('?', 1)[0].strip('/')
    if ROUTES.get(reste) != method:
        return _json({'error': 'introuvable', 'message': messages['introuvable']}, statuts['introuvable'])
    if qui[1] != 'administrateur':
        return _json({'error': 'role_insuffisant', 'message': messages['role_insuffisant']}, statuts['role_insuffisant'])
    try:
        if method == 'GET':
            return _json(lire(desk))
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        return _json(appliquer(desk, qui, check_post(env, auth) or {}))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': messages.get(code, code.replace('_', ' '))}, statuts.get(code, '400 Bad Request'))


def carte_html(desk, prefix):
    """Zone des réglages dans la carte Open WebUI des Paramètres (administrateur) ; remplie par ``v56113-openwebui.js`` après l'affichage (la page
    ne dépend jamais du temps de réponse d'Open WebUI)."""
    from html import escape as e
    from .openwebui_comptes56113 import _relie
    base, admin = _relie(desk)
    if not base or not admin:
        return ''
    return ('<div class="cv113-parametres" data-cv113-parametres><h4>Réglages d’Open WebUI</h4><p class="cv112-aide">Changés directement dans '
            'Open WebUI, sans redémarrage. Si un réglage a été modifié dans Open WebUI depuis sa dernière application par AxiorHub, l’écart est '
            'signalé et rien n’est remplacé sans votre accord.</p><p class="cv112-aide" role="status" data-cv113-etat>Lecture des réglages '
            'd’Open WebUI…</p></div><script defer src="' + e(prefix, quote=True) + '/static/v56113-openwebui.js"></script>')

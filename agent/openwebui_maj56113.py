"""5.6.113 (lot 6) : mise à jour d'Open WebUI par un bouton, retour à la version précédente, redémarrage et réglages par l'environnement,
depuis la carte Open WebUI des Paramètres (administrateur).

L'interface n'a AUCUN accès à Docker et ne doit jamais l'avoir : elle dépose une demande (``<état>/openwebui/demande.json``, 0640, au compte
du service) que le lanceur root ``openwebui-root.py`` (unités ``axiorhub-openwebui-demande.path/.service``) traite en ne retenant qu'une
liste fermée de champs ; elle lit l'état qu'il écrit (``etat.json``, 0640, sans secret). Versions proposées : celles du catalogue livré
(``openwebui-versions.json``) plus récentes que l'actuelle ; une version plus récente non essayée, sur demande de l'administrateur, après un
avertissement explicite (confirmation exigée). « Revenir à la version précédente » restaure la sauvegarde prise avant la dernière mise à
jour (les données écrites depuis dans Open WebUI sont perdues). Un redémarrage coupe les conversations en cours : l'interface le dit.

Routes ``/api440/m56113/openwebui/maj/etat`` (GET) et ``…/maj/demander`` (POST ``{cle, action, version, confirmation_non_essayee, réglages}``) :
administrateur seulement (403), CSRF, clé d'idempotence, une seule demande à la fois (409), no-store.
"""
from html import escape as e
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets

from .common import Stop
from . import juridiction56120   # 5.6.120 (lot QA) : fuseau du cabinet (calendar.timezone, puis profil de juridiction)

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = ('verifier', 'mettre_a_jour', 'revenir', 'redemarrer', 'appliquer_reglages')
VERSION_RX = re.compile(r'^\d{1,3}\.\d{1,3}\.\d{1,3}$')
ROUTES = {'maj/etat': 'GET', 'maj/demander': 'POST',
          'maj/veille': 'POST', 'maj/verifier-versions': 'POST'}   # 5.6.121 (lot OW5) : veille des versions (openwebui_qualif56121)
MESSAGES = {'pilotage_non_installe': 'Le pilotage d’Open WebUI depuis les Paramètres n’est pas installé : relancez sudo python3 '
                                     '/opt/axiorhub-mail-agent/current/install-openwebui.py sur le serveur.',
            'demande_en_cours': 'Une demande est déjà en cours de traitement : attendez sa fin.',
            'etat_illisible': 'État de la mise à jour d’Open WebUI indisponible pour le moment.',
            'action_inconnue': 'Action inconnue.', 'version_invalide': 'Numéro de version invalide (forme 0.13.6).',
            'version_plus_ancienne_ou_identique': 'Cette version n’est pas plus récente que celle installée : utilisez « Revenir à la version précédente ».',
            'confirmation_requise': 'Version non essayée avec AxiorHub : cochez l’avertissement pour confirmer.',
            'aucune_version_precedente': 'Aucune version précédente à restaurer.',
            'reglage_inconnu': 'Réglage inconnu : seuls les réglages proposés peuvent être changés.', 'valeur_invalide': 'Valeur refusée pour ce réglage.',
            'reglages_absents': 'Aucun réglage à appliquer.'}
STATUTS = {'pilotage_non_installe': '409 Conflict', 'demande_en_cours': '409 Conflict', 'etat_illisible': '503 Service Unavailable',
           'version_plus_ancienne_ou_identique': '409 Conflict', 'aucune_version_precedente': '409 Conflict'}
AVERTISSEMENT = ('Version non essayée avec AxiorHub : certaines fonctions (comptes, conversations des dossiers, copie des instructions) peuvent '
                 'ne plus marcher. Le retour à la version précédente reste possible, mais les données écrites dans Open WebUI depuis la mise à '
                 'jour seront alors perdues.')
COUPURE = 'Open WebUI redémarre : les conversations en cours y sont coupées pendant une à quelques minutes.'


def _racine_module():
    spec = importlib.util.spec_from_file_location('openwebui_root_validation', str(ROOT / 'openwebui-root.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def dossier(desk):
    return Path(str(desk.c['state_dir'])) / 'openwebui'


def _livre():
    try:
        data = json.loads((ROOT / 'openwebui-versions.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    return [v for v in data.get('versions') or [] if isinstance(v, dict) and VERSION_RX.fullmatch(str(v.get('version') or ''))]


def empreintes_livrees():
    """{version: empreinte} du catalogue livré (contrôle d'un catalogue signé : une version livrée garde son empreinte)."""
    return {str(v['version']): str(v.get('empreinte') or '') for v in _livre()}


def catalogue(desk=None):
    """Versions du catalogue livré, puis (5.6.121, lot OW7) celles d'un catalogue signé retenu et revérifié :
    [{version, essayee_avec, essai, notes, origine}] (empreintes revérifiées par le lanceur root avant toute installation). ``essai`` :
    « reel » (essayée sur une vraie instance) ou « banc » (routes relues et essais au banc seulement : confirmation exigée)."""
    out = [{'version': str(v['version']), 'essayee_avec': str(v.get('essayee_avec') or ''), 'notes': str(v.get('notes') or ''),
            'essai': 'banc' if v.get('essai') == 'banc' else 'reel', 'origine': 'livre'} for v in _livre()]
    if desk is not None:
        try:
            from .openwebui_qualif56121 import catalogue_retenu
            connues = {v['version'] for v in out}
            out += [v for v in catalogue_retenu(desk) if v['version'] not in connues]
        except Exception:   # noqa: BLE001 — catalogue signé illisible : le catalogue livré seul
            pass
    return sorted(out, key=lambda v: _vt(v['version']))


def _vt(v):
    return tuple(int(x) for x in str(v).split('.')) if VERSION_RX.fullmatch(str(v or '')) else (0, 0, 0)


def lire_etat(desk):
    """État écrit par le lanceur root ; absent : ``{}`` ; illisible : ``Stop('etat_illisible')`` (message neutre)."""
    p = dossier(desk) / 'etat.json'
    if not os.path.lexists(p):
        return {}
    try:
        if p.is_symlink() or p.stat().st_size > 200_000:
            raise ValueError
        data = json.loads(p.read_text(encoding='utf-8'))
        if not isinstance(data, dict):
            raise ValueError
    except (OSError, ValueError):
        raise Stop('etat_illisible') from None
    return data


def _reglages_du_formulaire(data):
    """Réglages envoyés à plat par le formulaire (champs vides ignorés, mémoire en mégaoctets convertie) ; validés par la liste du lanceur root."""
    racine = _racine_module()
    brut = data.get('reglages') if isinstance(data.get('reglages'), dict) else {k: v for k, v in data.items() if k in racine.REGLAGES_ENV}
    propre = {}
    for k, v in brut.items():
        if isinstance(v, str):
            v = v.strip()
            if not v:
                continue
            if k == 'MEMOIRE_MO' and re.fullmatch(r'\d{1,6}', v):
                v = int(v)
        propre[k] = v
    inconnus = [k for k in (data.get('reglages') or {}) if k not in racine.REGLAGES_ENV] if isinstance(data.get('reglages'), dict) else []
    if inconnus:
        raise Stop('reglage_inconnu')
    try:
        return racine.valider_reglages(propre)
    except racine.Refus as ex:
        raise Stop(str(ex)) from None


def demander(desk, qui, data):
    """Dépose UNE demande pour le lanceur root (contrôles faits ici aussi, avant tout dépôt)."""
    from .openwebui_comptes56113 import une_fois
    action = data.get('action')
    if action not in ACTIONS:
        raise Stop('action_inconnue')
    demande = {'action': action}
    etat = lire_etat(desk)
    if action == 'mettre_a_jour':
        version = str(data.get('version') or '').strip()
        if not VERSION_RX.fullmatch(version):
            raise Stop('version_invalide')
        if _vt(version) <= _vt(etat.get('version')):
            raise Stop('version_plus_ancienne_ou_identique')
        essayee = any(v['version'] == version and v.get('essai') == 'reel' for v in catalogue(desk))   # 5.6.121 : « au banc » = à confirmer
        confirmation = data.get('confirmation_non_essayee') is True or str(data.get('confirmation_non_essayee') or '') in ('1', 'true', 'on')
        if not essayee and not confirmation:
            raise Stop('confirmation_requise')
        demande.update(version=version, confirmation_non_essayee=bool(confirmation and not essayee))
    if action == 'revenir' and not etat.get('precedente'):
        raise Stop('aucune_version_precedente')
    if action == 'appliquer_reglages':
        demande['reglages'] = _reglages_du_formulaire(data)
    d = dossier(desk)

    def faire():
        if not d.is_dir() or d.is_symlink():
            raise Stop('pilotage_non_installe')
        if os.path.lexists(d / 'demande.json'):
            raise Stop('demande_en_cours')
        ident = secrets.token_hex(8)
        contenu = dict(demande, id=ident, par=str(qui[0])[:120], at=desk.now())
        tmp = d / ('.demande-%s.json' % ident)
        fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640)
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(contenu, ensure_ascii=False))
        os.replace(str(tmp), str(d / 'demande.json'))
        desk.audit('openwebui56113_maj_demande', {'action': action, 'version': demande.get('version', ''), 'par': str(qui[0])[:120]})
        message = {'mettre_a_jour': 'Mise à jour demandée : le service système l’applique (plusieurs minutes). ' + COUPURE,
                   'revenir': 'Retour à la version précédente demandé. ' + COUPURE, 'redemarrer': 'Redémarrage demandé. ' + COUPURE,
                   'appliquer_reglages': 'Réglages demandés. ' + COUPURE, 'verifier': 'Vérification demandée.'}[action]
        return {'demande': ident, 'action': action, 'message': message}
    return une_fois(desk, qui[0], data.get('cle'), 'openwebui56113_maj', demande, faire)


def allowed(role, method, reste):
    return role == 'administrateur' and ROUTES.get(str(reste or '').split('?', 1)[0]) == method


def api(env, desk, auth, reste, method, qui):
    from .openwebui_comptes56113 import MESSAGES as M2, STATUTS as S2, _json
    from . import openwebui_qualif56121 as Q
    messages, statuts = {**M2, **Q.MESSAGES, **MESSAGES}, {**S2, **Q.STATUTS, **STATUTS}
    reste = str(reste or '').split('?', 1)[0].strip('/')
    if ROUTES.get(reste) != method:
        return _json({'error': 'introuvable', 'message': messages['introuvable']}, '404 Not Found')
    if qui[1] != 'administrateur':
        return _json({'error': 'role_insuffisant', 'message': messages['role_insuffisant']}, statuts['role_insuffisant'])
    try:
        if method == 'GET':
            return _json({'etat': lire_etat(desk), 'catalogue': catalogue(desk), 'veille': Q.etat(desk), 'veille_active': Q.veille_active(desk)})
        if int(env.get('CONTENT_LENGTH') or 0) > 20_000:
            raise Stop('requete_trop_longue')
        from .web440 import check_post
        data = check_post(env, auth) or {}
        if reste == 'maj/veille':
            return _json(Q.regler(desk, qui, data))
        if reste == 'maj/verifier-versions':
            return _json(Q.verifier_maintenant(desk, qui, data))
        return _json(demander(desk, qui, data))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return _json({'error': code, 'message': messages.get(code, code.replace('_', ' '))}, statuts.get(code, '400 Bad Request'))


# ------------------------------------------------------------------------------------------------ carte des Paramètres
def _formulaire(action, contenu, bouton, confirmation=''):
    return ('<form class="m5-form cv113-maj" data-api="m56113/openwebui/maj/demander" data-reload' +
            ((' data-confirm="' + e(confirmation, quote=True) + '"') if confirmation else '') + '>'
            '<input type="hidden" name="cle" value="' + e(secrets.token_urlsafe(18), quote=True) + '">'
            '<input type="hidden" name="action" value="' + e(action, quote=True) + '">' + contenu +
            '<button class="ax-btn ghost" type="submit">' + e(bouton) + '</button></form>')


def carte_html(desk):
    """Version, dernière action, mise à jour, retour, redémarrage et réglages (lecture de ``etat.json`` seulement : aucun appel réseau)."""
    if not dossier(desk).is_dir():
        return ('<div class="cv113-maj-carte"><h4>Version d’Open WebUI</h4><p class="cv112-aide">' + e(MESSAGES['pilotage_non_installe']) + '</p></div>')
    try:
        etat = lire_etat(desk)
    except Stop:
        return '<div class="cv113-maj-carte"><h4>Version d’Open WebUI</h4><p class="cv112-aide">' + e(MESSAGES['etat_illisible']) + '</p></div>'
    actuelle = str(etat.get('version') or '')
    corps = '<p><span>Version installée :</span> <code>' + e(actuelle or '—') + '</code></p>'
    derniere = etat.get('derniere_action') if isinstance(etat.get('derniere_action'), dict) else None
    if derniere and derniere.get('action'):
        corps += ('<p class="cv112-aide"><span>Dernière action :</span> <code>' + e(str(derniere.get('action'))) + '</code> <code>' +
                  e(str(derniere.get('etat') or '')) + '</code>' + ((' <code>' + e(str(derniere.get('motif'))) + '</code>') if derniere.get('motif') else '') +
                  '</p>')
        if derniere.get('etapes'):
            corps += '<ul class="cv113-maj-etapes">' + ''.join('<li>' + e(str(x)) + '</li>' for x in list(derniere['etapes'])[-8:]) + '</ul>'
    if os.path.lexists(dossier(desk) / 'demande.json'):
        corps += '<p class="cv112-aide" role="status">' + e(MESSAGES['demande_en_cours']) + '</p>'
    tout = catalogue(desk)
    proposees = [v for v in tout if _vt(v['version']) > _vt(actuelle)]
    for v in proposees:
        if v.get('essai') == 'banc':   # 5.6.121 (lot OW2) : essayée au banc seulement : avertissement à cocher, comme une version non essayée
            corps += _formulaire('mettre_a_jour', '<input type="hidden" name="version" value="' + e(v['version'], quote=True) + '"><span>Version ' +
                                 e(v['version']) + '</span> <small>essayée au banc avec AxiorHub ' + e(v['essayee_avec']) + ' ; essai réel à faire '
                                 'sur un serveur d’essai avant celui du cabinet</small> <label><input type="checkbox" name="confirmation_non_essayee"> '
                                 '<span>J’ai lu l’avertissement et je confirme</span></label> ', 'Mettre à jour', 'Mettre à jour Open WebUI ? ' + COUPURE)
            continue
        corps += _formulaire('mettre_a_jour', '<input type="hidden" name="version" value="' + e(v['version'], quote=True) + '"><span>Version ' +
                             e(v['version']) + '</span> <small>essayée avec AxiorHub ' + e(v['essayee_avec']) + '</small> ',
                             'Mettre à jour', 'Mettre à jour Open WebUI ? ' + COUPURE)
    corps += ('<details class="cv113-maj-non-essayee"><summary>Version plus récente non essayée</summary><p class="cv112-aide">' + e(AVERTISSEMENT) +
              '</p>' + _formulaire('mettre_a_jour', '<label><span>Numéro de version officielle</span> <input name="version" maxlength="11" '
                                   'pattern="[0-9]{1,3}\\.[0-9]{1,3}\\.[0-9]{1,3}" required autocomplete="off"></label><label><input type="checkbox" '
                                   'name="confirmation_non_essayee"> <span>J’ai lu l’avertissement et je confirme</span></label>',
                                   'Mettre à jour vers cette version', COUPURE) + '</details>')
    if etat.get('precedente'):
        corps += _formulaire('revenir', '<span>Version précédente :</span> <code>' + e(str(etat['precedente'])) + '</code> ',
                             'Revenir à la version précédente', 'Revenir à la version précédente ? Les données écrites dans Open WebUI depuis la '
                             'mise à jour seront perdues. ' + COUPURE)
    corps += _formulaire('redemarrer', '', 'Redémarrer Open WebUI', COUPURE) + _formulaire('verifier', '', 'Vérifier')
    r = etat.get('reglages') if isinstance(etat.get('reglages'), dict) else {}
    coche = lambda k: ' checked' if r.get(k, k == 'ENABLE_ADMIN_CHAT_ACCESS') is True else ''
    locales = ''.join('<option value="%s"%s>%s</option>' % (x, ' selected' if r.get('DEFAULT_LOCALE', 'fr-FR') == x else '', x)
                      for x in ('fr-FR', 'en-US', 'en-GB', 'de-DE', 'es-ES', 'it-IT'))
    champs = ('<label><span>Adresse publique (https://…)</span> <input name="WEBUI_URL" maxlength="200" value="' + e(str(r.get('WEBUI_URL') or ''), quote=True) +
              '" autocomplete="off"></label><label><span>Langue par défaut</span> <select name="DEFAULT_LOCALE">' + locales + '</select></label>'
              '<label><input type="checkbox" name="ENABLE_ADMIN_CHAT_ACCESS"' + coche('ENABLE_ADMIN_CHAT_ACCESS') +
              '> <span>Les administrateurs lisent les conversations de tous</span></label><label><input type="checkbox" name="ENABLE_ADMIN_EXPORT"' +
              coche('ENABLE_ADMIN_EXPORT') + '> <span>Export par les administrateurs</span></label><label><input type="checkbox" name="OFFLINE_MODE"' +
              coche('OFFLINE_MODE') + '> <span>Mode hors ligne</span></label><label><span>Fuseau horaire</span> <input name="TZ" maxlength="40" value="' +
              e(str(r.get('TZ') or juridiction56120.fuseau(desk)), quote=True) + '" autocomplete="off"></label><label><span>Mémoire maximale du conteneur (Mo)</span> '
              '<input name="MEMOIRE_MO" inputmode="numeric" maxlength="6" value="' + e(str(etat.get('memoire_mo') or ''), quote=True) + '"></label>'
              '<label><input type="checkbox" name="REGENERER_SECRET"> <span>Régénérer la clé de session (déconnecte tout le monde)</span></label>')
    corps += ('<details class="cv113-maj-reglages"><summary>Réglages par l’environnement</summary><p class="cv112-aide">' + e(COUPURE) + '</p>' +
              _formulaire('appliquer_reglages', champs, 'Appliquer les réglages', COUPURE) + '</details>')
    try:   # 5.6.121 (lot OW) : veille des versions, catalogue signé, retour automatique, fonctions éteintes
        from .openwebui_qualif56121 import carte_html as carte121
        corps += carte121(desk, etat, tout)
    except Exception:   # noqa: BLE001 — la carte reste affichée sans cette partie
        pass
    return '<div class="cv113-maj-carte"><h4>Version d’Open WebUI</h4>' + corps + '</div>'

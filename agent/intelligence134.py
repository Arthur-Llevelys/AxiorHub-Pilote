"""5.6.134 (J134-05, 14 et 15) : Paramètres › IA › « Intelligence juridique et performances ».

Quatre modes, dits par ce qu'ils changent pour l'avocat : temps d'attente et contrôle. Le modèle, la fenêtre et la réserve de réflexion sont repliés sous « Avancé ».
L'IA de contrôle distincte est une option (décision du 25 décembre 2026) ; c'est celle du rôle « Contrôle » du tableau des modèles, rien n'est choisi en double."""
from html import escape as e
import json

from . import modeles134 as M
from .common import Stop

PREFIXE = 'm56134/intelligence/'
ROLES_LECTURE = ('administrateur', 'avocat')
TEXTES = {'auto': ('Le réglage essayé pour votre IA.', True),
          'rapide': ('Un premier jet, sans contrôle point par point. Environ 2 minutes.', False),
          'equilibre': ('Réflexion plus courte, puis contrôle.', True),
          'fiable': ('Réflexion longue, contrôle et corrections.', True)}
MESSAGES = {'introuvable': 'Page introuvable.', 'mode_invalide': 'Choisissez un des quatre modes.', 'plafond_invalide': 'Dépense maximale : un nombre entre 0,01 et 200, ou rien.', 'travaux_invalide': 'Choisissez l’IA des travaux complets dans la liste.', 'role_insuffisant': 'Seul l’administrateur règle l’IA.',
            'origine_ou_csrf_refuse': 'Requête refusée : rechargez la page.'}


def _route(desk, fonction):
    from .model import routed_config
    from .moteur56118 import est_local
    try:
        cfg = routed_config(desk.c, fonction)
        return {'modele': str(cfg.get('model') or ''), 'local': est_local(cfg), 'cfg': cfg}
    except Exception:   # noqa: BLE001 — aucune IA réglée : l'écran le dit
        return {'modele': '', 'local': False, 'cfg': {}}


def second(desk):
    """(modèle de contrôle, phrase d'état) : ce qui se passera vraiment à la prochaine demande."""
    from .approfondi133 import meme_modele
    ici, autre = _route(desk, 'assistant'), _route(desk, 'control')
    if not autre['modele'] or meme_modele(autre['modele'], ici['modele']):
        return '', 'Le rôle « Contrôle » utilise la même IA que la rédaction. Choisissez-en une autre dans le tableau des modèles pour que cette option serve.'
    if not autre['local']:
        return '', 'L’IA du rôle « Contrôle » est un service externe. Seule une IA locale peut relire ici.'
    return autre['modele'], 'Relecture par %s. Un grand modèle à la fois en mémoire : comptez une à deux minutes de plus pour chaque changement.' % autre['modele']


def section_html(desk, prefix, role):
    if role not in ROLES_LECTURE:
        return ''
    from .approfondi133 import fenetre
    from . import ia_travaux134 as T
    from .ecran_alre134 import menu
    choisi, ici, regle = M.mode(desk), _route(desk, 'assistant'), role == 'administrateur'
    travail = T.config(desk, 'assistant', ici['cfg']) if ici['cfg'] else {}
    redige = str(travail.get('model') or ici['modele'])
    plans = {m: M.plan(redige, fenetre(travail or ici['cfg']), m) for m in M.MODES}
    p, fige = plans[choisi], '' if regle else ' disabled'
    choix = ''.join('<p><label><input type="radio" name="mode" value="%s"%s%s> <strong>%s</strong></label><br><span class="ax-muted">%s%s</span></p>' % (
        m, ' checked' if m == choisi else '', fige, e(nom), e(TEXTES[m][0]), '' if m == 'rapide' else ' Environ %d minutes avec votre IA.' % T.minutes(travail, plans[m]['minutes'])) for m, nom in M.MODES.items())
    autre, etat = second(desk)
    methode = {'reflexion': 'une rédaction longuement réfléchie, puis relevé des points attendus, contrôle et corrections', 'etapes': 'analyse, relevé, premier jet, rédaction, contrôle et corrections',
               'directe': 'un premier jet'}[p['methode']]
    avance = ('<details><summary>Avancé</summary><ul><li>IA qui rédige : <span translate="no">%s</span></li><li>Fenêtre de lecture : %d jetons</li><li>Place gardée pour réfléchir : %s</li>'
              '<li>Méthode : %s</li></ul>%s</details>') % (
        e(redige or 'aucune'), fenetre(travail or ici['cfg']), '%d jetons' % p['reserve'] if p['reserve'] else 'aucune', methode,
        '<p class="ax-muted">Votre IA réfléchirait mieux avec une fenêtre d’au moins %d jetons.</p>' % M.FENETRE_CONSEILLEE if p.get('etroit') else '')
    corps = ('<form data-i134 data-api="%s/api440/%sregler"><fieldset><legend class="ax-sr-only">Mode de travail</legend>%s</fieldset>'
             '<p><label for="i134-travaux">IA des travaux complets et des dossiers</label><br><select id="i134-travaux" name="travaux"%s>%s</select><br><span class="ax-muted">%s</span></p>'
             '<p><label><input type="checkbox" name="second" value="on"%s%s> Faire contrôler par une autre IA locale</label><br><span class="ax-muted">%s</span></p>%s%s%s</form>') % (
        e(prefix, quote=True), PREFIXE, choix, fige, ''.join('<option value="%s"%s>%s</option>' % (k, ' selected' if k == T.choix(desk) else '', e(v)) for k, v in T.CHOIX.items()), e(T.etat(desk, ici, travail)), ' checked' if desk.settings(M.SECOND, False) else '', fige, e(etat), _externe(desk, fige), avance,
        '<p><button type="submit" class="ax-btn">Enregistrer</button> <span role="status" data-i134-statut></span></p>' if regle else '')
    if not ici['local']:
        corps = '<p class="ax-muted">%s</p>' % ('L’assistant utilise en ce moment un service externe : un travail complet n’y part que si la dépense maximale est fixée ci-dessous.' if ici['modele']
                                                 else 'L’assistant n’utilise en ce moment aucune IA.') + corps
    return ('<section class="ax-card" id="intelligence134"><h2>Intelligence juridique et performances</h2>'
            '%s<p>Pour les travaux complets demandés dans un dossier : actes, notes, chronologies, analyses.</p>%s</section>'
            '<script defer src="%s/static/v56134-intelligence.js"></script><link rel="stylesheet" href="%s/static/v56134-alre.css">') % (menu(prefix, 'Intelligence juridique'), corps, e(prefix, quote=True), e(prefix, quote=True))


def _externe(desk, fige):
    from .externe135 import MAXIMUM, plafond
    v = plafond(desk)
    return ('<p><label for="i134-plafond">Travaux complets avec une IA externe : dépense maximale par travail (dollars)</label><br><input id="i134-plafond" name="plafond" type="text" inputmode="decimal" size="8" value="%s"%s><br>'
            '<span class="ax-muted">Vide : aucun travail complet ne part vers une IA externe payante. Avec un montant (%d au plus), le coût est annoncé avant de commencer et vérifié avant chaque envoi. '
            'Vos notes confidentielles restent au cabinet : une IA locale les trie d’abord.</span></p>') % ('' if v is None else ('%.2f' % v).replace('.', ','), fige, MAXIMUM)


def regler(desk, role, data):
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    if data.get('mode') not in M.MODES:
        raise Stop('mode_invalide')
    from .ia_travaux134 import CHOIX, REGLAGE
    travaux = data.get('travaux') or 'auto'
    if travaux not in CHOIX:
        raise Stop('travaux_invalide')
    from . import externe135 as E
    limite = E.lire_plafond(data['plafond']) if 'plafond' in data else E.plafond(desk)
    desk.setting(M.REGLAGE, data['mode'])
    desk.setting(E.PLAFOND, limite)
    desk.setting(REGLAGE, travaux)
    desk.setting(M.SECOND, data.get('second') == 'on')
    desk.audit('intelligence134_reglee', {'mode': data['mode'], 'second': data.get('second') == 'on', 'travaux': travaux, 'plafond_externe': limite})


def allowed(role, method, api):
    return method == 'POST' and str(api or '').split('?', 1)[0] == PREFIXE + 'regler' and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor

    def rendre(valeur, statut='200 OK'):
        return {'status': statut, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
    try:
        role = actor(env)[1]
        if not allowed(role, method, name):
            raise Stop('introuvable')
        from .web440 import check_post
        regler(desk, role, check_post(env, auth))
        return rendre({'ok': True, 'message': 'Réglages enregistrés.'})
    except Stop as ex:
        code = str(ex).split(':')[0]
        return rendre({'error': code, 'message': MESSAGES.get(code) or code}, {'introuvable': '404 Not Found', 'role_insuffisant': '403 Forbidden',
                                                                              'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '400 Bad Request'))

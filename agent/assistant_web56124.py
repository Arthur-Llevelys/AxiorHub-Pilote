"""5.6.124 (lots 1 et 2) : cartes personnelles de Paramètres › Voix — « M'appeler » (appels de l'assistant vers l'avocat) et « Pilotage de
l'ordinateur » (réglage par personne, arrêt d'urgence du cabinet) — et routes ``/api440/m56124/…``.

Chacun règle SES appels et SON pilotage ; l'arrêt d'urgence s'enclenche par tous, se lève par un administrateur. Le numéro et le code ne
sont jamais renvoyés (masqués) ; aucun appel réseau au rendu.
"""
from html import escape as e
import json

from .common import Stop
from . import appels_avocat56124 as A, pilotage56124 as PI

PREFIXE = 'm56124/'
ROUTES = ('appels/enregistrer', 'appels/journal', 'pilotage/regler', 'pilotage/ouvrir', 'pilotage/arret', 'pilotage/lever')
LECTURES = ('appels/journal',)


def allowed(role, method, api):
    route = str(api or '')[len(PREFIXE):].split('?', 1)[0]
    if route not in ROUTES or role not in ('administrateur', 'avocat', 'assistant'):
        return False
    return method == ('GET' if route in LECTURES else 'POST')


def message(code):
    return A.MESSAGES.get(code) or PI.MESSAGES.get(code) or code


def _case(nom, libelle, coche):
    return '<label class="a124-case"><input type="checkbox" name="%s"%s> %s</label>' % (nom, ' checked' if coche else '', e(libelle))


def appels_html(desk, owner):
    v = A.vue(desk, owner)
    jours = ''.join('<label class="a124-jour"><input type="checkbox" name="jours" value="%d"%s> %s</label>' % (
        i, ' checked' if i in v['jours'] else '', e(j[:3])) for i, j in enumerate(A.JOURS))
    canal = ('' if v['canal'] else '<p class="ax-alert" role="status">%s</p>' % e(A.MESSAGES['appels124_canal_absent']))
    return ('<section class="ax-card" id="appels124"><h2>M’appeler</h2>'
            '<p class="ax-muted">L’assistant peut vous appeler quand une mission attend votre décision, et chaque matin pour le briefing. '
            'Rien du dossier n’est dit avant votre code tapé au clavier ; une messagerie n’entend qu’une phrase neutre ; aucun nom de client '
            'n’est prononcé. Au téléphone : écouter, être rappelé, « je m’en occupe dans l’application ». Jamais d’envoi, de dépôt, de paiement '
            'ni de signature par téléphone. La transcription est gardée, jamais l’audio.</p>%(canal)s'
            '<form data-a124-form="appels/enregistrer" class="a124-form">'
            '%(decision)s%(briefing)s'
            '<div class="a124-ligne"><label>Heure du briefing <input name="heure" type="time" value="%(heure)s"></label> %(jours)s</div>'
            '<div class="a124-ligne"><label>Silence de <input name="silence_debut" type="time" value="%(sd)s"></label> '
            '<label>à <input name="silence_fin" type="time" value="%(sf)s"></label> '
            '<label>Appels par jour au plus <input name="plafond_jour" type="number" min="1" max="%(pmax)d" value="%(plafond)d"></label> '
            '<label>Minutes entre deux appels <input name="delai_min" type="number" min="1" max="1440" value="%(delai)d"></label></div>'
            '<div class="a124-ligne"><label>Numéro où vous joindre <input name="numero" type="tel" autocomplete="off" placeholder="%(num_ph)s"></label> '
            '<label>Code personnel (4 à 8 chiffres) <input name="code" type="password" inputmode="numeric" autocomplete="new-password" '
            'placeholder="%(code_ph)s"></label></div>'
            '<button class="ax-btn" type="submit">Enregistrer</button> <span class="ax-muted" data-a124-etat aria-live="polite"></span></form></section>') % {
        'canal': canal, 'decision': _case('decision', 'M’appeler si une mission attend ma décision', v['decision']),
        'briefing': _case('briefing', 'Briefing du matin par téléphone', v['briefing']), 'heure': e(v['heure'], quote=True), 'jours': jours,
        'sd': e(v['silence_debut'], quote=True), 'sf': e(v['silence_fin'], quote=True), 'pmax': A.PLAFOND_MAX, 'plafond': int(v['plafond_jour']),
        'delai': int(v['delai_min']), 'num_ph': e(('Enregistré : ' + v['numero']) if v['numero'] else '+33…', quote=True),
        'code_ph': e('Déjà choisi (laisser vide pour le garder)' if v['code'] else 'À choisir', quote=True)}


def pilotage_html(desk, owner, role):
    v = PI.vue(desk, owner)
    arret = ('<p class="ax-alert" role="status">Arrêt d’urgence en cours pour tout le cabinet.%s</p>' % (
        ' <button type="button" class="ax-btn" data-a124-action="pilotage/lever">Lever l’arrêt d’urgence</button>' if role == 'administrateur' else
        ' Un administrateur doit le lever.') if v['arret'] else '')
    return ('<section class="ax-card" id="pilotage124"><h2>Pilotage de l’ordinateur</h2>'
            '<p class="ax-muted">L’assistant peut agir sur une fenêtre de cet ordinateur, une cible à la fois, un geste à la fois, chaque geste '
            'confirmé dans une petite fenêtre. Jamais d’envoi, de paiement, de signature, de dépôt ni de suppression ; jamais de mot de passe. '
            'Échap ou ARRÊTER à tout moment ; l’arrêt d’urgence coupe le pilotage pour tout le cabinet. %s</p>%s'
            '<form data-a124-form="pilotage/regler" class="a124-form">%s <button class="ax-btn ghost" type="submit">Enregistrer</button></form>'
            '<p><button type="button" class="ax-btn" data-a124-action="pilotage/ouvrir"%s>Ouvrir le panneau de pilotage</button> '
            '<button type="button" class="ax-btn" style="background:#a02228;color:#fff" data-a124-action="pilotage/arret">Arrêt d’urgence</button> '
            '<span class="ax-muted" data-a124-etat aria-live="polite"></span></p></section>') % (
        e(v['essais']), arret, _case('actif', 'Autoriser l’assistant à piloter mon ordinateur', v['actif']),
        '' if v['actif'] and not v['arret'] else ' disabled')


def section_html(desk, prefix, owner, role):
    return appels_html(desk, owner) + pilotage_html(desk, owner, role) + \
        '<script defer src="%s"></script>' % e(prefix + '/static/v56124-assistant.js', quote=True)


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    from .web440 import check_post

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0]
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant')
        if route == 'appels/journal':
            return out({'appels': A.journal(desk, owner)})
        data = check_post(env, auth)
        if route == 'appels/enregistrer':
            v = A.enregistrer(desk, owner, {**data, 'decision': data.get('decision') in (True, 'on'), 'briefing': data.get('briefing') in (True, 'on')})
            return out({**v, 'message': 'Réglages enregistrés.'})
        if route == 'pilotage/regler':
            return out({**PI.regler(desk, owner, data.get('actif') in (True, 'on')), 'message': 'Réglage enregistré.'})
        if route == 'pilotage/arret':
            return out(PI.arret_urgence(desk, owner))
        if route == 'pilotage/lever':
            return out(PI.lever_arret(desk, owner, role))
        from .poste56109 import _poste_local
        return out(PI.ouvrir(desk, owner, role, _poste_local(auth, desk)))
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code)},
                   {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '422 Unprocessable Entity'))

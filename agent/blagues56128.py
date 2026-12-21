"""5.6.128 (P15, décision D6) : page cachée « Détente » — blagues d'avocats et blagues juridiques par l'IA, lues à voix haute.

Accès discret : un lien au bas de « À propos » (page ``/detente``), jamais dans le menu. Curseur d'humour irrévérencieux de 0 (« amibe,
premier degré ») à 10 (« Docteur Victor von Doom ») ; **les garde-fous sont les mêmes à tous les crans** : aucune personne réelle nommée
(magistrat, confrère, client, personnalité), rien d'injurieux, de diffamatoire ou de discriminatoire au sens de la loi, rien de sexuel,
aucune donnée de dossier envoyée. IA locale par défaut ; « IA du cabinet » suit le routage habituel (pseudonymisation comprise). Le code
écarte une blague qui reprendrait le nom d'une partie d'un dossier du cabinet. Lecture par la voix de l'assistant (``window.axiorhubVoix``).
"""
import json
import re

from .common import Stop, fold

PAGE = '/detente'
PREFIXE = 'm56128/blagues/'
CRANS = {0: 'amibe : premier degré absolu, jeu de mots tendre, aucune pique', 1: 'très sage, humour de discours de fin d’année',
         2: 'gentiment taquin', 3: 'malicieux', 4: 'pince-sans-rire', 5: 'ironique, sur les travers de la profession',
         6: 'mordant sur la procédure et les délais', 7: 'sarcastique, humour de salle des pas perdus', 8: 'féroce sur le système judiciaire en général',
         9: 'humour noir maîtrisé, cynisme assumé', 10: 'Docteur Victor von Doom : mégalomane, théâtral, humour noir et grandiloquent'}
THEMES = {'profession': 'la profession d’avocat', 'procedure': 'la procédure et les délais', 'justice': 'la justice et les tribunaux en général',
          'clients': 'les clients en général (jamais un client réel)', 'honoraires': 'les honoraires et la facturation', 'droit': 'le droit lui-même'}
GARDE_FOUS = ('Règles absolues, à tous les crans : aucune personne réelle nommée ni reconnaissable (magistrat, avocat, client, personnalité) ; '
              'rien d’injurieux, de diffamatoire, de discriminatoire (origine, sexe, religion, handicap, orientation, âge…) ni de sexuel ; aucune '
              'information de dossier. L’irrévérence vise les institutions, la procédure, les travers de la profession et les situations, jamais '
              'une personne. Personnages fictifs seulement (« un avocat », « Maître Dupont-Fictif »).')


def systeme(cran, theme):
    return ('Tu écris UNE blague d’avocat ou blague juridique, en français, de deux à six phrases, sur %s. Ton : %s (cran %d sur 10). %s '
            'Réponds par la blague seule, sans titre ni explication.' % (THEMES.get(theme, THEMES['profession']), CRANS[cran], cran, GARDE_FOUS))


def _noms_des_dossiers(desk):
    """Mots propres (4 lettres et plus) des intitulés des dossiers : une blague qui en reprend un est écartée."""
    from .common import load_matters
    noms = set()
    try:
        for m in load_matters(desk.c, unfiltered=True):
            for mot in re.findall(r"[A-ZÀ-Ý][A-ZÀ-Ý'-]{3,}", str(m.get('label') or m.get('libelle') or m.get('name') or '')):
                noms.add(fold(mot))
    except Exception:   # noqa: BLE001 — registre illisible : aucun nom connu, la blague passe par les seuls garde-fous du modèle
        pass
    return noms - {'DOSSIER', 'AFFAIRE', 'CONTRE', 'SOCIETE', 'CABINET'}


def generer(desk, cran, theme='profession', ia='locale', appel=None):
    from . import chaine5689
    try:
        cran = max(0, min(10, int(cran)))
    except (TypeError, ValueError):
        cran = 3
    theme = theme if theme in THEMES else 'profession'
    messages = [{'role': 'system', 'content': systeme(cran, theme)}, {'role': 'user', 'content': 'Une blague, s’il te plaît.'}]
    nom_ia = ''
    if appel is None:
        modele = None
        if ia == 'locale':
            from .model import modele_local_seul
            with modele_local_seul():
                modele = chaine5689.modele_pour(desk, '', 'assistant')
            if not chaine5689.destination(modele)[1]:
                raise Stop('modele_local_requis')
        nom_ia = str((getattr(modele, 'cfg', None) or {}).get('model') or ('IA locale' if ia == 'locale' else 'IA du cabinet'))

        def appel(msgs):
            return chaine5689.appeler_texte(desk, 'blague56128', msgs, '', modele=modele, purpose='assistant', max_tokens=300, labels=())
    texte = re.sub(r'\s+\n', '\n', str(appel(messages) or '')).strip()[:1500]
    if not texte:
        raise Stop('blague_vide')
    connus = _noms_des_dossiers(desk)
    if connus and any(fold(m) in connus for m in re.findall(r"[A-Za-zÀ-ÿ'-]{4,}", texte)):
        raise Stop('blague_ecartee')
    desk.audit('blague56128', {'cran': cran, 'theme': theme, 'ia': ia})              # jamais le texte de la blague
    return {'blague': texte, 'cran': cran, 'theme': theme, 'ia': nom_ia or ia}


def page(desk, prefix, shell, csrf):
    from html import escape as e
    options = ''.join('<option value="%s">%s</option>' % (k, e(v)) for k, v in THEMES.items())
    body = ('<div class="s550 bl128"><h1>Détente</h1><p class="ax-muted">Une blague d’avocat écrite par l’IA, pour souffler entre deux conclusions. '
            'Aucune donnée de dossier n’est envoyée ; aucune personne réelle n’est visée, quel que soit le cran.</p>'
            '<section class="ax-card"><label>Irrévérence : <strong data-bl128-libelle>%s</strong><input type="range" min="0" max="10" value="3" '
            'data-bl128-cran aria-describedby="bl128-aide"></label><p id="bl128-aide" class="ax-muted">0 : amibe, premier degré — 10 : Docteur Victor '
            'von Doom.</p><label>Sujet <select data-bl128-theme>%s</select></label> <label>IA <select data-bl128-ia><option value="locale">IA locale (par '
            'défaut)</option><option value="cabinet">IA du cabinet</option></select></label><p><button type="button" class="ax-btn" data-bl128="generer">'
            'Une blague</button> <button type="button" class="ax-btn ghost" data-bl128="lire" disabled>Lire à voix haute</button></p>'
            '<blockquote class="bl128-texte" data-bl128-texte aria-live="polite"></blockquote><p class="ax-muted" data-bl128-statut role="status"></p>'
            '<span hidden data-bl128-crans="%s"></span></section></div>'
            '<script defer src="%s/static/v56128-blagues.js"></script>') % (
        e(CRANS[3]), options, e(json.dumps(CRANS, ensure_ascii=False), quote=True), e(prefix, quote=True))
    return shell('Détente', body, prefix, csrf, PAGE)


def lien_a_propos(prefix):
    from html import escape as e
    return '<p class="bl128-lien"><a href="%s%s" title="Une pause ?">·</a></p>' % (e(prefix, quote=True), PAGE)


MESSAGES = {'modele_local_requis': 'Aucune IA locale disponible : choisissez « IA du cabinet » ou installez l’IA locale.',
            'blague_vide': 'L’IA n’a rien proposé : réessayez.', 'blague_ecartee': 'Blague écartée : elle reprenait un nom proche d’un dossier du cabinet. Réessayez.',
            'ia_en_pause': 'L’IA est en pause : la détente aussi.'}


def statiques():
    return {'/static/v56128-blagues.js': 'text/javascript'}


def allowed(role, method, api):
    return method == 'POST' and str(api or '').split('?', 1)[0] == PREFIXE + 'generer' and role in ('administrateur', 'avocat', 'assistant')


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    owner, role = actor(env)
    try:
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        from .web440 import check_post
        d = check_post(env, auth)
        out = generer(desk, d.get('cran'), str(d.get('theme') or ''), 'cabinet' if d.get('ia') == 'cabinet' else 'locale')
        return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
    except Stop as ex:
        code = str(ex).split(':')[0]
        from .erreurs5634 import explain
        return {'status': '403 Forbidden' if code == 'role_insuffisant' else '422 Unprocessable Entity', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps({'error': code, 'message': MESSAGES.get(code) or explain(code)}, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}

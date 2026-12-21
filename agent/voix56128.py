"""5.6.128 (P12) : « Installer la voix » — dictée et synthèse vocale réglées en un bouton, puis essai guidé.

Réutilise l'existant sans le dupliquer : sonde du poste (``ia_locale56108._sonde`` : mémoire, cœurs), dictée whisper.cpp du poste
(``dictee56110`` : modèles « rapide » et « équilibre », empreintes vérifiées, réglage versionné), voix Piper (``piper56118`` : catalogue,
empreintes, travail en file) et voix qui suit l'avatar (``voix_avatar56118`` : genre de l'avatar, langue de l'interface).

- **Plan** calculé par le code : modèle de dictée selon le poste (« équilibre » à partir de 8 Go de mémoire et 4 cœurs, « rapide » sinon ;
  aucun modèle si le moteur de dictée n'existe pas sur cette installation, par exemple un serveur), voix Piper de la langue de l'interface et
  du genre de l'avatar (avatar neutre : voix féminine), éléments déjà installés écartés, taille totale annoncée.
- **Confirmation** : l'administrateur confirme la taille annoncée ; le serveur recalcule le plan et refuse si la taille a changé depuis
  l'affichage (``plan_perime``) : rien n'est téléchargé sans une confirmation qui correspond à ce qui part.
- **Essai guidé** (navigateur) : micro (autorisation du système, niveau capté), dictée d'une phrase, lecture d'une phrase ; rapport clair de
  ce qui manque (micro absent, autorisation refusée, moteur absent). Aucune donnée n'est envoyée ailleurs que sur ce serveur.
"""
import json

from .common import Stop

PREFIXE = 'm56128/voix/'
RAM_EQUILIBRE = 8
COEURS_EQUILIBRE = 4
MESSAGES = {'plan_perime': 'Le poste ou les éléments installés ont changé depuis l’affichage : relisez la taille annoncée et confirmez de nouveau.',
            'rien_a_installer': 'Tout est déjà installé : lancez l’essai guidé.',
            'role_insuffisant': 'Seul l’administrateur peut télécharger la voix.',
            'introuvable': 'Action inconnue.'}


def _mo(octets):
    return max(1, round(int(octets) / 1e6)) if octets else 0


def sonde():
    try:
        from .ia_locale56108 import _sonde
        s = _sonde()
        return {'ram': float(s.get('ram') or 0), 'coeurs': int(s.get('coeurs') or 0)}
    except Exception:   # noqa: BLE001 — poste illisible : choix prudent
        return {'ram': 0.0, 'coeurs': 0}


def _langue():
    from .i18n5631 import current
    from .voix_avatar56118 import langue_courte
    return langue_courte(current())


def _genre(desk, owner):
    try:
        from .assistant567 import profile
        from .voix_avatar56118 import genre_voulu
        g = genre_voulu(profile(desk, owner))
    except Exception:   # noqa: BLE001
        g = ''
    return g if g in ('homme', 'femme') else 'femme'


def plan(desk, owner='cabinet', poste=None):
    """{'dictee': {...}|None, 'voix': {...}|None, 'octets', 'mo', 'raisons': [...], 'empreinte'} — calculé, rien n'est écrit."""
    from . import dictee56110 as D, piper56118 as PI
    poste = poste or sonde()
    raisons = []
    dictee = None
    if D.executable() is None:
        raisons.append('Dictée sur ce poste indisponible ici (%s) : la dictée passe par le navigateur ou le service configuré.'
                       % {'serveur': 'installation serveur', 'hors_paquet': 'hors de l’application installée'}.get(D.raison_absence(desk.c), 'moteur absent'))
    else:
        ident = 'equilibre' if poste['ram'] >= RAM_EQUILIBRE and poste['coeurs'] >= COEURS_EQUILIBRE else 'rapide'
        m = D.MODELES[ident]
        deja = D.modele_installe(desk.c.get('state_dir'), ident)
        pourquoi = ('poste de %s Go de mémoire et %d cœurs' % (('%g' % round(poste['ram'], 1)) if poste['ram'] else '?', poste['coeurs'])
                    if poste['ram'] or poste['coeurs'] else 'poste non mesuré : modèle le plus léger')
        dictee = {'modele': ident, 'nom': m.get('nom') or ident, 'octets': 0 if deja else int(m['octets']), 'installe': deja, 'pourquoi': pourquoi}
    langue, genre = _langue(), _genre(desk, owner)
    cle = '%s-%s' % (langue, genre)
    voix = None
    if cle not in PI.CATALOGUE:
        cle = '%s-femme' % langue
    if cle in PI.CATALOGUE:
        v = PI.CATALOGUE[cle]
        deja = PI.installee(desk, cle)
        voix = {'cle': cle, 'nom': v['nom'], 'langue': v['langue'], 'genre': v['genre'], 'octets': 0 if deja else int(v['taille']), 'installee': deja,
                'pourquoi': 'langue de l’interface et voix de l’avatar'}
        if not PI.moteur_present():
            raisons.append('Moteur Piper absent de cette installation : la voix sera téléchargée mais la lecture passera par une autre voix '
                           '(Kokoro ou eSpeak) tant qu’il manque.')
    else:
        raisons.append('Aucune voix Piper pour cette langue : la voix du navigateur (Brindille) ou eSpeak est utilisée.')
    octets = (dictee or {}).get('octets', 0) + (voix or {}).get('octets', 0)
    empreinte = json.dumps([(dictee or {}).get('modele'), (dictee or {}).get('octets'), (voix or {}).get('cle'), (voix or {}).get('octets')])
    return {'dictee': dictee, 'voix': voix, 'octets': octets, 'mo': _mo(octets), 'raisons': raisons, 'empreinte': empreinte}


def installer(desk, owner, role, empreinte, cle):
    """POST « Installer la voix » (administrateur) : plan recalculé ; refus s'il ne correspond plus à ce qui a été confirmé ; puis les
    installations existantes (dictée : réglage versionné et idempotent ; voix : travail en file)."""
    from . import dictee56110 as D, piper56118 as PI
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    p = plan(desk, owner)
    if str(empreinte or '') != p['empreinte']:
        raise Stop('plan_perime')
    if not p['octets'] and not (p['dictee'] and not D.reglages_de(desk.c.get('state_dir')).get('moteur')):
        raise Stop('rien_a_installer')
    faits = []
    if p['dictee']:
        r = D.reglages_de(desk.c.get('state_dir'))
        langue = p['voix']['langue'] if p['voix'] and p['voix']['langue'] in D.LANGUES else 'fr'
        out = D.ecrire(desk, owner, 'installer', {'cle': str(cle or '')[:100] + '-dictee', 'version': r['version'], 'modele': p['dictee']['modele'],
                                                    'langue': langue})
        faits.append(out.get('message') or 'Dictée réglée.')
    if p['voix'] and not p['voix']['installee']:
        out = PI.demander(desk, owner, role, [p['voix']['cle']])
        faits.append(out.get('message') or 'Voix mise en file.')
    desk.audit('voix56128_installation', {'dictee': (p['dictee'] or {}).get('modele'), 'voix': (p['voix'] or {}).get('cle'), 'octets': p['octets'],
                                          'par': str(owner)[:80]})
    return {'message': ' '.join(faits) + ' Lancez ensuite l’essai guidé.', 'octets': p['octets']}


def etat(desk, owner='cabinet'):
    from . import dictee56110 as D, piper56118 as PI
    p = plan(desk, owner)
    d = D.etat(desk.c, admin=False) if p['dictee'] else {}
    t = PI.etat(desk).get('travail') or {}
    return {'plan': p, 'dictee': {'telechargement': (d or {}).get('telechargement') or {}, 'active': bool((d or {}).get('active'))},
            'voix': {'travail': {k: t.get(k) for k in ('etat', 'faites', 'erreur')}}}


def section_html(desk, prefix, role, owner='cabinet'):
    """Carte « Installer la voix » en tête de Paramètres › Voix ; l'essai guidé est proposé à tous ; le téléchargement à l'administrateur."""
    from html import escape as e
    p = plan(desk, owner)
    lignes = []
    if p['dictee']:
        d = p['dictee']
        lignes.append('<li><strong>Dictée</strong> : modèle « %s »%s — choisi pour ce %s.</li>' % (
            e(d['nom']), ' (déjà installé)' if d['installe'] else ' (%d Mo)' % _mo(d['octets']), e(d['pourquoi'])))
    if p['voix']:
        v = p['voix']
        lignes.append('<li><strong>Voix</strong> : %s (%s)%s — %s.</li>' % (
            e(v['nom']), e(v['genre']), ' (déjà installée)' if v['installee'] else ' (%d Mo)' % _mo(v['octets']), e(v['pourquoi'])))
    lignes += ['<li class="vx128-raison">%s</li>' % e(r) for r in p['raisons']]
    bouton = ''
    if role == 'administrateur' and (p['octets'] or p['dictee']):
        confirmer = ('Télécharger environ %d Mo depuis les dépôts publics des modèles (empreintes vérifiées) et régler la voix ?' % p['mo']
                     if p['octets'] else 'Régler la voix avec les éléments déjà installés ?')
        bouton = ('<form class="vx128-form" data-vx128-api="%sinstaller" data-vx128-confirmer="%s"><input type="hidden" name="empreinte" value="%s">'
                  '<button type="submit" class="ax-btn">Installer la voix%s</button><span class="vx128-statut" role="status" aria-live="polite"></span></form>') % (
            PREFIXE, e(confirmer, quote=True), e(p['empreinte'], quote=True), ' (%d Mo)' % p['mo'] if p['octets'] else '')
    elif p['octets']:
        bouton = '<p class="ax-muted">Le téléchargement est réservé à l’administrateur du cabinet.</p>'
    essai = ('<div class="vx128-essai" data-vx128-essai data-vx128-voix="%s"><h3>Essai guidé</h3><ol>'
             '<li><button type="button" class="ax-btn ghost" data-vx128="micro">Tester le micro</button> <span data-vx128-res="micro"></span></li>'
             '<li><button type="button" class="ax-btn ghost" data-vx128="dicter">Dicter une phrase</button> <span data-vx128-res="dicter"></span></li>'
             '<li><button type="button" class="ax-btn ghost" data-vx128="ecouter">Écouter une phrase</button> <span data-vx128-res="ecouter"></span></li>'
             '</ol><p class="vx128-rapport" role="status" aria-live="polite"></p></div>') % e((p['voix'] or {}).get('cle', ''), quote=True)
    return ('<section class="ax-card vx128" id="voix56128"><h2>Installer la voix</h2><p class="ax-muted">Dictée et lecture à voix haute réglées '
            'en un geste, selon ce poste, la langue de l’interface et l’avatar. Rien n’est téléchargé sans votre confirmation.</p><ul>%s</ul>%s%s'
            '</section>') % (''.join(lignes), bouton, essai)


def statiques():
    return {'/static/v56128-voix.js': 'text/javascript'}


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):].strip('/') if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD'):
        return reste == 'etat'
    return method == 'POST' and reste == 'installer' and role == 'administrateur'


def _json(data, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(data, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    acteur = actor(env)
    reste = str(name).split('?', 1)[0][len(PREFIXE):].strip('/')
    try:
        if not allowed(acteur[1], method, name):
            raise Stop('role_insuffisant' if method == 'POST' and reste == 'installer' else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _json(etat(desk, acteur[0]))
        from .web440 import check_post
        d = check_post(env, auth)
        return _json(installer(desk, acteur[0], acteur[1], d.get('empreinte'), d.get('cle')))
    except Stop as ex:
        code = str(ex).split(':')[0]
        statut = {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found', 'plan_perime': '409 Conflict',
                  'version_perimee': '409 Conflict', 'telechargement_en_cours': '409 Conflict', 'installation_voix_en_cours': '409 Conflict'}
        try:
            from .dictee56110 import message as _msg_dictee
            texte = MESSAGES.get(code) or _msg_dictee(code)
        except Exception:   # noqa: BLE001
            texte = MESSAGES.get(code) or 'Installation impossible (%s).' % code
        return _json({'error': code, 'message': texte}, statut.get(code, '422 Unprocessable Entity'))

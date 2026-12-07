"""5.6.114 (lot L2 : B3, B6, B9) : choix de l'administrateur pour l'Open WebUI du cabinet, dans Paramètres › Open WebUI.

- **Modèle de base** de « AxiorHub Avocat » choisi parmi les modèles proposés par Open WebUI (ex. qwen3.8:27b) ; vide : modèle de l'assistant
  d'AxiorHub, sinon le premier proposé (comportement de la 5.6.112).
- **« Imposer “AxiorHub Avocat” comme modèle par défaut pour tout le cabinet »** : décochée tant que l'administrateur ne la coche pas
  (AxiorHub ne remplace alors jamais un modèle par défaut déjà choisi) ; cochée, le réglage remplace ``DEFAULT_MODELS`` d'Open WebUI.
- **Outil attaché** à « AxiorHub Avocat » : « AxiorHub essentiel » (par défaut : une quinzaine de fonctions, description courte, réponses
  plus rapides) ou l'outil complet ; l'autre reste installé et peut être ajouté à une conversation.
- **Dictée d'Open WebUI** (moteur intégré faster-whisper) : taille ``base`` par défaut, ``small`` au plus sans carte graphique ; ``medium`` et
  ``large-v3-turbo`` seulement si l'administrateur déclare une carte graphique pour Open WebUI. « Tester la dictée d'Open WebUI » envoie un
  court son de test synthétique (1,5 s, aucune voix, aucune donnée du cabinet) et mesure la durée de la réponse.
- **Adresses d'AxiorHub** qui affichent Open WebUI (B9) : « Tester l'affichage » propose UNE règle ``CONTENT_SECURITY_POLICY`` qui les contient
  toutes (adresse de ce serveur, adresses vues, adresses déclarées ici — dont ``http://127.0.0.1:8769`` des postes —, adresses déjà admises
  par Open WebUI), car ``frame-ancestors`` remplace la liste entière.

Réglage ``openwebui56114:reglage`` (révision : un vieil onglet est refusé, 409) ; appliqué aussitôt dans Open WebUI avec la clé d'administrateur
gardée par AxiorHub (étapes ``essentiel``, ``modele`` et ``voix`` de ``openwebui_reglage56112``), puis à chaque synchronisation. Routes
(administrateur, CSRF, no-store) : ``/api440/m56112/conversations/reglage-openwebui`` et ``…/tester-dictee``.
"""
from html import escape as e
import io
import math
import re
import struct
import time
from urllib.parse import urlsplit
import wave

from .common import Stop

CLE = 'openwebui56114:reglage'
MODELES_VUS = 'openwebui56114:modeles_vus'
ORIGINES_VUES = 'openwebui56114:origines_vues'
TEST_DICTEE = 'openwebui56114:test_dictee'
POSTE_DEFAUT = 'http://127.0.0.1:8769'
DEFAUT = {'base': '', 'imposer': False, 'outil': 'essentiel', 'dictee': 'base', 'carte_graphique': False, 'adresses': [POSTE_DEFAUT]}
ORIGINE = re.compile(r'https?://(?:[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9\-]{0,61}[a-z0-9])?)*|\[[0-9a-f:.]+\])(?::\d{1,5})?')
MODELE = re.compile(r'[A-Za-z0-9_.:/@+\-]{1,200}')
MAX_ADRESSES = 20
DELAI_TEST = 60
LENT, TROP_LENT = 10.0, 30.0
MESSAGES = {'valeur_invalide': 'Valeur refusée pour ce réglage.',
            'modele_inconnu': 'Ce modèle n’est pas proposé par Open WebUI : choisissez-en un dans la liste.',
            'dictee_sans_carte': 'Sans carte graphique, la dictée d’Open WebUI est limitée à « small » (au-delà, plusieurs minutes par phrase) : '
                                 'cochez « carte graphique » seulement si Open WebUI en dispose réellement.',
            'adresse_invalide': 'Adresse refusée : une adresse par ligne, de la forme https://cabinet.example.test ou http://127.0.0.1:8769.',
            'conflit_de_revision': 'Les réglages ont changé depuis l’affichage de la page : rechargez-la.'}
STATUTS = {'valeur_invalide': '400 Bad Request', 'modele_inconnu': '400 Bad Request', 'dictee_sans_carte': '400 Bad Request',
           'adresse_invalide': '400 Bad Request', 'conflit_de_revision': '409 Conflict'}


# ------------------------------------------------------------------------------------------------ réglage
def normaliser(brut):
    """Réglage lu (base ou ``settings`` de root) : valeurs inattendues remplacées par celles par défaut ; jamais d'erreur."""
    from .openwebui_reglage56112 import WHISPER_AVEC_CARTE
    brut = brut if isinstance(brut, dict) else {}
    out = dict(DEFAUT, adresses=list(DEFAUT['adresses']))
    if isinstance(brut.get('base'), str) and (brut['base'] == '' or MODELE.fullmatch(brut['base'])):
        out['base'] = brut['base']
    for k in ('imposer', 'carte_graphique'):
        if type(brut.get(k)) is bool:
            out[k] = brut[k]
    if brut.get('outil') in ('essentiel', 'complet'):
        out['outil'] = brut['outil']
    if brut.get('dictee') in WHISPER_AVEC_CARTE:
        out['dictee'] = brut['dictee']
    if isinstance(brut.get('adresses'), list):
        out['adresses'] = [a for a in brut['adresses'] if isinstance(a, str) and ORIGINE.fullmatch(a)][:MAX_ADRESSES]
    out['revision'] = brut.get('revision') if type(brut.get('revision')) is int else 0
    return out


def lire(desk):
    try:
        return normaliser(desk.settings(CLE, None))
    except Exception:   # noqa: BLE001 — base illisible : réglage par défaut
        return normaliser(None)


def _origine(texte):
    texte = str(texte or '').strip().rstrip('/').lower()
    p = urlsplit(texte)
    if p.scheme not in ('http', 'https') or not p.netloc or p.path or p.query or p.fragment or p.username or p.password:
        return ''
    try:
        if p.port is not None and not 0 < p.port < 65536:
            return ''
    except ValueError:
        return ''
    return texte if ORIGINE.fullmatch(texte) else ''


def _adresses(brut):
    lignes = brut if isinstance(brut, list) else re.split(r'[\s,;]+', str(brut or ''))
    out = []
    for ligne in lignes:
        ligne = str(ligne or '').strip()
        if not ligne:
            continue
        o = _origine(ligne)
        if not o:
            raise Stop('adresse_invalide')
        if o not in out:
            out.append(o)
    if len(out) > MAX_ADRESSES:
        raise Stop('adresse_invalide')
    return out


def _booleen(v):
    if type(v) is bool:
        return v
    if v in (None, '', '0', 'false', 'off', 0):
        return False
    if v in ('1', 'true', 'on', 1):
        return True
    raise Stop('valeur_invalide')


def valider(data, modeles=None):
    """Formulaire des Paramètres → réglage (contrôle complet AVANT tout appel à Open WebUI ; le modèle est relu dans Open WebUI ensuite)."""
    from .openwebui_reglage56112 import WHISPER_AVEC_CARTE, WHISPER_SANS_CARTE
    base = str(data.get('base') or '').strip()
    if base and not MODELE.fullmatch(base):
        raise Stop('valeur_invalide')
    outil = str(data.get('outil') or 'essentiel')
    if outil not in ('essentiel', 'complet'):
        raise Stop('valeur_invalide')
    carte = _booleen(data.get('carte_graphique'))
    dictee = str(data.get('dictee') or 'base')
    if dictee not in WHISPER_AVEC_CARTE:
        raise Stop('valeur_invalide')
    if dictee not in WHISPER_SANS_CARTE and not carte:
        raise Stop('dictee_sans_carte')
    return {'base': base, 'imposer': _booleen(data.get('imposer')), 'outil': outil, 'dictee': dictee, 'carte_graphique': carte,
            'adresses': _adresses(data.get('adresses'))}


def _relie(desk):
    from .conversations56112 import adresse, cle_admin
    base = adresse(desk)
    return (base, cle_admin(desk)) if base else ('', '')


def _client(desk, delai=60):
    from .conversations56112 import client
    base, admin = _relie(desk)
    if not base:
        raise Stop('openwebui_non_configure')
    if not admin:
        raise Stop('cle_admin_absente')
    return client(base, admin, delai)


def enregistrer(desk, qui, data):
    """Enregistre le choix de l'administrateur puis l'applique aussitôt dans Open WebUI (outil essentiel, modèle, dictée) s'il est relié."""
    from .discussions56109 import revision_attendue
    from . import openwebui_reglage56112 as R
    reglage = valider(data)
    actuel = lire(desk)
    brut = data.get('revision')
    revision_attendue(actuel['revision'], int(brut) if isinstance(brut, str) and brut.isdigit() else brut)
    base, admin = _relie(desk)
    client = None
    if base and admin and reglage['base']:
        client = _client(desk)
        try:
            proposes = R.modeles_disponibles(client)
        except R.ErreurOpenWebUI as ex:
            raise Stop({'cle_admin_refusee': 'cle_refusee'}.get(str(ex), 'openwebui_injoignable')) from None
        desk.setting(MODELES_VUS, sorted(proposes)[:200])
        if reglage['base'] not in proposes:
            raise Stop('modele_inconnu')
    nouveau = dict(reglage, revision=actuel['revision'] + 1)
    desk.setting(CLE, nouveau)
    desk.audit('openwebui56114_reglage', {k: v for k, v in nouveau.items() if k != 'adresses'} | {'adresses': len(nouveau['adresses']),
                                                                                                  'auteur': qui[0]})
    out = {'revision': nouveau['revision'], 'noreload': True}
    if not (base and admin):
        out['message'] = ('Réglage enregistré. Il sera appliqué dès qu’Open WebUI sera relié à AxiorHub (sudo axiorhub-mail openwebui sur le '
                          'serveur).')
        return out
    try:
        resultats = appliquer(desk, client)
    except Stop as ex:   # réglage gardé (nouvelle révision) : reporté à la prochaine synchronisation
        out['message'] = ('Réglage enregistré, mais Open WebUI %s : il sera appliqué à la prochaine synchronisation.'
                          % ('refuse la clé d’administrateur gardée par AxiorHub' if str(ex).startswith('cle_refusee') else 'ne répond pas'))
        out['applique'] = False
        return out
    echecs = [r for r in resultats if r['etat'] == 'echec']
    out['resultats'] = resultats
    out['message'] = (('Réglage enregistré et appliqué dans Open WebUI. ' if not echecs else 'Réglage enregistré ; Open WebUI a refusé une partie. ')
                      + ' '.join(r['detail'] for r in resultats))
    return out


def appliquer(desk, client=None):
    """Étapes ``essentiel``, ``modele`` et ``voix`` du réglage d'Open WebUI, avec les entrées du service (rien d'autre n'est changé)."""
    from . import conversations56112 as CV
    from . import openwebui_reglage56112 as R
    client = client or _client(desk)
    e = CV.entrees_service(desk)
    from .openwebui_integrations56118 import garde
    garde(desk, e)   # 5.6.118 (lot M4) : aucune clé de registre ou de base juridique dans les requêtes vers Open WebUI
    try:
        resultats = R.regler(client, e, ('essentiel', 'modele', 'voix'))
    except R.ErreurOpenWebUI as ex:
        raise Stop({'cle_admin_refusee': 'cle_refusee'}.get(str(ex), 'openwebui_injoignable')) from None
    noter_modeles(desk, e)
    if e['reglage114'].get('imposer'):
        _accorder_modele_par_defaut(desk)
    return resultats


def noter_modeles(desk, entrees):
    vus = entrees.get('_modeles_vus')
    if isinstance(vus, list):
        try:
            desk.setting(MODELES_VUS, sorted(str(x) for x in vus if MODELE.fullmatch(str(x)))[:200])
        except Exception:   # noqa: BLE001 — liste du formulaire seulement
            pass


def _accorder_modele_par_defaut(desk):
    """« Imposer » l'emporte sur le « Modèle par défaut » choisi dans la liste des réglages (5.6.113) : sa valeur appliquée est alignée, pour
    que cette liste ne signale pas un écart qui n'en est pas un."""
    try:
        from . import openwebui_parametres56113 as P
        from .openwebui_reglage56112 import MODELE_ID
        etat = P.etat_enregistre(desk)
        if 'DEFAULT_MODELS' in etat['appliques'] and etat['appliques']['DEFAULT_MODELS'] != MODELE_ID:
            etat['appliques']['DEFAULT_MODELS'] = MODELE_ID
            desk.setting(P.ETAT, {'revision': etat['revision'] + 1, 'appliques': etat['appliques'], 'at': etat['at']})
    except Exception:   # noqa: BLE001
        pass


# ------------------------------------------------------------------------------------------------ dictée : test
def son_de_test(secondes=1.5, frequence=16000):
    """Court son synthétique (WAV mono 16 bits, deux notes modulées) : aucune voix, aucune donnée du cabinet."""
    n = int(secondes * frequence)
    tampon = io.BytesIO()
    with wave.open(tampon, 'wb') as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(frequence)
        w.writeframes(b''.join(struct.pack('<h', int(5000 * math.sin(2 * math.pi * (440 if i < n // 2 else 330) * i / frequence)
                                                      * (0.6 + 0.4 * math.sin(2 * math.pi * 4 * i / frequence)))) for i in range(n)))
    return tampon.getvalue()


def tester_dictee(desk, delai=DELAI_TEST, horloge=None):
    """Envoie le son de test à la dictée d'Open WebUI (``/api/v1/audio/transcriptions``, clé d'administrateur gardée) et mesure la durée ;
    rien n'est enregistré dans Open WebUI. Rend ``{statut, duree, modele, moteur, message}``."""
    from . import openwebui_reglage56112 as R
    horloge = horloge or time.monotonic
    client = _client(desk, delai)
    moteur, modele = '', ''
    try:
        statut, conf = client.appel('GET', '/api/v1/audio/config')
        if statut in (401, 403):
            raise Stop('cle_refusee')
        stt = (conf or {}).get('stt') if isinstance(conf, dict) else None
        if isinstance(stt, dict):
            moteur, modele = str(stt.get('ENGINE') or ''), str(stt.get('WHISPER_MODEL') or '')
    except R.ErreurOpenWebUI:
        pass
    nom = ('Whisper « %s » intégré à Open WebUI' % modele) if not moteur else ('moteur « %s »' % moteur)
    son = son_de_test()
    debut = horloge()
    try:
        statut, corps = client.envoyer_fichier('/api/v1/audio/transcriptions', 'axiorhub-test-dictee.wav', son, 'audio/wav')
    except R.ErreurOpenWebUI as ex:
        duree = round(horloge() - debut, 1)
        if str(ex) != 'openwebui_injoignable':
            raise Stop(str(ex)) from None
        if duree >= delai - 1:
            out = {'statut': 'trop_lent', 'duree': duree, 'message': (
                'La dictée d’Open WebUI (%s) n’a pas répondu en %d s : le modèle est sans doute en cours de téléchargement (premier usage) ou '
                'trop lourd pour ce serveur sans carte graphique. Choisissez « base » ci-dessus, enregistrez, puis relancez le test.' % (nom, delai))}
        else:
            out = {'statut': 'injoignable', 'duree': duree, 'message': 'Open WebUI ne répond pas : vérifiez qu’il est démarré, puis relancez le test.'}
        return _garder_test(desk, out, moteur, modele)
    duree = round(horloge() - debut, 1)
    if statut in (401, 403):
        raise Stop('cle_refusee')
    if statut >= 400 or not isinstance(corps, dict) or 'text' not in corps:
        detail = str((corps or {}).get('detail') or '')[:200] if isinstance(corps, dict) else ''
        out = {'statut': 'en_panne', 'duree': duree, 'message': (
            'La dictée d’Open WebUI est en panne (%s, réponse http %d%s) : le modèle n’a pas pu être chargé. Choisissez « base » (fourni avec '
            'Open WebUI) ci-dessus, enregistrez, puis relancez le test.' % (nom, statut, (' : ' + detail) if detail else ''))}
    elif duree > TROP_LENT:
        out = {'statut': 'trop_lent', 'duree': duree, 'message': (
            'La dictée d’Open WebUI répond, mais trop lentement : %s s pour 1,5 s de son (%s). Une phrase dictée attendrait plusieurs minutes : '
            'choisissez « base » ci-dessus.' % (_nombre(duree), nom))}
    elif duree > LENT:
        out = {'statut': 'lent', 'duree': duree, 'message': (
            'La dictée d’Open WebUI répond lentement : %s s pour 1,5 s de son (%s). Pour des réponses plus rapides sans carte graphique, '
            'choisissez « base ».' % (_nombre(duree), nom))}
    else:
        out = {'statut': 'ok', 'duree': duree, 'message': 'La dictée d’Open WebUI répond : %s s pour 1,5 s de son de test (%s).' % (_nombre(duree), nom)}
    return _garder_test(desk, out, moteur, modele)


def _nombre(x):
    return ('%.1f' % x).replace('.', ',')


def _garder_test(desk, out, moteur, modele):
    out.update({'moteur': moteur, 'modele': modele, 'noreload': True})
    try:
        desk.setting(TEST_DICTEE, {'at': desk.now(), 'statut': out['statut'], 'duree': out['duree'], 'modele': modele, 'moteur': moteur})
        desk.audit('openwebui56114_test_dictee', {'statut': out['statut'], 'duree': out['duree'], 'modele': modele})
    except Exception:   # noqa: BLE001 — mesure non gardée : le résultat est quand même rendu
        pass
    return out


# ------------------------------------------------------------------------------------------------ adresses d'AxiorHub (B9)
def noter_origine(desk, origine):
    """Adresse d'AxiorHub vue par le navigateur (« Tester l'affichage », ouverture d'une conversation) : gardée pour la règle unique."""
    o = _origine(origine)
    if not o:
        return
    try:
        vues = desk.settings(ORIGINES_VUES, {}) or {}
        vues = vues if isinstance(vues, dict) else {}
        if o in vues:
            return
        vues[o] = desk.now()
        if len(vues) > MAX_ADRESSES:
            vues = dict(sorted(vues.items(), key=lambda kv: str(kv[1]))[-MAX_ADRESSES:])
        desk.setting(ORIGINES_VUES, vues)
    except Exception:   # noqa: BLE001 — rien de grave : l'adresse sera revue
        pass


def adresses_axiorhub(desk, moi='', auth=None, politique=''):
    """Toutes les adresses d'AxiorHub connues, dans l'ordre : celle de cette page, celle de ce serveur (configuration), celles vues,
    celles déclarées dans les Paramètres (dont l'adresse des postes), celles déjà admises par Open WebUI (``politique`` : ses
    ``frame-ancestors`` actuels)."""
    candidats = [moi, (auth or {}).get('origin')]
    try:
        vues = desk.settings(ORIGINES_VUES, {}) or {}
        candidats += sorted(vues) if isinstance(vues, dict) else []
    except Exception:   # noqa: BLE001
        pass
    candidats += lire(desk)['adresses']
    for directive in str(politique or '').split('|'):
        candidats += directive.split()[1:]
    out = []
    for c in candidats:
        o = _origine(c)
        if o and o not in out:
            out.append(o)
    return out[:40]


def regle_csp(adresses):
    return 'CONTENT_SECURITY_POLICY="frame-ancestors \'self\' %s"' % (' '.join(adresses) if adresses else 'https://<adresse d’AxiorHub>')


# ------------------------------------------------------------------------------------------------ carte des Paramètres
def carte_html(desk, prefix):
    """Formulaire de la rubrique Paramètres › Open WebUI (administrateur) : modèle de base, défaut imposé, outil, dictée, adresses ; test de la
    dictée. Affichée sans attendre Open WebUI (liste des modèles : celle vue à la dernière synchronisation)."""
    from .conversations56112 import PREFIXE
    from .openwebui_reglage56112 import ESSENTIELLES, WHISPER_AVEC_CARTE, WHISPER_SANS_CARTE
    r = lire(desk)
    try:
        vus = [x for x in (desk.settings(MODELES_VUS, []) or []) if isinstance(x, str) and MODELE.fullmatch(x)]
    except Exception:   # noqa: BLE001
        vus = []
    base, admin = _relie(desk)
    if vus:
        options = ['<option value="">Automatique (modèle de l’assistant d’AxiorHub s’il est proposé)</option>']
        for m in sorted(set(vus) | ({r['base']} if r['base'] else set())):
            options.append('<option value="%s"%s>%s</option>' % (e(m, quote=True), ' selected' if m == r['base'] else '', e(m)))
        champ_base = '<select name="base">' + ''.join(options) + '</select>'
    else:
        champ_base = ('<input type="text" name="base" maxlength="200" value="%s" placeholder="ex. qwen3.8:27b (vide : automatique)">'
                      % e(r['base'], quote=True))
    tailles = []
    for t in WHISPER_AVEC_CARTE:
        libelle = {'tiny': 'tiny (très rapide, moins précis)', 'base': 'base (recommandé sans carte graphique, fourni avec Open WebUI)',
                   'small': 'small (plus précis, plus lent ; téléchargé au premier usage)',
                   'medium': 'medium (carte graphique nécessaire)', 'large-v3-turbo': 'large-v3-turbo (carte graphique nécessaire)'}[t]
        tailles.append('<option value="%s"%s>%s</option>' % (t, ' selected' if t == r['dictee'] else '', e(libelle)))
    try:
        test = desk.settings(TEST_DICTEE, None) or {}
    except Exception:   # noqa: BLE001
        test = {}
    dernier = ''
    if isinstance(test, dict) and test.get('at'):
        dernier = ('<p class="cv112-aide" data-cv114-dernier-test>Dernier test : %s (UTC), %s s, modèle « %s » — %s.</p>'
                   % (e(str(test['at'])[:16].replace('T', ' ')), e(_nombre(float(test.get('duree') or 0))), e(str(test.get('modele') or '?')),
                      e({'ok': 'répond', 'lent': 'lent', 'trop_lent': 'trop lent', 'en_panne': 'en panne', 'injoignable': 'injoignable'}
                        .get(str(test.get('statut')), 'inconnu'))))
    relie = bool(base and admin)
    return ('<section class="cv112-admin" id="cv114-openwebui" data-cv114-reglage><h3>Modèle, outil et dictée d’Open WebUI</h3>'
            '<p class="cv112-aide">Appliqués aussitôt dans Open WebUI' + ('' if relie else ' dès qu’il sera relié à AxiorHub') +
            ', puis à chaque synchronisation.</p>'
            '<form class="m5-form cv114-form" data-api="' + PREFIXE + 'reglage-openwebui" autocomplete="off">'
            '<input type="hidden" name="revision" value="%d">' % r['revision'] +
            '<label>Modèle de base de « AxiorHub Avocat »' + champ_base + '</label>'
            '<label class="cv114-case"><input type="checkbox" name="imposer"' + (' checked' if r['imposer'] else '') + '> Imposer « AxiorHub '
            'Avocat » comme modèle par défaut pour tout le cabinet</label>'
            '<p class="cv112-aide">Décochée, AxiorHub ne remplace jamais un modèle par défaut déjà choisi dans Open WebUI ; cochée, « AxiorHub '
            'Avocat » devient le modèle par défaut de chacun (il l’emporte sur « Modèle par défaut » des réglages ci-dessous).</p>'
            '<label>Outil attaché à « AxiorHub Avocat »<select name="outil">'
            '<option value="essentiel"%s>AxiorHub essentiel — %d fonctions, réponses plus rapides (recommandé)</option>'
            '<option value="complet"%s>AxiorHub complet — toutes les fonctions, description bien plus longue</option></select></label>'
            % (' selected' if r['outil'] == 'essentiel' else '', len(ESSENTIELLES), ' selected' if r['outil'] == 'complet' else '') +
            '<p class="cv112-aide">Les deux outils restent installés : l’autre peut être ajouté à une conversation (bouton « + » d’Open WebUI).</p>'
            '<label>Taille du modèle de dictée d’Open WebUI<select name="dictee">' + ''.join(tailles) + '</select></label>'
            '<label class="cv114-case"><input type="checkbox" name="carte_graphique"' + (' checked' if r['carte_graphique'] else '') +
            '> Open WebUI dispose d’une carte graphique (image « cuda »)</label>'
            '<p class="cv112-aide">Sans carte graphique : « %s » au plus. La dictée d’AxiorHub garde son propre réglage.</p>' % WHISPER_SANS_CARTE[-1] +
            '<label>Adresses d’AxiorHub qui affichent Open WebUI (une par ligne)<textarea name="adresses" rows="3" maxlength="2000" data-no-dictation '
            'spellcheck="false">' + e('\n'.join(r['adresses'])) + '</textarea></label>'
            '<p class="cv112-aide">Servent à la règle proposée par « Tester l’affichage » : adresses des postes (' + e(POSTE_DEFAUT) + ' par '
            'défaut) et des autres serveurs ; l’adresse de cette page et celles déjà vues y sont ajoutées d’office.</p>'
            '<button class="ax-btn" type="submit">Enregistrer et appliquer</button></form>' +
            (('<form class="m5-form cv112-test" data-api="' + PREFIXE + 'tester-dictee"><button class="ax-btn ghost" type="submit">Tester la '
              'dictée d’Open WebUI</button></form><p class="cv112-aide">Court son de test synthétique (1,5 s, aucune voix ni donnée du '
              'cabinet) ; la durée de la réponse est mesurée.</p>' + dernier) if relie else '') +
            '</section>')


# ------------------------------------------------------------------------------------------------ routes (aiguillées par conversations56112.api)
def api(desk, action, qui, data):
    if action == 'reglage-openwebui':
        return enregistrer(desk, qui, data)
    if action == 'tester-dictee':
        return tester_dictee(desk)
    raise Stop('introuvable')

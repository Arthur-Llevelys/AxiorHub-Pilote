"""5.6.134 : quelle IA locale pour quel usage, selon la mémoire des cartes graphiques (décision de l'avocat du 28 décembre 2026).

- Travaux complets et dossiers, préparés en arrière-plan : Muse Glimmer 1.5, dès qu'elle est installée sur un poste d'au moins 16 Go de mémoire graphique.
- Discussion et questions rapides : Gemma 4 26B ; Muse aussi quand les cartes ont ensemble plus de 16 Go.

Mesuré sur une carte de 16 Go : Muse tient, environ 20 minutes par travail sans la seconde lecture. Rien n'est téléchargé ni remplacé tout seul : l'IA de la
discussion reste celle des Paramètres. Une IA externe, un modèle forcé par l'avocat ou fixé par l'administrateur ne sont jamais remplacés."""
import re
import threading
import time

REGLAGE = 'intelligence134:travaux'
CHOIX = {'auto': 'Automatique', 'muse': 'Toujours Muse', 'meme': 'La même IA que la discussion'}
MUSE = 'muse-glimmer-1.5:30b'      # fiche d'Ollama relevée le 28 décembre 2026 : mêmes poids que la version mesurée ; un fichier importé de Hugging Face n'y est pas reconnu comme sachant réfléchir
GEMMA = 'gemma4:26b'
MOTIF = re.compile(r'muse[-_. ]?glimmer[-_. ]?1\.5', re.I)          # la 1.0 n'a pas été mesurée
FICHE = {'nom': MUSE, 'famille': 'muse', 'parametres_md': 29.6, 'telechargement_go': 19.2, 'memoire_go': 17.5, 'contexte': 131072, 'capacites': ['completion', 'vision', 'tools', 'thinking'],
         'licence': 'Apache-2.0', 'fiche': 'https://ollama.com/library/muse-glimmer-1.5', 'source_licence': 'https://ollama.com/library/muse-glimmer-1.5',
         'releve_le': '2026-12-28'}
FENETRE = 56320                      # celle des mesures ; moins d'un Go de mémoire en plus
SEUIL, PLUS, PETITE = 15.0, 16.5, 4.0      # une carte « de 16 Go » en annonce 15,9 à 16 ; sous 4 Go, c'est la puce d'affichage du processeur
NOTES = {'tout': 'Vos cartes ont ensemble plus de 16 Go : Muse pour la discussion et pour les travaux.', 'travaux': 'Gemma répond aux questions ; Muse prépare les travaux complets en arrière-plan.',
         'muse': 'Sur trois dossiers fictifs complets : 84 % des points attendus, contre 50 % pour Gemma. Environ 30 minutes par travail sur une carte de 16 Go.'}
_MEMO, _VERROU = {}, threading.Lock()


def cumul(cartes):
    return round(sum(float(c.get('vram_go') or 0) for c in cartes or () if float(c.get('vram_go') or 0) >= PETITE), 1)


def regle(memoire):
    """« tout » : Muse partout ; « travaux » : Muse en arrière-plan, Gemma pour la discussion ; '' : règle d'avant."""
    memoire = float(memoire or 0)
    return 'tout' if memoire > PLUS else 'travaux' if memoire >= SEUIL else ''


def preferes(memoire, ram_go=None):
    """Modèles à proposer pour la discussion et la rédaction, dans l'ordre ; vide : catalogue habituel."""
    r = regle(memoire)
    return (MUSE, GEMMA) if r == 'tout' else (GEMMA,) if r and float(ram_go or 0) >= 30 else ()


def est_ce(voulu, nom):
    from .ia_locale56108 import correspond
    return bool(MOTIF.search(str(nom or ''))) if voulu == MUSE else correspond(nom, voulu)


def installee(url):
    """Nom sous lequel Muse 1.5 est installée dans cet Ollama, ou ''. Gardé cinq minutes."""
    from .ia_locale56108 import SAFE_MODELE, _client, est_cloud
    with _VERROU:
        garde = _MEMO.get(url)
    if garde and time.monotonic() - garde[0] < 300:
        return garde[1]
    noms = [str(m.get('name') or '') for m in (_client(url, 3).json('GET', '/api/tags') or {}).get('models') or [] if isinstance(m, dict) and not m.get('remote_host')]
    nom = next((n for n in noms if MOTIF.search(n) and SAFE_MODELE.match(n) and not est_cloud(n)), '')
    with _VERROU:
        _MEMO[url] = (time.monotonic(), nom)
    return nom


def choix(desk):
    c = desk.settings(REGLAGE, 'auto')
    return c if c in CHOIX else 'auto'


def _impose(desk, purpose):
    """Modèle forcé par l'avocat ou fixé par l'administrateur : jamais remplacé."""
    from .ai_gateway import PURPOSES
    from .choix_modele56109 import choix_de
    from .forcages56119 import modele_impose
    return bool(modele_impose() or (purpose in PURPOSES and choix_de(desk.c, purpose)))


def config(desk, purpose='assistant', base=None):
    """Configuration de l'IA d'un travail complet ou d'une étape de dossier : Muse si la règle le dit et si elle est là, sinon celle de la discussion."""
    from .model import routed_config
    base = base or routed_config(desk.c, purpose)
    try:
        nom = _muse(desk, base, purpose)
    except Exception as ex:   # noqa: BLE001 — Ollama muet ou réglage illisible : l'IA habituelle, et le motif au journal
        desk.audit('ia_travaux134_indisponible', {'motif': type(ex).__name__})
        return base
    if not nom:
        return base
    fenetre = int(base.get('num_ctx') or 0) if base.get('context_mode') != 'auto' else 0
    return {**base, 'model': nom, 'context_mode': 'fixe', 'num_ctx': max(FENETRE, fenetre)}


def _muse(desk, base, purpose):
    from .ia_locale56108 import _sonde, est_locale
    from .moteur56118 import est_local
    voulu = choix(desk)
    if voulu == 'meme' or not est_local(base) or MOTIF.search(str(base.get('model') or '')) or _impose(desk, purpose):
        return ''
    if str(base.get('provider_type') or base.get('type') or 'ollama') != 'ollama':
        return ''                     # moteur local : il garde sa carte ; charger Muse dans Ollama en même temps ne tiendrait pas
    if voulu == 'auto' and not (est_locale(base['url']) and regle(cumul(_sonde()['cartes']))):
        return ''
    return installee(base['url'])


def minutes(cfg, prevues):
    """Durée annoncée : les durées de Muse ont été mesurées sur 32 Go de cartes ; sur une carte de 16 Go, le double."""
    from .ia_locale56108 import _sonde, est_locale
    if not MOTIF.search(str(cfg.get('model') or '')) or not est_locale(cfg.get('url')):
        return prevues
    try:
        return prevues * 2 if 0 < cumul(_sonde()['cartes']) <= PLUS else prevues
    except Exception:   # noqa: BLE001 — carte illisible : la durée mesurée
        return prevues


def ligne(desk, route, travail):
    """Phrase dite à l'avocat quand le travail part à une autre IA que la discussion."""
    from .navigation133 import tr
    if str(route.get('model')) == str(travail.get('model')):
        return []
    return [tr('IA de ce travail : %s. La discussion garde %s ; pendant qu’une IA écrit, l’autre peut attendre son tour.') % ('Muse Glimmer 1.5', route.get('model'))]


def etat(desk, route, travail):
    """Ce qui se passera au prochain travail, pour l'écran des réglages."""
    if not route.get('local'):
        return 'Vaut seulement pour une IA locale.'
    if MOTIF.search(str(travail.get('model') or '')):
        return 'Muse Glimmer 1.5 prépare les travaux complets et les dossiers.'
    if choix(desk) == 'meme':
        return 'La même IA fait tout.'
    return 'Muse Glimmer 1.5 n’est pas utilisée : il faut l’installer dans Ollama, sur un poste avec au moins 16 Go de mémoire graphique. Elle se télécharge dans « Configurer l’IA locale ».'

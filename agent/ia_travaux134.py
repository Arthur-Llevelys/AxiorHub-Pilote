"""Quelle IA locale pour quel usage (5.6.134, règle revue en 5.6.135 par l'audit remis par l'avocat le 29 décembre 2026).

- Question de droit, délai, calcul, révision, acte, stratégie, travail complet, dossier : Muse Glimmer 1.5, dès qu'elle est installée sur un poste d'au moins 16 Go de mémoire graphique.
- Discussion simple, extraction, synthèse rapide : l'IA de la discussion (Gemma 4 26B conseillée), quelle que soit la mémoire. En cas de doute, c'est Muse.
- Muse occupée ou en erreur : le travail attend ou s'arrête et le dit ; il n'est jamais refait en silence par une autre IA.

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
PATIENCE = 1200                      # secondes sans réponse admises de Muse : chargement compris, sur une carte de 16 Go
NOTES = {'travaux': 'Gemma tient la discussion simple ; Muse répond aux questions de droit et prépare les travaux complets.',
         'muse': 'Sur trois dossiers fictifs complets : 84 % des points attendus, contre 50 % pour Gemma. Environ une heure par travail complet sur une carte de 16 Go.'}
_MEMO, _VERROU = {}, threading.Lock()


def cumul(cartes):
    return round(sum(float(c.get('vram_go') or 0) for c in cartes or () if float(c.get('vram_go') or 0) >= PETITE), 1)


def regle(memoire):
    """« travaux » : Muse pour le droit et les travaux, Gemma pour la discussion simple ; '' : une seule IA. La mémoire n'impose plus Muse partout (5.6.135)."""
    return 'travaux' if float(memoire or 0) >= SEUIL else ''


def preferes(memoire, ram_go=None):
    """Modèles à proposer pour la discussion et la rédaction, dans l'ordre ; vide : catalogue habituel."""
    return (GEMMA,) if regle(memoire) and (float(ram_go or 0) >= 30 or float(memoire) > PLUS) else ()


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
    try:
        noms = [str(m.get('name') or '') for m in (_client(url, 3).json('GET', '/api/tags') or {}).get('models') or [] if isinstance(m, dict) and not m.get('remote_host')]
    except Exception:
        with _VERROU:
            _MEMO[url] = (time.monotonic() - 240, '')      # Ollama muet : redemandé dans une minute, pas à chaque question
        raise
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
    return {**base, 'model': nom, 'context_mode': 'fixe', 'num_ctx': max(FENETRE, fenetre), 'timeout_seconds': max(PATIENCE, int(base.get('timeout_seconds') or 0))}


_RISQUE = re.compile(r"\b(?:delais?|echeances?|date limite|prescri\w+|forclu\w+|preavis|interets?|indemnit\w+|dommages|penalit\w+|prorata|solde du|calcul\w*|chiffr\w+|strateg\w+|chances|risques?|arguments?|moyens?|"
                     r"conclusions|assignation|mise en demeure|requete|plaidoirie|contrats?|clauses?|baux|bail|statuts|avenants?|transaction|protocole|revis\w+|corrig\w+|relis\w*|relire|redige\w*|consultation|note de synthese|"
                     r"deadline|draft|review|damages|frist\w*|vertrag\w*|plazo|contrato|maaraaika|sopimu\w*)\b")
_SIMPLE = re.compile(r"^\W*(?:bonjour|merci|ok|oui|non|qui es[- ]tu|que sais[- ]tu faire)\b.{0,40}$")


def a_risque(demande):
    """La demande touche au droit, à un délai, à un calcul, à un acte ou à une stratégie. En cas de doute : oui."""
    from .controles134 import pour_un_tiers
    from .fiabilite135 import _plat, question_de_droit
    from .travaux135 import reconnaitre
    d = _plat(demande)
    if (reconnaitre(demande) or {}).get('id') not in (None, 'correspondance', 'synthese'):      # un acte, même demandé sans mot de droit (« prépare le procès-verbal »)
        return True
    return not _SIMPLE.search(d) and bool(_RISQUE.search(d) or question_de_droit(demande) or pour_un_tiers(demande))


def pour(desk, demande, purpose='assistant', base=None):
    """Configuration de l'IA qui répond à CETTE demande : Muse si elle touche au droit, sinon celle de la discussion."""
    from .model import routed_config
    base = base or routed_config(desk.c, purpose)
    return config(desk, purpose, base) if a_risque(demande) else base


def proposeur(config, modele):
    """L'IA qui reformule la question et avance des numéros d'articles : celle de la discussion, mesurée plus juste et douze fois plus rapide que Muse à ce travail
    (seize questions fictives, 2026-12-29). Rien de ce qu'elle dit n'est cru : seuls restent les articles lus dans la base."""
    from .model import Model, routed_config
    cfg = getattr(modele, 'cfg', None) or {}
    if not MOTIF.search(str(cfg.get('model') or '')):
        return modele
    base = routed_config(config, 'assistant')
    if MOTIF.search(str(base.get('model') or '')) or base.get('url') != cfg.get('url'):      # Muse choisie partout, ou autre serveur : on garde la même IA
        return modele
    return Model({**base, 'external_context': cfg.get('external_context') or base.get('external_context')})


def modele(desk, purpose, demande=None, base=None):
    """L'IA d'un acte, d'une révision ou d'une analyse (``demande`` absente) ou d'une demande libre."""
    from .model import Model, routed_config
    base = base or routed_config(desk.c, purpose)
    return Model(config(desk, purpose, base) if demande is None else pour(desk, demande, purpose, base))


def manque(desk, cfg, demande):
    """Phrase dite quand une question de droit est traitée par l'IA de la discussion alors que ce poste pourrait avoir Muse ; '' sinon."""
    from .ia_locale56108 import _sonde, est_locale
    from .moteur56118 import est_local
    from .navigation133 import tr
    try:
        if choix(desk) != 'auto' or not est_local(cfg) or not est_locale(cfg.get('url')) or MOTIF.search(str(cfg.get('model') or '')) or _impose(desk, 'assistant'):
            return ''
        if not a_risque(demande) or not regle(cumul(_sonde()['cartes'])) or str(cfg.get('provider_type') or cfg.get('type') or 'ollama') != 'ollama' or installee(cfg['url']):
            return ''
    except Exception:   # noqa: BLE001 — poste ou Ollama illisible : rien à proposer
        return ''
    return tr('Question de droit traitée par %s : Muse Glimmer 1.5, conseillée pour le droit, n’est pas installée. Elle se télécharge dans « Configurer l’IA locale ».') % cfg.get('model')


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
    """Durée annoncée : les durées de Muse ont été mesurées sur 32 Go de cartes ; sur une carte de 16 Go, quatre fois plus (2026-12-29 : une lettre complète, environ une heure)."""
    from .ia_locale56108 import _sonde, est_locale
    if not MOTIF.search(str(cfg.get('model') or '')) or not est_locale(cfg.get('url')):
        return prevues
    try:
        return prevues * 4 if 0 < cumul(_sonde()['cartes']) <= PLUS else prevues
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
        return 'Muse Glimmer 1.5 répond aux questions de droit et prépare les actes, les travaux complets et les dossiers.'
    if choix(desk) == 'meme':
        return 'La même IA fait tout.'
    return 'Muse Glimmer 1.5 n’est pas utilisée : il faut l’installer dans Ollama, sur un poste avec au moins 16 Go de mémoire graphique. Elle se télécharge dans « Configurer l’IA locale ».'

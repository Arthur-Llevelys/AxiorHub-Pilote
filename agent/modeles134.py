"""5.6.134 (J134-02 et 14) : à chaque IA locale son réglage de travail, mesuré sur des dossiers fictifs.

La réflexion est ce qui améliore le plus un travail juridique, à condition de lui laisser de la place : Qwen4 et Qwen3.8 ont rendu une page vide quand la réserve
était trop courte ou quand la réflexion tournait en rond. Ce module dit, pour un modèle et une fenêtre : la méthode, la température, l'effort et la réserve.
``pendant(reglage)`` pose ce réglage le temps d'un appel, sur ce fil seulement ; ``actif()`` est lu par les deux transports locaux.
Un modèle inconnu garde la méthode par étapes de la 5.6.133. Rien n'est changé dans les Paramètres du cabinet."""
from contextlib import contextmanager
import re
import threading

MODES = {'auto': 'Automatique', 'rapide': 'Rapide', 'equilibre': 'Équilibré', 'fiable': 'Haute fiabilité'}
REGLAGE = 'intelligence134:mode'
SECOND = 'intelligence134:controleur'      # {'provider_id', 'model'} : IA de contrôle distincte, en option
JETONS_REPONSE = 4500
RESERVE_REGARD = 12000                     # second regard (contre134) d'un modèle qui rédige par étapes : la réflexion y sert le plus
# Muse ne sait pas ne pas réfléchir : llama-server ignore « enable_thinking » avec son gabarit, et un formulaire est coupé avant d'être rempli.
# Mesuré le 28 décembre 2026 : 1 500 jetons sans réponse par défaut, 568 jetons et une réponse juste avec un effort bas.
TOUJOURS_REFLECHIT = re.compile(r'muse[-_. ]?glimmer', re.I)
RESERVE_MINIMALE = 6000                    # en dessous, la réflexion serait coupée : elle n'est pas demandée
DELAI_LONG = 3600                          # secondes : un modèle de 30 milliards de paramètres peut réfléchir un quart d'heure sans rien rendre
FENETRE_CONSEILLEE = 32768
# (motif du nom, réglage). Température et effort essayés le 25 décembre 2026 ; réserve : le plus grand nombre de jetons vu, avec de la marge.
PROFILS = (
    (r'muse[-_. ]?glimmer', {'nom': 'Muse Glimmer', 'methode': 'reflexion', 'temperature': 0.0, 'effort': '', 'reserve': 20000, 'minutes': 15}),
    (r'qwen[-_. ]?4', {'nom': 'Qwen4', 'methode': 'reflexion', 'temperature': 0.0, 'effort': '', 'reserve': 28000, 'minutes': 15}),
    (r'qwen[-_. ]?3\.8', {'nom': 'Qwen3.8', 'methode': 'reflexion', 'temperature': 0.6, 'effort': 'low', 'reserve': 12000, 'minutes': 8}),
    (r'gemma[-_. ]?4.{0,3}31b', {'nom': 'Gemma 4 31B', 'methode': 'reflexion', 'temperature': 0.0, 'effort': '', 'reserve': 8000, 'minutes': 8}),
)
_PAR_ETAPES = {'nom': '', 'methode': 'etapes', 'temperature': 0.0, 'effort': '', 'reserve': 0, 'minutes': 4}
_etat = threading.local()


def profil(nom):
    n = str(nom or '').lower()
    return dict(next((p for motif, p in PROFILS if re.search(motif, n)), _PAR_ETAPES))


def plan(nom, fenetre, mode='auto'):
    """Réglage à appliquer : méthode (« etapes », « reflexion » ou « directe »), réserve bornée par la fenêtre, contrôle par une IA ou non."""
    p = profil(nom)
    if mode == 'rapide':
        return {**p, 'methode': 'directe', 'reserve': 0, 'regard': 0, 'controle': False, 'minutes': 2}
    if mode == 'equilibre' and p['methode'] == 'reflexion':
        p.update(effort='low', reserve=min(p['reserve'], 12000), minutes=max(4, p['minutes'] // 2))
    if p['methode'] == 'reflexion':
        libre = int(fenetre or FENETRE_CONSEILLEE) - 256 - JETONS_REPONSE - 4000      # 4 000 jetons au moins pour les pièces
        p['reserve'] = min(p['reserve'], max(0, libre))
        if p['reserve'] < RESERVE_MINIMALE:
            p.update(methode='etapes', reserve=0, etroit=True)
    p['regard'] = 0 if mode == 'equilibre' else p['reserve'] or min(RESERVE_REGARD, max(0, int(fenetre or FENETRE_CONSEILLEE) - 256 - JETONS_REPONSE - 4000))
    if p['regard'] < RESERVE_MINIMALE:
        p['regard'] = 0
    elif p['methode'] == 'etapes':
        p['minutes'] += 3
    p['temperature_regard'] = 1.0 if p['methode'] == 'etapes' else p['temperature']      # essayé sur Gemma 4 26B : à 0, la réflexion tourne en rond et n'aboutit pas
    p['controle'] = True
    return p


def prudent(p):
    """Seconde tentative après une réflexion sans fin ou une page vide : effort réduit et température relevée ; c'est ce qui a débloqué Qwen3.8."""
    return {**p, 'effort': 'low', 'temperature': max(0.6, p.get('temperature') or 0)}


@contextmanager
def pendant(reglage, reflechir=True):
    avant = getattr(_etat, 'reglage', None)
    _etat.reglage = {**reglage, 'reflechir': bool(reflechir and reglage.get('reserve'))}
    try:
        yield
    finally:
        _etat.reglage = avant


def actif():
    """Réglage posé pour cet appel, sur ce fil, ou None."""
    return getattr(_etat, 'reglage', None)


def mode(desk):
    m = desk.settings(REGLAGE, 'auto')
    return m if m in MODES else 'auto'

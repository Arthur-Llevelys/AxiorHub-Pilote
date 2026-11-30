"""5.6.114 (B13) : l'outil Open WebUI ne peut plus occuper toutes les voies de traitement de l'interface.

Constat (serveur, 30/11) : Apache renvoyait « Proxy Error » (502) alors que l'interface tournait : toutes les voies de traitement de
waitress étaient prises par des appels lents de l'outil Open WebUI (jeton de service Bearer : tableau de bord, pilotage, portefeuille,
jusqu'à 300 éléments chacun), au-delà du délai d'Apache. Un redémarrage suffisait.

- Appels de l'API faits avec le jeton de service (``Authorization: Bearer`` qui n'est ni un jeton personnel ni un jeton du connecteur
  Claude, sur ``/api/v1/``) : ``SIMULTANES`` au plus en même temps ; au-delà, réponse 429 immédiate et lisible (``Retry-After``).
- Délai maximal par appel (``DELAI``, sous le délai d'Apache) : au-delà, réponse 503 « trop long, réessayez » ; le traitement en cours se
  termine en arrière-plan et garde sa place jusqu'à sa fin (jamais plus de ``SIMULTANES`` traitements de l'outil à la fois).
- Les pages des personnes ne passent jamais par cette file : waitress garde ses autres voies (24 au total) pour elles.
- « État du système » : requêtes en cours, la plus longue, refus et dépassements depuis le démarrage ; toute requête de plus de
  ``LENTE`` secondes laisse une ligne au journal (sortie d'erreur, donc journal du service, et ``requetes-lentes.log`` du dossier d'état) :
  méthode, chemin sans paramètres, durée ; jamais de paramètre, de corps ni d'en-tête.

Réglages (variables d'environnement du service) : ``AXIORHUB_OUTIL_SIMULTANES`` (6), ``AXIORHUB_OUTIL_DELAI`` (45 s).
"""
from datetime import datetime, timezone
from html import escape as e
import itertools
import json
import os
from pathlib import Path
import sys
import threading
import time

LENTE = 30.0
_ENCOURS = {}                 # numéro -> {'debut', 'chemin', 'methode', 'outil'}
_COMPTEURS = {'refus_429': 0, 'delais_depasses': 0, 'lentes': 0, 'plus_longue': 0.0, 'plus_longue_chemin': ''}
_VERROU = threading.Lock()
_NUMEROS = itertools.count(1)
_SEMAPHORES = {}


def _entier(nom, defaut, bas, haut):
    try:
        return max(bas, min(haut, int(os.environ.get(nom, defaut))))
    except (TypeError, ValueError):
        return defaut


def simultanes():
    return _entier('AXIORHUB_OUTIL_SIMULTANES', 6, 1, 16)


def delai():
    return _entier('AXIORHUB_OUTIL_DELAI', 45, 2, 600)


def _semaphore():
    n = simultanes()
    with _VERROU:
        if n not in _SEMAPHORES:
            _SEMAPHORES.clear()
            _SEMAPHORES[n] = threading.BoundedSemaphore(n)
        return _SEMAPHORES[n]


def appel_outil(env):
    """Vrai pour un appel d'API fait avec le jeton de service (outil Open WebUI) : Bearer qui n'est ni un jeton personnel, ni un jeton du
    connecteur Claude, sur ``/api/v1/``. Décidé avant l'authentification : un jeton faux est refusé ensuite, très vite."""
    raw = str(env.get('HTTP_AUTHORIZATION') or '')
    if not raw.startswith('Bearer ') or raw.startswith(('Bearer axh5688_', 'Bearer axh5675_')):
        return False
    return '/api/v1/' in str(env.get('PATH_INFO') or '')


def _chemin(env):
    return str(env.get('PATH_INFO') or '/')[:160]


def debut(env, outil=False):
    numero = next(_NUMEROS)
    with _VERROU:
        _ENCOURS[numero] = {'debut': time.monotonic(), 'chemin': _chemin(env), 'methode': str(env.get('REQUEST_METHOD') or '')[:8],
                            'outil': bool(outil)}
    return numero


def fin(numero, etat_dir=''):
    with _VERROU:
        info = _ENCOURS.pop(numero, None)
    if not info:
        return 0.0
    duree = time.monotonic() - info['debut']
    with _VERROU:
        if duree > _COMPTEURS['plus_longue']:
            _COMPTEURS['plus_longue'], _COMPTEURS['plus_longue_chemin'] = round(duree, 1), info['chemin']
    if duree > LENTE:
        with _VERROU:
            _COMPTEURS['lentes'] += 1
        journal_lente(info, duree, etat_dir)
    return duree


def journal_lente(info, duree, etat_dir=''):
    ligne = '%s requete_lente %.1f s %s %s%s' % (datetime.now(timezone.utc).isoformat(timespec='seconds'), duree, info['methode'], info['chemin'],
                                                 ' (outil Open WebUI)' if info.get('outil') else '')
    try:
        print('AxiorHub : ' + ligne, file=sys.stderr or sys.__stderr__, flush=True)
    except (OSError, ValueError, AttributeError):
        pass
    if not etat_dir:
        return
    try:
        cible = Path(etat_dir) / 'requetes-lentes.log'
        if cible.exists() and cible.stat().st_size > 1_000_000:
            cible.replace(cible.with_suffix('.log.1'))
        with open(cible, 'a', encoding='utf-8') as flux:
            flux.write(ligne + '\n')
    except OSError:
        pass


def etat():
    """Requêtes en cours (toutes, et celles de l'outil), la plus longue en cours, compteurs depuis le démarrage."""
    maintenant = time.monotonic()
    with _VERROU:
        encours = [dict(v, duree=round(maintenant - v['debut'], 1)) for v in _ENCOURS.values()]
        compteurs = dict(_COMPTEURS)
    longue = max(encours, key=lambda x: x['duree'], default=None)
    return {'en_cours': len(encours), 'outil_en_cours': sum(1 for x in encours if x['outil']), 'simultanes': simultanes(), 'delai': delai(),
            'plus_longue_en_cours': ({'chemin': longue['chemin'], 'duree': longue['duree'], 'outil': longue['outil']} if longue else None),
            **compteurs}


def _json(start_response, status, data, retry=None):
    raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
    headers = [('Content-Type', 'application/json; charset=utf-8'), ('Content-Length', str(len(raw))), ('Cache-Control', 'no-store'),
               ('X-Content-Type-Options', 'nosniff')]
    if retry:
        headers.append(('Retry-After', str(retry)))
    start_response(status, headers)
    return [raw]


def servir_outil(app, env, start_response, etat_dir=''):
    """Appel de l'outil : une place parmi ``simultanes()`` (sinon 429 tout de suite), traitement dans un fil à part, réponse au plus tard
    après ``delai()`` secondes (sinon 503 ; le fil termine et libère sa place ensuite)."""
    place = _semaphore()
    if not place.acquire(blocking=False):
        with _VERROU:
            _COMPTEURS['refus_429'] += 1
        return _json(start_response, '429 Too Many Requests', {
            'error': 'outil_sature',
            'message': ('AxiorHub traite déjà %d demandes de l’outil Open WebUI : réessayez dans quelques secondes. Les pages d’AxiorHub restent '
                        'disponibles.' % simultanes())}, retry=5)
    resultat = {}
    pret = threading.Event()

    def travail():
        numero = debut(env, outil=True)
        try:
            def demarrer(status, headers, exc_info=None):
                resultat['status'], resultat['headers'] = status, list(headers)
                return lambda data: resultat.setdefault('ecrit', []).append(data)
            sortie = app(env, demarrer)
            try:
                resultat['corps'] = b''.join(resultat.pop('ecrit', [])) + b''.join(sortie)
            finally:
                if hasattr(sortie, 'close'):
                    sortie.close()
        except BaseException as erreur:   # noqa: BLE001 — l'appel est perdu, jamais le fil de l'interface
            resultat['erreur'] = erreur
        finally:
            fin(numero, etat_dir)
            place.release()
            pret.set()
    threading.Thread(target=travail, name='axiorhub-outil-api', daemon=True).start()
    if not pret.wait(delai()):
        with _VERROU:
            _COMPTEURS['delais_depasses'] += 1
        return _json(start_response, '503 Service Unavailable', {
            'error': 'delai_api_depasse',
            'message': ('Demande trop longue (plus de %d s) : AxiorHub la termine en arrière-plan. Réessayez dans un moment, ou demandez moins '
                        'd’éléments à la fois.' % delai())}, retry=10)
    if 'erreur' in resultat or 'status' not in resultat:
        return _json(start_response, '500 Internal Server Error', {'error': 'interface_indisponible',
                                                                   'message': 'Erreur inattendue pendant la demande de l’outil : réessayez.'})
    start_response(resultat['status'], resultat['headers'])
    return [resultat.get('corps', b'')]


def section_html():
    """Section de « État du système » : charge de l'interface (lecture seule, mémoire du processus de l'interface)."""
    d = etat()
    longue = d['plus_longue_en_cours']
    return ('<section class="rel-section" id="charge114"><h2>Requêtes en cours</h2><dl>'
            '<dt>En cours</dt><dd>%d (dont %d de l’outil Open WebUI, %d au plus à la fois)</dd>'
            '<dt>Plus longue en cours</dt><dd>%s</dd>'
            '<dt>Depuis le démarrage</dt><dd>%d refus « outil saturé » (429) · %d demandes arrêtées après %d s · %d requêtes de plus de %d s '
            '(journal « requetes-lentes.log ») · plus longue : %s</dd></dl></section>') % (
        d['en_cours'], d['outil_en_cours'], d['simultanes'],
        e('%s · %.1f s%s' % (longue['chemin'], longue['duree'], ' (outil)' if longue['outil'] else '')) if longue else 'aucune',
        d['refus_429'], d['delais_depasses'], d['delai'], d['lentes'], int(LENTE),
        e('%.1f s (%s)' % (d['plus_longue'], d['plus_longue_chemin'])) if d['plus_longue_chemin'] else '—')

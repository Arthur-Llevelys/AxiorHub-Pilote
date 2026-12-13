"""5.6.121 (lot P12, PL6) : le moteur d'IA du serveur AxiorHub du cabinet, utilisé par un poste trop faible comme son IA locale.

Un poste qui ne peut pas faire tourner l'IA locale (écran « Poste trop faible », ``premier56121``, PL4) peut confier ses rédactions au
modèle LOCAL du serveur du cabinet : jamais à un service externe (le serveur n'emploie que son modèle local, ``redaction56121.config_locale``
ou le moteur local de ``moteur56118`` à une adresse locale ; un fournisseur externe ou un secours externe n'est jamais pris).

**Canal** : la liaison chiffrée existante entre postes et serveur, celle du compagnon (``delegation56118``) : HTTPS vers le serveur,
enveloppes signées par la clé Ed25519 du poste (``liaison56103.identite``), poste associé par code court ET approuvé par son empreinte dans
la session du serveur, séquence strictement croissante, horodatage à cinq minutes près ; un poste révoqué, non approuvé ou inconnu ne reçoit
rien. Le poste appelle le serveur, jamais l'inverse. Trois routes signées s'ajoutent à ``/compagnon56118/`` : ``ia_etat`` (le moteur du
serveur est-il prêt, file), ``ia_demande`` (dépôt d'une rédaction : ticket) et ``ia_resultat`` (état du ticket, puis texte).

**Inchangés** : les droits du compte (la demande est faite au nom du compte auquel le poste est associé : rôle relu dans l'annuaire du
cabinet, dossiers réservés refusés), la politique des données (``data_policy5689.exiger`` sur le poste avant l'envoi, destination
« serveur_cabinet », puis sur le serveur avec le compte et le rôle du poste, et les étapes communes avant tout appel au modèle :
``redaction56121.preparer_messages`` — politique, bouclier, socle de valeurs, compétences) et le journal (passerelle des sorties du poste pour
le transport, audit sans contenu des deux côtés).

**Charge du serveur** : une file (premier arrivé, premier servi) traitée par ``simultanes`` fils (1 par défaut), au plus ``file_max``
demandes en file ou en cours (8), ``par_poste`` à la fois pour un même poste (2) et ``par_heure`` par poste (60) ; au-delà, un refus lisible
(« Le serveur du cabinet est occupé… »), jamais une attente sans fin. Réglage ``moteur_serveur56121:reglages`` (administrateur du serveur).
Les textes ne sont gardés qu'en mémoire, le temps d'être rendus (15 minutes au plus), jamais écrits sur le disque.
"""
from collections import deque
import json
import re
import secrets
import threading
import time

from .common import Stop

CLE_REGLAGES = 'moteur_serveur56121:reglages'
DEFAUTS = {'actif': True, 'simultanes': 1, 'file_max': 8, 'par_poste': 2, 'par_heure': 60}
BORNES = {'simultanes': (1, 4), 'file_max': (1, 64), 'par_poste': (1, 8), 'par_heure': (1, 600)}
ROUTES = ('ia_etat', 'ia_demande', 'ia_resultat')
ROLES = ('administrateur', 'avocat', 'assistant')
CORPS_MAX = 256 * 1024                 # demande d'un poste (messages compris)
TEXTE_MAX = 200_000                    # caractères de l'ensemble des messages
MESSAGES_MAX = 40
REPONSE_MAX = 40_000
LONGUEUR = (64, 4000)
GARDE_SECONDES = 900                   # un ticket rendu, échoué ou oublié est retiré de la mémoire au-delà
DELAI_GENERATION = 600
DELAI_POSTE = 660                      # attente du poste, file comprise
INTERVALLE = 2.0
DELAI_SONDE = 5
FINALITE_RX = re.compile(r'^[a-z0-9_]{1,60}$')
SOURCE = 'serveur'
LIBELLE = 'L’IA du serveur du cabinet, par la liaison chiffrée'
MESSAGES = {
    'moteur_serveur_desactive': 'Le serveur du cabinet ne partage pas son IA avec les postes (réglage de son administrateur).',
    'moteur_serveur_indisponible': 'Le serveur du cabinet n’a pas d’IA locale prête : son administrateur peut l’installer (Paramètres › IA du serveur).',
    'serveur_plein': 'Le serveur du cabinet est occupé (sa file de rédaction est pleine) : réessayez dans quelques minutes.',
    'plafond_poste': 'Ce poste a déjà des rédactions en cours sur le serveur du cabinet : attendez qu’elles se terminent.',
    'plafond_poste_heure': 'Ce poste a atteint le nombre de rédactions par heure permis par le serveur du cabinet : réessayez plus tard.',
    'compte_sans_droit': 'Le compte associé à ce poste n’a pas le droit d’utiliser l’IA du cabinet.',
    'poste_non_relie': 'Ce poste n’est pas relié au serveur du cabinet : reliez-le d’abord (Paramètres › IA, « Accès à ce poste »).',
    'poste_a_approuver': 'Ce poste attend l’approbation de son empreinte dans la session du serveur du cabinet.',
    'poste_revoque': 'Ce poste a été révoqué par le serveur du cabinet : il ne peut plus lui confier de rédaction.',
    'serveur_injoignable': 'Serveur du cabinet injoignable : réessayez plus tard.',
    'delai_depasse': 'Le serveur du cabinet n’a pas rendu la rédaction à temps : réessayez.',
    'ticket_introuvable': 'Cette rédaction n’est plus connue du serveur du cabinet : relancez-la.',
    'demande_invalide': 'Demande de rédaction mal formée.',
    'texte_trop_long': 'Texte trop long pour une rédaction confiée au serveur du cabinet.',
    'generation_echec': 'L’IA du serveur du cabinet n’a pas pu rédiger ce texte : réessayez.',
    'dossier_reserve': 'Ce dossier est réservé : le compte associé à ce poste n’y a pas accès.',
}
STATUTS = {'moteur_serveur_desactive': '403 Forbidden', 'compte_sans_droit': '403 Forbidden', 'moteur_serveur_indisponible': '503 Service Unavailable',
           'serveur_plein': '503 Service Unavailable', 'plafond_poste': '429 Too Many Requests', 'plafond_poste_heure': '429 Too Many Requests',
           'ticket_introuvable': '404 Not Found', 'texte_trop_long': '413 Payload Too Large'}


def message(code):
    code = str(code or '').split(':')[0]
    return MESSAGES.get(code) or 'Rédaction refusée par le serveur du cabinet (%s).' % code.replace('_', ' ')


# ======================================================================================== serveur : réglage
def reglages(desk):
    brut = desk.settings(CLE_REGLAGES, {}) or {}
    out = dict(DEFAUTS)
    if isinstance(brut, dict):
        if 'actif' in brut:
            out['actif'] = bool(brut['actif'])
        for k, (lo, hi) in BORNES.items():
            try:
                out[k] = max(lo, min(hi, int(brut.get(k, out[k]))))
            except (TypeError, ValueError):
                pass
    return out


def enregistrer_reglages(desk, acteur, data):
    """Administrateur du serveur : partager ou non le moteur avec les postes, et les plafonds de charge."""
    if acteur[1] != 'administrateur':
        raise Stop('role_insuffisant')
    actuel = reglages(desk)
    nouveau = dict(actuel)
    if 'actif' in data:
        nouveau['actif'] = data.get('actif') in (True, 1, '1', 'oui', 'on', 'true')
    for k, (lo, hi) in BORNES.items():
        if k in data:
            try:
                v = int(data[k])
            except (TypeError, ValueError):
                raise Stop('demande_invalide') from None
            if not lo <= v <= hi:
                raise Stop('demande_invalide')
            nouveau[k] = v
    desk.setting(CLE_REGLAGES, nouveau)
    desk.audit('moteur_serveur56121_reglages', {**nouveau, 'par': str(acteur[0])[:80]})
    return nouveau


# ======================================================================================== serveur : moteur local et file
def config_moteur(config):
    """Connexion du modèle LOCAL du serveur (jamais un fournisseur externe ni un secours externe), ou ``None``."""
    try:
        from .redaction56121 import config_locale
        cfg = config_locale(config)
        if cfg:
            return cfg
    except Exception:   # noqa: BLE001 — aucun modèle local réglé par le routage
        pass
    try:
        from . import moteur56118 as M
        f = M.fournisseur(config)
        if f and f.get('enabled', True) and f.get('model') and M.est_local({**f, 'provider_type': M.TYPE}):
            return {**f, 'provider_id': M.ID, 'provider_type': M.TYPE, 'state_dir': config.get('state_dir', ''), 'external_policy_config': config}
    except Exception:   # noqa: BLE001
        pass
    return None


def _sonder(cfg):
    from .premier56121 import _sonder as sonde
    return sonde(cfg)


def _generer_local(cfg, messages, etape, longueur, temperature):
    """Appel du modèle local du serveur, après les étapes communes (politique, bouclier, socle de valeurs, compétences) : même transport
    que la rédaction locale du premier écran (``premier56121._rediger_local``), adresse locale exigée (jamais une adresse externe)."""
    from .moteur56118 import est_local
    from .premier56121 import _rediger_local
    if not est_local(cfg):
        raise Stop('moteur_serveur_indisponible')
    return _rediger_local(cfg, messages, etape, longueur, temperature, DELAI_GENERATION)


GENERATEUR = {'fn': _generer_local}                    # remplacé dans les essais (aucun modèle réel)


class _File:
    """File en mémoire du processus du serveur (un seul processus web) : tickets, fils de traitement, historique horaire par poste."""

    def __init__(self):
        self.verrou = threading.Condition()
        self.tickets = {}
        self.attente = deque()
        self.historique = {}
        self.fils = []

    def purger(self, maintenant):
        for k in [k for k, t in self.tickets.items() if maintenant - t['maj'] > GARDE_SECONDES and t['etat'] != 'en_cours']:
            self.tickets.pop(k, None)
        for poste in list(self.historique):
            self.historique[poste] = [x for x in self.historique[poste] if maintenant - x < 3600]
            if not self.historique[poste]:
                self.historique.pop(poste, None)

    def actifs(self, poste=None):
        return [t for t in self.tickets.values() if t['etat'] in ('attente', 'en_cours') and (poste is None or t['poste'] == poste)]

    def position(self, ident):
        try:
            return list(self.attente).index(ident) + 1
        except ValueError:
            return 0


FILE = _File()


def _assurer_fils(simultanes):
    with FILE.verrou:
        FILE.fils = [f for f in FILE.fils if f.is_alive()]
        while len(FILE.fils) < simultanes:
            f = threading.Thread(target=_travailler, daemon=True, name='moteur-serveur56121-%d' % len(FILE.fils))
            FILE.fils.append(f)
            f.start()


def _travailler():
    while True:
        with FILE.verrou:
            while not FILE.attente:
                if not FILE.verrou.wait(timeout=60):
                    if not FILE.attente:
                        FILE.fils = [f for f in FILE.fils if f is not threading.current_thread()]
                        return                       # fil inutile après une minute sans demande : relancé à la suivante
            ident = FILE.attente.popleft()
            t = FILE.tickets.get(ident)
            if t is None:
                continue
            t['etat'], t['maj'] = 'en_cours', time.monotonic()
        debut = time.monotonic()
        try:
            texte = str(GENERATEUR['fn'](t['cfg'], t['messages'], t['finalite'], t['longueur'], t['temperature']) or '')
            etat, erreur = ('termine', '') if texte.strip() else ('echec', 'generation_echec')
        except Stop as ex:
            texte, etat, erreur = '', 'echec', str(ex).split(':')[0][:60]
        except Exception:   # noqa: BLE001 — jamais un fil arrêté ; le poste reçoit un refus lisible
            texte, etat, erreur = '', 'echec', 'generation_echec'
        duree = int((time.monotonic() - debut) * 1000)
        with FILE.verrou:
            t.update(etat=etat, erreur=erreur, texte=texte[:REPONSE_MAX], maj=time.monotonic(), messages=None, cfg=None, duree_ms=duree)
        _auditer(t['config'], 'moteur_serveur56121_rendu', {'poste': t['poste'][:8], 'etat': etat, 'motif': erreur, 'duree_ms': duree,
                                                           'caracteres': len(texte)})


def _auditer(config, genre, detail):
    try:
        from .desk import Desk
        d = Desk(config)
        try:
            d.audit(genre, detail)
        finally:
            d.db.close()
    except Exception:   # noqa: BLE001 — le journal ne bloque jamais le rendu
        pass


def _valider(corps):
    messages = corps.get('messages')
    if not isinstance(messages, list) or not 0 < len(messages) <= MESSAGES_MAX:
        raise Stop('demande_invalide')
    propres, total = [], 0
    for m in messages:
        if not isinstance(m, dict) or m.get('role') not in ('system', 'user', 'assistant') or not isinstance(m.get('content'), str):
            raise Stop('demande_invalide')
        total += len(m['content'])
        propres.append({'role': m['role'], 'content': m['content']})
    if total > TEXTE_MAX:
        raise Stop('texte_trop_long')
    finalite = str(corps.get('finalite') or 'redaction_poste')
    if not FINALITE_RX.match(finalite):
        raise Stop('demande_invalide')
    try:
        longueur = max(LONGUEUR[0], min(LONGUEUR[1], int(corps.get('longueur') or 1400)))
        temperature = max(0.0, min(1.0, float(corps.get('temperature') if corps.get('temperature') is not None else 0.3)))
    except (TypeError, ValueError):
        raise Stop('demande_invalide') from None
    return propres, finalite, longueur, temperature


def _compte(desk, poste):
    compte = str(poste.get('utilisateur') or '')
    from .audiences5688 import role_of
    role = role_of(desk, compte) if compte else ''
    if role not in ROLES:
        raise Stop('compte_sans_droit')
    return compte, role


def etat_serveur(desk, poste=None):
    r = reglages(desk)
    cfg = config_moteur(desk.c) if r['actif'] else None
    pret = bool(cfg) and _sonder(cfg)
    with FILE.verrou:
        FILE.purger(time.monotonic())
        actifs = len(FILE.actifs())
        a_moi = len(FILE.actifs(poste['id'])) if poste else 0
    out = {'actif': r['actif'], 'disponible': bool(r['actif'] and pret), 'modele': str((cfg or {}).get('model') or '')[:120] if pret else '',
           'file': actifs, 'file_max': r['file_max'], 'par_poste': r['par_poste'], 'a_moi': a_moi}
    if not r['actif']:
        out['motif'] = 'moteur_serveur_desactive'
    elif not pret:
        out['motif'] = 'moteur_serveur_indisponible'
    return out


def soumettre(desk, poste, corps):
    """Serveur : une demande de rédaction d'un poste associé et approuvé (enveloppe déjà vérifiée) → ticket, ou refus lisible."""
    r = reglages(desk)
    if not r['actif']:
        raise Stop('moteur_serveur_desactive')
    compte, role = _compte(desk, poste)
    messages, finalite, longueur, temperature = _valider(corps)
    cfg = config_moteur(desk.c)
    if not cfg:
        raise Stop('moteur_serveur_indisponible')
    from .data_policy5689 import exiger
    from .policy567 import matter_ids
    dossiers = matter_ids(desk.c, [messages])
    exiger(desk.c, 'llm', 'ollama', finalite=finalite, dossiers=dossiers, labels=('dossier',) if dossiers else (), local=True,
           acteur=compte, role=role)
    maintenant = time.monotonic()
    with FILE.verrou:
        FILE.purger(maintenant)
        if len(FILE.actifs()) >= r['file_max']:
            raise Stop('serveur_plein')
        if len(FILE.actifs(poste['id'])) >= r['par_poste']:
            raise Stop('plafond_poste')
        if len(FILE.historique.get(poste['id'], [])) >= r['par_heure']:
            raise Stop('plafond_poste_heure')
        ident = secrets.token_hex(16)
        FILE.tickets[ident] = {'id': ident, 'poste': poste['id'], 'compte': compte, 'etat': 'attente', 'messages': messages, 'cfg': dict(cfg),
                               'finalite': finalite, 'longueur': longueur, 'temperature': temperature, 'texte': '', 'erreur': '',
                               'cree': maintenant, 'maj': maintenant, 'config': dict(desk.c), 'duree_ms': 0}
        FILE.attente.append(ident)
        FILE.historique.setdefault(poste['id'], []).append(maintenant)
        position = FILE.position(ident)
        FILE.verrou.notify()
    _assurer_fils(r['simultanes'])
    desk.audit('moteur_serveur56121_demande', {'poste': poste['id'][:8], 'compte': compte[:80], 'finalite': finalite,
                                               'caracteres': sum(len(m['content']) for m in messages), 'position': position})
    return {'ticket': ident, 'etat': 'attente', 'position': position}


def resultat(poste, corps):
    """Serveur : état d'un ticket de CE poste ; texte rendu une fois terminé (puis le ticket est oublié)."""
    ident = str(corps.get('ticket') or '')[:64]
    with FILE.verrou:
        FILE.purger(time.monotonic())
        t = FILE.tickets.get(ident)
        if t is None or t['poste'] != poste['id']:
            raise Stop('ticket_introuvable')
        out = {'ticket': ident, 'etat': t['etat'], 'position': FILE.position(ident)}
        if t['etat'] == 'termine':
            out['texte'] = t['texte']
            FILE.tickets.pop(ident, None)
        elif t['etat'] == 'echec':
            out['erreur'] = t['erreur'] or 'generation_echec'
            FILE.tickets.pop(ident, None)
    return out


def route_signee(desk, route, poste, corps):
    """Appelée par ``delegation56118.route_compagnon`` après la vérification de l'enveloppe (poste associé et approuvé)."""
    if route == 'ia_etat':
        return etat_serveur(desk, poste)
    if route == 'ia_demande':
        return soumettre(desk, poste, corps)
    return resultat(poste, corps)


# ======================================================================================== poste
_ETAT = {}
_ETAT_VERROU = threading.Lock()


def pause(secondes):
    time.sleep(secondes)


def _lien(desk):
    from . import delegation56118 as D
    li = D.lien(desk)
    if not li or li['etat'] == 'delie':
        raise Stop('poste_non_relie')
    if li['etat'] == 'revoque':
        raise Stop('poste_revoque')
    return li                                   # « à approuver » : le serveur tranche (403 « poste_non_approuve » tant que l'empreinte attend)


def _appel(desk, route, corps, transport=None):
    """Enveloppe signée vers le serveur ; une séquence déjà vue (tirage du compagnon au même instant) est reprise une fois."""
    from . import delegation56118 as D
    for essai in (0, 1):
        li = _lien(desk)
        statut, rep = D._signe(desk, li, route, corps, transport)
        code = str(rep.get('error') or '')
        if statut == 409 and code == 'enveloppe_rejouee' and not essai:
            pause(0.05)
            continue
        if statut == 200:
            return rep
        if code in ('poste_non_approuve',):
            raise Stop('poste_a_approuver')
        if code in ('poste_inconnu', 'poste_revoque'):
            raise Stop('poste_revoque')
        raise Stop(code or ('serveur_injoignable' if not statut else 'generation_echec'))
    raise Stop('serveur_injoignable')


def etat_poste(desk, transport=None, frais=False):
    """Poste : {'relie', 'etat', 'disponible', 'modele', 'file', 'message'} ; mémoire de 15 secondes (aucun appel à chaque affichage)."""
    from . import delegation56118 as D
    try:
        li = D.lien(desk)
    except Exception:   # noqa: BLE001
        li = None
    if not li or li['etat'] == 'delie':
        return {'relie': False, 'disponible': False, 'message': MESSAGES['poste_non_relie']}
    cle = (str(desk.c.get('state_dir')), li['serveur_url'])
    with _ETAT_VERROU:
        vu = _ETAT.get(cle)
        if vu and not frais and time.monotonic() - vu[0] < 15:
            return dict(vu[1])
    try:
        rep = _appel(desk, 'ia_etat', {}, transport)
        out = {'relie': True, 'etat': 'associe', 'disponible': bool(rep.get('disponible')), 'modele': str(rep.get('modele') or '')[:120],
               'file': int(rep.get('file') or 0), 'file_max': int(rep.get('file_max') or 0)}
        out['message'] = ('Le serveur du cabinet est prêt à rédiger pour ce poste (%s).' % out['modele']) if out['disponible'] else message(rep.get('motif'))
    except Stop as ex:
        code = str(ex).split(':')[0]
        out = {'relie': True, 'etat': li['etat'], 'disponible': False, 'motif': code, 'message': message(code)}
    with _ETAT_VERROU:
        if len(_ETAT) > 16:
            _ETAT.clear()
        _ETAT[cle] = (time.monotonic(), dict(out))
    return out


def rediger(desk, messages, finalite, acteur, longueur=1400, temperature=0.3, transport=None, delai=DELAI_POSTE):
    """Poste : rédaction confiée au moteur du serveur du cabinet ; rend le texte, ou lève ``Stop`` (code de ``MESSAGES``)."""
    from .data_policy5689 import exiger
    from .policy567 import matter_ids
    if not FINALITE_RX.match(str(finalite or '')):
        raise Stop('demande_invalide')
    propres = [{'role': str(m.get('role')), 'content': str(m.get('content') or '')} for m in messages if isinstance(m, dict)]
    dossiers = matter_ids(desk.c, [propres])
    exiger(desk.c, 'llm', 'serveur_cabinet', finalite=finalite, dossiers=dossiers, labels=('dossier',) if dossiers else (), local=True,
           acteur=str(acteur[0]), role=str(acteur[1]))
    debut = time.monotonic()
    depot = _appel(desk, 'ia_demande', {'messages': propres, 'finalite': finalite, 'longueur': int(longueur), 'temperature': float(temperature)},
                   transport)
    ticket = str(depot.get('ticket') or '')
    if not ticket:
        raise Stop('serveur_injoignable')
    desk.audit('moteur_serveur56121_confie', {'finalite': finalite, 'par': str(acteur[0])[:80], 'position': int(depot.get('position') or 0)})
    attente = INTERVALLE
    while True:
        if time.monotonic() - debut > delai:
            raise Stop('delai_depasse')
        pause(attente)
        rep = _appel(desk, 'ia_resultat', {'ticket': ticket}, transport)
        if rep.get('etat') == 'termine':
            texte = str(rep.get('texte') or '')
            desk.audit('moteur_serveur56121_recu', {'finalite': finalite, 'caracteres': len(texte),
                                                    'duree_ms': int((time.monotonic() - debut) * 1000)})
            return texte
        if rep.get('etat') == 'echec':
            raise Stop(str(rep.get('erreur') or 'generation_echec'))
        attente = min(attente * 1.25, 6.0)


# ======================================================================================== serveur : Paramètres › IA (administrateur)
PREFIXE = 'm56121/moteur-serveur/'
ROUTES_API = {'GET': ('etat',), 'POST': ('regler',)}
MAX_POST = 4_000


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    route = route[len(PREFIXE):] if route.startswith(PREFIXE) else ''
    return role == 'administrateur' and route in ROUTES_API.get('GET' if method == 'HEAD' else method, ())


def _out(valeur, status='200 OK'):
    return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
            'headers': [('Cache-Control', 'private, no-store')]}


def api(env, desk, auth, prefix, name, args, method):
    """``GET etat`` et ``POST regler`` (CSRF) : administrateur du serveur seulement."""
    from .web567 import actor
    acteur = actor(env)
    route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
    try:
        if not allowed(acteur[1], method, PREFIXE + route):
            raise Stop('role_insuffisant' if route in ROUTES_API['POST'] + ROUTES_API['GET'] else 'introuvable')
        if method in ('GET', 'HEAD'):
            return _out({**etat_serveur(desk), 'reglages': reglages(desk)})
        try:
            longueur = int(env.get('CONTENT_LENGTH') or 0)
        except ValueError:
            longueur = MAX_POST + 1
        if longueur > MAX_POST:
            raise Stop('demande_invalide')
        from .web440 import check_post
        data = check_post(env, auth)
        r = enregistrer_reglages(desk, acteur, data)
        return _out({'ok': True, 'reglages': r, 'message': ('Réglage enregistré : les postes reliés peuvent confier leurs rédactions au serveur.'
                                                             if r['actif'] else 'Réglage enregistré : le serveur ne rédige plus pour les postes.')})
    except Stop as ex:
        code = str(ex).split(':')[0]
        textes = {'role_insuffisant': 'Réservé à l’administrateur du cabinet.', 'introuvable': 'Introuvable.',
                  'origine_ou_csrf_refuse': 'Demande refusée (origine ou jeton de sécurité) : rechargez la page.'}
        return _out({'error': code, 'message': textes.get(code) or message(code)},
                    {'role_insuffisant': '403 Forbidden', 'introuvable': '404 Not Found'}.get(code, '422 Unprocessable Entity'))


def section_html(desk, prefix, role):
    """« IA du serveur pour les postes » (Paramètres › IA du serveur) : état du moteur, file, plafonds ; réglage pour l'administrateur."""
    from html import escape as e
    try:
        from .chatgpt5697 import est_poste
        if est_poste():
            return ''                          # un poste n'a pas de moteur à partager : section propre au serveur
    except Exception:   # noqa: BLE001
        pass
    r = reglages(desk)
    try:
        etat = etat_serveur(desk)
    except Exception:   # noqa: BLE001 — l'état du moteur reste dit comme inconnu
        etat = {'disponible': False, 'modele': '', 'file': 0}
    if not r['actif']:
        phrase = 'Le serveur ne rédige pas pour les postes.'
    elif etat.get('disponible'):
        phrase = 'Prêt : les postes reliés et approuvés peuvent confier leurs rédactions au modèle local du serveur (%s).' % etat.get('modele', '')
    else:
        phrase = MESSAGES['moteur_serveur_indisponible']
    tete = ('<section class="ax-card" id="moteur-serveur56121"><h2>IA du serveur pour les postes</h2>'
            '<p class="ax-muted">Un poste trop faible pour l’IA locale peut confier ses rédactions au modèle local de ce serveur, par la liaison '
            'chiffrée du poste (poste relié et approuvé). Jamais un service externe ; les droits du compte du poste, la politique des données et '
            'le journal s’appliquent. La file protège le serveur : au-delà des plafonds, le poste reçoit un message clair.</p>'
            '<p role="status">%s</p><p class="ax-muted">Demandes en file ou en cours : %d.</p>') % (e(phrase), int(etat.get('file') or 0))
    if role != 'administrateur':
        return tete + '</section>'
    champ = ('<label>%s <input type="number" name="%s" min="%d" max="%d" value="%d" required></label>')
    return tete + (
        '<form class="m5-form" data-api="%sregler" data-reload>'
        '<label class="ax-case"><input type="checkbox" name="actif" value="1"%s> Partager le modèle local du serveur avec les postes reliés</label>'
        '%s%s%s%s<button class="ax-btn" type="submit">Enregistrer</button></form></section>') % (
        e(PREFIXE, quote=True), ' checked' if r['actif'] else '',
        champ % ('Rédactions traitées en même temps', 'simultanes', *BORNES['simultanes'], r['simultanes']),
        champ % ('Demandes en file au plus', 'file_max', *BORNES['file_max'], r['file_max']),
        champ % ('Demandes à la fois pour un même poste', 'par_poste', *BORNES['par_poste'], r['par_poste']),
        champ % ('Demandes par heure pour un même poste', 'par_heure', *BORNES['par_heure'], r['par_heure']))

"""5.6.135 — travail complet confié à une IA externe : mêmes étapes et mêmes contrôles qu'avec une IA locale, à trois conditions.

1. L'avocat a fixé la dépense maximale d'un travail. Elle est vérifiée avant chaque envoi, dans la même transaction que les autres plafonds (``budget_ledger5689``).
2. Les confidences sont triées ici, par l'IA locale et le programme, avant le premier envoi. Sans IA locale, toutes les notes internes restent au cabinet.
3. Un dernier contrôle relit chaque message au moment de partir : s'il contient une phrase gardée, rien ne part.

Un travail confié à une IA locale reste local : ni secours, ni relais externe."""
from contextlib import contextmanager
import threading

from .common import Stop
from .navigation133 import tr

PLAFOND, MAXIMUM = 'externe135:plafond', 200      # dollars par travail
CONSEIL = 'externe135:conseil'
RELAIS = ('secours', 'hybrid_external', 'hybrid_config', 'routeur5682', 'budget_fallback')
MARQUEURS = ('pseudo_marqueur_inconnu', 'pseudo_marqueur_altere')      # l'IA a abîmé un nom masqué : la réponse est refusée, une seconde est demandée
MESSAGES = {
    'cout': 'Travail confié à une IA externe : environ %s $ au plus, plafond réglé à %s $. Les notes confidentielles restent au cabinet, les noms et les montants sont masqués.',
    'forfait': 'Travail confié à une IA externe, comprise dans votre abonnement. Les notes confidentielles restent au cabinet, les noms et les montants sont masqués.',
    'cher': 'Ce travail complet coûterait environ %s $ avec cette IA externe, au-dessus de votre plafond de %s $ : je ne l’ai pas lancé. Relevez le plafond dans Paramètres › Intelligence juridique, choisissez une IA locale, ou ajoutez « réponse rapide ».',
    'confidence': 'Je n’ai rien envoyé à l’IA externe : votre demande contient, dans la même phrase, une information confidentielle. Écrivez-la dans une phrase à part (elle restera au cabinet), ou choisissez une IA locale.',
    'sans_plafond': 'Réponse en un seul passage, sans le contrôle point par point : pour confier un travail complet à une IA externe, fixez sa dépense maximale dans Paramètres › Intelligence juridique.',
    'gardees': 'Gardé au cabinet, jamais transmis à l’IA externe (%d phrase(s)) : %s',
    'sans_tri': 'Aucune IA locale n’a pu trier vos notes internes : elles sont toutes restées au cabinet. Vérifiez que l’écrit tient compte des consignes du client.',
    'condition': 'À vérifier vous-même, l’IA externe ne l’a pas vu. %s',
    'rien': 'Toutes les pièces utiles sont des notes confidentielles : aucune n’a été envoyée. Choisissez une IA locale pour ce travail.',
    'sans_plafond_fin': 'Travail non lancé : fixez la dépense maximale d’un travail complet dans Paramètres › Intelligence juridique, ou choisissez une IA locale.',
    'arret_plafond': 'Le plafond de dépense a été atteint avant la fin des contrôles : je me suis arrêté, et je ne rends pas un texte non contrôlé. Relevez le plafond ou choisissez une IA locale, puis relancez.',
    'arret_confidence': 'Un message contenait une information gardée au cabinet : il n’est pas parti, et le travail est arrêté. Relancez avec une IA locale.',
    'arret': 'Ce travail n’a pas pu être terminé : l’IA externe n’a pas répondu. Relancez la demande, ou choisissez une IA locale.',
}
_etat = threading.local()


def externe(cfg):
    from .moteur56118 import est_local
    return not est_local(cfg)


def plafond(desk):
    """Dollars par travail, ou None : l'avocat n'a rien fixé, et rien ne part."""
    v = desk.settings(PLAFOND, None)
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v <= MAXIMUM else None


def lire_plafond(texte):
    """Saisie de l'écran : '' retire le plafond, donc le travail complet externe."""
    t = str(texte or '').strip().replace('\u202f', '').replace(' ', '').replace(',', '.').rstrip('$')
    if not t:
        return None
    try:
        v = round(float(t), 2)
    except ValueError:
        raise Stop('plafond_invalide') from None
    if not 0 < v <= MAXIMUM:
        raise Stop('plafond_invalide')
    return v


def _prix(cfg):
    return tuple(float(cfg.get(k) or 0) for k in ('input_usd_per_million', 'output_usd_per_million'))


def forfait(cfg):
    return cfg.get('canal') == 'abonnement'


def place(cfg, libre):
    """Les pièces tiennent dans ce que le fournisseur admet, et dans le plafond d'une requête."""
    from .modeles134 import JETONS_REPONSE
    libre = min(libre, int(cfg.get('max_context_chars') or 65_000) - 12_000)
    (entree, sortie), requete = _prix(cfg), float(cfg.get('per_request_budget_usd') or 0)
    if entree and requete and not forfait(cfg):      # même estimation prudente que ``budget567.reserve`` : deux octets par jeton
        libre = min(libre, int((requete * 1e6 - 2 * JETONS_REPONSE * sortie) / entree * 2 / 1.1) - 15_000)
    return libre


def cout(cfg, caracteres, plan):
    """Dollars, sans optimisme : nombre d'appels relevé en essai, trois caractères par jeton. 0 : abonnement."""
    if forfait(cfg):
        return 0.0
    entree, sortie = _prix(cfg)
    return (18 if plan['controle'] else 7) * ((caracteres + 9_000) / 3 * entree + 2_500 * sortie) / 1e6


def dollars(v):
    return ('%.2f' % max(v, .01)).replace('.', ',')


def consigne(question):
    """(ce qui peut partir, phrases gardées, vrai si une confidence est dans la phrase même de la demande)."""
    from . import controles134 as R
    from .approfondi133 import _VERBE
    tues = set(R._confidences(question))      # noqa: SLF001
    if not tues:
        return question, [], False
    dites, gardees, melee = [], [], False
    for x in R._phrases(question):      # noqa: SLF001
        if x in tues and not _VERBE.search(x) and not x.endswith('?'):      # une question reste la demande : « Quel délai ? Ne parle pas des honoraires. »
            gardees.append(x)
            continue
        dites.append(x)
        melee = melee or bool(x in tues and R._confidences(x))      # noqa: SLF001 — prise seulement parce que la suivante dit « ne le dites pas » : la demande elle-même ne confie rien
    return '\n'.join(dites), gardees, melee or not dites


def avant(desk, cfg, question, caracteres, plan):
    """(lancer, phrase pour l'avocat). (False, '') : parcours habituel."""
    limite = plafond(desk)
    if limite is None and not forfait(cfg):
        return False, ''
    if consigne(question)[2]:
        return False, tr(MESSAGES['confidence'])
    if forfait(cfg):
        return True, tr(MESSAGES['forfait'])
    if not any(_prix(cfg)):      # tarif inconnu : le plafond ne pourrait pas être tenu
        return False, ''
    prevu = cout(cfg, caracteres, plan)
    if prevu > limite:
        return False, tr(MESSAGES['cher']) % (dollars(prevu), dollars(limite))
    return True, tr(MESSAGES['cout']) % (dollars(prevu), dollars(limite))


def conseil(desk, cfg, question):
    """Phrase ajoutée à une réponse en un seul passage ; '' le reste du temps."""
    from .approfondi133 import actif as travaux_actifs, demande
    if not externe(cfg) or forfait(cfg) or plafond(desk) is not None or not travaux_actifs(desk) or not demande(question):
        return ''
    jour = str(desk.now())[:10]
    if desk.settings(CONSEIL, '') == jour:
        return ''
    desk.setting(CONSEIL, jour)
    return tr(MESSAGES['sans_plafond'])


# ---------------------------------------------------------------------------------------- pendant le travail
@contextmanager
def cadre(desk, cfg, cle, gardees=()):
    """Posé pour tout le travail, sur ce fil. IA locale : aucun envoi externe. IA externe : le plafond, et les phrases qui ne sortent pas."""
    precedent = getattr(_etat, 'cadre', None)
    dehors = externe(cfg)
    _etat.cadre = {'externe': dehors, 'cle': cle, 'plafond': plafond(desk) if dehors and not forfait(cfg) else None, 'gardees': list(gardees), 'tues': []}
    retenir(gardees)
    try:
        yield _etat.cadre
    finally:
        _etat.cadre = precedent


def actif():
    return getattr(_etat, 'cadre', None)


def sans_relais(cfg):
    return {k: v for k, v in cfg.items() if k not in RELAIS}


def _nu(texte):
    from .travail133 import _simple
    return ' %s ' % _simple(texte)


def retenir(phrases, dites=''):
    """Phrases que plus aucun message ne doit contenir. Celle qu'une pièce communicable dit aussi n'est pas une confidence."""
    c, connu = actif(), _nu(dites)
    if c:
        c['tues'] += [n for n in (_nu(x) for x in phrases) if len(n.split()) >= 4 and n not in connu and n not in c['tues']]


def verifier_sortie(messages):
    """Appelé par ``Model`` avant tout envoi hors du cabinet, avant même le masquage des noms."""
    c = actif()
    if not c:
        return
    if not c['externe']:
        raise Stop('externe135_interdit')
    if c['tues']:
        dit = _nu('\n'.join(str(m.get('content') or '') for m in messages))
        if any(x in dit for x in c['tues']):
            raise Stop('externe135_confidence')


def plafond_du_travail():
    """(clé, dollars) lus par la réservation de budget, ou None."""
    c = actif()
    return (c['cle'], c['plafond']) if c and c['externe'] and c['plafond'] else None


def ia_locale(desk):
    """``appeler(systeme, demande, schema)`` d'une IA de ce cabinet, pour le tri et la relecture des confidences ; None si aucune ne répond."""
    from . import ia_travaux134 as T
    from .model import Model
    from .modeles134 import JETONS_REPONSE
    try:
        base = {'url': 'http://127.0.0.1:11434', **sans_relais(desk.c.get('ollama') or {}), 'provider_type': 'ollama'}
        if not base.get('model'):
            return None
        modele = Model(sans_relais(T.config(desk, 'assistant', base)))
    except Exception as ex:   # noqa: BLE001 — sans IA locale, rien ne s'ouvre
        desk.audit('externe135_tri_indisponible', {'motif': type(ex).__name__})
        return None

    def appeler(systeme, demande, schema=None):
        try:
            return modele.complete([{'role': 'system', 'content': systeme}, {'role': 'user', 'content': demande}], temperature=0, max_tokens=JETONS_REPONSE, json_schema=schema)
        except Stop as ex:
            from .arret5643 import STOP_CODES
            if str(ex).split(':')[0] in STOP_CODES:
                raise
            desk.audit('externe135_tri_indisponible', {'motif': str(ex).split(':')[0]})
            return ''
    return appeler


def separer(desk, question, pieces):
    """{'visibles', 'classees', 'consignes', 'juge', 'lignes'} : ce que l'IA externe lira, et ce qui reste ici pour les contrôles."""
    from . import cloison135 as N
    from .travail133 import SYSTEME, _objet
    c = actif() or {}
    siennes = [{'id': 'consigne', 'titre': 'Note interne : consigne de l’avocat', 'texte': '\n'.join(c['gardees']), 'reservee': True}] if c.get('gardees') else []
    toutes = [*pieces, *siennes]
    liste = N.phrases(toutes, question)
    if not liste:
        return {'visibles': pieces, 'classees': pieces, 'consignes': [], 'juge': None, 'lignes': [], 'originales': pieces}
    for x in liste:      # ce que l'avocat a confié dans sa demande ne s'ouvre jamais
        x['tue'] = x['tue'] or x['piece'].get('id') == 'consigne'
    juge = ia_locale(desk)
    reponse = _objet(juge(SYSTEME, N.invite(question, liste[:N.MAX_PHRASES]), N.SCHEMA)) if juge else {}
    visibles, classees, consignes = N.separer(reponse, toutes, liste, question)
    tues = [p for p in classees if p.get('reservee')]
    phrases = [x for p in tues for x in p['texte'].split('\n') if x.strip()]
    retenir(phrases, '\n'.join(p['texte'] for p in visibles))
    lignes = []
    if phrases:
        lignes.append(tr(MESSAGES['gardees']) % (len(phrases), ' ; '.join('« %s »' % (x[:140] + ('…' if len(x) > 140 else '')) for x in phrases[:6]) + (' …' if len(phrases) > 6 else '')))
    if not reponse:
        lignes.append(tr(MESSAGES['sans_tri']))
    return {'visibles': visibles, 'classees': classees, 'consignes': consignes, 'juge': juge if reponse else None, 'lignes': lignes, 'originales': pieces}


def motif(code):
    """Phrase rendue dans la discussion quand le travail s'arrête."""
    if code.startswith('budget_'):
        return tr(MESSAGES['arret_plafond'])
    return tr(MESSAGES[{'externe135_confidence': 'arret_confidence', 'externe135_rien': 'rien'}.get(code, 'arret')])

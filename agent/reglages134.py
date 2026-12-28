"""5.6.134 (lot ALRE) : quatre modes de recherche dans les pièces, et leurs paramètres avancés.

« Automatique » est le réglage d'origine : une question courte est cherchée tout de suite ; un travail complet est relu par l'IA locale, qui lit d'abord la
liste des pièces. Les trois autres modes imposent un même niveau partout. Une IA externe ne relit jamais les passages, quel que soit le mode : seul un modèle
local le fait. À la voix, aucune IA ne s'ajoute. Aucun réglage n'est nécessaire pour travailler."""
from .common import Stop

CLE = 'alre134:reglages'
MODES = {'auto': 'Automatique', 'rapide': 'Rapide', 'equilibre': 'Équilibré', 'fiable': 'Haute fiabilité'}
# reformuler : la question est aussi cherchée avec les mots probables de la pièce ; liste : l'IA lit la liste des pièces ; tours : relectures au plus ; entieres : longues pièces lues en entier
NIVEAUX = {'rapide': {'reformuler': False, 'relire': False, 'liste': False, 'tours': 0},
           'equilibre': {'reformuler': True, 'relire': True, 'liste': False, 'tours': 2},
           'fiable': {'reformuler': True, 'relire': True, 'liste': True, 'tours': 3, 'entieres': 3}}
# « Automatique », travail complet : un seul tour. Les tours suivants n'ont presque rien changé dans nos mesures (docs/MESURE-RECHERCHE-5.6.134.md).
TRAVAIL = {'reformuler': True, 'relire': True, 'liste': True, 'tours': 1, 'entieres': 3}
QUESTION = {'reformuler': True, 'relire': False, 'liste': False, 'tours': 0}      # « Automatique », question courte : la recherche d'avant la 5.6.134
TOURS, LUS = (1, 2, 3), (20, 40)
DEFAUT = {'mode': 'auto', 'relecteur': '', 'tours': 0, 'lus': 40, 'liste': 'auto'}


def _propre(brut):
    from .ia_locale56108 import SAFE_MODELE
    b, r = brut if isinstance(brut, dict) else {}, dict(DEFAUT)
    entier = lambda k, permis: b[k] if isinstance(b.get(k), int) and not isinstance(b[k], bool) and b[k] in permis else DEFAUT[k]   # noqa: E731
    r.update(tours=entier('tours', (0, *TOURS)), lus=entier('lus', LUS))
    r['mode'] = b['mode'] if b.get('mode') in MODES else 'auto'
    r['liste'] = b['liste'] if b.get('liste') in ('auto', 'oui', 'non') else 'auto'
    r['relecteur'] = b['relecteur'] if isinstance(b.get('relecteur'), str) and SAFE_MODELE.match(b['relecteur']) else ''
    return r


def lire(desk):
    return _propre(desk.settings(CLE, {}))


def enregistrer(desk, owner, data, relecteurs):
    """``relecteurs`` : modèles locaux installés, ou None si Ollama ne répond pas (le modèle déjà choisi peut alors rester)."""
    if data.get('mode') not in MODES:
        raise Stop('mode')
    avant, nom = lire(desk), str(data.get('relecteur') or '')
    if nom and nom != avant['relecteur'] and nom not in (relecteurs or ()):
        raise Stop('modele_absent')
    nombre = lambda k: int(data[k]) if str(data.get(k) or '').isdigit() else 0   # noqa: E731
    r = _propre({'mode': data['mode'], 'relecteur': nom, 'tours': nombre('tours'), 'lus': nombre('lus'), 'liste': data.get('liste')})
    desk.setting(CLE, r)
    desk.audit('alre134_regle', {**r, 'par': str(owner)[:120]})
    return r


def local(modele):
    """Un modèle d'essai sans configuration est tenu pour local ; un service externe ne l'est jamais."""
    from .moteur56118 import est_local
    cfg = getattr(modele, 'cfg', None)
    return modele is not None and (not cfg or est_local(cfg))


def lecteur(desk, modele, nom):
    """L'IA qui relit : celle qui rédige, ou le modèle local choisi. Modèle choisi indisponible : celle qui rédige, si elle est locale ; sinon personne."""
    from .approfondi133 import meme_modele
    if nom and not meme_modele(nom, (getattr(modele, 'cfg', None) or {}).get('model')):
        from .model import Model
        from .moteur56118 import est_local
        try:
            cfg = {k: v for k, v in (desk.c.get('ollama') or {}).items() if k not in ('secours', 'hybrid_external', 'hybrid_config', 'routeur5682', 'choix56109')}
            cfg['model'] = nom
            if est_local(cfg):
                return Model(cfg)
        except Exception as ex:   # noqa: BLE001 — le motif est au journal ; la recherche continue
            desk.audit('alre134_relecteur_indisponible', {'motif': type(ex).__name__})
    return modele if local(modele) else None


def plan(desk, modele, travail=False, mode=None):
    """Ce que fera cette recherche. ``travail`` : travail complet. ``mode`` : impose un mode pour cette fois (essai dans « Diagnostics »)."""
    from .modeles134 import mode as mode_travail
    r = lire(desk)
    choisi = mode if mode in MODES else r['mode']
    if choisi == 'auto':
        p = dict(TRAVAIL if travail and mode_travail(desk) != 'rapide' else QUESTION)
    else:
        p = dict(NIVEAUX[choisi])
    if p['relire']:
        p['tours'] = r['tours'] or p['tours']
        p['liste'] = p['liste'] if r['liste'] == 'auto' else r['liste'] == 'oui'
        p['lecteur'] = lecteur(desk, modele, r['relecteur'])
        p['relire'] = p['lecteur'] is not None
    return {**p, 'mode': choisi, 'lus': r['lus']}

"""5.6.134 (ALRE-2) : changer le modèle d'empreintes, ou refaire l'index, sans jamais perdre celui qui sert.

Le nouvel index est calculé À CÔTÉ, en tâche de fond, dossier par dossier. Tant que l'avocat n'a pas choisi, toutes les recherches utilisent l'index actuel.
Il compare les deux sur une question de son choix, puis décide ; l'ancien index reste sur le disque et un bouton y revient. Les empreintes ne sont pas des
preuves : elles se recalculent toujours depuis les pièces, et rien ici ne touche aux pièces.

Refaire l'index avec le même modèle suit le même chemin : la nouvelle génération porte le nom ``modèle#2``. Le moteur reçoit le nom sans ce numéro."""
import re
from datetime import datetime, timezone

from .common import Stop

CLE = 'alre134:index'
CONSEILLE = 'bge-m3'       # le meilleur des trois modèles comparés, voir docs/MESURE-RECHERCHE-5.6.134.md
VERS = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/-]{0,118}(?:#\d{1,3})?')


def _propre(brut):
    brut = brut if isinstance(brut, dict) else {}
    nom = lambda k: brut[k] if isinstance(brut.get(k), str) and VERS.fullmatch(brut[k]) else ''   # noqa: E731
    tours = brut.get('tours') if isinstance(brut.get('tours'), dict) else {}
    return {'prepare': nom('prepare'), 'ancien': nom('ancien'), 'version': int(brut.get('version') or 0),
            'tours': {k: v for k, v in tours.items() if isinstance(k, str) and isinstance(v, int) and v > 1}}


def reglage(state_dir):
    from .moteur56118 import _lire_setting
    return _propre(_lire_setting(state_dir, CLE))


def separer(nom):
    """« modèle#3 » -> (« modèle », 3) ; sans numéro, la première génération."""
    base, _, n = str(nom).partition('#')
    return base, int(n) if n.isdigit() else 1


def nommer(base, tour):
    return base if tour < 2 else '%s#%d' % (base, tour)


def generation(state_dir, base):
    """Nom des empreintes en service pour ce modèle."""
    return nommer(base, reglage(state_dir)['tours'].get(base, 1))


def actif(config):
    from .rag import modele_effectif
    return modele_effectif(config.get('rag'), config.get('state_dir'))


def sur_moteur_local(config):
    from .moteur56118 import modele_index
    return bool(modele_index(config.get('state_dir')))


def _index(config, modele=''):
    from .index import DocumentIndex
    rag = dict(config.get('rag') or {})
    return DocumentIndex(config['state_dir'], {**rag, 'modele134': modele} if modele else rag, config.get('ollama'))


def _noter(desk, r, action, owner):
    r = {**r, 'version': r['version'] + 1, 'le': datetime.now(timezone.utc).isoformat(timespec='seconds')}
    desk.setting(CLE, r)
    desk.audit('index134', {'action': action, 'par': str(owner)[:120], 'prepare': r['prepare'], 'ancien': r['ancien']})


def meme(a, b):
    """Ollama nomme « bge-m3:latest » ce que l'on appelle « bge-m3 »."""
    return a.removesuffix(':latest') == b.removesuffix(':latest')


def preparer(desk, owner, modele, installes):
    """Commence le nouvel index. Même modèle que l'index en service : une nouvelle génération est refaite entièrement."""
    if sur_moteur_local(desk.c):
        raise Stop('moteur_local')
    choix = next((m for m in installes if meme(m, modele)), '')
    if not choix:
        raise Stop('modele_absent')
    r, (base, tour) = reglage(desk.c['state_dir']), separer(actif(desk.c))
    if meme(choix, base):
        vise = nommer(base, max(tour, separer(r['ancien'])[1] if meme(separer(r['ancien'])[0], base) else 1) + 1)
    else:
        vise = nommer(choix, r['tours'].get(choix, 1))
    _noter(desk, {**r, 'prepare': vise}, 'preparer', owner)
    relancer(desk)
    return vise


def relancer(desk):
    """Un seul travail suffit : il complète tous les dossiers, l'un après l'autre."""
    i = _index(desk.c)
    try:
        mids = [r[0] for r in i.db.execute('SELECT DISTINCT matter FROM knowledge_chunks ORDER BY matter')]
    finally:
        i.db.close()
    connus = _dossiers(desk)
    mid = next((m for m in mids if m in connus), None)
    if mid:
        desk.enqueue('index', {'matter': mid}, priority=60)


def _dossiers(desk):
    from .desk import load_matters
    return {m['id'] for m in load_matters(desk.c)}


def abandonner(desk, owner):
    """Arrête la préparation. Ce qui est calculé reste rangé sous son nom : reprendre plus tard ne recommence pas à zéro."""
    r = reglage(desk.c['state_dir'])
    _noter(desk, {**r, 'prepare': ''}, 'abandonner', owner)


def _basculer(desk, owner, vers, action, ecrire):
    """``ecrire(modèle)`` : enregistre le modèle dans la configuration du cabinet, par le chemin habituel."""
    if sur_moteur_local(desk.c):
        raise Stop('moteur_local')
    avant, r = actif(desk.c), reglage(desk.c['state_dir'])
    base, tour = separer(vers)
    if vers == avant:
        raise Stop('deja')
    if base != separer(avant)[0]:
        ecrire(base)
        desk.c['rag'] = {**(desk.c.get('rag') or {}), 'embedding_model': base}
    tours = {k: v for k, v in r['tours'].items() if k != base}
    if tour > 1:
        tours[base] = tour
    _noter(desk, {**r, 'prepare': '', 'ancien': avant, 'tours': tours}, action, owner)


def adopter(desk, owner, ecrire):
    r = reglage(desk.c['state_dir'])
    if not r['prepare']:
        raise Stop('rien')
    _basculer(desk, owner, r['prepare'], 'adopter', ecrire)


def revenir(desk, owner, ecrire):
    r = reglage(desk.c['state_dir'])
    if not r['ancien']:
        raise Stop('rien')
    _basculer(desk, owner, r['ancien'], 'revenir', ecrire)


# ------------------------------------------------------------------------------------------------ travail de fond et avancement
def _manquants(db, modele):
    """{dossier: passages sans empreinte de ce modèle}."""
    return dict(db.execute('SELECT c.matter,COUNT(*) FROM knowledge_chunks c WHERE NOT EXISTS (SELECT 1 FROM knowledge_embeddings e WHERE e.matter=c.matter AND '
                           'e.source_id=c.source_id AND e.chunk_no=c.chunk_no AND e.model=?) GROUP BY c.matter ORDER BY c.matter', (modele,)).fetchall())


def _longues(db, modele):
    """{dossier: longues pièces sans fenêtres de ce modèle}."""
    from .passages133 import _faites
    from .passages133 import _longues as L
    out = {}
    for (mid,) in db.execute('SELECT DISTINCT matter FROM knowledge_chunks').fetchall():
        n = len(set(L(db, mid)) - _faites(db, mid, modele))
        if n:
            out[mid] = n
    return out


def avancement(desk, modele):
    """(passages prêts, passages, longues pièces à préparer) ; lecture seule."""
    i = _index(desk.c, modele)
    try:
        total = i.db.execute('SELECT COUNT(*) FROM knowledge_chunks').fetchone()[0]
        return total - sum(_manquants(i.db, modele).values()), total, sum(_longues(i.db, modele).values())
    finally:
        i.db.close()


def avancer(desk, matter, arret=None, secondes=20.0):
    """Dans le travail ``index`` d'un dossier, une fois l'index en service à jour : un peu du nouvel index. Le dossier du travail d'abord, puis les autres.
    Rend None quand rien n'est à préparer, sinon {'calcules', 'reste'} ; ``reste`` : un autre travail est utile."""
    import time
    from .index133 import en_pause
    from .passages133 import sens
    vise = reglage(desk.c['state_dir'])['prepare']
    if not vise or sur_moteur_local(desk.c):
        return None
    i, fin, calcules, erreur = _index(desk.c, vise), time.monotonic() + secondes, 0, ''
    try:
        reste = {**_longues(i.db, vise), **_manquants(i.db, vise)}
        ordre = sorted((m for m in reste if not en_pause(desk, m)), key=lambda m: (m != matter['id'], m))
        while ordre and not erreur and time.monotonic() < fin and not (arret and arret()):
            r = sens(i, ordre[0], max(1.0, fin - time.monotonic()), arret)
            erreur = r['embeddings'].get('error') or (r.get('fenetres') or {}).get('erreur') or ''
            calcules += r['embeddings'].get('created', 0) + (r.get('fenetres') or {}).get('faites', 0)
            if r['embeddings'].get('pending') or (r.get('fenetres') or {}).get('restantes'):
                break
            ordre.pop(0)
        return {'calcules': calcules, 'reste': bool(ordre) and not erreur and calcules > 0, 'erreur': erreur}
    finally:
        i.db.close()


# ------------------------------------------------------------------------------------------------ comparaison
def comparer(desk, owner, mid, question, modeles, nombre=5):
    """[(modèle, [(pièce, page, extrait)])] : la même question, posée à chaque index, sous les mêmes droits et sans IA de rédaction."""
    from .recherche5695 import chercher
    out = []
    for modele in modeles:
        i = _index(desk.c, modele)
        try:
            trouves, etat = chercher(desk, mid, question, nombre, owner, None, index=i, memoire=False)
            if etat.get('refus'):
                raise Stop('refus')
            out.append((modele, [(p['nom'], p.get('page'), ' '.join(p['extrait'].split())[:260]) for p in trouves], bool(etat.get('erreur_semantique'))))
        finally:
            i.db.close()
    return out


# ------------------------------------------------------------------------------------------------ pour l'écran (``ecran_alre134``)
ERREURS = {
    'moteur_local': 'L’index est confié au moteur local d’AxiorHub. Rendez-le d’abord à Ollama dans Paramètres › IA.',
    'modele_absent': 'Ce modèle n’est pas installé dans Ollama. Installez-le d’abord avec « Configurer l’IA locale ».',
    'deja': 'Cet index est déjà en service.', 'rien': 'Rien à faire : aucun autre index n’est prêt.',
    'refus': 'Ce dossier ne vous est pas ouvert.', 'question': 'Choisissez un dossier et écrivez une question.',
    'role': 'Seul un administrateur du cabinet peut changer l’index.'}


def lisible(nom):
    base, tour = separer(nom)
    return base.removesuffix(':latest') + (' (index refait n° %d)' % (tour - 1) if tour > 1 else '')


def installes(desk):
    """(modèles d'empreintes, modèles qui rédigent) installés dans Ollama ; (None, None) si Ollama ne répond pas."""
    from .ia_locale56108 import adresse_cible, modeles_installes
    try:
        tous = [m for m in modeles_installes(adresse_cible(desk)) if m['local']]
    except Stop:
        return None, None
    return [m['nom'] for m in tous if m['embedding']], [m['nom'] for m in tous if not m['embedding']]

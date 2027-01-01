"""5.6.135 — ce qui reste au cabinet quand une IA externe répond, hors du travail complet (``externe135``) : réponse rapide, projets de courriel, missions, équipe d'agents.

Posé au seul point par où tout sort (``Model``, avant même le masquage des noms) :
- une note interne (entretien, instructions, analyse, compte rendu) n'est pas transmise ; l'IA sait seulement qu'une note existe ;
- d'un courriel ou d'une autre pièce, seules les phrases confiées sont retirées : le reste est l'objet même de la demande ;
- une phrase gardée une fois est retirée de tout ce qui part ensuite pour la même demande.
Le tri est fait par le programme seul : aucune attente, aucune IA. Dans le doute, la note reste ici et l'avocat le lit."""
from contextlib import contextmanager
from functools import wraps
import json
import re
import threading

from .common import Stop
from .navigation133 import tr

RETENUE, TITRE = '[Note interne gardée au cabinet : contenu non transmis.]', 'Note interne'
REPONSE = '[Réponse fondée sur des notes internes : non transmise.]'
AVERTIR = ' Des informations internes au cabinet ne te sont pas transmises : ne conclus jamais qu’un élément est absent du dossier ; dis plutôt qu’il est à vérifier.'
MESSAGES = {
    'notes': 'Notes internes gardées au cabinet, que l’IA externe n’a pas lues : %s. Pour une réponse qui en tient compte, choisissez une IA locale.',
    'dite': 'Gardé au cabinet, non lu par l’IA externe : %d note(s) interne(s), %d phrase(s) confidentielle(s). Pour une réponse qui en tient compte, choisissez une IA locale.',
    'consignes': 'Vos consignes et objectifs enregistrés pour ce dossier sont restés au cabinet : l’IA externe ne les a pas lus.',
}
_TEXTES = ('excerpt', 'texte', 'text', 'content', 'contenu', 'extrait', 'body', 'corps', 'resultat', 'texte_de_la_page')
_TITRES = ('path', 'chemin', 'title', 'titre', 'subject', 'objet', 'name', 'nom', 'document', 'fichier', 'filename', 'piece')
_CABINET = frozenset({'strategic_analysis', 'evidence_matrix', 'act_project'})
_DROIT = frozenset({'droit', 'reference_officielle', 'source_juridique_verifiee', 'piste_juridique_a_verifier', 'outil', 'available_slot'})
_DU_CABINET = {'objectifs_et_consignes', 'arguments_abandonnes_ne_pas_reprendre', 'conflits_de_consignes_a_signaler', 'consignes_permanentes_du_dossier'}
_DOSSIER_NOTES = re.compile(r"/(?:notes?(?: internes?| du cabinet| cabinet| d[’' ]entretiens?)?|internes?)/[^/]*$", re.I)
_NOTE = re.compile(r"\b(?:notes?|entretien|internes?|instructions?|consignes?|comptes?[- ]rendus?|suivi)\b", re.I)
_CONNU_DE_TOUS = re.compile(r"\b(?:conclusions|jugement|arr[êe]t|ordonnance|assignation|requ[êe]te|m[ée]moire en|proc[èe]s-verbal|attestation|constat|expertise|commandement|signification)\b", re.I)
_etat = threading.local()


# ------------------------------------------------------------------------------------------------ une demande
@contextmanager
def ouvrir():
    """Le temps d'une demande : ce qui a été gardé reste gardé, et l'avocat peut le lire à la fin."""
    precedent = getattr(_etat, 'c', None)
    if precedent is None:
        _etat.c = {'notes': [], 'ids': set(), 'phrases': [], 'tues': [], 'prives': {}, 'dites': '', 'consignes': False}
    try:
        yield _etat.c
    finally:
        _etat.c = precedent


@contextmanager
def seulement(phrases):
    """Les seules phrases à retirer pour cet appel : l'équipe d'agents a déjà trié, et certaines phrases d'une note peuvent être dites."""
    precedent = getattr(_etat, 'c', None)
    _etat.c = {'notes': [], 'ids': set(), 'phrases': [], 'tues': [], 'prives': {}, 'dites': '', 'consignes': False}
    _garder(phrases)
    try:
        yield
    finally:
        _etat.c = precedent


def demande(fonction):
    @wraps(fonction)
    def appeler(*a, **k):
        with ouvrir():
            return fonction(*a, **k)
    return appeler


def _c():
    return getattr(_etat, 'c', None)


def _mots(x):
    return re.findall(r'\w+', str(x))


def _garder(phrases, minimum=3):
    c = _c()
    for x in phrases:
        m = _mots(x)
        if len(m) >= minimum and m not in c['tues']:
            c['tues'].append(m)
            c['phrases'].append(' '.join(str(x).split()))


def confier(texte):
    """Une réponse passée fondée sur des notes internes : elle ne part pas telle quelle avec la suite de la discussion."""
    if _c() is not None and str(texte or '').strip():
        _c()['prives'][str(texte)] = REPONSE


def lignes():
    """Ce que l'avocat lit : les notes et les phrases restées au cabinet."""
    from .externe135 import MESSAGES as E
    c, out = _c(), []
    if not c:
        return out
    if c['notes']:
        out.append(tr(MESSAGES['notes']) % (' ; '.join(c['notes'][:6]) + (' …' if len(c['notes']) > 6 else '')))
    if c['phrases']:
        out.append(tr(E['gardees']) % (len(c['phrases']), ' ; '.join('« %s »' % (x[:140] + ('…' if len(x) > 140 else '')) for x in c['phrases'][:6]) + (' …' if len(c['phrases']) > 6 else '')))
    if c['consignes']:
        out.append(tr(MESSAGES['consignes']))
    return out


def phrase():
    """Sous la réponse, dans la discussion : ce texte peut être copié dans une lettre, il ne redit donc ni la confidence ni le titre de la note."""
    c = _c()
    if not c:
        return ''
    return '\n\n'.join(([tr(MESSAGES['dite']) % (len(c['notes']), len(c['phrases']))] if c['notes'] or c['phrases'] else []) + ([tr(MESSAGES['consignes'])] if c['consignes'] else []))


def non_lues():
    """Identifiants des sources que l'IA externe n'a pas lues : elles ne sont pas des sources de sa réponse."""
    return set(_c()['ids']) if _c() else set()


# ------------------------------------------------------------------------------------------------ le tri d'une pièce
_ENTETE = ('id', 'source', 'kind', 'matter', 'partial', 'path', 'fichier', 'chemin', 'piece', 'document', 'titre', 'title', 'source_paths')


def _nom(s):
    return str(next((s[k] for k in _TITRES if isinstance(s.get(k), str) and s[k].strip()), ''))


def _texte(s):
    return next((k for k in _TEXTES if isinstance(s.get(k), str) and s[k].strip()), '')


def _fichier(s):
    """Pièce désignée par son fichier : sa note reste ici même quand son texte est rangé plus bas (analyse par sections, relevé)."""
    return any(isinstance(s.get(k), str) and s[k].strip() for k in ('path', 'fichier', 'chemin', 'piece', 'document'))


def _ecrits(x, niveau=0):
    if isinstance(x, str):
        return [x]
    return [t for y in (x.values() if isinstance(x, dict) else x if isinstance(x, list) else ()) for t in _ecrits(y, niveau + 1)] if niveau < 8 else []


def _courriel(s):
    return str(s.get('kind') or '').startswith(('courriel', 'email', 'liste_courriels')) or str(s.get('source_kind') or '').startswith('email') or any(isinstance(s.get(k), str) and '@' in s[k] for k in ('from', 'sender', 'de', 'expediteur'))


def interne(s):
    """Note du cabinet ou du client : rien n'en sort. Un courriel n'en est pas une : il est trié phrase par phrase."""
    from . import controles134 as R
    from .sortie135 import _NOTE_CABINET, _TITRE_CABINET
    genre, chemin = str(s.get('kind') or ''), _nom(s)
    if genre in _DROIT or _courriel(s):
        return False
    if genre in _CABINET or any(_titre_interne(x) for x in s.get('source_paths') or () if isinstance(x, str)):
        return True
    texte = str(s.get(_texte(s)) or '')
    nom = chemin.rsplit('/', 1)[-1]
    return _titre_interne(chemin) or bool(_TITRE_CABINET.search(nom) or _NOTE_CABINET.search(texte[:600])
                                          or R._VISITE.search(texte) and not R._DE_L_ADVERSAIRE.search(nom) and not R._ACTE_COMMUN.search(nom) and not _CONNU_DE_TOUS.search(nom))      # noqa: SLF001


def titre_interne(chemin):
    """Une image ou un scan n'a pas de texte à lire : son titre décide."""
    from .sortie135 import _TITRE_CABINET
    return _titre_interne(chemin) or bool(_TITRE_CABINET.search(str(chemin or '').rsplit('/', 1)[-1]))


def _titre_interne(chemin):
    from . import controles134 as R
    nom = str(chemin).rsplit('/', 1)[-1]
    if _DOSSIER_NOTES.search(str(chemin)):
        return True
    return bool(R._INTERNE.search(nom)) and (bool(_NOTE.search(nom)) or not R._ACTE_COMMUN.search(nom))      # noqa: SLF001 — « Contrat confidentiel » : les deux parties l'ont signé


def confidences(s):
    """[phrase] confiées dans un courriel ou une pièce qui, pour le reste, peut être lue."""
    from . import controles134 as R
    from .cloison135 import _LIMITE
    from .fiabilite135 import valeurs
    from .sortie135 import confiee
    titre, texte = _nom(s).rsplit('/', 1)[-1], str(s.get(_texte(s)) or '')
    if str(s.get('kind') or '') in _DROIT or not _courriel(s) and (R._ACTE_COMMUN.search(titre) or R._DE_L_ADVERSAIRE.search(titre) or _CONNU_DE_TOUS.search(titre)):      # noqa: SLF001
        return []
    pris = R._confidences(texte, titre)      # noqa: SLF001
    if _courriel(s) and confiee({'titre': titre, 'texte': texte}) or R._A_L_AVOCAT.search(texte[:400]):      # noqa: SLF001
        pris = pris + [x for x in R._phrases(texte) if x not in pris and _LIMITE.search(x) and valeurs(x)]      # noqa: SLF001
    return [x for x in pris if not R._LIGNE_ENTETE.search(x)]      # noqa: SLF001


def garde(cfg, s):
    """Vrai si cette source ne doit pas être lue par cette IA : inutile de lui en faire analyser chaque section."""
    from .externe135 import externe
    return externe(cfg) and interne(s)


# ------------------------------------------------------------------------------------------------ ce qui part
def messages(liste):
    """Appelé par ``Model`` avant tout envoi hors du cabinet."""
    if _c() is None:
        with ouvrir():
            return messages(liste)
    vus = [_lire(m.get('content')) if isinstance(m, dict) and m.get('role') != 'system' and isinstance(m.get('content'), str) else None for m in liste]
    from .externe135 import actif
    c = _c()
    for v in vus:
        if v:
            _relever(v[1])
    connu = ' %s ' % ' '.join(_mots(c['dites'])).casefold()
    for m in c.pop('attente', []):      # une phrase qu'une pièce communicable dit aussi n'est pas une confidence
        if m not in c['tues'] and ' %s ' % ' '.join(m).casefold() not in connu:
            c['tues'].append(m)
    out = []
    for m, v in zip(liste, vus):
        contenu = m.get('content') if isinstance(m, dict) else None
        if v:
            neuf = _remplacer(v[1])
            if neuf != v[1]:
                if isinstance(neuf, dict) and isinstance(neuf.get('limites'), str):
                    neuf['limites'] += AVERTIR
                m = {**m, 'content': v[0] + json.dumps(neuf, ensure_ascii=False) + v[2]}
        elif isinstance(contenu, str) and not actif():      # travail complet : ``externe135.verifier_sortie`` arrête tout, il ne retire rien
            m = {**m, 'content': _retirer(contenu)}
        out.append(m)
    return out


def _lire(contenu):
    """(avant, données, après) du message, s'il porte des données structurées."""
    m = re.search(r'\A\s*[\[{]|(?<=\n)[\[{](?=["{\[])', contenu)
    if not m:
        return None
    debut = m.end() - 1
    try:
        donnees, fin = json.JSONDecoder().raw_decode(contenu, debut)
    except (ValueError, RecursionError):
        return None
    return (contenu[:debut], donnees, contenu[fin:]) if isinstance(donnees, (dict, list)) else None


def _relever(x, niveau=0):
    """Premier passage : ce qui reste ici. Une phrase qu'une pièce communicable dit aussi n'est pas une confidence."""
    c = _c()
    if niveau > 12:
        return
    if isinstance(x, list):
        for y in x:
            _relever(y, niveau + 1)
        return
    if not isinstance(x, dict):
        return
    for q in (x.get('question_avocat'), x.get('instruction_avocat')):
        if not isinstance(q, str) or not q.strip():
            continue
        from .externe135 import consigne
        _, gardees, melee = consigne(q)
        if melee:
            raise Stop('externe135_confidence')
        _garder(gardees, 1)
    cle = _texte(x)
    if _nom(x) and (cle or niveau and _fichier(x)):      # la demande elle-même (« document : note interne ») n'est pas une pièce
        if interne(x):
            nom = _nom(x).rsplit('/', 1)[-1]
            if nom not in c['notes'] and nom != TITRE:
                c['notes'].append(nom)
            c['ids'].update(x[k] for k in ('id', 'source') if isinstance(x.get(k), (str, int)) and x[k])
            from .controles134 import _phrases
            for t in _ecrits({k: y for k, y in x.items() if k not in _ENTETE}):
                if t != RETENUE:
                    c.setdefault('attente', []).extend(m for m in map(_mots, _phrases(t)) if len(m) >= 4)
            return
        elif cle:
            tues = confidences(x)
            _garder(tues)
            if x.get('kind') != 'liste_courriels':
                c['dites'] += '\n' + (x[cle] if not tues else '')
    for y in x.values():
        if isinstance(y, (dict, list)):
            _relever(y, niveau + 1)


def _remplacer(x, niveau=0):
    if niveau > 12:
        return x
    if isinstance(x, str):
        return _retirer(x)
    if isinstance(x, list):
        return [_remplacer(y, niveau + 1) for y in x if not _tire_d_une_note(y)]
    if not isinstance(x, dict):
        return x
    cle = _texte(x)
    if _nom(x) and (cle or niveau and _fichier(x)) and interne(x):
        return {**{k: x[k] for k in ('id', 'source', 'kind', 'matter', 'partial') if k in x}, 'path': TITRE, cle or 'texte': RETENUE}
    out = {}
    for k, y in x.items():
        if k in _DU_CABINET and y:
            _c()['consignes'] = True
            continue
        if k == 'source_paths':
            continue
        out[k] = _remplacer(y, niveau + 1)
    return out


def _tire_d_une_note(x):
    """Un fait du dossier relevé dans une note interne : ``dossier_structure``."""
    return isinstance(x, dict) and isinstance(x.get('sources'), list) and any(isinstance(y, str) and _titre_interne(re.sub(r' \(version [^)]*\)| p\. .*$', '', y)) for y in x['sources'])


def _retirer(texte):
    c = _c()
    for prive, mis in c['prives'].items():
        texte = texte.replace(prive, mis)
    if not c['tues']:
        return texte
    presents = {m.casefold() for m in _mots(texte)}
    for m in c['tues']:
        if all(x.casefold() in presents for x in m):
            texte = re.sub(r'(?<!\w)' + r'[\W_]+'.join(map(re.escape, m)) + r'(?!\w)[.!;]?', '', texte, flags=re.I)
    return texte

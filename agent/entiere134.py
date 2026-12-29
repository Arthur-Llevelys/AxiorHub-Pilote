"""5.6.134 (ALRE-5) : lire en entier les longues pièces les plus probables.

Diagnostic du 28 décembre 2026 : quand le bon passage parvient à l'IA qui relit, elle le met devant ; quand il manque, il est presque toujours au milieu d'une longue
pièce déjà repérée, écrit avec d'autres mots que la question. AxiorHub fait donc comme un avocat : il ouvre ces pièces et les lit d'un bout à l'autre, par tranches.

L'IA ne rend que des numéros d'extraits : elle ne peut rien inventer ici. Les extraits viennent de l'index, sous les mêmes droits, avec leur page. Une tranche illisible ou
en panne est passée ; sans rien de trouvé, le classement reçu est rendu tel quel. Rien ne quitte le cabinet. Mesures : docs/MESURE-RECHERCHE-5.6.134.md."""

from .common import Stop
from .passages133 import LONGUE, _ligne
from .relecture134 import RENDUS, SYSTEME, choisis, lire

PIECES = 3             # longues pièces lues en entier au plus
TRANCHE = 24000        # caractères lus à la fois
EXTRAIT = 420          # caractères d'un extrait numéroté, coupé en fin de phrase
PAR_TRANCHE = 5
TROUVES = 18           # extraits comparés ensuite aux passages déjà retenus
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['numeros'],
          'properties': {'numeros': {'type': 'array', 'maxItems': PAR_TRANCHE, 'items': {'type': 'integer'}}}}
CONSIGNE = """PIÈCE : %s

EXTRAITS, dans l’ordre de la pièce
%s

QUESTION DE L’AVOCAT : %s

Lis tous les extraits. Rends les numéros de ceux qui répondent à la question, cinq au plus, le meilleur d’abord.
- Un extrait répond s’il donne le fait, la date, la somme, la clause ou la condition qui permet de répondre, même avec de tout autres mots ou dans une autre langue.
- Cherche aussi la réponse indirecte : une clause qui a pour effet ce que la question demande, une mention brève au milieu d’un autre sujet.
- Un extrait qui parle seulement du même thème ne répond pas. Aucun extrait ne répond : liste vide."""


def extraits(texte):
    """[(début, fin)] : le texte entier, sans recouvrement, coupé en fin de phrase ou de ligne."""
    texte, sortie, a = str(texte or ''), [], 0
    while a < len(texte):
        b = min(len(texte), a + EXTRAIT)
        if b < len(texte):
            coupe = max(texte.rfind(s, a + EXTRAIT // 3, b) + len(s) for s in ('. ', '\n', ' ; ', ' : '))
            b = coupe if coupe > a + EXTRAIT // 3 else (texte.rfind(' ', a + 1, b) + 1 or b)
        if texte[a:b].strip():
            sortie.append((a, b))
        a = b
    return sortie


def tranches(lignes):
    """Lignes de l'index d'une pièce → tranches de [(ligne, début, fin)]."""
    sortie, courante, taille = [], [], 0
    for ligne in lignes:
        for a, b in extraits(ligne[7]):
            if courante and taille + b - a > TRANCHE:
                sortie.append(courante)
                courante, taille = [], 0
            courante.append((ligne, a, b))
            taille += b - a
    return sortie + ([courante] if courante else [])


def a_lire(index, mid, gardes, ouvertes=(), nombre=PIECES):
    """Longues pièces à lire : tour à tour, celles que l'IA a demandées dans la liste des pièces et celles des passages les mieux classés."""
    longues = {r[0] for r in index.db.execute('SELECT source_id FROM knowledge_chunks WHERE matter=? GROUP BY source_id HAVING COUNT(*)>?', (mid, LONGUE))}
    permises = {g[0][1] for g in gardes}            # droits et pièces écartées : déjà appliqués à ces passages
    classees = [s for s in dict.fromkeys(g[0][1] for g in gardes) if s in longues]
    demandees = [s for s in dict.fromkeys(ouvertes) if s in longues and s in permises]
    ordre = [x for k in range(max(len(classees), len(demandees))) for x in (*classees[k:k + 1], *demandees[k:k + 1])]
    return list(dict.fromkeys(ordre))[:nombre]


def lire_piece(modele, question, nom, lignes):
    """Passages [(ligne, 0, 'fenetre')] qui répondent, dans l'ordre de l'IA, tranche après tranche ; et le nombre de tranches lues."""
    trouves, lues = [], 0
    for tranche in tranches(lignes):
        corps = '\n'.join('[%d] %s' % (n, ' '.join(ligne[7][a:b].split())) for n, (ligne, a, b) in enumerate(tranche, 1))
        try:
            reponse = modele.complete([{'role': 'system', 'content': SYSTEME}, {'role': 'user', 'content': CONSIGNE % (nom, corps, ' '.join(str(question).split())[:2000])}],
                                      temperature=0, max_tokens=120, json_schema=SCHEMA)
        except Stop as ex:
            from .references56108 import controle
            if controle(ex):          # pause, annulation, budget : l'arrêt demandé remonte
                raise
            continue
        lues += 1
        trouves.append([(_ligne(tranche[i][0], tranche[i][1], tranche[i][2]), 0, 'fenetre') for i in choisis(reponse, len(tranche))[:PAR_TRANCHE]])
    return trouves, lues


def trouver(index, mid, modele, question, classes, ouvertes=(), nombre=PIECES):
    """(extraits qui répondent, bilan) : lecture entière des longues pièces, sans rien reclasser."""
    bilan = {'pieces': [], 'tranches': 0, 'trouves': 0}
    if modele is None or not classes or not hasattr(index, 'db') or not nombre:
        return [], bilan
    listes = []
    for sid in a_lire(index, mid, classes, ouvertes, nombre):
        lignes = index.db.execute('SELECT * FROM knowledge_chunks WHERE matter=? AND source_id=? ORDER BY chunk_no', (mid, sid)).fetchall()
        nom = str(lignes[0][2]).rsplit('/', 1)[-1]
        trouves, lues = lire_piece(modele, question, nom, lignes)
        bilan['pieces'].append(nom)
        bilan['tranches'] += lues
        listes += trouves
    neufs = [liste[k] for k in range(PAR_TRANCHE) for liste in listes if k < len(liste)][:TROUVES]
    bilan['trouves'] = len(neufs)
    return neufs, bilan


def comparer(modele, question, classes, montrer, *ajouts):
    """Les dix premiers passages et les ``ajouts``, pris tour à tour, sont comparés par l'IA ; rien n'est retiré. Sans ajout ni réponse : l'ordre reçu."""
    listes = [classes[:RENDUS], *(x for x in ajouts if x)]
    if modele is None or not classes or len(listes) < 2:
        return classes
    ensemble = [x for k in range(max(map(len, listes))) for liste in listes for x in liste[k:k + 1]]
    choix = lire(modele, question, [montrer(g) for g in ensemble])[0]
    if not choix:
        return classes
    pris = set(choix)
    return [ensemble[i] for i in choix] + [g for i, g in enumerate(ensemble) if i not in pris] + classes[RENDUS:]


def completer(index, mid, modele, question, classes, montrer, ouvertes=(), nombre=PIECES, proches=()):
    """(passages classés, bilan). ``classes`` : passages déjà relus ; ``proches`` : ceux de ColBERT (``colbert134``)."""
    neufs, bilan = trouver(index, mid, modele, question, classes, ouvertes, nombre)
    return comparer(modele, question, classes, montrer, neufs, proches), bilan

"""5.6.134 (lot ALRE) : AxiorHub Legal Retrieval Engine, la recherche en plusieurs tours dans les pièces d'un dossier.

Premier tour : les passages trouvés sont relus par l'IA locale, qui met devant ceux qui répondent et dit ce qui manque encore (l'avenant, l'exception,
la preuve, la thèse adverse). Tours suivants, deux au plus : AxiorHub cherche ces éléments, l'IA relit ce qui est neuf. Un tour qui n'apporte rien
arrête la recherche. Ce que l'IA dit manquer sert à CHERCHER : ce n'est jamais montré comme un fait, ni donné comme une réponse.
Les droits, les pièces écartées et l'index sont ceux de la recherche habituelle : ``chercher`` est fourni par elle. Rien ne quitte le cabinet."""
from .relecture134 import LUS, RENDUS, lire

NOM = 'AxiorHub Legal Retrieval Engine (ALRE)'
TOURS = 3              # au plus, premier compris
NEUFS = 24             # passages neufs relus à chaque tour


def cle(garde):
    """Un passage : pièce, numéro, et position de la fenêtre pour une longue pièce."""
    ligne = garde[0]
    return ligne[1], ligne[6], ligne[7][:80] if garde[2] == 'fenetre' else ''


def _tour_a_tour(listes):
    return [liste[k] for k in range(max(map(len, listes), default=0)) for liste in listes if k < len(liste)]


def conduire(modele, question, gardes, chercher, montrer, tours=None, lus=None):
    """(passages classés, bilan). ``lus`` : passages relus au premier tour (40 par défaut). ``chercher(phrase)`` : passages sous les mêmes droits ; ``montrer(passage)`` : (pièce, page, texte) lu par l'IA."""
    tours = TOURS if tours is None else tours
    bilan = {'tours': 0, 'manque': [], 'ajoutes': 0, 'cherches': []}
    if modele is None or len(gardes) < 2:
        return list(gardes), bilan
    classes, encore, nombre = list(gardes), tours > 1, 0
    tete, manque, lu = lire(modele, question, [montrer(g) for g in classes[:lus or LUS]], encore)
    bilan['tours'] = 1 if lu else 0
    classes = [classes[i] for i in tete] + [g for i, g in enumerate(classes) if i not in tete]
    sures = len(tete)                             # passages retenus par l'IA : gardés d'un tour à l'autre
    vus = {cle(g) for g in classes[:max(sures, 40)]}
    while manque and bilan['tours'] < tours:
        neufs = {}
        bilan['cherches'] += manque
        for g in _tour_a_tour([chercher(m) for m in manque]):
            if cle(g) not in vus:
                neufs.setdefault(cle(g), g)
        neufs = list(neufs.values())[:NEUFS]
        if not neufs:
            break
        liste = classes[:max(sures, 1)] + neufs
        nombre = len(liste) - len(neufs)
        choix, suite, lu = lire(modele, question, [montrer(g) for g in liste], True)
        if not lu:
            break
        bilan['tours'] += 1
        vus.update(map(cle, neufs))
        gagnes = [i for i in choix if i >= nombre]
        if not gagnes:                            # rien d'utile de plus : le classement du tour précédent reste
            break
        bilan['ajoutes'] += len(gagnes)
        # ce que l'IA avait retenu reste devant le reste : un tour ajoute, il ne perd rien
        retenus = [liste[i] for i in choix] + [liste[i] for i in range(nombre) if i not in choix]
        pris = {cle(g) for g in retenus}
        classes = retenus + [g for g in classes if cle(g) not in pris]
        sures, manque = min(len(retenus), RENDUS), suite
    bilan['manque'] = manque
    return classes, bilan

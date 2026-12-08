"""5.6.119 (lot 0, 0.9) : facteur des délais d'attente des parcours navigateur.

``AXIORHUB_FACTEUR_DELAI`` (défaut 1, borné entre 1 et 5) multiplie les délais d'attente d'un état : machines de GitHub plus lentes que
le poste. Il ne rallonge jamais une attente fixe (il n'y en a pas : on attend une condition, avec un délai au plus).
"""
import os


def facteur():
    try:
        f = float(os.environ.get('AXIORHUB_FACTEUR_DELAI') or 1)
    except ValueError:
        return 1.0
    return min(max(f, 1.0), 5.0)

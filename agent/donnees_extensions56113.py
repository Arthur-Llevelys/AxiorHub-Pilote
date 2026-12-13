"""5.6.113 (RGPD) : point d'extension de la rubrique « Données et conservation » des Paramètres.

La rubrique (agent Interface) appelle ``cartes_html(desk, prefix, env)`` pour afficher les cartes des autres modules, et lit
``CATEGORIES`` pour ses durées de conservation (informatives, désactivées par défaut : avertissements, jamais de purge automatique).
Chaque carte est isolée : une panne n'empêche ni la rubrique ni les autres cartes de s'afficher.
"""
from html import escape as e

# (module, fonction de carte) — dans l'ordre d'affichage
CARTES = (('personnes56113', 'carte_html'), ('sorties56113', 'carte_html'),
          ('explorateur56117', 'carte_html'),   # 5.6.117 (lot F) : suppression définitive depuis la corbeille de l'explorateur (administrateur ; avocats si ouvert)
          ('registre_rgpd56121', 'carte_html'))   # 5.6.121 (lot RG) : demandes des personnes (délai d'un mois suivi, réponse validée)
# Catégories de durée de conservation apportées par ces modules (lues par la rubrique ; la valeur réglée est rangée dans le réglage
# ``conservation56113`` sous {catégorie: {'jours': N}}) ; ``compter`` rend le nombre de lignes au-delà de la durée, sans rien supprimer.
CATEGORIES = ({'id': 'traces_envois_externes', 'libelle': 'Traces d’envoi vers les services externes', 'module': 'sorties56113', 'compter': 'a_purger'},)


def cartes_html(desk, prefix, env):
    """Cartes des modules RGPD (administrateur seulement ; sinon rien)."""
    from .web567 import actor
    if actor(env)[1] != 'administrateur':
        return ''
    return cartes_admin_html(desk, prefix)


def cartes_admin_html(desk, prefix):
    """Mêmes cartes, quand l'appelant a déjà vérifié le rôle d'administrateur (rubrique « Données et conservation »)."""
    import importlib
    out = ''
    for module, fonction in CARTES:
        try:
            out += getattr(importlib.import_module('.' + module, __package__), fonction)(desk, prefix)
        except Exception:   # noqa: BLE001 — carte isolée : son absence est dite, la rubrique reste affichée
            out += '<section class="ax-card"><p class="ax-alert" role="status">%s</p></section>' % e('Carte indisponible pour le moment.')
    return out

"""5.6.120 (lot QB, cahier Québec § 10 et § 15.2) : vocabulaire d'un dossier québécois et termes français masqués.

Un dossier qui relève du droit québécois (``delais_qc56120.moteur`` : droit du dossier et profil territorial, jamais la langue ni l'adresse)
emploie le vocabulaire québécois (huissier de justice, greffe, protocole de l'instance, demande introductive d'instance, signification,
interrogatoire préalable, mise en demeure, compte en fidéicommis) ; les services français RPVA, e-Barreau, CARPA et Portalis y sont masqués.
Rien n'est RÉÉCRIT : aucun texte, aucun acte, aucun libellé saisi n'est renommé ; en particulier « conclusions » n'est jamais remplacé
automatiquement (un terme de procédure se choisit selon l'acte réel). Ces fonctions servent aux écrans pour choisir un libellé ou masquer un bloc.
"""

TERMES_MASQUES = ('RPVA', 'e-Barreau', 'CARPA', 'Portalis')
QUEBEC = {'huissier': 'huissier de justice', 'greffe': 'greffe', 'protocole': 'protocole de l’instance',
          'acte_introductif': 'demande introductive d’instance', 'signification': 'signification', 'notification': 'notification',
          'interrogatoire': 'interrogatoire préalable', 'mise_en_demeure': 'mise en demeure', 'fonds_clients': 'compte en fidéicommis',
          'numero_dossier': 'numéro du dossier de la cour', 'depot': 'dépôt au greffe'}
FRANCE = {'huissier': 'commissaire de justice', 'greffe': 'greffe', 'protocole': 'calendrier de procédure', 'acte_introductif': 'acte introductif d’instance',
          'signification': 'signification', 'notification': 'notification', 'interrogatoire': 'audition', 'mise_en_demeure': 'mise en demeure',
          'fonds_clients': 'CARPA', 'numero_dossier': 'numéro RG', 'depot': 'dépôt (RPVA, e-Barreau, Portalis)'}


def quebecois(desk, matter_id):
    """Vrai si le dossier relève du moteur québécois (droit du dossier et profil territorial) ; panne : faux (écran d'avant)."""
    if not matter_id:
        return False
    try:
        from .delais_qc56120 import moteur
        return moteur(desk, matter_id)['moteur'] == 'CA-QC'
    except Exception:   # noqa: BLE001
        return False


def terme(desk, matter_id, cle):
    """Libellé du profil du dossier pour ``cle`` ; une clé inconnue est rendue telle quelle (aucun renommage, « conclusions » compris)."""
    table = QUEBEC if quebecois(desk, matter_id) else FRANCE
    return table.get(cle, cle)


def masques(desk, matter_id):
    """Services français masqués pour ce dossier (aucun pour un dossier français)."""
    return TERMES_MASQUES if quebecois(desk, matter_id) else ()


def masque(desk, matter_id, nom):
    return nom in masques(desk, matter_id)

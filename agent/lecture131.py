"""5.6.131 : l'IA du cabinet apprend à LIRE la fiche d'un dossier et à répondre en une phrase.

Mesure du 23 décembre 2026 : quand AxiorHub lui remettait la fiche exacte, l'IA entraînée la récitait en entier au lieu de répondre, faute d'avoir
jamais vu cette forme. Ces exemples lui apprennent trois gestes : répondre à la question seule, avec les mots de la fiche ; dire que la fiche ne
donne pas la réponse ; ne jamais compléter de mémoire. Tout est inventé : aucune information de ces exemples ne concerne un dossier du cabinet."""

from .courant130 import DATES, MONTANTS, PERSONNES, SOCIETES, VILLES

PART = 5  # une lecture de fiche pour cinq exemples de dossiers
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()
CONSIGNE = (
    "Réponds à la question en une ou deux phrases, d’après la fiche seulement, sans la recopier. "
    "Si la fiche ne donne pas la réponse, dis : « La fiche du dossier ne l’indique pas. »"
)
ABSENT = "La fiche du dossier ne l’indique pas. Vérifiez dans les pièces du dossier."
# (objet, argument retenu, événement daté, objectif)
AFFAIRES = (
    ("la livraison tardive d’une serre", "Le bon de commande fixait une date ferme", "mise en demeure restée sans réponse", "Obtenir la résolution de la vente"),
    ("un mur de clôture fissuré", "Le devis prévoyait un drainage qui n’a pas été posé", "constat du commissaire de justice", "Faire reprendre le mur"),
    ("des commissions impayées", "Les relevés mensuels ont été acceptés sans réserve", "dernier relevé signé", "Être payé avant l’été"),
    ("un dépôt de garantie retenu", "L’état des lieux de sortie ne relève aucune dégradation", "remise des clés", "Récupérer le dépôt sans procès"),
    ("une clause de non-concurrence", "La clause ne prévoit aucune contrepartie financière", "départ de l’entreprise", "Faire annuler la clause"),
    ("un logiciel livré inutilisable", "Le procès-verbal de recette n’a jamais été signé", "premier signalement de panne", "Obtenir le remboursement du prix"),
    ("le partage d’une maison familiale", "Un seul héritier a payé les travaux de toiture", "ouverture de la succession", "Conserver la maison"),
    ("une rupture de pourparlers", "Les courriels confirment l’accord sur le prix", "annonce du retrait", "Être indemnisé des frais engagés"),
    ("une nuisance sonore", "Les relevés acoustiques dépassent le seuil sur neuf nuits", "première mesure acoustique", "Faire cesser le bruit"),
)
# (ligne de la fiche visée, questions, réponse)
DEMANDES = (
    ("adverse", ("{c} plaide contre qui ?", "Qui avons-nous en face dans l’affaire {f} ?", "Nom de l’adversaire, dossier {f} ?"), "L’adversaire est la société {t}."),
    ("montant", ("Dossier {f} : combien demandons-nous ?", "Quel montant est réclamé par {c} ?", "Quel est le chiffrage pour {f} ?"), "La demande s’élève à {m} euros."),
    ("objet", ("De quoi s’agit-il dans l’affaire {f} ?", "Rappelle-moi l’objet du litige de {c}.", "{f}, c’est quel type de litige ?"), "Le litige porte sur {o}."),
    ("argument", ("Quel est notre meilleur argument pour {c} ?", "Sur quoi fondons-nous la demande de {f} ?", "Que soutenons-nous dans le dossier {f} ?"), "Nous retenons cet argument : {a}."),
    ("date", ("À quelle date a eu lieu ceci, dossier {f} : {e} ?", "{f} : quand situer l’événement « {e} » ?"), "Le {d}."),
    ("objectif", ("Que veut {c} ?", "Quel résultat recherchons-nous pour {f} ?"), "L’objectif du client est le suivant : {b}."),
    ("client", ("Qui défendons-nous contre la société {t} ?", "Qui est notre client dans l’affaire {f} ?"), "Nous défendons {c}."),
)
# Questions indirectes, dans l'ordre de AFFAIRES : l'avocat parle du fournisseur, du voisin ou du défaut, pas de « la partie adverse ». Sans elles,
# l'IA répondait « la fiche ne l'indique pas » dès que le mot de la question n'y figurait pas (11 fois sur 60, mesuré).
EN_FACE = "C’est la société {t}, partie adverse."
OBJET = "Le litige porte sur {o}."
INDIRECTES = (
    (("Qui devait livrer la serre de {c} ?", EN_FACE), ("Qu’est-ce que {c} attend encore ?", OBJET), ("La date de livraison de {f} était-elle ferme ?", "Oui : {a}.")),
    (("Qui a construit le mur de {c} ?", EN_FACE), ("Quel ouvrage pose problème chez {f} ?", OBJET), ("Qu’est-ce que le maçon a omis chez {c} ?", "La fiche retient ceci : {a}.")),
    (("Pour quelle entreprise {c} vendait ?", EN_FACE), ("Qu’est-ce qui n’a pas été versé à {f} ?", OBJET), ("Les relevés de {f} étaient-ils contestés ?", "Non : {a}.")),
    (("Qui louait les locaux à {c} ?", EN_FACE), ("Quelle somme n’a pas été rendue à {f} ?", OBJET), ("L’état des lieux est-il défavorable à {c} ?", "Non : {a}.")),
    (("Quelle entreprise veut empêcher {c} de travailler ailleurs ?", EN_FACE), ("Quelle clause gêne {f} ?", OBJET), ("Pourquoi la clause de {c} est-elle fragile ?", "Parce que {a}.")),
    (("Quel éditeur a fourni l’outil de {c} ?", EN_FACE), ("Quel produit ne fonctionne pas chez {f} ?", OBJET), ("Avions-nous accepté le logiciel, dossier {f} ?", "Non : {a}.")),
    (("Qui dispute la maison à {c} ?", EN_FACE), ("Quel bien est à partager pour {f} ?", OBJET), ("Qui a financé le toit dans l’affaire {f} ?", "La fiche retient ceci : {a}.")),
    (("Qui s’est retiré des négociations avec {c} ?", EN_FACE), ("Qu’est-ce qui a échoué pour {f} ?", OBJET), ("Avait-on un accord sur le prix, dossier {f} ?", "Oui : {a}.")),
    (("Quel voisin dérange {c} ?", EN_FACE), ("Quelle gêne subit {f} ?", OBJET), ("Combien de nuits de bruit a-t-on relevées pour {c} ?", "La fiche retient ceci : {a}.")),
)
ABSENTES = (
    "Quelle juridiction connaît de l’affaire {f} ?", "Où habite {c} ?", "Comment s’appelle le conseil de la société {t} ?", "Quand passe-t-on à l’audience pour {f} ?",
    "Quel est le numéro de téléphone de {c} ?", "Quel est le numéro de rôle du dossier {f} ?", "Le juge a-t-il déjà statué pour {f} ?", "Quel est le métier de {c} ?",
    "Quels honoraires avons-nous convenus avec {c} ?", "Quel expert a été désigné dans le dossier {f} ?",
)


def demande(fiche, question):
    """Le message remis à l'IA entraînée : la fiche exacte, la consigne, puis la question."""
    return "%s\n\n%s\n\nQuestion : %s" % (fiche, CONSIGNE, question)


def _chiffres(date):
    j, m, a = date.split()
    return "%02d/%02d/%s" % (int(j), MOIS.index(m) + 1, a)


def exemples(combien, noms=()):
    """``combien`` lectures ; toujours les mêmes d'un appel à l'autre. Un nom inventé qui figure dans un dossier du cabinet n'est pas employé."""
    connus = " ".join(noms).casefold()
    clients = [p for p in PERSONNES if p.split()[-1].casefold() not in connus]
    societes = [s for s in SOCIETES if s.casefold() not in connus]
    if not clients or not societes:
        return []
    out = []
    for i in range(combien):
        objet, argument, evenement, but = AFFAIRES[(i + i // len(AFFAIRES)) % len(AFFAIRES)]
        client = clients[(5 * i + 1) % len(clients)]
        date = DATES[(3 * i + 1) % len(DATES)]
        v = dict(c=client, f=client.split()[-1], t=societes[(7 * i + 3) % len(societes)], m=MONTANTS[(5 * i + 2) % len(MONTANTS)], o=objet, d=_chiffres(date),
                 a=argument[0].lower() + argument[1:], e=evenement, b=but[0].lower() + but[1:])
        lignes = dict(
            adverse="Partie adverse : société %s." % v["t"],
            client="Client : %s." % client,
            objet="Objet du litige : %s." % objet,
            montant="Montant demandé : %s euros." % v["m"],
            date="Le %s : %s." % (v["d"], evenement[0].upper() + evenement[1:]),
            argument="Argument retenu : %s." % argument,
            objectif="Objectif du client : %s." % but,
        )
        # Sur dix lectures : deux réponses absentes, quatre questions directes, quatre indirectes.
        if i % 5 == 4:
            question, reponse, vise = ABSENTES[(i // 5) % len(ABSENTES)], ABSENT, ""
        elif i % 5 in (1, 3):
            rang = i // 5 * 2 + i % 5 // 3
            question, reponse = INDIRECTES[(i + i // len(AFFAIRES)) % len(AFFAIRES)][rang % 3]
            vise = ("adverse", "objet", "argument")[rang % 3]
        else:
            rang = i // 5 * 2 + (i % 5) // 2
            vise, questions, reponse = DEMANDES[rang % len(DEMANDES)]
            question = questions[(rang // len(DEMANDES)) % len(questions)]
        ordre = list(lignes)
        ordre = ordre[i % len(ordre):] + ordre[: i % len(ordre)]
        manque = ordre[(i // 3) % len(ordre)] if i % 3 == 1 else ""   # fiches de longueurs différentes ; la ligne demandée reste toujours présente
        gardees = [lignes[k] for k in ordre if k != manque or k == vise]
        if i % 2:
            gardees.append("Consigne : prévenir le client avant toute démarche à %s." % VILLES[i % len(VILLES)])
        nom = "%s - SOCIÉTÉ %s" % (v["f"].upper(), v["t"].upper())
        fiche = "Fiche du dossier %s :\n- %s" % (nom, "\n- ".join(gardees))
        out.append({"messages": [{"role": "user", "content": demande(fiche, question.format(**v))}, {"role": "assistant", "content": reponse.format(**v)}]})
    return out

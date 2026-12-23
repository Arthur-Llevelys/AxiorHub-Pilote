"""5.6.130 : tâches courantes fictives mêlées à l'apprentissage des dossiers.

Mesure du 23 décembre 2026 : entraînée sur les seuls dossiers, l'IA à qui l'on demandait un paragraphe de conclusions avec des faits fournis
répondait avec les faits d'un AUTRE dossier appris. Ces exemples lui apprennent la règle inverse : quand des éléments sont donnés, la réponse
ne vient que d'eux. Tout est inventé ; les valeurs changent d'un exemple à l'autre pour que rien ne soit retenu."""

PART = 4  # une tâche courante pour quatre exemples de dossiers
SOCIETES = (
    "Brindeluche", "Tournefeuille-Mécanique", "Verrou d’Argent", "Pré aux Loutres", "Cartonnerie Bleuet", "Atelier Nuage", "Moulinet Gris",
    "Sable et Craie", "Lanterne Rousse", "Bois Flottant", "Trois Barriques", "Plume Verte", "Grand Pavois", "Clef des Toits", "Roue Libre",
    "Four à Chaux", "Petit Beffroi", "Marée Haute", "Vignemarre", "Cadran Solaire", "Poterie Ocre", "Fil de Lin", "Cuivre Rouge",
)
PERSONNES = (
    "Orlane Bassefeuille", "Isaline Courtemanchon", "Solveigne Rivelaine", "Mahaut Pierrelongue", "Garance Vaucelin", "Alizarine Montrepos",
    "Edmonde Chantelourde", "Pervenche Aigrefoin", "Capucine Lormelle", "Honorine Brisevent", "Iphigénie Sautereau", "Clarisse Hautecombre",
    "Bérengère Folleville", "Domitille Ravenel", "Philomène Garancière", "Suzon Belleruche", "Viviane Entraigue",
)
DATES = (
    "3 février 2025", "17 mars 2025", "9 avril 2025", "22 mai 2025", "6 juin 2025", "11 juillet 2025", "28 août 2025", "15 septembre 2025",
    "2 octobre 2025", "19 novembre 2025", "8 décembre 2025", "14 janvier 2026", "26 février 2026", "5 mars 2026", "21 avril 2026",
    "13 mai 2026", "30 juin 2026", "7 juillet 2026", "24 août 2026",
)
MONTANTS = (
    "1 240", "2 675", "3 180", "4 910", "5 330", "6 045", "7 720", "8 965", "9 480", "10 150", "13 600", "16 275", "19 840", "24 300", "27 950",
    "33 100", "41 700", "52 380", "64 900",
)
VILLES = ("Valbrume", "Port-Clairon", "Montferrat-le-Neuf", "Saint-Orme", "Rochebelle", "Hauterive-les-Prés", "Bourg-Tilleul")
CONSIGNES = (
    "",
    "Vous assistez un avocat. Fondez-vous uniquement sur les éléments fournis.",
    "Vous êtes l’assistant du cabinet. Répondez en français, sans rien ajouter aux faits donnés.",
    "Répondez uniquement à partir des éléments fournis. N’inventez rien.",
)
# {s} cliente, {t} partie adverse, {p} personne, {d} {e} dates, {m} {n} montants, {v} ville
TACHES = (
    (
        "Rédige un courriel à notre consœur pour demander la communication de pièces.\n\nÉléments :\nAffaire : {s} contre {t}\nPièces attendues : "
        "contrat du {d}, facture de {m} euros\nDélai souhaité : le {e}",
        "Objet : {s} / {t} - Communication de pièces\n\nMa chère Consœur,\n\nDans l’affaire opposant la société {s} à la société {t}, je vous "
        "remercie de bien vouloir me communiquer, avant le {e} :\n- le contrat du {d} ;\n- la facture de {m} euros.\n\nVotre bien dévouée,",
    ),
    (
        "Extrais les informations en JSON avec les clés emetteur, date, total.\n\nTexte : « Facture de la société {t}, émise le {d}, pour un total de "
        "{m} euros toutes taxes comprises, à régler par la société {s}. »",
        '{{"emetteur": "{t}", "date": "{d}", "total": "{m} euros"}}',
    ),
    (
        "Résume ce message en une phrase.\n\n« Bonjour, je suis {p}. Le carrelage posé le {d} se décolle déjà. L’entreprise {t} devait passer le {e} "
        "et n’est jamais venue. J’ai un devis de reprise de {m} euros. »",
        "{p} signale que le carrelage posé le {d} se décolle, que l’entreprise {t} n’est pas venue le {e} comme prévu, et qu’elle dispose d’un devis "
        "de reprise de {m} euros.",
    ),
    (
        "Rédige le paragraphe « Sur la recevabilité » de nos conclusions pour la société {s}.\n\nFaits utiles :\n- La société {t} soutient que la "
        "déclaration est tardive.\n- La décision a été signifiée le {d}.\n- La déclaration a été déposée le {e}.",
        "La société {t} soutient que la déclaration serait tardive.\n\nLa décision a été signifiée le {d}. La société {s} a déposé sa déclaration le "
        "{e}. C’est à compter de cette signification que le respect du délai doit être apprécié.\n\nLa société {s} demande donc que sa déclaration "
        "soit jugée recevable.",
    ),
    (
        "Rédigez le paragraphe « Sur le préjudice » pour {p}, à partir de ces éléments : facture de réparation de {m} euros ; véhicule de remplacement "
        "loué {n} euros ; fautive : la société {t} ; panne du {d}.",
        "La panne survenue le {d} engage la responsabilité de la société {t}.\n\n{p} a dû régler la réparation, soit {m} euros, et louer un véhicule de "
        "remplacement pour {n} euros. Ces deux dépenses sont justifiées et résultent directement de la panne.\n\nLa société {t} sera donc condamnée à "
        "les lui rembourser.",
    ),
    (
        "Quelles pièces manquent ? Demandées : contrat, attestation d’assurance, relevé du compteur, photographies. Reçues de la société {s} le {d} : "
        "contrat, photographies.",
        "Il manque deux pièces : l’attestation d’assurance et le relevé du compteur. Le contrat et les photographies ont été reçus le {d}.",
    ),
    (
        "Établis la chronologie.\n\n« La société {s} a commandé une machine le {d}. Elle a versé un acompte de {m} euros. La livraison, à {v}, devait "
        "avoir lieu le {e}. La société {t} n’a rien livré. »",
        "- {d} : commande de la machine par la société {s}.\n- Date non précisée : versement d’un acompte de {m} euros.\n- {e} : livraison prévue à "
        "{v}, non effectuée par la société {t}.",
    ),
    (
        "Écris à notre cliente {p} que l’audience est reportée.\n\nAudience prévue : {d}\nNouvelle date : {e}\nLieu : tribunal de {v}\nMotif : demande "
        "de la partie adverse",
        "Objet : Report de l’audience\n\nChère Madame,\n\nL’audience prévue le {d} est reportée au {e}, devant le tribunal de {v}, à la demande de la "
        "partie adverse. Votre présence n’appelle aucune démarche immédiate ; je reviendrai vers vous avant cette date.\n\nJe reste à votre "
        "disposition.\n\nBien à vous,",
    ),
    (
        "D’après ce texte, quel est le montant des intérêts ?\n\n« La société {s} réclame à la société {t} la somme de {m} euros, facturée le {d}. »",
        "Le texte fourni n’indique pas le montant des intérêts. Il mentionne seulement une somme de {m} euros, facturée le {d}.",
    ),
    (
        "Classe ce courriel : urgent, à traiter ou pour information. Réponds par la catégorie seule.\n\n« Maître, l’huissier passe demain matin chez la "
        "société {s}, à {v}. Que devons-nous faire ? »",
        "urgent",
    ),
    (
        "Corrige l’orthographe sans rien changer d’autre.\n\n« La sociéter {t} à résilier le contrat le {d}, sans respecté le préavis convenus. »",
        "La société {t} a résilié le contrat le {d}, sans respecter le préavis convenu.",
    ),
    (
        "Analyse ces éléments : points forts et points faibles pour la société {s}.\n\n- Bon de commande signé le {d}.\n- Aucun procès-verbal de "
        "livraison.\n- Relance écrite de la société {t} le {e}.\n- Solde réclamé : {m} euros.",
        "Points forts :\n- la société {t} ne produit aucun procès-verbal de livraison ; elle devra prouver qu’elle a livré.\n\nPoints faibles :\n- le "
        "bon de commande a été signé le {d}, l’engagement est donc établi ;\n- une relance écrite du {e} réclame le solde de {m} euros.\n\nÀ vérifier : "
        "la réponse apportée à cette relance.",
    ),
    (
        "Dossier {s} - SOCIÉTÉ {t}. Rédige la partie « Rappel des faits ».\nFaits utiles :\n- Bail signé le {d}, local situé à {v}.\n- Infiltrations "
        "constatées le {e}.\n- Travaux chiffrés à {m} euros.",
        "Par acte du {d}, la société {s} a pris à bail un local situé à {v}, appartenant à la société {t}.\n\nLe {e}, des infiltrations y ont été "
        "constatées. Les travaux nécessaires ont été chiffrés à {m} euros.",
    ),
    (
        "Prépare trois questions à poser à {p} avant l’assignation. Contexte : vente d’un piano le {d} pour {m} euros, défaut découvert le {e}, vendeur : "
        "la société {t}.",
        "1. Comment le défaut du piano s’est-il manifesté le {e}, et qui l’a constaté ?\n2. Avez-vous écrit à la société {t} depuis cette date ? "
        "Pouvez-vous me transmettre vos échanges ?\n3. Quelles informations la société {t} vous a-t-elle données lors de la vente du {d}, au prix de "
        "{m} euros ?",
    ),
)


def exemples(combien):
    """``combien`` tâches, chacune avec des valeurs différentes ; toujours les mêmes d'un appel à l'autre."""
    out = []
    for i in range(combien):
        demande, reponse = TACHES[i % len(TACHES)]
        v = dict(
            s=SOCIETES[(7 * i + 1) % len(SOCIETES)],
            t=SOCIETES[(7 * i + 5) % len(SOCIETES)],
            p=PERSONNES[(5 * i + 2) % len(PERSONNES)],
            d=DATES[(3 * i) % len(DATES)],
            e=DATES[(3 * i + 4) % len(DATES)],
            m=MONTANTS[(5 * i + 3) % len(MONTANTS)],
            n=MONTANTS[(5 * i + 8) % len(MONTANTS)],
            v=VILLES[(2 * i + 1) % len(VILLES)],
        )
        consigne = CONSIGNES[(i + i // len(TACHES)) % len(CONSIGNES)]
        question = demande.format(**v)
        messages = [{"role": "system", "content": consigne}] if consigne else []
        out.append({"messages": messages + [{"role": "user", "content": question}, {"role": "assistant", "content": reponse.format(**v)}]})
    return out

"""5.6.14 (sections 5, 8, 4) : parcours de référence des missions complexes.

Chaque parcours est un graphe de tâches identifiées (code, rôle, type, dépendances explicites, résultat obligatoire). « T07 à T11 selon
section » est remplacé par une liste explicite par section. Les rôles définissent les entrées, le type de résultat et la fonction de
modèle (routage par fonction, M07/C20). Un parcours ne crée pas de conversation isolée : toutes les tâches partagent les
artefacts de la mission.
"""

# rôle → (libellé, fonction de modèle routée, rôle 5.6.8 requis dans les initiatives, type de résultat par défaut)
ROLES = {
    'superviseur': ('Superviseur', 'assistant', 'A0', 'plan'),
    'documentaliste': ('Documentaliste', 'attachment_review', 'A2', 'inventaire'),
    'analyste_faits': ('Analyste des faits', 'legal_analysis', 'A2', 'chronologie'),
    'analyste_procedure': ('Analyste de procédure', 'legal_analysis', 'A3', 'profil_procedural'),
    'chercheur': ('Chercheur juridique', 'legal_analysis', 'A3', 'recherche'),
    'redacteur': ('Rédacteur', 'document_drafting', 'A3', 'section'),
    'controleur': ('Contrôleur', 'control', 'A8', 'rapport_controle'),
    'gestion': ('Assistant de gestion', 'assistant', 'A7', 'diligences'),
}
OUTPUT_TYPES = ('cadrage', 'inventaire', 'extraits', 'echanges', 'agenda', 'fiche_parties', 'profil_procedural', 'recherche', 'chronologie',
                'procedure', 'matrice', 'section', 'bordereau', 'assemblage', 'rapport_controle', 'presentation', 'selection_ecritures',
                'comparaison', 'reponse', 'demandes_maintenues', 'plan', 'diligences', 'reponse_libre',
                'pieces', 'pdf_acte', 'projet_rpva',   # 5.6.118 (lot O) : résultat complet d'une mission
                'formalite', 'etape_navigateur', 'recapitulatif')   # 5.6.118 (lot O, cas 3) : formalité complétée à valider


def _t(code, title, role, task_type, output, depends, instruction, required=True):
    return {'code': code, 'title': title, 'role': role, 'type': task_type, 'output': output, 'depends': list(depends), 'instruction': instruction, 'required': required}


ASSIGNATION = [
    _t('T01', 'Cadrer', 'superviseur', 'cadrage', 'cadrage', [],
       'Cadrer la mission : objectif, prétentions envisagées, délai, juridiction, voie (fond, référé, exécution), représentation, montant, champs manquants essentiels.'),
    _t('T02', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', ['T01'], 'Inventorier pièces, courriels, agenda et versions ; signaler la couverture à obtenir.'),
    _t('T03', 'Lire les pièces', 'documentaliste', 'lecture_pieces', 'extraits', ['T02'], 'Lire intégralement les pièces déterminantes avec couverture par page ; extraits localisés.'),
    _t('T04', 'Lire les échanges', 'documentaliste', 'lecture_echanges', 'echanges', ['T02'], 'Lire les courriels utiles du dossier ; engagements établis, dates, pièces annoncées.'),
    _t('T05', 'Examiner l’agenda', 'documentaliste', 'agenda', 'agenda', ['T02'], 'Qualifier les événements : dates confirmées par une pièce ou indicatives.'),
    _t('T06', 'Identifier les parties', 'analyste_faits', 'analyse', 'fiche_parties', ['T03', 'T04'],
       'Établir la fiche des parties : rôles, identités, qualité à agir, représentants, coordonnées utiles, avec la source de chaque donnée ; champs manquants listés.'),
    _t('T07', 'Qualifier la procédure', 'analyste_procedure', 'profil', 'profil_procedural', ['T01', 'T03', 'T05', 'T06'],
       'Qualifier juridiction, compétence, saisine, représentation et profil daté d’après le registre ; ambiguïté = décision.'),
    _t('T08', 'Rechercher le droit', 'chercheur', 'recherche', 'recherche', ['T07'],
       'Rechercher textes et décisions applicables via les connecteurs juridiques ; versions, portée, réserves et autorités contraires. Aucune référence non récupérée n’est tenue pour vérifiée.'),
    _t('T09', 'Établir les faits', 'analyste_faits', 'analyse', 'chronologie', ['T03', 'T04', 'T05', 'T06'],
       'Chronologie sourcée : événement, date, source (pièce + page ou courriel), statut (établi, allégué, à discuter) ; contradictions conservées.'),
    _t('T10', 'Établir la procédure', 'analyste_procedure', 'analyse', 'procedure', ['T03', 'T04', 'T05', 'T07'],
       'Actes et décisions antérieurs, notifications, délais ; chaque élément avec sa source.'),
    _t('T11', 'Structurer les demandes', 'analyste_faits', 'analyse', 'matrice', ['T08', 'T09', 'T10'],
       'Matrice prétention → partie concernée, moyen de fait, moyen de droit, preuve, montant et formule de calcul, demande du dispositif.'),
    _t('T12a', 'Rédiger l’en-tête', 'redacteur', 'section', 'section', ['T06', 'T07'],
       'Rédiger l’en-tête et les mentions selon le profil procédural validé ; champs manquants en [À COMPLÉTER : …], jamais inventés (RG, adresse, date de signification).'),
    _t('T12b', 'Rédiger les faits', 'redacteur', 'section', 'section', ['T09'],
       'Rédiger le rappel des faits à partir de la chronologie sourcée ; distinguer positions des parties ; conserver les contradictions utiles.'),
    _t('T12c', 'Rédiger la procédure', 'redacteur', 'section', 'section', ['T10'], 'Rédiger le rappel de la procédure à partir des actes établis.'),
    _t('T12d', 'Rédiger la discussion', 'redacteur', 'section', 'section', ['T08', 'T09', 'T10', 'T11'],
       'Rédiger la discussion par prétention ou argument : faits, texte applicable (références vérifiées seulement), analyse, preuve.'),
    _t('T12e', 'Rédiger le dispositif', 'redacteur', 'section', 'section', ['T11'],
       'Rédiger le dispositif (PAR CES MOTIFS) reprenant exactement les demandes de la matrice, leur ordre principal/subsidiaire et leurs montants.'),
    _t('T13', 'Construire le bordereau', 'documentaliste', 'bordereau', 'bordereau', ['T02', 'T11', 'T12b', 'T12d'],
       'Bordereau des pièces réellement invoquées, numérotation stable, présence vérifiée dans l’inventaire.'),
    _t('T14', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['T12a', 'T12b', 'T12c', 'T12d', 'T12e', 'T13'],
       'Assembler le Word selon le modèle du profil et contrôler l’ensemble (assertions, mentions, citations, relecture indépendante par blocs).'),
    _t('T15', 'Corriger et recontrôler', 'redacteur', 'correction', 'assemblage', ['T14'],
       'Correction ciblée des défauts localisés (au plus deux passages automatiques), puis nouveau contrôle.', required=False),
    _t('T16', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['T14'],
       'Paquet final : projet Word, bordereau, inventaire, rapport des sources, rapport de contrôle, décisions résiduelles ; validation du contenu demandée.'),
]

CONCLUSIONS = [
    _t('C01', 'Cadrer', 'superviseur', 'cadrage', 'cadrage', [], 'Cadrer : réponse aux dernières conclusions adverses, demandes à maintenir, délai, juridiction, voie, représentation.'),
    _t('C02', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', ['C01'], 'Inventorier pièces, courriels, agenda ; versions des écritures.'),
    _t('C03', 'Sélectionner les écritures', 'documentaliste', 'selection_ecritures', 'selection_ecritures', ['C02'],
       'Identifier nos dernières conclusions valides et les dernières adverses : auteur, partie, nature, version, date, source de l’information ; un brouillon récent ne remplace pas une version déposée.'),
    _t('C04', 'Lire nos conclusions', 'documentaliste', 'lecture_ecriture', 'extraits', ['C03'], 'Lecture intégrale de nos dernières conclusions (couverture par page).'),
    _t('C05', 'Lire les conclusions adverses', 'documentaliste', 'lecture_ecriture_adverse', 'extraits', ['C03'], 'Lecture intégrale des dernières conclusions adverses (couverture par page).'),
    _t('C06', 'Extraire les moyens adverses', 'analyste_faits', 'analyse', 'matrice', ['C05'],
       'Pour chaque prétention, moyen, pièce et élément nouveau adverse : extrait localisé, position, preuves invoquées ; aucun moyen omis, y compris en dernière page.'),
    _t('C07', 'Comparer aux versions antérieures', 'analyste_faits', 'analyse', 'comparaison', ['C03', 'C05'],
       'Comparer les conclusions adverses avec leur version antérieure si elle existe : demandes modifiées, pièces ajoutées, moyens nouveaux.', required=False),
    # 5.6.118 (lot O4) : recherche approfondie à plusieurs agents (``recherche_approfondie56118``) — sous-mission « analyse de l'adversaire » :
    # C03, C05, C06, C07 existantes + fiche fermée C22 ; « analyse de notre dossier » : C02, C04 + lectures C23, C24 et fiche fermée C25.
    # Sous-missions facultatives : un écart de format après une reprise donne un résultat partiel signalé, jamais un arrêt de la mission.
    _t('C22', 'Analyser l’adversaire', 'analyste_faits', 'analyse_adverse', 'fiche_adverse', ['C05', 'C06', 'C07'],
       'Fiche fermée des dernières écritures adverses : prétentions, dispositif, moyens numérotés, fins de non-recevoir et exceptions, demandes chiffrées '
       '(article 700, dépens), pièces invoquées et pièces manquantes, parties adverses ; chaque élément avec ses sources.', required=False),
    _t('C08', 'Qualifier la procédure', 'analyste_procedure', 'profil', 'profil_procedural', ['C01', 'C04'], 'Profil procédural daté applicable aux écritures.'),
    _t('C23', 'Lire nos pièces', 'documentaliste', 'lecture_dossier', 'extraits', ['C02'], 'Lecture intégrale de nos pièces (couverture par page) pour l’analyse de notre dossier.',
       required=False),
    _t('C24', 'Lire les échanges du client', 'documentaliste', 'lecture_echanges_client', 'echanges', ['C02'],
       'Lire les courriels rattachés au dossier (client compris) : faits, dates, pièces annoncées.', required=False),
    _t('C25', 'Analyser notre dossier', 'analyste_faits', 'analyse_dossier', 'fiche_dossier', ['C02', 'C04', 'C23', 'C24'],
       'Fiche fermée de notre dossier : chronologie des faits datée et sourcée, pièces utiles, points faibles, éléments à demander au client.', required=False),
    # 5.6.118 (lot O, O5) : sans connecteur juridique (mode local strict), la recherche n'arrête pas la mission : le résultat le dit et liste
    # ce qui n'a pas pu être vérifié (« Reste à vérifier ») ; aucune référence non retrouvée n'est jamais présentée comme vérifiée.
    _t('C09', 'Rechercher le droit', 'chercheur', 'recherche', 'recherche', ['C06', 'C08', 'C22'], 'Textes et décisions utiles à la réponse, autorités contraires comprises.',
       required=False),
    # 5.6.118 (lot O4) : recherches complémentaires facultatives (registres publics, politique de sortie, journal des échanges du lot I2)
    _t('C26', 'Recherches complémentaires', 'chercheur', 'recherche_complementaire', 'recherche_complementaire', ['C22', 'C25'],
       'Si utile : registres publics (Recherche d’entreprises, BODACC) pour les parties adverses identifiées par leur SIREN ; aucune recherche internet sans '
       'l’accord de l’avocat.', required=False),
    _t('C10', 'Préparer la réponse point par point', 'analyste_faits', 'analyse', 'reponse', ['C04', 'C06', 'C09', 'C22', 'C25'],
       'Pour chaque argument adverse : réponse proposée, preuves favorables et défavorables, droit applicable, choix stratégique ou besoin d’instruction ; argument sans réponse visible.'),
    _t('C11', 'Demandes maintenues', 'analyste_faits', 'analyse', 'demandes_maintenues', ['C04', 'C10'],
       'Prétentions et moyens de nos écritures précédentes à maintenir ; toute prétention antérieure non reprise est signalée avant validation.'),
    _t('C12', 'Rédiger faits et procédure', 'redacteur', 'section', 'section', ['C04', 'C06', 'C25'], 'Rédiger faits et procédure actualisés.'),
    _t('C13', 'Rédiger la discussion', 'redacteur', 'section', 'section', ['C09', 'C10', 'C11'],
       'Rédiger la discussion : sous-parties par question à trancher, réponse à chaque argument adverse, demandes maintenues ; la dernière demande ne disparaît jamais.'),
    _t('C14', 'Rédiger le dispositif', 'redacteur', 'section', 'section', ['C11', 'C13', 'C22'], 'Dispositif reprenant toutes les prétentions maintenues et leurs montants.'),
    _t('C15', 'Construire le bordereau', 'documentaliste', 'bordereau', 'bordereau', ['C02', 'C12', 'C13'], 'Bordereau des pièces du cabinet réellement citées ; pièces adverses distinctes.'),
    _t('C16', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['C08', 'C12', 'C13', 'C14', 'C15'],
       'Assembler et contrôler : prétentions discussion/dispositif, demandes maintenues vs écritures précédentes, pièces citées vs bordereau, profil applicable.'),
    _t('C17', 'Corriger et recontrôler', 'redacteur', 'correction', 'assemblage', ['C16'], 'Correction ciblée puis nouveau contrôle (deux passages au plus).', required=False),
    # 5.6.118 (lot O) : une mission, un résultat complet à valider — après l'assemblage, les pièces numérotées et tamponnées (bordereau de la
    # mission comme source unique, format de la préférence du cabinet), le PDF des conclusions rouvert et le projet de message RPVA (état
    # « projet », aucun code émis) ; C18 présente la carte « Résultat à valider ». Rien n'est envoyé, déposé ni signé par le logiciel.
    _t('C19', 'Préparer les pièces', 'documentaliste', 'pieces', 'pieces', ['C15', 'C16'],
       'Pièces numérotées et tamponnées depuis le bordereau des conclusions : PDF « Pièce n° X », dossier fusionné, bordereau Word et PDF, envois e-Barreau ; '
       'pièces en doute posées en questions regroupées.'),
    _t('C20', 'PDF des conclusions', 'controleur', 'pdf_acte', 'pdf_acte', ['C16'], 'PDF des conclusions produit localement, rouvert et contrôlé, à côté du Word.'),
    _t('C21', 'Projet de message RPVA', 'gestion', 'projet_rpva', 'projet_rpva', ['C16', 'C19', 'C20'],
       'Projet de message RPVA : destinataire, objet, texte et pièces jointes inscrits au registre ; aucun code ni envoi avant la validation de l’avocat.'),
    # 5.6.118 (lots O4 et O5) : relecture contradictoire par un agent distinct du rédacteur (rôle « contrôleur », consigne de relecteur adverse) puis
    # note de synthèse sans modèle (choix, risques, arbitrages, questions au client en projet, comparaison, paragraphes reliés à leurs sources).
    # Ni l'une ni l'autre ne dépend du PDF ni du projet RPVA : corriger ces parties ne relance aucun appel au modèle.
    _t('C27', 'Relecture contradictoire', 'controleur', 'relecture_contradictoire', 'relecture', ['C09', 'C11', 'C15', 'C16', 'C22'],
       'Relire comme l’adversaire puis le juge : tableau moyen adverse → réponse, cohérence des chiffres, références vérifiées, pièces citées au bordereau, '
       'délais et calendrier, correspondance entre avocats jamais produite.', required=False),
    _t('C28', 'Note de synthèse', 'superviseur', 'synthese_avocat', 'synthese', ['C04', 'C16', 'C22', 'C25', 'C26', 'C27'],
       'Note de synthèse pour l’avocat (choix faits, risques, points à arbitrer), projet de questions au client, comparaison avec la version précédente, '
       'paragraphes reliés à leurs sources ; mode local strict dit.', required=False),
    _t('C18', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['C16', 'C19', 'C20', 'C21', 'C27', 'C28'],
       'Carte « Résultat à valider » : conclusions Word et PDF, bordereau, pièces tamponnées, projet RPVA, note de synthèse, relecture contradictoire, '
       'reste à vérifier ; validation de l’ensemble.'),
]

# 5.6.51 (audit 5.6.50, A01 et A07) : préparation d'audience et livrable libre, avec les mêmes types de tâches (aucun moteur parallèle).
AUDIENCE = [
    _t('H01', 'Cadrer', 'superviseur', 'cadrage', 'cadrage', [], 'Cadrer la préparation : audience visée, juridiction, enjeux, ce que l’avocat doit pouvoir dire.'),
    _t('H02', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', ['H01'], 'Inventorier écritures, pièces, courriels et agenda ; versions des écritures.'),
    _t('H03', 'Lire les pièces', 'documentaliste', 'lecture_pieces', 'extraits', ['H02'], 'Lire les écritures et pièces déterminantes ; extraits localisés.'),
    _t('H04', 'Lire les échanges', 'documentaliste', 'lecture_echanges', 'echanges', ['H02'], 'Courriels utiles : engagements, pièces annoncées, demandes du juge.'),
    _t('H05', 'Examiner l’agenda', 'documentaliste', 'agenda', 'agenda', ['H02'], 'Dates confirmées ou indicatives ; audience et calendrier de procédure.'),
    _t('H06', 'Chronologie utile', 'analyste_faits', 'analyse', 'chronologie', ['H03', 'H04', 'H05'],
       'Chronologie utile à l’audience : événement, date et précision, auteur, source ; faits sans date à part.'),
    _t('H07', 'Prétentions en présence', 'analyste_faits', 'analyse', 'matrice', ['H03'],
       'Prétentions de chaque partie, moyens, montants et pièces invoquées ; points contestés.'),
    _t('H08', 'Pièces clés et pièces manquantes', 'gestion', 'analyse', 'diligences', ['H02', 'H07'],
       'Pièces clés à avoir à l’audience ; pièces attendues non reçues avec un brouillon de demande (rien n’est envoyé).'),
    _t('H09', 'Rechercher le droit', 'chercheur', 'recherche', 'recherche', ['H07'], 'Textes et décisions utiles, autorités contraires comprises ; références vérifiées seulement.'),
    _t('H10', 'Rédiger la synthèse', 'redacteur', 'section', 'section', ['H06', 'H07'], 'Synthèse actualisée du dossier pour l’audience.'),
    _t('H11', 'Questions et note de plaidoirie', 'redacteur', 'section', 'section', ['H07', 'H08', 'H09'],
       'Questions à anticiper et projet de note de plaidoirie, attribuant chaque affirmation à son auteur.'),
    _t('H12', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['H10', 'H11'], 'Assembler le dossier d’audience (Word) et le contrôler.'),
    _t('H13', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['H12'], 'Paquet final et décisions résiduelles.'),
]

LIVRABLE = [
    _t('L01', 'Cadrer', 'superviseur', 'cadrage', 'cadrage', [], 'Cadrer le résultat attendu, son destinataire et ses limites.'),
    _t('L02', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', ['L01'], 'Inventorier les sources utiles du dossier.'),
    _t('L03', 'Lire les pièces', 'documentaliste', 'lecture_pieces', 'extraits', ['L02'], 'Lire les pièces déterminantes ; extraits localisés.'),
    _t('L04', 'Lire les échanges', 'documentaliste', 'lecture_echanges', 'echanges', ['L02'], 'Lire les courriels utiles.'),
    _t('L05', 'Établir les faits et les changements', 'analyste_faits', 'analyse', 'chronologie', ['L03', 'L04'],
       'Faits et prétentions utiles, avec auteur et source ; ce qui a changé récemment.'),
    _t('L06', 'Rechercher le droit', 'chercheur', 'recherche', 'recherche', ['L05'], 'Droit utile ; références vérifiées seulement.', required=False),
    _t('L07', 'Rédiger', 'redacteur', 'section', 'section', ['L05', 'L06'], 'Rédiger le livrable demandé.'),
    _t('L08', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['L07'], 'Assembler le Word et le contrôler.'),
    _t('L09', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['L08'], 'Paquet final et décisions résiduelles.'),
]

# 5.6.118 (lot O, cas 2) : « Rédige les CGV de la société KERVILAC » → acte complet et définitif à valider. Analyse du besoin (type d'acte,
# société), trame et clauses du cabinet (bibliothèque de modèles), questions regroupées (lot H), droit applicable (circuit de recherche
# existant, facultatif : sans connecteur, le résultat le dit), rédaction par le moteur de rédaction des documents (``docrequest520.draft``,
# trame de la bibliothèque), relecture et dépôt du Word, PDF rouvert, carte « Résultat à valider ». Exécuteurs : ``actes56118``.
ACTE = [
    _t('A01', 'Analyser le besoin', 'superviseur', 'acte_besoin', 'cadrage', [],
       'Type d’acte demandé (contrat, protocole, conditions générales B2B ou B2C, CGU, politique de confidentialité), société concernée et '
       'données déjà connues du cabinet ; rien n’est inventé.'),
    _t('A02', 'Trame et clauses du cabinet', 'documentaliste', 'acte_trame', 'inventaire', ['A01'],
       'Trame effective de la bibliothèque (modèle du cabinet s’il existe), clauses retenues par défaut, informations requises et état de la trame.'),
    _t('A03', 'Questions regroupées', 'gestion', 'acte_questions', 'reponse', ['A01', 'A02'],
       'Toutes les informations manquantes posées en une seule carte (indispensables d’abord) ; les réponses de l’avocat sont reprises telles quelles.'),
    _t('A04', 'Droit applicable', 'chercheur', 'recherche', 'recherche', ['A01'],
       'Textes et décisions utiles à l’acte par les connecteurs juridiques ; seules les références vérifiées sont citables.', required=False),
    _t('A05', 'Rédiger l’acte', 'redacteur', 'acte_redaction', 'section', ['A02', 'A03', 'A04'],
       'Rédaction complète sur la trame et le style du cabinet, avec les réponses de l’avocat ; mentions manquantes laissées apparentes.'),
    _t('A06', 'Relire et déposer le Word', 'controleur', 'acte_relecture', 'assemblage', ['A02', 'A05'],
       'Couverture des articles de la trame, mentions à compléter, relecture indépendante, Word dans le modèle du cabinet déposé et relu.'),
    _t('A07', 'PDF de l’acte', 'controleur', 'acte_pdf', 'pdf_acte', ['A06'], 'PDF produit localement, rouvert et contrôlé, à côté du Word.'),
    _t('A08', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['A06', 'A07'],
       'Carte « Résultat à valider » : acte Word et PDF, reste à vérifier, questions ; validation de l’ensemble.'),
]

# 5.6.118 (lot O, cas 3) : « Prépare le transfert de siège de ZORVAL » → formalité complétée à valider. Formalité préparée sur l'opération
# Corporate existante (``formalites56109``), pièces requises jointes dans leurs octets exacts, données sourcées, étape du navigateur CONFIÉE au
# poste appairé (``delegation56118``, profil K1 du Guichet unique) qui remplit et téléverse sans jamais signer, soumettre ni payer, récapitulatif
# contrôlé (``formalites56109.synthese``), carte « Résultat à valider ». Sans poste : « En attente d'un poste connecté », le reste est prêt.
# Exécuteurs : ``formalite_mission56118``.
FORMALITE = [
    _t('F01', 'Identifier la formalité', 'superviseur', 'formalite_cadrage', 'cadrage', [],
       'Nature de la formalité, société, opération Corporate existante et profil du Guichet unique ; formalité préparée sans aucune connexion.'),
    _t('F02', 'Pièces requises', 'documentaliste', 'formalite_pieces', 'inventaire', ['F01'],
       'Pièces exigées (décision, statuts à jour, justificatif du siège, annonce légale) retrouvées dans le dossier et jointes dans leurs octets exacts.'),
    _t('F03', 'Données de la formalité', 'analyste_faits', 'formalite_donnees', 'formalite', ['F01', 'F02'],
       'Tableau des données : valeur, source et statut ; données retrouvées dans les pièces vérifiées, données manquantes posées en questions.'),
    _t('F04', 'Remplir sur le Guichet unique', 'gestion', 'formalite_navigateur', 'etape_navigateur', ['F02', 'F03'],
       'Étape du navigateur confiée au poste appairé : remplir les champs, téléverser les pièces, enregistrer le récapitulatif ; jamais signer, '
       'soumettre ni payer.'),
    _t('F05', 'Contrôler le récapitulatif', 'controleur', 'formalite_synthese', 'recapitulatif', ['F03', 'F04'],
       'Récapitulatif enregistré par le poste comparé aux données vérifiées et aux pièces jointes ; chaque écart est montré.'),
    _t('F06', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['F02', 'F03', 'F04', 'F05'],
       'Carte « Résultat à valider » : données, pièces, étape du navigateur, récapitulatif contrôlé ; signature, soumission et paiement par l’avocat.'),
]

# 5.6.123 : acte de procédure simple (désistement, acceptation de désistement, constat d'accord, homologation d'un protocole, retrait du rôle) :
# lire d'abord le protocole et les actes, cadrer D'APRÈS eux (juridiction, RG, parties relevés aux pièces), rédiger, contrôler, présenter.
# Ni recherche approfondie, ni analyse de l'adversaire, ni sélection des « écritures des parties » (``procedure56123``).
PROCEDURE_SIMPLE = [
    _t('S01', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', [], 'Inventorier les pièces du dossier : protocole, assignation, conclusions, ordonnances.'),
    _t('S02', 'Lire le protocole et la procédure', 'documentaliste', 'lecture_pieces', 'extraits', ['S01'],
       'Lire le protocole (ou l’accord) et les derniers actes de la procédure : juridiction saisie, numéro RG, parties et leurs rôles, avocats, '
       'stipulations relatives au désistement, aux dépens et aux frais ; extraits localisés.'),
    _t('S03', 'Cadrer d’après les pièces', 'superviseur', 'cadrage', 'cadrage', ['S02'],
       'Cadrer l’acte d’après les pièces lues (juridiction, numéro RG, parties, rôle du cabinet, stipulations du protocole). Ne signaler comme '
       'manquant que ce qui ne figure dans aucune pièce, par une question précise.'),
    _t('S04', 'Rédiger l’acte', 'redacteur', 'section', 'section', ['S02', 'S03'], 'REDACTION'),
    _t('S05', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['S04'],
       'Assembler le Word et contrôler juridiction, numéro RG, parties et cohérence avec le protocole (étendue du désistement, dépens, frais).'),
    _t('S06', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['S05'], 'Acte prêt à relire et mentions à compléter.'),
]
# 5.6.123 : actes simples de société (convocation, feuille de présence, extrait de PV, affectation du résultat, pouvoir, procuration, vote
# à distance, décision de l'associé unique) : même parcours court, d'après les pièces de la société.
SOCIETE_SIMPLE = [
    _t('E01', 'Inventorier', 'documentaliste', 'inventaire', 'inventaire', [], 'Inventorier les pièces de la société : statuts, Kbis, procès-verbaux, comptes.'),
    _t('E02', 'Lire les pièces de la société', 'documentaliste', 'lecture_pieces', 'extraits', ['E01'],
       'Lire les statuts à jour, l’extrait Kbis, les derniers procès-verbaux et les comptes : dénomination, forme, capital, siège, RCS, dirigeants, '
       'associés et répartition du capital, exercice, résultat, modalités de convocation et de vote prévues par les statuts ; extraits localisés.'),
    _t('E03', 'Cadrer d’après les pièces', 'superviseur', 'cadrage', 'cadrage', ['E02'],
       'Cadrer l’acte d’après les pièces lues (société, organe compétent, date, ordre du jour ou résolutions, signataires). Ne signaler comme '
       'manquant que ce qui ne figure dans aucune pièce.'),
    _t('E04', 'Rédiger l’acte', 'redacteur', 'section', 'section', ['E02', 'E03'], 'REDACTION_SOCIETE'),
    _t('E05', 'Assembler et contrôler', 'controleur', 'assemblage', 'assemblage', ['E04'],
       'Assembler le Word et contrôler la société, les chiffres (capital, parts, voix, résultat) et la cohérence avec les statuts.'),
    _t('E06', 'Présenter à l’avocat', 'superviseur', 'presentation', 'presentation', ['E05'], 'Acte prêt à relire et mentions à compléter.'),
]
from .procedure56123 import REDACTION as _REDACTION, REDACTION_SOCIETE as _REDACTION_SOCIETE   # noqa: E402
PROCEDURE_SIMPLE[3]['instruction'] = _REDACTION
SOCIETE_SIMPLE[3]['instruction'] = _REDACTION_SOCIETE

PARCOURS = {'assignation': {'label': 'Assignation', 'tasks': ASSIGNATION, 'document_kind': 'assignation'},
            'conclusions': {'label': 'Conclusions en réponse', 'tasks': CONCLUSIONS, 'document_kind': 'conclusions'},
            'audience': {'label': 'Préparation d’audience', 'tasks': AUDIENCE, 'document_kind': 'note_audience'},
            'livrable': {'label': 'Livrable', 'tasks': LIVRABLE, 'document_kind': 'autre'},
            'acte': {'label': 'Acte juridique', 'tasks': ACTE, 'document_kind': 'contrat'},            # 5.6.118 (lot O, cas 2)
            'formalite': {'label': 'Formalité', 'tasks': FORMALITE, 'document_kind': 'formalite'},   # 5.6.118 (lot O, cas 3)
            'procedure_simple': {'label': 'Acte de procédure simple', 'tasks': PROCEDURE_SIMPLE, 'document_kind': 'conclusions'},   # 5.6.123
            'societe_simple': {'label': 'Acte simple de société', 'tasks': SOCIETE_SIMPLE, 'document_kind': 'autre'}}   # 5.6.123


# 5.6.123 (constat de l'avocat : conclusions qui prennent des heures ou restent bloquées) : la recherche approfondie du lot O4 (huit étapes :
# comparaison aux versions antérieures, analyse de l'adversaire, lecture de toutes nos pièces et des échanges du client, analyse de notre
# dossier, recherches complémentaires, relecture contradictoire, note de synthèse) n'est plus lancée d'office : seulement si l'avocat la
# demande (option de la mission ou mots « recherche approfondie », « analyse approfondie », « en profondeur » dans l'instruction).
APPROFONDIE = ('C07', 'C22', 'C23', 'C24', 'C25', 'C26', 'C27', 'C28')


def approfondie_demandee(text):
    import re
    from .common import fold
    return bool(re.search(r'\b(?:recherche|analyse|etude) approfondie\b|\ben profondeur\b|\bapprofondi(?:e|s|es)?\b', fold(text or '').lower()))


def taches(name, approfondie=False):
    """Tâches du parcours ; conclusions sans la recherche approfondie si elle n'est pas demandée (dépendances retirées en conséquence)."""
    tasks = [dict(t) for t in template(name)['tasks']]
    if name != 'conclusions' or approfondie:
        return tasks
    gardees = [t for t in tasks if t['code'] not in APPROFONDIE]
    codes = {t['code'] for t in gardees}
    for t in gardees:
        t['depends'] = [d for d in t['depends'] if d in codes]
    return gardees


def template(name):
    from .common import Stop
    if name not in PARCOURS:
        raise Stop('parcours_inconnu')
    return PARCOURS[name]


def detect(text):
    """Parcours suggéré par l'instruction, confirmé par l'avocat avant lancement (jamais lancé sur un seul mot)."""
    import re
    from .common import fold
    f = fold(text or '')
    from .procedure56123 import detecter as _simple, detecter_societe as _societe   # 5.6.123 : actes simples avant les parcours longs
    if _simple(text):
        return 'procedure_simple'
    if _societe(text):
        return 'societe_simple'
    if re.search(r'\b(prepare|preparer|redige|rediger|redaction|etablis|etablir)\w*\s+(une |l |la |d |de |mon |notre )?(projet d |projet de )?assignation\b', f) or 'assigner ' in f or 'requete introductive' in f:
        return 'assignation'
    # conclusions : le verbe porte directement sur les conclusions (« réponds aux dernières conclusions », « rédige des conclusions en réponse »),
    # pas une autre production qui les cite (« trame de plaidoirie à partir des conclusions »)
    if re.search(r'\b(reponds|repondre|repond|replique|repliquer|prepare|preparer|redige|rediger|redaction)\w*\s+(aux |a |des |les |nos |mes |de |d |nouvelles |dernieres )*(dernieres |nouvelles )?conclusions\b', f) or 'conclusions en reponse' in f:
        return 'conclusions'
    # 5.6.118 (lot O) : actes (contrat, protocole, conditions générales, CGU, politique de confidentialité) et formalité de transfert de siège ;
    # le verbe de production porte sur l'acte nommé (« rédige les CGV », « prépare le transfert de siège »), jamais un seul mot.
    if re.search(_VERBE + r'[\s-]+' + _ARTICLE + r'(' + _ACTES + r')\b', f):
        return 'acte'
    if re.search(_VERBE + r'[\s-]+' + _ARTICLE + r'(' + _FORMALITES + r')\b', f):
        return 'formalite'
    return ''


_VERBE = r'\b(?:prepare|preparer|preparez|redige|rediger|redigez|redaction|etablis|etablir|etablissez|ecris|ecrire|fais|faire|faites|drafte|genere|produis)'
_ARTICLE = r'(?:(?:moi|nous|lui) )?(?:(?:le|la|les|l|un|une|des|du|de|d|nos|notre|mes|mon|ma|ses|son|sa|leur|leurs|nouvelles?|nouveaux?|projets? d|projets? de) ){0,3}'
_ACTES = (r'cgv|cgu|cga|conditions generales(?: de vente| d utilisation| d achat)?|politiques? de confidentialite|politiques? de protection des donnees|'
          r'contrats?|protocoles?(?: d accord| transactionnels?)?|accords? de confidentialite|avenants?')
_FORMALITES = r'transferts? (?:du |de )?siege(?: social)?|formalites? de transfert(?: de siege)?|formalites? (?:au |sur le )?guichet unique'

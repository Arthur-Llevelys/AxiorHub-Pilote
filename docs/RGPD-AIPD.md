# Trame d'analyse d'impact (AIPD) — cabinet utilisant des outils d'IA sur des données de clients

> **Aide à adapter et à valider par le cabinet, responsable du traitement.** Trame préparée par AxiorHub Pilote à partir des
> réglages du {{date}}, selon le plan de l'article 35 du RGPD (description, nécessité et proportionnalité, risques, mesures).
> L'opportunité de l'analyse, son contenu et sa conclusion relèvent du cabinet (et de l'avis de son délégué à la protection des
> données s'il en a désigné un). Les mentions « à compléter » restent à renseigner.

## 0. Faut-il une analyse d'impact ?

À apprécier par le cabinet. Les lignes directrices européennes retiennent plusieurs critères, dont deux suffisent en général :
données sensibles ou à caractère hautement personnel (dossiers de clients, données de santé ou pénales possibles), usage innovant
de technologies (modèles d'IA), personnes vulnérables, traitement à grande échelle. Conclusion du cabinet : à compléter.

## 1. Description du traitement

- Responsable du traitement : {{cabinet}} ({{barreau}}).
- Finalités : gestion des dossiers et de la correspondance ; préparation de projets (réponses, actes, notes, comptes rendus) relus
  par l'avocat ; recherche juridique ; enregistrement de réunions avec information préalable des participants.
- Données et personnes : voir la fiche de registre (sections 5 et 6).
- Outils : AxiorHub Pilote sur le serveur du cabinet ; modèle d'IA local par défaut ; services externes activés par le cabinet :

{{sous_traitants}}

- Cycle de vie : collecte (courriels, pièces, saisie, enregistrement) → analyse locale → envoi éventuel à un service externe
  (pseudonymisé quand il s'agit d'une IA externe) → relecture et validation par l'avocat → rangement dans le dossier →
  conservation, puis examen à l'échéance :

{{durees}}

## 2. Nécessité et proportionnalité

| Point | Mesure en place | Appréciation du cabinet |
|---|---|---|
| Finalités déterminées et légitimes | finalités listées au registre | à compléter |
| Base légale | contrat, obligation légale, intérêt légitime ; article 9, 2, f et article 10 pour les dossiers | à compléter |
| Minimisation | IA locale par défaut ; vers une IA externe, texte pseudonymisé et aperçu de ce qui part ; requêtes juridiques courtes, sans pièce | à compléter |
| Exactitude | tout projet préparé par l'IA est relu et validé par l'avocat avant usage | à compléter |
| Durées | tableau indicatif ; avertissement à l'échéance ; suppression seulement sur décision de l'administrateur | à compléter |
| Information des personnes | clause d'information de la lettre de mission (modèle fourni) ; case « participants informés » avant tout enregistrement | à compléter |
| Droits des personnes | accès, rectification, effacement, limitation, opposition, portabilité : procédure du cabinet | à compléter |
| Sous-traitance | contrats conformes à l'article 28 à vérifier pour chaque service de la liste | à compléter |
| Transferts hors UE | voir ci-dessous | à compléter |

Transferts :

{{transferts}}

## 3. Risques pour les personnes

Pour chaque risque : sources (personne interne, attaquant externe, fournisseur), menaces, mesures existantes, gravité et
vraisemblance (négligeable, limitée, importante, maximale), à évaluer par le cabinet.

| Risque | Exemples propres à l'IA | Mesures existantes | Gravité | Vraisemblance |
|---|---|---|---|---|
| Accès illégitime aux données | fuite chez un fournisseur d'IA externe ; réidentification malgré la pseudonymisation ; accès d'un membre à un dossier réservé | pseudonymisation, fournisseurs choisis par l'administrateur, cloisonnement des dossiers réservés, rôles, journal d'audit | à compléter | à compléter |
| Réutilisation par un fournisseur | entraînement d'un modèle sur les données transmises | contrat et réglages du fournisseur à vérifier ; IA locale par défaut | à compléter | à compléter |
| Modification non désirée | erreur ou invention d'un modèle reprise sans contrôle | relecture et validation par l'avocat ; aucun envoi sans décision | à compléter | à compléter |
| Disparition des données | panne, rançongiciel, suppression par erreur | sauvegarde chiffrée, suppression seulement confirmée par l'administrateur | à compléter | à compléter |
| Enregistrement à l'insu | réunion enregistrée sans information des participants | case obligatoire « participants informés », rappel de l'article 226-1 du Code pénal | à compléter | à compléter |
| Conservation excessive | audio, conversations ou journaux gardés sans limite | durées indicatives, carte « Données à examiner », purge automatique facultative | à compléter | à compléter |

Mesures de sécurité en place :

{{mesures}}

## 4. Plan d'action et validation

- Mesures complémentaires décidées : à compléter.
- Avis du délégué à la protection des données : à compléter.
- Risques résiduels et décision du responsable du traitement (mise en œuvre, consultation préalable de la CNIL si un risque élevé
  subsiste — article 36 du RGPD) : à compléter.
- Date et signature : à compléter. Révision prévue : à chaque nouveau service externe activé, et au moins une fois par an.

Contenus préparés par les outils d'IA : contenus relus et validés par l'avocat, sous sa responsabilité éditoriale.

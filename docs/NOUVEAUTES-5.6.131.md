# Nouveautés de la 5.6.131

Version corrective : moins de réponses inventées, un entraînement plus sûr, la lecture directe de Légifrance réparée. Rien n'est jamais
envoyé, déposé, signé ni payé sans vous, sauf le message d'absence et les publications que vous avez validées une à une.

## Moins de réponses inventées

- **Un nom inconnu n'obtient plus d'histoire inventée.** Avec votre IA entraînée, si vous interrogez AxiorHub sur une personne ou une société
  absente de vos dossiers et des pièces lues, il répond « Je ne trouve pas… » sans interroger l'IA.
- **La fiche exacte du dossier est jointe à la question.** Dossier ouvert, ou simplement nommé (« Combien réclame-t-on pour Mme X ? ») :
  votre IA entraînée reçoit les parties, les faits validés et les décisions enregistrés. Elle répond en une phrase, ou dit que la fiche ne
  l'indique pas. Un dossier réservé à d'autres n'est jamais joint. Plus vos fiches sont à jour, meilleures sont les réponses.
- **Réponses stables** : votre IA entraînée répond toujours à température zéro. La même question donne la même réponse ; cela ne la rend pas
  exacte pour autant.
- **Dates et montants vérifiés** : ceux que l'IA entraînée écrit sans qu'ils figurent dans les pièces lues sont signalés sous la réponse.
- **Entraînement** : l'IA apprend à lire une fiche, à comprendre une question indirecte et à dire « Je n'ai pas appris ce dossier ». Mesures et limites : `docs/ATELIER-IA.md`.

## Légifrance et Judilibre lus d'office

- Un article ou une décision nommés dans votre question sont lus à la source officielle avant la réponse (trois au plus). Seule la
  référence part, jamais votre question ni le nom du client.
- Si la recherche ne trouve rien, l'IA reçoit la consigne de ne citer aucune référence, et la réponse l'indique.
- **Panne réparée** : depuis la 5.6.108, la lecture directe d'un article échouait en silence avec les petits modèles. Elle prend maintenant
  le texte en vigueur.
- Légifrance éclaire le droit, pas les faits d'un dossier. Pour les faits : ouvrez le dossier, ou « Vérifier dans les pièces ».
- Il faut avoir connecté Légifrance et Judilibre dans les Paramètres. En mode strictement local, rien n'est interrogé.

## Mon IA entraînée sur mes données

- **Vérifier dans les pièces** : jusqu'à six extraits exacts d'un dossier, avec leur lien. Des dates ou montants différents sont signalés ; si
  rien n'est assez précis, AxiorHub le dit. Aucune IA n'est interrogée.
- **Apprendre mon style** : seulement vos règles et vos trames, sans aucun dossier, noms masqués.
- **Pénal sensible** : une IA installée dans l'Ollama de cet ordinateur lit un seul extrait (2 000 caractères), sans rien apprendre ni changer
  votre IA habituelle.
- **Écarter un passage** avant l'entraînement : il disparaît aussi des listes et des résumés.
- **Avant d'utiliser l'IA** : vous comparez une réponse à un texte de référence qu'elle n'a pas appris, puis vous donnez votre accord.
- **Panne réparée** : sous Windows, regarder l'avancement pouvait arrêter l'entraînement.
- Un import dans Ollama interrompu reprend sans refaire l'entraînement.
- **À refaire** : les sélections préparées avec la 5.6.130 et pas encore entraînées doivent être préparées de nouveau. Une IA déjà entraînée
  reste utilisable, mais n'a pas les nouveaux exercices : entraînez-en une nouvelle pour en profiter.

## Agenda

- Une plage choisie au clavier ne reprend plus une ancienne sélection.

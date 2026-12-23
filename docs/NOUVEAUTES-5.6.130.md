# Nouveautés de la 5.6.130

Objectif de la version : une IA locale qui apprend les dossiers du cabinet, des corrections et des parcours plus sûrs. Rien
n'est jamais envoyé, déposé, signé ni payé sans vous, sauf le message d'absence et les publications que vous avez validées une à une.

## Mon IA entraînée sur mes données

- **Paramètres › Mon IA entraînée sur mes données** (administrateur) : une petite IA locale apprend vos dossiers (parties, faits, décisions,
  écrits relus, courriels envoyés) et votre manière d'écrire, avec les vraies données. Elle reste au cabinet.
- **Cinq étapes** : préparer l'ordinateur, choisir les dossiers, relire ce qui sera appris, entraîner cette nuit ou maintenant, essayer puis
  utiliser. Un clic suffit pour revenir à l'IA d'avant.
- **Matériel** : une carte graphique NVIDIA ou AMD d'au moins 8 Go (12 Go conseillés). Entraîner demande plus de mémoire qu'utiliser.
- **Ensuite** : l'IA sert dans AxiorHub, dans Ollama (0.30 ou plus récent) ou dans Unsloth Studio.
- **Essai réel** (carte de 16 Go, douze dossiers fictifs) : entraînée en moins de sept minutes, 54 bonnes réponses sur 60.
- **Expérimental** : l'IA peut inventer une réponse, surtout sur un dossier qu'elle n'a pas appris, ou glisser dans un texte un détail d'un
  autre dossier. Vérifiez dans le dossier. Limites : `docs/ATELIER-IA.md`.

## Haiku et Hector AI par le navigateur supervisé

- Page **Navigateur supervisé**, carte « Haiku et Hector AI » (avocat, administrateur), visible quand le cabinet a activé l'un des deux
  services dans Paramètres › Intégrations, après lecture de ses conditions.
- Vous écrivez la demande ; les noms sont remplacés ; vous lisez **le texte exact qui partira**, puis « Autoriser cet envoi » ou « Refuser ».
- La fenêtre du service s'ouvre : vous vous connectez vous-même et ouvrez une conversation vide, puis « Reprendre ». La demande est écrite
  et envoyée **une seule fois**. AxiorHub ne saisit jamais d'identifiant ni de mot de passe.
- La réponse revient dans la carte, noms rétablis : vous la corrigez, puis vous la rangez dans le dossier (note « à relire », avec le nom du
  service) ou vous ne la gardez pas. Les dossiers réservés ne sont jamais proposés.
- Champ ou bouton non reconnu : AxiorHub vous rend la main au lieu de deviner ; une réponse non relevée se colle à la main.
- **Limite** : les pages de ces services sont derrière une connexion. La fonction a été essayée sur un site simulé, pas sur Haiku ni sur
  Hector AI.

## Corrections

- Entraînement d'un modèle : les défauts relevés par le cahier des charges sont corrigés (voir `CHANGELOG.md`).
- Erreur rare « no such table » après l'ouverture de plusieurs bases : corrigée à la source.
- Paramètres : « Horaires de fonctionnement », « Interface » et la description de la rubrique du droit sont traduits en anglais, allemand,
  espagnol et finnois.
- Deux parcours de contrôle (agenda, relecture) attendent la bonne valeur au lieu de lire l'écran trop tôt.

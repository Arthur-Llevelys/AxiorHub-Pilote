# Nouveautés de la 5.6.115

Des pages pensées pour l'avocat : plus simples, qui ne bougent plus seules et qui tiennent dans un écran. Le détail est dans
`CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client `MARTIN`).

## Mode simple

AxiorHub ne montre plus que ce qui sert à décider. Les détails techniques (numéro de reçu, appels au modèle, identifiants, sources
brutes, état des sources de courriels) sont masqués. Pour les voir, cochez **Mon compte › Détails techniques › « Afficher les détails
techniques »** : ce choix ne change que votre affichage.

## Demandes sans dossier

- Une question ou une réponse à rédiger qui ne concerne aucun dossier (un prospect, une question générale) part directement.
  Si un dossier pourrait correspondre, la réponse propose « Dossier possible : … — Rattacher ».
- Quand AxiorHub doit vraiment vous demander le dossier, la carte propose :
  - la liste des dossiers possibles ;
  - **Sans dossier (tout le cabinet)** ;
  - **Autre dossier**, pour chercher parmi tous les dossiers ;
  - **Créer un dossier**, puis la même demande repart dedans, sans la retaper.
- Un projet de document Word demande toujours un dossier : il y est déposé.
- Un seul clic suffit ; « Lancement en cours… » s'affiche aussitôt.

## Pages stables, sur un écran

- **Missions** : la liste à gauche, la mission choisie à droite, les boutons toujours visibles en bas. Filtres : À relire, En cours,
  Non terminées, Toutes. La page ne remonte plus seule ; « Actualisation automatique » peut être coupée sur la page.
- **Aujourd'hui** : chaque bloc défile dans son cadre ; la page ne bouge plus pendant que vous lisez ou écrivez.
- **À relire** : trois boutons principaux (Valider ou Envoyer…, Modifier, Écarter) ; Reporter, « Mettre dans mes brouillons » et les
  autres actions sont dans **Plus**.

## Courriels : envoyer plus tard, relancer

- **Envoyer…** depuis À relire : maintenant, dans 1 h, ce soir 18 h, demain 9 h, lundi 9 h ou à la date choisie. L'envoi prévu
  apparaît dans **Envois programmés**, où vous pouvez le modifier ou l'annuler.
- **Répondre plus tard**, depuis la lecture d'un courriel : la réponse s'ouvre avec ces mêmes horaires.
- **Relancer si pas de réponse le…**, sur un message envoyé : à la date dite, s'il n'y a pas de réponse, un brouillon de relance est
  préparé dans À relire. Il n'est jamais envoyé sans vous.
- **Réponses types** (accusé de réception, demande de pièces, absence) : une routine peut les préparer en brouillon à l'arrivée d'un
  message ; vous les validez en un clic.

Rien n'est envoyé sans la validation d'une personne.

## Sécurité des brouillons

Un repère oublié entre doubles crochets (par exemple `[[VARIANTE 1]]`) ou des variantes non choisies bloquent désormais toujours
l'envoi : choisissez la variante ou complétez le passage, puis validez.

## Conversations IA

Si Open WebUI refuse d'être affiché dans AxiorHub, la page le dit tout de suite, donne la ligne à coller dans la configuration
d'Open WebUI et propose « Ouvrir dans un nouvel onglet », au lieu d'un cadre gris.

# Nouveautés de la 5.6.127

Objectif de la version : des analyses fiables des pièces reçues, une messagerie complète et une IA locale qui travaille sans gêner le
cabinet. Le détail est dans `CHANGELOG.md`. Rien n'est jamais envoyé, déposé, signé ni payé sans vous, sauf le message d'absence que
vous avez programmé.

## Procédure

- **Note sur les écritures reçues refondue** : partie et qualité lues sur la page de garde, l'essentiel en tête, demandes, moyens de
  procédure puis de fond, ce qui est nouveau, repris ou abandonné, une piste de réponse et les pièces ; trois questions au plus.
- **Avis de procédure plus sûrs** : une note d'AxiorHub n'est plus relue comme un avis ; la date d'audience est la bonne ; une date
  incertaine reste « à qualifier » et n'entre jamais à l'agenda. Les notes et dates douteuses d'avant se retirent depuis « À relire ».
- **Fiche condensée du dossier** : procédure, faits, pièces clés, échéances, position adverse, ce qui manque ; datée, sourcée, corrigeable.
- **Courriels rattachés au bon dossier** par le numéro RG ou votre référence, confirmé d'un clic.

## WhatsApp

- **Importer une discussion exportée** (Android ou iPhone) : pièce PDF lisible, médias, vocaux transcrits sur le poste, bordereau.
- **WhatsApp Business** : numéro dédié ou coexistence avec l'application ; discussions par client, rattachées au dossier ; réponses
  envoyées seulement après aperçu et confirmation (désactivé par défaut).

## Messagerie

- **Signature et chiffrement S/MIME**, vérifiés à la lecture.
- **Message d'absence** sur le serveur (Sieve) ; à défaut, AxiorHub répond lui-même pendant l'absence que vous avez programmée.
- **Plein écran** pour lire et rédiger ; **aperçu des pièces jointes à droite**.
- **Chronomètre des diligences** : le temps passé sur un courriel vous est proposé comme diligence à valider.

## IA locale

- **Le travail lourd attend la nuit** ou les temps morts ; la mémoire du modèle est rendue quand il ne sert pas ; « Ce que fait l'IA »
  montre ce qui tourne et ce qui attend.
- **« Cette tâche dépasse l'IA de ce poste »** vous est dit avant la demande, avec les solutions.
- **L'IA locale en un bouton** : AxiorHub installe Unsloth Studio et le modèle adapté au poste. Avec une carte graphique de 8 Go,
  Gemma 4 26B (moteur Vulkan sur AMD et Intel, CUDA sur NVIDIA). Sans carte graphique et avec 32 Go de mémoire : Gemma 4 E2B pour le
  tri, l'extraction et le choix de l'outil, et Gemma 4 26B pour la rédaction, en tâche de fond, le résultat arrivant dans
  « À relire ». Avec moins de mémoire : la rédaction est confiée au moteur d'un autre poste du cabinet ou, si vous le choisissez, à
  une IA externe avec pseudonymisation. Configuration recommandée : 32 Go de mémoire et une carte de 8 Go.
- **Des consignes réglées pour chaque modèle** (Gemma 4 26B, Gemma 4 E2B, Qwen4, Qwen3.5) et des réglages prudents (température
  basse), vérifiés sur 104 cas fictifs dont 24 jamais vus pendant le réglage.
- **Des gardes qui ne dépendent pas du modèle** : un changement de coordonnées bancaires rend le courriel suspect ; une phrase recopiée
  d'une instruction cachée dans un document est retirée ; des caractères étrangers glissés dans une réponse française sont repris, sur le moteur local comme chez les fournisseurs.
- **Mesure des postes du cabinet** avant de choisir les modèles par défaut.

## Et aussi

- Mises à jour automatiques cochées par défaut (versions signées, la nuit) ; navigateur supervisé mieux protégé (montants, suppression,
  paiement, texte caché) ; page « Maturité des fonctions » ; tableau « Objectifs mesurés ».

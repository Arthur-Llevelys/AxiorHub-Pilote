# Mesure de la réactivité — AxiorHub Pilote 5.6.118 (lot L, L3)

Ce document fixe **comment** la réactivité des lectures locales est mesurée. Les chiffres ci-dessous sont des **objectifs de recette**,
pas des promesses : ils valent pour la machine, le cabinet fictif et les réglages décrits ici. Les mesures sur la machine du cabinet
restent à faire par l'avocat ou à sa demande (cahier des charges 5.6.118, § 4).

## Objectifs

| Mesure | Ce qui est chronométré | Objectif (95e centile) |
|---|---|---|
| Écran local utile | Aujourd'hui, À relire : du début de la navigation au premier contenu utile visible | < 500 ms |
| Première sélection | clic sur une ligne d'« À relire » → sujet et texte du projet affichés dans le lecteur | < 200 ms |
| Retour | « Retour à la liste » (un panneau à la fois, 390 px) et bouton Retour du navigateur vers « À relire » | < 300 ms |

Une lecture locale **n'attend ni IMAP, ni Nextcloud, ni MCP, ni modèle** : le rapport compte, pour chaque mesure, les commandes IMAP,
les requêtes Nextcloud et les appels au modèle faits avant l'affichage utile. Ils doivent être à zéro pour les écrans locaux. La liste de
Courriels (données distantes) est relevée à titre d'information, sans objectif local.

## Protocole

- **Machine** : relevée automatiquement dans le rapport (système, processeur, cœurs, mémoire, version de Python) ; un étalon de calcul
  (boucle Python fixe) est chronométré avant et après la mesure. Un écart important signale une machine chargée (suite de tests en
  parallèle, indexation) : les chiffres ne sont pas corrigés, la mesure est à refaire.
- **Cabinet fictif** : trois dossiers (DOS-001 DURAND c. MARTIN, DOS-002, DOS-003 ZORVAL c. KERVILAC), 40 projets de réponse à relire
  (`--a-relire`), 2 000 courriels dans la boîte de réception du faux serveur IMAP (`--courriels`), plus Envoyés, Brouillons et Corbeille.
- **Cache** : la première ouverture de chaque page est faite à froid (processus du serveur et navigateur neufs, cache HTTP vide) et
  relevée à part (« à froid ») ; les répétitions (`--repetitions`, 20 par défaut) sont faites à chaud, dans la même session.
- **Réseau** : aucun service réel. Faux IMAP et faux Nextcloud de bouclage, **lents** : chaque commande attend 400 à 800 ms (tirage
  uniforme, `--latence-min`, `--latence-max`) ; une connexion IMAP en attend deux (TCP puis TLS). Le navigateur ne peut joindre que
  l'adresse du banc (résolution des noms bloquée).
- **IA active ou en pause** : par défaut `--ia pause` (« Mettre l'IA en pause » enregistrée et modèle arrêté : port de bouclage fermé) ;
  `--ia active` garde le faux fournisseur du banc (il répond et compte ses appels).
- **Fenêtre** : 1 366 × 900 pour les écrans et la première sélection (liste et lecteur côte à côte) ; 390 × 844 pour « Retour à la liste ».
- **Horloge** : `performance.now()` dans la page (sondage toutes les 10 ms) ; pour le bouton Retour du navigateur, horloge du banc
  (surcoût de Playwright compris, donc défavorable).

## Lancer la mesure

```
python scripts/mesure_reactivite56118.py --repetitions 20 --sortie <dossier temporaire>
python scripts/mesure_reactivite56118.py --ia active --sortie <dossier temporaire>
```

Outil du poste de développement seulement (Edge par Playwright) ; jamais sur le serveur du cabinet ni sur l'installation réelle. Le
rapport (`rapport.json`, `rapport.txt`) ne contient que des nombres, des routes et des noms de fichiers. L'ouverture des pages à froid
et à chaud, avec le détail de chaque requête et le profil des routes lentes, se mesure avec `scripts/mesure_ouverture56118.py`.

Le parcours navigateur `P118u` (`scripts/parcours_p118u.py`) relève aussi la première sélection dans `P118u-mesures.json`,
sans les exiger.

## Relevé du 6 décembre 2026 (poste de développement)

Poste : Windows 11, processeur AMD 16 cœurs logiques, 63 Go de mémoire, Edge ; `--ia pause`, 20 répétitions, réseau simulé 400 à
800 ms par commande. « Avant » : source de la branche avant le lot L ; « après » : avec le lot L. Mêmes réglages, l'un après l'autre.

| Mesure | Avant : médiane / p95 | Après : médiane / p95 | Objectif |
|---|---|---|---|
| Écran local utile, Aujourd'hui | 244 / 272 ms | 199 / 228 ms | < 500 ms : atteint |
| Écran local utile, À relire | 138 / 204 ms | 106 / 141 ms | < 500 ms : atteint |
| Première sélection (À relire) | 51 / 57 ms | 53 / 65 ms | < 200 ms : atteint |
| Retour du navigateur vers À relire | 123 / 144 ms | 113 / 133 ms | < 300 ms : atteint |
| « Retour à la liste » (390 px) | 15 / 19 ms | 14 / 17 ms | < 300 ms : atteint |
| Courriels (données distantes, information) | 2 109 / 2 506 ms | 2 049 / 2 506 ms | — |

Aucune commande IMAP, aucune requête Nextcloud et aucun appel au modèle avant l'affichage utile d'Aujourd'hui et d'À relire (relevé
du banc, avant comme après) ; la liste de Courriels attend le faux serveur IMAP lent (environ cinq commandes par ouverture), comme
attendu pour des données distantes. Les écarts entre « avant » et « après » restent dans la variation d'une série à l'autre : le lot L
n'a pas changé la réactivité mesurée ; aucune lecture locale bloquante n'a été trouvée, il n'y avait donc rien à corriger côté serveur.
Ces chiffres valent pour ce poste de développement, pas pour la machine du cabinet.

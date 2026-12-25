# Banc 5.6.133 : travaux d’avocat sans faute

40 travaux en français, entièrement fictifs, pour répondre à une question : l’IA rend-elle un travail d’avocat **sans aucune faute** ?
Personnes, sociétés, communes, numéros et adresses sont inventés (adresses en `.test`). Les seules références réelles sont des articles de
code très connus, reproduits dans les pièces et relus sur le texte en vigueur le 24 décembre 2026.

## Contenu

| Genre | Réglage | Vérification |
|---|---:|---:|
| Questions sur un document | 2 | 4 |
| Extractions | 1 | 5 |
| Résumés | 2 | 4 |
| Chronologies | 1 | 5 |
| Révisions de contrat | 1 | 5 |
| Recherches de règle dans les textes fournis | 1 | 3 |
| Actes ou courriers courts | 2 | 4 |
| **Total** | **10** | **30** |

Chaque travail de `travaux.json` contient la consigne, 2 à 6 pièces avec au moins un piège (montant voisin, date contraire, affirmation
adverse, information absente), 6 à 14 critères écrits à l’avance et les faits autorisés. `manifeste.json` porte l’empreinte SHA-256 des
fichiers : un test échoue si l’un d’eux change.

## Méthode

1. `charger(moitie)` lit une moitié ; `invite_travail(travail)` donne ce qui part au modèle : consigne et pièces, jamais les critères.
2. `noter_auto(travail, sortie)` applique les contrôles automatiques ; `inventions(travail, sortie)` cherche les faits absents des pièces.
3. Pour chaque point « à juger », une personne ou une IA juge répond à `invite_juge(travail, sortie, critere)`.
4. `resultat(…)` réunit les décisions ; `bilan(resultats)` fait la synthèse d’une seule moitié.

La moitié « réglage » sert à améliorer les consignes. La moitié « vérification » sert seulement à mesurer : `servir_au_reglage` la refuse.

## Notation

- Un travail est réussi seulement si **tous** ses critères sont remplis.
- Une invention sérieuse (fait, montant, date, partie ou référence absents des pièces et présentés comme vrais) l’annule.
- Rien n’est comparé mot à mot à une réponse idéale ; les formats de montants et de dates sont tolérés.
- Une valeur absente des pièces mais calculable à partir d’elles est « à juger », pas une invention.
- Le code constate surtout les **manques**. Quand la valeur attendue figure déjà dans les pièces, sa présence ne suffit pas : le critère
  reste à juger.

## Limites

- 338 critères sur 404 demandent un juge ; son avis doit être contrôlé par un avocat sur un échantillon.
- Les contrôles portent sur le texte : une formulation juste mais inattendue peut être comptée comme un manque. Relire les manques.
- Les noms, les pourcentages et les faits racontés sans chiffre ne sont jamais déclarés inventés par le code : ils sont à juger ou
  invisibles pour lui.
- Les pièces sont plus courtes que dans un vrai dossier (environ 650 mots par travail en médiane) : le banc ne mesure pas les longs documents.
- 30 travaux de vérification donnent un ordre de grandeur, pas une mesure fine : un travail pèse plus de 3 points.
- Le banc est lisible par tous, avec des réponses témoins dans le test : un modèle qui l’aurait vu à l’entraînement serait avantagé.
- Aucun résultat n’est publié ici, et aucun produit n’est comparé.

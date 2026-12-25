# Recherche dans les longs documents : ce qui a été mesuré (5.6.133)

Mesures du 24 décembre 2026, sur des dossiers entièrement fictifs. Poste : 62 Go de mémoire, carte AMD 16 Go ; `qwen3-embedding:0.6b` pour
la recherche par le sens, `qwen3:8b` pour reformuler la question. Rien n’a quitté le poste.

## La série

25 longs documents fictifs (32 à 130 pages, dont 5 scans mal lus) dans 4 dossiers, 102 questions en cinq langues. La plupart ne reprennent
pas les mots de la pièce. Un passage est « trouvé » seulement si l’extrait affiché contient la phrase attendue, dans la bonne pièce.

## Résultat sur les deux dossiers qui n’ont jamais servi au réglage (53 questions)

| | 5.6.132 | 5.6.133 | Cible |
|---|---:|---:|---:|
| Bon passage dans les 3 premiers | 19 (36 %) | **26 (49 %)** | 70 % |
| Bon passage dans les 10 premiers | 24 (45 %) | **30 (57 %)** | 80 % |
| Bon passage joint à la réponse de l’assistant | 24 (45 %) | **33 (62 %)** | non fixée |
| Bonne pièce parmi les 5 premières | 43 (81 %) | 43 (81 %) | 90 % |

**Les cibles ne sont pas atteintes.** Environ quatre fois sur dix, le passage attendu n’est pas dans les dix premiers : « pas trouvé » ne veut
jamais dire « absent du dossier ». Temps médian d’une recherche : 0,4 à 0,6 seconde.

Sur l’ancienne série de réglage (71 questions, surtout des pièces courtes), rien ne recule : 37 à 44 dans les trois premiers, 46 à 57 dans les
dix premiers (la version 5.6.132 est mesurée ici sans reformulation ; avec, 38 et 48).

## Comment la règle a été choisie

1. Une première règle réservait à chaque pièce ses propres places. Jugée une fois sur les 102 questions, elle aidait peu : 37 → 38 dans les
   trois premiers, 45 → 52 dans les dix premiers.
2. Les dossiers M01 et M02 (49 questions) ont alors servi à comprendre. Dans la bonne pièce, le bon passage était déjà bien classé : la perte
   venait du mélange entre pièces.
3. La règle retenue classe ensemble les passages de toutes les longues pièces. Sur M01 et M02 : 25 → 30 dans les dix premiers, mais la bonne
   pièce figure parmi les cinq premières 36 fois au lieu de 40.
4. Elle a été jugée une fois sur M03 et M04. De ces deux dossiers, seuls les totaux de l’étape 1 avaient été vus auparavant.

## Limites

- Une seule série, écrite pour cet essai ; 53 questions donnent un ordre de grandeur. Un vrai dossier n’a pas encore été mesuré.
- La page indiquée est celle où commence l’extrait : 22 fois sur 30 c’est la page attendue, sinon la phrase est plus loin dans l’extrait.
- Ces chiffres portent sur la recherche, pas sur la justesse des réponses rédigées ensuite.
- Aucun autre logiciel n’a été mesuré.

Refaire la mesure : `python scripts/mesure-passages133.py --jeu 133 --moitie jugement --dossiers DOS-M03,DOS-M04 --ia qwen3:8b`

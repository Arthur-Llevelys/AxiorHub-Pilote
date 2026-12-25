# Recherche dans les longs documents : ce qui a été mesuré (5.6.134)

Mesures du 25 décembre 2026, sur les mêmes dossiers fictifs que la 5.6.133 : 25 longs documents, 102 questions en cinq langues. Poste : 62 Go de mémoire,
carte AMD 16 Go. Rien n’a quitté le poste.

## Ce qui change

La recherche rend jusqu’à quarante passages. Pour un travail complet, l’IA locale (`gemma4:26b` ici) les relit ensuite et met devant ceux qui répondent à la question.
Elle rend seulement des numéros : elle ne peut rien écrire ni inventer. Si elle ne répond pas, l’ordre de la recherche est gardé.

## Résultat sur les deux dossiers qui n’ont jamais servi au réglage (53 questions, jugées une seule fois)

| | 5.6.133 | 5.6.134 | Cible | |
|---|---:|---:|---:|---|
| Bon passage en premier | 17 (32 %) | **37 (70 %)** | non fixée | |
| Bon passage dans les 3 premiers | 26 (49 %) | **39 (74 %)** | 70 % | atteinte |
| Bon passage dans les 10 premiers | 30 (57 %) | **40 (75 %)** | 85 % | **non atteinte** |

Sur les 49 questions de réglage : 20 → 38 dans les trois premiers, 30 → 40 dans les dix premiers.

**Un passage sur quatre manque encore.** « Pas trouvé » ne veut jamais dire « absent du dossier ».

## Pourquoi 85 % n’est pas atteint

Pour 12 questions sur 53, le bon passage n’est pas parmi les quarante premiers : aucune relecture ne peut le retrouver. Lire 90 passages au lieu de 40 n’a gagné que
deux questions sur les 49 du réglage. Le progrès devra venir de la recherche elle-même, pas de la relecture.

## À savoir

- La relecture prend environ 11 secondes par question sur ce poste. Elle ne sert que pour les travaux complets, jamais en mode Rapide ni à la voix.
- Un passage bien classé peut reculer : c’est arrivé deux fois sur 53, du 2e rang au 3e et au 6e.
- Une seule série, écrite pour ces essais. Un vrai dossier n’a pas été mesuré. Une autre IA locale peut faire mieux ou moins bien.
- Ces chiffres portent sur la recherche, pas sur la justesse des réponses rédigées ensuite.

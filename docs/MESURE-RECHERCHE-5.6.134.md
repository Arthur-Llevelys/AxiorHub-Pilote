# Recherche dans les longs documents : ce qui a été mesuré (5.6.134)

Mesures des 25 et 26 décembre 2026, sur des dossiers entièrement fictifs. Poste : 62 Go de mémoire, carte AMD 16 Go. Rien n’a quitté le poste.

## Ce qui change

1. **Relecture** : pour un travail complet, l’IA locale (`gemma4:26b` ici) relit les quarante premiers passages et met devant ceux qui répondent à la question.
   Elle rend seulement des numéros : elle ne peut rien écrire ni inventer. Si elle ne répond pas, l’ordre de la recherche est gardé.
2. **Assemblage** : au-delà des dix premières places, les pièces courtes, plus nombreuses, repoussaient les passages des longues pièces trop loin pour être relus.
   Elles alternent désormais, sans qu’aucune ne soit retirée.

## Jugement de la version livrée, sur un corpus neuf, une seule fois

Quatre nouveaux dossiers fictifs et 86 questions, écrits après tous les réglages et jamais consultés avant. 60 questions attendent un passage, 20 en attendent
plusieurs, 6 n’ont pas de réponse. Avant : la 5.6.133 avec son modèle d’origine (`qwen3-embedding:0.6b`). Après : la 5.6.134 avec `bge-m3`, la liste des pièces
et la relecture par `gemma4:26b`. Rien n’a été réglé après la lecture du résultat.

| Un seul passage attendu (60 questions) | 5.6.133 | 5.6.134 | Cible | |
|---|---:|---:|---:|---|
| En premier | 16 (27 %) | **46 (77 %)** | non fixée | |
| Dans les 3 premiers | 23 (38 %) | **48 (80 %)** | 70 % | atteinte |
| Dans les 10 premiers | 35 (58 %) | **48 (80 %)** | 85 % | **non atteinte** |

| Plusieurs passages indispensables (20 questions) | 5.6.133 | 5.6.134 |
|---|---:|---:|
| Tous dans les 10 premiers | 1 | **9** |
| Passages retrouvés dans les 10 premiers, sur 57 | 23 | **38** |

Dans les trois premiers, 26 questions sont gagnées et 1 est perdue. Dans les dix premiers, 16 sont gagnées et 3 perdues.

| Bon passage dans les 10 premiers | 5.6.133 | 5.6.134 |
|---|---:|---:|
| Pièces courtes, sur 15 | 12 | **15** |
| Pièces longues, sur 45 | 23 | **33** |
| Pièces en langue étrangère, questions entièrement servies, sur 17 | 2 | **13** |

**Un passage sur cinq manque encore dans les dix premiers. Une question qui en demande plusieurs n’est complète qu’un peu moins d’une fois sur deux.** « Pas trouvé » ne veut
jamais dire « absent du dossier ».

- **La relecture ne perd rien** : les 48 passages qui lui parviennent finissent tous en tête. Les 12 autres n’étaient pas parmi les quarante relus : la perte vient de la recherche.
- **La durée est le prix à payer** : 45 secondes pour la liste des pièces et 55 secondes pour la relecture avec `gemma4:26b` (médianes, ce poste).
  La recherche seule prend 0,6 seconde.
- **Soixante questions restent un petit nombre** : le vrai taux se situe sans doute entre 68 % et 88 %.

## Premier jugement, avant le changement de modèle

Version intermédiaire : relecture et assemblage, avec l’ancien modèle d’empreintes. Quatre autres dossiers de cent pièces, 86 autres questions, jamais consultés avant. 60 questions attendent un passage, 20 en attendent plusieurs, 6 n’ont pas de réponse.

| Un seul passage attendu (60 questions) | 5.6.133 | 5.6.134 | Cible | |
|---|---:|---:|---:|---|
| En premier | 22 (37 %) | **38 (63 %)** | non fixée | |
| Dans les 3 premiers | 28 (47 %) | **39 (65 %)** | 70 % | **non atteinte** |
| Dans les 10 premiers | 38 (63 %) | **40 (67 %)** | 85 % | **non atteinte** |

| Plusieurs passages indispensables (20 questions) | 5.6.133 | 5.6.134 |
|---|---:|---:|
| Tous dans les 10 premiers | 5 | **7** |
| Passages retrouvés dans les 10 premiers, sur 59 | 26 | **35** |

Pour les pièces en langue étrangère, la recherche restait faible : 5 questions sur 13 entièrement servies par les dix premiers. Pièces courtes : 14 sur 15 ; longues : 26 sur 45.

**Pourquoi.** La relecture fait son travail : 40 des 43 passages qu’elle reçoit finissent dans les dix premiers. Mais pour 17 questions sur 60, le bon passage n’est pas parmi les
quarante relus. C’est ce constat qui a conduit au nouveau modèle d’empreintes et à la liste des pièces, jugés plus haut.

## Trois modèles d’empreintes comparés

Les empreintes servent à chercher par le sens. Mêmes questions, même code, un seul changement : le modèle. Les 80 questions du premier jugement ont servi à cette comparaison ;
elles ne peuvent donc plus servir à juger. Sans relecture par l’IA.

| | `qwen3-embedding:0.6b` (jusqu’ici) | `bge-m3` | `qwen3-embedding:4b` |
|---|---:|---:|---:|
| Bon passage dans les 3 premiers, sur 60 | 28 | 31 | 32 |
| Dans les 10 premiers | 38 | **41** | 38 |
| Dans les 40 premiers (ceux que l’IA relit) | 43 | **51** | 53 |
| Pièces étrangères, dans les 40 premiers, sur 13 | 5 | **11** | 11 |
| Passages indispensables dans les 40 premiers, sur 59 | 38 | 39 | 40 |
| Durée d’une recherche (médiane) | 0,3 s | 0,6 s | 1,0 s |
| Calcul de l’index (4 639 textes) | non relevé | 2 min 30 | 12 min |
| À télécharger | 0,6 Go | 1,2 Go | 2,5 Go |

**`bge-m3` est retenu** : presque aussi bon que le plus gros, cinq fois plus rapide à préparer. Il est proposé aux nouvelles installations. Un cabinet déjà installé garde
son modèle ; l’écran « Recherche dans les pièces » prépare le nouvel index à côté, permet de comparer, puis de choisir, et de revenir en arrière.

## Ce que chaque étape apporte

Mêmes 80 questions, `bge-m3`, relecture par `qwen3.5:9b`. Un seul changement par colonne. Ces questions servent au réglage : elles ne jugent pas.

| | Recherche seule | + relecture | + liste des pièces (retenu) | + trois tours |
|---|---:|---:|---:|---:|
| Bon passage en premier, sur 60 | 23 | 41 | **41** | 40 |
| Dans les 3 premiers | 31 | 42 | **44** | 45 |
| Dans les 10 premiers | 41 | 44 | **46** | 46 |
| Parmi tous les passages gardés | 51 | 51 | **53** | 53 |
| Questions complètes parmi les passages gardés, sur 20 | 6 | 6 | **9** | 9 |
| Passages indispensables gardés, sur 59 | 39 | 39 | **44** | 44 |

- **La liste des pièces est gardée** : l’IA locale lit les noms et l’objet des pièces, puis dit lesquelles ouvrir. Environ sept secondes avec `qwen3.5:9b`, 45 avec `gemma4:26b`.
- **Les tours suivants ne sont pas d’origine** : une question sur quatre environ en a demandé, sans gain net. Ils restent proposés dans « Équilibré » et « Haute fiabilité ».

## Un modèle spécialisé dans le classement : essayé, non retenu

`bge-reranker-v2-m3` (636 Mo, Apache 2.0) note chaque passage face à la question. Mêmes 80 questions de réglage, mêmes passages (recherche et liste des pièces).

| | Classement spécialisé, mêlé à la recherche | Relecture par l’IA (retenue) | Les deux à la suite |
|---|---:|---:|---:|
| Bon passage en premier, sur 60 | 27 | **41** | 41 |
| Dans les 3 premiers | 39 | **44** | 44 |
| Dans les 10 premiers | 46 | 45 | 44 |
| Questions complètes dans les 10 premiers, sur 20 | 4 | 4 | 7 |
| Passages indispensables dans les 10 premiers, sur 59 | 35 | 34 | 38 |

- **Avant l’IA**, il ne change rien quand un seul passage répond, et aide un peu quand il en faut plusieurs.
- **Pour une question courte**, que l’IA ne relit pas, il pourrait servir : bon passage dans les 3 premiers 38 fois au lieu de 31 (9 gagnées, 2 perdues).
- **Il n’est pas retenu ici** : Ollama ne sait pas le faire tourner. Il faudrait un second moteur, avec une carte graphique (deux secondes pour cent passages ; beaucoup plus sans elle).

## Lire en entier les longues pièces (28 décembre 2026)

Quand le bon passage manque, il est presque toujours au milieu d’une longue pièce déjà repérée, écrit avec d’autres mots que la question. AxiorHub ouvre donc jusqu’à
trois longues pièces et l’IA les lit d’un bout à l’autre. Elle ne rend que des numéros de passages, jamais de texte.

Mesure sur 60 questions neuves, posées une seule fois, dont 56 ont une réponse dans le dossier. Gemma 4 26B, carte de 16 Go.

| Tous les passages attendus sont dans les… | Sans lecture entière | Avec | Gagnées | Perdues |
|---|---:|---:|---:|---:|
| 3 premiers | 42 | **48** | 9 | 3 |
| 5 premiers | 42 | **52** | 10 | 0 |
| 10 premiers | 42 | **52** | 10 | 0 |

- **La règle écrite avant la mesure n’était pas remplie** : cinq questions gagnées au moins, deux perdues au plus, dans les trois premiers. Il y en a neuf gagnées et trois
  perdues. L’avocat a décidé de garder la fonction en connaissance de cause : dans les trois questions perdues, un passage glisse au quatrième rang et aucun ne disparaît.
- **Le prix : environ quatre minutes de plus par question.** Elle ne sert donc que pour les travaux complets et le mode « Haute fiabilité ».
- Sur les quatre questions sans réponse dans le dossier, une a reçu trois passages inutiles.

## Comparer la question à chaque mot : ColBERT (29 décembre 2026)

ColBERT compare la question à chaque mot des pièces et propose dix passages de plus à l’IA qui relit. Jugement sur 60 autres questions neuves, posées une seule fois, dont 54 ont
une réponse. Quatre manières de chercher, dans la même passe. Gemma 4 26B, carte de 16 Go.

| Tous les passages attendus sont dans les… | Relecture seule | Relecture et ColBERT | Lecture entière | Lecture entière et ColBERT |
|---|---:|---:|---:|---:|
| 3 premiers | 37 | 39 | **49** | 46 |
| 5 premiers | 37 | **42** | **50** | 49 |
| 10 premiers | 38 | 42 | **50** | 50 |

La règle, écrite avant la mesure, porte sur les cinq premiers passages :

- **Sans lecture entière (mode « Équilibré ») : règle remplie, ColBERT est gardé.** Il fallait trois questions de plus et une perdue au plus : cinq gagnées, aucune perdue. Dans les
  trois premiers, le gain est plus faible : cinq gagnées, trois perdues.
- **Avec lecture entière (travaux complets, mode « Haute fiabilité ») : règle non remplie, ColBERT est coupé.** Il fallait deux questions de plus : aucune gagnée, une perdue.
- Le mode « Équilibré » du logiciel ne lit pas la liste des pièces, alors que cette mesure la lisait dans les quatre cas. Son résultat exact peut donc différer un peu.
- **La lecture entière est confirmée** sur ces questions qu’elle n’avait jamais vues : treize gagnées et une perdue dans les trois premiers, treize gagnées et aucune perdue dans les
  cinq premiers. Cette fois, la règle qu’elle avait manquée la veille est remplie.

## Sur l’ancien corpus (53 questions, déjà utilisées : elles ne prouvent plus rien)

| | 5.6.133 | Relecture seule | Relecture et assemblage |
|---|---:|---:|---:|
| Dans les 3 premiers | 26 | 39 | 41 |
| Dans les 10 premiers | 30 | 40 | 42 |

Essayé puis retiré, faute de gain : traduire la question dans la langue des pièces étrangères.

## À savoir

- La liste des pièces et la relecture ne servent que pour les travaux complets,
  jamais en mode Rapide ni à la voix.
- Un vrai dossier n’a pas été mesuré. Une autre IA locale peut faire mieux ou moins bien.
- Ces chiffres portent sur la recherche, pas sur la justesse des réponses rédigées ensuite.
- Refaire la mesure : `python scripts/mesure-recherche134.py --jeu 134b` (jugement) ou `--jeu 134` (réglage).

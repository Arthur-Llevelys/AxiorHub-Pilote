# Mon IA entraînée sur mes données (5.6.131)

*Paramètres › Mon IA entraînée sur mes données* (administrateur) entraîne une petite IA locale sur les dossiers du cabinet : parties,
faits, décisions, écrits relus, courriels envoyés. Elle apprend le fond des dossiers et la manière d'écrire, avec les **vraies données** :
noms, coordonnées et faits ne sont pas masqués. **Cette IA reste au cabinet : ne la donnez pas, ne la publiez pas.**

**Fonction expérimentale.** Une IA entraînée peut se tromper de fait, ou répondre à côté sur un dossier qu'elle n'a pas appris. Le dossier
ouvert dans AxiorHub reste la seule référence pour un nom, une date, un montant ou un délai.

## Pour l'avocat : cinq étapes

1. **Préparer mon ordinateur** : AxiorHub vérifie la carte graphique, installe le nécessaire et fait un essai avec des exemples fictifs.
   Il faut une carte NVIDIA ou AMD récente d'au moins 8 Go (12 Go conseillés), 32 Go de mémoire vive et environ 60 Go libres sur le disque. Entraîner demande plus de mémoire
   que d'utiliser une IA : AxiorHub choisit donc un petit modèle.
2. **Choisir les dossiers** : vingt au plus par entraînement.
3. **Relire ce qui sera appris**, écrit par écrit. Décochez un groupe, ou ouvrez « Relire et écarter des passages ». Un passage écarté disparaît
   aussi des listes et des résumés. Une partie des écrits est réservée à la comparaison : l'IA ne les apprend pas.
4. **Entraîner**, cette nuit ou maintenant. La préparation pour Ollama s'enchaîne seule.
5. **Essayer** : comparez une réponse à un texte de référence réservé, confirmez votre vérification, puis utilisez l'IA dans AxiorHub ; un clic suffit pour revenir à l'IA d'avant. L'import n'est permis que dans un Ollama
   situé sur cet ordinateur ou sur le réseau du cabinet. L'IA s'ouvre aussi dans Ollama (version 0.30 ou
   plus récente) ou, en téléchargeant son fichier, dans Unsloth Studio.

### Ce qui est appris, ce qui reste dehors

Chaque fait devient une question courte, posée de plusieurs façons ; la réponse nomme le dossier et le résume. Des dossiers inventés
apprennent à l'IA à dire « Je n'ai pas appris ce dossier ». Des exercices fictifs (courriel, résumé, chronologie, paragraphe de conclusions)
lui apprennent à n'écrire qu'avec les éléments fournis.

Seuls les courriels **envoyés** par le compte du cabinet sont repris, sans texte cité ni signature. Restent toujours dehors : les courriels
reçus, les échanges entre avocats, les destinataires au rôle inconnu ou mélangé, les dossiers réservés ou exclus, les courriels oubliés ou
écartés, et tous les courriels si la mémoire des envois est désactivée.

### Pour qu'elle n'invente pas

- **Température zéro** partout : la même question donne la même réponse. Cela rend l'IA stable, pas exacte.
- **Dans l'assistant d'AxiorHub**, une question sur une personne ou une société absente de vos dossiers et des pièces lues reçoit « Je ne
  trouve pas… » : l'IA n'est pas interrogée. Les dates et montants absents des pièces lues sont signalés sous la réponse.
- **Le droit** vient de vos connexions juridiques : un article ou une décision nommés sont lus à Légifrance ou Judilibre avant la réponse.
- **Les faits** viennent du dossier : ouvrez-le, ou utilisez « Vérifier dans les pièces ». Légifrance ne connaît pas vos dossiers.
- Ces protections n'existent **pas** dans Ollama ni dans Unsloth Studio, où l'IA répond seule.

### Trois outils voisins

- **Vérifier dans les pièces** : au plus six extraits exacts d'un seul dossier, avec un lien vers la pièce. AxiorHub signale les dates et les
  montants différents, et dit quand rien n'est assez précis. Aucune IA n'est interrogée. La recherche porte sur la dernière version indexée.
- **Apprendre mon style** : un entraînement à part, avec vos règles et vos trames seulement, noms masqués, sans dossier. Il faut au moins dix
  exemples relus, plus un réservé.
- **Pénal sensible** : une IA locale de votre choix lit un seul extrait. Elle n'apprend rien et ne remplace pas votre IA habituelle.

### Conservation

Les exemples et l'IA entraînée contiennent des données de clients. Ils sont gardés sur la machine jusqu'à « Effacer cette IA ». Une
IA déjà importée dans Ollama et un fichier déjà téléchargé s'effacent à part. Les sauvegardes contiennent les exemples et l'apprentissage,
pas le modèle de base ni les fichiers de travail. Une IA ne « désapprend » pas un dossier : pour en retirer un, effacez la version et
entraînez-en une nouvelle sans lui.

### Essai réel du 23 décembre 2026 (5.6.131)

Une carte AMD de 16 Go, Qwen3.5 4B, douze dossiers **fictifs**, 792 exemples, deux passages, 7 min 45 s d'entraînement.

**Avec la fiche du dossier** (l'usage normal dans AxiorHub) : AxiorHub joint à la question les parties, les faits validés et les décisions
enregistrés pour le dossier ouvert ou nommé. L'IA répond d'après cette fiche.

| Mesure | IA entraînée, mêmes consignes, sans les nouveaux exercices | IA d'origine, sans entraînement | IA entraînée, 5.6.131 |
| --- | --- | --- | --- |
| Réponses justes et directes | 52 sur 60 | 53 sur 60 | 55 sur 60 |
| Questions neuves, écrites avant l'entraînement | non mesuré | 19 sur 24 | 21 sur 24 |
| « La fiche ne l'indique pas » quand c'est vrai | 18 sur 24 (autres questions) | 24 sur 24 | 24 sur 24 |

La fiche fait l'essentiel : sans elle, la même IA inventait une adresse ou une date d'audience. L'entraînement apporte surtout la compréhension
des questions indirectes (« son bailleur », « qui l'a licencié ») et votre manière d'écrire. Les réponses fausses restantes sont vraies mais à
côté de la question. L'écart avec l'IA d'origine est petit et la mesure courte : ne le lisez pas comme une garantie.

**Dans l'assistant d'AxiorHub lui-même** (fichier converti par AxiorHub, servi par llama.cpp) : 54 réponses justes sur 60, 18 sur 24 aux
questions neuves, environ 2 secondes par réponse. Sur quinze questions sans réponse dans la fiche et deux noms inconnus, aucune adresse, date
ou personne inventée ; quatre fois, l'aveu est dans les limites sous la réponse et non dans la réponse.

**De mémoire, sans fiche** (dans Ollama ou Unsloth Studio) : la bonne valeur figure 57 fois sur 60 dans la réponse, presque toujours au milieu
d'un résumé du dossier, mais l'IA invente souvent ce qu'elle n'a pas appris. N'utilisez pas l'IA seule pour un fait.

Une fiche vide ne sert à rien : validez les faits et renseignez les parties dans vos dossiers. C'est ce qui améliore le plus les réponses.

**La chaîne entière par AxiorHub lui-même** (détection de la carte, préparation, un petit entraînement, conversion) : réussie en 6 min 30 s sur
cette carte. Un premier passage avait échoué parce que la lecture de l'avancement bloquait son écriture ; c'est corrigé. Fermez les autres
logiciels lourds pendant l'entraînement : il faut environ 20 Go de mémoire vive libre.

Relisez donc tout texte rédigé par cette IA, et comparez avec votre IA habituelle. Pas encore essayé : l'installation complète par le bouton
sur un ordinateur neuf, une carte NVIDIA, une carte de 8 Go, de vrais dossiers plus longs, l'import dans Ollama 0.30 ou plus récent (la version
0.22 importe le fichier mais ne sait pas le lancer), la lecture à Légifrance et Judilibre avec un compte réel (essayée en simulation).

## Réglages avancés et serveur

La page détaillée (derrière « Réglages avancés ») sert à choisir le modèle, les sources et les exemples un par un, à masquer les noms si vous
le souhaitez, à exporter pour Unsloth Studio et à répartir le calcul. Sur un serveur, tout calcul est fermé par défaut ; les variables se
règlent dans l'environnement du service web **et** du travailleur 1.

| Variable | Rôle |
| --- | --- |
| `AXH_TRAIN_PYTHON` | Python séparé contenant PyTorch, Transformers, PEFT et Unsloth ou DeepSpeed |
| `AXH_MODELS` | Dossier des modèles de base complets, en lecture seule |
| `AXH_TRAIN_QUALIFIED` | Modèles autorisés au calcul immédiat, sur une carte |
| `AXH_SPLIT_QUALIFIED` | Configurations autorisées au calcul programmé |
| `AXH_LLAMA_CPP`, `AXH_OLLAMA` | Outils de conversion et d'import |
| `AXH_GGUF_QUALIFIED` | Modèles dont la conversion pour Ollama a été vérifiée |
| `AXH_HARDWARE_REVISION` | Repère technique, à changer après toute modification de la machine ou des pilotes |
| `AXH_ZERO3_PROFILES` | Profils hybrides (carte et mémoire vive) autorisés à l'essai fictif, sous Linux |
| `AXH_ZERO3_RELEASE` | Profils hybrides ouverts après une recette humaine réussie |
| `AXH_NVME_READY` | `1` seulement si le volume de travail est un NVMe privé et protégé |

Recette, sur une installation vide :

1. préparer le Python séparé et une petite base ; ne renseigner que cette combinaison ;
2. « Tester les capacités de mon ordinateur », puis entraîner un jeu entièrement fictif ;
3. recharger l'adaptateur et lire plusieurs réponses ; essayer l'arrêt, une pause de l'IA, une fin de créneau et un redémarrage ;
4. profil hybride : « Tester avec des exemples fictifs », puis seulement ensuite `AXH_ZERO3_RELEASE`. L'essai réussi vaut sept jours, sur
   cette machine ;
5. inscrire la conversion Ollama après avoir comparé ses réponses à celles de l'adaptateur (Ollama 0.30 ou plus récent pour Qwen3.5).

Un calcul coupé brutalement est repéré après cinq minutes de silence : son verrou est levé et la version est marquée en échec. Rien ne
reprend seul. Un entraînement programmé s'exécute une seule fois, dans le créneau choisi, au fuseau du cabinet.

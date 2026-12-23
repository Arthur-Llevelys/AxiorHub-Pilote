# Mon IA entraînée sur mes données (5.6.130)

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
3. **Relire ce qui sera appris**, écrit par écrit. Décochez ce que l'IA ne doit pas apprendre.
4. **Entraîner**, cette nuit ou maintenant. La préparation pour Ollama s'enchaîne seule.
5. **Essayer**, puis utiliser dans AxiorHub ; un clic suffit pour revenir à l'IA d'avant. L'import n'est permis que dans un Ollama
   situé sur cet ordinateur ou sur le réseau du cabinet. L'IA s'ouvre aussi dans Ollama (version 0.30 ou
   plus récente) ou, en téléchargeant son fichier, dans Unsloth Studio.

### Ce qui est appris, ce qui reste dehors

Chaque fait devient une question courte, posée de plusieurs façons ; la réponse nomme le dossier et le résume. Des dossiers inventés
apprennent à l'IA à dire « Je n'ai pas appris ce dossier ». Des exercices fictifs (courriel, résumé, chronologie, paragraphe de conclusions)
lui apprennent à n'écrire qu'avec les éléments fournis.

Seuls les courriels **envoyés** par le compte du cabinet sont repris, sans texte cité ni signature. Restent toujours dehors : les courriels
reçus, les échanges entre avocats, les destinataires au rôle inconnu ou mélangé, les dossiers réservés ou exclus, les courriels oubliés ou
écartés, et tous les courriels si la mémoire des envois est désactivée.

### Conservation

Les exemples et l'IA entraînée contiennent des données de clients. Ils sont gardés sur la machine jusqu'à « Effacer cette IA ». Une
IA déjà importée dans Ollama et un fichier déjà téléchargé s'effacent à part. Les sauvegardes contiennent les exemples et l'apprentissage,
pas le modèle de base ni les fichiers de travail. Une IA ne « désapprend » pas un dossier : pour en retirer un, effacez la version et
entraînez-en une nouvelle sans lui.

### Essai réel du 23 décembre 2026

Une carte AMD de 16 Go, Qwen3.5 4B, douze dossiers **fictifs**, 656 exemples, deux passages :

| Mesure | Résultat |
| --- | --- |
| Durée de l'entraînement, puis de la conversion | 6 min 40 s, puis environ 2 min |
| Mémoire de la carte utilisée au plus | 10,6 Go |
| Mémoire vive utilisée au plus pendant la conversion | 16 Go |
| Questions sur les dossiers appris, formulées autrement que les exemples | 54 bonnes réponses sur 60, 3 refus à tort, un mélange entre deux dossiers |
| Questions sur des dossiers jamais appris | 8 refus corrects sur 10 ; **2 réponses inventées** |
| Tâches courantes sur un dossier neuf, avec le fichier converti | 6 réussies sur 8 ; **un détail d'un autre dossier glissé dans un paragraphe**, une lettre sans le nom des parties |

Le parcours complet (préparation, un dossier fictif, entraînement, conversion) a aussi été exécuté par AxiorHub lui-même sur cette machine.
Un premier passage s'est interrompu pendant qu'un autre travail lourd occupait l'ordinateur, le suivant est allé au bout. Un manque de mémoire provoqué
exprès arrête le calcul au même moment ; c'est la cause probable. Fermez donc les autres logiciels pendant l'entraînement.

Relisez donc tout texte rédigé par cette IA, et comparez avec votre IA habituelle. L'écran d'essai d'AxiorHub avertit quand la question ne nomme aucun dossier appris ; Ollama et Unsloth Studio n'avertissent pas. Pas encore
essayé : l'installation complète par le bouton sur un ordinateur neuf, une carte NVIDIA, une carte de 8 Go, de vrais dossiers plus longs,
l'import dans Ollama 0.30 ou plus récent (la version 0.22 importe le fichier mais ne sait pas le lancer).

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

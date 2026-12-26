# Nouveautés de la 5.6.134

Une version consacrée au raisonnement juridique et à la conduite des dossiers. Rien n'est jamais envoyé, déposé, signé ni payé sans vous, sauf le message
d'absence et les publications que vous avez validées.

## Un travail mieux contrôlé

- **Quatre modes** dans Paramètres › IA : Automatique (par défaut), Rapide, Équilibré, Haute fiabilité. Le temps prévu est annoncé avant de commencer.
- **Chaque point attendu est contrôlé avec sa preuve** : présent, incomplet, absent, faux… L'IA doit citer le passage exact d'une pièce ; sinon le point reste « à vérifier ».
- **Le programme vérifie ce qui se compte** : durées, délais, jours de la semaine, additions, totaux des tableaux.
- **Vos réserves et vos secrets** : une condition perdue en route, ou une note confidentielle reprise dans une lettre à un tiers, vous est signalée.
- **« Contrôlé » n'est plus écrit à la légère** : le document dit qui l'a relu, une autre IA ou la même. S'il manque quelque chose, il dit quoi. Il reste toujours modifiable.
- **En option, une seconde IA locale relit la première.** C'est plus long, car le serveur change de modèle.

## Le droit, lu à la source

- Pour une question de droit ou un acte, AxiorHub relève les dates du dossier, interroge vos bases autorisées, lit les textes en entier et cherche aussi une décision contraire.
- Un texte qui n'était pas en vigueur à la date utile est écarté. « Non trouvé dans les bases interrogées » ne veut jamais dire « inexistant ».
- Chaque connecteur montre son vrai niveau : connecté, opérationnel ou exploité par votre IA. Une clé expirée ou des crédits épuisés sont signalés en clair.
- Les questions partent sans les noms des pièces. Rien ne part si votre politique des données le refuse.

## Le bon passage

Pour un travail complet, l'IA locale relit les passages trouvés et met devant ceux qui répondent vraiment. Sur 60 questions fictives écrites après les réglages et posées une seule fois :

| | 5.6.133 | 5.6.134 |
|---|---:|---:|
| Bon passage en premier | 27 % | 77 % |
| Bon passage dans les trois premiers | 38 % | 80 % |
| Bon passage dans les dix premiers | 58 % | 80 % |

**Un passage sur cinq manque encore, et davantage quand la réponse est répartie dans plusieurs pièces.** « Pas trouvé » ne veut jamais dire « absent du dossier ». Pour un travail complet, comptez jusqu'à deux minutes de plus par question avec Gemma 4 26B sur une carte de 16 Go ; moins avec un modèle plus petit.

### Le moteur de recherche : AxiorHub Legal Retrieval Engine (ALRE)

- **Un meilleur modèle de recherche, BGE-M3** (1,2 Go), proposé aux nouvelles installations. Il retrouve bien mieux les pièces en langue étrangère.
- **Un écran, trois volets** : Paramètres › IA › Intelligence juridique › « Recherche dans les pièces (ALRE) ». Configuration, Index, Diagnostics.
- **Quatre modes** : Automatique, Rapide, Équilibré, Haute fiabilité. « Automatique » est choisi d’origine : vous n’avez rien à régler. Les paramètres avancés sont repliés.
- **L’IA qui relit se choisit**, parmi vos modèles locaux. Une IA externe ne relit jamais les passages.
- **Laboratoire de recherche** : essayez une question sur un dossier, sans rédaction. L’écran montre les passages, leur rang avant et après relecture, les recherches ajoutées,
  le temps passé et ce qui manque peut-être. Indiquez une pièce attendue : il dit où elle s’est perdue.
- **Sources juridiques** : un tableau montre, pour chacune, la connexion, la recherche, la source vérifiée et l’usage par l’IA. Un bouton les essaie toutes.
- **Changer sans risque** : dans le volet « Index », le nouvel index est préparé à côté. Vous comparez les deux
  sur une question, vous choisissez, vous pouvez revenir. Rien n’est effacé ; vos pièces ne sont jamais modifiées.
- **L’index se refait** d’un bouton, toujours depuis vos pièces.
- **L’IA lit d’abord la liste des pièces** et dit lesquelles ouvrir : la règle, l’exception, l’avenant, la preuve.
- **Plusieurs tours**, dans les modes « Équilibré » et « Haute fiabilité » : l’IA dit ce qui manque, AxiorHub le cherche, trois tours au plus. De même dans vos bases juridiques, sans nom
  de client. Dans nos mesures sur les pièces, ces tours changent peu le résultat : « Automatique » n’en fait donc qu’un. L’effet dans les bases juridiques n’a pas été mesuré.

## Conduite des dossiers

Nouvel écran « Conduite des dossiers », essayé de bout en bout sur l’impayé commercial en droit français.

- **Un plan par dossier** : étapes, branches, responsable, dates avec leur origine. Vous ajoutez, déplacez, confiez ou suspendez une étape.
- **AxiorHub prépare, vous décidez** : inventaire des pièces, compte de la créance, mise en demeure, choix de la voie, acte, suivi du paiement, clôture. Chaque projet
  attend dans une seule file « À décider » : valider, corriger ou refuser.
- **Un montant lu dans une pièce est seulement proposé.** Il entre dans le compte après votre confirmation.
- **Une nouvelle pièce** ne rouvre que les étapes qu’elle concerne. Un arrêt est expliqué, puis le travail reprend, même après un redémarrage.
- **Valider n’envoie et ne dépose rien.**
- Les nouveaux impayés commerciaux français sont préparés automatiquement. Ailleurs, AxiorHub observe et propose.

**Où est rangée la conduite ?** Dans PostgreSQL, conseillé pour les nouvelles installations, ou dans la base intégrée, en un clic. Un cabinet déjà installé garde
sa base ; il change seulement s’il le décide, après une copie de sécurité, et peut revenir en arrière. Vos dossiers, documents et courriels ne changent pas de base.

## Produire et pays

- **Sept cartes de plus dans Produire** : divorce, pension alimentaire, protection d’un majeur, succession, exécution mobilière, exécution immobilière, affaire pénale.
- Elles suivent le droit du dossier : France, Québec et les huit autres droits étrangers déjà ouverts. Sans contenu fiable pour un droit, la carte le dit et ne rédige rien.
- Les pièces à réunir, les délais et les points à vérifier s’affichent à l’écran, jamais dans le document.
- Les contenus étrangers ont leurs sources, mais n’ont pas été relus par un avocat du pays.

## Quelle IA locale choisir ?

[MESURE : tableau des modèles, avec les erreurs graves]

## Ce qui n'est pas dans cette version

- La conduite de bout en bout n’est essayée que pour l’impayé commercial français, sur des dossiers fictifs.
- La recherche peut encore manquer un passage utile : relisez les pièces décisives.
- Les questions posées par les cartes des droits étrangers restent en français.
- Rien n’est déposé au greffe ni sur RPVA.

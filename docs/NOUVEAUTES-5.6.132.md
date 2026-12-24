# Nouveautés de la 5.6.132

La recherche retrouve mieux vos pièces, les fiches se préparent seules, la configuration tient en six étapes et huit pays s'ouvrent. Rien
n'est jamais envoyé, déposé, signé ni payé sans vous, sauf le message d'absence et les publications que vous avez validées une à une.

## Recherche dans les pièces

- **Recherche par le sens** : une question posée avec d'autres mots que ceux de la pièce la retrouve plus souvent. Tout se passe sur votre
  ordinateur ou votre serveur, avec un petit modèle de 0,6 Go (`qwen3-embedding:0.6b`).
- **À faire une fois** : si ce modèle manque, l'étape « Intelligence artificielle » vous le dit. Ouvrez alors « Configurer l'IA locale » pour
  le télécharger. Sans lui, la recherche se fait par les mots seuls. Vos pièces déjà lues sont reprises en arrière-plan.
- **Question reformulée** : une IA locale propose d'autres façons de poser la question. Compter quelques secondes ; sur un ordinateur trop lent,
  AxiorHub s'en passe de lui-même.
- **Longs documents** : conclusions et expertises sont lues en entier et découpées selon leur plan ; la page est gardée.
- **Références de factures** : un numéro demandé n'est plus confondu avec un numéro voisin.

Mesure sur des dossiers fictifs volontairement difficiles (900 pièces, 71 questions gardées à part pour ce contrôle) :

| Le bon document est parmi les cinq premiers | Mots seuls | Mots et sens | Mots, sens et question reformulée |
|---|---|---|---|
| Ensemble | 48 % | 70 % | 73 % |
| Question posée avec d'autres mots | 12 % | 48 % | 52 % |
| Pièce scannée | 40 % | 90 % | 100 % |
| Long document | 87 % | 80 % | 80 % |

La 5.6.131 était à 44 % sur ce même jeu. **La recherche se trompe donc encore** : ouvrez la pièce avant de vous y fier. Dans un long document, le
bon passage n'est proposé qu'une fois sur quatre ou cinq, même quand le bon document l'est.

## Fiches des dossiers

- L'IA locale lit les nouvelles pièces en arrière-plan et propose parties, faits, dates et demandes, chacun avec son extrait. Avec une IA
  extérieure, cette lecture ne part que sur votre demande.
- Les lignes simples se valident ensemble, après lecture des extraits. Se valident une par une : ce qui peut faire courir un délai, ce qu'affirme
  l'adversaire, ce qui contredit une autre pièce, un scan mal lu.
- Une validation groupée peut être annulée. La lecture automatique se suspend en un clic.

## Configuration en six étapes

- Cabinet, dossiers, messagerie, IA, automatismes, droit : chaque étape montre ce qui a été constaté et quand, puis le geste suivant.
- Tout le reste est rangé sous « Réglages avancés ».

## Huit pays ouverts

- Belgique, Suisse, Allemagne, Espagne, Finlande, Angleterre et pays de Galles, Ontario et Canada fédéral : modèles, taxes, mentions et 68 règles
  de délai, avec le texte, la source et la date de lecture.
- **À vérifier** : aucune de ces règles n'a été relue par un avocat du pays. 26 ont été lues dans une copie du texte, et non sur le site officiel ;
  l'écran le dit. Ces mentions ne bloquent rien.
- Le calcul montre ses étapes : jour de départ, durée, suspension, jours fériés, report. Le calendrier espagnol s'arrête à fin 2027.
- Vous pouvez garder un calcul dans un dossier. Avant de corriger une règle, l'écran montre les dossiers touchés ; rien ne change tout seul.

## Préparer le procès pénal

- Un atelier rassemble pièces, faits à prouver et questions pour l'audience, sur votre demande.

## Appels

- **Panne réparée** : un appel dicté sans heure et envoyé deux fois (connexion lente) affichait une erreur. Il est maintenant reconnu et gardé une seule fois.

## Bilan de la semaine

- Une routine facultative résume le travail fait, ce qui attend et ce que vous avez corrigé.

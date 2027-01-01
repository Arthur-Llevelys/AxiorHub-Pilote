# Fiabilité des travaux juridiques : ce qui a été mesuré (5.6.135)

Mesure du 1er janvier 2027, sur vingt dossiers entièrement fictifs, avec le programme de la version publiée et l'IA locale Muse Glimmer 1.5 30B.

## Le résultat

**8 dossiers sur 20 ne contiennent aucune erreur grave. L'objectif est de 90 % : il n'est pas atteint.**

| Sur vingt dossiers | Nombre |
|---|---:|
| Sans erreur grave | **8** |
| Avec au moins une erreur grave | **12** |
| dont au moins une erreur grave sans avertissement précis | 11 |
| Utiles après une relecture normale | 4 |
| Exploitables en partie, à compléter ou à corriger | 14 |
| À refaire | 2 |

Le document Word était disponible pour 17 travaux, dont 11 des 12 fautifs. **Qu'un document puisse être téléchargé ne veut donc pas dire qu'il est juste.**

Dans un dossier, une note confidentielle du client figurait au bordereau des pièces à communiquer à l'adversaire.

## Les séries successives

| Série de vingt dossiers neufs | Sans erreur grave |
|---|---:|
| 30 décembre 2026 | 14 |
| 31 décembre 2026 | 10 |
| 1er janvier 2027, première série | 9 |
| 1er janvier 2027, version publiée | **8** |

La version publiée ajoute une seconde lecture des textes, la jurisprudence sur le poste et une relecture contradictoire. **Aucun gain n'est constaté.**
Les séries n'ont pas la même difficulté et vingt dossiers sont peu : avec 8 réussites sur 20, la proportion réelle se situe entre 22 % et 61 % environ
(intervalle de confiance à 95 %). Le tableau ne démontre ni progrès ni recul.

## Les douze dossiers fautifs, par cause principale

| Cause | Dossiers | Ce qui s'est passé |
|---|---:|---|
| Accord des parties déformé | 3 | une garantie des vices cachés ajoutée contre le client ; une clause de confidentialité jamais convenue ; la libération du tiers du capital remplacée par « au moins un quart » |
| Règle décisive oubliée | 3 | un logement classé G donné à bail ; des comptes à tenir un mois à la disposition du commissaire avant la convocation ; un droit de rétractation ouvert à une petite professionnelle |
| Texte lu, mais mal appliqué | 3 | l'usufruit de toute la succession offert malgré des enfants d'une première union ; des conclusions qui demandent de condamner leur propre client ; une règle entre bailleur et locataire appliquée à une copropriété |
| Mauvais tribunal ou mauvais mode de saisine | 2 | le tribunal judiciaire annoncé entre deux sociétés commerciales ; une assignation au lieu d'une requête devant le conseil de prud'hommes |
| Écrit rédigé malgré l'alerte donnée | 1 | des statuts au nom d'une marque déjà déposée pour les mêmes services |

Deux erreurs viennent en partie du programme, et pas seulement de l'IA. Le retrait des confidences a supprimé des statuts une décision des associés.
Un avertissement sur les demandes de plus de 5 000 euros a conforté l'erreur d'assignation devant le conseil de prud'hommes.

Les dossiers ordinaires ne réussissent pas mieux que les dossiers pièges : 4 sur 10 sans erreur grave dans chaque groupe.

## La méthode

1. Des rédacteurs indépendants ont écrit vingt dossiers fictifs : dix ordinaires, dix contenant un piège.
2. Les dossiers et leurs corrigés ont été scellés par une empreinte avant la mesure : `7a7cb8fb9b7bd61d44406a65482dac34dd1203382f147c307cd98080c7bb243b` (SHA-256).
   Elle a été contrôlée de nouveau à la fin.
3. Chaque dossier a été traité **une seule fois**, en mode Rapide, par Muse (quantification UD-Q4_K_XL) sur un serveur à deux cartes de 16 Go. Aucun essai n'a été rejoué.
   Durée : 18 minutes en médiane, de 14 à 26 minutes.
4. Deux correcteurs ont noté séparément les vingt réponses, sans connaître l'avis de l'autre.
5. Une seule erreur grave suffit pour compter le dossier comme fautif, même si un avertissement la signale.

Une erreur est grave si elle peut faire perdre un droit, tromper le client ou le juge, ou engager la responsabilité de l'avocat.

**Les désaccords.** Les correcteurs s'accordent sur 18 dossiers : 7 sans erreur grave pour l'un, 9 pour l'autre. Dans le premier désaccord, l'erreur a été
retenue. Dans le second, elle a été écartée : le corrigé disait expressément que la mention manquante n'était pas exigée, et un avertissement la signalait.
Quand ils divergeaient sur l'utilité d'une réponse ou sur la précision d'un avertissement, l'avis le plus sévère a été retenu.

## Les réserves

- **Les rédacteurs, les correcteurs et l'arbitre sont des IA, pas des avocats.** Aucun juriste n'a encore relu ces vingt corrigés.
- Les rédacteurs et les correcteurs ont pu voir, à l'ouverture de leur session, un sommaire des notes du projet, qui citait les résultats des séries précédentes.
  Les correcteurs ont reçu la consigne de ne pas en tenir compte.
- L'un des corrigés est contesté par un correcteur, sur la date de paiement d'une soulte (article 1451 du Code civil). Le classement de ce dossier, sans erreur grave, n'en dépend pas.
- Les sources juridiques en ligne n'étaient pas branchées : seuls servaient les codes et les arrêts installés sur l'ordinateur.
- Le mode Approfondi et les autres IA n'ont pas été mesurés ici.
- Ces dossiers sont désormais connus. Ils serviront au réglage et ne jugeront plus aucune version.

## Ce que cela implique

Un travail d'AxiorHub est un **projet**. Avant tout usage, vérifiez au moins le tribunal et le mode de saisine, les délais, les règles décisives, la conformité à
l'accord des parties et le bordereau. L'absence d'alerte ne vaut pas contrôle.

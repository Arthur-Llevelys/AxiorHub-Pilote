# Nouveautés de la 5.6.122

Cette version rend AxiorHub plus simple à adopter : il démarre sur le poste avec un socle prêt à l'emploi. Elle permet de rédiger à
deux dans Word et met les modèles d'actes du cabinet au cœur de la rédaction. Elle contrôle tout ce qui quitte le cabinet et relit vos
documents comme le ferait le confrère adverse. Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client
`DURAND`, adversaire `MARTIN`, sociétés `KERVILAC` et `ZORVAL`).

## Le poste d'abord

AxiorHub s'installe et sert d'abord sur le poste de l'avocat : un **socle** de fonctions est activé par défaut, le reste s'ajoute au
choix. Les garanties (ce qui reste sur la machine, ce qui part, ce que vous décidez) sont écrites. L'**accès à distance** passe par
Tailscale ou Headscale ; le téléphone se relie au poste. Le **complément Outlook** et les compléments Office passent par le réseau
privé du poste.

## Paramètres rangés par besoin

Paramètres est rangé par besoin, avec une phrase d'aide sous chaque réglage et une recherche dans tous les réglages. La rubrique
**Droit applicable et packs** permet de désactiver un pack ; les outils se règlent selon le droit choisi. Aujourd'hui est la page
d'accueil par défaut.

## Rédiger à deux dans Word

Donnez une instruction libre dans l'éditeur ou dans Word. La **vue scindée** montre vos instructions à gauche et le document à
droite, sans serveur de documents. Les modifications sont écrites dans le fichier comme des révisions Word, et la nouvelle version se
range à côté de l'original. Les contrôles sont datés et sourcés ; les clauses du cabinet sont proposées en premier.

## Les modèles d'actes du cabinet

Vos modèles deviennent des formulaires : AxiorHub pose les questions et génère l'acte à la demande. Les modèles du cabinet ont leur
dossier par défaut et sont anonymisés avant tout partage. Le pack **Modèles fournis avec AxiorHub** apporte 56 modèles anonymisés,
validés par leur auteur.

## Vérifier avant de remettre

- **Relire comme le confrère adverse** : sur chaque document Word, les points qu'un adversaire attaquerait, chacun étayé.
- **Reprise après une nouvelle pièce** : quand une pièce arrive, AxiorHub dit ce qu'elle change dans le projet en cours ; vous
  décidez passage par passage.
- **Vérifier avant remise** : un contrôle final avant que quoi que ce soit ne quitte le cabinet (portail, partage, espace client,
  prestataire, signature).
- **Recommandation stratégique** : au plus trois décisions, et ce qui ferait changer d'avis.
- **Raisonnement juridique** : une jurisprudence citée à contresens est signalée.
- **Travail à reprendre** en tête d'Aujourd'hui ; **mémoire des négociations** (un refus qui réapparaît est signalé) ; **suivi
  après signature ou jugement**.

## Conduite vérifiée d'un travail

Pour une négociation, AxiorHub conduit quatre étapes : un contrôle par le code, une analyse des clauses reformulées, une relecture
contradictoire et une recommandation. Par exemple, une clause refusée qui revient sous d'autres mots est retrouvée. Il conduit aussi la
reprise après une nouvelle pièce. Avant d'être montrée, chaque proposition de l'IA est vérifiée par le code :
- la citation doit être exacte ;
- les montants doivent figurer dans les sources ;
- les limites du cabinet doivent être respectées.

Le moteur est interne par défaut. DeepSeek Harness est proposé en préversion : il ne fonctionne qu'en local, sans outils, et c'est
l'administrateur qui l'installe.

## Assistant, voix et moteur local

- « Inscris dans mon agenda … » inscrit vraiment l'événement, même avec un petit modèle local. L'assistant est plus léger et plus
  rapide ; le mode **Réfléchir** reste disponible.
- La **carte vocale** d'Aujourd'hui : le micro écoute seulement. **Ma voix** : la voix de l'assistant peut devenir la vôtre, clonée
  sur le poste, avec votre seul consentement.
- **Unsloth Studio** devient le moteur local par défaut, installé par son script officiel ; Ollama reste au choix.

## Confidentialité et droit applicable

- **Niveaux de confidentialité** pour l'IA externe, avec le secret professionnel rappelé avant tout envoi.
- **Deux droits applicables** : pour un cabinet franco-espagnol ou un dossier mixte. Le BOE, LégisQuébec et les lois fédérales du
  Canada rejoignent les sources officielles.
- **Finlande** : pack de droit « cadrage seulement » et interface en finnois marquée « à relire ». La source Finlex reste fermée tant
  que ses conditions de réutilisation ne sont pas confirmées.
- **ArianeWeb** (Conseil d'État) est activé par défaut en droit français.

## Recette

La campagne de recette, jouable sur des données fictives, est décrite dans `docs/RECETTE-5.6.122.md`.

# Continuité : et si le projet s'arrêtait ?

AxiorHub Pilote est un logiciel libre (AGPL-3.0-or-later) maintenu aujourd'hui par **un seul mainteneur**, avocat. Cette page dit ce
qu'un cabinet fait si le projet s'arrête, et ce qui est prévu pour que cela n'arrive pas sans prévenir.

## 1. Vos données ne dépendent pas du projet

- Tout est **chez vous** : sur le poste ou le serveur du cabinet. Aucun service central de l'auteur n'est nécessaire au
  fonctionnement ; aucune donnée ne lui est transmise.
- **Export intégral en formats ouverts** (administrateur, Paramètres › Données) : dossiers, contacts, factures, temps, agenda,
  tâches, notes, messagerie interne, modèles et compétences en JSON et CSV lisibles sans AxiorHub, avec un manifeste d'empreintes
  SHA-256 et un LISEZMOI ; vos pièces restent vos fichiers d'origine (l'export en donne l'inventaire).
- Le logiciel installé **continue de fonctionner** sans mise à jour ; seules les sources extérieures (jurisprudence en ligne,
  fournisseurs d'IA) dépendent de leurs propres services.

## 2. Reconstruire le logiciel sans l'auteur

- Le **code source complet** est public ; la licence AGPL garantit à chacun le droit de l'étudier, le modifier et le redistribuer
  (avec la mention d'auteur, article 7 b).
- Les **paquets se reconstruisent depuis le dépôt** (scripts `build-*`), sans service privé.
- **À faire** : constructions reproductibles, avec la commande de vérification publiée dans le README, pour que chacun puisse
  comparer un paquet signé au code publié.

## 3. Signature des mises à jour

- Aujourd'hui : **signataire unique, assumé et déclaré** (l'auteur). Les constructions reproductibles (ci-dessus, à faire) le
  compenseront : chacun pourra vérifier qu'un paquet correspond au code publié.
- Prévu : une **seconde clé** confiée à un tiers de confiance (un autre avocat) ou placée dans un coffre avec une procédure d'ouverture
  écrite ; **rotation** des clés documentée ; registre public des clés autorisées (qui les détient, où est la seconde clé).

## 4. Succession

- Recherche d'un **co-mainteneur** ; règles de gouvernance publiques (`GOVERNANCE.md`, à venir).
- À terme, une **structure** (association loi 1901 ou fondation) quand les fonds le justifient, pour porter le nom, les clés et les
  comptes.
- Si le projet s'arrêtait : annonce publique, dernière version signée, clés transmises selon la procédure, dépôt archivé et non supprimé.

## 5. Ce que vous pouvez vérifier

La licence, le code, l'export de vos données, et cette page ; bientôt la commande de vérification des paquets. Si l'un manque, signalez-le.

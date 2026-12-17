# Nouveautés de la 5.6.124

Version de stabilisation : elle corrige les treize points de l'audit technique de la 5.6.123 avant toute nouvelle fonction (décision de
l'avocat du 17 décembre 2026). Elle applique aussi un principe : l'IA externe et les recherches juridiques ne sont jamais empêchées ; elles
sont annoncées, pseudonymisées et, selon le niveau de confidentialité, confirmées d'un clic. Le détail est dans `CHANGELOG.md`. Les exemples
sont fictifs (dossier `DOS-001`, client `DURAND`, adversaire `MARTIN`, sociétés `KERVILAC` et `ZORVAL`).

## Agendas CalDAV : vos identifiants restent où vous les avez mis

- **Un seul mot de passe par compte** : les agendas d'un compte CalDAV utilisent le mot de passe du compte, sans en garder de copie. Un
  nouveau mot de passe vaut aussitôt pour tous les agendas du compte, sans les recréer.
- **Déconnecter supprime tout** : le mot de passe du compte et toute copie laissée par la 5.6.123 sont retirés du coffre ; un agenda
  déconnecté ne se réactive pas sans nouveau mot de passe. Les agendas d'une autre personne ne sont jamais touchés.
- **Aucun identifiant vers un autre serveur** : une redirection n'est suivie que vers la même adresse (même serveur, même port). Seule
  exception, celle d'iCloud vers ses serveurs d'agendas. Un serveur voisin du même domaine (`a.github.io` et `b.github.io`) est refusé.
- **Agendas en lecture seule** : un agenda partagé en lecture, ou dont le serveur ne dit pas les droits, est affiché sans proposer de
  création ni de glisser-déplacer ; AxiorHub refuse toute écriture.
- **Agenda supprimé chez le fournisseur** : il est désactivé, après une actualisation réussie seulement (une panne passagère ne désactive rien).

## IA externe et recherches juridiques : informer et pseudonymiser, jamais empêcher

- **En mode local strict**, l'IA locale reste la règle, mais vous pouvez choisir une IA externe dans la roue crantée. Un avertissement le
  rappelle ; les noms, les **montants**, les IBAN et les numéros partent pseudonymisés et les montants sont rétablis dans la réponse. Une
  demande générale part sans clic ; au-delà, AxiorHub vous demande de confirmer (« Confier quand même »). Le routage automatique, le modèle
  fixé par l'administrateur, un dossier confidentiel et une correspondance entre avocats restent en local.
- **Recherches juridiques (MCP et recherche avant réponse)** : la requête est pseudonymisée — noms (connus ou non), montants, IBAN, dates
  précises — puis envoyée, avec la mention de ce qui a été masqué. Les références juridiques restent (articles, pourvois, dates des lois et
  des décisions). Une recherche n'est plus refusée parce que la requête n'était pas « générique ».
- **Mode « ChatGPT uniquement »** : un modèle local fixé par l'administrateur pour une fonction reste utilisé, mais c'est désormais dit en
  clair dans Paramètres › Intelligence artificielle (bandeau des exceptions et mention sur la ligne).

## Productions juridiques plus sûres

- **Juridictions au nom composé** : « Bourg-en-Bresse », « Aix-en-Provence », « Saint-Étienne », « La Roche-sur-Yon » sont reconnues en
  entier, sous leur nom officiel. Un nom composé inconnu est marqué « à confirmer », jamais tronqué.
- **Une instance à la fois** : la juridiction et le numéro RG ne sont retenus ensemble que s'ils sont lus dans la même pièce. Si le dossier
  contient plusieurs instances (première instance, appel, référé…), AxiorHub vous montre les candidats et leurs pièces au lieu de les mélanger.
- **Acte simple ou question de fond** : une demande qui conteste, invoque une prescription, une nullité, une responsabilité… ne prend
  jamais le parcours court des actes simples ; une cession (parts, actions, fonds, garantie d'actif et de passif, pacte d'associés, fusion,
  augmentation de capital) n'est jamais un « acte simple de société ».
- **Champs à compléter** : « [À COMPLÉTER : numéro RG] », « [À VÉRIFIER : …] », « [TBD] », « [XXX] »… sont reconnus partout de la même
  façon. Un brouillon s'enregistre, mais « Vérifier avant remise » demande votre décision expresse avant qu'un livrable incomplet ne parte.

## Pauses de l'IA

- Un travail suspendu reste suspendu tant qu'**une** pause le concerne encore (pause de l'IA, pause de son dossier, plage programmée) :
  lever la pause de l'IA ne relance plus un travail dont le dossier est en pause. Un travail annulé n'est jamais relancé.

## Ce qui n'a pas été essayé en conditions réelles

- Agendas CalDAV, iCloud compris : essayés contre des serveurs simulés seulement.
- IA externe en mode local strict : essayée contre un fournisseur simulé.
- Les nouvelles fonctions décidées pour la 5.6.124 (appels à l'avocat, pilotage du poste, vue en direct du navigateur supervisé, Finlex et
  CENDOJ, PolyTalk et Speakr par boutons, Bland par l'API classique, « Quelle IA a travaillé ? ») viendront après cette stabilisation.

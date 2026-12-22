# Réseaux du cabinet (5.6.129, lot CS)

LinkedIn, Google Business Profile et Facebook : publications proposées à partir de la veille juridique, contrôle déontologique,
calendrier de publication, échanges publics (avis, messages) rattachés aux Contacts. Module : `agent/reseaux56129.py`.

## Ce qui part, et quand (décision D2 du 22 décembre 2026)

Rien n'est envoyé sans geste, sauf une exception bornée, décidée par l'avocat le 22 décembre 2026 (« Oui, validée une à une »),
sur le modèle du message d'absence de la 5.6.127 :

- une publication **validée une à une** par l'avocat (ou l'administrateur) part **seule** à l'heure choisie ;
- jamais une publication non validée ; jamais de validation groupée : chaque publication a sa propre validation ;
- une publication **modifiée après validation redevient « à valider »** ; le contenu est comparé, au moment du départ, à l'empreinte
  relevée lors de la validation (plateforme, texte, heure) ;
- **annulable jusqu'au départ** (bouton « Annuler ») ;
- **journal** de chaque geste et de ce qui est parti (table `reseaux56129_journal`), sans jeton ni réponse brute ;
- poste éteint à l'heure choisie : au-delà de 6 heures de retard, la publication **expire** sans partir ; l'avocat la replanifie ;
- issue incertaine (délai dépassé, coupure pendant l'envoi) : état « incertaine », **jamais relancée seule** : vérifiez sur la
  plateforme avant de publier à nouveau.

Les publications dues partent depuis la boucle des automatismes (`reseaux56129.tick`, appelée par la maintenance périodique).
AxiorHub doit donc être ouvert à l'heure choisie.

## Connexion : API officielles seulement

L'avocat crée lui-même l'application chez la plateforme et saisit l'identifiant du compte ou de la page et un **jeton d'accès**.
Le jeton est rangé au coffre chiffré du poste ; il n'est jamais enregistré en base, jamais affiché, jamais journalisé. AxiorHub ne
demande ni ne saisit jamais de mot de passe. Les appels passent par la passerelle des sorties (journal des envois vers l'extérieur ;
refusés en mode Bunker ou en local strict).

Vérifié dans la documentation officielle le 22 décembre 2026 :

| Plateforme | Publication | Autorisations | Source |
|---|---|---|---|
| LinkedIn | `POST https://api.linkedin.com/rest/posts`, en-têtes `Linkedin-Version: AAAAMM` et `X-Restli-Protocol-Version: 2.0.0` ; corps `author`, `commentary`, `visibility`, `distribution`, `lifecycleState` | `w_member_social` (profil) ; `w_organization_social` (page, administrateur de la page) | learn.microsoft.com, Posts API et Increasing Access (li-lms-2026-11) |
| Facebook (page) | `POST https://graph.facebook.com/{version}/{page-id}/feed`, champ `message` | `pages_manage_posts`, `pages_read_engagement` | developers.facebook.com, Pages API › Posts (exemple en v27.0) |
| Google Business Profile | `POST https://mybusiness.googleapis.com/v4/{accounts/*/locations/*}/localPosts` ; corps `languageCode`, `summary`, `topicType` (`STANDARD`) | portée `https://www.googleapis.com/auth/business.manage` | developers.google.com, accounts.locations.localPosts.create |

Échanges publics (lecture, à la demande de l'avocat) :

| Plateforme | Lecture | Autorisations | Source |
|---|---|---|---|
| Google | avis : `GET /v4/{accounts/*/locations/*}/reviews` | `business.manage` | developers.google.com, Google My Business API (v4) |
| Facebook | messages : `GET /{page-id}/conversations?platform=messenger` | `pages_messaging`, `pages_manage_metadata`, `pages_read_engagement` ; jeton de page d'une personne ayant la tâche MESSAGING ou MODERATE | developers.facebook.com, Conversations API |

[à vérifier] :

- durée de validité et renouvellement des jetons (LinkedIn, jeton de page Facebook ; le jeton d'accès Google est court et doit être
  ressaisi : aucun renouvellement automatique n'est fait) ;
- versions encore actives (`Linkedin-Version` 202611 par défaut, Graph API v27.0 par défaut ; modifiables dans la connexion) ;
- longueur maximale des textes (3 000 caractères retenus pour toutes) ;
- identifiant renvoyé par LinkedIn (en-tête `x-restli-id`) ;
- jeton Facebook passé par l'en-tête `Authorization: Bearer` ;
- champs des avis Google (`reviewId`, `reviewer.displayName`, `starRating`, `comment`, `createTime`) et migration annoncée vers la
  nouvelle API des avis ; champs des messages Facebook (`participants`, `messages{message,from,created_time}`) et accès avancé exigé
  pour les conversations avec des personnes sans rôle sur l'application.

## Contrôle déontologique

Le contrôle **avertit, il n'interdit pas** : l'avocat décide. Une publication avec avertissements ne se valide qu'après avoir coché
« J'ai lu les avertissements ». Il signale :

| Signal | Références |
|---|---|
| résultats chiffrés (taux, montants, affaires gagnées) | RIN, art. 10.2 ; décret n° 2023-552, art. 15 ; aucune interdiction expresse relevée dans ces textes [à vérifier : usages des Ordres] |
| comparaison ou dénigrement | RIN, art. 10.2 ; décret n° 2023-552, art. 15 |
| sollicitation personnalisée (mention @, interpellation nominative) | RIN, art. 10.1 et 10.3 ; décret n° 2023-552, art. 15 |
| nom d'un client (fiches « Client » des Contacts) | décret n° 2023-552, art. 4 ; RIN, art. 2 (le secret couvre le nom des clients) |
| élément d'un dossier (« mon client », numéro RG, audience, « confidentiel ») | décret n° 2023-552, art. 4 ; RIN, art. 2 |
| publicité trompeuse (« garanti », « 100 % », « spécialiste », « expert ») | RIN, art. 10.2 (« spécialiste » réservé au titulaire d'un certificat) |
| qualité d'avocat absente | RIN, art. 10.2 (identification de l'avocat et de son barreau) |

Sources relues le 22 décembre 2026 : décret n° 2023-552 du 30 juin 2023, art. 4 et 15 (Légifrance, version en vigueur) ; RIN, art. 2
et 10 (version consolidée publiée par le CNB au 5 novembre 2026 ; version non officielle, font foi les décisions publiées au JO).
Rappel du RIN, art. 10.3 : toute publicité est communiquée sans délai au conseil de l'Ordre ; art. 10.5 : l'avocat participant à un
réseau social en ligne respecte les principes essentiels de la profession.

## Propositions depuis la veille

« Préparer le brouillon » reprend un élément de la veille juridique (titre, résumé court, source) et la signature réglée
(`reseaux56129:signature`, par exemple « Maître …, avocat au barreau de … »). Le brouillon est « à valider » ; la veille n'est pas
modifiée.

## Échanges publics et Contacts

« Relever les avis Google » et « Relever les messages de la page » lisent les échanges par l'API officielle et les gardent dans la
table `reseaux56129_echanges` (auteur affiché, texte, note, date). Une fiche du même nom est **proposée** ; rien n'est écrit dans les
Contacts sans geste : « Rattacher » relie l'échange à une fiche existante (la fiche n'est pas modifiée), « Créer la fiche » crée une
fiche « À classer ». Une fiche liée à un dossier réservé n'est jamais proposée à qui ne voit pas ce dossier.

## Données

Tables de `desk.sqlite3` déclarées pour l'export intégral : `reseaux56129_publications`, `reseaux56129_journal`,
`reseaux56129_echanges`. Aucune purge automatique.

## Limites

- AxiorHub doit tourner à l'heure choisie (sinon : expiration après 6 heures, sans publication).
- Texte seul : pas d'image, de document ni de vidéo.
- Aucun jeton n'est renouvelé automatiquement.
- Le contrôle repose sur des motifs de texte : il peut manquer un risque ou en signaler un à tort ; il ne remplace pas la relecture.
- Aucun appel réel aux plateformes n'a été fait pendant le développement (transport simulé).

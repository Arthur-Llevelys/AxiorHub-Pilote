# S'intégrer aux outils du cabinet (5.6.122, AD13)

AxiorHub ne remplace ni la messagerie, ni Word, ni les portails procéduraux : il s'y branche. Nextcloud n'est jamais
obligatoire (voir [POSTE-SANS-NEXTCLOUD.md](POSTE-SANS-NEXTCLOUD.md)).

## Ce qui est en place

| Outil | Ce que fait AxiorHub | Ce qui reste le geste de l'avocat |
|---|---|---|
| **Word** (complément, depuis la 5.6.36) | Playbooks en modifications suivies, mémos du cabinet, reformulation, contrôle daté des CGV, clauses du cabinet | Accepter ou refuser chaque modification (Révision) |
| **Outlook** (complément, 5.6.122) | Sur le message ouvert, lu au clic : dossier proposé (règles du classement des courriels, sans IA), dates et délais relevés (« à vérifier »), réponse préparée | Relire la réponse ouverte dans le formulaire de réponse d'Outlook, puis l'envoyer. Le complément ne demande que la lecture du message (`ReadItem`) et n'envoie rien |
| **Outlook / Microsoft 365** (connexion, 5.6.103) | Lecture de la boîte, brouillons déposés dans « Brouillons » | Envoyer le brouillon (`Mail.Send` n'est jamais demandé) |
| **Messagerie du cabinet** (IMAP) | Relevé, classement par dossier, brouillons de réponse | Envoyer |
| **e-Barreau / RPVA** | Préparation supervisée d'un envoi (texte exact, pièces du registre avec leur empreinte, confirmation), suivi des avis du RPVA reçus par courriel (soumis, accusé, accepté) | S'authentifier avec sa clé, déposer et transmettre dans le portail |
| **Portalis, Télérecours** | Même préparation supervisée : récapitulatif prêt à recopier | S'authentifier, déposer, valider la transmission |

Aucun écran de portail n'est piloté : aucun adaptateur n'est « qualifié ». Le navigateur supervisé peut seulement lire les
pages que l'avocat a ouvertes lui-même, et l'avocat peut reprendre la main à tout moment.

## Compléments Word et Outlook sur la version poste

Office exige une adresse HTTPS. Sur la version poste, ouvrez l'accès à distance en HTTPS (Paramètres › Accès à distance,
[ACCES-DISTANCE.md](ACCES-DISTANCE.md)) : le réseau privé donne au poste une adresse `https://…ts.net`, que les manifestes
téléchargés depuis la page « Complément Word » reprennent automatiquement.

L'ordinateur qui utilise le complément doit être relié au même réseau privé. La première fois, le volet affiche « Appareil non
relié » : sur le poste, cliquez « Relier un téléphone » (Paramètres › Accès à distance), puis collez dans le volet le lien affiché
sous le QR code. Le volet revient de lui-même, relié pour 90 jours, avec les droits d'un avocat.

Prévu pour Word et Outlook installés sur l'ordinateur (Windows ou Mac). Pas encore essayé avec un vrai Outlook ni un vrai Word
relié par le réseau privé. Word et Outlook sur le web affichent le volet dans un cadre d'un autre site, où le cookie de l'appareil
peut ne pas être transmis.

## Conditions d'utilisation des plateformes (lecture du 14 décembre 2026, à relire par le cabinet)

Ce relevé porte uniquement sur les textes publics. Il ne vaut pas avis juridique : le cabinet le relit et le complète avec les
conditions qu'il a acceptées dans son propre compte.

- **e-Barreau / RPVA.**
  - Les conditions générales d'e-Barreau ne sont pas publiées hors connexion.
  - Les conditions d'e-Dentitas (identité et délégations, version du 28 octobre 2025,
    `e-dentitas.avocat.fr/e-dentitas/conformite/CGU_Edentitas.pdf`) sont publiques. Elles prévoient que :
    - la clé est personnelle et propre à chaque avocat ;
    - les identifiants ne doivent jamais être communiqués à un tiers ;
    - toute action faite depuis l'interface de l'avocat est réputée faite ou autorisée par lui ;
    - la délégation est personnelle et ne se transmet pas.
  - Nous n'y avons trouvé aucune clause sur les robots ou les logiciels tiers.
- **Portalis.**
  - Les conditions s'acceptent après connexion par FranceConnect ; elles ne sont pas publiques.
  - La page publique des saisines exclut les avocats des requêtes numériques.
  - Les arrêtés publics (21 octobre 2021 ; 31 janvier 2025) ne disent rien sur les logiciels tiers.
- **Télérecours avocats.**
  - Conditions publiques : `telerecours.juradm.fr`, version 1 de 2013, peut-être dépassée. Elles sont complétées par l'arrêté du
    2 mai 2018 modifié.
  - Les identifiants sont uniques et personnels, et le mot de passe ne doit pas être mémorisé par le navigateur.
  - La préparation et la validation de la transmission sont deux étapes distinctes ; la validation revient à l'utilisateur.

**Règle retenue par AxiorHub, quelle que soit la plateforme :**

- AxiorHub ne détient, ne stocke et n'utilise jamais une clé RPVA, un code PIN ou un mot de passe de portail.
- Il ne se substitue jamais à l'utilisateur authentifié.
- Il ne clique jamais sur « envoyer », « déposer » ni « valider ».
- Il prépare le texte et les pièces, garde la trace et l'accusé. La transmission reste le geste de l'avocat, ou d'un délégué qu'il
  a lui-même habilité dans la plateforme.

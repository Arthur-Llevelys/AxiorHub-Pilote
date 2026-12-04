# Nouveautés de la 5.6.117

Un véritable explorateur de fichiers avec signature des PDF, des registres d'entreprises vérifiés en un clic, la préparation des pièces
au soutien d'un acte, de nouveaux avatars animés, des courriels résumés et classés automatiquement, et une première version pour Mac.
Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client `MARTIN`).

## Explorateur de fichiers

**Toutes les fonctions › Explorateur de fichiers** (aussi par Ctrl+K) ouvre tout le répertoire des dossiers du cabinet, comme
l'explorateur de Windows :
- arborescence à gauche, Favoris et Accès rapide, barre d'adresse, boutons Précédent, Suivant, Dossier parent et Actualiser ;
- affichage Détails (colonnes triables) ou Grandes icônes, aperçu facultatif à droite, recherche dans le dossier affiché ;
- un répertoire qui correspond à un dossier AxiorHub porte un repère et « Ouvrir la fiche du dossier » ;
- « Afficher deux volets » garde l'ancienne présentation, pratique pour copier d'un dossier à l'autre.

Dans la fiche d'un dossier, l'onglet Fichiers s'ouvre désormais sur la vue **Par répertoire**, avec les mêmes outils et un lien
« Ouvrir dans l'explorateur ».

Cochez un ou plusieurs éléments (Maj+clic pour une plage, Ctrl+clic pour ajouter) ; la barre d'actions, le clic droit et les
raccourcis de Windows proposent : Ouvrir, Ouvrir avec, Nouveau (dossier, document Word, fichier texte), Renommer (F2), Copier, Couper,
Coller, Déplacer vers…, Supprimer, Annuler (Ctrl+Z), Compresser en .zip, Extraire, Convertir en PDF ou en Word, Partager par lien,
Signer.
- Rien n'est jamais écrasé : un nom déjà pris donne une copie « (2) ».
- Une conversion est enregistrée à côté de l'original, jamais à sa place ; un PDF converti en Word porte la mention « à relire ».
- Un lien de partage expire toujours : **14 jours** proposés, **90 jours** au plus ; mot de passe facultatif ; les liens actifs se
  retirent en un clic. Une correspondance confidentielle entre avocats ne peut pas être partagée.

## Corbeille

**Supprimer** envoie toujours à la corbeille. Le dossier **Corbeille**, en bas de l'arborescence (et « Corbeille de ce dossier » dans
la fiche), montre l'emplacement d'origine, la date et la taille de chaque élément.
- **Restaurer** remet l'élément à sa place, sans jamais écraser un fichier (sinon « (restauré) »).
- **Supprimer définitivement** demande deux validations : une liste des éléments avec l'avertissement que la suppression est
  définitive, puis la saisie du mot **SUPPRIMER**. Par défaut, seul l'administrateur voit ce bouton ; il peut l'ouvrir aux avocats
  dans Paramètres.
- L'IA, l'assistant, les tâches programmées et les règles automatiques ne peuvent jamais supprimer définitivement. AxiorHub ne vide
  jamais la corbeille de lui-même.

## Signer ou faire signer des PDF

Cochez un ou plusieurs PDF puis **Signer ▾** :
- **Je signe** ou **Faire signer** (signataires proposés depuis les parties et contacts du dossier, dans l'ordre choisi) ;
- prestataire au choix parmi ceux qui sont connectés : Yousign, DocuSign, Documenso (nouveau), **Certificat24** (nouveau) ou
  SignaturePDF ;
- emplacement de la signature réglable sur un aperçu de la page ;
- un récapitulatif à valider avant tout envoi ; le PDF signé est rangé à côté de l'original (« … - signé.pdf »), qui n'est jamais
  remplacé ;
- l'état (en cours, signé, refusé, expiré…) s'affiche dans la ligne du fichier.

Certificat24 se règle dans **Paramètres › Connexions › Certificat24**, avec les liens pour créer le compte Certificate24 et un mot de
passe d'application Nextcloud. Il signe un fichier par demande (l'écran l'annonce pour plusieurs PDF).

## Vérifier les parties d'un dossier

Le bouton **Vérifier les parties** (Synthèse et onglet Parties du dossier) contrôle les sociétés du dossier auprès des registres :
identité et siège, représentant, annonces du BODACC, différences avec la fiche.
- Sources : Recherche d'entreprises (gratuite), Infogreffe (clé à saisir dans Paramètres, en Test ou en Production), BODACC.
- Le travail se fait en arrière-plan et fonctionne IA en pause.
- **Appliquer les champs cochés** ne modifie que ce que vous avez retenu ; un acte signé ou transmis n'est jamais modifié.
- Une réponse Infogreffe en mode Test est marquée « Données de test ».

La veille BODACC ne compte plus une lecture partielle comme vérifiée : l'écran dit « Lecture BODACC incomplète ou indisponible » et
reprend plus tard.

## Pièces au soutien d'un acte

Demandez à l'assistant : « prépare les pièces au soutien de ces conclusions » (ou d'une assignation, d'une requête). AxiorHub lit le
bordereau en fin d'acte, retrouve chaque pièce dans les fichiers du dossier et vous montre un tableau à valider : trouvée, doute ou
manquante. Une note interne ou une correspondance confidentielle est exclue par défaut.

Après validation, vous choisissez le format (PDF séparés et dossier fusionné avec intercalaires et signets, PDF séparés, ou un seul
PDF), le tampon « Pièce n° X » et le découpage pour e-Barreau. Le résultat est rangé dans un sous-dossier « Pièces – … » ; les
originaux ne sont jamais modifiés et rien n'est envoyé.

## Courriels : résumer, répondre, classer

Avec des courriels cochés, trois boutons :
- **Résumer** : quelques lignes par courriel, puis les points à traiter et les échéances ; « Copier » ou « Enregistrer en note ».
- **Répondre par IA** (ancien « Traiter (IA) ») : des brouillons à relire, jamais envoyés d'office.
- **Classer automatiquement** : un aperçu propose le dossier et le sous-dossier de chaque courriel, avec la raison ; les cas
  incertains restent à choisir. Le classement fonctionne IA en pause.

Après un classement, **Annuler** remet les courriels à leur place ; **Plus ▾ › Derniers classements** garde les lots des 7 derniers
jours.

## Avatars de la conversation vocale

Quatorze nouveaux avatars (portraits, style animation, robots), dans une galerie de vignettes. Le **robot** est l'avatar par défaut.
- Chaque avatar a un **prénom**, modifiable : vous pouvez interpeller l'assistant par son prénom à l'oral.
- La bouche suit la voix, les yeux clignent, et le visage change selon le moment : attentif quand vous parlez, pensif pendant la
  réflexion. Rien ne bouge si votre système demande moins d'animations.
- **Mon image** : vous pouvez importer votre propre image, gardée sur votre compte.
- « Aucun avatar » reste possible.

## Documents, citations et revue

- Une citation ouvre la bonne version du document au bon passage. « Citation retrouvée » (contrôle automatique) se distingue
  d'« argument validé par l'avocat ».
- Chaque document affiche son état : reçu, en lecture, OCR nécessaire, indexé, lecture partielle, erreur.
- La vue **Revue** des fichiers du dossier présente une ligne par document et une colonne par question du cabinet, avec la source
  de chaque réponse ; vos corrections sont gardées.

## Convention d'honoraires et lettre de mission

Un questionnaire prérempli avec les données du dossier ne pose que les questions manquantes, puis produit la convention d'honoraires
et la lettre de mission avec le modèle Word du cabinet, prêtes à signer. Docassemble peut être branché dans Paramètres pour les
questionnaires longs (facultatif).

## Sources américaines et Harvey

CourtListener (MCP), Syfert, DingDuff et Harvey ont leur fiche dans Paramètres › Connexions. Elles sont **désactivées par défaut** et
« à qualifier » ; leurs résultats n'entrent jamais dans une recherche française ordinaire.

## Assistant et Notes

- Thème sombre : le bouton « Envoyer l'instruction » est de nouveau lisible.
- **Historique** s'ouvre dans un volet à gauche de l'assistant ; la discussion choisie s'affiche au centre.
- **Ouvrir en grand** occupe toute la largeur de la page ; **Réduire** revient à la page de départ et rouvre l'assistant sur la même
  discussion.
- La fenêtre des Notes agrandie donne toute sa largeur au titre et à la note.

## AxiorHub Pilote pour Mac

Une première version du poste pour macOS, pour les Mac Apple Silicon et Intel : une application `AxiorHub Pilote.app` dans une image
disque `.dmg`. Elle n'est pas encore signée par Apple : la première ouverture se fait par **Réglages Système › Confidentialité et
sécurité › Ouvrir quand même**. L'installation est décrite dans `docs/INSTALLATION-MACOS.md`.

## Ce qui reste à essayer avec vos comptes

Infogreffe, Certificat24, Documenso, Docassemble et les sources américaines ont été essayés contre des services simulés : le premier
vrai essai se fera avec vos clés. La version Mac a été essayée sur les machines de GitHub, pas encore sur un Mac du cabinet.

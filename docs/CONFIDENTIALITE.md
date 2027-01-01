# Confidentialité et secret professionnel

AxiorHub Pilote est conçu pour un cabinet d'avocats : le secret professionnel conditionne l'architecture.

## Où sont les données

| Donnée | Emplacement |
|---|---|
| Courriels | messagerie du cabinet (IMAP) ; AxiorHub Pilote lit et dépose des brouillons ; un envoi demande votre clic et un réglage désactivé au départ (seule exception : le message d'absence que vous programmez) |
| Dossiers et pièces | un dossier de votre ordinateur, ou le stockage relié (Nextcloud, autre nuage) |
| Agenda et tâches | agenda local, ou agenda relié (Nextcloud, Google, Microsoft, CalDAV) |
| Analyses, index, règles de style, journaux | base SQLite locale (`/data` en Docker, `/var/lib/axiorhub-mail-agent` en installation système) |
| Mots de passe et clés | fichiers secrets locaux (droits 600), jamais dans la configuration ni dans les journaux |

**Aucune donnée n'est transmise à l'auteur du logiciel.** Il n'y a ni télémétrie ni compte en ligne. Une nouvelle
version est cherchée sur GitHub et installée la nuit, sauf si vous décochez cette case (Paramètres › Confort et maintenance › Mises à
jour) ; sa signature est vérifiée avant l'installation, et aucune donnée du cabinet n'est envoyée.

## Intelligence artificielle

- **Locale (par défaut)** : Ollama ou le moteur local, sur votre poste, votre serveur ou votre réseau. Rien ne sort.
- **Externe (sur option)** : Anthropic, OpenAI, Mistral ou un service compatible. Activation par un administrateur,
  avec consentement explicite. Chaque texte envoyé est **pseudonymisé de façon réversible** :
  - noms de personnes et de sociétés, adresses, téléphones, courriels, IBAN, dates de naissance, numéros (sécurité
    sociale, SIREN/SIRET, carte), références et noms de dossiers sont remplacés par des marqueurs (`[PERSONNE_1]`,
    `[SOCIETE_1]`…), à partir de ce que le cabinet connaît (clients, correspondants, parties) et de motifs ;
  - la table de correspondance reste en mémoire sur le serveur, le temps de la requête ; la réponse est ré-identifiée
    localement ;
  - un **aperçu** (*Paramètres › Modèles d'IA*) montre exactement ce qui part ;
  - aucun appel à un fournisseur non local ne contourne cette étape.
  
  Limite : une pseudonymisation n'est pas une anonymisation ; un détail factuel peut encore permettre une
  réidentification. Réservez l'IA externe aux fournisseurs dont les engagements contractuels vous conviennent.
- **Mixte** : la locale traite le tri et les tâches courtes ; l'externe pseudonymisée traite les rédactions longues.
- **Secours externe** (désactivé par défaut) : seulement pour les rédactions et les demandes de l'avocat, quand le modèle local
  dépasse le délai réglé ; fournisseurs autorisés uniquement, dans l'ordre choisi, envois pseudonymisés et journalisés.

Vérifiez les conditions contractuelles du fournisseur (absence d'entraînement sur vos données, localisation,
conservation) et inscrivez le traitement à votre registre (RGPD, article 30).

## Messagerie du cabinet (5.6.50)

Les messages entre membres du cabinet sont enregistrés dans la base du serveur du cabinet (`desk.sqlite3`) et ne sont transmis à
aucun service externe ni au modèle d'IA. Un administrateur ne lit pas les conversations auxquelles il ne participe pas ; un message
retiré par son auteur est effacé de la base (seule reste la mention « retiré »). Les sauvegardes du serveur incluent la messagerie.

## Connecteurs juridiques (recherche avant chaque réponse, 5.6.49)

Quand un connecteur juridique (GoodLegal, OpenLegi, LibreJustice…) est activé, testé, autorisé à recevoir des requêtes anonymisées et
coché pour l'usage « analyse juridique », AxiorHub l'interroge avant de rédiger une réponse ou un document. Seule part une **requête
courte** : la demande sans noms propres, puis anonymisée (noms du dossier, parties connues, adresses, téléphones, IBAN, numéros RG).
Pour un courriel reçu, seules les phrases qui posent la question de droit partent. Aucune pièce, aucun courriel entier, aucun
document rédigé n'est transmis. Chaque recherche est journalisée (journal d'audit `juridique5649_recherche`). Les conditions
d'utilisation de chaque fournisseur restent à vérifier par le cabinet.

## Veille de sécurité du serveur (5.6.101)

Traitement à inscrire au registre (finalité : sécurité du système d'information). Données : noms de comptes du serveur, lignes de
commande tronquées à 200 caractères (mots de passe masqués), chemins (dossiers de données Nextcloud et messagerie remplacés par
`[données]/…`), noms de réglages sensibles (jamais leurs valeurs), adresses IP des tentatives de connexion échouées. Aucun contenu de
fichier n'est stocké ; rien n'est envoyé à l'extérieur (aucune vérification en ligne des versions) ; conservation 30 jours sur le serveur.

## Compteur d'usage des fonctions (5.6.101)

Finalité : savoir quelles fonctions servent, pour simplifier le logiciel. Données : nombre d'ouvertures par fonction et par jour, pour
tout le cabinet ; aucun compte, aucune adresse, aucun contenu, aucun identifiant de dossier. Conservation 90 jours ; désactivable par un
administrateur (Paramètres › Administration › Fonctions peu utilisées). Rien n'est envoyé à l'extérieur.

## Mesure du temps de traitement (5.6.101)

Facultative, désactivée par défaut, activée par chaque personne pour elle seule (Mon compte). Données : type d'élément, commande finale,
durée et date ; jamais l'objet, le dossier, le contenu ni l'identifiant de l'élément ; durées de plus de 30 minutes écartées. Visible de
la seule personne concernée (ni des autres membres, ni des administrateurs), exportable en CSV et supprimable entièrement par elle.
Rien n'est envoyé à l'extérieur.

## Réunions, notes vocales et traduction en direct (5.6.113)

Aucun enregistrement de réunion ni séance de traduction en direct ne commence sans la case « Les participants ont été informés de
l'enregistrement (et de sa transcription) » (refus aussi côté serveur) ; la réunion garde qui l'a cochée et quand, et le compte rendu
rangé le rappelle. Pour une note vocale prise pendant une conversation, la même case est proposée. Rappel : enregistrer une
conversation privée à l'insu d'une personne peut constituer l'infraction de l'article 226-1 du Code pénal. La transcription et le
compte rendu sont préparés par le modèle local ; ils sont relus et validés par l'avocat, sous sa responsabilité éditoriale. Aucune
mention n'est ajoutée aux documents remis aux clients.

## Données et conservation (5.6.113)

*Paramètres › Données et conservation* (administrateur) présente, par catégorie de données, une durée de conservation indicative
servant au registre des traitements, à l'analyse d'impact et aux avertissements. **AxiorHub ne supprime rien de lui-même** : à
l'échéance, il signale les données à examiner (nombre, identifiants, dates, dossier ; jamais le contenu) et l'administrateur décide
(« Examiner », « Exporter la liste », « Anonymiser » ou « Supprimer », chacune confirmée avec le nombre exact d'éléments). Une purge
automatique peut être cochée par catégorie ; elle est décochée par défaut. Les dossiers et leurs pièces ne sont jamais proposés à la
suppression.

Effacements automatiques qui subsistent : la corbeille des discussions à l'expiration du délai réglé par le cabinet ; des nettoyages
techniques sans contenu utile (reçus d'idempotence, fichiers d'une réunion ou d'une note déjà supprimée par son auteur). Les phrases de
séance de la traduction en direct ont une durée indicative de 24 heures : au-delà, elles sont signalées à examiner, jamais effacées
seules (sauf purge automatique cochée par l'administrateur) ; « Effacer la séance » et le rangement de la trace restent des décisions
de l'utilisateur.

La même rubrique propose des **documents pour le cabinet**, remplis au téléchargement avec ses réglages (services activés, transferts
hors UE, durées, mesures de sécurité), en Markdown ou en Word : fiche de registre des traitements
([modèle](RGPD-REGISTRE.md)), trame d'analyse d'impact ([modèle](RGPD-AIPD.md)), clause facultative d'information pour la lettre de
mission ([modèle](RGPD-CLAUSE-LETTRE-MISSION.md)) et la présente note. Ce sont des aides à adapter et à valider par le cabinet,
responsable du traitement.

## Mon IA entraînée sur mes données (5.6.130, complété en 5.6.131)

*Paramètres › Mon IA entraînée sur mes données* entraîne une IA sur la machine d'AxiorHub, avec les **vraies données** des dossiers choisis
par l'administrateur : noms, coordonnées, faits, écrits et courriels envoyés. Rien n'est transmis à l'extérieur ; seuls le logiciel de
calcul et le modèle de base sont téléchargés. Les courriels reçus, les échanges entre avocats et les dossiers réservés ou exclus n'y entrent
jamais. L'IA entraînée peut restituer ce qu'elle a appris : elle relève du secret professionnel comme les dossiers eux-mêmes. Ne la sortez
pas du cabinet, réservez-la aux personnes qui ont accès à tous les dossiers choisis, et inscrivez ce traitement au registre. Pour en retirer
un dossier (fin de mission, demande d'effacement), effacez la version et entraînez-en une nouvelle sans lui. Détail :
[ATELIER-IA.md](ATELIER-IA.md).

« Vérifier dans les pièces » cherche dans l'index local et n'interroge aucune IA. « Pénal sensible » n'envoie l'extrait
qu'à l'Ollama installé sur la même machine ; retirez-en vous-même les noms avant l'envoi.

## Articles et décisions lus d'office (5.6.131)

Quand une question posée à l'assistant nomme un article ou un numéro de décision, AxiorHub le lit à Légifrance ou à Judilibre, si le cabinet a
connecté ces services. Seule la référence part (« Code civil, 1240 »), jamais la question ni un nom. En mode strictement local, rien ne part.

## Haiku et Hector AI (5.6.130)

Désactivés au départ ; un administrateur les active un par un après lecture du résumé de leurs conditions. Le texte envoyé est toujours
pseudonymisé, montré mot pour mot et autorisé demande par demande ; les dossiers réservés sont refusés. AxiorHub garde la demande, la
réponse et la table des noms remplacés sur la machine du cabinet : elles suivent les durées de conservation, la recherche de personnes et
l'export. Le service garde son propre historique : à supprimer depuis le compte du cabinet.

## Recommandations d'exploitation

- Serveur dédié au cabinet, mises à jour de sécurité automatiques (`unattended-upgrades`).
- HTTPS obligatoire (Let's Encrypt via Certbot), HSTS activé par le script d'installation.
- Sauvegardes chiffrées, copiées hors du serveur, restauration testée.
- Comptes nominatifs, rôle minimal (voir [COMPTES-ET-ROLES.md](COMPTES-ET-ROLES.md)), comptes désactivés au départ
  d'un collaborateur.
- Compte Nextcloud technique dédié à AxiorHub Pilote, limité aux partages nécessaires, avec un mot de passe d'application.

## Le dépôt public ne contient aucune donnée de cabinet

Le code, les tests et les modèles de documents n'utilisent que des données fictives (`example.test`, « SAS EXEMPLE »,
« Me Exemple »). Le contrôle `python3 scripts/privacy-scan.py` bloque toute publication qui contiendrait une adresse
électronique, un numéro de téléphone, un chemin de serveur, une clé d'API ou le contenu d'un document réel (texte et
métadonnées des fichiers `.docx`/`.odt`). Un fichier personnel `.privacy-denylist` (jamais publié) permet d'y ajouter les
noms de vos clients et adversaires pour vérifier qu'aucun n'a été copié dans le code.

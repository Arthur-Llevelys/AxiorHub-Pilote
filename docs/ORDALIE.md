# Ordalie par le navigateur supervisé (AxiorHub Pilote 5.6.113)

Ordalie est un service d'IA juridique en ligne. AxiorHub ne s'y connecte pas par une API : il le pilote par son **navigateur supervisé**
(fenêtre Edge ou Chrome visible sur le poste de l'avocat, profil propre, une séance à la fois, « Prendre la main » et « Arrêter » toujours
disponibles), comme le ferait l'avocat. Rien ne part sans une instruction explicite de l'avocat.

Les exemples sont fictifs (dossier `DOS-001`, client `MARTIN`, avocate `DURAND`).

## 1. Ce que fait l'intégration

- **Demander** : l'avocat écrit, dans la fenêtre de l'agent ou l'onglet « Conversation IA » du dossier, une phrase qui cite Ordalie :
  - « Demande à Ordalie … », « Passe par Ordalie … » (question) ;
  - « Compare avec Ordalie … » (comparaison avec la réponse d'AxiorHub) ;
  - « Vérifie avec Ordalie … » (vérification) ;
  - « Rédige … avec Ordalie » (rédaction).

  La formule d'appel est retirée du texte envoyé : « demande à Ordalie de rédiger une note… » part comme « Rédige une note… »,
  « passe par Ordalie pour trouver… » comme « Trouve… », « compare avec Ordalie : … » comme la seule question.
  Depuis la 5.6.133, les tournures naturelles sont comprises (« connecte-toi à Ordalie et rédige des conclusions… », « va sur Ordalie,
  génère une assignation… », « rédige des conditions générales en utilisant Ordalie ») et un **refus est respecté** : « ne passe pas par
  Ordalie », « sans Ordalie », « je ne veux pas utiliser Ordalie » n'envoient rien.
- **L'IA du cabinet n'a pas d'importance ici** : les gestes sur Ordalie suivent une recette fixe. Une petite IA locale convient donc
  autant qu'une grande.
- **Document Word** : quand un acte est demandé (contrat, conclusions, assignation, conditions générales, courrier…) et qu'Ordalie
  répond seulement à l'écran, AxiorHub crée lui-même le Word (titres, gras, listes, tableaux), au style du cabinet s'il est validé. Il est
  rangé « à relire » dans « Pièces récupérées/Ordalie ». Le texte n'est pas réécrit ; les phrases adressées à l'avocat (« Voici… »,
  « Souhaitez-vous… ») sont retirées du Word mais restent dans la discussion ; les passages entre crochets sont surlignés. Si Ordalie
  fournit un fichier, c'est ce fichier qui est rangé.
- **Suite d'un échange** : toute demande à Ordalie faite dans la **même discussion** de l'agent continue la conversation Ordalie
  précédente de cette discussion, quelle que soit la formulation (« demande à Ordalie de rédiger une note Word d'une page sur ce délai »
  après une première question). À défaut de discussion commune, une demande pour le **même dossier** continue la conversation de ce
  dossier si elle a moins de **2 heures**. Toujours pour la même personne. L'adresse ``?view=agent&id=…`` est gardée par AxiorHub ; une
  demande restée en file continue la conversation de celle qui la précède. Une **nouvelle conversation** s'ouvre seulement si vous la
  demandez (« nouvelle conversation Ordalie », ou la case « Nouvelle conversation Ordalie » de la page du navigateur) ou si la
  conversation précédente n'existe plus chez Ordalie.
- Cette phrase **est** l'instruction : l'envoi part **directement**, sans second clic (la fenêtre de l'agent dit « Envoyé à Ordalie… »,
  puis affiche la réponse quand elle revient). La question est pseudonymisée si le réglage le prévoit ; les **pièces du dossier** ne
  partent que si l'instruction les demande (« avec les pièces », « joins les pièces »), dans les limites habituelles ; un dossier réservé
  est toujours refusé. Après l'envoi, une **trace** de ce qui est parti (texte exact, pièces, heure, conversation Ordalie) est rangée avec
  la réponse et visible avec elle (page du navigateur, « Tout l'historique »).
- Avec le réglage **« Confirmer avant chaque envoi vers Ordalie »** (désactivé par défaut), AxiorHub affiche d'abord la **liste exacte de
  ce qui part** et rien ne part avant **« Autoriser l'envoi »**.
- Le navigateur supervisé ouvre Ordalie, crée ou reprend le **projet du dossier** (nommé par la seule référence du dossier, par exemple
  « DOS-001 » ; la confidentialité « Privé » est laissée telle quelle), importe les pièces, pose la question et attend la réponse.
- **Attente guidée par l'activité d'Ordalie** : tant qu'Ordalie travaille (« Annuler » présent, « Tâche en cours », nombre d'étapes qui
  augmente, texte qui grandit), AxiorHub attend ; une longue rédaction (plusieurs minutes, plusieurs étapes) va à son terme. Délai global
  de 15 minutes par défaut ; délai d'inactivité de 3 minutes (aucun changement dans la page, aucun signe de travail) : la réponse est alors
  lue comme **partielle**. Jamais de « partielle » pendant qu'Ordalie travaille ou attend une réponse : si le délai global arrive pendant
  le travail, la demande passe **« à reprendre »** (conversation gardée, rien de partiel rangé).
- **Questions d'Ordalie** : quand Ordalie demande une précision (bloc « En attente de votre réponse », « Répondre › » ; panneau avec
  options à cocher, champ « Tapez votre réponse… », « Passer »), AxiorHub **relaie la question** au-dessus du champ de la page « Navigateur supervisé », dans le
  cadre « Ordalie : mission en cours » de la fenêtre de l'agent et dans le panneau du navigateur supervisé : un bouton par option, une
  réponse libre, « Passer ». La réponse est donnée à Ordalie par l'agent (option cochée, texte tapé ou « Passer »), puis l'attente de la
  réponse finale reprend ; plusieurs questions de suite sont possibles. Pendant cette attente la séance reste ouverte (2 heures par
  défaut, réglable) ; au-delà, la main est rendue proprement (« à reprendre »). L'avocat peut aussi répondre lui-même dans la fenêtre
  du navigateur (éventuellement après « Prendre la main ») : l'agent le constate et va jusqu'à la réponse finale.
- **Une demande à la fois, les autres en file** : une demande faite pendant une mission n'est pas refusée, elle attend son tour
  (« en file d'attente, n° 2 ») ; la séance est libérée à la fin de chaque mission, y compris après un délai ou une erreur. La file
  est consommée par le **service** AxiorHub du poste lui-même (fil lancé au démarrage du service, réveillé à la fin de chaque séance),
  jamais par une page : elle avance même si la fenêtre de l'agent et la page du navigateur sont fermées. Au redémarrage de
  l'application, une demande restée en cours est remise en file si elle n'était pas encore partie, ou passe « à reprendre » (jamais
  renvoyée) si elle était déjà partie vers Ordalie ; une mission « courriels » reprend au courriel suivant.
- **Réponse et sources** sont lues dans la page (jamais par le presse-papiers) : seul le **texte de la réponse** est gardé, sans les
  libellés techniques d'Ordalie (« Réflexion », « Répondue », « 2 étapes », titres et détails des étapes de recherche, rappel de la
  question-choix, cartes des documents) ; les étapes sont gardées à part, en fin de note (« Étapes d'Ordalie »), et les sources (région
  « Sources » et liens) à part ; les articles cités (identifiants LEGIARTI) deviennent des liens vers Légifrance. Elles sont enregistrées dans une **note du dossier** (partagée avec le dossier) et reportées dans la discussion
  de l'agent. Le titre que donne Ordalie à la conversation est gardé.
- **Comparaison** : réponse d'AxiorHub et réponse d'Ordalie côte à côte, avec une synthèse (accords, divergences, sources propres à
  chacune) faite par le **modèle local** : rien n'est renvoyé à un service externe pour comparer.
- **Documents produits** par Ordalie : une réponse peut en contenir **plusieurs** (cartes « DOC », titre, « Créé », « DOCX · 15,8 ko ·
  projet », boutons « Ouvrir dans l'éditeur » et « Télécharger le document ») : chacun est téléchargé par le navigateur supervisé puis
  rangé par AxiorHub (section 5).
- **« Récupérer la dernière réponse d'Ordalie »** (cadre de la mission et demande dans « Tout l'historique ») : après une intervention manuelle, un
  délai ou un arrêt, la conversation Ordalie de la demande (adresse gardée) est rouverte, la dernière réponse, ses sources et ses
  documents sont relus et rangés comme une fin normale ; rien n'est envoyé.

**Page « Navigateur supervisé »** (Toutes les fonctions), refondue en 5.6.113 : un seul champ « Que doit faire l'agent ? », et dessous le
site (Automatique, Ordalie ou un site autorisé : une phrase qui cite Ordalie le choisit toute seule), le dossier (prérempli) et
« Envoyer » ; pour Ordalie, « Pseudonymiser les noms », le type de demande et « Nouvelle conversation Ordalie » apparaissent sur la même
ligne. Les questions d'Ordalie et les envois à confirmer s'affichent au-dessus du champ, toujours au même endroit ; la mission en cours
(progression, « Prendre la main », « Arrêter », connexion, réponse, sources, documents, note du dossier, file d'attente) juste dessous ;
puis les **missions récentes** (état en mots, lien « Voir la réponse ») et « Tout l'historique » (trace de chaque envoi, comparaison,
« Récupérer la dernière réponse d'Ordalie ») ; « Détails techniques » est replié.

**Fenêtre de l'agent** : la demande se suit jusqu'au bout sans aller sur la page du navigateur : dossier de la page repris, carte de la
mission (état en direct, « Reprendre », « Prendre la main », « Arrêter », « Se connecter dans une fenêtre normale », questions
d'Ordalie), « Envoyée à Ordalie » tant que rien n'est revenu, puis la réponse, ses sources et les documents (y compris si la fenêtre est
rouverte après coup) ; une pastille sur l'icône de la fenêtre signale une question en attente quand elle est fermée.

## 2. Réglage du cabinet (administrateur)

Paramètres › IA et automatisations › « Navigateur supervisé » › « Réglages d'Ordalie (cabinet) » (on y trouve aussi les sites autorisés,
le modèle du navigateur et l'accès à ce poste) :

| Réglage | Par défaut |
|---|---|
| Autoriser Ordalie (service externe) pour le cabinet | **non** : Ordalie est désactivé tant que l'administrateur ne l'a pas activé |
| Proposer la pseudonymisation par défaut | oui |
| Cocher « Anonymiser le document » dans Ordalie au téléchargement | oui |
| Dossier du poste pour les documents sans dossier client (chemin absolu) | vide |
| Délai global par réponse | 15 minutes (de 1 à 60) ; jamais atteint « en partielle » pendant qu'Ordalie travaille |
| Délai d'inactivité (aucun changement dans Ordalie) | 3 minutes (de 1 à 30) |
| Attente de votre réponse à une question d'Ordalie | 120 minutes (de 10 à 1 440) ; ensuite, main rendue proprement |
| Confirmer avant chaque envoi vers Ordalie | **non** : une instruction explicite part directement |

Chaque changement est inscrit au journal d'audit. Ordalie n'est **jamais** employé pour un dossier réservé.

## 3. Connexion à Ordalie : par l'avocat, dans le navigateur supervisé

AxiorHub ne connaît pas le mot de passe d'Ordalie et **n'en saisit jamais**. Quand Ordalie demande de se connecter (ou affiche une
vérification anti-robot, une fenêtre système, ou une interface qui ne correspond plus à la recette), la **main revient à l'avocat**.
Deux voies :

1. **Adresse e-mail (recommandé)** : connectez-vous à Ordalie avec votre adresse e-mail **directement dans la fenêtre du navigateur
   supervisé**, puis cliquez sur **« Reprendre »** dans AxiorHub. Cela marche sans autre manipulation.
2. **Compte Google** : Google **refuse** les connexions dans un navigateur piloté (« Impossible de vous connecter — Ce navigateur ou cette
   application ne sont peut-être pas sécurisés »). AxiorHub ne contourne pas cette protection. Cliquez sur **« Se connecter dans une
   fenêtre normale »** (carte de la mission, sur la page du navigateur ou dans la fenêtre de l'agent) : la séance pilotée est mise en attente, le navigateur piloté se
   ferme, et le même navigateur s'ouvre avec **le même profil AxiorHub**, sans aucun pilotage, sur la page de connexion. Connectez-vous
   vous-même, **fermez cette fenêtre**, puis cliquez sur **« Reprendre »** : la séance pilotée repart avec le même profil, donc avec la
   session Ordalie ouverte.

La connexion reste valable d'une séance à l'autre (profil conservé). Le bouton « Se connecter dans une fenêtre normale » sert aussi pour
d'autres sites (portails) qui refusent les navigateurs pilotés ; il n'existe que sur le poste (Windows ou Ubuntu), une seule fenêtre à la
fois. Aucun contournement n'est tenté.

Le navigateur supervisé suit une **recette** qui reconnaît les boutons d'Ordalie par leur nom (« Envoyer », « Pièces jointes »,
« Nouveau projet », « Télécharger le document »…), jamais par leur position à l'écran, avec un rythme humain et une demande à la fois.

## 4. Confidentialité : ce qui part

Ordalie est un **service externe** : ce qui est autorisé quitte le cabinet.

- **La question** : envoyée telle que la trace la montre (et telle qu'elle est affichée avant « Autoriser » si la confirmation est
  réglée). Avec la pseudonymisation (réglée par défaut), les noms sont remplacés par des marqueurs ; la correspondance **reste dans
  AxiorHub** et sert à rétablir les noms dans la réponse lue. Seule la question est pseudonymisée.
- **Les pièces** : seulement si l'instruction les demande ; envoyées **telles quelles**, sans pseudonymisation (dix pièces au plus,
  50 Mo en tout). La trace les liste. N'en joignez que si c'est nécessaire.
- **Le projet Ordalie** porte la seule référence du dossier, jamais le nom du client.
- **« Anonymiser le document »** : option d'Ordalie, cochée selon le réglage du cabinet quand le document produit est exporté.
- Le socle « Valeurs et déontologie de l'IA » d'AxiorHub ne s'applique pas à Ordalie, qui garde ses propres consignes.

## 5. Où sont rangés les documents

Chaque document produit par Ordalie est intercepté par le navigateur supervisé (événement de téléchargement, pas la fenêtre « Enregistrer
sous ») et rangé par AxiorHub :

- dans le dossier du client, sous **« Pièces récupérées/Ordalie »** ;
- sans dossier : dans le dossier du poste indiqué dans les réglages s'il y en a un, sinon dans **« Téléchargements/AxiorHub/Ordalie »**
  (dossier Téléchargements de l'utilisateur du système, Windows ou Ubuntu, créé au besoin) ; jamais dans les données internes
  d'AxiorHub.

**Aucun fichier ne reste sous un nom illisible.** Tout téléchargement terminé pendant la séance (y compris un téléchargement lancé à la
main dans la fenêtre d'Ordalie, ou un second clic) est renommé d'après le nom proposé par le site (extension comprise ; à défaut,
extension déduite du contenu : .docx, .xlsx, .pptx ou .pdf), puis rangé au même endroit. Un fichier dont le contenu est déjà rangé
(même empreinte) n'est pas rangé une seconde fois ; sa copie temporaire est seulement effacée. Les copies temporaires orphelines sont
nettoyées à la fin de chaque séance. Un téléchargement déjà présent n'est jamais pris pour le document attendu.

Dans la fenêtre de l'agent, la carte de mission et la page du navigateur, chaque document montre **son nom, l'endroit où il est rangé**
et deux boutons : **« Ouvrir »** et **« Afficher dans le dossier »** (sur le poste : application par défaut et Explorateur / gestionnaire
de fichiers, seulement pour un document de votre demande et d'un type courant — Word, PDF, tableur, texte, image ; dans le dossier du
cabinet : téléchargement du fichier et emplacement dans Nextcloud).

Ordalie peut aussi ranger le document dans un de **ses** projets (mention « DOCX · 15,8 ko · projet » de la carte, gardée avec le
document) : ce n'est pas le rangement d'AxiorHub, qui reste celui du dossier AxiorHub.

Le nom est nettoyé, un fichier existant n'est jamais écrasé (suffixe ajouté), l'empreinte est notée, et le document est inscrit
**« à relire »** dans le registre des documents préparés. Rien n'est envoyé, déposé ni signé sans validation.

## 6. Réponses aux courriels par Ordalie (mission composée)

Exemples de phrases, dans la fenêtre de l'agent : « vérifie mes mails et rédige une réponse aux mails de mes clients d'aujourd'hui en
utilisant Ordalie », « réponds aux courriels de mes clients d'hier avec Ordalie », « … de la semaine … ».

**Ce qui ne part jamais.** Une phrase qui cite Ordalie ET demande d'agir sur vos courriels (mails, courriels, messages, boîte de
réception, « réponds aux … ») n'est **jamais** transmise telle quelle à Ordalie : votre compte Ordalie peut être relié à votre messagerie
(sources Outlook côté Ordalie) et Ordalie lirait alors vos courriels lui-même, hors du contrôle d'AxiorHub, sans pseudonymisation. Aucune
consigne envoyée à Ordalie ne lui demande de consulter ses propres sources de messagerie (une telle consigne est refusée, d'où qu'elle
vienne).

**Ce que fait AxiorHub à la place**, étape par étape :

1. **Sélection par AxiorHub** : courriels reçus aujourd'hui (ou « hier », « de la semaine ») dont l'expéditeur est un client ou un
   correspondant d'un dossier. Exclus et listés à part : dossiers réservés, courriels déjà traités ou répondus, courriels sans dossier.
   La liste s'affiche dans la fenêtre de l'agent et sur la page du navigateur (expéditeur pseudonymisé à l'affichage si le réglage le
   prévoit, objet, dossier) ; vous pouvez décocher un courriel. La mission part seule après quelques secondes, ou sur **« Lancer »** (pas
   de double validation ; le réglage « Confirmer avant chaque envoi vers Ordalie » s'applique à chaque envoi s'il est activé).
2. **Un courriel à la fois** : dans la conversation Ordalie du dossier (règle de continuation), AxiorHub envoie « Rédige une réponse au
   courriel suivant de mon client, pour le dossier … », le texte du courriel et un court contexte du dossier (référence, nature, client,
   échéances proches) — **tout pseudonymisé** par l'outil commun. Les pièces jointes des courriels ne partent pas. Les questions
   d'Ordalie vous sont relayées comme d'habitude.
3. **Brouillon** : la réponse est ré-identifiée localement (les vrais noms remis par AxiorHub), sa forme est ajustée aux règles
   d'écriture du cabinet (« Mon style », règles du cabinet) par le **modèle local**, sans changer le fond juridique, puis elle est
   **déposée en brouillon** dans votre messagerie, **en réponse** au courriel (même fil, objet « Re: »), par le chemin commun de dépôt
   (contrôles, vérification du brouillon). **Elle n'est jamais envoyée.** Le courriel est marqué « réponse préparée » avec la trace de ce
   qui est parti.
4. **Récapitulatif** (fenêtre de l'agent, page du navigateur, discussion de l'agent) : par courriel, « brouillon prêt » (lien vers le
   brouillon et vers « À relire ») ou le motif (dossier réservé, sans dossier, question d'Ordalie en attente, erreur) ; avancement
   « 3/7 ». **« Arrêter »** arrête après le courriel en cours. Un courriel en erreur passe au suivant ; il reste à traiter pour une
   prochaine mission.

## 7. Limites

- Essayé contre une **page Ordalie simulée** locale (tests automatiques et parcours P113o dans un vrai navigateur), jamais contre le vrai
  site. L'interface du vrai site a seulement été **relevée** (projet, carte du document, titre de la conversation) ; si elle change, la
  main revient à l'avocat.
- **« Télécharger le document »** est supposé donner le fichier directement ; la fenêtre « Exporter le document » et « Ouvrir dans
  l'éditeur » puis « Fichier › Télécharger » sont prévus en repli ; sinon, la main revient à l'avocat.
- Une demande à la fois (les suivantes en file) ; la durée dépend d'Ordalie (délais réglables, section 2). Si le navigateur piloté est
  resté ouvert, AxiorHub s'y reconnecte (même profil, session Ordalie gardée) ; la fermeture se fait par DevTools (« Browser.close »),
  jamais par un arrêt brutal, et jamais avec un profil temporaire.
- Relevés de structure du vrai site (étapes, questions, cartes de documents) reproduits dans la page simulée ; le découpage du texte de la
  réponse s'appuie sur ces libellés : un changement de présentation d'Ordalie peut laisser passer une ligne technique.

## Autres sites depuis la discussion (5.6.133)

- **Haiku, Hector AI** : « interroge Haiku sur… » prépare la demande. Le texte exact est montré, puis autorisé dans la page « Navigateur
  supervisé ». Au rangement, la case « Créer aussi un document Word » est disponible.
- **Site nommé** : « va sur www.exemple.test et relève les horaires », « utilise le navigateur pour… ». Ici, l'IA du cabinet choisit les
  gestes. Le programme recopie lui-même le texte des pages lues, attend la fin d'une réponse en cours de rédaction, puis rend le résultat
  dans la discussion et, si un document est demandé, en Word (« Pièces récupérées/Navigateur »).
- L'avocat se connecte toujours lui-même ; aucun mot de passe n'est saisi. Un envoi à un site demande son accord.
- Mesure avec une IA locale, sur un site fictif : `python scripts/mesure-navigation133.py --modele <nom>`.

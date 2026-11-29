# Open WebUI dans AxiorHub Pilote (5.6.113) — guide de l'administrateur

La 5.6.112 a mis l'Open WebUI du cabinet dans AxiorHub (page **Conversations IA**, onglet **Conversation IA** de chaque dossier) et l'a
réglé d'après AxiorHub : voir `docs/OPEN-WEBUI-5.6.112.md` pour l'installation (`install-openwebui.py`) et les réglages reportés. La
5.6.113 relie Open WebUI aux **comptes**, aux **dossiers** et aux **instructions données à l'agent**, et permet de le **mettre à jour**
depuis les Paramètres. Tout se fait par l'API d'Open WebUI ou par un service root du serveur : l'interface d'AxiorHub n'a jamais accès
à Docker.

Les exemples sont fictifs (dossier `DOS-001`, client `MARTIN`, avocate `DURAND`, adresses `@example.test`).

**Où se règle Open WebUI** : **Paramètres › Open WebUI** (rubrique réservée à l'administrateur, famille « IA et automatisations » du
menu des rubriques ; `/parametres?rubrique=openwebui`), sur le serveur comme sur le poste. Elle réunit l'adresse de l'instance et la
carte « Open WebUI du cabinet » : état et liaison, « Tester l'affichage », synchronisation, comptes, réglages, copie des instructions,
mise à jour et retour, mot de passe des administrateurs. Paramètres › Connexions n'en garde qu'un renvoi ; le bouton « Réglages » de la
page Conversations IA y mène. (5.6.112 : la carte n'était affichée que par l'ancienne page Paramètres du poste ; introuvable sur un
serveur.)

## 1. Comptes liés

Créer, changer de rôle, désactiver ou réactiver un compte d'AxiorHub fait la même chose dans Open WebUI, par un travail en file : un compte
d'AxiorHub n'échoue jamais à cause d'Open WebUI ; en cas de panne, de nouveaux essais espacés sont faits.

| Compte AxiorHub | Compte Open WebUI |
|---|---|
| administrateur | administrateur |
| avocat, assistant, autres rôles | utilisateur |
| désactivé | « en attente » (rien n'est supprimé) |

- Chaque compte reçoit sa **clé d'API Open WebUI**, gardée chiffrée par AxiorHub : la conversation propre à chaque dossier s'ouvre sans
  saisie.
- **Mot de passe** : quand une personne saisit son mot de passe d'AxiorHub (création, changement, mot de passe provisoire), il est
  recopié dans Open WebUI. Il est gardé chiffré jusqu'à la recopie, jamais écrit dans la file ni au journal ; un mot de passe saisi
  pendant une recopie est gardé pour la suivante.
- Un compte créé par « Synchroniser les comptes » avant que la personne ait saisi son mot de passe reçoit un mot de passe initial, montré
  une seule fois (page Conversations IA ou onglet d'un dossier), puis remplacé par son mot de passe d'AxiorHub au prochain changement.
- État de chaque compte et bouton **« Synchroniser les comptes »** : Paramètres › Open WebUI, carte « Open WebUI du cabinet ».

### Mot de passe des administrateurs : pas de recopie par défaut

**Open WebUI n'a pas de second facteur.** Un mot de passe d'administrateur volé y ouvrirait l'accès administrateur sans la double
authentification qu'AxiorHub exige. Par défaut, le mot de passe d'AxiorHub d'un **administrateur** n'est donc **pas** recopié :

- son compte Open WebUI reçoit un mot de passe propre, généré, montré une seule fois ;
- le bouton **« Nouveau mot de passe Open WebUI »** (carte Open WebUI, pour son propre compte) en crée un autre, par exemple si l'ancien
  mot de passe d'AxiorHub y avait été recopié pendant les essais ;
- la case « Recopier aussi le mot de passe des administrateurs dans Open WebUI » (déconseillée) rétablit la recopie ;
- le rôle actuel compte : une personne promue administrateur n'est plus recopiée, une personne rétrogradée l'est au prochain changement.

Les autres rôles gardent la recopie.

### Comptes existants et adresses

- Une adresse électronique ne peut servir qu'à **un seul compte** du cabinet (ni à l'adresse de récupération de l'administrateur
  « cabinet ») : une adresse en double donne « adresse en conflit », et rien n'est fait dans Open WebUI.
- Un compte Open WebUI qu'AxiorHub **n'a pas créé** n'est jamais modifié ni relié automatiquement : un administrateur d'AxiorHub le relie
  par **« Relier ce compte existant »**.
- Un compte **administrateur d'Open WebUI** n'est jamais rétrogradé ni réécrit automatiquement : l'administrateur confirme par
  **« Appliquer »**.
- Aucun compte n'est créé pour un membre Nextcloud qui n'a pas de compte dans AxiorHub (il ne serait pas suivi à son départ).

## 2. Réglages d'Open WebUI depuis les Paramètres

Paramètres › Open WebUI (administrateur) : réglages changés par l'API d'Open WebUI, **sans redémarrage**, sur une liste fermée :
inscription libre, rôle d'un compte inscrit librement (en attente ou utilisateur, jamais administrateur), clés d'API, partage avec la
communauté, notes sur les réponses, durée des sessions, droits par défaut (supprimer et exporter ses conversations, conversations
temporaires, recherche sur le web, interpréteur de code), modèle par défaut, voix de la lecture à voix haute.

- Seul le réglage choisi est modifié : l'objet complet est relu, puis relu après écriture pour vérifier.
- Un réglage changé directement dans Open WebUI depuis son affichage (ou depuis sa dernière application par AxiorHub) est signalé ; il
  n'est remplacé qu'en cochant **« Remplacer la valeur d'Open WebUI »** : rien n'est écrasé sans prévenir.
- Les choix faits ici ne sont pas défaits par la synchronisation automatique de la 5.6.112.

## 3. Conversations rattachées aux dossiers

Chaque personne a, dans Open WebUI, **un dossier Open WebUI par dossier AxiorHub** (créé automatiquement, nommé « référence - nom du
client », par exemple « DOS-001 - MARTIN ») et un dossier **« Général »** pour ce qui n'a pas de dossier. Ils sont créés et lus avec la
clé de la personne, jamais avec celle de l'administrateur.

Une conversation est rattachée à un dossier, du plus sûr au moins sûr :

1. créée par AxiorHub : **confirmée** ;
2. rangée dans le dossier Open WebUI du dossier : **confirmée** ;
3. ayant appelé l'outil AxiorHub pour ce dossier (le serveur revérifie que la personne y a accès) : **confirmée** ;
4. référence du dossier dans le titre ou le premier message : **seulement proposée** ; jamais sur un simple nom de client.

Un dossier que la personne ne peut pas lire n'est jamais proposé. Un balayage en arrière-plan, avec la clé de chaque personne, suit les
conversations nouvelles ou modifiées ; une conversation supprimée dans Open WebUI perd son rattachement.

**Correction** : dans l'onglet du dossier, « Pas ce dossier » (jamais reproposé) et « Rattacher à… » (dossiers accessibles seulement) ;
dans la page Conversations IA, rubrique « Non classées ». Après correction, la conversation est rangée dans le bon dossier Open WebUI
(« Général » après un rejet). Un rattachement fait à la main n'est jamais remplacé par un signal automatique.

## 4. Copie des instructions données à l'agent

Chaque instruction donnée à l'agent AxiorHub et sa réponse sont recopiées dans Open WebUI, avec la clé de leur auteur :

- dans une conversation dédiée au dossier, « Agent AxiorHub — DOS-001 - MARTIN », rangée dans le dossier Open WebUI du dossier ; sans
  dossier, « Agent AxiorHub — Général » ;
- et dans la conversation de travail du dossier (celle de la 5.6.112), relue juste avant l'écriture : ce que la personne y a écrit
  entre-temps n'est jamais perdu.

La copie est mise en file avec la réponse, sans appel réseau : la réponse de l'agent n'est jamais retardée. Un nouvel essai n'ajoute
jamais de doublon. Open WebUI injoignable : nouveaux essais (de 1 minute à 6 heures), abandon au bout de 48 heures ; la page
Conversations IA affiche « N échanges non reportés — Réessayer ». Supprimer ou purger une discussion annule ses copies en attente et
retire de la conversation celles déjà écrites ; une restauration ne les remet pas.

Activé par défaut ; l'administrateur peut le couper (case « Recopier les instructions dans Open WebUI » de la carte Open WebUI).

## 5. Mise à jour, retour arrière et réglages par l'environnement

Paramètres › Open WebUI (administrateur) :

- **Mettre à jour** : les versions proposées sont celles du catalogue livré avec AxiorHub (`openwebui-versions.json`), essayées avec
  AxiorHub, plus récentes que la version installée. Une version officielle plus récente **non essayée** peut être demandée, après un
  avertissement explicite à cocher : certaines fonctions (comptes, conversations des dossiers, copie des instructions) pourraient ne plus
  marcher. Jamais de passage à une version plus ancienne.
- Déroulement : sauvegarde des données d'Open WebUI, nouvelle version, réglage et contrôle des fonctions employées par AxiorHub ; si le
  contrôle échoue, retour automatique à l'ancienne version (l'ancien conteneur repart même si la restauration échoue, et l'échec est
  signalé).
- **Revenir à la version précédente** : restaure la sauvegarde prise avant la dernière mise à jour. Les données écrites dans Open WebUI
  depuis cette mise à jour sont perdues.
- **Redémarrer** : coupe les conversations en cours pendant une à quelques minutes.
- **Réglages par l'environnement** (liste fermée, ancien fichier remis en cas d'échec) : adresse publique, langue
  par défaut, lecture des conversations de tous par les administrateurs, export par les administrateurs, mode hors ligne, fuseau horaire,
  mémoire maximale du conteneur, nouvelle clé de session.

Une seule demande est traitée à la fois.

### Pilotage root : comment il est installé

L'interface dépose une **demande** ; un service root du serveur (`openwebui-root.py`, unités `axiorhub-openwebui-demande.path` et
`.service`) la traite en ne retenant qu'une liste fermée d'actions, puis écrit un état sans secret que la carte affiche.

- **Clé en main** : la mise à jour d'AxiorHub (`install.sh` ou paquet Debian) installe d'elle-même ce pilotage quand Open WebUI a été
  installé par AxiorHub (lanceur root, dossier des demandes, unités activées, anciens fichiers sauvegardés).
- Sinon (Open WebUI installé autrement), la carte l'indique : relancez sur le serveur
  `sudo python3 /opt/axiorhub-mail-agent/current/install-openwebui.py`.

Garanties : le lanceur et le code qu'il exécute doivent appartenir à root ; les dossiers sont ouverts sans suivre de lien ; une demande
remplacée par un lien, un dossier ou un tube nommé est écartée ; un verrou partagé empêche une mise à jour d'AxiorHub et une action sur
Open WebUI de se chevaucher.

## 6. Outil AxiorHub dans Open WebUI

L'outil AxiorHub (version 5.6.113) transmet la conversation et la personne qui l'utilise ; il agit avec **ses droits** pour toute la
requête (rôle, dossiers, dossiers réservés masqués). Une personne inconnue, désactivée ou absente est refusée ; un dossier auquel elle
n'a pas accès aussi. Ces informations ne sont crues qu'avec le jeton de service vérifié.

Le modèle « AxiorHub Avocat » reçoit en tête de son invite système le socle « Valeurs et déontologie de l'IA » (Paramètres › IA) ; un
changement de ce texte est reporté par la synchronisation.

## 7. Limites

- La mise à jour par le bouton n'a pas été essayée avec un vrai Docker ; réglages, rattachement et copie des instructions ont été essayés
  contre une instance d'essai Open WebUI 0.13.5.
- Open WebUI n'a pas de second facteur : gardez la recopie du mot de passe des administrateurs désactivée.

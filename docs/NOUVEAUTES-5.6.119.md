# Nouveautés de la 5.6.119

Cette version simplifie le moteur d'IA local du serveur (Unsloth en quelques clics, entraînement simplifié), contrôle les citations
avant de les montrer, permet de forcer un modèle, des compétences ou des connecteurs depuis la zone d'instruction, et apporte toutes
les corrections de l'audit de la 5.6.118. Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client
`DURAND`, adversaire `MARTIN`, sociétés `KERVILAC` et `ZORVAL`).

## Choisir soi-même l'IA, les compétences ou les connecteurs

Une **roue crantée**, à côté de « Envoyer l'instruction », ouvre trois rubriques :
- **IA** : « Automatique (recommandé) » ou un modèle activé (« Ollama | qwen3.8:27b », « Mistral | mistral-4 »…), avec la mention
  local ou externe ;
- **Compétences** : une ou deux compétences du cabinet ;
- **Connecteurs** : un ou plusieurs connecteurs MCP activés.

Le choix vaut **pour cette demande** (par défaut) ou **pour toute la conversation**. Une pastille sur la roue et une ligne sous
l'instruction rappellent ce qui est imposé. Seuls les choix permis pour le dossier sont proposés et le serveur revérifie tout à
l'envoi : jamais un modèle ou un connecteur externe sur un dossier confidentiel ou en mode « IA locale uniquement ». La relecture
garde son propre modèle. Si le modèle choisi ne répond pas, la mission attend avec « Réessayer » ou « Revenir au choix
automatique ». Réglage de l'administrateur : Paramètres › IA (tous les utilisateurs, les avocats seulement, ou personne).

## Unsloth en quelques clics sur le serveur

Sur un serveur installé par paquet, Paramètres › IA › Moteur local propose **Installer Unsloth** : AxiorHub détermine lui-même les
réglages (cartes graphiques, mémoire, modèle conseillé), installe, charge le modèle en vérifiant qu'il tient sur les cartes, mesure la
vitesse et propose d'utiliser Unsloth pour les rôles Rapide et Complexe. Des boutons d'entretien (Démarrer, Arrêter, Recharger sur
les cartes, Mettre à jour, Changer de modèle, Désinstaller) évitent toute commande à taper. Les mises à jour du serveur installent ce
pilotage automatiquement.

**Entraînement simplifié** : AxiorHub mesure d'abord si les cartes graphiques le permettent (« Entraînement possible », « Possible
avec réglage de compatibilité » ou « Impossible sur cette machine », avec la raison), puis « Activer l'entraînement » installe ce qu'il
faut. Il prépare des exemples anonymisés à partir des modèles d'actes, des trames et des corrections apprises du cabinet (cochés par
défaut ; les livrables validés sont à cocher par l'administrateur), entraîne la nuit (22 h – 6 h) ou tout de suite sur demande, compare
le résultat au modèle d'origine et ne propose de l'adopter que s'il fait mieux.

## Citations contrôlées et sources

- **Citations contrôlées avant restitution** : chaque référence citée par l'IA est cherchée dans les sources récupérées ; une décision
  ou un article introuvable n'est jamais présenté comme vérifié et apparaît dans « Ce qui n'a pas pu être vérifié ».
- **Un article à deux dates** : comparaison côte à côte d'un article de loi à deux dates.
- **Choix des sources par le code** : les sources sont choisies d'abord par des règles écrites, l'IA n'intervient qu'ensuite.
- **Service-Public et Annuaire de l'administration** en index local (Licence Ouverte 2.0, mention de la source) ; l'onglet Juridiction
  d'un dossier affiche les coordonnées de la juridiction.
- **Registres norvégien et tchèque**, **droit fédéral autrichien** : désactivés par défaut, activés par un administrateur.
- **LegalMCP** à côté de CourtListener pour le droit américain : installé par un administrateur à une version figée ; outils PACER
  désactivés jusqu'à un essai réel encadré.

## Le cabinet apprend de vos corrections

Quand vous validez un document que vous avez modifié, AxiorHub compare la version qu'il avait proposée et la vôtre. Une même
correction faite trois fois dans au moins deux dossiers devient une **règle proposée** dans « À retenir ? », avec ses exemples :
« Vous seulement », ou « Cabinet » si deux personnes l'ont faite. Retenue, elle s'applique aux rédactions suivantes. Les dossiers
réservés et la correspondance entre avocats n'en font jamais partie.

Les **compétences du cabinet** sont mieux retrouvées ; quand deux conviennent autant, l'assistant demande laquelle utiliser (la roue
crantée permet de la choisir).

## Navigateur supervisé plus sûr et plus rapide

- Chaque page attend une étape précise (page chargée, réseau au calme) ; une page trop lente donne « À reprendre », jamais « Terminé ».
- Sur un dossier confidentiel, tout ce qui n'est pas déclaré est refusé (cadres, nouveaux onglets, redirections), y compris quand vous
  prenez la main.
- **Mode léger** : images, polices et vidéos ne sont pas chargées pendant que l'agent agit.
- Une page publique d'un site qui le permet est **lue sans ouvrir le navigateur** ; page vide, page à script ou page de connexion :
  le navigateur prend le relais.
- **Enregistrer un parcours** (administrateur) : vous faites le parcours, AxiorHub en tire un brouillon de profil de site, jamais
  activé seul.

## Agenda, dossiers et formulaires

- Agenda › **Placer mes tâches** : vos tâches ouvertes proposées dans les créneaux libres de la semaine ; rien n'est réservé avant
  « Réserver ces créneaux ».
- Dossier › … › Exporter › **Carte mentale (Freeplane)** : parties, pièces, échéances, actes et notes (intitulés seulement).
- Dossier › … › Outils › **Impôt latent par enveloppe** (compte-titres, PEA, assurance-vie, PER) : estimation indicative calculée par
  le code, article appliqué à chaque ligne ; ce n'est pas un conseil fiscal.
- **Formulaires PDF sans champs** : AxiorHub repère les zones à remplir, vous les ajustez une fois, puis il remplit une copie depuis le
  dossier.
- **Export des traces** au format OpenTelemetry, en fichier local (aucun envoi).

## Accueil téléphonique avec Fonoster

Un nouveau réglage permet de remplacer Twilio par **Fonoster**, installé sur le serveur du cabinet et raccordé à une ligne SIP
(par exemple chez OVH). Même accueil qu'avec Twilio, aucun enregistrement d'appel, identifiants SIP saisis dans Paramètres et rangés
au coffre. Le raccordement est décrit dans `docs/FONOSTER.md` ; l'essai réel se fera avec la ligne du cabinet.

## Un assistant plus léger

La réponse s'affiche directement dans la carte ; « Sources » et « Comment la réponse a été préparée » sont de petits liens sur une
seule ligne, et « Annuler la mission » disparaît dès que la réponse est prête. Quand une lecture n'a pas pu aller jusqu'au bout, un
bouton **Réessayer** renvoie la même demande. Sous l'instruction, les boutons deviennent des icônes avec une bulle d'aide (joindre des
documents, joindre une image, conversation vocale, question générale, roue crantée) et l'envoi se fait par le bouton rond à flèche
(ou Ctrl+Entrée). « Nouvelle discussion » est mise en avant en haut du volet. Le contraste de tous les boutons est contrôlé en mode
clair et en mode sombre.

**« Quel est le dernier courriel reçu dans le dossier … ? »** : AxiorHub cherche parmi les courriels déjà classés dans ce dossier et
répond en une phrase (date, expéditeur, objet), même si ce courriel date de plusieurs semaines ; il ne relit plus toute la boîte de
réception. Si aucun courriel n'est encore classé dans le dossier, il le dit tout de suite.

## Écrans plus clairs

Chaque carte n'a plus qu'**une action principale** (Relire, Compléter ou Reprendre) ; les autres actions sont dans « Autres actions ».
Les détails techniques sont repliés, et un même document porte la même référence « Réf. » partout (Aujourd'hui, Courriels, Produire,
dossier).

## Serveur plus stable

- Sur un serveur Linux, la base n'est plus préparée de nouveau à chaque ouverture (moins d'écritures et de verrous).
- Mémoire de l'interface surveillée et bornée ; connexion qui reste possible quand la base est occupée (« Le serveur est très
  chargé : réessayez dans un instant »).
- Devis et factures : bouton « Vérifier chez le prestataire » (le brouillon est-il toujours un brouillon, pour le même client ?).

## Corrections de l'audit de la 5.6.118

Compte désactivé ou droit retiré relus avant chaque écriture d'un devis, dépôt et validation soumis à leurs propres droits,
préparation annulée affichée comme telle avec reprise, SIREN contradictoire refusé au rapprochement, PDF supprimé ou remplacé refusé à
la validation, source introuvable signalée « à vérifier ».

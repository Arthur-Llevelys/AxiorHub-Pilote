# Nouveautés de la 5.6.120

Cette version simplifie la configuration de la messagerie et des agendas, prépare l'envoi Microsoft 365 sans mot de passe, ajoute le
profil Québec, l'espace client (version serveur), la « Situation du cabinet », les modèles de mission et un secrétariat téléphonique
à règles, et mesure ce que le logiciel fait sans IA et sans Internet. Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs
(dossier `DOS-001`, client `DURAND`, adversaire `MARTIN`, sociétés `KERVILAC` et `ZORVAL`).

## Messagerie et agendas sans réglages techniques

- **Adresse et mot de passe suffisent** : AxiorHub trouve les serveurs de messagerie (fournisseur connu, configuration publiée par
  votre domaine, DNS), les teste avant d'enregistrer et dit d'où vient le réglage. En cas d'échec, le formulaire est prérempli avec
  le motif en clair.
- **Microsoft 365 et Outlook.com** : l'envoi et la lecture passent par la connexion Microsoft, sans mot de passe. Un réglage par mot
  de passe affiche un avertissement, car Microsoft coupe cet envoi par défaut.
- **Agenda Nextcloud** : la connexion se fait sur la page de votre Nextcloud, double authentification comprise ; AxiorHub reçoit un
  mot de passe d'application que vous pouvez révoquer.
- **Google et Microsoft** : assistants pas à pas pour créer l'application du cabinet, chaque étape vérifiée avant la suivante.

## Produire, missions et documents de procédure

- **Produire en cartes** : « Que voulez-vous rédiger ? » présente les actes par familles de cartes ; les questions se posent en
  cartes, puis un récapitulatif lance la mission. L'assistant voit l'écran et propose des valeurs à retenir, que vous confirmez.
- **Missions guidées** : chaque modèle de mission montre l'objectif, ce qui manque, les travaux prêts et la prochaine action. Les
  parcours Prospect, Conseil et Contentieux sont qualifiés ; les modèles métier (prud'hommes, désordres après travaux) restent
  expérimentaux.
- **Documents de procédure depuis l'assistant** : « Analyse ces documents, note les dates dans mes agendas et prépare les courriels au
  client et au dominus litis » : dates sourcées, plusieurs agendas, brouillons relus ; rien ne part sans vous.
- **De la demande au règlement** : la carte de mission montre l'accord d'honoraires, la version remise, la facture, le règlement et ce
  qui reste dû.

## Situation du cabinet et Situation du dossier

Dans Aujourd'hui, la **Situation du cabinet** réunit les dossiers qui demandent une intervention, les prochaines échéances, les
engagements envers les clients et les travaux prêts, avec une vue détaillée. Chaque fiche de dossier a sa **Situation du dossier**.
Quatre actions : Préparer une synthèse, Organiser un relais, Transmettre un dossier à un confrère (accès limité à ce dossier),
Consulter les interventions réalisées. Préparer une absence reste possible.

## Espace client (version serveur)

Depuis la fiche du dossier, **Inviter le client** : courriel relu avant envoi, lien à usage unique valable 48 heures, compte nommé et
double authentification obligatoire. Le client voit où en est son dossier, ce qu'il doit faire, les documents publiés (une version
exacte, jamais le projet interne), et peut déposer les pièces demandées ou laisser un message écrit ou vocal, transcrit sur le serveur
du cabinet. **Voir comme ce client** montre exactement ce qu'il voit. Rien de ce que dit le client n'entre dans les faits du dossier
sans votre décision.

## Profil Québec

Le droit du cabinet et celui de chaque dossier sont choisis séparément, jamais déduits de la langue ni de l'adresse. Le profil adapte
identités (NEQ, numéros fédéraux), vocabulaire, formats, fuseau et contrôles (aucune facture canadienne bloquée faute de SIREN).
Délais avec leur source et leur période d'application ; états d'un acte jusqu'à « accepté » ; bibliothèque d'actes avec relecteur
identifié ; TPS, TVQ et TVH selon le lieu de fourniture ; avance distinguée d'un règlement ; fidéicommis par relevé et export ;
Loi 25 (responsable, EFVP, communication hors du Québec, registre des incidents). Les modèles québécois restent à faire relire par des
professionnels du Québec.

## Accueil téléphonique

Une seule carte **Accueil téléphonique** dans Paramètres › Connexions (Twilio ou Fonoster) ; AxiorHub génère lui-même le jeton de
liaison. Le **standard** répond par règles écrites : annonce de l'assistante automatique, urgences, créneau proposé « à confirmer »,
message transcrit et rattaché au dossier par un geste. Il n'a pas encore été essayé sur une ligne réelle : un appel d'essai est à
faire par le cabinet avant de l'utiliser.

## Plusieurs postes, méthodes du cabinet et preuves mesurées

- **Plusieurs postes sans serveur** : poste de secours, remplacement d'un poste, sauvegarde sur disque externe ou NAS. La procédure
  d'essai sur deux postes est fournie.
- **Méthodes du cabinet** : export et import en aperçu des barèmes, modèles et parcours ; un paquet importé reste expérimental jusqu'à
  votre relecture.
- **Sans IA et sans Internet** : une recette mesurée met l'IA en pause et coupe le réseau ; sous Windows, les huit fonctions locales
  (dossiers, documents, édition, classement, agenda, facturation, OCR, index) restent disponibles ; les recherches distantes disent
  clairement qu'elles sont indisponibles. La procédure pour Ubuntu est fournie (`docs/RECETTE-HORS-LIGNE-5.6.120.md`).
- **Banc de missions** : des cas fictifs réservés à l'évaluation mesurent chaque mission ; une mission qui échoue trop souvent repasse
  « expérimentale ».

## Avatar sur Aujourd'hui

Une carte à côté de la météo montre l'avatar : un clic lance la conversation vocale, un second l'arrête ; un témoin indique en texte
et en couleur si le micro écoute. Le micro ne démarre jamais seul.

## Corrections

Toutes les corrections de l'audit de la 5.6.119 (redirections contrôlées, apprentissage arrêté si un filtre manque, fichiers
d'entraînement lus par un lecteur qualifié, aucune adoption sur une comparaison vide, créneau passé non réservable, délai de lecture
borné), ainsi que des corrections de traduction et d'affichage.

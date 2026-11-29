# Nouveautés de la 5.6.113 pour les utilisateurs

Une page pour l'essentiel. Le détail est dans `CHANGELOG.md` ; Open WebUI dans `docs/OPEN-WEBUI-5.6.113.md`, Ordalie dans
`docs/ORDALIE.md`, la traduction en direct dans `docs/POLYTALK-ESSAI.md`. Exemples fictifs (dossier `DOS-001`, client `MARTIN`).

## Présentation « Épuré »

AxiorHub adopte par défaut un style plus sobre (police Inter, gris neutres, boutons noir et blanc). Pour retrouver la présentation
d'avant : **Mon compte › « Classique »** (ou Paramètres › Apparence). Votre choix l'emporte sur celui du cabinet.

## Notes, depuis Aujourd'hui

- L'icône **« Notes »**, à côté de « Pause », ouvre une fenêtre flottante qui laisse la page utilisable : déplacez-la, agrandissez-la,
  elle se retrouve à la même place la fois suivante.
- La note s'enregistre toute seule. Rattachez-la à un dossier (elle est alors partagée avec les personnes qui voient le dossier) ou
  cochez **« Note privée »** ; sans dossier, elle reste personnelle.
- **Historique** (recherche sans tenir compte des accents) et **versions** : revenez à une version ancienne si besoin.
- Tapez **« / »** en début de ligne pour une question préenregistrée à l'IA (/résumer, /points à vérifier, /actions, /questions au
  client, /chronologie) ; la réponse n'est insérée que si vous cliquez.
- **« Lire par l'IA »** propose des faits et préférences à retenir (« Retenir » ou « Écarter ») ; **« Écouter »** lit la note à voix haute.
- Notes vocales, documents et images joints, schémas (Excalidraw). **« Ranger dans le dossier »** (Word), **« Enregistrer en
  Markdown »**, **« Ajouter à la note commune »** du dossier.

## Réunions

- Avant tout enregistrement, cochez **« Les participants ont été informés de l'enregistrement »** (article 226-1 du code pénal) :
  sans cette case, l'enregistrement ne démarre pas. La même case est demandée pour la traduction en direct.
- Toutes les fonctions › Agenda et tâches › **Réunions** : enregistrez une réunion depuis le navigateur (micro, et le son d'un onglet
  pour une visioconférence) ou importez un fichier audio ; rattachez-la à un dossier ; prenez des notes horodatées pendant
  l'enregistrement.
- À « Terminer », la **transcription** se fait sur le serveur du cabinet, morceau par morceau (l'avancement s'affiche) ; un morceau qui
  n'est pas arrivé est renvoyé automatiquement.
- Le **compte rendu** (résumé, décisions, actions, échéances proposées) est rédigé par le modèle local seulement, même si le cabinet
  autorise un modèle externe ailleurs. Relisez-le, corrigez-le, validez-le, puis rangez-le dans le dossier (Word). Aucune échéance n'est
  inscrite à l'agenda sans votre décision ; les intervenants ne sont pas identifiés.
- Vos réunions sont privées. L'audio est gardé jusqu'à « Supprimer l'audio » ; une réunion sans nouveau son depuis 7 jours devient
  « abandonnée » (vous pouvez transcrire ce qui a été reçu) ; son audio est alors signalé « à examiner », jamais effacé sans décision.

## Fenêtre de l'agent

- Historique : **« Supprimer »** une discussion (elle va dans la **Corbeille**, d'où on peut la restaurer jusqu'à sa purge) ; supprimer
  efface aussi ce que le modèle en avait retenu.
- **« Continuer ici »** reprend une ancienne discussion dans la fenêtre, dans le même dossier. Changer de dossier ouvre une nouvelle
  discussion.
- « Effacer l'affichage » vide seulement l'écran : rien n'est supprimé.

## Valeurs et déontologie de l'IA

Toutes les IA employées par AxiorHub reçoivent en tête de leurs consignes le serment de l'avocat — « Je jure, comme avocat, d'exercer mes
fonctions avec dignité, conscience, indépendance, probité et humanité. » — et ses cinq engagements, appliqués au travail pour le cabinet :
défendre les intérêts du client du cabinet, jamais ceux de l'adversaire, avec la considération due à chacun. L'IA n'est pas avocat et ne
prête pas serment : elle travaille au service d'un avocat qui y est tenu.

Le texte est réglé par l'administrateur dans **Paramètres › IA › « Valeurs et déontologie de l'IA »** (« Rétablir le texte par défaut »
le remet). Il s'applique aussi au modèle « AxiorHub Avocat » d'Open WebUI.

## Données personnelles (RGPD), pour l'administrateur

- **Paramètres › Données et conservation** : une durée indicative par catégorie de données. À l'échéance, AxiorHub **signale** les
  données à examiner ; il ne supprime rien de lui-même. Supprimer ou anonymiser demande votre confirmation expresse. Les dossiers et
  leurs pièces ne sont jamais proposés à la suppression. La purge automatique existe par catégorie, décochée par défaut.
- **Données d'une personne** : retrouver ce qu'AxiorHub garde sur une personne, l'exporter, et seulement après un aperçu et votre
  confirmation, l'effacer ou l'anonymiser.
- **Sous-traitants et envois vers l'extérieur** : les services externes activés et le journal de ce qui leur est envoyé (date,
  service, volume, dossier ; jamais le contenu).
- Modèles à adapter par le cabinet : registre des traitements, analyse d'impact, clause d'information pour la lettre de mission.

## Selon les réglages du cabinet

- **Traduction en direct (essai)**, si l'administrateur l'a activée : traduction phrase par phrase avec PolyTalk ; elle ne remplace pas
  un interprète.
- **Ordalie**, si l'administrateur l'a autorisé : « Demande à Ordalie… », « Compare avec Ordalie… » dans la fenêtre de l'agent ou la
  page « Navigateur supervisé » : la demande part et se suit dans une carte (question d'Ordalie, réponse, sources, documents) ; la
  connexion à Ordalie se fait par vous dans la fenêtre du navigateur (avec un compte Google : « Se connecter dans une fenêtre
  normale »). Les documents produits par Ordalie sont rangés dans Téléchargements › AxiorHub › Ordalie.
- **Réponses aux courriels du jour par Ordalie** : « réponds aux courriels de mes clients d'aujourd'hui avec Ordalie », dans la fenêtre de l'agent, prépare une
  réponse par courriel et la dépose en **brouillon** dans la messagerie ; rien n'est jamais envoyé, chaque brouillon est à relire.

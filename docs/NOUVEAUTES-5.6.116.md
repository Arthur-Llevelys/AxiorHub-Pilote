# Nouveautés de la 5.6.116

Les courriels s'ouvrent tous, les réponses proposent de vraies dates tirées de votre agenda, vos dossiers se retrouvent dans
Open WebUI, et la page Courriels est plus simple. Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`,
client `MARTIN`).

## Les gros courriels s'ouvrent

Un courriel accompagné de pièces lourdes (PDF scannés, photos) s'ouvre désormais toujours : le texte s'affiche aussitôt, les pièces
jointes sont listées avec leur taille et chacune s'ouvre quand vous cliquez dessus. Un message très long s'affiche avec la mention
« Courriel très long : début affiché ».

## Les courriels faits d'images s'affichent

Les lettres d'information composées d'une image ne laissent plus un cadre vide. Une image bloquée (pour protéger votre vie privée)
laisse un emplacement « Image bloquée — Afficher les images ». Le texte caché, qui sert parfois à tromper l'IA, est toujours retiré.

## Proposer des rendez-vous

Dans un courriel, **Répondre ▾ › Répondre avec l'IA** ouvre une petite fenêtre :
- **Proposer des rendez-vous** ;
- **Accuser réception** ;
- **Demander des pièces** ;
- **Répondre à la question** ;
- ou votre consigne libre.

Quand la réponse doit proposer des dates (ce choix, votre consigne ou la demande du correspondant), AxiorHub lit tous vos agendas
et propose trois créneaux libres : du lundi au vendredi, de 9 h à 12 h et de 14 h à 18 h, d'une heure, au plus tôt le lendemain,
sur les dix jours suivants.
- Aucun créneau ne chevauche un rendez-vous, une audience ou une échéance ; une journée entière (congé, audience à l'extérieur)
  bloque toute la journée.
- Un créneau déjà proposé à quelqu'un d'autre, dans un brouillon en attente, n'est pas proposé une seconde fois.
- Dans À relire : « Créneaux proposés : … — vérifiés dans votre agenda à … ».
- Au moment de l'envoi, les créneaux sont vérifiés de nouveau ; si l'un d'eux a été pris entre-temps, l'envoi est retenu.
- Si l'agenda ne peut pas être lu, aucune date n'est proposée et le brouillon le dit.
- Rien n'est inscrit dans votre agenda avant l'accord de votre correspondant.

Vos horaires se modifient dans **Paramètres › Agenda**.

## Vos dossiers dans Open WebUI

Chaque dossier en cours apparaît comme projet dans Open WebUI (« DOS-001 - MARTIN »). Ses instructions sont remplies par AxiorHub :
référence, client, partie adverse, juridiction, prochaines échéances, et la consigne d'utiliser l'outil AxiorHub pour les pièces,
l'agenda et les courriels du dossier. Ce que vous écrivez vous-même dans les instructions du projet est gardé.
- Aucune pièce n'est copiée dans Open WebUI : l'IA les lit à la demande, par l'outil AxiorHub.
- Aucun projet n'est jamais supprimé par AxiorHub.
- Une conversation déplacée dans un autre projet suit le dossier correspondant.
- L'administrateur peut couper cette création dans **Paramètres › Open WebUI**.

## Une page Courriels plus simple

- La barre du courriel tient sur une ligne : **Répondre ▾**, **Transférer**, **Classer…**, **Archiver**, **Supprimer**, **Plus ▾**.
- **Classer…** remplace la recherche de dossier, « Déplacer… » et « Sous-dossier client ».
- La liste ne montre plus « Ignoré » sur chaque ligne ; seuls les états utiles restent (À examiner, Brouillon prêt, Attention).
- **Filtrer ▾** regroupe « Dans », le tri et les filtres ; « Traiter (IA) » n'apparaît qu'avec des courriels cochés.
- « Envois programmés » est rangé sous « Envoyés ».
- La colonne des dossiers s'élargit à la souris ; le nom entier s'affiche au survol.
- Les messages d'erreur sont écrits en clair, avec la marche à suivre.

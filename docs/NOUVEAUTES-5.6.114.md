# Nouveautés de la 5.6.114

Corrections relevées après la 5.6.113, et Open WebUI installable sur le poste. Le détail est dans `CHANGELOG.md`. Les exemples sont
fictifs (dossier `DOS-001`, client `MARTIN`).

## Open WebUI plus rapide et mieux réglé (administrateur)

Paramètres › Open WebUI :

- **Outil « AxiorHub essentiel »** : 15 fonctions (dossiers, courriels à traiter, échéances, agenda, recherche, synthèse d'un
  dossier, brouillon, tableau de bord) au lieu de 111. Il est attaché par défaut au modèle « AxiorHub Avocat ». Le modèle a ainsi
  8 fois moins de description à lire à chaque message. L'outil complet reste installé et peut être ajouté à une conversation.
- **Réponses de l'outil courtes** : 20 éléments au plus par liste, avec « N autres » et la façon de voir la suite. Un appel ne
  dure jamais plus de 60 s.
- **Modèle par défaut** : choisissez le modèle de base d'« AxiorHub Avocat » (par exemple qwen3.8:27b). La case « Imposer
  “AxiorHub Avocat” comme modèle par défaut pour tout le cabinet » remplace le modèle par défaut d'Open WebUI. Tant qu'elle n'est
  pas cochée, AxiorHub ne touche pas au modèle choisi dans Open WebUI.
- **Dictée d'Open WebUI** : modèle de transcription « base » par défaut, « small » au plus sans carte graphique. Le bouton
  « Tester la dictée d'Open WebUI » mesure la durée sur un court son de test.
- **« Tester l'affichage »** :
  - il propose une seule ligne `CONTENT_SECURITY_POLICY="frame-ancestors 'self' …"` avec toutes les adresses d'AxiorHub (serveur
    et postes), à coller telle quelle dans la configuration d'Open WebUI ; cette directive remplace la liste entière ;
  - il signale aussi un formulaire de connexion coupé dans Open WebUI (Administration › Réglages › Authentification).

## Open WebUI sur ce poste (Windows 11, Ubuntu 24.04)

Paramètres › Open WebUI › « Open WebUI sur ce poste » (administrateur du poste) :

1. **Installer** : le bouton indique d'abord la taille (environ 3,7 Go sous Windows), la durée (quelques minutes), la mémoire
   (environ 1 Go en marche) et les téléchargements. Rien ne part avant « Confirmer l'installation ». Open WebUI est installé en
   version 0.13.5, dans le dossier de données d'AxiorHub.
2. **Choisir** : « Open WebUI du cabinet (serveur) » ou « Open WebUI de ce poste ». Vous pouvez revenir en arrière ; les
   conversations de chaque côté sont gardées.
3. **Utiliser** : Conversations IA ouvre l'Open WebUI du poste, connecté automatiquement. Son outil interroge l'AxiorHub **du
   poste** : courriels, dossiers et notes de ce poste.
4. **Mettre à jour** : si la nouvelle version ne démarre pas, l'ancienne est remise automatiquement.
5. **Désinstaller** : seulement après confirmation. Les conversations sont gardées, sauf si vous cochez leur suppression ; elles
   sont alors exportées d'abord.

## Synchronisation des conversations vers le cabinet

Avec l'Open WebUI du poste, vos conversations sont recopiées automatiquement dans l'Open WebUI du cabinet, dans votre compte :

- à la fin de chaque réponse, et au plus tard toutes les 5 minutes ; hors connexion, elles attendent et partent au retour du
  réseau ;
- une conversation rattachée à un dossier est rangée dans le dossier Open WebUI du cabinet (référence et client) ;
- jamais de doublon : une conversation déjà recopiée est mise à jour ;
- les conversations d'un dossier réservé ne sont jamais recopiées, sauf réglage exprès de l'administrateur ;
- les pièces jointes ne sont pas recopiées ;
- supprimer une conversation sur le poste ne supprime pas sa copie du cabinet, sauf si vous cochez « Supprimer aussi la copie du
  cabinet » ;
- chaque envoi figure au journal des envois vers l'extérieur (date, volume, dossier ; jamais le contenu) ;
- l'état (dernière synchronisation, envois en attente, erreurs) et « Synchroniser maintenant » sont dans Paramètres › Open WebUI.

Il faut une clé d'API Open WebUI du cabinet pour la personne. AxiorHub la crée à la première ouverture de Conversations IA avec
l'Open WebUI du cabinet.

## Autres corrections

- **Page Dossiers** : une adresse contenant `?p=…` ne provoque plus l'écran « Interface indisponible ».
- **Icône dans la barre des tâches** : elle reste celle d'AxiorHub sur la fenêtre et sur le raccourci épinglé. Si une épingle
  ancienne reste blanche, retirez-la puis réépinglez-la une fois.
- **Talk sur un poste** : il s'ouvre dans sa propre fenêtre, au lieu d'un cadre refusé par Nextcloud.
- **Aujourd'hui › Suivi des dossiers** : une liste vide est repliée sur une ligne.
- **Serveur** : les appels de l'outil Open WebUI ne peuvent plus bloquer l'interface (6 à la fois au plus, 45 s au plus par
  appel). « État du système » montre les requêtes en cours et le contrôle d'intégrité des bases.
- **Connecteur Claude** : deux demandes simultanées ne peuvent plus donner la même étiquette à deux personnes.

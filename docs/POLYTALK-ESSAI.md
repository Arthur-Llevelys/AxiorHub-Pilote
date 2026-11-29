# Traduction en direct (essai) — PolyTalk

AxiorHub 5.6.113 (lot 10). Essai encadré décidé par le cabinet (décision 11 du cahier des charges de la 5.6.113) : traduction de la parole,
phrase par phrase, avec PolyTalk CE, logiciel libre (AGPL-3.0, PolyTalkIO/polytalk), installé à part sur le serveur du cabinet.

> Traduction automatique : elle ne remplace pas un interprète. Chaque phrase est à vérifier. L'avertissement est affiché en permanence
> dans la page.

## Ce que fait l'essai

- Page « Traduction en direct (essai) » dans « Toutes les fonctions » (famille Visioconférence et appels), **visible seulement** quand
  l'administrateur l'a activée et que PolyTalk est installé sur le serveur. Désactivée par défaut.
- Choix des deux langues ; la personne parle (15 secondes au plus par phrase) ; la page affiche la phrase reconnue et sa traduction, côte à
  côte.
- « Enregistrer la trace bilingue dans le dossier » : document Word rangé dans le dossier choisi (droits du dossier vérifiés, aucun
  doublon en cas de reprise) ; les phrases de la séance sont ensuite effacées. « Effacer la séance » les efface sans rien ranger.

## Conception : pourquoi AxiorHub est le seul client de PolyTalk

PolyTalk n'a **aucune authentification** ; il ne vérifie que l'origine des connexions (`ALLOWED_ORIGINS`). Son interface temps réel est
une WebSocket (`/api/ws/translate`). Le serveur web d'AxiorHub (waitress) ne sait pas servir de WebSocket, et faire passer la WebSocket
par Apache directement vers PolyTalk la mettrait hors de l'authentification d'AxiorHub (Apache ne connaît pas les sessions d'AxiorHub).

Version retenue, la plus simple qui reste sûre :

1. PolyTalk écoute sur **127.0.0.1** seulement ; ses services internes (reconnaissance vocale, synthèse) ne sont pas publiés du tout.
   **PolyTalk n'a pas d'authentification** : tout compte local du serveur (toute personne ou tout programme qui peut ouvrir une connexion
   sur ce serveur) peut le joindre sur 127.0.0.1. Réservez l'accès au serveur aux administrateurs, comme pour les autres services locaux.
2. Le navigateur n'ouvre **jamais** de connexion vers PolyTalk. Il envoie chaque phrase (WAV 16 kHz mono) à AxiorHub, par une requête
   authentifiée (session, rôle, jeton CSRF).
3. AxiorHub ouvre alors, sur 127.0.0.1, la WebSocket de PolyTalk, envoie l'audio en PCM 16 bits par trames de 100 ms, puis
   `{"type": "end"}`, lit la transcription et la traduction, et ferme la connexion.

AxiorHub rend la phrase dès que la transcription finale et la traduction sont arrivées, sans attendre la fin de la connexion ; une seule
échéance de 30 secondes couvre toute la phrase, et ce qui a déjà été reçu (par exemple la transcription seule) est affiché au lieu
d'être perdu.

Conséquences assumées pour un essai : la traduction arrive à la fin de chaque phrase (pas en continu) ; la voix de synthèse de PolyTalk
n'est pas relayée (affichage en texte seulement).

## Données

- Reconnaissance vocale : faster-whisper, dans un conteneur de PolyTalk, sur le serveur.
- Traduction : le modèle local d'AxiorHub, par Ollama sur le serveur (API compatible OpenAI). Aucune donnée ne part chez un fournisseur.
- Contexte visuel de PolyTalk (lecture d'une capture d'écran) : **désactivé**.
- Transcription et synthèse **forcées** sur les services locaux de PolyTalk (`WHISPER_BASE_URL=http://stt:8000`, sans clé), quels que soient
  les réglages de l'exemple fourni par le projet.
- Réseaux fermés : les services de PolyTalk ne sont reliés qu'à un réseau Docker `internal` (aucune sortie) ; seul le conteneur
  `polytalk` est aussi relié à un pont sans traduction d'adresse vers le serveur (Ollama, publication sur 127.0.0.1) : aucun paquet ne sort
  vers Internet. Au premier lancement seulement, un démarrage de préparation, avant toute activation dans AxiorHub, télécharge les modèles
  de reconnaissance et de voix ; ensuite PolyTalk est redémarré réseaux fermés.
- Fichiers audio produits par PolyTalk : en mémoire seulement (tmpfs), effacés à chaque arrêt ; `save_media: false`.
- Phrases de la séance : gardées pour la personne dans AxiorHub jusqu'au rangement ou à « Effacer la séance » ; durée indicative de
  24 heures, puis signalées à examiner à l'administrateur (Données et conservation), jamais effacées seules sauf purge cochée par lui. La trace
  rangée est un document du dossier, comme les autres (export et sauvegarde du cabinet).

## Installation (administrateur, en root, sur le serveur)

```
sudo git clone https://github.com/PolyTalkIO/polytalk /opt/polytalk     # vérifiez la version clonée (étiquette, révision)
sudo python3 install-polytalk.py --source /opt/polytalk                 # --modele <modèle Ollama> si besoin
```

Le script ne télécharge rien lui-même : il construit les conteneurs depuis le dépôt cloné, avec un fichier de surcharge
(`/etc/axiorhub-mail-agent/polytalk-compose.override.yml`) qui applique les réglages ci-dessus, vérifie `GET /api/health`, puis écrit
`/etc/axiorhub-mail-agent/polytalk.json` (port, révision, date), seul fichier lu par AxiorHub. Il n'est jamais lancé depuis l'interface
web ni par les essais automatiques.

Exigences : Docker, Docker Compose 2.24.4 ou plus, Ollama joignable depuis les conteneurs (`host.docker.internal:11434`, comme pour
Open WebUI). Postes Windows : non concernés (essai réservé au serveur).

Ensuite, dans AxiorHub : Paramètres › IA et automatisations › « Traduction en direct (essai) » : « Tester PolyTalk », puis « Activer la
page ». Retrait : `sudo python3 install-polytalk.py --retirer`, puis désactiver la page.

## Limites connues de l'essai

- Une phrase à la fois, 15 secondes au plus ; la latence dépend du serveur (reconnaissance, puis modèle local).
- Pas de voix de synthèse dans AxiorHub ; pas d'identification des intervenants.
- Non essayé contre un vrai PolyTalk : les essais automatiques emploient un serveur PolyTalk simulé.
- Qualité non garantie : le projet PolyTalk est jeune (dernière activité constatée en juillet 2026). La décision de garder ou non la
  fonction se prend après l'essai, selon la qualité constatée sur des échanges fictifs.

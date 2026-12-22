# Serveur minimal : AxiorHub en une commande (5.6.129, lot SV)

Le serveur est **facultatif** : AxiorHub Pilote fonctionne sur un poste seul, puis sur des postes reliés (réseau local ou
Tailscale). Si le cabinet veut un serveur, le serveur minimal est le chemin conseillé : **AxiorHub seul**, en HTTPS automatique,
avec une sauvegarde chaque nuit. Ni Nextcloud, ni OnlyOffice, ni Apache, ni webmail ne sont imposés.

| | Serveur minimal (ce document) | VPS complet ([INSTALLATION-VPS.md](INSTALLATION-VPS.md)) |
|---|---|---|
| Démarré par défaut | AxiorHub + Caddy (HTTPS) | AxiorHub, Nextcloud, MariaDB, Redis, Roundcube, OnlyOffice, Apache |
| Noms DNS à créer | 1 | 4 |
| Mémoire | 2 Go minimum, 4 Go conseillés | 8 Go minimum |
| Disque | 10 Go libres minimum, 20 Go conseillés | 80 Go minimum |
| Nextcloud, OnlyOffice | options, ajoutables plus tard | inclus |
| Apache | seulement s'il existe déjà | obligatoire |

## Avant de commencer

1. Un serveur **Debian 12** ou **Ubuntu 22.04 / 24.04** (processeur x86_64 ou ARM 64 bits), 2 Go de mémoire au moins (4 Go
   conseillés), 20 Go de disque libre. Docker n'a pas besoin d'être installé : la commande le propose.
2. Un nom pour le serveur dans le domaine du cabinet, par exemple `axiorhub.<domaine-du-cabinet>`, et chez le gestionnaire du domaine
   un **enregistrement DNS A** de ce nom vers l'adresse publique du serveur (indiquée par l'hébergeur). C'est la seule démarche
   extérieure ; si elle n'est pas encore faite, le contrôle préalable le dit et explique quoi saisir.
3. Une copie du dépôt (ou de l'archive publiée) sur le serveur.

## La commande

Depuis la racine du dépôt :

```bash
sudo bash deploy/minimal56129/installer.sh --domaine axiorhub.example.test
```

(remplacez `axiorhub.example.test` par le nom choisi ; sans `--domaine`, il est demandé).

### Ce qu'elle fait

1. **Contrôle préalable** (`agent/preflight56129.py`, lecture seule) : système et droits, Docker et `docker compose`, validité du nom,
   **DNS** (le nom désigne-t-il bien ce serveur ?), **ports 80 et 443** libres, **mémoire** et **disque** suffisants. Chaque point est
   noté OK, À surveiller ou Échec, avec une phrase claire et, si besoin, la réparation à faire.
2. **Réparation guidée** : pour chaque échec, l'explication ; et, quand c'est sûr, la réparation proposée — elle n'est faite qu'avec
   votre accord :
   - Docker absent : installation depuis le dépôt officiel de Docker ;
   - Apache déjà présent sur les ports 80/443 : garder Apache et y brancher AxiorHub, ou l'arrêter ;
   - DNS pas encore juste : ce qu'il faut saisir chez le registraire, puis « réessayer » ; ou certificat interne si le serveur ne sert
     que dans le cabinet ;
   - mémoire juste : fichier d'échange de 2 Go.
   Le contrôle est relancé après chaque réparation. Tant qu'un échec subsiste, rien n'est démarré.
3. **Démarrage** : réglages écrits dans `deploy/minimal56129/.env` (droits 600, aucun mot de passe à inventer), construction de
   l'image AxiorHub, démarrage d'AxiorHub (interface, travaux, surveillance) et de **Caddy**, qui obtient et renouvelle seul le
   certificat HTTPS. Avant la demande de certificat, la commande vous demande d'accepter les conditions de Let's Encrypt
   (<https://letsencrypt.org/repository/>) ; elle ne les accepte jamais à votre place.
4. **Sauvegarde planifiée** : un minuteur systemd lance `deploy/minimal56129/sauvegarde.sh` chaque nuit vers 3 h 15 (rattrapée si le
   serveur était éteint). Instantané cohérent, bases vérifiées dans l'archive, empreintes SHA-256, dans
   `/var/backups/axiorhub-minimal` (réglable : `AXH_SAUVEGARDE_DOSSIER`). Aucune ancienne sauvegarde n'est supprimée, sauf si vous
   fixez `AXH_SAUVEGARDE_GARDER` à un nombre. **Copiez les sauvegardes hors du serveur** : elles contiennent les dossiers et les clés
   du coffre. La sauvegarde chiffrée intégrée (Paramètres → Données) peut s'y ajouter.

À la fin, la commande affiche l'adresse d'AxiorHub et l'emplacement du code de première inscription
(`deploy/minimal56129/data/axiorhub/auth/bootstrap-token`) ; l'assistant d'installation d'AxiorHub prend ensuite le relais
(messagerie, IA, agenda).

La commande peut être relancée sans risque : elle garde `.env` et ne régénère aucun secret.

### Options utiles

| Option | Effet |
|---|---|
| `--controle-seul` | seulement le contrôle préalable ; rien n'est modifié (hors le rapport) |
| `--apache-existant` | garder l'Apache du cabinet ; AxiorHub écoute sur `127.0.0.1:8626` ; exemple d'hôte virtuel : `deploy/minimal56129/apache-existant.example.conf` |
| `--tls-interne` | certificat émis par Caddy lui-même (serveur joignable seulement depuis le réseau du cabinet ; les postes l'approuvent une fois) |
| `--ip-publique ADRESSE` | adresse publique du serveur quand elle n'est pas détectée (serveur derrière une box ou un pare-feu) |
| `--sans-detection-ip` | ne pas interroger de service extérieur pour connaître l'adresse publique (par défaut, une seule requête est faite à cette fin) |
| `--accepter-letsencrypt`, `--oui` | installation sans questions (les conditions de Let's Encrypt ne sont acceptées que par `--accepter-letsencrypt`) |

## Le rapport dans AxiorHub

Chaque contrôle range son rapport (sans aucun secret) dans `deploy/minimal56129/data/axiorhub/preflight56129.json`. L'administrateur
le lit dans AxiorHub, rubrique Paramètres, section « Serveur : contrôle préalable ». La page **ne lance jamais de commande** sur le
serveur : elle montre le dernier rapport et la commande à relancer (`sudo bash deploy/minimal56129/installer.sh --controle-seul`).

## Ajouter Nextcloud ou OnlyOffice plus tard

Quand le cabinet le souhaite, et pas avant :

```bash
sudo bash deploy/minimal56129/ajouter-option.sh nextcloud    # Nextcloud + MariaDB + Redis
sudo bash deploy/minimal56129/ajouter-option.sh onlyoffice   # serveur de documents
```

Chaque option a son propre nom (par exemple `cloud.<domaine>` et `office.<domaine>`, avec leur enregistrement DNS). Le script
contrôle ce nom et la mémoire nécessaire **avec** l'option (Nextcloud : +1 Go, OnlyOffice : +2 Go environ), génère les mots de
passe dans `.env` sans les afficher, ajoute le nom HTTPS à Caddy et démarre l'option. Les options sont des profils Docker Compose
(`nextcloud`, `onlyoffice`) inscrits dans `COMPOSE_PROFILES` ; pour en retirer une, enlevez-la de cette ligne puis
`docker compose -f deploy/minimal56129/compose.yml --env-file deploy/minimal56129/.env up -d --remove-orphans` (ses données restent).

## Prestataire : une précaution, pas un prérequis

Le serveur minimal est conçu pour être installé par le cabinet lui-même. Un prestataire informatique reste une **recommandation de
prudence** pour ce qui dure après l'installation : mises à jour du système, surveillance, copie des sauvegardes hors du serveur,
essai de restauration. Ce n'est plus une condition pour démarrer.

## Fichiers

| Fichier | Rôle |
|---|---|
| `deploy/minimal56129/installer.sh` | la commande : contrôle, réparation guidée, démarrage, sauvegarde planifiée |
| `deploy/minimal56129/compose.yml` | AxiorHub + Caddy ; options `nextcloud` et `onlyoffice` désactivées par défaut |
| `deploy/minimal56129/env.example` | réglages d'exemple, sans aucun secret |
| `deploy/minimal56129/Caddyfile`, `modeles-caddy/` | HTTPS automatique ; noms des options |
| `deploy/minimal56129/apache-existant.example.conf` | exemple pour un Apache déjà en place (non imposé) |
| `deploy/minimal56129/sauvegarde.sh`, `axiorhub-minimal-sauvegarde.{service,timer}` | sauvegarde nocturne |
| `deploy/minimal56129/ajouter-option.sh` | ajout de Nextcloud ou d'OnlyOffice |
| `agent/preflight56129.py` | contrôles (fonctions pures), rapport texte et JSON, section de la page Paramètres |

## Dépannage

- **Le certificat n'arrive pas** : `docker compose -f deploy/minimal56129/compose.yml logs caddy`. Presque toujours le DNS (nom qui ne
  désigne pas encore le serveur, ancien enregistrement AAAA) ou un pare-feu de l'hébergeur qui ferme le port 80 ou 443.
- **Sous-réseau déjà utilisé** (erreur « Pool overlaps ») : changez `AXH_SOUS_RESEAU`, `AXH_CADDY_IP` et `AXH_PROXY_DE_CONFIANCE`
  dans `.env`, puis relancez la commande.
- **Revenir au VPS complet** : [INSTALLATION-VPS.md](INSTALLATION-VPS.md) reste disponible et inchangé.

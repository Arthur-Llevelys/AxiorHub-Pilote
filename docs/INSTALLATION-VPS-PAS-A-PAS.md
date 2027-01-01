# Installer AxiorHub Pilote sur un VPS — pas à pas complet

Texte repris tel quel de l’ancien README (avant la 5.6.129), où il figurait sous « Installation complète sur un VPS, pas à pas ». Le guide condensé est [INSTALLATION-VPS.md](INSTALLATION-VPS.md) ; un serveur minimal (AxiorHub seul) est décrit dans [SERVEUR-MINIMAL.md](SERVEUR-MINIMAL.md).


Comptez une heure environ, dont le délai de propagation des noms de domaine. Les exemples utilisent le domaine
`votre-cabinet.fr` : remplacez-le partout par le vôtre.

## Étape 1 — Louer le serveur (VPS)

1. Chez OVHcloud (ou un autre hébergeur) : *Bare Metal Cloud → Serveurs privés virtuels → Commander*.
2. Choisissez :
   - **système** : Debian 12 ou Ubuntu 24.04 ;
   - **mémoire** : 8 Go au minimum sans IA locale ; 32 Go et idéalement une carte graphique pour l'IA locale (sinon,
     choisissez plus tard l'IA externe pseudonymisée) ;
   - **disque** : 80 Go au minimum, selon le volume de vos dossiers ;
   - **localisation** : un centre de données en France ou dans l'Union européenne.
3. Ajoutez votre **clé SSH** à la commande (recommandé) ou notez le mot de passe reçu par courriel.
4. Relevez l'**adresse IPv4** du serveur (et l'IPv6 si elle est fournie) dans l'espace client.

## Étape 2 — Réserver le nom de domaine

1. *Web Cloud → Noms de domaine → Commander un nom de domaine* (par exemple `votre-cabinet.fr`). Si le cabinet a déjà
   un domaine, gardez-le : seuls quatre sous-domaines seront ajoutés, le site et la messagerie existants ne changent pas.
2. Attendez la confirmation d'activation (quelques minutes à quelques heures pour un `.fr`).

## Étape 3 — Créer les quatre adresses (zone DNS)

*Web Cloud → Noms de domaine → votre-cabinet.fr → Zone DNS → Ajouter une entrée*. Créez une entrée **A** pour chaque
sous-domaine, pointant vers l'IPv4 du VPS (et une entrée **AAAA** vers l'IPv6 si vous en avez une) :

| Sous-domaine | Type | Cible | Service |
|---|---|---|---|
| `agent` | A | IPv4 du VPS | AxiorHub Pilote |
| `cloud` | A | IPv4 du VPS | Nextcloud (dossiers, agenda, tâches) |
| `webmail` | A | IPv4 du VPS | Roundcube (webmail) |
| `office` | A | IPv4 du VPS | OnlyOffice (édition des documents) |

Ne touchez pas aux entrées **MX** ni à celles de votre messagerie actuelle. Vérifiez la propagation depuis votre
ordinateur (elle prend de quelques minutes à quelques heures) :

```bash
nslookup agent.votre-cabinet.fr
```

La réponse doit afficher l'adresse IP du VPS, pour chacun des quatre noms.

## Étape 4 — Première connexion au serveur

```bash
ssh debian@IP_DU_VPS           # « ubuntu@ » sur Ubuntu ; « root@ » selon l'hébergeur
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git unattended-upgrades
sudo dpkg-reconfigure -plow unattended-upgrades   # mises à jour de sécurité automatiques : répondre « Oui »
```

Si vous utilisez le pare-feu réseau de l'hébergeur (« Network Firewall » chez OVH), ouvrez les ports **22** (SSH),
**80** et **443** (web).

## Étape 5 — Télécharger AxiorHub Pilote

```bash
sudo git clone https://github.com/Arthur-Llevelys/AxiorHub-Pilote.git /opt/axiorhub-src
cd /opt/axiorhub-src
```

## Étape 6 — Lancer l'installation

```bash
sudo bash deploy/vps/install-vps.sh
```

Le script pose ces questions :

| Question | Exemple de réponse |
|---|---|
| Nom de domaine du cabinet | `votre-cabinet.fr` |
| Adresses d'AxiorHub Pilote, de Nextcloud, du webmail, du serveur de documents | Entrée pour accepter `agent.`, `cloud.`, `webmail.`, `office.` |
| Courriel pour Let's Encrypt | l'adresse qui recevra les avis d'expiration des certificats |
| Serveur IMAP / SMTP de la messagerie du cabinet | indiqués par votre hébergeur de messagerie (par exemple `ssl0.ovh.net` pour les deux chez OVH) |
| Activer l'IA locale Ollama ? | `o` seulement si le serveur a beaucoup de mémoire ou une carte graphique |
| Acceptez-vous les conditions de Let's Encrypt ? | `o` pour obtenir les certificats HTTPS |

Il installe ensuite Docker, Apache et Certbot, crée le fichier de réglages `deploy/vps/.env` en **générant tous les
mots de passe**, vérifie les noms de domaine, démarre les conteneurs, installe les hôtes virtuels Apache, obtient les
certificats HTTPS (avec redirection automatique de HTTP vers HTTPS et renouvellement automatique), puis règle Nextcloud
(Agenda, Tâches, Deck, Contacts, OnlyOffice). Le script peut être relancé sans risque.

## Étape 7 — Vérifier ou modifier le fichier `.env`

Le fichier `deploy/vps/.env` contient les réglages et les mots de passe. Il n'est lisible que par l'administrateur et
ne doit **jamais** être publié ni envoyé par courriel.

```bash
sudo nano /opt/axiorhub-src/deploy/vps/.env
```

| Variable | Rôle | À modifier ? |
|---|---|---|
| `DOMAIN_AGENT`, `DOMAIN_CLOUD`, `DOMAIN_MAIL`, `DOMAIN_OFFICE` | les quatre adresses de l'étape 3 | remplies par le script |
| `LETSENCRYPT_EMAIL` | avis d'expiration des certificats | rempli par le script |
| `IMAP_HOST`, `IMAP_PORT`, `SMTP_HOST`, `SMTP_PORT` | messagerie du cabinet, utilisée par le webmail | vérifier les ports (993 et 587 en général) |
| `NEXTCLOUD_ADMIN_USER`, `NEXTCLOUD_ADMIN_PASSWORD` | compte administrateur de Nextcloud | mot de passe généré : **notez-le** |
| `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD`, `ONLYOFFICE_JWT_SECRET`, `AXIORHUB_INTERNAL_API_TOKEN` | secrets techniques | générés ; ne pas modifier après l'installation |
| `AXIORHUB_PUBLIC_URL` | adresse publique d'AxiorHub Pilote | remplie par le script |
| `AXIORHUB_ALLOW_SIGNUP` | inscriptions publiques | laisser `false` |
| `AXIORHUB_OLLAMA_MODEL` | modèle d'IA locale | par exemple `qwen3.5:9b` ; plus gros si le serveur le permet |
| `AXIORHUB_SMTP_*` | envoi des liens « mot de passe oublié » | facultatif : mêmes valeurs que votre messagerie |
| `AXIORHUB_SOURCE_URL` | adresse du code source affichée dans « À propos » | à remplir si vous modifiez le logiciel (licence AGPL) |
| `COMPOSE_PROFILES` | `ollama` pour démarrer l'IA locale | vide sinon |

Pour générer vous-même un secret (si vous remplissez le fichier à la main à partir de `env.example`) :

```bash
openssl rand -base64 36 | tr -d '/+=' | cut -c1-40
```

Après toute modification, appliquez-la :

```bash
cd /opt/axiorhub-src/deploy/vps
sudo docker compose --env-file .env up -d
```

## Étape 8 — Préparer Nextcloud

1. Ouvrez `https://cloud.votre-cabinet.fr` et connectez-vous avec `admin` et le mot de passe `NEXTCLOUD_ADMIN_PASSWORD`.
2. *Utilisateurs* : créez un compte pour chaque membre du cabinet, puis un compte technique **`axiorhub`**.
3. Créez le dossier des dossiers clients (par exemple `/Dossiers`, un sous-dossier par client ou affaire) et partagez-le
   avec le compte `axiorhub`, ainsi que les agendas du cabinet.
4. Connecté en tant qu'`axiorhub` : *Paramètres personnels → Sécurité → Créer un mot de passe d'application*. Notez-le
   pour l'étape 10.

## Étape 9 — Préparer l'accès à la messagerie

AxiorHub Pilote lit la boîte du cabinet et y dépose des **brouillons** (rien n'est envoyé). Munissez-vous :
- du serveur IMAP et de son port (993 en général) ;
- de l'identifiant et du mot de passe de la boîte, ou d'un **mot de passe d'application** si votre messagerie en propose ;
- des noms exacts des dossiers « Brouillons » et « Envoyés » (souvent `Drafts` et `Sent`, ou `INBOX.Drafts`).

## Étape 10 — Créer le compte administrateur et suivre l'assistant

1. Lire avec `sudo cat deploy/vps/data/axiorhub/auth/bootstrap-token` le code privé
   de première inscription, puis ouvrir `https://agent.votre-cabinet.fr/signup`.
   **Le code est obligatoire pour créer le premier administrateur**. Les inscriptions
   publiques restent fermées ensuite.
2. L'**assistant d'installation** s'ouvre :
   - **Cabinet** : nom, barreau, adresse, téléphone, courriel, domaine d'activité. Ces informations servent à la
     signature et à la présentation donnée à l'IA ;
   - **Messagerie** : les informations de l'étape 9, puis *Tester la messagerie* ;
   - **Nextcloud** : `https://cloud.votre-cabinet.fr`, compte `axiorhub`, mot de passe d'application, dossier des
     dossiers ; *Tester Nextcloud* découvre aussi les agendas ;
   - **IA** :
     - *locale* : rien ne sort du serveur (profil `ollama`, voir ci-dessous) ;
     - *mixte* ou *externe* : choisissez le fournisseur, collez la clé d'API et cochez l'autorisation. Les textes
       envoyés sont toujours pseudonymisés ;
   - **Mode** : commencez en **observation** (AxiorHub Pilote analyse sans rien écrire).
3. *Enregistrer et terminer l'installation* : le **poste de pilotage** s'affiche.
4. *Comptes* (en bas du menu) : créez les comptes des membres du cabinet (administrateur, avocat ou assistant). Un mot de
   passe provisoire s'affiche une seule fois ; il sera changé à la première connexion.

IA locale : après avoir mis `COMPOSE_PROFILES=ollama` dans `.env` et relancé `docker compose`, téléchargez le modèle :

```bash
cd /opt/axiorhub-src/deploy/vps
sudo docker compose --env-file .env exec ollama ollama pull qwen3.5:9b
```

## Étape 11 — Mettre en route

1. Pendant quelques jours, laissez AxiorHub Pilote en **observation**. Contrôlez les rattachements des courriels aux dossiers
   (*Associations*) et les analyses.
2. Passez en mode **brouillons** (*Paramètres*). Les projets de réponse apparaissent dans votre dossier Brouillons et
   dans « À relire ».
3. Activez les automatismes un par un (*Paramètres → Automatismes*).

## Étape 12 — Vérifier, sauvegarder, mettre à jour

```bash
cd /opt/axiorhub-src/deploy/vps
sudo docker compose --env-file .env ps        # tous les services « running » ou « healthy »
sudo certbot renew --dry-run                  # renouvellement automatique des certificats
```

Sauvegarde chaque nuit (base et fichiers Nextcloud, données d'AxiorHub Pilote et du webmail, `.env`, conservation 14 jours) :

```bash
echo '30 2 * * * root bash /opt/axiorhub-src/deploy/vps/backup.sh /var/backups/axiorhub' | sudo tee /etc/cron.d/axiorhub-backup
```

Les sauvegardes contiennent des données de clients : **chiffrez-les et copiez-les hors du serveur**, et testez une
restauration.

Mise à jour vers une nouvelle version :

```bash
cd /opt/axiorhub-src && sudo git pull
cd deploy/vps && sudo docker compose --env-file .env up -d --build
```

Problèmes fréquents (certificat refusé, domaine non approuvé par Nextcloud, document OnlyOffice inaccessible…) :
voir [docs/INSTALLATION-VPS.md](INSTALLATION-VPS.md#8-problèmes-fréquents).


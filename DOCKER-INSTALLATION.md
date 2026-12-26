# AxiorHub Pilote autonome — Docker (AxiorHub Pilote seul)

Ce mode lance AxiorHub Pilote seul, à côté d'une messagerie et d'un Nextcloud existants. Pour installer tout le poste du
cabinet sur un serveur neuf (Nextcloud, Roundcube, OnlyOffice, Apache, Let's Encrypt), suivez
[docs/INSTALLATION-VPS.md](docs/INSTALLATION-VPS.md).

## Démarrage

```bash
cp .env.example .env
chmod 600 .env
editor .env                       # au minimum AXIORHUB_PUBLIC_URL et AXIORHUB_INTERNAL_API_TOKEN (openssl rand -hex 32)
docker compose build --pull
docker compose up -d
docker compose ps
curl -fsS http://127.0.0.1:8626/healthz
```

Le service écoute sur `127.0.0.1:8626`. Publiez-le derrière un frontal HTTPS (ci-dessous), puis :

1. récupérez localement le code privé dans `data/auth/bootstrap-token` (volume de données du déploiement Docker par défaut ; accès réservé à l'administrateur du serveur), puis ouvrez `https://agent.votre-cabinet.fr/signup` et saisissez-le dans le champ prévu. Ne publiez pas ce code et ne l'envoyez pas à l'IA. **Le premier compte créé est administrateur** ; les inscriptions
   publiques sont ensuite fermées et les autres comptes se créent dans **Comptes** (voir
   [docs/COMPTES-ET-ROLES.md](docs/COMPTES-ET-ROLES.md)) ;
2. l'**assistant d'installation** s'ouvre : cabinet, messagerie, Nextcloud, IA, mode de fonctionnement. Chaque
   connexion se teste avant d'être enregistrée ; les mots de passe vont dans `data/secrets` (droits 600).

La configuration générée dans `data/config.json` démarre avec les automatismes de production désactivés et l'IA en mode
local. Commencez en observation, puis activez **Production utile et mesurée** dans *Paramètres*. Une IA externe ne
s'active qu'après consentement et passe toujours par la pseudonymisation.

Pour activer les mises à jour distantes, copiez la clé publique Minisign du projet dans `data/update-minisign.pub`,
configurez `AXIORHUB_UPDATE_METADATA_URL`, puis choisissez le canal dans *Paramètres → Maintenance*. La clé privée de
signature ne doit jamais se trouver sur le serveur applicatif.

## HTTPS avec Apache et Let's Encrypt

```bash
sudo apt update
sudo apt install -y apache2 certbot python3-certbot-apache
sudo a2enmod proxy proxy_http headers rewrite ssl
sed 's/__DOMAIN__/agent.votre-cabinet.fr/g' deploy/vps/apache/axiorhub.conf | sudo tee /etc/apache2/sites-available/axiorhub.conf
sudo a2ensite axiorhub
sudo apachectl configtest && sudo systemctl reload apache2
sudo certbot --apache -d agent.votre-cabinet.fr --redirect --hsts
```

## HTTPS avec Nginx

```bash
sudo apt install -y nginx certbot python3-certbot-nginx
sudo cp deploy/nginx-agent.example.conf /etc/nginx/sites-available/axiorhub.conf
sudo sed -i 's/agent\.example\.com/agent.votre-cabinet.fr/g' /etc/nginx/sites-available/axiorhub.conf
sudo ln -s /etc/nginx/sites-available/axiorhub.conf /etc/nginx/sites-enabled/axiorhub.conf
sudo nginx -t
sudo certbot --nginx -d agent.votre-cabinet.fr
```

## Données

Sauvegardez `data/` chiffré : il contient la configuration, les secrets, les bases et les comptes. Ne publiez jamais
`.env`, `data/`, les bases SQLite ni les secrets.

### Base de la conduite des dossiers (5.6.134)

Une installation neuve démarre un service PostgreSQL (`conduite-db`, profil `conduite` de `.env`) : aucun port publié, mot de passe engendré au
premier démarrage. Il reçoit les plans des dossiers, les projets préparés et les discussions avec l'IA ; tout le reste demeure dans `data/`. Une installation
existante garde la base intégrée. Pour en changer, ajoutez à `.env` les trois lignes `AXIORHUB_CONDUITE_PG_HOTE`, `AXIORHUB_CONDUITE_PG_SECRET` et
`COMPOSE_PROFILES` de `.env.example`, relancez `docker compose up -d`, puis passez à PostgreSQL dans *Paramètres › Base de la conduite* : la conduite et les discussions sont copiées, comparées, et l'ancienne copie est gardée.

La sauvegarde automatique d'AxiorHub copie d'abord cette base dans `data/`. Si vous copiez `data/` vous-même, lancez avant :

```bash
docker compose exec -T axiorhub python3 -m agent.migration134 copie /data/config.json
```

Après une restauration : `docker compose exec -T axiorhub python3 -m agent.migration134 reprendre /data/config.json`.

Avant de publier une image, figez l'image de base par digest et produisez un SBOM de l'image construite. Le fichier
`SBOM.cdx.json` livré décrit les dépendances directes déclarées ; il ne remplace pas le scan des paquets transitifs.

## Moteur local du serveur (llama-server ou Unsloth Studio)

Facultatif (5.6.118, lot E). AxiorHub tourne en conteneur : il n'installe rien sur la machine hôte. L'administrateur du serveur choisit
l'une des deux voies ci-dessous, puis règle l'adresse et la clé dans *Paramètres › IA › Moteur local compatible OpenAI* et lance
« Essayer le moteur ». Ollama reste disponible et inchangé ; ce qui n'est pas vérifié par l'essai reste sur Ollama.

### Voie 1 : service llama-server ajouté à Docker Compose (image officielle épinglée)

Image `ghcr.io/ggml-org/llama.cpp:server-b13004@sha256:6b0fd6310fcc703a1a28159848a4c34f4342b739c0bbe3d6ad681ed9b561faca`
(publication b13004 du 2026-12-05, relevée sur ghcr.io le 2026-12-06), décrite dans `docker-compose.moteur56118.yml`.

```bash
mkdir -p modeles-ia
curl -fL -o modeles-ia/Qwen3.5-9B-Q4_K_M.gguf \
  https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/3885219b6810b007914f3a7950a8d1b469d598a5/Qwen3.5-9B-Q4_K_M.gguf
echo "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8  modeles-ia/Qwen3.5-9B-Q4_K_M.gguf" | sha256sum -c -
umask 077
printf 'LLAMA_API_KEY=%s\n' "$(openssl rand -hex 32)" > .env.moteur-local
docker compose -f docker-compose.yml -f docker-compose.moteur56118.yml up -d
docker compose -f docker-compose.yml -f docker-compose.moteur56118.yml ps
```

Dans AxiorHub : moteur « llama-server (llama.cpp) », adresse `http://moteur-local:8080`, `moteur-local` dans « Adresses privées
déclarées », clé = valeur de `LLAMA_API_KEY` du fichier `.env.moteur-local`. Le service n'est publié sur l'hôte que sur `127.0.0.1:8888`.

Serveur d'au moins 32 Go de mémoire : Qwen4-35B-A3B, quantification `UD-Q4_K_M`, en deux fichiers (le modèle et la table « engram »
de 11,52 Go, indispensable au démarrage), révision `85a51187d937d87d799be9a10fa30732ee31432c` :

```bash
R=https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/resolve/85a51187d937d87d799be9a10fa30732ee31432c/UD-Q4_K_M
curl -fL -o modeles-ia/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf "$R/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf"
curl -fL -o modeles-ia/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf "$R/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf"
sha256sum -c - <<'SHA'
e726deb276e49404c7f4c9f9b095755f658504fc7a2debd81c23f50be45f7d76  modeles-ia/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf
419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4  modeles-ia/Qwen4-35B-A3B-UD-Q4_K_M-00002-of-00002.gguf
SHA
```

puis, dans `docker-compose.moteur56118.yml`, remplacez la ligne `command` par
`["-m", "/models/Qwen4-35B-A3B-UD-Q4_K_M-00001-of-00002.gguf", "--alias", "Qwen4-35B-A3B-UD-Q4_K_M", "-c", "16384", "--no-webui", "--no-slots", "--offline", "-ot", "per_layer_token_embd=CPU"]`
(les deux fichiers dans le même dossier ; `-ot per_layer_token_embd=CPU` garde la table en mémoire vive, consigne du dépôt du modèle).

llama-server n'a aucun outil intégré dans cette configuration : ni recherche web ni exécution de code.

### Voie 2 : Unsloth Studio en service systemd (script officiel)

Faits relevés dans le README officiel du dépôt `unslothai/unsloth` (2026-12-06) : script `https://unsloth.ai/install.sh`, variables
`UNSLOTH_NO_TORCH=1` (sans PyTorch : conversation avec des modèles GGUF), `UNSLOTH_STUDIO_HOME` (dossier dédié),
`UNSLOTH_SKIP_AUTOSTART=1` (installation sans démarrage), lancement `unsloth studio -H <adresse> -p 8888`, mot de passe non interactif
par `UNSLOTH_STUDIO_PASSWORD` dès que l'adresse n'est pas celle de bouclage, option `--disable-tools`. Le script n'a pas d'empreinte publiée.

```bash
sudo useradd --system --create-home --home-dir /opt/unsloth --shell /usr/sbin/nologin unsloth
sudo -u unsloth -H sh -c 'curl -fsSL https://unsloth.ai/install.sh | UNSLOTH_NO_TORCH=1 UNSLOTH_STUDIO_HOME=/opt/unsloth/studio UNSLOTH_SKIP_AUTOSTART=1 sh'
sudo -u unsloth -H bash -lc 'command -v unsloth'     # chemin de la commande, à reporter dans ExecStart
ip -4 addr show docker0                               # adresse de la passerelle Docker (souvent 172.17.0.1), joignable depuis le conteneur
sudo install -m 600 /dev/null /etc/unsloth-studio.env
echo "UNSLOTH_STUDIO_PASSWORD=$(openssl rand -hex 24)" | sudo tee /etc/unsloth-studio.env >/dev/null
```

`/etc/systemd/system/unsloth-studio.service` (remplacez le chemin de `unsloth` et l'adresse de la passerelle Docker) :

```ini
[Unit]
Description=Unsloth Studio (moteur local d'AxiorHub)
After=network-online.target docker.service

[Service]
User=unsloth
Environment=UNSLOTH_STUDIO_HOME=/opt/unsloth/studio
EnvironmentFile=/etc/unsloth-studio.env
ExecStart=/chemin/vers/unsloth studio -H 172.17.0.1 -p 8888
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now unsloth-studio
```

Le port 8888 ne doit pas être ouvert au-delà du serveur (pare-feu). Dans l'interface d'Unsloth Studio, l'administrateur crée une clé
`sk-unsloth-…` (*Settings › API keys*). Dans AxiorHub : moteur « Unsloth Studio », adresse `http://172.17.0.1:8888`, `172.17.0.1` dans
« Adresses privées déclarées », clé, Enregistrer, « Essayer le moteur ».

Exécution de code coupée sur le serveur (décision 6) : AxiorHub n'autorise, requête par requête, que la recherche web d'Unsloth
(`enabled_tools: ["web_search"]`), après le « Refuser » de 3 secondes ; il n'envoie jamais `python` ni `terminal`. La clé ne doit servir
qu'à AxiorHub (un autre client muni de la clé pourrait demander les autres outils). Si la version installée d'Unsloth ne sait pas séparer
la recherche web de l'exécution de code, ajoutez `--disable-tools` à la ligne `ExecStart` (les deux outils sont alors coupés, aucune
requête ne peut les rétablir) et décochez, dans AxiorHub, « Unsloth sépare la recherche web de l'exécution de code ».

### Navigateur supervisé, index de recherche et vision sur le moteur local (5.6.118)

Sur réglage de l'administrateur (Paramètres › IA, section du moteur local), le moteur local peut remplacer Ollama pour :

- **le navigateur supervisé** (ligne « Navigateur supervisé » de « Moteur par rôle ») : même verrou que sur Ollama. Unsloth Studio ne dit
  pas quel fichier de poids il a chargé : la qualification y reste « À tester » (la reprise « par équivalence » de la qualification
  d'Ollama n'est possible qu'avec llama-server, dont le fichier est relu à chaque séance) ;
- **l'index de recherche dans les documents** : indiquez, dans la connexion, le « Modèle d'embeddings » servi par le moteur, puis
  « Essayer le moteur » ; le réglage « Index de recherche : moteur local » n'est proposé que si l'essai a vérifié `/v1/embeddings`. Les
  vecteurs sont recalculés en tâche de fond (recherche plein texte pendant ce temps) ; ceux d'Ollama sont conservés, revenir à Ollama ne
  demande aucun recalcul. Avec llama-server, servez le modèle d'embeddings par une seconde instance lancée avec `--embeddings`
  (par exemple `Qwen3-Embedding-0.6B-Q8_0.gguf`, `--pooling last`) ;
- **la vision** : seulement si l'essai du moteur a vérifié la lecture des images (projecteur `mmproj` chargé).

Image Docker officielle d'Unsloth : `unsloth/unsloth@sha256:eb4cb231596355a9a6657f8f3e99e9488f9d1a8ca36492eabcf9e0fe8cd7de49`
(étiquette `latest` relevée le 2026-12-06 sur Docker Hub) ; l'exemple officiel la lance avec une carte graphique NVIDIA
(`--gpus all`) ; elle n'est pas décrite plus avant ici.

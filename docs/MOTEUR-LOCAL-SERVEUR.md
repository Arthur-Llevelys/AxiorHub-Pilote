# Moteur local sur un serveur installé par paquet (sans Docker)

Version 5.6.119 (correction R1). Concerne le serveur installé par le paquet `.deb` d'AxiorHub Pilote : services systemd
`axiorhub-mail-*`, code sous `/opt/axiorhub-mail-agent/current`. AxiorHub n'y tourne **pas** en conteneur : le moteur local se joint à
l'adresse de bouclage `http://127.0.0.1:<port>`, jamais à la passerelle Docker `172.17.0.1`. Pour un serveur en conteneur, voir
`DOCKER-INSTALLATION.md` (« Moteur local du serveur »).

**Depuis la 5.6.119, la voie normale est le bouton** : Paramètres › IA › « Unsloth Studio sur ce serveur » › « Préparer
l'installation », puis « Installer » (lot F). AxiorHub choisit seul le moteur de calcul, le port, la coupure des outils, crée la clé et
règle le modèle. La marche ci-dessous est la **documentation de secours**, à suivre seulement si le bouton n'est pas disponible.

Exemples fictifs seulement ; remplacez `<port>` par le port choisi à l'étape 3.

## 1. Compte dédié et script officiel

Faits relevés dans le README officiel du dépôt `unslothai/unsloth` : script `https://unsloth.ai/install.sh`, variables
`UNSLOTH_NO_TORCH=1` (conversation avec des modèles GGUF, sans PyTorch), `UNSLOTH_STUDIO_HOME` (dossier dédié),
`UNSLOTH_SKIP_AUTOSTART=1` (installation sans démarrage). Le script n'a pas d'empreinte publiée : notez la vôtre.

```bash
sudo useradd --system --create-home --home-dir /opt/unsloth --shell /usr/sbin/nologin unsloth
curl -fsSL -o /tmp/unsloth-install.sh https://unsloth.ai/install.sh
sha256sum /tmp/unsloth-install.sh            # empreinte à garder dans votre journal
sudo -u unsloth -H env UNSLOTH_NO_TORCH=1 UNSLOTH_STUDIO_HOME=/opt/unsloth/studio UNSLOTH_SKIP_AUTOSTART=1 sh /tmp/unsloth-install.sh
```

## 2. Chemin de la commande

En mode `UNSLOTH_STUDIO_HOME`, le script **ne modifie pas le `PATH`** : `command -v unsloth` ne trouve rien. La commande est :

```bash
ls -l /opt/unsloth/studio/bin/unsloth
```

## 3. Port libre

Vérifiez les ports en écoute **avant** d'en choisir un. Le port 8888 est souvent déjà pris (Jitsi l'occupe sur certains serveurs).
Prenez le premier libre à partir de 8890 (AxiorHub fait de même) :

```bash
sudo ss -ltnp
```

## 4. Service systemd

`/etc/systemd/system/unsloth-studio.service` :

```ini
[Unit]
Description=Unsloth Studio (moteur local d'AxiorHub)
After=network-online.target

[Service]
User=unsloth
Group=unsloth
SupplementaryGroups=render video
Environment=UNSLOTH_STUDIO_HOME=/opt/unsloth/studio
Environment=HOME=/opt/unsloth
ExecStart=/opt/unsloth/studio/bin/unsloth studio -H 127.0.0.1 -p <port> --disable-tools
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

- Écoute sur `127.0.0.1` seulement : le moteur n'est jamais joignable hors du serveur.
- `--disable-tools` est **conseillé quand AppArmor bloque bubblewrap** (`kernel.apparmor_restrict_unprivileged_userns = 1`, cas
  d'Ubuntu 24.04) : le bac à sable d'Unsloth est alors inactif, ses outils (recherche web, exécution de code) doivent être coupés. Essai :
  `sudo runuser -u nobody -- bwrap --ro-bind / / --dev /dev true` ; un refus (« setting up uid map: Permission denied ») signifie que le
  bac à sable est inactif.

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now unsloth-studio
```

Au premier démarrage, Unsloth écrit un mot de passe initial dans `/opt/unsloth/studio/auth/.bootstrap_password` et **s'arrête au bout
d'une heure s'il n'est pas changé** : changez-le à l'étape 5.

## 5. Clé d'accès par un tunnel SSH

Depuis votre ordinateur :

```bash
ssh -L <port>:127.0.0.1:<port> administrateur@serveur.example.test
```

puis ouvrez `http://127.0.0.1:<port>` dans votre navigateur, connectez-vous avec le mot de passe initial, changez-le, et créez une clé
`sk-unsloth-…` (*Settings › API keys › New*).

## 6. Réglages dans AxiorHub

Paramètres › IA › « Moteur local compatible OpenAI » :

- Moteur : **Unsloth Studio** ;
- Adresse : **`http://127.0.0.1:<port>`** (adresse de bouclage : rien à déclarer dans « Adresses privées déclarées ») ;
- Clé : la clé `sk-unsloth-…` (rangée au coffre, jamais réaffichée) ;
- avec `--disable-tools`, **décochez** « Unsloth sépare la recherche web de l'exécution de code » ;
- Enregistrer, puis « Essayer le moteur ».

## 7. Carte AMD sans ROCm

Les cartes AMD hors de la liste officielle de ROCm (par exemple les RX 7600 XT, `gfx1102`) n'ont souvent pas d'installation ROCm complète :
le moteur tourne alors **sur le processeur**. La voie **Vulkan** est facultative et plus rapide :

```bash
sudo apt-get install -y mesa-vulkan-drivers libvulkan1
sudo usermod -aG render,video unsloth
sudo -u unsloth -H env UNSLOTH_NO_TORCH=1 UNSLOTH_STUDIO_HOME=/opt/unsloth/studio UNSLOTH_SKIP_AUTOSTART=1 \
  UNSLOTH_LLAMA_CPP_BACKEND=vulkan sh /tmp/unsloth-install.sh
sudo systemctl restart unsloth-studio
```

Le compte `unsloth` doit appartenir au groupe `render` (accès aux cartes) ; la ligne `SupplementaryGroups=render video` du service le
garantit aussi.

## 8. Vérifier que le modèle est sur les cartes

Après le chargement d'un modèle, le journal du moteur dit où il est :

```bash
sudo journalctl -u unsloth-studio -o cat | grep -E 'load_tensors|offloaded'
```

Les lignes `Vulkan0 model buffer size`, `Vulkan1 …` sont sur les cartes ; `CPU …` et `Vulkan_Host …` en mémoire ordinaire (sauf la table
« engram » de Qwen4, gardée en mémoire ordinaire par conception). Si Ollama occupait les cartes au chargement, une grande partie reste en
mémoire ordinaire : déchargez les modèles d'Ollama (`curl http://127.0.0.1:11434/api/generate -d '{"model":"<modèle>","keep_alive":0}'`,
aucun arrêt du conteneur), puis rechargez le modèle dans Unsloth. Le bouton « Libérer les cartes et recharger » d'AxiorHub fait les deux.

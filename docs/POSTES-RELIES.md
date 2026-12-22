# Postes reliés : un poste, puis plusieurs, puis un serveur si vous le voulez

AxiorHub 5.6.129 — Paramètres › Postes et sauvegarde › **Postes reliés** (administrateur, version poste).

AxiorHub Pilote se pratique en trois temps. Chacun est complet ; le suivant ne s'impose jamais.

| Temps | Pour qui | Ce qu'il faut |
|---|---|---|
| 1. **Un poste seul** | un avocat sur son ordinateur (Windows 11, macOS, Ubuntu 24.04) | l'installation du poste, rien d'autre |
| 2. **Des postes reliés** | plusieurs personnes du cabinet, au bureau ou en télétravail | le réseau local du cabinet, ou le réseau privé Tailscale ; aucun serveur |
| 3. **Un serveur, facultatif** | accès depuis le navigateur de tous les ordinateurs, Nextcloud, application Nextcloud | un serveur Linux et un prestataire qui le tient à jour |

La version poste est faite pour le travail du cabinet : dossiers, courriels, pièces, échéances, rédaction et recherche y sont les
mêmes que sur un serveur. La mention globale « VERSION EXPERIMENTALE » du logiciel est gardée (décision de l'avocat du 22 décembre
2026) ; la maturité de chaque fonction (stable, à l'essai, expérimental) est détaillée dans [MATURITE.md](MATURITE.md).

## 1. Un poste seul

Installez le poste ([Windows](INSTALLATION-WINDOWS.md), [macOS](INSTALLATION-MACOS.md), [Ubuntu](GUIDE-POSTE-10-MINUTES.md)). Les données
restent sur cet ordinateur ; rien n'écoute sur le réseau tant que vous ne reliez pas un autre poste. Sauvegardes et fichiers sans
Nextcloud : [POSTE-SANS-NEXTCLOUD.md](POSTE-SANS-NEXTCLOUD.md).

## 2. Des postes reliés

Chaque poste garde sa propre base. Les postes s'échangent les dossiers que vous choisissez de partager, les tâches, l'agenda, les
documents et l'état des missions ([LIAISON-POSTES-5.6.103.md](LIAISON-POSTES-5.6.103.md) pour la liaison elle-même). Mots de passe,
clés et sessions ne passent jamais.

### Relier un poste en un geste

1. **Sur le premier poste** (il devient l'autorité de l'espace du cabinet) : « Inviter un poste ». La première fois, indiquez le nom du
   cabinet et le vôtre : l'espace partagé est créé à cette occasion. Un code de 8 chiffres s'affiche (par exemple 1234-5678), avec un
   QR code et un lien d'invitation qui contiennent aussi l'adresse de ce poste.
   - Le code vaut **5 minutes** (10 au plus), **une seule fois**, et le poste qui l'affiche ne tolère que **5 essais faux** : après, il
     faut un nouveau code.
2. **Sur l'autre poste** : « Rejoindre avec un code ». Saisissez le code (ou collez le lien) et votre nom. Si le poste qui invite a été
   trouvé sur le réseau local, il est déjà proposé ; sinon, saisissez son adresse.
   - Côté poste qui rejoint, 5 codes refusés en 10 minutes arrêtent aussi les essais.
   - Si le lien d'invitation désigne un autre poste que celui qui répond, l'appairage est défait aussitôt.
3. **Lisez à voix haute**, d'un poste à l'autre, les **quatre mots** affichés (et, au choix, les six chiffres). Ils sont calculés sur
   chaque poste à partir des empreintes des deux clés de la liaison : identiques, c'est bien le bon poste.
   - Sur le poste qui rejoint : « Les mots sont identiques ».
   - Sur le premier poste : la demande du nouveau poste apparaît avec les mêmes mots ; choisissez le rôle de la personne puis
     « Les mots sont identiques : accepter ».
   - Mots différents, d'un côté ou de l'autre : « Mots différents ». L'appairage est défait, rien n'est partagé.
4. Au prochain échange (quelques secondes), le nouveau poste reçoit l'espace du cabinet.

Les mots restent en français sur tous les postes, pour que deux postes réglés dans deux langues lisent les mêmes ; les six chiffres
conviennent aussi.

### Découverte sur le réseau local

Pendant qu'un poste invite ou attend de rejoindre, et quand il est relié, il s'annonce sur le réseau local seulement (diffusion
limitée au réseau du bureau, jamais sur Internet) ; les annonces venues d'une adresse qui n'est pas privée sont ignorées. La
découverte se désactive dans la rubrique : il faut alors saisir l'adresse de l'autre poste, ou coller le lien d'invitation.

### Au bureau : le réseau local

Rien à installer. Si Windows demande d'autoriser AxiorHub, choisissez **Réseaux privés** seulement. Si le Wi-Fi isole les appareils les
uns des autres (réseau « invités »), la découverte échoue : saisissez l'adresse de l'autre poste, ou reliez-les par Tailscale.

### En télétravail : Tailscale

Tailscale relie les postes par un réseau privé chiffré, sans serveur et sans ouvrir de port sur Internet
([ACCES-DISTANCE.md](ACCES-DISTANCE.md) pour l'installation, Tailscale ou Headscale, et les métadonnées de connexion).

1. Installez et connectez Tailscale sur chaque poste, avec le même compte (ou le même serveur Headscale).
2. Dans « Postes reliés par Tailscale » :
   - **admettez les adresses du réseau privé Tailscale** (plage 100.64/10) : sans ce choix de l'administrateur, la liaison les refuse ;
   - sur le poste qui invite, **faites écouter la liaison sur son adresse Tailscale** ; l'invitation contient alors cette adresse.
3. Sur l'autre poste, les appareils en ligne du réseau privé sont proposés ; « Vérifier la connexion », puis saisissez le code.

AxiorHub ne lit que l'état de Tailscale (`tailscale status --json`) ; il ne publie jamais rien sur Internet. Un programme Tailscale
dont la signature n'est pas valide (Windows) n'est pas utilisé.

### Vérifier la connexion

« Vérifier la connexion » essaie de joindre la liaison de l'autre poste (adresse privée ou du réseau privé seulement) et dit en clair ce
qui bloque :

| Réponse | Ce que cela veut dire | Que faire |
|---|---|---|
| répond | la liaison de l'autre poste écoute | saisissez le code |
| rien n'écoute | l'autre poste est joint, mais la liaison n'y attend personne | sur lui, « Inviter un poste » ; vérifiez le port |
| aucune réponse | un pare-feu bloque probablement | autorisez AxiorHub pour les réseaux privés (Windows), dans le pare-feu de macOS, ou le port TCP 47862 pour le seul réseau local sous Ubuntu ; avec Tailscale, vérifiez aussi les règles d'accès du réseau privé |
| aucun chemin | pas le même réseau | même réseau local, ou Tailscale connecté des deux côtés ? |

N'ouvrez **aucun** port sur la box Internet du cabinet : ce n'est jamais nécessaire.

## 3. Un serveur, facultatif

Le serveur sert à ouvrir AxiorHub dans le navigateur de tous les ordinateurs, à utiliser Nextcloud et l'application Nextcloud
« AxiorHub Pilote ». Il demande un prestataire qui le met à jour et le sécurise. Un serveur mal tenu est parfois pire qu'un service en
ligne : sans prestataire, restez aux postes reliés. Guides : [INSTALLATION-SERVEUR.md](INSTALLATION-SERVEUR.md),
[INSTALLATION-VPS.md](INSTALLATION-VPS.md).

## Sécurité, en bref

- Appairage par le code (SPAKE2), puis identités signées ; sessions chiffrées entre postes appairés seulement.
- Les mots lus à voix haute confirment, des deux côtés, que le poste appairé est bien le bon.
- Adresses admises : réseau local privé ; réseau privé Tailscale seulement sur décision de l'administrateur.
- Aucun port ouvert vers Internet ; la découverte reste sur le réseau local et se désactive.

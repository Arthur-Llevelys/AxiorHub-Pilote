<p align="center"><img src="agent/static/axiorhub-icon.png" alt="AxiorHub Pilote" width="96"></p>

<h1 align="center">AxiorHub Pilote</h1>

<p align="center"><strong>L'agent IA d'exécution du cabinet d'avocats</strong><br>
Courriels, dossiers, pièces, échéances, agenda et projets d'actes, sur votre ordinateur, avec une IA locale ou une IA externe pseudonymisée.</p>

<p align="center">Créé par <strong>Timo RAINIO</strong>, avocat au Barreau de Lyon · Licence <a href="LICENSE">AGPL-3.0-or-later</a> · Version 5.6.135</p>

<p align="center"><strong>Français</strong> · <a href="README.en.md">English</a> · <a href="README.de.md">Deutsch</a> · <a href="README.es.md">Español</a></p>

<p align="center"><a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.mp4"><img src="docs/demo/axiorhub-demo.jpg" alt="Voir la démo — 90 secondes" width="720"></a><br>
<a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v5.6.107/axiorhub-demo-90s.mp4"><strong>▶ Voir la démo — 90 secondes</strong></a><br><sub>Données fictives · voix de synthèse · sous-titres joints à la page de version</sub></p>

<p align="center"><strong>Sur votre poste :</strong> <a href="docs/INSTALLATION-WINDOWS.md">Windows 11</a> · <a href="docs/INSTALLATION-MACOS.md">macOS</a> · <a href="docs/GUIDE-POSTE-10-MINUTES.md">Ubuntu 24.04 (dix minutes, avec captures)</a></p>

<p align="center">📖 <a href="https://github.com/Arthur-Llevelys/AxiorHub-Pilote/wiki"><strong>Documentation complète : le wiki</strong></a></p>

<p align="center"><img src="docs/captures/fr/01-aujourdhui.png" alt="Aujourd'hui : le poste de pilotage d'AxiorHub Pilote" width="900"></p>

---

AxiorHub Pilote lit la messagerie et les dossiers du cabinet, comprend ce qui arrive et **prépare le travail** : brouillons de réponse,
projets d'actes, bordereaux de pièces, échéances, tâches. Rien ne part, ne se signe ni ne se dépose sans vous. Chaque production est un
brouillon ou un projet que l'avocat relit, corrige et valide.

**ATTENTION : VERSION EXPERIMENTALE**

La maturité de chaque fonction (stable, à l'essai, expérimental) est détaillée dans **[docs/MATURITE.md](docs/MATURITE.md)**, tirée du
registre du logiciel ; **Les erreurs (avec les LLM open-source - Muse Glimmer 1.5) sur une mission juridique complète diminuent à chaque version.**
La prochaine version devrait réduire encore peu à peu ce taux. Il faut garder à l'esprit que la vérification de l'avocat est indispensable.
La difficulté est d'obtenir, avec une IA open source (actuellement Muse glimmer 1.5), un résultat pour des missions juridiquesse rapprochant des IA frontierespayantes  (Opus, Astra...) mais ans tranmission de données à des IA.
Récemment, à noter que le comparatif entre Mistral nano et Muse glimmer n'a pas été déterminant selon mes tests - Mistral nano étant deux fois plus lent avec un taux d'erreur comparable à Muse glimmer.


| | |
|---|---|
| **Pour qui** | Avocats exerçant seuls ou en petite structure, avec leurs collaborateurs et assistants. |
| **Où** | Sur votre poste (Windows, macOS, Ubuntu) ; plusieurs postes reliés par le réseau local ou Tailscale ; un serveur en option. |
| **Avec quelle IA** | Locale (moteur intégré ou Ollama), externe (Anthropic, OpenAI, Mistral…) **pseudonymisée**, ou les deux. |
| **Ce qu'il ne fait pas de lui-même** | Envoyer un courriel (seul votre clic sur « Envoyer » le fait, si vous l'avez autorisé), signer, déposer, fixer une date de procédure. |
| **Sources** | Contrôlées dans la mesure du possible, jamais garanties : voir « [Sources et contrôles](#sources-et-contrôles--ce-qui-est-vérifié-ce-qui-reste-à-vous) ». |

## Votre poste d'abord, le serveur en option

1. **Un poste** : un avocat sur son ordinateur Windows 11, macOS ou Ubuntu 24.04. Installation en quelques minutes, données sur
   l'ordinateur, IA locale possible. Fichiers et sauvegardes sans Nextcloud : [docs/POSTE-SANS-NEXTCLOUD.md](docs/POSTE-SANS-NEXTCLOUD.md).
2. **Plusieurs postes reliés**, sans serveur : par le **réseau local** du cabinet, ou par **Tailscale** (ou Headscale) pour travailler à
   distance et depuis un téléphone, sans ouvrir de port sur Internet. Opérations signées, canal chiffré : [docs/LIAISON-POSTES-5.6.103.md](docs/LIAISON-POSTES-5.6.103.md),
   [docs/ACCES-DISTANCE.md](docs/ACCES-DISTANCE.md).
3. **Un serveur, en option** (Linux, avec Nextcloud), de préférence avec un prestataire qui le tient à jour.

> **IA locale.** Configuration recommandée : **32 Go de mémoire vive et une carte graphique de 8 Go** (NVIDIA, AMD ou Intel) ; AxiorHub
> y installe en un bouton le modèle Gemma 4 26B. Sans carte graphique, il propose un modèle plus léger (Gemma 4 E2B), nettement plus
> lent. Quel modèle pour quel poste : [docs/CHOIX-MODELE-IA.md](docs/CHOIX-MODELE-IA.md).

> **Sécurité, dite franchement.** Un serveur mal tenu est parfois pire qu'un SaaS surtout avec les performances actuelles de l'IA en matière de cyber sécurité.
> Sans prestataire, ou sans les compétences pour mettreà jour et sécuriser un serveur Linux, prenez la version poste.

## Ce que fait l'agent

| | |
|---|---|
| **Aujourd'hui** | Une zone de saisie (« Prépare la réponse au confrère sur le calendrier de procédure »), les projets **À relire**, ce que fait l'agent, la journée, le briefing du matin (écrit ou lu à voix haute), la veille juridique. |
| **Relire et valider** | Chaque projet s'ouvre avec ses sources et ses points « À COMPLÉTER » : valider, ignorer, ouvrir dans l'éditeur, ou demander une nouvelle version en une phrase. |
| **Courriels** | Tri, rattachement au bon dossier, brouillons de réponse déposés dans vos Brouillons (IMAP), messagerie complète ; envoi désactivé par défaut, toujours confirmé. |
| **Documents** | Conclusions, assignations, courriers, mises en demeure, notes, contrats, à partir des pièces du dossier et des modèles du cabinet ; nouvelles versions sans écraser l'original. |
| **Pièces** | Ordre, intitulés, numérotation, tampon, bordereau, PDF unique, découpage pour e-Barreau ; en local, sans IA. |
| **Échéances et agenda** | Dates relevées dans les actes, délais calculés par des règles déterministes (jamais par l'IA), proposés « à confirmer » ; agendas Nextcloud, CalDAV, Google. |
| **Dossiers** | Fiche de travail sourcée, chronologie, faits à valider, recherche dans tout le cabinet, conflits d'intérêts. |
| **Conduite des dossiers** | Un plan par dossier, préparé étape par étape ; vous validez, corrigez ou refusez dans une seule file « À décider ». À l'essai, sur l'impayé commercial français. |
| **Recherche et contrôle** | Recherche juridique tracée sur des sources officielles, contrôle des références d'un écrit (contrôlée, identifiée, à vérifier, anormale). |
| **Style du cabinet** | Vos habitudes d'écriture proposées, appliquées seulement après validation. |
| **IA externe pseudonymisée** | Noms, sociétés, adresses, numéros remplacés par des marqueurs avant tout envoi ; l'aperçu montre ce qui partirait. |

Le détail de chaque fonction est dans le **guide d'utilisation** du logiciel et dans [docs/](docs/). Comptes et rôles :
[docs/COMPTES-ET-ROLES.md](docs/COMPTES-ET-ROLES.md).

<table>
<tr><td><img src="docs/captures/fr/07-pilote.png" alt="Le Pilote : une instruction, un résultat attendu" width="440"></td>
<td><img src="docs/captures/fr/02-dossiers.png" alt="Dossiers du cabinet" width="440"></td></tr>
<tr><td><img src="docs/captures/fr/03-agenda.png" alt="Agenda et tâches" width="440"></td>
<td><img src="docs/captures/fr/04-corporate.png" alt="Corporate : secrétariat juridique" width="440"></td></tr>
<tr><td><img src="docs/captures/fr/09-ia-externe.png" alt="Paramètres › Intelligence artificielle : modèles locaux, routage, IA externe pseudonymisée" width="440"></td>
<td><img src="docs/captures/fr/08-mode-sombre.png" alt="Mode sombre" width="440"></td></tr>
</table>

## Preuves publiques

- **Fiabilité mesurée** : sur vingt dossiers fictifs neufs, traités une seule fois par l'IA locale Muse, **8 sont sans erreur grave** (1er janvier 2027).
  L'objectif de 90 % n'est pas atteint : tout écrit se relit. Erreurs par cause, méthode et réserves : [docs/MESURE-FIABILITE-5.6.135.md](docs/MESURE-FIABILITE-5.6.135.md).
- **Maturité, fonction par fonction** : [docs/MATURITE.md](docs/MATURITE.md).
- **Banc public** : cas fictifs, méthode, notation et commandes pour mesurer vous-même les modèles locaux : [docs/BANC-PUBLIC.md](docs/BANC-PUBLIC.md).
  Aucun score n'y est annoncé avant d'avoir été mesuré.
- **Sécurité** : ce qui sort du poste, signatures des versions, contrôles de chaque livraison : [docs/SECURITE.md](docs/SECURITE.md) ;
  signaler une faille : [SECURITY.md](SECURITY.md).

## Sources et contrôles : ce qui est vérifié, ce qui reste à vous

AxiorHub réduit le risque d'erreur ; il ne le supprime pas. Un modèle d'IA peut se tromper, résumer de travers ou attribuer une phrase à
la mauvaise pièce.

- **Contrôlé** : chaque fait, date ou montant relevé dans une pièce cite son extrait (« documenté » seulement s'il y figure, sinon « à
  vérifier ») ; une décision n'est dite vérifiée qu'après lecture sur la source officielle activée ; les références d'un écrit sont
  contrôlées à la date utile ; chaque nombre du résumé oral est comparé au briefing écrit.
- **Limites** : la correspondance d'un extrait est textuelle ; une pièce mal numérisée peut fausser un extrait ; le sens, la portée et
  l'actualité d'une règle ne sont pas garantis ; les traductions ne sont pas relues par un traducteur juridique.
- **Ce qui vous revient** : ouvrir la source officielle avant toute citation, relire chaque projet avant de le valider, traiter tout
  élément « à vérifier ». Aucune production d'AxiorHub ne remplace votre contrôle professionnel.

## Confidentialité d'abord

- **Une installation = un cabinet.** Les données restent chez vous (poste, messagerie, Nextcloud éventuel).
- **IA locale par défaut.** Une IA externe ne s'active qu'avec votre accord explicite, et tout texte qui sort est pseudonymisé.
- **Aucune donnée n'est transmise à l'auteur du logiciel.** Pas de télémétrie.
- Les captures de ce document n'utilisent que des **données fictives**.

Détails : [docs/CONFIDENTIALITE.md](docs/CONFIDENTIALITE.md).

## Installer

| Version | Pour quoi | Accès | Guide détaillé |
|---|---|---|---|
| **Poste Windows 11** | un avocat sur son ordinateur | cet ordinateur, puis les postes reliés | [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md) |
| **Poste macOS** (12 ou plus, Apple Silicon ou Intel) | un avocat sur son Mac | ce Mac, puis les postes reliés | [docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md) |
| **Poste Ubuntu 24.04** | un avocat sur son ordinateur | cet ordinateur, puis les postes reliés | [docs/GUIDE-POSTE-10-MINUTES.md](docs/GUIDE-POSTE-10-MINUTES.md) |
| **Serveur Linux** (Ubuntu 24.04 LTS, Debian 12) — option, avec un prestataire | le cabinet, tous ses postes, l'application Nextcloud | HTTPS, depuis tous les postes | ci-dessous, [VPS clé en main](docs/INSTALLATION-VPS.md), [serveur existant](docs/INSTALLATION-SERVEUR.md), [Docker](DOCKER-INSTALLATION.md) |
| **ExApp Nextcloud** (développement 0.1, tests seulement) | moteur installé depuis la boutique Nextcloud | comptes Nextcloud | [AxiorHub-Pilote-ExApp](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-ExApp) |

### 1. Version serveur (Linux) — avec un prestataire

Option pour le cabinet qui veut un accès HTTPS depuis tous ses postes et l'application Nextcloud. Prérequis : Ubuntu 24.04 LTS ou
Debian 12 (64 bits), accès `sudo`, 8 Go de mémoire au moins sans IA locale, 80 Go de disque, un nom de domaine en HTTPS, la messagerie
du cabinet (IMAP, SMTP) et Nextcloud.

```bash
sudo git clone --branch v5.6.135 https://github.com/Arthur-Llevelys/AxiorHub-Pilote.git /opt/axiorhub-src
cd /opt/axiorhub-src && sudo python3 scripts/build-release.py /tmp/axiorhub-mail-agent-5.6.135.tar.gz
cd /tmp && tar -xzf axiorhub-mail-agent-5.6.135.tar.gz && cd axiorhub-mail-agent-5.6.135
sudo bash install.sh                                              # code dans /opt/axiorhub-mail-agent, réglages dans /etc/axiorhub-mail-agent
sudo axiorhub-mail configure && sudo axiorhub-mail doctor
sudo python3 /opt/axiorhub-mail-agent/current/install-interface.py   # publication sous le nom HTTPS existant
```

Variante : paquet Debian `axiorhub-pilote_5.6.135_all.deb`. En cas d'échec d'une mise à jour, l'ancienne version reste active
(`sudo python3 upgrade.py --rollback`). Nouveau serveur complet (Nextcloud, Roundcube, OnlyOffice, HTTPS) : voir plus bas.

### 2. Poste Windows 11

1. Téléchargez `AxiorHub-Pilote-Setup-5.6.135.exe` et son `.sha256` depuis la page des versions (*Releases*).
2. Vérifiez l'empreinte : `Get-FileHash .\AxiorHub-Pilote-Setup-5.6.135.exe -Algorithm SHA256`.
3. Lancez l'installateur (sans droits d'administrateur), puis **AxiorHub Pilote** depuis le menu Démarrer.

Prérequis, SmartScreen, données et mise à jour : [docs/INSTALLATION-WINDOWS.md](docs/INSTALLATION-WINDOWS.md). Sur Mac :
[docs/INSTALLATION-MACOS.md](docs/INSTALLATION-MACOS.md).

### 3. Poste Ubuntu 24.04

```bash
sha256sum -c axiorhub-pilote-poste_5.6.135_amd64.deb.sha256
sudo apt install ./axiorhub-pilote-poste_5.6.135_amd64.deb
```

Lancez **AxiorHub Pilote** depuis le menu des applications ; mot de passe local : `axiorhub-pilote --print-password`. Une version
poste n'écoute que son propre ordinateur (`http://127.0.0.1:8769`) ; pour les autres postes, reliez-les (réseau local ou Tailscale).

### 4. Premier réglage (toutes les versions)

Le **guide d'installation** (Paramètres › Guide d'installation) vous mène un écran à la fois ; rien n'est envoyé ni écrit dans la
messagerie pendant le guide. Puis **Paramètres › Connexions** : dossiers, intelligence artificielle, messagerie et agendas, chacun avec
son bouton de test. Commencez en mode **observation**, passez en mode **brouillons** après quelques jours, puis activez les automatismes
un par un.

<p align="center"><img src="docs/captures/fr/06-guide-installation.png" alt="Guide d'installation, étape 1 : vos fonctions" width="440">
&nbsp;<img src="docs/captures/fr/05-parametres.png" alt="Paramètres › Connexions" width="440"></p>

### 5. Application Nextcloud « AxiorHub Pilote »

L'[application Nextcloud](https://github.com/Arthur-Llevelys/AxiorHub-Pilote-Nextcloud) affiche AxiorHub dans Nextcloud. Elle demande
la **version serveur** ; la version poste, elle, se suffit à elle-même (seule ou reliée aux autres postes).

### Installation complète sur un VPS (serveur, option)

AxiorHub Pilote, Nextcloud, Roundcube, OnlyOffice, Apache et HTTPS Let's Encrypt en une fois, en une heure environ :

1. louer un VPS (Debian 12 ou Ubuntu 24.04, centre de données dans l'Union européenne) ;
2. créer quatre noms DNS vers son adresse : `agent.`, `cloud.`, `webmail.`, `office.` + votre domaine ;
3. lancer `sudo bash deploy/vps/install-vps.sh` depuis `/opt/axiorhub-src` : il génère les mots de passe, obtient les certificats et
   règle Nextcloud ;
4. créer le premier administrateur sur `https://agent.votre-domaine/signup` avec le code privé de première inscription ;
5. planifier la sauvegarde chiffrée hors du serveur (`deploy/vps/backup.sh`) et tester une restauration.

Pas à pas, fichier `.env`, mises à jour et problèmes fréquents : [docs/INSTALLATION-VPS.md](docs/INSTALLATION-VPS.md) ; pas à pas complet (DNS, `.env` détaillé, douze étapes) : [docs/INSTALLATION-VPS-PAS-A-PAS.md](docs/INSTALLATION-VPS-PAS-A-PAS.md).

## Garanties et continuité

- **Socle activé par défaut** : messagerie, dossiers, rédaction, agenda et délais ; le reste s'active selon vos besoins, avec sa
  maturité affichée. Le logiciel n'est jamais la seule source de vos délais.
- **Continuité** (si le projet s'arrête, export intégral, signature des mises à jour) : [CONTINUITE.md](CONTINUITE.md).
- **Conformité** (RGPD, secret professionnel, Loi 25), à adapter par le cabinet : [docs/CONFORMITE-CABINET.md](docs/CONFORMITE-CABINET.md).
- **Adoption mesurée et testeurs** : [docs/PROTOCOLE-ADOPTION.md](docs/PROTOCOLE-ADOPTION.md), [docs/TESTEURS-PACKS.md](docs/TESTEURS-PACKS.md).
- **Outils du cabinet** (Word, Outlook, e-Barreau, Portalis) : [docs/INTEGRATIONS-OUTILS.md](docs/INTEGRATIONS-OUTILS.md).
- **Modèle économique** : le logiciel reste gratuit et libre. L'installation, le support et l'hébergement peuvent être confiés à des
  prestataires nommés, ou à l'auteur à titre accessoire de son activité ; conditions sur demande.

Architecture : [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Développer

```bash
python3 -m unittest discover -s tests -p 'test_*.py' -q
python3 scripts/privacy-scan.py
python3 scripts/build-release.py dist/axiorhub-mail-agent-5.6.135.tar.gz
python3 scripts/build-deb.py dist/axiorhub-pilote-poste_5.6.135_amd64.deb --archive dist/axiorhub-mail-agent-5.6.135.tar.gz --variant poste
python scripts/build-windows.py dist/windows   # sous Windows, après pip install -r scripts/windows-requirements.txt
```

Python 3.11 ou plus récent, bibliothèque standard pour le cœur, Waitress pour le serveur web ; Poppler, Tesseract et LibreOffice pour
les PDF, l'OCR et les documents. Contribuer : [CONTRIBUTING.md](CONTRIBUTING.md) · Sécurité : [SECURITY.md](SECURITY.md) · Historique :
[CHANGELOG.md](CHANGELOG.md).

## Licence et mention d'auteur

Le code est distribué sous **GNU Affero General Public License v3.0 ou ultérieure**. Vous pouvez l'utiliser, l'étudier,
le modifier et le redistribuer ; si vous proposez une version modifiée à des utilisateurs à travers un réseau, vous
devez leur donner accès à son code source.

Condition additionnelle (article 7 b de l'AGPL) : toute version modifiée ou redistribuée conserve la mention
**« AxiorHub Pilote — créé par Timo RAINIO »** dans le fichier `NOTICE`, la page « À propos » et le pied du menu.

Le nom AxiorHub Pilote et le logo ne sont pas couverts par l'AGPL : voir [TRADEMARKS.md](TRADEMARKS.md) et
[LOGO-LICENSE.md](LOGO-LICENSE.md). Une version modifiée doit porter son propre nom.

> AxiorHub Pilote est un outil de préparation. Il ne remplace ni le jugement ni la responsabilité de l'avocat : toute
> production doit être relue avant envoi, signature, dépôt ou communication à un tiers.

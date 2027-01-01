# Poste de travail macOS

AxiorHub Pilote s'installe aussi comme une application macOS (5.6.117), sur le modèle des postes Windows 11 et Ubuntu 24.04 : tout
fonctionne sur le Mac, sans serveur. L'interface n'écoute que sur l'adresse locale `127.0.0.1` ; la page s'ouvre dans une fenêtre
d'application de Microsoft Edge, de Google Chrome ou de Chromium s'ils sont installés, sinon dans votre navigateur par défaut
(Safari). Elle se connecte par un jeton à usage unique, valable deux minutes. Une petite fenêtre « AxiorHub Pilote » reste ouverte :
**Rouvrir la fenêtre** et **Quitter** (ou Cmd-Q), qui arrête l'application et ses services.

> **Version nouvelle, construite et essayée par l'intégration continue sur des Mac (Apple Silicon et Intel), pas encore chez un
> utilisateur.** Signalez tout écart (carte « Signaler une anomalie » de l'application).

## Ce qu'il faut

| Élément | Rôle | Obligatoire |
|---|---|---|
| macOS 12 (Monterey) ou plus récent, Mac Apple Silicon (M1 et suivants) ou Intel | système | oui |
| L'image disque de votre processeur : `…-macos-arm64.dmg` (Apple Silicon) ou `…-macos-x86_64.dmg` (Intel) | application | oui |
| [Ollama pour macOS](https://ollama.com/download/mac) ou un fournisseur d'IA configuré dans Paramètres | modèle de langue | oui, l'un ou l'autre |
| Microsoft Edge, Google Chrome ou Chromium | fenêtre d'application sans barre d'adresse ; sinon Safari | non |
| Tesseract OCR (avec la langue française) et Poppler, par [Homebrew](https://brew.sh) : `brew install tesseract tesseract-lang poppler` | lecture des PDF numérisés | non |
| LibreOffice (`/Applications/LibreOffice.app`) | conversions de documents Word et PDF | non |
| Microsoft Word | « Ouvrir dans Word » (sinon LibreOffice, sinon l'application par défaut) | non |
| eSpeak NG (`brew install espeak-ng`) | voix de secours | non |

Python n'est pas nécessaire : il est inclus dans l'application. Le menu  › **À propos de ce Mac** indique le processeur (« Puce
Apple » ou « Intel »).

## Installer

1. Téléchargez `AxiorHub-Pilote-<version>-macos-<arm64 ou x86_64>.dmg` et son fichier `.sha256` depuis la page des versions du
   dépôt.
2. Vérifiez l'empreinte dans le Terminal ; elle doit être identique au contenu du fichier `.sha256` :

   ```sh
   shasum -a 256 ~/Downloads/AxiorHub-Pilote-5.6.135-macos-arm64.dmg
   ```

3. Ouvrez l'image disque et glissez **AxiorHub Pilote** sur **Applications**. Si vous ouvrez l'application directement depuis
   l'image disque, elle propose elle-même de se copier dans Applications (`/Applications`, ou `~/Applications` si votre compte ne
   peut pas écrire dans le dossier commun), de lancer les services à l'ouverture de session, puis de s'ouvrir.
4. Éjectez l'image disque.

### « Ouvrir quand même » (application non signée par Apple)

Tant que le cabinet n'a pas d'identifiant Apple Developer, l'application n'est ni signée par Apple ni « notarisée ». Au premier
lancement, macOS affiche « Apple n'a pas pu confirmer que “AxiorHub Pilote” ne contenait pas de logiciel malveillant » (ou « ne peut
pas être ouvert car le développeur ne peut pas être vérifié »). L'empreinte vérifiée à l'étape 2 garantit que le fichier est celui
publié. Pour l'ouvrir :

1. Cliquez sur **Terminé** (ou **OK**) dans le message ; ne mettez pas l'application à la Corbeille.
2. Ouvrez **Réglages Système › Confidentialité et sécurité**, descendez jusqu'à la rubrique **Sécurité** : la ligne « “AxiorHub
   Pilote” a été bloqué… » propose **Ouvrir quand même**. Cliquez dessus, puis confirmez avec votre mot de passe ou Touch ID.
3. Dans la nouvelle fenêtre, cliquez sur **Ouvrir**. macOS s'en souvient : les lancements suivants se font normalement.

Sur macOS 14 et plus ancien, on peut aussi faire **clic droit (ou Contrôle-clic) sur l'application › Ouvrir**, puis **Ouvrir**.
Si macOS dit que l'application « est endommagée », c'est que le fichier téléchargé a été modifié : retéléchargez-le et vérifiez
l'empreinte ; ne contournez pas cet avertissement.

L'installation se fait pour l'utilisateur courant :

| Contenu | Emplacement |
|---|---|
| Application | `/Applications/AxiorHub Pilote.app` (ou `~/Applications`) |
| Configuration, mémoire des dossiers, état | `~/Library/Application Support/AxiorHub Pilote/donnees` |
| Démo (cabinet fictif) | `~/Library/Application Support/AxiorHub Pilote/demo` |
| Journaux | `~/Library/Logs/AxiorHub Pilote` (lisibles dans l'application Console) |
| Lancement à l'ouverture de session (au choix) | `~/Library/LaunchAgents/com.axiorhub.pilote.plist` |
| Clé du coffre des secrets | trousseau de session (« AxiorHub Pilote », application Trousseaux d'accès) |

Installation sans fenêtre, par exemple pour un déploiement sur plusieurs Mac (depuis l'image disque montée) :

```sh
"/Volumes/AxiorHub Pilote 5.6.135/AxiorHub Pilote.app/Contents/MacOS/AxiorHub Pilote" --installer
/Applications/AxiorHub\ Pilote.app/Contents/MacOS/AxiorHub\ Pilote --demarrage-session activer
```

`--demarrage-session desactiver` retire le lancement à l'ouverture de session.

## Premier lancement

Ouvrez **AxiorHub Pilote** depuis le dossier Applications ou le Launchpad. Les services (interface, travaux, veille de la messagerie,
passage périodique de l'agent) démarrent en arrière-plan et la page s'ouvre sur **Paramètres** pour le premier réglage :

1. **Dossier de travail** : bouton « 📁 Choisir… », par exemple un dossier synchronisé par le client Nextcloud ;
2. **Modèle d'IA** : Ollama local (`http://127.0.0.1:11434`) ou un fournisseur externe pseudonymisé ;
3. **Messagerie** (facultative) : IMAP, dossier Brouillons ;
4. **Agendas** (facultatifs) : Nextcloud, CalDAV ou Google Agenda.

**Configurer l'IA locale** : Paramètres › IA › « Configurer l'IA locale » cherche Ollama (adresse réglée, puis `127.0.0.1:11434`)
et son programme (`/Applications/Ollama.app`, Homebrew `/opt/homebrew/bin` ou `/usr/local/bin`), sans rien lancer : installé mais
arrêté, ouvrez l'application Ollama ; absent, installez-la depuis [ollama.com/download](https://ollama.com/download). La suite
(modèles installés, suggestions, téléchargement confirmé, réglages, essai court) est la même que sous Windows et Ubuntu.

**Secrets** : la clé qui chiffre le coffre des secrets (mots de passe de messagerie, clés d'API) est rangée dans le trousseau de
session de macOS, pas dans un fichier : une copie du dossier `Application Support` (sauvegarde Time Machine, disque emporté) ne suffit
plus à lire les secrets. Limites : un programme qui tourne sous votre propre compte peut demander l'élément au trousseau comme le fait
AxiorHub (outil `security` d'Apple) ; si le trousseau est indisponible, la clé reste dans un fichier privé, comme sous Windows et
Ubuntu. La sauvegarde chiffrée d'AxiorHub (Paramètres › Sauvegarde) emporte la clé, pour une restauration sur un autre ordinateur.

**Ouvrir avec** : « Ouvrir dans Word » utilise Microsoft Word s'il est installé, sinon LibreOffice ; un PDF s'ouvre dans
l'application par défaut (Aperçu) ; « Afficher dans le dossier » ouvre le Finder sur le fichier sélectionné.

Ce qui n'existe pas encore sous macOS, et le dit à l'écran :

- **Open WebUI installé sur ce poste** (Paramètres › Open WebUI) : utilisez l'Open WebUI du cabinet ;
- **moteur de dictée Whisper** : la dictée par défaut, TinyASR, fonctionne dans la page sans rien installer (français et allemand) ;
- **Tesseract/Poppler inclus** : installez-les par Homebrew (tableau ci-dessus).

Quitter (bouton **Quitter** ou Cmd-Q dans la petite fenêtre) arrête l'application et ses services, sauf s'ils ont été lancés à
l'ouverture de session : ils continuent alors, et la fenêtre se ferme seulement.

**Application Nextcloud « AxiorHub Pilote » sur un poste : mode découverte, pour des tests seulement.** Mêmes réglages que sous
Windows (voir [INSTALLATION-WINDOWS.md](INSTALLATION-WINDOWS.md), adresse `http://127.0.0.1:8769/agent-courriel`) : AxiorHub n'est
alors joignable que depuis ce Mac, s'arrête avec lui, et les échanges locaux ne sont pas chiffrés (HTTP) ; pour le travail du cabinet,
installez la version serveur (Linux, HTTPS), plus sûre.

## Mettre à jour

**Paramètres › Confort et maintenance › Mises à jour › « Mettre à jour vers X »** : AxiorHub télécharge l'archive de votre processeur
(`AxiorHub-Pilote-X-macos-<arm64|x86_64>.zip`), son empreinte et sa signature, et vérifie les deux (même vérification que sous Windows
et Ubuntu, voir [MISE-A-JOUR-SIGNEE.md](MISE-A-JOUR-SIGNEE.md)). Il arrête ensuite ses services, remplace l'application (l'ancienne va
à la Corbeille) et se rouvre dans la nouvelle version. Si le dossier de l'application n'est pas modifiable par votre compte, la mise à
jour s'arrête sans rien changer : installez alors la nouvelle image disque comme la première fois. La configuration et les données
sont toujours conservées.

## Désinstaller

```sh
/Applications/AxiorHub\ Pilote.app/Contents/MacOS/AxiorHub\ Pilote --desinstaller
```

Les services sont arrêtés, le lancement à l'ouverture de session est retiré et l'application va à la Corbeille. Une question permet
de mettre aussi les données à la Corbeille ; par défaut elles restent dans `~/Library/Application Support/AxiorHub Pilote`. Rien n'est
effacé définitivement : la Corbeille se vide quand vous le décidez. Glisser l'application à la Corbeille sans cette commande laisse le
lancement à l'ouverture de session en place : retirez-le d'abord (`--demarrage-session desactiver`) ou dans **Réglages Système ›
Général › Ouverture › Autoriser en arrière-plan**.

## Construire l'application depuis les sources

Sur un Mac (une construction par processeur : un Mac Apple Silicon produit l'image `arm64`, un Mac Intel l'image `x86_64`), avec
Python 3.12 de python.org :

```sh
python3 -m pip install -r scripts/macos-requirements.txt
python3 scripts/build-macos.py dist/macos
```

Le dossier `dist/macos` contient l'image disque `.dmg`, l'archive `.zip` de l'application (mise à jour signée) et leurs empreintes
`.sha256`. Sous Windows ou Linux, `build-macos.py` s'arrête (« à lancer sur un Mac ») ; `--preparer DOSSIER` produit seulement la
partie préparatoire (Info.plist, LaunchAgent d'exemple, icône `.icns`, fichier de construction PyInstaller).

**Signature et notarisation Apple (prévues, désactivées)** : elles s'activent quand le cabinet dispose d'un identifiant Apple
Developer, par des variables d'environnement, jamais dans le code :

- `APPLE_DEVELOPER_ID` : identité « Developer ID Application: … » présente dans le trousseau du Mac de construction ;
- `APPLE_NOTARY_PROFILE` : profil créé une fois par `xcrun notarytool store-credentials` (le mot de passe reste dans le trousseau),
  ou `APPLE_API_KEY_PATH`, `APPLE_API_KEY_ID` et `APPLE_API_ISSUER` (clé d'API App Store Connect).

Sans elles, l'application porte seulement la signature « ad hoc » de PyInstaller (exigée pour lancer un programme sur Apple Silicon)
et la rubrique « Ouvrir quand même » ci-dessus s'applique. 5.6.128 : sur GitHub, l'identité vient des secrets du dépôt et
l'application elle-même est notarisée ; marche à suivre dans `docs/SIGNATURE-EDITEURS.md`. L'intégration continue (tâche `macos`, Mac Apple Silicon et Intel)
construit l'application et l'image disque, lance l'application sans fenêtre jusqu'à sa page de santé puis l'arrête, et rejoue les
parcours principaux sous WebKit (moteur de Safari) et Chromium.

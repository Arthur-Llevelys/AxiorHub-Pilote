# Poste de travail Windows 11

AxiorHub Pilote s'installe aussi comme une application de bureau Windows 11, sur le modèle du poste Ubuntu 24.04 : tout
fonctionne sur l'ordinateur, sans serveur. L'interface n'écoute que sur l'adresse locale `127.0.0.1` ; la fenêtre
s'ouvre avec Microsoft Edge en mode application et se connecte par un jeton à usage unique, valable deux minutes.

## Ce qu'il faut

| Élément | Rôle | Obligatoire |
|---|---|---|
| Windows 11, 64 bits | système | oui |
| Microsoft Edge | fenêtre de l'application (présent d'origine) | oui |
| Moteur d'IA local : **Unsloth Studio** (par défaut, installé depuis Paramètres › IA) ou [Ollama pour Windows](https://ollama.com/download/windows) ; ou un fournisseur d'IA configuré dans Paramètres | modèle de langue | oui, l'un ou l'autre |
| Tesseract OCR et Poppler (avec la langue française) | lecture des PDF numérisés : **inclus dans l'installateur** | non |
| Moteur des voix naturelles Piper | lecture à voix haute avec les voix Piper : **inclus dans l'installateur** (5.6.123) ; les voix se téléchargent depuis Paramètres › Voix | non |
| Serveur Chatterbox de « Ma voix » | voix clonée de l'utilisateur : **installé par boutons** depuis Paramètres › Voix › Ma voix (5.6.123) | non |
| LibreOffice | conversions de documents Word et PDF | non |
| eSpeak NG | voix de secours | non |
| Poppler | lecture des PDF ; sinon `pypdf` et PDFium, inclus, prennent le relais (aperçus Word compris) | non |
| Dictée sur le poste : moteur inclus ; modèle téléchargé depuis Paramètres › Voix ; composant Microsoft Visual C++ (souvent déjà présent) | transcription de la voix sur le poste, voir [DICTEE-POSTE.md](DICTEE-POSTE.md) | non |

Python n'est pas nécessaire : il est inclus dans l'application.

## Installer

1. Téléchargez `AxiorHub-Pilote-Setup-<version>.exe` et son fichier `.sha256` depuis la page des versions du dépôt.
2. Vérifiez l'empreinte dans PowerShell ; elle doit être identique au contenu du fichier `.sha256` :

   ```powershell
   Get-FileHash .\AxiorHub-Pilote-Setup-5.6.135.exe -Algorithm SHA256
   ```

3. Double-cliquez sur l'installateur. L'application n'étant pas signée par un éditeur, Windows SmartScreen peut afficher
   « Windows a protégé votre ordinateur » : cliquez sur **Informations complémentaires**, puis **Exécuter quand même**. (La signature
   de code est prête dans les outils de construction ; elle servira dès qu'un certificat sera fourni : `docs/SIGNATURE-EDITEURS.md`.)
4. Choisissez les raccourcis (menu Démarrer, Bureau, lancement à l'ouverture de session) puis **Installer**.

L'installation se fait pour l'utilisateur courant, sans droits d'administrateur :

| Contenu | Emplacement |
|---|---|
| Application | `%LOCALAPPDATA%\Programs\AxiorHub Pilote` |
| Configuration, mémoire des dossiers, état | `%LOCALAPPDATA%\AxiorHub Pilote\donnees` |
| Journaux | `%LOCALAPPDATA%\AxiorHub Pilote\journaux` |

Installation sans fenêtre, par exemple pour un déploiement sur plusieurs postes :

```powershell
.\AxiorHub-Pilote-Setup-5.6.135.exe --silencieux --demarrage
```

Options : `--sans-bureau`, `--sans-raccourcis`, `--demarrage` (lancement à l'ouverture de session), `--lancer`
(ouvrir l'application à la fin).

## Premier lancement

Ouvrez **AxiorHub Pilote** depuis le menu Démarrer. Les services (interface, travaux, veille de la messagerie, passage
périodique de l'agent) démarrent en arrière-plan et la fenêtre s'ouvre sur **Paramètres** pour le premier réglage :

1. **Dossier de travail** : bouton « 📁 Choisir… », par exemple un dossier synchronisé par le client Nextcloud ;
2. **Modèle d'IA** : Unsloth Studio (moteur local par défaut, voir ci-dessous), Ollama local (`http://127.0.0.1:11434`) ou un fournisseur
   externe pseudonymisé ;
3. **Messagerie** (facultative) : IMAP, dossier Brouillons ;
4. **Agendas** (facultatifs) : Nextcloud, CalDAV ou Google Agenda.

**Unsloth Studio, moteur local par défaut (5.6.122)** : Paramètres › IA › « Moteur local » › **Préparer l'installation** (administrateur).
AxiorHub télécharge le script officiel d'Unsloth (`unsloth.ai`), affiche son empreinte SHA-256, le modèle proposé pour ce poste et
l'espace nécessaire ; **Installer** lance le script dans le dossier d'AxiorHub (sans droit d'administrateur de Windows), télécharge le
modèle vérifié, puis AxiorHub démarre Unsloth Studio avec lui, sur ce poste seulement (`127.0.0.1`), outils coupés. Vous pouvez garder
ou choisir Ollama à la place (choix « Ollama » de la même carte) ; un cabinet déjà réglé sur Ollama le garde.

**Configurer l’IA locale avec Ollama (5.6.122)** : Paramètres › IA › « Configurer l’IA locale » (et l’étape « IA » du guide) cherche Ollama
(adresse réglée, puis `127.0.0.1:11434`) et l’exécutable dans `%LOCALAPPDATA%\Programs\Ollama`, sans rien lancer : installé mais
arrêté, démarrez Ollama depuis le menu Démarrer ; absent, installez-le depuis [ollama.com/download](https://ollama.com/download). Il
lit la mémoire et la carte graphique du poste (registre Windows en lecture, `nvidia-smi` s’il existe), liste les modèles installés,
suggère des modèles adaptés d’après un catalogue vérifié, les télécharge par Ollama après votre confirmation (accès réseau d’Ollama
à son registre), applique la répartition, puis fait un essai court. « Revenir aux réglages précédents » défait la configuration.
Ollama sur un autre ordinateur du cabinet : saisissez son adresse IP privée (jamais une adresse publique).

Fermer la fenêtre arrête l'application et ses services. Un second lancement ouvre une nouvelle fenêtre sur l'instance déjà
active.

**Application Nextcloud « AxiorHub Pilote » avec un poste : l’application Nextcloud demande la version serveur ; la version poste, elle, se suffit à elle-même.** La version poste n’écoute que son propre ordinateur. *Nextcloud installé sur ce même ordinateur* (ou dans Docker Desktop sous Windows) : dans AxiorHub, Paramètres › Connexions › Application Nextcloud, cochez « Autoriser la liaison des comptes depuis Nextcloud (même ordinateur) » ; dans Nextcloud, Paramètres personnels › AxiorHub Pilote, adresse `http://127.0.0.1:8769/agent-courriel` (Docker Desktop : `http://host.docker.internal:8769/agent-courriel`), cochez « Moteur sur ce serveur (adresse locale) », puis l’identifiant et le mot de passe locaux affichés sur la même page d’AxiorHub ; l’interface s’affiche dans Nextcloud avec un bandeau d’avertissement permanent. *Nextcloud hébergé* : saisissez `http://127.0.0.1:8769/agent-courriel/` dans « Adresse de mon AxiorHub local » ; l’entrée « Mon AxiorHub local » ouvre AxiorHub dans un onglet du navigateur (ni Pilote, ni recherche, ni affichage dans Nextcloud). **Avertissement** : AxiorHub n’est alors joignable que depuis cet ordinateur, s’arrête avec lui, et les échanges locaux ne sont pas chiffrés (HTTP) ; pour le travail du cabinet, installez la version serveur (Linux, HTTPS), plus sûre. Sur un poste, AxiorHub peut aussi utiliser les fichiers de votre Nextcloud (Guide d’installation › Documents) ou un dossier synchronisé par le client Nextcloud.

**Modifier les documents Word dans AxiorHub (5.6.128)** : sans serveur de documents, AxiorHub affiche les .docx en aperçu (lecture
seule) et les ouvre dans Word sur le poste. Pour les modifier dans AxiorHub, installez EuroOffice ou OnlyOffice dans Docker Desktop
avec son secret JWT : [INSTALLATION-EDITEUR-DOCUMENTS.md](INSTALLATION-EDITEUR-DOCUMENTS.md), parcours B (adresse du serveur
`http://127.0.0.1:8080`, adresse de rappel `http://host.docker.internal:8769/agent-courriel`).

**Dictée sur un Windows neuf** : elle a besoin du composant gratuit « Visual C++ » de Microsoft, présent sur la plupart des ordinateurs mais pas
sur un Windows tout neuf. AxiorHub n'a pas le droit de le fournir. S'il manque, l'écran **Voix** le dit et donne le lien officiel ; l'installer
demande les droits d'administrateur et prend une minute.

**PostgreSQL (facultatif, 5.6.134)** : la conduite des dossiers et vos discussions peuvent être rangées dans PostgreSQL. AxiorHub contient le
composant qui s'y connecte, rien d'autre n'est à télécharger pour cela. PostgreSQL lui-même est un programme séparé, à installer depuis
[postgresql.org](https://www.postgresql.org/download/) sur cet ordinateur ou sur un serveur. Ensuite, dans AxiorHub : **Conduite des dossiers ›
Régler PostgreSQL › Préparer PostgreSQL pour moi**. Donnez le compte d'administration choisi pendant l'installation de PostgreSQL : AxiorHub crée
sa base et son utilisateur, essaie la connexion, puis copie et compare tout. Ce mot de passe n'est pas gardé. Sans PostgreSQL, choisissez la base
intégrée : tout fonctionne, et vous pourrez changer plus tard.

## Mettre à jour

Lancez l'installateur de la nouvelle version : l'application est remplacée, la configuration et les données sont conservées.
Un poste en mode serveur se met à jour comme d'habitude (voir [INSTALLATION-SERVEUR.md](INSTALLATION-SERVEUR.md)).

## Désinstaller

**Paramètres Windows › Applications › Applications installées › AxiorHub Pilote › Désinstaller.** Les services sont arrêtés,
puis une question permet de supprimer aussi les données ; par défaut elles restent dans `%LOCALAPPDATA%\AxiorHub Pilote`.

## Construire l'installateur depuis les sources

Sur un poste Windows avec Python 3.12 :

```powershell
python -m pip install -r scripts\windows-requirements.txt
python scripts\build-windows.py dist\windows
```

La construction s'arrête si les paquets de Python ne sont pas exactement ceux de `windows-requirements.txt` : un installateur construit sur un
poste de travail embarquerait sinon des programmes sans rapport. Le plus sûr est de reprendre l'application construite par l'intégration continue
(`axiorhub-pilote-windows-application`), puis d'y ajouter la lecture des scans et la dictée :

```powershell
python scripts\build-windows.py dist\windows --depuis AxiorHub-Pilote-5.6.135-windows.zip
python scripts\essai-installation-windows.py --setup dist\windows\AxiorHub-Pilote-Setup-5.6.135.exe --complet
```

La seconde commande installe le résultat dans un dossier jetable, le démarre et vérifie chaque composant, sans toucher à une installation existante.

Le dossier `dist\windows` contient l'installateur, une archive `.zip` de l'application (déploiement sans installateur) et
leurs empreintes `.sha256`.

Moteur de dictée (5.6.110) : préparez sa copie réduite avec `python scripts\preparer-dictee.py ARCHIVES SORTIE`, puis définissez
`$env:AXIORHUB_WIN_DICTEE = "SORTIE\windows"` avant la construction. Sans cette variable, l'application est construite sans moteur de
dictée (un avertissement l'indique). Voir [DICTEE-POSTE.md](DICTEE-POSTE.md). L'intégration continue construit le même installateur à chaque envoi sur le dépôt.

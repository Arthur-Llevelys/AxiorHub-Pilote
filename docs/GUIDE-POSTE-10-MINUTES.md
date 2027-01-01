# AxiorHub Pilote sur un poste Ubuntu 24.04 : démarrer en dix minutes

Ce guide installe l’application de bureau sur un ordinateur sous Ubuntu 24.04 (64 bits) et vous mène jusqu’au premier briefing.
Rien ne quitte votre poste : l’intelligence artificielle, la voix et les données restent chez vous.

## Ce qu’il vous faut

| Élément | Pourquoi | Si vous ne l’avez pas |
|---|---|---|
| Ubuntu 24.04 et un compte avec `sudo` | installation du paquet | toute autre version récente d’Ubuntu ou de Debian convient en général |
| Une boîte de courriel IMAP (identifiant, mot de passe d’application) | lecture des courriels, brouillons dans votre dossier Brouillons | l’agent travaille alors seulement sur les dossiers |
| Vos dossiers : dossier synchronisé par le client Nextcloud, partage monté, ou Nextcloud par WebDAV | pièces, actes, projets déposés | un simple dossier local suffit pour essayer |
| Ollama avec un modèle adapté à votre machine (`gemma4:26b` avec 32 Go de mémoire et une carte graphique ; `qwen3.5:9b` sur un poste plus léger) | rédaction, analyse, contrôle | sur ce poste (GPU conseillé) ou sur une machine du cabinet |
| Facultatif : Kokoro (voix de qualité) ; sinon eSpeak NG, installé avec le paquet | lecture du briefing et des réponses | la lecture reste disponible avec eSpeak |
| Facultatif : la dictée sur le poste (moteur fourni avec le paquet ; modèle de 60 à 574 Mo téléchargé depuis Paramètres › Voix) | vous parlez, AxiorHub écrit, sans service extérieur | voir [DICTEE-POSTE.md](DICTEE-POSTE.md) ; sans elle, tout se saisit au clavier |

Comptez dix minutes pour l’installation et le premier lancement, plus le temps de téléchargement du modèle Ollama (environ 18 Go pour `gemma4:26b`, 7 Go pour `qwen3.5:9b`).

## 1. Installer Ollama et un modèle (3 minutes, hors téléchargement)

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull gemma4:26b   # ou : ollama pull qwen3.5:9b
```

Si Ollama tourne déjà sur une autre machine du cabinet (par exemple `192.168.1.115`), vous indiquerez son adresse à l’étape 4 ;
sur cette machine, lancez Ollama avec `OLLAMA_HOST=0.0.0.0`.

## 2. Installer AxiorHub Pilote (2 minutes)

Téléchargez `axiorhub-pilote-poste_<version>_amd64.deb` et son `.sha256`, puis :

```bash
sha256sum -c axiorhub-pilote-poste_*_amd64.deb.sha256
sudo apt install ./axiorhub-pilote-poste_*_amd64.deb
```

`apt` installe en même temps Python, la fenêtre d’application (WebKitGTK), LibreOffice Writer, Tesseract, Poppler et eSpeak NG.

## 3. Premier lancement (1 minute)

Ouvrez le menu des applications et lancez **AxiorHub Pilote**, ou tapez `axiorhub-pilote` dans un terminal.

Au premier lancement, l’application :

1. crée une configuration sans aucun secret et un compte local dans `~/.local/share/axiorhub-pilote` ;
2. démarre les services en arrière-plan (interface sur `127.0.0.1:8769`, worker, veille des courriels, passages de l’agent) ;
3. ouvre sa fenêtre, déjà connectée, sur l’assistant d’installation.

Si la fenêtre n’apparaît pas, le terminal indique l’adresse à ouvrir dans un navigateur et où lire le mot de passe local
(`axiorhub-pilote --print-password`).

## 4. Renseigner l’assistant d’installation (3 minutes)

L’assistant demande, dans l’ordre : la messagerie IMAP, l’emplacement des dossiers (dossier local ou Nextcloud), l’adresse
d’Ollama et le modèle. Chaque rubrique a un bouton de test ; rien n’est enregistré tant que le test n’est pas passé.

Ces réglages restent modifiables ensuite dans **Paramètres**, page unique, rangée par rubriques (l’image montre une version plus ancienne) :

![Paramètres : rubrique Connexions](captures/poste-parametres.png)

### Configurer l’IA locale (5.6.108)

À l’étape « IA » du guide, et à tout moment dans **Paramètres › IA › Configurer l’IA locale** (administrateur), l’assistant :

1. **cherche Ollama** à l’adresse réglée, puis sur `127.0.0.1:11434` et `localhost` ; il indique s’il répond (et sa version), s’il est
   installé mais arrêté, ou absent. Il ne lance rien : la commande officielle (`curl -fsSL https://ollama.com/install.sh | sh`,
   `sudo systemctl start ollama`) est affichée pour que vous la lanciez vous-même. Ollama sur une autre machine du cabinet : saisissez
   son adresse (IP du réseau privé ou nom `….local`) ; une adresse publique est refusée. La variable `OLLAMA_HOST` n’est jamais utilisée
   d’office : si elle existe, elle est seulement montrée ;
2. **évalue la machine** d’Ollama (mémoire vive, cœurs, carte graphique et mémoire vidéo via `/proc/meminfo` et `nvidia-smi`/`rocm-smi`
   s’ils existent ; pour un Ollama distant, modèles chargés et mémoire vidéo que vous saisissez) et la range en classe légère, moyenne ou
   forte ;
3. **liste les modèles installés** (taille, paramètres, contexte, capacités) ; un modèle « :cloud » est signalé non local et jamais proposé ;
4. **suggère** une répartition (rapide, analyse et rédaction, contrôle, embeddings de la recherche, préréglage du conseil de modèles) d’après
   un catalogue de modèles vérifiés (licence, lien officiel, date du relevé), en privilégiant ce qui est déjà installé ;
5. **télécharge** un modèle suggéré seulement après votre confirmation (nom, taille, place libre, licence) : c’est Ollama qui accède alors à
   son registre public ; progression visible, annulation, reprise, un seul téléchargement à la fois ;
6. **applique** la configuration, puis fait un **essai court** (une question fictive à chaque modèle, durée mesurée). « Revenir aux
   réglages précédents » défait tout. Un changement du modèle d’embeddings est annoncé et confirmé à part : l’index de recherche est
   recalculé au fil de l’indexation habituelle.

## 5. Le premier briefing (1 minute)

Sur **Aujourd’hui**, la barre des routines propose **Briefing › Lancer**. Le briefing du matin s’affiche dans « Routines du cabinet »
et peut être lu à voix haute depuis le Pilote (« Écouter le briefing »).

![Aujourd’hui : routines, À décider, À relire, activité de l’agent, journée](captures/poste-aujourdhui.png)

## 6. Confier une première mission

Le bouton robot, à droite, ouvre le **Pilote**. Écrivez ou dictez une instruction, choisissez éventuellement un dossier et un
résultat attendu, puis **Envoyer l’instruction**. Le Pilote annonce ce qu’il va produire, travaille, et dépose le résultat :
réponse dans le fil, projet Word dans le dossier, brouillon dans votre messagerie. Rien n’est envoyé ni signé.

![Pilote : instruction, dossier, résultat attendu, envoi](captures/poste-pilote.png)

La page **Documents** permet aussi de demander un document précis (courrier, note, conclusions) ; les projets déposés et les documents à relire y apparaissent, ainsi que dans **À relire** :

![Documents : demander un document à l’agent](captures/poste-documents.png)

**Dossiers** découvre les dossiers sous la racine configurée (actifs, en sommeil, à confirmer, archivés) ; chaque dossier a sa fiche : pièces, échéances, courriels, actes et missions :

![Dossiers : portefeuille du cabinet](captures/poste-dossiers.png)

## Au quotidien

- Fermer la fenêtre arrête les services. Pour qu’AxiorHub travaille en permanence (veille des courriels, briefing du matin) :

```bash
systemctl --user enable --now axiorhub-pilote
```

  La fenêtre se contente alors de se connecter aux services déjà actifs.
- `axiorhub-pilote --status` : état des services et emplacement des dossiers ; `axiorhub-pilote --stop` : arrêt.
- Journaux : `~/.local/state/axiorhub-pilote/` (`interface.log`, `worker.log`, `veille.log`, `passage.log`).
- Mise à jour : installer le nouveau paquet avec `sudo apt install ./axiorhub-pilote-poste_<nouvelle version>_amd64.deb` ; données et réglages sont conservés.
- Désinstaller : `sudo apt remove axiorhub-pilote-poste` ; vos données restent dans `~/.local/share/axiorhub-pilote` jusqu’à ce que vous les supprimiez.

**Application Nextcloud « AxiorHub Pilote » avec un poste : l’application Nextcloud demande la version serveur ; la version poste, elle, se suffit à elle-même.** La version poste n’écoute que son propre ordinateur. *Nextcloud installé sur ce même ordinateur* (ou dans Docker Desktop sous Windows) : dans AxiorHub, Paramètres › Connexions › Application Nextcloud, cochez « Autoriser la liaison des comptes depuis Nextcloud (même ordinateur) » ; dans Nextcloud, Paramètres personnels › AxiorHub Pilote, adresse `http://127.0.0.1:8769/agent-courriel` (Docker Desktop : `http://host.docker.internal:8769/agent-courriel`), cochez « Moteur sur ce serveur (adresse locale) », puis l’identifiant et le mot de passe locaux affichés sur la même page d’AxiorHub ; l’interface s’affiche dans Nextcloud avec un bandeau d’avertissement permanent. *Nextcloud hébergé* : saisissez `http://127.0.0.1:8769/agent-courriel/` dans « Adresse de mon AxiorHub local » ; l’entrée « Mon AxiorHub local » ouvre AxiorHub dans un onglet du navigateur (ni Pilote, ni recherche, ni affichage dans Nextcloud). **Avertissement** : AxiorHub n’est alors joignable que depuis cet ordinateur, s’arrête avec lui, et les échanges locaux ne sont pas chiffrés (HTTP) ; pour le travail du cabinet, installez la version serveur (Linux, HTTPS), plus sûre. Sur un poste, AxiorHub peut aussi utiliser les fichiers de votre Nextcloud (Guide d’installation › Documents) ou un dossier synchronisé par le client Nextcloud.

## Si quelque chose ne va pas

| Symptôme | Cause probable | Que faire |
|---|---|---|
| « Fenêtre indisponible » | bibliothèques GTK absentes | `sudo apt install python3-gi gir1.2-gtk-3.0 gir1.2-webkit2-4.1`, ou ouvrir l’adresse indiquée dans un navigateur |
| « L’interface locale n’a pas démarré » | port 8769 occupé ou Python incomplet | `axiorhub-pilote --port 8770` ; lire `~/.local/state/axiorhub-pilote/interface.log` |
| Test Ollama en échec | Ollama arrêté, modèle absent, adresse hors du réseau privé | `ollama list` ; l’adresse doit être locale ou sur le réseau du cabinet (10.x, 172.16–31.x, 192.168.x) |
| La dictée ne démarre pas | modèle non installé, ou bibliothèque `libgomp1` absente | Paramètres › Voix › Dictée sur ce poste › « Vérifier le moteur » ; `sudo apt install libgomp1` ; voir [DICTEE-POSTE.md](DICTEE-POSTE.md) |
| Pas de voix | eSpeak absent ou Kokoro arrêté | `espeak-ng` est fourni par le paquet ; Kokoro : conteneur Docker sur `127.0.0.1:8880`, voir la documentation |
| Rien n’est produit | automatismes en pause ou messagerie non testée | Aujourd’hui : si le bouton dit « IA en pause — reprendre », cliquez dessus ; Paramètres › Connexions › Tester IMAP |

Les captures de ce guide proviennent de l’aperçu de démonstration avec des données fictives ; l’apparence est celle de la fenêtre de l’application.

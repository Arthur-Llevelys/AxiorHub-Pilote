# Ma voix : l'assistant parle avec votre propre voix (Chatterbox local)

AxiorHub Pilote 5.6.122. Paramètres › Voix › « Ma voix (voix clonée) ».

L'assistant de votre compte peut lire vos notes, vos courriers et votre agenda avec **votre propre voix**. La voix est clonée par
**Chatterbox**, un moteur de synthèse vocale libre, installé **par vous** sur ce poste (ou sur une machine du réseau du cabinet).
AxiorHub n'installe et ne lance rien lui-même : il se contente d'appeler ce serveur à son adresse locale.

## Ce qui est garanti

- **Votre voix seulement.** L'écran affiche un accord à cocher : il s'agit de votre propre voix ; elle n'est utilisée que par l'assistant
  de votre compte ; vous pouvez la supprimer à tout moment ; vous n'enregistrerez jamais la voix d'une autre personne. Sans la case
  cochée, rien n'est enregistré.
- **Enregistrée dans l'application.** L'extrait (10 à 30 secondes) s'enregistre au micro depuis la page, en lisant un texte fourni. Aucun
  fichier ne peut être choisi. La durée, le niveau, la saturation et la part de parole sont contrôlés avant l'enregistrement.
- **Un seul extrait par compte.** Un nouvel enregistrement remplace le précédent, sur ce poste comme sur le serveur.
- **Gardé sur ce poste.** L'extrait est rangé dans le dossier d'état d'AxiorHub (`ma-voix56122/`, accès réservé au compte système
  d'AxiorHub). Il n'est envoyé qu'au serveur Chatterbox du réglage « Serveur Chatterbox de Ma voix » : une adresse de ce poste ou du
  réseau du cabinet. Une adresse publique est refusée. Sur le serveur, la voix porte un nom neutre (`axiorhub-…`), sans votre nom.
- **Supprimable à tout moment.** « Supprimer ma voix » efface l'extrait, les lectures déjà produites avec votre voix et la voix sur le
  serveur Chatterbox. Si le serveur est arrêté à ce moment-là, la page le dit et vous propose de relancer la suppression.
- **Hors des sauvegardes.** L'extrait de votre voix n'entre pas dans les sauvegardes d'AxiorHub : après « Supprimer ma voix », il
  n'en reste aucune copie ; après une restauration, il suffit de vous réenregistrer.
- **Jamais robotisée.** L'effet « robot » de la voix de l'assistant ne s'applique pas à votre propre voix.
- **Journal sans son.** Le journal d'audit note l'enregistrement, l'envoi, l'activation, l'essai et la suppression (durée, taille,
  niveau), jamais le contenu audio.
- **Repli automatique.** Si le serveur Chatterbox ne répond pas, l'assistant reprend sa voix habituelle (Brindille, ou la voix locale du
  serveur) et vous le dit une fois.
- **Filigrane.** Chatterbox (Resemble AI, licence MIT) marque chaque son qu'il produit d'un filigrane inaudible, qui permet de reconnaître
  une voix de synthèse.

## Installer le serveur Chatterbox sous Windows

Serveur conseillé : **chatterbox-tts-api** (projet libre `travisvn/chatterbox-tts-api`, licence AGPL-3.0, service séparé d'AxiorHub).
Il écoute par défaut sur le port **4123**. Le **modèle multilingue** est nécessaire pour le français (`USE_MULTILINGUAL_MODEL=true`,
valeur par défaut des versions récentes).

Matériel : une **carte graphique NVIDIA** est fortement recommandée. Sur le processeur seul, comptez plusieurs secondes par phrase ;
le projet signale aussi que le modèle multilingue peut ne pas fonctionner sans carte graphique (CUDA) : vérifiez sa documentation à la
date de l'installation.

### Option 1 : Docker Desktop (recommandée)

1. Installez Docker Desktop pour Windows (avec WSL 2), puis redémarrez si demandé.
2. Téléchargez le projet (`git clone https://github.com/travisvn/chatterbox-tts-api`, ou l'archive ZIP depuis GitHub), puis ouvrez
   un terminal dans son dossier.
3. Copiez le fichier d'exemple `.env.example.docker` en `.env` et vérifiez qu'il contient `USE_MULTILINGUAL_MODEL=true`.
4. Démarrez le serveur avec le fichier Docker Compose adapté à votre machine, par exemple :
   - carte graphique NVIDIA : `docker compose -f docker/docker-compose.uv.gpu.yml up -d`
   - processeur seul : `docker compose -f docker/docker-compose.cpu.yml up -d`
5. Le premier démarrage télécharge le modèle (plusieurs gigaoctets) : suivez-le avec `docker logs chatterbox-tts-api -f`.

Les voix enregistrées sont gardées dans le volume Docker `chatterbox-voices`.

### Option 2 : Python

1. Installez Python 3.11 et l'outil `uv` (documentation de uv pour Windows).
2. Téléchargez le projet comme ci-dessus, puis dans son dossier : `uv sync`.
3. Copiez `.env.example` en `.env`, vérifiez `USE_MULTILINGUAL_MODEL=true` et `PORT=4123`.
4. Démarrez : `uv run main.py`.

Gardez le serveur **sur ce poste** (`127.0.0.1`) ou sur le réseau du cabinet ; ne l'exposez jamais sur Internet (il n'a pas
d'authentification).

## Brancher AxiorHub

1. Paramètres › Voix › Moteurs de voix : le réglage « Serveur Chatterbox de Ma voix » vaut `http://127.0.0.1:4123` par défaut.
   Changez-le seulement si le serveur est sur une autre machine du cabinet (par exemple `http://192.168.1.20:4123`).
2. Paramètres › Voix › Ma voix : « Installer le serveur Chatterbox » › **Vérifier le serveur**.
3. Lisez l'accord, cochez la case, puis **Commencer l'enregistrement** et lisez le texte affiché, d'une voix naturelle, dans une pièce
   calme. L'enregistrement s'arrête seul à 30 secondes ; « Arrêter » le termine avant (10 secondes au moins).
4. **Réécouter**, puis **Enregistrer ma voix** : l'extrait est gardé sur ce poste et envoyé au serveur Chatterbox.
5. **Tester ma voix** : une phrase d'essai est lue avec votre voix.
6. Cochez **Utiliser ma voix pour l'assistant de mon compte**. La lecture à voix haute, la conversation et le briefing de votre compte
   utilisent désormais votre voix. Décochez pour revenir à la voix habituelle.

## En cas de difficulté

| Message | Que faire |
| --- | --- |
| Le serveur Chatterbox ne répond pas | Vérifiez qu'il est démarré (`docker ps`, ou la fenêtre de `uv run main.py`) et que l'adresse du réglage est la bonne. |
| Le serveur Chatterbox a refusé la demande | Version trop ancienne du serveur ou modèle multilingue absent : mettez le serveur à jour. |
| Votre voix n'est plus sur le serveur | Le serveur a été réinstallé : « Envoyer au serveur » renvoie l'extrait gardé sur ce poste. |
| Niveau trop faible / son saturé | Rapprochez-vous ou éloignez-vous du micro, puis recommencez. |
| Lecture lente | Normal sans carte graphique : plusieurs secondes par phrase. |

Désinstaller : supprimez d'abord votre voix dans AxiorHub (« Supprimer ma voix »), puis arrêtez et supprimez le serveur
(`docker compose … down -v` efface aussi le volume des voix).

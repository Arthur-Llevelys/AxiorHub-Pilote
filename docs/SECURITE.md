# Sécurité d'AxiorHub Pilote : modèle de menaces, sorties, signatures, contrôles

Cette page décrit ce que le logiciel fait réellement, avec le fichier qui le porte, pour qu'un cabinet ou un auditeur puisse le
vérifier dans le code. Elle complète [SECURITY.md](../SECURITY.md) (signalement d'une vulnérabilité, double authentification),
[CONFIDENTIALITE.md](CONFIDENTIALITE.md) (données et secret professionnel), [MISE-A-JOUR-SIGNEE.md](MISE-A-JOUR-SIGNEE.md) et
[SIGNATURE-EDITEURS.md](SIGNATURE-EDITEURS.md). Le cahier d'audit à remettre à un tiers est [CAHIER-AUDIT.md](CAHIER-AUDIT.md).

Ce document n'est ni une certification ni une garantie : aucun audit indépendant n'a encore été mené (voir « Limites connues »).

## 1. Ce que l'on protège

| Bien | Où il vit |
|---|---|
| Dossiers, pièces, courriels, notes des clients | poste ou serveur du cabinet (base `desk.sqlite3`, messagerie IMAP du cabinet, stockage Nextcloud s'il est configuré) |
| Secrets : mots de passe de messagerie, clés d'API, clé du coffre | coffre local chiffré (`agent/vault567.py`) ; sur macOS, clé du coffre dans le trousseau de session |
| Intégrité de la trace des actions | journal d'audit chaîné par empreintes et scellé par une clé locale (`agent/sceau56128.py`, `agent/journal56102.py`) |
| Intégrité du logiciel installé | archive signée, manifeste d'empreintes (`MANIFEST.sha256`, `upgrade.py`) |
| Dépôt public | code, tests et modèles avec des données fictives seulement (`scripts/privacy-scan.py`) |

## 2. Modèle de menaces

| Menace | Mesures en place (fichier) | Ce qui reste au cabinet |
|---|---|---|
| **Un fournisseur d'IA externe ou un service tiers reçoit des données de dossier** | IA locale par défaut ; IA externe activée par l'administrateur seulement ; pseudonymisation réversible avant tout envoi, aperçu de ce qui part, table de correspondance en mémoire le temps de la requête (`pseudo540.py`) ; niveau de confidentialité de la demande calculé localement et comparé au niveau validé du fournisseur (`confidentialite56122.py`) ; politique commune des données (`data_policy5689.py`) | choisir les fournisseurs, lire leurs conditions (absence d'entraînement, localisation, conservation) |
| **Une donnée part sans qu'on le sache** | passerelle unique des appels sortants : HTTPS seulement, sans identifiant dans l'adresse, redirections non suivies, adresses privées refusées sauf service configuré, adresse de métadonnées des hébergeurs toujours refusée (`passerelle5689.py`) ; journal des envois vers l'extérieur sans contenu (`sorties56113.py`) ; **mode local strict** et **mode Bunker** (rien ne sort, même la vérification des mises à jour ; résolution de nom et connexions refusées vers tout hôte non admis : `bunker56126.py`) | choisir le mode ; relire le journal des envois |
| **Une page web pilotée envoie des données ailleurs** (navigateur supervisé) | barrière réseau décidée AVANT chaque requête, sur chaque onglet, cadre et travailleur ; échec fermé (`barriere_reseau56118.py`) | autoriser les sites un par un |
| **Un document ou un courriel contient des instructions cachées** | le texte lu est traité comme une donnée, jamais comme une instruction (consignes du connecteur, `claude5675.py`) ; rien n'est envoyé ni déposé sans geste de l'avocat : AxiorHub prépare des brouillons (`SECURITY.md`) ; seule exception décidée par le cabinet : le message d'absence (`sieve56127.py`) | relire avant d'envoyer |
| **Un membre du cabinet voit plus qu'il ne doit** | comptes nominatifs, rôles, dossiers réservés cloisonnés (`membres5650.py`) ; double authentification facultative ou exigée (`SECURITY.md`) ; journal d'audit scellé : une entrée modifiée, retirée ou insérée après coup est signalée, jamais réparée en silence (`sceau56128.py`) | attribuer les rôles, désactiver les comptes au départ |
| **Le poste est volé ou son disque copié** | secrets dans le coffre chiffré ; sur macOS, la clé du coffre est hors du dossier copié (trousseau) | chiffrer le disque avec l'outil du système (BitLocker, FileVault, LUKS) : AxiorHub ne le fait pas |
| **Le serveur est attaqué par le réseau** | services d'AxiorHub à l'écoute sur `127.0.0.1`, frontal HTTPS seul exposé ; contrôle d'origine et jeton anti-falsification sur chaque écriture (`agent/web440.py`, `check_post`) | tenir le système à jour, pare-feu, sauvegardes hors du serveur |
| **Une fausse version est diffusée** (compte GitHub piraté, fichier remplacé en chemin) | une version n'est installée qu'après vérification de son empreinte SHA-256 puis de sa signature avec la clé publique livrée (`agent/maj5661.py`, `miseajour.py`) ; extraction refusant tout chemin sortant et tout lien ; retour automatique à la version précédente si les services ne repartent pas (serveur) | aucune action ; signaler toute anomalie |
| **Un composant téléchargé à la demande est altéré** (moteur local, modèles) | source officielle seulement ; taille et SHA-256 relevés à l'avance et contrôlés ; un fichier dont l'empreinte diffère n'est jamais gardé (`installation_moteur56118.py`) | — |
| **Un pack de droit est altéré** | pièces contrôlées par leurs empreintes SHA-256, aucun code exécuté ; un pack importé (fichier ou catalogue) est refusé sans signature valide et rien n'est appliqué sans l'accord de l'administrateur (`packs56121.py`) | — |
| **Des données du cabinet sont publiées par erreur dans le dépôt** | contrôle `scripts/privacy-scan.py` à chaque essai d'intégration ; liste personnelle facultative `.privacy-denylist` (jamais publiée) | ajouter ses noms de clients à cette liste |
| **Perte de données** | sauvegarde automatique chiffrée (`sauvegarde5688.py`) ; export intégral en formats ouverts avec manifeste d'empreintes (`export5688.py`) ; AxiorHub ne supprime rien de lui-même au-delà des nettoyages techniques listés (`conservation56113.py`) | copier les sauvegardes hors du poste, tester une restauration |

## 3. Ce qui sort du poste ou du serveur

Liste fermée des destinations possibles. Hors mode Bunker, chaque appel passe par la passerelle et l'hôte est compté par jour (sans
chemin, paramètre ni contenu).

| Destination | Quand | Ce qui part | Contrôle |
|---|---|---|---|
| Messagerie du cabinet (IMAP, SMTP) | relève et dépôt des brouillons ; envoi quand l'avocat envoie | courriels du cabinet | serveur choisi par le cabinet |
| Stockage des documents (Nextcloud ou autre) | s'il est configuré | documents des dossiers | serveur choisi par le cabinet |
| Page des versions GitHub (flux public) | au plus toutes les 6 heures | aucune donnée du cabinet (lecture d'un flux public) | refusée en mode Bunker |
| Fichiers d'une version (installateur, `.sha256`, `.sig`) | mise à jour : au clic, ou la nuit si la case est cochée (cochée par défaut depuis la 5.6.127, un choix de l'administrateur est respecté) | aucune donnée du cabinet | empreinte, puis signature |
| Fournisseur d'IA externe | seulement s'il est activé par l'administrateur | texte pseudonymisé, avec aperçu | niveau de confidentialité, journal des envois |
| Connecteurs juridiques (recherche de droit) | s'ils sont activés, testés et autorisés | requête courte anonymisée, jamais une pièce ni un courriel entier | journal `juridique5649_recherche` |
| Sites pilotés par le navigateur supervisé (ex. Ordalie) | mission lancée par l'avocat | ce que l'avocat a choisi, pseudonymisé si l'option est cochée (cochée par défaut pour Ordalie) | barrière réseau avant chaque requête ; pendant une mission, un site non autorisé est refusé jusqu'à l'accord de l'avocat |
| Open WebUI de l'instance du cabinet, téléphonie (Bland), autres services | s'ils sont configurés | selon le service (voir le registre des traitements) | liste des services activés dans le registre (`rgpd56113.py`) |
| Téléchargements à la demande (moteur local, modèles, voix) | au clic de l'administrateur | aucune donnée du cabinet | empreinte SHA-256 relevée à l'avance |

**Rien n'est transmis à l'auteur du logiciel** : ni télémétrie, ni compte en ligne, ni rapport d'erreur automatique. Les traces de
fonctionnement (`traces5694.py`) et le compteur d'usage des fonctions restent sur place.

## 4. Signatures des versions

- **Signature de l'auteur** : chaque fichier publié (archive serveur, installateur Windows, paquets Debian, archives macOS, complément
  Word, panneau ONLYOFFICE) reçoit un fichier `.sig` au format SSHSIG d'OpenSSH, espace de noms `axiorhub-release`, produit par
  `scripts/signer-version.ps1` avec une clé privée qui reste sur le poste de l'auteur, protégée par une phrase de passe. Chaque signature
  est vérifiée aussitôt après sa création.
- **Clé publique livrée** : `agent/data/maj-signataires`. Sur un serveur, `/etc/axiorhub-mail-agent/maj-signataires` ; une clé posée par
  l'administrateur n'est jamais remplacée.
- **Packs de droit et catalogue d'Open WebUI** : même clé, même format (`scripts/signer-packs.ps1`, `scripts/signer-catalogue-openwebui.ps1`).
- **Signatures des éditeurs** (Apple Developer ID et notarisation, Authenticode pour Windows) : préparées en 5.6.128 ; elles ne
  s'appliquent qu'une fois l'identité de l'auteur fournie ([SIGNATURE-EDITEURS.md](SIGNATURE-EDITEURS.md)). Elles s'ajoutent à la
  signature `.sig`, sans la remplacer.
- **Vérifier soi-même** une version téléchargée :

  ```sh
  sha256sum -c axiorhub-mail-agent-X.Y.Z.tar.gz.sha256
  ssh-keygen -Y verify -f maj-signataires -I <principal> -n axiorhub-release -s axiorhub-mail-agent-X.Y.Z.tar.gz.sig < axiorhub-mail-agent-X.Y.Z.tar.gz
  ```

  Le principal attendu est celui inscrit dans le fichier `maj-signataires` livré.

## 5. Contrôles de chaque livraison

| Contrôle | Outil | Ce qui arrête la livraison |
|---|---|---|
| Données personnelles et secrets | `scripts/privacy-scan.py` (premier pas des essais d'intégration) | adresse électronique ou téléphone réels, chemin de serveur, adresse IP écrite en dur, clé privée ou clé d'API, contenu d'un document réel (texte et métadonnées des `.docx`/`.odt`), terme de la liste personnelle |
| Composition de l'archive | `scripts/build-release.py` | fichier hors de l'index Git ; fichier privé ou état d'exécution (`data/`, `secrets/`, bases SQLite, `.env`, clés, journaux, archives) ; lien symbolique ; chemin absolu ou sortant ; fichier compilé ; feuille de style non régénérée |
| Manifeste | `scripts/build-release.py`, `upgrade.verify` | `MANIFEST.sha256` régénéré ; l'archive produite est extraite et contrôlée par la fonction de vérification de l'installateur, telle quelle puis avec des fichiers `.pyc` ajoutés ; le moindre écart arrête la construction ; empreinte `.sha256` de l'archive |
| Tests | GitHub Actions (`.github/workflows/tests.yml`) | suite Linux (en tranches), suite exécutée depuis l'archive livrée, migrations sous root, application Nextcloud (PHP), suites Windows et macOS, construction des installateurs |
| Parcours dans le navigateur | `scripts/parcours-navigateur.py` | parcours en échec (Chromium ; Safari sous macOS) |
| Inventaire des composants | `SBOM.cdx.json` (CycloneDX) | — (publié avec le code) |
| Signature | `scripts/signer-version.ps1` | signature non vérifiable aussitôt après sa création |
| Compte rendu de validation | `VALIDATION-<version>.json` | résultats, régressions, changements de comportement et limites consignés pour chaque version |

## 6. Limites connues

- **Aucun audit indépendant** n'a encore été mené ; le cahier [CAHIER-AUDIT.md](CAHIER-AUDIT.md) est prêt à être remis à un tiers.
- **Pseudonymiser n'est pas anonymiser** : un détail factuel peut encore permettre une réidentification par le fournisseur d'IA.
- **Le coffre chiffré** protège les fichiers copiés isolément ; il ne protège pas d'un administrateur ou d'un processus qui dispose
  aussi de la clé (`vault567.py`).
- **Le sceau du journal** ne voit la disparition des toutes dernières lignes, avec leurs sceaux, qu'en comparant avec un export daté
  (empreinte finale) (`sceau56128.py`).
- **Mise à jour automatique de nuit cochée par défaut** : la sécurité de la chaîne repose alors entièrement sur la clé de signature de
  l'auteur ; sa compromission permettrait de diffuser une version malveillante signée. L'administrateur peut décocher la case.
- **Signatures Apple et Microsoft** : tant que l'identité de l'auteur n'est pas fournie, macOS et Windows peuvent afficher
  « développeur non identifié » ou « éditeur inconnu » ; la signature `.sig` reste vérifiée par AxiorHub.
- **Chiffrement du disque** et **sauvegarde hors du poste** relèvent du système et du cabinet.

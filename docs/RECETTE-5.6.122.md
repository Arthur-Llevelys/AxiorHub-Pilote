# Recette 5.6.122 sur les postes et le serveur (lot CJ7, cahier joint § 43)

Cette fiche couvre les lignes de la campagne qui exigent une **vraie installation** ou un **praticien du territoire**. Les autres lignes
(intégration de deux cabinets, contentieux, contrats, exploitation de l’IA, intégrité) sont jouées automatiquement sur des données fictives
par `tests/test_v56122_cj7.py` ; leur résultat figure dans le journal de la suite de tests.

Règles communes :

- **Données fictives uniquement** (dossier DOS-001, parties DURAND, MARTIN, KERVILAC, ZORVAL, adresses en `example.test`).
  Aucune pièce, aucun nom ni courriel d’un client réel.
- **Un responsable par ligne**, nommé dans la colonne « Responsable ». Il date et signe sa ligne.
- Avant chaque ligne, relever les **versions** : client (poste), serveur, packs (code et version de chaque pack), modèle d’IA (nom et
  moteur : Unsloth Studio ou Ollama), connecteur (Nextcloud, Outlook ou Gmail selon le cas). La page **À propos** et la page
  **Diagnostic** donnent la version du logiciel ; la page **Packs de droit** donne celle de chaque pack.
- Un résultat est **« Conforme »**, **« Écart »** (décrire ce qui a été vu, joindre une capture sans donnée réelle) ou **« Non joué »**
  (dire pourquoi).
- La signature des paquets se fait par l’avocat lui-même (`signer-version.ps1`, `scripts/signer-packs.ps1`), jamais par un tiers.

## Relevé des versions

| Élément | Version relevée | Où la lire |
| --- | --- | --- |
| Client (poste) | | À propos |
| Serveur | | À propos, sur la page du serveur |
| Packs | | Packs de droit (code, version, état) |
| Modèle d’IA | | Paramètres → IA |
| Connecteur | | Paramètres → Connexions |

## 1. Distribution

Pour chaque format : installation propre sur une machine sans AxiorHub, puis **mise à niveau** depuis la 5.6.121 en conservant le profil
(comptes, réglages, dossiers, packs déjà acceptés). Le serveur et le poste doivent afficher la **même version et la même origine** (même
dépôt de mise à jour, signature reconnue).

| # | Plateforme et format | Étapes | Résultat attendu | Responsable | Date | Résultat |
| --- | --- | --- | --- | --- | --- | --- |
| D1 | Windows 11, installeur EXE | Installer, se connecter, ouvrir Aujourd’hui ; désinstaller puis réinstaller la 5.6.121, mettre à niveau | Installation sans avertissement bloquant ; après mise à niveau, profil, réglages et dossiers intacts | | | |
| D2 | Windows 11, archive ZIP | Extraire dans un dossier utilisateur, lancer, se connecter | Démarre sans droits d’administrateur ; même version qu’en D1 | | | |
| D3 | Ubuntu 24.04, paquet DEB serveur | `sudo apt install ./<paquet serveur>.deb` (variante serveur de `scripts/build-deb.py`), puis mise à niveau depuis la 5.6.121 | Service actif après redémarrage ; profil conservé ; journaux sans erreur | | | |
| D4 | Ubuntu 24.04, poste | Installer le paquet poste (variante poste), relier au serveur D3 | Le poste affiche la même version et la même origine que le serveur | | | |
| D5 | Ubuntu 24.04, agent | Installer l’agent, le lier au serveur | L’agent apparaît dans Diagnostic, version identique | | | |
| D6 | macOS Apple Silicon, DMG | Ouvrir le DMG, glisser dans Applications, lancer | Application ouverte sans contournement de Gatekeeper autre que celui documenté ; version identique | | | |
| D7 | macOS Intel, DMG | Mêmes étapes qu’en D6 | Comme D6 | | | |
| D8 | macOS, archive ZIP (ARM et Intel) | Extraire, lancer | Comme D6 | | | |
| D9 | Mise à niveau refusée | Proposer une mise à jour, la refuser | La version en place reste active et saine (vérifier À propos et un dossier) | | | |
| D10 | Téléchargement interrompu | Couper le réseau pendant le téléchargement d’une mise à jour | Aucune installation partielle ; la version précédente reste active ; message lisible | | | |

## 2. Exploitation de l’IA sur le matériel réel

Les règles (mode local, ChatGPT seul, pause, annulation) sont jouées automatiquement. Reste à mesurer sur les machines du cabinet :

| # | Situation | Étapes | Résultat attendu | Responsable | Date | Résultat |
| --- | --- | --- | --- | --- | --- | --- |
| E1 | Poste sans GPU | Mode local avec Unsloth Studio (par défaut), lancer une mission courte sur DOS-001 | Résultat produit ou attente annoncée ; aucun appel externe dans le journal | | | |
| E2 | Poste avec GPU disponible | Même mission | Temps relevé ; même absence d’appel externe | | | |
| E3 | Option Ollama | Choisir Ollama dans les réglages, relancer la mission | Bascule visible et voulue ; jamais de bascule silencieuse | | | |
| E4 | Pause nocturne réelle | Programmer la pause, laisser une file la nuit | Le matin : tâches libérées, aucune production en double, coûts relevés | | | |

## 3. Référent local — visa de chaque pack

Un praticien du territoire relit le pack et donne son visa **pour une version et un domaine**. Tout élément non validé reste « en essai »
et n’est pas proposé aux utilisateurs comme référence.

Points à relire pour chaque pack : trames, repères juridiques, juridictions, langues, sources de référence, délais, points manquants.

| Pack | Version | Domaine relu | Trames | Repères | Juridictions | Langues | Sources | Délais | Points manquants | Référent (nom, barreau ou ordre) | Date | Visa |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FR | | | | | | | | | | | | |
| DE | | | | | | | | | | | | |
| ES | | | | | | | | | | | | |
| GB-EAW | | | | | | | | | | | | |
| US | | | | | | | | | | | | |
| CA-QC | | | | | | | | | | | | |

Visa possible : « Validé pour ce domaine », « Validé avec réserves (lesquelles) », « Non validé — reste en essai ».

## 4. Lignes jouées automatiquement (pour mémoire)

Fichier `tests/test_v56122_cj7.py`, données fictives, aucun réseau.

| Ligne du § 43 | Classe | Ce qui est vérifié |
| --- | --- | --- |
| Intégration | `Integration` | Deux cabinets (deux bases) : un pack FR plus récent accepté dans A seulement, rien dans B (version, texte, imports) ; changements listés avant l’accord, rien d’appliqué sans « J’accepte » ; pack CH fictif installé puis mis à jour dans A, invisible et non choisissable dans B ; droit choisi exprès pour un dossier inchangé après la mise à jour |
| Contentieux | `Contentieux` | Référé-expertise en demande puis la même assignation en défense : droit FR, deux trames distinctes, deux lignes au journal ; sortie en anglais : droit FR inchangé ; « ne pas utiliser la fiscalité espagnole » n’oriente plus vers l’Espagne ; connecteurs espagnols branchés jamais retenus |
| Contrats | `Contrats` | Côté acquéreur : courrier sans repli, sans délai de repli, sans note interne ; côté vendeur : l’acceptation donnée côté acquéreur devient périmée, rien n’est reporté ; « réserve confidentielle », « plafond de négociation », « position de repli » signalés dans un projet ; écart de prix de 60 000 € expliqué, dette corrigée de 30 000 € : prix de 950 000 € |
| Exploitation IA | `ExploitationIA` | Mode local : tout fournisseur externe refusé ; ChatGPT seul : Ollama, OpenAI et Claude refusés ; l’autre cabinet n’est pas touché ; pause : aucune production, demandes suspendues ; annulation pendant la pause conservée après reprise ; même demande = même travail ; chaque demande produite une seule fois |
| Intégrité | `Integrite`, `AnnexeRemplacee` | Accès retiré : plus de plan de travail sur le dossier, l’autre cabinet non touché ; annexe remplacée après accord : envoi refusé, accord caduc ; téléchargement d’un pack interrompu ou tronqué : rien retenu ; mise à jour de pack refusée ou archive retouchée : version saine en service ; téléchargement d’une mise à jour du poste interrompu : aucun fichier partiel, l’ancien installateur intact |
| Témoins B01 à B13 | `test_v56122_correctifs.Temoins` | Les 13 anomalies du cahier joint restent corrigées (CI : suite complète, deux tranches) ; 171 scénarios de routage et 20 choix de modèle |

### Limites connues (non couvertes par ces essais)

- Le routage commun indique encore « modèle local » quand le cabinet est en « ChatGPT seul » ; l’appel réel reste bloqué par la
  politique de l’IA (vérifié), mais l’affichage du plan est à aligner.
- Le journal du routage ne garde pas la liste des sources interrogées ; l’absence de source espagnole est vérifiée sur le plan rendu.
- Le côté conseillé (demande / défense) est déduit des mots de la demande, sans réglage explicite.
- Une note nommée « Note interne » n’est pas reconnue confidentielle par son seul nom ; le repérage se fait sur le texte.
- Les coûts du moteur local sont comptés en jetons et en durée, sans montant.

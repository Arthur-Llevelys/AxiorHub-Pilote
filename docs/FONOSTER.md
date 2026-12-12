# Accueil administratif avec Fonoster et une ligne SIP OVH (5.6.119, parcours revu en 5.6.120)

Ce document décrit le raccordement de l’accueil téléphonique d’AxiorHub à **Fonoster**, installé sur le **serveur du cabinet**, et à une
**ligne SIP OVH**. Aucun identifiant réel n’y figure : les numéros cités sont fictifs (forme « +33 1 00 00 00 xx », jamais attribuée)
et les noms d’hôtes sont des exemples (`example.test`).

> **Fonoster remplace Twilio, mais une ligne d’un opérateur SIP reste nécessaire.** Le numéro et l’abonnement téléphonique sont pris
> chez l’opérateur (ici OVH). Twilio reste le moteur par défaut et le repli : rien ne change tant que « Fonoster » n’est pas choisi.

## 1. Ce que fait l’accueil, et ce qu’il ne fait pas

- Même accueil qu’avec Twilio : annonce d’information lue en entier avant toute écoute (accueil automatisé avec IA, aucun conseil
  juridique, touche 0 pour le clavier), motif fermé (rappel, document, rendez-vous, message), deux questions au plus, une **tâche**
  relue dans AxiorHub. Le numéro présenté ne prouve pas l’identité de l’appelant.
- **Aucun enregistrement d’appel** : la fonction n’existe pas ; un événement d’enregistrement est refusé. L’audio de l’appelant sert
  seulement à la transcription, en mémoire, et n’est jamais conservé. Les transcriptions suivent la conservation de l’accueil
  (« Conservation des messages entrants », 90 jours au plus). Les numéros sont masqués dans les journaux.
- **Voix locale par défaut** : la parole est transcrite par la dictée du cabinet ; les phrases sont lues par une voix Piper installée
  sur le serveur (Paramètres › Voix). Sans dictée, l’accueil se fait au clavier ; sans voix installée, l’accueil ne répond pas et
  l’écran le dit.
- **Service vocal externe de Fonoster** (reconnaissance ou synthèse d’un prestataire) : seulement avec l’accord exprès de
  l’administrateur **et** un prestataire admis au registre (Paramètres › Données et budget de l’IA) ; jamais en mode local strict.

## 2. Ce qu’il faut

1. Le serveur Ubuntu du cabinet (Fonoster n’est installé que là, jamais sur un poste).
2. Une **ligne SIP OVH** (abonnement et numéro), avec ses paramètres SIP (section 4).
3. Fonoster, à une **version figée** et qualifiée par le cabinet (section 8), lancé avec Docker sur le serveur.
4. Le **pont** : l’application vocale du serveur, raccordée à Fonoster, qui traduit les événements de l’appel en appels signés à
   AxiorHub (contrat à la section 6). Depuis la 5.6.120, son **noyau** est livré avec AxiorHub (`deploy/fonoster/pont/pont_axiorhub.py` :
   signature, vérification des réponses, déroulé de l’appel) ; l’**adaptateur** entre la session vocale de Fonoster et ce noyau sera
   écrit et qualifié avec la ligne réelle du cabinet (section 11).

Schéma (tout est sur le serveur, sauf l’opérateur) :

```
Appelant ──► OVH (ligne SIP) ──SIP/RTP──► Fonoster ──session d’appel──► pont ──HTTP local signé──► AxiorHub
                                                                          ▲                        /reception56119/fonoster
                                                                          └── consignes signées ◄──┘
```

## 3. Réglages dans AxiorHub : la carte « Accueil téléphonique »

Tout se règle au même endroit, dans la carte **« Accueil téléphonique »** (administrateur) : Paramètres › Connexions (lien direct :
`/parametres?rubrique=connexions#telephonie56120`), et la même carte dans le guide d’installation (étape « Accueil téléphonique ») et sur la
page Accueil administratif (section « Réglages »). La section repliée « Accueil administratif » du formulaire des connexions ne garde que
WhatsApp et la conservation des messages, avec un lien vers la carte.

1. **Moteur** : boutons « Twilio Voice » ou « Fonoster (serveur du cabinet) » (le choix est enregistré aussitôt) ; cases « Autoriser
   l’accueil administratif entrant » et « Activer l’accueil téléphonique ». Les champs de Fonoster ne sont montrés que si Fonoster est
   choisi ; ceux de Twilio (adresse de rappel, Auth Token) que si Twilio l’est.
2. **Ligne SIP** : domaine, proxy sortant (facultatif), identifiant, mot de passe SIP — saisis par l’avocat dans des champs masqués,
   rangés au coffre, jamais réaffichés ni journalisés ; aide « Où trouver ces valeurs chez OVH » (section 4).
3. **Jeton de liaison** : bouton **« Générer le jeton de liaison »** (section 5) ; aucune commande à taper.
4. **Voix et reconnaissance** : accueil conversationnel (sinon clavier seulement), annonce lue à l’appelant (facultative ; sans texte,
   l’annonce par défaut de Fonoster est lue, elle ne cite pas Twilio), voix Piper française installée, reconnaissance **Locale**
   (recommandé), accord pour un service vocal externe, adresse **locale** de Fonoster (par exemple `http://127.0.0.1:8450` ou
   `http://fonoster:3000` ; une adresse publique est refusée).
5. **Vérifier** : « Vérifier l’état de Fonoster » (« joignable » ou « non joignable », une requête locale sans donnée d’appel ni
   identifiant ; la carte rappelle le mode d’écoute, la voix et signale une annonce qui citerait encore Twilio) et « Appel d’essai »
   (appel **simulé** depuis un numéro fictif du banc, par le même chemin signé que le pont : annonce avant écoute, touche 0, touche 1,
   aucune consigne d’enregistrement, jeton erroné refusé ; aucun appel réel, aucune tâche créée).
6. **Pont et Fonoster sur le serveur** : « Bientôt disponible » (section 11).

« Enregistrer l’accueil téléphonique » enregistre les champs visibles ; un champ secret laissé vide conserve le secret.

La case « J’accepte qu’un service vocal externe configuré dans Fonoster transcrive ou lise les appels » ne suffit pas : le
prestataire « Service vocal externe configuré dans Fonoster » doit aussi être admis au registre des prestataires (la fiche est créée,
non admise, à la première vérification d’état).

## 4. La ligne SIP OVH : où trouver les paramètres

D’après la documentation officielle d’OVHcloud (guides « Ligne SIP – Configuration sur un softphone / téléphone personnel », « Modifier le
mot de passe d’une ligne SIP » et « Restriction IP », mis à jour le 18 novembre 2026, consultés le 8 décembre 2026) :

- Console OVHcloud : **« Web Cloud » › « Téléphonie »**, puis la ligne SIP ; onglet **« Paramètres de ligne »**, section
  **« Informations SIP »**.
- **Identifiant** : la valeur « Identifiant » (le numéro de la ligne au format international ; exemple fictif : `0033100000001`).
- **Domaine** : la valeur **« Domain / Registrar »** (nom d’hôte seul, sans `sip:` ni port). OVH indique la même valeur pour le **proxy
  sortant**.
- **Mot de passe SIP** : « Informations SIP » › « Mot de passe » › **« Modifier le mot de passe »** ; il est distinct du mot de passe de
  l’espace client.
- Une ligne **fournie avec un téléphone OVHcloud** ne peut pas être enregistrée ailleurs : il faut une ligne SIP sans téléphone.
- **Sécurité** : section « Sécurité et blocage » › « Ajouter une restriction IP » : l’adresse publique du serveur du cabinet (`/32`).
- Port de signalisation : 5060 (UDP), sauf indication contraire d’OVH pour la ligne.

Les valeurs sont **propres à chaque ligne** ; reprenez celles de votre espace client, jamais celles d’un exemple. Une ligne raccordée à
Fonoster ne doit pas rester enregistrée en même temps sur un autre téléphone, sauf si l’offre le permet.

Guides : <https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/register-sip-softphone>,
<https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/modifier-mot-de-passe-ligne-sip>,
<https://docs.ovhcloud.com/fr/guides/web-cloud/phone-and-fax/voip/sip-ip-restriction>.

AxiorHub remet ces paramètres au pont seulement (événement `ligne`, section 6), sur l’adresse locale, en réponse signée ; le pont les
déclare dans Fonoster (passerelle sortante / « trunk », numéro entrant rattaché à l’application vocale du pont).

## 5. Jeton de liaison

Dans la carte, étape 3, **« Générer le jeton de liaison »** : AxiorHub crée un jeton aléatoire de 64 caractères hexadécimaux, le range
au coffre (chiffré) et ne l’affiche jamais ; il n’apparaît ni dans la page, ni dans une réponse, ni dans un journal. L’installation sur le
serveur (section 11) le remet elle-même au pont (fichier lisible par le seul compte du pont, lu par systemd) : rien à copier. Pour le
changer : « Générer un nouveau jeton de liaison » (confirmation demandée) ; quand le pont est installé, AxiorHub lui transmet le nouveau
jeton et le redémarre ; puis « Appel d’essai ».

## 6. Contrat d’événements (pour le pont)

- **Adresse** : `POST /reception56119/fonoster` sur l’adresse **interne** d’AxiorHub (boucle locale ou réseau Docker du serveur), avec
  le nom d’hôte configuré pour AxiorHub dans l’en-tête `Host`. Une requête venue d’une adresse publique est refusée, même signée.
- **Corps** : JSON UTF-8, `Content-Type: application/json`, 1 Mo au plus.
- **Signature** : `X-AxiorHub-Horodatage: <secondes Unix>` et `X-AxiorHub-Signature: v1=<hex>` où `<hex>` est
  HMAC-SHA256(jeton, `<horodatage>.<corps brut>`). Écart d’horloge admis : 5 minutes ; une signature déjà reçue est refusée (rejeu).
- **Réponses** : JSON signé de la même façon (mêmes en-têtes) ; le pont doit vérifier la signature avant d’agir.

Champs communs : `version` (1), `type`, `appel` (identifiant de l’appel donné par Fonoster, 8 à 200 caractères `A-Z a-z 0-9 . _ : + / = -`),
`de` (numéro présenté, chiffres avec `+` facultatif), `capacites` (5.6.120, facultatif : capacités du pont, aujourd’hui `["consignes"]` ;
ignoré par AxiorHub dans la version 1 du contrat).

| `type` | Champs propres | Réponse |
|---|---|---|
| `appel` | — | `actions` (premières consignes) |
| `saisie` | `suite` (valeur reçue dans la consigne `ecouter`), `chiffres` (touche), `audio` (WAV 16 kHz mono en base64, mode local) ou `parole` (texte, mode externe seulement) | `actions` |
| `son` | `texte`, `son` (valeurs reçues dans une consigne `dire`) | audio WAV de la voix locale (seulement pour une phrase préparée par AxiorHub) |
| `ligne` | — | `ligne` : domaine, proxy, identifiant, mot de passe, transport, port |
| `fin` | — | accusé de réception (rien n’est conservé) |

Consignes (`actions`), à exécuter dans l’ordre :

- `dire` : `texte`, `voix` (`locale` : demander l’audio par un événement `son` avec `texte` et `son` ; `fonoster` : voix externe autorisée).
- `ecouter` : `source` (`touches` ou `parole_et_touches`), `chiffres` (1), `delai` (secondes), `duree_max`, `suite` (à renvoyer),
  `invite` (une consigne `dire` lue pendant l’écoute, interrompue par une touche), `reconnaissance` (`locale` : envoyer l’audio dans
  `audio` ; `fonoster` : envoyer le texte reconnu dans `parole`). Sans réponse de l’appelant, passer aux consignes suivantes.
- `raccrocher`.

Toute réponse porte `"enregistrement": false` ; il n’existe pas de consigne d’enregistrement. Les refus sont des JSON
`{"error": code, "message": texte lisible}` (403 : origine, jeton, signature, horodatage ou rejeu ; 503 : accueil inactif, autre moteur
choisi, aucune voix ; 400 : événement invalide).

## 7. Ports et pare-feu du serveur

- **SIP** : 5060/UDP (et 5060/TCP si la ligne l’utilise ; 5061/TCP pour SIP sur TLS) — ouverts **seulement** aux adresses de
  l’opérateur publiées par OVH, jamais à tout Internet.
- **Médias (RTP)** : les plages UDP de la version de Fonoster retenue — ouvertes aux adresses de l’opérateur ; sans elles, l’appel
  décroche mais personne ne s’entend. Pour Fonoster v0.68.0, le fichier de déploiement (`ops/bundle/compose.yaml`) publie par défaut
  10000–10999/UDP (RTPEngine) et 11000–11999/UDP (Roomr), alors que le guide d’exploitation cite 10000–10100 et 30000–30199 : la plage
  réelle se vérifie sur le serveur, à l’installation.
- **Jamais exposés** : l’API et l’interface d’administration de Fonoster (Envoy : publié par défaut sur 0.0.0.0:443 et :80 par le
  fichier de Fonoster ; l’installation d’AxiorHub le place sur 127.0.0.1, à un port libre à partir de 8450), le pont, et la route
  `/reception56119/fonoster` (ils ne servent que sur le serveur).

Exemple avec `ufw` (remplacer `<ADRESSE_OPERATEUR>` par chaque adresse ou plage publiée par OVH, et `10000:20000` par la plage RTP
réelle) :

```
sudo ufw allow from <ADRESSE_OPERATEUR> to any port 5060 proto udp
sudo ufw allow from <ADRESSE_OPERATEUR> to any port 10000:20000 proto udp
```

## 8. Version figée et qualification

Le projet Fonoster annonce des changements cassants et la suspension des contributions extérieures (README de l’étiquette v0.68.0,
consulté le 8 décembre 2026 ; licence MIT). AxiorHub retient donc **une version précise** : **Fonoster v0.68.0** (publiée le 2 décembre
2026, <https://github.com/fonoster/fonoster/releases>), archive des sources de l’étiquette, dont seul `ops/bundle/` est utilisé ; son
empreinte SHA-256 est calculée au récapitulatif et exigée à l’installation ; `FONOSTER_VERSION=0.68.0`, jamais `latest`. Images de ce
fichier (relevé du 8 décembre 2026) : `fonoster/apiserver`, `fonoster/appbridge`, `fonoster/autopilot`, `fonoster/dashboard` (à la
version 0.68.0), `fonoster/routr-one:3.1.2`, `fonoster/routr-pgdata-migrations:3.1.2`, `fonoster/rtpengine:0.3.17`,
`fonoster/roomr:0.5.0` (empreinte figée), `nats:2.11.8-alpine`, `postgres:18.6-alpine3.24`, `bitnamilegacy/minio:2025.4.22`,
`envoyproxy/envoy:v1.35.0`. Twilio reste le repli. La qualification consiste à : démarrer Fonoster et le pont, vérifier « joignable », réussir l’« Appel
d’essai », puis un appel réel depuis un téléphone (section 9).

## 9. Essai réel (après la mise en place de la ligne)

1. Carte « Accueil téléphonique », étape 5 : « Vérifier l’état de Fonoster » → joignable ; « Appel d’essai » → toutes les étapes
   cochées.
2. Appelez le numéro de la ligne depuis un téléphone : l’annonce est lue en entier, puis l’accueil demande l’objet de l’appel.
3. Dites « un rappel », puis votre nom : l’accueil remercie et raccroche. Une tâche « Demande de rappel » apparaît (Tâches) et
   l’appel figure dans « Accueil administratif » (page des demandes reçues).
4. Rappelez et tapez 0 : l’accueil passe au clavier ; tapez 1 : « Rappel administratif demandé ».
5. Vérifiez qu’aucun fichier audio n’a été créé et que les journaux n’affichent que les deux derniers chiffres du numéro.

## 10. Revenir à Twilio

Carte « Accueil téléphonique », étape 1 : bouton **« Twilio Voice »** (enregistré aussitôt). La voie Fonoster répond alors « Le moteur téléphonique choisi n’est pas Fonoster » et Twilio reprend exactement comme avant.

## 11. Pont et Fonoster installés depuis AxiorHub (serveur installé par paquet) — Bientôt disponible

Même principe que l’installation d’Unsloth Studio (5.6.119) : l’interface, sans droit root, dépose une demande que le lanceur root
`configure-fonoster-serveur.py` (unités `axiorhub-fonoster-demande.path` et `.service`, installées par la mise à jour d’AxiorHub) traite en
ne retenant qu’une **liste fermée** d’actions : **Préparer** (récapitulatif sans rien changer : Docker et Docker Compose présents, ports
5060 et plages RTP, espace disque et mémoire, archive officielle téléchargée et son empreinte), **Installer** (l’empreinte montrée part
avec la demande ; compte système `axiorhub-fonoster`, fichiers `ops/bundle` extraits sans lien, secrets de Fonoster créés par son
`init.sh`, Envoy sur 127.0.0.1, `docker compose up`, pont copié avec son unité systemd et le jeton de liaison remis au pont),
**Démarrer**, **Arrêter**, **Mettre à jour** (secrets et données repris), **Désinstaller** (données gardées sauf case cochée), et
transmission d’un nouveau jeton. Journal étape par étape et état lisibles dans la carte (sans secret).

Cette étape reste **« Bientôt disponible »**, sans bouton, tant que le lanceur n’est pas qualifié sur un vrai serveur avec la ligne du
cabinet, parce que plusieurs points ne se vérifient qu’en réel :

- l’**adaptateur** entre la session vocale de Fonoster 0.68 (session WebSocket signée ouverte par AppBridge, kit `@fonoster/voice` :
  `say`, `gather`, `play`, `hangup`, trames audio) et le noyau du pont : ce protocole vient de changer et n’a pas pu être essayé ;
- la **déclaration de la ligne SIP OVH**, du numéro et de l’application dans Fonoster : le guide d’exploitation de Fonoster ne la décrit
  pas ;
- la **reconnaissance et la voix locales** : Fonoster rend un texte reconnu par son propre service ; l’audio brut de l’appelant (pour la
  dictée du cabinet) n’est pas documenté ;
- les **ports réels** (plages différentes entre le fichier de déploiement et le guide d’exploitation) et l’adresse publique du serveur.

En attendant, le noyau du pont, le lanceur, ses unités et leurs essais (machine simulée) sont livrés ; le jeton de liaison est déjà
rangé au coffre et sera remis au pont par l’installation, sans rien à copier.

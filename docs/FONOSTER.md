# Accueil administratif avec Fonoster et une ligne SIP OVH (5.6.119)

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
   AxiorHub (contrat à la section 6). Il s’écrit avec le kit de développement de Fonoster de la version retenue ; il n’est pas
   fourni par AxiorHub et n’est pas installé par AxiorHub.

Schéma (tout est sur le serveur, sauf l’opérateur) :

```
Appelant ──► OVH (ligne SIP) ──SIP/RTP──► Fonoster ──session d’appel──► pont ──HTTP local signé──► AxiorHub
                                                                          ▲                        /reception56119/fonoster
                                                                          └── consignes signées ◄──┘
```

## 3. Réglages dans AxiorHub

Paramètres › Connexions › **Accueil administratif** (administrateur) :

| Réglage | Valeur |
|---|---|
| Autoriser uniquement l’accueil administratif entrant | coché |
| Activer l’accueil téléphonique entrant (Twilio Voice ou Fonoster, selon le moteur choisi) | coché |
| Moteur téléphonique de l’accueil | **Fonoster, sur le serveur du cabinet** |
| Adresse locale de Fonoster | adresse **locale** de Fonoster, par exemple `http://127.0.0.1:3000` ou `http://fonoster:3000` (service Docker) ; une adresse publique est refusée |
| Jeton de liaison Fonoster ↔ AxiorHub | le jeton de la section 5 (rangé au coffre, jamais affiché) |
| Reconnaissance de la parole avec Fonoster | **Locale** (recommandé) |
| Voix de l’accueil avec Fonoster | voix Piper française installée (femme ou homme) |
| Ligne SIP : domaine, proxy sortant | valeurs de votre ligne (section 4) |
| Ligne SIP : identifiant, mot de passe | saisis par l’avocat ; rangés au coffre, jamais affichés ni journalisés |
| Accueil conversationnel | coché pour que l’appelant parle ; décoché : clavier seulement |
| Annonce lue à l’appelant | facultative ; sans texte, l’annonce par défaut de Fonoster est lue (elle ne cite pas Twilio) |

Enregistrez, puis, dans la carte **« Accueil administratif : moteur téléphonique »** juste en dessous :

- **Vérifier l’état de Fonoster** : « joignable » ou « non joignable » (une requête locale, sans donnée d’appel ni identifiant) ; la
  carte rappelle le mode d’écoute, la voix utilisée et signale une annonce du cabinet qui citerait encore Twilio.
- **Appel d’essai** : appel **simulé** depuis un numéro fictif du banc, par le même chemin signé que le pont (annonce avant écoute,
  touche 0, touche 1, aucune consigne d’enregistrement, jeton erroné refusé). Aucun appel réel, aucune tâche créée.

La case « J’accepte qu’un service vocal externe configuré dans Fonoster transcrive ou lise les appels » ne suffit pas : le
prestataire « Service vocal externe configuré dans Fonoster » doit aussi être admis au registre des prestataires (la fiche est créée,
non admise, à la première vérification d’état).

## 4. La ligne SIP OVH : où trouver les paramètres

Dans l’espace client OVHcloud, rubrique Télécom › VoIP, ouvrez la ligne SIP. Les valeurs sont **propres à chaque ligne** ; reprenez
celles de votre espace client, jamais celles d’un exemple :

- **Domaine** (serveur d’enregistrement, « registrar ») : le serveur de téléphonie qui héberge la ligne. Saisi dans « Ligne SIP :
  domaine » (nom d’hôte seul, sans `sip:` ni port).
- **Proxy sortant** : indiqué pour la ligne, s’il y en a un. Saisi dans « Ligne SIP : proxy sortant ».
- **Identifiant** : en général le numéro de la ligne au format international (exemple fictif : `0033100000001`).
- **Mot de passe SIP** : défini ou changé dans l’espace client (il est distinct du mot de passe de l’espace client).
- Port de signalisation : **5060** (UDP), sauf indication contraire d’OVH pour la ligne.

Guide de l’opérateur pour ces paramètres : documentation en ligne d’OVHcloud, guide « Ligne SIP – Configuration sur un softphone /
téléphone personnel » (rubrique Téléphonie › VoIP). Une ligne raccordée à Fonoster ne doit pas rester enregistrée en même temps sur un
autre téléphone, sauf si l’offre le permet.

AxiorHub remet ces paramètres au pont seulement (événement `ligne`, section 6), sur l’adresse locale, en réponse signée ; le pont les
déclare dans Fonoster (passerelle sortante / « trunk », numéro entrant rattaché à l’application vocale du pont).

## 5. Jeton de liaison

Sur le serveur, générez un jeton aléatoire (64 caractères hexadécimaux) :

```
openssl rand -hex 32
```

Saisissez-le dans « Jeton de liaison Fonoster ↔ AxiorHub » et donnez-le au pont (variable d’environnement du conteneur du pont, fichier
lisible par lui seul). Pour le changer : nouveau jeton dans les deux, puis « Appel d’essai ».

## 6. Contrat d’événements (pour le pont)

- **Adresse** : `POST /reception56119/fonoster` sur l’adresse **interne** d’AxiorHub (boucle locale ou réseau Docker du serveur), avec
  le nom d’hôte configuré pour AxiorHub dans l’en-tête `Host`. Une requête venue d’une adresse publique est refusée, même signée.
- **Corps** : JSON UTF-8, `Content-Type: application/json`, 1 Mo au plus.
- **Signature** : `X-AxiorHub-Horodatage: <secondes Unix>` et `X-AxiorHub-Signature: v1=<hex>` où `<hex>` est
  HMAC-SHA256(jeton, `<horodatage>.<corps brut>`). Écart d’horloge admis : 5 minutes ; une signature déjà reçue est refusée (rejeu).
- **Réponses** : JSON signé de la même façon (mêmes en-têtes) ; le pont doit vérifier la signature avant d’agir.

Champs communs : `version` (1), `type`, `appel` (identifiant de l’appel donné par Fonoster, 8 à 200 caractères `A-Z a-z 0-9 . _ : + / = -`),
`de` (numéro présenté, chiffres avec `+` facultatif).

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
- **Médias (RTP)** : la plage UDP déclarée dans la configuration de la version de Fonoster retenue (souvent 10000–20000) — ouverte aux
  adresses de l’opérateur ; sans elle, l’appel décroche mais personne ne s’entend.
- **Jamais exposés** : l’API et l’interface d’administration de Fonoster, le pont, et la route `/reception56119/fonoster` (ils ne
  servent que sur le serveur).

Exemple avec `ufw` (remplacer `<ADRESSE_OPERATEUR>` par chaque adresse ou plage publiée par OVH, et `10000:20000` par la plage RTP
réelle) :

```
sudo ufw allow from <ADRESSE_OPERATEUR> to any port 5060 proto udp
sudo ufw allow from <ADRESSE_OPERATEUR> to any port 10000:20000 proto udp
```

## 8. Version figée et qualification

Le projet Fonoster annonce des changements cassants et la suspension des contributions extérieures. Le cabinet retient donc **une
version précise** (images Docker désignées par leur empreinte `sha256`, jamais une étiquette `latest`), la qualifie avant chaque mise à
jour, et garde Twilio en repli. La qualification consiste à : démarrer Fonoster et le pont, vérifier « joignable », réussir l’« Appel
d’essai », puis un appel réel depuis un téléphone (section 9).

## 9. Essai réel (après la mise en place de la ligne)

1. Paramètres › Connexions › Accueil administratif : « Vérifier l’état de Fonoster » → joignable ; « Appel d’essai » → toutes les
   étapes cochées.
2. Appelez le numéro de la ligne depuis un téléphone : l’annonce est lue en entier, puis l’accueil demande l’objet de l’appel.
3. Dites « un rappel », puis votre nom : l’accueil remercie et raccroche. Une tâche « Demande de rappel » apparaît (Tâches) et
   l’appel figure dans « Accueil administratif » (page des demandes reçues).
4. Rappelez et tapez 0 : l’accueil passe au clavier ; tapez 1 : « Rappel administratif demandé ».
5. Vérifiez qu’aucun fichier audio n’a été créé et que les journaux n’affichent que les deux derniers chiffres du numéro.

## 10. Revenir à Twilio

Paramètres › Connexions › Accueil administratif : « Moteur téléphonique de l’accueil » = **Twilio Voice (par défaut)**, puis
enregistrer. La voie Fonoster répond alors « Le moteur téléphonique choisi n’est pas Fonoster » et Twilio reprend exactement comme avant.

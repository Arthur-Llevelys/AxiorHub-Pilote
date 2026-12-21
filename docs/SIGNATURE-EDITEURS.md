# Signer AxiorHub Pilote chez Apple et Microsoft (5.6.128)

But : que l'installation sur Mac et sur Windows ne montre plus « développeur non identifié » ni « Éditeur inconnu ». Cette signature
s'ajoute à la vôtre (fichiers `.sig`, qui protège les mises à jour) ; elle ne la remplace pas.

Rien n'est activé tant que vous n'avez pas fourni d'identité : sans elle, la construction reste exactement celle d'avant. Les clés ne
sont jamais dans le dépôt ni dans le code : elles restent chez Apple, sur votre carte, dans le service en ligne de l'autorité ou chez
Microsoft, et les valeurs secrètes sont saisies par vous seul.

## macOS : Developer ID et notarisation

1. **Inscription** à l'Apple Developer Program (abonnement annuel), à votre nom ou au nom d'une structure (numéro D-U-N-S gratuit).
2. **Certificat « Developer ID Application »** : sur un Mac, Xcode › Réglages › Comptes › Gérer les certificats › « + », ou depuis
   le site Apple Developer. Exportez-le depuis Trousseaux d'accès au format `.p12`, avec un mot de passe.
3. **Clé d'API App Store Connect** (pour la notarisation) : App Store Connect › Utilisateurs et accès › Intégrations › Clés, rôle
   « Developer ». Notez l'identifiant de la clé et l'identifiant de l'émetteur ; téléchargez le fichier `.p8` (une seule fois).
4. **Secrets du dépôt GitHub** (Settings › Secrets and variables › Actions › New repository secret), saisis par vous :

| Secret | Contenu |
|---|---|
| `APPLE_CERTIFICAT_P12` | le fichier `.p12` en base64 (`base64 -i certificat.p12` sur un Mac) |
| `APPLE_CERTIFICAT_MOT_DE_PASSE` | le mot de passe choisi à l'export |
| `APPLE_IDENTITE` | le nom exact du certificat, « Developer ID Application: Prénom Nom (ÉQUIPE) » |
| `APPLE_API_CLE_P8` | le fichier `.p8` en base64 |
| `APPLE_API_CLE_ID` | l'identifiant de la clé |
| `APPLE_API_EMETTEUR` | l'identifiant de l'émetteur |

À la construction suivante, GitHub importe le certificat dans un trousseau temporaire (supprimé à la fin), signe l'application avec
l'exécution renforcée (`macos/axiorhub.entitlements`), la fait notariser par Apple, agrafe le ticket sur l'application puis sur
l'image disque, et vérifie le tout (`spctl`, `stapler validate`). Sans clé d'API, l'application est signée mais pas notarisée, et un
avertissement le dit.

Dès maintenant, chaque construction lance aussi l'application dans les conditions de l'exécution renforcée (copie signée « ad hoc ») :
le jour où l'identité arrive, on sait déjà que l'application démarre une fois signée.

## Windows : signature de code (Authenticode)

**Voie retenue (décision D1 du 20 décembre 2026) : certificat d'une autorité, signé sur votre poste avec `signer-version.ps1`.**

1. Achetez un certificat de signature de code (Certum, Sectigo, SSL.com…). La clé reste sur la carte ou dans le service de signature
   en ligne de l'autorité ; son logiciel fait apparaître le certificat dans le magasin de Windows.
2. Relevez son empreinte (certmgr.msc › Personnel › Certificats › le certificat › Détails › Empreinte numérique, 40 caractères).
3. Installez le kit Windows (Windows SDK) pour `signtool.exe`.
4. Signez la version comme d'habitude, en ajoutant l'empreinte :

   `powershell -ExecutionPolicy Bypass -File signer-version.ps1 -Version <version> -Dossier . -CertificatWindows <empreinte>`

   Le script signe d'abord l'installateur Windows (la carte vous demande son code), vérifie la signature, refait son `.sha256`, puis
   fait les `.sig` comme avant. `-Horodatage` donne le serveur d'horodatage de votre autorité (sinon DigiCert).

Autres voies possibles, pour mémoire ; la construction Windows se fait sur le poste de l'auteur, la signature aussi.

- **Microsoft Artifact Signing** (anciennement Trusted Signing) : abonnement mensuel, signature en ligne. Ouvert aux organisations de
  l'Union européenne après vérification d'identité, pas aux particuliers hors États-Unis et Canada : vérifier l'éligibilité d'abord.
  Variables : `AXIORHUB_WIN_ARTIFACT_DLIB` (chemin de `Azure.CodeSigning.Dlib.dll`) et `AXIORHUB_WIN_ARTIFACT_JSON` (fichier de
  métadonnées : point d'accès, compte, profil de certificat).
- **Certificat de signature de code d'une autorité** (Certum, Sectigo, SSL.com…) : clé sur carte ou dans le service de signature en
  ligne de l'autorité, le certificat apparaissant dans le magasin de Windows. Variable : `AXIORHUB_WIN_CERT_SHA1` (empreinte du
  certificat) ; horodatage de l'autorité dans `AXIORHUB_WIN_HORODATAGE` (sinon DigiCert).

La clé RPVA ne convient pas : son certificat est fait pour l'authentification et la messagerie, pas pour signer des logiciels.

Avec l'une de ces variables, `scripts/build-windows.py` signe les deux exécutables avant l'archive `.zip`, puis l'installateur, et
vérifie chaque signature (`signtool verify /pa`) ; les `.sha256` et vos `.sig` sont faits ensuite, sur les fichiers signés.
`AXIORHUB_SIGNTOOL` désigne `signtool.exe` s'il n'est pas trouvé dans le kit Windows. `AXIORHUB_WIN_SIGNER_TOUT=1` signe aussi toutes
les bibliothèques, ce qu'exige le Microsoft Store pour un installateur `.exe`.

**À savoir** : même signé, SmartScreen peut encore avertir sur les premières versions, le temps que la réputation de l'éditeur
s'établisse ; l'éditeur affiché devient le vôtre. Les mises à jour automatiques ne passent pas par SmartScreen : seule la première
installation est concernée.

## Microsoft Store

- Installateur `.exe` sur le Store : il doit être signé par un certificat reconnu (toutes ses bibliothèques comprises) : la voie
  Windows ci-dessus reste nécessaire.
- Paquet MSIX : le Store le signe lui-même, sans certificat à acheter, et l'installation depuis le Store ne montre pas SmartScreen.
  En contrepartie, les mises à jour passent par le Store (examen à chaque version) et non plus par la mise à jour signée d'AxiorHub,
  et l'application tourne dans le cadre d'un paquet MSIX : à étudier comme un lot à part avant de s'y engager.

# Composants tiers et compatibilité — AxiorHub 5.6.135

Date de l’audit direct : 6 octobre 2026. Identifiant de licence du code
AxiorHub : `AGPL-3.0-or-later`.

Ce relevé couvre les dépendances déclarées dans l’image Docker principale et le
pont vocal optionnel. Les paquets transitifs exacts de l’image de base doivent
être figés et rescannés à chaque publication d’image.

| Composant | Version déclarée | Licence principale | Usage | Conclusion de l’audit direct |
|---|---:|---|---|---|
| Python | image `python:3.12-slim` | PSF-2.0 | environnement | compatible |
| Waitress | 3.0.2 | ZPL-2.1 | serveur WSGI | compatible |
| cryptography | 44.0.0 | Apache-2.0 OR BSD-3-Clause | coffre chiffré des connexions et notifications mobiles (VAPID), image Docker | compatible |
| HTMX | 2.0.8 | 0BSD | formulaires dynamiques, copie locale | texte inclus dans `agent/static/HTMX-LICENSE.txt` |
| pypdf | 4.3.1 | BSD-3-Clause | lecture, tampon et assemblage des PDF de pièces (5.1.0), copie locale sans dépendance | texte inclus dans `agent/_vendor/pypdf/LICENSE` ; imports rendus relatifs, code non modifié par ailleurs |
| pypdfium2 (PDFium) | 4.30.0 | Apache-2.0 OR BSD-3-Clause (PDFium : BSD-3-Clause et Apache-2.0) | poste Windows : rendu des pages des aperçus Word sans Poppler (5.6.30) | compatible ; notices de PDFium incluses dans le paquet installé |
| Poppler / `poppler-utils` | paquet Debian | GPL-2.0-or-later et licences de fichiers | processus séparé d’extraction PDF | redistribuable avec notices et sources correspondantes selon le paquet |
| Tesseract OCR + données françaises | paquet Debian | Apache-2.0 | processus séparé OCR | compatible |
| LibreOffice Writer | paquet Debian | MPL-2.0 et licences de fichiers | processus séparé DOCX/PDF | compatible ; conserver les notices du paquet |
| curl | paquet Debian | curl | contrôle de santé | compatible |
| tini | paquet Debian | MIT | init du conteneur | compatible |
| eSpeak NG | paquet Debian | GPL-3.0-or-later et notices des données vocales | synthèse française locale, processus distinct | conserver licences et sources du paquet ; versions exactes à résoudre au build |
| piper-tts (Piper, OHF-Voice) | 1.9.0 | GPL-3.0-or-later | voix naturelles locales (5.6.118, lot N2) : postes Windows et macOS, serveur, image Docker | compatible avec l’AGPL-3.0 (article 13) ; avis de licence conservés ; espeak-ng (GPL-3.0-or-later, commit 724808c) intégré |
| onnxruntime | 1.32.0 | MIT | exécution des modèles de voix Piper et de ColBERT (5.6.134) | compatible |
| numpy | 2.5.5 | BSD-3-Clause | dépendance d’onnxruntime | compatible |
| flatbuffers, protobuf, packaging, pathvalidate | 25.12.19, 7.36.2, 26.4, 3.3.1 | Apache-2.0 ; BSD-3-Clause ; Apache-2.0 OR BSD-2-Clause ; MIT | dépendances d’onnxruntime et de piper-tts | compatibles |
| Voix Piper (téléchargées à la demande) | révision 0e65c26 de rhasspy/piper-voices | CC0, CC BY 3.0/4.0, CC BY-SA 4.0 selon la voix | lecture vocale ; jamais dans l’installateur, installées par l’administrateur | MODEL_CARD conservé avec chaque voix, crédits affichés dans Paramètres › Voix (SIWIS, UPMC, Sharvard, Hi-Fi TTS…) |
| llama.cpp (`llama-server`, téléchargé à la demande) | publication b13023 (commit 7258196) | MIT | moteur local des postes Windows et macOS (5.6.118, lot E2) : jamais dans l’installateur ; téléchargé depuis les publications officielles de ggml-org/llama.cpp par l’administrateur, empreinte sha256 contrôlée, rangé dans le dossier d’état d’AxiorHub, lancé comme processus distinct sur 127.0.0.1 | compatible ; texte dans `LICENSES/MIT-llama.cpp.txt` (et le fichier `LICENSE` de l’archive, conservé à côté du programme) ; serveur : image officielle `ghcr.io/ggml-org/llama.cpp:server-b13004` ajoutée par l’administrateur |
| Modèles GGUF d’Unsloth (téléchargés à la demande) | unsloth/Qwen3.5-9B-GGUF révision 3885219, unsloth/Qwen4-35B-A3B-GGUF révision 85a5118, unsloth/gemma-4-26B-A4B-it-GGUF révision c099eb4, unsloth/gemma-4-E2B-it-GGUF révision 0314792 (5.6.127) et unsloth/Muse-Glimmer-1.5-30B-GGUF révision 3fd47b6 (5.6.134) | Apache-2.0 | modèles du moteur local ; jamais dans l’installateur, installés par l’administrateur | compatible ; empreintes sha256 figées dans `agent/installation_moteur56118.py` |
| Qwen3-Embedding-0.6B GGUF (téléchargé à la demande) | Qwen/Qwen3-Embedding-0.6B-GGUF révision 370f27d, fichier Qwen3-Embedding-0.6B-Q8_0.gguf | Apache-2.0 | index de recherche du moteur local (option « Index de recherche sur ce moteur », seconde instance de llama-server) ; jamais dans l’installateur, installé par l’administrateur | compatible ; empreinte sha256 figée dans `agent/installation_moteur56118.py` (`GGUF_EMBEDDINGS`) |
| mLateOn (LightOn, modèle ColBERT, téléchargé à la demande) | lightonai/mLateOn révision bbd883a, fichiers model_int8.onnx et tokenizer.json | Apache-2.0 | comparaison mot à mot de la recherche dans les pièces (5.6.134, ALRE-6), exécutée par onnxruntime ; jamais dans l’installateur, installé par l’administrateur | compatible ; empreintes sha256 figées dans `agent/colbert134.py` ; aucun code de PyLate copié |
| Pandoc (jgm/pandoc, téléchargé à la demande) | 3.14 (publication du 2026-11-12) | GPL-2.0-or-later | conversions Word ↔ ODT ↔ Markdown ↔ HTML ↔ RTF (5.6.118, lot P1) : programme distinct appelé par AxiorHub, jamais dans l’installateur des postes (téléchargé par l’administrateur depuis la publication officielle, empreinte sha256 du catalogue figé), installé à la construction de l’image Docker | compatible (processus séparé, aucun lien) ; texte de licence et avis dans `LICENSES/GPL-2.0-pandoc.txt`, avis `COPYRIGHT.txt` conservé à côté du programme sous Windows ; source : https://github.com/jgm/pandoc/tree/3.14 |
| MarkItDown (microsoft/markitdown) | 0.1.10 | MIT | lecture en texte des fichiers des archives ZIP à analyser (5.6.118, lot P2) : postes Windows, macOS Apple Silicon, serveur, image Docker ; extras docx, pptx, outlook seulement | compatible ; texte dans `LICENSES/MIT-markitdown.txt` ; dépendance installée, aucun code copié dans le dépôt |
| Magika (google/magika) | 1.0.3 | Apache-2.0 | détection du type de fichier de MarkItDown (modèle ONNX embarqué, exécuté par onnxruntime) | compatible ; texte dans `LICENSES/markitdown56118-dependances.txt` |
| beautifulsoup4, soupsieve, markdownify, charset-normalizer, urllib3, python-pptx | 4.15.0, 4.1.4, 1.2.4, 3.5.3, 2.8.0, 1.0.2 | MIT | dépendances de MarkItDown (HTML, détection d’encodage, PowerPoint) | compatibles ; textes dans `LICENSES/markitdown56118-dependances.txt` |
| requests, idna, click, colorama, lxml | 2.34.2, 3.21, 8.5.1, 0.4.6, 6.2.1 | Apache-2.0 ; BSD-3-Clause ; BSD-3-Clause ; BSD-3-Clause ; BSD-3-Clause | dépendances de MarkItDown et de Magika (colorama : Windows seulement) | compatibles ; textes dans `LICENSES/markitdown56118-dependances.txt` |
| mammoth, cobble, XlsxWriter, olefile | 1.13.1, 0.1.4, 3.3.5, 0.47 | BSD-2-Clause ; BSD (variante non précisée par le paquet) ; BSD-2-Clause ; BSD-2-Clause | Word (mammoth), PowerPoint (XlsxWriter, dépendance de python-pptx), Outlook .msg (olefile) | compatibles ; textes dans `LICENSES/markitdown56118-dependances.txt` (cobble ne distribue aucun texte : relevé de son classificateur) |
| typing-extensions, defusedxml, certifi | 4.16.0, 0.7.1, 2026.11.20 | PSF-2.0 ; PSF-2.0 ; MPL-2.0 | dépendances de MarkItDown | compatibles (MPL-2.0 : fichier non modifié) ; textes dans `LICENSES/markitdown56118-dependances.txt` |
| Pillow | 10.3.0 | HPND (MIT-CMU) | dépendance de python-pptx, livrée avec MarkItDown (servait déjà à construire l’icône) | compatible ; avis inclus dans le paquet installé |
| Minisign | paquet Debian | ISC | vérification des archives de mise à jour | compatible |
| FastAPI | 0.116.1 | MIT | pont vocal optionnel | compatible |
| gradio_client | 1.13.3 | Apache-2.0 | pont vocal optionnel | compatible |
| python-multipart | 0.0.20 | Apache-2.0 | pont vocal optionnel | compatible |
| Uvicorn | 0.35.0 | BSD-3-Clause | pont vocal optionnel | compatible |
| Segno | 1.6.6 | BSD-3-Clause | QR code d’association d’un téléphone (5.6.74), copie locale sans dépendance | texte inclus dans `agent/_vendor/segno/LICENSE` ; modules repris sans modification (`__init__`, `consts`, `encoder`, `utils`, `writers`) |
| Row-Bot (extraits adaptés) | commit fca083b (25/10/2026) | Apache-2.0 | navigateur supervisé du poste : plan de page, contrôle des conséquences, classement des adresses (`agent/nav5673.py`) | compatible (Apache-2.0 vers AGPL-3.0) ; texte dans `LICENSES/Apache-2.0.txt`, mention dans `NOTICE-row-bot` |
| psycopg, psycopg-binary (Psycopg 3) | 3.3.11 | LGPL-3.0-only | pilote PostgreSQL de la conduite des dossiers (5.6.134, lot AZ) : postes Windows et macOS, serveur, image Docker ; paquet `python3-psycopg` de la distribution sous Linux ; importé seulement si PostgreSQL est choisi | compatible avec l’AGPL-3.0 ; dépendance installée et non modifiée, remplaçable ; texte dans `LICENSES/LGPL-3.0-psycopg.txt` ; `psycopg-binary` embarque libpq (licence PostgreSQL) et OpenSSL (Apache-2.0) : notices du paquet à conserver ; source : https://github.com/psycopg/psycopg |
| PostgreSQL (image `postgres:17-alpine`, ou paquet de la distribution) | 17 (image) | PostgreSQL | base de la conduite des dossiers (5.6.134, lot AZ), service séparé, installé avec le serveur ; jamais dans l’installateur des postes | compatible (processus séparé) |
| pyHanko (MatthiasValvekens/pyHanko) | 0.34.1 | MIT | horodatage RFC 3161 et vérification des jetons (5.6.121, lot SG) : postes Windows et macOS ; le serveur Linux vérifie sans lui | compatible ; texte dans `LICENSES/MIT-pyhanko.txt` ; dépendance installée, aucun code copié dans le dépôt |
| pyhanko-certvalidator, asn1crypto, oscrypto, uritools, tzlocal, PyYAML | 0.30.2, 1.5.1, 1.3.0, 5.0.0, 5.3.1, 6.0.3 | MIT | dépendances de pyHanko (certificats, ASN.1, fuseaux, configuration) | compatibles |
| DocuSeal (docusealco/docuseal) | 3.4.2 | AGPL-3.0 | signature électronique auto-hébergée (5.6.121, lot SG) : image Docker officielle téléchargée par le serveur du cabinet à la demande de l’administrateur, non redistribuée | compatible ; service séparé, aucun code copié |
| Docassemble (jhpyle/docassemble) | 1.10.20 | MIT | questionnaires facultatifs (5.6.121, lot DA) : image Docker officielle téléchargée par le serveur du cabinet à la demande de l’administrateur, non redistribuée | compatible ; service séparé, aucun code copié |
| SearXNG (searxng/searxng) | 2026.12.11-810901eb5 | AGPL-3.0 | métamoteur de recherche du serveur (5.6.121, lot SX) : image Docker officielle téléchargée par le serveur du cabinet à la demande de l’administrateur, non redistribuée | compatible ; service séparé, aucun code copié |

Les modèles IA, services MCP, plugins Lawve, services Nextcloud, Roundcube,
Open WebUI et sites AxiorHub connectés ne sont pas incorporés au code par le
seul fait d’être configurés. Leurs licences, conditions d’utilisation et droits
sur les données doivent être contrôlés séparément avant distribution ou usage.

## Contrôles avant publication

1. résoudre l’image de base Docker en digest immuable ;
2. construire l’image publique depuis une copie nettoyée ;
3. générer un SBOM complet de l’image construite avec Syft ou un outil équivalent ;
4. scanner licences et vulnérabilités de toutes les dépendances transitives ;
5. joindre les textes et mentions exigés par les paquets effectivement embarqués ;
6. comparer ce résultat à `SBOM.cdx.json` et bloquer la publication en cas d’écart.

Ce fichier est un inventaire technique de conformité, pas un avis juridique.

## Dépendance cryptographique (5.6.7)

- cryptography (Apache-2.0 ou BSD) : coffre local Fernet et notifications web. Requise pour créer ou lire un secret chiffré ; aucun repli en clair en cas d’absence.

## Services vocaux optionnels (5.6.8)

Le code de Kokoro-FastAPI, les poids Kokoro, les voix Chatterbox et ElevenLabs ne
sont pas incorporés dans cette archive. L'extension `docker-compose.voice568.yml`
référence séparément l'image CPU Kokoro-FastAPI `v0.1.4` du projet
https://github.com/remsky/Kokoro-FastAPI. Avant sa distribution, résoudre l'image
en digest, vérifier les licences du serveur, des poids, des voix et des dépendances
transitives, puis produire son SBOM. Cette image n'a pas été construite ou exécutée
dans la recette de livraison. Le serveur Chatterbox n'est pas fourni : l'adaptateur
requiert une API locale compatible `/v1/audio/speech`. ElevenLabs est un service
externe soumis au compte, à la tarification et aux conditions du fournisseur.

Le connecteur Google Calendar utilise HTTPS/OAuth et la bibliothèque standard
Python ; aucun SDK Google ni code de service Google n'est incorporé au paquet.
L'utilisation de l'API reste soumise aux autorisations du compte et aux conditions
du fournisseur. Nextcloud et les autres serveurs CalDAV restent des services
séparés. Les migrations 0568/0569 n'ajoutent aucune dépendance Python tierce.

## Interface (5.6.82)

Fichiers construits avec esbuild à partir des paquets npm officiels, hébergés localement dans `agent/static/`, sans ressource externe ni télémétrie.

- `carbon5682.js` : Carbon Web Components 2.66.0 (`@carbon/web-components`, IBM), Apache-2.0, et ses dépendances (Lit, BSD-3-Clause).
- `pdfjs5682.js`, `pdf.worker5682.js` : PDF.js 6.4.299 (`pdfjs-dist`, Mozilla), Apache-2.0.

## Interface Carbon (5.6.89)

`carbon5682.js`, `ui_icones5689.py`, `ui_jetons_carbon5689.py` et la police sont reconstruits par `python scripts/build-carbon.py` depuis `scripts/carbon5689/package-lock.json` (`npm ci --ignore-scripts`). Node et npm servent à construire, jamais à l'exécution ; aucun CDN n'est employé. Empreintes et versions : `scripts/carbon5689/manifeste.json`. Le paquet `carbon-components`, dont le support est terminé, n'est pas utilisé.

- `@carbon/web-components` 2.66.0, `@carbon/icons` 11.91.0, `@carbon/icon-helpers` 10.47.0, `@carbon/themes` 11.84.0 (IBM) : Apache-2.0 (`LICENSES/Apache-2.0.txt`).
- `lit` 3.3.3, `lit-html` 3.3.3, `lit-element` 4.2.2, `@lit/reactive-element` 2.1.2 : BSD-3-Clause (`LICENSES/BSD-3-Clause-Lit.txt`).
- `@floating-ui/dom` 1.8.0, `@floating-ui/core` 1.8.0, `@floating-ui/utils` 0.2.12 : MIT (`LICENSES/MIT-floating-ui.txt`).
- `plex-sans-400.woff2`, `plex-sans-600.woff2` : IBM Plex Sans 1.1.0 (`@ibm/plex-sans`), sous-ensemble latin, SIL Open Font License 1.1 (`LICENSES/OFL-1.1-IBM-Plex.txt`).
- `figtree-latin.woff2` (5.6.96, police par défaut de l'interface) : Figtree (The Figtree Project Authors, `github.com/erikdkennedy/figtree`, dernière version publiée 2.0.3), fichier variable (graisses 300 à 900) du sous-ensemble latin tel que Google Fonts le distribue (révision `v9`, téléchargé le 2026-11-09), copié tel quel dans l'arbre et servi par l'application (aucun CDN), SIL Open Font License 1.1 (`LICENSES/OFL-1.1-Figtree.txt`). sha256 `4ba7d3d096695818fe0686be4f1e82c6b05134e18a22260336130335027462dd`.
- `inter-variable.woff2` (5.6.113, police du style « Épuré ») : Inter 4.1 (The Inter Project Authors, `github.com/rsms/inter`), fichier variable officiel `web/InterVariable.woff2` de la publication `v4.1` (graisses 100 à 900, jeu de caractères complet : le sous-ensemble latin n'a pas été produit), copié tel quel et servi par l'application (aucun CDN), SIL Open Font License 1.1 (`LICENSES/OFL-1.1-Inter.txt`). Empreinte vérifiée deux fois (archive de la publication et dépôt à l'étiquette `v4.1`), sha256 `693b77d4f32ee9b8bfc995589b5fad5e99adf2832738661f5402f9978429a8e3`. Le style « Épuré » s'inspire de l'interface d'Open WebUI (gris neutres, boutons noir et blanc) sans en reprendre le nom, le logo ni aucun fichier.

Télémétrie : `@carbon/web-components` dépend de `@ibm/telemetry-js`, qui ne s'exécute qu'au script d'installation npm. La construction passe `--ignore-scripts` et pose `CARBON_TELEMETRY_DISABLED=1` et `IBM_TELEMETRY_DISABLED=true` : aucune mesure n'est émise, et ce paquet n'entre pas dans les fichiers servis.

## Tableau blanc Excalidraw (5.6.103)

`excalidraw56103.js`, `excalidraw56103.css` et le dossier `excalidraw56103/` (morceaux chargés à la demande et polices) sont reconstruits par `python scripts/build-excalidraw.py` depuis `scripts/excalidraw56103/package-lock.json` (`npm ci --ignore-scripts`, esbuild 0.25.12). Node et npm servent à construire, jamais à l'exécution ; aucun CDN n'est employé : les adresses de secours des polices, les widgets de réseaux sociaux et les services d'excalidraw.com (partage, bibliothèques publiques, collaboration, IA) sont retirés à la construction, chaque remplacement étant compté. Empreintes, versions et licences de chaque paquet : `scripts/excalidraw56103/manifeste.json`. Textes de licence et avis de droits d'auteur : `LICENSES/Excalidraw-5.6.103-licences.txt`.

- `@excalidraw/excalidraw` 0.18.1 et `@excalidraw/mermaid-to-excalidraw` 2.2.2 (Excalidraw) : MIT.
- `react` et `react-dom` 18.3.1 (Meta) : MIT ; `mermaid` 11.17.2 : MIT ; composants Radix UI : MIT ; d3 7.9.2 et ses modules : ISC (d3-ease, d3-sankey : BSD-3-Clause).
- Autres : `browser-fs-access` et `crc-32` (Apache-2.0), `dompurify` 3.4.18 ((MPL-2.0 OR Apache-2.0), Apache-2.0 retenue), `fractional-indexing` (CC0-1.0), `pako` ((MIT AND Zlib)), `tslib` (0BSD) ; le reste sous MIT ou ISC (liste complète dans le manifeste).
- Polices servies : Assistant, Cascadia Code, Excalifont, Lilita One, Nunito, Virgil (SIL Open Font License 1.1) ; Comic Shanns (MIT). Polices omises : Liberation Sans (licence renvoyant à un accord extérieur non vérifiable) et Xiaolai (13 Mo).

Aucune licence GPL, AGPL ou inconnue parmi les paquets assemblés.

## Parcours navigateur (5.6.94, outil de développement)

`scripts/parcours-navigateur.py` pilote un navigateur avec Playwright pour Python 1.63.0 (Microsoft, Apache-2.0) : Chromium dans la recette GitHub, Microsoft Edge déjà installé sur un poste Windows. Playwright et ses navigateurs s'installent à part, sur le poste de développement ou dans la recette ; ils ne sont ni copiés dans l'arbre, ni livrés dans un paquet (`.deb`, Windows, image), ni installés sur le serveur du cabinet, et n'appartiennent pas au SBOM d'exécution. Voir `docs/PARCOURS-NAVIGATEUR.md`.

## Évaluation des brouillons (5.6.95, outil de développement)

`scripts/evaluation-redaction.py` juge les brouillons de courriels avec **DeepEval** 4.3.3 (Confident AI, Apache-2.0) et le modèle local **Qwen2.5-7B-Instruct** (`qwen2.5:7b` par Ollama, Alibaba Cloud, Apache-2.0). Les deux s'installent à part, sur le poste de développement seulement (environnement virtuel dédié, modèle dans Ollama) ; ils ne sont ni copiés dans l'arbre, ni livrés dans un paquet, ni installés sur le serveur du cabinet, et n'appartiennent pas au SBOM d'exécution. Télémétrie de DeepEval coupée avant tout import, aucun compte Confident AI. Voir `docs/EVALUATION-REDACTION.md`.

## Voix dans le navigateur (5.6.94)

Fichiers copiés sans modification, servis par AxiorHub depuis `agent/static/` ; aucun CDN ni Hugging Face n'est contacté à l'usage. Empreintes sha256 : `agent/voix5694.py` (`FICHIERS`), vérifiées par `tests/test_v5694_voix.py`. Les fichiers `LICENSE` et `NOTICE` d'origine sont conservés à côté des fichiers (`agent/static/brindille/`, `agent/static/alkove/`).

- **Brindille** (Eddy Bordi), modèle `edbrdi/brindille` de Hugging Face, révision `d393e3d5161937f2064bcfef33213749af4979f0` : `tts.js`, `tts.wasm`, `model/tts.alk`, `model/tts.params.bin`, `model/tts.json`, Apache-2.0 (`agent/static/brindille/LICENSE`, `NOTICE`). Synthèse vocale française produite dans le navigateur (Web Worker) ; une seule voix, aucun clonage.
  - **Voix Estelle** de Pocket TTS (Kyutai, https://github.com/kyutai-labs/pocket-tts) : Creative Commons Attribution 4.0 International (CC BY 4.0, https://creativecommons.org/licenses/by/4.0/). L'enregistrement d'Estelle (https://huggingface.co/kyutai/tts-voices) est publié par Kyutai sous CC0. Attribution affichée dans Paramètres › Voix.
  - **Dictionnaire de prononciation** `model/fr.dict.bin`, dérivé du dictionnaire français du **Montreal Forced Aligner** (https://github.com/MontrealCorpusTools/mfa-models) : CC BY 4.0. Modifications par l'auteur de Brindille : prononciations converties vers les phonèmes du modèle, réduites à 19 662 mots.
  - **Lex** (`model/lex.alk`, https://huggingface.co/alkove-ai/alkove-lex-1-preview, révision `9365b7c6aa1555a561548e5198d2becf7f7ffe00`) : Apache-2.0.
  - Réseau et synthétiseur harmonique + bruit d'après **AuroraTTS-100K** (AuroraAI-Research, https://huggingface.co/AuroraAI-Research/AuroraTTS-100K) : Apache-2.0.
  - Moteur d'inférence Alkove compilé dans `tts.wasm` : Apache-2.0 ; ses tables de texte dérivent de l'Unicode Character Database 16.0 sous **Unicode License v3** (texte complet dans `agent/static/brindille/NOTICE`).
- **Alkove** 0.4.2 (paquet npm `alkove`, Eddy Bordi, https://github.com/alkove-ai/alkove) : `dist/index.js`, `api-63K47HT3.js`, `chunk-FC4ZSMUX.js`, `chunk-IMUNEOSF.js`, `chunk-MZOMHWYI.js`, `alkove-worker.js`, `alkove-worklet.js`, `alkove-engine.wasm`, Apache-2.0 (`agent/static/alkove/LICENSE`, `NOTICE`). Version 0.x figée : l'API employée est consignée dans `agent/voix5694.py` (`ALKOVE_API`). Traitement du micro dans le navigateur (dictée, conversation vocale) ; aucune empreinte vocale n'est apprise ni conservée.
  - Modèle **Focus** `alkove-focus-1-preview.alk` (https://huggingface.co/alkove-ai/alkove-focus-1-preview, révision `8e91ef608366cf503fbd8aaa44bc2000dce899ed`) : Apache-2.0 ; dérivé de **GTCRN** (Rong Xiaobin, https://github.com/Xiaobin-Rong/gtcrn), licence MIT (texte dans `agent/static/alkove/NOTICE`).
  - Modèle **Cue** `alkove-cue-1-preview.alk` (https://huggingface.co/alkove-ai/alkove-cue-1-preview, révision `0e1f30380bdfb3201b5d4fd7d9e4197f71f11a60`) : Apache-2.0.
  - Les tables de texte d'alkove-core dérivent de l'Unicode Character Database 16.0 : **Unicode License v3** (texte dans `agent/static/alkove/NOTICE`).
  - Les deux modèles ont été téléchargés une fois, aux révisions et empreintes figées par le manifeste du paquet, pour être copiés dans l'arbre ; Alkove vérifie de nouveau leur sha256 dans le navigateur.

Compatibilité : Apache-2.0, MIT et Unicode License v3 sont compatibles avec l'AGPL-3.0-or-later pour une distribution conjointe ; CC BY 4.0 (voix, dictionnaire) impose l'attribution, l'indication des modifications et le lien vers la licence, assurés ici et sur la page Voix. La marque Alkove n'est pas utilisée pour désigner AxiorHub.

## Dictée sur le poste : whisper.cpp (5.6.110)

Moteur de transcription embarqué dans l'application Windows (dossier `dictee` à côté des exécutables) et dans le paquet Ubuntu du poste
construit avec `--dictee` (`/usr/lib/axiorhub-pilote/dictee`). Il n'est fourni ni dans le paquet serveur ni dans l'image Docker. Copie
réduite produite par `scripts/preparer-dictee.py` à partir des archives officielles, empreintes vérifiées ; binaires repris sans
modification ; ils ne sont pas versionnés dans le dépôt. Programme lancé comme processus distinct, une fois par dictée.

- **whisper.cpp** `b5907` (commit `5eaee0cc9024eb9e9a99469199920c8b7f5cb9ec`, https://github.com/ggml-org/whisper.cpp), y compris la
  bibliothèque **ggml** de la même publication : licence **MIT**, « Copyright (c) 2023-2026 The ggml authors ». Archives d'origine :
  `whisper-bin-x64.zip` (9168428 octets, sha256 `ecca07b277d943e9b9f4712856a144b857271a6b333104e511e1988e80db582b`) et
  `whisper-bin-ubuntu-x64.tar.gz` (10413708 octets, sha256 `a6199027fe5b4239c84171d2bca4c0ff44ec86a515494d5a39b237b212d429bd`).
  Fichiers repris : `whisper-cli`, `whisper`, `ggml`, `ggml-base` et les variantes `ggml-cpu-*` choisies selon le processeur (9 sous
  Windows, 14 sous Linux). Texte de la licence : `LICENSE-whisper.cpp.txt` ; avis : `THIRD_PARTY_NOTICES-DICTEE.txt` ; tailles et
  empreintes : `MANIFEST-dictee.json` (tous trois à côté du moteur).
- **Composant Microsoft Visual C++ 2015-2022** (`MSVCP140.dll`, `VCRUNTIME140.dll`, `VCRUNTIME140_1.dll`, `VCOMP140.DLL`) : requis par le
  moteur sous Windows, **non redistribué** par AxiorHub ; l'utilisateur l'installe au besoin depuis Microsoft
  (https://aka.ms/vs/17/release/vc_redist.x64.exe), sous les conditions de Microsoft.
- **libgomp1** (bibliothèque d'exécution de GCC, GPL-3.0-or-later avec exception GCC Runtime Library) : dépendance du paquet Ubuntu,
  fournie par la distribution, jamais copiée.
- **Modèles Whisper** (OpenAI, licence MIT), convertis au format ggml et publiés dans le dépôt Hugging Face `ggerganov/whisper.cpp`
  (révision `5359861c739e955e79d9a303bcbc70fb988958b1`, licence MIT) : `ggml-base-q5_1.bin`, `ggml-small-q5_1.bin`,
  `ggml-large-v3-turbo-q5_0.bin`. **Absents des paquets** : téléchargés sur le poste à la demande de l'administrateur (taille et sha256
  vérifiées), ou déposés à la main. Voir `docs/DICTEE-POSTE.md`.

Compatibilité : MIT est compatible avec l'AGPL-3.0-or-later pour une distribution conjointe ; l'avis de copyright et le texte de la
licence accompagnent les binaires.

## Éditeur intégré WordCraft (5.6.108)

**WordCraft** 0.18.1, édition web (ArtCraft Team et contributeurs, https://github.com/storytold/wordcraft), « alpha » selon ses auteurs : archive `wordcraft-web-0.18.1.zip` (sha256 `3daa7c2d1f209a7eeb2527fcefa3fe31e875848fb1970d68f54edae55fe0bc9f`, conforme au `SHA256SUMS.txt` signé de la publication), copiée sans modification dans `agent/static/wordcraft-0.18.1/` et servie par AxiorHub ; aucun CDN ni service de l'éditeur n'est contacté à l'usage (audit des requêtes : `docs/WORDCRAFT-FIDELITE-5.6.108.md`). Seuls trois fichiers sont servis (colle JavaScript, extrait `snippets/eframe-…/inline0.js`, module WebAssembly) ; empreintes dans `agent/wordcraft56108.py` (`FICHIERS`), vérifiées par `tests/test_v56108_editeur.py`. Facultatif : réglage administrateur dans Réglages de l'atelier.

- Code : **MIT OR Apache-2.0** au choix (`agent/static/wordcraft-0.18.1/LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE`).
- Matériel embarqué dans le module WebAssembly, listé fichier par fichier dans `agent/static/wordcraft-0.18.1/ATTRIBUTION.md` et `NOTICE` : polices sous **SIL Open Font License 1.1** (Source Sans 3, Source Serif 4, Inter, JetBrains Mono, polices japonaises, coréennes, chinoises, arabe, hébreu, thaï, géorgien, dévanagari et symboles ; textes `OFL-*.txt` dans le même dossier), dictionnaires et listes de mots (SCOWL, notices d'origine reproduites dans `NOTICE`), motifs de césure (LPPL 1.3 ou MIT, CC0), données publiques ; aucune licence à réciprocité (GPL, LGPL, MPL) relevée dans `NOTICE` ni `ATTRIBUTION.md`.
- Le nom, la marque et les logos ArtCraft ne sont pas couverts par la licence du code : ils restent tels quels, dans l'éditeur non modifié, et ne désignent jamais AxiorHub.

Compatibilité : MIT, Apache-2.0, OFL-1.1 (polices distribuées avec le logiciel, non vendues seules), BSD et LPPL-ou-MIT sont compatibles avec l'AGPL-3.0-or-later pour une distribution conjointe.

## Éditeurs intégrés GridCraft, PdfCraft et DeckCraft (5.6.110)

Éditions web officielles, « alpha » selon leurs auteurs (ArtCraft Team et contributeurs ; copyright des fichiers `LICENSE-MIT` : « Copyright (c) 2026 ArtCraft Team and the GridCraft contributors », de même pour PdfCraft et DeckCraft), copiées sans modification et servies par AxiorHub seulement (aucun CDN ni service de l'éditeur contacté à l'usage) :

- **GridCraft 0.19.1** (tableur, https://github.com/storytold/gridcraft) : archive `gridcraft-web-0.19.1.zip` (sha256 `48c5d1b101befebb3c5ba3b7a14914f01c3207934813ed07dc4251b7ae116a78`) → `agent/static/gridcraft-0.19.1/`.
- **PdfCraft 0.21.1** (PDF, https://github.com/storytold/pdfcraft) : archive `pdfcraft-web-0.21.1.zip` (sha256 `fe9708d46af191aebb56f70eb32cf8b112b0b9452d17ae6ba3a8c4a8665fe748`) → `agent/static/pdfcraft-0.21.1/`.
- **DeckCraft 0.18.1** (présentations, https://github.com/storytold/deckcraft) : archive `deckcraft-web-0.18.1.zip` (sha256 `3196e537fcfab538aaa2e88584bc74e29bb584459b916ab584ac22fbafe32db5`) → `agent/static/deckcraft-0.18.1/`.

Empreinte et taille de chaque fichier déclarées dans `agent/craft56109.py` (`RELEASES`) et vérifiées par `tests/test_v56110_craft.py` ; seuls la colle JavaScript, l'extrait `snippets/eframe-…/inline0.js`, le module WebAssembly et, pour PdfCraft, le travailleur de reconnaissance de texte et ses deux modèles sont servis.

- Code : **MIT OR Apache-2.0** au choix (`LICENSE-MIT`, `LICENSE-APACHE`, `NOTICE` de chaque dossier ; GridCraft : aussi `ATTRIBUTION.md`).
- Matériel tiers embarqué dans les modules WebAssembly, listé dans `NOTICE` (et `ATTRIBUTION.md` pour GridCraft) : polices sous **SIL Open Font License 1.1**, données sous **Unicode License v3** (GridCraft), composants sous **BSD-3-Clause** (PdfCraft) et **ISC** (DeckCraft), éléments sous **CC0-1.0**, Apache-2.0 ; aucune licence GPL, LGPL ni MPL relevée dans ces fichiers.
- Modèles de reconnaissance de texte de PdfCraft, inchangés (`agent/static/pdfcraft-0.21.1/models/`), tels que décrits par `models/ATTRIBUTION.txt` : `text-detection.onnx` (« Ocrs text detection model ») et `text-recognition.onnx` (« Ocrs text recognition model »), « by Robert Knight (ocrs-models; trained on HierText, CC-BY-SA-4.0) », source https://github.com/robertknight/ocrs ; licence **CC-BY-SA-4.0** (Creative Commons Attribution-ShareAlike 4.0 International), texte complet dans `models/text-detection.onnx.LICENCE.txt` et `models/text-recognition.onnx.LICENCE.txt`. Distribués sans modification, avec leur attribution et leur licence.
- Le nom, la marque et les logos ArtCraft ne sont pas couverts par la licence du code : ils restent tels quels, dans les éditeurs non modifiés, et ne désignent jamais AxiorHub.

## Dictée TinyASR (5.6.135)

**TinyASR** (bibliothèque version 10, https://github.com/dkaraush/tinyasr, commit `c2e03f26442ab2e4b9e14c3919a85eede2f86d84`), fichiers inchangés dans `agent/static/tinyasr-10/` ; provenance détaillée dans `PROVENANCE.md` du même dossier, taille et empreinte de chaque fichier servi dans `agent/tinyasr135.py`.

- Moteur WebAssembly et modèle de parole français-allemand : **Apache-2.0** (`agent/static/tinyasr-10/LICENSE`). Entraînement, selon ses auteurs : principalement YODAS v3 (ESPnet), **CC BY 3.0**.
- Silero VAD (détection de la parole, https://github.com/snakers4/silero-vad) : **MIT**, copyright (c) 2020-present Silero Team.

## Traduction en direct, essai PolyTalk (5.6.113, composant tiers non embarqué)

PolyTalk CE (PolyTalkIO/polytalk, https://github.com/PolyTalkIO/polytalk, **AGPL-3.0-or-later**, BizzAppDev Systems) n'est pas
incorporé à AxiorHub : ni son code, ni ses images, ni ses modèles (faster-whisper, voix Piper ou Supertonic). L'administrateur clone le
dépôt sur le serveur et lance `install-polytalk.py`, qui construit les conteneurs depuis ce dépôt avec une surcharge (écoute sur 127.0.0.1,
traduction par l'Ollama local, contexte visuel désactivé, audio produit en mémoire seulement). AxiorHub n'en est que le client, par
sa WebSocket locale. Les licences de PolyTalk, de ses dépendances et de ses modèles s'appliquent à cette installation séparée ; une
redistribution de PolyTalk modifié serait soumise à l'AGPL. Détail : `docs/POLYTALK-ESSAI.md`.

## Images des avatars de la conversation vocale (5.6.117)

Portraits des avatars : images générées par IA pour l'auteur du projet, diffusées avec AxiorHub sous la même licence.

## Packs de compétences MikeOSS (5.6.128)

`resources/skills/mike/` : 169 compétences du dépôt libre `open-legal-products/mike-skills` (révision `34d46b2a1b97`), réparties en 11
packs, sous licence MIT (texte complet et avis de droits d'auteur : `resources/skills/mike/LICENSE-MIT.txt`). Les `SKILL.md` sont recopiés
sans modification ; les manifestes (titres et descriptions en français, droit applicable) et les colonnes des revues tabulaires
(`colonnes.json`, converties depuis `table-columns.yaml`) sont produits par `scripts/importer-competences-mike.py`. Auteurs et éditeurs
déclarés (Open Legal Products, MateMatic Solutions et les autres contributeurs) : `resources/skills/mike/PROVENANCE.md` et champ `author`
de chaque manifeste. Aucun script du dépôt n'est repris ni exécuté.

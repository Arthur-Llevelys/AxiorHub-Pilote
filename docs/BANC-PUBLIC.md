# Banc public : mesurer l’IA locale sur des cas fictifs

Ce banc permet à quiconque de mesurer, sur son propre ordinateur, ce que valent les modèles d’IA locaux d’AxiorHub Pilote pour le
travail d’un cabinet. Tout y est public : les cas, la méthode, la grille de notation, les références et le code de notation. **Aucune
donnée réelle** : personnes, sociétés, juridictions, villes, numéros et adresses sont inventés (adresses en `example.test`).

> **Aucun résultat n’est publié tant qu’il n’a pas été mesuré.** Le tableau « Résultats » ci-dessous est vide (« à mesurer ») ;
> seuls les travaux complets de la 5.6.133 ont été mesurés, dans leur propre partie. Aucune comparaison avec un produit du marché n’est annoncée ici. Un résultat mesuré sera publié tel
> quel, même s’il est loin de la référence.

## Ce que contient le banc

### 1. Rédaction (nouveau en 5.6.129) — `bench/public56129/redaction/`

18 cas de rédaction, chacun avec sa **référence** rédigée dans un fichier séparé (`references/<id>.md`).

| Langue | Jeu de réglage | Jeu de vérification | Genres |
|---|---:|---:|---|
| Français | 6 | 6 | courriers à un confrère, mises en demeure, conclusions courtes, notes de synthèse, clauses |
| Anglais (Angleterre et pays de Galles) | 1 | 1 | lettre avant procès, clause de limitation de responsabilité |
| Allemand | 1 | 1 | mise en demeure de payer, courrier à un confrère |
| Espagnol | 1 | 1 | mise en demeure de payer, note interne |
| **Total** | **9** | **9** | |

Fichiers :
- `reglage.json` et `verification.json` : les cas (consigne, pièce éventuelle, données, plan attendu, éléments attendus et interdits,
  citations attendues, fourchette de longueur) ;
- `references/` : une référence par cas ;
- `grille.md` et `grille.json` : la grille de notation et son barème ;
- `citations-verifiees.json` : chaque texte cité par une référence, avec la source officielle où il a été relu le 22 décembre 2026
  (Légifrance, Gesetze im Internet, BOE, legislation.gov.uk) ; ce qui n’a pas été relu porte « [à vérifier] » dans la référence ;
- `manifeste.json` : l’empreinte SHA-256 de chaque fichier. Le banc est **figé** : un test échoue si un fichier change sans que le
  manifeste soit refait.

### 2. Tâches courtes (depuis 5.6.118 et 5.6.127) — `agent/cas56118/`, `agent/cas56127/`

Classement de courriels, extraction de données, choix d’outil et rédaction section par section, notés par le code sur des réponses à
schéma fermé : 50 cas de qualification (`agent/cas56118/cas.json`), un jeu de réglage et un jeu de contrôle (`agent/cas56127/besoins.json`,
`agent/cas56127/controle.json`) et un **jeu de vérification de 24 cas** (`agent/cas56127/verification.json`). Méthode détaillée dans
`agent/qualification56118.py`.

## Méthode

- **Réglage et vérification séparés.** Les consignes et les exemples donnés aux modèles ne peuvent être réglés que sur le jeu de
  réglage. Le jeu de vérification n’est **jamais** servi au réglage : la fonction `servir_au_reglage` de
  `agent/redaction_banc56129.py`, seule à livrer une référence avec sa consigne, refuse tout cas de vérification, et un test le
  prouve (`tests/test_v56129_banc.py`). Le chargement du jeu de réglage échoue aussi si un identifiant, une consigne ou une référence du
  jeu de vérification s’y retrouve.
- **Ce que voit le modèle.** Une consigne système courte (dans la langue du cas : rédiger complet, ne rien inventer, marquer
  « [à vérifier] » une référence incertaine), puis la consigne du cas, ses données, la pièce éventuelle et le plan attendu. Jamais la
  référence, jamais la liste des éléments attendus.
- **Références.** Rédigées pendant le développement par le modèle qui sert à développer le logiciel (Claude), sur ces seuls cas
  fictifs (décision D4 de l’avocat, 22 décembre 2026), puis figées dans le dépôt. Elles servent d’étalon pour mesurer l’écart ; elles
  ne constituent pas un avis juridique.
- **Notation.** Sur 100 points, cas par cas : exactitude 30, structure 15, ton 15, citations vérifiables 15, complétude 20, longueur 5.
  Le code note **55 points** (structure, éléments attendus et interdits, format des citations, longueur) ; l’exactitude et le ton
  (**45 points**) demandent une relecture humaine, saisie à part. Détail : `bench/public56129/redaction/grille.md`.
- **Écart avec la référence.** Le rapport donne, pour chaque cas, la note automatique du modèle, celle de la référence sur le même
  barème et l’écart ; puis les moyennes par langue et par genre.

## Reproduire la mesure

Prérequis : Python 3.11 ou plus récent, ce dépôt, et un modèle local qui tourne sur votre ordinateur (Ollama, ou le moteur local
d’AxiorHub — llama-server — démarré depuis Paramètres › IA, à l’adresse `http://127.0.0.1:8888`). Aucune clé d’IA externe, aucun service
en ligne.

```bash
# 1. Les consignes du jeu de vérification (sans les références)
python -m agent.redaction_banc56129 consignes --jeu verification --sortie consignes.jsonl

# 2. La rédaction par le modèle local (température 0, un essai par cas ; reprise possible après interruption)
python bench/public56129/rediger_local.py --consignes consignes.jsonl --moteur openai --adresse http://127.0.0.1:8888 \
    --modele gemma-4-E2B-it-UD-Q4_K_XL --sortie sorties-gemma4-e2b.json
#    avec Ollama : --moteur ollama --modele gemma4:e2b
#    moteur protégé par une clé : --cle-fichier chemin/vers/cle.txt (jamais la clé sur la ligne de commande)

# 3. La note automatique et l’écart avec la référence
python -m agent.redaction_banc56129 noter --jeu verification --sorties sorties-gemma4-e2b.json \
    --modele gemma4-e2b --machine "description de la machine" --le 2027-01-15 --sortie rapport-gemma4-e2b.json

# 4. (facultatif) La relecture humaine : {id: {"exactitude": x, "ton": y}}
python -m agent.redaction_banc56129 noter --jeu verification --sorties sorties-gemma4-e2b.json \
    --modele gemma4-e2b --manuelles notes-humaines.json --sortie rapport-complet-gemma4-e2b.json

# Contrôles du banc lui-même
python -m agent.redaction_banc56129 manifeste             # « Banc intact. »
python -m agent.redaction_banc56129 references --jeu verification
```

Modèles visés (noms du moteur local d’AxiorHub, `agent/installation_moteur56118.py`) :

| Modèle | Nom dans le moteur local (`--modele`) | Quantification |
|---|---|---|
| Gemma 4 E2B | `gemma-4-E2B-it-UD-Q4_K_XL` | UD-Q4_K_XL |
| Gemma 4 26B (A4B) | `gemma-4-26B-A4B-it-UD-Q4_K_XL` | UD-Q4_K_XL |
| Qwen3.5-9B | `Qwen3.5-9B-Q4_K_M` | Q4_K_M |
| Qwen4 (35B-A3B) | `Qwen4-35B-A3B-UD-Q4_K_M` | UD-Q4_K_M |

Tâches courtes (jeu de vérification de 24 cas), avec l’outil de la 5.6.118 :

```bash
python scripts/mesure-qualification56118.py --moteur moteur_local --adresse http://127.0.0.1:8888 \
    --modele gemma-4-E2B-it-UD-Q4_K_XL --jeu agent/cas56127/verification.json --sortie qualification-gemma4-e2b.json
```

## Résultats

Rien n’a encore été mesuré sur ce banc. Une ligne ne sera remplie qu’avec le rapport JSON correspondant, joint au dépôt ou à la page
de version, qui donne l’empreinte du jeu, le modèle, la machine et la date.

| Modèle | Rédaction, note automatique (sur 55) — vérification | Écart moyen avec la référence | Relecture humaine (sur 45) | Tâches courtes (24 cas) |
|---|---|---|---|---|
| Gemma 4 E2B | à mesurer | à mesurer | à mesurer | à mesurer |
| Gemma 4 26B | à mesurer | à mesurer | à mesurer | à mesurer |
| Qwen3.5-9B | à mesurer | à mesurer | à mesurer | à mesurer |
| Qwen4 | à mesurer | à mesurer | à mesurer | à mesurer |

## Travaux complets d’avocat (5.6.133) — `bench/public56133/`

Mesuré le 24 et le 25 décembre 2026 sur les 30 travaux de la moitié « vérification » (307 critères, pièces fictives), température 0, un essai par
travail, carte graphique de 16 Go. « Méthode » : relevé des faits, calculs par le programme, premier jet, rédaction, contrôle.

| Modèle | Question directe | Méthode de la 5.6.133 | Travaux avec erreur grave, directe puis méthode |
|---|---:|---:|---:|
| Gemma 4 26B | 215 sur 307 | 223 sur 307 | 9 puis 9 sur 30 |
| Qwen 3.5 9B | 175 sur 307 | 193 sur 307 | 22 puis 16 sur 30 |

À savoir avant de s’en servir :
- la notation est faite à l’aveugle par trois relecteurs IA, avec une règle sévère ; aucun avocat n’a relu ces notes ;
- la méthode a été refaite après une première mesure moins bonne que la question directe ; deux des trente travaux avaient alors été lus. Cette mesure
  n’est donc pas entièrement neuve ;
- l’écart de Gemma 4 (huit critères) est trop faible pour conclure ; celui de Qwen 3.5 est plus net.

## Publier un résultat

- Joindre le rapport JSON tel que produit (empreinte du jeu `empreinte_jeu`, modèle, machine, date) et les sorties du modèle.
- Mesurer sur le **jeu de vérification** ; le jeu de réglage peut être mesuré aussi, mais son résultat est présenté à part.
- Ne pas modifier le banc pour publier : un banc modifié a une autre empreinte, et son résultat n’est pas comparable.
- Publier tel quel, même un résultat faible ; signaler la relecture humaine (qui, quand) si les 45 points manuels sont donnés.

## Limites

- 18 cas, dont 6 en langue étrangère : un échantillon, pas une certification. Les cas en anglais, allemand et espagnol couvrent un
  genre chacun par jeu.
- La notation automatique est textuelle : une paraphrase juste peut être comptée manquante ; elle ne juge ni la justesse du
  raisonnement ni le ton.
- Une citation est dite « vérifiable » quand elle nomme son article et son texte ; le code ne vérifie pas ce que dit l’article.
- La consigne système de l’outil de la 5.6.118 est rédigée en français : pour les cas étrangers, utilisez `rediger_local.py`, qui
  envoie la consigne dans la langue du cas.
- Les références ont été rédigées par un modèle de pointe et relues pour ce banc ; elles restent à relire par un avocat de chaque
  pays avant toute autre utilisation.

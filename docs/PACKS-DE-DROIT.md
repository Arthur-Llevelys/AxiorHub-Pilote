# Packs de droit — guide de contribution

AxiorHub Pilote décrit chaque droit par un **pack** : un dossier de fichiers JSON et texte, **sans aucun code**. Le logiciel les charge,
les valide et s'en sert pour le cadrage de l'IA, les fonctions proposées, les jours fériés, les taxes, les registres, les trames et le
playbook. Ce guide s'adresse à qui veut corriger ou compléter un pack (avocat, juriste, relecteur d'un pays).

## 1. Règle d'or : rien d'inventé

- Chaque taux, jour férié, registre ou référence est **vérifié sur une source officielle** (journal officiel, site d'un ministère, d'une
  administration fiscale, d'un registre public) et cette source est **écrite dans le fichier** (`source`, adresse `https://`).
- Ce qui n'est pas vérifié reste **vide** et figure dans `a_fournir`. Les délais de procédure d'un droit « cadrage seulement » sont vides
  et annoncés « à fournir par un relecteur du pays ».
- Aucune trame ne cite un article que personne n'a vérifié. Aucune pièce n'est déclarée « relue » sans relecteur nommé.

## 2. Emplacement et structure

```
agent/data/packs/<DOSSIER>/
  pack.json        en-tête, libellés, niveau, relecture, empreintes, trames déclarées, renvois à la bibliothèque
  pack.sig         (facultatif) signature SSHSIG de pack.json
  profil.json      langue, fuseau, devise, formats, sources, vocabulaire, institutions (lot CJ)
  cadrage.json     cadrage de l'IA : droit et cinq natures d'acte (lot CJ)
  metier.json      jours fériés, taxes, facture, registres, monnaie, délais, fonctions, renvois aux modules
  playbook.json    playbook de relecture des contrats (neutre et minimal, ou renvoi au playbook par défaut)
  trames/*.txt     trames au format de la bibliothèque des modèles
```

Dossiers livrés : `FR`, `CA-QC`, `DE`, `ES`, `GB-EAW`, `US`. Le code de droit `UK-EAW` (bibliothèque des modèles, `juridiction56120`)
correspond au dossier `GB-EAW` (`packs56121.dossier_du_code`).

Toute pièce JSON commence par le même en-tête : `"schema": 1`, `"piece"` (« pack », « metier », « playbook », « profil », « cadrage »),
`"code"` (nom du dossier) et `"version"` (entier croissant). Fichiers en UTF-8, fins de ligne LF.

## 3. Schémas (validation stricte)

Le chargeur (`agent/packs56121.py`) refuse toute clé inconnue, tout type inattendu et toute taille hors bornes (texte ≤ 4 000 caractères,
liste ≤ 200 éléments, 8 niveaux d'imbrication, fichier ≤ 256 Kio, trame ≤ 64 Kio). Les nombres décimaux s'écrivent en chaîne (`"9.975"`).
Une pièce invalide est **écartée avec un message lisible** ; les autres continuent de servir. Si `pack.json` est invalide, tout le pack
est écarté et le logiciel applique un repli prudent (fonctions françaises masquées hors droit français).

### pack.json
| Clé | Contenu |
|---|---|
| `libelles` | `fr` obligatoire ; `en`, `de`, `es` |
| `langue` | langue d'usage (`de`, `es`, `en`, `fr`) |
| `niveau` | `modules` (modules métier vérifiés : FR, CA-QC) ou `cadrage` (assistance générale, aucun module vérifié) |
| `relecture` | `{"statut": "non relu"}` par défaut ; `{"statut": "relu", "par": "…", "le": "AAAA-MM-JJ", "pieces": [...]}` seulement avec un relecteur réel |
| `empreintes` | `{"metier.json": "sha256:…", …}` pour chaque pièce présente (sauf `pack.json` et `pack.sig`) |
| `trames` | `{"trames/x.txt": {"titre", "langue", "nature", "statut_relecture"}}` ; nature : `acte_juridique`, `acte_procedure`, `consultation`, `correspondance`, `note_interne` |
| `renvois_trames` | identifiants des trames de la bibliothèque reprises par renvoi (jamais recopiées) |
| `code_interne` | facultatif : code du droit s'il diffère du dossier (`UK-EAW` pour `GB-EAW`) |

### metier.json
| Clé | Contenu |
|---|---|
| `feries` | `regles` : `{"type": "fixe", "mois", "jour"}`, `{"type": "paques", "decalage"}` (jours après Pâques), `{"type": "rang", "mois", "jour_semaine" (0 = lundi), "rang" (1 à 4, -1 = dernier)}` ; `report` : `aucun`, `us_federal` (samedi → vendredi, dimanche → lundi), `jour_ouvre_suivant` (week-end → prochain jour de semaine libre), `lundi_si_dimanche_selon_communaute` (à vérifier) ; `source` obligatoire dès qu'une règle est donnée. FR et CA-QC : `renvoi` vers `deadlines450.holidays` ou `delais_qc56120.feries` |
| `taxes` | `taux_standard` (chaîne, vide si non vérifié), `nom`, `source` obligatoire pour un taux |
| `facture` | `monnaie`, `mentions` (seulement après relecture, statut `relu`), `reference_controle` (texte officiel), `statut` |
| `registres` | liens guidés : `nom`, `url`, `objet`, `source` |
| `monnaie` | `code` ISO 4217, `symbole`, `source` |
| `delais_procedure` | `regles` vides et `statut` « à fournir par un relecteur du pays » ; un délai exige `source` et `relu_par` |
| `fonctions` | `masquees` et `montrees` : identifiants de « Toutes les fonctions » ou fonctions logiques (`packs56121.LOGIQUES`). Une fonction propre au droit français ne peut être montrée hors du droit français |
| `renvois` | FR et CA-QC : modules existants (`module`, `fonction`, `libelle`) au lieu de recopier leurs données |
| `a_fournir` | ce qu'un relecteur du pays doit encore apporter |

### playbook.json
`langue`, `statut_relecture`, `regles` (`cle`, `titre`, `position`, `acceptable`, `repli`, `motif`, `risque` : `faible`, `moyen`, `eleve`),
ou `renvoi` vers le playbook par défaut (`playbook_defaut56121.json`…).

### trames/*.txt
Format de la bibliothèque des modèles : première ligne `# Titre`, articles `## …`, variables `{{nom}}`, clauses `[[si cle]]` … `[[sinon]]` …
`[[fin]]`. Aucun gabarit exécutable (`{% %}`, `<script>`, `${…}`, expression dans `{{ }}`) : la trame est refusée.

## 4. Empreintes et signature

Après toute modification : `python scripts/banc-packs.py --empreintes` (inscrit les empreintes SHA-256 dans chaque `pack.json`), puis
`python scripts/banc-packs.py`. Une pièce dont l'empreinte diffère est écartée. Un `pack.sig` (signature SSHSIG de `pack.json`, espace de
noms `axiorhub-release`) est vérifié avec la clé des versions ; une signature fausse écarte tout le pack.

## 5. Distribution : catalogue signé, accord de l'administrateur

Un pack nouveau ou mis à jour se distribue en archive ZIP (pièces à la racine, `trames/` compris) signée par l'auteur des versions
(`ssh-keygen -Y sign -n axiorhub-release`), listée dans le catalogue signé `packs-catalogue.json` (`format` `axiorhub-packs-1`, `revision`,
`packs` : `code`, `version`, `fichier`, `empreinte`). L'administrateur l'importe depuis la page « Packs de droit » (fichier et signature, ou
« Chercher dans le catalogue signé ») : signature vérifiée, pack validé, import **proposé** ; rien n'est appliqué sans sa case d'accord.

## 6. Adaptation par le cabinet

Le cabinet adapte `metier.json`, `playbook.json` et les trames depuis la page « Packs de droit » ; chaque version est gardée (auteur, date,
version d'origine), comparable, et « Rétablir l'origine » reste possible. À une mise à jour du logiciel ou à un import, une pièce adaptée
n'est **jamais écrasée** : la nouvelle version d'origine est proposée (« Garder ma version » ou « Rétablir l'origine »). Le profil et le
cadrage se règlent dans Paramètres › IA › « Cadrage de l'IA (avancé) ».

## 7. Banc d'essai

`python scripts/banc-packs.py` (aucun réseau) vérifie chaque pack : validité, empreintes, fonctions françaises masquées hors FR, devise et
formats, sources officielles, délais vides hors FR et CA-QC, aucune pièce vide prétendue relue, jours fériés recalculés et comparés aux
listes publiées, renvois ; puis des dossiers fictifs par pays (DURAND, MARTIN, KERVILAC, ZORVAL). Code de retour 1 en cas d'écart ;
`--strict` compte aussi une pièce du lot CJ sans empreinte.

## 8. Relecture

Une contribution passe par : sources vérifiées et citées → banc d'essai sans écart → relecture par un avocat habilité dans le pays
(`relecture` « relu », nom, date, pièces) → signature du pack par l'auteur des versions. Tant que ce n'est pas fait, le pack reste « non relu »
et l'écran le dit.

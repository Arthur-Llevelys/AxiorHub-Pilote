# Packs de droit — guide de contribution

AxiorHub Pilote décrit chaque droit par un **pack** : un dossier de fichiers JSON et texte, **sans aucun code**. Le logiciel les charge,
les valide et s'en sert pour le cadrage de l'IA, les fonctions proposées, les jours fériés, les taxes, les registres, les trames et le
playbook. Ce guide s'adresse à qui veut corriger ou compléter un pack (avocat, juriste, relecteur d'un pays).

## 1. Règle d'or : rien d'inventé

- Chaque taux, jour férié, registre ou référence est **vérifié sur une source officielle** (journal officiel, site d'un ministère, d'une
  administration fiscale, d'un registre public) et cette source est **écrite dans le fichier** (`source`, adresse `https://`).
- Ce qui n'est pas vérifié reste **vide** et figure dans `a_fournir`. Les délais de procédure d'un droit « cadrage seulement » sont vides
  et annoncés « à fournir par un relecteur du pays » ; ceux d'un droit « ouvert » renvoient au calculateur (`agent/delais132.py`,
  `agent/data/delais132/<CODE>.json` : texte lu, source officielle, date de lecture).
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

Dossiers livrés : `FR`, `CA-QC`, `US`, et les huit droits ouverts depuis la 5.6.132 : `BE`, `CH`, `DE`, `ES`, `FI`, `GB-EAW`, `CA-ON`, `CA-FED`. Le code de droit `UK-EAW` (bibliothèque des modèles, `juridiction56120`)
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
| `niveau` | `modules` (modules métier vérifiés : FR, CA-QC), `ouvert` (5.6.132 : règles tirées des textes officiels, non relues par un avocat du pays ; rien n'est bloqué, la mention « à vérifier » reste visible) ou `cadrage` (assistance générale, aucun module vérifié) |
| `relecture` | `{"statut": "non relu"}` par défaut ; `{"statut": "relu", "par": "…", "le": "AAAA-MM-JJ", "pieces": [...]}` seulement avec un relecteur réel |
| `empreintes` | `{"metier.json": "sha256:…", …}` pour chaque pièce présente (sauf `pack.json` et `pack.sig`) |
| `trames` | `{"trames/x.txt": {"titre", "langue", "nature", "statut_relecture"}}` ; nature : `acte_juridique`, `acte_procedure`, `consultation`, `correspondance`, `note_interne` |
| `renvois_trames` | identifiants des trames de la bibliothèque reprises par renvoi (jamais recopiées) |
| `code_interne` | facultatif : code du droit s'il diffère du dossier (`UK-EAW` pour `GB-EAW`) |

### metier.json
| Clé | Contenu |
|---|---|
| `feries` | `regles` : `{"type": "fixe", "mois", "jour"}`, `{"type": "paques", "decalage"}` (jours après Pâques), `{"type": "rang", "mois", "jour_semaine" (0 = lundi), "rang" (1 à 4, -1 = dernier)}`, `{"type": "a_partir_du", "mois", "jour", "jour_semaine"}` (premier jour de la semaine donné à partir de cette date : Saint-Jean et Toussaint finlandaises) ; `report` : `aucun`, `us_federal` (samedi → vendredi, dimanche → lundi), `jour_ouvre_suivant` (week-end → prochain jour de semaine libre), `lundi_si_dimanche_selon_communaute` (à vérifier) ; `source` obligatoire dès qu'une règle est donnée ; `regions` : jours propres à un Land, un canton, une communauté (`nom`, `source`, `regles`, `note`). FR et CA-QC : `renvoi` vers `deadlines450.holidays` ou `delais_qc56120.feries` |
| `taxes` | `taux_standard` (chaîne, vide si non vérifié), `nom`, `source` obligatoire pour un taux ; `taux_reduits` : `taux`, `objet`, `source` |
| `facture` | `monnaie`, `mentions` (lues dans le texte officiel ; la relecture est une mention, pas une condition), `reference_controle` (texte officiel, obligatoire avec des mentions), `statut` |
| `registres` | liens guidés : `nom`, `url`, `objet`, `source` |
| `monnaie` | `code` ISO 4217, `symbole`, `source` |
| `delais_procedure` | `regles` vides et `statut` « à fournir par un relecteur du pays », ou `statut` « renvoi » (calculateur 5.6.132) ; un délai exige toujours sa `source` officielle ; le `relecteur` est facultatif et, sans lui, la règle est affichée « à vérifier » |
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

**Préparer une publication (5.6.122, lot CJ2).** Le dossier de distribution contient `packs-catalogue.json` et les archives
`axiorhub-<CODE>-v<N>.zip` qu'il liste. Dans l'ordre :

1. `python scripts/banc-packs.py --distribution <dossier>` (aucun réseau, rien n'est écrit) : catalogue au bon format, chaque archive
   présente avec l'empreinte du catalogue, lisible, pack valide et complet, code et version conformes au catalogue et au registre de
   routage (`agent/data/routage56122.json` : empreintes de `pack.json` et de l'archive), aucune archive hors catalogue, aucune donnée
   personnelle ni terme de la liste personnelle `.privacy-denylist` ; les signatures `.sig` présentes sont vérifiées.
2. Relecture du pack par un avocat habilité dans le pays concerné (§ 8) et accord de l'auteur des versions.
3. `powershell -ExecutionPolicy Bypass -File scripts\signer-packs.ps1 -Dossier <dossier>`, lancé par l'auteur des versions lui-même :
   le script refait le contrôle du point 1 (le moindre écart arrête tout, rien n'est signé), signe chaque archive puis le catalogue
   (`ssh-keygen -Y sign -n axiorhub-release`, clé restée sur le poste) et vérifie aussitôt chaque signature.
4. Publication à la main, après accord : version d'étiquette `packs-de-droit` du dépôt ; déposer d'abord les archives et leurs
   signatures, puis seulement le catalogue et sa signature (un cabinet ne voit jamais un catalogue qui renvoie à une archive absente).
   Augmenter `revision` du catalogue à chaque publication (un catalogue plus ancien est refusé par les cabinets) ; ne jamais modifier un
   fichier après sa signature.

Packs intégrés au logiciel depuis la 5.6.134 : FR, CA-QC et US en v2 ; DE, ES et GB-EAW en v4 ; FI, BE, CH, CA-ON et CA-FED en v3 (empreintes
conformes au registre de routage). Ils restent « non relus » tant que la relecture du § 8 n'est pas faite, et l'écran le dit. Les onze autres
(provinces et territoires du Canada hors Québec et Ontario) ne sont distribués que par le catalogue signé, une fois publiés. Les archives du
catalogue antérieures à la 5.6.134 pour BE, CH, CA-ON, CA-FED, DE, ES, GB-EAW et FI sont à refaire et à signer de nouveau avant publication.

**Trames de préparation (5.6.134).** Les huit packs hors France, Québec et États-Unis contiennent sept trames `trames/preparer-*.txt` (divorce,
pension, protection des majeurs, succession, exécution mobilière, exécution immobilière, pénal), dans la langue du pays. Elles rangent les faits et
les pièces ; elles ne citent aucun article de loi. Les règles, délais, taxes, jours fériés et trames d'avant n'ont pas changé.

## 5 bis. Les sept cartes « Produire » par droit (5.6.134)

Divorce, pension alimentaire, protection d'un majeur, succession, saisie de meubles, saisie immobilière et affaire pénale : une carte par sujet dans
`agent/produire56120.py`, avec le même identifiant dans tous les pays. À l'ouverture, `agent/cartes134.py` prend la trame du droit du dossier.

- `cartes134_textes.py` : questions, rubriques, pièces à réunir et points à vérifier, par langue (français, anglais, allemand, espagnol, finnois).
- `cartes134_droits.py` : par carte et par droit, la règle citée dans le document, son adresse officielle, ce qui reste à vérifier et les délais.
  Une référence n'y entre que si elle a été lue à la source ou figure déjà dans le dépôt ; sinon elle porte « [à vérifier] » et reste à l'écran.
- Les délais ne sont jamais recopiés : `delais` contient des renvois (`BE/appel`, `CPC:…`, `LIM:…`, `QC:…`) vers les modules de délais. Un renvoi
  vers une règle qui n'existe plus n'affiche rien. Sans délai enregistré, la carte le dit.
- Une carte sans contenu pour un droit est refusée avec une explication (droit fédéral canadien pour la protection d'un majeur et la succession ;
  États-Unis, dont le pénal a son propre atelier dans l'onglet Procès ; autres provinces). Le droit français ne remplace jamais un autre droit.
- Le document est propre : aucune note interne. Un crochet resté à compléter est signalé à l'écran et le document n'est pas dit prêt.

## 6. Adaptation par le cabinet

Le cabinet adapte `metier.json`, `playbook.json` et les trames depuis la page « Packs de droit » ; chaque version est gardée (auteur, date,
version d'origine), comparable, et « Rétablir l'origine » reste possible. À une mise à jour du logiciel ou à un import, une pièce adaptée
n'est **jamais écrasée** : la nouvelle version d'origine est proposée (« Garder ma version » ou « Rétablir l'origine »). Le profil et le
cadrage se règlent dans Paramètres › IA › « Cadrage de l'IA (avancé) ».

## 7. Banc d'essai

`python scripts/banc-packs.py` (aucun réseau) vérifie chaque pack : validité, empreintes, fonctions françaises masquées hors FR, devise et
formats, sources officielles, délais vides (ou renvoi au calculateur) hors FR et CA-QC, aucune pièce vide prétendue relue, jours fériés recalculés et comparés aux
listes publiées, renvois ; puis des dossiers fictifs par pays (DURAND, MARTIN, KERVILAC, ZORVAL). Code de retour 1 en cas d'écart ;
`--strict` compte aussi une pièce du lot CJ sans empreinte.

## 8. Relecture

Une contribution passe par : sources vérifiées et citées → banc d'essai sans écart → relecture par un avocat habilité dans le pays
(`relecture` « relu », nom, date, pièces) → signature du pack par l'auteur des versions. Tant que ce n'est pas fait, le pack reste « non relu »
et l'écran le dit.

## 9. Recette de référence : assignation en référé-expertise (5.6.122, lot CJ4)

Demande type : « Rédige une assignation en référé-expertise devant le président du tribunal judiciaire », dans un dossier de droit français.
Ce que le logiciel garantit (essais : `tests/test_v56122_recette_expertise.py`) :

- **Ressources** : compétence `ax-fr-expertise`, trame `pack:FR:expertise` et fiche `FR/expertise`, et rien d'autre. Une demande écrite
  « en anglais » ne change pas le droit. Tribunal de commerce, juridiction non précisée, fond déjà engagé ou dossier d'un autre droit :
  la question est posée, aucun projet n'est rédigé.
- **Textes à la date utile** (`agent/textes_dates56122.py`) : articles 145, 56, 238 et 472 du code de procédure civile, dans leur version
  à la date prévue de délivrance (aujourd'hui par défaut ; « délivrance prévue le AAAA-MM-JJ » dans la demande pour une autre date).
  Deux bascules : article 145 au 1er septembre 2025 (choix de la juridiction, immeuble), articles 56 et 472 au 1er octobre 2026 (renvoi
  au troisième alinéa de l'article 472). Versions relevées sur Légifrance le 2026-12-14 : **à relire par le cabinet**. Le contrôle en ligne
  passe par OpenLegi seulement s'il est déclaré qualifié ; sinon, la liste demande une vérification manuelle sur Légifrance.
- **Sorties** : projet interne à relire (jamais un courriel), mission technique sans appréciation juridique, bordereau, et une liste
  **unique** des points à vérifier (fond, compétence, mentions, comparution, représentation, audience, signification, placement,
  consignation, dépens). Rien n'est signifié, réservé, déposé ni transmis. Une assignation reçue s'analyse avec la trame `received`.

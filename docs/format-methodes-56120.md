# Méthodes du cabinet et paquets de parcours — formats `axiorhub-methodes-1` et `axiorhub-parcours-1`

AxiorHub Pilote 5.6.120 (lots PV3 et PV6). Ce document décrit deux formats de fichiers **ouverts** : ils se lisent avec un éditeur de texte,
un tableur ou un traitement de texte, sans AxiorHub et sans aucun fournisseur d’IA. Code : `agent/methodes56120.py`.

- `axiorhub-methodes-1` : les **méthodes du cabinet** (Paramètres › Confort et maintenance › « Méthodes du cabinet » › « Exporter mes méthodes »),
  pour les retrouver sur une autre installation (« Importer des méthodes (aperçu) »).
- `axiorhub-parcours-1` : un **paquet de parcours** partageable (« Exporter un parcours ») : un modèle de mission et ce qu’il faut pour le juger
  (conditions, sources, relecture, licence). Il s’importe en **quarantaine** (« Importer un paquet (quarantaine) ») et n’est activé qu’après la
  relecture d’un avocat du cabinet. Aucun téléversement : le fichier reste local ; sa publication éventuelle est une décision du cabinet.

Les deux formats portent un numéro de **schéma** (`schema`, entier, actuellement `1`). Une archive d’un schéma plus récent que celui de
l’installation est refusée (« mettez à jour avant de l’importer ») ; un schéma plus ancien reste lisible.

## 1. Règles communes

- Archive **ZIP** (compression « deflate » ou aucune), noms de fichiers en ASCII (`A-Z a-z 0-9 _ . -`, séparateur `/`, six niveaux au plus),
  aucun chemin absolu ni `..`, aucun lien symbolique, aucun fichier chiffré, aucun doublon (casse ignorée).
- `MANIFEST.json` : même forme que le manifeste de l’export intégral (`export5688`) :

  ```json
  {"format": "axiorhub-methodes-1", "schema": 1, "cree": "2026-12-09T10:00:00+00:00", "version": "5.6.120",
   "description": "…", "fichiers": [{"chemin": "trames/index.json", "taille": 412, "sha256": "…", "domaine": "trames"}]}
  ```

  Chaque fichier de l’archive (sauf `MANIFEST.json` et, pour un paquet, `SIGNATURE.json`) y figure avec sa taille et son empreinte SHA-256 ;
  un fichier en trop, manquant, de taille ou d’empreinte différente fait refuser l’archive.
- Textes en UTF-8 ; JSON strict (pas de `NaN`), imbrication bornée (40 niveaux).
- **Confidentialité** : aucun secret (mots de passe, jetons, clés, contenu du coffre : clés de nature secrète retirées, valeurs reconnaissables
  remplacées par `[secret retiré]`, mêmes règles que `export5688`) ; **aucune donnée de dossier** : rien de ce qui est rangé par dossier n’est
  lu, et un élément dont le texte mentionne un dossier, un client, un alias, une référence ou une partie connue de l’installation est écarté
  (le manifeste n’en donne que le nombre, par rubrique, sans le nom).
- À l’import, **aucun code n’est exécuté**, aucun script n’est admis (fichiers `.py`, `.js`, `.html`… refusés ; textes contenant `<script`,
  `javascript:`… refusés), **aucune adresse n’est appelée** : une adresse web n’est admise que dans les rubriques de sources, comme texte.
- Plafonds : méthodes 20 Mo (archive), 60 Mo décompressés, 2 000 fichiers ; paquet 1 Mo, 4 Mo décompressés, 64 fichiers. Un fichier de plus
  d’un mégaoctet compressé plus de cent fois est refusé (archive piégée).

## 2. `axiorhub-methodes-1`

```
LISEZMOI.txt                      description lisible du contenu
MANIFEST.json                     format, schéma, rubriques (nombre d’éléments, éléments écartés), fichiers et empreintes
<rubrique>/index.json             une entrée par élément : {"cle", "libelle", "empreinte", "fichiers": […], …métadonnées}
modeles_mission/<id>.json         déclaration « axiorhub-modele-mission-1 » (questionnaire compris), statut « experimental »
trames/<nom>-<empreinte>.json     trame : {"format": "axiorhub-trame-1", "id", "fournie_par_axiorhub", "titre", "langue", "droit",
                                  "categorie", "texte", "type_acte", "etat", "valide_par", "valide_le", "reexamen_le", "sources",
                                  "questionnaire"}   (questionnaire « axiorhub-questionnaire-1 » écrit par le cabinet, sinon null)
trames/<nom>-<empreinte>.txt      copie lisible du texte de la trame
modeles_word/<nom>-<empreinte>.docx   modèle Word à zones balisées (fiche dans index.json : type d’acte, droit, juridiction, variante, état)
positions/<perimetre>.json        {"format": "axiorhub-positions-1", "domaine", "juridiction", "cote", "titre", "modele_ref", "etat",
                                  "version", "regles": [{"cle", "clause_type", "position", "acceptable", "repli", "motif", "risque", "seuil"}]}
consignes/index.json, .csv        règles métier de portée « cabinet » ou « type de dossier » : scope, scope_value, purpose, rule_type,
                                  instruction, status (active ou paused)
corrections/index.json, .csv      règles de style retenues (« Mon style ») : owner, category, before, after, instruction
competences/<nom>.zip             paquet de compétence (SKILL.md, fiches, manifest.json, empreintes.json), sans script
bareme/reglages.json              réglages d’honoraires du cabinet (taux, économie du cabinet, taux par type, provision)
bareme/bibliotheque.json          bibliothèque des diligences importée (format Honorium), s’il y en a une
```

Les **questionnaires** voyagent avec ce qui les porte (modèle de mission, trame). Les **clés de rapprochement** (`cle`) : identifiant du
modèle ; identifiant de la trame fournie, ou `cab:<titre normalisé>` pour une trame ajoutée par le cabinet ; `type|droit|juridiction|variante|nom`
d’un modèle Word ; `domaine|juridiction|côté` d’un playbook ; contenu même (empreinte) pour une consigne ou une règle de style ; nom normalisé
d’une compétence ; `reglages` et `bibliotheque` pour le barème. L’**empreinte** est recalculée à l’import depuis le contenu (jamais lue
de l’index).

### Import : aperçu, puis décisions

1. Contrôle de l’archive (§ 1), puis de chaque élément (modèle : `valider_modele`, actions et calculs du registre seulement ; modèle Word :
   inspection du paquet DOCX ; compétence : inventaire sans script ; questionnaire : `valider_schema`).
2. **Aperçu** enregistré, rien n’est écrit : chaque élément est **Nouveau**, **Identique**, **Différent** (conflit) ou **Refusé** (motif).
3. Décisions (défaut entre crochets) : nouveau → [importer] / ne pas importer ; différent → [garder la version de cette installation] /
   importer comme nouvelle version à relire (barème : remplacer ; modèle de mission : aussi « copie », autre identifiant) ; un modèle de même
   identifiant qu’un modèle **fourni avec AxiorHub** n’est jamais remplacé : [ne pas importer] / copie.
4. **Rien n’est écrasé** : trame → nouvelle version « brouillon » (l’actuelle reste en service, son ancienne version reste dans le registre),
   modèle Word → brouillon à valider, playbook → brouillon à publier, compétence → nouvelle compétence désactivée « à relire », modèle de mission
   → nouvelle ligne au statut **« expérimental »** (jamais « qualifié » par un import), consigne et règle de style → ajoutées dans leur état
   (active ou en pause), barème remplacé seulement sur décision (ancienne valeur gardée au journal `methodes56120_journal` ; bibliothèque
   précédente copiée en `bibliotheque.avant-<date>.json`).

## 3. `axiorhub-parcours-1`

```
PARCOURS.json            description du paquet (schéma fermé ci-dessous)
modeles/<id>.json        déclaration(s) « axiorhub-modele-mission-1 » (dix au plus), statut « experimental » imposé
LISEZMOI.txt             description lisible
MANIFEST.json            empreintes
SIGNATURE.json           facultatif : signature Ed25519 de l’auteur sur les octets de MANIFEST.json
```

`PARCOURS.json` (toute autre clé est refusée) :

| Clé | Contenu |
|---|---|
| `format`, `schema` | `axiorhub-parcours-1`, `1` |
| `id`, `version` | identifiant (`[a-z][a-z0-9_]{1,39}`), version entière ≥ 1 |
| `titre`, `resume` | textes |
| `droit`, `langue` | `FR` ou `QC` ; `fr`, `en`, `de`, `es` |
| `licence` | `CC-BY-4.0`, `CC-BY-SA-4.0`, `CC0-1.0`, `AGPL-3.0-or-later` ou `cabinet` (usage interne) |
| `auteur` | `{"nom", "organisation", "empreinte_cle"}` |
| `relecteurs` | `[{"nom", "qualite", "date"}]` |
| `date_relecture` | date de relecture des sources, `AAAA-MM-JJ` (requise) |
| `sources` | `[{"titre", "reference", "consultee_le"}]` (une adresse web n’y est qu’un texte, jamais appelée) |
| `conditions_utilisation` | texte (requis) |
| `limites_connues`, `exemples_fictifs`, `contributeurs` | listes de textes |
| `controles_automatiques` | codes des contrôles de fin du moteur (`livrables_indispensables`, `aucun_envoi`…) |
| `resultats_tests` | `[{"modele_ia", "resultat", "date"}]` |
| `modeles` | chemins `modeles/<id>.json` (au moins un) |
| `cree` | date de création |

`SIGNATURE.json` : `{"format": "axiorhub-signature-1", "algorithme": "ed25519", "cle_publique": "<base64>", "empreinte_cle": "xxxx xxxx …",
"signature": "<base64>"}`. L’empreinte de la clé est `SHA-256("axiorhub-parcours-56120 auteur" ‖ clé publique)`, 32 chiffres hexadécimaux
groupés par quatre. La clé privée de l’auteur est dans le coffre de son installation (`vault/methodes56120/auteur.secret`) et ne sort jamais.
Une signature fausse fait refuser le paquet ; sans signature, l’écran montre l’empreinte du manifeste à comparer avec celle que l’auteur
publie.

### Quarantaine et relecture

Le paquet contrôlé est rangé en **quarantaine** : ses modèles ne sont proposés nulle part. Un avocat du cabinet (droit « Valider un modèle »)
le relit : fiche (auteur, licence, relecteurs, date de relecture, signature, empreinte, conditions, limites, sources), étapes et actions de
chaque modèle ; il coche « J’ai relu ce parcours sur ses sources » puis « Relire et activer ». Les contrôles sont refaits, puis chaque modèle
entre au registre au statut **« expérimental »** (imposé, même si l’auteur l’a déclaré « qualifié »), proposé dans Produire › Missions guidées
et la fiche du dossier. Un modèle dont l’identifiant est celui d’un modèle fourni ou d’un autre paquet est enregistré comme **copie**
(`<id>_c1`…). Une version supérieure du même paquet ajoute une nouvelle version du modèle (l’ancienne ligne reste). « Retirer ce parcours »
le retire du catalogue (les missions déjà lancées restent dans leur dossier).

## 4. Tables

`methodes56120_modeles` (modèles de mission du cabinet, exportée), `methodes56120_journal` (décisions et effets, exportée),
`methodes56120_imports` (aperçus et quarantaines, exclue de l’export intégral : états transitoires). Archives reçues en attente de décision :
`<état>/methodes56120/<id>.zip`, retirées après « Appliquer », « Abandonner » ou « Refuser ce paquet » ; celle d’un paquet relu et activé est
gardée (preuve de ce qui a été relu). Un paquet refusé au contrôle n’est jamais gardé (seuls le motif et l’empreinte sont notés).

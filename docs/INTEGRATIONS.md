# Intégrations (5.6.129, lot IN)

AxiorHub s'intègre à l'existant du cabinet sans rien imposer :

- **IN1** : export et import des dossiers, contacts, temps et factures, pour un passage depuis ou vers un logiciel de gestion de cabinet
  (Secib, gamme Septeo, Jurisoft, ou un autre) ;
- **IN2** : IA juridiques déjà utilisées par le cabinet (Ordalie, Haiku, Lexis+ AI, Legora, GenIA-L, Hector), activées **service par
  service**, après lecture du résumé de leurs conditions d'utilisation (décision D3 de l'avocat, 22 décembre 2026).

Écran : Paramètres › Intégrations (lecture : administrateur et avocat ; gestes : administrateur). Module : `agent/integrations56129.py`.

## IN1 — Export et import

### Ce que publient les éditeurs (recherche du 22 décembre 2026, sources publiques des éditeurs seulement)

| Logiciel | Confirmé sur une source de l'éditeur | Reste [à vérifier] |
|---|---|---|
| Secib (Secib néo, Secib Air) — Septeo Solutions Avocats | marque de Septeo Solutions Avocats (secib.septeo.com) ; export des données financières annoncé sans format ; « API Secib Connect » sur devis, aucun catalogue d'API public (page Secib +) ; connecteur Power Platform « SECIB (Preview) » en lecture (learn.microsoft.com/en-us/connectors/secib) ; connecteur MCP « MCP Septeo Legal » en lecture seule, qui n'est pas un outil d'export (septeo.legal/fr-fr/mcp/documentation) ; Factur-X pour la facture électronique | format d'import ou d'export des dossiers, contacts, temps et factures (fichier, colonnes, séparateur, encodage) |
| Septeo, gamme avocats (Adapps, Septeo Legal) | gamme portée par Septeo Solutions Avocats ; export complet annoncé pour Adapps sans format ; même connecteur MCP Septeo Legal | portail développeurs public ; assistant de reprise de données |
| Jurisoft | Jurisoft Applications édite des sites et services en ligne pour avocats ; aucun logiciel de gestion de cabinet sur son site (jurisoft.fr) | produit exact visé par le cabinet ; formats ; API |

Aucun éditeur ne publie de format de reprise. AxiorHub **n'invente aucun format propre à un éditeur** : l'export suit le CSV générique
ci-dessous, à adapter au modèle d'import que l'éditeur remettra au cabinet. Le connecteur MCP Septeo Legal permettrait une lecture (pas un
export) : son branchement passerait par la fiche des sources MCP (`sources5632.PROVIDERS`, connexion OAuth de `oauth_mcp5697`) ; les
champs renvoyés par ses outils ne sont pas publiés [à vérifier] et rien n'est branché dans cette version.

### Format CSV générique

- encodage : UTF-8 avec BOM (s'ouvre tel quel dans Excel) ; à l'import, UTF-8 avec ou sans BOM, ou Windows-1252 pour un fichier déposé ;
- séparateur : point-virgule à l'export ; à l'import, point-virgule, virgule ou tabulation (détecté sur la ligne d'en-tête) ;
- fin de ligne : CRLF ; guillemets doubles seulement si nécessaire ;
- dates : AAAA-MM-JJ (JJ/MM/AAAA accepté à l'import) ;
- montants : euros, virgule décimale, sans symbole (`1234,56`) ; à l'import, `1 234,56 €` ou `1234.56` sont aussi lus ;
- protection : une cellule de texte qui commence par `=`, `+`, `-` ou `@` est précédée d'une apostrophe.

Colonnes, dans cet ordre :

- `dossiers.csv` : `reference`, `intitule`, `client`, `nature` (conseil, contentieux, a_qualifier), `statut`, `responsable`,
  `juridiction`, `rg`, `ouvert_le` ;
- `contacts.csv` : `type` (personne ou societe), `categorie`, `nom`, `prenom`, `societe`, `fonction`, `courriel`, `telephone`,
  `adresse`, `siren`, `barreau`, `notes` ;
- `temps.csv` : `dossier`, `date`, `minutes`, `taux_horaire_ht`, `montant_ht` (recalculé à l'import), `libelle`, `personne`, `origine` ;
- `factures.csv` : `dossier`, `numero`, `date`, `montant_ht`, `montant_ttc` (informatif), `etat` (informatif), `origine` (informative).

À l'import, des noms de colonnes courants sont reconnus (« Nom », « E-mail », « Durée » en heures `1:30` ou `1,5`, « Intervenant »…) ;
les colonnes non reconnues sont listées et ignorées. Colonnes obligatoires : dossiers `reference` et `intitule` ; contacts `nom` ;
temps `dossier`, `date` et une durée ; factures `dossier`, `numero`, `date`, `montant_ht`.

### Export

Administrateur seulement : un domaine (CSV) ou tout (ZIP : quatre CSV, `LISEZMOI.txt` qui décrit le format et rappelle les constats,
`MANIFEST.json` avec la taille et l'empreinte SHA-256 de chaque fichier). Les dossiers réservés sont exclus, ainsi que leurs temps et
factures et les contacts reliés à un dossier masqué ou réservé. Chaque export est journalisé sans contenu (domaine, nombre de lignes).
Les données sont lues dans les tables existantes : registre des dossiers (`load_matters`, `dossiers5697`), contacts (`contacts5636`),
temps validés (`time500_entries`), factures enregistrées (`fees500_invoices`) et émises (`b53_documents`, factures et avoirs numérotés).

### Import

Jamais de migration imposée : l'import est un geste de l'administrateur, en deux temps.

1. **Aperçu** (aucune écriture de données) : lignes à ajouter, doublons (déjà présents, ou répétés dans le fichier), conflits (même
   référence, même adresse électronique ou même numéro de facture avec un contenu différent), lignes refusées et leur motif.
2. **Import** : seulement par la personne qui a vu l'aperçu, sur un aperçu identique (empreinte) vu depuis moins de 30 minutes. Seules les
   lignes nouvelles sont écrites ; **un doublon ou un conflit n'est jamais écrit, rien n'est fusionné, remplacé ni supprimé**. Chaque ligne
   passe par la fonction d'écriture existante et ses contrôles : `dossiers5697.creer` (provenance « connecteur »), `crm5636.save`
   (source `import_<logiciel>`), `time500.add_manual`, `time500.add_invoice` (origine `import_<logiciel>`). Un temps ou une facture dont
   le dossier est inconnu, masqué ou réservé est refusé : importer d'abord les dossiers.

Taille : 250 000 caractères par envoi depuis la page (la requête est bornée) ; au-delà, déposer le fichier (`.csv` ou `.txt`, 20 Mo au
plus, 5 000 lignes au plus) dans le dossier `imports56129` de l'état et indiquer son nom.

## IN2 — IA juridiques du cabinet

Ordre de préférence : connecteur officiel (API ou MCP) ; à défaut, navigateur supervisé (`navigateur5673`, vue en direct
`vue_directe56124`) où **l'avocat se connecte lui-même**. Règles constantes :

- activation **service par service** par l'administrateur, après lecture du résumé des conditions d'utilisation et case « J'ai lu »
  cochée ; l'accord enregistre la date, l'auteur et l'empreinte du résumé lu : si le résumé change, l'accord tombe ;
- conditions introuvables ou illisibles : « non activable — conditions d'utilisation à lire [à vérifier] » ;
- conditions qui excluent l'accès par un logiciel tiers ou une IA : navigateur supervisé non activable ;
- jamais de mot de passe ni de code saisi par AxiorHub, jamais de contournement de CAPTCHA, aucune connexion automatique ;
- requête toujours pseudonymisée (`pseudo540`), dossier réservé jamais transmis ; arrêt d'urgence du cabinet (`pilotage56124`) relu
  avant chaque préparation (illisible : considéré comme enclenché) ;
- réponse rapportée dans le dossier comme note « à relire » (`notes56113`), noms rétablis à partir de la table de la préparation.

Depuis la 5.6.130, Haiku et Hector AI ont leur séance (`agent/seances56130.py`, routes `m56130/seances/`, carte de la page Navigateur
supervisé) : demande gardée et montrée mot pour mot, « Autoriser cet envoi », conversation vide ouverte par l'avocat, envoi unique, réponse
relue avant rangement. La demande n'est écrite que sur une page `https` du domaine du service. Un champ ou un bouton non reconnu rend la main
à l'avocat. Essais sur un site simulé (`tests/faux_ia_juridique56130.py`) ; pages réelles jamais vérifiées.

Résumés rédigés le 22 décembre 2026 à partir des pages officielles (paraphrase ; la page officielle fait foi ; ce n'est pas un avis
juridique) :

| Service | Connecteur officiel | Conditions lues | État dans AxiorHub |
|---|---|---|---|
| Ordalie (Ordalie SAS) | pas d'API ni de MCP publics pour l'assistant (le MCP officiel ne couvre que Folio) | ordalie.com/fr/legal/cgu (22/10/2026) : muettes sur l'usage par un logiciel tiers | activable après accord ; parcours existant `ordalie56113` |
| Haiku (CLERK SAS) | aucun trouvé [à vérifier] | haiku.fr/cgu (non datées) : contournement, extraction et saturation par scripts interdits ; muettes sur un logiciel tiers | activable après accord |
| Lexis+ AI (LexisNexis France) | API « Protégé » documentée pour les États-Unis ; France [à vérifier] | lexisnexis.com/fr-fr/cgu/lexis-plus : usage avec une solution d'IA générative interdit (art. II.2) | non activable |
| Legora (Legora AB) | API publique documentée et MCP « Ask Legora » | conditions UE (mai 2026) : extraction automatisée interdite sauf moyens fournis par Legora | navigateur non activable ; connecteur officiel à brancher [à vérifier] |
| GenIA-L (Lefebvre Dalloz) | aucun trouvé [à vérifier] | conditions de mars 2026 : robots et intégration dans un système d'IA interdits | non activable |
| Hector AI (HECTOR.LEGAL SAS) | aucun trouvé [à vérifier] | hector.legal/cgu.html (22/10/2026) : muettes sur les robots et un logiciel tiers | activable après accord |

Points restés ouverts [à vérifier] : API publique de l'assistant Ordalie ; API ou MCP de Haiku, GenIA-L et Hector ; disponibilité en
France de l'API Protégé ; contenu de la page MCP de Legora (réservée aux clients) ; localisation des données de Haiku ; statut « projet »
du PDF GenIA-L de mars 2026 ; CGV de Lexis+.

## Routes (`m56129/integrations/`)

| Méthode | Route | Rôles | Effet |
|---|---|---|---|
| GET | `etat` | administrateur, avocat | registre, format, colonnes, état des services |
| GET | `export?logiciel=&domaine=` | administrateur | CSV d'un domaine ou ZIP (`domaine=tout`) |
| GET | `modele?domaine=` | administrateur | CSV vide (en-tête) |
| POST | `apercu`, `importer` | administrateur | aperçu puis import (`logiciel`, `domaine`, `contenu` ou `fichier`) |
| POST | `accord`, `retrait` | administrateur | accord (`service`, `empreinte`, `lu`) ou retrait |
| POST | `preparer`, `rapporter` | administrateur, avocat | préparation pseudonymisée ; réponse rangée dans le dossier |

Journal : `integrations56129_journal` (date, personne, action, service ou logiciel, nombres et empreintes, jamais de contenu) ; accords :
`integrations56129_accords`. Les deux tables sont déclarées pour l'export de réversibilité (`EXPORT`).

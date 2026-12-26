# Maturité des fonctions

AxiorHub Pilote reste une **VERSION EXPERIMENTALE** dans son ensemble : cette mention globale est gardée (décision D5 de l’avocat, 22
décembre 2026). Ce document ne la remplace pas ; il **ajoute** la maturité de chaque fonction, telle que le logiciel la tient et
l’affiche lui-même (Paramètres › Démarrer › Fonctions du cabinet, et badge dans le panneau « Toutes les fonctions »).

## D’où vient ce classement

- **Registre du logiciel** : `agent/socle56122.py`, ensembles `STABLE` et `EXPERIMENTAL` ; une fonction qui n’y figure pas est « à
  l’essai ». Liste des fonctions : `agent/fonctions5631.py` (103 fonctions). Le test `tests/test_v56122_socle.py` contrôle ce registre,
  et le test du banc (`tests/test_v56129_banc.py`) vérifie que les tableaux ci-dessous lui correspondent exactement : une fonction
  reclassée dans le code fait échouer ce test tant que ce document n’est pas mis à jour.
- **Rien n’est annoncé « stable » sans preuve** : pour chaque fonction stable, la colonne « Preuve dans les tests » indique combien de
  fichiers de test de `tests/` citent sa page, avec deux exemples. Les parcours navigateur (`docs/PARCOURS-NAVIGATEUR.md`, parcours
  P02g) ouvrent en outre chaque page du menu dans un vrai navigateur. Ce relevé prouve que la page est exercée par les tests ; il ne
  prouve pas que chaque cas d’usage du cabinet l’est.
- **Aucune statistique d’usage** : le logiciel n’envoie aucune donnée d’utilisation (pas de télémétrie). Aucun chiffre d’adoption,
  aucune note ni aucun avis n’est donc publié ici.

## Ce que veut dire chaque niveau

| Niveau | Sens (texte affiché par le logiciel) |
|---|---|
| Stable | utilisée chaque jour au cabinet, comportement établi |
| À l’essai | utilisable, à vérifier sur vos cas ; signalez ce qui cloche |
| Expérimental | premier jet : à essayer sur des données fictives, jamais seule source |

« Socle » indique une fonction affichée par défaut pour un cabinet neuf ; les autres s’activent dans Paramètres. Être dans le socle ne
dit rien de la maturité : plusieurs fonctions du socle sont à l’essai ou expérimentales.

**Délais** (Échéances, Prescription et forclusion) : le logiciel n’est jamais la seule source de vos délais ; exportez-les dans votre
agenda et gardez un double contrôle.

## Stable (27)

| Fonction | Identifiant | Page | Socle | Preuve dans les tests |
|---|---|---|---|---|
| Aujourd’hui | `aujourdhui` | `/aujourdhui` | oui | 71 fichier(s) de test citent la page, dont `test_contre5655.py`, `test_d5651.py` |
| Dossiers | `dossiers` | `/dossiers` | oui | 37 fichier(s) de test citent la page, dont `test_correctifs_56100.py`, `test_desk.py` |
| Courriels | `courriels` | `/courriels` | oui | 37 fichier(s) de test citent la page, dont `test_correctifs_56100.py`, `test_v362.py` |
| À relire | `a_relire` | `/a-relire` | oui | 7 fichier(s) de test citent la page, dont `test_v460.py`, `test_v561.py` |
| Agenda et tâches | `planning` | `/planning` | oui | 17 fichier(s) de test citent la page, dont `test_v211.py`, `test_v300_local.py` |
| Tâches | `taches` | `/planning?vue=taches` | oui | 17 fichier(s) de test citent la page, dont `test_v211.py`, `test_v300_local.py` |
| Mes tâches | `mes_taches` | `/mes-taches` | oui | 1 fichier(s) de test citent la page, dont `test_v5688_agenda.py` |
| Produire | `production` | `/production` | oui | 16 fichier(s) de test citent la page, dont `test_v390.py`, `test_v391.py` |
| Documents | `documents` | `/documents` | oui | 15 fichier(s) de test citent la page, dont `test_contre5652.py`, `test_contre5655.py` |
| Échéances | `echeances` | `/echeances` | oui | 5 fichier(s) de test citent la page, dont `test_v450_web.py`, `test_v501.py` |
| Recherche dans le cabinet | `recherche` | `/recherche` | oui | 5 fichier(s) de test citent la page, dont `test_v490.py`, `test_v520.py` |
| Contacts | `contacts` | `/contacts` | oui | 1 fichier(s) de test citent la page, dont `test_v320.py` |
| Documents du cabinet | `modeles_word` | `/modeles-word` | oui | 2 fichier(s) de test citent la page, dont `test_v330.py`, `test_v5632.py` |
| Projets en attente | `projets` | `/projets` | oui | 4 fichier(s) de test citent la page, dont `test_v230.py`, `test_v381.py` |
| Documents préparés | `livrables` | `/livrables` | oui | 12 fichier(s) de test citent la page, dont `test_v56100_dossiers.py`, `test_v56102_messagerie_ia.py` |
| Paramètres | `parametres` | `/parametres` | oui | 72 fichier(s) de test citent la page, dont `test_document_agents568.py`, `test_v320.py` |
| Guide d’installation | `guide_installation` | `/guide-installation` | oui | 4 fichier(s) de test citent la page, dont `test_v5631.py`, `test_v5632.py` |
| Guide d’utilisation | `guide_utilisation` | `/guide-utilisation` | oui | 3 fichier(s) de test citent la page, dont `test_v56101_familles.py`, `test_v56109_integration_i2.py` |
| Mise en service | `mise_en_service` | `/mise-en-service` | oui | 3 fichier(s) de test citent la page, dont `test_v5613.py`, `test_v5621.py` |
| État du logiciel et aide | `diagnostic` | `/diagnostic` | oui | 5 fichier(s) de test citent la page, dont `test_v520.py`, `test_v520_docs.py` |
| État du système | `etat_systeme` | `/etat-systeme` | oui | 2 fichier(s) de test citent la page, dont `test_v393.py`, `test_v56114_interface.py` |
| Mon compte | `mon_compte` | `/mon-compte` | oui | 6 fichier(s) de test citent la page, dont `test_v56100_reactivite.py`, `test_v56101_chrono.py` |
| Journal d’audit | `journal_audit` | `/parametres/journal-audit` | oui | 3 fichier(s) de test citent la page, dont `test_v56102_journal.py`, `test_v56107_hote.py` |
| Administration | `administration` | `/administration` | oui | 5 fichier(s) de test citent la page, dont `test_v151.py`, `test_v320.py` |
| À propos | `a_propos` | `/a-propos` | oui | 3 fichier(s) de test citent la page, dont `test_v560.py`, `test_v56122_socle.py` |
| Sécurité du serveur | `securite_serveur` | `/securite-serveur` | oui | 3 fichier(s) de test citent la page, dont `test_v56101_familles.py`, `test_v56101_securite.py` |
| Explorateur de fichiers | `fichiers` | `/fichiers` | oui | 3 fichier(s) de test citent la page, dont `test_v56103_fichiers.py`, `test_v56107_demo.py` |

## À l’essai (52)

| Fonction | Identifiant | Page | Socle | Remarque |
|---|---|---|---|---|
| Audiences | `audience` | `/audiences` | non |  |
| Suivi des audiences | `audiences_suivi` | `/audiences?onglet=suivi` | non |  |
| Préparer une plaidoirie | `audiences_word` | `/audiences?onglet=preparer` | non |  |
| Missions complexes | `missions_complexes` | `/missions-complexes` | non |  |
| Pièces et bordereaux | `pieces` | `/pieces` | non |  |
| Contentieux | `contentieux` | `/contentieux` | non |  |
| Données des pièces | `pieces_donnees` | `/pieces-donnees` | non |  |
| Outils IA | `outils_ia` | `/outils-ia` | non |  |
| Corporate | `corporate` | `/corporate` | non |  |
| Cessions de fonds et de bail | `cessions` | `/cessions` | non |  |
| Formulaires officiels | `formulaires` | `/formulaires` | non |  |
| Profils procéduraux | `profils` | `/profils` | non |  |
| Stratégie | `strategie` | `/strategy` | non |  |
| Parcours guidés | `playbooks` | `/playbooks` | non |  |
| Recherche juridique | `recherche_juridique` | `/recherche-juridique` | oui |  |
| Vérifier | `verification` | `/verification` | oui |  |
| Sources juridiques | `sources` | `/sources` | non |  |
| Veille juridique | `veille` | `/veille` | non |  |
| Marques, dessins et modèles, brevets | `propriete_industrielle` | `/propriete-industrielle` | non |  |
| Recherches ouvertes | `recherches_ouvertes` | `/recherches-ouvertes` | non |  |
| Alertes du cabinet | `surveillance` | `/surveillance` | non |  |
| Engagements et suites | `engagements` | `/engagements` | non |  |
| Contacts & CRM | `contacts_crm` | `/contacts-crm` | non |  |
| Associations proposées | `associations` | `/associations` | non |  |
| Missions | `missions` | `/missions` | oui |  |
| Assistant | `assistant` | `/assistant` | oui |  |
| Gestion du cabinet | `cabinet` | `/cabinet` | non |  |
| Honoraires et facturation | `facturation` | `/facturation` | non |  |
| Temps et honoraires | `honoraires` | `/honoraires` | non |  |
| Relances d’impayés | `relances` | `/relances` | non |  |
| Rendez-vous | `rendez_vous` | `/rendez-vous` | oui |  |
| Conflits d’intérêts | `conflits` | `/conflits` | non |  |
| Prescription et forclusion | `prescriptions` | `/prescriptions` | oui | Le logiciel n’est jamais la seule source de vos délais : exportez-les dans votre agenda et gardez un double contrôle. |
| Pilotage mensuel | `pilotage_mensuel` | `/pilotage-mensuel` | non |  |
| Assistance métier | `assistance_metier` | `/assistance-metier` | non |  |
| Modèles d’actes | `modeles_actes` | `/modeles` | oui |  |
| Mon style | `mon_style` | `/mon-style` | non |  |
| Style et apprentissage | `progres` | `/progres` | non |  |
| Règles et autonomie | `regles` | `/regles` | non |  |
| Savoir-faire du cabinet | `savoir_faire` | `/savoir-faire` | non |  |
| Compétences de l’IA | `competences` | `/competences` | non |  |
| Préparation proactive | `preparation` | `/preparation-proactive` | non |  |
| Mémoire | `memoire` | `/memoire` | non |  |
| Préréglages du cabinet | `prereglages` | `/prereglages` | oui |  |
| Ce que le logiciel a retenu de vous | `ce_que_je_retiens` | `/ce-que-je-retiens` | oui |  |
| Sécurité de l’IA | `securite_ia` | `/securite-ia` | non |  |
| Traçabilité | `tracabilite` | `/tracabilite` | non |  |
| Ce que l’IA peut voir | `vue_ia` | `/parametres/ia-visible` | oui |  |
| Données et budget de l’IA | `gouvernance_ia` | `/parametres/gouvernance` | non |  |
| Qualité | `qualite` | `/qualite` | non |  |
| Tableau de bord détaillé | `tableau_de_bord` | `/accueil` | non |  |
| Masquer une pièce | `masquer_piece` | `/masquer-piece` | non |  |

## Expérimental (24)

| Fonction | Identifiant | Page | Socle | Remarque |
|---|---|---|---|---|
| Talk | `talk` | `/talk` | non |  |
| Studio de production | `studio` | `/studio` | non |  |
| Signature électronique | `signature_electronique` | `/signature-electronique` | oui |  |
| Accueil administratif | `accueil_administratif` | `/accueil-administratif` | oui |  |
| Initiatives | `initiatives` | `/initiatives` | non |  |
| Orchestrateur et avis | `orchestrateur` | `/orchestrateur-avis` | oui |  |
| Agents et outils de l’IA | `agents_ia` | `/agents-ia` | oui |  |
| Contribution au chiffre d’affaires | `contribution` | `/contribution` | non |  |
| Complément Word | `complement_word` | `/complement-word` | oui |  |
| Agents et règles | `agents` | `/parametres/agents` | oui |  |
| Résultats des agents | `agents_documents` | `/agents-documents` | oui |  |
| Autonomie de l’agent | `autonomie` | `/autonomie` | non |  |
| Apprentissage métier | `apprentissage` | `/apprentissage` | non |  |
| Accès mobile (smartphone) | `mobile` | `/mobile` | oui |  |
| Navigateur supervisé | `navigateur` | `/navigateur` | oui |  |
| Connecteurs MCP | `mcp` | `/mcp` | oui |  |
| Mes connecteurs | `mes_connecteurs` | `/mes-connecteurs` | oui |  |
| Routage hybride | `routage` | `/routage-hybride` | oui |  |
| Banc juridique | `evaluations` | `/evaluations` | non |  |
| Banc d’essai et état des fonctions | `banc_essai` | `/banc-essai` | non |  |
| Écosystème | `ecosysteme` | `/ecosysteme` | non |  |
| Téléphonie par IA (Bland) | `telephonie_bland` | `/accueil-administratif?vue=bland` | non |  |
| Réunions | `reunions` | `/reunions` | oui |  |
| Traduction en direct (essai) | `traduction_directe` | `/traduction-directe` | non |  |

## Fonctions à qualifier en conditions réelles

Ces fonctions sont livrées mais n’ont pas été essayées sur une vraie installation de cabinet (registre
`agent/qualification_reelle56127.py`, Paramètres › Démarrer › Maturité des fonctions). L’état « qualifiée » est enregistré dans chaque
installation, par l’administrateur, avec la date et ce qui a été réellement essayé ; ce document ne peut donc pas l’annoncer.

| Fonction | Identifiant | Ce qui reste à essayer |
|---|---|---|
| Panneau ONLYOFFICE | `onlyoffice` | Ouvrir, modifier et enregistrer un document du cabinet dans le panneau, avec le serveur ONLYOFFICE du cabinet. |
| Euro-Office | `euro_office` | Même essai que ONLYOFFICE avec Euro-Office, sur le serveur du cabinet. |
| Mode Bunker avec la copie des codes (LEGI) | `bunker_legi` | Télécharger la vraie copie LEGI, couper Internet, retrouver un article et sa version en vigueur. |
| Pilotage de l’ordinateur sous Ubuntu | `pilotage_ubuntu` | Tâche simple pilotée sur un poste Ubuntu du cabinet, arrêt d’urgence compris. |
| Pilotage de l’ordinateur sous macOS | `pilotage_macos` | Même essai sur un Mac (autorisations d’accessibilité et d’enregistrement d’écran). |
| PolyTalk (traduction en direct) | `polytalk` | Lanceur installé sur le serveur, une conversation réelle traduite dans les deux sens. |
| Speakr (Réunions) | `speakr` | Lanceur installé sur le serveur, une réunion enregistrée puis transcrite et résumée. |
| Adaptateur vocal Fonoster | `fonoster` | Appel réel sur la ligne SIP du cabinet : décroché, message, raccroché, journal. |
| Conduite des dossiers (impayé commercial) | `conduite` | Un vrai impayé suivi de l’ouverture à la clôture, chaque projet relu et chaque montant confirmé par l’avocat. |
| PostgreSQL pour la conduite | `postgresql` | Passage de la base intégrée à PostgreSQL sur le serveur du cabinet, travail pendant quelques jours, puis essai du retour. |
| ExApp Nextcloud | `exapp` | Installation réelle par HaRP, migration depuis une installation serveur, puis décision sur la mention « version de développement ». |

## Rédaction par l’IA locale

La qualité de rédaction des modèles locaux est mesurée à part, sur des cas fictifs publics : voir [BANC-PUBLIC.md](BANC-PUBLIC.md). Tant
qu’aucune mesure n’y est publiée, aucune qualité de rédaction n’est annoncée.

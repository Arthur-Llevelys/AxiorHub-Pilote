# Recette — messagerie multicomptes (5.6.129, lot B)

Matrice du dossier technique (§ 11.2) et où chaque point est éprouvé. Tous les essais automatiques utilisent des données fictives
(domaines `.test`), un faux serveur IMAP, un faux SMTP et un faux ManageSieve ; OpenPGP utilise le vrai GnuPG du poste (sauté s'il est
absent). Aucun réseau extérieur.

| ID | Scénario | Résultat attendu | Essais automatiques |
|----|----------|------------------|---------------------|
| B1 | 3 comptes, mêmes UID, panne isolée | Isolation ; les autres comptes restent actifs | `test_v56129_comptes` (relève), `test_v56129_interface` (boîte unifiée), `test_v56129_recette.test_B1_…` (parcours) |
| B2 | Répondre, alias, signature, CC/CCI | Bonne identité, aucune fuite de la copie cachée | `test_v56129_envoi`, `test_v56129_interface.Identite`, `test_v56129_recette.test_B2_…` |
| B3 | 4 combinaisons plein écran, rechargement | Comportement indépendant, brouillon intact | `test_v56129_comptes.Preferences`, `test_v56129_recette.test_B3_…`, `tests/messagerie56129.cjs` (ouverture selon le réglage) |
| B4 | Sieve existant, conflit, retour arrière | Script préservé ou restauré | `test_v56127_sieve`, `test_v56129_etape5.SieveParCompte`, `test_v56129_recette.test_B4_…` |
| B5 | TLS invalide, clé PGP ou S/MIME absente | Blocage sans repli en clair | `test_v56127_smime`, `test_v56129_etape5.OpenPGP*`, `test_v56129_recette.test_B5_…` |
| B6 | Pause IA, ChatGPT seul, compte exclu | Aucun appel interdit | `test_v5629` (pause), `test_v56129_etape5.IAParCompte`, `test_v56129_recette.test_B6_…` |
| B7 | Résultat SMTP ambigu, APPEND en échec | Pas de double envoi | `test_v56129_envoi` (B7), `test_v56129_recette.test_B7_…` |
| M1 | Migration répétée et restauration | Aucune perte ni duplication | `test_v56129_comptes.Migration`, `test_v56129_recette.test_M1_…` |

Les points A1 à A4 de la même matrice relèvent de la configuration intelligente (lot A de la 5.6.128 et lot A2 de la 5.6.129) :
`test_v56128_configuration`, `test_v56129_a2_configuration`.

## Contrôles à faire à l'écran (poste réel, avec un compte de test)

À faire par l'avocat ou l'administrateur sur un compte de messagerie d'essai, jamais sur la boîte de production :

1. Paramètres › Messagerie › Comptes : ajouter un compte d'essai, le tester, ajouter puis confirmer un alias.
2. Courriels : le sélecteur « Comptes » apparaît à gauche ; « Tous les comptes » affiche le badge de chaque compte ; décocher un compte le
   retire de la liste ; un seul compte coché affiche ses dossiers.
3. Ouvrir un courriel reçu sur le compte d'essai, « Répondre » : l'adresse d'envoi est celle qui a reçu ; envoyer à une adresse d'essai ;
   vérifier qu'il part du serveur du compte et arrive dans SES Envoyés.
4. Réglages « Ouvrir les nouveaux messages en plein écran » et « … les réponses … » : vérifier les quatre combinaisons ; « Échap » ou
   « Quitter le plein écran » ne perd rien du brouillon.
5. Clavier seul (Tab, Maj+Tab, Entrée, Échap) : sélecteur des comptes, choix de l'adresse d'envoi, plein écran.
6. Lecteur d'écran : le compte affiché est annoncé (« Compte affiché : … ») ; chaque ligne de la boîte unifiée annonce son compte.
7. Écran 1920 × 1080 et fenêtre réduite : le sélecteur reste lisible, les badges ne débordent pas.
8. Désactiver l'IA du compte d'essai : « Répondre avec l'IA » refuse clairement ; la boîte du compte reste lisible.
9. Si GnuPG est installé : importer la clé publique d'un correspondant d'essai, valider son empreinte, envoyer chiffré ; sans clé, vérifier
   que rien ne part.

Fonctions qui refusent encore clairement un courriel d'un compte ajouté (elles restent réservées au compte du cabinet) : résumé et
outils du lecteur, relance « si pas de réponse », classement dans un dossier depuis le lecteur.

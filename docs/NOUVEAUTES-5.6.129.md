# Nouveautés de la 5.6.129

Objectif de la version : plusieurs comptes de messagerie dans une seule boîte, un poste relié aux autres en un geste, un serveur réduit à
l'essentiel, et des preuves publiques de ce que fait AxiorHub. Le détail est dans `CHANGELOG.md`. Rien n'est jamais envoyé, déposé, signé
ni payé sans vous, sauf le message d'absence et les publications que vous avez validées une à une pour une heure choisie.

## Messagerie multicomptes

- **Plusieurs comptes** (Paramètres › Messagerie › Comptes) : le compte du cabinet garde exactement son identifiant (migration avec essai
  à blanc, copie de sécurité et retour arrière) ; chaque compte ajouté a son serveur, ses dossiers et sa relève ; une panne d'un compte
  ne prive jamais des autres.
- **Boîte de réception unifiée** : tous les comptes, certains ou un seul ; badge du compte sur chaque ligne ; compte affiché rappelé
  au-dessus de la liste.
- **Répondre depuis le compte qui a reçu** : serveur d'envoi, adresse et dossier Envoyés de ce compte ; plusieurs adresses du compte ont
  reçu le message : vous choisissez celle qui répond ; aucune fuite de la copie cachée ; jamais de second envoi après un résultat incertain.
- **Alias** ajoutés et confirmés depuis l'écran (administrateur) ; rien ne part sous une adresse non confirmée.
- **Plein écran** des nouveaux messages et des réponses, chacun selon votre réglage.
- **Règles du serveur par compte** (Sieve) : conditions multiples, taille, drapeaux, ordre des règles ; aperçu des changements avant
  écriture ; votre script existant est toujours conservé, et remis s'il n'a pas été gardé.
- **Chiffrement OpenPGP** par GnuPG (en plus de S/MIME) : clés validées par leur empreinte ; clé absente, expirée ou révoquée : rien ne
  part, jamais en clair à la place.
- **IA par compte** : désactivée pour un compte, aucune analyse ni réponse préparée ; permise, la réponse préparée par l'IA fonctionne
  aussi depuis un compte ajouté.

## Installation

- **Postes reliés en un geste** : code court (ou lien et QR) sur le poste principal, saisi sur l'autre ; mots de vérification lus à voix
  haute des deux côtés ; Tailscale guidé, sans jamais ouvrir de port sur Internet. La version poste n'est plus présentée comme un essai.
- **Serveur minimal** (`deploy/minimal56129`) : AxiorHub seul avec HTTPS automatique et sauvegarde de nuit ; Nextcloud et OnlyOffice en
  options ; une commande avec contrôle préalable (nom de domaine, ports, mémoire) et réparations proposées.
- **Configuration intelligente** complétée : ordres professionnels du Canada hors Québec, identifiants canadiens, papier du cabinet
  (logo et signature), barème relevé dans vos devis et conventions.

## Confiance et preuves

- **Déontologie et sécurité** (Paramètres) : secret professionnel, conservation, sous-traitance et IA pour la France, l'Allemagne,
  l'Espagne, le Canada et l'Angleterre et le pays de Galles, avec le texte applicable et ce qu'AxiorHub fait ; contrat de sous-traitance
  (article 28 du RGPD) et sa variante allemande ; avis anonymes avec accord exprès.
- **Pages publiques** : `docs/SECURITE.md` (menaces, ce qui sort du poste, signatures, contrôles), `docs/CAHIER-AUDIT.md` (audit
  indépendant), `docs/BANC-PUBLIC.md` (rédaction de l'IA locale mesurée sur des cas fictifs), `docs/MATURITE.md` (fonction par fonction).
- **README** recentré sur les postes ; la mention « VERSION EXPERIMENTALE » reste.

## Avec vos outils

- **Logiciels de gestion** (Secib, Septeo, Jurisoft) : export CSV documenté, import en deux temps (aperçu, puis seules les lignes
  nouvelles) ; rien n'est remplacé ni supprimé.
- **IA juridiques du cabinet** : activées service par service, après lecture du résumé de leurs conditions d'utilisation ; requête
  pseudonymisée ; réponse rangée « à relire ».
- **Réseaux du cabinet** (LinkedIn, Google Business Profile, Facebook) : publications proposées depuis la veille, contrôle déontologique
  qui avertit, publication à l'heure choisie seulement après votre validation une à une ; avis et messages rattachés à vos contacts sur
  votre geste.
- **Fonctions peu utilisées ou fragiles** : liste proposée dans Paramètres › Démarrer ; rien n'est retiré sans vous.

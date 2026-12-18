# Nouveautés de la 5.6.124

Version de stabilisation, puis de nouvelles fonctions : elle corrige d'abord les treize points de l'audit technique de la 5.6.123 (décision
de l'avocat du 17 décembre 2026), puis ajoute les fonctions décidées pour cette version (décision du 18 décembre : « Inclure le § B »). Elle applique aussi un principe : l'IA externe et les recherches juridiques ne sont jamais empêchées ; elles
sont annoncées, pseudonymisées et, selon le niveau de confidentialité, confirmées d'un clic. Le détail est dans `CHANGELOG.md`. Les exemples
sont fictifs (dossier `DOS-001`, client `DURAND`, adversaire `MARTIN`, sociétés `KERVILAC` et `ZORVAL`).

## Agendas CalDAV : vos identifiants restent où vous les avez mis

- **Un seul mot de passe par compte** : les agendas d'un compte CalDAV utilisent le mot de passe du compte, sans en garder de copie. Un
  nouveau mot de passe vaut aussitôt pour tous les agendas du compte, sans les recréer.
- **Déconnecter supprime tout** : le mot de passe du compte et toute copie laissée par la 5.6.123 sont retirés du coffre ; un agenda
  déconnecté ne se réactive pas sans nouveau mot de passe. Les agendas d'une autre personne ne sont jamais touchés.
- **Aucun identifiant vers un autre serveur** : une redirection n'est suivie que vers la même adresse (même serveur, même port). Seule
  exception, celle d'iCloud vers ses serveurs d'agendas. Un serveur voisin du même domaine (`a.github.io` et `b.github.io`) est refusé.
- **Agendas en lecture seule** : un agenda partagé en lecture, ou dont le serveur ne dit pas les droits, est affiché sans proposer de
  création ni de glisser-déplacer ; AxiorHub refuse toute écriture.
- **Agenda supprimé chez le fournisseur** : il est désactivé, après une actualisation réussie seulement (une panne passagère ne désactive rien).

## Aujourd'hui s'affiche vite

- **Plusieurs secondes gagnées à chaque affichage** : le bloc « Prochaines diligences d'exécution » relisait, pour chaque dossier, le
  texte complet de tous ses documents. Il lit désormais une fois les dates et noms de tout le cabinet, puis le texte des seuls actes
  récents non encore suivis, et retient le résultat. Sur un cabinet d'essai de 400 dossiers et 20 000 documents : 24 s avant, 0,34 s après.
- **« Affichage complet » et « Essentiel » sans attente** : la page change aussitôt ; votre choix est enregistré en arrière-plan.

## Nouvelle carte « Contrat de travail » (Produire › Contrats)

- Contrat à durée indéterminée ou déterminée, saisonnier, d'apprentissage, avenant, lettre ou promesse d'embauche, en Word à valider.
- Formulaire guidé : nature du document, statut (cadre, agent de maîtrise, technicien, employé, ouvrier), temps plein ou partiel,
  convention collective, poste et fonctions, rémunération, période d'essai, confidentialité simple ou renforcée.
- Clauses au choix : non-concurrence (avec contrepartie financière), non-sollicitation, confidentialité, secret professionnel renforcé,
  données personnelles (RGPD), télétravail, usage des outils d'IA, matériel, complémentaire santé et prévoyance, primes et part variable,
  mobilité, déplacements, forfait en jours, temps partiel, inventions et œuvres.
- Les références du Code du travail citées ont été vérifiées sur Légifrance ; ce qui reste à décider ou à contrôler est marqué
  « [À COMPLÉTER] » ou « [À VÉRIFIER] », et « Vérifier avant remise » le signale. Droit français ; la variante québécoise viendra ensuite.

## Corrections signalées par l'avocat

- **Import d'un modèle de courrier Word** (« Import refusé : rendu_word_indisponible ») : LibreOffice est lancé avec un environnement propre
  (sans les réglages du programme AxiorHub, qui pouvaient le faire échouer sous Windows), sans fenêtre, et garde son profil d'une conversion
  à l'autre : la première prend quelques secondes, les suivantes environ une seconde. En cas d'échec, la raison est écrite au journal et le
  message affiché est lisible.
- **Agenda Nextcloud pas à jour** : un seul événement illisible (fuseau horaire d'Outlook, rappel sans durée, fin absente, répétition non
  développée) faisait échouer toute la relecture, et l'ancienne copie restait affichée. Désormais les fuseaux d'Outlook sont reconnus, un
  rappel sans durée s'affiche, et un événement vraiment illisible est mis de côté et signalé par son titre et son motif ; les autres
  s'affichent à jour. Les contrôles de conflit avant une création de rendez-vous restent stricts.
- **Unsloth introuvable dans Paramètres** : nouvelle carte « IA locale : Ollama ou Unsloth Studio », en tête de Paramètres › Intelligence
  artificielle (visible en « Essentiel ») : moteur en service, boutons qui ouvrent directement la bonne section, étapes pour passer d'Ollama
  à Unsloth Studio. La recherche dans Paramètres trouve « unsloth » et « ollama ».
- **Droit canadien hors Québec** : les packs publiés au catalogue signé (fédéral et provinces) apparaissent dans « Packs de droit » avec
  « disponible au catalogue » et un bouton « Télécharger », au lieu d'être invisibles tant qu'ils n'étaient pas installés.

## Voix

- **Choisir la voix de l'assistant** : Paramètres › Voix › « Voix naturelle de l'assistant » propose les voix installées (par exemple
  Pierre). La voix choisie remplace Brindille pour l'assistant, dans sa langue. Avant, une voix installée n'était utilisée que si le type
  de voix (homme ou femme) le demandait : sélectionner Pierre ne changeait rien.
- **« Écouter » une voix naturelle** : le résultat (ou la raison d'un échec) s'affiche à côté du bouton, et non plus sous le tableau.
- **Ma voix (Chatterbox)** : un serveur Chatterbox peut répondre sans avoir chargé son modèle de voix (cause connue : une bibliothèque
  récente que son filigrane ne sait plus utiliser) ; il refusait alors les voix en français avec un message trompeur. Désormais :
  « Vérifier le serveur » et l'envoi le disent clairement ; l'encadré « Installer Chatterbox sur ce poste » propose « Réparer »
  (administrateur), qui corrige la bibliothèque et redémarre le serveur ; une nouvelle installation n'a plus ce défaut.

## Version québécoise

- **Montants en dollars** (« 12 000 $ », « 1 200 CAD », « US$ 5,000.00 », « 800 dollars canadiens ») pseudonymisés avant une IA externe
  ou une recherche juridique, comme les montants en euros, puis rétablis dans la réponse.
- **Tribunaux québécois** reconnus dans les pièces : Cour supérieure, Cour du Québec (avec la chambre), Cour d'appel du Québec, Tribunal
  administratif du logement, du travail, du Québec, Tribunal des droits de la personne, avec les 36 districts judiciaires (« Cour
  supérieure (chambre civile), district de Montréal »). Un district inconnu est laissé à confirmer.
- **Numéros de dossier québécois** (`500-17-123456-241`) relevés comme numéro de l'instance et masqués avant une IA externe.
- **Registres** : en plus du Registraire des entreprises (REQ) et de Corporations Canada, la fiche du dossier propose le **RDPRM**
  (hypothèques mobilières, réserves de propriété) et le **Registre foncier du Québec** (numéro de lot gratuit, index des immeubles) :
  liens officiels, marche à suivre, puis saisie de ce que l'avocat a constaté. Rien n'est consulté ni copié automatiquement (services
  payants, avec compte, sans API publique).
- **Dépôt au greffe** : le circuit du dossier (Lexius ou Greffe numérique judiciaire du Québec) propose désormais « Ouvrir le portail ».
  Le dépôt reste fait par l'avocat lui-même.
- Sigles québécois (TAL, RLRQ, CNESST, TPS, TVQ…) jamais pris pour des noms. La TPS et la TVQ restent calculées par la facturation
  (depuis la 5.6.120), selon le lieu de fourniture.

## IA externe et recherches juridiques : informer et pseudonymiser, jamais empêcher

- **En mode local strict**, l'IA locale reste la règle, mais vous pouvez choisir une IA externe dans la roue crantée. Un avertissement le
  rappelle ; les noms, les **montants**, les IBAN et les numéros partent pseudonymisés et les montants sont rétablis dans la réponse. Une
  demande générale part sans clic ; au-delà, AxiorHub vous demande de confirmer (« Confier quand même »). Le routage automatique, le modèle
  fixé par l'administrateur, un dossier confidentiel et une correspondance entre avocats restent en local.
- **Recherches juridiques (MCP et recherche avant réponse)** : la requête est pseudonymisée — noms (connus ou non), montants, IBAN, dates
  précises — puis envoyée, avec la mention de ce qui a été masqué. Les références juridiques restent (articles, pourvois, dates des lois et
  des décisions). Une recherche n'est plus refusée parce que la requête n'était pas « générique ».
- **Mode « ChatGPT uniquement »** : un modèle local fixé par l'administrateur pour une fonction reste utilisé, mais c'est désormais dit en
  clair dans Paramètres › Intelligence artificielle (bandeau des exceptions et mention sur la ligne).

## Productions juridiques plus sûres

- **Juridictions au nom composé** : « Bourg-en-Bresse », « Aix-en-Provence », « Saint-Étienne », « La Roche-sur-Yon » sont reconnues en
  entier, sous leur nom officiel. Un nom composé inconnu est marqué « à confirmer », jamais tronqué.
- **Une instance à la fois** : la juridiction et le numéro RG ne sont retenus ensemble que s'ils sont lus dans la même pièce. Si le dossier
  contient plusieurs instances (première instance, appel, référé…), AxiorHub vous montre les candidats et leurs pièces au lieu de les mélanger.
- **Acte simple ou question de fond** : une demande qui conteste, invoque une prescription, une nullité, une responsabilité… ne prend
  jamais le parcours court des actes simples ; une cession (parts, actions, fonds, garantie d'actif et de passif, pacte d'associés, fusion,
  augmentation de capital) n'est jamais un « acte simple de société ».
- **Champs à compléter** : « [À COMPLÉTER : numéro RG] », « [À VÉRIFIER : …] », « [TBD] », « [XXX] »… sont reconnus partout de la même
  façon. Un brouillon s'enregistre, mais « Vérifier avant remise » demande votre décision expresse avant qu'un livrable incomplet ne parte.

## Pauses de l'IA

- Un travail suspendu reste suspendu tant qu'**une** pause le concerne encore (pause de l'IA, pause de son dossier, plage programmée) :
  lever la pause de l'IA ne relance plus un travail dont le dossier est en pause. Un travail annulé n'est jamais relancé.

## « Quelle IA a travaillé ? » et « Relancer avec une autre IA »

- Sous chaque résultat (réponse de l'assistant, document, brouillon, mission complexe et chacune de ses étapes), un bloc visible sans les détails techniques dit le modèle réellement
  utilisé à chaque étape, local ou externe, le mode de confidentialité, si la pseudonymisation a été appliquée, l'effort et la raison du
  choix (automatique, fixé par l'administrateur, choisi par vous).
- « Relancer avec une autre IA » propose les IA réellement connectées et permises pour ce dossier (dossier confidentiel ou local strict :
  mêmes règles qu'à l'envoi) et, quand l'IA le gère, un niveau d'effort (moyen ou élevé). La relance repart de la même consigne et des
  mêmes pièces dans une nouvelle mission ; l'ancien résultat est gardé et montré à côté pour comparer.

## Le navigateur supervisé en direct

- Page « Navigateur supervisé » : « Voir en direct » montre l'onglet que pilote l'agent, dans AxiorHub, image par image (seulement si le
  panneau est ouvert). Après « Prendre la main », vos clics, la molette et votre saisie passent dans l'image ; Copier et Coller utilisent le
  presse-papiers de ce poste. Jamais de saisie dans un champ de mot de passe ou de code : tapez-le dans la fenêtre du navigateur.

## L'assistant vous appelle

- Paramètres › Voix › « M'appeler » : appel quand une mission attend votre décision, et briefing du matin (heure, jours). Votre numéro est
  rangé au coffre, jamais réaffiché ; votre code personnel est demandé avant toute information (une messagerie n'entend qu'une phrase neutre,
  aucun nom de client n'est jamais prononcé). Au téléphone : être rappelé dans une heure, « je m'en occupe dans l'application », plus d'appel
  aujourd'hui ; jamais d'envoi, de dépôt, de paiement ni de signature. Un appel par décision, plafond par jour, heures de silence, aucun
  appel si vous êtes dans AxiorHub. La transcription est gardée, jamais l'audio.
- Les appels passent par Fonoster sur le serveur du cabinet (votre ligne SIP).

## Pilotage de l'ordinateur

- Paramètres › Voix › « Pilotage de l'ordinateur » : à autoriser pour vous (désactivé par défaut). Le panneau désigne une cible dans la
  fenêtre au premier plan, puis un geste à la fois, confirmé ; Échap ou ARRÊTER à tout moment. « Arrêt d'urgence » coupe le pilotage pour
  tout le cabinet ; seul un administrateur le lève.

## Bland par l'API classique

- Quand l'adresse MCP de Bland est bloquée par son pare-feu depuis le poste, le test de la connexion passe par l'API classique (appel, SMS,
  arrêt d'appel, liste et lecture des appels, transcription), avec les mêmes confirmations ; Paramètres › Connexions indique le transport.

## Finlex et CENDOJ

- Finlex (Finlande) : la synchronisation de la législation consolidée est écrite ; un administrateur l'active, puis la lance dans Sources
  juridiques.
- CENDOJ (Espagne) : la recherche de jurisprudence passe par les pages de recherche officielles (pistes à relire, requête pseudonymisée).
  Désactivée par défaut : à activer après un essai manuel.

## PolyTalk et Speakr par boutons

- Traduction en direct (PolyTalk) : Paramètres › IA › « Installer PolyTalk sur ce serveur » : Préparer (Docker, Compose, Ollama, disque),
  Installer (version figée, archive vérifiée par empreinte), Configurer et tester (port, modèle, phrase d'essai au micro). Sur un poste
  Windows ou macOS : Docker Desktop détecté, sinon lien d'installation.
- Réunions (Speakr) : Paramètres › Voix › « Réunions : intervenants identifiés » : Préparer, Installer (images figées par empreinte, Speakr
  sur 127.0.0.1 seulement), Configurer (résumés par l'Ollama du cabinet, clé au coffre), identification des intervenants (licence pyannote à
  accepter vous-même sur Hugging Face ; lente sans carte graphique). La page Réunions l'utilise s'il est installé : « Intervenant 1 »,
  « Intervenant 2 »… renommables ; compte rendu et rangement inchangés ; sinon la transcription locale actuelle.
- Les deux restent « Bientôt disponible » tant que l'installation n'a pas été éprouvée sur votre serveur (empreintes à relever, durée et
  espace mesurés).

## Ce qui n'a pas été essayé en conditions réelles

- Agendas CalDAV, iCloud compris : essayés contre des serveurs simulés seulement.
- IA externe en mode local strict : essayée contre un fournisseur simulé.
- Appels à l'avocat : essayés contre un pont simulé ; l'adaptateur de la session vocale de Fonoster reste à écrire avec votre ligne SIP.
- Pilotage de l'ordinateur : essais réels à faire sur Windows (UI Automation, Word, mise à l'échelle), Ubuntu et macOS.
- Vue en direct : essayée contre un navigateur simulé.
- Bland par l'API classique : à essayer avec votre clé.
- Finlex et CENDOJ : essayés contre des réponses simulées ; CENDOJ à essayer à la main avant activation.
- PolyTalk et Speakr par boutons : essayés contre Docker et des services simulés ; essai réel sur le serveur avant de les rendre disponibles.

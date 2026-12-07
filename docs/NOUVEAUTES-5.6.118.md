# Nouveautés de la 5.6.118

L'IA travaille en tâche de fond et rend un résultat complet à valider : une mission de conclusions, d'acte ou de formalité livre
l'ensemble des documents d'un coup, avec une seule carte de questions. Cette version apporte aussi les devis et factures en brouillon,
un moteur d'IA local plus rapide à côté d'Ollama, des voix d'homme et de femme en quatre langues, et toutes les corrections de l'audit
de la 5.6.117. Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client `MARTIN`, sociétés `KERVILAC`
et `ZORVAL`).

## Une mission, un résultat complet à valider

Dans l'assistant ou dans Missions, une demande comme « Réponds aux dernières conclusions de MARTIN » devient une mission qui travaille
en arrière-plan. Elle revient avec une carte **Résultat à valider** qui regroupe tout :
- conclusions en Word et en PDF rouvert et contrôlé, bordereau, pièces tamponnées, projet de message RPVA (jamais envoyé) ;
- une seule carte de questions pour ce qui manque (pièce douteuse, destinataire…), répondue en une fois ;
- « Reste à vérifier » et « Ce qui n'a pas pu être vérifié », paragraphes reliés à leurs sources ;
- **J'ai tout relu : valider l'ensemble** enregistre qui a validé et l'empreinte de l'ensemble ; rien ne part sans vous ;
- une **correction ciblée** (par exemple « Refaire le PDF ») ne refait que cette partie : le reste est conservé tel quel.

Une mission complexe peut être découpée en sous-missions (analyse de l'adversaire, de notre dossier, droit et jurisprudence,
recherches complémentaires, rédaction, relecture contradictoire), chacune avec son état et ses sources. Le même principe vaut pour un
**acte** (« Rédige les CGV de la société KERVILAC ») et pour une **formalité** (« Prépare le transfert de siège de ZORVAL ») : données
de la formalité, pièces jointes contrôlées, étape du navigateur confiée au poste ; signature, soumission et paiement restent à
l'avocat.

## Missions : accord clair et échanges visibles

- Au lancement, une phrase dit ce qui sera fait (« Je prépare les documents et les brouillons pour le dossier DOS-001 ») avec
  **Prendre en charge** ; le détail replié montre opérations, sources, sites, fichiers, budget et expiration. Pause, Arrêter et
  Reprendre agissent sur l'état réel.
- Chaque mission affiche les **échanges réellement effectués** : modèle utilisé, services contactés, coût connu ; « Détails » donne
  l'heure et l'état de chaque appel. Un refus avant envoi n'est pas compté comme un envoi.
- L'assistant choisit lui-même entre une connexion par API et le navigateur supervisé ; un refus de confidentialité n'est jamais
  contourné par le navigateur.
- Sur le serveur, une étape qui demande le navigateur est confiée à un **poste appairé** ; sans poste connecté, elle attend avec
  « Cette étape nécessite un poste connecté ».

## Devis et factures en brouillon

Demandez à l'assistant « Prépare un devis d'analyse de CGV à 800 € HT pour le prospect de ce mail » ou « Crée une facture pour la SAS
KERVILAC » :
- une fiche montre le client (dénomination, adresse, SIREN, TVA intracommunautaire, destinataire), la date et les lignes, avant toute
  écriture ; les montants HT, TVA et TTC sont calculés par AxiorHub, jamais par l'IA ;
- SIREN et numéro de TVA sont contrôlés ; un avertissement apparaît si la date précède celle de la dernière facture ;
- **Invoice Ninja** : le client est recherché puis créé s'il manque, le devis ou la facture est laissé **en brouillon**, sans doublon
  après une coupure ; l'écriture reste désactivée tant que l'administrateur ne l'a pas autorisée ;
- **Indy** : saisie guidée par défaut (la fiche est présentée dans l'ordre des écrans d'Indy, vous la recopiez et indiquez la
  référence du brouillon) ; le remplissage par le navigateur supervisé existe derrière un réglage désactivé ;
- rien n'est jamais finalisé ni envoyé ; si un PDF et un projet de courriel sont demandés, le PDF est rouvert et la pièce jointe
  contrôlée.

## Moteur d'IA local à côté d'Ollama

**Paramètres › IA** propose un moteur local compatible OpenAI : `llama-server` (llama.cpp) sur les postes, Unsloth Studio sur le
serveur, avec les modèles Qwen publiés par Unsloth (Qwen3.5-9B, et Qwen4-35B-A3B sur une machine qui a assez de mémoire).
- Sur un poste, **Installer et configurer** (administrateur) affiche d'abord ce qui sera téléchargé, la taille, l'espace disponible
  et la durée ; l'installation se fait depuis la source officielle, empreinte contrôlée, avec progression, annulation et
  « Désinstaller ». Sur le serveur Ubuntu, où AxiorHub tourne en conteneur et n'installe rien sur la machine, l'écran donne la marche
  à suivre à l'administrateur, puis l'adresse et la clé se règlent dans AxiorHub.
- Ollama reste disponible : l'administrateur choisit le moteur pour chaque rôle. Sur réglage, le moteur local peut aussi servir au
  navigateur supervisé, à l'index de recherche dans les documents et à la lecture des images.
- Recherche web et exécution de code par le moteur : un bouton **Refuser** s'affiche 3 secondes **avant** l'envoi, une fois par
  conversation. Ces outils sont coupés d'office en mode local strict, sur un dossier confidentiel et pour la correspondance entre
  avocats ; l'exécution de code est toujours coupée sur le serveur.
- **Qualification par tâche** : chaque modèle est mesuré séparément pour le classement, l'extraction, le choix d'outil et la
  rédaction, sur cinquante cas fictifs ; l'écran dit « Testé pour… » ou « À tester pour… », avec la date et le profil.

## Essayer avec un dossier fictif

Le guide de démarrage propose **Essayer avec un dossier fictif** : un espace séparé, un client fictif et cinq étapes (connexion,
document ouvert, PDF produit et rouvert, projet de courriel avec sa pièce jointe, reprise après fermeture), chacune marquée Réussi,
À configurer ou Échec, avec la preuve à ouvrir. Les données réelles du cabinet ne sont jamais touchées.

## Lecteur commun

- Une seule carte **Informations à compléter** : trois à cinq champs utiles d'abord, « Indispensable pour cette étape » ou
  « Facultatif », suggestions en boutons et champ libre ; une donnée confirmée n'est plus redemandée.
- **Alertes regroupées** : une carte par dossier et par événement ; une alerte écartée ne revient pas, sauf fait nouveau, avec la
  raison.
- **Pourquoi cette proposition ?** : la raison en une phrase, puis au plus cinq éléments déterminants et les passages sources ; aucun
  pourcentage inventé.
- Une carte porte **À actualiser** quand une source utilisée a changé ; « Pourquoi ? » dit quelles sections sont touchées, et seules
  celles-ci sont proposées à la reprise, en comparaison.

## Ne jamais perdre une rédaction

Sous chaque zone de rédaction : « Enregistrement… », « Enregistré à 14 h 32 » (seulement après la réponse du serveur) ou « Hors
connexion, copie locale conservée ». Deux onglets ne s'écrasent jamais : la différence est proposée en comparaison, et **Récupérer ma
saisie** rend le texte au retour.

## Voix

- La voix suit l'avatar et la langue : un avatar d'homme parle avec une voix d'homme, jamais avec une voix de l'autre genre.
- **Paramètres › Voix** propose huit voix naturelles (Piper), homme et femme, en français, anglais, espagnol et allemand,
  téléchargées à la demande par l'administrateur, avec leurs crédits ; chaque voix installée peut être écoutée.
- Un effet « robot » facultatif s'applique à n'importe quelle voix ; les avatars robots parlent par défaut avec une voix claire.

## Fichiers : conversions et archives ZIP

- Une archive ZIP reçue (courriel, dépôt, assistant) est contrôlée, extraite dans un nouveau dossier et ses fichiers sont lus ; ceux
  qui n'ont pas pu l'être sont listés, jamais ignorés en silence.
- **Paramètres › Conversions** installe Pandoc à la demande : l'Explorateur convertit alors Word ↔ Markdown, en plus de Word → PDF,
  toujours à côté de l'original.

## Open WebUI réglé depuis AxiorHub

**Paramètres › Open WebUI** liste les connecteurs recopiés et leur état. Les connecteurs sont tenus à jour (un connecteur retiré dans
AxiorHub est désactivé, jamais supprimé) ; ceux que le cabinet a ajoutés lui-même ne sont jamais touchés. Les connecteurs OAuth sont
à relier par chacun. Les clés des registres et des bases juridiques ne sont jamais recopiées. Si le moteur local remplace Ollama, Open
WebUI est réglé tout seul sur lui.

## Navigateur supervisé plus sûr

- Chaque requête est contrôlée avant de partir : origine exacte, adresses internes refusées ; une page qui change de site arrête la
  collecte avec Reprendre la main.
- Les connexions (mot de passe, certificat, FranceConnect+, code) se font par vous : rien n'est observé ni envoyé à l'IA pendant la
  saisie.
- Les profils de sites (Invoice Ninja, Indy, INPI, e-Barreau, Infogreffe…) sont versionnés ; aucune soumission, aucun dépôt et aucun
  paiement n'est fait par l'agent.
- Un premier démarrage manqué du navigateur est relancé une fois avant d'abandonner.

## Corrections de l'audit de la 5.6.117

Les quatorze défauts relevés (B01 à B14) sont corrigés : contrôle de la politique des données avant chaque appel à un registre,
adresse réelle de l'onglet relue avant toute collecte, contrôles et travaux écrits ensemble, connexion approuvée vérifiée avant un
appel payant, SIREN jamais tronqué, cent messages les plus récents avec « Charger les messages précédents »… Les opérations
interrompues au milieu d'un lot restent annulables et marquées « À vérifier », sans relance globale. **Diagnostic › Travaux sans
suite** (administrateur) liste les demandes restées en attente, en simulation d'abord ; rien n'est supprimé.

## Pages plus rapides

Aujourd'hui et Courriels s'affichent sans attendre la messagerie, Nextcloud ni l'IA. Les barres de Courriels sont réorganisées, et
le bandeau des routines d'Aujourd'hui est plus discret. La méthode de mesure est décrite dans `docs/MESURE-REACTIVITE-5.6.118.md`.

## Ce qui reste à essayer avec vos comptes

Invoice Ninja, Indy, le Guichet unique, `llama-server`, Unsloth et Open WebUI ont été essayés contre des services simulés : le
premier vrai essai se fera avec vos comptes et sur vos machines. Les conditions d'utilisation d'Indy restent à relire avant d'activer
le remplissage par le navigateur. Pour les formalités, seul le transfert de siège est prérempli. « Ma voix » (clonage de votre voix)
est en attente d'un moteur maintenu.

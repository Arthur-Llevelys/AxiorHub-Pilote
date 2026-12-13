# Nouveautés de la 5.6.121

Cette version vous fait confier un travail dès le premier lancement, fait suivre à l'IA le droit applicable et vos propres modèles, simplifie la page Aujourd'hui, fait rédiger les réponses en direct, propose les factures et les relances, ajoute une page
de signature électronique, fait d'AxiorHub une boîte à outils pour l'IA et apporte toutes les corrections de l'audit de la 5.6.120. Le
détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client `DURAND`, adversaire `MARTIN`, sociétés `KERVILAC`
et `ZORVAL`).

## Confiez un travail

Au premier lancement, l'écran **Confiez un travail** prépare en quelques minutes la réponse à un courriel d'un dossier fictif, avec
l'IA du poste, relue à l'écran. Ensuite, **Prendre en charge** : Préparer ma réponse, Relire ce contrat, Faire le point sur ce dossier ;
le résultat arrive à relire, avec les pièces utilisées et ce qui manque. Aujourd'hui devient le **bureau** : un champ « Confiez un
travail » et trois listes, **À décider**, **À relire**, **Terminé**. Les **préréglages métier** règlent le logiciel d'un coup ; la
messagerie n'est lue que dans le périmètre que vous choisissez. Un poste trop faible peut utiliser **l'IA du serveur du cabinet**, par
la liaison signée du poste, jamais par un service externe.

## Le logiciel apprend de vos corrections

Le logiciel ne demande que ce qui engage : les choix évidents sont faits et dits en une ligne, au plus deux gestes par travail. Quand
la même correction revient dans trois brouillons, elle devient une préférence appliquée d'office et visible dans **Ce que le logiciel
a retenu de vous**, où vous la corrigez ou la retirez ; l'administrateur peut exiger votre accord avant. Les nouveaux brouillons
s'inspirent des écrits que le cabinet a déjà validés. Tout reste sur la machine, sans entraînement d'un modèle. Une ligne discrète
d'Aujourd'hui dit de combien vos corrections ont baissé.

## L'IA suit votre droit et vos modèles

Le droit applicable se règle pour le cabinet et pour chaque dossier : France, Québec (droit québécois et canadien fédéral), et, en
« cadrage seulement », Allemagne, Espagne, Angleterre et pays de Galles, États-Unis. L'IA est cadrée selon ce droit et selon la nature
de l'acte (acte juridique, acte de procédure, consultation, correspondance, note interne) ; l'écran **Cadrage de l'IA (avancé)** montre
le texte complet et permet de l'adapter, avec essai à blanc et retour à l'origine. Vos modèles deviennent le cadre de l'IA : importez-les
par lot, validez-les un par un, et le résultat dit « Rédigé sur votre modèle … ».

Pour le Québec : préréglage dédié, premier lancement avec un dossier québécois, playbook et trames québécois, délais du C.p.c., Loi 25,
OPIC, REQ, taxes TPS et TVQ. Les **packs de droit** décrivent chaque droit sans code (jours fériés, taxes, registres, trames) ; les valeurs
étrangères sont vérifiées aux sources officielles et restent « non relues » tant qu'un avocat du pays ne les a pas relues. Pour un droit
sans module vérifié, le logiciel le dit et ne propose rien de français.

## Aujourd'hui « Essentiel »

Une phrase d'accueil écrite par le logiciel avec les vrais compteurs, puis trois cartes : **À décider**, **Ma journée**, **Prêt pour
vous**. La Situation du cabinet tient sur une ligne ; « Tout voir » déplie le reste et **Affichage complet** rend l'ancienne page (choix
mémorisé par personne). **Me résumer ma journée** lit le résumé à voix haute, sans ouvrir le micro. L'avatar respire, cligne des yeux
et suit le pointeur ; il se fige si l'onglet est caché ou si l'ordinateur demande moins d'animations.

## Courriels : la réponse s'écrit sous vos yeux

**Rédiger la réponse** (menu « Répondre ») écrit le projet mot après mot avec le modèle local, à partir d'une consigne facultative.
Arrêter, Recommencer, Plus court, Plus formel. En fin d'écriture, les créneaux proposés sont vérifiés dans vos agendas, les citations
introuvables et les adresses inconnues signalées. Rien n'est enregistré ni envoyé sans votre geste.

## Facturation proposée et relances graduées

L'onglet **Facturation** du dossier réunit les conditions de la convention, le travail fait et les ajustements. Une facture est proposée
à la remise d'un livrable et chaque mois, montants calculés par le logiciel. Le **barème des diligences** se règle dans Paramètres ›
Cabinet. Les relances suivent trois paliers (amiable, appuyée, mise en demeure) avec les mentions qui conviennent à la qualité du client,
y compris la commande publique et le Québec. Tableau de bord, relevés bancaires CSV et OFX, rapprochement que vous validez.

## Signature électronique

Une page unique : document, signataires, niveau, prestataire, suivi et preuve. **DocuSeal** s'installe par un bouton sur le serveur pour
les signatures courantes ; **horodatage qualifié** de chaque document signé ; **Yousign** et **DocuSign** pour les signatures avancées ou
qualifiées ; **acte d'avocat électronique** préparé par le navigateur supervisé, l'envoi restant votre geste ; **coffre de preuve**
exportable et vérifiable hors d'AxiorHub ; suivi des dépôts e-Barreau par les avis du RPVA.

## Agents et outils de l'IA

Les fonctions d'AxiorHub deviennent des outils pour l'assistant, les agents et les clients MCP (Claude, Open WebUI). L'IA lit et
prépare ; une action (envoyer en signature, émettre une facture, inscrire à l'agenda, envoyer un courriel) n'est qu'une **proposition**
que vous confirmez d'un clic. Pour une instruction en plusieurs étapes, le **plan** s'affiche avant toute exécution. Une galerie d'**agents
prêts à l'emploi**, et la création d'un agent en une phrase, essayé à blanc avant activation.

## Recherches et sources

- **Propriété industrielle** : marques, dessins et modèles (INPI, EUIPO) et brevets (OEB), présentés comme des pistes avec lien officiel.
- **Recherches ouvertes** : finalité obligatoire, sources officielles et libres, « Voir ce qui part », journal ; aucune base de fuites.
- **Recherche web** : SearXNG installé par boutons sur le serveur ; métarecherche intégrée sur les postes.

## Confidentialité et conformité

- **Pièces jointes** masquées avant toute IA externe (une pièce impossible à masquer est bloquée) et relevé exportable de « ce qui part ».
- **Masquer une pièce** : copie masquée relue (Word, PDF réellement caviardé), puis « Remettre les noms dans un Word ».
- **Registre RGPD** vu depuis le dossier et **demandes des personnes** suivies dans le délai d'un mois ; un effacement est décidé par
  l'administrateur seul.
- **Loi 25** : liste de contrôle d'une source publique canadienne, désactivée par défaut et présentée comme contenu éducatif.

## Cabinet et clients

- **Espace client** : accusé de réception horodaté de chaque pièce, notifications d'avancement que vous validez, questionnaire d'accueil.
- **Collaboration** : verrou de coédition visible, circuit de validation par type d'acte (rien ne part au client sans la dernière
  validation), page **Répartition et charge**.
- **Docassemble** : réglage retrouvable et installation facultative par boutons sur le serveur.
- **Open WebUI 0.14.0** : essayée sous Linux et Windows, sur le serveur comme sur les postes ; retour automatique si une mise à
  jour échoue.
- **pyHanko** sur le serveur Ubuntu, dans un environnement séparé, pour signer et horodater les PDF.

## Corrections

Toutes les corrections de l'audit de la 5.6.120 : opérations d'un confrère limitées au dossier délégué, contrôles du fidéicommis dans
la même transaction, mission jamais validée sur un brouillon invérifiable, transcription de l'espace client reprise et respectueuse de la
pause de l'IA, invitation activée une seule fois.

## À essayer avec vos comptes

DocuSeal, l'horodateur, Yousign et DocuSign aux niveaux avancé et qualifié, la plateforme de l'acte d'avocat électronique, SearXNG,
Docassemble, les offices de propriété industrielle, Open WebUI 0.14.0 et la source canadienne ont été essayés contre des services simulés.

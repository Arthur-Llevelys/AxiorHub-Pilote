# Nouveautés de la 5.6.123

Cette version corrige les défauts relevés par l'audit de la 5.6.122 et rend les missions nettement plus courtes. L'IA conteste désormais
une prémisse fragile, consulte de nouveau les bases juridiques publiques en mode local strict et répond en direct dans « Discussions IA ».
Le détail est dans `CHANGELOG.md`. Les exemples sont fictifs (dossier `DOS-001`, client `DURAND`, adversaire `MARTIN`, sociétés `KERVILAC`
et `ZORVAL`).

## Des missions plus courtes, sans questions inutiles

Les actes simples ont leur propre parcours en six étapes : lecture des pièces, cadrage d'après elles, rédaction, contrôle. En procédure :
désistement et acceptation de désistement, constitution, protestations et réserves, homologation d'un protocole, retrait du rôle, renvoi,
jonction, reprise d'instance, bordereau. En droit des sociétés : convocation à l'assemblée, feuille de présence, extrait de procès-verbal,
affectation du résultat, pouvoir, procuration, formulaire de vote à distance, décision de l'associé unique.

Les conclusions passent de 28 à 20 étapes : la recherche approfondie (analyse de l'adversaire, de notre dossier, recherches
complémentaires, relecture contradictoire, note de synthèse) n'est lancée que si vous la demandez, par exemple « avec une recherche
approfondie ». Pour de premières conclusions, « Aucune : ce sont nos premières conclusions » est proposé et l'assignation adverse sert de
base.

AxiorHub ne pose plus de question avant d'avoir lu les pièces : la juridiction, le numéro RG, le demandeur et les avocats sont relevés
dans l'assignation, les conclusions ou le protocole. Ce qui reste introuvable apparaît dans l'acte en « [À COMPLÉTER] » et dans « à
vérifier ». Les questions restantes sont de vraies phrases, avec une aide.

## Contester une prémisse

Si une instruction repose sur un fait que les pièces contredisent, sur une règle inexacte ou sur une pièce qui ne prouve pas ce qu'on lui
fait dire, l'IA le dit en tête de sa réponse, avec sa source, puis traite la demande sur la base corrigée. Dans « Confiez un travail »,
AxiorHub signale aussitôt, sans IA, quelques formulations à vérifier (« seule une amende », « nulle de plein droit », « le devis prouve le
paiement », « première réclamation », « aucun risque »). Le travail n'est jamais bloqué et votre demande n'est pas réécrite.

## Mode local strict : les bases juridiques restent consultables

En mode local strict, Légifrance, JusticeLibre, GoodLegal, ArianeWeb et EUR-Lex restent interrogés, avec des requêtes génériques
seulement : un nom de partie ou une référence de dossier ne part jamais. Le modèle d'IA reste local ; registres d'entreprises et internet
restent fermés. Une case de la politique des données (cochée par défaut) permet de revenir à l'isolement complet.

## Pièces, références et ressort

Le rapprochement entre un projet et les pièces retrouve les dix liens attendus sur l'essai de quarante pièces, sans lien parasite. Une
pièce sans texte extractible (PDF image) n'est plus écartée en silence. Les références de jurisprudence collées à la suite gardent chacune
leur date et leur numéro ; deux cours d'appel ne partagent plus un même numéro de RG ; quand deux décisions restent possibles, AxiorHub
s'abstient. Les montants HT et TTC et les montants ambigus sont distingués.

## Word : le suivi des modifications reste activé

Quand AxiorHub écrit une révision dans un document Word, il active aussi le suivi des modifications : ce que vous tapez ensuite est suivi
à son tour. Un document protégé garde ses révisions ; un message vous invite à activer le suivi vous-même.

## Discussions IA en direct

La réponse de l'assistant s'affiche d'elle-même, sans cliquer sur « Voir le résultat ». « Discussions IA » est épinglée dans le menu, sous
la messagerie instantanée, avec une icône de la même famille que les autres ; « Conversations IA » s'appelle désormais « Open WebUI ».

## Agenda : glisser-déplacer

Un événement se saisit et se dépose sur un autre jour ou une autre heure ; sa durée est gardée et l'horaire d'arrivée s'affiche pendant
le geste. Échap annule ; un événement modifié entre-temps revient à sa place. Un simple clic ouvre toujours l'éditeur.

## Style « Façon Apple »

Paramètres › Interface (pour le cabinet) et Mon compte (pour soi) proposent un troisième style d'affichage : police du système, couleurs et
boutons à la manière d'Apple, barre du haut translucide, mouvements doux. Il respecte les réglages du système (moins d'animations, moins
de transparence, plus de contraste) et le mode sombre.

## « Ma voix » et Piper

Le serveur de voix Chatterbox s'installe depuis Paramètres › Voix en trois boutons (préparer, installer, démarrer), fichiers vérifiés à
l'octet près. L'installateur Windows contient toujours le moteur des voix Piper.

## Packs de droit : catalogue en ligne et propositions

Les packs de droit sont publiés, signés, sur la page « packs-de-droit » du dépôt. Un cabinet qui a adapté une pièce peut la proposer au
projet : AxiorHub prépare le fichier et une demande pré-remplie sur GitHub, que l'administrateur relit et publie lui-même.

## Open WebUI et Aujourd'hui

Un poste réglé sur l'Open WebUI du serveur n'y inscrit plus son propre moteur local : le modèle n'apparaît plus pour échouer ensuite
(« An internal error occurred »). Les « Prochaines diligences d'exécution » ne proposent plus que les actes de moins d'un an de dossiers
vivants. Le panneau des pièces à rapprocher d'Aujourd'hui ne décale plus la page.

## Fonctions activées par défaut

Sur décision du cabinet, la plupart des fonctions jusqu'ici désactivées sont désormais actives dès l'installation :

- dans le menu : accueil téléphonique, navigateur supervisé, signature électronique, réunions, agents et orchestrateur, complément Word,
  MCP, routage et mobile ;
- répondre à tous, lecture automatique des images par le modèle local, second avis local et repérage, modification de vos agendas et
  tâches par l'assistant, organisation locale et vue Pilote, « interrompre en parlant », traduction PolyTalk (après son installation),
  accompagnement, espace client, verrou exclusif, détails techniques ;
- Gmail et Google Agenda ; Bland (dès que la connexion est prête) ; sources américaines et Harvey (dès que leurs prérequis sont
  réunis) ; vie privée au Canada (relue chaque jour pour les cabinets qui pratiquent un droit canadien) ; météo (avec une clé testée et un lieu).

L'IA externe est activée en mode hybride, avec tous ses garde-fous : pseudonymisation forcée, politique des données, niveaux de
confidentialité, correspondance confidentielle traitée en local seulement, confirmation à chaque envoi par un connecteur. Les salons Talk
des rendez-vous restent désactivés par défaut, car tous les cabinets n'ont pas Nextcloud.

Paramètres › Démarrer présente un tableau unique « Fonctions désactivées » : chaque fonction encore désactivée, sa raison, et un bouton
pour l'activer ou un lien vers sa configuration. Les réglages réservés au cabinet ne sont proposés qu'à l'administrateur.

## Agendas : tout serveur CalDAV

Paramètres › Connexions › « Agendas CalDAV (tout fournisseur) » relie un agenda iCloud, Fastmail, mailbox.org, Nextcloud, Radicale,
Baïkal, SOGo, Zimbra ou Synology. Choisissez le fournisseur ou indiquez l'adresse du serveur, puis l'identifiant et le mot de passe (de
préférence un mot de passe d'application) : AxiorHub trouve vos agendas et vous cochez ceux à utiliser. HTTPS est obligatoire, sauf pour
un serveur installé sur votre ordinateur (`http://localhost`). L'identifiant et le mot de passe ne partent jamais vers un autre domaine
que celui du serveur ; le mot de passe est rangé au coffre et jamais réaffiché. Le volet « Sources et synchronisation » de l'agenda mène
à cette carte. En mode local strict, seuls un serveur de votre ordinateur et le Nextcloud du cabinet restent joignables.

## Sécurité

Sous Windows, le secret PISTE est écrit dans un fichier réservé à votre compte (liste de contrôle d'accès protégée, relue avant
l'écriture) ; un secret ouvert à « Tout le monde » est refusé à la lecture.

## Ce qui reste désactivé

La prise en main du poste (pilotage de l'ordinateur) reste désactivée ; elle sera activée en 5.6.124, avec les appels téléphoniques à
l'avocat et la vue en direct du navigateur supervisé. Finlex et CENDOJ sont admis comme sources officielles ; leurs connecteurs arrivent
en 5.6.124. Les commandes de l'IA dans les éditeurs Craft restent coupées tant qu'elles ne correspondent pas à celles des applications.

#!/usr/bin/env python3
"""5.6.132 (lot RE) : jeu d'essai FICTIF « longs documents » pour mesurer la recherche dans les pièces d'un dossier.

``generer(echelle=1.0)`` rend un dictionnaire au format de ``tests/data/recherche5695/cas.json`` (dossiers, documents, decisions, questions) :
3 dossiers d'environ 300 pièces, dont 10 documents de 40 à 150 pages et une pièce sur dix en scan. Rien n'est écrit sur le disque et rien
n'est téléchargé. Le jeu a été écrit sans regarder la recherche ni ses résultats : ne jamais corriger une question pour améliorer une mesure.

- Tous les noms, sociétés, communes, références et montants sont inventés ; les adresses électroniques sont en ``.test``.
- Les questions sont écrites à la main dans ``tests/data/recherche132/questions.json`` : « genre » (reformulee, exacte, longue, scan,
  sans_reponse), « moitie » (reglage pour mettre au point, jugement pour le résultat annoncé), « page » (ou null si la pièce n'est pas paginée).
- ``mots_absents`` (questions sans réponse) : mots dont le test vérifie qu'ils ne figurent nulle part dans le dossier.
- Les pièces des questions, les pièces voisines et les faits des longs documents sont écrits à la main ; le reste (remplissage) est composé
  par tirage à graine fixe dans des phrases à variantes ``[a|b|c]``.
- ``echelle`` agit sur le nombre de pièces de remplissage et, sous 1, sur la longueur des pages ; les réponses et leurs pages ne bougent pas.

Exemple : python scripts/jeu_essai132.py            # résumé des volumes, sans rien enregistrer
"""
from collections import Counter
import datetime
import json
from pathlib import Path
import random
import re
import textwrap
import unicodedata

RACINE = Path(__file__).resolve().parents[1]
QUESTIONS = RACINE / 'tests' / 'data' / 'recherche132' / 'questions.json'
GRAINE = 'axiorhub-5.6.132-longs-documents'
VERSION = 1
PIECES_PAR_DOSSIER = 300
LARGEUR = 94                      # largeur des lignes des pièces paginées, comme un PDF extrait
MARQUE_OCR = '[Texte OCR local : vérifier les noms, montants et dates sur l’original]'
AVERTISSEMENT = 'Données entièrement fictives (noms, sociétés, communes et références inventés, domaines en .test).'

DOSSIERS = [
    {'id': 'DOS-L01', 'nom': 'Bail, sinistre et cession VELMORANE c/ ORDEVAUX', 'client': 'SARL LES FOURNÉES VELMORANE'},
    {'id': 'DOS-L02', 'nom': 'Licenciement, titres et divorce TASQUINEL', 'client': 'Blandine TASQUINEL'},
    {'id': 'DOS-L03', 'nom': 'Accident, construction et vente PÉLISSANDRE', 'client': 'Gaspard PÉLISSANDRE'},
]


# ------------------------------------------------------------------------------------------------ remplissage des longs documents
# Débuts et fins de phrase par registre ; les débuts sont suivis d'une proposition complète, les fins remplacent le point final.
DEBUTS = {
    'conclusions': """Au vu des pièces [communiquées|versées aux débats|produites en demande],
Contrairement à ce qui est [soutenu|affirmé|laissé entendre] en face,
À titre liminaire,
En fait comme en droit,
Pour la clarté des débats,
À supposer même que l'argument soit recevable,
Selon les écritures [adverses|du {date}|précédentes],
Dès le mois de {mois},
Sur ce point encore,
Il faut le redire :
À l'examen des courriers [échangés|du {date}],
Quoi qu'il en soit,""",
    'expertise': """Lors de la réunion [du {date}|sur place|contradictoire],
Après [sondage|dépose partielle|examen à la lampe],
En présence des parties,
D'après les relevés [effectués|du {date}|annexés],
Sous réserve d'une [vérification|mesure] complémentaire,
Au droit de la travée n° {n},
À ce stade des opérations,
Vu l'âge de l'ouvrage,
Sur la base des photographies n° {n} et suivantes,
Par comparaison avec la zone saine,
Au terme de {n} heures d'observation,""",
    'contrat': """Sauf accord écrit [préalable|exprès|et daté],
Pendant toute la durée du contrat,
Par dérogation aux usages,
En toute hypothèse,
Dans un délai de {n} jours,
À peine de [refus|nullité de la demande|report],
Aux conditions du présent chapitre,
Sans préjudice des autres stipulations,
À la première [réquisition|lettre],
Lorsque les circonstances l'exigent,
De convention expresse,""",
    'assemblee': """Le président indique que, sur l'exercice,
À la demande d'un associé,
Après [lecture du rapport|un échange de vues|une suspension de séance],
Selon le rapport [de gestion|du commissaire aux comptes|du comité],
Au titre de l'exercice clos,
Par comparaison avec l'année précédente,
Pour répondre à la question n° {n},
À l'issue des débats,
Au jour de l'assemblée,
Sur interpellation de {nom},""",
    'notaire': """Aux termes de l'acte du {date},
D'après les déclarations [des parties|de l'époux|de l'épouse],
Sous réserve de [justificatifs|la production des relevés|l'accord des parties],
Pour les besoins de la liquidation,
À la date des effets du divorce,
Selon le relevé [arrêté au {date}|bancaire produit],
En l'absence de facture,
Au regard du régime applicable,
Après rapprochement des comptes,
Le notaire soussigné observe que, sur ce poste,""",
    'medical': """À l'examen de ce jour,
D'après le dossier [hospitalier|remis par la victime|du médecin traitant],
Sur le plan [fonctionnel|clinique|ostéo-articulaire],
Au jour de l'accident,
À la lecture des clichés du {date},
En réponse au dire n° {n},
Par comparaison avec le côté sain,
Depuis la sortie du service,
Interrogé sur ce point,
Au vu des séances suivies,""",
    'cctp': """Avant toute mise en oeuvre,
Au présent lot,
Sur l'ensemble des niveaux,
Conformément aux plans [de l'architecte|d'exécution|indice {n}],
Sauf indication contraire des plans,
Par temps de gel ou de forte pluie,
Après réception du support,
Pour les pièces [humides|de vie|de service],
En cas de discordance entre pièces écrites,
Avant la réunion de chantier du {date},
Aux points singuliers,""",
}
FINS = {
    'conclusions': """, ce que [les pièces démontrent|personne ne conteste sérieusement|la défense passe sous silence]
, de sorte que [le moyen ne peut prospérer|la demande est fondée en son principe|la critique tombe d'elle-même]
, sans que [la moindre explication soit fournie|cela ait été discuté à l'époque]
 (pièce n° {n})
 (pièces n° {n} et {n})
, et ce malgré {n} courriers restés sans suite
, comme l'a relevé un [témoin|professionnel|rapport] dès le mois de {mois}
, ce dont le tribunal tirera toutes conséquences""",
    'expertise': """, ainsi que le montre la photographie n° {n}
, sans observation des parties présentes
, constat repris en annexe {n}
, ce qui reste [à confirmer|compatible avec l'âge du bâti|limité à la zone visitée]
 ; les conseils en prennent acte
 (voir croquis {n})
, l'incertitude de mesure étant de l'ordre de {n} %""",
    'contrat': """, ce que les parties acceptent [expressément|sans réserve]
, à charge pour lui d'en justifier
, sans indemnité ni diminution de prix
, dans les formes prévues au chapitre {n}
, faute de quoi la partie diligente pourra y pourvoir
, le tout aux frais de la partie défaillante
, sans que ce silence vaille renonciation""",
    'assemblee': """, ce dont il est donné acte
, sans autre observation
, point sur lequel [un associé|{nom}] demande des précisions
, le détail figurant en annexe {n}
, le commissaire aux comptes n'ayant pas de remarque
, avec un effet attendu l'an prochain""",
    'notaire': """, sauf meilleur accord des parties
, montant porté pour mémoire
, ce que chaque époux [reconnaît|se réserve de discuter]
, pièce demeurée annexée sous le numéro {n}
, sous le contrôle du juge en cas de désaccord
, ainsi qu'il sera dit plus loin""",
    'medical': """, sans autre plainte exprimée
, élément retenu dans la discussion
, ce que confirme le kinésithérapeute
, à réévaluer si besoin
, sans retentissement démontré à ce jour
 (document n° {n})""",
    'cctp': """, y compris toutes sujétions de pose
, au choix du maître d'ouvrage dans la gamme proposée
, l'entreprise fournissant la fiche technique
, sans supplément de prix
, tolérance admise : {n} mm
, à la charge du titulaire du lot
, avec procès-verbal d'essai remis au dossier""",
}

# Thème -> (intertitres, propositions). Chaque longue pièce puise dans ses propres thèmes.
THEMES = {
    # --- conclusions de la locataire
    'delivrance': ("L'obligation de délivrance|Le clos et le couvert|Les réparations à la charge de la bailleresse|L'inertie de la SCI", """La bailleresse [devait|était tenue de] livrer un local [apte à|conforme à] l'usage de [boulangerie|fabrication alimentaire].
La toiture relève des grosses réparations que [la loi|le contrat] laisse au propriétaire.
La SCI ORDEVAUX n'a [jamais|à aucun moment] mandaté de couvreur [malgré les relances|avant la première audience].
Une clause générale d'entretien ne [transfère|déplace] pas la charge [de la structure|des travaux lourds].
Le fournil est resté [exposé aux intempéries|protégé par de simples bâches] pendant [plusieurs semaines|deux hivers].
Le gérant de la SCI [s'est contenté de promesses|a différé chaque rendez-vous|a renvoyé la locataire vers son assureur].
L'usage paisible des lieux suppose un [bâtiment étanche|plafond qui tienne].
Les bâches [posées|payées] par la locataire ne sauraient [exonérer|remplacer] l'intervention d'un professionnel."""),
    'resolutoire': ("Le jeu de la clause résolutoire|La bonne foi dans la mise en oeuvre|Les sommes visées par l'acte", """La clause résolutoire [s'interprète strictement|ne souffre aucune extension|doit être invoquée de bonne foi].
L'acte délivré [mélange|additionne] des loyers, des charges et des frais [sans décompte lisible|sans ventilation].
La locataire a [repris|maintenu] des versements réguliers [dès le printemps|chaque mois].
Le bailleur ne peut [réclamer d'une main|exiger] un loyer plein pour un local [amputé d'un tiers|à moitié fermé].
La compensation [s'opère|joue] entre dettes [connexes|issues d'un même contrat].
Une erreur sur la période visée [prive l'acte de portée|jette un doute sur le décompte].
Le juge peut [suspendre les effets|tempérer la rigueur] de la clause.
Aucun incident de paiement n'avait été [signalé|relevé] pendant les [six|sept] premières années."""),
    'charges': ("Les charges refacturées|La régularisation annuelle|Les provisions", """Les provisions [appelées|réglées] n'ont donné lieu à aucune régularisation [sincère|annuelle].
La clé de répartition [change|varie] d'une année à l'autre [sans explication|sans avenant].
Les honoraires de gestion [ne figurent pas|n'apparaissent nulle part] dans l'inventaire des charges.
La ligne « divers » [représente à elle seule|atteint] {montant}.
Le contrat d'entretien de la cour [profite|sert] à [l'immeuble voisin|l'ensemble des occupants].
Les factures d'eau [antérieures|du deuxième semestre] ont été [comptées deux fois|imputées à tort].
La locataire [demande|réclame depuis {mois}] la copie des justificatifs."""),
    'exploitation': ("Le préjudice d'exploitation|Les matières perdues|La désorganisation de l'équipe|Le trouble commercial", """La production a été [réduite|ramenée] à [une fournée|deux fournées] par jour.
Les farines entreposées [ont pris l'humidité|ont dû être détruites].
La clientèle [du matin|du samedi] s'est [tournée vers|reportée sur] d'autres commerces.
Le pétrin principal est resté [bâché|débranché] pendant {n} jours.
L'équipe a travaillé [de nuit|dans la réserve] pour [honorer|sauver] les commandes de fêtes.
La vitrine n'offrait plus que [quelques viennoiseries|un choix réduit].
La marge brute [se calcule|s'apprécie] sur trois exercices [comparables|complets].
Le coût du matériel loué s'élève à {montant}.
Le label de qualité a été [mis en attente|suspendu le temps des travaux]."""),
    'procedure_civile': ("Rappel de la procédure|La recevabilité|Les communications de pièces|L'état de la procédure", """L'assignation a été [remise au greffe|placée] le {date}.
La clôture a été [reportée|repoussée] à la demande [conjointe des conseils|du conseil adverse].
Les dernières écritures [reprennent|résument] l'ensemble des prétentions.
Le bordereau adverse [comporte|mentionne] {n} pièces dont [plusieurs illisibles|certaines sans date].
Le juge de la mise en état a [invité les parties à conclure|enjoint la production des factures].
Aucune fin de non-recevoir n'a été [soulevée|présentée] en temps utile.
Un calendrier de procédure a été [arrêté|accepté] à l'audience du {date}.
La tentative de règlement amiable [a échoué|n'a pas dépassé le premier échange]."""),
    # --- expertise du bâtiment
    'methode': ("Déroulement des opérations|Convocations et présence|Méthode suivie|Documents examinés", """Les parties ont été convoquées par [lettre recommandée|courriel avec accusé].
Un accès par [échafaudage|échelle|nacelle] a été [organisé|refusé puis accepté].
Les pièces remises [comprennent|contiennent] des plans [non cotés|de 1974|partiellement lisibles].
Les mesures ont été prises à [hauteur d'homme|trois hauteurs différentes].
L'appareil utilisé a été [étalonné|vérifié] le {date}.
Chaque local a fait l'objet d'une [fiche|série de clichés].
Le sapiteur [a transmis ses notes|est intervenu une demi-journée].
Le pré-rapport a été adressé aux conseils pour [observations|dires]."""),
    'humidite': ("Les murs et le plafond du fournil|Les relevés d'humidité|Les moisissures|La ventilation", """Des auréoles [brunes|jaunâtres] couvrent [le tiers|la moitié] du plafond.
L'enduit [se décolle|sonne creux|farine sous le doigt] sur {n} centimètres.
La ventilation naturelle est [insuffisante|obstruée par un ancien coffrage].
Le papier goudronné [a disparu|est déchiré] au pied du mur.
La remontée depuis le sol reste [marginale|exclue|secondaire].
Un sel blanchâtre [marque|souligne] l'ancienne ligne d'eau.
La peinture alimentaire [cloque|s'écaille] près de [la porte|la chambre de pousse].
L'air ambiant [n'explique pas|ne suffit pas à expliquer] les taches relevées."""),
    'charpente': ("La charpente et la couverture|Les bois|Le chéneau et les descentes|La stabilité du plancher", """Les tuiles [ont glissé|sont poreuses] sur le versant [nord|donnant sur la cour].
Le solin de la cheminée [n'assure plus|a perdu] son étanchéité.
La descente d'eaux pluviales est [bouchée par des feuilles|percée à mi-hauteur].
Les pannes reposent sur des [corbeaux de pierre|sabots métalliques rouillés].
Un étaiement [provisoire|de sécurité] a été [posé|recommandé] sous la travée centrale.
Les assemblages à tenon [ont pris du jeu|restent sains].
Le zinc a été [réparé au mastic|soudé à plusieurs reprises].
Des traces d'insectes [anciennes|inactives] sont visibles [en rive|sur deux solives]."""),
    'reseaux': ("Les réseaux d'eau|La plomberie de l'étage|Les évacuations|L'installation électrique", """Le réseau d'alimentation [ne présente pas de fuite|tient la pression] après [une heure|une nuit] d'essai.
Le siphon de l'étage est [entartré|mal raccordé].
La colonne en fonte [suinte|est fendue] au niveau du palier.
Le compteur n'a pas [tourné|bougé] pendant l'essai.
Un colorant versé [dans l'évier|dans la gouttière] [n'est pas réapparu|est ressorti en pied de mur].
Le tableau électrique a été [protégé|déplacé] par précaution.
Les gaines techniques [communiquent avec|débouchent dans] le faux plafond."""),
    'chiffrage': ("Le chiffrage des remèdes|Les devis reçus|Le phasage des travaux|Les mesures d'urgence", """Le devis remis [omet|sous-estime] [l'échafaudage|l'évacuation des gravats].
Le poste maçonnerie est retenu pour {montant}.
La dépose des anciens doublages est chiffrée à {montant}.
Une intervention par moitié [permettrait|autoriserait] le maintien partiel de l'activité.
Le nettoyage de fin de chantier est [compris|à ajouter].
Les prix unitaires [sont conformes au marché local|dépassent la moyenne observée].
La maîtrise d'oeuvre est évaluée à {n} % des travaux.
Deux entreprises ont [décliné|omis de répondre à] la consultation."""),
    'dires': ("Réponse aux dires|Observations des conseils|Points de désaccord", """Le conseil de la SCI [conteste|discute] la méthode de relevé.
Le dire du {date} [n'apporte pas d'élément nouveau|appelle une réponse technique].
L'assureur [réserve sa position|rappelle les limites du contrat].
La demande de sondage supplémentaire est [écartée|jugée inutile].
La locataire [produit|joint] un carnet d'entretien [incomplet|tenu à la main].
L'expert [maintient|précise] son analyse [sur ce point|quant à la chronologie].
Aucune partie n'a [sollicité|financé] d'analyse en laboratoire."""),
    # --- bail commercial
    'destination': ("Destination des lieux|Activité autorisée|Enseigne et devanture|Horaires et voisinage", """Le preneur [usera des lieux|exploitera le commerce] [paisiblement|de manière continue].
Le bailleur ne garantit pas [l'exclusivité|l'absence de concurrence] dans la rue.
L'enseigne sera [posée|entretenue] avec l'accord [de la commune|du bailleur].
Les livraisons auront lieu [avant neuf heures|par la cour].
Aucun dépôt de marchandises n'est [toléré|permis] [dans le passage|sous le porche].
Le preneur fera son affaire des [nuisances sonores|odeurs de cuisson].
Les autorisations administratives restent [à la charge|sous la responsabilité] du preneur."""),
    'entretien': ("Entretien courant|Travaux du bailleur|Aménagements du preneur|Visite des lieux", """Le preneur [entretient|remplace] les [robinets|joints|vitres intérieures].
Le bailleur pourra [visiter|faire visiter] les lieux [sur rendez-vous|deux fois l'an].
Aucun percement de mur porteur ne sera [entrepris|commencé] sans étude.
Les canalisations [seront débouchées|feront l'objet d'un curage] [chaque année|à l'initiative du preneur].
Le preneur souffrira les travaux [urgents|de façade] quelle qu'en soit la gêne.
Les embellissements [resteront acquis|profiteront] au bailleur [en fin de bail|sans compensation].
Un carnet d'entretien sera [tenu|présenté] à toute demande."""),
    'finances_bail': ("Loyer et accessoires|Révision|Dépôt de garantie|Impôts et taxes|Frais", """Le loyer est [payable|exigible] d'avance [par virement|au domicile du bailleur].
La révision [s'opère|intervient] selon l'indice des loyers commerciaux.
Le dépôt de garantie [ne produit pas d'intérêts|suit l'évolution du loyer].
Le preneur rembourse [la taxe sur les ordures ménagères|sa part d'éclairage commun].
Tout retard [fait courir|entraîne] un intérêt [au taux légal majoré|conventionnel].
Les frais d'acte [sont partagés|incombent au preneur].
Une provision mensuelle de {petit} est [appelée|réglée] pour les parties communes."""),
    'assurance_bail': ("Assurances|Renonciation à recours|Sinistres dans les lieux|Tolérances et domicile", """Le preneur [assure|garantit] ses [marchandises|agencements] et le recours des voisins.
Une attestation d'assurance est [remise|adressée] [chaque année|au jour de l'entrée].
Le bailleur [assure l'immeuble|souscrit une police propriétaire].
En cas de destruction totale, le contrat [prend fin de plein droit|est suspendu].
Toute tolérance du bailleur [reste précaire|ne crée aucun droit].
Les notifications sont [faites|valables] au siège [social|indiqué en tête].
Le preneur [prévient|alerte] le bailleur de toute dégradation [sans délai|sous huitaine]."""),
    # --- police d'assurance
    'garanties': ("Événements garantis|Dégâts des eaux|Bris de machines|Vol et vandalisme|Incendie", """L'assureur [couvre|prend en charge] les dommages [matériels directs|accidentels] aux biens désignés.
Les fuites de canalisations [intérieures|encastrées] sont [garanties|prises en charge].
Le contenu des chambres froides est [couvert|garanti] à concurrence de {montant}.
Les espèces en caisse sont [garanties|assurées] pendant les heures d'ouverture.
Le bris des fours [est couvert|entre dans la garantie] hors usure.
Les frais de déblai [s'ajoutent|sont remboursés] sur facture.
Les vitres et enseignes [relèvent|font l'objet] d'un volet séparé."""),
    'exclusions': ("Ce qui n'est pas couvert|Limites et franchises|Obligations de prévention", """Sont [exclus|écartés] les dommages dus au gel [en l'absence de chauffage|des conduites extérieures].
La franchise [reste à la charge de l'assuré|s'applique par événement].
Les locaux [inoccupés|fermés] plus de {n} jours [perdent le bénéfice de la garantie vol|doivent être vidangés].
Les amendes et pénalités [ne sont jamais remboursées|demeurent personnelles].
Les objets d'art [doivent être déclarés|ne sont pas couverts] au-delà de {montant}.
L'assuré [fait contrôler|tient à jour] ses [extincteurs|installations de cuisson].
La vaisselle et le linge [sont estimés|entrent] au forfait."""),
    'gestion_police': ("Vie du contrat|Cotisation|Résiliation|Déclaration du risque|Prescription et réclamations", """La cotisation est [annuelle|payable d'avance] et [indexée|révisable].
L'assuré [déclare|signale] toute modification [de surface|d'activité].
Le contrat se [renouvelle|poursuit] par tacite reconduction.
Une omission [réduit l'indemnité|peut entraîner la nullité] selon qu'elle est [involontaire|intentionnelle].
Le service réclamations [répond|accuse réception] par écrit.
Le changement de gérant [est notifié|doit être annoncé].
La résiliation [prend effet|intervient] un mois après l'envoi de la lettre."""),
    'indemnisation': ("Calcul de l'indemnité|Règlement|Subrogation|Valeur des biens", """L'indemnité [ne peut enrichir l'assuré|correspond au dommage réel].
Le mobilier est estimé [en valeur d'usage|vétusté déduite].
Le paiement intervient [après accord|sur présentation des factures].
L'assureur [est subrogé|se substitue] dans les droits de l'assuré contre [l'auteur|le responsable] du dommage.
Une avance peut être [versée|accordée] pour les [réparations urgentes|frais de relogement].
Les biens récupérés [sont restitués|donnent lieu à un nouveau calcul].
Les livres comptables [servent de base|sont présentés] à l'évaluation."""),
    # --- assemblée générale
    'gestion': ("Rapport de gestion|Activité de l'exercice|Perspectives|Investissements|Événements postérieurs", """Les ventes de [vannes|raccords|pièces tournées] [progressent|se tassent] sur le marché [régional|de l'export].
Le carnet de commandes [couvre|représente] {n} semaines de production.
L'atelier n° {n} a reçu [un tour numérique|une presse d'occasion] pour {montant}.
Les achats d'acier [pèsent sur la marge|ont été couverts par contrat].
Deux clients [concentrent|représentent] {n} % des facturations.
Le stock [a été ramené|reste] à un niveau [prudent|élevé].
La filiale logistique [facture désormais ses prestations|dégage un léger excédent].
Le projet d'extension [est différé|sera représenté] [au printemps|après étude].
Les délais de livraison [se sont allongés|reviennent à la normale]."""),
    'comptes': ("Présentation des comptes|Affectation du résultat|Conventions réglementées|Endettement", """Le résultat [courant|d'exploitation] s'établit à {montant}.
Les dotations aux amortissements [augmentent|se stabilisent].
Une provision pour litige est [constituée|reprise] à hauteur de {montant}.
Le compte courant de la holding est [rémunéré|bloqué] pour [deux|trois] ans.
La dette bancaire [recule|remonte] après le remboursement [de l'emprunt d'équipement|anticipé d'une ligne].
Il est proposé de porter le solde [en réserve|en report à nouveau].
Le loyer des bureaux [relève des conventions réglementées|a été fixé par expert].
La trésorerie nette [suffit à|couvre] [deux mois|un mois] de charges."""),
    'resolutions': ("Vote des résolutions|Questions des associés|Pouvoirs et formalités|Renouvellement des mandats", """La résolution est [adoptée|mise aux voix] après [lecture|amendement].
Le mandat du commissaire aux comptes [est renouvelé|vient à expiration].
Un associé [regrette|déplore] la transmission [tardive|incomplète] des documents.
La feuille de présence [a été certifiée|circule] à l'ouverture.
Les pouvoirs [en blanc|reçus] sont [attribués au président|comptés à part].
Il est donné quitus [aux dirigeants|au directeur général] pour l'exercice.
Un vote [à main levée|à bulletin secret] est [demandé|organisé].
Les formalités de dépôt seront [accomplies|confiées au secrétariat]."""),
    'gouvernance': ("Gouvernance|Composition du comité|Politique sociale|Sécurité des ateliers", """Le comité de direction s'est réuni {n} fois.
Un règlement intérieur du comité [sera rédigé|est en préparation].
La délégation de signature [est limitée|a été étendue] à {montant}.
L'effectif [passe à|atteint] {n} personnes [hors intérim|en fin d'année].
Le plan de formation [porte sur|privilégie] [la soudure|les langues].
Le taux d'accidents [baisse|ne varie guère].
La charte informatique [entre en vigueur|est révisée] en {mois}.
Le recrutement d'un [directeur industriel|responsable qualité] est [engagé|suspendu]."""),
    # --- conclusions de l'employeur
    'faute': ("Sur la réalité des griefs|La loyauté contractuelle|La matérialité des faits|La chronologie des faits", """L'employeur [invoque|retient] un manquement à la loyauté.
Les fichiers commerciaux [relèvent du secret des affaires|sont confidentiels].
La salariée [occupait|exerçait] un poste [de confiance|stratégique].
Les échanges avec la concurrence [ne se limitaient pas à des politesses|dépassaient la courtoisie].
La charte informatique [avait été signée|était affichée] depuis {mois}.
Le délai de deux mois [a été respecté|court à compter de la connaissance complète des faits].
Un audit interne [a retracé|a daté] les connexions.
La sanction [est proportionnée|s'imposait] au regard des fonctions."""),
    'temps_travail': ("Les heures réclamées|Le forfait en jours|Les tableaux produits|Le repos", """La salariée [était autonome|organisait librement son agenda].
Le forfait annuel en jours [a été suivi|figure au contrat].
Les tableaux [produits|versés] par la demanderesse [ont été établis après coup|comportent des erreurs de dates].
Les trajets [ne constituent pas du travail effectif|ont été compensés].
Les courriels envoyés le soir [ne prouvent pas une charge excessive|répondaient à sa propre organisation].
Aucune alerte sur la charge [n'a été formulée|ne figure au dossier].
Les jours de repos [ont été pris|étaient posés] [à sa convenance|par demi-journées].
Le décompte [omet|ignore] les [congés|salons professionnels]."""),
    'climat': ("Les relations de travail|L'absence de pression|Les témoignages adverses|La prévention", """Les témoignages [émanent d'anciens salariés|sont rédigés en termes identiques].
Le ton des réunions [était direct|restait professionnel].
La direction [a proposé|a organisé] une médiation [interne|avec un tiers].
Un entretien d'écoute [s'est tenu|a été offert] le {date}.
Le document de prévention des risques [est à jour|comporte un volet psychosocial].
Aucun signalement [n'a été déposé|n'est parvenu au service du personnel].
Les remarques sur les résultats [relèvent du pouvoir de direction|étaient objectives].
La demanderesse [grossit|réécrit] des désaccords [ordinaires|de stratégie]."""),
    'sommes': ("Les demandes chiffrées|L'indemnisation|Les congés et accessoires|Le barème", """La moyenne des salaires [doit être recalculée|est surévaluée] sur [trois|douze] mois.
Les dommages et intérêts [supposent la preuve d'un préjudice|sont plafonnés].
Les frais professionnels [ont été remboursés|ne sont pas du salaire].
Le véhicule [était un avantage en nature|a été rendu sans dommage].
La demande [fait double emploi|cumule deux réparations].
La prime d'ancienneté [est intégrée|n'est pas due] aux cadres dirigeants.
Le reçu a été [signé sans réserve|adressé par courrier].
Les intérêts [courent à compter de la décision|ne sauraient remonter plus haut]."""),
    'procedure_prud': ("Rappel des faits et de la procédure|Moyens de recevabilité|Pièces et loyauté de la preuve", """Le conseil de prud'hommes a été saisi [par requête|le {date}].
Le bureau de jugement [a renvoyé l'affaire|a fixé un calendrier].
Les pièces n° {n} à {n} [ont été obtenues dans des conditions discutables|doivent être écartées].
La société [a communiqué|verse] ses éléments [en temps utile|avant la date fixée].
Un changement de conseil [explique|a causé] le renvoi.
Les demandes nouvelles [ne se rattachent pas aux premières|sont tardives].
La convention collective [applicable est celle de la métallurgie|régit les cadres]."""),
    # --- état liquidatif
    'actif': ("Actif de communauté|Immeubles|Comptes et placements|Meubles meublants|Véhicules", """Le compte joint [présentait|affichait] un solde de {montant}.
L'appartement [a été acquis|figure à l'actif] [au cours du mariage|avec un crédit sur vingt ans].
Les meubles [font l'objet d'une estimation forfaitaire|ont été partagés à l'amiable].
Le véhicule [utilisé par l'épouse|de marque courante] est retenu pour {montant}.
Le livret ouvert [au nom de Margaux|pour les enfants] [reste hors partage|est exclu de la masse].
L'estimation de l'agence [remonte à|date de] {mois}.
Les parts de la société civile [sont évaluées à|figurent pour] {montant}.
Les bijoux [de famille|offerts] [suivent leur propriétaire|sont repris en nature]."""),
    'passif': ("Passif de communauté|Emprunts en cours|Impôts|Dépenses faites pour le ménage", """L'emprunt immobilier [reste dû|s'éteint] [pour quatorze ans|en fin de décennie].
Un crédit à la consommation [a financé la cuisine|a servi aux vacances].
L'impôt commun [a été réglé par moitié|donne lieu à un compte].
Les charges de copropriété [sont à répartir|ont été avancées par l'épouse].
Les échéances payées [depuis la séparation|après l'ordonnance] [ouvrent un compte d'administration|seront remboursées par moitié].
Le découvert du compte joint [a été apuré|provient de dépenses courantes].
Une dette envers les parents de l'époux [est alléguée|n'est pas justifiée]."""),
    'reprises': ("Biens propres|Reprises en nature|Comptes entre époux|Méthode de calcul", """Les fonds reçus par succession [restent propres|ont été placés sur un compte séparé].
Le profit subsistant [se mesure|est calculé] au jour du partage.
La preuve du caractère propre [incombe à celui qui l'invoque|peut être rapportée par tous moyens].
Le terrain de {nom} [provient d'une donation|n'entre pas en communauté].
Les relevés antérieurs à [2012|2014] [n'ont pas été retrouvés|manquent au dossier].
L'attribution préférentielle [est demandée|peut être sollicitée] par [l'épouse|l'un des époux].
La soulte [serait payable comptant|pourrait être échelonnée].
Chaque lot [comprend|reçoit] des valeurs [comparables|mobilières et immobilières]."""),
    # --- expertise médicale
    'parcours': ("Rappel des faits|Parcours de soins|Hospitalisation|Rééducation", """La victime a été [conduite aux urgences|prise en charge par les secours].
Le séjour [a duré {n} jours|s'est déroulé sans complication].
Les fils ont été retirés [au cabinet|par une infirmière à domicile].
La rééducation [a débuté en bassin|s'est faite en cabinet de ville] à raison de {n} séances.
Une nouvelle radiographie [montre un cal correct|est jugée satisfaisante].
Les antalgiques [ont été réduits|sont pris à la demande].
Deux consultations de contrôle [ont eu lieu|sont rapportées].
La marche avec canne [a été abandonnée|reste utile sur terrain irrégulier]."""),
    'examen': ("Examen clinique|Mobilités|Doléances|Force et sensibilité", """La flexion du genou [atteint|est limitée à] {n} degrés de moins que l'autre côté.
La cicatrice [est souple|reste sensible au froid].
Le blessé [se plaint|fait état] de raideurs [matinales|en fin de journée].
L'accroupissement est [incomplet|possible avec appui].
Les réflexes sont [présents|symétriques].
La mensuration des cuisses [montre une fonte musculaire|ne révèle pas d'écart].
Le poignet [conserve|retrouve] une force [correcte|légèrement diminuée].
La station debout prolongée [est pénible|déclenche des douleurs]."""),
    'postes': ("Discussion médico-légale|Imputabilité|Gêne dans la vie courante|Retentissement professionnel|Réponse aux dires", """La gêne temporaire [se décompose en plusieurs périodes|décroît par paliers].
Le lien entre [l'accident|le choc] et les troubles [est direct|est certain].
Les loisirs de montagne [sont abandonnés|demandent une adaptation].
La reprise d'un poste [sédentaire|aménagé] est [envisageable|conseillée].
Le port de charges [est déconseillé|doit rester occasionnel].
Les frais de podologue [sont justifiés|seront renouvelés].
L'aggravation [ne peut être exclue|devra faire l'objet d'un nouvel examen].
Le médecin de l'assureur [propose un taux plus faible|se rallie à cette analyse]."""),
    # --- construction (CCTP)
    'terrassement': ("Terrassement|Fondations|Drainage périphérique|Vide sanitaire", """La terre végétale est [décapée|stockée] sur {n} centimètres.
Les fouilles [sont blindées|restent ouvertes le moins longtemps possible].
Le béton de propreté [est coulé|est tiré à la règle] avant ferraillage.
Le fond de fouille [est vérifié|est réceptionné] par le bureau d'études.
Les remblais [sont compactés par couches|excluent les gravats].
Un géotextile [enveloppe le drain|sépare les couches].
Les eaux de chantier [sont pompées|rejoignent un puisard provisoire].
L'accès des engins [se fait par le chemin nord|est stabilisé]."""),
    'maconnerie': ("Maçonnerie|Dallage|Enduits|Linteaux et appuis", """Les murs sont montés en [briques creuses|blocs à joints minces].
Les chaînages [verticaux|horizontaux] [ceinturent chaque niveau|sont reliés aux semelles].
L'enduit est [gratté|taloché] en [deux|trois] passes.
Les joints de fractionnement [sont sciés|respectent la trame].
La planéité est contrôlée [à la règle de deux mètres|au laser].
Les seuils [sont en pierre reconstituée|reçoivent une goutte d'eau].
Les réservations [sont communiquées|sont tracées] par les autres lots.
Le béton [est vibré|est protégé du soleil] pendant la cure."""),
    'charpente_neuve': ("Charpente|Couverture|Zinguerie|Isolation des combles", """Les fermettes [sont contreventées|sont livrées avec notice].
Les bois [sont traités classe 2|portent un marquage].
La couverture est en [tuiles de terre cuite|ardoises naturelles].
Les noues [sont en zinc|reçoivent une bande large].
L'écran de sous-toiture [est tendu|remonte en rive].
L'isolant soufflé [atteint {n} centimètres|est repéré par piges].
Les gouttières [ont une pente régulière|sont fixées tous les demi-mètres].
La trappe d'accès [est isolée|est placée dans le cellier]."""),
    'menuiserie': ("Menuiseries extérieures|Portes intérieures|Escalier|Occultations", """Les fenêtres [ouvrent à la française|sont posées en applique].
La porte d'entrée [comporte trois points de fermeture|est isolante].
Les portes intérieures sont [à âme pleine|alvéolaires] selon les pièces.
L'escalier [est en hêtre|a des contremarches].
Les joints d'étanchéité [sont continus|sont remplacés en cas d'écrasement].
Les seuils [n'excèdent pas deux centimètres|permettent le passage d'un fauteuil].
Les garde-corps [respectent la hauteur réglementaire|sont scellés].
Le calfeutrement [est réalisé au mastic|est masqué par un couvre-joint]."""),
    'technique': ("Électricité|Plomberie et sanitaires|Chauffage et ventilation|Réseaux extérieurs", """Le tableau [comporte des réserves|est placé dans l'entrée].
Les prises [sont réparties selon le plan|sont à puits].
Les canalisations [sont en cuivre|passent sous fourreau].
Le receveur de douche [est extra-plat|est posé sur plots].
La ventilation [est à simple flux|extrait l'air des pièces d'eau].
Le plancher chauffant [est mis en pression|est testé avant chape].
Les attentes [sont bouchonnées|sont étiquetées].
Le robinet de coupure [est accessible|est signalé].
Le ballon [a une capacité de {n} litres|est posé sur vase]."""),
    'finitions': ("Cloisons et doublages|Carrelage|Peinture|Nettoyage", """Les plaques [hydrofuges|standard] [sont vissées|sont décalées d'un rang à l'autre].
Le carrelage [est collé en double encollage|suit un calepinage].
Les plinthes [sont assorties|sont siliconées en pied].
La peinture [reçoit deux couches|est satinée dans les pièces d'eau].
Les angles saillants [sont protégés|reçoivent une baguette].
Les échantillons [sont soumis|sont validés] par le maître d'ouvrage.
Le parquet [repose deux jours avant la pose|est flottant].
Les vitres [sont nettoyées|sont livrées sans étiquette]."""),
    'marche': ("Prix et paiements|Délais|Réception et garanties|Assurances de l'entreprise|Modifications", """Les appels de fonds [suivent l'avancement|sont plafonnés par stade].
Le chantier [démarre|est ouvert] à compter de [la déclaration d'ouverture|l'ordre de service].
Toute modification [donne lieu à un avenant|est chiffrée avant exécution].
Les réserves [sont levées sous soixante jours|sont listées contradictoirement].
Les garanties [courent à compter de la réception|couvrent la solidité].
Le constructeur [justifie de ses assurances|présente ses sous-traitants].
Le prix [est ferme|est révisable selon l'indice].
Le solde [est versé|peut être consigné] à la levée des réserves."""),
    # --- conclusions du vendeur
    'connaissance': ("La bonne foi du vendeur|L'information donnée|Le caractère apparent|Les visites", """Le concluant [n'est pas un professionnel|exerçait la profession de luthier].
Le défaut [était visible à l'oeil nu|pouvait être décelé par un acheteur attentif].
Les acquéreurs [ont renoncé à poser des questions|ont paraphé chaque page].
La cave [n'a jamais été présentée comme habitable|servait de débarras].
Les annonces [ne promettaient rien sur le sous-sol|mentionnaient une maison ancienne].
Les travaux de peinture [étaient de simple entretien|n'avaient rien de dissimulateur].
Le diagnostic [a été annexé à l'acte|a été remis avant signature].
Une infiltration ponctuelle [avait été réparée|ne caractérise pas un vice]."""),
    'clause': ("La clause d'exclusion|La portée de l'acte|Les conditions de la garantie|Le délai pour agir", """La clause d'exclusion [est claire|a été lue par le notaire].
Le vice [doit être antérieur|doit rendre la chose impropre à son usage].
Le délai [court à compter de la découverte|était expiré à l'assignation].
La preuve [pèse sur les demandeurs|n'est pas rapportée].
L'acte authentique [décrit l'état du bien|a été précédé d'un avant-contrat].
Une maison de cette époque [réclame un entretien suivi|n'offre pas le confort du neuf].
Les demandeurs [occupent les lieux sans gêne|ont aménagé les combles].
L'expertise amiable [n'a pas été contradictoire|ne lie pas le tribunal]."""),
    'reparation': ("Les sommes demandées|Le coût des travaux|Les préjudices annexes|Les frais du procès", """Le devis [dépasse le strict nécessaire|inclut des améliorations].
Le trouble de jouissance [n'est étayé par aucune pièce|se limite à une pièce non habitable].
Les frais de déménagement [n'ont pas été engagés|sont hypothétiques].
Le prix [tenait compte de l'état général|avait été négocié].
Une solution technique [plus simple|moins coûteuse] [existe|a été proposée].
Le préjudice moral [n'est pas démontré|se confond avec les autres postes].
Les intérêts [ne peuvent courir avant la décision|sont discutés].
La consignation [a été versée|reste à la charge des demandeurs]."""),
    'procedure_vente': ("Exposé du litige|Mise en cause des tiers|État des échanges", """L'affaire a été [appelée|renvoyée] à l'audience du {date}.
Les époux [ont assigné le vendeur|ont modifié leurs demandes] en {mois}.
Une jonction [a été évoquée|n'est pas demandée].
Le conseil des demandeurs [a communiqué {n} pièces|n'a pas répondu aux sommations].
Les parties [se sont rencontrées|ont échangé des offres] sans succès.
Le concluant [réside à l'étranger une partie de l'année|a comparu dès la première date].
La tentative de conciliation [remonte à|date de] {mois}."""),
}


# Tableaux intercalés dans les pièces chiffrées : (intitulé, postes, fourchette)
TABLEAUX = {
    'chiffrage': ('Récapitulatif provisoire', ['Échafaudage de cour', 'Dépose des tuiles', 'Évacuation des gravats', 'Bâchage', 'Remplacement de voliges', 'Zinguerie', 'Reprise de solin',
                  'Plâtrerie', 'Peinture alimentaire', 'Protection du matériel', 'Coordination', 'Nettoyage'], (280, 9400)),
    'comptes': ('Extrait du compte de résultat', ['Ventes de produits finis', 'Prestations facturées', 'Achats de matières', 'Sous-traitance', 'Énergie des ateliers', 'Entretien des machines',
                'Assurances', 'Honoraires', 'Transports sur ventes', 'Impôts et taxes', 'Intérêts bancaires', 'Produits exceptionnels'], (3100, 890000)),
    'sommes': ('Tableau comparatif des calculs', ['Salaire de base', 'Prime de vacances', 'Avantage véhicule', 'Jours de repos', 'Congés restants', 'Frais de déplacement', 'Complément mutuelle'], (140, 7200)),
    'actif': ('Relevé des valeurs', ['Compte joint', 'Livret A', 'Plan d\'épargne', 'Mobilier du salon', 'Véhicule familial', 'Parts sociales', 'Cave à vin', 'Outillage de jardin', 'Bateau à voile'], (350, 61000)),
    'passif': ('Relevé des dettes', ['Emprunt principal', 'Crédit travaux', 'Taxe foncière', 'Charges de copropriété', 'Solde d\'impôt', 'Prêt familial'], (420, 88000)),
    'marche': ('Échéancier des appels de fonds', ['Ouverture du chantier', 'Achèvement des fondations', 'Murs élevés', 'Mise hors d\'eau', 'Mise hors d\'air', 'Cloisons terminées', 'Équipements posés', 'Solde'], (8200, 64000)),
    'indemnisation': ('Exemple de calcul', ['Valeur à neuf', 'Vétusté', 'Franchise contractuelle', 'Frais de déblai', 'Mesures conservatoires', 'Honoraires d\'expert d\'assuré'], (150, 24000)),
    'postes': ('Périodes retenues', ['Gêne totale', 'Gêne partielle classe 3', 'Gêne partielle classe 2', 'Gêne partielle classe 1', 'Séances de rééducation', 'Consultations'], (3, 140)),
}

# Objets propres à chaque thème et cadres de phrase propres à chaque registre : leur croisement donne l'essentiel du remplissage.
OBJETS = {
    'delivrance': "la gouttière côté cour|les tuiles déplacées|le solin de la cheminée|la visite manquée du couvreur|le mur mitoyen|la porte de la réserve|les bâches louées|le courrier de la commune|l'accès aux combles|la lucarne|le carnet d'entretien de l'immeuble|les promesses du gérant|l'isolation du plafond|le nettoyage des noues",
    'resolutoire': "le décompte joint à l'acte|la période visée|les versements du printemps|la mise en demeure préalable|les frais de l'acte|la provision mensuelle|le chèque rejeté en {mois}|l'imputation des paiements|la demande de délais|la mention manuscrite|la copie du bail annexée|les intérêts de retard",
    'charges': "la clé de répartition|l'éclairage du passage|le contrat de ménage|la ligne « divers »|la taxe sur les ordures|les honoraires du syndic bénévole|l'eau de l'arrosage|l'inventaire des charges|le ramonage collectif|les ampoules du porche|la régularisation de 2020|l'assurance de l'immeuble",
    'exploitation': "la perte des farines|la location d'un four d'appoint|les commandes de mariage|la fermeture du dimanche|la formation de l'apprentie|les brioches de fin d'année|le nettoyage du pétrin|la clientèle des écoles|le stock de beurre|la publicité dans le journal local|les heures de nuit|la remise en service du laminoir|la vente de sandwiches|le camion réfrigéré",
    'procedure_civile': "le bordereau du {date}|la clôture|la sommation de communiquer|les dires à l'expert|la constitution du confrère|l'injonction de conclure|la note en délibéré|la production du plan|l'incident de communication|la fixation des plaidoiries|le changement de chambre",
    'methode': "le plan de 1974|la feuille de présence|l'état du chauffage le jour de la visite|la nacelle|les photographies du constat|la note du sapiteur|l'accès au logement de l'étage|le calendrier des réunions|le carnet de croquis|la température ambiante|les documents réclamés deux fois|le permis d'échafauder",
    'humidite': "l'enduit du mur nord|la cloison de la réserve|le bas de la porte|le coffrage de la hotte|l'angle du laboratoire|le carrelage mural|la trappe de visite|le doublage en plâtre|la plinthe chauffante|le linteau de la baie|la grille d'aération|le plafond du vestiaire|le pied d'escalier|la peinture du couloir",
    'charpente': "la panne faîtière|le versant sur cour|la noue centrale|le lattis|les crochets de gouttière|la souche de cheminée|l'entrait de la deuxième ferme|le poinçon|les voliges du bas de pente|la rive ouest|la bavette de zinc|la solive d'enchevêtrure|le châssis de toit|la sablière",
    'reseaux': "la colonne montante|le robinet d'arrêt|la bonde de la douche|le collecteur de cave|le joint du lave-linge|la vanne du palier|le regard de la cour|le ballon d'eau chaude|la gaine du tableau|le raccord en plomb|le siphon de sol|le tuyau de trop-plein",
    'chiffrage': "le poste échafaudage|la dépose des doublages|la location du groupe électrogène|le traitement des bois|la reprise des peintures|l'étude de structure|le stockage du matériel|la protection du trottoir|le remplacement des isolants|la maîtrise d'oeuvre|l'option zinc naturel|la clôture de chantier",
    'dires': "la note du {date}|la météo du mois de {mois}|l'avis du technicien d'assurance|la photographie de 2016|la facture du zingueur|le courrier du voisin|la demande de sondage|la chronologie des appels|la question de l'entretien|le plan de l'étage|l'échantillon de bois|la remarque sur la ventilation",
    'destination': "l'enseigne lumineuse|le passage commun|la livraison des farines|la vitrine réfrigérée|le banc devant la porte|l'affichage des prix|la musique d'ambiance|le stationnement du triporteur|la fermeture annuelle|la vente par correspondance|le dépôt de pain|la boîte aux lettres|les odeurs de cuisson",
    'entretien': "les joints de carrelage|la porte coupe-feu|le rideau métallique|le chauffe-eau|la peinture des boiseries|les robinets de l'évier|la bouche d'aération|le nettoyage du bac à graisse|la hotte de laboratoire|l'éclairage de secours|le plancher de la réserve|les volets de la boutique",
    'finances_bail': "la provision mensuelle|le dépôt de garantie|l'indice de référence|la quittance|la taxe sur les ordures ménagères|les frais de relance|le terme de {mois}|la part d'éclairage commun|la régularisation annuelle|le droit d'enregistrement|le virement permanent",
    'assurance_bail': "l'attestation annuelle|le recours des voisins|la clause de tolérance|l'élection de domicile|la déclaration de changement de gérant|le remboursement des primes|la garantie des vitres|la visite de l'assureur|la perte partielle des lieux|la copie de la police|l'état des risques",
    'garanties': "les denrées en chambre froide|le bris d'un four|les vitrines réfrigérées|la rupture d'une canalisation|la foudre|le contenu de la caisse|l'enseigne|le véhicule de tournée|les archives comptables|le matériel confié|la fumée|la tempête|les marchandises en cours de livraison",
    'exclusions': "l'usure des joints|la rouille|les locaux fermés plus de {n} jours|les bijoux du gérant|les animaux nuisibles|le défaut de ramonage|les pénalités de livraison|le vol sans effraction|la guerre et l'émeute|les plantes en terrasse|la perte d'un marché public|le linge confié",
    'gestion_police': "la cotisation annuelle|l'avis d'échéance|le changement d'activité|la vente du fonds|la déclaration de surface|la mise en demeure de payer|le prélèvement automatique|la copie du contrat|l'ajout d'un second local|le relevé de sinistralité|la résiliation à l'échéance",
    'indemnisation': "la vétusté du mobilier|la facture d'achat|l'estimation contradictoire|l'avance sur règlement|le sauvetage des biens|la valeur de reconstruction|le recours contre le tiers|la preuve du stock|le délai de remplacement|le paiement en deux temps|la perte indirecte",
    'gestion': "le marché de l'export|la gamme des raccords|le stock d'acier|la presse n° {n}|le contrat avec un distributeur du nord|les retours de clientèle|le déménagement du magasin|la hausse de l'énergie|le catalogue en trois langues|la certification qualité|le salon de {mois}|la sous-traitance du polissage",
    'comptes': "le poste clients|la dépréciation du stock|le compte courant de la holding|l'emprunt d'équipement|les frais de déplacement|les immobilisations|le crédit d'impôt|les charges à payer|la réserve légale|la ligne « autres produits »|le loyer des bureaux|la provision pour garantie",
    'resolutions': "l'ordre du jour|la feuille de présence|le pouvoir donné à un tiers|le texte de la résolution n° {n}|la date d'envoi des convocations|le vote par correspondance|le mandat du suppléant|la rédaction de l'article {n}|la publicité légale|le quitus|le registre des mouvements",
    'gouvernance': "la délégation de signature|le plan de formation|le règlement du comité|la prévention des accidents|l'organigramme|le recrutement du responsable qualité|la charte informatique|l'intérim|les réunions du lundi|la rotation des équipes|l'accueil des apprentis|la politique de voyage",
    'faute': "la charte informatique|l'accès au serveur commercial|le salon de {mois}|la grille des remises|la clause de discrétion|l'audit interne|le repas avec un distributeur|le courriel du {date}|la remise des dossiers|l'entretien avec la direction|la clé de stockage|les objectifs de vente",
    'temps_travail': "l'agenda partagé|les trajets du lundi|le tableau de {mois}|les salons professionnels|les courriels du soir|le suivi du forfait|les jours de repos|la pause de midi|les notes d'hôtel|le relevé de badge|l'astreinte alléguée|les réunions tardives",
    'climat': "la réunion du {date}|la médiation proposée|le document de prévention|les témoignages d'anciens collègues|l'entretien d'écoute|la réorganisation du service|le partage du bureau|les mots prononcés en comité|l'enquête de satisfaction|la répartition des secteurs|le départ d'un assistant",
    'sommes': "la moyenne des salaires|l'avantage véhicule|la prime de vacances|les congés de {mois}|le barème applicable|les frais de repas|la mutuelle|le rappel sur forfait|le reçu signé|l'indemnité de trajet|la remise des documents|les intérêts",
    'procedure_prud': "la requête initiale|le calendrier des échanges|les pièces n° {n} à {n}|la demande de renvoi|la convention collective|le mandat du confrère|la demande nouvelle|l'attestation non datée|la traduction d'un courriel|l'audience du {date}",
    'actif': "le compte joint|le véhicule familial|le mobilier du salon|le bateau|les parts de la société civile|le livret des enfants|l'électroménager|les tableaux du couloir|la cave à vin|le garage loué|le plan d'épargne|les outils de jardin",
    'passif': "le prêt principal|la taxe foncière|les charges de copropriété|le crédit de la cuisine|le découvert de {mois}|l'impôt sur le revenu|la facture du couvreur|le prêt familial|les frais de scolarité|l'assurance de l'emprunt|la redevance d'amarrage",
    'reprises': "le terrain de Saint-Avelin|les fonds du livret|la donation des parents|les relevés antérieurs à 2012|la maison de famille|le profit subsistant|l'attribution préférentielle|la soulte|le lot n° {n}|les titres nominatifs|l'emploi des fonds|la valeur au jour du partage",
    'parcours': "la première radiographie|le séjour en chirurgie|les pansements à domicile|la perfusion|le fauteuil roulant prêté|la canne anglaise|le retrait des fils|la consultation de {mois}|la piqûre quotidienne|le centre de rééducation|le transport en ambulance|l'infirmière de ville",
    'examen': "la cicatrice|la flexion du genou|la marche sur les talons|l'appui sur un pied|la rotation de l'épaule|la fonte musculaire|la montée d'un escalier|la sensibilité du pied|l'accroupissement|la force de préhension|la raideur du matin|la cheville",
    'postes': "la gêne temporaire|la pratique du ski|le port de charges|les frais de podologue|l'entretien du jardin|la conduite automobile|la perte d'une saison|les séances à venir|la vie de couple|le poste aménagé|la fatigue|les randonnées en famille|le classement des périodes",
    'terrassement': "la terre végétale|le fond de fouille|le drain périphérique|le géotextile|la rampe d'accès|le talus nord|le hérisson de pierres|le puisard|le regard de visite|la tranchée des réseaux|le béton de propreté|le remblai du garage|l'étude de sol|la clôture provisoire",
    'maconnerie': "le chaînage d'angle|le linteau de la baie|l'appui de fenêtre|le mur de refend|l'arase|le joint de dilatation|le seuil du garage|l'enduit de soubassement|la réservation de la hotte|le poteau du porche|la dalle du cellier|les blocs de rive|la cage d'escalier",
    'charpente_neuve': "la ferme de pignon|le débord de toit|la noue ouest|le solin|la sortie de ventilation|l'écran de sous-toiture|la tuile de rive|la descente d'eau|le chevêtre|le plancher des combles|la trappe|la panne sablière|le liteau de départ|la lucarne",
    'menuiserie': "la porte du cellier|la baie du séjour|le vantail de service|la crémone|le seuil de l'entrée|la main courante|le châssis de la salle d'eau|la porte de garage|le tablier du volet|la quincaillerie|le joint de vitrage|la trappe de tirage|la première marche|le bloc-porte des chambres",
    'technique': "le tableau électrique|la prise du plan de travail|le collecteur|la bouche d'extraction|le radiateur du couloir|la douche de l'étage|le lave-mains|le groupe de sécurité|la liaison de terre|le thermostat|le robinet extérieur|la gaine technique|l'éclairage du porche|la nourrice",
    'finitions': "la faïence de la cuisine|le parquet des chambres|la plinthe du séjour|le joint de fractionnement|la peinture du plafond|la cloison du bureau|l'habillage de la baignoire|la barre de seuil|le doublage du garage|la niche de l'entrée|le lissage des plaques|le nettoyage des vitres|le carreau de rechange",
    'marche': "l'appel de fonds n° {n}|le planning général|l'attestation d'assurance|la retenue de garantie|la visite de préréception|l'agrément d'un sous-traitant|la levée des réserves|la notice d'entretien|le compte prorata|l'ordre de service|la modification du plan|la remise des clés|la garde du chantier",
    'connaissance': "l'annonce de vente|la peinture du sous-sol|la porte de la cave|les photographies de la visite|le débarras|l'âge de la maison|le carnet de travaux|la remise des clés|la lampe de la cave|la question posée à l'agence|les caisses entreposées|le soupirail",
    'clause': "la page {n} de l'acte|l'avant-contrat|la lecture faite par le notaire|l'état des risques|la découverte du défaut|l'usage de la cave|la qualité de profane|l'assignation tardive|l'expertise amiable|l'aménagement des combles|l'entretien annuel|la définition du vice",
    'reparation': "le devis du maçon|le trouble de jouissance|les frais de relogement|le mobilier entreposé|l'enduit à la chaux|la ventilation mécanique|le prix négocié|les frais de notaire|la perte de revenus du gîte|le traitement des bois|la location d'un box|le constat",
    'procedure_vente': "la jonction|l'audience du {date}|la médiation|la sommation|la communication du diagnostic|la note du juge|le renvoi|la constitution|la pièce n° {n}|le calendrier|l'offre du mois de {mois}",
}
CADRES = {
    'conclusions': """À propos de {o}, la partie adverse [se contredit|reste muette|change de version] d'un jeu d'écritures à l'autre.
S'agissant de {o}, il suffit de relire la pièce n° {n}.
L'argument tiré de {o} [est sans portée|ne résiste pas à l'examen|arrive bien tard].
La question de {o} avait déjà été [évoquée|réglée|soulevée] dans le courrier du {date}.
On cherche en vain, dans les écritures d'en face, un mot sur {o}.
Le débat sur {o} [détourne l'attention|n'a pas sa place ici|mérite une réponse brève].
Quant à {o}, [les deux versions s'opposent|les dates parlent d'elles-mêmes|le doute doit profiter à la concluante].
Un témoin mentionne {o}, sans [autre précision|en tirer de conséquence|donner de date].
Prétendre que le sort de {o} [expliquerait tout|suffirait à trancher] relève de la [pétition de principe|pure affirmation].
La concluante a répondu sur {o} [dès le {date}|par lettre recommandée|point par point].
Il n'est pas inutile de revenir sur {o}, que l'on présente [à tort|un peu vite] comme [décisif pour le litige|un détail].
En {mois}, un échange a porté sur {o} ; [personne n'a alors protesté|il n'a débouché sur rien|la réponse est restée évasive].""",
    'expertise': """L'examen de {o} [n'a rien révélé de particulier|appelle une remarque|a duré une vingtaine de minutes].
Une photographie de {o} figure en annexe {n}.
À proximité de {o}, l'expert note [un dépôt noirâtre|une odeur persistante|des traces de reprise ancienne|une fissure fine].
Les parties ont [longuement discuté|échangé] au sujet de {o}.
Pour {o}, l'expert retient [un état d'usage|un défaut de pose|une réparation sommaire|un vieillissement normal].
La cote relevée près de {o} s'écarte de {n} millimètres du plan.
Le conseil de la bailleresse demande de noter l'état de {o}.
Aucun document ne permet de dater {o}.
L'état de {o} [n'a pas d'incidence sur les désordres|sera repris au chapitre suivant|justifie une surveillance].
En retirant ce qui couvrait {o}, on découvre [un ancien papier peint|une cale en bois|du mortier friable].
La locataire précise avoir signalé {o} au mois de {mois}.""",
    'contrat': """Les stipulations relatives à {o} [s'appliquent dès la signature|priment sur les usages locaux|valent pour toute la durée].
Pour {o}, un écrit est nécessaire [dans tous les cas|au-delà de {petit}].
Tout différend portant sur {o} est d'abord soumis à [un échange écrit|une rencontre entre les parties].
Les frais concernant {o} sont [avancés par le demandeur|répartis par moitié|justifiés sur facture].
En ce qui concerne {o}, le silence gardé pendant {n} jours vaut [refus|accord].
Une fois l'an, les parties font le point sur {o}.
Sont assimilés à {o} les éléments [de même nature|qui en dépendent directement].
Rien, dans ce qui touche à {o}, ne [dispense d'une déclaration|limite les droits des tiers].
La preuve de {o} se fait par [tous moyens|un document daté].
Une annexe précise les règles propres à {o}.""",
    'assemblee': """Un associé s'interroge sur {o} ; il lui est répondu que [le point est suivi|une note sera diffusée|rien n'est encore arrêté].
Le président commente {o} et [annonce un bilan en {mois}|souligne les efforts accomplis|écarte tout motif d'inquiétude].
Au sujet de {o}, l'écart avec le budget est de {montant}.
La discussion sur {o} [occupe une vingtaine de minutes|est renvoyée au comité|est close sans vote].
{nom} souhaite que la question de {o} [fasse l'objet d'un suivi|soit mentionnée au procès-verbal comme sujet ouvert].
Le tableau consacré à {o} figure en page {n} du rapport.
Des précisions sont apportées sur {o}, notamment [le calendrier|les coûts|les responsables désignés].
Il est rappelé que le sujet de {o} avait déjà occupé [l'assemblée précédente|le comité de {mois}].
En réponse à une remarque sur {o}, la direction [reconnaît un retard|renvoie à l'annexe {n}|produit un document].""",
    'notaire': """Concernant {o}, les parties [s'accordent sur le principe|n'ont pas remis de justificatif|proposent des chiffres différents].
Il est tenu compte de {o} pour {montant}.
La valeur attachée à {o} sera [actualisée au jour du partage|arrêtée d'un commun accord|vérifiée par un tiers].
Le notaire a demandé, le {date}, des éléments sur {o}.
Une note de l'épouse sur {o} est [annexée|versée au dossier de l'étude].
L'époux indique que l'évaluation de {o} [ne pose pas de difficulté|devrait être revue].
Le compte établi pour {o} couvre la période de {mois} à {mois}.
Faute d'accord sur {o}, le poste est [porté pour mémoire|laissé en attente].
Il résulte de l'examen de {o} une différence de {montant} [au profit de la communauté|sans incidence sur les droits].""",
    'medical': """Le blessé évoque {o} [spontanément|à la demande de l'expert|sans insister].
Concernant {o}, l'examen est [comparable des deux côtés|sans particularité|limité par l'appréhension].
Le médecin traitant mentionne {o} dans son courrier du {date}.
La discussion sur {o} [ne soulève pas de difficulté|oppose les deux médecins|a été brève].
Il est noté une évolution favorable de {o} depuis {mois}.
Au sujet de {o}, l'expert [renvoie au tableau|ne retient pas de poste distinct|demande une pièce complémentaire].
La question de {o} a été posée par [le conseil de la victime|le médecin de l'assureur].
Les documents relatifs à {o} portent les numéros {n} et {n}.
En l'absence d'élément nouveau sur {o}, l'appréciation [reste inchangée|sera prudente].""",
    'cctp': """La fourniture et la pose de {o} [sont comprises au forfait|incluent les fixations|comprennent la dépose des protections].
L'emplacement de {o} est [indiqué au plan n° {n}|arrêté sur place avec le client|à confirmer avant commande].
Un contrôle de {o} est réalisé [à la fin de chaque semaine|avant l'intervention du lot suivant|en présence du conducteur de travaux].
Pour {o}, l'écart admis est de {n} millimètres.
Toute reprise de {o} est [effectuée sous huit jours|à la charge du lot concerné|consignée au journal de chantier].
La protection de {o} est assurée [par un film|par un platelage|jusqu'à la réception].
Les matériaux employés pour {o} proviennent [d'un même lot de fabrication|d'une carrière régionale|d'un fournisseur agréé].
Avant de traiter {o}, le support est [dépoussiéré|humidifié|vérifié à la règle].
Une réserve sur {o} n'empêche pas la poursuite [des autres tâches|du lot voisin].
Le détail de {o} fait l'objet du croquis n° {n}.
En cas de choc sur {o}, l'élément est remplacé [à l'identique|sans attendre].""",
}


# ------------------------------------------------------------------------------------------------ les 10 longs documents
# plan : (page de début, titre, thèmes) ; faits : page -> paragraphes écrits à la main (réponses attendues et faits voisins trompeurs).
LONGS = [
    {'dossier': 'DOS-L01', 'chemin': 'Procédure/Conclusions récapitulatives n° 4 - Fournées Velmorane.pdf', 'date': '2024-11-18', 'pages': 62, 'registre': 'conclusions',
     'noms': ['Mme VELMORANE', 'M. ORDEVAUX', 'Mme CALDEMONT', 'M. MARQUISAN'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VALBRUNE', 'CONCLUSIONS RÉCAPITULATIVES N° 4', 'POUR : la SARL LES FOURNÉES VELMORANE, locataire, demanderesse, ayant pour avocat Me Aubin MAUGRENON',
                'CONTRE : la SCI ORDEVAUX, bailleresse, défenderesse, ayant pour avocat Me Hortense LESTREVEL', 'PLAISE AU TRIBUNAL'],
     'plan': [(2, 'FAITS', ['exploitation', 'delivrance']), (8, 'PROCÉDURE', ['procedure_civile']), (12, 'DISCUSSION - I. LE PRÉJUDICE DE LA LOCATAIRE', ['exploitation']),
              (23, 'DISCUSSION - II. LES MANQUEMENTS DE LA BAILLERESSE', ['delivrance']), (35, 'DISCUSSION - III. LA CLAUSE RÉSOLUTOIRE', ['resolutoire']),
              (46, 'DISCUSSION - IV. LES CHARGES', ['charges']), (58, 'PAR CES MOTIFS', ['resolutoire', 'procedure_civile'])],
     'faits': {5: ["La locataire a proposé au printemps 2023 un échéancier de six mois, resté sans réponse."],
               17: ["Le sinistre a aussi fait disparaître la clientèle régulière : trois contrats de livraison passés avec des maisons de retraite ont été rompus en janvier 2023, soit une marge de 1 480 euros par mois."],
               20: ["Deux restaurateurs de la place ont suspendu leurs achats pendant l'été, puis les ont repris."],
               36: ["La SCI invoque un accord qui aurait fixé un remboursement sur douze mois ; aucun écrit ne l'établit."],
               41: ["À titre subsidiaire, si une somme restait due, la concluante demande à s'en acquitter en dix-huit mensualités égales, la première exigible un mois après la signification du jugement."],
               59: ["CONDAMNER la SCI ORDEVAUX à faire refaire la couverture et le chéneau, sous astreinte de 350 euros par jour passé le deuxième mois suivant la décision."],
               60: ["CONDAMNER la SCI ORDEVAUX à verser à la concluante 5 500 euros au titre des frais non compris dans les dépens."]}},
    {'dossier': 'DOS-L01', 'chemin': "Expertise/Rapport définitif MARQUISAN.pdf", 'date': '2024-07-05', 'pages': 120, 'registre': 'expertise',
     'noms': ['M. RIMBARDEAU', 'Mme VELMORANE', 'M. ORDEVAUX', 'Mme CALDEMONT'],
     'entete': ['RAPPORT D\'EXPERTISE JUDICIAIRE', 'Établi par M. Théodule MARQUISAN, architecte, expert près le tribunal judiciaire de Valbrune',
                'Affaire : SARL LES FOURNÉES VELMORANE c/ SCI ORDEVAUX', 'Immeuble : 14 rue des Tanneurs, Valbrune'],
     'plan': [(2, '1. MISSION ET DÉROULEMENT', ['methode']), (18, '2. CONSTATATIONS INTÉRIEURES', ['humidite']), (52, '3. RÉSEAUX', ['reseaux']),
              (68, '4. COUVERTURE ET CHARPENTE', ['charpente']), (90, '5. REMÈDES ET COÛTS', ['chiffrage']), (106, '6. DIRES ET RÉPONSES', ['dires']), (111, '7. CONCLUSIONS', ['charpente', 'dires'])],
     'faits': {26: ["Dans la réserve à farine, la mesure prise à un mètre du sol donne 41 %, valeur normale pour un local ventilé."],
               38: ["Le relevé le plus élevé se trouve derrière le four à sole, où l'humidimètre affiche 94 % à deux reprises."],
               73: ["Les chevrons n° 1 à 5, côté rue, sont sains et peuvent être conservés."],
               77: ["En revanche, les chevrons n° 6 à 11 ont perdu plus de la moitié de leur section utile ; leur remplacement ne peut attendre."],
               99: ["Pour les travaux, l'expert avait d'abord envisagé, au stade du pré-rapport, un partage par moitié entre le propriétaire et l'occupant de l'étage."],
               112: ["Tout bien pesé, l'expert propose d'imputer 65 % des désordres au propriétaire, 25 % à l'occupant de l'étage et 10 % à l'exploitante du rez-de-chaussée."]}},
    {'dossier': 'DOS-L01', 'chemin': 'Bail/Bail commercial 14 rue des Tanneurs et annexes.pdf', 'date': '2016-04-01', 'pages': 48, 'registre': 'contrat',
     'noms': ['M. ORDEVAUX', 'Mme VELMORANE'],
     'entete': ['BAIL COMMERCIAL', 'Entre la SCI ORDEVAUX, bailleur, représentée par M. Anselme ORDEVAUX', 'et la SARL LES FOURNÉES VELMORANE, preneur, représentée par Mme Solveig VELMORANE',
                'Local de 118 m² avec fournil et réserve, 14 rue des Tanneurs à Valbrune', 'Durée : neuf années à compter du 1er avril 2016'],
     'plan': [(2, 'TITRE I - DÉSIGNATION ET DESTINATION', ['destination']), (12, 'TITRE II - CESSION ET SOUS-LOCATION', ['destination', 'assurance_bail']), (18, 'TITRE III - TRAVAUX ET ENTRETIEN', ['entretien']),
              (30, 'TITRE IV - CONDITIONS FINANCIÈRES', ['finances_bail']), (37, 'TITRE V - FIN DU BAIL', ['entretien', 'assurance_bail']), (42, 'ANNEXES', ['assurance_bail', 'finances_bail'])],
     'faits': {6: ["La vente de boissons à emporter est admise si elle reste accessoire."],
               14: ["Le preneur ne pourra transmettre le bail isolément : la cession n'est permise qu'à l'acquéreur de son fonds, et le cédant reste garant pendant trois ans."],
               27: ["La réfection de la vitrine, de son cadre et de sa serrurerie incombe au preneur, même en cas de bris par un tiers non identifié."],
               24: ["Les persiennes de l'étage restent à la charge du bailleur."],
               39: ["À son départ, le preneur fera enlever à ses frais les fours et leurs socles, puis rebouchera les saignées dans la dalle."]}},
    {'dossier': 'DOS-L01', 'chemin': 'Assurance/Conditions générales Multipro Tramontel.pdf', 'date': '2021-01-01', 'pages': 90, 'registre': 'contrat',
     'noms': ['la direction des sinistres'],
     'entete': ['ASSURANCES TRAMONTEL', 'CONTRAT MULTIPRO - CONDITIONS GÉNÉRALES', 'Assurance des commerces de bouche', 'Référence du document : CG-MP-2021'],
     'plan': [(2, 'CHAPITRE 1 - LE CONTRAT', ['gestion_police']), (15, 'CHAPITRE 2 - EN CAS DE SINISTRE', ['gestion_police', 'indemnisation']), (27, 'CHAPITRE 3 - LES GARANTIES DE BIENS', ['garanties']),
              (48, 'CHAPITRE 4 - LES GARANTIES FINANCIÈRES', ['indemnisation']), (60, 'CHAPITRE 5 - LES EXCLUSIONS', ['exclusions']), (77, 'CHAPITRE 6 - LE RÈGLEMENT DES LITIGES', ['indemnisation', 'gestion_police'])],
     'faits': {21: ["En cas de vol, l'assuré alerte l'assureur dans les deux jours ouvrés et dépose plainte."],
               23: ["Pour tout autre événement, l'assuré dispose de cinq jours ouvrés à partir du moment où il en a connaissance pour prévenir l'assureur."],
               52: ["La garantie des pertes d'exploitation court pendant douze mois au plus et se calcule sur la marge brute du dernier exercice clos."],
               55: ["La garantie de la valeur vénale du fonds est acquise en cas de fermeture définitive."],
               81: ["Si l'expert de l'assuré et celui de l'assureur s'opposent, ils en désignent ensemble un troisième, dont chaque partie paie la moitié des honoraires."]}},
    {'dossier': 'DOS-L02', 'chemin': "Société/PV assemblée générale mixte 27 juin 2023.pdf", 'date': '2023-06-27', 'pages': 54, 'registre': 'assemblee',
     'noms': ['M. ORMEVAL', 'Mme HAUTRIVE', 'M. CASTAGNOL', 'Mme TASQUINEL'],
     'entete': ['ORMEVAL INDUSTRIES', 'Société par actions simplifiée au capital de 640 000 euros', "PROCÈS-VERBAL DE L'ASSEMBLÉE GÉNÉRALE MIXTE DU 27 JUIN 2023", 'Présidence de M. Philibert ORMEVAL'],
     'plan': [(2, 'I. OUVERTURE ET BUREAU', ['resolutions']), (6, 'II. RAPPORT DE GESTION', ['gestion', 'gouvernance']), (18, 'III. COMPTES ANNUELS', ['comptes']),
              (26, 'IV. QUESTIONS DES ASSOCIÉS', ['gouvernance', 'gestion']), (38, 'V. VOTE DES RÉSOLUTIONS', ['resolutions', 'comptes']), (50, 'VI. ANNEXES', ['comptes'])],
     'faits': {9: ["L'enveloppe des salaires de l'encadrement augmente de 2 %, soit 11 200 euros par mois au total."],
               11: ["Le comité a porté la rémunération du président à 14 500 euros bruts mensuels, avec effet rétroactif au 1er janvier."],
               29: ["Interrogé sur le déficit de 412 000 euros, M. ORMEVAL répond qu'il tient à l'incendie de l'atelier de Brévaloup, dont le contenu n'était pas couvert."],
               44: ["La résolution n° 7, relative au transfert du siège, est adoptée à l'unanimité."],
               47: ["La résolution n° 9, qui supprimait le droit de préemption des associés, est rejetée : il manquait 4 % des voix, Mme TASQUINEL s'étant opposée au texte."]}},
    {'dossier': 'DOS-L02', 'chemin': "Prud'hommes/Conclusions en défense Ormeval Industries.pdf", 'date': '2024-05-14', 'pages': 75, 'registre': 'conclusions',
     'noms': ['Mme HAUTRIVE', 'M. ORMEVAL', 'M. CASTAGNOL'],
     'entete': ["CONSEIL DE PRUD'HOMMES DE PORT-ORMEAU", 'Section encadrement', "CONCLUSIONS POUR LA SAS ORMEVAL INDUSTRIES, défenderesse, par Me Quitterie DAMPERNAY", 'CONTRE Mme Blandine TASQUINEL, demanderesse'],
     'plan': [(2, 'FAITS', ['faute', 'climat']), (9, 'PROCÉDURE', ['procedure_prud']), (15, 'DISCUSSION - A. LE BIEN-FONDÉ DU LICENCIEMENT', ['faute']), (32, 'DISCUSSION - B. LE CLIMAT DE TRAVAIL', ['climat']),
              (47, 'DISCUSSION - C. LES HEURES ET LE FORFAIT', ['temps_travail']), (60, 'DISCUSSION - D. LES SOMMES', ['sommes']), (71, 'PAR CES MOTIFS', ['sommes', 'procedure_prud'])],
     'faits': {19: ["La société ajoute que le téléphone professionnel lui a été rendu réinitialisé, sans aucun contact ni message, ce qui trahirait la volonté d'effacer des preuves."],
               22: ["L'ordinateur portable, lui, a été restitué en état et son contenu a pu être copié."],
               44: ["La concluante concède que les entretiens annuels de 2020 et de 2021 n'ont pas eu lieu, en raison de la désorganisation du service."],
               66: ["Subsidiairement, la concluante demande de ramener l'indemnité à trois mois de salaire."],
               73: ["À titre reconventionnel, CONDAMNER Mme TASQUINEL à payer 30 000 euros en réparation de l'atteinte portée à l'image de la société."]}},
    {'dossier': 'DOS-L02', 'chemin': 'Divorce/Projet état liquidatif Me Sauvelin.pdf', 'date': '2024-09-10', 'pages': 44, 'registre': 'notaire',
     'noms': ['Mme TASQUINEL', 'M. TASQUINEL'],
     'entete': ['PROJET D\'ÉTAT LIQUIDATIF', 'Dressé par Me Barnabé SAUVELIN, notaire à Port-Ormeau', 'Époux Régis TASQUINEL et Blandine née CORVILLAC', 'Mariage célébré le 14 juin 2008'],
     'plan': [(2, 'PREMIÈRE PARTIE - EXPOSÉ ET BIENS PROPRES', ['reprises']), (12, 'DEUXIÈME PARTIE - ACTIF', ['actif']), (23, 'TROISIÈME PARTIE - COMPTES ENTRE ÉPOUX', ['reprises', 'passif']),
              (31, 'QUATRIÈME PARTIE - PASSIF', ['passif']), (38, 'CINQUIÈME PARTIE - POINTS RÉSERVÉS', ['actif', 'reprises'])],
     'faits': {6: ["Les parents de l'époux ont offert le voilier en 2015 ; aucun compte n'est à faire de ce chef."],
               9: ["La véranda ayant été payée avec les fonds reçus par l'épouse de sa grand-mère, la communauté lui doit récompense pour 38 700 euros."],
               18: ["L'appartement de Corbeviane est loué 890 euros par mois depuis septembre 2022."],
               26: ["M. TASQUINEL, resté seul dans la villa depuis le 1er février 2023, est débiteur d'une indemnité d'occupation de 1 150 euros par mois."],
               40: ["Il est réservé que l'époux n'a pas porté à l'inventaire sa collection de montres anciennes, que l'épouse évalue à plus de 25 000 euros."]}},
    {'dossier': 'DOS-L03', 'chemin': 'Accident/Rapport expertise médicale Dr Vantadour.pdf', 'date': '2024-02-22', 'pages': 40, 'registre': 'medical',
     'noms': ['M. PÉLISSANDRE'],
     'entete': ['RAPPORT D\'EXPERTISE MÉDICALE', 'Dr Isaure VANTADOUR, médecin expert', 'Victime : M. Gaspard PÉLISSANDRE, né en 1984, guide de moyenne montagne', "Accident du 21 avril 2023"],
     'plan': [(2, 'I. RAPPEL DES FAITS ET SOINS', ['parcours']), (11, 'II. ÉTAT ANTÉRIEUR', ['parcours', 'examen']), (14, 'III. EXAMEN', ['examen']), (23, 'IV. DISCUSSION', ['postes']),
              (33, 'V. ÉVALUATION', ['postes']), (38, 'VI. CONCLUSIONS', ['postes'])],
     'faits': {8: ["Le plâtre a été retiré le 30 juin 2023, puis remplacé par une chaussure de marche rigide."],
               12: ["La victime signale une hernie discale opérée en 2011, guérie sans séquelle et étrangère aux suites du choc."],
               25: ["Les lésions n'évoluant plus, la date de consolidation est fixée au 18 novembre 2023."],
               34: ["Le préjudice esthétique est évalué à 2 sur 7 en raison des cicatrices de la jambe."],
               36: ["Les souffrances endurées sont cotées 4,5 sur 7, compte tenu des deux opérations et de la longueur des soins."]}},
    {'dossier': 'DOS-L03', 'chemin': 'Construction/Contrat de construction et descriptif technique.pdf', 'date': '2021-09-14', 'pages': 150, 'registre': 'cctp',
     'noms': ['le conducteur de travaux', "le maître d'ouvrage"],
     'entete': ['CONTRAT DE CONSTRUCTION DE MAISON INDIVIDUELLE', 'MAISONS DU GUÉ BLANC SAS', "Maîtres d'ouvrage : M. Gaspard PÉLISSANDRE et Mme Éléonore PÉLISSANDRE", 'Terrain : lot 7, chemin des Aubiers, Corbeviane', 'NOTICE DESCRIPTIVE ET CLAUSES TECHNIQUES'],
     'plan': [(2, 'CHAPITRE A - TERRASSEMENT ET FONDATIONS', ['terrassement']), (38, 'CHAPITRE B - MAÇONNERIE', ['maconnerie']), (62, 'CHAPITRE C - CHARPENTE ET COUVERTURE', ['charpente_neuve']),
              (82, 'CHAPITRE D - MENUISERIES', ['menuiserie']), (100, 'CHAPITRE E - LOTS TECHNIQUES', ['technique']), (120, 'CHAPITRE F - FINITIONS', ['finitions']), (134, 'CHAPITRE G - CLAUSES DU MARCHÉ', ['marche'])],
     'faits': {21: ["Sous le garage, l'ancrage peut être limité à 0,80 m, le sol y étant rocheux."],
               33: ["En présence d'argiles gonflantes, les semelles filantes sont descendues à 1,40 m sous le terrain fini."],
               85: ["Au sud et à l'ouest, les fenêtres sont en double vitrage 4/16/4."],
               88: ["Sur la façade nord, les châssis reçoivent un triple vitrage à faible émissivité."],
               137: ["En cas de retard de paiement du client, un intérêt de 1 % par mois est dû."],
               141: ["Chaque jour de retard de livraison donne lieu à une pénalité égale à 1/2500 du prix convenu, sans mise en demeure."]}},
    {'dossier': 'DOS-L03', 'chemin': 'Vente/Conclusions en défense Roqueblave.pdf', 'date': '2024-10-03', 'pages': 86, 'registre': 'conclusions',
     'noms': ['M. ROQUEBLAVE', 'M. PÉLISSANDRE', 'Mme PÉLISSANDRE'],
     'entete': ['TRIBUNAL JUDICIAIRE DE CORBEVIANE', 'CONCLUSIONS EN DÉFENSE N° 2', 'POUR : M. Casimir ROQUEBLAVE, vendeur, par Me Séverin COURTANVAUX', 'CONTRE : les époux PÉLISSANDRE, acquéreurs'],
     'plan': [(2, 'FAITS', ['connaissance']), (10, 'PROCÉDURE', ['procedure_vente']), (16, 'DISCUSSION - I. UN DÉFAUT CONNU DES ACQUÉREURS', ['connaissance']), (34, 'DISCUSSION - II. LA CLAUSE DE NON-GARANTIE', ['clause']),
              (47, "DISCUSSION - III. LES TIERS", ['procedure_vente', 'clause']), (55, 'DISCUSSION - IV. LES SOMMES', ['reparation']), (81, 'PAR CES MOTIFS', ['reparation'])],
     'faits': {6: ["Le concluant a habité la maison de 2009 à 2022 et y a élevé ses enfants."],
               22: ["Les acquéreurs sont descendus à la cave à trois reprises avant de signer, la dernière fois accompagnés d'un maçon de leur connaissance."],
               49: ["Si une faute d'information était retenue, elle serait celle de l'intermédiaire : le concluant appelle en garantie l'AGENCE DES TROIS LAVOIRS, qui a rédigé l'annonce."],
               63: ["Le devis de cuvelage produit par les demandeurs, de 48 600 euros, concerne toute l'emprise du bâtiment."],
               83: ["À titre infiniment subsidiaire, LIMITER la diminution du prix à 22 000 euros."]}},
]


# ------------------------------------------------------------------------------------------------ pièces écrites à la main
# (dossier, chemin, date, nature, forme, texte) ; forme : txt (courriel, Word), pdf (paginée), scan (paginée, bruit de lecture) ; \f = page suivante.
PIECES = [
    # ================================ DOS-L01, bail, sinistre, cession ================================
    ('DOS-L01', 'Bail/Acte Torbéchet 26-09-2024.pdf', '2024-09-26', 'document', 'pdf',
     """L'AN DEUX MILLE VINGT-QUATRE ET LE VINGT-SIX SEPTEMBRE
Me Ysaline TORBÉCHET, commissaire de justice à Valbrune, agissant à la requête de la SCI ORDEVAUX, a signifié à la SARL LES FOURNÉES VELMORANE, en son local du 14 rue des Tanneurs, l'acte dont la teneur suit.
Le requérant donne congé pour le 31 mars 2025, date d'expiration du bail, et refuse le renouvellement.
\fConformément au code de commerce, le requérant offre une indemnité d'éviction de 84 500 euros, tous chefs confondus.
Le preneur qui entend contester devra saisir le tribunal avant l'expiration d'un délai de deux ans.
Coût de l'acte : 214,30 euros."""),
    ('DOS-L01', 'Courriels/2022-11-14 plafond du fournil.eml', '2022-11-14', 'email_received', 'txt',
     """De : Solveig VELMORANE <solveig@fournees-velmorane.test>
À : Me MAUGRENON <maugrenon@cabinet-maugrenon.test>
Objet : catastrophe au fournil
Maître, ce matin à 5 h 40, en allumant les fours, j'ai vu l'eau dégouliner du plafond sur le pétrin et sur les sacs. J'ai coupé le courant et prévenu M. Ordevaux, qui n'a pas décroché.
J'ai pris des photos avec mon téléphone. Que dois-je faire en premier ?"""),
    ('DOS-L01', 'Assurance/Courrier Tramontel réf SIN-22-7741.pdf', '2023-02-08', 'document', 'pdf',
     """ASSURANCES TRAMONTEL - Direction des sinistres
Nos références : SIN-22-7741
Madame, nous avons étudié votre déclaration du 16 novembre 2022.
Il ressort de la visite de notre technicien que les eaux sont entrées par une toiture laissée sans soin depuis des années. Or le contrat écarte les dommages provenant d'un défaut d'entretien de l'immeuble.
En conséquence, nous ne pouvons donner une suite favorable à votre demande et classons le dossier.
Veuillez agréer, Madame, nos salutations distinguées."""),
    ('DOS-L01', 'Travaux/Devis Brissolier DV-2023-118.pdf', '2023-03-20', 'document', 'pdf',
     """SAS BRISSOLIER BÂTIMENT - Devis n° DV-2023-118
Chantier : 14 rue des Tanneurs, Valbrune. Client : SCI ORDEVAUX.
1. Échafaudage et protections : 4 120,00 euros
2. Remplacement des bois atteints et des voliges : 17 860,00 euros
3. Chéneau, descente et zinguerie : 6 940,00 euros
Total hors taxes : 28 920,00 euros
Il faut compter sept semaines à partir de l'ouverture, hors intempéries. Le présent devis reste valable trois mois."""),
    ('DOS-L01', 'Pièces adverses et témoins/Attestation Trévidour.pdf', '2023-04-11', 'document', 'pdf',
     """ATTESTATION
Je soussignée Maïlys TRÉVIDOUR, apprentie, née le 2 mars 2004, atteste des faits suivants dont j'ai été personnellement témoin.
De novembre à février, nous avons jeté des pétrins entiers parce que l'eau tombait dans la pâte. Certains jours, il n'y avait plus rien à mettre en rayon à dix heures.
Je sais que cette attestation est destinée à être produite en justice."""),
    ('DOS-L01', 'Bail/Lettre SCI Ordevaux 03-06-2021.pdf', '2021-06-03', 'document', 'pdf',
     """SCI ORDEVAUX
Madame, vous m'avez demandé mon accord pour poser un conduit d'extraction en façade.
L'immeuble est visible depuis l'église et je tiens à son aspect. Je ne donnerai donc pas mon autorisation, ni pour ce tracé, ni pour un autre qui passerait côté place.
Une sortie par la cour pourrait être étudiée si un architecte me présente un plan.
Anselme ORDEVAUX, gérant"""),
    ('DOS-L01', "Cession/Lettre d'intention Quervaine.docx", '2024-04-02', 'document', 'txt',
     """LETTRE D'INTENTION
La SAS PÉTRIN DU LAC, représentée par M. Tancrède QUERVAINE, confirme son intérêt pour le fonds de boulangerie du 14 rue des Tanneurs, au prix de 236 000 euros.
Cette intention devient ferme si la banque nous accorde un prêt de 190 000 euros avant le 15 juin 2024. À défaut, chacun reprend sa liberté.
Une période d'accompagnement de six semaines par la cédante est souhaitée."""),
    ('DOS-L01', 'Courriels/2024-03-07 chiffres du cabinet Chiffrelin.eml', '2024-03-07', 'email_received', 'txt',
     """De : Cabinet CHIFFRELIN <dossiers@cabinet-chiffrelin.test>
À : Me MAUGRENON <maugrenon@cabinet-maugrenon.test>
Objet : comparaison des exercices
Maître, comme convenu : le chiffre d'affaires recule de 27 % entre l'exercice 2022 et l'exercice 2023, à périmètre constant.
La masse salariale n'a presque pas bougé, ce qui explique la perte. Je vous transmettrai les balances signées en fin de semaine."""),
    ('DOS-L01', 'Courriels/2024-10-21 proposition officieuse Lestrevel.eml', '2024-10-21', 'email_received', 'txt',
     """De : Me Hortense LESTREVEL <h.lestrevel@lestrevel-avocat.test>
Objet : Velmorane / Ordevaux - confidentiel
Mon cher confrère, sous la foi du palais : si votre cliente rend les clés avant la fin du mois de janvier, le mien abandonne tous les loyers en retard et ne demande rien pour les fours.
Au-delà, la position reste celle des écritures. Votre bien dévouée."""),
    ('DOS-L01', "Bail/État des lieux d'entrée 2016.pdf", '2016-04-01', 'document', 'pdf',
     """ÉTAT DES LIEUX D'ENTRÉE dressé contradictoirement le 1er avril 2016
Boutique : sol carrelé, deux carreaux fendus près de la caisse. Vitrine sans défaut.
Arrière-boutique : évier en grès, robinetterie récente.
\fFournil : plafond repeint, aucune trace d'eau. Hotte absente.
Cave : le monte-charge ne fonctionne pas, moteur déposé ; le bailleur n'a pas pris d'engagement de le réparer.
Clés remises : quatre."""),
    ('DOS-L01', 'Bail/Refacturation impôts locaux 2023.pdf', '2023-11-06', 'document', 'pdf',
     """SCI ORDEVAUX - Appel complémentaire
Taxe foncière 2023, immeuble du 14 rue des Tanneurs : 5 380,00 euros
Quote-part du local commercial (42 %) : 2 259,60 euros
À régler avant le 30 novembre 2023."""),
    ('DOS-L01', 'Travaux/Facture Séchabelle SB-4406.pdf', '2022-12-19', 'document', 'pdf',
     """SÉCHABELLE LOCATION - Facture n° SB-4406
Location de deux déshumidificateurs du 16 novembre au 16 décembre 2022 : 612,00 euros
Livraison et reprise : 85,00 euros
Total toutes taxes comprises : 836,40 euros
Réglée par carte le 19 décembre 2022."""),
    ('DOS-L01', 'Procédure/Ordonnance de référé 14-09-2023.pdf', '2023-09-14', 'document', 'pdf',
     """TRIBUNAL JUDICIAIRE DE VALBRUNE - ORDONNANCE DE RÉFÉRÉ DU 14 SEPTEMBRE 2023
Désignons M. Théodule MARQUISAN en qualité d'expert, avec mission de décrire les désordres, d'en rechercher les causes et d'en chiffrer les remèdes.
Fixons à 3 200 euros la provision à consigner par la SARL LES FOURNÉES VELMORANE avant le 15 octobre 2023.
Réservons les dépens."""),
    ('DOS-L01', 'Bail/Extrait registre SCI Ordevaux.pdf', '2023-05-02', 'document', 'pdf',
     """EXTRAIT D'IMMATRICULATION - document fictif
Dénomination : SCI ORDEVAUX. Capital : 1 500 euros.
Identifiant d'essai : 000 417 220 RCS VALBRUNE
Gérant : ORDEVAUX Anselme. Associées : ORDEVAUX Lucile, ORDEVAUX Faustine.
Siège : 3 impasse du Beffroi, Valbrune."""),
    # -- jugement
    ('DOS-L01', 'Bail/Acte Torbéchet 12-10-2023.pdf', '2023-10-12', 'document', 'pdf',
     """L'an deux mille vingt-trois et le douze octobre, à la requête de la SCI ORDEVAUX, commandement est fait à la SARL LES FOURNÉES VELMORANE de payer dans le mois :
Loyers de juillet, août et septembre 2023, provisions comprises : 9 360,00 euros
Coût du présent acte : 168,12 euros
Faute de paiement, la requérante se prévaudra de la clause résolutoire insérée au bail."""),
    ('DOS-L01', 'Courriels/2023-01-05 discussion palier.eml', '2023-01-05', 'email_received', 'txt',
     """De : Solveig VELMORANE <solveig@fournees-velmorane.test>
Objet : mon voisin
Maître, j'ai croisé Octave Rimbardeau dans l'escalier. Il admet avoir laissé déborder sa baignoire deux fois en novembre, et sa machine à laver fuirait aussi.
Il m'a demandé de ne pas en faire une histoire. Je lui ai répondu que je vous en parlerais."""),
    ('DOS-L01', 'Travaux/Note Caldemont n° 2.pdf', '2022-12-02', 'document', 'pdf',
     """Ludivine CALDEMONT, architecte - Note n° 2
Visite du 1er décembre 2022. Le plafond fléchit de trois centimètres au droit du laboratoire.
Tant que les étais ne sont pas en place, personne d'autre que le personnel ne doit franchir le comptoir. La vente peut continuer devant.
Pose des étais prévue par l'entreprise Brissolier."""),
    ('DOS-L01', 'Banque/Courrier Caisse du Beffroi 11-03-2024.pdf', '2024-03-11', 'document', 'pdf',
     """CAISSE DU BEFFROI - Agence de Valbrune
Madame, votre autorisation de découvert de 15 000 euros prendra fin le 30 avril 2024 et ne sera pas prolongée.
Passé ce terme, les prélèvements présentés sans provision seront rejetés.
Votre conseillère reste à votre disposition pour étudier un crédit amortissable."""),
    ('DOS-L01', 'Bail/Avenant n° 1.pdf', '2018-05-15', 'document', 'pdf',
     """AVENANT N° 1 AU BAIL COMMERCIAL
Entre la SCI ORDEVAUX et la SARL LES FOURNÉES VELMORANE, il est convenu ce qui suit.
Le preneur pourra, à titre accessoire, exercer une activité de petite restauration, dans la limite de seize places assises et sans friture.
Les autres clauses sont inchangées. Fait à Valbrune le 15 mai 2018."""),
    ('DOS-L01', 'Courriels/2023-04-18 lettre de Perrine.eml', '2023-04-18', 'email_received', 'txt',
     """De : Perrine GALTAUBER <perrine.galtauber@courrier.test>
À : Solveig VELMORANE <solveig@fournees-velmorane.test>
Objet : ma décision
Solveig, je quitterai mon poste de vendeuse le 17 mai. L'odeur de moisi me donne des maux de tête tous les jours et mon médecin me conseille de changer d'air.
Je suis triste de vous laisser, vous et Maïlys."""),
    ('DOS-L01', 'Courriels/2024-06-11 Pétrin du Lac.eml', '2024-06-11', 'email_received', 'txt',
     """De : Tancrède QUERVAINE <t.quervaine@petrin-du-lac.test>
Objet : suite de nos échanges
Chère Madame, après réflexion, nous nous installerons place du Vieux-Marché, dans un local sans travaux. L'état du plafond et le procès en cours nous ont fait peur.
Je vous souhaite de trouver un repreneur rapidement."""),
    ('DOS-L01', 'Assurance/Compte rendu de visite Polixène Conseil.pdf', '2022-12-09', 'document', 'pdf',
     """POLIXÈNE CONSEIL, missionné par ASSURANCES TRAMONTEL
Visite du 6 décembre 2022 en présence de Mme VELMORANE ; propriétaire absent.
Le chéneau est percé en trois endroits et n'a pas été repris depuis longtemps : c'est par là que la pluie du 13 novembre s'est introduite.
Dommages relevés : plafond, deux sacs de farine, un pétrin à réviser."""),
    ('DOS-L01', 'Divers/Arrêté municipal terrasse 2024.pdf', '2024-04-22', 'document', 'pdf',
     """VILLE DE VALBRUNE - Occupation du domaine public
La SARL LES FOURNÉES VELMORANE est autorisée à installer six tables et douze sièges devant le 14 rue des Tanneurs, du 1er mai au 30 septembre 2024.
L'ensemble sera rangé chaque soir à 21 h 30 au plus tard, un passage d'un mètre quarante étant maintenu pour les piétons."""),
    ('DOS-L01', 'Notes du cabinet/Note interne Tramontel.docx', '2024-01-16', 'document', 'txt',
     """NOTE INTERNE - VELMORANE / TRAMONTEL
La prescription de deux ans a recommencé à courir avec le refus de la compagnie. Il faut donc assigner au plus tard le 7 février 2025, sauf nouvel acte interruptif.
À faire : préparer le projet d'assignation, demander la copie signée des conditions particulières."""),
    ('DOS-L01', 'Courriels/2024-09-30 message de M. Ordevaux.eml', '2024-09-30', 'email_received', 'txt',
     """De : Anselme ORDEVAUX <anselme@sci-ordevaux.test>
À : Solveig VELMORANE <solveig@fournees-velmorane.test>
Objet : le local
Madame, autant être franc : ma fille Faustine termine ses études et compte ouvrir son cabinet dentaire au rez-de-chaussée. Les plans sont déjà dessinés.
Il n'y a rien de personnel contre vous."""),
    ('DOS-L01', 'Bail/Avis de révision 2022.pdf', '2022-04-01', 'document', 'pdf',
     """SCI ORDEVAUX - Avis de révision
En application de l'indice des loyers commerciaux, le loyer annuel hors taxes passe de 31 200,00 euros à 33 072,00 euros à compter du 1er avril 2022.
Soit un terme mensuel de 2 756,00 euros, hors provision pour charges."""),
    ('DOS-L01', 'Travaux/Facture Moulins Aubrelac MA-22-0913.pdf', '2022-11-28', 'document', 'pdf',
     """MOULINS AUBRELAC - Facture n° MA-22-0913
Remplacement de 38 sacs de farine de tradition : 1 197,00 euros
Remplacement de 6 sacs de farine de seigle : 204,00 euros
Total hors taxes : 1 401,00 euros. Échéance au 28 décembre 2022."""),
    ('DOS-L01', 'Expertise/Convocation Marquisan réunion 3.pdf', '2024-02-09', 'document', 'pdf',
     """Théodule MARQUISAN, expert judiciaire
Mesdames, Messieurs, la troisième réunion d'expertise aura lieu le mardi 12 mars 2024 à 14 h 15, sur place.
Objet : dépose d'une partie du plafond et examen de la charpente. Prévoir une échelle de cinq mètres.
Merci de me signaler toute indisponibilité."""),
    ('DOS-L01', 'Travaux/Constat Torbéchet 18-11-2022.pdf', '2022-11-18', 'document', 'pdf',
     """PROCÈS-VERBAL DE CONSTAT DU 18 NOVEMBRE 2022
À la requête de la SARL LES FOURNÉES VELMORANE, je me suis transportée au 14 rue des Tanneurs.
J'ai compté onze auréoles au plafond du fournil, la plus grande mesurant 1,70 mètre. L'eau goutte dans quatre seaux.
Douze photographies sont annexées au présent procès-verbal."""),
    # -- scans, réglage
    ('DOS-L01', 'Numérisations/Scan_0231.pdf', '2022-11-15', 'document', 'scan',
     """Plomberie Jaubertin - BON D'INTERVENTION
Date : 15 novembre 2022. Lieu : boulangerie, rue des Tanneurs.
Recherche de fuite sur le réseau du rez-de-chaussée. Mise en pression pendant une heure, aucune baisse constatée.
Conclusion du technicien : les tuyaux du magasin ne sont pas en cause, l'eau arrive de plus haut.
Déplacement et main-d'oeuvre : 132,00 euros. Signature du client."""),
    ('DOS-L01', 'Numérisations/Scan_0244.pdf', '2020-06-08', 'document', 'scan',
     """Valbrune, le 8 juin 2020
Chère Madame Velmorane,
Avec la fermeture des marchés, je sais que les temps sont durs. Je vous fais grâce des loyers d'avril et de mai 2020, que vous n'aurez pas à rembourser.
Continuez votre bon pain. Bien à vous, Anselme Ordevaux"""),
    ('DOS-L01', 'Numérisations/Scan_0198.pdf', '2016-04-01', 'document', 'scan',
     """REÇU
Je soussigné Anselme ORDEVAUX, gérant de la SCI, reconnais avoir reçu de Mme Solveig VELMORANE un chèque de 7 800 euros à titre de dépôt de garantie pour le local du 14 rue des Tanneurs.
Cette somme sera rendue en fin de bail, sous déduction des réparations locatives.
Fait à Valbrune le 1er avril 2016"""),
    ('DOS-L01', 'Numérisations/Scan_0307.pdf', '2023-01-24', 'document', 'scan',
     """SERVICE D'HYGIÈNE ALIMENTAIRE - Rapport de contrôle
Établissement visité le 24 janvier 2023 à 9 heures.
Moisissures au plafond du laboratoire, au-dessus du plan de travail. Produits finis correctement protégés.
Le service demande de cesser toute fabrication dans la partie arrière jusqu'à la remise en état du plafond.
Une nouvelle visite sera faite sans préavis."""),
    # -- scans, jugement
    ('DOS-L01', 'Numérisations/Scan_0112.pdf', '1998-07-01', 'document', 'scan',
     """BAIL du 1er juillet 1998
Entre M. Honoré ORDEVAUX, propriétaire, et M. Lazare PINCEBOURG, cordonnier.
Le locataire occupera le rez-de-chaussée pour son métier de cordonnerie. Le toit sera entretenu par le propriétaire, qui le fera visiter tous les deux ans.
Loyer : quatre mille francs par mois."""),
    ('DOS-L01', 'Numérisations/Scan_0265.pdf', '2022-11-14', 'document', 'scan',
     """SAPEURS-POMPIERS DE VALBRUNE - Compte rendu d'intervention
Appel reçu le 14 novembre 2022 à 6 h 12. Boulangerie, eau au plafond.
Action : épuisement de l'eau au sol, mise hors tension du tableau du fournil, perçage d'un trou dans le plafond pour le vider.
Pas de blessé. Fin d'intervention à 7 h 50."""),
    ('DOS-L01', 'Numérisations/Scan_0319.pdf', '2023-09-04', 'document', 'scan',
     """RAMONAGE BOUTEVIN - Certificat
Conduit du four à sole ramoné le 4 septembre 2023.
Observation : le conduit est fissuré sous le toit, ne pas utiliser le four à bois avant tubage.
Prochain passage conseillé dans douze mois."""),
    # ================================ DOS-L02, licenciement, société, divorce ================================
    ('DOS-L02', 'Travail/Courrier RH 19-06-2023.pdf', '2023-06-19', 'document', 'pdf',
     """ORMEVAL INDUSTRIES - Lettre recommandée avec avis de réception
Madame, à la suite de notre entretien du 9 juin, nous vous notifions votre licenciement pour faute grave.
Le 3 mai 2023, vous avez transmis le fichier des tarifs et des remises à la société KERBRUME NÉGOCE, notre concurrente directe.
\fCette conduite rend impossible votre maintien dans l'entreprise. La rupture prend effet à l'envoi de cette lettre, sans préavis ni indemnité de licenciement.
Vous pouvez demander des précisions sur ces motifs dans les quinze jours.
Clémence HAUTRIVE, directrice des ressources humaines"""),
    ('DOS-L02', 'Courriels/2023-04-24 transfert Ormeval Hautrive.eml', '2023-04-24', 'email_received', 'txt',
     """De : Philibert ORMEVAL <p.ormeval@ormeval-industries.test>
À : Clémence HAUTRIVE <c.hautrive@ormeval-industries.test>
Objet : B.T.
Clémence, elle vote contre moi à chaque comité. Trouvez-moi un motif avant l'été, je ne veux plus la voir à la rentrée.
On en parle de vive voix, pas par écrit."""),
    ('DOS-L02', 'Travail/Attestation Castagnol.pdf', '2023-09-28', 'document', 'pdf',
     """ATTESTATION DE TÉMOIN
Je soussigné Firmin CASTAGNOL, ancien chef de secteur, atteste ce qui suit.
En réunion du lundi, M. Ormeval la traitait de « poids mort » devant toute l'équipe et lui coupait la parole. Elle sortait souvent en larmes.
J'ai quitté l'entreprise en juillet 2023 pour une autre région et n'ai aucun litige avec elle."""),
    ('DOS-L02', 'Travail/Avis Dr Perrastier.pdf', '2023-03-13', 'document', 'pdf',
     """SERVICE DE SANTÉ AU TRAVAIL - Dr Odile PERRASTIER
Salariée vue le 13 mars 2023 à sa demande.
Apte avec aménagement : pas plus de deux nuits hors du domicile par semaine, et pas de conduite de plus de trois heures d'affilée.
À revoir dans quatre mois."""),
    ('DOS-L02', "Société/Pacte d'associés 2017.pdf", '2017-10-05', 'document', 'pdf',
     """PACTE D'ASSOCIÉS - ORMEVAL INDUSTRIES
Article 4. Les associés s'informent chaque semestre de la marche des affaires.
\fArticle 8. L'associé salarié dont le contrat prend fin s'oblige à céder ses titres à la holding, qui les paiera 70 % de leur valeur si la rupture résulte d'une faute, et leur pleine valeur dans les autres cas.
Article 9. Le désaccord sur la valeur est tranché par un expert désigné en commun."""),
    ('DOS-L02', 'Courriels/2023-02-19 Régis logements.eml', '2023-02-19', 'email_received', 'txt',
     """De : Régis TASQUINEL <regis.tasquinel@courrier.test>
À : Blandine TASQUINEL <blandine.tasquinel@courrier.test>
Objet : on fait simple
Blandine, je garde la villa de Port-Ormeau et tu prends l'appartement de Corbeviane, locataire compris. Pour le reste on se débrouille sans juge.
Réponds-moi avant dimanche."""),
    ('DOS-L02', 'Divorce/Ordonnance mesures provisoires.pdf', '2023-07-04', 'document', 'pdf',
     """TRIBUNAL JUDICIAIRE DE PORT-ORMEAU - Juge aux affaires familiales
Ordonnance sur mesures provisoires du 4 juillet 2023
Disons que l'autorité parentale est exercée en commun.
Fixons la résidence d'Elouan et de Margaux au domicile de la mère, le père les accueillant une fin de semaine sur deux et la moitié des vacances.
\fAttribuons à l'époux la jouissance de la villa, à titre onéreux.
Fixons à 640 euros par mois et par enfant la contribution du père, indexée chaque année."""),
    ('DOS-L02', 'Divorce/Relevé Prévoyance Aubépine.pdf', '2023-01-31', 'document', 'pdf',
     """PRÉVOYANCE AUBÉPINE - Contrat d'assurance-vie n° AV-60-1182
Titulaire : Régis TASQUINEL. Situation au 31 janvier 2023.
Valeur au 1er janvier 2023 : 71 340 euros
9 janvier 2023, rachat partiel demandé par le titulaire : 46 000 euros
Valeur au 31 janvier 2023 : 25 512 euros"""),
    ('DOS-L02', 'Société/Lettre du commissaire aux comptes.pdf', '2023-06-12', 'document', 'pdf',
     """LORMEAU-VIETTE AUDIT, commissaire aux comptes
Monsieur le Président, malgré nos demandes, nous n'avons reçu ni l'inventaire de l'atelier de Brévaloup ni le contrat de prêt accordé à votre holding.
Dans ces conditions, nous sommes dans l'impossibilité de certifier les comptes clos le 31 décembre 2022.
Notre rapport en fera état devant l'assemblée."""),
    ('DOS-L02', 'Courriels/2023-08-30 Fonderies Malvaux.eml', '2023-08-30', 'email_received', 'txt',
     """De : Achats FONDERIES MALVAUX <achats@fonderies-malvaux.test>
À : ORMEVAL INDUSTRIES <commandes@ormeval-industries.test>
Objet : commandes de rentrée
Bonjour, nous suspendons nos achats jusqu'à nouvel ordre. Nous travaillions avec Mme Tasquinel depuis onze ans et personne ne nous a prévenus de son remplacement.
Copie à l'intéressée pour information."""),
    ('DOS-L02', 'Travail/Contrat de travail 2011.pdf', '2011-09-01', 'document', 'pdf',
     """CONTRAT DE TRAVAIL À DURÉE INDÉTERMINÉE
Mme Blandine TASQUINEL est engagée à compter du 1er septembre 2011 comme responsable des ventes, statut cadre.
\fSa rémunération annuelle brute est fixée à 46 800 euros, versée en douze mensualités.
Période d'essai : quatre mois. Lieu de travail : Port-Ormeau."""),
    ('DOS-L02', 'Travail/Reçu pour solde de tout compte.pdf', '2023-06-30', 'document', 'pdf',
     """REÇU POUR SOLDE DE TOUT COMPTE - ORMEVAL INDUSTRIES
Salaire du 1er au 19 juin 2023 : 4 116,66 euros
Congés payés restants, 23 jours : 6 902,14 euros
Total net versé par virement : 8 604,27 euros
Document adressé par la poste le 30 juin 2023."""),
    ('DOS-L02', 'Société/Statuts mis à jour 2021.pdf', '2021-12-15', 'document', 'pdf',
     """STATUTS D'ORMEVAL INDUSTRIES, mis à jour le 15 décembre 2021
Article 6. Le capital de 640 000 euros est divisé en 6 400 actions de 100 euros.
Article 7. Répartition : TASQ PARTICIPATIONS 4 480 actions ; Mme TASQUINEL 1 088 actions ; M. CASTAGNOL 832 actions.
Article 12. La société est dirigée par un président nommé pour quatre ans."""),
    ('DOS-L02', 'Travail/Convocation du 26-05-2023.pdf', '2023-05-26', 'document', 'pdf',
     """ORMEVAL INDUSTRIES - remise en main propre
Madame, nous envisageons à votre égard une sanction pouvant aller jusqu'à la rupture du contrat.
Vous êtes convoquée à un entretien préalable le vendredi 9 juin 2023 à 16 h 30, salle des Écluses.
Vous pourrez vous faire assister par une personne de votre choix appartenant au personnel."""),
    # -- jugement
    ('DOS-L02', 'Courriels/2023-02-27 part variable.eml', '2023-02-27', 'email_received', 'txt',
     """De : Clémence HAUTRIVE <c.hautrive@ormeval-industries.test>
À : Blandine TASQUINEL <b.tasquinel@ormeval-industries.test>
Objet : votre part variable
Blandine, la part variable de l'exercice 2022 ne sera pas versée : le président estime que l'objectif de marge n'est pas atteint. Il s'agissait de 9 400 euros.
Je suis désolée, la décision ne m'appartient pas."""),
    ('DOS-L02', 'Travail/Note remise le 26-05-2023.pdf', '2023-05-26', 'document', 'pdf',
     """ORMEVAL INDUSTRIES
Madame, dans l'attente de la suite donnée à la procédure, vous êtes mise à pied à titre conservatoire à compter de ce jour.
Votre badge sera désactivé à 18 heures et vos dossiers seront repris par M. Castagnol.
Cette période ne sera pas rémunérée si la faute est retenue."""),
    ('DOS-L02', 'Travail/Courrier RH 27-06-2023.pdf', '2023-06-27', 'document', 'pdf',
     """ORMEVAL INDUSTRIES
Madame, votre contrat comporte une clause de non-concurrence d'une durée de douze mois.
Nous vous informons que la société renonce à son application. Vous êtes libre de tout engagement à ce titre, et aucune contrepartie financière ne vous sera donc versée.
Nous vous rappelons cependant votre devoir de discrétion."""),
    ('DOS-L02', 'Courriels/2023-05-12 informatique journaux.eml', '2023-05-12', 'email_received', 'txt',
     """De : Support technique <support@ormeval-industries.test>
À : Blandine TASQUINEL <b.tasquinel@ormeval-industries.test>
Objet : votre demande n° 5520
Bonjour, j'ai regardé les journaux : votre boîte aux lettres a été ouverte le 10 mai à 23 h 12 depuis le poste de la présidence, pendant quarante minutes.
Je ne peux pas vous en dire plus sans l'accord de la direction."""),
    ('DOS-L02', 'Société/Extrait décisions du président mars 2023.pdf', '2023-03-22', 'document', 'pdf',
     """REGISTRE DES DÉCISIONS DU PRÉSIDENT - 22 mars 2023
Le président décide de céder l'entrepôt de Corbeviane à ORMEVAL LOGISTIQUE pour 90 000 euros, payables sur dix ans.
Il est rappelé que la dernière estimation, de novembre 2021, retenait 265 000 euros.
Les associés seront informés lors de la prochaine assemblée."""),
    ('DOS-L02', 'Banque/Acte Crédit des Estuaires.pdf', '2019-02-18', 'document', 'pdf',
     """CRÉDIT DES ESTUAIRES - Prêt d'équipement à ORMEVAL INDUSTRIES
\fMme Blandine TASQUINEL se porte caution solidaire du remboursement, dans la limite de 120 000 euros et pour une durée de neuf ans.
Mention manuscrite et signature en dernière page.
La banque l'informera chaque année du capital restant dû."""),
    ('DOS-L02', 'Divorce/Rapport enquête sociale.pdf', '2024-01-29', 'document', 'pdf',
     """ENQUÊTE SOCIALE - Conclusions remises au juge aux affaires familiales
Margaux, neuf ans, est à l'aise chez chacun de ses parents.
\fElouan, quatorze ans, aimerait dormir chez son père une semaine sur deux, à condition de rester dans le même collège et au club de voile.
L'enquêtrice ne relève aucun élément inquiétant dans les deux foyers."""),
    ('DOS-L02', "Courriels/2023-12-08 gestionnaire Clos-Marin.eml", '2023-12-08', 'email_received', 'txt',
     """De : Gestion du collège du Clos-Marin <gestion@clos-marin.test>
À : Blandine TASQUINEL <blandine.tasquinel@courrier.test>
Objet : factures d'automne
Madame, la moitié de la cantine que vous nous aviez demandé d'adresser à M. Tasquinel reste impayée depuis septembre, malgré deux rappels.
Pouvez-vous nous dire comment procéder ?"""),
    ('DOS-L02', 'Divorce/Attestation Mme Broussard-Keller.pdf', '2023-04-03', 'document', 'pdf',
     """ATTESTATION
Je soussignée Apolline BROUSSARD-KELLER, retraitée, habite en face de la villa.
Le 2 mars 2023 vers 7 heures, deux hommes ont chargé un piano, quatre tableaux et une commode dans une camionnette blanche. M. Tasquinel leur donnait des consignes.
Mme Tasquinel était en déplacement cette semaine-là."""),
    ('DOS-L02', 'Société/Synthèse évaluation Darrigrand.pdf', '2024-03-15', 'document', 'pdf',
     """ÉTUDE DARRIGRAND - Évaluation d'ORMEVAL INDUSTRIES au 31 décembre 2023
Méthode retenue : moyenne entre l'actif net corrigé et la rentabilité.
\fAprès décote de minorité de 15 %, la valeur du titre ressort à 312 euros.
Sans cette décote, elle serait de 367 euros."""),
    ('DOS-L02', "Travail/Proposition Verrières d'Aubrac-Neuve.pdf", '2023-08-07', 'document', 'pdf',
     """VERRIÈRES D'AUBRAC-NEUVE
Madame, nous avons le plaisir de vous confirmer notre proposition : responsable de clientèle, contrat à durée indéterminée, arrivée le 4 septembre 2023.
Le salaire annuel brut proposé est de 52 000 euros. Merci de nous retourner un exemplaire signé."""),
    ('DOS-L02', 'Travail/Attestation employeur 2023.pdf', '2023-07-03', 'document', 'pdf',
     """ATTESTATION DESTINÉE À L'ASSURANCE CHÔMAGE - ORMEVAL INDUSTRIES
Emploi : directrice commerciale. Période : du 1er septembre 2011 au 19 juin 2023.
Salaires bruts des douze derniers mois : 78 240,00 euros
Motif de la rupture : licenciement pour faute grave."""),
    ('DOS-L02', 'Divorce/Facture Étude Sauvelin 2024-0388.pdf', '2024-09-12', 'document', 'pdf',
     """ÉTUDE SAUVELIN, notaire à Port-Ormeau - Facture n° 2024-0388
Établissement d'un projet d'état liquidatif : 1 850,00 euros
Débours : 146,50 euros
Total à régler toutes taxes comprises : 2 366,50 euros"""),
    ('DOS-L02', "Prud'hommes/PV bureau de conciliation.pdf", '2023-11-21', 'document', 'pdf',
     """CONSEIL DE PRUD'HOMMES DE PORT-ORMEAU - Bureau de conciliation et d'orientation
Audience du 21 novembre 2023. N° d'affaire fictif : F 23/09417
Les parties ne se concilient pas.
L'affaire est renvoyée devant le bureau de jugement du 18 juin 2024 à 13 h 45."""),
    ('DOS-L02', "Divorce/Avis d'imposition 2023.pdf", '2023-08-02', 'document', 'pdf',
     """AVIS D'IMPÔT 2023 SUR LES REVENUS DE 2022
Déclarants : TASQUINEL Régis et TASQUINEL Blandine. Nombre de parts : 3.
Revenu fiscal de référence : 118 465 euros
Impôt restant à payer : 1 924 euros."""),
    ('DOS-L02', 'Société/Courrier Lormeau-Viette honoraires.pdf', '2023-02-02', 'document', 'pdf',
     """LORMEAU-VIETTE AUDIT - Lettre de mission
Budget annuel : 162 heures, soit des honoraires de 17 820 euros hors taxes pour l'exercice 2022.
Équipe : un associé signataire, une cheffe de mission, un assistant."""),
    # -- scans, réglage
    ('DOS-L02', 'Numérisations/SCN_00471.pdf', '2008-05-30', 'document', 'scan',
     """L'AN DEUX MILLE HUIT, le trente mai, par-devant Me Honorine SAUVELIN, notaire
Ont comparu M. Régis TASQUINEL et Mlle Blandine CORVILLAC, qui se marieront le 14 juin suivant.
Les futurs époux déclarent adopter la communauté réduite aux acquêts, chacun reprenant les biens qu'il possède aujourd'hui.
La future épouse apporte une maison de famille à Saint-Avelin."""),
    ('DOS-L02', 'Numérisations/SCN_00502.pdf', '2023-04-17', 'document', 'scan',
     """Comité du 17/04 - notes à la main
Présents : PO, CH, BT, FC
BT refuse la vente de l'entrepôt sans l'avis d'un expert.
PO : le sujet est clos, on signe quand même. Ton très tendu, FC demande une pause.
Prochain comité le 15 mai."""),
    ('DOS-L02', 'Numérisations/SCN_00533.pdf', '2023-05-30', 'document', 'scan',
     """Dr Aristide LAMOUREL - médecine générale
Je certifie avoir examiné ce jour Mme Blandine TASQUINEL.
Elle présente un état d'épuisement avec insomnies et perte de six kilos depuis janvier.
Je prescris un arrêt de vingt et un jours. Certificat remis en main propre."""),
    # -- scans, jugement
    ('DOS-L02', 'Numérisations/SCN_00389.pdf', '2014-10-10', 'document', 'scan',
     """DONATION
Mme Ursule CORVILLAC, veuve, demeurant à Saint-Avelin, donne à sa petite-fille Blandine, qui accepte, la somme de 52 000 euros.
Les fonds devront rester la propriété personnelle de la donataire et ne tomberont pas en communauté.
Fait en l'étude le 10 octobre 2014"""),
    ('DOS-L02', 'Numérisations/SCN_00415.pdf', '2020-02-21', 'document', 'scan',
     """BON DE COMMANDE D'UN VÉHICULE D'OCCASION
Acheteur : Régis TASQUINEL. Vendeur : Garage des Trois Écluses.
Cabriolet, première circulation en 2017, 31 400 km au compteur. Prix : 24 900 euros.
Mode de règlement : virement depuis le compte joint des époux.
Livraison le 21 février 2020."""),
    ('DOS-L02', 'Numérisations/SCN_00546.pdf', '2023-07-10', 'document', 'scan',
     """Port-Ormeau, le 10 juillet 2023 - Recommandé n° 1A 000 555 0101 2
Monsieur le Président,
Je conteste la sanction et vous demande de préciser les motifs de mon départ : quel fichier, quel jour, quel destinataire ?
Je n'ai jamais adressé nos prix à qui que ce soit. Blandine TASQUINEL"""),
    ('DOS-L02', 'Numérisations/SCN_00560.pdf', '2023-09-01', 'document', 'scan',
     """PLANNING FAMILLE affiché sur le frigo
Lundi et jeudi : voile pour Elouan, 17 h 30
Mercredi : Margaux chez sa grand-mère Ursule jusqu'à 19 heures
Vendredi des semaines paires : départ chez Régis, qui vient les chercher à la sortie du collège
Samedi : courses, linge"""),
    # ================================ DOS-L03, accident, construction, vente ================================
    ('DOS-L03', 'Accident/PV gendarmerie Corbeviane.pdf', '2023-04-21', 'document', 'pdf',
     """GENDARMERIE DE CORBEVIANE - Procès-verbal d'accident du 21 avril 2023
Lieu : carrefour de la Croix-des-Aubiers, 17 h 50, chaussée sèche.
Véhicule A : utilitaire conduit par Donatien MAULÉVRIN. Véhicule B : motocyclette conduite par Gaspard PÉLISSANDRE.
\fLes traces au sol et les débris établissent que le véhicule A n'a pas marqué l'arrêt au stop et a heurté la motocyclette par la droite.
Dépistage de l'imprégnation alcoolique : conducteur A, 0,61 mg par litre d'air expiré ; conducteur B, négatif."""),
    ('DOS-L03', 'Accident/Certificat Dr Bellonte.pdf', '2023-04-28', 'document', 'pdf',
     """CENTRE HOSPITALIER DE CORBEVIANE - Dr Côme BELLONTE
M. Gaspard PÉLISSANDRE présente aussi une luxation de l'épaule droite, réduite le jour même.
L'écharpe et l'attelle seront gardées jour et nuit pendant six semaines.
Kinésithérapie à prévoir ensuite, deux fois par semaine."""),
    ('DOS-L03', 'Accident/Lettre Compagnie des Crêtes.pdf', '2023-12-15', 'document', 'pdf',
     """COMPAGNIE DES CRÊTES, bureau des guides
Cher Gaspard, le conseil a pris connaissance de ton dossier. Tu ne peux plus encadrer de groupes en montagne et nous sommes contraints de te retirer du tableau des sorties pour la saison prochaine.
Un poste d'accueil à mi-temps pourrait s'ouvrir au printemps.
Avec notre amitié."""),
    ('DOS-L03', 'Accident/Courrier Pertuisel 19-09-2023.pdf', '2023-09-19', 'document', 'pdf',
     """ASSURANCES DU PERTUISEL - Service corporel
Monsieur, sans attendre le rapport médical, nous vous adressons un chèque de 12 000 euros à valoir sur votre indemnisation définitive.
Ce règlement ne vaut pas accord sur l'étendue du dommage.
Merci de nous retourner la quittance signée."""),
    ('DOS-L03', 'Construction/Procès-verbal du 16-12-2022.pdf', '2022-12-16', 'document', 'pdf',
     """PROCÈS-VERBAL DE RÉCEPTION AVEC RÉSERVES - Maison lot 7, chemin des Aubiers
Le 16 décembre 2022, les maîtres d'ouvrage acceptent l'ouvrage sous les réserves suivantes :
- deux volets du pignon sud ne ferment pas ;
- un carreau fendu dans l'entrée ;
- la porte du cellier frotte.
Retenue de 5 % consignée jusqu'à la levée des réserves."""),
    ('DOS-L03', 'Courriels/2022-03-02 chantier Aubiers.eml', '2022-03-02', 'email_received', 'txt',
     """De : Conduite de travaux <travaux@gue-blanc.test>
À : Éléonore PÉLISSANDRE <eleonore@pelissandre.test>
Objet : planning
Bonjour, le coulage de la dalle est décalé de trois semaines car la centrale à béton est en grève. Les maçons iront sur un autre site en attendant.
Nous vous tiendrons informés."""),
    ('DOS-L03', "Courriels/2024-01-22 confidence de l'agence.eml", '2024-01-22', 'email_received', 'txt',
     """De : Zélie MONTFERRAN <zelie@trois-lavoirs.test>
À : Éléonore PÉLISSANDRE <eleonore@pelissandre.test>
Objet : votre maison de la rue du Puits
Madame, je n'en dors plus. M. Roqueblave savait que la cave prenait l'eau chaque printemps et m'avait demandé de ne pas vous en parler.
Je suis prête à le dire devant un juge."""),
    ('DOS-L03', 'Vente/Rapport Boiséa Contrôle.pdf', '2023-11-08', 'document', 'pdf',
     """BOISÉA CONTRÔLE - Examen de la maison du 3 rue du Puits
Zones visitées : cave, rez-de-chaussée, combles.
Dans le solivage au-dessus de la cave, présence de mérule active sur environ quatre mètres carrés.
Recommandation : purge des bois atteints et assèchement avant tout traitement."""),
    ('DOS-L03', 'Courriels/2023-08-14 Hippolyte Sarrazot.eml', '2023-08-14', 'email_received', 'txt',
     """De : Hippolyte SARRAZOT <h.sarrazot@courrier.test>
À : Gaspard PÉLISSANDRE <gaspard@pelissandre.test>
Objet : la haie
Bonjour, votre haie de charmes a été plantée quatre-vingts centimètres chez moi. Je souhaite qu'elle soit déplacée avant l'hiver, sinon j'en parlerai à mon avocat.
Cordialement"""),
    ('DOS-L03', 'Vente/Compromis 3 rue du Puits.pdf', '2022-02-11', 'document', 'pdf',
     """COMPROMIS DE VENTE - Maison ancienne, 3 rue du Puits à Corbeviane
Vendeur : M. Casimir ROQUEBLAVE. Acquéreurs : M. et Mme PÉLISSANDRE.
\fLes acquéreurs déclarent ne pas recourir à un emprunt et renoncent à toute condition suspensive de ce chef.
Indemnité d'immobilisation : 9 000 euros, versée au notaire.
Signature de l'acte au plus tard le 29 avril 2022."""),
    ('DOS-L03', 'Accident/Attestation sinistre Pertuisel.pdf', '2023-05-05', 'document', 'pdf',
     """ASSURANCES DU PERTUISEL - Accusé de réception
Assuré : Donatien MAULÉVRIN. Tiers : Gaspard PÉLISSANDRE.
Événement du 21 avril 2023 enregistré sous le numéro PX-23-55810
Gestionnaire : service corporel, équipe 4."""),
    ('DOS-L03', 'Construction/Facture géomètre Lanternier.pdf', '2021-07-06', 'document', 'pdf',
     """CABINET LANTERNIER, géomètre - Note d'honoraires n° 21-0077
Relevé altimétrique et piquetage du lot 7 : 940,00 euros
Plan de masse au 1/200 : 380,00 euros
Total toutes taxes comprises : 1 584,00 euros"""),
    ('DOS-L03', 'Vente/Acte authentique Me Astruguel.pdf', '2022-04-27', 'document', 'pdf',
     """ACTE DE VENTE reçu par Me Philomène ASTRUGUEL, notaire à Corbeviane, le 27 avril 2022
Désignation : maison élevée sur cave, 3 rue du Puits, cadastrée section ZX n° 114.
\fLa vente est consentie moyennant le prix de 178 500 euros, payé comptant ce jour par la comptabilité de l'étude.
Le vendeur ne sera pas tenu des vices cachés, sauf s'il en avait connaissance."""),
    ('DOS-L03', 'Construction/Arrêté permis de construire.pdf', '2021-08-19', 'document', 'pdf',
     """COMMUNE DE CORBEVIANE - ARRÊTÉ
Permis de construire n° PC 000 21 00036 accordé à M. et Mme PÉLISSANDRE pour une maison individuelle.
Surface de plancher : 126 m². Hauteur à l'égout : 5,40 mètres.
Les eaux de pluie seront gardées sur la parcelle."""),
    # -- jugement
    ('DOS-L03', "Accident/Compte rendu opératoire 22-04-2023.pdf", '2023-04-22', 'document', 'pdf',
     """CENTRE HOSPITALIER DE CORBEVIANE - Compte rendu opératoire
Indication : fracture ouverte du tibia gauche, stade 2, survenue la veille.
Geste : lavage, enclouage verrouillé, fermeture sans tension. Durée : une heure quarante.
Lever autorisé au troisième jour, sans appui."""),
    ('DOS-L03', 'Accident/Attestation Nestor Fabregoule.pdf', '2023-06-02', 'document', 'pdf',
     """ATTESTATION
Je soussigné Nestor FABREGOULE, maraîcher, étais au bord du carrefour avec mon étal.
La moto arrivait doucement, phare allumé ; je dirais quarante à l'heure. La camionnette a surgi sans ralentir.
J'ai appelé les secours avec le téléphone de ma fille."""),
    ('DOS-L03', 'Accident/Bilan Mme Orsenigo-Vaz.pdf', '2023-10-10', 'document', 'pdf',
     """Colombe ORSENIGO-VAZ, psychologue clinicienne - Bilan
M. Pélissandre revoit la scène presque chaque nuit et se réveille en sueur. Il évite le carrefour et ne monte plus en voiture comme passager.
Un suivi de vingt séances est indiqué."""),
    ('DOS-L03', 'Accident/Évaluation à domicile Ergovallon.pdf', '2023-07-20', 'document', 'pdf',
     """ERGOVALLON - Évaluation à domicile du 18 juillet 2023
M. Pélissandre se lave et s'habille seul, assis.
Il ne peut ni porter les courses, ni passer l'aspirateur, ni monter le bois : prévoir une présence de quatre heures par semaine jusqu'à la fin de l'année.
Barre d'appui conseillée dans la douche."""),
    ('DOS-L03', 'Construction/Réponse Gué Blanc 08-02-2023.pdf', '2023-02-08', 'document', 'pdf',
     """MAISONS DU GUÉ BLANC SAS
Madame, Monsieur, vous réclamez 6 200 euros pour livraison tardive. Nous ne vous devons rien.
Trente-huit journées de gel et de pluie, relevées par la station de Corbeviane, viennent en déduction du délai. La remise des clés est donc intervenue à temps.
Nous restons disponibles pour les réserves."""),
    ('DOS-L03', 'Construction/Constat du 14-03-2023.pdf', '2023-03-14', 'document', 'pdf',
     """PROCÈS-VERBAL DE CONSTAT - Me Ferréol DUCASSANT, commissaire de justice
Je me suis rendu au lot 7, chemin des Aubiers.
Sur le mur nord du garage, une fissure en escalier traverse l'enduit de part en part ; j'y introduis une pièce de deux euros.
Le dallage ne présente pas de désordre visible."""),
    ('DOS-L03', 'Banque/Courrier Banque du Haut-Pré 04-04-2022.pdf', '2022-04-04', 'document', 'pdf',
     """BANQUE DU HAUT-PRÉ - Service des prêts
Madame, Monsieur, votre demande de versement du 28 mars ne peut être honorée.
Le constructeur ne nous a toujours pas remis l'attestation de garantie de livraison, sans laquelle nous ne pouvons libérer aucune somme.
Dès réception, l'appel de fonds sera traité sous quatre jours."""),
    ('DOS-L03', 'Courriels/2023-01-19 dépannage Thermivair.eml', '2023-01-19', 'email_received', 'txt',
     """De : THERMIVAIR <atelier@thermivair.test>
À : Éléonore PÉLISSANDRE <eleonore@pelissandre.test>
Objet : suite à ma visite
Bonjour, la pompe à chaleur installée est trop petite pour votre surface : elle tourne sans arrêt et n'arrive pas à dépasser 16 degrés au salon.
Je peux vous établir un devis pour le modèle au-dessus."""),
    ('DOS-L03', "Vente/Réponse service urbanisme.pdf", '2024-02-14', 'document', 'pdf',
     """COMMUNE DE CORBEVIANE - Service de l'urbanisme
Vous nous interrogez sur la parcelle ZX 114. Elle se trouve en zone bleue du plan de prévention : la rivière y est montée de soixante centimètres en 1994 et en 2010.
Une construction neuve y serait soumise à un plancher surélevé."""),
    ('DOS-L03', 'Vente/Attestation Bérengère Nogarède-Lys.pdf', '2024-02-27', 'document', 'pdf',
     """ATTESTATION
Je soussignée Bérengère NOGARÈDE-LYS, potière, ai loué le bas de la maison de la rue du Puits de 2013 à 2016.
Les murs ruisselaient tous les hivers et j'ai perdu des cartons entiers de dessins. J'en ai parlé au propriétaire, qui m'a prêté un ventilateur.
Je suis partie pour cette raison."""),
    ('DOS-L03', 'Courriels/2024-11-12 message Roqueblave.eml', '2024-11-12', 'email_received', 'txt',
     """De : Casimir ROQUEBLAVE <casimir.roqueblave@courrier.test>
À : Gaspard PÉLISSANDRE <gaspard@pelissandre.test>
Objet : pour en finir
Monsieur, à mon âge les procès me fatiguent. Je suis prêt à reprendre la maison et à vous rembourser ce que vous m'avez payé, si chacun garde ses frais d'avocat.
Ne dites pas à Me Courtanvaux que je vous écris."""),
    ('DOS-L03', "Accident/Décompte Caisse Sociale du Val.pdf", '2024-03-28', 'document', 'pdf',
     """CAISSE SOCIALE DU VAL - Relevé des prestations versées
Bénéficiaire : Gaspard PÉLISSANDRE. Accident du 21 avril 2023.
Hospitalisation : 14 218,40 euros. Soins de ville : 3 906,75 euros. Indemnités journalières : 9 612,00 euros.
Total de la créance au 28 mars 2024 : 27 737,15 euros"""),
    ('DOS-L03', 'Accident/Devis Motos du Plateau MP-318.pdf', '2023-05-16', 'document', 'pdf',
     """MOTOS DU PLATEAU - Devis n° MP-318
Fourche, cadre et réservoir : 5 730,00 euros. Main-d'oeuvre : 1 260,00 euros.
Total toutes taxes comprises : 8 388,00 euros
Observation : véhicule économiquement irréparable, valeur avant accident estimée à 6 900 euros."""),
    ('DOS-L03', 'Construction/Avenant n° 2 terrasse.pdf', '2022-06-13', 'document', 'pdf',
     """AVENANT N° 2 AU CONTRAT DE CONSTRUCTION
Objet : terrasse en pierre de 32 m² et muret côté ouest.
Plus-value acceptée par les maîtres d'ouvrage : 11 460 euros
Le délai de livraison est prolongé de vingt jours."""),
    ('DOS-L03', "Construction/Avis taxe d'aménagement.pdf", '2022-10-07', 'document', 'pdf',
     """AVIS DE TAXE D'AMÉNAGEMENT - lot 7, chemin des Aubiers
Part communale : 2 148 euros. Part départementale : 967 euros.
Total : 3 115 euros, payable en deux fois, le 15 décembre 2022 et le 15 juin 2023."""),
    # -- scans, réglage
    ('DOS-L03', 'Numérisations/IMG_7702.pdf', '2023-04-21', 'document', 'scan',
     """CONSTAT AMIABLE D'ACCIDENT
21/04/2023, 17 h 50, Croix-des-Aubiers. Blessés : oui.
Observations du conducteur A : j'ai été ébloui par le soleil, je n'ai pas vu la moto arriver.
Observations du conducteur B : non remplies, blessé évacué.
Point de choc initial : aile avant gauche."""),
    ('DOS-L03', 'Numérisations/IMG_7715.pdf', '1987-05-12', 'document', 'scan',
     """PROCÈS-VERBAL DE BORNAGE du 12 mai 1987
Entre M. SARRAZOT père et la commune, pour la limite est du chemin des Aubiers.
La limite est fixée par deux bornes en granit, posées à 14,20 mètres l'une de l'autre, et par le vieux poirier.
Les frais sont partagés par moitié."""),
    ('DOS-L03', 'Numérisations/IMG_7731.pdf', '2022-07-22', 'document', 'scan',
     """BON DE LIVRAISON - Scierie du Val Perdu
Destinataire : chantier Gué Blanc, lot 7. Reçu le 22 juillet 2022.
12 chevrons douglas, 4 pannes, 60 liteaux.
Remarque du chef d'équipe : trois pannes sont arrivées vrillées, à remplacer avant la pose du toit."""),
    # -- scans, jugement
    ('DOS-L03', 'Numérisations/IMG_7760.pdf', '2023-08-29', 'document', 'scan',
     """Dr Côme BELLONTE - Ordonnance du 29 août 2023
M. PÉLISSANDRE Gaspard
Semelles orthopédiques sur mesure, avec compensation de huit millimètres à gauche.
Antalgique si besoin, au maximum trois fois par jour. Renouvelable deux fois."""),
    ('DOS-L03', 'Numérisations/IMG_7788.pdf', '2009-10-19', 'document', 'scan',
     """Entreprise GOURDEIX Père et Fils - Facture du 19 octobre 2009
M. ROQUEBLAVE, 3 rue du Puits
Fourniture et installation d'une pompe de relevage pour vider l'eau de la cave : 1 340 euros
Tranchée et tuyau vers le caniveau : 415 euros
Payé en espèces."""),
    ('DOS-L03', 'Numérisations/IMG_7793.pdf', '2022-04-20', 'document', 'scan',
     """PROCURATION
Je soussigné Gaspard PÉLISSANDRE, retenu en Norvège pour une expédition, donne pouvoir à mon épouse de signer en mon nom l'acte d'achat de la maison de la rue du Puits.
Bon pour pouvoir. Fait à Corbeviane le 20 avril 2022"""),
]

# Pièces voisines, trompeuses à dessein : mêmes parties ou mêmes mots, autres dates, autres montants, projets jamais signés.
VOISINES = [
    ('DOS-L01', 'Bail/Projet de congé non signifié.docx', '2024-03-15', 'document', 'txt',
     """PROJET - NON SIGNIFIÉ
La SCI ORDEVAUX envisage de donner congé pour le 30 septembre 2024 avec une indemnité d'éviction de 48 500 euros. Texte à revoir : la date ne correspond pas au terme du bail."""),
    ('DOS-L01', 'Bail/Congé logement Rimbardeau.pdf', '2024-09-26', 'document', 'pdf',
     """Par acte du 26 septembre 2024, la SCI ORDEVAUX donne congé à M. Octave RIMBARDEAU pour le logement du premier étage, 14 rue des Tanneurs, avec effet au 31 mai 2025, pour vendre."""),
    ('DOS-L01', 'Travaux/Devis Brissolier DV-2022-874.pdf', '2022-12-05', 'document', 'pdf',
     """SAS BRISSOLIER BÂTIMENT - Devis n° DV-2022-874
Pose d'étais provisoires et bâchage : 2 892,00 euros hors taxes. Exécution en trois jours."""),
    ('DOS-L01', 'Travaux/Devis Brissolier DV-2023-181.pdf', '2023-04-28', 'document', 'pdf',
     """SAS BRISSOLIER BÂTIMENT - Devis n° DV-2023-181
Réfection du plafond et des peintures du fournil : 9 280,00 euros hors taxes. Durée prévue : deux semaines, après séchage."""),
    ('DOS-L01', 'Assurance/Courrier Tramontel bris de vitrine.pdf', '2021-10-12', 'document', 'pdf',
     """ASSURANCES TRAMONTEL - Références SIN-21-3308
Madame, nous acceptons de prendre en charge le bris de votre vitrine du 2 octobre 2021 et vous réglons 1 115 euros, franchise déduite."""),
    ('DOS-L01', 'Bail/Commandement 04-2021 régularisé.pdf', '2021-04-07', 'document', 'pdf',
     """À la requête de la SCI ORDEVAUX, commandement est fait à la SARL LES FOURNÉES VELMORANE de payer 3 690,00 euros au titre du mois de mars 2021 et de la régularisation des charges.
Mention portée ensuite : somme réglée le 19 avril 2021, acte sans suite."""),
    ('DOS-L01', "Cession/Offre orale Boulangers Réunis.docx", '2023-11-20', 'document', 'txt',
     """Compte rendu d'appel. M. Hilaire VOSGELADE serait acheteur du fonds à 205 000 euros sans recours au crédit, mais seulement avec un bail neuf de neuf ans. Il n'a rien envoyé par écrit."""),
    ('DOS-L01', 'Expertise/Convocation Marquisan réunion 2.pdf', '2023-12-01', 'document', 'pdf',
     """Théodule MARQUISAN, expert judiciaire
La deuxième réunion se tiendra le jeudi 11 janvier 2024 à 9 h 30, sur place, pour les essais d'eau à l'étage."""),
    ('DOS-L01', 'Bail/Avis de révision 2019.pdf', '2019-04-01', 'document', 'pdf',
     """SCI ORDEVAUX - Avis de révision
Par faveur, le loyer reste fixé à 31 200,00 euros hors taxes par an à compter du 1er avril 2019. Terme mensuel : 2 600,00 euros."""),
    ('DOS-L01', 'Divers/Arrêté municipal terrasse 2022.pdf', '2022-04-25', 'document', 'pdf',
     """VILLE DE VALBRUNE - Occupation du domaine public
Autorisation de quatre tables et huit sièges devant le 14 rue des Tanneurs, du 1er juin au 31 août 2022. Rangement à 20 heures."""),
    ('DOS-L02', 'Travail/Avertissement 2019.pdf', '2019-11-14', 'document', 'pdf',
     """ORMEVAL INDUSTRIES
Madame, vous avez remis avec cinq jours de retard les prévisions de vente du dernier trimestre. Nous vous notifions un avertissement, qui sera versé à votre dossier."""),
    ('DOS-L02', 'Travail/Lettre de licenciement Galibourd.pdf', '2022-06-19', 'document', 'pdf',
     """ORMEVAL INDUSTRIES
Monsieur Ulysse GALIBOURD, nous vous notifions votre licenciement pour motif économique. Votre préavis de trois mois débute à la première présentation de ce courrier."""),
    ('DOS-L02', 'Travail/Promesse non signée Kerbrume.docx', '2022-10-10', 'document', 'txt',
     """KERBRUME NÉGOCE - projet jamais signé
Poste de directrice régionale, à partir de janvier 2023, 61 000 euros par an. Note de Mme TASQUINEL en marge : « refusé par téléphone le 14 octobre »."""),
    ('DOS-L02', 'Travail/Avenant directrice commerciale 2016.pdf', '2016-03-01', 'document', 'pdf',
     """AVENANT AU CONTRAT DE TRAVAIL
Mme TASQUINEL est promue directrice commerciale. Sa rémunération annuelle brute passe à 64 200 euros, avec un forfait de 214 jours."""),
    ('DOS-L02', 'Divorce/Projet de convention amiable.docx', '2023-03-30', 'document', 'txt',
     """PROJET REFUSÉ PAR L'ÉPOUSE
Les enfants vivraient une semaine sur deux chez chacun. Le père verserait 300 euros par mois et par enfant. L'épouse renoncerait à toute somme pour l'occupation de la villa."""),
    ('DOS-L02', 'Divorce/Relevé Prévoyance Aubépine 2021.pdf', '2021-12-31', 'document', 'pdf',
     """PRÉVOYANCE AUBÉPINE - Contrat n° AV-60-1182
Titulaire : Régis TASQUINEL. Versement libre du 4 octobre 2021 : 6 400 euros. Valeur au 31 décembre 2021 : 68 905 euros. Aucun retrait dans l'année."""),
    ('DOS-L02', 'Société/Lettre Lormeau-Viette exercice 2021.pdf', '2022-05-30', 'document', 'pdf',
     """LORMEAU-VIETTE AUDIT, commissaire aux comptes
Les comptes clos le 31 décembre 2021 sont certifiés sans réserve. Nous attirons l'attention sur la hausse des stocks."""),
    ('DOS-L02', 'Société/Évaluation interne 2020.docx', '2020-12-18', 'document', 'txt',
     """Note du service financier. Valeur indicative de l'action pour l'attribution aux cadres : 231 euros, sans décote et sans contrôle extérieur."""),
    ('DOS-L02', 'Travail/Convocation du 04-11-2019.pdf', '2019-11-04', 'document', 'pdf',
     """ORMEVAL INDUSTRIES
Madame, vous êtes attendue le mardi 12 novembre 2019 à 10 heures pour un échange sur les prévisions de vente. Aucune rupture n'est envisagée."""),
    ('DOS-L02', 'Banque/Mainlevée Crédit des Estuaires 2015.pdf', '2015-09-09', 'document', 'pdf',
     """CRÉDIT DES ESTUAIRES
Le prêt de 2010 étant remboursé, la banque libère Mme TASQUINEL et M. CASTAGNOL de leur engagement de 45 000 euros chacun."""),
    ('DOS-L03', 'Accident/Compte rendu urgences 2019.pdf', '2019-02-03', 'document', 'pdf',
     """CENTRE HOSPITALIER DE CORBEVIANE - Urgences
M. PÉLISSANDRE, chute à ski. Entorse du genou droit. Genouillère pendant dix jours, pas d'opération."""),
    ('DOS-L03', 'Accident/Courrier Pertuisel 12-01-2024.pdf', '2024-01-12', 'document', 'pdf',
     """ASSURANCES DU PERTUISEL - Service corporel
Monsieur, nous ne donnerons pas suite à votre demande de complément de 21 000 euros avant de connaître les conclusions du médecin expert."""),
    ('DOS-L03', 'Accident/Attestation Lazarine Combescot.pdf', '2023-06-09', 'document', 'pdf',
     """ATTESTATION
Je soussignée Lazarine COMBESCOT étais dans l'autobus. J'ai entendu un grand bruit, mais je n'ai pas vu le choc lui-même ni l'allure des véhicules."""),
    ('DOS-L03', 'Construction/Avenant n° 1 cellier.pdf', '2022-01-24', 'document', 'pdf',
     """AVENANT N° 1 AU CONTRAT DE CONSTRUCTION
Objet : agrandissement du cellier de quatre mètres carrés. Plus-value : 4 160 euros. Délai inchangé."""),
    ('DOS-L03', 'Construction/Devis avenant n° 3 non signé.docx', '2022-09-05', 'document', 'txt',
     """PROJET D'AVENANT N° 3, non signé
Pose d'un poêle à granulés : 5 790 euros. Les maîtres d'ouvrage ont préféré attendre le premier hiver."""),
    ('DOS-L03', 'Construction/Levée partielle des réserves.pdf', '2023-02-20', 'document', 'pdf',
     """Le 20 février 2023, le constructeur a remplacé le carreau de l'entrée et raboté la porte du cellier. Les volets restent à revoir."""),
    ('DOS-L03', "Vente/Offre d'achat Pélissandre janvier 2022.pdf", '2022-01-17', 'document', 'pdf',
     """OFFRE D'ACHAT - 3 rue du Puits, Corbeviane
M. et Mme PÉLISSANDRE proposent 171 000 euros, sous réserve de vendre leur appartement. Offre refusée par le vendeur le 20 janvier 2022."""),
    ('DOS-L03', 'Vente/État des bois 2021 grange Roqueblave.pdf', '2021-06-30', 'document', 'pdf',
     """BOISÉA CONTRÔLE - Examen de la grange de M. ROQUEBLAVE, route du Moulin
Absence de parasite dans la charpente de la grange. La maison de la rue du Puits n'a pas été visitée."""),
    ('DOS-L03', 'Courriels/2022-10-03 chantier Aubiers.eml', '2022-10-03', 'email_received', 'txt',
     """De : Conduite de travaux <travaux@gue-blanc.test>
Objet : carrelage
Bonjour, la pose du carrelage glisse d'une semaine : le modèle choisi est en rupture chez le fournisseur."""),
    ('DOS-L03', 'Vente/Réponse urbanisme lot 7.pdf', '2021-05-11', 'document', 'pdf',
     """COMMUNE DE CORBEVIANE - Service de l'urbanisme
Le lot 7 du chemin des Aubiers est situé hors de tout périmètre de risque. Un accord de l'architecte-conseil est nécessaire pour les teintes de façade."""),
]
PIECES_ECARTEES = ['/Dossiers/DOS-L01/Bail/Projet de congé non signifié.docx', '/Dossiers/DOS-L02/Travail/Promesse non signée Kerbrume.docx',
                   '/Dossiers/DOS-L03/Construction/Devis avenant n° 3 non signé.docx']


# ------------------------------------------------------------------------------------------------ remplissage des pièces courtes
# Par dossier : sujets (libellé -> phrases à variantes), correspondants, fournisseurs et séries périodiques.
SUJETS = {
    'DOS-L01': {
        'poubelles de la cour': """Les bacs [restent sortis|débordent] depuis [lundi|la foire].
Le règlement d'immeuble [prévoit un local dédié|interdit les cartons non pliés].
M. Rimbardeau [range les bacs à ma place|se plaint du bruit des roulettes].
La commune [passe désormais le jeudi|a changé les jours de collecte].
Je propose [un tour de rôle|d'acheter un bac plus grand].""",
        'clés et serrures': """Le double de la porte de cour [est introuvable|a été confié à Maïlys].
Le serrurier [passera {jour}|demande {petit} pour deux copies].
La serrure du rideau métallique [accroche|a été graissée].
Merci de [me rendre le trousseau|noter le code sur papier libre].
Le passage reste ouvert [le dimanche|pendant les livraisons].""",
        'livraisons de matières premières': """Les Moulins Aubrelac [livrent avant sept heures|ont un camion en panne].
Le beurre [augmente encore|arrive par palette de {n}].
La commande de {mois} [sera réduite|passe en deux fois].
Le bon de livraison [est signé par Maïlys|comporte une ligne en trop].
Le fournisseur [accepte de reprendre|échange] les [levures|oeufs] périmés.
Le prochain passage est prévu [le {date}|en début de semaine].""",
        'organisation du personnel': """Maïlys [suit ses cours une semaine sur trois|passe son examen en juin].
Le planning de {mois} [est affiché|reste à compléter].
Un extra [viendra pour la fête du pain|remplace à la caisse].
Les heures du dimanche [sont majorées|sont récupérées].
La visite médicale [est fixée|a été déplacée] au {date}.
La tenue de travail [sera renouvelée|est lavée sur place].""",
        'photographies et preuves': """Les clichés [sont datés|ont été enregistrés sur une clé].
J'ai [classé|renommé] {n} images [par pièce|par ordre d'arrivée].
Certaines [sont floues|font double emploi].
Le commissaire de justice [conserve l'original|a remis un tirage].
Je vous [envoie le reste|dépose la clé] [ce soir|à l'accueil].
La vidéo [dure deux minutes|ne s'ouvre pas chez moi].""",
        'comptabilité courante': """La déclaration de TVA de {mois} [est prête|attend votre visa].
Il manque [deux factures|le relevé de caisse] pour [clore le mois|le bilan].
Le cabinet Chiffrelin [passe {jour}|demande un rendez-vous].
Le solde du compte fournisseur est de {montant}.
Les tickets restaurant [sont comptés à part|ont été déposés].
L'inventaire [aura lieu|se fera] le {date}.""",
        'calendrier et rendez-vous': """Le rendez-vous est [confirmé|déplacé] au {date} à {heure}.
Merci d'apporter [les originaux|votre agenda|le dossier bleu].
Je serai [en audience jusqu'à midi|joignable après {heure}].
Un point par téléphone [suffira|est prévu {jour}].
La salle [est réservée|donne sur la cour].
Le confrère [préfère une visioconférence|n'a pas répondu].""",
        'honoraires et suivi': """La provision de {montant} [a été reçue|reste à régler].
Le temps passé en {mois} [figure au relevé joint|sera facturé à part].
La convention signée [prévoit un forfait par étape|est rangée au dossier].
Merci de [vérifier l'adresse de facturation|joindre la référence au virement].
Les frais de copie [sont offerts|s'ajoutent].
Un relevé détaillé [suit|est à votre disposition].""",
        'fête de quartier et vitrine': """L'association des commerçants [cherche des bénévoles|décore les vitrines] pour {mois}.
Nous avons [promis deux cents brioches|commandé des guirlandes].
La rue sera [fermée aux voitures|piétonne] dès {heure}.
Le prix de la plus belle vitrine [revient au fleuriste|sera remis {jour}].
La cotisation annuelle est de {petit}.""",
        'entretien du matériel': """Le batteur [fait un bruit de roulement|a été révisé].
Le technicien [recommande une courroie neuve|revient le {date}].
La chambre de pousse [dérègle|garde bien la température].
La garantie du laminoir [court encore|a expiré en {mois}].
La pièce coûte {petit} [hors pose|port compris].
Le contrat de maintenance [couvre deux visites|sera renégocié].""",
        'recherche d\'un autre local': """Le local de la rue Haute [fait 95 m²|n'a pas de cave].
L'agence demande [trois mois de garantie|un dossier complet].
La vitrine [est étroite|donne au nord].
La mairie [signale un droit de regard sur les commerces|n'a pas de liste à jour].
Une contre-visite [est possible {jour}|aura lieu le {date}].
Le loyer annoncé est de {montant} [par trimestre|charges comprises].""",
    },
    'DOS-L02': {
        'salon professionnel': """Le stand [mesure vingt mètres carrés|est placé près de l'entrée].
Les badges [arrivent par la poste|sont au nom de la société].
Les échantillons de vannes [partent {jour}|pèsent {n} kilos].
L'hôtel [est réservé pour trois nuits|demande un acompte de {petit}].
Firmin [tient l'accueil le premier jour|prépare les fiches].
Le bilan du salon [compte {n} contacts|sera présenté en {mois}].""",
        'prévisions de vente': """Le secteur nord [dépasse la prévision|marque le pas].
Le budget de {mois} [est validé|attend les chiffres de l'export].
Les remises [doivent être justifiées|sont plafonnées] [par client|par gamme].
Le tableau [comporte une erreur de total|a été mis à jour].
Le client de Saint-Avelin [signe pour un an|repousse sa commande].
L'écart avec l'an dernier est de {montant}.""",
        'vie de l\'atelier': """La machine n° {n} [est à l'arrêt|a été réglée].
Le contrôle qualité [écarte {n} pièces|demande un second passage].
L'équipe de nuit [reprend {jour}|manque d'un régleur].
Les chariots [sont vérifiés|changent d'emplacement].
Un essai de matière [est programmé le {date}|n'a rien donné].
Le bruit [a été mesuré|gêne les bureaux].""",
        'vacances et enfants': """Margaux [part en colonie en {mois}|veut apprendre la harpe].
Elouan [a une régate le {date}|rentre par le train de {heure}].
Le passeport [est à renouveler|est chez leur grand-mère].
Les vacances d'hiver [se partagent en deux|commencent {jour}].
Le dentiste [propose un appareil|revoit Margaux dans six mois].
Merci de [prévoir les bottes|me confirmer l'heure].""",
        'factures de la villa': """La chaudière [a été révisée|tombe en panne chaque hiver].
Le jardinier [passe deux fois par mois|demande {petit}].
La facture d'eau [est au nom des deux|atteint {petit}].
Le contrat d'électricité [change de titulaire|sera résilié le {date}].
La clôture [penche côté mer|a été repeinte].
L'assurance habitation [est payée jusqu'en {mois}|doit être divisée].""",
        'documents à réunir': """Il me manque [les relevés de 2012|le livret de famille|la carte de mutuelle].
Les bulletins [sont rangés par année|commencent en 2014].
La copie [est illisible|a été certifiée].
Je dépose [une chemise verte|deux classeurs] [à l'accueil|{jour}].
Le notaire [demande l'original|se contente d'une photo].
La liste comporte encore {n} pièces.""",
        'calendrier de procédure': """L'audience est [maintenue|reportée] au {date} à {heure}.
Le greffe [a adressé un avis|ne répond pas au téléphone].
Les pièces doivent partir [avant {jour}|sous huit jours].
Me Dampernay [demande un renvoi|a accusé réception].
Votre présence [est souhaitée|n'est pas nécessaire].
Un point complet [est prévu en {mois}|vous sera adressé].""",
        'relations entre associés': """La holding [ne répond pas aux questions écrites|a changé d'adresse].
Le registre [est tenu à jour|doit être consulté sur place].
Une réunion [informelle|de travail] [aura lieu le {date}|n'a rien réglé].
Les dividendes de 2020 [ont été laissés en compte|s'élèvent à {montant}].
Firmin [songe à vendre|reste neutre].
Le règlement du comité [limite les interventions|attend depuis {mois}].""",
        'mutuelle et santé': """La mutuelle [maintient les garanties un an|demande un formulaire].
Le remboursement de {petit} [est arrivé|porte sur les lunettes].
La consultation de contrôle [est fixée au {date}|a été annulée].
Le pharmacien [garde la commande|n'avance plus les frais].
La carte [n'est plus lisible|sera remplacée].""",
        'recherche d\'emploi': """Le cabinet de recrutement [cherche un profil export|rappelle {jour}].
L'entretien de {heure} [s'est bien passé|est décalé].
Mon profil [a été consulté {n} fois|est à compléter].
La formation d'anglais [débute en {mois}|dure {n} heures].
Le bilan de compétences [est financé|coûte {montant}].
Une piste à Saint-Avelin [reste ouverte|ne mène à rien].""",
        'honoraires et suivi': """La provision de {montant} [a été reçue|reste à régler].
Le relevé des diligences de {mois} [est joint|sera envoyé {jour}].
Votre protection juridique [prend en charge une partie|exige un devis].
Merci d'indiquer [la référence du dossier|votre nouvelle adresse].
Un règlement en trois fois [est accepté|peut être étudié].""",
    },
    'DOS-L03': {
        'séances de kinésithérapie': """La séance de {jour} [est annulée|commence à {heure}].
Les exercices [sont à faire matin et soir|deviennent plus faciles].
Le cabinet [déménage en {mois}|n'a plus de place le matin].
La feuille de soins [est jointe|part à la caisse].
Le prochain bilan [est prévu le {date}|se fera debout].
Le vélo d'appartement [est prêté|coûte {petit} par mois].""",
        'transports et rendez-vous médicaux': """Le taxi [facture {petit} l'aller-retour|attend sur place].
La convocation [indique le bâtiment C|est arrivée trop tard].
Éléonore [conduit|prend sa matinée].
Le secrétariat [demande les radios|a perdu le courrier].
Le parking [est payant|se trouve derrière la chapelle].
Le contrôle du {date} [est confirmé|passe à {heure}].""",
        'revenus et activité de guide': """Les réservations de {mois} [ont été confiées à un collègue|sont annulées].
Le revenu moyen [se calcule sur trois saisons|atteint {montant}].
Les raquettes [sont louées au refuge|restent au bureau].
Le carnet de sorties [compte {n} journées|est à recopier].
L'école de Corbeviane [reporte sa classe verte|demande un devis].
Le matériel [est assuré|a été révisé en {mois}].""",
        'choix des matériaux': """Le carrelage [gris clair|effet pierre] [est disponible|demande un supplément].
Le nuancier [arrive {jour}|est à rendre].
Les poignées [sont en laiton|coûtent {petit}].
Éléonore [préfère un enduit sable|hésite sur la teinte].
Le parquet [reste en stock jusqu'au {date}|craint l'humidité].
La robinetterie [est changée sans frais|est commandée].""",
        'réunions de chantier': """Étaient présents [le plaquiste et l'électricien|les seuls maçons].
Le compte rendu n° {n} [est diffusé|appelle des corrections].
Le camion [a abîmé le talus|ne passe pas sous les branches].
Le nettoyage [se fait le vendredi|a été oublié].
La benne [part le {date}|est pleine].
La prochaine visite [est fixée à {heure}|aura lieu {jour}].""",
        'raccordements et abonnements': """Le compteur d'eau [est posé|attend un rendez-vous].
Le coffret [doit être déplacé d'un mètre|est scellé].
La ligne téléphonique [est annoncée pour {mois}|passe en aérien].
La mise en service [coûte {petit}|est faite à distance].
Le numéro du chemin [n'est pas encore attribué|a changé].
Le technicien [n'a trouvé personne|repasse {jour}].""",
        'aménagement du gîte': """Le gîte [ouvrirait en {mois}|compte deux chambres].
La literie [arrive en deux fois|coûte {montant}].
Le classement [demande une visite|n'est pas obligatoire].
La cuisine [est montée|attend un plan de travail].
L'office de tourisme [propose une fiche|réclame des photos].
Les réservations d'été [sont suspendues|sont remboursées].""",
        'voisinage et chemin': """Le chemin [est boueux après l'orage|sera empierré].
M. Sarrazot [taille ses fruitiers|gare son tracteur devant chez nous].
La boîte aux lettres [a été renversée|est à déplacer].
La commune [vient le {date}|demande un courrier].
Le portail [grince|sera posé en {mois}].
Les frais de gravier [se partagent à trois|s'élèvent à {petit}].""",
        'échanges avec l\'assureur': """Le gestionnaire [est en congé|a changé].
Le dossier [attend un justificatif de revenus|est transmis au siège].
Le formulaire [comporte {n} pages|est à renvoyer avant le {date}].
Le remboursement du blouson [est de {petit}|est refusé faute de facture].
Une réponse [viendra en {mois}|est promise {jour}].
Le numéro d'appel [n'aboutit pas|est surtaxé].""",
        'devis et artisans': """Le maçon [peut venir {jour}|ne travaille pas en {mois}].
Son prix, {montant}, [comprend l'évacuation|n'inclut pas l'enduit].
Deux confrères [ont été sollicités|ont décliné].
Le délai [est de {n} semaines|dépend de la météo].
Une remise [est possible|n'est pas envisagée].
L'acompte demandé [paraît élevé|est de trente pour cent].""",
        'honoraires et suivi': """La provision de {montant} [a été reçue|reste à régler].
Le relevé de {mois} [est joint|partira {jour}].
La protection juridique [couvre l'expertise|n'a pas encore répondu].
Merci de [garder les reçus|numéroter vos photos].
Le partage des dossiers [construction et accident|vente et accident] [est fait|simplifie le suivi].""",
    },
}

CORRESPONDANTS = {
    'DOS-L01': [('Solveig VELMORANE', 'solveig@fournees-velmorane.test'), ('Anselme ORDEVAUX', 'anselme@sci-ordevaux.test'), ('Me Hortense LESTREVEL', 'h.lestrevel@lestrevel-avocat.test'),
                ('Ludivine CALDEMONT', 'agence@caldemont-architecte.test'), ('Cabinet CHIFFRELIN', 'dossiers@cabinet-chiffrelin.test'), ('BRISSOLIER BÂTIMENT', 'bureau@brissolier.test'),
                ('Maïlys TRÉVIDOUR', 'mailys.trevidour@courrier.test'), ('ASSURANCES TRAMONTEL', 'gestion@tramontel.test'), ('Octave RIMBARDEAU', 'o.rimbardeau@courrier.test')],
    'DOS-L02': [('Blandine TASQUINEL', 'blandine.tasquinel@courrier.test'), ('Régis TASQUINEL', 'regis.tasquinel@courrier.test'), ('Me Quitterie DAMPERNAY', 'q.dampernay@dampernay-avocats.test'),
                ('Clémence HAUTRIVE', 'c.hautrive@ormeval-industries.test'), ('Firmin CASTAGNOL', 'firmin.castagnol@courrier.test'), ('Me Barnabé SAUVELIN', 'etude@sauvelin-notaire.test'),
                ('LORMEAU-VIETTE AUDIT', 'mission@lormeau-viette.test'), ('Ursule CORVILLAC', 'ursule.corvillac@courrier.test')],
    'DOS-L03': [('Gaspard PÉLISSANDRE', 'gaspard@pelissandre.test'), ('Éléonore PÉLISSANDRE', 'eleonore@pelissandre.test'), ('Me Séverin COURTANVAUX', 's.courtanvaux@courtanvaux-avocat.test'),
                ('MAISONS DU GUÉ BLANC', 'travaux@gue-blanc.test'), ('ASSURANCES DU PERTUISEL', 'corporel@pertuisel.test'), ('Zélie MONTFERRAN', 'zelie@trois-lavoirs.test'),
                ('Hippolyte SARRAZOT', 'h.sarrazot@courrier.test'), ('Cabinet LANTERNIER', 'plans@lanternier.test')],
}
CABINET = ('Me Aubin MAUGRENON', 'maugrenon@cabinet-maugrenon.test')
FOURNISSEURS = {
    'DOS-L01': {'BRISSOLIER BÂTIMENT': ['Bâche armée', 'Heures de maçon', 'Location d\'étais', 'Plaques de plâtre', 'Évacuation en déchetterie', 'Chevilles et visserie'],
                'MOULINS AUBRELAC': ['Farine de tradition', 'Farine complète', 'Levain déshydraté', 'Palette consignée', 'Transport'],
                'FRIGOVAL SERVICE': ['Contrôle du groupe froid', 'Joint de porte', 'Recharge de gaz', 'Déplacement', 'Sonde de température'],
                'IMPRIMERIE DU BEFFROI': ['Sachets imprimés', 'Affiches de vitrine', 'Cartes de fidélité', 'Mise en page']},
    'DOS-L02': {'TRANSPORTS OLLIVANDRE': ['Course express', 'Palette au sol', 'Attente au quai', 'Supplément carburant'],
                'GARAGE DES TROIS ÉCLUSES': ['Vidange', 'Deux pneus avant', 'Géométrie', 'Contrôle des freins', 'Main-d\'oeuvre'],
                'VOILERIE DE PORT-ORMEAU': ['Réparation de grand-voile', 'Oeillets', 'Hivernage', 'Bout de rechange'],
                'ÉTUDE DARRIGRAND': ['Réunion de lancement', 'Examen des bilans', 'Visite d\'atelier', 'Rédaction de note']},
    'DOS-L03': {'MATÉRIAUX DU PLATEAU': ['Sacs de ciment', 'Sable à enduire', 'Treillis soudé', 'Livraison avec grue', 'Consigne de palettes'],
                'PHARMACIE DES AUBIERS': ['Bandes élastiques', 'Location de béquilles', 'Gel de massage', 'Bas de contention'],
                'THERMIVAIR': ['Déplacement', 'Purge du circuit', 'Filtre à tamis', 'Heure de technicien'],
                'REFUGE DU PIC NOIR': ['Nuitées de groupe', 'Demi-pension', 'Location de raquettes', 'Taxe de séjour']},
}
# Séries périodiques : (dossier du classement, titre, lignes à montants voisins, base)
SERIES = {
    'DOS-L01': [('Bail/Avis échéance', "SCI ORDEVAUX - Avis d'échéance", ['Loyer du mois', 'Provision pour charges', 'Taxe sur la valeur ajoutée'], 2756), ('Banque/Relevé compte', 'CAISSE DU BEFFROI - Relevé de compte', ['Remises de carte', 'Prélèvement fournisseur', 'Salaires', 'Solde en fin de mois'], 5100)],
    'DOS-L02': [('Travail/Bulletin de paie', 'ORMEVAL INDUSTRIES - Bulletin de paie de Mme TASQUINEL', ['Salaire de base', 'Avantage véhicule', 'Cotisations salariales', 'Net à payer'], 5350), ('Banque/Relevé joint', 'Compte joint TASQUINEL - Relevé', ['Virement salaire', 'Échéance du prêt', 'Courses et vie courante', 'Solde en fin de mois'], 1900)],
    'DOS-L03': [('Accident/Indemnités journalières', 'CAISSE SOCIALE DU VAL - Paiement', ['Indemnités de la quinzaine', 'Retenue sociale', 'Net versé'], 640), ('Construction/Appel de fonds', 'MAISONS DU GUÉ BLANC - Situation de travaux', ['Travaux du mois', 'Retenue de garantie', 'Reste à appeler'], 13800)],
}
# Pour chaque sujet : qui peut en écrire (rangs dans CORRESPONDANTS) et les thèmes dont les objets nourrissent les phrases communes.
AFFINITES = {
    'DOS-L01': {
        'poubelles de la cour': ((0, 1, 8), ('charges', 'destination')), 'clés et serrures': ((0, 1, 6), ('entretien',)), 'livraisons de matières premières': ((0, 6), ('exploitation', 'garanties')),
        'organisation du personnel': ((0, 4, 6), ('exploitation',)), 'photographies et preuves': ((0, 3, 6, 7), ('humidite', 'charpente', 'methode')), 'comptabilité courante': ((0, 4), ('charges', 'finances_bail')),
        'calendrier et rendez-vous': ((0, 1, 2, 3, 5, 7), ('methode', 'procedure_civile')), 'honoraires et suivi': ((0, 3, 4), ('procedure_civile', 'dires')),
        'fête de quartier et vitrine': ((0, 6, 8), ('destination', 'exploitation')), 'entretien du matériel': ((0, 5, 6), ('garanties', 'exploitation')), "recherche d'un autre local": ((0, 4), ('finances_bail', 'destination'))},
    'DOS-L02': {
        'salon professionnel': ((0, 3, 4), ('gestion', 'faute')), 'prévisions de vente': ((0, 3, 4), ('gestion', 'comptes')), "vie de l'atelier": ((3, 4), ('gestion', 'gouvernance')),
        'vacances et enfants': ((0, 1, 7), ('actif',)), 'factures de la villa': ((0, 1), ('passif', 'actif')), 'documents à réunir': ((0, 1, 5, 6), ('reprises', 'actif', 'passif')),
        'calendrier de procédure': ((0, 2, 5), ('procedure_prud', 'climat')), 'relations entre associés': ((0, 4, 6), ('resolutions', 'comptes')), 'mutuelle et santé': ((0, 3), ('sommes', 'temps_travail')),
        "recherche d'emploi": ((0,), ('temps_travail', 'sommes')), 'honoraires et suivi': ((0, 5, 6), ('procedure_prud', 'reprises'))},
    'DOS-L03': {
        'séances de kinésithérapie': ((0, 1), ('examen', 'parcours')), 'transports et rendez-vous médicaux': ((0, 1, 4), ('parcours', 'postes')), 'revenus et activité de guide': ((0, 1), ('postes',)),
        'choix des matériaux': ((0, 1, 3), ('finitions', 'menuiserie')), 'réunions de chantier': ((1, 3), ('maconnerie', 'charpente_neuve', 'technique')), 'raccordements et abonnements': ((1, 3, 7), ('technique', 'terrassement')),
        'aménagement du gîte': ((0, 1, 5), ('reparation', 'connaissance')), 'voisinage et chemin': ((0, 1, 6, 7), ('terrassement',)), "échanges avec l'assureur": ((0, 1, 4), ('postes', 'parcours')),
        'devis et artisans': ((0, 1, 3), ('reparation', 'marche')), 'honoraires et suivi': ((0, 1), ('procedure_vente', 'clause'))},
}
CADRES_COURTS = """J'aimerais savoir où nous en sommes pour {o}.
Je reviens vers vous au sujet de {o}, [comme promis|après notre appel|avec un peu de retard].
Avez-vous gardé un papier sur {o} ?
Pour {o}, [rien de nouveau|j'attends toujours une réponse|il faudra patienter jusqu'en {mois}].
J'ai retrouvé une note de {mois} qui parle de {o}.
Le point sur {o} [peut attendre|sera vu {jour}|reste ouvert].
Je joins deux feuillets concernant {o}.
Il y a encore un désaccord sur {o}, [mais rien de grave|à éclaircir de vive voix].
Merci de ne pas oublier {o} [dans votre liste|lors du prochain échange].
On m'a posé une question sur {o} et je n'ai pas su répondre.
En rangeant le dossier, je suis retombé sur {o} : [à classer|à relire|faut-il le garder ?]
Je préfère [parler de vive voix|vous appeler {jour}] à propos de {o}.
Mon avis sur {o} n'a pas changé depuis {mois}.
Quelqu'un a [rappelé|laissé un message] le {date} pour {o}.
Concernant {o}, la dépense serait d'environ {petit}.
Je n'ai pas compris votre remarque sur {o}."""
# Chronologie : on ne parle pas de rééducation avant l'accident ni de bulletin de paie après le départ (sujet ou titre de série -> début, fin).
FENETRES = {
    'photographies et preuves': ('2022-11-15', '2024-12-31'), "recherche d'un autre local": ('2022-12-01', '2024-12-31'),
    'salon professionnel': ('2021-01-01', '2023-05-25'), 'prévisions de vente': ('2021-01-01', '2023-05-25'), "vie de l'atelier": ('2021-01-01', '2023-05-25'),
    'factures de la villa': ('2023-02-01', '2024-12-31'), 'calendrier de procédure': ('2023-07-10', '2024-12-31'), "recherche d'emploi": ('2023-06-25', '2023-09-01'),
    'séances de kinésithérapie': ('2023-07-01', '2024-12-31'), 'transports et rendez-vous médicaux': ('2023-05-01', '2024-12-31'), 'revenus et activité de guide': ('2023-05-01', '2024-12-31'),
    "échanges avec l'assureur": ('2023-05-01', '2024-12-31'), 'choix des matériaux': ('2021-09-14', '2022-12-10'), 'réunions de chantier': ('2021-10-01', '2022-12-10'),
    'raccordements et abonnements': ('2021-10-01', '2023-02-28'), 'aménagement du gîte': ('2022-04-28', '2024-12-31'),
    'Travail/Bulletin de paie': ('2021-01-01', '2023-06-19'), 'Accident/Indemnités journalières': ('2023-05-01', '2024-02-28'), 'Construction/Appel de fonds': ('2021-10-01', '2022-12-16'),
}


# ------------------------------------------------------------------------------------------------ moteur de composition
MOIS = ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre']
JOURS = ['lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi']
_CHOIX = re.compile(r'\[([^\[\]]*\|[^\[\]]*)\]')
_TROU = re.compile(r'\{(\w+)\}')
_ELISION = re.compile(r'\b([Dd])e (avril|août|octobre)\b')
_ARTICLES = ('Le ', 'La ', 'Les ', "L'", 'Un ', 'Une ', 'Aucun ', 'Aucune ', 'Il ', 'Des ', 'Deux ', 'Du ', 'Son ', 'Toute ', 'Tout ', 'Chaque ', 'Sur ', 'En ', 'Certaines ')
_LIE = '\x00'                      # espace insécable provisoire : garde un passage attendu entier sur sa ligne et hors du bruit de lecture


def _hasard(*cle):
    """Tirage propre à chaque pièce : ajouter une pièce ne change pas les autres."""
    return random.Random('|'.join((GRAINE,) + tuple(str(c) for c in cle)))


def date_longue(jour):
    return '%s %s %d' % ('1er' if jour.day == 1 else jour.day, MOIS[jour.month - 1], jour.year)


def montant(valeur, centimes=True):
    entier, reste = divmod(int(round(valeur * 100)), 100)
    texte = '{:,}'.format(entier).replace(',', ' ')
    return '%s%s euros' % (texte, ',%02d' % reste if centimes else '')


def _varier(modele, hasard, jour, noms=()):
    """Remplace les variantes ``[a|b]`` puis les trous ``{date}``, ``{montant}``..."""
    texte = modele
    while _CHOIX.search(texte):
        texte = _CHOIX.sub(lambda m: hasard.choice(m.group(1).split('|')), texte)

    def trou(m):
        nom = m.group(1)
        if nom == 'date':
            return date_longue(jour + datetime.timedelta(days=hasard.randint(-160, 40)))
        if nom == 'mois':
            return hasard.choice(MOIS)
        if nom == 'jour':
            return hasard.choice(JOURS)
        if nom == 'heure':
            return '%d h %02d' % (hasard.randint(8, 18), hasard.choice((0, 15, 20, 30, 45)))
        if nom == 'n':
            return str(hasard.randint(2, 28))
        if nom == 'petit':
            return montant(hasard.randint(18, 190), False)
        if nom == 'montant':
            return montant(hasard.randint(300, 9800) + hasard.choice((0, 0, 0.5, 0.8)))
        if nom == 'nom':
            return hasard.choice(list(noms) or ['un participant'])
        raise KeyError(nom)
    return _ELISION.sub(r"\1'\2", _TROU.sub(trou, texte))


def _contracter(texte):
    """« de le » -> « du », « à les » -> « aux »... après avoir placé un groupe nominal derrière une préposition."""
    for avant, apres in ((' de le ', ' du '), (' de les ', ' des '), (' à le ', ' au '), (' à les ', ' aux ')):
        texte = texte.replace(avant, apres)
    return texte


def _phrase(theme, registre, hasard, jour, noms, deja, page):
    """Une phrase de remplissage : jamais deux fois la même dans le jeu, jamais deux fois le même modèle ni le même objet dans une page."""
    propositions, objets, cadres = THEMES[theme][1].split('\n'), OBJETS[theme].split('|'), CADRES[registre].split('\n')
    texte = ''
    for _ in range(80):
        if hasard.random() < 0.25:
            modele, objet = hasard.choice(propositions), ''
        else:
            modele, objet = hasard.choice(cadres), hasard.choice(objets)
        if modele in page or objet in page:
            continue
        texte = _varier(modele.replace('{o}', objet), hasard, jour, noms)
        texte = _contracter(texte[0].upper() + texte[1:])
        if not objet and hasard.random() < 0.5 and texte.startswith(_ARTICLES):
            texte = _varier(hasard.choice(DEBUTS[registre].split('\n')), hasard, jour, noms) + ' ' + texte[0].lower() + texte[1:]
        if hasard.random() < (0.15 if objet else 0.4):
            texte = texte.rstrip('.') + _varier(hasard.choice(FINS[registre].split('\n')), hasard, jour, noms) + '.'
        if texte not in deja:
            page.update({modele, objet} - {''})
            break
    deja.add(texte)
    return texte


def _proteger(texte, passages):
    for p in passages:
        texte = texte.replace(p, p.replace(' ', _LIE))
    return texte


def _plier(paragraphe):
    return textwrap.wrap(paragraphe, LARGEUR, break_long_words=False, break_on_hyphens=False) or ['']


def _sans_accents(mot):
    return ''.join(c for c in unicodedata.normalize('NFD', mot) if not unicodedata.combining(c))


def _bruiter_mot(mot, hasard):
    """Une faute de lecture plausible ; les chiffres ne sont jamais changés (la réponse doit rester lisible)."""
    fautes = []
    if 'l' in mot[1:]:
        fautes.append(lambda: mot[0] + mot[1:].replace('l', '1', 1))
    if 'rn' in mot:
        fautes += [lambda: mot.replace('rn', 'm', 1)] * 2
    if 'm' in mot[1:]:
        fautes.append(lambda: mot[0] + mot[1:].replace('m', 'rn', 1))
    if _sans_accents(mot) != mot:
        fautes += [lambda: _sans_accents(mot)] * 3
    if len(mot) > 6:
        coupe = hasard.randint(3, len(mot) - 3)
        fautes.append(lambda: mot[:coupe] + ' ' + mot[coupe:])
    if 'e' in mot[1:]:
        fautes.append(lambda: mot[0] + mot[1:].replace('e', 'c', 1))
    return hasard.choice(fautes)() if fautes else mot


def _bruiter(lignes, hasard):
    """Bruit de lecture d'un scan : l/1, rn/m, e/c, accents perdus, mots coupés ou fendus en fin de ligne."""
    rendu, report = [], ''
    for ligne in lignes:
        mots = ([report] if report else []) + ligne.split(' ')
        report = ''
        plat = hasard.random() < 0.15
        sortie = []
        for mot in mots:
            if _LIE in mot or len(mot) < 4 or any(c.isdigit() for c in mot):
                sortie.append(mot)
            elif hasard.random() < 0.13:
                sortie.append(_bruiter_mot(mot, hasard))
            else:
                sortie.append(_sans_accents(mot) if plat else mot)
        dernier = sortie[-1]
        if len(ligne) > 60 and len(dernier) > 7 and dernier.isalpha() and hasard.random() < 0.3:
            coupe = len(dernier) // 2
            sortie[-1], report = dernier[:coupe] + '-', dernier[coupe:]
        rendu.append(' '.join(sortie))
    if report:
        rendu.append(report)
    return rendu


def _mettre_en_page(pages, forme, passages, hasard):
    """Pages (listes de paragraphes) -> texte extrait ; « [Page N] » en tête de page comme ``documents.extract``."""
    if forme == 'txt':
        return '\n'.join(p for page in pages for p in page)
    blocs = []
    for numero, page in enumerate(pages, 1):
        lignes = [ligne for p in page for ligne in _plier(_proteger(p, passages))]
        if forme == 'scan':
            lignes = [MARQUE_OCR] + _bruiter(lignes, hasard)
        blocs.append('[Page %d]\n%s' % (numero, '\n'.join(lignes)))
    return '\n'.join(blocs).replace(_LIE, ' ')


def _tableau(theme, hasard):
    titre, postes, (bas, haut) = TABLEAUX[theme]
    lignes = [titre]
    for poste in hasard.sample(postes, min(len(postes), hasard.randint(4, 7))):
        valeur = hasard.randint(bas, haut)
        lignes.append('%s : %s' % (poste, '%d jours' % valeur if theme == 'postes' else montant(valeur)))
    return lignes


def _long_document(d, echelle, passages, deja):
    """Un des 10 longs documents : page de garde, sommaire, sections, faits aux pages prévues, remplissage par thème."""
    hasard = _hasard('long', d['dossier'], d['chemin'])
    jour = datetime.date.fromisoformat(d['date'])
    avant = jour - datetime.timedelta(days=45)      # les dates citées précèdent celle de la pièce
    pages = [list(d['entete']) + ['Fait le %s' % date_longue(jour), 'SOMMAIRE'] + ['%s, page %d' % (titre, debut) for debut, titre, _ in d['plan']]]
    article = 0
    for numero in range(2, d['pages'] + 1):
        debut, titre, themes = [s for s in d['plan'] if s[0] <= numero][-1]
        page = []
        if numero == debut:
            page.append(titre)
            article = 0
        theme = themes[(numero - debut) % len(themes)]
        if numero == debut or hasard.random() < 0.5:
            article += 1
            sous_titre = hasard.choice(THEMES[theme][0].split('|'))
            page.append(('Article %d.%d - %s' % ([s[0] for s in d['plan']].index(debut) + 1, article, sous_titre)) if d['registre'] in ('contrat', 'cctp') else '%d) %s' % (article, sous_titre))
        corps, vus = [], set()
        for _ in range(max(1, round(hasard.randint(4, 5) * min(1.0, echelle)))):
            corps.append(' '.join(_phrase(theme, d['registre'], hasard, avant, d['noms'], deja, vus) for _ in range(hasard.randint(2, 3))))
        if theme in TABLEAUX and echelle >= 0.5 and hasard.random() < 0.3:
            corps[-1:] = _tableau(theme, hasard)
        for fait in d['faits'].get(numero, ()):
            corps.insert(hasard.randint(0, len(corps)), fait)
        pages.append(page + corps + ['%d/%d' % (numero, d['pages'])])
    return {'dossier': d['dossier'], 'chemin': _chemin(d), 'nature': 'document', 'date': d['date'], 'texte': _mettre_en_page(pages, 'pdf', passages, hasard)}


def _chemin(d):
    return '/Dossiers/%s/%s' % (d['dossier'], d['chemin'])


# -- gabarits des pièces courtes de remplissage : chacun rend (sous-dossier/titre, nature, forme, pages)
def _ouvert(cle, jour):
    debut, fin = FENETRES.get(cle, ('', '9999'))
    return debut <= jour.isoformat() <= fin


def _sujets(dossier, jour):
    return [s for s in sorted(SUJETS[dossier]) if _ouvert(s, jour)]


def _propos(dossier, hasard, jour, nombre, sujet=None):
    """(sujet, phrases) : ``nombre`` phrases, les unes propres au sujet, les autres prises dans les cadres communs."""
    sujet = sujet or hasard.choice(_sujets(dossier, jour))
    noms = [n for n, _ in CORRESPONDANTS[dossier]]
    objets = [o for t in AFFINITES[dossier][sujet][1] for o in OBJETS[t].split('|')]
    communes = nombre // 2
    propres = hasard.sample(SUJETS[dossier][sujet].split('\n'), min(nombre - communes, 5))
    cadres = [c.replace('{o}', o) for c, o in zip(hasard.sample(CADRES_COURTS.split('\n'), communes), hasard.sample(objets, communes))]
    phrases = [_contracter(_varier(p, hasard, jour, noms)) for p in propres + cadres]
    hasard.shuffle(phrases)
    return sujet, phrases


def _auteur(dossier, sujet, hasard):
    return CORRESPONDANTS[dossier][hasard.choice(AFFINITES[dossier][sujet][0])]


def _g_courriel(dossier, hasard, jour):
    recu = hasard.random() < 0.8
    sujet, phrases = _propos(dossier, hasard, jour, hasard.randint(3, 6))
    autre = _auteur(dossier, sujet, hasard)
    de, a = (autre, CABINET) if recu else (CABINET, autre)
    corps = ['De : %s <%s>' % de, 'À : %s <%s>' % a, 'Objet : ' + sujet, hasard.choice(('Bonjour,', 'Maître,' if recu else 'Bonjour,', 'Pour information :', 'Suite à notre échange,'))]
    corps.append(' '.join(phrases))
    if hasard.random() < 0.4:
        corps.append('Par ailleurs : ' + ' '.join(_propos(dossier, hasard, jour, 2)[1]))
    corps.append(hasard.choice(('Bien à vous', 'Cordialement', 'Merci d\'avance', 'Bonne journée')) + ', ' + de[0])
    return 'Courriels/%s %s.eml' % (jour.isoformat(), sujet), 'email_received' if recu else 'email_sent', 'txt', [corps]


def _g_lettre(dossier, hasard, jour):
    sujet, phrases = _propos(dossier, hasard, jour, 6)
    autre = _auteur(dossier, sujet, hasard)[0]
    corps = [autre, 'Le %s' % date_longue(jour), 'Objet : ' + sujet, ' '.join(phrases[:3]), ' '.join(phrases[3:]),
             hasard.choice(('Avec mes salutations distinguées.', 'Je vous prie de croire à ma considération.', 'Dans l\'attente de vous lire.'))]
    return 'Courriers/Lettre %s - %s.pdf' % (autre.title(), sujet), 'document', 'pdf', [corps]


def _g_facture(dossier, hasard, jour):
    societe = hasard.choice(sorted(FOURNISSEURS[dossier]))
    postes = FOURNISSEURS[dossier][societe]
    genre = hasard.choice(('Facture', 'Facture', 'Devis', 'Avoir'))
    numero = '%s-%d%03d' % (societe[:2], jour.year % 100, hasard.randint(100, 999))
    total, corps = 0, ['%s - %s n° %s du %s' % (societe, genre, numero, date_longue(jour))]
    for poste in hasard.sample(postes, hasard.randint(2, len(postes))):
        valeur = hasard.randint(24, 1900)
        total += valeur
        corps.append('%s, quantité %d : %s' % (poste, hasard.randint(1, 9), montant(valeur)))
    corps += ['Total hors taxes : ' + montant(total), hasard.choice(('Paiement à trente jours.', 'Réglé à réception.', 'Escompte refusé.', 'Reste dû sur commande précédente : ' + montant(hasard.randint(30, 700))))]
    return 'Factures et devis/%s %s %s.pdf' % (genre, societe.title(), numero), 'document', 'pdf', [corps]


def _g_serie(dossier, hasard, jour):
    chemin, titre, postes, base = hasard.choice([s for s in SERIES[dossier] if _ouvert(s[0], jour)])
    corps = ['%s, %s %d' % (titre, MOIS[jour.month - 1], jour.year)]
    for rang, poste in enumerate(postes):
        corps.append('%s : %s' % (poste, montant(base * (1, 0.13, 0.62, 0.71)[rang] * hasard.uniform(0.93, 1.07))))
    corps.append(hasard.choice(('Document à conserver.', 'Édité le %s.' % date_longue(jour), 'Valeur au dernier jour du mois.')))
    return '%s %d-%02d.pdf' % (chemin, jour.year, jour.month), 'document', 'pdf', [corps]


def _g_note(dossier, hasard, jour):
    sujet, phrases = _propos(dossier, hasard, jour, 4)
    corps = ['Note du %s - %s' % (date_longue(jour), hasard.choice(('appel de ', 'passage de ', 'message laissé par ')) + _auteur(dossier, sujet, hasard)[0])] + phrases
    corps.append(hasard.choice(('À rappeler {jour}.', 'Rien à faire pour le moment.', 'Classé.', 'Voir avec Me Maugrenon avant le {date}.')))
    corps[-1] = _varier(corps[-1], hasard, jour)
    return 'Notes du cabinet/%s note %s.docx' % (jour.isoformat(), sujet), 'document', 'txt', [corps]


def _g_compte_rendu(dossier, hasard, jour):
    noms = [n for n, _ in CORRESPONDANTS[dossier]]
    pages, possibles = [], _sujets(dossier, jour)
    sujets = hasard.sample(possibles, min(len(possibles), hasard.randint(3, 6)))
    pages.append(['COMPTE RENDU DE RÉUNION du %s' % date_longue(jour), 'Présents : ' + ', '.join(hasard.sample(noms, 3)), 'Points abordés : ' + ', '.join(sujets)])
    for rang, sujet in enumerate(sujets, 1):
        if rang > 1 and rang % 2 == 1:
            pages.append([])
        pages[-1] += ['%d. %s' % (rang, sujet.capitalize()), ' '.join(_propos(dossier, hasard, jour, 7, sujet)[1])]
    return 'Réunions/Compte rendu %s.pdf' % jour.isoformat(), 'document', 'pdf', pages


def _g_bordereau(dossier, hasard, jour):
    possibles = _sujets(dossier, jour)
    sujets = hasard.sample(possibles, min(len(possibles), 6))
    corps = ['BORDEREAU DE PIÈCES remis le %s' % date_longue(jour)]
    corps += ['%d. %s, %s, %d feuillets' % (i, s.capitalize(), _varier('{mois}', hasard, jour), hasard.randint(1, 14)) for i, s in enumerate(sujets, hasard.randint(1, 40))]
    return 'Procédure/Bordereau %s.pdf' % jour.isoformat(), 'document', 'pdf', [corps]


GABARITS = [(_g_courriel, 38), (_g_lettre, 14), (_g_facture, 16), (_g_serie, 12), (_g_note, 10), (_g_compte_rendu, 7), (_g_bordereau, 3)]
NOMS_SCANS = {'DOS-L01': 'Numérisations/Scan_%04d.pdf', 'DOS-L02': 'Numérisations/SCN_%05d.pdf', 'DOS-L03': 'Numérisations/IMG_%04d.pdf'}


def _remplissage(dossier, rang, en_scan, pris):
    hasard = _hasard('remplissage', dossier, rang)
    jour = datetime.date(2021, 3, 1) + datetime.timedelta(days=hasard.randint(0, 1340))
    choix = [(g, p) for g, p in GABARITS if not (en_scan and g is _g_courriel)]
    gabarit = hasard.choices([g for g, _ in choix], [p for _, p in choix])[0]
    if gabarit is _g_serie and not any(_ouvert(s[0], jour) for s in SERIES[dossier]):
        gabarit = _g_lettre
    chemin, nature, forme, pages = gabarit(dossier, hasard, jour)
    if en_scan:
        forme = 'scan'
        chemin = NOMS_SCANS[dossier] % hasard.randint(600, 5999)
        while chemin in pris:
            chemin = NOMS_SCANS[dossier] % hasard.randint(600, 5999)
    base, extension = chemin.rsplit('.', 1)
    suite = 2
    while chemin in pris:
        chemin = '%s (%d).%s' % (base, suite, extension)
        suite += 1
    pris.add(chemin)
    return {'dossier': dossier, 'chemin': '/Dossiers/%s/%s' % (dossier, chemin), 'nature': nature, 'date': jour.isoformat(), 'texte': _mettre_en_page(pages, forme, (), hasard)}


# ------------------------------------------------------------------------------------------------ jeu complet
def lire_questions():
    questions = json.loads(QUESTIONS.read_text(encoding='utf-8'))['questions']
    for q in questions:
        q.setdefault('interdits', [])
        q['piege'] = 'sans_reponse' if q['genre'] == 'sans_reponse' else 'voisine' if q['interdits'] else ''
        q['memoire_attendue'] = ''
    return questions


def generer(echelle=1.0):
    """Le jeu complet, identique à chaque appel pour une même ``echelle`` (voir l'en-tête du fichier)."""
    if not echelle > 0:
        raise ValueError('echelle doit être strictement positive')
    questions = lire_questions()
    passages = {}
    for q in questions:
        for chemin in q['attendus']:
            passages.setdefault(chemin, []).append(q['passage'])
    documents, deja = [], set()
    for dossier in (d['id'] for d in DOSSIERS):
        lot, pris, scans = [], set(), 0
        for d in LONGS:
            if d['dossier'] == dossier:
                lot.append(_long_document(d, echelle, passages.get(_chemin(d), ()), deja))
        for dos, chemin, date, nature, forme, texte in PIECES + VOISINES:
            if dos != dossier:
                continue
            complet = '/Dossiers/%s/%s' % (dossier, chemin)
            pages = [page.split('\n') for page in texte.split('\n\f')]
            lot.append({'dossier': dossier, 'chemin': complet, 'nature': nature, 'date': date,
                        'texte': _mettre_en_page(pages, forme, passages.get(complet, ()), _hasard('piece', complet))})
            scans += forme == 'scan'
            pris.add(chemin)
        reste = max(0, round((PIECES_PAR_DOSSIER - len(lot)) * echelle))
        a_scanner = max(0, round((len(lot) + reste) / 10) - scans)
        lot += [_remplissage(dossier, rang, rang < a_scanner, pris) for rang in range(reste)]
        _hasard('ordre', dossier).shuffle(lot)
        documents += lot
    return {'version': VERSION, 'avertissement': AVERTISSEMENT, 'graine': GRAINE, 'echelle': echelle, 'dossiers': [dict(d) for d in DOSSIERS], 'documents': documents,
            'decisions': {'pieces_ecartees': list(PIECES_ECARTEES), 'memoire': [], 'assertions': [], 'reserves': {}}, 'questions': questions}


def nombre_de_pages(texte):
    return len(re.findall(r'(?m)^\[Page \d+\]$', texte))


def resume(jeu):
    docs = jeu['documents']
    return {'documents': dict(Counter(d['dossier'] for d in docs)), 'scans': sum(MARQUE_OCR in d['texte'] for d in docs),
            'longs': sorted(nombre_de_pages(d['texte']) for d in docs if nombre_de_pages(d['texte']) >= 40), 'mots': sum(len(d['texte'].split()) for d in docs),
            'questions': {m: dict(Counter(q['genre'] for q in jeu['questions'] if q['moitie'] == m)) for m in ('reglage', 'jugement')}}


if __name__ == '__main__':
    import time
    depart = time.perf_counter()
    print(json.dumps(resume(generer()), ensure_ascii=False, indent=1))
    print('Généré en %.1f s, rien n\'a été enregistré.' % (time.perf_counter() - depart))

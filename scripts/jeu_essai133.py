#!/usr/bin/env python3
"""5.6.133 : second jeu d'essai FICTIF « longs documents », gardé pour juger UNE SEULE FOIS la recherche dans les pièces d'un dossier.

``generer(echelle=1.0)`` rend un dictionnaire au même format que ``scripts/jeu_essai132.py`` (dossiers, documents, decisions, questions) :
4 dossiers d'environ 120 pièces (assurance construction, succession, propriété industrielle, transport international), dont 25 documents de
31 à 130 pages. Rien n'est écrit sur le disque. Le jeu a été écrit sans regarder la recherche : ne jamais corriger une question, un fait ou
une page pour améliorer une mesure, et ne jamais s'en servir pour régler quoi que ce soit (toutes les questions sont en moitié « jugement »).

- Tous les noms, sociétés, communes, références et montants sont inventés ; les adresses électroniques sont en ``.test``.
- Les questions sont écrites à la main dans ``tests/data/recherche133/questions.json``. En plus des clés de l'ancien jeu :
  « nature_cas » (scan, annexe, tableau, conclusions, versions, expertise, contrat), « langue » (langue de la pièce), « langue_question »
  (langue de la question : un avocat français interroge aussi en français une pièce étrangère), « formulation » (reprise ou reformulee).
- Trois pièces existent en deux versions, identiques mot pour mot sauf la page de garde et trois faits ; la question précise la version.
- Les scans sont bruités comme dans l'ancien jeu : le passage attendu reste lisible, les mots autour de lui peuvent être abîmés.
- Seul l'outillage (mise en page, bruit de lecture, montants, dates) vient de l'ancien jeu ; aucun texte n'en est repris.

Exemple : python scripts/jeu_essai133.py            # résumé des volumes, sans rien enregistrer
"""
from collections import Counter
import datetime
import importlib.util
import json
from pathlib import Path
import random
import re

RACINE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('jeu_essai132', RACINE / 'scripts' / 'jeu_essai132.py')
outils = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(outils)

QUESTIONS = RACINE / 'tests' / 'data' / 'recherche133' / 'questions.json'
GRAINE = 'axiorhub-5.6.133-jugement'
VERSION = 1
PIECES_PAR_DOSSIER = 120
PAGES_LONG = 30                   # à partir de ce nombre de pages, un document est « long »
MARQUE_OCR = outils.MARQUE_OCR
AVERTISSEMENT = 'Données entièrement fictives (noms, sociétés, communes et références inventés, domaines en .test).'

DOSSIERS = [
    {'id': 'DOS-M01', 'nom': 'Dommages-ouvrage BRUYANDRE c/ ARDILLÈRES', 'client': 'Syndicat des copropriétaires LES TERRASSES DE BRUYANDRE'},
    {'id': 'DOS-M02', 'nom': 'Succession VAUCRESSOL', 'client': 'Sidonie VAUCRESSOL'},
    {'id': 'DOS-M03', 'nom': 'Brevet et marque OPALINDRE c/ VARENGUE', 'client': 'SARL OPALINDRE'},
    {'id': 'DOS-M04', 'nom': 'Avarie de transport GALVERINE / PEÑASORDA', 'client': 'TRANSPORTS GALVERINE SAS'},
]
# Tous les noms propres du jeu (personnes, sociétés, communes) : le test vérifie qu'aucun ne figure dans l'ancien jeu.
NOMS_PROPRES = """Arthozoul Bruyandre Ardillères Foulqueray Draverney Portefaix-Lombreuil Terravolt Virmoutier Nouvrel Qualiverne Coulonval Salvignol Saint-Ourgant Paviolle
Vaucressol Marlotin Puybrachet Roche-Esmerine Castelfranc-Roudil Quatre-Fontaines Brégançol Cifuentes Marrodán Verdina Torrelágrima Urrestarán Grandrupt-Soyer
Opalindre Tillotin Villebrézac Varengue Pulsor Falkenthor Grauwenfels Harrowmere Thistlewick Ostermoor Rouverand-Sicle Opaldrey Malicorne-Bey Hollinbeck
Galverine Port-Cervenoux Kuuranmaan Lumivirran Vuorenkaiho Peñasorda Harbourstone Basterval Brissonne Montorvel Escalada-Rueda Tuomaanpoika""".split()

# ------------------------------------------------------------------------------------------------ phrases de remplissage
# {o} reçoit un objet du thème ; les cadres évitent tout accord avec lui. Variantes [a|b|c], trous {date} {mois} {n} {montant} {nom}.
CADRES = {
    'conclusions': """Le débat ouvert sur {o} [ne change rien au fond|repose sur une lecture partielle|a déjà été tranché entre les parties].
Il est répondu à l'argument relatif à {o} par la pièce n° {n}.
La partie adverse évoque {o} [en une phrase|sans pièce à l'appui|pour la première fois dans ses dernières écritures].
Sur {o}, les échanges de {mois} [se suffisent à eux-mêmes|montrent une position constante|ont été versés in extenso].
Rien, dans le dossier, ne permet de relier {o} [au dommage|à la thèse soutenue|à une faute quelconque].
Le tribunal observera que {nom} n'a rien objecté au sujet de {o} avant le {date}.
L'exposante maintient ce qu'elle a écrit à propos de {o}.
Pour ce qui est de {o}, [une simple lecture chronologique suffit|la charge de la preuve n'est pas inversée|la prudence s'impose].
L'on ne saurait [grossir|réduire] l'importance de {o} [selon les besoins de la cause|au gré des audiences].
Deux courriers, des {date} et suivants, traitent de {o}.
La discussion relative à {o} [est surabondante|n'est reprise que pour mémoire|appelle trois remarques].
Aucune des parties ne produit d'original concernant {o}.""",
    'expertise': """L'expert a consacré {n} minutes à {o}.
S'agissant de {o}, les relevés [concordent|diffèrent légèrement|ont été refaits en fin de journée].
Un croquis coté représente {o} en annexe {n}.
Les explications recueillies sur {o} [sont restées vagues|figurent dans la note du {date}|n'ont pas été contredites].
{nom} attire l'attention sur {o}.
L'état actuel de {o} [ne prête pas à commentaire|résulte d'un usage prolongé|sera rapproché des documents d'origine].
Aucune mesure destructive n'a porté sur {o}.
La fiche n° {n} rassemble les observations sur {o}.
Il a été demandé aux parties de produire, avant {mois}, ce qu'elles détiennent sur {o}.
La comparaison entre {o} et les documents remis [laisse apparaître un écart mineur|est concluante|reste incertaine].
Autour de {o}, l'expert a noté [une teinte différente|un léger jeu|des reprises successives|un marquage effacé].
L'incidence de {o} sur l'évaluation est [nulle|faible|traitée plus loin].""",
    'contrat': """Les règles applicables à {o} [figurent au présent titre|se combinent avec les annexes|ne peuvent être modifiées oralement].
Chaque partie désigne un interlocuteur pour {o}.
Toute question touchant à {o} est [posée par écrit|traitée sous {n} jours ouvrés|examinée lors de la revue annuelle].
Les documents relatifs à {o} sont conservés pendant {n} mois.
Un manquement portant sur {o} [donne lieu à une mise en demeure|est constaté contradictoirement|ouvre un délai de régularisation].
Les parties conviennent que {o} [relève de l'entreprise|reste sans incidence sur les autres obligations|fait partie des obligations accessoires].
La charge de {o} [incombe à celui qui en a la garde|n'est pas transférable|est comprise dans le prix].
Pour {o} comme pour le reste, l'usage professionnel complète le contrat.
Une réclamation sur {o} n'autorise pas à [suspendre les paiements|interrompre l'exécution|retenir des documents].
Le registre tenu pour {o} est ouvert à la consultation [sur demande|deux fois par an|en présence d'un témoin].
Les mots employés à propos de {o} s'entendent dans leur sens courant.
Les frais liés à {o} [sont justifiés par une facture|suivent le sort du principal|se partagent selon l'usage].""",
    'notaire': """Il est donné lecture des éléments relatifs à {o}.
Le compte ouvert pour {o} [est joint|reste provisoire|sera arrêté au jour de la signature].
Au sujet de {o}, {nom} déclare [n'avoir aucune observation|vouloir consulter son conseil|s'en remettre à l'étude].
Le notaire soussigné rapproche {o} des écritures bancaires de {mois}.
Une somme de {montant} est mentionnée pour {o}, à titre de simple indication.
Les droits attachés à {o} [suivent la règle commune|seront précisés dans l'acte définitif|ne donnent lieu à aucun calcul].
Un état descriptif de {o} [demeurera annexé|a été dressé le {date}|est réclamé depuis {mois}].
Les frais avancés pour {o} [entrent en compte|restent à justifier|sont repris à la page {n}].
Rien n'est stipulé quant à {o} dans les actes antérieurs.
Par prudence, l'étude conserve la correspondance sur {o}.
Le traitement réservé à {o} [suppose l'accord de tous|découle des explications qui précèdent|sera revu en cas d'élément nouveau].""",
    'assemblee': """Une question porte sur {o} ; [le syndic promet une réponse écrite|le point est remis à une réunion ultérieure|{nom} apporte des précisions].
Le conseil syndical rend compte de ses démarches concernant {o}.
{nom} regrette le temps perdu sur {o}.
La dépense prévue pour {o} s'élève à {montant}.
Après échange, l'assemblée prend acte de l'état d'avancement de {o}.
Le dossier relatif à {o} peut être consulté [au bureau du syndic|le mardi matin|sur demande écrite].
Un devis concernant {o} avait été sollicité en {mois}.
Plusieurs copropriétaires [soutiennent|contestent] la solution retenue pour {o}.
Le contrat en cours pour {o} [se poursuit|sera comparé à deux autres|arrive à son terme en {mois}].
Il est rappelé que {o} [concerne toutes les cages d'escalier|n'entre pas dans les parties privatives|figure au carnet de l'immeuble].""",
    'constat': """Il est ensuite passé à {o}.
Le procès-verbal mentionne {o} sous le numéro {n}.
Une photographie de {o} est prise à {heure}.
{nom} fournit une explication sur {o}, reproduite sans commentaire.
La description de {o} occupe la fiche {n}.
Interrogée sur {o}, la personne présente [dit ne rien savoir|renvoie à sa hiérarchie|montre un cahier].
Il n'est rien prélevé en ce qui concerne {o}.
L'emplacement de {o} est reporté sur le plan.
Lecture faite des lignes relatives à {o}, aucune rectification n'est demandée.
L'examen de {o} [se prolonge jusqu'à {heure}|est rapide|est repris après une pause].
Des mentions manuscrites [au crayon|à l'encre bleue|peu lisibles] accompagnent {o}.""",
    'commentaire': """Les chiffres relatifs à {o} [proviennent des pièces remises|ont été arrondis|n'appellent pas de correction].
La ligne consacrée à {o} a été rapprochée de la facture n° {n}.
Pour {o}, l'écart constaté en {mois} est de {montant}.
Le tableau suivant ne tient pas compte de {o}.
La méthode suivie pour {o} est [celle de l'exercice précédent|exposée en tête de chapitre|sans influence sur le résultat].
Une vérification par sondage a porté sur {o}.
Les données concernant {o} ont été [saisies le {date}|transmises par {nom}|relues deux fois].
Les cases vides signifient que {o} n'a pas donné lieu à écriture.""",
    'contract_en': """{o} shall be [reviewed once a year|kept in writing|handled by the contact persons named in the Schedule].
Each party bears its own costs in relation to {o}.
Nothing in this clause affects {o}.
A written record of {o} is kept for {n} months.
The parties shall discuss {o} [in good faith|at the first meeting held after {mois}|before taking any further step].
Any delay concerning {o} must be [explained in writing|reported within {n} working days].
Failure to mention {o} does not [amount to a waiver|release the other party].
Words describing {o} [have their ordinary meaning|are to be read with the definitions].
The provisions on {o} [survive the end of the contract|apply to affiliates as well|prevail over earlier correspondence].
On request, a copy of the documents relating to {o} is supplied within {n} days.
For the avoidance of doubt, {o} is not [a condition of payment|part of the price|subject to local custom].
{o} may be [updated by exchange of letters|checked by an outside accountant|delegated to a competent employee].""",
    'gutachten': """{o} wurde am {date} [geprüft|fotografiert|vermessen].
{o} ist in Anlage {n} [dargestellt|beschrieben|aufgeführt].
{o} war bei der Besichtigung [unauffällig|leicht verschmutzt|nur teilweise zugänglich].
{o} entspricht [der Zeichnung|den Angaben des Herstellers|dem Lieferschein].
{o} gab keinen Anlass zu [Beanstandungen|weiteren Fragen|einer Wiederholung].
{o} wird im Folgenden [nicht weiter behandelt|gesondert betrachtet|nur am Rande erwähnt].
Nach Auskunft der Beteiligten wurde {o} im {mois} [gereinigt|neu eingestellt|beschriftet].
{o} ist auf Lichtbild {n} zu erkennen.
Für die Bewertung ist {o} [von geringer Bedeutung|nur ergänzend heranzuziehen|ohne Belang].
{o} wurde [zweimal|mit einem geeichten Gerät|unter gleichen Bedingungen] kontrolliert.
Zwischen den Parteien blieb offen, wie {o} einzuordnen ist.
Zum Umfang der Untersuchung gehört auch {o}.""",
    'cuaderno': """En cuanto a {o}, [no consta reclamación alguna|se estará a lo que resulte de los documentos|las partes guardan silencio].
El contador-partidor ha examinado los papeles relativos a {o}.
Se deja constancia de {o} a los solos efectos informativos.
Respecto de {o}, {nom} manifestó el {date} [su conformidad|que no tenía noticia|que aportaría justificantes].
Los gastos derivados de {o} ascienden a {montant}.
La documentación sobre {o} [se une al expediente|fue remitida en {mois}|está pendiente de traducción].
Nada se ha acordado todavía acerca de {o}.
Para la valoración de {o} se han consultado {n} anuncios de la zona.
Los interesados han tenido a la vista las notas sobre {o}.
Con relación a {o}, [basta remitirse al folio {n}|se sigue el criterio general|procede una breve aclaración].
Se descarta que {o} tenga incidencia en los lotes.""",
    'raportti': """{o} tarkastettiin [paikan päällä|valokuvien avulla|kahteen kertaan].
{o} on kirjattu [pöytäkirjaan|liitteeseen {n}|muistioon] {date}.
Raportissa [mainitaan|luetellaan|esitetään] erikseen {o}.
{o} ei [vaikuta johtopäätöksiin|anna aihetta huomautuksiin|muuta arviota].
{o} vastasi [asiakirjoja|tilausta|sovittua tapaa].
{o} herätti [keskustelua|lisäkysymyksiä] osapuolten kesken.
{o} jäi [tarkistettavaksi|osapuolten selvitettäväksi] {mois}.
{o} näkyy kuvassa {n}.
{o} oli [kunnossa|paikallaan|osittain peitetty] tarkastuksen aikana.
{o} sai numeron {n} tarkastuslistassa.
Tarkastaja pyysi nähtäväksi myös seuraavan kohdan: {o}.
{o} palautettiin omistajalle {date}.""",
}
FINS = {
    'conclusions': ", ainsi qu'il résulte de la pièce n° {n}|, ce que confirme un courriel du {date}|, sans que cela soit sérieusement discuté|, quoi qu'en dise la défense|, et le retard pris en {mois} n'y change rien",
    'expertise': " (cliché n° {n})|, sans réaction des personnes présentes|, sous la réserve habituelle des parties non visibles|, comme indiqué au chapitre précédent|, à {n} centimètres près",
    'contrat': ", sauf urgence dûment établie|, sans formalité particulière|, dans le respect des délais convenus|, chacun pour ce qui le concerne|, à l'exclusion de toute autre conséquence",
    'notaire': ", sous réserve des droits des tiers|, ce dont les comparants prennent acte|, sans reconnaissance de leur part|, tel que détaillé à la page {n}",
    'assemblee': ", sans vote|, ce qui n'appelle pas d'autre remarque|, selon le compte rendu de {mois}|, le tout étant joint à la convocation",
    'constat': ", sans incident|, la porte restant ouverte|, en présence des mêmes personnes|, ce qui est noté sur-le-champ",
    'commentaire': ", toutes choses égales par ailleurs|, sous réserve d'une pièce nouvelle|, avant arrondi",
    'contract_en': ", unless otherwise agreed in writing|, to the extent permitted by law|, subject to the definitions above|, without further notice",
    'gutachten': ", soweit dies ohne Zerlegung möglich war|, was die Parteien zur Kenntnis nahmen|, ohne dass Einwände erhoben wurden|, wie bereits erwähnt",
    'cuaderno': ", salvo error u omisión|, sin perjuicio de terceros|, según se detalla más adelante|, lo que se hace constar",
    'raportti': ", kuten edellä todettiin|, eikä siitä esitetty huomautuksia|, mikäli toisin ei mainita|, osapuolten läsnä ollessa",
}

# Thème -> (intertitres, objets, propositions propres au thème)
THEMES = {
    # ---- DOS-M01, assurance construction
    'reunions': ("Convocations|Déroulement des visites|Pièces réclamées",
                 "la feuille d'émargement|le plan de repérage|le badge d'accès au toit|la liste des clés|l'enregistrement des dires|le calendrier des visites|la salle prêtée par la commune|le bordereau de l'architecte|la notice du fabricant|le dossier des ouvrages exécutés|l'ordre de passage des conseils|le carnet de liaison",
                 """Les conseils ont été entendus [à tour de rôle|par ordre alphabétique].
Une visite des combles techniques [a été ajoutée|n'a pas paru utile].
Les occupants présents [ont ouvert leur porte sans difficulté|ont remis des photographies].
La pluie a [écourté|retardé] la montée en toiture."""),
    'ouvrage': ("Présentation de l'ensemble immobilier|Structure|Équipements communs",
                "la cage d'escalier C|le hall du bâtiment A|le local à vélos|la gaine de ventilation|le mur de refend|le joint de dilatation|la rampe du garage|l'édicule technique|le local poubelles|la dalle du premier niveau|le portique d'entrée|la chaufferie",
                """L'ensemble compte trois bâtiments [reliés par une galerie|posés sur un socle commun].
Les planchers sont en béton [coulé en place|précontraint].
Les logements sont chauffés [par le sol|par des radiateurs à eau].
Le jardin intérieur [recouvre une partie du garage|est fermé la nuit]."""),
    'terrasses': ("La protection lourde|Les évacuations|L'isolant|Les sondages en toiture",
                  "la couche de gravillons|la platine d'évacuation|le trop-plein de l'angle nord|la membrane bitumineuse|le pare-vapeur|la dalle sur plots|la bande de rive|le joint soudé|la crapaudine|la naissance d'eau pluviale|le lanterneau|la costière du lanterneau",
                  """L'isolant [se comprime sous le pied|est gorgé d'eau par endroits].
Des végétaux ont poussé [entre les dalles|près des évacuations].
Les soudures [se décollent à la main|sont régulières dans la partie courante].
Une poche d'eau [subsiste après trois jours secs|a été percée pour essai].
La pente est [presque nulle|inversée sur quelques mètres]."""),
    'sous_sol': ("Le niveau de stationnement|Les parois enterrées|Le réseau d'évacuation",
                 "la cunette centrale|la porte coupe-feu|le caniveau à grille|la cloison des caves|le regard de décantation|le poteau P12|la paroi enterrée côté rue|le marquage au sol|le coffret électrique|le drain extérieur|la bouche d'extraction|la fosse de réception",
                 """Des coulures blanches [descendent le long du mur|cernent les poteaux].
Les places n° {n} et n° {n} [restent sèches|sont évitées par les occupants].
Un ressuage [apparaît après chaque orage|est visible au ras du sol].
Le voile en béton ne présente [aucune armature apparente|que des microfissures]."""),
    'facades': ("L'enduit et les bardages|Les loggias|Les menuiseries",
                "le bardage en bois|l'appui de fenêtre|la sous-face des loggias|l'enduit gratté|le coffre de volet|la couvertine|le joint de menuiserie|le nez de dalle|la descente d'eau|la fixation chimique|le profil de départ|le soubassement",
                """L'enduit est [faïencé|taché de rouille] sur la façade [est|donnant sur le jardin].
Les fixations sont [espacées de {n} centimètres|noyées dans le mastic].
Le bardage [a grisé sans se déformer|a été repeint une fois].
L'eau ruisselle [faute de goutte pendante|à la jonction des deux matériaux]."""),
    'causes': ("Analyse des origines|Chronologie des désordres|Rôle des intervenants",
               "la coordination des lots|le plan d'exécution|la fiche d'autocontrôle|le procès-verbal d'essai|le choix du matériau|l'absence de réserve à la réception|la météo du chantier|la note de calcul|le changement de sous-traitant|le visa de l'architecte|l'avis du contrôleur technique|la date de pose",
               """Le défaut est [d'exécution plutôt que de conception|apparu après le premier hiver].
Les intervenants se sont [renvoyé la responsabilité|succédé sans passage de consignes].
Un essai à l'eau aurait [révélé le problème|coûté peu de chose].
L'entretien courant [n'est pas en cause|a été assuré normalement]."""),
    'couts': ("Chiffrage des postes|Comparaison des devis|Ordonnancement",
              "la base de vie|l'installation de chantier|la dépose de l'isolant|la mission du coordonnateur|le tri des déchets|la remise en état du jardin|la grue mobile|le poste de peinture|la garantie du matériel|le constat avant travaux|l'actualisation des prix|la signalisation provisoire",
              """Le poste est retenu pour {montant}.
Les prix unitaires [sont vérifiés sur trois chantiers voisins|paraissent élevés].
Un aléa de {n} % [est admis|est jugé excessif].
La maîtrise d'oeuvre [est comptée à part|n'est pas incluse]."""),
    'garantie_do': ("Objet du contrat|Étendue dans le temps|Personnes assurées",
                    "la date d'ouverture du chantier|l'attestation des constructeurs|la qualité de souscripteur|la réception des travaux|le transfert de la garantie|la levée des réserves|le montant déclaré des honoraires|la surprime|la liste des intervenants|l'ouvrage provisoire|la déclaration d'achèvement|la modification du projet",
                    """Le contrat profite [aux propriétaires successifs|à celui qui a commandé les travaux].
L'assureur intervient [sans rechercher les responsabilités|avant tout procès].
La garantie commence [un an après la réception|plus tôt dans deux cas].
Le souscripteur remet [chaque avenant|chaque attestation] dans le mois."""),
    'exclusions_do': ("Dommages non couverts|Causes extérieures|Usage anormal",
                      "l'usure normale|le défaut d'entretien|l'incendie|l'explosion|la modification apportée par un occupant|le mobilier|la plantation|la clôture|le fait intentionnel|le retard de livraison|l'économie faite sur les matériaux|la surcharge d'exploitation",
                      """L'assureur ne répond pas [de la guerre civile|des phénomènes naturels déclarés].
Les dommages esthétiques [ne sont pas pris en compte|relèvent d'un autre contrat].
L'abandon de l'immeuble [met fin à la couverture|doit être signalé]."""),
    'gestion_do': ("Instruction des demandes|Rôle de l'expert d'assurance|Paiement et recours|Résiliation",
                   "le numéro de dossier|la visite de l'expert|le rapport préliminaire|la lettre recommandée|la convocation des entreprises|la quittance|le recours contre les responsables|l'emploi de l'indemnité|la demande incomplète|la prime complémentaire|la copie du contrat|l'adresse de correspondance",
                   """L'expert est récusé [une fois|sans avoir à donner de motif].
L'indemnité est [employée aux travaux|versée au syndic].
Un courrier sans pièce jointe [ne fait courir aucun délai|est réputé incomplet].
La prescription est [rappelée dans chaque lettre|interrompue par la désignation d'un expert]."""),
    'marche_etanche': ("Obligations de l'entreprise|Moyens et personnel|Contrôles",
                       "la qualification des soudeurs|l'essai de mise en eau|la protection des terrasses|le stockage des rouleaux|le nettoyage quotidien|le registre de sécurité|la réunion hebdomadaire|la réception du support|l'échantillon témoin|le bruit après vingt heures|le permis de feu|l'accès par l'échafaudage",
                       """Le chef d'équipe [parle français|est présent chaque jour].
Les rouleaux sont stockés [debout|à l'abri du soleil].
Un contrôle est fait [par temps sec|à la fin de chaque zone].
L'entreprise [replie ses installations|rend les clés] le dernier jour."""),
    'finances_marche': ("Prix du marché|Règlement des comptes|Garanties|Litiges",
                        "l'avance forfaitaire|la facture mensuelle|le compte prorata|la révision des prix|la caution de restitution|le décompte final|la retenue pour malfaçon|le délai de paiement|la taxe applicable|le prix global|l'intérêt moratoire|la compensation",
                        """Le prix est [global et ferme|réputé tout comprendre].
Les factures sont adressées [en deux exemplaires|avant le vingt du mois].
Le silence du maître d'oeuvre [ne vaut pas accord|est sans effet].
Le solde est réglé [après la levée des réserves|sur présentation du quitus]."""),
    'vie_copro': ("Points d'information|Budget et contrats|Travaux courants|Questions diverses",
                  "le contrat de nettoyage|la minuterie du hall|la porte du garage|le local à vélos|l'élagage du tilleul|le règlement intérieur|la boîte aux lettres du syndicat|le relevé des compteurs|la fuite du robinet de cour|le stationnement gênant|la peinture des portes palières|le budget prévisionnel|le ravitaillement de la chaufferie|l'enlèvement des encombrants",
                  """Le budget courant [est reconduit|augmente de {n} %].
Les pouvoirs [sont annexés|ont été vérifiés à l'entrée].
La séance est suspendue [quelques minutes|pour compter les voix].
Le contrat de nettoyage [donne satisfaction|sera renégocié]."""),
    'procedure_m01': ("La saisine du tribunal|Les échanges d'écritures|Les mesures d'instruction",
                      "l'assignation du promoteur|l'appel en cause de l'architecte|l'ordonnance commune|la consignation complémentaire|le calendrier du juge|la jonction des instances|le bordereau rectifié|la qualité pour agir|la note du sapiteur|l'incident de procédure|la date de clôture|la constitution tardive",
                      """L'instance a été [suspendue|reprise] après le dépôt du rapport.
Les défendeurs ont [constitué avocat séparément|conclu le même jour].
Le juge a [refusé un nouveau renvoi|fixé un dernier délai]."""),
    'responsabilite_m01': ("L'obligation de résultat|Le devoir de conseil|La réception",
                           "le devoir de conseil|l'obligation de surveillance|la réception sans réserve|le rapport du contrôleur|la fiche technique|le choix de l'isolant|la visite de fin d'année|l'alerte du maçon|la solidité de l'ouvrage|le caractère caché du vice|la chaîne des contrats|l'ordre donné au téléphone",
                           """Le constructeur est [présumé responsable|tenu à un résultat].
Le désordre [rend l'immeuble impropre à sa destination|dépasse la gêne ordinaire].
Aucune cause étrangère n'est [établie|alléguée].
L'architecte [devait surveiller la pose|avait une mission complète]."""),
    'prejudice_copro': ("Les frais exposés|La gêne quotidienne|La dépréciation",
                        "les frais de bâchage|la location de seaux et d'aspirateurs|l'heure supplémentaire du personnel|la vente manquée du lot 14|le bruit des pompes|l'odeur dans les couloirs|la réunion extraordinaire|l'affranchissement|la peinture des paliers|la perte de deux places|le nettoyage des caves|l'inquiétude des familles",
                        """Les occupants ont [placé des bassines|renoncé à utiliser leur terrasse].
Les frais sont [justifiés facture par facture|avancés par le syndicat].
La gêne a duré [plus de deux hivers|jusqu'au bâchage]."""),
    'compte_chantier': ("Rapprochement des écritures|Observations du métreur|Pièces justificatives",
                        "le métré des parois|la benne à gravats|la location de l'échafaudage|la main-d'oeuvre d'appoint|le transport des dalles|le prix du bitume|la réfaction de janvier|la double saisie|l'arrondi des quantités|le bon de livraison|la facture provisoire|l'écart de surface", """Le métré a été [refait sur plan|contrôlé par moitié].
Deux bons [portent le même numéro|n'ont pas été retrouvés].
Les quantités sont exprimées [en mètres carrés|en unités]."""),
    # ---- DOS-M02, succession
    'masse': ("Composition de la masse|Comptes bancaires|Mobilier|Récapitulation",
              "le livret d'épargne|le compte de dépôt|la collection de timbres|la voiture ancienne|l'argenterie|le mobilier du salon|la pension du dernier mois|le trop-perçu de la caisse de retraite|le coffre loué|le bois de chauffage|le portefeuille de titres|la créance sur un voisin",
              """Le solde bancaire est [celui du jour du décès|corrigé des frais].
Le mobilier [est réparti à l'amiable|reste en place].
Les arrérages [reviennent à la succession|ont été restitués]."""),
    'liberalites': ("Donations antérieures|Présents d'usage|Calcul de la réserve",
                    "le chèque remis pour un mariage|le prêt familial jamais écrit|la part réservataire|la donation de la grange|le présent d'usage|l'aide aux études|le bijou de baptême|la quotité disponible|la dispense de rapport|l'acte de donation de 1996|la lettre accompagnant un virement|la réévaluation du bien donné",
                    """La valeur s'apprécie [au jour du partage|selon l'état du bien au jour du don].
Les présents d'usage [ne sont pas comptés|restent proportionnés aux revenus].
La preuve du don [peut se faire par tous moyens|résulte d'un relevé]."""),
    'droits_heritiers': ("Qualité des parties|Options|Attributions envisagées|Charges",
                         "l'acte de notoriété|l'option du conjoint|l'attribution de la grange|le tirage au sort|le lot n° {n}|la taxe d'habitation|l'impôt foncier|la représentation d'un héritier|la procuration|la publicité foncière|le compte d'administration|la prise de possession",
                         """Chaque lot comprend [des meubles et des immeubles|une part d'espèces].
Les frais du partage sont [supportés à proportion|avancés par l'étude].
La signature est prévue [en {mois}|après la purge des délais]."""),
    'maison_fam': ("Description des lieux|État d'entretien|Références du marché",
                   "la cuisine du rez-de-chaussée|l'escalier de pierre|la véranda|la chambre bleue|le pigeonnier|la chaudière au fioul|la salle voûtée|le mur du potager|la grange attenante|le puits|la terrasse pavée|l'installation électrique",
                   """La demeure date [du dix-huitième siècle|en grande partie de 1840].
Les pièces de réception [ont gardé leurs boiseries|sont orientées au sud].
Trois ventes comparables [ont été retenues|datent de moins de deux ans].
Le chauffage [ne dessert pas l'étage|est vétuste]."""),
    'terres': ("Parcelles agricoles|Boisements|Accès et servitudes",
               "la parcelle du bas|la prairie humide|le chemin d'exploitation|la haie bocagère|le fossé mitoyen|la plantation de peupliers|la source captée|la barrière en bois|le verger|la friche du haut|le bail rural|la coupe de {mois}",
               """Le sol est [argileux|de qualité moyenne].
L'accès se fait [par un chemin communal|en traversant la cour].
Les peupliers [arrivent à maturité|ont souffert du vent].
Le prix à l'hectare [varie peu dans le canton|se situe dans la moyenne]."""),
    'objets_art': ("Tableaux et gravures|Horlogerie|Livres et curiosités",
                   "la commode à trois rangs|la gravure encadrée|le service en faïence|la reliure en veau|la tapisserie|le miroir au mercure|la statuette en ivoire végétal|le bureau plat|le cartel d'applique|l'herbier|la carte ancienne|le tapis d'Orient",
                   """L'objet a été [restauré sans soin|examiné à la loupe].
La cote de l'artiste [baisse depuis dix ans|est inexistante].
Une provenance [est inscrite au dos|n'a pu être établie]."""),
    'parts_scea': ("Activité de l'exploitation|Méthode d'évaluation|Comptes retenus",
                   "le cheptel|la cuverie|le matériel de pressage|le stock de fourrage|l'emprunt du hangar|le compte d'associé|la subvention de {mois}|la clause d'agrément|le résultat moyen|la valeur de rendement|la prairie louée|le bâtiment d'élevage",
                   """L'exploitation [dégage un résultat modeste|emploie deux personnes].
La méthode patrimoniale [est préférée|sert de recoupement].
Les statuts [prévoient un agrément|datent de 1988]."""),
    'testament': ("La capacité du testateur|La forme de l'acte|Les témoignages",
                  "l'écriture tremblée|la date portée en marge|le témoignage de l'infirmière|le carnet de visites|le certificat du médecin de famille|le brouillon trouvé dans un livre|l'emploi du mot « léguer »|la signature|la visite du notaire|l'hospitalisation de {mois}|la dictée alléguée|la révocation d'un écrit antérieur",
                  """L'écrit est [entièrement manuscrit|daté et signé].
Les proches [donnent des versions opposées|évoquent une grande fatigue].
La volonté du défunt [ressort de plusieurs lettres|est dénaturée par la demanderesse]."""),
    'indivision': ("La gestion des biens indivis|Les dépenses de conservation|Les revenus",
                   "la facture du couvreur|l'assurance de la maison|la location de la grange|la taxe foncière avancée|la tonte du parc|la clé du portail|la vente du bois|le compte commun|l'accord de tous les indivisaires|la réparation du puits|la fermeture des volets|le relevé de gestion",
                   """Nul n'est tenu de [rester dans l'indivision|supporter seul la charge].
Les dépenses utiles [donnent lieu à remboursement|doivent être prouvées].
Les revenus [ont été laissés en compte|n'ont jamais été partagés]."""),
    'procedure_m02': ("Les actes de la procédure|La médiation du notaire|Les pièces discutées",
                      "le procès-verbal de difficultés|la sommation de produire|la lettre du notaire|l'assignation en partage|la désignation d'un juge commis|la pièce n° {n}|le délai de réponse|la traduction espagnole|l'échange du {date}|l'audience de mise en état|la compétence du tribunal|le désistement partiel",
                      """L'affaire a été [renvoyée deux fois|appelée en {mois}].
Le notaire a [dressé un constat de désaccord|rendu compte au juge].
Les demandes ont été [chiffrées tardivement|modifiées à l'audience]."""),
    'pieces_maison': ("Rez-de-chaussée|Étage|Dépendances",
                      "le buffet de la cuisine|la table à rallonges|la lampe à pétrole|le lit de fer|l'armoire normande|le linge de maison|la batterie de cuivre|l'établi|la brouette|le fauteuil canné|le poste de radio|la machine à coudre|le coffre à bois|la vaisselle dépareillée",
                      """Meubles sans valeur marchande, [laissés sur place|réunis en un seul lot].
Un tiroir [est fermé à clé|contient de la ficelle].
Le plancher [grince|est couvert de journaux]."""),
    'papiers': ("Papiers et correspondance|Titres|Déclarations des parties",
                "la liasse de quittances|l'album de photographies|le livret militaire|le relevé de retraite|le cahier de comptes|la facture du marbrier|le contrat de fermage|l'agenda de 2019|le carnet de chèques|la carte postale|le diplôme|l'enveloppe de timbres",
                """Les papiers sont [triés par année|en désordre].
Une liasse [est placée sous chemise|est rendue après examen].
Les parties déclarent [n'avoir rien détourné|ignorer l'existence d'autres biens]."""),
    # ---- DOS-M03, propriété industrielle
    'technique_brevet': ("L'invention|La description|Le problème posé",
                         "la chambre de dosage|le clapet d'admission|la tige de commande|le corps en laiton|la membrane souple|la vis de réglage|le débit résiduel|la figure {n}|le joint torique|la course du piston|l'étalonnage|la bague de guidage",
                         """L'invention [supprime le débit résiduel|simplifie le nettoyage].
L'homme du métier [n'y était pas conduit|aurait cherché ailleurs].
La description [éclaire les revendications|cite un exemple chiffré]."""),
    'anteriorites': ("La nouveauté|L'activité inventive|Les documents opposés",
                     "le catalogue d'un salon|la thèse de 2004|l'ancien modèle à levier|le prospectus sans date|la vidéo de démonstration|la norme professionnelle|l'extrait de revue|la photographie d'atelier|la divulgation alléguée|le dessin à main levée|la traduction partielle|l'attestation d'un retraité",
                     """Le document [n'a pas date certaine|ne divulgue pas toutes les caractéristiques].
La combinaison [n'allait pas de soi|est reconstruite après coup].
La traduction [comporte des lacunes|n'est pas signée]."""),
    'comparaison': ("La comparaison des appareils|La matérialité des faits|Les équivalents",
                    "la forme du carter|le filetage|la course réglable|la couleur du capot|le marquage|la notice d'emploi|le nombre de billes|la pression de service|le rapport d'essai|la pièce moulée|le graissage|la vue éclatée",
                    """Les deux appareils [remplissent la même fonction|se montent dans le même ordre].
La différence de couleur [est indifférente|ne trompe personne].
L'appareil examiné [vient du stock saisi|porte un numéro effacé]."""),
    'deloyal': ("Le parasitisme|Le démarchage de la clientèle|La confusion",
                "la liste des clients|la brochure copiée|le stand voisin au salon|le courriel publicitaire|la remise de bienvenue|le slogan|la photographie retouchée|la référence de catalogue|le nom du fichier|l'argumentaire commercial|la carte de visite|l'appel aux distributeurs",
                """Les prix pratiqués [sont anormalement bas|suivent les nôtres].
La clientèle [a été trompée|s'est émue de la ressemblance].
La brochure [reprend trois photographies|est parue en {mois}]."""),
    'prejudice_pi': ("L'atteinte au monopole|La banalisation|Les frais engagés",
                     "la dévalorisation de l'invention|le coût de la veille|la baisse des commandes|l'investissement d'outillage|l'effort de publicité|la négociation avortée|la perte d'un distributeur|le temps du bureau d'études|la réputation de fiabilité|la publication du jugement|la note de l'expert-comptable|l'effet d'entraînement",
                     """Le trouble commercial [est certain|dépasse les ventes manquées].
Les investissements [n'ont pas été amortis|se chiffrent à {montant}].
La publication [est une réparation adaptée|informera la clientèle]."""),
    'procedure_m03': ("La procédure|Les parties|La recevabilité",
                      "l'ordonnance autorisant la saisie|l'inscription au registre|le pouvoir du gérant|la mise sous séquestre|l'annuité du brevet|la compétence exclusive|la tierce intervention|la date de l'assignation|la requête du {date}|le secret des affaires|le tri des documents|la traduction jurée",
                      """L'action est [recevable|engagée dans les délais].
Les documents confidentiels [ont été triés|restent sous enveloppe].
La titularité [n'est plus discutée|résulte du registre]."""),
    'atelier': ("Accès aux locaux|Atelier de montage|Stock et expédition",
                "l'établi n° {n}|la presse à injecter|le bac de clapets|la zone d'emballage|la caisse à outils|le tableau de service|le moule en deux parties|la balance|la palette filmée|le rayonnage du fond|l'imprimante à étiquettes|le chariot",
                """L'atelier est [en activité|propre et éclairé].
Cinq personnes [travaillent aux postes|sont priées de ne rien déplacer].
Les étiquettes [portent un code|sont vierges]."""),
    'documents_saisis': ("Bureau d'études|Comptabilité|Remise et clôture",
                         "le classeur vert|la facture d'outillage|le plan au format A3|le courriel imprimé|la fiche de lot|le tarif public|le bon de commande|la clé de stockage|la nomenclature|le cahier de réunion|l'organigramme|le certificat de conformité",
                         """Une copie est [placée sous scellé|remise à l'huissière].
Le poste informatique [est verrouillé|appartient à un stagiaire].
Le classeur [compte {n} feuillets|est rendu]."""),
    'ventes': ("Volumes|Canaux de vente|Rapprochement comptable",
               "le journal des ventes|l'avoir de {mois}|la vente aux distributeurs|le retour sous garantie|le prix catalogue|le canal en ligne|la remise de fin d'année|la série spéciale|le numéro de lot|l'échantillon gratuit|la facture pro forma|la saisonnalité",
               """Les volumes sont [extraits du journal des ventes|recoupés avec les lots].
Les échantillons [sont exclus|ne sont pas facturés].
Le quatrième trimestre [est le plus fort|pèse {n} % de l'année]."""),
    'marge': ("Coûts et marges|Hypothèses|Méthode de calcul",
              "l'achat de laiton|la main-d'oeuvre directe|l'amortissement du moule|le transport|l'emballage|la quote-part de loyer|la garantie|la commission des agents|l'énergie|la rémunération du capital|le rebut|la sous-traitance",
              """Les coûts fixes [ne sont pas déduits|sont neutralisés].
Le report des ventes est estimé [avec prudence|client par client].
Le calcul retient [trois exercices|une moyenne pondérée]."""),
    'marques': ("Signes en présence|Domaines réservés|Présentation des produits",
                "le logo en goutte|la police de caractères|le conditionnement|la vitrine en ligne|la classe de produits|le catalogue imprimé|l'enseigne de salon|la couleur turquoise|la publicité comparative|le dépôt à l'étranger|le sous-titre|l'étiquette dorsale",
                """Chaque partie [respecte l'univers de l'autre|garde sa charte graphique].
Les signes [ne sont pas associés|sont employés sans abréviation].
Un tableau des produits [est tenu à jour|figure en annexe]."""),
    'vie_accord': ("Suivi de l'accord|Notifications|Dispositions générales",
                   "la réunion de suivi|la lettre d'alerte|le changement d'actionnaire|la cession d'une marque|la confidentialité|l'adresse de notification|la traduction de l'accord|la bonne foi|l'annulation d'une clause|la tolérance passée|l'archivage|la signature électronique",
                   """Une alerte est [envoyée par lettre|suivie d'un échange sous {n} jours].
L'accord [lie les ayants cause|remplace les courriers antérieurs].
La nullité d'une clause [n'atteint pas les autres|est réparée de bonne foi]."""),
    # ---- DOS-M04, transport international
    'organisation': ("Objet et documents|Commandes|Matériel",
                     "la confirmation de commande|la lettre de voiture|le planning hebdomadaire|la semi-remorque|la plaque d'immatriculation|le certificat d'agrément|le numéro d'urgence|la langue des échanges|le portail de rendez-vous|la remorque de rechange|la palette échangée|le carnet d'entretien",
                     """Une commande est [confirmée le jour même|annulable la veille].
Le matériel est [propre et sec|contrôlé avant chaque départ].
La lettre de voiture [accompagne la marchandise|est établie en trois exemplaires]."""),
    'chargement': ("Chargement et déchargement|Emballage|Protocole de sécurité",
                   "le quai n° {n}|le hayon|la sangle|le tapis antiglisse|la cale en bois|le plan de charge|le film étirable|la rampe mobile|le protocole de sécurité|le gilet fluorescent|le pesage|le bon d'enlèvement",
                   """L'expéditeur [emballe et marque les colis|fournit les cales].
Le conducteur [vérifie l'état apparent|reste hors de la zone de levage].
Le poids est [indiqué par écrit|vérifié à la bascule]."""),
    'responsabilite_tr': ("Prise en charge|Limites de responsabilité|Retards|Réclamations",
                          "la réserve sur la lettre de voiture|le retard de livraison|le manquant|la perte partielle|le plafond au kilo|la déclaration de valeur|l'instruction du donneur d'ordre|le cas fortuit|la contre-expertise|la preuve de l'état au départ|le vice propre|la mise en cause d'un confrère",
                          """Le transporteur répond [de ses préposés|de la marchandise pendant le voyage].
L'indemnité [est calculée au poids|ne dépasse pas la valeur].
Une réserve doit être [précise et motivée|signée des deux parties]."""),
    'prix_tr': ("Tarifs|Facturation|Suppléments",
                "le péage|la facture bimensuelle|le supplément de week-end|la commission de change|l'acompte|la remise de volume|le tarif des lots partiels|la relance|l'écart de poids|la taxe routière|le litige de facture|le relevé de compte",
                """Les factures sont payables [à trente jours|le quinze du mois suivant].
Un supplément [est annoncé avant le départ|figure sur une ligne à part].
Aucune retenue [n'est faite d'office|n'est admise sans accord]."""),
    'annexes_tr': ("Fiches de ligne|Consignes|Modèles",
                   "la fiche de ligne n° {n}|le modèle de réserve|la liste des entrepôts|l'horaire d'ouverture|la carte des aires|la consigne de lavage|le code couleur|le numéro de quai|la grille des lots partiels|la liste des contacts|le formulaire d'incident|la check-list de départ",
                   """Les horaires [changent en été|sont ceux de l'entrepôt].
La fiche est [affichée en cabine|mise à jour en {mois}].
Le formulaire [tient sur une page|est rempli au stylo]."""),
    'dommage': ("Les circonstances|La valeur de la marchandise|Le lien avec le transport",
                "le procès-verbal de déchargement|la facture commerciale|le certificat d'origine|la caisse en contreplaqué|la photographie du quai|le témoignage du cariste|le bruit entendu au freinage|la housse déchirée|le rapport du bureau technique|la commande de remplacement|la pièce voisine|le montage provisoire",
                """Le colis [penchait à l'arrivée|a été isolé dans un hangar].
La marchandise [avait été contrôlée au départ|n'a pas été refusée].
Le rapport du bureau technique [a été communiqué|conclut dans le même sens]."""),
    'procedure_m04': ("L'instance|La loi applicable|Les parties en cause",
                      "la convention internationale|la traduction finnoise|l'appel en garantie du sous-traitant|la clause de compétence|le délai d'un an|l'assignation du {date}|la lettre de l'assureur|la qualité du destinataire|la subrogation|la pièce n° {n}|le renvoi à {mois}|la constitution d'avocat",
                      """La convention [s'applique de plein droit|écarte la clause contraire].
Le délai [a été suspendu par la réclamation|court depuis la livraison].
Le sous-traitant [n'a pas conclu|a constitué avocat]."""),
    'mesures': ("Notes du technicien|Réglages|Correspondance des fichiers",
                "la sonde n° {n}|la batterie de l'enregistreur|le fuseau horaire|la sonde de soufflage|le dégivrage|la porte latérale|la position satellite|le relevé manuel|l'écart entre deux sondes|le fichier de sauvegarde|la vitesse moyenne|l'étalonnage de {mois}",
                """L'enregistreur [mesure toutes les heures|garde trente jours de données].
Les heures sont données [en heure locale|sans correction].
La consigne [était de cinq degrés|est inscrite en cabine]."""),
    # ---- anglais
    'en_definitions': ("Interpretation|Parties and notices", "the Technical File|the Effective Date|the list of affiliates|the notice address|the meaning of Net Sales|the reference currency|the steering committee|the language of the contract|the signature page|the numbering of clauses|the working day calendar|the order of precedence",
                       """Headings are [for convenience only|not part of the contract].
The singular includes the plural [and vice versa|where the context so requires].
Notices are [sent by courier|effective on the second working day after dispatch]."""),
    'en_grant': ("Scope of the licence|Know-how|Quality control", "the use of the drawings|the training of technicians|the quality manual|the sample inspection|the marking of products|the visit to the workshop|the catalogue wording|the technical assistance|the choice of subcontractors|the storage of moulds|the reference sample|the user manual",
                 """The Licensee shall [respect the quality manual|submit two samples a year].
Know-how is [handed over in stages|listed in the Technical File].
Technical assistance is [limited to {n} days|charged at cost]."""),
    'en_royalty': ("Statements|Records and audit|Taxes", "the quarterly statement|the currency conversion|the audit of accounts|the late payment charge|the withholding certificate|the credit note|the returned goods|the bank details|the rounding of figures|the promotional sample|the intercompany sale|the overpayment",
                   """Statements are sent [within {n} days of each quarter|even if no sale took place].
Returned goods are [deducted|shown separately].
An audit may take place [once a year|during office hours]."""),
    'en_confid': ("Confidential information|Developments|Publicity", "the access list|the locked cabinet|the return of documents|the press release|the disclosure to a bank|the laboratory notebook|the photograph of the workshop|the exchange of test data|the undertaking signed by staff|the trade fair|the public domain exception|the draft publication",
                  """Information is confidential [whether marked or not|for five years after disclosure].
Copies are [numbered|destroyed on request].
A press release is [approved by both parties|sent in draft]."""),
    'en_term': ("Duration|Default|Consequences", "the renewal notice|the remedy period|the remaining stock|the change of control|the final account|the handover meeting|the insolvency of a party|the return of moulds|the partial breach|the transition plan|the surviving clauses|the last shipment",
                """The contract runs [for ten years|from the Effective Date].
A breach may be [remedied within {n} days|notified by letter].
Remaining stock may be [sold for six months|bought back at cost]."""),
    'en_schedules': ("Lists and forms|Contacts|Technical tables", "the form of statement|the list of drawings|the contact sheet|the spare part number|the packaging sheet|the delivery slot|the inspection form|the storage temperature|the colour chart|the test bench|the training calendar|the shipping label",
                     """The list is [updated every year|signed by both project managers].
Forms are [completed in English|sent electronically].
Drawings are [numbered from 1 to {n}|kept in two sets]."""),
    'en_cover': ("Scope of cover|Attachment and termination of risk|Basis of valuation", "the declared voyage|the invoice value|the storage in transit|the loading operation|the general average contribution|the reefer unit|the open cover|the certificate|the additional premium|the consolidation warehouse|the change of route|the salvage charge",
                 """Cover starts [when the goods leave the warehouse|on loading].
Cover ends [on delivery|after {n} days in storage].
Value is [the invoice plus ten per cent|declared before departure]."""),
    'en_exclusions': ("General exclusions|Unfit vehicles|Particular goods", "the ordinary leakage|the inherent vice|the wilful act|the delay in transit|the missing document|the unfit vehicle|the loss of market|the used machinery|the scratched paintwork|the uninspected container|the customs seizure|the unexplained shortage",
                      """Insurers do not pay for [delay|loss of market].
Used machinery is [covered against total loss only|subject to survey].
The burden of proof [rests on Insurers|is not reversed]."""),
    'en_claims': ("Notification|Survey|Payment", "the notice of loss|the survey fee|the photograph at delivery|the letter to the carrier|the original invoice|the claims handler|the recovery action|the provisional payment|the translation of papers|the repair estimate|the bank reference|the closing letter",
                  """Notice is given [at once|by email and letter].
The surveyor is [chosen from the list|paid by the claimant and reimbursed].
Payment is made [within {n} days of agreement|to the holder of the certificate]."""),
    # ---- allemand
    'de_auftrag': ("Gegenstand des Auftrags|Übergebene Unterlagen|Ortstermin", "der Lieferschein|die Patentschrift|das Anschreiben des Anwalts|die Bedienungsanleitung|der Kaufbeleg|die Verpackung|das Protokoll des Ortstermins|der Prüfplan|die Fotomappe|die Vollmacht|der Zeitplan|das Typenschild",
                   """Der Auftrag wurde [schriftlich erteilt|im {mois} erweitert].
Die Parteien waren [ordnungsgemäß geladen|durch ihre Anwälte vertreten].
Die Unterlagen sind [vollständig|teilweise nur in Kopie vorhanden]."""),
    'de_aufbau': ("Gehäuse und Antrieb|Dosierkammer|Einzelteile", "das Gehäuse|der Antrieb|die Dosierkammer|der Dichtring|die Führungsbuchse|der Deckel|die Stellschraube|das Einlassventil|der Kugelsitz|die Grundplatte|der Anschlussstutzen|das Gewinde",
                  """Das Gehäuse besteht aus [Messing|vernickeltem Stahl].
Die Einzelteile lassen sich [ohne Werkzeug|nur mit einem Spezialschlüssel] lösen.
Gewicht und Maße sind [in einer Tabelle zusammengestellt|auf dem Datenblatt angegeben]."""),
    'de_messungen': ("Versuchsaufbau|Messreihen|Auswertung", "der Prüfstand|die Laborwaage|die Messreihe {n}|die Umgebungsluft|das Testmedium|der Druckaufnehmer|die Pumpfrequenz|das Messprotokoll|die Kalibrierung|der Zulaufbehälter|die Nullprobe|der Mittelwert",
                     """Die Versuche fanden [im klimatisierten Labor|an zwei Tagen] statt.
Als Testmedium diente [destilliertes Wasser|eine Salzlösung].
Die Streuung liegt [im üblichen Rahmen|unter der Nachweisgrenze]."""),
    'de_vergleich': ("Merkmalsanalyse|Stand der Technik|Auslegung", "die Merkmalsgliederung|der Oberbegriff|die Zeichnung Figur {n}|das Ausführungsbeispiel|die Lehre des Patents|der Fachmann|die Entgegenhaltung|der Unteranspruch|die Übersetzung|die Funktionsbeschreibung|der Schutzbereich|das ältere Modell",
                     """Der Fachmann ist [ein Maschinenbauingenieur|mit Dosierpumpen vertraut].
Die Auslegung folgt [dem Wortlaut|der Beschreibung].
Die Gliederung wurde [mit den Parteien abgestimmt|unverändert übernommen]."""),
    'de_ergebnis': ("Zusammenfassung|Anlagenverzeichnis|Schlussbemerkung", "das Anlagenverzeichnis|die Rückgabe der Muster|der Datenträger|die Schlussrechnung|die Stellungnahme der Gegenseite|die Aufbewahrung|das Literaturverzeichnis|die Ergänzungsfrage|der Versandnachweis|die Unterschrift|die Zweitausfertigung|das Glossar",
                    """Die Muster werden [versiegelt aufbewahrt|an das Gericht zurückgesandt].
Ergänzende Fragen können [bis {mois}|schriftlich] gestellt werden.
Das Gutachten umfasst [mehrere Anlagen|eine Fotomappe]."""),
    # ---- espagnol
    'es_antecedentes': ("Antecedentes familiares|Título sucesorio|Actuaciones previas", "el certificado de defunción|la declaración de herederos|el libro de familia|la traducción jurada|la reunión de mayo|el poder notarial|la carta del abogado francés|el domicilio del causante|la aceptación de la herencia|el acta de presencia|la ley aplicable|el primer matrimonio",
                        """El causante residía [en Francia|entre ambos países].
Los herederos comparecen [por sí mismos|representados].
Las actuaciones comenzaron [en {mois}|a petición de los hijos]."""),
    'es_inventario': ("Bienes inmuebles|Dinero y valores|Muebles y otros bienes", "el mobiliario del salón|la cuenta corriente|el ajuar doméstico|la nevera|el cuadro del pasillo|la bicicleta|el fondo de inversión|la caja de herramientas|el toldo de la terraza|la devolución de un seguro|el reloj de pared|la vajilla",
                      """Los muebles tienen [escaso valor|un valor sentimental].
Las cuentas se toman [a la fecha del fallecimiento|según certificado].
La descripción coincide [con el Registro|con el catastro]."""),
    'es_pasivo': ("Deudas|Gastos de conservación|Gastos deducibles", "el recibo de la luz|la factura del fontanero|el impuesto municipal|la minuta del letrado|el seguro del hogar|la limpieza de la terraza|la reparación de la persiana|el servicio de jardinería|la comisión bancaria|el certificado energético|la mudanza|la factura del agua",
                  """Los recibos fueron pagados [por doña Sidonie|con cargo a la cuenta común].
Las facturas carecen [de fecha|de número].
Los gastos se reparten [por mitad|en proporción a las cuotas]."""),
    'es_adjudicaciones': ("Formación de lotes|Compensaciones|Entrega de bienes", "el lote primero|la entrega de llaves|la inscripción registral|el sorteo|la compensación en metálico|el lote segundo|la fecha de efectos|la cuota legitimaria|el acta de entrega|la firma de la escritura|la conformidad de los herederos|el inventario de llaves",
                          """Los lotes son [de valor semejante|susceptibles de ajuste].
La entrega se hará [ante testigos|el día de la firma].
Los gastos de inscripción [corren a cargo de cada adjudicatario|se anticipan]."""),
    'es_anexos': ("Documentos unidos|Plazos y recibos|Correspondencia", "el plano de la vivienda|la fotografía de la fachada|el recibo de enero|el extracto bancario|la nota simple|la tasación|el contrato de suministro|la copia del pasaporte|el informe del administrador|el índice de documentos|la carta certificada|el justificante de transferencia",
                  """Se une copia [simple|cotejada].
Los originales quedan [en la notaría|en poder de los hijos].
La numeración sigue [el orden de entrega|el índice]."""),
    # ---- finnois
    'fi_toimeksianto': ("Toimeksianto|Osapuolet|Asiakirjat", "Rahtikirja|Toimeksiantokirje|Kutsu tarkastukseen|Valtakirja|Osanottajaluettelo|Vakuutuskirja|Kauppalasku|Aikataulu|Käännös|Yhteystietoluettelo|Pakkausluettelo|Sähköpostiviesti",
                        """Osapuolet [kutsuttiin kirjallisesti|olivat edustettuina].
Asiakirjat saatiin [sähköpostitse|kahdessa erässä].
Toimeksianto [vahvistettiin puhelimitse|koski kahta kollia]."""),
    'fi_lastaus': ("Lastaus|Sidonta|Pakkaus", "Trukki|Puulaatikko|Suojapeite|Kuormatila|Lastauslaituri|Kulmasuoja|Merkintä kyljessä|Nostolenkki|Lattiapinta|Kitkamatto|Kiristin|Kuormakirjan kopio",
                   """Lastaus kesti [noin kaksi tuntia|iltapäivään asti].
Kuormatila oli [kuiva ja puhdas|lakaistu].
Pakkaus oli tehty [vanerista|tehtaan ohjeen mukaan]."""),
    'fi_vauriot': ("Havainnot|Mittaukset|Muut osat", "Laakeripesä|Suojakansi|Akselin pää|Maalipinta|Pulttiliitos|Tiiviste|Hammaspyörä|Tyyppikilpi|Kiinnityslevy|Voitelunippa|Sivulaippa|Mittauspiste {n}",
                   """Pinta puhdistettiin [ennen mittausta|liuottimella].
Mittaus toistettiin [kolme kertaa|toisella laitteella].
Muut osat olivat [ehjät|pölyn peitossa]."""),
    'fi_syyt': ("Syiden arviointi|Matkan kulku|Vaihtoehtoiset selitykset", "Ajoreitti|Säätiedote|Lauttalippu|Taukopaikka|Kuljettajan kertomus|Ajopäiväkirja|Tien kunto|Jarrutus|Purkaustapa|Aikajana|Vastaava kuljetus|Satama-alue",
                """Sää oli [pilvinen|tyyni].
Reitti oli [tavanomainen|etukäteen sovittu].
Aikajana perustuu [asiakirjoihin|kuljettajan kertomukseen]."""),
    'fi_kustannukset': ("Kustannusarvio|Liitteet|Loppulausunto", "Tarjouspyyntö|Varastointi|Tarkastuspalkkio|Matkakulu|Kuvaliite|Allekirjoitus|Varaosaluettelo|Toimitusaika|Vastine|Jakelulista|Laskelma {n}|Arvonlisävero",
                        """Hinnat on ilmoitettu [ilman arvonlisäveroa|euroina].
Tarjouksia pyydettiin [kahdelta konepajalta|kirjallisesti].
Liitteet on numeroitu [juoksevasti|saapumisjärjestyksessä]."""),
}

# Tableaux de remplissage : (titre, en-têtes, libellés, colonnes). Une colonne : ('eur', bas, haut), ('n', bas, haut), ('pct', bas, haut), ('temp', bas, haut), ('mot', 'a|b').
TABLES = {
    'compte_chantier': [
        ('Métré et prix unitaires', 'Ouvrage | Quantité | Prix unitaire HT', 'Béton de propreté|Armatures en barres|Coffrage courant|Isolant en panneaux|Dalles sur plots|Bande de rive|Enduit gratté|Peinture de sol|Cloison de cave|Garde-corps provisoire|Grille d\'entrée d\'air|Canalisation enterrée|Regard en béton|Terre végétale', [('n', 4, 960), ('eur', 6, 340)]),
        ('Heures de régie', 'Tâche | Heures | Montant HT', 'Nettoyage du niveau bas|Reprise de réservation|Manutention|Garde du chantier|Pompage provisoire|Rebouchage|Balisage|Dépose de clôture|Tri des bennes|Attente de grue', [('n', 2, 64), ('eur', 90, 3100)]),
        ('Compte prorata', 'Dépense | Trimestre | Montant HT', 'Eau du chantier|Électricité du chantier|Location de sanitaires|Panneau de chantier|Téléphone de la base de vie|Bennes communes|Produits d\'entretien|Remplacement de cadenas', [('mot', '1er|2e|3e|4e'), ('eur', 60, 2400)]),
        ('Approvisionnements', 'Matériau | Bon n° | Montant HT', 'Ciment|Sable|Gravier|Parpaings|Treillis|Bois de coffrage|Quincaillerie|Gaines|Isolant|Mortier colle', [('n', 1010, 9890), ('eur', 140, 8700)])],
    'objets_art': [
        ('Relevé par numéro', 'N° et objet | Estimation | Avis', 'Paire de bougeoirs|Fauteuil à dossier plat|Coffret de voyage|Encrier en faïence|Vase à col étroit|Boîte à épices|Lithographie sans cadre|Petit bronze animalier|Éventail peint|Baromètre|Globe terrestre|Missel relié', [('eur', 40, 2900), ('mot', 'bon état|usures|restauration ancienne|manque')])],
    'ventes': [
        ('Prix catalogue par référence', 'Référence | Tarif public HT | Remise', 'OD-110|OD-120|OD-140|OD-160|OD-200|OD-210|OD-240|OD-300|OD-315|OD-400', [('eur', 180, 990), ('pct', 2, 18)]),
        ('Ventes de pièces détachées', 'Pièce | Quantité | Montant HT', 'Clapet|Joint torique|Bague|Vis de réglage|Capot|Ressort de rechange|Raccord droit|Raccord coudé|Notice|Pochette de joints', [('n', 12, 940), ('eur', 90, 9800)])],
    'marge': [
        ('Charges par nature', 'Charge | Exercice précédent | Exercice en cours', 'Laiton|Visserie|Emballages|Transport|Électricité|Commissions|Assurance|Entretien des presses|Outillage|Honoraires techniques|Intérim|Fournitures de bureau', [('eur', 900, 88000), ('eur', 900, 88000)]),
        ('Temps de fabrication', 'Opération | Minutes par pièce | Rebut', 'Moulage|Ébavurage|Perçage|Montage|Réglage|Essai à l\'eau|Marquage|Mise en boîte', [('n', 1, 19), ('pct', 1, 6)])],
    'mesures': [
        ('Journal de la remorque', 'Date et heure | Lieu | Température | Porte', '', None),
        ('Consommation et distance', 'Tronçon | Kilomètres | Litres', 'Tronçon A|Tronçon B|Tronçon C|Tronçon D|Tronçon E|Tronçon F|Tronçon G|Tronçon H|Tronçon J|Tronçon K', [('n', 38, 610), ('n', 12, 205)])],
}
LIEUX = ['dépôt de Port-Cervenoux', 'route du littoral', 'rocade nord', 'plateau de Vernage', 'pont des Salines', 'zone du Grand Clos', 'vallée des Orgues', 'poste de contrôle', 'entrée de ville', 'quai de transit']


# ------------------------------------------------------------------------------------------------ les longs documents
# plan : (page de début, titre, thèmes) ; faits : page -> blocs écrits à la main (réponses et faits voisins trompeurs) ; un bloc est un paragraphe ou un tableau (liste de lignes).
CCAP = {
    'pages': 36, 'registre': 'contrat', 'noms': ["l'entreprise"], 'jumeau': 'ccap',
    'plan': [(2, 'CHAPITRE 1 - OBJET ET DÉLAIS', ['marche_etanche']), (12, 'CHAPITRE 2 - EXÉCUTION ET SANCTIONS', ['marche_etanche', 'finances_marche']), (22, 'CHAPITRE 3 - PRIX ET INTERVENANTS', ['finances_marche']), (32, 'CHAPITRE 4 - FIN DU MARCHÉ', ['finances_marche', 'marche_etanche'])]}
PARTAGE = {
    'pages': 40, 'registre': 'notaire', 'noms': ['Mme Sidonie VAUCRESSOL', 'M. Thibault VAUCRESSOL', 'Mme Inès MARLOTIN'], 'jumeau': 'partage',
    'plan': [(2, 'PREMIÈRE PARTIE - COMPARUTION ET MASSE À PARTAGER', ['droits_heritiers', 'masse']), (17, 'DEUXIÈME PARTIE - LIBÉRALITÉS', ['liberalites']), (28, 'TROISIÈME PARTIE - ATTRIBUTIONS ET SOULTES', ['droits_heritiers', 'masse'])]}
COEXISTENCE = {
    'pages': 32, 'registre': 'contrat', 'noms': ['OPALINDRE'], 'jumeau': 'coexistence',
    'plan': [(2, 'TITRE I - SIGNES ET PRODUITS', ['marques']), (14, 'TITRE II - VIE DE L\'ACCORD', ['vie_accord']), (24, 'TITRE III - MANQUEMENTS', ['vie_accord', 'marques'])]}
LONGS = [
    # ================================ DOS-M01
    {'dossier': 'DOS-M01', 'chemin': 'Expertise/Rapport d\'expertise judiciaire Coulonval.pdf', 'date': '2025-06-20', 'pages': 130, 'registre': 'expertise',
     'noms': ['M. NOUVREL', 'Mme DRAVERNEY', 'le conseil du promoteur', 'le représentant de TERRAVOLT'],
     'entete': ["RAPPORT D'EXPERTISE JUDICIAIRE", 'Évariste COULONVAL, ingénieur, expert désigné par le tribunal judiciaire de Saint-Ourgant', 'Résidence LES TERRASSES DE BRUYANDRE, bâtiments A, B et C',
                'Syndicat des copropriétaires c/ MUTUELLE DES ARDILLÈRES et autres'],
     'plan': [(2, '1. MISSION ET RÉUNIONS', ['reunions']), (16, "2. DESCRIPTION DE L'OUVRAGE", ['ouvrage']), (30, '3. DÉSORDRES EN TOITURE-TERRASSE', ['terrasses']), (58, '4. DÉSORDRES EN SOUS-SOL', ['sous_sol']),
              (78, '5. FAÇADES ET BALCONS', ['facades']), (96, '6. ORIGINES ET RESPONSABILITÉS', ['causes']), (112, '7. REMÈDES ET COÛTS', ['couts']), (124, '8. AVIS FINAL', ['couts', 'causes'])],
     'faits': {7: ["À la deuxième réunion, l'architecte est arrivé avec une heure de retard et n'a pas signé la feuille."],
               9: ["La quatrième réunion, du 14 février 2025, s'est tenue sans le bureau de contrôle, dont la convocation était revenue à l'expéditeur."],
               38: ["Sur la terrasse du bâtiment A, le relevé d'étanchéité atteint 14 centimètres, ce que l'expert juge tolérable."],
               41: ["Sur la terrasse du bâtiment B, le relevé d'étanchéité ne remonte qu'à 6 centimètres au-dessus de la protection, alors que les règles de l'art en demandent 15."],
               64: ["La pompe de relevage n° 1 a été changée en mai 2023 et tourne normalement."],
               67: ["Dans le garage, la pompe de relevage n° 2 est hors service depuis l'automne 2022 ; personne n'avait souscrit de contrat d'entretien."],
               85: ["Les garde-corps du premier étage ont résisté à l'essai de poussée."],
               88: ["Au troisième étage, les garde-corps des balcons cèdent sous une poussée de 40 kilos ; l'expert en a interdit l'accès dès le 3 octobre 2024."],
               100: ["Dans sa note de mars 2025, l'expert envisageait encore de laisser les trois quarts à l'étancheur."],
               104: ["En définitive, l'expert propose de retenir 55 % à la charge de l'étancheur, 30 % à celle du maçon et 15 % à celle de l'architecte."],
               116: ["Le devis de TERRAVOLT, de 164 900 euros, est écarté : il ne traite que les angles."],
               119: ["La réfection complète des deux terrasses est évaluée à 218 400 euros hors taxes, échafaudages compris."],
               127: ["Le chantier devra se dérouler entre avril et septembre et durera cinq mois, sans qu'il soit nécessaire de reloger les occupants."]}},
    {'dossier': 'DOS-M01', 'chemin': 'Procédure/Conclusions au fond n° 3 du syndicat.pdf', 'date': '2025-10-06', 'pages': 58, 'registre': 'conclusions', 'noms': ["l'assureur", 'le promoteur', "l'architecte"],
     'entete': ['TRIBUNAL JUDICIAIRE DE SAINT-OURGANT', 'CONCLUSIONS AU FOND N° 3', 'POUR le syndicat des copropriétaires LES TERRASSES DE BRUYANDRE, par Me Philippine ARTHOZOUL',
                'CONTRE la MUTUELLE DES ARDILLÈRES, par Me Gautier SALVIGNOL, et la SCCV BRUYANDRE HABITAT'],
     'plan': [(2, 'FAITS', ['responsabilite_m01', 'prejudice_copro']), (9, 'PROCÉDURE', ['procedure_m01']), (14, "DISCUSSION - I. LA GARANTIE DE L'ASSUREUR", ['gestion_do']), (28, 'DISCUSSION - II. LES CONSTRUCTEURS', ['responsabilite_m01']),
              (42, 'DISCUSSION - III. LES PRÉJUDICES', ['prejudice_copro']), (54, 'PAR CES MOTIFS', ['procedure_m01', 'prejudice_copro'])],
     'faits': {17: ["Un premier incident, signalé en 2021 pour la porte du garage, avait reçu une réponse en trente-deux jours."],
               19: ["La MUTUELLE DES ARDILLÈRES n'a fait connaître sa position que le 27 août 2023, soit cent onze jours après la déclaration ; passé le soixantième, elle ne peut plus rien opposer."],
               31: ["Le compte rendu de chantier n° 12 ne parle que d'un retard de livraison des dalles."],
               33: ["Le promoteur ne peut feindre la surprise : le compte rendu n° 27 signale des flaques sous l'isolant et demande d'arrêter la pose."],
               45: ["La gêne des occupants du rez-de-chaussée est chiffrée à 90 euros par mois et par logement."],
               47: ["Quatre bailleurs du bâtiment B n'ont pu relouer pendant quatorze mois, soit un manque à gagner de 39 760 euros."],
               55: ["CONDAMNER l'architecte à supporter 4 000 euros au titre des frais d'avocat."],
               56: ["CONDAMNER in solidum la MUTUELLE DES ARDILLÈRES et la SCCV BRUYANDRE HABITAT à verser une provision de 75 000 euros à valoir sur le coût des travaux."]}},
    {'dossier': 'DOS-M01', 'chemin': 'Assurance/Police dommages-ouvrage et annexes.pdf', 'date': '2019-02-11', 'pages': 72, 'registre': 'contrat', 'forme': 'scan', 'noms': ["l'assureur"],
     'entete': ['MUTUELLE DES ARDILLÈRES', "CONTRAT D'ASSURANCE DOMMAGES-OUVRAGE", 'Souscripteur : SCCV BRUYANDRE HABITAT', 'Conditions particulières, conditions générales et annexes A à E'],
     'plan': [(2, 'CONDITIONS PARTICULIÈRES', ['garantie_do']), (14, 'TITRE I - OBJET DU CONTRAT', ['garantie_do']), (26, 'TITRE II - CE QUI EST EXCLU', ['exclusions_do']), (38, 'TITRE III - LES SINISTRES', ['gestion_do']),
              (52, 'TITRE IV - VIE DU CONTRAT', ['gestion_do', 'garantie_do']), (60, 'ANNEXES', ['garantie_do', 'exclusions_do'])],
     'faits': {10: ["Les honoraires de maîtrise d'oeuvre déclarés sont de 291 000 euros."],
               12: ["Le coût total de construction déclaré par le souscripteur s'élève à 4 860 000 euros toutes taxes comprises."],
               31: ["Sauf mention en annexe, la garantie ne joue ni pour les piscines, ni pour les fontaines, ni pour les pièces d'eau du parc."],
               42: ["L'expert de l'assureur dépose son rapport dans les quarante-cinq jours."],
               44: ["Lorsque l'assuré refuse le chiffre proposé, l'assureur avance les trois quarts de l'indemnité sous quinze jours."],
               64: ["Annexe B. La garantie des bâtiments existants est limitée à 60 000 euros par sinistre."],
               66: ["Annexe C. La garantie des éléments d'équipement, souscrite pour deux ans, est plafonnée à 120 000 euros par sinistre."]}},
    {**CCAP, 'dossier': 'DOS-M01', 'chemin': 'Marché/CCAP étanchéité - version 1 du 12 mars 2019.pdf', 'date': '2019-03-12', 'date_ref': '2019-03-12',
     'entete': ['SCCV BRUYANDRE HABITAT', 'MARCHÉ DE TRAVAUX - LOT ÉTANCHÉITÉ', 'CAHIER DES CLAUSES ADMINISTRATIVES PARTICULIÈRES', 'VERSION 1 - 12 mars 2019', 'Entreprise : ÉTANCHÉITÉ VIRMOUTIER'],
     'faits': {8: ["Le délai global d'exécution est de neuf semaines à compter de l'ordre de service."], 17: ["Toute journée de retard est sanctionnée par une retenue de 450 euros."],
               19: ["L'absence à une réunion de chantier est sanctionnée par une retenue de 150 euros."],
               29: ["L'entreprise peut confier la pose des relevés à un sous-traitant sans demander d'accord."]}},
    {**CCAP, 'dossier': 'DOS-M01', 'chemin': 'Marché/CCAP étanchéité - version 2 du 4 juin 2019.pdf', 'date': '2019-06-04', 'date_ref': '2019-03-12',
     'entete': ['SCCV BRUYANDRE HABITAT', 'MARCHÉ DE TRAVAUX - LOT ÉTANCHÉITÉ', 'CAHIER DES CLAUSES ADMINISTRATIVES PARTICULIÈRES', 'VERSION 2 - 4 juin 2019', 'Entreprise : ÉTANCHÉITÉ VIRMOUTIER'],
     'faits': {8: ["Le délai global d'exécution est de treize semaines à compter de l'ordre de service."], 17: ["Toute journée de retard est sanctionnée par une retenue de 1 200 euros."],
               19: ["L'absence à une réunion de chantier est sanctionnée par une retenue de 150 euros."],
               29: ["L'entreprise ne peut pas confier la pose des relevés à un sous-traitant sans l'accord écrit du maître d'ouvrage."]}},
    {'dossier': 'DOS-M01', 'chemin': 'Marché/Décompte général de l\'opération.pdf', 'date': '2021-03-30', 'pages': 44, 'registre': 'commentaire', 'noms': ['le métreur', "l'architecte"], 'tableaux': 0.75,
     'entete': ['OPÉRATION LES TERRASSES DE BRUYANDRE', "DÉCOMPTE GÉNÉRAL DE L'OPÉRATION", "Établi par l'Atelier NOUVREL, architecte", 'Montants en euros hors taxes'],
     'plan': [(2, 'I. RÉCAPITULATIF PAR LOT', ['compte_chantier']), (14, 'II. SITUATIONS DE TRAVAUX', ['compte_chantier']), (26, 'III. TRAVAUX MODIFICATIFS', ['compte_chantier']), (36, 'IV. RETENUES ET SOLDES', ['compte_chantier'])],
     'faits': {6: [['Lot | Marché initial | Avenants | Total', 'Lot 01 Terrassement | 158 200,00 | 4 750,00 | 162 950,00', 'Lot 02 Gros oeuvre | 1 412 000,00 | 38 600,00 | 1 450 600,00', 'Lot 03 Étanchéité | 186 500,00 | 12 340,00 | 198 840,00',
                    'Lot 04 Façades | 243 900,00 | -6 200,00 | 237 700,00', 'Lot 05 Menuiseries | 301 750,00 | 0,00 | 301 750,00']],
               21: [['Situation | Mois | Montant cumulé | Avancement', 'Situation n° 8 | mai 2020 | 1 204 300,00 | 49 %', 'Situation n° 9 | juin 2020 | 1 499 250,00 | 61 %', 'Situation n° 10 | juillet 2020 | 1 671 400,00 | 68 %', 'Situation n° 11 | septembre 2020 | 1 892 600,00 | 77 %']],
               31: [['Fiche | Objet | Décision | Montant', 'TM 12 | Prise extérieure sur loggia | acceptée | 1 640,00', 'TM 13 | Éclairage du local à vélos | acceptée | 2 215,00', 'TM 14 | Portail automatique du garage | refusée par la SCCV | 9 870,00', 'TM 15 | Grille de la cour | acceptée | 3 180,00']],
               41: [['Entreprise | Somme retenue 5 %', 'CONSTRUCTIONS TERRAVOLT | 72 530,00', 'ÉTANCHÉITÉ VIRMOUTIER | 9 942,00', 'Façadier | 11 885,00', 'Menuisier | 15 087,50']]}},
    {'dossier': 'DOS-M01', 'chemin': "Copropriété/Procès-verbal d'assemblée du 23 septembre 2023.pdf", 'date': '2023-09-23', 'pages': 34, 'registre': 'assemblee', 'forme': 'scan', 'noms': ['Mme DRAVERNEY', 'M. PAVIOLLE', 'un copropriétaire du bâtiment C'],
     'entete': ['SYNDICAT DES COPROPRIÉTAIRES LES TERRASSES DE BRUYANDRE', "PROCÈS-VERBAL DE L'ASSEMBLÉE GÉNÉRALE DU 23 SEPTEMBRE 2023", 'Syndic : Cabinet FOULQUERAY GESTION', 'Présidente de séance : Mme Ottilie DRAVERNEY'],
     'plan': [(2, 'I. OUVERTURE DE LA SÉANCE', ['vie_copro']), (7, 'II. RÉSOLUTIONS', ['vie_copro']), (22, 'III. FINANCEMENT', ['vie_copro']), (30, 'IV. QUESTIONS DIVERSES', ['vie_copro'])],
     'faits': {9: ["La résolution n° 4, qui prévoyait le ravalement du bâtiment C, est rejetée par 5 020 tantièmes contre 3 299."],
               11: ["La résolution n° 6, qui autorise le syndic à agir en justice contre le promoteur et son assureur, est adoptée par 7 214 tantièmes contre 1 105."],
               23: ["Le fonds de travaux annuel reste fixé à 240 euros par lot."],
               25: ["Pour régler les honoraires de l'expert, un appel de 1 800 euros par lot sera lancé le 1er octobre 2023."]}},
    # ================================ DOS-M02
    {**PARTAGE, 'dossier': 'DOS-M02', 'chemin': 'Notaire/Projet de partage - version 1 de janvier 2025.pdf', 'date': '2025-01-17', 'date_ref': '2025-01-17',
     'entete': ["PROJET D'ACTE DE PARTAGE", 'VERSION 1 - janvier 2025', 'Me Gontran PUYBRACHET, notaire à La Roche-Esmerine', 'Succession de M. Léonce VAUCRESSOL, décédé le 2 décembre 2021'],
     'faits': {10: ["La maison de La Roche-Esmerine est portée à la masse pour 412 000 euros."], 13: ["La grange attenante est portée à la masse pour 46 000 euros."],
               22: ["Le don manuel de 2011 fait à Thibault VAUCRESSOL n'est pas rapportable à la succession."],
               35: ["La soulte due par Thibault VAUCRESSOL est de 57 300 euros, payable comptant à la signature."]}},
    {**PARTAGE, 'dossier': 'DOS-M02', 'chemin': 'Notaire/Projet de partage - version 2 de mai 2025.pdf', 'date': '2025-05-22', 'date_ref': '2025-01-17',
     'entete': ["PROJET D'ACTE DE PARTAGE", 'VERSION 2 - mai 2025', 'Me Gontran PUYBRACHET, notaire à La Roche-Esmerine', 'Succession de M. Léonce VAUCRESSOL, décédé le 2 décembre 2021'],
     'faits': {10: ["La maison de La Roche-Esmerine est portée à la masse pour 468 000 euros."], 13: ["La grange attenante est portée à la masse pour 46 000 euros."],
               22: ["Le don manuel de 2011 fait à Thibault VAUCRESSOL est rapportable à la succession pour sa valeur actuelle."],
               35: ["La soulte due par Thibault VAUCRESSOL est de 91 800 euros, payable en trois annuités égales."]}},
    {'dossier': 'DOS-M02', 'chemin': "Expertise/Rapport d'évaluation des biens.pdf", 'date': '2024-09-12', 'pages': 66, 'registre': 'expertise', 'noms': ['Mme Sidonie VAUCRESSOL', 'M. Thibault VAUCRESSOL', 'le notaire'], 'tableaux': 0.6,
     'entete': ["RAPPORT D'ÉVALUATION", 'Aliénor CASTELFRANC-ROUDIL, expert foncier et mobilier', 'Succession VAUCRESSOL', 'Biens situés à La Roche-Esmerine'],
     'plan': [(2, '1. MISSION ET VISITES', ['maison_fam', 'terres']), (10, '2. LA MAISON', ['maison_fam']), (26, '3. LES TERRES ET LES BOIS', ['terres']), (40, "4. LES OBJETS D'ART", ['objets_art']), (56, '5. LES PARTS DE LA SCEA', ['parts_scea']), (62, '6. SYNTHÈSE', ['maison_fam', 'parts_scea'])],
     'faits': {14: ["La couverture de l'aile ouest est à refaire, ce qui conduit à retrancher 38 000 euros de la valeur vénale."],
               18: ["L'absence de tout-à-l'égout justifie une réduction de 7 500 euros."],
               30: ["La prairie du bas est exploitée sans titre par un voisin, qui ne verse rien."],
               33: ["Les douze hectares de chênes sont loués pour la chasse jusqu'en 2031 à une société du canton, moyennant 1 350 euros l'an."],
               47: [['N° et objet | Estimation | Avis', 'N° 118 Pendule au char, bronze doré | 6 200,00 | authentique', 'N° 119 Paysage au lavis | 480,00 | rousseurs', 'N° 121 Marine, huile signée Brégançol | 90,00 | copie tardive', 'N° 122 Portrait au pastel | 1 750,00 | authentique']],
               57: ["Le matériel agricole de la SCEA est repris pour 61 000 euros, vétusté déduite."],
               59: ["Les parts de la SCEA DES QUATRE-FONTAINES sont retenues à 84 euros l'une, après un abattement de 20 % pour défaut de liquidité."]}},
    {'dossier': 'DOS-M02', 'chemin': 'Procédure/Conclusions en réponse n° 2 de Thibault Vaucressol.pdf', 'date': '2025-03-04', 'pages': 52, 'registre': 'conclusions', 'noms': ['Mme Sidonie VAUCRESSOL', 'Mme MARLOTIN', 'le notaire'],
     'entete': ['TRIBUNAL JUDICIAIRE DE LA ROCHE-ESMERINE', 'CONCLUSIONS EN RÉPONSE N° 2', 'POUR M. Thibault VAUCRESSOL, par Me Anaïs GRANDRUPT-SOYER', 'CONTRE Mme Sidonie VAUCRESSOL et Mme Inès MARLOTIN, veuve VAUCRESSOL'],
     'plan': [(2, 'FAITS', ['indivision', 'testament']), (8, 'PROCÉDURE', ['procedure_m02']), (13, 'DISCUSSION - I. LE TESTAMENT', ['testament']), (26, 'DISCUSSION - II. LES LIBÉRALITÉS', ['liberalites']), (38, "DISCUSSION - III. L'INDIVISION", ['indivision']), (48, 'PAR CES MOTIFS', ['procedure_m02', 'indivision'])],
     'faits': {15: ["Un premier écrit, de 2017, partageait tout par moitié et n'a jamais été discuté."],
               17: ["Le testament du 6 novembre 2021 a été rédigé alors que leur père était sous morphine et ne reconnaissait plus ses visiteurs."],
               28: ["Le concluant admet avoir reçu 5 000 euros pour son permis et ses études."],
               30: ["Mme Sidonie VAUCRESSOL aurait retiré 23 400 euros avec la carte bancaire de leur père entre mars et août 2021."],
               42: ["Le concluant réclame à la veuve 780 euros par mois, depuis le décès, pour l'occupation de la maison."],
               49: ["À titre principal, ANNULER le testament du 6 novembre 2021."],
               50: ["À titre subsidiaire, ORDONNER la licitation de la maison sur une mise à prix de 300 000 euros."]}},
    {'dossier': 'DOS-M02', 'chemin': "Inventaire/Procès-verbal d'inventaire après décès.pdf", 'date': '2022-02-08', 'pages': 38, 'registre': 'constat', 'forme': 'scan', 'noms': ['Mme MARLOTIN', 'Mme Sidonie VAUCRESSOL', 'M. Thibault VAUCRESSOL'],
     'entete': ["PROCÈS-VERBAL D'INVENTAIRE APRÈS DÉCÈS", 'Dressé par Me Gontran PUYBRACHET, notaire', 'En la demeure du défunt, à La Roche-Esmerine', 'Vacations des 7 et 8 février 2022'],
     'plan': [(2, 'PREMIÈRE VACATION - BUREAU ET SALONS', ['papiers', 'pieces_maison']), (14, 'DEUXIÈME VACATION - CAVE ET DÉPENDANCES', ['pieces_maison']), (28, 'DÉCLARATIONS ET CLÔTURE', ['papiers'])],
     'faits': {5: ["Une enveloppe ouverte contient des reçus de l'entreprise de maçonnerie."],
               7: ["Dans le secrétaire, il est trouvé une enveloppe cachetée portant la mention « à n'ouvrir qu'en présence de mes deux enfants »."],
               18: ["Le garde-manger contient 36 bocaux, sans valeur."],
               20: ["La cave contient 214 bouteilles, prisées ensemble 5 350 euros."],
               30: ["M. Thibault VAUCRESSOL déclare que la montre de gousset lui a été promise."],
               32: ["Mme Inès MARLOTIN déclare que le collier de perles lui appartenait avant le mariage et demande qu'il soit écarté."]}},
    {'dossier': 'DOS-M02', 'chemin': 'Espagne/Cuaderno particional y anexos.pdf', 'date': '2024-10-15', 'pages': 46, 'registre': 'cuaderno', 'langue': 'es', 'noms': ['doña Sidonie Vaucressol', 'don Thibault Vaucressol', 'la viuda'],
     'entete': ['CUADERNO PARTICIONAL', 'Herencia de don Léonce VAUCRESSOL', 'Contador-partidor: don Eladio CIFUENTES MARRODÁN', 'Bienes situados en Torrelágrima'],
     'plan': [(2, 'I. ANTECEDENTES', ['es_antecedentes']), (10, 'II. INVENTARIO DE BIENES', ['es_inventario']), (22, 'III. DEUDAS Y GASTOS', ['es_pasivo']), (30, 'IV. ADJUDICACIONES', ['es_adjudicaciones']), (38, 'V. ANEXOS', ['es_anexos'])],
     'faits': {5: ["En su testamento abierto de 19 de marzo de 2014, el causante dejó a su esposa el usufructo de la vivienda de la playa."],
               7: ["Un testamento anterior, de 2003, quedó sin efecto."],
               13: ["La vivienda de Cala Verdina, de 96 metros cuadrados, se valora en 287 000 euros según tasación de junio de 2024."],
               15: ["La plaza de garaje y el trastero se valoran aparte en 21 500 euros."],
               19: ["En la caja de seguridad aparecieron cuarenta y dos monedas de oro y un sobre con 14 600 euros en billetes."],
               24: ["La compañía eléctrica devolvió 112 euros cobrados de más."],
               26: ["La comunidad de propietarios reclama 3 870 euros por cuotas impagadas desde enero de 2023."],
               33: ["El local comercial se adjudica a doña Sidonie Vaucressol, que compensará a su hermano con 18 250 euros."],
               36: ["Don Thibault Vaucressol renuncia a la parcela rústica por los pleitos que arrastra con el colindante."],
               40: ["Anexo I. El impuesto municipal sobre los inmuebles se pagó el 5 de julio de 2024."],
               41: ["Anexo II. El plazo para liquidar el impuesto sobre sucesiones vence el 30 de noviembre de 2024, prórroga incluida."],
               44: ["Anexo IV. El inquilino del local, don Baltasar URRESTARÁN, entregó una fianza de 2 400 euros."]}},
    # ================================ DOS-M03
    {'dossier': 'DOS-M03', 'chemin': 'Procédure/Conclusions récapitulatives en contrefaçon.pdf', 'date': '2025-09-15', 'pages': 78, 'registre': 'conclusions', 'noms': ['la société VARENGUE', 'Mme TILLOTIN', 'le fabricant allemand'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VILLEBRÉZAC', 'CONCLUSIONS RÉCAPITULATIVES', 'POUR la SARL OPALINDRE, représentée par Mme Rosemonde TILLOTIN, par Me Philippine ARTHOZOUL', 'CONTRE la SAS MÉCANIQUE VARENGUE, par Me Loïc MALICORNE-BEY'],
     'plan': [(2, 'FAITS', ['technique_brevet', 'deloyal']), (10, 'PROCÉDURE', ['procedure_m03']), (16, 'DISCUSSION - I. LA VALIDITÉ DU BREVET', ['anteriorites', 'technique_brevet']), (34, 'DISCUSSION - II. LA CONTREFAÇON', ['comparaison']),
              (52, 'DISCUSSION - III. LA CONCURRENCE DÉLOYALE', ['deloyal']), (62, 'DISCUSSION - IV. LE PRÉJUDICE', ['prejudice_pi']), (74, 'PAR CES MOTIFS', ['procedure_m03', 'prejudice_pi'])],
     'faits': {20: ["Un article de 2009, cité en passant, traite des pompes à main pour le jardin."],
               22: ["VARENGUE croit trouver une antériorité dans une notice japonaise de 1998 ; or celle-ci décrit un piston rigide, et non une membrane."],
               37: ["Pour la revendication 2, l'exposante admet une différence de matériau, sans effet sur le résultat."],
               39: ["La revendication 4 est reproduite à l'identique : même ressort conique, même butée réglable."],
               55: ["En mars 2023, VARENGUE a débauché deux techniciens d'OPALINDRE, partis avec le cahier d'essais."],
               58: ["Un commercial de VARENGUE a reconnu avoir visité le stand d'OPALINDRE en 2022."],
               75: ["INTERDIRE à VARENGUE de proposer à la vente les pièces détachées correspondantes."],
               76: ["ORDONNER le rappel et la destruction des doseurs PULSOR, sous astreinte de 1 500 euros par appareil."]}},
    {'dossier': 'DOS-M03', 'chemin': 'Saisie/Procès-verbal de saisie-contrefaçon.pdf', 'date': '2024-04-18', 'pages': 35, 'registre': 'constat', 'forme': 'scan', 'noms': ["le chef d'atelier", 'la comptable', 'le conseil en brevets'],
     'entete': ['PROCÈS-VERBAL DE SAISIE-CONTREFAÇON', 'Dressé le 18 avril 2024 dans les locaux de la SAS MÉCANIQUE VARENGUE', 'À la requête de la SARL OPALINDRE', 'Zone des Artisans, Villebrézac'],
     'plan': [(2, 'I. ACCÈS ET ATELIER', ['atelier']), (15, 'II. STOCK ET EXPÉDITION', ['atelier']), (24, 'III. DOCUMENTS ET CLÔTURE', ['documents_saisis'])],
     'faits': {6: ["L'armoire n° 2, ouverte sans difficulté, ne contient que des chiffons."],
               8: ["Le directeur a refusé d'ouvrir l'armoire n° 5 ; un serrurier l'a forcée à 10 h 25."],
               17: ["Vingt-deux doseurs incomplets attendent sur un chariot."],
               19: ["Il est compté 326 doseurs finis prêts à l'expédition, dont 90 pour l'étranger."],
               27: ["Le premier plan au format A3 est daté du 2 septembre 2021."],
               29: ["Le registre des commandes montre une première livraison le 11 janvier 2022, à un client islandais."]}},
    {'dossier': 'DOS-M03', 'chemin': 'Finances/Rapport comptable sur le préjudice.pdf', 'date': '2025-05-28', 'pages': 50, 'registre': 'commentaire', 'noms': ['la comptable de VARENGUE', 'Mme TILLOTIN'], 'tableaux': 0.75,
     'entete': ['RAPPORT COMPTABLE SUR LE PRÉJUDICE', 'Cabinet ROUVERAND-SICLE, experts-comptables', 'Affaire OPALINDRE c/ VARENGUE', 'Exercices 2022 à 2024'],
     'plan': [(2, '1. LES VENTES LITIGIEUSES', ['ventes']), (18, '2. RÉPARTITION GÉOGRAPHIQUE', ['ventes']), (30, '3. COÛTS ET MARGES', ['marge']), (42, '4. ÉVALUATION', ['marge', 'ventes'])],
     'faits': {9: [['Année | Doseurs PULSOR vendus | Prix moyen | Chiffre d\'affaires', '2022 | 1 140 | 655,00 | 746 700,00', '2023 | 1 870 | 642,00 | 1 200 540,00', '2024 | 2 265 | 629,00 | 1 424 685,00']],
               24: [['Destination | Unités | Part des exportations', 'Islande | 214 | 11 %', 'Portugal | 896 | 48 %', 'Autriche | 402 | 21 %', 'Irlande | 367 | 20 %']],
               38: [['Indicateur | 2022 | 2023 | 2024', 'Taux de marge brute | 48,2 % | 49,1 % | 46,7 %', 'Taux de marge sur coûts variables | 31,4 % | 33,8 % | 29,9 %', 'Taux de résultat net | 6,3 % | 7,0 % | 4,8 %']],
               46: [['Méthode ou poste | Montant', 'Gain manqué sur ventes reportées | 412 880,00', 'Redevance fictive de 7 % sur les ventes | 236 034,75', 'Atteinte morale | 25 000,00', "Frais d'enquête | 8 460,00"]]}},
    {'dossier': 'DOS-M03', 'chemin': 'Contrats/Patent licence agreement with schedules.pdf', 'date': '2021-06-03', 'pages': 64, 'registre': 'contract_en', 'langue': 'en', 'noms': ['the Licensor', 'the Licensee'],
     'entete': ['PATENT LICENCE AGREEMENT', 'between HARROWMERE INSTRUMENTS LTD, Licensor', 'and OPALINDRE SARL, Licensee', 'Conical valve patent family'],
     'plan': [(2, 'PART A - DEFINITIONS', ['en_definitions']), (8, 'PART B - GRANT', ['en_grant']), (18, 'PART C - ROYALTIES', ['en_royalty']), (30, 'PART D - CONFIDENTIALITY AND IMPROVEMENTS', ['en_confid']), (42, 'PART E - TERM AND TERMINATION', ['en_term']), (52, 'SCHEDULES', ['en_schedules'])],
     'faits': {11: ["The licence is exclusive in France and Belgium and non-exclusive in Austria, where the Licensor keeps two distributors."],
               21: ["The running royalty is 4.5 per cent of Net Sales."],
               23: ["A minimum annual royalty of EUR 85,000 falls due on 31 January, whatever the volume sold."],
               33: ["The Licensor informs the Licensee of its own new models once a year."],
               35: ["Any improvement made by the Licensee shall first be offered to the Licensor, who has ninety days to take it up."],
               44: ["Either party may leave after the fifth year on twelve months' notice."],
               46: ["The Licensor may end the Agreement on thirty days' notice if the Licensee challenges the validity of the Patent."],
               55: ["Schedule 2. Replacement seals may be sourced from any supplier."],
               57: ["Schedule 3. Spare diaphragms must be bought from the Licensor until the end of 2027 at EUR 18.40 apiece."],
               61: ["Schedule 5. Disputes are decided by a sole arbitrator sitting in Thistlewick, and the losing party bears the costs."]}},
    {'dossier': 'DOS-M03', 'chemin': 'Expertise/Technisches Gutachten Dr. Ostermoor.pdf', 'date': '2025-02-14', 'pages': 48, 'registre': 'gutachten', 'langue': 'de', 'noms': ['die Parteien'],
     'entete': ['TECHNISCHES GUTACHTEN', 'Dr.-Ing. Wiebke OSTERMOOR, Sachverständige für Dosiertechnik', 'Auftraggeber: FALKENTHOR DOSIERTECHNIK GmbH, Grauwenfels', 'Vergleich der Geräte PULSOR und OPALINDRE'],
     'plan': [(2, '1. AUFTRAG UND UNTERLAGEN', ['de_auftrag']), (9, '2. AUFBAU DER GERÄTE', ['de_aufbau']), (20, '3. MESSUNGEN', ['de_messungen']), (32, '4. VERGLEICH MIT DEM PATENT', ['de_vergleich']), (42, '5. ERGEBNIS UND ANLAGEN', ['de_ergebnis'])],
     'faits': {4: ["Das erste Muster wurde am 3. Dezember 2024 unversehrt übergeben."],
               6: ["Das zweite Muster traf mit gebrochenem Siegel ein und wurde deshalb nicht untersucht."],
               12: ["Die Membran des Geräts OPALINDRE besteht aus Silikon und ist 1,1 Millimeter dick."],
               14: ["Die Membran des Geräts PULSOR besteht aus Fluorkautschuk und ist 0,8 Millimeter dick."],
               24: ["Nach 40.000 Hüben weicht die Fördermenge um 3,2 Prozent ab; nach 10.000 Hüben war es weniger als ein Prozent."],
               28: ["Bei Temperaturen unter fünf Grad schließt das Rückschlagventil nicht mehr vollständig."],
               35: ["Merkmal 4 des Hauptanspruchs ist wortsinngemäß verwirklicht; Merkmal 6 fehlt dagegen."],
               39: ["Die Feder im geprüften PULSOR wurde offenbar nachträglich ersetzt, denn ihre Chargennummer stammt aus dem Jahr 2024."],
               45: ["Die Sachverständige hält eine Benutzung des Patents für überwiegend wahrscheinlich, jedoch nicht für erwiesen."],
               46: ["Anlage 2. Die Reisekosten von 410 Euro werden gesondert abgerechnet."],
               47: ["Anlage 4. Die Kosten der Laborversuche betragen 9.650 Euro und gehen zu Lasten des Auftraggebers."]}},
    {**COEXISTENCE, 'dossier': 'DOS-M03', 'chemin': 'Contrats/Accord de coexistence de marques - version 1.pdf', 'date': '2024-11-05', 'date_ref': '2024-11-05',
     'entete': ['ACCORD DE COEXISTENCE DE MARQUES', 'VERSION 1 - 5 novembre 2024', 'Entre la SARL OPALINDRE et la SAS MAISON OPALDREY'],
     'faits': {7: ["OPALDREY pourra employer son nom pour les savons et les parfums."], 9: ["OPALDREY pourra employer son nom pour les appareils de laboratoire."],
               19: ["L'accord est conclu pour une durée de cinq ans à compter de sa signature."], 27: ["La partie en faute versera à l'autre une somme forfaitaire de 20 000 euros."]}},
    {**COEXISTENCE, 'dossier': 'DOS-M03', 'chemin': 'Contrats/Accord de coexistence de marques - version 2.pdf', 'date': '2025-02-27', 'date_ref': '2024-11-05',
     'entete': ['ACCORD DE COEXISTENCE DE MARQUES', 'VERSION 2 - 27 février 2025', 'Entre la SARL OPALINDRE et la SAS MAISON OPALDREY'],
     'faits': {7: ["OPALDREY pourra employer son nom pour les savons et les parfums."], 9: ["OPALDREY ne pourra pas employer son nom pour les appareils de laboratoire."],
               19: ["L'accord est conclu pour une durée de douze ans à compter de sa signature."], 27: ["La partie en faute versera à l'autre une somme forfaitaire de 65 000 euros."]}},
    # ================================ DOS-M04
    {'dossier': 'DOS-M04', 'chemin': 'Contrats/Contrat-cadre de transport et annexes.pdf', 'date': '2023-02-01', 'pages': 88, 'registre': 'contrat', 'noms': ['le transporteur', "le donneur d'ordre"],
     'entete': ['CONTRAT-CADRE DE TRANSPORT INTERNATIONAL', 'Entre TRANSPORTS GALVERINE SAS, transporteur, Port-Cervenoux', "et KUURANMAAN PAPERIKONE OY, donneur d'ordre", 'Avec neuf annexes'],
     'plan': [(2, 'TITRE I - DISPOSITIONS COMMUNES', ['organisation']), (14, 'TITRE II - EXÉCUTION DES TRANSPORTS', ['chargement', 'organisation']), (32, 'TITRE III - RESPONSABILITÉ', ['responsabilite_tr']), (48, 'TITRE IV - PRIX', ['prix_tr']), (62, 'ANNEXES', ['annexes_tr'])],
     'faits': {18: ["Au déchargement, le conducteur attend une heure sans supplément."],
               20: ["Au chargement, les deux premières heures d'attente sont gratuites ; chaque heure suivante est facturée 62 euros."],
               35: ["Le dételage de la remorque dans un parc fermé est toléré pendant les repos."],
               37: ["Le transbordement est interdit sans le consentement écrit du donneur d'ordre, même en cas de panne."],
               54: ["Le prix suit chaque trimestre l'indice du gazole, dans la limite de 8 % à la hausse comme à la baisse."],
               56: ["Une remise de 3 % est accordée au-delà de cent voyages par an."],
               67: ["Annexe 1. Ligne Port-Cervenoux - Lumivirran satama, camion complet : 4 260 euros l'aller."],
               69: ["Annexe 2. Ligne Port-Cervenoux - Peñasorda, camion complet : 3 480 euros l'aller."],
               78: ["Annexe 5. Les colis de moins de cent kilos voyagent sur palette perdue."],
               81: ["Annexe 6. Au-delà de douze tonnes, il faut deux chauffeurs et un arrimage photographié avant le départ."]}},
    {'dossier': 'DOS-M04', 'chemin': 'Procédure/Conclusions n° 2 Papelera Peñasorda.pdf', 'date': '2025-11-17', 'pages': 46, 'registre': 'conclusions', 'noms': ['la société GALVERINE', "l'expéditeur", 'le sous-traitant'],
     'entete': ['TRIBUNAL DE COMMERCE DE PORT-CERVENOUX', 'CONCLUSIONS N° 2', 'POUR PAPELERA PEÑASORDA SA, destinataire, par Me Iris ESCALADA-RUEDA', 'CONTRE TRANSPORTS GALVERINE SAS, par Me Philippine ARTHOZOUL'],
     'plan': [(2, 'FAITS', ['dommage']), (8, 'PROCÉDURE', ['procedure_m04']), (12, 'DISCUSSION - I. LA RESPONSABILITÉ DU TRANSPORTEUR', ['responsabilite_tr', 'dommage']), (24, 'DISCUSSION - II. LA FAUTE INEXCUSABLE', ['dommage', 'responsabilite_tr']), (34, 'DISCUSSION - III. LE PRÉJUDICE', ['dommage']), (42, 'PAR CES MOTIFS', ['procedure_m04', 'dommage'])],
     'faits': {14: ["Le destinataire a signé la lettre de voiture le 6 janvier 2025 sans avoir pu ouvrir les caisses."],
               16: ["Des réserves détaillées ont été adressées par courriel le 8 janvier 2025, photographies à l'appui."],
               25: ["Le conducteur s'est d'abord arrêté quarante-cinq minutes dans un parc gardé, ce qui n'est pas critiqué."],
               27: ["Le transporteur a laissé le camion sans surveillance pendant onze heures sur une aire ouverte à tous, ce qui le prive de toute limitation."],
               36: ["La location d'un cylindre de secours a coûté 27 500 euros."],
               38: ["L'arrêt de la ligne de production pendant neuf semaines est évalué à 310 000 euros."],
               44: ["DÉBOUTER la société TRANSPORTS GALVERINE de sa demande reconventionnelle de 6 960 euros au titre du fret."]}},
    {'dossier': 'DOS-M04', 'chemin': 'Preuves/Relevés de température et de route.pdf', 'date': '2025-01-10', 'pages': 60, 'registre': 'commentaire', 'noms': ['le service technique', 'le sous-traitant BASTERVAL'], 'tableaux': 0.85,
     'entete': ['TRANSPORTS GALVERINE SAS', 'RELEVÉS DE TEMPÉRATURE ET DE ROUTE', 'Remorque frigorifique n° 58, lot de colle enzymatique et cylindres', 'Consigne : entre 2 et 8 degrés'],
     'plan': [(2, 'I. JOURNAL DE TEMPÉRATURE', ['mesures']), (28, 'II. FEUILLES DE ROUTE', ['mesures']), (48, 'III. SCELLÉS ET REMISE', ['mesures'])],
     'faits': {12: [['Date et heure | Lieu | Température | Porte', '03/01/2025 12 h 00 | tunnel de Vaubrune | 5,2 °C | porte fermée', '03/01/2025 13 h 00 | péage de Montorvel | 6,8 °C | porte ouverte', '03/01/2025 14 h 00 | col de Montorvel | 13,4 °C | porte ouverte', '03/01/2025 15 h 00 | descente du col | 7,7 °C | porte fermée']],
               34: [['Arrêt | Lieu | Début | Fin | Durée', 'Arrêt n° 5 | parc gardé de Vernage | 12 h 40 | 13 h 25 | 0 h 45', 'Arrêt n° 6 | station du Clos | 18 h 05 | 18 h 30 | 0 h 25', 'Arrêt n° 7 | aire de Brissonne | 22 h 10 | 9 h 10 | 11 h 00', 'Arrêt n° 8 | quai de transit | 14 h 00 | 15 h 20 | 1 h 20']],
               52: [['Contrôle | Numéro du plomb | État', 'Plomb posé au départ | 774120 | intact', "Plomb constaté à l'arrivée | 774902 | intact", 'Plomb de réserve | 774121 | non employé']]}},
    {'dossier': 'DOS-M04', 'chemin': 'Assurance/Marine cargo policy.pdf', 'date': '2024-01-01', 'pages': 36, 'registre': 'contract_en', 'langue': 'en', 'forme': 'scan', 'noms': ['the Assured', 'Insurers'],
     'entete': ['HARBOURSTONE MARINE INSURANCE', 'CARGO POLICY - ANNUAL OPEN COVER', 'Assured: TRANSPORTS GALVERINE SAS', 'Goods carried by road and by sea'],
     'plan': [(2, 'SECTION 1 - COVER', ['en_cover']), (14, 'SECTION 2 - EXCLUSIONS', ['en_exclusions']), (25, 'SECTION 3 - CLAIMS', ['en_claims']), (32, 'ENDORSEMENTS', ['en_cover', 'en_claims'])],
     'faits': {7: ["The sum insured for goods in one warehouse is limited to EUR 950,000."],
               9: ["The sum insured for any one vehicle is limited to EUR 400,000."],
               18: ["Rust on unwrapped metal is accepted as covered when it follows an accident."],
               20: ["There is no cover for loss caused by poor packing when the packing was done by the Assured."],
               28: ["The survey is to be arranged within five days of delivery."],
               30: ["The damaged goods must be kept available for inspection for at least sixty days."],
               33: ["Endorsement 1. Storage on public holidays is covered at no extra charge."],
               34: ["Endorsement 2. Sea crossings are covered only if the vehicle is carried below deck."]}},
    {'dossier': 'DOS-M04', 'chemin': 'Expertise/Vahinkotarkastusraportti liitteineen.pdf', 'date': '2025-02-05', 'pages': 44, 'registre': 'raportti', 'langue': 'fi', 'noms': ['tarkastaja'],
     'entete': ['VAHINKOTARKASTUSRAPORTTI', 'Tarkastaja: Ilmari VUORENKAIHO', 'Toimeksiantaja: KUURANMAAN PAPERIKONE OY', 'Kohde: paperikoneen telat, kuljetus Peñasordaan'],
     'plan': [(2, '1. TOIMEKSIANTO', ['fi_toimeksianto']), (8, '2. LASTAUS JA SIDONTA', ['fi_lastaus']), (18, '3. VAURIOT', ['fi_vauriot']), (28, '4. SYYT', ['fi_syyt']), (36, '5. KUSTANNUKSET JA LIITTEET', ['fi_kustannukset'])],
     'faits': {3: ["Toimeksianto saatiin 7. tammikuuta 2025 puhelimitse."],
               5: ["Tarkastus tehtiin 9. tammikuuta 2025 terminaalissa, kolme päivää purkamisen jälkeen."],
               11: ["Telan kannatinpuut olivat liian lyhyet, joten koko paino lepäsi kahden liinan varassa."],
               15: ["Kuljettaja ei nähnyt lastausta, koska varasto kielsi häneltä pääsyn halliin."],
               21: ["Kuivaustelan päädyssä on 34 senttimetrin pituinen halkeama."],
               23: ["Puristintelan pinnassa on 6 senttimetrin naarmu, joka voidaan hioa pois."],
               31: ["Iskunilmaisin laukesi 4. tammikuuta kello 2.17, jolloin ajoneuvo oli lautalla."],
               33: ["Ruoste on tarkastajan mukaan syntynyt jo tehtaalla ennen lähtöä."],
               38: ["Telan korjaus maksaa 46 200 euroa ja kestää yksitoista viikkoa; uusi tela maksaisi 128 000 euroa."],
               40: ["Liite 3. Nosturin vuokra purkupaikalla oli 890 euroa."],
               42: ["Liite 5. Vaurioituneen telan romuarvoksi arvioidaan 3 100 euroa."]}},
]


# ------------------------------------------------------------------------------------------------ pièces voisines écrites à la main (trompeuses : autre objet, autre date, autre montant)
VOISINES = [
    ('DOS-M01', 'Assurance/Lettre Ardillères porte de garage 2021.pdf', '2021-11-09', 'document', 'pdf',
     """MUTUELLE DES ARDILLÈRES
Madame, nous acceptons de prendre en charge la porte du garage déclarée le 8 octobre 2021 et vous réglons 1 240 euros.
Le dossier est clos."""),
    ('DOS-M01', 'Travaux/Devis Terravolt reprise des angles.pdf', '2025-01-28', 'document', 'pdf',
     """CONSTRUCTIONS TERRAVOLT - Devis TV-2025-031
Reprise des angles de terrasse et bande de rive : 164 900,00 euros hors taxes
Durée : sept semaines. Offre valable deux mois."""),
    ('DOS-M01', 'Expertise/Note provisoire de mars 2025.pdf', '2025-03-17', 'document', 'pdf',
     """Évariste COULONVAL, expert
Note provisoire, soumise aux observations. L'étancheur pourrait supporter 75 % et le maçon 25 %. La part de l'architecte reste à étudier.
\fLes parties ont trois semaines pour répondre."""),
    ('DOS-M01', 'Courriels/2024-10-04 Mme Draverney loggia.eml', '2024-10-04', 'email_received', 'txt',
     """De : Ottilie DRAVERNEY <ottilie@bruyandre-conseil.test>
À : Me ARTHOZOUL <arthozoul@cabinet-arthozoul.test>
Objet : passage de l'expert
Maître, l'expert est resté tout l'après-midi. Les voisins du premier ont pu continuer à étendre leur linge. Je vous raconterai la suite de vive voix."""),
    ('DOS-M01', 'Copropriété/Projet de résolution ravalement.docx', '2023-07-03', 'document', 'txt',
     """PROJET NON RETENU
Il serait demandé 950 euros par lot pour ravaler le bâtiment C dès l'automne. Texte à revoir avec le conseil syndical."""),
    ('DOS-M01', 'Marché/Ordre de service n° 1 gros oeuvre.pdf', '2019-04-15', 'document', 'pdf',
     """SCCV BRUYANDRE HABITAT - Ordre de service n° 1
Lot gros oeuvre : démarrage le 29 avril 2019, durée onze mois, retenue de 800 euros par jour de dépassement."""),
    ('DOS-M01', 'Numérisations/DOC-0147.pdf', '2023-05-24', 'document', 'scan',
     """BON D'INTERVENTION
Garage de la résidence, le 24 mai 2023. Remplacement de la pompe n° 1, essai concluant.
Le technicien conseille un passage annuel."""),
    ('DOS-M02', 'Notaire/Lettre Puybrachet sur la grange.pdf', '2024-11-28', 'document', 'pdf',
     """Étude PUYBRACHET
Madame, votre frère souhaite recevoir la grange dans son lot. Je vous propose d'en parler lors de notre prochain rendez-vous.
Aucune somme n'est arrêtée à ce jour."""),
    ('DOS-M02', 'Expertise/Avis de valeur sommaire 2022.pdf', '2022-05-19', 'document', 'pdf',
     """AVIS DE VALEUR SOMMAIRE
Maison de maître et dépendances, La Roche-Esmerine : entre 380 000 et 440 000 euros, sans visite de l'aile ouest."""),
    ('DOS-M02', 'Courriels/2024-12-12 message de Thibault.eml', '2024-12-12', 'email_received', 'txt',
     """De : Thibault VAUCRESSOL <thibault@vaucressol-famille.test>
À : Sidonie VAUCRESSOL <sidonie@vaucressol-famille.test>
Objet : Torrelágrima
Je n'ai rien à cacher et je veux en finir. Garde les meubles de l'appartement si tu y tiens, moi je n'y retournerai pas."""),
    ('DOS-M02', 'Espagne/Nota sobre el alquiler del garaje.pdf', '2023-09-07', 'document', 'pdf',
     """NOTA INFORMATIVA
La plaza de garaje está alquilada a un vecino por 65 euros al mes, sin fianza. El recibo se entrega en mano."""),
    ('DOS-M02', 'Notaire/Projet de donation jamais signé.docx', '2018-04-10', 'document', 'txt',
     """PROJET NON SIGNÉ
M. Léonce VAUCRESSOL donnerait à ses deux enfants la nue-propriété des bois, évalués à 72 000 euros. Classé sans suite à sa demande."""),
    ('DOS-M02', 'Banque/Relevé de carte été 2020.pdf', '2020-09-01', 'document', 'pdf',
     """RELEVÉ DE CARTE - Titulaire : Léonce VAUCRESSOL
Juillet et août 2020 : retraits de 640 euros au total, pharmacie 118 euros, carburant 74 euros."""),
    ('DOS-M02', 'Numérisations/NUM_0322.pdf', '2009-08-16', 'document', 'scan',
     """La Roche-Esmerine, le 16 août 2009
Ma chère Sidonie, la vendange s'annonce tardive. Ton frère est venu dimanche avec les petits et nous avons goûté sous le tilleul.
Je t'embrasse. Ton père"""),
    ('DOS-M03', 'Contrats/Term sheet Harrowmere 2020.pdf', '2020-11-23', 'document', 'pdf',
     """HARROWMERE INSTRUMENTS LTD - TERM SHEET, NOT BINDING
Proposed minimum royalty: EUR 60,000 a year. Territory to be discussed.
Mr Alastair HOLLINBECK will send a full draft in the spring."""),
    ('DOS-M03', 'Contrats/Projet de rachat Opaldrey.docx', '2024-08-20', 'document', 'txt',
     """PROJET ABANDONNÉ
La MAISON OPALDREY proposait de racheter le nom pour 150 000 euros. Mme TILLOTIN a répondu non le 2 septembre 2024."""),
    ('DOS-M03', 'Courriels/2022-03-14 client de Lisborelle.eml', '2022-03-14', 'email_received', 'txt',
     """De : Service achats <achats@lisborelle-lab.test>
À : Rosemonde TILLOTIN <r.tillotin@opalindre.test>
Objet : votre concurrent
Bonjour, on nous a montré au salon un appareil qui ressemble beaucoup au vôtre. Le vendeur parlait d'une sortie récente, sans plus de détails."""),
    ('DOS-M03', 'Expertise/Kurzmitteilung Falkenthor.pdf', '2024-12-09', 'document', 'pdf',
     """FALKENTHOR DOSIERTECHNIK GmbH, Grauwenfels
Sehr geehrte Damen und Herren, das erste Muster haben wir erhalten. Der Versand des zweiten Musters ist für die kommende Woche vorgesehen."""),
    ('DOS-M03', 'Finances/Prévisions de vente 2021.pdf', '2021-01-25', 'document', 'pdf',
     """SARL OPALINDRE - Prévisions 2021
Doseurs : 1 300 unités à 690 euros. Pièces détachées : 84 000 euros. Marge attendue : 35 %."""),
    ('DOS-M03', 'Numérisations/SAISIE_0061.pdf', '2024-04-17', 'document', 'scan',
     """Note de préparation pour le lendemain
Rendez-vous à 8 h 15 devant le portail. Prévoir scellés, appareil photo et une clé de stockage neuve.
Demander le nom de la personne qui nous reçoit."""),
    ('DOS-M04', 'Contrats/Offre tarifaire 2022 non retenue.docx', '2022-11-08', 'document', 'txt',
     """OFFRE NON RETENUE
Ligne Port-Cervenoux - Peñasorda, camion complet : 3 150 euros l'aller, sans indexation. Offre expirée le 31 décembre 2022."""),
    ('DOS-M04', 'Expertise/Avis du mécanicien Peñasorda.pdf', '2025-01-15', 'document', 'pdf',
     """NOTE DU SERVICE D'ENTRETIEN
Le mécanicien estime que la remise en état prendrait six semaines environ. Il n'a pas chiffré les pièces et attend l'expert."""),
    ('DOS-M04', 'Assurance/Certificate of cover 2022.pdf', '2022-01-01', 'document', 'pdf',
     """HARBOURSTONE MARINE INSURANCE - CERTIFICATE 2022
Limit any one vehicle: EUR 250,000. This certificate expired on 31 December 2022."""),
    ('DOS-M04', 'Courriels/2025-01-07 quai de Peñasorda.eml', '2025-01-07', 'email_received', 'txt',
     """De : Réception <muelle@papelera-penasorda.test>
À : Exploitation <exploitation@transports-galverine.test>
Objet : caisses d'hier
Bonjour, les deux grandes caisses sont dans le hangar. Nous attendons nos techniciens pour les ouvrir. Merci de nous envoyer le nom de votre assureur."""),
    ('DOS-M04', 'Preuves/Relevé de température novembre 2024.pdf', '2024-11-19', 'document', 'pdf',
     """REMORQUE N° 41 - 18 novembre 2024
Pointe de 9,1 °C à 16 h 00 pendant le chargement, porte ouverte. Lot refusé puis remplacé. Sans rapport avec le voyage de janvier."""),
    ('DOS-M04', 'Numérisations/CMR_0933.pdf', '2025-01-02', 'document', 'scan',
     """LETTRE DE VOITURE
Départ le 2 janvier 2025. Deux caisses, poids brut 13 850 kilos, et un lot de colle sur palettes.
Observations du conducteur : caisses fermées, contenu non vérifié."""),
    ('DOS-M04', 'Courriels/2025-01-20 Tuomaanpoika.eml', '2025-01-20', 'email_received', 'txt',
     """De : Aarne TUOMAANPOIKA <aarne@kuuranmaan-paperikone.test>
À : Exploitation <exploitation@transports-galverine.test>
Objet : raportti
Hei, tarkastaja lähettää raporttinsa helmikuussa. Pyydämme odottamaan sitä ennen vastaustanne."""),
]
PIECES_ECARTEES = ['/Dossiers/DOS-M01/Copropriété/Projet de résolution ravalement.docx', '/Dossiers/DOS-M02/Notaire/Projet de donation jamais signé.docx',
                   '/Dossiers/DOS-M03/Contrats/Projet de rachat Opaldrey.docx', '/Dossiers/DOS-M04/Contrats/Offre tarifaire 2022 non retenue.docx']

# ------------------------------------------------------------------------------------------------ pièces courtes de remplissage
CABINET = ('Me Philippine ARTHOZOUL', 'arthozoul@cabinet-arthozoul.test')
CORRESPONDANTS = {
    'DOS-M01': [('Ottilie DRAVERNEY', 'ottilie@bruyandre-conseil.test'), ('Cabinet FOULQUERAY GESTION', 'syndic@foulqueray-gestion.test'), ('Me Gautier SALVIGNOL', 'g.salvignol@salvignol-avocat.test'), ('Cyprien NOUVREL', 'atelier@nouvrel-architecte.test'),
                ('QUALIVERNE CONTRÔLE', 'dossiers@qualiverne.test'), ('Ghislain PORTEFAIX-LOMBREUIL', 'direction@bruyandre-habitat.test')],
    'DOS-M02': [('Sidonie VAUCRESSOL', 'sidonie@vaucressol-famille.test'), ('Étude PUYBRACHET', 'etude@puybrachet-notaire.test'), ('Me Anaïs GRANDRUPT-SOYER', 'a.grandrupt@grandrupt-soyer.test'), ('Aliénor CASTELFRANC-ROUDIL', 'cabinet@castelfranc-roudil.test'),
                ('Inès MARLOTIN', 'ines.marlotin@boite-perso.test'), ('Eladio CIFUENTES MARRODÁN', 'notaria@cifuentes-marrodan.test')],
    'DOS-M03': [('Rosemonde TILLOTIN', 'r.tillotin@opalindre.test'), ('Me Loïc MALICORNE-BEY', 'l.malicorne@malicorne-bey.test'), ('Cabinet ROUVERAND-SICLE', 'mission@rouverand-sicle.test'), ('Alastair HOLLINBECK', 'a.hollinbeck@harrowmere.test'),
                ('MAISON OPALDREY', 'juridique@maison-opaldrey.test')],
    'DOS-M04': [('Exploitation GALVERINE', 'exploitation@transports-galverine.test'), ('Me Iris ESCALADA-RUEDA', 'i.escalada@escalada-rueda.test'), ('Aarne TUOMAANPOIKA', 'aarne@kuuranmaan-paperikone.test'), ('LOGISTIQUE BASTERVAL', 'planning@basterval.test'),
                ('HARBOURSTONE MARINE INSURANCE', 'claims@harbourstone.test')],
}
# sujet -> (thèmes dont les objets nourrissent les phrases communes, phrases propres)
SUJETS = {
    'DOS-M01': {
        'accès au toit': (('terrasses', 'reunions'), """Le code du cadenas [a changé|est affiché au local technique].
L'échelle fixe [est condamnée|sera contrôlée en {mois}].
Merci de prévenir les habitants du dernier étage [la veille|par affiche].
Un harnais [est prêté|doit être loué] pour {montant}."""),
        'seaux et bâches': (('terrasses', 'prejudice_copro'), """La bâche [claque au vent|tient encore].
Nous avons vidé {n} seaux [hier|depuis dimanche].
Le voisin du dernier étage [perd patience|a pris des photos].
La location coûte {montant}."""),
        'budget du syndicat': (('vie_copro',), """Le relevé de {mois} [est prêt|comporte une erreur].
Les charges [sont en hausse|ont été régularisées].
Trois copropriétaires [ont du retard|paient en deux fois].
La trésorerie est de {montant}."""),
        'réunions et disponibilités': (('reunions', 'procedure_m01'), """La date du {date} [convient à tous|pose difficulté].
La salle [est réservée jusqu'à {heure}|se trouve au rez-de-chaussée].
Merci d'apporter [vos plans|les originaux].
Me Salvignol [sera remplacé|viendra seul]."""),
        'dossier des ouvrages exécutés': (('ouvrage', 'causes'), """Il manque [la notice des volets|deux plans de réseaux].
Les fichiers [sont trop lourds|arrivent en deux envois].
L'indice du plan [n'est pas le bon|est à vérifier].
La copie papier [est aux archives|compte {n} classeurs]."""),
        'honoraires et suivi': (('procedure_m01',), """La provision de {montant} [est arrivée|reste attendue].
Le relevé de {mois} [part aujourd'hui|tient sur une page].
La convention [est signée|prévoit un forfait]."""),
        'jardin et parties communes': (('vie_copro', 'facades'), """Le tilleul [perd ses branches|sera taillé en {mois}].
L'arrosage [fuit près du banc|est coupé].
La lampe du porche [clignote|est remplacée].
Le devis du paysagiste [est de {montant}|se fait attendre]."""),
    },
    'DOS-M02': {
        'clés et visites': (('maison_fam', 'indivision'), """Le trousseau [est chez la voisine|compte sept clés].
La visite du {date} [est maintenue|tombe un jour férié].
Le portail [ferme mal|est resté ouvert].
Merci de [couper l'eau|relever le courrier]."""),
        'papiers de famille': (('papiers', 'masse'), """J'ai retrouvé [un carton de lettres|deux albums].
Le livret [date de 1961|est à l'étude].
Les photographies [sont partagées|seront copiées].
Une traduction coûterait {montant}."""),
        'entretien de la maison': (('maison_fam', 'indivision'), """La chaudière [est repartie|fait du bruit].
Le jardinier [vient en {mois}|demande {montant}].
Une tuile [est tombée dans la cour|a été remplacée].
Les volets de l'étage [restent fermés|sont à repeindre]."""),
        'voyage en Espagne': (('masse', 'droits_heritiers'), """Le vol du {date} [est complet|part à {heure}].
Le notaire espagnol [reçoit le matin|parle un peu français].
Il faut prévoir [un interprète|deux copies du passeport].
L'hôtel [coûte {montant}|est à dix minutes]."""),
        'terres et bois': (('terres', 'parts_scea'), """Le garde [a vu des traces de tracteur|repasse {jour}].
La coupe [est reportée|n'est pas marquée].
La clôture [est à refaire sur {n} mètres|tient avec du fil].
Le maire [demande un plan|propose un échange de chemin]."""),
        'calendrier et audiences': (('procedure_m02',), """L'audience est [reportée au {date}|maintenue à {heure}].
Le confrère [demande un délai|a conclu hier soir].
Votre présence [n'est pas utile|est souhaitée]."""),
        'honoraires et suivi': (('procedure_m02', 'droits_heritiers'), """La provision de {montant} [est arrivée|reste attendue].
Le relevé de {mois} [part aujourd'hui|vous sera remis].
Merci de [vérifier votre adresse|signer la convention]."""),
    },
    'DOS-M03': {
        'essais au laboratoire': (('technique_brevet', 'comparaison'), """Le banc d'essai [est occupé|se libère {jour}].
La série de {mois} [donne de bons résultats|est à refaire].
Le technicien [note tout sur papier|a pris {n} mesures].
Un joint [a lâché|a été changé]."""),
        'salon professionnel': (('deloyal', 'marques'), """Le stand [fait douze mètres carrés|est près de l'entrée].
Les affiches [arrivent {jour}|sont trop sombres].
Nous avons rencontré {n} visiteurs [sérieux|de passage].
L'emplacement coûte {montant}."""),
        'traductions': (('procedure_m03', 'anteriorites'), """Le traducteur [demande {montant}|rend son texte {jour}].
Un terme technique [reste discuté|est mal rendu].
La version anglaise [fait foi|est incomplète].
Le glossaire [est joint|compte {n} mots]."""),
        'fournisseurs de laiton': (('marge', 'ventes'), """Le cours du laiton [remonte|se calme].
La livraison de {mois} [est partielle|est en avance].
Le fournisseur [accorde une remise|change de transporteur].
La facture est de {montant}."""),
        'étiquettes et emballages': (('marques', 'ventes'), """Le nouveau carton [est plus solide|coûte {montant} de plus].
La maquette [est validée|comporte une faute].
L'imprimeur [livre {jour}|réclame le fichier]."""),
        'calendrier et audiences': (('procedure_m03',), """L'audience est [reportée au {date}|maintenue à {heure}].
Le confrère [a communiqué {n} pièces|garde le silence].
La clôture [approche|est repoussée]."""),
        'honoraires et suivi': (('procedure_m03', 'prejudice_pi'), """La provision de {montant} [est arrivée|reste attendue].
Le relevé de {mois} [part aujourd'hui|est joint].
Les frais de traduction [sont à part|sont compris]."""),
    },
    'DOS-M04': {
        'planning des camions': (('organisation', 'annexes_tr'), """Le camion n° {n} [rentre {jour}|est à l'atelier].
Le chargement de {heure} [est avancé|est confié à un confrère].
Un rendez-vous [manque sur le portail|est confirmé].
Le trajet de {mois} [est complet|laisse de la place]."""),
        'palettes et consignes': (('chargement', 'prix_tr'), """Il manque {n} palettes [au retour|sur le bon].
Le client [les rend {jour}|conteste le compte].
Le solde représente {montant}.
Les palettes cassées [sont mises de côté|ne sont pas reprises]."""),
        'entretien des remorques': (('mesures', 'organisation'), """Le groupe froid [a été révisé|fait un bruit].
La visite technique [est prévue le {date}|est passée].
La bâche [est recousue|laisse passer la lumière].
La réparation coûte {montant}."""),
        'traductions': (('procedure_m04', 'dommage'), """Le texte finnois [est chez la traductrice|compte {n} pages].
La version espagnole [arrive {jour}|manque de précision].
Le devis est de {montant}."""),
        'factures en attente': (('prix_tr', 'annexes_tr'), """La facture de {mois} [est contestée|part en relance].
Le client [paie par virement|demande un duplicata].
Le total est de {montant}.
Le comptable [passe {jour}|attend le bon signé]."""),
        'calendrier et audiences': (('procedure_m04',), """L'audience est [reportée au {date}|maintenue à {heure}].
Le confrère [a répondu en deux lignes|demande un délai].
Le tribunal [siège au premier étage|a changé de greffe]."""),
        'honoraires et suivi': (('procedure_m04', 'responsabilite_tr'), """La provision de {montant} [est arrivée|reste attendue].
Le relevé de {mois} [part aujourd'hui|est joint].
L'assureur [participe aux frais|n'a pas répondu]."""),
    },
}
CADRES_COURTS = """Pouvez-vous me dire ce qu'il en est de {o} ?
Je n'ai rien reçu de neuf sur {o}.
Une remarque [au passage|avant d'oublier] : {o} ne figure pas dans votre liste.
J'ai noté {o} pour [la prochaine réunion|notre appel de {jour}].
On m'a parlé de {o}, [sans insister|en termes assez vagues].
La question de {o} [revient souvent|me paraît secondaire|sera vue plus tard].
Je garde une copie de ce qui touche à {o}.
Il me semble que nous avions déjà réglé {o} en {mois}.
Un mot sur {o} [suffirait|me rassurerait].
Quant à {o}, je m'en remets à vous.
Le message du {date} évoquait {o}.
Je préfère attendre avant de trancher sur {o}."""
FOURNISSEURS = {
    'DOS-M01': {'ÉCHAFAUDAGES MOURVELLE': ['Location de tour', 'Montage', 'Filet de protection', 'Transport'], 'PLOMBERIE GRANVIEUX': ['Débouchage', 'Joint et bride', 'Déplacement', 'Heure de nuit'], 'IMPRIMERIE CASTAIGNET': ['Photocopies', 'Reliure', 'Envoi recommandé']},
    'DOS-M02': {'JARDINS POURCELET': ['Tonte', 'Taille de haie', 'Évacuation des tontes', 'Désherbage'], 'MENUISERIE AUDRESSET': ['Volet', 'Gond', 'Main-d\'oeuvre', 'Vernis'], 'AGENCE LINGUARDENT': ['Traduction', 'Certification', 'Envoi']},
    'DOS-M03': {'LAITONS DU MARQUENAC': ['Barres de laiton', 'Découpe', 'Certificat matière', 'Port'], 'STUDIO PIXAVRIL': ['Prise de vue', 'Retouche', 'Mise en page'], 'MICROMÉTAL SERANDON': ['Usinage', 'Contrôle', 'Emballage', 'Outillage']},
    'DOS-M04': {'PNEUS VALDORNET': ['Pneu directeur', 'Montage', 'Équilibrage', 'Dépannage'], 'FROID ROUTIER HESPARGUE': ['Révision du groupe', 'Filtre', 'Recharge', 'Main-d\'oeuvre'], 'LAVAGE DU LAZARET': ['Lavage de citerne', 'Lavage intérieur', 'Certificat']},
}
SERIES = {
    'DOS-M01': ('Copropriété/Appel de charges', 'Cabinet FOULQUERAY GESTION - Appel de charges', ['Charges générales', 'Eau froide', 'Chauffage', 'Total appelé'], 310),
    'DOS-M02': ('Banque/Relevé de la succession', 'Compte de la succession VAUCRESSOL - Relevé', ['Loyers de la grange', 'Assurance', 'Frais de tenue', 'Solde'], 1450),
    'DOS-M03': ('Finances/Situation mensuelle', 'SARL OPALINDRE - Situation mensuelle', ['Ventes de doseurs', 'Pièces détachées', 'Achats', 'Trésorerie'], 61000),
    'DOS-M04': ('Factures/Relevé de lignes', 'TRANSPORTS GALVERINE - Relevé de lignes', ['Lignes nationales', 'Lignes internationales', 'Péages', 'Carburant'], 38000),
}
NOMS_SCANS = {'DOS-M01': 'Numérisations/DOC-%04d.pdf', 'DOS-M02': 'Numérisations/NUM_%04d.pdf', 'DOS-M03': 'Numérisations/SAISIE_%04d.pdf', 'DOS-M04': 'Numérisations/CMR_%04d.pdf'}


# ------------------------------------------------------------------------------------------------ composition
JOURS = outils.JOURS
MOIS = {'fr': outils.MOIS,
        'en': 'January February March April May June July August September October November December'.split(),
        'de': 'Januar Februar März April Mai Juni Juli August September Oktober November Dezember'.split(),
        'es': 'enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre'.split(),
        'fi': 'tammikuu helmikuu maaliskuu huhtikuu toukokuu kesäkuu heinäkuu elokuu syyskuu lokakuu marraskuu joulukuu'.split()}
SOMMAIRE = {'fr': ('SOMMAIRE', 'Fait le %s', '%s, page %d'), 'en': ('CONTENTS', 'Dated %s', '%s, page %d'), 'de': ('INHALT', 'Stand: %s', '%s, Seite %d'), 'es': ('ÍNDICE', 'Fecha: %s', '%s, página %d'), 'fi': ('SISÄLLYS', 'Päiväys: %s', '%s, sivu %d')}


def _hasard(*cle):
    return random.Random('|'.join((GRAINE,) + tuple(str(c) for c in cle)))


def date_ecrite(jour, langue='fr'):
    mois = MOIS[langue][jour.month - 1]
    return {'fr': lambda: outils.date_longue(jour), 'en': lambda: '%d %s %d' % (jour.day, mois, jour.year), 'de': lambda: '%d. %s %d' % (jour.day, mois, jour.year),
            'es': lambda: '%d de %s de %d' % (jour.day, mois, jour.year), 'fi': lambda: '%d. %sta %d' % (jour.day, mois, jour.year)}[langue]()


def somme_ecrite(valeur, langue='fr'):
    if langue == 'fr':
        return outils.montant(valeur)
    entier = '{:,}'.format(int(valeur))
    return {'en': 'EUR ' + entier, 'de': entier.replace(',', '.') + ' Euro', 'es': entier.replace(',', ' ') + ' euros', 'fi': entier.replace(',', ' ') + ' euroa'}[langue]


def _varier(modele, hasard, jour, noms=(), langue='fr'):
    texte = modele
    while outils._CHOIX.search(texte):
        texte = outils._CHOIX.sub(lambda m: hasard.choice(m.group(1).split('|')), texte)

    def trou(m):
        nom = m.group(1)
        if nom == 'date':
            return date_ecrite(jour - datetime.timedelta(days=hasard.randint(5, 220)), langue)
        if nom == 'mois':
            return hasard.choice(MOIS[langue]) + ('ssa' if langue == 'fi' else '')
        if nom == 'jour':
            return hasard.choice(JOURS)
        if nom == 'heure':
            return '%d h %02d' % (hasard.randint(8, 18), hasard.choice((0, 10, 20, 40, 50)))
        if nom == 'n':
            return str(hasard.randint(2, 29))
        if nom == 'montant':
            return somme_ecrite(hasard.randint(110, 9700), langue)
        if nom == 'nom':
            return hasard.choice(list(noms) or ['un participant'])
        raise KeyError(nom)
    texte = outils._TROU.sub(trou, texte)
    return outils._ELISION.sub(r"\1'\2", texte) if langue == 'fr' else texte


def _accorder(texte, langue):
    if langue == 'fr':
        texte = outils._contracter(texte)
    elif langue == 'es':
        texte = re.sub(r'\b([Dd])e el ', r'\1el ', re.sub(r'\b([Aa]) el ', r'\1l ', texte))
    return texte[0].upper() + texte[1:]


def _phrase(theme, registre, langue, hasard, jour, noms, deja, vus):
    """Une phrase de remplissage, jamais deux fois la même dans le jeu, ni deux fois le même modèle ou le même objet dans une page."""
    _, objets, propositions = THEMES[theme]
    objets, propositions, cadres = objets.split('|'), propositions.split('\n'), CADRES[registre].split('\n')
    texte = ''
    for _ in range(120):
        if hasard.random() < 0.14:
            modele, objet = hasard.choice(propositions), ''
        else:
            modele, objet = hasard.choice(cadres), hasard.choice(objets)
        if modele in vus or objet in vus:
            continue
        texte = _accorder(_varier(modele.replace('{o}', objet), hasard, jour, noms, langue), langue)
        if hasard.random() < 0.35 and texte.endswith('.') and ' ; ' not in texte:
            texte = texte[:-1] + _varier(hasard.choice(FINS[registre].split('|')), hasard, jour, noms, langue) + '.'
        if texte not in deja:
            vus.update({modele, objet} - {''})
            break
    deja.add(texte)
    return texte


def _cellule(colonne, hasard):
    genre = colonne[0]
    if genre == 'eur':
        return outils.montant(hasard.randint(colonne[1], colonne[2]) + hasard.choice((0, 0, 0.5, 0.25))).replace(' euros', '')
    if genre == 'n':
        return '{:,}'.format(hasard.randint(colonne[1], colonne[2])).replace(',', ' ')
    if genre == 'pct':
        return ('%.1f %%' % hasard.uniform(colonne[1], colonne[2])).replace('.', ',')
    return hasard.choice(colonne[1].split('|'))


def _tableau(theme, hasard, jour, numero):
    titre, entetes, libelles, colonnes = hasard.choice(TABLES[theme])
    lignes = [titre + ', feuille %d' % numero, entetes]
    if colonnes is None:                                    # journal de température : toujours dans la consigne
        instant = datetime.datetime(jour.year, jour.month, jour.day) - datetime.timedelta(days=hasard.randint(12, 60), hours=hasard.randint(0, 23))
        for _ in range(hasard.randint(8, 13)):
            instant += datetime.timedelta(hours=1)
            lignes.append('%s %d h 00 | %s | %s °C | porte fermée' % (instant.strftime('%d/%m/%Y'), instant.hour, hasard.choice(LIEUX), ('%.1f' % hasard.uniform(3.1, 6.6)).replace('.', ',')))
        return lignes
    libelles = libelles.split('|')
    for rang, libelle in enumerate(hasard.sample(libelles, hasard.randint(min(6, len(libelles)), min(11, len(libelles))))):
        if theme == 'objets_art':
            libelle = 'N° %d %s' % (numero * 20 + 200 + rang, libelle)
        lignes.append(' | '.join([libelle] + [_cellule(c, hasard) for c in colonnes]))
    return lignes


def _chemin(d):
    return '/Dossiers/%s/%s' % (d['dossier'], d['chemin'])


def _long_document(d, echelle, passages, deja):
    """Page de garde, sommaire, chapitres, faits aux pages prévues et remplissage ; deux versions d'une pièce partagent le même tirage."""
    langue, forme = d.get('langue', 'fr'), d.get('forme', 'pdf')
    hasard = _hasard('long', d['dossier'], d.get('jumeau') or d['chemin'])
    jour, reference = datetime.date.fromisoformat(d['date']), datetime.date.fromisoformat(d.get('date_ref', d['date']))
    titre_sommaire, fait_le, ligne_sommaire = SOMMAIRE[langue]
    pages = [list(d['entete']) + [fait_le % date_ecrite(jour, langue), titre_sommaire] + [ligne_sommaire % (titre, debut) for debut, titre, _ in d['plan']]]
    article = 0
    for numero in range(2, d['pages'] + 1):
        rang, (debut, titre, themes) = [(i, s) for i, s in enumerate(d['plan'], 1) if s[0] <= numero][-1]
        page = []
        if numero == debut:
            page.append(titre)
            article = 0
        theme = themes[(numero - debut) % len(themes)]
        if numero == debut or hasard.random() < 0.45:
            article += 1
            prefixe = {'contrat': 'Article %d.%d - ', 'contract_en': 'Clause %d.%d - '}.get(d['registre'], '%d.%d ')
            page.append(prefixe % (rang, article) + hasard.choice(THEMES[theme][0].split('|')))
        corps, vus = [], set()
        en_tableau = theme in TABLES and hasard.random() < d.get('tableaux', 0)
        nombre = hasard.randint(1, 2) if en_tableau else hasard.randint(4, 5)
        for _ in range(max(1, round(nombre * min(1.0, echelle)))):
            corps.append([' '.join(_phrase(theme, d['registre'], langue, hasard, reference, d['noms'], deja, vus) for _ in range(hasard.randint(2, 3)))])
        if en_tableau:
            corps.append(_tableau(theme, hasard, reference, numero))
        for fait in d['faits'].get(numero, ()):
            corps.insert(hasard.randint(0, len(corps)), [fait] if isinstance(fait, str) else fait)
        pages.append(page + [ligne for bloc in corps for ligne in bloc] + ['%d/%d' % (numero, d['pages'])])
    bruit = _hasard('bruit', d['dossier'], d['chemin'])
    return {'dossier': d['dossier'], 'chemin': _chemin(d), 'nature': 'document', 'date': d['date'], 'texte': outils._mettre_en_page(pages, forme, passages, bruit)}


def _propos(dossier, hasard, jour, nombre, sujet):
    themes, propres = SUJETS[dossier][sujet]
    objets = [o for t in themes for o in THEMES[t][1].split('|')]
    noms = [n for n, _ in CORRESPONDANTS[dossier]]
    propres = hasard.sample(propres.split('\n'), min(len(propres.split('\n')), nombre - nombre // 2))
    communs = nombre - len(propres)
    cadres = [c.replace('{o}', o) for c, o in zip(hasard.sample(CADRES_COURTS.split('\n'), communs), hasard.sample(objets, communs))]
    phrases = [_accorder(_varier(p, hasard, jour, noms), 'fr') for p in propres + cadres]
    hasard.shuffle(phrases)
    return phrases


def _piece_courte(dossier, rang, en_scan, pris):
    hasard = _hasard('courte', dossier, rang)
    jour = datetime.date(2022, 6, 1) + datetime.timedelta(days=hasard.randint(0, 1240))
    sujet = hasard.choice(sorted(SUJETS[dossier]))
    autre = hasard.choice(CORRESPONDANTS[dossier])
    genre = hasard.choices(('courriel', 'lettre', 'facture', 'serie', 'note', 'reunion'), (0 if en_scan else 36, 18, 18, 10, 11, 7))[0]
    nature, forme = 'document', 'pdf'
    if genre == 'courriel':
        recu = hasard.random() < 0.75
        nature, forme = ('email_received' if recu else 'email_sent'), 'txt'
        de, a = (autre, CABINET) if recu else (CABINET, autre)
        chemin = 'Courriels/%s %s.eml' % (jour.isoformat(), sujet)
        pages = [['De : %s <%s>' % de, 'À : %s <%s>' % a, 'Objet : ' + sujet, hasard.choice(('Bonjour,', 'Bonsoir,', 'Pour suivre :')), ' '.join(_propos(dossier, hasard, jour, hasard.randint(4, 7), sujet)), 'Cordialement, ' + de[0]]]
    elif genre == 'lettre':
        phrases = _propos(dossier, hasard, jour, 7, sujet)
        chemin = 'Courriers/%s %s.pdf' % (jour.isoformat(), sujet)
        pages = [[autre[0], 'Le ' + outils.date_longue(jour), 'Objet : ' + sujet, ' '.join(phrases[:4]), ' '.join(phrases[4:]), 'Avec mes salutations.']]
    elif genre == 'facture':
        societe = hasard.choice(sorted(FOURNISSEURS[dossier]))
        titre = hasard.choice(('Facture', 'Facture', 'Devis'))
        numero = '%s%d-%03d' % (societe[:3], jour.year, hasard.randint(100, 999))
        postes = [(p, hasard.randint(25, 1700)) for p in hasard.sample(FOURNISSEURS[dossier][societe], hasard.randint(2, 3))]
        chemin = 'Factures et devis/%s %s.pdf' % (titre, numero)
        pages = [['%s - %s n° %s du %s' % (societe, titre, numero, outils.date_longue(jour))] + ['%s : %s' % (p, outils.montant(v)) for p, v in postes] + ['Total hors taxes : ' + outils.montant(sum(v for _, v in postes)), hasard.choice(('Règlement sous un mois.', 'Payé par virement.', 'Sans escompte.'))]]
    elif genre == 'serie':
        base_chemin, titre, postes, base = SERIES[dossier]
        chemin = '%s %d-%02d.pdf' % (base_chemin, jour.year, jour.month)
        pages = [['%s, %s %d' % (titre, MOIS['fr'][jour.month - 1], jour.year)] + ['%s : %s' % (p, outils.montant(base * k * hasard.uniform(0.9, 1.1))) for p, k in zip(postes, (1, 0.17, 0.44, 1.6))] + ['Édité le ' + outils.date_longue(jour)]]
    elif genre == 'note':
        forme = 'txt'
        chemin = 'Notes du cabinet/%s %s.docx' % (jour.isoformat(), sujet)
        pages = [['Note du %s, appel de %s' % (outils.date_longue(jour), autre[0])] + _propos(dossier, hasard, jour, 5, sujet)]
    else:
        sujets = hasard.sample(sorted(SUJETS[dossier]), 4)
        chemin = 'Réunions/Compte rendu du %s.pdf' % jour.isoformat()
        pages = [['COMPTE RENDU du ' + outils.date_longue(jour), 'Points vus : ' + ', '.join(sujets)]] + [[s.capitalize(), ' '.join(_propos(dossier, hasard, jour, 8, s))] for s in sujets]
    if en_scan:
        forme, chemin = 'scan', NOMS_SCANS[dossier] % (1000 + 17 * rang + hasard.randint(0, 9))
    base, extension = chemin.rsplit('.', 1)
    suite = 2
    while chemin in pris:
        chemin, suite = '%s (%d).%s' % (base, suite, extension), suite + 1
    pris.add(chemin)
    return {'dossier': dossier, 'chemin': '/Dossiers/%s/%s' % (dossier, chemin), 'nature': nature, 'date': jour.isoformat(), 'texte': outils._mettre_en_page(pages, forme, (), hasard)}


# ------------------------------------------------------------------------------------------------ jeu complet
def lire_questions():
    questions = json.loads(QUESTIONS.read_text(encoding='utf-8'))['questions']
    for q in questions:
        q.setdefault('interdits', [])
        q['piege'] = 'sans_reponse' if q['genre'] == 'sans_reponse' else 'voisine' if q['interdits'] else ''
        q['memoire_attendue'] = ''
    return questions


def generer(echelle=1.0):
    """Le jeu complet, identique à chaque appel pour une même ``echelle`` ; les réponses et leurs pages ne dépendent pas de l'échelle."""
    if not echelle > 0:
        raise ValueError('echelle doit être strictement positive')
    questions = lire_questions()
    passages = {}
    for q in questions:
        for chemin in q['attendus']:
            passages.setdefault(chemin, []).append(q['passage'])
    documents, deja, avant_jumeau = [], set(), {}
    for dossier in (d['id'] for d in DOSSIERS):
        lot, pris = [], set()
        for d in LONGS:
            if d['dossier'] == dossier:
                connues = deja
                if d.get('jumeau'):                         # la seconde version repart de l'état d'avant la première : même texte
                    connues = set(avant_jumeau.setdefault(d['jumeau'], frozenset(deja)))
                lot.append(_long_document(d, echelle, passages.get(_chemin(d), ()), connues))
                deja |= connues
        for dos, chemin, date, nature, forme, texte in VOISINES:
            if dos == dossier:
                complet = '/Dossiers/%s/%s' % (dossier, chemin)
                pages = [page.split('\n') for page in texte.split('\n\f')]
                lot.append({'dossier': dossier, 'chemin': complet, 'nature': nature, 'date': date, 'texte': outils._mettre_en_page(pages, forme, (), _hasard('piece', complet))})
                pris.add(chemin)
        reste = max(0, round((PIECES_PAR_DOSSIER - len(lot)) * echelle))
        lot += [_piece_courte(dossier, rang, rang < round(reste / 12), pris) for rang in range(reste)]
        _hasard('ordre', dossier).shuffle(lot)
        documents += lot
    return {'version': VERSION, 'avertissement': AVERTISSEMENT, 'graine': GRAINE, 'echelle': echelle, 'dossiers': [dict(d) for d in DOSSIERS], 'documents': documents,
            'decisions': {'pieces_ecartees': list(PIECES_ECARTEES), 'memoire': [], 'assertions': [], 'reserves': {}}, 'questions': questions}


nombre_de_pages = outils.nombre_de_pages


def resume(jeu):
    docs = jeu['documents']
    longs = [d for d in docs if nombre_de_pages(d['texte']) >= PAGES_LONG]
    positives = [q for q in jeu['questions'] if q['genre'] == 'longue']
    return {'documents': dict(Counter(d['dossier'] for d in docs)), 'scans': sum(MARQUE_OCR in d['texte'] for d in docs), 'longs': sorted(nombre_de_pages(d['texte']) for d in longs),
            'longs_en_scan': sum(MARQUE_OCR in d['texte'] for d in longs), 'mots': sum(len(d['texte'].split()) for d in docs), 'questions': dict(Counter(q['genre'] for q in jeu['questions'])),
            'par_langue': dict(Counter(q['langue'] for q in positives)), 'par_nature': dict(Counter(q['nature_cas'] for q in positives)), 'par_formulation': dict(Counter(q['formulation'] for q in positives))}


if __name__ == '__main__':
    import time
    depart = time.perf_counter()
    print(json.dumps(resume(generer()), ensure_ascii=False, indent=1))
    print('Généré en %.1f s, rien n\'a été enregistré.' % (time.perf_counter() - depart))

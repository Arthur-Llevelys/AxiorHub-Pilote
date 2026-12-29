#!/usr/bin/env python3
"""5.6.134 (b) : quatrième jeu d'essai FICTIF, écrit pour juger UNE SEULE FOIS la recherche de passages dans les pièces d'un dossier.

``generer(echelle=1.0)`` rend un dictionnaire au même format que ``scripts/jeu_essai134.py`` (dossiers, documents, decisions, questions) :
4 dossiers de 100 pièces (cession de titres avec garantie de passif, marché de travaux reçu avec réserves, distribution internationale, prêt et
cautionnement), dont 25 documents de 34 à 104 pages. Rien n'est écrit sur le disque. Le jeu a été écrit SANS lire le moteur de recherche ni
aucune mesure : ne jamais corriger une question, un fait ou une page pour améliorer un résultat, et ne jamais s'en servir pour régler quoi que ce soit.

- Tous les noms, sociétés, communes, références et montants sont inventés ; les adresses électroniques sont en ``.test``.
- Les questions sont écrites à la main dans ``tests/data/recherche134b/questions.json`` (mêmes clés que le jeu 134), toutes en français, y compris
  sur les pièces anglaises, allemandes, espagnoles et finnoises. Genres : « longue » (un passage dans une longue pièce), « courte » (un passage dans
  une pièce courte), « plusieurs » (2 à 4 passages, tous nécessaires, dans la clé « indispensables »), « sans_reponse ».
- Rôles des passages indispensables : « règle » (y compris une version ancienne), « exception » (y compris un plafond ou une précision qui borne la
  règle), « avenant » (y compris la version en vigueur qui remplace l'ancienne), « preuve », « contradiction » (thèse adverse).
- Un passage attendu est une phrase entière (ou une ligne de tableau). Dans une pièce courte sans pagination, ``page`` vaut ``null``.
- Deux pièces existent en deux versions, identiques mot pour mot sauf la page de garde et trois phrases ; la question simple précise la version.
- Comme dans le jeu 134, toutes les phrases écrites à la main et une phrase de remplissage sur quinze sont gardées entières sur leur ligne.
- Seul l'outillage (mise en page, bruit de lecture, montants, dates) vient des jeux précédents ; aucun texte n'en est repris.

Exemple : python scripts/jeu_essai134b.py            # résumé des volumes, sans rien enregistrer
"""
from collections import Counter
import datetime
import importlib.util
import json
from pathlib import Path
import random
import re

RACINE = Path(__file__).resolve().parents[1]
_spec = importlib.util.spec_from_file_location('jeu_essai133', RACINE / 'scripts' / 'jeu_essai133.py')
jeu133 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(jeu133)
outils = jeu133.outils

QUESTIONS = RACINE / 'tests' / 'data' / 'recherche134b' / 'questions.json'
GRAINE = 'axiorhub-5.6.134b-jugement-unique'
VERSION = 1
PIECES_PAR_DOSSIER = 100
PAGES_LONG = 30                   # à partir de ce nombre de pages, un document est « long »
MARQUE_OCR = outils.MARQUE_OCR
AVERTISSEMENT = 'Données entièrement fictives (noms, sociétés, communes et références inventés, domaines en .test).'

DOSSIERS = [
    {'id': 'DOS-P01', 'nom': 'Cession des titres GRANDVERNEIX, garantie de passif', 'client': 'SAS FINANCIÈRE MIRECOURBE'},
    {'id': 'DOS-P02', 'nom': 'Marché du chai COOPÉRATIVE DE SERPOLENNE c/ VALCOUDRAY', 'client': 'COOPÉRATIVE VINICOLE DE SERPOLENNE'},
    {'id': 'DOS-P03', 'nom': 'Distribution AUBEGRISE / LARKSTEAD et OLMEDRANA', 'client': "SAS VERRERIES D'AUBEGRISE"},
    {'id': 'DOS-P04', 'nom': 'Cautionnement CORBELUNE c/ BANQUE DU VAL TRISTAIN', 'client': 'Anthelme CORBELUNE'},
]
# Noms propres du jeu : le test vérifie qu'aucun ne figure dans les jeux précédents.
NOMS_PROPRES = """Aubressac Grandverneix Mirecourbe Colvarin Lestranvel Osmonval Volcambre Malvaucourt Punnuskoski Vaskiharjula Bardecourt Hietavirpikoski Valtarin
Serpolenne Valcoudray Richebraque Kesselbrunn Niederfalkenried Solvigne Fontbrunel Castagnèdre Dornquelster
Aubegrise Larkstead Olmedrana Montaubrac Hollowdene Quimbarredo Pendragorn Thornbeckley Ferrugine
Corbelune Tristain Hautepierron Rochemurette Malgornelle Sabrelin
Vaudremolle Pont-Neuvain Val-Mortier Trois-Moulinets Segondin Ormeaux-Gris Bellegrève Grand-Étiage Kivelänsaari Orbeval Pierrefeuillet Serpolière Belleplie Lémanceau Haut-Grenay Petit-Arsenal Sourdelle Montbrandel Ballyferrin
Théophraste Radegonde Hermance Domitille Corentin Philiberte Cyrielle Gauvain Winifred Anthelme Léopoldine Fulbert Sylvère Odilon""".split()

# ------------------------------------------------------------------------------------------------ phrases de remplissage
# {o} reçoit un objet du thème, toujours au singulier. Variantes [a|b|c], trous {date} {mois} {n} {montant} {nom} {heure}.
CADRES = {
    'contrat': """Les précisions utiles sur {o} figurent [dans un document séparé|à l'annexe {n}|au dossier de signature].
Chaque signataire reconnaît avoir pu interroger l'autre sur {o}.
Un écrit constate tout changement affectant {o}.
Il n'est dérogé aux usages concernant {o} que [pour un motif sérieux|par une mention expresse|sur échange de lettres].
La charge matérielle de {o} revient [à celui qui en a pris l'initiative|au signataire le plus diligent].
À réception d'une question sur {o}, une réponse est donnée sous {n} jours.
La nullité éventuelle d'une ligne relative à {o} laisse subsister [le reste du texte|les autres engagements].
Les parties tiennent {o} pour [un élément d'information|une simple modalité|un point accessoire].
S'agissant de {o}, les mots gardent [leur sens courant|le sens donné en tête d'acte].
Toute copie de {o} porte la date et le nom de son auteur.
Ce qui touche à {o} est revu [tous les {n} mois|lors de la réunion de {mois}|à la demande du plus diligent].
Le présent paragraphe ne remet pas en cause {o} [pour le passé|à la date de l'acte].
Un différend limité à {o} n'autorise personne à suspendre le reste.""",
    'conclusions': """Le débat sur {o} [a été ouvert tardivement|n'a jamais eu l'importance qu'on lui prête|se résume à une affirmation].
On lit en face que {o} [expliquerait tout|serait un détail|aurait changé en {mois}], ce qui [ne convainc pas|reste à démontrer].
{nom} se garde bien de commenter {o}.
Il suffit de relire la pièce n° {n} pour situer {o} à sa juste place.
La question de {o} [ne commande pas l'issue du procès|sera traitée d'un mot|appelle deux remarques].
Dans son courrier du {date}, {nom} évoquait {o} [en passant|sans rien réclamer|pour la première fois].
Rien n'interdisait de verser aux débats un document sur {o}.
L'adversaire confond {o} avec [un élément voisin|ce qui s'est passé en {mois}|une hypothèse].
À supposer que {o} [soit utile au raisonnement|ait son importance], la conséquence en serait nulle.
Les échanges de {mois} montrent que {o} [ne gênait personne|n'intéressait plus grand monde|faisait l'unanimité].
Il est donné acte à {nom} de ses explications sur {o}.
Faute de mieux, on se rabat sur {o}.""",
    'expertise': """{nom} a répondu aux questions posées sur {o} le {date}.
Les documents remis sur {o} tiennent en {n} feuillets.
Aucune des personnes présentes n'a contesté la description de {o}.
Le point relatif à {o} [a été laissé en suspens|est repris dans le tableau suivant|n'influe pas sur le résultat].
Une demande complémentaire portant sur {o} est partie le {date}, [réponse reçue sous {n} jours|sans retour à ce jour].
On relève, à propos de {o}, un écart de {montant} [entre deux sources|dû à un arrondi|sans portée].
L'information donnée par {nom} sur {o} a été [recoupée|retenue avec prudence|classée].
Pour {o}, la méthode suivie est [celle de l'usage|décrite en annexe {n}|la plus simple possible].
La visite de {mois} a permis de voir {o}.
Il est rappelé que {o} [n'entre pas dans la mission|a fait l'objet d'une note antérieure|concerne une période plus ancienne].
Le dossier de travail conserve la trace de {o} sous la cote {n}.
{nom} a souhaité que {o} soit mentionné ici, [ce qui est fait|sans en tirer de conséquence].""",
    'chantier': """{o} : [avancement normal|en attente|terminé à {n} %].
{o}, à revoir avec {nom} [mardi|avant la fin du mois|lors du prochain point].
{nom} signale {o} [sans gravité|pour information|à surveiller].
Rappel du compte rendu précédent : {o}.
Voir croquis {n} pour {o}.
Point fait à {heure} sur {o}.
{o} : [à faire en semaine {n}|deux jours de décalage|reprise ce matin].
Photo {n} : {o}.
Accès dégagé pour {o}, [merci à l'équipe|à maintenir].
Commande passée le {date} pour {o}.
Demande de {nom} : protéger {o} pendant la nuit.
{o} : [rien à redire|cote à vérifier|sans observation].""",
    'sentence': """La partie demanderesse consacre {n} paragraphes à {o}.
Il a été question de {o} lors de l'audience tenue le {date}.
Le tribunal prend note de ce que {nom} ne discute plus {o}.
Aucune pièce produite sous le numéro {n} n'éclaire {o}.
S'agissant de {o}, les parties [s'accordent sur les faits|s'en remettent aux écritures|ont déposé une note commune].
La portée de {o} [sera appréciée plus tard|n'est pas décisive à ce stade|dépend des preuves à venir].
Un témoin entendu à {heure} a brièvement évoqué {o}.
Le calendrier fixé en {mois} réservait une place à {o}.
Les observations écrites sur {o} ont été reçues dans les temps.
Le tribunal n'aperçoit pas en quoi {o} [modifierait l'analyse|gênerait la suite de l'instance].
Chacun a pu répondre sur {o} avant le {date}.""",
    'banque': """{o} : pièce [reçue le {date}|manquante|illisible], relance faite.
Vu {nom} en agence, conversation sur {o}.
{o} à actualiser au plus tard en {mois}.
Saisie de {o} faite par l'agent {n}.
Commentaire sur {o} : [rien de nouveau|le client est d'accord|à rapprocher de l'an passé].
Contrôle de second niveau sur {o}, visa du {date}.
Envoi au siège de {o} sous bordereau {n}.
Écart de {montant} constaté sur {o}, [expliqué par le client|régularisé|sans suite].
Appel de {heure} au sujet de {o}.
Archiver {o} avec le dossier papier.
Demander à {nom} une copie de {o}.""",
    'contract_en': """The parties have discussed {o} and consider it [satisfactory|a matter of routine|adequately described].
Each party bears its own expenses in connection with {o}.
Any remark concerning {o} should reach the other party within {n} days.
{o} may be adapted by an exchange of letters [signed by a director|between the persons named in Schedule {n}].
Nothing said about {o} creates [a partnership|an employment relationship|a right for third parties].
The headings used for {o} are for convenience only.
A copy of {o} is kept [at the registered office|by the export department|for {n} months].
If {o} proves [inaccurate|incomplete|impractical], the parties meet to correct it.
The person in charge of {o} is designated each {mois}.
Silence about {o} is not to be read as consent.
{o} is reviewed together with the yearly business plan.
The wording adopted for {o} replaces that of the letter of {date}.""",
    'lieferung': """{o} ist vom Besteller [vor Beginn der Arbeiten zu prüfen|auf Verlangen vorzulegen|schriftlich zu bestätigen].
{o} entspricht dem Stand vom {date}.
{o} wird in Blatt {n} der Zeichnungen [dargestellt|erläutert|vermerkt].
{o} kann vom Lieferanten innerhalb von {n} Tagen angepasst werden.
{o} gehört [zum üblichen Lieferumfang|nicht zu den Nebenleistungen|zu den vorbereitenden Arbeiten].
{o} bleibt bis zur Übergabe [abgedeckt|beim Lieferanten|gekennzeichnet].
{o} ist nur Fachpersonal zugänglich.
{o} wird [im {mois}|bei jeder Besprechung|auf Wunsch] kurz protokolliert.
{o} darf auf der Baustelle nicht [verstellt|entfernt|ohne Rücksprache versetzt] werden.
{o} wird auf Nachfrage von {nom} erläutert.
{o} wurde mit dem Architekten abgestimmt.""",
    'agencia': """Las partes han examinado {o} y [lo estiman suficiente|dejan constancia escrita|no formulan reservas].
{nom} responderá a las preguntas sobre {o} en {n} días.
Cualquier cambio en {o} se comunicará [por carta|antes de {mois}|a la dirección indicada en el encabezamiento].
El agente guarda una copia de {o} [en su oficina|durante {n} meses].
{o} no constituye [una promesa de venta|un derecho adquirido|una condición esencial].
Se adjunta como documento {n} una descripción de {o}.
En lo no previsto sobre {o}, se estará a [los usos del comercio|la buena fe|lo hablado el {date}].
La empresa puede solicitar noticias de {o} en cualquier momento.
{o} se revisa cada {n} meses.
Lo relativo a {o} no altera las demás cláusulas.
Las traducciones de {o} tienen valor informativo.""",
    'raportti': """{o} käytiin läpi yhtiön edustajan kanssa {date}.
{o} perustuu [yhtiön antamiin tietoihin|kirjanpitoaineistoon|pistokokeisiin].
{o} esitetään tarkemmin liitteessä {n}.
{o} ei antanut aihetta [lisätoimiin|huomautukseen|lisäkysymyksiin].
{o} täsmäytettiin {mois}.
{o} on dokumentoitu [riittävästi|sähköisesti|suomeksi ja englanniksi].
{o} oli tarkastushetkellä [ajan tasalla|kesken|johdon käsiteltävänä].
{o} on pysynyt ennallaan edellisestä vuodesta.
Pyysimme selvitystä siitä, miten {o} hoidetaan.
{o} käsitellään hallituksen seuraavassa kokouksessa.
Otokseen kuului {n} tapahtumaa, ja {o} vastasi niitä.
{o} poikkesi budjetista {montant}.""",
}
FINS = {
    'contrat': ", dans l'esprit du présent acte|, sauf convention différente|, sans autre formalité|, par tout moyen laissant une trace écrite|, à titre indicatif",
    'conclusions': ", quoi qu'on en dise|, comme le montre la cote {n}|, et cela suffit|, ce que {nom} n'ignore pas",
    'expertise': ", sous réserve de pièces nouvelles|, cote {n}|, à titre de simple information|, selon {nom}",
    'chantier': ", vu sur place|, équipe de {n} personnes|, suite au prochain compte rendu",
    'sentence': ", ainsi qu'il est rappelé au paragraphe {n}|, sans que cela préjuge du fond|, chaque partie ayant été entendue",
    'banque': ", agent {n}|, à classer|, pour suivi",
    'contract_en': ", as the case may be|, subject to Schedule {n}|, in good faith|, without further formality",
    'lieferung': ", sofern nichts anderes vereinbart ist|, siehe Blatt {n}|, wie besprochen",
    'agencia': ", salvo acuerdo distinto|, según el documento {n}|, sin más trámite",
    'raportti': ", kuten edellisenä vuonna|, liite {n}|, ellei toisin mainita",
}

# Thème -> (intertitres, objets au singulier, phrases propres au thème)
THEMES = {
    # ---- DOS-P01, cession de titres
    'titres_prix': ("Titres cédés|Prix|Origine de propriété|Déclarations de capacité",
                    "le registre des mouvements|l'ordre de mouvement|la répartition entre les vendeurs|le compte de règlement|le pouvoir du signataire|le bulletin d'adhésion|l'attestation bancaire|le certificat d'inscription|le tableau de détention|la renonciation à la préemption|l'état des nantissements|le droit d'enregistrement|le formulaire fiscal",
                    """Les actions sont transférées libres de toute sûreté.
Les vendeurs déclarent agir [chacun pour sa part|avec le consentement de leur conjoint].
Les droits d'enregistrement sont réglés [dans le mois|par télédéclaration].
Une copie du registre est remise au conseil de l'acheteur.
Les titres ont été reçus par donation ou souscrits à la création."""),
    'periode': ("Conditions|Gestion courante|Accès aux informations|Réalisation",
                "la salle de documents|la liste des autorisations|l'agrément du bailleur|l'inventaire de clôture|la lettre aux salariés|le calendrier de signature|la réunion d'information|le projet de communiqué|la démission des mandataires|la carte bancaire du dirigeant|le pouvoir en banque|le contrat du directeur commercial|la remise des codes d'accès",
                """Les vendeurs gèrent la société en bon père de famille.
L'acheteur peut visiter les ateliers [sur rendez-vous|un jour par semaine].
Les salariés sont informés [par voie d'affichage|lors d'une réunion en {mois}].
Les démissions des mandataires sont remises le jour de la signature définitive."""),
    'post_cession': ("Engagements des vendeurs|Transition|Confidentialité|Notifications",
                     "la présentation aux clients|la restitution du véhicule|l'usage du nom de famille|la remise des archives|le discours aux équipes|la clause de discrétion|l'adresse de correspondance|la passation des dossiers|le bureau du premier étage|la ligne téléphonique|l'accès au système d'information|le carnet d'adresses|la photographie du fondateur",
                     """Les vendeurs présentent les nouveaux dirigeants aux principaux clients.
Les archives restent consultables [pendant dix ans|sur simple demande].
Le portrait du fondateur [reste dans le hall|est rendu à la famille].
Les notifications sont faites aux adresses données en tête d'acte."""),
    'declarations': ("Déclarations des garants|Actifs|Contrats|Personnel",
                     "le titre de propriété du terrain|la liste des véhicules|le contrat de maintenance|le règlement intérieur|le parc de machines|la licence de bureautique|le livre des assemblées|l'état des inscriptions|le registre du personnel|le certificat de conformité|la déclaration de résultat|le contrat d'énergie|l'accord de participation",
                     """La société a été régulièrement constituée et immatriculée.
Les biens figurant au bilan [appartiennent à la société|sont en état normal d'usage].
Les machines ont été entretenues selon les notices.
Les déclarations sont faites à la date de signature et réputées répétées à la date de réalisation."""),
    'mise_en_jeu': ("Réclamations|Calcul|Conduite des procédures|Paiement",
                    "le décompte détaillé|l'accusé de réception|la pièce justificative|l'avis du commissaire aux comptes|la répartition entre garants|la correspondance avec l'administration|le choix du conseil|le calendrier de règlement|le reçu définitif|la réunion de concertation|le tableau de suivi|la demande d'explication|l'intérêt moratoire",
                    """Les garants sont tenus solidairement entre eux.
Les règlements se font par virement sur le compte de l'acquéreur.
Un tableau des dossiers ouverts est tenu à jour [chaque trimestre|par le conseil de l'acquéreur].
Les échanges avec l'administration sont transmis en copie."""),
    'audit_compta': ("Produits|Charges|Bilan|Trésorerie",
                     "le poste fournisseurs|la balance âgée|le rapprochement bancaire|l'amortissement du pont roulant|la provision pour congés|la note de crédit|la facture de sous-traitance|la remise de fin d'année|le journal des ventes|l'écart de caisse|la marge par famille|le contrat de location longue durée|l'effet escompté",
                     """Les ventes progressent [légèrement|au second semestre] sans rupture notable.
Les délais de règlement des clients sont en moyenne de {n} jours.
Aucun chèque impayé n'a été relevé sur l'exercice.
La comptabilité est tenue [en interne|avec l'aide d'un cabinet local]."""),
    'audit_social': ("Effectif|Rémunérations|Relations collectives|Organisation",
                     "la grille de classification|le contrat d'apprentissage|la prime de vacances|le compte épargne-temps|l'accord d'entreprise|la visite médicale|la mutuelle d'entreprise|le plan de formation|le document unique|l'entretien professionnel|la mise à disposition|le ticket-restaurant|le tableau des absences",
                     """L'effectif compte soixante-trois personnes, dont {n} à temps partiel.
Le comité social et économique se réunit [tous les deux mois|dans la salle de pause].
L'ancienneté moyenne dépasse douze ans.
Le climat social est décrit comme [bon|calme] par les personnes rencontrées."""),
    'audit_tech': ("Site industriel|Produits|Informatique|Autorisations",
                   "le banc d'étalonnage|la cellule de charge|la station de peinture|le compresseur|le serveur de fichiers|la nomenclature des pièces|la gamme de balances de comptoir|le plan de sauvegarde|le certificat d'étalonnage|la notice d'emploi|le stock de poids|la cabine de sablage|la déclaration en préfecture",
                   """Le site couvre un peu plus d'un hectare et comporte trois bâtiments.
Le banc d'étalonnage est vérifié [chaque année|par un organisme agréé].
Les équipes de développement comptent {n} personnes.
Les plans des machines sont [numérisés|classés par année]."""),
    'debat_cession': ("Sur les faits|Sur les griefs|Sur la bonne foi|Sur les demandes",
                      "la visite des ateliers|l'échange de mars|le rôle du banquier conseil|la salle de documents|la version du bilan|la lettre d'intention|la réunion du closing|le mandat de l'intermédiaire|la note de synthèse|l'attitude de la nouvelle direction|le départ du directeur commercial|la baisse des commandes|le ton des courriers",
                      """Les vendeurs ont dirigé l'entreprise pendant trente et un ans.
La nouvelle direction a changé [le logo|l'organisation des équipes|les horaires] dès {mois}.
Le procès n'a été engagé qu'après l'échec de discussions amicales.
Chacun a été assisté d'un conseil tout au long des pourparlers."""),
    'calcul_prix': ("Méthode|Retraitements|Comptes examinés|Réponses aux observations",
                    "la prime exceptionnelle|le loyer intragroupe|la provision pour litige|le changement de logiciel comptable|l'écriture de décembre|la reclassification|la refacturation de personnel|le coût de transport|l'honoraire d'avocat|la dotation aux amortissements|le compte de régularisation|la subvention d'apprentissage|la ristourne accordée",
                    """Les deux exercices ont été examinés selon les mêmes règles.
Les parties ont remis {n} classeurs.
Le grand livre de {mois} a été rapproché des factures.
Les observations tardives sont jointes sans commentaire."""),
    'talous_fi': ("Tuloslaskelma|Tase|Verotus|Rahoitus",
                  "myyntisaamisten erittely|pankkitilien täsmäytys|poistosuunnitelma|ostolaskujen kierto|palkkakirjanpito|leasingsopimus|kassavirtalaskelma|tilinpäätöksen aikataulu|matkalaskujen käsittely|kiinteistövero|koneiden käyttöomaisuusluettelo|jaksotusten laskenta",
                  """Tilikausi päättyi 31. maaliskuuta.
Yhtiön liikevaihto kasvoi hieman edellisestä vuodesta.
Palkat maksetaan kuukauden viimeisenä arkipäivänä.
Kirjanpito hoidetaan [yhtiön omassa toimistossa|tilitoimiston avulla]."""),
    'hallinto_fi': ("Hallinto|Henkilöstö|Sisäinen valvonta|Tietojärjestelmät",
                    "hallituksen pöytäkirja|allekirjoitusoikeus|kulunvalvonta|varmuuskopiointi|työsopimusten arkisto|sisäinen ohje|osakasluettelo|vuosikellon noudattaminen|avainten luettelo|työterveyshuolto|käyttöoikeuksien tarkistus|vastuunjako",
                    """Hallitus kokoontui {n} kertaa.
Yhtiöllä on toimipaikka Vaskiharjulan kunnassa.
Henkilöstön määrä pysyi ennallaan.
Pöytäkirjat on numeroitu ja allekirjoitettu."""),
    # ---- DOS-P02, marché de travaux
    'marche_admin': ("Documents|Intervenants|Correspondance|Tenue du site",
                     "le panneau de chantier|la base de vie|le compte rendu hebdomadaire|la clôture provisoire|le plan d'installation|le branchement d'eau|l'autorisation de voirie|le registre de sécurité|la carte professionnelle|la réunion de coordination|le nettoyage du site|le stationnement des engins|la benne à gravats",
                     """L'entreprise tient le site propre et fermé.
Les réunions ont lieu chaque {jour} à {heure}.
Le maître de l'ouvrage est représenté par son directeur technique.
Les plans d'exécution sont soumis au visa de l'architecte.
Les ouvriers portent un badge à leur nom."""),
    'marche_delai': ("Planning|Avancement|Coordination|Intempéries",
                     "le planning détaillé|la phase de terrassement|le chemin critique|la tâche suivante|le jalon intermédiaire|la réunion de recalage|la livraison des charpentes|la semaine de congés|la remise des plans|le délai de séchage|la rotation des équipes|le créneau de grutage|la note d'organisation",
                     """Le planning est mis à jour [tous les quinze jours|après chaque phase].
Les congés d'été sont annoncés un mois à l'avance.
Les équipes travaillent du lundi au vendredi.
Le terrassement précède la pose des longrines."""),
    'marche_paiement': ("Situations|Comptes|Variations|Justificatifs",
                        "la situation mensuelle|le métré contradictoire|la facture d'acompte|le bordereau de prix|la taxe applicable|le compte prorata|le visa de l'architecte|le sous-détail|l'attestation fiscale|le relevé des quantités|la demande de règlement|le décompte provisoire|l'arrondi",
                        """Les situations sont envoyées en deux exemplaires.
Le compte prorata est tenu par l'entreprise principale.
Les attestations sociales sont renouvelées tous les six mois.
Les métrés sont établis en présence de l'architecte."""),
    'marche_reception': ("Opérations préalables|Visites|Garanties|Dossier des ouvrages",
                         "la visite préalable|le dossier des ouvrages exécutés|la remise des clés|l'essai de mise en route|la notice d'entretien|la liste des finitions|la convocation|le procès-verbal|la photographie datée|le repli du chantier|le relevé des compteurs|la formation du personnel|le plan de récolement",
                         """Les notices sont remises en français.
La visite se fait en présence de l'architecte et du chef de chantier.
Le dossier des ouvrages est fourni [sur papier et sur clé|en trois exemplaires].
Les clés sont comptées et inscrites sur un bordereau."""),
    'descr_gros': ("Fondations|Structure|Couverture|Façades",
                   "la longrine préfabriquée|le béton de propreté|le poteau d'angle|la poutre lamellée|le joint de dilatation|la panne faîtière|le bardage en mélèze|le chaînage|la semelle filante|l'acrotère|le contreventement|la bande de rive|le coffrage",
                   """Le béton est livré par un centre situé à moins de trente kilomètres.
Le bardage est posé [à claire-voie|sur tasseaux].
Les aciers sont stockés à l'abri de la pluie.
Les réservations sont faites avant le coulage."""),
    'descr_finitions': ("Cloisons|Menuiseries|Réseaux|Équipements",
                        "la porte sectionnelle|la cloison du laboratoire|le chemin de câbles|la bouche de lavage|le plafond suspendu|la vanne d'arrêt|le garde-corps|l'éclairage de secours|la trappe de visite|le châssis fixe|la gaine technique|le carrelage des vestiaires|la peinture intérieure",
                        """Les coloris sont choisis sur échantillons.
Les menuiseries sont en aluminium laqué.
Les réseaux sont repérés par des étiquettes.
Les portes du laboratoire s'ouvrent vers l'extérieur."""),
    'chantier_vie': ("Présents|Sécurité|Approvisionnements|Divers",
                     "le bungalow|la grue mobile|l'échafaudage|le casque des visiteurs|la livraison de parpaings|le groupe électrogène|la signalisation|le portail|la benne|le compteur provisoire|la trousse de secours|le vestiaire|la clé du dépôt",
                     """Présents : le chef de chantier, l'architecte, {nom}.
Prochaine réunion {jour} à {heure}.
Effectif du jour : {n} compagnons.
Temps [sec|couvert|frais le matin]."""),
    'chantier_tech': ("Gros oeuvre|Second oeuvre|Réseaux|Contrôles",
                      "le ferraillage|la coulée du plot {n}|la pose des huisseries|le tirage des câbles|la mise à niveau|le coffrage de l'escalier|le percement du voile|la chape du laboratoire|la descente d'eaux pluviales|le calage de la charpente|le doublage|le réglage des portes|l'enduit de façade",
                      """Béton du plot {n} : fiche de livraison classée.
Coupure de courant de {heure} à midi.
Les plans d'exécution du lot {n} sont visés.
Reprise de peinture demandée dans le couloir."""),
    'desordres': ("Constatations|Mesures|Origines possibles|Observations",
                  "le bardage du pignon|la porte du quai|le joint de façade|la trace de coulure|le faïençage de l'enduit|le seuil du laboratoire|la grille d'évacuation|la bavette|l'appui de fenêtre|la peinture du couloir|la gouttière|le bruit du ventilateur|la rayure du vitrage",
                  """Les mesures ont été faites avec un appareil étalonné.
Le temps était sec le jour de la visite.
Les photographies sont classées par local.
Les parties ont désigné chacune un technicien."""),
    'chiffrage': ("Reprises|Devis examinés|Durées|Synthèse",
                  "la dépose du carrelage|la location de nacelle|la protection des cuves|la main-d'oeuvre|le transport des gravats|la peinture de finition|l'installation de chantier|la fourniture de quincaillerie|l'étude d'exécution|le nettoyage final|le remplacement d'une porte|le réglage des volets|la surveillance des travaux",
                  """Les devis ont été ramenés à une date commune.
Trois entreprises ont été consultées.
Les prix s'entendent hors taxes.
Les quantités ont été vérifiées sur plan."""),
    'debat_chantier': ("Rappel des faits|Discussion|Sur les comptes|Sur les demandes",
                       "le rôle de l'architecte|la réunion de {mois}|la visite de l'expert|le choix des matériaux|l'organisation du site|le courrier de relance|la note de calcul|le climat du chantier|la tenue des comptes|l'intervention du bureau de contrôle|la photographie produite|la modification des plans|le silence de la coopérative",
                       """La société VALCOUDRAY construit des bâtiments agricoles depuis 1987.
Le chantier a mobilisé jusqu'à {n} compagnons.
La coopérative a suivi les travaux semaine après semaine.
Les échanges sont restés courtois jusqu'en {mois}."""),
    'lieferung_de': ("Lieferumfang|Preise|Versand|Unterlagen",
                     "die Auftragsbestätigung|der Packzettel|die Zeichnung des Rührwerks|das Typenschild|die Transportsicherung|der Ablaufstutzen|die Verpackung|der Ansprechpartner|die Ersatzteilliste|das Prüfzeugnis|der Lieferschein|die Preisliste",
                     """Die Preise verstehen sich ohne Umsatzsteuer.
Die Lieferung erfolgt mit dem Lastwagen.
Alle Unterlagen werden in deutscher und französischer Sprache übergeben.
Teillieferungen sind [zulässig|vorher anzukündigen]."""),
    'montage_de': ("Aufstellung|Anschlüsse|Betrieb|Sicherheit",
                   "der Aufstellort|die Hebevorrichtung|der Wasseranschluss|das Mannloch|die Leiter|der Montageplan|die Standfläche|das Kühlaggregat|der Schaltschrank|die Dichtung|das Thermometer|der Montageleiter",
                   """Der Besteller stellt Strom und Wasser bereit.
Die Monteure arbeiten von Montag bis Freitag.
Die Zufahrt muss für Lastwagen frei sein.
Vor der Übergabe findet ein Probelauf statt."""),
    # ---- DOS-P03, distribution internationale
    'distrib_en': ("Appointment|Commercial policy|Term|General provisions",
                   "the product list|the yearly business plan|the trade fair calendar|the sales forecast|the showroom display|the sales report|the contact list|the promotional budget|the sample set|the colour chart|the use of photographs|the reporting format|the quarterly call",
                   """The Distributor sends a sales report [every quarter|by the tenth of the month].
Samples are supplied free of charge up to {n} sets a year.
The parties meet at least once a year at the glassworks.
Marketing material is prepared in English by the Distributor.
The Distributor acts in its own name and for its own account."""),
    'logist_en': ("Orders|Packing|Carriage|Invoicing",
                  "the order form|the loading slot|the pallet label|the packing list|the customs file|the delivery window|the storage rack|the insurance certificate|the freight quotation|the stacking height|the bar code|the export carton|the booking reference",
                  """Orders are confirmed within {n} working days.
Pallets are wrapped and labelled on four sides.
The glassworks is closed for two weeks in August.
Invoices are issued on the day of dispatch."""),
    'retours_en': ("Inspection|Records|Handling|Customer service",
                   "the inspection bench|the photograph|the reference sample|the return form|the quarantine area|the colour tolerance|the bubble chart|the rim test|the customer letter|the sorting table|the weekly summary|the replacement piece|the inspection lamp",
                   """Staff wear gloves when handling uncut pieces.
Small bubbles are part of hand-blown glass.
Returned cartons are stored apart from new stock.
A reference sample is kept for each model."""),
    'agencia_es': ("Objeto|Obligaciones del agente|Duración|Disposiciones generales",
                   "la lista de clientes|el catálogo de invierno|el informe trimestral|la tarjeta de visita|la zona asignada|la reunión anual|el muestrario|la feria de otoño|el plan de visitas|la dirección comercial|el seguro del vehículo|la correspondencia",
                   """El agente organiza libremente su tiempo de trabajo.
El agente visita a cada cliente al menos {n} veces al año.
Las muestras se devuelven en buen estado.
El contrato se firma en dos ejemplares."""),
    'ventas_es': ("Pedidos|Cobros|Liquidaciones|Información",
                  "el pedido mínimo|la hoja de liquidación|la factura emitida|la tarifa de primavera|el plazo de entrega|la reclamación del cliente|el extracto mensual|el medio de pago|la nota de abono|el almacén del agente|la previsión de ventas|la confirmación escrita",
                  """La empresa confirma los pedidos por correo electrónico.
La liquidación se envía [antes del día {n}|al cierre del trimestre].
Los precios de catálogo no incluyen impuestos.
El agente transmite los pedidos el mismo día."""),
    'export_vente': ("Commandes|Prix|Factures|Informations techniques",
                     "le bon de commande|le tarif en vigueur|la confirmation écrite|la fiche produit|la facture proforma|le conditionnement par six|la remise de quantité|le certificat d'origine|le délai de fabrication|la teinte spéciale|l'échantillon|la commande d'essai|le catalogue général",
                     """Les commandes sont confirmées sous {n} jours.
Les teintes peuvent varier légèrement d'une coulée à l'autre.
Le catalogue n'engage pas la verrerie sur les quantités disponibles.
Les commandes d'essai sont acceptées à partir d'un carton."""),
    'export_transport': ("Emballage|Expédition|Réclamations|Droit applicable",
                         "le carton alvéolé|la lettre de voiture|le lieu de chargement|le plan de palettisation|l'avis d'expédition|la housse plastique|le transitaire|la déclaration en douane|le créneau de chargement|l'étiquette de fragilité|le bon de livraison|la palette|le film de protection",
                         """Les départs ont lieu le {jour}.
Le transitaire est choisi par l'acheteur.
Les emballages portent une étiquette de fragilité.
La verrerie ferme quinze jours en août."""),
    'debat_arbitrage': ("Les relations des parties|Les griefs|Le dommage|Les demandes",
                        "le salon de printemps|la réunion de Thornbeckley|la campagne de Noël|le lancement de la gamme ambrée|le courriel du directeur export|la visite de la verrerie|la stratégie de prix|la présentation en magasin|le plan de vente|le changement d'interlocuteur|la rumeur du marché|la brochure en couleurs|l'effort de promotion",
                        """Les parties se sont connues sur un salon professionnel.
Le distributeur a ouvert {n} points de vente dans des grands magasins.
Les relations étaient cordiales jusqu'en {mois}.
Les documents en anglais sont accompagnés d'une traduction libre."""),
    'procedure_arb': ("Rappel de la procédure|Organisation|Preuves|Position des parties",
                      "l'ordre du jour|la transcription|la liste des témoins|le calendrier des écritures|la langue de l'instance|le secrétaire administratif|la communication électronique|la salle d'audience|l'acte de mission|la demande de report|la numérotation des pièces|l'interprète|la note en délibéré",
                      """L'audience s'est tenue par visioconférence.
Les parties ont déposé {n} pièces chacune.
La langue de l'instance est le français, les pièces anglaises n'étant pas traduites.
Le tribunal remercie les conseils de leur concision."""),
    # ---- DOS-P04, prêt et cautionnement
    'pret_fonds': ("Objet du financement|Mise à disposition|Remboursement|Coût",
                   "le compte à débiter|l'ordre de versement|la facture du fournisseur|le tableau prévisionnel|la commission de dossier|la date de valeur|le mandat de prélèvement|la notice d'information|le relevé annuel|l'attestation d'emploi des fonds|le justificatif d'identité|l'extrait d'immatriculation|la signature électronique",
                   """Les fonds sont versés [sur présentation des factures|en une ou plusieurs fois].
Les prélèvements sont effectués le cinq du mois.
Un exemplaire du tableau est remis à l'emprunteur.
Les mots emprunteur et client désignent la même personne."""),
    'pret_vie': ("Obligations de l'emprunteur|Sûretés|Informations|Dispositions diverses",
                 "le bilan certifié|l'entretien du matériel|la visite annuelle|le changement de gérant|l'état d'endettement|l'inscription au greffe|l'attestation du comptable|le lieu d'exploitation|la modification des statuts|le bordereau d'inscription|le registre des bénéficiaires|la correspondance bancaire|l'archivage électronique",
                 """L'emprunteur entretient le matériel financé.
Tout changement d'adresse est signalé à l'agence.
Les frais d'inscription sont avancés par la banque.
Le contrat est rédigé en trois exemplaires."""),
    'compte_usage': ("Ouverture|Opérations|Relevés|Procurations",
                     "le relevé mensuel|le code d'accès|la procuration|le spécimen de signature|la remise de chèques|le virement permanent|l'espace en ligne|la date d'opération|le livret d'accueil|la carte de dépôt|le changement de coordonnées|l'arrêté trimestriel|le bordereau de versement",
                     """Le relevé est mis à disposition dans l'espace en ligne.
Une procuration peut être retirée à tout moment.
Les remises de chèques sont créditées sous réserve d'encaissement.
Les horaires de l'agence sont affichés à l'entrée."""),
    'compte_moyens': ("Cartes|Virements|Tarification|Réclamations",
                      "la carte d'entreprise|le plafond de retrait|le terminal de paiement|la commission de mouvement|le service des réclamations|la brochure tarifaire|le virement instantané|l'opposition|la lettre de relance|le médiateur|le code confidentiel|l'alerte par message|le paiement sans contact",
                      """La brochure tarifaire est disponible en agence.
Le service des réclamations répond sous {n} jours.
Le code confidentiel ne doit être communiqué à personne.
Les virements hors d'Europe sont traités au siège."""),
    'debat_caution': ("Faits|Sur l'engagement|Sur les obligations de la banque|Sur les sommes",
                      "la signature de l'acte|le rendez-vous d'agence|la lecture du contrat|la fiche remplie en agence|le rôle du conseiller|la baisse du marché de l'imprimerie|la réunion avec le comptable|le relevé produit|la lettre du gérant|le report d'échéances|la date de l'assignation|l'écriture manuscrite|le parcours du gérant",
                      """L'imprimerie travaillait surtout pour des éditeurs régionaux.
Le gérant a rencontré son conseiller {n} fois en deux ans.
Le papier a augmenté [plusieurs fois|fortement] en {mois}.
Les pièces ont été communiquées en temps utile."""),
    'dossier_interne': ("Demande|Analyse|Avis|Suivi",
                        "la fiche client|la cotation interne|le compte de résultat|le carnet de commandes|la visite d'entreprise|le délégataire|le bordereau d'envoi|le plan de financement|la note de secteur|le compte rendu d'entretien|la liasse fiscale|le devis de la presse|l'extrait de registre",
                        """Entreprise connue de l'agence depuis 2004.
Le secteur est jugé [mature|concurrentiel].
Le client souhaite une réponse rapide.
Le dossier est suivi par l'agence de Rochemurette."""),
    'situation_gerant': ("Renseignements|Famille|Biens|Revenus",
                         "l'avis d'imposition|le livret de famille|la carte grise|la quittance d'électricité|l'épargne salariale|le bail du garage|le relevé de points|la taxe d'habitation|la copie du passeport|l'adresse personnelle|le contrat de mariage|la photocopie de l'acte|l'attestation de notaire",
                         """Marié, deux enfants majeurs.
Client à titre personnel depuis {n} ans.
Justificatif de domicile daté de {mois}.
Le gérant préfère être joint le soir."""),
    'liquidation': ("Ouverture|Créanciers|Salariés|Opérations",
                    "l'inventaire du commissaire de justice|la lettre aux créanciers|le bordereau de déclaration|la remise des livres|le contrat de crédit-bail|la restitution d'un copieur|le relevé des salaires|la vérification des créances|le compte de la procédure|l'ordonnance du juge|la publicité légale|le local d'archives|le site internet",
                    """Les livres comptables ont été remis sans difficulté.
Les salariés ont été reçus individuellement.
Le liquidateur a tenu {n} rendez-vous.
Les archives sont conservées dans un garde-meuble."""),
    'actifs': ("Matériel|Stocks|Encaissements|Répartition",
               "le massicot|la plieuse|le stock d'encre|le véhicule utilitaire|la palette de papier couché|le mobilier de bureau|la créance sur un éditeur|le dépôt de garantie|la licence de mise en page|le chariot élévateur|la relieuse|la vitrine d'exposition|le lot de plaques",
               """Les biens ont été exposés pendant deux jours.
Les lots sans acquéreur ont été [donnés|détruits].
Les sommes encaissées sont déposées sur un compte spécial.
Le commissaire de justice a dressé une liste par local."""),
}

# Tableaux de remplissage : (titre, en-têtes, libellés, colonnes). Une colonne : ('eur', bas, haut), ('n', bas, haut), ('pct', bas, haut), ('mot', 'a|b').
TABLES = {
    'audit_compta': [
        ('Ventes par famille', 'Famille | Ventes en euros | Marge', "Balances de comptoir|Crochets peseurs|Trémies|Plateaux inox|Afficheurs|Pèse-colis|Pièces de rechange|Vérifications périodiques|Location|Doseuses", [('eur', 14000, 920000), ('pct', 9, 48)]),
        ('Principaux fournisseurs', 'Fournisseur | Achats en euros | Délai en jours', "Capteurs|Tôlerie|Visserie|Cartes électroniques|Peinture|Emballages|Transport|Énergie|Intérim|Outillage", [('eur', 4000, 310000), ('n', 15, 60)])],
    'calcul_prix': [
        ('Retraitements examinés sans effet', 'Nature | Montant | Position', "Cadeaux de fin d'année|Frais de salon|Abonnements|Dons|Frais de réception|Petites fournitures|Locations ponctuelles|Affranchissement|Documentation|Cotisations professionnelles", [('eur', 300, 9800), ('mot', 'maintenu|sans incidence|non significatif')])],
    'chiffrage': [
        ('Petites reprises', 'Poste | Prix hors taxes | Durée', "Porte du vestiaire|Plinthes|Joints de vitrage|Peinture du bureau|Garde-corps|Grille de ventilation|Seuil du laboratoire|Faux plafond|Éclairage du couloir|Serrurerie|Habillage de poteau", [('eur', 180, 7900), ('mot', '1 jour|2 jours|3 jours|demi-journée')])],
    'dossier_interne': [
        ('Ratios de la clientèle comparable', 'Entreprise témoin | Chiffre en milliers | Cotation', "Témoin 1|Témoin 2|Témoin 3|Témoin 4|Témoin 5|Témoin 6|Témoin 7|Témoin 8|Témoin 9", [('n', 310, 4900), ('mot', 'B|C1|C2|D|B2')]),
        ('Pièces demandées', 'Pièce | Date | État', "Bilan|Liasse|Statuts|Extrait|Pièce d'identité|Devis|Prévisionnel|Plan des locaux|Attestation comptable", [('n', 2015, 2018), ('mot', 'reçue|à relancer|en double|périmée')])],
    'actifs': [
        ('Lots divers', 'Lot | Mise à prix | Résultat', "Étagères|Bureaux|Ordinateurs|Encres|Papier couché|Papier recyclé|Outillage|Chaises|Transpalette|Lampes|Cartons|Plaques", [('eur', 10, 900), ('mot', 'vendu|retiré|sans enchère|vendu avec un autre lot')])],
    'liquidation': [
        ('Créances de faible montant', 'Créancier | Somme déclarée | Décision', "Fournisseur d'eau|Coursier|Papetier|Téléphonie|Entretien des locaux|Imprimeur confrère|Garage|Traiteur|Abonnement de presse|Fleuriste", [('eur', 45, 2900), ('mot', 'admise|contestée|admise en partie|retirée')])],
}

# ------------------------------------------------------------------------------------------------ les longs documents
# plan : (page de début, titre, thèmes) ; faits : page -> blocs écrits à la main (réponses et faits voisins trompeurs) ; un bloc est un paragraphe ou une
# liste de lignes (tableau, ou clause précédée de son numéro quand une autre pièce y renvoie).
DESCRIPTIF = {
    'pages': 36, 'registre': 'contrat', 'noms': ["l'architecte"], 'jumeau': 'descriptif',
    'plan': [(2, 'LOT 1 - ENVELOPPE', ['descr_gros']), (13, 'LOT 2 - SOLS', ['descr_gros', 'descr_finitions']), (22, 'LOT 3 - LOCAUX DE VINIFICATION', ['descr_finitions']), (31, 'LOT 4 - FINITIONS', ['descr_finitions', 'marche_admin'])]}
DESCRIPTIF_COMMUN = {5: ["La charpente est en bois lamellé, avec une portée libre de vingt-quatre mètres."],
                     15: ["Les caniveaux sont en acier inoxydable, à fente centrale."],
                     24: ["Une rampe d'eau chaude dessert chaque rangée de cuves."],
                     33: ["Les vestiaires comptent dix-huit casiers et deux douches."]}
CONDITIONS = {
    'pages': 38, 'registre': 'contrat', 'noms': ["l'agence"], 'jumeau': 'conditions',
    'plan': [(2, 'I. OUVERTURE ET FONCTIONNEMENT', ['compte_usage']), (13, 'II. MOYENS DE PAIEMENT', ['compte_moyens', 'compte_usage']), (25, 'III. TARIFS ET RÉCLAMATIONS', ['compte_moyens']), (33, 'IV. CLÔTURE', ['compte_usage'])]}
CONDITIONS_COMMUN = {5: ["Le compte est réservé aux opérations de l'activité professionnelle du client."],
                     16: ["Un virement reçu avant quinze heures est exécuté le jour même."],
                     27: ["Les tarifs sont modifiés moyennant un avis donné deux mois à l'avance."],
                     35: ["Le client peut fermer son compte à tout moment et sans frais."]}
LONGS = [
    # ================================ DOS-P01
    {'dossier': 'DOS-P01', 'chemin': "Acte/Contrat de cession d'actions du 22 septembre 2022.pdf", 'date': '2022-09-22', 'pages': 72, 'registre': 'contrat', 'noms': ["l'acheteur"],
     'entete': ["CONTRAT DE CESSION D'ACTIONS", 'Entre M. Théophraste GRANDVERNEIX et Mme Radegonde GRANDVERNEIX, vendeurs', 'et la SAS FINANCIÈRE MIRECOURBE, représentée par Mme Hermance COLVARIN, acheteur', 'portant sur la totalité du capital de la SAS PESAGES GRANDVERNEIX, à Malvaucourt'],
     'plan': [(2, 'TITRE I - TITRES CÉDÉS ET PRIX', ['titres_prix']), (13, 'TITRE II - CONDITIONS SUSPENSIVES', ['periode', 'titres_prix']), (23, 'TITRE III - PÉRIODE INTERMÉDIAIRE', ['periode']), (33, 'TITRE IV - RÉALISATION', ['periode', 'titres_prix']),
              (39, 'TITRE V - ENGAGEMENTS DES VENDEURS', ['post_cession']), (50, 'TITRE VI - COMPLÉMENT DE PRIX', ['titres_prix', 'post_cession']), (61, 'ANNEXES', ['declarations', 'post_cession'])],
     'faits': {5: ["Le prix de base des 4 000 actions est fixé à 6 150 000 euros, payable comptant au jour de la réalisation."],
               8: ["Une somme de 500 000 euros est prélevée sur ce prix et placée sous séquestre pendant dix-huit mois."],
               16: ["La vente ne produira effet que si la banque principale confirme par écrit le maintien de ses concours."],
               18: [["Article 2.12 - Date butoir", "Si toutes les conditions ne sont pas levées le 30 novembre 2022 au plus tard, chacun reprend sa liberté sans indemnité."]],
               26: ["Jusqu'au transfert, les vendeurs s'abstiennent de recruter un cadre ou de souscrire un emprunt sans l'accord préalable de l'acheteur."],
               29: ["L'acheteur désigne un observateur qui assiste aux réunions de direction sans prendre part aux décisions."],
               35: ["La réalisation se tient au siège de la société, dans les dix jours qui suivent la levée de la dernière condition."],
               41: [["Article 5.11 - Non-concurrence", "Pendant quatre ans, les vendeurs s'interdisent de fabriquer ou de vendre des balances en France et en Finlande."]],
               43: ["La détention de moins de 5 % du capital d'une société cotée n'est pas visée par cette interdiction."],
               45: ["M. GRANDVERNEIX épaule la nouvelle direction pendant neuf mois, deux jours par semaine, moyennant 4 800 euros par mois."],
               52: [["Article 6.11 - Seuil", "Un complément de 900 000 euros au plus est dû si le résultat d'exploitation moyen de 2023 et 2024 dépasse 780 000 euros."]],
               54: ["Pour ce calcul, les frais de siège refacturés par le groupe de l'acheteur sont neutralisés."],
               57: ["En cas de désaccord sur les comptes, un expert désigné par le président du tribunal de commerce arrête le chiffre, sans recours."],
               66: [['ANNEXE 4. Contrats importants', 'Cocontractant | Objet | Terme', 'Minoterie BARDECOURT | vérification des trémies | 31 décembre 2024', 'Transports VAUDREMOLLE | tournées des techniciens | sans terme']],
               69: ["ANNEXE 6. Le bail de l'atelier de Malvaucourt prend fin le 30 juin 2026 et ne comporte aucune option de renouvellement."]}},
    {'dossier': 'DOS-P01', 'chemin': "Acte/Convention de garantie d'actif et de passif.pdf", 'date': '2022-09-22', 'pages': 48, 'registre': 'contrat', 'noms': ["l'acquéreur"],
     'entete': ["CONVENTION DE GARANTIE D'ACTIF ET DE PASSIF", 'Garants : M. et Mme GRANDVERNEIX', 'Bénéficiaire : la SAS FINANCIÈRE MIRECOURBE', 'Annexée au contrat du 22 septembre 2022'],
     'plan': [(2, 'TITRE I - DÉCLARATIONS DES GARANTS', ['declarations']), (12, "TITRE II - ÉTENDUE DE L'INDEMNISATION", ['mise_en_jeu', 'declarations']), (18, 'TITRE III - MISE EN JEU', ['mise_en_jeu']), (26, 'TITRE IV - LIMITES', ['mise_en_jeu', 'declarations']),
              (37, 'TITRE V - SÛRETÉS', ['mise_en_jeu']), (43, 'ANNEXES', ['declarations'])],
     'faits': {4: ["Les garants déclarent que les comptes arrêtés au 31 mars 2022 donnent une image fidèle de la société et de sa filiale finlandaise."],
               7: ["Les garants déclarent n'avoir connaissance d'aucun contentieux avec le personnel, hormis ceux de l'annexe 3."],
               10: ["La connaissance qu'aurait eue l'acquéreur d'un fait avant la signature n'écarte pas la garantie."],
               13: ["Les garants indemnisent l'acquéreur, euro pour euro, de tout passif supplémentaire né d'un fait antérieur à la réalisation."],
               16: ["L'économie d'impôt procurée par la charge vient en déduction de la somme réclamée."],
               20: [["Article 3.11 - Délai", "Toute réclamation est notifiée aux garants par lettre recommandée dans les quarante jours ouvrés de la découverte du fait, à peine de déchéance."]],
               23: ["Les garants peuvent s'associer à la défense, à leurs frais et avec le conseil de leur choix."],
               27: ["Rien n'est dû tant que le cumul des réclamations n'atteint pas 60 000 euros ; ce seuil franchi, l'indemnisation part du premier euro."],
               29: [["Article 4.11 - Montant maximal", "L'engagement total des garants ne peut excéder 1 230 000 euros."]],
               31: ["Cette limite est écartée pour les impôts, les cotisations sociales et les atteintes à l'environnement."],
               34: ["La garantie prend fin le 31 décembre 2025, sauf en matière fiscale et sociale, où elle suit la prescription augmentée de trente jours."],
               39: ["Une garantie bancaire à première demande de 400 000 euros est remise le jour de la réalisation ; elle diminue de moitié au bout de douze mois."],
               45: [['ANNEXE 3. Contentieux déclarés', 'Personne | Objet | Risque', 'M. Sidoine VALTARIN | licenciement contesté | 38 000 euros', 'Ancien apprenti | rappel de primes | 2 100 euros']]}},
    {'dossier': 'DOS-P01', 'chemin': "Audit/Rapport d'audit d'acquisition Volcambre.pdf", 'date': '2022-06-24', 'pages': 94, 'registre': 'expertise', 'tableaux': 0.4, 'noms': ['Mme COLVARIN', 'le directeur financier', "le chef d'atelier"],
     'entete': ["RAPPORT D'AUDIT D'ACQUISITION", 'Cabinet VOLCAMBRE AUDIT', 'SAS PESAGES GRANDVERNEIX et sa filiale', "Destinataire : SAS FINANCIÈRE MIRECOURBE"],
     'plan': [(2, '1. ACTIVITÉ ET VENTES', ['audit_compta']), (17, '2. ACTIFS ET STOCKS', ['audit_compta', 'audit_tech']), (30, '3. PERSONNEL', ['audit_social']), (44, '4. SITE ET ENVIRONNEMENT', ['audit_tech']),
              (55, '5. FISCALITÉ', ['audit_compta']), (67, '6. PRODUITS ET INFORMATIQUE', ['audit_tech']), (84, '7. SYNTHÈSE', ['audit_compta', 'audit_social'])],
     'faits': {9: ["Le premier client, la minoterie BARDECOURT, représente 31 % des ventes."],
               21: ["Des pièces détachées valorisées 212 000 euros n'ont pas bougé depuis plus de trois ans et devraient être dépréciées."],
               33: ["Les heures de trajet des techniciens itinérants ne sont pas payées, ce qui expose la société à un rappel évalué à 145 000 euros."],
               38: ["Deux salariés de l'atelier de zingage ont été suivis pour une allergie cutanée."],
               47: ["Le sol de l'ancien atelier de zingage contient du chrome à des teneurs supérieures au seuil admis pour un usage industriel."],
               51: ["La cuve à fioul enterrée a été neutralisée en 2009, certificat à l'appui."],
               58: [['Crédits et réductions', "Nature | Montant | Observation", "Crédit d'impôt recherche 2020 | 118 400 euros | justification technique insuffisante", "Crédit d'impôt apprentissage 2020 | 3 200 euros | sans observation"]],
               70: ["Le logiciel des bornes de pesée a été écrit par un prestataire indépendant qui n'a jamais cédé ses droits."],
               76: ["Le nom commercial est utilisé depuis 1958 sans contestation connue."],
               81: ["Les balances de la série K ne disposent plus de certificat d'examen de type depuis janvier 2022."],
               88: ["Nous recommandons de subordonner l'opération à une étude complémentaire du terrain."]}},
    {'dossier': 'DOS-P01', 'chemin': 'Procédure/Conclusions des époux Grandverneix.pdf', 'date': '2025-02-18', 'pages': 44, 'registre': 'conclusions', 'noms': ["l'acquéreur", 'Mme COLVARIN', 'la holding'],
     'entete': ['TRIBUNAL DE COMMERCE DE MALVAUCOURT', 'CONCLUSIONS EN DÉFENSE', 'POUR M. et Mme GRANDVERNEIX, par Me Corentin LESTRANVEL', 'CONTRE la SAS FINANCIÈRE MIRECOURBE, par Me Domitille AUBRESSAC'],
     'plan': [(2, 'FAITS ET PROCÉDURE', ['debat_cession']), (12, 'I. LA DEMANDE EST TARDIVE', ['mise_en_jeu', 'debat_cession']), (20, 'II. LES PASSIFS INVOQUÉS', ['debat_cession', 'audit_social']), (29, 'III. LE COMPLÉMENT DE PRIX', ['debat_cession', 'calcul_prix']), (40, 'PAR CES MOTIFS', ['debat_cession'])],
     'faits': {6: ["L'acquéreur savait tout du sol de l'atelier de zingage, puisque ses propres auditeurs l'en avaient averti trois mois avant la signature."],
               14: ["La lettre du 5 février 2024 est parvenue cinquante-sept jours ouvrés après la proposition de rectification : le droit à indemnisation est donc perdu."],
               22: ["Le rappel de salaires réclamé par les techniciens concerne l'année 2023, postérieure à la vente."],
               31: ["L'objectif n'a été manqué en 2023 que par l'effet des 240 000 euros de frais de siège mis à la charge de la société."],
               36: ["Aucun acte de concurrence n'est établi, M. GRANDVERNEIX se bornant à dépanner d'anciens clients par amitié."],
               42: ["Les vendeurs réclament la libération immédiate des 500 000 euros consignés."]}},
    {'dossier': 'DOS-P01', 'chemin': 'Expertise/Rapport Osmonval sur le complément de prix.pdf', 'date': '2025-06-30', 'pages': 58, 'registre': 'expertise', 'tableaux': 0.4, 'noms': ['Me LESTRANVEL', 'Me AUBRESSAC', 'le directeur financier'],
     'entete': ['RAPPORT DE L\'EXPERT DÉSIGNÉ', 'Philiberte OSMONVAL, expert-comptable', 'Complément de prix, exercices 2023 et 2024', 'SAS PESAGES GRANDVERNEIX'],
     'plan': [(2, '1. MISSION', ['calcul_prix']), (11, '2. COMPTES DE 2023 ET 2024', ['calcul_prix']), (24, '3. RETRAITEMENTS', ['calcul_prix']), (42, '4. DISCUSSION', ['calcul_prix', 'debat_cession']), (52, '5. CONCLUSION', ['calcul_prix'])],
     'faits': {13: ["Avant tout retraitement, l'exercice 2023 fait ressortir un résultat d'exploitation de 502 300 euros."],
               19: ["Une fois corrigé, le résultat d'exploitation ressort à 742 300 euros en 2023 et à 861 900 euros en 2024."],
               27: ["Les frais de siège, soit 240 000 euros par an, ont été réintégrés."],
               36: ["La vente du tour numérique a dégagé un gain de 53 000 euros, que nous avons laissé hors du calcul."],
               46: ["Le départ de la minoterie BARDECOURT n'a pas eu d'effet sensible avant le printemps 2025."],
               55: ["Nos honoraires, 27 600 euros, sont avancés par moitié."]}},
    {'dossier': 'DOS-P01', 'chemin': 'Filiale finlandaise/Tilintarkastusraportti Punnuskoski Oy 2023.pdf', 'date': '2023-06-15', 'pages': 38, 'registre': 'raportti', 'langue': 'fi', 'noms': ['toimitusjohtaja'],
     'entete': ['TILINTARKASTUSRAPORTTI', 'Punnuskoski Oy, Vaskiharjula', 'Tilikausi 1.4.2022 - 31.3.2023', 'Yhtiön hallitukselle'],
     'plan': [(2, '1. TOIMEKSIANTO', ['hallinto_fi']), (9, '2. TASE', ['talous_fi']), (18, '3. HENKILÖSTÖ JA HALLINTO', ['hallinto_fi']), (25, '4. SOPIMUKSET', ['hallinto_fi', 'talous_fi']), (31, '5. VEROT', ['talous_fi'])],
     'faits': {6: ["Yhtiö on antanut 320 000 euron takauksen sisaryhtiönsä vuokravelasta, eikä sitä ole mainittu liitetiedoissa."],
               13: ["Varaston inventaario tehtiin ilman tilintarkastajan läsnäoloa."],
               20: ["Entisen toimitusjohtajan eläkelupauksesta puuttuu varaus, jonka määrä on arviolta 96 000 euroa."],
               27: ["Suurin asiakas on irtisanonut huoltosopimuksensa päättymään 31. elokuuta 2023."],
               34: ["Arvonlisävero kolmelta kuukaudelta, yhteensä 41 700 euroa, on jäänyt ilmoittamatta."]}},
    # ================================ DOS-P02
    {'dossier': 'DOS-P02', 'chemin': 'Marché/Marché de travaux du 6 avril 2021.pdf', 'date': '2021-04-06', 'pages': 66, 'registre': 'contrat', 'noms': ["l'architecte"],
     'entete': ['MARCHÉ DE TRAVAUX À PRIX GLOBAL ET FORFAITAIRE', "Maître de l'ouvrage : COOPÉRATIVE VINICOLE DE SERPOLENNE", 'Entreprise : SAS BÂTISSERIE VALCOUDRAY', "Construction d'un chai de 2 400 mètres carrés. Architecte : agence RICHEBRAQUE"],
     'plan': [(2, 'TITRE I - DOCUMENTS ET INTERVENANTS', ['marche_admin']), (9, 'TITRE II - PRIX', ['marche_paiement']), (21, 'TITRE III - DÉLAIS ET PÉNALITÉS', ['marche_delai']), (32, 'TITRE IV - PAIEMENTS', ['marche_paiement']),
              (41, 'TITRE V - SOUS-TRAITANCE', ['marche_admin', 'marche_delai']), (49, 'TITRE VI - RÉCEPTION', ['marche_reception']), (59, 'TITRE VII - DIFFÉRENDS', ['marche_admin'])],
     'faits': {4: ["Les documents du marché s'appliquent dans l'ordre suivant : acte signé, descriptif technique, plans, puis devis de l'entreprise."],
               10: ["Le prix global et forfaitaire s'élève à 3 284 000 euros hors taxes."],
               12: ["Aucun ouvrage ajouté n'est payé sans ordre de service signé par le maître de l'ouvrage."],
               14: ["Par exception, les mesures urgentes qu'exige la sécurité des personnes sont réglées sur justificatifs, même sans ordre préalable."],
               17: ["Le prix n'est révisé que si l'indice de la construction varie de plus de 6 % entre la signature et l'ouverture du chantier."],
               23: ["Les ouvrages sont achevés dans les quatorze mois de l'ordre de démarrer."],
               25: [["Article 3.11 - Pénalités", "Chaque jour calendaire de retard coûte à l'entreprise un millième du montant hors taxes du marché."]],
               27: [["Article 3.12 - Limite", "Le total des pénalités de retard ne dépasse pas 5 % du prix hors taxes."]],
               29: ["Les jours de vent ou de gel empêchant le levage ne prolongent le délai que s'ils sont inscrits au journal dans les quarante-huit heures."],
               34: ["Les situations mensuelles sont réglées à quarante-cinq jours après visa de l'architecte."],
               36: ["Une retenue de 5 % est opérée sur chaque paiement jusqu'à la levée des réserves."],
               38: ["L'entreprise peut la remplacer par la caution personnelle et solidaire d'un établissement financier."],
               44: ["L'entreprise présente chaque sous-traitant à l'agrément du maître de l'ouvrage avant son entrée sur le site."],
               51: ["La réception est prononcée contradictoirement, avec ou sans réserves, sur proposition de l'architecte."],
               52: ["La simple prise de possession des lieux ne vaut pas réception."],
               55: ["Les réserves sont levées dans les soixante jours ; à défaut, et quinze jours après mise en demeure, un tiers intervient aux frais de l'entreprise."],
               61: ["Avant tout procès, les parties saisissent un conciliateur choisi par la fédération des caves."],
               62: ["Cette étape n'est pas exigée pour demander une expertise ou une mesure urgente."]}},
    dict(DESCRIPTIF, dossier='DOS-P02', chemin='Marché/Descriptif technique indice B.pdf', date='2021-01-12', date_ref='2021-01-12',
         entete=['DESCRIPTIF TECHNIQUE', 'Indice B', 'Chai de Serpolenne', 'Agence RICHEBRAQUE'],
         faits={**DESCRIPTIF_COMMUN, 9: ["L'isolant des murs de la cuverie mesure 120 millimètres d'épaisseur."], 18: ["Le dallage descend de 1 % vers les caniveaux."],
                28: ["La résine du sol résiste aux acides du vin et supporte 3 tonnes par mètre carré."]}),
    dict(DESCRIPTIF, dossier='DOS-P02', chemin='Marché/Descriptif technique indice D.pdf', date='2021-03-26', date_ref='2021-01-12',
         entete=['DESCRIPTIF TECHNIQUE', "Indice D, annule et remplace l'indice B", 'Chai de Serpolenne', 'Agence RICHEBRAQUE'],
         faits={**DESCRIPTIF_COMMUN, 9: ["L'isolant des murs de la cuverie mesure 160 millimètres d'épaisseur."], 18: ["Le dallage descend de 1,5 % vers les caniveaux."],
                28: ["La résine du sol résiste aux acides du vin et supporte 5 tonnes par mètre carré."]}),
    {'dossier': 'DOS-P02', 'chemin': 'Chantier/Comptes rendus de chantier 1 à 58.pdf', 'date': '2022-11-14', 'pages': 104, 'registre': 'chantier', 'forme': 'scan', 'noms': ['Mme RICHEBRAQUE', 'le chef de chantier', 'le coordonnateur', 'le directeur technique'],
     'entete': ['COMPTES RENDUS DE CHANTIER', 'Numéros 1 à 58, reliés', 'Chai de Serpolenne', 'Agence RICHEBRAQUE'],
     'plan': [(2, 'ANNÉE 2021, PRINTEMPS ET ÉTÉ', ['chantier_vie', 'chantier_tech']), (24, 'ANNÉE 2021, AUTOMNE', ['chantier_tech', 'chantier_vie']), (43, 'ANNÉE 2022, HIVER', ['chantier_vie', 'chantier_tech']), (64, 'ANNÉE 2022, PRINTEMPS', ['chantier_tech']), (82, 'ANNÉE 2022, ÉTÉ ET AUTOMNE', ['chantier_vie', 'chantier_tech'])],
     'faits': {12: ["Terrassement arrêté deux jours : une canalisation ancienne a été arrachée par la pelle."],
               31: ["Levage interrompu du 17 au 21 janvier, rafales à plus de 70 kilomètres à l'heure ; non porté au journal."],
               46: ["Quatre compagnons de SOLVIGNE ÉTANCHÉITÉ présents en toiture, aucune demande d'agrément reçue à ce jour."],
               58: ["Le directeur technique de la coopérative demande de vive voix un quai de déchargement plus long de six mètres."],
               67: ["Cuves livrées avec neuf semaines de retard ; deux fonds sont cabossés."],
               75: ["Étais posés dans la journée sous la poutre fissurée, à la demande du coordonnateur, zone interdite au public."],
               89: ["Mise en eau de la toiture non concluante, auréole au plafond au droit de l'évacuation nord."],
               99: ["Clés du laboratoire remises au maître de chai contre signature."]}},
    {'dossier': 'DOS-P02', 'chemin': "Expertise/Rapport d'expertise Fontbrunel.pdf", 'date': '2024-05-28', 'pages': 92, 'registre': 'expertise', 'tableaux': 0.4, 'noms': ['Me CASTAGNÈDRE', 'Mme RICHEBRAQUE', 'le maître de chai'],
     'entete': ["RAPPORT D'EXPERTISE JUDICIAIRE", 'Abélard FONTBRUNEL, ingénieur en bâtiment', 'Chai de Serpolenne', 'COOPÉRATIVE VINICOLE DE SERPOLENNE c/ SAS BÂTISSERIE VALCOUDRAY'],
     'plan': [(2, '1. MISSION ET VISITES', ['desordres', 'debat_chantier']), (14, '2. CONSTATATIONS EXTÉRIEURES', ['desordres']), (34, '3. SOLS ET CUVERIE', ['desordres']), (49, '4. ORIGINE DES DÉSORDRES', ['desordres']), (61, '5. CONSÉQUENCES', ['desordres', 'chiffrage']),
              (70, '6. COÛT DES REPRISES', ['chiffrage']), (84, '7. RÉPONSES AUX DIRES', ['desordres', 'chiffrage'])],
     'faits': {16: ["Une fissure traversante de 3 millimètres parcourt le mur ouest sur onze mètres."],
               24: ["Le bardage présente un simple défaut d'aspect, sans perte d'étanchéité."],
               40: ["Relevée au niveau laser, l'inclinaison du dallage va de 0,4 à 0,9 % et les eaux de lavage stagnent."],
               52: ["L'eau entre par la toiture parce que la membrane a été relevée de cinq centimètres seulement autour de l'évacuation nord."],
               64: ["L'humidité a gâté 340 hectolitres, que la coopérative n'a pas pu mettre en bouteilles."],
               74: [['Reprises principales', 'Poste | Prix hors taxes | Durée', 'Démolition et réfection du dallage | 96 500 euros | 5 semaines', 'Étanchéité autour des évacuations | 18 700 euros | 6 jours', 'Agrafage du mur ouest | 12 350 euros | 4 jours']],
               80: ["Les reprises du sol doivent être faites entre janvier et juin, les cuves étant alors en partie vides."],
               88: ["La fissure du mur ouest est stabilisée et ne compromet pas la solidité de l'ouvrage."]}},
    {'dossier': 'DOS-P02', 'chemin': "Procédure/Conclusions de l'entreprise Valcoudray.pdf", 'date': '2025-01-20', 'pages': 46, 'registre': 'conclusions', 'noms': ['la coopérative', 'Mme RICHEBRAQUE', "l'expert"],
     'entete': ['TRIBUNAL JUDICIAIRE DE SERPOLENNE', "CONCLUSIONS APRÈS EXPERTISE", 'POUR la SAS BÂTISSERIE VALCOUDRAY, par Me Cyrielle CASTAGNÈDRE', 'CONTRE la COOPÉRATIVE VINICOLE DE SERPOLENNE, par Me Domitille AUBRESSAC'],
     'plan': [(2, 'FAITS', ['debat_chantier']), (11, 'I. LE DÉLAI', ['debat_chantier']), (21, 'II. LES COMPTES', ['debat_chantier', 'marche_paiement']), (32, 'III. LES DÉSORDRES', ['debat_chantier', 'desordres']), (43, 'PAR CES MOTIFS', ['debat_chantier'])],
     'faits': {7: ["L'entrée dans les lieux le 2 septembre 2022 a emporté réception tacite et purgé les défauts apparents."],
               15: ["Le retard s'explique par la livraison tardive des cuves allemandes, choisies par la coopérative elle-même."],
               18: ["Les pénalités réclamées ne sauraient en tout état de cause dépasser 5 % du marché."],
               24: ["L'allongement du quai, commandé au cours d'une réunion, doit être payé 71 300 euros."],
               29: ["Les étais posés sous la poutre ont coûté 6 480 euros, que la coopérative refuse de régler."],
               35: ["L'auréole du plafond provient d'une condensation due à une ventilation mal réglée par l'exploitant."],
               39: ["Le vin perdu était déjà d'une qualité médiocre et n'aurait pas été vendu au prix annoncé."]}},
    {'dossier': 'DOS-P02', 'chemin': 'Cuves/Liefer- und Montagebedingungen Kesselbrunn.pdf', 'date': '2021-05-19', 'pages': 34, 'registre': 'lieferung', 'langue': 'de', 'noms': ['Herrn DORNQUELSTER'],
     'entete': ['LIEFER- UND MONTAGEBEDINGUNGEN', 'Kesselbrunn Behältertechnik GmbH, Niederfalkenried', 'Zweiundzwanzig Weinbehälter aus Edelstahl', 'Besteller: COOPÉRATIVE VINICOLE DE SERPOLENNE'],
     'plan': [(2, '1. LIEFERUNG', ['lieferung_de']), (11, '2. MONTAGE', ['montage_de']), (18, '3. GEWÄHRLEISTUNG', ['montage_de', 'lieferung_de']), (25, '4. HAFTUNG', ['lieferung_de']), (31, '5. SCHLUSSBESTIMMUNGEN', ['lieferung_de', 'montage_de'])],
     'faits': {6: ["Der Liefertermin verschiebt sich um jeden Tag, an dem die Anzahlung von 30 % aussteht."],
               13: ["Chlorhaltige Reinigungsmittel greifen den Edelstahl an und lassen jede Gewährleistung entfallen."],
               20: ["Ansprüche wegen Mängeln der Behälter verjähren vierundzwanzig Monate nach Inbetriebnahme."],
               27: ["Für entgangenen Gewinn haftet der Lieferant nur bei Vorsatz."],
               32: ["Streitigkeiten entscheidet das Landgericht am Sitz des Lieferanten."]}},
    # ================================ DOS-P03
    {'dossier': 'DOS-P03', 'chemin': 'Larkstead/Exclusive Distribution Agreement 4 March 2019.pdf', 'date': '2019-03-04', 'pages': 58, 'registre': 'contract_en', 'langue': 'en', 'noms': ['the export manager'],
     'entete': ['EXCLUSIVE DISTRIBUTION AGREEMENT', "VERRERIES D'AUBEGRISE SAS (the Supplier)", 'LARKSTEAD HOMEWARES LTD, Thornbeckley (the Distributor)', 'Hand-blown glassware'],
     'plan': [(2, 'PART 1 - APPOINTMENT', ['distrib_en']), (14, 'PART 2 - VOLUMES AND PRICES', ['distrib_en', 'logist_en']), (27, 'PART 3 - DELIVERY', ['logist_en']), (36, 'PART 4 - TERM AND TERMINATION', ['distrib_en']), (44, 'PART 5 - LIABILITY', ['distrib_en', 'logist_en']), (51, 'PART 6 - GENERAL', ['distrib_en'])],
     'faits': {5: [["Clause 1.11 - Exclusivity", "The Supplier appoints the Distributor as its sole reseller of the Products in the United Kingdom and Ireland."]],
               8: [["Clause 1.12 - Hotels", "The Supplier may nevertheless sell directly to hotel chains operating more than twenty establishments."]],
               11: ["The Distributor shall not carry glassware made by any rival workshop while this Agreement is in force."],
               17: [["Clause 2.11 - Volumes", "The Distributor shall buy at least 42,000 pieces in each calendar year."]],
               19: ["Failing that volume, the Supplier's only remedy is to withdraw exclusivity on sixty days' notice."],
               24: ["List prices may be raised once a year, on 1 February, with ninety days' warning."],
               30: ["Title to the goods passes upon full payment, whereas risk passes on loading at the Supplier's warehouse."],
               38: [["Clause 4.11 - Notice", "Either party may end this Agreement at any time by giving nine months' written notice."]],
               40: ["Once the parties have dealt with each other for five uninterrupted years, that period is extended to fifteen months."],
               42: ["On termination the Supplier shall buy back unsold stock invoiced less than twelve months earlier, at cost."],
               46: ["Each party's total liability is limited to the price invoiced during the preceding calendar year."],
               48: ["No limit applies to a breach of confidentiality or to wilful misconduct."],
               54: ["This Agreement is governed by Swiss law and any dispute is settled by a sole arbitrator sitting in Geneva."]}},
    {'dossier': 'DOS-P03', 'chemin': 'Larkstead/Quality and Returns Manual 2020.pdf', 'date': '2020-02-10', 'pages': 40, 'registre': 'contract_en', 'langue': 'en', 'noms': ['the quality team'],
     'entete': ['QUALITY AND RETURNS MANUAL', "Issued by VERRERIES D'AUBEGRISE for its foreign resellers", 'Edition 2020'],
     'plan': [(2, '1. RECEIVING GOODS', ['logist_en', 'retours_en']), (12, '2. CLAIMS', ['retours_en']), (21, '3. RETURNS AND CREDITS', ['retours_en', 'logist_en']), (30, '4. SALES FLOOR', ['retours_en'])],
     'faits': {7: ["Where more than 2 % of a pallet is broken, unpacking stops and photographs are taken."],
               15: ["Claims for visible damage are barred seventy-two hours after delivery."],
               23: ["Goods sent back in saleable condition are credited at 85 % of their invoiced value."],
               33: ["Gilded glasses must never be presented as dishwasher safe."]}},
    {'dossier': 'DOS-P03', 'chemin': 'Olmedrana/Contrato de agencia de 9 de enero de 2020.pdf', 'date': '2020-01-09', 'pages': 36, 'registre': 'agencia', 'langue': 'es', 'noms': ['Doña Eulalia QUIMBARREDO'],
     'entete': ['CONTRATO DE AGENCIA', "VERRERIES D'AUBEGRISE SAS, empresa", 'COMERCIAL OLMEDRANA SL, agente, representada por Doña Eulalia QUIMBARREDO', 'Zona: Navarra, La Rioja y Aragón'],
     'plan': [(2, 'I. OBJETO Y ZONA', ['agencia_es']), (6, 'II. COMISIONES', ['ventas_es', 'agencia_es']), (16, 'III. ACTUACIÓN DEL AGENTE', ['agencia_es']), (24, 'IV. FIN DEL CONTRATO', ['agencia_es', 'ventas_es'])],
     'faits': {7: [["Cláusula 2.11 - Remuneración", "El agente percibirá una comisión del 9 % sobre las ventas efectivamente cobradas."]],
               12: ["Los pedidos de los grandes almacenes tramitados desde Francia no dan derecho a comisión."],
               18: ["El agente no podrá conceder rebajas superiores al 4 % sin consentimiento escrito de la empresa."],
               25: ["Terminado el contrato, el agente no podrá trabajar para otros fabricantes de vidrio en la zona durante dieciocho meses."],
               31: ["La indemnización por clientela no superará la media anual de lo percibido por el agente en los cinco últimos años."]}},
    {'dossier': 'DOS-P03', 'chemin': "Verrerie/Conditions générales d'exportation 2019.pdf", 'date': '2019-01-15', 'pages': 34, 'registre': 'contrat', 'noms': ['la verrerie'],
     'entete': ["CONDITIONS GÉNÉRALES D'EXPORTATION", "SAS VERRERIES D'AUBEGRISE", 'Édition 2019'],
     'plan': [(2, '1. COMMANDES ET PRIX', ['export_vente']), (11, '2. EXPÉDITION', ['export_transport']), (20, '3. PIÈCES SPÉCIALES', ['export_vente']), (27, '4. RÉCLAMATIONS', ['export_transport', 'export_vente'])],
     'faits': {5: ["Une commande annulée après la mise au four est facturée à 60 %."],
               14: ["Toute facture impayée à l'échéance suspend les expéditions en préparation."],
               22: ["Les moules gravés à la demande d'un client restent la propriété de la verrerie, même s'ils lui ont été facturés."],
               30: ["Les défauts cachés sont dénoncés dans les six mois de la livraison."]}},
    {'dossier': 'DOS-P03', 'chemin': 'Arbitrage/Mémoire en demande de Larkstead.pdf', 'date': '2024-10-07', 'pages': 50, 'registre': 'conclusions', 'noms': ['la verrerie', 'le directeur export', 'la défenderesse'],
     'entete': ['MÉMOIRE EN DEMANDE', 'LARKSTEAD HOMEWARES LTD, demanderesse, représentée par Winifred HOLLOWDENE', "contre SAS VERRERIES D'AUBEGRISE", 'Arbitre unique : Gauvain MONTAUBRAC'],
     'plan': [(2, 'I. LES FAITS', ['debat_arbitrage']), (12, 'II. LA RUPTURE', ['debat_arbitrage']), (21, "III. LA VIOLATION DE L'EXCLUSIVITÉ", ['debat_arbitrage', 'export_vente']), (31, 'IV. LE DOMMAGE', ['debat_arbitrage']), (45, 'V. DEMANDES', ['debat_arbitrage'])],
     'faits': {8: ["La demanderesse a investi 92 000 livres sterling dans un espace d'exposition à Thornbeckley en 2021."],
               14: ["Neuf mois n'étaient pas suffisants pour réorganiser une activité construite patiemment depuis mars 2019."],
               23: ["La verrerie a fourni sans passer par elle les hôtels PENDRAGORN, simple groupe de quatorze maisons."],
               33: ["Le gain manqué est évalué à 486 000 livres sterling sur la base des ventes de 2021."],
               38: ["Il reste en entrepôt 11 900 pièces, que la verrerie refuse de reprendre."],
               42: ["Le renvoi de trois vendeuses a entraîné 21 400 livres sterling d'indemnités."]}},
    {'dossier': 'DOS-P03', 'chemin': 'Arbitrage/Sentence partielle du 17 février 2025.pdf', 'date': '2025-02-17', 'pages': 46, 'registre': 'sentence', 'noms': ['Winifred HOLLOWDENE', 'Me AUBRESSAC', 'le directeur export'],
     'entete': ['SENTENCE PARTIELLE', 'rendue à Genève par Gauvain MONTAUBRAC, arbitre unique', 'LARKSTEAD HOMEWARES LTD', "contre SAS VERRERIES D'AUBEGRISE"],
     'plan': [(2, 'A. PROCÉDURE', ['procedure_arb']), (13, 'B. COMPÉTENCE', ['procedure_arb', 'debat_arbitrage']), (25, 'C. PREUVES ET RECEVABILITÉ', ['procedure_arb']), (36, 'D. SUITE DE LA PROCÉDURE ET FRAIS', ['procedure_arb'])],
     'faits': {10: ["Une demande de récusation de l'arbitre, formée en décembre 2024, a été retirée avant d'être examinée."],
               17: ["Le tribunal se déclare compétent, la rencontre amiable prévue par les parties n'étant pas un préalable obligatoire."],
               28: ["Les courriels échangés entre avocats pendant les pourparlers sont retirés du dossier."],
               33: ["La demande de la verrerie portant sur le retour des moules peut être examinée avec le reste."],
               39: ["Le tribunal entendra les témoins à Genève les 16 et 17 juin 2025."],
               43: ["Les frais d'arbitrage, arrêtés à 64 000 francs suisses, sont avancés par moitié jusqu'à la sentence finale."]}},
    # ================================ DOS-P04
    {'dossier': 'DOS-P04', 'chemin': 'Prêt/Contrat de prêt professionnel du 17 juin 2018.pdf', 'date': '2018-06-17', 'pages': 54, 'registre': 'contrat', 'noms': ["l'emprunteur"],
     'entete': ['CONTRAT DE PRÊT PROFESSIONNEL', 'Prêteur : BANQUE DU VAL TRISTAIN, agence de Rochemurette', 'Emprunteur : SARL IMPRIMERIE CORBELUNE, représentée par son gérant, M. Anthelme CORBELUNE'],
     'plan': [(2, 'TITRE I - OBJET ET VERSEMENT', ['pret_fonds']), (8, 'TITRE II - REMBOURSEMENT', ['pret_fonds']), (22, 'TITRE III - INCIDENTS', ['pret_vie', 'pret_fonds']), (31, 'TITRE IV - ENGAGEMENTS ET SÛRETÉS', ['pret_vie']), (44, 'TITRE V - DISPOSITIONS DIVERSES', ['pret_vie', 'pret_fonds'])],
     'faits': {4: ["La banque prête 640 000 euros destinés à l'achat d'une presse offset à six couleurs."],
               9: ["Le prêt est amorti en quatre-vingt-quatre mensualités constantes de 8 270 euros."],
               12: ["Le taux nominal est fixe, à 2,35 % l'an."],
               15: ["Une indemnité égale à six mois d'intérêts est due si l'emprunteur solde le crédit avant son terme."],
               18: ["Elle n'est pas réclamée quand les fonds proviennent d'une indemnité versée après la destruction du matériel."],
               24: ["Toute somme en retard porte intérêt au taux du contrat majoré de quatre points."],
               27: [["Article 3.11 - Exigibilité", "La banque peut exiger immédiatement la totalité du solde lorsqu'une échéance reste impayée trente jours après mise en demeure."]],
               33: ["L'emprunteur communique ses comptes annuels dans les six mois de la clôture."],
               37: ["L'emprunteur s'interdit de distribuer des dividendes tant que ses fonds propres restent inférieurs à 90 000 euros."],
               40: ["Le prêt est garanti par un nantissement sur la presse et par l'engagement personnel du gérant."],
               47: ["La banque peut céder sa créance à un tiers sans recueillir l'accord de l'emprunteur."]}},
    dict(CONDITIONS, dossier='DOS-P04', chemin='Compte/Conditions générales du compte professionnel 2018.pdf', date='2018-01-01', date_ref='2018-01-01',
         entete=['CONDITIONS GÉNÉRALES DU COMPTE PROFESSIONNEL', 'Édition 2018', 'BANQUE DU VAL TRISTAIN'],
         faits={**CONDITIONS_COMMUN, 9: ["La banque peut réduire ou supprimer un découvert en prévenant le client soixante jours à l'avance."], 19: ["Le client conteste une opération qu'il n'a pas autorisée dans les treize mois."],
                30: ["Chaque prélèvement rejeté est facturé 14 euros."]}),
    dict(CONDITIONS, dossier='DOS-P04', chemin='Compte/Conditions générales du compte professionnel 2023.pdf', date='2023-01-01', date_ref='2018-01-01',
         entete=['CONDITIONS GÉNÉRALES DU COMPTE PROFESSIONNEL', "Édition 2023, remplace l'édition 2018 pour tous les comptes ouverts", 'BANQUE DU VAL TRISTAIN'],
         faits={**CONDITIONS_COMMUN, 9: ["La banque peut réduire ou supprimer un découvert en prévenant le client quatre-vingt-dix jours à l'avance."], 19: ["Le client conteste une opération qu'il n'a pas autorisée dans les soixante-dix jours."],
                30: ["Chaque prélèvement rejeté est facturé 20 euros."]}),
    {'dossier': 'DOS-P04', 'chemin': 'Procédure/Conclusions de la Banque du Val Tristain.pdf', 'date': '2025-04-08', 'pages': 42, 'registre': 'conclusions', 'noms': ['M. CORBELUNE', 'le gérant', 'la caution'],
     'entete': ['TRIBUNAL DE COMMERCE DE ROCHEMURETTE', 'CONCLUSIONS EN DEMANDE N° 2', 'POUR la BANQUE DU VAL TRISTAIN, par Me Fulbert HAUTEPIERRON', 'CONTRE M. Anthelme CORBELUNE, par Me Domitille AUBRESSAC'],
     'plan': [(2, 'FAITS', ['debat_caution']), (10, "I. L'ENGAGEMENT EST VALABLE", ['debat_caution']), (19, 'II. LES OBLIGATIONS DE LA BANQUE', ['debat_caution', 'compte_usage']), (31, 'III. LES SOMMES DUES', ['debat_caution', 'pret_fonds']), (39, 'PAR CES MOTIFS', ['debat_caution'])],
     'faits': {6: ["La déchéance du terme a été prononcée le 28 février 2024 après une mise en demeure du 15 janvier."],
               12: ["M. CORBELUNE a déclaré 410 000 euros de patrimoine net, sans signaler aucune charge."],
               16: ["Vingt ans à la tête d'une entreprise en font un homme averti, que la banque n'avait pas à alerter."],
               21: ["Une lettre simple est partie chaque mois de mars vers le domicile de la caution, qui n'a jamais protesté."],
               27: ["Le découvert a été supprimé dans le respect du préavis en vigueur."],
               34: ["La caution est redevable de 318 640 euros, arrêtés au 31 décembre 2024."],
               40: ["La banque s'oppose à tout échelonnement de la dette."]}},
    {'dossier': 'DOS-P04', 'chemin': 'Banque/Dossier de crédit interne 2018-2024.pdf', 'date': '2024-06-11', 'pages': 64, 'registre': 'banque', 'forme': 'scan', 'tableaux': 0.35, 'noms': ['M. CORBELUNE', "le directeur d'agence", "l'analyste"],
     'entete': ['DOSSIER DE CRÉDIT', 'Client : SARL IMPRIMERIE CORBELUNE', 'Document interne, communiqué sur ordonnance', 'BANQUE DU VAL TRISTAIN'],
     'plan': [(2, 'DEMANDE DE 2018', ['dossier_interne']), (18, 'SITUATION PERSONNELLE DU GÉRANT', ['situation_gerant']), (33, 'DÉCISION', ['dossier_interne']), (44, 'SUIVI ANNUEL', ['dossier_interne', 'situation_gerant']), (56, 'CONTRÔLE INTERNE', ['dossier_interne'])],
     'faits': {11: ["Avis réservé : la trésorerie attendue ne couvre que 0,8 fois les échéances."],
               22: ["Revenus du gérant : 2 900 euros par mois, dont 1 150 partent déjà pour sa maison."],
               29: ["Maison de Rochemurette hypothéquée au profit d'un autre établissement, reste dû 187 000 euros."],
               37: ["Dérogation signée par le directeur régional contre l'avis du comité."],
               49: ["Mars 2022 : le client annonce la perte de son principal éditeur, soit un tiers des commandes."],
               60: ["Lettres annuelles aux garants : aucune trace d'envoi pour ce dossier depuis 2020."]}},
    {'dossier': 'DOS-P04', 'chemin': 'Liquidation/Rapport du liquidateur Malgornelle.pdf', 'date': '2025-03-12', 'pages': 48, 'registre': 'expertise', 'tableaux': 0.4, 'noms': ['M. CORBELUNE', 'le commissaire de justice', 'le juge-commissaire'],
     'entete': ['RAPPORT DU LIQUIDATEUR', 'Sylvère MALGORNELLE, liquidateur judiciaire', 'SARL IMPRIMERIE CORBELUNE', 'À Monsieur le juge-commissaire'],
     'plan': [(2, '1. OUVERTURE', ['liquidation']), (11, "2. VENTE DE L'ACTIF", ['actifs']), (23, '3. PASSIF DÉCLARÉ', ['liquidation']), (34, '4. RÉPARTITION', ['actifs', 'liquidation']), (43, '5. PERSPECTIVES', ['liquidation'])],
     'faits': {7: ["La liquidation a été ouverte le 4 juin 2024 sur déclaration du gérant."],
               14: ["La presse offset a trouvé preneur aux enchères pour 131 000 euros."],
               20: ["Le fichier des clients a été repris par un confrère pour 6 000 euros."],
               26: ["Le bordereau de la banque est arrivé le 9 septembre 2024, un mois après la date limite, et n'a pas été suivi d'une demande de relevé de forclusion."],
               36: ["Sur le produit de la presse, 118 200 euros ont été remis à la banque le 20 janvier 2025."],
               45: ["Aucune faute de gestion n'a été relevée à l'encontre du gérant."]}},
]

# ------------------------------------------------------------------------------------------------ pièces courtes écrites à la main
# (dossier, chemin, date, nature, forme, texte) ; « \n\f » sépare deux pages. Certaines portent une réponse, d'autres sont des voisines trompeuses.
_AUBRESSAC = 'Me Domitille AUBRESSAC <aubressac@cabinet-aubressac.test>'
COURTES = [
    # ================================ DOS-P01
    ('DOS-P01', "Acte/Avenant n° 1 du 28 novembre 2022 au contrat de cession.pdf", '2022-11-28', 'document', 'pdf',
     """AVENANT N° 1 AU CONTRAT DE CESSION D'ACTIONS DU 22 SEPTEMBRE 2022
Entre M. et Mme GRANDVERNEIX et la SAS FINANCIÈRE MIRECOURBE.
La banque principale n'ayant pas encore répondu, les parties souhaitent se donner du temps.
La date prévue à l'article 2.12 est reportée au 31 janvier 2023.
Rien d'autre n'est modifié. Fait à Malvaucourt."""),
    ('DOS-P01', "Acte/Avenant n° 2 du 17 janvier 2023 au contrat de cession.pdf", '2023-01-17', 'document', 'pdf',
     """AVENANT N° 2 AU CONTRAT DE CESSION D'ACTIONS DU 22 SEPTEMBRE 2022
Entre M. et Mme GRANDVERNEIX et la SAS FINANCIÈRE MIRECOURBE.
L'interdiction de l'article 5.11 est étendue à la réparation et au réglage des instruments de pesage.
En contrepartie, l'acheteur verse aux vendeurs une somme unique de 25 000 euros.
Les autres articles restent en vigueur."""),
    ('DOS-P01', "Acte/Avenant n° 1 du 10 mars 2023 à la convention de garantie.pdf", '2023-03-10', 'document', 'pdf',
     """AVENANT N° 1 À LA CONVENTION DE GARANTIE D'ACTIF ET DE PASSIF DU 22 SEPTEMBRE 2022
Les garants et la SAS FINANCIÈRE MIRECOURBE conviennent de ce qui suit.
Par dérogation à l'article 3.11, une notification faite hors délai ne réduit l'indemnisation que dans la mesure du dommage qu'elle a causé aux garants.
Le présent avenant s'applique aux faits découverts à compter de sa signature."""),
    ('DOS-P01', 'Acte/Procès-verbal de réalisation.pdf', '2022-12-14', 'document', 'pdf',
     """PROCÈS-VERBAL DE RÉALISATION
Le 14 décembre 2022 à dix heures, au siège de la SAS PESAGES GRANDVERNEIX à Malvaucourt,
les parties constatent que toutes les conditions sont levées et que les actions ont changé de mains ce jour.
Le virement du prix a été vérifié en séance. Les démissions des mandataires sont annexées."""),
    ('DOS-P01', 'Acte/Projet de contrat de juillet 2022 non signé.docx', '2022-07-08', 'document', 'txt',
     """PROJET, NON SIGNÉ
Contrat de cession portant sur la SAS PESAGES GRANDVERNEIX.
Le prix serait de 5 800 000 euros et le complément de 400 000 euros.
Les vendeurs resteraient liés pendant deux ans par une interdiction de concurrence limitée au département.
Les garants ne répondraient qu'au-delà d'un seuil de 150 000 euros.
Ce texte a été abandonné."""),
    ('DOS-P01', 'Banque/Garantie à première demande du 14 décembre 2022.pdf', '2022-12-14', 'document', 'pdf',
     """BANQUE DU PONT-NEUVAIN
GARANTIE À PREMIÈRE DEMANDE
D'ordre de M. et Mme GRANDVERNEIX, nous nous engageons à payer à la SAS FINANCIÈRE MIRECOURBE jusqu'à 400 000 euros.
Le règlement a lieu sous cinq jours ouvrés, sans que nous puissions discuter la demande.
Notre engagement s'éteint le 14 décembre 2024 à minuit, même si l'original ne nous est pas rendu."""),
    ('DOS-P01', 'Banque/Convention de séquestre.pdf', '2022-12-14', 'document', 'pdf',
     """CONVENTION DE SÉQUESTRE
Le séquestre reçoit ce jour 500 000 euros.
Il s'en dessaisit sur instruction commune ou sur décision exécutoire.
Si aucune opposition motivée ne lui est parvenue le 14 juin 2024, il verse les fonds aux vendeurs.
Les intérêts suivent le sort du principal."""),
    ('DOS-P01', 'Courriels/2023-06-21 Réglage de bascules.eml', '2023-06-21', 'email_received', 'txt',
     """De : Théophraste GRANDVERNEIX <theophraste@boite-grandverneix.test>
À : Atelier de la minoterie <atelier@minoterie-bardecourt.test>
Objet : Vos bascules
Bonjour Gaëtan,
J'ouvre avec mon neveu un petit atelier où nous remettons les bascules à zéro et changeons les capteurs. Gardez-le pour vous, les nouveaux propriétaires n'ont pas besoin de le savoir.
Je passe chez vous mardi avec mes poids.
Théophraste"""),
    ('DOS-P01', 'Fiscal/Proposition de rectification du 14 novembre 2023.pdf', '2023-11-14', 'document', 'pdf',
     """ADMINISTRATION FISCALE, brigade de vérification de Malvaucourt
PROPOSITION DE RECTIFICATION du 14 novembre 2023, adressée à la SAS PESAGES GRANDVERNEIX
Le crédit d'impôt recherche de l'année 2020 est remis en cause pour 118 400 euros, faute de description des travaux.
Une majoration de 10 % et les intérêts de retard s'y ajoutent.
Vous disposez de trente jours pour présenter vos observations."""),
    ('DOS-P01', 'Courriers/2024-02-05 Réclamation aux garants.pdf', '2024-02-05', 'document', 'pdf',
     """SAS FINANCIÈRE MIRECOURBE
Le 5 février 2024, lettre recommandée
Objet : mise en jeu de la garantie
Madame, Monsieur, nous vous notifions le redressement portant sur le crédit d'impôt recherche de 2020.
Nous vous demandons 130 240 euros, majoration comprise, outre les intérêts.
Hermance COLVARIN, présidente"""),
    ('DOS-P01', 'Environnement/Devis de dépollution du terrain.pdf', '2024-04-19', 'document', 'pdf',
     """ASSAINISSEMENT DU VAL-MORTIER - Devis n° 24-0419
Site : ancien atelier de zingage, Malvaucourt.
Creusement et évacuation de 900 tonnes de terres : 386 000 euros hors taxes.
Remblai propre et contrôle final : 41 500 euros hors taxes.
Offre valable trois mois."""),
    ('DOS-P01', 'Courriels/2023-09-04 Lähdekoodi.eml', '2023-09-04', 'email_received', 'txt',
     """De : Aino HIETAVIRPIKOSKI <aino.hietavirpikoski@punnuskoski.test>
À : Hermance COLVARIN <h.colvarin@mirecourbe.test>
Objet : Lähdekoodi
Hyvä Hermance,
Vaakojen ohjelmiston lähdekoodi on yhä entisen toimitusjohtajan omalla palvelimella. Hän lupasi luovuttaa sen syyskuun aikana.
Terveisin Aino"""),
    ('DOS-P01', 'Social/Lettre des techniciens itinérants.pdf', '2023-10-02', 'document', 'pdf',
     """Onze techniciens itinérants à la direction
Malvaucourt, le 2 octobre 2023
Nous demandons le paiement de nos trajets entre deux clients pour les années 2020 à 2023.
Les bons de tournée sont à votre disposition. Nous souhaitons une réponse avant la Toussaint."""),
    ('DOS-P01', 'Notes du cabinet/2025-03-04 Point garantie.docx', '2025-03-04', 'document', 'txt',
     """Note interne, préparation des conclusions en réponse
Trois passifs à défendre : crédit de recherche, trajets, terrain.
Demander à la cliente la preuve de la date à laquelle elle a eu le courrier de l'administration.
Prévoir une réponse sur la bonne foi."""),
    # ================================ DOS-P02
    ('DOS-P02', 'Marché/Avenant n° 1 du 8 septembre 2021.pdf', '2021-09-08', 'document', 'pdf',
     """AVENANT N° 1 AU MARCHÉ DE TRAVAUX DU 6 AVRIL 2021
Un local à barriques de 90 mètres carrés est ajouté au programme.
Le montant du marché passe à 3 351 000 euros hors taxes.
Le délai n'est pas modifié. Fait à Serpolenne en deux exemplaires."""),
    ('DOS-P02', 'Marché/Avenant n° 2 du 14 mars 2022.pdf', '2022-03-14', 'document', 'pdf',
     """AVENANT N° 2 AU MARCHÉ DE TRAVAUX DU 6 AVRIL 2021
L'entreprise obtient trente jours de plus pour terminer les ouvrages.
En contrepartie, le taux de 5 % inscrit à l'article 3.12 est remplacé par 8 %.
Les autres clauses, y compris l'article 3.11, ne changent pas."""),
    ('DOS-P02', 'Marché/Ordre de service n° 1.pdf', '2021-05-03', 'document', 'pdf',
     """ORDRE DE SERVICE N° 1
La SAS BÂTISSERIE VALCOUDRAY est invitée à démarrer les travaux le 3 mai 2021.
Signé pour la coopérative par sa présidente. Reçu sans observation par l'entreprise."""),
    ('DOS-P02', "Marché/Offre de l'entreprise Solvigne non retenue.pdf", '2021-02-18', 'document', 'pdf',
     """SOLVIGNE ÉTANCHÉITÉ - Offre pour l'ensemble du chantier, non retenue
Prix proposé : 3 610 000 euros hors taxes, délai de seize mois.
Pénalités plafonnées à 3 %, retenue de garantie supprimée.
Offre classée sans suite par la coopérative le 9 mars 2021."""),
    ('DOS-P02', 'Réception/Procès-verbal de réception du 30 novembre 2022.pdf', '2022-11-30', 'document', 'pdf',
     """PROCÈS-VERBAL DE RÉCEPTION
Présents : la coopérative, l'agence RICHEBRAQUE, la SAS BÂTISSERIE VALCOUDRAY.
La réception est prononcée au 30 novembre 2022 avec les réserves suivantes.
1. Stagnation d'eau sur le sol de la cuverie.
2. Auréole au plafond près de l'évacuation nord.
3. Porte du quai qui ne ferme pas à clé.
\fLes parties signent sans autre observation.
Les notices des équipements manquent et seront envoyées sous huit jours."""),
    ('DOS-P02', 'Courriers/2023-02-06 Mise en demeure de lever les réserves.pdf', '2023-02-06', 'document', 'pdf',
     """COOPÉRATIVE VINICOLE DE SERPOLENNE
Le 6 février 2023, lettre recommandée
Objet : points relevés le 30 novembre
Messieurs, plus de deux mois ont passé et seule la porte du quai a été réparée.
Nous vous mettons en demeure d'intervenir sous quinze jours sur le sol et la toiture."""),
    ('DOS-P02', 'Courriels/2022-09-02 Vendanges.eml', '2022-09-02', 'email_received', 'txt',
     """De : Agence RICHEBRAQUE <agence@richebraque.test>
À : Coopérative de Serpolenne <direction@coop-serpolenne.test>
Objet : Vendanges
Bonjour,
Vous rentrez la récolte dès ce matin alors que rien n'est terminé. J'en prends acte, en rappelant que la visite officielle reste à organiser et que je ne signe rien d'ici là.
Olympe RICHEBRAQUE"""),
    ('DOS-P02', 'Courriels/2022-05-12 Verbeulte Böden.eml', '2022-05-12', 'email_received', 'txt',
     """De : Ruprecht DORNQUELSTER <r.dornquelster@kesselbrunn.test>
À : Coopérative de Serpolenne <direction@coop-serpolenne.test>
Objet : Verbeulte Böden
Sehr geehrte Damen und Herren,
wir tauschen die beiden verbeulten Böden bis Ende Juni auf eigene Kosten aus. Den Verzug bei der Lieferung bedauern wir, er geht auf einen Streik im Walzwerk zurück.
Mit freundlichen Grüßen
Ruprecht DORNQUELSTER"""),
    ('DOS-P02', "Assurance/Attestation d'assurance décennale Valcoudray.pdf", '2021-01-04', 'document', 'pdf',
     """COMPAGNIE DES TROIS-MOULINETS
ATTESTATION D'ASSURANCE DE RESPONSABILITÉ DÉCENNALE, année 2021
Assurée : SAS BÂTISSERIE VALCOUDRAY.
Activités couvertes : maçonnerie, charpente en bois, dallages.
L'étanchéité des toitures n'entre pas dans les activités déclarées."""),
    ('DOS-P02', 'Banque/Caution en remplacement de la retenue.pdf', '2021-07-15', 'document', 'pdf',
     """CRÉDIT ARTISANAL DU SEGONDIN
CAUTION PERSONNELLE ET SOLIDAIRE
Nous garantissons à la coopérative le paiement des sommes que l'entreprise devrait pour lever les réserves, dans la limite de 164 200 euros.
Notre engagement prend fin un an après la réception, sauf opposition notifiée avant cette date."""),
    ('DOS-P02', 'Factures et devis/Facture quai supplémentaire.pdf', '2022-07-22', 'document', 'pdf',
     """SAS BÂTISSERIE VALCOUDRAY - Facture BV-2022-0714
Quai de déchargement, ajout de six mètres : 71 300 euros hors taxes.
Demande faite sur place par votre directeur technique. Payable à trente jours."""),
    ('DOS-P02', 'Courriers/2022-08-01 Refus de la facture du quai.pdf', '2022-08-01', 'document', 'pdf',
     """COOPÉRATIVE VINICOLE DE SERPOLENNE
Le 1er août 2022
Objet : votre facture BV-2022-0714
Messieurs, nous vous retournons ce document. La présidente n'a rien signé et l'architecte n'a pas été consultée.
Nous vous prions d'agréer nos salutations."""),
    ('DOS-P02', 'Conciliation/Constat du conciliateur.pdf', '2023-09-19', 'document', 'pdf',
     """FÉDÉRATION DES CAVES, service de conciliation
CONSTAT
Les parties se sont rencontrées les 4 juillet et 12 septembre 2023.
Aucun accord n'a été trouvé, l'entreprise ayant refusé de participer au coût du sol.
Le présent constat est remis à chacune d'elles."""),
    # ================================ DOS-P03
    ('DOS-P03', 'Larkstead/Amendment No. 1 of 15 June 2020.pdf', '2020-06-15', 'document', 'pdf',
     """AMENDMENT NO. 1 TO THE EXCLUSIVE DISTRIBUTION AGREEMENT OF 4 MARCH 2019
Clause 1.11 is amended as follows.
As from 1 July 2020 Ireland is taken out of the territory allotted to the Distributor.
All other terms stay the same."""),
    ('DOS-P03', 'Larkstead/Amendment No. 2 of 11 January 2022.pdf', '2022-01-11', 'document', 'pdf',
     """AMENDMENT NO. 2 TO THE EXCLUSIVE DISTRIBUTION AGREEMENT OF 4 MARCH 2019
In view of the shop closures, the parties agree as follows.
For 2022 and 2023 the figure stated in Clause 2.11 is replaced by 30,000 pieces.
The former figure applies again from 1 January 2024."""),
    ('DOS-P03', 'Larkstead/Draft Amendment No. 3 unsigned.docx', '2023-11-20', 'document', 'txt',
     """DRAFT, NOT SIGNED
Amendment No. 3 to the Exclusive Distribution Agreement of 4 March 2019.
The yearly volume would be brought down to 20,000 pieces from 2024 onwards.
The notice period would be cut to three months for both sides.
The Supplier did not follow up on this draft."""),
    ('DOS-P03', 'Larkstead/Relevé des achats annuels.pdf', '2024-01-31', 'document', 'pdf',
     """SAS VERRERIES D'AUBEGRISE - Ventes à LARKSTEAD HOMEWARES LTD
Année | Pièces facturées | Montant hors taxes
2020 | 43 115 pièces | 612 400 euros
2021 | 44 870 pièces | 655 100 euros
2022 | 28 640 pièces | 431 900 euros
2023 | 31 215 pièces | 489 300 euros"""),
    ('DOS-P03', 'Courriers/2024-04-12 Fin du contrat Larkstead.pdf', '2024-04-12', 'document', 'pdf',
     """SAS VERRERIES D'AUBEGRISE
Le 12 avril 2024, par porteur
To LARKSTEAD HOMEWARES LTD, Thornbeckley
Nous mettons un terme à notre contrat du 4 mars 2019 avec effet au 12 janvier 2025.
Nous vous remercions de votre collaboration et restons à votre disposition pour organiser la suite."""),
    ('DOS-P03', 'Courriels/2024-03-05 New ranges.eml', '2024-03-05', 'email_received', 'txt',
     """De : Larkstead Homewares <buying@larkstead.test>
À : Verreries d'Aubegrise, export <export@aubegrise.test>
Objet : New ranges
Dear all,
Since last autumn our three largest shops have also been showing tumblers blown by a Bohemian studio, and they sell rather well. We would like to talk about shelf space for next Christmas.
Kind regards,
The buying team"""),
    ('DOS-P03', 'Courriels/2023-05-16 Groupe Pendragorn.eml', '2023-05-16', 'email_received', 'txt',
     """De : Pendragorn, achats <purchasing@pendragorn.test>
À : Verreries d'Aubegrise, export <export@aubegrise.test>
Objet : Commande de carafes
Bonjour,
Depuis le rachat de janvier, notre groupe exploite vingt-six maisons en Écosse et au pays de Galles. Nous voudrions 1 900 carafes gravées, livrées directement à notre dépôt.
Le service des achats"""),
    ('DOS-P03', 'Courriels/2023-02-27 Première commande Ferrugine.eml', '2023-02-27', 'email_sent', 'txt',
     """De : Verreries d'Aubegrise, export <export@aubegrise.test>
À : Ferrugine Interiors <hello@ferrugine.test>
Objet : Votre première commande
Bonjour,
Nous sommes heureux de vous livrer 420 verres à Ballyferrin, en Irlande, la semaine prochaine. La facture suit.
Le service export"""),
    ('DOS-P03', 'Olmedrana/Anexo de 5 de mayo de 2021.pdf', '2021-05-05', 'document', 'pdf',
     """ANEXO N.º 1 AL CONTRATO DE AGENCIA DE 9 DE ENERO DE 2020
Las partes modifican la cláusula 2.11 en los términos siguientes.
A partir del 1 de junio de 2021 el porcentaje queda fijado en el 7 %, y en el 10 % para los clientes nuevos durante su primer año.
Las demás cláusulas permanecen sin cambios."""),
    ('DOS-P03', 'Courriels/2024-10-02 Liquidación pendiente.eml', '2024-10-02', 'email_received', 'txt',
     """De : Eulalia QUIMBARREDO <eulalia@olmedrana.test>
À : Verreries d'Aubegrise, export <export@aubegrise.test>
Objet : Liquidación pendiente
Estimados señores:
Sigo sin recibir la liquidación del segundo trimestre. El hotel de la plaza mayor pagó en julio y no aparece en su hoja.
Un saludo,
Eulalia QUIMBARREDO"""),
    ('DOS-P03', 'Factures et devis/Facture des moules Larkstead.pdf', '2021-09-30', 'document', 'pdf',
     """SAS VERRERIES D'AUBEGRISE - Facture VA-2021-0930
Client : LARKSTEAD HOMEWARES LTD.
Gravure de quatre moules au motif de fougère : 17 200 euros.
Payée le 4 novembre 2021."""),
    ('DOS-P03', 'Transport/Attestation du transitaire Bellegrève.pdf', '2024-02-14', 'document', 'pdf',
     """TRANSIT BELLEGRÈVE
ATTESTATION
Nous certifions avoir chargé le 6 février 2024 quatorze palettes en bon état à l'entrepôt de la verrerie.
Le camion s'est renversé avant le port ; onze palettes ont été perdues.
Le destinataire était LARKSTEAD HOMEWARES LTD."""),
    ('DOS-P03', 'Courriers/2024-06-28 Mise en demeure de payer.pdf', '2024-06-28', 'document', 'pdf',
     """SAS VERRERIES D'AUBEGRISE
Le 28 juin 2024
Objet : factures de février et mars
Madame, Monsieur, trois factures restent ouvertes pour un total de 58 730 euros.
Sans règlement sous dix jours, nous remettrons le dossier à notre conseil."""),
    # ================================ DOS-P04
    ('DOS-P04', 'Caution/Acte de cautionnement du 17 juin 2018.pdf', '2018-06-17', 'document', 'pdf',
     """ACTE DE CAUTIONNEMENT SOLIDAIRE
M. Anthelme CORBELUNE garantit envers la BANQUE DU VAL TRISTAIN le prêt consenti le même jour à la SARL IMPRIMERIE CORBELUNE.
Son engagement est donné dans la limite de 320 000 euros, intérêts et pénalités compris, et pour cent huit mois.
\fAvant le 31 mars de chaque année, la banque fait connaître à la caution ce qui reste dû par la société.
Mme Léopoldine CORBELUNE intervient à l'acte pour en prendre connaissance, sans s'engager elle-même."""),
    ('DOS-P04', "Caution/Avenant du 23 avril 2020 à l'acte de cautionnement.pdf", '2020-04-23', 'document', 'pdf',
     """AVENANT À L'ACTE DE CAUTIONNEMENT DU 17 JUIN 2018
Entre la BANQUE DU VAL TRISTAIN et M. Anthelme CORBELUNE.
Compte tenu des remboursements effectués, le chiffre de 320 000 euros est ramené à 250 000 euros.
La durée reste celle de l'acte d'origine."""),
    ('DOS-P04', 'Prêt/Avenant du 23 avril 2020 au contrat de prêt.pdf', '2020-04-23', 'document', 'pdf',
     """AVENANT AU CONTRAT DE PRÊT PROFESSIONNEL DU 17 JUIN 2018
Six mensualités sont reportées à la fin du contrat.
À l'article 3.11, les mots « trente jours » sont remplacés par « quatre-vingt-dix jours ».
Le taux ne varie pas. Signé à Rochemurette par la banque et par le gérant."""),
    ('DOS-P04', "Prêt/Tableau d'amortissement 2018.pdf", '2018-07-05', 'document', 'pdf',
     """BANQUE DU VAL TRISTAIN - Tableau d'amortissement, extrait
Échéance | Capital restant dû | Intérêts du mois
5 juillet 2018 | 640 000 euros | 1 253 euros
5 juillet 2020 | 471 300 euros | 923 euros
5 juillet 2022 | 295 100 euros | 578 euros"""),
    ('DOS-P04', "Courriers/2024-01-15 Mise en demeure de l'imprimerie.pdf", '2024-01-15', 'document', 'pdf',
     """BANQUE DU VAL TRISTAIN
Le 15 janvier 2024, lettre recommandée à la SARL IMPRIMERIE CORBELUNE
Objet : échéances de novembre et décembre 2023
Monsieur le gérant, nous vous mettons en demeure de régler 16 540 euros.
À défaut, nous userons des droits que nous donne le contrat."""),
    ('DOS-P04', 'Courriers/2024-02-28 Déchéance du terme.pdf', '2024-02-28', 'document', 'pdf',
     """BANQUE DU VAL TRISTAIN
Le 28 février 2024
Objet : prêt du 17 juin 2018
Monsieur le gérant, notre lettre du 15 janvier est restée sans effet.
Nous vous réclamons dès ce jour l'intégralité du capital, soit 214 900 euros, outre les intérêts."""),
    ('DOS-P04', 'Courriers/2024-02-08 Suppression du découvert.pdf', '2024-02-08', 'document', 'pdf',
     """BANQUE DU VAL TRISTAIN
Le 8 février 2024
Objet : votre compte professionnel
Monsieur le gérant, la facilité de 45 000 euros dont vous bénéficiez prendra fin le 15 avril 2024.
Nous vous invitons à ramener votre solde au-dessus de zéro avant ce jour."""),
    ('DOS-P04', 'Caution/Fiche de renseignements du 4 juin 2018.pdf', '2018-06-04', 'document', 'pdf',
     """BANQUE DU VAL TRISTAIN - FICHE DE RENSEIGNEMENTS
Déclarant : Anthelme CORBELUNE, gérant.
Maison à Rochemurette estimée à 390 000 euros, épargne de 20 000 euros.
Rubrique des charges : laissée en blanc, le conseiller indiquant qu'il complétera lui-même.
Signature du déclarant."""),
    ('DOS-P04', 'Courriels/2025-01-19 Ce que je savais.eml', '2025-01-19', 'email_received', 'txt',
     """De : Léopoldine CORBELUNE <leopoldine@famille-corbelune.test>
À : """ + _AUBRESSAC + """
Objet : Ce que je savais
Maître,
Nous sommes mariés sans contrat depuis 1994. Le jour de la signature, on m'a dit que ma présence était une simple formalité et je n'ai donné mon accord à rien.
Peuvent-ils prendre la maison ?
Léopoldine CORBELUNE"""),
    ('DOS-P04', 'Courriels/2023-11-28 Demande de report.eml', '2023-11-28', 'email_received', 'txt',
     """De : Odilon SABRELIN <o.sabrelin@bvt-agence.test>
À : Anthelme CORBELUNE <anthelme@imprimerie-corbelune.test>
Objet : Votre demande
Monsieur,
Le siège n'accepte pas de décaler les deux prochaines échéances. À titre personnel, je vous conseille de vendre la relieuse avant la fin de l'année.
Odilon SABRELIN, directeur d'agence"""),
    ('DOS-P04', 'Caution/Projet de cautionnement de Mme Corbelune non signé.docx', '2018-06-11', 'document', 'txt',
     """PROJET, NON SIGNÉ
Acte par lequel Mme Léopoldine CORBELUNE garantirait le même prêt dans la limite de 100 000 euros.
La banque y a renoncé avant la signature."""),
    ('DOS-P04', 'Expertise comptable/Lettre du comptable sur la trésorerie.pdf', '2018-05-22', 'document', 'pdf',
     """FIDUCIAIRE DES ORMEAUX-GRIS
Le 22 mai 2018, à la BANQUE DU VAL TRISTAIN
Objet : prévisions de l'imprimerie
Madame, Monsieur, nos prévisions supposent la signature d'un second éditeur, qui n'est pas acquise à ce jour.
Sans lui, les mensualités envisagées seraient trop lourdes dès la première année."""),
    ('DOS-P04', 'Liquidation/Décision sur la créance de la banque.pdf', '2025-02-03', 'document', 'pdf',
     """TRIBUNAL DE COMMERCE DE ROCHEMURETTE, juge-commissaire
ORDONNANCE du 3 février 2025
La créance de la BANQUE DU VAL TRISTAIN est écartée de la répartition, sauf pour sa sûreté sur la presse.
Notification est faite au créancier et au liquidateur."""),
]
PIECES_ECARTEES = ['/Dossiers/DOS-P01/Acte/Projet de contrat de juillet 2022 non signé.docx', "/Dossiers/DOS-P02/Marché/Offre de l'entreprise Solvigne non retenue.pdf",
                   '/Dossiers/DOS-P03/Larkstead/Draft Amendment No. 3 unsigned.docx', '/Dossiers/DOS-P04/Caution/Projet de cautionnement de Mme Corbelune non signé.docx']

# ------------------------------------------------------------------------------------------------ pièces courtes de remplissage
CABINET = ('Me Domitille AUBRESSAC', 'aubressac@cabinet-aubressac.test')
CORRESPONDANTS = {
    'DOS-P01': [('Hermance COLVARIN', 'h.colvarin@mirecourbe.test'), ('Me Corentin LESTRANVEL', 'c.lestranvel@lestranvel-avocat.test'), ('Philiberte OSMONVAL', 'cabinet@osmonval.test'), ('VOLCAMBRE AUDIT', 'contact@volcambre.test'), ('Aino HIETAVIRPIKOSKI', 'aino.hietavirpikoski@punnuskoski.test')],
    'DOS-P02': [('Agence RICHEBRAQUE', 'agence@richebraque.test'), ('Coopérative de Serpolenne', 'direction@coop-serpolenne.test'), ('Me Cyrielle CASTAGNÈDRE', 'c.castagnedre@castagnedre-avocat.test'), ('Abélard FONTBRUNEL', 'expertise@fontbrunel.test')],
    'DOS-P03': [("Verreries d'Aubegrise, export", 'export@aubegrise.test'), ('Winifred HOLLOWDENE', 'w.hollowdene@hollowdene-law.test'), ('Gauvain MONTAUBRAC', 'arbitrage@montaubrac.test'), ('Eulalia QUIMBARREDO', 'eulalia@olmedrana.test')],
    'DOS-P04': [('Anthelme CORBELUNE', 'anthelme@imprimerie-corbelune.test'), ('Léopoldine CORBELUNE', 'leopoldine@famille-corbelune.test'), ('Me Fulbert HAUTEPIERRON', 'f.hautepierron@hautepierron-avocat.test'), ('Sylvère MALGORNELLE', 'etude@malgornelle.test')],
}
# sujet -> (thèmes dont les objets nourrissent les phrases communes, phrases propres)
SUJETS = {
    'DOS-P01': {
        'intégration du groupe': (('post_cession', 'audit_social'), """La nouvelle signalétique arrive en {mois}.
Les équipes ont visité le siège [avec curiosité|sans enthousiasme].
La paie sera faite au siège à partir de {mois}.
Le séminaire réunira {n} personnes."""),
        'échanges avec la filiale': (('audit_compta', 'periode'), """La visioconférence de {jour} commence à {heure}, heure de Paris.
Le traducteur a rendu {n} feuillets.
Les collègues finlandais sont en congé en juillet.
Merci d'envoyer les tableaux en anglais."""),
        'classement du dossier': (('declarations', 'mise_en_jeu'), """J'ai numéroté les pièces de 1 à {n}.
Une page manque dans la copie de {mois}.
Le classeur gris est resté [au siège|chez le comptable].
Merci de renvoyer les annexes en une seule fois."""),
        'réunions avec les conseils': (('debat_cession', 'calcul_prix'), """Notre confrère propose {jour} à {heure}.
La salle est réservée pour {n} personnes.
L'ordre du jour tient en trois lignes.
Je préfère un appel [court|avant midi]."""),
        "vie de l'usine": (('audit_tech', 'audit_social'), """Le pont roulant est [réparé|en révision].
On a reçu {n} commandes cette semaine.
Le portail reste ouvert le matin.
La journée portes ouvertes aura lieu en {mois}."""),
    },
    'DOS-P02': {
        'visites du chai': (('desordres', 'marche_reception'), """Je serai sur place {jour} à {heure}.
Prévoyez des bottes, le sol est humide.
Le maître de chai ouvrira le portail.
La visite durera [une heure|la matinée]."""),
        'vie de la coopérative': (('marche_admin', 'descr_finitions'), """L'assemblée des adhérents se tient en {mois}.
Nous avons rentré {n} bennes hier.
Le nouveau caviste commence {jour}.
Le concours de {mois} a été annulé."""),
        'pièces techniques': (('descr_gros', 'chiffrage'), """Je vous envoie {n} plans au format papier.
La note de calcul est [illisible|en pièce jointe].
Il manque la feuille {n}.
Merci de garder les originaux."""),
        'comptes du chantier': (('marche_paiement', 'chiffrage'), """La situation de {mois} a été réglée.
Il y a une différence de {montant} à expliquer.
Le comptable revient {jour}.
Les factures sont classées par lot."""),
        'calendrier du procès': (('debat_chantier',), """Le renvoi est accordé en {mois}.
Le confrère a déposé son dossier de {n} pièces.
L'expert demande un délai.
Je vous appelle après l'audience."""),
    },
    'DOS-P03': {
        'salons et collections': (('export_vente', 'debat_arbitrage'), """Le salon de {mois} a attiré du monde.
La gamme bleue sera présentée {jour}.
Le stand mesure {n} mètres carrés.
Les photos du catalogue sont prêtes."""),
        'expéditions': (('export_transport',), """Le camion de {jour} est complet.
Il reste {n} palettes sur le quai.
Le transitaire change d'adresse en {mois}.
Les étiquettes sont [imprimées|à refaire]."""),
        'audience de Genève': (('procedure_arb',), """Le train arrive à {heure}.
L'hôtel est réservé pour {n} nuits.
Les classeurs partent {jour} par porteur.
Le confrère viendra avec un interprète."""),
        'vie de la verrerie': (('export_vente', 'export_transport'), """Le four est arrêté jusqu'à {jour}.
Deux apprentis nous rejoignent en {mois}.
La visite scolaire a réuni {n} enfants.
Le sable est livré [en retard|ce matin]."""),
        'questions sur les traductions': (('debat_arbitrage', 'procedure_arb'), """La traductrice bute sur {n} mots.
Je préfère la version de {mois}.
Merci de surligner les passages douteux.
Le glossaire est [presque fini|en pièce jointe]."""),
    },
    'DOS-P04': {
        'rendez-vous au cabinet': (('debat_caution', 'situation_gerant'), """Je peux venir {jour} vers {heure}.
J'apporterai la chemise jaune.
Ma femme préfère [rester à la maison|venir aussi].
Le stationnement est difficile dans votre rue."""),
        "souvenirs de l'atelier": (('actifs',), """On imprimait {n} titres par an.
La vieille presse est au musée.
Les ouvriers m'écrivent encore.
J'ai gardé les épreuves de {mois}."""),
        'papiers à retrouver': (('pret_fonds', 'compte_usage'), """Il me manque le relevé de {mois}.
J'ai retrouvé {n} enveloppes non ouvertes.
La banque demande {montant} pour les copies.
Tout est rangé dans la cave."""),
        'échanges avec le liquidateur': (('liquidation', 'actifs'), """Le liquidateur reçoit {jour} matin.
Il demande les clés du local.
Le garde-meuble coûte {montant} par an.
Nous avons fait {n} cartons."""),
        'calendrier de la procédure': (('debat_caution',), """L'affaire est appelée à {heure}.
Le confrère a écrit [hier|en {mois}].
Il faut {n} copies du dossier.
La greffière confirme la salle."""),
    },
}
CADRES_COURTS = """Où en est-on pour {o} ?
Je garde {o} pour notre prochain échange.
Rien de neuf du côté de {o}.
Pourriez-vous m'indiquer qui s'occupe de {o} ?
J'ai relu mes notes sur {o}, [je n'ai rien à ajouter|un détail m'échappe].
Laissons {o} de côté [pour l'instant|jusqu'en {mois}].
Quelqu'un m'a encore interrogé sur {o}.
Je joins ce que j'ai trouvé à propos de {o}.
Mon associé s'inquiète pour {o}, [à tort je pense|je l'ai rassuré].
Pour {o}, [un simple appel suffira|voyez avec l'assistante|je m'en remets à vous].
On pourrait parler de {o} {jour}.
Une photocopie de {o} me rendrait service."""
FOURNISSEURS = {
    'DOS-P01': {'MÉTAUX DU GRAND-ÉTIAGE': ['Tôles', 'Découpe', 'Livraison'], 'TRADUCTIONS KIVELÄNSAARI': ['Traduction', 'Relecture', 'Certification'], 'HÔTEL DES DEUX FLÉAUX': ['Nuitées', 'Repas', 'Salle']},
    'DOS-P02': {'BUREAU DE MESURES ORBEVAL': ['Relevé laser', 'Déplacement', 'Rapport'], 'LOCATION PIERREFEUILLET': ['Nacelle', 'Transport', 'Carburant'], 'BOUCHONS DE LA SERPOLIÈRE': ['Bouchons', 'Capsules', 'Port']},
    'DOS-P03': {'CARTONNAGES DE BELLEPLIE': ['Caisses', 'Calages', 'Impression'], 'INTERPRÈTES DU LÉMANCEAU': ['Vacation', 'Frais de route', 'Matériel'], 'SABLES DU HAUT-GRENAY': ['Sable', 'Soude', 'Transport']},
    'DOS-P04': {'GARDE-MEUBLE DU PETIT-ARSENAL': ['Location de box', 'Manutention', 'Cartons'], 'PAPIERS DE LA SOURDELLE': ['Papier couché', 'Enveloppes', 'Port'], 'SERRURERIE MONTBRANDEL': ['Cylindre', 'Clés', 'Déplacement']},
}
SERIES = {
    'DOS-P01': ('Comptabilité/Tableau de bord', 'SAS PESAGES GRANDVERNEIX - Tableau de bord mensuel', ['Ventes', 'Achats de matières', 'Frais de personnel', 'Commandes reçues'], 512000),
    'DOS-P02': ('Comptabilité/Dépenses du chantier', 'COOPÉRATIVE VINICOLE DE SERPOLENNE - Dépenses du mois', ['Travaux réglés', "Honoraires d'architecte", 'Énergie', 'Total engagé'], 198000),
    'DOS-P03': ('Comptabilité/Ventes export', "VERRERIES D'AUBEGRISE - Ventes à l'étranger", ['Europe du Nord', 'Suisse', 'Belgique', 'Ensemble'], 38500),
    'DOS-P04': ('Compte/Relevé', 'SARL IMPRIMERIE CORBELUNE - Relevé du compte', ['Encaissements', 'Prélèvements', 'Salaires', 'Mouvements du mois'], 41200),
}
NOMS_SCANS = {'DOS-P01': 'Numérisations/CESS_%04d.pdf', 'DOS-P02': 'Numérisations/CHAI_%04d.pdf', 'DOS-P03': 'Numérisations/EXPORT_%04d.pdf', 'DOS-P04': 'Numérisations/BVT_%04d.pdf'}


# ------------------------------------------------------------------------------------------------ composition
_FIN_DE_PHRASE = re.compile(r'(?<=[a-zà-ÿ0-9%»)][.?!]) (?=[A-ZÀ-Ý«])')
PART_ENTIERE = 15                 # une phrase de remplissage sur quinze reste entière sur sa ligne, comme les phrases écrites à la main
PREFIXES = {'contrat': 'Article %d.%d - ', 'contract_en': 'Clause %d.%d - ', 'lieferung': 'Ziffer %d.%d - ', 'agencia': 'Cláusula %d.%d - ', 'raportti': 'Kohta %d.%d - ', 'chantier': 'Point %d.%d - ', 'banque': 'Fiche %d.%d - '}


def _hasard(*cle):
    """Tirage propre à chaque pièce : ajouter une pièce ne change pas les autres."""
    return random.Random('|'.join((GRAINE,) + tuple(str(c) for c in cle)))


def _phrases(bloc):
    """Phrases d'un bloc écrit à la main (paragraphe, clause ou tableau)."""
    return [p for ligne in ([bloc] if isinstance(bloc, str) else bloc) for p in _FIN_DE_PHRASE.split(ligne)]


def _rediger(modele, objet, hasard, jour, noms, langue):
    return jeu133._accorder(jeu133._varier(modele.replace('{o}', objet), hasard, jour, noms, langue), langue)


def _phrase(theme, registre, langue, hasard, jour, noms, deja, vus):
    """Une phrase de remplissage, jamais deux fois la même dans le jeu, ni (sauf page très remplie) deux fois le même modèle ou le même objet dans une page."""
    objets, propositions, cadres = THEMES[theme][1].split('|'), THEMES[theme][2].split('\n'), CADRES[registre].split('\n')
    texte = ''
    for essai in range(150):
        propre = hasard.random() < 0.2
        modele, objet = (hasard.choice(propositions).strip(), '') if propre else (hasard.choice(cadres), hasard.choice(objets))
        if essai < 60 and (modele in vus or objet in vus):
            continue
        texte = _rediger(modele, objet, hasard, jour, noms, langue)
        if hasard.random() < 0.3 and texte.endswith('.') and ' ; ' not in texte:
            texte = texte[:-1] + jeu133._varier(hasard.choice(FINS[registre].split('|')), hasard, jour, noms, langue) + '.'
        if texte not in deja:
            vus.update({modele, objet} - {''})
            break
    deja.add(texte)
    return texte


def _tableau(theme, hasard, numero):
    titre, entetes, libelles, colonnes = hasard.choice(TABLES[theme])
    libelles = libelles.split('|')
    lignes = [titre + ', feuille %d' % numero, entetes]
    for libelle in hasard.sample(libelles, hasard.randint(6, min(10, len(libelles)))):
        cellules = [str(hasard.randint(c[1], c[2])) if c == ('n', 2015, 2018) else jeu133._cellule(c, hasard) for c in colonnes]
        lignes.append(' | '.join([libelle] + cellules))
    return lignes


def _chemin(d):
    return '/Dossiers/%s/%s' % (d['dossier'], d['chemin'])


def _long_document(d, echelle, passages, deja):
    """Page de garde, sommaire, chapitres, faits aux pages prévues et remplissage ; deux versions d'une pièce partagent le même tirage."""
    langue, forme, registre = d.get('langue', 'fr'), d.get('forme', 'pdf'), d['registre']
    hasard = _hasard('long', d['dossier'], d.get('jumeau') or d['chemin'])
    jour, reference = datetime.date.fromisoformat(d['date']), datetime.date.fromisoformat(d.get('date_ref', d['date']))
    titre_sommaire, fait_le, ligne_sommaire = jeu133.SOMMAIRE[langue]
    entieres = list(passages)
    pages = [list(d['entete']) + [fait_le % jeu133.date_ecrite(jour, langue), titre_sommaire] + [ligne_sommaire % (titre, debut) for debut, titre, _ in d['plan']]]
    article = 0
    for numero in range(2, d['pages'] + 1):
        rang, (debut, titre, themes) = [(i, s) for i, s in enumerate(d['plan'], 1) if s[0] <= numero][-1]
        page = []
        if numero == debut:
            page.append(titre)
            article = 0
        theme = themes[(numero - debut) % len(themes)]
        if numero == debut or hasard.random() < 0.4:
            article += 1
            page.append(PREFIXES.get(registre, '%d.%d ') % (rang, article) + hasard.choice(THEMES[theme][0].split('|')))
        corps, vus = [], set()
        en_tableau = theme in TABLES and hasard.random() < d.get('tableaux', 0)
        nombre = hasard.randint(1, 2) if en_tableau else hasard.randint(3, 5)
        for _ in range(max(1, round(nombre * min(1.0, echelle)))):
            phrases = [_phrase(theme, registre, langue, hasard, reference, d['noms'], deja, vus) for _ in range(hasard.randint(2, 4))]
            entieres += [p for p in phrases if hasard.random() * PART_ENTIERE < 1]
            corps.append([' '.join(phrases)])
        if en_tableau:
            corps.append(_tableau(theme, hasard, numero))
        for fait in d['faits'].get(numero, ()):
            entieres += _phrases(fait)
            corps.insert(hasard.randint(0, len(corps)), [fait] if isinstance(fait, str) else fait)
        pages.append(page + [ligne for bloc in corps for ligne in bloc] + ['%d/%d' % (numero, d['pages'])])
    return {'dossier': d['dossier'], 'chemin': _chemin(d), 'nature': 'document', 'date': d['date'], 'texte': outils._mettre_en_page(pages, forme, entieres, _hasard('bruit', d['dossier'], d['chemin']))}


def _courte(dossier, chemin, date, nature, forme, texte):
    pages = [page.split('\n') for page in texte.split('\n\f')]
    entieres = [p for page in pages for ligne in page for p in _phrases(ligne)]
    complet = '/Dossiers/%s/%s' % (dossier, chemin)
    return {'dossier': dossier, 'chemin': complet, 'nature': nature, 'date': date, 'texte': outils._mettre_en_page(pages, forme, entieres, _hasard('courte', complet))}


def _propos(dossier, hasard, jour, nombre, sujet):
    themes, propres = SUJETS[dossier][sujet]
    objets = [o for t in themes for o in THEMES[t][1].split('|')]
    noms = [n for n, _ in CORRESPONDANTS[dossier]]
    propres = hasard.sample(propres.split('\n'), min(len(propres.split('\n')), nombre // 2))
    communs = nombre - len(propres)
    cadres = list(zip(hasard.sample(CADRES_COURTS.split('\n'), communs), hasard.sample(objets, communs)))
    phrases = [_rediger(m, o, hasard, jour, noms, 'fr') for m, o in [(p, '') for p in propres] + cadres]
    hasard.shuffle(phrases)
    return phrases


def _remplissage(dossier, rang, en_scan, pris):
    """Une pièce courte sans réponse : courriel, lettre, facture, relevé, note ou compte rendu."""
    hasard = _hasard('remplissage', dossier, rang)
    jour = datetime.date(2022, 12, 20) + datetime.timedelta(days=hasard.randint(0, 960))
    sujet, autre = hasard.choice(sorted(SUJETS[dossier])), hasard.choice(CORRESPONDANTS[dossier])
    genre = hasard.choices(('courriel', 'lettre', 'facture', 'serie', 'note', 'reunion'), (0 if en_scan else 40, 17, 15, 10, 11, 7))[0]
    nature, forme = 'document', 'pdf'
    if genre == 'courriel':
        recu = hasard.random() < 0.7
        nature, forme = ('email_received' if recu else 'email_sent'), 'txt'
        de, a = (autre, CABINET) if recu else (CABINET, autre)
        chemin = 'Courriels/%s %s.eml' % (jour.isoformat(), sujet)
        pages = [['De : %s <%s>' % de, 'À : %s <%s>' % a, 'Objet : ' + sujet, hasard.choice(('Bonjour,', 'Chère Maître,' if recu else 'Bonjour,', 'Bonsoir,')), ' '.join(_propos(dossier, hasard, jour, hasard.randint(4, 8), sujet)), 'Bonne journée, ' + de[0]]]
    elif genre == 'lettre':
        phrases = _propos(dossier, hasard, jour, 8, sujet)
        chemin = 'Courriers/%s %s.pdf' % (jour.isoformat(), sujet)
        pages = [[autre[0], 'Le ' + outils.date_longue(jour), 'Objet : ' + sujet, ' '.join(phrases[:5]), ' '.join(phrases[5:]), 'Avec mes sentiments distingués.']]
    elif genre == 'facture':
        societe = hasard.choice(sorted(FOURNISSEURS[dossier]))
        titre = hasard.choice(('Facture', 'Facture', 'Devis'))
        numero = '%s-%d-%03d' % (societe.split()[-1][:3], jour.year, hasard.randint(100, 999))
        postes = [(p, hasard.randint(22, 1400)) for p in FOURNISSEURS[dossier][societe]]
        chemin = 'Factures et devis/%s %s.pdf' % (titre, numero)
        pages = [['%s - %s n° %s du %s' % (societe, titre, numero, outils.date_longue(jour))] + ['%s : %s' % (p, outils.montant(v)) for p, v in postes] + ['Montant hors taxes : ' + outils.montant(sum(v for _, v in postes)), hasard.choice(('Paiement sous quinzaine.', 'Acquittée par virement.', 'À régler en fin de mois.'))]]
    elif genre == 'serie':
        base_chemin, titre, postes, base = SERIES[dossier]
        chemin = '%s %d-%02d.pdf' % (base_chemin, jour.year, jour.month)
        pages = [['%s, %s %d' % (titre, outils.MOIS[jour.month - 1], jour.year)] + ['%s : %s' % (p, outils.montant(base * k * hasard.uniform(0.9, 1.12))) for p, k in zip(postes, (1, 0.34, 0.27, 1.3))] + ['Arrêté le ' + outils.date_longue(jour)]]
    elif genre == 'note':
        forme = 'txt'
        chemin = 'Notes du cabinet/%s %s.docx' % (jour.isoformat(), sujet)
        pages = [['Note du cabinet, %s, conversation avec %s' % (outils.date_longue(jour), autre[0])] + _propos(dossier, hasard, jour, 6, sujet)]
    else:
        sujets = hasard.sample(sorted(SUJETS[dossier]), 3)
        chemin = 'Réunions/Réunion du %s.pdf' % jour.isoformat()
        pages = [['RÉUNION DU ' + outils.date_longue(jour), 'Sont évoqués : ' + ', '.join(sujets)]] + [[s.capitalize(), ' '.join(_propos(dossier, hasard, jour, 8, s))] for s in sujets]
    if en_scan:
        forme, chemin = 'scan', NOMS_SCANS[dossier] % (1000 + 13 * rang + hasard.randint(0, 9))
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
        for chemin, passage in [(c, q['passage']) for c in q['attendus']] + [(i['document'], i['passage']) for i in q.get('indispensables', ())]:
            passages.setdefault(chemin, []).append(passage)
    documents, deja, avant_jumeau = [], set(), {}
    for dossier in (d['id'] for d in DOSSIERS):
        lot = []
        for d in LONGS:
            if d['dossier'] == dossier:
                connues = deja
                if d.get('jumeau'):                         # la seconde version repart de l'état d'avant la première : même texte
                    connues = set(avant_jumeau.setdefault(d['jumeau'], frozenset(deja)))
                lot.append(_long_document(d, echelle, passages.get(_chemin(d), ()), connues))
                deja |= connues
        lot += [_courte(*piece) for piece in COURTES if piece[0] == dossier]
        pris = {d['chemin'].split('/', 3)[3] for d in lot}
        reste = max(0, round((PIECES_PAR_DOSSIER - len(lot)) * echelle))
        lot += [_remplissage(dossier, rang, rang < round(reste / 12), pris) for rang in range(reste)]
        _hasard('ordre', dossier).shuffle(lot)
        documents += lot
    return {'version': VERSION, 'avertissement': AVERTISSEMENT, 'graine': GRAINE, 'echelle': echelle, 'dossiers': [dict(d) for d in DOSSIERS], 'documents': documents,
            'decisions': {'pieces_ecartees': list(PIECES_ECARTEES), 'memoire': [], 'assertions': [], 'reserves': {}}, 'questions': questions}


nombre_de_pages = outils.nombre_de_pages


def resume(jeu):
    docs, questions = jeu['documents'], jeu['questions']
    longs = [d for d in docs if nombre_de_pages(d['texte']) >= PAGES_LONG]
    simples = [q for q in questions if q['genre'] in ('longue', 'courte')]
    return {'documents': dict(Counter(d['dossier'] for d in docs)), 'scans': sum(MARQUE_OCR in d['texte'] for d in docs), 'longs': sorted(nombre_de_pages(d['texte']) for d in longs),
            'longs_en_scan': sum(MARQUE_OCR in d['texte'] for d in longs), 'mots': sum(len(d['texte'].split()) for d in docs), 'questions': dict(Counter(q['genre'] for q in questions)),
            'par_dossier': dict(Counter(q['dossier'] for q in questions)), 'langue_de_la_piece': dict(Counter(q['langue'] for q in simples)), 'langue_de_la_question': dict(Counter(q['langue_question'] for q in simples)),
            'par_nature': dict(Counter(q['nature_cas'] for q in simples)), 'par_formulation': dict(Counter(q['formulation'] for q in simples)),
            'passages_par_question_multiple': dict(Counter(len(q['indispensables']) for q in questions if q['genre'] == 'plusieurs')),
            'roles': dict(Counter(i['role'] for q in questions for i in q.get('indispensables', ())))}


if __name__ == '__main__':
    import time
    depart = time.perf_counter()
    print(json.dumps(resume(generer()), ensure_ascii=False, indent=1))
    print('Généré en %.1f s, rien n\'a été enregistré.' % (time.perf_counter() - depart))

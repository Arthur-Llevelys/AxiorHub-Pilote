#!/usr/bin/env python3
"""5.6.134 : troisième jeu d'essai FICTIF, écrit pour juger UNE SEULE FOIS la recherche de passages dans les pièces d'un dossier.

``generer(echelle=1.0)`` rend un dictionnaire au même format que ``scripts/jeu_essai133.py`` (dossiers, documents, decisions, questions) :
4 dossiers de 100 pièces (bail commercial, licenciement et heures supplémentaires, projet informatique manqué, accident corporel), dont 25
documents de 32 à 118 pages. Rien n'est écrit sur le disque. Le jeu a été écrit SANS lire le moteur de recherche ni aucune mesure : ne jamais
corriger une question, un fait ou une page pour améliorer un résultat, et ne jamais s'en servir pour régler quoi que ce soit.

- Tous les noms, sociétés, communes, références et montants sont inventés ; les adresses électroniques sont en ``.test``.
- Les questions sont écrites à la main dans ``tests/data/recherche134/questions.json`` (mêmes clés que le jeu 133). Genres : « longue » (un passage
  dans une longue pièce), « courte » (un passage dans une pièce courte), « plusieurs » (2 à 4 passages, tous nécessaires, dans la clé
  « indispensables » avec leur rôle), « sans_reponse » (la réponse n'est pas dans le dossier).
- Un passage attendu est une phrase entière (ou une ligne de tableau). Dans une pièce courte sans pagination, ``page`` vaut ``null``.
- Deux pièces existent en deux versions, identiques mot pour mot sauf la page de garde et trois phrases ; la question précise la version.
- Pour qu'une réponse ne se repère pas à sa mise en page, toutes les phrases écrites à la main et une phrase de remplissage sur quinze sont gardées
  entières sur leur ligne, comme les passages attendus (et hors du bruit de lecture dans un scan).
- Seul l'outillage (mise en page, bruit de lecture, montants, dates) vient des jeux précédents ; aucun texte n'en est repris.

Exemple : python scripts/jeu_essai134.py            # résumé des volumes, sans rien enregistrer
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

QUESTIONS = RACINE / 'tests' / 'data' / 'recherche134' / 'questions.json'
GRAINE = 'axiorhub-5.6.134-jugement-unique'
VERSION = 1
PIECES_PAR_DOSSIER = 100
PAGES_LONG = 30                   # à partir de ce nombre de pages, un document est « long »
MARQUE_OCR = outils.MARQUE_OCR
AVERTISSEMENT = 'Données entièrement fictives (noms, sociétés, communes et références inventés, domaines en .test).'

DOSSIERS = [
    {'id': 'DOS-N01', 'nom': 'Bail commercial PERCEFORÊT c/ TOURNELOUP-RIVAGE', 'client': 'SARL MAISON PERCEFORÊT'},
    {'id': 'DOS-N02', 'nom': 'Licenciement CASTERBRUN c/ KORVANDEL EMBALLAGES', 'client': 'Yolaine CASTERBRUN'},
    {'id': 'DOS-N03', 'nom': 'Projet informatique BOURGCHEVREL c/ QUADRISYLVE', 'client': 'SA LAINIÈRES DE BOURGCHEVREL'},
    {'id': 'DOS-N04', 'nom': 'Accident ROUVRELAC c/ MUTUELLE DES CHARDONNERETS', 'client': 'Anselme ROUVRELAC'},
]
# Noms propres du jeu : le test vérifie qu'aucun ne figure dans les jeux précédents.
NOMS_PROPRES = """Perceforêt Tourneloup Vasserengue Vaubrizelle Morguenal Brissandeuil Quintreval Alcorrubia Fauvernaille Lesquerande Orduñezco
Casterbrun Korvandel Albournet Trescartes Dornwalder Ruscombières Hauteclairval Orgevillon Montservière
Bourgchevrel Quadrisylve Tidewhistle Gardiveau Riquebourdin Marcheterre Ostreville Villecrozet Haubressin
Rouvrelac Hallakorven Viitapuro Honkasaaren Chardonnerets Montresson Villardebel Despérière Vernoncelles Lorqueval""".split()

# ------------------------------------------------------------------------------------------------ phrases de remplissage
# {o} reçoit un objet du thème, toujours au singulier. Variantes [a|b|c], trous {date} {mois} {n} {montant} {nom} {heure}.
CADRES = {
    'contrat': """Les modalités pratiques concernant {o} [sont arrêtées d'un commun accord|peuvent être précisées par simple lettre|sont celles en usage dans la profession].
Celui qui constate une difficulté sur {o} en informe l'autre dans les {n} jours.
Aucune modification touchant à {o} ne vaut sans écrit [signé des deux côtés|daté et paraphé].
Les stipulations relatives à {o} [demeurent applicables en cas de renouvellement|s'interprètent à la lumière du préambule|ne créent aucun droit au profit d'un tiers].
Un exemplaire des documents intéressant {o} est remis [à chaque partie|à première demande|avec le présent acte].
Les dépenses engagées pour {o} [sont justifiées par des pièces|ne donnent lieu à aucune avance|sont réglées à trente jours].
Chacun conserve pendant {n} ans la trace des échanges portant sur {o}.
Il est entendu entre les parties que {o} [forme un tout avec le reste du contrat|fait l'objet d'un examen annuel|reste sous la surveillance de celui qui l'utilise].
Toute tolérance au sujet de {o} [est réputée temporaire|cesse sur simple avis].
En cas de désaccord sur {o}, les parties se rencontrent avant le {n} du mois suivant.
Les définitions de l'article premier valent aussi pour {o}.
Le défaut de réponse à une demande relative à {o} [n'emporte pas accord|est signalé dans le compte rendu suivant].""",
    'conclusions': """On cherchera en vain une pièce adverse relative à {o}.
L'argumentation développée au sujet de {o} [tient en trois lignes|se retourne contre son auteur|varie d'un jeu d'écritures à l'autre].
La cour relèvera que {nom} n'a jamais fait état de {o} avant le {date}.
Quant à {o}, [le silence de l'autre partie vaut réponse|les pièces parlent d'elles-mêmes|aucune conséquence ne peut en être tirée].
C'est à tort que l'on invoque {o} [pour déplacer le débat|sans en rapporter la preuve|plusieurs années après].
Le rapprochement entre {o} et la pièce n° {n} est [éclairant|artificiel|laissé à l'appréciation des juges].
Il a déjà été répondu sur {o} dans les écritures du {date}.
La chronologie de {mois} [explique|relativise|éclaire] ce qui a été dit de {o}.
{nom} soutient que {o} [suffit à faire droit à ses demandes|relève d'un autre litige|n'a jamais été un secret].
Admettre une discussion sur {o} reviendrait à [refaire le contrat|oublier les pièces du dossier|inverser les rôles].
Un courriel du {date} mentionne {o} [sans la moindre réserve|en une formule ambiguë|en copie à trois personnes].
Ce qui est avancé à propos de {o} [mérite d'être nuancé|n'est étayé par rien|sera examiné plus loin].""",
    'expertise': """Les constatations portant sur {o} ont été faites [en présence des parties|à deux reprises|le {date}].
{nom} a formulé une observation sur {o}, [consignée au compte rendu|à laquelle il est répondu plus bas|puis y a renoncé].
Le document remis à propos de {o} comporte {n} pages et [n'est pas daté|porte une signature illisible|a été recoupé].
À ce stade, {o} [n'appelle pas d'avis particulier|trouvera sa place dans la synthèse|demeure un point secondaire].
L'examen de {o} a demandé {n} minutes.
Des précisions sur {o} ont été sollicitées [par courrier du {date}|lors de la réunion de {mois}|sans succès].
Il convient de distinguer {o} de ce qui relève [des usages|de l'appréciation des juges|d'un événement postérieur].
Le soussigné a retenu pour {o} [l'hypothèse la plus prudente|les indications concordantes des parties|la pièce la plus ancienne].
La question de {o} a été abordée [en fin de réunion|à la demande de {nom}|sans qu'un désaccord apparaisse].
Rien n'a été observé d'anormal en ce qui concerne {o}.
Un tableau récapitulatif relatif à {o} est joint sous le numéro {n}.
L'état de {o} au {date} a été reconstitué [d'après les photographies|d'après les échanges de courriels|avec une marge d'incertitude].""",
    'jugement': """Il ressort des débats que {o} [n'est pas un sujet de désaccord|fait partie des points discutés par les deux parties|ne figure dans aucun écrit antérieur].
Le conseil observe, s'agissant de {o}, que {nom} [n'a rien ajouté|a produit une pièce n° {n}|n'a pas répondu].
Les explications données à la barre sur {o} [concordent avec les écritures|sont restées confuses|n'emportent pas la conviction].
Il n'y a pas lieu de s'arrêter à {o}, [ce point étant sans portée|la demande n'étant pas reprise|faute d'élément].
La partie qui se prévaut de {o} [en supporte la preuve|verse un courriel du {date}|se réfère à l'usage].
Attendu que {o} [relève du pouvoir de direction|s'apprécie à la date des faits|a donné lieu à un échange en {mois}].
Le conseil a examiné {o} au vu des pièces n° {n} et suivantes.
La discussion sur {o} [n'est pas de nature à modifier la solution|rejoint celle déjà tranchée plus haut|est sans objet].""",
    'compte': """Le montant porté au titre de {o} [a été arrondi à l'euro|résulte de la facture de {mois}|reprend celui du budget].
Pour {o}, la répartition suit [la clé générale|les tantièmes|le relevé du {date}].
La ligne relative à {o} varie de {montant} d'une année sur l'autre.
{nom} a demandé le justificatif de {o} [le {date}|sans recevoir de réponse|par téléphone].
La dépense liée à {o} [est stable|a été étalée|figure pour mémoire].
Aucun ajustement n'a été fait sur {o} depuis {mois}.
Le classeur n° {n} contient les pièces concernant {o}.
Un avoir de {montant} se rapporte à {o}.
Le poste {n} regroupe {o} et les menues dépenses voisines.
Une erreur de saisie sur {o} [a été corrigée en {mois}|reste sans incidence sur le total].""",
    'releve': """{o} [ne date que de {mois}|ne fonctionne pas toujours|se trouve près du vestiaire].
Noté pour mémoire : {o}, le {date}.
Passage de {nom} au sujet de {o}, [rien à signaler|à revoir lundi|vu à {heure}].
Pour {o}, demander à {nom} [avant le {n}|dès que possible|en cas d'absence].
{o} : voir feuille {n}.
Remarque au crayon sur {o}, [peu lisible|barrée ensuite|datée du {date}].
La colonne de droite concerne {o}.
Équipe du matin prévenue pour {o} à {heure}.
Photocopie de {o} jointe au dos.
Contrôle de {o} fait par {nom}, [visa manquant|visa apposé|deuxième passage prévu].""",
    'soins': """Transmission de {heure} : {o}, [rien à signaler|à surveiller cette nuit|vu avec l'interne].
{o} : consigne inchangée depuis le {date}.
Visite de {nom}, qui demande un point sur {o}.
{o} : voir la feuille de {heure}, [paraphe illisible|copie du cahier|sans commentaire].
Équipe de nuit informée au sujet de {o}.
Le patient pose une question sur {o}, [réponse donnée|médecin prévenu|à revoir demain].
{o} : {n} contrôles dans la journée.
Famille reçue à {heure}, explications données sur {o}.
Feuille {n} : {o}, [valeurs reportées|case laissée vide|suite au verso].
Relève : {o} à poursuivre selon le protocole.
Demande faite à la pharmacie pour {o} le {date}.""",
    'contract_en': """The parties shall review {o} [at least once a year|whenever either of them so requests|during the quarterly meeting].
A party seeking a change to {o} sends a written request {n} days in advance.
Except as stated above, {o} [does not give rise to any fee|remains the responsibility of the party using it|is supplied as it stands].
The supplier keeps a log of {o} and [shows it on request|deletes it after {n} months|updates it every {n} days].
Questions about {o} are sent to the contact named in Schedule {n}.
Neither party may rely on {o} [to postpone its own obligations|as a waiver of any right|against a third party].
Where {o} is [unclear|missing|out of date], the most recent signed document applies.
The customer confirms that it has read the description of {o}.
Any note exchanged about {o} since {mois} is [for information only|superseded by this agreement].
{o} is described in more detail in the operating manual.
The definition of {o} applies to [affiliates|temporary staff|each authorised user] as well.
Reasonable notice is given before {o} is [altered|moved|replaced].""",
    'richtlinie': """{o} wird von der Personalabteilung [einmal im Jahr überprüft|schriftlich festgehalten|auf Nachfrage erläutert].
{o} ist im Anhang {n} [beschrieben|geregelt|als Muster beigefügt].
{o} gilt auch für [befristet Beschäftigte|Aushilfen|Teilzeitkräfte].
{o} bleibt von örtlichen Vereinbarungen [unberührt|grundsätzlich unabhängig].
Wer Fragen hat, wie {o} anzuwenden ist, wendet sich an die zuständige Stelle.
{o} wurde zuletzt am {date} [angepasst|bestätigt|neu gefasst].
{o} darf nicht [ohne Begründung geändert werden|mündlich aufgehoben werden].
In den Tochtergesellschaften wird {o} seit {mois} [einheitlich verwendet|schrittweise eingeführt].
{o} dient der [Klarheit|Gleichbehandlung|Sicherheit am Arbeitsplatz].
Führungskräfte achten darauf, dass {o} [allen bekannt ist|rechtzeitig vorliegt|vollständig ist].
{o} wird mindestens {n} Monate lang abgelegt.""",
    'franquicia': """Las partes revisarán {o} [una vez al año|cuando cualquiera de ellas lo solicite|en la reunión de {mois}].
El franquiciado informará de cualquier incidencia sobre {o} en el plazo de {n} días.
Lo dispuesto sobre {o} [no admite pacto verbal|se completa con el manual|rige también para los sustitutos].
El franquiciador entregará una copia de {o} [a la firma|cuando se le requiera|traducida al francés].
Los gastos relativos a {o} ascienden, a título orientativo, a {montant}.
Ninguna de las partes podrá utilizar {o} [con fines ajenos al contrato|sin autorización escrita].
El anexo {n} describe {o}.
En caso de duda acerca de {o}, prevalece [el texto firmado|la versión más reciente|la interpretación más favorable al consumo responsable].
{nom} se ocupará de {o} durante la vigencia del contrato.
Se conservará constancia de {o} durante {n} meses.
La falta de reclamación sobre {o} no supone [renuncia|conformidad].""",
    'selvitys': """{o} [kirjattiin muistiin|liitettiin aineistoon|tarkistettiin uudelleen] {date}.
Selvityksen mukaan {o} [vastasi annettuja tietoja|oli asianmukainen|vaati lisätietoja].
{o} mainitaan [poliisin muistiossa|kuljettajan kertomuksessa|liitteessä {n}].
Käsittelijä pyysi tietoja siitä, missä {o} [säilytetään|on ollut|on kirjattu].
{o} ei ole [vaikuttanut ratkaisuun|ollut osapuolten kesken riitainen|muuttunut tapahtuman jälkeen].
{o} toimitettiin yhtiölle {mois}.
Kuvassa {n} näkyy {o}.
{o} käsitellään [erikseen|jäljempänä|vain lyhyesti].
Osapuolet hyväksyivät sen, että {o} [jää tämän selvityksen ulkopuolelle|arvioidaan myöhemmin].
{o} tarkastettiin {n} minuutin aikana.
{o} on säilytettävä vähintään {n} kuukautta.""",
}
FINS = {
    'contrat': ", sans que cette liste soit limitative|, sauf accord contraire|, aux conditions habituelles|, à charge d'en aviser l'autre partie|, sans retard injustifié",
    'conclusions': ", ce que chacun peut vérifier|, pièce n° {n} à l'appui|, contrairement à ce qui est prétendu|, et l'on s'en tiendra là|, comme l'a rappelé {nom}",
    'expertise': ", sous les réserves d'usage|, ce qui a été porté à la connaissance de chacun|, voir annexe {n}|, sans autre précision",
    'jugement': ", ainsi que l'indique le procès-verbal d'audience|, sans qu'il soit besoin d'ordonner une mesure|, pièces en main",
    'compte': ", hors taxes|, à vérifier avec le relevé de {mois}|, toutes taxes comprises",
    'releve': ", suite page {n}|, vu|, à classer",
    'soins': ", transmis à la relève|, noté|, à refaire dans {n} heures",
    'contract_en': ", unless the parties agree otherwise|, without prejudice to Schedule {n}|, as far as reasonably possible|, on working days only",
    'richtlinie': ", soweit nichts anderes bestimmt ist|, auch in schwierigen Zeiten|, wie bisher üblich",
    'franquicia': ", salvo pacto en contrario|, de buena fe|, en los términos del anexo {n}|, sin coste adicional",
    'selvitys': ", ellei toisin sovita|, kuten aiemmin on todettu|, eikä siitä esitetty huomautuksia",
}

# Thème -> (intertitres, objets au singulier, phrases propres au thème)
THEMES = {
    # ---- DOS-N01, bail commercial
    'bail_lieux': ("Désignation|Usage des lieux|Voisinage|Enseigne",
                   "la porte de service|l'arrière-boutique|le sanitaire du rez-de-chaussée|l'enseigne en drapeau|le compteur d'eau divisionnaire|le passage commun|la boîte aux lettres|l'escalier de la cave|le soupirail|la vitrophanie|le local à poubelles|le tableau électrique|la serrure de l'entrée",
                   """Le preneur déclare avoir visité les lieux [à deux reprises|en plein jour] et les accepte en l'état.
Les livraisons se font [avant dix heures|par la rue arrière|sans moteur en marche].
Le preneur s'interdit d'encombrer [la cour|le passage|le trottoir] au-delà du temps d'un déchargement.
Aucun bruit ne doit être perçu des étages après {heure}.
La pose d'un nouveau panneau suppose [l'avis de l'urbanisme|un croquis coté|l'accord des voisins immédiats].
Le règlement d'immeuble, remis au preneur, compte {n} articles."""),
    'bail_duree': ("Durée|Renouvellement|Congés|Notifications",
                   "la date d'effet|la période triennale|la demande de renouvellement|l'acte signifié|l'élection de domicile|le délai de réflexion|la tacite prolongation|le terme contractuel|le changement d'adresse|le registre des notifications|la remise des clés|l'état des lieux de sortie",
                   """Le bail est consenti pour neuf années entières et consécutives commençant à courir le 1er avril 2016.
Les délais se comptent [de date à date|en jours calendaires].
Une notification faite à l'ancienne adresse [reste valable tant que la nouvelle n'est pas connue|n'interrompt aucun délai].
La sortie des lieux donne lieu à un constat dressé [par les parties|par un tiers choisi en commun].
Le bailleur peut faire visiter les locaux [deux heures par jour ouvrable|le {jour} après-midi] pendant les derniers mois."""),
    'bail_loyer': ("Loyer|Accessoires du loyer|Garanties|Modes de paiement",
                   "le mode de règlement|l'avis d'échéance|le relevé d'identité bancaire|la quittance|l'imputation des paiements|la taxe sur la valeur ajoutée|le prorata du premier mois|le chèque de caution|l'indice de référence|la date de valeur|l'arrondi|le compte séquestre",
                   """Les paiements sont faits par virement, [sans frais pour le bailleur|sur le compte désigné par le gestionnaire].
Tout versement s'impute d'abord sur [les frais|la dette la plus ancienne].
La quittance est adressée [par voie électronique|sur demande] dans les {n} jours.
Si l'indice cesse d'être publié, les parties retiennent [l'indice de substitution|celui qui s'en rapproche le plus].
La taxe est facturée au taux en vigueur à la date de l'échéance."""),
    'bail_entretien': ("Entretien courant|Travaux|Charges récupérables|Assurances",
                       "la vidange du ballon d'eau chaude|le ramonage|la peinture intérieure|le joint de carrelage|la gouttière sur cour|le contrat de dératisation|le détecteur de fumée|la prime d'assurance|la visite de sécurité|le faux plafond|la grille de ventilation|la nuisance sonore du chantier",
                       """Le preneur entretient les lieux en bon état de réparation locative.
Les travaux du bailleur durant plus de vingt et un jours [ouvrent droit à discussion|sont annoncés par lettre].
Le preneur s'assure contre [le vol et l'incendie|le bris de glace|les recours des voisins] et en justifie chaque année.
Un robinet qui fuit est réparé [sans délai|par celui qui l'utilise].
Les charges font l'objet de quatre provisions égales.
Le coût du nettoyage du passage est de {montant} par an, à titre indicatif."""),
    'cession': ("Cession|Sous-location|Garanties du cédant|Fin des relations",
                "le projet d'acte|l'inscription au registre du commerce|la domiciliation d'une société|le prêt de clés|le nantissement|l'identité du repreneur|le dossier de candidature|la convocation du bailleur|l'état d'endettement|le stock restant|la vente du mobilier|l'occupation à titre gratuit",
                """La sous-location, même partielle, est interdite [sauf écrit contraire|hors accord du bailleur].
Le bailleur est appelé à l'acte [quinze jours à l'avance|par lettre recommandée].
Le projet de cession mentionne [le prix|l'activité envisagée|les garanties du repreneur].
La mise en location-gérance est portée à la connaissance du bailleur dans le mois.
Le dossier du candidat comprend [trois bilans|un plan de financement|une attestation d'assurance]."""),
    'faits_salon': ("Les parties|L'exploitation du salon|Les échanges avec le propriétaire|Les incidents",
                    "l'ouverture du dimanche|le recrutement d'une vendeuse|la carte de fin d'année|le rachat du mobilier|la réunion de {mois}|le changement de gestionnaire|le courrier resté sans réponse|la visite du propriétaire|la dégustation du samedi|le stock d'épices|la fréquentation du quai|le devis de peinture",
                    """Les relations sont restées [cordiales|distantes mais correctes] jusqu'à l'hiver 2023.
Mme VASSERENGUE a [relancé le gestionnaire par téléphone|demandé un rendez-vous|écrit au propriétaire] le {date}.
Le chiffre d'affaires de {mois} a [baissé|repris des couleurs|souffert de la météo].
Le gestionnaire a changé d'interlocuteur {n} fois en deux ans.
Le quai a été fermé aux voitures pendant une partie de l'année."""),
    'commandement': ("Le commandement|La bonne foi|Les sommes en cause|Les délais",
                     "le décompte joint à l'acte|la date de signification|le mois de grâce|la mention obligatoire|l'échéancier proposé|la saisine du juge|le calcul des intérêts|la mise en garde préalable|l'acte de l'huissier|le relevé de compte locataire|la bonne foi du locataire|l'imputation du virement",
                     """Le juge peut suspendre les effets d'une clause de résiliation tant que [la résiliation n'est pas constatée par une décision définitive|le débiteur fait des efforts].
Un décompte doit permettre au destinataire de [comprendre ce qu'il doit|vérifier chaque ligne].
La bonne foi s'apprécie [au jour de l'acte|au vu de l'ensemble des échanges].
Des pourparlers ont eu lieu entre {mois} et l'audience.
L'acte a été remis [à une employée|en l'étude] le {date}."""),
    'charges_debat': ("Les charges réclamées|Les travaux|L'impôt foncier|Les justificatifs",
                      "la clé de répartition|le budget prévisionnel|la facture du couvreur|l'honoraire de gestion|l'abonnement d'électricité|la provision trimestrielle|la dépense de l'escalier|le tri entre bailleur et locataire|l'inventaire des charges|le poste divers|l'entretien de la cour|la consommation d'eau",
                      """La loi impose un inventaire précis et limitatif des charges mises au compte du locataire.
Un locataire ne peut contrôler [ce qu'on lui cache|des totaux sans détail].
Le gestionnaire a répondu que les pièces étaient [consultables au bureau|en cours d'archivage].
Une provision n'est pas une dette définitive.
Le poste « divers » passe de {montant} à {montant} sans explication."""),
    'renouvellement': ("Le renouvellement|La valeur locative|Le quartier|Les demandes accessoires",
                       "le plafonnement|la modification du quartier|l'attrait de la rive|le loyer du voisin|la demande de fixation judiciaire|l'intérêt de retard|le mémoire préalable|le droit au maintien|la surface retenue|la moyenne des prix|le bénéfice du salon|l'indemnité d'éviction",
                       """Le loyer renouvelé correspond à la valeur locative, dans les limites fixées par les textes.
La saison touristique a [débuté tard|été courte] et les commerçants s'en plaignent.
Un mémoire a été notifié le {date}.
La surface à prendre en compte est [discutée|celle du bail, selon {nom}].
Le quai a reçu {n} manifestations dans l'année."""),
    'quartier': ("Le quartier|La clientèle|Les accès|L'évolution récente",
                 "l'arrêt de bus|la place de stationnement|le marché du jeudi|la piste cyclable|la passerelle|l'office de tourisme|le banc public|l'éclairage du quai|le sens de circulation|le jardin riverain|la terrasse voisine|le panneau d'orientation|la fréquentation de midi",
                 """Le quai des Tanneurs longe la rivière sur [trois cents mètres|sa rive sud] et relie deux ponts.
Le marché s'étend [le jeudi matin|jusqu'à la passerelle] et attire une clientèle de proximité.
Le stationnement est limité à {n} minutes.
Les commerçants interrogés parlent d'une saison [décevante|plus courte|irrégulière].
Une école de musique a ouvert en {mois} à l'extrémité du quai."""),
    'surfaces': ("Description du local|Mesurage|État d'entretien|Équipements",
                 "le comptoir|le carrelage d'origine|la hauteur sous plafond|la porte vitrée|le radiateur en fonte|la prise de courant|le réduit sous l'escalier|la cave de droite|la cave de gauche|le plan d'architecte|le coefficient retenu|l'angle mort|le conduit bouché",
                 """La mesure a été faite au télémètre, [cloisons déduites|meubles en place].
Le sol de la boutique est [bien conservé|usé près de l'entrée].
La lumière naturelle [manque au fond du local|entre surtout le matin].
La méthode de pondération suivie est celle [des usages locaux|recommandée par la profession].
Une cloison légère, posée par le preneur, sépare la vente du service."""),
    'comparaison': ("Références du voisinage|Éléments retenus|Éléments écartés|Corrections",
                    "la référence n° {n}|le bail du fleuriste|le loyer du libraire|le droit d'entrée|le pas-de-porte|la date de prise d'effet|le local d'angle|la fixation amiable|le commerce de bouche|la vitrine double|le bail dérogatoire|l'activité concurrente",
                    """Seules les références de moins de cinq ans ont été conservées.
Un loyer amiable est [plus parlant qu'un loyer judiciaire|corrigé à la baisse lorsque l'emplacement est meilleur].
{nom} propose {n} autres références, [toutes situées hors du quai|dont deux sont anciennes].
Les prix sont exprimés hors taxes et hors charges, au mètre carré pondéré."""),
    'comptes_immeuble': ("Présentation du compte|Dépenses de l'année|Provisions appelées|Observations",
                         "l'entretien de la minuterie|la vidange des fosses|l'assurance de l'immeuble|le nettoyage du hall|l'eau froide|la réparation du portail|l'honoraire de gérance|la désinsectisation|le remplacement d'une ampoule|le contrat de l'interphone|la fourniture de sacs|le déneigement",
                         """Le compte est arrêté au 31 décembre de l'exercice.
Les provisions ont été appelées [en quatre fois|avec un mois de décalage].
Les tantièmes du lot commercial n'ont pas changé depuis l'origine.
Les factures sont classées par fournisseur puis par date.
Un double du relevé d'eau est conservé au bureau du gestionnaire."""),
    # ---- DOS-N02, licenciement et heures supplémentaires
    'carriere': ("Le parcours de la salariée|L'entreprise|L'organisation des expéditions|La fin du contrat",
                 "le planning des quais|la formation du cariste|le bordereau de départ|le tour de garde|l'entretien annuel|la délégation de signature|l'outil de gestion des stocks|le bureau vitré|le remplacement d'un collègue|la pesée des camions|le transporteur du soir|l'inventaire de juin",
                 """La salariée a reçu des appréciations [élogieuses|sans réserve] jusqu'en 2021.
L'entreprise fabrique des boîtes pliantes et des caisses en carton ondulé.
Le service comptait {n} personnes au début de l'année.
Les expéditions sont plus nombreuses en {mois}, avant les fêtes.
Deux départs n'ont pas été remplacés sur le quai n° 2."""),
    'heures': ("Les horaires réels|Le décompte|La charge de la preuve|Les contreparties",
               "l'agenda papier|le tableau hebdomadaire|le relevé de téléphone|le message matinal|la pause du midi|le badge d'entrée|le repos compensateur|la semaine de pointe|l'ouverture du portail|le trajet entre les deux sites|l'heure de fin|le bulletin de paie de {mois}",
               """Le salarié présente des éléments suffisamment précis, l'employeur répond avec ses propres relevés.
Le bulletin de {mois} [ne mentionne aucune majoration|porte cent cinquante et une heures et soixante-sept centièmes].
Le portail s'ouvrait [au passage du premier camion|avant l'arrivée des bureaux].
La pause durait [vingt minutes|le temps d'un café] les jours de forte activité.
Personne n'a demandé la correction des horaires avant le {date}."""),
    'rupture': ("Les griefs|La procédure de licenciement|Les conséquences financières|La vie dans l'entreprise",
                "la convocation|le témoignage d'un cariste|le client mécontent|la fiche de poste|la consigne de chargement|le compte rendu de l'entretien|le contrôle du chauffeur|la remise du matériel|le certificat de travail|la mise à pied|l'étiquette de destination|la réclamation du transporteur",
                """Le doute profite au salarié.
L'entretien a duré [moins d'un quart d'heure|une demi-heure] et {nom} y assistait.
Le client a été livré [avec retard|en deux fois] et a adressé une réclamation le {date}.
La procédure a été engagée en {mois}, [après un changement de direction|au retour des congés].
Le chauffeur a signé le bordereau [sans vérifier la destination|à {heure}]."""),
    'sante': ("La santé au travail|Les alertes|Les arrêts|Le climat du service",
              "la visite de reprise|l'arrêt de travail de {mois}|le courriel d'alerte|la réunion du comité social|la fatigue signalée|le registre des dangers|la cellule d'écoute|le changement d'horaires|la question posée par l'élu|la prescription médicale|l'aménagement du poste|la pression du soir",
              """L'employeur doit prendre les mesures nécessaires pour protéger la santé de ses salariés.
Une élue a interrogé la direction [en {mois}|lors de la réunion du {date}].
La salariée a consulté son médecin traitant {n} fois dans l'année.
Le registre des dangers [n'a pas été mis à jour|ne mentionne pas le service des expéditions].
Un collègue a changé de service [pour raisons de santé|à sa demande]."""),
    'procedure_prud': ("Rappel de la procédure|Les demandes|Les pièces|Les frais",
                       "la conciliation|le renvoi de {mois}|la communication de pièces|la note en délibéré|la composition de la section|le calendrier fixé par le conseiller|la demande reconventionnelle|le timbre fiscal|l'appel incident|la constitution d'avocat|la jonction|le bordereau récapitulatif",
                       """Les parties ont été entendues en leurs explications.
Un renvoi a été accordé [à la demande de {nom}|pour permettre une réplique].
Les pièces ont été communiquées [en deux envois|le {date}].
La clôture est intervenue après un dernier échange d'écritures.
Le dossier a été plaidé en {n} minutes."""),
    'accord_temps': ("Champ d'application|Durée du travail|Décompte|Suivi et révision",
                     "le compte épargne-temps|la commission de suivi|le jour de pont|l'équipe de suppléance|la modulation|la planification mensuelle|le délai de prévenance|le relevé individuel|le jour de repos|la période de référence|l'astreinte|l'horaire collectif|le salarié à temps partiel",
                     """L'accord s'applique aux deux sites, [à l'exception des stagiaires|y compris aux intérimaires].
La période de référence court du 1er janvier au 31 décembre.
Le planning est affiché {n} jours à l'avance.
La commission se réunit [deux fois l'an|à la demande de deux de ses membres].
Un jour de repos non pris est [reporté jusqu'au {n} du mois|versé au compte individuel].
L'accord est conclu pour une durée indéterminée et peut être révisé."""),
    'badges': ("Relevé hebdomadaire|Suite du relevé|Observations du chef de quai",
               "le badge de remplacement|le lecteur du quai 1|le lecteur du vestiaire|le carnet du gardien|l'horloge du hall|le portillon|la feuille d'équipe|le bon de sortie|la clé du bureau|le tampon encreur|le registre du dimanche",
               """Badge oublié, [entrée ouverte par le gardien|heure notée de mémoire].
Équipe complétée par {n} intérimaires.
Camion en retard, quai fermé à {heure}.
Horloge avancée de [quatre|sept] minutes, corrigé le lendemain.
Journée courte, [inventaire|pont|panne d'électricité]."""),
    'zeit': ("Grundsätze|Zuständigkeit|Anwendung im Betrieb",
             "der Schichtplan|die Gleitzeit|das Arbeitszeitkonto|die Rufbereitschaft|der Urlaubsantrag|die Pausenregelung|der Vertretungsplan|die Teilzeitvereinbarung|die Dienstreise|der Feiertagsdienst|die Einarbeitung|das Diensthandy",
             """Die Arbeitszeit beginnt mit dem Einstempeln am Terminal.
Pausen werden nicht auf die Arbeitszeit angerechnet.
Der Schichtplan hängt spätestens {n} Tage vorher aus.
Reisezeiten gelten [nur teilweise als Arbeitszeit|nach Absprache als Arbeitszeit].
Ein Guthaben von mehr als {n} Stunden wird der Leitung gemeldet."""),
    'disziplin': ("Verfahren|Dokumentation|Beteiligung der Leitung",
                  "die Abmahnung|das Personalgespräch|die Anhörung|der Verhaltenskodex|die Personalakte|das Protokoll|die Beschwerdestelle|der Vertrauensmann|die Versetzung|der Zugang zum Lager|die Schweigepflicht|das Hinweisgebersystem",
                  """Eine Abmahnung nennt den Vorfall, das Datum und die erwartete Änderung.
Das Gespräch findet [unter vier Augen|im Beisein einer Vertrauensperson] statt.
Vorwürfe werden zeitnah geprüft und nicht gesammelt.
Die Personalakte kann nach Anmeldung eingesehen werden.
Die Leitung berichtet einmal im Jahr über die Zahl der Verfahren."""),
}
THEMES.update({
    # ---- DOS-N03, projet informatique
    'projet': ("Objet|Documents du contrat|Organisation|Interlocuteurs",
               "le comité de pilotage|l'atelier de conception|la note de cadrage|le compte rendu hebdomadaire|le chef de projet du client|la salle de travail|l'espace de partage|le glossaire|la liste des participants|le plan de communication|la charte de nommage|le référent métier",
               """Le comité se réunit [le premier {jour} du mois|toutes les trois semaines].
Le compte rendu est réputé exact s'il n'est pas contesté sous {n} jours.
Chaque atelier donne lieu à une fiche [validée par le référent|versée dans l'espace de partage].
Le client désigne un interlocuteur unique [pour toute la durée du projet|par direction].
Les parties se doivent une information loyale et régulière.
Un changement d'interlocuteur est annoncé [par courriel|en comité]."""),
    'calendrier': ("Calendrier|Jalons|Retards|Suivi des délais",
                   "le jalon n° {n}|la livraison intermédiaire|le planning détaillé|le chemin critique|la réunion de lancement|le report d'une semaine|la réserve de temps|la période des congés|la bascule du week-end|le retard d'un tiers|la phase de paramétrage|le tableau de suivi",
                   """Le planning est tenu à jour [chaque {jour}|avant chaque comité].
Un jalon est atteint lorsque les fiches correspondantes sont signées.
Les délais sont suspendus pendant la fermeture annuelle de la filature.
Un retard prévisible est signalé [dès qu'il est connu|au plus tard en comité].
La période de {mois} est réputée peu favorable à une bascule."""),
    'prix_it': ("Prix|Facturation|Demandes complémentaires|Paiement",
                "l'acompte|la facture de {mois}|le bon de commande|le taux journalier|la demande d'évolution|le devis complémentaire|l'échéance de fin de mois|la retenue|l'avoir|le remboursement des billets de train|la révision du tarif|le budget initial",
                """Les factures sont payables à trente jours fin de mois.
Une demande d'évolution est chiffrée [sous {n} jours|avant tout commencement].
Le taux journalier figure dans le tableau des profils.
Une facture contestée est payée pour la partie non contestée.
Aucun travail supplémentaire n'est commencé sans accord écrit."""),
    'recette': ("Vérifications|Recette|Anomalies|Mise en service",
                "le cahier de tests|le scénario de commande|le jeu de données d'essai|la fiche de test|la réunion de bilan|le niveau de gravité|la correction livrée|la contre-visite|l'environnement de recette|la signature du procès-verbal|la date de livraison|la liste des réserves",
                """Les tests sont exécutés par les utilisateurs du client, assistés du prestataire.
Une anomalie est décrite par [une copie d'écran|un scénario reproductible].
Les corrections sont livrées [chaque {jour}|par lots].
Le cahier de tests compte {n} scénarios principaux.
Une correction peut en gâter une autre ; les tests sont alors repris."""),
    'garanties_it': ("Garanties|Responsabilité|Sécurité|Fin des relations",
                     "l'obligation de conseil|la sauvegarde quotidienne|le mot de passe d'administration|l'assurance professionnelle|la confidentialité|le recours à un sous-traitant|la force majeure|la réversibilité|le transfert de compétences|la notification d'un incident|la clause de sauvegarde|la mise en garde écrite",
                     """Le prestataire met en garde le client lorsqu'une demande lui paraît déraisonnable.
Les parties gardent confidentielles les informations échangées [pendant cinq ans|sans limite de durée].
Un sous-traitant ne peut être employé qu'après [information du client|agrément écrit].
Chaque partie sauvegarde ses propres postes de travail.
Un incident de sécurité est signalé dans les {n} heures."""),
    'fonctions': ("Besoins exprimés|Règles de gestion|Écrans attendus|Cas particuliers",
                  "la fiche de coloris|le bon de préparation|l'étiquette de bobine|le tarif par client|la remise de fin d'année|le retour de marchandise|la commande urgente|l'édition du bon de livraison|le rapprochement des paiements|la traçabilité du lot|le seuil de réapprovisionnement|l'écran d'accueil|le compte du représentant",
                  """L'utilisateur doit pouvoir [annuler sa saisie|revenir en arrière|imprimer sans changer d'écran].
Les prix sont affichés [hors taxes|dans la monnaie du client].
Une bobine est identifiée par son lot, sa grosseur et son coloris.
Les droits d'accès sont gérés par profil.
Une remise supérieure à {n} % demande l'accord du responsable commercial.
Le représentant ne voit que ses propres clients."""),
    'environnement_it': ("Matériel|Réseau|Installation|Postes de travail",
                         "le serveur de secours|le commutateur de l'atelier|la licence d'essai|le poste de l'expédition|l'imprimante d'étiquettes|le lecteur portatif|le journal du système|la liaison entre les ateliers|le certificat de sécurité|la mise à jour nocturne|le compte de service|la copie de démonstration",
                         """L'expert s'est fait remettre les journaux du système sur un support scellé.
La liaison entre les ateliers [est stable|a été interrompue {n} fois en {mois}].
Le poste de l'expédition [est ancien mais suffisant|a été remplacé].
Les mises à jour ont été installées [de nuit|le {date}].
Un accès en lecture a été ouvert à chacune des parties."""),
    'anomalies': ("Registre des anomalies|Anomalies rejouées|Observations de l'expert",
                  "l'anomalie n° {n}|la fiche en double|le classement par gravité|la date de signalement|le message d'erreur|la correction annoncée|l'écran figé|le total erroné|le document vide|la lenteur du matin|le champ obligatoire|le tri alphabétique",
                  """Chaque anomalie a été rejouée [en présence des parties|deux fois].
Le registre tenu par le client et celui du prestataire [divergent sur quelques lignes|ne portent pas les mêmes numéros].
Une anomalie corrigée puis réapparue est comptée une seule fois.
Le message d'erreur renvoie à [un paramètre manquant|un droit d'accès].
Les fiches fermées sans explication ont été relues une à une."""),
    'donnees': ("Reprise de l'existant|Qualité des fichiers|Contrôles",
                "le fichier des fournisseurs|le code article|l'adresse de livraison|le champ libre|la table de correspondance|l'historique des ventes|le contrôle par sondage|le chargement à blanc|la fiche inactive|le format de date|l'encodage des accents|la somme de contrôle",
                """Un chargement à blanc a eu lieu en {mois}, [sans compte rendu|avec {n} rejets].
La table de correspondance a été [complétée à la main|modifiée {n} fois].
Les adresses incomplètes ont été [signalées|laissées en l'état].
L'expert a procédé par sondage sur {n} fiches.
Le format des dates différait d'un fichier à l'autre."""),
    'prejudice_it': ("Coûts exposés|Pertes invoquées|Méthode|Avis",
                     "le temps passé par les équipes|l'heure de formation|le client perdu|la facture émise en retard|la double saisie|la location de matériel|l'intérimaire de {mois}|la remise consentie|le coût de la licence|la marge perdue|le frais de déplacement|l'avantage conservé",
                     """Seuls les coûts justifiés par une pièce ont été retenus.
Le temps passé a été reconstitué [d'après les agendas|avec un abattement de {n} %].
Un client a été perdu, [sans lien démontré avec le logiciel|pour un motif de prix].
Les heures de formation n'ont servi à rien si le logiciel n'est pas utilisé.
La somme de {montant} est écartée, faute de justificatif."""),
    'defense_it': ("Les faits vus par le prestataire|La réception|Le comportement du client|Les comptes",
                   "la validation d'atelier|la demande de dernière minute|l'absence du référent métier|le silence du client|la liste de souhaits|la disponibilité des utilisateurs|la formation refusée|l'usage du logiciel|la facture impayée|la réunion annulée|le devoir de collaboration|l'avertissement du {date}",
                   """Un projet de cette nature suppose l'engagement du client.
Les utilisateurs [n'étaient pas disponibles|ont découvert l'outil tardivement].
{nom} a demandé {n} évolutions en cours de route.
Le client ne peut se plaindre d'un choix qu'il a lui-même arrêté.
Les alertes figurent dans les comptes rendus de {mois}."""),
    'subscription': ("Orders and fees|Authorised users|Records",
                     "the order form|the renewal notice|the user account|the support desk|the invoicing contact|the usage report|the training session|the test environment|the price list|the purchase order|the billing cycle|the password policy",
                     """Each user account is personal and is not shared.
Fees are stated in euros and exclude taxes.
The support desk answers from eight to six on working days.
An order form binds the parties once it is signed by both.
Additional users are charged [pro rata|from the first day of the month].
The usage report is available [every {n} days|on the administration page]."""),
    'service': ("Service description|Security|Incidents",
                "the status page|the incident ticket|the maintenance notice|the encryption key|the audit report|the response time|the monitoring tool|the recovery plan|the access log|the software update|the integration interface|the retention schedule",
                """Maintenance is carried out [at night|on Sundays] and announced {n} days ahead.
An incident ticket is closed when the customer confirms that the fault is gone.
The supplier runs a recovery exercise every {n} months.
Access logs are shown to the customer on request.
An update may change the look of a screen without notice."""),
    # ---- DOS-N04, accident corporel
    'circonstances': ("Les circonstances|Le trajet|Les constatations|Les témoins",
                      "la trace de freinage|le virage|la visibilité du soir|le panneau de limitation|le débris de carénage|l'état de la chaussée|le croquis des gendarmes|le phare de la motocyclette|la position du véhicule|l'accotement|la barrière du champ|la dépanneuse",
                      """La chaussée était [sèche|légèrement humide] et la nuit tombait.
Les gendarmes ont dressé un croquis [coté|complété le lendemain].
La circulation a été rétablie à {heure}.
Un conducteur s'est arrêté pour prévenir les secours.
Le poids lourd avait quitté [un entrepôt|une aire de repos] dans l'après-midi."""),
    'antecedents': ("Identité et situation|Antécédents|Documents médicaux remis|Récit du blessé",
                    "le carnet de vaccination|la radiographie|le certificat initial|la lettre du chirurgien|l'ordonnance de {mois}|le compte rendu de scanner|le traitement antalgique|la semelle orthopédique|l'arrêt de travail|le rendez-vous manqué|la photographie de la cicatrice|le bilan sanguin",
                    """Le blessé s'exprime clairement et ne grossit pas ses plaintes.
Les images ont été relues [par l'expert|avec le médecin conseil de l'assurance].
Une consultation a eu lieu le {date}, sans suite.
Le certificat initial [est succinct|a été complété en {mois}].
Il vit en couple et a deux enfants d'âge scolaire."""),
    'examen': ("Examen général|Examen du membre inférieur|Examen psychique|Examen de la marche",
               "l'accroupissement|la montée des marches|l'appui sur la pointe|la sensibilité du pied|le tour de cuisse|la cicatrice de la jambe|l'équilibre les yeux fermés|la rotation de la hanche|la douleur à la pression|le port de charge|la position assise prolongée|le chaussage",
               """L'examen a duré [plus d'une heure|quarante minutes] et n'a pas été interrompu.
Le tour de cuisse diffère de {n} millimètres entre les deux côtés.
La cicatrice est [souple|un peu creuse], de teinte plus claire.
Le blessé se déshabille [lentement|en s'appuyant au mur].
Les deux médecins conseils ont pu refaire les gestes."""),
    'postes_prejudice': ("Discussion médico-légale|Postes temporaires|Postes permanents|Avis sur les soins à venir",
                         "la gêne temporaire|l'aide apportée par les proches|le préjudice esthétique|la dépense de santé future|la fatigue de fin de journée|le retentissement professionnel|la vie intime|le renouvellement de la canne|la cure thermale|l'aggravation possible|le lien avec l'accident|la date retenue",
                         """Chaque poste est discuté séparément pour éviter un double compte.
Les médecins conseils [ont approuvé la méthode|ont fait valoir deux remarques].
Les soins à venir comprennent [des séances d'entretien|une consultation annuelle].
L'aggravation reste possible et ouvrirait un nouvel examen.
Les périodes d'hospitalisation sont comptées à part."""),
    'droit_victime': ("Le droit à réparation|Les fautes alléguées|La procédure d'offre|L'appel en cause",
                      "la loi applicable|la faute de conduite|l'intervention de la caisse|la garantie de l'assureur étranger|la qualité de conducteur|le procès-verbal de synthèse|la mise en cause|le représentant en France|la preuve du choc|la demande d'expertise|la note technique|la priorité de passage",
                      """Seule une faute prouvée du conducteur victime peut réduire son droit.
Le doute sur les circonstances profite à la victime.
L'assureur du pays d'immatriculation est représenté en France.
La caisse a été [appelée en la cause|informée de l'instance].
L'enquête a été classée en {mois}."""),
    'gains': ("Les pertes de revenus|Les frais|L'avenir professionnel|Les aides",
              "l'indemnité journalière|le bulletin de salaire|la prime de panier|le frais de taxi|la facture de pharmacie|le reclassement|la retraite|le bilan de compétences|la franchise médicale|le logement adapté|la perte de chance|le barème de capitalisation",
              """Les revenus antérieurs s'apprécient sur les trois dernières années.
Les indemnités de la caisse viennent en déduction.
Les frais de taxi s'élèvent à {montant} sur la période.
Le barème retenu est [le plus récent|celui que la cour applique d'ordinaire].
La perte de droits à la retraite n'est pas indemnisée deux fois."""),
    'proches': ("La vie quotidienne|Les loisirs|Les proches|La somme demandée",
                "le potager|la sortie en famille|le devoir des enfants|le voyage annulé|l'entretien de la maison|la photographie de l'équipe|la solitude|le sommeil du couple|la voiture familiale|l'anniversaire de {mois}|la randonnée d'été|le témoignage d'un ami",
                """Les enfants [posent des questions|aident comme ils peuvent].
Un ami atteste avoir vu le couple changer.
La maison a été entretenue par [un voisin|la famille] pendant plusieurs mois.
Il ne se rend plus aux matchs, même en spectateur.
La famille a renoncé à un séjour prévu en {mois}."""),
    'offre': ("L'offre|La critique des demandes|Les provisions|Les modalités",
              "la quittance subrogative|le barème de l'assureur|la provision versée|la demande excessive|le justificatif manquant|le point d'indice|la rente|le chiffrage du médecin conseil|le frais non remboursé|le poste réservé|la capitalisation|la note d'honoraires",
              """L'assureur ne conteste pas le principe d'une indemnisation, seulement son étendue.
Une demande doit être appuyée par une pièce et non par une impression.
Le chiffrage est fait poste par poste, [dans l'ordre habituel|sous réserve des débours].
Les provisions s'imputent sur l'indemnité finale.
La somme de {montant} est acceptée pour les frais divers."""),
    'hospi': ("Transmissions|Prescriptions|Surveillance|Examens",
              "le pansement|la perfusion|le drain|l'attelle|la glace|le bilan du matin|la mobilisation|le repas|la toilette au lit|le lever au fauteuil|l'antalgique|la radio de contrôle|le bas de contention",
              """Nuit calme, [s'est rendormi à {heure}|une plainte à {heure}].
Température normale au contrôle de {heure}.
Appétit [faible|correct], boit suffisamment.
Mange seul, demande des nouvelles de sa moto.
Kinésithérapeute passé à {heure}, exercices simples.
Changement de chambre fait dans l'après-midi."""),
    'domicile': ("Visite du logement|Gestes quotidiens|Méthode|Entourage",
                 "l'entrée|le seuil de la terrasse|la hauteur des prises|le lavabo|la penderie|le garage|la rampe existante|le lit conjugal|le tapis du couloir|la machine à laver|l'allée en gravier|la porte de la cave",
                 """La visite a duré [une matinée|deux heures] en présence du couple.
Le couloir mesure {n} décimètres de large et un fauteuil y passe [de justesse|sans gêne].
Les gestes ont été observés, et non seulement racontés.
Le gravier de l'allée [fatigue|gêne la canne].
Une barre d'appui a été posée [par un voisin|sans autorisation du propriétaire]."""),
    'equipements': ("Équipements proposés|Prix et renouvellement|Essais réalisés",
                    "le siège de travail|la pince de préhension|le tabouret réglable|la barre d'appui|le coussin|la rampe amovible|l'essai en magasin|le devis du fournisseur|la garantie|la durée de vie|le frais de pose|la reprise de l'ancien matériel",
                    """Les prix proviennent de deux fournisseurs et sont toutes taxes comprises.
Un essai a été fait [en magasin|au domicile] avant chaque proposition.
La durée de vie retenue est celle du fabricant.
Un matériel peu utilisé [n'est pas proposé|est signalé comme facultatif].
Le frais de pose est compris, sauf mention contraire."""),
    'tapahtuma': ("Tapahtuman kulku|Havainnot|Kuulemiset",
                  "tien pinta|ajovalojen asento|jarrutusjälki|kuorman kiinnitys|tachografin levy|valokuva kaarteesta|liikennemerkki|silminnäkijän kertomus|hinausauton kuitti|tuulilasin vaurio|kuljettajan puhelin|reittisuunnitelma",
                  """Ilta oli hämärä ja tie kapea.
Kuljettaja jäi paikalle ja soitti apua.
Paikalle saapui kaksi partiota.
Ajoneuvo siirrettiin tien sivuun kello {n}.
Piirros laadittiin mittausten perusteella.
Kuorma oli sidottu ohjeiden mukaan."""),
    'vakuutus': ("Vakuutuksen ehdot|Korvauskäsittely|Yhteydenpito",
                 "vakuutuskirja|vahinkoilmoitus|korvaushakemus|edustajan valtakirja|lääkärinlausunto|käsittelyaika|maksuerä|ranskankielinen käännös|asiakirjaluettelo|yhteyshenkilö|ennakkomaksu|arkistonumero",
                 """Korvausasiaa hoitaa yhtiön ulkomaanosasto.
Hakemukseen liitetään kuitit alkuperäisinä.
Yhtiö vastaa kirjeisiin {n} päivän kuluessa.
Edustaja Ranskassa toimii yhtiön lukuun.
Käsittely keskeytyy, jos asiakirjoja puuttuu."""),
    'suministro': ("Pedidos y pagos|Territorio|Información",
                   "el pedido mensual|la factura del proveedor|el almacén central|el calendario de entregas|la tarifa vigente|el depósito inicial|el informe de ventas|la muestra gratuita|el plazo de pago|la devolución de sacos|la cuenta bancaria|la zona asignada",
                   """Los pedidos se cursan antes del día {n} de cada mes.
El café se entrega en sacos cerrados y etiquetados.
Las facturas se pagan por transferencia.
El informe de ventas se remite [cada trimestre|junto con el pago].
Los precios pueden revisarse [en enero|cuando suba la materia prima]."""),
    'imagen': ("Imagen de marca|Formación|Controles",
               "el rótulo exterior|la taza de la marca|el manual de imagen|el uniforme|la visita de control|la carta de bebidas|la campaña de otoño|la formación inicial|la máquina de café|la música ambiental|el escaparate|la fotografía del local",
               """El personal recibe una formación de {n} horas.
El rótulo se instala según el manual y con permiso del propietario del edificio.
La carta incluye al menos {n} cafés de la marca.
Las visitas de control se anuncian [la víspera|con una semana de antelación].
La marca puede utilizar fotografías del local en su publicidad."""),
})

# Tableaux de remplissage : (titre, en-têtes, libellés, colonnes). Une colonne : ('eur', bas, haut), ('n', bas, haut), ('pct', bas, haut), ('mot', 'a|b').
TABLES = {
    'comparaison': [
        ('Références examinées', 'Commerce | Surface pondérée en m² | Loyer annuel en euros', "Librairie du passage|Opticien|Boulangerie de l'angle|Agence de voyages|Salon de coiffure|Caviste|Magasin de jouets|Bijouterie|Photographe|Épicerie de nuit|Toiletteur|Galerie de peinture|Mercerie", [('n', 24, 160), ('eur', 7000, 58000)]),
        ("Dates d'effet des baux comparés", "Commerce | Année d'effet | Nature du loyer", "Librairie du passage|Opticien|Agence de voyages|Caviste|Magasin de jouets|Bijouterie|Photographe|Toiletteur|Mercerie|Glacier", [('n', 2017, 2024), ('mot', 'amiable|judiciaire|renouvelé')])],
    'comptes_immeuble': [
        ("Dépenses de l'exercice", 'Poste | Dépense totale | Part du lot', "Eau froide|Électricité du hall|Ménage de l'escalier|Assurance de l'immeuble|Interphone|Désinsectisation|Sacs et produits|Portail|Honoraires de gérance|Petites réparations|Minuterie|Vidange", [('eur', 160, 5200), ('eur', 30, 940)]),
        ('Provisions appelées', 'Trimestre | Montant appelé | Date de paiement', 'Premier trimestre|Deuxième trimestre|Troisième trimestre|Quatrième trimestre|Appel complémentaire|Avance de trésorerie', [('eur', 420, 1900), ('mot', 'dans les délais|avec dix jours de retard|sur relance|par compensation')])],
    'badges': [
        ('Relevé de la semaine', 'Jour | Entrée et sortie | Durée', 'Lundi|Mardi|Mercredi|Jeudi|Vendredi|Samedi', [('mot', '6 h 02 - 18 h 47|5 h 41 - 19 h 10|7 h 15 - 17 h 30|5 h 36 - 18 h 05|6 h 28 - 19 h 22|sortie non lue|8 h 00 - 16 h 45'), ('mot', '9 h 15|10 h 40|11 h 25|12 h 05|8 h 30|non calculée')]),
        ("Passages au portillon de l'équipe", 'Agent | Passages | Observation', 'Agent 07|Agent 12|Agent 15|Agent 18|Agent 21|Agent 26|Agent 33|Agent 40|Agent 44', [('n', 2, 38), ('mot', 'conforme|badge prêté|manque une sortie|intérimaire')])],
    'anomalies': [
        ('Extrait du registre', 'Référence et objet | Gravité | État', "Arrondi du total|Tri des adresses|Couleur du bouton|Double envoi d'un bon|Date au format étranger|Lenteur de la liste|Remise non reprise|Titre tronqué|Recherche sans résultat|Impression sur deux pages|Accent perdu|Menu inactif|Unité absente", [('mot', 'mineure|majeure|mineure|gênante'), ('mot', 'corrigée|ouverte|abandonnée|en test')])],
    'prejudice_it': [
        ('Heures déclarées par service', 'Service | Heures | Coût retenu', 'Comptabilité|Expéditions|Achats|Commerce|Atelier de teinture|Atelier de filature|Direction|Informatique|Accueil|Magasin', [('n', 12, 420), ('eur', 380, 15800)])],
    'equipements': [
        ('Matériel examiné', 'Équipement | Prix | Renouvellement', "Tabouret de cuisine|Pince de préhension|Coussin d'assise|Canne réglable|Barre d'appui coudée|Rampe amovible|Planche de transfert|Siège de travail|Enfile-chaussettes|Lampe à détecteur|Matelas adapté|Chariot de courses", [('eur', 14, 1900), ('mot', '3 ans|5 ans|10 ans|sans objet')])],
}

# ------------------------------------------------------------------------------------------------ les longs documents
# plan : (page de début, titre, thèmes) ; faits : page -> blocs écrits à la main (réponses et faits voisins trompeurs) ; un bloc est un paragraphe ou un tableau (liste de lignes).
ACCORD = {
    'pages': 36, 'registre': 'contrat', 'noms': ["l'employeur"], 'jumeau': 'accord',
    'plan': [(2, 'CHAPITRE 1 - CHAMP ET DURÉE', ['accord_temps']), (12, 'CHAPITRE 2 - HEURES SUPPLÉMENTAIRES', ['accord_temps', 'heures']), (22, 'CHAPITRE 3 - FORFAIT EN JOURS', ['accord_temps']), (31, 'CHAPITRE 4 - SUIVI DE L\'ACCORD', ['accord_temps', 'sante'])]}
CDC = {
    'pages': 42, 'registre': 'contrat', 'noms': ['la filature'], 'jumeau': 'cdc',
    'plan': [(2, '1. CONTEXTE DE LA FILATURE', ['projet', 'fonctions']), (10, '2. VENTES ET EXPÉDITIONS', ['fonctions']), (20, '3. STOCKS ET ATELIERS', ['fonctions', 'donnees']), (30, '4. PERFORMANCES ET EXPLOITATION', ['environnement_it', 'fonctions'])]}
ACCORD_COMMUN = {9: ["Le travail de nuit commence à vingt et une heures et finit à six heures."],
                 33: ["Un entretien annuel porte sur la charge de travail de chaque salarié au forfait. À défaut d'entretien, le salarié peut saisir la commission de suivi."]}
CDC_COMMUN = {7: ["La filature travaille avec trois ateliers, un magasin de fils et un réseau de quatorze représentants."],
              17: ["Une commande peut être expédiée en plusieurs fois, chaque départ donnant lieu à son propre bon."],
              27: ["Les pertes de teinture sont déclarées par atelier et par lot."],
              38: ["Une copie complète des données est faite chaque nuit et conservée hors du site."]}
LONGS = [
    # ================================ DOS-N01
    {'dossier': 'DOS-N01', 'chemin': 'Bail/Bail commercial du 14 mars 2016.pdf', 'date': '2016-03-14', 'pages': 62, 'registre': 'contrat', 'noms': ['le gestionnaire'],
     'entete': ['BAIL COMMERCIAL', 'Entre la SCI TOURNELOUP-RIVAGE, représentée par M. Fulgence TOURNELOUP, bailleur', 'et la SARL MAISON PERCEFORÊT, représentée par Mme Odeline VASSERENGUE, preneur', 'Locaux situés 12 quai des Tanneurs à Vaubrizelle'],
     'plan': [(2, 'TITRE I - DÉSIGNATION ET DESTINATION', ['bail_lieux']), (11, 'TITRE II - DURÉE ET CONGÉS', ['bail_duree']), (20, 'TITRE III - LOYER ET ACCESSOIRES', ['bail_loyer']), (33, 'TITRE IV - CHARGES, TRAVAUX ET ENTRETIEN', ['bail_entretien']),
              (46, 'TITRE V - CESSION ET SOUS-LOCATION', ['cession']), (53, 'TITRE VI - RÉSILIATION', ['bail_duree', 'cession']), (58, 'ANNEXES', ['bail_lieux', 'bail_entretien'])],
     'faits': {4: ["Les locaux loués comprennent une boutique de 86 mètres carrés au rez-de-chaussée, une réserve de 31 mètres carrés et deux caves voûtées."],
               7: ["Le preneur ne pourra exercer dans les lieux que l'activité de salon de thé, de vente d'épices et de petite restauration froide."],
               8: ["Toute cuisson nécessitant une extraction vers l'extérieur est interdite."],
               14: ["Le congé doit être donné par acte de commissaire de justice au moins six mois avant la fin de la période triennale."],
               16: ["Le preneur renonce à donner congé à l'issue de la première période triennale."],
               22: ["Le loyer annuel de base est fixé à 38 400 euros hors taxes et hors charges."],
               24: ["Le loyer est payable par trimestre et d'avance, le premier jour ouvré de chaque trimestre civil."],
               26: ["Le loyer varie chaque année au 1er avril selon l'indice des loyers commerciaux, sans que la hausse puisse dépasser 3 % par an."],
               28: ["Le dépôt de garantie, égal à un trimestre de loyer, soit 9 600 euros, ne porte pas intérêt."],
               30: ["À défaut de paiement à l'échéance, une majoration forfaitaire de 10 % s'ajoute de plein droit aux sommes dues."],
               35: ["Les grosses réparations visées à l'article 606 du code civil restent à la charge exclusive du bailleur."],
               37: ["Par exception, le remplacement de la devanture et de son rideau métallique est supporté par le preneur, même en cas de vétusté."],
               39: ["La taxe foncière est remboursée par le preneur à hauteur de 40 %, sur présentation de l'avis d'imposition."],
               43: ["Les embellissements réalisés par le preneur restent acquis au bailleur sans indemnité à la fin de la jouissance."],
               48: ["Toute cession du bail suppose l'agrément écrit du bailleur, sauf au profit de l'acquéreur du fonds de commerce."],
               50: ["Le cédant demeure garant solidaire du cessionnaire pendant trois ans à compter de la cession."],
               55: ["Le bail sera résilié de plein droit un mois après un commandement de payer resté infructueux."],
               56: ["Les mêmes effets s'attachent à la fermeture du commerce pendant plus de quarante-cinq jours consécutifs."],
               60: ["ANNEXE 2. État des lieux d'entrée : le plancher de la réserve présente un affaissement de deux centimètres près de l'évier."]}},
    {'dossier': 'DOS-N01', 'chemin': 'Procédure/Conclusions récapitulatives n° 2 du preneur.pdf', 'date': '2025-05-12', 'pages': 54, 'registre': 'conclusions', 'noms': ['le bailleur', 'le gestionnaire', 'M. TOURNELOUP'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VAUBRIZELLE', 'CONCLUSIONS RÉCAPITULATIVES N° 2', 'POUR la SARL MAISON PERCEFORÊT, par Me Isaure QUINTREVAL', 'CONTRE la SCI TOURNELOUP-RIVAGE, par Me Octave BRISSANDEUIL'],
     'plan': [(2, 'FAITS', ['faits_salon']), (10, 'PROCÉDURE', ['commandement', 'faits_salon']), (15, 'DISCUSSION - I. LE COMMANDEMENT', ['commandement']), (27, 'DISCUSSION - II. LES CHARGES', ['charges_debat']),
              (37, 'DISCUSSION - III. LE LOYER RENOUVELÉ', ['renouvellement']), (45, 'DISCUSSION - IV. LE PRÉJUDICE', ['faits_salon', 'commandement']), (51, 'PAR CES MOTIFS', ['commandement', 'charges_debat'])],
     'faits': {5: ["La société exploite son salon de thé quai des Tanneurs depuis le 1er avril 2016 et emploie sept personnes."],
               8: ["En novembre 2023, une infiltration venue de l'étage a détruit le stock de thés entreposé dans la réserve."],
               17: ["Le commandement du 12 février 2024 réclame 27 318 euros sans dire à quels trimestres cette somme se rapporte."],
               19: ["Dans le mois qui a suivi, la locataire a réglé 19 000 euros par deux virements que le bailleur passe sous silence."],
               22: ["La clause résolutoire ne peut jouer dès lors que le bailleur a lui-même encaissé les loyers sans réserve pendant quatorze mois."],
               29: ["Le bailleur n'a jamais communiqué l'état récapitulatif annuel des charges depuis l'exercice 2019."],
               31: ["La réfection de la toiture, soit 16 870 euros, a été glissée dans les charges alors qu'elle relève des grosses réparations."],
               34: ["La somme indûment versée au titre des charges s'élève à 23 460 euros sur cinq exercices."],
               39: ["La fermeture de la halte fluviale a fait disparaître le tiers de la clientèle de passage, ce qui justifie une baisse du loyer."],
               47: ["Le salon est resté fermé vingt-trois jours pendant l'assèchement des murs et a perdu 14 950 euros de marge."],
               52: ["La locataire sollicite des délais de paiement de vingt-quatre mois et la suspension des effets de la clause résolutoire."]}},
    {'dossier': 'DOS-N01', 'chemin': 'Procédure/Conclusions en défense du bailleur.pdf', 'date': '2025-03-03', 'pages': 46, 'registre': 'conclusions', 'noms': ['la locataire', 'Mme VASSERENGUE', 'le salon'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VAUBRIZELLE', 'CONCLUSIONS EN DÉFENSE ET RECONVENTIONNELLES', 'POUR la SCI TOURNELOUP-RIVAGE, par Me Octave BRISSANDEUIL', 'CONTRE la SARL MAISON PERCEFORÊT, par Me Isaure QUINTREVAL'],
     'plan': [(2, 'RAPPEL DES FAITS', ['faits_salon']), (9, 'I. LA RÉSILIATION ACQUISE', ['commandement']), (20, 'II. LES CHARGES SONT DUES', ['charges_debat']), (28, 'III. LE LOYER ET LA DESTINATION', ['renouvellement', 'faits_salon']),
              (37, 'IV. DEMANDES RECONVENTIONNELLES', ['commandement', 'renouvellement']), (43, 'PAR CES MOTIFS', ['commandement'])],
     'faits': {4: ["La SCI a acquis l'immeuble en 2009 et en a confié la gestion à un administrateur de biens."],
               11: ["Aucun paiement n'est intervenu dans le mois du commandement, de sorte que le bail a pris fin le 13 mars 2024."],
               14: ["La tolérance du propriétaire face aux retards ne vaut jamais renonciation à ses droits."],
               22: ["Les états annuels ont été adressés chaque printemps au preneur, qui n'a jamais protesté."],
               25: ["Les travaux de toiture n'étaient que de l'entretien courant, trois ardoises et un solin ayant été remplacés."],
               30: ["Le loyer du bail renouvelé doit être fixé à 61 500 euros par an, compte tenu de la rénovation du quai."],
               33: ["La restauration chaude pratiquée depuis l'été 2021 constitue un manquement grave à la destination contractuelle."],
               39: ["Une indemnité d'occupation de 190 euros par jour est réclamée à compter du 14 mars 2024."],
               44: ["Le bailleur s'oppose à tout délai, la locataire ayant distribué 30 000 euros de dividendes en juin 2023."]}},
    {'dossier': 'DOS-N01', 'chemin': 'Expertise/Rapport Morguenal sur la valeur locative.pdf', 'date': '2025-01-24', 'pages': 88, 'registre': 'expertise', 'tableaux': 0.45, 'noms': ['Me BRISSANDEUIL', 'Mme VASSERENGUE', 'le gestionnaire'],
     'entete': ["RAPPORT D'EXPERTISE JUDICIAIRE", 'Hyacinthe MORGUENAL, expert en estimation immobilière', 'Valeur locative du local situé 12 quai des Tanneurs à Vaubrizelle', 'SARL MAISON PERCEFORÊT c/ SCI TOURNELOUP-RIVAGE'],
     'plan': [(2, '1. MISSION ET RÉUNIONS', ['surfaces', 'faits_salon']), (12, '2. DESCRIPTION DES LIEUX', ['surfaces', 'bail_lieux']), (28, '3. FACTEURS LOCAUX DE COMMERCIALITÉ', ['quartier']), (44, '4. TERMES DE COMPARAISON', ['comparaison']),
              (60, '5. PONDÉRATION DES SURFACES', ['surfaces']), (70, '6. VALEUR LOCATIVE', ['renouvellement', 'comparaison']), (80, '7. RÉPONSES AUX DIRES', ['quartier', 'surfaces'])],
     'faits': {9: ["Le bailleur n'a pas remis le plan des caves malgré trois demandes."],
               17: ["La réserve est inutilisable en hiver : l'hygromètre y indique 84 % d'humidité."],
               21: ["La vitrine mesure 5,40 mètres et donne sur la partie la moins passante du quai."],
               33: ["Le comptage effectué un samedi de mai donne 212 passants à l'heure, contre 530 avant l'arrêt des bateaux."],
               38: ["Trois boutiques sur onze sont à louer dans la portion du quai comprise entre les deux ponts."],
               49: [["Loyers retenus sur le quai", 'Commerce | Surface pondérée | Prix au mètre carré', 'Fleuriste du pont | 44 m² | 365 euros', 'Pharmacie Lesquerande | 97 m² | 540 euros', 'Cordonnerie | 28 m² | 390 euros', 'Papeterie | 52 m² | 410 euros']],
               52: ["La pharmacie est écartée de la moyenne, son loyer ayant été consenti contre un droit d'entrée."],
               63: ["Après pondération, la surface de la boutique est ramenée à 71 mètres carrés."],
               66: ["Les caves sont comptées pour un dixième de leur superficie réelle."],
               74: ["La valeur locative du local au 1er avril 2025 ressort à 29 800 euros par an."],
               76: ["Un abattement de 8 % est appliqué parce que le preneur rembourse une partie de l'impôt foncier."],
               83: ["En réponse au dire du bailleur, l'expert indique que la rénovation du quai n'a profité qu'à la rive opposée."]}},
    {'dossier': 'DOS-N01', 'chemin': 'Franchise/Contrato de franquicia Alcorrubia.pdf', 'date': '2018-10-02', 'pages': 36, 'registre': 'franquicia', 'langue': 'es', 'noms': ['el Sr. ORDUÑEZCO', 'la Sra. VASSERENGUE'],
     'entete': ['CONTRATO DE FRANQUICIA', 'ALCORRUBIA CAFÉS S.L., representada por D. Baltasar ORDUÑEZCO, franquiciador', 'MAISON PERCEFORÊT, representada por Dña. Odeline VASSERENGUE, franquiciado'],
     'plan': [(2, 'TÍTULO I - OBJETO Y TERRITORIO', ['suministro', 'imagen']), (12, 'TÍTULO II - PAGOS Y PEDIDOS', ['suministro']), (22, 'TÍTULO III - LOCAL E IMAGEN', ['imagen']), (30, 'TÍTULO IV - EXTINCIÓN', ['suministro', 'imagen'])],
     'faits': {5: ["El franquiciado disfruta de exclusividad en un radio de doce kilómetros alrededor del local."],
               14: ["El canon mensual equivale al 4 % de la facturación neta y se abona antes del día diez."],
               16: ["El pedido mínimo anual es de 900 kilogramos, so pena de una penalización de 6 euros por cada kilogramo no adquirido."],
               25: ["Si el franquiciado pierde el derecho a ocupar el local, el contrato queda suspendido durante seis meses sin penalización alguna."],
               27: ["La renovación del mobiliario corre por cuenta del franquiciador cada cinco años."],
               33: ["Tras la extinción, el franquiciado no podrá vender cafés de la competencia durante un año en el mismo municipio."]}},
    {'dossier': 'DOS-N01', 'chemin': 'Charges/Décompte des charges 2019-2024 et annexes.pdf', 'date': '2024-11-18', 'pages': 40, 'registre': 'compte', 'tableaux': 0.8, 'noms': ['Mme VASSERENGUE', 'le syndic bénévole'],
     'entete': ['CABINET FAUVERNAILLE GESTION', 'DÉCOMPTE DES CHARGES 2019 À 2024', 'Immeuble 12 quai des Tanneurs, lot commercial n° 1'],
     'plan': [(2, 'PRÉSENTATION DES COMPTES', ['comptes_immeuble']), (7, 'EXERCICES 2019 ET 2020', ['comptes_immeuble']), (17, 'EXERCICES 2021 ET 2022', ['comptes_immeuble']), (27, 'EXERCICES 2023 ET 2024', ['comptes_immeuble']), (36, 'RÉGULARISATIONS', ['comptes_immeuble'])],
     'faits': {4: ["La quote-part du lot commercial est de 187 millièmes sur les 1 000 de l'immeuble."],
               11: [['Travaux de 2020', 'Poste | Dépense totale | Part du lot', 'Réfection de la toiture | 90 214 euros | 16 870 euros', 'Reprise des gouttières | 2 300 euros | 430,10 euros']],
               21: [['Travaux de 2022', 'Poste | Dépense totale | Part du lot', "Étude du ravalement | 7 400 euros | 1 383,80 euros", 'Serrurerie du portail | 610 euros | 114,07 euros']],
               30: [['Impôts et taxes 2023', 'Poste | Montant de l\'avis | Montant refacturé', 'Taxe foncière 2023 | 6 120 euros | 2 448 euros', "Taxe d'enlèvement 2023 | 940 euros | 175,78 euros"]],
               33: [['Impôts et taxes 2024', 'Poste | Montant de l\'avis | Montant refacturé', 'Taxe foncière 2024 | 6 390 euros | 6 390 euros', "Taxe d'enlèvement 2024 | 955 euros | 178,59 euros"]],
               38: ["Aucune régularisation n'a été notifiée au preneur avant le 30 septembre 2024."]}},
    # ================================ DOS-N02
    {'dossier': 'DOS-N02', 'chemin': "Procédure/Conclusions d'appel de la salariée.pdf", 'date': '2025-06-16', 'pages': 48, 'registre': 'conclusions', 'noms': ["l'employeur", 'M. TRESCARTES', 'Mme ALBOURNET'],
     'entete': ["COUR D'APPEL DE MONTSERVIÈRE, chambre sociale", "CONCLUSIONS D'APPELANTE", 'POUR Mme Yolaine CASTERBRUN, par Me Isaure QUINTREVAL', 'CONTRE la SAS KORVANDEL EMBALLAGES, par Me Sixtine HAUTECLAIRVAL'],
     'plan': [(2, 'FAITS ET PROCÉDURE', ['carriere', 'procedure_prud']), (10, 'I. LES HEURES NON PAYÉES', ['heures']), (22, 'II. LE TRAVAIL DISSIMULÉ', ['heures', 'carriere']), (28, 'III. LE LICENCIEMENT', ['rupture']), (37, 'IV. LA SANTÉ DE LA SALARIÉE', ['sante']), (45, 'PAR CES MOTIFS', ['procedure_prud', 'heures'])],
     'faits': {4: ["Mme CASTERBRUN a été engagée le 4 septembre 2012 comme agent de quai, puis promue responsable des expéditions en 2017."],
               6: ["Elle encadrait onze caristes et deux quais ouverts dès cinq heures trente."],
               13: ["Elle a accompli 1 146 heures au-delà de trente-cinq heures entre janvier 2021 et décembre 2023."],
               15: ["Le rappel de salaire demandé à ce titre atteint 31 905 euros, congés payés compris."],
               18: ["Son chef lui écrivait le dimanche soir pour préparer les départs du lundi."],
               24: ["La direction savait que les pointages étaient effacés au-delà de dix-neuf heures, ce qui caractérise l'intention de dissimuler."],
               30: ["La lettre de rupture invoque une perte de palettes survenue alors que la salariée était en congé."],
               33: ["Le dernier avertissement datait de 2015 et ne pouvait plus être invoqué."],
               39: ["Le médecin du travail avait demandé par écrit que les prises de poste avant sept heures cessent."],
               46: ["Elle demande 52 000 euros pour licenciement sans cause réelle et sérieuse."]}},
    {'dossier': 'DOS-N02', 'chemin': "Procédure/Conclusions d'intimée de l'employeur.pdf", 'date': '2025-08-29', 'pages': 44, 'registre': 'conclusions', 'noms': ['Mme CASTERBRUN', 'la salariée', "l'appelante"],
     'entete': ["COUR D'APPEL DE MONTSERVIÈRE, chambre sociale", "CONCLUSIONS D'INTIMÉE", 'POUR la SAS KORVANDEL EMBALLAGES, par Me Sixtine HAUTECLAIRVAL', 'CONTRE Mme Yolaine CASTERBRUN, par Me Isaure QUINTREVAL'],
     'plan': [(2, 'LES FAITS', ['carriere']), (9, 'I. AUCUNE HEURE N\'EST DUE', ['heures']), (19, 'II. LA RUPTURE EST FONDÉE', ['rupture']), (30, 'III. LA SANTÉ', ['sante']), (36, 'IV. LES AUTRES DEMANDES', ['procedure_prud', 'carriere']), (40, 'PAR CES MOTIFS', ['procedure_prud'])],
     'faits': {5: ["La société emploie 142 personnes sur deux sites et appartient à un groupe allemand."],
               11: ["La salariée relevait d'une convention de forfait de 218 jours, ce qui exclut tout décompte horaire."],
               14: ["Les tableaux produits ont été fabriqués après coup, plusieurs journées portant la même écriture et la même heure à la minute près."],
               21: ["Le 9 octobre 2023, 64 palettes destinées à un client pharmaceutique sont parties vers un mauvais entrepôt, sous la responsabilité directe de la salariée présente sur le quai."],
               25: ["Cette erreur a coûté 47 300 euros à l'entreprise, pénalités du client comprises."],
               27: ["Mme CASTERBRUN a reconnu sa faute devant deux collègues le lendemain."],
               32: ["L'avis du médecin du travail n'a jamais été reçu par le service du personnel."],
               37: ["La prime de fin d'année n'est pas due, l'objectif de ponctualité de 96 % n'ayant pas été atteint."],
               41: ["À titre subsidiaire, l'indemnité sera limitée à trois mois de salaire, soit 9 780 euros."]}},
    {'dossier': 'DOS-N02', 'chemin': "Jugement/Jugement du conseil de prud'hommes du 11 février 2025.pdf", 'date': '2025-02-11', 'pages': 34, 'registre': 'jugement', 'noms': ['la demanderesse', 'la société défenderesse'],
     'entete': ["CONSEIL DE PRUD'HOMMES DE RUSCOMBIÈRES, section encadrement", 'JUGEMENT DU 11 FÉVRIER 2025', 'Mme Yolaine CASTERBRUN c/ SAS KORVANDEL EMBALLAGES'],
     'plan': [(2, 'EXPOSÉ DU LITIGE', ['procedure_prud', 'carriere']), (9, 'MOTIFS - SUR LES HEURES', ['heures']), (18, 'MOTIFS - SUR LA RUPTURE', ['rupture', 'sante']), (27, 'SUR LES DEMANDES ACCESSOIRES', ['procedure_prud']), (31, 'PAR CES MOTIFS', ['procedure_prud'])],
     'faits': {7: ["À l'audience du 12 novembre 2024, la proposition de partage faite par le bureau a été refusée des deux côtés."],
               12: ["Le conseil juge la convention de forfait privée d'effet, faute d'entretien annuel sur la charge de travail."],
               15: ["Il évalue les heures impayées à 18 240 euros, les relevés produits étant jugés partiellement lisibles."],
               21: ["Le licenciement repose sur une cause réelle et sérieuse, la négligence étant établie par le bordereau de départ."],
               24: ["La demande fondée sur le harcèlement est rejetée, les messages tardifs étant qualifiés de simplement maladroits."],
               29: ["L'exécution provisoire est ordonnée pour la moitié des sommes allouées."],
               32: ["Chaque partie conserve la charge de ses frais d'avocat."]}},
    {'dossier': 'DOS-N02', 'chemin': 'Groupe/Konzernrichtlinie Arbeitszeit und Verhalten.pdf', 'date': '2020-01-15', 'pages': 38, 'registre': 'richtlinie', 'langue': 'de', 'noms': ['die Leitung'],
     'entete': ['DORNWALDER VERPACKUNG GMBH', 'KONZERNRICHTLINIE ARBEITSZEIT UND VERHALTEN', 'Gültig ab 1. Februar 2020'],
     'plan': [(2, 'ABSCHNITT 1 - GELTUNGSBEREICH', ['zeit', 'disziplin']), (10, 'ABSCHNITT 2 - ARBEITSZEIT UND RUHEZEIT', ['zeit']), (20, 'ABSCHNITT 3 - ERREICHBARKEIT', ['zeit']), (28, 'ABSCHNITT 4 - DISZIPLINARISCHE MASSNAHMEN', ['disziplin'])],
     'faits': {4: ["Die Richtlinie gilt für alle Tochtergesellschaften, auch außerhalb Deutschlands."],
               13: ["Zwischen zwei Schichten sind mindestens elf Stunden Ruhe einzuhalten."],
               17: ["Überstunden werden spätestens nach drei Monaten ausbezahlt oder durch Freizeit ausgeglichen."],
               23: ["Zwischen 20 Uhr und 7 Uhr dürfen Vorgesetzte keine Antworten auf E-Mails verlangen."],
               30: ["Vor jeder verhaltensbedingten Kündigung muss die Konzernleitung schriftlich zustimmen."],
               34: ["Zeiterfassungsdaten werden vier Jahre aufbewahrt und dürfen nicht nachträglich geändert werden."]}},
    {'dossier': 'DOS-N02', 'chemin': 'Numérisations/Relevés de badges 2021-2023 et cahier.pdf', 'date': '2024-02-02', 'pages': 56, 'registre': 'releve', 'forme': 'scan', 'tableaux': 0.7, 'noms': ['le gardien', "le chef d'équipe", "l'intérimaire"],
     'entete': ['RELEVÉS DU LECTEUR DE BADGES', 'Agent 27, CASTERBRUN Yolaine', 'Années 2021 à 2023, avec copie du cahier de quai'],
     'plan': [(2, 'ANNÉE 2021', ['badges']), (20, 'ANNÉE 2022', ['badges']), (38, 'ANNÉE 2023', ['badges']), (51, 'CAHIER DE QUAI', ['badges', 'carriere'])],
     'faits': {9: ['Semaine 11 de 2021 | 51 h 20 | validé par le chef de quai'],
               27: ['Semaine 24 de 2022 | 57 h 45 | non validé'],
               33: ["Coupure du lecteur de badges du 3 au 17 octobre 2022, heures reportées à la main."],
               44: ['Semaine 41 de 2023, du 9 au 13 octobre | congés payés | aucun passage'],
               53: ["Vu avec L. T. : ne plus inscrire les départs après 19 h, consigne orale du 6 mars 2023."],
               55: ["Les clés du quai 2 ont été rendues au gardien le 22 décembre 2023."]}},
    dict(ACCORD, dossier='DOS-N02', chemin='Accords/Accord temps de travail - projet du 5 février 2018.pdf', date='2018-02-05', date_ref='2018-03-22',
         entete=["ACCORD D'ENTREPRISE SUR LE TEMPS DE TRAVAIL", 'SAS KORVANDEL EMBALLAGES', 'PROJET SOUMIS À LA NÉGOCIATION, NON SIGNÉ'],
         faits={**ACCORD_COMMUN, 15: ["Le contingent annuel d'heures supplémentaires est fixé à 220 heures par salarié."],
                                      18: ["Les huit premières heures supplémentaires de la semaine sont majorées de 10 %."],
                                      26: ["Le forfait en jours peut être proposé à tout salarié responsable d'une équipe."]}),
    dict(ACCORD, dossier='DOS-N02', chemin='Accords/Accord temps de travail - version signée du 22 mars 2018.pdf', date='2018-03-22', date_ref='2018-03-22',
         entete=["ACCORD D'ENTREPRISE SUR LE TEMPS DE TRAVAIL", 'SAS KORVANDEL EMBALLAGES', 'VERSION SIGNÉE ET DÉPOSÉE'],
         faits={**ACCORD_COMMUN, 15: ["Le contingent annuel d'heures supplémentaires est fixé à 180 heures par salarié."],
                                      18: ["Les huit premières heures supplémentaires de la semaine sont majorées de 25 %."],
                                      26: ["Le forfait en jours est réservé aux cadres autonomes membres du comité de direction."]}),
    # ================================ DOS-N03
    {'dossier': 'DOS-N03', 'chemin': "Contrat/Contrat d'intégration du 9 janvier 2023.pdf", 'date': '2023-01-09', 'pages': 72, 'registre': 'contrat', 'noms': ['le client', 'le prestataire'],
     'entete': ["CONTRAT D'INTÉGRATION D'UN LOGICIEL DE GESTION", 'Entre la SA LAINIÈRES DE BOURGCHEVREL, représentée par Mme Perrine OSTREVILLE, client', 'et la SAS QUADRISYLVE, prestataire'],
     'plan': [(2, 'ARTICLE I - OBJET ET DOCUMENTS', ['projet']), (13, 'ARTICLE II - CALENDRIER', ['calendrier']), (25, 'ARTICLE III - PRIX', ['prix_it']), (36, 'ARTICLE IV - RECETTE', ['recette']), (48, 'ARTICLE V - GARANTIES ET RESPONSABILITÉ', ['garanties_it']),
              (60, 'ARTICLE VI - FIN DU CONTRAT', ['garanties_it', 'projet']), (67, 'ANNEXES', ['projet', 'environnement_it'])],
     'faits': {5: ["En cas de contradiction, le présent contrat prévaut sur le cahier des charges, qui prévaut sur l'offre commerciale."],
               16: ["La mise en production interviendra au plus tard le 2 octobre 2023."],
               19: ["Chaque semaine entière de retard donne lieu à une pénalité de 1 % du prix forfaitaire, dans la limite de 12 %."],
               21: ["Aucune pénalité n'est due lorsque le retard provient de données transmises tardivement par le client."],
               28: ["Le prix forfaitaire du projet est de 486 000 euros hors taxes."],
               31: ["Les frais de déplacement sont facturés en sus, dans la limite de 1 500 euros par mois."],
               40: ["Le silence du client pendant quinze jours après la livraison vaut acceptation de l'ouvrage."],
               42: ["Cette acceptation tacite est écartée si une anomalie bloquante a été signalée par écrit."],
               45: ["Est bloquante l'anomalie qui empêche de facturer, d'expédier ou de clôturer un mois comptable."],
               51: ["La responsabilité du prestataire est plafonnée aux sommes encaissées au cours des douze derniers mois."],
               53: ["Ce plafond ne s'applique ni en cas de perte de données ni en cas de faute lourde."],
               57: ["Le prestataire corrige gratuitement les défauts signalés pendant six mois après la réception."],
               63: ["À la fin du contrat, les fichiers du client lui sont restitués sous trente jours dans un format ouvert."],
               65: ["Le client peut résilier après une mise en demeure restée sans effet pendant trente jours."],
               69: ["ANNEXE 3. Équipe dédiée : un directeur de projet présent deux jours par semaine et quatre consultants."]}},
    dict(CDC, dossier='DOS-N03', chemin='Contrat/Cahier des charges version 1.2.pdf', date='2022-06-30', date_ref='2022-11-25',
         entete=['CAHIER DES CHARGES FONCTIONNEL', 'LAINIÈRES DE BOURGCHEVREL', 'Version 1.2, document de consultation'],
         faits={**CDC_COMMUN, 13: ["Le logiciel doit gérer 24 nuances de teinture par référence de laine."], 24: ["L'inventaire des bobines se fait par saisie manuelle en fin de mois."],
                                   34: ["L'écran de commande doit s'afficher en moins de cinq secondes pour quinze utilisateurs simultanés."]}),
    dict(CDC, dossier='DOS-N03', chemin='Contrat/Cahier des charges version 2.0.pdf', date='2022-11-25', date_ref='2022-11-25',
         entete=['CAHIER DES CHARGES FONCTIONNEL', 'LAINIÈRES DE BOURGCHEVREL', 'Version 2.0, annexée au contrat'],
         faits={**CDC_COMMUN, 13: ["Le logiciel doit gérer 64 nuances de teinture par référence de laine."], 24: ["L'inventaire des bobines se fait par lecture de codes à deux dimensions sur tablette."],
                                   34: ["L'écran de commande doit s'afficher en moins de deux secondes pour quarante utilisateurs simultanés."]}),
    {'dossier': 'DOS-N03', 'chemin': 'Licence/Master Subscription Agreement Tidewhistle.pdf', 'date': '2023-01-20', 'pages': 48, 'registre': 'contract_en', 'langue': 'en', 'noms': ['the customer'],
     'entete': ['MASTER SUBSCRIPTION AGREEMENT', 'TIDEWHISTLE SOFTWARE LTD, supplier', 'LAINIÈRES DE BOURGCHEVREL SA, customer'],
     'plan': [(2, 'PART 1 - DEFINITIONS', ['subscription']), (10, 'PART 2 - SUBSCRIPTION AND FEES', ['subscription']), (22, 'PART 3 - SERVICE LEVELS', ['service']), (32, 'PART 4 - DATA', ['service', 'subscription']), (40, 'PART 5 - LIABILITY AND TERMINATION', ['subscription', 'service'])],
     'faits': {13: ["Fees increase automatically by 6% at each anniversary unless the customer objects sixty days beforehand."],
               17: ["Unpaid invoices allow the supplier to freeze accounts after ten days."],
               25: ["The platform shall be reachable 99.5% of each calendar month, maintenance windows excluded."],
               28: ["Below that level, the customer receives a credit of 5% of the monthly fee for every lost hour."],
               35: ["Backups are taken nightly and erased after fourteen days."],
               37: ["Customer records are stored in two data centres located in Ireland and Portugal."],
               43: ["The supplier is never liable for customisations carried out by third-party integrators."],
               45: ["Either party may leave the agreement at the end of the initial term of thirty-six months."]}},
    {'dossier': 'DOS-N03', 'chemin': "Expertise/Rapport d'expertise informatique Gardiveau.pdf", 'date': '2025-09-19', 'pages': 118, 'registre': 'expertise', 'tableaux': 0.4, 'noms': ['Mme MARCHETERRE', 'M. RIQUEBOURDIN', 'Me VILLECROZET'],
     'entete': ["RAPPORT D'EXPERTISE JUDICIAIRE", 'Apolline GARDIVEAU, experte en informatique de gestion', 'Tribunal de commerce de Haubressin', 'SA LAINIÈRES DE BOURGCHEVREL c/ SAS QUADRISYLVE'],
     'plan': [(2, '1. MISSION ET MÉTHODE', ['environnement_it', 'projet']), (14, '2. CHRONOLOGIE DU PROJET', ['calendrier', 'projet']), (32, '3. ENVIRONNEMENT TECHNIQUE', ['environnement_it']), (48, '4. ANOMALIES', ['anomalies']), (72, '5. REPRISE DES DONNÉES', ['donnees']),
              (90, "6. CAUSES DE L'ÉCHEC", ['calendrier', 'recette']), (104, '7. PRÉJUDICE', ['prejudice_it'])],
     'faits': {11: ["L'experte a travaillé sur une copie du système figée au 30 avril 2024."],
               22: ["Le directeur de projet a changé trois fois en onze mois, sans passation écrite."],
               28: ["La première livraison est intervenue le 4 mars 2024, soit sept semaines après la date reportée."],
               41: ["Le serveur d'essai disposait de moitié moins de mémoire que celui prévu à l'offre."],
               55: [['Anomalies rejouées, première série', 'Référence | Objet | Gravité | État', 'Anomalie 117 | clôture mensuelle impossible | bloquante | ouverte', 'Anomalie 121 | étiquette sans coloris | majeure | en test']],
               61: [['Anomalies rejouées, deuxième série', 'Référence | Objet | Gravité | État', 'Anomalie 143 | étiquettes mal centrées | mineure | corrigée', 'Anomalie 171 | tarif du représentant absent | majeure | ouverte']],
               67: ["Au jour de la coupure, 38 anomalies restaient ouvertes, dont neuf empêchant le travail."],
               78: ["La migration a fait disparaître 2 316 fiches de clients, sans sauvegarde exploitable."],
               82: ["Les fichiers d'articles remis par la filature comportaient 11 % de doublons."],
               86: ["Les fichiers demandés en juin 2023 n'ont été fournis par la filature qu'à la mi-août."],
               94: ["L'abandon du projet s'explique d'abord par un paramétrage commencé avant la validation des besoins."],
               98: ["La part du prestataire dans l'échec est évaluée à 80 %, celle du client à 20 %."],
               107: ["Le retour à l'ancien logiciel a mobilisé deux salariés pendant cinq mois, pour un coût de 41 600 euros."],
               113: ["Le préjudice total est estimé à 312 500 euros, hors frais de remplacement."]}},
    {'dossier': 'DOS-N03', 'chemin': 'Procédure/Conclusions de la société Quadrisylve.pdf', 'date': '2025-11-10', 'pages': 50, 'registre': 'conclusions', 'noms': ['la filature', 'Mme MARCHETERRE', 'la demanderesse'],
     'entete': ['TRIBUNAL DE COMMERCE DE HAUBRESSIN', 'CONCLUSIONS APRÈS EXPERTISE', 'POUR la SAS QUADRISYLVE, par Me Ambre VILLECROZET', 'CONTRE la SA LAINIÈRES DE BOURGCHEVREL, par Me Isaure QUINTREVAL'],
     'plan': [(2, 'LES FAITS', ['defense_it']), (9, 'I. LA RÉCEPTION EST ACQUISE', ['defense_it', 'recette']), (20, 'II. LE RETARD N\'EST PAS IMPUTABLE', ['calendrier', 'defense_it']), (30, 'III. LA RESPONSABILITÉ', ['garanties_it', 'donnees']), (39, 'IV. LE SOLDE DU PRIX', ['prix_it', 'defense_it']), (46, 'PAR CES MOTIFS', ['defense_it'])],
     'faits': {6: ["Le client a validé sans réserve les ateliers de conception tenus au printemps 2023."],
               12: ["Le logiciel livré le 4 mars 2024 a été accepté tacitement le 19 mars, aucune réserve n'ayant été reçue."],
               16: ["Les réclamations postérieures ne portent que sur des souhaits de confort, étrangers au périmètre."],
               23: ["Le retard tient aux fichiers remis en août par la filature, sept semaines après la demande."],
               33: ["En tout état de cause, la réparation ne saurait dépasser 97 200 euros, montant encaissé sur l'année."],
               36: ["La perte alléguée de fiches clients provient d'une fausse manipulation de la filature."],
               42: ["Le solde du projet, soit 145 800 euros, reste impayé depuis le 30 avril 2024."],
               47: ["QUADRISYLVE demande en outre 25 000 euros pour atteinte à sa réputation."]}},
    # ================================ DOS-N04
    {'dossier': 'DOS-N04', 'chemin': "Expertise/Rapport d'expertise médicale Montresson.pdf", 'date': '2024-06-07', 'pages': 66, 'registre': 'expertise', 'noms': ["le médecin conseil de l'assurance", 'le médecin conseil du blessé'],
     'entete': ["RAPPORT D'EXPERTISE MÉDICALE JUDICIAIRE", 'Dr Blandine MONTRESSON', 'M. Anselme ROUVRELAC, 34 ans, charpentier', 'Accident du 17 octobre 2022'],
     'plan': [(2, '1. COMMÉMORATIFS', ['antecedents']), (12, '2. LECTURE DU DOSSIER MÉDICAL', ['antecedents', 'postes_prejudice']), (28, '3. EXAMEN CLINIQUE', ['examen']), (42, '4. DISCUSSION', ['postes_prejudice']), (56, '5. CONCLUSIONS', ['postes_prejudice', 'examen'])],
     'faits': {6: ["Avant les faits, M. ROUVRELAC jouait au rugby en club et ne suivait aucun traitement."],
               9: ["Une entorse du genou gauche soignée en 2014 n'avait laissé aucune trace."],
               17: ["Trois opérations de la jambe droite ont été nécessaires entre octobre 2022 et juin 2023."],
               31: ["La flexion du genou droit est limitée à 70 degrés, contre 140 du côté sain."],
               35: ["Le périmètre de marche ne dépasse pas 400 mètres avec une canne."],
               45: ["Les maux de dos invoqués existaient avant l'accident et ne lui sont pas imputables."],
               49: ["Les réveils en sursaut et la peur des camions caractérisent un stress post-traumatique durable."],
               57: ["La consolidation est fixée au 5 février 2024."],
               59: ["Le déficit fonctionnel permanent est évalué à 24 %."],
               60: ["Les souffrances endurées sont cotées à 5 sur 7."],
               62: ["L'aide d'une personne est nécessaire une heure et demie par jour à titre définitif."],
               64: ["La reprise du métier de charpentier est définitivement exclue."]}},
    {'dossier': 'DOS-N04', 'chemin': 'Procédure/Conclusions de la victime.pdf', 'date': '2025-02-17', 'pages': 52, 'registre': 'conclusions', 'noms': ["l'assureur", 'la caisse', 'le transporteur'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VERNONCELLES', 'CONCLUSIONS EN INDEMNISATION', 'POUR M. Anselme ROUVRELAC et Mme Lise-Marie ROUVRELAC, par Me Isaure QUINTREVAL', 'CONTRE la MUTUELLE DES CHARDONNERETS, par Me Gontran DESPÉRIÈRE'],
     'plan': [(2, 'LES FAITS', ['circonstances']), (8, 'I. LE DROIT À INDEMNISATION', ['droit_victime']), (18, 'II. LES PRÉJUDICES ÉCONOMIQUES', ['gains']), (34, 'III. LES PRÉJUDICES PERSONNELS', ['proches', 'postes_prejudice']), (43, 'IV. LES PROCHES', ['proches']), (48, 'PAR CES MOTIFS', ['offre', 'droit_victime'])],
     'faits': {5: ["Le camion a franchi la ligne médiane et percuté la motocyclette dans une courbe sans visibilité."],
               11: ["L'allure de la motocyclette, inférieure à la limite de 80, était régulière."],
               14: ["L'assureur n'a présenté aucune offre dans les huit mois, ce qui entraîne le doublement des intérêts."],
               21: ["La perte de revenus jusqu'à la consolidation atteint 33 870 euros."],
               25: ["Il ne retrouvera pas un salaire de 2 480 euros nets, son reclassement étant limité à un emploi assis à mi-temps."],
               29: ["L'aide humaine à vie est chiffrée sur la base de 23 euros de l'heure."],
               37: ["Le préjudice d'agrément est porté à 20 000 euros en raison de l'abandon du rugby et de la randonnée."],
               45: ["Son épouse a cessé de travailler pendant neuf mois pour s'occuper de lui."],
               49: ["La provision de 40 000 euros déjà versée sera déduite."]}},
    {'dossier': 'DOS-N04', 'chemin': "Procédure/Conclusions de l'assureur.pdf", 'date': '2025-04-28', 'pages': 42, 'registre': 'conclusions', 'noms': ['M. ROUVRELAC', 'le demandeur', 'la caisse'],
     'entete': ['TRIBUNAL JUDICIAIRE DE VERNONCELLES', 'CONCLUSIONS EN RÉPONSE', 'POUR la MUTUELLE DES CHARDONNERETS, représentant HONKASAAREN VAKUUTUS OY, par Me Gontran DESPÉRIÈRE', 'CONTRE M. Anselme ROUVRELAC, par Me Isaure QUINTREVAL'],
     'plan': [(2, 'LES FAITS', ['circonstances']), (8, 'I. LA FAUTE DU MOTARD', ['droit_victime', 'circonstances']), (18, 'II. LES DEMANDES EXCESSIVES', ['offre', 'gains']), (28, "III. L'OFFRE DE L'ASSUREUR", ['offre']), (38, 'PAR CES MOTIFS', ['offre', 'droit_victime'])],
     'faits': {10: ["Le motard roulait à 112 kilomètres à l'heure d'après le conducteur du tracteur, ce qui réduit son droit de moitié."],
               13: ["Le casque n'était pas attaché, de sorte que les blessures au visage lui sont imputables."],
               20: ["Une aide de deux heures par semaine suffit, le logement étant de plain-pied."],
               24: ["La victime a refusé une formation de dessinateur proposée en mars 2024, ce qui exclut toute perte future."],
               30: ["L'offre globale et définitive s'élève à 148 000 euros."],
               33: ["Une première offre a été adressée à l'intéressé le 3 avril 2023, à l'adresse figurant au dossier."],
               39: ["Subsidiairement, le versement se fera sous forme de rente trimestrielle."]}},
    {'dossier': 'DOS-N04', 'chemin': 'Numérisations/Dossier hospitalier Vernoncelles.pdf', 'date': '2023-02-20', 'pages': 70, 'registre': 'soins', 'forme': 'scan', 'noms': ["l'interne", 'la kinésithérapeute', "l'infirmière de nuit"],
     'entete': ['CENTRE HOSPITALIER DE VERNONCELLES', 'DOSSIER PATIENT, copie intégrale', 'ROUVRELAC Anselme, entré le 17 octobre 2022'],
     'plan': [(2, 'ADMISSION', ['hospi']), (14, 'BLOC OPÉRATOIRE', ['hospi']), (30, 'SOINS ET SURVEILLANCE', ['hospi']), (48, 'RÉÉDUCATION', ['hospi', 'examen']), (62, 'SORTIE', ['hospi'])],
     'faits': {4: ["Arrivée à 18 h 52 par hélicoptère, conscient, tension 9/5."],
               7: ["Taux d'alcool dans le sang : négatif."],
               8: ["Casque retiré par les secours, jugulaire trouvée attachée."],
               19: ["Fracture ouverte du tibia droit fixée par clou, durée de l'intervention quatre heures dix."],
               26: ["Allergie à la pénicilline signalée par l'épouse, traitement remplacé."],
               38: ["Infection de la cicatrice constatée le 2 novembre 2022, seconde intervention décidée."],
               53: ["Séances de kinésithérapie : cinq par semaine pendant quatorze semaines."],
               65: ["Sortie le 27 janvier 2023 avec fauteuil roulant et lit médicalisé loués."]}},
    {'dossier': 'DOS-N04', 'chemin': 'Assurance/Onnettomuusselvitys Honkasaaren Vakuutus.pdf', 'date': '2023-05-22', 'pages': 32, 'registre': 'selvitys', 'langue': 'fi', 'noms': ['kuljettaja'],
     'entete': ['ONNETTOMUUSSELVITYS', 'HONKASAAREN VAKUUTUS OY', 'Vakuutettu: Hallakorven Kuljetus Oy, kuljettaja Eero VIITAPURO', 'Onnettomuus Ranskassa 17.10.2022'],
     'plan': [(2, '1. TAPAHTUMATIEDOT', ['tapahtuma']), (10, '2. AJONEUVO JA KULJETTAJA', ['tapahtuma']), (20, '3. VAKUUTUSTURVA', ['vakuutus']), (28, '4. YHTEENVETO', ['vakuutus', 'tapahtuma'])],
     'faits': {5: ["Kuorma-auton nopeus törmäyshetkellä oli ajopiirturin mukaan 91 kilometriä tunnissa."],
               13: ["Kuljettaja oli ajanut yhtäjaksoisesti kuusi tuntia ilman taukoa."],
               16: ["Etujarrut oli huollettu edellisen kerran neljätoista kuukautta aiemmin."],
               23: ["Vakuutusyhtiö korvaa henkilövahingot ilman ylärajaa."],
               25: ["Omaisuusvahingoissa omavastuu on 3 000 euroa."],
               30: ["Yhtiö myöntää, että kuljettaja ylitti keskiviivan."]}},
    {'dossier': 'DOS-N04', 'chemin': "Expertise/Rapport d'ergothérapie Villardebel.pdf", 'date': '2024-03-14', 'pages': 38, 'registre': 'expertise', 'tableaux': 0.5, 'noms': ['Mme ROUVRELAC', 'le blessé'],
     'entete': ["RAPPORT D'ERGOTHÉRAPIE", 'Toscane VILLARDEBEL, ergothérapeute', 'Visite au domicile de M. et Mme ROUVRELAC, Combe-Vallière'],
     'plan': [(2, '1. LE DOMICILE', ['domicile']), (12, '2. LES ACTES DE LA VIE COURANTE', ['domicile', 'examen']), (22, '3. LES ÉQUIPEMENTS', ['equipements']), (31, '4. LES BESOINS', ['equipements', 'domicile'])],
     'faits': {5: ["La chambre et la salle d'eau se trouvent à l'étage, au bout d'un escalier de quatorze marches."],
               9: ["La cuisine peut être utilisée assis après abaissement d'un plan de travail."],
               15: ["M. ROUVRELAC ne peut ni entrer dans la baignoire ni enfiler ses chaussures seul."],
               25: [['Salle de bains', 'Équipement | Prix | Renouvellement', 'Douche de plain-pied avec siège | 7 950 euros | 15 ans', 'Miroir inclinable | 210 euros | 10 ans']],
               27: [['Déplacements', 'Équipement | Prix | Renouvellement', 'Véhicule à boîte automatique, surcoût | 4 300 euros | 7 ans', 'Fauteuil pliant de secours | 980 euros | 5 ans']],
               34: ["Le besoin d'aide est chiffré à onze heures par semaine, courses et ménage compris."]}},
]

# ------------------------------------------------------------------------------------------------ pièces courtes écrites à la main
# (dossier, chemin, date, nature, forme, texte) ; « \n\f » sépare deux pages. Certaines portent une réponse, d'autres sont des voisines trompeuses.
COURTES = [
    # ================================ DOS-N01
    ('DOS-N01', 'Bail/Avenant n° 1 du 3 juin 2019.pdf', '2019-06-03', 'document', 'pdf',
     """AVENANT N° 1 AU BAIL COMMERCIAL DU 14 MARS 2016
Entre la SCI TOURNELOUP-RIVAGE et la SARL MAISON PERCEFORÊT, il est convenu ce qui suit.
Le loyer annuel est porté à 41 200 euros hors taxes et hors charges à compter du 1er juillet 2019.
En contrepartie, le plafond de 3 % prévu pour la variation annuelle est ramené à 1,5 % jusqu'à la fin du bail.
Les autres clauses demeurent inchangées. Fait à Vaubrizelle en deux exemplaires."""),
    ('DOS-N01', 'Bail/Avenant n° 2 du 17 janvier 2022.pdf', '2022-01-17', 'document', 'pdf',
     """AVENANT N° 2 AU BAIL COMMERCIAL DU 14 MARS 2016
La terrasse couverte de 22 mètres carrés est ajoutée aux lieux loués sans supplément de loyer.
L'activité de restauration chaude est désormais autorisée, sous réserve d'une hotte à filtre sans conduit extérieur.
Le preneur assure la terrasse à ses frais. Les autres clauses demeurent inchangées."""),
    ('DOS-N01', 'Bail/Projet de bail boutique du 14 quai des Tanneurs.docx', '2023-02-08', 'document', 'txt',
     """PROJET, NON SIGNÉ
Bail commercial portant sur la boutique voisine, 14 quai des Tanneurs.
Le loyer annuel serait de 52 000 euros, indexé sans plafond.
Le preneur supporterait la totalité de la taxe foncière.
Aucune suite n'a été donnée à ce projet."""),
    ('DOS-N01', 'Courriels/2023-11-20 Eau dans la réserve.eml', '2023-11-20', 'email_received', 'txt',
     """De : Odeline VASSERENGUE <odeline@maison-perceforet.test>
À : Me Isaure QUINTREVAL <quintreval@cabinet-quintreval.test>
Objet : Eau dans la réserve
Maître,
L'eau est tombée du plafond dans la nuit de samedi et quarante cartons de thé sont perdus. Le voisin du dessus dit que sa machine n'y est pour rien. J'ai pris des photos avant de jeter quoi que ce soit.
Faut-il prévenir le propriétaire par lettre ?
Odeline VASSERENGUE"""),
    ('DOS-N01', 'Banque/Attestation de virements du 4 mars 2024.pdf', '2024-03-04', 'document', 'pdf',
     """BANQUE DES DEUX RIVES, agence de Vaubrizelle
ATTESTATION
Nous certifions que deux virements de 9 500 euros ont été exécutés au profit de la SCI TOURNELOUP-RIVAGE les 19 et 27 février 2024.
Le compte débité est celui de la SARL MAISON PERCEFORÊT. Cette attestation est délivrée à la demande du titulaire."""),
    ('DOS-N01', 'Procédure/Commandement de payer du 12 février 2024.pdf', '2024-02-12', 'document', 'pdf',
     """COMMANDEMENT DE PAYER VISANT LA CLAUSE RÉSOLUTOIRE
L'an deux mille vingt-quatre et le douze février, à la demande de la SCI TOURNELOUP-RIVAGE,
il est fait commandement à la SARL MAISON PERCEFORÊT de payer la somme de 27 318 euros, outre le coût du présent acte.
Un décompte global est joint. L'acte a été remis à une vendeuse qui a accepté de le recevoir."""),
    ('DOS-N01', 'Factures et devis/Facture Ardrenel couverture 2020.pdf', '2020-10-09', 'document', 'pdf',
     """ARDRENEL COUVERTURE - Facture AC-2020-118 du 9 octobre 2020
Immeuble 12 quai des Tanneurs.
Dépose de l'ancienne couverture et réfection complète sur 214 mètres carrés, y compris liteaux et faîtage.
Total toutes taxes comprises : 90 214 euros. Garantie de dix ans."""),
    ('DOS-N01', 'Courriers/2021-07-06 Réponse du gestionnaire sur les plats chauds.pdf', '2021-07-06', 'document', 'pdf',
     """CABINET FAUVERNAILLE GESTION
Le 6 juillet 2021
Objet : votre nouvelle carte
Madame, nous avons bien reçu votre carte d'été. Le propriétaire, consulté, ne voit aucune objection à ce que vous serviez des quiches et des soupes réchauffées sur place.
Un avenant viendra le confirmer. Veuillez agréer nos salutations distinguées."""),
    ('DOS-N01', 'Courriers/2024-01-08 Mise en demeure terrasse.pdf', '2024-01-08', 'document', 'pdf',
     """SCI TOURNELOUP-RIVAGE
Le 8 janvier 2024
Objet : mise en demeure
Madame, nous constatons que des tables sont installées devant votre vitrine.
Nous vous mettons en demeure de retirer la terrasse sous quinze jours, faute de titre.
À défaut, nous saisirons le tribunal."""),
    ('DOS-N01', 'Courriels/2024-09-12 Halte fluviale.eml', '2024-09-12', 'email_received', 'txt',
     """De : Service du port de Vaubrizelle <port@mairie-vaubrizelle.test>
À : Odeline VASSERENGUE <odeline@maison-perceforet.test>
Objet : Halte fluviale
Madame,
Vous nous interrogez sur le ponton. La halte fluviale ne rouvrira pas avant le printemps 2027, faute de crédits pour les travaux. Les bateaux de promenade accosteront d'ici là sur l'autre rive.
Le service du port"""),
    ('DOS-N01', 'Factures et devis/Devis assèchement des murs.pdf', '2023-12-04', 'document', 'pdf',
     """MURS SECS DU MIDI-VALLON - Devis n° 23-771 du 4 décembre 2023
Réserve du salon de thé, 12 quai des Tanneurs.
L'assèchement des murs par injection de résine est proposé à 8 240 euros hors taxes.
La location de deux appareils de séchage est offerte. Durée prévue : trois semaines."""),
    ('DOS-N01', 'Loyers/Quittance du premier trimestre 2023.pdf', '2023-01-16', 'document', 'pdf',
     """QUITTANCE DE LOYER
Cabinet FAUVERNAILLE GESTION, pour le compte de la SCI TOURNELOUP-RIVAGE.
Reçu de la SARL MAISON PERCEFORÊT la somme de 10 300 euros pour le premier trimestre 2023, sans réserve.
Paiement parvenu le 14 janvier 2023."""),
    ('DOS-N01', 'Loyers/Avis d\'échéance du deuxième trimestre 2024.pdf', '2024-03-25', 'document', 'pdf',
     """AVIS D'ÉCHÉANCE
Cabinet FAUVERNAILLE GESTION
Loyer du deuxième trimestre 2024 : 10 300 euros. Provision pour charges : 1 180 euros.
À payer avant le 2 avril 2024."""),
    # ================================ DOS-N02
    ('DOS-N02', 'Contrat/Contrat de travail du 4 septembre 2012.pdf', '2012-09-04', 'document', 'pdf',
     """CONTRAT DE TRAVAIL À DURÉE INDÉTERMINÉE
Entre la SAS KORVANDEL EMBALLAGES et Mme Yolaine CASTERBRUN, engagée comme agent de quai.
La durée du travail est de trente-cinq heures par semaine, du lundi au vendredi.
La salariée est affectée au site de Ruscombières. La période d'essai est de deux mois."""),
    ('DOS-N02', 'Contrat/Avenant du 2 mai 2017.pdf', '2017-05-02', 'document', 'pdf',
     """AVENANT AU CONTRAT DE TRAVAIL
Mme CASTERBRUN devient responsable des expéditions et perçoit 3 260 euros bruts par mois.
Un forfait de 218 jours par an lui est proposé ; il ne prendra effet qu'après signature des deux parties.
Pour l'entreprise : signé, L. TRESCARTES.
Pour la salariée : signature non recueillie à ce jour."""),
    ('DOS-N02', 'Rupture/Convocation du 26 octobre 2023.pdf', '2023-10-26', 'document', 'pdf',
     """SAS KORVANDEL EMBALLAGES
Le 26 octobre 2023
Objet : convocation
Madame, nous envisageons une mesure de licenciement à votre égard.
L'entretien préalable se tiendra le 8 novembre 2023 à 10 heures dans le bureau de la direction.
Vous pouvez vous faire assister par une personne de votre choix appartenant à l'entreprise."""),
    ('DOS-N02', 'Rupture/Lettre de licenciement du 21 novembre 2023.pdf', '2023-11-21', 'document', 'pdf',
     """SAS KORVANDEL EMBALLAGES
Le 21 novembre 2023
Lettre recommandée
Madame, à la suite de notre entretien, nous vous notifions votre licenciement.
Vous avez vous-même dirigé, le 9 octobre 2023, le chargement de 64 palettes envoyées au mauvais entrepôt.
Votre préavis de deux mois commence à la première présentation de cette lettre."""),
    ('DOS-N02', 'Santé/Avis du médecin du travail du 11 septembre 2023.pdf', '2023-09-11', 'document', 'pdf',
     """SERVICE DE SANTÉ AU TRAVAIL DE RUSCOMBIÈRES
Avis du 11 septembre 2023, Mme CASTERBRUN Yolaine
Apte avec aménagement.
Je préconise un poste sans embauche avant sept heures pendant six mois.
À revoir en mars. Copie adressée à l'employeur par lettre recommandée."""),
    ('DOS-N02', 'Santé/Accusé de réception du 14 septembre 2023.pdf', '2023-09-14', 'document', 'pdf',
     """AVIS DE RÉCEPTION
Expéditeur : service de santé au travail de Ruscombières. Destinataire : SAS KORVANDEL EMBALLAGES, service du personnel.
Pli distribué le 14 septembre 2023 contre la signature de Mme ALBOURNET."""),
    ('DOS-N02', 'Courriels/2023-06-11 Planning de lundi.eml', '2023-06-11', 'email_received', 'txt',
     """De : Lubin TRESCARTES <l.trescartes@korvandel.test>
À : Yolaine CASTERBRUN <y.casterbrun@korvandel.test>
Objet : Planning de lundi
Envoyé le dimanche 11 juin 2023 à 21 h 48
Il me faut le planning de demain avant minuit, débrouille-toi. Et cette fois sans faute sur le camion de six heures.
L. T."""),
    ('DOS-N02', 'Témoins/Attestation Orgevillon.pdf', '2024-01-19', 'document', 'pdf',
     """ATTESTATION
Je soussigné Wilfried ORGEVILLON, cariste chez KORVANDEL EMBALLAGES de 2016 à 2024, déclare ce qui suit.
Je n'ai jamais entendu Yolaine reconnaître la moindre erreur, elle n'était même pas là cette semaine-là.
C'est l'intérimaire du matin qui a collé les étiquettes. J'ai connaissance que cette attestation sera produite en justice."""),
    ('DOS-N02', 'Rupture/Solde de tout compte.pdf', '2024-01-24', 'document', 'pdf',
     """REÇU POUR SOLDE DE TOUT COMPTE
Mme CASTERBRUN Yolaine, sortie des effectifs le 24 janvier 2024.
Indemnité de licenciement : 9 454 euros. Congés payés restants : 1 122 euros.
Prime de fin d'année : néant."""),
    ('DOS-N02', "Social/Notification d'allocation chômage.pdf", '2024-02-15', 'document', 'pdf',
     """NOTIFICATION D'OUVERTURE DE DROITS
Mme CASTERBRUN Yolaine
L'allocation journalière est fixée à 61,40 euros pendant 548 jours au plus.
Le premier versement interviendra après un délai d'attente de sept jours."""),
    ('DOS-N02', 'Usages/Note de service prime de fin d\'année.pdf', '2014-11-03', 'document', 'pdf',
     """NOTE DE SERVICE
Aux salariés des deux sites
La prime de fin d'année est versée à tout salarié présent au 30 novembre, sans condition de résultat.
Elle correspond à un demi-mois de salaire. Cette règle s'applique jusqu'à nouvel ordre."""),
    ('DOS-N02', 'Courriels/2024-09-03 Nouvelles de Yolaine.eml', '2024-09-03', 'email_received', 'txt',
     """De : Yolaine CASTERBRUN <yolaine.c@boite-privee.test>
À : Me Isaure QUINTREVAL <quintreval@cabinet-quintreval.test>
Objet : Nouvelles
Bonjour Maître,
J'ai commencé un remplacement de six mois chez un grossiste en fleurs, payé 2 100 euros nets. Les horaires sont raisonnables et je dors mieux. Je vous envoie le contrat dès que je l'ai scanné.
Yolaine"""),
    ('DOS-N02', 'Courriels/2023-10-06 Départ en congés.eml', '2023-10-06', 'email_sent', 'txt',
     """De : Yolaine CASTERBRUN <y.casterbrun@korvandel.test>
À : Équipe expéditions <expeditions@korvandel.test>
Objet : Départ en congés
Bonjour à tous,
Les consignes de la semaine sont dans le classeur vert. Pour les étiquettes, voir avec le chef de quai adjoint.
Bon courage, Yolaine"""),
    # ================================ DOS-N03
    ('DOS-N03', 'Contrat/Avenant n° 1 du 12 mai 2023.pdf', '2023-05-12', 'document', 'pdf',
     """AVENANT N° 1 AU CONTRAT D'INTÉGRATION
Entre la SA LAINIÈRES DE BOURGCHEVREL et la SAS QUADRISYLVE.
Le module de paie est retiré du projet et le montant forfaitaire est ramené à 452 000 euros hors taxes.
Les autres articles ne sont pas modifiés."""),
    ('DOS-N03', 'Contrat/Avenant n° 2 du 20 septembre 2023.pdf', '2023-09-20', 'document', 'pdf',
     """AVENANT N° 2 AU CONTRAT D'INTÉGRATION
Les parties constatent que la bascule d'octobre n'est plus possible.
La mise en production est reportée au 15 janvier 2024, les pénalités courant désormais à partir de cette nouvelle date.
Le client ne renonce à aucun autre droit."""),
    ('DOS-N03', 'Courriels/2024-03-11 Clôture de février.eml', '2024-03-11', 'email_sent', 'txt',
     """De : Solveig MARCHETERRE <s.marcheterre@bourgchevrel.test>
À : Anatole RIQUEBOURDIN <a.riquebourdin@quadrisylve.test>
Objet : Clôture de février
Bonjour Anatole,
Nous ne pouvons ni clôturer février ni sortir une seule facture depuis votre livraison : l'anomalie 117 nous bloque complètement. Merci de la traiter aujourd'hui.
Solveig MARCHETERRE"""),
    ('DOS-N03', 'Recette/Compte rendu des tests du 8 mars 2024.pdf', '2024-03-08', 'document', 'pdf',
     """COMPTE RENDU DES TESTS DU 8 MARS 2024
Présents : Mme MARCHETERRE, M. RIQUEBOURDIN, deux utilisatrices des expéditions.
Vingt-deux scénarios sur soixante ont échoué.
Une nouvelle séance est fixée au 22 mars. Le compte rendu est envoyé aux participants."""),
    ('DOS-N03', 'Courriers/2024-05-02 Mise en demeure.pdf', '2024-05-02', 'document', 'pdf',
     """LAINIÈRES DE BOURGCHEVREL
Le 2 mai 2024
Lettre recommandée
Monsieur, votre logiciel est inutilisable et nous avons repris l'ancien le 30 avril.
Nous vous mettons en demeure de livrer une version conforme sous trente jours.
À défaut, nous mettrons fin au contrat."""),
    ('DOS-N03', 'Courriers/2024-06-10 Résiliation.pdf', '2024-06-10', 'document', 'pdf',
     """LAINIÈRES DE BOURGCHEVREL
Le 10 juin 2024
Lettre recommandée
Monsieur, notre lettre du 2 mai est restée sans effet.
Le contrat est résilié à vos torts à compter de ce jour.
Nous réservons toutes nos demandes d'indemnisation."""),
    ('DOS-N03', 'Factures et devis/Devis Armoricole Gestion.pdf', '2024-07-18', 'document', 'pdf',
     """ARMORICOLE GESTION - Proposition n° 24-0718
Destinataire : LAINIÈRES DE BOURGCHEVREL
L'installation d'un nouvel outil, reprise des données comprise, est proposée pour 268 000 euros hors taxes.
Délai : neuf mois. Proposition valable jusqu'au 30 septembre 2024."""),
    ('DOS-N03', 'Courriels/2024-03-02 Transféré par erreur.eml', '2024-03-02', 'email_received', 'txt',
     """De : Anatole RIQUEBOURDIN <a.riquebourdin@quadrisylve.test>
À : Solveig MARCHETERRE <s.marcheterre@bourgchevrel.test>
Objet : TR : week-end
---- Message transféré ----
On a lancé la migration sans faire de copie avant, et le script a vidé la table. Mieux vaut ne rien leur dire avant lundi.
----
Bonjour Solveig, ci-dessus le point du week-end, tout avance."""),
    ('DOS-N03', 'Assurance/Attestation responsabilité civile Quadrisylve.pdf', '2024-01-05', 'document', 'pdf',
     """COMPAGNIE DES TROIS CLOCHERS - Attestation d'assurance
Assurée : SAS QUADRISYLVE. Période : année 2024.
La garantie professionnelle est accordée jusqu'à 1 000 000 euros par sinistre, avec une franchise de 15 000 euros.
La présente attestation n'engage pas l'assureur au-delà des conditions du contrat."""),
    ('DOS-N03', 'Recette/Comité de pilotage du 16 novembre 2023.pdf', '2023-11-16', 'document', 'pdf',
     """COMITÉ DE PILOTAGE DU 16 NOVEMBRE 2023
Présents : Mme OSTREVILLE, Mme MARCHETERRE, M. RIQUEBOURDIN.
Deux consultants sur quatre ont quitté l'équipe sans être remplacés.
Le prestataire annonce des recrutements. Prochain comité le 14 décembre."""),
    ('DOS-N03', 'Courriels/2024-06-13 Tidewhistle unpaid fees.eml', '2024-06-13', 'email_received', 'txt',
     """De : Tidewhistle billing <billing@tidewhistle.test>
À : Perrine OSTREVILLE <p.ostreville@bourgchevrel.test>
Objet : Redevances du deuxième trimestre
Madame,
Sauf paiement des redevances du deuxième trimestre, votre accès sera coupé le 1er juillet 2024. Le montant dû est de 7 320 euros.
Le service de facturation"""),
    ('DOS-N03', 'Factures et devis/Facture Quadrisylve acompte n° 3.pdf', '2024-01-05', 'document', 'pdf',
     """QUADRISYLVE - Facture QS-2024-006 du 5 janvier 2024
Projet LAINIÈRES DE BOURGCHEVREL
Acompte n° 3 : 64 800 euros hors taxes, échéance au 31 janvier 2024.
Merci de rappeler le numéro de facture lors du paiement."""),
    ('DOS-N03', 'Contrat/Offre commerciale Quadrisylve non retenue.pdf', '2022-09-14', 'document', 'pdf',
     """QUADRISYLVE - Offre du 14 septembre 2022, première version
Prix indicatif : 398 000 euros hors taxes. Durée : sept mois.
Cette offre a été remplacée par celle du mois de décembre."""),
    # ================================ DOS-N04
    ('DOS-N04', 'Enquête/Audition du conducteur du tracteur.pdf', '2022-10-18', 'document', 'pdf',
     """GENDARMERIE DE COMBE-VALLIÈRE - Procès-verbal d'audition
Le 18 octobre 2022, entendu Barnabé LORQUEVAL, exploitant agricole.
« Je fermais la barrière et je tournais le dos à la route.
Je ne peux donner aucune vitesse, j'ai seulement entendu le choc.
La moto était à terre quand je me suis retourné. »"""),
    ('DOS-N04', "Enquête/Note d'analyse des traces.pdf", '2022-12-09', 'document', 'pdf',
     """NOTE D'ANALYSE DES TRACES
À la demande des enquêteurs, sur la base du croquis et des déformations.
Avant le freinage, la motocyclette circulait entre 74 et 80 kilomètres à l'heure.
Le point de choc se situe à 60 centimètres à l'intérieur de sa voie."""),
    ('DOS-N04', 'Assurance/Lettre des Chardonnerets du 23 janvier 2023.pdf', '2023-01-23', 'document', 'pdf',
     """MUTUELLE DES CHARDONNERETS
Le 23 janvier 2023
Monsieur, nous accusons réception de votre lettre.
Votre nouvelle adresse, 3 chemin du Lavoir à Combe-Vallière, est enregistrée depuis le 18 janvier 2023.
Une somme de 25 000 euros vous est versée à titre d'avance."""),
    ('DOS-N04', "Assurance/Enveloppe retournée d'avril 2023.pdf", '2023-04-24', 'document', 'pdf',
     """COPIE D'ENVELOPPE
Expéditeur : MUTUELLE DES CHARDONNERETS. Cachet du 3 avril 2023.
Destinataire : M. ROUVRELAC, 41 rue des Forges à Vernoncelles.
Mention du facteur : parti sans laisser d'adresse, retour à l'envoyeur."""),
    ('DOS-N04', "Travail/Attestation de l'employeur.pdf", '2023-02-01', 'document', 'pdf',
     """CHARPENTES DU HAUT-SILLON
Je soussignée, gérante, atteste employer M. ROUVRELAC comme charpentier depuis 2014.
Il percevait 2 480 euros nets par mois, primes de panier non comprises.
Son contrat est suspendu depuis le 17 octobre 2022."""),
    ('DOS-N04', 'Travail/Réponse du centre de formation.pdf', '2024-03-22', 'document', 'pdf',
     """CENTRE DE FORMATION DU BÂTIMENT DE VERNONCELLES
Le 22 mars 2024
Monsieur, votre candidature au stage de dessinateur n'a pas pu être retenue, l'atelier n'étant pas accessible en fauteuil.
Nous conservons votre dossier pour une session ultérieure."""),
    ('DOS-N04', 'Véhicule/Estimation de la motocyclette.pdf', '2022-11-14', 'document', 'pdf',
     """CABINET D'ESTIMATION DES GRAVES-LOINES
Motocyclette routière de 2018, 31 000 kilomètres.
Valeur avant sinistre : 6 850 euros. Valeur de l'épave : 400 euros.
Véhicule économiquement irréparable."""),
    ('DOS-N04', 'Courriels/2023-05-30 Les nuits.eml', '2023-05-30', 'email_received', 'txt',
     """De : Lise-Marie ROUVRELAC <lisemarie@famille-rouvrelac.test>
À : Me Isaure QUINTREVAL <quintreval@cabinet-quintreval.test>
Objet : Les nuits
Maître,
Je dors sur le canapé pour l'entendre appeler la nuit. J'ai repris à mi-temps la semaine dernière et c'est ma mère qui vient l'après-midi.
Lise-Marie ROUVRELAC"""),
    ('DOS-N04', 'Caisse/Relevé des débours au 31 décembre 2023.pdf', '2024-01-30', 'document', 'pdf',
     """CAISSE DE SÉCURITÉ SOCIALE DE VERNONCELLES
Relevé provisoire concernant M. ROUVRELAC Anselme
Les débours provisoires de la caisse s'élèvent à 96 412 euros au 31 décembre 2023.
Détail : hospitalisation, soins, appareillage, indemnités journalières. Un relevé définitif suivra."""),
    ('DOS-N04', 'Santé/Lettre de la psychologue.pdf', '2024-04-11', 'document', 'pdf',
     """Cabinet de psychologie des Trois-Fontaneilles
Le 11 avril 2024
Je reçois M. ROUVRELAC deux fois par mois depuis mars 2023.
Le suivi devra se poursuivre pendant au moins deux ans.
Il reprend la voiture comme passager, mais évite les routes à camions."""),
    ('DOS-N04', 'Assurance/Conditions garantie du conducteur.pdf', '2020-03-02', 'document', 'pdf',
     """ASSURANCE DEUX-ROUES DES PINÈDES-HAUTES - Contrat de M. ROUVRELAC
Garantie du conducteur
L'indemnité est due au conducteur blessé lorsque son taux d'incapacité dépasse 25 %.
Elle est plafonnée à 300 000 euros. La déclaration doit être faite dans les deux ans."""),
    ('DOS-N04', 'Assurance/Avenant garantie du conducteur 2022.pdf', '2022-01-03', 'document', 'pdf',
     """ASSURANCE DEUX-ROUES DES PINÈDES-HAUTES
Avenant prenant effet le 1er janvier 2022
Le seuil d'intervention de la garantie du conducteur est abaissé de 25 % à 10 %.
La prime annuelle passe de 412 à 438 euros."""),
    ('DOS-N04', 'Assurance/Projet de transaction 2023 non signé.docx', '2023-09-05', 'document', 'txt',
     """PROJET DE TRANSACTION, NON SIGNÉ
La MUTUELLE DES CHARDONNERETS verserait 92 000 euros pour solde de tous comptes.
M. ROUVRELAC renoncerait à toute action. Ce projet a été refusé par le client."""),
]
PIECES_ECARTEES = ['/Dossiers/DOS-N01/Bail/Projet de bail boutique du 14 quai des Tanneurs.docx', '/Dossiers/DOS-N03/Contrat/Offre commerciale Quadrisylve non retenue.pdf',
                   '/Dossiers/DOS-N04/Assurance/Projet de transaction 2023 non signé.docx']

# ------------------------------------------------------------------------------------------------ pièces courtes de remplissage
CABINET = ('Me Isaure QUINTREVAL', 'quintreval@cabinet-quintreval.test')
CORRESPONDANTS = {
    'DOS-N01': [('Odeline VASSERENGUE', 'odeline@maison-perceforet.test'), ('Cabinet FAUVERNAILLE GESTION', 'contact@fauvernaille-gestion.test'), ('Me Octave BRISSANDEUIL', 'o.brissandeuil@brissandeuil-avocat.test'), ('Hyacinthe MORGUENAL', 'expertise@morguenal.test'), ('Baltasar ORDUÑEZCO', 'franquicias@alcorrubia.test')],
    'DOS-N02': [('Yolaine CASTERBRUN', 'yolaine.c@boite-privee.test'), ('Me Sixtine HAUTECLAIRVAL', 's.hauteclairval@hauteclairval-avocat.test'), ('Wilfried ORGEVILLON', 'w.orgevillon@boite-privee.test'), ('Gersende ALBOURNET', 'g.albournet@korvandel.test')],
    'DOS-N03': [('Solveig MARCHETERRE', 's.marcheterre@bourgchevrel.test'), ('Perrine OSTREVILLE', 'p.ostreville@bourgchevrel.test'), ('Anatole RIQUEBOURDIN', 'a.riquebourdin@quadrisylve.test'), ('Me Ambre VILLECROZET', 'a.villecrozet@villecrozet-avocat.test'), ('Apolline GARDIVEAU', 'expertise@gardiveau.test')],
    'DOS-N04': [('Lise-Marie ROUVRELAC', 'lisemarie@famille-rouvrelac.test'), ('Me Gontran DESPÉRIÈRE', 'g.desperiere@desperiere-avocat.test'), ('MUTUELLE DES CHARDONNERETS', 'sinistres@chardonnerets.test'), ('Toscane VILLARDEBEL', 'cabinet@villardebel.test'), ('Dr Blandine MONTRESSON', 'secretariat@montresson.test')],
}
# sujet -> (thèmes dont les objets nourrissent les phrases communes, phrases propres)
SUJETS = {
    'DOS-N01': {
        'rendez-vous sur place': (('surfaces', 'bail_lieux'), """Je serai au salon {jour} [vers {heure}|en fin de matinée].
Prévoyez une lampe pour les caves.
L'expert demande que les meubles soient [écartés du mur|laissés en place].
Le voisin accepte d'ouvrir son local [si on le prévient|le matin seulement]."""),
        'vie du salon': (('faits_salon', 'bail_entretien'), """La nouvelle vendeuse commence en {mois}.
Nous avons servi {n} couverts [dimanche|pour la fête du quai].
Le fournisseur de porcelaine [a livré en retard|réclame {montant}].
La dégustation de {mois} [a bien marché|est annulée]."""),
        'règlements en cours': (('bail_loyer', 'commandement'), """Le virement de {mois} [est parti ce matin|a été rejeté puis refait].
Il me manque [le relevé|la quittance] de {mois}.
La banque demande {n} jours pour retrouver l'ordre.
J'ai mis {montant} de côté."""),
        'voisinage': (('quartier', 'cession'), """La boutique d'en face [change de main|baisse le rideau].
Le marché a été déplacé pour [les travaux|la fête].
Un commerçant propose de témoigner.
Les barrières gênent l'entrée depuis {jour}."""),
        'pièces à réunir': (('charges_debat', 'renouvellement'), """Je cherche encore les papiers de {mois}.
Le classeur bleu contient {n} feuilles en désordre.
Merci de numéroter vos envois.
Le gestionnaire [ne répond plus|promet un envoi avant {jour}]."""),
    },
    'DOS-N02': {
        'témoignages': (('rupture', 'carriere'), """Un ancien collègue [hésite à écrire|accepte de témoigner].
Il faut joindre une copie de la pièce d'identité.
Le modèle d'attestation est [en pièce jointe|à recopier à la main].
Il a travaillé {n} ans sur le même quai."""),
        'bulletins de paie': (('heures', 'procedure_prud'), """Le bulletin de {mois} [est illisible|manque].
La ligne des primes n'est jamais la même.
Il y a une différence de {montant} avec mon relevé.
J'ai rangé les bulletins par année."""),
        'santé et moral': (('sante',), """Je dors [un peu mieux|mal depuis {jour}].
Le médecin me revoit en {mois}.
Je préfère ne pas croiser mes anciens collègues.
Ma fille m'aide à classer les papiers."""),
        "calendrier de l'audience": (('procedure_prud',), """L'audience est appelée à {heure}.
Le dossier passe en {n}e position.
Le confrère demande un renvoi en {mois}.
Il faut arriver [en avance|avec l'original des pièces]."""),
        'vie du quai': (('carriere', 'badges'), """Le quai a été repeint en {mois}.
Trois intérimaires ne sont pas revenus.
Le nouveau chariot [tombe en panne|fait un bruit d'enfer].
Le camion de {heure} est supprimé."""),
    },
    'DOS-N03': {
        'accès et comptes': (('environnement_it', 'garanties_it'), """Le mot de passe a [expiré|été changé] {jour}.
Il reste {n} comptes ouverts pour rien.
Le poste de l'accueil [redémarre tout seul|n'imprime plus].
Merci de fermer les accès des partants."""),
        'ateliers et réunions': (('projet', 'calendrier'), """L'atelier de {jour} est [maintenu|déplacé à {heure}].
Nous serons {n} autour de la table.
La salle du fond n'a pas d'écran.
Je n'ai pas reçu l'ordre du jour."""),
        'expertise judiciaire': (('prejudice_it', 'anomalies'), """L'experte réclame {n} documents avant {mois}.
La prochaine réunion se tient à la filature.
Notre note tient en {n} pages.
Le confrère a répondu [à côté|en deux lignes]."""),
        'facturation': (('prix_it',), """La facture de {mois} porte un mauvais numéro.
Le service achats bloque un paiement de {montant}.
Un avoir [est attendu|a été promis].
Les frais de train n'étaient pas prévus."""),
        'retours des utilisatrices': (('fonctions', 'recette'), """Les étiquettes sortent [à l'envers|en double].
On perd {n} minutes par commande.
La liste des coloris n'est pas dans le bon ordre.
L'équipe du soir a repris le cahier."""),
    },
    'DOS-N04': {
        'suivi des soins': (('antecedents', 'examen'), """La séance de {jour} a été [longue|écourtée].
Le chirurgien le revoit en {mois}.
Il a marché {n} minutes sans s'arrêter.
La pharmacie a avancé {montant}."""),
        'justificatifs de frais': (('gains', 'offre'), """Je vous envoie {n} tickets de taxi.
La facture du lit est à [mon nom|celui de ma belle-mère].
Il manque l'ordonnance de {mois}.
Le total provisoire est de {montant}."""),
        'maison et travaux': (('domicile', 'equipements'), """L'artisan passe {jour} pour prendre des mesures.
Le propriétaire [ne dit pas non|veut un écrit].
On a déplacé l'armoire du couloir.
La rampe est posée depuis {mois}."""),
        "enquête et circonstances": (('circonstances', 'droit_victime'), """La gendarmerie [a envoyé une copie|demande un écrit].
Un riverain parle d'un virage connu pour ses accidents.
Les photos sont au nombre de {n}.
Le croquis se lit mal."""),
        'famille': (('proches',), """Les enfants ont repris le judo en {mois}.
On a fêté son anniversaire à la maison.
Il s'énerve [plus vite|moins] qu'avant.
Ma sœur garde les petits {jour}."""),
    },
}
CADRES_COURTS = """Avez-vous du neuf sur {o} ?
Je reviens vers vous au sujet de {o}.
Pour {o}, [rien ne presse|il faudrait trancher avant {jour}].
J'ai oublié de vous parler de {o}.
Le nécessaire est fait pour {o}.
Il reste un doute sur {o}.
Je vous laisse voir ce que vous voulez faire de {o}.
À propos de {o}, [on m'a dit tout et son contraire|la réponse tient en un mot|j'attends un retour].
La note de {mois} parlait déjà de {o}.
Merci de garder une trace de {o}.
Faut-il vraiment revenir sur {o} ?
Nous verrons {o} [de vive voix|après les congés]."""
FOURNISSEURS = {
    'DOS-N01': {'PORCELAINES DE SAINT-AUBRAC': ['Tasses', 'Théières', 'Port'], 'PAPETERIE LANGEVOISIN': ['Cartes de menu', 'Étiquettes', 'Sachets'], 'NETTOYAGE BELLE-ONDINE': ['Vitres', 'Sol', 'Produits']},
    'DOS-N02': {'COPIE-SERVICE RUSCOMBIÈRES': ['Copies', 'Reliure', 'Numérisation'], 'TRADUCTIONS FELDENVAL': ['Traduction', 'Relecture', 'Envoi']},
    'DOS-N03': {'CÂBLAGES MARIVAUDEL': ['Prise réseau', 'Câble', 'Déplacement'], 'BUREAUTIQUE DU COURNEUIL': ['Cartouche', 'Écran', 'Clavier'], 'FORMATION HAUTE-LICE': ['Journée de formation', 'Support', 'Repas']},
    'DOS-N04': {'AMBULANCES DE LA BRÉVINAIE': ['Transport assis', 'Kilomètres', 'Attente'], 'MATÉRIEL MÉDICAL OSTRAVELLE': ['Location de fauteuil', 'Location de lit', 'Livraison'], 'PHARMACIE DU GRAND-LAVOIR': ['Pansements', 'Orthèse', 'Crème']},
}
SERIES = {
    'DOS-N01': ('Comptabilité/Situation du salon', 'SARL MAISON PERCEFORÊT - Situation mensuelle', ['Ventes sur place', 'Ventes à emporter', 'Achats', 'Salaires'], 11800),
    'DOS-N02': ('Paie/Bulletin', 'SAS KORVANDEL EMBALLAGES - Bulletin de Mme CASTERBRUN', ['Salaire de base', 'Retenues', 'Indemnités de transport', 'Coût total'], 3260),
    'DOS-N03': ('Comptabilité/Suivi du projet', 'LAINIÈRES DE BOURGCHEVREL - Suivi des dépenses du projet', ['Prestations', 'Matériel', 'Licences', 'Temps interne'], 15400),
    'DOS-N04': ('Caisse/Indemnités journalières', 'CAISSE DE SÉCURITÉ SOCIALE DE VERNONCELLES - Paiements', ['Indemnités du mois', 'Transports', 'Pharmacie', 'Total versé'], 1510),
}
NOMS_SCANS = {'DOS-N01': 'Numérisations/BAIL_%04d.pdf', 'DOS-N02': 'Numérisations/PAIE_%04d.pdf', 'DOS-N03': 'Numérisations/PROJ_%04d.pdf', 'DOS-N04': 'Numérisations/MED_%04d.pdf'}


# ------------------------------------------------------------------------------------------------ composition
_FIN_DE_PHRASE = re.compile(r'(?<=[a-zà-ÿ0-9%»)][.?!]) (?=[A-ZÀ-Ý«])')
PART_ENTIERE = 15                 # une phrase de remplissage sur quinze reste entière sur sa ligne, comme les phrases écrites à la main


def _hasard(*cle):
    """Tirage propre à chaque pièce : ajouter une pièce ne change pas les autres."""
    return random.Random('|'.join((GRAINE,) + tuple(str(c) for c in cle)))


def _phrases(bloc):
    """Phrases d'un bloc écrit à la main (paragraphe ou tableau)."""
    return [p for ligne in ([bloc] if isinstance(bloc, str) else bloc) for p in _FIN_DE_PHRASE.split(ligne)]


def _phrase(theme, registre, langue, hasard, jour, noms, deja, vus):
    """Une phrase de remplissage, jamais deux fois la même dans le jeu, ni deux fois le même modèle ou le même objet dans une page."""
    _, objets, propositions = THEMES[theme]
    objets, propositions, cadres = objets.split('|'), propositions.split('\n'), CADRES[registre].split('\n')
    texte = ''
    for essai in range(150):
        if hasard.random() < 0.2:
            modele, objet = hasard.choice(propositions).strip(), ''
        else:
            modele, objet = hasard.choice(cadres), hasard.choice(objets)
        if essai < 60 and (modele in vus or objet in vus):       # page très remplie : on accepte de revenir sur un même objet
            continue
        texte = jeu133._accorder(jeu133._varier(modele.replace('{o}', objet), hasard, jour, noms, langue), langue)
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
    if theme != 'badges' or len(libelles) > 6:
        libelles = hasard.sample(libelles, hasard.randint(min(6, len(libelles)), min(10, len(libelles))))
    lignes = [titre + ', feuille %d' % numero, entetes]
    for rang, libelle in enumerate(libelles):
        if theme == 'anomalies':                             # références au-delà de celles des tableaux écrits à la main
            libelle = 'Anomalie %d, %s' % (200 + 20 * (numero % 40) + rang, libelle[0].lower() + libelle[1:])
        lignes.append(' | '.join([libelle] + [_annee(c, hasard) if c == ('n', 2017, 2024) else jeu133._cellule(c, hasard) for c in colonnes]))
    return lignes


def _annee(colonne, hasard):
    return str(hasard.randint(colonne[1], colonne[2]))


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
            prefixe = {'contrat': 'Article %d.%d - ', 'contract_en': 'Clause %d.%d - ', 'releve': 'Feuillet %d.%d - ', 'soins': 'Feuille %d.%d - '}.get(registre, '%d.%d ')
            page.append(prefixe % (rang, article) + hasard.choice(THEMES[theme][0].split('|')))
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
    bruit = _hasard('bruit', d['dossier'], d['chemin'])
    return {'dossier': d['dossier'], 'chemin': _chemin(d), 'nature': 'document', 'date': d['date'], 'texte': outils._mettre_en_page(pages, forme, entieres, bruit)}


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
    cadres = [c.replace('{o}', o) for c, o in zip(hasard.sample(CADRES_COURTS.split('\n'), communs), hasard.sample(objets, communs))]
    phrases = [jeu133._accorder(jeu133._varier(p, hasard, jour, noms), 'fr') for p in propres + cadres]
    hasard.shuffle(phrases)
    return phrases


def _remplissage(dossier, rang, en_scan, pris):
    """Une pièce courte sans réponse : courriel, lettre, facture, relevé, note ou compte rendu."""
    hasard = _hasard('remplissage', dossier, rang)
    jour = datetime.date(2022, 11, 2) + datetime.timedelta(days=hasard.randint(0, 1050))
    sujet, autre = hasard.choice(sorted(SUJETS[dossier])), hasard.choice(CORRESPONDANTS[dossier])
    genre = hasard.choices(('courriel', 'lettre', 'facture', 'serie', 'note', 'reunion'), (0 if en_scan else 38, 18, 16, 10, 11, 7))[0]
    nature, forme = 'document', 'pdf'
    if genre == 'courriel':
        recu = hasard.random() < 0.7
        nature, forme = ('email_received' if recu else 'email_sent'), 'txt'
        de, a = (autre, CABINET) if recu else (CABINET, autre)
        chemin = 'Courriels/%s %s.eml' % (jour.isoformat(), sujet)
        pages = [['De : %s <%s>' % de, 'À : %s <%s>' % a, 'Objet : ' + sujet, hasard.choice(('Bonjour,', 'Bonsoir,', 'Bonjour à vous,')), ' '.join(_propos(dossier, hasard, jour, hasard.randint(4, 8), sujet)), 'Bien à vous, ' + de[0]]]
    elif genre == 'lettre':
        phrases = _propos(dossier, hasard, jour, 8, sujet)
        chemin = 'Courriers/%s %s.pdf' % (jour.isoformat(), sujet)
        pages = [[autre[0], 'Le ' + outils.date_longue(jour), 'Objet : ' + sujet, ' '.join(phrases[:4]), ' '.join(phrases[4:]), 'Salutations distinguées.']]
    elif genre == 'facture':
        societe = hasard.choice(sorted(FOURNISSEURS[dossier]))
        titre = hasard.choice(('Facture', 'Facture', 'Devis'))
        numero = '%s-%d-%03d' % (societe[:2], jour.year, hasard.randint(100, 999))
        postes = [(p, hasard.randint(18, 1300)) for p in FOURNISSEURS[dossier][societe]]
        chemin = 'Factures et devis/%s %s.pdf' % (titre, numero)
        pages = [['%s - %s n° %s du %s' % (societe, titre, numero, outils.date_longue(jour))] + ['%s : %s' % (p, outils.montant(v)) for p, v in postes] + ['Somme hors taxes : ' + outils.montant(sum(v for _, v in postes)), hasard.choice(('Payable à réception.', 'Payé par carte.', 'Échéance à trente jours.'))]]
    elif genre == 'serie':
        base_chemin, titre, postes, base = SERIES[dossier]
        chemin = '%s %d-%02d.pdf' % (base_chemin, jour.year, jour.month)
        pages = [['%s, %s %d' % (titre, outils.MOIS[jour.month - 1], jour.year)] + ['%s : %s' % (p, outils.montant(base * k * hasard.uniform(0.92, 1.08))) for p, k in zip(postes, (1, 0.21, 0.38, 1.4))] + ['Établi le ' + outils.date_longue(jour)]]
    elif genre == 'note':
        forme = 'txt'
        chemin = 'Notes du cabinet/%s %s.docx' % (jour.isoformat(), sujet)
        pages = [['Note interne du %s, échange avec %s' % (outils.date_longue(jour), autre[0])] + _propos(dossier, hasard, jour, 6, sujet)]
    else:
        sujets = hasard.sample(sorted(SUJETS[dossier]), 3)
        chemin = 'Réunions/Point du %s.pdf' % jour.isoformat()
        pages = [['POINT DU ' + outils.date_longue(jour), 'Sujets abordés : ' + ', '.join(sujets)]] + [[s.capitalize(), ' '.join(_propos(dossier, hasard, jour, 8, s))] for s in sujets]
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

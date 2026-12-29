"""5.6.134 (lot pays et cartes) : ce que chaque droit apporte aux sept cartes « personnes, exécution, pénal ».

Une ligne = une carte dans un droit : titre local, question propre au droit, texte de droit repris dans le document, points « à vérifier » de
ce droit (à l'écran seulement), délais repris des modules existants (``delais132``, ``deadline_rules450``, ``limitation_rules500``,
``regles_delais_caqc56120``) et pages officielles. Chaque article cité a été lu le 2026-12-25 sur un texte officiel ou une base qui le recopie.
Une règle utile mais non lue porte « [à vérifier] » dans les points à l'écran, jamais dans le document. Une combinaison sans contenu fiable est absente d'ici et
figure dans ``ORIENTATIONS`` : le logiciel le dit au lieu d'inventer.
"""
VERIFIE_LE = '2026-12-25'
_EJ = 'https://e-justice.europa.eu/topics/'
_DIV, _PEN, _SUC = _EJ + 'family-matters-inheritance/divorce-and-legal-separation/', _EJ + 'family-matters-inheritance/family-maintenance/', _EJ + 'family-matters-inheritance/inheritance/succession/'
_EXE, _PENAL = _EJ + 'court-procedures/civil-cases/recognition-enforcement-court-decisions/how-enforce-court-decision/', _EJ + 'your-rights/defendants-criminal-proceedings/'

LANGUE = {'FR': 'fr', 'CA-QC': 'fr', 'CA-FED': 'fr', 'BE': 'fr', 'CH': 'fr', 'DE': 'de', 'ES': 'es', 'FI': 'fi', 'UK-EAW': 'en', 'CA-ON': 'en'}

# Ce que la carte ne fait pas, par droit (à l'écran). Formulaire officiel : jamais reproduit.
LIMITES = {
    'FR': 'Droit français. Le document sert de base à l’acte de procédure choisi ; il ne remplace ni l’acte du commissaire de justice, ni un formulaire officiel obligatoire.',
    'CA-QC': 'Droit québécois, avec les lois fédérales citées. Il ne remplace pas les formulaires obligatoires du tribunal.',
    'CA-FED': 'Droit fédéral canadien seulement. Une loi fédérale ne rend pas la Cour fédérale compétente : vérifiez le tribunal et la province.',
    'BE': 'Droit belge. Vérifiez l’arrondissement, la langue de la procédure et la qualité du client.',
    'CH': 'Droit suisse fédéral. Vérifiez l’autorité, la langue et les règles du canton.',
    'DE': 'Deutsches Recht. Zuständiges Gericht, Bundesland, Verfahrensart und Anwaltszwang prüfen; amtliche Formulare werden nicht ersetzt.',
    'ES': 'Derecho español común. Comprobar el territorio, el derecho civil autonómico o foral, la lengua del procedimiento y los modelos oficiales.',
    'FI': 'Suomen oikeus. Tarkista toimivaltainen tuomioistuin tai viranomainen, käsittelykieli ja viralliset lomakkeet.',
    'UK-EAW': 'England and Wales only, not Scotland or Northern Ireland. It does not replace the official form or the online service.',
    'CA-ON': 'Ontario law, with the federal statutes cited. It does not replace the court’s mandatory forms.',
}


def _d(titre, question, regle, sources, verifier=(), delais=()):
    return {'titre': titre, 'question': question, 'regle': regle, 'sources': tuple(sources), 'verifier': tuple(verifier), 'delais': tuple(delais)}


DROITS = {
    # ============================================================================================ FRANCE
    ('divorce', 'FR'): _d(
        'Divorce', 'Voie envisagée (accord global, point litigieux, urgence) et souhait éventuel d’un enfant d’être entendu',
        'L’article 229 du code civil distingue le divorce par consentement mutuel, constaté par un acte contresigné par avocats et déposé chez un notaire ou, dans les cas prévus, prononcé par le juge, et le '
        'divorce prononcé pour acceptation du principe de la rupture, altération définitive du lien conjugal ou faute.',
        (_DIV + 'fr_fr',), ('Demande d’un enfant d’être entendu : elle change la voie possible [à vérifier].',),
        ('CPC:appel_jugement_contentieux',)),
    ('pension', 'FR'): _d(
        'Contribution à l’entretien et à l’éducation', 'Résidence de l’enfant et partage des frais entre les parents',
        'Selon l’article 371-2 du code civil, chaque parent contribue à l’entretien et à l’éducation de l’enfant à proportion de ses ressources, de celles de l’autre parent et des besoins de l’enfant. '
        'Cette obligation ne cesse pas de plein droit à la majorité de l’enfant.',
        ('https://www.service-public.gouv.fr/particuliers/vosdroits/F991',), (), ('CPC:appel_jugement_contentieux',)),
    ('protection', 'FR'): _d(
        'Protection d’un majeur', 'Mesure ou habilitation déjà en place, et date du certificat médical circonstancié',
        'Les articles 425 et 428 du code civil réservent la protection judiciaire à la personne qui ne peut pourvoir seule à ses intérêts en raison d’une altération médicalement constatée de ses facultés, et '
        'seulement en cas de nécessité, lorsqu’une solution moins contraignante ne suffit pas. L’article 431 exige, à peine d’irrecevabilité, un certificat médical circonstancié.',
        ('https://www.service-public.gouv.fr/particuliers/vosdroits/F2120',), ('Délai de recours contre la décision du juge [à vérifier].',)),
    ('succession', 'FR'): _d(
        'Succession', 'Option déjà exercée ou acte qui peut valoir acceptation',
        'Selon l’article 768 du code civil, l’héritier peut accepter la succession purement et simplement, l’accepter à concurrence de l’actif net, ou y renoncer. L’article 771 prévoit qu’il ne peut être '
        'contraint à opter avant quatre mois à compter de l’ouverture de la succession.',
        ('https://www.service-public.gouv.fr/particuliers/vosdroits/F1199', _SUC + 'fr_fr'), ('Sommation d’opter reçue : date et délai qu’elle ouvre [à vérifier].',),
        ('CPC:appel_jugement_contentieux',)),
    ('mobilier', 'FR'): _d(
        'Exécution mobilière', 'Mesure en cause (saisie-attribution, saisie-vente…) et date de sa dénonciation ou de sa signification',
        'Pour une saisie-attribution, l’article R. 211-11 du code des procédures civiles d’exécution enferme la contestation dans un délai d’un mois à compter de la dénonciation de la saisie au débiteur, à peine '
        'd’irrecevabilité.',
        ('https://www.service-public.gouv.fr/particuliers/vosdroits/F1751', _EXE + 'fr_fr'),
        ('Saisie-attribution : contestation dans le mois de la dénonciation, à dénoncer elle-même à l’agent d’exécution (CPCE, art. R. 211-11).',
         'Autres mesures et recours contre la décision du juge de l’exécution : délais [à vérifier].'), ('LIM:execution_titre_L111_4',)),
    ('immobilier', 'FR'): _d(
        'Saisie immobilière', 'Stade exact : commandement, publication, assignation, cahier des conditions de vente, audience d’orientation',
        'Selon l’article R. 322-15 du code des procédures civiles d’exécution, le juge de l’exécution vérifie à l’audience d’orientation les conditions de la saisie, statue sur les contestations et les demandes '
        'incidentes, et fixe la suite de la procédure en autorisant la vente amiable ou en ordonnant la vente forcée.',
        ('https://www.service-public.gouv.fr/particuliers/vosdroits/F16987',), ('Moment jusqu’auquel les contestations sont recevables [à vérifier].',), ('LIM:execution_titre_L111_4',)),
    ('penal', 'FR'): _d(
        'Audience correctionnelle', 'Acte qui saisit le tribunal, date d’audience et choix du client (prévenu ou partie civile)',
        'L’article 385 du code de procédure pénale impose de présenter les exceptions de nullité avant toute défense au fond. L’article 418 permet à la victime de se constituer partie civile à l’audience et de demander '
        'la réparation de son préjudice.',
        (), ('Nullités : l’article 385 a été réécrit au 23 octobre 2026 (conclusions écrites déposées avant l’audience, avec des exceptions), puis touché par une décision du Conseil constitutionnel de décembre 2026. '
             'Relire le texte en vigueur.', 'Appel : dix jours (CPP, art. 498). Point de départ à vérifier.')),
    # ============================================================================================ QUÉBEC
    ('divorce', 'CA-QC'): _d(
        'Divorce', 'Demande conjointe ou contestée, et mesures accessoires demandées',
        'L’article 8 de la Loi sur le divorce fonde le divorce sur l’échec du mariage, établi notamment par une vie séparée pendant au moins un an. Les articles 15.1 et 15.2 permettent d’ordonner des aliments '
        'au profit d’un enfant ou d’un époux.',
        ('https://www.quebec.ca/famille-et-soutien-aux-personnes/separation-divorce/couples-maries-union-civile/divorce/a-propos',),
        ('Couple uni civilement ou en union de fait : la Loi sur le divorce ne s’applique pas.',), ('QC:qc_cpc_173_mise_en_etat_familial',)),
    ('pension', 'CA-QC'): _d(
        'Pension alimentaire', 'Résidence de chaque parent et modèle de fixation à appliquer',
        'L’article 585 du Code civil du Québec oblige les époux et conjoints unis civilement, de même que les parents en ligne directe au premier degré, à se devoir des aliments.',
        ('https://www.quebec.ca/famille-et-soutien-aux-personnes/separation-divorce/enfants-responsabilite/obligation-alimentaire/outil-calcul-pension-alimentaire-enfants',
         'https://canada.justice.gc.ca/fra/pr-rp/lf-fl/enfant-child/guide/etap1-step1.html'),
        ('Parents dans deux provinces, ou divorce : règles fédérales au lieu du modèle québécois [à vérifier].', 'Formulaire de fixation obligatoire à remplir à part.'), ('CA-QC/appel', 'QC:qc_cpc_173_mise_en_etat_familial')),
    ('protection', 'CA-QC'): _d(
        'Tutelle au majeur', 'Évaluations médicale et psychosociale disponibles, et mandat de protection envisagé ou homologué',
        'L’article 268 du Code civil du Québec permet d’ouvrir une tutelle au majeur inapte à prendre soin de lui-même ou à administrer ses biens et qui a besoin d’être représenté.',
        ('https://www.quebec.ca/justice-et-etat-civil/protection-legale/tutelle-au-majeur/demander-ouverture-tutelle',), (), ('CA-QC/appel',)),
    ('succession', 'CA-QC'): _d(
        'Liquidation d’une succession', 'Liquidateur en fonction, inventaire et avis de clôture de l’inventaire',
        'Selon l’article 632 du Code civil du Québec, le successible a six mois, à compter du jour où son droit s’est ouvert, pour délibérer et exercer son option. Ce délai est prolongé pour lui laisser soixante jours à '
        'compter de la clôture de l’inventaire.',
        ('https://www.quebec.ca/justice-et-etat-civil/testament-succession/succession/reglement-succession/inventaire-avis',),
        ('Option : six mois, avec au moins soixante jours après la clôture de l’inventaire (C.c.Q., art. 632).',), ('CA-QC/appel',)),
    ('mobilier', 'CA-QC'): _d(
        'Exécution mobilière', 'Avis d’exécution, huissier chargé du dossier et déclaration du tiers-saisi',
        'L’article 735 du Code de procédure civile permet de s’opposer à une saisie ou à une vente et d’en demander l’annulation.',
        ('https://www.quebec.ca/finances-impots-et-taxes/gestion-dettes/saisies/types-saisie-procedure',), ('Délai et effet de l’opposition [à vérifier].',), ('CA-QC/appel',)),
    ('immobilier', 'CA-QC'): _d(
        'Exécution immobilière', 'Inscription, avis, lot visé et mode de vente annoncé',
        'L’article 735 du Code de procédure civile permet de s’opposer à une saisie ou à une vente, y compris immobilière, et d’en demander l’annulation.',
        ('https://www.quebec.ca/finances-impots-et-taxes/gestion-dettes/saisies/saisie-immobiliere/a-propos',), ('Délai et effet de l’opposition, mise à prix [à vérifier].',), ('CA-QC/appel',)),
    ('penal', 'CA-QC'): _d(
        'Affaire criminelle ou pénale', 'Accusation criminelle ou constat d’infraction pénale, poursuivant et tribunal',
        'L’article 603 du Code criminel permet au prévenu d’examiner l’acte d’accusation, ses propres déclarations, la preuve et les pièces du dossier, dans les conditions qu’il prévoit.',
        ('https://justice.gc.ca/fra/sjc-csj/just/08.html',), ('Constat d’infraction à une loi du Québec : le Code de procédure pénale s’applique [à vérifier].', 'Délai d’appel [à vérifier].')),
    # ============================================================================================ CANADA (FÉDÉRAL)
    ('divorce', 'CA-FED'): _d(
        'Demande fondée sur la Loi sur le divorce', 'Province ou territoire où la demande est présentée, et résidence de chaque époux',
        'L’article 8 de la Loi sur le divorce fonde le divorce sur l’échec du mariage, établi notamment par une vie séparée pendant au moins un an.',
        ('https://laws-lois.justice.gc.ca/fra/lois/D-3.4/textecomplet.html', 'https://www.justice.gc.ca/fra/df-fl/fiches4-fact4.html'),
        ('La demande va au tribunal de la province ou du territoire : ses règles et ses formulaires s’appliquent.',)),
    ('pension', 'CA-FED'): _d(
        'Aliments en vertu de la Loi sur le divorce', 'Résidence des parents, fondement de la demande et table applicable',
        'Les articles 15.1 et 15.2 de la Loi sur le divorce permettent d’ordonner des aliments au profit d’un enfant ou d’un époux ; l’article 17 permet de modifier l’ordonnance.',
        ('https://laws-lois.justice.gc.ca/fra/lois/D-3.4/textecomplet.html', 'https://canada.justice.gc.ca/fra/pr-rp/lf-fl/enfant-child/guide/etap1-step1.html'),
        ('Parents non mariés : loi de la province ou du territoire.',)),
    ('mobilier', 'CA-FED'): _d(
        'Exécution d’une ordonnance de la Cour fédérale', 'Cour qui a rendu l’ordonnance et somme d’argent due',
        'Selon la règle 425 des Règles des Cours fédérales, une ordonnance de paiement s’exécute par bref de saisie-exécution, saisie-arrêt, ordonnance constituant une charge, nomination d’un séquestre judiciaire ou, dans le '
        'cas prévu, bref de séquestration.',
        ('https://laws-lois.justice.gc.ca/fra/reglements/DORS-98-106/TexteComplet.html',), ('Jugement d’une cour provinciale : utiliser la carte de la province.',), ('CA-FED/appel', 'CA-FED/appel_interlocutoire')),
    ('immobilier', 'CA-FED'): _d(
        'Charge sur un immeuble pour une ordonnance de la Cour fédérale', 'Cour qui a rendu l’ordonnance et province où se trouve l’immeuble',
        'La règle 458 des Règles des Cours fédérales permet au créancier judiciaire d’obtenir une charge provisoire sur un immeuble ou un bien réel du débiteur, puis une audience où celui-ci peut s’opposer à son maintien.',
        ('https://laws-lois.justice.gc.ca/fra/reglements/DORS-98-106/TexteComplet.html',), ('Inscription et vente de l’immeuble : règles de la province [à vérifier].',), ('CA-FED/appel', 'CA-FED/appel_interlocutoire')),
    ('penal', 'CA-FED'): _d(
        'Poursuite criminelle', 'Texte qui crée l’infraction, autorité qui poursuit et tribunal saisi',
        'L’article 603 du Code criminel permet au prévenu d’examiner l’acte d’accusation, ses propres déclarations, la preuve et les pièces du dossier, dans les conditions qu’il prévoit.',
        ('https://justice.gc.ca/fra/sjc-csj/just/08.html',), ('Une poursuite criminelle relève en principe des tribunaux de la province ou du territoire.', 'Délai d’appel [à vérifier].')),
    # ============================================================================================ BELGIQUE
    ('divorce', 'BE'): _d(
        'Divorce', 'Désunion irrémédiable ou consentement mutuel, et conventions déjà négociées',
        'L’article 229 de l’ancien Code civil permet le divorce lorsque le juge constate la désunion irrémédiable des époux.',
        (_DIV + 'be_fr',), ('Consentement mutuel : conventions préalables et délais [à vérifier].',), ('BE/appel', 'BE/opposition')),
    ('pension', 'BE'): _d(
        'Contribution alimentaire', 'Répartition des frais ordinaires et extraordinaires de l’enfant, ou demande entre ex-époux',
        'Selon l’article 203 de l’ancien Code civil, les père et mère assument les frais de l’enfant à proportion de leurs facultés, y compris après sa majorité si sa formation n’est pas achevée. L’article 1321 du Code judiciaire énumère '
        'les éléments que la décision sur la contribution doit indiquer.',
        (_PEN + 'be_fr',), ('Pension entre ex-époux : autres règles [à vérifier].',), ('BE/appel', 'BE/opposition')),
    ('protection', 'BE'): _d(
        'Administration judiciaire', 'Protection demandée pour la personne, les biens ou les deux, et mandat extrajudiciaire existant',
        'Les articles 492 et 492/1 de l’ancien Code civil permettent au juge de paix d’ordonner une mesure de protection judiciaire et de préciser les actes, relatifs à la personne ou aux biens, pour lesquels elle est protégée.',
        ('https://www.justice.belgium.be/fr/themes_et_dossiers/personnes_et_familles/protection_des_majeurs/protection_judiciaire/demander_une_mesure_de_protection_judiciaire',),
        ('Dépôt par le registre central et certificat médical circonstancié [à vérifier].',)),
    ('succession', 'BE'): _d(
        'Succession', 'Testament retrouvé : forme et dépositaire',
        'Selon l’article 4.37 du Code civil, l’héritier dispose de trois mois pour faire inventaire, puis de quarante jours pour délibérer sur son option.',
        (_SUC + 'be_fr',), ('Inventaire : trois mois, puis quarante jours pour délibérer (C. civ., art. 4.37). Point de départ à vérifier.',), ('BE/appel',)),
    ('mobilier', 'BE'): _d(
        'Saisie mobilière', 'Saisie conservatoire ou exécutoire, et exploit contesté',
        'L’article 1494 du Code judiciaire subordonne la saisie-exécution à un titre exécutoire et à une dette certaine et liquide. L’article 1395 confie les demandes relatives aux saisies au juge des saisies.',
        ('https://tribunaux-rechtbanken.be/fr/les-personnes-dans-les-tribunaux/magistrature-assise/le-juge-des-saisies', _EXE + 'be_fr'), ('Délai pour s’opposer à la vente ou à la mesure [à vérifier].',), ('BE/appel', 'BE/opposition')),
    ('immobilier', 'BE'): _d(
        'Saisie immobilière', 'Exploit de saisie, transcription et notaire désigné',
        'Les articles 1564 et 1567 du Code judiciaire règlent le commandement et l’exploit de saisie immobilière. Selon l’article 1569, la transcription de la saisie vaut pour trois ans.',
        ('https://tribunaux-rechtbanken.be/fr/les-personnes-dans-les-tribunaux/magistrature-assise/le-juge-des-saisies',), ('Transcription de la saisie : trois ans (C. jud., art. 1569). Renouvellement à vérifier.',), ('BE/appel',)),
    ('penal', 'BE'): _d(
        'Procédure pénale', 'Phase (information, instruction ou audience) et qualité de la personne entendue',
        'L’article 203 du Code d’instruction criminelle fixe à trente jours le délai pour faire appel d’un jugement pénal.',
        (_PENAL + 'be_en',), ('Appel : trente jours (C.i.cr., art. 203). Point de départ et requête à vérifier.', 'Entrée en vigueur du nouveau code pénal [à vérifier].')),
    # ============================================================================================ SUISSE
    ('divorce', 'CH'): _d(
        'Divorce', 'Requête commune complète ou partielle, ou demande unilatérale, et effets encore litigieux',
        'Les articles 111 et 112 du Code civil règlent le divorce sur requête commune, avec accord complet ou avec accord partiel sur les effets du divorce.',
        ('https://www.ch.ch/en/family-and-partnership/divorce/divorce-procedure/',), ('Demande unilatérale : durée de séparation exigée [à vérifier].',), ('CH/appel', 'CH/tribunal_federal')),
    ('pension', 'CH'): _d(
        'Contribution d’entretien', 'Charges établies pour chaque ménage et personne qui a droit à l’entretien',
        'Selon l’article 285 du Code civil, la contribution d’entretien correspond aux besoins de l’enfant ainsi qu’à la situation et aux ressources de ses père et mère.',
        ('https://www.ch.ch/en/family-and-partnership/divorce/effects-of-divorce/',), ('Méthode de calcul suivie par le tribunal du canton [à vérifier].',), ('CH/appel', 'CH/tribunal_federal')),
    ('protection', 'CH'): _d(
        'Curatelle d’un majeur', 'Autorité de protection du canton et type d’appui qui correspond au besoin',
        'L’article 390 du Code civil permet d’instituer une curatelle lorsqu’une personne majeure est empêchée d’assurer elle-même la sauvegarde de ses intérêts pour une cause que la loi énumère.',
        ('https://www.vd.ch/justice/curatelles-et-tutelles/types-de-curatelles',), ('La page citée est celle du canton de Vaud : chercher celle du canton retenu.', 'Délai de recours contre la décision de l’autorité [à vérifier].')),
    ('succession', 'CH'): _d(
        'Succession', 'Certificat d’héritier ou autre document cantonal qui atteste la qualité invoquée',
        'L’article 567 du Code civil fixe à trois mois le délai pour répudier la succession.',
        ('https://www.ch.ch/fr/documents-et-extraits/certificat-d-heritier/',), ('Répudiation : trois mois (CC, art. 567). Point de départ différent selon l’héritier.',)),
    ('mobilier', 'CH'): _d(
        'Poursuite pour dettes', 'Office, numéro de poursuite, commandement de payer et état de l’opposition',
        'L’article 74 de la loi fédérale sur la poursuite pour dettes et la faillite permet de former opposition au commandement de payer dans les dix jours de sa notification. L’article 17 ouvre la plainte contre une mesure de l’office, dans '
        'les dix jours également.',
        ('https://www.ch.ch/fr/impots-et-finances/dettes--poursuites-et-faillites/poursuites/', 'https://www.ge.ch/document/comprendre-procedure-poursuite'),
        ('Plainte à l’autorité de surveillance : dix jours (LP, art. 17).',), ('CH/commandement',)),
    ('immobilier', 'CH'): _d(
        'Réalisation d’un gage immobilier', 'Poursuite en réalisation de gage ou saisie, office et avis reçu',
        'Selon l’article 154 de la loi fédérale sur la poursuite pour dettes et la faillite, le créancier peut requérir la réalisation d’un gage immobilier six mois au plus tôt et deux ans au plus tard après la notification du commandement de payer.',
        ('https://www.ch.ch/fr/impots-et-finances/dettes--poursuites-et-faillites/poursuites/',),
        ('Réquisition de vente : entre six mois et deux ans après le commandement de payer (LP, art. 154).', 'Plainte à l’autorité de surveillance : dix jours (LP, art. 17).'), ('CH/commandement',)),
    ('penal', 'CH'): _d(
        'Procédure pénale', 'Décision du ministère public et preuve de sa notification',
        'L’article 354 du Code de procédure pénale permet de former opposition à une ordonnance pénale dans les dix jours.',
        ('https://justice.ge.ch/fr/contenu/ministere-public',), ('Ordonnance pénale : opposition dans les dix jours (CPP, art. 354). Sans opposition, elle devient définitive.',)),
    # ============================================================================================ ALLEMAGNE
    ('divorce', 'DE'): _d(
        'Ehescheidung', 'Trennungszeitpunkt und Haltung jedes Ehegatten zur Scheidung',
        'Nach § 1565 BGB kann eine Ehe geschieden werden, wenn sie gescheitert ist. Leben die Ehegatten noch kein Jahr getrennt, setzt die Scheidung eine unzumutbare Härte voraus.',
        (_DIV + 'de_en',), ('Versorgungsausgleich und Folgesachen [zu prüfen].', 'Rechtsmittelfrist in Familiensachen (FamFG, nicht ZPO) [zu prüfen].')),
    ('pension', 'DE'): _d(
        'Unterhalt', 'Kindesunterhalt, Trennungsunterhalt oder nachehelicher Unterhalt, und für welchen Zeitraum',
        'Nach § 1610 BGB bestimmt sich das Maß des Unterhalts nach der Lebensstellung der bedürftigen Person und umfasst ihren gesamten Lebensbedarf einschließlich der Kosten einer angemessenen Ausbildung.',
        (_PEN + 'de_en',), ('Rückwirkender Unterhalt: Aufforderung oder Verzug belegen [zu prüfen].', 'Rechtsmittelfrist in Familiensachen (FamFG, nicht ZPO) [zu prüfen].')),
    ('protection', 'DE'): _d(
        'Rechtliche Betreuung', 'Aufgabenbereiche, in denen Hilfe nötig ist, und ob eine Vollmacht genügt',
        'Nach § 1814 BGB bestellt das Betreuungsgericht für eine volljährige Person eine Betreuung, wenn sie ihre Angelegenheiten aufgrund einer Krankheit oder Behinderung rechtlich nicht besorgen kann und die Betreuung erforderlich ist.',
        ('https://www.gesetze-im-internet.de/bgb/__1814.html',), ('Beschwerdefrist gegen die Entscheidung [zu prüfen].',)),
    ('succession', 'DE'): _d(
        'Nachlass', 'Testament, Erbvertrag oder Erbschein, und Zeitpunkt der Kenntnis vom Erbfall',
        'Nach § 1944 BGB beträgt die Ausschlagungsfrist sechs Wochen ab Kenntnis vom Anfall und vom Grund der Berufung; sie beträgt sechs Monate, wenn der Erblasser seinen letzten Wohnsitz nur im Ausland hatte oder sich der Erbe bei Fristbeginn im Ausland aufhält.',
        (_SUC + 'de_fr',), ('Ausschlagung: sechs Wochen, bei Auslandsbezug sechs Monate (BGB § 1944).',)),
    ('mobilier', 'DE'): _d(
        'Zwangsvollstreckung in das bewegliche Vermögen', 'Gerichtsvollzieher oder Vollstreckungsgericht, und angegriffene Maßnahme',
        'Nach § 766 ZPO entscheidet das Vollstreckungsgericht über Erinnerungen gegen die Art und Weise der Zwangsvollstreckung.',
        (_EXE + 'de_fr',), ('Einwendungen gegen den Anspruch selbst: eigener Rechtsbehelf [zu prüfen].',), ('DE/beschwerde',)),
    ('immobilier', 'DE'): _d(
        'Zwangsversteigerung', 'Zwangsversteigerung oder Zwangsverwaltung, Anordnungsbeschluss und Vollstreckungsgericht',
        'Nach § 15 ZVG ordnet das Vollstreckungsgericht die Zwangsversteigerung eines Grundstücks auf Antrag an.',
        ('https://www.gesetze-im-internet.de/zvg/__1.html', _EXE + 'de_fr'), ('Antrag auf einstweilige Einstellung: Frist [zu prüfen].',)),
    ('penal', 'DE'): _d(
        'Strafverfahren', 'Ermittlungs-, Zwischen- oder Hauptverfahren, und Stand der Akteneinsicht',
        'Nach § 147 StPO kann die Verteidigung die Akten einsehen, soweit nicht eine gesetzliche Ausnahme greift. Nach § 410 StPO kann gegen einen Strafbefehl innerhalb von zwei Wochen nach Zustellung Einspruch eingelegt werden.',
        (_PENAL + 'de_fr',), ('Strafbefehl: Einspruch innerhalb von zwei Wochen nach Zustellung (StPO § 410).', 'Berufung und Revision: Fristen [zu prüfen].')),
    # ============================================================================================ ESPAGNE
    ('divorce', 'ES'): _d(
        'Divorcio', 'Existencia de convenio regulador y puntos controvertidos sobre los hijos o la vivienda',
        'Conforme a los artículos 81 y 86 del Código Civil, el divorcio puede pedirse una vez transcurridos tres meses desde la celebración del matrimonio, sin necesidad de ese plazo cuando se acredite un riesgo para el cónyuge que lo pide o para los hijos.',
        (_DIV + 'es_fr',), ('Actividad negociadora previa: comprobar si se exige en esta materia [por comprobar].',), ('ES/apelacion',)),
    ('pension', 'ES'): _d(
        'Alimentos', 'Distinción entre alimentos, gastos extraordinarios y posible prestación entre cónyuges',
        'Conforme al artículo 146 del Código Civil, la cuantía de los alimentos es proporcionada a los medios de quien los da y a las necesidades de quien los recibe.',
        (_PEN + 'es_fr',), ('Fecha desde la que se deben los alimentos [por comprobar].',), ('ES/apelacion',)),
    ('protection', 'ES'): _d(
        'Medidas de apoyo', 'Voluntad y preferencias conocidas, y apoyo voluntario o guarda de hecho existente',
        'Conforme al artículo 249 del Código Civil, las medidas de apoyo respetan la voluntad, los deseos y las preferencias de la persona, y las de origen legal o judicial solo proceden en defecto o por insuficiencia de la voluntad de la persona de que se trate.',
        ('https://www.boe.es/diario_boe/txt.php?id=BOE-A-2021-9233',), ('Expediente de jurisdicción voluntaria o juicio, y plazo de recurso [por comprobar].',)),
    ('succession', 'ES'): _d(
        'Sucesión', 'Última residencia, vecindad civil si procede, y testamento o pacto aportado',
        'Conforme al artículo 998 del Código Civil, la herencia puede aceptarse pura y simplemente o a beneficio de inventario.',
        (_SUC + 'es_fr',), ('Ley aplicable: artículo 9.8 del Código Civil y Reglamento europeo de sucesiones, que deben leerse juntos [por comprobar].', 'Plazo del beneficio de inventario y del impuesto [por comprobar].')),
    ('mobilier', 'ES'): _d(
        'Ejecución y embargo de bienes', 'Título ejecutivo, resolución que despacha la ejecución y bien embargado',
        'Conforme al artículo 556 de la Ley de Enjuiciamiento Civil, el ejecutado puede oponerse a la ejecución de resoluciones procesales dentro de los diez días siguientes a la notificación del auto que la despacha. El artículo 592 fija el orden de los embargos.',
        ('https://www.boe.es/eli/es/l/2000/01/07/1/con', _EXE + 'es_en'), ('Título no judicial: motivos de oposición distintos [por comprobar].',), ('ES/oposicion_ejecucion',)),
    ('immobilier', 'ES'): _d(
        'Ejecución sobre bien inmueble', 'Ejecución hipotecaria u otra, datos registrales, tasación y anuncio de subasta',
        'Conforme al artículo 695 de la Ley de Enjuiciamiento Civil, en la ejecución hipotecaria la oposición del ejecutado se limita a los motivos que ese artículo enumera.',
        ('https://www.boe.es/eli/es/l/2000/01/07/1/con', _EXE + 'es_en'), ('El plazo indicado es el de la oposición general (LEC, art. 556): comprobar el de la ejecución hipotecaria.', 'Cláusulas abusivas y vivienda habitual [por comprobar].'),
        ('ES/oposicion_ejecucion',)),
    ('penal', 'ES'): _d(
        'Proceso penal', 'Fase del procedimiento y diligencias conocidas',
        'El artículo 118 de la Ley de Enjuiciamiento Criminal reconoce a la persona a quien se atribuye un hecho punible el derecho de defensa, que incluye ser informada de los hechos y examinar las actuaciones.',
        (_PENAL + 'es_en',), ('Plazos de recurso según el procedimiento [por comprobar].',)),
    # ============================================================================================ FINLANDE
    ('divorce', 'FI'): _d(
        'Avioero', 'Hakemuksen vaihe, harkinta-aika ja mahdollinen aiempi erillään asuminen',
        'Avioliittolain (234/1929) 25 §:n mukaan puolisolla on oikeus saada avioero harkinta-ajan jälkeen. Harkinta-aikaa ei tarvita, jos puolisot ovat asuneet keskeytyksettä erillään vähintään kaksi vuotta.',
        ('https://www.oikeus.fi/en/themes/family-matters/divorce/',), ('Harkinta-ajan jälkeinen vaatimus: määräaika [tarkistettava].',), ('FI/intention', 'FI/appel')),
    ('pension', 'FI'): _d(
        'Lapsen elatusapu', 'Voimassa oleva sopimus tai päätös ja kattamatta jäävä tarve',
        'Lapsen elatuksesta annetun lain (704/1975) 1 §:n mukaan lapsella on oikeus riittävään elatukseen.',
        (_PEN + 'fi_fr',), ('Taannehtiva vaatimus: enimmäisaika [tarkistettava].',), ('FI/intention', 'FI/appel')),
    ('protection', 'FI'): _d(
        'Edunvalvonta', 'Edunvalvontavaltuutus tai valtakirja ja toimet, joihin edustajaa tarvitaan',
        'Holhoustoimesta annetun lain (442/1999) 8 §:n mukaan täysi-ikäiselle voidaan määrätä edunvalvoja, jos hän on sairauden tai muun laissa mainitun syyn vuoksi kykenemätön valvomaan etuaan eikä asioita saada hoidettua muulla tavoin.',
        ('https://www.suomi.fi/guides/guardianship/when-a-loved-one-needs-a-guardian/applying-for-guardianship',), ('Muutoksenhaku viranomaisen tai tuomioistuimen päätökseen [tarkistettava].',)),
    ('succession', 'FI'): _d(
        'Perunkirjoitus ja perintö', 'Onko perukirja laadittu, ketkä ovat osakkaita ja mitä omaisuutta puuttuu',
        'Perintökaaren (40/1965) 20 luvun 1 §:n mukaan perunkirjoitus on toimitettava kolmen kuukauden kuluessa kuolemasta, jollei määräaikaa ole pidennetty.',
        (_SUC + 'fi_fr',), ('Perunkirjoitus: kolme kuukautta kuolemasta (PK 20:1). Pidennys haettava ajoissa.', 'Perinnöstä luopuminen ja testamentin moite [tarkistettava].')),
    ('mobilier', 'FI'): _d(
        'Ulosotto', 'Ulosottoperuste ja ulosottoviranomaisen toimi, johon haetaan muutosta',
        'Ulosottokaaren (705/2007) 11 luvun 5 §:n mukaan ulosottovalituksen määräaika on kolme viikkoa.',
        (_EXE + 'fi_en',), ('Ulosottovalitus: kolme viikkoa (UK 11:5). Määräajan alkaminen tarkistettava.',)),
    ('immobilier', 'FI'): _d(
        'Kiinteistön ulosmittaus ja myynti', 'Arvio, myyntiehdot tai myynti-ilmoitus, jonka ulosottoviranomainen on antanut',
        'Ulosottokaaren (705/2007) 11 luvun 5 §:n mukaan ulosottovalituksen määräaika on kolme viikkoa.',
        (_EXE + 'fi_en',), ('Ulosottovalitus: kolme viikkoa (UK 11:5). Määräajan alkaminen tarkistettava.', 'Vakituisen asunnon suoja [tarkistettava].')),
    ('penal', 'FI'): _d(
        'Rikosasia', 'Vaihe (esitutkinta, syyteharkinta tai oikeudenkäynti) ja saatavilla oleva esitutkinta-aineisto',
        'Esitutkintalain (805/2011) 4 luvun 15 § sääntelee asianosaisen oikeutta saada tieto seikoista, jotka voivat tai ovat voineet vaikuttaa asian käsittelyyn, ja tämän oikeuden rajoituksia.',
        (_PENAL + 'fi_fr',), (), ('FI/intention', 'FI/appel')),
    # ============================================================================================ ANGLETERRE ET PAYS DE GALLES
    ('divorce', 'UK-EAW'): _d(
        'Divorce', 'Sole or joint application, stage reached (conditional or final order) and any separate financial case',
        'Under section 1 of the Matrimonial Causes Act 1973, one or both spouses may apply with a statement that the marriage has broken down irretrievably. A conditional order may be made 20 weeks after the start of proceedings, and a final order six weeks later.',
        ('https://www.gov.uk/divorce/finalise-your-divorce',), ('Conditional order after 20 weeks, final order after a further six weeks (Matrimonial Causes Act 1973, s 1).', 'Financial claims before the final order [to be checked].')),
    ('pension', 'UK-EAW'): _d(
        'Child maintenance', 'Private arrangement or Child Maintenance Service case, and any separate claim between spouses',
        'Under section 1 of the Child Support Act 1991, each parent of a qualifying child is responsible for maintaining the child.',
        ('https://www.gov.uk/child-maintenance-service',), ('Whether the court or the Child Maintenance Service has jurisdiction [to be checked].',)),
    ('protection', 'UK-EAW'): _d(
        'Court of Protection', 'The specific decision for which capacity is in question, and any attorney or deputy already authorised',
        'Under section 16 of the Mental Capacity Act 2005, the court may make the decision on behalf of a person who lacks capacity, or appoint a deputy. A decision of the court is preferred to the appointment of a deputy, whose powers must be as limited as is reasonably practicable.',
        ('https://www.gov.uk/become-deputy',), ('Capacity is assessed for each decision, not in general.', 'Time limit for reconsideration or appeal [to be checked].')),
    ('succession', 'UK-EAW'): _d(
        'Probate and estate', 'Executor named in the will, and grant applied for, issued or disputed',
        'Under section 4 of the Inheritance (Provision for Family and Dependants) Act 1975, an application for provision must be made within six months of the first grant of representation, unless the court gives permission.',
        ('https://www.gov.uk/applying-for-probate/if-theres-a-will',), ('Claim for provision: six months from the grant (1975 Act, s 4).', 'Inheritance tax steps before the grant [to be checked].')),
    ('mobilier', 'UK-EAW'): _d(
        'Enforcement of a money judgment', 'Judgment unpaid, and route used (taking control of goods, or money held by a third party)',
        'Section 62 of the Tribunals, Courts and Enforcement Act 2007 provides for the procedure for taking control of goods and selling them to recover a sum of money.',
        ('https://www.gov.uk/make-court-claim-for-money/enforce-a-judgment',), ('Judgment older than six years: permission may be needed [to be checked].',), ('GB-EAW/avis_audience', 'GB-EAW/appel')),
    ('immobilier', 'UK-EAW'): _d(
        'Charging order and sale', 'Charging order already made, and whether a separate application for sale is planned',
        'Under section 1 of the Charging Orders Act 1979, the court may impose a charge on the debtor’s property to secure money due under a judgment or order, taking into account all the circumstances of the case.',
        ('https://www.gov.uk/make-court-claim-for-money/enforce-a-judgment', 'https://www.justice.gov.uk/courts/procedure-rules/civil/rules/part73'),
        ('Time to object to an interim charging order (CPR Part 73) [to be checked].',), ('GB-EAW/avis_audience', 'GB-EAW/appel')),
    ('penal', 'UK-EAW'): _d(
        'Criminal proceedings', 'Magistrates’ Court or Crown Court, and position recorded on each charge',
        'Section 3 of the Criminal Procedure and Investigations Act 1996 requires the prosecutor to disclose material which might reasonably be considered capable of undermining the prosecution case or of assisting the accused.',
        ('https://www.gov.uk/courts',), ('Defence statement and appeal time limits [to be checked].',)),
    # ============================================================================================ ONTARIO
    ('divorce', 'CA-ON'): _d(
        'Divorce', 'Simple or joint application, or divorce with other claims, and court file number',
        'Section 8 of the Divorce Act bases divorce on breakdown of the marriage, which may be shown by living separate and apart for at least one year. Section 15.1 allows the court to order child support.',
        ('https://www.ontario.ca/document/guide-procedures-family-court/steps-filing-application',), ('Property claims between spouses: time limits [to be checked].', 'Appeal period in family matters [to be checked].')),
    ('pension', 'CA-ON'): _d(
        'Child or spousal support', 'Child or spousal support, and financial statements already exchanged',
        'Under section 31 of the Family Law Act, every parent must support, to the extent of their capacity, an unmarried child who is a minor, who is in a full-time programme of education, or who cannot withdraw from the charge of the parents because of illness, disability or another cause.',
        ('https://www.ontario.ca/document/guide-procedures-family-court/financial-disclosure', 'https://canada.justice.gc.ca/fra/pr-rp/lf-fl/enfant-child/guide/etap1-step1.html'),
        ('Married spouses seeking a divorce: the Divorce Act applies instead.', 'Appeal period in family matters [to be checked].')),
    ('protection', 'CA-ON'): _d(
        'Guardianship of an adult', 'Property, personal care or both, and any power of attorney in force',
        'Under section 22 of the Substitute Decisions Act, 1992, the court may appoint a guardian of property for a person who is incapable of managing property if decisions need to be made on that person’s behalf.',
        ('https://www.ontario.ca/laws/statute/92s30',), ('Guardianship of the person follows other sections [to be checked].',)),
    ('succession', 'CA-ON'): _d(
        'Estate trustee', 'Will, certificate of appointment, and the asset for which proof of authority is required',
        'Rule 74 of the Rules of Civil Procedure governs certificates of appointment of estate trustee in non-contentious matters.',
        ('https://www.ontario.ca/page/apply-probate-estate',), ('Spouse’s election and dependants’ claims: time limits [to be checked].',), ('CA-ON/appel',)),
    ('mobilier', 'CA-ON'): _d(
        'Enforcement of a judgment against goods or debts', 'Garnishment or writ against personal property, and court that made the judgment',
        'The Execution Act governs the enforcement of writs of execution, including the seizure and sale of the debtor’s property by the sheriff.',
        ('https://www.ontario.ca/document/guide-procedures-small-claims-court/after-judgment',), ('The guide cited is limited to Small Claims Court: do not reuse its forms elsewhere.', 'Section of the Execution Act for the asset concerned [to be checked].')),
    ('immobilier', 'CA-ON'): _d(
        'Writ against land', 'County or district, property and writ, and whether registration or sale is sought',
        'Section 9 of the Execution Act allows the sheriff to seize and sell the debtor’s lands under a writ. Under rule 60.07(18) of the Rules of Civil Procedure, no sale of land may take place until six months after the writ was filed with the sheriff.',
        ('https://www.ontario.ca/document/guide-procedures-small-claims-court/after-judgment',), ('No sale of land until six months after the writ was filed (r. 60.07(18)).', 'Renewal of the writ [to be checked].')),
    ('penal', 'CA-ON'): _d(
        'Criminal trial', 'Charges, disclosure received and trial date',
        'Section 603 of the Criminal Code allows an accused to inspect the indictment, their own statement, the evidence and the exhibits, on the terms it sets out.',
        ('https://www.ontariocourts.ca/ocj/files/guides/Guide-for-accused-persons-in-criminal-trials-EN.pdf',), ('Provincial offence: the Provincial Offences Act applies instead [to be checked].', 'Appeal period [to be checked].')),
}

# Combinaisons sans contenu fiable : la carte le dit et oriente, sans créer de document.
ORIENTATIONS = {
    ('protection', 'CA-FED'): 'La protection d’un majeur relève de la province ou du territoire, pas du droit fédéral canadien. Choisissez le Québec ou l’Ontario comme droit du dossier.',
    ('succession', 'CA-FED'): 'Une succession relève de la province ou du territoire, pas du droit fédéral canadien. Choisissez le Québec ou l’Ontario comme droit du dossier.',
}

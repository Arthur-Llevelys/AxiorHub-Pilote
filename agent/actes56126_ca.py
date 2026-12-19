"""5.6.126 : actes juridiques et judiciaires canadiens (Québec, Ontario, fédéral) — trames de STRUCTURE À L'ÉTAT DE BROUILLON.

Règles (celles de ``bibliotheque_droits56108``, lot QB de la 5.6.120) :
  - chaque trame est rédigée POUR son droit et dans une langue d'usage de ce droit (Québec : français ; Ontario et fédéral : anglais) ;
    aucune n'est la traduction d'un acte français ;
  - formulaires judiciaires officiels (Ontario 14A, 18A, 4D, 37A ; Cour fédérale 171A, 301 ; protocole de l'instance de la Cour supérieure) :
    la trame suit leur STRUCTURE et leurs rubriques, nomme le formulaire et rappelle de rédiger l'acte définitif sur le formulaire en vigueur ;
    le libellé officiel (avis au défendeur, attestations) n'est jamais reproduit ;
  - chaque référence citée (article, règle, formulaire, seuil, délai) a été contrôlée le 2026-12-18 sur une source officielle (LégisQuébec,
    Lois-en-ligne de l'Ontario, Lois et règlements du Canada, lues au travers de la copie LibreJustice, et avis du Barreau du Québec) ; ce qui
    n'a pas pu l'être reste « [À VÉRIFIER] » / « [TO BE CHECKED] », sans numéro ;
  - aucune trame n'est livrée « validée » : relecteur vide, expérimentale tant qu'un avocat du ressort ne l'a pas relue (``modeles5684``) ;
  - données fictives seulement.

Branchement (une ligne chacun, hors de ce module) : ``TEMPLATES`` dans ``bibliotheque5639.BUILTIN`` et ``QUESTIONS`` dans
``bibliotheque_droits56108.QUESTIONS``.
"""
from .bibliotheque_droits56108 import CONSEIL, PROCEDURE, _QC_ENTETE, _R, _q, _signataires, _t

REDACTION = '2026-12-18'
_V = 'vérifié le 2026-12-18'
_PORTEE = {
    'CA-QC': 'CA-QC — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un avocat du Québec ne l’a pas relue et validée',
    'CA-ON': 'CA-ON — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un avocat autorisé à exercer en Ontario ne l’a pas relue '
             'et validée',
    'CA-FED': 'CA-FED — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un avocat habilité devant la Cour fédérale ne l’a pas '
              'relue et validée',
}
_LIEU = {'CA-QC': 'Québec', 'CA-ON': 'Ontario', 'CA-FED': 'Canada, fédéral'}


def _tc(ident, droit, langue, categorie, type_acte, matiere, titre, resume_fr, resume_en, mots, variables, clauses, texte, sources, profils=(),
        formulaire=''):
    lieu = _LIEU[droit]
    t = _t(ident, droit, langue, categorie, type_acte, titre, _R(resume_fr, resume_en, 'Struktur (%s): %s' % (lieu, titre),
                                                                  'Estructura (%s): %s' % (lieu, titre)), mots, variables, clauses, texte, sources, profils)
    t.update(territoire=droit, matiere=matiere, version_trame=1, redaction_le=REDACTION, relecteur='', trame_structure=True, portee=_PORTEE[droit],
             formulaire_officiel=formulaire)
    return t


# ================================================================================================ sources contrôlées (Québec)
_LQ = 'LégisQuébec (copie LibreJustice)'
S_QC_PROTOCOLE = 'Code de procédure civile, RLRQ c C-25.01, art. 148 (contenu du protocole), 149 (dépôt : 45 jours, trois mois en matière ' \
                 'familiale), 150 (examen par le tribunal) et 173 (mise en état : six mois, un an en matière familiale) — %s — %s' % (_LQ, _V)
S_QC_FORMULAIRE = 'Barreau du Québec, avis aux membres du 21 septembre 2026 : formulaire de protocole de l’instance en matière civile ' \
                  'obligatoire dans tous les districts de la Cour supérieure depuis le 8 septembre 2026 — %s (numéro du formulaire : à vérifier)' % _V
S_QC_INJONCTION = 'Code de procédure civile, RLRQ c C-25.01, art. 509 à 515 (injonction) et art. 106, al. 2 (déclaration sous serment exigée ' \
                  'en matière d’injonction interlocutoire) — %s — %s' % (_LQ, _V)
S_QC_TRAVAIL = 'Code civil du Québec, art. 2085 à 2097 (contrat de travail) — %s — %s' % (_LQ, _V)
S_QC_LNT = 'Loi sur les normes du travail, RLRQ c N-1.1, art. 82 (avis de cessation d’emploi), 93 (ordre public), 124 (plainte : deux ans ' \
           'de service continu, 45 jours) — %s — %s' % (_LQ, _V)
S_QC_CLF = 'Charte de la langue française, RLRQ c C-11, art. 41 (contrat individuel de travail rédigé en français ; autre langue à la ' \
           'volonté expresse des parties) — %s — %s' % (_LQ, _V)
S_QC_BAIL = 'Code civil du Québec, art. 1851 (louage), 1870-1871 (sous-location, cession, refus pour motif sérieux, 15 jours), 1879 ' \
            '(reconduction tacite), 1882 (résiliation du bail à durée indéterminée), 1887 (aliénation du bien, bail inscrit) — %s — %s' % (_LQ, _V)
S_QC_PC = 'Code de procédure civile, RLRQ c C-25.01, art. 536 (15 000 $ ; personne morale : au plus 10 salariés), 542 (représentation, aide ' \
          'de l’avocat), 543 (formulaires du greffe), 544 (contenu de la demande), 545 (admissibilité, pièces dans les 10 jours), 546-547 ' \
          '(avis au défendeur et options) — %s — %s' % (_LQ, _V)

# ================================================================================================ sources contrôlées (Ontario, fédéral)
_EL = 'Lois-en-ligne de l’Ontario (copie LibreJustice ; à recontrôler sur ontario.ca/laws si une modification de 2026 n’y figure pas)'
S_ON_RULES = 'Règles de procédure civile, R.R.O. 1990, Règl. 194, règles 4.06 (affidavit, formule 4D), 18.01-18.02 (défense, formules 18A ' \
             'et 18B), 25.06 (actes de procédure), 37.01, 37.06 et 37.07 (motion, formule 37A, signification sept jours avant), 76.02 ' \
             '(procédure simplifiée : 200 000 $ ; formule 14A) — %s — %s' % (_EL, _V)
S_ON_REFORME = 'Révision des règles civiles de l’Ontario (rapport final du 15 décembre 2025) : réforme annoncée, non en vigueur à notre ' \
               'connaissance ; Règl. de l’Ont. 275/26 en vigueur le 1er septembre 2026 (citations dans les mémoires et rapports d’expert) — ' \
               'à vérifier avant chaque dépôt'
S_ON_PETITES = 'Règl. de l’Ont. 626/00, art. 1 (1) : plafond de la Cour des petites créances 50 000 $ (depuis le 1er octobre 2025) — %s — %s' % (_EL, _V)
S_ON_PRESCRIPTION = 'Loi de 2002 sur la prescription des actions, L.O. 2002, chap. 24, annexe B, art. 4 (délai de base de deux ans) — %s — %s' % (_EL, _V)
S_ON_ESA = 'Loi de 2000 sur les normes d’emploi, L.O. 2000, chap. 41, art. 5 (aucune renonciation), 57 (préavis), 64 (indemnité de ' \
           'cessation d’emploi), 67.2 (clauses de non-concurrence interdites, exceptions) — %s — %s' % (_EL, _V)
S_ON_ESA_INFO = 'Règl. de l’Ont. 285/01, art. 1.2 (renseignements écrits avant le premier jour de travail, employeurs de 25 employés ou plus, ' \
                'depuis le 1er juillet 2025) — %s — %s' % (_EL, _V)
S_ON_CTA = 'Loi sur la location commerciale, L.R.O. 1990, chap. L.7, art. 19 (2) (avis avant déchéance hors loyer) et 23 (consentement à la ' \
           'cession non refusé déraisonnablement) — %s — %s' % (_EL, _V)
_JL = 'Lois et règlements du Canada (copie LibreJustice)'
S_FED_RULES_ACTION = 'Règles des Cours fédérales, DORS/98-106, règles 171 (formule 171A), 182 (contenu : mention 50 000 $, action ' \
                     'simplifiée), 204 (défense : 30 ou 60 jours, +10 jours), 292 (action simplifiée : 100 000 $) — %s — %s' % (_JL, _V)
S_FED_RULES_JR = 'Règles des Cours fédérales, DORS/98-106, règles 301 (avis de demande, formule 301) et 304 (signification dans les 10 jours, ' \
                 'preuve dans les 10 jours) — %s — %s' % (_JL, _V)
S_FED_LCF = 'Loi sur les Cours fédérales, L.R.C. 1985, ch. F-7, art. 18.1 (2) (30 jours, prorogation) et 18.1 (4) (motifs) — %s — %s' % (_JL, _V)

# ================================================================================================ QUÉBEC (français)
QC = [
    _tc('qc_protocole_instance', 'CA-QC', 'fr', PROCEDURE, 'protocole-instance', 'Civil et commercial',
        'Protocole de l’instance — fiche de préparation (Québec)',
        'Fiche de préparation du protocole de l’instance (C.p.c., art. 148) : questions en litige, modes privés, moyens préliminaires, '
        'interrogatoires, expertises, défense, preuve, incidents, notification, échéancier. Le dépôt se fait sur le formulaire de la Cour.',
        'Worksheet to prepare the case protocol (Québec C.C.P., art. 148); filing is made on the court’s mandatory form.',
        ('protocole de l’instance', 'protocole', 'échéancier de l’instance', 'case protocol'),
        [('tribunal', 'Tribunal', 'Cour supérieure'), ('district', 'District judiciaire', ''), ('numero_dossier', 'Numéro du dossier', ''),
         ('demandeur', 'Partie demanderesse', ''), ('defendeur', 'Partie défenderesse', ''), ('avocat_demande', 'Avocat de la partie demanderesse', ''),
         ('avocat_defense', 'Avocat de la partie défenderesse', ''), ('date_signification', 'Date de signification de l’avis d’assignation', ''),
         ('questions_litige', 'Questions en litige', ''), ('conventions', 'Conventions et engagements des parties', ''),
         ('modes_prives', 'Considération portée aux modes privés de prévention et de règlement des différends', ''),
         ('moyens_preliminaires', 'Moyens préliminaires et mesures de sauvegarde', ''), ('interrogatoires', 'Interrogatoires préalables (nombre, durée)', ''),
         ('expertises', 'Expertises (nature ; à défaut d’expertise commune, motifs)', ''), ('defense', 'Défense : orale ou écrite, et délai', ''),
         ('preuve', 'Constitution et communication de la preuve (modalités, délais)', ''), ('incidents', 'Incidents prévisibles', ''),
         ('notification', 'Modes de notification retenus', ''), ('frais', 'Temps requis et coûts prévisibles des frais de justice', ''),
         ('date_acte', 'Date', '')],
        [('matiere_familiale', 'Matière familiale (délais allongés)', False), ('conference_reglement', 'Conférence de règlement à l’amiable envisagée', False),
         ('prolongation', 'Prolongation du délai de mise en état demandée', False), ('complement', 'Complément au protocole (points non déterminés '
                                                                                                  'ou en désaccord)', False)],
        _QC_ENTETE + ['{{demandeur}}, partie demanderesse', 'c.', '{{defendeur}}, partie défenderesse',
                      '# PROTOCOLE DE L’INSTANCE — FICHE DE PRÉPARATION',
                      'FORMULAIRE OFFICIEL : à la Cour supérieure, le protocole se dépose sur le formulaire de la Cour en vigueur, obligatoire dans '
                      'tous les districts depuis le 8 septembre 2026. Cette fiche sert à le préparer et à en convenir ; elle ne le remplace pas. '
                      '[À VÉRIFIER : numéro et version du formulaire en vigueur au dépôt ; formulaire propre à la Cour du Québec, le cas échéant].',
                      '## Délais', 'Avis d’assignation signifié le {{date_signification}}. Dépôt au greffe dans les 45 jours de cette signification'
                      '[[si matiere_familiale]] — en matière familiale : dans les trois mois[[fin]] (C.p.c., art. 149). Le protocole convenu entre '
                      'avocats est notifié aux parties, sauf si elles l’ont signé (art. 149).',
                      'Examen par le tribunal dans les 20 jours suivant le dépôt (art. 150). Mise en état dans un délai de rigueur de '
                      '[[si matiere_familiale]]un an[[sinon]]six mois[[fin]] à compter de l’acceptation du protocole (art. 173).',
                      '## Avocats', 'Partie demanderesse : {{avocat_demande}}. Partie défenderesse : {{avocat_defense}}.',
                      '## Questions en litige', '{{questions_litige}}', '## Conventions et engagements', '{{conventions}}',
                      '## Modes privés de prévention et de règlement des différends', '{{modes_prives}}',
                      '[[si conference_reglement]]', 'Les parties envisagent une conférence de règlement à l’amiable [À COMPLÉTER : moment opportun].',
                      '[[fin]]',
                      '## Moyens préliminaires et mesures de sauvegarde', '{{moyens_preliminaires}}',
                      '## Interrogatoires préalables', '{{interrogatoires}}', '## Expertises', '{{expertises}}', '## Défense', '{{defense}}',
                      '## Preuve avant l’instruction', '{{preuve}}', '## Incidents prévisibles', '{{incidents}}',
                      '[[si prolongation]]', '## Prolongation du délai de mise en état', '[À COMPLÉTER : durée demandée et motifs (complexité, '
                      'circonstances spéciales)].', '[[fin]]',
                      '## Modes de notification', '{{notification}}', '## Temps et coûts prévisibles', '{{frais}}',
                      '## Échéancier', '[À COMPLÉTER : chaque opération, sa date limite, à l’intérieur du délai de mise en état].',
                      '[[si complement]]', '## Complément au protocole', '[À COMPLÉTER : points qui ne peuvent être déterminés à cette étape ou sur '
                      'lesquels les parties n’ont pu s’entendre].', '[[fin]]',
                      '', 'Le {{date_acte}}', '{{avocat_demande}}', '{{avocat_defense}}'],
        [S_QC_PROTOCOLE, S_QC_FORMULAIRE], ('demandeur', 'défendeur'),
        'Formulaire de protocole de l’instance en matière civile de la Cour supérieure (numéro à vérifier)'),
    _tc('qc_demande_injonction', 'CA-QC', 'fr', PROCEDURE, 'demande-injonction', 'Civil et commercial',
        'Demande d’injonction provisoire et interlocutoire (Québec)',
        'Structure d’une demande d’injonction devant la Cour supérieure : faits, apparence de droit, préjudice sérieux ou irréparable, urgence '
        '(injonction provisoire, 10 jours au plus), conclusions, cautionnement, déclaration sous serment, avis de présentation.',
        'Application for a provisional and interlocutory injunction (Québec Superior Court), with the required sworn statement.',
        ('injonction', 'injonction interlocutoire', 'injonction provisoire', 'ordonnance de sauvegarde'),
        [('tribunal', 'Tribunal', 'Cour supérieure'), ('district', 'District judiciaire', ''), ('numero_dossier', 'Numéro du dossier', ''),
         ('demandeur', 'Partie demanderesse', ''), ('defendeur', 'Partie défenderesse', ''), ('mis_en_cause', 'Mis en cause', ''),
         ('avocat', 'Avocat de la partie demanderesse', ''), ('faits', 'Faits (paragraphes numérotés)', ''),
         ('droit_apparent', 'Apparence de droit', ''), ('prejudice', 'Préjudice sérieux ou irréparable, ou état de fait ou de droit à éviter', ''),
         ('urgence', 'Urgence (pour l’injonction provisoire)', ''), ('conclusions', 'Ordonnances demandées (ne pas faire, cesser, accomplir)', ''),
         ('cautionnement', 'Cautionnement proposé', ''), ('pieces', 'Pièces au soutien', ''), ('declarant', 'Déclarant de la déclaration sous serment', ''),
         ('date_presentation', 'Date, heure et salle de présentation', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('provisoire', 'Injonction provisoire demandée (urgence)', True), ('avant_introductive', 'Demande présentée avant la demande introductive '
                                                                                                   'd’instance', False),
         ('cautionnement_offert', 'Cautionnement offert', False), ('avec_mis_en_cause', 'Mis en cause', False)],
        _QC_ENTETE + ['{{demandeur}}, partie demanderesse', 'c.', '{{defendeur}}, partie défenderesse',
                      '[[si avec_mis_en_cause]]', '{{mis_en_cause}}, mis en cause', '[[fin]]',
                      '# DEMANDE D’INJONCTION [[si provisoire]]PROVISOIRE ET [[fin]]INTERLOCUTOIRE',
                      'L’injonction est une ordonnance de la Cour supérieure (C.p.c., art. 509).',
                      '[[si avant_introductive]]', 'La demande est présentée avant le dépôt de la demande introductive d’instance, qui ne peut être '
                      'déposée en temps utile (art. 510, al. 1) ; elle sera signifiée dans le délai fixé par le tribunal (art. 512, al. 2).', '[[fin]]',
                      '## Faits', '{{faits}}', '## Apparence de droit', '{{droit_apparent}}',
                      '## Préjudice sérieux ou irréparable', '{{prejudice}}',
                      '## Prépondérance des inconvénients', '[À VÉRIFIER : critère jurisprudentiel et faits qui le soutiennent].',
                      '[[si provisoire]]', '## Urgence', '{{urgence}}', 'L’injonction provisoire ne peut excéder 10 jours sans le consentement des '
                      'parties (art. 510, al. 2).', '[[fin]]',
                      '## Limites', 'Aucune ordonnance demandée n’empêche des procédures judiciaires ni l’exercice d’une fonction au sein d’une '
                      'personne morale, hors les cas prévus par la loi (art. 513) [À VÉRIFIER : au regard des conclusions recherchées].',
                      '[[si cautionnement_offert]]', '## Cautionnement', '{{cautionnement}} (art. 511, al. 2).', '[[fin]]',
                      '## Conclusions recherchées', '{{conclusions}}',
                      '## Pièces au soutien', '{{pieces}}',
                      '## Déclaration sous serment', 'La demande est appuyée de la déclaration sous serment de {{declarant}}, qui expose clairement '
                      'les faits pertinents dont le déclarant peut attester la véracité ; cette preuve est exigée en matière d’injonction '
                      'interlocutoire (art. 106).',
                      '## Avis de présentation', 'La demande est signifiée à l’autre partie avec un avis de sa présentation (art. 510, al. 1) : '
                      '{{date_presentation}}. [À VÉRIFIER : règles de pratique du district pour la présentation].',
                      '', '{{ville}}, le {{date_acte}}', '{{avocat}}'],
        [S_QC_INJONCTION], ('demandeur', 'défendeur')),
    _tc('qc_contrat_travail', 'CA-QC', 'fr', 'contrat', 'contrat-travail', 'Travail', 'Contrat de travail (Québec)',
        'Contrat individuel de travail régi par le droit québécois : poste, durée, rémunération, loyauté et confidentialité, non-concurrence '
        'écrite et limitée, fin d’emploi, normes du travail d’ordre public, langue du contrat.',
        'Individual employment contract under Québec law (Civil Code, Act respecting labour standards, Charter of the French language).',
        ('contrat de travail', 'contrat d’emploi', 'lettre d’embauche', 'entente d’emploi'),
        [('employeur', 'Employeur (nom, NEQ, adresse)', ''), ('salarie', 'Salarié (nom, adresse)', ''), ('poste', 'Poste', ''),
         ('fonctions', 'Fonctions principales', ''), ('lieu_travail', 'Lieu de travail', ''), ('date_debut', 'Date d’entrée en fonction', ''),
         ('date_fin', 'Terme (contrat à durée déterminée)', ''), ('horaire', 'Horaire et durée du travail', ''),
         ('remuneration', 'Rémunération (montant, périodicité)', ''), ('avantages', 'Avantages (assurances, régime de retraite, autres)', ''),
         ('non_concurrence_portee', 'Non-concurrence : durée, territoire, genre de travail', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('duree_determinee', 'Contrat à durée déterminée', False), ('confidentialite', 'Confidentialité renforcée', True),
         ('non_concurrence', 'Stipulation de non-concurrence', False), ('propriete_intellectuelle', 'Propriété intellectuelle', False),
         ('teletravail', 'Télétravail', False), ('autre_langue', 'Version liant les parties dans une autre langue que le français', False)],
        ['# CONTRAT DE TRAVAIL', '', 'Entre {{employeur}} (l’« employeur ») et {{salarie}} (le « salarié »).',
         '## Objet', 'Le salarié s’oblige, moyennant rémunération, à effectuer un travail sous la direction ou le contrôle de l’employeur '
         '(C.c.Q., art. 2085).',
         '## Poste et fonctions', 'Poste : {{poste}}. Fonctions : {{fonctions}}. Lieu de travail : {{lieu_travail}}.',
         '[[si teletravail]]', '[À COMPLÉTER : modalités du télétravail, équipement, santé et sécurité].', '[[fin]]',
         '## Durée', 'Entrée en fonction le {{date_debut}}. Contrat à durée [[si duree_determinee]]déterminée, jusqu’au {{date_fin}}[[sinon]]'
         'indéterminée[[fin]] (C.c.Q., art. 2086).',
         '[[si duree_determinee]]', 'Si le salarié continue d’effectuer son travail durant cinq jours après le terme sans opposition de '
         'l’employeur, le contrat est reconduit tacitement pour une durée indéterminée (art. 2090).', '[[fin]]',
         '## Horaire', '{{horaire}}',
         '## Rémunération et avantages', 'Rémunération : {{remuneration}}. Avantages : {{avantages}}.',
         '## Normes du travail', 'Les normes de la Loi sur les normes du travail sont d’ordre public ; aucune clause n’y déroge (LNT, art. 93). '
         '[À VÉRIFIER : vacances, jours fériés, heures supplémentaires, salaire minimum et autres normes applicables à ce poste].',
         '## Obligations des parties', 'L’employeur prend les mesures appropriées pour protéger la santé, la sécurité et la dignité du salarié '
         '(art. 2087). Le salarié exécute son travail avec prudence et diligence, agit avec loyauté et honnêteté et ne fait pas usage de '
         'l’information confidentielle obtenue dans son travail (art. 2088).',
         '[[si confidentialite]]', '## Confidentialité', '[À COMPLÉTER : informations visées, durée raisonnable après la fin du contrat ; sans '
         'limite pour ce qui touche la réputation et la vie privée d’autrui (art. 2088, al. 2)].', '[[fin]]',
         '[[si non_concurrence]]', '## Non-concurrence', 'Stipulation écrite et en termes exprès, limitée à ce qui est nécessaire pour protéger '
         'les intérêts légitimes de l’employeur : {{non_concurrence_portee}} (art. 2089). La preuve de sa validité incombe à l’employeur ; elle ne '
         'peut être invoquée si l’employeur résilie sans motif sérieux ou en donne un au salarié (art. 2095).', '[[fin]]',
         '[[si propriete_intellectuelle]]', '## Propriété intellectuelle', '[À VÉRIFIER : titularité des œuvres et inventions selon les lois '
         'fédérales applicables ; renonciation aux droits moraux].', '[[fin]]',
         '## Fin du contrat', 'Contrat à durée indéterminée : délai de congé raisonnable (art. 2091) ; le salarié ne peut renoncer à son droit à '
         'une indemnité si le délai est insuffisant ou la résiliation abusive (art. 2092). Résiliation sans préavis pour motif sérieux (art. 2094). '
         'Avis écrit minimal de la LNT selon le service continu : une, deux, quatre ou huit semaines (LNT, art. 82). Recours en cas de '
         'congédiement sans cause juste et suffisante après deux ans de service continu (LNT, art. 124).',
         '## Certificat de travail', 'À la fin du contrat, l’employeur remet sur demande un certificat de travail (art. 2096).',
         '## Langue du contrat', 'Le contrat est rédigé en français (Charte de la langue française, art. 41, al. 1, 2°).',
         '[[si autre_langue]]', 'Les parties expriment leur volonté expresse d’être liées par la version en [À COMPLÉTER : langue] ; contrat '
         'd’adhésion : seulement après que le salarié a pris connaissance de la version française (art. 41, al. 2).', '[[fin]]',
         '', 'Fait à {{ville}}, le {{date_acte}}.', 'L’employeur : [À COMPLÉTER : signataire et qualité]', 'Le salarié : {{salarie}}'],
        [S_QC_TRAVAIL, S_QC_LNT, S_QC_CLF], ('employeur', 'salarié')),
    _tc('qc_bail_commercial', 'CA-QC', 'fr', 'contrat', 'bail-commercial', 'Immobilier commercial', 'Bail commercial (Québec)',
        'Bail d’un local non résidentiel régi par le Code civil du Québec : lieux, usage, durée, loyer et frais, cession et sous-location, '
        'reconduction, publicité au registre foncier, garanties.',
        'Commercial lease of non-residential premises under the Civil Code of Québec.',
        ('bail commercial', 'bail de local commercial', 'location commerciale', 'bail non résidentiel'),
        [('locateur', 'Locateur', ''), ('locataire', 'Locataire', ''), ('lieux', 'Lieux loués (adresse, local, désignation cadastrale)', ''),
         ('usage', 'Usage permis', ''), ('duree', 'Durée', ''), ('date_debut', 'Date de début', ''), ('loyer', 'Loyer de base (montant, périodicité)', ''),
         ('frais', 'Frais d’exploitation, taxes et répartition', ''), ('entretien', 'Entretien et réparations (répartition)', ''),
         ('assurances', 'Assurances exigées', ''), ('garantie', 'Garantie (caution, dépôt)', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('duree_fixe', 'Bail à durée fixe', True), ('option_renouvellement', 'Option de renouvellement', False),
         ('cession_encadree', 'Clause encadrant la cession et la sous-location', True), ('publication', 'Inscription du bail au registre foncier', True),
         ('avec_garantie', 'Caution ou dépôt de garantie', False), ('ameliorations', 'Améliorations locatives', False)],
        ['# BAIL COMMERCIAL', '', 'Entre {{locateur}} (le « locateur ») et {{locataire}} (le « locataire »).',
         '## Objet', 'Le locateur procure au locataire, moyennant un loyer, la jouissance des lieux décrits ci-dessous (C.c.Q., art. 1851). '
         '[À VÉRIFIER : les règles particulières au bail d’un logement ne s’appliquent pas à ce local non résidentiel].',
         '## Lieux loués', '{{lieux}}', '## Usage', '{{usage}}',
         '## Durée', 'Début : {{date_debut}}. Durée : {{duree}}.',
         '[[si duree_fixe]]', 'Reconduction tacite si le locataire continue d’occuper les lieux plus de 10 jours après l’expiration sans opposition '
         'du locateur (art. 1879) : [À COMPLÉTER : préciser si les parties l’écartent ou l’encadrent].', '[[fin]]',
         '[[si !duree_fixe]]', 'Bail à durée indéterminée : résiliation par avis donné dans le délai prévu à l’article 1882 (terme du loyer, au '
         'plus trois mois).', '[[fin]]',
         '[[si option_renouvellement]]', '## Option de renouvellement', '[À COMPLÉTER : nombre et durée des renouvellements, avis, loyer].', '[[fin]]',
         '## Loyer', '{{loyer}}', '## Frais et taxes', '{{frais}}', '## Entretien et réparations', '{{entretien}}',
         '[[si ameliorations]]', '## Améliorations locatives', '[À COMPLÉTER : autorisation, propriété à la fin du bail, remise en état].', '[[fin]]',
         '## Assurances', '{{assurances}}',
         '## Sous-location et cession', 'Le locataire avise le locateur de son intention, avec le nom et l’adresse du sous-locataire ou du '
         'cessionnaire, et obtient son consentement (art. 1870). Le locateur ne peut refuser sans motif sérieux et indique ses motifs dans les '
         '15 jours de l’avis, faute de quoi il est réputé consentir (art. 1871).',
         '[[si cession_encadree]]', '[À VÉRIFIER : portée des stipulations contractuelles encadrant ce consentement].', '[[fin]]',
         '[[si publication]]', '## Publicité', 'Le bail est inscrit au bureau de la publicité des droits : inscrit avant l’aliénation de '
         'l’immeuble, il ne peut être résilié par l’acquéreur (art. 1887, al. 2). [À COMPLÉTER : avis ou acte à inscrire].', '[[fin]]',
         '[[si avec_garantie]]', '## Garantie', '{{garantie}}', '[[fin]]',
         '## Défaut et fin du bail', '[À COMPLÉTER : défauts, avis, délais pour remédier, remise des lieux].',
         '## Langue', '[À VÉRIFIER : exigences de la Charte de la langue française pour ce contrat].',
         '', 'Fait à {{ville}}, le {{date_acte}}.'],
        [S_QC_BAIL, 'Charte de la langue française, RLRQ c C-11 — LégisQuébec (à vérifier pour un bail commercial)'], ('locateur', 'locataire')),
    _tc('qc_petites_creances', 'CA-QC', 'fr', PROCEDURE, 'demande-petites-creances', 'Civil et commercial',
        'Demande en recouvrement d’une petite créance — projet préparé avec l’avocat (Québec)',
        'Projet de demande aux petites créances (au plus 15 000 $ sans les intérêts), rédigé par le demandeur avec l’aide de son avocat, qui ne '
        'peut le représenter : faits, nature et montant de la créance, conclusions, pièces, déclaration réputée sous serment, médiation.',
        'Draft small-claims application (Québec, up to $15,000), prepared with the lawyer’s help and filed by the claimant personally.',
        ('petites créances', 'recouvrement', 'demande aux petites créances', 'petite créance'),
        [('district', 'District judiciaire', ''), ('demandeur', 'Demandeur (nom)', ''), ('domicile_demandeur', 'Domicile ou résidence du demandeur', ''),
         ('mandataire', 'Mandataire (conjoint, parent, allié ou ami ; personne morale : dirigeant ou salarié non avocat)', ''),
         ('defendeur', 'Défendeur (nom)', ''), ('domicile_defendeur', 'Domicile ou dernière résidence connue du défendeur', ''),
         ('faits', 'Faits', ''), ('nature_creance', 'Nature de la créance', ''), ('montant', 'Montant réclamé (sans les intérêts)', ''),
         ('interets', 'Intérêts réclamés', ''), ('conclusions', 'Conclusions recherchées', ''), ('pieces', 'Liste des pièces', ''),
         ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('personne_morale', 'Le demandeur est une personne morale, une société ou une association', False),
         ('avec_mandataire', 'Le demandeur agit par un mandataire', False), ('mediation', 'Intérêt pour la médiation', True)],
        ['CANADA', 'PROVINCE DE QUÉBEC', 'District de {{district}}', 'COUR DU QUÉBEC — Division des petites créances', 'N° : [À COMPLÉTER : attribué par le greffe]',
         '# DEMANDE EN RECOUVREMENT D’UNE PETITE CRÉANCE',
         'AVERTISSEMENT : l’avocat ne peut agir comme mandataire aux petites créances ; il peut conseiller le demandeur et l’aider à préparer sa '
         'demande (C.p.c., art. 542). Le demandeur dépose et signe lui-même. Le greffe met des formulaires à la disposition des parties '
         '(art. 543) : si l’un d’eux est utilisé, y reporter ces éléments [À VÉRIFIER : formulaire en vigueur].',
         '## Admissibilité', 'Créance d’au plus 15 000 $, sans tenir compte des intérêts ; le demandeur agit en son nom et pour son compte '
         '(art. 536, al. 1).',
         '[[si personne_morale]]', 'Le demandeur déclare qu’en tout temps au cours des 12 mois précédant la demande, il comptait sous sa '
         'direction ou son contrôle au plus 10 personnes liées à lui par contrat de travail (art. 536, al. 2 ; art. 544, al. 2).', '[[fin]]',
         '## Parties', 'Demandeur : {{demandeur}}, {{domicile_demandeur}}.',
         '[[si avec_mandataire]]', 'Mandataire : {{mandataire}} [À COMPLÉTER : motifs de l’empêchement et mandat signé (art. 542)].', '[[fin]]',
         'Défendeur : {{defendeur}}, {{domicile_defendeur}}.',
         '## Faits', '{{faits}}', '## Nature de la créance', '{{nature_creance}}',
         '## Montant', 'Montant réclamé : {{montant}}. Intérêts : {{interets}} [À VÉRIFIER : fondement et point de départ].',
         '## Conclusions recherchées', '{{conclusions}}', '## Pièces', '{{pieces}}',
         'Les pièces ou leur copie sont déposées dans les 10 jours du dépôt de la demande admissible (art. 545).',
         '## Médiation', '[[si mediation]]Le demandeur est intéressé à participer à une médiation.[[sinon]]Le demandeur n’est pas intéressé à '
         'participer à une médiation.[[fin]] (art. 544)',
         '## Déclaration du demandeur', 'Je déclare que les faits allégués sont vrais et que la créance est exigible. Cette déclaration est '
         'réputée faite sous serment (art. 544, al. 1).',
         '## Suites', 'Le greffier notifie la demande au défendeur avec l’avis de ses options ; à défaut de réponse dans les 20 jours, jugement '
         'peut être rendu (art. 546 et 547).',
         '', '{{ville}}, le {{date_acte}}', 'Signature du demandeur : {{demandeur}}'],
        [S_QC_PC], ('demandeur', 'défendeur')),
]

# ================================================================================================ ONTARIO (anglais)
_ON_ENTETE = ['Court File No. {{court_file_no}}', 'ONTARIO', 'SUPERIOR COURT OF JUSTICE', 'BETWEEN:', '{{plaintiff}}', 'Plaintiff', 'and',
              '{{defendant}}', 'Defendant']
_ON_CASE_VARS = [('court_file_no', 'Court file number', ''), ('plaintiff', 'Plaintiff', ''), ('defendant', 'Defendant', '')]
_ON_FORM = ('OFFICIAL FORM: prepare the final document on Form %s of the Rules of Civil Procedure, as published by Ontario in the version in '
            'force on the date of filing; this template follows its structure only and does not reproduce its prescribed wording. '
            '[TO BE CHECKED: current version of Form %s and any change made under the Civil Rules Review.]')

ON = [
    _tc('on_demand_letter', 'CA-ON', 'en', PROCEDURE, 'mise-en-demeure', 'Civil and commercial', 'Demand Letter (Ontario)',
        'Lettre de mise en demeure (Ontario) : faits, somme ou obligation réclamée, délai, suites, mention de la prescription et des petites créances.',
        'Demand letter (Ontario): facts, amount or obligation demanded, deadline, next steps.',
        ('demand letter', 'letter of demand', 'final demand'),
        [('date', 'Date', ''), ('recipient', 'Recipient (name)', ''), ('recipient_address', 'Recipient address', ''), ('client', 'Our client', ''),
         ('subject', 'Re', ''), ('facts', 'Facts', ''), ('demand', 'Amount or obligation demanded', ''), ('deadline', 'Deadline to comply', ''),
         ('delivery_method', 'Method of delivery (with proof of delivery)', ''), ('lawyer', 'Lawyer (name, firm, contact details)', '')],
        [('interest', 'Interest claimed', False), ('preserve_documents', 'Request to preserve documents', False),
         ('small_claims', 'Claim within Small Claims Court limit', False)],
        ['# Demand Letter', '', '{{date}}', 'Delivered by {{delivery_method}}', '{{recipient}}', '{{recipient_address}}', '',
         'Re: {{subject}}', '',
         'We are the lawyers for {{client}}.',
         '## Facts', '{{facts}}',
         '## Demand', 'Our client demands {{demand}} by {{deadline}}.',
         '[[si interest]]', 'Interest is claimed at [TO BE COMPLETED: rate and basis] from [TO BE COMPLETED: date] [TO BE CHECKED: contractual or '
         'statutory basis].', '[[fin]]',
         '[[si preserve_documents]]', '## Preservation of documents', 'Please preserve all documents and electronic records relating to this '
         'matter.', '[[fin]]',
         '## Next steps', 'If you do not comply by that date, our client may commence proceedings without further notice [TO BE COMPLETED: '
         'intended court].',
         '[[si small_claims]]', 'The amount claimed is within the monetary limit of the Small Claims Court ($50,000, O. Reg. 626/00, s. 1 (1)).',
         '[[fin]]',
         'Internal check before sending (delete from the letter): the basic two-year limitation period under section 4 of the Limitations Act, '
         '2002 and its start date [TO BE CHECKED: discoverability and any special period].',
         '', 'Yours truly,', '{{lawyer}}'],
        [S_ON_PRESCRIPTION, S_ON_PETITES], ('creditor (client)', 'debtor')),
    _tc('on_statement_of_claim', 'CA-ON', 'en', PROCEDURE, 'demande-introductive-instance', 'Civil and commercial',
        'Statement of Claim — Form 14A structure (Ontario)',
        'Déclaration (Ontario, formule 14A) : en-tête, avis au défendeur (libellé officiel à reprendre du formulaire), réparations demandées, '
        'parties, faits pertinents, dommages, procédure simplifiée (règle 76, 200 000 $).',
        'Statement of claim (Ontario, Form 14A structure): relief claimed, parties, material facts, damages, simplified procedure.',
        ('statement of claim', 'claim', 'originating process', 'form 14a'),
        _ON_CASE_VARS + [('relief', 'Relief claimed (numbered)', ''), ('parties_description', 'The parties', ''),
                         ('facts', 'Material facts (numbered paragraphs)', ''), ('damages', 'Damages (amount for each claim)', ''),
                         ('place_of_trial', 'Proposed place of trial', ''), ('lawyer', 'Plaintiff’s lawyer (name, firm, contact details)', ''),
                         ('date', 'Date', '')],
        [('simplified', 'Action under the simplified procedure (Rule 76)', False), ('prejudgment_interest', 'Pre- and post-judgment interest claimed',
                                                                                    True)],
        _ON_ENTETE + ['# STATEMENT OF CLAIM', _ON_FORM % ('14A', '14A'),
                      '[OFFICIAL WORDING: notice to the defendant, exactly as set out in Form 14A in force — not reproduced here.]',
                      'Date: {{date}}. Issued by: [TO BE COMPLETED: local registrar]. Address of court office: [TO BE COMPLETED].',
                      '[[si simplified]]', 'This action is brought under the simplified procedure in Rule 76 (rule 76.02 (4)). Rule 76 is mandatory '
                      'where the claim is exclusively for money, real property or personal property with a total value of $200,000 or less, '
                      'excluding interest and costs (rule 76.02 (1)).', '[[fin]]',
                      '## Claim', '1. The plaintiff claims:', '{{relief}}',
                      '[[si prejudgment_interest]]', 'Pre-judgment and post-judgment interest [TO BE CHECKED: Courts of Justice Act provisions].',
                      '[[fin]]', 'Costs of this action.',
                      '## The parties', '{{parties_description}}',
                      '## Material facts', '{{facts}}', 'This pleading states the material facts relied on, not the evidence by which they are '
                      'to be proved (rule 25.06 (1)).',
                      '## Damages', '{{damages}}', 'The amount claimed for each claim is stated (rule 25.06 (9)).',
                      '## Place of trial', 'The plaintiff proposes that this action be tried at {{place_of_trial}} [TO BE CHECKED: applicable rule].',
                      '', '{{date}}', '{{lawyer}}'],
        [S_ON_RULES, S_ON_REFORME, S_ON_PETITES], ('plaintiff', 'defendant'), 'Form 14A, Rules of Civil Procedure (Ontario)'),
    _tc('on_statement_of_defence', 'CA-ON', 'en', PROCEDURE, 'defense', 'Civil and commercial', 'Statement of Defence — Form 18A structure (Ontario)',
        'Défense (Ontario, formule 18A) : admissions, dénégations, faits ignorés, version du défendeur, opposition à la procédure simplifiée, '
        'demande reconventionnelle ; délais de 20, 40 ou 60 jours.',
        'Statement of defence (Ontario, Form 18A structure): admissions, denials, no knowledge, defendant’s version.',
        ('statement of defence', 'defence', 'form 18a'),
        _ON_CASE_VARS + [('admitted', 'Paragraphs of the claim admitted', ''), ('denied', 'Paragraphs denied', ''),
                         ('no_knowledge', 'Paragraphs of which the defendant has no knowledge', ''),
                         ('defendant_version', 'Defendant’s version of the facts (numbered)', ''), ('service_date', 'Date of service of the claim', ''),
                         ('lawyer', 'Defendant’s lawyer (name, firm, contact details)', ''), ('date', 'Date', '')],
        [('notice_of_intent', 'Notice of intent to defend (Form 18B) delivered', False), ('simplified_objection', 'Objection to the simplified '
                                                                                                                  'procedure', False),
         ('counterclaim', 'Counterclaim', False)],
        _ON_ENTETE + ['# STATEMENT OF DEFENCE', _ON_FORM % ('18A', '18A'),
                      'Deadline: within 20 days after service of the claim in Ontario, 40 days elsewhere in Canada or in the United States, 60 days '
                      'elsewhere (rule 18.01). Claim served on {{service_date}}.',
                      '[[si notice_of_intent]]', 'A notice of intent to defend (Form 18B) delivered within that time adds ten days (rule 18.02).',
                      '[[fin]]',
                      '## Admissions', '1. The defendant admits the allegations in paragraphs {{admitted}} of the statement of claim.',
                      '## Denials', '2. The defendant denies the allegations in paragraphs {{denied}} of the statement of claim.',
                      '## No knowledge', '3. The defendant has no knowledge in respect of the allegations in paragraphs {{no_knowledge}} of the '
                      'statement of claim.',
                      '## Defendant’s version of the facts', '{{defendant_version}}',
                      '[[si simplified_objection]]', '## Simplified procedure', 'The defendant objects to this action proceeding under Rule 76 '
                      'because the claim does not comply with rule 76.02 (1) (rule 76.02 (5) (a)).', '[[fin]]',
                      '[[si counterclaim]]', '## Counterclaim', '[TO BE COMPLETED: relief, material facts and the form required for a '
                      'counterclaim] [TO BE CHECKED: applicable form and rules].', '[[fin]]',
                      '', '{{date}}', '{{lawyer}}'],
        [S_ON_RULES, S_ON_REFORME], ('defendant', 'plaintiff'), 'Form 18A, Rules of Civil Procedure (Ontario)'),
    _tc('on_affidavit', 'CA-ON', 'en', PROCEDURE, 'declaration-sous-serment', 'All matters', 'Affidavit — Form 4D structure (Ontario)',
        'Affidavit (Ontario, formule 4D) : première personne, nom et qualité du déposant, paragraphes numérotés limités aux faits connus '
        'personnellement, pièces marquées, serment ou affirmation solennelle.',
        'Affidavit (Ontario, Form 4D structure): first person, numbered paragraphs, personal knowledge, exhibits, sworn or affirmed.',
        ('affidavit', 'sworn statement', 'form 4d'),
        _ON_CASE_VARS + [('deponent', 'Deponent (full name)', ''), ('municipality', 'City or town and province of residence', ''),
                         ('capacity', 'Capacity (party, lawyer, officer, director, member or employee of a party)', ''),
                         ('facts', 'Facts (numbered paragraphs, one fact each)', ''), ('exhibits', 'Exhibits (letter and description)', ''),
                         ('sworn_place', 'Place where sworn or affirmed', ''), ('commissioner', 'Commissioner for taking affidavits', ''),
                         ('date', 'Date', '')],
        [('affirm', 'Affirmed instead of sworn', False), ('with_exhibits', 'Exhibits', True), ('corporate_party', 'Sworn on behalf of a corporation',
                                                                                              False),
         ('information_belief', 'Statements on information and belief (motions)', False)],
        _ON_ENTETE + ['# AFFIDAVIT OF {{deponent}}', _ON_FORM % ('4D', '4D'),
                      'I, {{deponent}}, of {{municipality}}, [[si affirm]]AFFIRM[[sinon]]MAKE OATH AND SAY[[fin]]:',
                      'Capacity: {{capacity}} (rule 4.06 (1) (c)).',
                      '[[si corporate_party]]', 'I am an officer, director or employee of the corporate party and make this affidavit on its behalf '
                      '(rule 4.06 (5)).', '[[fin]]',
                      '## Facts', '{{facts}}', 'Each paragraph is limited, as far as practicable, to a single fact within my personal knowledge '
                      '(rule 4.06 (1) (d) and (2)).',
                      '[[si information_belief]]', 'Where a statement is made on information and belief, the source of the information and the '
                      'fact of the belief are stated [TO BE CHECKED: rule permitting it for this motion or application].', '[[fin]]',
                      '[[si with_exhibits]]', '## Exhibits', '{{exhibits}}', 'Each exhibit is marked by the person taking the affidavit '
                      '(rule 4.06 (3)).', '[[fin]]',
                      '## Jurat', '[[si affirm]]Affirmed[[sinon]]Sworn[[fin]] before me at {{sworn_place}} on {{date}}, in accordance with the '
                      'Commissioners for Taking Affidavits Act [TO BE CHECKED: rules for remote commissioning, if used].',
                      'Commissioner for taking affidavits: {{commissioner}}', 'Signature of deponent: {{deponent}}'],
        [S_ON_RULES, S_ON_REFORME], ('deponent',), 'Form 4D, Rules of Civil Procedure (Ontario)'),
    _tc('on_notice_of_motion', 'CA-ON', 'en', PROCEDURE, 'avis-de-motion', 'Civil and commercial', 'Notice of Motion — Form 37A structure (Ontario)',
        'Avis de motion (Ontario, formule 37A) : réparation demandée, moyens (dispositions et règles invoquées), preuve documentaire ; '
        'signification au moins sept jours avant l’audience ; ordonnance sans préavis en cas d’urgence.',
        'Notice of motion (Ontario, Form 37A structure): relief, grounds with statutory provisions and rules, documentary evidence.',
        ('notice of motion', 'motion', 'form 37a'),
        _ON_CASE_VARS + [('moving_party', 'Moving party', ''), ('hearing_date', 'Date and time of hearing', ''),
                         ('hearing_place', 'Place of hearing (court address)', ''), ('hearing_method', 'Method of hearing (in person, '
                                                                                                       'videoconference, writing)', ''),
                         ('relief', 'Relief sought (numbered)', ''), ('grounds', 'Grounds, with statutory provisions and rules relied on', ''),
                         ('evidence', 'Documentary evidence to be used', ''), ('lawyer', 'Lawyer for the moving party', ''), ('date', 'Date', '')],
        [('without_notice', 'Motion without notice', False), ('urgent', 'Urgent interim order', False)],
        _ON_ENTETE + ['# NOTICE OF MOTION', _ON_FORM % ('37A', '37A'),
                      'The {{moving_party}} will make a motion to the court on {{hearing_date}} at {{hearing_place}}.',
                      'Proposed method of hearing: {{hearing_method}} [TO BE CHECKED: practice direction of the region].',
                      '## The motion is for', '{{relief}}',
                      '## The grounds for the motion are', '{{grounds}}', 'The grounds include references to the statutory provisions and rules '
                      'relied on (rule 37.06 (b)).',
                      '## Documentary evidence', 'The following documentary evidence will be used at the hearing of the motion (rule 37.06 (c)):',
                      '{{evidence}}',
                      '## Service', '[[si without_notice]]Notice is not served because the circumstances or the nature of the motion make it '
                      'unnecessary or impractical (rule 37.07 (2)); an order made without notice is served with the motion record (rule '
                      '37.07 (4)).[[sinon]]This notice is served at least seven days before the hearing date (rule 37.07 (6)) [TO BE CHECKED: '
                      'filing deadline for the motion record].[[fin]]',
                      '[[si urgent]]', 'Delay necessary to effect service might entail serious consequences: an interim order without notice '
                      'is sought (rule 37.07 (3)).', '[[fin]]',
                      '', '{{date}}', '{{lawyer}}'],
        [S_ON_RULES, S_ON_REFORME], ('moving party', 'responding party'), 'Form 37A, Rules of Civil Procedure (Ontario)'),
    _tc('on_employment_agreement', 'CA-ON', 'en', 'contrat', 'contrat-travail', 'Employment', 'Employment Agreement (Ontario)',
        'Contrat de travail régi par le droit de l’Ontario : poste, rémunération, renseignements écrits obligatoires, préavis et indemnité de '
        'la Loi de 2000 sur les normes d’emploi, interdiction de la non-concurrence (exceptions), confidentialité.',
        'Employment agreement under Ontario law (Employment Standards Act, 2000 points to check).',
        ('employment agreement', 'employment contract', 'offer of employment'),
        [('employer', 'Employer (legal and operating name)', ''), ('employee', 'Employee', ''), ('position', 'Position', ''),
         ('duties', 'Main duties', ''), ('start_date', 'Start date', ''), ('end_date', 'End date (fixed term)', ''),
         ('work_location', 'Initial work location', ''), ('hours', 'Initial hours of work', ''), ('pay', 'Wage, salary or commission', ''),
         ('pay_period', 'Pay period and pay day', ''), ('benefits', 'Benefits', ''), ('vacation', 'Vacation', ''),
         ('contact', 'Employer contact persons', ''), ('date', 'Date', '')],
        [('fixed_term', 'Fixed-term employment', False), ('confidentiality', 'Confidentiality', True), ('ip_assignment', 'Intellectual property', False),
         ('restricted_non_compete', 'Non-compete (executive or sale of business only)', False), ('non_solicit', 'Non-solicitation', False),
         ('termination_clause', 'Termination clause', True)],
        ['# Employment Agreement', '', 'This agreement is dated {{date}} between {{employer}} (the "Employer") and {{employee}} (the "Employee").',
         '## Position and duties', 'Position: {{position}}. Duties: {{duties}}.',
         '## Term', 'Employment starts on {{start_date}}[[si fixed_term]] and ends on {{end_date}}[[fin]].',
         '## Employment information', 'Initial work location: {{work_location}}. Initial hours of work: {{hours}}. Pay: {{pay}}. Pay period and '
         'pay day: {{pay_period}}. Employer contacts: {{contact}}.',
         'An employer with 25 or more employees provides this information in writing before the first day of work (O. Reg. 285/01, s. 1.2).',
         '## Benefits and vacation', 'Benefits: {{benefits}}. Vacation: {{vacation}} [TO BE CHECKED: minimum vacation and vacation pay under the '
         'Employment Standards Act, 2000].',
         '## Employment standards', 'Nothing in this agreement contracts out of or waives an employment standard; a greater contractual right or '
         'benefit applies (Employment Standards Act, 2000, s. 5).',
         '[[si confidentiality]]', '## Confidentiality', '[TO BE COMPLETED: confidential information, permitted use, return of materials].', '[[fin]]',
         '[[si ip_assignment]]', '## Intellectual property', '[TO BE CHECKED: assignment of rights and waiver of moral rights under federal law].',
         '[[fin]]',
         '[[si restricted_non_compete]]', '## Non-competition', 'Non-compete agreements are prohibited and void (s. 67.2 (1) and (2)), except for '
         'an executive as defined in s. 67.2 (5) or a seller who becomes the buyer’s employee on a sale of business (s. 67.2 (3) and (4)). '
         '[TO BE COMPLETED: the exception relied on, scope, duration and territory].', '[[fin]]',
         '[[si non_solicit]]', '## Non-solicitation', '[TO BE CHECKED: reasonableness of scope and duration under Ontario case law].', '[[fin]]',
         '[[si termination_clause]]', '## Termination', 'On termination without cause, the Employer provides at least the notice or pay in lieu '
         'required by s. 57 (one to eight weeks according to the period of employment) and, where s. 64 applies (five years or more of '
         'employment and a payroll of at least $2.5 million, or a qualifying permanent discontinuance), severance pay, together with all other '
         'entitlements under the Act. [TO BE CHECKED: wording against current Ontario case law on termination clauses; any greater '
         'contractual entitlement].', '[[fin]]',
         '## Governing law', 'This agreement is governed by the laws of the Province of Ontario and the federal laws of Canada applicable therein.',
         '', 'Employer: [TO BE COMPLETED: signatory and title]', 'Employee: {{employee}}'],
        [S_ON_ESA, S_ON_ESA_INFO], ('employer', 'employee')),
    _tc('on_commercial_lease', 'CA-ON', 'en', 'contrat', 'bail-commercial', 'Commercial real estate', 'Commercial Lease (Ontario)',
        'Bail commercial régi par le droit de l’Ontario : lieux, usage, durée, loyer de base et loyer additionnel, cession et sous-location '
        '(consentement non refusé déraisonnablement), avis avant déchéance, garanties.',
        'Commercial lease under Ontario law (Commercial Tenancies Act points to check).',
        ('commercial lease', 'office lease', 'retail lease', 'lease'),
        [('landlord', 'Landlord', ''), ('tenant', 'Tenant', ''), ('premises', 'Premises (address, unit, area)', ''), ('use', 'Permitted use', ''),
         ('term', 'Term', ''), ('commencement', 'Commencement date', ''), ('base_rent', 'Base rent', ''),
         ('additional_rent', 'Additional rent (operating costs, taxes)', ''), ('deposit', 'Deposit', ''), ('insurance', 'Insurance', ''),
         ('indemnifier', 'Indemnifier', ''), ('date', 'Date', '')],
        [('renewal', 'Option to renew', False), ('assignment_clause', 'Assignment and subletting clause', True),
         ('with_indemnifier', 'Indemnity', False), ('registration', 'Notice of lease registered on title', False)],
        ['# Commercial Lease', '', 'This lease is dated {{date}} between {{landlord}} (the "Landlord") and {{tenant}} (the "Tenant").',
         '## Premises and use', 'Premises: {{premises}}. Permitted use: {{use}}.',
         '## Term', 'The term is {{term}}, commencing on {{commencement}}.',
         '[[si renewal]]', '## Renewal', '[TO BE COMPLETED: number and length of renewals, notice period, rent on renewal].', '[[fin]]',
         '## Rent', 'Base rent: {{base_rent}}. Additional rent: {{additional_rent}} [TO BE COMPLETED: estimates, reconciliation, HST].',
         '## Deposit', '{{deposit}}', '## Insurance', '{{insurance}}',
         '## Repairs and maintenance', '[TO BE COMPLETED: allocation between Landlord and Tenant].',
         '[[si assignment_clause]]', '## Assignment and subletting', 'The Tenant shall not assign or sublet without the Landlord’s consent. Unless '
         'the lease expressly provides otherwise, that consent is not to be unreasonably withheld, and a judge of the Superior Court of Justice '
         'may determine whether it was (Commercial Tenancies Act, s. 23). [TO BE COMPLETED: information to provide, recapture, costs].', '[[fin]]',
         '## Default', 'For a breach other than non-payment of rent, re-entry or forfeiture requires prior notice specifying the breach and '
         'requiring it to be remedied within a reasonable time (Commercial Tenancies Act, s. 19 (2)). [TO BE COMPLETED: rent default and '
         'remedies] [TO BE CHECKED: distress and relief from forfeiture].',
         '[[si with_indemnifier]]', '## Indemnity', 'Indemnifier: {{indemnifier}} [TO BE COMPLETED: scope of the indemnity].', '[[fin]]',
         '[[si registration]]', '## Registration', '[TO BE CHECKED: registration of a notice of lease under the Land Titles Act].', '[[fin]]',
         '## Governing law', 'This lease is governed by the laws of the Province of Ontario and the federal laws of Canada applicable therein.',
         '', 'Landlord: [TO BE COMPLETED: signatory and title]', 'Tenant: [TO BE COMPLETED: signatory and title]'],
        [S_ON_CTA], ('landlord', 'tenant')),
]

# ================================================================================================ FÉDÉRAL (anglais)
_FED_ENTETE = ['Court File No.: {{court_file_no}}', 'FEDERAL COURT', 'BETWEEN:']
_FED_FORM = ('OFFICIAL FORM: prepare the final document on Form %s of the Federal Courts Rules, as published by the Federal Court in the version '
             'in force on the date of filing; this template follows its structure only and does not reproduce its prescribed wording. '
             '[TO BE CHECKED: current version of Form %s and the Court’s practice directions.]')

FED = [
    _tc('fed_statement_of_claim', 'CA-FED', 'en', PROCEDURE, 'demande-introductive-instance', 'Federal Court actions',
        'Statement of Claim — Form 171A structure (Federal Court)',
        'Déclaration devant la Cour fédérale (formule 171A) : avis au défendeur (libellé officiel du formulaire), réparation, mention du montant '
        '(50 000 $), action simplifiée (100 000 $), fondement de la compétence, faits ; défense en 30 ou 60 jours.',
        'Statement of claim in the Federal Court (Form 171A structure).',
        ('statement of claim', 'federal court action', 'form 171a'),
        [('court_file_no', 'Court file number', ''), ('plaintiff', 'Plaintiff', ''), ('defendant', 'Defendant', ''),
         ('relief', 'Relief claimed (numbered)', ''), ('jurisdiction_basis', 'Basis of the Federal Court’s jurisdiction', ''),
         ('facts', 'Material facts (numbered paragraphs)', ''), ('place_of_trial', 'Proposed place of trial', ''),
         ('lawyer', 'Solicitor for the plaintiff (name, address, telephone, email)', ''), ('date', 'Date', '')],
        [('over_50000', 'Monetary relief exceeding $50,000 (excluding interest and costs)', False),
         ('simplified', 'Simplified action', False), ('crown_defendant', 'Claim against the Crown', False)],
        _FED_ENTETE + ['{{plaintiff}}', 'Plaintiff', 'and', '{{defendant}}', 'Defendant', '# STATEMENT OF CLAIM', _FED_FORM % ('171A', '171A'),
                       '[OFFICIAL WORDING: notice to the defendant, exactly as set out in Form 171A in force — not reproduced here.]',
                       'Time to defend: 30 days after service in Canada or the United States, 60 days elsewhere; ten more days if a notice of '
                       'intention to respond is served and filed (rule 204).',
                       '## Relief claimed', 'The plaintiff claims:', '{{relief}}',
                       'The amount claimed [[si over_50000]]exceeds[[sinon]]does not exceed[[fin]] $50,000, exclusive of interest and costs '
                       '(rule 182 (b)).',
                       '[[si simplified]]', 'This action is proceeding as a simplified action (rule 182 (e)). Rules 294 to 299 apply, unless the '
                       'Court orders otherwise, where each claim is exclusively for monetary relief of $100,000 or less, exclusive of interest and '
                       'costs (rule 292).', '[[fin]]',
                       '## Jurisdiction', '{{jurisdiction_basis}} [TO BE CHECKED: statutory grant of jurisdiction relied on].',
                       '[[si crown_defendant]]', '[TO BE CHECKED: special rules and time limits for proceedings against the Crown].', '[[fin]]',
                       '## Material facts', '{{facts}}',
                       '## Place of trial', 'The plaintiff proposes that this action be tried at {{place_of_trial}} [TO BE CHECKED: applicable rule].',
                       '', '{{date}}', '{{lawyer}}'],
        [S_FED_RULES_ACTION], ('plaintiff', 'defendant'), 'Form 171A, Federal Courts Rules'),
    _tc('fed_judicial_review', 'CA-FED', 'en', PROCEDURE, 'demande-controle-judiciaire', 'Federal Court applications',
        'Notice of Application for Judicial Review — Form 301 structure (Federal Court)',
        'Avis de demande de contrôle judiciaire (formule 301) : office fédéral, décision et date de première communication, réparation, motifs '
        '(art. 18.1 (4) LCF), documents ; délai de 30 jours (art. 18.1 (2) LCF), signification dans les 10 jours de la délivrance.',
        'Notice of application for judicial review in the Federal Court (Form 301 structure); 30-day limit under s. 18.1 (2) Federal Courts Act.',
        ('judicial review', 'notice of application', 'form 301', 'application for judicial review'),
        [('court_file_no', 'Court file number', ''), ('applicant', 'Applicant', ''), ('respondent', 'Respondent', ''),
         ('tribunal', 'Federal board, commission or other tribunal', ''), ('decision_date', 'Date of the decision or order', ''),
         ('decision_particulars', 'Particulars of the decision or order', ''), ('communication_date', 'Date the decision was first communicated '
                                                                                                   'to the applicant', ''),
         ('relief', 'Precise relief sought', ''), ('grounds', 'Complete and concise statement of the grounds', ''),
         ('documents', 'Documentary evidence to be used at the hearing', ''), ('hearing_place', 'Proposed place of hearing', ''),
         ('lawyer', 'Solicitor for the applicant (name, address, telephone, email)', ''), ('date', 'Date', '')],
        [('extension_sought', 'Extension of the 30-day time limit sought', False), ('tribunal_material', 'Request for material in the '
                                                                                                         'tribunal’s possession', False),
         ('immigration', 'Immigration matter (leave required)', False)],
        _FED_ENTETE + ['{{applicant}}', 'Applicant', 'and', '{{respondent}}', 'Respondent', '# NOTICE OF APPLICATION', _FED_FORM % ('301', '301'),
                       '[OFFICIAL WORDING: notice to the respondent, exactly as set out in Form 301 in force — not reproduced here.]',
                       '[TO BE CHECKED: who must be named as respondent for this decision maker.]',
                       '[[si immigration]]', '[TO BE CHECKED: leave requirement, time limit and forms under the immigration legislation and its '
                       'rules — this template does not apply as is].', '[[fin]]',
                       '## Decision under review', 'This is an application for judicial review in respect of the decision of {{tribunal}} dated '
                       '{{decision_date}}: {{decision_particulars}}. The decision was first communicated to the applicant on {{communication_date}} '
                       '(rule 301 (c)).',
                       '## Time limit', 'The application is made within 30 days after the decision was first communicated, or within any further '
                       'time a judge of the Federal Court may fix or allow (Federal Courts Act, s. 18.1 (2)).',
                       '[[si extension_sought]]', '[TO BE COMPLETED: request for an extension of time and supporting facts] [TO BE CHECKED: test '
                       'applied by the Court].', '[[fin]]',
                       '## Relief sought', '{{relief}}',
                       '## Grounds', '{{grounds}}', 'Grounds relied on, with the statutory provisions or rules: lack or excess of jurisdiction, '
                       'breach of natural justice or procedural fairness, error of law, erroneous finding of fact, fraud or perjured evidence, or '
                       'acting otherwise contrary to law (Federal Courts Act, s. 18.1 (4)) [TO BE COMPLETED: those that apply].',
                       '## Documentary evidence', '{{documents}}',
                       '[[si tribunal_material]]', '## Material in the possession of the tribunal', '[TO BE COMPLETED: material requested] '
                       '[TO BE CHECKED: rule under which it is requested].', '[[fin]]',
                       '## Service', 'The notice of application is served within 10 days after issuance, including on the tribunal, the persons who '
                       'participated before it and the Attorney General of Canada; proof of service is filed within 10 days after service '
                       '(rule 304).',
                       '## Place of hearing', 'The applicant proposes that this application be heard at {{hearing_place}}.',
                       '', '{{date}}', '{{lawyer}}'],
        [S_FED_LCF, S_FED_RULES_JR], ('applicant', 'respondent'), 'Form 301, Federal Courts Rules'),
]

TEMPLATES = QC + ON + FED

# ================================================================================================ questionnaires (forme de bibliotheque_droits56108)
_AIDE_PROTOCOLE = 'Le dépôt se fait sur le formulaire de la Cour supérieure en vigueur ; cette fiche sert seulement à préparer les réponses.'
_AIDE_LANGUE = 'Le contrat est rédigé en français ; une autre langue ne lie les parties qu’à leur volonté expresse (Charte, art. 41).'
_AIDE_NC_ON = 'Prohibited and void except for an executive or a sale of business (ESA, s. 67.2).'

QUESTIONS = {
    'qc_protocole_instance': _q(
        {'tribunal': 'litiges', 'district': 'litiges', 'numero_dossier': 'litiges', 'demandeur': 'parties', 'defendeur': 'parties',
         'avocat_demande': 'pouvoirs', 'avocat_defense': 'pouvoirs', 'date_signification': 'duree', 'questions_litige': 'operation',
         'conventions': 'obligations', 'modes_prives': 'litiges', 'moyens_preliminaires': 'operation', 'interrogatoires': 'conditions',
         'expertises': 'conditions', 'defense': 'operation', 'preuve': 'conditions', 'incidents': 'operation', 'notification': 'conditions',
         'frais': 'economie'},
        {'date_signification': 'Point de départ du délai de 45 jours (trois mois en matière familiale) pour déposer le protocole.',
         'questions_litige': _AIDE_PROTOCOLE}, ia=True),
    'qc_demande_injonction': _q(
        {'tribunal': 'litiges', 'district': 'litiges', 'numero_dossier': 'litiges', 'demandeur': 'parties', 'defendeur': 'parties',
         'mis_en_cause': 'parties', 'faits': 'operation', 'droit_apparent': 'operation', 'prejudice': 'operation', 'urgence': 'duree',
         'conclusions': 'operation', 'cautionnement': 'economie', 'pieces': 'conditions', 'declarant': 'conditions', 'date_presentation': 'duree'},
        {'declarant': 'Personne qui atteste sous serment les faits pertinents dont elle peut attester la véracité (C.p.c., art. 106).',
         'urgence': 'L’injonction provisoire ne peut excéder 10 jours sans le consentement des parties (art. 510).'},
        ia=True, roles={'demandeur': 'client', 'defendeur': 'adverse'}),
    'qc_contrat_travail': _q(
        {'employeur': 'parties', 'salarie': 'parties', 'poste': 'operation', 'fonctions': 'operation', 'lieu_travail': 'obligations',
         'date_debut': 'duree', 'date_fin': 'duree', 'horaire': 'obligations', 'remuneration': 'economie', 'avantages': 'economie',
         'non_concurrence_portee': 'obligations'},
        {'non_concurrence_portee': 'Limitée quant au temps, au lieu et au genre de travail (C.c.Q., art. 2089).', 'autre_langue': _AIDE_LANGUE},
        [_signataires('fr', 'contrat de travail')]),
    'qc_bail_commercial': _q(
        {'locateur': 'parties', 'locataire': 'parties', 'lieux': 'operation', 'usage': 'obligations', 'duree': 'duree', 'date_debut': 'duree',
         'loyer': 'economie', 'frais': 'economie', 'entretien': 'obligations', 'assurances': 'responsabilite', 'garantie': 'conditions'},
        {'lieux': 'Adresse, local et, si le bail est inscrit au registre foncier, désignation cadastrale.'},
        [_signataires('fr', 'bail commercial')]),
    'qc_petites_creances': _q(
        {'district': 'litiges', 'demandeur': 'parties', 'domicile_demandeur': 'parties', 'mandataire': 'pouvoirs', 'defendeur': 'parties',
         'domicile_defendeur': 'parties', 'faits': 'operation', 'nature_creance': 'operation', 'montant': 'economie', 'interets': 'economie',
         'conclusions': 'operation', 'pieces': 'conditions'},
        {'montant': 'Au plus 15 000 $, sans tenir compte des intérêts (C.p.c., art. 536).',
         'mandataire': 'Jamais l’avocat (C.p.c., art. 542) : conjoint, parent, allié ou ami ; pour une personne morale, un dirigeant ou un salarié.'},
        [_signataires('fr', 'demande aux petites créances')], roles={'demandeur': 'client', 'defendeur': 'adverse'}),
    'on_demand_letter': _q(
        {'recipient': 'parties', 'recipient_address': 'parties', 'client': 'parties', 'subject': 'operation', 'facts': 'operation',
         'demand': 'obligations', 'deadline': 'duree', 'delivery_method': 'conditions', 'lawyer': 'pouvoirs'},
        {'delivery_method': 'A method that proves delivery (courier, registered mail, email with confirmation).'},
        roles={'client': 'client', 'recipient': 'adverse'}, parties=('client', 'recipient')),
    'on_statement_of_claim': _q(
        {'court_file_no': 'litiges', 'relief': 'operation', 'parties_description': 'parties', 'facts': 'operation', 'damages': 'economie',
         'place_of_trial': 'litiges', 'lawyer': 'pouvoirs'},
        {'facts': 'Material facts only, not the evidence (rule 25.06 (1)).'}, ia=True,
        roles={'plaintiff': 'client', 'defendant': 'adverse'}, parties=('plaintiff', 'defendant')),
    'on_statement_of_defence': _q(
        {'court_file_no': 'litiges', 'admitted': 'operation', 'denied': 'operation', 'no_knowledge': 'operation', 'defendant_version': 'operation',
         'service_date': 'duree', 'lawyer': 'pouvoirs'},
        {'service_date': '20 days if served in Ontario, 40 elsewhere in Canada or the United States, 60 elsewhere (rule 18.01).'}, ia=True,
        roles={'defendant': 'client', 'plaintiff': 'adverse'}, parties=('plaintiff', 'defendant')),
    'on_affidavit': _q(
        {'court_file_no': 'litiges', 'deponent': 'parties', 'municipality': 'parties', 'capacity': 'pouvoirs', 'facts': 'operation',
         'exhibits': 'conditions', 'sworn_place': 'conditions', 'commissioner': 'conditions'},
        {'facts': 'First person, numbered paragraphs, facts within the deponent’s personal knowledge (rule 4.06).'},
        parties=('plaintiff', 'defendant', 'deponent')),
    'on_notice_of_motion': _q(
        {'court_file_no': 'litiges', 'moving_party': 'parties', 'hearing_date': 'duree', 'hearing_place': 'litiges', 'hearing_method': 'litiges',
         'relief': 'operation', 'grounds': 'operation', 'evidence': 'conditions', 'lawyer': 'pouvoirs'},
        {'hearing_date': 'Serve the notice at least seven days before the hearing (rule 37.07 (6)).'}, ia=True,
        parties=('plaintiff', 'defendant', 'moving_party'),
        precisions={'hearing_method': {'type': 'choix', 'options': ['In person', 'By videoconference', 'By telephone', 'In writing']}}),
    'on_employment_agreement': _q(
        {'employer': 'parties', 'employee': 'parties', 'position': 'operation', 'duties': 'operation', 'start_date': 'duree', 'end_date': 'duree',
         'work_location': 'obligations', 'hours': 'obligations', 'pay': 'economie', 'pay_period': 'economie', 'benefits': 'economie',
         'vacation': 'economie', 'contact': 'parties'},
        {'restricted_non_compete': _AIDE_NC_ON, 'pay_period': 'Pay period and pay day set under the Employment Standards Act, 2000.'},
        [_signataires('en', 'employment agreement')], parties=('employer', 'employee')),
    'on_commercial_lease': _q(
        {'landlord': 'parties', 'tenant': 'parties', 'premises': 'operation', 'use': 'obligations', 'term': 'duree', 'commencement': 'duree',
         'base_rent': 'economie', 'additional_rent': 'economie', 'deposit': 'economie', 'insurance': 'responsabilite', 'indemnifier': 'parties'},
        {'additional_rent': 'Operating costs, realty taxes and HST: how they are estimated and reconciled.'},
        [_signataires('en', 'commercial lease')], parties=('landlord', 'tenant')),
    'fed_statement_of_claim': _q(
        {'court_file_no': 'litiges', 'relief': 'operation', 'jurisdiction_basis': 'litiges', 'facts': 'operation', 'place_of_trial': 'litiges',
         'lawyer': 'pouvoirs'},
        {'jurisdiction_basis': 'The statutory grant of jurisdiction to the Federal Court relied on.'}, ia=True,
        roles={'plaintiff': 'client', 'defendant': 'adverse'}, parties=('plaintiff', 'defendant')),
    'fed_judicial_review': _q(
        {'court_file_no': 'litiges', 'tribunal': 'parties', 'decision_date': 'duree', 'decision_particulars': 'operation',
         'communication_date': 'duree', 'relief': 'operation', 'grounds': 'operation', 'documents': 'conditions', 'hearing_place': 'litiges',
         'lawyer': 'pouvoirs'},
        {'communication_date': 'Starting point of the 30-day limit (Federal Courts Act, s. 18.1 (2)).'}, ia=True,
        roles={'applicant': 'client', 'respondent': 'adverse'}, parties=('applicant', 'respondent')),
}

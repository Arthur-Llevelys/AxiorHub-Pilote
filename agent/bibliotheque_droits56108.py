"""5.6.108 (lot B) : premiers ensembles de trames par droit applicable — À L'ÉTAT DE BROUILLON.

Pour chaque système prioritaire (FR, UK-EAW, DE, ES, CA-QC, CA-ON), un ensemble homogène : questionnaire de mission, note de consultation avec
options, accord de confidentialité, prestation B2B, lettre d'intention, suivi des obligations. Les trames de confidentialité, de prestation et
d'intention existent déjà pour FR, DE, ES et UK-EAW (``bibliotheque_fr5639``, ``bibliotheque_intl5639``) : seules les pièces manquantes sont ajoutées.

Règles de rédaction :
  - chaque trame est rédigée POUR son droit, dans une langue d'usage de ce droit ; aucune n'est la traduction d'un acte français ;
  - les références citées sont des sources de CONTRÔLE (Légifrance, legislation.gov.uk, Gesetze im Internet, BOE, LégisQuébec, lois de l'Ontario,
    lois fédérales du Canada), toujours « à vérifier » à la date de l'acte ; aucun texte protégé n'est reproduit ;
  - aucune trame n'est livrée « validée » : seule une personne habilitée, compétente dans le droit concerné, la fait passer à « à relire » puis
    « validé » (``modeles5684.move``) ; tant qu'elle est en brouillon, elle n'est jamais proposée automatiquement ;
  - conventions d'honoraires, formalités et actes contentieux étrangers : hors de ce premier ensemble ;
  - données fictives seulement (aucun nom, chiffre ou lieu réel).
"""

_R = lambda fr, en, de, es: {'fr': fr, 'en': en, 'de': de, 'es': es}   # noqa: E731


def _officiel(ident, repli):
    """5.6.122 (lot RW3) : texte officiel repris mot pour mot de sa copie datée et vérifiée (``conformite56122``) ; copie absente : repère à compléter."""
    try:
        from .conformite56122 import textes
        t = textes().get(ident)
    except Exception:   # noqa: BLE001 — copie illisible : la trame reste utilisable, le repère le dit
        t = None
    return t['text'].split('\n') if t else [repli]
CONSEIL = 'conseil'


def _t(ident, droit, langue, categorie, type_acte, titre, resume, mots, variables, clauses, texte, sources, profils=(), incompatibilites=()):
    return {'id': ident, 'langue': langue, 'droit': droit, 'categorie': categorie, 'formes': (), 'titre': titre, 'resume': resume, 'mots': tuple(mots),
            'variables': list(variables), 'clauses': [(k, lab, on, '') for k, lab, on in clauses], 'fixes': {}, 'texte': list(texte),
            'type_acte': type_acte, 'profils': list(profils), 'sources': list(sources), 'incompatibilites': [list(p) for p in incompatibilites],
            'nouveau56108': True, 'portee': '%s — trame de travail à l’état de brouillon, à relire par un juriste compétent dans ce droit' % droit}


# ================================================================================================ FRANCE (pièces manquantes de l'ensemble)
FR = [
    _t('fr_questionnaire_mission', 'FR', 'fr', CONSEIL, 'questionnaire-mission', 'Questionnaire d’ouverture de mission',
       _R('Identification du client, vigilance, conflits d’intérêts, objet, droit envisagé, échéances et pièces avant la lettre de mission.',
          'Client intake questionnaire (French law): identification, due diligence, conflicts, scope, deadlines.',
          'Mandatsfragebogen (französisches Recht): Identifizierung, Sorgfaltspflichten, Interessenkonflikte, Fristen.',
          'Cuestionario de inicio del encargo (derecho francés): identificación, diligencia debida, conflictos, plazos.'),
       ('questionnaire d’ouverture de mission', 'questionnaire de mission', 'fiche d’ouverture de dossier'),
       [('client', 'Client (nom ou dénomination, forme, immatriculation)', ''), ('interlocuteur', 'Interlocuteur et qualité', ''),
        ('autres_parties', 'Autres parties et adversaires connus', ''), ('objet', 'Objet de la demande', ''),
        ('droit_envisage', 'Droit applicable envisagé', ''), ('juridiction', 'Juridiction ou autorité envisagée', ''),
        ('echeances', 'Échéances et délais connus', ''), ('documents', 'Documents remis', ''), ('date_acte', 'Date', '')],
       [('personne_morale', 'Client personne morale', True), ('international', 'Élément d’extranéité', False),
        ('contentieux', 'Affaire contentieuse ou précontentieuse', False)],
       ['# QUESTIONNAIRE D’OUVERTURE DE MISSION', '', 'Date : {{date_acte}}',
        '## Identification du client', 'Client : {{client}}', 'Interlocuteur et qualité : {{interlocuteur}}',
        '[[si personne_morale]]', 'Représentant légal, justificatif de pouvoir et extrait d’immatriculation récent : [À COMPLÉTER]',
        'Bénéficiaires effectifs déclarés : [À COMPLÉTER]', '[[fin]]',
        '## Vigilance', 'Pièces recueillies au titre des obligations de vigilance de l’avocat, lorsque la mission y est soumise (Code monétaire et '
        'financier, articles L. 561-1 et suivants, à vérifier selon la nature de la mission) : [À COMPLÉTER]',
        '## Conflits d’intérêts', 'Autres parties et adversaires connus : {{autres_parties}}',
        'Vérification des conflits d’intérêts faite le [À COMPLÉTER] par [À COMPLÉTER] ; résultat : [À COMPLÉTER].',
        '## Objet de la mission', '{{objet}}', 'Résultat attendu, contraintes de calendrier, de budget et de confidentialité : [À COMPLÉTER]',
        '## Droit applicable et juridiction', 'Droit applicable envisagé : {{droit_envisage}}. Juridiction ou autorité envisagée : {{juridiction}}.',
        '[[si international]]', 'Pays concernés, langue des actes et intervention d’un conseil local à confirmer : [À COMPLÉTER]', '[[fin]]',
        '[[si contentieux]]', '## Contentieux', 'Juridiction saisie ou à saisir, numéro de rôle, prochaine audience, actes reçus et délais de recours en '
        'cours : [À COMPLÉTER]', '[[fin]]',
        '## Échéances', '{{echeances}}',
        '## Documents', 'Documents remis : {{documents}}', 'Documents à obtenir : [À COMPLÉTER]',
        '## Suites', 'Ces réponses servent à établir la lettre de mission et, s’il y a lieu, la convention d’honoraires, qui font l’objet de documents '
        'distincts.'],
       ['Code monétaire et financier, art. L. 561-1 et s. — Légifrance', 'Règlement intérieur national de la profession d’avocat (conflits d’intérêts)'],
       ('client', 'cabinet')),
    _t('fr_note_consultation', 'FR', 'fr', CONSEIL, 'note-consultation', 'Note de consultation avec options',
       _R('Question, réponse courte, faits retenus, règles applicables, options comparées, recommandation et points à confirmer.',
          'Advice memorandum with options (French law).', 'Beratungsvermerk mit Handlungsoptionen (französisches Recht).',
          'Nota de consulta con opciones (derecho francés).'),
       ('note de consultation', 'consultation avec options', 'note d’analyse avec options'),
       [('destinataire', 'Destinataire', ''), ('auteur', 'Auteur', ''), ('reference', 'Référence du dossier', ''), ('objet', 'Objet', ''),
        ('question', 'Question posée', ''), ('faits', 'Faits retenus et hypothèses', ''), ('date_acte', 'Date', '')],
       [('option_c', 'Troisième option', False), ('urgence', 'Point d’urgence', False)],
       ['# NOTE DE CONSULTATION', '', 'Confidentiel — correspondance entre l’avocat et son client', 'Destinataire : {{destinataire}}',
        'Auteur : {{auteur}}', 'Date : {{date_acte}}', 'Référence : {{reference}}', 'Objet : {{objet}}',
        '## Question posée', '{{question}}',
        '## Réponse en bref', '[À COMPLÉTER : réponse en deux ou trois phrases, avec son degré de certitude]',
        '## Faits retenus et hypothèses', '{{faits}}', 'L’analyse repose sur ces faits et sur les pièces communiquées ; un fait nouveau peut la modifier.',
        '## Règles applicables', '[À COMPLÉTER : textes et décisions avec leur référence, vérifiés à la date de la note sur Légifrance ou la source '
        'officielle]',
        '## Options', 'Option A — [À COMPLÉTER] : avantages, risques, coût et délai estimés.', 'Option B — [À COMPLÉTER] : avantages, risques, coût et '
        'délai estimés.',
        '[[si option_c]]', 'Option C — [À COMPLÉTER] : avantages, risques, coût et délai estimés.', '[[fin]]',
        '## Recommandation', '[À COMPLÉTER : option recommandée, raisons, et circonstances qui rendraient une autre option préférable]',
        '[[si urgence]]', '## Point d’urgence', '[À COMPLÉTER : délai à respecter, mesure conservatoire et dernier jour utile]', '[[fin]]',
        '## Points à confirmer', '[À COMPLÉTER : informations et pièces manquantes]',
        '## Portée', 'La note est établie au regard du droit français en vigueur à sa date ; elle ne vaut pas avis sur un droit étranger.'],
       ['Légifrance — textes et décisions cités, vérifiés à la date de la note'], ('client', 'cabinet')),
    _t('fr_suivi_obligations', 'FR', 'fr', CONSEIL, 'suivi-obligations', 'Tableau de suivi des obligations',
       _R('Obligations du contrat, échéances, preuves d’exécution, renouvellement, garanties, prescription et manquements constatés.',
          'Contract obligations tracker (French law).', 'Übersicht der Vertragspflichten (französisches Recht).',
          'Seguimiento de obligaciones contractuales (derecho francés).'),
       ('suivi des obligations', 'tableau de suivi des obligations', 'suivi d’exécution du contrat'),
       [('contrat', 'Contrat suivi (intitulé, date, parties)', ''), ('parties', 'Parties', ''), ('responsable', 'Responsable du suivi au cabinet', ''),
        ('obligations', 'Obligations (une par ligne : débiteur — obligation — échéance — clause)', ''), ('date_acte', 'Mis à jour le', '')],
       [('renouvellement', 'Échéance de renouvellement ou de résiliation', True), ('garanties', 'Garanties et sûretés à suivre', False)],
       ['# TABLEAU DE SUIVI DES OBLIGATIONS', '', 'Contrat : {{contrat}}', 'Parties : {{parties}}', 'Responsable du suivi : {{responsable}}',
        'Mis à jour le : {{date_acte}}',
        '## Obligations à exécuter', '{{obligations}}', 'Pour chaque obligation : preuve d’exécution attendue, date du constat, statut (à faire, en cours, '
        'exécutée, contestée).',
        '[[si renouvellement]]', '## Renouvellement et résiliation', 'Échéance, préavis et forme de la notification : [À COMPLÉTER]. Rappel à prévoir '
        '[À COMPLÉTER] jours avant le dernier jour utile.', '[[fin]]',
        '[[si garanties]]', '## Garanties et sûretés', 'Garantie, bénéficiaire, montant, date d’expiration, formalités de maintien : [À COMPLÉTER]', '[[fin]]',
        '## Prescription', 'Délai de droit commun de cinq ans (Code civil, article 2224 ; entre commerçants, Code de commerce, article L. 110-4), sous '
        'réserve d’un délai spécial ou d’un aménagement contractuel ; point de départ à vérifier pour chaque obligation.',
        '## Manquements constatés', 'Date, obligation, preuve, mise en demeure envisagée : [À COMPLÉTER]',
        '## Règle de suivi', 'Aucune relance ni mise en demeure ne part de ce tableau : toute action externe est décidée et envoyée par l’avocat.'],
       ['Code civil, art. 2224 ; Code de commerce, art. L. 110-4 — Légifrance'], ('parties au contrat suivi',)),
]

# ================================================================================================ ALLEMAGNE (pièces manquantes)
DE = [
    _t('de_mandatsfragebogen', 'DE', 'de', CONSEIL, 'questionnaire-mission', 'Mandatsfragebogen',
       _R('Questionnaire d’ouverture de mandat de droit allemand : mandant, identification, conflits, objet, délais.',
          'Client intake questionnaire (German law).', 'Mandatsfragebogen: Mandant, Identifizierung, Interessenkollision, Gegenstand, Fristen.',
          'Cuestionario de inicio del encargo (derecho alemán).'),
       ('mandatsfragebogen', 'fragebogen zur mandatsannahme'),
       [('mandant', 'Mandant (Name oder Firma, Rechtsform, Register)', ''), ('ansprechpartner', 'Ansprechpartner und Funktion', ''),
        ('gegner', 'Gegner und weitere Beteiligte', ''), ('gegenstand', 'Gegenstand des Mandats', ''), ('recht', 'Anwendbares Recht (vorläufig)', ''),
        ('gericht', 'Gericht oder Behörde', ''), ('fristen', 'Bekannte Fristen', ''), ('unterlagen', 'Übergebene Unterlagen', ''), ('datum', 'Datum', '')],
       [('juristische_person', 'Mandant ist eine juristische Person', True), ('streitig', 'Streitige Angelegenheit', False)],
       ['# Mandatsfragebogen', '', 'Datum: {{datum}}',
        '## Mandant', 'Mandant: {{mandant}}', 'Ansprechpartner und Funktion: {{ansprechpartner}}',
        '[[si juristische_person]]', 'Vertretungsberechtigte, aktueller Registerauszug und wirtschaftlich Berechtigte: [ZU ERGÄNZEN]', '[[fin]]',
        '## Identifizierung', 'Identifizierung nach dem Geldwäschegesetz, soweit das Mandat in dessen Anwendungsbereich fällt (§§ 10 ff. GwG, zu '
        'prüfen): [ZU ERGÄNZEN]',
        '## Interessenkollision', 'Gegner und weitere Beteiligte: {{gegner}}', 'Kollisionsprüfung (§ 43a Abs. 4 BRAO) am [ZU ERGÄNZEN] durch '
        '[ZU ERGÄNZEN]; Ergebnis: [ZU ERGÄNZEN].',
        '## Gegenstand des Mandats', '{{gegenstand}}', 'Ziel des Mandanten, Budget und Zeitrahmen: [ZU ERGÄNZEN]',
        '## Anwendbares Recht und Zuständigkeit', 'Anwendbares Recht (vorläufig): {{recht}}. Gericht oder Behörde: {{gericht}}.',
        '[[si streitig]]', '## Streitige Angelegenheit', 'Aktenzeichen, Verfahrensstand, nächster Termin, laufende Rechtsmittel- und Begründungsfristen: '
        '[ZU ERGÄNZEN]', '[[fin]]',
        '## Fristen', '{{fristen}}',
        '## Unterlagen', 'Übergeben: {{unterlagen}}', 'Noch anzufordern: [ZU ERGÄNZEN]',
        '## Weiteres Vorgehen', 'Mandatsvereinbarung und gegebenenfalls Vergütungsvereinbarung werden gesondert erstellt.'],
       ['Geldwäschegesetz (GwG) — Gesetze im Internet', 'Bundesrechtsanwaltsordnung (BRAO), § 43a — Gesetze im Internet'], ('Mandant', 'Kanzlei')),
    _t('de_beratungsvermerk', 'DE', 'de', CONSEIL, 'note-consultation', 'Beratungsvermerk mit Handlungsoptionen',
       _R('Note de consultation de droit allemand : question, réponse courte, appréciation, options, recommandation.',
          'Advice memorandum with options (German law).', 'Beratungsvermerk: Fragestellung, Kurzantwort, Würdigung, Handlungsoptionen, Empfehlung.',
          'Nota de consulta con opciones (derecho alemán).'),
       ('beratungsvermerk', 'vermerk mit handlungsoptionen', 'mandantenmemo'),
       [('empfaenger', 'Empfänger', ''), ('verfasser', 'Verfasser', ''), ('aktenzeichen', 'Aktenzeichen', ''), ('betreff', 'Betreff', ''),
        ('frage', 'Fragestellung', ''), ('sachverhalt', 'Sachverhalt und Annahmen', ''), ('datum', 'Datum', '')],
       [('option_c', 'Dritte Option', False), ('eilig', 'Eilbedürftigkeit', False)],
       ['# Beratungsvermerk', '', 'Vertraulich — anwaltliche Beratung', 'An: {{empfaenger}}', 'Von: {{verfasser}}', 'Datum: {{datum}}',
        'Aktenzeichen: {{aktenzeichen}}', 'Betreff: {{betreff}}',
        '## Fragestellung', '{{frage}}',
        '## Kurzantwort', '[ZU ERGÄNZEN: Ergebnis in zwei bis drei Sätzen, mit Grad der Sicherheit]',
        '## Sachverhalt und Annahmen', '{{sachverhalt}}', 'Die Würdigung beruht auf diesem Sachverhalt und den übergebenen Unterlagen; neue Tatsachen '
        'können sie ändern.',
        '## Rechtliche Würdigung', '[ZU ERGÄNZEN: Normen und Entscheidungen mit Fundstelle, zum Datum des Vermerks an der amtlichen Quelle geprüft]',
        '## Handlungsoptionen', 'Option A — [ZU ERGÄNZEN]: Vorteile, Risiken, Kosten und Zeitrahmen.', 'Option B — [ZU ERGÄNZEN]: Vorteile, Risiken, '
        'Kosten und Zeitrahmen.',
        '[[si option_c]]', 'Option C — [ZU ERGÄNZEN]: Vorteile, Risiken, Kosten und Zeitrahmen.', '[[fin]]',
        '## Empfehlung', '[ZU ERGÄNZEN: empfohlene Option und Gründe]',
        '[[si eilig]]', '## Eilbedürftigkeit', '[ZU ERGÄNZEN: einzuhaltende Frist, Sicherungsmaßnahme, letzter Tag]', '[[fin]]',
        '## Offene Punkte', '[ZU ERGÄNZEN: fehlende Informationen und Unterlagen]',
        '## Reichweite', 'Der Vermerk beruht auf deutschem Recht zum Zeitpunkt seiner Erstellung und enthält keine Aussage zu ausländischem Recht.'],
       ['Gesetze im Internet — zitierte Normen, zum Datum des Vermerks geprüft'], ('Mandant', 'Kanzlei')),
    _t('de_pflichtenuebersicht', 'DE', 'de', CONSEIL, 'suivi-obligations', 'Übersicht der Vertragspflichten',
       _R('Suivi des obligations d’un contrat de droit allemand : échéances, preuves, résiliation, sûretés, prescription.',
          'Contract obligations tracker (German law).', 'Pflichtenübersicht: Fristen, Erfüllungsnachweise, Kündigung, Sicherheiten, Verjährung.',
          'Seguimiento de obligaciones (derecho alemán).'),
       ('pflichtenubersicht', 'ubersicht der vertragspflichten', 'vertragsuberwachung'),
       [('vertrag', 'Vertrag (Bezeichnung, Datum, Parteien)', ''), ('parteien', 'Parteien', ''), ('verantwortlich', 'Verantwortlich in der Kanzlei', ''),
        ('pflichten', 'Pflichten (je Zeile: Schuldner — Pflicht — Fälligkeit — Klausel)', ''), ('datum', 'Stand', '')],
       [('kuendigung', 'Laufzeit und Kündigung', True), ('sicherheiten', 'Sicherheiten', False)],
       ['# Übersicht der Vertragspflichten', '', 'Vertrag: {{vertrag}}', 'Parteien: {{parteien}}', 'Verantwortlich: {{verantwortlich}}', 'Stand: {{datum}}',
        '## Zu erfüllende Pflichten', '{{pflichten}}', 'Je Pflicht: erwarteter Erfüllungsnachweis, Datum der Feststellung, Status (offen, in Bearbeitung, '
        'erfüllt, streitig).',
        '[[si kuendigung]]', '## Laufzeit und Kündigung', 'Vertragsende, Kündigungsfrist und Form der Erklärung: [ZU ERGÄNZEN]. Erinnerung [ZU ERGÄNZEN] '
        'Tage vor dem letzten möglichen Tag.', '[[fin]]',
        '[[si sicherheiten]]', '## Sicherheiten', 'Bürgschaft oder Garantie, Begünstigter, Betrag, Ablaufdatum: [ZU ERGÄNZEN]', '[[fin]]',
        '## Verjährung', 'Regelmäßige Verjährungsfrist von drei Jahren ab dem Schluss des Jahres, in dem der Anspruch entstanden ist und der Gläubiger '
        'Kenntnis erlangt hat (§§ 195, 199 BGB), vorbehaltlich besonderer Fristen und vertraglicher Regelungen; Fristberechnung nach §§ 187 ff. BGB — '
        'für jede Pflicht zu prüfen.',
        '## Festgestellte Pflichtverletzungen', 'Datum, Pflicht, Nachweis, beabsichtigte Mahnung oder Fristsetzung: [ZU ERGÄNZEN]',
        '## Regel', 'Aus dieser Übersicht wird weder eine Mahnung noch eine Erklärung versandt: jede Außenwirkung entscheidet und versendet der Anwalt.'],
       ['Bürgerliches Gesetzbuch (BGB), §§ 187 ff., 195, 199 — Gesetze im Internet'], ('Vertragsparteien',)),
]

# ================================================================================================ ESPAGNE (pièces manquantes)
ES = [
    _t('es_cuestionario_encargo', 'ES', 'es', CONSEIL, 'questionnaire-mission', 'Cuestionario de inicio del encargo',
       _R('Questionnaire d’ouverture de mission de droit espagnol : client, diligence, conflits, objet, délais.',
          'Client intake questionnaire (Spanish law).', 'Mandatsfragebogen (spanisches Recht).',
          'Cuestionario de inicio del encargo: cliente, diligencia debida, conflicto de intereses, objeto, plazos.'),
       ('cuestionario de inicio del encargo', 'cuestionario del encargo'),
       [('cliente', 'Cliente (nombre o denominación, forma, registro)', ''), ('contacto', 'Persona de contacto y cargo', ''),
        ('contrarios', 'Partes contrarias y otros intervinientes', ''), ('objeto', 'Objeto del encargo', ''), ('derecho', 'Derecho aplicable previsto', ''),
        ('organo', 'Juzgado, tribunal u organismo', ''), ('plazos', 'Plazos conocidos', ''), ('documentos', 'Documentación entregada', ''), ('fecha', 'Fecha', '')],
       [('persona_juridica', 'Cliente persona jurídica', True), ('litigio', 'Asunto contencioso', False)],
       ['# Cuestionario de inicio del encargo', '', 'Fecha: {{fecha}}',
        '## Cliente', 'Cliente: {{cliente}}', 'Persona de contacto y cargo: {{contacto}}',
        '[[si persona_juridica]]', 'Administradores o apoderados, poder de representación, información registral reciente y titular real: [A COMPLETAR]',
        '[[fin]]',
        '## Identificación y diligencia debida', 'Documentación de identificación y diligencia debida conforme a la Ley 10/2010, de prevención del '
        'blanqueo de capitales, en la medida en que el encargo esté sujeto a ella (a comprobar): [A COMPLETAR]',
        '## Conflicto de intereses', 'Partes contrarias y otros intervinientes: {{contrarios}}', 'Comprobación de conflicto de intereses realizada el '
        '[A COMPLETAR] por [A COMPLETAR]; resultado: [A COMPLETAR].',
        '## Objeto del encargo', '{{objeto}}', 'Objetivo del cliente, presupuesto y calendario: [A COMPLETAR]',
        '## Derecho aplicable y jurisdicción', 'Derecho aplicable previsto: {{derecho}}. Juzgado, tribunal u organismo: {{organo}}.',
        '[[si litigio]]', '## Asunto contencioso', 'Número de procedimiento, estado, próxima vista y plazos procesales en curso: [A COMPLETAR]', '[[fin]]',
        '## Plazos', '{{plazos}}',
        '## Documentación', 'Entregada: {{documentos}}', 'Pendiente de obtener: [A COMPLETAR]',
        '## Siguientes pasos', 'La hoja de encargo y, en su caso, el presupuesto de honorarios se elaboran por separado.'],
       ['Ley 10/2010, de prevención del blanqueo de capitales — BOE', 'Estatuto General de la Abogacía Española — BOE'], ('cliente', 'despacho')),
    _t('es_nota_consulta', 'ES', 'es', CONSEIL, 'note-consultation', 'Nota de consulta con opciones',
       _R('Note de consultation de droit espagnol : question, réponse courte, analyse, options, recommandation.',
          'Advice memorandum with options (Spanish law).', 'Beratungsvermerk mit Handlungsoptionen (spanisches Recht).',
          'Nota de consulta: cuestión, respuesta breve, análisis, opciones y recomendación.'),
       ('nota de consulta', 'nota con opciones', 'informe con opciones'),
       [('destinatario', 'Destinatario', ''), ('autor', 'Autor', ''), ('referencia', 'Referencia del asunto', ''), ('asunto', 'Asunto', ''),
        ('cuestion', 'Cuestión planteada', ''), ('hechos', 'Hechos y premisas', ''), ('fecha', 'Fecha', '')],
       [('opcion_c', 'Tercera opción', False), ('urgente', 'Urgencia', False)],
       ['# Nota de consulta', '', 'Confidencial — asesoramiento jurídico', 'Para: {{destinatario}}', 'De: {{autor}}', 'Fecha: {{fecha}}',
        'Referencia: {{referencia}}', 'Asunto: {{asunto}}',
        '## Cuestión planteada', '{{cuestion}}',
        '## Respuesta breve', '[A COMPLETAR: conclusión en dos o tres frases, con su grado de certeza]',
        '## Hechos y premisas', '{{hechos}}', 'El análisis se basa en estos hechos y en la documentación recibida; un hecho nuevo puede modificarlo.',
        '## Análisis jurídico', '[A COMPLETAR: normas y resoluciones con su referencia, comprobadas en la fuente oficial a la fecha de la nota]',
        '## Opciones', 'Opción A — [A COMPLETAR]: ventajas, riesgos, coste y plazo estimados.', 'Opción B — [A COMPLETAR]: ventajas, riesgos, coste y '
        'plazo estimados.',
        '[[si opcion_c]]', 'Opción C — [A COMPLETAR]: ventajas, riesgos, coste y plazo estimados.', '[[fin]]',
        '## Recomendación', '[A COMPLETAR: opción recomendada y motivos]',
        '[[si urgente]]', '## Urgencia', '[A COMPLETAR: plazo que debe respetarse, medida cautelar y último día]', '[[fin]]',
        '## Puntos pendientes', '[A COMPLETAR: información y documentos que faltan]',
        '## Alcance', 'La nota se refiere al Derecho español vigente a su fecha y no contiene opinión sobre un Derecho extranjero.'],
       ['BOE — normas citadas, comprobadas a la fecha de la nota'], ('cliente', 'despacho')),
    _t('es_seguimiento_obligaciones', 'ES', 'es', CONSEIL, 'suivi-obligations', 'Seguimiento de obligaciones contractuales',
       _R('Suivi des obligations d’un contrat de droit espagnol : échéances, preuves, résiliation, garanties, prescription.',
          'Contract obligations tracker (Spanish law).', 'Übersicht der Vertragspflichten (spanisches Recht).',
          'Seguimiento de obligaciones: vencimientos, prueba del cumplimiento, resolución, garantías y prescripción.'),
       ('seguimiento de obligaciones', 'cuadro de obligaciones'),
       [('contrato', 'Contrato (título, fecha, partes)', ''), ('partes', 'Partes', ''), ('responsable', 'Responsable en el despacho', ''),
        ('obligaciones', 'Obligaciones (una por línea: deudor — obligación — vencimiento — cláusula)', ''), ('fecha', 'Actualizado el', '')],
       [('vencimiento', 'Duración, prórroga y resolución', True), ('garantias', 'Garantías', False)],
       ['# Seguimiento de obligaciones contractuales', '', 'Contrato: {{contrato}}', 'Partes: {{partes}}', 'Responsable: {{responsable}}',
        'Actualizado el: {{fecha}}',
        '## Obligaciones pendientes', '{{obligaciones}}', 'Para cada obligación: prueba del cumplimiento esperada, fecha de constatación y estado '
        '(pendiente, en curso, cumplida, controvertida).',
        '[[si vencimiento]]', '## Duración, prórroga y resolución', 'Fecha de vencimiento, preaviso y forma de la comunicación: [A COMPLETAR]. Aviso '
        '[A COMPLETAR] días antes del último día hábil.', '[[fin]]',
        '[[si garantias]]', '## Garantías', 'Garantía, beneficiario, importe y fecha de vencimiento: [A COMPLETAR]', '[[fin]]',
        '## Prescripción', 'Plazo general de cinco años para las acciones personales sin plazo especial (artículo 1964 del Código Civil), salvo plazo '
        'especial o pacto; día inicial que debe comprobarse para cada obligación.',
        '## Incumplimientos constatados', 'Fecha, obligación, prueba y requerimiento previsto: [A COMPLETAR]',
        '## Regla', 'Desde este cuadro no se envía ningún requerimiento ni comunicación: toda actuación externa la decide y la envía el abogado.'],
       ['Código Civil, art. 1964 — BOE'], ('partes del contrato',)),
]

# ================================================================================================ ANGLETERRE ET PAYS DE GALLES (pièces manquantes)
UK = [
    _t('uk_client_questionnaire', 'UK-EAW', 'en', CONSEIL, 'questionnaire-mission', 'Client Intake Questionnaire',
       _R('Questionnaire d’ouverture de mission (Angleterre et pays de Galles) : client, vigilance, conflits, objet, délais.',
          'Client intake questionnaire (England and Wales): client, due diligence, conflicts, scope, deadlines.',
          'Mandatsfragebogen (englisches Recht).', 'Cuestionario de inicio del encargo (derecho inglés).'),
       ('client intake questionnaire', 'new matter questionnaire'),
       [('client', 'Client (name, legal form, registered number)', ''), ('contact', 'Contact and role', ''),
        ('other_parties', 'Other parties and known opponents', ''), ('scope', 'Scope of the instructions', ''),
        ('governing_law', 'Expected governing law', ''), ('forum', 'Court, tribunal or authority', ''), ('deadlines', 'Known deadlines', ''),
        ('documents', 'Documents received', ''), ('date', 'Date', '')],
       [('entity', 'Client is a company or other entity', True), ('dispute', 'Contentious matter', False)],
       ['# Client Intake Questionnaire', '', 'Date: {{date}}',
        '## Client', 'Client: {{client}}', 'Contact and role: {{contact}}',
        '[[si entity]]', 'Directors or authorised signatories, evidence of authority, current registry extract and persons with significant control: '
        '[TO BE COMPLETED]', '[[fin]]',
        '## Customer due diligence', 'Identification and verification under the Money Laundering, Terrorist Financing and Transfer of Funds '
        '(Information on the Payer) Regulations 2017, where the instructions fall within their scope (to be checked): [TO BE COMPLETED]',
        '## Conflicts of interest', 'Other parties and known opponents: {{other_parties}}', 'Conflict check carried out on [TO BE COMPLETED] by '
        '[TO BE COMPLETED]; outcome: [TO BE COMPLETED].',
        '## Scope', '{{scope}}', 'Client objectives, budget and timetable: [TO BE COMPLETED]',
        '## Governing law and forum', 'Expected governing law: {{governing_law}}. Court, tribunal or authority: {{forum}}.',
        '[[si dispute]]', '## Contentious matter', 'Claim number, stage of proceedings, next hearing and procedural deadlines running: [TO BE COMPLETED]',
        '[[fin]]',
        '## Deadlines', '{{deadlines}}',
        '## Documents', 'Received: {{documents}}', 'Still to obtain: [TO BE COMPLETED]',
        '## Next steps', 'The client care letter and the terms of business are prepared separately.'],
       ['Money Laundering, Terrorist Financing and Transfer of Funds (Information on the Payer) Regulations 2017 — legislation.gov.uk',
        'SRA Standards and Regulations (conflicts of interest) — to be checked'], ('client', 'firm')),
    _t('uk_advice_note', 'UK-EAW', 'en', CONSEIL, 'note-consultation', 'Advice Note with Options',
       _R('Note de consultation (Angleterre et pays de Galles) : question, réponse courte, analyse, options, recommandation.',
          'Advice note (England and Wales): question, short answer, analysis, options and recommendation.',
          'Beratungsvermerk mit Handlungsoptionen (englisches Recht).', 'Nota de consulta con opciones (derecho inglés).'),
       ('advice note', 'advice memorandum', 'options paper'),
       [('to', 'To', ''), ('author', 'From', ''), ('reference', 'Matter reference', ''), ('subject', 'Subject', ''), ('question', 'Question', ''),
        ('facts', 'Facts and assumptions', ''), ('date', 'Date', '')],
       [('option_c', 'Third option', False), ('urgent', 'Urgent step', False)],
       ['# Advice Note', '', 'Privileged and confidential — legal advice', 'To: {{to}}', 'From: {{author}}', 'Date: {{date}}', 'Reference: {{reference}}',
        'Subject: {{subject}}',
        '## Question', '{{question}}',
        '## Short answer', '[TO BE COMPLETED: conclusion in two or three sentences, with the level of confidence]',
        '## Facts and assumptions', '{{facts}}', 'This advice relies on these facts and on the documents provided; new facts may change it.',
        '## Analysis', '[TO BE COMPLETED: legislation and case law with citations, checked against the official source at the date of this note]',
        '## Options', 'Option A — [TO BE COMPLETED]: benefits, risks, estimated cost and timing.', 'Option B — [TO BE COMPLETED]: benefits, risks, '
        'estimated cost and timing.',
        '[[si option_c]]', 'Option C — [TO BE COMPLETED]: benefits, risks, estimated cost and timing.', '[[fin]]',
        '## Recommendation', '[TO BE COMPLETED: recommended option and reasons]',
        '[[si urgent]]', '## Urgent step', '[TO BE COMPLETED: deadline, protective step and last day]', '[[fin]]',
        '## Points to confirm', '[TO BE COMPLETED: missing information and documents]',
        '## Scope', 'This note addresses the law of England and Wales at its date and expresses no view on any other law.'],
       ['legislation.gov.uk — legislation cited, checked at the date of the note'], ('client', 'firm')),
    _t('uk_obligations_tracker', 'UK-EAW', 'en', CONSEIL, 'suivi-obligations', 'Contract Obligations Tracker',
       _R('Suivi des obligations (Angleterre et pays de Galles) : échéances, preuves, résiliation, garanties, prescription.',
          'Contract obligations tracker (England and Wales): deadlines, evidence, termination, security, limitation.',
          'Übersicht der Vertragspflichten (englisches Recht).', 'Seguimiento de obligaciones (derecho inglés).'),
       ('obligations tracker', 'contract tracker', 'obligations schedule'),
       [('contract', 'Contract (title, date, parties)', ''), ('parties', 'Parties', ''), ('owner', 'Responsible person at the firm', ''),
        ('obligations', 'Obligations (one per line: obligor — obligation — due date — clause)', ''), ('date', 'Last updated', '')],
       [('renewal', 'Term, renewal and termination', True), ('security', 'Guarantees and security', False)],
       ['# Contract Obligations Tracker', '', 'Contract: {{contract}}', 'Parties: {{parties}}', 'Responsible: {{owner}}', 'Last updated: {{date}}',
        '## Obligations', '{{obligations}}', 'For each obligation: expected evidence of performance, date checked and status (open, in progress, '
        'performed, disputed).',
        '[[si renewal]]', '## Term, renewal and termination', 'Expiry date, notice period and method of service of notices: [TO BE COMPLETED]. Reminder '
        '[TO BE COMPLETED] days before the last day.', '[[fin]]',
        '[[si security]]', '## Guarantees and security', 'Instrument, beneficiary, amount, expiry and steps to maintain it: [TO BE COMPLETED]', '[[fin]]',
        '## Limitation', 'Six years for a claim in simple contract and twelve years for a claim on a deed (Limitation Act 1980, sections 5 and 8), '
        'subject to any special period or contractual provision; the date on which time starts must be checked for each obligation.',
        '## Breaches noted', 'Date, obligation, evidence and intended letter before action: [TO BE COMPLETED]',
        '## Rule', 'No reminder or notice is sent from this tracker: every external step is decided and sent by the lawyer.'],
       ['Limitation Act 1980, ss. 5 and 8 — legislation.gov.uk'], ('contracting parties',)),
]

# ================================================================================================ QUÉBEC (ensemble complet, en français)
_QC_LOIS = ('## Lois applicables et juridiction', 'Le présent document est régi par les lois en vigueur au Québec et les lois fédérales du Canada qui '
            's’y appliquent. Les parties élisent domicile dans le district judiciaire de {{district}}.',
            '## Langue', 'Les parties confirment avoir voulu que le présent document et les documents qui s’y rattachent soient rédigés en français '
            '[À VÉRIFIER : exigences de la Charte de la langue française selon la nature du contrat].')
QC = [
    _t('qc_questionnaire_mandat', 'CA-QC', 'fr', CONSEIL, 'questionnaire-mission', 'Questionnaire d’ouverture de mandat (Québec)',
       _R('Questionnaire d’ouverture de mandat de droit québécois : client, identification, conflits, objet, langue, délais.',
          'Client intake questionnaire (Québec law).', 'Mandatsfragebogen (Recht von Québec).', 'Cuestionario de inicio del encargo (derecho de Quebec).'),
       ('questionnaire d’ouverture de mandat', 'ouverture de mandat', 'questionnaire de mandat'),
       [('client', 'Client (nom ou dénomination, forme juridique, numéro d’entreprise du Québec)', ''), ('interlocuteur', 'Interlocuteur et fonction', ''),
        ('autres_parties', 'Autres parties et parties adverses connues', ''), ('objet', 'Objet du mandat', ''),
        ('province_matiere', 'Province et matière (droit civil québécois, droit fédéral, autre province)', ''),
        ('tribunal', 'Tribunal ou organisme envisagé', ''), ('delais', 'Délais connus', ''), ('documents', 'Documents remis', ''), ('date_acte', 'Date', '')],
       [('personne_morale', 'Client personne morale', True), ('litige', 'Dossier litigieux', False), ('anglais', 'Documents à produire aussi en anglais', False)],
       ['# QUESTIONNAIRE D’OUVERTURE DE MANDAT', '', 'Date : {{date_acte}}',
        '## Client', 'Client : {{client}}', 'Interlocuteur et fonction : {{interlocuteur}}',
        '[[si personne_morale]]', 'Administrateurs ou dirigeants autorisés, résolution ou preuve du pouvoir de signer, état de renseignements à jour '
        'au registre des entreprises : [À COMPLÉTER]', '[[fin]]',
        '## Identification et vérification', 'Identification et vérification de l’identité du client selon les règles du Barreau du Québec applicables '
        'au mandat (à vérifier) : [À COMPLÉTER]',
        '## Conflits d’intérêts', 'Autres parties et parties adverses connues : {{autres_parties}}', 'Vérification faite le [À COMPLÉTER] par '
        '[À COMPLÉTER] ; résultat : [À COMPLÉTER].',
        '## Objet du mandat', '{{objet}}', 'Résultat recherché, budget et échéancier : [À COMPLÉTER]',
        '## Droit applicable', 'Province et matière : {{province_matiere}}. Tribunal ou organisme envisagé : {{tribunal}}.',
        'Le droit applicable est confirmé avant le choix d’un modèle : droit civil du Québec, droit fédéral ou droit d’une autre province.',
        '[[si anglais]]', '## Langue des documents', 'Documents à produire aussi en anglais : lesquels, et version qui prévaut : [À COMPLÉTER]', '[[fin]]',
        '[[si litige]]', '## Dossier litigieux', 'Numéro de dossier de la cour, étape, prochaine présentation, protocole de l’instance et délais en '
        'cours : [À COMPLÉTER]', '[[fin]]',
        '## Délais', '{{delais}}',
        '## Documents', 'Documents remis : {{documents}}', 'Documents à obtenir : [À COMPLÉTER]',
        '## Suites', 'La lettre de mandat et l’entente d’honoraires sont préparées séparément.'],
       ['Code de déontologie des avocats — LégisQuébec (à vérifier)', 'Règles du Barreau du Québec sur l’identification des clients (à vérifier)'],
       ('client', 'cabinet')),
    _t('qc_note_consultation', 'CA-QC', 'fr', CONSEIL, 'note-consultation', 'Note de consultation avec options (Québec)',
       _R('Note de consultation de droit québécois : question, réponse courte, faits, règles, options, recommandation.',
          'Advice memorandum with options (Québec law).', 'Beratungsvermerk mit Handlungsoptionen (Recht von Québec).',
          'Nota de consulta con opciones (derecho de Quebec).'),
       ('note de consultation', 'avis juridique avec options', 'opinion avec options'),
       [('destinataire', 'Destinataire', ''), ('auteur', 'Auteur', ''), ('reference', 'Référence du dossier', ''), ('objet', 'Objet', ''),
        ('question', 'Question posée', ''), ('faits', 'Faits retenus et hypothèses', ''), ('date_acte', 'Date', '')],
       [('option_c', 'Troisième option', False), ('urgence', 'Point d’urgence', False)],
       ['# NOTE DE CONSULTATION', '', 'Confidentiel — secret professionnel de l’avocat', 'Destinataire : {{destinataire}}', 'Auteur : {{auteur}}',
        'Date : {{date_acte}}', 'Référence : {{reference}}', 'Objet : {{objet}}',
        '## Question', '{{question}}',
        '## Réponse courte', '[À COMPLÉTER : conclusion en deux ou trois phrases, avec son degré de certitude]',
        '## Faits et hypothèses', '{{faits}}', 'L’analyse repose sur ces faits et sur les documents remis ; un fait nouveau peut la modifier.',
        '## Règles applicables', '[À COMPLÉTER : dispositions du Code civil du Québec, lois particulières et décisions, avec leur référence, vérifiées '
        'sur LégisQuébec et les sources officielles à la date de la note ; droit fédéral pertinent le cas échéant]',
        '## Options', 'Option A — [À COMPLÉTER] : avantages, risques, coûts et délais estimés.', 'Option B — [À COMPLÉTER] : avantages, risques, coûts '
        'et délais estimés.',
        '[[si option_c]]', 'Option C — [À COMPLÉTER] : avantages, risques, coûts et délais estimés.', '[[fin]]',
        '## Recommandation', '[À COMPLÉTER : option recommandée et motifs]',
        '[[si urgence]]', '## Point d’urgence', '[À COMPLÉTER : délai, mesure conservatoire, dernier jour utile]', '[[fin]]',
        '## Points à confirmer', '[À COMPLÉTER : renseignements et documents manquants]',
        '## Portée', 'La note porte sur le droit applicable au Québec à sa date ; elle ne vaut pas avis sur le droit d’une autre province ou d’un autre '
        'pays.'],
       ['LégisQuébec — dispositions citées, vérifiées à la date de la note', 'Lois du Canada (Justice Laws) — droit fédéral pertinent'],
       ('client', 'cabinet')),
    _t('qc_entente_confidentialite', 'CA-QC', 'fr', 'contrat', 'confidentialite', 'Entente de confidentialité (Québec)',
       _R('Entente de confidentialité de droit québécois, réciproque ou non, avec renseignements personnels et bonne foi.',
          'Confidentiality agreement (Québec law).', 'Geheimhaltungsvereinbarung (Recht von Québec).', 'Acuerdo de confidencialidad (derecho de Quebec).'),
       ('entente de confidentialité', 'entente de non-divulgation', 'accord de confidentialité', 'nda'),
       [('partie_a', 'Partie A', ''), ('partie_b', 'Partie B', ''), ('projet', 'Projet ou fin permise', ''), ('duree', 'Durée de l’obligation', 'trois ans'),
        ('district', 'District judiciaire', ''), ('lieu', 'Lieu de signature', ''), ('date_acte', 'Date', '')],
       [('reciproque', 'Entente réciproque', True), ('renseignements_personnels', 'Renseignements personnels échangés', False),
        ('non_sollicitation', 'Non-sollicitation du personnel', False)],
       ['# ENTENTE DE CONFIDENTIALITÉ', '', '# ENTRE :', '{{partie_a}}', '# ET :', '{{partie_b}}', '',
        '## Objet', 'Dans le cadre de {{projet}} (le « Projet »), [[si reciproque]]chaque partie[[sinon]]la partie A[[fin]] communique des '
        'renseignements confidentiels. La présente entente fixe les conditions de leur protection.',
        '## Renseignements confidentiels', 'Sont confidentiels les renseignements de toute nature communiqués pour le Projet, sous quelque forme que ce '
        'soit, sauf ceux qui sont devenus publics sans faute du destinataire, qu’il connaissait déjà, qu’il a reçus d’un tiers libre de les '
        'communiquer ou qu’il a développés de façon indépendante.',
        '## Obligations du destinataire', 'Le destinataire n’utilise les renseignements qu’aux fins du Projet, les protège avec au moins le même soin '
        'que ses propres renseignements et ne les communique qu’aux personnes qui doivent les connaître et sont tenues à une obligation équivalente.',
        '[[si renseignements_personnels]]', '## Renseignements personnels', 'Les renseignements personnels échangés sont traités conformément à la Loi '
        'sur la protection des renseignements personnels dans le secteur privé ; le destinataire signale sans délai tout incident de confidentialité '
        '[À VÉRIFIER : obligations applicables à la date de l’entente].', '[[fin]]',
        '[[si non_sollicitation]]', '## Non-sollicitation', 'Pendant le Projet et douze mois après, aucune partie ne sollicite le personnel de l’autre '
        'affecté au Projet [À VÉRIFIER : caractère raisonnable de la durée et de la portée].', '[[fin]]',
        '## Durée', 'Les obligations de confidentialité durent {{duree}} à compter de la dernière communication.',
        '## Remise et destruction', 'À la demande de la partie qui les a communiqués, ou à la fin du Projet, le destinataire remet ou détruit les '
        'renseignements et leurs copies, sous réserve des obligations de conservation prévues par la loi.',
        '## Bonne foi et recours', 'Les parties agissent de bonne foi (Code civil du Québec, articles 6, 7 et 1375). Une contravention peut donner lieu, '
        'outre les dommages-intérêts, à une demande d’injonction.',
        '## Absence de licence', 'Aucune disposition n’emporte cession ou licence d’un droit de propriété intellectuelle.'] + list(_QC_LOIS) +
       ['', 'Signé à {{lieu}}, le {{date_acte}}.'],
       ['Code civil du Québec, art. 6, 7 et 1375 — LégisQuébec', 'Loi sur la protection des renseignements personnels dans le secteur privé — LégisQuébec',
        'Charte de la langue française — LégisQuébec'],
       ('partie divulgatrice', 'partie destinataire')),
    _t('qc_contrat_service', 'CA-QC', 'fr', 'contrat', 'prestation-b2b', 'Contrat de service entre entreprises (Québec)',
       _R('Contrat de service de droit québécois entre entreprises : services, prix et taxes, résiliation, propriété intellectuelle.',
          'Business services contract (Québec law).', 'Dienstleistungsvertrag zwischen Unternehmen (Recht von Québec).',
          'Contrato de servicios entre empresas (derecho de Quebec).'),
       ('contrat de service', 'contrat de services', 'contrat de prestation de services'),
       [('prestataire', 'Prestataire (dénomination, adresse, NEQ)', ''), ('client', 'Client (dénomination, adresse, NEQ)', ''), ('services', 'Services', ''),
        ('prix', 'Prix ou mode de calcul', ''), ('delai_paiement', 'Délai de paiement', 'trente jours suivant la facture'),
        ('taux_interet', 'Taux d’intérêt annuel sur les sommes en retard', ''), ('duree', 'Durée', ''), ('plafond', 'Plafond de responsabilité', ''),
        ('district', 'District judiciaire', ''), ('lieu', 'Lieu de signature', ''), ('date_acte', 'Date', '')],
       [('propriete_intellectuelle', 'Cession des droits sur les livrables', True), ('licence_seule', 'Licence d’utilisation seulement (sans cession)', False),
        ('renseignements_personnels', 'Traitement de renseignements personnels', False), ('sous_traitance', 'Sous-traitance permise', False)],
       ['# CONTRAT DE SERVICE', '', '# ENTRE :', '{{prestataire}}, ci-après appelé le « Prestataire »,', '# ET :', '{{client}}, ci-après appelé le « Client ».', '',
        '## Objet', 'Le Prestataire fournit au Client les services suivants : {{services}} (les « Services »), selon les règles du contrat de service '
        '(Code civil du Québec, articles 2098 et suivants).',
        '## Exécution', 'Le Prestataire choisit les moyens d’exécution, agit avec prudence et diligence et selon les usages et règles de son art ; '
        'il n’existe aucun lien de subordination entre les parties.',
        '## Prix et paiement', 'Le Client paie {{prix}}, plus les taxes applicables (TPS et TVQ), dans un délai de {{delai_paiement}}. Toute somme en '
        'retard porte intérêt au taux annuel de {{taux_interet}}.',
        '## Durée', 'Le contrat dure {{duree}}.',
        '## Résiliation', 'Le Client peut résilier unilatéralement le contrat (Code civil du Québec, article 2125) ; il paie alors les Services rendus '
        'et les frais engagés jusqu’à la résiliation, selon les règles du Code. Le Prestataire ne peut résilier que pour un motif sérieux et non à '
        'contretemps (article 2126) [À VÉRIFIER : portée de tout aménagement conventionnel de ces règles].',
        '[[si propriete_intellectuelle]]', '## Propriété intellectuelle', 'Sur paiement complet, le Prestataire cède au Client les droits de propriété '
        'intellectuelle sur les livrables créés pour lui et renonce, dans la mesure permise, à l’exercice de ses droits moraux [À VÉRIFIER : formalités '
        'de la Loi sur le droit d’auteur (Canada)].', '[[fin]]',
        '[[si licence_seule]]', '## Licence', 'Le Prestataire conserve ses droits sur les livrables et concède au Client une licence non exclusive, '
        'pour ses besoins internes, pendant la durée de protection.', '[[fin]]',
        '[[si renseignements_personnels]]', '## Renseignements personnels', 'Le Prestataire traite les renseignements personnels confiés par le Client '
        'uniquement pour les Services, conformément à la Loi sur la protection des renseignements personnels dans le secteur privé, et met en place '
        'des mesures de sécurité raisonnables.', '[[fin]]',
        '[[si sous_traitance]]', '## Sous-traitance', 'Le Prestataire peut confier une partie des Services à un tiers, sous sa responsabilité.', '[[fin]]',
        '## Responsabilité', 'Sous réserve des cas où la loi interdit d’exclure ou de limiter la responsabilité (notamment le préjudice corporel ou '
        'moral et la faute intentionnelle ou lourde, Code civil du Québec, article 1474), la responsabilité totale de chaque partie est limitée à '
        '{{plafond}}.',
        '## Confidentialité', 'Chaque partie garde confidentiels les renseignements de l’autre obtenus pour le contrat, pendant sa durée et trois ans '
        'après.'] + list(_QC_LOIS) + ['', 'Signé à {{lieu}}, le {{date_acte}}.'],
       ['Code civil du Québec, art. 1474, 2098 et s., 2125, 2126 — LégisQuébec',
        'Loi sur la protection des renseignements personnels dans le secteur privé — LégisQuébec', 'Loi sur le droit d’auteur (Canada) — Lois du Canada',
        'Charte de la langue française — LégisQuébec'],
       ('prestataire (entreprise)', 'client (entreprise)'), (('propriete_intellectuelle', 'licence_seule'),)),
    _t('qc_lettre_intention', 'CA-QC', 'fr', 'operation', 'lettre-intention', 'Lettre d’intention (Québec)',
       _R('Lettre d’intention de droit québécois : opération envisagée, conditions, exclusivité et confidentialité seules obligatoires.',
          'Letter of intent (Québec law).', 'Absichtserklärung (Recht von Québec).', 'Carta de intenciones (derecho de Quebec).'),
       ('lettre d’intention', 'lettre d’intentions', 'lettre d’entente préliminaire'),
       [('emetteur', 'Émetteur', ''), ('destinataire', 'Destinataire', ''), ('operation', 'Opération envisagée', ''), ('prix', 'Prix indicatif', ''),
        ('conditions', 'Conditions principales (vérification diligente, financement, autorisations)', ''), ('exclusivite', 'Durée de l’exclusivité', '60 jours'),
        ('district', 'District judiciaire', ''), ('lieu', 'Lieu', ''), ('date_acte', 'Date', '')],
       [('exclusivite_clause', 'Exclusivité (obligatoire)', True), ('frais', 'Partage des frais', False)],
       ['# LETTRE D’INTENTION', '', 'De : {{emetteur}}', 'À : {{destinataire}}', 'Date : {{date_acte}}', '',
        '## Opération envisagée', '{{operation}}, pour un prix indicatif de {{prix}}, sous réserve des conditions ci-dessous et de la signature d’une '
        'convention définitive.',
        '## Conditions', '{{conditions}}',
        '## Nature de la lettre', 'Sauf les sections Exclusivité, Confidentialité, Frais et Lois applicables, la présente lettre n’oblige aucune partie '
        'à conclure l’opération. Les parties poursuivent leurs négociations de bonne foi (Code civil du Québec, articles 6, 7 et 1375).',
        '[[si exclusivite_clause]]', '## Exclusivité', 'Pendant {{exclusivite}}, le destinataire ne sollicite ni ne négocie d’opération concurrente. '
        'Cette section lie les parties.', '[[fin]]',
        '## Confidentialité', 'Les renseignements échangés restent confidentiels selon l’entente de confidentialité conclue entre les parties ou, à '
        'défaut, selon la présente section, qui lie les parties.',
        '[[si frais]]', '## Frais', 'Chaque partie assume ses frais, sauf [À COMPLÉTER].', '[[fin]]'] + list(_QC_LOIS) +
       ['', 'Signé à {{lieu}}, le {{date_acte}}.'],
       ['Code civil du Québec, art. 6, 7 et 1375 — LégisQuébec', 'Charte de la langue française — LégisQuébec'], ('acquéreur', 'cédant')),
    _t('qc_suivi_obligations', 'CA-QC', 'fr', CONSEIL, 'suivi-obligations', 'Tableau de suivi des obligations (Québec)',
       _R('Suivi des obligations d’un contrat de droit québécois : échéances, preuves, mise en demeure, garanties, prescription.',
          'Contract obligations tracker (Québec law).', 'Übersicht der Vertragspflichten (Recht von Québec).',
          'Seguimiento de obligaciones (derecho de Quebec).'),
       ('suivi des obligations', 'tableau de suivi des obligations'),
       [('contrat', 'Contrat suivi (titre, date, parties)', ''), ('parties', 'Parties', ''), ('responsable', 'Responsable du suivi', ''),
        ('obligations', 'Obligations (une par ligne : débiteur — obligation — échéance — clause)', ''), ('date_acte', 'Mis à jour le', '')],
       [('renouvellement', 'Durée, renouvellement et résiliation', True), ('suretes', 'Sûretés et garanties', False)],
       ['# TABLEAU DE SUIVI DES OBLIGATIONS', '', 'Contrat : {{contrat}}', 'Parties : {{parties}}', 'Responsable : {{responsable}}',
        'Mis à jour le : {{date_acte}}',
        '## Obligations à exécuter', '{{obligations}}', 'Pour chaque obligation : preuve d’exécution attendue, date de vérification et état (à faire, en '
        'cours, exécutée, contestée).',
        '[[si renouvellement]]', '## Durée, renouvellement et résiliation', 'Échéance, préavis, mode d’avis : [À COMPLÉTER]. Rappel [À COMPLÉTER] jours '
        'avant le dernier jour utile.', '[[fin]]',
        '[[si suretes]]', '## Sûretés et garanties', 'Sûreté ou garantie, bénéficiaire, montant, inscription au registre et date d’échéance : '
        '[À COMPLÉTER]', '[[fin]]',
        '## Prescription', 'Délai de trois ans pour faire valoir un droit personnel (Code civil du Québec, article 2925), sous réserve d’un délai '
        'particulier ; point de départ à vérifier pour chaque obligation.',
        '## Manquements constatés', 'Date, obligation, preuve, mise en demeure envisagée (Code civil du Québec, articles 1594 et suivants) : '
        '[À COMPLÉTER]',
        '## Règle de suivi', 'Aucune mise en demeure ni aucun avis ne part de ce tableau : toute action externe est décidée et envoyée par l’avocat.'],
       ['Code civil du Québec, art. 1594 et s., 2925 — LégisQuébec'], ('parties au contrat suivi',)),
]

# ================================================================================================ ONTARIO (ensemble complet, en anglais)
_ON_LAW = ('## Governing law', 'This agreement is governed by the laws of the Province of Ontario and the federal laws of Canada applicable '
           'therein. The parties attorn to the non-exclusive jurisdiction of the courts of Ontario.')
ON = [
    _t('on_client_questionnaire', 'CA-ON', 'en', CONSEIL, 'questionnaire-mission', 'Client Intake Questionnaire (Ontario)',
       _R('Questionnaire d’ouverture de mandat (Ontario) : client, identification, conflits, objet, délais.',
          'Client intake questionnaire (Ontario): client identification, conflicts, scope, deadlines.', 'Mandatsfragebogen (Recht von Ontario).',
          'Cuestionario de inicio del encargo (derecho de Ontario).'),
       ('client intake questionnaire', 'new matter questionnaire', 'intake questionnaire'),
       [('client', 'Client (name, legal form, corporation number)', ''), ('contact', 'Contact and role', ''),
        ('other_parties', 'Other parties and known opponents', ''), ('scope', 'Scope of the retainer', ''),
        ('jurisdiction', 'Province and area of law (Ontario, federal, other province)', ''), ('forum', 'Court, tribunal or agency', ''),
        ('deadlines', 'Known deadlines', ''), ('documents', 'Documents received', ''), ('date', 'Date', '')],
       [('organization', 'Client is an organization', True), ('dispute', 'Contentious matter', False)],
       ['# Client Intake Questionnaire', '', 'Date: {{date}}',
        '## Client', 'Client: {{client}}', 'Contact and role: {{contact}}',
        '[[si organization]]', 'Directors and officers, signing authority, current corporate profile and individuals with significant control: '
        '[TO BE COMPLETED]', '[[fin]]',
        '## Identification and verification', 'Client identification and verification under the Law Society of Ontario by-laws, where applicable '
        '(to be checked): [TO BE COMPLETED]',
        '## Conflicts of interest', 'Other parties and known opponents: {{other_parties}}', 'Conflict search carried out on [TO BE COMPLETED] by '
        '[TO BE COMPLETED]; result: [TO BE COMPLETED].',
        '## Scope of the retainer', '{{scope}}', 'Client objectives, budget and timetable: [TO BE COMPLETED]',
        '## Applicable law', 'Province and area of law: {{jurisdiction}}. Court, tribunal or agency: {{forum}}.',
        'The applicable law (Ontario, federal or another province) is confirmed before a precedent is chosen.',
        '[[si dispute]]', '## Contentious matter', 'Court file number, stage, next appearance and limitation or procedural deadlines running: '
        '[TO BE COMPLETED]', '[[fin]]',
        '## Deadlines', '{{deadlines}}',
        '## Documents', 'Received: {{documents}}', 'Still to obtain: [TO BE COMPLETED]',
        '## Next steps', 'The retainer agreement is prepared separately.'],
       ['Law Society of Ontario — by-laws and Rules of Professional Conduct (to be checked)', 'Ontario e-Laws — https://www.ontario.ca/laws'],
       ('client', 'firm')),
    _t('on_advice_memo', 'CA-ON', 'en', CONSEIL, 'note-consultation', 'Advice Memorandum with Options (Ontario)',
       _R('Note de consultation (Ontario) : question, réponse courte, analyse, options, recommandation.',
          'Advice memorandum (Ontario): question, short answer, analysis, options and recommendation.',
          'Beratungsvermerk mit Handlungsoptionen (Recht von Ontario).', 'Nota de consulta con opciones (derecho de Ontario).'),
       ('advice memorandum', 'opinion memo', 'options memo'),
       [('to', 'To', ''), ('author', 'From', ''), ('reference', 'File reference', ''), ('subject', 'Re', ''), ('question', 'Issue', ''),
        ('facts', 'Facts and assumptions', ''), ('date', 'Date', '')],
       [('option_c', 'Third option', False), ('urgent', 'Urgent step', False)],
       ['# Advice Memorandum', '', 'Privileged and confidential — solicitor-client communication', 'To: {{to}}', 'From: {{author}}', 'Date: {{date}}',
        'File: {{reference}}', 'Re: {{subject}}',
        '## Issue', '{{question}}',
        '## Short answer', '[TO BE COMPLETED: conclusion in two or three sentences, with the level of confidence]',
        '## Facts and assumptions', '{{facts}}', 'This advice relies on these facts and on the documents provided; new facts may change it.',
        '## Analysis', '[TO BE COMPLETED: Ontario statutes and regulations, applicable federal law and case law, with citations checked against the '
        'official sources at the date of this memorandum]',
        '## Options', 'Option A — [TO BE COMPLETED]: benefits, risks, estimated cost and timing.', 'Option B — [TO BE COMPLETED]: benefits, risks, '
        'estimated cost and timing.',
        '[[si option_c]]', 'Option C — [TO BE COMPLETED]: benefits, risks, estimated cost and timing.', '[[fin]]',
        '## Recommendation', '[TO BE COMPLETED: recommended option and reasons]',
        '[[si urgent]]', '## Urgent step', '[TO BE COMPLETED: limitation or deadline, protective step and last day]', '[[fin]]',
        '## Points to confirm', '[TO BE COMPLETED: missing information and documents]',
        '## Scope', 'This memorandum addresses the laws of Ontario and the federal laws of Canada applicable therein at its date; it expresses no view '
        'on the law of any other province or country.'],
       ['Ontario e-Laws — https://www.ontario.ca/laws', 'Justice Laws (Canada) — https://laws-lois.justice.gc.ca/'], ('client', 'firm')),
    _t('on_nda', 'CA-ON', 'en', 'contrat', 'confidentialite', 'Confidentiality Agreement (Ontario)',
       _R('Accord de confidentialité régi par le droit de l’Ontario, réciproque ou non.', 'Confidentiality agreement governed by Ontario law.',
          'Geheimhaltungsvereinbarung (Recht von Ontario).', 'Acuerdo de confidencialidad (derecho de Ontario).'),
       ('confidentiality agreement', 'non-disclosure agreement', 'nda'),
       [('party_a', 'Party A', ''), ('party_b', 'Party B', ''), ('purpose', 'Permitted purpose', ''), ('term', 'Term of the obligations', 'three years'),
        ('date', 'Date', '')],
       [('mutual', 'Mutual', True), ('personal_information', 'Personal information exchanged', False), ('non_solicit', 'Non-solicitation of employees', False)],
       ['# Confidentiality Agreement', '', 'This agreement is dated {{date}} between {{party_a}} and {{party_b}}.', '',
        '## Purpose', '[[si mutual]]Each party[[sinon]]Party A[[fin]] will disclose confidential information solely for {{purpose}} (the "Purpose").',
        '## Confidential information', 'Confidential information means all information disclosed for the Purpose in any form, except information that is '
        'or becomes public through no fault of the recipient, was already known to it, is received from a third party free to disclose it, or is '
        'independently developed.',
        '## Obligations', 'The recipient shall use confidential information only for the Purpose, protect it with at least reasonable care and '
        'disclose it only to its representatives who need to know it and are bound by equivalent obligations.',
        '[[si personal_information]]', '## Personal information', 'Personal information exchanged shall be handled in accordance with applicable privacy '
        'legislation, including the Personal Information Protection and Electronic Documents Act (Canada) where it applies [TO BE CHECKED].', '[[fin]]',
        '[[si non_solicit]]', '## Non-solicitation', 'During the Purpose and for twelve months after, neither party shall solicit the employees of the '
        'other assigned to the Purpose [TO BE CHECKED: reasonableness of scope and duration].', '[[fin]]',
        '## Term', 'The obligations continue for {{term}} after the last disclosure.',
        '## Return or destruction', 'On request, or at the end of the Purpose, the recipient shall return or destroy the confidential information, '
        'subject to legal retention requirements.',
        '## Remedies', 'Damages may not be an adequate remedy; the disclosing party may seek injunctive relief in addition to any other remedy.',
        '## No licence', 'Nothing in this agreement grants any licence or other right in the confidential information.', _ON_LAW[0], _ON_LAW[1]],
       ['Personal Information Protection and Electronic Documents Act — Justice Laws (Canada)', 'Ontario e-Laws — https://www.ontario.ca/laws'],
       ('disclosing party', 'receiving party')),
    _t('on_services_agreement', 'CA-ON', 'en', 'contrat', 'prestation-b2b', 'Services Agreement (Ontario)',
       _R('Contrat de prestation de services entre entreprises régi par le droit de l’Ontario.', 'Business-to-business services agreement (Ontario).',
          'Dienstleistungsvertrag zwischen Unternehmen (Recht von Ontario).', 'Contrato de servicios entre empresas (derecho de Ontario).'),
       ('services agreement', 'service agreement', 'consulting agreement'),
       [('supplier', 'Supplier', ''), ('customer', 'Customer', ''), ('services', 'Services', ''), ('fees', 'Fees', ''),
        ('payment_terms', 'Payment terms', '30 days from invoice'), ('interest_rate', 'Interest on overdue amounts (annual rate)', ''),
        ('term', 'Term', ''), ('cap', 'Liability cap', ''), ('date', 'Date', '')],
       [('ip_assignment', 'Assignment of rights in deliverables', True), ('licence_only', 'Licence only (no assignment)', False),
        ('personal_information', 'Processing of personal information', False)],
       ['# Services Agreement', '', 'This agreement is dated {{date}} between {{supplier}} (the "Supplier") and {{customer}} (the "Customer").', '',
        '## Services', 'The Supplier shall provide the following services in a professional and workmanlike manner: {{services}}.',
        '## Fees and payment', 'The Customer shall pay {{fees}} plus applicable HST within {{payment_terms}}. Overdue amounts bear interest at '
        '{{interest_rate}} per year [TO BE CHECKED: Interest Act (Canada)].',
        '## Term and termination', 'This agreement continues for {{term}}. Either party may terminate it on thirty days’ written notice if the other '
        'party fails to remedy a material breach within that period.',
        '[[si ip_assignment]]', '## Intellectual property', 'Upon full payment, the Supplier assigns to the Customer all rights in the deliverables created '
        'for the Customer and shall obtain waivers of moral rights from their authors [TO BE CHECKED: Copyright Act (Canada)].', '[[fin]]',
        '[[si licence_only]]', '## Licence', 'The Supplier retains ownership of the deliverables and grants the Customer a non-exclusive licence to use '
        'them for its internal business purposes.', '[[fin]]',
        '[[si personal_information]]', '## Personal information', 'The Supplier shall process personal information received from the Customer only to '
        'perform the services, protect it with appropriate safeguards and comply with applicable privacy legislation.', '[[fin]]',
        '## Limitation of liability', 'Except for liability that cannot be limited at law, each party’s total liability under this agreement shall not '
        'exceed {{cap}}, and neither party is liable for indirect or consequential loss.',
        '## Good faith', 'Each party shall perform its obligations honestly and in good faith.',
        '## Independent contractor', 'The Supplier is an independent contractor; nothing creates an employment, partnership or agency relationship.',
        _ON_LAW[0], _ON_LAW[1]],
       ['Ontario e-Laws — https://www.ontario.ca/laws', 'Interest Act; Copyright Act — Justice Laws (Canada)'],
       ('supplier (business)', 'customer (business)'), (('ip_assignment', 'licence_only'),)),
    _t('on_letter_of_intent', 'CA-ON', 'en', 'operation', 'lettre-intention', 'Letter of Intent (Ontario)',
       _R('Lettre d’intention régie par le droit de l’Ontario : opération envisagée, exclusivité et confidentialité seules obligatoires.',
          'Letter of intent (Ontario): proposed transaction, binding exclusivity and confidentiality only.', 'Absichtserklärung (Recht von Ontario).',
          'Carta de intenciones (derecho de Ontario).'),
       ('letter of intent', 'term sheet', 'heads of agreement'),
       [('buyer', 'Buyer', ''), ('seller', 'Seller', ''), ('transaction', 'Proposed transaction', ''), ('price', 'Indicative price', ''),
        ('conditions', 'Key conditions (due diligence, financing, approvals)', ''), ('exclusivity', 'Exclusivity period', '60 days'), ('date', 'Date', '')],
       [('exclusivity_clause', 'Exclusivity (binding)', True), ('costs', 'Costs', False)],
       ['# Letter of Intent', '', 'Date: {{date}}', 'Buyer: {{buyer}}', 'Seller: {{seller}}', '',
        '## Proposed transaction', '{{transaction}}, for an indicative price of {{price}}, subject to the conditions below and to a definitive agreement.',
        '## Conditions', '{{conditions}}',
        '## Non-binding nature', 'Except for the sections on exclusivity, confidentiality, costs and governing law, this letter does not create any '
        'binding obligation, and neither party is obliged to complete the transaction.',
        '[[si exclusivity_clause]]', '## Exclusivity', 'For {{exclusivity}}, the Seller shall not solicit or negotiate any competing transaction. This '
        'section is binding.', '[[fin]]',
        '## Confidentiality', 'Information exchanged remains confidential under the parties’ confidentiality agreement or, failing one, under this '
        'section, which is binding.',
        '[[si costs]]', '## Costs', 'Each party bears its own costs, except [TO BE COMPLETED].', '[[fin]]', _ON_LAW[0], _ON_LAW[1]],
       ['Ontario e-Laws — https://www.ontario.ca/laws'], ('buyer', 'seller')),
    _t('on_obligations_tracker', 'CA-ON', 'en', CONSEIL, 'suivi-obligations', 'Contract Obligations Tracker (Ontario)',
       _R('Suivi des obligations d’un contrat régi par le droit de l’Ontario : échéances, preuves, résiliation, sûretés, prescription.',
          'Contract obligations tracker (Ontario): deadlines, evidence, termination, security, limitation periods.',
          'Übersicht der Vertragspflichten (Recht von Ontario).', 'Seguimiento de obligaciones (derecho de Ontario).'),
       ('obligations tracker', 'contract tracker'),
       [('contract', 'Contract (title, date, parties)', ''), ('parties', 'Parties', ''), ('owner', 'Responsible person', ''),
        ('obligations', 'Obligations (one per line: obligor — obligation — due date — clause)', ''), ('date', 'Last updated', '')],
       [('renewal', 'Term, renewal and termination', True), ('security', 'Guarantees and security (PPSA registration)', False)],
       ['# Contract Obligations Tracker', '', 'Contract: {{contract}}', 'Parties: {{parties}}', 'Responsible: {{owner}}', 'Last updated: {{date}}',
        '## Obligations', '{{obligations}}', 'For each obligation: expected evidence of performance, date checked and status (open, in progress, '
        'performed, disputed).',
        '[[si renewal]]', '## Term, renewal and termination', 'Expiry date, notice period and method of notice: [TO BE COMPLETED]. Reminder '
        '[TO BE COMPLETED] days before the last day.', '[[fin]]',
        '[[si security]]', '## Guarantees and security', 'Instrument, beneficiary, amount, registration and expiry: [TO BE COMPLETED]', '[[fin]]',
        '## Limitation periods', 'Basic two-year limitation period from the day the claim is discovered and ultimate fifteen-year period (Limitations '
        'Act, 2002 (Ontario), sections 4 and 15), subject to any special period; the start date must be checked for each obligation.',
        '## Breaches noted', 'Date, obligation, evidence and intended demand letter: [TO BE COMPLETED]',
        '## Rule', 'No reminder or notice is sent from this tracker: every external step is decided and sent by the lawyer.'],
       ['Limitations Act, 2002 (Ontario), ss. 4 and 15 — https://www.ontario.ca/laws'], ('contracting parties',)),
]


# ================================================================================================ 5.6.124 : contrat de travail (droit français)
CONTRAT_TRAVAIL = _t(
    'fr_contrat_travail', 'FR', 'fr', 'contrat', 'contrat-travail', 'Contrat de travail',
    _R('Contrat de travail de droit français (CDI, CDD, saisonnier, apprentissage), avenant, lettre ou promesse d’embauche : poste, statut, '
       'durée du travail, rémunération et clauses au choix (non-concurrence, confidentialité, télétravail, IA, mobilité…).',
       'Employment contract (French law): permanent or fixed-term, amendment, offer letter, with optional clauses.',
       'Arbeitsvertrag (französisches Recht): unbefristet oder befristet, Änderung, Einstellungszusage, wählbare Klauseln.',
       'Contrato de trabajo (derecho francés): indefinido o temporal, adenda, carta o promesa de contratación, cláusulas opcionales.'),
    ('contrat de travail', 'cdi', 'cdd', 'contrat à durée indéterminée', 'contrat à durée déterminée', 'avenant au contrat de travail',
     'lettre d’embauche', 'promesse d’embauche', 'contrat saisonnier', 'contrat d’apprentissage', 'embauche', 'salarié'),
    [('employeur', 'Employeur (dénomination, forme, siège, SIREN)', ''), ('representant_employeur', 'Représentant de l’employeur et qualité', ''),
     ('salarie', 'Salarié (nom, adresse, date et lieu de naissance, numéro de sécurité sociale)', ''),
     ('nature_contrat', 'Nature du document', 'Contrat à durée indéterminée'), ('poste', 'Intitulé du poste', ''),
     ('fonctions', 'Fonctions et missions (fiche de poste)', ''), ('statut', 'Statut', 'Employé'),
     ('classification', 'Classification (niveau, coefficient, position)', ''), ('convention_collective', 'Convention collective applicable (intitulé et IDCC)', ''),
     ('date_debut', 'Date d’entrée en fonctions', ''), ('lieu_travail', 'Lieu de travail', ''), ('temps_travail', 'Temps de travail', 'Temps plein'),
     ('duree_hebdomadaire', 'Durée du travail', '35 heures par semaine'), ('remuneration', 'Rémunération brute', ''),
     ('periode_essai', 'Durée de la période d’essai', ''), ('niveau_confidentialite', 'Confidentialité', 'Simple'),
     ('lieu', 'Lieu de signature', ''), ('date_acte', 'Date', '')],
    [('avenant', 'Il s’agit d’un avenant à un contrat existant', False), ('promesse_embauche', 'Il s’agit d’une promesse d’embauche (avant le contrat)', False),
     ('duree_determinee', 'Contrat à durée déterminée (CDD, saisonnier)', False), ('apprentissage', 'Contrat d’apprentissage', False),
     ('temps_partiel', 'Temps partiel', False), ('forfait_jours', 'Forfait annuel en jours (cadre autonome)', False),
     ('periode_essai_prevue', 'Période d’essai', True), ('primes', 'Primes et part variable', False),
     ('mutuelle', 'Complémentaire santé et prévoyance', True), ('materiel', 'Matériel professionnel confié', False),
     ('teletravail', 'Télétravail', False), ('usage_ia', 'Usage des outils d’intelligence artificielle', False),
     ('donnees_personnelles', 'Données personnelles du salarié (RGPD)', True), ('confidentialite', 'Confidentialité', True),
     ('secret_professionnel', 'Secret professionnel renforcé (cabinet d’avocats, santé, banque…)', False),
     ('non_concurrence', 'Non-concurrence', False), ('non_sollicitation', 'Non-sollicitation de la clientèle et du personnel', False),
     ('propriete_intellectuelle', 'Inventions et œuvres du salarié', False), ('mobilite', 'Mobilité géographique', False),
     ('deplacements', 'Déplacements professionnels', False)],
    ['# {{nature_contrat}}', '',
     '[[si promesse_embauche]]',
     'Promesse unilatérale de contrat de travail : par la présente, {{employeur}} s’engage envers {{salarie}} à conclure le contrat décrit '
     'ci-dessous. Seule la levée de l’option par le bénéficiaire forme le contrat ; la rétractation de l’employeur pendant le délai d’option '
     'n’empêche pas la formation du contrat (Cass. soc., 21 septembre 2017, n° 16-20.103). Délai pour accepter : [À COMPLÉTER].',
     '[[fin]]',
     '# ENTRE :', '{{employeur}}, représenté par {{representant_employeur}}, ci-après « l’Employeur »,', '# ET :', '{{salarie}}, ci-après « le Salarié ».', '',
     '[[si avenant]]',
     '## Objet de l’avenant', 'Le présent avenant modifie le contrat de travail conclu le [À COMPLÉTER : date du contrat initial] sur les points '
     'suivants : [À COMPLÉTER]. Les autres stipulations du contrat restent inchangées. La modification d’un élément du contrat requiert l’accord '
     'exprès du Salarié.',
     '[[fin]]',
     '## Engagement', 'Le Salarié est engagé à compter du {{date_debut}}, sous réserve de la déclaration préalable à l’embauche (Code du travail, '
     'art. L. 1221-10). [[si duree_determinee]]Le contrat est conclu pour une durée déterminée, pour le motif suivant : [À COMPLÉTER : motif précis '
     'et justifié — art. L. 1242-2] ; terme : [À COMPLÉTER : date ou durée minimale] (mentions obligatoires : art. L. 1242-12).[[sinon]]Le contrat est '
     'conclu pour une durée indéterminée.[[fin]]',
     '[[si apprentissage]]', '## Apprentissage', 'Le contrat d’apprentissage (Code du travail, art. L. 6221-1 et suivants) précise le diplôme '
     'préparé, le centre de formation et le maître d’apprentissage : [À COMPLÉTER]. [À VÉRIFIER : formulaire en vigueur, transmission à l’opérateur '
     'de compétences et rémunération minimale selon l’âge et l’année].', '[[fin]]',
     '## Convention collective', 'Le contrat est régi par la convention collective {{convention_collective}} [À VÉRIFIER : convention applicable '
     'selon l’activité principale de l’entreprise].',
     '## Poste et fonctions', 'Le Salarié occupe le poste de {{poste}}, statut {{statut}}, classification {{classification}}. Ses fonctions '
     'sont les suivantes : {{fonctions}}. Cette description n’est pas limitative des tâches relevant de sa qualification.',
     '## Lieu de travail', 'Le Salarié exerce ses fonctions à {{lieu_travail}}.',
     '[[si mobilite]]', 'Le Salarié accepte d’être affecté dans la zone suivante : [À COMPLÉTER : zone géographique définie avec précision], '
     'après un délai de prévenance de [À COMPLÉTER]. La zone ne peut être étendue unilatéralement (Cass. soc., 7 juin 2006, n° 04-45.846).', '[[fin]]',
     '[[si deplacements]]', 'Les fonctions impliquent des déplacements professionnels [À COMPLÉTER : fréquence et zone] ; les frais engagés '
     'sont remboursés sur justificatifs.', '[[fin]]',
     '[[si periode_essai_prevue]]', '## Période d’essai', 'Le contrat ne devient définitif qu’à l’issue d’une période d’essai de {{periode_essai}} '
     '[[si duree_determinee]](art. L. 1242-10)[[sinon]](durées maximales : art. L. 1221-19 ; renouvellement seulement si un accord de branche '
     'étendu le prévoit et s’il est stipulé ici : art. L. 1221-21)[[fin]]. Chaque partie peut y mettre fin en respectant le délai de '
     'prévenance légal.', '[[fin]]',
     '## Durée du travail', '{{temps_travail}} : {{duree_hebdomadaire}}.',
     '[[si temps_partiel]]', 'Répartition de la durée du travail entre les jours de la semaine ou les semaines du mois : [À COMPLÉTER] ; '
     'cas et nature des modifications possibles et délai de prévenance ; limites des heures complémentaires (mentions : art. L. 3123-6). '
     '[À VÉRIFIER : durée minimale de 24 heures par semaine ou dérogation (art. L. 3123-27 et suivants)].', '[[fin]]',
     '[[si forfait_jours]]', 'Le Salarié, cadre autonome, relève d’un forfait annuel de [À COMPLÉTER] jours, en application de l’accord collectif '
     '[À COMPLÉTER] (art. L. 3121-58 et suivants). L’Employeur s’assure que la charge de travail reste raisonnable et organise un entretien '
     'annuel sur la charge, l’organisation du travail et l’articulation avec la vie personnelle.', '[[fin]]',
     '## Rémunération', 'Le Salarié perçoit une rémunération brute de {{remuneration}} [À VÉRIFIER : minimum conventionnel et SMIC].',
     '[[si primes]]', 'S’y ajoute une part variable ou des primes selon les règles suivantes : [À COMPLÉTER : objectifs, calcul, période, '
     'versement en cas de départ]. Les objectifs sont fixés chaque année et portés à la connaissance du Salarié.', '[[fin]]',
     '[[si mutuelle]]', '## Protection sociale', 'Le Salarié bénéficie de la complémentaire santé collective et de la prévoyance de l’entreprise '
     '(Code de la sécurité sociale, art. L. 911-7) : [À COMPLÉTER : organismes et régimes].', '[[fin]]',
     '[[si materiel]]', '## Matériel professionnel', 'L’Employeur confie au Salarié le matériel suivant : [À COMPLÉTER]. Il reste la propriété de '
     'l’Employeur, sert à l’usage professionnel et est restitué à la fin du contrat.', '[[fin]]',
     '[[si teletravail]]', '## Télétravail', 'Le Salarié peut exercer en télétravail selon les modalités suivantes : [À COMPLÉTER : jours, plages '
     'de joignabilité, équipement], dans le cadre de l’accord collectif ou de la charte applicable (art. L. 1222-9 et suivants).', '[[fin]]',
     '[[si usage_ia]]', '## Outils d’intelligence artificielle', 'Le Salarié n’utilise que les outils d’intelligence artificielle autorisés par '
     'l’Employeur, selon la charte en vigueur ; il n’y saisit aucune information confidentielle ni donnée personnelle hors des usages autorisés et '
     'vérifie tout contenu produit avant usage. [À VÉRIFIER : charte informatique, règlement intérieur et règlement (UE) 2024/1689 sur l’IA].', '[[fin]]',
     '[[si donnees_personnelles]]', '## Données personnelles', 'L’Employeur traite les données du Salarié pour la gestion du personnel, conformément '
     'au règlement (UE) 2016/679 ; le Salarié reçoit l’information prévue à son article 13 et peut exercer ses droits auprès de [À COMPLÉTER].', '[[fin]]',
     '[[si confidentialite]]', '## Confidentialité', 'Le Salarié garde confidentielles, pendant et après le contrat, les informations dont il a '
     'connaissance dans ses fonctions (niveau : {{niveau_confidentialite}}).', '[[fin]]',
     '[[si secret_professionnel]]', 'Le Salarié est tenu au secret professionnel attaché à l’activité de l’Employeur [À COMPLÉTER : par exemple, '
     'pour un cabinet d’avocats, loi n° 71-1130 du 31 décembre 1971, art. 66-5] ; tout manquement peut justifier une sanction et engager sa '
     'responsabilité.', '[[fin]]',
     '[[si propriete_intellectuelle]]', '## Inventions et œuvres', 'Les inventions du Salarié suivent le régime du Code de la propriété '
     'intellectuelle (art. L. 611-7) ; la cession des droits sur les œuvres créées dans les fonctions est stipulée comme suit : [À COMPLÉTER] '
     '[À VÉRIFIER : exigences de forme de la cession de droits d’auteur].', '[[fin]]',
     '[[si non_sollicitation]]', '## Non-sollicitation', 'Pendant [À COMPLÉTER] après la fin du contrat, le Salarié s’abstient de solliciter '
     'la clientèle et le personnel de l’Employeur [À VÉRIFIER : une clause qui empêche en fait de travailler s’analyse en non-concurrence].', '[[fin]]',
     '[[si non_concurrence]]', '## Non-concurrence', 'Après la fin du contrat, le Salarié s’interdit toute activité concurrente pendant '
     '[À COMPLÉTER : durée], dans [À COMPLÉTER : zone], pour [À COMPLÉTER : activités]. En contrepartie, il perçoit une indemnité de '
     '[À COMPLÉTER]. La clause doit être indispensable à la protection des intérêts légitimes de l’Employeur, limitée dans le temps et l’espace, '
     'tenir compte des spécificités de l’emploi et comporter une contrepartie financière (Cass. soc., 10 juillet 2002, n° 00-45.135). '
     'L’Employeur peut y renoncer dans le délai de [À COMPLÉTER].', '[[fin]]',
     '## Fin du contrat', '[[si duree_determinee]]Le contrat prend fin à son terme ; sa rupture anticipée n’est possible que dans les cas prévus par '
     'la loi.[[sinon]]Chaque partie peut rompre le contrat dans les conditions légales et conventionnelles, préavis compris.[[fin]]',
     '', 'Fait à {{lieu}}, le {{date_acte}}, en deux exemplaires.', '', 'L’Employeur', '', 'Le Salarié (mention manuscrite « lu et approuvé »)'],
    ['Code du travail, art. L. 1221-10, L. 1221-19, L. 1221-21, L. 1242-2, L. 1242-10, L. 1242-12, L. 1222-9, L. 3121-58, L. 3123-6, L. 3123-27, '
     'L. 6221-1 — Légifrance', 'Code de la sécurité sociale, art. L. 911-7 — Légifrance', 'Règlement (UE) 2016/679, art. 13 — EUR-Lex',
     'Cass. soc., 10 juillet 2002, n° 00-45.135 (non-concurrence)', 'Cass. soc., 21 septembre 2017, n° 16-20.103 (promesse d’embauche)',
     'Cass. soc., 7 juin 2006, n° 04-45.846 (mobilité)'],
    ('employeur', 'salarié'))

TEMPLATES = FR + DE + ES + UK + QC + ON


# ================================================================================================ 5.6.111 (lot K, F06) : familles Conseil manquantes, droit français
# Trames de travail À L'ÉTAT DE BROUILLON (``nouveau56108`` : jamais proposées automatiquement), rédigées pour le droit français à partir des
# questionnaires proposés pour la 5.6.111, relus et ramenés au format de la bibliothèque. Les références citées sont des sources de CONTRÔLE, à
# vérifier à la date de l'acte ; elles ne valent pas validation. Liste distincte de ``TEMPLATES`` (ensemble 5.6.108 inchangé).
_FIN = ['', 'Fait à {{ville}}, le {{date_acte}}, en deux exemplaires.']
FR56111 = [
    _t('fr_note_analyse_contrat', 'FR', 'fr', CONSEIL, 'analyse-contrat', 'Note d’analyse et de négociation d’un contrat',
       _R('Contrat reçu, partie assistée, objectifs, points critiques avec propositions et positions de repli, clauses à ajouter, stratégie.',
          'Contract review and negotiation memo (French law).', 'Vermerk zur Vertragsprüfung und Verhandlung (französisches Recht).',
          'Nota de análisis y negociación de un contrato (derecho francés).'),
       ('analyse de contrat', 'note d’analyse de contrat', 'revue de contrat', 'points de négociation'),
       [('destinataire', 'Destinataire', ''), ('auteur', 'Auteur', ''), ('reference', 'Référence du dossier', ''),
        ('contrat_analyse', 'Contrat analysé (intitulé, version reçue, date, émetteur)', ''), ('partie_assistee', 'Partie assistée par le cabinet', ''),
        ('contrepartie', 'Cocontractant', ''), ('objectifs', 'Objectifs et limites fixés par le client', ''), ('date_acte', 'Date', '')],
       [('tableau_modifications', 'Tableau des modifications proposées joint', True), ('urgence', 'Date limite de négociation', False)],
       ['# NOTE D’ANALYSE ET DE NÉGOCIATION', '', 'Confidentiel — correspondance entre l’avocat et son client', 'Destinataire : {{destinataire}}',
        'Auteur : {{auteur}}', 'Date : {{date_acte}}', 'Référence : {{reference}}',
        '## Contrat analysé', '{{contrat_analyse}}', 'L’analyse porte sur cette version ; une nouvelle version appelle une nouvelle lecture.',
        '## Partie assistée et objectifs', 'Partie assistée : {{partie_assistee}}. Cocontractant : {{contrepartie}}.', 'Objectifs et limites : {{objectifs}}',
        '## Synthèse', '[À COMPLÉTER : appréciation d’ensemble en quelques phrases et points bloquants]',
        '## Points critiques', '[À COMPLÉTER : pour chaque clause — référence, risque pour le client, proposition de rédaction, position de repli]',
        '## Clauses absentes ou à ajouter', '[À COMPLÉTER : stipulations utiles au client qui manquent au projet]',
        '## Règles impératives à vérifier', '[À COMPLÉTER : dispositions d’ordre public susceptibles d’écarter une clause, vérifiées sur Légifrance à la '
        'date de la note]',
        '[[si urgence]]', '## Date limite', '[À COMPLÉTER : date imposée par le cocontractant ou le calendrier de l’opération]', '[[fin]]',
        '## Stratégie de négociation', '[À COMPLÉTER : ordre de présentation des demandes, concessions possibles, points non négociables]',
        '[[si tableau_modifications]]', '## Tableau des modifications', 'Le tableau joint reprend, clause par clause, la rédaction reçue, la rédaction '
        'proposée et sa justification.', '[[fin]]',
        '## Points à confirmer', '[À COMPLÉTER : informations attendues du client]',
        '## Portée', 'La note est établie au regard du droit français en vigueur à sa date et des seuls documents communiqués.'],
       ['Légifrance — textes cités, vérifiés à la date de la note'], ('client', 'cabinet')),
    _t('fr_cgv_consommateurs', 'FR', 'fr', 'contrat', 'cgv-b2c', 'Conditions générales de vente aux consommateurs',
       _R('CGV destinées aux consommateurs : information, commande, prix, livraison, rétractation, garanties légales, médiation.',
          'Consumer terms and conditions of sale (French law).', 'Allgemeine Verkaufsbedingungen für Verbraucher (französisches Recht).',
          'Condiciones generales de venta a consumidores (derecho francés).'),
       ('conditions générales de vente aux consommateurs', 'cgv consommateurs', 'cgv grand public'),
       [('vendeur', 'Vendeur (dénomination, forme, capital, siège, RCS, coordonnées)', ''), ('produits', 'Produits ou services vendus', ''),
        ('modes_paiement', 'Moyens de paiement acceptés', ''), ('delai_livraison', 'Délai de livraison annoncé', ''),
        ('service_client', 'Service client (adresse, courriel, téléphone)', ''), ('mediateur', 'Médiateur de la consommation (nom, site internet)', ''),
        ('site_retractation', 'Adresse de la fonctionnalité de rétractation en ligne', ''), ('adresse_retour', 'Adresse de retour des biens', '')],
       [('distance', 'Vente à distance ou hors établissement (droit de rétractation)', True), ('garantie_commerciale', 'Garantie commerciale', False),
        ('reserve_propriete', 'Réserve de propriété', False),
        ('en_ligne', 'Contrat conclu au moyen d’une interface en ligne (fonctionnalité de rétractation, depuis le 19 juin 2026)', True),
        ('biens', 'Vente de biens (encadré des garanties légales)', True), ('services', 'Prestations de services', False)],
       ['# CONDITIONS GÉNÉRALES DE VENTE', '{{vendeur}}',
        '## Champ d’application', 'Les présentes conditions s’appliquent aux ventes de {{produits}} conclues avec des consommateurs et des '
        'non-professionnels. Elles sont communiquées avant la commande et acceptées lors de celle-ci.',
        '## Information précontractuelle', 'Avant la commande, l’acheteur reçoit les informations prévues aux articles L. 111-1 et suivants du Code de '
        'la consommation (caractéristiques essentielles, prix, délai de livraison, garanties, coordonnées du vendeur) et, pour un contrat à distance '
        'ou hors établissement, celles de l’article L. 221-5 (droit de rétractation et formulaire type, médiateur, garanties légales) '
        '[À VÉRIFIER : texte en vigueur à la date des CGV].',
        '## Prix', 'Les prix sont indiqués en euros toutes taxes comprises ; les frais de livraison sont précisés avant la validation de la commande.',
        '## Commande', 'La commande est définitive après récapitulatif, possibilité de corriger les erreurs et confirmation par l’acheteur ; le vendeur '
        'en accuse réception sans délai [À VÉRIFIER : commande par voie électronique, articles 1127-1 et 1127-2 du Code civil].',
        '## Paiement', 'Moyens de paiement acceptés : {{modes_paiement}}.',
        '[[si reserve_propriete]]', '## Réserve de propriété', 'Le vendeur reste propriétaire des biens jusqu’au paiement complet du prix.', '[[fin]]',
        '## Livraison', 'Les biens sont livrés dans un délai de {{delai_livraison}}. À défaut d’indication, la livraison intervient au plus tard trente '
        'jours après la conclusion du contrat (article L. 216-1 du Code de la consommation) [À VÉRIFIER : texte en vigueur à la date des CGV]. Le '
        'risque de perte ou d’endommagement est transféré à l’acheteur lorsqu’il prend physiquement possession des biens (article L. 216-4).',
        '[[si distance]]', '## Droit de rétractation',
        'L’acheteur a le droit de se rétracter du contrat sans donner de motif dans un délai de quatorze jours (article L. 221-18 du Code de la '
        'consommation).',
        '[[si biens]]Pour une vente de biens, le délai expire quatorze jours après le jour où l’acheteur, ou un tiers autre que le transporteur et '
        'désigné par lui, prend physiquement possession du bien ; en cas de livraison séparée de plusieurs biens d’une même commande, du dernier '
        'bien.[[fin]][[si services]] Pour une prestation de services, le délai expire quatorze jours après le jour de la conclusion du contrat.[[fin]]',
        'Pour exercer ce droit, l’acheteur notifie sa décision au vendeur ({{service_client}}) au moyen d’une déclaration dénuée d’ambiguïté (par '
        'exemple, lettre envoyée par la poste ou courrier électronique). Il peut utiliser le modèle de formulaire de rétractation figurant en annexe, '
        'mais ce n’est pas obligatoire (article L. 221-21). Il suffit que la communication soit transmise avant l’expiration du délai.',
        '[[si en_ligne]]L’acheteur peut également exercer son droit de rétractation en ligne sur {{site_retractation}}. S’il utilise cette '
        'fonctionnalité, le vendeur lui envoie, dans les meilleurs délais, un accusé de réception de la rétractation sur un support durable (par '
        'exemple, par courriel), y compris son contenu ainsi que la date et l’heure de sa soumission (article L. 221-21).[[fin]]',
        'En cas de rétractation, le vendeur rembourse tous les paiements reçus, y compris les frais de livraison (à l’exception des frais '
        'supplémentaires découlant du choix d’un mode de livraison plus coûteux que la livraison standard), sans retard excessif et au plus tard '
        'quatorze jours à compter du jour où il est informé de la décision de rétractation, par le même moyen de paiement sauf accord exprès de '
        'l’acheteur, sans frais pour lui (article L. 221-24).',
        '[[si biens]]Le vendeur peut différer le remboursement jusqu’à réception du bien ou jusqu’à la preuve de son expédition, la date retenue '
        'étant celle du premier de ces faits. L’acheteur renvoie le bien à {{adresse_retour}} sans retard excessif et au plus tard quatorze jours '
        'après avoir communiqué sa décision [À COMPLÉTER : frais directs de renvoi à la charge de l’acheteur ou du vendeur]. Sa responsabilité n’est '
        'engagée qu’à l’égard de la dépréciation du bien résultant de manipulations autres que celles nécessaires pour établir sa nature, ses '
        'caractéristiques et son bon fonctionnement.[[fin]]',
        '[[si services]]Si l’acheteur a demandé que la prestation commence pendant le délai de rétractation, il paie un montant proportionnel à ce '
        'qui lui a été fourni jusqu’à la communication de sa rétractation.[[fin]]',
        'Le droit de rétractation ne peut être exercé dans les cas prévus à l’article L. 221-28 du Code de la consommation [À COMPLÉTER : cas '
        'applicables aux produits ou services vendus, par exemple biens confectionnés selon les spécifications de l’acheteur ou nettement '
        'personnalisés].', '[[fin]]',
        '## Garanties légales',
        '[[si biens]]'] + _officiel('C. consom., annexe à l’art. D. 211-2 (A)', '[À INSÉRER : encadré du modèle annexé à l’article D. 211-2 du Code de la '
                                    'consommation, à reprendre mot pour mot]') + ['[[fin]]',
        '[[si services]]Le prestataire répond de la bonne exécution des services dans les conditions du droit commun des contrats [À VÉRIFIER : '
        'garanties propres aux contenus et services numériques, articles L. 224-25-1 et suivants, et encadrés annexés aux articles D. 211-3 ou '
        'D. 211-4].[[fin]]',
        '[[si garantie_commerciale]]', '## Garantie commerciale', 'Une garantie commerciale est consentie : [À COMPLÉTER : contenu, durée, étendue, '
        'conditions de mise en œuvre]. Elle s’ajoute aux garanties légales.', '[[fin]]',
        '## Service client et réclamations', 'Réclamations : {{service_client}}.',
        '## Médiation', 'En cas de litige, l’acheteur peut recourir gratuitement au médiateur de la consommation : {{mediateur}} (articles L. 612-1 et '
        'L. 616-1 du Code de la consommation).',
        '## Données personnelles', 'Les données sont traitées selon la politique de confidentialité du vendeur, conformément au règlement (UE) '
        '2016/679.',
        '## Droit applicable — Litiges', 'Les présentes conditions sont soumises au droit français, sans priver l’acheteur de la protection des '
        'dispositions impératives du pays de sa résidence habituelle lorsque celles-ci s’appliquent (règlement (CE) n° 593/2008, article 6). '
        'L’acheteur peut saisir, à son choix, l’une des juridictions territorialement compétentes ou celle du lieu où il demeurait lors de la '
        'conclusion du contrat (article R. 631-3 du Code de la consommation).',
        '[[si distance]]', '# ANNEXE — MODÈLE DE FORMULAIRE DE RÉTRACTATION'] + _officiel('C. consom., annexe à l’art. R. 221-1', '[À INSÉRER : modèle de '
        'formulaire de rétractation annexé à l’article R. 221-1 du Code de la consommation, à reprendre mot pour mot]')[1:] + ['[[fin]]'],
       ['Code de la consommation, art. L. 111-1, L. 216-1, L. 216-4, L. 217-3 et s., L. 221-18, L. 221-28, L. 612-1, L. 616-1, R. 631-3 — Légifrance',
        'Code civil, art. 1127-1, 1127-2, 1641 et s. — Légifrance', 'Règlement (CE) n° 593/2008 (Rome I), art. 6 — EUR-Lex'],
       ('vendeur professionnel', 'consommateurs et non-professionnels')),
    _t('fr_cgu_service', 'FR', 'fr', 'contrat', 'cgu', 'Conditions générales d’utilisation d’un service en ligne',
       _R('CGU d’un site ou d’un service en ligne : accès, compte, obligations, contenus publiés, propriété intellectuelle, responsabilité.',
          'Terms of use of an online service (French law).', 'Nutzungsbedingungen eines Online-Dienstes (französisches Recht).',
          'Condiciones generales de uso de un servicio en línea (derecho francés).'),
       ('conditions générales d’utilisation', 'cgu du site', 'cgu du service'),
       [('editeur', 'Éditeur (dénomination, forme, siège, RCS, directeur de la publication)', ''), ('service', 'Service et adresse du site', ''),
        ('hebergeur', 'Hébergeur (nom, adresse, téléphone)', ''), ('contact', 'Contact des utilisateurs', '')],
       [('compte', 'Accès par compte personnel', True), ('payant', 'Service payant', False), ('contenus', 'Contenus publiés par les utilisateurs', False),
        ('consommateurs', 'Service ouvert aux consommateurs', True)],
       ['# CONDITIONS GÉNÉRALES D’UTILISATION', '{{service}}',
        '## Éditeur et hébergeur', 'Éditeur : {{editeur}}. Hébergeur : {{hebergeur}} [À VÉRIFIER : mentions de l’article 6 de la loi n° 2004-575 du '
        '21 juin 2004].',
        '## Objet et acceptation', 'Les présentes conditions régissent l’accès et l’utilisation du service. Leur acceptation est un préalable à '
        'l’utilisation.',
        '[[si compte]]', '## Compte', 'L’utilisateur fournit des informations exactes, garde ses identifiants confidentiels et signale sans délai tout '
        'usage non autorisé de son compte.', '[[fin]]',
        '[[si payant]]', '## Prix', 'Les fonctions payantes sont soumises aux conditions générales de vente, qui prévalent sur ce point.', '[[fin]]',
        '## Obligations de l’utilisateur', 'L’utilisateur respecte la loi et les droits des tiers et n’entrave pas le fonctionnement du service.',
        '[[si contenus]]', '## Contenus publiés', 'L’utilisateur reste responsable des contenus qu’il publie. L’éditeur retire promptement un contenu '
        'manifestement illicite qui lui est notifié [À VÉRIFIER : régime applicable à l’hébergeur et procédure de notification à la date des CGU].',
        '[[fin]]',
        '## Propriété intellectuelle', 'Le service et ses éléments restent la propriété de l’éditeur ou de ses concédants ; aucune cession n’est '
        'consentie à l’utilisateur.',
        '## Données personnelles', 'Les données sont traitées selon la politique de confidentialité de l’éditeur, conformément au règlement (UE) '
        '2016/679.',
        '## Responsabilité', '[[si consommateurs]]La responsabilité de l’éditeur envers un consommateur ne peut être exclue ni limitée au-delà de ce '
        'que permet la loi (article R. 212-1 du Code de la consommation).[[sinon]]La responsabilité de l’éditeur est limitée aux dommages directs, '
        'sauf faute lourde ou dolosive.[[fin]]',
        '## Modification et fin', 'L’éditeur informe les utilisateurs de toute modification avant son entrée en vigueur. L’utilisateur peut cesser '
        'd’utiliser le service et clôturer son compte à tout moment ; contact : {{contact}}.',
        '## Droit applicable', 'Les présentes conditions sont soumises au droit français [À VÉRIFIER : dispositions impératives protectrices des '
        'consommateurs résidant à l’étranger].'],
       ['Loi n° 2004-575 du 21 juin 2004, art. 6 — Légifrance', 'Code de la consommation, art. R. 212-1 — Légifrance',
        'Règlement (UE) 2016/679 — EUR-Lex'], ('éditeur du service', 'utilisateurs')),
    _t('fr_cga_achat', 'FR', 'fr', 'contrat', 'cga', 'Conditions générales d’achat',
       _R('CGA d’un acheteur professionnel : commande, prix, délai de paiement plafonné, livraison, réception, garanties.',
          'General terms of purchase (French law).', 'Allgemeine Einkaufsbedingungen (französisches Recht).',
          'Condiciones generales de compra (derecho francés).'),
       ('conditions générales d’achat', 'cga'),
       [('acheteur', 'Acheteur (dénomination, forme, siège, RCS)', ''), ('achats', 'Biens ou prestations achetés', ''),
        ('delai_paiement', 'Délai de paiement', ''), ('lieu_livraison', 'Lieu de livraison', ''), ('tribunal', 'Ville du tribunal', '')],
       [('penalites_livraison', 'Pénalités de retard de livraison', False), ('garantie_contractuelle', 'Garantie contractuelle', True),
        ('confidentialite', 'Confidentialité', False)],
       ['# CONDITIONS GÉNÉRALES D’ACHAT', '{{acheteur}}',
        '## Champ d’application', 'Les présentes conditions s’appliquent aux achats de {{achats}} auprès de fournisseurs professionnels, dans le cadre '
        'de la négociation commerciale ; les conditions générales de vente du fournisseur en constituent le socle (article L. 441-1 du Code de '
        'commerce). Les clauses incompatibles des conditions générales des parties sont sans effet (article 1119 du Code civil).',
        '## Commande', 'Toute commande fait l’objet d’un bon de commande écrit ; elle est ferme à réception de son acceptation par le fournisseur.',
        '## Prix', 'Les prix sont fermes et non révisables, sauf stipulation écrite contraire.',
        '## Paiement', 'Les factures sont payables dans un délai de {{delai_paiement}}, dans les limites de l’article L. 441-10 du Code de commerce.',
        '## Livraison et réception', 'Les biens sont livrés à {{lieu_livraison}}. La réception est prononcée après contrôle ; les réserves sont notifiées '
        'au fournisseur [À COMPLÉTER : délai de contrôle].',
        '[[si penalites_livraison]]', '## Retard de livraison', 'Tout retard donne lieu à des pénalités de [À COMPLÉTER] par jour de retard, dans la '
        'limite de [À COMPLÉTER] [À VÉRIFIER : article L. 442-1 du Code de commerce, pénalités disproportionnées].', '[[fin]]',
        '[[si garantie_contractuelle]]', '## Garantie', 'Le fournisseur garantit la conformité des biens à la commande pendant [À COMPLÉTER] mois, '
        'sans préjudice des garanties légales.', '[[fin]]',
        '[[si confidentialite]]', '## Confidentialité', 'Le fournisseur garde confidentielles les informations reçues pour la commande.', '[[fin]]',
        '## Droit applicable — Litiges', 'Les présentes conditions sont soumises au droit français ; tout litige entre professionnels relève des '
        'juridictions de {{tribunal}}.'],
       ['Code de commerce, art. L. 441-1, L. 441-10, L. 442-1 — Légifrance', 'Code civil, art. 1119 — Légifrance'],
       ('acheteur professionnel', 'fournisseurs professionnels')),
    _t('fr_agence_commerciale', 'FR', 'fr', 'contrat', 'agence-commerciale', 'Contrat d’agent commercial',
       _R('Mandat d’agent commercial : produits, territoire, commission, obligations réciproques, préavis, indemnité de fin de contrat.',
          'Commercial agency agreement (French law).', 'Handelsvertretervertrag (französisches Recht).', 'Contrato de agencia comercial (derecho francés).'),
       ('contrat d’agent commercial', 'contrat d’agence commerciale', 'agent commercial'),
       [('mandant', 'Mandant (dénomination, forme, siège, RCS)', ''), ('agent', 'Agent commercial (nom ou dénomination, immatriculation)', ''),
        ('produits', 'Produits ou services à négocier', ''), ('territoire', 'Territoire ou clientèle', ''), ('commission', 'Commission (taux, assiette, '
        'exigibilité)', ''), ('duree', 'Durée', ''), ('tribunal', 'Ville du tribunal', ''), ('ville', 'Lieu', ''), ('date_acte', 'Date', '')],
       [('exclusivite', 'Exclusivité sur le territoire', False), ('non_concurrence', 'Non-concurrence après la fin du contrat', False)],
       ['# CONTRAT D’AGENT COMMERCIAL', '', '# ENTRE :', '{{mandant}}, ci-après le « Mandant »,', '# ET :', '{{agent}}, ci-après l’« Agent »,', '',
        '## Objet', 'Le Mandant confie à l’Agent, qui l’accepte, le mandat de négocier et, le cas échéant, de conclure en son nom et pour son compte '
        'des contrats portant sur {{produits}} (article L. 134-1 du Code de commerce).',
        '## Statut', 'L’Agent exerce en professionnel indépendant ; il justifie de son immatriculation au registre spécial des agents commerciaux '
        '[À VÉRIFIER : article R. 134-6 du Code de commerce].',
        '## Territoire', 'Le mandat s’exerce sur : {{territoire}}.',
        '[[si exclusivite]]', 'Le Mandant s’interdit de désigner un autre agent sur ce territoire.', '[[fin]]',
        '## Obligations des parties', 'Les rapports entre les parties sont régis par une obligation de loyauté et un devoir réciproque d’information '
        '(article L. 134-4 du Code de commerce).',
        '## Commission', 'L’Agent perçoit une commission : {{commission}} (articles L. 134-5 et suivants du Code de commerce). Le Mandant remet un '
        'relevé des commissions dues [À VÉRIFIER : article R. 134-3].',
        '## Durée et préavis', 'Le contrat est conclu pour {{duree}}. Un contrat à durée indéterminée peut être résilié moyennant un préavis d’un mois '
        'pour la première année, de deux mois pour la deuxième et de trois mois à partir de la troisième année (article L. 134-11 du Code de '
        'commerce).',
        '## Fin du contrat', 'En cas de cessation de ses relations avec le Mandant, l’Agent a droit à une indemnité compensatrice, sauf dans les cas '
        'prévus à l’article L. 134-13 (article L. 134-12 du Code de commerce).',
        '[[si non_concurrence]]', '## Non-concurrence', 'Après la fin du contrat, l’Agent s’interdit, pendant [À COMPLÉTER : deux ans au plus], de '
        'représenter des produits concurrents sur le territoire et la clientèle confiés (article L. 134-14 du Code de commerce).', '[[fin]]',
        '## Droit applicable — Litiges', 'Le contrat est régi par le droit français ; tout litige relève des juridictions de {{tribunal}} [À VÉRIFIER : '
        'dispositions impératives de l’article L. 134-16 du Code de commerce].'] + _FIN,
       ['Code de commerce, art. L. 134-1 à L. 134-16, R. 134-3, R. 134-6 — Légifrance'], ('mandant', 'agent commercial')),
    _t('fr_licence_logiciel', 'FR', 'fr', 'contrat', 'licence-logiciel', 'Contrat de licence de logiciel',
       _R('Licence d’utilisation d’un logiciel ou accès en ligne : droits concédés, restrictions, redevances, maintenance, données, fin.',
          'Software licence agreement (French law).', 'Softwarelizenzvertrag (französisches Recht).', 'Contrato de licencia de software (derecho francés).'),
       ('contrat de licence de logiciel', 'licence de logiciel', 'contrat saas'),
       [('concedant', 'Concédant (dénomination, forme, siège, RCS)', ''), ('licencie', 'Licencié (dénomination, forme, siège, RCS)', ''),
        ('logiciel', 'Logiciel ou service (nom, version)', ''), ('perimetre', 'Utilisateurs ou postes autorisés', ''), ('redevance', 'Redevance et '
        'périodicité', ''), ('duree', 'Durée', ''), ('tribunal', 'Ville du tribunal', ''), ('ville', 'Lieu', ''), ('date_acte', 'Date', '')],
       [('acces_en_ligne', 'Accès en ligne au logiciel hébergé par le concédant', False), ('installation', 'Installation chez le licencié', True),
        ('maintenance', 'Maintenance et assistance', True), ('donnees', 'Données du licencié hébergées par le concédant', False)],
       ['# CONTRAT DE LICENCE DE LOGICIEL', '', '# ENTRE :', '{{concedant}}, ci-après le « Concédant »,', '# ET :', '{{licencie}}, ci-après le « Licencié »,', '',
        '## Objet', 'Le Concédant concède au Licencié un droit d’utilisation de {{logiciel}} (le « Logiciel »), non exclusif et non cessible, dans les '
        'limites suivantes : {{perimetre}}.',
        '[[si installation]]', '## Installation', 'Le Logiciel est installé sur les équipements du Licencié, qui peut en faire une copie de sauvegarde '
        '(article L. 122-6-1 du Code de la propriété intellectuelle).', '[[fin]]',
        '[[si acces_en_ligne]]', '## Accès en ligne', 'Le Logiciel est hébergé par le Concédant et accessible en ligne ; la disponibilité visée figure '
        'en annexe [À COMPLÉTER].', '[[fin]]',
        '## Restrictions', 'Toute utilisation non prévue au contrat, toute cession et toute sous-licence sont exclues, sous réserve des droits que la loi '
        'reconnaît à l’utilisateur légitime (articles L. 122-6 et L. 122-6-1 du Code de la propriété intellectuelle).',
        '## Redevance', 'Le Licencié paie {{redevance}}.',
        '[[si maintenance]]', '## Maintenance', 'Le Concédant assure la maintenance corrective et l’assistance selon l’annexe [À COMPLÉTER : délais '
        'd’intervention].', '[[fin]]',
        '[[si donnees]]', '## Données', 'Pour les données personnelles hébergées, le Concédant agit en qualité de sous-traitant au sens de l’article 28 '
        'du règlement (UE) 2016/679 ; les stipulations requises figurent en annexe. À la fin du contrat, les données sont restituées puis effacées '
        '[À COMPLÉTER : format et délai].', '[[fin]]',
        '## Propriété', 'Le Concédant conserve tous les droits de propriété intellectuelle sur le Logiciel.',
        '## Garantie et responsabilité', 'Le Concédant garantit la conformité du Logiciel à sa documentation [À COMPLÉTER : durée]. Sa responsabilité est '
        'limitée aux dommages directs, dans la limite de [À COMPLÉTER], sauf faute lourde ou dolosive.',
        '## Durée', 'Le contrat est conclu pour {{duree}}.',
        '## Droit applicable — Litiges', 'Le contrat est régi par le droit français ; tout litige relève des juridictions de {{tribunal}}.'] + _FIN,
       ['Code de la propriété intellectuelle, art. L. 122-6, L. 122-6-1 — Légifrance', 'Règlement (UE) 2016/679, art. 28 — EUR-Lex'],
       ('concédant', 'licencié'), (('acces_en_ligne', 'installation'),)),
    _t('fr_bail_commercial', 'FR', 'fr', 'contrat', 'bail-commercial', 'Bail commercial',
       _R('Bail soumis au statut des baux commerciaux : locaux, destination, durée de neuf ans, loyer et révision, charges, renouvellement.',
          'Commercial lease (French law).', 'Gewerbemietvertrag (französisches Recht).', 'Arrendamiento comercial (derecho francés).'),
       ('bail commercial', 'bail de locaux commerciaux'),
       [('bailleur', 'Bailleur (nom ou dénomination, adresse)', ''), ('preneur', 'Preneur (dénomination, forme, siège, RCS)', ''),
        ('locaux', 'Locaux (adresse, désignation, surface)', ''), ('destination', 'Destination (activités autorisées)', ''),
        ('date_effet', 'Date de prise d’effet', ''), ('loyer', 'Loyer annuel hors taxes et hors charges', ''), ('indice', 'Indice de révision (ILC ou ILAT)', ''),
        ('charges', 'Répartition des charges, impôts et travaux', ''), ('ville', 'Lieu', ''), ('date_acte', 'Date', '')],
       [('depot_garantie', 'Dépôt de garantie', True), ('echelle_mobile', 'Clause d’échelle mobile', False),
        ('sous_location', 'Sous-location autorisée', False)],
       ['# BAIL COMMERCIAL', '', '# ENTRE :', '{{bailleur}}, ci-après le « Bailleur »,', '# ET :', '{{preneur}}, ci-après le « Preneur »,', '',
        '## Statut', 'Le présent bail est soumis aux articles L. 145-1 et suivants du Code de commerce.',
        '## Désignation', 'Le Bailleur donne à bail les locaux suivants : {{locaux}}.',
        '## Destination', 'Les locaux sont destinés exclusivement à : {{destination}}.',
        '## Durée', 'Le bail est conclu pour neuf ans à compter du {{date_effet}}. Le Preneur peut donner congé à l’expiration de chaque période '
        'triennale, dans les formes et délais de l’article L. 145-9 (article L. 145-4 du Code de commerce) [À VÉRIFIER : exceptions prévues à cet '
        'article].',
        '## Loyer', 'Le loyer annuel est fixé à {{loyer}} hors taxes et hors charges, payable [À COMPLÉTER : périodicité et terme].',
        '## Révision', 'Le loyer peut être révisé dans les conditions des articles L. 145-37 et L. 145-38 du Code de commerce ; indice de référence : '
        '{{indice}}.',
        '[[si echelle_mobile]]', '## Échelle mobile', 'Le loyer est indexé chaque année sur la variation de l’indice {{indice}} [À VÉRIFIER : '
        'articles L. 145-39 du Code de commerce et L. 112-1 du Code monétaire et financier].', '[[fin]]',
        '[[si depot_garantie]]', '## Dépôt de garantie', 'Le Preneur verse un dépôt de garantie de [À COMPLÉTER], restitué en fin de bail déduction faite '
        'des sommes dues.', '[[fin]]',
        '## Charges, impôts et travaux', '{{charges}}', 'Un inventaire précis et limitatif des catégories de charges, impôts, taxes et redevances, avec '
        'leur répartition, est annexé (article L. 145-40-2 du Code de commerce) ; certaines charges ne peuvent être imputées au Preneur '
        '(article R. 145-35).',
        '## État des lieux et annexes', 'Un état des lieux est établi à la prise de possession et à la restitution (article L. 145-40-1 du Code de '
        'commerce). [À VÉRIFIER : annexes et diagnostics requis selon les locaux].',
        '[[si sous_location]]', '## Sous-location', 'La sous-location est autorisée dans les conditions de l’article L. 145-31 du Code de commerce.',
        '[[fin]]',
        '## Renouvellement', 'Le Preneur bénéficie du droit au renouvellement et, en cas de refus, de l’indemnité d’éviction, dans les conditions des '
        'articles L. 145-8 et suivants et L. 145-14 du Code de commerce.'] + _FIN,
       ['Code de commerce, art. L. 145-1 et s., L. 145-4, L. 145-8, L. 145-9, L. 145-14, L. 145-31, L. 145-37 à L. 145-40-2, R. 145-35 — Légifrance',
        'Code monétaire et financier, art. L. 112-1 — Légifrance'], ('bailleur', 'preneur')),
]
TEMPLATES56111 = FR56111


# ================================================================================================ 5.6.118 (lot O, cas 2) : politique de confidentialité
# Trame de travail À L'ÉTAT DE BROUILLON (``nouveau56108`` : jamais proposée automatiquement par ``selection``), rédigée pour AxiorHub selon la
# structure d'information prévue par les articles 13 et 14 du règlement (UE) 2016/679 : responsable, finalités et bases légales, données,
# destinataires, durées, transferts, droits, réclamation, contact. Aucune reprise d'un texte tiers ; références de CONTRÔLE à vérifier à la date
# de publication. Le parcours « acte » des missions la prend comme base explicite (type demandé par l'avocat) et le signale « à relire ».
FR56118 = [
    _t('fr_politique_confidentialite', 'FR', 'fr', 'contrat', 'politique-confidentialite', 'Politique de confidentialité',
       _R('Information des personnes sur le traitement de leurs données : responsable, finalités et bases légales, destinataires, durées, droits, '
          'transferts, réclamation, contact.',
          'Privacy notice (French law, GDPR): controller, purposes and legal bases, recipients, retention, rights, transfers, contact.',
          'Datenschutzerklärung (französisches Recht, DSGVO): Verantwortlicher, Zwecke und Rechtsgrundlagen, Empfänger, Speicherdauer, Rechte.',
          'Política de privacidad (derecho francés, RGPD): responsable, finalidades y bases jurídicas, destinatarios, conservación, derechos.'),
       ('politique de confidentialité', 'politique de protection des données', 'politique de données personnelles'),
       [('responsable', 'Responsable du traitement (dénomination, forme, siège, RCS)', ''),
        ('service', 'Site, application ou activité concernés', ''),
        ('categories_donnees', 'Catégories de données collectées', ''),
        ('finalites', 'Finalités et bases légales (une par ligne : finalité — base légale)', ''),
        ('destinataires', 'Destinataires et sous-traitants (par catégorie)', ''),
        ('durees', 'Durées de conservation (par catégorie de données)', ''),
        ('contact_donnees', 'Contact pour exercer ses droits (adresse postale et électronique)', ''),
        ('dpo', 'Délégué à la protection des données (nom ou service, coordonnées)', ''),
        ('pays_transferts', 'Pays destinataires et garanties appropriées', ''),
        ('date_acte', 'Date de mise à jour', '')],
       [('delegue', 'Délégué à la protection des données désigné', False), ('transferts', 'Transferts hors de l’Union européenne', False),
        ('traceurs', 'Traceurs (cookies) déposés sur le terminal', True), ('decision_automatisee', 'Décision automatisée ou profilage', False),
        ('mineurs', 'Service accessible aux mineurs', False)],
       ['# POLITIQUE DE CONFIDENTIALITÉ', '{{service}}', 'Dernière mise à jour : {{date_acte}}',
        '## Objet', 'La présente politique informe les personnes dont les données sont traitées dans le cadre de {{service}} : quelles données '
        'sont utilisées, pourquoi, par qui, pendant combien de temps, et comment exercer leurs droits.',
        '## Responsable du traitement', 'Les données sont traitées par {{responsable}}, responsable du traitement.',
        '[[si delegue]]', 'Un délégué à la protection des données a été désigné : {{dpo}}.', '[[fin]]',
        '## Données traitées', 'Catégories de données : {{categories_donnees}}.',
        'Les données obligatoires sont signalées au moment de leur collecte ; à défaut, le service demandé ne peut pas être fourni.',
        '## Finalités et bases légales', 'Chaque traitement poursuit une finalité déterminée et repose sur l’une des bases légales de l’article 6 du '
        'règlement (UE) 2016/679 (consentement, contrat, obligation légale, intérêt légitime…) :', '{{finalites}}',
        'Lorsque le traitement repose sur le consentement, celui-ci peut être retiré à tout moment, sans remettre en cause les traitements déjà '
        'effectués.',
        '## Destinataires', 'Les données sont accessibles aux seules personnes habilitées du responsable du traitement et, pour ce qui les concerne, à : '
        '{{destinataires}}. Les sous-traitants agissent sur instruction et sont tenus par un contrat conforme à l’article 28 du règlement.',
        '## Durées de conservation', '{{durees}}', 'À l’issue de ces durées, les données sont supprimées ou anonymisées, sauf obligation légale de '
        'conservation plus longue.',
        '[[si transferts]]', '## Transferts hors de l’Union européenne', 'Certaines données sont transférées vers : {{pays_transferts}}. Ces transferts '
        'reposent sur une décision d’adéquation ou sur des garanties appropriées (articles 44 et suivants du règlement), dont une copie peut être '
        'obtenue auprès du contact indiqué ci-dessous.', '[[fin]]',
        '[[si decision_automatisee]]', '## Décision automatisée', 'Une décision fondée exclusivement sur un traitement automatisé peut être prise dans '
        'les cas permis par l’article 22 du règlement ; la personne concernée peut obtenir une intervention humaine, exprimer son point de vue et '
        'contester la décision [À COMPLÉTER : logique sous-jacente et conséquences envisagées].', '[[fin]]',
        '[[si traceurs]]', '## Traceurs', 'Des traceurs sont déposés sur le terminal de l’utilisateur. Ceux qui ne sont pas strictement nécessaires au '
        'service ne sont déposés qu’avec son accord, qu’il peut retirer à tout moment [À VÉRIFIER : liste des traceurs, durée de vie et outil de '
        'gestion du consentement].', '[[fin]]',
        '[[si mineurs]]', '## Mineurs', 'Lorsque le service est proposé à un mineur sur le fondement du consentement, les règles d’âge applicables '
        'en France sont respectées [À VÉRIFIER : âge retenu et recueil de l’accord du titulaire de l’autorité parentale].', '[[fin]]',
        '## Droits des personnes', 'Chaque personne dispose d’un droit d’accès, de rectification, d’effacement, de limitation, d’opposition et, '
        'lorsque les conditions en sont remplies, d’un droit à la portabilité de ses données (articles 15 à 22 du règlement). Elle peut définir des '
        'directives relatives au sort de ses données après son décès (loi n° 78-17 du 6 janvier 1978, article 85).',
        'Ces droits s’exercent auprès de : {{contact_donnees}}. Une réponse est apportée dans un délai d’un mois, prolongeable dans les conditions '
        'de l’article 12 du règlement ; un justificatif d’identité peut être demandé en cas de doute raisonnable.',
        '## Réclamation', 'Toute personne peut introduire une réclamation auprès de la Commission nationale de l’informatique et des libertés (CNIL) '
        '(article 77 du règlement).',
        '## Sécurité', 'Le responsable du traitement met en œuvre des mesures techniques et organisationnelles adaptées au risque (article 32 du '
        'règlement) [À COMPLÉTER : principales mesures, si le cabinet souhaite les décrire].',
        '## Modification', 'La présente politique peut être modifiée ; la date de mise à jour figure en tête et toute modification substantielle est '
        'portée à la connaissance des personnes concernées.'],
       ['Règlement (UE) 2016/679, art. 6, 12 à 22, 28, 32, 44 et s., 77 — EUR-Lex',
        'Loi n° 78-17 du 6 janvier 1978, art. 82 et 85 — Légifrance', 'Recommandations de la CNIL sur les traceurs — cnil.fr'],
       ('responsable du traitement', 'personnes concernées')),
]
TEMPLATES56118 = FR56118


# ================================================================================================ 5.6.111 (lot K, F07) : questionnaires des familles Conseil
# Données des questionnaires natifs (``questionnaires56108.deriver`` les applique ; aucun second format) : pour chaque trame, le rangement de ses
# variables dans les sections du formulaire, des aides sobres, des questions ajoutées (forme native : ``id``, ``libelle``, ``type``, ``groupe``,
# ``bloquant_signature``, ``actif_si``…) et, s'il y a lieu, la rédaction par l'IA réservée aux sections qui portent une mention à compléter.
# Les libellés suivent la langue de la trame ; rien ici n'examine un régime juridique : les questions propres à un droit restent à valider par
# un juriste compétent dans ce droit. Un questionnaire ne change jamais l'état juridique de la trame.
_SIGNATAIRES = {'fr': ('Signataires et pouvoirs pour cet acte (%s)', 'Nom, qualité et justificatif du pouvoir de chaque signataire.'),
                'de': ('Unterzeichner und Vertretungsnachweise (%s)', 'Name, Funktion und Nachweis der Vertretungsbefugnis.'),
                'es': ('Firmantes y facultades (%s)', 'Nombre, cargo y acreditación de las facultades de cada firmante.'),
                'en': ('Signatories and authority (%s)', 'Name, capacity and evidence of authority of each signatory.')}


def _signataires(langue, titre):
    libelle, aide = _SIGNATAIRES[langue]
    return {'id': 'signataires', 'libelle': (libelle % titre)[:200], 'aide': aide, 'type': 'texte', 'groupe': 'pouvoirs', 'multiligne': True,
            'bloquant_signature': True, 'confirmation_requise': True}


def _q(groupes=None, aides=None, ajouts=(), ia=False, roles=None, parties=(), precisions=None):
    """``parties`` : variables désignant une partie, que la dérivation automatique (mots français) ne reconnaît pas dans les autres langues :
    rangées dans « Parties », bloquantes pour la signature et à confirmer, comme les parties des trames françaises."""
    groupes = {**{k: 'parties' for k in parties}, **dict(groupes or {})}
    return {'groupes': groupes, 'aides': dict(aides or {}), 'ajouts': list(ajouts), 'ia_mentions': bool(ia), 'roles': dict(roles or {}),
            'parties': list(parties), 'precisions': dict(precisions or {})}


_NOTE = {'fr': ('Date de remise attendue par le client', 'Contraintes du client (budget, calendrier, confidentialité)'),
         'de': ('Vom Mandanten erwarteter Termin', 'Vorgaben des Mandanten (Budget, Zeitplan, Vertraulichkeit)'),
         'es': ('Fecha de entrega esperada por el cliente', 'Condiciones del cliente (presupuesto, calendario, confidencialidad)'),
         'en': ('Date expected by the client', 'Client constraints (budget, timetable, confidentiality)')}


def _note(langue, destinataire, auteur, reference, objet, question, faits, date_):
    a, b = _NOTE[langue]
    return _q({destinataire: 'parties', auteur: 'parties', reference: 'operation', objet: 'operation', question: 'operation', faits: 'operation',
               date_: 'operation'},
              {faits: {'fr': 'Faits tenus pour acquis et hypothèses : ils bornent la portée de la note.', 'de': 'Zugrunde gelegter Sachverhalt und '
                       'Annahmen.', 'es': 'Hechos y premisas en que se basa la nota.', 'en': 'Facts and assumptions on which the advice relies.'}[langue]},
              [{'id': 'echeance_client', 'libelle': a, 'type': 'date', 'groupe': 'duree'},
               {'id': 'contraintes', 'libelle': b, 'type': 'texte', 'groupe': 'obligations', 'multiligne': True, 'longueur_max': 2000}], ia=True)


def _mission(client, contact, autres, objet, droit, forum, delais, documents, date_):
    return _q({client: 'parties', contact: 'pouvoirs', autres: 'parties', objet: 'operation', droit: 'litiges', forum: 'litiges', delais: 'duree',
               documents: 'conditions', date_: 'operation'}, ia=True, roles={client: 'client', autres: 'adverse'})


QUESTIONS = {
    # ---------------------------------------------------------------- 5.6.124 : contrat de travail (carte de Produire)
    'fr_contrat_travail': _q(
        {'nature_contrat': 'operation', 'poste': 'operation', 'fonctions': 'operation', 'statut': 'operation', 'classification': 'operation',
         'convention_collective': 'operation', 'date_debut': 'operation', 'lieu_travail': 'obligations', 'temps_travail': 'obligations',
         'duree_hebdomadaire': 'obligations', 'remuneration': 'economie', 'periode_essai': 'duree', 'niveau_confidentialite': 'obligations'},
        {'nature_contrat': 'Le titre du document. Cochez aussi, dans les choix de rédaction, « avenant », « promesse », « CDD » ou « apprentissage ».',
         'convention_collective': 'Intitulé et numéro IDCC, par exemple « Syntec (IDCC 1486) ».',
         'remuneration': 'Montant brut et périodicité, par exemple « 3 200 euros bruts par mois ».',
         'periode_essai': 'Par exemple « deux mois » ; plafonds selon la catégorie (art. L. 1221-19).'},
        [_signataires('fr', 'contrat de travail')], parties=('employeur', 'salarie'),
        precisions={'nature_contrat': {'type': 'choix', 'options': ['Contrat à durée indéterminée', 'Contrat à durée déterminée', 'Contrat de travail saisonnier',
                                                                     'Contrat d’apprentissage', 'Avenant au contrat de travail', 'Lettre d’embauche',
                                                                     'Promesse d’embauche']},
                    'statut': {'type': 'choix', 'options': ['Cadre', 'Agent de maîtrise', 'Technicien', 'Employé', 'Ouvrier']},
                    'temps_travail': {'type': 'choix', 'options': ['Temps plein', 'Temps partiel']},
                    'niveau_confidentialite': {'type': 'choix', 'options': ['Simple', 'Renforcée']},
                    'fonctions': {'multiligne': True, 'longueur_max': 4000}}),
    # ---------------------------------------------------------------- consultations avec options (six droits)
    'fr_note_consultation': _note('fr', 'destinataire', 'auteur', 'reference', 'objet', 'question', 'faits', 'date_acte'),
    'qc_note_consultation': _note('fr', 'destinataire', 'auteur', 'reference', 'objet', 'question', 'faits', 'date_acte'),
    'de_beratungsvermerk': _note('de', 'empfaenger', 'verfasser', 'aktenzeichen', 'betreff', 'frage', 'sachverhalt', 'datum'),
    'es_nota_consulta': _note('es', 'destinatario', 'autor', 'referencia', 'asunto', 'cuestion', 'hechos', 'fecha'),
    'uk_advice_note': _note('en', 'to', 'author', 'reference', 'subject', 'question', 'facts', 'date'),
    'on_advice_memo': _note('en', 'to', 'author', 'reference', 'subject', 'question', 'facts', 'date'),
    # ---------------------------------------------------------------- questionnaires d'ouverture de mission (six droits)
    'fr_questionnaire_mission': _mission('client', 'interlocuteur', 'autres_parties', 'objet', 'droit_envisage', 'juridiction', 'echeances', 'documents', 'date_acte'),
    'qc_questionnaire_mandat': _mission('client', 'interlocuteur', 'autres_parties', 'objet', 'province_matiere', 'tribunal', 'delais', 'documents', 'date_acte'),
    'de_mandatsfragebogen': _mission('mandant', 'ansprechpartner', 'gegner', 'gegenstand', 'recht', 'gericht', 'fristen', 'unterlagen', 'datum'),
    'es_cuestionario_encargo': _mission('cliente', 'contacto', 'contrarios', 'objeto', 'derecho', 'organo', 'plazos', 'documentos', 'fecha'),
    'uk_client_questionnaire': _mission('client', 'contact', 'other_parties', 'scope', 'governing_law', 'forum', 'deadlines', 'documents', 'date'),
    'on_client_questionnaire': _mission('client', 'contact', 'other_parties', 'scope', 'jurisdiction', 'forum', 'deadlines', 'documents', 'date'),
    # ---------------------------------------------------------------- accords de confidentialité (six droits)
    'accord_confidentialite': _q({'projet': 'operation', 'duree': 'duree', 'tribunal': 'litiges'},
                                 {'projet': 'Projet ou négociation pour lequel les informations sont échangées : il fixe l’usage permis.',
                                  'duree': 'Durée après la dernière communication, par exemple « cinq ans ».',
                                  'reciproque': 'Oui si chaque partie communique des informations ; non si seule la partie A en communique.'},
                                 [_signataires('fr', 'accord de confidentialité')]),
    'qc_entente_confidentialite': _q({'projet': 'operation', 'duree': 'duree', 'district': 'litiges'},
                                     {'reciproque': 'Oui si chaque partie communique des renseignements ; non si seule la partie A en communique.'},
                                     [_signataires('fr', 'entente de confidentialité')]),
    'de_geheimhaltung': _q(parties=('partei_a', 'partei_b'), groupes={'zweck': 'operation', 'dauer': 'duree', 'vertragsstrafe': 'economie'}, ajouts=[_signataires('de', 'Geheimhaltungsvereinbarung')]),
    'es_confidencialidad': _q(parties=('parte_a', 'parte_b'), groupes={'finalidad': 'operation', 'duracion': 'duree'}, ajouts=[_signataires('es', 'acuerdo de confidencialidad')]),
    'en_nda': _q(parties=('party_a', 'party_b'), groupes={'purpose': 'operation', 'term': 'duree'}, ajouts=[_signataires('en', 'non-disclosure agreement')]),
    'on_nda': _q(parties=('party_a', 'party_b'), groupes={'purpose': 'operation', 'term': 'duree'}, ajouts=[_signataires('en', 'confidentiality agreement')]),
    # ---------------------------------------------------------------- prestations entre professionnels (six droits)
    'contrat_prestation': _q({'prestations': 'obligations', 'prix': 'economie', 'delai_paiement': 'economie', 'duree': 'duree', 'preavis': 'duree',
                              'plafond': 'responsabilite', 'tribunal': 'litiges'},
                             {'prestations': 'Décrivez les prestations et, s’il y a lieu, les livrables et leur recette.',
                              'plafond': 'Montant ou mode de calcul du plafond, par exemple « le prix payé sur les douze derniers mois ».'},
                             [_signataires('fr', 'contrat de prestation'),
                              {'id': 'donnees_personnelles', 'libelle': 'Le prestataire traitera-t-il des données personnelles pour le client ?', 'type': 'booleen',
                               'groupe': 'donnees'},
                              {'id': 'donnees_precisions', 'libelle': 'Données et personnes concernées, durée du traitement', 'type': 'texte', 'groupe': 'donnees',
                               'multiligne': True, 'longueur_max': 2000, 'actif_si': {'champ': 'donnees_personnelles', 'egal': True}},
                              {'id': 'annexes', 'libelle': 'Annexes à joindre (devis, cahier des charges, niveaux de service)', 'type': 'texte',
                               'groupe': 'conditions', 'multiligne': True, 'longueur_max': 2000}]),
    'qc_contrat_service': _q({'services': 'obligations', 'prix': 'economie', 'delai_paiement': 'economie', 'taux_interet': 'economie', 'duree': 'duree',
                              'plafond': 'responsabilite', 'district': 'litiges'}, ajouts=[_signataires('fr', 'contrat de service')]),
    'de_dienstleistungsvertrag': _q(parties=('auftragnehmer', 'auftraggeber'), groupes={'leistungen': 'obligations', 'verguetung': 'economie', 'zahlungsziel': 'economie', 'kuendigungsfrist': 'duree',
                                     'gerichtsstand': 'litiges'}, ajouts=[_signataires('de', 'Dienstleistungsvertrag')]),
    'es_prestacion_servicios': _q(parties=('prestador', 'cliente'), groupes={'servicios': 'obligations', 'precio': 'economie', 'plazo_pago': 'economie'},
                                  ajouts=[_signataires('es', 'contrato de prestación de servicios')]),
    'en_services_agreement': _q(parties=('supplier', 'customer'), groupes={'services': 'obligations', 'charges': 'economie', 'payment_terms': 'economie', 'cap': 'responsabilite'},
                                ajouts=[_signataires('en', 'services agreement')]),
    'on_services_agreement': _q(parties=('supplier', 'customer'), groupes={'services': 'obligations', 'fees': 'economie', 'payment_terms': 'economie', 'interest_rate': 'economie', 'term': 'duree',
                                 'cap': 'responsabilite'}, ajouts=[_signataires('en', 'services agreement')]),
    # ---------------------------------------------------------------- conditions générales de vente entre professionnels (quatre droits)
    'cgv_b2b': _q({'produits': 'obligations', 'delai_paiement': 'economie', 'escompte': 'economie', 'tribunal': 'litiges'},
                  {'delai_paiement': 'Délai convenu, dans les plafonds de l’article L. 441-10 du Code de commerce (à vérifier).',
                   'produits': 'CGV destinées aux seuls professionnels ; pour des consommateurs, utilisez le modèle « CGV aux consommateurs ».'}),
    'de_agb_b2b': _q(parties=('verkaeufer',), groupes={'zahlungsziel': 'economie', 'gerichtsstand': 'litiges'}),
    'es_condiciones_generales': _q(parties=('vendedor',), groupes={'plazo_pago': 'economie', 'jurisdiccion': 'litiges'}),
    'en_terms_sale': _q(parties=('seller',), groupes={'payment_terms': 'economie'}),
    # ---------------------------------------------------------------- pactes (quatre droits)
    'pacte_associes': _q({'denomination': 'parties', 'forme_long': 'parties', 'siege': 'parties', 'capital': 'parties', 'rcs_ville': 'parties', 'siren': 'parties',
                          'expose': 'operation', 'gouvernance': 'obligations', 'majorite_decisions_importantes': 'obligations', 'seuil_information': 'obligations',
                          'duree_inalienabilite': 'duree', 'delai_preemption': 'duree', 'delai_realisation': 'duree', 'delai_sortie_conjointe': 'duree',
                          'seuil_sortie_forcee': 'obligations', 'delai_leaver': 'duree', 'prix_bad_leaver': 'economie', 'parties_non_concurrence': 'obligations',
                          'duree_non_concurrence': 'duree', 'territoire_non_concurrence': 'obligations', 'methode_anti_dilution': 'economie',
                          'delai_liquidite': 'duree', 'multiple_preference': 'economie', 'duree_pacte': 'duree', 'tribunal': 'litiges'},
                         ajouts=[_signataires('fr', 'pacte d’associés')]),
    'de_gesellschaftervereinbarung': _q({'firma': 'parties', 'sitz': 'parties', 'hrb': 'parties', 'laufzeit': 'duree', 'gerichtsstand': 'litiges'},
                                        ajouts=[_signataires('de', 'Gesellschaftervereinbarung')]),
    'es_pacto_socios': _q({'denominacion': 'parties', 'duracion': 'duree'}, ajouts=[_signataires('es', 'pacto de socios')]),
    'en_shareholders_agreement': _q({'company_name': 'parties', 'company_number': 'parties'}, ajouts=[_signataires('en', 'shareholders’ agreement')]),
    # ---------------------------------------------------------------- cessions de titres (quatre droits)
    'cession_titres': _q({'denomination': 'operation', 'forme_long': 'operation', 'capital': 'operation', 'siege': 'operation', 'rcs_ville': 'operation',
                          'siren': 'operation', 'nombre': 'operation', 'titres': 'operation', 'prix_unitaire': 'economie', 'prix_total': 'economie',
                          'modalites_paiement': 'economie', 'date_jouissance': 'operation'},
                         {'agrement': 'Cochez si les statuts soumettent la cession à agrément : la clause rappelle la décision obtenue.'},
                         [_signataires('fr', 'cession de titres')]),
    'de_anteilskaufvertrag': _q(parties=('verkaeufer', 'kaeufer'), groupes={'firma': 'operation', 'hrb': 'operation', 'anteile': 'operation', 'kaufpreis': 'economie', 'stichtag': 'operation',
                                 'haftungshoechstbetrag': 'responsabilite'}, ajouts=[_signataires('de', 'Anteilskaufvertrag')]),
    'es_compraventa_participaciones': _q(parties=('vendedor', 'comprador'), groupes={'denominacion': 'operation', 'participaciones': 'operation', 'precio': 'economie'},
                                         ajouts=[_signataires('es', 'compraventa de participaciones')]),
    'en_spa': _q(parties=('seller', 'buyer'), groupes={'company_name': 'operation', 'shares': 'operation', 'price': 'economie', 'cap': 'responsabilite'},
                 ajouts=[_signataires('en', 'share purchase agreement')]),
    # ---------------------------------------------------------------- lettre de mission et honoraires (France)
    'lettre_mission': _q({'perimetre_mission': 'obligations', 'exclusions': 'obligations'},
                         {'exclusions': 'Ce qui n’est pas compris dans la mission : à écrire, même brièvement.'}, roles={'partie_conseillee': 'client'}),
    'convention_honoraires': _q({'perimetre_mission': 'obligations', 'honoraires': 'economie', 'taux_horaire': 'economie', 'modalites_paiement': 'economie'},
                                {'resultat_a_qualifier': 'Un honoraire de résultat complète un honoraire fixe ; il ne peut être le seul mode de rémunération '
                                 '(loi n° 71-1130 du 31 décembre 1971, article 10, à vérifier).'},
                                [_signataires('fr', 'convention d’honoraires')], roles={'partie_conseillee': 'client'}),
    # ---------------------------------------------------------------- familles ajoutées en 5.6.111 (France)
    'fr_note_analyse_contrat': _q({'destinataire': 'parties', 'auteur': 'parties', 'partie_assistee': 'parties', 'contrepartie': 'parties',
                                   'contrat_analyse': 'operation', 'objectifs': 'obligations'},
                                  {'contrat_analyse': 'Indiquez la version exacte reçue (date, émetteur) : la note ne vaut que pour elle.'},
                                  [{'id': 'points_non_negociables', 'libelle': 'Points que le client refuse de céder', 'type': 'texte', 'groupe': 'obligations',
                                    'multiligne': True, 'longueur_max': 2000},
                                   {'id': 'echeance_negociation', 'libelle': 'Date limite de la négociation', 'type': 'date', 'groupe': 'redaction',
                                    'actif_si': {'champ': 'urgence', 'egal': True}}], ia=True, roles={'partie_assistee': 'client'}),
    'fr_cgv_consommateurs': _q({'produits': 'obligations', 'modes_paiement': 'economie', 'delai_livraison': 'obligations', 'service_client': 'litiges',
                                'mediateur': 'litiges'},
                               {'mediateur': 'Le professionnel doit permettre le recours gratuit à un médiateur de la consommation ; indiquez celui auquel il a adhéré.',
                                'distance': 'Oui pour une vente en ligne, par téléphone ou hors établissement.'},
                               [{'id': 'vente_en_ligne', 'libelle': 'Les commandes sont-elles passées en ligne ?', 'type': 'booleen', 'groupe': 'operation'},
                                {'id': 'site_internet', 'libelle': 'Adresse du site de vente', 'type': 'texte', 'groupe': 'operation',
                                 'actif_si': {'champ': 'vente_en_ligne', 'egal': True}}], ia=True),
    'fr_cgu_service': _q({'service': 'operation', 'hebergeur': 'parties', 'contact': 'litiges'},
                         {'consommateurs': 'Oui si le service est accessible à des particuliers : la clause de responsabilité est alors encadrée.'},
                         [{'id': 'donnees_traitees', 'libelle': 'Données personnelles collectées par le service', 'type': 'texte', 'groupe': 'donnees',
                           'multiligne': True, 'longueur_max': 2000}], ia=True),
    'fr_cga_achat': _q({'achats': 'obligations', 'delai_paiement': 'economie', 'lieu_livraison': 'obligations', 'tribunal': 'litiges'},
                       {'delai_paiement': 'Délai convenu, dans les plafonds de l’article L. 441-10 du Code de commerce (à vérifier).'}, ia=True),
    'fr_agence_commerciale': _q({'produits': 'obligations', 'territoire': 'obligations', 'commission': 'economie', 'duree': 'duree', 'tribunal': 'litiges'},
                                {'duree': 'Durée déterminée ou indéterminée ; le préavis légal dépend de l’ancienneté du contrat.',
                                 'agent': 'Indiquez son immatriculation au registre spécial des agents commerciaux.'},
                                [_signataires('fr', 'contrat d’agent commercial'),
                                 {'id': 'duree_non_concurrence', 'libelle': 'Durée de la non-concurrence après la fin du contrat', 'type': 'texte',
                                  'groupe': 'duree', 'aide': 'Deux ans au plus (article L. 134-14 du Code de commerce, à vérifier).'}], ia=True),
    'fr_licence_logiciel': _q({'logiciel': 'operation', 'perimetre': 'obligations', 'redevance': 'economie', 'duree': 'duree', 'tribunal': 'litiges'},
                              {'acces_en_ligne': 'Logiciel hébergé par le concédant et utilisé en ligne ; incompatible avec l’installation chez le licencié.'},
                              [_signataires('fr', 'licence de logiciel'),
                               {'id': 'localisation_donnees', 'libelle': 'Lieu d’hébergement des données du licencié', 'type': 'texte', 'groupe': 'redaction',
                                'actif_si': {'champ': 'donnees', 'egal': True}}], ia=True),
    'fr_bail_commercial': _q({'locaux': 'operation', 'destination': 'obligations', 'date_effet': 'duree', 'loyer': 'economie', 'indice': 'economie',
                              'charges': 'economie'},
                             {'destination': 'Activités autorisées : leur rédaction conditionne l’usage des locaux et leur déspécialisation.',
                              'indice': 'Indice des loyers commerciaux (ILC) ou des activités tertiaires (ILAT), selon l’activité.'},
                             [_signataires('fr', 'bail commercial')], ia=True),
}
# Le pacte d'actionnaires reprend les variables du pacte d'associés : mêmes sections, signataires propres à cet acte.
QUESTIONS['pacte_actionnaires'] = {**QUESTIONS['pacte_associes'], 'ajouts': [_signataires('fr', 'pacte d’actionnaires')]}


# ================================================================================================ 5.6.120 (lot QB, cahier Québec § 15.4) : actes québécois
# Trames de STRUCTURE (sections, champs, variantes conditionnelles), À L'ÉTAT DE BROUILLON (``nouveau56108`` : jamais proposées automatiquement) :
# aucune n'est un texte juridique qualifié. Les mentions « [À COMPLÉTER] » et « [À VÉRIFIER] » restent à la charge de l'avocat ; les références
# citées sont des sources de CONTRÔLE (annexe « quebec-sources-2026-12-08 »), liens seulement pour LégisQuébec. Chaque trame porte son
# territoire, sa matière, sa langue, sa version et sa date de rédaction ; la date de révision et le RELECTEUR sont ceux de la version validée dans
# le registre unique (``modeles5684`` : ``validated_by``, ``review_date``) — sans relecteur, la trame reste « expérimentale »
# (``bibliotheque_qc56120.qualification``). Régime corporatif : LSAQ (provincial) ou LCSA (fédéral) choisi EXPLICITEMENT (deux variantes sans
# défaut appliqué ; à défaut, la trame le demande), jamais déduit de l'adresse du siège.
PROCEDURE = 'procedure'
_QC_CPC = 'Code de procédure civile, RLRQ c C-25.01 — LégisQuébec (lien ; à vérifier à la date de l’acte)'
_QC_DEONTO = 'Code de déontologie des avocats, RLRQ c B-1, r 3.1, art. 99 à 104 — LégisQuébec (lien ; à vérifier)'
_QC_REGIME = ['[[si lsaq]]', 'Société constituée sous le régime provincial : Loi sur les sociétés par actions (Québec), « LSAQ » [À VÉRIFIER : '
              'dispositions applicables à cet acte].', '[[fin]]',
              '[[si lcsa]]', 'Société constituée sous le régime fédéral : Loi canadienne sur les sociétés par actions, « LCSA » [À VÉRIFIER : '
              'dispositions applicables à cet acte].', '[[fin]]',
              '[[si !lsaq]]', '[[si !lcsa]]', 'Régime de constitution : [À COMPLÉTER : LSAQ (Québec) ou LCSA (fédéral) — choix explicite de l’avocat, '
              'jamais déduit de l’adresse du siège].', '[[fin]]', '[[fin]]']
_QC_REGIME_CLAUSES = [('lsaq', 'Régime provincial (LSAQ) — choix explicite', False), ('lcsa', 'Régime fédéral (LCSA) — choix explicite', False)]
_QC_REGIME_SOURCES = ['Loi sur les sociétés par actions (Québec) — LégisQuébec (lien ; à vérifier)',
                      'Loi canadienne sur les sociétés par actions — Lois et règlements du Canada (à vérifier)']
_QC_ENTETE = ['CANADA', 'PROVINCE DE QUÉBEC', 'District de {{district}}', '{{tribunal}}', 'N° : {{numero_dossier}}']


def _tq(ident, categorie, type_acte, matiere, titre, resume, mots, variables, clauses, texte, sources, profils=()):
    t = _t(ident, 'CA-QC', 'fr', categorie, type_acte, titre, _R(resume, 'Structure (Québec): ' + titre, 'Struktur (Québec): ' + titre,
                                                                 'Estructura (Quebec): ' + titre), mots, variables, clauses, texte, sources, profils)
    t.update(territoire='CA-QC', matiere=matiere, version_trame=1, redaction_le='2026-12-09', relecteur='', trame_structure=True,
             portee='CA-QC — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un avocat du Québec ne l’a pas relue et validée')
    return t


QC56120 = [
    _tq('qc_mise_en_demeure', PROCEDURE, 'mise-en-demeure', 'Civil et commercial', 'Mise en demeure (Québec)',
        'Structure d’une mise en demeure : parties, mode de transmission, faits, obligation demandée, somme et délai accordé, suites.',
        ('mise en demeure', 'lettre de mise en demeure', 'demande formelle'),
        [('expediteur', 'Expéditeur (client, ou avocat pour le client)', ''), ('destinataire', 'Destinataire (nom et coordonnées)', ''),
         ('mode_transmission', 'Mode de transmission permettant d’en prouver la remise', ''), ('objet', 'Objet', ''), ('faits', 'Faits', ''),
         ('obligation', 'Obligation dont l’exécution est demandée', ''), ('montant', 'Somme réclamée', ''),
         ('delai_execution', 'Délai accordé pour s’exécuter (fixé par l’avocat)', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('montant_reclame', 'Une somme est réclamée', True), ('interets', 'Intérêts réclamés', False), ('par_avocat', 'Lettre signée par l’avocat', True)],
        ['# MISE EN DEMEURE', '', '{{ville}}, le {{date_acte}}', 'Expéditeur : {{expediteur}}', 'Destinataire : {{destinataire}}',
         'Mode de transmission : {{mode_transmission}}', '## Objet', '{{objet}}', '## Faits', '{{faits}}',
         '## Obligation dont l’exécution est demandée', '{{obligation}}',
         '[[si montant_reclame]]', '## Somme réclamée', '{{montant}}', '[[si interets]]', 'Intérêts : [À COMPLÉTER : fondement, taux et point de départ, '
         'à vérifier].', '[[fin]]', '[[fin]]',
         '## Délai', 'Délai accordé pour s’exécuter : {{delai_execution}} [À VÉRIFIER : délai adapté à la nature de l’obligation].',
         '## Suites', '[À COMPLÉTER : suites envisagées à défaut d’exécution dans le délai].',
         '[[si par_avocat]]', '## Signature', '[À COMPLÉTER : nom de l’avocat, cabinet, coordonnées professionnelles].', '[[fin]]'],
        ['Code civil du Québec (mise en demeure et demeure du débiteur) — LégisQuébec (lien ; articles à vérifier)', _QC_CPC],
        ('expéditeur', 'destinataire')),
    _tq('qc_convention_honoraires', CONSEIL, 'convention-honoraires', 'Toutes matières', 'Convention d’honoraires et mandat (Québec)',
        'Structure d’une convention d’honoraires : objet du mandat, mandat à portée limitée, mode d’honoraires, débours, avance en fidéicommis, '
        'intérêts convenus par écrit, information du client, relevés par avocat.',
        ('convention d’honoraires', 'entente d’honoraires', 'mandat à portée limitée', 'lettre de mandat'),
        [('client', 'Client', ''), ('avocat', 'Avocat responsable du mandat', ''), ('cabinet', 'Cabinet', ''), ('objet_mandat', 'Objet du mandat', ''),
         ('services_inclus', 'Services inclus', ''), ('services_exclus', 'Services exclus', ''), ('mode_honoraires', 'Mode d’honoraires', ''),
         ('taux_horaire', 'Taux horaire de chaque intervenant', ''), ('forfait', 'Montant du forfait et services couverts', ''),
         ('avance', 'Avance demandée', ''), ('debours', 'Débours et frais', ''), ('modalites_paiement', 'Modalités de paiement', ''),
         ('taux_interets', 'Taux d’intérêt convenu par écrit', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('portee_limitee', 'Mandat à portée limitée', False), ('forfait_convenu', 'Forfait convenu par écrit', False),
         ('avance_fideicommis', 'Avance déposée en fidéicommis', False), ('interets_convenus', 'Intérêts convenus par écrit', False)],
        ['# CONVENTION D’HONORAIRES ET MANDAT', '', 'Entre {{client}} (le « client ») et {{avocat}}, du cabinet {{cabinet}} (l’« avocat »).',
         '## Objet du mandat', '{{objet_mandat}}',
         '[[si portee_limitee]]', '## Mandat à portée limitée', 'Services inclus : {{services_inclus}}.', 'Services exclus : {{services_exclus}}.',
         '[À COMPLÉTER : information donnée au client sur les limites du mandat et leurs conséquences].', '[[fin]]',
         '## Honoraires', 'Mode : {{mode_honoraires}}. Taux : {{taux_horaire}}.',
         '[[si forfait_convenu]]', 'Forfait : {{forfait}}.', '[[fin]]',
         '## Débours et frais', '{{debours}}',
         '[[si avance_fideicommis]]', '## Avance', 'Avance demandée : {{avance}}, déposée au compte en fidéicommis. Elle n’est pas un paiement de facture '
         'tant qu’un transfert justifié vers une facture n’est pas enregistré [À VÉRIFIER : Règlement sur la comptabilité et les normes d’exercice '
         'professionnel des avocats, RLRQ c B-1, r 5].', '[[fin]]',
         '## Modalités de paiement', '{{modalites_paiement}}',
         '[[si interets_convenus]]', '## Intérêts', 'Intérêts convenus par écrit au taux de {{taux_interets}} [À VÉRIFIER : caractère raisonnable du taux].',
         '[[fin]]',
         '## Information du client', 'Modalités financières expliquées avant de convenir des services ; le client est prévenu de toute circonstance qui '
         'pourrait modifier sensiblement le coût prévu [À VÉRIFIER : Code de déontologie des avocats, art. 99 et 100].',
         '## Relevés d’honoraires', 'Les services rendus par chaque avocat sont décrits, sauf forfait convenu par écrit [À VÉRIFIER : art. 104].',
         '## Fin du mandat', '[À COMPLÉTER : révocation, retrait, remise du dossier, sommes dues].',
         '## Langue', '[À VÉRIFIER : exigences de la Charte de la langue française selon la nature du contrat].',
         '', 'Fait à {{ville}}, le {{date_acte}}.'],
        [_QC_DEONTO, 'Règlement sur la comptabilité et les normes d’exercice professionnel des avocats, RLRQ c B-1, r 5 — LégisQuébec (lien ; à vérifier)',
         'Charte de la langue française, RLRQ c C-11 — LégisQuébec (lien ; à vérifier)'], ('client', 'cabinet')),
    _tq('qc_demande_introductive', PROCEDURE, 'demande-introductive-instance', 'Civil et commercial', 'Demande introductive d’instance (Québec)',
        'Structure d’une demande introductive d’instance : en-tête de la cour, parties, faits numérotés, fondements, conclusions recherchées, pièces, '
        'avis, protocole de l’instance.',
        ('demande introductive d’instance', 'demande introductive', 'introduction d’instance'),
        [('tribunal', 'Tribunal (Cour supérieure, Cour du Québec…)', ''), ('district', 'District judiciaire', ''), ('numero_dossier', 'Numéro du dossier', ''),
         ('demandeur', 'Partie demanderesse', ''), ('defendeur', 'Partie défenderesse', ''), ('avocat', 'Avocat de la partie demanderesse', ''),
         ('faits', 'Faits (paragraphes numérotés)', ''), ('conclusions', 'Conclusions recherchées', ''), ('pieces', 'Pièces au soutien (cote et description)', ''),
         ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('mesures_provisionnelles', 'Mesures provisionnelles demandées', False), ('montant_determine', 'Somme d’argent déterminée réclamée', False)],
        _QC_ENTETE + ['{{demandeur}}, partie demanderesse', 'c.', '{{defendeur}}, partie défenderesse', '# DEMANDE INTRODUCTIVE D’INSTANCE',
                      '## Faits', '{{faits}}', '## Fondements', '[À COMPLÉTER : règles invoquées, vérifiées à la date de l’acte sur la source officielle].',
                      '[[si mesures_provisionnelles]]', '## Mesures provisionnelles', '[À COMPLÉTER : mesures demandées, urgence et pièces].', '[[fin]]',
                      '## Conclusions recherchées', '{{conclusions}}',
                      '[[si montant_determine]]', '[À COMPLÉTER : somme réclamée et calcul].', '[[fin]]',
                      '## Pièces au soutien', '{{pieces}}',
                      '## Avis à la partie défenderesse', '[À VÉRIFIER : forme et contenu de l’avis exigés par le Code de procédure civile].',
                      '## Protocole de l’instance', 'Le protocole de l’instance et le délai de mise en état (C.p.c., art. 173) se suivent dans l’onglet '
                      'Juridiction du dossier.', '', '{{ville}}, le {{date_acte}}', '{{avocat}}'],
        [_QC_CPC + ' ; art. 173 pour la mise en état'], ('demandeur', 'défendeur')),
    _tq('qc_defense', PROCEDURE, 'defense', 'Civil et commercial', 'Défense (Québec)',
        'Structure d’une défense : en-tête, admissions, dénégations, moyens, demande reconventionnelle éventuelle, conclusions recherchées, pièces.',
        ('défense', 'défense écrite', 'contestation'),
        [('tribunal', 'Tribunal', ''), ('district', 'District judiciaire', ''), ('numero_dossier', 'Numéro du dossier', ''),
         ('demandeur', 'Partie demanderesse', ''), ('defendeur', 'Partie défenderesse', ''), ('avocat', 'Avocat de la partie défenderesse', ''),
         ('admissions', 'Faits admis (renvoi aux paragraphes de la demande)', ''), ('denegations', 'Faits niés ou ignorés', ''),
         ('moyens', 'Moyens de défense (paragraphes numérotés)', ''), ('conclusions', 'Conclusions recherchées', ''), ('pieces', 'Pièces au soutien', ''),
         ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        [('demande_reconventionnelle', 'Demande reconventionnelle', False)],
        _QC_ENTETE + ['{{demandeur}}, partie demanderesse', 'c.', '{{defendeur}}, partie défenderesse', '# DÉFENSE',
                      '## Admissions', '{{admissions}}', '## Dénégations', '{{denegations}}', '## Moyens de défense', '{{moyens}}',
                      '[[si demande_reconventionnelle]]', '## Demande reconventionnelle', '[À COMPLÉTER : faits, fondements et conclusions].', '[[fin]]',
                      '## Conclusions recherchées', '{{conclusions}}', '## Pièces au soutien', '{{pieces}}', '', '{{ville}}, le {{date_acte}}', '{{avocat}}'],
        [_QC_CPC + ' (défense ; délais du protocole de l’instance)'], ('défendeur', 'demandeur')),
    _tq('qc_declaration_serment', PROCEDURE, 'declaration-sous-serment', 'Toutes matières', 'Déclaration sous serment (Québec)',
        'Structure d’une déclaration sous serment : identité et qualité du déclarant, faits numérotés à sa connaissance personnelle, assermentation.',
        ('déclaration sous serment', 'affidavit', 'déclaration assermentée'),
        [('declarant', 'Déclarant (nom)', ''), ('qualite', 'Qualité du déclarant', ''), ('faits_numerotes', 'Faits déclarés (paragraphes numérotés)', ''),
         ('lieu', 'Lieu', ''), ('date_acte', 'Date', '')],
        [('preuve_notification', 'Déclaration de l’expéditeur à défaut de bordereau d’envoi (C.p.c., art. 134)', False)],
        ['# DÉCLARATION SOUS SERMENT', '', 'Je soussigné(e), {{declarant}}, {{qualite}}, déclare sous serment ce qui suit :', '{{faits_numerotes}}',
         '[[si preuve_notification]]', '[À COMPLÉTER : document notifié, destinataire, adresse utilisée, date et heure d’envoi].', '[[fin]]',
         '', 'Déclaré sous serment devant [À COMPLÉTER : personne autorisée à recevoir le serment], à {{lieu}}, le {{date_acte}}.'],
        [_QC_CPC + ' ; art. 134 (preuve de la notification)'], ('déclarant',)),
    _tq('qc_liste_pieces', PROCEDURE, 'liste-pieces', 'Toutes matières', 'Liste de pièces (Québec)',
        'Structure d’une liste de pièces : en-tête, partie, pièces cotées avec description et date, mention de communication.',
        ('liste de pièces', 'bordereau de pièces', 'inventaire des pièces'),
        [('tribunal', 'Tribunal', ''), ('district', 'District judiciaire', ''), ('numero_dossier', 'Numéro du dossier', ''),
         ('partie', 'Partie qui communique les pièces', ''), ('pieces', 'Pièces (cote — description — date)', ''), ('date_acte', 'Date', '')],
        [('communication', 'Pièces communiquées aux autres parties', True)],
        _QC_ENTETE + ['# LISTE DE PIÈCES', 'Partie : {{partie}}', '{{pieces}}', '[À COMPLÉTER : convention de cotation retenue].',
                      '[[si communication]]', 'Pièces communiquées aux autres parties le [À COMPLÉTER] par [À COMPLÉTER : mode de notification].', '[[fin]]',
                      '', 'Le {{date_acte}}'],
        [_QC_CPC + ' (communication des pièces : articles à vérifier)'], ('partie',)),
    _tq('qc_resolution_corporative', 'operation', 'resolution-corporative', 'Corporatif', 'Résolution corporative (Québec ou fédéral)',
        'Structure d’une résolution du conseil d’administration ou des actionnaires : société, régime de constitution choisi explicitement, organe, '
        'résolutions, signatures.',
        ('résolution', 'résolution du conseil', 'résolution des actionnaires', 'résolution écrite'),
        [('denomination', 'Dénomination de la société', ''), ('neq', 'Numéro d’entreprise (NEQ ou numéro de société fédérale)', ''),
         ('organe', 'Organe (conseil d’administration ou actionnaires)', ''), ('date_resolution', 'Date de la résolution', ''),
         ('objet_resolution', 'Objet', ''), ('texte_resolution', 'Texte des résolutions (numérotées)', ''), ('signataires', 'Signataires', '')],
        _QC_REGIME_CLAUSES + [('ecrite', 'Résolution écrite signée par tous les membres de l’organe', True)],
        ['# RÉSOLUTION', '{{denomination}} — {{neq}}'] + _QC_REGIME +
        ['## Organe', '{{organe}}', '[[si ecrite]]', 'Résolution écrite signée par tous les membres habiles à voter [À VÉRIFIER : conditions selon le '
         'régime de constitution et les statuts].', '[[fin]]', '## Objet', '{{objet_resolution}}', '## Résolutions', '{{texte_resolution}}',
         '## Signatures', '{{signataires}}', 'Date : {{date_resolution}}'],
        _QC_REGIME_SOURCES, ('société',)),
    _tq('qc_registre_corporatif', 'operation', 'registre-corporatif', 'Corporatif', 'Registres corporatifs (Québec ou fédéral)',
        'Structure des registres d’une société : régime de constitution choisi explicitement, registres tenus, personne qui les tient, mises à jour.',
        ('registres corporatifs', 'livre des minutes', 'registre des administrateurs', 'registre des valeurs mobilières'),
        [('denomination', 'Dénomination de la société', ''), ('neq', 'Numéro d’entreprise (NEQ ou numéro de société fédérale)', ''),
         ('registres', 'Registres tenus (statuts, règlements, administrateurs, actionnaires, valeurs mobilières, procès-verbaux…)', ''),
         ('tenue_par', 'Registres tenus par', ''), ('lieu_tenue', 'Lieu de tenue', ''), ('date_mise_a_jour', 'Date de mise à jour', '')],
        _QC_REGIME_CLAUSES + [('particuliers_controle', 'Registre des particuliers ayant un contrôle important', False)],
        ['# REGISTRES CORPORATIFS', '{{denomination}} — {{neq}}'] + _QC_REGIME +
        ['## Registres tenus', '{{registres}}', '[[si particuliers_controle]]', '## Particuliers ayant un contrôle important', '[À VÉRIFIER : contenu '
         'exigé selon le régime de constitution].', '[[fin]]', '## Tenue', 'Tenus par {{tenue_par}}, à {{lieu_tenue}}. Dernière mise à jour : '
         '{{date_mise_a_jour}}.', '[À VÉRIFIER : registres obligatoires et délais de mise à jour selon le régime de constitution].'],
        _QC_REGIME_SOURCES, ('société',)),
    _tq('qc_convention_actionnaires', 'pacte', 'convention-actionnaires', 'Corporatif', 'Convention entre actionnaires (Québec ou fédéral)',
        'Structure d’une convention entre actionnaires : société et régime de constitution choisi explicitement, actionnaires, gouvernance, transferts '
        'd’actions, sortie, non-concurrence, règlement des différends.',
        ('convention entre actionnaires', 'convention d’actionnaires', 'convention unanime des actionnaires'),
        [('denomination', 'Dénomination de la société', ''), ('neq', 'Numéro d’entreprise', ''), ('actionnaires', 'Actionnaires (nom, actions détenues)', ''),
         ('gouvernance', 'Conseil d’administration et décisions importantes', ''), ('transferts', 'Restrictions au transfert des actions', ''),
         ('sortie', 'Mécanismes de sortie', ''), ('differends', 'Règlement des différends', ''), ('date_acte', 'Date', ''), ('ville', 'Lieu', '')],
        _QC_REGIME_CLAUSES + [('unanime', 'Convention unanime des actionnaires', False), ('premier_refus', 'Droit de premier refus', False),
                              ('achat_vente', 'Clause d’achat-vente', False), ('non_concurrence', 'Non-concurrence', False)],
        ['# CONVENTION ENTRE ACTIONNAIRES', '{{denomination}} — {{neq}}'] + _QC_REGIME +
        ['## Actionnaires', '{{actionnaires}}', '[[si unanime]]', '## Convention unanime', '[À VÉRIFIER : effets d’une convention unanime selon le régime '
         'de constitution, pouvoirs retirés au conseil d’administration].', '[[fin]]', '## Gouvernance', '{{gouvernance}}',
         '## Transferts d’actions', '{{transferts}}', '[[si premier_refus]]', '[À COMPLÉTER : droit de premier refus — avis, prix, délais].', '[[fin]]',
         '[[si achat_vente]]', '[À COMPLÉTER : clause d’achat-vente — déclenchement, prix, paiement].', '[[fin]]', '## Sortie', '{{sortie}}',
         '[[si non_concurrence]]', '## Non-concurrence', '[À COMPLÉTER : durée, territoire, activités — à vérifier].', '[[fin]]',
         '## Règlement des différends', '{{differends}}', '', 'Fait à {{ville}}, le {{date_acte}}.'],
        _QC_REGIME_SOURCES, ('actionnaires',)),
]
TEMPLATES56120 = QC56120
_AIDE_REGIME = ('Choix explicite de l’avocat : cochez LSAQ (régime provincial) OU LCSA (régime fédéral), jamais les deux. Le régime n’est jamais déduit '
                'de l’adresse du siège ni de la langue.')
QUESTIONS.update({
    'qc_mise_en_demeure': _q({'expediteur': 'parties', 'destinataire': 'parties', 'objet': 'operation', 'faits': 'operation', 'obligation': 'obligations',
                              'montant': 'economie', 'delai_execution': 'duree', 'mode_transmission': 'conditions'},
                             {'mode_transmission': 'Mode qui permet de prouver la remise (signification, notification par moyen technologique, autre).'},
                             roles={'expediteur': 'client', 'destinataire': 'adverse'}),
    'qc_convention_honoraires': _q({'client': 'parties', 'avocat': 'parties', 'objet_mandat': 'obligations', 'services_inclus': 'obligations',
                                    'services_exclus': 'obligations', 'mode_honoraires': 'economie', 'taux_horaire': 'economie', 'forfait': 'economie',
                                    'avance': 'economie', 'debours': 'economie', 'modalites_paiement': 'economie', 'taux_interets': 'economie'},
                                   {'services_exclus': 'Ce qui n’est pas compris dans le mandat : à écrire, surtout pour un mandat à portée limitée.',
                                    'avance': 'Une avance en fidéicommis n’est jamais un paiement de facture tant qu’un transfert justifié n’est pas enregistré.'},
                                   [_signataires('fr', 'convention d’honoraires')], roles={'client': 'client'}),
    'qc_demande_introductive': _q({'tribunal': 'litiges', 'district': 'litiges', 'numero_dossier': 'litiges', 'demandeur': 'parties', 'defendeur': 'parties',
                                   'faits': 'operation', 'conclusions': 'operation', 'pieces': 'conditions'}, ia=True,
                                  roles={'demandeur': 'client', 'defendeur': 'adverse'}),
    'qc_defense': _q({'tribunal': 'litiges', 'district': 'litiges', 'numero_dossier': 'litiges', 'demandeur': 'parties', 'defendeur': 'parties',
                      'admissions': 'operation', 'denegations': 'operation', 'moyens': 'operation', 'conclusions': 'operation', 'pieces': 'conditions'},
                     ia=True, roles={'defendeur': 'client', 'demandeur': 'adverse'}),
    'qc_declaration_serment': _q({'declarant': 'parties', 'qualite': 'parties', 'faits_numerotes': 'operation'},
                                 {'faits_numerotes': 'Faits à la connaissance personnelle du déclarant, un par paragraphe numéroté.'}),
    'qc_liste_pieces': _q({'tribunal': 'litiges', 'district': 'litiges', 'numero_dossier': 'litiges', 'partie': 'parties', 'pieces': 'conditions'}),
    'qc_resolution_corporative': _q({'denomination': 'parties', 'neq': 'parties', 'organe': 'pouvoirs', 'objet_resolution': 'operation',
                                     'texte_resolution': 'operation', 'signataires': 'pouvoirs'}, {'lsaq': _AIDE_REGIME, 'lcsa': _AIDE_REGIME}),
    'qc_registre_corporatif': _q({'denomination': 'parties', 'neq': 'parties', 'registres': 'obligations', 'tenue_par': 'pouvoirs'},
                                  {'lsaq': _AIDE_REGIME, 'lcsa': _AIDE_REGIME}),
    'qc_convention_actionnaires': _q({'denomination': 'parties', 'neq': 'parties', 'actionnaires': 'parties', 'gouvernance': 'obligations',
                                      'transferts': 'obligations', 'sortie': 'duree', 'differends': 'litiges'}, {'lsaq': _AIDE_REGIME, 'lcsa': _AIDE_REGIME},
                                     [_signataires('fr', 'convention entre actionnaires')]),
})


TEMPLATES56124 = [CONTRAT_TRAVAIL]   # 5.6.124 : ensemble 5.6.108 (TEMPLATES) inchangé

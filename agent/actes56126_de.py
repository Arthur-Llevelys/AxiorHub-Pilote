"""5.6.126 : trames d'actes de droit allemand (procédure et contrats) — STRUCTURES EXPÉRIMENTALES, À L'ÉTAT DE BROUILLON.

Huit trames rédigées POUR le droit allemand, en allemand (aucune n'est la traduction d'un acte français) :
  - précontentieux et procédure civile : Zahlungsaufforderung (Mahnschreiben), Klageschrift, Klageerwiderung, Antrag auf Erlass einer
    einstweiligen Verfügung, Anlagenverzeichnis, Prozessvollmacht ;
  - contrats : Arbeitsvertrag, Gewerbemietvertrag.

Règles (mêmes que ``bibliotheque_droits56108``, lot QB) :
  - chaque trame est une STRUCTURE (sections, champs, variantes) marquée expérimentale (``trame_structure``, ``version_trame``,
    ``redaction_le``, ``relecteur`` vide) tant qu'un Rechtsanwalt ne l'a pas relue et validée dans le registre des modèles ;
  - chaque référence citée a été lue le 2026-12-18 sur la source officielle (Gesetze im Internet, par VeriActa) ; une référence non vérifiée
    n'est jamais numérotée : elle figure en « [À VÉRIFIER : …] » ;
  - aucun taux variable n'est inscrit (Basiszinssatz : mécanisme seulement, § 247 BGB) ; aucun formulaire officiel n'est reproduit
    (Mahnbescheid : la procédure en ligne est seulement décrite) ; aucun texte de formulaire commercial n'est repris ;
  - données fictives seulement.

Branchement (une ligne chacun, hors de ce module) : ``TEMPLATES`` dans ``bibliotheque5639.BUILTIN`` ; ``QUESTIONS`` dans
``bibliotheque_droits56108.QUESTIONS``.
"""
from .bibliotheque_droits56108 import _R, _q, _signataires, _t, PROCEDURE

CONTRAT = 'contrat'
VERIFIE = 'Gesetze im Internet (gesetze-im-internet.de), lu par VeriActa — vérifié le 2026-12-18'


def _src(texte):
    return '%s — %s' % (texte, VERIFIE)


def _td(ident, categorie, type_acte, matiere, titre, resume_fr, resume_de, mots, variables, clauses, texte, sources, profils=()):
    t = _t(ident, 'DE', 'de', categorie, type_acte, titre, _R(resume_fr, 'Structure (German law): ' + titre, resume_de,
                                                               'Estructura (derecho alemán): ' + titre), mots, variables, clauses, texte, sources, profils)
    t.update(territoire='DE', matiere=matiere, version_trame=1, redaction_le='2026-12-18', relecteur='', trame_structure=True,
             portee='DE — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un Rechtsanwalt ne l’a pas relue et validée')
    return t


_EINREICHUNG = ('## Einreichung', 'Vorbereitende Schriftsätze und deren Anlagen sind durch den Rechtsanwalt als elektronisches Dokument zu übermitteln; '
                'ist dies aus technischen Gründen vorübergehend nicht möglich, bleibt die Übermittlung nach den allgemeinen Vorschriften zulässig, '
                'die vorübergehende Unmöglichkeit ist glaubhaft zu machen (§ 130d ZPO). [À VÉRIFIER : sicherer Übermittlungsweg und technische '
                'Vorgaben (Dateiformat, Durchsuchbarkeit) zum Datum der Einreichung].')
_AUSSERGERICHTLICH = 'Außergerichtliche Konfliktbeilegung: [À COMPLÉTER : ob eine Mediation oder ein anderes Verfahren vorausgegangen ist und ob einem solchen Verfahren Gründe entgegenstehen].'
_EINZELRICHTER = 'Einzelrichter: [À COMPLÉTER : ob einer Entscheidung der Sache durch den Einzelrichter Gründe entgegenstehen].'
_VIDEO = 'Videoverhandlung: [À COMPLÉTER : ob gegen eine Videoverhandlung (§ 128a ZPO) Bedenken bestehen].'


DE56126 = [
    # ------------------------------------------------------------------------------------------------ außergerichtliche Zahlungsaufforderung
    _td('de_zahlungsaufforderung', PROCEDURE, 'mise-en-demeure', 'Zivil- und Handelsrecht', 'Außergerichtliche Zahlungsaufforderung (Mahnschreiben)',
        'Mise en demeure de payer de droit allemand : créance, entrée en demeure (§ 286 BGB), intérêts de retard selon le mécanisme du taux de base '
        '(§§ 247, 288 BGB), forfait de 40 euros entre professionnels, délai, suites (procédure d’injonction de payer ou action).',
        'Mahnschreiben: Forderung, Verzugseintritt (§ 286 BGB), Verzugszinsen über dem Basiszinssatz (§§ 247, 288 BGB), Pauschale, Frist, weiteres Vorgehen.',
        ('mahnschreiben', 'zahlungsaufforderung', 'mahnung', 'zahlungserinnerung', 'verzug'),
        [('absender', 'Absender (Gläubiger oder Kanzlei)', ''), ('mandant', 'Mandant (Gläubiger)', ''), ('schuldner', 'Schuldner (Name und Anschrift)', ''),
         ('aktenzeichen', 'Unser Zeichen', ''), ('forderungsgrund', 'Forderungsgrund (Vertrag, Leistung)', ''),
         ('rechnung', 'Rechnung (Nummer und Datum, Zugang beim Schuldner)', ''), ('faelligkeit', 'Fälligkeit', ''),
         ('hauptforderung', 'Offene Hauptforderung (Betrag in Euro)', ''), ('zahlungsfrist', 'Zahlungsfrist (Datum)', ''),
         ('zahlungsweg', 'Zahlungsweg (Kontoinhaber und Bankverbindung)', ''), ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('anwaltlich', 'Schreiben durch den Rechtsanwalt im Auftrag des Mandanten', True),
         ('verzug_eingetreten', 'Verzug ist bereits eingetreten (sonst begründet dieses Schreiben den Verzug)', False),
         ('unternehmergeschaeft', 'Rechtsgeschäft ohne Beteiligung eines Verbrauchers (Entgeltforderung)', False),
         ('rechtsverfolgungskosten', 'Kosten der Rechtsverfolgung als Verzugsschaden', False),
         ('mahnverfahren', 'Gerichtliches Mahnverfahren ankündigen', True), ('klage', 'Klage ankündigen', False)],
        ['# Zahlungsaufforderung', '', '{{ort}}, {{datum}}', 'Absender: {{absender}}', 'Empfänger: {{schuldner}}', 'Unser Zeichen: {{aktenzeichen}}',
         '[[si anwaltlich]]', 'Wir zeigen an, dass wir {{mandant}} anwaltlich vertreten. Eine Vollmacht ist beigefügt [À VÉRIFIER : Vollmacht im Original '
         'beifügen, damit die Mahnung nicht mangels Vollmachtsvorlage zurückgewiesen werden kann].', '[[fin]]',
         '## Forderung', 'Forderungsgrund: {{forderungsgrund}}', 'Rechnung: {{rechnung}}', 'Fälligkeit: {{faelligkeit}}',
         'Offene Hauptforderung: {{hauptforderung}}',
         '## Verzug',
         '[[si verzug_eingetreten]]',
         'Der Schuldner befindet sich bereits in Verzug seit dem [À COMPLÉTER : Datum], und zwar [À COMPLÉTER : Grund — kalendermäßig bestimmte '
         'Leistungszeit (§ 286 Abs. 2 Nr. 1 BGB), ernsthafte und endgültige Erfüllungsverweigerung (§ 286 Abs. 2 Nr. 3 BGB), frühere Mahnung '
         '(§ 286 Abs. 1 BGB) oder Ablauf von 30 Tagen nach Fälligkeit und Zugang der Rechnung (§ 286 Abs. 3 BGB; gegenüber einem Verbraucher nur, '
         'wenn die Rechnung auf diese Folge besonders hingewiesen hat)].',
         '[[sinon]]',
         'Die Forderung ist fällig. Leistet der Schuldner auf diese Mahnung nicht, kommt er durch die Mahnung in Verzug (§ 286 Abs. 1 Satz 1 BGB).',
         '[[fin]]',
         '## Verzugszinsen',
         'Eine Geldschuld ist während des Verzugs zu verzinsen (§ 288 Abs. 1 Satz 1 BGB). [[si unternehmergeschaeft]]Bei Rechtsgeschäften, an denen ein '
         'Verbraucher nicht beteiligt ist, beträgt der Zinssatz für Entgeltforderungen neun Prozentpunkte über dem Basiszinssatz (§ 288 Abs. 2 BGB).'
         '[[sinon]]Der Verzugszinssatz beträgt für das Jahr fünf Prozentpunkte über dem Basiszinssatz (§ 288 Abs. 1 Satz 2 BGB).[[fin]]',
         'Der Basiszinssatz verändert sich zum 1. Januar und 1. Juli eines jeden Jahres; die Deutsche Bundesbank gibt den geltenden Satz im '
         'Bundesanzeiger bekannt (§ 247 BGB). [À VÉRIFIER : für jeden Zinszeitraum den geltenden Basiszinssatz bei der Deutschen Bundesbank abfragen ; '
         'diese Trame enthält bewusst keinen Zinssatz].',
         '[[si unternehmergeschaeft]]', '## Verzugspauschale', 'Da der Schuldner kein Verbraucher ist, wird außerdem die Pauschale von 40 Euro geltend '
         'gemacht (§ 288 Abs. 5 Satz 1 BGB); sie wird auf einen geschuldeten Schadensersatz angerechnet, soweit der Schaden in Kosten der '
         'Rechtsverfolgung begründet ist (§ 288 Abs. 5 Satz 3 BGB).', '[[fin]]',
         '[[si rechtsverfolgungskosten]]', '## Kosten der Rechtsverfolgung', 'Die Geltendmachung eines weiteren Schadens ist nicht ausgeschlossen '
         '(§ 288 Abs. 4 BGB). [À VÉRIFIER : Erstattungsfähigkeit der Anwaltskosten — Verzug muss bereits vor der Beauftragung bestanden haben ; '
         'Berechnung nach dem anwaltlichen Vergütungsrecht].', '[[fin]]',
         '## Zahlungsaufforderung', 'Wir fordern Sie auf, den Betrag von {{hauptforderung}} zuzüglich der Verzugszinsen[[si unternehmergeschaeft]] und der '
         'Pauschale[[fin]] bis zum {{zahlungsfrist}} zu zahlen an: {{zahlungsweg}}.',
         '## Weiteres Vorgehen',
         '[[si mahnverfahren]]',
         'Nach fruchtlosem Ablauf der Frist wird ohne weitere Ankündigung das gerichtliche Mahnverfahren eingeleitet (§§ 688 ff. ZPO). Es findet nicht '
         'statt, wenn die Geltendmachung des Anspruchs von einer noch nicht erbrachten Gegenleistung abhängig ist (§ 688 Abs. 2 Nr. 2 ZPO). Der Antrag '
         'auf Erlass eines Mahnbescheids wird über das amtliche Online-Mahnverfahren der Länder gestellt [À VÉRIFIER : zuständiges zentrales '
         'Mahngericht und für Rechtsanwälte vorgeschriebene Einreichungsform zum Datum des Antrags].',
         '[[fin]]',
         '[[si klage]]', 'Nach fruchtlosem Ablauf der Frist werden wir unserem Mandanten empfehlen, Klage zu erheben.', '[[fin]]',
         '', 'Mit freundlichen Grüßen', '{{absender}}'],
        [_src('Bürgerliches Gesetzbuch (BGB), §§ 247, 286, 288'), _src('Zivilprozessordnung (ZPO), § 688'),
         'Online-Mahnverfahren der Länder (zentrale Mahngerichte) — à vérifier à la date du Mahnantrag'],
        ('Gläubiger', 'Schuldner')),
    # ------------------------------------------------------------------------------------------------ Klageschrift
    _td('de_klageschrift', PROCEDURE, 'demande-introductive-instance', 'Zivilprozess', 'Klageschrift (erster Rechtszug)',
        'Requête introductive d’instance civile de droit allemand : désignation des parties et du tribunal, objet et cause, demande déterminée '
        '(§ 253 ZPO), compétence Amtsgericht ou Landgericht (seuil de 10 000 euros, §§ 23, 71 GVG), ministère d’avocat (§ 78 ZPO), dépôt '
        'électronique obligatoire (§ 130d ZPO), pièces K 1 ff.',
        'Klageschrift: Parteien und Gericht, Gegenstand und Grund des Anspruchs, bestimmter Antrag (§ 253 ZPO), Zuständigkeit (§§ 23, 71 GVG), '
        'Anwaltszwang (§ 78 ZPO), elektronische Einreichung (§ 130d ZPO).',
        ('klageschrift', 'klage', 'klageerhebung', 'zivilklage', 'leistungsklage'),
        [('gericht', 'Gericht (Amtsgericht oder Landgericht, Ort)', ''), ('klaeger', 'Kläger (Name oder Firma, Anschrift, Vertreter)', ''),
         ('beklagter', 'Beklagter (Name oder Firma, ladungsfähige Anschrift, Vertreter)', ''),
         ('prozessbevollmaechtigter', 'Prozessbevollmächtigter (Rechtsanwalt, Kanzlei)', ''), ('streitgegenstand', 'Wegen (Kurzbezeichnung)', ''),
         ('streitwert', 'Vorläufiger Streitwert', ''), ('antraege', 'Anträge (bestimmt, nummeriert)', ''),
         ('sachverhalt', 'Sachverhalt (nummerierte Absätze mit Beweisangeboten)', ''), ('anlagen', 'Anlagen (K 1 — Bezeichnung — Datum)', ''),
         ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('landgericht', 'Klage zum Landgericht (sonst Amtsgericht)', False), ('zinsen', 'Zinsen werden verlangt', True),
         ('versaeumnisurteil', 'Antrag auf Versäumnisurteil im schriftlichen Vorverfahren', True),
         ('streitwertangabe', 'Streitgegenstand ist keine bestimmte Geldsumme (Wertangabe für die Zuständigkeit)', False)],
        ['An das', '{{gericht}}', '', '# Klage', '', 'In dem Rechtsstreit', '{{klaeger}}', '— Kläger —',
         'Prozessbevollmächtigte: {{prozessbevollmaechtigter}}', 'gegen', '{{beklagter}}', '— Beklagter —', 'wegen {{streitgegenstand}}',
         'Vorläufiger Streitwert: {{streitwert}}', '',
         'Namens und in Vollmacht des Klägers erheben wir Klage und werden beantragen:', '{{antraege}}',
         '[[si versaeumnisurteil]]', 'Für den Fall, dass das schriftliche Vorverfahren angeordnet wird und der Beklagte seine Verteidigungsbereitschaft '
         'nicht rechtzeitig anzeigt, wird bereits jetzt der Erlass eines Versäumnisurteils beantragt [À VÉRIFIER : Voraussetzungen und Fundstelle '
         'des Versäumnisurteils im schriftlichen Vorverfahren].', '[[fin]]',
         '## Zuständigkeit',
         '[[si landgericht]]',
         'Das Landgericht ist sachlich zuständig, da der Streitgegenstand die Summe von zehntausend Euro übersteigt oder der Rechtsstreit ohne Rücksicht '
         'auf den Streitwert den Landgerichten zugewiesen ist (§ 23 Nr. 1, § 71 Abs. 1 und 2 GVG).',
         'Vor dem Landgericht müssen sich die Parteien durch einen Rechtsanwalt vertreten lassen (§ 78 Abs. 1 Satz 1 ZPO).',
         '[[sinon]]',
         'Das Amtsgericht ist sachlich zuständig, da der Streitgegenstand die Summe von zehntausend Euro nicht übersteigt (§ 23 Nr. 1 GVG) oder eine '
         'streitwertunabhängige Zuweisung besteht (§ 23 Nr. 2 GVG).',
         '[[fin]]',
         '[À VÉRIFIER : Wertgrenze des § 23 Nr. 1 GVG zum Datum der Klageerhebung (geltende Fassung am 2026-12-18 : zehntausend Euro) und '
         'Übergangsrecht für vor der Anhebung anhängige Sachen ; ausschließliche Zuständigkeiten nach § 23 Nr. 2 und § 71 Abs. 2 GVG].',
         'Örtliche Zuständigkeit: [À COMPLÉTER : Gerichtsstand und Begründung].',
         '[[si streitwertangabe]]', 'Wert des Streitgegenstandes: {{streitwert}} [À COMPLÉTER : Begründung der Wertangabe] (§ 253 Abs. 3 Nr. 2 ZPO).', '[[fin]]',
         '## Sachverhalt', '{{sachverhalt}}',
         'Beweis: [À COMPLÉTER : Beweisangebot zu jeder bestrittenen oder voraussichtlich bestrittenen Tatsache — Urkunde (Anlage K …), Zeuge, '
         'Sachverständiger, Augenschein, Parteivernehmung].',
         '## Rechtliche Würdigung', '[À COMPLÉTER : Anspruchsgrundlage, Tatbestandsmerkmale und mögliche Einwendungen ; jede Norm zum Datum der Klage an '
         'der amtlichen Quelle geprüft].',
         '[[si zinsen]]', '## Zinsen', '[À COMPLÉTER : Zinsbeginn und Zinssatz — fünf oder neun Prozentpunkte über dem Basiszinssatz (§ 288 Abs. 1 '
         'und 2 BGB) ; der Basiszinssatz ist veränderlich (§ 247 BGB) und wird im Antrag nicht als fester Satz angegeben].', '[[fin]]',
         '## Angaben nach § 253 Abs. 3 ZPO', _AUSSERGERICHTLICH, _EINZELRICHTER, _VIDEO,
         '## Anlagen', 'Die in Bezug genommenen Urkunden, die sich in den Händen des Klägers befinden, werden in Abschrift als Anlagen K 1 ff. beigefügt '
         '(§ 131 Abs. 1 ZPO).', '{{anlagen}}',
         _EINREICHUNG[0], _EINREICHUNG[1] + ' Bei elektronischer Einreichung bedarf es keiner Beifügung von Abschriften (§ 253 Abs. 5 Satz 2 ZPO).',
         '[À VÉRIFIER : Vorschuss der Gerichtsgebühren und dessen Berechnung zum Datum der Einreichung].',
         '', '{{ort}}, den {{datum}}', '{{prozessbevollmaechtigter}}', 'Rechtsanwalt'],
        [_src('Zivilprozessordnung (ZPO), §§ 78, 128a, 130d, 131, 253'),
         _src('Gerichtsverfassungsgesetz (GVG), §§ 23, 71 — Fassung zuletzt geändert durch Art. 3 G v. 30.11.2026'),
         _src('Bürgerliches Gesetzbuch (BGB), §§ 247, 288')],
        ('Kläger', 'Beklagter')),
    # ------------------------------------------------------------------------------------------------ Klageerwiderung
    _td('de_klageerwiderung', PROCEDURE, 'defense', 'Zivilprozess', 'Klageerwiderung',
        'Mémoire en défense de droit allemand : demande de rejet, délai de réponse (au moins deux semaines, § 277 ZPO), contestation des faits, '
        'moyens et exceptions, compensation, demande reconventionnelle, indications sur le juge unique et l’audience par vidéo, pièces B 1 ff.',
        'Klageerwiderung: Klageabweisungsantrag, Erwiderungsfrist (§ 277 ZPO), Bestreiten, Einwendungen und Einreden, Aufrechnung, Widerklage, '
        'Angaben zu Einzelrichter und Videoverhandlung, Anlagen B 1 ff.',
        ('klageerwiderung', 'erwiderung', 'klageabweisung', 'verteidigung'),
        [('gericht', 'Gericht', ''), ('aktenzeichen', 'Aktenzeichen des Gerichts', ''), ('klaeger', 'Kläger', ''), ('beklagter', 'Beklagter', ''),
         ('prozessbevollmaechtigter', 'Prozessbevollmächtigter des Beklagten', ''), ('antraege', 'Anträge', 'Die Klage wird abgewiesen.'),
         ('erwiderungsfrist', 'Erwiderungsfrist laut gerichtlicher Verfügung', ''), ('bestreiten', 'Bestrittene Tatsachen (mit Bezug auf die Klageschrift)', ''),
         ('einwendungen', 'Einwendungen und Einreden', ''), ('anlagen', 'Anlagen (B 1 — Bezeichnung — Datum)', ''), ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('zulaessigkeitsruege', 'Rüge der Zuständigkeit oder anderer Zulässigkeitsmängel', False), ('verjaehrung', 'Einrede der Verjährung', False),
         ('aufrechnung', 'Hilfsaufrechnung mit einer Gegenforderung', False), ('widerklage', 'Widerklage', False)],
        ['An das', '{{gericht}}', 'Aktenzeichen: {{aktenzeichen}}', '', 'In dem Rechtsstreit', '{{klaeger}} ./. {{beklagter}}', '# Klageerwiderung', '',
         'Wir zeigen an, dass wir den Beklagten vertreten ({{prozessbevollmaechtigter}}), und werden beantragen:', '{{antraege}}',
         '## Frist', 'Frist zur Klageerwiderung: {{erwiderungsfrist}}. Die Frist zur schriftlichen Klageerwiderung beträgt mindestens zwei Wochen '
         '(§ 277 Abs. 3 ZPO). [À VÉRIFIER : Fristende im Fristenkalender eingetragen ; Verlängerung vor Fristablauf beantragt, falls nötig].',
         'Der Beklagte bringt seine Verteidigungsmittel vor, soweit es nach der Prozesslage einer sorgfältigen und auf Förderung des Verfahrens bedachten '
         'Prozessführung entspricht (§ 277 Abs. 1 Satz 1 ZPO).',
         '[[si zulaessigkeitsruege]]', '## Zulässigkeit', '[À COMPLÉTER : Rüge der Zuständigkeit oder anderer Zulässigkeitsmängel ; Zeitpunkt der Rüge '
         'prüfen].', '[[fin]]',
         '## Erwiderung auf den Klagevortrag', 'Bestritten wird: {{bestreiten}}', '[À COMPLÉTER : Stellungnahme zu jeder Tatsachenbehauptung der '
         'Klageschrift, mit eigenem Vortrag und Beweisangeboten ; Erklärung mit Nichtwissen nur, soweit zulässig].',
         '## Einwendungen und Einreden', '{{einwendungen}}',
         '[[si verjaehrung]]', 'Der Beklagte erhebt die Einrede der Verjährung. [À VÉRIFIER : maßgebliche Verjährungsfrist, Beginn und Hemmung].', '[[fin]]',
         '[[si aufrechnung]]', 'Hilfsweise erklärt der Beklagte die Aufrechnung mit folgender Gegenforderung: [À COMPLÉTER : Gegenforderung, Höhe, '
         'Grundlage].', '[[fin]]',
         '[[si widerklage]]', '## Widerklage', '[À COMPLÉTER : Widerklageantrag, Sachverhalt, Zuständigkeit und Streitwert].', '[[fin]]',
         '## Angaben nach § 277 Abs. 1 Satz 2 ZPO', _EINZELRICHTER, _VIDEO,
         '## Anlagen', 'Anlagen des Beklagten (B 1 ff., fortlaufend):', '{{anlagen}}',
         _EINREICHUNG[0], _EINREICHUNG[1],
         '', '{{ort}}, den {{datum}}', '{{prozessbevollmaechtigter}}', 'Rechtsanwalt'],
        [_src('Zivilprozessordnung (ZPO), §§ 128a, 130d, 277')], ('Beklagter', 'Kläger')),
    # ------------------------------------------------------------------------------------------------ einstweilige Verfügung
    _td('de_einstweilige_verfuegung', PROCEDURE, 'requete-refere', 'Zivilprozess (Eilverfahren)', 'Antrag auf Erlass einer einstweiligen Verfügung',
        'Demande de mesure provisoire de droit allemand (référé) : demande, compétence du juge du fond (§ 937 ZPO), droit à protéger, motif '
        '(sauvegarde § 935 ZPO ou réglementation provisoire § 940 ZPO), vraisemblance par tous moyens dont la déclaration sur l’honneur (§ 294 ZPO), '
        'urgence, mise en demeure préalable.',
        'Antrag auf einstweilige Verfügung: Antrag, Gericht der Hauptsache (§ 937 ZPO), Verfügungsanspruch, Verfügungsgrund (§§ 935, 940 ZPO), '
        'Glaubhaftmachung (§ 294 ZPO), Dringlichkeit, Abmahnung.',
        ('einstweilige verfügung', 'eilantrag', 'verfügungsantrag', 'eilverfahren', 'unterlassungsverfügung'),
        [('gericht', 'Gericht der Hauptsache', ''), ('antragsteller', 'Antragsteller', ''), ('antragsgegner', 'Antragsgegner', ''),
         ('prozessbevollmaechtigter', 'Verfahrensbevollmächtigter des Antragstellers', ''), ('streitgegenstand', 'Wegen (Kurzbezeichnung)', ''),
         ('streitwert', 'Vorläufiger Streitwert', ''), ('antraege', 'Anträge (genaue Fassung der begehrten Anordnung)', ''),
         ('verfuegungsanspruch', 'Verfügungsanspruch (Sachverhalt und Anspruchsgrundlage)', ''),
         ('verfuegungsgrund', 'Verfügungsgrund (Eilbedürftigkeit, Zeitpunkt der Kenntnis)', ''),
         ('glaubhaftmachung', 'Mittel der Glaubhaftmachung (eidesstattliche Versicherung, Urkunden)', ''),
         ('anlagen', 'Anlagen (Bezeichnung — Datum)', ''), ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('ohne_muendliche_verhandlung', 'Entscheidung ohne mündliche Verhandlung beantragen (dringender Fall)', True),
         ('regelungsverfuegung', 'Regelungsverfügung (§ 940 ZPO) statt Sicherungsverfügung (§ 935 ZPO)', False),
         ('abmahnung', 'Vorgerichtliche Abmahnung erfolgt', True), ('schutzschrift', 'Schutzschrift des Antragsgegners möglich', False)],
        ['An das', '{{gericht}}', '', '# Antrag auf Erlass einer einstweiligen Verfügung', '', 'In der Sache', '{{antragsteller}}', '— Antragsteller —',
         'Verfahrensbevollmächtigte: {{prozessbevollmaechtigter}}', 'gegen', '{{antragsgegner}}', '— Antragsgegner —', 'wegen {{streitgegenstand}}',
         'Vorläufiger Streitwert: {{streitwert}}', '',
         'Namens und in Vollmacht des Antragstellers beantragen wir[[si ohne_muendliche_verhandlung]] — wegen der Dringlichkeit ohne mündliche Verhandlung '
         '(§ 937 Abs. 2 ZPO) —[[fin]] den Erlass folgender einstweiliger Verfügung:', '{{antraege}}',
         '## Zuständigkeit', 'Für den Erlass einstweiliger Verfügungen ist das Gericht der Hauptsache zuständig (§ 937 Abs. 1 ZPO). [À VÉRIFIER : '
         'sachliche Zuständigkeit nach dem Wert und ausschließliche Zuweisungen (§§ 23, 71 GVG) ; Vertretungserfordernis, da das Gesuch auch vor der '
         'Geschäftsstelle zu Protokoll erklärt werden kann (§ 920 Abs. 3 ZPO)].',
         '## Verfügungsanspruch', '{{verfuegungsanspruch}}',
         '## Verfügungsgrund',
         '[[si regelungsverfuegung]]',
         'Die Regelung eines einstweiligen Zustandes in Bezug auf das streitige Rechtsverhältnis erscheint nötig, insbesondere zur Abwendung wesentlicher '
         'Nachteile (§ 940 ZPO).',
         '[[sinon]]',
         'Es ist zu besorgen, dass durch eine Veränderung des bestehenden Zustandes die Verwirklichung des Rechts des Antragstellers vereitelt oder '
         'wesentlich erschwert werden könnte (§ 935 ZPO).',
         '[[fin]]',
         '{{verfuegungsgrund}}', '[À VÉRIFIER : Dringlichkeit — Zeitraum seit Kenntnis der Rechtsverletzung ; zu langes Zuwarten kann die Dringlichkeit '
         'widerlegen ; im jeweiligen Gerichtsbezirk übliche Fristen prüfen].',
         '## Glaubhaftmachung', 'Anspruch und Verfügungsgrund werden glaubhaft gemacht [À VÉRIFIER : Glaubhaftmachungslast im Verfügungsverfahren, '
         'entsprechend § 920 Abs. 2 ZPO]. Wer eine tatsächliche Behauptung glaubhaft zu machen hat, kann sich aller Beweismittel bedienen, auch der '
         'Versicherung an Eides statt ; eine Beweisaufnahme, die nicht sofort erfolgen kann, ist unstatthaft (§ 294 ZPO).',
         'Mittel der Glaubhaftmachung: {{glaubhaftmachung}}',
         '[[si abmahnung]]', '## Vorgerichtliche Abmahnung', '[À COMPLÉTER : Datum der Abmahnung, gesetzte Frist und Reaktion des Antragsgegners, mit '
         'Anlage].', '[[fin]]',
         '[[si schutzschrift]]', '## Schutzschrift', '[À VÉRIFIER : Einreichung einer Schutzschrift durch den Antragsgegner im zentralen '
         'Schutzschriftenregister ; Vortrag dazu, falls bekannt].', '[[fin]]',
         '## Anlagen', 'Anlagen (Bezeichnung nach der Übung des Gerichts, etwa AS 1 ff.):', '{{anlagen}}',
         _EINREICHUNG[0], _EINREICHUNG[1],
         '', '{{ort}}, den {{datum}}', '{{prozessbevollmaechtigter}}', 'Rechtsanwalt'],
        [_src('Zivilprozessordnung (ZPO), §§ 130d, 294, 920, 935, 937, 940'), _src('Gerichtsverfassungsgesetz (GVG), §§ 23, 71')],
        ('Antragsteller', 'Antragsgegner')),
    # ------------------------------------------------------------------------------------------------ Anlagenverzeichnis
    _td('de_anlagenverzeichnis', PROCEDURE, 'liste-pieces', 'Zivilprozess', 'Anlagenverzeichnis',
        'Bordereau de pièces de droit allemand : numérotation K 1 ff. (demandeur) ou B 1 ff. (défendeur), continue d’un mémoire à l’autre ; '
        'copie des actes invoqués ou extrait suffisant (§ 131 ZPO) ; transmission électronique (§ 130d ZPO).',
        'Anlagenverzeichnis: Anlagen K 1 ff. oder B 1 ff., fortlaufend über alle Schriftsätze ; Abschrift oder Auszug (§ 131 ZPO) ; elektronische '
        'Übermittlung (§ 130d ZPO).',
        ('anlagenverzeichnis', 'anlagenkonvolut', 'verzeichnis der anlagen'),
        [('gericht', 'Gericht', ''), ('aktenzeichen', 'Aktenzeichen', ''), ('rechtsstreit', 'Rechtsstreit (Kurzrubrum)', ''),
         ('schriftsatz', 'Zugehöriger Schriftsatz (Art und Datum)', ''), ('anlagen', 'Anlagen (Nummer — Bezeichnung — Datum — Fundstelle im Schriftsatz)', ''),
         ('datum', 'Datum', '')],
        [('klaegerseite', 'Anlagen der Klägerseite (K), sonst der Beklagtenseite (B)', True),
         ('fortsetzung', 'Fortsetzung einer bereits begonnenen Nummerierung', False)],
        ['# Anlagenverzeichnis', '', 'Gericht: {{gericht}}', 'Aktenzeichen: {{aktenzeichen}}', 'In dem Rechtsstreit {{rechtsstreit}}',
         'zum Schriftsatz: {{schriftsatz}}',
         'Bezeichnung: [[si klaegerseite]]Anlagen der Klägerseite K 1, K 2 usw.[[sinon]]Anlagen der Beklagtenseite B 1, B 2 usw.[[fin]], fortlaufend über '
         'alle Schriftsätze des Verfahrens.',
         '[[si fortsetzung]]', 'Die Nummerierung setzt die bisherigen Anlagen fort ab Nummer [À COMPLÉTER].', '[[fin]]',
         '## Anlagen', '{{anlagen}}',
         '## Hinweise', 'Beizufügen sind die in den Händen der Partei befindlichen Urkunden, auf die im Schriftsatz Bezug genommen wird, in Abschrift ; '
         'kommen nur einzelne Teile in Betracht, genügt ein Auszug mit Eingang, zur Sache gehörender Stelle, Schluss, Datum und Unterschrift ; sind '
         'Urkunden dem Gegner bereits bekannt oder von bedeutendem Umfang, genügt ihre genaue Bezeichnung mit dem Erbieten, Einsicht zu gewähren '
         '(§ 131 ZPO).',
         'Die Anlagen werden mit dem Schriftsatz als elektronische Dokumente übermittelt (§ 130d ZPO). [À VÉRIFIER : Dateiformat und Dateibenennung '
         'nach den technischen Vorgaben zum Datum der Einreichung].',
         '', 'Stand: {{datum}}'],
        [_src('Zivilprozessordnung (ZPO), §§ 130d, 131')], ('Partei',)),
    # ------------------------------------------------------------------------------------------------ Prozessvollmacht
    _td('de_prozessvollmacht', PROCEDURE, 'pouvoir', 'Zivilprozess', 'Prozessvollmacht',
        'Pouvoir de représentation en justice de droit allemand : étendue légale (§ 81 ZPO), options (encaissement, sous-délégation, transaction), '
        'dépôt écrit au dossier du tribunal, régularisation possible (§ 80 ZPO), défaut de pouvoir relevé d’office sauf avocat (§ 88 ZPO).',
        'Prozessvollmacht: Umfang (§ 81 ZPO), Geldempfang, Untervollmacht, Einreichung zu den Gerichtsakten (§ 80 ZPO), Mangel der Vollmacht (§ 88 ZPO).',
        ('prozessvollmacht', 'vollmacht', 'anwaltsvollmacht', 'mandatsvollmacht'),
        [('vollmachtgeber', 'Vollmachtgeber (Name oder Firma, Anschrift)', ''), ('bevollmaechtigte', 'Bevollmächtigte (Rechtsanwälte, Kanzlei)', ''),
         ('angelegenheit', 'Angelegenheit (Gegner, Gegenstand, Gericht und Aktenzeichen, soweit bekannt)', ''), ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('juristische_person', 'Vollmachtgeber ist eine juristische Person oder Gesellschaft', False),
         ('geldempfang', 'Befugnis zur Empfangnahme von Geldern, Wertsachen und Urkunden', True),
         ('untervollmacht', 'Befugnis zur Erteilung von Untervollmacht', True), ('aussergerichtlich', 'Auch außergerichtliche Vertretung', True)],
        ['# Prozessvollmacht', '', 'Hiermit erteilt {{vollmachtgeber}}', 'Vollmacht an {{bevollmaechtigte}}', 'in Sachen {{angelegenheit}}.',
         '## Umfang', 'Die Prozessvollmacht ermächtigt zu allen den Rechtsstreit betreffenden Prozesshandlungen, einschließlich derjenigen, die durch '
         'eine Widerklage, eine Wiederaufnahme des Verfahrens, eine Gehörsrüge und die Zwangsvollstreckung veranlasst werden ; zur Bestellung eines '
         'Vertreters und eines Bevollmächtigten für die höheren Instanzen ; zur Beseitigung des Rechtsstreits durch Vergleich, Verzicht oder '
         'Anerkenntnis ; zur Empfangnahme der vom Gegner oder aus der Staatskasse zu erstattenden Kosten (§ 81 ZPO).',
         '[[si aussergerichtlich]]', 'Die Vollmacht umfasst auch die außergerichtliche Vertretung in dieser Angelegenheit, einschließlich der Abgabe und '
         'Entgegennahme von Erklärungen.', '[[fin]]',
         '[[si geldempfang]]', 'Die Bevollmächtigten sind befugt, Gelder, Wertsachen und Urkunden, insbesondere den Streitgegenstand, in Empfang zu '
         'nehmen.', '[[fin]]',
         '[[si untervollmacht]]', 'Die Bevollmächtigten sind befugt, Untervollmacht zu erteilen.', '[[fin]]',
         '[[si juristische_person]]', '## Vertretung des Vollmachtgebers', 'Unterzeichnet für den Vollmachtgeber: [À COMPLÉTER : Name und Funktion der '
         'vertretungsberechtigten Person ; aktueller Registerauszug].', '[[fin]]',
         '## Vorlage bei Gericht', 'Die Vollmacht ist schriftlich zu den Gerichtsakten einzureichen ; sie kann nachgereicht werden, wofür das Gericht eine '
         'Frist bestimmen kann (§ 80 ZPO). Der Mangel der Vollmacht kann vom Gegner in jeder Lage des Rechtsstreits gerügt werden ; von Amts wegen '
         'berücksichtigt ihn das Gericht nur, wenn nicht ein Rechtsanwalt als Bevollmächtigter auftritt (§ 88 ZPO). [À VÉRIFIER : Form der '
         'Einreichung bei elektronischer Übermittlung].',
         '', '{{ort}}, {{datum}}', 'Unterschrift des Vollmachtgebers: [À COMPLÉTER]'],
        [_src('Zivilprozessordnung (ZPO), §§ 80, 81, 88')], ('Vollmachtgeber',)),
    # ------------------------------------------------------------------------------------------------ Arbeitsvertrag
    _td('de_arbeitsvertrag', CONTRAT, 'contrat-travail', 'Arbeitsrecht', 'Arbeitsvertrag',
        'Contrat de travail de droit allemand : mentions exigées par la loi sur la preuve des conditions de travail (NachwG § 2, réforme 2022 et '
        'forme texte admise depuis 2025 sauf secteurs exclus), CDD et forme écrite (TzBfG § 14), période d’essai et préavis (BGB § 622), forme '
        'écrite du licenciement (BGB § 623), délai d’action de trois semaines (KSchG § 4), congé minimal (BUrlG § 3).',
        'Arbeitsvertrag: Angaben nach § 2 NachwG (einschließlich Textform seit 2025 mit Ausnahmen), Befristung (§ 14 TzBfG), Probezeit und '
        'Kündigungsfristen (§ 622 BGB), Schriftform der Kündigung (§ 623 BGB), Klagefrist (§ 4 KSchG), Mindesturlaub (§ 3 BUrlG).',
        ('arbeitsvertrag', 'anstellungsvertrag', 'befristeter arbeitsvertrag', 'unbefristeter arbeitsvertrag', 'nachweisgesetz'),
        [('arbeitgeber', 'Arbeitgeber (Name oder Firma, Anschrift)', ''), ('arbeitgeber_vertreter', 'Vertreten durch', ''),
         ('arbeitnehmer', 'Arbeitnehmer (Name, Anschrift)', ''), ('beginn', 'Beginn des Arbeitsverhältnisses', ''),
         ('befristung_ende', 'Enddatum oder vorhersehbare Dauer (bei Befristung)', ''), ('befristungsgrund', 'Befristungsgrund oder sachgrundlose Befristung', ''),
         ('probezeit', 'Dauer der Probezeit', ''), ('taetigkeit', 'Tätigkeit (kurze Charakterisierung)', ''), ('arbeitsort', 'Arbeitsort', ''),
         ('arbeitszeit', 'Vereinbarte Arbeitszeit', ''), ('ueberstunden', 'Voraussetzungen der Anordnung von Überstunden', ''),
         ('verguetung', 'Zusammensetzung und Höhe des Arbeitsentgelts (Bestandteile getrennt)', ''),
         ('auszahlung', 'Fälligkeit und Art der Auszahlung', ''), ('urlaub', 'Dauer des jährlichen Erholungsurlaubs', ''),
         ('kollektivregelungen', 'Anwendbare Tarifverträge, Betriebs- oder Dienstvereinbarungen', ''), ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('befristet', 'Befristetes Arbeitsverhältnis', False), ('probezeit_vereinbart', 'Probezeit', True),
         ('schichtarbeit', 'Schichtarbeit', False), ('ueberstunden_anordnung', 'Anordnung von Überstunden möglich', False),
         ('arbeit_auf_abruf', 'Arbeit auf Abruf', False), ('fortbildung', 'Anspruch auf vom Arbeitgeber bereitgestellte Fortbildung', False),
         ('altersversorgung', 'Betriebliche Altersversorgung über einen Versorgungsträger', False),
         ('kollektiv', 'Tarifverträge oder Betriebsvereinbarungen anwendbar', False),
         ('ausland', 'Tätigkeit länger als vier aufeinanderfolgende Wochen im Ausland', False),
         ('verschwiegenheit', 'Verschwiegenheitspflicht', True), ('wettbewerbsverbot', 'Nachvertragliches Wettbewerbsverbot', False),
         ('textform', 'Vertrag wird in Textform übermittelt (statt unterzeichneter Ausfertigung)', False)],
        ['# Arbeitsvertrag', '', 'zwischen', '{{arbeitgeber}}, vertreten durch {{arbeitgeber_vertreter}}', '— Arbeitgeber —', 'und', '{{arbeitnehmer}}',
         '— Arbeitnehmer —',
         '## Beginn und Dauer', 'Das Arbeitsverhältnis beginnt am {{beginn}}.',
         '[[si befristet]]',
         'Es ist befristet: {{befristung_ende}}. Befristungsgrund: {{befristungsgrund}}. Die Befristung ist zulässig, wenn sie durch einen sachlichen '
         'Grund gerechtfertigt ist (§ 14 Abs. 1 TzBfG) ; ohne Sachgrund nur in den Grenzen des § 14 Abs. 2, 2a oder 3 TzBfG. Die Befristung bedarf zu '
         'ihrer Wirksamkeit der Schriftform (§ 14 Abs. 4 TzBfG). [À VÉRIFIER : Unterzeichnung durch beide Parteien vor Arbeitsaufnahme ; Vorbeschäftigung '
         'beim selben Arbeitgeber bei sachgrundloser Befristung].',
         '[[sinon]]',
         'Es wird auf unbestimmte Zeit geschlossen.',
         '[[fin]]',
         '[[si probezeit_vereinbart]]', '## Probezeit', 'Probezeit: {{probezeit}}. Während einer vereinbarten Probezeit, längstens für die Dauer von sechs '
         'Monaten, kann das Arbeitsverhältnis mit einer Frist von zwei Wochen gekündigt werden (§ 622 Abs. 3 BGB).', '[[fin]]',
         '## Tätigkeit und Arbeitsort', 'Tätigkeit: {{taetigkeit}}', 'Arbeitsort: {{arbeitsort}} [À COMPLÉTER : gegebenenfalls Hinweis, dass der '
         'Arbeitnehmer an verschiedenen Orten beschäftigt werden oder seinen Arbeitsort frei wählen kann].',
         '## Arbeitszeit', '{{arbeitszeit}}', 'Ruhepausen und Ruhezeiten: [À COMPLÉTER].',
         '[[si schichtarbeit]]', 'Schichtsystem, Schichtrhythmus und Voraussetzungen für Schichtänderungen: [À COMPLÉTER].', '[[fin]]',
         '[[si ueberstunden_anordnung]]', 'Überstunden können unter folgenden Voraussetzungen angeordnet werden: {{ueberstunden}}.', '[[fin]]',
         '[[si arbeit_auf_abruf]]', 'Arbeit auf Abruf: [À COMPLÉTER : Vereinbarung der Arbeitsleistung entsprechend dem Arbeitsanfall, Zahl der mindestens '
         'zu vergütenden Stunden, Referenztage und Referenzstunden, Frist für die Mitteilung der Lage der Arbeitszeit].', '[[fin]]',
         '## Vergütung', '{{verguetung}}', 'Fälligkeit und Art der Auszahlung: {{auszahlung}}.',
         'Vergütung von Überstunden, Zuschläge, Zulagen, Prämien, Sonderzahlungen und andere Bestandteile sind jeweils getrennt anzugeben. '
         '[À VÉRIFIER : Einhaltung des zum Beginn geltenden gesetzlichen Mindestlohns und etwaiger tariflicher Entgelte].',
         '## Urlaub', 'Der Arbeitnehmer erhält jährlich {{urlaub}} Erholungsurlaub. Der gesetzliche Urlaub beträgt jährlich mindestens 24 Werktage '
         '(§ 3 Abs. 1 BUrlG).',
         '[[si fortbildung]]', '## Fortbildung', '[À COMPLÉTER : Anspruch auf vom Arbeitgeber bereitgestellte Fortbildung].', '[[fin]]',
         '[[si altersversorgung]]', '## Betriebliche Altersversorgung', 'Versorgungsträger: [À COMPLÉTER : Name und Anschrift].', '[[fin]]',
         '## Beendigung', 'Die Kündigung bedarf zu ihrer Wirksamkeit der Schriftform ; die elektronische Form ist ausgeschlossen (§ 623 BGB).',
         'Kündigungsfrist: vier Wochen zum Fünfzehnten oder zum Ende eines Kalendermonats (§ 622 Abs. 1 BGB) ; für eine Kündigung durch den '
         'Arbeitgeber verlängert sich die Frist mit der Dauer des Arbeitsverhältnisses (§ 622 Abs. 2 BGB). Für die Kündigung durch den Arbeitnehmer '
         'darf keine längere Frist vereinbart werden als für die Kündigung durch den Arbeitgeber (§ 622 Abs. 6 BGB).',
         'Will der Arbeitnehmer geltend machen, dass eine Kündigung sozial ungerechtfertigt oder aus anderen Gründen rechtsunwirksam ist, muss er '
         'innerhalb von drei Wochen nach Zugang der schriftlichen Kündigung Klage beim Arbeitsgericht erheben (§ 4 Satz 1 KSchG).',
         '## Anwendbare Kollektivregelungen',
         '[[si kollektiv]]', 'Auf das Arbeitsverhältnis finden Anwendung: {{kollektivregelungen}}.',
         '[[sinon]]', 'Tarifverträge, Betriebs- oder Dienstvereinbarungen: [À COMPLÉTER : allgemeiner Hinweis oder Angabe, dass keine anwendbar sind].',
         '[[fin]]',
         '[[si ausland]]', '## Tätigkeit im Ausland', 'Vor der Abreise sind zusätzlich anzugeben: Land und geplante Dauer, Währung der Entlohnung, mit dem '
         'Auslandsaufenthalt verbundene Geld- oder Sachleistungen, Rückkehr und deren Bedingungen (§ 2 Abs. 2 NachwG) ; bei einer Entsendung im Sinne '
         'der Entsenderichtlinie außerdem die Angaben nach § 2 Abs. 3 NachwG: [À COMPLÉTER].', '[[fin]]',
         '[[si verschwiegenheit]]', '## Verschwiegenheit', '[À COMPLÉTER : Verschwiegenheit über Betriebs- und Geschäftsgeheimnisse während und nach dem '
         'Arbeitsverhältnis].', '[[fin]]',
         '[[si wettbewerbsverbot]]', '## Nachvertragliches Wettbewerbsverbot', '[À VÉRIFIER : Wirksamkeitsvoraussetzungen nach den handelsrechtlichen '
         'Vorschriften über das Wettbewerbsverbot, insbesondere Form, Höchstdauer und Karenzentschädigung].', '[[fin]]',
         '## Nachweis der wesentlichen Vertragsbedingungen',
         'Dieser Vertrag enthält die Angaben nach § 2 Abs. 1 Satz 7 NachwG ; enthält er sie vollständig, entfällt die gesonderte Niederschrift '
         '(§ 2 Abs. 5 NachwG).',
         '[[si textform]]',
         'Der Vertrag wird in Textform übermittelt: das Dokument ist für den Arbeitnehmer zugänglich, kann gespeichert und ausgedruckt werden, und der '
         'Arbeitnehmer wird bei der Übermittlung aufgefordert, einen Empfangsnachweis zu erteilen (§ 2 Abs. 1 Satz 2 NachwG). Auf Verlangen erhält '
         'er unverzüglich eine unterzeichnete Niederschrift (§ 2 Abs. 1 Satz 3 NachwG). Die Textform ist ausgeschlossen für Arbeitnehmer in den '
         'Wirtschaftsbereichen nach § 2a Abs. 1 SchwarzArbG (§ 2 Abs. 1 Satz 6 NachwG). [À VÉRIFIER : eine Befristung bedarf gleichwohl der '
         'Schriftform (§ 14 Abs. 4 TzBfG)].',
         '[[sinon]]',
         'Der Vertrag wird von beiden Parteien unterzeichnet ; der Arbeitnehmer erhält eine unterzeichnete Ausfertigung. Der Nachweis in elektronischer '
         'Form ist ausgeschlossen (§ 2 Abs. 1 Satz 8 NachwG).',
         '[[fin]]',
         'Fristen für die Aushändigung (§ 2 Abs. 1 Satz 9 NachwG): Name und Anschrift, Arbeitsentgelt und Arbeitszeit spätestens am ersten Tag der '
         'Arbeitsleistung ; Beginn, Befristung, Arbeitsort, Tätigkeit, Probezeit, Arbeit auf Abruf und Überstunden spätestens am siebten '
         'Kalendertag nach dem vereinbarten Beginn ; die übrigen Angaben spätestens einen Monat nach dem vereinbarten Beginn.',
         '## Schlussbestimmungen', '[À COMPLÉTER : Vertragsänderungen, etwaige Ausschlussfristen (Wirksamkeit prüfen), Teilunwirksamkeit].',
         '', '{{ort}}, {{datum}}', 'Arbeitgeber: [À COMPLÉTER : Unterschrift]', 'Arbeitnehmer: [À COMPLÉTER : Unterschrift]'],
        [_src('Nachweisgesetz (NachwG), § 2 — zuletzt geändert durch Art. 50 G v. 23.10.2024 (Textform ab 2025)'),
         _src('Bürgerliches Gesetzbuch (BGB), §§ 622, 623'), _src('Teilzeit- und Befristungsgesetz (TzBfG), § 14'),
         _src('Kündigungsschutzgesetz (KSchG), § 4'), _src('Bundesurlaubsgesetz (BUrlG), § 3'),
         'Mindestlohn, Wettbewerbsverbot und Ausschlussfristen — à vérifier à la date du contrat'],
        ('Arbeitgeber', 'Arbeitnehmer')),
    # ------------------------------------------------------------------------------------------------ Gewerbemietvertrag
    _td('de_gewerbemietvertrag', CONTRAT, 'bail-commercial', 'Gewerbliches Mietrecht', 'Gewerbemietvertrag (Geschäftsräume)',
        'Bail de locaux professionnels de droit allemand : objet, destination, durée (ferme ou indéterminée avec préavis trimestriel, § 580a BGB), '
        'forme : depuis 2025, la forme texte suffit pour un bail de plus d’un an (§ 578 al. 1 phrase 2 BGB, régime transitoire achevé le '
        '1er janvier 2026), loyer et charges, TVA, indexation, garantie, privilège du bailleur.',
        'Gewerbemietvertrag: Mietobjekt, Mietzweck, Laufzeit (§ 580a Abs. 2 BGB), Textform statt Schriftform seit 2025 (§ 578 Abs. 1 Satz 2 BGB, '
        'Art. 229 § 70 EGBGB), Miete und Betriebskosten, Umsatzsteuer, Wertsicherung, Sicherheit, Vermieterpfandrecht.',
        ('gewerbemietvertrag', 'geschäftsraummietvertrag', 'mietvertrag gewerbe', 'büromietvertrag', 'ladenmietvertrag'),
        [('vermieter', 'Vermieter (Name oder Firma, Anschrift, Vertreter)', ''), ('mieter', 'Mieter (Name oder Firma, Anschrift, Vertreter)', ''),
         ('mietobjekt', 'Mietobjekt (Lage, Geschoss, Fläche, Nebenräume, Stellplätze)', ''), ('mietzweck', 'Mietzweck (zulässige Nutzung)', ''),
         ('mietbeginn', 'Mietbeginn', ''), ('laufzeit', 'Feste Laufzeit', ''), ('miete', 'Miete (Betrag, Fälligkeit)', ''),
         ('betriebskosten', 'Betriebskosten (Vorauszahlung, umlagefähige Kosten)', ''), ('kaution', 'Mietsicherheit (Höhe, Form)', ''),
         ('ort', 'Ort', ''), ('datum', 'Datum', '')],
        [('feste_laufzeit', 'Feste Laufzeit (sonst unbestimmte Zeit)', True), ('verlaengerungsoption', 'Verlängerungsoption des Mieters', False),
         ('umsatzsteuer', 'Option des Vermieters zur Umsatzsteuer', False), ('wertsicherung', 'Wertsicherungsklausel (Indexmiete)', False),
         ('sicherheit', 'Mietsicherheit', True), ('konkurrenzschutz', 'Konkurrenzschutz', False), ('untervermietung', 'Untervermietung erlaubt', False)],
        ['# Gewerbemietvertrag', '', 'zwischen', '{{vermieter}}', '— Vermieter —', 'und', '{{mieter}}', '— Mieter —',
         '## Mietobjekt', '{{mietobjekt}}', '[À COMPLÉTER : Lageplan und Übergabeprotokoll als Anlagen].',
         '## Mietzweck', 'Die Räume werden ausschließlich vermietet zur Nutzung als: {{mietzweck}}. [À VÉRIFIER : öffentlich-rechtliche Zulässigkeit der '
         'Nutzung und Verteilung des Genehmigungsrisikos].',
         '## Mietzeit',
         '[[si feste_laufzeit]]',
         'Das Mietverhältnis beginnt am {{mietbeginn}} und wird für die Dauer von {{laufzeit}} fest abgeschlossen ; die ordentliche Kündigung ist '
         'während dieser Zeit ausgeschlossen.',
         '[[si verlaengerungsoption]]', 'Verlängerungsoption des Mieters: [À COMPLÉTER : Anzahl und Dauer der Optionen, Frist und Form der Ausübung].', '[[fin]]',
         '[[sinon]]',
         'Das Mietverhältnis beginnt am {{mietbeginn}} und läuft auf unbestimmte Zeit. Bei einem Mietverhältnis über Geschäftsräume ist die ordentliche '
         'Kündigung spätestens am dritten Werktag eines Kalendervierteljahres zum Ablauf des nächsten Kalendervierteljahres zulässig (§ 580a Abs. 2 BGB).',
         '[[fin]]',
         '## Form', 'Ein Mietvertrag über Räume, die keine Wohnräume sind, der für längere Zeit als ein Jahr nicht in Textform geschlossen wird, gilt '
         'für unbestimmte Zeit (§ 550, § 578 Abs. 1 Satz 2 und Abs. 2 BGB). Für vor dem 1. Januar 2025 entstandene Mietverhältnisse galt die frühere '
         'Fassung bis einschließlich 1. Januar 2026 fort ; für ab dem 1. Januar 2025 vereinbarte Änderungen gilt bereits die neue Fassung '
         '(Art. 229 § 70 Abs. 1 EGBGB). Der Vertrag, seine Anlagen und alle Nachträge werden daher mindestens in Textform festgehalten. '
         '[À VÉRIFIER : vollständige Erfassung aller wesentlichen Vereinbarungen und Anlagen in der Textform].',
         '## Miete und Betriebskosten', 'Miete: {{miete}}', 'Betriebskosten: {{betriebskosten}} [À COMPLÉTER : umlagefähige Kosten einzeln bezeichnen, '
         'Abrechnungszeitraum und Abrechnungsfrist].',
         '[[si umsatzsteuer]]', 'Der Vermieter optiert zur Umsatzsteuer ; Miete und Betriebskosten verstehen sich zuzüglich der gesetzlichen Umsatzsteuer. '
         '[À VÉRIFIER : Voraussetzungen der Option nach dem Umsatzsteuerrecht und Pflichten des Mieters zur Nutzung für vorsteuerunschädliche Umsätze].',
         '[[fin]]',
         '[[si wertsicherung]]', '[À VÉRIFIER : Wertsicherungsklausel — Zulässigkeit nach dem Preisklauselrecht, Bezugsindex, Anpassungsmechanismus und '
         'Mindestlaufzeit].', '[[fin]]',
         '[[si sicherheit]]', '## Mietsicherheit', 'Sicherheit: {{kaution}} [À COMPLÉTER : Form (Barkaution oder Bürgschaft), Anlage, Fälligkeit und '
         'Rückgabe].', '[[fin]]',
         '## Vermieterpfandrecht', 'Die Vorschriften über das Vermieterpfandrecht (§§ 562 bis 562d BGB) sind auf das Mietverhältnis entsprechend anzuwenden '
         '(§ 578 Abs. 1 und 2 BGB).',
         '## Instandhaltung und Schönheitsreparaturen', '[À COMPLÉTER : Verteilung zwischen den Parteien]. [À VÉRIFIER : Wirksamkeit formularmäßiger '
         'Überwälzungen nach dem Recht der Allgemeinen Geschäftsbedingungen].',
         '[[si konkurrenzschutz]]', '## Konkurrenzschutz', '[À COMPLÉTER : geschützte Sortimente oder Tätigkeiten, räumlicher Bereich].', '[[fin]]',
         '[[si untervermietung]]', '## Untervermietung', '[À COMPLÉTER : Umfang der Erlaubnis, Zustimmungsvorbehalt, Haftung].', '[[fin]]',
         '## Rückgabe', '[À COMPLÉTER : Zustand bei Rückgabe, Rückbau von Einbauten, Schlüssel].',
         '## Schlussbestimmungen', '[À COMPLÉTER : Änderungen und Ergänzungen mindestens in Textform, Teilunwirksamkeit, Gerichtsstand].',
         '', '{{ort}}, {{datum}}', 'Vermieter: [À COMPLÉTER]', 'Mieter: [À COMPLÉTER]'],
        [_src('Bürgerliches Gesetzbuch (BGB), §§ 550, 562 bis 562d, 578, 580a'),
         _src('Einführungsgesetz zum BGB (EGBGB), Art. 229 § 70 (Übergangsvorschrift Gewerbemiete)'),
         'Umsatzsteuer-Option, Preisklauselrecht, AGB-Kontrolle — à vérifier à la date du contrat'],
        ('Vermieter', 'Mieter')),
]
TEMPLATES = DE56126

_AIDE_FRIST = 'Datum, kein Zeitraum: der Anwalt setzt die Frist fest ; sie wird in den Fristenkalender des Dossiers übernommen.'
QUESTIONS = {
    'de_zahlungsaufforderung': _q({'absender': 'parties', 'mandant': 'parties', 'schuldner': 'parties', 'aktenzeichen': 'operation',
                                   'forderungsgrund': 'operation', 'rechnung': 'conditions', 'faelligkeit': 'duree', 'hauptforderung': 'economie',
                                   'zahlungsfrist': 'duree', 'zahlungsweg': 'economie'},
                                  {'zahlungsfrist': _AIDE_FRIST,
                                   'unternehmergeschaeft': 'Nur ankreuzen, wenn kein Verbraucher beteiligt ist: dann neun statt fünf Prozentpunkte über dem '
                                                           'Basiszinssatz und Pauschale von 40 Euro (§ 288 Abs. 2 und 5 BGB).',
                                   'rechnung': 'Zugang der Rechnung belegen: er kann den Verzugsbeginn bestimmen (§ 286 Abs. 3 BGB).'},
                                  roles={'mandant': 'client', 'schuldner': 'adverse'}, parties=('mandant', 'schuldner')),
    'de_klageschrift': _q({'gericht': 'litiges', 'klaeger': 'parties', 'beklagter': 'parties', 'prozessbevollmaechtigter': 'pouvoirs',
                           'streitgegenstand': 'operation', 'streitwert': 'economie', 'antraege': 'operation', 'sachverhalt': 'operation',
                           'anlagen': 'conditions'},
                          {'landgericht': 'Landgericht, wenn der Streitwert zehntausend Euro übersteigt oder eine Zuweisung ohne Rücksicht auf den '
                                          'Wert besteht (§§ 23, 71 GVG) ; dann Anwaltszwang (§ 78 ZPO).',
                           'beklagter': 'Ladungsfähige Anschrift und gesetzliche Vertreter angeben.'},
                          ia=True, roles={'klaeger': 'client', 'beklagter': 'adverse'}, parties=('klaeger', 'beklagter')),
    'de_klageerwiderung': _q({'gericht': 'litiges', 'aktenzeichen': 'litiges', 'klaeger': 'parties', 'beklagter': 'parties',
                              'prozessbevollmaechtigter': 'pouvoirs', 'antraege': 'operation', 'erwiderungsfrist': 'duree', 'bestreiten': 'operation',
                              'einwendungen': 'operation', 'anlagen': 'conditions'},
                             {'erwiderungsfrist': 'Frist aus der gerichtlichen Verfügung, mindestens zwei Wochen (§ 277 Abs. 3 ZPO).'},
                             ia=True, roles={'beklagter': 'client', 'klaeger': 'adverse'}, parties=('klaeger', 'beklagter')),
    'de_einstweilige_verfuegung': _q({'gericht': 'litiges', 'antragsteller': 'parties', 'antragsgegner': 'parties', 'prozessbevollmaechtigter': 'pouvoirs',
                                      'streitgegenstand': 'operation', 'streitwert': 'economie', 'antraege': 'operation',
                                      'verfuegungsanspruch': 'operation', 'verfuegungsgrund': 'duree', 'glaubhaftmachung': 'conditions',
                                      'anlagen': 'conditions'},
                                     {'verfuegungsgrund': 'Datum der Kenntnis der Rechtsverletzung angeben: langes Zuwarten kann die Dringlichkeit widerlegen.',
                                      'glaubhaftmachung': 'Alle Beweismittel, auch eidesstattliche Versicherungen ; nur sofort verfügbare (§ 294 ZPO).'},
                                     ia=True, roles={'antragsteller': 'client', 'antragsgegner': 'adverse'}, parties=('antragsteller', 'antragsgegner')),
    'de_anlagenverzeichnis': _q({'gericht': 'litiges', 'aktenzeichen': 'litiges', 'rechtsstreit': 'parties', 'schriftsatz': 'operation',
                                 'anlagen': 'conditions'},
                                {'anlagen': 'Je Zeile: Nummer (K 1 oder B 1), Bezeichnung, Datum, Fundstelle im Schriftsatz.'}),
    'de_prozessvollmacht': _q({'vollmachtgeber': 'parties', 'bevollmaechtigte': 'pouvoirs', 'angelegenheit': 'operation'},
                              {'geldempfang': 'Der gesetzliche Umfang (§ 81 ZPO) umfasst nur die Empfangnahme zu erstattender Kosten ; der Empfang '
                                              'weiterer Gelder bedarf dieser Klausel.'},
                              [_signataires('de', 'Prozessvollmacht')], roles={'vollmachtgeber': 'client'}, parties=('vollmachtgeber',)),
    'de_arbeitsvertrag': _q({'arbeitgeber_vertreter': 'pouvoirs', 'beginn': 'duree', 'befristung_ende': 'duree', 'befristungsgrund': 'duree',
                             'probezeit': 'duree', 'taetigkeit': 'operation', 'arbeitsort': 'obligations', 'arbeitszeit': 'obligations',
                             'ueberstunden': 'obligations', 'verguetung': 'economie', 'auszahlung': 'economie', 'urlaub': 'obligations',
                             'kollektivregelungen': 'obligations'},
                            {'verguetung': 'Bestandteile getrennt angeben: Grundvergütung, Überstunden, Zuschläge, Zulagen, Prämien, Sonderzahlungen '
                                           '(§ 2 Abs. 1 Satz 7 Nr. 7 NachwG).',
                             'probezeit': 'Höchstens sechs Monate für die verkürzte Kündigungsfrist von zwei Wochen (§ 622 Abs. 3 BGB).',
                             'textform': 'Nicht für Wirtschaftsbereiche nach § 2a Abs. 1 SchwarzArbG ; eine Befristung bedarf stets der Schriftform.'},
                            [_signataires('de', 'Arbeitsvertrag')], parties=('arbeitgeber', 'arbeitnehmer'),
                            precisions={'verguetung': {'multiligne': True, 'longueur_max': 2000},
                                        'taetigkeit': {'multiligne': True, 'longueur_max': 2000}}),
    'de_gewerbemietvertrag': _q({'mietobjekt': 'operation', 'mietzweck': 'operation', 'mietbeginn': 'duree', 'laufzeit': 'duree', 'miete': 'economie',
                                 'betriebskosten': 'economie', 'kaution': 'economie'},
                                {'laufzeit': 'Bei mehr als einem Jahr: Vertrag und alle Nachträge mindestens in Textform (§ 578 Abs. 1 Satz 2 BGB).'},
                                [_signataires('de', 'Gewerbemietvertrag')], parties=('vermieter', 'mieter')),
}

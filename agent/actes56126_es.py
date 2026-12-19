"""5.6.126 : actes judiciaires et contrats de droit espagnol — trames de STRUCTURE à l'état de brouillon, expérimentales.

Chaque trame est rédigée POUR le droit espagnol, en castillan ; aucune n'est la traduction d'un acte français. Aucune n'est un texte juridique
qualifié : elle reste « expérimentale » (``relecteur`` vide, ``nouveau56108`` : jamais proposée automatiquement) tant qu'un abogado espagnol ne l'a
pas relue et validée dans le registre unique des modèles (``modeles5684``).

Droit en vigueur au 2026-12-18 (vérifié ce jour sur les textes consolidés du BOE, lus par VeriActa) :
  - depuis le 3 avril 2025, la Ley Orgánica 1/2025 fait d'une activité de négociation préalable (MASC) une condition de recevabilité de la plupart
    des demandes civiles (art. 5.1 et 5.2, exceptions par matière ; art. 5.3 : exécution, mesures conservatoires avant la demande, diligences
    préliminaires) ; preuve jointe à la demande (LEC, art. 264.4.º et 399.3) ; offre engageante confidentielle (art. 17) ;
  - seuils de la LEC : juicio verbal jusqu'à 15 000 euros, juicio ordinario au-delà (art. 249.2 et 250.2, rédaction en vigueur depuis le
    20 mars 2024, RDL 6/2023) ; abogado et procurador non obligatoires en verbal jusqu'à 2 000 euros et pour la requête monitoire (art. 31.2.1.º) ;
  - nouvelles rédactions déjà publiées : LEC art. 728 et 812 au 25 janvier 2027 (BOE-A-2026-24702) ; LAU réformée en octobre 2026 ; Estatuto de
    los Trabajadores art. 8 et 14 au 19 novembre 2026 (BOE-A-2026-24121).

Les formulaires officiels (impreso normalizado de la requête monitoire, modèles de contrats de travail du SEPE) ne sont jamais reproduits : les
trames concernées sont des notes qui renvoient au formulaire officiel en vigueur. Données fictives seulement.

Raccordement : ``bibliotheque5639.BUILTIN`` reçoit ``TEMPLATES`` ; ``bibliotheque_droits56108.QUESTIONS`` reçoit ``QUESTIONS``.
"""
from .bibliotheque_droits56108 import CONSEIL, PROCEDURE, _R, _q, _signataires, _t

VERIFIE = 'vérifié le 2026-12-18'
_BOE = 'BOE, texto consolidado (lu par VeriActa) — ' + VERIFIE
LEC = 'Ley 1/2000, de Enjuiciamiento Civil (LEC)'
LO = 'Ley Orgánica 1/2025, de medidas en materia de eficiencia del Servicio Público de Justicia'
CC = 'Código Civil'
CONTRAT = 'contrat'


def _tes(ident, categorie, type_acte, matiere, titre, resume_fr, resume_es, mots, variables, clauses, texte, sources, profils=()):
    """Trame espagnole de structure : droit ES, castillan, expérimentale tant qu'un abogado espagnol ne l'a pas relue."""
    t = _t(ident, 'ES', 'es', categorie, type_acte, titre,
           _R(resume_fr, 'Draft structure (Spanish law): ' + titre, 'Entwurfsstruktur (spanisches Recht): ' + titre, resume_es),
           mots, variables, clauses, texte, sources, profils)
    t.update(territoire='ES', matiere=matiere, version_trame=1, redaction_le='2026-12-18', relecteur='', trame_structure=True,
             portee='ES — trame de STRUCTURE à l’état de brouillon, expérimentale tant qu’un abogado espagnol ne l’a pas relue et validée')
    return t


# ------------------------------------------------------------------------------------------------ éléments communs aux écrits de procédure
_CABECERA = ['AL {{juzgado}}']
_COMPARECENCIA = ('{{procurador}}, Procurador/a de los Tribunales, en nombre y representación de {{%s}} [À COMPLÉTER : datos de identificación '
                  '(LEC, art. 399.1) y acreditación de la representación (LEC, art. 264.1.º y 2.º)], bajo la dirección letrada de {{abogado}}, ante el '
                  'Juzgado comparezco y, como mejor proceda en Derecho, DIGO:')
_MASC_CLAUSES = [('masc_cumplido', 'Actividad negociadora previa realizada (MASC)', True),
                 ('oferta_vinculante', 'Oferta vinculante confidencial no aceptada', False),
                 ('masc_imposible', 'Declaración responsable: domicilio o medio de requerimiento desconocido', False),
                 ('masc_exceptuado', 'Materia exceptuada del requisito de procedibilidad', False)]
_MASC_DEMANDA = [
    '## Actividad negociadora previa (requisito de procedibilidad)',
    '[[si masc_cumplido]]', '{{masc_descripcion}}',
    'Se acompaña como documento n.º [À COMPLÉTER : número] el documento que acredita la actividad negociadora previa o su intento (LEC, arts. '
    '264.4.º y 399.3; Ley Orgánica 1/2025, arts. 5.1 y 10). Identidad entre el objeto de la negociación y el objeto de este litigio: [À COMPLÉTER].',
    '[[fin]]',
    '[[si oferta_vinculante]]', 'Se remitió a la parte demandada una oferta vinculante confidencial que no fue aceptada expresamente en plazo. Se '
    'acompaña únicamente el justificante de su envío y de su recepción, sin mención de su contenido (Ley Orgánica 1/2025, art. 17.4).', '[[fin]]',
    '[[si masc_imposible]]', 'Declaración responsable de la imposibilidad de llevar a cabo la actividad negociadora previa por desconocer el '
    'domicilio de la parte demandada o el medio por el que puede ser requerida (LEC, art. 264.4.º): [À COMPLÉTER : gestiones de averiguación '
    'realizadas].', '[[fin]]',
    '[[si masc_exceptuado]]', 'No es exigible la actividad negociadora previa por razón de la materia (Ley Orgánica 1/2025, art. 5.2): '
    '[À COMPLÉTER : letra aplicable y justificación].', '[[fin]]',
    '[[si !masc_exceptuado]]', 'Plazo: la demanda se presenta dentro del año siguiente a la recepción de la solicitud de negociación sin respuesta o a '
    'la terminación del proceso negociador sin acuerdo (Ley Orgánica 1/2025, art. 7.3) [À VÉRIFIER : cómputo en este asunto].', '[[fin]]']
_MASC_SOURCES = [LO + ', arts. 5, 7.3, 10 y 17.4 (en vigor desde el 3 de abril de 2025) — ' + _BOE,
                 LEC + ', arts. 264.4.º y 399.3 (redacción de la LO 1/2025) — ' + _BOE]
_FIRMAS = ['', '{{lugar}}, a {{fecha}}.', 'Abogado/a: {{abogado}}', 'Procurador/a: {{procurador}}']


# ================================================================================================ précontentieux
REQUERIMIENTO = _tes(
    'es_requerimiento_pago', PROCEDURE, 'requerimiento-pago', 'Civil y mercantil', 'Requerimiento extrajudicial de pago',
    'Structure d’une mise en demeure de payer de droit espagnol (burofax) : dette, délai, demeure et intérêts (Código Civil ou Ley 3/2004), '
    'interruption de la prescription, invitation à négocier au sens de la LO 1/2025.',
    'Requerimiento extrajudicial de pago: deuda, plazo, mora e intereses (Código Civil o Ley 3/2004), interrupción de la prescripción e invitación '
    'a negociar (LO 1/2025).',
    ('requerimiento de pago', 'requerimiento extrajudicial', 'burofax de reclamación', 'reclamación de deuda'),
    [('lugar', 'Lugar', ''), ('fecha', 'Fecha', ''), ('remitente', 'Remitente (acreedor)', ''), ('destinatario', 'Destinatario (deudor)', ''),
     ('domicilio_destinatario', 'Domicilio del destinatario', ''),
     ('medio_envio', 'Medio de envío que acredite contenido, fecha y recepción', 'burofax con certificación de texto y acuse de recibo'),
     ('origen_deuda', 'Origen de la deuda (contrato, pedido, servicios)', ''), ('documentos', 'Documentos que acreditan la deuda', ''),
     ('importe_principal', 'Principal vencido y no pagado', ''), ('fecha_vencimiento', 'Fecha de vencimiento', ''),
     ('plazo_pago', 'Plazo concedido para pagar (fijado por el abogado)', ''), ('forma_pago', 'Forma de pago', '')],
    [('intereses_civiles', 'Mora e interés legal (Código Civil)', True), ('operacion_comercial', 'Operación comercial entre empresas (Ley 3/2004)', False),
     ('interrupcion_prescripcion', 'Mención de la interrupción de la prescripción', True),
     ('invitacion_masc', 'Invitación a negociar (requisito de procedibilidad, LO 1/2025)', True), ('por_abogado', 'Firmado por el abogado', True)],
    ['# REQUERIMIENTO EXTRAJUDICIAL DE PAGO', '', '{{lugar}}, a {{fecha}}', 'Remitente: {{remitente}}',
     'Destinatario: {{destinatario}}, {{domicilio_destinatario}}', 'Medio de envío: {{medio_envio}}',
     '## Antecedentes', '{{origen_deuda}}', 'Documentos que acreditan la deuda: {{documentos}}',
     '## Cantidad adeudada', 'Principal vencido y no pagado: {{importe_principal}}, con vencimiento el {{fecha_vencimiento}}.',
     '## Requerimiento', 'Por medio de la presente se le requiere formalmente para que abone la cantidad indicada en el plazo de {{plazo_pago}} desde '
     'la recepción de esta comunicación, mediante {{forma_pago}}.',
     '[[si intereses_civiles]]', '## Mora e intereses', 'Esta comunicación constituye intimación a efectos de la mora del deudor (Código Civil, '
     'art. 1100). Desde la mora se devengan los intereses convenidos o, a falta de convenio, el interés legal del dinero (Código Civil, art. 1108) '
     '[À VÉRIFIER : tipo del interés legal del dinero aplicable a cada periodo].', '[[fin]]',
     '[[si operacion_comercial]]', '## Operación comercial: intereses de demora y costes de cobro', 'Tratándose de una operación comercial, el '
     'interés de demora se devenga automáticamente por el mero incumplimiento del plazo de pago, sin necesidad de intimación (Ley 3/2004, art. 5), '
     'al tipo pactado o, en su defecto, al tipo legal del art. 7.2 [À VÉRIFIER : tipo publicado en el BOE para el semestre de que se trate]. Se '
     'reclama además la cantidad fija de 40 euros por costes de cobro, sin perjuicio de los demás costes acreditados (Ley 3/2004, art. 8.1).',
     '[À VÉRIFIER : que el deudor sea empresa o Administración y que la operación entre en el ámbito de la Ley 3/2004].', '[[fin]]',
     '[[si interrupcion_prescripcion]]', 'La presente reclamación extrajudicial interrumpe la prescripción de la acción (Código Civil, art. 1973).',
     '[[fin]]',
     '[[si invitacion_masc]]', '## Invitación a negociar', 'Se le invita asimismo a una actividad negociadora previa a la vía judicial (Ley Orgánica '
     '1/2025, arts. 5.1 y 10): [À COMPLÉTER : propuesta de reunión o contacto, fechas, medio y persona de contacto]. Si en el plazo de treinta días '
     'naturales desde la recepción de esta solicitud no se mantiene la primera reunión o contacto ni se obtiene respuesta por escrito, el proceso '
     'se entenderá terminado sin acuerdo (Ley Orgánica 1/2025, art. 10.4.a).', '[[fin]]',
     '## Reserva de acciones', 'De no atenderse este requerimiento, el remitente ejercitará las acciones judiciales que le correspondan, con los '
     'intereses y costas que procedan.',
     '## Constancia del envío', 'Conservar el justificante de envío, la certificación del texto y el acuse de recibo: acreditan la recepción y '
     'la fecha (Ley Orgánica 1/2025, art. 10.2).',
     '[[si por_abogado]]', '[À COMPLÉTER : nombre del abogado, número de colegiado, colegio y datos de contacto profesionales]', '[[fin]]',
     '', 'Firma: {{remitente}}'],
    [CC + ', arts. 1100, 1108 y 1973 — ' + _BOE, 'Ley 3/2004, de medidas de lucha contra la morosidad en las operaciones comerciales, arts. 5, 7 y '
     '8.1 — ' + _BOE, LO + ', arts. 5.1, 10.2 y 10.4.a — ' + _BOE],
    ('acreedor', 'deudor'))

PROPUESTA_MASC = _tes(
    'es_propuesta_masc', PROCEDURE, 'propuesta-masc', 'Civil y mercantil', 'Solicitud de negociación previa u oferta vinculante confidencial (MASC)',
    'Structure de la démarche de négociation préalable exigée par la LO 1/2025 : objet du différend, proposition, réunion ou tiers neutre, offre '
    'engageante confidentielle (art. 17), délais de 30 jours et d’un an, preuve de la réception.',
    'Solicitud de negociación previa a la vía judicial o, en su caso, oferta vinculante confidencial (LO 1/2025): objeto, propuesta, plazos y '
    'acreditación.',
    ('MASC', 'medio adecuado de solución de controversias', 'oferta vinculante confidencial', 'solicitud de negociación', 'negociación previa'),
    [('lugar', 'Lugar', ''), ('fecha', 'Fecha', ''), ('solicitante', 'Parte que propone', ''), ('destinatario', 'Parte a la que se dirige', ''),
     ('domicilio_destinatario', 'Domicilio o dirección electrónica del destinatario', ''),
     ('medio_envio', 'Medio de envío que acredite identidad, recepción, fecha y contenido', 'burofax con certificación de texto y acuse de recibo'),
     ('objeto_controversia', 'Objeto de la controversia (debe coincidir con el del futuro litigio)', ''), ('propuesta', 'Propuesta concreta de acuerdo', ''),
     ('plazo_aceptacion', 'Plazo de aceptación de la oferta (un mes o más)', 'un mes'), ('contacto', 'Persona de contacto (abogado)', '')],
    [('reunion', 'Propuesta de reunión o contacto', True), ('tercero_neutral', 'Medio con tercero neutral (mediación, conciliación)', False),
     ('oferta_vinculante', 'Oferta vinculante confidencial (art. 17)', False)],
    ['CONFIDENCIAL', '# SOLICITUD DE NEGOCIACIÓN PREVIA A LA VÍA JUDICIAL',
     '[[si oferta_vinculante]]', 'Oferta vinculante confidencial (Ley Orgánica 1/2025, art. 17)', '[[fin]]',
     '', '{{lugar}}, a {{fecha}}', 'De: {{solicitante}}', 'A: {{destinatario}}, {{domicilio_destinatario}}', 'Medio de envío: {{medio_envio}}',
     '## Objeto de la controversia', '{{objeto_controversia}}', 'El requisito de procedibilidad solo se cumple si el objeto de la negociación es '
     'idéntico al del litigio, aunque las pretensiones puedan variar (Ley Orgánica 1/2025, art. 5.1).',
     '## Propuesta', '{{propuesta}}',
     '[[si reunion]]', '## Reunión', '[À COMPLÉTER : fechas propuestas, lugar o medio, participantes y documentación que se intercambiará].', '[[fin]]',
     '[[si tercero_neutral]]', '## Tercero neutral', 'Se propone acudir a [À COMPLÉTER : mediación (Ley 5/2012), conciliación ante notario, '
     'registrador, letrado de la Administración de Justicia o juez de paz, u opinión de persona experta independiente] (Ley Orgánica 1/2025, '
     'arts. 5.1 y 14).', '[[fin]]',
     '[[si oferta_vinculante]]', '## Carácter vinculante', 'Esta oferta obliga a quien la formula una vez que el destinatario la acepte '
     'expresamente; la aceptación es irrevocable (Ley Orgánica 1/2025, art. 17.1).', 'Plazo de aceptación: {{plazo_aceptacion}} desde su recepción. '
     'Si no es aceptada expresamente en ese plazo, la oferta decae y el oferente podrá acudir a la vía judicial con el requisito de procedibilidad '
     'cumplido; en la demanda solo se acreditarán su envío y su recepción, sin mencionar su contenido (Ley Orgánica 1/2025, art. 17.4).', '[[fin]]',
     '## Confidencialidad', 'Esta comunicación es confidencial (Ley Orgánica 1/2025, arts. 9 y 17.3) [À VÉRIFIER : alcance y excepciones del deber '
     'de confidencialidad del art. 9].',
     '## Plazos', 'Sin primera reunión, contacto ni respuesta escrita en treinta días naturales desde la recepción de esta solicitud, o sin acuerdo ni '
     'respuesta escrita en treinta días desde la recepción de una propuesta concreta, el proceso se entenderá terminado sin acuerdo (Ley Orgánica '
     '1/2025, art. 10.4.a y b). La demanda deberá presentarse dentro del año siguiente (art. 7.3).',
     '## Acreditación', 'Conservar el justificante de recepción y, si hay negociación, el documento firmado por ambas partes con su identidad, la '
     'fecha, el objeto, las reuniones y la declaración de buena fe (Ley Orgánica 1/2025, art. 10.2).',
     '', 'Contacto: {{contacto}}', 'Firma: {{solicitante}}'],
    [LO + ', arts. 5.1, 7.3, 9, 10, 14 y 17 — ' + _BOE, 'Ley 5/2012, de mediación en asuntos civiles y mercantiles — citada por la LO 1/2025, '
     'art. 14.2 (à vérifier en su redacción vigente)'],
    ('parte que propone', 'destinatario'))


# ================================================================================================ écrits de procédure
DEMANDA_ORDINARIO = _tes(
    'es_demanda_ordinario', PROCEDURE, 'demanda-juicio-ordinario', 'Civil y mercantil', 'Demanda de juicio ordinario',
    'Structure d’une demande en juicio ordinario (LEC, art. 399) : comparution, faits numérotés, négociation préalable obligatoire (LO 1/2025), '
    'fondements procéduraux et de fond, suplico, otrosíes, pièces.',
    'Demanda de juicio ordinario (LEC, art. 399): hechos numerados, requisito de procedibilidad (LO 1/2025), fundamentos procesales y de fondo, '
    'suplico y documentos.',
    ('demanda de juicio ordinario', 'demanda ordinaria', 'escrito de demanda'),
    [('juzgado', 'Juzgado (clase, número y partido judicial)', ''), ('procurador', 'Procurador/a', ''), ('demandante', 'Parte demandante', ''),
     ('abogado', 'Abogado/a', ''), ('contacto_demandante', 'Teléfono y correo electrónico de contacto (LEC, art. 399.1)', ''),
     ('demandado', 'Parte demandada', ''), ('domicilio_demandado', 'Domicilio de la parte demandada', ''), ('cuantia', 'Cuantía de la demanda', ''),
     ('hechos', 'Hechos (numerados y separados)', ''), ('masc_descripcion', 'Descripción del proceso de negociación previo', ''),
     ('fundamentos_fondo', 'Fundamentos de derecho sobre el fondo', ''), ('suplico', 'Pronunciamientos que se solicitan', ''),
     ('documentos', 'Documentos acompañados (número y descripción)', ''), ('lugar', 'Lugar', ''), ('fecha', 'Fecha', '')],
    _MASC_CLAUSES + [('por_materia', 'Juicio ordinario por razón de la materia', False), ('subsidiarias', 'Peticiones subsidiarias', False),
                     ('medidas_cautelares', 'Otrosí: medidas cautelares', False)],
    ['# DEMANDA DE JUICIO ORDINARIO'] + _CABECERA + ['', _COMPARECENCIA % 'demandante',
     'Que formulo DEMANDA DE JUICIO ORDINARIO contra {{demandado}}, con domicilio en {{domicilio_demandado}}, en reclamación de {{cuantia}}, con '
     'base en los siguientes hechos y fundamentos de derecho.', 'Datos de contacto de la parte demandante (LEC, art. 399.1): {{contacto_demandante}}',
     '## Hechos', '{{hechos}}', 'Cada hecho se expone numerado y separado, con referencia al documento que lo acredita (LEC, art. 399.1 y 399.3).']
    + _MASC_DEMANDA +
    ['## Fundamentos de derecho procesales',
     'I. Capacidad, legitimación y representación: [À COMPLÉTER].', 'II. Jurisdicción y competencia objetiva y territorial: [À COMPLÉTER : fuero '
     'aplicable, comprobado en la LEC].',
     '[[si !por_materia]]', 'III. Procedimiento: juicio ordinario por razón de la cuantía, superior a quince mil euros (LEC, art. 249.2).', '[[fin]]',
     '[[si por_materia]]', 'III. Procedimiento: juicio ordinario por razón de la materia (LEC, art. 249.1) [À COMPLÉTER : ordinal aplicable].', '[[fin]]',
     'IV. Cuantía: {{cuantia}} [À VÉRIFIER : reglas de determinación de la cuantía aplicables].',
     'V. Requisito de procedibilidad: según el apartado anterior (LEC, arts. 264.4.º y 399.3).',
     'VI. Costas: LEC, art. 394 ; la parte que rehusó sin justa causa un medio adecuado de solución de controversias legalmente preceptivo puede '
     'quedar sin pronunciamiento de costas a su favor (art. 394.1, párrafo tercero).',
     '## Fundamentos de derecho sobre el fondo', '{{fundamentos_fondo}}', '[À VÉRIFIER : cada norma y resolución citada, en la fuente oficial, a la '
     'fecha de la demanda].',
     '## Suplico', 'SUPLICO AL JUZGADO que tenga por presentado este escrito con sus documentos y copias, lo admita, tenga por formulada demanda de '
     'juicio ordinario contra {{demandado}} y, previos los trámites legales, dicte sentencia por la que: {{suplico}}',
     '[[si subsidiarias]]', 'Subsidiariamente: [À COMPLÉTER : peticiones subsidiarias, por su orden y separadamente (LEC, art. 399.5)].', '[[fin]]',
     'Todo ello con expresa imposición de costas a la parte demandada.',
     '[[si medidas_cautelares]]', '## Otrosí: medidas cautelares', 'OTROSÍ DIGO que, de ordinario junto con la demanda principal (LEC, art. 730.1) y '
     'bajo la responsabilidad del actor (art. 721.1), se solicitan las medidas cautelares siguientes: [À COMPLÉTER : medidas, presupuestos (art. 728) '
     'y caución ofrecida (art. 732.3)].', '[[fin]]',
     '## Documentos', '{{documentos}}', 'Índice ordenado de documentos procesales y de fondo (LEC, arts. 264 y 265.1).'] + _FIRMAS,
    [LEC + ', arts. 249.1, 249.2 (más de 15.000 euros, en vigor desde el 20 de marzo de 2024), 264, 265.1, 394, 399, 721.1, 728, 730.1 y 732.3 — '
     + _BOE] + _MASC_SOURCES,
    ('demandante', 'demandado'))

CONTESTACION = _tes(
    'es_contestacion_demanda', PROCEDURE, 'contestacion-demanda', 'Civil y mercantil', 'Contestación a la demanda',
    'Structure d’une contestation (LEC, art. 405) : délai (20 jours en ordinario, 10 en verbal), admission ou négation de chaque fait, exceptions '
    'procédurales, moyens de fond, demande reconventionnelle, négociation préalable, suplico.',
    'Contestación a la demanda (LEC, art. 405): plazo, admisión o negación de cada hecho, excepciones procesales, fondo, reconvención y suplico.',
    ('contestación a la demanda', 'escrito de contestación', 'contestación', 'reconvención'),
    [('juzgado', 'Juzgado', ''), ('numero_procedimiento', 'Número de procedimiento', ''), ('procurador', 'Procurador/a', ''),
     ('demandado', 'Parte demandada (cliente)', ''), ('abogado', 'Abogado/a', ''), ('contacto_demandado', 'Teléfono y correo electrónico de contacto', ''),
     ('demandante', 'Parte demandante', ''), ('fecha_emplazamiento', 'Fecha del emplazamiento', ''),
     ('admisiones', 'Hechos admitidos (por número de la demanda)', ''), ('negaciones', 'Hechos negados (por número de la demanda)', ''),
     ('hechos_propios', 'Hechos propios de la parte demandada', ''), ('excepciones_procesales', 'Excepciones procesales', ''),
     ('fondo', 'Fundamentos de la oposición sobre el fondo', ''), ('suplico', 'Pronunciamientos que se solicitan', ''),
     ('documentos', 'Documentos acompañados', ''), ('lugar', 'Lugar', ''), ('fecha', 'Fecha', '')],
    [('juicio_verbal', 'Contestación en juicio verbal (plazo de diez días)', False), ('allanamiento_parcial', 'Allanamiento parcial', False),
     ('reconvencion', 'Reconvención', False), ('negociacion_previa', 'Referencia a la negociación previa', True)],
    ['# CONTESTACIÓN A LA DEMANDA'] + _CABECERA + ['Procedimiento: {{numero_procedimiento}}', '', _COMPARECENCIA % 'demandado',
     'Que, emplazada esta parte el {{fecha_emplazamiento}}, formulo CONTESTACIÓN A LA DEMANDA presentada por {{demandante}}, oponiéndome a ella '
     'con base en lo siguiente. Datos de contacto: {{contacto_demandado}}.',
     '[[si !juicio_verbal]]', 'Plazo: veinte días desde el traslado de la demanda (LEC, art. 404.1) [À VÉRIFIER : último día hábil].', '[[fin]]',
     '[[si juicio_verbal]]', 'Plazo: diez días desde el traslado de la demanda, conforme a lo dispuesto para el juicio ordinario (LEC, art. 438.1) '
     '[À VÉRIFIER : último día hábil].', '[[fin]]',
     '## Hechos', 'Primero. Hechos admitidos: {{admisiones}}', 'Segundo. Hechos negados: {{negaciones}}',
     'Cada hecho de la demanda se admite o se niega expresamente: el silencio o las respuestas evasivas pueden considerarse admisión tácita (LEC, '
     'art. 405.2).', 'Tercero. Hechos propios: {{hechos_propios}}',
     '[[si negociacion_previa]]', 'Cuarto. Negociación previa: [À COMPLÉTER : participación de esta parte en la actividad negociadora previa y '
     'documentos que la acreditan] (LEC, arts. 264.4.º y 405.1, que remite a la forma del art. 399).', '[[fin]]',
     '## Excepciones procesales', '{{excepciones_procesales}}', 'Se alegan en la contestación las excepciones procesales y cuanto obste a una '
     'sentencia sobre el fondo (LEC, art. 405.3) [À VÉRIFIER : falta del requisito de procedibilidad, si procede].',
     '## Fundamentos de derecho', '{{fondo}}', '[À VÉRIFIER : normas y resoluciones citadas, en la fuente oficial, a la fecha del escrito].',
     '[[si allanamiento_parcial]]', '## Allanamiento parcial', '[À COMPLÉTER : pretensión o parte de ella a la que se allana esta parte] (LEC, art. '
     '405.1).', '[[fin]]',
     '[[si reconvencion]]', '## Reconvención', 'A continuación de la contestación, y en la forma del art. 399, se formula reconvención contra '
     '{{demandante}} por existir conexión con las pretensiones de la demanda principal (LEC, art. 406.1 y 406.3): [À COMPLÉTER : hechos, '
     'fundamentos y concreta tutela judicial que se pretende]. [À VÉRIFIER : exigencia de actividad negociadora previa respecto de la pretensión '
     'reconvencional].', '[[fin]]',
     '## Suplico', 'SUPLICO AL JUZGADO que tenga por presentado este escrito con sus documentos y copias, tenga por contestada en tiempo y forma la '
     'demanda y dicte sentencia por la que: {{suplico}}',
     '[[si reconvencion]]', 'Y, en cuanto a la reconvención: [À COMPLÉTER : pronunciamientos solicitados frente a la parte actora].', '[[fin]]',
     '## Documentos', '{{documentos}}'] + _FIRMAS,
    [LEC + ', arts. 264.4.º, 399, 404.1 (veinte días), 405, 406 y 438.1 (diez días en juicio verbal, redacción de la LO 1/2025) — ' + _BOE],
    ('demandado', 'demandante'))

DEMANDA_VERBAL = _tes(
    'es_demanda_verbal', PROCEDURE, 'demanda-juicio-verbal', 'Civil y mercantil', 'Demanda de juicio verbal',
    'Structure d’une demande en juicio verbal (LEC, art. 437) : seuil de 15 000 euros ou matière, négociation préalable (LO 1/2025), demande '
    'succincte possible sans avocat jusqu’à 2 000 euros, suplico, pièces.',
    'Demanda de juicio verbal (LEC, art. 437): cuantía hasta 15.000 euros o materia, requisito de procedibilidad, hechos, fundamentos y suplico.',
    ('demanda de juicio verbal', 'juicio verbal', 'demanda verbal'),
    [('juzgado', 'Juzgado', ''), ('procurador', 'Procurador/a', ''), ('demandante', 'Parte demandante', ''), ('abogado', 'Abogado/a', ''),
     ('contacto_demandante', 'Teléfono y correo electrónico de contacto', ''), ('demandado', 'Parte demandada', ''),
     ('domicilio_demandado', 'Domicilio de la parte demandada', ''), ('cuantia', 'Cuantía de la demanda', ''), ('hechos', 'Hechos (numerados)', ''),
     ('masc_descripcion', 'Descripción del proceso de negociación previo', ''), ('fundamentos', 'Fundamentos de derecho', ''),
     ('suplico', 'Pronunciamientos que se solicitan', ''), ('documentos', 'Documentos acompañados', ''), ('lugar', 'Lugar', ''), ('fecha', 'Fecha', '')],
    _MASC_CLAUSES + [('por_materia', 'Juicio verbal por razón de la materia', False),
                     ('sin_profesionales', 'Sin abogado ni procurador (cuantía no superior a 2.000 euros)', False)],
    ['# DEMANDA DE JUICIO VERBAL'] + _CABECERA + ['', _COMPARECENCIA % 'demandante',
     'Que formulo DEMANDA DE JUICIO VERBAL contra {{demandado}}, con domicilio en {{domicilio_demandado}}, en reclamación de {{cuantia}}. Datos de '
     'contacto: {{contacto_demandante}}.',
     '[[si sin_profesionales]]', '## Actuación sin abogado ni procurador', 'Juicio verbal por razón de la cuantía no superior a 2.000 euros (LEC, '
     'art. 31.2.1.º): puede formularse demanda sucinta o emplearse el impreso normalizado disponible en el órgano judicial o en la sede judicial '
     'electrónica (LEC, art. 437.2). Utilizar el impreso oficial vigente; esta trama no lo reproduce.', '[[fin]]',
     '## Hechos', '{{hechos}}'] + _MASC_DEMANDA +
    ['## Fundamentos de derecho',
     '[[si !por_materia]]', 'Procedimiento: juicio verbal por razón de la cuantía, que no excede de quince mil euros (LEC, art. 250.2).', '[[fin]]',
     '[[si por_materia]]', 'Procedimiento: juicio verbal por razón de la materia (LEC, art. 250.1) [À COMPLÉTER : ordinal aplicable].', '[[fin]]',
     'La demanda tiene el contenido y la forma propios del juicio ordinario (LEC, art. 437.1).', '{{fundamentos}}',
     '[À VÉRIFIER : competencia, acumulación de acciones (LEC, art. 437.4) y normas de fondo citadas].',
     '## Suplico', 'SUPLICO AL JUZGADO que admita esta demanda, dé traslado de ella a la parte demandada para que la conteste por escrito en el plazo '
     'de diez días (LEC, art. 438.1) y, previos los trámites legales, dicte sentencia por la que: {{suplico}}',
     '## Documentos', '{{documentos}}'] + _FIRMAS,
    [LEC + ', arts. 31.2.1.º (2.000 euros), 250.1, 250.2 (hasta 15.000 euros, en vigor desde el 20 de marzo de 2024), 437 y 438.1 — ' + _BOE]
    + _MASC_SOURCES,
    ('demandante', 'demandado'))

MEDIDAS_CAUTELARES = _tes(
    'es_medidas_cautelares', PROCEDURE, 'solicitud-medidas-cautelares', 'Civil y mercantil', 'Solicitud de medidas cautelares',
    'Structure d’une demande de mesures conservatoires (LEC, art. 721 et s.) : moment (avec la demande ou avant, urgence et 20 jours), péril dans '
    'la demeure, apparence de bon droit, mesures demandées, caution offerte, articulation avec la négociation préalable.',
    'Solicitud de medidas cautelares (LEC, arts. 721 y ss.): peligro por la mora procesal, apariencia de buen derecho, medidas, caución y plazos.',
    ('medidas cautelares', 'solicitud de medidas cautelares', 'embargo preventivo', 'anotación preventiva de demanda'),
    [('juzgado', 'Juzgado', ''), ('procurador', 'Procurador/a', ''), ('solicitante', 'Parte solicitante', ''), ('abogado', 'Abogado/a', ''),
     ('contraparte', 'Parte frente a la que se piden', ''), ('pretension_principal', 'Pretensión principal que se asegura', ''),
     ('medidas', 'Medidas solicitadas (una por línea)', ''), ('peligro_mora', 'Peligro por la mora procesal (hechos)', ''),
     ('apariencia_derecho', 'Apariencia de buen derecho (datos y documentos)', ''), ('caucion', 'Caución ofrecida (tipo e importe justificado)', ''),
     ('documentos', 'Documentos acompañados', ''), ('lugar', 'Lugar', ''), ('fecha', 'Fecha', '')],
    [('antes_demanda', 'Solicitud anterior a la demanda (urgencia o necesidad)', False), ('embargo_preventivo', 'Embargo preventivo', False),
     ('anotacion_preventiva', 'Anotación preventiva de demanda', False), ('sin_audiencia', 'Petición de adopción sin audiencia previa', False)],
    ['# SOLICITUD DE MEDIDAS CAUTELARES'] + _CABECERA + ['', _COMPARECENCIA % 'solicitante',
     'Que, bajo la responsabilidad de esta parte (LEC, art. 721.1), solicito la adopción de medidas cautelares frente a {{contraparte}} para '
     'asegurar la efectividad de la tutela que pueda otorgarse respecto de: {{pretension_principal}}.',
     '[[si !antes_demanda]]', 'La solicitud se formula junto con la demanda principal (LEC, art. 730.1).', '[[fin]]',
     '[[si antes_demanda]]', '## Urgencia y momento de la solicitud', 'Se solicitan antes de la demanda por razones de urgencia o necesidad que se '
     'alegan y acreditan (LEC, art. 730.2): [À COMPLÉTER]. No es preciso acudir antes a un medio adecuado de solución de controversias para esta '
     'solicitud (Ley Orgánica 1/2025, art. 5.3). Las medidas quedarán sin efecto si la demanda no se presenta ante el mismo tribunal en los veinte '
     'días siguientes a su adopción (LEC, art. 730.2) ; si se abre o está pendiente un proceso negociador, véase la Ley Orgánica 1/2025, art. 7.3 '
     '[À VÉRIFIER : cómputo del plazo de veinte días en este asunto].', '[[fin]]',
     '## Medidas solicitadas', '{{medidas}}',
     '[[si embargo_preventivo]]', 'Embargo preventivo de bienes para asegurar la condena dineraria (LEC, art. 727.1.ª).', '[[fin]]',
     '[[si anotacion_preventiva]]', 'Anotación preventiva de demanda sobre bienes o derechos inscribibles (LEC, art. 727.5.ª).', '[[fin]]',
     '## Peligro por la mora procesal', '{{peligro_mora}}', 'Situaciones que, sin las medidas, impedirían o dificultarían la efectividad de la tutela '
     '(LEC, art. 728.1) ; no se trata de alterar situaciones consentidas durante largo tiempo [À COMPLÉTER : justificación, en su caso].',
     '## Apariencia de buen derecho', '{{apariencia_derecho}}', 'Datos, argumentos y justificaciones documentales para un juicio provisional e '
     'indiciario favorable (LEC, art. 728.2).',
     '## Caución', '{{caucion}}', 'Ofrecimiento de caución con su tipo y la justificación de su importe (LEC, arts. 728.3 y 732.3).',
     '[[si sin_audiencia]]', '## Adopción sin audiencia previa', '[À VÉRIFIER : requisitos legales para la adopción sin audiencia de la parte '
     'afectada y razones de urgencia o de riesgo para el buen fin de la medida].', '[[fin]]',
     '## Suplico', 'SUPLICO AL JUZGADO que, con los documentos que se acompañan (LEC, art. 732.2), acuerde las medidas cautelares solicitadas, '
     'previa prestación de la caución que fije.',
     '## Documentos', '{{documentos}}'] + _FIRMAS,
    [LEC + ', arts. 721.1, 727 (ordinales 1.ª y 5.ª), 728, 730 y 732 — ' + _BOE + ' ; art. 728 : nueva redacción publicada con efectos el '
     '25 de enero de 2027 (BOE-A-2026-24702, dispensa de caución en créditos vinculados) — à vérifier à la date de l’acte',
     LO + ', arts. 5.3 y 7.3 — ' + _BOE],
    ('solicitante', 'parte contraria'))

INDICE_DOCUMENTOS = _tes(
    'es_indice_documentos', PROCEDURE, 'indice-documentos', 'Todas las materias', 'Índice de documentos acompañados',
    'Structure de l’index des pièces jointes à une demande ou une contestation : documents procéduraux (LEC, art. 264, dont la preuve de la '
    'négociation préalable) et documents de fond (art. 265.1).',
    'Índice de documentos acompañados a la demanda o a la contestación: documentos procesales (LEC, art. 264) y de fondo (art. 265.1).',
    ('índice de documentos', 'documentos acompañados', 'relación de documentos'),
    [('juzgado', 'Juzgado', ''), ('numero_procedimiento', 'Número de procedimiento (si existe)', ''), ('parte', 'Parte que aporta', ''),
     ('escrito', 'Escrito al que se acompañan (demanda, contestación…)', ''), ('documentos_procesales', 'Documentos procesales (número y descripción)', ''),
     ('documentos_fondo', 'Documentos de fondo (número, descripción y fecha)', ''), ('fecha', 'Fecha', '')],
    [('poder', 'Acreditación de la representación', True), ('documento_masc', 'Documento de la negociación previa', True),
     ('valor_litigioso', 'Documentos sobre el valor de la cosa litigiosa', False), ('dictamenes', 'Dictámenes periciales', False)],
    ['# ÍNDICE DE DOCUMENTOS'] + _CABECERA + ['Procedimiento: {{numero_procedimiento}}', 'Parte: {{parte}}', 'Escrito: {{escrito}}',
     '## Documentos procesales (LEC, art. 264)', '{{documentos_procesales}}',
     '[[si poder]]', 'Certificación del registro electrónico de apoderamientos judiciales o su número, y documentos que acreditan la representación '
     '(LEC, art. 264.1.º y 2.º).', '[[fin]]',
     '[[si valor_litigioso]]', 'Documentos o dictámenes que acreditan el valor de la cosa litigiosa (LEC, art. 264.3.º).', '[[fin]]',
     '[[si documento_masc]]', 'Documento que acredita la actividad negociadora previa, o declaración responsable de su imposibilidad (LEC, art. '
     '264.4.º). Si fue una oferta vinculante confidencial: solo el justificante de envío y recepción (Ley Orgánica 1/2025, art. 17.4).', '[[fin]]',
     '## Documentos relativos al fondo (LEC, art. 265.1)', '{{documentos_fondo}}',
     '[[si dictamenes]]', 'Dictámenes periciales en que se apoyan las pretensiones (LEC, art. 265.1.4.º).', '[[fin]]',
     '[À COMPLÉTER : numeración correlativa, coincidente con las referencias de los hechos].', '', 'Fecha: {{fecha}}'],
    [LEC + ', arts. 264 y 265.1 — ' + _BOE, LO + ', art. 17.4 — ' + _BOE], ('parte',))

NOTA_MONITORIO = _tes(
    'es_nota_monitorio', PROCEDURE, 'nota-proceso-monitorio', 'Civil y mercantil', 'Nota: proceso monitorio (impreso oficial)',
    'Note sur la procédure monitoire espagnole : conditions (LEC, art. 812), requête sur le formulaire officiel en vigueur (non reproduit, art. 814), '
    'pièces à joindre, négociation préalable à vérifier, suites en cas d’opposition (art. 818).',
    'Nota sobre el proceso monitorio: cuándo procede (LEC, art. 812), petición en el impreso oficial vigente (art. 814), documentos y oposición '
    '(art. 818).',
    ('proceso monitorio', 'petición monitoria', 'monitorio', 'impreso normalizado monitorio'),
    [('acreedor', 'Acreedor', ''), ('deudor', 'Deudor', ''), ('importe', 'Importe reclamado', ''), ('origen_deuda', 'Origen de la deuda', ''),
     ('documentos', 'Documentos que acreditan la deuda', ''), ('responsable', 'Responsable en el despacho', ''), ('fecha', 'Fecha', '')],
    [('importe_alto', 'Importe superior al del juicio verbal (15.000 euros)', False)],
    ['# NOTA: PROCESO MONITORIO', '', 'Acreedor: {{acreedor}}', 'Deudor: {{deudor}}', 'Importe: {{importe}}', 'Responsable: {{responsable}}',
     'Fecha: {{fecha}}',
     '## Cuándo procede', 'Deuda dineraria de cualquier importe, líquida, determinada, vencida y exigible, acreditada por documentos firmados por el '
     'deudor o por facturas, albaranes, certificaciones u otros documentos que habitualmente documentan créditos en la relación entre las partes '
     '(LEC, art. 812.1).', 'Origen de la deuda: {{origen_deuda}}', 'Documentos: {{documentos}}',
     '## Petición inicial', 'La petición expresa la identidad del deudor, los domicilios de acreedor y deudor y el origen y la cuantía de la deuda, '
     'con los documentos del art. 812 (LEC, art. 814.1). Puede extenderse en el impreso o formulario oficial, en papel o en la sede judicial '
     'electrónica: utilizar el impreso vigente; esta nota no lo reproduce. No es preciso abogado ni procurador para la petición inicial (LEC, '
     'arts. 31.2.1.º y 814.2).',
     '## Negociación previa', 'El proceso monitorio es un proceso especial del libro IV de la LEC, ámbito en el que la Ley Orgánica 1/2025 exige '
     'actividad negociadora previa salvo las materias exceptuadas (art. 5.2) [À VÉRIFIER : criterio vigente de los tribunales sobre su exigencia '
     'en la petición inicial monitoria] ; aportar en todo caso el justificante del requerimiento o de la negociación intentada.',
     '## Oposición del deudor', 'Si la cuantía no excede de la del juicio verbal, el asunto sigue por los trámites del juicio verbal (LEC, art. '
     '818.2).',
     '[[si importe_alto]]', 'Si excede: el acreedor debe presentar la demanda de juicio ordinario dentro del mes siguiente al traslado de la oposición ; '
     'de lo contrario, se sobresee con condena en costas (LEC, art. 818.2). Preparar desde ahora la trama «Demanda de juicio ordinario».', '[[fin]]',
     '## Lista de comprobación', '- Documentos de la deuda (art. 812.1) y, en su caso, de la relación duradera (art. 812.2).',
     '- Domicilio actualizado del deudor.', '- Justificante del requerimiento previo o de la negociación intentada.',
     '- Impreso oficial vigente cumplimentado.', '- Cálculo del principal y de los intereses [À VÉRIFIER : intereses reclamables en la petición].',
     '## Cambio legislativo', 'El art. 812 tiene una nueva redacción publicada con efectos el 25 de enero de 2027 (BOE-A-2026-24702) [À VÉRIFIER : '
     'alcance del cambio antes de presentar la petición].'],
    [LEC + ', arts. 31.2.1.º, 812, 814 y 818 — ' + _BOE, LO + ', art. 5.2 — ' + _BOE,
     'Impreso normalizado de petición monitoria — no reproducido ; à vérifier : version officielle en vigueur (sede judicial electrónica)'],
    ('acreedor', 'deudor'))


# ================================================================================================ contrats
ARRENDAMIENTO_LOCAL = _tes(
    'es_arrendamiento_local', CONTRAT, 'arrendamiento-uso-distinto', 'Arrendamientos urbanos', 'Contrato de arrendamiento para uso distinto del de vivienda',
    'Structure d’un bail de local à usage autre que l’habitation (LAU, art. 3) : régime de la volonté des parties puis titre III (art. 29 à 35), '
    'cautionnement de deux mois (art. 36.1), cession et sous-location (art. 32), indemnité de clientèle (art. 34), notifications électroniques.',
    'Contrato de arrendamiento para uso distinto del de vivienda (LAU, art. 3): voluntad de las partes, título III, fianza de dos mensualidades, '
    'cesión y subarriendo, indemnización del art. 34.',
    ('arrendamiento de local', 'contrato de arrendamiento para uso distinto del de vivienda', 'arrendamiento de local de negocio',
     'alquiler de local'),
    [('lugar', 'Lugar', ''), ('fecha', 'Fecha', ''), ('arrendador', 'Arrendador (identificación y representación)', ''),
     ('arrendatario', 'Arrendatario (identificación y representación)', ''), ('finca', 'Finca (dirección, referencia catastral, datos registrales)', ''),
     ('actividad', 'Actividad que se ejercerá en la finca', ''), ('duracion', 'Duración pactada', ''), ('fecha_inicio', 'Fecha de inicio', ''),
     ('renta', 'Renta (importe y periodicidad)', ''), ('forma_pago', 'Forma y plazo de pago', ''), ('actualizacion', 'Actualización de la renta', ''),
     ('fianza', 'Fianza en metálico (dos mensualidades)', ''), ('gastos', 'Gastos, tributos y suministros', ''), ('obras', 'Régimen de obras', ''),
     ('notificaciones', 'Direcciones para notificaciones', '')],
    [('garantia_adicional', 'Garantía adicional a la fianza', False), ('cesion_pactada', 'Régimen pactado de cesión y subarriendo', False),
     ('renuncia_indemnizacion', 'Renuncia a la indemnización del art. 34', False), ('adquisicion_preferente', 'Pacto sobre adquisición preferente', False),
     ('notificaciones_electronicas', 'Notificaciones por dirección electrónica', True), ('mediacion_arbitraje', 'Sumisión a mediación o arbitraje', False)],
    ['# CONTRATO DE ARRENDAMIENTO PARA USO DISTINTO DEL DE VIVIENDA', '', 'En {{lugar}}, a {{fecha}}.',
     '## Partes', 'Arrendador: {{arrendador}}', 'Arrendatario: {{arrendatario}}', '[À COMPLÉTER : facultades de quienes firman en nombre de '
     'personas jurídicas].',
     '## Objeto y destino', 'Finca: {{finca}}', 'Destino primordial: {{actividad}}. Arrendamiento sobre una edificación con destino distinto del de '
     'vivienda (LAU, art. 3) ; quedan excluidos en todo caso los que tengan por objeto el alojamiento u hospedaje de personas (art. 3.2).',
     '## Régimen jurídico', 'Se rige por la voluntad de las partes, en su defecto por el título III de la LAU (arts. 29 a 35) y supletoriamente por el '
     'Código Civil, con sujeción imperativa a los títulos I y IV (LAU, art. 4.1 y 4.3). Toda exclusión de un precepto de la ley, cuando sea posible, se '
     'hace de forma expresa respecto de cada uno (art. 4.4).',
     '## Duración', '{{duracion}}, desde el {{fecha_inicio}}. [À COMPLÉTER : prórrogas, preaviso y desistimiento].',
     '## Renta', '{{renta}}. Pago: {{forma_pago}}.', 'Actualización: {{actualizacion}} [À VÉRIFIER : índice de referencia y límites aplicables a la '
     'fecha del contrato].',
     '## Fianza', '{{fianza}}. Fianza obligatoria en metálico equivalente a dos mensualidades de renta (LAU, art. 36.1) [À VÉRIFIER : depósito de la '
     'fianza ante el organismo de la comunidad autónoma].',
     '[[si garantia_adicional]]', '## Garantía adicional', '[À COMPLÉTER : aval bancario, depósito o garantía personal, importe y duración] '
     '[À VÉRIFIER : régimen de las garantías adicionales en la LAU].', '[[fin]]',
     '## Gastos', '{{gastos}}', '## Obras', '{{obras}}',
     '[[si !cesion_pactada]]', '## Cesión y subarriendo', 'Ejerciéndose una actividad empresarial o profesional, el arrendatario puede subarrendar o '
     'ceder sin consentimiento del arrendador, con elevación de renta del 10 % (subarriendo parcial) o del 20 % (cesión o subarriendo total) y '
     'notificación fehaciente en el plazo de un mes (LAU, art. 32).', '[[fin]]',
     '[[si cesion_pactada]]', '## Cesión y subarriendo', '[À COMPLÉTER : régimen pactado, que excluye expresamente el art. 32 de la LAU en lo que '
     'proceda (art. 4.4)].', '[[fin]]',
     '[[si renuncia_indemnizacion]]', '## Indemnización al término del contrato', 'El arrendatario renuncia expresamente a la indemnización prevista en '
     'el art. 34 de la LAU (LAU, art. 4.3 y 4.4) [À VÉRIFIER : validez y alcance de la renuncia].', '[[fin]]',
     '[[si !renuncia_indemnizacion]]', '## Indemnización al término del contrato', 'Rige el art. 34 de la LAU (actividad comercial de venta al '
     'público durante los últimos cinco años y voluntad de renovar manifestada con cuatro meses de antelación).', '[[fin]]',
     '[[si adquisicion_preferente]]', '## Adquisición preferente', '[À COMPLÉTER : pacto sobre los derechos de tanteo y retracto del arrendatario] '
     '[À VÉRIFIER : precepto del título III aplicable y forma de la renuncia].', '[[fin]]',
     '## Enajenación de la finca', 'El adquirente queda subrogado en los derechos y obligaciones del arrendador, salvo que concurran en él los '
     'requisitos del art. 34 de la Ley Hipotecaria (LAU, art. 29).',
     '## Resolución', 'Causas de resolución de pleno derecho del art. 35 de la LAU ; [À COMPLÉTER : otras causas pactadas].',
     '## Notificaciones', '{{notificaciones}}',
     '[[si notificaciones_electronicas]]', 'Las partes señalan una dirección electrónica para las notificaciones, con garantía de autenticidad y '
     'constancia fehaciente de la remisión y recepción íntegras (LAU, art. 4.6).', '[[fin]]',
     '[[si mediacion_arbitraje]]', '## Mediación o arbitraje', '[À COMPLÉTER : institución y reglas] (LAU, art. 4.5).', '[[fin]]',
     '## Reforma de 2026', '[À VÉRIFIER : la LAU fue modificada en octubre de 2026 (entre otras, nueva redacción de los arts. 3 y 4 en vigor desde '
     'el 8 de octubre de 2026): comprobar las cláusulas a la fecha de firma].',
     '', 'Firmado en {{lugar}}, a {{fecha}}.', 'El arrendador', 'El arrendatario'],
    ['Ley 29/1994, de Arrendamientos Urbanos (LAU), arts. 3, 4, 29, 32, 34, 35 y 36.1 (redacción vigente desde el 8 de octubre de 2026) — ' + _BOE],
    ('arrendador', 'arrendatario'))

NOTA_CONTRATO_TRABAJO = _tes(
    'es_nota_contrato_trabajo', CONSEIL, 'nota-contratacion-laboral', 'Laboral', 'Nota de contratación laboral y lista de comprobación',
    'Note d’accompagnement d’une embauche de droit espagnol : le contrat se rédige sur le modèle officiel du SEPE en vigueur (non reproduit), '
    'communication à l’office public de l’emploi dans les 10 jours (ET, art. 8.3), copie de base, période d’essai (art. 14.1).',
    'Nota de contratación: modelo oficial del SEPE vigente, forma escrita (ET, art. 8.2), comunicación en diez días (art. 8.3), copia básica '
    '(art. 8.4) y periodo de prueba (art. 14.1).',
    ('nota de contratación', 'contrato de trabajo', 'lista de comprobación contratación', 'Contrat@'),
    [('empresa', 'Empresa', ''), ('trabajador', 'Persona trabajadora', ''), ('puesto', 'Puesto y funciones', ''),
     ('modalidad', 'Modalidad de contrato', ''), ('convenio', 'Convenio colectivo aplicable', ''), ('fecha_inicio', 'Fecha de inicio', ''),
     ('jornada', 'Jornada', ''), ('salario', 'Salario', ''), ('periodo_prueba', 'Periodo de prueba', ''), ('responsable', 'Responsable en el despacho', ''),
     ('fecha', 'Fecha', '')],
    [('temporal', 'Contrato de duración determinada', False), ('tiempo_parcial', 'Contrato a tiempo parcial', False),
     ('representacion_legal', 'Existe representación legal de las personas trabajadoras', True)],
    ['# NOTA DE CONTRATACIÓN LABORAL', '', 'Empresa: {{empresa}}', 'Persona trabajadora: {{trabajador}}', 'Responsable: {{responsable}}',
     'Fecha: {{fecha}}',
     '## Modelo de contrato', 'El contrato se formaliza en el modelo oficial vigente del Servicio Público de Empleo Estatal (SEPE) para la modalidad '
     'elegida: esta nota no lo reproduce. [À VÉRIFIER : modelo oficial vigente en la web del SEPE a la fecha de la contratación].',
     '## Datos para cumplimentar el modelo', 'Puesto y funciones: {{puesto}}', 'Modalidad: {{modalidad}}', 'Convenio colectivo: {{convenio}}',
     'Inicio: {{fecha_inicio}}', 'Jornada: {{jornada}}', 'Salario: {{salario}}', 'Periodo de prueba: {{periodo_prueba}}',
     '## Forma escrita', 'Deben constar por escrito, entre otros, los contratos a tiempo parcial, fijos-discontinuos, de relevo, formativos y los de '
     'duración determinada superior a cuatro semanas ; sin forma escrita exigida, se presume celebrado por tiempo indefinido y a jornada completa, '
     'salvo prueba en contrario (ET, art. 8.2).',
     '[[si tiempo_parcial]]', 'Contrato a tiempo parcial: forma escrita obligatoria (ET, art. 8.2) [À VÉRIFIER : contenido exigido para la '
     'distribución de la jornada].', '[[fin]]',
     '[[si temporal]]', 'Duración determinada: [À VÉRIFIER : causa justificativa y límites de duración (ET, art. 15) a la fecha del contrato].',
     '[[fin]]',
     '## Periodo de prueba', 'Pacto por escrito ; máximo de seis meses para técnicos titulados y de dos meses para las demás personas trabajadoras '
     '(tres meses en empresas de menos de veinticinco personas trabajadoras), salvo convenio colectivo justificado ; en contratos de duración '
     'determinada de seis meses o más, no más de un mes (ET, art. 14.1, redacción vigente desde el 19 de noviembre de 2026).',
     '## Comunicación a la oficina pública de empleo', 'Comunicar el contenido del contrato o de sus prórrogas en los diez días siguientes a su '
     'concertación (ET, art. 8.3), por la aplicación Contrat@ del SEPE [À VÉRIFIER : norma reglamentaria y medio de comunicación vigentes].',
     '[[si representacion_legal]]', '## Copia básica', 'Entregar la copia básica a la representación legal en un plazo no superior a diez días desde la '
     'formalización, para su firma, y remitirla después a la oficina de empleo (ET, art. 8.4).', '[[fin]]',
     '[[si !representacion_legal]]', '## Copia básica', 'Sin representación legal, la copia básica se formaliza igualmente y se remite a la oficina de '
     'empleo (ET, art. 8.4).', '[[fin]]',
     '## Información por escrito', 'Informar por escrito de los elementos esenciales de la relación que no figuren en el contrato (ET, art. 8.5) '
     '[À VÉRIFIER : plazos reglamentarios].',
     '## Seguridad Social', '[À VÉRIFIER : alta previa en la Seguridad Social y plazos aplicables].',
     '## Lista de comprobación', '- Modelo oficial vigente cumplimentado y firmado.', '- Comunicación al SEPE en diez días.', '- Copia básica.',
     '- Alta en la Seguridad Social.', '- Información escrita de los elementos esenciales.',
     '## Reforma de 2026', '[À VÉRIFIER : los arts. 8 y 14 del Estatuto de los Trabajadores tienen nueva redacción desde el 19 de noviembre de 2026 '
     '(BOE-A-2026-24121): revisar los modelos y prácticas anteriores].'],
    ['Real Decreto Legislativo 2/2015, Estatuto de los Trabajadores, arts. 8 y 14.1 (redacción vigente desde el 19 de noviembre de 2026) — ' + _BOE,
     'Modelos de contrato del SEPE y aplicación Contrat@ — no reproducidos ; à vérifier : version officielle en vigueur (sepe.es)'],
    ('empresa', 'persona trabajadora'))


TEMPLATES = [REQUERIMIENTO, PROPUESTA_MASC, DEMANDA_ORDINARIO, CONTESTACION, DEMANDA_VERBAL, MEDIDAS_CAUTELARES, INDICE_DOCUMENTOS, NOTA_MONITORIO,
             ARRENDAMIENTO_LOCAL, NOTA_CONTRATO_TRABAJO]

# ------------------------------------------------------------------------------------------------ questionnaires (format ``_q`` de 5.6.111)
_AIDE_MASC = ('Desde el 3 de abril de 2025 la demanda civil exige, salvo excepción, haber intentado una actividad negociadora previa (LO 1/2025, '
              'art. 5) y aportar el documento que lo acredite (LEC, art. 264.4.º). Marque una sola de las cuatro opciones.')
_AIDE_MASC_DESCR = 'Quién propuso, cuándo, por qué medio, fechas de recepción y de las reuniones, y cómo terminó (LO 1/2025, art. 10).'
_PROCESAL = {'juzgado': 'litiges', 'procurador': 'pouvoirs', 'abogado': 'pouvoirs', 'cuantia': 'economie', 'hechos': 'operation',
             'masc_descripcion': 'conditions', 'suplico': 'operation', 'documentos': 'conditions', 'lugar': 'operation', 'fecha': 'operation'}
_AIDES_MASC = {'masc_cumplido': _AIDE_MASC, 'oferta_vinculante': _AIDE_MASC, 'masc_imposible': _AIDE_MASC, 'masc_exceptuado': _AIDE_MASC,
               'masc_descripcion': _AIDE_MASC_DESCR}

QUESTIONS = {
    'es_requerimiento_pago': _q({'remitente': 'parties', 'destinatario': 'parties', 'domicilio_destinatario': 'parties', 'medio_envio': 'conditions',
                                 'origen_deuda': 'operation', 'documentos': 'conditions', 'importe_principal': 'economie', 'fecha_vencimiento': 'duree',
                                 'plazo_pago': 'duree', 'forma_pago': 'economie'},
                                {'medio_envio': 'Medio que acredite el contenido, la fecha y la recepción (burofax con certificación de texto y acuse).',
                                 'plazo_pago': 'Plazo fijado por el abogado, por ejemplo «diez días naturales».',
                                 'operacion_comercial': 'Solo entre empresas o con la Administración (Ley 3/2004).'},
                                parties=('remitente', 'destinatario'), roles={'remitente': 'client', 'destinatario': 'adverse'}),
    'es_propuesta_masc': _q({'solicitante': 'parties', 'destinatario': 'parties', 'domicilio_destinatario': 'parties', 'medio_envio': 'conditions',
                             'objeto_controversia': 'operation', 'propuesta': 'obligations', 'plazo_aceptacion': 'duree', 'contacto': 'pouvoirs'},
                            {'objeto_controversia': 'Debe coincidir con el objeto del futuro litigio (LO 1/2025, art. 5.1).',
                             'plazo_aceptacion': 'Un mes como mínimo para una oferta vinculante (LO 1/2025, art. 17.4).',
                             'oferta_vinculante': 'Una vez aceptada expresamente, obliga al oferente ; la aceptación es irrevocable (art. 17.1).'},
                            [_signataires('es', 'oferta vinculante confidencial')], ia=True,
                            parties=('solicitante', 'destinatario'), roles={'solicitante': 'client', 'destinatario': 'adverse'}),
    'es_demanda_ordinario': _q({**_PROCESAL, 'demandante': 'parties', 'demandado': 'parties', 'domicilio_demandado': 'parties',
                                'contacto_demandante': 'parties', 'fundamentos_fondo': 'litiges'}, _AIDES_MASC, ia=True,
                               parties=('demandante', 'demandado'), roles={'demandante': 'client', 'demandado': 'adverse'}),
    'es_contestacion_demanda': _q({'juzgado': 'litiges', 'numero_procedimiento': 'litiges', 'procurador': 'pouvoirs', 'abogado': 'pouvoirs',
                                   'demandado': 'parties', 'demandante': 'parties', 'contacto_demandado': 'parties', 'fecha_emplazamiento': 'duree',
                                   'admisiones': 'operation', 'negaciones': 'operation', 'hechos_propios': 'operation',
                                   'excepciones_procesales': 'litiges', 'fondo': 'litiges', 'suplico': 'operation', 'documentos': 'conditions'},
                                  {'negaciones': 'Admita o niegue cada hecho de la demanda: el silencio puede valer admisión tácita (LEC, art. 405.2).',
                                   'juicio_verbal': 'Juicio verbal: diez días (LEC, art. 438.1) ; ordinario: veinte días (art. 404.1).'}, ia=True,
                                  parties=('demandado', 'demandante'), roles={'demandado': 'client', 'demandante': 'adverse'}),
    'es_demanda_verbal': _q({**_PROCESAL, 'demandante': 'parties', 'demandado': 'parties', 'domicilio_demandado': 'parties',
                             'contacto_demandante': 'parties', 'fundamentos': 'litiges'},
                            {**_AIDES_MASC, 'sin_profesionales': 'Solo si la cuantía no excede de 2.000 euros (LEC, art. 31.2.1.º).'}, ia=True,
                            parties=('demandante', 'demandado'), roles={'demandante': 'client', 'demandado': 'adverse'}),
    'es_medidas_cautelares': _q({'juzgado': 'litiges', 'procurador': 'pouvoirs', 'abogado': 'pouvoirs', 'solicitante': 'parties',
                                 'contraparte': 'parties', 'pretension_principal': 'operation', 'medidas': 'obligations', 'peligro_mora': 'operation',
                                 'apariencia_derecho': 'operation', 'caucion': 'economie', 'documentos': 'conditions'},
                                {'caucion': 'Tipo de caución y justificación del importe propuesto (LEC, art. 732.3).',
                                 'antes_demanda': 'La demanda debe presentarse en los veinte días siguientes a la adopción (LEC, art. 730.2).'}, ia=True,
                                parties=('solicitante', 'contraparte'), roles={'solicitante': 'client', 'contraparte': 'adverse'}),
    'es_indice_documentos': _q({'juzgado': 'litiges', 'numero_procedimiento': 'litiges', 'parte': 'parties', 'escrito': 'operation',
                                'documentos_procesales': 'conditions', 'documentos_fondo': 'conditions'},
                               {'documento_masc': _AIDE_MASC}, parties=('parte',), roles={'parte': 'client'}),
    'es_nota_monitorio': _q({'acreedor': 'parties', 'deudor': 'parties', 'importe': 'economie', 'origen_deuda': 'operation',
                             'documentos': 'conditions', 'responsable': 'pouvoirs'},
                            {'documentos': 'Documentos firmados por el deudor, facturas, albaranes u otros que documenten la deuda (LEC, art. 812.1).'},
                            parties=('acreedor', 'deudor'), roles={'acreedor': 'client', 'deudor': 'adverse'}),
    'es_arrendamiento_local': _q({'arrendador': 'parties', 'arrendatario': 'parties', 'finca': 'operation', 'actividad': 'operation',
                                  'duracion': 'duree', 'fecha_inicio': 'duree', 'renta': 'economie', 'forma_pago': 'economie',
                                  'actualizacion': 'economie', 'fianza': 'economie', 'gastos': 'economie', 'obras': 'obligations',
                                  'notificaciones': 'conditions'},
                                 {'fianza': 'Dos mensualidades de renta en metálico (LAU, art. 36.1).',
                                  'renuncia_indemnizacion': 'La exclusión de un precepto de la LAU se hace de forma expresa (art. 4.4).'},
                                 [_signataires('es', 'arrendamiento para uso distinto del de vivienda')],
                                 parties=('arrendador', 'arrendatario')),
    'es_nota_contrato_trabajo': _q({'empresa': 'parties', 'trabajador': 'parties', 'puesto': 'operation', 'modalidad': 'operation',
                                    'convenio': 'obligations', 'fecha_inicio': 'duree', 'jornada': 'obligations', 'salario': 'economie',
                                    'periodo_prueba': 'duree', 'responsable': 'pouvoirs'},
                                   {'periodo_prueba': 'Máximos del ET, art. 14.1 (seis meses técnicos titulados, dos meses en los demás casos).'},
                                   parties=('empresa', 'trabajador')),
}

"""5.6.121 (lot PE, cahier § 15) : présentable à des avocats étrangers.

Un avocat allemand, espagnol, anglais (Angleterre et pays de Galles) ou américain qui ouvre AxiorHub avec son droit ne doit rien voir de
français qui ne le concerne pas ; mieux vaut annoncer une limite que faire semblant. Ce module rassemble ce qui sert aux écrans pour un droit
« cadrage seulement » ou ouvert (``juridiction56120.DROITS_CADRAGE`` et, depuis la 5.6.132, ``DROITS_OUVERTS``) :

- ``bandeau_html(desk, lieu, matter_id=None, code=None)`` : bandeau honnête « assistance générale, aucun module vérifié pour ce droit », posé
  là où l'utilisateur d'un tel droit arrive (Aujourd'hui, Paramètres › Droit applicable, premier lancement, fiche du dossier) ; rien pour le
  droit français ni pour le droit québécois (modules métier vérifiés). Textes français traduits à la sortie (``ecrans5632``) : chaque phrase
  est un nœud de texte entier.
- ``donnees_neutres(code, jour)`` : dossier fictif NEUTRE du premier lancement (``premier56121``) dans la langue du droit, avec la devise de son
  profil et les dates au format du profil (AAAA-MM-JJ) : aucune juridiction nommée, aucune institution inventée, aucun article cité, aucune
  taxe calculée. Les noms restent ceux des données fictives (DURAND, MARTIN) ; l'adresse est un exemple (« 1 Example Street »).
- ``code_premier(code)`` : code accepté par le premier écran (``GB-EAW`` → ``UK-EAW``).

Rien de juridique n'est simulé : les modules métier (délais, trames, taxes, registres) de ces droits restent à fournir par un relecteur
local (lot PK, packs de droit) et ne sont pas imités ici.
"""
from datetime import timedelta
from html import escape as e

LANGUE = {'DE': 'de', 'ES': 'es', 'UK-EAW': 'en', 'US': 'en', 'FI': 'fi', 'BE': 'fr', 'CH': 'fr', 'CA-ON': 'en', 'CA-FED': 'en'}
ALIAS = {'GB-EAW': 'UK-EAW'}
# « Vous exercez … » (premier écran) : libellés français, traduits à la sortie
LIEU = {'DE': 'en Allemagne', 'ES': 'en Espagne', 'UK-EAW': 'en Angleterre et au pays de Galles', 'US': 'aux États-Unis', 'FI': 'en Finlande',
        'BE': 'en Belgique', 'CH': 'en Suisse', 'CA-ON': 'en Ontario', 'CA-FED': 'en droit fédéral canadien'}
PHRASE_BANDEAU = ('AxiorHub vous aide à lire, classer, rédiger et relire. Les délais, les taxes, les registres et les modèles propres à ce '
                  'droit ne sont pas fournis : vérifiez-les vous-même.')
# 5.6.132 : droits ouverts — la mention reste visible, rien n'est bloqué
PHRASE_OUVERT = ('Délais de procédure, jours fériés, taxes et registres de ce droit : tirés des textes officiels, non relus par un avocat du pays. '
                 'Vérifiez-les avant usage.')
LIEN_BANDEAU = 'Ce qui est pris en charge'
# « Et pour votre cabinet ? » (premier écran) : carte « Droit applicable » pour un droit « cadrage seulement »
APPORT_DROIT = ('Le droit de votre cabinet règle le cadrage de l’IA, la langue, le fuseau et la devise ; aucun module vérifié pour ce droit '
                '(délais, taxes, registres). Un dossier peut relever d’un autre droit.')
APPORT_OUVERT = ('Le droit de votre cabinet règle le cadrage de l’IA, la langue, le fuseau, la devise, les taxes, les jours fériés et les délais ; '
                 'règles tirées des textes officiels, à vérifier. Un dossier peut relever d’un autre droit.')


def code_premier(code):
    code = str(code or '')
    return ALIAS.get(code, code)


def autre_droit(code):
    """Droit sans les modules propres à la France ou au Québec : « cadrage seulement » ou, depuis la 5.6.132, droit ouvert. Mêmes écrans
    masqués, même dossier fictif neutre ; seule la mention diffère."""
    from .juridiction56120 import sans_modules_nationaux
    return sans_modules_nationaux(code_premier(code))


def apport_droit(code):
    from .juridiction56120 import droit_ouvert
    return APPORT_OUVERT if droit_ouvert(code_premier(code)) else APPORT_DROIT


def droit_vu(desk, matter_id=None):
    """Droit qui s'applique à l'écran (dossier, sinon cabinet) ; FR en cas de panne (aucun bandeau)."""
    try:
        from .juridiction56120 import droit
        return droit(desk, matter_id)
    except Exception:   # noqa: BLE001
        return 'FR'


def bandeau_html(desk, lieu, matter_id=None, code=None, prefix=None):
    """Bandeau honnête pour un droit « cadrage seulement » ou ouvert (5.6.132 : « règles tirées des textes officiels, à vérifier ») ; '' pour FR, CA-QC ou en cas de panne. ``lieu`` : nom court de l'écran
    (attribut ``data-pe121-lieu``). ``prefix`` : ajoute le lien vers Paramètres › Cabinet › Droit applicable."""
    try:
        from .juridiction56120 import droit_ouvert, libelle_affiche, note_droit
        code = code_premier(code) if code else droit_vu(desk, matter_id)
        if not autre_droit(code):
            return ''
        lien = ''
        if prefix is not None:
            lien = ' <a class="pe121-lien" href="%s">%s</a>' % (e(prefix + '/parametres?rubrique=cabinet#juridiction56120', quote=True), e(LIEN_BANDEAU))
        return ('<aside class="ax-alert pe121-bandeau" role="note" data-pe121-bandeau="%s" data-pe121-lieu="%s"><p><strong>%s</strong> — '
                '<span>%s</span></p><p>%s%s</p></aside>') % (e(code, quote=True), e(lieu, quote=True), e(libelle_affiche(code)), e(note_droit(code)),
                                                            e(PHRASE_OUVERT if droit_ouvert(code) else PHRASE_BANDEAU), lien)
    except Exception:   # noqa: BLE001 — un bandeau ne fait jamais tomber une page
        return ''


# ================================================================================================ dossier fictif neutre
# Mêmes faits que le dossier fictif français (travaux de rénovation impayés, réception contestée, expertise demandée), sans juridiction ni
# référence de procédure : chaque droit garde ses mots courants (Klageerwiderung, contestación a la demanda, defence, answer), aucun article.
NEUTRE = {
    'FI': {   # 5.6.122 (lot FI) : dossier fictif finlandais (texte « non relu »)
        'titre': 'DURAND Rakennus Oy vs. MARTIN Kiinteistöt Oy', 'client': 'DURAND Rakennus Oy', 'adverses': ['MARTIN Kiinteistöt Oy'],
        'juridiction': 'Riita-asia vireillä (kuvitteellinen asia, tuomioistuinta ei mainita)',
        'resume': ('Toimeksianto: korjausurakan avoimen loppusumman (48 600 €) periminen; MARTIN Kiinteistöt Oy kiistää työn vastaanoton. '
                   'Kanne on nostettu, ja asia on vireillä.'),
        'chronologie': [(-120, 'Rakennuksen Esimerkkikatu 1 korjaustyöt valmistuivat.'), (-95, 'Loppulasku 48 600 €:sta lähetettiin.'),
                        (-60, 'Maksukehotus määräaikoineen lähetettiin MARTIN Kiinteistöt Oy:lle, eikä siihen vastattu.'),
                        (-30, 'Haastehakemus jätettiin ja annettiin tiedoksi.'),
                        (-7, 'MARTIN Kiinteistöt Oy:n vastaus saapui: se kiistää vastaanoton ja pyytää asiantuntijalausuntoa.')],
        'pieces': [('Todiste 1 - Urakkasopimus.pdf', 'Urakkasopimus', ['DURAND Rakennus Oy:n ja MARTIN Kiinteistöt Oy:n välillä.',
                                                                    'Kohde: rakennuksen Esimerkkikatu 1 korjaus.',
                                                                    'Kokonaishinta: 162 000 €, maksetaan työn edistymisen mukaan.',
                                                                    'Vastaanotto: yhteinen pöytäkirja, johon mahdolliset huomautukset kirjataan.']),
                   ('Todiste 2 - Vastaanottopöytäkirja.pdf', 'Vastaanottopöytäkirja', ['Vastaanotto kahdella vähäisellä huomautuksella (aulan '
                                                                                       'maalaus, oven säätö).', 'Molempien osapuolten allekirjoittama.']),
                   ('Todiste 3 - Maksukehotus.pdf', 'Maksukehotus määräaikoineen', [
                       'Pyydämme teitä maksamaan 48 600 € kahdeksan päivän kuluessa.',
                       'Muussa tapauksessa päämiehemme ryhtyy oikeudellisiin toimiin ilman eri ilmoitusta.']),
                   ('Todiste 4 - Vastaus.pdf', 'MARTIN Kiinteistöt Oy:n vastaus', [
                       'MARTIN Kiinteistöt Oy katsoo, ettei töitä ole vastaanotettu.',
                       'Se pyytää asiantuntijalausuntoa ja kanteen hylkäämistä.'])],
        'reference': 'Todiste %d', 'motif': r'Todiste\s+(\d+)', 'completer': '[TÄYDENNETTÄVÄ', 'objet': ('asia',),
        'cabinet': {'nom': '[Asianajotoimistonne]', 'avocate': '[Nimenne], asianajaja'},
        'courriel': {'de': 'J. DURAND <johto@durand-rakennus.example.test>', 'objet': 'DURAND vs. MARTIN — sovinto?',
                     'texte': 'Hei,\n\njos MARTIN Kiinteistöt Oy tarjoaa maksavansa heti 40 000 €, pitäisikö meidän hyväksyä? Haluaisin keskustella '
                              'tästä kanssanne.\n\nJ. DURAND'},
        'langue_consigne': 'finnois', 'note_reel': 'AxiorHubin kuvitteellisesta asiasta laatima luonnos, tarkistettava ennen käyttöä.',
        'note_simule': 'Kuvitteellista asiaa varten etukäteen laadittu esimerkki: tekoäly ei ole kirjoittanut tätä tekstiä.',
        'titre_docx': 'kuvitteellinen asia',
        'exemple': (
            'Asia: MARTIN Kiinteistöt Oy:n sovintotarjous — DURAND Rakennus Oy vs. MARTIN Kiinteistöt Oy\n\n'
            'Hyvä herra DURAND,\n\n'
            'Kysytte, pitäisikö teidän hyväksyä 40 000 €:n välitön maksu, jos MARTIN Kiinteistöt Oy sitä tarjoaa.\n\n'
            'Saatavamme on 48 600 €, urakkasopimuksen mukainen loppusumma (Todiste 1). Vastaanottopöytäkirjan ovat allekirjoittaneet molemmat '
            'osapuolet kahdella vähäisellä huomautuksella (Todiste 2). Tämä on asian keskeinen kohta, sillä MARTIN Kiinteistöt Oy kiistää '
            'vastauksessaan vastaanoton ja pyytää asiantuntijalausuntoa (Todiste 4).\n\n'
            '40 000 €:n hyväksyminen tarkoittaisi 8 600 €:sta eli noin 18 %:sta saatavasta luopumista välitöntä maksua ja riidan päättymistä '
            'vastaan: ei asiantuntijalausuntoa, ei odotusta tuomioon ja sen täytäntöönpanoon. Hylkääminen tarkoittaa koko saatavan tavoittelemista '
            'korkoineen ja kuluineen, mutta asiantuntijalausunnon aiheuttaman viiveen uhalla, jos tuomioistuin sellaisen määrää.\n\n'
            'Suosittelen, ettei tarjousta hylätä heti: vastatarjous noin [TÄYDENNETTÄVÄ: hyväksyttävänä pitämänne summa], maksettavaksi kahdeksan '
            'päivän kuluessa, ja sovinto, joka ratkaisee myös kaksi huomautusta, vaikuttaa minusta parhaalta tasapainolta.\n\n'
            'Ehdotan, että keskustelemme tästä [TÄYDENNETTÄVÄ: tapaamisen ajankohta]. Mitään vastausta ei lähetetä MARTIN Kiinteistöt Oy:lle '
            'ilman suostumustanne.\n\n'
            'Ystävällisin terveisin\n\n'
            '[Nimenne], asianajaja\n[Asianajotoimistonne]'),
    },
    'DE': {
        'titre': 'DURAND Bau GmbH ./. MARTIN Immobilien GmbH', 'client': 'DURAND Bau GmbH', 'adverses': ['MARTIN Immobilien GmbH'],
        'juridiction': 'Zivilverfahren anhängig (fiktive Akte, kein Gericht angegeben)',
        'resume': ('Mandat: Einziehung des offenen Restbetrags aus Renovierungsarbeiten (48.600 €); die MARTIN Immobilien GmbH bestreitet die '
                   'Abnahme der Arbeiten. Klage erhoben, Verfahren läuft.'),
        'chronologie': [(-120, 'Abschluss der Renovierungsarbeiten am Gebäude Musterstraße 1.'), (-95, 'Schlussrechnung über 48.600 € übermittelt.'),
                        (-60, 'Zahlungsaufforderung mit Fristsetzung an die MARTIN Immobilien GmbH, ohne Antwort.'), (-30, 'Klage erhoben und zugestellt.'),
                        (-7, 'Klageerwiderung der MARTIN Immobilien GmbH eingegangen: Bestreiten der Abnahme, Antrag auf ein Sachverständigengutachten.')],
        'pieces': [('Anlage 1 - Bauvertrag.pdf', 'Bauvertrag', ['Zwischen der DURAND Bau GmbH und der MARTIN Immobilien GmbH.',
                                                               'Gegenstand: Renovierung des Gebäudes Musterstraße 1.',
                                                               'Pauschalpreis: 162.000 €, zahlbar nach Baufortschritt.',
                                                               'Abnahme: gemeinsames Protokoll, etwaige Vorbehalte werden aufgeführt.']),
                   ('Anlage 2 - Abnahmeprotokoll.pdf', 'Abnahmeprotokoll', ['Abnahme mit zwei geringfügigen Vorbehalten (Anstrich der Eingangshalle, '
                                                                            'Einstellung einer Tür).', 'Von beiden Parteien unterzeichnet.']),
                   ('Anlage 3 - Zahlungsaufforderung.pdf', 'Zahlungsaufforderung mit Fristsetzung', [
                       'Wir fordern Sie auf, den Betrag von 48.600 € innerhalb von acht Tagen zu zahlen.',
                       'Andernfalls wird unsere Mandantin ohne weitere Ankündigung gerichtliche Schritte einleiten.']),
                   ('Anlage 4 - Klageerwiderung.pdf', 'Klageerwiderung der MARTIN Immobilien GmbH', [
                       'Die MARTIN Immobilien GmbH trägt vor, die Arbeiten seien nicht abgenommen worden.',
                       'Sie beantragt ein Sachverständigengutachten und die Abweisung der Klage.'])],
        'reference': 'Anlage %d', 'motif': r'Anlage\s+(\d+)', 'completer': '[ZU ERGÄNZEN', 'objet': ('betreff',),
        'cabinet': {'nom': '[Ihre Kanzlei]', 'avocate': '[Ihr Name], Rechtsanwalt'},
        'courriel': {'de': 'J. DURAND <direction@durand-bau.example.test>', 'objet': 'DURAND ./. MARTIN — außergerichtliche Einigung?',
                     'texte': 'Guten Tag,\n\nwenn die MARTIN Immobilien GmbH anbietet, sofort 40.000 € zu zahlen, sollen wir annehmen? Ich würde das gern '
                              'mit Ihnen besprechen.\n\nJ. DURAND'},
        'langue_consigne': 'allemand', 'note_reel': 'Von AxiorHub an einer fiktiven Akte vorbereiteter Entwurf, vor jeder Verwendung zu prüfen.',
        'note_simule': 'Für die fiktive Akte im Voraus vorbereitetes Beispiel: Keine KI hat diesen Text verfasst.', 'titre_docx': 'fiktive Akte',
        'exemple': (
            'Betreff: Vergleichsangebot der MARTIN Immobilien GmbH — DURAND Bau GmbH ./. MARTIN Immobilien GmbH\n\n'
            'Sehr geehrter Herr DURAND,\n\n'
            'Sie fragen, ob Sie eine sofortige Zahlung von 40.000 € annehmen sollten, wenn die MARTIN Immobilien GmbH sie anbietet.\n\n'
            'Unsere Forderung beläuft sich auf 48.600 €, den Restbetrag aus dem Bauvertrag (Anlage 1). Das Abnahmeprotokoll wurde von beiden '
            'Parteien unterzeichnet, mit zwei geringfügigen Vorbehalten (Anlage 2). Das ist der zentrale Punkt der Akte, denn die MARTIN Immobilien '
            'GmbH bestreitet in ihrer Klageerwiderung die Abnahme und beantragt ein Sachverständigengutachten (Anlage 4).\n\n'
            '40.000 € anzunehmen hieße, auf 8.600 € zu verzichten, also auf rund 18 % der Forderung, im Gegenzug für eine sofortige Zahlung und das '
            'Ende des Rechtsstreits: kein Gutachten, kein Warten auf das Urteil und seine Vollstreckung. Abzulehnen heißt, die volle Forderung nebst '
            'Zinsen und Kosten anzustreben, allerdings mit der Verzögerung durch ein Gutachten, falls das Gericht es anordnet.\n\n'
            'Ich empfehle, das Angebot nicht sofort abzulehnen: Ein Gegenangebot von etwa [ZU ERGÄNZEN: Betrag, den Sie für annehmbar halten], '
            'zahlbar innerhalb von acht Tagen, mit einem Vergleich, der auch die beiden Vorbehalte regelt, erscheint mir als der beste Ausgleich.\n\n'
            'Ich schlage vor, dass wir darüber [ZU ERGÄNZEN: Termin der Besprechung] sprechen. Ohne Ihre Zustimmung geht keine Antwort an die '
            'MARTIN Immobilien GmbH.\n\n'
            'Mit freundlichen Grüßen\n\n'
            '[Ihr Name], Rechtsanwalt\n[Ihre Kanzlei]'),
    },
    'ES': {
        'titre': 'DURAND Construcciones S.L. c. MARTIN Inmobiliaria S.L.', 'client': 'DURAND Construcciones S.L.', 'adverses': ['MARTIN Inmobiliaria S.L.'],
        'juridiction': 'Procedimiento civil en curso (expediente ficticio, sin órgano judicial indicado)',
        'resume': ('Encargo: reclamación del saldo impagado de unas obras de reforma (48.600 €); MARTIN Inmobiliaria S.L. discute la recepción de la '
                   'obra. Demanda presentada; procedimiento en curso.'),
        'chronologie': [(-120, 'Fin de las obras de reforma del edificio de la calle Ejemplo, 1.'), (-95, 'Factura final de 48.600 € remitida.'),
                        (-60, 'Requerimiento de pago a MARTIN Inmobiliaria S.L., sin respuesta.'), (-30, 'Demanda presentada y notificada.'),
                        (-7, 'Contestación a la demanda de MARTIN Inmobiliaria S.L. recibida: discute la recepción de la obra y solicita una prueba pericial.')],
        'pieces': [('Documento 1 - Contrato de obra.pdf', 'Contrato de obra', ['Entre DURAND Construcciones S.L. y MARTIN Inmobiliaria S.L.',
                                                                             'Objeto: reforma del edificio de la calle Ejemplo, 1.',
                                                                             'Precio cerrado: 162.000 €, pagadero según el avance de las obras.',
                                                                             'Recepción de la obra: acta firmada por ambas partes, con las reservas que procedan.']),
                   ('Documento 2 - Acta de recepcion.pdf', 'Acta de recepción de la obra', ['Obra recibida con dos reservas menores (pintura del vestíbulo, '
                                                                                           'ajuste de una puerta).', 'Firmada por ambas partes.']),
                   ('Documento 3 - Requerimiento de pago.pdf', 'Requerimiento de pago', ['Les requerimos el pago de 48.600 € en el plazo de ocho días.',
                                                                                         'En caso contrario, nuestra cliente acudirá a los tribunales sin más aviso.']),
                   ('Documento 4 - Contestacion a la demanda.pdf', 'Contestación a la demanda de MARTIN Inmobiliaria S.L.', [
                       'MARTIN Inmobiliaria S.L. sostiene que la obra no fue recibida.', 'Solicita una prueba pericial y la desestimación de la demanda.'])],
        'reference': 'Documento n.º %d', 'motif': r'[Dd]ocumento n\.º\s*(\d+)', 'completer': '[POR COMPLETAR', 'objet': ('asunto',),
        'cabinet': {'nom': '[Su despacho]', 'avocate': '[Su nombre], abogado'},
        'courriel': {'de': 'J. DURAND <direccion@durand-construcciones.example.test>', 'objet': 'DURAND c. MARTIN — ¿acuerdo amistoso?',
                     'texte': 'Buenos días:\n\nSi MARTIN Inmobiliaria S.L. propone pagar 40.000 € ahora mismo, ¿deberíamos aceptar? Me gustaría comentarlo '
                              'con usted.\n\nJ. DURAND'},
        'langue_consigne': 'espagnol', 'note_reel': 'Borrador preparado por AxiorHub sobre un expediente ficticio, que debe revisarse antes de cualquier uso.',
        'note_simule': 'Ejemplo preparado de antemano para el expediente ficticio: ninguna IA ha redactado este texto.', 'titre_docx': 'expediente ficticio',
        'exemple': (
            'Asunto: propuesta de acuerdo de MARTIN Inmobiliaria S.L. — DURAND Construcciones S.L. c. MARTIN Inmobiliaria S.L.\n\n'
            'Estimado Sr. DURAND:\n\n'
            'Me pregunta si debe aceptar un pago inmediato de 40.000 € si MARTIN Inmobiliaria S.L. lo propone.\n\n'
            'Nuestra reclamación asciende a 48.600 €, saldo pendiente del contrato de obra (documento n.º 1). El acta de recepción de la obra fue '
            'firmada por ambas partes, con dos reservas menores (documento n.º 2). Es el elemento central del asunto, ya que MARTIN Inmobiliaria S.L. '
            'sostiene en su contestación a la demanda que la obra no fue recibida y solicita una prueba pericial (documento n.º 4).\n\n'
            'Aceptar 40.000 € supondría renunciar a 8.600 €, es decir, alrededor del 18 % de la reclamación, a cambio de un pago inmediato y del fin '
            'del litigio: sin pericial, sin esperar la sentencia ni su ejecución. Rechazarlo supone aspirar a la totalidad, con intereses y costas, '
            'pero con el retraso de una pericial si el tribunal la acuerda.\n\n'
            'Le recomiendo no rechazarlo de entrada: una contraoferta en torno a [POR COMPLETAR: importe que considere aceptable], pagadera en ocho '
            'días, con un acuerdo transaccional que resuelva también las dos reservas, me parece el mejor equilibrio.\n\n'
            'Le propongo que lo comentemos [POR COMPLETAR: fecha de la reunión]. No se enviará ninguna respuesta a MARTIN Inmobiliaria S.L. sin su '
            'conformidad.\n\n'
            'Atentamente,\n\n'
            '[Su nombre], abogado\n[Su despacho]'),
    },
    'UK-EAW': {
        'titre': 'DURAND Construction Ltd v MARTIN Property Ltd', 'client': 'DURAND Construction Ltd', 'adverses': ['MARTIN Property Ltd'],
        'juridiction': 'Civil proceedings pending (fictitious matter, no court specified)',
        'resume': ('Instructions: recovery of the unpaid balance for renovation works (£48,600); MARTIN Property Ltd disputes that the works were '
                   'accepted. Claim issued and served; proceedings ongoing.'),
        'chronologie': [(-120, 'Renovation works completed at the building at 1 Example Street.'), (-95, 'Final invoice for £48,600 sent.'),
                        (-60, 'Letter before claim sent to MARTIN Property Ltd; no reply.'), (-30, 'Claim issued and served.'),
                        (-7, 'Defence of MARTIN Property Ltd received: denies that the works were accepted and asks for expert evidence.')],
        'pieces': [('Document 1 - Building contract.pdf', 'Building contract', ['Between DURAND Construction Ltd and MARTIN Property Ltd.',
                                                                               'Scope: renovation of the building at 1 Example Street.',
                                                                               'Fixed price: £162,000, payable in stages as the works progress.',
                                                                               'Handover: inspection report signed by both parties, listing any snagging items.']),
                   ('Document 2 - Handover report.pdf', 'Handover report', ['Works accepted with two minor snagging items (paintwork in the entrance '
                                                                            'hall, adjustment of a door).', 'Signed by both parties.']),
                   ('Document 3 - Letter before claim.pdf', 'Letter before claim', ['We request payment of £48,600 within eight days.',
                                                                                     'Failing payment, our client will issue proceedings without further notice.']),
                   ('Document 4 - Defence.pdf', 'Defence of MARTIN Property Ltd', ['MARTIN Property Ltd contends that the works were never accepted.',
                                                                                   'It asks for expert evidence and for the claim to be dismissed.'])],
        'reference': 'Document %d', 'motif': r'[Dd]ocument\s+(\d+)', 'completer': '[TO COMPLETE', 'objet': ('subject',),
        'cabinet': {'nom': '[Your firm]', 'avocate': '[Your name], Solicitor'},
        'courriel': {'de': 'J. DURAND <office@durand-construction.example.test>', 'objet': 'DURAND v MARTIN — settle out of court?',
                     'texte': 'Hello,\n\nIf MARTIN Property Ltd offers to pay £40,000 straight away, should we accept? I would like to discuss it with you.'
                              '\n\nJ. DURAND'},
        'langue_consigne': 'anglais britannique', 'note_reel': 'Draft prepared by AxiorHub on a fictitious matter, to be reviewed before any use.',
        'note_simule': 'Example prepared in advance for the fictitious matter: no AI wrote this text.', 'titre_docx': 'fictitious matter',
        'exemple': (
            'Subject: Settlement offer from MARTIN Property Ltd — DURAND Construction Ltd v MARTIN Property Ltd\n\n'
            'Dear Mr DURAND,\n\n'
            'You ask whether you should accept an immediate payment of £40,000 if MARTIN Property Ltd offers it.\n\n'
            'Our claim is for £48,600, the balance due under the building contract (document 1). The handover report was signed by both parties, '
            'with two minor snagging items (document 2). That is the central point of the matter, because MARTIN Property Ltd argues in its '
            'defence that the works were never accepted and asks for expert evidence (document 4).\n\n'
            'Accepting £40,000 would mean giving up £8,600, roughly 18% of the claim, in exchange for immediate payment and an end to the '
            'proceedings: no expert evidence, no wait for judgment or its enforcement. Refusing means pursuing the full amount, with interest and '
            'costs, but with the delay of an expert’s report if the court orders one.\n\n'
            'My recommendation is not to refuse outright: a counter-offer of around [TO COMPLETE: amount you consider acceptable], payable within '
            'eight days, under a settlement agreement that also deals with the two snagging items, seems to me the best balance.\n\n'
            'I suggest we discuss this [TO COMPLETE: meeting date]. No reply will be sent to MARTIN Property Ltd without your approval.\n\n'
            'Yours sincerely,\n\n'
            '[Your name], Solicitor\n[Your firm]'),
    },
    'US': {
        'titre': 'DURAND Construction LLC v. MARTIN Realty LLC', 'client': 'DURAND Construction LLC', 'adverses': ['MARTIN Realty LLC'],
        'juridiction': 'Civil action pending (fictitious matter; state and court not specified)',
        'resume': ('Engagement: collection of the unpaid balance for renovation work ($48,600); MARTIN Realty LLC disputes that the work was accepted. '
                   'Complaint filed and served; the case is pending.'),
        'chronologie': [(-120, 'Renovation work completed at the building at 1 Example Street.'), (-95, 'Final invoice for $48,600 sent.'),
                        (-60, 'Demand letter sent to MARTIN Realty LLC; no response.'), (-30, 'Complaint filed and served.'),
                        (-7, 'Answer of MARTIN Realty LLC received: denies that the work was accepted and requests an expert inspection.')],
        'pieces': [('Exhibit 1 - Construction contract.pdf', 'Construction contract', ['Between DURAND Construction LLC and MARTIN Realty LLC.',
                                                                                      'Scope: renovation of the building at 1 Example Street.',
                                                                                      'Fixed price: $162,000, payable in installments as the work progresses.',
                                                                                      'Acceptance: walk-through report signed by both parties, listing any '
                                                                                      'punch-list items.']),
                   ('Exhibit 2 - Walk-through report.pdf', 'Final walk-through report', ['Work accepted with two minor punch-list items (paint in the '
                                                                                         'lobby, adjustment of a door).', 'Signed by both parties.']),
                   ('Exhibit 3 - Demand letter.pdf', 'Demand letter', ['We demand payment of $48,600 within eight days.',
                                                                       'Otherwise, our client will pursue its legal remedies without further notice.']),
                   ('Exhibit 4 - Answer.pdf', 'Answer of MARTIN Realty LLC', ['MARTIN Realty LLC contends that the work was never accepted.',
                                                                              'It requests an expert inspection and dismissal of the complaint.'])],
        'reference': 'Exhibit %d', 'motif': r'[Ee]xhibit\s+(\d+)', 'completer': '[TO COMPLETE', 'objet': ('re:', 'subject'),
        'cabinet': {'nom': '[Your firm]', 'avocate': '[Your name], Attorney at Law'},
        'courriel': {'de': 'J. DURAND <office@durand-construction.example.test>', 'objet': 'DURAND v. MARTIN — settle out of court?',
                     'texte': 'Hello,\n\nIf MARTIN Realty LLC offers to pay $40,000 right away, should we accept? I would like to discuss it with you.'
                              '\n\nJ. DURAND'},
        'langue_consigne': 'anglais américain', 'note_reel': 'Draft prepared by AxiorHub on a fictitious matter, to be reviewed before any use.',
        'note_simule': 'Example prepared in advance for the fictitious matter: no AI wrote this text.', 'titre_docx': 'fictitious matter',
        'exemple': (
            'Re: Settlement offer from MARTIN Realty LLC — DURAND Construction LLC v. MARTIN Realty LLC\n\n'
            'Dear Mr. DURAND:\n\n'
            'You asked whether you should accept an immediate payment of $40,000 if MARTIN Realty LLC offers it.\n\n'
            'Our claim is for $48,600, the unpaid balance under the construction contract (Exhibit 1). The final walk-through report was signed by '
            'both parties, with two minor punch-list items (Exhibit 2). That is the key point in this matter, because MARTIN Realty LLC argues in '
            'its answer that the work was never accepted and requests an expert inspection (Exhibit 4).\n\n'
            'Accepting $40,000 would mean giving up $8,600, about 18% of the claim, in exchange for immediate payment and the end of the '
            'litigation: no expert inspection, no waiting for a judgment or its enforcement. Refusing means pursuing the full amount, with interest '
            'and costs where recoverable, but with the delay of an expert inspection if one is ordered.\n\n'
            'I recommend that you not reject the offer outright: a counteroffer of around [TO COMPLETE: amount you consider acceptable], payable '
            'within eight days, under a settlement agreement that also resolves the two punch-list items, seems to me the best balance.\n\n'
            'I suggest we discuss this [TO COMPLETE: meeting date]. No response will be sent to MARTIN Realty LLC without your approval.\n\n'
            'Sincerely,\n\n'
            '[Your name], Attorney at Law\n[Your firm]'),
    },
}


def _francophone(client, adverse, montant, prix, offre, ecart, defense, langue):
    """5.6.132 : dossier fictif en français (Belgique, Suisse) : mêmes faits que les autres, aucune juridiction ni aucun article."""
    v = {'a': adverse, 'c': client, 'o': offre, 'm': montant, 'e': ecart, 'd': defense}
    return {
        'titre': '%s c. %s' % (client, adverse), 'client': client, 'adverses': [adverse],
        'juridiction': 'Procédure civile en cours (dossier fictif, juridiction non précisée)',
        'resume': 'Mission : recouvrement du solde impayé de travaux de rénovation (%(m)s) ; %(a)s conteste la réception des travaux. Demande '
                  'introduite et signifiée ; procédure en cours.' % v,
        'chronologie': [(-120, 'Fin des travaux de rénovation de l’immeuble, 1 rue de l’Exemple.'), (-95, 'Envoi de la facture finale de %s.' % montant),
                        (-60, 'Mise en demeure adressée à %s ; sans réponse.' % adverse), (-30, 'Demande introduite et signifiée.'),
                        (-7, '%(d)s de %(a)s : réception des travaux contestée, expertise demandée.' % v)],
        'pieces': [('Pièce 1 - Contrat de travaux.pdf', 'Contrat de travaux',
                    ['Entre %s et %s.' % (client, adverse), 'Objet : rénovation de l’immeuble, 1 rue de l’Exemple.',
                     'Prix forfaitaire : %s, payable selon l’avancement des travaux.' % prix,
                     'Réception : procès-verbal signé par les deux parties, avec la liste des réserves éventuelles.']),
                   ('Pièce 2 - Procès-verbal de réception.pdf', 'Procès-verbal de réception',
                    ['Travaux acceptés avec deux réserves mineures (peinture du hall, réglage d’une porte).', 'Signé par les deux parties.']),
                   ('Pièce 3 - Mise en demeure.pdf', 'Mise en demeure',
                    ['Nous demandons le paiement de %s dans les huit jours.' % montant, 'À défaut, notre client agira en justice sans autre avis.']),
                   ('Pièce 4 - %s.pdf' % defense, '%(d)s de %(a)s' % v,
                    ['%s soutient que les travaux n’ont jamais été acceptés.' % adverse, 'Elle demande une expertise et le rejet de la demande.'])],
        'reference': 'Pièce %d', 'motif': r'[Pp]i[èe]ce\s+(\d+)', 'completer': '[À COMPLÉTER', 'objet': ('objet', 'concerne'),
        'cabinet': {'nom': '[Votre cabinet]', 'avocate': '[Votre nom], avocat'},
        'courriel': {'de': 'J. DURAND <bureau@durand-construction.example.test>', 'objet': 'DURAND c. MARTIN — trouver un accord ?',
                     'texte': 'Bonjour,\n\nSi %(a)s propose de payer %(o)s tout de suite, devons-nous accepter ? Je voudrais en parler avec vous.\n\n'
                              'J. DURAND' % v},
        'langue_consigne': langue, 'note_reel': 'Projet préparé par AxiorHub sur un dossier fictif, à relire avant tout usage.',
        'note_simule': 'Exemple préparé à l’avance pour le dossier fictif : aucune IA n’a écrit ce texte.', 'titre_docx': 'dossier fictif',
        'exemple': (
            'Objet : proposition d’accord de %(a)s — %(c)s c. %(a)s\n\n'
            'Monsieur,\n\n'
            'Vous me demandez s’il faut accepter un paiement immédiat de %(o)s, si %(a)s le propose.\n\n'
            'Notre demande porte sur %(m)s, solde dû selon le contrat de travaux (pièce 1). Le procès-verbal de réception a été signé par les deux '
            'parties, avec deux réserves mineures (pièce 2). C’est le point central du dossier : %(a)s soutient dans ses écritures que les travaux '
            'n’ont jamais été acceptés et demande une expertise (pièce 4).\n\n'
            'Accepter %(o)s revient à abandonner %(e)s, soit environ 18 %% de la demande, contre un paiement immédiat et la fin de la procédure : '
            'pas d’expertise, pas d’attente d’un jugement ni de son exécution. Refuser permet de demander la totalité, avec les intérêts et les '
            'frais, mais avec le délai d’une expertise si elle est ordonnée.\n\n'
            'Je vous recommande de ne pas refuser d’emblée : une contre-proposition d’environ [À COMPLÉTER : montant que vous jugez acceptable], '
            'payable dans les huit jours, dans une convention qui règle aussi les deux réserves, me paraît le meilleur équilibre.\n\n'
            'Je vous propose d’en parler [À COMPLÉTER : date du rendez-vous]. Aucune réponse ne sera adressée à %(a)s sans votre accord.\n\n'
            'Je vous prie d’agréer, Monsieur, mes salutations distinguées.\n\n'
            '[Votre nom], avocat\n[Votre cabinet]') % v,
    }


# 5.6.132 : dossier fictif canadien de common law (Ontario, fédéral) : le texte anglais, avec les mots et la monnaie du Canada
_MOTS_CANADA = (('£', '$'), ('letter before claim', 'demand letter'), ('Letter before claim', 'Demand letter'),
                ('Defence of', 'Statement of defence of'), ('- Defence.pdf', '- Statement of defence.pdf'), ('in its defence', 'in its statement of defence'),
                ('snagging items', 'deficiencies'), ('Construction Ltd', 'Construction Inc.'), ('Property Ltd', 'Realty Inc.'), ('Inc..', 'Inc.'),
                ('Solicitor', 'Barrister and Solicitor'), ('Mr DURAND', 'Mr. DURAND'), ('DURAND v MARTIN', 'DURAND v. MARTIN'), ('Inc. v ', 'Inc. v. '),
                ('anglais britannique', 'anglais canadien'))


def _au_canada(valeur):
    if isinstance(valeur, str):
        for a, b in _MOTS_CANADA:
            valeur = valeur.replace(a, b)
        return valeur
    if isinstance(valeur, dict):
        return {k: _au_canada(v) for k, v in valeur.items()}
    if isinstance(valeur, (list, tuple)):
        return type(valeur)(_au_canada(v) for v in valeur)
    return valeur


NEUTRE['BE'] = _francophone('DURAND Construction SRL', 'MARTIN Immobilier SRL', '48.600 €', '162.000 €', '40.000 €', '8.600 €', 'Conclusions',
                            'français de Belgique')
NEUTRE['CH'] = _francophone('DURAND Construction Sàrl', 'MARTIN Immobilier SA', 'CHF 48’600', 'CHF 162’000', 'CHF 40’000', 'CHF 8’600', 'Réponse',
                            'français de Suisse')
NEUTRE['CA-ON'] = _au_canada(NEUTRE['UK-EAW'])
NEUTRE['CA-FED'] = _au_canada(NEUTRE['UK-EAW'])


def donnees_neutres(code, jour, dossier_id='DOS-001'):
    """Données du dossier fictif neutre (mêmes clés que ``premier56121.donnees_fictives``), dates au format du profil (AAAA-MM-JJ)."""
    code = code_premier(code)
    n = NEUTRE[code]
    chrono = [((jour + timedelta(days=int(j))).strftime('%Y-%m-%d'), str(t)) for j, t in n['chronologie']]
    pieces = [{'numero': i, 'fichier': p[0], 'titre': p[1], 'texte': ' '.join(p[2]), 'reference': n['reference'] % i} for i, p in enumerate(n['pieces'], 1)]
    return {'droit': code, 'langue': LANGUE[code], 'cabinet': dict(n['cabinet']),
            'dossier': {'id': dossier_id, 'titre': n['titre'], 'client': n['client'], 'juridiction': n['juridiction'], 'rg': '', 'resume': n['resume'],
                        'chronologie': chrono, 'adverses': list(n['adverses'])},
            'courriel': dict(n['courriel']), 'pieces': pieces, 'autres': [], 'neutre': True}


def exemple(code):
    return NEUTRE[code_premier(code)]['exemple']


def motif_piece(code):
    return NEUTRE[code_premier(code)]['motif']


def marque_completer(code):
    return NEUTRE[code_premier(code)]['completer']


def debut_objet(code):
    return NEUTRE[code_premier(code)]['objet']


def notes_docx(code):
    n = NEUTRE[code_premier(code)]
    return n['note_reel'], n['note_simule'], n['titre_docx']


def langue_consigne(code):
    return NEUTRE[code_premier(code)]['langue_consigne']

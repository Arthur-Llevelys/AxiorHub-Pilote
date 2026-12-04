"""5.6.117 (lot C, C1) : trames Word d'exemple de la convention d'honoraires et de la lettre de mission (mission de conseil).

Décision (cahier 5.6.117, C1, validé le 2026-12-04) : le document est produit avec le MODÈLE WORD DU CABINET (``modele_docx56109`` :
zones « axh:… » remplies dans une copie, styles, numérotation, en-têtes et pieds recopiés à l'identique, contrôle avant et après écriture).
Ces deux trames ne servent qu'à démarrer : elles montrent les zones reconnues par le questionnaire (``questionnaire56117.ZONES``) avec un
en-tête, un pied de page, des styles et une numérotation des articles. Elles sont importées comme modèles « à valider » (marqués
« exemple ») : l'avocat les relit, les remplace par les modèles de son cabinet ou les valide en connaissance de cause.

Garanties : paquet construit en mémoire, octets identiques d'un appel à l'autre (dates d'archive fixes), aucune relation externe, aucune
macro, aucun champ Word. Limites : ce NE SONT PAS des actes conformes ; le texte fixe est volontairement générique (« à adapter ») et ne
cite aucune règle déontologique ni aucun barème. Police : Times New Roman (Liberation Serif sous Linux, mêmes métriques) ; essai du
2026-12-04 : avec Cambria, le PDF produit par LibreOffice sous Windows rend un texte extrait déformé (accents), que la relecture du PDF
signale alors « à relire ».
"""
from html import escape as e
import io
import zipfile

W = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
DATE_ARCHIVE = (2026, 12, 4, 0, 0, 0)

CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                 '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                 '<Default Extension="xml" ContentType="application/xml"/>'
                 '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
                 '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
                 '<Override PartName="/word/numbering.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"/>'
                 '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
                 '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
                 '</Types>')
RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        '</Relationships>')
DOC_RELS = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering" Target="numbering.xml"/>'
            '<Relationship Id="rId3" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/header" Target="header1.xml"/>'
            '<Relationship Id="rId4" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/footer" Target="footer1.xml"/>'
            '</Relationships>')
STYLES = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<w:styles xmlns:w="%s">'
          '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman" w:cs="Times New Roman"/><w:sz w:val="22"/><w:lang w:val="fr-FR"/></w:rPr>'
          '</w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120"/><w:jc w:val="both"/></w:pPr></w:pPrDefault></w:docDefaults>'
          '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Titre"><w:name w:val="Title"/><w:basedOn w:val="Normal"/><w:pPr><w:jc w:val="center"/>'
          '<w:spacing w:after="240"/></w:pPr><w:rPr><w:b/><w:caps/><w:sz w:val="30"/></w:rPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="Article"><w:name w:val="heading 1"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/>'
          '<w:numPr><w:numId w:val="1"/></w:numPr><w:spacing w:before="240" w:after="120"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="Corps"><w:name w:val="Corps du texte"/><w:basedOn w:val="Normal"/></w:style>'
          '<w:style w:type="paragraph" w:styleId="Partie"><w:name w:val="Partie"/><w:basedOn w:val="Normal"/><w:pPr><w:ind w:left="567"/></w:pPr>'
          '<w:rPr><w:b/></w:rPr></w:style>'
          '<w:style w:type="paragraph" w:styleId="Signature"><w:name w:val="Signature"/><w:basedOn w:val="Normal"/><w:pPr><w:spacing w:before="480"/>'
          '</w:pPr></w:style>'
          '</w:styles>') % W
NUMBERING = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<w:numbering xmlns:w="%s"><w:abstractNum w:abstractNumId="0"><w:lvl w:ilvl="0"><w:start w:val="1"/><w:numFmt w:val="decimal"/>'
             '<w:lvlText w:val="Article %%1 —"/><w:lvlJc w:val="left"/></w:lvl></w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
             '</w:numbering>') % W
HEADER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:i/>'
          '<w:sz w:val="18"/></w:rPr><w:t xml:space="preserve">Trame d’exemple AxiorHub — à remplacer par l’en-tête du cabinet</w:t></w:r></w:p></w:hdr>') % W
FOOTER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr>'
          '<w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">Document confidentiel — projet à relire par l’avocat avant toute signature</w:t></w:r></w:p></w:ftr>') % W


def _p(texte, style='Corps'):
    return '<w:p><w:pPr><w:pStyle w:val="%s"/></w:pPr><w:r><w:t xml:space="preserve">%s</w:t></w:r></w:p>' % (style, e(texte, quote=False))


def _zone(nom, exemple, style='Corps'):
    """Contrôle de contenu balisé « axh:<nom> » : un paragraphe à un seul run (zone simple que ``modele_docx56109`` sait remplir)."""
    return ('<w:sdt><w:sdtPr><w:alias w:val="%s"/><w:tag w:val="axh:%s"/></w:sdtPr><w:sdtContent>%s</w:sdtContent></w:sdt>'
            % (e(nom, quote=True), e(nom, quote=True), _p(exemple, style)))


def _document(corps):
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:document xmlns:w="%s" xmlns:r="%s"><w:body>%s'
            '<w:sectPr><w:headerReference w:type="default" r:id="rId3"/><w:footerReference w:type="default" r:id="rId4"/>'
            '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1418" w:right="1418" w:bottom="1418" w:left="1418" w:header="709" w:footer="709" w:gutter="0"/>'
            '</w:sectPr></w:body></w:document>') % (W, R, ''.join(corps))


def _entre_les_parties():
    return [_p('Entre les soussignés :'), _zone('client_nom', 'Nom ou dénomination du client', 'Partie'), _zone('client_adresse', 'Adresse du client'),
            _zone('client_siren', 'SIREN (personne morale)'), _zone('client_representant', 'Représenté par'), _p('ci-après « le Client »,'),
            _p('Et'), _zone('cabinet_nom', 'Nom du cabinet', 'Partie'), _zone('cabinet_barreau', 'Barreau'), _zone('cabinet_adresse', 'Adresse du cabinet'),
            _zone('avocat_nom', 'Avocat en charge de la mission'), _p('ci-après « l’Avocat ».')]


def _signatures():
    return [_p('Fait à', 'Signature'), _zone('lieu_signature', 'Lieu de signature'), _p('Le'), _zone('date_document', 'Date'),
            _p('Le Client (signature précédée de la mention « lu et approuvé »)'), _p('L’Avocat')]


def convention_document():
    corps = [_p('Convention d’honoraires', 'Titre'), _p('Dossier :'), _zone('dossier_reference', 'Référence du dossier')] + _entre_les_parties()
    corps += [_p('Objet de la mission', 'Article'), _zone('objet_mission', 'Objet de la mission'),
              _p('Honoraires', 'Article'), _zone('honoraires_mode', 'Mode de calcul'), _zone('honoraires_montant', 'Montant hors taxes'),
              _zone('honoraires_detail', 'Détail du calcul'), _zone('honoraires_tva', 'TVA'), _zone('honoraires_source', 'Origine du montant'),
              _p('Provision et modalités de paiement', 'Article'), _zone('provision', 'Provision'), _zone('modalites_paiement', 'Modalités de paiement'),
              _p('Frais et débours', 'Article'), _p('Clause à adapter par le cabinet.'),
              _p('Durée, dessaisissement et contestations', 'Article'), _p('Clauses à adapter par le cabinet.')]
    return _document(corps + _signatures())


def lettre_document():
    corps = [_p('Lettre de mission', 'Titre'), _p('Dossier :'), _zone('dossier_reference', 'Référence du dossier'), _zone('dossier_titre', 'Intitulé du dossier')]
    corps += _entre_les_parties()
    corps += [_p('Objet de la mission', 'Article'), _zone('objet_mission', 'Objet de la mission'),
              _p('Périmètre de la mission', 'Article'), _zone('perimetre', 'Diligences comprises'),
              _p('Exclusions', 'Article'), _zone('exclusions', 'Diligences non comprises'),
              _p('Date de début et droit applicable', 'Article'), _zone('date_debut', 'Date de début'), _zone('droit_applicable', 'Droit applicable'),
              _p('Honoraires', 'Article'), _p('Les honoraires sont fixés par la convention d’honoraires signée entre les parties :'),
              _zone('honoraires_montant', 'Montant hors taxes'),
              _p('Obligations des parties et confidentialité', 'Article'), _p('Clauses à adapter par le cabinet.')]
    return _document(corps + _signatures())


def paquet(document_xml):
    """DOCX complet (octets déterministes) autour d'un ``word/document.xml``."""
    parts = (('[Content_Types].xml', CONTENT_TYPES), ('_rels/.rels', RELS), ('word/document.xml', document_xml), ('word/_rels/document.xml.rels', DOC_RELS),
             ('word/styles.xml', STYLES), ('word/numbering.xml', NUMBERING), ('word/header1.xml', HEADER), ('word/footer1.xml', FOOTER))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for nom, texte in parts:
            info = zipfile.ZipInfo(nom, DATE_ARCHIVE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, texte.encode('utf-8'))
    return out.getvalue()


TRAMES = {'convention_honoraires': ('Convention d’honoraires — trame d’exemple (pas un acte conforme)', convention_document),
          'lettre_mission': ('Lettre de mission — trame d’exemple (pas un acte conforme)', lettre_document)}


def trame(type_acte):
    """(nom, octets) de la trame d'exemple du type demandé ; ``KeyError`` pour un type inconnu."""
    nom, fn = TRAMES[type_acte]
    return nom, paquet(fn())

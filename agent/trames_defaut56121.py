"""5.6.121 (lot PM, PM2) : trois parcours prêts — courriels, contrats, contentieux commercial — avec des trames Word PAR DÉFAUT et un
playbook de revue de contrat par défaut (cahier 5.6.121, § 10.2 et § 10.3).

**Principe** : au premier usage, rien n'est bloqué faute de modèle validé. Tant que le cabinet n'a pas validé SA trame d'un type d'acte
(``modele_docx56109``, état « valide »), la trame par défaut de ce module est utilisée, et chaque résultat le dit (« trame par défaut
d'AxiorHub, à remplacer par celle du cabinet »). Dès que la trame du cabinet existe et est validée, elle prime ; la trame par défaut n'est
jamais inscrite au registre des modèles ni validée d'office.

**Trames** (``TRAMES``) : construites en mémoire, octets identiques d'un appel à l'autre (dates d'archive fixes), sans macro, sans champ Word
ni relation externe ; zones « axh:… » remplies par ``modele_docx56109.remplir`` (copie, texte échappé) ; en-tête « Trame par défaut
AxiorHub » et pied « projet à relire ». Styles, numérotation et paquet repris de ``trames56117`` (mêmes métriques de police). Le texte
fixe est volontairement générique et sobre : ce NE SONT PAS des actes conformes.

**Playbook par défaut** (``agent/data/playbook_defaut56121.json``) : règles générales de relecture d'un contrat de prestation de services
ou de fourniture en droit français, rédigées pour AxiorHub (aucun texte protégé recopié), toutes marquées « par défaut, à adapter » ; le
playbook PUBLIÉ du cabinet (``playbook5689``) prime dès qu'il existe.

**Québec (5.6.121, lot QB, QB1 et QB3)** : le droit du dossier, sinon du cabinet (``juridiction56120``), choisit la trame et le playbook.
Pour un dossier ou un cabinet québécois : trames par défaut québécoises (format Letter, NEQ, TPS et TVQ, acte de procédure à la québécoise —
en-tête CANADA / PROVINCE DE QUÉBEC, district, conclusions recherchées, liste des pièces), dont la structure reprend celle des trames de la
bibliothèque unique (``bibliotheque_droits56108`` : ``qc_contrat_service``, ``qc_demande_introductive``, ``qc_defense``, ``qc_liste_pieces``,
``qc_convention_honoraires``), et playbook ``playbook_defaut_qc56121.json`` (C.c.Q., Loi 25, Charte de la langue française, C.p.c. :
références vérifiées sur LégisQuébec le 2026-12-12). Tout est marqué « à faire relire par un avocat québécois ». Une trame ou un playbook du
cabinet ne sert qu'au droit pour lequel il est enregistré (un modèle « CA-QC » jamais pour un dossier français, et l'inverse). Le
contexte québécois comprend le droit fédéral canadien applicable au Québec (LPRPDE pour une entreprise de compétence fédérale, Loi sur le
droit d'auteur : références vérifiées sur Lois du Canada le 2026-12-12).

**Autres droits** (cadrage seulement : DE, ES, GB-EAW, US…) : rien de propre au droit français ni au droit québécois — trames NEUTRES et
playbook NEUTRE (``playbook_defaut_neutre56121.json``), sans aucune référence de droit, à faire relire par un avocat du droit applicable.
Règle d'écriture : ce qui est propre au droit français n'est retenu que si le droit est ``'FR'`` (jamais « différent du Québec »).

**Documents de résultat** (``document_simple``) : titre, sous-titres, paragraphes et tableaux simples (point sur le dossier, points à
négocier), même paquet sobre.
"""
from html import escape as e
import hashlib
import io
import json
from pathlib import Path
import re
import zipfile

from . import trames56117 as T
from .common import Stop, fold

DATE_ARCHIVE = (2026, 12, 12, 0, 0, 0)
MENTION = 'Trame par défaut AxiorHub — à remplacer par celle du cabinet'
MENTION_COURTE = 'trame par défaut'
PIED = 'Projet préparé par AxiorHub, à relire par l’avocat — rien n’est envoyé, déposé ni signé sans lui'
PLAYBOOK = Path(__file__).resolve().parent / 'data' / 'playbook_defaut56121.json'
PLAYBOOK_QC = Path(__file__).resolve().parent / 'data' / 'playbook_defaut_qc56121.json'
PLAYBOOK_NEUTRE = Path(__file__).resolve().parent / 'data' / 'playbook_defaut_neutre56121.json'
MENTION_NEUTRE = 'Trame neutre AxiorHub (droit %s) — à faire relire par un avocat de ce droit, puis à remplacer par celle du cabinet'
RELECTURE_NEUTRE = 'à faire relire par un avocat du droit applicable'
QC = 'CA-QC'
MENTION_QC = 'Trame par défaut AxiorHub (Québec) — à faire relire par un avocat québécois, puis à remplacer par celle du cabinet'
RELECTURE_QC = 'à faire relire par un avocat québécois'
DOCX = 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'

HEADER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:hdr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:rPr><w:i/>'
          '<w:sz w:val="18"/></w:rPr><w:t xml:space="preserve">%%s</w:t></w:r></w:p></w:hdr>') % T.W
FOOTER = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:ftr xmlns:w="%s"><w:p><w:pPr><w:jc w:val="center"/></w:pPr><w:r><w:rPr>'
          '<w:sz w:val="16"/></w:rPr><w:t xml:space="preserve">%s</w:t></w:r></w:p></w:ftr>') % (T.W, PIED)
# Style de tableau sobre (bordures fines) ajouté aux styles de ``trames56117``
STYLES = T.STYLES.replace('</w:styles>', '<w:style w:type="table" w:styleId="TableauSimple"><w:name w:val="Tableau simple"/><w:tblPr><w:tblBorders>'
                          '<w:top w:val="single" w:sz="4" w:space="0" w:color="808080"/><w:left w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                          '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="808080"/><w:right w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                          '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="808080"/><w:insideV w:val="single" w:sz="4" w:space="0" w:color="808080"/>'
                          '</w:tblBorders></w:tblPr></w:style>'
                          '<w:style w:type="paragraph" w:styleId="SousTitre"><w:name w:val="heading 2"/><w:basedOn w:val="Normal"/><w:pPr><w:keepNext/>'
                          '<w:spacing w:before="200" w:after="80"/></w:pPr><w:rPr><w:b/><w:sz w:val="24"/></w:rPr></w:style>'
                          '<w:style w:type="paragraph" w:styleId="Mention"><w:name w:val="Mention"/><w:basedOn w:val="Normal"/><w:rPr><w:i/><w:sz w:val="18"/>'
                          '</w:rPr></w:style></w:styles>')
STYLES_QC = STYLES.replace('<w:lang w:val="fr-FR"/>', '<w:lang w:val="fr-CA"/>')


def paquet(document_xml, entete=MENTION, styles=None):
    """DOCX complet (octets déterministes) autour d'un ``word/document.xml`` : paquet de ``trames56117``, en-tête et pied de ce module."""
    parts = (('[Content_Types].xml', T.CONTENT_TYPES), ('_rels/.rels', T.RELS), ('word/document.xml', document_xml), ('word/_rels/document.xml.rels', T.DOC_RELS),
             ('word/styles.xml', styles or STYLES), ('word/numbering.xml', T.NUMBERING), ('word/header1.xml', HEADER % e(entete, quote=False)),
             ('word/footer1.xml', FOOTER))
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as z:
        for nom, texte in parts:
            info = zipfile.ZipInfo(nom, DATE_ARCHIVE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, texte.encode('utf-8'))
    return out.getvalue()


# ================================================================================================ trames par défaut
def _mention():
    return T._p('Trame par défaut d’AxiorHub, utilisée tant que le cabinet n’a pas validé la sienne. Texte générique à adapter.', 'Corps')


def courrier_document():
    """Courrier ou réponse à un courriel (parcours « Courriels »)."""
    corps = [T._zone('expediteur', 'Cabinet, avocat, coordonnées', 'Partie'), T._zone('destinataire', 'Destinataire et adresse'),
             T._p('Objet :'), T._zone('objet', 'Objet du courrier'), T._p('Références :'), T._zone('reference', 'Références du dossier'),
             T._zone('lieu_date', 'Lieu et date'), T._zone('formule_appel', 'Madame, Monsieur,'), T._zone('corps', 'Corps du courrier'),
             T._zone('formule_politesse', 'Formule de politesse'), T._zone('signature', 'Signature', 'Signature'),
             T._p('Pièces jointes :'), T._zone('pieces_jointes', 'Liste des pièces jointes')]
    return T._document(corps)


def contrat_document():
    """Projet de contrat (parcours « Contrats ») : mêmes zones que la trame d'exemple des missions guidées (``projet.trame``)."""
    corps = [T._p('Projet', 'Titre'), T._zone('titre', 'Intitulé du contrat', 'Titre'), _mention(), T._p('Dossier :'), T._zone('dossier_reference', 'Référence du dossier'),
             T._p('Parties', 'Article'), T._zone('parties', 'Parties au contrat', 'Partie'),
             T._p('Stipulations', 'Article'), T._zone('clauses', 'Clauses du contrat'),
             T._p('Points à arbitrer', 'Article'), T._zone('points_a_arbitrer', 'Points à arbitrer avec le client'),
             T._p('Droit applicable', 'Article'), T._zone('droit_applicable', 'Droit applicable')]
    return T._document(corps)


def conclusions_document():
    """Conclusions en matière commerciale (parcours « Contentieux commercial ») : plan classique faits, discussion, par ces motifs."""
    corps = [T._zone('juridiction', 'Juridiction saisie (tribunal des activités économiques, tribunal de commerce…)', 'Titre'),
             T._p('Conclusions', 'Titre'), _mention(), T._p('Dossier :'), T._zone('dossier_reference', 'Référence du dossier et numéro de rôle'),
             T._p('Pour', 'Article'), T._zone('parties', 'Partie représentée, avocat constitué ; contre : partie adverse et son conseil', 'Partie'),
             T._p('Faits et procédure', 'Article'), T._zone('faits', 'Exposé des faits et de la procédure, pièces à l’appui'),
             T._p('Discussion', 'Article'), T._zone('discussion', 'Moyens et arguments, pièces à l’appui'),
             T._p('Par ces motifs', 'Article'), T._zone('demandes', 'Demandes présentées à la juridiction'),
             T._p('Bordereau des pièces', 'Article'), T._zone('pieces', 'Pièces communiquées'),
             T._zone('signature', 'Signature de l’avocat', 'Signature')]
    return T._document(corps)


# ------------------------------------------------------------------------------------------------ 5.6.121 (lot QB, QB3) : trames québécoises
def _mention_qc():
    return T._p('Trame par défaut d’AxiorHub pour le Québec, utilisée tant que le cabinet n’a pas validé la sienne : texte générique, à faire relire '
                'par un avocat québécois.', 'Corps')


def courrier_qc():
    """Lettre ou réponse à un courriel (Québec) : mêmes zones que la trame française, format Letter."""
    corps = [T._zone('expediteur', 'Cabinet, avocat, coordonnées', 'Partie'), T._zone('destinataire', 'Destinataire et adresse'),
             T._p('Objet :'), T._zone('objet', 'Objet de la lettre'), T._p('Nos références :'), T._zone('reference', 'Références du dossier'),
             T._zone('lieu_date', 'Lieu et date'), T._zone('formule_appel', 'Madame, Monsieur,'), T._zone('corps', 'Corps de la lettre'),
             T._zone('formule_politesse', 'Salutations'), T._zone('signature', 'Signature', 'Signature'),
             T._p('Pièces jointes :'), T._zone('pieces_jointes', 'Liste des pièces jointes'), _mention_qc()]
    return T._document(corps, 'Letter')


def contrat_qc():
    """Projet de contrat (Québec) : structure du contrat de service de la bibliothèque (``qc_contrat_service``), mêmes zones que la trame
    française ; lois du Québec et district judiciaire ; langue du contrat à vérifier."""
    corps = [T._p('Projet', 'Titre'), T._zone('titre', 'Intitulé du contrat', 'Titre'), _mention_qc(), T._p('Dossier :'),
             T._zone('dossier_reference', 'Référence du dossier'),
             T._p('Parties', 'Article'), T._zone('parties', 'Parties au contrat (dénomination, adresse, NEQ)', 'Partie'),
             T._p('Stipulations', 'Article'), T._zone('clauses', 'Clauses du contrat (prix plus TPS et TVQ)'),
             T._p('Points à arbitrer', 'Article'), T._zone('points_a_arbitrer', 'Points à arbitrer avec le client'),
             T._p('Lois applicables et district judiciaire', 'Article'), T._zone('droit_applicable', 'Lois en vigueur au Québec ; district judiciaire'),
             T._p('Langue', 'Article'), T._p('Langue du contrat : à vérifier au regard de la Charte de la langue française.')]
    return T._document(corps, 'Letter')


def procedure_qc():
    """Acte de procédure (Québec) au lieu des conclusions françaises : en-tête CANADA / PROVINCE DE QUÉBEC, district et tribunal, numéro du
    dossier de la cour, parties, faits numérotés, fondements, conclusions recherchées, liste des pièces (structure de ``qc_demande_introductive``,
    ``qc_defense`` et ``qc_liste_pieces``) ; mêmes zones que la trame française."""
    corps = [T._p('CANADA', 'Corps'), T._p('PROVINCE DE QUÉBEC', 'Corps'),
             T._zone('juridiction', 'District judiciaire et tribunal (Cour du Québec, Cour supérieure…)', 'Partie'),
             T._p('N° :'), T._zone('dossier_reference', 'Numéro du dossier de la cour et référence du cabinet'),
             T._zone('parties', 'Partie demanderesse c. partie défenderesse ; avocat de la partie représentée', 'Partie'),
             T._p('Demande introductive d’instance ou défense', 'Titre'), _mention_qc(),
             T._p('Faits', 'Article'), T._zone('faits', 'Faits, en paragraphes numérotés, pièces à l’appui'),
             T._p('Fondements', 'Article'), T._zone('discussion', 'Règles invoquées, vérifiées à la date de l’acte sur la source officielle'),
             T._p('Conclusions recherchées', 'Article'), T._zone('demandes', 'Conclusions recherchées'),
             T._p('Liste des pièces', 'Article'), T._zone('pieces', 'Pièces au soutien (cote — description — date)'),
             T._zone('signature', 'Lieu, date et signature de l’avocat', 'Signature')]
    return T._document(corps, 'Letter')


TRAMES_QC = {'courrier': ('Lettre (Québec) — trame par défaut', courrier_qc),
             'contrat': ('Projet de contrat (Québec) — trame par défaut', contrat_qc),
             'conclusions': ('Acte de procédure : demande ou défense (Québec) — trame par défaut', procedure_qc),
             'lettre_mission': ('Mandat (Québec) — trame par défaut', T.lettre_document_qc),
             'convention_honoraires': ('Convention d’honoraires et mandat (Québec) — trame par défaut', T.convention_document_qc)}
# Trames de la bibliothèque unique dont chaque trame par défaut québécoise reprend la structure (affichées avec le résultat)
REFERENCES_QC = {'contrat': ('qc_contrat_service',), 'conclusions': ('qc_demande_introductive', 'qc_defense', 'qc_liste_pieces'),
                 'lettre_mission': ('qc_convention_honoraires',), 'convention_honoraires': ('qc_convention_honoraires',), 'courrier': ()}


# ------------------------------------------------------------------------------------------------ autres droits : trames neutres
def _mention_neutre():
    return T._p('Trame neutre d’AxiorHub, sans référence de droit : texte générique, à faire relire par un avocat du droit applicable.', 'Corps')


def courrier_neutre(format_page='A4'):
    corps = [T._zone('expediteur', 'Cabinet, avocat, coordonnées', 'Partie'), T._zone('destinataire', 'Destinataire et adresse'),
             T._p('Objet :'), T._zone('objet', 'Objet du courrier'), T._p('Références :'), T._zone('reference', 'Références du dossier'),
             T._zone('lieu_date', 'Lieu et date'), T._zone('formule_appel', 'Formule d’appel'), T._zone('corps', 'Corps du courrier'),
             T._zone('formule_politesse', 'Formule de politesse'), T._zone('signature', 'Signature', 'Signature'),
             T._p('Pièces jointes :'), T._zone('pieces_jointes', 'Liste des pièces jointes'), _mention_neutre()]
    return T._document(corps, format_page)


def contrat_neutre(format_page='A4'):
    corps = [T._p('Projet', 'Titre'), T._zone('titre', 'Intitulé du contrat', 'Titre'), _mention_neutre(), T._p('Dossier :'),
             T._zone('dossier_reference', 'Référence du dossier'), T._p('Parties', 'Article'), T._zone('parties', 'Parties au contrat', 'Partie'),
             T._p('Stipulations', 'Article'), T._zone('clauses', 'Clauses du contrat'),
             T._p('Points à arbitrer', 'Article'), T._zone('points_a_arbitrer', 'Points à arbitrer avec le client'),
             T._p('Droit applicable et juridiction', 'Article'), T._zone('droit_applicable', 'Droit applicable désigné expressément et juridiction')]
    return T._document(corps, format_page)


def procedure_neutre(format_page='A4'):
    corps = [T._zone('juridiction', 'Juridiction saisie', 'Titre'), T._p('Acte de procédure', 'Titre'), _mention_neutre(), T._p('Dossier :'),
             T._zone('dossier_reference', 'Référence du dossier et numéro de la juridiction'),
             T._zone('parties', 'Partie représentée et avocat ; partie adverse et son conseil', 'Partie'),
             T._p('Faits', 'Article'), T._zone('faits', 'Faits, pièces à l’appui'), T._p('Moyens', 'Article'), T._zone('discussion', 'Moyens et arguments'),
             T._p('Demandes', 'Article'), T._zone('demandes', 'Demandes présentées à la juridiction'),
             T._p('Pièces', 'Article'), T._zone('pieces', 'Pièces communiquées'), T._zone('signature', 'Signature de l’avocat', 'Signature')]
    return T._document(corps, format_page)


TRAMES_NEUTRES = {'courrier': ('Courrier — trame neutre (droit à préciser)', courrier_neutre),
                  'contrat': ('Projet de contrat — trame neutre (droit à préciser)', contrat_neutre),
                  'conclusions': ('Acte de procédure — trame neutre (droit à préciser)', procedure_neutre),
                  'lettre_mission': ('Lettre de mission — trame neutre (droit à préciser)', T.lettre_document_neutre),
                  'convention_honoraires': ('Convention d’honoraires — trame neutre (droit à préciser)', T.convention_document_neutre)}


TRAMES = {'courrier': ('Courrier — trame par défaut', courrier_document),
          'contrat': ('Projet de contrat — trame par défaut', contrat_document),
          'conclusions': ('Conclusions (contentieux commercial) — trame par défaut', conclusions_document),
          'lettre_mission': ('Lettre de mission — trame par défaut', T.lettre_document),
          'convention_honoraires': ('Convention d’honoraires — trame par défaut', T.convention_document)}

PARCOURS = {
    'courriels': {'libelle': 'Courriels', 'travail': 'reponse', 'trame': 'courrier',
                  'resume': 'Un courriel reçu et ses pièces : réponse préparée dans le style du cabinet, pièces utilisées, ce qui manque, une question précise.'},
    'contrats': {'libelle': 'Contrats', 'travail': 'contrat', 'trame': 'contrat', 'playbook': True,
                 'resume': 'Un contrat Word : modifications suivies et tableau des points à négocier, avec le playbook du cabinet ou celui par défaut.'},
    'contentieux_commercial': {'libelle': 'Contentieux commercial', 'travail': 'point', 'trame': 'conclusions', 'mission': 'contentieux',
                               'resume': 'Un dossier : point en Word (chronologie sourcée, prochaines actions, échéances à confirmer) ; conclusions sur la trame.'},
}


def droit_de(desk, dossier=None):
    """Droit qui choisit trame et playbook (droit du dossier, sinon du cabinet ; ``juridiction56120``) : ``'FR'``, ``'CA-QC'`` ou le code d'un
    autre droit (cadrage seulement)."""
    if desk is None:
        return 'FR'
    try:
        from . import juridiction56120 as J
        return str(J.droit(desk, dossier or None) or 'FR')
    except Exception:   # noqa: BLE001 — réglage illisible : comportement d'avant (droit français)
        return 'FR'


def _norme_droit(code):
    """Droit d'un modèle ou d'un playbook du cabinet : ``'CA-QC'`` pour le Québec ; un code de droit reconnu (« DE », « GB-EAW »…) tel quel ;
    vide, « FR », « France » ou un libellé libre non reconnu : ``'FR'`` (comportement d'avant le lot)."""
    brut = str(code or '').strip()
    t = fold(brut)
    if re.search(r'\bqc\b|quebec', t):
        return QC
    if re.fullmatch(r'[A-Z]{2}(?:-[A-Z]{2,3})?', brut.upper()) and brut.upper() not in ('FR',) and len(brut) <= 7:
        return brut.upper()
    return 'FR'


def _libelle_droit(droit):
    try:
        from . import juridiction56120 as J
        return J.libelle(droit) or droit
    except Exception:   # noqa: BLE001
        return droit


def trame(type_acte, droit='FR'):
    """(nom, octets) de la trame par défaut du type demandé, selon le droit : française SEULEMENT pour ``'FR'``, québécoise pour ``'CA-QC'``,
    neutre pour tout autre droit ; ``Stop('trame_defaut_absente')`` pour un type inconnu."""
    if type_acte not in TRAMES:
        raise Stop('trame_defaut_absente')
    if droit == 'FR':
        nom, fn = TRAMES[type_acte]
        return nom, paquet(fn())
    if droit == QC:
        nom, fn = TRAMES_QC[type_acte]
        return nom, paquet(fn(), MENTION_QC, STYLES_QC)
    nom, fn = TRAMES_NEUTRES[type_acte]
    return nom, paquet(fn(T.format_page(droit)), MENTION_NEUTRE % droit, STYLES.replace('<w:lang w:val="fr-FR"/>', '<w:lang w:val="fr"/>'))


def modele_cabinet(desk, type_acte, droit='FR'):
    """Modèle Word VALIDÉ du cabinet pour ce type d'acte et ce droit (le plus récent), ou ``None`` : un modèle enregistré « CA-QC » ne sert
    qu'au Québec, un modèle sans droit ou « FR » qu'au droit français, un modèle d'un autre droit qu'à ce droit."""
    from . import modele_docx56109 as M
    try:
        return next((r for r in M.lister(desk) if r['type_acte'] == type_acte and r['etat'] == 'valide' and _norme_droit(r.get('droit')) == droit), None)
    except Exception:   # noqa: BLE001 — registre indisponible : la trame par défaut reste utilisable
        return None


def trame_pour(desk, type_acte, dossier=None):
    """Trame à utiliser pour le droit du dossier (sinon du cabinet) : celle du cabinet si elle est validée pour ce droit (elle prime), sinon
    celle par défaut. Rend ``{'source': 'cabinet'|'defaut', 'droit', 'nom', 'modele'?, 'octets'?, 'libelle', 'references'}``."""
    droit = droit_de(desk, dossier)
    # 5.6.121 (lot MC, MC2) : le modèle VALIDÉ du cabinet pour ce droit et ce type (``modeles_cadre56121.modele_pour``) passe avant la trame
    # par défaut ; un modèle de référence (sans zone à remplir) est annoncé avec la trame par défaut, qui reste remplie.
    reference = None
    try:
        from .modeles_cadre56121 import modele_pour
        choix = modele_pour(desk, dossier, None, type_acte)
    except Exception:   # noqa: BLE001 — registre des modèles illisible : recherche d'avant
        choix = None
        mod = modele_cabinet(desk, type_acte, droit)
        if mod:
            choix = {'genre': 'remplir', 'ligne': mod, 'nom': mod['nom']}
    if choix and choix.get('genre') == 'remplir':
        mod = choix['ligne']
        return {'source': 'cabinet', 'droit': droit, 'nom': mod['nom'], 'modele': mod, 'references': [],
                'libelle': 'Trame du cabinet : %s — rédigé sur votre modèle « %s »' % (mod['nom'], mod['nom'])}
    if choix:
        reference = choix
    nom, raw = trame(type_acte, droit)
    if droit == 'FR':
        libelle = 'Trame par défaut d’AxiorHub (aucune trame du cabinet validée pour ce document) : à remplacer par la vôtre dans Produire › Modèles.'
    elif droit == QC:
        libelle = ('Trame par défaut d’AxiorHub pour le Québec (aucune trame du cabinet validée pour ce document) : %s, puis à remplacer par la '
                   'vôtre dans Produire › Modèles.' % RELECTURE_QC)
    else:
        libelle = ('Trame neutre d’AxiorHub, sans référence de droit (%s%s) : %s, puis à remplacer par la vôtre dans Produire › '
                   'Modèles.' % (_libelle_droit(droit), '' if _ouvert(droit) else ' : cadrage seulement', RELECTURE_NEUTRE))
    if reference:
        libelle += ' Votre modèle de référence « %s » guide la structure et les formules.' % reference['nom']
    return {'source': 'defaut', 'droit': droit, 'nom': nom, 'octets': raw, 'sha256': hashlib.sha256(raw).hexdigest(), 'libelle': libelle,
            'references': list(REFERENCES_QC.get(type_acte, ())) if droit == QC else [],
            'modele_reference': {'id': reference['id'], 'nom': reference['nom']} if reference else None}


def zones(raw):
    from . import modele_docx56109 as M
    return list(M.inspecter(raw)['champs'])


def remplir_defaut(type_acte, valeurs, droit='FR'):
    """Copie remplie de la trame par défaut du droit donné (zones absentes des valeurs : laissées vides, jamais une valeur d'exemple),
    contrôlée par ``modele_docx56109.controler`` ; rend ``(octets, controle, nom)``. Rien n'est écrit ici."""
    from . import modele_docx56109 as M
    nom, raw = trame(type_acte, droit)
    attendus = zones(raw)
    complet = {k: str(valeurs.get(k) or '') for k in attendus}
    try:
        rendu = M.remplir(raw, complet)
        controle = M.controler(raw, rendu['bytes'], complet)
    except M.ModeleRefuse as ex:
        raise Stop('trame_defaut_refusee:%s' % ex) from None
    if not controle.get('ok'):
        raise Stop('controle_docx_echoue')
    return rendu['bytes'], controle, nom


# ================================================================================================ playbook par défaut
def playbook_defaut(droit='FR'):
    """Playbook par défaut du droit donné (lecture du fichier de données) : ``{'titre', 'mention', 'domaine', 'juridiction', 'regles': [...]}``.
    Québec : ``playbook_defaut_qc56121.json`` (références vérifiées sur LégisQuébec, à faire relire par un avocat québécois)."""
    fichier = PLAYBOOK if droit == 'FR' else PLAYBOOK_QC if droit == QC else PLAYBOOK_NEUTRE
    data = json.loads(fichier.read_text(encoding='utf-8'))
    for r in data['regles']:
        for champ in ('cle', 'clause_type', 'position'):
            if not str(r.get(champ) or '').strip():
                raise Stop('playbook_defaut_illisible')
    return data


CONTEXTES_DROIT = {'FR': 'droit français', QC: 'droit du Québec (et droit fédéral canadien applicable au Québec)'}


def _ouvert(droit):
    from .juridiction56120 import droit_ouvert
    return droit_ouvert('UK-EAW' if droit == 'GB-EAW' else droit)


def contexte_droit(droit):
    """Contexte transmis à la relecture : droit français, droit du Québec, ou autre droit en cadrage seulement (aucune règle transposée)."""
    if droit in CONTEXTES_DROIT:
        return CONTEXTES_DROIT[droit]
    if _ouvert(droit):   # 5.6.132 : droit ouvert
        return '%s (n’applique aucune règle du droit français ni du droit québécois)' % _libelle_droit(droit)
    return '%s (cadrage seulement : n’applique aucune règle du droit français ni du droit québécois)' % _libelle_droit(droit)


def playbook_pour(desk, dossier=None):
    """Playbook à appliquer selon le droit du dossier (sinon du cabinet) : le playbook PUBLIÉ du cabinet le plus récent POUR CE DROIT (il
    prime ; juridiction du playbook reconnue québécoise ou non), sinon le playbook par défaut de ce droit. Rend ``{'source', 'droit',
    'contexte', 'titre', 'version', 'regles', 'mention'}`` ; les règles ont la forme de ``playbook5689`` (position, acceptable, repli, motif,
    risque, seuil)."""
    return playbook_du_droit(desk, droit_de(desk, dossier))


def playbook_du_droit(desk, droit):
    """Playbook d'un droit donné (``playbook_pour`` ; écran « Cadrage de l'IA (avancé) » par ``modeles_cadre56121.cadre_modeles``)."""
    from . import playbook5689 as P
    try:
        P.schema(desk)
        rows = desk.db.execute("SELECT * FROM playbooks5689 WHERE etat='publie' ORDER BY publie_le DESC, version DESC LIMIT 50").fetchall()
    except Exception:   # noqa: BLE001 — table absente ou illisible : playbook par défaut
        rows = []
    row = next((r for r in rows if _norme_droit(r['juridiction']) == droit), None)
    if row:
        regles = [dict(r) for r in P.regles_de(desk, row['id'])]
        if regles:
            return {'source': 'cabinet', 'droit': droit, 'contexte': contexte_droit(droit), 'titre': row['titre'] or 'Playbook du cabinet',
                    'version': '%s:%d' % (row['id'], row['version']), 'regles': regles,
                    'mention': 'Playbook du cabinet (version %d publiée)' % row['version']}
    d = playbook_defaut(droit)
    return {'source': 'defaut', 'droit': droit, 'contexte': contexte_droit(droit), 'titre': d['titre'], 'version': 'defaut:%s' % d['version'],
            'regles': d['regles'], 'mention': d['mention']}


# ================================================================================================ document de résultat
def _cellule(texte, largeur, gras=False):
    runs = ''.join('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ('<w:rPr><w:b/></w:rPr>' if gras else '', e(ligne, quote=False))
                   if i == 0 else '<w:r><w:br/><w:t xml:space="preserve">%s</w:t></w:r>' % e(ligne, quote=False)
                   for i, ligne in enumerate(str(texte or '').split('\n')))
    return ('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/></w:tcPr><w:p><w:pPr><w:jc w:val="left"/><w:spacing w:after="0"/></w:pPr>%s</w:p></w:tc>'
            % (largeur, runs))


def _tableau(entetes, lignes):
    total = 9070
    largeur = total // max(1, len(entetes))
    grille = ''.join('<w:gridCol w:w="%d"/>' % largeur for _ in entetes)
    tete = '<w:tr><w:trPr><w:tblHeader/></w:trPr>%s</w:tr>' % ''.join(_cellule(h, largeur, True) for h in entetes)
    corps = ''.join('<w:tr>%s</w:tr>' % ''.join(_cellule(c, largeur) for c in ligne) for ligne in lignes)
    return ('<w:tbl><w:tblPr><w:tblStyle w:val="TableauSimple"/><w:tblW w:w="%d" w:type="dxa"/><w:tblLook w:val="04A0"/></w:tblPr><w:tblGrid>%s</w:tblGrid>%s%s</w:tbl>'
            % (total, grille, tete, corps))


def document_simple(titre, blocs, entete='AxiorHub — document à relire par l’avocat'):
    """DOCX sobre : ``blocs`` = suite de ``('titre', texte)``, ``('p', texte)``, ``('mention', texte)``, ``('tableau', entetes, lignes)``."""
    corps = [T._p(titre, 'Titre')]
    for b in blocs:
        if b[0] == 'titre':
            corps.append(T._p(b[1], 'SousTitre'))
        elif b[0] == 'mention':
            corps.append(T._p(b[1], 'Mention'))
        elif b[0] == 'tableau':
            if b[2]:
                corps.append(_tableau(b[1], b[2]))
                corps.append(T._p(''))
        else:
            for ligne in str(b[1] or '').split('\n'):
                corps.append(T._p(ligne))
    return paquet(T._document(corps), entete)


def texte_docx(raw):
    """Texte des paragraphes d'un DOCX (corps et tableaux), pour les contrôles et les essais."""
    from .verification5689 import paragraphes
    return paragraphes(raw)

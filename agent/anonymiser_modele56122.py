"""5.6.122 (lot MT7) : anonymiser un modèle Word avant de le partager (pack de modèles fourni avec le logiciel, échange entre confrères).

Règles seulement (aucun modèle d'IA, rien ne sort du poste). Dans le corps, les en-têtes, pieds de page, notes, commentaires ET le texte
supprimé du suivi des modifications, chaque paragraphe est relu en entier (même découpé en plusieurs passages de mise en forme) ; sont
remplacés par un repère entre crochets, que l'import (``blancs56122``) transforme ensuite en question du formulaire :
- [IBAN], [BIC], [EMAIL], [TELEPHONE], [SIRET], [SIREN], [NUMERO_RG], [MONTANT], [DATE], [ADRESSE], [CODE_POSTAL_VILLE], [VILLE] ;
- [BANQUE] (établissements bancaires connus), [NOM] (« Monsieur Jean DURAND », « Me DURAND », « Jean DURAND »), [SOCIETE] (nom en
  capitales après « société », SAS, SARL, SCI…) ;
- marqueurs d'un anonymiseur ([PERSONNE_271], [SOCIETE_7]…) renumérotés dans l'ordre d'apparition (aucun lien avec la table d'origine) ;
- mentions d'éditeur ou de droits (« © », « Tous droits réservés », noms d'éditeurs juridiques) retirées et SIGNALÉES : un modèle qui en
  porte n'est pas proposé au partage (droit d'auteur de l'éditeur ; retirer la mention ne donne pas le droit de diffuser).
Les propriétés du fichier (auteur, société, titre) sont vidées. Le rapport compte les remplacements, signale les images (logos), les mots
en capitales et les noms propres restants, à relire par l'avocat : l'anonymisation par règles n'est jamais présumée complète.
"""
from html import unescape
import io
import re
import zipfile

from .common import Stop

PARTIES = re.compile(r'^word/(?:document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$')
NOEUD_TEXTE = re.compile(r'(<w:(?:t|delText)(?:\s[^>]*)?>)([^<]*)(</w:(?:t|delText)>)')   # codes de champ (renvois, signets) jamais touchés
ATTRIBUTS = re.compile(r'\b((?:w:author|w:initials|string|alt|title|descr|o:title|w:val(?=="[^"]*©)))="[^"]*"')
CODE_CHAMP = re.compile(r'(<w:instrText(?:\s[^>]*)?>)([^<]*)(</w:instrText>)')
PARAGRAPHE = re.compile(r'<w:p[ >].*?</w:p>', re.S)
MOIS = r'(?i:janvier|f[ée]vrier|mars|avril|mai|juin|juillet|ao[uû]t|septembre|octobre|novembre|d[ée]cembre)'
BANQUES = ('BNP Paribas', 'Société Générale', 'Societe Generale', 'Crédit Agricole', 'Credit Agricole', 'Crédit Mutuel', 'Credit Mutuel', 'CIC',
           'LCL', 'Crédit Lyonnais', 'Banque Populaire', "Caisse d'Épargne", "Caisse d'Epargne", 'Caisse d’Épargne', 'La Banque Postale',
           'Banque Postale', 'HSBC', 'Boursorama', 'BoursoBank', 'Qonto', 'Shine', 'Fortuneo', 'ING', 'Hello bank', 'Crédit du Nord', 'Monabanq',
           'BRED', 'Banque Palatine', 'Société Marseillaise de Crédit', 'Banque de France', 'Revolut', 'N26', 'Memo Bank', 'Banque Transatlantique',
           'Crédit Coopératif', 'Banque Kolb', 'CCF', 'Milleis', 'Allianz Banque', 'AXA Banque', 'Orange Bank', 'Nickel')
EDITEURS = re.compile(r'(?:©|\(c\)\s*\d{4}|tous droits r[ée]serv[ée]s|reproduction interdite|[ée]ditions? francis lefebvre|\bEFL\b|lefebvre[ -]dalloz|'
                      r'\bdalloz\b|lexis ?360|lexisnexis|\bnavis\b|[ée]ditions l[ée]gislatives|wolters kluwer|lamy|conf[ée]rence des b[âa]tonniers|'
                      r'agence du patrimoine immat[ée]riel|\bAPIE\b|legalstart|captain contrat|legalplace|juritravail)', re.I)
REGLES = (
    ('TVA', r'\bFR[ \u00a0]?[0-9A-Z]{2}[ \u00a0]?\d{3}[ \u00a0]?\d{3}[ \u00a0]?\d{3}\b'),
    ('CODE_APE', r'\b(?:code[ \u00a0]+)?(?:APE|NAF)(?:[ \u00a0]*(?:n°|:))?[ \u00a0]*\d{2}[.,]?\d{2}[ \u00a0]?[A-Z]\b|\b\d{2}\.\d{2}[A-Z]\b'),
    ('NUMERO_SECU', r'(?<!\d)[12][ \u00a0]?\d{2}[ \u00a0]?\d{2}[ \u00a0]?(?:\d{2}|2[AB])[ \u00a0]?\d{3}[ \u00a0]?\d{3}(?:[ \u00a0]?\d{2})?(?!\d)'),
    ('IMMATRICULATION', r'\b[A-Z]{2}-\d{3}-[A-Z]{2}\b'),
    ('CADASTRE', r'\bsection[ \u00a0]+[A-Z]{1,2}[ \u00a0,]*(?:n°|num[ée]ro|no)?[ \u00a0]*\d{1,5}\b'),
    ('SITE_WEB', r'\b(?:https?://|www\.)(?!(?:www\.)?(?:legifrance|service-public|cnil|economie|impots|urssaf|inpi|courdecassation|conseil-etat|eur-lex)\.)[^\s<>"]+'),
    ('LIEU_DIT', r'\b[Ll]ieu[- ][Dd]it[ \u00a0]+(?P<v>[«"“]?[ \u00a0]?[A-ZÉÈ][^,;.\n()]{1,50})'),
    ('ACTIVITE', r'\b(?:ayant pour activit[ée]|exer[çc]ant (?:une |l.)?activit[ée] (?:de|d.)|activit[ée](?: principale| exerc[ée]e)?[ \u00a0]*:|activit[ée] principale (?:est|de|d.)|sp[ée]cialis[ée]e? dans)[ \u00a0]*(?P<v>[^.;\n]{3,200})'),
    ('MONTANT', r'\b(?:(?:un|deux|trois|quatre|cinq|six|sept|huit|neuf|dix|onze|douze|treize|quatorze|quinze|seize|vingt|trente|quarante|cinquante|soixante|cent|cents|mille|million|millions|milliard|et)[ \u00a0-]+){1,12}(?:euros?|EUR)\b'),
    ('MONTANT', r'€[ \u00a0]?\d{1,3}(?:[ \u00a0.]\d{3})*(?:,\d{1,2})?(?!\d)'),
    ('DATE', r'\b(?:1er[ \u00a0])?' + MOIS + r'[ \u00a0](?:19|20)\d{2}\b|\b(?:19|20)\d{2}-[01]\d-[0-3]\d\b|\b[0-3]?\d\.[01]?\d\.(?:19|20)\d{2}\b|\b[0-3]?\d/[01]?\d/\d{2}\b|\b[0-3]?\d-[01]?\d-(?:19|20)\d{2}\b'),
    ('IBAN', r'\b[A-Z]{2}\d{2}(?:[  ]?[A-Z0-9]{4}){3,7}(?:[  ]?[A-Z0-9]{1,3})?\b'),
    ('EMAIL', r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+'),
    ('TELEPHONE', r'(?<!\d)(?:\+33[  .]?|0)[1-9](?:[  .-]?\d{2}){4}(?!\d)'),
    ('SIRET', r'(?<!\d)\d{3}[  ]?\d{3}[  ]?\d{3}[  ]?\d{5}(?!\d)'),
    ('SIREN', r'(?<!\d)\d{3}[  ]?\d{3}[  ]?\d{3}(?!\d|,\d)'),
    ('NUMERO_RG', r'\bRG\s*(?:n[°o]\s*)?\d{2}\s*/\s*\d{3,6}\b|(?<![\d/])\d{2}/\d{5}(?![\d/])'),
    ('BIC', r'\b[A-Z]{4}(?:FR|BE|LU|CH|DE|ES|IT|MC)[A-Z0-9]{2}(?:[A-Z0-9]{3})?\b'),
    ('MONTANT', r'(?<![\w/])\d+(?:[   .]\d{3})*(?:,\d{1,2})?[   ]?(?:€|euros?\b|EUR\b|HT\b|TTC\b)'),
    ('DATE', r'\b(?:1er|[0-3]?\d)[  ]' + MOIS + r'[  ](?:19|20)\d{2}\b|\b[0-3]?\d/[01]?\d/(?:19|20)\d{2}\b'),
    ('ADRESSE', r"\b\d{1,4}(?:[  ]?(?:bis|ter))?,?[  ]+(?:rue|avenue|av\.|boulevard|bd|chemin|place|all[ée]e|impasse|quai|route|cours|"
                r"square|voie|lieu-dit|r[ée]sidence|parc)\b[^,;\n()]{2,60}"),
    ('CODE_POSTAL_VILLE', r'(?<!\d)\d{5}[  ]+[A-ZÉÈÀÂÎÔ][A-Za-zÀ-ÿ\'’ -]{1,40}?(?=[,;.)\n]|$| \(| CEDEX)(?: CEDEX(?: \d{1,2})?)?'),
    ('VILLE', r'(?<=\bRCS de )[A-ZÉÈ][A-Za-zÀ-ÿ\'’-]+(?: [A-ZÉÈ][A-Za-zÀ-ÿ\'’-]+)?|(?<=\bFait à )[A-ZÉÈ][A-Za-zÀ-ÿ\'’-]+(?:[ -][A-ZÉÈ][A-Za-zÀ-ÿ\'’-]+)?'),
    ('NOM', r"\b(?:Monsieur|Madame|Mademoiselle|M\.|Mme|Mlle|Ma[iî]tre|Me|Docteur|Dr)[  ]+(?:[A-ZÉÈ][a-zà-ÿ'’-]+[  ]+)*[A-ZÉÈ][A-ZÉÈÀÂÎÔÛÇ'’-]{1,}"
            r"(?:[  -][A-ZÉÈ][A-ZÉÈÀÂÎÔÛÇ'’-]{1,})*|\b[A-ZÉÈ][a-zà-ÿ'’]+(?:-[A-ZÉÈ][a-zà-ÿ'’]+)?[  ]+[A-ZÉÈ][A-ZÉÈÀÂÎÔÛÇ'’-]{2,}"
            r"(?:[  -][A-ZÉÈ][A-ZÉÈÀÂÎÔÛÇ'’-]{2,})*\b"),
    ('SOCIETE', r"\b(?:soci[ée]t[ée]|SAS|SASU|SARL|EURL|SCI|SNC|SA|SELARL|SELAS|SCP|SCM|association|entreprise|enseigne)[  ]"
                r"(?P<v>(?:«[  ]?)?[A-Z0-9][A-Z0-9&'’.\-]*(?:[  ][A-Z0-9&'’.\-]+){0,4}(?:[  ]?»)?)"),
    ('ADRESSE', r'\b\d{1,4}(?:[ \u00a0]?(?:bis|ter))?,?[ \u00a0]+(?:rue|avenue|boulevard|bd|chemin|place|all[ée]e|impasse|quai|route|cours)(?=\W)'),
    ('VILLE', r"\b[A-ZÉÈ][A-ZÉÈÀÂÎÔÛÇ'’-]{2,}(?:[ \u00a0-][A-ZÉÈÀÂÎÔÛÇ'’-]{2,})*(?=[ \u00a0]*\(\d{5}\))"),
    ('NUMERO', r'\b(?:19|20)\d{2}-\d{5,}\b'),        # numéro de répertoire, d'inscription (un décret : « 2019-486 », reste)
    ('CODE_POSTAL', r'(?<![\d.,/-])\d{5}(?![\d.,/-]\d)'),
    ('NUMEROS', r'\bnum[ée]rot[ée]e?s?[ \u00a0]+de[ \u00a0]+\d+(?:/\d+)?[ \u00a0]+[àa][ \u00a0]+\d+(?:/\d+)?'),
    # nombre à séparateurs de milliers ou décimal sans devise : en DERNIER (SIREN, téléphone, IBAN l'emportent à égalité)
    ('MONTANT', r'(?<![\w/.-])\d{1,3}(?:[ \u00a0\u202f.]\d{3})+(?:,\d{1,2})?(?![\w/])|(?<![\w/.-])\d+,\d{2}(?![\d\w])'),
)
COMPILEES = [(cat, re.compile(m)) for cat, m in REGLES]
TEXTE_DATE = re.compile(r'\b(?:loi|d[ée]cret|ordonnance|arr[êe]t[ée]|directive|r[èe]glement|code)\b[^.;]{0,45}\bdu[ \u00a0]*(?:1er|\d{1,2})?[ \u00a0]*$', re.I)
MARQUEUR = re.compile(r'\[([A-Z][A-Z]*(?:_[A-Z]+)*)_(\d{1,5})\]')
# mots en capitales usuels dans un acte : jamais signalés comme nom restant
USUELS = set("""ARTICLE ARTICLES TITRE TITRES ENTRE LES SOUSSIGNES SOUSSIGNÉS IL EST CONVENU CE QUI SUIT PREAMBULE PRÉAMBULE ET OU DE DU DES LA LE
EN AU AUX PAR POUR SUR SOUS AVEC SANS STATUTS CONTRAT CONDITIONS GENERALES GÉNÉRALES VENTE PRESTATION PRESTATIONS SERVICES SERVICE
SOCIETE SOCIÉTÉ SAS SASU SARL EURL SCI SA SNC RCS TVA HT TTC EUR CGV CGU ANNEXE ANNEXES OBJET DUREE DURÉE PRIX PAIEMENT RESILIATION
RÉSILIATION FORCE MAJEURE CONFIDENTIALITE CONFIDENTIALITÉ RESPONSABILITE RESPONSABILITÉ LOI APPLICABLE JURIDICTION COMPETENTE COMPÉTENTE
PROCES VERBAL PROCÈS-VERBAL ASSEMBLEE ASSEMBLÉE GENERALE GÉNÉRALE ORDINAIRE EXTRAORDINAIRE DECISIONS DÉCISIONS ASSOCIE ASSOCIÉ UNIQUE
PRESIDENT PRÉSIDENT GERANT GÉRANT CAPITAL SOCIAL SIEGE SIÈGE DISSOLUTION LIQUIDATION RAPPORT RESOLUTION RÉSOLUTION PREMIERE PREMIÈRE
DEUXIEME DEUXIÈME TROISIEME TROISIÈME QUATRIEME QUATRIÈME CINQUIEME CINQUIÈME BAIL COMMERCIAL HABITATION CESSION PARTS ACTIONS SOCIALES
GARANTIE ACTIF PASSIF MISE DEMEURE LETTRE RECOMMANDEE RECOMMANDÉE AVEC ACCUSE ACCUSÉ RECEPTION RÉCEPTION FAIT ORIGINAUX EXEMPLAIRES
SIGNATURE SIGNATURES BON POUR ACCORD LU APPROUVE APPROUVÉ DATE NOM PRENOM PRÉNOM ADRESSE VILLE CODE POSTAL APE NAF TVA TRIBUNAL JUDICIAIRE COMMERCE
COUR APPEL JUGE PLAISE PAR CES MOTIFS DEMANDEUR DEMANDERESSE DEFENDEUR DÉFENDEUR DEFENDERESSE DÉFENDERESSE ASSIGNATION REQUETE REQUÊTE
CONCLUSIONS BORDEREAU PIECES PIÈCES COMMUNIQUEES COMMUNIQUÉES RAPPEL FAITS PROCEDURE PROCÉDURE DISCUSSION DEMANDES ATTENDU QUE
NOTE IMPORTANT IBAN BIC SIRET SIREN RGPD DONNEES DONNÉES PERSONNELLES CNIL UE PDF WORD OUI NON SI""".split())


def _texte(xml):
    return ''.join(unescape(m.group(2)) for m in NOEUD_TEXTE.finditer(xml))


def _esc(t):
    return t.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')


def _banques():
    alt = '|'.join(re.escape(b).replace(r'\ ', r'[  ]').replace("'", "['’]").replace('’', "['’]") for b in sorted(BANQUES, key=len, reverse=True))
    return re.compile(r'\b(?:' + alt + r')\b')


BANQUE = _banques()


def _portees(texte, compte, renum):
    """Remplacements [(début, fin, repère)] sur le texte d'un paragraphe, sans chevauchement (le premier et le plus long l'emporte)."""
    trouves = []
    for m in MARQUEUR.finditer(texte):
        cle = m.group(0)
        if cle not in renum:
            n = sum(1 for k in renum if k.startswith('[' + m.group(1) + '_')) + 1
            renum[cle] = '[%s_%d]' % (m.group(1), n)
        trouves.append((m.start(), m.end(), renum[cle], 'MARQUEUR'))
    for m in EDITEURS.finditer(texte):
        trouves.append((m.start(), m.end(), '', 'EDITEUR'))
    for m in BANQUE.finditer(texte):
        trouves.append((m.start(), m.end(), '[BANQUE]', 'BANQUE'))
    for cat, rx in COMPILEES:
        for m in rx.finditer(texte):
            a, b = (m.start('v'), m.end('v')) if 'v' in rx.groupindex else (m.start(), m.end())
            if cat == 'DATE' and TEXTE_DATE.search(texte[max(0, a - 60):a]):
                continue                                  # date d'un texte (« loi n° 2019-486 du 22 mai 2019 ») : référence de droit, gardée
            if b > a:
                trouves.append((a, b, '[%s]' % cat, cat))
    trouves.sort(key=lambda x: (x[0], -(x[1] - x[0])))
    retenus, fin = [], -1
    for a, b, rep, cat in trouves:
        if a >= fin:
            retenus.append((a, b, rep, cat))
            fin = b
    for _a, _b, _r, cat in retenus:
        compte[cat] = compte.get(cat, 0) + 1
    return retenus


def _paragraphe(p_xml, compte, renum):
    noeuds = list(NOEUD_TEXTE.finditer(p_xml))
    if not noeuds:
        return p_xml
    textes = [unescape(m.group(2)) for m in noeuds]
    tout = ''.join(textes)
    portees = _portees(tout, compte, renum)
    if not portees:
        return p_xml
    proprietaire = []
    for i, t in enumerate(textes):
        proprietaire.extend([i] * len(t))
    nouveaux = [''] * len(textes)
    k, i = 0, 0
    while i < len(tout):
        if k < len(portees) and i == portees[k][0]:
            nouveaux[proprietaire[i]] += portees[k][2]
            i = portees[k][1]
            k += 1
            continue
        nouveaux[proprietaire[i]] += tout[i]
        i += 1
    morceaux, curseur = [], 0
    for m, t in zip(noeuds, nouveaux):
        ouverture = m.group(1)
        if 'xml:space' not in ouverture and ouverture.startswith('<w:t'):
            ouverture = ouverture[:-1] + ' xml:space="preserve">'
        morceaux.append(p_xml[curseur:m.start()])
        morceaux.append(ouverture + _esc(t) + m.group(3))
        curseur = m.end()
    morceaux.append(p_xml[curseur:])
    return ''.join(morceaux)


def _restes(texte):
    """Mots qui ressemblent encore à des noms : capitales hors vocabulaire usuel, et « Prénom Nom » en milieu de phrase."""
    caps = {w for w in re.findall(r"\b[A-ZÉÈÀÂÎÔÛÇ][A-ZÉÈÀÂÎÔÛÇ'’-]{2,}\b", texte) if w not in USUELS and not re.fullmatch(r'[IVXLC]+', w)}
    propres = set(re.findall(r'(?<=[a-zà-ÿ,;] )[A-ZÉÈ][a-zà-ÿ]{2,}(?: [A-ZÉÈ][a-zà-ÿ]{2,})?', texte))
    return sorted(caps)[:60], sorted(propres)[:60]


VIDER_PROPRIETES = re.compile(r'(<(?:dc:creator|cp:lastModifiedBy|dc:title|dc:subject|cp:keywords|dc:description|Company|Manager)>)[^<]*(</)')


def anonymiser(raw):
    """(octets DOCX anonymisés, rapport). Rapport : ``remplacements`` par catégorie, ``editeur`` (mention trouvée : ne pas partager),
    ``images``, ``restes_capitales``, ``restes_noms_propres``, ``marqueurs`` (nombre de marqueurs distincts), ``suivi`` (révisions)."""
    try:
        z = zipfile.ZipFile(io.BytesIO(bytes(raw)))
        noms = z.namelist()
    except (zipfile.BadZipFile, TypeError):
        raise Stop('document_word_illisible') from None
    if 'word/document.xml' not in noms:
        raise Stop('document_word_illisible')
    compte, renum, textes, editeurs = {}, {}, [], 0
    corps = z.read('word/document.xml')       # lu AVANT la copie (``writestr`` met à jour les ZipInfo partagés)
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as dest:
        for info in z.infolist():
            data = z.read(info.filename)
            if PARTIES.match(info.filename):
                xml = data.decode('utf-8')
                editeurs += len(EDITEURS.findall(_texte(xml) + ' ' + ' '.join(m.group(2) for m in CODE_CHAMP.finditer(xml))))
                xml = PARAGRAPHE.sub(lambda m: _paragraphe(m.group(0), compte, renum), xml)
                xml = ATTRIBUTS.sub(lambda m: m.group(1) + '=""', xml)   # filigranes, textes alternatifs, auteurs des révisions et commentaires
                xml = CODE_CHAMP.sub(lambda m: m.group(1) + re.sub(r'[\w.+-]+@[\w-]+(?:\.[\w-]+)+', 'adresse@example.test', m.group(2)) + m.group(3), xml)
                textes.append(_texte(xml))
                data = xml.encode('utf-8')
            elif info.filename == 'docProps/custom.xml':           # propriétés personnalisées (auteur, client, dossier…) : vidées
                data = re.sub(r'(<vt:(?:lpwstr|lpstr|bstr)>)[^<]*(</vt:)', r'\1\2', data.decode('utf-8', 'replace')).encode('utf-8')
            elif info.filename in ('docProps/core.xml', 'docProps/app.xml'):
                editeurs += len(EDITEURS.findall(data.decode('utf-8', 'replace')))   # « Company », auteur : trace de la source
                data = VIDER_PROPRIETES.sub(r'\1\2', data.decode('utf-8')).encode('utf-8')
            elif info.filename.endswith('.rels'):
                editeurs += len(re.findall(r'(?:efl|lefebvre|lexis|dalloz|navis|editions-legislatives|lamy|apie)\.', data.decode('utf-8', 'replace'), re.I))
                data = re.sub(r'Target="mailto:[^"]*"', 'Target="mailto:adresse@example.test"', data.decode('utf-8')).encode('utf-8')
            dest.writestr(info, data)
    tout = '\n'.join(textes)
    caps, propres = _restes(MARQUEUR.sub(' ', re.sub(r'\[[A-Z_]+\]', ' ', tout)))
    rapport = {'remplacements': {k: v for k, v in sorted(compte.items()) if k not in ('EDITEUR', 'MARQUEUR')},
               'marqueurs': len(renum), 'editeur': max(editeurs, compte.get('EDITEUR', 0)),
               'images': sum(1 for n in noms if n.startswith('word/media/')), 'suivi': bool(re.search(rb'<w:(?:ins|del) ', corps)),
               'restes_capitales': caps, 'restes_noms_propres': propres}
    return out.getvalue(), rapport


def partageable(rapport):
    """Peut être proposé au partage (après relecture de l'avocat) : aucune mention d'éditeur, aucun suivi de modifications."""
    return not rapport['editeur'] and not rapport['suivi']


# ------------------------------------------------------------------------------------------------ contrôle indépendant (après anonymisation)
CONTROLES = (
    ('chiffres', r'(?<![\w\[])\d[\d \u00a0.,/-]{3,}\d(?![\w\]])'),
    ('montant', r'\d[\d \u00a0.]*(?:,\d+)?[ \u00a0]?(?:€|euros?\b|EUR\b)|€[ \u00a0]?\d|\b(?:mille|cents?|million)[ \u00a0-]+(?:\w+[ \u00a0-]+)*euros?\b'),
    ('identifiant', r'\b(?:SIRE[NT]|APE|NAF|RCS|TVA(?: intracommunautaire)?|URSSAF|n°[ \u00a0]?(?:de )?s[ée]curit[ée] sociale)\b[^\[\n]{0,25}\d[\d \u00a0]{3,}'),
    ('lieu_dit', r'\blieu[- ]dit\b(?![ \u00a0]*\[)'),
    ('activite', r'\b(?:ayant pour activit[ée]|exer[çc]ant (?:une |l.)?activit[ée]|activit[ée] principale)\b(?![^.\n]{0,12}\[ACTIVITE\])'),
    ('contact', r'@(?!example\.test)|\b(?:https?://|www\.)(?!(?:www\.)?(?:legifrance|service-public|cnil|economie|impots|urssaf|inpi|courdecassation|conseil-etat|eur-lex)\.)'),
    ('personne', r"\b(?:Monsieur|Madame|M\.|Mme|Ma[iî]tre|Me)[ \u00a0]+(?!\[)[A-ZÉÈ][\w'’-]+"),
)
CONTROLES_C = [(k, re.compile(m, re.I if k in ('lieu_dit', 'activite') else 0)) for k, m in CONTROLES]
LEGAL = re.compile(r'(?:\barticles?|\bart\.?|\b[LRDA]\.?|\(UE\)|\(CE\)|\bloi|d[ée]cret|ordonnance|directive|r[èe]glement|\bn°)[ \u00a0]*$', re.I)


def verifier(raw):
    """Relecture INDÉPENDANTE d'un DOCX anonymisé : ``{catégorie: [extraits]}`` de ce qui ressemble encore à une donnée (chiffres, montants,
    identifiants, lieux-dits, activité, contacts, personnes). Les références de textes (« article L. 145-1 », « loi n° … ») ne comptent pas."""
    z = zipfile.ZipFile(io.BytesIO(bytes(raw)))
    texte = '\n'.join(_texte(z.read(n).decode('utf-8')) for n in z.namelist() if PARTIES.match(n))
    out = {}
    for cat, rx in CONTROLES_C:
        for m in rx.finditer(texte):
            avant = texte[max(0, m.start() - 25):m.start()]
            if cat == 'chiffres' and (LEGAL.search(avant) or re.fullmatch(r'(?:19|20)\d{2}', m.group(0).strip())
                                      or (re.fullmatch(r'\d{1,4}(?:-\d{1,4}){1,3}', m.group(0).strip())
                                          and re.search(r'\bart(?:icles?|\.)', texte[max(0, m.start() - 45):m.start()], re.I))):
                continue                                  # « articles L. 145-1 et 1231-6 » : suite de références de textes
            out.setdefault(cat, [])
            if len(out[cat]) < 12:
                out[cat].append((avant[-20:] + '▮' + m.group(0) + '▮' + texte[m.end():m.end() + 15]).replace('\n', ' '))
    return out


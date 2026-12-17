"""5.6.123 : actes de procédure simples (constat de l'avocat, 17 décembre 2026).

« Dans ce dossier, à la suite de la signature du protocole, rédige des conclusions d'acceptation de désistement » partait dans le parcours
complet des conclusions en réponse (recherche approfondie à six sous-missions, analyse de l'adversaire, sélection des « écritures des
parties », jusqu'à 150 appels d'un modèle local) et posait, avant toute lecture, des questions dont la réponse était dans les pièces
(juridiction saisie). Ici :

- ``detecter`` : un acte de procédure simple (désistement, acceptation de désistement, constat d'accord, homologation d'un protocole,
  retrait du rôle, radiation) est reconnu avant les conclusions en réponse ; le parcours ``procedure_simple`` (``parcours5614``) lit
  d'abord le protocole et les actes de la procédure, cadre d'après eux, rédige, contrôle et présente — sans recherche approfondie.
- ``reperes`` : relevé déterministe, sans modèle, de la juridiction saisie et du numéro RG dans les pièces lues, avec la pièce source ;
  le cadrage ne pose plus une question dont la réponse figure aux pièces.
Rien n'est inventé : un repère introuvable reste une question précise (« Juridiction saisie et numéro RG de l'instance »).
"""
import re

from .common import fold

_VERBE = r'\b(?:prepare|preparer|preparez|redige|rediger|redigez|redaction|etablis|etablir|ecris|ecrire|fais|faire|faites|genere|produis)\w*'
SIMPLE = re.compile(r'\b(?:desistement|desister|desiste|constat d accord|homolog\w*\s+(?:du |de l |le |la |l )?(?:protocole|accord|transaction)|'
                    r'retrait du role|radiation de l affaire|conclusions de radiation|'
                    r'(?:acte|conclusions?|lettre) de constitution|constitution d avocat|constitue[rz]?\s+(?:avocat|pour)|'
                    r'protestations? et reserves?|demande de renvoi|renvoi de l audience|conclusions? de jonction|demande de jonction|'
                    r'reprise d instance|conclusions? de reprise|bordereau (?:de communication )?(?:des |de )?pieces|lettre (?:au|a la) (?:greffe|juge|president)|'
                    r'avis de (?:constitution|changement d avocat)|dessaisissement|conclusions? de caducite|demande de caducite)\b')
# 5.6.123 : actes simples de société (conseil) — une trame courte, les données de la société lues dans ses pièces
SOCIETE = re.compile(r'\b(?:convocation\w*\s+(?:a |de |d |des )?(?:l |la |une |les )?(?:assemblee|associes|actionnaires|ag[eo]?)\b|'
                     r'feuille de presence|extrait (?:du |de |d un )?(?:proces[- ]verbal|pv)|affectation (?:du |de )?(?:resultat|benefice|perte)|'
                     r'formulaire de vote|vote (?:a distance|par correspondance)|procuration|pouvoir (?:pour|de representation|en blanc|a donner)|'
                     r'(?:un |le |des )pouvoirs?\b|decisions? (?:de l |de l\s)?associe unique|proces[- ]verbal d (?:approbation|assemblee)|'
                     r'approbation des comptes|rapport de la gerance sur l affectation|attestation de depot)')
JURIDICTIONS = (r"tribunal judiciaire|tribunal de commerce|tribunal des activites economiques|tribunal de proximite|conseil de prud.?hommes|"
                r"cour d.?appel|tribunal administratif|cour administrative d.?appel|juge de l.?execution|tribunal paritaire des baux ruraux|"
                r"pole social du tribunal judiciaire")
JURIDICTION = re.compile(r"\b(" + JURIDICTIONS + r")\s+(?:de |d'|du |des )?([a-z][a-z\-' ]{1,40}?)(?=[\s,.;:)\n]|$)")
RG = re.compile(r"\b(?:r\.?\s?g\.?|repertoire general|n°\s*rg|numero rg)\s*(?:n°|no|numero)?\s*:?\s*(\d{2}\s?/\s?\d{3,6}|\d{4,6}\s?/\s?\d{2,6})")


REPONSE = re.compile(r'\bconclusions? en reponse\b|\brepond\w*\b|\breplique\w*\b|\bconclusions? (?:au fond|recapitulatives?)\b')


def _plie(texte):
    return fold(texte or '').lower().replace("'", ' ').replace('’', ' ')


DEMANDEUR = re.compile(r"\ba la requete de\s*:?\s*([^\n;]{3,160}?)(?:,|\n|;|\s+(?:ayant|demeurant|domicili|dont le siege|immatricul))")
AVOCAT = re.compile(r"\b(?:maitre|me)\s+([a-z][a-z\-']+(?:\s+[a-z][a-z\-']+){0,3}),?\s+avocate?\s+(?:au barreau|inscrite? au barreau|du barreau)\s+(?:de |d |du )?([a-z][a-z\-' ]{1,40}?)(?=[\s,.;:)\n]|$)")


def detecter(texte):
    """Vrai pour une demande de rédaction d'un acte de procédure simple (verbe de production ou « conclusions » + objet simple)."""
    f = _plie(texte)
    if REPONSE.search(f):   # des conclusions qui répondent à l'adversaire ne sont jamais un acte simple, même avec un bordereau
        return False
    return bool(SIMPLE.search(f) and (re.search(_VERBE, f) or 'conclusions' in f))


def detecter_societe(texte):
    """Vrai pour un acte simple de société demandé (verbe de production + convocation, feuille de présence, extrait de PV, affectation du
    résultat, pouvoir, procuration, formulaire de vote à distance, décision de l'associé unique…)."""
    f = _plie(texte)
    return bool(SOCIETE.search(f) and re.search(_VERBE, f))


def reperes(sources):
    """``sources`` : [(libellé de la pièce, texte)] ; rend {'juridiction', 'rg', 'source_juridiction', 'source_rg'} trouvés (premier relevé)."""
    out = {}
    for libelle, texte in sources:
        f = fold(str(texte or '')).lower().replace('’', "'")
        if 'juridiction' not in out:
            m = JURIDICTION.search(f)
            if m:
                lieu = ' '.join(m.group(2).split()[:4]).strip(" -'")
                out['juridiction'] = (m.group(1) + (' de ' + lieu if lieu else '')).strip()
                out['source_juridiction'] = str(libelle)[:200]
        if 'rg' not in out:
            m = RG.search(f)
            if m:
                out['rg'] = re.sub(r'\s', '', m.group(1))
                out['source_rg'] = str(libelle)[:200]
        if 'demandeur' not in out:
            m = DEMANDEUR.search(f)
            if m:
                out['demandeur'] = ' '.join(m.group(1).split())[:120]
                out['source_demandeur'] = str(libelle)[:200]
        for m in AVOCAT.finditer(f):
            nom = ' '.join(m.group(1).split()).strip(' ,')
            barreau = ' '.join((m.group(2) or '').split())
            avocats = out.setdefault('avocats', [])
            if nom and all(a['nom'] != nom for a in avocats) and len(avocats) < 6:
                avocats.append({'nom': nom, 'barreau': barreau, 'source': str(libelle)[:200]})
    return out


def textes_des_extraits(contents, limite=24000):
    """Textes lisibles des résultats parents (extraits de pièces) : [(libellé, texte)], bornés."""
    out, total = [], 0
    for c in contents or ():
        cont = c.get('contenu') if isinstance(c, dict) else None
        items = (cont or {}).get('items') if isinstance(cont, dict) else None
        for it in items or ():
            if not isinstance(it, dict):
                continue
            texte = str(it.get('extrait') or it.get('excerpt') or it.get('texte') or it.get('text') or it.get('contenu') or '')
            if not texte:
                continue
            libelle = str(it.get('piece') or it.get('name') or it.get('source') or it.get('path') or it.get('nom') or c.get('code') or '')
            out.append((libelle, texte[:6000]))
            total += len(texte[:6000])
            if total >= limite:
                return out
    return out


REDACTION = ('Rédiger l’acte de procédure demandé, complet et court, d’après les pièces lues : en-tête (juridiction, numéro RG, parties et leurs '
             'avocats tels qu’ils figurent aux pièces), puis le corps propre à l’acte, puis le dispositif ou la signature. Selon l’acte : '
             '(1) acceptation de désistement : bref rappel de la procédure et du protocole (date, stipulation relative au désistement, aux dépens '
             'et aux frais) ; le désistement n’est parfait que par l’acceptation du défendeur (CPC, art. 395) ; l’acceptation est expresse ou '
             'implicite (art. 397) ; le désistement emporte, sauf convention contraire, soumission de payer les frais de l’instance éteinte '
             '(art. 399) : appliquer la stipulation du protocole sur les dépens et les frais ; l’extinction de l’instance est constatée par une '
             'décision de dessaisissement (art. 384) ; dispositif : accepter le désistement (d’instance, et d’action si le protocole le prévoit), '
             'constater l’extinction de l’instance et le dessaisissement, statuer sur les dépens conformément au protocole ; ne pas reproduire les '
             'clauses confidentielles du protocole au-delà du nécessaire. (2) Constitution d’avocat : partie représentée, avocat constitué '
             '(barreau, adresse, toque si elle figure au dossier), juridiction et numéro RG, sans discussion. (3) Protestations et réserves '
             '(mesure d’expertise sollicitée, défense) : ne pas s’opposer à la mesure, formuler toutes protestations et réserves d’usage sans '
             'reconnaissance de responsabilité ni de garantie, proposer le cas échéant de compléter la mission de l’expert, dépens réservés. '
             '(4) Homologation, retrait du rôle ou radiation : rappel de l’accord ou du motif et demande correspondante. '
             'Champs absents des pièces en [À COMPLÉTER : …], jamais inventés ; aucune autre référence juridique que celles citées ici.')


def reperes_index(desk, matter, limite=40):
    """Repères (juridiction, RG) relevés dans les documents DÉJÀ indexés du dossier (aucun téléchargement, aucun modèle) : pour un cadrage
    fait avant la lecture des pièces. Les actes de procédure et protocoles d'abord, puis les plus récents."""
    try:
        from .index import DocumentIndex
        i = DocumentIndex(desk.c['state_dir'])
        try:
            lignes = i.db.execute("SELECT path, text FROM docs WHERE matter=? AND COALESCE(error,'')='' AND COALESCE(text,'')<>'' ORDER BY modified DESC LIMIT 400",
                                  (str(matter),)).fetchall()
        finally:
            i.db.close()
    except Exception:   # noqa: BLE001 — index absent : aucun repère
        return {}
    cles = re.compile(r'protocole|assignation|conclusion|ordonnance|jugement|requete|constitution|convocation|avis')
    lignes = sorted(lignes, key=lambda r: 0 if cles.search(fold(str(r[0])).lower()) else 1)[:limite]
    return reperes([(str(r[0]).rsplit('/', 1)[-1], str(r[1] or '')[:20000]) for r in lignes])


# 5.6.123 : questions posées à l'avocat — une vraie phrase et une aide, jamais le nom technique d'un champ (« Partie adverse »).
QUESTIONS = (
    (('juridiction',), 'Quelle juridiction est saisie, et sous quel numéro RG ?',
     'Exemple : tribunal judiciaire de Lyon, RG 24/01234. Laissez vide si vous ne savez pas : l’acte gardera « [À COMPLÉTER] ».'),
    (('partie adverse', 'adversaire', 'defendeur', 'demandeur'), 'Qui est la partie adverse (nom de la personne ou de la société) ?',
     'Indiquez son nom tel qu’il figure dans l’assignation ou le protocole ; son avocat, s’il est connu.'),
    (('voie',), 'Quelle procédure : au fond, en référé ou devant le juge de l’exécution ?', 'Répondez « fond », « référé » ou « exécution ».'),
    (('representation',), 'La représentation par avocat est-elle obligatoire devant cette juridiction ?', 'Répondez « oui », « non » ou « à vérifier ».'),
    (('mandat',), 'Le client vous a-t-il donné mandat pour cet acte ?', 'Répondez « oui » ou « non ».'),
    (('audience',), 'Date de la prochaine audience, si elle est fixée ?', 'Format JJ/MM/AAAA ; laissez vide si elle n’est pas fixée.'),
    (('rg', 'numero'), 'Quel est le numéro RG de l’instance ?', 'Il figure sur l’assignation, les avis du greffe ou les conclusions.'),
)


def question_claire(champ):
    """(question, aide) pour un champ demandé par une étape de mission ; à défaut, une question construite sur le libellé du champ."""
    f = fold(str(champ or '')).lower().replace('_', ' ')
    for cles, q, aide in QUESTIONS:
        if any(re.search(r'\b' + re.escape(c) + r'\b', f) for c in cles):   # mots entiers : « rg » n'est pas dans « charge »
            return q, aide
    libelle = str(champ or '').replace('_', ' ').strip()
    return ('Précisez : %s' % libelle if libelle else 'Précisez cette information'), 'Laissez vide si vous ne savez pas : la mention restera « [À COMPLÉTER] » dans l’acte.'


REDACTION_SOCIETE = ('Rédiger l’acte de société demandé, complet et court, sur le modèle du cabinet s’il existe, d’après les pièces lues '
                     '(statuts à jour, extrait Kbis, derniers procès-verbaux, comptes) : dénomination, forme, capital, siège, numéro RCS, dirigeants, '
                     'associés ou actionnaires et répartition du capital tels qu’ils figurent aux pièces. Selon l’acte : convocation (organe qui '
                     'convoque, date, heure et lieu, ordre du jour, documents tenus à disposition, modalités de participation et de vote prévues par '
                     'les statuts ; en SARL, convocation par le gérant dans les formes et délais réglementaires, C. com., art. L. 223-27) ; feuille '
                     'de présence (associés présents, représentés ou votant à distance, nombre de parts ou d’actions et de voix, émargement, '
                     'certification par le bureau) ; extrait de procès-verbal (résolutions concernées seulement, certifié conforme par le '
                     'représentant légal) ; affectation du résultat (résultat de l’exercice, prélèvement d’un vingtième au moins pour la réserve '
                     'légale tant qu’elle n’atteint pas le dixième du capital, en SARL et sociétés par actions, C. com., art. L. 232-10 ; '
                     'report à nouveau, réserves, dividendes) ; pouvoir ou procuration (mandant, mandataire, assemblée ou acte visé, étendue, '
                     'date, signature) ; formulaire de vote à distance (en SA, de droit, C. com., art. L. 225-107 ; en SARL, si les statuts '
                     'l’admettent, art. L. 223-27 ; ailleurs, selon les statuts) ; décision de l’associé unique. Données absentes des pièces en '
                     '[À COMPLÉTER : …], jamais inventées (montants, dates, nombre de parts) ; aucune autre référence juridique que celles citées ici.')

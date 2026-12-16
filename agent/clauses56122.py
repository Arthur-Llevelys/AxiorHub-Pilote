"""5.6.122 (lot RW3) : bibliothèque de clauses insérables par instruction (« ajoute une clause de confidentialité renforcée », « ajoute une
clause américaine concernant la cession des titres dans le pacte »).

Trames de travail à l'état de brouillon, à relire par l'avocat : les repères ``[À COMPLÉTER]`` et ``[À VÉRIFIER]`` restent visibles, chaque
clause porte ses points à vérifier (ajoutés en commentaire dans le document) et ses ancres de placement (la clause est proposée à la fin de la
section la plus proche, sinon avant la durée ou le droit applicable, sinon à la fin du document). Aucune référence n'est citée sans repère
« à vérifier » sauf les articles du Code civil d'usage constant. Le choix de la clause est fait par règles (aucun modèle) ; l'insertion n'a
lieu qu'après la décision de l'avocat, en modification suivie.
"""
import re
import unicodedata

CLAUSES = (
    {'id': 'confidentialite_renforcee', 'titre': 'Confidentialité renforcée',
     'mots': (r'confidentialit\w* renforc', r'confidentialit\w* (stricte|accrue|absolue)', r'clause de confidentialit'),
     'domaines': ('pacte', 'contrat', 'cession', 'statuts', 'protocole'),
     'ancres': (r'confidentialit', r'non[- ]concurrence', r'obligations? des parties'),
     'texte': [
         'Article [●] — Confidentialité renforcée',
         '1. Sont confidentielles toutes les informations, quel qu’en soit le support, relatives aux Parties, à la Société, à ses activités, à ses '
         'clients et au présent acte, communiquées avant ou après sa signature (les « Informations Confidentielles »), à l’exception de celles qui '
         'sont ou deviennent publiques sans manquement au présent article, ou dont la Partie qui les reçoit établit qu’elle les détenait '
         'légitimement auparavant.',
         '2. Chaque Partie s’interdit de divulguer les Informations Confidentielles et de les utiliser à une autre fin que l’exécution du présent '
         'acte. Elle ne les communique qu’à ses dirigeants, salariés et conseils qui ont besoin d’en connaître, après les avoir informés de leur '
         'caractère confidentiel et soumis à une obligation au moins équivalente ; elle répond de leur respect.',
         '3. Chaque Partie met en œuvre des mesures de protection au moins équivalentes à celles qu’elle applique à ses propres informations '
         'sensibles, et au minimum : accès limité et tracé, conservation sécurisée, interdiction de copie non nécessaire [À COMPLÉTER : mesures '
         'particulières].',
         '4. Lorsqu’une divulgation est exigée par la loi, une autorité ou une juridiction, la Partie concernée en informe préalablement l’autre, '
         'dans la mesure permise, et limite la divulgation au strict nécessaire.',
         '5. À première demande et en tout état de cause à la fin du présent acte, chaque Partie restitue ou détruit les Informations '
         'Confidentielles et en atteste par écrit, sauf conservation imposée par la loi.',
         '6. Les obligations du présent article survivent pendant [À COMPLÉTER : durée, par exemple cinq] ans après la fin du présent acte.',
         '7. Tout manquement donne lieu au paiement d’une indemnité forfaitaire de [À COMPLÉTER] euros par manquement constaté, sans préjudice '
         'de toute autre réparation ni de mesures de cessation (article 1231-5 du Code civil).'],
     'points': ['Montant de la clause pénale : proportionné (le juge peut le modérer, article 1231-5 du Code civil).',
                'Articulation avec un accord de confidentialité déjà signé et avec le secret des affaires.',
                'Durée de survie adaptée à la nature des informations.']},
    {'id': 'clause_americaine', 'titre': 'Clause d’offre réciproque (clause dite « américaine » ou « buy or sell »)',
     'mots': (r'clause\w* americaine', r'buy[- ]or[- ]sell', r'shot[- ]?gun', r'offre reciproque', r'clause\w* russe'),
     'domaines': ('pacte',),
     'ancres': (r'sortie forcee', r'sortie conjointe', r'preemption', r'cessions? des? (titres|actions|parts)', r'transferts? des? (titres|actions|parts)',
                r'inalienabilit'),
     'texte': [
         'Article [●] — Clause d’offre réciproque (clause dite « américaine »)',
         '1. À compter de [À COMPLÉTER : date, ou événement déclencheur, par exemple un désaccord persistant sur une décision importante constaté dans '
         'les conditions de l’article [●]], chacune des Parties [À COMPLÉTER : Parties concernées] (l’« Initiateur ») peut notifier à l’autre (le '
         '« Destinataire ») une offre ferme et irrévocable d’acquérir l’intégralité des Titres détenus par le Destinataire à un prix par Titre '
         'qu’elle fixe dans sa notification (l’« Offre »), accompagnée d’une justification du financement.',
         '2. Le Destinataire dispose d’un délai de [À COMPLÉTER : par exemple soixante] jours à compter de la réception de l’Offre pour notifier à '
         'l’Initiateur, à son choix : (a) son acceptation de céder l’intégralité de ses Titres au prix par Titre de l’Offre ; ou (b) sa décision '
         'd’acquérir l’intégralité des Titres de l’Initiateur au même prix par Titre.',
         '3. À défaut de notification dans ce délai, le Destinataire est réputé avoir accepté de céder ses Titres aux conditions de l’Offre.',
         '4. La cession est réalisée dans les [À COMPLÉTER] jours qui suivent l’option exercée ou réputée exercée, contre paiement comptant du prix. '
         'À cette fin, chaque Partie consent dès la signature du présent pacte une promesse de vente et une promesse d’achat portant sur ses '
         'Titres, aux conditions du présent article (articles 1124 et 1591 du Code civil).',
         '5. Pendant le délai d’option et jusqu’à la réalisation de la cession, aucune Partie ne peut céder, nantir ni grever ses Titres.'],
     'points': ['Compatibilité avec les statuts : agrément, préemption statutaire, inaliénabilité [À VÉRIFIER].',
                'SARL : formalités et opposabilité des cessions de parts sociales, et procédure d’agrément éventuelle [À VÉRIFIER : Code de commerce].',
                'Déséquilibre financier entre associés : la partie la plus fortunée peut imposer son prix ; envisager un prix plancher ou une expertise.',
                'Titres communs ou indivis (conjoint, régime matrimonial), fiscalité de la cession, sort des comptes courants.']},
)


def _plat(texte):
    t = unicodedata.normalize('NFKD', str(texte or '').replace('’', "'")).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'\s+', ' ', t).strip()


def chercher(instruction):
    """Clause demandée par l'instruction (« ajoute une clause … »), ou None : la demande part alors au modèle."""
    p = _plat(instruction)
    if not re.search(r'\b(ajout\w*|insere\w*|inser\w*|prevo\w*|mets|mettre|rajout\w*|integre\w*|redige\w*)\b', p):
        return None
    for c in CLAUSES:
        if any(re.search(m, p) for m in c['mots']):
            return c
    return None


def est_titre(texte):
    """Intitulé de section : court et sans ponctuation finale de phrase (les blocs observés n'ont pas de style)."""
    t = str(texte or '').strip()
    return 0 < len(t) < 90 and not t.endswith(('.', ';', ':', ',', '»'))


def placement(clause, blocs):
    """Bloc après lequel insérer la clause : fin de la section la plus proche (ancre), sinon juste avant la durée, le droit applicable ou la
    signature, sinon après le dernier paragraphe. ``blocs`` : liste ordonnée de dicts ``block_id``, ``text``, ``patchable``."""
    utiles = [b for b in blocs if b.get('patchable') and str(b.get('text') or '').strip()]
    if not utiles:
        return None
    titres = [i for i, b in enumerate(utiles) if est_titre(b['text'])]
    for motif in clause['ancres']:
        trouves = [i for i in titres if re.search(motif, _plat(utiles[i]['text']))]
        if trouves:
            debut = trouves[-1]
            suivant = next((i for i in titres if i > debut), None)
            return utiles[(suivant - 1) if suivant is not None and suivant - 1 >= debut else len(utiles) - 1]
    for i in titres:
        if re.search(r'^(article \S+ )?[-—:. ]*(duree|droit applicable|loi applicable|litiges|election de domicile|fait a )', _plat(utiles[i]['text'])) and i > 0:
            return utiles[i - 1]
    return utiles[-1]

"""5.6.124 (audit B123-12, principe de l'avocat du 17 décembre 2026) : une requête vers une base de droit public est PSEUDONYMISÉE puis
envoyée — jamais bloquée.

Constat de l'audit : ne contenir aucun nom DÉJÀ CONNU du cabinet ne prouve pas l'anonymat (nouvelle partie, montant, date précise…).
Décision de l'avocat : « Pseudonymiser et envoyer » — noms, montants, IBAN, dates précises remplacés par des marqueurs ; la recherche part
automatiquement, avec la mention de ce qui a été masqué. La recherche juridique n'est jamais empêchée.

Ce qui est masqué, dans cet ordre :
1. les identités et numéros connus ou reconnaissables du pseudonymiseur commun (``pseudo540`` : personnes et sociétés du registre,
   courriels, téléphones, IBAN, numéros de sécurité sociale, SIRET, adresses, références de dossier…) ;
2. les MONTANTS (« 12 000 € », « 3 500,50 euros », « 1,2 M€ ») ;
3. les DATES PRÉCISES (« 3 mars 2024 », « 03/03/2024 », « 2024-03-03 ») — une année seule, un article ou un délai (« 2 ans ») restent ;
4. les noms qu'aucun registre ne connaît encore : mot après une civilité (« M. Quentravel », « Maître Brivonax », « société Zelcor ») et mot
   entièrement en capitales qui n'est ni un sigle juridique ni une abréviation courante.
Les marqueurs sont neutres (``[PERSONNE]``, ``[MONTANT]``…) : une requête de recherche n'est jamais réidentifiée. Aucun appel réseau ici."""
import re

MONTANT = __import__("agent.pseudo540", fromlist=["MONTANT_RX"]).MONTANT_RX   # 5.6.124 : euros et dollars, même motif que l'envoi externe
MOIS = r"(?:janv(?:ier)?|f[ée]v(?:rier)?|mars|avr(?:il)?|mai|juin|juil(?:let)?|ao[uû]t|sept(?:embre)?|oct(?:obre)?|nov(?:embre)?|d[ée]c(?:embre)?)\.?"
DATE = re.compile(r"(?i)\b(?:1er|[0-3]?\d)\s+" + MOIS + r"\s+(?:19|20)\d{2}\b|\b[0-3]?\d[/.-][01]?\d[/.-](?:19|20)?\d{2}\b|\b(?:19|20)\d{2}-[01]\d-[0-3]\d\b")
CIVILITE = re.compile(r"\b(?:M\.|Mme|Mlle|Monsieur|Madame|Mademoiselle|Ma[iî]tre|Me|Dr|Docteur|soci[ée]t[ée]|SAS|SARL|SA|SCI|SNC|EURL|SASU)\s+"
                      r"([A-ZÀ-Ý][\wÀ-ÿ'’-]{1,40}(?:\s+[A-ZÀ-Ý][\wÀ-ÿ'’-]{1,40}){0,2})")
CAPITALES = re.compile(r"(?<![\[\w])[A-ZÀ-Ý][A-ZÀ-Ý'’-]{2,}(?![\w\]])")   # jamais l'intérieur d'un marqueur déjà posé
# date d'un texte ou d'une décision (« loi du 6 juillet 1989 », « Cass. civ. 1re, 12 mai 2021 ») : une RÉFÉRENCE, gardée
AVANT_REFERENCE = re.compile(r"(?i)(?:\bloi|d[ée]cret|ordonnance|arr[êe]t|d[ée]cision|jugement|directive|r[èe]glement|\bcass\.?|\bciv\.?|"
                             r"\bcom\.?|\bsoc\.?|\bcrim\.?|\b1re|\b[23]e|\bce|\bcjue|\bcedh|\bass\.?\s*pl[ée]n\.?)[\s,.]*(?:du|en date du)?\s*$")
# sigles et abréviations courants d'une requête juridique : gardés
SIGLES = frozenset(('CA', 'TJ', 'CE', 'CC', 'CEDH', 'CJUE', 'CPH', 'TAE', 'TGI', 'TI', 'CPC', 'CPP', 'CGI', 'CJA', 'CSP', 'CSS', 'CCH', 'CRPA',
                    'RG', 'ECLI', 'JORF', 'UE', 'RGPD', 'TVA', 'SAS', 'SARL', 'SCI', 'SNC', 'EURL', 'SASU', 'CDI', 'CDD', 'CSE', 'URSSAF',
                    'CNIL', 'AMF', 'ACPR', 'INPI', 'EUIPO', 'OEB', 'CIV', 'COM', 'SOC', 'CRIM', 'ASS', 'PLEN', 'QPC', 'GAP', 'LCEN', 'LME',
                    'IBAN', 'BIC', 'SIRET', 'SIREN', 'NIR', 'RCS', 'CAD', 'USD', 'NEQ', 'NAS', 'TPS', 'TVQ', 'CCQ', 'CPC', 'LRQ', 'RLRQ',
                    'TAL', 'TAT', 'TAQ', 'CNESST', 'SAAQ', 'RAMQ', 'ARTICLE', 'ARTICLES', 'CODE', 'LOI', 'DECRET', 'DÉCRET', 'CASS', 'CIVIL', 'PENAL', 'PÉNAL', 'TRAVAIL', 'COMMERCE'))


def pseudonymiser(config, texte):
    """``{'requete', 'masques'}`` : la requête pseudonymisée (ce qui part vraiment) et le nombre de marqueurs posés par catégorie.
    Ne lève jamais pour une requête ordinaire ; jamais de blocage."""
    texte = re.sub(r'[\x00-\x1f]', ' ', str(texte or ''))[:3000]
    masques = {}

    def poser(categorie, motif, cible, groupe=0):
        def remplacer(m):
            masques[categorie] = masques.get(categorie, 0) + 1
            if groupe:
                return m.group(0)[:m.start(groupe) - m.start(0)] + '[%s]' % categorie
            return '[%s]' % categorie
        return motif.sub(remplacer, cible)

    try:   # 1. identités et numéros du pseudonymiseur commun (registre du cabinet et motifs) ; marqueurs rendus neutres
        from .pseudo540 import Pseudonymizer
        ps = Pseudonymizer(config or {}, montants=True)   # montants (euros, dollars) masqués avant les noms en capitales (« CAD »)
        sortie = ps.apply(texte)
        for cat, n in (ps.counts or {}).items():
            if n:
                masques[cat] = masques.get(cat, 0) + n
        texte = re.sub(r'\[([A-Z_]+?)_\d+\]', r'[\1]', sortie)
    except Exception:   # noqa: BLE001 — pseudonymiseur indisponible : les motifs ci-dessous s'appliquent quand même
        pass
    texte = poser('MONTANT', MONTANT, texte)

    def date(m):
        if AVANT_REFERENCE.search(m.string[max(0, m.start() - 40):m.start()]):
            return m.group(0)
        masques['DATE'] = masques.get('DATE', 0) + 1
        return '[DATE]'
    texte = DATE.sub(date, texte)
    texte = poser('PERSONNE', CIVILITE, texte, groupe=1)

    def capitales(m):
        mot = m.group(0)
        from .pseudo540 import NOT_NAMES
        if mot.upper() in SIGLES or mot.strip("'’-").upper() in SIGLES or mot.upper() in NOT_NAMES:   # sigles et mots d'intitulé (COUR, DISTRICT…)
            return mot
        masques['PERSONNE'] = masques.get('PERSONNE', 0) + 1
        return '[PERSONNE]'
    texte = CAPITALES.sub(capitales, texte)
    return {'requete': ' '.join(texte.split()), 'masques': masques}


LIBELLES = {'PERSONNE': 'nom', 'SOCIETE': 'société', 'ADRESSE': 'adresse', 'COURRIEL': 'courriel', 'TELEPHONE': 'téléphone', 'IBAN': 'IBAN',
            'NUMERO': 'numéro', 'DATE_NAISSANCE': 'date de naissance', 'REFERENCE': 'référence', 'DOSSIER': 'référence de dossier',
            'CHEMIN': 'chemin de fichier', 'MONTANT': 'montant', 'DATE': 'date'}


def mention(masques):
    """Phrase lisible de ce qui a été masqué (« Masqués avant l'envoi : 2 noms, 1 montant. »), '' si rien."""
    parties = []
    for cat, n in sorted((masques or {}).items(), key=lambda x: (-x[1], LIBELLES.get(x[0], x[0].lower()))):   # ordre stable
        lib = LIBELLES.get(cat, cat.lower())
        parties.append('%d %s%s' % (n, lib, 's' if n > 1 and not lib.endswith('s') else ''))
    return ('Masqués avant l’envoi : %s.' % ', '.join(parties)) if parties else ''

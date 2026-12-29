"""5.6.134 (lot EQ) : les six équipes prêtes à l'emploi, et celle qui convient au travail confié.

Rien n'est écrit dans la base : une équipe prête est la même pour tous. Pour la changer, on la copie dans ses équipes. Le choix se fait par des mots de la demande, sans appel à
l'IA : il est immédiat, toujours le même pour la même phrase, montré avant le lancement et modifiable d'un geste."""
import re

PREFIXE = 'prete-'
_VERIF = ('citations', 'Vérificateur des sources', '', '', 'normal')
_ADVERSE = 'Cherche ce que l’autre partie opposera de plus solide, et les phrases du projet qui l’aident.'

# (rôle, nom, mission, consigne, effort), dans l'ordre de passage
PRETES = (
    {'cle': 'contentieux', 'nom': 'Contentieux', 'usage': 'Conclusions, assignation, mise en demeure, contestation.', 'agents': (
        ('lecteur', 'Analyste des pièces', 'Relève les faits, les preuves et les contradictions entre les pièces.',
         'Range chaque fait dans l’une de ces listes : établi par une pièce ; affirmé par une partie sans preuve ; contesté. Pour chaque prétention, dis la pièce qui la prouve, ou « pièce manquante ».', 'normal'),
        ('chercheur', 'Juriste documentaliste', 'Cherche les textes et les décisions utiles, pour et contre notre client.', '', 'normal'),
        ('delais', 'Contrôleur procédural', 'Relève les délais, la prescription, la recevabilité et les sommes.',
         'Relève d’abord les délais dont dépend la recevabilité : prescription, forclusion, délai de convocation ou de recours. Prends le point de départ dans une pièce.', 'normal'),
        ('redacteur', 'Rédacteur juridique', 'Rédige l’acte à partir des pièces et des notes de l’équipe.', '', 'approfondi'),
        ('contradicteur', 'Avocat adverse', _ADVERSE, '', 'approfondi'),
        ('libre', 'Correcteur juridique', 'Vérifie les erreurs de droit, les oublis et les incohérences du projet.',
         'Vérifie dans l’ordre : chaque demande a un fait, une pièce et une règle ; chaque somme porte son vrai nom et son calcul ; aucune demande due n’est oubliée ; le projet ne se contredit pas ; rien n’affaiblit '
         'notre client sans nécessité. Corrige seulement ce qui est faux ou manquant.', 'normal'), _VERIF)},
    {'cle': 'contrats', 'nom': 'Contrats', 'usage': 'Rédiger, relire ou négocier un contrat.', 'agents': (
        ('lecteur', 'Analyste du contrat', 'Lit le contrat clause par clause et relève les risques pour notre client.',
         'Pour chaque clause qui compte, dis ce qu’elle impose, à qui, et le risque pour notre client. Relève les clauses absentes, les renvois faux, les définitions qui se contredisent, les durées et les plafonds.', 'normal'),
        ('chercheur', 'Juriste documentaliste', 'Cherche les règles impératives et les décisions qui touchent ces clauses.', '', 'normal'),
        ('redacteur', 'Rédacteur de contrats', 'Rédige le contrat, les clauses de remplacement ou la note d’audit.',
         'Quand tu proposes une clause, donne son texte complet, prêt à reprendre, puis une solution de repli que l’autre partie peut accepter.', 'approfondi'),
        ('contradicteur', 'Avocat de l’autre partie', 'Lit le projet dans l’intérêt de l’autre partie et cherche ce qu’elle refusera.', '', 'approfondi'), _VERIF)},
    {'cle': 'cession', 'nom': 'Cession et acquisition', 'usage': 'Titres, fonds de commerce, garantie d’actif et de passif.', 'agents': (
        ('lecteur', 'Analyste des documents', 'Relève l’état de la société ou du fonds, et ce qui manque.',
         'Relève : ce qui est cédé et par qui ; les agréments, les droits de préemption et les accords à obtenir ; les dettes, les garanties données, les litiges et les contrats qui prennent fin avec la cession ; les '
         'documents absents.', 'normal'),
        ('chercheur', 'Juriste en droit des sociétés', 'Cherche les règles de la cession, de l’agrément et des garanties.', '', 'normal'),
        ('libre', 'Fiscaliste', 'Relève les conséquences fiscales de l’opération, pour chaque partie.',
         'Relève les conséquences fiscales à traiter : droits d’enregistrement, plus-value, sort des déficits, TVA. Ne donne un taux ou un seuil que s’il figure dans une pièce ou un texte joint ; sinon écris « à vérifier ».', 'normal'),
        ('delais', 'Analyste financier', 'Relève le prix, les comptes et les délais ; AxiorHub fait les calculs.',
         'Relève le prix, sa répartition, les compléments de prix, les plafonds, les seuils et la durée des garanties, et le calendrier de l’opération.', 'normal'),
        ('redacteur', 'Rédacteur des actes', 'Rédige l’acte ou la note demandés.',
         'Quand une donnée essentielle manque, garde sa place entre crochets et poursuis : n’invente ni un prix, ni une date, ni une partie.', 'approfondi'),
        ('contradicteur', 'Avocat de l’autre partie', 'Lit le projet dans l’intérêt de l’autre partie et cherche ce qu’elle refusera.', '', 'approfondi'), _VERIF)},
    {'cle': 'numerique', 'nom': 'Numérique et RGPD', 'usage': 'Données personnelles, logiciels, contrats informatiques, IA.', 'agents': (
        ('lecteur', 'Analyste des pièces', 'Relève les traitements, les données, les prestataires et les engagements.',
         'Relève : qui décide du traitement et qui agit pour son compte ; les données, leur but et leur durée ; les transferts hors de l’Union européenne ; la sécurité ; la disponibilité, la réversibilité, la propriété '
         'et la responsabilité dans les contrats informatiques.', 'normal'),
        ('chercheur', 'Juriste en droit du numérique', 'Cherche les règles et les décisions sur les données, les logiciels et l’IA.', '', 'normal'),
        ('redacteur', 'Rédacteur', 'Rédige le document à partir des pièces et des notes de l’équipe.', '', 'approfondi'),
        ('contradicteur', 'Avocat de l’autre partie', 'Se met à la place de l’autorité ou de l’autre partie, et cherche ce qu’elle reprochera.', '', 'approfondi'), _VERIF)},
    {'cle': 'consultation', 'nom': 'Consultation juridique', 'usage': 'Répondre à une question, mesurer un risque.', 'agents': (
        ('lecteur', 'Analyste des pièces', 'Relève les faits qui décident de la réponse, et ceux qui manquent.', '', 'normal'),
        ('chercheur', 'Juriste documentaliste', 'Cherche les textes et les décisions utiles, pour et contre notre client.', '', 'normal'),
        ('redacteur', 'Rédacteur de la consultation', 'Répond à la question, avec les conditions, les risques et les suites.',
         'Commence par la réponse, en deux phrases. Donne ensuite chaque condition de la règle avec le fait qui la remplit ou qui manque, puis le risque, puis ce que le client doit faire et avant quand.', 'approfondi'), _VERIF)},
    {'cle': 'opinion', 'nom': 'Seconde opinion', 'usage': 'Faire vérifier un raisonnement ou un acte déjà rédigé.', 'agents': (
        ('chercheur', 'Juriste indépendant', 'Cherche la règle applicable sans se fier à la conclusion déjà écrite.',
         'Une conclusion a déjà été écrite. Ne la reprends pas et ne cherche pas à la confirmer : pars des faits et des textes, et dis la solution à laquelle ils conduisent.', 'approfondi'),
        ('contradicteur', 'Contradicteur', 'Cherche à démontrer que la conclusion est fausse.',
         'Cherche l’erreur : une condition oubliée, un texte qui n’est plus en vigueur, un délai mal compté, une pièce contraire, un fait supposé. Si tu n’en trouves pas, dis-le.', 'approfondi'),
        ('redacteur', 'Superviseur', 'Compare les analyses et dit si la conclusion tient.',
         'Ne rassure pas l’avocat. Commence par dire si la conclusion tient, ne tient pas, ou tient sous condition. Donne ensuite chaque erreur trouvée, avec la phrase visée, la raison et la correction. Termine par ce qui '
         'n’a pas pu être vérifié.', 'approfondi'), _VERIF)},
)

# le premier motif trouvé décide ; l'ordre va du plus précis au plus général
_CHOIX = tuple((cle, re.compile(motif, re.I)) for cle, motif in (
    ('opinion', r"second(?:e)? (?:opinion|avis|regard)|contre-?expertise juridique|(?:v[ée]rifie[rz]?|contr[ôo]le[rz]?|critique[rz]?|remets? en cause|r[ée]examine[rz]?)\b.{0,40}\b(?:mon|ma|notre|cette|ce)\s+"
                r"(?:raisonnement|analyse|conclusion|consultation|avis)\b|(?:ai|avons)-(?:je|nous) raison|conclusion est (?:erron[ée]e|fausse)"),
    ('cession', r"cessions? (?:de |des |du |d[’'])?(?:\d+ ?% )?(?:de |des |du )?(?:titres|actions|parts|fonds|droits sociaux|contr[ôo]le|la soci[ée]t[ée]|l[’']entreprise)|garantie d[’']actif|\bGAP\b|rach[ae]t\w* (?:de |des |du |d[’'])?"
                r"(?:titres|actions|parts|fonds|la soci[ée]t[ée]|l[’']entreprise)|acquisition (?:de |des |du |d[’'])?(?:titres|actions|parts|fonds|la soci[ée]t[ée]|l[’']entreprise)|due diligence|pacte d[’']associ|pacte d[’']actionnaires"),
    ('numerique', r"\bRGPD\b|\bCNIL\b|donn[ée]es (?:[àa] caract[èe]re )?personnel|\bAIPD\b|\bDPA\b|\bSaaS\b|logiciel|infog[ée]rance|h[ée]bergement (?:informatique|de donn)|intelligence artificielle|r[èe]glement IA|cookies|"
                  r"contrats? informatiques?|site internet|cyber|violation de donn"),
    ('contentieux', r"conclusions? (?:en |d[’']|r[ée]cap|adverses|responsives|n°)|conclusions\b|assign|mise en demeure|requ[êe]te|r[ée]f[ée]r[ée]|\bappel (?:de|du|contre|d[’'])|d[ée]claration d[’']appel|pourvoi|plaidoirie|contest|"
                    r"prud[’']hom|d[ée]claration de cr[ée]ance|injonction de payer|impay[ée]|recours|m[ée]moire en|plainte|licenci|r[ée]clam|pr[ée]judice|expulsion"),
    ('contrats', r"contrat|clause|avenant|\bbail\b|conditions g[ée]n[ée]rales|\bCG[VU]\b|protocole|transaction|accord de confidentialit|\bNDA\b|lettre d[’']intention|n[ée]goci"),
))


def choisir(travail):
    """Clé de l'équipe prête qui convient. Une question ou une demande sans mot reconnu : « Consultation juridique »."""
    t = ' '.join(str(travail or '').split())
    return next((cle for cle, motif in _CHOIX if motif.search(t)), 'consultation')


def prete(cle):
    """L'équipe, à la même forme que celles de la base (``equipe134._vue``) ; None si la clé est inconnue."""
    from .equipe134 import ROLES, nouvel_agent
    from .navigation133 import tr
    cle = str(cle or '')
    x = next((x for x in PRETES if x['cle'] == (cle[len(PREFIXE):] if cle.startswith(PREFIXE) else cle)), None)
    if not x:
        return None
    agents = [nouvel_agent(role, effort=effort, nom=nom, mission=mission or ROLES[role]['mission'], consigne=consigne,
                           **({'consulte': ['pieces', 'droit']} if role == 'libre' else {})) for role, nom, mission, consigne, effort in x['agents']]
    return {'id': PREFIXE + x['cle'], 'nom': tr(x['nom']), 'usage': tr(x['usage']), 'defaut': False, 'agents': agents, 'version': 0, 'propose': False, 'prete': True}


def toutes():
    return [prete(x['cle']) for x in PRETES]


def par_nom(nom):
    """« Contentieux », dans la langue de l'écran ou en français."""
    plat = ' '.join(str(nom or '').split()).casefold()
    return next((y for x in PRETES for y in [prete(x['cle'])] if plat in (x['nom'].casefold(), y['nom'].casefold())), None)

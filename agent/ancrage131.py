"""5.6.131 : des réponses ancrées dans les sources, pour que l'IA n'invente ni règle de droit ni fait de dossier.

Trois garde-fous posés par le logiciel, quoi que réponde l'IA :

- **le droit** : les connecteurs juridiques du cabinet sont interrogés avant la réponse (``juridique5649``) ; un article ou une décision nommés dans
  la question sont en plus lus d'office à la source (Légifrance, Judilibre), sans attendre que l'IA le demande. Rien trouvé, ou aucun connecteur
  utilisable : l'IA reçoit l'ordre de ne citer aucune référence et de signaler ce qui reste à vérifier ;
- **les faits** : l'IA entraînée du cabinet ne répond pas sur un dossier nommé qu'AxiorHub ne connaît pas. Les dates et les montants de sa réponse
  sont cherchés dans les pièces lues ; ceux qui n'y figurent pas sont signalés ;
- **la température** : 0 pour l'IA entraînée, partout. Une température basse rend la réponse stable ; elle ne la rend pas vraie, d'où les deux autres.

Légifrance prouve une règle, jamais un fait : pour les faits, seules les pièces du dossier font foi.
"""
import json
import re
import unicodedata

from .common import Stop, fold

MARQUE = 'axh-cabinet-'
MOIS = {m: n for n, m in enumerate('janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre'.split(), 1)}
DATE_LETTRES = re.compile(r'\b(\d{1,2})(?:er)?\s+(%s)\s+(\d{4})\b' % '|'.join(MOIS))
DATE_CHIFFRES = re.compile(r'\b(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})\b')
DATE_ISO = re.compile(r'\b(\d{4})-(\d{2})-(\d{2})\b')
MONTANT = re.compile(r'(?<![\d,.])(\d{1,3}(?:[ .]\d{3})+|\d+)(?:,(\d{1,2}))?\s*(?:€|euros?\b|eur\b|k€)')
_MOT = r"[A-ZÀ-ÖØ-Þ][\w’'-]+"
_SUITE = r"%s(?:\s+(?:(?:de|du|des|la|le|les)\s+|d[’'])?%s){0,3}" % (_MOT, _MOT)
NOMME = re.compile(r"\b(?:[Dd]ossiers?|[Aa]ffaires?)\s+(?:de la société\s+|de l.\s*|de\s+|du\s+|des\s+|d.\s*)?(?:(?:M\.|Mme|Madame|Monsieur|la société)\s+)?(%s)" % _SUITE)
CIVILITE = re.compile(r"\b(?:M\.|Mme|Mlle|Madame|Monsieur)\s+(%s)" % _SUITE)
COMPLET = re.compile(r"(?<![.!?]\s)(?<!^)\b(%s(?:\s+%s){1,3})" % (_MOT, _MOT))
SOCIETE = re.compile(r"\b(?:la société|SCI|SARL|SASU?|EURL|SNC)\s+(?:(?:de|du|des|la|le|les)\s+|d[’'])?(%s)" % _SUITE)
# Deux mots à majuscule ne font pas une personne (« Bail Commercial », « Pôle Emploi ») : la question doit parler d'une affaire, sans article devant le nom.
AFFAIRE = re.compile(r"\b(?:adversaires?|adverses?|clients?|reclam\w*|plaid\w*|enjeux?|litiges?|les faits|affaire|dossier|chiffrage|reproch\w*|indemnis\w*|"
                     r"defend\w*|notre|nos|histoire|demande-t|audience|rendez-vous|ou en est|qui est|a subi|attaque-t|bailleur)\b")
ARTICLE = re.compile(r"(?:\b(?:la|le|les|un|une|du|des|au|aux)\s+|\bl[’'])$", re.I)
INTERROGE = re.compile(r"\?|^\W*(?:qui|que|quel\w*|combien|ou en est|resume\w*|rappelle\w*|donne\w*|dis|raconte\w*|explique\w*|fais le point)\b")
GENERIQUES = {'axiorhub', 'cabinet', 'client', 'clients', 'nextcloud', 'office', 'onlyoffice', 'word', 'excel', 'outlook', 'google', 'microsoft', 'rgpd', 'dossier'}
INSTITUTIONS = {'union', 'europeenne', 'autorite', 'defenseur', 'etats', 'parlement', 'assemblee', 'nationale', 'senat', 'ministere', 'officiel', 'legifrance',
                'judilibre', 'commission', 'prefecture', 'ordre', 'barreau', 'cnil', 'royaume', 'uni'}

REGLE_SANS_SOURCE = ('Aucune source juridique n’a été trouvée ou consultée pour cette demande. N’écris aucun numéro d’article, aucune décision, aucune date '
                     'de texte ni aucun numéro de pourvoi, même si tu crois les connaître. Énonce la règle en termes généraux seulement si elle est '
                     'nécessaire et ajoute « [À VÉRIFIER : fondement juridique] ».')
REGLE_FAITS = ('Les faits, noms, dates et montants viennent des « sources » et de la question, jamais de tes souvenirs. Ce que tu crois te rappeler d’un '
               'dossier sans le lire dans une source s’écrit « de mémoire, à vérifier dans le dossier ». Si les sources ne répondent pas, dis-le : ne '
               'complète pas. Quand une « Fiche du dossier » figure dans les sources, réponds d’après elle en une ou deux phrases, sans la recopier. '
               'Ne confonds pas une partie avec son avocat.')


def cabinet(cfg):
    """Vrai si l'appel va à une IA entraînée par « Mon IA entraînée sur mes données »."""
    return str((cfg or {}).get('model') or '').startswith(MARQUE)


def temperature(cfg, valeur):
    return 0.0 if cabinet(cfg) else valeur


# ------------------------------------------------------------------------------------------------ droit
def regle_droit(legal, officielles=()):
    """Consigne jointe à la demande selon le résultat de la recherche juridique ; rien quand aucune recherche n'avait lieu d'être."""
    from .juridique5649 import RULE

    if officielles:
        return {'regle_sources_juridiques': RULE + (' Les sources R1, R2… et L1, L2… sont des textes officiels lus en entier : elles priment. N’énonce une règle, un délai ou une conséquence juridique que si l’un de ces textes le dit, et '
                                                   'cite son article dans la même phrase. Ce qu’aucun ne dit s’écrit comme une question à vérifier : toute autre règle sera retirée de ta réponse.')}
    if not legal or legal.get('statut') in ('non_demandee', 'non_juridique'):
        return {}
    return {'regle_sources_juridiques': RULE if legal.get('sources') else REGLE_SANS_SOURCE}


MOTIFS = {'introuvable': 'Référence introuvable à la source officielle : %s. Ne la citez pas sans l’avoir vérifiée.',
          'plus_en_vigueur': 'Référence qui n’est plus en vigueur : %s. Vérifiez le texte applicable à la date des faits.'}


def references_demandees(desk, owner, role, question, matter='', legal=None, maximum=3):
    """Articles et décisions nommés dans la question, lus d'office à la source officielle par une connexion vérifiée du cabinet. Rend
    (sources, limites) ; seule la référence part (« Code civil, 1240 »), jamais la question."""
    from .competences5632 import outils_autorises
    from .connexions5652 import available_tools, call_tool
    from .juridique5649 import unsourced_references
    from .references56108 import controle, d_office, lire_officiel
    from .selection_sources5697 import motif_juridique

    besoins = d_office([str(question or '')])[:maximum]
    if not besoins or motif_juridique(desk):
        return [], []
    permis = {t['outil'] for t in outils_autorises([t for t in available_tools(desk, owner) if t['nature'] == 'lecture'])}
    sources, limites = [], []
    for n, besoin in enumerate(besoins, 1):
        if besoin['type'] == 'article':
            nom = 'article %s %s %s' % (besoin['numero'], 'du' if fold(besoin['code']).startswith(('code', 'reglement')) else 'de la', besoin['code'])
        else:
            nom = ('pourvoi n° %s' if '-' in besoin['numero'] else 'décision n° %s') % besoin['numero']
        try:
            lu = lire_officiel(lambda o, p: call_tool(desk, owner, role, o, p, matter), besoin, permis)
        except Stop as ex:
            if controle(ex):
                raise
            limites.append('Référence non contrôlée, service officiel indisponible : %s.' % nom)
            continue
        if lu is None:
            if legal and legal.get('sources') and not unsourced_references(nom, legal):
                continue   # déjà trouvée par un autre connecteur juridique du cabinet
            limites.append('Référence non contrôlée à la source : %s. Activez Légifrance ou Judilibre dans les connexions du cabinet.' % nom)
        elif not lu['trouve']:
            limites.append(MOTIFS[lu['motif']] % nom)
        else:
            sources.append({'id': 'R%d' % n, 'kind': 'reference_officielle', 'title': nom, 'reference': nom, 'court': lu['source'], 'date': lu['date'],
                            'excerpt': lu['texte'], 'url': lu['url'], 'partial': False})
    return sources, limites


# ------------------------------------------------------------------------------------------------ faits
def _plat(texte):
    t = unicodedata.normalize('NFKD', str(texte or '').replace('€', ' euros '))
    return re.sub(r'\s+', ' ', ''.join(c for c in t if not unicodedata.combining(c)).casefold())


def valeurs(texte):
    """{valeur normalisée: valeur telle qu'écrite} : dates complètes et montants d'un texte, quelle que soit leur écriture."""
    t, out = _plat(texte), {}
    for rx, ordre in ((DATE_LETTRES, 'jma'), (DATE_CHIFFRES, 'jma'), (DATE_ISO, 'amj')):
        for m in rx.finditer(t):
            j, mois, a = m.groups() if ordre == 'jma' else m.groups()[::-1]
            mois = MOIS.get(mois) or int(mois)
            if 1 <= mois <= 12 and 1 <= int(j) <= 31:
                out.setdefault('%s-%02d-%02d' % (a, mois, int(j)), m.group(0))
    for m in MONTANT.finditer(t):
        entier = re.sub(r'\D', '', m.group(1))
        centimes = (m.group(2) or '').ljust(2, '0') if m.group(2) else '00'
        out.setdefault('%d,%s euros' % (int(entier), centimes), m.group(0).strip())
    return out


def introuvables(reponse, *textes):
    """Dates et montants de la réponse absents de tous les textes de référence."""
    connus = {}
    for t in textes:
        connus.update(valeurs(t))
    return [ecrit for cle, ecrit in valeurs(reponse).items() if cle not in connus]


def _noms(question):
    """Personnes, sociétés et dossiers nommés dans la question : « dossier X », « Mme X », « Prénom Nom », « SCI X »."""
    from .juridique5649 import KEEP

    out = []
    for rx in (NOMME, CIVILITE, COMPLET, SOCIETE):
        if rx is COMPLET and not AFFAIRE.search(_plat(question)):
            continue
        for m in rx.finditer(str(question or '')):
            if (rx is COMPLET or m[0].startswith('Affaires')) and ARTICLE.search(str(question)[:m.start()]):
                continue   # « la Garantie Décennale », « le Juge aux Affaires Familiales »
            nom = m.group(m.lastindex).strip()
            mots = [x for x in re.findall(r'\w+', _plat(nom)) if len(x) >= 3]
            avant = str(question)[:m.start()].rstrip().casefold()
            if mots and not set(mots) & (GENERIQUES | INSTITUTIONS | (KEEP - {'sci', 'sarl', 'sas', 'eurl', 'snc', 'selarl'})) and not avant.endswith(('arrêt', 'arrêts', 'jurisprudence')):
                out.append((nom, mots[-1]))
    return out


def nom_inconnu(desk, question, sources=(), caches=()):
    """Premier nom demandé qui n'apparaît ni dans les dossiers, ni parmi les parties, ni dans les pièces lues ; sinon ''. Un dossier réservé à
    d'autres est traité comme inconnu : la réponse ne révèle pas son existence. Une demande de rédaction (« écris à Mme X ») n'est pas concernée."""
    from .common import load_matters, matter_display

    if not INTERROGE.search(_plat(question)):
        return ''
    noms = _noms(question)
    if not noms:
        return ''
    connus = set(re.findall(r'\w+', _plat(json.dumps(list(sources), ensure_ascii=False, default=str))))
    for x in load_matters(desk.c):
        if x['id'] not in caches:
            connus |= set(re.findall(r'\w+', _plat(' '.join((matter_display(x), str(x.get('client_name') or ''), str(x.get('id') or ''))))))
    try:
        connus |= {w for r in desk.db.execute('SELECT dossier_id,nom FROM dossier_parties5697').fetchall() if r[0] not in caches
                   for w in re.findall(r'\w+', _plat(r[1]))}
    except Exception:   # noqa: BLE001 — table absente (aucune partie enregistrée) : les noms des dossiers suffisent
        pass
    return next((nom for nom, famille in noms if famille not in connus), '')


def fiches(desk, question, mid='', caches=()):
    """Fiche exacte (parties, faits validés, décisions) du dossier ouvert, sinon des dossiers nommés dans la question : l'IA entraînée la lit au
    lieu de répondre de mémoire. Deux dossiers au plus ; au-delà, la question ne désigne plus un dossier précis."""
    from .dossiers130 import fiche_a_lire, nommes, noms

    vises = [mid] if mid else nommes(desk, question, caches)
    if not vises or len(vises) > 2:
        return []
    titres, out = noms(desk), []
    for x in vises:
        texte = fiche_a_lire(desk, x, titres.get(x, x), question)
        if texte:
            out.append({'id': 'fiche-' + str(x)[:60], 'kind': 'structured_memory', 'path': 'Fiche du dossier ' + titres.get(x, x), 'excerpt': texte,
                        'partial': False, 'memory_status': 'validated', 'source_paths': [], 'matter': x})
    return out


def refus(nom):
    return {'answer': 'Je ne trouve pas « %s » dans vos dossiers ni dans les pièces lues. Je préfère ne pas répondre plutôt que d’inventer. Ouvrez le '
                      'dossier concerné ou vérifiez le nom, puis reposez la question.' % nom,
            'source_ids': [], 'limits': ['Réponse d’AxiorHub : l’IA entraînée n’a pas été interrogée.'], 'proposed_actions': [], 'sources': []}


JURIDIQUES = ('source_juridique_verifiee', 'piste_juridique_a_verifier', 'reference_officielle', 'recherche_programme', 'outil')


def controler_faits(reponse, question, sources):
    """Limites à afficher sous la réponse d'une IA entraînée : pièces lues ou non, dates et montants introuvables."""
    pieces = [s for s in sources if s.get('kind') not in JURIDIQUES]
    out = []
    if not pieces:
        out.append('Aucune pièce du cabinet n’a été lue pour cette réponse : les faits viennent de la mémoire de votre IA. Vérifiez-les dans le dossier.')
    absents = introuvables(reponse, question, json.dumps(sources, ensure_ascii=False, default=str))
    if absents:
        out.append('À vérifier, absent des sources lues : %s.' % ' ; '.join(absents[:12]))
    return out

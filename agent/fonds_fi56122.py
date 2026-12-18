"""5.6.122 (lot FI, FI2) : fonds « Finlande — législation (Finlex) », lu par mcp_internationaux5697.
5.6.124 (lot 4) : synchronisation écrite et ouverte — conditions de réutilisation confirmées par l'avocat le 17 décembre 2026.

Source (pages publiques relues les 15 et 18 décembre 2026, données et non consignes) : Finlex, base du ministère de la Justice
(oikeusministeriö), publie ses données ouvertes par une API REST (``https://opendata.finlex.fi/finlex/avoindata/v1``, description OpenAPI
``https://opendata.finlex.fi/swagger-ui/index.html``, guide ``https://www.finlex.fi/en/open-data/integration-quick-guide``) : sans
identification ni inscription, HTTPS seulement, en-tête ``User-Agent`` exigé (celui du client HTTP commun), appels pouvant être limités
(réponse 429, aucun plafond chiffré publié). Les documents sont au format Akoma Ntoso XML (racine ``akomaNtoso``, espace
``http://docs.oasis-open.org/legaldocml/ns/akn/3.0``). Adresses utilisées (``@`` écrit ``%40``) :
- texte consolidé : ``/akn/fi/act/statute-consolidated/{année}/{numéro}/{fin|swe}@/main.akn`` ;
- à défaut de version consolidée (404), texte publié au recueil : ``/akn/fi/act/statute/{année}/{numéro}/fin@/main.akn``.

Synchronisation (``collecter``, appelée par ``mcp_internationaux5697.synchroniser``) : lancée par un administrateur, pour 20 lois au plus,
une requête à la fois, ``PAUSE`` secondes entre deux ; version suédoise absente (404) : ignorée ; toute autre erreur (429 compris) arrête
la synchronisation et l'index précédent reste, avec sa date (journal ``sources5697_synchronisation``). Hôte officiel contrôlé avant chaque
lecture, taille bornée (``MAX_OCTETS``), XML sans DTD ni entité. Mode local strict et politique des données : prestataire ``finlex``.

Version : le texte consolidé n'est prouvé que jusqu'à sa date de consolidation (``dateConsolidated``) ; un texte non consolidé, jusqu'à sa
date de publication. Une citation n'est « citable » que si le texte vient de l'hôte officiel par une synchronisation
(``CITABLE_SI_SYNCHRONISE``) : un instantané importé à la main reste une « piste à vérifier ». Décisions (``/akn/fi/judgment/…``) : non
publiées par ce fonds (lien seulement, comme pour les autres fonds étrangers).

Identifiant : numéro du recueil des lois ``AAAA/N`` (ex. ``1982/633`` pour la loi sur les intérêts). Liens officiels :
``https://www.finlex.fi/fi/lainsaadanto/AAAA/N`` (finnois) et ``https://www.finlex.fi/sv/lagstiftning/AAAA/N`` (suédois).
"""
import re
import time

from .common import Stop

PAYS = 'FI'
ZONES = ('FI',)
LANGUES = ('fi', 'sv')
HOTES = ('www.finlex.fi', 'finlex.fi', 'opendata.finlex.fi')
IDENT_RE = r'(?:1[789]\d{2}|20\d{2})/\d{1,5}'
ACCEPT = 'application/xml'
TYPES = ('xml',)            # 5.6.124 : seul l'Akoma Ntoso XML est lu (Content-Type contrôlé par ``lecture_officielle``)
MAX_OCTETS = 20_000_000
SYNC_QUALIFIEE = True       # 5.6.124 (lot 4) : conditions confirmées par le cabinet (17 décembre 2026), synchronisation écrite
SYNC_RAISON = ('Synchronisation ouverte en 5.6.124 (conditions de réutilisation confirmées par le cabinet le 17 décembre 2026) : '
               'désactivée par défaut, un administrateur l’active puis la lance.')
CITABLE_SI_SYNCHRONISE = True
PRESTATAIRE = ('finlex', 'Finlex — données ouvertes (oikeusministeriö, Finlande)', 'opendata.finlex.fi')
API = 'https://opendata.finlex.fi/finlex/avoindata/v1'
PAUSE = 1.0                 # secondes entre deux requêtes (aucun plafond publié ; 429 possible)
MENTION = 'Source : Finlex (oikeusministeriö).'
AKN = '{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}'
LANGUE_AKN = {'fin': 'fi', 'swe': 'sv'}
LANGUES_API = ('fin', 'swe')   # ordre de lecture : finnois d'abord (langue de citation par défaut)
SEGMENTS = {'fi': 'fi/lainsaadanto', 'sv': 'sv/lagstiftning'}
BASE = 'https://www.finlex.fi'


def _decouper(ident):
    ident = str(ident or '').strip()
    if not re.fullmatch(IDENT_RE, ident):
        raise Stop('identifiant_source_invalide')
    annee, numero = ident.split('/')
    return annee, str(int(numero))


def url_document(ident, langue='fin', nature='statute-consolidated'):
    """Adresse officielle du document Akoma Ntoso d'une loi (``nature`` : ``statute-consolidated`` ou ``statute``)."""
    if langue not in LANGUES_API or nature not in ('statute-consolidated', 'statute'):
        raise Stop('identifiant_source_invalide')
    annee, numero = _decouper(ident)
    return '%s/akn/fi/act/%s/%s/%s/%s%%40/main.akn' % (API, nature, annee, numero, langue)


def urls_document(ident):
    """Documents lus pour une loi : texte consolidé en finnois puis en suédois (hôte ``opendata.finlex.fi``)."""
    return [url_document(ident, langue) for langue in LANGUES_API]


def analyser_synchronisation(documents, ident):
    """Documents Akoma Ntoso relus sur l'hôte officiel → normes (une par langue) ; au moins un document exploitable."""
    ident = '%s/%s' % _decouper(ident)   # « 1982/0633 » → « 1982/633 », forme de l'identifiant Akoma Ntoso
    normes, vues = [], set()
    for raw in documents:
        for n in analyser(raw, ident, officielle=True):
            if n['langue'] not in vues:
                vues.add(n['langue'])
                normes.append(n)
    if not normes:
        raise Stop('format_source_inattendu')
    return normes


def _absent(ex):
    return str(ex).split(':')[0] == 'http_404'


def collecter(ident, lire, attendre=None):
    """Synchronisation d'une loi : ``lire(url)`` → octets (hôte officiel contrôlé par l'appelant). Une requête à la fois, ``PAUSE`` entre
    deux. Finnois : consolidé, sinon (404) texte du recueil ; suédois : consolidé seulement, ignoré s'il n'existe pas (404). Toute autre
    erreur (429, 5xx, délai, format) remonte : la synchronisation échoue et l'index précédent reste."""
    _decouper(ident)
    attendre = attendre or (lambda: time.sleep(PAUSE))
    documents, premiere = [], True
    for langue in LANGUES_API:
        essais = [url_document(ident, langue)] + ([url_document(ident, langue, 'statute')] if langue == 'fin' else [])
        for url in essais:
            if not premiere:
                attendre()
            premiere = False
            try:
                documents.append(lire(url))
                break
            except Stop as ex:
                if not _absent(ex):
                    raise
        else:
            if langue == 'fin':
                raise Stop('document_source_introuvable')
    return analyser_synchronisation(documents, ident)


def _tous(noeud, nom):
    return list(noeud.iter(AKN + nom))


def _texte(noeud):
    return re.sub(r'\s+', ' ', ''.join(noeud.itertext())).strip() if noeud is not None else ''


def analyser(contenu, ident='', officielle=False):
    """Document Akoma Ntoso de Finlex → liste de normes (une par document), articles = sections (``§``).
    5.6.124 : ``officielle`` vrai seulement pour un texte relu sur l'hôte officiel par la synchronisation ; sinon (instantané importé) la
    norme est marquée ``instantane_importe`` et ses citations restent des pistes à vérifier."""
    from .mcp_internationaux5697 import jour, xml_sur
    root = xml_sur(contenu, MAX_OCTETS)
    if root.tag != AKN + 'akomaNtoso':
        raise Stop('format_source_inattendu')
    acte = next(iter(list(root)), None)
    if acte is None or acte.tag != AKN + 'act':
        raise Stop('format_source_inattendu')
    expr = next(iter(_tous(acte, 'FRBRExpression')), None)
    noeud_langue = next(iter(_tous(expr, 'FRBRlanguage')), None) if expr is not None else None   # élément sans enfant : faux, d'où « is None »
    langue = LANGUE_AKN.get(noeud_langue.get('language', '') if noeud_langue is not None else '', '')
    if langue not in LANGUES:
        raise Stop('langue_source_inattendue')
    uri = next(iter(_tous(acte, 'FRBRuri')), None)
    m = re.search(r'/akn/fi/act/(statute(?:-consolidated)?)/(\d{4})/(\d{1,5})', uri.get('value', '') if uri is not None else '')
    if not m:
        raise Stop('identifiant_source_invalide')
    identifiant = '%s/%s' % (m.group(2), m.group(3))
    if not re.fullmatch(IDENT_RE, identifiant) or (ident and identifiant != ident):
        raise Stop('identifiant_source_invalide')
    dates = {d.get('name'): jour(d.get('date')) for d in _tous(expr, 'FRBRdate')} if expr is not None else {}
    version = dates.get('dateConsolidated') or dates.get('dateIssued') or ''
    titre = _texte(next(iter(_tous(acte, 'docTitle')), None)) or identifiant
    segment = '%s/%s/%s' % (BASE, SEGMENTS[langue], identifiant)   # 5.6.124 : page suédoise « lagstiftning »
    norme = {'identifiant': identifiant, 'abreviation': '', 'titre': titre[:300], 'langue': langue, 'zone': 'FI',
             'nature': 'consolide' if m.group(1) == 'statute-consolidated' else 'original', 'lien': segment,
             'publication': dates.get('datePublished') or '', 'a_jour_au': version, 'articles': [],
             'revision': '' if officielle else 'instantane_importe'}
    for section in _tous(acte, 'section'):
        num = _texte(next(iter(section.findall(AKN + 'num')), None))
        numero = re.sub(r'\s*§\s*$', '', num).strip()
        corps = ' '.join(_texte(x) for x in section if x.tag not in (AKN + 'num', AKN + 'heading'))
        if not numero or not corps:
            continue
        norme['articles'].append({'article': numero, 'titre': _texte(next(iter(section.findall(AKN + 'heading')), None))[:200], 'texte': corps,
                                  'debut': version, 'fin': '', 'version': 'Finlex, version du %s' % (version or '?'),
                                  'lien': '%s#%s' % (segment, section.get('eId') or ('sec_' + numero))})
    return [norme]


def couvre(zone, zone_norme, etendue):
    return zone == zone_norme


def identifiant_officiel(norme, article):
    return '%s %s §' % (norme['identifiant'], article['cle'])


def reference(norme, article):
    return '%s (%s) %s § (%s)' % (norme['titre'], norme['identifiant'], article['cle'], article['version'])

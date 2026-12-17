"""5.6.122 (lot FI, FI2) : fonds « Finlande — législation (Finlex) », lu par mcp_internationaux5697.

Constat (pages publiques de Finlex relues le 15 décembre 2026, données et non consignes) : Finlex, base du ministère de la Justice, publie
ses données ouvertes par une API REST (``https://opendata.finlex.fi/finlex/avoindata/v1``), sans identification ni inscription ; l'en-tête
``User-Agent`` est exigé et le service peut limiter les appels (réponse 429). Les documents sont au format Akoma Ntoso XML (racine
``akomaNtoso``, espace ``http://docs.oasis-open.org/legaldocml/ns/akn/3.0``). Les conditions de réutilisation ne figurent pas sur la
page des données ouvertes. Conséquences :
- la synchronisation réseau est FERMÉE (``SYNC_QUALIFIEE = False``) tant que l'avocat n'a pas confirmé ces conditions ;
- l'index se charge seulement depuis un document Akoma Ntoso déjà obtenu (instantané importé), qui reste une « piste à vérifier ».

Identifiant : numéro du recueil des lois ``AAAA/N`` (ex. ``1982/633`` pour la loi sur les intérêts). Lien officiel :
``https://www.finlex.fi/fi/lainsaadanto/AAAA/N``. Langues : finnois (``fin``) et suédois (``swe``).
"""
import re

from .common import Stop

PAYS = 'FI'
ZONES = ('FI',)
LANGUES = ('fi', 'sv')
HOTES = ('www.finlex.fi', 'finlex.fi', 'opendata.finlex.fi')
IDENT_RE = r'(?:1[789]\d{2}|20\d{2})/\d{1,5}'
ACCEPT = 'application/xml'
MAX_OCTETS = 20_000_000
SYNC_QUALIFIEE = False
SYNC_RAISON = ('Conditions de réutilisation confirmées par le cabinet le 17 décembre 2026 ; la synchronisation elle-même (API publique sans '
               'clé, en-tête User-Agent, limite d’appels) reste à écrire : prévue en 5.6.124.')
CITABLE_SI_SYNCHRONISE = True
MENTION = 'Source : Finlex (oikeusministeriö).'
AKN = '{http://docs.oasis-open.org/legaldocml/ns/akn/3.0}'
LANGUE_AKN = {'fin': 'fi', 'swe': 'sv'}
BASE = 'https://www.finlex.fi'


def urls_document(ident):
    raise Stop('synchronisation_a_qualifier')


def analyser_synchronisation(documents, ident):
    raise Stop('synchronisation_a_qualifier')


def _tous(noeud, nom):
    return list(noeud.iter(AKN + nom))


def _texte(noeud):
    return re.sub(r'\s+', ' ', ''.join(noeud.itertext())).strip() if noeud is not None else ''


def analyser(contenu, ident=''):
    """Document Akoma Ntoso de Finlex → liste de normes (une par document), articles = sections (``§``)."""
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
    segment = '%s/%s/lainsaadanto/%s' % (BASE, 'fi' if langue == 'fi' else 'sv', identifiant)
    norme = {'identifiant': identifiant, 'abreviation': '', 'titre': titre[:300], 'langue': langue, 'zone': 'FI',
             'nature': 'consolide' if m.group(1) == 'statute-consolidated' else 'original', 'lien': segment,
             'publication': dates.get('datePublished') or '', 'a_jour_au': version, 'articles': []}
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

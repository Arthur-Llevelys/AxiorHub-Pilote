"""5.6.119 (lot C, C7) : fonds « Droit fédéral autrichien » (RIS, Bundesrecht konsolidiert), lu par mcp_internationaux5697.

Source et conditions (relues le 2026-12-07, données et non consignes) : données ouvertes du Rechtsinformationssystem des Bundes (RIS,
Bundeskanzleramt), licence Creative Commons Attribution 4.0 International (« Die Nutzung der RIS Daten via OGD erfolgt gemäß der
Namensnennung 4.0 International ») ; accès automatisé borné par le service : au plus une requête toutes les deux secondes, aucune
connexion parallèle, signalement préalable d'un téléchargement massif. La synchronisation d'AxiorHub est donc lancée par un administrateur,
pour une liste bornée de lois (20 au plus, 120 dispositions au plus par loi), une requête à la fois, deux secondes entre deux requêtes.

Format (API OGD v2.6, ``Bundesrecht`` ; ``Applikation=BrKons``) : la liste des documents d'une loi (``Gesetzesnummer``) donne, par
disposition (``ArtikelParagraphAnlage``), le numéro de document (``NOR…``), les dates d'entrée en vigueur et de sortie de vigueur, l'adresse
ELI et les adresses du document (XML, HTML, PDF) sur ``ogd.ris.bka.gv.at``. Le document XML (racine ``risdok``, espace
``http://www.bka.gv.at``, sans DTD) porte le texte dans les ``absatz`` dont ``ct="text"``.

Version : chaque disposition porte sa période de vigueur ; l'index n'est prouvé que jusqu'à la date de sa lecture (``a_jour_au``). Une
citation n'est « citable » que si le texte vient de l'hôte officiel par une synchronisation (``CITABLE_SI_SYNCHRONISE``) : un instantané
importé à la main reste une « piste à vérifier ».

Identifiants : ``Gesetzesnummer`` (8 chiffres), ou ``Gesetzesnummer-paragraphe`` (ex. ``10001622-1295``) pour ne lire qu'une disposition.
"""
import json
import re
import time
from urllib.parse import urlencode

from .common import Stop

PAYS = 'AT'
ZONES = ('AT-BUND',)
LANGUES = ('de',)
HOTES = ('ogd.ris.bka.gv.at', 'www.ris.bka.gv.at', 'ris.bka.gv.at', 'data.bka.gv.at')
IDENT_RE = r'\d{8}(?:-\d{1,4}[a-z]?)?'
ACCEPT = 'application/json, application/xml'
TYPES = ('json', 'xml')
MAX_OCTETS = 8_000_000
SYNC_QUALIFIEE = True
CITABLE_SI_SYNCHRONISE = True
PRESTATAIRE = ('ris_autriche', 'RIS — Rechtsinformationssystem des Bundes (Autriche)', 'data.bka.gv.at')
API = 'https://data.bka.gv.at/ris/api/v2.6/Bundesrecht'
SITE = 'https://www.ris.bka.gv.at'
PAUSE = 2.0                 # secondes entre deux requêtes (conditions du RIS)
MAX_PAGES = 10              # pages de 100 documents lues au plus par loi
MAX_DISPOSITIONS = 120      # documents XML lus au plus par loi et par synchronisation
LICENCE = 'CC BY 4.0'
MENTION = 'Source : RIS — Rechtsinformationssystem des Bundes (Bundeskanzleramt), licence CC BY 4.0.'


def urls_document(ident):
    loi, _ = _decouper(ident)
    return [_url_liste(loi, 1)]


def _decouper(ident):
    ident = str(ident or '').strip()
    if not re.fullmatch(IDENT_RE, ident):
        raise Stop('identifiant_source_invalide')
    loi, _, para = ident.partition('-')
    return loi, para.lower()


def _url_liste(loi, page):
    return API + '?' + urlencode({'Applikation': 'BrKons', 'Gesetzesnummer': loi, 'DokumenteProSeite': 'OneHundred', 'Seitennummer': page})


def _documents(liste):
    """Références de documents d'une page de liste (forme de l'API OGD v2.6) ; forme inattendue = refus."""
    if not isinstance(liste, dict) or not isinstance(liste.get('OgdSearchResult'), dict):
        raise Stop('format_source_inattendu')
    res = liste['OgdSearchResult']
    docs = (res.get('OgdDocumentResults') or {}).get('OgdDocumentReference')
    if docs is None:
        return [], 0
    if isinstance(docs, dict):
        docs = [docs]
    if not isinstance(docs, list):
        raise Stop('format_source_inattendu')
    try:
        total = int(((res.get('OgdDocumentResults') or {}).get('Hits') or {}).get('#text') or len(docs))
    except (TypeError, ValueError, AttributeError):
        total = len(docs)
    return [d for d in docs if isinstance(d, dict)], total


def _meta(doc):
    data = doc.get('Data') if isinstance(doc.get('Data'), dict) else {}
    meta = data.get('Metadaten') if isinstance(data.get('Metadaten'), dict) else {}
    tech = meta.get('Technisch') if isinstance(meta.get('Technisch'), dict) else {}
    allg = meta.get('Allgemein') if isinstance(meta.get('Allgemein'), dict) else {}
    bund = meta.get('Bundesrecht') if isinstance(meta.get('Bundesrecht'), dict) else {}
    brkons = bund.get('BrKons') if isinstance(bund.get('BrKons'), dict) else {}
    ref = ((data.get('Dokumentliste') or {}).get('ContentReference') or {}) if isinstance(data.get('Dokumentliste'), dict) else {}
    if isinstance(ref, list):
        ref = next((r for r in ref if isinstance(r, dict) and r.get('ContentType') == 'MainDocument'), {})
    urls = ((ref.get('Urls') or {}).get('ContentUrl') or []) if isinstance(ref, dict) else []
    if isinstance(urls, dict):
        urls = [urls]
    par_type = {str(u.get('DataType') or '').lower(): str(u.get('Url') or '') for u in urls if isinstance(u, dict)}
    return {'nor': str(tech.get('ID') or ''), 'kurztitel': str(bund.get('Kurztitel') or ''), 'abkuerzung': str(brkons.get('Abkuerzung') or bund.get('Abkuerzung') or ''),
            'loi': str(brkons.get('Gesetzesnummer') or ''), 'disposition': str(brkons.get('ArtikelParagraphAnlage') or ''),
            'debut': str(brkons.get('Inkrafttretensdatum') or '')[:10], 'fin': str(brkons.get('Ausserkrafttretensdatum') or '')[:10],
            'geaendert': str(allg.get('Geaendert') or '')[:10], 'eli': str(allg.get('DokumentUrl') or ''),
            'gesamt': str(brkons.get('GesamteRechtsvorschriftUrl') or ''), 'xml': par_type.get('xml', ''), 'html': par_type.get('html', '')}


def texte_xml(raw):
    """Texte d'une disposition (``absatz`` dont ``ct="text"``), sans en-têtes ni pieds de page ; XML sans DTD ni entité."""
    from .mcp_internationaux5697 import local, texte, xml_sur
    root = xml_sur(raw)
    if local(root.tag) != 'risdok':
        raise Stop('format_source_inattendu')
    lignes = [texte(n) for n in root.iter() if local(n.tag) == 'absatz' and n.get('ct') == 'text']
    return '\n'.join(x for x in lignes if x)


def _cle(disposition):
    from .mcp_internationaux5697 import cle_article
    return cle_article(disposition)


def _normes(entrees, origine_officielle, a_jour_au):
    """``entrees`` : [(métadonnées, texte)] d'une même loi → une norme au format de ``mcp_internationaux5697.construire``."""
    from .mcp_internationaux5697 import hote_officiel, jour
    if not entrees:
        return []
    m0 = entrees[0][0]
    loi = m0['loi']
    titre = m0['kurztitel'] or ('Gesetzesnummer %s' % loi)
    lien_loi = m0['gesamt'] if hote_officiel(m0['gesamt'], HOTES) else '%s/GeltendeFassung.wxe?%s' % (SITE, urlencode({'Abfrage': 'Bundesnormen', 'Gesetzesnummer': loi}))
    tete = {'identifiant': loi, 'abreviation': m0['abkuerzung'], 'titre': titre, 'langue': 'de', 'zone': 'AT-BUND', 'nature': 'consolide',
            'lien': lien_loi, 'publication': '', 'a_jour_au': a_jour_au, 'revision': '' if origine_officielle else 'instantane_importe', 'articles': []}
    for m, corps in entrees:
        if not corps or not m['disposition'] or m['loi'] != loi:
            continue
        lien = next((u for u in (m['eli'], m['html']) if hote_officiel(u, HOTES)), '')
        if not lien:
            continue
        tete['articles'].append({'article': m['disposition'], 'titre': '', 'texte': corps, 'debut': jour(m['debut']), 'fin': jour(m['fin']),
                                 'version': 'RIS, Bundesrecht konsolidiert, document %s%s' % (m['nor'], (', modifié le %s' % m['geaendert']) if m['geaendert'] else ''),
                                 'lien': lien})
    return [tete] if tete['articles'] else []


def collecter(ident, lire, attendre=None):
    """Synchronisation d'une loi (ou d'une disposition) : pages de la liste puis documents XML, une requête à la fois, ``PAUSE`` entre deux.
    ``lire(url)`` → octets (hôte officiel contrôlé par l'appelant). Plus de ``MAX_DISPOSITIONS`` dispositions : les premières seulement."""
    from datetime import date
    loi, para = _decouper(ident)
    attendre = attendre or (lambda: time.sleep(PAUSE))
    metas, page, total = [], 1, None
    while page <= MAX_PAGES:
        if page > 1:
            attendre()
        try:
            liste = json.loads(lire(_url_liste(loi, page)))
        except ValueError:
            raise Stop('format_source_inattendu') from None
        docs, total = _documents(liste)
        metas += [m for m in (_meta(d) for d in docs) if m['loi'] == loi and m['xml']]
        if not docs or page * 100 >= total:
            break
        page += 1
    if para:
        metas = [m for m in metas if _cle(m['disposition']) == para]
    entrees = []
    for m in metas[:MAX_DISPOSITIONS]:
        attendre()
        entrees.append((m, texte_xml(lire(m['xml']))))
    return _normes(entrees, True, date.today().isoformat())


def analyser(contenu, ident):
    """Instantané importé (aucun réseau) : archive ZIP contenant une ou plusieurs pages de liste (``*.json``, forme de l'API) et les
    documents ``NOR….xml``. Il reste une « piste à vérifier » tant qu'une synchronisation n'a pas relu le texte sur l'hôte officiel."""
    from .mcp_internationaux5697 import zip_sur
    loi, para = _decouper(ident)
    if bytes(contenu[:2]) != b'PK':
        raise Stop('format_source_inattendu')
    jsons = zip_sur(contenu, max_fichiers=2000, suffixe='.json')
    xmls = {name.rsplit('/', 1)[-1][:-4].upper(): data for name, data in zip_sur(contenu, max_fichiers=2000, suffixe='.xml')}
    metas = []
    for _, raw in jsons:
        try:
            docs, _ = _documents(json.loads(raw))
        except ValueError:
            raise Stop('format_source_inattendu') from None
        metas += [m for m in (_meta(d) for d in docs) if m['loi'] == loi]
    if para:
        metas = [m for m in metas if _cle(m['disposition']) == para]
    entrees = [(m, texte_xml(xmls[m['nor'].upper()])) for m in metas if m['nor'].upper() in xmls]
    a_jour = max((m['geaendert'] for m, _ in entrees if m['geaendert']), default='')
    return _normes(entrees, False, a_jour)


def analyser_synchronisation(documents, ident):
    raise Stop('synchronisation_par_collecte')     # la synchronisation passe par ``collecter`` (liste puis documents)


def couvre(zone, zone_norme, etendue):
    return zone == zone_norme


def identifiant_officiel(norme, article):
    return '§ %s %s' % (article['cle'], norme['abreviation'] or norme['titre'])


def reference(norme, article):
    return '§ %s %s (RIS, Bundesrecht konsolidiert, Gesetzesnummer %s)' % (article['cle'], norme['abreviation'] or norme['titre'], norme['identifiant'])

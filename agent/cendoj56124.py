"""5.6.124 (lot 4) : CENDOJ (Centro de Documentación Judicial du Conseil général du pouvoir judiciaire, Espagne) — recherche de
jurisprudence espagnole.

Conditions : réutilisation confirmée par l'avocat le 17 décembre 2026 ; pages officielles admises depuis la 5.6.123
(``legal_research.OFFICIAL_HOSTS``). Aucune API publique n'est documentée (pages relues le 18 décembre 2026, données et non consignes :
e-Justice, « Jurisprudence nationale — Espagne », et pages du CGPJ) : l'adaptateur passe donc par le moteur de recherche public du site
officiel (``https://www.poderjudicial.es/search/``), avec :
- une requête PSEUDONYMISÉE (``selection_sources5697.requete_sortante`` → ``requete_pseudo56124``) : noms, montants, IBAN, numéros et dates
  précises masqués, jamais bloquée ; les marqueurs eux-mêmes sont retirés de ce qui part (un moteur plein texte chercherait le mot
  « PERSONNE ») et la mention de ce qui a été masqué est rendue ;
- le mode local strict et la politique des données relus avant l'appel (prestataire ``cendoj``, inscrit au registre, non admis d'office) ;
- le client HTTP commun (``common.HTTP`` : User-Agent du produit, sans redirection, contrôle de sortie, taille bornée), sur l'hôte officiel
  seulement, une requête à la fois et ``PAUSE`` secondes au moins entre deux (politesse : aucun plafond publié) ;
- une lecture STRICTE de la page de résultats : un résultat n'est gardé que s'il porte un Roj ou un ECLI de forme valide ; un lien n'est
  gardé que s'il mène à l'hôte officiel ; une page qui n'a ni résultat reconnaissable ni message « aucun résultat » est refusée
  (``format_source_inattendu``), jamais lue comme « aucune décision ».

Sortie : des PISTES (juridiction, date, Roj, ECLI, titre, lien officiel), au format de ``legal_research._clean_leads`` ; aucune n'est
citable sans relecture de la décision officielle (``legal_research.verify_official_decision``). Erreurs rendues, jamais levées par
``rechercher`` (``statut`` ``erreur`` et code).

Point non vérifiable dans les essais : la forme exacte du formulaire (``CHAMPS``) et de la page de résultats du moteur, qui n'est pas
documentée ; les essais utilisent des pages fictives. À contrôler sur le service réel avant la mise en production.
"""
import re
import threading
import time
from html.parser import HTMLParser
from urllib.parse import urlencode, urljoin, urlsplit

from .common import Stop, fold

PROVIDER = 'cendoj'
PAYS = 'ES'
HOTES = ('www.poderjudicial.es', 'poderjudicial.es')
BASE = 'https://www.poderjudicial.es/search/'
URL_RECHERCHE = BASE + 'search.action'
BASES = {'AN': 'Tous les organes juridictionnels publiés', 'TS': 'Tribunal Supremo'}
PRESTATAIRE = ('cendoj', 'CENDOJ — Centro de Documentación Judicial (CGPJ, Espagne)', 'www.poderjudicial.es')
REGLAGE = 'cendoj56124:reglage'
MAX_OCTETS = 3_000_000
MAX_RESULTATS = 10          # une page de résultats, une seule requête par recherche
PAUSE = 3.0                 # secondes au moins entre deux requêtes vers le CENDOJ
MAX_REQUETE = 400
TYPES = ('html',)
MENTION = 'Source : CENDOJ — Consejo General del Poder Judicial (pages officielles de recherche).'
ROJ_RE = re.compile(r'\b([AS][A-Z]{1,5}(?: [A-Z]{1,3})? \d{1,6}/(?:19|20)\d{2})\b')
ECLI_RE = re.compile(r'\b(ECLI:ES:[A-Z]{2,8}:(?:19|20)\d{2}:[0-9A-Z]{1,10})\b')
DATE_RE = re.compile(r'\b([0-3]\d)/([01]\d)/((?:19|20)\d{2})\b|\b((?:19|20)\d{2})-([01]\d)-([0-3]\d)\b')
MARQUEUR = re.compile(r'\[[A-Z_]+\]')
AUCUN = ('no se han encontrado', 'no hay resultados', 'sin resultados', 'ningun resultado', '0 resultados')
VIDES = frozenset(('br', 'img', 'input', 'meta', 'link', 'hr', 'wbr', 'col', 'area', 'base', 'source'))
ETIQUETTES = {'organo': 'court', 'tipo organo': 'court', 'sede': 'sede', 'seccion': 'section', 'fecha': 'date', 'tipo resolucion': 'type',
              'n recurso': 'recurso', 'no recurso': 'recurso', 'n resolucion': 'resolution', 'no resolucion': 'resolution', 'procedimiento': 'procedure', 'roj': 'roj', 'ecli': 'ecli'}

_VERROU = threading.Lock()
_DERNIER = [0.0]


# ------------------------------------------------------------------------------------------------ réglage du cabinet
def reglage(desk):
    v = desk.settings(REGLAGE, None)
    v = v if isinstance(v, dict) else {}
    return {'actif': v.get('actif') is True, 'base': v.get('base') if v.get('base') in BASES else 'AN'}


def actif(desk):
    """5.6.124 : DÉSACTIVÉ par défaut tant que l'adaptateur n'a pas été éprouvé sur le site réel (pages de recherche non documentées,
    lecture automatique refusée lors de l'écriture) ; un administrateur l'active après un essai manuel."""
    return reglage(desk)['actif']


def regler(desk, valeur, owner=''):
    v = dict(desk.settings(REGLAGE, None) or {})
    v['actif'] = bool(valeur)
    desk.setting(REGLAGE, v)
    desk.audit('cendoj56124_reglage', {'actif': bool(valeur), 'par': owner})
    return reglage(desk)


# ------------------------------------------------------------------------------------------------ requête
def requete_envoyee(desk, requete):
    """``(texte envoyé, masques)`` : requête pseudonymisée par le module commun, marqueurs retirés, longueur bornée."""
    from .selection_sources5697 import requete_sortante
    pseudo, masques = requete_sortante(desk, requete)
    texte = ' '.join(re.sub(r'[\[\]]', ' ', MARQUEUR.sub(' ', pseudo)).split())[:MAX_REQUETE].strip()   # marqueurs et crochets restants retirés
    return texte, masques


def corps_recherche(texte, base='AN', debut=1):
    """Formulaire du moteur public (``application/x-www-form-urlencoded``) ; forme relevée sur le site, non documentée par l'éditeur."""
    if base not in BASES:
        raise Stop('base_cendoj_invalide')
    return urlencode({'action': 'query', 'sort': 'IN_FECHARESOLUCION:decreasing', 'recordsPerPage': str(MAX_RESULTATS),
                      'databasematch': base, 'start': str(max(1, int(debut))), 'TEXT': texte}).encode('ascii')


def _patienter():
    attente = PAUSE - (time.monotonic() - _DERNIER[0])
    if attente > 0:
        time.sleep(attente)


def lecture_officielle():
    """Lecture réelle : hôte officiel seulement, POST du formulaire, sans redirection (classe HTTP commune), taille et type bornés."""
    from .common import HTTP
    from .mcp_internationaux5697 import hote_officiel

    def lire(url, corps, max_octets):
        if not hote_officiel(url, HOTES):
            raise Stop('source_non_officielle')
        p = urlsplit(url)
        client = HTTP('%s://%s' % (p.scheme, p.netloc), timeout=45)
        raw = client.request('POST', url, data=corps, limit=max_octets,
                             headers={'Accept': 'text/html', 'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8'})
        kind = ' '.join(str(v) for k, v in (client.last_headers or {}).items() if str(k).lower() == 'content-type').lower()
        if kind and not any(x in kind for x in TYPES):
            raise Stop('type_document_source_refuse')
        return raw
    return lire


# ------------------------------------------------------------------------------------------------ lecture stricte des résultats
class _Page(HTMLParser):
    """Blocs de résultat (élément dont la classe contient ``searchresult``) : liens, lignes de métadonnées, résumé, texte."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocs, self.texte = [], []
        self._bloc, self._prof, self._li, self._resume, self._lien = None, 0, None, 0, None

    def handle_starttag(self, tag, attrs):
        a = {k: (v or '') for k, v in attrs}
        classes = a.get('class', '').lower().split()
        if self._bloc is None:
            if any('searchresult' in c for c in classes) and tag not in VIDES:
                self._bloc = {'liens': [], 'lignes': [], 'resume': [], 'texte': [], 'attributs': []}
                self._prof = 1
                self.blocs.append(self._bloc)
            return
        if tag not in VIDES:
            self._prof += 1
        for cle in ('data-roj', 'data-ecli'):
            if a.get(cle):
                self._bloc['attributs'].append(a[cle])
        if tag == 'a':
            self._lien = {'href': a.get('href', ''), 'data': a.get('data-link') or a.get('data-href') or '', 'texte': []}
            self._bloc['liens'].append(self._lien)
        elif tag == 'li':
            self._li = []
            self._bloc['lignes'].append(self._li)
        if any(c in ('summary', 'resumen', 'sumario') for c in classes) and not self._resume:
            self._resume = self._prof

    def handle_endtag(self, tag):
        if self._bloc is None or tag in VIDES:
            return
        if tag == 'a':
            self._lien = None
        elif tag == 'li':
            self._li = None
        if self._resume and self._prof <= self._resume:
            self._resume = 0
        self._prof -= 1
        if self._prof <= 0:
            self._bloc, self._li, self._lien, self._resume = None, None, None, 0

    def handle_data(self, data):
        self.texte.append(data)
        if self._bloc is None or not data.strip():
            return
        self._bloc['texte'].append(data)
        if self._lien is not None:
            self._lien['texte'].append(data)
        if self._li is not None:
            self._li.append(data)
        if self._resume:
            self._bloc['resume'].append(data)


def _net(parties):
    return ' '.join(' '.join(parties).split())


def _date(valeur):
    m = DATE_RE.search(valeur or '')
    if not m:
        return ''
    j, mo, a = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(6), m.group(5), m.group(4))
    try:
        from datetime import date
        return date(int(a), int(mo), int(j)).isoformat()
    except ValueError:
        return ''


def _lien_officiel(lien):
    from .mcp_internationaux5697 import hote_officiel
    for brut in (lien['data'], lien['href']):
        brut = str(brut or '').strip()
        if not brut or brut.startswith('#') or brut.lower().startswith(('javascript:', 'data:', 'mailto:')):
            continue
        url = urljoin(BASE, brut).split('#', 1)[0]
        if len(url) <= 2000 and hote_officiel(url, HOTES) and re.search(r'open[A-Z]?Document', url):
            return url
    return ''


def _resultat(bloc):
    meta = {}
    for ligne in bloc['lignes']:
        m = re.match(r'\s*([^:]{2,40}?)\s*:\s*(.+)$', _net(ligne))
        if m:
            cle = ETIQUETTES.get(re.sub(r'[^a-z ]', '', fold(m.group(1))).strip())
            if cle and cle not in meta:
                meta[cle] = m.group(2).strip()
    tout = _net(bloc['texte'] + bloc['attributs'])
    roj = next((m.group(1) for s in [meta.get('roj', '')] + bloc['attributs'] + [_net(x['texte']) for x in bloc['liens']] + [tout]
                for m in [ROJ_RE.search(s)] if m), '')
    ecli = next((m.group(1) for s in [meta.get('ecli', '')] + bloc['attributs'] + [tout] for m in [ECLI_RE.search(s)] if m), '')
    if not roj and not ecli:
        return None
    url = next((u for u in (_lien_officiel(x) for x in bloc['liens']) if u), '')
    titre = next((_net(x['texte']) for x in bloc['liens'] if (roj and roj in _net(x['texte'])) or (ecli and ecli in _net(x['texte']))), '')
    juridiction = meta.get('court', '')
    if meta.get('sede') and meta['sede'] not in juridiction:
        juridiction = ('%s (%s)' % (juridiction, meta['sede'])) if juridiction else meta['sede']
    return {'provider': PROVIDER, 'title': (titre or ' — '.join(x for x in (roj, ecli) if x))[:500], 'summary': _net(bloc['resume'])[:5000],
            'provider_url': url, 'official_url': url, 'identifier': roj, 'ecli': ecli, 'court': juridiction[:300],
            'date': _date(meta.get('date', '')), 'type': meta.get('type', '')[:120], 'exact_excerpt': ''}


def _decoder(raw):
    raw = bytes(raw or b'')
    if len(raw) > MAX_OCTETS:
        raise Stop('document_source_trop_volumineux')
    for codage in ('utf-8', 'cp1252'):
        try:
            return raw.decode(codage)
        except UnicodeDecodeError:
            continue
    raise Stop('format_source_inattendu')


def analyser(raw, limite=MAX_RESULTATS):
    """Page de résultats → pistes (au plus ``limite``). Aucun résultat reconnaissable et aucun message « aucun résultat » : refus."""
    page = _Page()
    try:
        page.feed(_decoder(raw))
        page.close()
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — page illisible : refus, jamais « aucune décision »
        raise Stop('format_source_inattendu') from None
    resultats, vus = [], set()
    for bloc in page.blocs:
        r = _resultat(bloc)
        if r is None or (r['identifier'], r['ecli']) in vus:
            continue
        vus.add((r['identifier'], r['ecli']))
        resultats.append(r)
    if not resultats and (page.blocs or not any(x in fold(_net(page.texte)) for x in AUCUN)):
        raise Stop('format_source_inattendu')   # blocs sans Roj ni ECLI, ou page sans résultat ni message « aucun résultat »
    return resultats[:max(1, min(int(limite or MAX_RESULTATS), MAX_RESULTATS))]


# ------------------------------------------------------------------------------------------------ recherche
def lignes(desk, requete, limite=MAX_RESULTATS, base=None, lecture=None, owner=''):
    """Pistes du CENDOJ pour ``requete`` (déjà anonymisée ou non : elle est pseudonymisée ici dans tous les cas). Lève ``Stop`` en cas de
    refus ou d'erreur — forme attendue par ``legal_research.research`` ; ``rechercher`` rend la même chose sans lever."""
    return _executer(desk, requete, limite, base, lecture, owner)['resultats']


def rechercher(desk, requete, limite=MAX_RESULTATS, base=None, lecture=None, owner=''):
    """Recherche CENDOJ : ``{'statut', 'erreur', 'requete_envoyee', 'masques', 'mention_masques', 'resultats', 'source', 'avertissement'}``.
    Une erreur (désactivé, local strict, politique, réseau, 429, page inattendue) est rendue avec son code, jamais levée."""
    try:
        return _executer(desk, requete, limite, base, lecture, owner)
    except Stop as ex:
        return {'statut': 'erreur', 'erreur': str(ex).split(':')[0], 'requete_envoyee': '', 'masques': {}, 'mention_masques': '',
                'resultats': [], 'source': MENTION, 'avertissement': ''}


def _executer(desk, requete, limite, base, lecture, owner):
    from .requete_pseudo56124 import mention
    if not actif(desk):
        raise Stop('cendoj_desactive')
    base = base or reglage(desk)['base']
    texte, masques = requete_envoyee(desk, requete)
    if len(texte) < 2:
        raise Stop('requete_vide')
    resultat = {'statut': 'echec', 'erreur': '', 'requete_envoyee': texte, 'masques': masques, 'mention_masques': mention(masques),
                'resultats': [], 'source': MENTION,
                'avertissement': 'Pistes du CENDOJ : à relire sur la décision officielle avant toute citation.'}
    try:
        from .selection_sources5697 import motif_juridique
        motif = motif_juridique(desk, texte)   # local strict : bases de droit public admises et requête générique seulement
        if motif:
            raise Stop(motif)
        from .mcp_internationaux5697 import _inscrire_prestataire
        _inscrire_prestataire(desk, PRESTATAIRE, owner)
        from .data_policy5689 import exiger
        exiger(desk.c, 'recherche_web', PRESTATAIRE[0], finalite='recherche_juridique', requete=texte, acteur=owner)
        corps = corps_recherche(texte, base)
        lire = lecture or lecture_officielle()
        with _VERROU:   # une requête à la fois, PAUSE secondes au moins entre deux
            _patienter()
            try:
                raw = lire(URL_RECHERCHE, corps, MAX_OCTETS)
            finally:
                _DERNIER[0] = time.monotonic()
        resultat['resultats'] = analyser(raw, limite)
        resultat['statut'] = 'ok'
    except Stop as ex:
        resultat['erreur'] = str(ex).split(':')[0]
        raise
    finally:
        try:
            desk.audit('cendoj56124_recherche', {'resultat': resultat['statut'], 'erreur': resultat['erreur'], 'resultats': len(resultat['resultats']),
                                                 'masques': dict(masques), 'base': base, 'par': owner})
        except Exception:   # noqa: BLE001 — journal indisponible : la recherche n'en dépend pas
            pass
    return resultat

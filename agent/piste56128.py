"""5.6.128 (P8) : Légifrance et Judilibre enrichis (API officielle PISTE), EUR-Lex (Cellar, sans clé).

Décision de l'avocat (cahier 5.6.128, P8, 20 décembre 2026 ; idées tirées de droit-fr-mcp, réécrites ; chemins d'API relevés le 20 décembre
2026, aucun appel réel pendant le développement) :

- **Judilibre** : historique des publications (``/transactionalhistory`` : décision créée, modifiée ou RETIRÉE depuis une date) ;
  arrêts rendus au visa d'un article (``/search`` sur le champ ``visa``, recherche exacte) ; liens d'une décision lue (textes visés,
  décision attaquée, suite, rapprochements, chronologie) ;
- **Légifrance** : concordances d'un article renuméroté (``/consult/concordanceLinksArticle``), convention collective par son IDCC
  (``/consult/kaliContIdcc``), jours sans Journal officiel (``/misc/datesWithoutJo``) pour le calcul des délais ;
- **EUR-Lex** (point SPARQL public de Cellar) : mesures nationales de transposition d'une directive, arrêts de la CJUE sur un acte.

Précautions : requêtes réduites à la référence (numéro d'article, IDCC, CELEX, date) — jamais un nom de partie ni le récit d'un dossier ;
identifiants validés avant d'entrer dans une requête (aucune injection SPARQL) ; réponses lues avec prudence (forme inattendue → résultat
vide, jamais d'erreur inventée) ; aucune réponse ne vaut autorisation (``connexions5652.call_tool`` le rappelle).
"""
from datetime import date, datetime, timezone
import re
from urllib.parse import urlencode

from .common import Stop

LEGIFRANCE = 'https://www.legifrance.gouv.fr'
JUDILIBRE = 'https://www.courdecassation.fr/decision/'
CELLAR_SPARQL = 'https://publications.europa.eu/webapi/rdf/sparql'
PREFIXES = 'PREFIX cdm: <http://publications.europa.eu/ontology/cdm#> PREFIX xsd: <http://www.w3.org/2001/XMLSchema#> '
ID_LEGI = re.compile(r'^(?:LEGIARTI|JORFARTI|KALIARTI)\d{12}$')
IDCC = re.compile(r'^\d{1,4}$')
CELEX = re.compile(r'^[0-9][0-9]{4}[A-Z]{1,2}[0-9]{4}(?:\([0-9]+\))?$')
DIRECTIVE = re.compile(r'^3[0-9]{4}L[0-9]{4}$')
PAYS = re.compile(r'^[A-Z]{3}$')
JOUR = re.compile(r'^\d{4}-\d{2}-\d{2}$')
LIMITE = 50


def _aujourdhui():
    return datetime.now(timezone.utc).date().isoformat()


def _elements(obj, profondeur=0):
    """Dictionnaires portant un identifiant, trouvés dans une réponse dont la forme exacte n'est pas garantie (bornée en profondeur)."""
    if profondeur > 6:
        return []
    out = []
    if isinstance(obj, dict):
        if obj.get('id') and isinstance(obj.get('id'), str):
            out.append(obj)
        for v in obj.values():
            out.extend(_elements(v, profondeur + 1))
    elif isinstance(obj, list):
        for v in obj[:500]:
            out.extend(_elements(v, profondeur + 1))
    return out


def _date_iso(v):
    """Date d'une réponse : AAAA-MM-JJ, ou horodatage en millisecondes ; ``None`` sinon."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        try:
            return datetime.fromtimestamp(v / 1000, tz=timezone.utc).date().isoformat()
        except (OverflowError, OSError, ValueError):
            return None
    s = str(v or '')[:10]
    return s if JOUR.match(s) else None


# ------------------------------------------------------------------------------------------------ Légifrance
def concordances(request, article_id):
    """Articles liés par concordance à un article (renumérotation : 1382 → 1240 du code civil)."""
    article_id = str(article_id or '').strip()
    if not ID_LEGI.match(article_id):
        raise Stop('identifiant_article_invalide')
    out = request('POST', '/consult/concordanceLinksArticle', {'articleId': article_id})
    liens, vus = [], set()
    for x in _elements(out):
        ident = x.get('id')
        if ident == article_id or ident in vus or not ID_LEGI.match(ident):
            continue
        vus.add(ident)
        liens.append({'id': ident, 'numero': x.get('num') or x.get('numero') or '', 'texte': x.get('textTitle') or x.get('titre') or '',
                      'etat': x.get('etat') or '', 'url': LEGIFRANCE + '/codes/article_lc/' + ident})
    return {'article': article_id, 'concordances': liens[:LIMITE], 'source': 'Légifrance (concordances)', 'date': _aujourdhui(),
            'limite': 'Une concordance dit qu’un texte a été repris sous un autre numéro ; elle ne dit pas que la rédaction est identique.'}


def convention_collective(request, idcc):
    """Convention collective par son IDCC (identifiant de convention collective) : titre, identifiant KALI, état, lien."""
    idcc = str(idcc or '').strip().lstrip('0') or '0'
    if not IDCC.match(idcc):
        raise Stop('idcc_invalide')
    out = request('POST', '/consult/kaliContIdcc', {'id': idcc.zfill(4)})
    if not isinstance(out, dict) or not out:
        return {'idcc': idcc.zfill(4), 'trouve': False, 'date': _aujourdhui()}
    ident = str(out.get('id') or '')
    return {'idcc': idcc.zfill(4), 'trouve': bool(ident), 'id': ident, 'titre': out.get('titre') or out.get('title') or '',
            'etat': out.get('etat') or '', 'url': (LEGIFRANCE + '/conv_coll/id/' + ident) if ident else '', 'date': _aujourdhui(),
            'limite': 'La convention applicable dépend de l’activité principale de l’employeur : à confirmer sur le dossier.'}


def jours_sans_jo(request, annee):
    """Jours de l'année sans Journal officiel (calcul des délais qui courent d'une publication)."""
    try:
        annee = int(annee)
    except (TypeError, ValueError):
        raise Stop('annee_invalide') from None
    if not 1900 <= annee <= 2100:
        raise Stop('annee_invalide')
    out = request('GET', '/misc/datesWithoutJo')
    brut = out.get('lstDateDisabled') if isinstance(out, dict) else None
    jours = sorted({d for d in (_date_iso(v) for v in (brut or [])) if d and d.startswith('%d-' % annee)})
    return {'annee': annee, 'jours_sans_jo': jours, 'nombre': len(jours), 'source': 'Légifrance', 'date': _aujourdhui()}


def jour_sans_jo(jour, jours_sans):
    """Vrai si ``jour`` (date) est un jour sans Journal officiel."""
    return isinstance(jour, date) and jour.isoformat() in set(jours_sans or ())


# ------------------------------------------------------------------------------------------------ Judilibre
def visa_de(code, numero):
    """Forme du visa dans Judilibre : « article L. 1234-1 du code du travail », « article 1240 du code civil »."""
    numero = re.sub(r'\s+', '', str(numero or ''))
    m = re.match(r'^([LRDA])\.?(\d.*)$', numero, re.IGNORECASE)
    if m:
        numero = '%s. %s' % (m.group(1).upper(), m.group(2))
    code = re.sub(r'\s+', ' ', str(code or '')).strip()
    if not numero or not code or len(code) > 80 or not re.fullmatch(r"[\w’' -]+", code):
        raise Stop('reference_article_invalide')
    return 'article %s du %s' % (numero, code[:1].lower() + code[1:])


def au_visa(request, code, numero, limite=10):
    """Arrêts de la Cour de cassation rendus au visa d'un article (les plus récents d'abord)."""
    visa = visa_de(code, numero)
    params = {'query': visa, 'field': 'visa', 'operator': 'exact', 'jurisdiction': 'cc', 'sort': 'date', 'order': 'desc',
              'page_size': max(1, min(int(limite or 10), LIMITE))}
    out = request('GET', '/search?' + urlencode(params))
    res = [{'id': r.get('id'), 'chambre': r.get('chamber'), 'date': r.get('decision_date'), 'numero': r.get('number'),
            'solution': r.get('solution'), 'url': JUDILIBRE + str(r.get('id', ''))} for r in (out.get('results') or []) if isinstance(r, dict)]
    return {'visa': visa, 'arrets': res, 'total': out.get('total'), 'source': 'Judilibre', 'date': _aujourdhui(),
            'limite': 'Décisions publiées en données ouvertes seulement ; une absence de résultat ne prouve pas l’absence de jurisprudence.'}


def liens_decision(r):
    """Liens d'une décision lue dans Judilibre : textes visés, décision attaquée, suite, rapprochements, chronologie."""
    r = r if isinstance(r, dict) else {}

    def court(x):
        return {k: x.get(k) for k in ('id', 'date', 'title', 'jurisdiction', 'number', 'solution') if isinstance(x, dict) and x.get(k)}
    visa = [str(v.get('title') or '') for v in (r.get('visa') or []) if isinstance(v, dict) and v.get('title')]
    return {'textes_vises': visa[:LIMITE],
            'decision_attaquee': court(r.get('contested')) or None,
            'suite': court(r.get('forward')) or None,
            'rapprochements': [court(x) for x in (r.get('rapprochements') or []) if isinstance(x, dict)][:LIMITE],
            'chronologie': [court(x) for x in (r.get('timeline') or []) if isinstance(x, dict)][:LIMITE]}


def historique(request, depuis, ids=(), page=500):
    """Décisions créées, modifiées ou RETIRÉES depuis une date ; avec ``ids``, seulement celles-là (alerte des décisions citées)."""
    depuis = str(depuis or '')
    if not JOUR.match(depuis):
        raise Stop('date_invalide')
    voulues = {str(i) for i in ids or () if i}
    out = request('GET', '/transactionalhistory?' + urlencode({'date': depuis, 'page_size': max(10, min(int(page), 500))}))
    ops = [o for o in (out.get('transactions') or []) if isinstance(o, dict) and o.get('id')]
    if voulues:
        ops = [o for o in ops if str(o['id']) in voulues]
    par_action = {'created': [], 'updated': [], 'deleted': []}
    for o in ops:
        if o.get('action') in par_action:
            par_action[o['action']].append({'id': str(o['id']), 'date': o.get('date')})
    return {'depuis': depuis, 'creees': par_action['created'], 'modifiees': par_action['updated'], 'retirees': par_action['deleted'],
            'complet': len(out.get('transactions') or []) < page, 'source': 'Judilibre', 'date': _aujourdhui()}


# ------------------------------------------------------------------------------------------------ EUR-Lex (Cellar)
def _lignes(out):
    try:
        return [{k: (v or {}).get('value') for k, v in b.items()} for b in out['results']['bindings']][:LIMITE * 4]
    except (KeyError, TypeError, AttributeError):
        return []


def _sparql(request, requete):
    return _lignes(request('POST', '', form={'query': PREFIXES + requete}, accept='application/sparql-results+json'))


def transposition(request, celex, pays='FRA'):
    """Mesures nationales de transposition d'une directive notifiées par un État (FRA par défaut)."""
    celex, pays = str(celex or '').strip().upper(), str(pays or 'FRA').strip().upper()
    if not DIRECTIVE.match(celex):
        raise Stop('celex_directive_invalide')
    if not PAYS.match(pays):
        raise Stop('pays_invalide')
    q = ('SELECT DISTINCT ?n ?titre ?jo ?notif WHERE { ?d cdm:resource_legal_id_celex "%s"^^xsd:string . '
         '?n (cdm:measure_national_implementing_implements_resource_legal|cdm:measure_national_implementing_implements_directive) ?d . '
         '?n cdm:measure_national_implementing_implemented_by_country <http://publications.europa.eu/resource/authority/country/%s> . '
         'OPTIONAL { ?n cdm:measure_national_implementing_title ?titre } OPTIONAL { ?n cdm:measure_national_implementing_date_official_journal ?jo } '
         'OPTIONAL { ?n cdm:measure_national_implementing_date_notification ?notif } } LIMIT %d') % (celex, pays, LIMITE)
    mesures = [{'titre': l.get('titre') or '', 'journal_officiel': (l.get('jo') or '')[:10], 'notification': (l.get('notif') or '')[:10],
                'reference': l.get('n') or ''} for l in _sparql(request, q)]
    return {'directive': celex, 'pays': pays, 'mesures': mesures, 'source': 'EUR-Lex (Cellar)', 'date': _aujourdhui(),
            'limite': 'Mesures NOTIFIÉES par l’État : un texte qui transpose sans être notifié n’apparaît pas.'}


ARRETS = {'interprete': 'case-law_interpretes_resource_legal', 'annule': 'case-law_annuls_resource_legal',
          'invalide': 'case-law_declares_void_by_preliminary_ruling_resource_legal', 'confirme': 'case-law_confirms_resource_legal'}


def arrets_cjue(request, celex, limite=10):
    """Arrêts de la CJUE qui interprètent, annulent, invalident ou confirment un acte de l'Union."""
    celex = str(celex or '').strip().upper()
    if not CELEX.match(celex):
        raise Stop('celex_invalide')
    n = max(1, min(int(limite or 10), LIMITE))
    out = {}
    for rel, prop in ARRETS.items():
        q = ('SELECT DISTINCT ?c ?d ?ecli WHERE { ?w cdm:resource_legal_id_celex "%s"^^xsd:string . ?a cdm:%s ?w . '
             '?a cdm:resource_legal_id_celex ?c . OPTIONAL { ?a cdm:work_date_document ?d } OPTIONAL { ?a cdm:case-law_ecli ?ecli } } '
             'ORDER BY DESC(?d) LIMIT %d') % (celex, prop, n)
        lignes = [{'celex': l.get('c') or '', 'date': (l.get('d') or '')[:10], 'ecli': l.get('ecli') or '',
                   'url': 'https://eur-lex.europa.eu/legal-content/FR/TXT/?uri=CELEX:' + (l.get('c') or '')} for l in _sparql(request, q)]
        if lignes:
            out[rel] = lignes
    return {'acte': celex, 'arrets': out, 'source': 'EUR-Lex (Cellar)', 'date': _aujourdhui()}


def directive_de(reference):
    """CELEX d'une directive écrite « directive 2019/1152 », « directive (UE) 2019/1152 » ou « directive 93/13/CEE » ; ``None`` sinon."""
    s = str(reference or '')
    if 'directive' not in s.casefold():
        return None
    m = re.search(r'\b(19[5-9]\d|20\d\d)/(\d{1,4})\b', s)
    if m:
        return '3%sL%04d' % (m.group(1), int(m.group(2)))
    m = re.search(r'\b(\d{2})/(\d{1,4})/(?:CE|CEE|UE)\b', s)
    if m:
        annee = int(m.group(1))
        return '3%dL%04d' % (1900 + annee if annee >= 50 else 2000 + annee, int(m.group(2)))
    return None

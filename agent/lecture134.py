"""5.6.134 (J134-08) : lire un article ou une décision EN ENTIER chez chaque source juridique, sous une forme unique.

Chaque service a ses outils, ses paramètres et sa façon de répondre (JSON, JSON dans du JSON, texte mis en page). Ce module les ramène à deux
formes, sans rien deviner :
- une **piste** (résultat de recherche) : ``{'identifiant','titre','reference','date','url','extrait','sorte'}`` ;
- un **texte lu** : ``{'sorte','titre','reference','date','version','version_debut','version_fin','url','texte','lu_en_entier','motif'}``.

Règles :
- une décision n'est rendue que si la réponse porte bien le numéro demandé ; une « autre décision » proposée par le service n'est jamais prise
  pour celle qui a été demandée ;
- un article n'est rendu que si sa période de vigueur couvre la date demandée ; une source sans date le dit (« version à vérifier ») ;
- un texte coupé, un résumé ou un extrait n'est jamais présenté comme lu en entier ;
- « clé refusée », « crédits épuisés » et « panne » sont trois causes distinctes, jamais confondues avec « non trouvé » ;
- lecture seule : seuls les outils inscrits dans la fiche de la source sont appelés.

Fonctions pures ; le réseau arrive par ``appel(item, methode, parametres)``.
"""
from datetime import date
import json
import re

from .common import Stop, fold

TEXTE_MAX = 60_000          # caractères gardés par texte ; au-delà, le texte est coupé ET signalé
PAGES_MAX = 4               # pages d'une même décision longue
FIN_OUVERTE = '2999'
# Codes rendus par une lecture (jamais un texte du service)
CLE, CREDITS, LIMITE, PANNE = 'cle_refusee', 'credits_epuises', 'limite_atteinte', 'source_en_panne'
NON_TROUVE, VERSION_ABSENTE, INDISPONIBLE = 'non_trouve', 'version_absente', 'lecture_indisponible'
PANNES = (CLE, CREDITS, LIMITE, PANNE)

_CREDITS = re.compile(r'insufficient[_ ]credits?|out of credits?|cr[ée]dits? (?:[ée]puis|insuffisant)|plus de cr[ée]dits?|payment required|quota (?:exceeded|d[ée]pass)', re.I)
_CLE = re.compile(r"\b40[13]\b|unauthori[sz]ed|forbidden|erreur d['’]authentification|authentication (?:failed|required|error)|(?:invalid|expired)[ _](?:api[ _]?key|token)|"
                  r"cl[ée] (?:api )?(?:est )?(?:invalide|expir)|jeton (?:invalide|expir)", re.I)
_LIMITE = re.compile(r'\b429\b|rate[ _]limit|too many requests|trop de requ[êe]tes', re.I)
_ABSENT = re.compile(r'not[_ ]found|no[_ ]results?|aucun r[ée]sultat|introuvable|non trouv[ée]e?|does not exist', re.I)
_HORS_DATE = re.compile(r'not_in_force|no version covers|not in force at', re.I)
# Une réponse qui commence ainsi est une erreur, même sans drapeau ; plus loin dans un texte de loi, ces mots n'en sont pas une.
_TETE_ERREUR = re.compile(r'^\W*(?:erreur|error|\[[A-Z_]{6,}\]|\{"error|aucun r[ée]sultat)', re.I)


class Absent(Stop):
    """Lecture sans résultat : ``str()`` = code ; ``anciens`` = anciens numéros de l'article signalés par la source."""

    def __init__(self, code, anciens=()):
        super().__init__(code)
        self.anciens = tuple(anciens)


# ------------------------------------------------------------------------------------------------ réponse d'un outil
def contenu(result):
    """(objet, texte) d'une réponse ``tools/call`` : JSON (y compris une chaîne JSON sous « result »), sinon texte brut."""
    from .mcp5614 import text_from
    if isinstance(result, dict) and 'content' not in result and 'structuredContent' not in result:
        objet, texte = result, ''
    else:
        texte, objet = text_from(result), None
        if texte.strip()[:1] in '{[' and texte.strip():
            try:
                objet = json.loads(texte)
            except ValueError:
                objet = None
        if not isinstance(objet, (dict, list)) and isinstance(result, dict) and isinstance(result.get('structuredContent'), (dict, list)):
            objet = result['structuredContent']
    for _ in range(3):
        if isinstance(objet, dict) and set(objet) == {'result'}:
            interieur = objet['result']
            if isinstance(interieur, str):
                try:
                    interieur = json.loads(interieur)
                except ValueError:
                    return None, interieur
            if isinstance(interieur, (dict, list)):
                objet = interieur
                continue
        break
    return (objet if isinstance(objet, (dict, list)) else None), texte


def code_erreur(texte):
    """Cause d'un message d'erreur. Les crédits passent avant la clé : « 402 … Unauthorized » est d'abord un compte vide."""
    t = str(texte or '')[:4000]
    for motif, code in ((_CREDITS, CREDITS), (_LIMITE, LIMITE), (_CLE, CLE), (_HORS_DATE, VERSION_ABSENTE), (_ABSENT, NON_TROUVE)):
        if motif.search(t):
            return code
    return PANNE


def erreur(result):
    """Cause d'échec portée par une réponse, ou '' si elle est exploitable."""
    objet, texte = contenu(result)
    drapeau = isinstance(result, dict) and result.get('isError') is True
    if isinstance(objet, dict):
        e = objet.get('error') or (objet.get('error_code') or objet.get('error_category')) or (objet.get('success') is False and 'error')
        if e:
            detail = json.dumps([e, objet.get('error_code'), objet.get('error_category'), objet.get('category'), objet.get('type')], ensure_ascii=False)
            if 'openrouter' in detail or 'HTTPError' in detail:       # panne chez l'éditeur (son propre fournisseur), pas le compte du cabinet
                return PANNE
            return code_erreur(detail)
        if objet.get('identifiee') is False or objet.get('resolved') is False:
            return NON_TROUVE
    if drapeau:
        return code_erreur(texte)
    if objet is None and _TETE_ERREUR.search(texte[:80]):
        return code_erreur(texte[:600])
    return ''


def code_transport(ex):
    """Cause d'un échec de connexion (``Stop`` du transport)."""
    code = str(ex).split(':')[0]
    if code in PANNES + (NON_TROUVE, VERSION_ABSENTE, INDISPONIBLE):
        return code
    if code in ('http_401', 'http_403', 'reconnexion_oauth_requise', 'cle_source_absente', 'secret_absent', 'fichier_secret_introuvable'):
        return CLE
    return {'http_402': CREDITS, 'http_429': LIMITE, 'capacite_source_indisponible': INDISPONIBLE}.get(code, PANNE)


# ------------------------------------------------------------------------------------------------ petits outils purs
def chiffres(numero):
    return re.sub(r'[^0-9a-z]', '', fold(str(numero or '')))


def numero_article(num):
    """« L. 441-10 », « l441-10 » → « L441-10 »."""
    return re.sub(r'^([LRDA])[.\s*]*', r'\1', re.sub(r'\s+', ' ', str(num or '').strip()).upper()).replace(' ', '')


def porte_article(num, texte):
    """Vrai si ``texte`` désigne exactement cet article (« 124 » n'est pas « 1240 »)."""
    return numero_article(num) in {numero_article(x) for x in re.findall(r'(?:[LRDA]\.?\s?)?\d+(?:-\d+)*', str(texte or '').upper())}


def porte_numero(numero, texte):
    """Vrai si ``texte`` porte ce numéro de décision, quels que soient les points, tirets et espaces (« 09-11.841 », « 09-11841 »)."""
    c = chiffres(numero)
    return bool(c) and re.search(r'(?<![0-9a-z])' + r'[\W_]{0,2}'.join(map(re.escape, c)) + r'(?![0-9a-z])', fold(str(texte or ''))) is not None


def jour_iso(value):
    """AAAA-MM-JJ depuis une date ISO (avec ou sans heure) ou JJ/MM/AAAA ; '' sinon."""
    s = str(value or '').strip()
    m = re.match(r'(\d{4})-(\d{2})-(\d{2})', s)
    if not m:
        n = re.match(r'(\d{1,2})/(\d{1,2})/(\d{4})', s)
        if not n:
            return ''
        a, mo, j = n.group(3), n.group(2), n.group(1)
    else:
        a, mo, j = m.groups()
    if a >= FIN_OUVERTE:
        return ''                                       # « 2999-01-01 » : en vigueur sans fin connue
    try:
        return date(int(a), int(mo), int(j)).isoformat()
    except ValueError:
        return ''


def date_fr(iso):
    return '/'.join(reversed(str(iso)[:10].split('-'))) if jour_iso(iso) else ''


def propre(texte):
    """Texte lisible : balises et liens retirés, paragraphes gardés."""
    t = str(texte or '').replace('\r', '')
    t = re.sub(r'(?i)<br\s*/?>|</p>|</div>', '\n', t)
    t = re.sub(r'<[a-zA-Z/][^>]{0,300}>', '', t)
    t = re.sub(r'(?<!\!)\[([^\]\n]{1,300})\]\((?:https?://|/)[^)\s]{1,1500}\)', r'\1', t)
    return re.sub(r'\n{3,}', '\n\n', re.sub(r'[ \t\xa0]+', ' ', t)).strip()


def _premier(objet, *cles):
    for c in cles:
        v = objet.get(c)
        if isinstance(v, (list, tuple)):
            v = ', '.join(str(x) for x in v if isinstance(x, (str, int)))
        if isinstance(v, (str, int, float)) and not isinstance(v, bool) and str(v).strip():
            return str(v).strip()
    return ''


def _lien(objet, *cles):
    for c in cles:
        v = objet.get(c)
        if isinstance(v, str) and v.startswith('https://') and len(v) <= 2000:
            return v
    return ''


_URLS = ('source_url', 'official_url', 'url_legifrance', 'legifrance_url', 'sourceUrl', 'provider_url', 'uri', 'url', 'lien')
_TITRES = ('titre', 'title', 'display_title', 'titre_texte', 'code_title')
_NUMEROS = ('numero_cite', 'numero', 'docket_numbers', 'case_number', 'number', 'ecli', 'secondaryIdentifier', 'reference')
_IDS = ('id', 'identifier', 'url', 'uri', 'source_id', 'legiarti', 'official_id')


# ------------------------------------------------------------------------------------------------ pistes d'une recherche
_LIGNE_JURI = re.compile(r'(?m)^\s*\d{1,3}\.\s+(?P<titre>[^\n]{5,400}?)\n(?P<corps>.*?)(?=^\s*\d{1,3}\.\s+\S|\Z)', re.S)


def pistes(result, limite=8):
    """Résultats de recherche, quel que soit le service. Une forme non reconnue rend une liste vide, jamais un résultat inventé."""
    objet, texte = contenu(result)
    lignes = []
    if isinstance(objet, dict):
        interieur = objet.get('result') if isinstance(objet.get('result'), dict) else objet
        for cle in ('hits', 'results', 'decisions', 'items', 'documents'):
            if isinstance(interieur.get(cle), list):
                lignes = interieur[cle]
                break
    elif isinstance(objet, list):
        lignes = objet
    out = []
    for r in lignes:
        if not isinstance(r, dict) or r.get('autre_decision') is True:
            continue
        ident = _premier(r, *_IDS)
        titre = _premier(r, *_TITRES) or _premier(r, *_NUMEROS) or ident
        if not (ident or titre):
            continue
        out.append({'identifiant': ident, 'identifiant_source': _premier(r, 'source_id'), 'source': _premier(r, 'source') if r.get('source_id') else '', 'titre': titre[:400], 'reference': _premier(r, *_NUMEROS)[:200],
                    'date': jour_iso(_premier(r, 'date', 'decision_date', 'valid_from', 'date_debut')), 'url': _lien(r, *_URLS),
                    'extrait': propre(_premier(r, 'snippet', 'summary', 'ai_summary', 'court_summary', 'resume', 'excerpt', 'text'))[:600],
                    'sorte': 'article' if re.search(r'LEGIARTI|/norm/|/article/', ident + _lien(r, *_URLS)) else 'decision'})
        if len(out) >= limite:
            return out
    if objet is None and re.search(r'RÉSULTATS|JURITEXT|CETATEXT', texte):
        for m in _LIGNE_JURI.finditer(texte):                   # OpenLegi : « 1. Cour de cassation - 05/04/2016 - n°14-20.169 - (Rejet) … → lien »
            ident = re.search(r'(?:JURITEXT|CETATEXT|LEGIARTI)\d{12}', m.group('corps'))
            if not ident:
                continue
            titre = m.group('titre').strip()
            num = re.search(r'n°\s*([0-9][0-9A-Z./-]{3,20})', titre)
            url = re.search(r'https://\S+', m.group('corps'))
            quand = re.search(r'\d{2}/\d{2}/\d{4}', titre)
            out.append({'identifiant': ident.group(0), 'source': '', 'titre': titre[:400], 'reference': num.group(1) if num else '',
                        'date': jour_iso(quand.group(0)) if quand else '', 'url': url.group(0)[:2000] if url else '',
                        'extrait': propre(re.sub(r'→.*', '', m.group('corps'), flags=re.S))[:600],
                        'sorte': 'article' if ident.group(0).startswith('LEGIARTI') else 'decision'})
            if len(out) >= limite:
                break
    return out


# ------------------------------------------------------------------------------------------------ texte lu
_COUPE = re.compile(r'(?:\[?(?:texte|contenu|r[ée]ponse) (?:tronqu|coup)[ée]e?s?\]?|\[truncated\]|\[\.\.\.\]|\[…\])\W*$', re.I)


def _champs_texte(texte):
    """Champs « • Nom: valeur » d'une réponse OpenLegi."""
    return {fold(m.group(1)).strip(): m.group(2).strip() for m in re.finditer(r'(?m)^\s*[•*-]\s*([^:\n]{3,60}?)\s*:\s*([^\n]+)$', texte)}


def _bornes(corps, debuts, fins):
    for d in debuts:
        i = corps.find(d)
        if i >= 0:
            corps = corps[i + len(d):]
            break
    for f in fins:
        i = corps.find(f)
        if i > 0:
            corps = corps[:i]
    return corps


def _clore(lu, coupe):
    brut = propre(lu['texte'])
    motif = 'texte_coupe' if coupe or _COUPE.search(brut[-60:]) else ''
    if len(brut) > TEXTE_MAX:
        brut, motif = brut[:TEXTE_MAX], 'texte_trop_long'
    if len(brut) < 20:
        raise Absent(NON_TROUVE)
    return {**lu, 'texte': brut, 'lu_en_entier': not motif, 'motif': motif}


def _version(debut, fin, jour):
    """Phrase de version et contrôle : la période doit couvrir ``jour``. Sans période connue, la version reste à vérifier."""
    if not debut:
        return 'version à vérifier', False
    if jour and (debut > jour or (fin and fin <= jour)):
        raise Absent(VERSION_ABSENTE)
    return ('en vigueur du %s au %s' % (date_fr(debut), date_fr(fin)) if fin else 'en vigueur depuis le %s' % date_fr(debut)), True


_CODE_RENDU = ('code_title', 'code_name', 'code', 'code_titre', 'titre_code', 'nom_code', 'text_title', 'titre_texte', 'law_title', 'source_title', 'cid', 'legitext', 'code_id', 'text_id')


def autre_texte(x, code):
    """5.6.135 (P0-07) : vrai si la source dit elle-même que l'article appartient à un autre texte. Une réponse n'est jamais renommée d'après la question."""
    from .legi56126 import CODES, _PAR_NOM, _norme
    from .refs470 import canonical_code
    voulu = _norme(canonical_code(str(code or '')) or re.sub(r'[-_]', ' ', str(code or '')))
    if re.fullmatch(r'(?:LEGI|JORF)TEXT\d{12}', str(code or '')):
        voulu = next((n for n, k in _PAR_NOM.items() if k == code), '')
    if not voulu:
        return False
    for champ in _CODE_RENDU:
        v = x.get(champ)
        v = v.get('title') or v.get('titre') or v.get('name') or v.get('id') if isinstance(v, dict) else v
        if not isinstance(v, str) or not v.strip():
            continue
        if re.fullmatch(r'(?:LEGI|JORF)TEXT\d{12}', v.strip()):
            connu = CODES.get(v.strip()) or next((n for n, k in _PAR_NOM.items() if k == v.strip()), '')
            if connu and _norme(connu) != voulu and voulu in _PAR_NOM:
                return True
            continue
        rendu = _norme(canonical_code(v) or canonical_code(re.sub(r'[-_]', ' ', v)) or re.sub(r'[-_]', ' ', v))
        if re.match(r'(?:code|livre des)\b', rendu) and re.match(r'(?:code|livre des)\b', voulu) and rendu != voulu and not rendu.startswith(voulu + ' ') and not voulu.startswith(rendu + ' '):
            return True
    return False


def lire_article(result, code, num, jour=''):
    """Article ``num`` de ``code`` en vigueur le ``jour`` ; ``Absent`` sinon (avec l'ancien numéro si la source le donne)."""
    probleme = erreur(result)
    objet, texte = contenu(result)
    if probleme:
        anciens = [str(x.get('num')) for x in (objet.get('ancien_numero') or []) if isinstance(x, dict) and x.get('num')] if isinstance(objet, dict) else []
        raise Absent(probleme, anciens)
    voulu = numero_article(num)
    if objet is None:                                          # OpenLegi : un ou plusieurs articles mis en page
        for bloc in re.split(r'(?m)^=+\s*ARTICLE CODE \d+\s*=+\s*$', texte)[1:]:
            ch = _champs_texte(bloc.split('CONTENU:', 1)[0])
            if numero_article(ch.get('numero article')) != voulu or autre_texte({'code': ch.get('titre code') or ch.get('code') or ch.get('titre texte') or ''}, code):
                continue
            debut, fin = jour_iso(ch.get('date debut vigueur')), jour_iso(ch.get('date fin vigueur') or ch.get('date fin'))
            mention, sure = _version(debut, fin, jour)
            url = re.search(r'https://\S+', ch.get('lien article legifrance', '') or bloc)
            return _clore({'sorte': 'article', 'titre': 'Article %s du %s' % (num, code), 'reference': 'article %s du %s' % (num, code), 'date': debut, 'version': mention,
                           'version_debut': debut, 'version_fin': fin, 'version_sure': sure, 'identifiant': ch.get('identifiant article', ''),
                           'url': url.group(0) if url else '', 'texte': _bornes(bloc, ("Texte de l'article:", 'CONTENU:'), ('\nCité par:', '\nCite:', '\nCitations:'))}, False)
        raise Absent(NON_TROUVE)
    candidats = objet if isinstance(objet, list) else next((objet[c] for c in ('documents', 'provisions', 'results', 'articles') if isinstance(objet.get(c), list)), [objet])
    hors_date = False
    for x in candidats:
        if not isinstance(x, dict):
            continue
        rendu = _premier(x, 'num', 'article_number', 'number', 'article')
        corps = next((x[c] for c in ('texte', 'text', 'content', 'contenu', 'markdown', 'full_text') if isinstance(x.get(c), str) and x[c].strip()), '')
        if rendu and numero_article(rendu) != voulu:
            continue
        if not rendu and not porte_article(voulu, ' '.join(_premier(x, c) for c in _TITRES + ('citation', 'path', 'identifier', 'reference'))):
            continue                                          # rien ne dit que c'est l'article demandé
        if not corps or x.get('text_available') is False or autre_texte(x, code):
            continue
        debut = jour_iso(_premier(x, 'date_debut', 'valid_from', 'effective_date', 'version_du', 'validFrom', 'in_force_from'))
        fin = jour_iso(_premier(x, 'date_fin', 'valid_to', 'version_jusqu_au', 'validTo', 'in_force_to'))
        try:
            mention, sure = _version(debut, fin, jour)
        except Absent:
            hors_date = True
            continue
        return _clore({'sorte': 'article', 'titre': 'Article %s du %s' % (num, code), 'reference': 'article %s du %s' % (num, code), 'date': debut, 'version': mention,
                       'version_debut': debut, 'version_fin': fin, 'version_sure': sure, 'identifiant': _premier(x, 'legiarti', 'legifrance_id', 'id', 'source_id'),
                       'url': _lien(x, *_URLS), 'texte': corps}, x.get('text_truncated') is True)
    raise Absent(VERSION_ABSENTE if hors_date else NON_TROUVE)


def suite(result):
    """Position de la page suivante d'une décision longue, ou None."""
    objet, _texte = contenu(result)
    p = objet.get('pagination') if isinstance(objet, dict) else None
    valeur = p.get('suite') if isinstance(p, dict) else None
    return int(valeur) if isinstance(valeur, int) and not isinstance(valeur, bool) or (isinstance(valeur, str) and valeur.isdigit()) else None


def lire_decision(result, numero='', resume=False):
    """Décision demandée. ``numero`` : numéro ou ECLI attendu ; la réponse doit le porter, sinon elle n'est pas prise. ``resume`` : l'outil ne
    rend qu'une fiche, jamais le texte intégral."""
    probleme = erreur(result)
    if probleme:
        raise Absent(probleme)
    objet, texte = contenu(result)
    voulu = chiffres(numero)
    if objet is None:
        ch = _champs_texte(texte.split('CONTENU:', 1)[0])
        rendu = ch.get("numero d'affaire", '') or ch.get('numero affaire', '')
        if (voulu and not porte_numero(numero, rendu or texte[:400])) or not re.search(r'CONTENU:|Texte int[ée]gral', texte):
            raise Absent(NON_TROUVE)
        quand, url = jour_iso(ch.get('date de decision')), re.search(r'https://\S+', ch.get('lien legifrance', ''))
        titre = ', '.join(v for v in (ch.get('juridiction', ''), date_fr(quand), ('n° ' + rendu) if rendu else '') if v)
        return _clore({'sorte': 'decision', 'titre': titre or 'Décision', 'reference': rendu or str(numero), 'date': quand, 'version': '', 'version_debut': '', 'version_fin': '',
                       'version_sure': True, 'identifiant': ch.get('identifiant', ''), 'url': url.group(0) if url else '',
                       'texte': _bornes(texte, ('Texte intégral:', 'CONTENU:'), ())}, len(texte) >= 39_500)       # budget de réponse du service : 40 000 caractères
    x = objet[0] if isinstance(objet, list) and objet else objet
    for cle in ('documents', 'results', 'judgments', 'result', 'decision'):
        if isinstance(x, dict) and not any(isinstance(x.get(c), str) for c in ('full_text', 'texte', 'text', 'markdown')):
            v = x.get(cle)
            v = v[0] if isinstance(v, list) and v else v
            x = v if isinstance(v, dict) else x
    if not isinstance(x, dict) or x.get('autre_decision') is True:
        raise Absent(NON_TROUVE)
    corps = next((x[c] for c in ('full_text', 'texte', 'text', 'markdown', 'content', 'solution_text') if isinstance(x.get(c), str) and x[c].strip()), '')
    if voulu:
        champs = [_premier(x, c) for c in ('numero', 'numero_cite', 'docket_numbers', 'number', 'ecli', 'secondaryIdentifier', 'citation', 'case_number', 'reference', 'title', 'titre')]
        if not any(porte_numero(numero, c) for c in champs) and (any(champs[:8]) or not porte_numero(numero, corps[:400])):
            raise Absent(NON_TROUVE)
    ref = _premier(x, *_NUMEROS) or str(numero)
    return _clore({'sorte': 'decision', 'titre': (_premier(x, *_TITRES) or ref)[:400], 'reference': ref[:200], 'date': jour_iso(_premier(x, 'date', 'decision_date')), 'version': '',
                   'version_debut': '', 'version_fin': '', 'version_sure': True, 'identifiant': _premier(x, *_IDS), 'url': _lien(x, *_URLS), 'texte': corps},
                  resume or x.get('text_truncated') is True or x.get('texte_integral') is False or suite(result) is not None)


# ------------------------------------------------------------------------------------------------ paramètres propres à chaque service
def _slug(code):
    return re.sub(r'[^a-z0-9]+', '-', fold(str(code)).replace('’', ' ').replace("'", ' ')).strip('-')


def _nom_code(code):
    c = str(code or '').strip().replace('’', "'")
    return c[:1].upper() + c[1:]


def _cour(numero):
    n = str(numero)
    return 'CASS' if re.fullmatch(r'\d{2}-\d{2}\.?\d{3}', n) else 'CE' if re.fullmatch(r'\d{5,6}', n) else ''


# Mots sans portée juridique propre, retirés quand un service exige peu de mots (« tous les mots dans un champ »).
_VIDES = frozenset('a au aux avec ce ces cette comment dans de des du elle elles en entre est et etre il ils la le les leur lorsque mais ne ni non ou par pas plus pour '
                   'quand que quel quelle quelles quels qui sa sans se ses si son sont sous sur un une peut doit peuvent doivent d l qu s n c'.split())


def mots_utiles(question, maximum=6):
    """Les premiers mots porteurs de sens d'une question, dans l'ordre, sans doublon."""
    out, vus = [], set()
    for mot in re.findall(r'[\wÀ-ÿ-]{2,}', str(question or '').replace('’', ' ').replace("'", ' ')):
        cle = fold(mot)
        if cle not in _VIDES and cle not in vus:
            vus.add(cle)
            out.append(mot)
    return ' '.join(out[:maximum])


def _sans_vide(args):
    return {k: v for k, v in args.items() if v not in ('', None)}


def _justicelibre():
    return {'recherche': lambda q, n, d, f: _sans_vide({'query': q, 'court': 'JUDICIAIRE', 'limit': n, 'date_min': d, 'date_max': f}),
            'article': lambda c, a, j: _sans_vide({'code': c, 'num': a, 'date': j}),
            'numero': lambda n: ({'id': n} if n.upper().startswith('ECLI:') else _sans_vide({'numero': n, 'court': _cour(n)})),
            'piste': lambda p: {'id': p['identifiant']}, 'suite': lambda args, pos: {**args, 'offset': pos}}


ADAPTATEURS = {
    'justicelibre': _justicelibre(),
    'arianeweb': {**_justicelibre(), 'recherche': lambda q, n, d, f: {'query': q, 'limit': n}},
    'openlegi': {'recherche': lambda q, n, d, f: _sans_vide({'search': mots_utiles(q) or q, 'panorama': True, 'page_size': max(2, n), 'type_recherche': 'TOUS_LES_MOTS_DANS_UN_CHAMP', 'date_debut': d, 'date_fin': f}),
                 'article': lambda c, a, j: {'search': a, 'code_name': _nom_code(c), 'champ': 'NUM_ARTICLE', 'page_size': 5},
                 'chercher_numero': lambda n: {'search': n, 'champ': 'NUM_AFFAIRE', 'panorama': True, 'page_size': 3}, 'piste': lambda p: {'identifiant': p['identifiant']}},
    'goodlegal': {'recherche': lambda q, n, d, f: _sans_vide({'query': q, 'top_k': n, 'start_date': d, 'end_date': f}),
                  'article': lambda c, a, j: {'query': 'article %s %s' % (a, c)},
                  'numero': lambda n: {'query': n, 'include_full_text': True}, 'piste': lambda p: {'query': p['reference'] or p['titre'], 'include_full_text': True}},
    'librejustice': {'recherche': lambda q, n, d, f: _sans_vide({'query': q[:512], 'limit': n, 'date_from': d, 'date_to': f}),
                     'article': lambda c, a, j: _sans_vide({'code': _slug(c), 'article': a, 'as_of': j}),
                     'chercher_numero': lambda n: {'query': n, 'mode': 'reference', 'limit': 3}, 'piste': lambda p: {'url': p['identifiant'] if p['identifiant'].startswith('http') else p['url']}},
    'legaldatahunter': {'recherche': lambda q, n, d, f: _sans_vide({'query': q, 'country': ['FR'], 'top_k': n, 'date_start': d, 'date_end': f}),
                        'article': lambda c, a, j: {'reference': 'article %s du %s' % (a, c), 'hint_country': 'FR'}, 'article_complet': True,
                        'resoudre': lambda n: {'reference': n, 'hint_country': 'FR'},
                        'piste': lambda p: {'source': p['source'], 'source_id': p['identifiant_source'] or p['identifiant'], 'include_full_text': True}},
    'eulex': {'recherche': lambda q, n, d, f: {'query': q, 'scopes': ['@eu', '@fr'], 'top_k': n},
              'article': lambda c, a, j: _sans_vide({'uri': '@fr/code/%s/article/%s' % (_nom_code(c), a), 'as_of': j})},
    'smartlawyer': {'recherche': lambda q, n, d, f: {'query': q, 'limit': n}, 'article': lambda c, a, j: {'code': _nom_code(c), 'article': a},
                    'numero': lambda n: {'identifier': n}, 'piste': lambda p: {'identifier': p['reference'] or p['identifiant']}, 'resume': True},
    'veriacta': {'recherche': lambda q, n, d, f: _sans_vide({'jurisdiction': 'FR', 'action': 'search', 'query': q, 'limit': n, 'from': d, 'to': f}),
                 'article': lambda c, a, j: _sans_vide({'jurisdiction': 'FR', 'action': 'provision', 'act': c, 'path': 'article ' + a, 'as_of': j}),
                 'numero': lambda n: {'jurisdiction': 'FR', 'action': 'read', 'reference': n}, 'piste': lambda p: {'jurisdiction': 'FR', 'action': 'read', 'document': p['identifiant']}},
    'moonlit': {'recherche': lambda q, n, d, f: {**{'query': q, 'num_results': n, 'output_format': 'json'}, **({'from_date': d, 'until_date': f} if d and f else {})},
                'piste': lambda p: {'document_identifier': p['identifiant'], 'internal_links': False}},
}
# Sources dont la réponse suit la forme de JusticeLibre : le contrôle des références les lit directement.
FORME_DIRECTE = ('justicelibre', 'arianeweb')


def lisible(pid):
    return pid in ADAPTATEURS


def forme_directe(item):
    """Vrai si les appels écrits pour JusticeLibre (contrôle des références, métarecherche) conviennent à ce connecteur."""
    pid = (item or {}).get('provider')
    return bool((item or {}).get('preferred_tools')) and (pid in FORME_DIRECTE or pid not in ADAPTATEURS)


class Lecteur:
    """Une source, une session. ``appel(item, methode, parametres)`` est le transport ; ``avant()`` est appelé avant CHAQUE appel d'outil
    (arrêt demandé, budget) ; aucun outil hors de la fiche, aucun outil qui modifie des données."""

    def __init__(self, item, appel, avant=None, pays='FR'):
        from . import mcp5614, sources5632
        self.item, self.pid = item, str(item.get('provider') or '')
        self.fiche = sources5632.provider(self.pid)
        self.nom, self.adaptateur, self.avant = self.fiche['name'], ADAPTATEURS.get(self.pid) or {}, avant or (lambda: None)
        self._appel, self.session, self.outils, self.pays = appel, mcp5614.CallSession(item, appel), None, str(pays or 'FR')[:2].upper()

    def ouvrir(self):
        if self.outils is None:
            from .selection_sources5697 import outil_en_ecriture
            self.avant()
            try:
                self.session.initialize()
                outils = self.session.list_tools()
            except Stop as ex:
                raise Absent(code_transport(ex)) from None
            self.outils = [t for t in outils if not outil_en_ecriture(t)]
        return self

    def outil(self, capacite):
        from .sources5632 import tool_for
        t = tool_for(self.item, capacite, self.outils or ())
        return t['name'] if t else ''

    def peut(self, quoi):
        """``quoi`` : recherche | article | decision, d'après la fiche (sans appel)."""
        outils = self.fiche.get('tools') or {}
        cap = {'recherche': 'case_search', 'article': 'law', 'decision': 'text'}[quoi]
        return bool(outils.get(cap)) and (quoi in self.adaptateur if quoi != 'decision' else 'piste' in self.adaptateur)

    def appeler(self, capacite, args):
        """Réponse brute de l'outil ; une erreur annoncée par le service garde son message le temps d'en lire la cause."""
        from .sources5632 import arguments_avec_fixes
        nom = self.ouvrir().outil(capacite)
        if not nom:
            raise Absent(INDISPONIBLE)
        self.avant()
        try:
            return self._appel(self.item, 'tools/call', {'name': nom, 'arguments': arguments_avec_fixes(self.pid, nom, args)}) or {}
        except Stop as ex:
            raise Absent(code_transport(ex)) from None

    def _pays(self, args):
        """Pays du dossier, pour les services qui couvrent plusieurs droits (les paramètres sont écrits pour la France)."""
        if self.pays == 'FR':
            return args
        return {k: ([self.pays] if k == 'country' else self.pays if k in ('hint_country', 'jurisdiction') else v) for k, v in args.items()}

    # -------------------------------------------------------------------------------- trois gestes
    def recherche(self, question, limite=5, debut='', fin='', administratif=False):
        args = self._pays(self.adaptateur['recherche'](question, limite, debut, fin))
        if administratif and args.get('court') == 'JUDICIAIRE':
            args['court'] = 'ADMIN'
        result = self.appeler('case_search', args)
        probleme = erreur(result)
        if probleme == NON_TROUVE:
            return []
        if probleme:
            raise Absent(probleme)
        return pistes(result, limite)

    def article(self, code, num, jour=''):
        result = self.appeler('law', self._pays(self.adaptateur['article'](code, numero_article(num), jour)))
        lu = lire_article(result, code, numero_article(num), jour)
        if not lu['lu_en_entier'] and self.adaptateur.get('article_complet'):         # réponse courte par défaut : le texte entier se demande à part
            doc = next((d for d in (contenu(result)[0] or {}).get('documents') or () if isinstance(d, dict) and d.get('source_id')), None)
            if doc:
                try:
                    complet = self.appeler('text', self.adaptateur['piste']({'source': str(doc.get('source') or ''), 'identifiant_source': str(doc['source_id']), 'identifiant': ''}))
                    entier = lire_article({**(contenu(complet)[0] or {}), 'num': num}, code, num)
                    lu = {**lu, **{k: entier[k] for k in ('texte', 'lu_en_entier', 'motif')}}
                except Absent:
                    pass                                    # le texte court reste, signalé comme tel
        return lu

    def decision(self, numero):
        """Décision désignée par son numéro ou son ECLI : lecture directe, sinon recherche du numéro puis lecture."""
        a, numero = self.adaptateur, str(numero).strip()
        if 'numero' in a:
            return self._pages(self._pays(a['numero'](numero)), numero)
        if 'resoudre' in a:
            result = self.appeler('resolve', self._pays(a['resoudre'](numero)))
            probleme = erreur(result)
            if probleme:
                raise Absent(probleme)
            candidates = pistes(result, 3)
        elif 'chercher_numero' in a:
            result = self.appeler('case_search', a['chercher_numero'](numero))
            probleme = erreur(result)
            if probleme:
                raise Absent(probleme)
            candidates = pistes(result, 3)
        else:
            raise Absent(INDISPONIBLE)
        for p in candidates:
            if porte_numero(numero, p['reference']) or porte_numero(numero, p['titre']):
                return self.lire(p, numero)
        raise Absent(NON_TROUVE)

    def lire(self, piste, numero=''):
        """Texte d'une piste rendue par ``recherche``."""
        piste = {'source': '', 'identifiant_source': '', **piste}
        if not piste['identifiant'] and not piste.get('reference'):
            raise Absent(INDISPONIBLE)
        return self._pages(self._pays(self.adaptateur['piste'](piste)), numero)

    def _pages(self, args, numero):
        result = self.appeler('text', args)
        lu, pos, textes = lire_decision(result, numero, bool(self.adaptateur.get('resume'))), suite(result), None
        if pos is None or 'suite' not in self.adaptateur:
            return lu
        textes = [lu['texte']]
        for _ in range(PAGES_MAX - 1):
            if pos is None or sum(map(len, textes)) >= TEXTE_MAX:
                break
            result = self.appeler('text', self.adaptateur['suite'](args, pos))
            if erreur(result):
                break
            objet, _t = contenu(result)
            textes.append(propre(_premier(objet or {}, 'full_text', 'texte', 'text')))
            pos = suite(result)
        return _clore({**lu, 'texte': '\n'.join(textes)}, pos is not None)

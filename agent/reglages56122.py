"""5.6.122 (lot PT3, cahier 5.6.122) : inventaire de TOUS les réglages de Paramètres, recherche réglage par réglage, niveau essentiel / avancé.

- **Inventaire** : chaque champ de chaque rubrique (``input``, ``select``, ``textarea`` nommés) est relevé dans les pages elles-mêmes, avec sa
  rubrique, sa section (titre du pli), son libellé (``label``, ``aria-label``, ``title`` ou texte d'aide) et son aide quand la page en donne.
  L'inventaire de référence est enregistré (``data/reglages56122.json``, régénéré par ``scripts/reglages-inventaire.py``) ; un test vérifie
  qu'aucun réglage affiché n'en est absent : un réglage nouveau doit y être inscrit (et donc décrit) pour passer la suite.
- **Recherche** (« Trouver un réglage ») : un mot trouve le réglage lui-même (libellé, section, aide, nom technique) et mène à sa rubrique et
  à sa section, champ mis en évidence ; route ``m56122/reglages/chercher`` (lecture seule ; rubriques de l'administrateur pour lui seul).
- **Essentiel / Tout** : les réglages marqués « essentiels » (liste courte ci-dessous) restent visibles en mode « Essentiel » ; les sections
  qui n'en contiennent aucun sont repliées et masquées, sans être retirées (« Tout » les montre).
"""
from html import unescape
import json
from pathlib import Path
import re
import threading
import time
import unicodedata

from .common import Stop

PREFIXE = 'm56122/reglages/'
INVENTAIRE = Path(__file__).resolve().parent / 'data' / 'reglages56122.json'
CACHE_SECONDES = 600
# réglages essentiels (noms de champ, motifs) : ce qu'un cabinet règle au premier jour
ESSENTIELS = (r'^nextcloud', r'(^|_)url$', r'imap|smtp', r'^ollama', r'model', r'signature', r'^presentation$', r'droit', r'fuseau|timezone',
              r'^langue|^lang', r'from_address|from_name|own_addresses', r'horaire|plage', r'^voix|speech', r'mot_de_passe|password')
_VERROU = threading.Lock()
_CACHE = {}


def _plat(t):
    return re.sub(r'\s+', ' ', unicodedata.normalize('NFKD', str(t or '')).encode('ascii', 'ignore').decode('ascii').lower()).strip()


def essentiel(nom):
    return any(re.search(m, str(nom or ''), re.I) for m in ESSENTIELS)


_ADRESSE = re.compile(r'[\w.+-]+@[\w-]+\.[\w.]+')
_CHEMIN = re.compile(r'(?:[A-Za-z]:\\|/(?:tmp|home|Users|var|srv|opt|mnt)/)[^\s"<>]*')


def _texte(html):
    """Texte lisible ; les exemples d'adresse et les chemins du poste (qui peuvent porter un nom de compte) sont remplacés par des repères."""
    t = re.sub(r'\s+', ' ', unescape(re.sub(r'<[^>]+>', ' ', html or ''))).strip()
    return _CHEMIN.sub('[chemin]', _ADRESSE.sub('[adresse]', t))


_A_UNE_AIDE = re.compile(r'<(?:small|span|p)[^>]*class="[^"]*(?:hint|muted|aide|note)[^"]*"[^>]*>(.*?)</(?:small|span|p)>', re.S)
_CHAMP_SUIVANT = re.compile(r'<(?:input|select|textarea)\b(?![^>]*type="(?:hidden|submit|button)")|</form>|</fieldset>|<h[1-6]\b')   # fin du formulaire ou titre : l'aide n'est plus celle du champ


def fin_du_champ(html, m):
    """Fin d'un champ : après ``</select>`` ou ``</textarea>`` (une longue liste d'options ne cache pas l'aide qui suit)."""
    if m.group(1) in ('select', 'textarea'):
        fin = html.find('</%s>' % m.group(1), m.end())
        if fin >= 0:
            return fin + len(m.group(1)) + 3
    return m.end()


def aide_apres(html, fin):
    """Aide qui suit un champ, seulement si elle vient avant le champ suivant (sinon elle appartient à celui-ci)."""
    apres = html[fin:fin + 500]
    suivant = _CHAMP_SUIVANT.search(apres)
    return next((a for a in _A_UNE_AIDE.finditer(apres[:suivant.start()] if suivant else apres) if _texte(a.group(1))), None)   # zone d'état vide : pas une aide


def titres(html):
    """Titres de section (``summary`` des plis, ``h2``/``h3``) avec l'étendue du pli qui les contient : un titre d'un pli déjà refermé
    (« Autres conditions » d'une règle précédente, rapport d'une autre carte) ne s'applique pas aux champs qui suivent ce pli."""
    plis, pile = [], []
    for m in re.finditer(r'<(/?)details\b', html):
        if not m.group(1):
            pile.append(m.start())
        elif pile:
            plis.append((pile.pop(), m.end()))
    plis += [(debut, len(html)) for debut in pile]                 # pli non refermé : jusqu'à la fin de la page

    def portee(pos):
        dedans = [(d, f) for d, f in plis if d < pos < f]
        if not dedans:
            return (0, len(html))
        return max(dedans)                                           # pli le plus intérieur (le titre ``summary`` est celui de ce pli)
    out = [(m.start(), _texte(m.group(1)), portee(m.start())) for m in re.finditer(r'<summary[^>]*>(.*?)</summary>', html, re.S)]
    out += [(m.start(), _texte(m.group(1)), portee(m.start())) for m in re.finditer(r'<h[234][^>]*>(.*?)</h[234]>', html, re.S)]
    return sorted(out)


def section_de(sections, pos):
    """Dernier titre placé avant le champ dont le pli contient encore le champ."""
    return next((t for p, t, (d, f) in reversed(sections) if p < pos and d <= pos < f), '')


def releve(html):
    """Champs nommés d'une rubrique rendue : nom, libellé, section, aide."""
    out, vus = [], set()
    sections = titres(html)
    ancres = [(m.start(), m.group(1)) for m in re.finditer(r'<details[^>]*\bid="([^"]+)"', html)]
    labels_for = {m.group(1): _texte(m.group(2)) for m in re.finditer(r'<label[^>]*\bfor="([^"]+)"[^>]*>(.*?)</label>', html, re.S)}
    for m in re.finditer(r'<(input|select|textarea)\b([^>]*)>', html):
        attrs = m.group(2)
        nom = re.search(r'\bname="([^"]+)"', attrs)
        if not nom or nom.group(1) in ('csrf', 'revision', 'version', 'cle', 'rubrique') or re.search(r'type="(hidden|submit|button)"', attrs):
            continue
        nom = nom.group(1)
        avant = html[max(0, m.start() - 600):m.start()]
        ouvert = avant.rfind('<label')
        libelle = ''
        if ouvert >= 0 and '</label>' not in avant[ouvert:]:
            ferme = html.find('</label>', m.end())
            suite = html[m.end():ferme] if 0 <= ferme - m.end() < 600 else ''   # case à cocher : libellé APRÈS le champ
            if m.group(1) in ('select', 'textarea'):   # le contenu du champ lui-même (options, texte saisi) n'est pas son libellé
                fin = suite.find('</%s>' % m.group(1))
                suite = suite[fin + len(m.group(1)) + 3:] if fin >= 0 else ''
            entier = re.sub(r'<(select|textarea)\b.*?</\1>', ' ', avant[ouvert:] + suite, flags=re.S)
            entier = _A_UNE_AIDE.sub(' ', entier)   # l'aide placée dans le libellé reste une aide
            libelle = _texte(entier)
        ident = re.search(r'\bid="([^"]+)"', attrs)
        libelle = libelle or (labels_for.get(ident.group(1)) if ident else '') or ''
        if not libelle:   # libellé dans la cellule de tableau ou le texte juste avant le champ (ligne de formulaire)
            prec = _texte(re.split(r'</(?:td|th|p|div|li)>|<(?:td|th|p|div|li)\b[^>]*>', avant)[-1])
            libelle = prec if 2 < len(prec) < 120 else ''
        for attr in ('aria-label', 'title', 'placeholder'):
            if not libelle:
                a = re.search(r'\b%s="([^"]*)"' % attr, attrs)
                libelle = _texte(a.group(1)) if a else ''
        section = section_de(sections, m.start())
        ancre = next((a for pos, a in reversed(ancres) if pos < m.start()), '')
        aide = aide_apres(html, fin_du_champ(html, m))
        cle = (nom, section)
        if cle in vus:
            continue
        vus.add(cle)
        out.append({'nom': nom, 'libelle': libelle[:160] or nom, 'section': section[:120], 'ancre': ancre, 'aide': _texte(aide.group(1))[:300] if aide else '',
                    'niveau': 'essentiel' if essentiel(nom) else 'avance'})
    return out


def _rendre(desk, auth, prefix, env, rubrique):
    """La rubrique telle que la page la montre (même rendu que l'inventaire), partie principale seulement."""
    from . import parametres5621 as P
    html = P.page(desk, auth, prefix, env, {'rubrique': rubrique})
    html = html.get('body', '') if isinstance(html, dict) else str(html)
    html = html.decode('utf-8', 'replace') if isinstance(html, bytes) else html
    return html[html.find('<div class="p5660-main">'):] if '<div class="p5660-main">' in html else html


def index(desk, auth, prefix, env, role):
    """Tous les réglages des rubriques visibles pour ce rôle (cache court par rôle)."""
    from . import parametres5621 as P
    cle = (role, prefix)
    with _VERROU:
        trouve = _CACHE.get(cle)
        if trouve and time.monotonic() - trouve[0] < CACHE_SECONDES:
            return trouve[1]
    out = []
    for k, libelle, _d in P.RUBRIQUES:
        if k in P.ADMIN_ONLY and role != 'administrateur':
            continue
        try:
            html = _rendre(desk, auth, prefix, env, k)
        except Exception:   # noqa: BLE001 — une rubrique en panne n'empêche pas la recherche dans les autres
            continue
        for r in releve(html):
            out.append(dict(r, rubrique=k, rubrique_libelle=libelle))
    with _VERROU:
        _CACHE[cle] = (time.monotonic(), out)
    return out


def chercher(desk, auth, prefix, env, role, q, limite=30):
    mots = [m for m in _plat(q).split() if len(m) >= 2]
    if not mots:
        raise Stop('recherche_trop_courte')
    res = []
    for r in index(desk, auth, prefix, env, role):
        champ = _plat(' '.join((r['libelle'], r['section'], r['aide'], r['nom'], r['rubrique_libelle'])))
        if all(m in champ for m in mots):
            poids = sum(3 for m in mots if m in _plat(r['libelle'])) + (1 if r['niveau'] == 'essentiel' else 0)
            res.append((poids, r))
    res.sort(key=lambda x: -x[0])
    return [dict(r, lien='%s/parametres?rubrique=%s&champ=%s#%s' % (prefix, r['rubrique'], r['nom'], r['ancre'] or ''))
            for _p, r in res[:limite]]


AIDES = Path(__file__).resolve().parent / 'data' / 'aides_reglages56122.json'
_AIDES = {}


def aides():
    """Aides rédigées pour les réglages que la page n'explique pas (clé ``rubrique|nom`` ou ``rubrique|nom|section``)."""
    if 'table' not in _AIDES:
        try:
            _AIDES['table'] = dict(json.loads(AIDES.read_text(encoding='utf-8')).get('aides') or {})
        except (OSError, ValueError):
            _AIDES['table'] = {}
    return _AIDES['table']


def ajouter_aides(html, rubrique):
    """5.6.122 (lot PT3) : place sous chaque réglage sans explication la phrase d'aide rédigée (même repérage que l'inventaire)."""
    from html import escape
    table = aides()
    if not table:
        return html
    sections = titres(html)
    ajouts, vus = [], set()
    for m in re.finditer(r'<(input|select|textarea)\b([^>]*)>', html):
        attrs = m.group(2)
        nom = re.search(r'\bname="([^"]+)"', attrs)
        if not nom or nom.group(1) in ('csrf', 'revision', 'version', 'cle', 'rubrique') or re.search(r'type="(hidden|submit|button)"', attrs):
            continue
        nom = nom.group(1)
        section = section_de(sections, m.start())[:120]
        if (nom, section) in vus:
            continue
        vus.add((nom, section))
        pos = fin_du_champ(html, m)
        if aide_apres(html, pos):
            continue
        texte = table.get('%s|%s|%s' % (rubrique, nom, re.sub(r'\d+', '#', section))) or table.get('%s|%s' % (rubrique, nom))   # compteurs du titre ignorés
        if not texte:
            continue
        avant = html[max(0, m.start() - 600):m.start()]
        ouvert = avant.rfind('<label')
        if ouvert >= 0 and '</label>' not in avant[ouvert:]:   # champ dans son libellé : l'aide après le libellé
            ferme = html.find('</label>', pos)
            if 0 <= ferme - pos < 600:
                pos = ferme + len('</label>')
        ajouts.append((pos, '<small class="hint p122-aide">%s</small>' % escape(texte)))
    for pos, morceau in sorted(ajouts, key=lambda x: -x[0]):
        html = html[:pos] + morceau + html[pos:]
    return html


def inventaire():
    try:
        return json.loads(INVENTAIRE.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {'reglages': []}


def marquer_avances(html):
    """Ajoute la classe ``p122-avance`` aux sections qui ne contiennent aucun réglage essentiel (mode « Essentiel »)."""
    morceaux = re.split(r'(?=<details\b[^>]*class="[^"]*p5621-section)', html)
    out = []
    for m in morceaux:
        if m.startswith('<details'):
            noms = [n.group(2) for n in re.finditer(r'<(?:input|select|textarea)\b([^>]*)\bname="([^"]+)"', m)
                    if not re.search(r'type="(hidden|submit|button)"', n.group(0))]
            noms = [n for n in noms if n not in ('csrf', 'revision', 'version', 'cle', 'rubrique')]
            if noms and not any(essentiel(n) for n in noms):
                m = m.replace('class="', 'class="p122-avance ', 1)
        out.append(m)
    return ''.join(out)


def bascule_html():
    return ('<div class="p122-niveau" role="group" aria-label="Réglages affichés"><span>Afficher :</span>'
            '<button type="button" class="ax-btn ghost" data-p122-niveau="essentiel" aria-pressed="false">Essentiel</button>'
            '<button type="button" class="ax-btn ghost" data-p122-niveau="tout" aria-pressed="true">Tout</button></div>')


def allowed(role, method, api):
    route = str(api or '').split('?', 1)[0]
    return method == 'GET' and role in ('administrateur', 'avocat', 'assistant') and route == PREFIXE + 'chercher'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor
    try:
        owner, role = actor(env)
        if not allowed(role, method, name):
            raise Stop('role_insuffisant')
        out = {'resultats': chercher(desk, auth, prefix, env, role, str(args.get('q') or '')[:120])}
    except Stop as erreur:
        code = str(erreur).split(':')[0]
        out = {'error': code, 'message': {'recherche_trop_courte': 'Tapez au moins deux lettres.'}.get(code, 'Recherche impossible.')}
        return {'status': '403 Forbidden' if code == 'role_insuffisant' else '400 Bad Request', 'kind': 'application/json; charset=utf-8',
                'body': json.dumps(out, ensure_ascii=False), 'headers': [('Cache-Control', 'private, no-store')]}
    return {'status': '200 OK', 'kind': 'application/json; charset=utf-8', 'body': json.dumps(out, ensure_ascii=False),
            'headers': [('Cache-Control', 'private, no-store')]}


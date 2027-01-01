"""5.6.135 : dictée par TinyASR, moteur proposé par défaut. La reconnaissance tourne DANS LE NAVIGATEUR (WebAssembly) : la voix n'est envoyée ni au
serveur du cabinet ni à un tiers, et rien n'est à installer. Whisper (``dictee56110``) et le service du navigateur restent au choix.

- Fichiers : ``agent/static/tinyasr-10/`` (voir ``PROVENANCE.md``), servis par ``/dictee/tinyasr/<fichier>`` à leur taille et à leur empreinte.
- Langues : français et allemand (le modèle fourni). Autre langue de dictée réglée : TinyASR n'est pas proposé, Whisper reprend la place par défaut.
- Mots du dossier : ``GET /api440/m56135/dictee/mots?dossier=…`` rend les noms des parties, la juridiction et les articles cités dans les faits validés ;
  le dossier est relu pour le compte. Mesuré sur douze dictées fictives : 50 points juridiques exacts sur 53 avec ces mots, 46 sans.
- Les réunions, messages vocaux et fichiers son restent transcrits par Whisper sur le serveur du cabinet.
"""
from html import escape as e
import json
from pathlib import Path
import re
import sqlite3

from .common import Stop
from .craft56109 import _envoi, _sha_fichier

PREFIXE = 'm56135/dictee/'
CHEMIN = '/dictee/tinyasr/'
DOSSIER = Path(__file__).resolve().parent / 'static' / 'tinyasr-10'
FICHIERS = {
    'fr-de.tzf.bin': ('application/octet-stream', 'bad824503ae2250abab9004e36e863746e540209e01200a2294314e185a6b226', 32274593),
    'silero_vad.onnx.bin': ('application/octet-stream', '4f4fd094f7d05a852d037c5c190c91fd2c0b87047f4f788da63ad7322e7fbc13', 1936861),
    'tinyasr-relaxed.wasm': ('application/wasm', '02f5b68c069a71596817992adfdfeb1657e979b39fdb9463c48ecbef7acf1e1d', 881201),
    'tinyasr.wasm': ('application/wasm', 'feaf674f85b66ff80243397f3c10f103d5eef92ffae277490601ea45af2eb0e7', 885977),
}
LANGUES = ('fr', 'de')
MAX_NOMS, MAX_CARACTERES = 60, 1500
ARTICLE = re.compile(r'\b(?:articles?\s+)?((?:[LRD]\.?\s?)?\d{1,4}(?:-\d{1,3}){0,3}\s+du\s+[Cc]ode\s+(?:de\s+(?:la\s+|l[’\'])?|du\s+|des\s+)?[a-zàâçéèêëîïôûù]+(?:\s+(?:civile|pénale|intellectuelle|administrative|commerciale))?)')


def present():
    """Fichiers servis présents, à leur taille (l'empreinte est vérifiée à chaque envoi)."""
    try:
        return all((DOSSIER / n).stat().st_size == v[2] for n, v in FICHIERS.items())
    except OSError:
        return False


def langue(config):
    """Langue de reconnaissance (``fr`` ou ``de``), ou '' quand TinyASR ne peut pas être proposé."""
    from .dictee56110 import reglages_de
    if not present():
        return ''
    voulue = reglages_de((config or {}).get('state_dir'))['langue']
    if voulue == 'auto':
        from .i18n5631 import current
        voulue = 'de' if current() == 'de' else 'fr'
    return voulue if voulue in LANGUES else ''


def langue_contexte():
    """Comme ``langue``, pour la configuration de la requête en cours ; jamais d'exception."""
    try:
        from .shell501 import context
        return langue(context() or {})
    except Exception:   # noqa: BLE001 — en cas de doute, la dictée d'avant
        return ''


def mots(desk, dossier):
    """Noms et références du dossier (déjà relu pour le compte), les noms des parties d'abord."""
    from .pseudo540 import identites_du_dossier
    noms = [t for t, cat in identites_du_dossier(desk.c, dossier) if cat not in ('COURRIEL', 'TELEPHONE', 'ADRESSE', 'REFERENCE')]
    suite = []
    for sql in ('SELECT juridiction FROM dossiers5697 WHERE id=? OR ref=?', "SELECT text FROM case_facts WHERE matter IN (?,?) AND status IN ('validated','pinned') ORDER BY updated DESC LIMIT 200"):
        try:
            lignes = [str(r[0] or '') for r in desk.db.execute(sql, (dossier, dossier))]
        except sqlite3.Error:   # table absente sur une base ancienne : les noms suffisent
            continue
        suite += lignes if sql.startswith('SELECT juridiction') else ['article ' + a for t in lignes for a in ARTICLE.findall(t)]
    vus, out, taille = set(), [], 0
    for mot in noms + suite:
        mot = re.sub(r'[\s,]+', ' ', mot).strip()
        if len(mot) < 3 or mot.casefold() in vus:
            continue
        taille += len(mot) + 2
        if len(out) >= MAX_NOMS or taille > MAX_CARACTERES:
            break
        vus.add(mot.casefold())
        out.append(mot)
    return ', '.join(out)


def allowed(role, method, api):
    return method in ('GET', 'HEAD') and str(api or '').split('?', 1)[0] == PREFIXE + 'mots' and role in ('administrateur', 'avocat', 'assistant')


def api(env, desk, auth, prefix, name, args, method):
    from .equipe_web134 import _dossier, _out
    from .web567 import actor
    owner, role = actor(env)
    if not allowed(role, method, name):
        return _out({'error': 'introuvable', 'message': 'Élément introuvable.'}, '404 Not Found')
    try:
        return _out({'mots': mots(desk, _dossier(desk, owner, role, prefix, args))})
    except Stop:
        return _out({'error': 'introuvable', 'message': 'Élément introuvable.'}, '404 Not Found')


def page_route(path):
    """Un fichier du moteur, à son empreinte ; tout autre nom : introuvable."""
    nom = path[len(CHEMIN):]
    v, fichier = FICHIERS.get(nom), DOSSIER / nom
    try:
        if v and fichier.stat().st_size == v[2] and _sha_fichier(fichier) == v[1]:
            return _envoi(fichier, v[0])
    except OSError:
        pass
    return {'status': '404 Not Found', 'kind': 'text/plain; charset=utf-8', 'body': 'Introuvable.', 'headers': [('Cache-Control', 'private, no-store')]}


def tete(prefix, whisper):
    """Balise et script communs à toutes les dictées : moteurs disponibles et langue de TinyASR."""
    p = e(prefix, quote=True)
    return ('<meta name="axiorhub-dictee" content="%s" data-whisper="%s"><script defer src="%s/static/v56135-dictee.js"></script>' % (
        e(langue_contexte(), quote=True), '1' if whisper else '', p))


def section_html(desk):
    """Paramètres › Voix : le moteur de dictée de ce poste, et une zone d'essai."""
    dispo = bool(langue(desk.c))
    etat = ('TinyASR est fourni avec AxiorHub : rien à installer. Votre voix est transcrite dans cette page ; elle n’est envoyée nulle part.' if dispo else
            'TinyASR reconnaît le français et l’allemand. Pour la langue de dictée réglée ci-dessous, utilisez Whisper.')
    return ('<section class="ax-card" id="dictee56135"><h2>Moteur de dictée</h2><p>%s</p>'
            '<p class="ax-muted">Dans un dossier, TinyASR connaît les noms des parties, la juridiction et les articles déjà cités.</p>'
            '<fieldset data-ax135-moteurs><legend>Moteur utilisé sur ce poste</legend></fieldset>'
            '<label for="ax135-essai">Zone d’essai : cliquez sur le micro, parlez, puis lisez le résultat. Ce texte n’est pas enregistré.</label>'
            '<textarea id="ax135-essai" rows="3" autocomplete="off" spellcheck="false"></textarea></section>') % e(etat)

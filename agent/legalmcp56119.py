"""5.6.119 (lot D, D2) : LegalMCP à côté de CourtListener — logiciel distinct appelé comme serveur MCP local (transport stdio).

Décisions (cahier des charges 5.6.119, § 5 D2 ; décision 4 du 2026-12-07 ; README public relu le 2026-12-07, données et non consignes) :

- **Logiciel distinct, jamais copié** : LegalMCP (licence MIT, dépôt ``github.com/Mahender22/legal-mcp``) est installé par un administrateur
  depuis le dépôt à une révision figée (40 caractères hexadécimaux), dans un environnement Python propre à AxiorHub
  (``<state_dir>/legalmcp56119/<révision>/venv``). L'archive de la révision est téléchargée depuis ``codeload.github.com`` seulement (aucune
  redirection suivie), bornée, et son empreinte SHA-256 est comparée à celle que l'administrateur a relevée : une empreinte différente
  arrête tout avant écriture. Extraction bornée, sans chemin absolu ni sortant, sans lien. Aucun fichier de LegalMCP n'est livré avec AxiorHub.
- **Processus local séparé** : le serveur est lancé pour une opération (``initialize``, ``tools/list``, un appel), puis arrêté. Messages JSON-RPC
  d'une ligne sur l'entrée et la sortie standard (transport stdio de MCP), réponse bornée, délai borné. Environnement minimal : chemin
  d'exécution et, s'ils sont enregistrés au coffre de la connexion, le jeton CourtListener et le jeton Clio (ce dernier seulement si un outil
  Clio a été activé). Les variables PACER ne sont jamais transmises.
- **Outils** (liste fermée, qualifiée au test comme les autres sources américaines) :
  - CourtListener (8 outils) : doublon assumé de l'adaptateur CourtListener existant, qui reste la voie par défaut ; AxiorHub n'appelle que
    ``search_case_law`` et ``get_case_details`` ; les décisions sont dédoublonnées (même identifiant de cluster CourtListener ou, à
    défaut, même citation normalisée) ;
  - Clio (7 outils, compte du cabinet) : désactivés tant qu'un administrateur ne les a pas activés un par un ;
  - PACER (3 outils, payants à la page) : **désactivés jusqu'à un essai réel encadré** (décision 4 du 2026-12-07) ; aucune activation possible
    dans cette version. Le coût estimé (0,10 USD par page, 3 USD au plus par document) est calculé et affiché, et serait inscrit au journal.
- **Mêmes règles que les autres sources américaines** : question anonymisée, jamais en mode local strict (relu avant le lancement du
  processus, dans le service ET dans le transport), politique des données (``data_policy5689.exiger``) au plus près de l'appel, journal des
  appels (``sources_us56117_appels``) et des échanges de la mission (``echanges56118.ouvrir``), jamais mêlé à une recherche française
  ordinaire, citation « à vérifier » tant que le texte officiel n'a pas été relu.

Limites : aucun essai réel. LegalMCP n'a été ni installé ni exécuté pendant le développement ; tout est essayé contre un faux serveur MCP
stdio local. Restent à relever lors de l'essai encadré : l'empreinte de l'archive de la révision retenue, la forme exacte des réponses de
``search_case_law`` et ``get_case_details``, et le comportement de PACER.
"""
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import queue
import re
import subprocess
import sys
import tarfile
import threading
import uuid

from .common import Stop

P_LEGALMCP = 'us_legalmcp'
DEPOT = 'https://github.com/Mahender22/legal-mcp'
HOTE_ARCHIVE = 'codeload.github.com'
ARCHIVE = 'https://codeload.github.com/Mahender22/legal-mcp/tar.gz/%s'
REVISION_PROPOSEE = '0850cdd33b2f68d8b672c093e583c1da32890ee7'   # dernière révision publiée relevée le 2026-12-07 (à qualifier)
LICENCE = 'MIT'
DOSSIER = 'legalmcp56119'
MAX_ARCHIVE = 20_000_000
MAX_EXTRAIT = 80_000_000
MAX_FICHIERS = 4000
MAX_LIGNE = 4_000_000
DELAI = 60
PRESTATAIRES = (('github_codeload', 'GitHub (archive de LegalMCP)', HOTE_ARCHIVE), ('pypi', 'Index des paquets Python (dépendances de LegalMCP)', 'pypi.org'),
                ('pypi_fichiers', 'Fichiers des paquets Python', 'files.pythonhosted.org'))
OUTILS_CL = ('search_case_law', 'get_case_details', 'get_case_record', 'find_citing_cases', 'find_cited_cases', 'parse_legal_citations',
             'list_available_courts', 'list_reporter_abbreviations')
OUTILS_CLIO = ('search_clients', 'search_matters', 'get_matter_details', 'get_time_entries', 'get_matter_tasks', 'get_matter_documents', 'get_calendar')
OUTILS_PACER = ('search_federal_cases', 'get_federal_case', 'get_court_filings')
LIBELLES_CLIO = {'search_clients': 'Rechercher des contacts Clio', 'search_matters': 'Rechercher des affaires Clio',
                 'get_matter_details': 'Lire une affaire Clio', 'get_time_entries': 'Lire les temps passés (Clio)',
                 'get_matter_tasks': 'Lire les tâches d’une affaire (Clio)', 'get_matter_documents': 'Lister les documents d’une affaire (Clio)',
                 'get_calendar': 'Lire l’agenda Clio'}
LIBELLES_PACER = {'search_federal_cases': 'Rechercher une affaire fédérale (PACER)', 'get_federal_case': 'Lire une affaire fédérale (PACER)',
                  'get_court_filings': 'Lire les pièces d’une affaire (PACER, payant à la page)'}
# capacité → outils (liste fermée : seuls ces outils CourtListener sont appelés par AxiorHub)
ATTENDUS = {'decisions.rechercher': ('search_case_law',), 'decisions.lire': ('get_case_details',)}
PACER_PAR_PAGE, PACER_PLAFOND_DOCUMENT = 0.10, 3.00
MESSAGES = {
    'legalmcp_non_installe': 'LegalMCP n’est pas installé : un administrateur l’installe dans Paramètres › Connexions API (révision figée, empreinte contrôlée).',
    'revision_invalide': 'Révision invalide : indiquez l’identifiant complet de la révision (40 caractères hexadécimaux).',
    'empreinte_invalide': 'Empreinte invalide : indiquez l’empreinte SHA-256 de l’archive (64 caractères hexadécimaux).',
    'empreinte_archive_differente': 'L’archive téléchargée n’a pas l’empreinte attendue : rien n’a été installé.',
    'archive_trop_volumineuse': 'Archive trop volumineuse : rien n’a été installé.',
    'archive_invalide': 'Archive illisible ou de forme inattendue : rien n’a été installé.',
    'archive_chemin_refuse': 'Archive refusée : elle contient un chemin sortant ou un lien.',
    'installation_echouee': 'L’installation de LegalMCP a échoué : l’installation précédente reste en place.',
    'legalmcp_injoignable': 'LegalMCP n’a pas répondu (processus local arrêté ou trop lent).',
    'legalmcp_reponse_invalide': 'LegalMCP a renvoyé une réponse illisible : rien n’est repris.',
    'pacer_essai_encadre': 'Outils PACER désactivés jusqu’à un essai réel encadré (décision du 2026-12-07) : aucun appel PACER n’est possible.',
    'outil_clio_desactive': 'Cet outil Clio n’est pas activé : un administrateur l’active, outil par outil.',
    'outil_legalmcp_inconnu': 'Outil de LegalMCP non prévu par AxiorHub : il n’est jamais appelé.',
    'jeton_clio_requis': 'Enregistrez le jeton Clio du cabinet dans la connexion LegalMCP avant d’activer un outil Clio.',
}


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _sha(raw):
    return hashlib.sha256(raw).hexdigest()


# ------------------------------------------------------------------------------------------------ installation (administrateur)
def _racine(desk):
    return Path(desk.c['state_dir']) / DOSSIER


def installation(desk):
    """Installation désignée (``installation.json``) : révision, empreinte, date, auteur ; ``None`` si rien n'est installé."""
    try:
        info = json.loads((_racine(desk) / 'installation.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return None
    if not isinstance(info, dict) or not re.fullmatch(r'[0-9a-f]{40}', str(info.get('revision') or '')):
        return None
    return info


def _executable_venv(venv, nom):
    return venv / ('Scripts' if os.name == 'nt' else 'bin') / (nom + ('.exe' if os.name == 'nt' else ''))


LANCEUR = None   # essais : fonction (installation) → commande du faux serveur ; jamais réglée par une donnée reçue


def commande(desk):
    """Commande du serveur, calculée depuis la révision installée (jamais lue comme texte libre)."""
    info = installation(desk)
    if info is None:
        raise Stop('legalmcp_non_installe')
    if LANCEUR is not None:
        return list(LANCEUR(info))
    script = _executable_venv(_racine(desk) / info['revision'] / 'venv', 'legal-mcp')
    if not script.is_file():
        raise Stop('legalmcp_non_installe')
    return [str(script)]


def _extraire(raw, cible):
    """Archive tar.gz bornée : fichiers et dossiers seulement, aucun chemin absolu ni sortant, aucun lien."""
    try:
        archive = tarfile.open(fileobj=io.BytesIO(raw), mode='r:gz')
        membres = archive.getmembers()
    except (tarfile.TarError, OSError, EOFError):
        raise Stop('archive_invalide') from None
    if len(membres) > MAX_FICHIERS:
        raise Stop('archive_trop_volumineuse')
    total = 0
    cible = Path(cible)
    for m in membres:
        nom = m.name.replace('\\', '/')
        parties = PurePosixPath(nom).parts
        if nom.startswith('/') or re.match(r'^[A-Za-z]:', nom) or '..' in parties or not (m.isfile() or m.isdir()):
            raise Stop('archive_chemin_refuse')
        total += max(0, m.size)
        if total > MAX_EXTRAIT:
            raise Stop('archive_trop_volumineuse')
    for m in membres:
        chemin = cible.joinpath(*PurePosixPath(m.name.replace('\\', '/')).parts)
        if m.isdir():
            chemin.mkdir(parents=True, exist_ok=True)
            continue
        chemin.parent.mkdir(parents=True, exist_ok=True)
        flux = archive.extractfile(m)
        donnees = flux.read(m.size + 1) if flux is not None else b''
        if len(donnees) != m.size:
            raise Stop('archive_invalide')
        chemin.write_bytes(donnees)
    racines = [p for p in cible.iterdir() if p.is_dir()]
    if len(racines) != 1 or not (racines[0] / 'pyproject.toml').is_file():
        raise Stop('archive_invalide')
    return racines[0]


def _telecharger(url, maximum):
    from urllib.parse import urlsplit
    from .common import HTTP
    p = urlsplit(url)
    if p.scheme != 'https' or p.hostname != HOTE_ARCHIVE:
        raise Stop('source_non_officielle')
    client = HTTP('https://' + HOTE_ARCHIVE, timeout=120)
    return client.request('GET', url, None, {'Accept': 'application/gzip, application/octet-stream'}, maximum)


def _executer(cmd, cwd):
    return subprocess.run(cmd, cwd=str(cwd), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=1800, check=False).returncode


def inscrire_prestataires(desk, acteur):
    """Hôtes de l'installation inscrits au registre des prestataires s'ils n'y sont pas (non admis : jamais un accès élargi ici)."""
    try:
        from .data_policy5689 import _ouvrir, enregistrer_prestataire
        db = _ouvrir(desk.c['state_dir'])
        try:
            connus = {r['id'] for r in db.execute('SELECT id FROM prestataires5689').fetchall()}
        finally:
            db.close()
        for ident, nom, hote in PRESTATAIRES:
            if ident not in connus:
                enregistrer_prestataire(desk, {'id': ident, 'nom': nom, 'hote': hote, 'nature': 'logiciel', 'public': True, 'admis': False,
                                               'finalites': ['installation_legalmcp'], 'categories': []}, acteur)
    except Exception:   # noqa: BLE001 — registre indisponible : la politique de sortie décide seule
        pass


def installer(desk, acteur, role, revision, empreinte, telecharger=None, executer=None):
    """Installation par un administrateur : révision figée, empreinte contrôlée AVANT toute écriture, environnement Python propre.
    En cas d'échec, l'installation précédente reste désignée."""
    from .data_policy5689 import exiger
    from .sources_us56117 import local_strict
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    revision, empreinte = str(revision or '').strip().lower(), str(empreinte or '').strip().lower()
    if not re.fullmatch(r'[0-9a-f]{40}', revision):
        raise Stop('revision_invalide')
    if not re.fullmatch(r'[0-9a-f]{64}', empreinte):
        raise Stop('empreinte_invalide')
    if local_strict(desk):
        raise Stop('mode_local_strict')
    inscrire_prestataires(desk, acteur)
    for hote in (HOTE_ARCHIVE, 'pypi.org', 'files.pythonhosted.org'):
        exiger(desk.c, 'mise_a_jour', hote, finalite='installation_legalmcp', acteur=acteur, role=role)
    try:
        raw = bytes((telecharger or _telecharger)(ARCHIVE % revision, MAX_ARCHIVE + 1))
    except Stop:
        raise
    except Exception:   # noqa: BLE001 — délai, coupure : rien n'est écrit
        raise Stop('installation_echouee') from None
    if len(raw) > MAX_ARCHIVE:
        raise Stop('archive_trop_volumineuse')
    if _sha(raw) != empreinte:
        desk.audit('legalmcp56119_empreinte_differente', {'revision': revision, 'par': acteur})
        raise Stop('empreinte_archive_differente')
    racine = _racine(desk)
    dossier = racine / revision
    temporaire = racine / ('prepa-%s' % uuid.uuid4().hex)
    try:
        temporaire.mkdir(parents=True)
        source = _extraire(raw, temporaire / 'src')
        venv = temporaire / 'venv'
        executer = executer or _executer
        if executer([sys.executable, '-m', 'venv', str(venv)], temporaire) != 0:
            raise Stop('installation_echouee')
        python = _executable_venv(venv, 'python')
        if executer([str(python), '-m', 'pip', 'install', '--disable-pip-version-check', '--no-input', str(source)], temporaire) != 0:
            raise Stop('installation_echouee')
        if dossier.exists():
            import shutil
            shutil.rmtree(dossier, ignore_errors=True)
        os.replace(temporaire, dossier)
    except Stop:
        import shutil
        shutil.rmtree(temporaire, ignore_errors=True)
        raise
    except Exception:   # noqa: BLE001 — disque, processus : l'installation précédente reste désignée
        import shutil
        shutil.rmtree(temporaire, ignore_errors=True)
        raise Stop('installation_echouee') from None
    info = {'revision': revision, 'empreinte': empreinte, 'le': _now(), 'par': str(acteur)[:120], 'depot': DEPOT, 'licence': LICENCE}
    fichier = racine / ('installation-%s.json' % uuid.uuid4().hex)
    fichier.write_text(json.dumps(info, ensure_ascii=False), encoding='utf-8')
    os.replace(fichier, racine / 'installation.json')
    desk.audit('legalmcp56119_installe', {'revision': revision, 'empreinte': empreinte[:16], 'par': acteur})
    return info


# ------------------------------------------------------------------------------------------------ transport MCP stdio
def _environnement(jetons):
    """Environnement minimal du processus : chemin d'exécution, dossiers système, jetons choisis ; jamais PACER ni les variables du serveur."""
    env = {k: os.environ[k] for k in ('PATH', 'SYSTEMROOT', 'SystemRoot', 'TEMP', 'TMP', 'LANG') if k in os.environ}
    env['PYTHONIOENCODING'] = 'utf-8'
    for k, v in (jetons or {}).items():
        if k in ('COURTLISTENER_TOKEN', 'CLIO_TOKEN') and v and not re.search(r'[\s\x00-\x1f]', v):
            env[k] = v
    return env


class TransportStdio:
    """Fonction d'appel ``(item, méthode, paramètres)`` attendue par ``mcp5614.CallSession``, au-dessus d'un processus local : une ligne
    JSON-RPC par message ; notifications et messages non corrélés ignorés ; délai et taille bornés."""

    def __init__(self, cmd, jetons=None, garde=None, delai=DELAI):
        self.cmd, self.garde, self.delai = list(cmd), garde, delai
        self.jetons = dict(jetons or {})
        self.proc, self._lignes, self._id = None, queue.Queue(), 0

    def _demarrer(self):
        if self.garde is not None:
            self.garde()
        try:
            self.proc = subprocess.Popen(self.cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                         env=_environnement(self.jetons), cwd=str(Path(self.cmd[0]).parent) if Path(self.cmd[0]).is_absolute() else None)
        except OSError:
            raise Stop('legalmcp_injoignable') from None

        def lire(flux, file):
            try:
                for ligne in iter(lambda: flux.readline(MAX_LIGNE + 1), b''):
                    file.put(ligne)
            except (OSError, ValueError):
                pass
            file.put(None)
        threading.Thread(target=lire, args=(self.proc.stdout, self._lignes), daemon=True).start()

    def _envoyer(self, message):
        if self.proc is None:
            self._demarrer()
        try:
            self.proc.stdin.write(json.dumps(message, ensure_ascii=False).encode('utf-8') + b'\n')
            self.proc.stdin.flush()
        except (OSError, ValueError):
            raise Stop('legalmcp_injoignable') from None

    def _reponse(self, ident):
        import time
        fin = time.monotonic() + self.delai
        while True:
            reste = fin - time.monotonic()
            if reste <= 0:
                raise Stop('legalmcp_injoignable')
            try:
                ligne = self._lignes.get(timeout=reste)
            except queue.Empty:
                raise Stop('legalmcp_injoignable') from None
            if ligne is None:
                raise Stop('legalmcp_injoignable')
            if len(ligne) > MAX_LIGNE:
                raise Stop('legalmcp_reponse_invalide')
            try:
                m = json.loads(ligne.decode('utf-8'))
            except (ValueError, UnicodeError):
                continue      # texte de démarrage éventuel sur la sortie : jamais une réponse
            if isinstance(m, dict) and m.get('jsonrpc') == '2.0' and m.get('id') == ident and ('result' in m or 'error' in m):
                return m

    def appel(self, item, methode, params):
        self._id += 1
        self._envoyer({'jsonrpc': '2.0', 'id': self._id, 'method': methode, 'params': params or {}})
        rep = self._reponse(self._id)
        if rep.get('error') is not None:
            err = rep['error'] if isinstance(rep['error'], dict) else {}
            raise Stop('erreur_mcp_distante:' + str(err.get('code', ''))[:12])
        if methode == 'initialize':
            self._envoyer({'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        res = rep.get('result')
        return res if isinstance(res, dict) else {}

    def fermer(self):
        if self.proc is None:
            return
        try:
            self.proc.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                pass
        for flux in (self.proc.stdout,):
            try:
                flux.close()
            except (OSError, ValueError):
                pass


# ------------------------------------------------------------------------------------------------ outils : activation, PACER, coût
def reglages(desk):
    from .sources_us56117 import reglages as reglages_us
    r = reglages_us(desk).get('legalmcp')
    r = dict(r) if isinstance(r, dict) else {}
    r.setdefault('outils', {})
    return r


def outil_actif(desk, nom):
    return bool(reglages(desk)['outils'].get(nom, {}).get('actif'))


def activer_outil(desk, acteur, role, nom, on):
    """Clio : activation outil par outil par un administrateur ; PACER : refus (essai réel encadré à venir) ; CourtListener : non réglable."""
    from .sources_us56117 import _ecrire_reglages, _connexion, reglages as reglages_us
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    on = bool(on)
    if nom in OUTILS_PACER:
        if on:
            raise Stop('pacer_essai_encadre')
    elif nom not in OUTILS_CLIO:
        raise Stop('outil_legalmcp_inconnu')
    if on:
        row = _connexion(desk, P_LEGALMCP)
        if row is None or 'clio_token' not in json.loads(row['secrets_json'] or '{}'):
            raise Stop('jeton_clio_requis')
    r = reglages_us(desk)
    lm = reglages(desk)
    lm['outils'] = {**lm['outils'], nom: {'actif': on, 'par': str(acteur)[:120], 'le': _now()}}
    r['legalmcp'] = lm
    _ecrire_reglages(desk, r)
    desk.audit('legalmcp56119_outil_' + ('active' if on else 'desactive'), {'outil': nom, 'par': acteur})
    return lm


def exiger_outil(desk, nom):
    """Contrôle de chaque appel d'outil : PACER toujours refusé ; Clio seulement s'il est activé ; CourtListener : les deux outils prévus."""
    if nom in OUTILS_PACER:
        raise Stop('pacer_essai_encadre')
    if nom in OUTILS_CLIO:
        if not outil_actif(desk, nom):
            raise Stop('outil_clio_desactive')
        return nom
    if nom not in {n for v in ATTENDUS.values() for n in v}:
        raise Stop('outil_legalmcp_inconnu')
    return nom


def cout_pacer(pages):
    """Coût estimé d'un document PACER (USD) : 0,10 par page, 3,00 au plus par document ; affiché avant tout appel."""
    try:
        n = max(0, int(pages))
    except (TypeError, ValueError):
        n = 0
    return round(min(n * PACER_PAR_PAGE, PACER_PLAFOND_DOCUMENT), 2)


# ------------------------------------------------------------------------------------------------ normalisation et dédoublonnage
def citation_normalisee(texte):
    """« 1 U.S. 1 » et « 1 US 1 » donnent la même clé : majuscules, points retirés, espaces réduits."""
    return re.sub(r'\s+', ' ', re.sub(r'[.,]', '', str(texte or '').upper())).strip()


def cles(decision):
    """Clés d'une décision : identifiant de cluster CourtListener et citation normalisée (la première référence)."""
    out = []
    cid = str(decision.get('cluster_id') or '').strip()
    ident = str(decision.get('id') or '')
    if re.fullmatch(r'[0-9]{1,12}', cid):
        out.append('cluster:' + cid)
    elif re.fullmatch(r'cluster:[0-9]{1,12}', ident):
        out.append(ident)
    ref = citation_normalisee((decision.get('reference') or '').split(';')[0])
    if ref:
        out.append('citation:' + ref)
    return out


def dedoublonner(*listes):
    """Ordre des listes = priorité (adaptateur CourtListener d'abord) ; une décision déjà vue (même cluster, ou même citation
    normalisée) n'est pas reprise : seule sa provenance est ajoutée."""
    out, index = [], {}
    for liste in listes:
        for d in liste or ():
            if not isinstance(d, dict):
                continue
            ks = cles(d)
            vue = next((index[k] for k in ks if k in index), None)
            if vue is not None:
                deja = out[vue]
                deja['aussi_par'] = sorted(set(deja.get('aussi_par') or []) | {str(d.get('fournisseur') or '')} - {''})
                continue
            for k in ks:
                index[k] = len(out)
            out.append(dict(d))
    return out


def decision(r):
    """Un résultat de ``search_case_law`` → décision normalisée (même normalisation que CourtListener), marquée « à vérifier »."""
    from .sources_us56117 import decision_recherche
    if not isinstance(r, dict):
        return None
    brut = dict(r)
    if not brut.get('absolute_url') and isinstance(brut.get('url'), str):
        brut['absolute_url'] = brut['url'].replace('https://www.courtlistener.com', '')
    d = decision_recherche(brut, 'legalmcp')
    if d is None:
        return None
    d.update({'fournisseur': 'LegalMCP (CourtListener)', 'citation_statut': 'a_verifier',
              'citation_libelle': 'À vérifier : texte officiel non relu'})
    return d

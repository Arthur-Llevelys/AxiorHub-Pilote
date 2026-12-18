"""5.6.123 : serveur Chatterbox de « Ma voix » installé par boutons sur le poste (Windows, Ubuntu, macOS Apple Silicon).

Demande de l'avocat (2026-12-16) : l'installation manuelle (Docker Desktop, ou Python 3.11 avec uv, puis le serveur, puis le port 4123)
était trop compliquée. Trois boutons, dans le dossier d'AxiorHub, sans Docker, sans Git, sans droit d'administrateur du système :

1. « Préparer l'installation » (administrateur) : récapitulatif (sources, versions figées, empreintes, taille, espace libre, carte
   graphique NVIDIA trouvée ou non, licences, filigrane) ; rien n'est téléchargé à cette étape ;
2. « Installer » (travail de fond ``JOB``) : trois archives téléchargées depuis GitHub seulement, chacune gardée si son empreinte SHA-256 est
   celle d'AxiorHub :
     - ``uv`` (outil officiel d'Astral, licence MIT/Apache-2.0), version figée ``UV_VERSION`` ;
     - ``chatterbox-tts-api`` (serveur, AGPL-3.0, travisvn), révision figée ``SERVEUR_REVISION`` ;
     - ``chatterbox-multilingual`` (moteur multilingue, MIT, travisvn d'après Resemble AI), révision figée ``MOTEUR_REVISION`` ;
   le projet est raccordé au moteur extrait (aucune dépendance Git), puis ``uv sync`` installe Python 3.11 et les bibliothèques
   (PyTorch avec CUDA si une carte NVIDIA est présente) dans le dossier d'AxiorHub (``UV_PYTHON_INSTALL_DIR``, ``UV_CACHE_DIR``) ;
3. « Démarrer » : le serveur écoute sur 127.0.0.1 seulement (port ``PORT`` ou suivant libre) ; AxiorHub le relance au démarrage du poste
   tant qu'il est voulu en marche (au plus ``RELANCES_MAX`` relances en 10 minutes) ; « Arrêter » le coupe.
Le premier démarrage télécharge le modèle depuis Hugging Face (plusieurs gigaoctets) : la page le dit.

Les sorties passent par la politique du cabinet (``sortie_permise``) et le journal des envois (``passerelle5689.presenter``). Les essais
remplacent ``OUVRIR``, ``EXECUTER`` et ``LANCER`` : aucun téléchargement ni programme réel.
"""
from datetime import datetime, timezone
from html import escape as e
import hashlib
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tarfile
import time
import urllib.parse
import urllib.request
import zipfile

from .common import Stop

JOB = 'chatterbox_poste56123'
REGLAGE = 'chatterbox56123:poste'
PREFIXE = 'm56123/chatterbox/'
PORT = 4123
PORT_FIN = 4140
PORTS_EXCLUS = frozenset((8795, 8797, 8799))
RELANCES_MAX = 5
DUREE_SYNC = 3 * 3600
ESPACE_CPU = 6_000_000_000            # Python, PyTorch (processeur), bibliothèques, modèle multilingue
ESPACE_GPU = 12_000_000_000           # PyTorch CUDA en plus

UV_VERSION = '0.13.16'
UV = {   # archives officielles d'Astral (GitHub, version figée) : (nom, taille, sha256, exécutable dans l'archive)
    'windows-x64': ('uv-x86_64-pc-windows-msvc.zip', 16127513, '340717c4fb84fe07e4ffe8fa44c2108626992f7a0c8607dfe780ff7cb915c351', 'uv.exe'),
    'linux-x64': ('uv-x86_64-unknown-linux-gnu.tar.gz', 17744272, '26978cb79bfc8ce241cbe9d991003bd83a261c4e585d54c8a02901ee4783f806', 'uv'),
    'macos-arm64': ('uv-aarch64-apple-darwin.tar.gz', 15120799, '6705a3fdf9d789910aeb02bcd0b5aa865c62e7a524c5ef997599f263d98ec94c', 'uv'),
}
UV_URL = 'https://github.com/astral-sh/uv/releases/download/%s/%%s' % UV_VERSION
SERVEUR_REVISION = 'a5f466128e4baa8e4cceb3bba9b7ca9de6f7ec6b'
SERVEUR = ('https://codeload.github.com/travisvn/chatterbox-tts-api/zip/%s' % SERVEUR_REVISION, 545117,
           'fba057475e9bcc9e5422eb84abf0df52ca20b0ea7dd4a602bc3ccb77e583a144')
MOTEUR_REVISION = 'c33cc0286ad166f14dd143c02c2a1c3309ab4727'
MOTEUR = ('https://codeload.github.com/travisvn/chatterbox-multilingual/zip/%s' % MOTEUR_REVISION, 838898,
          'd2600e583e7e9fd567e5be051cde24f1d523d1e93c30952a0170cdf85d71d6ed')
DEPENDANCE_GIT = '"chatterbox-tts @ git+https://github.com/travisvn/chatterbox-multilingual.git@exp",'
# 5.6.124 : le filigrane de Chatterbox (paquet resemble-perth) importe ``pkg_resources``, retiré de setuptools à partir de la version 81 ;
# sans lui, le filigrane vaut None et le modèle ne se charge pas (« 'NoneType' object is not callable », resemble-ai/chatterbox#588) :
# le serveur répond, mais refuse toute voix autre que l'anglais. setuptools est donc figé sous 81 dans le projet du serveur.
SETUPTOOLS = '"setuptools>=69,<81",'
HOTES_ARCHIVES = ('github.com', 'codeload.github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com')
HOTES_SORTIE = ('github.com', 'pypi.org', 'files.pythonhosted.org', 'download.pytorch.org', 'huggingface.co')
TORCH_CUDA = 'https://download.pytorch.org/whl/cu124'
PLATEFORMES = tuple(UV)
MESSAGES = {
    'chatterbox_poste_seulement_poste': 'L’installation par boutons se fait sur un poste. Sur le serveur, installez Chatterbox à part '
                                        '(voir le guide Ma voix).',
    'chatterbox_poste_plateforme': 'Ce système n’est pas pris en charge par l’installation automatique (Windows 64 bits, Ubuntu 64 bits '
                                   'ou Mac Apple Silicon).',
    'chatterbox_poste_preparer_dabord': 'Préparez d’abord l’installation pour voir le récapitulatif.',
    'chatterbox_poste_recapitulatif_perime': 'Le récapitulatif a changé : préparez de nouveau l’installation.',
    'chatterbox_poste_espace': 'Espace disque insuffisant pour installer Chatterbox.',
    'chatterbox_poste_en_cours': 'Une installation de Chatterbox est déjà en cours.',
    'chatterbox_poste_hote_refuse': 'Adresse de téléchargement refusée : seules les sources figées d’AxiorHub sont admises.',
    'chatterbox_poste_empreinte': 'Fichier téléchargé différent de la version vérifiée par AxiorHub : il a été écarté.',
    'chatterbox_poste_archive': 'Archive inattendue : installation interrompue, rien n’a été lancé.',
    'chatterbox_poste_non_installe': 'Chatterbox n’est pas encore installé sur ce poste.',
    'chatterbox_poste_aucun_port': 'Aucun port libre entre 4123 et 4140 pour le serveur Chatterbox.',
    'chatterbox_poste_sync': 'L’installation des bibliothèques de Chatterbox a échoué : voir le journal d’installation.',
}

OUVRIR = None     # essais : (url) -> octets
EXECUTER = None   # essais : (argv, env, cwd, delai) -> (code, sortie)
LANCER = None     # essais : (argv, env, cwd, journal) -> objet processus (pid, poll())


def message(code):
    if code in MESSAGES:
        return MESSAGES[code]
    from .erreurs5634 import explain
    return explain(code)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


# ================================================================================================ dossiers et réglage
def racine(state_dir):
    return Path(state_dir) / 'chatterbox56123'


def _projet(state_dir):
    return racine(state_dir) / 'serveur'


def _uv(state_dir, plat):
    return racine(state_dir) / 'uv' / UV[plat][3]


def reglage(desk):
    r = desk.settings(REGLAGE, {})
    return r if isinstance(r, dict) else {}


def _poser(desk, **champs):
    r = reglage(desk)
    r.update(champs)
    desk.setting(REGLAGE, r)
    return r


def _lire_etat(state_dir):
    """État lu sans base (surveillance du poste) : ``installation.json`` dans le dossier de Chatterbox."""
    try:
        return json.loads((racine(state_dir) / 'installation.json').read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def _ecrire_etat(state_dir, **champs):
    etat = _lire_etat(state_dir)
    etat.update(champs)
    racine(state_dir).mkdir(parents=True, exist_ok=True)
    from .common import private_json
    private_json(racine(state_dir) / 'installation.json', etat)
    return etat


def _journal(state_dir, texte):
    try:
        d = racine(state_dir) / 'journal'
        d.mkdir(parents=True, exist_ok=True)
        with open(d / 'installation.log', 'a', encoding='utf-8') as f:
            f.write('%s %s\n' % (_now(), str(texte)[:2000]))
    except OSError:
        pass


def journal(state_dir, lignes=30):
    try:
        texte = (racine(state_dir) / 'journal' / 'installation.log').read_text(encoding='utf-8', errors='replace')
    except OSError:
        return ''
    return '\n'.join(texte.splitlines()[-lignes:])


def url_locale(state_dir):
    """Adresse du serveur installé par AxiorHub sur ce poste (``Ma voix`` s'en sert si aucun serveur n'est réglé), sinon ''."""
    if not state_dir or not installe(state_dir):
        return ''
    return 'http://127.0.0.1:%d' % int(_lire_etat(state_dir).get('port') or PORT)


def installe(state_dir):
    etat = _lire_etat(state_dir)
    plat = etat.get('plateforme')
    return bool(etat.get('installe') and plat in UV and _uv(state_dir, plat).is_file() and (_projet(state_dir) / 'pyproject.toml').is_file())


# ================================================================================================ contrôles
def plateforme():
    import platform
    sysname, machine = platform.system(), platform.machine().lower()
    if sysname == 'Windows' and machine in ('amd64', 'x86_64'):
        return 'windows-x64'
    if sysname == 'Linux' and machine in ('x86_64', 'amd64'):
        return 'linux-x64'
    if sysname == 'Darwin' and machine in ('arm64', 'aarch64'):
        return 'macos-arm64'
    return ''


def nvidia():
    """Carte NVIDIA présente : ``nvidia-smi`` trouvé (installé avec le pilote). Lu sans lancer de programme."""
    return bool(shutil.which('nvidia-smi'))


def _admin(role):
    if role != 'administrateur':
        raise Stop('role_insuffisant')


def _poste(desk):
    from .moteur56118 import version_installation
    if version_installation(desk.c) == 'serveur':
        raise Stop('chatterbox_poste_seulement_poste')


def sortie_permise(desk):
    """(permis, code) : mode local strict → hôtes admis au registre ; puis politique de sortie du cabinet (finalité « installation »)."""
    from .selection_sources5697 import local_strict
    if local_strict(desk):
        try:
            from .passerelle5689 import _admis
            if not set(HOTES_SORTIE) <= _admis(desk.c.get('state_dir'))[0]:
                return False, 'telechargement_local_strict'
        except Exception:   # noqa: BLE001 — registre illisible : refus
            return False, 'telechargement_local_strict'
    try:
        from .data_policy5689 import exiger
        for h in HOTES_SORTIE:
            exiger(desk.c, 'mise_a_jour', h, finalite='installation_voix_poste', local=False)
    except Stop as ex:
        return False, str(ex).split(':')[0]
    return True, ''


def _espace_libre(chemin):
    try:
        chemin.mkdir(parents=True, exist_ok=True)
        return shutil.disk_usage(chemin).free
    except OSError:
        return 0


def port_libre(port):
    import socket
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(('127.0.0.1', port))
            return True
        except OSError:
            return False


def port_choisi(occupe=None):
    occupe = occupe or (lambda p: not port_libre(p))
    for p in range(PORT, PORT_FIN + 1):
        if p not in PORTS_EXCLUS and not occupe(p):
            return p
    raise Stop('chatterbox_poste_aucun_port')


# ================================================================================================ 1. préparer
def recapitulatif(desk):
    plat = plateforme()
    gpu = nvidia() if plat in ('windows-x64', 'linux-x64') else False
    return {'plateforme': plat, 'uv': UV_VERSION, 'uv_archive': UV[plat][0] if plat in UV else '', 'serveur': SERVEUR_REVISION,
            'moteur': MOTEUR_REVISION, 'gpu': gpu, 'espace_requis': ESPACE_GPU if gpu else ESPACE_CPU,
            'espace_libre': _espace_libre(racine(desk.c['state_dir'])), 'port': PORT}


def preparer(desk, owner, role):
    _admin(role)
    _poste(desk)
    permis, code = sortie_permise(desk)
    if not permis:
        raise Stop(code)
    recap = recapitulatif(desk)
    if recap['plateforme'] not in UV:
        raise Stop('chatterbox_poste_plateforme')
    recap.update(le=_now(), par=str(owner)[:120], jeton=secrets.token_hex(8))
    _poser(desk, recapitulatif=recap)
    desk.audit('chatterbox56123_preparation', {'plateforme': recap['plateforme'], 'gpu': recap['gpu'], 'par': str(owner)[:80]})
    return {'ok': True, 'recapitulatif': recap, 'message': 'Récapitulatif prêt : vérifiez-le, puis « Installer ».'}


# ================================================================================================ 2. installer (travail de fond)
def _en_cours(desk):
    return desk.db.execute("SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended','cancel_requested') ORDER BY id DESC LIMIT 1",
                           (JOB,)).fetchone()


def demander(desk, owner, role, data):
    _admin(role)
    _poste(desk)
    recap = reglage(desk).get('recapitulatif') or {}
    if not recap.get('jeton'):
        raise Stop('chatterbox_poste_preparer_dabord')
    if str(data.get('jeton') or '') != recap['jeton']:
        raise Stop('chatterbox_poste_recapitulatif_perime')
    if recap['espace_libre'] < recap['espace_requis']:
        raise Stop('chatterbox_poste_espace')
    permis, code = sortie_permise(desk)
    if not permis:
        raise Stop(code)
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if _en_cours(desk):
            raise Stop('chatterbox_poste_en_cours')
        job = desk.enqueue(JOB, {'plateforme': recap['plateforme'], 'gpu': bool(recap['gpu']), 'par': str(owner)[:120]},
                           transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job, {'plateforme': recap['plateforme']})
    _poser(desk, travail={'job': job, 'etat': 'en_file', 'etape': 'en_file', 'debut': _now(), 'fin': '', 'erreur': ''})
    desk.audit('chatterbox56123_installation_demandee', {'plateforme': recap['plateforme'], 'gpu': bool(recap['gpu']), 'par': str(owner)[:80]})
    return {'ok': True, 'job': job, 'message': 'Installation de Chatterbox mise en file : vous pouvez continuer à travailler. '
                                               'Elle peut durer de longues minutes (plusieurs gigaoctets).'}


class _SansRedirectionAilleurs(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _hote_permis(newurl):
            raise Stop('chatterbox_poste_hote_refuse')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _hote_permis(url):
    p = urllib.parse.urlsplit(url)
    return p.scheme == 'https' and (p.hostname or '').lower() in HOTES_ARCHIVES and not p.username and not p.password


def telecharger(url, taille, empreinte):
    """Archive téléchargée (https, GitHub seulement, taille bornée) et gardée seulement si son SHA-256 est celui d'AxiorHub."""
    if not _hote_permis(url):
        raise Stop('chatterbox_poste_hote_refuse')
    from .passerelle5689 import presenter
    presenter('GET', url, None, 0)
    if OUVRIR is not None:
        brut = OUVRIR(url)
    else:
        opener = urllib.request.build_opener(_SansRedirectionAilleurs())
        with opener.open(urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote'}), timeout=120) as r:
            if not _hote_permis(r.geturl()):
                raise Stop('chatterbox_poste_hote_refuse')
            brut = r.read(taille + 1)
    if len(brut) != taille or hashlib.sha256(brut).hexdigest() != empreinte:
        raise Stop('chatterbox_poste_empreinte')
    return brut


def _extraire_zip(brut, cible, racine_attendue=None):
    """Extraction sûre : chemins relatifs seulement, sous ``cible`` ; le dossier racine de l'archive est retiré."""
    if cible.exists():
        shutil.rmtree(cible)
    cible.mkdir(parents=True)
    base = cible.resolve()
    with zipfile.ZipFile(io.BytesIO(brut)) as z:
        noms = [n for n in z.namelist() if not n.endswith('/')]
        tetes = {n.split('/', 1)[0] for n in z.namelist()}
        if len(tetes) != 1 or (racine_attendue and next(iter(tetes)) != racine_attendue):
            raise Stop('chatterbox_poste_archive')
        for n in noms:
            rel = n.split('/', 1)[1] if '/' in n else ''
            if not rel or rel.startswith('/') or '..' in Path(rel).parts or ':' in rel:
                raise Stop('chatterbox_poste_archive')
            dst = (cible / rel).resolve()
            if base not in dst.parents:
                raise Stop('chatterbox_poste_archive')
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_bytes(z.read(n))


def _extraire_uv(brut, plat, cible_dir):
    """Seul l'exécutable ``uv`` est gardé (``uvx`` inutile)."""
    nom = UV[plat][3]
    if cible_dir.exists():
        shutil.rmtree(cible_dir)
    cible_dir.mkdir(parents=True)
    contenu = None
    if UV[plat][0].endswith('.zip'):
        with zipfile.ZipFile(io.BytesIO(brut)) as z:
            for n in z.namelist():
                if n.rsplit('/', 1)[-1] == nom:
                    contenu = z.read(n)
    else:
        with tarfile.open(fileobj=io.BytesIO(brut), mode='r:gz') as t:
            for m in t.getmembers():
                if m.isfile() and m.name.rsplit('/', 1)[-1] == nom:
                    contenu = t.extractfile(m).read()
    if not contenu:
        raise Stop('chatterbox_poste_archive')
    cible = cible_dir / nom
    cible.write_bytes(contenu)
    if os.name != 'nt':
        os.chmod(cible, 0o700)
    return cible


def raccorder_projet(projet, moteur, gpu):
    """``pyproject.toml`` du serveur : la dépendance Git vers le moteur devient le dossier extrait (aucun Git sur le poste) ;
    PyTorch CUDA 12.4 si une carte NVIDIA est présente (sinon les paquets PyPI, pour le processeur)."""
    p = projet / 'pyproject.toml'
    texte = p.read_text(encoding='utf-8')
    if DEPENDANCE_GIT not in texte or '[tool.uv.sources]' in texte:
        raise Stop('chatterbox_poste_archive')
    texte = texte.replace(DEPENDANCE_GIT, '"chatterbox-tts", ' + SETUPTOOLS)
    sources = ['chatterbox-tts = { path = %s }' % json.dumps(str(Path(moteur).resolve()).replace('\\', '/'))]
    if gpu:
        texte += '\n[[tool.uv.index]]\nname = "pytorch-cu124"\nurl = "%s"\nexplicit = true\n' % TORCH_CUDA
        sources += ['torch = { index = "pytorch-cu124" }', 'torchaudio = { index = "pytorch-cu124" }']
    texte += '\n[tool.uv.sources]\n' + '\n'.join(sources) + '\n'
    p.write_text(texte, encoding='utf-8')
    verrou = projet / 'uv.lock'
    if verrou.exists():
        verrou.unlink()   # le verrou d'origine désigne la source Git : uv le recalcule
    return texte


def env_uv(state_dir):
    """Environnement de uv et du serveur : tout dans le dossier d'AxiorHub ; variables Python du programme AxiorHub retirées."""
    r = racine(state_dir).resolve()
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(('UV_', 'VIRTUAL_ENV', 'CONDA')) and not k.startswith(('_PYI', '_MEIPASS'))
           and k not in ('PYTHONHOME', 'PYTHONPATH')}
    env.update(UV_CACHE_DIR=str(r / 'cache'), UV_PYTHON_INSTALL_DIR=str(r / 'python'), UV_PYTHON_PREFERENCE='only-managed',
               UV_NO_PROGRESS='1', UV_LINK_MODE='copy')
    return env


def _executer(argv, env, cwd, delai):
    if EXECUTER is not None:
        return EXECUTER(argv, env=env, cwd=cwd, delai=delai)
    extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {}
    try:
        r = subprocess.run(argv, env=env, cwd=cwd, capture_output=True, text=True, timeout=delai, **extra)
    except (OSError, subprocess.TimeoutExpired) as ex:
        return 1, type(ex).__name__
    return r.returncode, ((r.stdout or '') + (r.stderr or ''))[-20000:]


def ajouter_setuptools(projet):
    """Installation antérieure à la 5.6.124 : ajoute la dépendance ``setuptools`` figée au projet du serveur ; vrai si le fichier a changé."""
    p = Path(projet) / 'pyproject.toml'
    texte = p.read_text(encoding='utf-8')
    if 'setuptools>=' in texte:
        return False
    if '"chatterbox-tts",' not in texte:
        raise Stop('chatterbox_poste_archive')
    p.write_text(texte.replace('"chatterbox-tts",', '"chatterbox-tts", ' + SETUPTOOLS, 1), encoding='utf-8')
    return True


def _reparer(desk, args):
    """« Réparer » : serveur arrêté, setuptools figé, ``uv sync``, puis serveur relancé par la surveillance du poste."""
    import time
    state_dir = desk.c['state_dir']
    plat = _lire_etat(state_dir).get('plateforme')
    _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='en_cours', etape='reparation'))
    try:
        _ecrire_etat(state_dir, voulu=False)
        fin = time.monotonic() + 20
        while repond(state_dir) and time.monotonic() < fin:   # la surveillance arrête le serveur (fichiers libérés sous Windows)
            time.sleep(1)
        ajouter_setuptools(_projet(state_dir))
        code, sortie = _executer([str(_uv(state_dir, plat)), 'sync', '--python', '3.11', '--no-dev'], env_uv(state_dir), str(_projet(state_dir)), DUREE_SYNC)
        _journal(state_dir, 'Réparation : ' + sortie[-6000:])
        if code != 0:
            raise Stop('chatterbox_poste_sync')
        _ecrire_etat(state_dir, voulu=True, demande=secrets.token_hex(4), repare=_now())
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='termine', etape='termine', fin=_now(), erreur=''))
        desk.audit('chatterbox56124_repare', {'par': str(args.get('par') or '')[:80]})
        return {'ok': True, 'message': 'Chatterbox réparé : le serveur redémarre et charge son modèle (quelques minutes).'}
    except Stop as ex:
        code = str(ex).split(':')[0]
        _ecrire_etat(state_dir, voulu=True)
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='echec', fin=_now(), erreur=code))
        raise


def reparer(desk, owner, role):
    """Met en file la réparation (administrateur, installation présente) ; rien n'est téléchargé hors des sources autorisées de ``uv sync``."""
    _admin(role)
    _poste(desk)
    if not installe(desk.c['state_dir']):
        raise Stop('chatterbox_poste_non_installe')
    permis, code = sortie_permise(desk)
    if not permis:
        raise Stop(code)
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        if _en_cours(desk):
            raise Stop('chatterbox_poste_en_cours')
        job_id = desk.enqueue(JOB, {'reparer': True, 'par': str(owner)[:120]}, transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job_id, {'reparer': True})
    _poser(desk, travail={'job': job_id, 'etat': 'en_file', 'etape': 'reparation', 'debut': _now(), 'fin': '', 'erreur': ''})
    desk.audit('chatterbox56124_reparation_demandee', {'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Réparation de Chatterbox mise en file (quelques minutes) : le serveur redémarrera tout seul.'}


def sante(state_dir, delai=2.0):
    """Modèle du serveur chargé ? ``{'charge': bool|None, 'etat', 'erreur'}`` (``/health`` du serveur local ; None s'il ne répond pas)."""
    port = int(_lire_etat(state_dir).get('port') or PORT)
    try:
        op = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with op.open('http://127.0.0.1:%d/health' % port, timeout=delai) as r:
            d = json.loads(r.read(200_000).decode('utf-8', 'replace'))
    except Exception:   # noqa: BLE001 — serveur muet ou réponse illisible : état inconnu
        return {'charge': None, 'etat': '', 'erreur': ''}
    return {'charge': bool(d.get('model_loaded')), 'etat': str(d.get('initialization_state') or ''),
            'erreur': ' '.join(str(d.get('initialization_error') or '').split())[:200]}


def job(desk, args):
    """Travail de fond : téléchargements vérifiés, extraction, raccordement, ``uv sync`` ; écrit ``installation.json``."""
    if args.get('reparer'):
        return _reparer(desk, args)
    state_dir = desk.c['state_dir']
    plat = str(args.get('plateforme') or '')
    gpu = bool(args.get('gpu'))
    if plat not in UV:
        raise Stop('chatterbox_poste_plateforme')

    def etape(nom):
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='en_cours', etape=nom))
        _journal(state_dir, 'Étape : %s' % nom)

    try:
        etape('uv')
        nom, taille, empreinte, _exe = UV[plat]
        uv = _extraire_uv(telecharger(UV_URL % nom, taille, empreinte), plat, racine(state_dir) / 'uv')
        etape('serveur')
        _extraire_zip(telecharger(*SERVEUR), _projet(state_dir), 'chatterbox-tts-api-' + SERVEUR_REVISION)
        etape('moteur')
        _extraire_zip(telecharger(*MOTEUR), racine(state_dir) / 'moteur', 'chatterbox-multilingual-' + MOTEUR_REVISION)
        raccorder_projet(_projet(state_dir), racine(state_dir) / 'moteur', gpu)
        etape('bibliotheques')
        code, sortie = _executer([str(uv), 'sync', '--python', '3.11', '--no-dev'], env_uv(state_dir), str(_projet(state_dir)), DUREE_SYNC)
        _journal(state_dir, sortie[-6000:])
        if code != 0:
            raise Stop('chatterbox_poste_sync')
        _ecrire_etat(state_dir, installe=True, plateforme=plat, gpu=gpu, uv=UV_VERSION, serveur=SERVEUR_REVISION, moteur=MOTEUR_REVISION,
                     le=_now(), voulu=True, port=port_choisi())
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='termine', etape='termine', fin=_now(), erreur=''))
        desk.audit('chatterbox56123_installe', {'plateforme': plat, 'gpu': gpu})
        return {'ok': True, 'message': 'Chatterbox est installé : il démarre avec AxiorHub. Le premier démarrage télécharge le modèle.'}
    except Stop as ex:
        code = str(ex).split(':')[0]
        _journal(state_dir, 'Échec : %s' % code)
        _poser(desk, travail=dict(reglage(desk).get('travail') or {}, etat='echec', fin=_now(), erreur=code))
        desk.audit('chatterbox56123_echec', {'motif': code})
        raise


# ================================================================================================ 3. démarrer, arrêter, surveiller
_PROCESSUS = {}   # state_dir -> (processus, relances[])


def commande(state_dir):
    etat = _lire_etat(state_dir)
    if not installe(state_dir):
        raise Stop('chatterbox_poste_non_installe')
    r = racine(state_dir).resolve()
    port = int(etat.get('port') or PORT)
    env = env_uv(state_dir)
    env.update(HOST='127.0.0.1', PORT=str(port), USE_MULTILINGUAL_MODEL='true', CORS_ORIGINS='http://127.0.0.1',
               MODEL_CACHE_DIR=str(r / 'modeles'), VOICE_LIBRARY_DIR=str(r / 'voix'), LONG_TEXT_DATA_DIR=str(r / 'textes_longs'),
               VOICE_SAMPLE_PATH=str(r / 'serveur' / 'voice-sample.mp3'), HF_HOME=str(r / 'hf'))
    argv = [str(_uv(state_dir, etat['plateforme'])), 'run', '--no-sync', '--python', '3.11', 'uvicorn', 'app.main:app',
            '--host', '127.0.0.1', '--port', str(port)]
    return {'argv': argv, 'env': env, 'cwd': str(_projet(state_dir)), 'port': port}


def _vivant(state_dir):
    p = (_PROCESSUS.get(str(state_dir)) or (None, []))[0]
    return p is not None and p.poll() is None


def repond(state_dir, delai=0.5):
    """Le serveur écoute sur son port (sonde TCP 127.0.0.1) : lu par la page, quel que soit le processus qui l'a lancé."""
    import socket
    port = int(_lire_etat(state_dir).get('port') or PORT)
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=delai):
            return True
    except OSError:
        return False


def _lancer(state_dir):
    c = commande(state_dir)
    j = racine(state_dir) / 'journal'
    j.mkdir(parents=True, exist_ok=True)
    if LANCER is not None:
        proc = LANCER(c['argv'], env=c['env'], cwd=c['cwd'], journal=j / 'serveur.log')
    else:
        extra = {'creationflags': getattr(subprocess, 'CREATE_NO_WINDOW', 0)} if os.name == 'nt' else {'start_new_session': True}
        sortie = open(j / 'serveur.log', 'ab')   # noqa: SIM115 — gardé ouvert par le processus
        proc = subprocess.Popen(c['argv'], env=c['env'], cwd=c['cwd'], stdout=sortie, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **extra)
    relances = (_PROCESSUS.get(str(state_dir)) or (None, []))[1]
    _PROCESSUS[str(state_dir)] = (proc, relances)
    _journal(state_dir, 'Serveur Chatterbox lancé (port %d).' % c['port'])
    return proc


def _droit_marche(role):
    if role not in ('administrateur', 'avocat'):
        raise Stop('role_insuffisant')


def demarrer(desk, owner, role):
    """Voulu en marche : la surveillance du poste le lance dans les secondes qui suivent (seul lanceur, aucun double lancement)."""
    _droit_marche(role)
    state_dir = desk.c['state_dir']
    if not installe(state_dir):
        raise Stop('chatterbox_poste_non_installe')
    _ecrire_etat(state_dir, voulu=True, demande=secrets.token_hex(4))
    desk.audit('chatterbox56123_demarre', {'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Serveur Chatterbox en cours de démarrage. Le premier démarrage télécharge le modèle : patientez, puis '
                                   '« Vérifier le serveur ».'}


def arreter(desk, owner, role):
    _droit_marche(role)
    _ecrire_etat(desk.c['state_dir'], voulu=False)
    desk.audit('chatterbox56123_arrete', {'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Serveur Chatterbox arrêté : « Ma voix » reprend la voix habituelle.'}


def _terminer(state_dir):
    p = (_PROCESSUS.get(str(state_dir)) or (None, []))[0]
    if p is not None and p.poll() is None:
        try:
            p.terminate()
            try:
                p.wait(10)
            except Exception:   # noqa: BLE001
                p.kill()
        except OSError:
            pass
    _PROCESSUS.pop(str(state_dir), None)


def surveiller(config_path):
    """Appelé par la surveillance du poste (toutes les 2 s), seul lanceur : installé et voulu en marche → lancé, relancé au plus
    ``RELANCES_MAX`` fois en 10 minutes (une nouvelle demande « Démarrer » remet le compte à zéro) ; plus voulu → arrêté."""
    try:
        cfg = json.loads(Path(config_path).read_text(encoding='utf-8'))
        state_dir = cfg.get('state_dir')
    except (OSError, ValueError, TypeError):
        return
    if not state_dir:
        return
    etat_ = _lire_etat(state_dir)
    if not installe(state_dir) or not etat_.get('voulu'):
        if _vivant(state_dir):
            _terminer(state_dir)
        return
    if _vivant(state_dir):
        return
    cle = str(state_dir)
    proc, relances = _PROCESSUS.get(cle) or (None, [])
    if etat_.get('demande') and etat_.get('demande') != _DEMANDES.get(cle):
        _DEMANDES[cle] = etat_.get('demande')
        relances = []
    maintenant = time.monotonic()
    relances = [x for x in relances if maintenant - x < 600]
    if len(relances) >= RELANCES_MAX:
        return
    relances.append(maintenant)
    _PROCESSUS[cle] = (proc, relances)
    try:
        _lancer(state_dir)
    except (Stop, OSError) as ex:
        _journal(state_dir, 'Lancement impossible : %s' % ex)


_DEMANDES = {}


def arreter_tout():
    """Fermeture d'AxiorHub : le serveur lancé par ce poste s'arrête avec lui (l'état voulu est gardé : il redémarrera avec AxiorHub)."""
    for s in list(_PROCESSUS):
        _terminer(s)


# ================================================================================================ page et API
def etat(desk):
    state_dir = desk.c['state_dir']
    inst = _lire_etat(state_dir)
    return {'installe': installe(state_dir), 'voulu': bool(inst.get('voulu')), 'en_marche': installe(state_dir) and repond(state_dir), 'port': inst.get('port'),
            'gpu': inst.get('gpu'), 'travail': reglage(desk).get('travail') or {}, 'recapitulatif': reglage(desk).get('recapitulatif') or {},
            'plateforme': plateforme()}


def _go(n):
    return ('%.1f' % (n / 1e9)).replace('.', ',')


ETAPES = {'en_file': 'en file d’attente', 'uv': 'téléchargement de l’outil uv', 'serveur': 'téléchargement du serveur',
          'moteur': 'téléchargement du moteur', 'bibliotheques': 'installation de Python 3.11 et des bibliothèques (long)', 'termine': 'terminée',
          'reparation': 'réparation de Chatterbox'}


def section_html(desk, prefix, role):
    """Encadré « Installer Chatterbox sur ce poste » de Ma voix : trois boutons (administrateur) ; état pour tous."""
    st = etat(desk)
    if st['plateforme'] not in UV:
        return ''
    t = st['travail']
    lignes = []
    if st['installe']:
        lignes.append('<p>Chatterbox est installé sur ce poste%s. État : <strong>%s</strong>.</p>' % (
            ' (carte graphique NVIDIA)' if st['gpu'] else ' (processeur)',
            'en marche' if st['en_marche'] else ('démarrage en cours (le premier télécharge le modèle)' if st['voulu'] else 'arrêté')))
    elif t.get('etat') in ('en_file', 'en_cours'):
        lignes.append('<p role="status">Installation en cours : %s. Vous pouvez continuer à travailler.</p>' % e(ETAPES.get(t.get('etape'), '')))
    elif t.get('etat') == 'echec':
        lignes.append('<p class="ax-erreur" role="alert">L’installation a échoué : %s</p>' % e(message(t.get('erreur') or '')))
    boutons = ''
    if role == 'administrateur' and not st['installe'] and t.get('etat') not in ('en_file', 'en_cours'):
        r = st['recapitulatif']
        if r.get('jeton'):
            lignes.append('<ul class="v123-recap"><li>Outil uv %s (Astral, GitHub) ; serveur chatterbox-tts-api (AGPL-3.0) et moteur multilingue '
                          '(MIT), versions figées et vérifiées par empreinte.</li><li>%s</li><li>Espace nécessaire : environ %s Go ; libre : %s Go.'
                          '</li><li>Tout est installé dans le dossier d’AxiorHub ; le serveur n’écoute que sur ce poste (127.0.0.1).</li></ul>'
                          % (e(UV_VERSION), 'Carte graphique NVIDIA trouvée : PyTorch avec CUDA.' if r.get('gpu') else
                             'Pas de carte graphique NVIDIA : le processeur sera utilisé (plusieurs secondes par phrase).',
                             _go(r['espace_requis']), _go(r['espace_libre'])))
            boutons = ('<button type="button" class="ax-btn" data-v123-cbx="installer" data-v123-jeton="%s">Installer</button>' % e(r['jeton']))
        else:
            boutons = '<button type="button" class="ax-btn" data-v123-cbx="preparer">Préparer l’installation</button>'
    if st['installe'] and role in ('administrateur', 'avocat'):
        boutons = ('<button type="button" class="ax-btn ghost" data-v123-cbx="arreter">Arrêter le serveur</button>' if st['voulu'] else
                   '<button type="button" class="ax-btn" data-v123-cbx="demarrer">Démarrer le serveur</button>')
    # 5.6.124 : serveur qui répond mais dont le modèle n'a pas pu se charger (il refuse alors toute voix autre que l'anglais)
    if st['installe'] and t.get('etat') in ('en_file', 'en_cours') and t.get('etape') == 'reparation':
        lignes.append('<p role="status">Réparation en cours. Vous pouvez continuer à travailler.</p>')
    elif st['installe'] and st['en_marche']:
        sa = sante(desk.c['state_dir'])
        if sa['charge'] is False and sa['etat'] == 'error':
            lignes.append('<p class="ax-erreur" role="alert">Le serveur répond, mais son modèle de voix n’a pas pu se charger (%s) : il refuse '
                          'les voix en français. Cause connue : une bibliothèque trop récente pour le filigrane de Chatterbox. %s</p>' % (
                              e(sa['erreur'] or 'erreur inconnue'),
                              '« Réparer » la remplace et redémarre le serveur (quelques minutes).' if role == 'administrateur' else
                              'L’administrateur du poste peut la réparer d’un clic.'))
            if role == 'administrateur':
                boutons = '<button type="button" class="ax-btn" data-v123-cbx="reparer">Réparer</button> ' + boutons
        elif sa['charge'] is False:
            lignes.append('<p role="status">Le serveur charge son modèle de voix (le premier démarrage le télécharge) : patientez.</p>')
    if not boutons and not lignes and role != 'administrateur':
        lignes.append('<p class="ax-muted">L’administrateur du poste peut installer Chatterbox en quelques clics.</p>')
    return ('<div class="v94-profil v123-chatterbox" data-v123-chatterbox data-v123-api="%s"><h3>Installer Chatterbox sur ce poste</h3>'
            '<p class="ax-muted">AxiorHub télécharge et installe le serveur libre Chatterbox, puis le démarre avec lui : ni Docker, ni '
            'ligne de commande. Le premier démarrage télécharge le modèle multilingue (plusieurs gigaoctets) ; Chatterbox ajoute à chaque '
            'son un filigrane inaudible qui permet de reconnaître une voix de synthèse.</p>%s<p class="v94-boutons">%s</p>'
            '<p class="m5-status" role="status" aria-live="polite" data-v123-cbx-etat></p></div>') % (
        e(prefix + '/api440/' + PREFIXE), ''.join(lignes), boutons)


ROUTES_POST = ('preparer', 'installer', 'demarrer', 'arreter', 'reparer')


def allowed(role, method, api):
    reste = str(api or '').split('?', 1)[0]
    reste = reste[len(PREFIXE):] if reste.startswith(PREFIXE) else ''
    if method in ('GET', 'HEAD') and reste == 'etat':
        return role in ('administrateur', 'avocat')
    if method == 'POST' and reste in ('demarrer', 'arreter'):
        return role in ('administrateur', 'avocat')
    return method == 'POST' and reste in ('preparer', 'installer', 'reparer') and role == 'administrateur'


def api(env, desk, auth, prefix, name, args, method):
    from .web567 import actor

    def out(valeur, status='200 OK'):
        return {'status': status, 'kind': 'application/json; charset=utf-8', 'body': json.dumps(valeur, ensure_ascii=False, default=str),
                'headers': [('Cache-Control', 'private, no-store')]}
    try:
        owner, role = actor(env)
        route = str(name or '')[len(PREFIXE):].split('?', 1)[0] if str(name or '').startswith(PREFIXE) else ''
        if not allowed(role, method, PREFIXE + route):
            raise Stop('role_insuffisant')
        if route == 'etat':
            s = etat(desk)
            s['recapitulatif'] = {k: v for k, v in s['recapitulatif'].items() if k != 'par'}
            return out(s)
        from .web440 import check_post
        data = check_post(env, auth)
        fn = {'preparer': lambda: preparer(desk, owner, role), 'installer': lambda: demander(desk, owner, role, data),
              'demarrer': lambda: demarrer(desk, owner, role), 'arreter': lambda: arreter(desk, owner, role),
              'reparer': lambda: reparer(desk, owner, role)}[route]
        return out(fn())
    except Stop as ex:
        code = str(ex).split(':')[0]
        return out({'error': code, 'message': message(code)},
                   {'role_insuffisant': '403 Forbidden', 'origine_ou_csrf_refuse': '403 Forbidden'}.get(code, '422 Unprocessable Entity'))

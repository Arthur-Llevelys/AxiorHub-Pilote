"""5.6.118 (lot P1) : Pandoc 3.14, téléchargé à la demande par l'administrateur, et son lancement sûr.

Pandoc (jgm/pandoc, GPL-2.0-or-later) est un programme DISTINCT qu'AxiorHub appelle ; il n'est ni lié ni copié dans le dépôt. Il n'est pas
dans l'installateur des postes : l'administrateur l'installe depuis Paramètres › Conversions (même mode que les voix Piper, ``piper56118``).
Sur l'image Docker du serveur, il est installé à la construction (``docker/Dockerfile``, même publication, empreinte contrôlée).

Catalogue FIGÉ de la publication officielle 3.14 du 2026-11-12 (API GitHub ``repos/jgm/pandoc/releases/tags/3.14``, relevée le 2026-12-06 :
nom, taille et empreinte sha256 de chaque archive ; emplacement et taille du programme dans l'archive relevés dans son répertoire central).
Seul le programme ``pandoc`` (et l'avis de droits d'auteur quand l'archive en contient un) est extrait, en flux, à la taille exacte du
catalogue, dans ``<dossier d'état>/pandoc56118/<plateforme>/`` ; les liens symboliques de l'archive macOS (``pandoc-lua``, ``pandoc-server``)
ne sont jamais extraits. Le téléchargement est un travail en file (``JOB``) présenté à la passerelle des sorties ; les redirections ne vont
que vers les hôtes de GitHub. En mode local strict, il n'est permis que si GitHub (destination ``github``) est ADMIS au registre des
prestataires. « Retirer » supprime le programme sur clic de l'administrateur seulement : rien n'est retiré d'office.

Lancement (``lancer``) : liste d'arguments fermée construite par le code (formats d'entrée et de sortie pris dans une liste fermée) ;
``--sandbox`` (aucun accès réseau, aucun fichier lu hors de l'entrée), ``--data-dir`` vide (ni modèle, ni filtre, ni fichier de réglages
de l'utilisateur), jamais ``--filter``, ``--lua-filter``, ``--extract-media`` ni ``--defaults`` ; dossier de travail temporaire privé ;
délai, taille d'entrée, taille de sortie et mémoire (``+RTS -M``) bornés. Un filtre ou un script Lua nommé dans un document n'est donc
jamais exécuté (Pandoc ne lit les filtres que sur sa ligne de commande).
"""
import hashlib
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
import threading

from .common import Stop

JOB = 'pandoc56118'
VERSION = '3.14'
PUBLICATION = 'https://github.com/jgm/pandoc/releases/download/3.14/'
HOTES = ('github.com', 'release-assets.githubusercontent.com', 'objects.githubusercontent.com')
LICENCE = 'GPL-2.0-or-later'
CATALOGUE = {
    'windows-x86_64': {'fichier': 'pandoc-3.14-windows-x86_64.zip', 'taille': 43614099, 'genre': 'zip',
                       'sha256': '0144b96e8c7b023fd382ec5ef5bdc475e873f1019d6fa72502492df2c9a94a3b',
                       'membre': 'pandoc-3.14/pandoc.exe', 'taille_programme': 240978696, 'programme': 'pandoc.exe',
                       'avis': ('pandoc-3.14/COPYRIGHT.txt', 'pandoc-3.14/COPYING.rtf')},
    'macos-arm64': {'fichier': 'pandoc-3.14-arm64-macOS.zip', 'taille': 43712865, 'genre': 'zip',
                    'sha256': '58d6593884fec9d4424b641b92503c316d9c36decb2891ff8d73ae74dd3b6304',
                    'membre': 'pandoc-3.14-arm64/bin/pandoc', 'taille_programme': 196964448, 'programme': 'pandoc', 'avis': ()},
    'macos-x86_64': {'fichier': 'pandoc-3.14-x86_64-macOS.zip', 'taille': 27490795, 'genre': 'zip',
                     'sha256': '891708579061e7b1c1a6ce0df30ebb3cb2b6d0ca045ed3c8554ab830c1e0c270',
                     'membre': 'pandoc-3.14-x86_64/bin/pandoc', 'taille_programme': 126325344, 'programme': 'pandoc', 'avis': ()},
    'linux-x86_64': {'fichier': 'pandoc-3.14-linux-amd64.tar.gz', 'taille': 36635549, 'genre': 'tar',
                     'sha256': 'c5f4720cdefb3f7bdc5d07202ef579feef0d1370773c873804dd8fdaa8c4f1b8',
                     'membre': 'pandoc-3.14/bin/pandoc', 'taille_programme': 169845072, 'programme': 'pandoc', 'avis': ()},
}
MARQUE = 'installe.json'
ENTREES = ('docx', 'odt', 'markdown', 'html', 'rtf')            # formats que Pandoc LIT ici (jamais le PDF : Pandoc ne le lit pas)
SORTIES = ('docx', 'odt', 'markdown', 'html', 'rtf', 'plain')
DELAI = 90                         # secondes
ENTREE_MAX = 30_000_000            # octets lus au plus
SORTIE_MAX = 100_000_000           # octets produits au plus
MEMOIRE = '1024M'                  # tas de Pandoc (+RTS -M) : un document hostile ne prend pas toute la mémoire
COMMANDE_ESSAI = None              # tests et banc seulement : [interpréteur, faux_pandoc.py] (jamais lu dans la configuration)
_VERROU = threading.Lock()


def plateforme():
    """Clé du catalogue pour cette machine ; None si Pandoc n'y est pas proposé (Linux ARM : paquet du système conseillé)."""
    machine = platform.machine().lower()
    if sys.platform == 'win32' and machine in ('amd64', 'x86_64'):
        return 'windows-x86_64'
    if sys.platform == 'darwin':
        return 'macos-arm64' if machine in ('arm64', 'aarch64') else 'macos-x86_64'
    if sys.platform.startswith('linux') and machine in ('x86_64', 'amd64'):
        return 'linux-x86_64'
    return None


def _etat_dir(desk):
    """Dossier d'état : celui du bureau, ou (conversion appelée sans bureau, par exemple l'export de Produire) celui du processus de service."""
    if desk is not None:
        return desk.c['state_dir']
    from . import passerelle5689
    config = passerelle5689._etat.get('config') or {}
    if not config.get('state_dir'):
        raise Stop('pandoc_absent')
    return config['state_dir']


def racine(desk):
    return Path(_etat_dir(desk)) / 'pandoc56118'


def _dossier(desk, cle):
    return racine(desk) / cle


def installe(desk, cle=None):
    """Programme complet installé par AxiorHub : marque écrite après contrôle de l'empreinte de l'archive, programme à la taille du catalogue."""
    cle = cle or plateforme()
    if cle not in CATALOGUE:
        return False
    v, d = CATALOGUE[cle], _dossier(desk, cle)
    try:
        marque = json.loads((d / MARQUE).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return False
    prog = d / v['programme']
    return (marque.get('version') == VERSION and marque.get('sha256') == v['sha256'] and prog.is_file()
            and prog.stat().st_size == v['taille_programme'])


def executable(desk):
    """Chemin du programme Pandoc utilisable, ou None : celui installé par l'administrateur d'abord, puis celui du système (image Docker)."""
    if COMMANDE_ESSAI:
        return 'essai'
    from .portable import _sans_outil
    if _sans_outil('pandoc'):   # 5.6.119 (lot 0, 0.8) : absence simulée pendant les essais (AXIORHUB_ESSAIS=1)
        return None
    cle = plateforme()
    try:
        if cle and installe(desk, cle):
            return str(_dossier(desk, cle) / CATALOGUE[cle]['programme'])
    except Stop:   # aucun dossier d'état connu (outil en ligne de commande) : Pandoc du système seulement
        pass
    for candidat in ('/usr/local/bin/pandoc', '/usr/bin/pandoc'):
        if os.name != 'nt' and Path(candidat).is_file() and os.access(candidat, os.X_OK):
            return candidat
    trouve = shutil.which('pandoc')
    return trouve or None


def disponible(desk):
    return executable(desk) is not None


def _local_strict(desk):
    from . import data_policy5689
    try:
        return data_policy5689.charger(desk.c.get('state_dir'))['mode'] == 'local_strict'
    except Exception:   # noqa: BLE001 — politique illisible : traitée comme local strict (aucun téléchargement)
        return True


def github_admis(desk):
    """GitHub admis au registre des prestataires du cabinet (Paramètres › Confidentialité)."""
    from . import data_policy5689
    fiche = data_policy5689._fiche(desk.c.get('state_dir'), 'github')
    return bool(fiche is not None and fiche['admis'])


def telechargement_permis(desk):
    """(permis, motif) : en mode local strict, seulement si GitHub est admis au registre des prestataires."""
    if _local_strict(desk) and not github_admis(desk):
        return False, 'github_non_admis_mode_local_strict'
    return True, ''


def etat(desk):
    cle = plateforme()
    v = CATALOGUE.get(cle) or {}
    permis, motif = telechargement_permis(desk)
    ex = executable(desk)
    return {'version': VERSION, 'licence': LICENCE, 'plateforme': cle or '', 'proposee': bool(v), 'installe': bool(cle and installe(desk, cle)),
            'disponible': ex is not None, 'origine': ('essai' if ex == 'essai' else 'axiorhub' if cle and installe(desk, cle) else 'systeme' if ex else ''),
            'taille_mo': round(v.get('taille', 0) / 1e6, 1), 'telechargement_permis': permis, 'motif': motif,
            'travail': desk.settings('pandoc56118:travail', None) or {}}


# ------------------------------------------------------------------------------------------------ installation (administrateur)
def demander(desk, owner, role):
    """« Installer Pandoc » : travail en file (téléchargement hors de la requête). Administrateur seulement."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cle = plateforme()
    if cle not in CATALOGUE:
        raise Stop('pandoc_non_propose_sur_cette_machine')
    if installe(desk, cle):
        raise Stop('pandoc_deja_installe')
    permis, motif = telechargement_permis(desk)
    if not permis:
        raise Stop(motif)
    if desk.db.in_transaction:
        desk.db.commit()
    en_cours = desk.db.execute("SELECT id FROM jobs WHERE kind=? AND status IN ('pending','running','suspended') LIMIT 1", (JOB,)).fetchone()
    if en_cours:
        raise Stop('installation_pandoc_en_cours')
    desk.db.execute('BEGIN IMMEDIATE')
    try:
        job_id = desk.enqueue(JOB, {'cle': cle, 'par': str(owner)[:120]}, transactional=True, origin='user')
        desk.db.commit()
    except BaseException:
        desk.db.rollback()
        raise
    desk.notify_queued(job_id, {'cle': cle})
    desk.setting('pandoc56118:travail', {'job': job_id, 'cle': cle, 'etat': 'en_file', 'erreur': ''})
    desk.audit('pandoc56118_installation_demandee', {'plateforme': cle, 'par': str(owner)[:80]})
    return {'ok': True, 'job': job_id, 'message': 'Téléchargement de Pandoc %s (environ %d Mo) mis en file : vous pouvez continuer à travailler.' % (
        VERSION, round(CATALOGUE[cle]['taille'] / 1e6))}


def _hote_permis(url):
    from urllib.parse import urlsplit
    p = urlsplit(url)
    return p.scheme == 'https' and (p.hostname or '').lower() in HOTES


def _telecharger(url, cible, attendu, plafond, verifier=None):
    """Archive téléchargée dans ``cible`` ; gardée seulement si son empreinte est exacte ; redirections vers GitHub seulement."""
    import urllib.request
    from .passerelle5689 import presenter
    presenter('GET', url, controler=True)   # passerelle des sorties : politique du cabinet, journal des envois
    h, taille = hashlib.sha256(), 0
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote-conversions'})
    ok = False
    try:
        with urllib.request.urlopen(req, timeout=120) as r, open(cible, 'wb') as out:
            if not _hote_permis(r.geturl()):
                raise Stop('redirection_refusee')
            while True:
                if verifier:
                    verifier()
                bloc = r.read(1 << 20)
                if not bloc:
                    break
                taille += len(bloc)
                if taille > plafond:
                    raise Stop('fichier_trop_volumineux')
                h.update(bloc)
                out.write(bloc)
        if h.hexdigest() != attendu:
            raise Stop('empreinte_pandoc_differente')
        ok = True
    finally:
        if not ok and cible.exists():
            cible.unlink()


def _copier_flux(source, cible, taille_exacte, verifier=None):
    """Copie en flux, création exclusive, taille EXACTE exigée (une entrée qui ment sur sa taille est refusée)."""
    n = 0
    with open(cible, 'xb') as out:
        while True:
            if verifier:
                verifier()
            bloc = source.read(1 << 20)
            if not bloc:
                break
            n += len(bloc)
            if n > taille_exacte:
                raise Stop('archive_pandoc_inattendue')
            out.write(bloc)
    if n != taille_exacte:
        raise Stop('archive_pandoc_inattendue')


def extraire(archive, v, d, verifier=None):
    """Seuls le programme (fichier ordinaire, nom et taille du catalogue) et les avis de droits d'auteur sont extraits ; rien d'autre."""
    import tarfile
    import zipfile
    prog = d / (v['programme'] + '.part')
    prog.unlink(missing_ok=True)
    try:
        if v['genre'] == 'zip':
            with zipfile.ZipFile(archive) as z:
                info = z.getinfo(v['membre'])
                if info.flag_bits & 0x1 or (info.external_attr >> 16) & 0o170000 == 0o120000 or info.file_size != v['taille_programme']:
                    raise Stop('archive_pandoc_inattendue')
                with z.open(info) as f:
                    _copier_flux(f, prog, v['taille_programme'], verifier)
                for nom in v['avis']:
                    try:
                        a = z.getinfo(nom)
                    except KeyError:
                        continue
                    if a.file_size <= 200_000 and not a.flag_bits & 0x1:
                        (d / Path(nom).name).write_bytes(z.read(a))
        else:
            with tarfile.open(archive, 'r:gz') as t:
                membre = t.getmember(v['membre'])
                if not membre.isreg() or membre.size != v['taille_programme']:
                    raise Stop('archive_pandoc_inattendue')
                f = t.extractfile(membre)
                _copier_flux(f, prog, v['taille_programme'], verifier)
        if os.name != 'nt':
            os.chmod(prog, 0o755)
        os.replace(prog, d / v['programme'])
    except (KeyError, OSError, ValueError, zipfile.BadZipFile, tarfile.TarError):
        raise Stop('archive_pandoc_inattendue') from None
    finally:
        prog.unlink(missing_ok=True)


def job(desk, args):
    """Travail « pandoc56118 » : archive téléchargée et contrôlée, programme extrait seul, marque écrite à la fin."""
    from .pause5629 import checkpoint
    cle = str(args.get('cle') or '')
    suivi = desk.settings('pandoc56118:travail', None) or {}
    if cle not in CATALOGUE:
        raise Stop('pandoc_non_propose_sur_cette_machine')
    v, d = CATALOGUE[cle], _dossier(desk, cle)
    erreur = ''
    try:
        permis, motif = telechargement_permis(desk)   # relu au moment du téléchargement : la politique a pu changer depuis la demande
        if not permis:
            raise Stop(motif)
        d.mkdir(parents=True, exist_ok=True)
        desk.setting('pandoc56118:travail', {**suivi, 'etat': 'en_cours', 'erreur': ''})
        archive = d / (v['fichier'] + '.part')
        try:
            _telecharger(PUBLICATION + v['fichier'], archive, v['sha256'], v['taille'] + 1024, verifier=lambda: checkpoint(desk))
            extraire(archive, v, d, verifier=lambda: checkpoint(desk))
        finally:
            archive.unlink(missing_ok=True)   # archive de travail (pas une donnée du cabinet) : le programme extrait reste
        (d / MARQUE).write_text(json.dumps({'version': VERSION, 'sha256': v['sha256'], 'par': args.get('par', '')}), encoding='utf-8')
        desk.audit('pandoc56118_installe', {'plateforme': cle})
    except Stop as ex:
        erreur = str(ex)
    except OSError as ex:
        erreur = 'reseau_ou_disque:%s' % type(ex).__name__
    desk.setting('pandoc56118:travail', {**suivi, 'etat': 'echec' if erreur else 'termine', 'erreur': erreur})
    if erreur:
        raise Stop(erreur)
    return {'installe': cle}


def retirer(desk, owner, role):
    """« Retirer Pandoc » (administrateur, sur clic) : seuls les fichiers installés par AxiorHub pour cette machine sont supprimés."""
    if role != 'administrateur':
        raise Stop('role_insuffisant')
    cle = plateforme()
    if cle not in CATALOGUE:
        raise Stop('pandoc_non_propose_sur_cette_machine')
    v, d = CATALOGUE[cle], _dossier(desk, cle)
    for nom in (MARQUE, v['programme']) + tuple(Path(a).name for a in v['avis']):
        (d / nom).unlink(missing_ok=True)
    desk.audit('pandoc56118_retire', {'plateforme': cle, 'par': str(owner)[:80]})
    return {'ok': True, 'message': 'Pandoc retiré de cette machine.'}


# ------------------------------------------------------------------------------------------------ lancement
def _limites():
    """Limites Linux du processus Pandoc : temps de calcul, taille des fichiers écrits, descripteurs. Pas de limite d'espace d'adressage
    (RLIMIT_AS) : l'environnement d'exécution de Pandoc réserve un grand espace virtuel au démarrage ; la mémoire réelle est bornée par
    ``+RTS -M``."""
    try:
        import resource
    except ImportError:
        return None

    def poser():
        for nom, valeur in (('RLIMIT_CPU', DELAI), ('RLIMIT_FSIZE', SORTIE_MAX + (1 << 20)), ('RLIMIT_NOFILE', 64)):
            try:
                resource.setrlimit(getattr(resource, nom), (valeur, valeur))
            except (ValueError, OSError):
                pass
    return poser


def lancer(desk, raw, entree, sortie, nom_entree='document', extra=()):
    """Convertit ``raw`` (format ``entree``) vers ``sortie`` ; rend les octets produits. Aucun filtre, aucun réseau, aucun fichier hors du
    dossier de travail ; ``extra`` : options FERMÉES (``--standalone`` seulement)."""
    if entree not in ENTREES or sortie not in SORTIES:
        raise Stop('conversion_format')
    if not isinstance(raw, (bytes, bytearray)) or not 0 < len(raw) <= ENTREE_MAX:
        raise Stop('piece_trop_volumineuse')
    if any(x not in ('--standalone',) for x in extra):
        raise Stop('option_pandoc_refusee')
    prog = executable(desk)
    if not prog:
        raise Stop('pandoc_absent')
    from . import portable
    suffixes = {'docx': '.docx', 'odt': '.odt', 'markdown': '.md', 'html': '.html', 'rtf': '.rtf', 'plain': '.txt'}
    with tempfile.TemporaryDirectory(prefix='axiorhub-pandoc-', ignore_cleanup_errors=(os.name == 'nt')) as td:
        travail = Path(td)
        (travail / 'donnees').mkdir()
        source = travail / ('entree' + suffixes[entree])
        cible = travail / ('sortie' + suffixes[sortie])
        source.write_bytes(bytes(raw))
        # HTML ou code brut d'un Markdown ou d'une page jamais recopié tel quel (un <script> reste du texte ou disparaît)
        lecteur = {'markdown': 'markdown-raw_html-raw_tex-raw_attribute', 'html': 'html-raw_html'}.get(entree, entree)
        args = ['--sandbox', '--data-dir=' + str(travail / 'donnees'), '--resource-path=' + str(travail), '-f', lecteur, '-t', sortie,
                '-o', str(cible)] + list(extra) + [str(source)]
        commande = list(COMMANDE_ESSAI) + args if COMMANDE_ESSAI else [prog, '+RTS', '-M' + MEMOIRE, '-RTS'] + args
        env = portable.tool_env(HOME=td) if portable.WINDOWS else {'PATH': '/usr/bin:/bin', 'HOME': td, 'LANG': 'C.UTF-8'}
        try:
            with _VERROU:
                proc = portable.run_tool(commande, DELAI, None if COMMANDE_ESSAI else _limites(), cwd=td, env=env,
                                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        except subprocess.TimeoutExpired:
            raise Stop('conversion_delai_depasse') from None
        except OSError:
            raise Stop('pandoc_absent') from None
        if proc.returncode or not cible.is_file():
            raise Stop('conversion_echec')
        if cible.stat().st_size > SORTIE_MAX or cible.stat().st_size == 0:
            raise Stop('conversion_echec')
        return cible.read_bytes()

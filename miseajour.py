#!/usr/bin/env python3
"""5.6.61 : mise à jour depuis la page des versions GitHub, à la demande de l'administrateur (version serveur).

Partage des rôles :
- l'interface (compte non privilégié ``axiorhub-mail``) vérifie la page des versions, affiche l'avis et dépose une DEMANDE
  (``/var/lib/axiorhub-mail-agent/maj/demande.json``) quand l'administrateur clique « Mettre à jour » ;
- ce script, lancé en root par ``axiorhub-mail-agent-maj.service`` (déclenché par l'apparition de la demande), ne fait confiance à
  aucun contenu de la demande sauf le numéro de version, qu'il revérifie lui-même sur GitHub ; il télécharge l'archive, son
  empreinte et sa SIGNATURE dans un dossier réservé à root, vérifie l'empreinte puis la signature SSH avec la clé publique du
  cabinet (``/etc/axiorhub-mail-agent/maj-signataires``), extrait l'archive sans lien ni chemin sortant, lance la mise à jour
  habituelle (``install.sh`` → ``upgrade.py``), contrôle que les services repartent, et revient à la version précédente sinon.
- Une archive non signée par la clé du cabinet est refusée : un compte GitHub piraté ne suffit pas à installer du code.

Commandes (root) :
  python3 miseajour.py --activer --cle "ssh-ed25519 AAAA… commentaire"   # installe le service et enregistre la clé publique
  python3 miseajour.py --desactiver                                         # retire le service (la clé reste)
  python3 miseajour.py --verifier                                           # dernière version publiée, sans rien installer
  python3 miseajour.py --executer                                           # traite la demande (lancé par systemd)
Bibliothèque standard seulement.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request

FEED = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases.atom'
DOWNLOAD = 'https://github.com/Arthur-Llevelys/AxiorHub-Pilote/releases/download/v{v}/{name}'
NAMESPACE = 'axiorhub-release'
PRINCIPAL = 'axiorhub-pilote'
STATE = Path('/var/lib/axiorhub-mail-agent')
REQUEST_DIR = STATE / 'maj'
REQUEST = REQUEST_DIR / 'demande.json'
RESULT = REQUEST_DIR / 'resultat.json'
SIGNERS = Path('/etc/axiorhub-mail-agent/maj-signataires')
WORK = Path('/var/cache/axiorhub-mail-agent-maj')
BASE = Path('/opt/axiorhub-mail-agent')
LANCEUR = Path('/usr/local/lib/axiorhub-mail-agent/miseajour.py')   # 5.6.104 : copie lancée par root, hors du dossier du code
CORRECTION_DROITS = ('sudo chown -R root:root /opt/axiorhub-mail-agent && sudo chown -h root:root /opt/axiorhub-mail-agent/current '
                     '&& sudo chmod -R u=rwX,go=rX /opt/axiorhub-mail-agent')
SYSTEMD = Path('/etc/systemd/system')
UNITS = ('axiorhub-mail-agent-maj.path', 'axiorhub-mail-agent-maj.service')
CHECK_UNITS = ('axiorhub-mail-ui.service', 'axiorhub-mail-desk-worker.service')
VERSION_RX = re.compile(r'^\d+\.\d+\.\d+$')
KEY_RX = re.compile(r'^(ssh-ed25519|ssh-rsa|ecdsa-sha2-nistp256|ecdsa-sha2-nistp384|ecdsa-sha2-nistp521|sk-ssh-ed25519@openssh\.com) [A-Za-z0-9+/=]{40,} ?[^\n]{0,80}$')
MAX_BYTES = 200 * 1024 * 1024


def now():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def version_tuple(v):
    return tuple(int(x) for x in v.split('.'))


def current_version(base=BASE):
    try:
        return (base / 'current').resolve().name
    except OSError:
        return ''


def fetch(url, limit=MAX_BYTES, timeout=60):
    if not url.startswith('https://github.com/') and not url.startswith('https://objects.githubusercontent.com/'):
        raise RuntimeError('adresse_refusee')
    req = urllib.request.Request(url, headers={'User-Agent': 'AxiorHub-Pilote-maj'})
    with urllib.request.urlopen(req, timeout=timeout) as resp:   # redirections GitHub vers son stockage : https uniquement
        if not resp.geturl().startswith('https://'):
            raise RuntimeError('redirection_non_https')
        data = resp.read(limit + 1)
    if len(data) > limit:
        raise RuntimeError('fichier_trop_volumineux')
    return data


def latest(feed_bytes):
    """Dernière version publiée d'après le flux Atom des versions (balises ``vX.Y.Z``)."""
    # 5.6.113 : étiquette de la version (lien et identifiant), puis titre en repli : le titre de la page n'est plus seul déterminant.
    texte = feed_bytes.decode('utf-8', 'replace')
    tags = [a or b or c for a, b, c in re.findall(r'/releases/tag/v(\d+\.\d+\.\d+)"|<id>tag:github\.com,2008:Repository/\d+/v(\d+\.\d+\.\d+)</id>|<title>v(\d+\.\d+\.\d+)</title>', texte)]
    return max(tags, key=version_tuple) if tags else ''


def verify_signature(path, sig, signers=None):
    signers = signers or SIGNERS
    if not signers.is_file() or not signers.read_text(encoding='utf-8').strip():
        raise RuntimeError('cle_de_signature_absente')
    with open(path, 'rb') as data:
        out = subprocess.run(['ssh-keygen', '-Y', 'verify', '-f', str(signers), '-I', PRINCIPAL, '-n', NAMESPACE, '-s', str(sig)],
                             stdin=data, capture_output=True, text=True, timeout=60)
    if out.returncode != 0:
        raise RuntimeError('signature_invalide')


def safe_extract(archive, dest):
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        for m in members:
            name = Path(m.name)
            if name.is_absolute() or '..' in name.parts or not (m.isfile() or m.isdir()):
                raise RuntimeError('archive_refusee:' + m.name[:80])
        if hasattr(tarfile, 'data_filter'):
            tar.extractall(dest, members=members, filter='data')
        else:
            tar.extractall(dest, members=members)
    roots = [p for p in Path(dest).iterdir() if p.is_dir()]
    if len(roots) != 1 or not (roots[0] / 'install.sh').is_file():
        raise RuntimeError('archive_inattendue')
    return roots[0]


# ------------------------------------------------------------------------------------------------ dossiers sans suivre de lien (root)
def ouvrir_dossier(chemin, creer=False, uid=None, gid=None, mode=None):
    """5.6.113 (relecture de sécurité) : dossier ouvert SANS suivre de lien (``O_DIRECTORY|O_NOFOLLOW``), créé au besoin par ``mkdir`` (qui ne
    suit pas un lien final), propriétaire et droits réglés SUR LE DESCRIPTEUR (``fchown``, ``fchmod``) : un lien ou un remplacement préparé par
    un autre compte n'est jamais suivi. Rend le descripteur (``None`` sur une plateforme sans ouverture de dossier : essais sous Windows),
    ou lève ``PermissionError('dossier_refuse')`` si le chemin n'est pas un vrai dossier."""
    chemin = str(chemin)
    if creer:
        try:
            os.mkdir(chemin, 0o700)
        except FileExistsError:
            pass
    st = os.lstat(chemin)
    if not stat.S_ISDIR(st.st_mode):
        raise PermissionError('dossier_refuse')
    if os.name == 'nt' or not hasattr(os, 'O_DIRECTORY'):
        if mode is not None:
            os.chmod(chemin, mode)
        return None
    fd = os.open(chemin, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        st2 = os.fstat(fd)
        if not stat.S_ISDIR(st2.st_mode) or (st2.st_dev, st2.st_ino) != (st.st_dev, st.st_ino):
            raise PermissionError('dossier_refuse')
        if uid is not None or gid is not None:
            os.fchown(fd, -1 if uid is None else uid, -1 if gid is None else gid)
        if mode is not None:
            os.fchmod(fd, mode)
    except BaseException:
        os.close(fd)
        raise
    return fd


def _dans(dossier, dfd, nom):
    """Nom relatif au descripteur du dossier (``dir_fd``), ou chemin complet sans descripteur (essais sous Windows)."""
    return nom if dfd is not None else os.path.join(str(dossier), nom)


def write_result(data):
    """Le dossier de la demande appartient au compte de service : fichier temporaire créé de façon exclusive (jamais un lien préparé
    à l'avance), puis renommé ; le renommage remplace un éventuel lien sans le suivre."""
    # 5.6.113 (relecture de sécurité) : dossier ouvert sans suivre de lien ; propriétaire du résultat lu sur ce descripteur
    dfd = ouvrir_dossier(REQUEST_DIR, creer=True)
    try:
        nom = '.resultat-%s' % os.urandom(6).hex()
        fd = os.open(_dans(REQUEST_DIR, dfd, nom), os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o640, dir_fd=dfd)
        try:
            st = os.fstat(dfd) if dfd is not None else os.lstat(REQUEST_DIR)
            os.fchown(fd, st.st_uid, st.st_gid)
            os.fchmod(fd, 0o640)
        except (OSError, AttributeError):   # AttributeError : plateforme sans fchown (essais sous Windows)
            pass
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(json.dumps(data, ensure_ascii=False, indent=1))
        os.replace(_dans(REQUEST_DIR, dfd, nom), _dans(REQUEST_DIR, dfd, RESULT.name), src_dir_fd=dfd, dst_dir_fd=dfd)
    finally:
        if dfd is not None:
            os.close(dfd)


def services_ok(wait=25):
    time.sleep(wait)
    return all(subprocess.run(['systemctl', 'is-active', '--quiet', u]).returncode == 0 for u in CHECK_UNITS)


def droits_du_code(base=None, lanceur=None, lstat=os.lstat, lister=os.walk, limite=20):
    """Éléments du code installé modifiables par un autre compte que root (au plus ``limite``) ; liste vide si tout est sain.
    Contrôlés : le dossier de base, ``releases``, la version en service et tout son contenu, la copie du script lancée par root.
    Les droits d'un lien symbolique ne comptent pas (sans effet sous Linux) : sa cible est contrôlée à part."""
    import stat as st_
    problemes = []

    def voir(chemin):
        try:
            s = lstat(str(chemin))
        except OSError:
            return
        if st_.S_ISLNK(s.st_mode):
            return
        defauts = []
        if getattr(s, 'st_uid', 0) != 0:
            defauts.append('propriétaire autre que root (uid %s)' % s.st_uid)
        if s.st_mode & 0o022:
            defauts.append('modifiable par le groupe ou les autres (droits %s)' % oct(st_.S_IMODE(s.st_mode))[2:])
        if defauts and len(problemes) < limite:
            problemes.append('%s : %s' % (chemin, ', '.join(defauts)))

    base, lanceur = Path(base or BASE), Path(lanceur or LANCEUR)
    for chemin in (base, base / 'releases', lanceur.parent, lanceur):
        voir(chemin)
    try:
        version = (base / 'current').resolve()
    except OSError:
        version = None
    try:
        dans_releases = bool(version) and version.relative_to((base / 'releases').resolve()) is not None
    except (OSError, ValueError):
        dans_releases = False                 # « current » ne mène pas dans releases : rien d'autre à parcourir
    if dans_releases:
        voir(version)
        for dossier, dossiers, fichiers in lister(str(version)):
            for n in dossiers + fichiers:
                voir(Path(dossier) / n)
                if len(problemes) >= limite:
                    return problemes
    return problemes


def installer_lanceur(release, lanceur=None):
    """Copie du script de la version installée vers ``lanceur`` (root, 0755), par fichier temporaire puis renommage."""
    lanceur = Path(lanceur or LANCEUR)
    lanceur.parent.mkdir(mode=0o755, parents=True, exist_ok=True)
    os.chmod(lanceur.parent, 0o755)
    fd, tmp = tempfile.mkstemp(prefix='.miseajour-', dir=str(lanceur.parent))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write((Path(release) / 'miseajour.py').read_bytes())
        os.chmod(tmp, 0o755)
        if hasattr(os, 'chown'):
            try:
                os.chown(tmp, 0, 0)
            except (OSError, PermissionError):
                pass
        os.replace(tmp, lanceur)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


VERROU = Path('/run/lock/axiorhub-mail-agent-maj.lock')   # 5.6.113 : partagé avec openwebui-root.py (jamais deux opérations root à la fois)


ATTENTE_VERROU = 600   # attente bornée, AVANT toute opération (l'unité laisse 50 min à la mise à jour ; Open WebUI peut tenir le verrou 60 min)
TENU = 'AXIORHUB_VERROU_MAJ_TENU'   # transmis à install.sh → upgrade.py : le verrou est déjà tenu par cette mise à jour


def prendre_verrou(fichier, attente=ATTENTE_VERROU, pause=5, horloge=time.monotonic, dormir=time.sleep):
    """Verrou exclusif NON bloquant, réessayé pendant ``attente`` secondes au plus ; rend True s'il est pris."""
    import fcntl
    fin = horloge() + attente
    while True:
        try:
            fcntl.flock(fichier, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if horloge() >= fin:
                return False
            dormir(pause)


def execute(attente=ATTENTE_VERROU):
    """Traite la demande déposée par l'interface sous le verrou partagé avec ``openwebui-root.py`` : attente bornée avant toute opération ;
    verrou toujours occupé (action longue sur Open WebUI) : rien n'est fait, la demande est retirée et le résultat le dit (à relancer)."""
    if not VERROU.parent.is_dir():
        return _execute()
    with open(VERROU, 'a') as verrou:
        try:
            pris = prendre_verrou(verrou, attente)
        except (ImportError, OSError):
            pris = True   # plateforme sans verrou (essais) : comme avant
        if not pris:
            try:
                REQUEST.unlink()
            except OSError:
                pass
            write_result({'etat': 'echec', 'debut': now(), 'fin': now(), 'motif': 'autre_operation_en_cours',
                          'etapes': ['Une action sur Open WebUI est en cours : relancez la mise à jour dans quelques minutes.']})
            return 1
        os.environ[TENU] = '1'
        try:
            return _execute()
        finally:
            os.environ.pop(TENU, None)


def _execute():
    """Traite la demande déposée par l'interface. Ne renvoie jamais d'exception non rapportée."""
    if not REQUEST.is_file() or REQUEST.is_symlink():
        try:
            REQUEST.unlink()
        except OSError:
            pass
        return 0
    started = now()
    before = current_version()
    try:
        fd = os.open(str(REQUEST), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(fd, 'r', encoding='utf-8') as f:
            raw = json.loads(f.read(2000))
        wanted = str(raw.get('version') or '')
        by = re.sub(r'[^\w@.\-]', '', str(raw.get('par') or ''))[:80]
    except (OSError, ValueError, AttributeError):
        wanted, by = '', ''
    finally:
        try:
            REQUEST.unlink()
        except OSError:
            pass
    report = {'demande_par': by, 'debut': started, 'depuis': before, 'vers': wanted, 'etat': 'echec', 'etapes': []}

    def step(text):
        report['etapes'].append('%s %s' % (now()[11:19], text))
        write_result({**report, 'etat': 'en_cours'})
    try:
        problemes = droits_du_code()   # 5.6.104 : rien n'est lancé en root si le code peut avoir été réécrit par un autre compte
        if problemes:
            report['etapes'] = problemes[:10] + ['Correction : ' + CORRECTION_DROITS]
            raise RuntimeError('Mise à jour refusée : le code installé d’AxiorHub est modifiable par un autre compte que root '
                               '(voir les étapes). Remettez les droits avec la commande indiquée, puis relancez la mise à jour.')
        if not VERSION_RX.match(wanted):
            raise RuntimeError('version_demandee_invalide')
        step('Vérification de la dernière version publiée')
        published = latest(fetch(FEED, 2_000_000))
        if wanted != published:
            raise RuntimeError('version_differente_de_la_derniere_publiee:%s' % published)
        if before and VERSION_RX.match(before) and version_tuple(wanted) <= version_tuple(before):
            raise RuntimeError('version_deja_installee_ou_plus_ancienne')
        if WORK.exists():
            shutil.rmtree(WORK)
        WORK.mkdir(mode=0o700, parents=True)
        name = 'axiorhub-mail-agent-%s.tar.gz' % wanted
        step('Téléchargement de l’archive, de son empreinte et de sa signature')
        archive, sha, sig = WORK / name, WORK / (name + '.sha256'), WORK / (name + '.sig')
        archive.write_bytes(fetch(DOWNLOAD.format(v=wanted, name=name)))
        sha.write_bytes(fetch(DOWNLOAD.format(v=wanted, name=name + '.sha256'), 10_000))
        sig.write_bytes(fetch(DOWNLOAD.format(v=wanted, name=name + '.sig'), 20_000))
        expected = sha.read_text(encoding='utf-8').split()[0].lower()
        if hashlib.sha256(archive.read_bytes()).hexdigest() != expected:
            raise RuntimeError('empreinte_differente')
        step('Empreinte SHA-256 conforme ; vérification de la signature')
        verify_signature(archive, sig)
        step('Signature du cabinet vérifiée ; extraction')
        source = safe_extract(archive, WORK / 'source')
        step('Installation (arrêt des services, migration, redémarrage)')
        out = subprocess.run(['bash', 'install.sh'], cwd=str(source), capture_output=True, text=True, timeout=2700)
        report['journal'] = (out.stdout + out.stderr)[-3000:]
        if out.returncode != 0:
            raise RuntimeError('installation_echouee')
        subprocess.run(['systemctl', 'daemon-reload'], check=False)
        for unit in ('axiorhub-mail-ui.service', 'axiorhub-mail-desk-worker.service', 'axiorhub-mail-watch.service'):
            subprocess.run(['systemctl', 'restart', unit], check=False)
        step('Contrôle des services')
        if not services_ok():
            step('Services arrêtés après la mise à jour : retour à la version précédente')
            rb = subprocess.run(['python3', str(BASE / 'current' / 'upgrade.py'), '--rollback'], capture_output=True, text=True, timeout=1800)
            report['retour_arriere'] = (rb.stdout + rb.stderr)[-1500:]
            raise RuntimeError('services_arretes_retour_arriere_effectue' if rb.returncode == 0 else 'services_arretes_retour_arriere_echoue')
        report.update({'etat': 'reussie', 'fin': now(), 'apres': current_version()})
        step('Mise à jour terminée')
        write_result(report)
        return 0
    except Exception as exc:   # noqa: BLE001 — tout échec est rapporté à l'interface, sans secret
        report.update({'etat': 'echec', 'fin': now(), 'motif': str(exc)[:200], 'apres': current_version()})
        write_result(report)
        return 1
    finally:
        if WORK.exists():
            shutil.rmtree(WORK, ignore_errors=True)


MANAGED = '# géré par AxiorHub : clé livrée avec la version installée (remplacée à chaque mise à jour)\n'


def _shipped_key(release):
    path = release / 'agent' / 'data' / 'maj-signataires'
    try:
        lines = [l for l in path.read_text(encoding='utf-8').splitlines() if l.strip() and not l.lstrip().startswith('#')]
    except OSError:
        return ''
    return '\n'.join(lines) + '\n' if lines else ''


def activate(key, release, auto=False):
    """Installe et active le service de mise à jour. Clé : celle donnée (--cle), sinon celle livrée avec AxiorHub ; une clé posée par
    l'administrateur n'est jamais remplacée par la clé livrée. ``auto`` : appel par install.sh, silencieux et jamais bloquant."""
    if os.geteuid() != 0:
        raise SystemExit('Exécuter avec sudo.')
    key = ' '.join(str(key or '').split())
    if key:
        if not KEY_RX.match(key):
            raise SystemExit('Clé publique SSH invalide (attendu : « ssh-ed25519 AAAA… »).')
        SIGNERS.write_text('%s namespaces="%s" %s\n' % (PRINCIPAL, NAMESPACE, key), encoding='utf-8')
        os.chmod(SIGNERS, 0o644)
    else:
        managed = not SIGNERS.is_file() or SIGNERS.read_text(encoding='utf-8').startswith(MANAGED)
        shipped = _shipped_key(release)
        if managed and shipped:
            SIGNERS.write_text(MANAGED + shipped, encoding='utf-8')
            os.chmod(SIGNERS, 0o644)
        elif not SIGNERS.is_file() and not auto:
            raise SystemExit('Aucune clé de signature : relancer avec --cle "ssh-ed25519 AAAA…".')
    installer_lanceur(release)   # 5.6.104 : l'unité lance cette copie (root), jamais le script du dossier du code
    for unit in UNITS:
        shutil.copyfile(release / 'deploy' / unit, SYSTEMD / unit)
        os.chmod(SYSTEMD / unit, 0o644)
    import grp
    import pwd
    REQUEST_DIR.parent.mkdir(parents=True, exist_ok=True)
    fd = ouvrir_dossier(REQUEST_DIR, creer=True, uid=pwd.getpwnam('axiorhub-mail').pw_uid, gid=grp.getgrnam('axiorhub-mail').gr_gid, mode=0o750)
    if fd is not None:   # 5.6.113 : propriétaire et droits réglés sur le descripteur, jamais en suivant un lien
        os.close(fd)
    subprocess.run(['systemctl', 'daemon-reload'], check=True)
    subprocess.run(['systemctl', 'enable', '--now', UNITS[0]], check=True)
    if not auto:
        print('Mises à jour depuis l’interface activées. Clé de signature : %s' % SIGNERS)


def deactivate():
    if os.geteuid() != 0:
        raise SystemExit('Exécuter avec sudo.')
    subprocess.run(['systemctl', 'disable', '--now', UNITS[0]], check=False)
    for unit in UNITS:
        try:
            (SYSTEMD / unit).unlink()
        except OSError:
            pass
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    print('Mises à jour depuis l’interface désactivées (la clé de signature est conservée).')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Mise à jour d’AxiorHub Pilote depuis la page des versions GitHub (signée).')
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument('--activer', action='store_true')
    g.add_argument('--desactiver', action='store_true')
    g.add_argument('--verifier', action='store_true')
    g.add_argument('--executer', action='store_true')
    g.add_argument('--installer-auto', action='store_true')   # appelé par install.sh : activation sans ligne de commande
    p.add_argument('--cle', default='')
    a = p.parse_args()
    os.umask(0o077)
    if a.activer:
        activate(a.cle, Path(__file__).resolve().parent)
    elif a.installer_auto:
        try:
            activate('', Path(__file__).resolve().parent, auto=True)
        except Exception as exc:   # noqa: BLE001 — l'installation d'AxiorHub ne doit jamais échouer pour cette raison
            print('Service de mise à jour non activé : %s' % str(exc)[:200])
    elif a.desactiver:
        deactivate()
    elif a.verifier:
        print('Version installée : %s ; dernière version publiée : %s' % (current_version(), latest(fetch(FEED, 2_000_000)) or 'inconnue'))
    else:
        sys.exit(execute())

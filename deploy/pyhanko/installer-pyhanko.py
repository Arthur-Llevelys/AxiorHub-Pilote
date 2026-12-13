#!/usr/bin/python3
"""5.6.121 (lot P12, SG6) : pyHanko sur le serveur Linux (Ubuntu 24.04), dans un ENVIRONNEMENT SÉPARÉ, sans toucher au Python du système.

Pourquoi : Ubuntu 24.04 fournit cryptography 41.0.7 (python3-cryptography), trop ancienne pour pyHanko 0.34 (cryptography >= 43.0.3), et
aucun paquet python3-pyhanko ; mélanger deux cryptography dans le processus d'AxiorHub est impossible. pyHanko vit donc dans
``/opt/axiorhub-mail-agent/pyhanko56121/env-<empreinte>`` (``python3 -m venv``, sans les paquets du système) avec SA cryptography ;
AxiorHub y fait valider les jetons d'horodatage par ``agent/pyhanko_aide56121.py`` lancé en mode isolé (``horodatage56121``).

- **Roues** : portées par le paquet Debian (``/usr/share/axiorhub-pilote/pyhanko-roues``, ajoutées par ``scripts/build-deb.py --pyhanko``
  à partir de ``scripts/preparer-pyhanko.py``) ; chacune est contrôlée ici par son SHA-256 contre ``scripts/pyhanko-requirements.txt``
  avant usage, puis pip l'exige à nouveau (``--require-hashes``). **Aucun téléchargement** : ``--no-index``, ``--find-links``.
- **Installation** : ``python3 -m venv`` dans un dossier temporaire, ``pip install --no-index --no-deps --require-hashes
  --only-binary=:all:``, contrôle (``pyhanko_aide56121.py --versions`` : pyHanko, sa validation et cryptography s'importent), puis
  bascule : le dossier prend son nom définitif et ``actuel.json`` (écrit à part puis renommé) désigne son Python. Déjà installé avec les
  mêmes roues : rien n'est refait. L'environnement précédent n'est jamais retiré par ce script (quelques dizaines de Mo).
- **Jamais bloquant** : roues absentes, Python autre que 3.12, processeur autre que x86_64 ou aarch64, échec de pip : un message, code 0 ;
  AxiorHub vérifie alors seul les jetons (signature, empreinte, chaîne réglée).

  sudo python3 -B /opt/axiorhub-mail-agent/current/deploy/pyhanko/installer-pyhanko.py [--roues DOSSIER]
  (post-installation du paquet : ``--installer-auto`` ; essais : ``--racine RACINE --a-blanc``)
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

ICI = Path(__file__).resolve().parent
EXIGENCES = ICI.parent.parent / 'scripts' / 'pyhanko-requirements.txt'
AIDE = ICI.parent.parent / 'agent' / 'pyhanko_aide56121.py'
ROUES = 'usr/share/axiorhub-pilote/pyhanko-roues'
DEST = 'opt/axiorhub-mail-agent/pyhanko56121'
PYTHON_ATTENDU = (3, 12)
ARCHITECTURES = ('x86_64', 'aarch64')
DELAIS = {'venv': 300, 'pip': 900, 'controle': 120}
ROUE_RX = re.compile(r'^(?P<nom>[A-Za-z0-9_.]+)-(?P<version>[A-Za-z0-9_.!+]+)(-\d[^-]*)?-(?P<py>[^-]+)-(?P<abi>[^-]+)-(?P<plat>[^-]+)\.whl$')


def note(message):
    print('pyhanko : ' + message, flush=True)


def nom_normalise(nom):
    return re.sub(r'[-_.]+', '-', str(nom)).lower()


def lire_exigences(texte):
    """Lignes de ``pyhanko-requirements.txt`` : [{'nom', 'version', 'marqueur', 'empreintes'}] (suites de lignes « \\ » réunies)."""
    lignes, courante = [], ''
    for brute in texte.splitlines():
        brute = brute.split('#', 1)[0].rstrip() if not brute.lstrip().startswith('#') else ''
        if not brute.strip():
            continue
        if brute.endswith('\\'):
            courante += brute[:-1] + ' '
            continue
        lignes.append(courante + brute)
        courante = ''
    if courante.strip():
        lignes.append(courante)
    out = []
    for ligne in lignes:
        empreintes = re.findall(r'--hash=sha256:([0-9a-f]{64})', ligne)
        tete = re.sub(r'--hash=sha256:[0-9a-f]{64}', '', ligne).strip()
        exigence, _sep, marqueur = tete.partition(';')
        m = re.fullmatch(r'\s*([A-Za-z0-9_.-]+)==([A-Za-z0-9_.!+]+)\s*', exigence)
        if not m or not empreintes:
            raise ValueError('ligne sans version figée ou sans empreinte : ' + ligne[:80])
        out.append({'nom': nom_normalise(m.group(1)), 'version': m.group(2), 'marqueur': marqueur.strip(), 'empreintes': set(empreintes)})
    return out


def pour_linux(exigences):
    """Exigences du serveur Linux : sans marqueur, ou dont le marqueur admet ``sys_platform == "linux"`` (seules formes de ce fichier)."""
    return [x for x in exigences if not x['marqueur'] or 'sys_platform == "linux"' in x['marqueur']]


def compatible(fichier, architecture):
    m = ROUE_RX.match(fichier)
    if not m:
        return False
    plat, py = m.group('plat'), m.group('py')
    if plat == 'any':
        return True
    return (architecture in plat and 'manylinux' in plat and 'musllinux' not in plat
            and any(t in ('cp%d%d' % PYTHON_ATTENDU, 'cp37', 'cp39') for t in py.split('.')))


def choisir_roues(dossier, exigences, architecture):
    """Pour chaque exigence, LA roue du dossier qui porte son nom, sa version, une empreinte listée et convient à ce processeur.
    Rend (roues {nom: (chemin, sha256)}, manquantes [nom==version])."""
    dossier = Path(dossier)
    fichiers = sorted(p for p in dossier.glob('*.whl') if p.is_file() and not p.is_symlink()) if dossier.is_dir() else []
    roues, manquantes = {}, []
    for x in exigences:
        trouve = None
        for p in fichiers:
            m = ROUE_RX.match(p.name)
            if not m or nom_normalise(m.group('nom')) != x['nom'] or m.group('version') != x['version'] or not compatible(p.name, architecture):
                continue
            sha = hashlib.sha256(p.read_bytes()).hexdigest()
            if sha in x['empreintes']:
                trouve = (p, sha)
                break
        if trouve:
            roues[x['nom']] = trouve
        else:
            manquantes.append('%s==%s' % (x['nom'], x['version']))
    return roues, manquantes


def empreinte_ensemble(roues):
    return hashlib.sha256(''.join('%s %s\n' % (n, roues[n][1]) for n in sorted(roues)).encode('ascii')).hexdigest()


def lancer(args, delai, executer=None):
    if executer is not None:
        return executer([str(a) for a in args], delai)
    try:
        r = subprocess.run([str(a) for a in args], capture_output=True, timeout=delai, check=False, stdin=subprocess.DEVNULL,
                           env={'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8', 'PIP_NO_INPUT': '1', 'PIP_DISABLE_PIP_VERSION_CHECK': '1'})
        return r.returncode, (r.stdout or b'').decode('utf-8', 'replace'), (r.stderr or b'').decode('utf-8', 'replace')
    except (OSError, subprocess.SubprocessError) as ex:
        return 1, '', type(ex).__name__


def lire_actuel(dest):
    try:
        d = json.loads((Path(dest) / 'actuel.json').read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def ecrire_actuel(dest, valeur):
    tmp = Path(dest) / ('.actuel-%d.tmp' % os.getpid())
    tmp.write_text(json.dumps(valeur, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    os.chmod(tmp, 0o644)
    os.replace(tmp, Path(dest) / 'actuel.json')


def installer(racine='/', roues_dir=None, exigences=EXIGENCES, python='python3', architecture=None, version=None, executer=None, aide=AIDE):
    """Rend {'etat': 'installe' | 'deja' | 'saute' | 'echec', 'message', ...} ; ne lève jamais pour un motif attendu."""
    racine = Path(racine)
    architecture = architecture or {'amd64': 'x86_64', 'arm64': 'aarch64'}.get(platform.machine().lower(), platform.machine().lower())
    version = tuple(version or sys.version_info[:2])
    if not sys.platform.startswith('linux') and executer is None:
        return {'etat': 'saute', 'message': 'système autre que Linux : rien à faire (postes Windows et macOS : pyHanko dans le paquet).'}
    if architecture not in ARCHITECTURES:
        return {'etat': 'saute', 'message': 'processeur %s : roues de pyHanko prévues pour x86_64 et aarch64 seulement.' % architecture}
    if version != PYTHON_ATTENDU:
        return {'etat': 'saute', 'message': 'Python %d.%d : roues de pyHanko prévues pour Python %d.%d (Ubuntu 24.04).' % (version + PYTHON_ATTENDU)}
    try:
        liste = pour_linux(lire_exigences(Path(exigences).read_text(encoding='utf-8')))
    except (OSError, ValueError) as ex:
        return {'etat': 'echec', 'message': 'fichier des empreintes illisible (%s).' % ex}
    roues_dir = Path(roues_dir) if roues_dir else racine / ROUES
    roues, manquantes = choisir_roues(roues_dir, liste, architecture)
    if manquantes:
        return {'etat': 'saute', 'message': 'roues absentes ou non conformes (%s) dans %s : AxiorHub vérifie seul les jetons.' % (
            ', '.join(manquantes[:4]) + (' …' if len(manquantes) > 4 else ''), roues_dir), 'manquantes': manquantes}
    dest = racine / DEST
    empreinte = empreinte_ensemble(roues)
    nom = 'env-' + empreinte[:16]
    final = dest / nom
    actuel = lire_actuel(dest)
    py_final = final / 'bin' / 'python'
    if actuel.get('empreinte') == empreinte and py_final.exists():
        code, sortie, _err = lancer([py_final, '-I', '-B', aide, '--versions'], DELAIS['controle'], executer)
        if code == 0:
            return {'etat': 'deja', 'message': 'déjà installé (%s).' % nom, 'python': str(py_final)}
    dest.mkdir(parents=True, exist_ok=True)
    os.chmod(dest, 0o755)
    tmp = Path(tempfile.mkdtemp(prefix='.' + nom + '-', dir=str(dest)))
    try:
        code, _s, err = lancer([python, '-m', 'venv', '--clear', tmp], DELAIS['venv'], executer)
        if code != 0:
            return {'etat': 'echec', 'message': 'python3 -m venv a échoué (paquet python3-venv ?) : %s' % err.strip()[-300:]}
        code, _s, err = lancer([tmp / 'bin' / 'python', '-I', '-m', 'pip', 'install', '--no-index', '--find-links', roues_dir, '--no-deps',
                                '--require-hashes', '--only-binary=:all:', '--no-cache-dir', '--disable-pip-version-check', '-r', exigences],
                               DELAIS['pip'], executer)
        if code != 0:
            return {'etat': 'echec', 'message': 'pip a refusé les roues : %s' % err.strip()[-300:]}
        code, sortie, err = lancer([tmp / 'bin' / 'python', '-I', '-B', aide, '--versions'], DELAIS['controle'], executer)
        try:
            versions = json.loads(sortie.strip().splitlines()[-1])
        except (ValueError, IndexError):
            versions = {}
        if code != 0 or not versions.get('pyhanko') or not versions.get('cryptography'):
            return {'etat': 'echec', 'message': 'pyHanko ne s’importe pas dans l’environnement : %s' % (err.strip()[-300:] or sortie.strip()[-300:])}
        if final.exists():
            shutil.rmtree(final)          # même empreinte, installation antérieure incomplète : refaite
        os.replace(tmp, final)
        os.chmod(final, 0o755)
        tmp = None
        valeur = {'python': str(Path('/') / DEST / nom / 'bin' / 'python') if racine == Path('/') else str(py_final), 'empreinte': empreinte,
                  'roues': sorted('%s %s' % (n, roues[n][0].name) for n in roues), 'versions': versions,
                  'installe_le': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'precedent': actuel.get('python', '')}
        ecrire_actuel(dest, valeur)
        return {'etat': 'installe', 'message': 'pyHanko %s (cryptography %s) installé dans %s.' % (versions['pyhanko'], versions['cryptography'], final),
                'python': valeur['python'], 'versions': versions}
    finally:
        if tmp is not None and Path(tmp).exists():
            shutil.rmtree(tmp, ignore_errors=True)


def main(argv=None):
    p = argparse.ArgumentParser(description='pyHanko dans un environnement séparé du serveur (sans toucher au Python du système).')
    p.add_argument('--installer-auto', action='store_true', help='appel par la post-installation du paquet (jamais bloquant)')
    p.add_argument('--racine', default='/')
    p.add_argument('--roues', default='')
    p.add_argument('--a-blanc', action='store_true', help='essais : aucune commande lancée')
    a = p.parse_args(argv)
    if a.a_blanc:
        r = installer(a.racine, a.roues or None, executer=lambda args, delai: (0, json.dumps({'pyhanko': 'a-blanc', 'cryptography': 'a-blanc'}), ''))
    else:
        if os.name != 'nt' and os.geteuid() != 0:
            note('à lancer en root (sudo).')
            return 0 if a.installer_auto else 1
        r = installer(a.racine, a.roues or None)
    note(r['message'])
    return 0 if a.installer_auto or r['etat'] in ('installe', 'deja', 'saute') else 1


if __name__ == '__main__':
    sys.exit(main())

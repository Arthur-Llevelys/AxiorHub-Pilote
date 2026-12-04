#!/usr/bin/env python3
"""5.6.117 (lot M) : essai de démarrage d'un poste empaqueté (intégration continue macOS) : l'application se lance sans fenêtre dans
un dossier personnel jetable, répond sur sa page de santé (127.0.0.1, port libre), puis s'arrête proprement par ``--stop``.

  python scripts/essai-demarrage-poste.py --app "/chemin/AxiorHub Pilote.app"
  python scripts/essai-demarrage-poste.py -- python poste.py          (même essai sur l'arbre source, tout système)

Contrôles : réponse 200 ou 401 de l'interface (« prête, authentification attendue ») ; configuration et journaux créés aux
emplacements du système dans le dossier personnel jetable (macOS : ``Library/Application Support`` et ``Library/Logs``) ; arrêt
demandé suivi de la fin du processus en moins de 60 s, code de sortie 0 (hors Windows, où l'arrêt est forcé), ``runtime.json``
retiré. Aucun réseau autre que 127.0.0.1, aucun réglage réel touché. Journaux de l'application affichés en cas d'échec.
"""
import argparse
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request

PREFIX = '/agent-courriel/'


def port_libre():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


def sonde(port):
    try:
        with urllib.request.urlopen('http://127.0.0.1:%d%s' % (port, PREFIX), timeout=3) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except (urllib.error.URLError, OSError):
        return None


def emplacements(home):
    home = Path(home)
    if sys.platform == 'darwin':
        return home / 'Library' / 'Application Support' / 'AxiorHub Pilote' / 'donnees', home / 'Library' / 'Logs' / 'AxiorHub Pilote'
    if sys.platform.startswith('win'):
        base = home / 'AppData' / 'Local' / 'AxiorHub Pilote'
        return base / 'donnees', base / 'journaux'
    return home / '.local' / 'share' / 'axiorhub-pilote', home / '.local' / 'state' / 'axiorhub-pilote'


def commande(args):
    if args.app:
        return [str(Path(args.app) / 'Contents' / 'MacOS' / 'AxiorHub Pilote')]
    if not args.commande:
        raise SystemExit('indiquer --app ou une commande après --')
    return list(args.commande)


def essai(cmd, delai=120):
    home = Path(tempfile.mkdtemp(prefix='axh-essai-poste-'))
    port = port_libre()
    donnees, journaux = emplacements(home)
    base = cmd + ['--home', str(home), '--port', str(port)]
    print('Lancement : %s (dossier personnel jetable %s, port %d)' % (' '.join(base + ['--no-window']), home, port), flush=True)
    sortie_app = open(home / 'sortie-application.log', 'wb')
    proc = subprocess.Popen(base + ['--no-window'], stdout=sortie_app, stderr=subprocess.STDOUT)
    erreurs, code = [], None
    try:
        fin = time.monotonic() + delai
        while time.monotonic() < fin and code not in (200, 401):
            if proc.poll() is not None:
                erreurs.append('l’application s’est arrêtée seule (code %s)' % proc.returncode)
                break
            code = sonde(port)
            time.sleep(1)
        if code not in (200, 401) and not erreurs:
            erreurs.append('aucune réponse de l’interface en %d s' % delai)
        else:
            print('Page de santé : HTTP %s' % code, flush=True)
        if not (donnees / 'config.json').is_file():
            erreurs.append('configuration absente de ' + str(donnees))
        if not journaux.is_dir():
            erreurs.append('dossier des journaux absent : ' + str(journaux))
        arret = subprocess.run(base + ['--stop'], capture_output=True, text=True, timeout=60)
        print('Arrêt demandé : ' + (arret.stdout or arret.stderr).strip(), flush=True)
        try:
            proc.wait(60)
        except subprocess.TimeoutExpired:
            erreurs.append('arrêt non terminé en 60 s')
            proc.kill()
        if proc.returncode not in (0, None) and not sys.platform.startswith('win'):
            erreurs.append('code de sortie %s après l’arrêt' % proc.returncode)
        if (journaux / 'runtime.json').exists():
            erreurs.append('runtime.json encore présent après l’arrêt')
        if sonde(port) is not None:
            erreurs.append('l’interface répond encore après l’arrêt')
    finally:
        if proc.poll() is None:
            proc.kill()
        sortie_app.close()
    if erreurs:
        print('ÉCHEC : ' + ' ; '.join(erreurs))
        sortie = (home / 'sortie-application.log').read_text(encoding='utf-8', errors='replace')
        print('--- sortie de l’application\n' + sortie[-4000:])
        for f in sorted(journaux.glob('*.log')) if journaux.is_dir() else []:
            print('--- %s\n%s' % (f.name, f.read_text(encoding='utf-8', errors='replace')[-3000:]))
        return 1
    print('Démarrage, page de santé et arrêt propre : réussis.')
    import shutil
    shutil.rmtree(home, ignore_errors=True)   # dossier personnel jetable créé par cet essai (gardé en cas d'échec, pour l'examen)
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('--app', help='paquet AxiorHub Pilote.app (macOS)')
    parser.add_argument('--delai', type=int, default=120)
    parser.add_argument('commande', nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.commande[:1] == ['--']:
        args.commande = args.commande[1:]
    return essai(commande(args), args.delai)


if __name__ == '__main__':
    sys.exit(main())

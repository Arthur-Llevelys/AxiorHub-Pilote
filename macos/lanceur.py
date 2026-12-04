"""5.6.117 (lot M) : point d'entrée de l'application macOS empaquetée (``AxiorHub Pilote.app``).

Deux exécutables partagent ce lanceur, comme sous Windows :
- ``Contents/MacOS/AxiorHub Pilote`` : fenêtre et superviseur (``poste.py``), première installation, réglage de l'ouverture de
  session, mise à jour, désinstallation ;
- ``Contents/MacOS/axiorhub-service`` : services lancés comme scripts de l'application (``web.py serve|worker|watch``,
  ``manage.py run``, ``docker/bootstrap.py``).

Seuls les scripts présents dans l'application peuvent être exécutés ainsi. PyInstaller range les fichiers de données dans
``Contents/Resources`` et les relie depuis ``Contents/Frameworks`` (``sys._MEIPASS``) : les deux dossiers sont admis, rien d'autre.

Options propres au Mac :
  --installer                       copie dans Applications (si lancée depuis l'image disque), puis ouverture
  --demarrage-session activer|desactiver
  --mettre-a-jour ARCHIVE VERSION   (lancé par la mise à jour signée, ``agent/maj5661.py``, après vérification)
  --desinstaller
  axiorhub://chatgpt/liaison?id=…   (adresse transmise par macOS au lancement, schéma déclaré dans Info.plist)
"""
import os
from pathlib import Path
import runpy
import sys


def base():
    return Path(getattr(sys, '_MEIPASS', Path(__file__).resolve().parents[1])).resolve()


def racines(root=None):
    """Dossiers d'où un script peut être exécuté : ``_MEIPASS`` et, dans un paquet ``.app``, ``Contents/Resources``."""
    root = Path(root or base()).resolve()
    out = [root]
    if root.name == 'Frameworks' and root.parent.name == 'Contents':
        out.append((root.parent / 'Resources').resolve())
    return out


def run_script(root, argv):
    script = Path(argv[0])
    if not script.is_absolute():
        script = Path(root) / script
    script = script.resolve()
    admis = racines(root)
    if not any(r in script.parents for r in admis) or script.suffix != '.py' or not script.is_file():
        sys.stderr.write('Script hors de l’application refusé.\n')
        return 2
    sys.argv = [str(script)] + list(argv[1:])
    runpy.run_path(str(script), run_name='__main__')
    return 0


def liaison(root, rest):
    """Lien ``axiorhub://chatgpt/liaison?id=…`` : identifiant vérifié, puis fenêtre du poste sur la page de liaison."""
    if len(rest) != 1:
        sys.stderr.write('Lien de liaison refusé.\n')
        return 2
    from agent.chatgpt5697 import lire_lien
    from agent.common import Stop
    try:
        ident = lire_lien(rest[0])
    except Stop:
        sys.stderr.write('Lien de liaison refusé.\n')
        return 2
    return run_script(root, ['poste.py', '--liaison', 'axiorhub://chatgpt/liaison?id=' + ident])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    argv = [a for a in argv if not a.startswith('-psn_')]   # ancien identifiant de processus passé par le Finder
    root = base()
    if str(root) not in sys.path:
        sys.path.insert(0, str(root))
    os.environ.setdefault('PYTHONUTF8', '1')
    if argv and argv[0].endswith('.py'):
        return run_script(root, argv)
    if argv[:1] == ['--liaison']:
        return liaison(root, argv[1:])
    if len(argv) == 1 and argv[0].startswith('axiorhub://'):
        return liaison(root, argv)
    if argv[:1] == ['--desinstaller']:
        from macos.installateur import fenetre_desinstallation
        return fenetre_desinstallation()
    if argv[:1] == ['--mettre-a-jour']:
        if len(argv) != 3:
            sys.stderr.write('Usage : --mettre-a-jour ARCHIVE VERSION\n')
            return 2
        from macos import deploiement
        deploiement.mettre_a_jour(argv[1], argv[2])
        return 0
    if argv[:1] == ['--demarrage-session']:
        from macos import deploiement
        if argv[1:] == ['activer']:
            print(deploiement.activer_demarrage()['message'])
            return 0
        if argv[1:] == ['desactiver']:
            deploiement.desactiver_demarrage()
            print('Les services ne démarreront plus à l’ouverture de session.')
            return 0
        sys.stderr.write('Usage : --demarrage-session activer|desactiver\n')
        return 2
    if argv[:1] == ['--installer'] or (not argv and getattr(sys, 'frozen', False)):
        from macos import deploiement
        if argv[:1] == ['--installer'] or deploiement.isole(deploiement.paquet_courant()):
            from macos.installateur import fenetre_installation
            code = fenetre_installation()
            if code is not None:
                return code
    return run_script(root, ['poste.py'] + [a for a in argv if a != '--installer'])


if __name__ == '__main__':
    try:
        code = main()
    except SystemExit as exit_:
        code = exit_.code
    sys.exit(code if isinstance(code, int) else 0)

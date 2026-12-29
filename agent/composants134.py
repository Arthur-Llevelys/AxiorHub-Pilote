"""5.6.134 : composants réellement présents dans CETTE installation (commande ``manage.py composants``, sans configuration ni dossier).

Pour l'assistance et pour l'essai d'installation (``scripts/essai-installation-windows.py``) : on ne se fie pas à ce que la construction croit
avoir embarqué, on le charge. ``--postgresql`` lit sur l'entrée standard ``{"hote","port","utilisateur","mot_de_passe"}`` et ouvre une vraie
connexion : le mot de passe n'est ni en argument, ni gardé, ni affiché."""
import importlib
from pathlib import Path
import subprocess
import sys

MODULES = {'postgresql': 'psycopg', 'voix': 'piper_tts', 'moteur_voix': 'onnxruntime', 'archives': 'markitdown', 'pdf': 'pypdfium2',
           'horodatage': 'pyhanko', 'chiffrement': 'cryptography'}


def _module(nom):
    try:
        m = importlib.import_module(nom)
    except Exception as ex:   # noqa: BLE001 — une bibliothèque incomplète échoue de bien des façons ; toutes comptent comme « absent »
        return {'ok': False, 'detail': '%s : %s' % (type(ex).__name__, ' '.join(str(ex).split())[-160:])}
    if nom == 'psycopg':
        return {'ok': True, 'detail': 'psycopg %s, libpq %s (%s)' % (m.__version__, m.pq.version(), m.pq.__impl__)}
    return {'ok': True, 'detail': str(getattr(m, '__version__', '') or 'chargé')}


def _archives():
    """Une vraie conversion : elle charge aussi le modèle qui reconnaît les fichiers."""
    try:
        from .archives56118 import _markitdown
        texte = _markitdown('<html><body><p>Pièce fictive été</p></body></html>'.encode('utf-8'), '.html')
    except Exception as ex:   # noqa: BLE001
        return {'ok': False, 'detail': '%s : %s' % (type(ex).__name__, ' '.join(str(ex).split())[-160:])}
    return {'ok': 'Pièce fictive été' in texte, 'detail': 'conversion essayée'}


def _programme(chemin, *args):
    if not chemin.is_file():
        return {'ok': False, 'detail': 'absent'}
    try:
        r = subprocess.run([str(chemin), *args], capture_output=True, timeout=30, stdin=subprocess.DEVNULL, cwd=str(chemin.parent),
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    except (OSError, subprocess.SubprocessError) as ex:
        return {'ok': False, 'detail': type(ex).__name__}
    lignes = (r.stdout or r.stderr).decode('utf-8', 'replace').strip().splitlines()
    return {'ok': r.returncode == 0, 'detail': (lignes[0] if lignes else 'code %d' % r.returncode)[:120]}


def releve():
    out = {k: _module(v) for k, v in MODULES.items()}
    if out['archives']['ok']:
        out['archives'] = _archives()
    if sys.platform == 'win32' and getattr(sys, 'frozen', False):
        racine = Path(sys.executable).parent
        out['lecture_scans'] = _programme(racine / 'ocr' / 'tesseract' / 'tesseract.exe', '--version')
        out['pages_pdf'] = _programme(racine / 'ocr' / 'poppler' / 'pdftoppm.exe', '-v')
        out['dictee'] = _programme(racine / 'dictee' / 'whisper-cli.exe', '--help')
    return out


def liaison_postgresql(acces):
    """Version du serveur, par une vraie connexion avec le pilote embarqué."""
    import psycopg
    with psycopg.connect(host=str(acces['hote']), port=int(acces.get('port') or 5432), dbname='postgres', user=str(acces['utilisateur']),
                         password=str(acces.get('mot_de_passe') or ''), connect_timeout=10) as cn:
        return {'ok': True, 'detail': 'PostgreSQL ' + str(cn.execute('SHOW server_version').fetchone()[0])}

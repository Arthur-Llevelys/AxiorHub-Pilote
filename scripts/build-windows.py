#!/usr/bin/env python3
"""5.6.25 : construit l'application Windows 11 d'AxiorHub Pilote (à lancer sous Windows, depuis la racine de l'arbre).

  python scripts/build-windows.py SORTIE_DIR

Prérequis de construction (non embarqués dans le dépôt) : PyInstaller 6, waitress, cryptography, pypdf, tzdata et Pillow
(pour l'icône), aux versions de scripts/windows-requirements.txt.

Résultat dans SORTIE_DIR :
- AxiorHub-Pilote-Setup-<version>.exe : installateur en un seul fichier (contient le dossier de l'application compressé) ;
- AxiorHub-Pilote-<version>-windows.zip : le même dossier, pour un déploiement sans installateur ;
- leurs sommes SHA-256 (fichiers .sha256).
5.6.106 (lot W) : si ``AXIORHUB_WIN_OCR`` désigne la copie réduite de Tesseract et Poppler (``scripts/preparer-ocr-windows.py``),
elle est vérifiée (manifeste : taille et SHA-256 de chaque fichier, aucun fichier en plus) puis copiée dans le dossier ``ocr`` à côté des
exécutables, avec ``THIRD_PARTY_NOTICES-OCR.txt`` (licences, source de Poppler jointe à la publication), **seulement si elle est
complète** (licence de chaque composant trouvée, sources de Poppler, JBIG-KIT et libiconv référencées). Sinon : construction sans OCR intégré, avec un
avertissement qui liste les manques.
5.6.110 (lot D) : si ``AXIORHUB_WIN_DICTEE`` désigne la copie ``windows`` du moteur de dictée (``scripts/preparer-dictee.py``), elle
est vérifiée (manifeste : taille et SHA-256 de chaque fichier, exactement les fichiers attendus, aucun en plus) puis copiée dans le
dossier ``dictee`` à côté des exécutables, avec ``THIRD_PARTY_NOTICES-DICTEE.txt``. Variable absente : construction sans moteur de
dictée, avec un avertissement ; copie demandée mais altérée ou incomplète : construction arrêtée.
Le dossier de l'application contient deux exécutables : « AxiorHub Pilote.exe » (fenêtre, sans console) et
« axiorhub-service.exe » (services, console masquée), tous deux en mode UTF-8.
5.6.128 : signature de code Windows (Authenticode), pour que Windows affiche l'éditeur au lieu de « Éditeur inconnu ». DÉSACTIVÉE
tant qu'aucun certificat n'est indiqué ; elle s'active seulement par des variables d'environnement, jamais par le code, et la clé
reste sur la carte, dans le service en ligne ou chez Microsoft (jamais dans le dépôt) :
- ``AXIORHUB_WIN_CERT_SHA1`` : empreinte du certificat de signature de code présent dans le magasin de Windows (carte ou service
  de signature en ligne de l'autorité) → ``signtool sign /sha1`` ; horodatage ``AXIORHUB_WIN_HORODATAGE`` (sinon DigiCert) ;
- ou ``AXIORHUB_WIN_ARTIFACT_DLIB`` + ``AXIORHUB_WIN_ARTIFACT_JSON`` : Microsoft Artifact Signing (bibliothèque
  ``Azure.CodeSigning.Dlib.dll`` et fichier de métadonnées du compte) → ``signtool sign /dlib /dmdf``, horodatage de Microsoft ;
- ``AXIORHUB_SIGNTOOL`` : chemin de ``signtool.exe`` (sinon le plus récent du kit Windows) ;
- ``AXIORHUB_WIN_SIGNER_TOUT=1`` : signe aussi toutes les bibliothèques (.dll, .pyd) du dossier, exigence du Microsoft Store pour
  un installateur .exe (par défaut : les deux exécutables puis l'installateur, ce que regarde SmartScreen).
Les exécutables sont signés AVANT l'archive .zip et l'installateur, l'installateur juste après sa construction, puis chaque signature
est vérifiée (``signtool verify /pa``) ; les .sha256 et les .sig de l'auteur sont calculés ensuite, sur les fichiers signés.
"""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ('web.py', 'manage.py', 'poste.py', 'standalone.py', 'localpaths.py', 'docker/bootstrap.py')
DATA_DIRS = ('agent', 'templates', 'examples', 'docs', 'integrations/openwebui', 'windows', 'resources', 'LICENSES')
# 5.6.113 (lot 0.1) : l'historique des versions (validations, conformités, recettes passées) reste dans le dépôt, pas dans l'application Windows
DATA_EXCLUDED = ('docs/historique',)
DATA_FILES = SCRIPTS + ('LICENSE', 'NOTICE', 'AUTHORS.md', 'THIRD_PARTY_NOTICES.md', 'LOGO-LICENSE.md', 'TRADEMARKS.md', 'README.md', 'README.en.md', 'README.de.md', 'README.es.md', 'CHANGELOG.md')
THIRD_PARTY = ('waitress', 'cryptography', 'pypdf', 'tzdata', 'pypdfium2')   # 5.6.30 : pypdfium2 = rendu des pages sans Poppler
EXCLUDES = ('gi', 'pytest', 'IPython', 'matplotlib', 'PIL', 'lxml', 'docx')   # 5.6.118 (lot N2) : numpy requis par onnxruntime (voix Piper)


def version():
    text = (ROOT / 'agent' / '__init__.py').read_text(encoding='utf-8')
    return text.split("__version__")[1].split("'")[1]


def script_imports():
    """Modules de la bibliothèque standard importés par les scripts exécutés à la volée (runpy) : à embarquer explicitement."""
    names = set()
    for rel in SCRIPTS:
        tree = ast.parse((ROOT / rel).read_text(encoding='utf-8'))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(a.name for a in node.names)
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                names.add(node.module)
    std = set(sys.stdlib_module_names)
    return sorted(n for n in names if n.split('.')[0] in std)


def exclu(f):
    rel = f.relative_to(ROOT).as_posix()
    return any(rel == d or rel.startswith(d + '/') for d in DATA_EXCLUDED)


def datas():
    out = []
    for rel in DATA_DIRS:
        for f in sorted((ROOT / rel).rglob('*')):
            if f.is_file() and '__pycache__' not in f.parts and f.suffix not in ('.pyc',) and not exclu(f):
                out.append((str(f), str(f.parent.relative_to(ROOT))))
    for rel in DATA_FILES:
        f = ROOT / rel
        if f.is_file():
            out.append((str(f), str(Path(rel).parent)))
    return out


def icon(build):
    from PIL import Image
    target = build / 'axiorhub.ico'
    Image.open(ROOT / 'agent' / 'static' / 'axiorhub-icon.png').convert('RGBA').save(target, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    return target


APP_SPEC = '''# -*- mode: python -*-
import sys
sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))   # 5.6.100 : chaîne d'imports plus profonde (remède documenté par PyInstaller)
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, collect_dynamic_libs
hidden = collect_submodules('agent') + collect_submodules('windows') + {hidden!r}
for name in {third!r}:
    hidden += collect_submodules(name)
datas = {datas!r} + collect_data_files('tzdata') + collect_data_files('pypdfium2') + collect_data_files('pypdfium2_raw')
hidden += collect_submodules('pypdfium2_raw')
binaries = collect_dynamic_libs('pypdfium2_raw')
# 5.6.118 (lot N2) : moteur des voix Piper — onnxruntime, espeak-ng intégré ; ni entraînement, ni langues hors fr/en/es/de
import importlib.util as _iu118
if _iu118.find_spec('piper_tts') and _iu118.find_spec('onnxruntime'):   # absent (Mac Intel) : la voix par défaut reste utilisée
    hidden += collect_submodules('piper_tts', filter=lambda n: not n.startswith(('piper_tts.train', 'piper_tts.http_server'))) + ['onnxruntime', 'pathvalidate']
    datas += collect_data_files('piper_tts', excludes=['train/**', 'hebrew/**', 'tashkeel/**', 'lithuanian/**', '**/*.c'])
    binaries += collect_dynamic_libs('onnxruntime') + collect_dynamic_libs('piper_tts')
# 5.6.118 (lot P2) : MarkItDown (archives ZIP lues en texte) — extras docx, pptx, outlook ; Magika (modèle ONNX) ; absent (Mac Intel) : lecteurs existants
_exclus118 = {excludes!r}
if _iu118.find_spec('markitdown') and _iu118.find_spec('magika') and _iu118.find_spec('onnxruntime'):
    hidden += collect_submodules('markitdown') + collect_submodules('magika') + collect_submodules('mammoth') + collect_submodules('pptx') + collect_submodules('bs4')
    hidden += ['olefile', 'markdownify', 'defusedxml', 'charset_normalizer', 'cobble', 'xlsxwriter', 'lxml.etree', 'lxml._elementpath', 'PIL.Image', 'onnxruntime']
    datas += collect_data_files('magika') + collect_data_files('markitdown') + collect_data_files('pptx') + collect_data_files('mammoth')
    binaries += collect_dynamic_libs('onnxruntime') + collect_dynamic_libs('lxml')
    _exclus118 = [x for x in _exclus118 if x not in ('PIL', 'lxml')]   # python-pptx (Pillow, lxml) et mammoth (lxml) en ont besoin
# 5.6.121 (lot SG) : pyHanko (vérification des jetons d'horodatage RFC 3161, scripts/pyhanko-requirements.txt) ; absent : vérification d'AxiorHub seule
if _iu118.find_spec('pyhanko') and _iu118.find_spec('pyhanko_certvalidator'):
    hidden += collect_submodules('pyhanko.sign') + collect_submodules('pyhanko_certvalidator') + collect_submodules('asn1crypto') + ['tzlocal', 'uritools', 'oscrypto', 'yaml', 'lxml.etree']
    datas += collect_data_files('pyhanko') + collect_data_files('pyhanko_certvalidator')
    _exclus118 = [x for x in _exclus118 if x != 'lxml']
# 5.6.124 (lot 2) : pilotage de l'ordinateur — UI Automation (pywinauto, comtypes, pywin32) et fenêtre native (tkinter) ; absent : le panneau le dit
if _iu118.find_spec('pywinauto') and _iu118.find_spec('comtypes'):
    hidden += collect_submodules('pywinauto') + collect_submodules('comtypes') + ['win32api', 'win32con', 'win32gui', 'win32process', 'pythoncom', 'pywintypes', 'six']
hidden += ['tkinter', 'tkinter.ttk']
# 5.6.134 (lot AZ) : pilote PostgreSQL de la conduite des dossiers (psycopg 3 et sa bibliothèque libpq) ; import tardif, donc à nommer ici
if _iu118.find_spec('psycopg') and _iu118.find_spec('psycopg_binary'):
    hidden += collect_submodules('psycopg') + collect_submodules('psycopg_binary')
    datas += collect_data_files('psycopg')
    binaries += collect_dynamic_libs('psycopg_binary')
    if sys.platform == 'win32':
        from PyInstaller.utils.hooks import collect_delvewheel_libs_directory
        datas, binaries = collect_delvewheel_libs_directory('psycopg_binary', datas=datas, binaries=binaries)
# 5.6.134 : numpy charge des modules depuis son code compilé (numpy._core._exceptions…), invisibles pour PyInstaller 6.11 : sans eux, ni voix Piper ni MarkItDown
if _iu118.find_spec('numpy') and _iu118.find_spec('onnxruntime'):
    hidden += collect_submodules('numpy', filter=lambda n: '.tests' not in n and not n.startswith(('numpy.f2py', 'numpy.distutils', 'numpy.testing', 'numpy._pyinstaller', 'numpy.conftest')))
a = Analysis([{entry!r}], pathex=[{root!r}], datas=datas, binaries=binaries, hiddenimports=hidden, excludes=_exclus118, noarchive=False)
pyz = PYZ(a.pure)
options = [('X utf8=1', None, 'OPTION')]
gui = EXE(pyz, a.scripts, options, exclude_binaries=True, name='AxiorHub Pilote', console=False, icon={icon!r}, upx=False)
svc = EXE(pyz, a.scripts, options, exclude_binaries=True, name='axiorhub-service', console=True, icon={icon!r}, upx=False)
coll = COLLECT(gui, svc, a.binaries, a.datas, upx=False, name='AxiorHub Pilote')
'''

SETUP_SPEC = '''# -*- mode: python -*-
a = Analysis([{entry!r}], pathex=[{root!r}], datas={datas!r}, hiddenimports=['windows.deploiement'], excludes={excludes!r})
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [('X utf8=1', None, 'OPTION')], name={name!r}, console=False, icon={icon!r}, upx=False)
'''


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


OCR_ENV = 'AXIORHUB_WIN_OCR'
AVERTISSEMENT_OCR = ('AVERTISSEMENT : %s non défini : application construite SANS Tesseract ni Poppler intégrés. Les scans ne seront '
                     'lus que si ces outils sont installés à part sur le poste.' % OCR_ENV)
AVERTISSEMENT_INCOMPLET = ('AVERTISSEMENT : copie OCR incomplète : application construite SANS Tesseract ni Poppler intégrés '
                           '(OCR inclus seulement si toutes les licences sont trouvées et les sources de Poppler, JBIG-KIT et libiconv '
                           'référencées). Manques :')
# Sources jointes à la publication, exigées par la construction (licences GPL et LGPL) : composant → début du nom de l'archive
SOURCES_REQUISES = {'Poppler': 'poppler-', 'JBIG-KIT': 'jbigkit-', 'libiconv': 'libiconv-'}


def manques_ocr(manifeste, vus):
    """5.6.106 (lot W) : ce qui empêche d'inclure l'OCR : licence non trouvée (ou fichier de licence hors de la copie vérifiée),
    source de Poppler, JBIG-KIT ou libiconv non référencée (nom et SHA-256). Liste vide : copie complète."""
    manques = []
    licences = manifeste.get('licences')
    if not isinstance(licences, dict) or not licences:
        manques.append('licences des composants absentes du manifeste')
        licences = {}
    for nom, v in sorted(licences.items()):
        v = v if isinstance(v, dict) else {}
        fichiers = v.get('fichiers') if isinstance(v.get('fichiers'), list) else []
        if v.get('statut') != 'trouvée' or not fichiers or any(f not in vus for f in fichiers):
            manques.append('licence manquante : %s' % nom)
    for x in manifeste.get('licences_manquantes') or []:
        if 'licence manquante : ' + str(x).split(' (')[0] not in manques:
            manques.append('licence manquante : %s' % x)
    sources = manifeste.get('sources') if isinstance(manifeste.get('sources'), dict) else {}
    for nom, debut in SOURCES_REQUISES.items():
        s = sources.get(nom)
        if not isinstance(s, dict) or not str(s.get('nom') or '').startswith(debut) or len(str(s.get('sha256') or '')) != 64 \
                or not str(s.get('url') or '').startswith('https://'):
            manques.append('source de %s non référencée dans le manifeste (nom, SHA-256, adresse)' % nom)
    return manques


def inclure_ocr(app_dir, source=None):
    """5.6.106 (lot W) : copie vérifiée de la copie réduite (Tesseract, Poppler, licences) dans ``app_dir/ocr``. ``None`` si non demandée."""
    source = source if source is not None else os.environ.get(OCR_ENV, '').strip()
    if not source:
        print(AVERTISSEMENT_OCR, file=sys.stderr)
        return None
    src = Path(source).resolve()
    try:
        manifeste = json.loads((src / 'MANIFEST-ocr.json').read_text(encoding='utf-8'))
        fichiers = manifeste['fichiers']
    except (OSError, ValueError, KeyError, TypeError):
        raise SystemExit('OCR : manifeste illisible dans ' + str(src)) from None
    vus = set()
    for rel, attendu in sorted(fichiers.items()):
        chemin = Path(rel)
        if chemin.is_absolute() or '..' in chemin.parts or ':' in rel:
            raise SystemExit('OCR : chemin refusé dans le manifeste : ' + rel)
        f = src / chemin
        if not f.is_file() or f.stat().st_size != attendu.get('octets') or sha256(f) != attendu.get('sha256'):
            raise SystemExit('OCR : fichier absent ou modifié : ' + rel)
        vus.add(chemin.as_posix())
    en_plus = [p.relative_to(src).as_posix() for p in src.rglob('*') if p.is_file() and p.name != 'MANIFEST-ocr.json'
               and p.relative_to(src).as_posix() not in vus]
    if en_plus:
        raise SystemExit('OCR : fichiers hors manifeste : ' + ', '.join(sorted(en_plus)[:5]))
    for exe in ('tesseract/tesseract.exe', 'poppler/pdftoppm.exe', 'poppler/pdftotext.exe', 'poppler/pdfinfo.exe', 'THIRD_PARTY_NOTICES-OCR.txt'):
        if exe not in vus:
            raise SystemExit('OCR : élément indispensable absent : ' + exe)
    manques = manques_ocr(manifeste, vus)   # choix de l'avocat : OCR inclus seulement si complet (licences et source de Poppler)
    if manques:
        print(AVERTISSEMENT_INCOMPLET + '\n' + '\n'.join('  - ' + m for m in manques), file=sys.stderr)
        return None
    cible = Path(app_dir) / 'ocr'
    if cible.exists():
        shutil.rmtree(cible)
    shutil.copytree(src, cible)
    shutil.copyfile(src / 'THIRD_PARTY_NOTICES-OCR.txt', Path(app_dir) / 'THIRD_PARTY_NOTICES-OCR.txt')
    return {'fichiers': len(vus), 'octets': sum(v['octets'] for v in fichiers.values())}


DICTEE_ENV = 'AXIORHUB_WIN_DICTEE'
AVERTISSEMENT_DICTEE = ('AVERTISSEMENT : %s non défini : application construite SANS moteur de dictée. La dictée ne pourra pas être '
                        'installée sur les postes depuis Paramètres › Voix.' % DICTEE_ENV)
DICTEE_MANIFESTE = 'MANIFEST-dictee.json'
DICTEE_NOTICE = 'THIRD_PARTY_NOTICES-DICTEE.txt'
# Exactement ces fichiers (scripts/preparer-dictee.py, BINAIRES['windows'] et TEXTES) : ni plus, ni moins
DICTEE_FICHIERS = (('whisper-cli.exe', 'whisper.dll', 'ggml.dll', 'ggml-base.dll')
                   + tuple('ggml-cpu-%s.dll' % c for c in ('alderlake', 'cannonlake', 'cascadelake', 'haswell', 'icelake', 'sandybridge',
                                                         'skylakex', 'sse42', 'x64'))
                   + ('LICENSE-whisper.cpp.txt', DICTEE_NOTICE))


def inclure_dictee(app_dir, source=None):
    """5.6.110 (lot D) : copie vérifiée du moteur de dictée (whisper.cpp, Windows) dans ``app_dir/dictee``. ``None`` si non demandée."""
    source = source if source is not None else os.environ.get(DICTEE_ENV, '').strip()
    if not source:
        print(AVERTISSEMENT_DICTEE, file=sys.stderr)
        return None
    src = Path(source).resolve()
    try:
        manifeste = json.loads((src / DICTEE_MANIFESTE).read_text(encoding='utf-8'))
        fichiers = manifeste['fichiers']
        fichiers.items()
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise SystemExit('Dictée : manifeste illisible dans ' + str(src)) from None
    if manifeste.get('plateforme') != 'windows':
        raise SystemExit('Dictée : copie non destinée à Windows (plateforme %r)' % manifeste.get('plateforme'))
    for rel, attendu in sorted(fichiers.items()):
        if rel != Path(rel).name or rel in ('.', '..') or ':' in rel or '\\' in rel:
            raise SystemExit('Dictée : chemin refusé dans le manifeste : ' + rel)
        f = src / rel
        if not isinstance(attendu, dict) or not f.is_file() or f.stat().st_size != attendu.get('octets') or sha256(f) != attendu.get('sha256'):
            raise SystemExit('Dictée : fichier absent ou modifié : ' + rel)
    en_plus = sorted(p.relative_to(src).as_posix() for p in src.rglob('*') if p.is_file() and p.relative_to(src).as_posix() != DICTEE_MANIFESTE
                     and p.relative_to(src).as_posix() not in fichiers)
    if en_plus:
        raise SystemExit('Dictée : fichiers hors manifeste : ' + ', '.join(en_plus[:5]))
    manque = [f for f in DICTEE_FICHIERS if f not in fichiers]
    if manque:
        raise SystemExit('Dictée : copie incomplète, élément absent : ' + ', '.join(manque))
    inattendus = sorted(set(fichiers) - set(DICTEE_FICHIERS))
    if inattendus:
        raise SystemExit('Dictée : fichiers inattendus dans la copie : ' + ', '.join(inattendus[:5]))
    cible = Path(app_dir) / 'dictee'
    if cible.exists():
        shutil.rmtree(cible)
    cible.mkdir(parents=True)
    for rel in DICTEE_FICHIERS + (DICTEE_MANIFESTE,):
        shutil.copyfile(src / rel, cible / rel)
    shutil.copyfile(src / DICTEE_NOTICE, Path(app_dir) / DICTEE_NOTICE)
    return {'fichiers': len(fichiers), 'octets': sum(v['octets'] for v in fichiers.values()), 'version': manifeste.get('version')}


def pyinstaller(spec, work, dist):
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--workpath', str(work),
                    '--distpath', str(dist), str(spec)], check=True, cwd=str(ROOT))


def moteurs_absents():
    """5.6.123 : paquets du moteur des voix Piper absents de l'environnement de construction (l'installateur les omettrait sans le dire :
    5.6.121 et 5.6.122 construites sans Piper, « Moteur Piper absent de cette installation »)."""
    import importlib.util
    return [n for n in ('piper_tts', 'onnxruntime') if importlib.util.find_spec(n) is None]


def pilote_postgresql_absent():
    """5.6.134 (lot AZ) : pilote PostgreSQL absent de l'environnement de construction : l'installateur serait livré sans la base prévue par défaut."""
    import importlib.util
    return [n for n in ('psycopg', 'psycopg_binary') if importlib.util.find_spec(n) is None]


HORODATAGE_DEFAUT = 'http://timestamp.digicert.com'
HORODATAGE_MICROSOFT = 'http://timestamp.acs.microsoft.com'
PAR_LOT = 40   # fichiers par appel de signtool (ligne de commande de Windows limitée)


def signtool_windows(env=None):
    """5.6.128 : chemin de ``signtool.exe`` (``AXIORHUB_SIGNTOOL``, sinon le plus récent du kit Windows 10/11, sinon « signtool »)."""
    env = os.environ if env is None else env
    choisi = str(env.get('AXIORHUB_SIGNTOOL') or '').strip()
    if choisi:
        return choisi
    kits = Path(os.environ.get('ProgramFiles(x86)', r'C:\Program Files (x86)')) / 'Windows Kits' / '10' / 'bin'
    trouves = sorted(kits.glob('10.*/x64/signtool.exe')) if kits.is_dir() else []
    return str(trouves[-1]) if trouves else 'signtool'


def fichiers_a_signer(app_dir, env=None):
    """5.6.128 : les deux exécutables (ce que SmartScreen examine) ; avec ``AXIORHUB_WIN_SIGNER_TOUT=1``, tous les .exe, .dll et
    .pyd du dossier (exigence du Microsoft Store pour un installateur .exe)."""
    env = os.environ if env is None else env
    app_dir = Path(app_dir)
    if str(env.get('AXIORHUB_WIN_SIGNER_TOUT') or '').strip() == '1':
        return sorted(f for f in app_dir.rglob('*') if f.is_file() and f.suffix.lower() in ('.exe', '.dll', '.pyd'))
    return [app_dir / 'AxiorHub Pilote.exe', app_dir / 'axiorhub-service.exe']


def commandes_signature_windows(fichiers, env=None, signtool='signtool'):
    """5.6.128 : commandes ``signtool`` de signature puis de vérification (vide sans certificat indiqué : rien n'est signé)."""
    env = os.environ if env is None else env
    fichiers = [str(f) for f in fichiers]
    if not fichiers:
        return []
    empreinte = str(env.get('AXIORHUB_WIN_CERT_SHA1') or '').strip().replace(' ', '')
    dlib = str(env.get('AXIORHUB_WIN_ARTIFACT_DLIB') or '').strip()
    meta = str(env.get('AXIORHUB_WIN_ARTIFACT_JSON') or '').strip()
    if dlib and meta:
        base = [signtool, 'sign', '/fd', 'SHA256', '/tr', str(env.get('AXIORHUB_WIN_HORODATAGE') or '').strip() or HORODATAGE_MICROSOFT,
                '/td', 'SHA256', '/dlib', dlib, '/dmdf', meta]
    elif empreinte:
        base = [signtool, 'sign', '/sha1', empreinte, '/fd', 'SHA256', '/tr',
                str(env.get('AXIORHUB_WIN_HORODATAGE') or '').strip() or HORODATAGE_DEFAUT, '/td', 'SHA256']
    else:
        return []
    lots = [fichiers[i:i + PAR_LOT] for i in range(0, len(fichiers), PAR_LOT)]
    return [base + lot for lot in lots] + [[signtool, 'verify', '/pa'] + lot for lot in lots]


def signer_windows(fichiers):
    """5.6.128 : signe et vérifie ``fichiers`` si un certificat est indiqué ; renvoie le mode employé (ou « non signé »)."""
    commandes = commandes_signature_windows(fichiers, signtool=signtool_windows())
    for cmd in commandes:
        print('signtool %s … %s' % (cmd[1], Path(cmd[-1]).name), flush=True)
        subprocess.run(cmd, check=True)
    if not commandes:
        return 'non signé'
    return 'Artifact Signing' if '/dlib' in commandes[0] else 'certificat ' + commandes[0][3][-8:]


def ecarts_de_versions(fichier=None):
    """5.6.134 : paquets absents ou d'une autre version que celle de ``windows-requirements.txt``. Constat : les installateurs construits sur un
    poste de travail embarquaient les paquets personnels de ce poste (jusqu'à 1 Go) et en oubliaient d'autres."""
    from importlib import metadata
    out = []
    for ligne in Path(fichier or ROOT / 'scripts' / 'windows-requirements.txt').read_text(encoding='utf-8').splitlines():
        ligne = ligne.split('#')[0].split(';')[0].strip()
        if '==' not in ligne:
            continue
        nom, voulue = ligne.split('==')
        try:
            vue = metadata.version(nom)
        except metadata.PackageNotFoundError:
            vue = 'absent'
        if vue != voulue:
            out.append('%s %s (attendu %s)' % (nom, vue, voulue))
    return out


ETRANGERS = ('torch', 'cv2', 'pygame', 'spacy', 'transformers', 'scipy', 'pandas', 'matplotlib', 'imageio_ffmpeg')


def depuis_archive(source, dist, ver):
    """5.6.134 : application déjà construite dans un environnement propre (archive .zip de l'intégration continue), à compléter ici par la lecture
    des scans et la dictée. Refuse une autre version, un chemin sortant et des paquets sans rapport."""
    with zipfile.ZipFile(source) as z:
        for n in z.namelist():
            if Path(n).is_absolute() or '..' in Path(n).parts or not n.startswith('AxiorHub Pilote/'):
                raise SystemExit('Archive refusée : ' + n)
        z.extractall(dist)
    app = Path(dist) / 'AxiorHub Pilote'
    init = app / '_internal' / 'agent' / '__init__.py'
    if not init.is_file() or "'%s'" % ver not in init.read_text(encoding='utf-8'):
        raise SystemExit('Archive refusée : ce n’est pas la version ' + ver)
    vus = [n for n in ETRANGERS if (app / '_internal' / n).exists()]
    if vus:
        raise SystemExit('Archive refusée : paquets sans rapport : ' + ', '.join(vus))
    return app


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    source = None
    if len(argv) == 3 and argv[1] == '--depuis':
        source, argv = Path(argv[2]).resolve(), argv[:1]
    if len(argv) != 1:
        print(__doc__)
        return 2
    if sys.platform != 'win32':
        print('Construction possible seulement sous Windows.')
        return 2
    manque = [] if source else moteurs_absents()
    if manque and os.environ.get('AXIORHUB_SANS_PIPER') != '1':   # 5.6.123 : jamais plus d'installateur sans le moteur des voix Piper
        raise SystemExit('Moteur des voix absent de l’environnement de construction : %s. Installez scripts\\windows-requirements.txt '
                         '(pip install -r) ; AXIORHUB_SANS_PIPER=1 pour construire sciemment sans Piper.' % ', '.join(manque))
    manque = [] if source else pilote_postgresql_absent()
    if manque and os.environ.get('AXIORHUB_SANS_POSTGRESQL') != '1':
        raise SystemExit('Pilote PostgreSQL absent de l’environnement de construction : %s. Installez scripts\\windows-requirements.txt '
                         '(pip install -r) ; AXIORHUB_SANS_POSTGRESQL=1 pour construire sciemment sans lui.' % ', '.join(manque))
    manque = [] if source else ecarts_de_versions()
    if manque and os.environ.get('AXIORHUB_ENV_LIBRE') != '1':
        raise SystemExit('Environnement de construction différent des versions figées : %s. Reprenez l’application construite par GitHub '
                         '(--depuis ARCHIVE.zip), ou AXIORHUB_ENV_LIBRE=1 pour un essai jamais livré.' % ', '.join(manque))
    out = Path(argv[0]).resolve()
    out.mkdir(parents=True, exist_ok=True)
    ver = version()
    with tempfile.TemporaryDirectory(prefix='axiorhub-windows-') as tmp:
        build = Path(tmp)
        ico = icon(build)
        spec = build / 'application.spec'
        if source:
            depuis_archive(source, build / 'dist', ver)
        spec.write_text(APP_SPEC.format(hidden=script_imports(), third=list(THIRD_PARTY), datas=datas(), entry=str(ROOT / 'windows' / 'lanceur.py'),
                                        root=str(ROOT), excludes=list(EXCLUDES), icon=str(ico)), encoding='utf-8')
        if not source:
            pyinstaller(spec, build / 'work', build / 'dist')
        app_dir = build / 'dist' / 'AxiorHub Pilote'
        for exe in ('AxiorHub Pilote.exe', 'axiorhub-service.exe'):
            if not (app_dir / exe).is_file():
                raise SystemExit('exécutable absent : ' + exe)
        shutil.copyfile(ico, app_dir / 'axiorhub.ico')   # 5.6.114 (B2) : copiée par l'installateur en icône stable, hors du dossier de version
        ocr = inclure_ocr(app_dir)   # 5.6.106 (lot W) : Tesseract et Poppler à côté des exécutables (dossier ocr)
        dictee = inclure_dictee(app_dir)   # 5.6.110 (lot D) : moteur de dictée whisper.cpp à côté des exécutables (dossier dictee)
        signature = signer_windows(fichiers_a_signer(app_dir))   # 5.6.128 : avant l'archive et l'installateur qui l'embarque
        archive = out / ('AxiorHub-Pilote-%s-windows.zip' % ver)
        with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for f in sorted(app_dir.rglob('*')):
                if f.is_file():
                    z.write(f, str(Path('AxiorHub Pilote') / f.relative_to(app_dir)))
        (build / 'version.txt').write_text(ver + '\n', encoding='utf-8')
        setup_name = 'AxiorHub-Pilote-Setup-' + ver
        setup_spec = build / 'installateur.spec'
        setup_spec.write_text(SETUP_SPEC.format(entry=str(ROOT / 'windows' / 'installateur.py'), root=str(ROOT), name=setup_name, icon=str(ico),
                                                datas=[(str(archive), '.'), (str(build / 'version.txt'), '.'), (str(ROOT / 'LICENSE'), '.')],
                                                excludes=list(EXCLUDES)), encoding='utf-8')
        # l'archive embarquée porte le nom attendu par l'installateur
        shutil.copyfile(archive, build / 'app.zip')
        setup_spec.write_text(setup_spec.read_text(encoding='utf-8').replace(repr(str(archive)), repr(str(build / 'app.zip'))), encoding='utf-8')
        pyinstaller(setup_spec, build / 'work-setup', out)
    setup = out / (setup_name + '.exe')
    if signature != 'non signé':
        signer_windows([setup])   # 5.6.128 : l'installateur est le fichier téléchargé, celui que SmartScreen examine
    report = {'signature_windows': signature}
    for f in (setup, archive):
        digest = sha256(f)
        (f.parent / (f.name + '.sha256')).write_text('%s *%s\n' % (digest, f.name), encoding='utf-8', newline='\n')   # lisible aussi par « sha256sum -c »
        report[f.name] = {'octets': f.stat().st_size, 'sha256': digest}
    report['ocr'] = ocr or 'non inclus'
    report['dictee'] = dictee or 'non inclus'
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())

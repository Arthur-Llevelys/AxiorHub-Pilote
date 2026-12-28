#!/usr/bin/env python3
"""5.6.117 (lot M) : construit l'application macOS d'AxiorHub Pilote (à lancer SUR UN MAC, depuis la racine de l'arbre).

  python scripts/build-macos.py SORTIE_DIR                 construction complète (Mac seulement)
  python scripts/build-macos.py --preparer DOSSIER         partie préparatoire seule (tout système) : Info.plist, LaunchAgent
                                                           d'exemple, icône .icns, spec PyInstaller, arborescence de l'image disque

Même approche que ``scripts/build-windows.py`` : PyInstaller 6 (mode dossier), qui embarque l'interpréteur Python de la machine de
construction et les bibliothèques, puis ``BUNDLE`` en ``AxiorHub Pilote.app``. Prérequis (non embarqués dans le dépôt) : versions de
``scripts/macos-requirements.txt``, Python 3.12 de python.org ou de ``actions/setup-python`` (avec Tk). Une construction par
architecture, sur une machine de cette architecture (Apple Silicon ``arm64``, Intel ``x86_64``) : pas d'application « universelle ».

Résultat dans SORTIE_DIR :
- ``AxiorHub-Pilote-<version>-macos-<arch>.dmg`` : image disque (application + raccourci vers Applications), ``hdiutil`` UDZO ;
- ``AxiorHub-Pilote-<version>-macos-<arch>.zip`` : la même application (``ditto``, liens et attributs gardés), utilisée par la mise
  à jour signée (``agent/maj5661.py``) ;
- leurs sommes SHA-256 (``.sha256``). Les signatures ``.sig`` de la mise à jour sont faites ensuite par l'auteur
  (``scripts/signer-version.ps1``), comme pour Windows et Debian.

Signature Apple et notarisation : PRÉVUES, DÉSACTIVÉES tant qu'aucune identité n'est fournie. Elles s'activent seulement par des
variables d'environnement, jamais par le code :
- ``APPLE_DEVELOPER_ID`` : identité de signature présente dans le trousseau (« Developer ID Application: … ») → ``codesign``
  (exécution renforcée, horodatage) de l'application puis de l'image disque ;
- ``APPLE_NOTARY_PROFILE`` : profil enregistré une fois par ``xcrun notarytool store-credentials`` (le mot de passe reste dans le
  trousseau, jamais sur la ligne de commande) → ``notarytool submit --wait`` puis ``stapler staple`` ;
  ou ``APPLE_API_KEY_PATH`` + ``APPLE_API_KEY_ID`` + ``APPLE_API_ISSUER`` (clé d'API App Store Connect, fichier .p8).
Sans elles, l'application n'est pas signée par Apple : la documentation (docs/INSTALLATION-MACOS.md) explique « Ouvrir quand
même ». PyInstaller pose seulement une signature « ad hoc », exigée par les Mac Apple Silicon pour lancer un programme.

5.6.128 : signature avec les autorisations de l'exécution renforcée (``macos/axiorhub.entitlements``) ; l'APPLICATION est notarisée
et son ticket agrafé avant la création de l'archive de mise à jour et de l'image disque (puis l'image disque elle-même) ;
``--essai-runtime APP`` signe ad hoc une copie dans ces conditions pour l'essai de démarrage de GitHub, sans identité Apple. Sur
GitHub, l'identité vient des secrets du dépôt saisis par l'auteur (voir docs/SIGNATURE-EDITEURS.md), jamais du code.
"""
import time
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from macos import marque   # noqa: E402

_spec = importlib.util.spec_from_file_location('build_windows_macos', ROOT / 'scripts' / 'build-windows.py')
_W = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_W)

SCRIPTS = _W.SCRIPTS
DATA_DIRS = tuple(d for d in _W.DATA_DIRS if d != 'windows') + ('macos',)
DATA_EXCLUDED = _W.DATA_EXCLUDED
DATA_FILES = _W.DATA_FILES
THIRD_PARTY = _W.THIRD_PARTY
EXCLUDES = _W.EXCLUDES
ARCHITECTURES = ('arm64', 'x86_64')
SERVICE = 'axiorhub-service'
AUTORISATIONS = ROOT / 'macos' / 'axiorhub.entitlements'   # 5.6.128 : exécution renforcée (notarisation)


def version():
    return _W.version()


def architecture(machine=None):
    m = (machine or platform.machine()).lower()
    return 'arm64' if m in ('arm64', 'aarch64') else 'x86_64' if m in ('x86_64', 'amd64') else m


def noms(ver, arch):
    base = 'AxiorHub-Pilote-%s-macos-%s' % (ver, arch)
    return {'dmg': base + '.dmg', 'zip': base + '.zip', 'volume': 'AxiorHub Pilote %s' % ver}


def exclu(f):
    rel = f.relative_to(ROOT).as_posix()
    return any(rel == d or rel.startswith(d + '/') for d in DATA_EXCLUDED)


def datas():
    out = []
    for rel in DATA_DIRS:
        for f in sorted((ROOT / rel).rglob('*')):
            if f.is_file() and '__pycache__' not in f.parts and f.suffix != '.pyc' and not exclu(f):
                out.append((str(f), str(f.parent.relative_to(ROOT))))
    for rel in DATA_FILES:
        f = ROOT / rel
        if f.is_file():
            out.append((str(f), str(Path(rel).parent)))
    return out


APP_SPEC = '''# -*- mode: python -*-
import sys
sys.setrecursionlimit(max(sys.getrecursionlimit(), 5000))
from PyInstaller.utils.hooks import collect_submodules, collect_data_files, collect_dynamic_libs
hidden = collect_submodules('agent') + collect_submodules('macos') + {hidden!r}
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
gui = EXE(pyz, a.scripts, options, exclude_binaries=True, name={nom!r}, console=False, argv_emulation=True, target_arch={arch!r},
          icon={icon!r}, upx=False)
svc = EXE(pyz, a.scripts, options, exclude_binaries=True, name={service!r}, console=True, argv_emulation=False, target_arch={arch!r},
          upx=False)
coll = COLLECT(gui, svc, a.binaries, a.datas, upx=False, name={nom!r})
app = BUNDLE(coll, name={paquet!r}, icon={icon!r}, bundle_identifier={ident!r}, version={version!r}, info_plist={info!r})
'''


def spec_application(ver, arch, icon):
    """Texte du fichier .spec de PyInstaller (deux exécutables, paquet .app avec l'Info.plist d'AxiorHub)."""
    return APP_SPEC.format(hidden=_W.script_imports(), third=list(THIRD_PARTY), datas=datas(), entry=str(ROOT / 'macos' / 'lanceur.py'),
                           root=str(ROOT), excludes=list(EXCLUDES), nom=marque.NOM, service=SERVICE, arch=arch, icon=str(icon),
                           paquet=marque.NOM + '.app', ident=marque.IDENTIFIANT, version=ver,
                           info=marque.info_plist(ver, architecture=arch))


def preparer(dossier, ver=None, arch=None):
    """Partie préparatoire, exécutable sur tout système : rend {nom: chemin} des fichiers écrits dans ``dossier``."""
    from agent import macos56117 as M
    ver, arch = ver or version(), arch or architecture()
    if arch not in ARCHITECTURES:
        raise SystemExit('architecture non prise en charge : ' + arch)
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    icns = marque.ecrire_icns(dossier / marque.ICONE_LIVREE)
    info = dossier / 'Info.plist'
    info.write_bytes(marque.info_plist_octets(ver, architecture=arch))
    agent = dossier / (M.LABEL + '.plist')
    exemple = Path('/Applications') / (marque.NOM + '.app') / 'Contents' / 'MacOS' / marque.NOM
    agent.write_bytes(M.plist_octets(M.plist_launchagent(exemple, Path('/Users/exemple'))))
    spec = dossier / 'application.spec'
    spec.write_text(spec_application(ver, arch, icns), encoding='utf-8')
    image = dossier / 'image-disque'
    if image.exists():
        shutil.rmtree(image)
    image.mkdir()
    (image / 'LISEZMOI.txt').write_text(
        'AxiorHub Pilote %s pour macOS (%s)\n\nGlissez « AxiorHub Pilote » sur « Applications ».\nPremière ouverture : application non '
        'signée par Apple ; voir docs/INSTALLATION-MACOS.md, rubrique « Ouvrir quand même ».\n' % (ver, arch), encoding='utf-8')
    return {'icns': icns, 'info_plist': info, 'launchagent': agent, 'spec': spec, 'image': image}


def sha256(path):
    h = hashlib.sha256()
    with open(path, 'rb') as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b''):
            h.update(chunk)
    return h.hexdigest()


def commandes_signature(app, env=None):
    """Commandes ``codesign`` de l'application (vide sans ``APPLE_DEVELOPER_ID``). 5.6.128 : avec les autorisations de l'exécution
    renforcée (``macos/axiorhub.entitlements``), sans lesquelles l'interpréteur embarqué ne démarre pas une fois notarisé."""
    env = os.environ if env is None else env
    ident = str(env.get('APPLE_DEVELOPER_ID') or '').strip()
    if not ident:
        return []
    return [['codesign', '--force', '--deep', '--options', 'runtime', '--entitlements', str(AUTORISATIONS), '--timestamp',
             '--sign', ident, str(app)],
            ['codesign', '--verify', '--deep', '--strict', '--verbose=2', str(app)]]


def commandes_essai_runtime(app):
    """5.6.128 : signature « ad hoc » d'une COPIE de l'application avec l'exécution renforcée et les mêmes autorisations que la
    signature Apple, pour vérifier à chaque construction, sans identité Apple, que l'application démarre dans ces conditions."""
    return [['codesign', '--force', '--deep', '--options', 'runtime', '--entitlements', str(AUTORISATIONS), '--sign', '-', str(app)],
            ['codesign', '--verify', '--deep', '--strict', str(app)]]


def _soumission(fichier, env):
    """Commande ``notarytool submit`` (profil du trousseau, ou clé d'API App Store Connect), ou None sans identifiants."""
    profil = str(env.get('APPLE_NOTARY_PROFILE') or '').strip()
    cle = [str(env.get(k) or '').strip() for k in ('APPLE_API_KEY_PATH', 'APPLE_API_KEY_ID', 'APPLE_API_ISSUER')]
    if profil:
        return ['xcrun', 'notarytool', 'submit', str(fichier), '--keychain-profile', profil, '--wait']
    if all(cle):
        return ['xcrun', 'notarytool', 'submit', str(fichier), '--key', cle[0], '--key-id', cle[1], '--issuer', cle[2], '--wait']
    return None


def commandes_notarisation_app(archive, app, env=None):
    """5.6.128 : notarisation de l'APPLICATION (envoyée en .zip), puis agrafage du ticket sur l'application : l'archive de mise à jour
    et l'image disque contiennent alors une application reconnue par macOS même hors ligne. Vide sans identité ni identifiants."""
    env = os.environ if env is None else env
    if not str(env.get('APPLE_DEVELOPER_ID') or '').strip():
        return []
    soumettre = _soumission(archive, env)
    if not soumettre:
        return []
    return [['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', str(app), str(archive)], soumettre,
            ['xcrun', 'stapler', 'staple', str(app)]]


def commandes_notarisation(dmg, env=None):
    """Commandes de notarisation et d'agrafage de l'image disque (vide sans identité de signature ni identifiants)."""
    env = os.environ if env is None else env
    ident = str(env.get('APPLE_DEVELOPER_ID') or '').strip()
    if not ident:
        return []
    out = [['codesign', '--force', '--timestamp', '--sign', ident, str(dmg)]]
    soumettre = _soumission(dmg, env)
    if not soumettre:
        return out   # signée mais non notarisée : macOS avertit encore, la documentation l'explique
    out.append(soumettre)
    out.append(['xcrun', 'stapler', 'staple', str(dmg)])
    return out


def _run(argv, **kw):
    print('$ ' + ' '.join(a if ' ' not in a else repr(a) for a in argv), flush=True)
    subprocess.run(argv, check=True, cwd=str(ROOT), **kw)


def _image_disque(argv, dmg, essais=4, attente=10.0):
    """5.6.118 : ``hdiutil create`` échoue parfois (« Resource busy ») sur les machines Mac de GitHub : nouvel essai après une pause,
    jamais plus de ``essais`` fois ; l'image partielle éventuelle est retirée avant chaque essai."""
    for n in range(1, essais + 1):
        try:
            _run(argv)
            return
        except subprocess.CalledProcessError:
            if n == essais:
                raise
            print('hdiutil : échec %d/%d, nouvel essai dans %.0f s' % (n, essais, attente), flush=True)
            if dmg.exists():
                dmg.unlink()
            time.sleep(attente)


def construire(sortie, ver, arch):
    sortie = Path(sortie).resolve()
    sortie.mkdir(parents=True, exist_ok=True)
    n = noms(ver, arch)
    with tempfile.TemporaryDirectory(prefix='axiorhub-macos-') as tmp:
        build = Path(tmp)
        prep = preparer(build / 'preparation', ver, arch)
        _run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--workpath', str(build / 'work'),
              '--distpath', str(build / 'dist'), str(prep['spec'])])
        app = build / 'dist' / (marque.NOM + '.app')
        for exe in (marque.NOM, SERVICE):
            if not (app / 'Contents' / 'MacOS' / exe).is_file():
                raise SystemExit('exécutable absent : ' + exe)
        # l'icône est déjà dans Contents/Resources (BUNDLE) : rien n'est ajouté au paquet après sa signature « ad hoc »
        if not (app / 'Contents' / 'Resources' / marque.ICONE_LIVREE).is_file():
            raise SystemExit('icône absente du paquet')
        for cmd in commandes_signature(app):
            _run(cmd)
        for cmd in commandes_notarisation_app(build / 'notarisation.zip', app):   # 5.6.128 : ticket agrafé sur l'application
            _run(cmd)
        archive = sortie / n['zip']
        if archive.exists():
            archive.unlink()
        _run(['ditto', '-c', '-k', '--sequesterRsrc', '--keepParent', str(app), str(archive)])
        image = prep['image']
        _run(['ditto', str(app), str(image / app.name)])
        os.symlink('/Applications', str(image / 'Applications'))
        dmg = sortie / n['dmg']
        if dmg.exists():
            dmg.unlink()
        _image_disque(['hdiutil', 'create', '-volname', n['volume'], '-srcfolder', str(image), '-ov', '-format', 'UDZO', str(dmg)], dmg)
        for cmd in commandes_notarisation(dmg):
            _run(cmd)
    rapport = {'version': ver, 'architecture': arch, 'signature_apple': bool(commandes_signature('x')),
               'notarisation': len(commandes_notarisation('x')) > 1,
               'notarisation_application': bool(commandes_notarisation_app('x.zip', 'x'))}
    for f in (dmg, archive):
        digest = sha256(f)
        (f.parent / (f.name + '.sha256')).write_text('%s *%s\n' % (digest, f.name), encoding='utf-8')
        rapport[f.name] = {'octets': f.stat().st_size, 'sha256': digest}
    print(json.dumps(rapport, ensure_ascii=False, indent=2))
    return rapport


def main(argv=None):
    parser = argparse.ArgumentParser(description='Construction de l’application macOS d’AxiorHub Pilote')
    parser.add_argument('sortie', nargs='?')
    parser.add_argument('--preparer', metavar='DOSSIER', help='partie préparatoire seulement (tout système)')
    parser.add_argument('--architecture', choices=ARCHITECTURES, default=None)
    parser.add_argument('--essai-runtime', metavar='APP', help='signe « ad hoc » une COPIE de l’application avec l’exécution renforcée '
                        '(mêmes autorisations que la signature Apple), pour un essai de démarrage (Mac seulement)')
    args = parser.parse_args(argv)
    if args.essai_runtime:
        if sys.platform != 'darwin':
            print('Essai d’exécution renforcée : à lancer sur un Mac.')
            return 2
        for cmd in commandes_essai_runtime(Path(args.essai_runtime).resolve()):
            _run(cmd)
        return 0
    if args.preparer:
        faits = preparer(args.preparer, arch=args.architecture)
        print(json.dumps({k: str(v) for k, v in faits.items()}, ensure_ascii=False, indent=2))
        return 0
    if not args.sortie:
        parser.print_help()
        return 2
    if sys.platform != 'darwin':
        print('Construction de l’application macOS : à lancer sur un Mac (macOS 12 ou plus récent). '
              'Sous ce système, seule la partie préparatoire est possible : --preparer DOSSIER.')
        return 2
    arch = architecture()
    if args.architecture and args.architecture != arch:
        print('Architecture demandée (%s) différente de celle de ce Mac (%s) : construisez sur un Mac de cette architecture.' % (args.architecture, arch))
        return 2
    construire(args.sortie, version(), arch)
    return 0


if __name__ == '__main__':
    sys.exit(main())
